#include "spectrum/session/mqtt_wire.h"

#include "common/protocol/mqtt_session_protocol.h"
#include "spectrum/config/session.h"
#include "spectrum/lowram_map.h"
#include "spectrum/platform/text.h"
#include "spectrum/transport/link.h"

#ifdef NETCHESSZX_HOST_SESSION_TEST
static char mqtt_presence_payload[16];
#else
#define mqtt_presence_payload ((char *)NETCHESSZX_LOWRAM_MQTT_PRESENCE_ADDR)
#endif

#define MQTT_SUFFIX_OUT 0u
#define MQTT_SUFFIX_IN 1u
#define MQTT_SUFFIX_OUT_ACK 2u
#define MQTT_SUFFIX_IN_ACK 3u
#define MQTT_SUFFIX_PRESENCE 4u
#define MQTT_SUFFIX_PEER_PRESENCE 5u
static const char mqtt_suffix_w2b[] = "w2b";
static const char mqtt_suffix_b2w[] = "b2w";
static const char mqtt_suffix_ack_b[] = "ack_b";
static const char mqtt_suffix_ack_w[] = "ack_w";
static const char mqtt_suffix_pres_w[] = "pres_w";
static const char mqtt_suffix_pres_b[] = "pres_b";

static const char *const mqtt_side_suffixes[] = {
    mqtt_suffix_w2b, mqtt_suffix_b2w,
    mqtt_suffix_ack_b, mqtt_suffix_ack_w,
    mqtt_suffix_pres_w, mqtt_suffix_pres_b
};

const char *spectrum_net_mqtt_side_suffix(uint8_t pair_index) __z88dk_fastcall
{
    return mqtt_side_suffixes[(uint8_t)(pair_index ^
        (netchesszx_local_is_white() ? 0u : 1u))];
}

#ifdef NETCHESSZX_SDCC_IY
typedef char mqtt_suffix_asm_contract[
    MQTT_SUFFIX_OUT == 0 && MQTT_SUFFIX_IN == 1 && MQTT_SUFFIX_OUT_ACK == 2 &&
    MQTT_SUFFIX_IN_ACK == 3 && MQTT_SUFFIX_PRESENCE == 4 &&
    MQTT_SUFFIX_PEER_PRESENCE == 5 ? 1 : -1];

/* 0x01 is LD BC,nn: it swallows the next entry's LD L,n. C callers do not keep
   BC across a call. */
const char *spectrum_net_mqtt_in_suffix(void) __naked
{
#asm
    ld l,1
    defb 0x01
_spectrum_net_mqtt_out_ack_suffix:
    ld l,2
    defb 0x01
_spectrum_net_mqtt_in_ack_suffix:
    ld l,3
    defb 0x01
_spectrum_net_mqtt_presence_suffix:
    ld l,4
    defb 0x01
_spectrum_net_mqtt_peer_presence_suffix:
    ld l,5
    jp _spectrum_net_mqtt_side_suffix
#endasm
}
#else
const char *spectrum_net_mqtt_out_suffix(void)
{
    return spectrum_net_mqtt_side_suffix(MQTT_SUFFIX_OUT);
}

const char *spectrum_net_mqtt_in_suffix(void)
{
    return spectrum_net_mqtt_side_suffix(MQTT_SUFFIX_IN);
}

const char *spectrum_net_mqtt_out_ack_suffix(void)
{
    return spectrum_net_mqtt_side_suffix(MQTT_SUFFIX_OUT_ACK);
}

const char *spectrum_net_mqtt_in_ack_suffix(void)
{
    return spectrum_net_mqtt_side_suffix(MQTT_SUFFIX_IN_ACK);
}

const char *spectrum_net_mqtt_presence_suffix(void)
{
    return spectrum_net_mqtt_side_suffix(MQTT_SUFFIX_PRESENCE);
}

const char *spectrum_net_mqtt_peer_presence_suffix(void)
{
    return spectrum_net_mqtt_side_suffix(MQTT_SUFFIX_PEER_PRESENCE);
}
#endif

#ifndef MQTT_WIRE_BUILD_ASM
#if defined(NETCHESSZX_SDCC_IY) && !defined(NETCHESSZX_HOST_TEST) && \
    !defined(NETCHESSZX_HOST_SESSION_TEST) && !defined(NETCHESSZX_SPECTRANEXT)
#define MQTT_WIRE_BUILD_ASM 1
#else
#define MQTT_WIRE_BUILD_ASM 0
#endif
#endif

#if MQTT_WIRE_BUILD_ASM
static __at(NETCHESSZX_LOWRAM_MQTT_PRESENCE_ADDR)
char mqtt_presence_buf[NETCHESSZX_LOWRAM_MQTT_PRESENCE_SIZE];
typedef char mqtt_wire_build_asm_check[
    NETCHESSZX_SESSION_ROUTE_PRESENCE_PEER == 5u && ('W' ^ 'B') == 0x15 &&
    NETCHESSZX_SESSION_ROLE_HOST == 0u && NETCHESSZX_COLOR_WHITE == 0u
        ? 1 : -1];

/* Both payloads are "<verb> [<side> ]<sid>" and share the tail below: setup
   writes at HL = out (C = role, 0 on the host path), presence at its fixed
   buffer with C = 0x15 flipping the side letter for the peer seat. HL
   returns the presence buffer. */
void spectrum_net_mqtt_setup_payload(char *out) NETCHESSZX_FASTCALL __naked
{
    (void)out;
#asm
    ld a,(_netchesszx_session_role)
    ld c,a
    or a
    ld a,'J'
    jr nz,mw_join
    ld a,'H'
    jr mw_side
_spectrum_net_mqtt_presence_payload:
    ld a,l
    ld hl,_mqtt_presence_buf
    ld c,0
    cp 5
    jr nz,mw_route
    ld c,0x15
mw_route:
    or a
    ld a,'O'
    jr z,mw_side
    ld a,'F'
mw_side:
    ld (hl),a
    inc hl
    ld (hl),' '
    inc hl
    ld a,(_netchesszx_local_color)
    or a
    ld a,'W'
    jr z,mw_white
    ld a,'B'
mw_white:
    xor c
mw_join:
    ld (hl),a
    inc hl
    ld (hl),' '
    inc hl
    ld de,(_netchesszx_mqtt_session_id)
    push de
    push hl
    call _spectrum_append_u16
    ld hl,_mqtt_presence_buf
    ret
#endasm
}
#else
const char *spectrum_net_mqtt_presence_payload(uint8_t route)
    NETCHESSZX_FASTCALL
{
    char side = netchesszx_local_side_char();

    if (route == NETCHESSZX_SESSION_ROUTE_PRESENCE_PEER) {
        side ^= ('W' ^ 'B');
    }
    mqtt_presence_payload[0] = route ? 'F' : 'O';
    mqtt_presence_payload[1] = ' ';
    mqtt_presence_payload[2] = side;
    mqtt_presence_payload[3] = ' ';
    (void)spectrum_append_u16(mqtt_presence_payload + 4u,
                              netchesszx_mqtt_session_id);
    return mqtt_presence_payload;
}

void spectrum_net_mqtt_setup_payload(char *out) NETCHESSZX_FASTCALL
{
    uint8_t host = netchesszx_session_is_host();
    char *p = out + 2u;

    out[0] = host ? 'H' : 'J';
    out[1] = ' ';
    if (host) {
        *p++ = netchesszx_local_side_char();
        *p++ = ' ';
    }
    (void)spectrum_append_u16(p, netchesszx_mqtt_session_id);
}
#endif

/* Retained offline marker (F <side> <sid>) over a retained presence O.
   A host releasing its own seat also clears retained H metadata; peer-seat
   releases keep H because the host remains available for a replacement. */
uint8_t netchesszx_session_mqtt_publish_presence(void)
{
    return spectrum_net_mqtt_publish_presence(
        NETCHESSZX_SESSION_ROUTE_PRESENCE | NETCHESSZX_SESSION_ROUTE_RETAIN);
}

uint8_t netchesszx_session_mqtt_publish_offline(uint8_t route)
    NETCHESSZX_FASTCALL
{
    uint8_t flags = (uint8_t)(route | NETCHESSZX_SESSION_ROUTE_RETAIN |
                              NETCHESSZX_SESSION_ROUTE_OFFLINE);

    if (route == NETCHESSZX_SESSION_ROUTE_PRESENCE &&
        netchesszx_session_is_host()) {
        flags |= NETCHESSZX_SESSION_ROUTE_CLEAR_META;
    }
    return spectrum_net_mqtt_publish_presence(flags);
}

uint8_t netchesszx_session_mqtt_activate_side(void)
{
    return spectrum_net_mqtt_subscribe_side();
}

uint8_t netchesszx_session_mqtt_start(void)
{
    uint8_t host = netchesszx_session_is_host();

    return spectrum_net_mqtt_connect(
        host ? SPECTRUM_NET_MQTT_CONNECT_WILL : 0u);
}

uint8_t netchesszx_session_mqtt_probe_seat(void)
{
    return spectrum_net_mqtt_subscribe_seat();
}
