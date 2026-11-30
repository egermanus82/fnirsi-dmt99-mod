# DMT-99 asset bridge - clang + lld, no vendor SDK needed.
XCC     ?= clang
LLD     ?= $(firstword $(wildcard $(HOME)/.rustup/toolchains/stable-*/lib/rustlib/*/bin/gcc-ld/ld.lld) $(shell command -v ld.lld))
OBJCOPY ?= llvm-objcopy
OBJDUMP ?= llvm-objdump

TARGET_FLAGS = --target=riscv32-unknown-elf -march=rv32imac_zicsr -mabi=ilp32
CFLAGS  = $(TARGET_FLAGS) -Os -ffreestanding -fno-builtin -nostdlib -ffunction-sections -fdata-sections \
          -Wall -Wextra -Werror -std=c11 -mno-relax
LDFLAGS = $(TARGET_FLAGS) -nostdlib -fuse-ld=lld --ld-path=$(LLD) -Wl,--gc-sections -Wl,-T,src/link.ld -Wl,--no-relax

SRCS = src/startup.S src/main.c src/board.c src/usb.c src/msc.c

all: build/dmt99_bridge_ro.bin build/dmt99_bridge_rw.bin test

build/%_ro.elf: $(SRCS) src/*.h src/link.ld
	$(XCC) $(CFLAGS) $(LDFLAGS) -o $@ $(SRCS)
build/%_rw.elf: $(SRCS) src/*.h src/link.ld
	$(XCC) $(CFLAGS) -DBRIDGE_RW $(LDFLAGS) -o $@ $(SRCS)
build/%.bin: build/%.elf
	$(OBJCOPY) -O binary $< $@
	@printf '%s: %s bytes\n' $@ $$(stat -c %s $@)

test: build/test_msc build/test_msc512 build/test_usb build/test_usb_hs
	./build/test_msc
	./build/test_msc512
	./build/test_usb
	./build/test_usb_hs
build/test_msc: test/test_msc.c src/msc.c src/msc.h
	cc -O1 -g -Wall -Wextra -Werror -fsanitize=address,undefined -Isrc -o $@ test/test_msc.c src/msc.c

build/test_msc512: test/test_msc.c src/msc.c src/msc.h
	cc -O1 -g -DPKT=512u -Wall -Wextra -Werror -fsanitize=address,undefined -Isrc -o $@ test/test_msc.c src/msc.c
build/test_usb: test/test_usb.c src/usb.c src/msc.c src/*.h
	gcc -O1 -g -DHOST_SIM -Wno-pointer-to-int-cast -fsanitize=address,undefined -Isrc -o $@ test/test_usb.c src/usb.c src/msc.c
build/test_usb_hs: test/test_usb.c test/gen_test_usb_hs.py src/usb.c src/msc.c src/*.h
	python3 -I test/gen_test_usb_hs.py
	gcc -O1 -g -DHOST_SIM -Wno-pointer-to-int-cast -fsanitize=address,undefined -Isrc -Itest -o $@ build/test_usb_hs.c src/usb.c src/msc.c

# whole-image emulation (needs .venv with unicorn): every scenario must PASS
emu: build/dmt99_bridge_ro.elf build/dmt99_bridge_rw.elf dist
	.venv/bin/python -I test/emu.py dist/DMT-99_BRIDGE_RO.bin --elf build/dmt99_bridge_ro.elf --scenario hs_boot --link fs
	.venv/bin/python -I test/emu.py dist/DMT-99_BRIDGE_RO.bin --elf build/dmt99_bridge_ro.elf --scenario hs_boot --link hs
	.venv/bin/python -I test/emu.py dist/DMT-99_BRIDGE_RW.bin --elf build/dmt99_bridge_rw.elf --scenario hs_boot --rw
	.venv/bin/python -I test/emu.py dist/DMT-99_BRIDGE_RO.bin --elf build/dmt99_bridge_ro.elf --scenario d8c_fs
	.venv/bin/python -I test/emu.py dist/DMT-99_BRIDGE_RO.bin --elf build/dmt99_bridge_ro.elf --scenario fs_only
	.venv/bin/python -I test/emu.py dist/DMT-99_BRIDGE_RO.bin --elf build/dmt99_bridge_ro.elf --scenario cold
	.venv/bin/python -I test/emu.py dist/DMT-99_BRIDGE_RW.bin --elf build/dmt99_bridge_rw.elf --scenario d8c_fs --rw
	@echo "-- regression: images that FAILED on real hardware must fail here too"
	! .venv/bin/python -I test/emu.py test/regress/v5_failed_on_hw_RO.bin --scenario hs_boot >/dev/null
	@echo "   v5 (failed on meter) is rejected: OK"
dist: build/dmt99_bridge_ro.bin build/dmt99_bridge_rw.bin
	mkdir -p dist
	python3 -I test/pad.py build/dmt99_bridge_ro.bin dist/DMT-99_BRIDGE_RO.bin
	python3 -I test/pad.py build/dmt99_bridge_rw.bin dist/DMT-99_BRIDGE_RW.bin

disasm: build/dmt99_bridge_ro.elf
	$(OBJDUMP) -d --mattr=+c $< | less

.PRECIOUS: build/%.elf
clean:
	rm -rf build/*
.PHONY: all test emu dist disasm clean
