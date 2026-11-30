#!/usr/bin/env python3
"""
Validate and pack the DMT-99 UI asset set.

  python3 tools/validate.py            # check ui_v2/out against manifest.json
  python3 tools/validate.py --pack     # ...and write meter-ready JPEGs to ui_v2/pack/

Rules (all derived from the stock firmware / stock assets):
  1. Every manifest path must exist in out/ (as .png or .jpg with the same stem).
  2. Exact pixel size of the stock asset (the firmware draws at fixed x/y, no scaling).
  3. Overlay rule: if the stock asset's 1-px border is black, the new one's border must be
     black too (<= 12/255 after encoding, the stock assets' own noise level), because JPEGs have no alpha and the firmware also
     fills/clears regions with pure black. Otherwise visible boxes appear on the LCD.
  4. Packed output is a baseline JPEG, standard Huffman tables, 2 quant tables, 4:4:4 or 4:2:0
     sampling (both used by stock), no progressive/restart/ICC. Its TJpgDec work-pool
     estimate must not exceed the largest stock asset's (pool is 7168 bytes in firmware).
  5. Total packed size + FAT12 cluster slack must fit the 6.2 MB asset partition.
"""
import json, os, sys, io, struct
from PIL import Image

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MAN = json.load(open(os.path.join(HERE, 'manifest.json')))
OUT, REF, PACK = (os.path.join(HERE, d) for d in ('out', 'reference', 'pack'))
PARTITION_BYTES = 1585 * 4096 - 64 * 4096          # p2 size minus FAT/root/margin
FULL = {(320, 240)}

def jpeg_markers(b):
    """Return (sof_type, ncomp, sampling list, n_dqt, huff_counts, has_dri, progressive)."""
    i, sof, comps, dqt, huff, dri = 2, None, [], 0, [], False
    while i < len(b) - 4:
        if b[i] != 0xFF: i += 1; continue
        m = b[i + 1]; i += 2
        if m in (0xD8, 0x01) or 0xD0 <= m <= 0xD7: continue
        ln = struct.unpack('>H', b[i:i + 2])[0]; seg = b[i + 2:i + ln]
        if m in (0xC0, 0xC1, 0xC2):
            sof = m; n = seg[5]
            comps = [(seg[6 + 3 * k + 1] >> 4, seg[6 + 3 * k + 1] & 15) for k in range(n)]
        elif m == 0xDB:
            j = 0
            while j < len(seg): pq = seg[j] >> 4; j += 1 + (128 if pq else 64); dqt += 1
        elif m == 0xC4:
            j = 0
            while j < len(seg):
                cnt = sum(seg[j + 1:j + 17]); huff.append(cnt); j += 17 + cnt
        elif m == 0xDD: dri = True
        elif m == 0xDA: break
        i += ln
    return sof, comps, dqt, huff, dri

def pool_estimate(b):
    """TJpgDec R0.0x jd_prepare allocation model: input buf + per-table huffman + quant + MCU/work."""
    sof, comps, dqt, huff, _ = jpeg_markers(b)
    if not comps: return 10 ** 9
    hmax, vmax = comps[0]
    mcu_blocks = hmax * vmax + 2
    need = 512                                   # JD_SZBUF input buffer
    need += sum(16 + 2 * n + n for n in huff)    # bits + codes(uint16) + data
    need += dqt * 64 * 4                         # dequant tables (int32 in TJpgDec)
    need += mcu_blocks * 64 * 2                  # MCU coefficient buffer (int16)
    need += hmax * vmax * 64 * 3                 # RGB work buffer for one MCU
    return need

def stock_limits():
    worst, huff_max = 0, 0
    for r in MAN:
        b = open(os.path.join(REF, r.get('ref', r['path'])), 'rb').read()
        worst = max(worst, pool_estimate(b))
        huff_max = max(huff_max, len(jpeg_markers(b)[3]))
    return worst, huff_max

def find_src(rel):
    stem = os.path.splitext(os.path.join(OUT, rel))[0]
    for ext in ('.png', '.jpg', '.jpeg', '.PNG', '.JPG'):
        if os.path.exists(stem + ext): return stem + ext
    return None

def border_max(im):
    im = im.convert('RGB'); w, h = im.size; px = im.load()
    pts = [(x, 0) for x in range(w)] + [(x, h - 1) for x in range(w)] + [(0, y) for y in range(h)] + [(w - 1, y) for y in range(h)]
    return max(max(px[p]) for p in pts)

def encode(im, sampling):
    buf = io.BytesIO()
    im.convert('RGB').save(buf, 'JPEG', quality=93, subsampling={'4:4:4': 0, '4:2:0': 2}[sampling],
                           optimize=False, progressive=False)
    return buf.getvalue()

def main():
    pack = '--pack' in sys.argv
    worst_pool, huff_max = stock_limits()
    errors, warns, total = [], [], 0
    for r in MAN:
        rel, W, H = r['path'], r['width'], r['height']
        src = find_src(rel)
        if not src: errors.append(f"MISSING  {rel}"); continue
        im = Image.open(src)
        if im.size != (W, H): errors.append(f"SIZE     {rel}: {im.size[0]}x{im.size[1]}, must be {W}x{H}"); continue
        if im.mode in ('RGBA', 'LA', 'P') and 'transparency' in im.info or im.mode in ('RGBA', 'LA'):
            bg = Image.new('RGB', im.size, (0, 0, 0)); bg.paste(im.convert('RGBA'), mask=im.convert('RGBA').split()[3]); im = bg
        if (W, H) not in FULL:
            stock_b = border_max(Image.open(os.path.join(REF, r.get('ref', rel))))
            new_b = border_max(im)
            if stock_b <= 16 and new_b > max(12, stock_b):
                errors.append(f"BORDER   {rel}: edge pixels reach {new_b}/255 after JPEG encode; overlay assets need a black 1px border (stock tolerance {max(12, stock_b)})")
        sampling = '4:4:4' if r['subsampling'] == '4:4:4' else '4:2:0'
        b = encode(im, sampling)
        sof, comps, dqt, huff, dri = jpeg_markers(b)
        if sof != 0xC0 or dri or dqt > 2 or len(huff) > huff_max:
            errors.append(f"FORMAT   {rel}: sof={sof} dri={dri} dqt={dqt} dht={len(huff)}")
        pe = pool_estimate(b)
        if pe > worst_pool: errors.append(f"POOL     {rel}: TJpgDec estimate {pe} > stock max {worst_pool}")
        total += (len(b) + 4095) // 4096 * 4096
        if pack:
            dst = os.path.join(PACK, rel); os.makedirs(os.path.dirname(dst), exist_ok=True)
            open(dst, 'wb').write(b)
    if total > PARTITION_BYTES: errors.append(f"SPACE    packed {total} bytes > partition budget {PARTITION_BYTES}")
    extra = []
    for dp, _, fs in os.walk(OUT):
        for f in fs:
            rel = os.path.splitext(os.path.relpath(os.path.join(dp, f), OUT))[0]
            if not any(os.path.splitext(r['path'])[0] == rel for r in MAN): extra.append(rel)
    if extra: warns.append(f"{len(extra)} files in out/ not in manifest (ignored): {extra[:5]}")
    ok = len(MAN) - sum(1 for e in errors if not e.startswith('SPACE'))
    print(f"assets OK: {ok}/{len(MAN)}   packed size {total / 1048576:.2f} MiB / {PARTITION_BYTES / 1048576:.2f} MiB   stock pool max {worst_pool} B")
    for w in warns: print("WARN", w)
    for e in errors[:200]: print(e)
    if len(errors) > 200: print(f"... {len(errors) - 200} more")
    print("RESULT:", "PASS" if not errors else f"FAIL ({len(errors)} problems)")
    sys.exit(1 if errors else 0)

if __name__ == '__main__':
    main()
