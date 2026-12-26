from pathlib import Path
"""Betrieb im Container: Hintergrundabruf, Speicher, Geräteschlüssel, Pixelbilder."""
import asyncio
import importlib
import logging
import struct
import time

import pytest
from fastapi.testclient import TestClient

from app import devices, render, state
from app.demo import DemoSource
from app.sources import TTLCache
from app.store import Store

ERST = (46.8189, 8.6503)


@pytest.fixture
def app_main(monkeypatch, tmp_path):
    monkeypatch.setenv('DATA_SOURCE', 'demo')
    monkeypatch.setenv('ACCESS_KEY', 'geheim123')
    monkeypatch.setenv('DATA_DIR', str(tmp_path))
    from app import main
    importlib.reload(main)
    yield main
    for k in ('DATA_DIR', 'ACCESS_KEY'):
        monkeypatch.delenv(k)
    importlib.reload(main)


# ---------- Hintergrundabruf ----------
class SlowExtras(DemoSource):
    """Positionen sofort, Routen und Flugzeugdaten hängen."""
    calls: list

    def __init__(self):
        super().__init__(*ERST)
        self.calls = []

    async def route(self, cs):
        self.calls.append(cs)
        await asyncio.sleep(30)

    async def aircraft(self, hex_id):
        await asyncio.sleep(30)


def test_state_does_not_wait_for_slow_source(monkeypatch):
    monkeypatch.setattr(state, 'ENRICH_WAIT_S', 0.05)

    async def go():
        src = SlowExtras()
        t = state.Tracker('erstfeld', src, 0.5)
        t.start()
        await t.state()
        t0 = time.time()
        for _ in range(20):
            s = await t.state()
        dur = time.time() - t0
        await asyncio.sleep(1.2)   # mehrere Abrufe später
        await t.state()
        calls = list(src.calls)
        await t.stop()
        return s, dur, calls
    s, dur, calls = asyncio.run(go())
    assert s['count'] > 3 and dur < 0.5
    assert len(calls) == len(set(calls))   # hängende Abfragen werden nicht doppelt gestartet


def test_poller_keeps_pace_and_stops_when_idle(monkeypatch):
    monkeypatch.setattr(state, 'IDLE_STOP_S', 1.0)

    class Count(DemoSource):
        n = 0

        async def positions(self, *a):
            Count.n += 1
            return await super().positions(*a)

    async def go():
        t = state.Tracker('erstfeld', Count(*ERST), 0.5)
        t.start()
        await asyncio.sleep(0.8)
        early = Count.n
        await asyncio.sleep(1.5)
        stopped = not t.running
        t.start()
        again = t.running
        await t.stop()
        return early, stopped, again
    early, stopped, again = asyncio.run(go())
    assert early == 2 and stopped and again


def test_poller_survives_source_errors():
    class Broken(DemoSource):
        async def positions(self, *a):
            raise RuntimeError('kaputt')

    async def go():
        t = state.Tracker('erstfeld', Broken(*ERST), 0.5)
        t.start()
        s = await t.state()
        alive = t.running
        await t.stop()
        return s, alive
    s, alive = asyncio.run(go())
    assert alive and s['count'] == 0 and 'kaputt' in s['error'] and s['data_age_s'] is None


# ---------- Speicher ----------
def test_cache_survives_restart(tmp_path):
    db = str(tmp_path / 'x.sqlite3')
    st = Store(db)
    c = TTLCache(st)
    c.put(('route', 'SWR1'), {'flight': 'LX1'}, 7200)
    c.put(('route', 'SWR2'), None, 7200)      # «keine Route» ist auch ein Ergebnis
    c.put(('route', 'SWR3'), None, 300)       # kurze Fehlersperre bleibt nur im Arbeitsspeicher
    st.combo_add('erstfeld', 'SWR_BCS3', '4b1a01')
    st.close()
    st = Store(db)
    c = TTLCache(st)
    assert c.get(('route', 'SWR1')) == (True, {'flight': 'LX1'})
    assert c.get(('route', 'SWR2')) == (True, None)
    assert c.get(('route', 'SWR3')) == (False, None)
    assert state.Tracker('erstfeld', DemoSource(*ERST), 10, st).stats()[0]['combo'] == 'SWR_BCS3'
    st.close()


# ---------- Geräteschlüssel ----------
def test_device_key(app_main):
    key = app_main.store.device_add('display-1')
    h = {'Authorization': f'Bearer {key}'}
    with TestClient(app_main.app) as c:
        assert c.get('/api/v1/state', headers=h).status_code == 200
        assert c.get('/preview', headers=h).status_code == 401          # nur API
        assert c.get(f'/api/v1/state?key={key}').status_code == 401     # nur im Header
        assert c.get('/api/v1/devices', headers=h).status_code == 403
        assert c.post('/api/v1/heartbeat', headers=h, json={'fw': '0.1'}).json()['device'] == 'display-1'
        assert c.post('/api/v1/heartbeat', headers=h, content=b'x' * 5000).status_code == 413
        d = c.get('/api/v1/devices', headers={'Authorization': 'Bearer geheim123'}).json()['devices']
        assert d[0]['name'] == 'display-1' and d[0]['last_body'] == {'fw': '0.1'} and d[0]['age_s'] < 5
        assert app_main.store.device_remove('display-1')
        assert c.get('/api/v1/state', headers=h).status_code == 401


def test_device_cli(monkeypatch, tmp_path, capsys):
    monkeypatch.delenv('DATA_DIR', raising=False)
    assert devices.main(['add', 'display-1']) == 1
    monkeypatch.setenv('DATA_DIR', str(tmp_path))
    assert devices.main(['add', 'display-1']) == 0
    key = capsys.readouterr().out.strip().splitlines()[-1]
    st = Store(str(tmp_path / 'flugradar.sqlite3'))
    assert st.device_by_key(key) == 'display-1' and st.device_by_key('') is None
    st.close()
    assert key.encode() not in (tmp_path / 'flugradar.sqlite3').read_bytes()
    assert devices.main(['add', 'display-1']) == 1      # gibt es schon
    assert devices.main(['remove', 'display-1']) == 0
    assert devices.main(['remove', 'display-1']) == 1


@pytest.mark.parametrize('scheme,secure', [('http', False), ('https', True)])
def test_login_link(app_main, scheme, secure):
    c = TestClient(app_main.app, base_url=f'{scheme}://radar.test')
    r = c.get('/preview?key=geheim123', follow_redirects=False)
    assert ('secure' in r.headers['set-cookie'].lower()) is secure
    assert c.get('/preview').status_code == 200         # Cookie gilt auf beiden Wegen


def test_key_not_in_access_log(app_main):
    rec = logging.LogRecord('uvicorn.access', 20, '', 0, '%s %s', ('GET', '/preview?a=1&key=geheim123&b=2'), None)
    for f in logging.getLogger('uvicorn.access').filters:
        f.filter(rec)
    assert rec.getMessage() == 'GET /preview?a=1&key=***&b=2'


# ---------- Pixelbilder ----------
def test_rgb565_encoding():
    from PIL import Image
    img = Image.new('RGB', (2, 1))
    img.putpixel((0, 0), (255, 0, 0))
    img.putpixel((1, 0), (8, 252, 16))
    b = render.encode(img, 'bin')
    assert struct.unpack('<BBHHHHH', b[:12]) == (0x19, 0x12, 0, 2, 1, 4, 0)
    assert struct.unpack('<2H', b[12:]) == (0xF800, (1 << 11) | (63 << 5) | 2)


def test_bitmaps(app_main):
    with TestClient(app_main.app, headers={'Authorization': 'Bearer geheim123'}) as c:
        r = c.get(c.get('/api/v1/config').json()['map_bin'])
        assert r.status_code == 200 and len(r.content) == 12 + 1024 * 600 * 2
        n = c.get('/api/v1/state').json()['nearest']
        if n['img']:
            assert c.get(n['img_bin']).status_code == 200
        r = c.get('/api/v1/bitmap/img/A223_SWR.bin?reg=HB-JCA')
        assert len(r.content) == 12 + 840 * 250 * 2
        assert r.content != c.get('/api/v1/bitmap/img/A223_SWR.bin?reg=HB-JCB').content
        same = c.get('/api/v1/bitmap/img/A223_SWR.bin?reg=HB-JCA', headers={'If-None-Match': r.headers['etag']})
        assert same.status_code == 304 and not same.content
        w, h = struct.unpack('<HH', c.get('/api/v1/bitmap/logo/EDW.bin').content[4:8])
        assert h <= 58 and w <= 203
        assert c.get('/api/v1/bitmap/logo/SWR.gif').status_code == 422
        assert c.get('/api/v1/bitmap/img/XXX_SWR.bin').status_code == 404


def test_livery_bitmap(app_main, monkeypatch, tmp_path):
    from PIL import Image
    Image.new('RGB', (1600, 400), 'red').save(tmp_path / 'SWR_A320F.jpg')
    for mod in (app_main, state):
        monkeypatch.setattr(mod, 'LIVERY_DIR', tmp_path)
    s = app_main.add_bitmaps({'nearest': {'img': state.resolve_img(None, 'SWR', 'A320'), 'logo': None}})
    assert s['nearest']['img_bin'] == '/api/v1/bitmap/livery/SWR_A320F.jpg.bin' and s['nearest']['logo_bin'] is None
    with TestClient(app_main.app, headers={'Authorization': 'Bearer geheim123'}) as c:
        assert struct.unpack('<HH', c.get(s['nearest']['img_bin']).content[4:8]) == (840, 210)


def test_non_scaling_stroke():
    """Im Browser bleibt die Linie 2 px breit, obwohl die Gruppe 10-fach vergrössert ist."""
    from io import BytesIO
    from PIL import Image
    svg = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100"><g transform="translate(0 0) scale(10)">'
           '<path d="M0 5L10 5" stroke="#000" stroke-width="2" vector-effect="non-scaling-stroke"/></g></svg>')
    img = Image.open(BytesIO(render.svg_bitmap(svg, (100, 100), 'png'))).convert('L')
    assert sum(img.getpixel((50, y)) < 128 for y in range(100)) == 2


def test_no_shared_caching_with_key(app_main):
    """Cloudflare speichert .svg und .js sonst zwischen und liefert sie auch ohne Schlüssel aus."""
    with TestClient(app_main.app, headers={'Authorization': 'Bearer geheim123'}) as c:
        for url in ('/api/v1/img/A223_SWR.svg', '/api/v1/logo/SWR.svg', '/static/app.js', '/preview', '/api/v1/state',
                    '/api/v1/bitmap/logo/SWR.bin'):
            r = c.get(url)
            assert r.status_code == 200 and 'private' in r.headers['cache-control'], url
            assert 'public' not in r.headers['cache-control']
        assert 'no-cache' in c.get('/static/app.js').headers['cache-control']
        assert 'no-store' in c.get('/api/v1/state').headers['cache-control']


def test_map_relief(app_main):
    """Relief hinter der Karte, Uri heller als die Nachbarkantone, Linien aus den Daten des Bundes."""
    import json
    from io import BytesIO
    from PIL import Image
    m = json.loads((Path(app_main.__file__).parent / 'static' / 'map_uri.json').read_text(encoding='utf-8'))
    assert m['border'] and m['cantons'] and m['lakes'] and m['highway'] and 'swisstopo' in m['source']
    with TestClient(app_main.app, headers={'Authorization': 'Bearer geheim123'}) as c:
        img = Image.open(BytesIO(c.get('/api/v1/bitmap/map.png').content)).convert('L')
        assert img.size == (1024, 600)
        inside = sum(img.getpixel((x, y)) for x in range(560, 640, 4) for y in range(240, 300, 4))
        outside = sum(img.getpixel((x, y)) for x in range(820, 900, 4) for y in range(240, 300, 4))
        assert inside > outside * 1.3
        assert len(set(img.crop((700, 380, 800, 440)).getdata())) > 20     # Relief statt Fläche


def test_positions_fall_back_and_respect_rate_limit(monkeypatch):
    """adsb.fi zuerst; meldet eine Quelle 429, bleibt sie bis zum Ende der Sperre in Ruhe."""
    import httpx
    from app import sources
    calls = []
    fi_status = {'code': 429}

    def handler(req):
        host = req.url.host
        calls.append(host)
        if host == 'opendata.adsb.fi':
            if fi_status['code'] == 429:
                return httpx.Response(429, headers={'x-ratelimit-reset': '120'})
            return httpx.Response(200, json={'now': 1_800_000_000.5, 'aircraft': [{'hex': 'f1'}]})
        if fi_status.get('lol') == 429:
            return httpx.Response(429, headers={'x-ratelimit-reset': '3600'})
        return httpx.Response(200, json={'now': 1_800_000_000_500, 'ac': [{'hex': 'l1'}]})

    async def go():
        src = sources.LiveSource()
        src.http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        out = [await src.positions(46.8, 8.65, 40)]
        out.append(await src.positions(46.8, 8.65, 40))          # adsb.fi gesperrt: gar nicht erst fragen
        fi_status['lol'] = 429
        with pytest.raises(RuntimeError) as e:
            await src.positions(46.8, 8.65, 40)
        out.append(str(e.value))
        n = len(calls)
        with pytest.raises(RuntimeError):
            await src.positions(46.8, 8.65, 40)                  # beide gesperrt: kein einziger Abruf
        out.append(len(calls) - n)
        src.blocked.clear()
        fi_status['code'] = 200
        out.append(await src.positions(46.8, 8.65, 40))
        await src.http.aclose()
        return out
    first, second, msg, extra, fi = asyncio.run(go())
    assert first == ([{'hex': 'l1'}], 1_800_000_000.5) and second == first
    assert calls[:4] == ['opendata.adsb.fi', 'api.adsb.lol', 'api.adsb.lol', 'api.adsb.lol']
    assert 'adsb.fi gesperrt bis' in msg and 'adsb.lol: 429' in msg and extra == 0
    assert fi == ([{'hex': 'f1'}], 1_800_000_000.5)


def test_row_bitmap(app_main, monkeypatch, tmp_path):
    """Kleines Bild der Tagesseite: links das Logo, rechts das Flugzeug, sonst Papier."""
    from io import BytesIO
    from PIL import Image
    from app import today

    def ink(im, x0, x1):
        px = im.crop((x0, 0, x1, 56))
        return sum(n for n, c in px.getcolors(20000) if c != (0xf5, 0xf4, 0xef))
    Image.new('RGB', (1600, 400), 'red').save(tmp_path / 'SWR_A320F.jpg')
    (tmp_path / 'HB-JCA.svg').write_text('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 80 20"><rect width="80" height="20" fill="red"/></svg>')
    monkeypatch.setattr(app_main, 'LIVERY_DIR', tmp_path)
    with TestClient(app_main.app, headers={'Authorization': 'Bearer geheim123'}) as c:
        def get(img, logo):
            return Image.open(BytesIO(c.get('/api/v1/bitmap/row.png', params={'img': img, 'logo': logo}).content))
        assert len(c.get('/api/v1/bitmap/row.bin?img=A223_SWISS&logo=SWR').content) == 12 + 280 * 56 * 2
        both, plane, logo = get('A223_SWISS', 'SWR'), get('A223_SWISS', ''), get('', 'SWR')
        assert ink(both, 0, 104) > 500 and ink(both, 130, 280) > 500 and not ink(both, 105, 129)
        assert not ink(plane, 0, 129) and not ink(logo, 105, 280)
        assert ink(get('SWR_A320F.jpg', ''), 130, 280) > 3000 and ink(get('HB-JCA.svg', ''), 130, 280) > 3000
        for bad in ('img=XXX_SWR', 'img=../main.py', 'img=fehlt.jpg', 'logo=../x'):
            assert c.get(f'/api/v1/bitmap/row.bin?{bad}').status_code == 404
    assert today.picture({'img': '/api/v1/livery/SWR_A320F.jpg', 'logo': None}) == '/api/v1/bitmap/row.bin?img=SWR_A320F.jpg&logo='
    assert today.picture({'img': '/api/v1/livery/HB-JCA.svg'}) == '/api/v1/bitmap/row.bin?img=HB-JCA.svg&logo='
    assert today.picture({'img': None, 'logo': None}) is None


def test_plane_only_all_profiles():
    """In jedem Profil bleibt das Flugzeug übrig, ohne Masslinie und ohne die Figur daneben."""
    for f in (Path(render.__file__).parent / 'profiles').glob('*.svg'):
        text = f.read_text(encoding='utf-8')
        # sonst fände plane_only() die Figur nicht; nur die H145 hat keine
        assert (f'<g fill="{render.PERSON}">' in text) != f.name.startswith('H145'), f.name
        svg = render.plane_only(text)
        assert 'Länge' not in svg and f'<g fill="{render.PERSON}">' not in svg, f.name
        x0, y0, x1, y1 = render._png(svg, 420, 125).getchannel('A').getbbox()
        assert x1 - x0 > 1.8 * (y1 - y0) and x1 - x0 > 200, f.name


def test_row_bitmap_all_logos():
    """Jedes Logo ergibt ein Zeilenbild, auch wenn resvg seine Höhe anders rundet als fit()."""
    for f in (Path(render.__file__).parent / 'logos').glob('*.svg'):
        data = render.row_bitmap(None, None, f.read_text(encoding='utf-8'), 'bin')
        assert len(data) == 12 + 280 * 56 * 2, f.name
