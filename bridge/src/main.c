/* DMT-99 asset-flash USB bridge (v3).
 * Exposes the meter's internal W25Qxx (the FatFs volume holding every UI JPEG)
 * as a USB mass-storage disk. Default build is READ-ONLY.
 *
 * Backlight progress codes (the LCD itself is never driven), groups ~1.2 s apart:
 *   1 long blink   firmware started
 *   group A        USB clock the bootloader left on: 1 = USBFS, 2 = USBHS, 3 = both, 4 = none
 *   group B        clock: 2 = inherited bootloader PLL, 3 = own HSE PLL, 5 = HSI-fed PLL, 8 = PLL failed
 *   steady on      USB running; flickers on each host bus reset; steady once configured
 * Power off: hold the power key ~1.5 s. Recovery: MENU+Power -> update mode, copy stock .bin. */
#include "board.h"

int main(void)
{
    int clk = board_init();            /* power latch, backlight, 1 long blink, clocks */
    int m = boot_usb_mask();
    delay_ms(1200);
    blink(m == 1 ? 1 : m == 2 ? 2 : m == 3 ? 3 : 4, 250, 250);        /* group A: USB the bootloader used */
    delay_ms(1200);
    blink(clk == 2 ? 2 : clk == 1 ? 3 : clk == 0 ? 5 : 8, 250, 250);  /* group B: clock source */
    delay_ms(1200);
    usb_init();                        /* USB before flash: nothing can stall enumeration */
    flash_init();

    int armed = 0;                     /* power key must be released once before it can power off */
    unsigned held_ms = 0;
    for (;;) {
        usb_poll();
        if (!power_key_down()) { armed = 1; held_ms = 0; continue; }
        if (!armed) continue;
        delay_us(1000);                /* SIE auto-NAKs (INT_BUSY) while we wait */
        if (++held_ms > 1500) {
            backlight(0);
            usb_disconnect();
            power_off();
            for (;;) { }               /* on USB power the MCU keeps running; nothing left to do */
        }
    }
}
