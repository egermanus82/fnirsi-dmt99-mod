/* USB Mass Storage Bulk-Only Transport + SCSI transparent command set.
 * Hardware-agnostic: the USB driver and the block device are injected,
 * so the exact same code runs on the CH32V307 and in the host test harness. */
#ifndef MSC_H
#define MSC_H
#include <stdint.h>

#define MSC_PKT_MAX    512u  /* largest bulk packet (high speed); full speed uses 64 */
#define MSC_BLOCK_SIZE 4096u   /* stock FatFs on the W25Q uses 4 KiB sectors */

typedef struct {
    void (*in_send)(const uint8_t *buf, uint16_t len); /* queue one IN packet on bulk IN  */
    void (*in_stall)(void);                            /* STALL bulk IN                   */
    void (*out_arm)(void);                             /* ACK the next bulk OUT packet    */
    void (*out_stall)(void);                           /* STALL bulk OUT                  */
} msc_hw_t;

typedef struct {
    int      (*present)(void);
    uint32_t (*blocks)(void);
    int      (*read)(uint32_t lba, uint8_t *buf);        /* 0 = ok, MSC_BLOCK_SIZE bytes */
    int      (*write)(uint32_t lba, const uint8_t *buf); /* 0 = ok; may be NULL          */
    int      (*writable)(void);
} msc_storage_t;

void msc_init(const msc_hw_t *hw, const msc_storage_t *st);
void msc_reset(void);                  /* bus reset / SET_CONFIGURATION / BOT reset */
void msc_set_packet_size(uint16_t mps); /* 64 (FS) or 512 (HS bulk) */
void msc_on_out(const uint8_t *pkt, uint16_t len);
void msc_on_in_done(void);
/* 1 while a BOT phase error is latched: CLEAR_FEATURE(HALT) must leave the
 * bulk pipes stalled until a Bulk-Only Mass Storage Reset arrives. */
int  msc_halt_locked(void);
/* Host cleared ENDPOINT_HALT and the driver reset the endpoint to DATA0/NAK. */
void msc_on_clear_halt(uint8_t ep_addr);

#endif
