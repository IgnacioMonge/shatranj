#include "spectrum/transport/mqtt_min.h"
#include "spectrum/transport/link.h"

/* Host tests link the portable builder here. Firmware links it in MQTT_CONNECT. */
#if defined(NETCHESSZX_HOST_TEST) && !defined(NETCHESSZX_SPECTRANEXT)
#define MQTT_SUBSCRIBE_BUILDER
#endif
#include "spectrum/transport/mqtt_build.inc"

void spectrum_mqtt_broker_keepalive_reset(
    spectrum_mqtt_broker_keepalive_t *keepalive) NETCHESSZX_FASTCALL
{
    keepalive->idle_ticks = 0u;
    keepalive->misses = 0u;
}

uint8_t spectrum_mqtt_broker_keepalive_timeout(
    spectrum_mqtt_broker_keepalive_t *keepalive) NETCHESSZX_FASTCALL
{
    ++keepalive->idle_ticks;
    if (keepalive->idle_ticks < SPECTRUM_MQTT_KEEPALIVE_POLL_TICKS) {
        return SPECTRUM_MQTT_KEEPALIVE_NONE;
    }
    keepalive->idle_ticks = 0u;
    if (keepalive->misses >= SPECTRUM_MQTT_KEEPALIVE_MISSES_MAX) {
        return SPECTRUM_MQTT_KEEPALIVE_LOST;
    }
    ++keepalive->misses;
    return SPECTRUM_MQTT_KEEPALIVE_SEND;
}

#ifndef MQTT_PUBLISH_ASM
#define MQTT_PUBLISH_ASM 1
#endif

#if defined(NETCHESSZX_SDCC_IY) && !defined(NETCHESSZX_HOST_TEST) && \
    !defined(NETCHESSZX_SPECTRANEXT) && MQTT_PUBLISH_ASM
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
    push ix
    ld ix,0
    add ix,sp
    ld l,(ix+9)
    ld h,(ix+10)
    call _netchesszx_asm_mqtt_strlen8
    ; strlen8 returns only L; the second call clobbers B and HL.
    push hl
    ld l,(ix+11)
    ld h,(ix+12)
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
    ld l,(ix+9)
    ld h,(ix+10)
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
    ld l,(ix+11)
    ld h,(ix+12)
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

#ifdef NETCHESSZX_HOST_TEST
/* Only the C reference of MQTT_CONNECT calls this; firmware runs the ASM. */
uint8_t spectrum_mqtt_type(const uint8_t *packet, uint8_t len)
{
    if (len == 0u) {
        return 0u;
    }
    return (uint8_t)(packet[0] >> 4);
}
#endif

#ifndef MQTT_PARSE_PUBLISH_ASM
#define MQTT_PARSE_PUBLISH_ASM 1
#endif

#if defined(NETCHESSZX_SDCC_IY) && !defined(NETCHESSZX_HOST_TEST) && MQTT_PARSE_PUBLISH_ASM
#if SPECTRUM_MQTT_PACKET_MAX != 160u || SPECTRUM_MQTT_PUBLISH != 3u || \
    SPECTRUM_LINK_PAYLOAD_RETAINED != 1u || SPECTRUM_LINK_PAYLOAD_GAME_ROUTE != 2u
#error Update PUBLISH parser ASM constants for the MQTT layout
#endif
/* Keep the C body below as the portable implementation and opcode oracle. */
int16_t spectrum_mqtt_parse_publish(const uint8_t *packet,
                                    uint8_t len,
                                    char *payload,
                                    uint8_t payload_cap,
                                    uint16_t *packet_id,
                                    uint8_t *flags) __naked
{
    (void)packet; (void)len; (void)payload; (void)payload_cap;
    (void)packet_id; (void)flags;
__asm
    ; Normal caller-cleanup ABI. IX anchors arguments; IY is untouched.
    push ix
    ld ix,0
    add ix,sp
    ld l,(ix+10)
    ld h,(ix+11)
    xor a
    ld (hl),a
    inc hl
    ld (hl),a
    ld e,(ix+12)
    ld d,(ix+13)
    ld (de),a
    ; Preserve the C write order: zero ID/flags, then retained after type.
    ld a,(ix+6)
    cp 4
    jp c,mqtt_publish_bad
    ld l,(ix+4)
    ld h,(ix+5)
    ld a,(hl)
    and 0xf0
    cp 0x30
    jp nz,mqtt_publish_bad
    ld a,(hl)
    and 1
    ld (de),a
    ; Cache after retained: flags may alias the packet header.
    ld e,(hl)
    inc hl
    ld a,(hl)
    and 0x7f
    ld b,a
    ld c,2
    bit 7,(hl)
    jr z,mqtt_publish_remaining
    ld a,(ix+6)
    cp 5
    jp c,mqtt_publish_bad
    inc hl
    ld a,(hl)
    cp 2
    jp nc,mqtt_publish_bad
    rrca
    or b
    ld b,a
    inc c
mqtt_publish_remaining:
    ; B = Remaining Length, C = header bytes, HL = last varint byte.
    ld a,160
    sub c
    cp b
    jp c,mqtt_publish_bad
    ld a,(ix+6)
    sub c
    cp b
    jp c,mqtt_publish_bad
    ld a,e
    rrca
    and 3
    cp 2
    jp nc,mqtt_publish_bad
    ld e,a
    ld a,b
    cp 2
    jp c,mqtt_publish_bad
    inc hl
    ; E = QoS; HL advances through the topic, B counts unconsumed bytes.
    ld a,(hl)
    or a
    jp nz,mqtt_publish_bad
    inc hl
    ld c,(hl)
    inc hl
    ld a,b
    sub 2
    cp c
    jp c,mqtt_publish_bad
    sub c
    ld b,a
    push bc
    ld b,0
    add hl,bc
    pop bc
    ld a,c
    cp 4
    jr c,mqtt_publish_route_done
    push hl
    dec hl
    dec hl
    dec hl
    dec hl
    ld a,(hl)
    cp '/'
    jr nz,mqtt_publish_route_pop
    inc hl
    ld a,(hl)
    cp 'b'
    jr z,mqtt_publish_route_side
    cp 'w'
    jr nz,mqtt_publish_route_pop
mqtt_publish_route_side:
    ; Only 'b'/'w' reach here: xor ('w' ^ 'b') selects the opposite side.
    xor 21
    ld d,a
    inc hl
    ld a,(hl)
    cp '2'
    jr nz,mqtt_publish_route_pop
    inc hl
    ld a,(hl)
    cp d
    jr nz,mqtt_publish_route_pop
    ld l,(ix+12)
    ld h,(ix+13)
    set 1,(hl)
mqtt_publish_route_pop:
    pop hl
mqtt_publish_route_done:
    ; Route writes precede ID validation, as in C (also for aliased outputs).
    ld a,e
    or a
    jr z,mqtt_publish_payload
    ld a,b
    cp 2
    jp c,mqtt_publish_bad
    ld e,(ix+10)
    ld d,(ix+11)
    ld c,(hl)
    inc hl
    ld a,(hl)
    ld (de),a
    inc de
    ld a,c
    ld (de),a
    inc hl
    dec b
    dec b
mqtt_publish_payload:
    ; Copy every byte and terminate before rejecting any embedded NUL.
    ld a,b
    cp (ix+9)
    jr nc,mqtt_publish_bad
    ld c,b
    ld b,0
    ld e,(ix+7)
    ld d,(ix+8)
    push de
    push bc
    or a
    jr z,mqtt_publish_copy_done
    ldir
mqtt_publish_copy_done:
    xor a
    ld (de),a
    pop bc
    pop hl
    ld e,c
    ld a,c
    or a
    jr z,mqtt_publish_valid
    xor a
    cpir
    jr z,mqtt_publish_bad
mqtt_publish_valid:
    ld l,e
    ld h,0
    jr mqtt_publish_done
mqtt_publish_bad:
    ld hl,-1
mqtt_publish_done:
    pop ix
    ret
__endasm;
}
#else
int16_t spectrum_mqtt_parse_publish(const uint8_t *packet,
                                    uint8_t len,
                                    char *payload,
                                    uint8_t payload_cap,
                                    uint16_t *packet_id,
                                    uint8_t *flags)
{
    uint8_t remaining;
    uint8_t pos;
    uint8_t end;
    uint8_t topic_len;
    uint8_t payload_len;
    uint8_t qos;
    uint8_t b;

    *packet_id = 0u;
    *flags = 0u;
    if (len < 4u || (packet[0] >> 4) != SPECTRUM_MQTT_PUBLISH) {
        return -1;
    }
    *flags = (uint8_t)(packet[0] & SPECTRUM_LINK_PAYLOAD_RETAINED);
    b = packet[1u];
    remaining = (uint8_t)(b & 0x7fu);
    pos = 2u;
    if ((b & 0x80u) != 0u) {
        if (len < 5u || packet[2u] > 1u) {
            return -1;
        }
        remaining = (uint8_t)(remaining + ((uint8_t)(packet[2u] & 0x7fu) << 7));
        pos = 3u;
    }
    if (remaining > (uint8_t)(SPECTRUM_MQTT_PACKET_MAX - pos)) {
        return -1;
    }
    end = (uint8_t)(pos + remaining);
    if (len < end) {
        return -1;
    }
    qos = (uint8_t)((packet[0] >> 1) & 3u);
    if (qos > 1u) {
        return -1;
    }
    if ((uint8_t)(pos + 2u) > end) {
        return -1;
    }
    if (packet[pos] != 0u) {
        return -1;
    }
    topic_len = packet[pos + 1u];
    pos = (uint8_t)(pos + 2u);
    if (topic_len > (uint8_t)(end - pos)) {
        return -1;
    }
    if (topic_len >= 4u) {
        const uint8_t *suffix = packet + pos + topic_len - 4u;

        if (suffix[0] == '/' && suffix[2] == '2' &&
            ((suffix[1] == 'w' && suffix[3] == 'b') ||
             (suffix[1] == 'b' && suffix[3] == 'w'))) {
            *flags |= SPECTRUM_LINK_PAYLOAD_GAME_ROUTE;
        }
    }
    pos = (uint8_t)(pos + topic_len);
    if (qos != 0u) {
        if ((uint8_t)(pos + 2u) > end) {
            return -1;
        }
        *packet_id = (uint16_t)(((uint16_t)packet[pos] << 8) | packet[pos + 1u]);
        pos = (uint8_t)(pos + 2u);
    }
    payload_len = (uint8_t)(end - pos);
    if (payload_cap == 0u || payload_len >= payload_cap) {
        return -1;
    }
    mqtt_copy((uint8_t *)payload, packet + pos, payload_len);
    payload[payload_len] = '\0';
    if (mqtt_strlen8(payload) != payload_len) {
        return -1;
    }
    return (int16_t)payload_len;
}
#endif
