/* Clock, GPIO, delay, power latch and W25Qxx SPI NOR access for the DMT-99. */
#include "board.h"
#include "regs.h"

/* ---------------- clocks: replicate stock SystemInit (HSE 8 MHz x18 = 144 MHz) */
static int clock_init(void)
{
    uint32_t i;
    RCC_CTLR  |= 1u;                    /* HSI on, then reset to a known state */
    RCC_CFGR0 &= 0xF0FF0000u;           /* SW=HSI, all prescalers /1           */
    RCC_CTLR  &= 0xFEF6FFFFu;           /* PLL, CSS, HSE off                    */
    RCC_CTLR  &= 0xFFFBFFFFu;           /* HSEBYP off                           */
    RCC_CFGR0 &= 0xFF00FFFFu;           /* PLL src/mul + USB prescaler cleared  */
    RCC_INTR   = 0x009F0000u;

    RCC_CTLR |= 1u << 16;               /* HSE on */
    for (i = 0; i < 0x40000u && !(RCC_CTLR & (1u << 17)); i++) { }
    int hse = (RCC_CTLR >> 17) & 1u;

    RCC_CFGR0 |= 0x00000400u;           /* PPRE1 = /2 (APB1 72 MHz)             */
    if (hse) {
        RCC_CFGR0 |= 0x003D0000u;       /* PLLSRC=HSE, PLLMUL=x18               */
    } else {
        EXTEN_CTR |= 1u << 4;           /* PLL_HSI_PRE: feed HSI undivided      */
        RCC_CFGR0 |= 0x003C0000u;       /* PLLSRC=HSI, PLLMUL=x18               */
    }
    RCC_CFGR0 |= 0x00800000u;           /* USBFS clock = PLL/3 = 48 MHz (non-D8C) */
    RCC_CTLR  |= 1u << 24;              /* PLL on */
    for (i = 0; i < 0x100000u && !(RCC_CTLR & (1u << 25)); i++) { }
    if (!(RCC_CTLR & (1u << 25))) return -1;          /* stay on HSI 8 MHz */
    RCC_CFGR0 = (RCC_CFGR0 & ~3u) | 2u; /* SYSCLK = PLL */
    for (i = 0; i < 0x100000u && (RCC_CFGR0 & 0x0Cu) != 0x08u; i++) { }
    if ((RCC_CFGR0 & 0x0Cu) != 0x08u) return -1;
    return hse;
}

/* ---------------- time base: exact copy of stock Delay_Us (SysTick down-count,
 * HCLK/8, compare + count flag), plus an iteration cap so it can never hang. */
#define STK_SR    REG32(0xE000F004u)
#define STK_CMPL  REG32(0xE000F010u)
#define STK_CMPH  REG32(0xE000F014u)
static uint32_t p_us = HCLK_HZ / 8000000u;
void delay_init(void) { STK_CTLR = 0; }
void delay_us(uint32_t us)
{
    uint32_t guard = us * p_us * 4u + 1024u; /* ~2.5x the real delay at any HCLK */
    STK_SR &= ~1u;
    STK_CMPL = us * p_us;
    STK_CMPH = 0;
    STK_CTLR = (1u << 4);                  /* MODE = down, STCLK = HCLK/8 */
    STK_CTLR = (1u << 4) | (1u << 5) | 1u; /* INIT + STE */
    while (!(STK_SR & 1u) && --guard) { }
    STK_CTLR &= ~1u;
}
void delay_ms(uint32_t ms) { while (ms--) delay_us(1000); }

/* ---------------- GPIO helpers */
static void gpio_mode(uint32_t base, unsigned pin, unsigned cnf_mode)
{
    volatile uint32_t *r = pin < 8 ? &GPIO_CFGLR(base) : &GPIO_CFGHR(base);
    unsigned sh = (pin & 7u) * 4u;
    *r = (*r & ~(0xFu << sh)) | ((uint32_t)cnf_mode << sh);
}
#define GPIO_OUT_PP_50 0x3u
#define GPIO_AF_PP_50  0xBu
#define GPIO_IN_FLOAT  0x4u
#define GPIO_IN_PUPD   0x8u

/* PC1 = power latch (stock drives it high ~300 ms after reset).
 * PC2 = power key (EXTI2 in stock), active low, pull-up. */
void power_hold(void)
{
    gpio_mode(GPIOC_BASE, 1, GPIO_OUT_PP_50);
    GPIO_BSHR(GPIOC_BASE) = 1u << 1;
    gpio_mode(GPIOC_BASE, 2, GPIO_IN_PUPD);
    GPIO_BSHR(GPIOC_BASE) = 1u << 2;          /* pull-up */
}
/* PC6 = LCD backlight (TIM8_CH1 PWM in stock). Used as a progress indicator. */
void backlight(int on) { if (on) GPIO_BSHR(GPIOC_BASE) = 1u << 6; else GPIO_BCR(GPIOC_BASE) = 1u << 6; }
void blink(int n, uint32_t on_ms, uint32_t off_ms)
{
    while (n--) { backlight(0); delay_ms(off_ms); backlight(1); delay_ms(on_ms); }
}
static uint8_t bl_state = 1;
void diag_bus_reset(void) { bl_state ^= 1; backlight(bl_state); }
void diag_configured(void) { bl_state = 1; backlight(1); }

void power_off(void) { GPIO_BCR(GPIOC_BASE) = 1u << 1; }
int power_key_down(void) { return !(GPIO_INDR(GPIOC_BASE) & (1u << 2)); }

/* What the bootloader left running when it jumped to us (sampled before we touch anything). */
static uint8_t boot_usb;       /* bit0 = USBFS clock on, bit1 = USBHS clock on */
static uint8_t clk_inherited;  /* 1 = SYSCLK already on PLL: keep the bootloader's clock tree */
int  boot_usb_mask(void)  { return boot_usb; }
int  clock_inherited(void) { return clk_inherited; }

int board_init(void)
{
    uint32_t ahb = RCC_AHBPCENR;
    boot_usb = (uint8_t)(((ahb >> 12) & 1u) | (((ahb >> 11) & 1u) << 1));
    clk_inherited = (RCC_CFGR0 & 0x0Cu) == 0x08u;

    for (int i = 0; i < 4; i++) PFIC_IRER(i) = 0xFFFFFFFFu; /* bootloader leftovers */
    /* AFIO, GPIOA, GPIOC, SPI1 - clock gates work at any SYSCLK */
    RCC_APB2PCENR |= (1u << 0) | (1u << 2) | (1u << 4) | (1u << 12);
    power_hold();
    gpio_mode(GPIOC_BASE, 6, GPIO_OUT_PP_50);
    delay_init();
    /* inherited PLL: assume 144 MHz (only affects delay accuracy) */
    p_us = clk_inherited ? HCLK_HZ / 8000000u : 1u;
    blink(1, 400, 600);                    /* code: firmware started */
    if (clk_inherited) return 2;           /* bootloader's working USB clock stays intact */
    int r = clock_init();
    p_us = (r < 0) ? 1u : HCLK_HZ / 8000000u;
    return r;
}

/* ---------------- W25Qxx on SPI1: PA4 CS, PA5 SCK, PA6 MISO, PA7 MOSI.
 * Same mode/prescaler as stock: CPOL=1 CPHA=1, master, soft NSS, f/8 = 18 MHz. */
#define CS_LO() (GPIO_BCR(GPIOA_BASE)  = 1u << 4)
#define CS_HI() (GPIO_BSHR(GPIOA_BASE) = 1u << 4)

static uint8_t spi_x(uint8_t b)
{
    uint32_t t = 2000;
    while (!(SPI1_STATR & 2u) && --t) { }
    SPI1_DATAR = b;
    t = 2000;
    while (!(SPI1_STATR & 1u) && --t) { }
    return (uint8_t)SPI1_DATAR;
}

static uint32_t flash_bytes;

uint32_t flash_init(void)
{
    gpio_mode(GPIOA_BASE, 4, GPIO_OUT_PP_50); CS_HI();
    gpio_mode(GPIOA_BASE, 5, GPIO_AF_PP_50);
    gpio_mode(GPIOA_BASE, 6, GPIO_IN_FLOAT);
    gpio_mode(GPIOA_BASE, 7, GPIO_AF_PP_50);
    SPI1_CTLR1 = 0;
    SPI1_CTLR2 = 0;
    SPI1_CTLR1 = (1u << 9) | (1u << 8) | (2u << 3) | (1u << 2) | (1u << 1) | (1u << 0);
    SPI1_CTLR1 |= 1u << 6;                       /* SPE */

    CS_LO(); spi_x(0xAB); CS_HI(); delay_us(50); /* release from deep power-down */

    CS_LO(); spi_x(0x9F);
    uint32_t id = (uint32_t)spi_x(0xFF) << 16; id |= (uint32_t)spi_x(0xFF) << 8; id |= spi_x(0xFF);
    CS_HI();

    uint8_t cap = id & 0xFF;
    if (id == 0 || id == 0xFFFFFFu || cap < 0x10 || cap > 0x19) { flash_bytes = 0; return id; }
    if (cap > 0x18) cap = 0x18;                  /* 3-byte addressing ceiling (16 MiB), same as stock */
    flash_bytes = 1u << cap;
    return id;
}
uint32_t flash_size(void) { return flash_bytes; }

void flash_read(uint32_t addr, uint8_t *dst, uint32_t n)
{
    CS_LO();
    spi_x(0x03); spi_x(addr >> 16); spi_x(addr >> 8); spi_x(addr);
    while (n--) *dst++ = spi_x(0xFF);
    CS_HI();
}

#ifdef BRIDGE_RW
static void wait_busy(void)
{
    uint32_t t = 2000000u;                 /* > max 4K erase time */
    CS_LO(); spi_x(0x05);
    while ((spi_x(0xFF) & 1u) && --t) { }
    CS_HI();
}
static void wren(void) { CS_LO(); spi_x(0x06); CS_HI(); }

int flash_write_sector(uint32_t addr, const uint8_t *src)
{
    static uint8_t chk[256];
    wren();
    CS_LO(); spi_x(0x20); spi_x(addr >> 16); spi_x(addr >> 8); spi_x(addr); CS_HI();
    wait_busy();
    for (uint32_t p = 0; p < 4096u; p += 256u) {
        wren();
        CS_LO(); spi_x(0x02); spi_x((addr + p) >> 16); spi_x((addr + p) >> 8); spi_x(addr + p);
        for (uint32_t i = 0; i < 256u; i++) spi_x(src[p + i]);
        CS_HI();
        wait_busy();
    }
    for (uint32_t p = 0; p < 4096u; p += 256u) {   /* read-back verify */
        flash_read(addr + p, chk, 256);
        for (uint32_t i = 0; i < 256u; i++) if (chk[i] != src[p + i]) return -1;
    }
    return 0;
}
#endif
