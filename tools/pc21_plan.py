"""PC-21-Profil aus dem Modellbauplan von Pilatus (PC-21 Model Building Plan, PDF).

    py -3 tools/pc21_plan.py PFAD/PC-21-Model-Building-Plan.pdf

Braucht PyMuPDF, numpy und Pillow (wie tools/pc12_plan.py). Das PDF liegt nicht im Repository;
das Ergebnis ist app/profiles/PC21_NEUTRAL.svg.

Anders als beim PC-12-Plan ist die Seitenansicht (Seite 5, Massstab 1:20) ein Rasterbild:
1. Die Seite wird in Originalauflösung gerendert und so gedreht, dass die Nase links liegt.
2. Bemassung, Beschriftung, Spantlinien und Strichpunktlinien werden entfernt: lange senk- und
   waagrechte Linien, Striche in regelmässiger Folge, Text in festen Bereichen und einzelne Striche
   entlang der Konstruktionslinien der Kabinenhaube.
3. Der Massstab ergibt sich aus den bemassten Spantlinien (FR 10 = 0 mm), der Boden aus der
   Tangente an Bug- und Hauptrad (Leergewicht, leicht kopflastig).
4. Umriss und Haube werden nachgezogen, die Strichzeichnung wird wie bei den übrigen Profilen
   als feine Linie mit Transparenz eingebettet.
"""
import json
import math
import sys
from collections import deque
from pathlib import Path

import numpy as np
import pymupdf
from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parent))
from pc12_plan import PROFILES, b64png, fill_from, outside, profile_svg, simplify, trace  # noqa: E402

LENGTH, SPAN, HEIGHT = 11.232, 9.108, 3.763
# Spantlinien mit Bemassung in mm (FR 10 = 0) und ungefährer Spalte im gedrehten Bild
FRAMES = [(-1860, 778), (-1315, 965), (-770, 1153), (0, 1418), (419, 1563), (3100, 2487), (3850, 2745),
          (4685, 3033), (5420, 3286), (6170, 3544), (6700, 3727), (7190, 3896), (7530, 4013), (7870, 4130), (8210, 4247)]
X0, H1, PX = -0.1, 3.95, 150     # Rasterbereich der Strichzeichnung in Metern, Pixel pro Meter
X1 = LENGTH + 0.2


def render(doc):
    page = doc[4]
    z = 8191 / page.rect.height                                   # Auflösung des eingebetteten Bilds
    pix = page.get_pixmap(clip=pymupdf.Rect(60, 1480, 900, 3362), matrix=pymupdf.Matrix(z, z),
                          colorspace=pymupdf.csGRAY)
    return Image.frombytes('L', (pix.width, pix.height), pix.samples).transpose(Image.Transpose.ROTATE_270)


def erase(g):
    W, H = g.size
    d = ImageDraw.Draw(g)
    boxes = [(0, 0, W, 285), (3860, 0, 3900, 293), (3983, 0, 4012, 287), (4100, 0, 4260, 300),   # Spantbezeichnungen
             (4280, 280, W, 480), (4250, 800, W, 965), (4243, 966, W, 1320), (3820, 1190, 3920, 1245),  # Bemassung hinten
             (2560, 1340, W, H), (0, 1715, W, H), (0, 0, 390, H),                                  # Profilschnitte
             (760, 1430, 952, 1475), (1330, 1130, 1395, 1262), (2420, 590, 2580, 665),            # Text, Winkel
             (2330, 1480, 2660, 1660)]                                                            # «Leergewicht»
    for b in boxes:
        d.rectangle(b, fill=255)
    # über der Kabinenhaube: Haubenspante CAN 1-5 und ihre Bemassung
    d.polygon([(1355, 0), (2440, 0), (2440, 640), (2420, 690), (2300, 683), (2200, 678), (2100, 683), (2000, 696),
               (1900, 718), (1800, 743), (1700, 778), (1600, 808), (1500, 862), (1450, 890), (1400, 925), (1360, 945),
               (1355, 945)], fill=255)
    d.line([(2425, 500), (2449, 700)], fill=255, width=8)          # CAN 5 über der Haube
    d.line([(950, 1458), (1019, 1160)], fill=255, width=6)         # Hinweislinie «ENGINE CL»
    d.line([(4238, 961), (4241, 996)], fill=0, width=3)            # Heckspitze (Hecklicht liegt in der Bemassung)
    return g


def runs(v):
    d = np.diff(np.concatenate(([0], v.astype(np.int8), [0])))
    return list(zip(np.nonzero(d == 1)[0], np.nonzero(d == -1)[0]))


# Kanten, die genau auf einer Spantlinie liegen: Ruderhinterkante (MODFR 36), Windschutzscheibe
# (MODFR 12) und Hinterkante der Haubenverglasung (MODFR 23); Zeilen und Spalten im gedrehten Bild
KEEP = [(283, 945, 3990, 4020), (840, 1000, 1556, 1571), (640, 862, 2479, 2496)]


def straight(D):
    """Entfernt lange senk- und waagrechte Linien (Spante, Masslinien) und Strichpunktlinien.
    Ein Strich, der an einem Ende in einer Nachbarzeile weiterläuft, gehört zu einer flach
    verlaufenden Kontur (z. B. Spinner auf der Bezugslinie) und bleibt stehen. Die Hinterkante
    des Seitenruders liegt genau auf Spant MODFR 36 und bleibt ebenfalls.
    Gibt das bereinigte Bild und die Spalten der langen senkrechten Linien zurück."""
    K = np.zeros_like(D)
    cols = []

    def goes_on(A, a, b, c):
        for cc in (c - 4, c - 3, c + 3, c + 4):
            if 0 <= cc < A.shape[1] and (A[max(0, a - 6):a, cc].any() or A[b:b + 6, cc].any()):
                return True
        return False

    for A, KK, vertical in ((D, K, True), (D.T, K.T, False)):
        for c in range(A.shape[1]):
            rs = runs(A[:, c])
            for a, b in rs:
                if b - a >= 250:
                    KK[a:b, c] = True
                    if vertical:
                        cols.append(c)
            grp = []
            for r in [(a, b) for a, b in rs if 8 <= b - a <= 140] + [(10 ** 9, 10 ** 9)]:
                if grp and r[0] - grp[-1][1] > 60:
                    if len(grp) >= 4:
                        for a, b in grp:
                            if not goes_on(A, a, b, c):
                                KK[a:b, c] = True
                    grp = []
                grp.append(r)
    K = K | np.roll(K, 1, 0) | np.roll(K, -1, 0) | np.roll(K, 1, 1) | np.roll(K, -1, 1)
    for r0, r1, c0, c1 in KEEP:
        K[r0:r1, c0:c1] = False
    return D & ~K, sorted(set(cols))


def label(D):
    lab = np.zeros(D.shape, np.int32)
    n = 0
    H, W = D.shape
    for y, x in zip(*np.nonzero(D)):
        if lab[y, x]:
            continue
        n += 1
        lab[y, x] = n
        q = deque([(y, x)])
        while q:
            cy, cx = q.popleft()
            for ny in (cy - 1, cy, cy + 1):
                for nx in (cx - 1, cx, cx + 1):
                    if 0 <= ny < H and 0 <= nx < W and D[ny, nx] and not lab[ny, nx]:
                        lab[ny, nx] = n
                        q.append((ny, nx))
    return lab


def strip(shape, p0, p1, w):
    m = Image.new('L', (shape[1], shape[0]), 0)
    ImageDraw.Draw(m).line([p0, p1], fill=255, width=w)
    return np.array(m) > 0


def tidy(D):
    lab = label(D)
    n = lab.max() + 1
    size = np.bincount(lab[D], minlength=n)
    ys, xs = np.nonzero(D)
    l = lab[ys, xs]
    # Ausdehnung je Komponente
    x0 = np.full(n, 10 ** 9); x1 = np.zeros(n, int); y0 = np.full(n, 10 ** 9); y1 = np.zeros(n, int)
    np.minimum.at(x0, l, xs); np.maximum.at(x1, l, xs); np.minimum.at(y0, l, ys); np.maximum.at(y1, l, ys)
    ext = np.maximum(x1 - x0, y1 - y0)
    kill = set(np.nonzero((size > 0) & (size < 12))[0])                     # Punkte der Strichpunktlinien
    # einzelne Striche entlang der Haubenspante, der Triebwerksachse und der Bodenlinie
    S = np.zeros_like(D)
    for p0, p1 in [((1538, 840), (1564, 1000)), ((1836, 730), (1872, 955)), ((2143, 675), (2180, 905)),
                   ((2440, 540), (2472, 745)), ((640, 1188), (1440, 1108)), ((700, 1700), (2100, 1640))]:
        S |= strip(D.shape, p0, p1, 12)
    inside = np.bincount(lab[D & S], minlength=n)
    kill |= set(np.nonzero((inside > 0) & (inside == size))[0])
    # Text: kleine Komponenten in den Beschriftungsbereichen
    for bx in [(0, 0, D.shape[1], 320), (2470, 715, 2580, 812), (1395, 870, 1515, 952)]:
        z = np.zeros_like(D); z[bx[1]:bx[3], bx[0]:bx[2]] = True
        ids = np.unique(lab[D & z])
        kill |= {i for i in ids if i and ext[i] < 70 and x0[i] >= bx[0] and x1[i] < bx[2] and y0[i] >= bx[1] and y1[i] < bx[3]}
    return D & ~np.isin(lab, list(kill))


def grow(m, r):
    out = m.copy()
    for dy in range(-r, r + 1):
        for dx in range(-r, r + 1):
            out |= np.roll(np.roll(m, dy, 0), dx, 1)
    return out


def shrink(m, r):
    return ~grow(~m, r)


def lowest(D, c0, c1, rmax):
    sub = D[:rmax, c0:c1]
    rows = np.nonzero(sub.any(1))[0]
    r = rows.max()
    c = c0 + int(np.nonzero(sub[r])[0].mean())
    return c, r


def prepare(pdf):
    """Bereinigte Strichzeichnung (bool, Bildpixel) und Spalten der Spantlinien."""
    O = np.array(render(pymupdf.open(pdf))) < 170
    D, cols = straight(O)            # vor dem Löschen, damit Spantlinien in voller Länge erkannt werden
    D = np.array(erase(Image.fromarray(np.where(D, 0, 255).astype(np.uint8)))) < 128
    # Unterkante des Spinners liegt fast auf der Bezugslinie FRP: dort die Originalpixel behalten
    D |= O & strip(O.shape, (510, 1250), (705, 1272), 14)
    return tidy(D), cols


def main(D, cols):
    # Massstab aus den Spantlinien
    pts = []
    for mm, guess in FRAMES:
        near = [c for c in cols if abs(c - guess) <= 15]
        if near:
            pts.append((mm / 1000, float(np.mean(near))))
    a, b = np.polyfit([p[0] for p in pts], [p[1] for p in pts], 1)      # Spalte = a * m + b
    ppm = a
    # Boden: Tangente an Bug- und Hauptrad
    cn, rn = lowest(D, 1120, 1290, 1712)
    cm, rm = lowest(D, 1940, 2130, 1712)
    th = math.atan2(rn - rm, cm - cn)                                     # Nase tiefer: positiver Winkel
    cos, sin = math.cos(th), math.sin(th)

    def to_m(c, r):
        u, v = (c - cn) / ppm, (rn - r) / ppm
        return u * cos - v * sin, u * sin + v * cos

    # Umriss
    free = ~grow(D, 4)
    sil = shrink(~outside(free), 4)
    H, W = D.shape
    cc = np.arange(W)[None, :]
    rr = np.arange(H)[:, None]
    cut = (cc > 620) & (cc < 735) & ((rr < 1085) | (rr > 1268))        # Propellerblätter
    cut |= (cc > 1090) & (cc < 1420) & (rr > 1392)                      # Bugfahrwerk
    cut |= (cc > 1860) & (cc < 2320) & (rr > 1386)                      # Hauptfahrwerk
    body = fill_from(sil & ~cut, (2200, 1050))
    outline = [to_m(c, r) for c, r in trace(body)]
    xn = min(p[0] for p in outline)
    top = max(p[1] for p in outline)
    shift = lambda p: (p[0] - xn, p[1])

    def path(px_pts, eps):
        q = [shift(to_m(c, r)) for c, r in simplify(px_pts, eps)]
        return 'M' + 'L'.join(f'{x:.3f} {-h:.3f}' for x, h in q) + 'Z'

    body_d = path(trace(body), 0.9)
    glass = []
    free2 = ~grow(D, 1)
    for seed in [(1700, 900), (2250, 800)]:
        m = fill_from(free2, seed)
        if 2000 < m.sum() < 200000:
            glass.append(path(trace(grow(m, 1)), 0.8))
    # Strichzeichnung: Ausgabepixel -> Bildpixel (affin), doppelt abgetastet und verkleinert
    keep = grow(body, 12)
    for c0, r0, c1, r1 in [(620, 740, 740, 1610), (1090, 1270, 1430, 1712), (1840, 1250, 2320, 1712)]:
        keep[r0:r1, c0:c1] = True
    art = Image.fromarray(np.where(D & keep, 255, 0).astype(np.uint8))
    ss = 2
    Wo, Ho = int((X1 - X0) * PX), int(H1 * PX)

    def src(i, j):                                                       # Ausgabepixel (doppelt) -> Bildpixel
        x = X0 + (i + 0.5) / (PX * ss) + xn
        h = H1 - (j + 0.5) / (PX * ss)
        u, v = x * cos + h * sin, -x * sin + h * cos
        return cn + u * ppm, rn - v * ppm

    (c00, r00), (c10, r10), (c01, r01) = src(0, 0), src(1, 0), src(0, 1)
    coef = (c10 - c00, c01 - c00, c00 - (c10 - c00) * 0.5 - (c01 - c00) * 0.5,
            r10 - r00, r01 - r00, r00 - (r10 - r00) * 0.5 - (r01 - r00) * 0.5)
    big = art.transform((Wo * ss, Ho * ss), Image.AFFINE, coef, resample=Image.BILINEAR)
    lines = big.resize((Wo, Ho), Image.LANCZOS).point(lambda t: min(255, int(t * 1.6)))
    la = Image.new('LA', lines.size, (42, 0))
    la.putalpha(lines)
    lines_b64 = b64png(la)

    def wheel(c0, c1):
        """Rad aus dem Plan: Mittelpunkt über dem tiefsten Punkt, Radius aus der Breite des Reifens."""
        c, r = lowest(D, c0, c1, 1712)
        x, h = shift(to_m(c, r))
        sub = D[r - 260:r + 1, c0:c1]
        width = 0
        for k in range(sub.shape[0] - 1, -1, -1):
            xs = np.nonzero(sub[k])[0]
            if len(xs):
                width = max(width, xs.max() - xs.min())
        rad = width / 2 / ppm
        return round(x, 3), round(min(rad, 0.36), 3)

    spec = {'code': 'PC21', 'name': 'Pilatus PC-21', 'length': LENGTH, 'label': '11,2', 'height': max(HEIGHT, round(top, 2)),
            'raster': (X0, X1, H1), 'gloss': (-(top - 0.05), -0.6), 'spinner': (-0.1, -1.95, 0.85, 0.75),
            'wheels': (wheel(1120, 1290), wheel(1945, 2125)), 'prop': (0.88, -1.66, 1.194), 'reg': (7.75, -1.56, 0.2)}
    print('Massstab', round(ppm, 2), 'px/m; Neigung', round(math.degrees(th), 2), 'Grad; Länge',
          round(max(p[0] for p in outline) - xn, 3), 'm; Höhe', round(top, 3), 'm; Räder', spec['wheels'])
    return spec, body_d, glass, lines_b64


def luftwaffe():
    """Schweizer Luftwaffe (seit 2012): fast ganz rot mit feiner weisser Zierlinie, Hoheitszeichen
    (weisses Kreuz im roten Quadrat mit weissem Rand) am Seitenleitwerk. Vereinfacht gezeichnet."""
    red = '<rect x="-0.2" y="-4.5" width="11.7" height="4.5" fill="#d52b1e"></rect>'
    belly = '<path d="M-0.2 -1.05 C3 -1.2 7 -1.35 11.5 -1.5 V0 H-0.2 Z" fill="#000" fill-opacity="0.1"></path>'
    line = ('<path d="M0.95 -1.62 C3 -1.66 5.5 -1.72 7.5 -1.8 C9 -1.86 10.3 -1.93 11.3 -1.99" fill="none" '
            'stroke="#fff" stroke-width="0.05"></path>')
    s, cx, cy = 0.38, 9.98, -3.2
    w, l = s * 0.2, s * 0.6
    mark = (f'<rect x="{cx - s / 2 - 0.03:.3f}" y="{cy - s / 2 - 0.03:.3f}" width="{s + 0.06:.3f}" height="{s + 0.06:.3f}" fill="#fff"></rect>'
            f'<rect x="{cx - s / 2:.3f}" y="{cy - s / 2:.3f}" width="{s}" height="{s}" fill="#d52b1e"></rect>'
            f'<g fill="#fff"><rect x="{cx - w / 2:.3f}" y="{cy - l / 2:.3f}" width="{w:.3f}" height="{l:.3f}"></rect>'
            f'<rect x="{cx - l / 2:.3f}" y="{cy - w / 2:.3f}" width="{l:.3f}" height="{w:.3f}"></rect></g>')
    return red + belly + line + mark


def write(spec, body_d, glass, lines_b64):
    profile_svg(spec, 'NEUTRAL', body_d, glass, lines_b64, '')
    profile_svg(spec, 'LUFTWAFFE', body_d, glass, lines_b64, luftwaffe(), reg_fill='#fff')
    meta_path = PROFILES / 'profiles.json'
    meta = json.loads(meta_path.read_text(encoding='utf-8'))
    meta['PC21'] = {'name': 'Pilatus PC-21', 'length': LENGTH, 'span': SPAN}
    meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    print('PC21: Umriss', body_d.count('L'), 'Punkte,', len(glass), 'Haubenflächen')


if __name__ == '__main__':
    write(*main(*prepare(sys.argv[1])))
