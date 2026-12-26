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
from .today import Today

log = logging.getLogger('flugradar.state')
TZ = ZoneInfo('Europe/Zurich')
GEOID_M = 49.0              # Abstand Ellipsoid zu Meereshöhe in der Zentralschweiz
TRAIL_S = 120               # Flugspur der letzten 2 Minuten
STALE_POS_S = 60            # Positionen, die älter sind, werden verworfen
ENRICH_KM = 30              # Routen und Flugzeugdaten für nahe Flugzeuge vorladen
ENRICH_WAIT_S = 4           # so lange wartet ein Abruf höchstens auf diese Zusatzdaten
SELECT_WAIT_S = 1.5         # so lange wartet eine Antwort auf Route und Typ des angetippten Flugzeugs
SELECT_KEEP_S = 30          # so lange nach der letzten Anfrage bleiben dessen Zusatzdaten geladen
FIRST_WAIT_S = 5            # so lange wartet die allererste Antwort auf Positionen
IDLE_STOP_S = 300           # ohne Anfragen endet der Hintergrundabruf (ausser mit always=True)
MAX_BACKOFF_S = 120         # grösster Abstand der Abrufe, wenn die Quelle ausfällt
NEAR_ORIGIN_KM = 80         # näher am Start oder Ziel wird die Flugrichtung nicht geprüft
NEAR_DEST_KM = 150
HERE = Path(__file__).parent
LIVERY_DIR = HERE / 'liveries'
PROFILE_DIR = HERE / 'profiles'

SITES = {
    'erstfeld': dict(name='Erstfeld', lat=46.8189, lon=8.6503, elev_m=472, metar='LSZH', radius_nm=40,
                     near_km=15.0, hold_s=20, quiet_km=40.0, quiet_s=60, labels=5, include_heli=True,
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


DIR_TEXT = {'N': 'Im Norden', 'NO': 'Im Nordosten', 'O': 'Im Osten', 'SO': 'Im Südosten',
            'S': 'Im Süden', 'SW': 'Im Südwesten', 'W': 'Im Westen', 'NW': 'Im Nordwesten'}


def look(sector: str, dist_km: float, alt_m: float | None, elev_m: float, ground: bool = False) -> tuple[str, str]:
    """Wohin schauen? Zwei kurze Zeilen: Himmelsrichtung und wie hoch am Himmel."""
    where = DIR_TEXT[sector]
    if ground:
        return where, 'am Boden'
    if alt_m is None:
        return where, ''
    deg = geo.elevation_deg(dist_km, alt_m - elev_m)
    if deg >= 70:
        return 'Fast senkrecht', 'über dir'
    if deg >= 45:
        return where, 'hoch am Himmel'
    if deg >= 20:
        return where, 'halbhoch am Himmel'
    # Rund um Erstfeld reichen die Berge etwa so hoch. Ein naher Helikopter fliegt aber davor im Tal.
    return where, 'tief, oft hinter den Bergen' if dist_km > 10 else 'tief am Himmel'


def route_fits(rt: dict, ac: dict) -> bool:
    """Passt eine Strecke zu Position und Kurs des Flugzeugs?"""
    o, de = rt.get('origin') or {}, rt.get('destination') or {}
    if not all(isinstance(v, (int, float)) for v in (o.get('lat'), o.get('lon'), de.get('lat'), de.get('lon'))):
        return False
    total = geo.dist_km(o['lat'], o['lon'], de['lat'], de['lon'])
    xt, at = geo.cross_track_km(o['lat'], o['lon'], de['lat'], de['lon'], ac['lat'], ac['lon'])
    if xt > max(150.0, 0.15 * total) or not -60 <= at <= total + 60:
        return False
    trk = ac.get('track')
    # Nahe an Start und Ziel sagt der Kurs nichts aus (Abflugroute, Warteschleife, Anflug)
    if (not isinstance(trk, (int, float)) or geo.dist_km(o['lat'], o['lon'], ac['lat'], ac['lon']) < NEAR_ORIGIN_KM
            or geo.dist_km(ac['lat'], ac['lon'], de['lat'], de['lon']) < NEAR_DEST_KM):
        return True
    brg = geo.bearing_deg(ac['lat'], ac['lon'], de['lat'], de['lon'])
    return abs((trk - brg + 180) % 360 - 180) <= 90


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
    q = f'?reg={reg}' if reg else ''
    livery = names.LIVERY_BY_AIRLINE.get(airline or '')
    rule = names.REG_LIVERY.get(prof)
    if not airline and reg and rule and reg.upper().startswith(rule[0]):
        livery = rule[1]
    if livery and (PROFILE_DIR / f'{prof}_{livery}.svg').is_file():
        return {'stage': 2, 'url': f'/api/v1/img/{prof}_{livery}.svg{q}',
                'note': f'Stufe 2 · Livery ({airline}_{typ}) · Profil massstabsgetreu'}
    scheme = names.SCHEME_BY_AIRLINE.get(airline or '')
    if scheme and (PROFILE_DIR / f'{prof}_{scheme}.svg').is_file():
        return {'stage': 4, 'url': f'/api/v1/img/{prof}_{scheme}.svg{q}',
                'note': f'Stufe 4 · Airline-Farben ohne Logo ({airline}_{typ}) · Profil massstabsgetreu'}
    return {'stage': 5, 'url': f'/api/v1/img/{prof}_NEUTRAL.svg{q}',
            'note': f'Stufe 5 · Neutrales Profil ({typ}) · massstabsgetreu'}


class Tracker:
    """Hält die Daten eines Standorts.

    Mit start() holt ein Hintergrundabruf alle poll_s Sekunden neue Positionen, und state() antwortet sofort aus
    dem Speicher. Ohne start() holt state() die Daten selbst (für Tests und Skripte).
    """

    def __init__(self, site_id: str, source, poll_s: float = 10.0, store=None, always: bool = False):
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
        self.selected: dict[str, float] = {}                  # angetippte Flugzeuge -> letzte Anfrage
        self.combos: dict[str, set] = collections.defaultdict(set)   # Airline_Typ -> gesehene Flugzeuge
        self.store = store
        for combo, hx in (store.combos(site_id) if store else ()):
            self.combos[combo].add(hx)
        self.today = Today(site_id, self.cfg['name'], store, getattr(source, 'seen_before', ()))
        self.quiet_since: float | None = None                 # seit wann kein Flugzeug mehr in der Nähe ist
        self.always = always
        self.known: dict[tuple[str, str], object] = {}        # fertige Zusatzdaten: (Art, Schlüssel) -> Wert
        self._inflight: dict[tuple[str, str], asyncio.Task] = {}
        self._task: asyncio.Task | None = None
        self._fresh = asyncio.Event()
        self.t_request = 0.0

    # ---------- Hintergrundabruf ----------
    @property
    def running(self) -> bool:
        return self._task is not None and not self._task.done()

    def start(self):
        self.t_request = time.time()
        if not self.running:
            self._fresh = asyncio.Event()
            self._task = asyncio.create_task(self._run())

    async def stop(self):
        tasks = [t for t in (self._task, *self._inflight.values()) if t]
        for t in tasks:
            t.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)

    async def _run(self):
        fails = 0
        while self.always or time.time() - self.t_request < IDLE_STOP_S:
            t0 = time.time()
            try:
                await self._fetch()  # taktet selbst, darum ohne die Zeitsperre aus refresh()
                fails = fails + 1 if self.error else 0
            except Exception:  # noqa: BLE001 – der Hintergrundabruf darf nie enden, sonst bleibt die Anzeige stehen
                log.exception('Hintergrundabruf')
                fails += 1
            self._fresh.set()
            pause = min(self.poll_s * 2 ** min(fails, 6), max(MAX_BACKOFF_S, self.poll_s))
            await asyncio.sleep(max(0.5, pause - (time.time() - t0)))

    # ---------- Zusatzdaten (Route, Flugzeug, QNH) ----------
    async def _lookup(self, k: tuple[str, str]):
        try:
            self.known[k] = await getattr(self.src, k[0])(k[1])
        except Exception as e:  # noqa: BLE001 – Zusatzdaten dürfen fehlen
            log.warning('%s %s: %s', *k, type(e).__name__)
            self.known.setdefault(k, None)
        finally:
            self._inflight.pop(k, None)

    async def _enrich(self, keys, wait: float):
        """Lädt Zusatzdaten, jede nur einmal gleichzeitig. Was länger als wait dauert, läuft im Hintergrund weiter."""
        tasks = []
        for k in keys:
            if k not in self._inflight:
                self._inflight[k] = asyncio.create_task(self._lookup(k))
            tasks.append(self._inflight[k])
        if tasks and wait:
            await asyncio.wait(tasks, timeout=wait)

    def _wanted(self) -> list[tuple[str, str]]:
        """Zusatzdaten für alle nahen und angetippten Flugzeuge und das nächste in der Luft."""
        c, near, first = self.cfg, [], None
        old = time.time() - SELECT_KEEP_S
        self.selected = {k: t for k, t in self.selected.items() if t > old}
        for a in self.raw:
            if not self._usable(a):
                continue
            d = math.hypot(*geo.xy_km(c['lat'], c['lon'], a['lat'], a['lon']))
            if d < ENRICH_KM or a['hex'] in self.selected:
                near.append(a)
            if a.get('alt_baro') != 'ground' and (first is None or d < first[0]):
                first = (d, a)
        if first and first[1] not in near:
            near.append(first[1])
        keys = [('qnh', c['metar'])]
        for a in near:
            if names.airline_icao(self._callsign(a)):
                keys.append(('route', self._callsign(a)))
            keys.append(('aircraft', a['hex']))
        return keys

    @staticmethod
    def _usable(a: dict) -> bool:
        return a.get('lat') is not None and a.get('lon') is not None and float(a.get('seen_pos') or 0) <= STALE_POS_S

    @staticmethod
    def _callsign(a: dict) -> str:
        # «@» steht für ein leeres Zeichen: Manche Flugzeuge senden so ein leeres Rufzeichen
        return (a.get('flight') or '').strip(' @') or Tracker._type_reg(a)[1] or a['hex'].upper()

    @staticmethod
    def _type_reg(a: dict) -> tuple[str | None, str | None]:
        """Typ und Kennzeichen. Passt der Typ nicht zum Tempo, gehört der ganze Eintrag zu einem anderen Flugzeug."""
        typ = (a.get('t') or '').upper() or None
        return (typ, a.get('r')) if names.type_fits(typ, (a.get('gs') or 0) * 1.852) else (None, None)

    def _count_combos(self):
        for a in self.raw:
            typ = self._type_reg(a)[0]
            if not typ or a.get('alt_baro') == 'ground' or not self._usable(a):
                continue
            combo = f"{names.airline_icao(self._callsign(a)) or '---'}_{typ}"
            seen = self.combos[combo]
            if a['hex'] not in seen and len(seen) < 10000:
                seen.add(a['hex'])
                if self.store:
                    self.store.combo_add(self.id, combo, a['hex'])

    async def _count_passes(self):
        """Überflüge zählen, im selben Umkreis, in dem die Detailansicht aufgeht."""
        for a in self.raw:
            if not self._usable(a) or a.get('alt_baro') == 'ground':
                continue
            k = self._contact(a)
            if k['dist_km'] <= self.cfg['near_km'] and (self.cfg['include_heli'] or not k['heli']):
                self.today.seen(await self._detail(k, self.t_data), self.t_data)

    async def refresh(self):
        if time.time() - self.t_fetch < self.poll_s:
            return
        await self._fetch(self.poll_s)

    async def _fetch(self, min_age: float = 0):
        async with self.lock:
            if time.time() - self.t_fetch < min_age:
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
            self._count_combos()
            want = self._wanted()
            for k in self.known.keys() - set(want):
                del self.known[k]
            await self._enrich(want, ENRICH_WAIT_S)
            await self._count_passes()

    def _contact(self, a: dict) -> dict:
        c = self.cfg
        ground = a.get('alt_baro') == 'ground'
        x, y = geo.xy_km(c['lat'], c['lon'], a['lat'], a['lon'])
        typ, reg = self._type_reg(a)
        alt = altitude_m(a, self.known.get(('qnh', c['metar'])))
        tp = self.t_data - float(a.get('seen_pos') or 0)
        trail = [[round(v, 2) for v in geo.xy_km(c['lat'], c['lon'], p[1], p[2])]
                 for p in self.trails.get(a['hex'], ()) if tp - TRAIL_S <= p[0] < tp - 1]
        return {
            'id': a['hex'], 'cs': self._callsign(a), 'x_km': round(x, 2), 'y_km': round(y, 2),
            'dist_km': round(math.hypot(x, y), 2),
            'alt_m': None if alt is None else int(round(alt / 10) * 10),
            'trk': a.get('track') if a.get('track') is not None else a.get('true_heading'),
            'gs_kmh': None if a.get('gs') is None else round(a['gs'] * 1.852),
            'trend': trend(a), 'heli': a.get('category') == 'A7' or typ in names.HELI_TYPES, 'ground': ground,
            'type': typ, 'reg': reg, 't': round(tp, 1), 'trail': trail, 'label': False,
            '_raw': a,
        }

    async def state(self, sel: str | None = None) -> dict:
        """sel: Kennung (id) eines angetippten Flugzeugs, dessen Einzelheiten unter «selected» mitkommen."""
        if self.running:
            self.t_request = time.time()
            if not self._fresh.is_set():
                try:
                    await asyncio.wait_for(self._fresh.wait(), FIRST_WAIT_S)
                except asyncio.TimeoutError:
                    pass
        else:
            await self.refresh()
        c = self.cfg
        now = time.time()
        qnh = self.known.get(('qnh', c['metar']))
        contacts = [self._contact(a) for a in self.raw if self._usable(a)]
        contacts.sort(key=lambda k: k['dist_km'])
        airborne = [k for k in contacts if not k['ground'] and (c['include_heli'] or not k['heli'])]
        for k in airborne[:c['labels']]:
            k['label'] = True

        nearest = airborne[0] if airborne else None
        detail = await self._detail(nearest, now) if nearest else None
        pick = next((k for k in contacts if k['id'] == sel), None) if sel else None
        chosen = None
        if pick:
            self.selected[sel] = now
            chosen = detail if pick is nearest else await self._detail(pick, now, SELECT_WAIT_S)

        # Empfohlene Ansicht mit Mindest-Haltezeit
        today = self.today.summary(now)
        if nearest and nearest['dist_km'] <= c['near_km']:
            if self.view != 'nearest' or self.focus != nearest['id']:
                self.view, self.view_since, self.focus = 'nearest', now, nearest['id']
            self.quiet_since = None
        elif self.view == 'nearest' and now - self.view_since < c['hold_s']:
            pass
        else:
            # Ist lange nichts in der Nähe, zeigt die Tagesseite, was heute vorbeikam
            quiet = bool(self.t_ok) and not (airborne and airborne[0]['dist_km'] <= c['quiet_km'])
            self.quiet_since = (self.quiet_since or now) if quiet else None
            idle = quiet and now - self.quiet_since >= c['quiet_s'] and today['count']
            self.view, self.focus = 'today' if idle else 'radar', None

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
            'count': sum(not k['ground'] for k in contacts), 'contacts': contacts, 'nearest': detail,
            'selected': chosen, 'today': today,
        }

    async def _detail(self, k: dict, now: float, wait: float = 0) -> dict:
        c = self.cfg
        a = k['_raw']
        al = names.airline_icao(k['cs'])
        kr, ka = ('route', k['cs']), ('aircraft', k['id'])
        missing = [q for q in ([kr] if al else []) + [ka] if q not in self.known]
        if missing:
            await self._enrich(missing, wait if self.running else ENRICH_WAIT_S)
        legs = self.known.get(kr) if al else None
        info = self.known.get(ka) or {}
        if not names.type_fits(info.get('type_icao'), k['gs_kmh']):
            info = {}
        typ = k['type'] or info.get('type_icao')
        reg = k['reg'] or info.get('reg')
        fallback = ' '.join(x for x in (info.get('manufacturer'), info.get('type')) if x) or None
        brg = geo.bearing_deg(c['lat'], c['lon'], a['lat'], a['lon'])
        look_dir, look_up = look(geo.sector(brg), k['dist_km'], k['alt_m'], c['elev_m'], bool(k.get('ground')))
        d = {
            'id': k['id'], 'cs': k['cs'], 'flight': k['cs'], 'airline': None, 'airline_icao': al,
            'type': names.type_name(typ, fallback), 'type_icao': typ, 'reg': reg,
            'heli': k['heli'], 'operator': info.get('owner'),
            'alt_m': k['alt_m'], 'trend': k['trend'], 'gs_kmh': k['gs_kmh'],
            'dist_km': k['dist_km'], 'dir': geo.sector(brg), 'bearing': round(brg), 'trk': k['trk'],
            'look_dir': look_dir, 'look_up': look_up,
            'kind': 'noroute', 'from': None, 'to': None, 'route_note': None,
            'elapsed_min': None, 'remaining_min': None, 'progress': None, 'dep_clock': None, 'arr_clock': None,
            'estimated': True, 'to_km': None, 'first': self.today.hint(k['id'], now),
        }
        if al and kr not in self.known:
            d['route_note'] = 'Route wird gesucht'
        if legs:
            rt = next((r for r in legs if route_fits(r, a)), None)
            if not rt:
                d['route_note'] = 'Route unplausibel, ausgeblendet'
                if hasattr(self.src, 'route_rejected'):
                    self.src.route_rejected(k['cs'])
            else:
                o, de = rt['origin'], rt['destination']
                d['kind'] = 'route'
                fl = rt.get('flight') or ''
                iata = ((rt.get('airline') or {}).get('iata') or '').upper()
                # adsbdb liefert teils unvollständige Flugnummern (z. B. «6FQ» statt «V7…»): dann Rufzeichen
                d['flight'] = fl if iata and fl.upper().startswith(iata) and len(fl) > len(iata) else k['cs']
                d['airline'] = (rt.get('airline') or {}).get('name')
                d['from'] = {'iata': o.get('iata') or (o.get('icao') or '')[-3:], 'city': names.city(o.get('iata'), o.get('municipality'))}
                d['to'] = {'iata': de.get('iata') or (de.get('icao') or '')[-3:], 'city': names.city(de.get('iata'), de.get('municipality'))}
                d_from = geo.dist_km(o['lat'], o['lon'], a['lat'], a['lon'])
                d['to_km'] = round(geo.dist_km(c['lat'], c['lon'], de['lat'], de['lon']))     # ab Standort, nicht ab Flugzeug
                d_to = geo.dist_km(a['lat'], a['lon'], de['lat'], de['lon'])
                cruise = names.cruise_kmh(typ or '', k['heli'])
                gs = max(k['gs_kmh'] or cruise, 250)
                el = d_from / cruise * 60 + 10           # Zuschlag Rollen und Steigflug
                rem = d_to / gs * 60 + (8 if d_to > 40 else 3)  # Zuschlag Anflug
                d['elapsed_min'], d['remaining_min'] = round(el), round(rem)
                d['progress'] = round(el / (el + rem), 3)
                d['dep_clock'] = fmt_hm(now - el * 60)
                d['arr_clock'] = fmt_hm(now + rem * 60)
        if not d['airline']:
            d['airline'] = info.get('owner')
        # Logo-Code statt nur Rufzeichen-Airline: so bekommt auch ein Rega-Heli ohne SAZ-Rufzeichen seine Farben
        lc = names.logo_code(al, info.get('owner'), typ)
        d['img'] = resolve_img(reg, lc, typ)
        op = names.operator_icao(al, info.get('owner'), typ)
        if op:      # Helvetic im Auftrag von Swiss: gezeigt wird, wer fliegt
            d['airline'] = info.get('owner') or names.AIRLINE_SHORT[op]
        full = d['airline']
        # Nur wer sicher eine Airline ist, kein Halter: zählt für «zum ersten Mal gesehen»
        d['carrier'] = (names.AIRLINE_SHORT.get(op or al or '') or (full if d['kind'] == 'route' else None)) if al else None
        d['airline_short'] = names.AIRLINE_SHORT.get(op or al or '', full) if d['kind'] == 'route' else full
        # Logo auch ohne Route, sobald Airline oder ein bekannter Halter (Rega, Pilatus-Werkflug) feststeht
        d['logo'] = f'/api/v1/logo/{lc}.svg' if lc else None
        return d

    def stats(self) -> list[dict]:
        """Kombinationen aus Airline und Typ nach Häufigkeit, mit der Livery-Stufe, die heute greift."""
        out = []
        for combo, hexes in self.combos.items():
            al, typ = combo.split('_', 1)
            img = resolve_img(None, None if al == '---' else names.logo_code(al, None, typ), typ)
            out.append({'combo': combo, 'aircraft': len(hexes), 'stage': img['stage'] if img else None})
        out.sort(key=lambda r: -r['aircraft'])
        return out
