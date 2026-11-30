/* Drop-in for stock SPI_ReadWriteByte @0xd442 (W25Q64 on SPI1). Identical algorithm:
 * up to 0xC9 polls for TXE, DATAR=tx, up to 0xC9 polls for RXNE, return DATAR&0xFF (0 on timeout).
 * Leaf: no millicode, no SPL calls; clobbers a3-a5 only. */
    .option rvc
    .section .text.spi_xfer, "ax"
    .globl spi_xfer
spi_xfer:
    lui   a5, 0x40013          /* SPI1 */
    li    a4, 0xc9
1:  lhu   a3, 8(a5)            /* STATR */
    andi  a3, a3, 2            /* TXE */
    bnez  a3, 2f
    addi  a4, a4, -1
    bnez  a4, 1b
    li    a0, 0
    ret
2:  sh    a0, 12(a5)           /* DATAR = tx (low 16 bits, as SPI_I2S_SendData) */
    li    a4, 0xc9
3:  lhu   a3, 8(a5)
    andi  a3, a3, 1            /* RXNE */
    bnez  a3, 4f
    addi  a4, a4, -1
    bnez  a4, 3b
    li    a0, 0
    ret
4:  lhu   a0, 12(a5)
    andi  a0, a0, 0xff
    ret
