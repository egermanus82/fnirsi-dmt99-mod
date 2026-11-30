#ifndef BOARD_H
#define BOARD_H
#include <stdint.h>

#define HCLK_HZ 144000000u

int  board_init(void);          /* 2 inherited PLL, 1 own HSE PLL, 0 HSI-fed PLL, -1 PLL failed */
int  boot_usb_mask(void);       /* bit0 USBFS, bit1 USBHS clock left on by bootloader */
int  clock_inherited(void);
void delay_init(void);
void delay_us(uint32_t us);
void delay_ms(uint32_t ms);

void power_hold(void);
void backlight(int on);
void blink(int n, uint32_t on_ms, uint32_t off_ms);
void diag_bus_reset(void);
void diag_configured(void);
void power_off(void);
int  power_key_down(void);

uint32_t flash_init(void);          /* returns JEDEC id */
uint32_t flash_size(void);          /* bytes, 0 = no/unknown chip */
void     flash_read(uint32_t addr, uint8_t *dst, uint32_t n);
#ifdef BRIDGE_RW
int      flash_write_sector(uint32_t addr, const uint8_t *src); /* 4 KiB, erase+program+verify */
#endif

void usb_init(void);
void usb_poll(void);
void usb_disconnect(void);
#endif
