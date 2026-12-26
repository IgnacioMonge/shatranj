#include "spectrum/session/event.h"

#include "common/protocol/game_protocol.h"
#include "common/protocol/mqtt_session_protocol.h"
#include "common/savegame/savegame_format.h"

#ifdef NETCHESSZX_FIXED_LOW_RAM
#include "spectrum/overlay/overlay_context.h"
#include "spectrum/overlay/overlay_api.h"
#include "spectrum/lowram_map.h"
#include "spectrum/session/identity.h"
#endif

#ifndef CONTROL_CLASSIFY_ASM
#if defined(NETCHESSZX_SDCC_IY) && !defined(NETCHESSZX_HOST_TEST) && \
    !defined(NETCHESSZX_HOST_SESSION_TEST)
#define CONTROL_CLASSIFY_ASM 1
#else
#define CONTROL_CLASSIFY_ASM 0
#endif
#endif

#if CONTROL_CLASSIFY_ASM
/* Hardcoded event IDs and context offsets in control_classify_ovl below.
   Vector: tests/tools/test_c2asm_control_ovl.py. */
typedef char control_classify_asm_check[
    sizeof(const char *) == 2u &&
    sizeof(uint16_t) == 2u &&
    sizeof(uint8_t) == 1u &&
    SPECTRUM_OVL_CTX_PTR_LO == 0u &&
    SPECTRUM_OVL_CTX_PTR_HI == 1u &&
    NETCHESSZX_SAVE_RESTORE_FRAME_MAX == 35u &&
    NETCHESSZX_TRANSPORT_MQTT == 1u &&
    NETCHESSZX_SESSION_EVENT_UNKNOWN == 0 &&
    NETCHESSZX_SESSION_EVENT_DIRECT_HELLO == 1 &&
    NETCHESSZX_SESSION_EVENT_ACK_MOVE == 4 &&
    NETCHESSZX_SESSION_EVENT_ACK_RESET == 5 &&
    NETCHESSZX_SESSION_EVENT_ACK_DRAW == 6 &&
    NETCHESSZX_SESSION_EVENT_ACK_GAME_START == 7 &&
    NETCHESSZX_SESSION_EVENT_ACK_RESIGN == 8 &&
    NETCHESSZX_SESSION_EVENT_NACK_MOVE == 9 &&
    NETCHESSZX_SESSION_EVENT_NACK_RESET == 10 &&
    NETCHESSZX_SESSION_EVENT_NACK_DRAW == 11 &&
    NETCHESSZX_SESSION_EVENT_NACK_GAME_START == 12 &&
    NETCHESSZX_SESSION_EVENT_BYE == 13 &&
    NETCHESSZX_SESSION_EVENT_RESET == 14 &&
    NETCHESSZX_SESSION_EVENT_DRAW == 15 &&
    NETCHESSZX_SESSION_EVENT_CANCEL_RESET == 16 &&
    NETCHESSZX_SESSION_EVENT_CANCEL_DRAW == 17 &&
    NETCHESSZX_SESSION_EVENT_RESIGN == 18 &&
    NETCHESSZX_SESSION_EVENT_GAME_START == 19 &&
    NETCHESSZX_SESSION_EVENT_RESTORE_RQ == 20 &&
    NETCHESSZX_SESSION_EVENT_RESTORE_RY == 21 &&
    NETCHESSZX_SESSION_EVENT_RESTORE_RN == 22 &&
    NETCHESSZX_SESSION_EVENT_RESTORE_RS == 23 &&
    NETCHESSZX_SESSION_EVENT_RESTORE_RA == 24 &&
    NETCHESSZX_SESSION_EVENT_MOVE == 25 &&
    NETCHESSZX_SESSION_EVENT_TAKEBACK == 26 &&
    NETCHESSZX_SESSION_EVENT_CHAT == 27 &&
    NETCHESSZX_SESSION_EVENT_HOST_BUSY == 28 &&
    NETCHESSZX_SESSION_EVENT_CANCEL_TAKEBACK == 37 &&
    NETCHESSZX_SESSION_EVENT_MACH_BASE == 0x40u &&
    NETCHESS_PLAT_ZX == 1u &&
    NETCHESS_PLAT_NXT == 2u &&
    NETCHESS_PLAT_MAC == 3u &&
    NETCHESS_PLAT_LNX == 4u &&
    NETCHESS_PLAT_PC == 5u &&
    NETCHESS_PLAT_SPCX == 6u &&
    NETCHESSZX_SESSION_EVENT_PEER_NAME == 0x47u &&
    ' ' == 0x20 && '0' == 0x30 ? 1 : -1];

void control_link_is_mqtt(void);  /* entry_control.asm: Z when MQTT */

#ifdef NETCHESSZX_FIXED_LOW_RAM
/* Rows of {token, event}: the first token that starts the payload and whose
   tail the event allows names the event. Bit 7 takes any tail, bit 5 also a
   space. 0x50 to 0x53 are not events: the text after the prefix decides. */
uint8_t control_classify_ovl(volatile uint8_t *ctx) __z88dk_fastcall __naked
{
    (void)ctx;
#asm
    ld c,(hl)
    inc hl
    ld b,(hl)                       ; BC = text, down to cc_matched
    push bc
    ld h,b
    ld l,c
    call _netchess_proto_takeback_ply
    pop bc
    ld a,h
    or l
    jr z,cc_name
    ld a,(bc)
    cp 'C'
    ld l,37
    ret z
    ld l,26
    ret
cc_name:
    push bc
    ld h,b
    ld l,c
    call _netchess_proto_name_tail
    pop bc
    ld a,h
    or l
    ld l,0x47
    ret nz
    ld hl,cc_table
    call _control_link_is_mqtt
    jr nz,cc_walk
    ld hl,cc_table+3                ; MQTT has no HELLO
cc_walk:
    ld e,(hl)
    inc hl
    ld d,(hl)
    inc hl
    push hl
    ld h,b
    ld l,c
cc_match:
    ld a,(de)
    or a
    jr z,cc_matched
    cp (hl)
    inc hl
    inc de
    jr z,cc_match
    pop hl
cc_next:
    inc hl
    jr cc_walk
cc_matched:
    ld a,(hl)
    ex de,hl                        ; DE = tail
    pop hl
    or a
    jr z,cc_hit
    bit 7,(hl)
    jr nz,cc_hit
    bit 5,(hl)
    jr z,cc_next
    cp 0x20
    jr nz,cc_next
cc_hit:
    ld a,(hl)
    and 0x5f
    ld l,a
    cp 0x50
    ret c
    ld b,d
    ld c,e
    ld hl,cc_mach_table
    sub 0x52
    jr z,cc_walk
    jr c,cc_reply
    ld b,30                         ; RS0x: exactly 30 characters
cc_rs:
    ld a,(de)
    or a
    jr z,cc_none
    inc de
    djnz cc_rs
    ld a,(de)
    or a
    ld l,23
    ret z
cc_none:
    ld l,0
    ret
cc_reply:
    ld hl,cc_nack_table
    inc a
    jr z,cc_ply
    ld hl,cc_ack_table
cc_ply:
    ld a,(de)
    sub 0x30
    cp 10
    jr nc,cc_tokens
    ld l,(hl)
    ld b,5                          ; 1 to 5 digits, then the end or a space
cc_digit:
    inc de
    ld a,(de)
    and 0xdf
    ret z
    ld a,(de)
    sub 0x30
    cp 10
    jr nc,cc_none
    djnz cc_digit
    jr cc_none
cc_tokens:
    inc hl
    jr cc_walk
cc_table:
    defw cc_str_hello
    defb 0x80+1
    defw _NETCHESS_PROTO_MOVE_PREFIX
    defb 0x80+25
    defw _NETCHESS_PROTO_CHAT_PREFIX
    defb 0x80+27
    defw _NETCHESS_PROTO_CANCEL_RESET
    defb 16
    defw _NETCHESS_PROTO_CANCEL_DRAW
    defb 17
    defw _NETCHESS_PROTO_BYE
    defb 13
    defw cc_str_busy
    defb 28
    defw _NETCHESS_PROTO_ACK_PREFIX
    defb 0x80+0x50
    defw _NETCHESS_PROTO_NACK_PREFIX
    defb 0x80+0x51
    defw cc_str_mach
    defb 0x80+0x52
    defw cc_str_rs00
    defb 0x80+0x53
    defw cc_str_rs01
    defb 0x80+0x53
    defw cc_str_rq
    defb 20
    defw cc_str_ry
    defb 21
    defw cc_str_rn
    defb 22
    defw cc_str_ra
    defb 24
    defw _NETCHESS_PROTO_GAME_START
    defb 0x20+19
    defw _NETCHESS_PROTO_NACK_RESET+5
    defb 14
    defw _NETCHESS_PROTO_DRAW
    defb 15
    defw _NETCHESS_PROTO_ACK_RESIGN+4
    defb 18
    defw cc_str_empty
    defb 0x80
; Replies: the event of a ply, then the tokens.
cc_ack_table:
    defb 4
    defw _NETCHESS_PROTO_GAME_START
    defb 7
    defw _NETCHESS_PROTO_NACK_RESET+5
    defb 5
    defw _NETCHESS_PROTO_DRAW
    defb 6
    defw _NETCHESS_PROTO_ACK_RESIGN+4
    defb 8
    defw cc_str_empty
    defb 0x80
cc_nack_table:
    defb 9
    defw _NETCHESS_PROTO_GAME_START
    defb 0x20+12
    defw _NETCHESS_PROTO_NACK_RESET+5
    defb 0x20+10
    defw _NETCHESS_PROTO_DRAW
    defb 0x20+11
    defw cc_str_empty
    defb 0x80
cc_mach_table:
    defw cc_str_zx
    defb 0x41
    defw cc_str_nxt
    defb 0x42
    defw cc_str_mac
    defb 0x43
    defw cc_str_lnx
    defb 0x44
    defw cc_str_pc
    defb 0x45
    defw cc_str_spcx
    defb 0x46
    defw cc_str_empty
    defb 0x80
cc_str_hello:
    defm "HELLO DIRECT ",0
cc_str_busy:
    defm "BUSY",0
cc_str_mach:
    defm "MACH ",0
cc_str_zx:
    defm "ZX",0
cc_str_nxt:
    defm "NXT",0
cc_str_mac:
    defm "MAC",0
cc_str_lnx:
    defm "LNX",0
cc_str_pc:
    defm "PC",0
cc_str_spcx:
    defm "SPCX",0
cc_str_rs00:
    defm "RS00 ",0
cc_str_rs01:
    defm "RS01 ",0
cc_str_rq:
    defm "RQ",0
cc_str_ry:
    defm "RY",0
cc_str_rn:
    defm "RN",0
cc_str_ra:
    defm "RA"
cc_str_empty:
    defb 0
#endasm
}
#endif
#else
#define SESSION_CONTROL_ACK 0u
#define SESSION_CONTROL_NACK 1u
#define SESSION_CONTROL_PAYLOAD 2u
typedef struct session_control_token {
    const char *token;
    uint8_t ack_event;
    uint8_t nack_event;
    uint8_t payload_event;
} session_control_token_t;

static const session_control_token_t session_control_tokens[] = {
    { NETCHESS_PROTO_GAME_START,
      NETCHESSZX_SESSION_EVENT_ACK_GAME_START,
      NETCHESSZX_SESSION_EVENT_NACK_GAME_START,
      NETCHESSZX_SESSION_EVENT_GAME_START },
    { NETCHESS_PROTO_RESET,
      NETCHESSZX_SESSION_EVENT_ACK_RESET,
      NETCHESSZX_SESSION_EVENT_NACK_RESET,
      NETCHESSZX_SESSION_EVENT_RESET },
    { NETCHESS_PROTO_DRAW,
      NETCHESSZX_SESSION_EVENT_ACK_DRAW,
      NETCHESSZX_SESSION_EVENT_NACK_DRAW,
      NETCHESSZX_SESSION_EVENT_DRAW },
    { NETCHESS_PROTO_RESIGN,
      NETCHESSZX_SESSION_EVENT_ACK_RESIGN,
      NETCHESSZX_SESSION_EVENT_UNKNOWN,
      NETCHESSZX_SESSION_EVENT_RESIGN }
};

/* Payload tokens with distinct first words, so their order is free. The
   first SESSION_ANY_TAIL_TOKENS take any tail; the rest only whole payloads. */
typedef struct session_payload_token {
    const char *token;
    uint8_t event;
} session_payload_token_t;

#define SESSION_ANY_TAIL_TOKENS 2u
static const session_payload_token_t session_payload_tokens[] = {
    { NETCHESS_PROTO_MOVE_PREFIX, NETCHESSZX_SESSION_EVENT_MOVE },
    { NETCHESS_PROTO_CHAT_PREFIX, NETCHESSZX_SESSION_EVENT_CHAT },
    { NETCHESS_PROTO_CANCEL_RESET, NETCHESSZX_SESSION_EVENT_CANCEL_RESET },
    { NETCHESS_PROTO_CANCEL_DRAW, NETCHESSZX_SESSION_EVENT_CANCEL_DRAW },
    { NETCHESS_PROTO_BYE, NETCHESSZX_SESSION_EVENT_BYE },
    { "BUSY", NETCHESSZX_SESSION_EVENT_HOST_BUSY }
};

static netchesszx_session_event_t session_classify_control(
    const char *text,
    uint8_t mode)
{
    uint8_t i;

    for (i = 0u; i < (uint8_t)(sizeof(session_control_tokens) /
                                sizeof(session_control_tokens[0])); ++i) {
        const session_control_token_t *entry = &session_control_tokens[i];
        const char *tail = netchess_after_prefix(text, entry->token);

        if (tail == 0) {
            continue;
        }
        if (*tail == '\0') {
            if (mode == SESSION_CONTROL_ACK) {
                return (netchesszx_session_event_t)entry->ack_event;
            }
            if (mode == SESSION_CONTROL_NACK) {
                return (netchesszx_session_event_t)entry->nack_event;
            }
            return (netchesszx_session_event_t)entry->payload_event;
        }
        if (*tail == ' ') {
            if (mode == SESSION_CONTROL_NACK &&
                entry->nack_event != NETCHESSZX_SESSION_EVENT_UNKNOWN) {
                return (netchesszx_session_event_t)entry->nack_event;
            }
            if (mode == SESSION_CONTROL_PAYLOAD &&
                entry->payload_event == NETCHESSZX_SESSION_EVENT_GAME_START) {
                return (netchesszx_session_event_t)entry->payload_event;
            }
        }
    }
    if (mode != SESSION_CONTROL_PAYLOAD) {
        /* Match the five-digit ply token accepted by the reply parsers. */
        for (i = 0u; i < 5u && *text >= '0' && *text <= '9'; ++i) {
            ++text;
        }
        if (i != 0u && (*text == '\0' || *text == ' ')) {
            return mode == SESSION_CONTROL_ACK
                ? NETCHESSZX_SESSION_EVENT_ACK_MOVE
                : NETCHESSZX_SESSION_EVENT_NACK_MOVE;
        }
    }
    return NETCHESSZX_SESSION_EVENT_UNKNOWN;
}

/* The resident fastcall wrapper owns the public name on the Spectrum. */
#ifdef NETCHESSZX_SDCC_IY
#define CONTROL_CLASSIFY_PAYLOAD control_classify_payload
static
#else
#define CONTROL_CLASSIFY_PAYLOAD netchesszx_session_classify_game_payload
#endif
netchesszx_session_event_t CONTROL_CLASSIFY_PAYLOAD(const char *payload)
{
    const char *tail;
    uint16_t takeback_ply;
    uint8_t platform;
    uint8_t i;

    for (i = 0u; i < (uint8_t)(sizeof(session_payload_tokens) /
                                sizeof(session_payload_tokens[0])); ++i) {
        tail = netchess_after_prefix(payload, session_payload_tokens[i].token);
        if (tail != 0 && (i < SESSION_ANY_TAIL_TOKENS || *tail == '\0')) {
            return (netchesszx_session_event_t)session_payload_tokens[i].event;
        }
    }
    takeback_ply = netchess_proto_takeback_ply(payload);
    if (takeback_ply != 0u) {
        return payload[0] == 'C' ? NETCHESSZX_SESSION_EVENT_CANCEL_TAKEBACK
                                 : NETCHESSZX_SESSION_EVENT_TAKEBACK;
    }
    if (netchess_proto_parse_mach(payload, &platform)) {
        return (netchesszx_session_event_t)
            (NETCHESSZX_SESSION_EVENT_MACH_BASE | platform);
    }
    if (netchess_proto_name_tail(payload) != 0) {
        return NETCHESSZX_SESSION_EVENT_PEER_NAME;
    }
    tail = netchess_after_prefix(payload, NETCHESS_PROTO_ACK_PREFIX);
    if (tail != 0) {
        return session_classify_control(tail, SESSION_CONTROL_ACK);
    }
    tail = netchess_after_prefix(payload, NETCHESS_PROTO_NACK_PREFIX);
    if (tail != 0) {
        return session_classify_control(tail, SESSION_CONTROL_NACK);
    }
    {
        netchesszx_session_event_t event =
            session_classify_control(payload, SESSION_CONTROL_PAYLOAD);

        if (event != NETCHESSZX_SESSION_EVENT_UNKNOWN) {
            return event;
        }
    }
    if (payload[0] == 'R') {
        if (payload[2] == '\0') {
            switch (payload[1]) {
            case 'Q': return NETCHESSZX_SESSION_EVENT_RESTORE_RQ;
            case 'Y': return NETCHESSZX_SESSION_EVENT_RESTORE_RY;
            case 'N': return NETCHESSZX_SESSION_EVENT_RESTORE_RN;
            case 'A': return NETCHESSZX_SESSION_EVENT_RESTORE_RA;
            default: break;
            }
        } else if (payload[1] == 'S' && payload[2] == '0' &&
            (payload[3] == '0' || payload[3] == '1') &&
            payload[4] == ' ') {
            uint8_t i = 5u;
            while (i < NETCHESSZX_SAVE_RESTORE_FRAME_MAX &&
                payload[i] != '\0') {
                ++i;
            }
            if (i == NETCHESSZX_SAVE_RESTORE_FRAME_MAX &&
                payload[NETCHESSZX_SAVE_RESTORE_FRAME_MAX] == '\0') {
                return NETCHESSZX_SESSION_EVENT_RESTORE_RS;
            }
        }
    }
    return NETCHESSZX_SESSION_EVENT_UNKNOWN;
}

#ifdef NETCHESSZX_FIXED_LOW_RAM
uint8_t control_classify_ovl(volatile uint8_t *ctx) __z88dk_fastcall
{
    uint16_t payload_addr =
        (uint16_t)ctx[SPECTRUM_OVL_CTX_PTR_LO] |
        ((uint16_t)ctx[SPECTRUM_OVL_CTX_PTR_HI] << 8);

#if defined(NETCHESSZX_SDCC_IY) && !defined(NETCHESSZX_HOST_TEST)
    /* Resident classify_event named HELLO here; poll passes
       is_mqtt = netchesszx_transport_is_mqtt(). */
    if (!netchesszx_transport_is_mqtt() &&
        netchess_after_prefix((const char *)payload_addr, "HELLO DIRECT ") != 0) {
        return NETCHESSZX_SESSION_EVENT_DIRECT_HELLO;
    }
#endif
    return (uint8_t)CONTROL_CLASSIFY_PAYLOAD((const char *)payload_addr);
}
#endif
#endif

#ifdef NETCHESSZX_FIXED_LOW_RAM

#ifdef NETCHESSZX_SPECTRANEXT
uint8_t control_format_busy_ovl(volatile uint8_t *ctx) __z88dk_fastcall
{
    const char *ply = (const char *)((uint16_t)ctx[0] |
                                     ((uint16_t)ctx[1] << 8));
    char *out = spectrum_append_text(
        (char *)NETCHESSZX_LOWRAM_OVERLAY_SCRATCH_ADDR,
        NETCHESS_PROTO_NACK_PREFIX);

    out = spectrum_append_text(
        out, ply == 0 ? NETCHESS_PROTO_GAME_START : ply);
    (void)spectrum_append_text(out, " BUSY");
    return 1u;
}
#endif
#endif
