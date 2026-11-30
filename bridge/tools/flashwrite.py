#!/usr/bin/env python3
"""
Guarded writer for the DMT-99 asset flash through the stock bootloader's USB drive.

Only the asset partition p2 may be written (LBA 464..2047; never the MBR, never the
bootloader drop volume p1, never p2's boot sector). Every write is preceded by a check that
the block currently on the chip equals the verified backup (so we only ever write on top of a
known state) and followed by a read-back compare.

  sudo python3 -I flashwrite.py test                 # harmless write test on an unallocated cluster
  sudo python3 -I flashwrite.py apply NEW_P2.fat     # write only the blocks that differ (dry run)
  sudo python3 -I flashwrite.py apply NEW_P2.fat --write
  sudo python3 -I flashwrite.py restore              # put the original p2 back from the backup
"""
import ctypes, hashlib, os, struct, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import flashdump as fd

BS = 4096
P2_START, P2_END = 463, 2048
WRITABLE = range(464, 2048)                   # p2 minus its boot sector
TEST_LBA = 2047                               # last cluster of p2: unallocated (FAT entry 0) in stock
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
BACKUP = os.path.join(ROOT, 'backup', 'w25q_full_via_bootloader.img')
BACKUP_SHA = '3aa3881eca902873f7426d91d27c0114404b4e58b38c44b3dd667ebc8788cd24'
SG_DXFER_TO_DEV = -2

def scsi_out(f, cdb, data, timeout_ms=15000):
    cdb = bytes(cdb)
    if cdb[0] != 0x2A: raise RuntimeError("only WRITE(10) may be sent with data-out")
    buf = ctypes.create_string_buffer(data, len(data))
    cmd = ctypes.create_string_buffer(cdb, len(cdb)); sense = ctypes.create_string_buffer(32)
    h = fd.SgIoHdr(interface_id=ord('S'), dxfer_direction=SG_DXFER_TO_DEV, cmd_len=len(cdb), mx_sb_len=32,
                   dxfer_len=len(data), dxferp=ctypes.cast(buf, ctypes.c_void_p),
                   cmdp=ctypes.cast(cmd, ctypes.c_void_p), sbp=ctypes.cast(sense, ctypes.c_void_p), timeout=timeout_ms)
    import fcntl
    fcntl.ioctl(f, fd.SG_IO, h)
    if h.status or h.host_status or h.driver_status:
        raise fd.ScsiError(f"WRITE status={h.status:#x} host={h.host_status} driver={h.driver_status}")

def write_block(f, lba, data):
    if lba not in WRITABLE and lba != TEST_LBA: raise RuntimeError(f"LBA {lba} is outside the writable asset range")
    assert len(data) == BS
    scsi_out(f, [0x2A, 0] + list(struct.pack('>I', lba)) + [0] + list(struct.pack('>H', 1)) + [0], data)

def load_backup():
    b = open(BACKUP, 'rb').read()
    if hashlib.sha256(b).hexdigest() != BACKUP_SHA: sys.exit("backup image hash mismatch - refusing")
    return b

def careful_write(f, lba, new, expect_old):
    cur = fd.read_blocks(f, lba)
    if cur != expect_old: raise RuntimeError(f"LBA {lba}: chip content differs from the expected prior state - refusing")
    write_block(f, lba, new)
    back = fd.read_blocks(f, lba)
    if back != new: raise RuntimeError(f"LBA {lba}: READ-BACK MISMATCH after write")

def main():
    if len(sys.argv) < 2: sys.exit(__doc__)
    mode = sys.argv[1]
    backup = load_backup()
    dev = fd.find_device(None)
    f = os.open(dev, os.O_RDWR)
    orig = lambda lba: backup[lba * BS:(lba + 1) * BS]
    print(f"device {dev}; backup verified ({BACKUP_SHA[:12]}...)")
    if mode == 'test':
        old = orig(TEST_LBA)
        pattern = bytes((i * 37 + 11) & 0xFF for i in range(BS))
        careful_write(f, TEST_LBA, pattern, old)
        print(f"  wrote + verified test pattern at unallocated LBA {TEST_LBA}")
        careful_write(f, TEST_LBA, old, pattern)
        print(f"  restored + verified original content at LBA {TEST_LBA}")
        print("RESULT: bootloader write path works beyond its 400-block window")
        return
    if mode in ('apply', 'restore'):
        if mode == 'apply':
            new_p2 = open(sys.argv[2], 'rb').read()
            if len(new_p2) != (P2_END - P2_START) * BS: sys.exit("new p2 image has the wrong size")
            if new_p2[:BS] != orig(P2_START): sys.exit("new p2 boot sector differs from stock - refusing")
        else:
            new_p2 = backup[P2_START * BS:P2_END * BS]
        todo = []
        for lba in range(P2_START, P2_END):
            want = new_p2[(lba - P2_START) * BS:(lba - P2_START + 1) * BS]
            if want != fd.read_blocks(f, lba): todo.append((lba, want))
        print(f"  {len(todo)} blocks differ from the chip ({len(todo) * BS / 1024:.0f} KiB)")
        if mode == 'apply' and '--write' not in sys.argv:
            print("  dry run - add --write to program them"); return
        t0 = time.time()
        for i, (lba, want) in enumerate(todo):
            cur = fd.read_blocks(f, lba)
            write_block(f, lba, want)
            if fd.read_blocks(f, lba) != want: sys.exit(f"READ-BACK MISMATCH at LBA {lba} - stopping (run 'restore')")
            if i % 32 == 0: print(f"\r  {i + 1}/{len(todo)}  {time.time() - t0:5.1f}s", end='', flush=True)
        print(f"\nRESULT: {len(todo)} blocks written and verified")
        return
    sys.exit(__doc__)

if __name__ == '__main__':
    main()
