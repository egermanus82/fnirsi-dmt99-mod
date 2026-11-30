"""Pad a bridge image to the stock V2.4 file size with 0xFF (what the bootloader expects to receive)."""
import sys
STOCK = 135096
d = open(sys.argv[1], 'rb').read()
assert len(d) < STOCK, "image too large for the app slot budget"
assert d[:4] == bytes.fromhex('6f000004'), "entry is not 'j reset' - wrong link address?"
open(sys.argv[2], 'wb').write(d + b'\xff' * (STOCK - len(d)))
print(f"{sys.argv[2]}: {len(d)} code bytes, padded to {STOCK}")
