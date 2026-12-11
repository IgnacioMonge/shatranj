#include "spectrum/session/event.h"

#include "common/protocol/direct_session_protocol.h"
#include "common/protocol/game_protocol.h"
#include "common/protocol/mqtt_session_protocol.h"
#include "spectrum/config/session.h"
#include "spectrum/session/mqtt.h"

/* Classic runs the MQTT tail of netchesszx_session_classify_event and
   netchesszx_session_mqtt_host_flags as hand-written Z80, with
   side_relation, parse_side and parse_join folded in (mqtt.c and
   mqtt_session_protocol.c drop them). MQTT_PRESENCE_ASM=0 builds the C, the
   host path and the reference of tests/tools/test_c2asm_mqtt_presence_res.py. */
#ifndef MQTT_PRESENCE_ASM
#if defined(NETCHESSZX_SDCC_IY) && !defined(NETCHESSZX_HOST_TEST) && \
    !defined(NETCHESSZX_HOST_SESSION_TEST) && !defined(NETCHESSZX_NEXT) && \
    !defined(NETCHESSZX_SPECTRANEXT)
#define MQTT_PRESENCE_ASM 1
#else
#define MQTT_PRESENCE_ASM 0
#endif
#endif

/* netchesszx_session_event_ignores_retained (Classic and Next) and, where
   MQTT_PRESENCE_ASM supplies the MQTT tail (Classic), the head of
   netchesszx_session_classify_event run as hand-written Z80.
   SESSION_EVENT_ASM=0 builds the C, the reference of
   tests/tools/test_c2asm_session_event_res.py. */
#ifndef SESSION_EVENT_ASM
#if defined(NETCHESSZX_SDCC_IY) && !defined(NETCHESSZX_HOST_TEST) && \
    !defined(NETCHESSZX_HOST_SESSION_TEST) && !defined(NETCHESSZX_SPECTRANEXT)
#define SESSION_EVENT_ASM 1
#else
#define SESSION_EVENT_ASM 0
#endif
#endif

uint8_t netchesszx_session_peer_ready_state;

void netchesszx_session_peer_reset(void)
{
    netchesszx_session_peer_ready_state = 0u;
    netchesszx_peer_name[0] = '\0';
}

void netchesszx_session_peer_mark_ready(void)
{
    netchesszx_session_peer_ready_state = 1u;
}

uint8_t netchesszx_session_peer_ready(void)
{
    return netchesszx_session_peer_ready_state;
}

uint8_t netchesszx_session_mqtt_can_accept_game_start(void)
{
    return (uint8_t)(netchesszx_session_peer_ready_state &&
                     netchesszx_host_color_ready &&
                     netchesszx_mqtt_session_id != 0u);
}

#if SESSION_EVENT_ASM
/* The Z80 takes the SDCC frame (a one-byte event, then retained) and
   hard-codes these event values. */
typedef char session_event_retained_check[
    sizeof(netchesszx_session_event_t) == 1u &&
    NETCHESSZX_SESSION_EVENT_PING == 2 &&
    NETCHESSZX_SESSION_EVENT_HOST_BUSY == 0x1c &&
    NETCHESSZX_SESSION_EVENT_MQTT_PEER_OFFLINE == 0x1e &&
    NETCHESSZX_SESSION_EVENT_MQTT_FOREIGN_HOST == 0x1f &&
    NETCHESSZX_SESSION_EVENT_MQTT_TEXT == 0x24 &&
    NETCHESSZX_SESSION_EVENT_CANCEL_TAKEBACK == 0x25 &&
    NETCHESSZX_SESSION_EVENT_PEER_NAME == 0x47 ? 1 : -1];

uint8_t netchesszx_session_event_ignores_retained(netchesszx_session_event_t event,
                                                   uint8_t retained) __naked
{
    (void)event;
    (void)retained;
#asm
    pop bc
    pop de                              ; E = event, D = retained
    push de
    push bc
    ld a,d
    or a
    ld l,a
    ret z                               ; live
    ld l,1
    ld a,e
    sub 2
    cp 0x1b                             ; PING .. HOST_BUSY
    ret c
    sub 0x1c
    cp 2                                ; MQTT_PEER_OFFLINE, MQTT_FOREIGN_HOST
    ret c
    sub 6
    cp 2                                ; MQTT_TEXT, CANCEL_TAKEBACK
    ret c
    sub 0x23                            ; PEER_NAME
    ret z
    dec l
    ret
#endasm
}
#else
uint8_t netchesszx_session_event_ignores_retained(netchesszx_session_event_t event,
                                                   uint8_t retained)
{
    uint8_t e = (uint8_t)event;

    return (uint8_t)(retained &&
        ((e >= (uint8_t)NETCHESSZX_SESSION_EVENT_PING &&
          e <= (uint8_t)NETCHESSZX_SESSION_EVENT_HOST_BUSY) ||
         e == (uint8_t)NETCHESSZX_SESSION_EVENT_MQTT_PEER_OFFLINE ||
         e == (uint8_t)NETCHESSZX_SESSION_EVENT_MQTT_FOREIGN_HOST ||
         e == (uint8_t)NETCHESSZX_SESSION_EVENT_MQTT_TEXT ||
         e == (uint8_t)NETCHESSZX_SESSION_EVENT_CANCEL_TAKEBACK ||
         e == (uint8_t)NETCHESSZX_SESSION_EVENT_PEER_NAME));
}
#endif

#if MQTT_PRESENCE_ASM
/* Classic: the MQTT tail of netchesszx_session_classify_event (its #else C
   below) and, as a second entry, netchesszx_session_mqtt_host_flags (the
   #elif C right after this), in Z80. */
netchesszx_session_event_t netchesszx_session_mqtt_classify(const char *payload,
                                                            uint8_t retained,
                                                            uint8_t is_host)
    __naked
{
    (void)payload;
    (void)retained;
    (void)is_host;
#asm
    EXTERN _netchess_mqtt_session_parse_host
    EXTERN _netchess_mqtt_session_parse_sid_end
    EXTERN _netchesszx_session_configure
    EXTERN _netchesszx_local_color
    EXTERN _netchesszx_host_color_ready
    EXTERN _netchesszx_mqtt_session_id
    PUBLIC _netchesszx_session_mqtt_host_flags
    pop bc
    pop hl                              ; HL = payload
    pop de                              ; E = retained, D = is_host
    push de
    push hl
    push bc
    ld a, (hl)
    cp 'F'
    jr z, mq_f
    cp 'H'
    jr z, mq_h
    cp 'J'
    jr z, mq_j
    cp 'O'
    jr z, mq_o
    cp 'M'
    jr z, mq_zero
    or a
    ld l, 0x24                          ; MQTT_TEXT
    ret nz
    ld l, 0x1d                          ; MQTT_EMPTY
    ret
mq_f:
    call mq_rel
    cp 6                                ; REMOTE | CURRENT
    ld l, 0x1e                          ; MQTT_PEER_OFFLINE
    ret z
    rrca                                ; LOCAL
    ld l, 0x22                          ; MQTT_LOCAL_OFFLINE
    ret c
mq_zero:
    ld l, 0                             ; UNKNOWN
    ret
mq_o:
    ld a, d
    or a
    jr nz, mq_zero                      ; host
    or e
    jr z, mq_zero                       ; live echo
    call mq_rel
    cp 5                                ; LOCAL | CURRENT
    ld l, 0x23                          ; MQTT_SEAT_TAKEN
    ret z
    jr mq_zero
mq_h:
    ld a, d
    or a
    jr nz, mq_h_host
    inc hl
    ld a, (hl)
    cp ' '
    ld l, 0x20                          ; MQTT_HOST
    ret z
    jr mq_zero
mq_h_host:
    call mq_host
    jr c, mq_zero
    ld l, 0x1f                          ; MQTT_FOREIGN_HOST
    ret nz
    jr mq_zero
mq_j:
    ld a, e
    or a
    jr nz, mq_zero                      ; retained
    or d
    jr z, mq_zero                       ; guest
    inc hl
    ld a, (hl)
    cp ' '
    jr nz, mq_zero
    inc hl
    call mq_sid
    jr c, mq_zero
    ld l, 0x21                          ; MQTT_PEER_READY
    ret z
    jr mq_zero

    ; (payload, game_active, retained, bad_color) -> host flags
_netchesszx_session_mqtt_host_flags:
    ld hl, 7
    add hl, sp
    ld d, (hl)
    dec hl
    ld e, (hl)                          ; DE = bad_color
    xor a
    ld (de), a
    dec hl
    dec hl
    or (hl)                             ; game_active
    jr nz, mq_zero
    dec hl
    ld a, (hl)
    dec hl
    ld l, (hl)
    ld h, a
    push de
    call mq_host
    pop hl                              ; HL = bad_color
    jr nc, mq_hf_parsed
    ld (hl), 1
    jr mq_zero
mq_hf_parsed:
    ld b, 0
    jr z, mq_hf_kept                    ; same session id
    ld hl, (_netchesszx_mqtt_session_id)
    ld a, h
    or l
    jr z, mq_hf_kept                    ; no session id yet
    ld b, 0x22                          ; NEW_LIVE_SESSION | ACTIVATE_SIDE
mq_hf_kept:
    ld hl, 5
    add hl, sp
    ld a, (hl)
    or a
    ld l, 0x04                          ; RETAINED_WAIT
    ret nz
    ld (_netchesszx_mqtt_session_id), de
    ld a, (_netchesszx_host_color_ready)
    or a
    jr nz, mq_hf_ready
    set 1, b                            ; ready mode 2: ACTIVATE_SIDE
mq_hf_ready:
    ld a, (_netchesszx_local_color)
    push af                             ; A = old local color
    push bc                             ; C = host color, B = flags
    ld hl, 0x0101                       ; ROLE_JOIN, TRANSPORT_MQTT
    push hl
    call _netchesszx_session_configure
    pop hl
    pop bc
    pop af
    ld hl, _netchesszx_local_color
    sub (hl)
    ld hl, _netchesszx_session_peer_ready_state
    jr z, mq_hf_flags                   ; same color
    set 0, b                            ; COLOR_CHANGED
    ld a, (hl)
    or a
    jr z, mq_hf_flags
    ld a, b
    or 0x22                             ; peer reset: NEW_LIVE_SESSION | ACTIVATE_SIDE
    ld b, a
mq_hf_flags:
    bit 5, b
    jr nz, mq_hf_wait                   ; peer state was reset
    ld a, (hl)
    or a
    jr nz, mq_hf_done
mq_hf_wait:
    ld (hl), 1
    ld a, b
    or 0x08                             ; READY_WAIT
    bit 1, a
    jr nz, mq_hf_side
    or 0x10                             ; ready mode 1: PUBLISH_SETUP
mq_hf_side:
    ld b, a
mq_hf_done:
    ld l, b
    ret

    ; HL = payload whose verb matched. A = side_relation: 0 when the
    ; payload does not parse, else LOCAL (1) or REMOTE (2) plus CURRENT (4).
mq_rel:
    inc hl
    ld a, (hl)
    cp ' '
    jr nz, mq_rel_none
    inc hl
    ld a, (hl)
    cp 'W'
    jr z, mq_rel_side
    cp 'B'
    jr nz, mq_rel_none
mq_rel_side:
    ld c, a
    ld a, (_netchesszx_local_color)
    sub 1
    sbc a, a                            ; FF when the local side is white
    xor c                               ; bit 0 clear: side is the local one
    and 1
    inc a
    ld c, a
    inc hl
    ld a, (hl)
    or a
    jr z, mq_rel_done                   ; no session id
    cp ' '
    jr nz, mq_rel_none
    inc hl
    push bc
    call mq_sid
    pop bc
    jr c, mq_rel_none
    jr nz, mq_rel_done
    set 2, c
mq_rel_done:
    ld a, c
    ret
mq_rel_none:
    xor a
    ret

    ; HL = payload. Carry: netchess_mqtt_session_parse_host failed; else
    ; C = host color, DE = session id and Z when DE is the current id.
mq_host:
    push hl                             ; session id slot
    push hl                             ; host color slot
    ex de, hl
    ld hl, 2
    add hl, sp
    push hl
    dec hl
    dec hl
    push hl
    push de
    call _netchess_mqtt_session_parse_host
    pop af
    pop af
    pop af
    pop bc
    jr mq_sid_check

    ; HL = text. Carry: netchess_mqtt_session_parse_sid_end failed; else
    ; DE = session id and Z when DE is the current id.
mq_sid:
    push hl                             ; session id slot
    ex de, hl
    ld hl, 0
    add hl, sp
    push hl
    push de
    call _netchess_mqtt_session_parse_sid_end
    pop af
    pop af
mq_sid_check:
    pop de
    ld a, l
    sub 1
    ret c
    ld hl, (_netchesszx_mqtt_session_id)
    sbc hl, de
    ld a, h
    or l
    ret
#endasm
}
#elif !(defined(NETCHESSZX_SDCC_IY) && !defined(NETCHESSZX_HOST_TEST) && defined(NETCHESSZX_NEXT))
uint8_t netchesszx_session_mqtt_host_flags(const char *payload,
                                           uint8_t game_active,
                                           uint8_t retained,
                                           uint8_t *bad_color)
{
    uint8_t host_color;
    uint8_t old_local;
    uint8_t color_changed;
    uint8_t new_live_session;
    uint8_t ready_mode;
    uint16_t session_id;
    uint8_t flags = 0u;

    *bad_color = 0u;
    if (game_active) {
        return 0u;
    }
    if (!netchesszx_session_mqtt_parse_host_payload(payload,
                                                    &host_color,
                                                    &session_id)) {
        *bad_color = 1u;
        return 0u;
    }
    if (retained) {
        return NETCHESSZX_SESSION_MQTT_HOST_RETAINED_WAIT;
    }
    new_live_session = (uint8_t)(netchesszx_mqtt_session_id != 0u &&
                                 session_id != netchesszx_mqtt_session_id);
    netchesszx_mqtt_session_id = session_id;
    old_local = netchesszx_local_color;
    /* 1 = already ready, 2 = this host payload made the side ready. */
    ready_mode = (uint8_t)(!new_live_session && netchesszx_host_color_ready
                               ? 1u : 2u);
    netchesszx_session_configure(NETCHESSZX_SESSION_ROLE_JOIN,
                                 NETCHESSZX_TRANSPORT_MQTT,
                                 host_color);
    color_changed = (uint8_t)(old_local != netchesszx_local_color);
    if (new_live_session ||
        (color_changed && netchesszx_session_peer_ready_state)) {
        netchesszx_session_peer_ready_state = 0u;
        flags |= NETCHESSZX_SESSION_MQTT_HOST_NEW_LIVE_SESSION;
        if (color_changed) {
            ready_mode = 2u;
        }
    }
    if (color_changed) {
        flags |= NETCHESSZX_SESSION_MQTT_HOST_COLOR_CHANGED;
    }
    if (ready_mode == 2u) {
        flags |= NETCHESSZX_SESSION_MQTT_HOST_ACTIVATE_SIDE;
    }
    if (!netchesszx_session_peer_ready_state) {
        if (ready_mode == 1u) {
            flags |= NETCHESSZX_SESSION_MQTT_HOST_PUBLISH_SETUP;
        }
        netchesszx_session_peer_ready_state = 1u;
        flags |= NETCHESSZX_SESSION_MQTT_HOST_READY_WAIT;
    }
    return flags;
}
#endif

#if SESSION_EVENT_ASM && MQTT_PRESENCE_ASM && !defined(NETCHESSZX_NEXT_BANKING)
/* Classic: the classifier head (its #else C) in Z80, calling the same
   callees with the same arguments; the vector checks the PING token offset
   (NETCHESS_PROTO_PING is ACK_PING + 4). */
typedef char session_event_classify_check[
    sizeof(const char *) == 2u && sizeof(netchesszx_session_event_t) == 1u &&
    NETCHESSZX_SESSION_EVENT_UNKNOWN == 0 &&
    NETCHESSZX_SESSION_EVENT_PING == 2 &&
    NETCHESSZX_SESSION_EVENT_ACK_PING == 3 &&
    NETCHESSZX_SESSION_EVENT_ACK_MOVE == 4 &&
    NETCHESSZX_SESSION_EVENT_MOVE == 0x19 &&
    NETCHESSZX_SESSION_EVENT_CHAT == 0x1b ? 1 : -1];

netchesszx_session_event_t netchesszx_session_classify_event(
    const char *payload,
    uint8_t is_mqtt,
    uint8_t retained,
    uint8_t is_host) __naked
{
    (void)payload;
    (void)is_mqtt;
    (void)retained;
    (void)is_host;
#asm
    EXTERN _netchess_text_is
    EXTERN _netchess_after_prefix
    EXTERN _netchess_proto_parse_ply_tail
    EXTERN _netchesszx_session_classify_game_payload
    EXTERN _NETCHESS_PROTO_ACK_PING
    EXTERN _NETCHESS_PROTO_CHAT_PREFIX
    EXTERN _NETCHESS_PROTO_MOVE_PREFIX
    EXTERN _NETCHESS_PROTO_ACK_PREFIX
    ; SP+2 payload, +4 is_mqtt, +5 retained, +6 is_host.
    ld de,_NETCHESS_PROTO_ACK_PING
    call ce_is
    ld a,l
    or a
    ld l,3                              ; ACK_PING
    ret nz
    ld de,_NETCHESS_PROTO_ACK_PING+4
    call ce_is
    ld a,l
    or a
    ld l,2                              ; PING
    ret nz
    ld de,_NETCHESS_PROTO_CHAT_PREFIX
    call ce_after
    ld a,h
    or l
    ld l,0x1b                           ; CHAT
    ret nz
    ld de,_NETCHESS_PROTO_MOVE_PREFIX
    call ce_after
    ld a,h
    or l
    ld l,0x19                           ; MOVE
    ret nz
    ld de,_NETCHESS_PROTO_ACK_PREFIX
    call ce_after                       ; HL = tail, or NULL
    ex de,hl
    ld hl,0
    push hl                             ; char ply[6]
    push hl
    push hl
    push hl                             ; text high byte, text_cap 0
    ld l,6
    push hl                             ; ply_cap 6, text low byte
    ld hl,4
    add hl,sp
    push hl                             ; ply
    push de                             ; tail
    call _netchess_proto_parse_ply_tail
    ld a,l
    ld hl,14
    add hl,sp
    ld sp,hl
    or a
    ld l,4                              ; ACK_MOVE
    ret nz
    pop bc
    pop hl
    push hl
    push bc
    push hl
    call _netchesszx_session_classify_game_payload
    pop bc
    ld a,l
    or a
    ret nz                              ; CONTROL named it
    ld hl,2
    add hl,sp
    ld e,(hl)
    inc hl
    ld d,(hl)                           ; DE = payload
    inc hl
    ld a,(hl)                           ; is_mqtt
    inc hl
    ld c,(hl)                           ; retained
    inc hl
    ld b,(hl)                           ; is_host
    or a
    ld l,a
    ret z                               ; UNKNOWN
    push bc
    push de
    call _netchesszx_session_mqtt_classify
    pop bc
    pop bc
    ret
ce_is:
    ld bc,_netchess_text_is
    jr ce_go
ce_after:
    ld bc,_netchess_after_prefix
    ; Enter callee BC with (payload, DE); it returns to the body.
ce_go:
    pop hl                              ; return address in the body
    push de
    push hl
    ld hl,6
    add hl,sp
    ld a,(hl)
    inc hl
    ld h,(hl)
    ld l,a                              ; payload
    ex (sp),hl
    push hl
    push bc
    ret
#endasm
}
#else
netchesszx_session_event_t netchesszx_session_classify_event(
    const char *payload,
    uint8_t is_mqtt,
    uint8_t retained,
    uint8_t is_host)
{
#if !(defined(NETCHESSZX_SDCC_IY) && !defined(NETCHESSZX_HOST_TEST) && !defined(NETCHESSZX_SPECTRANEXT))
    if (!is_mqtt && netchess_direct_is_hello(payload)) {
        return NETCHESSZX_SESSION_EVENT_DIRECT_HELLO;
    }
#endif
    if (netchess_text_is(payload, NETCHESS_PROTO_ACK_PING)) {
        return NETCHESSZX_SESSION_EVENT_ACK_PING;
    }
    if (netchess_text_is(payload, NETCHESS_PROTO_PING)) {
        return NETCHESSZX_SESSION_EVENT_PING;
    }
    /* CHAT is rendered by GUI_LOG immediately after classification. Keep this
       hot prefix out of CONTROL so a receive burst can retain GUI_LOG. */
    if (netchess_after_prefix(payload, NETCHESS_PROTO_CHAT_PREFIX) != 0) {
        return NETCHESSZX_SESSION_EVENT_CHAT;
    }
#if !defined(NETCHESSZX_NEXT_BANKING) && !defined(NETCHESSZX_SPECTRANEXT)
    /* Only here does a switch read the overlay from SD (~30 ms on a real
       Classic), so only here do the per-ply MOVE and ACK skip CONTROL. */
    /* Every remote ply starts with a MOVE: name it here too, so the ply does
       not load CONTROL just to classify it. */
    if (netchess_after_prefix(payload, NETCHESS_PROTO_MOVE_PREFIX) != 0) {
        return NETCHESSZX_SESSION_EVENT_MOVE;
    }
    {
        char ply[6];

        /* CONTROL's rule: 1-5 ply digits, then end or a space. */
        if (netchess_proto_parse_ply_tail(
                netchess_after_prefix(payload, NETCHESS_PROTO_ACK_PREFIX),
                ply, sizeof(ply), 0, 0u)) {
            return NETCHESSZX_SESSION_EVENT_ACK_MOVE;
        }
    }
#endif

    {
        netchesszx_session_event_t event =
            netchesszx_session_classify_game_payload(payload);

        if (event != NETCHESSZX_SESSION_EVENT_UNKNOWN) {
            return event;
        }
    }

    if (!is_mqtt) {
        return NETCHESSZX_SESSION_EVENT_UNKNOWN;
    }
#if (defined(NETCHESSZX_SDCC_IY) && !defined(NETCHESSZX_HOST_TEST) && \
     defined(NETCHESSZX_NEXT)) || MQTT_PRESENCE_ASM
    /* Next: MQTT_CONNECT classifies presence and other MQTT text (cold
       phases). Classic: the Z80 above. */
    return netchesszx_session_mqtt_classify(payload, retained, is_host);
#else
    if (payload[0] == '\0') {
        return NETCHESSZX_SESSION_EVENT_MQTT_EMPTY;
    }
    switch (payload[0]) {
    case 'F': {
        uint8_t relation =
            netchesszx_session_mqtt_side_relation(payload, 'F');

        /* F without the current session id is a stray client's will and
           cannot kill a live game. */
        if (relation == (NETCHESSZX_SESSION_MQTT_SIDE_REMOTE |
                         NETCHESSZX_SESSION_MQTT_SIDE_CURRENT)) {
            return NETCHESSZX_SESSION_EVENT_MQTT_PEER_OFFLINE;
        }
        if ((relation & NETCHESSZX_SESSION_MQTT_SIDE_LOCAL) != 0u) {
            return NETCHESSZX_SESSION_EVENT_MQTT_LOCAL_OFFLINE;
        }
        break;
    }
    case 'H':
        if (is_host) {
            uint8_t host_color;
            uint16_t session_id;

            if (netchesszx_session_mqtt_parse_host_payload(payload,
                                                           &host_color,
                                                           &session_id) &&
                session_id != netchesszx_mqtt_session_id) {
                return NETCHESSZX_SESSION_EVENT_MQTT_FOREIGN_HOST;
            }
        } else if (payload[1] == ' ') {
            return NETCHESSZX_SESSION_EVENT_MQTT_HOST;
        }
        break;
    case 'J':
        if (!retained && is_host) {
            uint16_t session_id;

            if (netchesszx_session_mqtt_parse_join_payload(payload,
                                                           &session_id) &&
                session_id == netchesszx_mqtt_session_id) {
                return NETCHESSZX_SESSION_EVENT_MQTT_PEER_READY;
            }
        }
        break;
    case 'M':
        break;
    case 'O':
        /* Only a retained O for our own side AND the probed session proves
           occupancy. Stale sessions and live echoes fall through. */
        if (retained && !is_host &&
            netchesszx_session_mqtt_side_relation(payload, 'O') ==
                (NETCHESSZX_SESSION_MQTT_SIDE_LOCAL |
                 NETCHESSZX_SESSION_MQTT_SIDE_CURRENT)) {
            return NETCHESSZX_SESSION_EVENT_MQTT_SEAT_TAKEN;
        }
        break;
    default:
        return NETCHESSZX_SESSION_EVENT_MQTT_TEXT;
    }
    return NETCHESSZX_SESSION_EVENT_UNKNOWN;
#endif
}
#endif
