"""Erzeugt die Karte: schieferblaues Relief, Kantonsgrenzen, Seen, Flüsse und Strassen aus Daten des Bundes.

Start im Hauptordner:  python tools/karte.py        (braucht Internet und numpy)
Ergebnis:              app/static/relief.jpg, app/static/map_uri.json
Quellen:               © swisstopo (swissALTIRegio, swissBOUNDARIES3D), BAFU (Seen, Gewässernetz), ASTRA (Strassen)
Orte, Pässe, Gipfel und Namen der Nachbarkantone in map_uri.json bleiben, wie sie sind.
"""
import io
import json
import math
import sys
import tempfile
import urllib.parse
import urllib.request
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT))
from app.geo import R_KM, xy_km  # noqa: E402
from app.state import SITES  # noqa: E402

W, H = 1024, 600
CX, CY, K = 522, 230, 10                     # wie RADAR in app/main.py
LAT0, LON0 = SITES['erstfeld']['lat'], SITES['erstfeld']['lon']
OUT = ROOT / 'app' / 'static'
CACHE = Path(tempfile.gettempdir()) / 'flugradar-karte'
API = 'https://api3.geo.admin.ch/rest/services/api/MapServer/identify'
WMS = 'https://wms.geo.admin.ch/'
URI_RGB = (70, 92, 108), (122, 146, 161)     # Schatten und Licht im Kanton Uri
OTHER_RGB = (52, 69, 83), (84, 103, 118)     # und in den Nachbarkantonen
BBOX = (7.95, 46.47, 9.35, 47.04)            # West, Süd, Ost, Nord; etwas grösser als der Ausschnitt


def get(url: str, params: dict) -> bytes:
    full = url + '?' + urllib.parse.urlencode(params)
    CACHE.mkdir(exist_ok=True)
    f = CACHE / f'{abs(hash_(full)):x}'
    if not f.is_file():
        with urllib.request.urlopen(urllib.request.Request(full, headers={'User-Agent': 'Mozilla/5.0'}), timeout=60) as r:
            f.write_bytes(r.read())
    return f.read_bytes()


def hash_(s: str) -> int:
    import hashlib
    return int(hashlib.sha256(s.encode()).hexdigest()[:16], 16)


def features(layer: str) -> list[dict]:
    box = ','.join(map(str, BBOX))
    out, offset = [], 0
    while True:
        p = dict(geometryType='esriGeometryEnvelope', geometry=box, mapExtent=box, imageDisplay='1024,600,96', tolerance=0,
                 sr=4326, geometryFormat='geojson', lang='de', limit=200, offset=offset, layers=f'all:{layer}')
        res = json.loads(get(API, p))['results']
        out += res
        if len(res) < 200:
            return out
        offset += 200


def parts(geom: dict) -> list[list]:
    """Alle Linienzüge bzw. Ringe einer Geometrie."""
    t, c = geom['type'], geom['coordinates']
    return {'LineString': [c], 'MultiLineString': c, 'Polygon': c,
            'MultiPolygon': [r for poly in c for r in poly]}.get(t, [])


def simplify(p: list, tol: float) -> list:
    """Douglas-Peucker ohne Rekursion."""
    keep, stack = {0, len(p) - 1}, [(0, len(p) - 1)]
    while stack:
        a, b = stack.pop()
        (x1, y1), (x2, y2) = p[a], p[b]
        dx, dy = x2 - x1, y2 - y1
        n = math.hypot(dx, dy)
        best, at = tol, None
        for i in range(a + 1, b):
            x, y = p[i]
            d = abs(dy * (x - x1) - dx * (y - y1)) / n if n else math.hypot(x - x1, y - y1)
            if d > best:
                best, at = d, i
        if at:
            keep.add(at)
            stack += [(a, at), (at, b)]
    return [p[i] for i in sorted(keep)]


def to_km(ring: list, tol: float = 0.04) -> list:
    pts = simplify([xy_km(LAT0, LON0, q[1], q[0]) for q in ring], tol)
    return [[round(x, 2), round(y, 2)] for x, y in pts]


def visible(p: list) -> bool:
    return any(-60 < x < 58 and -45 < y < 30 for x, y in p)


def size_km(p: list) -> float:
    return max(max(a) - min(a) for a in zip(*p))


def length_km(p: list) -> float:
    return sum(math.dist(a, b) for a, b in zip(p, p[1:]))


def clip(ring: list) -> list:
    """Nur die Stücke einer Linie, die im Ausschnitt (mit Rand) liegen."""
    out, run = [], []
    for a, b in zip(ring, ring[1:]):
        if visible([a, b]):
            run = run or [a]
            run.append(b)
        elif run:
            out.append(run)
            run = []
    return out + [run] if run else out


def clean(lines: list, min_len: float) -> list:
    return [p for p in lines if len(p) > 1 and visible(p) and length_km(p) >= min_len]


RIVERS = {'Reuss', 'Furkareuss', 'Gotthardreuss', 'Schächen', 'Muota', 'Engelberger Aa', 'Linth', 'Aare', 'Rein Anteriur', 'Vorderrhein', 'Ticino', 'Rhone', 'Sihl'}


def px(p):
    return [(CX + x * K, CY - y * K) for x, y in p]


def relief(uri: list) -> Image.Image:
    """Schattiertes Relief auf das Pixelraster der Karte gerechnet und abgetönt."""
    w, s, e, n = BBOX
    sw, sh = 2800, round(2800 * (n - s) / (e - w) * 1.46)
    raw = get(WMS, dict(SERVICE='WMS', REQUEST='GetMap', VERSION='1.3.0', STYLES='', CRS='EPSG:4326', FORMAT='image/png',
                        LAYERS='ch.swisstopo.swissaltiregio-reliefschattierung_monodirektional',
                        BBOX=f'{s},{w},{n},{e}', WIDTH=sw, HEIGHT=sh))
    src = Image.open(io.BytesIO(raw)).convert('L').filter(ImageFilter.GaussianBlur(1.1))
    a = np.asarray(src, dtype=np.float32)
    # Umkehrung von xy_km für jedes Pixel
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float64)
    lat = LAT0 + np.degrees((CY - yy - 0.5) / K / R_KM)
    lon = LON0 + np.degrees((xx + 0.5 - CX) / K / R_KM / np.cos(np.radians((lat + LAT0) / 2)))
    u = np.clip((lon - w) / (e - w) * sw - 0.5, 0, sw - 1.001)
    v = np.clip((n - lat) / (n - s) * sh - 0.5, 0, sh - 1.001)
    iu, iv = u.astype(int), v.astype(int)
    fu, fv = u - iu, v - iv
    g = ((a[iv, iu] * (1 - fu) + a[iv, iu + 1] * fu) * (1 - fv) + (a[iv + 1, iu] * (1 - fu) + a[iv + 1, iu + 1] * fu) * fv) / 255
    # Wenig Unterschied zwischen Licht und Schatten, damit sich die Flugzeuge abheben; Uri heller als die Nachbarn
    m = Image.new('L', (W * 4, H * 4), 0)
    for ring in uri:
        ImageDraw.Draw(m).polygon([(x * 4, y * 4) for x, y in px(ring)], fill=255)
    inside = np.asarray(m.resize((W, H), Image.Resampling.LANCZOS), dtype=np.float32) / 255
    g = np.clip((g - 0.12) / 0.83, 0, 1) ** 1.3
    g, inside = g[..., None], inside[..., None]
    uri_rgb, other_rgb = ((1 - g) * np.array(dark) + g * np.array(light) for dark, light in (URI_RGB, OTHER_RGB))
    rgb = inside * uri_rgb + (1 - inside) * other_rgb
    return Image.fromarray(np.clip(rgb + 0.5, 0, 255).astype(np.uint8), 'RGB').filter(ImageFilter.GaussianBlur(0.8))


def main() -> None:
    f = OUT / 'map_uri.json'
    old = json.loads(f.read_text(encoding='utf-8'))
    kantone = features('ch.swisstopo.swissboundaries3d-kanton-flaeche.fill')
    uri = [to_km(r, 0.03) for k in kantone if k['properties']['ak'] == 'UR' for r in parts(k['geometry'])]
    others = [to_km(r) for k in kantone if k['properties']['ak'] != 'UR' for r in parts(k['geometry'])]
    lakes = [to_km(r, 0.03) for s in features('ch.bafu.vec25-seen') for r in parts(s['geometry'])]
    rivers = [to_km(r, 0.03) for s in features('ch.bafu.vec25-gewaessernetz_2000')
              if s['properties'].get('name') in RIVERS for r in parts(s['geometry'])]
    roads = [to_km(r) for s in features('ch.astra.hauptstrassennetz') for r in parts(s['geometry'])]
    motor = [to_km(r) for s in features('ch.astra.nationalstrassenachsen') for r in parts(s['geometry'])]
    new = {
        'source': '© swisstopo, BAFU, ASTRA',
        'border': [r for r in uri if size_km(r) > 1],
        'cantons': [c for r in others if size_km(r) > 1 for c in clip(r)],
        'lakes': [r for r in lakes if visible(r) and size_km(r) > 0.7],
        'rivers': clean(rivers, 0.3), 'roads': clean(roads, 0.5), 'highway': clean(motor, 0.3),
        **{k: old[k] for k in ('towns', 'peaks', 'passes', 'regions')},
    }
    f.write_text(json.dumps(new, ensure_ascii=False, separators=(',', ':')), encoding='utf-8', newline='\n')
    relief(new['border']).save(OUT / 'relief.jpg', quality=90, subsampling=0)
    print({k: (len(v), sum(map(len, v))) for k, v in new.items() if k not in ('source', 'towns', 'peaks', 'passes', 'regions')})
    print(f'{f.name} {f.stat().st_size // 1024} KB, relief.jpg {(OUT / "relief.jpg").stat().st_size // 1024} KB')


if __name__ == '__main__':
    main()
