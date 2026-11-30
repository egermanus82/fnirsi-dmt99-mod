/* Replace 'jal f_fdisk' @0xdd68 and 'jal f_setlabel' @0xdd94 with 'li a0,0' (FR_OK).
 * Both return values are discarded by the next instructions; f_mount re-runs disk_initialize. */
    .option norvc
    .section .text.nowrite, "ax"
    .globl nowrite
nowrite:
    li a0, 0
