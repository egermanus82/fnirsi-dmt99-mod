/* Entry at 0x6400 (where the DMT-99 bootloader jumps).
 * The first 64 bytes mirror the stock V2.4 image header exactly
 * (j, 12x nop, ebreak, .word 0x6400, .word 0) in case the bootloader
 * sanity-checks them before jumping. */
    .section .init, "ax"
    .globl _start
    .option push
    .option norvc
_start:
    j       reset
    .rept 12
    nop
    .endr
    ebreak
    .word   0x00006400
    .word   0
    .option pop

reset:
    csrci   mstatus, 0x8            /* MIE off: we run fully polled */
    la      sp, _estack
    .option push
    .option norelax
    la      gp, __global_pointer$
    .option pop
    la      a0, _sidata
    la      a1, _sdata
    la      a2, _edata
1:  bgeu    a1, a2, 2f
    lw      t0, 0(a0)
    sw      t0, 0(a1)
    addi    a0, a0, 4
    addi    a1, a1, 4
    j       1b
2:  la      a0, _sbss
    la      a1, _ebss
3:  bgeu    a0, a1, 4f
    sw      zero, 0(a0)
    addi    a0, a0, 4
    j       3b
4:  la      t0, trap_entry
    csrw    mtvec, t0               /* direct mode, any trap parks here */
    call    main
5:  j       5b

    .align  4
trap_entry:
    j       trap_entry
