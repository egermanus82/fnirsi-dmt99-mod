#!/usr/bin/env python3
"""
READ-ONLY raw reader for the DMT-99 bootloader's USB drive (WCH 1a86:fe10 "CH30xUDisk").

The bootloader exposes 400 x 4 KiB blocks, but its partition table describes the whole
16 MiB W25Q128 asset flash. If its READ(10) handler does not bounds-check, blocks past 400
return the rest of the chip - giving a full backup without flashing anything.

Safety:
  * Only INQUIRY (0x12), READ CAPACITY(10) (0x25) and READ(10) (0x28) can be sent;
    any other opcode raises before reaching the kernel. Nothing is ever written.
  * Refuses to run unless the block device belongs to USB 1a86:fe10 ("USB Special Disk").

Usage (needs root for SG_IO):
  sudo python3 -I flashdump.py probe [/dev/sdX]
  sudo python3 -I flashdump.py dump  [/dev/sdX] [--blocks 2048] [--start LBA] [--chunk 1] [--out PATH]
"""
import ctypes, fcntl, glob, hashlib, os, struct, sys, time

SG_IO = 0x2285
SG_DXFER_FROM_DEV = -3
ALLOWED = {0x12, 0x25, 0x28}
BS = 4096

class SgIoHdr(ctypes.Structure):
    _fields_ = [
        ("interface_id", ctypes.c_int), ("dxfer_direction", ctypes.c_int),
        ("cmd_len", ctypes.c_ubyte), ("mx_sb_len", ctypes.c_ubyte), ("iovec_count", ctypes.c_ushort),
        ("dxfer_len", ctypes.c_uint), ("dxferp", ctypes.c_void_p), ("cmdp", ctypes.c_void_p),
        ("sbp", ctypes.c_void_p), ("timeout", ctypes.c_uint), ("flags", ctypes.c_uint),
        ("pack_id", ctypes.c_int), ("usr_ptr", ctypes.c_void_p),
        ("status", ctypes.c_ubyte), ("masked_status", ctypes.c_ubyte), ("msg_status", ctypes.c_ubyte),
        ("sb_len_wr", ctypes.c_ubyte), ("host_status", ctypes.c_ushort), ("driver_status", ctypes.c_ushort),
        ("resid", ctypes.c_int), ("duration", ctypes.c_uint), ("info", ctypes.c_uint),
    ]

class ScsiError(Exception):
    pass

def scsi_in(fd, cdb, length, timeout_ms=8000):
    cdb = bytes(cdb)
    if cdb[0] not in ALLOWED:
        raise RuntimeError(f"opcode {cdb[0]:#x} is not allowed (read-only tool)")
    buf = ctypes.create_string_buffer(length)
    cmd = ctypes.create_string_buffer(cdb, len(cdb))
    sense = ctypes.create_string_buffer(32)
    h = SgIoHdr(interface_id=ord('S'), dxfer_direction=SG_DXFER_FROM_DEV, cmd_len=len(cdb),
                mx_sb_len=32, dxfer_len=length, dxferp=ctypes.cast(buf, ctypes.c_void_p),
                cmdp=ctypes.cast(cmd, ctypes.c_void_p), sbp=ctypes.cast(sense, ctypes.c_void_p),
                timeout=timeout_ms)
    fcntl.ioctl(fd, SG_IO, h)
    if h.status or h.host_status or h.driver_status:
        sb = sense.raw[:h.sb_len_wr]
        key = (sb[2] & 0xF, sb[12], sb[13]) if len(sb) > 13 else None
        raise ScsiError(f"status={h.status:#x} host={h.host_status} driver={h.driver_status} sense={key}")
    return buf.raw[:length - h.resid]

def read_blocks(fd, lba, n=1):
    return scsi_in(fd, [0x28, 0] + list(struct.pack('>I', lba)) + [0] + list(struct.pack('>H', n)) + [0], n * BS)

def find_device(arg):
    cands = [arg] if arg else sorted(glob.glob('/dev/sd?'))
    for dev in cands:
        name = os.path.basename(dev)
        sysdev = os.path.realpath(f'/sys/block/{name}/device')
        p = sysdev
        vid = pid = None
        while p != '/':
            if os.path.exists(os.path.join(p, 'idVendor')):
                vid = open(os.path.join(p, 'idVendor')).read().strip()
                pid = open(os.path.join(p, 'idProduct')).read().strip()
                break
            p = os.path.dirname(p)
        model = open(f'/sys/block/{name}/device/model').read().strip() if os.path.exists(f'/sys/block/{name}/device/model') else ''
        if vid == '1a86' and pid == 'fe10' and 'Special Disk' in model:
            return dev
    sys.exit("DMT-99 bootloader drive (1a86:fe10 'USB Special Disk') not found. Is the meter in update mode?")

def classify(b, b0):
    if b == b0: return "identical to block 0 (address wrap)"
    if b.count(0xFF) == len(b): return "all 0xFF (erased flash)"
    if b.count(0) == len(b): return "all zero"
    tags = []
    if b.find(b'\xff\xd8\xff') >= 0: tags.append("JPEG SOI marker")
    if b.find(b'JFIF') >= 0 or b.find(b'Exif') >= 0: tags.append("JFIF/Exif")
    if b[510:512] == b'\x55\xaa': tags.append("boot-sector signature")
    if any(b[i:i+3] in (b'JPG', b'jpg') for i in range(8, len(b), 32)): tags.append("FAT dir entries (*.JPG)")
    return ", ".join(tags) if tags else "non-trivial data"

def main():
    if len(sys.argv) < 2 or sys.argv[1] not in ('probe', 'dump'):
        sys.exit(__doc__)
    mode = sys.argv[1]
    args = [a for a in sys.argv[2:] if not a.startswith('--')]
    dev = find_device(args[0] if args else None)
    blocks = 2048
    out = None
    if '--blocks' in sys.argv: blocks = int(sys.argv[sys.argv.index('--blocks') + 1])
    if '--out' in sys.argv: out = sys.argv[sys.argv.index('--out') + 1]
    fd = os.open(dev, os.O_RDONLY)
    inq = scsi_in(fd, [0x12, 0, 0, 0, 36, 0], 36)
    cap = scsi_in(fd, [0x25] + [0] * 9, 8)
    last, bsz = struct.unpack('>II', cap)
    print(f"device {dev}: '{inq[8:16].decode(errors='replace').strip()}' '{inq[16:32].decode(errors='replace').strip()}'"
          f"  reported {last + 1} x {bsz} B")
    if bsz != BS: sys.exit(f"unexpected block size {bsz}")
    b0 = read_blocks(fd, 0)
    if mode == 'probe':
        pt = [struct.unpack_from('<BBBBBBBBII', b0, 446 + 16 * i) for i in range(4)]
        for i, e in enumerate(pt):
            if e[4]: print(f"  MBR p{i+1}: type {e[4]:#04x} start {e[8]} size {e[9]} (x{bsz} B = {e[8]*bsz/1048576:.2f} MiB .. {(e[8]+e[9])*bsz/1048576:.2f} MiB)")
        for lba in (1, 2, 399, 400, 401, 512, 1024, 2048, 3200, 3704, 4095):
            try:
                b = read_blocks(fd, lba)
                print(f"  LBA {lba:5d}: {len(b)} bytes, {classify(b, b0)}  sha1={hashlib.sha1(b).hexdigest()[:12]}")
            except ScsiError as e:
                print(f"  LBA {lba:5d}: REJECTED {e}")
        return
    # default next to the project, independent of $HOME (sudo makes ~ expand to /root)
    out = out or os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
                              'backup', 'w25q_full_via_bootloader.img')
    os.makedirs(os.path.dirname(out), exist_ok=True)
    start = int(sys.argv[sys.argv.index('--start') + 1]) if '--start' in sys.argv else 0
    chunk = int(sys.argv[sys.argv.index('--chunk') + 1]) if '--chunk' in sys.argv else 1
    if blocks > 2048: sys.exit("refusing to read past LBA 2047: the chip is 8 MiB (addresses wrap at 2048)")
    if start:
        have = os.path.getsize(out) if os.path.exists(out) else 0
        if have != start * BS: sys.exit(f"--start {start} needs {out} to hold exactly {start * BS} bytes (has {have})")
    t0 = time.time()
    lba = start
    try:
        with open(out, 'ab' if start else 'wb') as f:
            while lba < blocks:
                n = min(chunk, blocks - lba)
                d = read_blocks(fd, lba, n)
                if len(d) != n * BS: raise ScsiError(f"short read {len(d)}")
                f.write(d); f.flush()
                lba += n
                if lba % 64 == 0 or lba == blocks:
                    el = time.time() - t0
                    print(f"\r  {lba}/{blocks} blocks ({lba * BS >> 10} KiB)  {el:5.1f}s", end='', flush=True)
    except (ScsiError, OSError) as e:
        print(f"\n  stopped at LBA {lba}: {e}")
        print(f"  partial image kept ({lba * BS} bytes). Re-enter update mode, then resume with:")
        print(f"    sudo python3 -I {os.path.abspath(sys.argv[0])} dump --blocks {blocks} --start {lba}")
        fix_owner(out)
        sys.exit(2)
    fix_owner(out)
    h = hashlib.sha256(open(out, 'rb').read()).hexdigest()
    print(f"\nwrote {out}  {os.path.getsize(out)} bytes  sha256={h}")

def fix_owner(path):
    import pwd
    if not os.path.exists(path): return
    uid = int(os.environ.get('SUDO_UID') or os.environ.get('PKEXEC_UID') or os.getuid())
    gid = int(os.environ.get('SUDO_GID') or pwd.getpwuid(uid).pw_gid)
    os.chown(path, uid, gid)

if __name__ == '__main__':
    main()
