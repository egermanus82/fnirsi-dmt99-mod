# Installing the new UI (and optional speed patches) on the DMT-99

Nothing here runs automatically; every step that writes to the meter is explicit.

## What gets written where
| Target | Content | Tool | Recovery |
|---|---|---|---|
| W25Q64 asset partition p2 (LBA 464-2047) | new UI JPEGs (+3 language folders) | `bridge/tools/flashwrite.py` | `flashwrite.py restore` (from the verified backup) |
| MCU app flash (0x6400+) | optional `fwpatch/DMT-99_V24_FAST.bin` | bootloader drop drive + MENU | copy stock `.bin`, press MENU |

The bootloader (0x0000-0x63FF) and the MBR / drop volume p1 are never written.

## 0. Gates (all must hold)
- `python3 ui_v2/tools/validate.py` -> `RESULT: PASS` (sizes, black borders, TJpgDec pool, space)
- Previews in `ui_v2/preview/` approved by the owner
- Backup present and hash-verified: `backup/w25q_full_via_bootloader.img` (sha256 3aa3881e...)

## 1. Build
```
python3 ui_v2/tools/validate.py --pack                 # writes ui_v2/pack/ (baseline JPEGs)
python3 install/build_p2.py ui_v2/pack install/new_p2.fat
```
`build_p2.py` verifies fsck, byte-identical read-back of every new file, untouched stock files,
and an unchanged boot sector.

## 2. Meter in update mode
Power off, hold **MENU + Power**, plug USB. (Do not press MENU again unless flashing firmware.)

## 3. One-time write-path test (harmless)
```
sudo python3 -I bridge/tools/flashwrite.py test
```
Writes a pattern to an unallocated cluster (LBA 2047), verifies, restores the original bytes, verifies.

## 4. Install the assets
```
sudo python3 -I bridge/tools/flashwrite.py apply install/new_p2.fat           # dry run: shows block count
sudo python3 -I bridge/tools/flashwrite.py apply install/new_p2.fat --write   # writes + read-back verifies
```
Then power-cycle the meter normally. To undo: `sudo python3 -I bridge/tools/flashwrite.py restore`.

## 5. Optional: firmware speed patches
`fwpatch/DMT-99_V24_FAST.bin` = stock V2.4 + `lcd_fast` + `spi_fast` (proven bus-equivalent in
emulation: `fwpatch/equiv.py`, `fwpatch/equiv_spi.py`). Copy it to the bootloader drive, press
MENU. Undo: copy `bridge/dist/DMT-99_V2.4_20240306.bin` the same way.
