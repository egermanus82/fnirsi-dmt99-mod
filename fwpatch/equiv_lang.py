#!/usr/bin/env python3
"""Boot language path, stock vs patched, for every saved language value 0..7.
Runs the real code at 0xc290..0xc2b2 incl. the firmware's d964 accessor; sprintf (0x969e) is
intercepted to capture its path argument. WCH XW halfword ops in d964 are emulated by address:
0xd96c 'lhu a5,0(a4)' (0x2f7e), 0xd97a 'sh a5,0(a4)' (0xaf7e)."""
import sys, struct
from unicorn import *
from unicorn.riscv_const import *
BASE, GP, SET, STOP = 0x6400, 0x200009b0, 0x20000020, 0xc2b2
LANG = {0x23c30: 'chinese', 0x23c40: 'english', 0x23c70: 'german', 0x23c80: 'japanese', 0x23c90: 'portuguese', 0x23ca4: 'russian'}

def run(image, lang):
    uc = Uc(UC_ARCH_RISCV, UC_MODE_RISCV32)
    uc.mem_map(0, 0x40000); uc.mem_write(BASE, open(image, 'rb').read())
    uc.mem_map(0x20000000, 0x10000)
    word = 0xA5A8 | lang                        # other settings bits must survive
    uc.mem_write(SET, struct.pack('<H', word))
    uc.reg_write(UC_RISCV_REG_GP, GP); uc.reg_write(UC_RISCV_REG_SP, 0x20008000)
    got = []
    def hook(u, pc, size, ud):
        a4 = u.reg_read(UC_RISCV_REG_A4)
        if pc == 0xd96c and u.mem_read(pc, 2) == b'\x7e\x2f':
            u.reg_write(UC_RISCV_REG_A5, struct.unpack('<H', u.mem_read(a4, 2))[0]); u.reg_write(UC_RISCV_REG_PC, pc + 2)
        elif pc == 0xd97a and u.mem_read(pc, 2) == b'\x7e\xaf':
            u.mem_write(a4, struct.pack('<H', u.reg_read(UC_RISCV_REG_A5) & 0xFFFF)); u.reg_write(UC_RISCV_REG_PC, pc + 2)
        elif pc == 0x969e:                         # sprintf(buf, fmt, path): record, return
            got.append((u.reg_read(UC_RISCV_REG_A0), u.reg_read(UC_RISCV_REG_A1), u.reg_read(UC_RISCV_REG_A2)))
            u.reg_write(UC_RISCV_REG_PC, u.reg_read(UC_RISCV_REG_RA))
        elif pc == STOP:
            u.emu_stop()
    uc.hook_add(UC_HOOK_CODE, hook)
    pc = 0xc290
    for _ in range(100):
        uc.emu_start(pc, 0xFFFFFFF0, count=2000)
        pc = uc.reg_read(UC_RISCV_REG_PC)
        if pc == STOP: break
    else:
        raise SystemExit(f"lang {lang}: did not reach {STOP:#x}")
    word_after = struct.unpack('<H', uc.mem_read(SET, 2))[0]
    if len(got) != 1: raise SystemExit(f"lang {lang}: sprintf called {len(got)}x")
    buf, fmt, path = got[0]
    return LANG.get(path, hex(path)), buf, fmt, word_after

stock, patched = sys.argv[1:3]
fails = 0
for lang in range(8):
    s, p = run(stock, lang), run(patched, lang)
    want = LANG[[0x23c30, 0x23c40, 0x23c70, 0x23c80, 0x23c90, 0x23ca4][lang]] if lang <= 5 else 'english'
    same_buf = s[1:3] == p[1:3]
    word_ok = (p[3] == ((0xA5A8 | lang) if lang <= 5 else (0xA5A8 | 1)))
    ok = p[0] == want and same_buf and word_ok
    fails += not ok
    print(f"saved lang {lang}: stock -> menu/{s[0]}/   patched -> menu/{p[0]}/   "
          f"(same buffer+format: {same_buf}; settings word {s[3]:#06x} -> {p[3]:#06x}) {'ok' if ok else 'FAIL'}")
print("RESULT:", "PASS" if not fails else f"FAIL ({fails})")
sys.exit(1 if fails else 0)
