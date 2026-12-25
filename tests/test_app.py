import asyncio
import importlib
import xml.etree.ElementTree as ET

import pytest
from fastapi.testclient import TestClient

from app import geo, names, state, today
from app.demo import DemoSource
from app.store import Store

ERST = (46.8189, 8.6503)


def test_xy_altdorf():
    # Altdorf liegt knapp 7 km nördlich von Erstfeld
    x, y = geo.xy_km(*ERST, 46.8806, 8.6442)
    assert -0.7 < x < -0.2 and 6.6 < y < 7.1


def test_sector():
    assert geo.sector(0) == 'N' and geo.sector(44) == 'NO' and geo.sector(181) == 'S' and geo.sector(316) == 'NW'


def test_altitude_gps_and_baro():
    assert state.altitude_m({'alt_geom': 10000, 'alt_baro': 9800}, 1013.25) == pytest.approx(3048 - 49, abs=1)
    # ohne GPS: Druckhöhe + (QNH - 1013,25) * 8,3 m
    assert state.altitude_m({'alt_baro': 10000}, 1023.25) == pytest.approx(3048 + 83, abs=1)
    assert state.altitude_m({'alt_baro': 'ground'}, 1013) is None


def test_trend():
    assert state.trend({'geom_rate': 800}) == 'steigt'
    assert state.trend({'baro_rate': -1200}) == 'sinkt'
    assert state.trend({'geom_rate': 100}) == 'reiseflug'


def test_cross_track_route_zrh_fco():
    xt, at = geo.cross_track_km(47.4647, 8.5492, 41.8003, 12.2389, *ERST)
    assert xt < 40 and 50 < at < 120


def test_city_names():
    assert names.city('MXP', 'Ferno') == 'Mailand'
    assert names.city(None, 'Geneva') == 'Genf'
    assert names.city('XXX', 'Somewhere') == 'Somewhere'


def test_resolve_img_stages():
    assert state.resolve_img('HB-JCA', 'SWR', 'BCS3')['stage'] == 2
    assert state.resolve_img(None, 'KLM', 'B738')['stage'] == 5
    assert state.resolve_img(None, None, 'BR23') is None


def test_in_window():
    assert state.in_window('00:30', '00:00', '06:00') and not state.in_window('06:00', '00:00', '06:00')
    assert state.in_window('23:30', '22:00', '06:00') and state.in_window('05:59', '22:00', '06:00')


def test_demo_state():
    t = state.Tracker('erstfeld', DemoSource(*ERST), 0)
    s = asyncio.run(t.state())
    assert s['count'] > 3 and s['source'] == 'demo'
    assert sum(c['label'] for c in s['contacts']) <= 5
    n = s['nearest']
    airborne = [c for c in s['contacts'] if not c['ground']]
    assert n and n['dir'] in geo.DIRS and n['dist_km'] == min(c['dist_km'] for c in airborne)
    if n['kind'] == 'route':
        assert n['from']['city'] and n['to']['city'] and n['remaining_min'] > 0


def _client(monkeypatch, key=''):
    monkeypatch.setenv('DATA_SOURCE', 'demo')
    monkeypatch.setenv('ACCESS_KEY', key)
    from app import main
    importlib.reload(main)
    return TestClient(main.app)


def test_api_open(monkeypatch):
    c = _client(monkeypatch)
    assert c.get('/healthz').json()['ok']
    s = c.get('/api/v1/state').json()
    assert s['v'] == 1 and 'contacts' in s
    r = c.get('/api/v1/img/A223_SWR.svg?reg=HB-JCA')
    assert r.status_code == 200 and 'HB-JCA' in r.text and '@@REG@@' not in r.text
    assert c.get('/api/v1/img/../main.svg').status_code == 404
    assert c.get('/api/v1/config').json()['near_km'] == 15.0


def test_api_key(monkeypatch):
    c = _client(monkeypatch, 'geheim123')
    assert c.get('/api/v1/state').status_code == 401
    assert c.get('/api/v1/state', headers={'Authorization': 'Bearer geheim123'}).status_code == 200
    assert c.get('/healthz').status_code == 200
    r = c.get('/preview?key=geheim123', follow_redirects=False)
    assert r.status_code == 303 and 'fr_key' in r.headers.get('set-cookie', '')


def test_live_source_parsing():
    """Antworten im Format von adsb.lol, adsbdb und aviationweather.gov (nachgebildet, ohne Netz)."""
    import httpx
    from app.sources import LiveSource

    def handler(req: httpx.Request):
        u = str(req.url)
        if 'vrs-standing-data' in u:
            return httpx.Response(404)
        if 'adsb.lol' in u:
            return httpx.Response(200, json={'now': 1765372800000, 'ac': [
                {'hex': '4b1a01', 'flight': 'SWR1730 ', 'r': 'HB-JCA', 't': 'BCS3', 'category': 'A3',
                 'lat': 46.88, 'lon': 8.62, 'alt_baro': 24000, 'alt_geom': 24300, 'gs': 430, 'track': 154,
                 'geom_rate': 1800, 'seen_pos': 1.2},
                {'hex': '4b0000', 'flight': 'HBZZZ', 'r': 'HB-ZZZ', 't': 'EC35', 'category': 'A7',
                 'lat': 46.70, 'lon': 8.70, 'alt_baro': 'ground', 'seen_pos': 3}]})
        if '/v0/callsign/SWR1730' in u:
            return httpx.Response(200, json={'response': {'flightroute': {
                'callsign': 'SWR1730', 'callsign_iata': 'LX1730',
                'airline': {'name': 'Swiss International Air Lines', 'icao': 'SWR', 'iata': 'LX'},
                'origin': {'iata_code': 'ZRH', 'icao_code': 'LSZH', 'municipality': 'Zurich', 'latitude': 47.4647, 'longitude': 8.5492},
                'destination': {'iata_code': 'FCO', 'icao_code': 'LIRF', 'municipality': 'Rome', 'latitude': 41.8003, 'longitude': 12.2389}}}})
        if '/v0/aircraft/' in u:
            return httpx.Response(200, json={'response': {'aircraft': {
                'registration': 'HB-JCA', 'icao_type': 'BCS3', 'type': 'A220-300', 'manufacturer': 'Airbus',
                'registered_owner': 'Swiss International Air Lines'}}})
        if 'aviationweather' in u:
            return httpx.Response(200, json=[{'icaoId': 'LSZH', 'altim': 1021}])
        return httpx.Response(404, json={'response': 'unknown callsign'})

    src = LiveSource()
    src.http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    t = state.Tracker('erstfeld', src, 0)
    s = asyncio.run(t.state())
    assert s['count'] == 1 and len(s['contacts']) == 2 and s['qnh'] == 1021     # am Boden zählt nicht mit
    n = s['nearest']
    assert n['cs'] == 'SWR1730' and n['flight'] == 'LX1730' and n['kind'] == 'route'
    assert n['from'] == {'iata': 'ZRH', 'city': 'Zürich'} and n['to'] == {'iata': 'FCO', 'city': 'Rom'}
    assert n['type'] == 'Airbus A220-300' and n['img']['stage'] == 2 and n['trend'] == 'steigt'
    assert n['airline_short'] == 'Swiss' and n['logo'] == '/api/v1/logo/SWR.svg'
    assert n['alt_m'] == round((24300 * 0.3048 - 49) / 10) * 10
    heli = [c for c in s['contacts'] if c['id'] == '4b0000'][0]
    assert heli['ground'] and heli['heli'] and not heli['label']


def test_logo(monkeypatch):
    c = _client(monkeypatch)
    r = c.get('/api/v1/logo/SWR.svg')
    assert r.status_code == 200 and '<svg' in r.text
    r = c.get('/api/v1/logo/GES.svg')
    assert r.status_code == 200 and 'GES' in r.text  # kein Logo vorhanden: Ersatz mit Code
    assert c.get('/api/v1/logo/PILATUS.svg').status_code == 200
    assert c.get('/api/v1/logo/x1.svg').status_code == 404
    assert c.get('/api/v1/logo/ABCD.svg').status_code == 404


def test_logo_code():
    from app.names import logo_code
    assert logo_code('SWR', 'Pilatus Flugzeugwerke AG') == 'SWR'  # Airline-Rufzeichen geht vor
    assert logo_code(None, 'Pilatus Flugzeugwerke AG') == 'PILATUS'
    assert logo_code(None, 'Jet Aviation AG') is None  # fremde Pilatus: kein Pilatus-Logo
    assert logo_code(None, 'Schweizerische Rettungsflugwacht (Rega)') == 'SAZ'
    assert logo_code(None, 'Regatta Charter GmbH') is None
    assert logo_code(None, None) is None


def test_logo_without_route():
    t = state.Tracker('erstfeld', DemoSource(*ERST), 0)
    n = asyncio.run(t.state())
    src = t.src
    by_cs = {}
    for cs in ('SAZ21', 'HBFXA', 'HBCXY'):
        hx = next(h for h, f in src.tracks.items() if f['cs'] == cs)
        k = {'id': hx, 'cs': cs, 'type': None, 'reg': None, 'heli': False, 'alt_m': 1000, 'trend': 'gleich',
             'gs_kmh': 200, 'dist_km': 5.0, 'trk': 0, '_raw': {'lat': ERST[0], 'lon': ERST[1]}}
        by_cs[cs] = asyncio.run(t._detail(k, 0))
    assert by_cs['SAZ21']['kind'] == 'noroute' and by_cs['SAZ21']['logo'] == '/api/v1/logo/SAZ.svg'
    assert by_cs['HBFXA']['logo'] == '/api/v1/logo/PILATUS.svg'
    assert by_cs['HBCXY']['logo'] is None


def test_rega_h145_profile():
    img = state.resolve_img('HB-ZQA', 'SAZ', 'EC45')
    assert img['stage'] == 4 and img['url'].startswith('/api/v1/img/H145_REGA.svg')
    assert state.resolve_img(None, None, 'EC45')['url'] == '/api/v1/img/H145_NEUTRAL.svg'
    # Rega-Farben gibt es nur für die H145: andere Typen fallen auf neutral zurück
    assert state.resolve_img(None, 'SAZ', 'PC24')['url'] == '/api/v1/img/PC24_NEUTRAL.svg'


def test_h145_svg(monkeypatch):
    c = _client(monkeypatch)
    r = c.get('/api/v1/img/H145_REGA.svg?reg=HB-ZQA')
    assert r.status_code == 200 and 'HB-ZQA' in r.text and '@@REG@@' not in r.text


def test_gezeichnete_liveries():
    from app import names, state
    from app.main import PROFILE_RE
    img = state.resolve_img('EI-DYZ', 'RYR', 'B738')
    assert img['stage'] == 2 and img['url'] == '/api/v1/img/B738_RYR.svg?reg=EI-DYZ'
    # Ryanairs A320 gehören Lauda: keine Ryanair-Bemalung
    assert state.resolve_img(None, 'RYR', 'A320')['stage'] == 5
    assert state.resolve_img(None, 'EJU', 'A320')['url'] == '/api/v1/img/A320_EASYJET.svg'
    # Austrian teilt nur die einfachen Farben mit Swiss, nicht den Schriftzug
    assert state.resolve_img(None, 'SWR', 'A320')['url'] == '/api/v1/img/A320_SWISS.svg'
    assert state.resolve_img(None, 'AUA', 'A320')['url'] == '/api/v1/img/A320_SWR.svg'
    # Typ ohne gezeichnete Livery: einfache Farben
    assert state.resolve_img(None, 'SWR', 'E290')['stage'] == 4
    for scheme in set(names.LIVERY_BY_AIRLINE.values()):
        files = list(state.PROFILE_DIR.glob(f'*_{scheme}.svg'))
        assert files, scheme
        for f in files:
            svg = f.read_text(encoding='utf-8')
            ET.fromstring(svg)
            assert PROFILE_RE.match(f.stem) and svg.count('@@REG@@') == 1, f.name


def test_weitere_rufzeichen():
    from app import names, state
    assert names.logo_code('RGA', None) == 'SAZ' and names.logo_code('WMT', None) == 'WZZ'
    assert names.logo_code('SWR', None) == 'SWR'
    t = state.Tracker('erstfeld', None)
    t.combos['RGA_EC45'] = {'4b3305'}
    t.combos['WMT_A21N'] = {'4d2000'}
    assert {r['combo']: r['stage'] for r in t.stats()} == {'RGA_EC45': 4, 'WMT_A21N': 2}


def test_neue_profile():
    import json
    from app import names, state
    from app.main import PROFILE_RE
    meta = json.loads((state.PROFILE_DIR / 'profiles.json').read_text(encoding='utf-8'))
    # jedes zugeordnete Profil hat eine neutrale Zeichnung und Masse
    for icao, prof in names.PROFILE_BY_TYPE.items():
        f = state.PROFILE_DIR / f'{prof}_NEUTRAL.svg'
        assert f.exists() and prof in meta, icao
    for prof in ('BCS1', 'E195', 'B737', 'B788', 'B78X', 'A332', 'PC12', 'H125',
                 'C152', 'C172', 'C182', 'P28A', 'DV20', 'DA40', 'DA42', 'SR22', 'DR40'):
        for f in state.PROFILE_DIR.glob(f'{prof}_*.svg'):
            svg = f.read_text(encoding='utf-8')
            ET.fromstring(svg)
            assert PROFILE_RE.match(f.stem) and svg.count('@@REG@@') == 1, f.name
            assert meta[prof]['name'] in svg, f.name
    assert state.resolve_img(None, 'SWR', 'BCS1')['url'] == '/api/v1/img/BCS1_SWISS.svg'
    assert state.resolve_img(None, 'BAW', 'B78X')['url'] == '/api/v1/img/B78X_BAW.svg'
    assert state.resolve_img(None, 'AUA', 'E195')['url'] == '/api/v1/img/E195_SWR.svg'
    assert state.resolve_img(None, None, 'AS50')['url'] == '/api/v1/img/H125_NEUTRAL.svg'
    assert state.resolve_img(None, 'ALE', 'PC12')['stage'] == 5
    # Privatflugzeuge: Kennzeichen auf dem Rumpf, eigener Name, langsame Reisegeschwindigkeit
    assert state.resolve_img('HB-CXY', None, 'C172')['url'] == '/api/v1/img/C172_NEUTRAL.svg?reg=HB-CXY'
    assert state.resolve_img('HB-KIA', None, 'S22T')['url'] == '/api/v1/img/SR22_NEUTRAL.svg?reg=HB-KIA'
    for icao in ('C150', 'C152', 'C172', 'C182', 'P28A', 'P28B', 'DV20', 'DA40', 'DA42', 'SR20', 'SR22', 'S22T', 'DR40'):
        assert icao in names.PROFILE_BY_TYPE and icao in names.TYPE_NAMES and names.cruise_kmh(icao, False) == 230, icao
    # Werkslivery nur ohne Airline und mit Schweizer Kennzeichen
    assert state.resolve_img('HB-FXA', None, 'PC12')['url'] == '/api/v1/img/PC12_PILATUS.svg?reg=HB-FXA'
    assert state.resolve_img('A-102', None, 'PC21')['url'] == '/api/v1/img/PC21_LUFTWAFFE.svg?reg=A-102'
    assert state.resolve_img('A54-001', None, 'PC21')['stage'] == 5
    assert state.resolve_img('N412PC', None, 'PC12')['stage'] == 5
    assert state.resolve_img('HB-FXA', 'ALE', 'PC12')['stage'] == 5


def _ap(iata, icao, lat, lon):
    return {'iata': iata, 'icao': icao, 'location': iata, 'lat': lat, 'lon': lon}


ZRH, MUC = _ap('ZRH', 'LSZH', 47.4647, 8.5492), _ap('MUC', 'EDDM', 48.3538, 11.7861)
MXP, CPH = _ap('MXP', 'LIMC', 45.6306, 8.7281), _ap('CPH', 'EKCH', 55.6179, 12.656)
MAN, FRA = _ap('MAN', 'EGCC', 53.3537, -2.275), _ap('FRA', 'EDDF', 50.0333, 8.5706)


def test_route_fits_richtung():
    ac = {'lat': ERST[0], 'lon': ERST[1], 'track': 190}
    assert state.route_fits({'origin': CPH, 'destination': MXP}, ac)
    assert not state.route_fits({'origin': MXP, 'destination': CPH}, ac)
    assert state.route_fits({'origin': MXP, 'destination': CPH}, {**ac, 'track': None})   # ohne Kurs nur die Lage
    assert state.route_fits({'origin': ZRH, 'destination': MUC}, {**ac, 'track': 250})    # kurz nach dem Start
    assert not state.route_fits({'origin': MAN, 'destination': FRA}, ac)
    assert not state.route_fits({'origin': None, 'destination': FRA}, ac)


def _route_source(stops, db):
    """LiveSource mit nachgebildeten Routen: stops von adsb.lol, db = (Flugnummer, Start, Ziel) von adsbdb."""
    import httpx
    from app.sources import LiveSource
    calls = []

    def handler(req):
        u = str(req.url)
        calls.append(u)
        if 'vrs-standing-data' in u and stops:
            return httpx.Response(200, json={'_airports': stops})
        if 'adsbdb' in u and db:
            def ap(a):
                return {'iata_code': a['iata'], 'icao_code': a['icao'], 'latitude': a['lat'], 'longitude': a['lon']}
            return httpx.Response(200, json={'response': {'flightroute': {
                'callsign_iata': db[0], 'airline': {'name': 'Lufthansa', 'icao': 'DLH', 'iata': 'LH'},
                'origin': ap(db[1]), 'destination': ap(db[2])}}})
        return httpx.Response(404)
    src = LiveSource()
    src.http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    return src, calls


def _pairs(legs):
    return [(r['origin']['iata'], r['destination']['iata'], r['flight']) for r in legs]


def test_route_quellen():
    # verschiedene Strecken: adsb.lol zuerst, ohne die Flugnummer der anderen Strecke, aber mit Airline
    src, calls = _route_source([ZRH, MUC], ('LH1', MAN, FRA))
    legs = asyncio.run(src.route('DLH8EK'))
    assert _pairs(legs) == [('ZRH', 'MUC', None), ('MAN', 'FRA', 'LH1')] and legs[0]['airline']['iata'] == 'LH'
    assert any(u.endswith('/routes/DL/DLH8EK.json') for u in calls)
    # gleiche Strecke: nur einmal, mit Flugnummer
    assert _pairs(asyncio.run(_route_source([ZRH, MUC], ('LH1', ZRH, MUC))[0].route('DLH8EK'))) == [('ZRH', 'MUC', 'LH1')]
    # nur eine der Quellen, Zwischenlandung, gar keine
    assert _pairs(asyncio.run(_route_source(None, ('LH1', ZRH, MUC))[0].route('DLH8EK'))) == [('ZRH', 'MUC', 'LH1')]
    assert _pairs(asyncio.run(_route_source([MAN, ZRH, MUC], None)[0].route('DLH8EK'))) == [
        ('MAN', 'ZRH', None), ('ZRH', 'MUC', None)]
    assert asyncio.run(_route_source(None, None)[0].route('DLH8EK')) == []


def test_route_unplausibel_frueher_neu():
    import time
    from app.sources import ROUTE_RETRY_S
    src, calls = _route_source([MAN, FRA], ('LH1', MAN, FRA))
    t = state.Tracker('erstfeld', src, 0)
    k = {'id': '3c0000', 'cs': 'DLH8EK', 'type': 'A320', 'reg': None, 'heli': False, 'alt_m': 9000,
         'trend': 'reiseflug', 'gs_kmh': 800, 'dist_km': 0.0, 'trk': 87,
         '_raw': {'lat': ERST[0], 'lon': ERST[1], 'track': 87}}
    d = asyncio.run(t._detail(k, 0))
    assert d['kind'] == 'noroute' and d['route_note'] == 'Route unplausibel, ausgeblendet'
    exp = [src.cache._d[(kind, 'DLH8EK')][0] for kind in ('stops', 'route')]
    assert all(e <= time.time() + ROUTE_RETRY_S for e in exp)
    asyncio.run(t._detail(k, 0))   # weitere Aufrufe schieben den Ablauf nicht hinaus
    assert exp == [src.cache._d[(kind, 'DLH8EK')][0] for kind in ('stops', 'route')]


def test_helvetic_fuer_swiss():
    img = state.resolve_img('HB-AZL', names.logo_code('SWR', 'Helvetic Airways', 'E295'), 'E295')
    assert img['stage'] == 2 and img['url'] == '/api/v1/img/E295_HELVETIC.svg?reg=HB-AZL'
    assert names.logo_code('SWR', None, 'E290') == 'OAW'      # Halter noch nicht geladen
    assert names.logo_code('OAW', None) == 'OAW'
    assert names.logo_code('SWR', 'Swiss International Air Lines', 'BCS3') == 'SWR'
    assert names.logo_code('SWR', None, 'A320') == 'SWR' and names.logo_code('AUA', None, 'E295') == 'AUA'
    assert (state.HERE / 'logos' / 'OAW.svg').is_file()

    # ganzer Flug wie SWR3KT: Route von adsb.lol, Name und Logo von Helvetic, Rufzeichen bleibt
    src, _ = _route_source([MXP, ZRH], ('LX3KT', MAN, FRA))
    t = state.Tracker('erstfeld', src, 0)
    t.known[('aircraft', '4b0295')] = {'owner': 'Helvetic Airways', 'reg': 'HB-AZL', 'type_icao': 'E295'}
    k = {'id': '4b0295', 'cs': 'SWR3KT', 'type': 'E295', 'reg': 'HB-AZL', 'heli': False, 'alt_m': 6020, 'trend': 'sinkt',
         'gs_kmh': 699, 'dist_km': 23.0, 'trk': 353, '_raw': {'lat': 47.0, 'lon': 8.78, 'track': 353}}
    d = asyncio.run(t._detail(k, 0))
    assert (d['kind'], d['from']['iata'], d['to']['iata']) == ('route', 'MXP', 'ZRH')
    assert d['airline'] == 'Helvetic Airways' and d['airline_short'] == 'Helvetic' and d['cs'] == 'SWR3KT'
    assert d['logo'] == '/api/v1/logo/OAW.svg'


def test_angetipptes_flugzeug(monkeypatch):
    c = _client(monkeypatch)
    s = c.get('/api/v1/state').json()
    assert s['selected'] is None
    far = s['contacts'][-1]
    assert far['id'] != s['nearest']['id']
    r = c.get('/api/v1/state', params={'sel': far['id']}).json()
    n = r['selected']
    assert n['id'] == far['id'] and n['cs'] == far['cs'] and n['dir'] and 'img_bin' in n and 'logo_bin' in n
    assert r['nearest']['id'] == s['nearest']['id'] and r['view'] == s['view']   # die Automatik bleibt für alle gleich
    r = c.get('/api/v1/state', params={'sel': s['nearest']['id']}).json()
    assert r['selected'] == r['nearest']
    for bad in ('', 'gibtsnicht', '../x'):
        assert c.get('/api/v1/state', params={'sel': bad}).json()['selected'] is None


def test_angetipptes_flugzeug_laedt_route(monkeypatch):
    """Ausserhalb des Nahbereichs kommt die Route erst auf Anfrage und bleibt geladen, solange gefragt wird."""
    monkeypatch.setattr(state, 'ENRICH_KM', 0)

    class Fixed(DemoSource):       # immer dieselben Positionen, unabhängig von der Uhrzeit
        def _pos(self, t, now):
            return super()._pos(t, 0)

    async def go():
        t = state.Tracker('erstfeld', Fixed(*ERST), 0.5)
        t.start()
        s = await t.state()
        far = next(c for c in reversed(s['contacts']) if c['cs'][:3] in ('SWR', 'DLH', 'KLM', 'EZS') and c['id'] != s['nearest']['id'])
        key = ('route', far['cs'])
        before = key in t.known
        n = (await t.state(far['id']))['selected']
        await t._fetch()
        kept = key in t.known
        t.selected[far['id']] -= state.SELECT_KEEP_S + 1
        await t._fetch()
        after = key in t.known
        await t.stop()
        return before, n, kept, after
    before, n, kept, after = asyncio.run(go())
    assert not before and n['from'] and n['to'] and kept and not after


def test_wohin_schauen():
    def look(d, alt, **kw):
        return state.look('W', d, alt, 472, **kw)
    assert look(2.0, 11000) == ('Fast senkrecht', 'über dir')
    assert look(8.2, 11000) == ('Im Westen', 'hoch am Himmel')
    assert look(20, 11000) == ('Im Westen', 'halbhoch am Himmel')
    assert look(50, 9000) == ('Im Westen', 'tief, oft hinter den Bergen')
    assert look(3.0, 900) == ('Im Westen', 'tief am Himmel')           # Helikopter im Tal
    assert look(8.2, None) == ('Im Westen', '')
    assert look(71, None, ground=True) == ('Im Westen', 'am Boden')
    assert set(state.DIR_TEXT) == set(geo.DIRS)


class _Flug:
    """Ein easyJet-Airbus, den die Datenbank für eine DA42 hält (so gesehen am 25.12.2026)."""
    name = 'live'

    def __init__(self, info=None, **ac):
        self.info = info
        self.ac = {'hex': '440259', 'flight': 'EJU42UJ ', 'r': 'OE-FPV', 't': 'DA42', 'lat': 46.9, 'lon': 8.6,
                   'alt_geom': 30000, 'gs': 520, 'track': 155, 'seen_pos': 0, **ac}

    async def positions(self, *_):
        import time
        return [self.ac], time.time()

    async def route(self, cs):
        return []

    async def aircraft(self, hex_id):
        return self.info

    async def qnh(self, station):
        return None


def _state(src):
    t = state.Tracker('erstfeld', src, 0)
    return asyncio.run(t.state()), t


def test_typ_passt_nicht_zum_tempo():
    falsch = {'reg': 'OE-FPV', 'type_icao': 'DA42', 'type': 'DA-42', 'manufacturer': 'Diamond', 'owner': 'Flugschule'}
    s, t = _state(_Flug(falsch))
    n = s['nearest']
    assert n['type'] == 'Unbekannter Typ' and n['type_icao'] is None and n['img'] is None
    assert n['reg'] is None and n['operator'] is None                  # gehören zum anderen Flugzeug
    assert n['logo'] == '/api/v1/logo/EJU.svg' and s['contacts'][0]['type'] is None
    assert not t.combos                                                # auch nicht in der Statistik
    # Weiss die zweite Quelle es besser, gilt deren Eintrag
    n = _state(_Flug({'reg': 'OE-LQA', 'type_icao': 'A319', 'owner': 'easyJet Europe'}))[0]['nearest']
    assert n['type_icao'] == 'A319' and n['reg'] == 'OE-LQA'
    # Eine echte DA42 bleibt eine DA42
    n = _state(_Flug(falsch, flight='OEFPV', gs=170))[0]['nearest']
    assert n['type_icao'] == 'DA42' and n['reg'] == 'OE-FPV'


def test_leeres_rufzeichen():
    s, _ = _state(_Flug(flight='@@@@@@@@', r='TC-LSZ', t='A21N'))
    assert s['contacts'][0]['cs'] == 'TC-LSZ' and s['nearest']['cs'] == 'TC-LSZ'
    assert _state(_Flug(flight='@@@@@@@@', r=None, t=None))[0]['contacts'][0]['cs'] == '440259'


# ---------- Heute über Erstfeld ----------
TAG = 1766660400.0         # 25.12.2025, 12:00 in Erstfeld


def _d(hx='4b1a01', **kw):
    """Einzelheiten, wie Tracker._detail() sie liefert."""
    return {'id': hx, 'cs': 'SWR288', 'flight': 'LX288', 'reg': 'HB-JNA', 'type': 'Boeing 777-300ER', 'type_icao': 'B77W', 'heli': False,
            'carrier': 'Swiss', 'airline_short': 'Swiss', 'dist_km': 8.0, 'kind': 'route', 'from': {'city': 'Zürich'},
            'to': {'city': 'Johannesburg'}, 'to_km': 8364, 'logo': '/api/v1/logo/SWR.svg',
            'img': {'url': '/api/v1/img/B77W_SWISS.svg?reg=HB-JNA'}, **kw}


def test_heute_zaehlt_ueberfluege(monkeypatch):
    monkeypatch.setattr(today.time, 'time', lambda: TAG)
    t = today.Today('erstfeld', 'Erstfeld')
    leer = t.summary(TAG)
    assert leer == {'count': 0, 'farthest': None, 'biggest': None, 'last': []}
    for i, km in enumerate((9.0, 3.0, 7.0)):                            # ein Vorbeiflug, dreimal gesehen
        t.seen(_d(dist_km=km), TAG + 10 * i)
    s = t.summary(TAG + 60)
    assert s['count'] == 1 and t.passes[0]['t'] == TAG + 10             # Zeit des kleinsten Abstands
    assert s['farthest'] == {'title': 'Johannesburg', 'sub': "8'364 km · LX 288 · Swiss"}
    assert s['biggest'] == {'title': 'Boeing 777-300ER', 'sub': '73,9 m lang · LX 288 · Swiss'}
    assert s['last'][0] == {'clock': '12:00', 'title': 'LX 288 · Swiss', 'type': 'Boeing 777-300ER', 'route': 'Zürich – Johannesburg', 'first': True,
                            'pic_bin': '/api/v1/bitmap/row.bin?img=B77W_SWISS&logo=SWR'}
    t.seen(_d(), TAG + 20 + today.GAP_S)                                # kurz weg: derselbe Überflug
    assert t.summary(TAG)['count'] == 1
    t.seen(_d(), TAG + 1000 + 2 * today.GAP_S)                          # später zurück: ein neuer
    assert t.summary(TAG)['count'] == 2
    # ohne Strecke, Helikopter zählen, sind aber nie das grösste Flugzeug
    heli = dict(kind='noroute', to=None, to_km=None, carrier='Rega', type='Airbus H145', type_icao='EC45', heli=True, cs='SAZ21', flight='SAZ21')
    for i in range(6):
        t.seen(_d(f'h{i}', **{'from': None}, **heli), TAG + 5000 + i)
    s = t.summary(TAG + 5010)
    assert s['count'] == 8 and len(s['last']) == 5 and s['last'][0]['title'] == 'SAZ21 · Rega' and s['last'][0]['route'] == ''
    assert s['biggest']['title'] == 'Boeing 777-300ER'
    # Um Mitternacht beginnt die Zählung neu
    morgen = today.midnight(TAG) + 86400
    assert t.summary(morgen + 1)['count'] == 0
    t.seen(_d('neu'), morgen + 3600)
    assert t.summary(morgen + 3600)['count'] == 1 and len(t.passes) == 1


def test_strecke_kommt_spaeter_und_bleibt():
    t = today.Today('erstfeld', 'Erstfeld')
    ohne = dict(kind='noroute', to=None, to_km=None, flight='SWR288', **{'from': None})
    t.seen(_d(**ohne), TAG)
    t.seen(_d(), TAG + 10)
    t.seen(_d(**ohne), TAG + 20)
    p = t.passes[0]
    assert len(t.passes) == 1 and p['route'] == 'Zürich – Johannesburg' and p['title'] == 'LX 288 · Swiss'
    t.seen(_d('4b4c24', cs='HBVSA', flight='HBVSA', reg='HB-VSA', carrier=None, airline_short=None, **{k: v for k, v in ohne.items() if k != 'flight'}), TAG)
    assert t.passes[1]['title'] == 'HB-VSA'


def test_groesstes_flugzeug():
    assert set(names.SIZE_M) <= set(names.TYPE_NAMES) and not set(names.SIZE_M) & names.HELI_TYPES
    def a(x): return names.SIZE_M[x][0] * names.SIZE_M[x][1]
    assert a('A388') > a('B748') > a('B77W') > a('A359') > a('A321') > a('PC12') > a('C172')


def test_zum_ersten_mal(monkeypatch, tmp_path):
    now = [TAG]
    monkeypatch.setattr('time.time', lambda: now[0])
    st = Store(str(tmp_path / 'x.sqlite3'))
    t = today.Today('erstfeld', 'Erstfeld', st)
    t.seen(_d(), TAG)
    assert t.hint('4b1a01', TAG) is None                                # erste Woche: nur merken
    now[0] = spaeter = TAG + today.LEARN_S + 60
    t = today.Today('erstfeld', 'Erstfeld', st)                         # überlebt einen Neustart
    t.seen(_d(), spaeter)
    assert t.hint('4b1a01', spaeter) is None
    a380 = dict(type='Airbus A380', type_icao='A388', carrier='Emirates')
    t.seen(_d('896001', **a380), spaeter)
    t.seen(_d('896001', **a380), spaeter + 10)
    assert t.hint('896001', spaeter + 10) == 'Zum ersten Mal über Erstfeld: Airbus A380 und Emirates'
    t = today.Today('erstfeld', 'Erstfeld', st)
    assert t.hint('896001', spaeter + 20) and t.summary(spaeter)['count'] == 2
    t.seen(_d('896002', **a380), spaeter + 30)                          # der zweite ist nichts Neues mehr
    assert t.hint('896002', spaeter + 30) is None and t.hint('fremd', spaeter) is None
    st.close()


def test_tagesseite_in_ruhigen_zeiten(monkeypatch):
    now = [TAG]
    monkeypatch.setattr('time.time', lambda: now[0])
    src = _Flug({'type_icao': 'A319', 'owner': 'easyJet Europe'}, t='A319')
    t = state.Tracker('erstfeld', src, 0)

    def view(lat, dt=1):
        now[0] += dt
        src.ac['lat'] = lat
        return asyncio.run(t.state())['view']
    assert view(47.4) == 'radar'                                        # weit weg, heute aber noch nichts zu zeigen
    assert view(47.4, 90) == 'radar'
    assert view(46.9) == 'nearest' and view(47.0, 30) == 'radar'
    assert view(47.4) == 'radar' and view(47.4, 30) == 'radar'          # erst nach einer Minute Ruhe
    assert view(47.4, 31) == 'today'
    assert view(47.0) == 'radar'                                        # 20 km: das Radar ist wieder interessant
    assert view(47.4) == 'radar' and view(47.4, 61) == 'today' and view(46.9) == 'nearest'
    n = asyncio.run(t.state())
    assert n['today']['count'] == 1 and n['nearest']['first'] == 'Zum ersten Mal über Erstfeld: Airbus A319 und easyJet'
    src.ac.update(hex='4b0001', alt_baro='ground')
    n = asyncio.run(t.state())
    assert n['today']['count'] == 1                                     # am Boden zählt nicht
