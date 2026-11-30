/* App slot of the DMT-99: bootloader owns 0x0000-0x63FF, settings live at
 * 0x40000 (0x08040000).  RAM limited to 32 KiB so the image works with any
 * CH32V30x flash/RAM split option. */
MEMORY
{
    FLASH (rx)  : ORIGIN = 0x00006400, LENGTH = 0x00039C00
    RAM   (rwx) : ORIGIN = 0x20000000, LENGTH = 32K
}
ENTRY(_start)
SECTIONS
{
    .text : {
        KEEP(*(.init))
        *(.text .text.*)
        *(.rodata .rodata.* .srodata .srodata.*)
        . = ALIGN(4);
    } > FLASH
    _sidata = LOADADDR(.data);
    .data : {
        . = ALIGN(4);
        _sdata = .;
        __global_pointer$ = . + 0x800;
        *(.data .data.* .sdata .sdata.*)
        . = ALIGN(4);
        _edata = .;
    } > RAM AT > FLASH
    .bss (NOLOAD) : {
        . = ALIGN(4);
        _sbss = .;
        *(.bss .bss.* .sbss .sbss.* COMMON)
        . = ALIGN(4);
        _ebss = .;
    } > RAM
    _estack = ORIGIN(RAM) + LENGTH(RAM);
    /DISCARD/ : { *(.comment) *(.riscv.attributes) *(.note*) *(.eh_frame*) }
}
