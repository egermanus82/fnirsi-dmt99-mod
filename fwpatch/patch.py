#!/usr/bin/env python3
"""
Binary patcher for FNIRSI DMT-99 firmware V2.4 (DMT-99_V2.4_20240306.bin, app linked at 0x6400).

Each patch states the exact original bytes it replaces; if any byte differs (wrong firmware
version, already patched, corrupted file) nothing is written.

  python3 patch.py IN.bin OUT.bin [--only lcd_fast]
"""
import hashlib, struct, sys, os

BASE = 0x6400
STOCK_SHA256 = '4befdf6b58e063f03901f190000d790e60d20d0a23e5eeb2b6f6840f1830e98e'
HERE = os.path.dirname(os.path.abspath(__file__))

def jal(src, dst, rd=1):
    off = dst - src
    assert -(1 << 20) <= off < (1 << 20) and off % 2 == 0
    imm = off & 0x1FFFFF
    ins = ((imm >> 20) & 1) << 31 | ((imm >> 1) & 0x3FF) << 21 | ((imm >> 11) & 1) << 20 | ((imm >> 12) & 0xFF) << 12 | rd << 7 | 0x6F
    return struct.pack('<I', ins)

def blob(name):
    return open(os.path.join(HERE, name), 'rb').read()

def pad(code, size):
    assert len(code) <= size, f"{len(code)} > {size}"
    return code + b'\x00\x00' * ((size - len(code)) // 2)   # 0x0000 = illegal (c.unimp): traps if ever reached

PATCHES = {
    # 1) LCD bus primitives: same GPIO writes in the same order, without 5 calls + millicode per word.
    'lcd_fast': [
        (0x7d6a, None, lambda: pad(blob('lcd_wr_cmd.bin'), 0x50)),
        (0x7dba, None, lambda: pad(blob('lcd_wr_data.bin'), 0x50)),
        # TJpgDec output loop: call LCD_WR_DATA directly instead of through the 0x7e2e wrapper
        (0x6774, bytes.fromhex('ef10a06b'), lambda: jal(0x6774, 0x7dba)),
    ],
    # 2) SPI flash byte transfer: same polling/timeout algorithm as a leaf (no millicode, no SPL calls).
    'spi_fast': [
        (0xd442, bytes.fromhex('ef92ef9e'), lambda: pad(blob('spi_xfer.bin'), 0x56)),
    ],
    # 3) Option: allow REL (relative/zero) in resistance mode 0x0B, e.g. to null test-lead resistance.
    #    Same branch targets as stock for every other mode value (proven in equiv_rel.py).
    'rel_ohm': [
        (0xb69c, bytes.fromhex('1c203147'), lambda: pad(blob('rel_ohm.bin'), 0x38)),
    ],
    # 4) Bug fix: restore the saved menu language at boot for all 6 languages (stock: only zh/en).
    'lang_boot': [
        (0xc290, bytes.fromhex('81450145'), lambda: pad(blob('lang_boot.bin'), 0x22)),
    ],
    # 5) Bug fix: stop rewriting the MBR (f_fdisk) and the drop-volume label (f_setlabel) at every boot.
    'boot_nowrite': [
        (0xdd68, bytes.fromhex('ef10f06f'), lambda: blob('nowrite.bin')),
        (0xdd94, bytes.fromhex('ef10505b'), lambda: blob('nowrite.bin')),
    ],
}

def main():
    src, dst = sys.argv[1], sys.argv[2]
    only = sys.argv[sys.argv.index('--only') + 1].split(',') if '--only' in sys.argv else list(PATCHES)
    fw = bytearray(open(src, 'rb').read())
    if hashlib.sha256(fw).hexdigest() != STOCK_SHA256:
        sys.exit("input is not stock DMT-99 V2.4 (sha256 mismatch) - refusing")
    stock = bytes(fw)
    for name in only:
        for addr, expect, gen in PATCHES[name]:
            new = gen()
            off = addr - BASE
            old = stock[off:off + len(new)]
            if expect is not None and old[:len(expect)] != expect:
                sys.exit(f"{name}: bytes at {addr:#x} are {old[:len(expect)].hex()}, expected {expect.hex()} - refusing")
            fw[off:off + len(new)] = new
            print(f"  {name}: {addr:#x} {len(new):3d} bytes  {old[:8].hex()}.. -> {new[:8].hex()}..")
    open(dst, 'wb').write(fw)
    print(f"wrote {dst}  sha256={hashlib.sha256(fw).hexdigest()}")

if __name__ == '__main__':
    main()
