/* REL mode whitelist @0xb69c..0xb6d3 (56 bytes). Stock: 7 compares of the current mode byte
 * (s0 = gp-0x7aa) against {0x0C,0x0D,0x10,0x11,0x15,0x16,0x0A}; match -> 0xb6d4 (REL logic),
 * else -> 0xb716 (ignore key). Replacement: bitmask over (mode-0x0A), adding 0x0B = resistance.
 * mask bits (mode-10): 0=cap 1=ohm 2=DCV 3=ACV 6=DCmA 7=DCA 11=ACmA 12=ACA -> 0x18CF */
    .option norvc
    .section .text.rel_ohm, "ax"
    .globl rel_ohm
rel_ohm:                        /* placed at 0xb69c */
.Lbase:
    lbu   a5, 0(s0)             /* current mode */
    addi  a4, a5, -10
    li    a3, 12
    bltu  a3, a4, 1f            /* mode < 10 or > 22: blocked */
    li    a3, 1
    sll   a3, a3, a4
    li    a4, 0x18CF
    and   a3, a3, a4
    beqz  a3, 1f
    j     .Lbase + (0xb6d4 - 0xb69c)   /* -> 0xb6d4 REL logic */
1:  j     .Lbase + (0xb716 - 0xb69c)   /* -> 0xb716 ignore key */
