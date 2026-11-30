#!/usr/bin/env python3
"""
Reproducible UI asset renderer for the FNIRSI DMT-99 redesign (Complete Phase 2 set — 378 assets).

Reads exact dimensions from manifest.json and writes RGB PNGs to out/<stem>.png.
All colors are RGB565-exact fixed points (see DESIGN.md).
All text is rendered at final 1:1 pixel size with Pillow anti-aliasing;
pure geometric icons/symbols/frames use 2x supersampling for smooth curves.
"""
import json
import math
import os
import sys
from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MAN_PATH = os.path.join(HERE, 'manifest.json')
OUT_DIR = os.path.join(HERE, 'out')
ART_DIR = os.path.join(HERE, 'tools', 'art')

# ---------------------------------------------------------------------------
# RGB565-exact Color Palette (every token survives RGB565 quantization identically)
# ---------------------------------------------------------------------------
C_BG            = (0, 0, 0)         # #000000
C_SURF_1        = (16, 20, 24)      # #101418
C_SURF_2        = (24, 32, 41)      # #182029
C_SURF_3        = (33, 44, 57)      # #212C39
C_BORDER_SUB    = (41, 52, 66)      # #293442
C_BORDER_STR    = (66, 81, 99)      # #425163
C_TEXT_READING  = (247, 251, 255)   # #F7FBFF
C_TEXT_PRIMARY  = (247, 247, 247)   # #F7F7F7
C_TEXT_IDLE     = (198, 207, 214)   # #C6CFD6 — brighter idle menu/list text (Phase 2)
C_TEXT_SEC      = (140, 150, 165)   # #8C96A5
C_TEXT_MUTED    = (90, 101, 115)    # #5A6573
C_CYAN          = (41, 199, 255)    # #29C7FF
C_CYAN_MID      = (16, 109, 140)    # #106D8C — RGB565-exact mid cyan
C_CYAN_DK       = (8, 56, 74)       # #08384A
C_CYAN_BG       = (8, 36, 49)       # #082431
C_CYAN_DEEP     = (8, 20, 33)       # #081421
C_GREEN         = (57, 219, 132)    # #39DB84
C_GREEN_DK      = (8, 52, 33)       # #083421
C_AMBER         = (255, 178, 33)    # #FFB221
C_AMBER_MID     = (156, 105, 16)    # #9C6910 — RGB565-exact mid amber
C_AMBER_DK      = (66, 44, 8)       # #422C08
C_RED           = (255, 77, 82)     # #FF4D52
C_RED_MID       = (156, 40, 41)     # #9C2829 — RGB565-exact mid red
C_RED_DK        = (66, 16, 16)      # #421010
C_COPPER        = (198, 125, 66)    # #C67D42 — RGB565-exact copper conductor
C_COPPER_DK     = (107, 64, 33)     # #6B4021 — RGB565-exact dark copper

# ---------------------------------------------------------------------------
# Fonts (OFL installed on system)
# ---------------------------------------------------------------------------
FONT_DIR_INTER = '/usr/share/fonts/rsms-inter-fonts'
FONT_CJK_TTC   = '/usr/share/fonts/google-noto-sans-cjk-vf-fonts/NotoSansCJK-VF.ttc'

_FONT_CACHE = {}

def font_inter(weight, size, display=False):
    key = ('inter', weight, size, display)
    if key not in _FONT_CACHE:
        prefix = 'InterDisplay' if display else 'Inter'
        _FONT_CACHE[key] = ImageFont.truetype(os.path.join(FONT_DIR_INTER, f'{prefix}-{weight}.ttf'), size)
    return _FONT_CACHE[key]

def font_cjk(size, weight='Bold', lang='sc'):
    idx = 0 if lang == 'jp' else 2  # 0 = Noto Sans CJK JP, 2 = Noto Sans CJK SC
    key = ('cjk', idx, weight, size)
    if key not in _FONT_CACHE:
        f = ImageFont.truetype(FONT_CJK_TTC, size, index=idx)
        f.set_variation_by_name(weight)
        _FONT_CACHE[key] = f
    return _FONT_CACHE[key]

def font_for_lang(lang, size, weight='SemiBold'):
    if lang == 'chinese':
        return font_cjk(size, weight='Bold' if weight in ('Bold', 'SemiBold') else 'Medium', lang='sc')
    if lang == 'japanese':
        return font_cjk(size, weight='Bold' if weight in ('Bold', 'SemiBold') else 'Medium', lang='jp')
    return font_inter(weight, size)

def fit_font(draw, text, lang, max_w, max_size, min_size=10, weight='SemiBold'):
    for sz in range(max_size, min_size - 1, -1):
        f = font_for_lang(lang, sz, weight=weight)
        if draw.textlength(text, font=f) <= max_w:
            return f
    return font_for_lang(lang, min_size, weight=weight)

# ---------------------------------------------------------------------------
# Manifest lookup & saving
# ---------------------------------------------------------------------------
MANIFEST_LIST = json.load(open(MAN_PATH))
MANIFEST = {r['path']: (r['width'], r['height']) for r in MANIFEST_LIST}
_SAVED = set()

def save_asset(rel_jpg, im):
    expected = MANIFEST[rel_jpg]
    assert im.size == expected, f'{rel_jpg}: got {im.size}, expected {expected}'
    stem = os.path.splitext(rel_jpg)[0]
    dst = os.path.join(OUT_DIR, stem + '.png')
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    im.convert('RGB').save(dst, 'PNG')
    _SAVED.add(rel_jpg)

def enforce_black_border(im, px_w=1):
    w, h = im.size
    d = ImageDraw.Draw(im)
    for i in range(px_w):
        d.rectangle([i, i, w - 1 - i, h - 1 - i], outline=C_BG, width=1)

# ---------------------------------------------------------------------------
# Vector drawing helpers (2x supersampled for crisp geometry; never for text)
# ---------------------------------------------------------------------------
def draw_ss(im, draw_fn, scale=2):
    """Draw pure geometric shapes at 2x scale onto an RGBA layer and composite onto im."""
    w, h = im.size
    layer = Image.new('RGBA', (w * scale, h * scale), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    draw_fn(d, scale)
    layer = layer.resize((w, h), Image.Resampling.LANCZOS)
    im.paste(layer, (0, 0), layer)

def chamfer_poly(x0, y0, x1, y1, c):
    """Octagonal 45-degree chamfered rectangle polygon for Theme 2 geometric framing."""
    return [
        (x0 + c, y0), (x1 - c, y0),
        (x1, y0 + c), (x1, y1 - c),
        (x1 - c, y1), (x0 + c, y1),
        (x0, y1 - c), (x0, y0 + c),
    ]

def draw_chamfer_rect(d, x0, y0, x1, y1, c, fill=None, outline=None, width=2):
    pts = chamfer_poly(x0, y0, x1, y1, c)
    if fill is not None:
        d.polygon(pts, fill=fill)
    if outline is not None:
        d.line(pts + [pts[0]], fill=outline, width=width, joint='curve')

def draw_dc_symbol(d, x, cy, color, s=2, width_px=18, dy_px=2.8, lw_px=2.1):
    """Draw electrical DC symbol (solid line over 3 dashes)."""
    w = width_px * s
    lw = max(2, int(lw_px * s))
    y_top = int((cy - dy_px) * s)
    y_bot = int((cy + dy_px) * s)
    x0 = int(x * s)
    d.rounded_rectangle([x0, y_top - lw // 2, x0 + w, y_top + lw // 2], radius=max(1, s // 2), fill=color)
    dash_w = int(w * 0.23)
    gap = (w - 3 * dash_w) // 2
    for i in range(3):
        dx = x0 + i * (dash_w + gap)
        d.rounded_rectangle([dx, y_bot - lw // 2, dx + dash_w, y_bot + lw // 2], radius=max(1, s // 2), fill=color)

def draw_ac_symbol(d, x, cy, color, s=2, width_px=18, amp_px=3.6, lw_px=2.2):
    """Draw electrical AC sine wave symbol (~)."""
    w = width_px * s
    amp = amp_px * s
    pts = []
    steps = 36
    for i in range(steps + 1):
        t = i / steps
        px = x * s + t * w
        py = cy * s - math.sin(t * 2 * math.pi) * amp
        pts.append((px, py))
    lw = max(2, int(lw_px * s))
    d.line(pts, fill=color, width=lw, joint='curve')
    r = lw // 2
    for px, py in (pts[0], pts[-1]):
        d.ellipse([px - r, py - r, px + r, py + r], fill=color)

def draw_acdc_symbol(d, x, cy, color, s=2, width_px=18):
    """Draw combined AC/DC symbol (solid DC bar above AC sine wave)."""
    w = width_px * s
    lw = max(2, int(2.0 * s))
    x0 = int(x * s)
    y_top = int((cy - 3.6) * s)
    d.rounded_rectangle([x0, y_top - lw // 2, x0 + w, y_top + lw // 2], radius=max(1, s // 2), fill=color)
    draw_ac_symbol(d, x, cy + 2.4, color, s=s, width_px=width_px, amp_px=2.3)

def draw_cap_symbol(d, cx, cy, color_plates, color_leads, s=2, scale_sym=1.0):
    """Draw electrical capacitor symbol (-||-)."""
    cx_s, cy_s = int(cx * s), int(cy * s)
    lw = max(2, int(2.1 * s * scale_sym))
    gap = int(3.0 * s * scale_sym)
    plate_h = int(6.0 * s * scale_sym)
    lead_w = int(10.5 * s * scale_sym)
    d.rounded_rectangle([cx_s - gap - lead_w, cy_s - lw // 2, cx_s - gap, cy_s + lw // 2], radius=s, fill=color_leads)
    d.rounded_rectangle([cx_s + gap, cy_s - lw // 2, cx_s + gap + lead_w, cy_s + lw // 2], radius=s, fill=color_leads)
    d.rounded_rectangle([cx_s - gap - lw, cy_s - plate_h, cx_s - gap, cy_s + plate_h], radius=s, fill=color_plates)
    d.rounded_rectangle([cx_s + gap, cy_s - plate_h, cx_s + gap + lw, cy_s + plate_h], radius=s, fill=color_plates)

def draw_diode_cont_symbol(d, cx, cy, color_diode, color_wave, s=2, compact=False):
    """Draw diode + continuity sound-wave symbol (▶| •))))."""
    sc = 0.82 if compact else 1.0
    lw = max(2, int(1.9 * s * sc))
    # Left part: diode centered around cx - 10*sc
    dx = (cx - 10 * sc) * s
    cy_s = cy * s
    # Lead left & right
    d.rounded_rectangle([dx - 11 * sc * s, cy_s - lw // 2, dx + 10 * sc * s, cy_s + lw // 2], radius=s, fill=color_diode)
    # Triangle
    tri_l = dx - 5.5 * sc * s
    tri_r = dx + 4.5 * sc * s
    tri_h = 5.5 * sc * s
    d.polygon([(tri_l, cy_s - tri_h), (tri_l, cy_s + tri_h), (tri_r, cy_s)], fill=color_diode)
    # Cathode bar
    bar_x = tri_r
    d.rounded_rectangle([bar_x - lw // 2, cy_s - tri_h, bar_x + lw // 2, cy_s + tri_h], radius=max(1, s // 2), fill=color_diode)

    # Right part: dot + 3 continuity sound arcs
    wx = (cx + 7 * sc) * s
    dot_r = 1.6 * sc * s
    d.ellipse([wx - dot_r, cy_s - dot_r, wx + dot_r, cy_s + dot_r], fill=color_wave)
    for idx, rad in enumerate((4.5, 8.2, 11.8)):
        r = rad * sc * s
        d.arc([wx - r, cy_s - r, wx + r, cy_s + r], start=-48, end=48, fill=color_wave, width=max(2, int(1.7 * s * sc)))

def draw_diode_cont_vertical(d, cx, cy, color_diode, color_wave, s=2):
    """Compact stacked diode (top) + continuity waves (bottom) for 34x50 Theme 2 vertical badge."""
    cx_s = cx * s
    # Top diode at cy - 9
    ty = (cy - 8.5) * s
    lw = max(2, int(1.8 * s))
    d.rounded_rectangle([cx_s - 10 * s, ty - lw // 2, cx_s + 10 * s, ty + lw // 2], radius=s, fill=color_diode)
    d.polygon([(cx_s - 5 * s, ty - 5 * s), (cx_s - 5 * s, ty + 5 * s), (cx_s + 4 * s, ty)], fill=color_diode)
    d.rounded_rectangle([cx_s + 3.5 * s, ty - 5 * s, cx_s + 5.5 * s, ty + 5 * s], radius=1, fill=color_diode)
    # Bottom continuity dot + 3 arcs at cy + 8.5
    by = (cy + 8.5) * s
    wx = cx_s - 6 * s
    dr = 1.6 * s
    d.ellipse([wx - dr, by - dr, wx + dr, by + dr], fill=color_wave)
    for rad in (4.5, 8.0, 11.5):
        r = rad * s
        d.arc([wx - r, by - r, wx + r, by + r], start=-45, end=45, fill=color_wave, width=max(2, int(1.6 * s)))

def draw_warning_triangle(d, cx, cy, radius, color_stroke, color_fill, color_mark, s=2, bolt=False):
    """Draw clean equilateral warning triangle with '!' or lightning bolt mark."""
    cx_s, cy_s, r = cx * s, cy * s, radius * s
    top = (cx_s, cy_s - r)
    bl  = (cx_s - r * 0.96, cy_s + r * 0.72)
    br  = (cx_s + r * 0.96, cy_s + r * 0.72)
    if color_fill is not None:
        d.polygon([top, br, bl], fill=color_fill)
    lw = max(2 * s, int(r * 0.14))
    d.line([top, br, bl, top], fill=color_stroke, width=lw, joint='curve')
    cr = lw // 2
    for vx, vy in (top, br, bl):
        d.ellipse([vx - cr, vy - cr, vx + cr, vy + cr], fill=color_stroke)
    if bolt:
        # Crisp high-voltage lightning bolt centered inside triangle
        pts = [
            (cx_s + r * 0.08, cy_s - r * 0.44),
            (cx_s - r * 0.22, cy_s + r * 0.04),
            (cx_s + r * 0.02, cy_s + r * 0.04),
            (cx_s - r * 0.12, cy_s + r * 0.52),
            (cx_s + r * 0.26, cy_s - r * 0.06),
            (cx_s + r * 0.02, cy_s - r * 0.06),
        ]
        d.polygon(pts, fill=color_mark)
    else:
        stem_w = max(2 * s, int(r * 0.14))
        y1 = cy_s - r * 0.36
        y2 = cy_s + r * 0.18
        d.rounded_rectangle([cx_s - stem_w / 2, y1, cx_s + stem_w / 2, y2], radius=stem_w / 2, fill=color_mark)
        dot_r = max(1.2 * s, r * 0.09)
        dy = cy_s + r * 0.42
        d.ellipse([cx_s - dot_r, dy - dot_r, cx_s + dot_r, dy + dot_r], fill=color_mark)

def draw_battery_icon(d, x, y, w, h, stroke_color, fill_color=None, fill_frac=0.0, s=2):
    """Draw horizontal battery glyph at (x, y) size (w, h) including terminal nub."""
    x0, y0 = x * s, y * s
    body_w = (w - 2.5) * s
    bh = h * s
    lw = max(1 * s, int(1.4 * s))
    d.rounded_rectangle([x0, y0, x0 + body_w, y0 + bh], radius=int(1.6 * s), outline=stroke_color, width=lw)
    nub_h = max(2 * s, int(bh * 0.48))
    ny0 = y0 + (bh - nub_h) / 2
    d.rounded_rectangle([x0 + body_w, ny0, x0 + w * s, ny0 + nub_h], radius=int(0.8 * s), fill=stroke_color)
    if fill_color is not None and fill_frac > 0:
        pad = lw + int(0.8 * s)
        max_iw = body_w - 2 * pad
        iw = max(int(1.5 * s), int(max_iw * fill_frac))
        d.rounded_rectangle([x0 + pad, y0 + pad, x0 + pad + iw, y0 + bh - pad], radius=int(0.8 * s), fill=fill_color)

def draw_radio_dot(d, cx, cy, selected, s=2, r_outer=7.2):
    """Modern crisp radio selector circle (idle: subtle ring; selected: cyan ring + solid core)."""
    cx_s, cy_s = cx * s, cy * s
    ro = r_outer * s
    stroke_sel = max(2, int(r_outer * 0.25 * s))
    stroke_idle = max(2, int(r_outer * 0.23 * s))
    if selected:
        d.ellipse([cx_s - ro, cy_s - ro, cx_s + ro, cy_s + ro], fill=C_CYAN_BG, outline=C_CYAN, width=stroke_sel)
        ri = max(2.2, r_outer * 0.52) * s
        d.ellipse([cx_s - ri, cy_s - ri, cx_s + ri, cy_s + ri], fill=C_CYAN)
    else:
        d.ellipse([cx_s - ro, cy_s - ro, cx_s + ro, cy_s + ro], fill=C_SURF_1, outline=C_BORDER_STR, width=stroke_idle)

def draw_sun_icon(d, cx, cy, color, s=2):
    """Clean geometric brightness sun icon."""
    cx_s, cy_s = cx * s, cy * s
    rc = 3.4 * s
    d.ellipse([cx_s - rc, cy_s - rc, cx_s + rc, cy_s + rc], fill=color)
    for k in range(8):
        ang = k * math.pi / 4
        r0 = 5.2 * s
        r1 = 7.4 * s
        x0, y0 = cx_s + math.cos(ang) * r0, cy_s + math.sin(ang) * r0
        x1, y1 = cx_s + math.cos(ang) * r1, cy_s + math.sin(ang) * r1
        d.line([(x0, y0), (x1, y1)], fill=color, width=max(2, int(1.4 * s)))

# ---------------------------------------------------------------------------
# 1. NUM/ — Tabular Main Reading Numerals & Status Letters (17 files)
# ---------------------------------------------------------------------------
def render_num():
    f_main = font_inter('SemiBold', 50, display=True)
    baseline_y = 44

    glyphs = {
        '0': '0', '1': '1', '2': '2', '3': '3', '4': '4',
        '5': '5', '6': '6', '7': '7', '8': '8', '9': '9',
        'e': 'E', 'l': 'L', 't': 'T', 'u': 'U',
    }
    for name, ch in glyphs.items():
        w, h = MANIFEST[f'num/{name}.jpg']
        tmp = Image.new('L', (80, 80), 0)
        ImageDraw.Draw(tmp).text((40, 60), ch, fill=255, font=f_main, anchor='ls', features=['tnum'])
        bb = tmp.getbbox()
        ink_w = bb[2] - bb[0]
        target_x = (w - ink_w) // 2 + (1 if name == '1' else 0)
        im = Image.new('RGB', (w, h), C_BG)
        mask = Image.new('L', (w, h), 0)
        dy = baseline_y - 60
        dx = max(1 - bb[0], min((w - 1) - bb[2], target_x - bb[0]))
        mask.paste(tmp.crop(bb), (bb[0] + dx, bb[1] + dy))
        im.paste(C_TEXT_READING, (0, 0), mask)
        save_asset(f'num/{name}.jpg', im)

    # num/a.jpg — optically fitted 'A' for AUTO
    w, h = MANIFEST['num/a.jpg']
    tmp = Image.new('L', (80, 80), 0)
    ImageDraw.Draw(tmp).text((40, 60), 'A', fill=255, font=f_main, anchor='ls')
    bb = tmp.getbbox()
    crop = tmp.crop(bb).resize((30, bb[3] - bb[1]), Image.Resampling.LANCZOS)
    im = Image.new('RGB', (w, h), C_BG)
    mask = Image.new('L', (w, h), 0)
    mask.paste(crop, ((w - crop.width) // 2, bb[1] + (baseline_y - 60)))
    im.paste(C_TEXT_READING, (0, 0), mask)
    save_asset('num/a.jpg', im)

    # num/minus.jpg
    w, h = MANIFEST['num/minus.jpg']
    im = Image.new('RGB', (w, h), C_BG)
    def _minus(d, s):
        bw, bh = 20 * s, 4.5 * s
        x0, y0 = (w * s - bw) / 2, 25 * s - bh / 2
        d.rounded_rectangle([x0, y0, x0 + bw, y0 + bh], radius=bh / 2, fill=C_TEXT_READING)
    draw_ss(im, _minus)
    save_asset('num/minus.jpg', im)

    # num/radix.jpg
    w, h = MANIFEST['num/radix.jpg']
    im = Image.new('RGB', (w, h), C_BG)
    def _radix(d, s):
        sz = 6.2 * s
        x0 = (w * s - sz) / 2
        y1 = (baseline_y + 0.5) * s
        d.rounded_rectangle([x0, y1 - sz, x0 + sz, y1], radius=sz * 0.42, fill=C_TEXT_READING)
    draw_ss(im, _radix)
    save_asset('num/radix.jpg', im)

# ---------------------------------------------------------------------------
# 2. UNITS/ — Larger High-Legibility Unit Labels (16 files, H=13, 12px cap height)
# ---------------------------------------------------------------------------
def render_units():
    # Phase 2 review fix: render units larger (Inter-Bold 16px -> full 12px cap height inside 13px box)
    f_unit = font_inter('Bold', 16)
    f_mu   = font_inter('Bold', 14)
    unit_map = {
        'a':   'A',
        'c':   '°C',
        'f':   '°F',
        'hz':  'Hz',
        'khz': 'kHz',
        'kr':  'kΩ',
        'ma':  'mA',
        'mf':  'mF',
        'mhz': 'MHz',
        'mr':  'MΩ',
        'mv':  'mV',
        'nf':  'nF',
        'r':   'Ω',
        'ua':  'µA',
        'uf':  'µF',
        'v':   'V',
    }
    baseline_y = 12  # caps occupy y=0..12 (full 12px height!)

    for key, text in unit_map.items():
        rel = f'units/{key}.jpg'
        w, h = MANIFEST[rel]
        im = Image.new('RGB', (w, h), C_BG)
        mask = Image.new('L', (w, h), 0)

        if key in ('ua', 'uf'):
            # Compose µ (lifted 2px so its descender stays cleanly inside y<=12) + A/F at full 16px
            suffix = text[1:]
            t1 = Image.new('L', (40, 40), 0)
            ImageDraw.Draw(t1).text((5, 25), 'µ', fill=255, font=f_mu, anchor='ls')
            bb1 = t1.getbbox()
            c1 = t1.crop(bb1)

            t2 = Image.new('L', (40, 40), 0)
            ImageDraw.Draw(t2).text((5, 25), suffix, fill=255, font=f_unit, anchor='ls')
            bb2 = t2.getbbox()
            c2 = t2.crop(bb2)

            gap = 1 if (c1.width + c2.width + 1 <= w) else 0
            tot_w = c1.width + gap + c2.width
            tx = max(0, (w - tot_w) // 2)
            # Align µ bottom at y=12 (h-1), suffix on shared baseline_y=12
            y1 = max(0, h - c1.height)
            y2 = max(0, bb2[1] + (baseline_y - 25))
            mask.paste(c1, (tx, y1))
            mask.paste(c2, (tx + c1.width + gap, y2))
        else:
            tmp = Image.new('L', (80, 40), 0)
            ImageDraw.Draw(tmp).text((10, 25), text, fill=255, font=f_unit, anchor='ls')
            bb = tmp.getbbox()
            crop = tmp.crop(bb)
            if crop.width > w:
                crop = crop.resize((w, crop.height), Image.Resampling.LANCZOS)
            tx = max(0, (w - crop.width) // 2)
            ty = max(0, min(h - crop.height, bb[1] + (baseline_y - 25)))
            mask.paste(crop, (tx, ty))

        im.paste(C_CYAN, (0, 0), mask)
        save_asset(rel, im)

# ---------------------------------------------------------------------------
# 3. MODE/ — Theme 1 & Theme 2 Function Badges + HOLD/REL/AUTO (57 files)
# ---------------------------------------------------------------------------
def make_mode_pill(w, h):
    """Theme 1 dark rounded pill with pure #000000 1px outer border."""
    im = Image.new('RGB', (w, h), C_BG)
    def _pill(d, s):
        d.rounded_rectangle(
            [1.5 * s, 1.5 * s, (w - 1.5) * s - 1, (h - 1.5) * s - 1],
            radius=5.5 * s, fill=C_SURF_2, outline=C_BORDER_SUB, width=1 * s,
        )
    draw_ss(im, _pill)
    enforce_black_border(im, 1)
    return im

def make_mode2_chamfer_badge(w, h, vertical_cn=False):
    """Theme 2 distinct geometric 45-degree chamfered badge with cyan accent tick & 1px black border."""
    im = Image.new('RGB', (w, h), C_BG)
    def _badge(d, s):
        c = (3.5 if vertical_cn else 5.0) * s
        x0, y0 = 1.5 * s, 1.5 * s
        x1, y1 = (w - 1.5) * s - 1, (h - 1.5) * s - 1
        draw_chamfer_rect(d, x0, y0, x1, y1, c, fill=C_SURF_1, outline=C_CYAN_DK, width=int(1.2 * s))
        # Distinct Theme 2 top cyan accent bar inside chamfer
        if vertical_cn:
            d.rectangle([5 * s, 3 * s, (w - 5) * s, 5 * s], fill=C_CYAN)
            d.rectangle([5 * s, (h - 5) * s, (w - 5) * s, (h - 3) * s], fill=C_CYAN_DK)
        else:
            d.rectangle([7 * s, 2.5 * s, (w - 7) * s, 4.5 * s], fill=C_CYAN)
            d.rectangle([7 * s, (h - 4.5) * s, (w - 7) * s, (h - 2.5) * s], fill=C_CYAN_DK)
    draw_ss(im, _badge)
    enforce_black_border(im, 1)
    return im

def render_mode_all():
    f_sym = font_inter('Bold', 15)
    f_sym_sm = font_inter('Bold', 13)
    f_cjk = font_cjk(14, weight='Bold', lang='sc')
    f_cjk_v = font_cjk(14, weight='Bold', lang='sc')
    f_status = font_inter('Bold', 11)

    # --- A. Theme 1 International badges (83x23) ---
    def save_t1_qty(rel, qty, coupling):
        w, h = MANIFEST[rel]
        im = make_mode_pill(w, h)
        d = ImageDraw.Draw(im)
        if len(qty) == 2:  # 'mA'
            d.text((16, 16), qty, fill=C_TEXT_PRIMARY, font=f_sym_sm, anchor='ls')
            sym_x = 43
        else:
            d.text((24, 17), qty, fill=C_TEXT_PRIMARY, font=f_sym, anchor='ls')
            sym_x = 40
        if coupling == 'dc':
            draw_ss(im, lambda dr, s: draw_dc_symbol(dr, sym_x, 11.5, C_CYAN, s))
        elif coupling == 'ac':
            draw_ss(im, lambda dr, s: draw_ac_symbol(dr, sym_x, 11.5, C_CYAN, s))
        elif coupling == 'acdc':
            draw_ss(im, lambda dr, s: draw_acdc_symbol(dr, sym_x, 11.5, C_CYAN, s))
        enforce_black_border(im, 1)
        save_asset(rel, im)

    save_t1_qty('mode/dc_v.jpg',    'V',  'dc')
    save_t1_qty('mode/ac_v.jpg',    'V',  'ac')
    save_t1_qty('mode/ac_dc_v.jpg', 'V',  'acdc')
    save_t1_qty('mode/dc_a.jpg',    'A',  'dc')
    save_t1_qty('mode/ac_a.jpg',    'A',  'ac')
    save_t1_qty('mode/a.jpg',       'A',  'acdc')
    save_t1_qty('mode/dc_a-.jpg',   'mA', 'dc')
    save_t1_qty('mode/ac_a-.jpg',   'mA', 'ac')
    save_t1_qty('mode/a-.jpg',      'mA', 'acdc')

    # mode/r.jpg -> Ω
    im = make_mode_pill(*MANIFEST['mode/r.jpg'])
    ImageDraw.Draw(im).text((41, 17), 'Ω', fill=C_TEXT_PRIMARY, font=f_sym, anchor='ms')
    save_asset('mode/r.jpg', im)

    # mode/cap.jpg -> -||-
    im = make_mode_pill(*MANIFEST['mode/cap.jpg'])
    draw_ss(im, lambda dr, s: draw_cap_symbol(dr, 41.5, 11.5, C_CYAN, C_TEXT_PRIMARY, s))
    save_asset('mode/cap.jpg', im)

    # mode/hz.jpg -> Hz
    im = make_mode_pill(*MANIFEST['mode/hz.jpg'])
    ImageDraw.Draw(im).text((41, 17), 'Hz', fill=C_TEXT_PRIMARY, font=f_sym, anchor='ms')
    save_asset('mode/hz.jpg', im)

    # mode/temp.jpg -> °C/°F
    im = make_mode_pill(*MANIFEST['mode/temp.jpg'])
    d = ImageDraw.Draw(im)
    f_tmp = font_inter('Bold', 14)
    d.text((25, 16), '°C', fill=C_TEXT_PRIMARY, font=f_tmp, anchor='ms')
    d.text((41, 16), '/',  fill=C_CYAN,         font=f_tmp, anchor='ms')
    d.text((57, 16), '°F', fill=C_TEXT_PRIMARY, font=f_tmp, anchor='ms')
    save_asset('mode/temp.jpg', im)

    # mode/ol.jpg -> diode + continuity waves
    im = make_mode_pill(*MANIFEST['mode/ol.jpg'])
    draw_ss(im, lambda dr, s: draw_diode_cont_symbol(dr, 41.5, 11.5, C_TEXT_PRIMARY, C_CYAN, s))
    save_asset('mode/ol.jpg', im)

    # mode/组 1.jpg -> AUTO (STOCK BUG FIX: ATUO -> AUTO)
    im = make_mode_pill(*MANIFEST['mode/组 1.jpg'])
    draw_ss(im, lambda dr, s: dr.ellipse([10 * s, 9.5 * s, 14 * s, 13.5 * s], fill=C_CYAN))
    ImageDraw.Draw(im).text((46, 16), 'AUTO', fill=C_TEXT_PRIMARY, font=font_inter('Bold', 13), anchor='ms')
    save_asset('mode/组 1.jpg', im)

    # --- B. Theme 1 Chinese badges (*_c.jpg, 107x22) ---
    t1_cn = {
        'mode/a-_c.jpg':      '小电流',
        'mode/a_c.jpg':       '大电流',
        'mode/ac_a_c.jpg':    '交流电流',
        'mode/ac_dc_v_c.jpg': '电压',
        'mode/ac_v_c.jpg':    '交流电压',
        'mode/cap_c.jpg':     '电容',
        'mode/dc_a_c.jpg':    '直流电流',
        'mode/dc_v_c.jpg':    '直流电压',
        'mode/hz_c.jpg':      '频率',
        'mode/ol_c.jpg':      '二极管/通断',
        'mode/r_c.jpg':       '电阻',
        'mode/temp_c.jpg':    '温度',
    }
    for rel, label in t1_cn.items():
        w, h = MANIFEST[rel]
        im = make_mode_pill(w, h)
        d = ImageDraw.Draw(im)
        if len(label) >= 5:
            f_use = font_cjk(12, weight='Bold', lang='sc')
            d.text((w // 2, h // 2), label, fill=C_TEXT_PRIMARY, font=f_use, anchor='mm')
        else:
            draw_ss(im, lambda dr, s: dr.ellipse([9 * s, 9 * s, 13 * s, 13 * s], fill=C_CYAN))
            d = ImageDraw.Draw(im)
            d.text((w // 2 + 4, h // 2), label, fill=C_TEXT_PRIMARY, font=f_cjk, anchor='mm')
        enforce_black_border(im, 1)
        save_asset(rel, im)

    # --- C. Status pills: HOLD (48x15) and REL (36x15) ---
    w, h = MANIFEST['mode/hold.jpg']
    im = Image.new('RGB', (w, h), C_BG)
    draw_ss(im, lambda dr, s: dr.rounded_rectangle([1 * s, 1 * s, (w - 1) * s - 1, (h - 1) * s - 1], radius=4 * s, fill=C_AMBER))
    ImageDraw.Draw(im).text((w // 2, h // 2 + 1), 'HOLD', fill=C_BG, font=f_status, anchor='mm')
    save_asset('mode/hold.jpg', im)

    w, h = MANIFEST['mode/rel.jpg']
    im = Image.new('RGB', (w, h), C_BG)
    draw_ss(im, lambda dr, s: dr.rounded_rectangle([1 * s, 1 * s, (w - 1) * s - 1, (h - 1) * s - 1], radius=4 * s, fill=C_CYAN))
    ImageDraw.Draw(im).text((w // 2, h // 2 + 1), 'REL', fill=C_BG, font=f_status, anchor='mm')
    save_asset('mode/rel.jpg', im)

    # --- D. Theme 2 Vertical International badges (34x50) ---
    # STOCK BUG FIX: mode2_ac_v = AC (~), mode2_dc_v = DC (⎓) — every pair strictly matches filename!
    def save_t2_qty(rel, qty, coupling):
        w, h = MANIFEST[rel]
        im = make_mode2_chamfer_badge(w, h, vertical_cn=False)
        d = ImageDraw.Draw(im)
        fq = font_inter('Bold', 12 if len(qty) == 2 else 16)
        d.text((w // 2, 23), qty, fill=C_TEXT_PRIMARY, font=fq, anchor='ms')
        if coupling == 'dc':
            draw_ss(im, lambda dr, s: draw_dc_symbol(dr, 8, 34, C_CYAN, s, width_px=18))
        elif coupling == 'ac':
            draw_ss(im, lambda dr, s: draw_ac_symbol(dr, 8, 34, C_CYAN, s, width_px=18, amp_px=3.2))
        elif coupling == 'acdc':
            draw_ss(im, lambda dr, s: draw_acdc_symbol(dr, 8, 34.5, C_CYAN, s, width_px=18))
        enforce_black_border(im, 1)
        save_asset(rel, im)

    save_t2_qty('mode/mode2_dc_v.jpg',   'V',  'dc')    # FIXED from stock AC
    save_t2_qty('mode/mode2_ac_v.jpg',   'V',  'ac')    # FIXED from stock DC
    save_t2_qty('mode/mode2_v.jpg',      'V',  'acdc')
    save_t2_qty('mode/mode2_dc_a.jpg',   'A',  'dc')
    save_t2_qty('mode/mode2_ac_a.jpg',   'A',  'ac')
    save_t2_qty('mode/mode2_a.jpg',      'A',  'acdc')
    save_t2_qty('mode/mode2_dc_ma.jpg',  'mA', 'dc')
    save_t2_qty('mode/mode2_ac_a-.jpg',  'mA', 'ac')
    save_t2_qty('mode/mode2_ma.jpg',     'mA', 'acdc')

    # mode/mode2_r.jpg -> Ω
    w, h = MANIFEST['mode/mode2_r.jpg']
    im = make_mode2_chamfer_badge(w, h)
    ImageDraw.Draw(im).text((w // 2, 31), 'Ω', fill=C_TEXT_PRIMARY, font=font_inter('Bold', 18), anchor='ms')
    save_asset('mode/mode2_r.jpg', im)

    # mode/mode2_cap.jpg -> -||-
    w, h = MANIFEST['mode/mode2_cap.jpg']
    im = make_mode2_chamfer_badge(w, h)
    draw_ss(im, lambda dr, s: draw_cap_symbol(dr, w / 2, h / 2, C_CYAN, C_TEXT_PRIMARY, s, scale_sym=0.82))
    save_asset('mode/mode2_cap.jpg', im)

    # mode/mode2_hz.jpg -> Hz
    w, h = MANIFEST['mode/mode2_hz.jpg']
    im = make_mode2_chamfer_badge(w, h)
    ImageDraw.Draw(im).text((w // 2, 30), 'Hz', fill=C_TEXT_PRIMARY, font=font_inter('Bold', 14), anchor='ms')
    save_asset('mode/mode2_hz.jpg', im)

    # mode/mode2_ol.jpg -> stacked diode + continuity
    w, h = MANIFEST['mode/mode2_ol.jpg']
    im = make_mode2_chamfer_badge(w, h)
    draw_ss(im, lambda dr, s: draw_diode_cont_vertical(dr, w / 2, h / 2, C_TEXT_PRIMARY, C_CYAN, s))
    save_asset('mode/mode2_ol.jpg', im)

    # mode/mode2_tem.jpg -> °C / °F stacked
    w, h = MANIFEST['mode/mode2_tem.jpg']
    im = make_mode2_chamfer_badge(w, h)
    d = ImageDraw.Draw(im)
    ft = font_inter('Bold', 12)
    d.text((w // 2, 18), '°C', fill=C_TEXT_PRIMARY, font=ft, anchor='ms')
    d.line([(9, 25), (w - 10, 25)], fill=C_CYAN, width=1)
    d.text((w // 2, 40), '°F', fill=C_TEXT_PRIMARY, font=ft, anchor='ms')
    save_asset('mode/mode2_tem.jpg', im)

    # --- E. Theme 2 Vertical Chinese badges (20x126) ---
    t2_cn = {
        'mode/mode2_a-_c.jpg':   '小电流',
        'mode/mode2_a_c.jpg':    '大电流',
        'mode/mode2_ac_a_c.jpg': '交流电流',
        'mode/mode2_ac_v_c.jpg': '交流电压',
        'mode/mode2_cap_c.jpg':  '电容',
        'mode/mode2_dc_a_c.jpg': '直流电流',
        'mode/mode2_dc_v_c.jpg': '直流电压',
        'mode/mode2_hz_c.jpg':   '频率',
        'mode/mode2_ol_c.jpg':   '二极管/通断',
        'mode/mode2_r_c.jpg':    '电阻',
        'mode/mode2_tem_c.jpg':  '温度',
        'mode/mode2_v_c.jpg':    '电压',
    }
    for rel, label in t2_cn.items():
        w, h = MANIFEST[rel]
        im = make_mode2_chamfer_badge(w, h, vertical_cn=True)
        d = ImageDraw.Draw(im)
        chars = list(label)
        n = len(chars)
        sz = 13 if n >= 5 else 14
        f_v = font_cjk(sz, weight='Bold', lang='sc')
        step = 17 if n >= 6 else 22
        total_h = (n - 1) * step
        y0 = h / 2 - total_h / 2
        for i, ch in enumerate(chars):
            col = C_CYAN if ch == '/' else C_TEXT_PRIMARY
            d.text((w // 2, int(y0 + i * step)), ch, fill=col, font=f_v, anchor='mm')
        enforce_black_border(im, 1)
        save_asset(rel, im)

    # --- F. Theme 2 Min / Max recording readout bar (204x18) ---
    for rel, lbl_min, lbl_max, is_cn in (
        ('mode/mode2_max.jpg',   'Min', 'Max', False),
        ('mode/mode2_max_c.jpg', '最小', '最大', True),
    ):
        w, h = MANIFEST[rel]
        im = Image.new('RGB', (w, h), C_BG)
        def _bar(d, s):
            # Left Min box: x=0..99, badge x=0..28, black value slot x=29..98
            draw_chamfer_rect(d, 0.5 * s, 0.5 * s, 99.5 * s, (h - 0.5) * s, 3 * s, fill=C_BG, outline=C_BORDER_SUB, width=1 * s)
            d.polygon([(0.5 * s, 3.5 * s), (3.5 * s, 0.5 * s), (29 * s, 0.5 * s), (29 * s, (h - 0.5) * s), (3.5 * s, (h - 0.5) * s), (0.5 * s, (h - 3.5) * s)], fill=C_CYAN_DK)
            d.line([(29 * s, 1 * s), (29 * s, (h - 1) * s)], fill=C_CYAN, width=1 * s)
            # Right Max box: x=104..203, badge x=104..132, black value slot x=133..202
            draw_chamfer_rect(d, 104.5 * s, 0.5 * s, (w - 0.5) * s, (h - 0.5) * s, 3 * s, fill=C_BG, outline=C_BORDER_SUB, width=1 * s)
            d.polygon([(104.5 * s, 3.5 * s), (107.5 * s, 0.5 * s), (133 * s, 0.5 * s), (133 * s, (h - 0.5) * s), (107.5 * s, (h - 0.5) * s), (104.5 * s, (h - 3.5) * s)], fill=C_RED_DK)
            d.line([(133 * s, 1 * s), (133 * s, (h - 1) * s)], fill=C_RED, width=1 * s)
        draw_ss(im, _bar)
        d = ImageDraw.Draw(im)
        f_l = font_cjk(11, weight='Bold', lang='sc') if is_cn else font_inter('Bold', 11)
        d.text((15, h // 2), lbl_min, fill=C_CYAN, font=f_l, anchor='mm')
        d.text((119, h // 2), lbl_max, fill=C_RED, font=f_l, anchor='mm')
        save_asset(rel, im)

# ---------------------------------------------------------------------------
# 4. CELL/ & CELL_RIN.JPG — Top & Bottom Status Frame + 10-Step Battery Gauge (15 files)
# ---------------------------------------------------------------------------
def render_cell():
    rail_color = C_BORDER_SUB
    rail_hi    = C_BORDER_STR

    # Left corner bracket: cell/--cell.jpg (8x22)
    w, h = MANIFEST['cell/--cell.jpg']
    im = Image.new('RGB', (w, h), C_BG)
    px = im.load()
    for x in range(4, 8):
        px[x, 0] = rail_color
        px[x, 1] = rail_color
    px[3, 0] = rail_color; px[3, 1] = rail_hi
    px[2, 1] = rail_hi;    px[2, 2] = rail_color
    px[1, 2] = rail_hi;    px[1, 3] = rail_color
    px[0, 3] = rail_color
    for y in range(4, h):
        c = rail_color if y < 12 else (C_SURF_2 if y < 17 else C_SURF_1)
        px[0, y] = c
        px[1, y] = c
    save_asset('cell/--cell.jpg', im)
    save_asset('cell/cell--.jpg', im.transpose(Image.Transpose.FLIP_LEFT_RIGHT))

    for rel in ('cell/-cell.jpg', 'cell/cell-.jpg'):
        w, h = MANIFEST[rel]
        save_asset(rel, Image.new('RGB', (w, h), rail_color))

    # cell0..9 (202x10)
    for step in range(10):
        rel = f'cell/cell{step}.jpg'
        w, h = MANIFEST[rel]
        im = Image.new('RGB', (w, h), C_BG)
        if step == 0:
            lit_col, batt_col, batt_fill, batt_frac = C_RED, C_RED, C_RED, 0.14
        elif step <= 2:
            lit_col, batt_col, batt_fill, batt_frac = C_AMBER, C_AMBER, C_AMBER, (0.25 if step == 1 else 0.35)
        else:
            lit_col, batt_col, batt_fill, batt_frac = C_GREEN, C_GREEN, C_GREEN, min(1.0, step / 9.0)

        def _gauge(d, s):
            d.rectangle([0, 1 * s, 12 * s, 3 * s - 1], fill=rail_color)
            d.rectangle([(w - 12) * s, 1 * s, w * s - 1, 3 * s - 1], fill=rail_color)
            d.rounded_rectangle([8 * s, 0.5 * s, (w - 8) * s, (h - 0.5) * s], radius=4.5 * s,
                                fill=C_SURF_1, outline=rail_color, width=1 * s)
            draw_battery_icon(d, 90, 1.8, 22, 6.4, batt_col, batt_fill, batt_frac, s)
            seg_w, seg_pitch, seg_y0, seg_y1 = 5.2 * s, 7.4 * s, 2.6 * s, 7.4 * s
            for i in range(9):
                col = lit_col if (i < step) else C_SURF_3
                rx0 = 118.5 * s + i * seg_pitch
                d.rounded_rectangle([rx0, seg_y0, rx0 + seg_w, seg_y1], radius=1.8 * s, fill=col)
                lx1 = 83.5 * s - i * seg_pitch
                d.rounded_rectangle([lx1 - seg_w, seg_y0, lx1, seg_y1], radius=1.8 * s, fill=col)

        draw_ss(im, _gauge)
        save_asset(rel, im)

    # cell_rin.jpg (320x27 at (0, 213)) — Bottom matching Theme 1 frame bracket (stock_b=9 -> 1px black border!)
    w, h = MANIFEST['cell_rin.jpg']
    im = Image.new('RGB', (w, h), C_BG)
    def _bottom_rail(d, s):
        # Smooth rounded U-tray rail mirroring top cell/ frame
        x0, x1 = 3 * s, (w - 4) * s
        yb = (h - 4) * s
        yt = 4 * s
        r = 6 * s
        # Left vertical fade + bottom-left curve + horizontal rail + bottom-right curve + right vertical fade
        d.arc([x0, yb - 2 * r, x0 + 2 * r, yb], start=90, end=180, fill=rail_color, width=2 * s)
        d.arc([x1 - 2 * r, yb - 2 * r, x1, yb], start=0, end=90, fill=rail_color, width=2 * s)
        d.line([(x0 + r, yb - 1 * s), (x1 - r, yb - 1 * s)], fill=rail_color, width=2 * s)
        d.line([(x0 + 1 * s, yt + 6 * s), (x0 + 1 * s, yb - r)], fill=rail_color, width=2 * s)
        d.line([(x1 - 1 * s, yt + 6 * s), (x1 - 1 * s, yb - r)], fill=rail_color, width=2 * s)
        d.line([(x0 + 1 * s, yt), (x0 + 1 * s, yt + 6 * s)], fill=C_SURF_2, width=2 * s)
        d.line([(x1 - 1 * s, yt), (x1 - 1 * s, yt + 6 * s)], fill=C_SURF_2, width=2 * s)
        # Subtle center cyan anchor accent on bottom rail
        d.rounded_rectangle([(w // 2 - 22) * s, yb - 2 * s, (w // 2 + 22) * s, yb], radius=1 * s, fill=C_CYAN_DK)
    draw_ss(im, _bottom_rail)
    enforce_black_border(im, 1)
    save_asset('cell_rin.jpg', im)

# ---------------------------------------------------------------------------
# 5. GIMAGE* — Stepped Horizon Frame & Animated Depth Arcs (9 files)
# ---------------------------------------------------------------------------
def _draw_gimage_master():
    """Render 260x240 master stepped horizon arc canvas so sub-tiles slice cleanly."""
    w, h = 260, 240
    im = Image.new('RGB', (w, h), C_BG)

    def _arcs(d, s):
        # 4 stepped concentric subtle horizon tiers on top (y=12..68) and mirrored bottom (y=172..228)
        # Calm low-luminance tones keep HOLD/REL and the main reading effortlessly dominant
        tiers_up = [
            (8,   252, 12, 26, C_CYAN_DEEP, C_CYAN_BG,    C_CYAN_DK),   # tier 1 (inside up1)
            (34,  226, 37, 45, C_CYAN_DEEP, C_CYAN_BG,    C_CYAN_DK),   # tier 2 (inside up2)
            (54,  206, 51, 57, C_SURF_1,    C_SURF_2,     C_BORDER_SUB),# tier 3 (inside up3)
            (78,  182, 64, 68, C_SURF_1,    C_SURF_2,     C_BORDER_SUB),# tier 4 (inside up4)
        ]
        for x0, x1, yt, yb, fill_c, stroke_c, hi_c in tiers_up:
            rad = min(8, (yb - yt) // 2 + 2) * s
            d.rounded_rectangle([x0 * s, yt * s, x1 * s, yb * s], radius=rad, fill=fill_c, outline=stroke_c, width=int(1.0 * s))
            d.line([(x0 + 18) * s, (yb - 1) * s, (x1 - 18) * s, (yb - 1) * s], fill=hi_c, width=int(1.4 * s))

        tiers_dn = [
            (8,   252, 214, 228, C_CYAN_DEEP, C_CYAN_BG,    C_CYAN_DK),
            (34,  226, 205, 213, C_CYAN_DEEP, C_CYAN_BG,    C_CYAN_DK),
            (54,  206, 192, 198, C_SURF_1,    C_SURF_2,     C_BORDER_SUB),
            (78,  182, 180, 184, C_SURF_1,    C_SURF_2,     C_BORDER_SUB),
        ]
        for x0, x1, yt, yb, fill_c, stroke_c, hi_c in tiers_dn:
            rad = min(8, (yb - yt) // 2 + 2) * s
            d.rounded_rectangle([x0 * s, yt * s, x1 * s, yb * s], radius=rad, fill=fill_c, outline=stroke_c, width=int(1.0 * s))
            d.line([(x0 + 18) * s, (yt + 1) * s, (x1 - 18) * s, (yt + 1) * s], fill=hi_c, width=int(1.4 * s))

    draw_ss(im, _arcs)
    enforce_black_border(im, 1)
    return im

def render_gimage():
    master = _draw_gimage_master()
    save_asset('gImage.jpg', master)

    # Render lit/active sub-tiles matching exact stock positions inside gImage.jpg
    # Up/Down 1..4 are bright cyan active depth bands corresponding to tiers 1..4
    sub_specs = [
        ('gImage_up1.jpg',   (1,   0,   254, 53),  (7,  12, 247, 30), True),
        ('gImage_up2.jpg',   (29,  34,  202, 14),  (5,  3,  197, 11), True),
        ('gImage_up3.jpg',   (48,  48,  163, 12),  (6,  3,  157, 9),  True),
        ('gImage_up4.jpg',   (72,  62,  115, 8),   (6,  2,  109, 6),  True),
        ('gImage_down1.jpg', (1,   200, 258, 40),  (7,  12, 251, 30), False),
        ('gImage_down2.jpg', (29,  203, 202, 14),  (5,  2,  197, 10), False),
        ('gImage_down3.jpg', (48,  189, 163, 12),  (6,  3,  157, 9),  False),
        ('gImage_down4.jpg', (72,  178, 115, 8),   (6,  2,  109, 6),  False),
    ]
    for rel, _, (x0, yt, x1, yb), is_up in sub_specs:
        w, h = MANIFEST[rel]
        im = Image.new('RGB', (w, h), C_BG)
        def _band(d, s):
            rad = max(2, min(8, (yb - yt) // 2 + 1)) * s
            d.rounded_rectangle([x0 * s, yt * s, x1 * s, yb * s], radius=rad, fill=C_CYAN_BG, outline=C_CYAN_MID, width=int(1.2 * s))
            hy = (yb - 1) if is_up else (yt + 1)
            d.line([(x0 + 12) * s, hy * s, (x1 - 12) * s, hy * s], fill=C_CYAN, width=int(1.8 * s))
        draw_ss(im, _band)
        enforce_black_border(im, 1)
        save_asset(rel, im)

# ---------------------------------------------------------------------------
# 6. MODE3_* — Monitor-Mode Semicircular Threshold Gauge (8 files)
# ---------------------------------------------------------------------------
def _draw_arc_wedge(d, cx, cy, r_in, r_out, a0_deg, a1_deg, fill, outline, width, steps=40):
    """Draw a smooth annular sector polygon from a0_deg to a1_deg (standard math angles: 180=left, 90=top, 0=right)."""
    outer = []
    inner = []
    for i in range(steps + 1):
        ang = math.radians(a0_deg + (a1_deg - a0_deg) * (i / steps))
        outer.append((cx + math.cos(ang) * r_out, cy - math.sin(ang) * r_out))
    for i in range(steps, -1, -1):
        ang = math.radians(a0_deg + (a1_deg - a0_deg) * (i / steps))
        inner.append((cx + math.cos(ang) * r_in, cy - math.sin(ang) * r_in))
    poly = outer + inner
    d.polygon(poly, fill=fill)
    if outline is not None:
        d.line(poly + [poly[0]], fill=outline, width=width, joint='curve')

def _render_mode3_master(state):
    """
    Render unified 281x100 Monitor-mode semicircle gauge for state in ('min', 'medi', 'max').
    Slices identically into:
      left  (0, 0, 101, 100)  -> drawn at x=19
      mid   (101, 0, 180, 51) -> drawn at x=120
      right (180, 0, 281, 100)-> drawn at x=199
    Geometry ensures inner arc at seam dx=±39.5 stays at y<=47.5 inside mid tile H=51 (zero clip!).
    """
    W, H = 281, 100
    im = Image.new('RGB', (W, H), C_BG)

    def _gauge(d, s):
        cx, cy = (W / 2.0) * s, 135.0 * s
        r_out, r_in = 131.0 * s, 96.0 * s
        lw = int(2.0 * s)

        # Zone 1: Left MIN zone (153° -> 132°)
        if state == 'min':
            _draw_arc_wedge(d, cx, cy, r_in, r_out, 153, 132, C_CYAN_DK, C_CYAN, lw)
            _draw_arc_wedge(d, cx, cy, r_out - 5 * s, r_out, 153, 132, C_CYAN, None, 0)
        else:
            _draw_arc_wedge(d, cx, cy, r_in, r_out, 153, 132, C_SURF_2, C_BORDER_SUB, int(1.3 * s))

        # Zone 2: Center IN-RANGE zone (128° -> 52°) — Semantic Green when lit!
        if state == 'medi':
            _draw_arc_wedge(d, cx, cy, r_in, r_out, 128, 52, C_GREEN_DK, C_GREEN, lw, steps=64)
            _draw_arc_wedge(d, cx, cy, r_out - 5 * s, r_out, 128, 52, C_GREEN, None, 0, steps=64)
        else:
            _draw_arc_wedge(d, cx, cy, r_in, r_out, 128, 52, C_SURF_2, C_BORDER_SUB, int(1.3 * s), steps=64)

        # Zone 3: Right MAX zone (48° -> 27°) — Semantic Red when lit!
        if state == 'max':
            _draw_arc_wedge(d, cx, cy, r_in, r_out, 48, 27, C_RED_DK, C_RED, lw)
            _draw_arc_wedge(d, cx, cy, r_out - 5 * s, r_out, 48, 27, C_RED, None, 0)
        else:
            _draw_arc_wedge(d, cx, cy, r_in, r_out, 48, 27, C_SURF_2, C_BORDER_SUB, int(1.3 * s))

    draw_ss(im, _gauge)
    d = ImageDraw.Draw(im)
    f_lbl = font_inter('Bold', 11)
    d.text((8, 93), 'MIN', fill=C_CYAN if state == 'min' else C_TEXT_MUTED, font=f_lbl, anchor='lm')
    d.text((W - 8, 93), 'MAX', fill=C_RED if state == 'max' else C_TEXT_MUTED, font=f_lbl, anchor='rm')
    return im

def render_mode3_gauge():
    m_min  = _render_mode3_master('min')
    m_medi = _render_mode3_master('medi')
    m_max  = _render_mode3_master('max')

    # Note: firmware reuses mode3_max2.jpg (unlit center) for BOTH min and max states!
    save_asset('mode3_min1.jpg',  m_min.crop((0,   0, 101, 100)))
    save_asset('mode3_min3.jpg',  m_min.crop((180, 0, 281, 100)))
    save_asset('mode3_medi1.jpg', m_medi.crop((0,   0, 101, 100)))
    save_asset('mode3_medi2.jpg', m_medi.crop((101, 0, 180, 51)))
    save_asset('mode3_medi3.jpg', m_medi.crop((180, 0, 281, 100)))
    save_asset('mode3_max1.jpg',  m_max.crop((0,   0, 101, 100)))
    save_asset('mode3_max2.jpg',  m_max.crop((101, 0, 180, 51)))
    save_asset('mode3_max3.jpg',  m_max.crop((180, 0, 281, 100)))

# ---------------------------------------------------------------------------
# 7. LIVE & NCV — Theme 1 (15 files) & Theme 2 motif2/ (25 files)
# ---------------------------------------------------------------------------
def _draw_horizontal_wire(d, s, cy=121.5, accent=None, energized=False):
    """Draw clean precision horizontal insulated cable with stripped copper core at y=cy-9..cy+9."""
    w = 320 * s
    y0, y1 = (cy - 8.5) * s, (cy + 8.5) * s
    # Outer insulation left & right
    jacket_col = C_SURF_2
    jacket_hi  = C_BORDER_STR
    if accent == C_RED:
        jacket_col = C_RED_DK
        jacket_hi  = C_RED_MID
    elif accent == C_AMBER:
        jacket_col = C_AMBER_DK
        jacket_hi  = C_AMBER_MID
    elif accent == C_CYAN:
        jacket_col = C_CYAN_BG
        jacket_hi  = C_CYAN_MID

    d.rectangle([0, y0, w, y1], fill=jacket_col)
    # Top & bottom crisp rim lines
    d.line([(0, y0 + 1 * s), (w, y0 + 1 * s)], fill=jacket_hi, width=int(1.5 * s))
    d.line([(0, y1 - 1 * s), (w, y1 - 1 * s)], fill=C_SURF_1, width=int(1.5 * s))
    # Specular highlight bar
    d.rectangle([0, (cy - 4.5) * s, w, (cy - 2.2) * s], fill=jacket_hi)

    # Stripped central conductor sleeve x=96..224
    sx0, sx1 = 96 * s, 224 * s
    # Metallic collar rings at ends of stripped window
    for cx_r in (sx0, sx1 - 6 * s):
        d.rectangle([cx_r, y0 - 1 * s, cx_r + 6 * s, y1 + 1 * s], fill=C_BORDER_STR)
        d.rectangle([cx_r + 1 * s, (cy - 5) * s, cx_r + 5 * s, (cy - 2) * s], fill=C_TEXT_SEC)

    # Inner conductor core (copper strands or energized glowing core)
    core_x0, core_x1 = sx0 + 6 * s, sx1 - 6 * s
    core_y0, core_y1 = (cy - 6.0) * s, (cy + 6.0) * s
    if energized:
        d.rectangle([core_x0, core_y0, core_x1, core_y1], fill=C_RED_MID)
        # Energized bright pulse dashes inside conductor
        for i in range(7):
            bx = core_x0 + (6 + i * 16) * s
            d.rounded_rectangle([bx, (cy - 2.2) * s, bx + 10 * s, (cy + 2.2) * s], radius=1.5 * s, fill=C_AMBER)
    else:
        d.rectangle([core_x0, core_y0, core_x1, core_y1], fill=C_COPPER_DK)
        # 3 clean parallel copper strands
        for dy in (-3.2, 0.0, 3.2):
            d.rounded_rectangle([core_x0 + 2 * s, (cy + dy - 1.1) * s, core_x1 - 2 * s, (cy + dy + 1.1) * s],
                                radius=1 * s, fill=C_COPPER)
        if accent is not None:
            # Subtle active field tint along core edges
            d.line([(core_x0, core_y0), (core_x1, core_y0)], fill=accent, width=int(1.4 * s))
            d.line([(core_x0, core_y1), (core_x1, core_y1)], fill=accent, width=int(1.4 * s))

def _draw_ncv_t1_ring(d, s, w, h, color_stroke, color_fill, pad=3.5):
    """Smooth symmetric elliptical electromagnetic field ring for Theme 1 NCV overlays."""
    x0, y0 = pad * s, pad * s
    x1, y1 = (w - pad) * s, (h - pad) * s
    d.ellipse([x0, y0, x1, y1], fill=color_fill, outline=color_stroke, width=int(2.2 * s))
    # Inner subtle contour for fluid depth
    ix0, iy0 = (pad + 7) * s, (pad + 3.5) * s
    ix1, iy1 = (w - pad - 7) * s, (h - pad - 3.5) * s
    if ix1 > ix0 + 8 * s and iy1 > iy0 + 3 * s:
        d.ellipse([ix0, iy0, ix1, iy1], outline=color_stroke, width=int(1.0 * s))

def _draw_ncv_t2_chevron(d, s, w, h, is_up, color_stroke, color_fill, color_bar):
    """Theme 2 angular chamfered trapezoid wave bracket (up = arches upward; do = arches downward)."""
    pad_x = 4.0 * s
    pad_y = 3.5 * s
    x0, x1 = pad_x, w * s - pad_x
    y0, y1 = pad_y, h * s - pad_y
    inset = min(18 * s, (y1 - y0) * 0.72)
    thick = max(6 * s, (y1 - y0) * 0.42)

    if is_up:
        # Arch pointing up: flat top bar, angled down-outward legs
        poly = [
            (x0 + inset, y0), (x1 - inset, y0),
            (x1, y1), (x1 - thick * 0.9, y1),
            (x1 - inset - thick * 0.3, y0 + thick),
            (x0 + inset + thick * 0.3, y0 + thick),
            (x0 + thick * 0.9, y1), (x0, y1),
        ]
        bar_y = y0 + 2 * s
        bar_x0, bar_x1 = x0 + inset + 6 * s, x1 - inset - 6 * s
    else:
        # Arch pointing down: flat bottom bar, angled up-outward legs
        poly = [
            (x0, y0), (x0 + thick * 0.9, y0),
            (x0 + inset + thick * 0.3, y1 - thick),
            (x1 - inset - thick * 0.3, y1 - thick),
            (x1 - thick * 0.9, y0), (x1, y0),
            (x1 - inset, y1), (x0 + inset, y1),
        ]
        bar_y = y1 - 2 * s
        bar_x0, bar_x1 = x0 + inset + 6 * s, x1 - inset - 6 * s

    d.polygon(poly, fill=color_fill)
    d.line(poly + [poly[0]], fill=color_stroke, width=int(1.8 * s), joint='curve')
    if bar_x1 > bar_x0:
        d.line([(bar_x0, bar_y), (bar_x1, bar_y)], fill=color_bar, width=int(2.2 * s))

def render_live_and_ncv():
    # --- 1. live.jpg (320x240) — Safe / Neutral standby ---
    im = Image.new('RGB', (320, 240), C_BG)
    def _live_idle(d, s):
        _draw_horizontal_wire(d, s, cy=121.5, accent=None, energized=False)
        # Calm subtle status indicator badge above wire
        d.rounded_rectangle([118 * s, 56 * s, 202 * s, 82 * s], radius=8 * s, fill=C_SURF_1, outline=C_BORDER_SUB, width=int(1.5 * s))
        d.ellipse([128 * s, 65 * s, 136 * s, 73 * s], fill=C_GREEN)
    draw_ss(im, _live_idle)
    ImageDraw.Draw(im).text((168, 69), 'SAFE', fill=C_TEXT_IDLE, font=font_inter('Bold', 13), anchor='mm')
    save_asset('live.jpg', im)

    # --- 2. live1.jpg (320x240) — LIVE high-voltage detected! ---
    im = Image.new('RGB', (320, 240), C_BG)
    def _live_hot(d, s):
        _draw_horizontal_wire(d, s, cy=152.0, accent=C_RED, energized=True)
        # Subtle red alert halo ring behind warning triangle (flat RGB565-safe)
        d.ellipse([104 * s, 24 * s, 216 * s, 136 * s], outline=C_RED_DK, width=int(2.0 * s))
        draw_warning_triangle(d, 160, 84, 42, C_RED, C_RED_DK, C_TEXT_READING, s, bolt=True)
        # Live voltage danger pill at bottom
        d.rounded_rectangle([108 * s, 184 * s, 212 * s, 212 * s], radius=8 * s, fill=C_RED_DK, outline=C_RED, width=int(1.8 * s))
    draw_ss(im, _live_hot)
    ImageDraw.Draw(im).text((160, 198), 'LIVE', fill=C_RED, font=font_inter('Bold', 15), anchor='mm')
    save_asset('live1.jpg', im)

    # --- 3. ncv0.jpg (320x240) — Theme 1 idle (wire + 6 dimmed rings at exact overlay coordinates) ---
    im = Image.new('RGB', (320, 240), C_BG)
    def _ncv0(d, s):
        _draw_horizontal_wire(d, s, cy=121.5, accent=None, energized=False)
    draw_ss(im, _ncv0)
    # Stamp dimmed rings at exact overlay coordinates so lit overlays replace them 1:1
    for (ox, oy, rw, rh) in [
        (95, 90, 132, 23), (65, 60, 202, 32), (30, 20, 265, 40),
        (95, 140, 132, 23), (65, 160, 202, 32), (30, 195, 265, 40),
    ]:
        tile = Image.new('RGB', (rw, rh), C_BG)
        draw_ss(tile, lambda dr, s, rw=rw, rh=rh: _draw_ncv_t1_ring(dr, s, rw, rh, C_BORDER_SUB, C_SURF_1))
        im.paste(tile, (ox, oy))
    save_asset('ncv0.jpg', im)

    # --- 4. ncv1.jpg, ncv2.jpg, ncv3.jpg (320x240) — Theme 1 active backgrounds ---
    # Keep ALL overlay zones strictly #000000!
    levels = [
        (1, C_CYAN,  C_CYAN_BG,  C_CYAN_MID),
        (2, C_AMBER, C_AMBER_DK, C_AMBER_MID),
        (3, C_RED,   C_RED_DK,   C_RED_MID),
    ]
    for lvl, col_hi, col_fill, col_mid in levels:
        im = Image.new('RGB', (320, 240), C_BG)
        def _ncv_bg(d, s, col_hi=col_hi, col_fill=col_fill, lvl=lvl):
            _draw_horizontal_wire(d, s, cy=121.5, accent=col_hi, energized=(lvl == 3))
            # Flanking warning triangles at x=22 & x=298, y=100 (outside wave boxes x=30..295 / y=90..113)
            draw_warning_triangle(d, 22, 100, 11, col_hi, col_fill, C_TEXT_READING, s, bolt=True)
            draw_warning_triangle(d, 298, 100, 11, col_hi, col_fill, C_TEXT_READING, s, bolt=True)
        draw_ss(im, _ncv_bg)
        save_asset(f'ncv{lvl}.jpg', im)

        # Theme 1 wave overlays ncv{lvl}_1..3 (132x23, 202x32, 265x40)
        for step in (1, 2, 3):
            rel = f'ncv{lvl}_{step}.jpg'
            w, h = MANIFEST[rel]
            tile = Image.new('RGB', (w, h), C_BG)
            draw_ss(tile, lambda dr, s, w=w, h=h, ch=col_hi, cf=col_fill: _draw_ncv_t1_ring(dr, s, w, h, ch, cf))
            enforce_black_border(tile, 2)
            save_asset(rel, tile)

    # --- 5. motif2/ncv0.jpg (320x240) + 18 motif2/ncv{1,2,3}_{up,do}_{1,2,3}.jpg ---
    im = Image.new('RGB', (320, 240), C_BG)
    draw_ss(im, lambda dr, s: _draw_horizontal_wire(dr, s, cy=121.5, accent=C_CYAN_DK, energized=False))
    for (ox, oy, rw, rh, is_up) in [
        (95, 90, 132, 23, True),  (65, 60, 202, 32, True),  (30, 20, 265, 40, True),
        (95, 140, 132, 23, False), (65, 160, 202, 32, False), (30, 195, 265, 40, False),
    ]:
        tile = Image.new('RGB', (rw, rh), C_BG)
        draw_ss(tile, lambda dr, s, rw=rw, rh=rh, u=is_up: _draw_ncv_t2_chevron(dr, s, rw, rh, u, C_BORDER_SUB, C_SURF_1, C_BORDER_STR))
        im.paste(tile, (ox, oy))
    save_asset('motif2/ncv0.jpg', im)

    for lvl, col_hi, col_fill, col_mid in levels:
        for direction, is_up in (('up', True), ('do', False)):
            for step in (1, 2, 3):
                rel = f'motif2/ncv{lvl}_{direction}_{step}.jpg'
                w, h = MANIFEST[rel]
                tile = Image.new('RGB', (w, h), C_BG)
                draw_ss(tile, lambda dr, s, w=w, h=h, u=is_up, ch=col_hi, cf=col_fill, cm=col_mid:
                        _draw_ncv_t2_chevron(dr, s, w, h, u, cm, cf, ch))
                enforce_black_border(tile, 2)
                save_asset(rel, tile)

# ---------------------------------------------------------------------------
# 8. MOTIF2/ CHROME — Theme 2 Distinct Chamfered Frames (6 files)
# ---------------------------------------------------------------------------
def render_motif2_chrome():
    # 1. motif2/electric_frame.jpg (318x22 at (1,0)) — Top telemetry ruler bar with chamfered center notch
    w, h = MANIFEST['motif2/electric_frame.jpg']
    im = Image.new('RGB', (w, h), C_BG)
    def _eframe(d, s):
        # Center hexagonal/chamfered window around x=122..196
        c0, c1 = 122 * s, 196 * s
        d.line([(4 * s, 4 * s), (c0 - 8 * s, 4 * s), (c0, 18 * s), (c1, 18 * s), (c1 + 8 * s, 4 * s), ((w - 4) * s, 4 * s)],
               fill=C_CYAN_MID, width=int(1.8 * s))
        d.line([(4 * s, 18 * s), (c0 - 12 * s, 18 * s)], fill=C_BORDER_SUB, width=int(1.2 * s))
        d.line([(c1 + 12 * s, 18 * s), ((w - 4) * s, 18 * s)], fill=C_BORDER_SUB, width=int(1.2 * s))
        # Crisp diagonal telemetry ticks left & right
        for x in range(10, 110, 8):
            d.line([(x * s, 8 * s), ((x + 3) * s, 14 * s)], fill=C_CYAN_DK, width=int(1.5 * s))
        for x in range(208, 308, 8):
            d.line([((x + 3) * s, 8 * s), (x * s, 14 * s)], fill=C_CYAN_DK, width=int(1.5 * s))
        # Cyan center accent line
        d.line([(c0 + 6 * s, 18 * s), (c1 - 6 * s, 18 * s)], fill=C_CYAN, width=int(2.0 * s))
    draw_ss(im, _eframe)
    save_asset('motif2/electric_frame.jpg', im)

    # 2 & 3. motif2/menu_adorn1.jpg (320x29 at (0,0)) & menu_adorn2.jpg (320x29 at (0,211))
    for rel, is_top in (('motif2/menu_adorn1.jpg', True), ('motif2/menu_adorn2.jpg', False)):
        w, h = MANIFEST[rel]
        im = Image.new('RGB', (w, h), C_BG)
        def _adorn(d, s, top=is_top):
            if top:
                # Asymmetric angled top tech bar
                poly = [(2 * s, 2 * s), (126 * s, 2 * s), (108 * s, 22 * s), (2 * s, 22 * s)]
                d.polygon(poly, fill=C_CYAN_DEEP)
                d.line([(2 * s, 22 * s), (108 * s, 22 * s), (126 * s, 4 * s), ((w - 2) * s, 4 * s)], fill=C_CYAN_MID, width=int(1.6 * s))
                d.line([(12 * s, 22 * s), (96 * s, 22 * s)], fill=C_CYAN, width=int(2.2 * s))
            else:
                poly = [(2 * s, (h - 2) * s), (126 * s, (h - 2) * s), (108 * s, 7 * s), (2 * s, 7 * s)]
                d.polygon(poly, fill=C_CYAN_DEEP)
                d.line([(2 * s, 7 * s), (108 * s, 7 * s), (126 * s, (h - 4) * s), ((w - 2) * s, (h - 4) * s)], fill=C_CYAN_MID, width=int(1.6 * s))
                d.line([(12 * s, 7 * s), (96 * s, 7 * s)], fill=C_CYAN, width=int(2.2 * s))
        draw_ss(im, _adorn)
        save_asset(rel, im)

    # 4 & 5. motif2/mode1_adorn1.jpg (225x32 at (48,56)) & mode1_adorn2.jpg (224x32 at (48,163))
    # Strict black border required (stock_b=16, 11)!
    for rel, is_top in (('motif2/mode1_adorn1.jpg', True), ('motif2/mode1_adorn2.jpg', False)):
        w, h = MANIFEST[rel]
        im = Image.new('RGB', (w, h), C_BG)
        def _m1ad(d, s, top=is_top, w=w, h=h):
            x0, x1 = 4 * s, (w - 4) * s
            if top:
                # Chamfered upper horizon bracket framing the main reading
                poly = [(x0 + 18 * s, 5 * s), (x1 - 18 * s, 5 * s), (x1, 23 * s), (x1 - 12 * s, 23 * s),
                        (x1 - 24 * s, 11 * s), (x0 + 24 * s, 11 * s), (x0 + 12 * s, 23 * s), (x0, 23 * s)]
                d.polygon(poly, fill=C_CYAN_BG)
                d.line(poly + [poly[0]], fill=C_CYAN_MID, width=int(1.4 * s))
                d.line([(x0 + 38 * s, 11 * s), (x1 - 38 * s, 11 * s)], fill=C_CYAN, width=int(2.0 * s))
            else:
                poly = [(x0, 9 * s), (x0 + 12 * s, 9 * s), (x0 + 24 * s, 21 * s), (x1 - 24 * s, 21 * s),
                        (x1 - 12 * s, 9 * s), (x1, 9 * s), (x1 - 18 * s, 27 * s), (x0 + 18 * s, 27 * s)]
                d.polygon(poly, fill=C_CYAN_BG)
                d.line(poly + [poly[0]], fill=C_CYAN_MID, width=int(1.4 * s))
                d.line([(x0 + 38 * s, 21 * s), (x1 - 38 * s, 21 * s)], fill=C_CYAN, width=int(2.0 * s))
        draw_ss(im, _m1ad)
        enforce_black_border(im, 1)
        save_asset(rel, im)

    # 6. motif2/mode3_value.jpg (321x34 at (0,207)) — Bottom Monitor threshold readout frame
    w, h = MANIFEST['motif2/mode3_value.jpg']
    im = Image.new('RGB', (w, h), C_BG)
    def _m3val(d, s):
        # Chamfered center trapezoidal key dividing left Min and right Max readouts
        c0, c1 = 104 * s, 217 * s
        poly = [(c0, 2 * s), (c1, 2 * s), (c1 - 14 * s, 24 * s), (c0 + 14 * s, 24 * s)]
        d.polygon(poly, fill=C_CYAN_DEEP)
        d.line([(4 * s, 2 * s), (c0, 2 * s), (c0 + 14 * s, 24 * s), (c1 - 14 * s, 24 * s), (c1, 2 * s), ((w - 4) * s, 2 * s)],
               fill=C_CYAN_MID, width=int(1.6 * s))
        d.line([(4 * s, 28 * s), ((w - 4) * s, 28 * s)], fill=C_BORDER_SUB, width=int(1.2 * s))
        d.line([(c0 + 20 * s, 24 * s), (c1 - 20 * s, 24 * s)], fill=C_CYAN, width=int(2.0 * s))
    draw_ss(im, _m3val)
    save_asset('motif2/mode3_value.jpg', im)

# ---------------------------------------------------------------------------
# 9. HISTORY/ — Record-Mode List Function Badges (20 files)
# ---------------------------------------------------------------------------
def render_history():
    # Readability revision: >=14px tall bold mode symbols in primary #F7F7F7 (+ cyan accent)
    # Inter-Bold 19 has exact 14px cap height (y=1..14 inside H=16, keeping 1px black border!)
    f_qty    = font_inter('Bold', 19)
    f_temp   = font_inter('Bold', 18)   # °C / °F exact 14px tall at baseline y=15
    f_slash  = font_inter('Bold', 15)

    # International 76x16 icons (keep clean >=1px black border everywhere — stock_b=1..2 on most!)
    def save_hist_qty(rel, qty, coupling):
        w, h = MANIFEST[rel]
        im = Image.new('RGB', (w, h), C_BG)
        d = ImageDraw.Draw(im)
        if len(qty) == 2:  # 'mA' (30px wide) + 4px gap + 19px symbol = 53px centered in 76
            d.text((11, 15), qty, fill=C_TEXT_PRIMARY, font=f_qty, anchor='ls')
            sx, sw = 45, 19
        else:              # 'V'/'A' (14px wide) + 4px gap + 20px symbol = 38px centered in 76
            d.text((19, 15), qty, fill=C_TEXT_PRIMARY, font=f_qty, anchor='ls')
            sx, sw = 37, 20
        if coupling == 'dc':
            draw_ss(im, lambda dr, s: draw_dc_symbol(dr, sx, 8.0, C_CYAN, s, width_px=sw, dy_px=3.5, lw_px=2.6))
        else:
            draw_ss(im, lambda dr, s: draw_ac_symbol(dr, sx, 8.0, C_CYAN, s, width_px=sw, amp_px=4.0, lw_px=2.6))
        enforce_black_border(im, 1)
        save_asset(rel, im)

    save_hist_qty('history/_v.jpg',      'V',  'dc')
    save_hist_qty('history/~v.jpg',      'V',  'ac')
    save_hist_qty('history/_a.jpg',      'A',  'dc')
    save_hist_qty('history/~a.jpg',      'A',  'ac')
    save_hist_qty('history/_ma.jpg',     'mA', 'dc')
    save_hist_qty('history/~ma.jpg.jpg', 'mA', 'ac')

    # history/res.jpg -> Ω (14px tall bold)
    w, h = MANIFEST['history/res.jpg']
    im = Image.new('RGB', (w, h), C_BG)
    ImageDraw.Draw(im).text((w // 2, 15), 'Ω', fill=C_TEXT_PRIMARY, font=f_qty, anchor='ms')
    enforce_black_border(im, 1)
    save_asset('history/res.jpg', im)

    # history/cap.jpg -> -||- (14px tall bold plates inside y=1..14)
    w, h = MANIFEST['history/cap.jpg']
    im = Image.new('RGB', (w, h), C_BG)
    draw_ss(im, lambda dr, s: draw_cap_symbol(dr, w / 2, h / 2, C_CYAN, C_TEXT_PRIMARY, s, scale_sym=1.12))
    enforce_black_border(im, 1)
    save_asset('history/cap.jpg', im)

    # history/hz.jpg -> Hz (14px tall bold)
    w, h = MANIFEST['history/hz.jpg']
    im = Image.new('RGB', (w, h), C_BG)
    ImageDraw.Draw(im).text((w // 2, 15), 'Hz', fill=C_TEXT_PRIMARY, font=f_qty, anchor='ms')
    enforce_black_border(im, 1)
    save_asset('history/hz.jpg', im)

    # history/temp.jpg -> °C/°F (14px tall bold)
    w, h = MANIFEST['history/temp.jpg']
    im = Image.new('RGB', (w, h), C_BG)
    d = ImageDraw.Draw(im)
    d.text((22, 15), '°C', fill=C_TEXT_PRIMARY, font=f_temp,  anchor='ms')
    d.text((38, 13), '/',  fill=C_CYAN,         font=f_slash, anchor='ms')
    d.text((54, 15), '°F', fill=C_TEXT_PRIMARY, font=f_temp,  anchor='ms')
    enforce_black_border(im, 1)
    save_asset('history/temp.jpg', im)

    # history/ol.jpg -> diode + continuity (14px tall bold inside y=1..14)
    w, h = MANIFEST['history/ol.jpg']
    im = Image.new('RGB', (w, h), C_BG)
    def _hist_diode(d, s):
        cx, cy = w / 2, h / 2
        lw = max(2, int(2.2 * s))
        dx = (cx - 10) * s
        cy_s = cy * s
        d.rounded_rectangle([dx - 11 * s, cy_s - lw // 2, dx + 10 * s, cy_s + lw // 2], radius=s, fill=C_TEXT_PRIMARY)
        tri_l, tri_r, tri_h = dx - 6.0 * s, dx + 5.0 * s, 6.2 * s
        d.polygon([(tri_l, cy_s - tri_h), (tri_l, cy_s + tri_h), (tri_r, cy_s)], fill=C_TEXT_PRIMARY)
        d.rounded_rectangle([tri_r - lw // 2, cy_s - tri_h, tri_r + lw // 2, cy_s + tri_h], radius=max(1, s // 2), fill=C_TEXT_PRIMARY)
        wx = (cx + 7) * s
        dot_r = 1.7 * s
        d.ellipse([wx - dot_r, cy_s - dot_r, wx + dot_r, cy_s + dot_r], fill=C_CYAN)
        for rad in (4.2, 7.6, 11.0):
            r = rad * s
            d.arc([wx - r, cy_s - r, wx + r, cy_s + r], start=-42, end=42, fill=C_CYAN, width=max(2, int(1.9 * s)))
    draw_ss(im, _hist_diode)
    enforce_black_border(im, 1)
    save_asset('history/ol.jpg', im)

    # Chinese history labels (*_c) — full 14px Bold CJK where box allows
    hist_cn = {
        'history/_a_c.jpg':   '直流电流',
        'history/_v_c.jpg':   '直流电压',
        'history/~a_c.jpg':   '交流电流',
        'history/~v_c.jpg':   '交流电压',
        'history/cap_c.jpg':  '电容',
        'history/hz_c.jpg':   '频率',
        'history/ol_c.jpg':   '二极管/通断',
        'history/res_c.jpg':  '电阻',
        'history/temp_c.jpg': '温度',
    }
    for rel, label in hist_cn.items():
        w, h = MANIFEST[rel]
        im = Image.new('RGB', (w, h), C_BG)
        d = ImageDraw.Draw(im)
        need_border = (rel == 'history/_a_c.jpg')
        max_w = w - 2 if need_border else w
        max_sz = 13 if need_border else 14
        f_use = fit_font(d, label, 'chinese', max_w, max_sz, min_size=12, weight='Bold')
        cy = (h // 2 - 1) if (h == 16) else (h // 2)
        d.text((w // 2, cy), label, fill=C_TEXT_PRIMARY, font=f_use, anchor='mm')
        if need_border:
            enforce_black_border(im, 1)
        save_asset(rel, im)

# ---------------------------------------------------------------------------
# 10. TIME/ — Low-Battery Shutdown Countdown 1s..10s (10 files, 55x30)
# ---------------------------------------------------------------------------
def render_time():
    f_num = font_inter('Bold', 24, display=True)
    f_s   = font_inter('SemiBold', 14)
    for n in range(1, 11):
        rel = f'time/{n}.jpg'
        w, h = MANIFEST[rel]
        im = Image.new('RGB', (w, h), C_BG)
        d = ImageDraw.Draw(im)
        ns = str(n)
        wn = d.textlength(ns, font=f_num)
        ws = d.textlength('s', font=f_s)
        gap = 2
        x0 = (w - (wn + gap + ws)) / 2
        d.text((x0, 23), ns, fill=C_RED, font=f_num, anchor='ls', features=['tnum'])
        d.text((x0 + wn + gap, 23), 's', fill=C_TEXT_IDLE, font=f_s, anchor='ls')
        enforce_black_border(im, 1)
        save_asset(rel, im)

# ---------------------------------------------------------------------------
# 11. MENU/ — Shared Settings Controls, Threshold Inputs, About & Recharge (39 files)
# ---------------------------------------------------------------------------
def _draw_threshold_row(im, ox, oy, label, unit, selected=False):
    """Draw one complete 169x22 threshold input row inside value1.jpg (matches min/max/right/up_below/unit)."""
    # Left 52x22 cap
    _draw_min_max_cap(im, ox, oy, label, selected=selected)
    # Top & bottom horizontal lines (x=ox+52..ox+160)
    col_b = C_CYAN if selected else C_BORDER_SUB
    d = ImageDraw.Draw(im)
    d.line([(ox + 52, oy), (ox + 160, oy)], fill=col_b, width=1)
    d.line([(ox + 52, oy + 21), (ox + 160, oy + 21)], fill=col_b, width=1)
    # Unit glyph at (ox + 141, oy + 3) -> screen x=131+10+141=282!
    _draw_menu_unit(im, ox + 141, oy + 3, unit, selected=selected)
    # Right 8x22 end-cap at (ox + 160, oy) -> screen x=131+10+160=301!
    _draw_min_max_right(im, ox + 160, oy, selected=selected)

def _draw_min_max_cap(im, ox, oy, label, selected=False):
    """Draw 52x22 left Min/Max label cap at (ox, oy)."""
    tile = Image.new('RGB', (52, 22), C_BG)
    def _cap(d, s):
        fill_c = C_CYAN if selected else C_SURF_2
        out_c  = C_CYAN if selected else C_BORDER_SUB
        # Rounded on left, square on right so it stitches cleanly into horizontal input rails
        d.rounded_rectangle([0, 0, 56 * s, 22 * s - 1], radius=5 * s, fill=fill_c, outline=out_c, width=1 * s)
        d.line([(51.5 * s, 0), (51.5 * s, 22 * s - 1)], fill=out_c, width=1 * s)
    draw_ss(tile, _cap)
    d = ImageDraw.Draw(tile)
    d.text((26, 11), label, fill=C_BG if selected else C_TEXT_IDLE, font=font_inter('SemiBold', 12), anchor='mm')
    im.paste(tile, (ox, oy))

def _draw_min_max_right(im, ox, oy, selected=False):
    """Draw 8x22 right end-cap at (ox, oy)."""
    tile = Image.new('RGB', (8, 22), C_BG)
    col_b = C_CYAN if selected else C_BORDER_SUB
    def _rcap(d, s):
        d.rounded_rectangle([-8 * s, 0, 7.5 * s, 21.5 * s], radius=5 * s, fill=C_BG, outline=col_b, width=1 * s)
    draw_ss(tile, _rcap)
    im.paste(tile, (ox, oy))

def _draw_menu_unit(im, ox, oy, unit, selected=False):
    """Draw 17x18 unit glyph (V, A, °C) at (ox, oy) with 1px black border."""
    tile = Image.new('RGB', (17, 18), C_BG)
    d = ImageDraw.Draw(tile)
    f_u = font_inter('SemiBold', 12 if len(unit) > 1 else 13)
    d.text((8, 9), unit, fill=C_CYAN if selected else C_TEXT_IDLE, font=f_u, anchor='mm')
    enforce_black_border(tile, 1)
    im.paste(tile, (ox, oy))

def render_menu_shared():
    # --- 1. Language & Auto-off & Temp-unit radio tiles ---
    # Readability revision: 16px SemiBold (min 14px) with scaled-up radio dots (r_outer=7.2)
    radio_tiles = [
        ('menu/chinese',    '简体',      'chinese',    16, (False, True)),
        ('menu/english',    'English',   'english',    16, (False, True)),
        ('menu/german',     'Deutsch',   'german',     16, (False, True)),
        ('menu/japanese',   '日本語',    'japanese',   16, (True,)),
        ('menu/portuguese', 'Português', 'portuguese', 16, (True,)),
        ('menu/russian',    'Русский',   'russian',    16, (True,)),
        ('menu/5min',       '5 min',     'english',    16, (False, True)),
        ('menu/15min',      '15 min',    'english',    16, (False, True)),
        ('menu/30min',      '30 min',    'english',    16, (False, True)),
        ('menu/lighting_c', '°C',        'english',    16, (False, True)),
        ('menu/lighting_f', '°F',        'english',    16, (False, True)),
    ]
    for stem, label, lang, sz, states in radio_tiles:
        for sel in states:
            suffix = '_.jpg' if sel else '.jpg'
            rel = stem + suffix
            w, h = MANIFEST[rel]
            im = Image.new('RGB', (w, h), C_BG)
            draw_ss(im, lambda dr, s, sel=sel, h=h: draw_radio_dot(dr, 8.5, h / 2, sel, s, r_outer=7.2))
            d = ImageDraw.Draw(im)
            f_lbl = fit_font(d, label, lang, w - 21, sz, min_size=14, weight='SemiBold')
            col = C_CYAN if sel else C_TEXT_IDLE
            cy = (h // 2 - 1) if lang in ('chinese', 'japanese') else (h // 2)
            d.text((20, cy), label, fill=col, font=f_lbl, anchor='lm')
            save_asset(rel, im)

    # --- 2. Brightness sliders: lighting1 (100%), lighting2 (65%), lighting3 (30%) ---
    # Verified from reference/menu/lighting1..3.jpg: 1=High(100%), 2=Med(65%), 3=Low(30%)!
    for idx, frac in ((1, 1.00), (2, 0.65), (3, 0.30)):
        for sel, suffix in ((False, '.jpg'), (True, '_.jpg')):
            rel = f'menu/lighting{idx}{suffix}'
            w, h = MANIFEST[rel]
            im = Image.new('RGB', (w, h), C_BG)
            def _slider(d, s, frac=frac, sel=sel, w=w, h=h):
                icon_col = C_CYAN if sel else C_TEXT_IDLE
                draw_sun_icon(d, 10.5, h / 2, icon_col, s)
                tx0, ty0, tx1, ty1 = 26 * s, 6 * s, (w - 3) * s, (h - 6) * s
                track_bg = C_CYAN_BG if sel else C_SURF_2
                track_out = C_CYAN if sel else C_BORDER_SUB
                d.rounded_rectangle([tx0, ty0, tx1, ty1], radius=6 * s, fill=track_bg, outline=track_out, width=int(1.2 * s))
                # Fill bar inside track
                pad = 2.2 * s
                max_fw = (tx1 - pad) - (tx0 + pad)
                fw = max(8 * s, max_fw * frac)
                fill_c = C_CYAN if sel else C_TEXT_IDLE
                d.rounded_rectangle([tx0 + pad, ty0 + pad, tx0 + pad + fw, ty1 - pad], radius=4 * s, fill=fill_c)
            draw_ss(im, _slider)
            save_asset(rel, im)

    # --- 3. Threshold input pieces (min/max, right cap, top/bottom rails, v/a/c, value1.jpg) ---
    for stem, lbl in (('menu/min', 'Min'), ('menu/max', 'Max')):
        for sel, suffix in ((False, '.jpg'), (True, '_.jpg')):
            rel = stem + suffix
            im = Image.new('RGB', MANIFEST[rel], C_BG)
            _draw_min_max_cap(im, 0, 0, lbl, selected=sel)
            save_asset(rel, im)

    for sel, rel in ((False, 'menu/max_min_right.jpg'), (True, 'menu/max_min_right_.jpg')):
        im = Image.new('RGB', MANIFEST[rel], C_BG)
        _draw_min_max_right(im, 0, 0, selected=sel)
        save_asset(rel, im)

    save_asset('menu/max_min_up_below.jpg',  Image.new('RGB', MANIFEST['menu/max_min_up_below.jpg'],  C_BORDER_SUB))
    save_asset('menu/max_min_up_below_.jpg', Image.new('RGB', MANIFEST['menu/max_min_up_below_.jpg'], C_CYAN))

    for stem, unit in (('menu/v', 'V'), ('menu/a', 'A'), ('menu/c', '°C')):
        for sel, suffix in ((False, '.jpg'), (True, '_.jpg')):
            rel = stem + suffix
            im = Image.new('RGB', MANIFEST[rel], C_BG)
            _draw_menu_unit(im, 0, 0, unit, selected=sel)
            save_asset(rel, im)

    # menu/value1.jpg (189x240 at (131, 0)) — 6 idle threshold input rows at exact stock Y positions!
    im = Image.new('RGB', MANIFEST['menu/value1.jpg'], C_BG)
    for y_row, lbl, unit in [
        (27,  'Min', 'V'),  (54,  'Max', 'V'),
        (104, 'Min', 'A'),  (132, 'Max', 'A'),
        (182, 'Min', '°C'), (210, 'Max', '°C'),
    ]:
        _draw_threshold_row(im, 10, y_row, lbl, unit, selected=False)
    enforce_black_border(im, 1)
    save_asset('menu/value1.jpg', im)

    # --- 4. menu/about.jpg (189x76 at (131, 50)) — Brand-neutral modern DMT-99 About card ---
    w, h = MANIFEST['menu/about.jpg']
    im = Image.new('RGB', (w, h), C_BG)
    def _about_card(d, s):
        d.rounded_rectangle([8 * s, 4 * s, (w - 8) * s, (h - 4) * s], radius=8 * s,
                            fill=C_SURF_1, outline=C_BORDER_SUB, width=int(1.2 * s))
        d.rounded_rectangle([54 * s, 43 * s, (w - 54) * s, 45 * s], radius=1 * s, fill=C_CYAN)
    draw_ss(im, _about_card)
    d = ImageDraw.Draw(im)
    f_t = font_inter('Bold', 24, display=True)
    wd, wh, w9 = d.textlength('DMT', font=f_t), d.textlength('-', font=f_t), d.textlength('99', font=f_t)
    xs = (w - (wd + wh + w9)) / 2
    d.text((xs, 34), 'DMT', fill=C_TEXT_READING, font=f_t, anchor='ls')
    d.text((xs + wd, 34), '-', fill=C_CYAN, font=f_t, anchor='ls')
    d.text((xs + wd + wh, 34), '99', fill=C_TEXT_READING, font=f_t, anchor='ls')
    d.text((w // 2, 57), 'TRUE RMS · 9999 COUNTS', fill=C_TEXT_IDLE, font=font_inter('SemiBold', 9), anchor='mm')
    save_asset('menu/about.jpg', im)

    # --- 5. menu/recharge.jpg (75x196 at (123, 22)) — Top warning triangle + bottom green plug ---
    w, h = MANIFEST['menu/recharge.jpg']
    im = Image.new('RGB', (w, h), C_BG)
    def _recharge_icons(d, s):
        cx = w / 2
        draw_warning_triangle(d, cx, 33, 25, C_RED, C_RED_DK, C_RED, s)
        py_c = 164
        d.ellipse([(cx - 26) * s, (py_c - 26) * s, (cx + 26) * s, (py_c + 26) * s],
                  fill=C_GREEN_DK, outline=C_GREEN, width=int(2 * s))
        pw = 3.2 * s
        d.rounded_rectangle([(cx - 7.5) * s, (py_c - 15) * s, (cx - 7.5) * s + pw, (py_c - 5) * s], radius=1.2 * s, fill=C_GREEN)
        d.rounded_rectangle([(cx + 4.3) * s, (py_c - 15) * s, (cx + 4.3) * s + pw, (py_c - 5) * s], radius=1.2 * s, fill=C_GREEN)
        d.rounded_rectangle([(cx - 12) * s, (py_c - 6) * s, (cx + 12) * s, (py_c + 7) * s], radius=4 * s, fill=C_GREEN)
        d.rounded_rectangle([(cx - 5) * s, (py_c + 6) * s, (cx + 5) * s, (py_c + 12) * s], radius=2 * s, fill=C_GREEN)
        d.rounded_rectangle([(cx - 2) * s, (py_c + 11) * s, (cx + 2) * s, (py_c + 18) * s], radius=1.5 * s, fill=C_GREEN)
    draw_ss(im, _recharge_icons)
    save_asset('menu/recharge.jpg', im)

# ---------------------------------------------------------------------------
# 12. LOCALIZED MENUS — English, German, Chinese, Japanese, Portuguese, Russian (145 files)
# ---------------------------------------------------------------------------
LOCALE = {
    'english': {
        'sidebar': ['Mode', 'Thresholds', 'History', 'Settings', 'Reset', 'About'],
        'modes':   ['Regular', 'Recording', 'Monitor'],
        'hist':    ('Mode', 'Measured'),
        'm3val':   'Threshold',
        'heads': {
            'lan':      'Language',
            'light':    'Brightness',
            'poweroff': 'Auto shutdown',
            'tem_unit': 'Temperature unit',
            'voltage':  'Voltage',
            'electric': 'Current',
            'tep':      'Temperature',
        },
        'close': {
            'layout': 'en',
            'title':  'Low battery!',
            'l1':     'Device will power off',
            'l2':     'automatically in',
        },
        'recharge': (
            'Do not measure while charging.',
            'Unplug the charger before use.',
        ),
        'recover': {
            'title':  'Notice',
            'l1':     'Reset all settings',
            'l2':     'to defaults?',
            'reset':  'Reset',
            'return': 'Return',
        },
    },
    'german': {
        # Fixes stock German bugs: swapped lan/light, swapped mode1/mode3, untranslated poweroff
        'sidebar': ['Modus', 'Grenzwerte', 'Verlauf', 'System', 'Reset', 'Info'],
        'modes':   ['Normal', 'Aufnahme', 'Monitor'],
        'hist':    ('Modus', 'Messwert'),
        'm3val':   'Grenzwert',
        'heads': {
            'lan':      'Sprache',
            'light':    'Helligkeit',
            'poweroff': 'Auto-Abschaltung',
            'tem_unit': 'Temperatureinheit',
            'voltage':  'Spannung',
            'electric': 'Strom',
            'tep':      'Temperatur',
        },
        'close': {
            'layout': 'de',  # Countdown slot at y=45..76 between l1 and l2
            'title':  'Batterie schwach!',
            'l1':     'Schaltet sich nach',
            'l2':     'automatisch ab!',
        },
        'recharge': (
            'Nicht beim Laden messen.',
            'Ladegerät vor Gebrauch trennen.',
        ),
        'recover': {
            'title':  'Hinweis',
            'l1':     'Alle Einstellungen',
            'l2':     'zurücksetzen?',
            'reset':  'Zurücksetzen',
            'return': 'Zurück',
        },
    },
    'chinese': {
        # Note: manifest.json has 10 panels for menu/chinese/
        'm3val': '阈值',
        'heads': {
            'lan':      '语言',
            'light':    '亮度',
            'poweroff': '自动关机',
            'tem_unit': '温度单位',
        },
        'close': {
            'layout': 'cn',  # Countdown slot at y=28..67 above l1
            'title':  '电量低！',
            'l1':     '后将自动关机',
            'l2':     '',
        },
        'recharge': (
            '请勿边充电边测量',
            '使用前请拔掉充电器',
        ),
        'recover': {
            'title':  '注意',
            'l1':     '将恢复所有设置',
            'l2':     '为出厂默认值',
            'reset':  '恢复出厂设置',
            'return': '返回',
        },
    },
    'japanese': {
        'sidebar': ['モード', 'しきい値', '履歴', 'システム設定', '初期化', '製品情報'],
        'modes':   ['通常測定', '記録', 'モニター'],
        'hist':    ('モード', '測定値'),
        'm3val':   'しきい値',
        'heads': {
            'lan':      '言語',
            'light':    '明るさ',
            'poweroff': '自動電源オフ',
            'tem_unit': '温度単位',
            'voltage':  '電圧',
            'electric': '電流',
            'tep':      '温度',
        },
        'close': {
            'layout': 'en',  # Mirrors english/close.jpg slot at y=60..92
            'title':  '電池残量低下',
            'l1':     '自動的に電源が切れます',
            'l2':     '残り時間',
        },
        'recharge': (
            '充電中は測定しないでください',
            '使用前に充電器を外してください',
        ),
        'recover': {
            'title':  '確認',
            'l1':     'すべての設定を',
            'l2':     '初期化しますか？',
            'reset':  '初期化',
            'return': '戻る',
        },
    },
    'portuguese': {
        'sidebar': ['Modo', 'Limites', 'Histórico', 'Sistema', 'Redefinir', 'Sobre'],
        'modes':   ['Normal', 'Registro', 'Monitor'],
        'hist':    ('Modo', 'Medição'),
        'm3val':   'Limite',
        'heads': {
            'lan':      'Idioma',
            'light':    'Brilho',
            'poweroff': 'Desligamento auto',
            'tem_unit': 'Unidade de temp.',
            'voltage':  'Tensão',
            'electric': 'Corrente',
            'tep':      'Temperatura',
        },
        'close': {
            'layout': 'en',
            'title':  'Bateria fraca!',
            'l1':     'Desligamento',
            'l2':     'automático em',
        },
        'recharge': (
            'Não meça durante o carregamento.',
            'Retire o carregador antes de usar.',
        ),
        'recover': {
            'title':  'Aviso',
            'l1':     'Redefinir todas as',
            'l2':     'configurações?',
            'reset':  'Redefinir',
            'return': 'Voltar',
        },
    },
    'russian': {
        'sidebar': ['Режим', 'Пороги', 'Журнал', 'Система', 'Сброс', 'О приборе'],
        'modes':   ['Обычный', 'Запись', 'Монитор'],
        'hist':    ('Режим', 'Значение'),
        'm3val':   'Порог',
        'heads': {
            'lan':      'Язык',
            'light':    'Яркость',
            'poweroff': 'Автовыключение',
            'tem_unit': 'Единицы темп.',
            'voltage':  'Напряжение',
            'electric': 'Ток',
            'tep':      'Температура',
        },
        'close': {
            'layout': 'en',
            'title':  'Низкий заряд!',
            'l1':     'Автоотключение',
            'l2':     'через',
        },
        'recharge': (
            'Не измеряйте при зарядке.',
            'Отключите зарядное устройство.',
        ),
        'recover': {
            'title':  'Внимание',
            'l1':     'Сбросить все',
            'l2':     'настройки?',
            'reset':  'Сбросить',
            'return': 'Назад',
        },
    },
}

def _draw_recover_buttons_loc(im, ox, oy, selected, lang, lbl_reset, lbl_return):
    bw, bh = 162, 29
    x0 = ox + 2
    y_reset = oy + 1
    y_ret   = oy + 41

    def _pills(d, s):
        if selected == 'reset':
            d.rounded_rectangle([x0 * s, y_reset * s, (x0 + bw) * s, (y_reset + bh) * s], radius=8 * s, fill=C_AMBER)
        else:
            d.rounded_rectangle([x0 * s, y_reset * s, (x0 + bw) * s, (y_reset + bh) * s], radius=8 * s,
                                fill=C_SURF_2, outline=C_BORDER_SUB, width=1 * s)
        if selected == 'return':
            d.rounded_rectangle([x0 * s, y_ret * s, (x0 + bw) * s, (y_ret + bh) * s], radius=8 * s, fill=C_CYAN)
        else:
            d.rounded_rectangle([x0 * s, y_ret * s, (x0 + bw) * s, (y_ret + bh) * s], radius=8 * s,
                                fill=C_SURF_2, outline=C_BORDER_SUB, width=1 * s)

    draw_ss(im, _pills)
    d = ImageDraw.Draw(im)
    cx = x0 + bw // 2
    f_r = fit_font(d, lbl_reset,  lang, bw - 14, 15, min_size=13, weight='SemiBold')
    f_b = fit_font(d, lbl_return, lang, bw - 14, 15, min_size=13, weight='SemiBold')
    d.text((cx, y_reset + bh // 2), lbl_reset,  fill=C_BG if selected == 'reset'  else C_TEXT_PRIMARY, font=f_r, anchor='mm')
    d.text((cx, y_ret   + bh // 2), lbl_return, fill=C_BG if selected == 'return' else C_TEXT_PRIMARY, font=f_b, anchor='mm')

def render_localized_menus():
    tab_keys = ['mode', 'value', 'history', 'install', 'recover', 'message']

    for lang, cfg in LOCALE.items():
        prefix = f'menu/{lang}/'

        # --- 1. Sidebar (mode_set.jpg) + 6 active tab overlays (if present in manifest) ---
        if (prefix + 'mode_set.jpg') in MANIFEST:
            w, h = MANIFEST[prefix + 'mode_set.jpg']
            im = Image.new('RGB', (w, h), C_BG)
            d = ImageDraw.Draw(im)
            d.line([(w - 1, 0), (w - 1, h - 1)], fill=C_BORDER_SUB, width=1)
            for idx, label in enumerate(cfg['sidebar']):
                y_top = idx * 40
                if idx > 0:
                    d.line([(10, y_top), (w - 10, y_top)], fill=C_SURF_2, width=1)
                cy = y_top + 20
                # Phase 2 review fix: brighter C_TEXT_IDLE, SemiBold, max 1-line size (15px)
                f_row = fit_font(d, label, lang, w - 26, 15, min_size=12, weight='SemiBold')
                d.text((14, cy), label, fill=C_TEXT_IDLE, font=f_row, anchor='lm')
            save_asset(prefix + 'mode_set.jpg', im)

            for idx, key in enumerate(tab_keys):
                rel = prefix + f'{key}.jpg'
                w, h = MANIFEST[rel]
                label = cfg['sidebar'][idx]
                im = Image.new('RGB', (w, h), C_BG)
                def _tab(d_ss, s, w=w, h=h):
                    d_ss.rounded_rectangle([4 * s, 4 * s, (w - 6) * s, (h - 5) * s], radius=6 * s,
                                           fill=C_CYAN_BG, outline=C_CYAN_DK, width=1 * s)
                    d_ss.rounded_rectangle([4 * s, 9 * s, 7.5 * s, (h - 10) * s], radius=1.5 * s, fill=C_CYAN)
                draw_ss(im, _tab)
                d = ImageDraw.Draw(im)
                d.line([(w - 1, 0), (w - 1, h - 1)], fill=C_BORDER_SUB, width=1)
                f_tab = fit_font(d, label, lang, w - 26, 15, min_size=12, weight='SemiBold')
                d.text((14, h // 2), label, fill=C_TEXT_PRIMARY, font=f_tab, anchor='lm')
                save_asset(rel, im)

        # --- 2. Mode selection radios (mode1..3 & mode1_..3_, 137x34) ---
        if (prefix + 'mode1.jpg') in MANIFEST:
            for idx, label in enumerate(cfg['modes'], start=1):
                for sel, suffix in ((False, '.jpg'), (True, '_.jpg')):
                    rel = prefix + f'mode{idx}{suffix}'
                    w, h = MANIFEST[rel]
                    im = Image.new('RGB', (w, h), C_BG)
                    def _radio_card(d_ss, s, sel=sel, w=w, h=h):
                        if sel:
                            d_ss.rounded_rectangle([2 * s, 2 * s, (w - 2) * s, (h - 2) * s], radius=7 * s,
                                                   fill=C_CYAN_BG, outline=C_CYAN, width=int(1.4 * s))
                        else:
                            d_ss.rounded_rectangle([2 * s, 2 * s, (w - 2) * s, (h - 2) * s], radius=7 * s,
                                                   fill=C_SURF_1, outline=C_BORDER_SUB, width=1 * s)
                        draw_radio_dot(d_ss, 18, h / 2, sel, s, r_outer=7.5)
                    draw_ss(im, _radio_card)
                    d = ImageDraw.Draw(im)
                    f_m = fit_font(d, label, lang, w - 40, 16, min_size=14, weight='SemiBold')
                    d.text((33, h // 2), label, fill=C_TEXT_PRIMARY if sel else C_TEXT_IDLE, font=f_m, anchor='lm')
                    enforce_black_border(im, 1)
                    save_asset(rel, im)

        # --- 3. History table column header (history_.jpg, 189x20) ---
        if (prefix + 'history_.jpg') in MANIFEST:
            rel = prefix + 'history_.jpg'
            w, h = MANIFEST[rel]
            im = Image.new('RGB', (w, h), C_BG)
            d = ImageDraw.Draw(im)
            c1, c2 = cfg['hist']
            max_hsz = 14 if lang == 'japanese' else 15
            f1 = fit_font(d, c1, lang, 76, max_hsz, min_size=13, weight='SemiBold')
            f2 = fit_font(d, c2, lang, 88, max_hsz, min_size=13, weight='SemiBold')
            d.text((14, 8), c1, fill=C_CYAN, font=f1, anchor='lm')
            d.text((94, 8), c2, fill=C_CYAN, font=f2, anchor='lm')
            d.line([(6, h - 2), (w - 7, h - 2)], fill=C_BORDER_SUB, width=1)
            enforce_black_border(im, 1)
            save_asset(rel, im)

        # --- 4. Section headings (171x20: lan, light, poweroff, tem_unit, voltage, electric, tep) ---
        for key, text in cfg['heads'].items():
            rel = prefix + f'{key}.jpg'
            if rel not in MANIFEST:
                continue
            w, h = MANIFEST[rel]
            im = Image.new('RGB', (w, h), C_BG)
            draw_ss(im, lambda dr, s, h=h: dr.rounded_rectangle([3 * s, 3 * s, 5.5 * s, (h - 3) * s], radius=1 * s, fill=C_CYAN))
            d = ImageDraw.Draw(im)
            max_ssz = 15 if lang in ('chinese', 'japanese') else 16
            f_h = fit_font(d, text, lang, w - 15, max_ssz, min_size=13, weight='SemiBold')
            cy = (h // 2 - 1) if lang in ('chinese', 'japanese') else (h // 2)
            d.text((11, cy), text, fill=C_TEXT_PRIMARY, font=f_h, anchor='lm')
            enforce_black_border(im, 1)
            save_asset(rel, im)

        # --- 5. Monitor threshold banner (mode3_value.jpg, 300x30 or 302x30) — Theme 2 chamfered style ---
        rel = prefix + 'mode3_value.jpg'
        if rel in MANIFEST:
            w, h = MANIFEST[rel]
            im = Image.new('RGB', (w, h), C_BG)
            def _m3banner(d_ss, s, w=w, h=h):
                draw_chamfer_rect(d_ss, 2 * s, 2 * s, (w - 2) * s, (h - 2) * s, 7 * s,
                                  fill=C_SURF_1, outline=C_CYAN_MID, width=int(1.5 * s))
                # Sleek left & right cyan corner bars
                d_ss.rectangle([14 * s, 2 * s, 44 * s, 4 * s], fill=C_CYAN)
                d_ss.rectangle([(w - 44) * s, 2 * s, (w - 14) * s, 4 * s], fill=C_CYAN)
            draw_ss(im, _m3banner)
            d = ImageDraw.Draw(im)
            lbl = cfg['m3val']
            f_b = fit_font(d, lbl, lang, w - 40, 15, min_size=12, weight='SemiBold')
            d.text((w // 2, h // 2), lbl, fill=C_TEXT_PRIMARY, font=f_b, anchor='mm')
            save_asset(rel, im)

        # --- 6. Low-battery shutdown modal (close.jpg, 239x113) ---
        rel = prefix + 'close.jpg'
        if rel in MANIFEST:
            w, h = MANIFEST[rel]
            im = Image.new('RGB', (w, h), C_BG)
            cc = cfg['close']
            layout = cc['layout']
            slot_y = {'en': (60, 92), 'de': (45, 76), 'cn': (30, 66)}[layout]

            # Measure title to center warning icon + title cleanly
            d_tmp = ImageDraw.Draw(im)
            f_title = fit_font(d_tmp, cc['title'], lang, w - 44, 15, min_size=13, weight='Bold')
            tw = d_tmp.textlength(cc['title'], font=f_title)
            icon_gap = 18
            group_x0 = (w - (icon_gap + tw)) / 2

            def _close_card(d_ss, s):
                x0, y0, x1, y1 = 1 * s, 1 * s, (w - 2) * s, (h - 2) * s
                d_ss.rounded_rectangle([x0, y0, x1, y1], radius=8 * s, fill=C_SURF_1, outline=C_RED, width=2 * s)
                d_ss.rounded_rectangle([3 * s, 3 * s, (w - 4) * s, 25 * s], radius=6 * s, fill=C_RED_DK)
                d_ss.rectangle([3 * s, 16 * s, (w - 4) * s, 25 * s], fill=C_RED_DK)
                draw_warning_triangle(d_ss, group_x0 + 6, 14.5, 6.2, C_RED, None, C_RED, s)
                # Pure-black recessed countdown slot where firmware blits time/1..10.jpg (55x30)
                d_ss.rounded_rectangle([82 * s, slot_y[0] * s, 157 * s, slot_y[1] * s], radius=6 * s,
                                       fill=C_BG, outline=C_SURF_2, width=1 * s)
                # Ensure inner 60x32 core is strictly #000000
                d_ss.rectangle([86 * s, (slot_y[0] + 1) * s, 153 * s, (slot_y[1] - 1) * s], fill=C_BG)
                draw_battery_icon(d_ss, 105, 96, 28, 10, C_TEXT_SEC, C_RED, 0.14, s)

            draw_ss(im, _close_card)
            d = ImageDraw.Draw(im)
            d.text((group_x0 + icon_gap, 14), cc['title'], fill=C_RED, font=f_title, anchor='lm')
            if layout == 'en':
                body_sz = 13 if lang == 'japanese' else 14
                f1 = fit_font(d, cc['l1'], lang, w - 18, body_sz, min_size=13, weight='SemiBold')
                f2 = fit_font(d, cc['l2'], lang, w - 18, body_sz, min_size=13, weight='SemiBold')
                d.text((w // 2, 34), cc['l1'], fill=C_TEXT_PRIMARY, font=f1, anchor='mm')
                d.text((w // 2, 50), cc['l2'], fill=C_TEXT_PRIMARY, font=f2, anchor='mm')
            elif layout == 'de':
                f1 = fit_font(d, cc['l1'], lang, w - 18, 14, min_size=13, weight='SemiBold')
                f2 = fit_font(d, cc['l2'], lang, w - 18, 14, min_size=13, weight='SemiBold')
                d.text((w // 2, 35), cc['l1'], fill=C_TEXT_PRIMARY, font=f1, anchor='mm')
                d.text((w // 2, 85), cc['l2'], fill=C_TEXT_PRIMARY, font=f2, anchor='mm')
            elif layout == 'cn':
                f1 = fit_font(d, cc['l1'], lang, w - 18, 15, min_size=13, weight='Bold')
                d.text((w // 2, 81), cc['l1'], fill=C_TEXT_PRIMARY, font=f1, anchor='mm')
            save_asset(rel, im)

        # --- 7. Charging safety banner (recharge1.jpg, 320x66) ---
        rel = prefix + 'recharge1.jpg'
        if rel in MANIFEST:
            w, h = MANIFEST[rel]
            im = Image.new('RGB', (w, h), C_BG)
            def _banner(d_ss, s, w=w, h=h):
                d_ss.rounded_rectangle([12 * s, 5 * s, (w - 12) * s, (h - 5) * s], radius=8 * s,
                                       fill=C_SURF_1, outline=C_RED, width=int(1.8 * s))
            draw_ss(im, _banner)
            d = ImageDraw.Draw(im)
            r1, r2 = cfg['recharge']
            f1 = fit_font(d, r1, lang, w - 40, 15, min_size=13, weight='SemiBold')
            f2 = fit_font(d, r2, lang, w - 40, 15, min_size=13, weight='SemiBold')
            d.text((w // 2, 22), r1, fill=C_RED,          font=f1, anchor='mm')
            d.text((w // 2, 44), r2, fill=C_TEXT_PRIMARY, font=f2, anchor='mm')
            enforce_black_border(im, 2)
            save_asset(rel, im)

        # --- 8. Factory reset confirmation (recover1.jpg, recover1_1.jpg, recover1_2.jpg) ---
        rel = prefix + 'recover1.jpg'
        if rel in MANIFEST:
            rc = cfg['recover']
            w, h = MANIFEST[rel]
            im = Image.new('RGB', (w, h), C_BG)
            d_tmp = ImageDraw.Draw(im)
            f_rt = fit_font(d_tmp, rc['title'], lang, 126, 16, min_size=14, weight='Bold')
            tw = d_tmp.textlength(rc['title'], font=f_rt)
            icon_gap = 18
            gx0 = (w - (icon_gap + tw)) / 2

            def _notice_card(d_ss, s):
                x0, y0, x1, y1 = 12 * s, 20 * s, 177 * s, 128 * s
                d_ss.rounded_rectangle([x0, y0, x1, y1], radius=8 * s, fill=C_SURF_1, outline=C_AMBER, width=int(1.5 * s))
                d_ss.rounded_rectangle([x0 + 2 * s, y0 + 2 * s, x1 - 2 * s, y0 + 30 * s], radius=6 * s, fill=C_AMBER_DK)
                d_ss.rectangle([x0 + 2 * s, y0 + 20 * s, x1 - 2 * s, y0 + 30 * s], fill=C_AMBER_DK)
                draw_warning_triangle(d_ss, gx0 + 6, 36.5, 7.2, C_AMBER, None, C_AMBER, s)

            draw_ss(im, _notice_card)
            d = ImageDraw.Draw(im)
            d.text((gx0 + icon_gap, 36), rc['title'], fill=C_AMBER, font=f_rt, anchor='lm')
            f1 = fit_font(d, rc['l1'], lang, 154, 15, min_size=13, weight='SemiBold')
            f2 = fit_font(d, rc['l2'], lang, 154, 15, min_size=13, weight='SemiBold')
            d.text((w // 2, 74), rc['l1'], fill=C_TEXT_PRIMARY, font=f1, anchor='mm')
            d.text((w // 2, 99), rc['l2'], fill=C_TEXT_PRIMARY, font=f2, anchor='mm')
            _draw_recover_buttons_loc(im, 12, 147, None, lang, rc['reset'], rc['return'])
            enforce_black_border(im, 1)
            save_asset(rel, im)

            for r_sub, sel in ((prefix + 'recover1_1.jpg', 'return'), (prefix + 'recover1_2.jpg', 'reset')):
                im_b = Image.new('RGB', MANIFEST[r_sub], C_BG)
                _draw_recover_buttons_loc(im_b, 0, 0, sel, lang, rc['reset'], rc['return'])
                save_asset(r_sub, im_b)

# ---------------------------------------------------------------------------
# 13. ON.JPG & ON1.JPG — Brand-Clean DMT-99 Boot Splash (2 files, 320x240)
# ---------------------------------------------------------------------------
def render_boot_splash():
    w, h = MANIFEST['on.jpg']
    bg_path = os.path.join(ART_DIR, 'boot_bg.jpg')
    if os.path.exists(bg_path):
        bg = Image.open(bg_path).convert('RGB').resize((w, h), Image.Resampling.LANCZOS)
        px = bg.load()
        for y in range(h):
            for x in range(w):
                r, g, b = px[x, y]
                if r <= 10 and g <= 10 and b <= 10:
                    px[x, y] = (0, 0, 0)
        im = bg
    else:
        im = Image.new('RGB', (w, h), C_BG)

    draw_ss(im, lambda dr, s: dr.rounded_rectangle([118 * s, 96 * s, 202 * s, 98.5 * s], radius=1.2 * s, fill=C_CYAN))
    d = ImageDraw.Draw(im)
    f_title = font_inter('Bold', 38, display=True)
    f_sub   = font_inter('SemiBold', 10)

    w_dmt  = d.textlength('DMT', font=f_title)
    w_dash = d.textlength('-',   font=f_title)
    w_99   = d.textlength('99',  font=f_title)
    x_start = (w - (w_dmt + w_dash + w_99)) / 2
    y_title = 78
    d.text((x_start, y_title), 'DMT', fill=C_TEXT_READING, font=f_title, anchor='ls')
    d.text((x_start + w_dmt, y_title), '-', fill=C_CYAN, font=f_title, anchor='ls')
    d.text((x_start + w_dmt + w_dash, y_title), '99', fill=C_TEXT_READING, font=f_title, anchor='ls')

    subtitle = 'DIGITAL MULTIMETER'
    tracking = 2.2
    sub_w = sum(d.textlength(c, font=f_sub) for c in subtitle) + tracking * (len(subtitle) - 1)
    cx = (w - sub_w) / 2
    for c in subtitle:
        d.text((cx, 114), c, fill=C_TEXT_IDLE, font=f_sub, anchor='ls')
        cx += d.textlength(c, font=f_sub) + tracking

    # Replace both on.jpg and on1.jpg (removes Joy-IT third-party OEM splash)
    save_asset('on.jpg', im)
    save_asset('on1.jpg', im)

# ---------------------------------------------------------------------------
# Main entry point
# ---------------------------------------------------------------------------
def main():
    render_num()
    render_units()
    render_mode_all()
    render_cell()
    render_gimage()
    render_mode3_gauge()
    render_live_and_ncv()
    render_motif2_chrome()
    render_history()
    render_time()
    render_menu_shared()
    render_localized_menus()
    render_boot_splash()

    missing = set(MANIFEST.keys()) - _SAVED
    print(f'Rendered {len(_SAVED)} / {len(MANIFEST)} manifest assets into {OUT_DIR}')
    if missing:
        print('MISSING:', sorted(missing))
        sys.exit(1)

if __name__ == '__main__':
    main()
