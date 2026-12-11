#include "spectrum/session/poll.h"

#include "common/savegame/savegame_format.h"
#include "spectrum/config/session.h"
#include "spectrum/session/mqtt_wire.h"
#include "spectrum/session/outgoing.h"
#include "spectrum/session/state.h"
#include "spectrum/transport/link.h"
#include "spectrum/transport/keepalive_protocol.h"

/* netchesszx_session_poll() is hand-written Z80 on the SDCC targets. Its C
   is the host-test path and the reference that
   tests/tools/test_c2asm_session_poll_res.py compares the ASM with
   (SESSION_POLL_ASM=0). The ASM keeps every call, argument, state read and
   write of the C in the same order. It samples the transport once, as the C
   does, and holds the event in a register where the C re-reads out->event:
   no callee receives out. */
#ifndef SESSION_POLL_ASM
#if defined(NETCHESSZX_SDCC_IY) && !defined(NETCHESSZX_HOST_TEST) && \
    !defined(NETCHESSZX_HOST_SESSION_TEST)
#define SESSION_POLL_ASM 1
#else
#define SESSION_POLL_ASM 0
#endif
#endif

#if SESSION_POLL_ASM
#include <stddef.h>

/* The ASM hard-codes these values, layouts and C conventions. */
typedef char session_poll_layout_check[
    sizeof(netchesszx_session_event_t) == 1u &&
    sizeof(netchesszx_session_ping_t) == 3u &&
    offsetof(netchesszx_session_ping_t, misses) == 1u &&
    sizeof(netchesszx_session_poll_result_t) == 2u &&
    offsetof(netchesszx_session_poll_result_t, retained) == 1u &&
    offsetof(netchesszx_session_state_t, control_pending) == 14u &&
    sizeof(netchesszx_transport) == 1u && sizeof(netchesszx_session_role) == 1u &&
    sizeof(netchesszx_session_peer_ready_state) == 1u &&
    NETCHESSZX_SESSION_EVENT_UNKNOWN == 0x00 &&
    NETCHESSZX_SESSION_EVENT_PING == 0x02 &&
    NETCHESSZX_SESSION_EVENT_ACK_PING == 0x03 &&
    NETCHESSZX_SESSION_EVENT_ACK_MOVE == 0x04 &&
    NETCHESSZX_SESSION_EVENT_ACK_RESET == 0x05 &&
    NETCHESSZX_SESSION_EVENT_NACK_MOVE == 0x09 &&
    NETCHESSZX_SESSION_EVENT_BYE == 0x0d &&
    NETCHESSZX_SESSION_EVENT_MOVE == 0x19 &&
    NETCHESSZX_SESSION_EVENT_HOST_BUSY == 0x1c &&
    NETCHESSZX_SESSION_POLL_NONE == 0u && NETCHESSZX_SESSION_POLL_EVENT == 1u &&
    NETCHESSZX_SESSION_POLL_DISCONNECTED == 2u &&
    NETCHESSZX_SESSION_PING_NONE == 0u && NETCHESSZX_SESSION_PING_LOST == 2u &&
    SPECTRUM_LINK_READ_TIMEOUT == -3 &&
    SPECTRUM_LINK_PAYLOAD_RETAINED == 0x01u &&
    SPECTRUM_LINK_PAYLOAD_GAME_ROUTE == 0x02u &&
    NETCHESSZX_SAVE_RESTORE_FRAME_MAX == 35u &&
    CONTROL_PENDING_RESET == 1u && CONTROL_PENDING_RESET_WAIT == 4u &&
    NETCHESSZX_SESSION_ROUTE_PRESENCE == 2u &&
    NETCHESSZX_SESSION_ROUTE_PRESENCE_PEER == 5u &&
    NETCHESSZX_SESSION_ROLE_HOST == 0u && NETCHESSZX_TRANSPORT_MQTT == 1u ? 1 : -1];

/* IX frame: ix+4 ping, ix+6 payload, ix+8 payload_cap, ix+9 out; ix-2 a
   copy of out; ix-3 is_mqtt and ix-4 the payload flags (DIRECT keeps 2, not
   retained and in the game route: the C tests neither on DIRECT). The
   one-byte is_mqtt arguments of ping_sent and ping_ack are the frame's high
   byte itself; nothing reads the frame after those calls. D holds retained,
   counted up by the liveness reset; a DIRECT PING always takes that reset,
   so D is nonzero at the PING test on both transports. */
uint8_t netchesszx_session_poll(netchesszx_session_ping_t *ping,
                                char *payload,
                                uint8_t payload_cap,
                                netchesszx_session_poll_result_t *out) __naked
{
    (void)ping;
    (void)payload;
    (void)payload_cap;
    (void)out;
#asm
    EXTERN _netchesszx_asm_ld_hl_ix4
    EXTERN _netchesszx_asm_ld_hl_ix6
    EXTERN _netchesszx_asm_ld_hl_ixm2
    EXTERN _netchesszx_asm_leave_ix
    call ___sdcc_enter_ix
    ld h,(ix+10)                ; H first: the COPT IX-word helper (+160 T)
    ld l,(ix+9)                 ; stays off this once-per-pass load
    push hl
    xor a
    ld (hl),a
    inc hl
    ld (hl),a
    ld a,(_netchesszx_transport)
    dec a
    neg
    sbc a,a
    inc a
    ld b,a
    ld c,2
    push bc
    ld a,(ix+8)
    call _netchesszx_asm_ld_hl_ix6
    push af
    inc sp
    push hl
    or a
    jr z,session_pl_read
    ld c,a
    ld b,0
    ld (hl),b
    dec c
    add hl,bc
    ld (hl),b
    ld a,c
    sub 35
    jr c,session_pl_read
    ld c,a
    sbc hl,bc
    ld (hl),0xff
session_pl_read:
    call _spectrum_net_read_payload
    pop af
    inc sp
    pop bc
    push bc
    ld a,h
    inc a
    jr nz,session_pl_wide
    ld a,l
    add a,3
    jr nz,session_pl_small
    ld a,b
    or a
    jr z,session_pl_timeout
    ld a,(_netchesszx_session_peer_ready_state)
    or a
    jr z,session_pl_none
session_pl_timeout:
    ld c,b
    ld a,(_netchesszx_session_role)
    or a
    jr z,session_pl_ping_args
    ld b,1
session_pl_ping_args:
    push bc
    call _netchesszx_asm_ld_hl_ix4
    push hl
    call _netchesszx_session_ping_timeout
    ld a,l
    or a
    jr z,session_pl_leave
    pop bc
    pop bc
    pop bc
    push bc
    cp 2
    jr z,session_pl_lost
    call _netchesszx_session_send_ping
    ld a,l
    or a
    jr nz,session_pl_sent
    pop bc
    or b
    jr z,session_pl_disconnected
session_pl_offline:
    ld l,2
    call _netchesszx_session_mqtt_publish_offline
session_pl_disconnected:
    ld l,2
    jr session_pl_leave
session_pl_lost:
    ld a,(_netchesszx_session_peer_ready_state)
    and b
    jr z,session_pl_disconnected
    ld a,(_netchesszx_session_role)
    or a
    jr nz,session_pl_bye
    ld l,5
    call _netchesszx_session_mqtt_publish_offline
    ld a,l
    or a
    jr z,session_pl_offline
session_pl_bye:
    call _netchesszx_asm_ld_hl_ixm2
    ld (hl),0x0d
session_pl_event:
    ld l,1
    jr session_pl_leave
session_pl_small:
    dec a
    jr z,session_pl_disconnected
    jr session_pl_none
session_pl_sent:
    inc sp
    call _netchesszx_asm_ld_hl_ix4
    push hl
    call _netchesszx_session_ping_sent
session_pl_none:
    ld l,0
session_pl_leave:
    jp _netchesszx_asm_leave_ix
session_pl_wide:
    bit 7,h
    jr nz,session_pl_none
    call _spectrum_net_background_drain_clock
    pop bc
    push bc
    ld a,b
    or a
    jr z,session_pl_classify
    call _spectrum_net_payload_flags
    pop bc
    ld c,l
    push bc
session_pl_classify:
    ld a,(_netchesszx_session_role)
    neg
    sbc a,a
    inc a
    push af
    inc sp
    ld a,c
    and 1
    ld c,b
    ld b,a
    push bc
    call _netchesszx_asm_ld_hl_ix6
    push hl
    call _netchesszx_session_classify_event
    pop af
    pop af
    inc sp
    pop bc
    push bc
    ld e,l
    ld a,c
    and 1
    ld d,a
    call _netchesszx_asm_ld_hl_ixm2
    ld (hl),e
    inc hl
    ld (hl),d
    ld a,e
    cp 0x19
    jr nz,session_pl_routed
    bit 1,c
    jr z,session_pl_unrouted
session_pl_routed:
    push de
    push de
    call _netchesszx_session_event_ignores_retained
    pop af
    pop de
    ld a,l
session_pl_unrouted:
    or a
    jr nz,session_pl_ignored
    ld a,e
    cp 5
    jr nz,session_pl_live
    ld a,(_netchesszx_session_state+14)
    cp 4
    jr z,session_pl_live
    and 0x7f
    dec a
    jr nz,session_pl_event
session_pl_live:
    pop bc
    push bc
    ld a,b
    or a
    jr z,session_pl_direct_live
    ld a,(_netchesszx_session_peer_ready_state)
    rrca
    jr nc,session_pl_ping
    ld a,e
    sub 2
    cp 0x1b
    jr nc,session_pl_ping
    cp 0x17
    jr z,session_pl_ping
    cp 2
    jr z,session_pl_ping
    cp 7
    jr z,session_pl_ping
    dec a
    jr nz,session_pl_alive
    call _netchesszx_asm_ld_hl_ix4
    inc hl
    ld a,(hl)
    or a
    jr z,session_pl_ping
session_pl_alive:
    call session_pl_reset
    inc d
    jr session_pl_ping
session_pl_direct_live:
    ld a,e
    or a
    jr z,session_pl_ping
    cp 0x19
    jr nz,session_pl_alive
session_pl_ping:
    ld a,e
    cp 2
    jr nz,session_pl_ack_ping
    ld a,b
    or a
    call z,session_pl_reset
    ld a,d
    or a
    jr z,session_pl_ignored
    call _netchesszx_session_send_ack_ping
    ld a,l
    or a
    jr nz,session_pl_ignored
    pop bc
    or b
    jp nz,session_pl_disconnected
    jr session_pl_ignored
session_pl_ack_ping:
    cp 3
    jp nz,session_pl_event
    inc sp
    call _netchesszx_asm_ld_hl_ix4
    push hl
    call _netchesszx_session_ping_ack
session_pl_ignored:
    call _netchesszx_asm_ld_hl_ixm2
    xor a
    ld (hl),a
    inc hl
    ld (hl),a
    ld l,a
    jp _netchesszx_asm_leave_ix
session_pl_reset:
    push bc
    push de
    call _netchesszx_asm_ld_hl_ix4
    call _netchesszx_session_ping_reset
    pop de
    pop bc
    ret
#endasm
}

#else

uint8_t netchesszx_session_poll(netchesszx_session_ping_t *ping,
                                char *payload,
                                uint8_t payload_cap,
                                netchesszx_session_poll_result_t *out)
{
    int16_t link;
    uint8_t payload_flags = 0u;
    uint8_t retained = 0u;
    uint8_t is_mqtt = netchesszx_transport_is_mqtt();
    uint8_t ping_ev;

    out->event = NETCHESSZX_SESSION_EVENT_UNKNOWN;
    out->retained = 0u;
    if (payload_cap != 0u) {
        payload[0] = '\0';
        payload[(uint8_t)(payload_cap - 1u)] = '\0';
        if (payload_cap > NETCHESSZX_SAVE_RESTORE_FRAME_MAX) {
            payload[NETCHESSZX_SAVE_RESTORE_FRAME_MAX] = (char)0xff;
        }
    }

    link = spectrum_link_read_payload(payload, payload_cap);
    /* Broker PINGRESP no longer resets the session miss counter: it proves
       the BROKER is alive, not the peer. Peer liveness now runs on
       app-level PING/ACK PING over the topics (send_ping). */
    if (link == -2) {
        return NETCHESSZX_SESSION_POLL_DISCONNECTED;
    }
    if (link == SPECTRUM_LINK_READ_TIMEOUT) {
        if (is_mqtt && !netchesszx_session_peer_ready_state) {
            return NETCHESSZX_SESSION_POLL_NONE;
        }
        ping_ev = netchesszx_session_ping_timeout(
            ping,
            is_mqtt,
            (uint8_t)(is_mqtt || !netchesszx_session_is_host()));
        if (ping_ev != NETCHESSZX_SESSION_PING_NONE) {
            if (ping_ev == NETCHESSZX_SESSION_PING_LOST) {
                if ((uint8_t)(is_mqtt &
                              netchesszx_session_peer_ready_state)) {
                    if (netchesszx_session_is_host()) {
                        ping_ev = netchesszx_session_mqtt_publish_offline(
                            NETCHESSZX_SESSION_ROUTE_PRESENCE_PEER);
                        if (ping_ev) {
                            out->event = NETCHESSZX_SESSION_EVENT_BYE;
                            return NETCHESSZX_SESSION_POLL_EVENT;
                        }
                        (void)netchesszx_session_mqtt_publish_offline(
                            NETCHESSZX_SESSION_ROUTE_PRESENCE);
                        return NETCHESSZX_SESSION_POLL_DISCONNECTED;
                    }
                    /* A guest has no retained peer seat to reclaim. Keep the
                       broker alive and let the application enter its normal
                       MQTT peer-wait path through a logical BYE. */
                    out->event = NETCHESSZX_SESSION_EVENT_BYE;
                    return NETCHESSZX_SESSION_POLL_EVENT;
                }
                return NETCHESSZX_SESSION_POLL_DISCONNECTED;
            }
            if (!netchesszx_session_send_ping()) {
                if (is_mqtt) {
                    (void)netchesszx_session_mqtt_publish_offline(
                        NETCHESSZX_SESSION_ROUTE_PRESENCE);
                }
                return NETCHESSZX_SESSION_POLL_DISCONNECTED;
            }
            netchesszx_session_ping_sent(ping, is_mqtt);
        }
        return NETCHESSZX_SESSION_POLL_NONE;
    }
    if (link < 0) {
        return NETCHESSZX_SESSION_POLL_NONE;
    }

    spectrum_link_background_drain();
    if (is_mqtt) {
        payload_flags = spectrum_link_payload_flags();
        retained = (uint8_t)((payload_flags &
                              SPECTRUM_LINK_PAYLOAD_RETAINED) != 0u);
    }
    out->event = netchesszx_session_classify_event(payload,
                                                   is_mqtt,
                                                   retained,
                                                   netchesszx_session_is_host());
    out->retained = retained;
    if (is_mqtt && out->event == NETCHESSZX_SESSION_EVENT_MOVE &&
        (payload_flags & SPECTRUM_LINK_PAYLOAD_GAME_ROUTE) == 0u) {
        goto ignored;
    }
    if (netchesszx_session_event_ignores_retained(out->event, retained)) {
        goto ignored;
    }
    if (out->event == NETCHESSZX_SESSION_EVENT_ACK_RESET &&
        !CONTROL_IS_RESET(netchesszx_session_view()->control_pending)) {
        return NETCHESSZX_SESSION_POLL_EVENT;
    }
    if (!is_mqtt && out->event != NETCHESSZX_SESSION_EVENT_UNKNOWN &&
        out->event != NETCHESSZX_SESSION_EVENT_MOVE) {
        netchesszx_session_ping_rx_data(ping);
    }
    if ((uint8_t)(is_mqtt & netchesszx_session_peer_ready_state) &&
        out->event >= NETCHESSZX_SESSION_EVENT_PING &&
        out->event <= NETCHESSZX_SESSION_EVENT_HOST_BUSY &&
        out->event != NETCHESSZX_SESSION_EVENT_MOVE &&
         out->event != NETCHESSZX_SESSION_EVENT_ACK_MOVE &&
         out->event != NETCHESSZX_SESSION_EVENT_NACK_MOVE &&
         (out->event != NETCHESSZX_SESSION_EVENT_ACK_PING ||
         ping->misses != 0u)) {
        netchesszx_session_ping_rx_data(ping);
        ++retained;
    }
    if (out->event == NETCHESSZX_SESSION_EVENT_PING) {
        if (is_mqtt) {
            if (!retained) {
                goto ignored;
            }
        } else {
            netchesszx_session_ping_rx_direct_peer_ping(ping);
        }
        /* DIRECT: dropped ACK send = peer counts one miss and re-pings. */
        if (!netchesszx_session_send_ack_ping() && is_mqtt) {
            return NETCHESSZX_SESSION_POLL_DISCONNECTED;
        }
        goto ignored;
    }
    if (out->event == NETCHESSZX_SESSION_EVENT_ACK_PING) {
        (void)payload;
        (void)netchesszx_session_ping_ack(ping, is_mqtt);
        goto ignored;
    }
    return NETCHESSZX_SESSION_POLL_EVENT;

ignored:
    out->event = NETCHESSZX_SESSION_EVENT_UNKNOWN;
    out->retained = 0u;
    return NETCHESSZX_SESSION_POLL_NONE;
}
#endif
