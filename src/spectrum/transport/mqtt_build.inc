/* Packet helpers and the builders selected by each caller. SUBSCRIBE
   belongs to MQTT_CONNECT. MQTT_TX also needs PUBLISH. */
#ifdef NETCHESSZX_SDCC_IY
uint8_t netchesszx_asm_mqtt_strlen8(const char *s) NETCHESSZX_FASTCALL;
void netchesszx_asm_mqtt_copy(uint8_t *dst, const uint8_t *src, uint8_t len);
#define mqtt_strlen8 netchesszx_asm_mqtt_strlen8
#define mqtt_copy netchesszx_asm_mqtt_copy
#else
static uint8_t mqtt_strlen8(const char *s)
{
    uint8_t n = 0u;
    while (s[n] != '\0') { ++n; }
    return n;
}

static void mqtt_copy(uint8_t *dst, const uint8_t *src, uint8_t len)
{
    while (len-- != 0u) { *dst++ = *src++; }
}
#endif

#ifdef MQTT_SUBSCRIBE_BUILDER
#ifndef MQTT_SUBSCRIBE_ASM
#define MQTT_SUBSCRIBE_ASM 1
#endif

#if defined(NETCHESSZX_SDCC_IY) && !defined(NETCHESSZX_HOST_TEST) && MQTT_SUBSCRIBE_ASM
#if SPECTRUM_MQTT_TOPIC_MAX != 48u
#error Update SUBSCRIBE builder ASM constants for the MQTT limit
#endif
uint8_t spectrum_mqtt_subscribe(uint8_t *out,
                                 uint8_t cap,
                                 uint16_t packet_id,
                                 const char *topic) __naked
{
    (void)out; (void)cap; (void)packet_id; (void)topic;
__asm
    EXTERN ___sdcc_enter_ix
    EXTERN _netchesszx_asm_ld_hl_ix4
    EXTERN _netchesszx_asm_ld_hl_ix_d
    call ___sdcc_enter_ix
    call _netchesszx_asm_ld_hl_ix_d
    defb 9
    call _netchesszx_asm_mqtt_strlen8
    ld c,l
    ld a,l
    cp 49
    jr nc,mqtt_build_subscribe_bad
    ld a,(ix+7)
    or (ix+8)
    jr z,mqtt_build_subscribe_bad
    ld a,c
    add a,7
    ld l,a
    ld a,(ix+6)
    cp l
    jr c,mqtt_build_subscribe_bad
    ; All checks precede stores, including when topic aliases out.
    push hl
    call _netchesszx_asm_ld_hl_ix4
    ld (hl),0x82
    inc hl
    ld a,c
    add a,5
    ld (hl),a
    inc hl
    ld a,(ix+8)
    ld (hl),a
    inc hl
    ld a,(ix+7)
    ld (hl),a
    inc hl
    ld (hl),0
    inc hl
    ld (hl),c
    inc hl
    ex de,hl
    ld b,0
    call _netchesszx_asm_ld_hl_ix_d
    defb 9
    ld a,c
    or a
    jr z,mqtt_build_subscribe_done
    ldir
mqtt_build_subscribe_done:
    ld a,1
    ld (de),a
    pop hl
    pop ix
    ret
mqtt_build_subscribe_bad:
    ld l,0
    pop ix
    ret
__endasm;
}
#else
/* Portable implementation and opcode oracle. */
uint8_t spectrum_mqtt_subscribe(uint8_t *out,
                                 uint8_t cap,
                                 uint16_t packet_id,
                                 const char *topic)
{
    uint8_t topic_len = mqtt_strlen8(topic);
    uint8_t remaining = (uint8_t)(2u + 2u + topic_len + 1u);
    uint8_t packet_len = (uint8_t)(2u + remaining);

    if (packet_id == 0u || topic_len > SPECTRUM_MQTT_TOPIC_MAX ||
        cap < packet_len) {
        return 0u;
    }
    out[0u] = 0x82u;
    out[1u] = remaining;
    out[2u] = (uint8_t)(packet_id >> 8);
    out[3u] = (uint8_t)packet_id;
    out[4u] = 0u;
    out[5u] = topic_len;
    mqtt_copy(out + 6u, (const uint8_t *)topic, topic_len);
    out[6u + topic_len] = 1u;
    return packet_len;
}
#endif
#endif

#ifdef MQTT_PUBLISH_BUILDER
#ifndef MQTT_PUBLISH_ASM
#define MQTT_PUBLISH_ASM 1
#endif

#if defined(NETCHESSZX_SDCC_IY) && !defined(NETCHESSZX_HOST_TEST) && MQTT_PUBLISH_ASM
#if SPECTRUM_MQTT_TOPIC_MAX != 48u || SPECTRUM_MQTT_PAYLOAD_MAX != 96u
#error Update PUBLISH builder ASM constants for the MQTT limits
#endif
uint8_t spectrum_mqtt_publish(uint8_t *out,
                               uint8_t cap,
                               uint16_t packet_id,
                               const char *topic,
                               const char *payload,
                               uint8_t retain) __naked
{
    (void)out; (void)cap; (void)packet_id; (void)topic; (void)payload; (void)retain;
__asm
    ; Caller cleanup; IX anchors arguments and IY remains untouched.
    EXTERN ___sdcc_enter_ix
    EXTERN _netchesszx_asm_ld_hl_ix_d
    call ___sdcc_enter_ix
    call _netchesszx_asm_ld_hl_ix_d
    defb 9
    call _netchesszx_asm_mqtt_strlen8
    ; strlen8 returns only L; the second call clobbers B and HL.
    push hl
    call _netchesszx_asm_ld_hl_ix_d
    defb 11
    call _netchesszx_asm_mqtt_strlen8
    pop bc
    ld b,l
    ld a,c
    cp 49
    jr nc,mqtt_build_publish_bad
    ld a,b
    cp 97
    jr nc,mqtt_build_publish_bad
    ld a,(ix+7)
    or (ix+8)
    jr z,mqtt_build_publish_bad
    ld a,b
    add a,c
    add a,4
    ld h,a
    add a,2
    bit 7,h
    jr z,mqtt_build_publish_length
    inc a
mqtt_build_publish_length:
    ld l,a
    ld a,(ix+6)
    cp l
    jr c,mqtt_build_publish_bad
    ; H = Remaining Length, L = packet length; all errors precede stores.
    push hl
    ld e,(ix+4)
    ld d,(ix+5)
    ld a,(ix+13)
    or a
    ld a,0x32
    jr z,mqtt_build_publish_header
    inc a
mqtt_build_publish_header:
    ld (de),a
    inc de
    ld a,h
    ld (de),a
    inc de
    bit 7,h
    jr z,mqtt_build_publish_topic
    ld a,1
    ld (de),a
    inc de
mqtt_build_publish_topic:
    xor a
    ld (de),a
    inc de
    ld a,c
    ld (de),a
    inc de
    push bc
    ld b,0
    call _netchesszx_asm_ld_hl_ix_d
    defb 9
    or a
    jr z,mqtt_build_publish_id
    ldir
mqtt_build_publish_id:
    ld a,(ix+8)
    ld (de),a
    inc de
    ld a,(ix+7)
    ld (de),a
    inc de
    pop bc
    ld c,b
    ld b,0
    call _netchesszx_asm_ld_hl_ix_d
    defb 11
    ld a,c
    or a
    jr z,mqtt_build_publish_done
    ldir
mqtt_build_publish_done:
    pop hl
    pop ix
    ret
mqtt_build_publish_bad:
    ld l,0
    pop ix
    ret
__endasm;
}
#else
/* Portable implementation and opcode oracle. */
uint8_t spectrum_mqtt_publish(uint8_t *out,
                               uint8_t cap,
                               uint16_t packet_id,
                               const char *topic,
                               const char *payload,
                               uint8_t retain)
{
    uint8_t topic_len = mqtt_strlen8(topic);
    uint8_t payload_len = mqtt_strlen8(payload);
    uint8_t remaining = (uint8_t)(2u + topic_len + 2u + payload_len);
    uint8_t pos = (uint8_t)(remaining < 128u ? 2u : 3u);
    uint8_t packet_len = (uint8_t)(pos + remaining);

    if (packet_id == 0u || topic_len > SPECTRUM_MQTT_TOPIC_MAX ||
        payload_len > SPECTRUM_MQTT_PAYLOAD_MAX ||
        cap < packet_len) {
        return 0u;
    }
    out[0u] = (uint8_t)(0x32u | (retain ? 1u : 0u));
    out[1u] = remaining;
    if (pos == 3u) {
        out[2u] = 1u;
    }
    out[pos++] = 0u;
    out[pos++] = topic_len;
    mqtt_copy(out + pos, (const uint8_t *)topic, topic_len);
    pos = (uint8_t)(pos + topic_len);
    out[pos++] = (uint8_t)(packet_id >> 8);
    out[pos++] = (uint8_t)packet_id;
    mqtt_copy(out + pos, (const uint8_t *)payload, payload_len);
    return packet_len;
}
#endif
#endif
