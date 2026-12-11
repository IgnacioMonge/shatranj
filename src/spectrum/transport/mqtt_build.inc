/* Byte helpers of the MQTT packet builders, and the SUBSCRIBE builder when
   the includer defines MQTT_SUBSCRIBE_BUILDER. mqtt_min.c includes it for the
   resident builders. The sole firmware caller owns SUBSCRIBE in MQTT_CONNECT. */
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

#if defined(NETCHESSZX_SDCC_IY) && !defined(NETCHESSZX_HOST_TEST) && \
    !defined(NETCHESSZX_SPECTRANEXT) && MQTT_SUBSCRIBE_ASM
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
    push ix
    ld ix,0
    add ix,sp
    ld l,(ix+9)
    ld h,(ix+10)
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
    ld e,(ix+4)
    ld d,(ix+5)
    ld a,0x82
    ld (de),a
    inc de
    ld a,c
    add a,5
    ld (de),a
    inc de
    ld a,(ix+8)
    ld (de),a
    inc de
    ld a,(ix+7)
    ld (de),a
    inc de
    xor a
    ld (de),a
    inc de
    ld a,c
    ld (de),a
    inc de
    ld b,0
    ld l,(ix+9)
    ld h,(ix+10)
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
