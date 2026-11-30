#!/bin/sh
# Assemble patch blobs. -mno-relax so the assembler resolves every local branch itself;
# refuse to extract any section that still carries relocations (raw bytes would be wrong).
set -e
cd "$(dirname "$0")"
for src in lcd_fast spi_fast rel_ohm lang_boot boot_nowrite; do
  clang --target=riscv32-unknown-elf -march=rv32imac_zicsr -mno-relax -c $src.S -o $src.o
  if llvm-readelf -r $src.o | grep -q 'R_RISCV'; then
    echo "ERROR: $src.o has unresolved relocations:"; llvm-readelf -r $src.o; exit 1
  fi
done
llvm-objcopy -O binary --only-section=.text.lcd_wr_cmd  lcd_fast.o lcd_wr_cmd.bin
llvm-objcopy -O binary --only-section=.text.lcd_wr_data lcd_fast.o lcd_wr_data.bin
llvm-objcopy -O binary --only-section=.text.spi_xfer    spi_fast.o spi_xfer.bin
llvm-objcopy -O binary --only-section=.text.rel_ohm     rel_ohm.o rel_ohm.bin
llvm-objcopy -O binary --only-section=.text.lang_boot   lang_boot.o lang_boot.bin
llvm-objcopy -O binary --only-section=.text.nowrite     boot_nowrite.o nowrite.bin
echo "blobs: lcd_wr_cmd $(stat -c %s lcd_wr_cmd.bin)B lcd_wr_data $(stat -c %s lcd_wr_data.bin)B spi_xfer $(stat -c %s spi_xfer.bin)B (no relocations)"
