# Generates the USBHS variant of test_usb.c (same harness, HS controller + SETUP_ACT path).
s=open('test/test_usb.c').read()
s=s.replace('static uint32_t ahb = (1u << 12);','static uint32_t ahb = (1u << 11);')
s=s.replace('''    CHECK(fs[0] == 0x29, "BASE_CTRL should be PU|INT_BUSY|DMA (0x29), got %02x", fs[0]);

    /* bus reset */
    fs[0x06] = 0x01; usb_poll();''','''    printf("HS after init: CONTROL=%02x HOST=%02x\\n", hs[0], hs[1]);
    CHECK(hs[0] == 0x39, "HS CONTROL should be PU|INT_BUSY|DMA|SPEED_HIGH (0x39) like the bootloader, got %02x", hs[0]);
    hs[0x0A] = 0x01; usb_poll();''')
s=s.replace('uint8_t *b = usb_sim_ep0(0);','uint8_t *b = usb_sim_ep0(1);')
s=s.replace('''    fs[0x08] = 8; fs[0x07] = 0x30; fs[0x06] = 0x02; usb_poll();
    printf("after SETUP: TCTL0=%02x TLEN0=%u RCTL0=%02x INT_FG=%02x\\n", fs[0x32], fs[0x30] | fs[0x31] << 8, fs[0x33], fs[0x06]);
    CHECK((fs[0x32] & 3) == 0, "EP0 IN not armed (res=%u)", fs[0x32] & 3);
    CHECK(fs[0x32] & 0x04, "EP0 IN must be DATA1");
    CHECK((fs[0x30] | fs[0x31] << 8) == 18, "TLEN should be 18");''','''    hs[0x0C] = 8; hs[0x0A] = 0x20; usb_poll();
    printf("HS after SETUP: TCTL0=%02x TLEN0=%u\\n", hs[0xDA], hs[0xD8] | hs[0xD9] << 8);
    CHECK((hs[0xDA] & 3) == 0, "EP0 IN not armed");
    CHECK(hs[0xDA] & 0x08, "EP0 IN must be DATA1");
    CHECK((hs[0xD8] | hs[0xD9] << 8) == 18, "TLEN should be 18");''')
open('build/test_usb_hs.c','w').write(s)
