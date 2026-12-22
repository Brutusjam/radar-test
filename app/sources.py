"""Datenquellen: adsb.fi (Positionen), adsb.lol (Positionen, Routen), adsbdb (Routen, Flugzeuge), aviationweather.gov (QNH).

Alle Quellen sind hier gekapselt. Fällt eine weg, wird nur diese Datei angepasst.
"""
import asyncio
import logging
import time

import httpx

log = logging.getLogger('flugradar.sources')
UA = {'User-Agent': 'flugradar-test/0.1 (private, non-commercial)'}


PERSIST_TTL_S = 3600  # nur langlebige Einträge kommen auf die Platte, kurze Fehlersperren nicht


class TTLCache:
    """Zwischenspeicher im Arbeitsspeicher, langlebige Einträge zusätzlich in SQLite."""

    def __init__(self, store=None):
        self._d: dict = {}
        self.store = store

    def get(self, key):
        v = self._d.get(key)
        if v and v[0] > time.time():
            return True, v[1]
        v = self.store.cache_get(*key) if self.store else None
        if v:
            self._d[key] = v
            return True, v[1]
        return False, None

    def put(self, key, value, ttl: float):
        exp = time.time() + ttl
        self._d[key] = (exp, value)
        if self.store and ttl >= PERSIST_TTL_S:
            self.store.cache_put(*key, value, exp)
        self._trim()

    def shorten(self, key, ttl: float):
        """Lässt einen vorhandenen Eintrag spätestens in ttl Sekunden ablaufen."""
        hit, value = self.get(key)
        if hit and self._d[key][0] > time.time() + ttl:
            self.put(key, value, ttl)

    def _trim(self):
        if len(self._d) > 5000:  # einfache Begrenzung
            now = time.time()
            self._d = {k: v for k, v in self._d.items() if v[0] > now}
            if len(self._d) > 5000:
                self._d.clear()
            if self.store:
                self.store.cache_purge()


def _airport(a: dict | None) -> dict | None:
    if not a:
        return None
    return {
        'iata': a.get('iata_code'), 'icao': a.get('icao_code'), 'name': a.get('name'),
        'municipality': a.get('municipality'), 'lat': a.get('latitude'), 'lon': a.get('longitude'),
    }


ROUTE_RETRY_S = 6 * 3600   # unbekannte oder unpassende Routen nach dieser Zeit neu abfragen


def _parse_stops(j: dict) -> list[dict] | None:
    """Flughäfen einer Route von adsb.lol, der Reihe nach (bei Zwischenlandungen mehr als zwei)."""
    out = [{
        'iata': 'BSL' if a.get('iata') == 'EAP' else a.get('iata'), 'icao': a.get('icao'), 'name': a.get('name'),
        'municipality': a.get('location'), 'lat': a.get('lat'), 'lon': a.get('lon'),
    } for a in j.get('_airports') or []]
    return out if len(out) >= 2 else None


def _parse_adsbdb(j: dict) -> dict | None:
    resp = j.get('response')
    fr = resp.get('flightroute') if isinstance(resp, dict) else None
    if not isinstance(fr, dict):
        return None
    al = fr.get('airline') or {}
    return {
        'flight': fr.get('callsign_iata') or fr.get('callsign'),
        'airline': {'name': al.get('name'), 'icao': al.get('icao'), 'iata': al.get('iata')} if al else None,
        'origin': _airport(fr.get('origin')),
        'destination': _airport(fr.get('destination')),
    }


BLOCK_DEFAULT_S = 600   # Sperre ohne Angabe der Quelle, wie lange sie gilt
BLOCK_MAX_S = 86400


def _blocked_for(r: httpx.Response) -> float:
    """Wie lange eine Quelle nach «429 Too Many Requests» in Ruhe gelassen wird."""
    for h in ('retry-after', 'x-ratelimit-reset'):
        try:
            return min(max(float(r.headers[h]), 10.0), BLOCK_MAX_S)
        except (KeyError, ValueError):
            pass
    return BLOCK_DEFAULT_S


class LiveSource:
    name = 'live'
    # Gleiches Format (readsb), der Reihe nach versucht. adsb.lol erlaubt nur noch 500 Abrufe pro Tag und Adresse,
    # darum nur als Reserve. adsb.fi: öffentlich, höchstens ein Abruf pro Sekunde.
    POSITIONS = (
        ('adsb.fi', 'https://opendata.adsb.fi/api/v2/lat/{lat:.4f}/lon/{lon:.4f}/dist/{r}', 'aircraft'),
        ('adsb.lol', 'https://api.adsb.lol/v2/point/{lat:.4f}/{lon:.4f}/{r}', 'ac'),
    )
    # Routen aus den VRS Standing Data: eine Datei pro Rufzeichen, ohne die Abrufgrenze der Positionen
    STOPS = 'https://vrs-standing-data.adsb.lol/routes/{dir}/{cs}.json'
    ROUTE = 'https://api.adsbdb.com/v0/callsign/{cs}'
    AIRCRAFT = 'https://api.adsbdb.com/v0/aircraft/{hex}'
    METAR = 'https://aviationweather.gov/api/data/metar?ids={st}&format=json'

    def __init__(self, store=None):
        self.http = httpx.AsyncClient(timeout=8.0, headers=UA, follow_redirects=True)
        self.cache = TTLCache(store)
        self.sem = asyncio.Semaphore(3)
        self.blocked: dict[str, float] = {}   # Quelle -> gesperrt bis (Unix-Zeit)
        self.used: str | None = None

    async def close(self):
        await self.http.aclose()

    async def positions(self, lat: float, lon: float, radius_nm: int) -> tuple[list[dict], float]:
        errors = []
        for name, url, key in self.POSITIONS:
            until = self.blocked.get(name, 0)
            if until > time.time():
                errors.append(f'{name} gesperrt bis {time.strftime("%H:%M", time.localtime(until))}')
                continue
            try:
                r = await self.http.get(url.format(lat=lat, lon=lon, r=radius_nm))
                if r.status_code == 429:
                    wait = _blocked_for(r)
                    self.blocked[name] = time.time() + wait
                    log.warning('%s: zu viele Abrufe, Pause %.0f min', name, wait / 60)
                    errors.append(f'{name}: 429 Too Many Requests')
                    continue
                r.raise_for_status()
                j = r.json()
                ac = j.get(key)
                if not isinstance(ac, list):
                    raise ValueError(f'kein «{key}» in der Antwort')
            except (httpx.HTTPError, ValueError) as e:
                errors.append(f'{name}: {type(e).__name__}: {e}')
                continue
            now = float(j.get('now') or time.time())
            if now > 1e11:              # adsb.lol: Millisekunden, adsb.fi: Sekunden
                now /= 1000
            if self.used != name:
                log.info('Positionen kommen von %s', name)
                self.used = name
            return ac, now
        raise RuntimeError(' · '.join(errors))

    async def _lookup(self, kind: str, cs: str, url: str, parse, ttl: float):
        """Holt eine Antwort über den Zwischenspeicher. None = Quelle kennt das Rufzeichen nicht oder ist gestört."""
        hit, v = self.cache.get((kind, cs))
        if hit:
            return v
        async with self.sem:
            try:
                r = await self.http.get(url)
                if r.status_code == 404:
                    v = None
                else:
                    r.raise_for_status()
                    v = parse(r.json())
            except (httpx.HTTPError, ValueError, AttributeError, TypeError) as e:
                log.warning('%s %s: %s', kind, cs, e)
                self.cache.put((kind, cs), None, 300)
                return None
        self.cache.put((kind, cs), v, ttl if v else ROUTE_RETRY_S)
        return v

    async def route(self, cs: str) -> list[dict]:
        """Mögliche Teilstrecken zu einem Rufzeichen, die verlässlichere Quelle zuerst.

        Die Strecken von adsb.lol stimmen öfter, Airline-Name und Flugnummer gibt es nur bei adsbdb.
        """
        stops, db = await asyncio.gather(
            self._lookup('stops', cs, self.STOPS.format(dir=cs[:2], cs=cs), _parse_stops, 86400),
            self._lookup('route', cs, self.ROUTE.format(cs=cs), _parse_adsbdb, 7 * 86400))
        airline = db['airline'] if db else None
        legs = [{'flight': None, 'airline': airline, 'origin': o, 'destination': d}
                for o, d in zip(stops or [], (stops or [])[1:])]
        if db and db['origin'] and db['destination']:
            def pair(leg):
                return leg['origin']['icao'], leg['destination']['icao']
            same = [leg for leg in legs if pair(leg) == pair(db)]
            for leg in same:   # nur dann gehört auch die Flugnummer von adsbdb zu dieser Strecke
                leg['flight'] = db['flight']
            if not same:
                legs.append(db)
        return legs

    def route_rejected(self, cs: str):
        """Keine Strecke passt zum Flug: bald neu abfragen statt erst nach Ablauf des Zwischenspeichers."""
        for kind in ('stops', 'route'):
            self.cache.shorten((kind, cs), ROUTE_RETRY_S)

    async def aircraft(self, hex_id: str) -> dict | None:
        hit, v = self.cache.get(('ac', hex_id))
        if hit:
            return v
        async with self.sem:
            try:
                r = await self.http.get(self.AIRCRAFT.format(hex=hex_id))
                if r.status_code == 404:
                    self.cache.put(('ac', hex_id), None, 86400)
                    return None
                r.raise_for_status()
                a = (r.json().get('response') or {}).get('aircraft')
            except (httpx.HTTPError, ValueError, AttributeError) as e:
                log.warning('adsbdb aircraft %s: %s', hex_id, e)
                self.cache.put(('ac', hex_id), None, 300)
                return None
        if not isinstance(a, dict):
            self.cache.put(('ac', hex_id), None, 86400)
            return None
        v = {
            'reg': a.get('registration'), 'type_icao': a.get('icao_type'), 'type': a.get('type'),
            'manufacturer': a.get('manufacturer'), 'owner': a.get('registered_owner'),
        }
        self.cache.put(('ac', hex_id), v, 7 * 86400)
        return v

    async def qnh(self, station: str) -> float | None:
        hit, v = self.cache.get(('qnh', station))
        if hit:
            return v
        try:
            r = await self.http.get(self.METAR.format(st=station))
            r.raise_for_status()
            j = r.json()
            v = float(j[0]['altim']) if j and j[0].get('altim') else None
        except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError) as e:
            log.warning('METAR %s: %s', station, e)
            v = None
        self.cache.put(('qnh', station), v, 1800 if v else 300)
        return v
