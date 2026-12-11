/* Persistent bytes borrowed from the inactive MQTT stream, after slot 3.
   direct_ipd_remaining also invalidates staged data on the resident RX reset. */
#define DIRECT_RECV_REQUEST 4u
#define DIRECT_RECV_BYTES 8u
#define DIRECT_RX_CHUNK 160u
#ifdef NETCHESSZX_HOST_TEST
static uint8_t direct_passive_scratch[DIRECT_RX_CHUNK + 2u];
#define DIRECT_RX_STATE direct_passive_scratch
#else
#define DIRECT_RX_STATE ((uint8_t *)(SPECTRUM_MQTT_RUNTIME_ASSETS_END + 49u))
#endif
#define DIRECT_RX_CURSOR DIRECT_RX_STATE[0]
#define DIRECT_RX_PENDING DIRECT_RX_STATE[1]
#define DIRECT_RX_DATA (DIRECT_RX_STATE + 2u)
typedef char direct_passive_storage_fits[49u + 2u + DIRECT_RX_CHUNK <= 223u ? 1 : -1];

#if !DIRECT_AT_ASM
static uint8_t direct_send_command_ovl(void);
static uint8_t direct_wait_for_ok_ovl(uint16_t frames) __z88dk_fastcall;
#endif
static uint8_t direct_feed_payload_byte_ovl(uint8_t c)
#if DIRECT_ASM_KERNELS
    __z88dk_fastcall
#endif
    ;
#if DIRECT_ASM_KERNELS
uint8_t netchesszx_asm_line_has(const char *prefix) __z88dk_fastcall;
#define direct_line_has(prefix) netchesszx_asm_line_has(prefix)
#else
static uint8_t direct_line_has(const char *prefix) __z88dk_fastcall
{
    const char *a = line_buf;

    while (*prefix != '\0') {
        if (*a++ != *prefix++) {
            return 0u;
        }
    }
    return 1u;
}
#endif

static const char direct_at_ciprecvdata[] = "AT+CIPRECVDATA";

#if !DIRECT_AT_ASM
static void direct_passive_notice_ovl(void)
{
    char *p = line_buf + 5;
    uint8_t link = 0u;

    if (!direct_line_has("+IPD,")) {
        return;
    }
    if (p[1] == ',') {
        link = direct_digit_value(*p);
        p += 2;
    }
    if (link > 4u || !direct_is_digit(*p)) {
        return;
    }
    while (direct_is_digit(*++p)) {
    }
    if (*p != '\0') {
        return;
    }
    if (active_link != 0xffu && link != active_link) {
        direct_intruder_link = link;
    } else {
        direct_ipd_link = link;
        DIRECT_RX_PENDING = 2u;
    }
}
#endif

/* AT 1.7: +CIPRECVDATA,n:data; AT 2.x: +CIPRECVDATA:n,data. */
#if DIRECT_ASM_KERNELS
/* Reuse the resident decimal parser with a two-byte stack local. A recognized
   but rejected header keeps cursor 2/pending 1 and leaves staging intact. */
typedef char direct_recv_asm_contract[
    SPECTRUM_NET_LINE_MAX == 48 && DIRECT_RX_CHUNK == 160 &&
    DIRECT_RECV_REQUEST == 4 && DIRECT_RECV_BYTES == 8 ? 1 : -1];
static uint8_t direct_parse_recv_header_ovl(void) __naked
{
#asm
    EXTERN _netchess_mqtt_session_parse_u16_token
#ifdef NETCHESSZX_NEXT_BANKING
    defc dprh_state = 0x39f9+49
#else
    defc dprh_state = 0x64fa+49
#endif
    ld a,(_line_pos)
    sub 15
    cp 33
    jr nc,dprh_fail
    ld hl,_direct_at_ciprecvdata+2
    call _netchesszx_asm_line_has
    dec l
    jr nz,dprh_fail
    ld hl,dprh_state
    ld (hl),2
    inc hl
    ld (hl),1
    ld hl,_line_buf+13
    ld a,(hl)
    sub '0'
    cp 10
    ld de,0
    ; An embedded NUL can leave line_pos long enough to accept an empty count.
    jr nc,dprh_delimiter
    ex de,hl
    push hl
    add hl,sp
    push hl                 ; output local
    push de                 ; line_buf + 13
    call _netchess_mqtt_session_parse_u16_token
    pop de
    ld a,h
    or l
    jr z,dprh_fail
    ld a,d
    or a
    jr nz,dprh_fail
    ld a,e
    cp 161
    jr nc,dprh_fail
dprh_delimiter:
    ld a,(hl)
    cp ':'
    jr z,dprh_separator
    cp ','
    jr nz,dprh_fail
dprh_separator:
    ld a,(_line_buf+12)
    xor (hl)
    cp 22
    jr nz,dprh_fail
    inc hl
    ld a,(hl)
    or a
    jr nz,dprh_fail
    ld (_direct_ipd_remaining),de
    xor a
    ld (dprh_state),a
    ld hl,_direct_ipd_accept
    res 2,(hl)
    ld a,e
    or a
    jr z,dprh_ready
    set 3,(hl)
dprh_ready:
    call _reset_line_buf
    ld l,1
    ret
dprh_fail:
    ld l,0
    ret
#endasm
}
#else
static uint8_t direct_parse_recv_header_ovl(void)
{
    uint8_t n = 0u;
    char *p = line_buf + 12;

    if (line_pos < 15u || line_pos >= SPECTRUM_NET_LINE_MAX ||
        !direct_line_has(direct_at_ciprecvdata + 2)) {
        return 0u;
    }
    DIRECT_RX_PENDING = 1u;
    DIRECT_RX_CURSOR = 2u; /* header seen; a valid one resets it below */
    while ((uint8_t)(*++p - '0') <= 9u) {
        uint8_t digit = (uint8_t)(*p - '0');
        if (n > 16u || (n == 16u && digit != 0u)) {
            return 0u;
        }
        n = (uint8_t)(n * 10u + digit);
    }
    if ((*p != ':' && *p != ',') ||
        ((uint8_t)(*p ^ line_buf[12]) != (uint8_t)(',' ^ ':')) ||
        p[1] != '\0') {
        return 0u;
    }
    direct_ipd_remaining = n;
    DIRECT_RX_CURSOR = 0u;
    direct_ipd_accept &= (uint8_t)~DIRECT_RECV_REQUEST;
    if (n != 0u) {
        direct_ipd_accept |= DIRECT_RECV_BYTES;
    }
    reset_line_buf();
    return 1u;
}
#endif

#if !DIRECT_AT_ASM
static void direct_receive_ovl(void)
{
    uint8_t ok;

    direct_ipd_link = active_link == 0xffu ? 0u : active_link;
    --DIRECT_RX_PENDING;
    /* The staging cursor is dead until a header: 1 while this read answers
       a notice, 2 on an invalid header, 0 on a valid one. A +IPD the ESP
       prints while the read is in flight belongs to the next read. */
    DIRECT_RX_CURSOR = DIRECT_RX_PENDING;
    reset_line_buf();
    direct_ipd_accept |= DIRECT_RECV_REQUEST;
    ok = direct_send_link_u16_cmd_ovl(direct_at_ciprecvdata, active_link,
                                      DIRECT_RX_CHUNK) &&
         direct_wait_for_ok_ovl(WAIT_MED);
    if (direct_ipd_accept & DIRECT_RECV_REQUEST) {
        /* No header: the buffer is empty. Firmware answers ERROR, or a
           bare OK (seen on the +3, which also re-announces +IPD with the
           total still buffered, so a notice may find nothing left).
           ERROR after a notice is treated as a dead link; after an
           invalid header (cursor 2) nothing is trusted. */
        ok = (uint8_t)((line_buf[0] == 'O' && DIRECT_RX_CURSOR != 2u) ||
                       (line_buf[0] == 'E' && DIRECT_RX_CURSOR == 0u));
    } else if (direct_ipd_accept & DIRECT_RECV_BYTES) {
        ok = 0u;
    }
    if (!ok) {
        direct_ipd_remaining = 0u;
        direct_link_closed = 1u;
    }
    direct_ipd_accept = (direct_ipd_accept & DIRECT_IPD_DISCARD_LINE) |
        DIRECT_IPD_ACCEPT_BLOCK;
    DIRECT_RX_CURSOR = 0u;
}

static void direct_drain_received_ovl(void)
{
    if (direct_ipd_remaining == 0u && DIRECT_RX_PENDING && !direct_link_closed) {
        direct_receive_ovl();
    }
    while (direct_ipd_remaining != 0u &&
           direct_rx_count < SPECTRUM_NET_DIRECT_RX_QUEUE_COUNT) {
        (void)direct_feed_payload_byte_ovl(DIRECT_RX_DATA[DIRECT_RX_CURSOR++]);
    }
}
#endif
