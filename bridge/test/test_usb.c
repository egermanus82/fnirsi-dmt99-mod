/* Host simulation of the USBFS/USBHS control path: fake register file + stubs.
 * Drives a bus reset and GET_DESCRIPTOR(device, 64) like Linux does at enumeration. */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>
#include "regs.h"
#include "board.h"

static uint8_t fs[0x100], hs[0x100], rcc[0x40], misc[16];
static uint32_t ahb = (1u << 12);              /* "bootloader left USBFS clock on" */
static uint32_t cfgr0 = 0x08;                  /* SWS = PLL -> inherited */
volatile void *sim_reg(uint32_t a, unsigned w) {
    (void)w;
    if (a >= 0x50000000u && a < 0x50000100u) return &fs[a - 0x50000000u];
    if (a >= 0x40023400u && a < 0x40023500u) return &hs[a - 0x40023400u];
    if (a == RCC_BASE + 0x14) return &ahb;
    if (a == RCC_BASE + 0x04) return &cfgr0;
    if (a >= RCC_BASE && a < RCC_BASE + 0x40) return &rcc[a - RCC_BASE];
    return misc;
}
/* board stubs */
void delay_us(uint32_t us) { (void)us; } void delay_ms(uint32_t ms) { (void)ms; }
uint32_t flash_size(void) { return 1u << 24; }
void flash_read(uint32_t a, uint8_t *d, uint32_t n) { (void)a; memset(d, 0, n); }
static int resets, configured;
void diag_bus_reset(void) { resets++; } void diag_configured(void) { configured++; }
int boot_usb_mask(void) { return (int)(((ahb >> 12) & 1u) | (((ahb >> 11) & 1u) << 1)); }
int clock_inherited(void) { return (cfgr0 & 0x0C) == 0x08; }

static int fails;
#define CHECK(c, ...) do { if (!(c)) { fails++; printf("  FAIL: "); printf(__VA_ARGS__); printf("\n"); } } while (0)

static uint8_t *ep0buf(void) { uint32_t a; memcpy(&a, &fs[0x10], 4); return (uint8_t *)(uintptr_t)a; }

int main(void) {
    /* DMA regs are 32-bit; on a 64-bit host the pointer won't fit, so map via a side table */
    usb_init();
    printf("after init: BASE_CTRL=%02x UDEV=%02x TCTL0=%02x RCTL0=%02x\n", fs[0], fs[1], fs[0x32], fs[0x33]);
    CHECK(fs[0] == 0x29, "BASE_CTRL should be PU|INT_BUSY|DMA (0x29), got %02x", fs[0]);

    /* bus reset */
    fs[0x06] = 0x01; usb_poll();
    CHECK(resets == 1, "bus reset not seen");

    /* SETUP GET_DESCRIPTOR(device) wLength=64 */
    extern uint8_t *usb_sim_ep0(int); uint8_t *b = usb_sim_ep0(0);
    uint8_t setup[8] = {0x80, 6, 0, 1, 0, 0, 64, 0}; memcpy(b, setup, 8);
    fs[0x08] = 8; fs[0x07] = 0x30; fs[0x06] = 0x02; usb_poll();
    printf("after SETUP: TCTL0=%02x TLEN0=%u RCTL0=%02x INT_FG=%02x\n", fs[0x32], fs[0x30] | fs[0x31] << 8, fs[0x33], fs[0x06]);
    CHECK((fs[0x32] & 3) == 0, "EP0 IN not armed (res=%u)", fs[0x32] & 3);
    CHECK(fs[0x32] & 0x04, "EP0 IN must be DATA1");
    CHECK((fs[0x30] | fs[0x31] << 8) == 18, "TLEN should be 18");
    CHECK(b[0] == 18 && b[1] == 1, "device descriptor not in EP0 buffer");
    (void)ep0buf;
    printf("%s\n", fails ? "USB SIM: FAIL" : "USB SIM: PASS");
    return fails != 0;
}
