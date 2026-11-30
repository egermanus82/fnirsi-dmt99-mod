#!/usr/bin/env python3
"""
Build a new asset partition (p2) image for the DMT-99 W25Q64 from validated JPEGs.

  python3 build_p2.py PACK_DIR OUT_P2.fat

- Starts from the stock p2 carved out of the verified 8 MiB backup (same FAT12 geometry,
  4 KiB sectors, same boot sector -> flashwrite.py accepts it).
- Overwrites / adds every file from PACK_DIR at the same relative path (mtools, LFN kept).
- Verifies: fsck.fat -n clean, every packed file reads back byte-identical, every stock file
  NOT in the pack is still byte-identical, boot sector unchanged.
"""
import hashlib, os, shutil, subprocess, sys, tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BACKUP = os.path.join(ROOT, 'backup', 'w25q_full_via_bootloader.img')
BACKUP_SHA = '3aa3881eca902873f7426d91d27c0114404b4e58b38c44b3dd667ebc8788cd24'
BS, P2, P2_LEN = 4096, 463, 2048 - 463
ENV = dict(os.environ, MTOOLS_SKIP_CHECK='1', MTOOLS_NO_VFAT='0')

def m(*args, check=True):
    r = subprocess.run(list(args), env=ENV, capture_output=True, text=True)
    if check and r.returncode: sys.exit(f"{' '.join(args)} failed:\n{r.stderr}")
    return r

def tree(base):
    out = {}
    for dp, _, fs in os.walk(base):
        for f in fs:
            p = os.path.join(dp, f); out[os.path.relpath(p, base)] = open(p, 'rb').read()
    return out

def main():
    pack, dst = sys.argv[1], sys.argv[2]
    img = open(BACKUP, 'rb').read()
    if hashlib.sha256(img).hexdigest() != BACKUP_SHA: sys.exit("backup hash mismatch")
    stock_p2 = img[P2 * BS:(P2 + P2_LEN) * BS]
    with tempfile.TemporaryDirectory() as t:
        work = os.path.join(t, 'p2.fat'); open(work, 'wb').write(stock_p2)
        stock_dir = os.path.join(t, 'stock'); os.mkdir(stock_dir)
        m('mcopy', '-s', '-n', '-i', work, '::/', stock_dir + '/')
        stock = {k: v for k, v in tree(stock_dir).items() if not k.startswith('System Volume')}
        new = tree(pack)
        dirs = sorted({os.path.dirname(k) for k in new if os.path.dirname(k)}, key=len)
        for d in dirs:                                   # create missing folders (e.g. new languages)
            parts = d.split('/')
            for i in range(1, len(parts) + 1):
                sub = '/'.join(parts[:i])
                if m('mdir', '-i', work, f'::/{sub}', check=False).returncode:
                    m('mmd', '-i', work, f'::/{sub}')
        for rel in sorted(new):
            m('mcopy', '-o', '-i', work, os.path.join(pack, rel), f'::/{rel}')
        r = subprocess.run(['fsck.fat', '-n', work], capture_output=True, text=True)
        if r.returncode not in (0,): sys.exit(f"fsck.fat reports problems:\n{r.stdout}\n{r.stderr}")
        back_dir = os.path.join(t, 'back'); os.mkdir(back_dir)
        m('mcopy', '-s', '-n', '-i', work, '::/', back_dir + '/')
        back = tree(back_dir)
        bad = [k for k, v in new.items() if back.get(k) != v]
        kept_bad = [k for k, v in stock.items() if k not in new and back.get(k) != v]
        if bad or kept_bad: sys.exit(f"verification failed: {len(bad)} new mismatches {bad[:3]}, {len(kept_bad)} stock changed {kept_bad[:3]}")
        built = open(work, 'rb').read()
        if built[:BS] != stock_p2[:BS]: sys.exit("boot sector changed - refusing")
        if len(built) != len(stock_p2): sys.exit("size changed - refusing")
        shutil.copy(work, dst)
    changed = sum(1 for i in range(P2_LEN) if built[i * BS:(i + 1) * BS] != stock_p2[i * BS:(i + 1) * BS])
    print(f"wrote {dst}: {len(new)} files installed ({len(new) - len(set(new) & set(stock))} new), "
          f"{len(stock) - len(set(new) & set(stock))} stock files untouched, fsck clean, all files verified; "
          f"{changed} of {P2_LEN} blocks differ from stock  sha256={hashlib.sha256(built).hexdigest()[:16]}")

if __name__ == '__main__':
    main()
