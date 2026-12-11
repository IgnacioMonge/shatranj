#include "common/protocol/game_protocol.h"
#include "common/protocol/game_protocol_internal.h"
#include "common/protocol/mqtt_session_protocol.h"

uint16_t netchess_proto_takeback_ply(const char *rx) NETCHESSZX_FASTCALL
{
    const char *tail;
    uint16_t ply;

    if (rx == 0) {
        return 0u;
    }
    tail = netchess_after_prefix(rx, *rx == 'C'
        ? NETCHESS_PROTO_CANCEL_TAKEBACK_PREFIX : NETCHESS_PROTO_TAKEBACK_PREFIX);
    if (tail != 0) {
        tail = netchess_mqtt_session_parse_u16_token(tail, &ply);
        if (tail != 0 && *tail == '\0') {
            return ply;
        }
    }
    return 0u;
}

#ifndef PROTO_EXTRA_PARSE_ASM
#if defined(NETCHESSZX_SDCC_IY) && !defined(NETCHESSZX_HOST_TEST) && \
    !defined(NETCHESSZX_SPECTRANEXT)
#define PROTO_EXTRA_PARSE_ASM 1
#else
#define PROTO_EXTRA_PARSE_ASM 0
#endif
#endif

#if PROTO_EXTRA_PARSE_ASM
/* The Z80 below takes the SDCC stack frame: 2-byte pointers, 1-byte caps,
   arguments from SP + 2. Vector: tests/tools/test_c2asm_proto_parse_res.py. */
typedef char proto_extra_parse_asm_check[
    sizeof(const char *) == 2u && sizeof(uint8_t) == 1u && ' ' == 0x20 ? 1 : -1];

uint8_t netchess_proto_parse_ply_tail(const char *p,
                                      char *ply,
                                      uint8_t ply_cap,
                                      char *tail,
                                      uint8_t tail_cap) __naked
{
    (void)p;
    (void)ply;
    (void)ply_cap;
    (void)tail;
    (void)tail_cap;
#asm
    ; SP+2 p, +4 ply, +6 ply_cap, +7 tail, +9 tail_cap. As the C, the
    ; digit copy advances p in its own argument slot.
    pop bc
    pop hl
    push hl
    push bc
    ld a,h
    or l
    ret z
    ld hl,6
    add hl,sp
    ld a,(hl)
    dec hl
    ld d,(hl)
    dec hl
    ld e,(hl)
    dec hl
    dec hl
    push hl
    push af
    inc sp
    push de
    push hl
    call _netchess_proto_copy_digits
    pop af
    pop af
    inc sp
    ld a,l
    or a
    pop de
    ret z
    ex de,hl
    ld e,(hl)
    inc hl
    ld d,(hl)
    inc hl
    inc hl
    inc hl
    inc hl
    ld c,(hl)
    inc hl
    ld b,(hl)
    inc hl
    ld h,(hl)
    ld a,(de)
    or a
    jr nz,pt_more
    or h
    jr z,pt_ret1
    xor a
    ld (bc),a
pt_ret1:
    ld l,1
    ret
pt_more:
    cp 0x20
    ld l,0
    ret nz
    inc de
    ld a,h
    push af
    inc sp
    push bc
    push de
    call _netchess_proto_copy_rest
    pop af
    pop af
    inc sp
    jr pt_ret1
#endasm
}
#else
uint8_t netchess_proto_parse_ply_tail(const char *p,
                                      char *ply,
                                      uint8_t ply_cap,
                                      char *tail,
                                      uint8_t tail_cap)
{
    if (p == 0 || netchess_proto_copy_digits(&p, ply, ply_cap) == 0u) {
        return 0u;
    }
    if (*p == '\0') {
        if (tail_cap != 0u) {
            tail[0] = '\0';
        }
        return 1u;
    }
    if (*p != ' ') {
        return 0u;
    }
    netchess_proto_copy_rest(p + 1u, tail, tail_cap);
    return 1u;
}
#endif

#ifndef NETCHESSZX_SDCC_IY
uint8_t netchess_proto_is_ack(const char *rx) NETCHESSZX_FASTCALL
{
    return (uint8_t)(netchess_after_prefix(rx, NETCHESS_PROTO_ACK_PREFIX) != 0);
}

uint8_t netchess_proto_is_nack(const char *rx) NETCHESSZX_FASTCALL
{
    return (uint8_t)(netchess_after_prefix(rx, NETCHESS_PROTO_NACK_PREFIX) != 0);
}
#endif

/* The Spectrum calls netchess_proto_parse_ply_tail() directly. */
#ifndef NETCHESSZX_SDCC_IY
uint8_t netchess_proto_parse_ack(const char *rx,
                                 char *ply,
                                 uint8_t ply_cap,
                                 char *notation,
                                 uint8_t notation_cap)
{
    return netchess_proto_parse_ply_tail(
        netchess_after_prefix(rx, NETCHESS_PROTO_ACK_PREFIX),
        ply, ply_cap, notation, notation_cap);
}

uint8_t netchess_proto_parse_nack(const char *rx,
                                  char *ply,
                                  uint8_t ply_cap,
                                  char *reason,
                                  uint8_t reason_cap)
{
    return netchess_proto_parse_ply_tail(
        netchess_after_prefix(rx, NETCHESS_PROTO_NACK_PREFIX),
        ply, ply_cap, reason, reason_cap);
}
#endif

#ifndef NETCHESSZX_SDCC_IY
uint8_t netchess_proto_parse_game_start(const char *rx,
                                        char *detail,
                                        uint8_t detail_cap)
{
    if (netchess_after_prefix(rx, NETCHESS_PROTO_GAME_START) == 0) {
        return 0u;
    }
    if (rx[10u] == '\0') {
        if (detail_cap != 0u) {
            detail[0] = '\0';
        }
        return 1u;
    }
    if (rx[10u] != ' ') {
        return 0u;
    }
    netchess_proto_copy_rest(rx + 11u, detail, detail_cap);
    return 1u;
}
#endif

#ifndef NETCHESSZX_SDCC_IY
uint8_t netchess_proto_is_reset(const char *rx) NETCHESSZX_FASTCALL
{
    const char *p = netchess_after_prefix(rx, NETCHESS_PROTO_RESET);
    return (uint8_t)(p != 0 && *p == '\0');
}

uint8_t netchess_proto_is_bye(const char *rx) NETCHESSZX_FASTCALL
{
    const char *p = netchess_after_prefix(rx, NETCHESS_PROTO_BYE);
    return (uint8_t)(p != 0 && *p == '\0');
}
#endif
