#!/usr/bin/env python3
"""Stock vs patched SPI_ReadWriteByte (0xd442): identical SPI1 register trace and return value
for ready-immediately, delayed and never-ready (timeout) peripheral behaviour.
WCH XW instructions in the stock SPL helpers are emulated at their known addresses:
  0xce04 SPI_I2S_SendData:  sh  a1, 12(a0)    0xce08 ReceiveData: lhu a0, 12(a0)
  0xce0c GetFlagStatus:     lhu a0, 8(a0)     (followed by 'and a0,a0,a1; snez a0,a0' in plain RV32C)"""
import sys
from unicorn import *
from unicorn.riscv_const import *
BASE, STOP = 0x6400, 0x3F000
CALLEE = [UC_RISCV_REG_S0, UC_RISCV_REG_S1] + [UC_RISCV_REG_S2 + i for i in range(10)]

class Spi:
    def __init__(s, txe_after, rxne_after): s.txe_after, s.rxne_after, s.polls, s.trace, s.sent = txe_after, rxne_after, 0, [], None
    def read(s, off):
        if off == 8:
            s.polls += 1; s.trace.append(('R', 'STATR'))
            v = 0
            if s.sent is None and s.txe_after is not None and s.polls > s.txe_after: v |= 2
            if s.sent is not None and s.rxne_after is not None and s.polls > s.rxne_after: v |= 1
            return v
        if off == 12: s.trace.append(('R', 'DATAR')); return ((s.sent or 0) * 7 + 0x1A3) & 0xFFFF
        s.trace.append(('R', off)); return 0
    def write(s, off, val):
        s.trace.append(('W', off, val & 0xFFFF))
        if off == 12: s.sent = val & 0xFFFF; s.polls = 0

def run(image, a0, spi):
    uc = Uc(UC_ARCH_RISCV, UC_MODE_RISCV32)
    uc.mem_map(0, 0x40000); uc.mem_write(BASE, open(image, 'rb').read()); uc.mem_write(STOP, b'\x73\x00\x10\x00')
    uc.mem_map(0x20000000, 0x10000)
    uc.mmio_map(0x40013000, 0x1000, lambda u, o, sz, d: spi.read(o), None, lambda u, o, sz, v, d: spi.write(o, v), None)
    # Unicorn's generic core would mis-decode XW opcodes as c.fldsp/c.fsdsp, so intercept them
    # at their exact addresses before execution and skip them.
    def xw(u, pc, size, ud):
        a0r, a1r = u.reg_read(UC_RISCV_REG_A0), u.reg_read(UC_RISCV_REG_A1)
        if pc == 0xce04: spi.write(a0r + 12 - 0x40013000, a1r)
        elif pc == 0xce08: u.reg_write(UC_RISCV_REG_A0, spi.read(a0r + 12 - 0x40013000))
        elif pc == 0xce0c: u.reg_write(UC_RISCV_REG_A0, spi.read(a0r + 8 - 0x40013000))
        else: return
        u.reg_write(UC_RISCV_REG_PC, pc + 2)
    uc.hook_add(UC_HOOK_CODE, xw, None, 0xce04, 0xce0d)
    for i, r in enumerate(CALLEE): uc.reg_write(r, 0xC0DE0000 + i)
    uc.reg_write(UC_RISCV_REG_SP, 0x20008000); uc.reg_write(UC_RISCV_REG_RA, STOP); uc.reg_write(UC_RISCV_REG_A0, a0)
    n = [0]; uc.hook_add(UC_HOOK_CODE, lambda u, a, s, d: n.__setitem__(0, n[0] + 1))
    pc = 0xd442
    for _ in range(100000):                        # resume after each emulated XW instruction
        try:
            uc.emu_start(pc, STOP, count=200000)
        except UcError as e:
            raise SystemExit(f"fault {e} at {uc.reg_read(UC_RISCV_REG_PC):#x}")
        pc = uc.reg_read(UC_RISCV_REG_PC)
        if pc == STOP: break
    else:
        raise SystemExit("did not return")
    return uc.reg_read(UC_RISCV_REG_A0), spi.trace, [uc.reg_read(r) for r in CALLEE], uc.reg_read(UC_RISCV_REG_SP), n[0]

stock, patched = sys.argv[1:3]
cases = [(0, 0), (0, 7), (3, 40), (None, 0), (0, None), (5, 200), (5, 199)]
fails = 0
for tx in (0xFF, 0x03, 0x9F, 0x00, 0xA5):
    for txe, rxne in cases:
        r1 = run(stock, tx, Spi(txe, rxne)); r2 = run(patched, tx, Spi(txe, rxne))
        if r1[:4] != r2[:4]:
            fails += 1; print(f"MISMATCH tx={tx:#x} txe={txe} rxne={rxne}: ret {r1[0]:#x}/{r2[0]:#x} trace len {len(r1[1])}/{len(r2[1])}")
        last = (r1[4], r2[4])
print(f"{5 * len(cases)} cases (ready, delayed, TXE-timeout, RXNE-timeout, boundary 199/200 polls): "
      f"return value, SPI1 register trace, callee-saved regs, sp all identical")
fast_stock, fast_new = run(stock, 0xFF, Spi(0, 0))[4], run(patched, 0xFF, Spi(0, 0))[4]
print(f"instructions per byte (peripheral ready): stock {fast_stock} -> patched {fast_new}")
print("RESULT:", "PASS" if not fails else f"FAIL ({fails})")
sys.exit(1 if fails else 0)
