"""Flugradar Erstfeld – Test-Server mit Browser-Vorschau.

Start lokal:  uvicorn app.main:app --reload
Umgebung:     DATA_SOURCE=live|demo   ACCESS_KEY=<geheim>   POLL_S=10
              DATA_DIR=<Ordner für SQLite>   ALWAYS_POLL=1 (auch ohne Anfragen Daten holen)
"""
import asyncio
import hmac
import json
import logging
import os
import re
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles

from . import render
from .demo import DemoSource
from .sources import LiveSource
from .state import LIVERY_DIR, PROFILE_DIR, SITES, Tracker
from .store import Store, db_path

logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(name)s: %(message)s')
logging.getLogger('httpx').setLevel(logging.WARNING)  # sonst eine Zeile pro Abruf


class HideKey(logging.Filter):
    """Schlüssel aus Links (?key=…) gehören nicht ins Zugriffsprotokoll."""

    def filter(self, record):
        if isinstance(record.args, tuple):
            record.args = tuple(re.sub(r'([?&]key=)[^&\s]*', r'\1***', a) if isinstance(a, str) else a
                                for a in record.args)
        return True


logging.getLogger('uvicorn.access').addFilter(HideKey())
HERE = Path(__file__).parent
VERSION = os.environ.get('APP_VERSION', 'dev')
DEFAULT_SOURCE = os.environ.get('DATA_SOURCE', 'live')
ACCESS_KEY = os.environ.get('ACCESS_KEY', '')
POLL_S = float(os.environ.get('POLL_S', '10'))
ALWAYS_POLL = os.environ.get('ALWAYS_POLL', '') == '1'
COOKIE = 'fr_key'
HEARTBEAT_MAX = 4096  # Bytes

trackers: dict[tuple[str, str], Tracker] = {}
sources: dict = {}
store = Store(db_path())


def get_tracker(site: str, src: str) -> Tracker:
    if site not in SITES:
        raise HTTPException(404, 'Unbekannter Standort')
    if src not in ('live', 'demo'):
        raise HTTPException(400, 'Quelle muss live oder demo sein')
    if src not in sources:
        cfg = SITES[site]
        sources[src] = LiveSource(store) if src == 'live' else DemoSource(cfg['lat'], cfg['lon'])
    key = (site, src)
    if key not in trackers:
        live = src == 'live'
        trackers[key] = Tracker(site, sources[src], POLL_S if live else 2.0, store if live else None,
                                always=ALWAYS_POLL and src == DEFAULT_SOURCE)
    trackers[key].start()
    return trackers[key]


@asynccontextmanager
async def lifespan(_app):
    if ALWAYS_POLL:
        for site in SITES:
            get_tracker(site, DEFAULT_SOURCE)
    yield
    await asyncio.gather(*(t.stop() for t in trackers.values()))
    for s in sources.values():
        await s.close()
    store.close()


app = FastAPI(title='Flugradar Erstfeld', version=VERSION, lifespan=lifespan, docs_url=None, redoc_url=None)


def _bearer(req: Request) -> str:
    auth = req.headers.get('authorization', '')
    return auth[7:].strip() if auth.lower().startswith('bearer ') else ''


def _key_ok(req: Request) -> bool:
    # Geräteschlüssel gelten nur im Header und nur für die API
    req.state.device = store.device_by_key(_bearer(req)) if req.url.path.startswith('/api/') else None
    if not ACCESS_KEY or req.state.device:
        return True
    cands = [req.headers.get('x-access-key', ''), req.query_params.get('key', ''), req.cookies.get(COOKIE, ''),
             _bearer(req)]
    return any(c and hmac.compare_digest(c.encode(), ACCESS_KEY.encode()) for c in cands)


@app.middleware('http')
async def access(req: Request, call_next):
    path = req.url.path
    if path == '/healthz':
        return await call_next(req)
    if not _key_ok(req):
        if path.startswith('/api/'):
            return JSONResponse({'error': 'Zugang nur mit Schlüssel'}, status_code=401)
        return HTMLResponse('<!doctype html><meta charset="utf-8"><title>Flugradar</title>'
                            '<body style="font-family:system-ui;padding:40px">'
                            '<h1>Flugradar Erstfeld</h1><p>Zugang nur mit Schlüssel: Link mit <code>?key=…</code> öffnen.</p>',
                            status_code=401)
    resp = await call_next(req)
    # Mit Zugangsschlüssel darf kein Zwischenspeicher (Cloudflare) Antworten an andere weitergeben.
    # Skripte und Gestaltung zudem immer nachfragen, sonst zeigt die Vorschau nach einem Update den alten Stand.
    if ACCESS_KEY:
        cc = 'no-cache' if path.startswith('/static/') else resp.headers.get('cache-control', 'no-cache')
        resp.headers['Cache-Control'] = cc.replace('public', 'private') if 'public' in cc or 'private' in cc else f'private, {cc}'
    # Schlüssel aus dem Link einmalig in ein Cookie übernehmen
    if ACCESS_KEY and req.query_params.get('key') and not path.startswith('/api/'):
        q = [(k, v) for k, v in req.query_params.multi_items() if k != 'key']
        url = path + ('?' + '&'.join(f'{k}={v}' for k, v in q) if q else '')
        resp = RedirectResponse(url, status_code=303)
        resp.set_cookie(COOKIE, ACCESS_KEY, max_age=30 * 86400, httponly=True, samesite='lax',
                        secure=req.url.scheme == 'https')  # lokal über http sonst keine Anmeldung möglich
    return resp


@app.get('/healthz')
async def healthz():
    return {'ok': True, 'version': VERSION}


@app.get('/')
async def root():
    return RedirectResponse('/preview')


@app.get('/preview')
async def preview():
    return FileResponse(HERE / 'static' / 'preview.html', headers={'Cache-Control': 'no-cache'})


@app.get('/api/v1/state')
async def state(site: str = 'erstfeld', source: str | None = None, sel: str | None = None):
    t = get_tracker(site, source or DEFAULT_SOURCE)
    return JSONResponse(add_bitmaps(await t.state(sel)), headers={'Cache-Control': 'no-store'})


PROFILE_RE = re.compile(r'^[A-Z0-9]{3,5}_(NEUTRAL|SWR|EZY|DLH|REGA|RYR|EWG|BAW|AFR|WZZ|SWISS|EASYJET|LUFTHANSA|HELVETIC|PILATUS|LUFTWAFFE)$')
REG_RE = re.compile(r'^[A-Z0-9-]{2,10}$')
_svg_cache: dict[str, str] = {}


def profile_text(name: str, reg: str | None) -> str:
    if not PROFILE_RE.match(name) or not (PROFILE_DIR / f'{name}.svg').is_file():
        raise HTTPException(404, 'Kein Profil')
    if name not in _svg_cache:
        _svg_cache[name] = (PROFILE_DIR / f'{name}.svg').read_text(encoding='utf-8')
    reg = (reg or '').upper()
    return _svg_cache[name].replace('@@REG@@', reg if REG_RE.match(reg) else '')


@app.get('/api/v1/img/{name}.svg')
async def profile_svg(name: str, reg: str | None = None):
    return Response(profile_text(name, reg), media_type='image/svg+xml', headers={'Cache-Control': 'public, max-age=86400'})


LOGO_DIR = HERE / 'logos'
ICAO_RE = re.compile(r'^[A-Z]{3}$|^PILATUS$')  # Airline-ICAO, dazu Pilatus-Werkflüge (kein ICAO-Code)


def logo_text(code: str) -> str:
    """Logo aus app/logos/<ICAO>.svg; fehlt es, ein schlichtes Ersatz-Logo mit dem Airline-Code."""
    from .names import BADGE_COLOR
    if not ICAO_RE.match(code):
        raise HTTPException(404, 'Kein Logo')
    f = LOGO_DIR / f'{code}.svg'
    if f.is_file():
        return f.read_text(encoding='utf-8')
    col = BADGE_COLOR.get(code, '#3c3b37')
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64"><rect width="64" height="64" rx="10" fill="{col}"/>'
            f'<text x="32" y="40" text-anchor="middle" font-family="Inter, Arial, sans-serif" font-size="20" font-weight="700" '
            f'fill="#fff" letter-spacing="1">{code}</text></svg>')


@app.get('/api/v1/logo/{code}.svg')
async def logo(code: str):
    return Response(logo_text(code), media_type='image/svg+xml', headers={'Cache-Control': 'public, max-age=86400'})


LIVERY_RE = re.compile(r'^[A-Z0-9_-]{2,24}\.(svg|png|jpg)$')


@app.get('/api/v1/livery/{fname}')
async def livery(fname: str):
    if not LIVERY_RE.match(fname) or not (LIVERY_DIR / fname).is_file():
        raise HTTPException(404, 'Keine Livery')
    return FileResponse(LIVERY_DIR / fname, headers={'Cache-Control': 'public, max-age=86400'})


# ---------- Pixelbilder für das Display ----------
RADAR = {'center_px': [522, 230], 'px_per_km': 10, 'rings_km': [10, 20, 30]}


def add_bitmaps(s: dict) -> dict:
    """Ergänzt beim nächsten und beim angetippten Flugzeug die Adressen der fertigen Pixelbilder."""
    for n in filter(None, (s['nearest'], s.get('selected'))):
        img = n['img']
        n['img_bin'] = re.sub(r'^/api/v1/(img|livery)/([^.?]+)\.(\w+)',
                              lambda m: f'/api/v1/bitmap/{m[1]}/{m[2]}.bin' if m[1] == 'img'
                              else f'/api/v1/bitmap/livery/{m[2]}.{m[3]}.bin', img['url']) if img else None
        n['logo_bin'] = n['logo'].replace('/api/v1/logo/', '/api/v1/bitmap/logo/').replace('.svg', '.bin') if n['logo'] else None
    return s


def _bitmap(req: Request, data: bytes, fmt: str) -> Response:
    """Mit ETag: ein unverändertes Bild wird nicht nochmals übertragen."""
    tag = render.etag(data)
    head = {'ETag': tag, 'Cache-Control': 'private, max-age=86400'}
    if tag in req.headers.get('if-none-match', ''):
        return Response(status_code=304, headers=head)
    return Response(data, media_type='image/png' if fmt == 'png' else 'application/octet-stream', headers=head)


# def statt async def: das Rechnen läuft so in einem Nebenthread und hält /state nicht auf
@app.get('/api/v1/bitmap/map.{fmt}')
def bitmap_map(req: Request, fmt: Literal['bin', 'png'], site: str = 'erstfeld'):
    if site not in SITES:
        raise HTTPException(404, 'Unbekannter Standort')
    m = json.loads((HERE / 'static' / 'map_uri.json').read_text(encoding='utf-8'))
    return _bitmap(req, render.map_bitmap(render.map_svg(m, RADAR, SITES[site]['name']), fmt), fmt)


@app.get('/api/v1/bitmap/img/{name}.{fmt}')
def bitmap_profile(req: Request, name: str, fmt: Literal['bin', 'png'], reg: str | None = None):
    return _bitmap(req, render.svg_bitmap(profile_text(name, reg), render.PROFILE_PX, fmt), fmt)


@app.get('/api/v1/bitmap/logo/{code}.{fmt}')
def bitmap_logo(req: Request, code: str, fmt: Literal['bin', 'png']):
    return _bitmap(req, render.svg_bitmap(logo_text(code), render.LOGO_PX, fmt), fmt)


@app.get('/api/v1/bitmap/row.{fmt}')
def bitmap_row(req: Request, fmt: Literal['bin', 'png'], img: str = '', logo: str = ''):
    """Logo und Flugzeug nebeneinander, für die Liste der Tagesseite. img: Name eines Profils oder Datei einer Livery."""
    profile = photo = None
    if '.' in img:
        f = LIVERY_DIR / img
        if not LIVERY_RE.match(img) or not f.is_file():
            raise HTTPException(404, 'Keine Livery')
        photo = str(f)
    elif img:
        profile = profile_text(img, None)
    return _bitmap(req, render.row_bitmap(profile, photo, logo_text(logo) if logo else None, fmt), fmt)


@app.get('/api/v1/bitmap/livery/{fname}.{fmt}')
def bitmap_livery(req: Request, fname: str, fmt: Literal['bin', 'png']):
    f = LIVERY_DIR / fname
    if not LIVERY_RE.match(fname) or not f.is_file():
        raise HTTPException(404, 'Keine Livery')
    if f.suffix == '.svg':
        data = render.svg_bitmap(f.read_text(encoding='utf-8'), render.PROFILE_PX, fmt)
    else:
        data = render.photo_bitmap(str(f), f.stat().st_mtime, render.PROFILE_PX, fmt)
    return _bitmap(req, data, fmt)


@app.get('/api/v1/config')
async def config(site: str = 'erstfeld'):
    if site not in SITES:
        raise HTTPException(404, 'Unbekannter Standort')
    c = SITES[site]
    return {'site': site, **{k: c[k] for k in ('name', 'lat', 'lon', 'near_km', 'hold_s', 'labels', 'include_heli',
                                                'night_from', 'night_to', 'night_brightness', 'day_brightness')},
            'poll_s': 3, 'manual_view_s': 120, 'stale_s': 60, 'offline_s': 600,
            'radar': RADAR, 'map_bin': f'/api/v1/bitmap/map.bin?site={site}'}


# ---------- Firmware-Updates, Ablegen mit «python -m app.firmware» ----------
def _offer(req: Request) -> dict | None:
    if not req.state.device:
        raise HTTPException(403, 'Nur mit Geräteschlüssel')
    return store.firmware()


@app.get('/api/v1/firmware')
def firmware(req: Request):
    f = _offer(req)
    body = {k: f[k] for k in ('version', 'size', 'sha256')} if f else {'version': None, 'size': None, 'sha256': None}
    # Die Prüfsumme in der Adresse: Wechselt das Angebot dazwischen, gibt es 404 statt der falschen Datei
    body['url'] = f'/api/v1/firmware/{f["sha256"]}.bin' if f else None
    return JSONResponse(body, headers={'Cache-Control': 'no-store'})


@app.get('/api/v1/firmware/{sha256}.bin')
def firmware_file(req: Request, sha256: str):
    f = _offer(req)
    if not f or sha256 != f['sha256']:
        raise HTTPException(404, 'Diese Firmware wird nicht angeboten')
    return FileResponse(f['file'], media_type='application/octet-stream', headers={'Cache-Control': 'private, no-store'})


@app.post('/api/v1/heartbeat')
async def heartbeat(req: Request):
    raw = b''
    async for part in req.stream():
        raw += part
        if len(raw) > HEARTBEAT_MAX:
            raise HTTPException(413, 'Lebenszeichen zu gross')
    try:
        body = json.loads(raw)
    except ValueError:
        body = None
    if req.state.device:
        store.device_seen(req.state.device, body if isinstance(body, dict) else None)
    return {'ok': True, 'device': req.state.device, 'now': round(time.time(), 1)}


@app.get('/api/v1/stats')
async def stats(site: str = 'erstfeld', source: str | None = None):
    t = get_tracker(site, source or DEFAULT_SOURCE)
    return {'site': site, 'source': t.src.name, 'combos': t.stats()}


@app.get('/api/v1/devices')
async def devices(req: Request):
    """Zustand der Displays. Geräteschlüssel dürfen das nicht sehen."""
    if req.state.device:
        raise HTTPException(403, 'Nur mit Zugangsschlüssel')
    now = time.time()
    return {'devices': [{**d, 'age_s': round(now - d['last_seen']) if d['last_seen'] else None}
                        for d in store.devices()]}


app.mount('/static', StaticFiles(directory=HERE / 'static'), name='static')
