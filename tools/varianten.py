"""Leitet Profile verwandter Typen aus einem bestehenden Profil ab.

Ein längerer oder kürzerer Rumpf entsteht wie im Flugzeugbau: Vor und hinter dem Flügel
werden Rumpfstücke eingesetzt oder herausgenommen. Das Werkzeug verschiebt dazu alle
Vektorpunkte hinter der Schnittstelle, ergänzt oder entfernt Fenster im gleichen Abstand
und zerlegt die eingebettete Strichzeichnung (PNG) in passende Streifen.

    .venv/Scripts/python.exe tools/varianten.py [TYP ...]

Ohne Angabe entstehen alle Varianten aus VARIANTEN, jeweils für jedes einfache
Farbschema (NEUTRAL, SWR, EZY, DLH), das das Grundprofil hat. Die gezeichneten
Liveries entstehen danach mit tools/liveries.py aus dem neutralen Profil.

Masse in Einheiten der Zeichnung (Meter, ausser bei Grundprofilen, deren Zeichnung
leicht gestreckt ist). Schnittstellen liegen zwischen zwei Fenstern und dort, wo die
Strichzeichnung nur waagrechte Linien hat.
"""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PROFILES = ROOT / 'app' / 'profiles'
SCHEMES = ('NEUTRAL', 'SWR', 'EZY', 'DLH')

# ('ein', a, L[, {...}]): an Stelle a ein Stück der Länge L einsetzen; die Fenster der
#   Fenster und Strichzeichnung wird mit Kacheln aus dem letzten
#   Fensterabstand vor a aufgefüllt ('tile' = Fensterabstand, L ein Vielfaches davon).
#   'band': (y_oben, y_unten) bleibt in den Kacheln leer (Flügelkante über dem Rumpf).
# ('weg', a, b[, {...}]): das Stück von a bis b herausnehmen.
# 'keep': Vieleck rechts von a, das beim vorderen Teil bleibt (Winglet, Flügelhinterkante).
# ('leitwerk', x, y, f): alles hinter x oberhalb von y um den Faktor f höher.
# ('ohne', Vieleck, ...): Striche des Grundprofils in diesen Flächen weglassen (Tür, die der Variante fehlt).
# slope: So steil steigt der Rumpf im Grundprofil nach hinten an; ax: Hauptfahrwerk, bleibt auf dem Boden.
# Hinterkante des 787-Flügels über dem Rumpf und Winglet der 737-800
K789 = [(39.05, -6.5), (39.05, -8.12), (43.9, -8.12), (43.9, -7.7)]
K738 = [(23.05, -2.2), (24.07, -2.8), (25.0, -4.3), (25.55, -5.25), (26.3, -5.25), (26.3, -40), (23.05, -40)]
# Flügelspitze der 777 vor dem Rumpf
K77W = [(47.10, -7.15), (47.10, -7.95), (49.40, -7.95), (49.40, -7.15)]

VARIANTEN = {
    'E195': dict(base='E190', name='Embraer 195', length=38.65, span=28.72,
                 ops=[('ein', 10.17, 1.612, {'tile': 0.806}), ('ein', 23.87, 0.806, {'tile': 0.806})]),
    'BCS1': dict(base='A223', name='Airbus A220-100', length=35.0, span=35.1,
                 ops=[('weg', 7.71, 9.95), ('weg', 25.07, 26.75)]),
    'B788': dict(base='B789', name='Boeing 787-8', length=56.72, span=60.12,
                 ops=[('weg', 12.10, 15.862), ('weg', 39.05, 41.558, {'keep': K789})]),
    'B78X': dict(base='B789', name='Boeing 787-10', length=68.28, span=60.12,
                 ops=[('ein', 15.2, 3.135, {'tile': 0.627}),
                      ('ein', 41.43, 2.508, {'tile': 0.627, 'band': (-8.15, -6.6), 'keep': [(41.43, -6.6), (41.43, -8.12), (43.95, -8.12), (43.95, -7.4)]})]),
    'B737': dict(base='B738', name='Boeing 737-700', length=33.63, span=35.79,
                 ops=[('weg', 9.84, 12.888), ('weg', 23.05, 25.59, {'keep': K738})]),
    'A332': dict(base='A333', name='Airbus A330-200', length=58.82, span=60.3,
                 ops=[('weg', 9.35, 12.55), ('weg', 43.0, 44.6), ('leitwerk', 48.0, -8.15, 1.0687)]),
    # 777-200, -200ER, -200LR und Frachter: gleiche Länge, ohne die Tür über dem Flügel
    'B772': dict(base='B77W', name='Boeing 777-200', length=63.73, span=60.93,
                 ops=[('weg', 19.05, 24.38), ('weg', 47.10, 50.25, {'keep': K77W}), ('weg', 52.50, 54.15),
                      ('ohne', [(32.25, -7.35), (33.65, -7.35), (33.65, -6.0), (32.25, -5.9)], [(32.25, -5.42), (33.65, -5.5), (33.65, -5.0), (32.25, -5.0)])]),
    'CRJX': dict(base='CRJ9', name='Bombardier CRJ1000', length=39.13, span=26.18, slope=0.037, ax=19.77,
                 ops=[('ein', 12.05, 1.622, {'tile': 0.811}), ('ein', 25.40, 1.28, {'tile': 0.64})]),
}

NUM = r'-?\d*\.?\d+(?:e-?\d+)?'


def fmt(v):
    s = f'{v:.3f}'.rstrip('0').rstrip('.')
    return '0' if s in ('-0', '') else s


def inside(x, y, poly):
    hit = False
    for (x1, y1), (x2, y2) in zip(poly, poly[1:] + poly[:1]):
        if (y1 > y) != (y2 > y) and x < x1 + (y - y1) * (x2 - x1) / (y2 - y1):
            hit = not hit
    return hit


class Plan:
    def __init__(self, ops, slope=0.0, ax=0.0):
        self.ops = sorted((o for o in ops if o[0] in ('ein', 'weg')), key=lambda o: o[1])
        self.fin = next((o for o in ops if o[0] == 'leitwerk'), None)
        self.ohne = [p for o in ops if o[0] == 'ohne' for p in o[1:]]
        self.slope, self.at = slope, 0.0
        self.at = self.fx(ax) - ax

    def dy(self, dx):
        """Senkrechter Versatz eines um dx verschobenen Teils, damit der ansteigende Rumpf keine Stufe bekommt."""
        return -self.slope * (dx - self.at)

    def fx(self, x, y=None):
        off = 0.0
        for o in self.ops:
            if x < o[1]:
                break
            keep = o[-1].get('keep') if isinstance(o[-1], dict) else None
            if keep and y is not None and inside(x, y, keep):
                return x + off  # bleibt beim vorderen Teil
            if o[0] == 'weg':
                if x < o[2]:
                    return o[1] + off
                off -= o[2] - o[1]
            else:
                off += o[2]
        return x + off

    def pt(self, x, y):
        nx = self.fx(x, y)
        if self.fin and x > self.fin[1] and y < self.fin[2]:
            y = self.fin[2] + (y - self.fin[2]) * self.fin[3]
        return nx, y + self.dy(nx - x)

    def removed(self, x0, x1):
        return any(o[0] == 'weg' and x0 >= o[1] and x1 <= o[2] for o in self.ops)

    def pieces(self):
        """Streifen der Strichzeichnung: (Ausschnitt, Ziel-Verschiebung, Streckung, auszusparende Flächen).

        Eine Fläche «keep» (Vieleck in Zeichnungskoordinaten, rechts der Schnittstelle) bleibt
        unverschoben beim vorderen Teil, etwa ein Winglet, das über die Schnittstelle ragt.
        Der hintere Teil spart diese Fläche und ihr Ziel aus, damit nichts doppelt erscheint.
        """
        out, cur, off, minus = [], -100.0, 0.0, []
        for o in self.ops:
            a, opt = o[1], (o[-1] if isinstance(o[-1], dict) else {})
            keep = opt.get('keep')
            out.append(((cur, a), off, 1.0, minus))
            minus = []
            if keep:
                out.append((keep, off, 1.0, []))
            if o[0] == 'weg':
                d = o[2] - a
                off -= d
                cur = o[2]
                if keep:
                    minus = [keep, [(x + d, y) for x, y in keep]]
            else:
                L, w = o[2], opt['tile']
                band = opt.get('band')
                cut = [[(a - w - 0.2, band[0]), (a + 0.2, band[0]), (a + 0.2, band[1]), (a - w - 0.2, band[1])]] if band else []
                j = 0.0
                while j < L - 1e-6:  # Kacheln aus dem letzten Fensterabstand vor a
                    out.append(((a - w, a), off + j + w, 1.0, cut))
                    j += w
                off += L
                cur = a
                if keep:
                    minus = [keep]
        out.append(((cur, 300.0), off, 1.0, minus))
        return out


def map_path(d, plan, drop_inside=True):
    if not set(re.findall(r'[A-Za-df-z]', d)) <= set('MLCZH'):
        return d  # relative Befehle (Person): nicht anfassen
    subs = re.findall(r'M[^M]*', d)
    out = []
    for sp in subs:
        nums = [float(v) for v in re.findall(NUM, sp)]
        xs = nums[0::2]
        if drop_inside and xs and plan.removed(min(xs), max(xs)) and 'H' not in sp:
            continue
        toks = re.findall(r'[MLCZH]|' + NUM, sp)
        res, cmd, buf = [], None, []
        for t in toks:
            if t in 'MLCZH':
                cmd = t
                res.append(t)
                continue
            buf.append(float(t))
            if cmd == 'H':
                res.append(fmt(plan.fx(buf.pop())))
            elif len(buf) == 2:
                x, y = plan.pt(*buf)
                res.append(fmt(x) + ' ' + fmt(y))
                buf = []
        out.append(re.sub(r'([MLCZH]) ', r'\1', ' '.join(res)).replace(' Z', 'Z'))
    return ''.join(out)


def shift_y(tag, dy):
    return re.sub(r' y="(' + NUM + ')"', lambda m: f' y="{fmt(float(m[1]) + dy)}"', tag, count=1) if dy else tag


def map_rect(tag, plan, windows=False):
    x = float(re.search(r' x="(' + NUM + ')"', tag)[1])
    w = float(re.search(r' width="(' + NUM + ')"', tag)[1])
    if plan.removed(x, x + w):
        return ''
    if w < 2.5:  # kleine Teile bleiben starr
        nx, nw = plan.fx(x + w / 2) - w / 2, w
    else:
        nx = plan.fx(x)
        nw = plan.fx(x + w) - nx
    tag = re.sub(r' x="' + NUM + '"', f' x="{fmt(nx)}"', tag, count=1)
    tag = shift_y(tag, plan.dy(nx - x))
    return re.sub(r' width="' + NUM + '"', f' width="{fmt(nw)}"', tag, count=1)


def windows_group(inner, plan):
    rects = re.findall(r'<rect [^>]*?(?:/>|></rect>)', inner)
    out = []
    for r in rects:
        m = map_rect(r, plan)
        if m:
            out.append(m)
    for o in plan.ops:
        if o[0] != 'ein':
            continue
        a, L, w = o[1], o[2], o[3]['tile']
        for r in rects:
            x = float(re.search(r' x="(' + NUM + ')"', r)[1])
            if a - w <= x < a:  # Fenster des letzten Abstands vor a wiederholen
                for j in range(1, round(L / w) + 1):
                    nx = plan.fx(x) + j * w
                    out.append(shift_y(re.sub(r' x="' + NUM + '"', f' x="{fmt(nx)}"', r, count=1), plan.dy(nx - x)))
    return ''.join(out)


def derive(code, spec, scheme):
    base = spec['base']
    src = PROFILES / f'{base}_{scheme}.svg'
    if not src.exists():
        return None
    s = src.read_text(encoding='utf-8')
    plan = Plan(spec['ops'], spec.get('slope', 0.0), spec.get('ax', 0.0))
    old_id, new_id = f'p{base.lower()}{scheme.lower()}', f'p{code.lower()}{scheme.lower()}'
    head, dim = s.split('<g stroke="#8b887f"', 1)

    # Fenster zuerst (eigene Gruppe), dann alle übrigen Formen
    head = re.sub(r'(<g fill="#3a4651">)(.*?)(</g>)',
                  lambda m: m[1] + windows_group(m[2], plan) + m[3], head, count=1, flags=re.S)
    parts = re.split(r'(<g fill="#3a4651">.*?</g>)', head, maxsplit=1, flags=re.S)

    def shapes(t):
        t = re.sub(r' d="([^"]*)"', lambda m: f' d="{map_path(m[1], plan)}"', t)
        t = re.sub(r'<rect [^>]*?(?:/>|></rect>)', lambda m: map_rect(m[0], plan), t)
        t = re.sub(r'(<circle cx=")(' + NUM + ')', lambda m: m[1] + fmt(plan.fx(float(m[2]))), t)
        t = re.sub(r'(<text x=")(' + NUM + r')(" y="' + NUM + '" font-size)',
                   lambda m: m[1] + fmt(plan.fx(float(m[2]))) + m[3], t)
        t = re.sub(r'(<linearGradient [^>]*? x1=")(' + NUM + r')(" y1="' + NUM + r'" x2=")(' + NUM + ')',
                   lambda m: m[1] + fmt(plan.fx(float(m[2]))) + m[3] + fmt(plan.fx(float(m[4]))), t)
        return t
    head = ''.join(p if p.startswith('<g fill="#3a4651">') else shapes(p) for p in parts)

    # Strichzeichnung in Streifen zerlegen
    clips = []

    def split_image(m):
        # Bild nur einmal in <defs>, die Streifen verweisen darauf
        clips.append(m[0].replace('<image ', f'<image id="{new_id}i" ', 1))
        img = f'<use href="#{new_id}i"></use>'
        out = []
        for i, (area, dx, sx, minus) in enumerate(plan.pieces()):
            if isinstance(area, tuple):
                x0, x1 = area
                shape = f'<rect x="{fmt(x0)}" y="-40" width="{fmt(x1 - x0)}" height="45" shape-rendering="crispEdges"></rect>'
            else:
                x0 = 0.0
                shape = f'<path d="M{" L".join(fmt(x) + " " + fmt(y) for x, y in area)}Z"></path>'
            clips.append(f'<clipPath id="{new_id}s{i}">{shape}</clipPath>')
            inner = img
            for j, poly in enumerate(minus + plan.ohne):
                cid = f'{new_id}s{i}m{j}'
                ring = 'M' + ' L'.join(fmt(x) + ' ' + fmt(y) for x, y in poly) + 'Z'
                clips.append(f'<clipPath id="{cid}"><path d="M-100 -40H300V5H-100Z{ring}" clip-rule="evenodd"></path></clipPath>')
                inner = f'<g clip-path="url(#{cid})">{inner}</g>'
            if abs(sx - 1) > 1e-6:
                tr = f'translate({fmt(dx + x0)} 0) scale({sx:.5f} 1) translate({fmt(-x0)} 0)'
            else:
                tr = f'translate({fmt(dx)} {fmt(plan.dy(dx))})'
            out.append(f'<g transform="{tr}"><g clip-path="url(#{new_id}s{i})">{inner}</g></g>')
        return ''.join(out)
    head = re.sub(r'<image [^>]*?(?:/>|></image>)', split_image, head, count=1)
    head = head.replace('</defs>', ''.join(clips) + '</defs>', 1)
    head = head.replace(old_id, new_id)

    # Einpassen: Breite 764 px, Höhe 202 px über dem Boden, mittig bei 438
    groups = list(re.finditer(r'<g transform="translate\((' + NUM + r') 208\) scale\((' + NUM + r')\)">', head))
    main = groups[-1]
    k_old = float(main[2])
    body = re.search(r'<path d="([^"]*)"', head[main.start():])  # erster Pfad = Rumpf mit Leitwerk
    nums = [float(v) for v in re.findall(NUM, body[1])]
    x0, x1, top = min(nums[0::2]), max(nums[0::2]), min(nums[1::2])
    k = min(764 / (x1 - x0), 202 / -top)
    tx = 438 - (x0 + x1) / 2 * k
    nose, tail = tx + x0 * k, tx + x1 * k
    head = head[:main.start()] + f'<g transform="translate({tx:.3f} 208) scale({k:.3f})">' + head[main.end():]
    if len(groups) > 1:  # Person in eigener Gruppe (787-9)
        g = groups[0]
        ks = k * float(g[2]) / k_old
        head = head[:g.start()] + f'<g transform="translate({nose:.3f} 208) scale({ks:.3f})">' + head[g.end():]
    head = re.sub(r'(<ellipse cx=")[^"]*(" cy="209" rx=")[^"]*', lambda m: f'{m[1]}438{m[2]}{0.46 * (tail - nose):.3f}', head)
    head = re.sub(r'aria-label="[^"]*"', f'aria-label="Massstabsgetreues Profil {spec["name"]}"', head, count=1)
    length = f'{spec["length"]:.1f}'.replace('.', ',')
    dim = (f' stroke-width="1"><line x1="{nose:.3f}" y1="225" x2="{nose:.3f}" y2="235"></line>'
           f'<line x1="{tail:.3f}" y1="225" x2="{tail:.3f}" y2="235"></line>'
           f'<line x1="{nose:.3f}" y1="230" x2="392" y2="230"></line>'
           f'<line x1="484" y1="230" x2="{tail:.3f}" y2="230"></line></g>'
           f'<text x="438" y="235" text-anchor="middle" font-family="Inter, sans-serif" font-size="14" '
           f'font-weight="600" fill="#55534d">Länge {length} m</text></svg>')
    out = head + '<g stroke="#8b887f"' + dim
    (PROFILES / f'{code}_{scheme}.svg').write_text(out, encoding='utf-8')
    return out


def main(codes):
    meta_path = PROFILES / 'profiles.json'
    meta = json.loads(meta_path.read_text(encoding='utf-8'))
    for code in codes or VARIANTEN:
        spec = VARIANTEN[code]
        made = [sc for sc in SCHEMES if derive(code, spec, sc)]
        meta[code] = {'name': spec['name'], 'length': spec['length'], 'span': spec['span']}
        print(code, 'aus', spec['base'], ':', ', '.join(made))
    meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')


if __name__ == '__main__':
    main(sys.argv[1:])
