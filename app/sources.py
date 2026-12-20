"""Datenquellen: adsb.fi und adsb.lol (Positionen), adsbdb (Routen, Flugzeuge), aviationweather.gov (QNH).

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

    async def route(self, cs: str) -> dict | None:
        hit, v = self.cache.get(('route', cs))
        if hit:
            return v
        async with self.sem:
            try:
                r = await self.http.get(self.ROUTE.format(cs=cs))
                if r.status_code == 404:
                    self.cache.put(('route', cs), None, 6 * 3600)
                    return None
                r.raise_for_status()
                fr = (r.json().get('response') or {}).get('flightroute')
            except (httpx.HTTPError, ValueError, AttributeError) as e:
                log.warning('adsbdb route %s: %s', cs, e)
                self.cache.put(('route', cs), None, 300)
                return None
        if not isinstance(fr, dict):
            self.cache.put(('route', cs), None, 6 * 3600)
            return None
        al = fr.get('airline') or {}
        v = {
            'flight': fr.get('callsign_iata') or fr.get('callsign'),
            'airline': {'name': al.get('name'), 'icao': al.get('icao'), 'iata': al.get('iata')} if al else None,
            'origin': _airport(fr.get('origin')),
            'destination': _airport(fr.get('destination')),
        }
        self.cache.put(('route', cs), v, 7 * 86400)
        return v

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
