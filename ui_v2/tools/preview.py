#!/usr/bin/env python3
"""
Compose 320x240 screen mock-ups the way the firmware does: each asset is blitted at a fixed
(x, y) on a black screen, no alpha, no scaling. Colours are quantised to RGB565 like the LCD.

  python3 tools/preview.py scenes.json            # renders preview/<scene>.png (3x) from out/
  python3 tools/preview.py scenes.json --stock    # same scenes using reference/ (stock look)

scenes.json: {"main_dcv": [["mode/dc_v.jpg", 119, 90], ["num/1.jpg", 40, 120], ...], ...}
Known stock draw positions extracted from the firmware are in layout_known.json.
"""
import json, os, sys
from PIL import Image

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

def load(rel, stock):
    base = os.path.join(HERE, 'reference' if stock else 'out')
    stem = os.path.splitext(os.path.join(base, rel))[0]
    for ext in ('.png', '.jpg'):
        if os.path.exists(stem + ext):
            im = Image.open(stem + ext)
            if im.mode in ('RGBA', 'LA'):
                bg = Image.new('RGB', im.size); bg.paste(im, mask=im.split()[-1]); im = bg
            return im.convert('RGB')
    return None

def quant565(im):
    r, g, b = im.split()
    r = r.point(lambda v: (v >> 3) << 3 | (v >> 5)); g = g.point(lambda v: (v >> 2) << 2 | (v >> 6))
    b = b.point(lambda v: (v >> 3) << 3 | (v >> 5))
    return Image.merge('RGB', (r, g, b))

def main():
    scenes = json.load(open(sys.argv[1]))
    stock = '--stock' in sys.argv
    os.makedirs(os.path.join(HERE, 'preview'), exist_ok=True)
    for name, items in scenes.items():
        scr = Image.new('RGB', (320, 240))
        missing = []
        for rel, x, y in items:
            im = load(rel, stock)
            if im is None: missing.append(rel); continue
            scr.paste(im, (x, y))
        scr = quant565(scr).resize((960, 720), Image.NEAREST)
        out = os.path.join(HERE, 'preview', f"{name}{'_stock' if stock else ''}.png")
        scr.save(out)
        print(out, f"(missing: {missing})" if missing else "")

if __name__ == '__main__':
    main()
