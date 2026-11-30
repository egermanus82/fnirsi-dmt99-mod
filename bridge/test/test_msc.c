/* Host test harness for the BOT/SCSI layer: a fake USB pipe pair + RAM disk.
 * Simulates what Linux usb-storage does, including stall/clear-halt recovery. */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "msc.h"

#define NBLK 16
#ifndef PKT
#define PKT 64u
#endif
static uint8_t disk[NBLK][MSC_BLOCK_SIZE];
static int rw_mode;

/* ---- fake pipes ---- */
static uint8_t in_q[1 << 20]; static size_t in_len, last_off, last_n;
static int in_pending, in_stalled, out_stalled, out_armed;

static void hw_in_send(const uint8_t *b, uint16_t n) {
    if (in_pending) { printf("FAIL: IN queued twice\n"); exit(1); }
    if (in_stalled) { printf("FAIL: IN queued on a stalled pipe\n"); exit(1); }
    if (n > PKT) { printf("FAIL: IN packet > %u\n", PKT); exit(1); }
    last_off = in_len; last_n = n;
    memcpy(in_q + in_len, b, n); in_len += n; in_pending = 1;
}
static void hw_in_stall(void) { in_stalled = 1; }
static void hw_out_arm(void) { out_armed = 1; }
static void hw_out_stall(void) { out_stalled = 1; out_armed = 0; }
static const msc_hw_t HW = { hw_in_send, hw_in_stall, hw_out_arm, hw_out_stall };

static int st_present(void) { return 1; }
static uint32_t st_blocks(void) { return NBLK; }
static int st_read(uint32_t lba, uint8_t *b) { memcpy(b, disk[lba], MSC_BLOCK_SIZE); return 0; }
static int st_write(uint32_t lba, const uint8_t *b) { memcpy(disk[lba], b, MSC_BLOCK_SIZE); return 0; }
static int st_writable(void) { return rw_mode; }
static const msc_storage_t ST = { st_present, st_blocks, st_read, st_write, st_writable };

/* drain IN: host keeps reading packets until a short one, a stall, or `want` bytes */
static size_t host_read(size_t want) {
    size_t got = 0;               /* data starts at in_q[0] (send_cbw reset in_len) */
    while (got < want) {
        if (in_stalled) break;
        if (!in_pending) { printf("FAIL: device idle while host waits for %zu bytes\n", want - got); exit(1); }
        size_t n = last_n; got += n; in_pending = 0;
        msc_on_in_done();         /* may queue the next packet or the CSW */
        if (n < PKT) break;
    }
    return got;
}
static void clear_halt_in(void) {
    if (msc_halt_locked()) return;
    in_stalled = 0; msc_on_clear_halt(0x81);
}
static void clear_halt_out(void) {
    if (msc_halt_locked()) return;
    out_stalled = 0; msc_on_clear_halt(0x02);
}
static void host_write(const uint8_t *d, size_t n) {
    for (size_t o = 0; o < n; o += PKT) {
        if (out_stalled) return;
        if (!out_armed) { printf("FAIL: OUT not armed at offset %zu\n", o); exit(1); }
        out_armed = 0;
        size_t k = n - o < PKT ? n - o : PKT;
        msc_on_out(d + o, (uint16_t)k);
    }
}

/* read CSW, performing stall recovery like Linux */
typedef struct { uint32_t tag, residue; uint8_t status; } csw_t;
static csw_t host_csw(void) {
    csw_t c = {0};
    if (in_stalled) clear_halt_in();
    if (out_stalled) clear_halt_out();
    if (!in_pending) { printf("FAIL: no CSW queued\n"); exit(1); }
    if (last_n != 13) { printf("FAIL: CSW length %zu\n", last_n); exit(1); }
    in_pending = 0;
    const uint8_t *p = in_q + last_off;
    memcpy(&c.tag, p + 4, 4); memcpy(&c.residue, p + 8, 4); c.status = p[12];
    uint32_t sig; memcpy(&sig, p, 4);
    if (sig != 0x53425355u) { printf("FAIL: bad CSW signature %08x\n", sig); exit(1); }
    msc_on_in_done();
    return c;
}

static uint32_t next_tag = 0x1000;
static uint32_t send_cbw(const uint8_t *cdb, int cdblen, uint32_t dlen, int dir_in) {
    uint8_t cbw[31] = {0};
    uint32_t sig = 0x43425355u, tag = next_tag++;
    memcpy(cbw, &sig, 4); memcpy(cbw + 4, &tag, 4); memcpy(cbw + 8, &dlen, 4);
    cbw[12] = dir_in ? 0x80 : 0; cbw[13] = 0; cbw[14] = (uint8_t)cdblen; memcpy(cbw + 15, cdb, cdblen);
    if (!out_armed) { printf("FAIL: device not ready for CBW\n"); exit(1); }
    out_armed = 0;
    in_len = 0;
    msc_on_out(cbw, 31);
    return tag;
}

static int fails, checks;
#define CHECK(c, ...) do { checks++; if (!(c)) { fails++; printf("  FAIL %s:%d: ", __FILE__, __LINE__); printf(__VA_ARGS__); printf("\n"); } } while (0)

static void expect_csw(uint32_t tag, uint8_t st, uint32_t res, const char *what) {
    csw_t c = host_csw();
    CHECK(c.tag == tag, "%s: tag %x != %x", what, c.tag, tag);
    CHECK(c.status == st, "%s: status %u != %u", what, c.status, st);
    CHECK(c.residue == res, "%s: residue %u != %u", what, c.residue, res);
}

static void request_sense(uint8_t key, uint8_t asc, const char *what) {
    uint8_t cdb[6] = {0x03, 0, 0, 0, 18, 0};
    uint32_t t = send_cbw(cdb, 6, 18, 1);
    size_t n = host_read(18);
    CHECK(n == 18, "%s sense len %zu", what, n);
    CHECK((in_q[2] & 0xF) == key && in_q[12] == asc, "%s: sense %x/%02x expected %x/%02x", what, in_q[2] & 0xF, in_q[12], key, asc);
    expect_csw(t, 0, 0, "REQUEST SENSE");
}

static void reset_all(int rw) {
    rw_mode = rw; in_len = 0; in_pending = in_stalled = out_stalled = 0; out_armed = 1;
    msc_init(&HW, &ST);
    msc_set_packet_size(PKT);
}

int main(void) {
    for (int b = 0; b < NBLK; b++) for (unsigned i = 0; i < MSC_BLOCK_SIZE; i++) disk[b][i] = (uint8_t)(b * 31 + i * 7);

    printf("[1] INQUIRY\n"); reset_all(0);
    { uint8_t cdb[6] = {0x12, 0, 0, 0, 36, 0}; uint32_t t = send_cbw(cdb, 6, 36, 1);
      size_t n = host_read(36); CHECK(n == 36, "len %zu", n);
      CHECK(memcmp(in_q + 8, "FNIRSI", 6) == 0, "vendor"); CHECK(in_q[1] == 0x80, "RMB");
      expect_csw(t, 0, 0, "INQUIRY"); }

    printf("[2] INQUIRY with oversized alloc (short data -> stall -> CSW residue)\n");
    { uint8_t cdb[6] = {0x12, 0, 0, 0, 0xFF, 0}; uint32_t t = send_cbw(cdb, 6, 255, 1);
      size_t n = host_read(255); CHECK(n == 36, "len %zu", n); CHECK(in_stalled, "IN should stall");
      expect_csw(t, 0, 255 - 36, "INQUIRY long"); }

    printf("[3] TEST UNIT READY / READ CAPACITY\n");
    { uint8_t cdb[6] = {0}; uint32_t t = send_cbw(cdb, 6, 0, 0); expect_csw(t, 0, 0, "TUR"); }
    { uint8_t cdb[10] = {0x25}; uint32_t t = send_cbw(cdb, 10, 8, 1); size_t n = host_read(8);
      CHECK(n == 8, "len"); CHECK(in_q[3] == NBLK - 1 && in_q[6] == 0x10, "cap bytes %02x %02x", in_q[3], in_q[6]);
      expect_csw(t, 0, 0, "READ CAPACITY"); }

    printf("[4] MODE SENSE(6) reports write-protect in RO mode\n");
    { uint8_t cdb[6] = {0x1A, 0, 0x3F, 0, 192, 0}; uint32_t t = send_cbw(cdb, 6, 192, 1); size_t n = host_read(192);
      CHECK(n == 4 && in_q[2] == 0x80, "WP byte %02x len %zu", in_q[2], n); expect_csw(t, 0, 188, "MODE SENSE"); }

    printf("[5] READ(10) 3 blocks from LBA 5, data integrity\n");
    { uint8_t cdb[10] = {0x28, 0, 0, 0, 0, 5, 0, 0, 3, 0}; uint32_t t = send_cbw(cdb, 10, 3 * MSC_BLOCK_SIZE, 1);
      size_t n = host_read(3 * MSC_BLOCK_SIZE); CHECK(n == 3 * MSC_BLOCK_SIZE, "len %zu", n);
      CHECK(memcmp(in_q, disk[5], 3 * MSC_BLOCK_SIZE) == 0, "data mismatch"); CHECK(!in_stalled, "no stall");
      expect_csw(t, 0, 0, "READ10"); }

    printf("[6] READ(10) out of range -> CHECK CONDITION, sense 05/21\n");
    { uint8_t cdb[10] = {0x28, 0, 0, 0, 0, 15, 0, 0, 2, 0}; uint32_t t = send_cbw(cdb, 10, 2 * MSC_BLOCK_SIZE, 1);
      host_read(2 * MSC_BLOCK_SIZE); expect_csw(t, 1, 2 * MSC_BLOCK_SIZE, "READ10 OOR"); request_sense(5, 0x21, "OOR"); }

    printf("[7] WRITE(10) in RO mode: data swallowed, fails with DATA PROTECT, disk untouched\n");
    { static uint8_t junk[MSC_BLOCK_SIZE]; memset(junk, 0xAA, sizeof junk);
      uint8_t before[MSC_BLOCK_SIZE]; memcpy(before, disk[2], sizeof before);
      uint8_t cdb[10] = {0x2A, 0, 0, 0, 0, 2, 0, 0, 1, 0}; uint32_t t = send_cbw(cdb, 10, MSC_BLOCK_SIZE, 0);
      host_write(junk, sizeof junk); expect_csw(t, 1, 0, "WRITE RO");
      CHECK(memcmp(before, disk[2], sizeof before) == 0, "disk modified in RO mode!"); request_sense(7, 0x27, "WP"); }

    printf("[8] Unknown opcode with data-in -> stall + fail, sense 05/20\n");
    { uint8_t cdb[12] = {0xA1}; uint32_t t = send_cbw(cdb, 12, 512, 1); host_read(512);
      expect_csw(t, 1, 512, "ATA PT"); request_sense(5, 0x20, "unknown op"); }

    printf("[9] Invalid CBW -> phase error, survives clear-halt, cleared by BOT reset\n");
    { uint8_t bad[31] = {1, 2, 3}; out_armed = 0; msc_on_out(bad, 31);
      CHECK(in_stalled && out_stalled, "both pipes must stall");
      clear_halt_in(); clear_halt_out(); CHECK(msc_halt_locked(), "must remain locked");
      msc_reset(); in_stalled = out_stalled = 0; in_pending = 0; out_armed = 1; /* driver re-arms on reset */
      uint8_t cdb[6] = {0}; uint32_t t = send_cbw(cdb, 6, 0, 0); expect_csw(t, 0, 0, "TUR after reset"); }

    printf("[10] RW mode: WRITE(10) 2 blocks then READ back\n"); reset_all(1);
    { static uint8_t data[2 * MSC_BLOCK_SIZE]; for (size_t i = 0; i < sizeof data; i++) data[i] = (uint8_t)(i ^ 0x5A);
      uint8_t cdb[10] = {0x2A, 0, 0, 0, 0, 9, 0, 0, 2, 0}; uint32_t t = send_cbw(cdb, 10, sizeof data, 0);
      host_write(data, sizeof data); expect_csw(t, 0, 0, "WRITE RW");
      CHECK(memcmp(disk[9], data, sizeof data) == 0, "written data mismatch");
      uint8_t rc[10] = {0x28, 0, 0, 0, 0, 9, 0, 0, 2, 0}; t = send_cbw(rc, 10, sizeof data, 1);
      host_read(sizeof data); CHECK(memcmp(in_q, data, sizeof data) == 0, "readback mismatch"); expect_csw(t, 0, 0, "READ RW"); }

    printf("[11] REQUEST SENSE after success reports NO SENSE\n"); request_sense(0, 0, "clean");

    printf("\n%d checks, %d failures\n", checks, fails);
    return fails ? 1 : 0;
}
