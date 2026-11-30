# FNIRSI DMT-99 — firmware audit, speed patches, bug fixes and a new UI

Unofficial tooling for the **FNIRSI DMT-99** handheld multimeter (firmware **V2.4, 2024-03-06**):

- a **redesigned UI**: all 297 screen assets redrawn (true-black, large tabular numerals, high-contrast menus), plus **Japanese, Portuguese and Russian** menus that stock firmware offers but never shipped;
- **firmware patches**: ~4–5× faster screen drawing, faster image loading, REL (relative/zero) in resistance mode, and fixes for two stock bugs;
- **safe tools** to back up, rebuild and write the meter's UI flash through the stock bootloader, with read-back verification and one-command rollback;
- a **custom boot screen** mechanism the stock firmware already supports.

> Not affiliated with FNIRSI. Use at your own risk. FNIRSI firmware, manuals and stock assets are **not** included.
> You need your own copy of the stock firmware (`DMT-99_V2.4_20240306.bin`, sha256 `4befdf6b…0e98e`).

| New UI | Settings | Monitor mode |
|---|---|---|
| ![main](ui_v2/preview/main_dcv.png) | ![settings](ui_v2/preview/settings_menu.png) | ![monitor](ui_v2/preview/monitor_threshold.png) |

## What is in this repository

| Path | What |
|---|---|
| `ui_v2/` | New UI: `out/` (381 assets), design system `DESIGN.md`, briefs, `tools/render.py` (reproducible renderer), `tools/validate.py` (acceptance test), `tools/preview.py` (screen compositor), `logo/` (DMT-99 boot screen) |
| `install/` | `build_p2.py` builds the new asset partition image; `README.md` is the step-by-step install guide |
| `bridge/tools/` | `flashdump.py` (read-only full backup), `flashwrite.py` (guarded asset-partition writer), `dropfix.py` (repairs the bootloader's update drive and places a firmware file) |
| `fwpatch/` | Patch sources (`*.S`), `patch.py` (applies them to *your* stock binary, refusing any other input), `equiv*.py` (emulator equivalence proofs) |
| `bridge/` | An experimental USB bridge firmware, its tests and a whole-image RV32 emulator. It never enumerated on real hardware and is kept for reference; the bootloader route below replaced it. |

## Hardware findings (useful to anyone working on this meter)

- **MCU:** WCH CH32V307 (RISC-V QingKe V4), 144 MHz. Bootloader at `0x0000–0x63FF`, application linked at `0x6400`, settings in one 256-byte page at `0x08040000`.
- **UI assets** live on an external **W25Q64 (8 MiB)** on SPI1 (PA4 CS, mode 3, 18 MHz, command `0x03`), FAT12 with 4 KiB sectors: MBR, `p1` = the update "drop" volume (drive `0:`), `p2` = assets (drive `1:`). Images are baseline JPEGs decoded by TJpgDec (7 KiB work pool) and blitted 1:1.
- **LCD:** 320×240 RGB565 on a bit-banged 16-bit 8080 bus (data GPIOB, DC=PC5, CS=PC4, WR=PC13). **Measurements** come from a separate front-end chip over USART1 (9600 baud). PC1 holds power, PC2 is the power key, PC6 the backlight.
- **Update mode:** hold **MENU + Power**, plug USB. The bootloader (WCH USBHS MSC example, falls back to full speed) shows a 400-block drive; copy a `.bin`, then press MENU.
  - It does **not bounds-check** READ/WRITE(10): the whole flash chip is reachable through it. That is how the backup and UI install work.
  - It silently refuses **long file names** (a 38-character name failed; keep names ≤ 24 characters). A consumed `.bin` is deleted = it flashed.
  - Its drive reports 400 blocks, but `p1` spans LBA 63–462, so Linux truncates it and may go read-only when the FAT touches the tail. `dropfix.py` works around this.

## Firmware patches (`fwpatch/`)

| Patch | Effect | How it was verified |
|---|---|---|
| `lcd_fast` | LCD command/data writes as direct GPIO set/reset, no per-word calls | Unicorn emulation: identical GPIO write sequence, 52 → 15 instructions per word |
| `spi_fast` | Flash byte transfer as a leaf with the same poll/timeout algorithm | Identical SPI1 register trace and return value in 35 cases incl. both timeouts; 44 → 13 instructions per byte |
| `rel_ohm` | Allows REL in resistance mode (zero test-lead resistance) | Identical branch for all 256 mode values except Ω; confirmed on the meter |
| `lang_boot` | **Bug fix:** saved German/Japanese/Portuguese/Russian no longer revert to English menus after power-off | Emulated for all 8 saved values; English/Chinese unchanged |
| `boot_nowrite` | **Bug fix:** stops `f_fdisk` + `f_setlabel` rewriting the MBR and drop-volume label at **every boot** (a brownout during that erase can make the UI and update drive unreadable) | Static: return values were already discarded; mounts unchanged |

Build and verify (needs clang with RISC-V, an `ld.lld`, and `pip install unicorn` for the proofs):

```sh
cd fwpatch
./build_blobs.sh                                       # assembles patch blobs, refuses unresolved relocations
python3 patch.py /path/to/DMT-99_V2.4_20240306.bin DMT-99_V24_FAST.bin
for t in equiv.py equiv_spi.py equiv_rel.py equiv_lang.py; do python3 $t /path/to/DMT-99_V2.4_20240306.bin DMT-99_V24_FAST.bin; done
```

Flash: enter update mode, copy `DMT-99_V24_FAST.bin` to the drive (or `sudo python3 -I bridge/tools/dropfix.py DMT-99_V24_FAST.bin --write` if the drive misbehaves), press MENU. Undo: flash the stock `.bin` the same way.

## Installing the new UI

Full guide: [`install/README.md`](install/README.md). In short (`mtools`, `dosfstools`, Pillow required):

```sh
sudo python3 -I bridge/tools/flashdump.py dump              # 1. full 8 MiB backup to backup/ (read-only)
python3 ui_v2/tools/validate.py --pack                      # 2. validate + encode all assets
python3 install/build_p2.py ui_v2/pack install/new_p2.fat   # 3. build and verify the asset partition
sudo python3 -I bridge/tools/flashwrite.py test             # 4. harmless write test (unallocated cluster)
sudo python3 -I bridge/tools/flashwrite.py apply install/new_p2.fat --write   # 5. write changed blocks, read back
```

Rollback: `sudo python3 -I bridge/tools/flashwrite.py restore` (uses your backup). The writer only touches the asset partition (LBA 464–2047) and checks your backup's hash first.

## Custom boot screen

The stock firmware shows `0:/LOGO.jpg` at power-on if it exists, and drive `0:` is the update drive. Copy any **320×240 baseline JPEG** named `LOGO.jpg` onto it in update mode, then power-cycle normally (no MENU). Delete it to restore the default splash. Example: `ui_v2/logo/logo_dmt99_fixed.jpg`.

## Credits

- UI/UX and artwork designed with Google **Antigravity** from the briefs in `ui_v2/` (`BRIEF.md`, `PHASE2.md`), checked by `ui_v2/tools/validate.py`.
- Reverse engineering, patches, tools and verification built with **Claude Code**.
- Register maps checked against WCH's public [CH32V307 EVT](https://github.com/openwch/ch32v307).

## License

MIT for everything in this repository — see [`LICENSE`](LICENSE). FNIRSI's firmware, manuals and assets are not included and remain theirs.
