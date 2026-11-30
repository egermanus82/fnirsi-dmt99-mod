#!/usr/bin/env python3
"""REL whitelist: for every mode byte 0..255, stock vs patched must take the same branch
(0xb6d4 = enter/leave REL, 0xb716 = ignore key) - except 0x0B (resistance), which the patch admits.
Stock chain uses WCH XW 'c.lbu a5,0(s0)' (encoding 0x201c) at 7 known addresses: emulated by hook."""
import sys
from unicorn import *
from unicorn.riscv_const import *
BASE, MODE_ADDR = 0x6400, 0x20000100
XW = {0xb69c, 0xb6a4, 0xb6ac, 0xb6b4, 0xb6bc, 0xb6c4, 0xb6cc}

def outcome(image, mode, stock):
    uc = Uc(UC_ARCH_RISCV, UC_MODE_RISCV32)
    uc.mem_map(0, 0x40000); uc.mem_write(BASE, open(image, 'rb').read())
    uc.mem_map(0x20000000, 0x10000); uc.mem_write(MODE_ADDR, bytes([mode]))
    uc.reg_write(UC_RISCV_REG_S0, MODE_ADDR)
    res = []
    def hook(u, pc, size, ud):
        if stock and pc in XW and u.mem_read(pc, 2) == b'\x1c\x20':
            u.reg_write(UC_RISCV_REG_A5, u.mem_read(u.reg_read(UC_RISCV_REG_S0), 1)[0]); u.reg_write(UC_RISCV_REG_PC, pc + 2); return
        if pc in (0xb6d4, 0xb716): res.append(pc); u.emu_stop()
    uc.hook_add(UC_HOOK_CODE, hook)
    pc = 0xb69c
    for _ in range(200):
        uc.emu_start(pc, 0xFFFFFFF0, count=500)
        if res: return res[0]
        pc = uc.reg_read(UC_RISCV_REG_PC)
    raise SystemExit(f"no outcome for mode {mode}")

stock, patched = sys.argv[1:3]
diff = []
for mode in range(256):
    a, b = outcome(stock, mode, True), outcome(patched, mode, False)
    if a != b: diff.append((mode, a, b))
allowed_stock = [m for m in range(256) if outcome(stock, m, True) == 0xb6d4]
print("stock REL modes  :", [hex(m) for m in allowed_stock])
print("differences      :", [(hex(m), hex(a), hex(b)) for m, a, b in diff])
ok = diff == [(0x0b, 0xb716, 0xb6d4)]
print("RESULT:", "PASS (identical for all 256 mode values except 0x0B, now admitted)" if ok else "FAIL")
sys.exit(0 if ok else 1)
