"""Zeichnet die Airline-Bemalungen auf die neutralen Profile.

    python tools/liveries.py            alle
    python tools/liveries.py WZZ SWISS  nur diese

Grundlage ist app/profiles/<TYP>_NEUTRAL.svg, Ergebnis app/profiles/<TYP>_<AIRLINE>.svg.
Schriftzüge kommen aus app/logos und tools/lufthansa-schriftzug.svg, der Rest ist von Hand nach Fotos nachgezeichnet: erkennbar, nicht fotogenau.
Koordinaten: s = Anteil der Rumpflänge ab Nase, r = 0 Rumpfoberkante bis 1 Unterkante,
u/v am Leitwerk = Vorder- bis Hinterkante und Wurzel bis Spitze.
"""
import base64
import io
import math
import re
import sys
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache
from pathlib import Path

import resvg_py
from PIL import Image

APP = Path(__file__).resolve().parent.parent / 'app'
PROFILES, LOGOS = APP / 'profiles', APP / 'logos'
NUM = re.compile(r'-?\d*\.?\d+(?:e-?\d+)?')

# Nur Typen, die die Airline auch fliegt. Ryanairs A320 gehören Lauda und sehen anders aus, darum fehlen sie.
FLEET = {
    'RYR': ('B738', 'B38M'),
    'EWG': ('A319', 'A320', 'A320N', 'A21N'),
    'BAW': ('A319', 'A320', 'A320N', 'A321', 'A21N', 'A35K', 'B788', 'B789', 'B78X', 'B77W', 'E190'),
    'AFR': ('A319', 'A320', 'A321', 'A223', 'A359', 'B789', 'B78X', 'B77W', 'E190'),
    'WZZ': ('A320', 'A320N', 'A321', 'A21N'),
    'SWISS': ('BCS1', 'A223', 'A320', 'A320N', 'A321', 'A21N', 'A333', 'A359', 'B77W', 'E195'),
    'EASYJET': ('A319', 'A320', 'A320N', 'A21N'),
    'HELVETIC': ('E190', 'E290', 'E295'),
    'LUFTHANSA': ('A319', 'A320', 'A320N', 'A321', 'A21N', 'A333', 'A359', 'B789'),
}

BELLY = 1.05    # bis hier reicht Bauchfarbe: knapp unter den Rumpf, aber nicht über das Fahrwerk


# ---------- Schriftzüge aus den Logos ----------
def _embedded(code: str) -> bytes:
    svg = (LOGOS / f'{code}.svg').read_text(encoding='utf-8')
    return base64.b64decode(re.search(r'base64,([^"]+)', svg)[1])


def _simplify(p: list, tol: float) -> list:
    """Douglas-Peucker ohne Rekursion."""
    keep, stack = {0, len(p) - 1}, [(0, len(p) - 1)]
    while stack:
        a, b = stack.pop()
        (x1, y1), (x2, y2) = p[a], p[b]
        n = ((x2 - x1) ** 2 + (y2 - y1) ** 2) ** 0.5
        best, at = tol, None
        for i in range(a + 1, b):
            x, y = p[i]
            d = abs((x2 - x1) * (y1 - y) - (x1 - x) * (y2 - y1)) / n if n else ((x - x1) ** 2 + (y - y1) ** 2) ** 0.5
            if d > best:
                best, at = d, i
        if at is not None:
            keep.add(at)
            stack += [(a, at), (at, b)]
    return [p[i] for i in sorted(keep)]


def trace(mask: Image.Image, tol: float = 0.35) -> str:
    """Umriss einer Graustufenmaske als Pfad (Marching Squares mit Zwischenwerten)."""
    w, h = mask.width + 2, mask.height + 2
    pad = Image.new('L', (w, h))
    pad.paste(mask, (1, 1))
    px = pad.tobytes()
    nxt = {}

    def cut(x1, y1, x2, y2):
        a, b = px[y1 * w + x1], px[y2 * w + x2]
        t = (127.5 - a) / (b - a)
        return x1 + (x2 - x1) * t - 1, y1 + (y2 - y1) * t - 1

    for y in range(h - 1):
        for x in range(w - 1):
            tl, tr = px[y * w + x] > 127, px[y * w + x + 1] > 127
            bl, br = px[(y + 1) * w + x] > 127, px[(y + 1) * w + x + 1] > 127
            if tl == tr == bl == br:
                continue
            top = ('h', x, y), lambda: cut(x, y, x + 1, y)
            bot = ('h', x, y + 1), lambda: cut(x, y + 1, x + 1, y + 1)
            lef = ('v', x, y), lambda: cut(x, y, x, y + 1)
            rig = ('v', x + 1, y), lambda: cut(x + 1, y, x + 1, y + 1)
            segs = {(1, 0, 0, 0): [(lef, top)], (0, 1, 0, 0): [(top, rig)], (0, 0, 0, 1): [(rig, bot)],
                    (0, 0, 1, 0): [(bot, lef)], (1, 1, 0, 0): [(lef, rig)], (0, 1, 0, 1): [(top, bot)],
                    (0, 0, 1, 1): [(rig, lef)], (1, 0, 1, 0): [(bot, top)], (0, 1, 1, 1): [(top, lef)],
                    (1, 0, 1, 1): [(rig, top)], (1, 1, 1, 0): [(bot, rig)], (1, 1, 0, 1): [(lef, bot)],
                    (1, 0, 0, 1): [(lef, top), (rig, bot)], (0, 1, 1, 0): [(top, rig), (bot, lef)]}
            for (ka, fa), (kb, _) in segs[(tl, tr, bl, br)]:
                nxt[ka] = (kb, fa())
    out = []
    while nxt:
        start = key = next(iter(nxt))
        pts = []
        while key in nxt:
            key, p = nxt.pop(key)
            pts.append(p)
        if key == start and len(pts) > 8:
            half = len(pts) // 2
            pts = _simplify(pts[:half + 1], tol)[:-1] + _simplify(pts[half:] + pts[:1], tol)[:-1]
            out.append('M' + 'L'.join(f'{x:.1f} {y:.1f}' for x, y in pts) + 'Z')
    return ''.join(out)


@lru_cache
def eurowings() -> tuple:
    """(Schriftzug, blaue Feder, rote Federn, Breite, Höhe)"""
    img = Image.open(io.BytesIO(_embedded('EWG'))).convert('RGBA')
    r, _, _, a = img.split()
    pr, pa = r.load(), a.load()
    blue, red = Image.new('L', img.size), Image.new('L', img.size)
    pb, pd = blue.load(), red.load()
    for y in range(img.height):
        for x in range(img.width):
            (pb if pr[x, y] < 70 and pa[x, y] else pd)[x, y] = pa[x, y]
    split = round(img.width * 0.775)          # links davon nur Schrift
    top = round(img.height * 0.52)
    word, wings = red.copy(), red.copy()
    word.paste(0, (split, 0, img.width, top))
    wings.paste(0, (0, 0, split, img.height))
    wings.paste(0, (0, top, img.width, img.height))
    return trace(word), trace(blue), trace(wings), img.size


@lru_cache
def wizz() -> tuple:
    img = Image.open(io.BytesIO(_embedded('WZZ'))).convert('RGBA')
    return trace(img.getchannel('A')), img.size


@lru_cache
def silhouette(code: str, left: float = 0.0) -> str:
    """Umriss eines einfarbigen Logos, wahlweise erst ab einem Anteil der Breite."""
    mask = Image.open(io.BytesIO(_embedded(code))).convert('RGBA').getchannel('A')
    mask.paste(0, (0, 0, round(mask.width * left), mask.height))
    return trace(mask)


def vector_paths(code: str) -> list:
    """(Pfad, Farbe) aus einem eingebetteten SVG-Logo."""
    svg = _embedded(code).decode()
    out = []
    for tag in re.findall(r'<path[^>]*>', svg):
        fill = re.search(r'fill="([^"]+)"', tag)
        out.append((re.search(r' d="([^"]+)"', tag)[1], fill[1] if fill else '#000'))
    return out


def ink_box(paths: list) -> tuple:
    """Gezeichneter Bereich von Pfaden, gemessen am gerenderten Bild."""
    body = ''.join(f'<path d="{d}"/>' for d in paths)
    img = _render(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="-10 -10 1000 250" width="4000" height="1000">{body}</svg>')
    x1, y1, x2, y2 = img.getchannel('A').getbbox()
    return x1 / 4 - 10, y1 / 4 - 10, x2 / 4 - 10, y2 / 4 - 10


def _render(svg: str) -> Image.Image:
    return Image.open(io.BytesIO(resvg_py.svg_to_bytes(svg_string=svg))).convert('RGBA')


# RYANAIR in breiten, fetten Buchstaben wie auf dem Rumpf (Höhe 100)
_R = 'M{0} 0H{1}Q{2} 0 {2} 31Q{2} 55 {3} 60L{4} 100H{5}L{6} 63H{7}V100H{0}ZM{7} 22V43H{8}Q{9} 43 {9} 32Q{9} 22 {8} 22Z'


def _letter_r(x):
    return _R.format(*(x + d for d in (0, 72, 104, 78, 112, 78, 48, 28, 64, 75)))


def _letter_a(x):
    return (f'M{x} 100L{x + 42} 0H{x + 80}L{x + 122} 100H{x + 91}L{x + 83} 79H{x + 38}L{x + 30} 100Z'
            f'M{x + 47} 57H{x + 74}L{x + 61} 22Z')


RYANAIR = (_letter_r(0) + 'M104 0H138L163 36L188 0H222L177 62V100H149V62Z' + _letter_a(212)
           + 'M344 0H374L424 59V0H452V100H422L372 41V100H344Z' + _letter_a(462) + 'M594 0H622V100H594Z' + _letter_r(638))
RYANAIR_W = 750

# Harfe mit Flügelfigur, Feld 100 x 100: Körper mit Bogen, dann vier Saiten
HARP = ('M14 4C20 1 26 5 25 12C24 16 22 18 23 21C40 6 68 4 100 10C88 14 80 18 70 20C50 17 34 22 27 33'
        'C22 46 30 66 54 97C24 78 4 52 9 30C3 30 0 27 1 24C6 22 9 20 10 16C9 11 10 7 14 4Z'
        'M37 29L45 26C39 38 38 48 41 58L36 52C33 44 33 37 37 29ZM51 25L60 24C50 40 47 54 49 70L44 63C42 48 44 37 51 25Z'
        'M66 25L76 23C62 43 57 62 57 84L51 76C50 57 54 41 66 25ZM82 22L94 17C76 40 67 60 60 92C58 66 65 43 82 22Z')


# ---------- Ein Profil ----------
class Profile:
    def __init__(self, typ: str):
        self.typ = typ
        self.svg = (PROFILES / f'{typ}_NEUTRAL.svg').read_text(encoding='utf-8')
        s = self.svg
        self.outline = re.search(r'<clipPath id="[^"]+c"><path d="([^"]+)"([^>]*)>', s)
        g = re.search(r'<linearGradient id="[^"]+g"[^>]*y1="([-\d.]+)"[^>]*y2="([-\d.]+)"', s)
        self.top, self.bottom = float(g[1]), float(g[2])
        self.fin = re.search(r'<path d="([^"]+)" fill="#dcdad3">', s)[1]
        self.engine = re.search(r'<path d="([^"]+)" fill="#ecebe5">', s)[1]
        xs = [float(n) for n in NUM.findall(self.engine)[0::2]]
        ys = [float(n) for n in NUM.findall(self.engine)[1::2]]
        self.eng = min(xs), min(ys), max(xs), max(ys)
        win = re.search(r'<g fill="#3a4651">(.*?)</g>', s, re.S)[1]
        ws = [(float(x), float(y), float(h)) for x, y, h in
              re.findall(r'<rect x="([-\d.]+)" y="([-\d.]+)" width="[\d.]+" height="([\d.]+)"', win)]
        front = min(ws)
        self.win_top = (front[1] - self.top) / (self.bottom - self.top)
        self.win_bot = (front[1] + front[2] - self.top) / (self.bottom - self.top)
        self._measure()
        self.win_s = (front[0] - self.nose) / self.length

    def _measure(self):
        """Länge und Kanten des Leitwerks am gerenderten Umriss."""
        k, x0, y0, w, h = 20, -3, -21, 80, 22
        img = _render(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{x0} {y0} {w} {h}" width="{w * k}" height="{h * k}">'
                      f'<clipPath id="f"><path d="{self.fin}"/></clipPath><g clip-path="url(#f)">'
                      f'<path d="{self.outline[1]}"/></g></svg>').getchannel('A').point(lambda a: 255 if a > 127 else 0)
        all_ = _render(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{x0} {y0} {w} {h}" width="{w * k}" height="{h * k}">'
                       f'<path d="{self.outline[1]}"/></svg>').getchannel('A').getbbox()
        nose = all_[0] / k + x0
        self.nose = nose if nose < -0.5 else 0.0     # die 787-9 beginnt links vom Nullpunkt
        self.length = all_[2] / k + x0 - self.nose
        box = img.getbbox()
        self.tip = box[1] / k + y0
        self.root = self.top
        rows = {}
        for v in (0.35, 0.8):
            y = round((self._vy(v) - y0) * k)
            b = img.crop((0, y, img.width, y + 1)).getbbox()
            rows[v] = b[0] / k + x0, b[2] / k + x0
        self.edge = [((rows[0.8][i] - rows[0.35][i]) / 0.45, rows[0.35][i]) for i in (0, 1)]

    def _vy(self, v):
        return self.root + (self.tip - self.root) * v

    def body(self, s, r):
        return self.nose + s * self.length, self.top + (self.bottom - self.top) * r

    def at_fin(self, u, v):
        le, te = (m * (v - 0.35) + b for m, b in self.edge)
        return le + (te - le) * u, self._vy(v)

    # ---------- Zeichenhilfen ----------
    def shape(self, pts, fill, where='body') -> str:
        """Fläche. Punkte mit sechs Werten sind Kurvenstücke (zwei Kontrollpunkte, Ziel)."""
        f = self.body if where == 'body' else self.at_fin
        d = ''
        for i, p in enumerate(pts):
            pairs = [f(*p[j:j + 2]) for j in range(0, len(p), 2)]
            d += ('M' if not i else 'C' if len(pairs) == 3 else 'L') + ' '.join(f'{x:.3f} {y:.3f}' for x, y in pairs)
        return f'<path d="{d}Z" fill="{fill}"/>'

    def place(self, inner: str, box, s, r1, r2) -> str:
        """Setzt eine Zeichnung mit Feld box so auf den Rumpf, dass sie bei s beginnt und von r1 bis r2 reicht."""
        x, y = self.body(s, r1)
        k = (self.bottom - self.top) * (r2 - r1) / (box[3] - box[1])
        return f'<g transform="translate({x - box[0] * k:.3f} {y - box[1] * k:.3f}) scale({k:.5f})">{inner}</g>'

    def width_s(self, box, r1, r2) -> float:
        return (box[2] - box[0]) * (self.bottom - self.top) * (r2 - r1) / (box[3] - box[1]) / self.length

    def build(self, code: str) -> str:
        art = DRAW[code](self)
        pid = f'p{self.typ.lower()}'
        s = self.svg.replace(f'{pid}neutral', f'{pid}{code.lower()}')
        i = f'{pid}{code.lower()}'
        defs = (f'<clipPath id="{i}t"><path d="{self.fin}"/></clipPath>'
                f'<clipPath id="{i}n"><path d="{self.engine}"/></clipPath>{art.get("defs", "").replace("@", i)}')
        s = s.replace('</defs>', defs + '</defs>', 1)
        # Rumpf: ganz unten in der ausgeschnittenen Gruppe, damit Schattierung, Fahrwerk und Fenster darüber liegen
        body = f'<g>{art["body"].replace("@", i)}</g>'
        s, n = re.subn(rf'(<g clip-path="url\(#{i}c\)">)', lambda m: m[1] + body, s, count=1)
        assert n == 1, self.typ
        # Schriftzüge über der Schattierung, sonst bleicht der Glanz sie aus; Triebwerk und Fenster liegen weiter darüber
        fin = (art['titles'].replace('@', i) + f'<path d="{self.fin}" fill="{art["fin_base"]}"/>'f'<g clip-path="url(#{i}t)">{art["fin"]}</g>')
        s, n = re.subn(re.escape(f'<path d="{self.fin}" fill="#dcdad3">') + r'\s*</path>', lambda _: fin, s)
        assert n == 1, self.typ
        eng = f'<path d="{self.engine}" fill="{art["engine"]}"/>'
        if art.get('engine_art'):
            eng += f'<g clip-path="url(#{i}n)">{art["engine_art"]}</g>'
        s, n = re.subn(re.escape(f'<path d="{self.engine}" fill="#ecebe5">') + r'\s*</path>', lambda _: eng, s)
        assert n == 1, self.typ
        s = s.replace('fill="#fbfbf8"', f'fill="{art.get("white", "#ffffff")}"')
        s = re.sub(r'(<text [^>]*fill=")#6b6962("[^>]*>@@REG@@)', rf'\g<1>{art["reg"]}\g<2>', s)
        if art.get('reg_at'):                # Kennzeichen verschieben, wo es sonst auf einer Farbkante läge
            x, y = self.body(*art['reg_at'])
            s = re.sub(r'<text x="[-\d.]+" y="[-\d.]+"([^>]*>@@REG@@)', rf'<text x="{x:.3f}" y="{y:.3f}"\g<1>', s)
        return s


def ryanair(p: Profile) -> dict:
    navy, gold = '#0d2a6b', '#f4c217'
    line = [(-0.02, 0.80), (0.03, 0.74, 0.08, 0.62, 0.16, 0.60), (0.40, 0.60), (0.74, 0.60),
            (0.84, 0.60, 0.92, 0.48, 1.02, 0.34)]
    t = 0.045
    belly = [(-0.02, 0.80 + t), (0.03, 0.74 + t, 0.08, 0.62 + t, 0.16, 0.60 + t), (0.40, 0.60 + t), (0.74, 0.60 + t),
             (0.84, 0.60 + t, 0.92, 0.48 + t, 1.02, 0.34 + t)]
    close = [(1.02, BELLY), (-0.02, BELLY)]
    harp = f'<path d="{HARP}" fill="{navy}" fill-rule="evenodd"/>'
    word = f'<path d="{RYANAIR}" fill="{navy}" fill-rule="evenodd"/>'
    r1, r2 = 0.10, 0.52
    hs = max(0.145, p.win_s - 0.005)
    ws = hs + p.width_s((0, 0, 100, 100), r1, r2) + 0.008
    x1, y1, x2, y2 = p.eng
    ye = y1 + (y2 - y1) * 0.62
    # Harfe am Leitwerk: so gross wie die Tiefe in der Mitte zulässt
    (a, _), (b, yb) = p.at_fin(0.20, 0.50), p.at_fin(1.02, 0.50)
    k = (b - a) / 100
    return {
        'fin_base': navy, 'engine': '#ffffff', 'reg': navy,
        'body': p.shape(line + close, gold) + p.shape(belly + close, navy),
        'reg_at': (0.74, p.win_top - 0.05),
        'titles': p.place(harp, (0, 0, 100, 100), hs, r1, r2) + p.place(word, (0, 0, RYANAIR_W, 100), ws, r1, r2),
        'fin': f'<g transform="translate({a:.3f} {yb - 50 * k:.3f}) scale({k:.5f})"><path d="{HARP}" fill="{gold}"/></g>',
        'engine_art': f'<rect x="{x1}" y="{ye:.3f}" width="{x2 - x1:.3f}" height="{y2 - ye + 1:.3f}" fill="{navy}"/>'
                      f'<rect x="{x1}" y="{ye:.3f}" width="{x2 - x1:.3f}" height="{(y2 - y1) * 0.07:.3f}" fill="{gold}"/>',
    }


def eurowings_livery(p: Profile) -> dict:
    red, blue, light, grey = '#8a1a54', '#3fa9dc', '#86d3ea', '#c9c9c6'
    word, feather, feathers, size = eurowings()
    title = f'<path d="{word}" fill="{red}" fill-rule="evenodd"/>'
    mark = f'<path d="{feather}" fill="{blue}"/><path d="{feathers}" fill="{red}"/>'
    wb, mb = ink_box([word]), ink_box([feather, feathers])
    bottom = p.win_top + 0.06                # Unterlänge des g ragt zwischen die Fenster
    return {
        'fin_base': '#ffffff', 'engine': '#ffffff', 'reg': '#3b3b3b',
        'reg_at': (0.60, p.win_top - 0.05),
        'titles': p.place(title, wb, p.win_s, 0.02, bottom)
        + p.place(mark, mb, p.win_s * 0.62, p.win_bot + 0.02, p.win_bot + 0.16),
        # blaue Schale vor dem Leitwerk, dahinter die rote Schwinge vom Bauch ins Leitwerk
        'body': p.shape([(0.655, 0.30), (0.665, 0.62, 0.72, 0.72, 0.775, 0.60), (0.80, 0.52, 0.82, 0.30, 0.86, -0.1), (0.76, -0.1),
                   (0.73, 0.16, 0.70, 0.24, 0.655, 0.30)], grey)
        + p.shape([(0.665, 0.27), (0.68, 0.50, 0.72, 0.60, 0.77, 0.50), (0.80, 0.42, 0.82, 0.20, 0.85, -0.1), (0.77, -0.1),
                   (0.74, 0.10, 0.71, 0.20, 0.665, 0.27)], blue)
        + p.shape([(0.70, 1.15), (0.77, 0.90, 0.80, 0.45, 0.835, -0.1), (0.93, -0.1), (0.92, 0.30, 0.89, 0.75, 0.84, 1.15)], red)
        + p.shape([(0.88, 1.0), (0.91, 0.62, 0.94, 0.42, 1.02, 0.30), (1.02, 1.0)], red),
        'fin': p.shape([(-0.5, 0.60), (0.2, 0.70, 0.6, 0.74, 1.2, 0.92), (1.2, 1.3), (-0.5, 1.3)], grey, 'fin')
        + p.shape([(-0.5, 0.65), (0.2, 0.73, 0.6, 0.80, 1.2, 1.00), (1.2, 1.3), (-0.5, 1.3)], blue, 'fin')
        + p.shape([(-0.5, 0.72), (0.2, 0.84), (1.2, 1.02), (1.2, 1.3), (-0.5, 1.3)], light, 'fin')
        + p.shape([(-0.30, -0.15), (-0.05, 0.10, 0.02, 0.38, 0.32, 0.50), (0.52, 0.55, 0.75, 0.54, 0.95, 0.54),
                   (0.85, 0.36, 0.72, 0.12, 0.42, -0.15)], red, 'fin'),
    }


def british_airways(p: Profile) -> dict:
    navy, red = '#1b2a63', '#c8202f'
    subs = [d for d, _ in vector_paths('BAW')]
    title = f'<path d="{"".join(subs)}" fill="{navy}" fill-rule="evenodd"/>'
    r2 = min(p.win_bot + 0.215, 0.645)       # bleibt über dem blauen Bauch
    r1 = r2 - 0.17
    h = (p.bottom - p.top) / p.length        # Rumpfhöhe in Längenanteilen, damit das Band auf jedem Typ gleich aussieht
    a, ry = p.win_s - 0.62 * h, p.win_top - 0.17

    def band(*pts):
        return [tuple(v * h + a if not j % 2 else v + ry for j, v in enumerate(q)) for q in pts]

    return {
        'fin_base': '#ffffff', 'engine': navy, 'reg': navy,
        'body': p.shape([(-0.02, 0.70), (0.05, 0.68), (0.2, 0.67), (1.02, 0.67), (1.02, BELLY), (-0.02, BELLY)], navy)
        + p.shape([(0.945, -0.2), (1.02, -0.2), (1.02, 1.1), (0.955, 1.1), (0.94, 0.7, 0.935, 0.2, 0.945, -0.2)], red),
        # Band: oben rot nach hinten auslaufend, unten blau unter der Falte
        'titles': p.shape(band((0, 0.17), (0.08, 0.03, 0.20, 0, 0.36, 0), (0.70, 0, 0.95, 0.03, 1.20, 0.075),
                               (0.85, 0.075, 0.45, 0.07, 0.22, 0.10), (0.12, 0.115, 0.05, 0.14, 0, 0.17)), red)
        + p.shape(band((0, 0.18), (0.06, 0.145, 0.14, 0.125, 0.24, 0.12), (0.22, 0.17, 0.27, 0.22, 0.46, 0.27),
                       (0.25, 0.31, 0.06, 0.28, 0, 0.18)), navy)
        + p.place(title, ink_box(subs), p.win_s - 0.08 * h, r1, r2),
        'fin': p.shape([(-0.1, 0.44), (0.25, 0.50, 0.45, 0.72, 1.1, 0.83), (1.1, 0.55), (0.6, 0.56, 0.35, 0.44, -0.1, 0.44)], red, 'fin')
        + p.shape([(-0.1, 0.33), (0.25, 0.40, 0.55, 0.44, 1.1, 0.45), (1.1, 0.13), (0.65, 0.20, 0.45, 0.30, -0.1, 0.33)], navy, 'fin')
        + p.shape([(-0.6, 0.02), (-0.1, 0.26), (0.25, 0.20, 0.55, 0.10, 1.1, -0.04), (1.1, -0.2), (-0.6, -0.2)], red, 'fin'),
    }


def air_france(p: Profile) -> dict:
    navy, red = '#0a1d4d', '#e4102d'
    paths = vector_paths('AFR')
    title = ''.join(f'<path d="{d}" fill="{red if f.upper() == "#F00" else navy}" fill-rule="evenodd"/>' for d, f in paths)

    def stripe(a, b, c, d, col):
        return p.shape([(a, -0.2), (c, 1.1), (d, 1.1), (b, -0.2)], col, 'fin')

    return {
        'fin_base': '#ffffff', 'engine': '#ffffff', 'reg': navy,
        'body': '', 'titles': p.place(title, ink_box([d for d, _ in paths]), p.win_s, max(0.03, p.win_top - 0.235), p.win_top - 0.045),
        'fin': stripe(0.06, 0.29, 0.40, 0.70, navy) + stripe(0.40, 0.49, 0.84, 0.97, navy)
        + stripe(0.59, 0.65, 1.08, 1.17, navy) + stripe(0.76, 1.40, 1.36, 2.20, red),
    }


def wizz_air(p: Profile) -> dict:
    pink, indigo = '#c4137f', '#2b2a86'
    logo, (w, h) = wizz()
    mark = f'<path d="{logo}" fill="url(#@w)" fill-rule="evenodd"/>'
    size = (p.bottom - p.top) * 0.135
    x, y = p.body(0.635, p.win_top - 0.06)
    x1, y1, x2, y2 = p.eng
    es = (x2 - x1) * 0.125
    return {
        'fin_base': indigo, 'engine': pink, 'reg': '#ffffff', 'reg_at': (0.84, 0.55),
        'defs': f'<linearGradient id="@w" gradientUnits="userSpaceOnUse" x1="0" y1="0" x2="0" y2="{h}">'
                f'<stop offset="0" stop-color="{pink}"/><stop offset="1" stop-color="{indigo}"/></linearGradient>',
        'body': p.shape([(0.455, -0.2), (0.435, 0.3, 0.43, 0.7, 0.44, 1.6), (1.02, 1.6), (1.02, -0.2)], pink)
        + p.shape([(0.70, 1.2), (0.84, -0.1), (1.02, -0.1), (1.02, 1.2)], indigo),
        'titles': p.place(mark, ink_box([logo]), p.win_s + 0.005, 0.06, 0.56 if p.length > 40 else 0.47)
        + f'<text x="{x:.3f}" y="{y:.3f}" font-size="{size:.3f}" font-family="Inter, sans-serif" font-weight="800" '
          f'fill="#ffffff">wizzair.com</text>',
        'fin': p.shape([(-0.6, 0.05), (0, 0.30), (1.1, 0.80), (1.1, 1.3), (-0.6, 1.3)], pink, 'fin'),
        'engine_art': f'<text x="{(x1 + x2) / 2:.3f}" y="{y1 + (y2 - y1) * 0.42:.3f}" text-anchor="middle" font-size="{es:.3f}" '
                      f'font-family="Inter, sans-serif" font-weight="700" fill="#ffffff">wizzair.com</text>',
    }


def swiss(p: Profile) -> dict:
    red = '#e2001a'
    word = silhouette('SWR', 0.33)           # links davon steht im Logo das Leitwerk
    lo, hi = 0.10, 0.84
    x, y = p.at_fin(0.51, (lo + hi) / 2)
    a = abs(p.tip - p.root) * (hi - lo) * 0.27    # halbe Kreuzbreite, Balken im Verhältnis 7:6 wie im Wappen
    b = a * 0.3
    cross = (f'M{x - b:.3f} {y - a:.3f}H{x + b:.3f}V{y - b:.3f}H{x + a:.3f}V{y + b:.3f}H{x + b:.3f}V{y + a:.3f}'
             f'H{x - b:.3f}V{y + b:.3f}H{x - a:.3f}V{y - b:.3f}H{x - b:.3f}Z')
    return {
        'fin_base': '#ffffff', 'engine': '#ffffff', 'reg': '#3b3b3b', 'reg_at': (0.71, p.win_bot + 0.16),
        'body': '', 'titles': p.place(f'<path d="{word}" fill="{red}" fill-rule="evenodd"/>', ink_box([word]), p.win_s, 0.12, 0.50),
        'fin': p.shape([(-1.5, lo), (1.5, lo), (1.5, hi), (-1.5, hi)], red, 'fin') + f'<path d="{cross}" fill="#ffffff"/>',
    }


def easyjet(p: Profile) -> dict:
    orange = '#ff6600'
    d = silhouette('EZY')
    box = ink_box([d])
    word = f'<path d="{d}" fill="#ffffff" fill-rule="evenodd"/>'
    low = p.win_bot + 0.05
    # Schriftzug am Leitwerk: läuft parallel zur Vorderkante nach oben
    (x1, y1), (x2, y2) = p.at_fin(0, 0.0), p.at_fin(0, 1.0)
    run = math.hypot(x2 - x1, y2 - y1)
    k = run * 0.78 / (box[2] - box[0])
    x, y = p.at_fin(0.45, 0.48)
    turn = math.degrees(math.atan2(y2 - y1, x2 - x1))
    return {
        'fin_base': orange, 'engine': orange, 'reg': '#3b3b3b', 'reg_at': (0.70, p.win_top - 0.05),
        # Band vom Cockpit über das Dach, unter dem Flügel durch bis zur Spitze am Bauch; dazu das ganze Heck
        'body': p.shape([(0.035, 0.30), (0.05, low, 0.08, low, 0.10, low), (0.20, low), (0.34, low + 0.03, 0.46, 0.66, 0.70, 0.95),
                         (0.60, 0.62, 0.48, 0.12, 0.28, -0.08), (0.035, -0.08)], orange)
        + p.shape([(0.725, BELLY), (0.76, 0.80, 0.79, 0.35, 0.82, -0.08), (0.935, -0.08), (0.935, BELLY)], orange),
        'titles': p.place(word, box, p.win_s, 0.05, p.win_top - 0.02),
        'fin': f'<g transform="translate({x:.3f} {y:.3f}) rotate({turn:.2f}) scale({k:.5f}) '
               f'translate({-(box[0] + box[2]) / 2:.2f} {-(box[1] + box[3]) / 2:.2f})">{word}</g>',
    }


def lufthansa(p: Profile) -> dict:
    navy = '#0a1d3d'
    svg = (Path(__file__).parent / 'lufthansa-schriftzug.svg').read_text(encoding='utf-8')
    word = re.search(r' d="([^"]+)"', svg)[1]
    crane = silhouette('DLH')                # Feld 930 x 930
    x, y = p.at_fin(0.50, 0.40)
    k = abs(p.tip - p.root) * 0.50 / 930
    return {
        'fin_base': navy, 'engine': '#ffffff', 'reg': '#3b3b3b', 'reg_at': (0.68, p.win_bot + 0.14),
        'body': p.shape([(0.71, BELLY), (0.755, 0.62, 0.785, 0.25, 0.815, -0.08), (0.935, -0.08), (0.935, BELLY)], navy),
        'titles': p.place(f'<path d="{word}" fill="{navy}"/>', ink_box([word]), p.win_s, 0.045, p.win_top - 0.045),
        'fin': f'<g transform="translate({x - 465 * k:.3f} {y - 465 * k:.3f}) scale({k:.6f})">'
               f'<path d="{crane}" fill="#ffffff" fill-rule="evenodd"/></g>',
    }


def helvetic(p: Profile) -> dict:
    red, dark = '#e4002b', '#2b2b2d'
    word = silhouette('OAW')                 # mit dem kleinen «airways» unter dem Schriftzug
    x, y = p.at_fin(0.53, 0.42)
    a = abs(p.tip - p.root) * 0.18           # halbe Kreuzbreite, Balken im Verhältnis 7:6 wie im Wappen
    b = a * 0.3
    cross = (f'M{x - b:.3f} {y - a:.3f}H{x + b:.3f}V{y - b:.3f}H{x + a:.3f}V{y + b:.3f}H{x + b:.3f}V{y + a:.3f}'
             f'H{x - b:.3f}V{y + b:.3f}H{x - a:.3f}V{y - b:.3f}H{x - b:.3f}Z')
    return {
        'fin_base': red, 'engine': '#ffffff', 'reg': dark, 'reg_at': (0.66, p.win_bot + 0.14),
        # das Rot läuft vom Leitwerk schräg nach vorne unter den Bauch
        'body': p.shape([(0.70, BELLY), (0.78, 0.92, 0.83, 0.55, 0.865, -0.08), (1.02, -0.08), (1.02, BELLY)], red),
        'titles': p.place(f'<path d="{word}" fill="{dark}" fill-rule="evenodd"/>', ink_box([word]), p.win_s, 0.05, 0.62),
        'fin': f'<path d="{cross}" fill="#ffffff"/>',
    }


DRAW = {'HELVETIC': helvetic, 'SWISS': swiss, 'EASYJET': easyjet, 'LUFTHANSA': lufthansa, 'RYR': ryanair, 'EWG': eurowings_livery, 'BAW': british_airways, 'AFR': air_france, 'WZZ': wizz_air}


def draw(code: str) -> str:
    for typ in FLEET[code]:
        (PROFILES / f'{typ}_{code}.svg').write_text(Profile(typ).build(code), encoding='utf-8', newline='\n')
    return f'{code}: {len(FLEET[code])} Profile'


def main(codes):
    with ProcessPoolExecutor(max_workers=3) as pool:
        for line in pool.map(draw, codes or FLEET):
            print(line)


if __name__ == '__main__':
    main(sys.argv[1:])
