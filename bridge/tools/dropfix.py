#!/usr/bin/env python3
"""
Repair the bootloader's drop volume (p1) and place a firmware file on it, offline.

Why: p1's FAT says 400 sectors from LBA 63 (to LBA 462), but the bootloader reports a
400-block disk, so Linux truncates p1 at LBA 399 and goes read-only whenever the FAT
touches the hidden tail. The bootloader itself does not bounds-check, so raw SCSI reaches it.

  sudo python3 -I dropfix.py FIRMWARE.bin            # dry run: shows what would change
  sudo python3 -I dropfix.py FIRMWARE.bin --write    # write + read-back verify
  sudo python3 -I dropfix.py --undo SAVED_P1.img --write

Writes only LBA 64..462 (p1 minus its boot sector). Saves the current p1 to backup/ first.
"""
import hashlib, os, shutil, subprocess, sys, tempfile, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import flashdump as fd
import flashwrite as fw

BS, P1, P1_LEN = 4096, 63, 400
WRITABLE = range(P1, P1 + P1_LEN)
BOOT_OK_BYTES = {37} | set(range(43, 54))   # FAT12 BPB: dirty flag, volume label (cosmetic)
ENV = dict(os.environ, MTOOLS_SKIP_CHECK='1')

def read_p1(f):
    return b''.join(fd.read_blocks(f, P1 + i) for i in range(P1_LEN))

def write_p1_blocks(f, cur, new):
    todo = [i for i in range(P1_LEN) if cur[i * BS:(i + 1) * BS] != new[i * BS:(i + 1) * BS]]
    if any(P1 + i not in WRITABLE for i in todo): sys.exit("would write outside p1 - refusing")
    bad = [k for k in range(BS) if cur[k] != new[k] and k not in BOOT_OK_BYTES]
    if bad: sys.exit(f"boot sector would change at offsets {bad[:8]} (only dirty flag/label allowed) - refusing")
    return todo

def main():
    args = [a for a in sys.argv[1:] if not a.startswith('--')]
    write = '--write' in sys.argv
    dev = fd.find_device(None)
    f = os.open(dev, os.O_RDWR)
    cur = read_p1(f)
    stamp = time.strftime('%Y%m%d-%H%M%S')
    save = os.path.join(fw.ROOT, 'backup', f'p1_before_dropfix_{stamp}.img')
    open(save, 'wb').write(cur); fd.fix_owner(save)
    print(f"saved current p1 ({len(cur)} bytes) to {save}")
    if '--undo' in sys.argv:
        new = open(args[0], 'rb').read()
        if len(new) != len(cur): sys.exit("undo image has the wrong size")
    else:
        firmware = args[0]
        name = os.path.basename(firmware)
        if len(name) > 24: sys.exit(f"'{name}' is {len(name)} chars; the bootloader refuses long names (keep <= 24)")
        with tempfile.TemporaryDirectory() as t:
            img = os.path.join(t, 'p1.fat'); open(img, 'wb').write(cur)
            for attempt in range(4):                      # fsck until clean (SVI needs two passes)
                r = subprocess.run(['fsck.fat', '-a', '-w', img], capture_output=True, text=True)
                if subprocess.run(['fsck.fat', '-n', img], capture_output=True).returncode == 0: break
            else:
                sys.exit("fsck could not make the drop volume clean offline - refusing")
            print(f"fsck.fat (offline, full 400 sectors): clean after {attempt + 1} pass(es)")
            for ent in subprocess.run(['mdir', '-b', '-i', img, '::/'], env=ENV, capture_output=True, text=True).stdout.split():
                if ent.lower().endswith(('.bin', '.rec')):     # old firmware files + fsck's recovered fragments
                    subprocess.run(['mdel', '-i', img, ent], env=ENV, check=True)
            subprocess.run(['mcopy', '-i', img, firmware, f'::/{name}'], env=ENV, check=True)
            back = os.path.join(t, 'back.bin')
            subprocess.run(['mcopy', '-n', '-i', img, f'::/{name}', back], env=ENV, check=True)
            if open(back, 'rb').read() != open(firmware, 'rb').read(): sys.exit("offline verification of the copied file failed")
            r = subprocess.run(['fsck.fat', '-n', img], capture_output=True, text=True)
            if r.returncode: sys.exit(f"repaired image still has problems:\n{r.stdout}")
            new = open(img, 'rb').read()
            print(f"offline image: fsck clean, '{name}' verified (sha256 {hashlib.sha256(open(firmware,'rb').read()).hexdigest()[:12]}...)")
    todo = write_p1_blocks(f, cur, new)
    print(f"{len(todo)} of {P1_LEN} p1 blocks differ")
    if not write:
        print("dry run - add --write to program them"); return
    for i in todo:
        lba = P1 + i
        want = new[i * BS:(i + 1) * BS]
        fw.scsi_out(f, [0x2A, 0] + list(lba.to_bytes(4, 'big')) + [0, 0, 1, 0], want)
        if fd.read_blocks(f, lba) != want: sys.exit(f"READ-BACK MISMATCH at LBA {lba} - undo with: --undo {save} --write")
    print(f"RESULT: {len(todo)} blocks written and verified. Undo: sudo python3 -I {os.path.abspath(__file__)} --undo {save} --write")

if __name__ == '__main__':
    main()
