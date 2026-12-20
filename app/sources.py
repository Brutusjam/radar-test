"""Datenquellen: adsb.lol (Positionen), adsbdb (Routen, Flugzeuge), aviationweather.gov (QNH).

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


class LiveSource:
    name = 'live'
    ADSB = 'https://api.adsb.lol/v2/point/{lat:.4f}/{lon:.4f}/{r}'
    ROUTE = 'https://api.adsbdb.com/v0/callsign/{cs}'
    AIRCRAFT = 'https://api.adsbdb.com/v0/aircraft/{hex}'
    METAR = 'https://aviationweather.gov/api/data/metar?ids={st}&format=json'

    def __init__(self, store=None):
        self.http = httpx.AsyncClient(timeout=8.0, headers=UA, follow_redirects=True)
        self.cache = TTLCache(store)
        self.sem = asyncio.Semaphore(3)

    async def close(self):
        await self.http.aclose()

    async def positions(self, lat: float, lon: float, radius_nm: int) -> tuple[list[dict], float]:
        r = await self.http.get(self.ADSB.format(lat=lat, lon=lon, r=radius_nm))
        r.raise_for_status()
        j = r.json()
        now = (j.get('now') or time.time() * 1000) / 1000
        return j.get('ac') or [], now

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
