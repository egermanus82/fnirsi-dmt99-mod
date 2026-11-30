#!/usr/bin/env python3
"""
Whole-image emulation of the DMT-99 bridge firmware.

Runs the *actual* padded .bin (the exact file the bootloader flashes) on Unicorn's
RV32 core, with behavioural models of every peripheral the image touches:
  RCC, GPIOA/GPIOC, SPI1 + W25Q128, SysTick, PFIC, EXTEN, USBFS (device SIE), USBHS (sink)
A Linux-like USB host then enumerates the device and runs Bulk-Only mass storage I/O.

Strict-model rules (USBFS), chosen to reject the orderings the vendor code avoids:
  * UEPn_DMA writes while BASE_CTRL.DMA_EN == 0 are dropped.
  * A USB bus reset clears UEPn_DMA / UEPx_MOD / TX/RX_CTRL / DEV_ADDR.
  * With BASE_CTRL.INT_BUSY set, every token is NAKed while INT_FG.TRANSFER is pending.
  * USBFS registers are dead unless RCC AHBPCENR.USBFS is on.
Any access to an unmodelled address, any internal-flash controller access, or any
SPI erase/program in the read-only image is a hard failure.

Usage: emu.py IMAGE.bin [--rw] [--scenario d8c_fs|fs_only|cold] [--lenient]
"""
import argparse, struct, sys
from unicorn import Uc, UcError, UC_ARCH_RISCV, UC_MODE_RISCV32, UC_PROT_ALL, UC_HOOK_MEM_READ, UC_HOOK_MEM_WRITE
from unicorn.riscv_const import UC_RISCV_REG_PC

APP_BASE = 0x6400
RAM_BASE, RAM_SIZE = 0x20000000, 0x10000
FLASH_SIZE = 1 << 24

class Fail(Exception):
    pass

# ----------------------------------------------------------------------------- utils
class RegFile:
    def __init__(self, size):
        self.b = bytearray(size)
    def get(self, off, size):
        return int.from_bytes(self.b[off:off + size], 'little')
    def set(self, off, size, val):
        self.b[off:off + size] = (val & ((1 << (8 * size)) - 1)).to_bytes(size, 'little')
    def u8(self, off): return self.b[off]
    def u16(self, off): return self.get(off, 2)
    def u32(self, off): return self.get(off, 4)

# ----------------------------------------------------------------------------- W25Q128
class SpiFlash:
    def __init__(self, ro_image):
        base = bytearray(bytes(range(256)) * (FLASH_SIZE // 256))
        for a in range(0, FLASH_SIZE, 256):          # make every page unique
            base[a] = (a >> 8) & 0xFF
            base[a + 1] = (a >> 16) & 0xFF
            base[a + 2] = 0xA5
        self.mem = base
        self.ro_image = ro_image
        self.cs = 1
        self.cmd = []
        self.wel = False
        self.out = 0xFF
        self.erases = self.programs = 0
        self.deep_pd = True                          # stock firmware may leave it powered down
    def cs_change(self, level):
        if level == self.cs:
            return
        if level == 1:                               # rising edge ends a command
            self._finish()
        self.cs = level
        self.cmd = []
    def _finish(self):
        c = self.cmd
        if not c:
            return
        if c[0] == 0x20 and len(c) >= 4:
            if self.ro_image: raise Fail("SPI sector ERASE issued by read-only image")
            if not self.wel: raise Fail("SPI erase without WREN")
            a = (c[1] << 16 | c[2] << 8 | c[3]) & ~0xFFF
            self.mem[a:a + 4096] = b'\xff' * 4096
            self.erases += 1; self.wel = False
        elif c[0] == 0x02 and len(c) >= 4:
            if self.ro_image: raise Fail("SPI PAGE PROGRAM issued by read-only image")
            if not self.wel: raise Fail("SPI program without WREN")
            a = c[1] << 16 | c[2] << 8 | c[3]
            for i, v in enumerate(c[4:]):
                p = (a & ~0xFF) | ((a + i) & 0xFF)
                self.mem[p] &= v
            self.programs += 1; self.wel = False
        elif c[0] == 0x06:
            self.wel = True
        elif c[0] == 0xAB:
            self.deep_pd = False
    def xfer(self, b):
        if self.cs:
            return 0xFF
        self.cmd.append(b)
        c = self.cmd; n = len(c)
        if self.deep_pd and c[0] != 0xAB:
            return 0xFF                              # chip ignores everything until released
        if c[0] == 0x9F and n > 1:
            return [0xEF, 0x40, 0x18][min(n - 2, 2)]
        if c[0] == 0x03 and n > 4:
            a = c[1] << 16 | c[2] << 8 | c[3]
            return self.mem[(a + n - 5) % FLASH_SIZE]
        if c[0] == 0x05 and n > 1:
            return 0x00
        return 0xFF

# ----------------------------------------------------------------------------- USBFS SIE model
class UsbFs:
    BASE_CTRL, UDEV_CTRL, INT_EN, DEV_ADDR, MIS_ST, INT_FG, INT_ST, RX_LEN = 0, 1, 2, 3, 5, 6, 7, 8
    MOD41, MOD23 = 0x0C, 0x0D
    def __init__(self, emu, strict):
        self.emu, self.strict = emu, strict
        self.r = RegFile(0x60)
        self.connected = False
        self.disconnects = 0
        self.log = []
    def clocked(self):
        return bool(self.emu.rcc.u32(0x14) & (1 << 12))
    def read(self, off, size):
        if not self.clocked(): return 0
        return self.r.get(off, size)
    def write(self, off, size, val):
        if not self.clocked():
            self.log.append(("write-while-unclocked", off)); return
        if off == self.INT_FG and size == 1:         # write-1-to-clear
            self.r.b[off] &= ~val & 0xFF; return
        if 0x10 <= off < 0x30 and self.strict and not (self.r.u8(self.BASE_CTRL) & 0x01):
            self.log.append(("dma-write-dropped", off)); return
        self.r.set(off, size, val)
        if off == self.BASE_CTRL and (val & 0x04):   # RESET_SIE: SIE registers to reset
            for o in range(1, 0x60):
                if o != self.BASE_CTRL: self.r.b[o] = 0
        if off == self.BASE_CTRL and (val & 0x02):
            self.r.b[self.INT_FG] = 0
        self._update_conn()
    def _update_conn(self):
        c = bool(self.r.u8(self.BASE_CTRL) & 0x20) and bool(self.r.u8(self.UDEV_CTRL) & 0x01) and self.clocked()
        if self.connected and not c: self.disconnects += 1
        self.connected = c
    # --- host-side primitives -------------------------------------------------
    def busy(self):
        return (self.r.u8(self.BASE_CTRL) & 0x08) and (self.r.u8(self.INT_FG) & 0x02)
    def bus_reset(self):
        if self.strict:
            for o in list(range(0x0C, 0x50)): self.r.b[o] = 0
            self.r.b[self.DEV_ADDR] = 0
        self.r.b[self.INT_FG] |= 0x01
    def _dma(self, ep, direction):
        a = self.r.u32(0x10 + 4 * ep)
        if ep in (1, 2, 3):
            mod = self.r.u8(self.MOD41) >> 4 if ep == 1 else (self.r.u8(self.MOD23) if ep == 2 else self.r.u8(self.MOD23) >> 4)
            rx_en, tx_en = bool(mod & 0x08), bool(mod & 0x04)
            if direction == 'in' and not tx_en: raise Fail(f"IN on EP{ep} but TX not enabled (MOD)")
            if direction == 'out' and not rx_en: raise Fail(f"OUT on EP{ep} but RX not enabled (MOD)")
            if direction == 'in' and rx_en: a += 64
        if not (RAM_BASE <= a < RAM_BASE + RAM_SIZE - 64) or a & 3:
            raise Fail(f"EP{ep} DMA address {a:#x} invalid at {direction} (DMA regs dropped or never set)")
        return a
    def _addr_ok(self, addr):
        return self.connected and (self.r.u8(self.DEV_ADDR) & 0x7F) == addr
    def setup(self, addr, pkt):
        if not self._addr_ok(addr): return 'TIMEOUT'
        if self.busy(): return 'NAK'
        a = self._dma(0, 'out')
        self.emu.uc.mem_write(a, bytes(pkt))
        self.r.set(self.RX_LEN, 2, 8)
        self.r.b[self.INT_ST] = 0x30
        self.r.b[self.INT_FG] |= 0x02
        return 'ACK'
    def token_in(self, addr, ep):
        if not self._addr_ok(addr): return ('TIMEOUT',)
        if self.busy(): return ('NAK',)
        t = self.r.u8(0x32 + 4 * ep)
        res = t & 3
        if res == 2: return ('NAK',)
        if res == 3: return ('STALL',)
        if res == 1: return ('TIMEOUT',)
        n = self.r.u16(0x30 + 4 * ep)
        if n > 64: raise Fail(f"EP{ep} TX_LEN {n} > 64")
        data = bytes(self.emu.uc.mem_read(self._dma(ep, 'in'), n))
        pid = 1 if t & 0x04 else 0
        self.r.b[self.INT_ST] = 0x20 | ep
        self.r.b[self.INT_FG] |= 0x02
        return ('DATA', pid, data)
    def token_out(self, addr, ep, pid, data):
        if not self._addr_ok(addr): return 'TIMEOUT'
        if self.busy(): return 'NAK'
        rc = self.r.u8(0x33 + 4 * ep)
        res = rc & 3
        if res == 2: return 'NAK'
        if res == 3: return 'STALL'
        a = self._dma(ep, 'out')
        self.emu.uc.mem_write(a, bytes(data))
        self.r.set(self.RX_LEN, 2, len(data))
        tog_ok = (pid == (1 if rc & 0x04 else 0))
        self.r.b[self.INT_ST] = 0x00 | ep | (0x40 if tog_ok else 0)
        self.r.b[self.INT_FG] |= 0x02
        return 'ACK'


# ----------------------------------------------------------------------------- USBHS SIE model
class UsbHs:
    """Strict model from WCH ch32v30x_usb.h / ch32v30x_usbhs_device.[ch] (MSC_U-Disk example)."""
    CONTROL, HOST_CTRL, INT_EN, DEV_AD, SPEED_TYPE, MIS_ST, INT_FG, INT_ST, RX_LEN = 0, 1, 2, 3, 8, 9, 0x0A, 0x0B, 0x0C
    ENDP_CONFIG = 0x10
    def __init__(self, emu, strict, link_hs):
        self.emu, self.strict, self.link_hs = emu, strict, link_hs
        self.r = RegFile(0x100)
        self.connected = False
        self.disconnects = 0
        self.log = []
    def clocked(self):
        return bool(self.emu.rcc.u32(0x14) & (1 << 11))
    def read(self, off, size):
        return self.r.get(off, size)
    def write(self, off, size, val):
        if off == self.INT_FG and size == 1:
            self.r.b[off] &= ~val & 0xFF; return
        if 0x1C <= off < 0x98 and self.strict and not (self.r.u8(self.CONTROL) & 0x01):
            self.log.append(("dma-write-dropped", off)); return
        self.r.set(off, size, val)
        if off == self.CONTROL and (val & 0x04):
            for o in range(1, 0x100): self.r.b[o] = 0
        if off == self.CONTROL and (val & 0x02):
            self.r.b[self.INT_FG] = 0
        self._update_conn()
    def _update_conn(self):
        c = bool(self.r.u8(self.CONTROL) & 0x10) and self.clocked()
        if self.connected and not c: self.disconnects += 1
        self.connected = c
    def busy(self):
        return (self.r.u8(self.CONTROL) & 0x08) and (self.r.u8(self.INT_FG) & 0x22)
    def bus_reset(self):
        hs = ((self.r.u8(self.CONTROL) & 0x60) == 0x20) and self.link_hs
        if self.strict:
            for o in range(0x10, 0x100): self.r.b[o] = 0
            self.r.b[self.DEV_AD] = 0
        self.r.b[self.SPEED_TYPE] = 1 if hs else 0
        self.r.b[self.INT_FG] |= 0x01
    def speed_hs(self):
        return self.r.u8(self.SPEED_TYPE) == 1
    def _en(self, bit, what):
        if not (self.r.u32(self.ENDP_CONFIG) >> bit) & 1:
            raise Fail(f"USBHS {what}: endpoint not enabled in ENDP_CONFIG={self.r.u32(self.ENDP_CONFIG):#x}")
    def _dma(self, reg_off, what):
        v = self.r.u32(reg_off)
        a = 0x20000000 + (v & 0xFFFF)                 # WCH: USBHSD_UEP_RXBUF/TXBUF add 0x20000000
        if a & 3 or not (RAM_BASE <= a < RAM_BASE + RAM_SIZE - 64):
            raise Fail(f"USBHS {what}: DMA reg {v:#x} -> {a:#x} invalid")
        return a
    def _maxlen(self, ep): return self.r.u16(0x98 + 4 * ep)
    def _addr_ok(self, addr):
        return self.connected and (self.r.u8(self.DEV_AD) & 0x7F) == addr
    def setup(self, addr, pkt):
        if not self._addr_ok(addr): return 'TIMEOUT'
        if self.busy(): return 'NAK'
        self._en(16, "SETUP (EP0 R_EN)")
        a = self._dma(0x1C, "EP0 SETUP")
        self.emu.uc.mem_write(a, bytes(pkt))
        self.r.set(self.RX_LEN, 2, 8)
        self.r.b[self.INT_FG] |= 0x20                 # SETUP_ACT only (handler's else-if branch)
        return 'ACK'
    def token_in(self, addr, ep):
        if not self._addr_ok(addr): return ('TIMEOUT',)
        if self.busy(): return ('NAK',)
        self._en(ep, f"IN EP{ep} (T_EN)")
        t = self.r.u8(0xDA + 4 * ep)
        res = t & 3
        if res == 2: return ('NAK',)
        if res == 3: return ('STALL',)
        if res == 1: return ('TIMEOUT',)
        tog = (t >> 3) & 3
        if tog > 1: raise Fail(f"USBHS EP{ep} TX TOG field {tog} (DATA2/MDATA) on non-iso endpoint")
        n = self.r.u16(0xD8 + 4 * ep)
        ml = self._maxlen(ep)
        if n > ml: raise Fail(f"USBHS EP{ep} TX_LEN {n} > MAX_LEN {ml}")
        a = self._dma(0x1C if ep == 0 else 0x58 + 4 * ep, f"EP{ep} IN")
        data = bytes(self.emu.uc.mem_read(a, n))
        self.r.b[self.INT_ST] = 0x20 | ep
        self.r.b[self.INT_FG] |= 0x02
        return ('DATA', tog, data)
    def token_out(self, addr, ep, pid, data):
        if not self._addr_ok(addr): return 'TIMEOUT'
        if self.busy(): return 'NAK'
        self._en(16 + ep, f"OUT EP{ep} (R_EN)")
        rc = self.r.u8(0xDB + 4 * ep)
        res = rc & 3
        if res == 2: return 'NAK'
        if res == 3: return 'STALL'
        ml = self._maxlen(ep)
        if len(data) > ml: raise Fail(f"USBHS EP{ep} OUT {len(data)} bytes > MAX_LEN {ml} (babble)")
        a = self._dma(0x1C if ep == 0 else 0x1C + 4 * ep, f"EP{ep} OUT")
        self.emu.uc.mem_write(a, bytes(data))
        self.r.set(self.RX_LEN, 2, len(data))
        tog_ok = pid == ((rc >> 3) & 3)
        self.r.b[self.INT_ST] = 0x00 | ep | (0x40 if tog_ok else 0)
        self.r.b[self.INT_FG] |= 0x02
        return 'ACK'

# ----------------------------------------------------------------------------- machine
class Emu:
    def __init__(self, image, scenario, ro_image, strict, link_hs=False):
        self.uc = uc = Uc(UC_ARCH_RISCV, UC_MODE_RISCV32)
        self.violations = []
        uc.mem_map(0x0, 0x40000, UC_PROT_ALL)
        img = open(image, 'rb').read()
        uc.mem_write(APP_BASE, img)
        uc.mem_map(RAM_BASE, RAM_SIZE, UC_PROT_ALL)
        uc.mem_map(0x1FFFF000, 0x1000, UC_PROT_ALL)
        uc.mem_write(0x1FFFF704, struct.pack('<I', 0x30700518))      # CH32V307VCT6
        self.flash = SpiFlash(ro_image)
        self.rcc = RegFile(0x40)
        self.gpio = {0x40010800: RegFile(0x20), 0x40011000: RegFile(0x20)}
        self.spi = RegFile(0x20)
        self.stk = RegFile(0x20)
        self.usb = UsbFs(self, strict)
        self.hsdev = UsbHs(self, strict, link_hs)
        self.hs = self.hsdev.r
        self.pc6_toggles = 0
        self.pc1_high_at = None
        self.mmio_reads = 0
        # --- bootloader hand-off state
        if scenario == 'hs_boot':
            # what the meter reported: bootloader = WCH USBHS MSC_U-Disk; only USBHS clock left on
            self.rcc.set(0x00, 4, (1 << 0) | (1 << 1) | (1 << 16) | (1 << 17) | (1 << 24) | (1 << 25))
            self.rcc.set(0x04, 4, 0x003D0400 | 0x2)
            self.rcc.set(0x14, 4, 0x14 | (1 << 11))
            self.rcc.set(0x2C, 4, (1 << 31) | (1 << 30) | (1 << 28) | (1 << 24))
            self.hsdev.r.b[0] = 0x39; self.hsdev.r.b[1] = 0x10; self.hsdev.connected = True
            self.hsdev.r.set(0x1C, 4, 0x8000); self.hsdev.r.b[0x0A] = 0x20
        elif scenario in ('d8c_fs', 'fs_only'):
            self.rcc.set(0x00, 4, (1 << 0) | (1 << 1) | (1 << 16) | (1 << 17) | (1 << 24) | (1 << 25))
            self.rcc.set(0x04, 4, 0x003D0400 | 0x2)        # PLL x18 from HSE, PPRE1 /2, SW = PLL
            ahb = 0x14 | (1 << 12) | ((1 << 11) if scenario == 'd8c_fs' else 0)
            self.rcc.set(0x14, 4, ahb)
            self.rcc.set(0x2C, 4, (1 << 31) | (1 << 30) | (1 << 28) | (1 << 24))
            # bootloader's USB session still live, as after its MSC handler jumped away
            self.usb.r.b[0] = 0x29; self.usb.r.b[1] = 0x81; self.usb.connected = True
            self.usb.r.set(0x10, 4, RAM_BASE + 0x8000)
            self.usb.r.b[6] = 0x02
        else:
            self.rcc.set(0x00, 4, 0x3)
            self.rcc.set(0x14, 4, 0x14)
        self.boot_clock = (self.rcc.u32(0x00), self.rcc.u32(0x04), self.rcc.u32(0x2C))
        self.scenario = scenario
        self.gpio[0x40011000].set(0x08, 4, 0xFFFF)               # INDR: keys released (pull-ups)
        for base, size, rd, wr in (
            (0x40010000, 0x1000, self._rd_p0, self._wr_p0),
            (0x40011000, 0x1000, self._rd_gpioc, self._wr_gpioc),
            (0x40013000, 0x1000, self._rd_spi, self._wr_spi),
            (0x40021000, 0x1000, self._rd_rcc, self._wr_rcc),
            (0x40022000, 0x1000, self._rd_flashctl, self._wr_flashctl),
            (0x40023000, 0x1000, self._rd_p23, self._wr_p23),
            (0x50000000, 0x1000, self._rd_usb, self._wr_usb),
            (0xE000E000, 0x1000, self._rd_sink, self._wr_sink),
            (0xE000F000, 0x1000, self._rd_stk, self._wr_stk),
        ):
            uc.mmio_map(base, size, rd, None, wr, None)
        self.pc = APP_BASE
        self.insns = 0
        self.misaligned = []
        def chk(uc, access, addr, size, value, ud):
            if size in (2, 4) and addr % size:
                pc = uc.reg_read(UC_RISCV_REG_PC)
                if len(self.misaligned) < 20: self.misaligned.append((pc, addr, size, 'W' if access == 17 else 'R'))
        uc.hook_add(UC_HOOK_MEM_READ | UC_HOOK_MEM_WRITE, chk)

    # ---- peripheral callbacks (offset is relative to the mapped page)
    def _rd_sink(self, uc, off, size, ud): return 0
    def _wr_sink(self, uc, off, size, val, ud): pass
    def _rd_flashctl(self, uc, off, size, ud):
        raise Fail(f"internal FLASH controller read @+{off:#x} (bridge must never touch it)")
    def _wr_flashctl(self, uc, off, size, val, ud):
        raise Fail(f"internal FLASH controller write @+{off:#x} = {val:#x}")
    def _gpio_rd(self, g, off, size): return g.get(off, size)
    def _gpio_wr(self, base, g, off, size, val):
        if off == 0x10:                                   # BSHR
            o = g.u32(0x0C); o |= val & 0xFFFF; o &= ~(val >> 16); g.set(0x0C, 4, o)
        elif off == 0x14:                                 # BCR
            g.set(0x0C, 4, g.u32(0x0C) & ~val)
        elif off in (0x00, 0x04, 0x0C):
            g.set(off, size, val)
        elif off == 0x08:
            return                                         # INDR read-only
        else:
            raise Fail(f"GPIO {base:#x} write to unknown offset {off:#x}")
        out = g.u32(0x0C)
        if base == 0x40010800:
            self.flash.cs_change((out >> 4) & 1)
        if base == 0x40011000:
            if (out >> 1) & 1 and self.pc1_high_at is None: self.pc1_high_at = self.insns
            bl = (out >> 6) & 1
            if getattr(self, '_bl', None) is not None and bl != self._bl: self.pc6_toggles += 1
            self._bl = bl
    def _rd_p0(self, uc, off, size, ud):
        if 0x800 <= off < 0x820: return self._gpio_rd(self.gpio[0x40010800], off - 0x800, size)
        return 0                                           # AFIO / EXTI
    def _wr_p0(self, uc, off, size, val, ud):
        if 0x800 <= off < 0x820: self._gpio_wr(0x40010800, self.gpio[0x40010800], off - 0x800, size, val)
    def _rd_gpioc(self, uc, off, size, ud):
        if off < 0x20: return self._gpio_rd(self.gpio[0x40011000], off, size)
        raise Fail(f"read 0x40011{off:03x} (not GPIOC)")
    def _wr_gpioc(self, uc, off, size, val, ud):
        if off < 0x20: return self._gpio_wr(0x40011000, self.gpio[0x40011000], off, size, val)
        raise Fail(f"write 0x40011{off:03x} (not GPIOC)")
    def _rd_spi(self, uc, off, size, ud):
        if off >= 0x20: raise Fail(f"read 0x40013{off:03x} (USART1/other: bridge must not touch)")
        if off == 0x08:
            return 0x03 if self.spi.u16(0) & 0x40 else 0x02
        if off == 0x0C: return self.spi_out
        return self.spi.get(off, size)
    def _wr_spi(self, uc, off, size, val, ud):
        if off >= 0x20: raise Fail(f"write 0x40013{off:03x}")
        if off == 0x0C:
            if not (self.spi.u16(0) & 0x40): raise Fail("SPI DATAR write with SPE=0")
            cr = self.spi.u16(0)
            if (cr & 0x3) != 0x3 or not (cr & 0x4): raise Fail(f"SPI mode wrong CTLR1={cr:#x}")
            self.spi_out = self.flash.xfer(val & 0xFF); return
        self.spi.set(off, size, val)
    spi_out = 0xFF
    def _rd_rcc(self, uc, off, size, ud):
        v = self.rcc.get(off, size)
        if off == 0x00:
            c = self.rcc.u32(0)
            c &= ~((1 << 1) | (1 << 17) | (1 << 25))
            if c & 1: c |= 1 << 1
            if c & (1 << 16): c |= 1 << 17
            if c & (1 << 24): c |= 1 << 25
            v = c
        if off == 0x04:
            c = self.rcc.u32(4); sw = c & 3
            if sw == 2 and not (self.rcc.u32(0) & (1 << 24)): sw = 0
            v = (c & ~0xC) | (sw << 2)
        return v & ((1 << (8 * size)) - 1)
    def _wr_rcc(self, uc, off, size, val, ud):
        if off >= 0x30: raise Fail(f"RCC write @+{off:#x}")
        self.rcc.set(off, size, val)
        if off == 0x14: self.usb._update_conn(); self.hsdev._update_conn()
    def _rd_p23(self, uc, off, size, ud):
        if 0x400 <= off < 0x500:
            if not (self.rcc.u32(0x14) & (1 << 11)): raise Fail(f"USBHS read @+{off-0x400:#x} with its clock off (bus fault)")
            return self.hsdev.read(off - 0x400, size)
        if 0x800 <= off < 0x810: return 0
        raise Fail(f"read 0x40023{off:03x}")
    def _wr_p23(self, uc, off, size, val, ud):
        if 0x400 <= off < 0x500:
            if not (self.rcc.u32(0x14) & (1 << 11)): raise Fail(f"USBHS write @+{off-0x400:#x} with its clock off")
            self.hsdev.write(off - 0x400, size, val); return
        if 0x800 <= off < 0x810: return
        raise Fail(f"write 0x40023{off:03x}")
    def _rd_usb(self, uc, off, size, ud):
        self.mmio_reads += 1
        if off >= 0x60: raise Fail(f"USBFS read @+{off:#x}")
        return self.usb.read(off, size)
    def _wr_usb(self, uc, off, size, val, ud):
        if off >= 0x60: raise Fail(f"USBFS write @+{off:#x}")
        self.usb.write(off, size, val)
    def _rd_stk(self, uc, off, size, ud):
        if off == 0x04:                                     # SR: time passes when polled
            ctl = self.stk.u32(0)
            if ctl & 1:
                cnt = self.stk.get(0x08, 8); cmp_ = self.stk.get(0x10, 8)
                if ctl & 0x10:                              # down
                    cnt = max(0, cnt - 3000)
                    if cnt == 0: self.stk.b[4] |= 1
                else:
                    cnt += 3000
                    if cnt >= cmp_: self.stk.b[4] |= 1
                self.stk.set(0x08, 8, cnt)
        return self.stk.get(off, size)
    def _wr_stk(self, uc, off, size, val, ud):
        self.stk.set(off, size, val)
        if off == 0x00 and (val & 0x21) == 0x21:
            self.stk.set(0x08, 8, self.stk.get(0x10, 8) if val & 0x10 else 0)

    # ---- execution
    def run(self, n=4000):
        try:
            self.uc.emu_start(self.pc, 0xFFFFFFFF, count=n)
        except UcError as e:
            pc = self.uc.reg_read(UC_RISCV_REG_PC)
            raise Fail(f"CPU fault {e} at pc={pc:#x}")
        self.pc = self.uc.reg_read(UC_RISCV_REG_PC)
        self.insns += n
        trap = getattr(self, 'trap', None)
        if trap is not None and trap <= self.pc < trap + 4:
            raise Fail(f"firmware fell into trap_entry (CPU exception) at insn ~{self.insns}")

# ----------------------------------------------------------------------------- host
class Host:
    mps = 64
    def __init__(self, emu, dev):
        self.e, self.u = emu, dev
        self.addr = 0
        self.tog_in = {}
        self.tog_out = {}
    def wait(self, cond, what, budget=4000):
        for _ in range(budget):
            if cond(): return
            self.e.run()
        raise Fail(f"timeout waiting for {what}")
    def retry(self, fn, what, budget=600):
        for _ in range(budget):
            r = fn()
            if r not in ('NAK', ('NAK',)): return r
            self.e.run(1500)
        raise Fail(f"-110 equivalent: {what} NAKed forever")
    def reset(self):
        self.u.bus_reset(); self.addr = 0; self.tog_in = {}; self.tog_out = {}
        self.e.run(20000)
    def control(self, rt, rq, wv, wi, wl, data_out=None):
        pkt = struct.pack('<BBHHH', rt, rq, wv, wi, wl)
        r = self.retry(lambda: self.u.setup(self.addr, pkt), f"SETUP {rq:#x}")
        if r != 'ACK': raise Fail(f"SETUP {rq:#x} -> {r} (-71 equivalent)")
        self.e.run(3000)
        got = b''
        if rt & 0x80:
            pid = 1
            while True:
                r = self.retry(lambda: self.u.token_in(self.addr, 0), f"EP0 IN data of req {rq:#x}")
                if r[0] == 'STALL': return 'STALL'
                if r[0] != 'DATA': raise Fail(f"EP0 IN -> {r}")
                if r[1] != pid: raise Fail(f"EP0 data toggle wrong in req {rq:#x}: got DATA{r[1]} expected DATA{pid}")
                got += r[2]; pid ^= 1
                self.e.run(3000)
                if len(r[2]) < 64 or len(got) >= wl: break
            r = self.retry(lambda: self.u.token_out(self.addr, 0, 1, b''), "EP0 status OUT")
            if r != 'ACK': raise Fail(f"status OUT -> {r}")
            self.e.run(3000)
            return got
        r = self.retry(lambda: self.u.token_in(self.addr, 0), f"status IN of req {rq:#x}")
        if r[0] == 'STALL': return 'STALL'
        if r[0] != 'DATA' or r[1] != 1 or r[2] != b'': raise Fail(f"status IN of req {rq:#x} -> {r}")
        self.e.run(3000)
        return b''
    # ---- bulk
    def bulk_out(self, ep, data):
        for o in range(0, max(len(data), 1), self.mps):
            chunk = data[o:o + self.mps]
            pid = self.tog_out.get(ep, 0)
            r = self.retry(lambda: self.u.token_out(self.addr, ep, pid, chunk), f"bulk OUT ep{ep}")
            if r == 'STALL': return 'STALL'
            if r != 'ACK': raise Fail(f"bulk OUT -> {r}")
            self.tog_out[ep] = pid ^ 1
            self.e.run(3000)
        return 'ACK'
    def bulk_in(self, ep, n):
        got = b''
        while len(got) < n:
            r = self.retry(lambda: self.u.token_in(self.addr, ep), f"bulk IN ep{ep}", budget=3000)
            if r[0] == 'STALL': return got, True
            if r[0] != 'DATA': raise Fail(f"bulk IN -> {r}")
            exp = self.tog_in.get(ep, 0)
            if r[1] != exp: raise Fail(f"bulk IN toggle wrong: DATA{r[1]} expected DATA{exp}")
            self.tog_in[ep] = exp ^ 1
            if len(r[2]) > self.mps: raise Fail(f"bulk IN packet {len(r[2])} > wMaxPacketSize {self.mps}")
            got += r[2]
            self.e.run(2000)
            if len(r[2]) < self.mps: break
        return got, False
    def clear_halt(self, ep):
        self.control(0x02, 1, 0, ep, 0)
        if ep & 0x80: self.tog_in[ep & 0x7F] = 0
        else: self.tog_out[ep] = 0
    tag = 1
    def scsi(self, cdb, dlen, dir_in, data_out=b''):
        Host.tag += 1
        cbw = struct.pack('<IIIBBB', 0x43425355, Host.tag, dlen, 0x80 if dir_in else 0, 0, len(cdb)) + bytes(cdb).ljust(16, b'\0')
        if self.bulk_out(2, cbw) != 'ACK': raise Fail("CBW stalled")
        data = b''
        if dlen and dir_in:
            data, stalled = self.bulk_in(1, dlen)
            if stalled: self.clear_halt(0x81)
        elif dlen:
            if self.bulk_out(2, data_out) == 'STALL': self.clear_halt(0x02)
        csw, stalled = self.bulk_in(1, 13)
        if stalled:
            self.clear_halt(0x81); csw, stalled = self.bulk_in(1, 13)
        if len(csw) != 13: raise Fail(f"CSW length {len(csw)}")
        sig, tag, res, st = struct.unpack('<IIIB', csw)
        if sig != 0x53425355 or tag != Host.tag: raise Fail(f"bad CSW sig={sig:#x} tag={tag} (want {Host.tag})")
        return data, st, res

# ----------------------------------------------------------------------------- scenario
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('image'); ap.add_argument('--rw', action='store_true')
    ap.add_argument('--scenario', default='hs_boot', choices=['hs_boot', 'd8c_fs', 'fs_only', 'cold'])
    ap.add_argument('--link', default='fs', choices=['fs', 'hs'], help='USBHS link capability (meter fell back to FS)')
    ap.add_argument('--lenient', action='store_true')
    ap.add_argument('--elf', help='ELF for symbol lookup (trap_entry)')
    a = ap.parse_args()
    e = Emu(a.image, a.scenario, ro_image=not a.rw, strict=not a.lenient, link_hs=(a.link == 'hs'))
    dev = e.hsdev if a.scenario == 'hs_boot' else e.usb
    if a.elf:
        import subprocess
        for line in subprocess.run(['llvm-nm', a.elf], capture_output=True, text=True).stdout.splitlines():
            p = line.split()
            if len(p) == 3 and p[2] == 'trap_entry': e.trap = int(p[0], 16)
    h = Host(e, dev)
    step = lambda s: print(f"  [ok] {s}")
    mode = f"{a.scenario}{' link=' + a.link if a.scenario == 'hs_boot' else ''}{' lenient' if a.lenient else ' strict'}{' RW' if a.rw else ' RO'}"
    print(f"== {a.image}  ({mode})")
    try:
        for _ in range(50):
            e.run(2000)
            if e.pc1_high_at is not None: break
        if e.pc1_high_at is None: raise Fail("power latch PC1 not driven high at start")
        step(f"power latch PC1 high after ~{e.pc1_high_at} insns")
        boot_conn = dev.connected
        h.wait(lambda: dev.disconnects > 0 or not boot_conn, "bootloader USB session to be dropped")
        h.wait(lambda: dev.connected, "device pull-up (connect)", budget=20000)
        if a.scenario == 'hs_boot' and e.usb.connected:
            raise Fail("USBFS pull-up enabled although the connector is on USBHS")
        if a.scenario == 'hs_boot':
            ctl = dev.r.u8(0)
            # conformance with the bootloader that is proven on this board: DMA_EN|INT_BUSY|SPEED_HIGH|PU
            if ctl & 0x60 != 0x20:
                raise Fail(f"USBHS CONTROL speed bits {ctl & 0x60:#x}: bootloader (proven on this board) uses SPEED_HIGH")
            if dev.r.u8(1) & 0x10 == 0:
                raise Fail("USBHS HOST_CTRL.PHY_SUSPENDM not set (PHY suspended)")
            step(f"USBHS CONTROL={ctl:#04x} HOST_CTRL={dev.r.u8(1):#04x} - same init as the bootloader")
        step(f"detached from bootloader session, re-attached; backlight toggles so far: {e.pc6_toggles}")
        if a.scenario != 'cold':
            now = (e.rcc.u32(0), e.rcc.u32(4), e.rcc.u32(0x2C))
            if now != e.boot_clock:
                raise Fail(f"bootloader clock tree modified: before {[hex(x) for x in e.boot_clock]} after {[hex(x) for x in now]}")
            step("bootloader's working USB/PLL clock tree untouched")
        else:
            step("cold start: own clock tree (USB 48 MHz accuracy NOT verifiable in emulation)")
        if a.scenario in ('d8c_fs', 'fs_only') and e.hs.u8(0) & 0x10:
            raise Fail("USBHS pull-up enabled although the bootloader only used USBFS")
        if a.scenario == 'd8c_fs':
            step("USBHS left alone (its clock only feeds the USBFS 48 MHz PHY PLL)")
        dropped = [x for x in dev.log if x[0] == 'dma-write-dropped']
        if dropped and not a.lenient:
            raise Fail(f"USBFS DMA address written before DMA_EN ({len(dropped)} writes dropped)")
        # ---- Linux-style enumeration
        h.reset()
        d = h.control(0x80, 6, 0x0100, 0, 64)
        if len(d) != 18 or d[0] != 18 or d[1] != 1: raise Fail(f"device descriptor (64) wrong: {d.hex()}")
        step(f"GET_DESCRIPTOR(device,64) -> {len(d)} bytes, VID:PID {d[9]:02x}{d[8]:02x}:{d[11]:02x}{d[10]:02x}")
        h.reset()
        h.control(0x00, 5, 7, 0, 0); h.addr = 7
        step("SET_ADDRESS(7) and address applied after status stage")
        d = h.control(0x80, 6, 0x0100, 0, 18); assert len(d) == 18
        c = h.control(0x80, 6, 0x0200, 0, 9)
        tot = c[2] | c[3] << 8
        c = h.control(0x80, 6, 0x0200, 0, tot)
        if len(c) != tot or c[9 + 5] != 0x08 or c[9 + 6] != 0x06 or c[9 + 7] != 0x50:
            raise Fail(f"config descriptor wrong: {c.hex()}")
        h.mps = c[9 + 9 + 4] | c[9 + 9 + 5] << 8
        if a.scenario == 'hs_boot':
            want = 512 if dev.speed_hs() else 64
            if h.mps != want: raise Fail(f"bulk wMaxPacketSize {h.mps} but link is {'HS' if dev.speed_hs() else 'FS'} (need {want})")
        step(f"config descriptor {tot} bytes: MSC / SCSI / BOT, bulk MPS {h.mps}")
        for idx in (0, 1, 2, 3):
            s = h.control(0x80, 6, 0x0300 | idx, 0x0409, 255)
            txt = s[2:].decode('utf-16le', 'replace') if idx else s.hex()
            step(f"string {idx}: {txt}")
        q = h.control(0x80, 6, 0x0600, 0, 10)
        if a.scenario == 'hs_boot':
            if q == 'STALL' or len(q) != 10 or q[1] != 6: raise Fail(f"device qualifier from HS-capable controller wrong: {q}")
            step("device qualifier returned (HS-capable controller), as WCH's")
        else:
            if q != 'STALL': raise Fail("device qualifier should STALL on the FS-only controller")
            step("device qualifier STALLs (USBFS is full-speed only)")
        h.control(0x00, 9, 1, 0, 0)
        step("SET_CONFIGURATION(1)")
        lun = h.control(0xA1, 0xFE, 0, 0, 1)
        if lun != b'\x00': raise Fail(f"GET_MAX_LUN -> {lun}")
        step("GET_MAX_LUN = 0")
        # ---- SCSI
        d, st, res = h.scsi([0x12, 0, 0, 0, 36, 0], 36, True)
        if st or d[8:16] != b'FNIRSI  ': raise Fail(f"INQUIRY st={st} {d!r}")
        step(f"INQUIRY: '{d[8:16].decode()}' '{d[16:32].decode()}'")
        d, st, res = h.scsi([0, 0, 0, 0, 0, 0], 0, False)
        if st: raise Fail("TEST UNIT READY failed (flash not detected?)")
        step("TEST UNIT READY")
        d, st, res = h.scsi([0x25] + [0] * 9, 8, True)
        last, bs = struct.unpack('>II', d)
        if bs != 4096 or last != FLASH_SIZE // 4096 - 1: raise Fail(f"READ CAPACITY last={last} bs={bs}")
        step(f"READ CAPACITY: {last + 1} x {bs} B = {(last + 1) * bs >> 20} MiB")
        d, st, res = h.scsi([0x1A, 0, 0x3F, 0, 192, 0], 192, True)
        wp = d[2] & 0x80
        if (not a.rw) != bool(wp): raise Fail(f"MODE SENSE WP={wp} in {'RW' if a.rw else 'RO'} image")
        step(f"MODE SENSE: write-protect {'ON' if wp else 'off'} (residue {res})")
        for lba, cnt in ((0, 1), (1234, 2), (FLASH_SIZE // 4096 - 1, 1)):
            cdb = [0x28, 0] + list(struct.pack('>I', lba)) + [0] + list(struct.pack('>H', cnt)) + [0]
            d, st, res = h.scsi(cdb, cnt * 4096, True)
            want = bytes(e.flash.mem[lba * 4096:(lba + cnt) * 4096])
            if st or d != want:
                bad = next((i for i in range(min(len(d), len(want))) if d[i] != want[i]), None)
                raise Fail(f"READ(10) lba={lba} cnt={cnt}: status={st} len={len(d)} first mismatch at {bad}")
            step(f"READ(10) LBA {lba} x{cnt}: {len(d)} bytes match flash contents")
        if not a.rw:
            cdb = [0x2A, 0, 0, 0, 0, 5, 0, 0, 1, 0]
            d, st, res = h.scsi(cdb, 4096, False, data_out=b'\x55' * 4096)
            if st != 1: raise Fail("WRITE(10) on RO image did not fail")
            s, _, _ = h.scsi([0x03, 0, 0, 0, 18, 0], 18, True)
            if (s[2] & 0xF, s[12]) != (7, 0x27): raise Fail(f"sense after WP write {s.hex()}")
            if e.flash.erases or e.flash.programs: raise Fail("flash modified")
            step("WRITE(10) rejected: DATA PROTECT 07/27, flash untouched")
        else:
            payload = bytes((i * 13 + 7) & 0xFF for i in range(8192))
            cdb = [0x2A, 0, 0, 0, 0, 9, 0, 0, 2, 0]
            d, st, res = h.scsi(cdb, 8192, False, data_out=payload)
            if st: raise Fail(f"WRITE(10) RW failed status {st}")
            if bytes(e.flash.mem[9 * 4096:11 * 4096]) != payload: raise Fail("flash content after write wrong")
            cdb = [0x28, 0, 0, 0, 0, 9, 0, 0, 2, 0]
            d, st, res = h.scsi(cdb, 8192, True)
            if d != payload: raise Fail("readback after write wrong")
            step(f"WRITE(10) 2 blocks: {e.flash.erases} erases, {e.flash.programs} page programs, verified")
        d, st, res = h.scsi([0xA1] + [0] * 11, 512, True)
        if st != 1: raise Fail("unknown opcode should fail")
        step("unknown opcode -> STALL + CHECK CONDITION, recovered via CLEAR_FEATURE")
        d, st, res = h.scsi([0, 0, 0, 0, 0, 0], 0, False)
        if st: raise Fail("TUR after error recovery failed")
        step("device healthy after error recovery")
        print(f"  backlight toggles: {e.pc6_toggles}, emulated instructions: ~{e.insns:,}")
        if e.misaligned:
            for m in e.misaligned: print(f"  MISALIGNED {m[3]} pc={m[0]:#x} addr={m[1]:#x} size={m[2]}")
            raise Fail(f"{len(e.misaligned)}+ misaligned accesses (QingKe may trap)")
        print("  no misaligned accesses")
        print("RESULT: PASS")
        return 0
    except Fail as ex:
        print(f"  [FAIL] {ex}")
        print(f"  pc={e.pc:#x} insns~{e.insns:,} fs.log={e.usb.log[:4]} hs.log={e.hsdev.log[:4]}")
        print("RESULT: FAIL")
        return 1

if __name__ == '__main__':
    sys.exit(main())
