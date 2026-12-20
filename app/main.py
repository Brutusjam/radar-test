"""Flugradar Erstfeld – Test-Server mit Browser-Vorschau.

Start lokal:  uvicorn app.main:app --reload
Umgebung:     DATA_SOURCE=live|demo   ACCESS_KEY=<geheim>   POLL_S=10
"""
import hmac
import logging
import os
import re
import time
from collections import deque
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles

from .demo import DemoSource
from .sources import LiveSource
from .state import LIVERY_DIR, PROFILE_DIR, SITES, Tracker

logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(name)s: %(message)s')
HERE = Path(__file__).parent
VERSION = os.environ.get('APP_VERSION', 'dev')
DEFAULT_SOURCE = os.environ.get('DATA_SOURCE', 'live')
ACCESS_KEY = os.environ.get('ACCESS_KEY', '')
POLL_S = float(os.environ.get('POLL_S', '10'))
COOKIE = 'fr_key'

trackers: dict[tuple[str, str], Tracker] = {}
sources: dict = {}
heartbeats: deque = deque(maxlen=200)


def get_tracker(site: str, src: str) -> Tracker:
    if site not in SITES:
        raise HTTPException(404, 'Unbekannter Standort')
    if src not in ('live', 'demo'):
        raise HTTPException(400, 'Quelle muss live oder demo sein')
    if src not in sources:
        cfg = SITES[site]
        sources[src] = LiveSource() if src == 'live' else DemoSource(cfg['lat'], cfg['lon'])
    key = (site, src)
    if key not in trackers:
        trackers[key] = Tracker(site, sources[src], POLL_S if src == 'live' else 2.0)
    return trackers[key]


@asynccontextmanager
async def lifespan(_app):
    yield
    for s in sources.values():
        await s.close()


app = FastAPI(title='Flugradar Erstfeld', version=VERSION, lifespan=lifespan, docs_url=None, redoc_url=None)


def _key_ok(req: Request) -> bool:
    if not ACCESS_KEY:
        return True
    cands = [req.headers.get('x-access-key', ''), req.query_params.get('key', ''), req.cookies.get(COOKIE, '')]
    auth = req.headers.get('authorization', '')
    if auth.lower().startswith('bearer '):
        cands.append(auth[7:])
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
    # Schlüssel aus dem Link einmalig in ein Cookie übernehmen
    if ACCESS_KEY and req.query_params.get('key') and not path.startswith('/api/'):
        q = [(k, v) for k, v in req.query_params.multi_items() if k != 'key']
        url = path + ('?' + '&'.join(f'{k}={v}' for k, v in q) if q else '')
        resp = RedirectResponse(url, status_code=303)
        resp.set_cookie(COOKIE, ACCESS_KEY, max_age=30 * 86400, httponly=True, secure=True, samesite='lax')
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
async def state(site: str = 'erstfeld', source: str | None = None):
    t = get_tracker(site, source or DEFAULT_SOURCE)
    return JSONResponse(await t.state(), headers={'Cache-Control': 'no-store'})


PROFILE_RE = re.compile(r'^[A-Z0-9]{3,5}_(NEUTRAL|SWR|EZY|DLH|REGA)$')
REG_RE = re.compile(r'^[A-Z0-9-]{2,10}$')
_svg_cache: dict[str, str] = {}


@app.get('/api/v1/img/{name}.svg')
async def profile_svg(name: str, reg: str | None = None):
    if not PROFILE_RE.match(name) or not (PROFILE_DIR / f'{name}.svg').is_file():
        raise HTTPException(404, 'Kein Profil')
    if name not in _svg_cache:
        _svg_cache[name] = (PROFILE_DIR / f'{name}.svg').read_text()
    reg = (reg or '').upper()
    svg = _svg_cache[name].replace('@@REG@@', reg if REG_RE.match(reg) else '')
    return Response(svg, media_type='image/svg+xml', headers={'Cache-Control': 'public, max-age=86400'})


LOGO_DIR = HERE / 'logos'
ICAO_RE = re.compile(r'^[A-Z]{3}$|^PILATUS$')  # Airline-ICAO, dazu Pilatus-Werkflüge (kein ICAO-Code)


@app.get('/api/v1/logo/{code}.svg')
async def logo(code: str):
    """Logo aus app/logos/<ICAO>.svg; fehlt es, ein schlichtes Ersatz-Logo mit dem Airline-Code."""
    from .names import BADGE_COLOR
    if not ICAO_RE.match(code):
        raise HTTPException(404, 'Kein Logo')
    f = LOGO_DIR / f'{code}.svg'
    if f.is_file():
        return FileResponse(f, media_type='image/svg+xml', headers={'Cache-Control': 'public, max-age=86400'})
    col = BADGE_COLOR.get(code, '#3c3b37')
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64"><rect width="64" height="64" rx="10" fill="{col}"/>'
           f'<text x="32" y="40" text-anchor="middle" font-family="Inter, Arial, sans-serif" font-size="20" font-weight="700" '
           f'fill="#fff" letter-spacing="1">{code}</text></svg>')
    return Response(svg, media_type='image/svg+xml', headers={'Cache-Control': 'public, max-age=86400'})


LIVERY_RE = re.compile(r'^[A-Z0-9_-]{2,24}\.(svg|png|jpg)$')


@app.get('/api/v1/livery/{fname}')
async def livery(fname: str):
    if not LIVERY_RE.match(fname) or not (LIVERY_DIR / fname).is_file():
        raise HTTPException(404, 'Keine Livery')
    return FileResponse(LIVERY_DIR / fname, headers={'Cache-Control': 'public, max-age=86400'})


@app.get('/api/v1/config')
async def config(site: str = 'erstfeld'):
    if site not in SITES:
        raise HTTPException(404, 'Unbekannter Standort')
    c = SITES[site]
    return {'site': site, **{k: c[k] for k in ('name', 'lat', 'lon', 'near_km', 'hold_s', 'labels', 'include_heli',
                                                'night_from', 'night_to', 'night_brightness', 'day_brightness')},
            'poll_s': 3, 'manual_view_s': 120, 'stale_s': 60, 'offline_s': 600,
            'radar': {'center_px': [522, 230], 'px_per_km': 10, 'rings_km': [10, 20, 30]}}


@app.get('/api/v1/firmware')
async def firmware():
    return {'version': None, 'url': None, 'note': 'Noch keine Firmware – Testphase mit Browser-Vorschau.'}


@app.post('/api/v1/heartbeat')
async def heartbeat(req: Request):
    try:
        body = await req.json()
    except ValueError:
        body = None
    heartbeats.append({'t': time.time(), 'body': body if isinstance(body, dict) else None})
    return {'ok': True}


@app.get('/api/v1/stats')
async def stats(site: str = 'erstfeld', source: str | None = None):
    t = get_tracker(site, source or DEFAULT_SOURCE)
    return {'site': site, 'source': t.src.name, 'combos': t.stats(), 'heartbeats': list(heartbeats)[-20:]}


app.mount('/static', StaticFiles(directory=HERE / 'static'), name='static')
