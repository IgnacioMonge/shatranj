#include "spectrum/study/pgn.h"
#include "common/chess/pgn_internal.h"
#include "spectrum/lowram_map.h"

/* The PGN state is the study arena's first field (study.h), at a fixed
   address: absolute field access instead of a pointer from ctx. */
static __at(NETCHESSZX_LOWRAM_MOVE_LOG_ADDR) spectrum_pgn_state_t pgn_state;
#define state_from_ctx(ctx) ((void)(ctx), &pgn_state)

#ifndef PGN_ASM_KERNELS
#if defined(NETCHESSZX_SDCC_IY) && !defined(NETCHESSZX_HOST_TEST)
#define PGN_ASM_KERNELS 1
#else
#define PGN_ASM_KERNELS 0
#endif
#endif
#if PGN_ASM_KERNELS
#include <stddef.h>
typedef char pgn_feed_ovl_asm_contract[
    offsetof(spectrum_pgn_state_t, parser) == 0 &&
    offsetof(spectrum_pgn_state_t, byte) == 171 &&
    offsetof(spectrum_pgn_state_t, status) == 175 &&
    offsetof(netchesszx_pgn_parser_t, tag_active) == 161 ? 1 : -1];

/* Same loop as the C below. HL = ctx: DE carries the input pointer and the
   stack keeps &ctx[7]; the pointer is stored back once, at the end, as in
   C. Status 0 with bytes left continues;
   a tag handoff (tag_active set) ends the batch. */
uint8_t pgn_feed_ovl(uint8_t *ctx) __z88dk_fastcall __naked
{
    (void)ctx;
#asm
    ld de,5
    add hl,de
    ld e,(hl)
    inc hl
    ld d,(hl)
    inc hl
    push hl
    ld a,(hl)
    or a
    ld a,(_pgn_state + 171)
    jr z,pf_feed
pf_take:
    dec (hl)
    ld a,(de)
    inc de
    ld (_pgn_state + 171),a
pf_feed:
    push de
    push af
    inc sp
    ld hl,_pgn_state
    push hl
    call _netchesszx_pgn_lex
    pop af
    inc sp
    pop de
    ld a,l
    ld (_pgn_state + 175),a
    or a
    jr nz,pf_done
    ld a,(_pgn_state + 161)
    or a
    jr nz,pf_done
    pop hl
    push hl
    ld a,(hl)
    or a
    jr nz,pf_take
pf_done:
    pop hl
    dec hl
    ld (hl),d
    dec hl
    ld (hl),e
    ld l,1
    ret
#endasm
}
#else
uint8_t pgn_feed_ovl(uint8_t *ctx) __z88dk_fastcall
{
    spectrum_pgn_state_t *state = state_from_ctx(ctx);
    const uint8_t *input = (const uint8_t *)((uint16_t)ctx[5] | ((uint16_t)ctx[6] << 8));
    do {
        if (ctx[7] != 0u) {
            state->byte = *input++;
            --ctx[7];
        }
        state->status = (int8_t)netchesszx_pgn_lex(&state->parser, state->byte);
    } while (ctx[7] != 0u && state->status == 0 && !state->parser.tag_active);
    ctx[5] = (uint8_t)(uint16_t)input;
    ctx[6] = (uint8_t)((uint16_t)input >> 8);
    return 1u;
}
#endif
