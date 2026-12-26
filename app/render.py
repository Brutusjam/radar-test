"""Fertige Pixelbilder für das Display: Karte, Flugzeugprofile, Logos.

Das ESP32 muss so kein SVG verstehen. Zwei Formate:
  .bin  LVGL-9-Bild: 12 Byte Kopf, danach RGB565 (little-endian), direkt anzeigbar
  .png  dasselbe Bild zum Anschauen im Browser
Alle Bilder sind deckend auf den Hintergrund der jeweiligen Ansicht gerechnet.
"""
import hashlib
import io
import math
import os
import re
import struct
import xml.etree.ElementTree as ET
from functools import lru_cache
from pathlib import Path
from xml.sax.saxutils import escape

import resvg_py
from PIL import Image, ImageChops, ImageDraw

ET.register_namespace('', 'http://www.w3.org/2000/svg')
ET.register_namespace('xlink', 'http://www.w3.org/1999/xlink')
W, H = 1024, 600
PAPER = '#f5f4ef'           # Hintergrund der Detailansicht
PERSON = '#6f6c64'          # Farbe der Massstabsfigur in den Profilen
PROFILE_PX = (840, 250)
LOGO_PX = (203, 58)         # grösste Breite, feste Höhe
ROW_PX = (280, 56)          # Zeile der Tagesseite: links das Logo, rechts das Flugzeug
ROW_LOGO, ROW_PLANE = (104, 37), (150, 54)
FONT_DIR = os.environ.get('FONT_DIR', '')   # im Container gesetzt; lokal gelten die Schriften des Systems
RELIEF = Path(__file__).parent / 'static' / 'relief.jpg'
LV_MAGIC, LV_RGB565 = 0x19, 0x12


def _scale(transform: str) -> float:
    """Massstab eines transform-Attributs (Mittel aus x und y)."""
    f = 1.0
    for name, args in re.findall(r'(scale|matrix)\(([^)]*)\)', transform):
        v = [float(n) for n in re.split(r'[ ,]+', args.strip())]
        f *= math.sqrt(abs(v[0] * v[-1] if name == 'scale' else v[0] * v[3] - v[1] * v[2]))
    return f


def fix_strokes(svg: str, zoom: float) -> str:
    """Rechnet vector-effect="non-scaling-stroke" in feste Linienbreiten um: resvg kennt die Angabe nicht."""
    if 'non-scaling-stroke' not in svg:
        return svg
    root = ET.fromstring(svg)

    def walk(el, f):
        f *= _scale(el.get('transform', ''))
        if el.attrib.pop('vector-effect', '') == 'non-scaling-stroke':
            el.set('stroke-width', f"{float(el.get('stroke-width', 1)) / f:.6f}")
        for ch in el:
            walk(ch, f)
    walk(root, zoom)
    return ET.tostring(root, encoding='unicode')


def _png(svg: str, width: int, height: int) -> Image.Image:
    fonts = ({'skip_system_fonts': True, 'font_dirs': [FONT_DIR], 'font_family': 'Inter', 'sans_serif_family': 'Inter'}
             if FONT_DIR else {'font_family': 'Arial', 'sans_serif_family': 'Arial'})
    data = resvg_py.svg_to_bytes(svg_string=svg, width=width, height=height, **fonts)
    return Image.open(io.BytesIO(data)).convert('RGBA')


def _flatten(img: Image.Image, bg: str) -> Image.Image:
    out = Image.new('RGB', img.size, bg)
    out.paste(img, mask=img.getchannel('A'))
    return out


def encode(img: Image.Image, fmt: str) -> bytes:
    if fmt == 'png':
        buf = io.BytesIO()
        img.save(buf, 'PNG')
        return buf.getvalue()
    w, h = img.size
    px = img.tobytes()
    body = bytearray(w * h * 2)
    r, g, b = px[0::3], px[1::3], px[2::3]
    # RGB565 little-endian: erst gggbbbbb, dann rrrrrggg
    body[0::2] = bytes(((gg & 0x1C) << 3) | (bb >> 3) for gg, bb in zip(g, b))
    body[1::2] = bytes((rr & 0xF8) | (gg >> 5) for rr, gg in zip(r, g))
    # lv_image_header_t: magic, cf, flags, w, h, stride, reserviert
    return struct.pack('<BBHHHHH', LV_MAGIC, LV_RGB565, 0, w, h, w * 2, 0) + bytes(body)


def etag(data: bytes) -> str:
    return '"' + hashlib.sha256(data).hexdigest()[:20] + '"'


def fit(w: float, h: float, box: tuple[int, int]) -> tuple[int, int]:
    s = min(box[0] / w, box[1] / h)
    return max(1, round(w * s)), max(1, round(h * s))


def svg_size(svg: str) -> tuple[float, float]:
    m = re.search(r'viewBox="\s*[-\d.]+[ ,]+[-\d.]+[ ,]+([\d.]+)[ ,]+([\d.]+)', svg[:2000])
    if not m:
        raise ValueError('SVG ohne viewBox')
    return float(m[1]), float(m[2])


@lru_cache(maxsize=48)
def svg_bitmap(svg: str, box: tuple[int, int], fmt: str) -> bytes:
    w, h = svg_size(svg)
    size = fit(w, h, box)
    # dreifach gross rechnen und verkleinern: eingebettete Fotos und Logos fransen sonst aus
    big = _flatten(_png(fix_strokes(svg, size[0] / w), size[0] * 3, size[1] * 3), PAPER)
    return encode(big.resize(size, Image.Resampling.LANCZOS), fmt)


@lru_cache(maxsize=16)
def photo_bitmap(path: str, _mtime: float, box: tuple[int, int], fmt: str) -> bytes:
    img = Image.open(path).convert('RGBA')
    return encode(_flatten(img.resize(fit(*img.size, box), Image.Resampling.LANCZOS), PAPER), fmt)


def plane_only(svg: str) -> str:
    """Profil ohne Boden, Schatten, Massstabsfigur und Masslinie. Das Flugzeug liegt in Gruppen mit transform."""
    root = ET.fromstring(svg)
    for e in list(root):
        if not e.get('transform') and not e.tag.endswith('}defs'):
            root.remove(e)
    for parent in list(root.iter()):        # die Figur steht je nach Profil daneben oder in derselben Gruppe
        for e in [e for e in parent if e.tag.endswith('}g') and e.get('fill') == PERSON]:
            parent.remove(e)
    return ET.tostring(root, encoding='unicode')


def _photo(path: str) -> Image.Image:
    if path.endswith('.svg'):
        svg = Path(path).read_text(encoding='utf-8')
        return _png(fix_strokes(svg, 0.5), *fit(*svg_size(svg), (1680, 500)))
    return Image.open(path).convert('RGBA')


def _small(img: Image.Image, box: tuple[int, int]) -> Image.Image:
    img = img.crop(img.getchannel('A').getbbox())
    return img.resize(fit(*img.size, box), Image.Resampling.LANCZOS)


@lru_cache(maxsize=64)
def row_bitmap(profile: str | None, photo: str | None, logo: str | None, fmt: str) -> bytes:
    """Kleines Bild für einen Überflug der Tagesseite. profile und logo sind SVG-Texte, photo ist ein Pfad."""
    out = Image.new('RGBA', ROW_PX)
    if logo:
        w, h = svg_size(logo)
        size = fit(w, h, (ROW_LOGO[0] * 4, ROW_LOGO[1] * 4))
        big = _png(logo, *size)
        mask = Image.new('L', big.size)       # resvg rundet die Höhe selbst, sie kann um ein Pixel abweichen
        ImageDraw.Draw(mask).rounded_rectangle((0, 0, big.width - 1, big.height - 1), 20, fill=255)
        big.putalpha(ImageChops.multiply(big.getchannel('A'), mask))
        im = big.resize(fit(w, h, ROW_LOGO), Image.Resampling.LANCZOS)
        out.alpha_composite(im, (0, (ROW_PX[1] - im.height) // 2))
    if profile or photo:
        im = _small(_png(fix_strokes(plane_only(profile), 0.5), 1680, 500) if profile else _photo(photo), ROW_PLANE)
        out.alpha_composite(im, (ROW_PX[0] - ROW_PLANE[0] + (ROW_PLANE[0] - im.width) // 2, (ROW_PX[1] - im.height) // 2))
    return encode(_flatten(out, PAPER), fmt)


# ---------- Karte: gleiche Zeichnung wie drawMap() in static/app.js ----------
def map_svg(m: dict, radar: dict, site_name: str) -> str:
    (cx, cy), k = radar['center_px'], radar['px_per_km']
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" '
           f'font-family="Inter, sans-serif">']

    def px(p):
        return cx + p[0] * k, cy - p[1] * k

    def path(lines, style, close=False):
        d = ''.join('M' + 'L'.join(f'{x:.1f} {y:.1f}' for x, y in map(px, p)) + ('Z' if close else '') for p in lines)
        out.append(f'<path d="{d}" fill="none" stroke-linejoin="round" stroke-linecap="round" {style}/>')

    def halo(text, x, y, color, size, anchor='start', weight=500):
        out.append(f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" font-weight="{weight}" text-anchor="{anchor}" '
                   f'fill="{color}" stroke="#11171c" stroke-width="3.5" stroke-linejoin="round" '
                   f'paint-order="stroke">{escape(text)}</text>')

    path(m['cantons'], 'stroke="#9aa1a8" stroke-opacity="0.32" stroke-width="1"')
    path(m['rivers'], 'stroke="#4f86a8" stroke-width="1.6"')
    path(m['lakes'], 'style="fill:#1f4a68;fill-rule:evenodd" stroke="#5d8aa8" stroke-width="1"', True)
    path(m['roads'], 'stroke="#94a3ae" stroke-opacity="0.6" stroke-width="1.1"')
    path(m['highway'], 'stroke="#15181b" stroke-opacity="0.7" stroke-width="4"')
    path(m['highway'], 'stroke="#b4c0c9" stroke-width="1.6"')
    path(m['border'], 'stroke="#0d1013" stroke-opacity="0.55" stroke-width="4"', True)
    path(m['border'], 'stroke="#dfe3e7" stroke-opacity="0.85" stroke-width="1.5"', True)
    for r in m['regions']:
        x, y = px(r['xy'])
        out.append(f'<text x="{x:.1f}" y="{y:.1f}" font-size="11" font-weight="600" letter-spacing="3" '
                   f'text-anchor="middle" fill="#b3c0ca" stroke="#14181c" stroke-width="3" paint-order="stroke">{escape(r["name"])}</text>')
    for r in radar['rings_km']:
        out.append(f'<circle cx="{cx}" cy="{cy}" r="{r * k}" fill="none" stroke="#fff" stroke-opacity="0.65" '
                   f'stroke-dasharray="3 5"/>')
        out.append(f'<text x="{cx + r * k * 0.7071 + 4:.1f}" y="{cy - r * k * 0.7071 - 4:.1f}" font-size="11" '
                   f'fill="#c3c9cf" stroke="#11171c" stroke-width="3" paint-order="stroke">{r} km</text>')
    for p in m['peaks']:
        x, y = px(p['xy'])
        out.append(f'<path d="M{x:.1f} {y - 6:.1f}L{x + 5:.1f} {y + 3:.1f}L{x - 5:.1f} {y + 3:.1f}Z" fill="#c3c9cf" stroke="#11171c" stroke-width="1"/>')
        halo(f"{p['name']} {p['h']}", x + 8, y + 3, '#d3dce3', 10.5)
    for p in m['passes']:
        x, y = px(p['xy'])
        end = p.get('anchor') == 'end'
        out.append(f'<rect x="-3" y="-3" width="6" height="6" fill="#c9b48f" stroke="#11171c" stroke-width="1" '
                   f'transform="translate({x:.1f} {y:.1f}) rotate(45)"/>')
        halo(p['name'], x - 8 if end else x + 11, y + 4, '#dccfae', 10.5, 'end' if end else 'start')
    for t in m['towns']:
        x, y = px(t['xy'])
        end = t.get('anchor') == 'end'
        out.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="3" fill="#f1f3f5" stroke="#11171c" stroke-width="1"/>')
        halo(t['name'], x - 7 if end else x + 7, y + 4, '#f1f3f5', 12.5, 'end' if end else 'start')
    out.append(f'<circle cx="{cx}" cy="{cy}" r="12" fill="#fff" fill-opacity="0.08" stroke="#fff" stroke-opacity="0.5"/>'
               f'<path d="M{cx - 7} {cy + 6}V{cy - 1}L{cx} {cy - 8}L{cx + 7} {cy - 1}V{cy + 6}Z" fill="#fff"/>')
    halo(site_name, cx + 16, cy - 12, '#ffffff', 13, weight=600)
    out.append('</svg>')
    return ''.join(out)


def _dither(img: Image.Image) -> Image.Image:
    """Feines 4x4-Raster vor dem Abschneiden auf RGB565: ohne das bekommen dunkle Grautöne grüne und rote Flecken."""
    bayer = (0, 8, 2, 10, 12, 4, 14, 6, 3, 11, 1, 9, 15, 7, 13, 5)
    cell = Image.new('RGB', (4, 4))
    cell.putdata([(b // 2, b // 4, b // 2) for b in bayer])
    tile = Image.new('RGB', img.size)
    for y in range(0, img.height, 4):
        for x in range(0, img.width, 4):
            tile.paste(cell, (x, y))
    return ImageChops.add(img, tile)


@lru_cache(maxsize=4)
def map_bitmap(svg: str, fmt: str) -> bytes:
    """Relief aus tools/karte.py, darüber Grenzen, Gewässer, Strassen und Beschriftung."""
    img = Image.open(RELIEF).convert('RGB')
    top = _png(svg, W, H)
    img.paste(top, mask=top.getchannel('A'))
    return encode(img if fmt == 'png' else _dither(img), fmt)
