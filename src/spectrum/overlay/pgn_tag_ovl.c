#include "spectrum/study/pgn.h"
#include "common/chess/pgn_internal.h"
#include "spectrum/lowram_map.h"
#include "spectrum/overlay/overlay_api.h"
#include <string.h>
#include "spectrum/study/chat.h"

/* The PGN state is the study arena's first field (study.h), at a fixed
   address: absolute field access instead of a pointer from ctx. */
#ifdef NETCHESSZX_HOST_TEST
#define state_from_ctx(ctx) (&SPECTRUM_STUDY_CONTEXT(ctx)->source.pgn)
#else
static __at(NETCHESSZX_LOWRAM_MOVE_LOG_ADDR) spectrum_pgn_state_t pgn_state;
#define state_from_ctx(ctx) ((void)(ctx), &pgn_state)
#endif

#ifndef PGN_ASM_KERNELS
#if defined(NETCHESSZX_SDCC_IY) && !defined(NETCHESSZX_HOST_TEST)
#define PGN_ASM_KERNELS 1
#else
#define PGN_ASM_KERNELS 0
#endif
#endif
#if PGN_ASM_KERNELS
#include <stddef.h>
typedef char pgn_tag_ovl_asm_contract[
    offsetof(spectrum_pgn_state_t, parser) == 0 &&
    offsetof(spectrum_pgn_state_t, byte) == 171 &&
    offsetof(spectrum_pgn_state_t, status) == 175 &&
    offsetof(netchesszx_pgn_parser_t, tag_active) == 161 ? 1 : -1];

/* Same loop as the C below. HL = ctx: DE carries the input pointer and the
   stack keeps &ctx[7]; the pointer is stored back once, at the end, as in
   C. Status 0 with bytes left continues;
   the tag ending (tag_active clear) ends the batch. */
uint8_t pgn_tag_ovl(uint8_t *ctx) __z88dk_fastcall __naked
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
    call _netchesszx_pgn_tag_feed
    pop af
    inc sp
    pop de
    ld a,l
    ld (_pgn_state + 175),a
    or a
    jr nz,pf_done
    ld a,(_pgn_state + 161)
    or a
    jr z,pf_done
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
#elif !defined(NETCHESSZX_HOST_TEST) /* host tests feed tags themselves */
uint8_t pgn_tag_ovl(uint8_t *ctx) __z88dk_fastcall
{
    spectrum_pgn_state_t *state = state_from_ctx(ctx);
    const uint8_t *input = (const uint8_t *)((uint16_t)ctx[5] | ((uint16_t)ctx[6] << 8));
    do {
        if (ctx[7] != 0u) {
            state->byte = *input++;
            --ctx[7];
        }
        state->status = (int8_t)netchesszx_pgn_tag_feed(&state->parser, state->byte);
    } while (ctx[7] != 0u && state->status == 0 && state->parser.tag_active);
    ctx[5] = (uint8_t)(uint16_t)input;
    ctx[6] = (uint8_t)((uint16_t)input >> 8);
    return 1u;
}
#endif

uint8_t pgn_init_ovl(uint8_t *ctx) __z88dk_fastcall
{
    spectrum_pgn_state_t *state = state_from_ctx(ctx);
    netchesszx_pgn_init(&state->parser);
    state->status = NETCHESSZX_PGN_NONE;
    return 1u;
}

/* INFO's result comes from the parser, which ui.info does not reach. */
typedef char info_result_kept[
    offsetof(spectrum_study_t, source.pgn.parser.result) >=
    offsetof(spectrum_study_t, source.ui.info) + sizeof(spectrum_study_info_t)
    ? 1 : -1];

/* Header names are fixed width, even when STJ2 stores ten non-NUL bytes. */
static char *chat_add(char *p, const char *text)
{
    while (*text && p != chat_text + STUDY_PANEL_WIDTH) {
        *p++ = *text++;
    }
    *p = '\0';
    return p;
}

static void info_label(const char *name)
{
    char *p = chat_text;
    uint8_t n = STUDY_INFO_NAME;

    if (*name) {
        do {
            *p++ = *name ? *name++ : ' ';
        } while (--n);
        *p = '\0';
        spectrum_render_ikkle_abs_at(chat_state->line);
    }
}

/* The immutable names and Event/Round paint once; RESTORE's cold INFO
   entry paints the date/result and compact move/time metrics next. */
static void info_paint(void)
{
    spectrum_study_t *w = SPECTRUM_STUDY_CONTEXT(0);
    study_chat_t *s = chat_state;
    const spectrum_study_info_t *info = &w->source.ui.info;
    const char *names = w->kind ? info->name[0] : (const char *)w->source.stj.info;
    char *p;

    s->line[0] = (char)STUDY_HEADER_Y;
    s->line[1] = (char)NETCHESSZX_MOVES_HEADER_WHITE_TEXT_COL;
    s->line[2] = (char)NETCHESSZX_ATTR_STATUS;
    info_label(names);
    s->line[1] = (char)NETCHESSZX_MOVES_HEADER_BLACK_TEXT_COL;
    info_label(names + STUDY_INFO_NAME);
    s->line[1] = (char)STUDY_PANEL_COL;
    s->line[2] = (char)NETCHESSZX_ATTR_TEXT;
    s->row = 0u;
    if (!w->kind || (!info->event[0] && !info->round[0])) {
        return;
    }
    p = chat_add(chat_text, info->event);
    if (info->round[0]) {
        chat_add(chat_add(p, &", ROUND "[p == chat_text ? 2u : 0u]),
                 info->round);
    }
    chat_row();
}

/* During review steps (owner STUDY_PGN), FRESH INFO paints names/Event
   here and returns to the coordinator for the cold metrics entry. */
uint8_t pgn_finish_ovl(uint8_t *ctx) __z88dk_fastcall
{
    spectrum_study_t *w = SPECTRUM_STUDY_CONTEXT(ctx);
    spectrum_pgn_state_t *state = state_from_ctx(ctx);

    if (w->owner == STUDY_PGN) {
        w->chat &= (uint8_t)~STUDY_CHAT_FRESH;
        info_paint();
        w->request = STUDY_INFO;
        return 1u;
    }
    state->status = (int8_t)netchesszx_pgn_finish(&state->parser);
    return 1u;
}
