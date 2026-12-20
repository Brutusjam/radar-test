"""Aus Rohdaten wird die fertige Antwort für das Display (/api/v1/state)."""
import asyncio
import collections
import logging
import math
import time
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from . import geo, names

log = logging.getLogger('flugradar.state')
TZ = ZoneInfo('Europe/Zurich')
GEOID_M = 49.0              # Abstand Ellipsoid zu Meereshöhe in der Zentralschweiz
TRAIL_S = 120               # Flugspur der letzten 2 Minuten
STALE_POS_S = 60            # Positionen, die älter sind, werden verworfen
HERE = Path(__file__).parent
LIVERY_DIR = HERE / 'liveries'
PROFILE_DIR = HERE / 'profiles'

SITES = {
    'erstfeld': dict(name='Erstfeld', lat=46.8189, lon=8.6503, metar='LSZH', radius_nm=40,
                     near_km=15.0, hold_s=20, labels=5, include_heli=True,
                     night_from='00:00', night_to='06:00', night_brightness=10, day_brightness=80),
}


def fmt_hm(ts: float) -> str:
    return datetime.fromtimestamp(ts, TZ).strftime('%H:%M')


def in_window(now_hm: str, a: str, b: str) -> bool:
    return (a <= now_hm < b) if a <= b else (now_hm >= a or now_hm < b)


def altitude_m(ac: dict, qnh: float | None) -> float | None:
    """Höhe in m ü. M.: GPS-Höhe minus Geoid, sonst Druckhöhe mit QNH korrigiert."""
    geom, baro = ac.get('alt_geom'), ac.get('alt_baro')
    if isinstance(geom, (int, float)):
        return geom * 0.3048 - GEOID_M
    if isinstance(baro, (int, float)):
        corr = (qnh - 1013.25) * 8.3 if qnh else 0.0
        return baro * 0.3048 + corr
    return None


def trend(ac: dict) -> str:
    r = ac.get('geom_rate')
    if not isinstance(r, (int, float)):
        r = ac.get('baro_rate')
    if isinstance(r, (int, float)):
        if r >= 300:
            return 'steigt'
        if r <= -300:
            return 'sinkt'
    return 'reiseflug'


def resolve_img(reg: str | None, airline: str | None, typ: str | None) -> dict | None:
    """Livery-Auswahl vom genauesten zum allgemeinsten (Stufe 1 bis 5)."""
    cands = []
    if reg:
        cands.append((1, reg.upper(), 'Sonderbemalung'))
    if airline and typ:
        cands.append((2, f'{airline}_{typ}', 'Livery'))
        fam = names.FAMILY.get(typ)
        if fam:
            cands.append((3, f'{airline}_{fam}', 'Livery der Familie'))
    for stage, key, what in cands:
        for ext in ('svg', 'png', 'jpg'):
            if (LIVERY_DIR / f'{key}.{ext}').is_file():
                return {'stage': stage, 'url': f'/api/v1/livery/{key}.{ext}', 'note': f'Stufe {stage} · {what} ({key})'}
    prof = names.PROFILE_BY_TYPE.get(typ or '')
    if not prof:
        return None
    scheme = names.SCHEME_BY_AIRLINE.get(airline or '')
    q = f'?reg={reg}' if reg else ''
    if scheme and (PROFILE_DIR / f'{prof}_{scheme}.svg').is_file():
        return {'stage': 4, 'url': f'/api/v1/img/{prof}_{scheme}.svg{q}',
                'note': f'Stufe 4 · Airline-Farben ohne Logo ({airline}_{typ}) · Profil massstabsgetreu'}
    return {'stage': 5, 'url': f'/api/v1/img/{prof}_NEUTRAL.svg{q}',
            'note': f'Stufe 5 · Neutrales Profil ({typ}) · massstabsgetreu'}


class Tracker:
    """Hält die Daten eines Standorts. Holt neue Positionen höchstens alle poll_s Sekunden."""

    def __init__(self, site_id: str, source, poll_s: float = 10.0):
        self.id = site_id
        self.cfg = SITES[site_id]
        self.src = source
        self.poll_s = poll_s
        self.lock = asyncio.Lock()
        self.raw: list[dict] = []
        self.t_data = 0.0           # Zeitpunkt der Daten (Quelle)
        self.t_fetch = 0.0          # letzter Abrufversuch
        self.t_ok = 0.0             # letzter erfolgreicher Abruf
        self.error: str | None = None
        self.trails: dict[str, collections.deque] = {}
        self.view = 'radar'
        self.view_since = 0.0
        self.focus: str | None = None
        self.combos: dict[str, set] = collections.defaultdict(set)   # Airline_Typ -> gesehene Flugzeuge
        self._bg: set = set()

    async def refresh(self):
        if time.time() - self.t_fetch < self.poll_s:
            return
        async with self.lock:
            if time.time() - self.t_fetch < self.poll_s:
                return
            self.t_fetch = time.time()
            try:
                ac, now = await self.src.positions(self.cfg['lat'], self.cfg['lon'], self.cfg['radius_nm'])
            except Exception as e:  # noqa: BLE001 – Quelle darf ausfallen, Anzeige zeigt dann alte Daten
                self.error = f'{type(e).__name__}: {e}'[:200]
                log.warning('Positionen: %s', self.error)
                return
            self.raw, self.t_data, self.t_ok, self.error = ac, now, time.time(), None
            for a in ac:
                if a.get('lat') is None or a.get('lon') is None:
                    continue
                tp = now - float(a.get('seen_pos') or 0)
                dq = self.trails.setdefault(a['hex'], collections.deque(maxlen=40))
                if not dq or tp - dq[-1][0] >= 4:
                    dq.append((tp, a['lat'], a['lon']))
            cut = now - TRAIL_S - 30
            for k in [k for k, dq in self.trails.items() if not dq or dq[-1][0] < cut]:
                del self.trails[k]

    def _prefetch(self, coro):
        t = asyncio.create_task(coro)
        self._bg.add(t)
        t.add_done_callback(self._bg.discard)

    async def state(self) -> dict:
        await self.refresh()
        c = self.cfg
        now = time.time()
        qnh = None
        try:
            qnh = await asyncio.wait_for(self.src.qnh(c['metar']), 3)
        except asyncio.TimeoutError:
            pass
        contacts = []
        for a in self.raw:
            la, lo = a.get('lat'), a.get('lon')
            if la is None or lo is None or float(a.get('seen_pos') or 0) > STALE_POS_S:
                continue
            ground = a.get('alt_baro') == 'ground'
            x, y = geo.xy_km(c['lat'], c['lon'], la, lo)
            typ = (a.get('t') or '').upper() or None
            cs = (a.get('flight') or '').strip() or a.get('r') or a['hex'].upper()
            heli = a.get('category') == 'A7' or typ in names.HELI_TYPES
            alt = altitude_m(a, qnh)
            tp = self.t_data - float(a.get('seen_pos') or 0)
            trail = [[round(v, 2) for v in geo.xy_km(c['lat'], c['lon'], p[1], p[2])]
                     for p in self.trails.get(a['hex'], ()) if tp - TRAIL_S <= p[0] < tp - 1]
            contacts.append({
                'id': a['hex'], 'cs': cs, 'x_km': round(x, 2), 'y_km': round(y, 2),
                'dist_km': round(math.hypot(x, y), 2),
                'alt_m': None if alt is None else int(round(alt / 10) * 10),
                'trk': a.get('track') if a.get('track') is not None else a.get('true_heading'),
                'gs_kmh': None if a.get('gs') is None else round(a['gs'] * 1.852),
                'trend': trend(a), 'heli': heli, 'ground': ground, 'type': typ, 'reg': a.get('r'),
                't': round(tp, 1), 'trail': trail, 'label': False,
                '_raw': a,
            })
        contacts.sort(key=lambda k: k['dist_km'])
        airborne = [k for k in contacts if not k['ground'] and (c['include_heli'] or not k['heli'])]
        for k in airborne[:c['labels']]:
            k['label'] = True
        for k in contacts:
            al = names.airline_icao(k['cs'])
            if k['type'] and not k['ground'] and len(self.combos[f"{al or '---'}_{k['type']}"]) < 10000:
                self.combos[f"{al or '---'}_{k['type']}"].add(k['id'])
            # Routen für nahe Flugzeuge im Hintergrund vorladen
            if al and k['dist_km'] < 30:
                self._prefetch(self.src.route(k['cs']))

        nearest = airborne[0] if airborne else None
        detail = await self._detail(nearest, now) if nearest else None

        # Empfohlene Ansicht mit Mindest-Haltezeit
        if nearest and nearest['dist_km'] <= c['near_km']:
            if self.view != 'nearest' or self.focus != nearest['id']:
                self.view, self.view_since, self.focus = 'nearest', now, nearest['id']
        elif self.view == 'nearest' and now - self.view_since < c['hold_s']:
            pass
        else:
            self.view, self.focus = 'radar', None

        hm = fmt_hm(now)
        night = in_window(hm, c['night_from'], c['night_to'])
        for k in contacts:
            k.pop('_raw', None)
        return {
            'v': 1, 'site': self.id, 'site_name': c['name'], 'source': self.src.name,
            'now': round(now, 1), 'clock': hm,
            'data_time': round(self.t_data, 1) if self.t_data else None,
            'data_clock': fmt_hm(self.t_data) if self.t_data else None,
            'data_age_s': round(now - self.t_ok, 1) if self.t_ok else None,
            'error': self.error, 'qnh': qnh,
            'view': self.view, 'night': night,
            'brightness': c['night_brightness'] if night else c['day_brightness'],
            'count': len(contacts), 'contacts': contacts, 'nearest': detail,
        }

    async def _detail(self, k: dict, now: float) -> dict:
        c = self.cfg
        a = k['_raw']
        al = names.airline_icao(k['cs'])
        rt, info = None, None
        try:
            if al:
                rt = await asyncio.wait_for(self.src.route(k['cs']), 4)
        except asyncio.TimeoutError:
            rt = None
        try:
            info = await asyncio.wait_for(self.src.aircraft(k['id']), 4)
        except asyncio.TimeoutError:
            info = None
        info = info or {}
        typ = k['type'] or info.get('type_icao')
        reg = k['reg'] or info.get('reg')
        fallback = ' '.join(x for x in (info.get('manufacturer'), info.get('type')) if x) or None
        brg = geo.bearing_deg(c['lat'], c['lon'], a['lat'], a['lon'])
        d = {
            'id': k['id'], 'cs': k['cs'], 'flight': k['cs'], 'airline': None, 'airline_icao': al,
            'type': names.type_name(typ, fallback), 'type_icao': typ, 'reg': reg,
            'heli': k['heli'], 'operator': info.get('owner'),
            'alt_m': k['alt_m'], 'trend': k['trend'], 'gs_kmh': k['gs_kmh'],
            'dist_km': k['dist_km'], 'dir': geo.sector(brg), 'bearing': round(brg), 'trk': k['trk'],
            'kind': 'noroute', 'from': None, 'to': None, 'route_note': None,
            'elapsed_min': None, 'remaining_min': None, 'progress': None, 'dep_clock': None, 'arr_clock': None,
            'estimated': True,
        }
        if rt and rt.get('origin') and rt.get('destination'):
            o, de = rt['origin'], rt['destination']
            ok = all(isinstance(v, (int, float)) for v in (o.get('lat'), o.get('lon'), de.get('lat'), de.get('lon')))
            if ok:
                total = geo.dist_km(o['lat'], o['lon'], de['lat'], de['lon'])
                xt, at = geo.cross_track_km(o['lat'], o['lon'], de['lat'], de['lon'], a['lat'], a['lon'])
                ok = xt <= max(150.0, 0.15 * total) and -60 <= at <= total + 60
                if not ok:
                    d['route_note'] = 'Route unplausibel, ausgeblendet'
            if ok:
                d['kind'] = 'route'
                fl = rt.get('flight') or ''
                iata = ((rt.get('airline') or {}).get('iata') or '').upper()
                # adsbdb liefert teils unvollständige Flugnummern (z. B. «6FQ» statt «V7…»): dann Rufzeichen
                d['flight'] = fl if iata and fl.upper().startswith(iata) and len(fl) > len(iata) else k['cs']
                d['airline'] = (rt.get('airline') or {}).get('name')
                d['from'] = {'iata': o.get('iata') or (o.get('icao') or '')[-3:], 'city': names.city(o.get('iata'), o.get('municipality'))}
                d['to'] = {'iata': de.get('iata') or (de.get('icao') or '')[-3:], 'city': names.city(de.get('iata'), de.get('municipality'))}
                d_from = geo.dist_km(o['lat'], o['lon'], a['lat'], a['lon'])
                d_to = geo.dist_km(a['lat'], a['lon'], de['lat'], de['lon'])
                cruise = names.cruise_kmh(typ or '', k['heli'])
                gs = max(k['gs_kmh'] or cruise, 250)
                el = d_from / cruise * 60 + 10           # Zuschlag Rollen und Steigflug
                rem = d_to / gs * 60 + (8 if d_to > 40 else 3)  # Zuschlag Anflug
                d['elapsed_min'], d['remaining_min'] = round(el), round(rem)
                d['progress'] = round(el / (el + rem), 3)
                d['dep_clock'] = fmt_hm(now - el * 60)
                d['arr_clock'] = fmt_hm(now + rem * 60)
        if not d['airline'] and d['kind'] == 'noroute':
            d['airline'] = info.get('owner')
        # Logo-Code statt nur Rufzeichen-Airline: so bekommt auch ein Rega-Heli ohne SAZ-Rufzeichen seine Farben
        lc = names.logo_code(al, info.get('owner'))
        d['img'] = resolve_img(reg, lc, typ)
        full = d['airline']
        d['airline_short'] = names.AIRLINE_SHORT.get(al or '', full) if d['kind'] == 'route' else full
        # Logo auch ohne Route, sobald Airline oder ein bekannter Halter (Rega, Pilatus-Werkflug) feststeht
        d['logo'] = f'/api/v1/logo/{lc}.svg' if lc else None
        return d

    def stats(self) -> list[dict]:
        """Kombinationen aus Airline und Typ nach Häufigkeit, mit der Livery-Stufe, die heute greift."""
        out = []
        for combo, hexes in self.combos.items():
            al, typ = combo.split('_', 1)
            img = resolve_img(None, None if al == '---' else al, typ)
            out.append({'combo': combo, 'aircraft': len(hexes), 'stage': img['stage'] if img else None})
        out.sort(key=lambda r: -r['aircraft'])
        return out
