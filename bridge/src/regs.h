/* Minimal CH32V30x register map (only what the bridge touches).
 * Addresses verified against the stock DMT-99 V2.4 firmware disassembly. */
#ifndef REGS_H
#define REGS_H
#include <stdint.h>

#ifdef HOST_SIM   /* test harness: registers live in a fake address space */
volatile void *sim_reg(uint32_t addr, unsigned width);
#define REG32(a) (*(volatile uint32_t *)sim_reg((a), 4))
#define REG16(a) (*(volatile uint16_t *)sim_reg((a), 2))
#define REG8(a)  (*(volatile uint8_t  *)sim_reg((a), 1))
#else
#define REG32(a) (*(volatile uint32_t *)(a))
#define REG16(a) (*(volatile uint16_t *)(a))
#define REG8(a)  (*(volatile uint8_t  *)(a))
#endif

/* RCC */
#define RCC_BASE      0x40021000u
#define RCC_CTLR      REG32(RCC_BASE + 0x00)
#define RCC_CFGR0     REG32(RCC_BASE + 0x04)
#define RCC_INTR      REG32(RCC_BASE + 0x08)
#define RCC_AHBPCENR  REG32(RCC_BASE + 0x14)
#define RCC_APB2PCENR REG32(RCC_BASE + 0x18)
#define RCC_AHBRSTR   REG32(RCC_BASE + 0x28)

#define EXTEN_CTR     REG32(0x40023800u)

/* GPIO (STM32F1-style) */
#define GPIOA_BASE 0x40010800u
#define GPIOC_BASE 0x40011000u
#define GPIO_CFGLR(b) REG32((b) + 0x00)
#define GPIO_CFGHR(b) REG32((b) + 0x04)
#define GPIO_INDR(b)  REG32((b) + 0x08)
#define GPIO_BSHR(b)  REG32((b) + 0x10)
#define GPIO_BCR(b)   REG32((b) + 0x14)

/* SPI1 */
#define SPI1_BASE  0x40013000u
#define SPI1_CTLR1 REG16(SPI1_BASE + 0x00)
#define SPI1_CTLR2 REG16(SPI1_BASE + 0x04)
#define SPI1_STATR REG16(SPI1_BASE + 0x08)
#define SPI1_DATAR REG16(SPI1_BASE + 0x0C)

/* SysTick (QingKe V4) */
#define STK_CTLR  REG32(0xE000F000u)
#define STK_CNTL  REG32(0xE000F008u)

/* PFIC: interrupt disable registers */
#define PFIC_IRER(n) REG32(0xE000E180u + 4u * (n))

/* USBFS / OTG_FS device controller */
#define USBFS_BASE      0x50000000u
#define USB_BASE_CTRL   REG8(USBFS_BASE + 0x00)
#define USB_UDEV_CTRL   REG8(USBFS_BASE + 0x01)
#define USB_INT_EN      REG8(USBFS_BASE + 0x02)
#define USB_DEV_ADDR    REG8(USBFS_BASE + 0x03)
#define USB_MIS_ST      REG8(USBFS_BASE + 0x05)
#define USB_INT_FG      REG8(USBFS_BASE + 0x06)
#define USB_INT_ST      REG8(USBFS_BASE + 0x07)
#define USB_RX_LEN      REG16(USBFS_BASE + 0x08)
#define USB_UEP4_1_MOD  REG8(USBFS_BASE + 0x0C)
#define USB_UEP2_3_MOD  REG8(USBFS_BASE + 0x0D)
#define USB_UEP_DMA(n)  REG32(USBFS_BASE + 0x10 + 4u * (n))
#define USB_UEP_TLEN(n) REG16(USBFS_BASE + 0x30 + 4u * (n))
#define USB_UEP_TCTL(n) REG8(USBFS_BASE + 0x32 + 4u * (n))
#define USB_UEP_RCTL(n) REG8(USBFS_BASE + 0x33 + 4u * (n))

#define UC_DEV_PU_EN 0x20
#define UC_INT_BUSY  0x08
#define UC_RESET_SIE 0x04
#define UC_CLR_ALL   0x02
#define UC_DMA_EN    0x01
#define UD_PD_DIS    0x80
#define UD_PORT_EN   0x01
#define UIE_SUSPEND  0x04
#define UIE_TRANSFER 0x02
#define UIE_BUS_RST  0x01
#define UIF_SUSPEND  0x04
#define UIF_TRANSFER 0x02
#define UIF_BUS_RST  0x01
#define UIS_TOG_OK   0x40
#define UIS_TOKEN    0x30
#define UIS_TOK_OUT  0x00
#define UIS_TOK_IN   0x20
#define UIS_TOK_SETUP 0x30
#define UIS_ENDP     0x0F
#define UEP1_TX_EN   0x40
#define UEP2_RX_EN   0x08
#define EP_TOG       0x04      /* manual DATA0/DATA1 select (no auto-toggle used) */
#define EP_RES_MASK  0x03
#define EP_RES_ACK   0x00
#define EP_RES_NAK   0x02
#define EP_RES_STALL 0x03

/* RCC_CFGR2 (USB PHY PLL / 48 MHz source), per WCH ch32v30x_rcc.c */
#define RCC_CFGR2         REG32(RCC_BASE + 0x2C)
#define CFGR2_USB48_PHY   (1u << 31)   /* 48 MHz from USBHS PHY PLL           */
#define CFGR2_PHYPLL_ALIVE (1u << 30)
#define CFGR2_REFCLK_MASK (3u << 28)
#define CFGR2_REFCLK_4M   (1u << 28)
#define CFGR2_PHYSRC_HSI  (1u << 27)   /* 0 = HSE                              */
#define CFGR2_PREDIV_MASK (7u << 24)
#define CFGR2_PREDIV_2    (1u << 24)   /* 8 MHz / 2 = 4 MHz reference          */
#define RCC_AHB_USBHS     (1u << 11)
#define RCC_AHB_USBFS     (1u << 12)

#define CHIP_ID           REG32(0x1FFFF704u) /* e.g. 0x307x0518 for CH32V307 */

/* USBHS device controller (forced to full speed here), per WCH ch32v30x.h */
#define USBHS_BASE        0x40023400u
#define HS_CONTROL        REG8(USBHS_BASE + 0x00)
#define HS_HOST_CTRL      REG8(USBHS_BASE + 0x01)
#define HS_INT_EN         REG8(USBHS_BASE + 0x02)
#define HS_DEV_AD         REG8(USBHS_BASE + 0x03)
#define HS_SPEED_TYPE     REG8(USBHS_BASE + 0x08)   /* 0 FS, 1 HS, 2 LS (after reset/chirp) */
#define HS_INT_FG         REG8(USBHS_BASE + 0x0A)
#define HS_INT_ST         REG8(USBHS_BASE + 0x0B)
#define HS_RX_LEN         REG16(USBHS_BASE + 0x0C)
#define HS_ENDP_CONFIG    REG32(USBHS_BASE + 0x10)
#define HS_ENDP_TYPE      REG32(USBHS_BASE + 0x14)
#define HS_BUF_MODE       REG32(USBHS_BASE + 0x18)
#define HS_UEP0_DMA       REG32(USBHS_BASE + 0x1C)
#define HS_UEP_RX_DMA(n)  REG32(USBHS_BASE + 0x1C + 4u * (n))   /* n >= 1 */
#define HS_UEP_TX_DMA(n)  REG32(USBHS_BASE + 0x58 + 4u * (n))   /* n >= 1 */
#define HS_UEP_MAXLEN(n)  REG16(USBHS_BASE + 0x98 + 4u * (n))
#define HS_UEP_TLEN(n)    REG16(USBHS_BASE + 0xD8 + 4u * (n))
#define HS_UEP_TCTL(n)    REG8(USBHS_BASE + 0xDA + 4u * (n))
#define HS_UEP_RCTL(n)    REG8(USBHS_BASE + 0xDB + 4u * (n))

#define HS_UC_SPEED_FULL  0x00
#define HS_UC_SPEED_HIGH  0x20
#define HS_UC_DEV_PU_EN   0x10
#define HS_UC_INT_BUSY    0x08
#define HS_UC_RESET_SIE   0x04
#define HS_UC_CLR_ALL     0x02
#define HS_UC_DMA_EN      0x01
#define HS_UH_PHY_SUSPENDM 0x10
#define HS_UIE_SETUP_ACT  0x20
#define HS_UIE_SUSPEND    0x04
#define HS_UIE_TRANSFER   0x02
#define HS_UIE_DETECT     0x01
#define HS_UIF_SETUP_ACT  0x20
#define HS_UIF_SUSPEND    0x04
#define HS_UIF_TRANSFER   0x02
#define HS_UIF_BUS_RST    0x01
#define HS_EP_TOG         0x08      /* DATA1 in the 2-bit TOG field (0x18) */

#endif
