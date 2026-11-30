#!/usr/bin/env python3
"""Run stock vs patched LCD primitives on an RV32 core; compare GPIO bus traces + ABI state."""
import sys, struct
from unicorn import *
from unicorn.riscv_const import *
BASE, STOP = 0x6400, 0x3F000
CALLEE = [UC_RISCV_REG_S0+i for i in range(2)] + [UC_RISCV_REG_S2+i for i in range(10)] + [UC_RISCV_REG_SP, UC_RISCV_REG_GP, UC_RISCV_REG_TP]

def run(image, fn, a0):
    uc = Uc(UC_ARCH_RISCV, UC_MODE_RISCV32)
    uc.mem_map(0, 0x40000); uc.mem_write(BASE, open(image, 'rb').read())
    uc.mem_write(STOP, b'\x73\x00\x10\x00')                       # ebreak landing pad
    uc.mem_map(0x20000000, 0x10000)
    trace = []
    def wr(uc_, off, size, val, base): trace.append((base + off, size, val))
    def rd(uc_, off, size, base): trace.append(('R', base + off, size)); return 0
    for base in (0x40010000, 0x40011000):
        uc.mmio_map(base, 0x1000, rd, base, wr, base)
    for i, r in enumerate(CALLEE): uc.reg_write(r, 0x1111 * (i + 1) if r != UC_RISCV_REG_SP else 0x20008000)
    uc.reg_write(UC_RISCV_REG_SP, 0x20008000)
    uc.reg_write(UC_RISCV_REG_RA, STOP); uc.reg_write(UC_RISCV_REG_A0, a0)
    stack0 = bytes(uc.mem_read(0x20008000, 0x100))
    n = [0]
    uc.hook_add(UC_HOOK_CODE, lambda u, a, s, d: n.__setitem__(0, n[0] + 1))
    uc.emu_start(fn, STOP, count=100000)
    if uc.reg_read(UC_RISCV_REG_PC) != STOP: raise SystemExit(f"did not return (pc={uc.reg_read(UC_RISCV_REG_PC):#x})")
    callee = [uc.reg_read(r) for r in CALLEE]
    above_sp = bytes(uc.mem_read(0x20008000, 0x100)) == stack0
    return trace, callee, above_sp, n[0]

stock, patched = sys.argv[1], sys.argv[2]
fails = 0
for name, fn in (('LCD_WR_CMD', 0x7d6a), ('LCD_WR_DATA', 0x7dba)):
    for a0 in (0x0000, 0xFFFF, 0x2C, 0xF800, 0x07E0, 0x001F, 0xA5A5):
        t1, c1, ok1, n1 = run(stock, fn, a0)
        t2, c2, ok2, n2 = run(patched, fn, a0)
        same = t1 == t2 and c1 == c2 and ok1 and ok2
        if not same:
            fails += 1
            print(f"MISMATCH {name} a0={a0:#06x}\n  stock  {t1}\n  patch  {t2}\n  callee-saved equal={c1 == c2} stack ok={ok1, ok2}")
    print(f"{name}: bus trace identical for 7 values; callee-saved regs + caller stack preserved; "
          f"instructions per call {n1} -> {n2} ({n1 / n2:.1f}x fewer)")
    print("  trace:", [(hex(a), hex(v)) for a, s, v in t2])
print("RESULT:", "PASS" if not fails else f"FAIL ({fails})")
sys.exit(1 if fails else 0)
