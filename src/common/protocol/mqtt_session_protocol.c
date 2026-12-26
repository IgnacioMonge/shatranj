#include "common/protocol/mqtt_session_protocol.h"

/* Classic firmware: session/event.c runs parse_join and parse_side in its
   MQTT presence Z80 (same guard). */
#ifndef MQTT_PRESENCE_ASM
#if defined(NETCHESSZX_SDCC_IY) && !defined(NETCHESSZX_HOST_TEST) && \
    !defined(NETCHESSZX_HOST_SESSION_TEST) && !defined(NETCHESSZX_NEXT) && \
    !defined(NETCHESSZX_SPECTRANEXT)
#define MQTT_PRESENCE_ASM 1
#else
#define MQTT_PRESENCE_ASM 0
#endif
#endif

#ifndef NETCHESSZX_SDCC_IY
const char *netchess_mqtt_session_parse_u16_token(const char *p, uint16_t *out)
{
    uint16_t value = 0u;
    uint8_t digits = 0u;
    uint8_t digit;

    while (*p >= '0' && *p <= '9') {
        digit = (uint8_t)(*p - '0');
        if (value > 6553u || (value == 6553u && digit > 5u)) {
            return 0;
        }
        value = (uint16_t)((value << 3) + (value << 1) + (uint16_t)digit);
        ++p;
        ++digits;
    }
    if (digits == 0u) {
        return 0;
    }
    *out = value;
    return p;
}
#endif

#ifndef MQTT_SESSION_PROTO_ASM
#if defined(NETCHESSZX_SDCC_IY) && !defined(NETCHESSZX_HOST_TEST) && \
    !defined(NETCHESSZX_HOST_SESSION_TEST)
#define MQTT_SESSION_PROTO_ASM 1
#else
#define MQTT_SESSION_PROTO_ASM 0
#endif
#endif

#if MQTT_SESSION_PROTO_ASM
/* The Z80 below uses SDCC caller-cleanup stack frames (SP+2 onward).
   Vector: tests/tools/test_c2asm_mqtt_proto_res.py. */
typedef char mqtt_session_proto_asm_check[
    NETCHESS_MQTT_SESSION_COLOR_WHITE == 0u &&
    NETCHESS_MQTT_SESSION_COLOR_BLACK == 1u &&
    sizeof(const char *) == 2u && sizeof(uint8_t *) == 2u &&
    sizeof(uint16_t *) == 2u && sizeof(char) == 1u &&
    'W' == 0x57 && 'B' == 0x42 && 'H' == 0x48 && ' ' == 0x20 ? 1 : -1];

uint8_t netchess_mqtt_session_color_value(char color, uint8_t *out) __naked
{
    (void)color;
    (void)out;
#asm
    ld hl,2
    add hl,sp
    ld a,(hl)
    inc hl
    ld e,(hl)
    inc hl
    ld d,(hl)
    ld c,0
    cp 'W'
    jr z,mspc_store
    cp 'B'
    ld l,c
    ret nz
    inc c
mspc_store:
    ld a,c
    ld (de),a
    ld l,1
    ret
#endasm
}

/* Non-zero session id that ends the payload (MQTT_CONNECT reuses it). */
uint8_t netchess_mqtt_session_parse_sid_end(const char *p,
                                            uint16_t *session_id) __naked
{
    (void)p;
    (void)session_id;
#asm
    EXTERN _netchess_mqtt_session_parse_u16_token
    ld hl,2
    add hl,sp
    ld c,(hl)
    inc hl
    ld b,(hl)
    inc hl
    ld e,(hl)
    inc hl
    ld d,(hl)
    push de
    push de
    push bc
    call _netchess_mqtt_session_parse_u16_token
    pop de
    ld a,h
    or l
    ret z
    ld a,(de)
    inc de
    ld c,a
    ld a,(de)
    or c
    jr z,msps_zero
    ld a,(hl)
    or a
    ld l,1
    ret z
msps_zero:
    ld l,0
    ret
#endasm
}

uint8_t netchess_mqtt_session_parse_host(const char *payload,
                                         uint8_t *host_color,
                                         uint16_t *session_id) __naked
{
    (void)payload;
    (void)host_color;
    (void)session_id;
#asm
    ld hl,2
    add hl,sp
    ld e,(hl)
    inc hl
    ld d,(hl)
    ld a,(de)
    cp 'H'
    jr nz,msph_ret0
    inc de
    ld a,(de)
    cp ' '
    jr nz,msph_ret0
    inc de
    ld a,(de)
    inc hl
    ld c,(hl)
    inc hl
    ld b,(hl)
    push de
    push bc
    push af
    inc sp
    call _netchess_mqtt_session_color_value
    pop af
    inc sp
    pop de
    ld a,l
    or a
    ret z
    inc de
    ld a,(de)
    cp ' '
    jr nz,msph_ret0
    inc de
    ld hl,6
    add hl,sp
    ld c,(hl)
    inc hl
    ld b,(hl)
    push bc
    push de
    call _netchess_mqtt_session_parse_sid_end
    pop af
    pop af
    ret
msph_ret0:
    ld l,0
    ret
#endasm
}
#else
uint8_t netchess_mqtt_session_color_value(char color, uint8_t *out)
{
    if (color == 'W') {
        *out = NETCHESS_MQTT_SESSION_COLOR_WHITE;
        return 1u;
    }
    if (color == 'B') {
        *out = NETCHESS_MQTT_SESSION_COLOR_BLACK;
        return 1u;
    }
    return 0u;
}

/* Non-zero session id that ends the payload (MQTT_CONNECT reuses it). */
uint8_t netchess_mqtt_session_parse_sid_end(const char *p, uint16_t *session_id)
{
    p = netchess_mqtt_session_parse_u16_token(p, session_id);
    return (uint8_t)(p != 0 && *session_id != 0u && *p == '\0');
}

uint8_t netchess_mqtt_session_parse_host(const char *payload,
                                         uint8_t *host_color,
                                         uint16_t *session_id)
{
    if (payload[0] != 'H' || payload[1] != ' ') {
        return 0u;
    }
    if (!netchess_mqtt_session_color_value(payload[2u], host_color)) {
        return 0u;
    }
    if (payload[3u] != ' ') {
        return 0u;
    }
    return netchess_mqtt_session_parse_sid_end(payload + 4u, session_id);
}
#endif

#if !(defined(NETCHESSZX_SDCC_IY) && !defined(NETCHESSZX_HOST_TEST) && \
      (defined(NETCHESSZX_NEXT) || defined(NETCHESSZX_SPECTRANEXT))) && \
    !MQTT_PRESENCE_ASM
#include "common/protocol/mqtt_session_presence.inc"
#endif
