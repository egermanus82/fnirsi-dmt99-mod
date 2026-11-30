/* Drop-in replacements for the stock DMT-99 LCD bus primitives (8080, 16-bit, bit-banged).
 * Stock sequence (via 5x GPIO_WriteBit calls + save/restore millicode):
 *   DC(PC5)=1|0, CS(PC4)=0, GPIOB.OUTDR=a0, WR(PC13)=0, WR(PC13)=1, CS(PC4)=1
 * Same writes, same order, same registers; leaf functions, clobber only a3-a5 (caller-saved). */
    .option norvc
    .section .text.lcd_wr_cmd, "ax"
    .globl lcd_wr_cmd
lcd_wr_cmd:                     /* placed at 0x7d6a */
    lui  a5, 0x40011            /* GPIOC */
    li   a4, 0x20
    sw   a4, 0x14(a5)           /* PC5 (DC) = 0 : command   (BCR) */
    li   a3, 0x10
    sw   a3, 0x14(a5)           /* PC4 (CS) = 0             (BCR) */
    sw   a0, -0x3f4(a5)         /* GPIOB->OUTDR = value     (0x40010C0C) */
    lui  a4, 0x2                /* PC13 mask */
    sw   a4, 0x14(a5)           /* WR = 0 */
    nop; nop; nop; nop          /* WR low >= 4 cycles (~28 ns @144 MHz; panel min 15 ns) */
    sw   a4, 0x10(a5)           /* WR = 1  (data latched on rising edge) */
    sw   a3, 0x10(a5)           /* CS = 1 */
    ret

    .section .text.lcd_wr_data, "ax"
    .globl lcd_wr_data
lcd_wr_data:                    /* placed at 0x7dba */
    lui  a5, 0x40011
    li   a4, 0x20
    sw   a4, 0x10(a5)           /* PC5 (DC) = 1 : data      (BSHR) */
    li   a3, 0x10
    sw   a3, 0x14(a5)           /* CS = 0 */
    sw   a0, -0x3f4(a5)         /* GPIOB->OUTDR = pixel */
    lui  a4, 0x2
    sw   a4, 0x14(a5)           /* WR = 0 */
    nop; nop; nop; nop
    sw   a4, 0x10(a5)           /* WR = 1 */
    sw   a3, 0x10(a5)           /* CS = 1 */
    ret
