"""Zeichnet Profile ohne Vorlage-Strichzeichnung: Pilatus PC-12 und Airbus H125.

    .venv/Scripts/python.exe tools/kleinflugzeuge.py

Alle Masse in Metern, x ab der Nase nach hinten, h über Boden. Die Umrisse folgen den
Herstellermassen (Länge, Höhe, Rotor- und Propellerdurchmesser) und Seitenansichten auf
Wikimedia Commons. Punkte mit 'c' sind Ecken, die übrigen werden weich verbunden.
Stil und Farben wie bei den übrigen Profilen in app/profiles.
"""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PROFILES = ROOT / 'app' / 'profiles'


def fmt(v):
    s = f'{v:.3f}'.rstrip('0').rstrip('.')
    return '0' if s in ('-0', '') else s


def smooth(pts, closed=True):
    """Weicher Pfad durch die Punkte (Catmull-Rom als kubische Bézierkurven)."""
    P = [(p[0], -p[1], len(p) > 2) for p in pts]
    n = len(P)
    d = f'M{fmt(P[0][0])} {fmt(P[0][1])}'
    for i in range(n if closed else n - 1):
        p0, p1, p2, p3 = P[i - 1], P[i], P[(i + 1) % n], P[(i + 2) % n]
        if not closed:
            p0 = P[max(i - 1, 0)]
            p3 = P[min(i + 2, n - 1)]
        if p1[2] and p2[2]:
            d += f'L{fmt(p2[0])} {fmt(p2[1])}'
            continue
        c1 = (p1[0], p1[1]) if p1[2] else (p1[0] + (p2[0] - p0[0]) / 6, p1[1] + (p2[1] - p0[1]) / 6)
        c2 = (p2[0], p2[1]) if p2[2] else (p2[0] - (p3[0] - p1[0]) / 6, p2[1] - (p3[1] - p1[1]) / 6)
        d += f'C{fmt(c1[0])} {fmt(c1[1])} {fmt(c2[0])} {fmt(c2[1])} {fmt(p2[0])} {fmt(p2[1])}'
    return d + ('Z' if closed else '')


def line(*pts):
    return 'M' + 'L'.join(f'{fmt(x)} {fmt(-h)}' for x, h in pts)


def rrect(x, h, w, hh, r):
    return f'<rect x="{fmt(x)}" y="{fmt(-h - hh)}" width="{fmt(w)}" height="{fmt(hh)}" rx="{fmt(r)}"></rect>'


PERSON = ('<g fill="#6f6c64"><circle cx="-1.6" cy="-1.593" r="0.207"></circle><path d="M-1.82 -1.334 h0.44 '
          'a0.08 0.08 0 0 1 0.08 0.08 v0.62 h-0.1 v-0.5 h-0.04 v1.06 h-0.17 v-0.62 h-0.06 v0.62 h-0.17 v-1.06 '
          'h-0.04 v0.5 h-0.1 v-0.62 a0.08 0.08 0 0 1 0.08 -0.08 Z"></path></g>')

STROKE = ('fill="none" stroke="#2b2a27" stroke-opacity="0.42" stroke-width="0.8" vector-effect="non-scaling-stroke" '
          'stroke-linejoin="round" stroke-linecap="round"')


def wheel(x, r, leg):
    return (f'<path d="{leg}" fill="#8d8a82"></path>'
            f'<circle cx="{fmt(x)}" cy="{fmt(-r)}" r="{fmt(r)}" fill="#33322f"></circle>'
            f'<circle cx="{fmt(x)}" cy="{fmt(-r)}" r="{fmt(r * 0.42)}" fill="#9a978f"></circle>')


def svg(code, spec, under, inside, over):
    """Setzt ein Profil zusammen. under: vor dem Rumpf (Rotoren hinten), inside: im Rumpf
    beschnitten, over: darüber (Fahrwerk, Rotoren vorne)."""
    pid = f'p{code.lower()}neutral'
    x0, x1, top = spec['extent']
    k = min(764 / (x1 - x0), 202 / top)
    tx = 438 - (x0 + x1) / 2 * k
    nose, tail = tx, tx + spec['length'] * k
    body = smooth(spec['body'])
    gl, gb = spec['gloss']
    defs = (f'<defs><clipPath id="{pid}c"><path d="{body}"></path></clipPath>'
            f'<linearGradient id="{pid}g" gradientUnits="userSpaceOnUse" x1="0" y1="{fmt(-gl)}" x2="0" y2="{fmt(-gb)}">'
            '<stop offset="0" stop-color="#000" stop-opacity="0.05"></stop><stop offset="0.14" stop-color="#fff" stop-opacity="0.55"></stop>'
            '<stop offset="0.32" stop-color="#fff" stop-opacity="0"></stop><stop offset="0.62" stop-color="#000" stop-opacity="0.04"></stop>'
            '<stop offset="1" stop-color="#000" stop-opacity="0.2"></stop></linearGradient>'
            f'<linearGradient id="{pid}f" gradientUnits="userSpaceOnUse" x1="{fmt(spec["fin_x"][0])}" y1="0" x2="{fmt(spec["fin_x"][1])}" y2="0">'
            '<stop offset="0" stop-color="#fff" stop-opacity="0.16"></stop><stop offset="1" stop-color="#000" stop-opacity="0.16"></stop></linearGradient>'
            f'<linearGradient id="{pid}e" gradientUnits="userSpaceOnUse" x1="0" y1="{fmt(-spec["eng_h"][1])}" x2="0" y2="{fmt(-spec["eng_h"][0])}">'
            '<stop offset="0" stop-color="#fff" stop-opacity="0.45"></stop><stop offset="0.3" stop-color="#fff" stop-opacity="0"></stop>'
            '<stop offset="1" stop-color="#000" stop-opacity="0.24"></stop></linearGradient></defs>')
    inside = inside.replace('@@ID@@', pid)
    length = f'{spec["length"]:.1f}'.replace('.', ',')
    out = ('<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" width="840" height="250" '
           f'viewBox="0 0 840 250" role="img" aria-label="Massstabsgetreues Profil {spec["name"]}">{defs}'
           f'<ellipse cx="438" cy="209" rx="{0.46 * (tail - nose):.3f}" ry="5" fill="#000" fill-opacity="0.07"></ellipse>'
           '<line x1="12" y1="208.5" x2="828" y2="208.5" stroke="#d6d3ca" stroke-width="1"></line>'
           f'<g transform="translate({tx:.3f} 208) scale({k:.3f})">{under}'
           f'<path d="{body}" fill="#fbfbf8"></path>'
           f'<g clip-path="url(#{pid}c)"><rect x="-3" y="{fmt(-gl - 0.6)}" width="{fmt(spec["length"] + 6)}" '
           f'height="{fmt(gl - gb + 0.6)}" fill="url(#{pid}g)"></rect>{inside}</g>'
           f'<path d="{body}" fill="none" stroke="#a8a59c" stroke-width="1.1" vector-effect="non-scaling-stroke" stroke-linejoin="round"></path>'
           f'{over}<text x="{fmt(spec["reg"][0])}" y="{fmt(-spec["reg"][1])}" font-size="{fmt(spec["reg"][2])}" '
           'font-family="Inter, sans-serif" font-weight="600" fill="#6b6962" text-anchor="middle">@@REG@@</text>'
           f'{PERSON}</g>'
           f'<g stroke="#8b887f" stroke-width="1"><line x1="{nose:.3f}" y1="225" x2="{nose:.3f}" y2="235"></line>'
           f'<line x1="{tail:.3f}" y1="225" x2="{tail:.3f}" y2="235"></line>'
           f'<line x1="{nose:.3f}" y1="230" x2="392" y2="230"></line><line x1="484" y1="230" x2="{tail:.3f}" y2="230"></line></g>'
           '<text x="438" y="235" text-anchor="middle" font-family="Inter, sans-serif" font-size="14" font-weight="600" '
           f'fill="#55534d">Länge {length} m</text></svg>')
    (PROFILES / f'{code}_NEUTRAL.svg').write_text(out, encoding='utf-8')


# --- Pilatus PC-12 NGX: Länge 14,40 m, Höhe 4,26 m, Propeller 2,67 m --------------------
PC12 = dict(
    name='Pilatus PC-12', length=14.4, span=16.28, extent=(-1.85, 14.4, 4.26), gloss=(2.95, 0.75),
    fin_x=(11.0, 13.8), eng_h=(0.85, 1.3), reg=(10.0, 2.12, 0.3),
    body=[(0, 1.82, 'c'), (0.14, 2.03), (0.42, 2.16, 'c'), (0.52, 2.2, 'c'), (1.4, 2.33), (2.58, 2.46, 'c'),
          (3.0, 2.69), (3.45, 2.86), (4.2, 2.94), (6.0, 2.95), (8.5, 2.88), (10.4, 2.79), (10.95, 2.84),
          (11.6, 3.07), (12.45, 3.62), (13.12, 4.06, 'c'), (13.74, 4.06, 'c'), (13.64, 3.4), (13.47, 2.45),
          (13.36, 1.93, 'c'), (13.05, 1.86), (12.0, 1.6), (10.5, 1.25), (9.0, 0.98), (7.8, 0.83), (6.5, 0.77),
          (5.0, 0.79), (3.5, 0.9), (2.3, 1.07), (1.3, 1.3), (0.62, 1.47, 'c'), (0.43, 1.48, 'c'), (0.14, 1.61)],
)


def pc12():
    s = PC12
    fin = smooth([(11.15, 2.96), (11.6, 3.07), (12.45, 3.62), (13.12, 4.06, 'c'), (13.74, 4.06, 'c'), (13.64, 3.4),
                  (13.47, 2.45), (13.36, 1.93, 'c'), (12.6, 2.25, 'c')])
    wing = smooth([(4.9, 1.02, 'c'), (5.35, 1.3), (6.3, 1.34), (7.6, 1.08, 'c'), (6.3, 0.88), (5.3, 0.88)])
    glass = (f'<path d="{smooth([(2.66, 2.48, "c"), (3.33, 2.82, "c"), (3.44, 2.8, "c"), (3.34, 2.48, "c")])}" fill="#2f3943"></path>'
             f'<path d="{smooth([(3.46, 2.48, "c"), (3.58, 2.8), (3.85, 2.86), (4.1, 2.84, "c"), (4.12, 2.5, "c")])}" fill="#2f3943"></path>')
    windows = '<g fill="#3a4651">' + ''.join(rrect(x, 2.07, 0.32, 0.4, 0.13) for x in (4.62, 5.2, 5.86, 6.92, 7.58)) + '</g>'
    art = ' '.join([
        smooth([(3.74, 1.12, 'c'), (3.74, 2.72, 'c'), (4.46, 2.76, 'c'), (4.46, 1.05, 'c')]),          # Tür vorne
        smooth([(6.6, 0.98, 'c'), (6.6, 2.8, 'c'), (8.3, 2.78, 'c'), (8.3, 0.92, 'c')]),             # Frachttür
        line((0.62, 1.47), (0.6, 2.19)), line((1.9, 1.17), (1.9, 2.4)),                              # Motorhaube
        line((0.75, 1.42), (1.6, 1.24)),
        line((12.9, 3.88), (12.95, 2.05)),                                                           # Seitenruder
    ])
    inside = (f'<path d="{fin}" fill="#dcdad3"></path><path d="{fin}" fill="url(#@@ID@@f)"></path>'
              f'<path d="{art}" {STROKE}></path>{glass}{windows}'
              f'<path d="{smooth([(0.85, 1.93, "c"), (1.2, 1.98), (1.25, 1.86), (0.9, 1.84, "c")])}" fill="#4a4844"></path>')
    hstab = smooth([(12.92, 4.12, 'c'), (13.3, 4.24), (13.9, 4.26), (14.4, 4.21, 'c'), (13.9, 4.13), (13.3, 4.07)])
    prop = ('<ellipse cx="0.33" cy="-1.82" rx="0.07" ry="1.335" fill="#8d8a82" fill-opacity="0.22"></ellipse>'
            f'<path d="{smooth([(0.3, 1.95, "c"), (0.27, 2.6), (0.31, 3.15, "c"), (0.37, 3.15, "c"), (0.39, 2.6), (0.36, 1.95, "c")])}" fill="#4a4844"></path>'
            f'<path d="{smooth([(0.3, 1.69, "c"), (0.27, 1.05), (0.31, 0.49, "c"), (0.37, 0.49, "c"), (0.39, 1.05), (0.36, 1.69, "c")])}" fill="#4a4844"></path>')
    over = (f'<path d="{hstab}" fill="#fbfbf8" stroke="#a8a59c" stroke-width="1" vector-effect="non-scaling-stroke"></path>'
            f'<path d="{wing}" fill="#ecebe5"></path><path d="{wing}" fill="url(#pc12e)" '
            'stroke="#a8a59c" stroke-width="0.8" vector-effect="non-scaling-stroke"></path>'
            + wheel(2.3, 0.22, line((2.22, 1.08), (2.34, 1.08), (2.36, 0.22), (2.24, 0.22)) + 'Z')
            + wheel(5.85, 0.29, line((5.7, 0.95), (5.86, 0.95), (5.92, 0.3), (5.76, 0.3)) + 'Z')
            + prop)
    over = over.replace('url(#pc12e)', 'url(#ppc12neutrale)')
    svg('PC12', s, '', inside, over)


# --- Airbus H125 (AS350 B3e): Rumpflänge 10,93 m, Höhe 3,14 m, Rotor 10,69 m, Heckrotor 1,86 m ----
H125 = dict(
    name='Airbus H125', length=10.93, span=10.69, extent=(-2.05, 11.18, 3.18), gloss=(2.6, 0.7),
    fin_x=(9.7, 10.93), eng_h=(2.25, 2.75), reg=(7.0, 1.73, 0.22),
    body=[(0, 1.28), (0.14, 1.72), (0.55, 2.1), (1.15, 2.33), (1.8, 2.42), (2.55, 2.46), (2.85, 2.6),
          (3.3, 2.7), (4.25, 2.69), (4.75, 2.56, 'c'), (5.0, 2.34), (5.45, 2.14), (7.5, 2.08), (9.72, 2.03, 'c'),
          (10.25, 2.55), (10.62, 3.0, 'c'), (10.93, 3.02, 'c'), (10.74, 2.4), (10.6, 1.98, 'c'), (10.68, 1.28, 'c'),
          (10.45, 1.27, 'c'), (10.0, 1.78, 'c'), (7.5, 1.72), (5.6, 1.63), (4.95, 1.2), (4.3, 0.84), (3.6, 0.7),
          (1.5, 0.67), (0.65, 0.78), (0.2, 0.98)],
)


def h125():
    s = H125
    fin = smooth([(9.72, 2.03, 'c'), (10.25, 2.55), (10.62, 3.0, 'c'), (10.93, 3.02, 'c'), (10.74, 2.4),
                  (10.6, 1.98, 'c'), (10.68, 1.28, 'c'), (10.45, 1.27, 'c'), (10.0, 1.78, 'c')])
    cowl = smooth([(2.85, 2.6), (3.3, 2.7), (4.25, 2.69), (4.75, 2.56, 'c'), (4.62, 2.3, 'c'), (2.9, 2.36, 'c')])
    glass = ''.join(f'<path d="{d}" fill="#2f3943"></path>' for d in (
        smooth([(0.1, 1.32), (0.3, 1.82), (0.7, 2.15), (1.25, 2.3, 'c'), (1.32, 1.52, 'c'), (0.85, 1.3), (0.3, 1.18)]),
        smooth([(0.3, 0.98), (0.65, 1.1), (1.05, 1.16, 'c'), (1.05, 0.86, 'c'), (0.6, 0.83)]),
        smooth([(1.48, 1.56, 'c'), (1.48, 2.24, 'c'), (2.2, 2.29, 'c'), (2.24, 1.56, 'c')]),
        smooth([(2.46, 1.6, 'c'), (2.46, 2.22, 'c'), (3.22, 2.24, 'c'), (3.2, 1.6, 'c')]),
    ))
    art = ' '.join([
        smooth([(1.38, 0.72, 'c'), (1.38, 2.34, 'c'), (2.33, 2.39, 'c'), (2.33, 0.7, 'c')]),          # Pilotentür
        smooth([(2.38, 0.7, 'c'), (2.38, 2.38, 'c'), (3.4, 2.4, 'c'), (3.4, 0.7, 'c')]),              # Schiebetür
        line((4.0, 0.78), (4.05, 2.3)), line((5.45, 1.63), (5.45, 2.14)),                            # Gepäckraum, Heckausleger
        line((9.72, 2.03), (10.0, 1.78)),
    ])
    inside = (f'<path d="{fin}" fill="#dcdad3"></path><path d="{fin}" fill="url(#@@ID@@f)"></path>'
              f'<path d="{cowl}" fill="#ecebe5"></path><path d="{cowl}" fill="url(#@@ID@@e)"></path>'
              f'<path d="{art}" {STROKE}></path>{glass}<g fill="#3a4651"></g>')
    rotor = (f'<path d="{smooth([(3.28, 2.66, "c"), (3.3, 3.0, "c"), (3.42, 3.0, "c"), (3.44, 2.66, "c")])}" fill="#8d8a82"></path>'
             f'<path d="{smooth([(-2.05, 2.9, "c"), (0.5, 2.96), (3.36, 3.0, "c"), (6.2, 2.96), (8.77, 2.9, "c"), (8.77, 2.86, "c"), (6.2, 2.9), (3.36, 2.93, "c"), (0.5, 2.9), (-2.05, 2.86, "c")])}" fill="#4a4844"></path>'
             f'<path d="{smooth([(3.12, 2.94), (3.2, 3.1), (3.36, 3.14), (3.52, 3.1), (3.6, 2.94), (3.36, 2.9)])}" fill="#6f6c64"></path>')
    hstab = smooth([(7.95, 2.0, 'c'), (8.3, 2.1), (8.8, 2.06, 'c'), (8.3, 1.96)])
    plate = smooth([(8.42, 1.74, 'c'), (8.5, 2.44, 'c'), (8.76, 2.44, 'c'), (8.72, 1.76, 'c')])
    tail_rotor = ('<circle cx="10.25" cy="-2.3" r="0.93" fill="#8d8a82" fill-opacity="0.12" stroke="#8d8a82" '
                  'stroke-opacity="0.5" stroke-width="0.6" vector-effect="non-scaling-stroke"></circle>'
                  f'<path d="{line((9.63, 1.68), (10.89, 2.94), (10.87, 2.96), (9.61, 1.7))}Z" fill="#4a4844" fill-opacity="0.75"></path>'
                  f'<path d="{line((9.61, 2.9), (10.87, 1.64), (10.89, 1.66), (9.63, 2.92))}Z" fill="#4a4844" fill-opacity="0.75"></path>'
                  '<circle cx="10.25" cy="-2.3" r="0.09" fill="#6f6c64"></circle>')
    exhaust = smooth([(4.55, 2.32, 'c'), (5.02, 2.36), (5.06, 2.5, 'c'), (4.6, 2.55, 'c')])
    skids = ''.join(f'<path d="{d}" fill="#8d8a82"></path>' for d in (
        smooth([(0.55, 0.42, 'c'), (0.75, 0.12), (1.05, 0.0, 'c'), (4.7, 0.0, 'c'), (4.7, 0.08, 'c'),
                (1.08, 0.08, 'c'), (0.82, 0.17), (0.63, 0.44, 'c')]),
        line((1.42, 0.08), (1.6, 0.7), (1.7, 0.7), (1.52, 0.08)) + 'Z',
        line((3.6, 0.08), (3.62, 0.7), (3.72, 0.7), (3.7, 0.08)) + 'Z',
    ))
    over = (f'<path d="{exhaust}" fill="#8d8a82"></path>'
            f'<path d="{hstab}" fill="#fbfbf8" stroke="#a8a59c" stroke-width="0.8" vector-effect="non-scaling-stroke"></path>'
            f'<path d="{plate}" fill="#dcdad3" stroke="#a8a59c" stroke-width="0.8" vector-effect="non-scaling-stroke"></path>'
            + skids + rotor + tail_rotor)
    svg('H125', s, '', inside, over)


def main():
    pc12()
    h125()
    meta_path = PROFILES / 'profiles.json'
    meta = json.loads(meta_path.read_text(encoding='utf-8'))
    for code, s in (('PC12', PC12), ('H125', H125)):
        meta[code] = {'name': s['name'], 'length': s['length'], 'span': s['span']}
    meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    print('PC12, H125 gezeichnet')


if __name__ == '__main__':
    main()
