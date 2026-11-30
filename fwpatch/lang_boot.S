/* Boot-time menu language @0xc290..0xc2b1 (34 bytes). Stock: lang = get(); path = lang ? english : chinese
 * (German/JP/PT/RU revert to English menus after every power cycle). Replacement: re-apply the saved
 * language through the firmware's own setter d964(1, lang), which builds the path for all 6;
 * invalid values (>5) fall back to English (1), as stock effectively did. */
    .option rvc
    .section .text.lang_boot, "ax"
    .globl lang_boot
lang_boot:
.Lb:
    li    a1, 0
    li    a0, 0
    jal   .Lb + (0xd964 - 0xc290)      /* a0 = saved language */
    li    a5, 5
    bgeu  a5, a0, 1f
    li    a0, 1                        /* out of range -> English */
1:  mv    a1, a0
    li    a0, 1
    jal   .Lb + (0xd964 - 0xc290)      /* setter: store + sprintf("menu/<lang>/") */
    j     .Lb + (0xc2b2 - 0xc290)      /* continue where stock continues */
