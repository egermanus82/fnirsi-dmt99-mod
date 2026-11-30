/* USB MSC Bulk-Only Transport (BOT) + minimal SCSI block command set.
 * Spec refs: USB MSC BOT 1.0 (13 cases), SPC-2/SBC-2.  No libc required. */
#include "msc.h"

enum {
    S_CBW,        /* waiting for a Command Block Wrapper on bulk OUT    */
    S_DATA_IN,    /* streaming data to the host                         */
    S_DATA_OUT,   /* receiving data from the host                       */
    S_CSW,        /* CSW queued on bulk IN, waiting for it to complete  */
    S_STALL_CSW,  /* bulk IN stalled, CSW goes out after CLEAR_FEATURE  */
    S_PHASE_ERR   /* invalid CBW: both pipes stalled until BOT reset    */
};

#define CBW_SIG 0x43425355u
#define CSW_SIG 0x53425355u

#define SK_NO_SENSE        0x0
#define SK_NOT_READY       0x2
#define SK_MEDIUM_ERROR    0x3
#define SK_ILLEGAL_REQUEST 0x5
#define SK_DATA_PROTECT    0x7

static const msc_hw_t      *hw;
static const msc_storage_t *st;

static uint8_t  state;
static uint16_t pkt = 64;      /* bulk max packet size for the current link speed */
static uint8_t  out_stalled;
static uint32_t tag, dlen, residue;
static uint8_t  status;
static uint8_t  sense_key, sense_asc, sense_ascq;

/* data phase bookkeeping */
static const uint8_t *src;      /* small responses                         */
static uint32_t xfer_left;      /* bytes still to move in the data phase   */
static uint8_t  streaming;      /* 1 = data comes from / goes to blocks    */
static uint8_t  discard;        /* DATA_OUT being swallowed (write-protect)*/
static uint32_t cur_lba;
static uint32_t blk_off;        /* offset within blkbuf                    */

static uint8_t blkbuf[MSC_BLOCK_SIZE] __attribute__((aligned(4)));
static uint8_t resp[36] __attribute__((aligned(4)));
static uint8_t cswbuf[13] __attribute__((aligned(4)));

static void bzero8(uint8_t *p, uint32_t n) { while (n--) *p++ = 0; }
static void bcopy8(uint8_t *d, const uint8_t *s, uint32_t n) { while (n--) *d++ = *s++; }
static uint32_t rd_le32(const uint8_t *p) { return p[0] | p[1] << 8 | p[2] << 16 | (uint32_t)p[3] << 24; }
static uint32_t rd_be32(const uint8_t *p) { return (uint32_t)p[0] << 24 | p[1] << 16 | p[2] << 8 | p[3]; }
static void wr_le32(uint8_t *p, uint32_t v) { p[0] = v; p[1] = v >> 8; p[2] = v >> 16; p[3] = v >> 24; }
static void wr_be32(uint8_t *p, uint32_t v) { p[0] = v >> 24; p[1] = v >> 16; p[2] = v >> 8; p[3] = v; }

static void set_sense(uint8_t k, uint8_t asc, uint8_t ascq) { sense_key = k; sense_asc = asc; sense_ascq = ascq; }

static void out_arm(void) { if (!out_stalled) hw->out_arm(); }
static void out_stall(void) { out_stalled = 1; hw->out_stall(); }

static void send_csw(void)
{
    wr_le32(cswbuf + 0, CSW_SIG);
    wr_le32(cswbuf + 4, tag);
    wr_le32(cswbuf + 8, residue);
    cswbuf[12] = status;
    state = S_CSW;
    hw->in_send(cswbuf, sizeof cswbuf);
}

/* Fail a command: residue = whole host length, stall the pipe that carries data. */
static void fail(uint8_t dir_in, uint8_t k, uint8_t asc, uint8_t ascq)
{
    set_sense(k, asc, ascq);
    status = 1;
    residue = dlen;
    if (dlen == 0) { send_csw(); return; }
    if (dir_in) { state = S_STALL_CSW; hw->in_stall(); }
    else        { out_stall(); send_csw(); }
}

static void pump_in(void)
{
    uint16_t n = xfer_left > pkt ? pkt : (uint16_t)xfer_left;
    const uint8_t *p;
    if (streaming) {
        if (blk_off == MSC_BLOCK_SIZE) {
            if (st->read(cur_lba, blkbuf) != 0) {
                set_sense(SK_MEDIUM_ERROR, 0x11, 0x00);
                status = 1; residue += xfer_left; xfer_left = 0;
                state = S_STALL_CSW; hw->in_stall();
                return;
            }
            cur_lba++; blk_off = 0;
        }
        p = blkbuf + blk_off; blk_off += n;
    } else {
        p = src; src += n;
    }
    xfer_left -= n;
    hw->in_send(p, n);
}

/* Begin a data-IN phase that the device can supply `actual` bytes for. */
static void start_in(uint8_t host_dir_in, uint32_t actual)
{
    uint32_t n = actual < dlen ? actual : dlen;
    if (dlen && !host_dir_in) { /* case 10: Ho <> Di */
        status = 2; residue = dlen; out_stall(); send_csw(); return;
    }
    status = 0;
    residue = dlen - n;
    xfer_left = n;
    if (n == 0) {
        if (residue) { state = S_STALL_CSW; hw->in_stall(); }
        else send_csw();
        return;
    }
    state = S_DATA_IN;
    pump_in();
}

static void respond(uint8_t dir_in, const uint8_t *buf, uint32_t len)
{
    streaming = 0; src = buf;
    start_in(dir_in, len);
}

static void no_data_ok(uint8_t dir_in)
{
    status = 0;
    if (dlen == 0) { residue = 0; send_csw(); return; }
    /* case 4/9: host expects data the command does not have */
    residue = dlen;
    if (dir_in) { state = S_STALL_CSW; hw->in_stall(); }
    else        { out_stall(); send_csw(); }
}

static void scsi(const uint8_t *cb, uint8_t dir_in)
{
    uint8_t op = cb[0];
    uint32_t blocks = st->present() ? st->blocks() : 0;

    if (op != 0x03) set_sense(SK_NO_SENSE, 0, 0);

    switch (op) {
    case 0x00: /* TEST UNIT READY */
        if (!blocks) { fail(dir_in, SK_NOT_READY, 0x3A, 0); return; }
        no_data_ok(dir_in); return;

    case 0x03: /* REQUEST SENSE */
        bzero8(resp, 18);
        resp[0] = 0x70; resp[2] = sense_key; resp[7] = 10;
        resp[12] = sense_asc; resp[13] = sense_ascq;
        set_sense(SK_NO_SENSE, 0, 0);
        respond(dir_in, resp, cb[4] < 18 ? cb[4] : 18); return;

    case 0x12: /* INQUIRY */
        if (cb[1] & 1) { fail(dir_in, SK_ILLEGAL_REQUEST, 0x24, 0); return; }
        bzero8(resp, 36);
        resp[1] = 0x80;  /* removable */
        resp[2] = 0x04;  /* SPC-2 */
        resp[3] = 0x02;
        resp[4] = 31;
        bcopy8(resp + 8,  (const uint8_t *)"FNIRSI  ", 8);
        bcopy8(resp + 16, (const uint8_t *)"DMT-99 AssetFlsh", 16);
        bcopy8(resp + 32, (const uint8_t *)"1.0 ", 4);
        respond(dir_in, resp, cb[4] < 36 ? cb[4] : 36); return;

    case 0x1A: /* MODE SENSE(6) */
        bzero8(resp, 4);
        resp[0] = 3; resp[2] = st->writable() ? 0x00 : 0x80;
        respond(dir_in, resp, cb[4] < 4 ? cb[4] : 4); return;

    case 0x5A: { /* MODE SENSE(10) */
        uint32_t alloc = (uint32_t)cb[7] << 8 | cb[8];
        bzero8(resp, 8);
        resp[1] = 6; resp[3] = st->writable() ? 0x00 : 0x80;
        respond(dir_in, resp, alloc < 8 ? alloc : 8); return;
    }

    case 0x1B: /* START STOP UNIT */
    case 0x1E: /* PREVENT ALLOW MEDIUM REMOVAL */
    case 0x2F: /* VERIFY(10) */
    case 0x35: /* SYNCHRONIZE CACHE(10) */
        no_data_ok(dir_in); return;

    case 0x23: { /* READ FORMAT CAPACITIES */
        uint32_t alloc = (uint32_t)cb[7] << 8 | cb[8];
        if (!blocks) { fail(dir_in, SK_NOT_READY, 0x3A, 0); return; }
        bzero8(resp, 12);
        resp[3] = 8;
        wr_be32(resp + 4, blocks);
        wr_be32(resp + 8, MSC_BLOCK_SIZE);
        resp[8] = 0x02; /* formatted media */
        respond(dir_in, resp, alloc < 12 ? alloc : 12); return;
    }

    case 0x25: /* READ CAPACITY(10) */
        if (!blocks) { fail(dir_in, SK_NOT_READY, 0x3A, 0); return; }
        wr_be32(resp + 0, blocks - 1);
        wr_be32(resp + 4, MSC_BLOCK_SIZE);
        respond(dir_in, resp, 8); return;

    case 0x28: { /* READ(10) */
        uint32_t lba = rd_be32(cb + 2), cnt = (uint32_t)cb[7] << 8 | cb[8];
        if (!blocks) { fail(dir_in, SK_NOT_READY, 0x3A, 0); return; }
        if (lba >= blocks || cnt > blocks - lba) { fail(dir_in, SK_ILLEGAL_REQUEST, 0x21, 0); return; }
        streaming = 1; cur_lba = lba; blk_off = MSC_BLOCK_SIZE;
        start_in(dir_in, cnt * MSC_BLOCK_SIZE); return;
    }

    case 0x2A: { /* WRITE(10) */
        uint32_t lba = rd_be32(cb + 2), cnt = (uint32_t)cb[7] << 8 | cb[8];
        uint32_t want = cnt * MSC_BLOCK_SIZE;
        if (!blocks) { fail(0, SK_NOT_READY, 0x3A, 0); return; }
        if (dlen && dir_in) { status = 2; residue = dlen; state = S_STALL_CSW; hw->in_stall(); return; }
        if (lba >= blocks || cnt > blocks - lba) { fail(0, SK_ILLEGAL_REQUEST, 0x21, 0); return; }
        if (dlen == 0) { status = 0; residue = 0; send_csw(); return; }
        discard = !(st->writable() && st->write);
        if (discard) set_sense(SK_DATA_PROTECT, 0x27, 0);
        status = discard ? 1 : 0;
        xfer_left = want < dlen ? want : dlen;
        residue = dlen - xfer_left;
        if (xfer_left < want && !discard) status = 1; /* host sent less than CDB asked */
        cur_lba = lba; blk_off = 0;
        if (xfer_left == 0) { out_stall(); send_csw(); return; }
        state = S_DATA_OUT;
        out_arm();
        return;
    }

    default:
        fail(dir_in, SK_ILLEGAL_REQUEST, 0x20, 0); return;
    }
}

void msc_init(const msc_hw_t *h, const msc_storage_t *s) { hw = h; st = s; msc_reset(); }
void msc_set_packet_size(uint16_t mps) { pkt = (mps == 512) ? 512 : 64; }

void msc_reset(void)
{
    state = S_CBW; out_stalled = 0;
    xfer_left = 0; streaming = 0; discard = 0;
    set_sense(SK_NO_SENSE, 0, 0);
}

void msc_on_out(const uint8_t *pkt, uint16_t len)
{
    if (state == S_CBW) {
        if (len != 31 || rd_le32(pkt) != CBW_SIG || pkt[14] < 1 || pkt[14] > 16) {
            state = S_PHASE_ERR;
            out_stall(); hw->in_stall();
            return;
        }
        tag = rd_le32(pkt + 4);
        dlen = rd_le32(pkt + 8);
        if ((pkt[13] & 0x0F) != 0) { /* only LUN 0 */
            fail(pkt[12] & 0x80, SK_ILLEGAL_REQUEST, 0x25, 0);
            return;
        }
        scsi(pkt + 15, (pkt[12] & 0x80) != 0);
        return;
    }
    if (state == S_DATA_OUT) {
        uint16_t n = len > xfer_left ? (uint16_t)xfer_left : len;
        if (!discard) {
            bcopy8(blkbuf + blk_off, pkt, n);
            blk_off += n;
            if (blk_off == MSC_BLOCK_SIZE) {
                if (st->write(cur_lba, blkbuf) != 0) {
                    set_sense(SK_MEDIUM_ERROR, 0x0C, 0x00);
                    status = 1; discard = 1;
                }
                cur_lba++; blk_off = 0;
            }
        }
        xfer_left -= n;
        if (xfer_left == 0) send_csw();
        else out_arm();
        return;
    }
    /* unexpected OUT in any other state: ignore (endpoint stays NAK) */
}

void msc_on_in_done(void)
{
    switch (state) {
    case S_DATA_IN:
        if (xfer_left) { pump_in(); return; }
        if (residue) { state = S_STALL_CSW; hw->in_stall(); return; }
        send_csw();
        return;
    case S_CSW:
        state = S_CBW;
        out_arm();
        return;
    default:
        return;
    }
}

int msc_halt_locked(void) { return state == S_PHASE_ERR; }

void msc_on_clear_halt(uint8_t ep_addr)
{
    if (state == S_PHASE_ERR) return;
    if (ep_addr & 0x80) {
        if (state == S_STALL_CSW) send_csw();
    } else {
        out_stalled = 0;
        if (state == S_CBW || state == S_DATA_OUT) hw->out_arm();
    }
}
