"""Zeichnet das Profil des Airbus H125 und liefert die Grundformen für jets.py und privatflugzeuge.py.

Die PC-12 entsteht aus dem Modellbauplan von Pilatus, siehe tools/pc12_plan.py.

    .venv/Scripts/python.exe tools/kleinflugzeuge.py

Der Umriss ist selbst gezeichnet und an einer Seitenansicht vermessen; die Vorlage liegt nicht im
Repository. Die Funktionen rechnen in Metern, x ab der Nase nach hinten, h über Boden.
Punkte mit 'c' sind Ecken, die übrigen werden weich verbunden.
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


def svg(code, spec, under, inside, over, scheme='NEUTRAL'):
    """Setzt ein Profil zusammen. under: vor dem Rumpf (Rotoren hinten), inside: im Rumpf
    beschnitten, over: darüber (Fahrwerk, Rotoren vorne)."""
    pid = f'p{code.lower()}{scheme.lower()}'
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
    (PROFILES / f'{code}_{scheme}.svg').write_text(out, encoding='utf-8')


# --- Airbus H125 (AS350 B3e): Rumpflänge 10,93 m, Rotor 10,69 m, Heckrotor 1,86 m ----------------
# Punkte in Pixeln der Vorlage (y nach unten), m() rechnet in Meter um.
NOSE, GROUND, PX = 632, 935, (3519 - 632) / 10.93


def m(x, y, *c):
    return ((x - NOSE) / PX, (GROUND - y) / PX, *c)


def M(pts):
    return [m(*q) for q in pts]


def rounded(pts, r):
    """Vieleck mit runden Ecken, r in Pixeln."""
    d = ''
    for i, (x, y) in enumerate(pts):
        ends = []
        for u, v in (pts[i - 1], pts[(i + 1) % len(pts)]):
            t = min(0.5, r / ((u - x) ** 2 + (v - y) ** 2) ** 0.5)
            ends.append(m(x + (u - x) * t, y + (v - y) * t))
        (ax, ah), (bx, bh), (cx, ch) = *ends, m(x, y)
        d += f'{"L" if d else "M"}{fmt(ax)} {fmt(-ah)}Q{fmt(cx)} {fmt(-ch)} {fmt(bx)} {fmt(-bh)}'
    return d + 'Z'


FIN = [(3178, 437, 'c'), (3208, 437, 'c'), (3423, 128, 'c'), (3519, 128, 'c'), (3355, 485, 'c'), (3338, 531, 'c'), (3353, 700, 'c'),
       (3303, 718, 'c'), (3251, 705, 'c'), (3178, 550, 'c')]
COWL = [(1262, 332, 'c'), (1300, 270), (1345, 250), (1480, 247), (1700, 243), (1820, 250), (1866, 263, 'c'), (1893, 325), (1908, 405, 'c'),
        (1838, 446, 'c'), (1610, 380), (1400, 346)]
H125 = dict(
    name='Airbus H125', length=10.93, span=10.69, extent=(-2.25, 10.93, 3.32), gloss=(m(0, 332)[1], m(0, 772)[1]),
    fin_x=(m(3178, 0)[0], 10.93), eng_h=(m(0, 446)[1], m(0, 243)[1]), reg=(*m(2160, 585), 0.25),
    body=M([(632, 632), (650, 598), (718, 545, 'c'), (955, 362, 'c'), (1015, 339), (1085, 332, 'c'), *COWL[:9], (1990, 424, 'c'), (3033, 446, 'c'),
            (3048, 436, 'c'), *FIN[1:5], (3425, 487), (3442, 500), (3425, 520), *FIN[5:], (2343, 628), (1928, 668, 'c'), (1700, 735),
            (1500, 768), (1300, 773), (1040, 768), (800, 733), (700, 695), (650, 662)]),
)


def h125():
    edge = 'stroke="#a8a59c" stroke-width="0.8" vector-effect="non-scaling-stroke" stroke-linejoin="round"'

    def poly(pts, fill, extra=''):
        return f'<path d="{line(*M(pts))}Z" fill="{fill}" {extra}></path>'

    fin, cowl = smooth(M(FIN)), smooth(M(COWL))
    glass = ''.join(f'<path d="{d}" fill="#2f3943"></path>' for d in (
        rounded([(722, 548), (950, 370), (966, 380), (866, 577)], 10),                               # Frontscheibe
        rounded([(975, 360), (1012, 340), (1066, 336), (1040, 358)], 8),                             # Dachfenster
        rounded([(684, 642), (712, 602), (822, 597), (786, 716)], 26),                               # Bugfenster
        rounded([(902, 566), (978, 404), (1088, 404), (1046, 566)], 34),
        rounded([(860, 667), (876, 584), (1030, 584), (1014, 667)], 24),
        rounded([(1090, 558), (1126, 406), (1312, 408), (1304, 554)], 24),
    ))
    art = ' '.join(line(*M(p)) for p in (
        [(1330, 383), (1010, 383), (972, 398), (826, 682), (796, 730)], [(826, 685), (1285, 702)],   # Pilotentür
        [(1125, 383), (1036, 690), (1032, 768)], [(1340, 383), (1340, 480), (1282, 702), (1312, 772)],
        [(1355, 480), (1600, 480)], [(1300, 696), (1670, 690)], [(1610, 380), (1672, 470), (1672, 742)],
        [(1928, 482), (1928, 668)], [(1928, 482), (3040, 490), (3178, 494)],                         # Heckausleger
        [(2530, 486), (2530, 608)], [(3108, 492), (3108, 556)],
    )) + rounded([(1730, 506), (1866, 506), (1876, 658), (1734, 688)], 8)                            # Gepäckraum
    inside = (f'<path d="{fin}" fill="#dcdad3"></path><path d="{fin}" fill="url(#@@ID@@f)"></path>'
              f'<path d="{line(*M([(3430, 135), (3245, 484)]))} {line(*M([(3245, 531), (3296, 712)]))}" {STROKE}></path>'
              f'<path d="{art}" {STROKE}></path>{glass}')
    tail_rotor = (poly([(3140, 228), (3190, 232), (3168, 440), (3118, 400)], '#8d8a82')               # dreht hinter dem Ausleger
                  + poly([(3118, 540), (3168, 540), (3150, 708), (3095, 708)], '#8d8a82'))
    antennas = (f'<path d="{line(*M([(1115, 332), (1172, 202)]))} {line(*M([(2360, 628), (2440, 768)]))} {line(*M([(3303, 716), (3420, 760)]))}" '
                'fill="none" stroke="#8d8a82" stroke-width="1" vector-effect="non-scaling-stroke" stroke-linecap="round"></path>')
    legs = poly([(1268, 750), (1292, 750), (1290, 915), (1266, 915)], '#8d8a82') + poly([(1656, 700), (1682, 700), (1680, 915), (1654, 915)], '#8d8a82')
    skids = (poly([(1000, 815), (1692, 815), (1692, 829), (1000, 829)], '#a5a299')                    # Trittstufe
             + f'<path d="{smooth(M([(918, 812, "c"), (985, 852), (1075, 902), (1130, 911, "c"), (1795, 911, "c"), (1795, 935, "c"), (1115, 935, "c"), (1055, 922), (965, 868), (905, 832, "c")]))}" fill="#8d8a82"></path>')
    exhaust = (f'<path d="{rounded([(1893, 330), (1975, 314), (2018, 318), (2022, 396), (1985, 408), (1906, 402)], 12)}" fill="#b9b6ad" {edge}></path>'
               f'<path d="{rounded([(1984, 318), (2020, 320), (2022, 396), (1984, 402)], 14)}" fill="#6f6c64"></path>')
    rotor = (poly([(1452, 250), (1464, 140), (1548, 140), (1560, 250)], '#8d8a82')
             + poly([(50, 183), (1330, 116), (1330, 140), (50, 194)], '#4a4844') + poly([(1590, 100), (2318, 65), (2318, 76), (1590, 124)], '#4a4844')
             + f'<path d="{rounded([(1318, 110), (1604, 92), (1604, 136), (1318, 152)], 14)}" fill="#6f6c64"></path>'
             + f'<path d="{rounded([(1425, 76), (1490, 62), (1558, 72), (1540, 146), (1450, 150)], 14)}" fill="#5d5a53"></path>')
    hstab = smooth(M([(2722, 528), (2745, 514), (2860, 510), (2886, 522), (2865, 538), (2750, 548)]))
    over = (exhaust + f'<path d="{cowl}" fill="#ecebe5" {edge}></path><path d="{cowl}" fill="url(#ph125neutrale)"></path>'
            f'<path d="{line(*M([(1340, 252), (1340, 338)]))} {line(*M([(1345, 330), (1610, 330)]))} {line(*M([(1610, 246), (1610, 380)]))}" {STROKE}></path>'
            f'<path d="{hstab}" fill="#dcdad3" {edge}></path>' + legs + skids + rotor)
    svg('H125', H125, tail_rotor + antennas, inside, over)


def main():
    h125()
    meta_path = PROFILES / 'profiles.json'
    meta = json.loads(meta_path.read_text(encoding='utf-8'))
    for code, s in (('H125', H125),):
        meta[code] = {'name': s['name'], 'length': s['length'], 'span': s['span']}
    meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    print('H125 gezeichnet')


if __name__ == '__main__':
    main()
