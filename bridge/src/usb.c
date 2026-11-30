/* Polled full-speed USB MSC device for the CH32V30x, on BOTH device controllers:
 *   FS = USBFS/OTG_FS (PA11/PA12), HS = USBHS forced to full speed.
 * Whichever is wired to the USB-C connector enumerates; the other never sees a host.
 * The first controller to be configured owns the MSC function.
 * Data toggles are managed manually; interrupts are never enabled. */
#include "board.h"
#include "regs.h"
#include "msc.h"

#ifdef BRIDGE_RW
#define PRODUCT_STR 'D',0,'M',0,'T',0,'-',0,'9',0,'9',0,' ',0,'A',0,'s',0,'s',0,'e',0,'t',0,'s',0,' ',0,'R',0,'W',0
#else
#define PRODUCT_STR 'D',0,'M',0,'T',0,'-',0,'9',0,'9',0,' ',0,'A',0,'s',0,'s',0,'e',0,'t',0,'s',0,' ',0,'R',0,'O',0
#endif

/* pid.codes test VID/PID (0x1209:0x0001); bcdDevice 0x0006 = bridge v6 */
static const uint8_t dev_desc[18] = {
    18, 1, 0x00, 0x02, 0, 0, 0, 64,
    0x09, 0x12, 0x01, 0x00, 0x06, 0x00, 1, 2, 3, 1
};
/* Full- and high-speed configuration descriptors differ only in bulk wMaxPacketSize,
 * exactly like WCH's MyCfgDescr_FS / MyCfgDescr_HS. */
static const uint8_t cfg_fs[32] = {
    9, 2, 32, 0, 1, 1, 0, 0x80, 50,
    9, 4, 0, 0, 2, 0x08, 0x06, 0x50, 0,
    7, 5, 0x81, 0x02, 0x40, 0x00, 0,
    7, 5, 0x02, 0x02, 0x40, 0x00, 0
};
static const uint8_t cfg_hs[32] = {
    9, 2, 32, 0, 1, 1, 0, 0x80, 50,
    9, 4, 0, 0, 2, 0x08, 0x06, 0x50, 0,
    7, 5, 0x81, 0x02, 0x00, 0x02, 0,
    7, 5, 0x02, 0x02, 0x00, 0x02, 0
};
/* device qualifier, as WCH MyQuaDesc (HS-capable controller only) */
static const uint8_t qual_desc[10] = { 10, 6, 0x00, 0x02, 0, 0, 0, 64, 1, 0 };
static const uint8_t str0[4] = { 4, 3, 0x09, 0x04 };
static const uint8_t str1[]  = { 2 + 2 * 12, 3, 'D',0,'M',0,'T',0,'9',0,'9',0,'-',0,'b',0,'r',0,'i',0,'d',0,'g',0,'e',0 };
static const uint8_t str2[]  = { 2 + 2 * 16, 3, PRODUCT_STR };
static const uint8_t str3[]  = { 2 + 2 * 12, 3, '0',0,'0',0,'0',0,'0',0,'D',0,'M',0,'T',0,'9',0,'9',0,'0',0,'0',0,'6',0 };

enum { FS = 0, HS = 1 };

typedef struct {
    uint8_t id;
    uint8_t tog;                 /* DATA1 bit: FS 0x04, HS 0x08 */
    uint8_t *ep0, *ep1, *ep2;
    const uint8_t *ep0_src;
    uint16_t ep0_left;
    uint8_t ep0_zlp, pending_addr, config, halt_in, halt_out;
    uint16_t mps;                /* bulk max packet for the negotiated speed */
} ctl_t;

static uint8_t fs_ep0[64] __attribute__((aligned(4))), fs_ep1[64] __attribute__((aligned(4))), fs_ep2[64] __attribute__((aligned(4)));
static uint8_t hs_ep0[64] __attribute__((aligned(4))), hs_ep1[512] __attribute__((aligned(4))), hs_ep2[512] __attribute__((aligned(4)));
static ctl_t ctl[2] = {
    { FS, EP_TOG,    fs_ep0, fs_ep1, fs_ep2, 0, 0, 0, 0, 0, 0, 0, 64 },
    { HS, HS_EP_TOG, hs_ep0, hs_ep1, hs_ep2, 0, 0, 0, 0, 0, 0, 0, 64 },
};

/* Speed actually negotiated (USBHS chirps when SPEED_HIGH; falls back to FS on boards/hosts
 * that cannot do HS, which is what the DMT-99 bootloader does). Sets bulk MPS + MAX_LEN. */
static void hs_update_speed(ctl_t *c)
{
    if (!c->id) { c->mps = 64; return; }
    c->mps = ((HS_SPEED_TYPE & 3u) == 1u) ? 512 : 64;
    HS_UEP_MAXLEN(1) = c->mps;
    HS_UEP_MAXLEN(2) = c->mps;
}
static ctl_t *owner;             /* controller bound to the MSC function */
static uint8_t ep0_scratch[2] __attribute__((aligned(4)));

/* ---------- register accessors ---------- */
static volatile uint8_t *tctl(const ctl_t *c, unsigned ep) { return c->id ? &HS_UEP_TCTL(ep) : &USB_UEP_TCTL(ep); }
static volatile uint8_t *rctl(const ctl_t *c, unsigned ep) { return c->id ? &HS_UEP_RCTL(ep) : &USB_UEP_RCTL(ep); }
static volatile uint16_t *tlen(const ctl_t *c, unsigned ep) { return c->id ? &HS_UEP_TLEN(ep) : &USB_UEP_TLEN(ep); }
static uint16_t rxlen(const ctl_t *c) { return c->id ? HS_RX_LEN : USB_RX_LEN; }
static void set_addr(const ctl_t *c, uint8_t a)
{
    if (c->id) HS_DEV_AD = a & 0x7F;
    else USB_DEV_ADDR = (USB_DEV_ADDR & 0x80) | (a & 0x7F);
}
static void set_res(volatile uint8_t *r, uint8_t res) { *r = (*r & ~EP_RES_MASK) | res; }

/* ---------- bulk ops for the MSC layer (always routed to the owner) ---------- */
static void ep1_send(const uint8_t *b, uint16_t n)
{
    if (!owner || n > owner->mps) return;
    for (uint16_t i = 0; i < n; i++) owner->ep1[i] = b[i];
    *tlen(owner, 1) = n;
    set_res(tctl(owner, 1), EP_RES_ACK);
}
static void ep1_stall(void) { if (owner) { owner->halt_in = 1; set_res(tctl(owner, 1), EP_RES_STALL); } }
static void ep2_arm(void)   { if (owner) set_res(rctl(owner, 2), EP_RES_ACK); }
static void ep2_stall(void) { if (owner) { owner->halt_out = 1; set_res(rctl(owner, 2), EP_RES_STALL); } }
static const msc_hw_t msc_hw = { ep1_send, ep1_stall, ep2_arm, ep2_stall };

/* ---------- block device ---------- */
static int st_present(void) { return flash_size() != 0; }
static uint32_t st_blocks(void) { return flash_size() / MSC_BLOCK_SIZE; }
static int st_read(uint32_t lba, uint8_t *buf) { flash_read(lba * MSC_BLOCK_SIZE, buf, MSC_BLOCK_SIZE); return 0; }
#ifdef BRIDGE_RW
static int st_write(uint32_t lba, const uint8_t *buf) { return flash_write_sector(lba * MSC_BLOCK_SIZE, buf); }
static int st_writable(void) { return 1; }
#else
#define st_write 0
static int st_writable(void) { return 0; }
#endif
static const msc_storage_t msc_st = { st_present, st_blocks, st_read, st_write, st_writable };

/* ---------- endpoint reset ---------- */
static void eps_reset(ctl_t *c)
{
    *tlen(c, 0) = 0;
    *tctl(c, 0) = EP_RES_NAK;
    *rctl(c, 0) = EP_RES_ACK;
    *tlen(c, 1) = 0;
    *tctl(c, 1) = EP_RES_NAK;          /* DATA0 */
    *rctl(c, 2) = EP_RES_NAK;          /* DATA0, armed by SET_CONFIGURATION */
    c->halt_in = c->halt_out = 0;
    c->ep0_left = 0; c->ep0_zlp = 0; c->pending_addr = 0;
}

/* ---------- clocks ---------- */
static uint8_t use_fs, use_hs;

static void usb_clock_init(void)
{
    uint8_t m = (uint8_t)boot_usb_mask();
    if (clock_inherited() && m) {
        /* The bootloader (WCH's USBFS MSC_U-Disk example, identified by its descriptors)
         * works: keep its 48 MHz source exactly as configured.  On D8C parts it also gates
         * the USBHS block on, but only to clock the PHY PLL feeding USBFS - so never start
         * a second SIE/pull-up; use USBHS only if it was the sole controller left running. */
        use_fs = m & 1;
        use_hs = (m == 2);
        return;
    }
    uint32_t id = CHIP_ID >> 20;           /* 0x305 / 0x307 = D8C parts with USBHS PHY */
    if (id == 0x305 || id == 0x307) {
        /* WCH USBFS_RCC_Init for CH32V30x_D8C: 48 MHz from the USBHS PHY PLL */
        uint32_t v = RCC_CFGR2;
        v &= ~(CFGR2_USB48_PHY | CFGR2_PHYSRC_HSI | CFGR2_PREDIV_MASK | CFGR2_REFCLK_MASK);
        v |= CFGR2_USB48_PHY | CFGR2_PREDIV_2 | CFGR2_REFCLK_4M;
        if (!(RCC_CTLR & (1u << 17))) v |= CFGR2_PHYSRC_HSI;  /* no HSE: HSI 8 MHz /2 */
        RCC_CFGR2 = v;
        RCC_CFGR2 |= CFGR2_PHYPLL_ALIVE;
        RCC_AHBPCENR |= RCC_AHB_USBHS;
        use_hs = 1;
    }
    RCC_AHBPCENR |= RCC_AHB_USBFS;
    use_fs = 1;
    delay_ms(2);                            /* PHY PLL lock */
}

void usb_disconnect(void)
{
    if (use_fs) { USB_BASE_CTRL = UC_RESET_SIE | UC_CLR_ALL; USB_UDEV_CTRL = 0; }
    if (use_hs) HS_CONTROL = HS_UC_CLR_ALL | HS_UC_RESET_SIE;
}

/* Endpoint setup, mirroring WCH USBFS_Device_Endp_Init / USBHS_Device_Endp_Init.
 * Called after DMA_EN is set and again on every bus reset, exactly like the vendor code. */
static void fs_endp_init(ctl_t *c)
{
    USB_UEP4_1_MOD = UEP1_TX_EN;
    USB_UEP2_3_MOD = UEP2_RX_EN;
    USB_UEP_DMA(0) = (uint32_t)c->ep0;
    USB_UEP_DMA(1) = (uint32_t)c->ep1;
    USB_UEP_DMA(2) = (uint32_t)c->ep2;
    eps_reset(c);
}

static void hs_endp_init(ctl_t *c)
{
    HS_ENDP_CONFIG = (1u << 0) | (1u << 16) | (1u << 1) | (1u << 18); /* EP0 T/R, EP1 T, EP2 R */
    HS_UEP_MAXLEN(0) = 64;
    HS_UEP_MAXLEN(1) = 512;                /* buffers are 512; narrowed after speed is known */
    HS_UEP_MAXLEN(2) = 512;
    HS_UEP0_DMA = (uint32_t)c->ep0;
    HS_UEP_TX_DMA(1) = (uint32_t)c->ep1;
    HS_UEP_RX_DMA(2) = (uint32_t)c->ep2;
    eps_reset(c);
}

/* Order exactly as WCH USBFS_Device_Init: reset SIE, INT_EN, BASE_CTRL (DMA_EN), endpoints, port. */
static void fs_init(ctl_t *c)
{
    USB_BASE_CTRL = UC_RESET_SIE | UC_CLR_ALL;
    delay_us(10);
    USB_BASE_CTRL = 0;
    USB_INT_EN = UIE_SUSPEND | UIE_BUS_RST | UIE_TRANSFER;
    USB_BASE_CTRL = UC_DEV_PU_EN | UC_INT_BUSY | UC_DMA_EN;
    fs_endp_init(c);
    USB_DEV_ADDR = 0;
    USB_INT_FG = 0xFF;
    USB_UDEV_CTRL = UD_PD_DIS | UD_PORT_EN;
}

/* Order exactly as WCH USBHS_Device_Init (SPEED_HIGH; PHY falls back to FS if HS fails). */
static void hs_init(ctl_t *c)
{
    HS_CONTROL = HS_UC_CLR_ALL | HS_UC_RESET_SIE;
    delay_us(10);
    HS_CONTROL &= ~HS_UC_RESET_SIE;
    HS_HOST_CTRL = HS_UH_PHY_SUSPENDM;
    HS_CONTROL = HS_UC_DMA_EN | HS_UC_INT_BUSY | HS_UC_SPEED_HIGH;  /* as the bootloader */
    HS_INT_EN = HS_UIE_SETUP_ACT | HS_UIE_TRANSFER | HS_UIE_DETECT | HS_UIE_SUSPEND;
    hs_endp_init(c);
    HS_DEV_AD = 0;
    HS_INT_FG = 0xFF;
    HS_CONTROL |= HS_UC_DEV_PU_EN;
}

void usb_init(void)
{
    usb_clock_init();
    usb_disconnect();                      /* drops any pull-up the bootloader left */
    delay_ms(270);                         /* host sees a real unplug */
    msc_init(&msc_hw, &msc_st);
    if (use_fs) fs_init(&ctl[FS]);
    if (use_hs) hs_init(&ctl[HS]);
}

/* ---------- control endpoint ---------- */
static void ep0_stall(ctl_t *c)
{
    *tctl(c, 0) = c->tog | EP_RES_STALL;
    *rctl(c, 0) = c->tog | EP_RES_STALL;
}

static void ep0_chunk(ctl_t *c, uint8_t first)
{
    uint16_t n = c->ep0_left > 64 ? 64 : c->ep0_left;
    for (uint16_t i = 0; i < n; i++) c->ep0[i] = c->ep0_src[i];
    c->ep0_src += n; c->ep0_left -= n;
    if (n < 64) c->ep0_zlp = 0;
    *tlen(c, 0) = n;
    uint8_t tog = first ? c->tog : ((*tctl(c, 0) & c->tog) ^ c->tog);
    *tctl(c, 0) = tog | EP_RES_ACK;
}

static void ep0_reply(ctl_t *c, const uint8_t *d, uint16_t len, uint16_t wlen)
{
    c->ep0_src = d;
    c->ep0_left = len < wlen ? len : wlen;
    c->ep0_zlp = (c->ep0_left < wlen) && (c->ep0_left % 64 == 0);
    ep0_chunk(c, 1);
}

static void ep0_status_in(ctl_t *c) { *tlen(c, 0) = 0; *tctl(c, 0) = c->tog | EP_RES_ACK; }

static void handle_setup(ctl_t *c)
{
    const uint8_t *s = c->ep0;
    uint8_t  rt = s[0], rq = s[1];
    uint16_t wv = s[2] | s[3] << 8;
    uint16_t wi = s[4] | s[5] << 8;
    uint16_t wl = s[6] | s[7] << 8;

    *rctl(c, 0) = c->tog | EP_RES_ACK;     /* OUT data/status stages are DATA1 */
    *tctl(c, 0) = c->tog | EP_RES_NAK;
    c->pending_addr = 0; c->ep0_left = 0; c->ep0_zlp = 0;

    if ((rt & 0x60) == 0x20) {             /* class requests */
        if (rq == 0xFE && rt == 0xA1) { ep0_scratch[0] = 0; ep0_reply(c, ep0_scratch, 1, wl); return; }
        if (rq == 0xFF && rt == 0x21) { if (c == owner) msc_reset(); ep0_status_in(c); return; }
        ep0_stall(c); return;
    }
    if (rt & 0x60) { ep0_stall(c); return; }

    switch (rq) {
    case 6: {
        uint8_t type = wv >> 8, idx = wv & 0xFF;
        const uint8_t *d = 0; uint16_t n = 0;
        if (type == 1) { d = dev_desc; n = sizeof dev_desc; }
        else if (type == 2) { hs_update_speed(c); d = (c->mps == 512) ? cfg_hs : cfg_fs; n = sizeof cfg_fs; }
        else if (type == 6 && c->id) { d = qual_desc; n = sizeof qual_desc; }
        else if (type == 3) {
            if (idx == 0) d = str0; else if (idx == 1) d = str1; else if (idx == 2) d = str2; else if (idx == 3) d = str3;
            if (d) n = d[0];
        }
        if (!d) { ep0_stall(c); return; }
        ep0_reply(c, d, n, wl); return;
    }
    case 5:
        c->pending_addr = (wv & 0x7F) | 0x80;
        ep0_status_in(c); return;
    case 9:
        c->config = wv & 0xFF;
        eps_reset(c);
        *rctl(c, 0) = c->tog | EP_RES_ACK;
        if (c->config) {
            if (!owner) owner = c;
            if (owner == c) {
                hs_update_speed(c);
                msc_set_packet_size(c->mps);
                msc_reset(); set_res(rctl(c, 2), EP_RES_ACK); diag_configured();
            }
        }
        ep0_status_in(c); return;
    case 8:  ep0_scratch[0] = c->config; ep0_reply(c, ep0_scratch, 1, wl); return;
    case 10: ep0_scratch[0] = 0; ep0_reply(c, ep0_scratch, 1, wl); return;
    case 11: if (wv) { ep0_stall(c); return; } ep0_status_in(c); return;
    case 0:
        ep0_scratch[0] = 0; ep0_scratch[1] = 0;
        if ((rt & 0x1F) == 2) ep0_scratch[0] = ((wi & 0xFF) == 0x81) ? c->halt_in : ((wi & 0xFF) == 0x02) ? c->halt_out : 0;
        ep0_reply(c, ep0_scratch, 2, wl); return;
    case 1:
        if ((rt & 0x1F) == 2 && wv == 0) {
            uint8_t ep = wi & 0xFF;
            if ((ep == 0x81 || ep == 0x02) && !(c == owner && msc_halt_locked())) {
                if (ep == 0x81) { c->halt_in = 0;  *tctl(c, 1) = EP_RES_NAK; }
                else            { c->halt_out = 0; *rctl(c, 2) = EP_RES_NAK; }
                if (c == owner) msc_on_clear_halt(ep);
            }
        }
        ep0_status_in(c); return;
    case 3:
        if ((rt & 0x1F) == 2 && wv == 0 && c == owner) {
            uint8_t ep = wi & 0xFF;
            if (ep == 0x81) ep1_stall(); else if (ep == 0x02) ep2_stall();
        }
        ep0_status_in(c); return;
    default:
        ep0_stall(c); return;
    }
}

static void ep0_in_done(ctl_t *c)
{
    if (c->pending_addr) {
        set_addr(c, c->pending_addr);
        c->pending_addr = 0;
        *tctl(c, 0) = EP_RES_NAK;
    } else if (c->ep0_left || c->ep0_zlp) {
        ep0_chunk(c, 0);
    } else {
        *tctl(c, 0) = EP_RES_NAK;
    }
}

static void on_bus_reset(ctl_t *c)
{
    diag_bus_reset();
    set_addr(c, 0);
    c->config = 0;
    if (c->id) hs_endp_init(c); else fs_endp_init(c);
    if (c == owner) { msc_reset(); owner = 0; }
}

static void token(ctl_t *c, uint8_t st)
{
    uint8_t ep = st & UIS_ENDP;
    switch (st & UIS_TOKEN) {
    case UIS_TOK_SETUP:                    /* FS only; HS reports SETUP via SETUP_ACT */
        if (ep == 0) handle_setup(c);
        break;
    case UIS_TOK_IN:
        if (ep == 0) ep0_in_done(c);
        else if (ep == 1 && c == owner) {
            *tctl(c, 1) = ((*tctl(c, 1) ^ c->tog) & ~EP_RES_MASK) | EP_RES_NAK;
            msc_on_in_done();
        }
        break;
    case UIS_TOK_OUT:
        if (ep == 0) {
            *rctl(c, 0) = EP_RES_ACK;
            *tctl(c, 0) = EP_RES_NAK;
        } else if (ep == 2 && c == owner && (st & UIS_TOG_OK)) {
            uint16_t n = rxlen(c);
            *rctl(c, 2) = ((*rctl(c, 2) ^ c->tog) & ~EP_RES_MASK) | EP_RES_NAK;
            msc_on_out(c->ep2, n);
        }
        break;
    default:
        break;
    }
}

static void fs_poll(void)
{
    ctl_t *c = &ctl[FS];
    uint8_t fg = USB_INT_FG, st = USB_INT_ST;
    if (fg & UIF_TRANSFER)      { token(c, st); USB_INT_FG = UIF_TRANSFER; }
    else if (fg & UIF_BUS_RST)  { on_bus_reset(c); USB_INT_FG = UIF_BUS_RST; }
    else if (fg & UIF_SUSPEND)  { USB_INT_FG = UIF_SUSPEND; }
    else if (fg & 0x1F)         { USB_INT_FG = fg & 0x1F; }  /* FIFO_OV / HST_SOF etc. */
}

static void hs_poll(void)
{
    ctl_t *c = &ctl[HS];
    uint8_t fg = HS_INT_FG, st = HS_INT_ST;
    if (fg & HS_UIF_TRANSFER)        { token(c, st); HS_INT_FG = HS_UIF_TRANSFER; }
    else if (fg & HS_UIF_SETUP_ACT)  { handle_setup(c); HS_INT_FG = HS_UIF_SETUP_ACT; }
    else if (fg & HS_UIF_BUS_RST)    { on_bus_reset(c); HS_INT_FG = HS_UIF_BUS_RST; }
    else if (fg & HS_UIF_SUSPEND)    { HS_INT_FG = HS_UIF_SUSPEND; }
    else if (fg & 0x7F)              { HS_INT_FG = fg & 0x7F; }
}

void usb_poll(void)
{
    if (use_fs) fs_poll();
    if (use_hs) hs_poll();
}

#ifdef HOST_SIM
uint8_t *usb_sim_ep0(int which) { return ctl[which].ep0; }
#endif
