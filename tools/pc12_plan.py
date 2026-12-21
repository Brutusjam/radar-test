"""PC-12-Profil aus dem Modellbauplan von Pilatus (PC-12 NGX Model Building Plan, PDF).

    py -3 tools/pc12_plan.py PFAD/PC-12-NGX-Model-Building-Plan.pdf

Braucht PyMuPDF, numpy und Pillow (nicht in requirements.txt, nur für dieses Werkzeug).
Das PDF liegt nicht im Repository; das Ergebnis sind app/profiles/PC12_NEUTRAL.svg und
PC12_PILATUS.svg.

Vorgehen:
1. Seite 9 enthält die Seitenansicht im Massstab 1:24 als Vektorzeichnung. Die Linien werden
   in Meter umgerechnet (x ab Spinnerspitze, h über Boden), Bemassung, Beschriftung und
   Strichpunktlinien (Spante, Mittellinie) fallen weg.
2. Der Rest wird als feine Strichzeichnung gerastert (wie bei den übrigen Profilen) und
   daraus der Umriss und die Fensterflächen nachgezogen.
3. Seite 5 zeigt die Werkslivery von links. Sie wird auf den Plan umgerechnet, nach Farben
   getrennt und jede Farbfläche als Vieleck nachgezogen.
"""
import base64
import io
import json
import math
import sys
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
import pymupdf
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
PROFILES = ROOT / 'app' / 'profiles'
PT = 25.4 / 72 * 24 / 1000          # Meter pro PDF-Punkt bei 1:24
X0, X1, H1, PX = -0.1, 14.5, 4.35, 150  # Rasterbereich in Metern, Pixel pro Meter
LENGTH, SPAN = 14.4, 16.28


# ---------------------------------------------------------------- Seitenansicht (Seite 9)
def side_segments(doc):
    page = doc[8]
    segs = []
    for d in page.get_drawings():
        if not pymupdf.Rect(140, 1440, 700, 3230).intersects(d['rect']):
            continue
        for it in d['items']:
            if it[0] == 'l':
                segs.append(('l', [(it[1].x, it[1].y), (it[2].x, it[2].y)]))
            elif it[0] == 'c':
                segs.append(('c', [(q.x, q.y) for q in it[1:5]]))
    # Boden: waagrechte Linie unter den Rädern; Nase: Spinnerspitze
    ground = max(p[0][0] for k, p in segs if k == 'l' and abs(p[0][0] - p[1][0]) < 0.01
                 and abs(p[0][1] - p[1][1]) > 400 and p[0][0] < 700)
    tip = max(q[1] for k, p in segs for q in p if 1440 < q[1] < 3230 and 300 < q[0] < 680)
    out = []
    for k, p in segs:
        m = [((tip - y) * PT, (ground - x) * PT) for x, y in p]
        if all(-1 <= q[0] <= 16 and -1 <= q[1] <= 5.5 for q in m):
            out.append({'k': k, 'm': m})
    return out


def clean(segs):
    def ok(q):
        return -0.05 <= q[0] <= 14.42 and -0.005 <= q[1] <= 4.30
    boxes = [(-1, 11.3, 3.35, 9), (10.3, 11.7, 3.45, 9), (13.3, 14.42, -0.1, 1.96),   # Bemassung, Spantnamen
             (13.35, 13.85, 2.3, 2.65), (13.98, 14.42, 3.70, 3.9)]                      # «VF1», «VF2»
    keep = [g for g in segs if all(ok(q) for q in g['m'])
            and not any(all(b[0] <= q[0] <= b[1] and b[2] <= q[1] <= b[3] for q in g['m']) for b in boxes)]
    # Strichpunktlinien: einzeln liegende, kurze, achsparallele Stücke auf derselben Koordinate
    grp = defaultdict(list)
    for g in keep:
        if g['k'] != 'l':
            continue
        (a, b), (c, d) = g['m']
        if abs(a - c) < 1e-3:
            g['ax'] = (abs(b - d), min(b, d), max(b, d))
            grp[('v', round(a, 3))].append(g)
        elif abs(b - d) < 1e-3:
            g['ax'] = (abs(a - c), min(a, c), max(a, c))
            grp[('h', round(b, 3))].append(g)
    drop = set()
    for key, gs in grp.items():
        gs.sort(key=lambda g: g['ax'][1])
        iso = [g for i, g in enumerate(gs) if g['ax'][0] <= 0.5
               and g['ax'][1] - (gs[i - 1]['ax'][2] if i else -99) > 0.004
               and (gs[i + 1]['ax'][1] if i + 1 < len(gs) else 99) - g['ax'][2] > 0.004]
        if len(iso) >= 6 and max(g['ax'][2] for g in iso) - min(g['ax'][1] for g in iso) > 0.6:
            drop.update(id(g) for g in iso)
        drop.update(id(g) for g in gs if key[0] == 'h' and g['ax'][0] > 5.5)   # Masshilfslinie
    return [g for g in keep if id(g) not in drop]


def bez(p0, p1, p2, p3, n=8):
    return [tuple((1 - t) ** 3 * a + 3 * (1 - t) ** 2 * t * b + 3 * (1 - t) * t * t * c + t ** 3 * e
                  for a, b, c, e in zip(p0, p1, p2, p3)) for t in (k / n for k in range(n + 1))]


def to_px(q, ss=1):
    return ((q[0] - X0) * PX * ss, (H1 - q[1]) * PX * ss)


def to_m(col, row):
    return (col + 0.5) / PX + X0, H1 - (row + 0.5) / PX


def rasterize(segs, width_m=0.011):
    ss = 2
    W, H = int((X1 - X0) * PX), int(H1 * PX)
    im = Image.new('L', (W * ss, H * ss), 0)
    d = ImageDraw.Draw(im)
    for g in segs:
        pts = bez(*g['m']) if g['k'] == 'c' else g['m']
        d.line([to_px(q, ss) for q in pts], fill=255, width=max(1, round(width_m * PX * ss)), joint='curve')
    return im.resize((W, H), Image.LANCZOS)


# ---------------------------------------------------------------- Flächen nachziehen
def fill_from(mask, seed):
    """Zusammenhängende Fläche von mask (bool) um seed (Spalte, Zeile)."""
    im = Image.fromarray(np.where(mask, 255, 0).astype(np.uint8)).copy()  # beschreibbare Kopie
    ImageDraw.floodfill(im, seed, 128)
    return np.array(im) == 128


def outside(free):
    """Von aussen erreichbare freie Pixel (Rand mit 1 px Rahmen)."""
    pad = np.pad(free, 1, constant_values=True)
    return fill_from(pad, (0, 0))[1:-1, 1:-1]


def trace(mask):
    """Äusserer Rand der Fläche (Moore-Nachbarschaft), als Liste (Spalte, Zeile)."""
    m = np.pad(mask, 1)
    rows, cols = np.nonzero(m)
    i = np.lexsort((cols, rows))[0]
    start = (int(cols[i]), int(rows[i]))
    dirs = [(-1, 0), (-1, -1), (0, -1), (1, -1), (1, 0), (1, 1), (0, 1), (-1, 1)]
    p, d, pts = start, 0, [start]
    for _ in range(4 * m.size):
        for k in range(8):
            idx = (d + k) % 8
            q = (p[0] + dirs[idx][0], p[1] + dirs[idx][1])
            if m[q[1], q[0]]:
                break
        else:
            break
        p, d = q, (idx + 6) % 8
        if p == start and len(pts) > 2:
            break
        pts.append(p)
    return [(c - 1, r - 1) for c, r in pts]


def simplify(pts, eps):
    def dp(a, b):
        (x1, y1), (x2, y2) = pts[a], pts[b]
        L = math.hypot(x2 - x1, y2 - y1) or 1e-9
        best, bi = 0, None
        for i in range(a + 1, b):
            x0, y0 = pts[i]
            dist = abs((y2 - y1) * x0 - (x2 - x1) * y0 + x2 * y1 - y2 * x1) / L
            if dist > best:
                best, bi = dist, i
        if bi is not None and best > eps:
            return dp(a, bi)[:-1] + dp(bi, b)
        return [pts[a], pts[b]]
    if len(pts) < 4:
        return pts
    far = max(range(len(pts)), key=lambda i: (pts[i][0] - pts[0][0]) ** 2 + (pts[i][1] - pts[0][1]) ** 2)
    return dp(0, far)[:-1] + dp(far, len(pts) - 1)


def path(pts_px, eps=0.7):
    pts = simplify(pts_px, eps)
    m = [to_m(c, r) for c, r in pts]
    return 'M' + 'L'.join(f'{x:.3f} {-h:.3f}' for x, h in m) + 'Z'


def components(mask, min_px=60):
    """Alle Teilflächen einer Maske (Löcher zählen nicht, nur der äussere Rand wird nachgezogen)."""
    mask = mask.copy()
    out = []
    while mask.any():
        rows, cols = np.nonzero(mask)
        comp = fill_from(mask, (int(cols[0]), int(rows[0])))
        mask &= ~comp
        if comp.sum() >= min_px:
            out.append(comp)
    return out


# ---------------------------------------------------------------- Livery (Seite 5)
LIVERY_COLORS = {'db': (44, 94, 168), 'lb': (136, 192, 230), 'gr': (214, 214, 214),
                 'bk': (32, 32, 32), 'fr': (72, 72, 72), 'rd': (226, 6, 19), 'wh': (255, 255, 255)}
FILL = {'db': '#2c5ea8', 'lb': '#88c0e6', 'gr': '#d6d6d4', 'bk': '#262626', 'fr': '#484848', 'rd': '#e2061a'}


def livery_masks(doc, body):
    page = doc[4]
    xref = page.get_images(full=True)[0][0]
    pix = pymupdf.Pixmap(doc, xref)
    img = Image.frombytes('RGBA' if pix.alpha else 'RGB', (pix.width, pix.height), pix.samples).convert('RGBA')
    img = img.crop((0, 1150, img.width, img.height))       # untere Ansicht: linke Seite, Nase links
    # Passpunkte: Spinnerspitze, Höhenleitwerk hinten, Rumpfober- und -unterkante
    ax, ay = 1 / 0.004407, 1 / 0.003876
    W, H = body.shape[1], body.shape[0]
    m = img.transform((W, H), Image.AFFINE, (ax / PX, 0, 10 + X0 * ax, 0, ay / PX, 841 - (H1 - 1.65) * ay),
                      resample=Image.NEAREST)
    a = np.array(m).astype(int)
    rgb, alpha = a[..., :3], a[..., 3]
    names = list(LIVERY_COLORS)
    dist = np.stack([((rgb - np.array(LIVERY_COLORS[n])) ** 2).sum(-1).astype(np.int32) for n in names])
    cls = dist.argmin(0)
    ok = (dist.min(0) < 45 ** 2) & (alpha > 200) & body
    return {n: (cls == i) & ok for i, n in enumerate(names)}


def clean_mask(mask, r=1, grow=2):
    """Kleine Ausreisser entfernen (Öffnen mit r Pixeln) und die Fläche um grow Pixel ausdehnen,
    damit die schwarze Umrisslinie der Vorlage nicht weiss durchscheint."""
    def shift_all(mm, op):
        acc = mm.copy()
        for dy in range(-r, r + 1):
            for dx in range(-r, r + 1):
                acc = op(acc, np.roll(np.roll(mm, dy, 0), dx, 1))
        return acc
    out = shift_all(shift_all(mask, np.logical_and), np.logical_or)
    r = grow
    return shift_all(out, np.logical_or)


# ---------------------------------------------------------------- SVG
def b64png(im):
    buf = io.BytesIO()
    im.save(buf, 'PNG', optimize=True)
    return base64.b64encode(buf.getvalue()).decode()


PERSON = ('<g fill="#6f6c64"><circle cx="-1.6" cy="-1.593" r="0.207"></circle><path d="M-1.82 -1.334 h0.44 '
          'a0.08 0.08 0 0 1 0.08 0.08 v0.62 h-0.1 v-0.5 h-0.04 v1.06 h-0.17 v-0.62 h-0.06 v0.62 h-0.17 v-1.06 '
          'h-0.04 v0.5 h-0.1 v-0.62 a0.08 0.08 0 0 1 0.08 -0.08 Z"></path></g>')


PC12 = {'code': 'PC12', 'name': 'Pilatus PC-12', 'length': LENGTH, 'label': '14,4', 'height': 4.26,
        'raster': (X0, X1, H1), 'gloss': (-2.95, -0.75), 'spinner': (-0.1, -2.4, 0.72, 1.2),
        'wheels': ((2.52, 0.225), (6.03, 0.28)), 'prop': (0.56, -1.68, 1.335), 'reg': (10.85, -1.66, 0.25)}


def profile_svg(spec, scheme, body_d, windows, lines_b64, livery, reg_fill='#6b6962'):
    """Profil-SVG im Format der übrigen Profile: 840 x 250 px, Meter mit Boden bei y=0, Nase bei x=0."""
    L, code = spec['length'], spec['code']
    pid = f'p{code.lower()}{scheme.lower()}'
    k = min(764 / (L + 1.85), 202 / spec['height'])
    tx = 438 - (L - 1.85) / 2 * k
    nose, tail = tx, tx + L * k
    x0, x1, h1 = spec['raster']
    W, H = x1 - x0, h1
    g0, g1 = spec['gloss']
    sx, sy, sw, sh = spec['spinner']
    defs = (f'<defs><clipPath id="{pid}c"><path d="{body_d}"></path></clipPath>'
            f'<linearGradient id="{pid}g" gradientUnits="userSpaceOnUse" x1="0" y1="{g0}" x2="0" y2="{g1}">'
            '<stop offset="0" stop-color="#000" stop-opacity="0.05"></stop><stop offset="0.14" stop-color="#fff" stop-opacity="0.55"></stop>'
            '<stop offset="0.32" stop-color="#fff" stop-opacity="0"></stop><stop offset="0.62" stop-color="#000" stop-opacity="0.04"></stop>'
            '<stop offset="1" stop-color="#000" stop-opacity="0.2"></stop></linearGradient>'
            f'<linearGradient id="{pid}s" gradientUnits="userSpaceOnUse" x1="0" y1="{sy + 0.15:g}" x2="0" y2="{sy + sh - 0.15:g}">'
            '<stop offset="0" stop-color="#f4f4f2"></stop><stop offset="0.45" stop-color="#c9c9c6"></stop>'
            '<stop offset="1" stop-color="#8e8e8a"></stop></linearGradient></defs>')
    spinner = f'<rect x="{sx}" y="{sy}" width="{sw}" height="{sh}" fill="url(#{pid}s)"></rect>'
    wins = '<g fill="#3a4651">' + ''.join(f'<path d="{d}"></path>' for d in windows) + '</g>'
    wheels = ''.join(f'<circle cx="{x}" cy="{-r}" r="{r}" fill="#33322f"></circle>'
                     f'<circle cx="{x}" cy="{-r}" r="{r * 0.42:.3f}" fill="#9a978f"></circle>'
                     for x, r in spec['wheels'])
    px, py, pr = spec['prop']
    prop = f'<ellipse cx="{px}" cy="{py}" rx="0.05" ry="{pr}" fill="#8d8a82" fill-opacity="0.2"></ellipse>'
    rx, ry, rs = spec['reg']
    out = ('<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" width="840" height="250" '
           f'viewBox="0 0 840 250" role="img" aria-label="Massstabsgetreues Profil {spec['name']}">{defs}'
           f'<ellipse cx="438" cy="209" rx="{0.46 * (tail - nose):.3f}" ry="5" fill="#000" fill-opacity="0.07"></ellipse>'
           '<line x1="12" y1="208.5" x2="828" y2="208.5" stroke="#d6d3ca" stroke-width="1"></line>'
           f'<g transform="translate({tx:.3f} 208) scale({k:.3f})">{prop}'
           f'<path d="{body_d}" fill="#fbfbf8"></path>'
           f'<g clip-path="url(#{pid}c)">{livery}{spinner}'
           f'<rect x="-0.2" y="-{h1 - 0.05:g}" width="{L + 0.4:g}" height="{h1 - 0.05:g}" fill="url(#{pid}g)"></rect>{wins}</g>'
           f'{wheels}'
           f'<image href="data:image/png;base64,{lines_b64}" x="{x0}" y="{-H}" width="{W:.2f}" height="{H}" '
           'preserveAspectRatio="none" opacity="0.62"></image>'
           f'<path d="{body_d}" fill="none" stroke="#a8a59c" stroke-width="1.1" vector-effect="non-scaling-stroke" stroke-linejoin="round"></path>'
           f'<text x="{rx}" y="{ry}" font-size="{rs}" font-family="Inter, sans-serif" font-weight="600" fill="{reg_fill}" '
           'text-anchor="middle">@@REG@@</text>'
           f'{PERSON}</g>'
           f'<g stroke="#8b887f" stroke-width="1"><line x1="{nose:.3f}" y1="225" x2="{nose:.3f}" y2="235"></line>'
           f'<line x1="{tail:.3f}" y1="225" x2="{tail:.3f}" y2="235"></line>'
           f'<line x1="{nose:.3f}" y1="230" x2="392" y2="230"></line><line x1="484" y1="230" x2="{tail:.3f}" y2="230"></line></g>'
           '<text x="438" y="235" text-anchor="middle" font-family="Inter, sans-serif" font-size="14" font-weight="600" '
           f'fill="#55534d">Länge {spec['label']} m</text></svg>')
    (PROFILES / f'{code}_{scheme}.svg').write_text(out, encoding='utf-8')


def build(scheme, body_d, windows, lines_b64, livery):
    profile_svg(PC12, scheme, body_d, windows, lines_b64, livery)


def pilatus_marks():
    """Schriftzüge der Werkslivery: PILATUS-Logo am Rumpf, «PC-12 NGX» am Leitwerk, Schweizer Kreuz."""
    logo = ('<g fill="#fff"><text x="3.58" y="-1.79" font-size="0.13" font-family="Inter, sans-serif" font-weight="800" '
            'font-style="italic" text-anchor="middle" textLength="0.48" lengthAdjust="spacingAndGlyphs">PILATUS</text>'
            + ''.join(f'<rect x="{x0}" y="{y}" width="0.1" height="0.014"></rect>'
                      for x0 in (3.23, 3.83) for y in (-1.885, -1.855, -1.825))
            + '<circle cx="4.05" cy="-1.84" r="0.035"></circle></g>')
    tail = ('<text transform="translate(12.85 -3.12) rotate(-56)" dy="0.11" font-size="0.32" font-family="Inter, sans-serif" '
            'font-weight="800" font-style="italic" fill="#fff" text-anchor="middle" textLength="1.36" '
            'lengthAdjust="spacingAndGlyphs">PC-12 NGX</text>')
    cross = ('<g fill="#fff"><rect x="12.585" y="-3.665" width="0.05" height="0.13"></rect>'
             '<rect x="12.545" y="-3.625" width="0.13" height="0.05"></rect></g>')
    return logo + tail + cross


def main(pdf):
    doc = pymupdf.open(pdf)
    segs = clean(side_segments(doc))
    lines = rasterize(segs)
    L = np.array(lines) > 60
    free = ~L
    sil = ~outside(free)
    cols = np.arange(sil.shape[1])[None, :] / PX + X0
    rows = H1 - np.arange(sil.shape[0])[:, None] / PX
    cut = (((cols > 0.45) & (cols < 0.7)) & ((rows > 2.27) | (rows < 1.38)))     # Propeller
    cut |= (cols > 1.8) & (cols < 4.1) & (rows < 0.95)                           # Bugfahrwerk, Klappen
    cut |= (cols > 5.3) & (cols < 6.45) & (rows < 0.78)                          # Hauptfahrwerk
    body = fill_from(sil & ~cut, (int((6 - X0) * PX), int((H1 - 2.0) * PX)))
    body_d = path(trace(body))
    seeds = [(5.22, 2.17), (5.81, 2.17), (6.58, 2.17), (7.57, 2.17), (3.7, 2.3), (3.28, 2.15), (3.2, 2.34)]
    windows = []
    for x, h in seeds:
        c, r = int((x - X0) * PX), int((H1 - h) * PX)
        if not free[r, c]:
            continue
        w = fill_from(free, (c, r))
        if w.sum() < 20000:
            windows.append(path(trace(w), 0.6))
    # Strichzeichnung als dunkle Linien mit Transparenz
    art = Image.new('LA', lines.size, (42, 0))
    art.putalpha(lines)
    lines_b64 = b64png(art)
    build('NEUTRAL', body_d, windows, lines_b64, '')
    masks = livery_masks(doc, body)
    liv = []
    for name in ('db', 'lb', 'gr', 'fr', 'bk', 'rd'):
        for comp in components(clean_mask(masks[name])):
            liv.append(f'<path d="{path(trace(comp), 0.8)}" fill="{FILL[name]}"></path>')
    build('PILATUS', body_d, windows, lines_b64, ''.join(liv) + pilatus_marks())
    meta_path = PROFILES / 'profiles.json'
    meta = json.loads(meta_path.read_text(encoding='utf-8'))
    meta['PC12'] = {'name': 'Pilatus PC-12', 'length': LENGTH, 'span': SPAN}
    meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    print('PC12: Umriss', body_d.count('L'), 'Punkte,', len(windows), 'Fenster,', len(liv), 'Farbflächen')


if __name__ == '__main__':
    main(sys.argv[1])
