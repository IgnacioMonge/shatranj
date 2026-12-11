#include "spectrum/overlay/overlay_api.h"
#include "spectrum/study/study.h"
#include "spectrum/study/panel_move.h"
#include <string.h>
#if STUDY_ASM_KERNELS
#define STUDY_CHAT_ROW_CUSTOM
#endif
#include "spectrum/study/chat.h"
/* chat_paint is hand-written Z80 on Classic and Next, with chat_scan and
   study_chat_clear folded in; -DPGN_CHAT_PAINT_ASM=0 builds the C below. */
#ifndef PGN_CHAT_PAINT_ASM
#if defined(NETCHESSZX_SDCC_IY) && !defined(NETCHESSZX_HOST_TEST) && \
    !defined(NETCHESSZX_SPECTRANEXT) && STUDY_ASM_KERNELS
#define PGN_CHAT_PAINT_ASM 1
#else
#define PGN_CHAT_PAINT_ASM 0
#endif
#endif
#if PGN_CHAT_PAINT_ASM && !STUDY_ASM_KERNELS
#error "PGN_CHAT_PAINT_ASM needs STUDY_ASM_KERNELS"
#endif

/* The PGN state is the study arena's first field (study.h), at a fixed
   address: absolute field access instead of a pointer from ctx. */
static const char san_pieces[] = "PNBRQK";

#ifdef NETCHESSZX_HOST_TEST
void study_chat_clear(uint8_t y);
#else
typedef char chat_clear_contract[NETCHESSZX_INFO_NOTICE_ROW * 8u == 168u ? 1 : -1];
#if !PGN_CHAT_PAINT_ASM
/* L = first scanline: blanks the panel's pixels down to the notice row.
   Attributes stay; each note row sets its own. */
static void study_chat_clear(uint8_t y) __z88dk_fastcall __naked
{
    (void)y;
#asm
    EXTERN clear_right_pixel_band_abs
    ld a,168
    sub l
    ld b,a
    ld a,l
    jp clear_right_pixel_band_abs
#endasm
}
#endif
#endif

/* Adds one note character, a space for any blank, wrapping at the row's
   last space (else cutting the word), using every panel column. */
#if STUDY_ASM_KERNELS
typedef char chat_put_layout[
    STUDY_PANEL_WIDTH == 27u &&
    STUDY_CHAT_Y(0) == 110u &&
    NETCHESSZX_INFO_TIGHT_LINE_STEP == 6u &&
    NETCHESSZX_CHAT_ROWS == 9u &&
    offsetof(study_chat_t, row) == 15u &&
    offsetof(study_chat_t, pos) == 16u &&
    offsetof(study_chat_t, brk) == 17u &&
    offsetof(study_chat_t, command) == 18u &&
    offsetof(study_chat_t, stop) == 19u &&
    offsetof(study_chat_t, line) == 20u ? 1 : -1];
__at(NETCHESSZX_LOWRAM_MOVE_LOG_ADDR + offsetof(spectrum_study_t, kind))
uint8_t chat_scan_kind;
__at(NETCHESSZX_LOWRAM_MOVE_LOG_ADDR + offsetof(spectrum_study_t, io) +
     offsetof(study_chat_t, row)) uint8_t chat_put_row;
__at(NETCHESSZX_LOWRAM_MOVE_LOG_ADDR + offsetof(spectrum_study_t, io) +
     offsetof(study_chat_t, pos)) uint8_t chat_put_pos;
__at(NETCHESSZX_LOWRAM_MOVE_LOG_ADDR + offsetof(spectrum_study_t, io) +
     offsetof(study_chat_t, brk)) uint8_t chat_put_brk;
__at(NETCHESSZX_LOWRAM_MOVE_LOG_ADDR + offsetof(spectrum_study_t, io) +
     offsetof(study_chat_t, command)) uint8_t chat_put_command;
__at(NETCHESSZX_LOWRAM_MOVE_LOG_ADDR + offsetof(spectrum_study_t, io) +
     offsetof(study_chat_t, stop)) uint8_t chat_put_stop;
__at(NETCHESSZX_LOWRAM_MOVE_LOG_ADDR + offsetof(spectrum_study_t, io) +
     offsetof(study_chat_t, line)) char chat_put_line[3u + STUDY_PANEL_WIDTH + 1u];

static void chat_row(void) __naked
{
#asm
    ld hl,_chat_put_row
    ld a,(hl)
    inc (hl)
    add a,a
    ld b,a
    add a,a
    add a,b
    add a,110
    ld hl,_chat_put_line
    ld (hl),a
    jp _spectrum_render_ikkle_abs_at
#endasm
}

static void chat_put(char c) __z88dk_fastcall __naked
{
    (void)c;
#asm
    ld e,l
    ld a,(_chat_put_pos)
    ld c,a
    ld a,e
    cp 32
    jr nz,cp_not_space
    ld hl,_chat_put_line + 2
    ld b,0
    add hl,bc
    ld a,(hl)
    cp 32
    ret z
    ld a,c
    ld (_chat_put_brk),a
    cp 27
    ret z
    jr cp_store
cp_not_space:
    ld a,c
    cp 27
    jr nz,cp_store
    push de
    ld a,(_chat_put_brk)
    ld hl,_chat_put_line + 3
    ld e,a
    ld d,0
    add hl,de
    ld (hl),d
    call _chat_row
    ld a,(_chat_put_brk)
    ld c,a
    ld a,26
    sub c
    ld e,0
    jr c,cp_wrap_done
    jr z,cp_wrap_done
    ld b,0
    ld hl,_chat_put_line + 4
    add hl,bc
    ld c,a
    ld de,_chat_put_line + 3
    push af
    ldir
    pop af
    ld e,a
cp_wrap_done:
    ld a,27
    ld (_chat_put_brk),a
    ld c,e
    pop de
cp_store:
    ld hl,_chat_put_line + 3
    ld b,0
    add hl,bc
    ld (hl),e
    inc c
    ld a,c
    ld (_chat_put_pos),a
    ret
#endasm
}

#if !PGN_CHAT_PAINT_ASM
/* Scans left bytes at src through chat_put; returns 1 on end-of-comment, 2
   when CHAT is full, else 0. */
static uint8_t chat_scan(const uint8_t *src, uint16_t left) __z88dk_callee __naked
{
    (void)src;
    (void)left;
#asm
    pop hl
    pop de
    pop bc
    push hl
    ld a,c
    or a
    ld l,a
    ret z
    ld b,a
cs_loop:
    ld a,(de)
    inc de
    ld c,a
    ld a,(_chat_scan_kind)
    or a
    jr nz,cs_pgn
    ld a,c
    and 0x7f
    jr cs_emit_check
cs_pgn:
    ld a,(_chat_put_stop)
    cp c
    jr z,cs_ret_end
    cp 10
    jr nz,cs_not_cr
    ld a,c
    cp 13
    jr z,cs_ret_end
cs_not_cr:
    ld hl,_chat_put_command
    ld a,(hl)
    or a
    jr z,cs_not_cmd
    ld a,c
    cp 0x5d
    jr nz,cs_next
    ld (hl),0
    jr cs_next
cs_not_cmd:
    ld a,c
    cp 0x5b
    jr nz,cs_emit_check
    ld (hl),1
    jr cs_next
cs_emit_check:
    cp 127
    jr nc,cs_next
    cp 33
    jr nc,cs_call_put
    ld a,(_chat_put_pos)
    or a
    jr z,cs_next
    ld a,32
cs_call_put:
    push bc
    push de
    ld l,a
    call _chat_put
    pop de
    pop bc
    ld a,(_chat_put_row)
    cp 9
    jr z,cs_ret_done
cs_next:
    djnz cs_loop
    ld l,0
    ret
cs_ret_end:
    ld l,1
    ret
cs_ret_done:
    ld l,2
    ret
#endasm
}
#endif
#else
static void chat_put(char c) __z88dk_fastcall
{
    study_chat_t *s = chat_state;
    char *text = chat_text;
    uint8_t brk;

    if (c == ' ') {
        if (text[s->pos - 1u] == ' ') {
            return;
        }
        s->brk = s->pos;
        if (s->pos == STUDY_PANEL_WIDTH) {
            return;
        }
    } else if (s->pos == STUDY_PANEL_WIDTH) {
        brk = s->brk;
        text[brk] = '\0';
        chat_row();
        s->pos = 0u;
        while (++brk < STUDY_PANEL_WIDTH) {
            text[s->pos++] = text[brk];
        }
        s->brk = STUDY_PANEL_WIDTH;
    }
    text[s->pos++] = c;
}
#endif

#if STUDY_ASM_KERNELS
__at(NETCHESSZX_LOWRAM_MOVE_LOG_ADDR + offsetof(spectrum_study_t, io_len))
uint8_t chat_read_count;
__at(NETCHESSZX_LOWRAM_MOVE_LOG_ADDR + offsetof(spectrum_study_t, io_op))
uint8_t chat_read_op;
__at(NETCHESSZX_LOWRAM_MOVE_LOG_ADDR + offsetof(spectrum_study_t, source_offset))
uint32_t chat_source_end;
__at(NETCHESSZX_LOWRAM_MOVE_LOG_ADDR + offsetof(spectrum_study_t, io_offset))
uint32_t chat_read_offset;

/* A short note chunk must reach the validated source's physical EOF. */
static uint8_t chat_read_valid(void) __naked
{
#asm
    ld l,1
    ld a,(_chat_read_op)
    or a
    ret nz
    ld a,(_chat_read_count)
    cp 64
    ret nc
    ld hl,(_chat_source_end)
    ld de,(_chat_read_offset)
    or a
    sbc hl,de
    push hl
    ld hl,(_chat_source_end + 2)
    ld de,(_chat_read_offset + 2)
    sbc hl,de
    pop de
    ld a,h
    or l
    or d
    ld l,0
    ret nz
    ld a,(_chat_read_count)
    cp e
    ret nz
    inc l
    ret
#endasm
}
#else
static uint8_t chat_read_valid(void)
{
    spectrum_study_t *w = SPECTRUM_STUDY_CONTEXT(0);
    return (uint8_t)(w->io_op != STUDY_READ_SOURCE ||
        w->io_len == sizeof(w->input) ||
        w->io_offset + w->io_len == w->source_offset);
}
#endif

/* After REVIEW_IO's PAINT_CHAT (owner STUDY_PGN): FRESH INFO first, in
   PGN_TAG, then the cursor's white note below its COMMENT/move label, in the
   panel's notation, from the PGN bytes in input up to the comment's end,
   PGN [...] commands and non-ASCII bytes dropped; STJ2 notes are length-
   bounded literal ASCII. Both stop at CHAT's last row.
   REVIEW_IO reads the next 64 bytes while the note goes on. */
#if PGN_CHAT_PAINT_ASM
/* Fields ahead of ram_bytes keep these offsets on every target (study.h);
   note_row, after it, is reached through its own symbol. */
__at(NETCHESSZX_LOWRAM_MOVE_LOG_ADDR + offsetof(spectrum_study_t, note_row))
uint8_t chat_note_row;
typedef char chat_paint_layout[
    offsetof(spectrum_study_t, io_offset) == 180u &&
    sizeof(((spectrum_study_t *)0)->io_offset) == 4u &&
    offsetof(spectrum_study_t, cursor) == 196u &&
    offsetof(spectrum_study_t, request) == 198u &&
    offsetof(spectrum_study_t, owner) == 199u &&
    offsetof(spectrum_study_t, result) == 202u &&
    offsetof(spectrum_study_t, io_op) == 204u &&
    offsetof(spectrum_study_t, io_len) == 205u &&
    offsetof(spectrum_study_t, kind) == 208u &&
    offsetof(spectrum_study_t, pgn_op) == 209u &&
    offsetof(spectrum_study_t, san_mode) == 215u &&
    offsetof(spectrum_study_t, io) == 267u &&
    offsetof(spectrum_study_t, input) == 347u &&
    sizeof(((spectrum_study_t *)0)->input) == 64u &&
    offsetof(spectrum_study_t, chat) == 439u &&
    offsetof(study_chat_t, entry) == 0u && STUDY_NOTE_PLY + 1u == 3u &&
    STUDY_CHAT_FRESH == 4u && STUDY_CHAT_SHOWN == 8u &&
    STUDY_CHAT_WRAP == 16u && SPECTRUM_PGN_FINISH == 2u &&
    STUDY_PGN == 12 && STUDY_IO == 3 && STUDY_UI == 1 &&
    STUDY_READ_SOURCE == 0 && STUDY_PANEL_COL == 37u &&
    STUDY_NOTE_ATTR == 7u && STUDY_CHAT_Y(1) == 116u &&
    NETCHESSZX_INFO_NOTICE_ROW * 8u == 168u &&
    '\n' == 10 && '\r' == 13 && '}' == 0x7d && '[' == 0x5b &&
    ']' == 0x5d && '~' + 1 == 127 && ' ' == 32 ? 1 : -1];

/* chat_paint below in Z80, with chat_scan and study_chat_clear folded in.
   Stack words: src, then got (high) and left (low); chat_scan's loop keeps
   only the latter. got stays cached across the callees as in the C; kind,
   chat, stop and pos are read again from the arena. */
static uint8_t chat_paint(void) __naked
{
#asm
    EXTERN clear_right_pixel_band_abs
    ld a,(_spectrum_study_ws + 202)
    or a
    jr z,pp_bad
    call _chat_read_valid
    dec l
    jr nz,pp_bad
    ld hl,_spectrum_study_ws + 439
    bit 2,(hl)
    jr z,pp_go
    ld a,2
    ld (_spectrum_study_ws + 209),a
    ld a,12
    ld (_spectrum_study_ws + 198),a
    ld l,1
    ret
pp_go:
    ld a,(_chat_read_count)
    ld b,a
    ld c,a
    ld hl,_spectrum_study_ws + 347
    ld a,(_chat_scan_kind)
    or a
    jr nz,pp_header
    or b
    jr z,pp_header
    ld c,(hl)
    inc hl
    ld a,(hl)
    inc hl
    cp 0x81
    jr nz,pp_bad
    ld a,c
    cp 33
    jr nc,pp_bad
    inc a
    and 0xfe
    inc a
    cp b
    jr c,pp_header
pp_bad:
    xor a
    ld (_spectrum_study_ws + 202),a
    jp pp_done
pp_header:
    push bc
    push hl
    ld hl,_spectrum_study_ws + 439
    bit 4,(hl)
    jp nz,pp_scan
    ld a,(_chat_note_row)
    ld (_chat_put_row),a
    bit 3,(hl)
    jr z,pp_shown
    ld c,a
    add a,a
    add a,c
    add a,a
    add a,110
    ld c,a
    ld a,168
    sub c
    ld b,a
    ld a,c
    call clear_right_pixel_band_abs
pp_shown:
    ld hl,3
    add hl,sp
    ld a,(hl)
    or a
    ld hl,_spectrum_study_ws + 439
    res 3,(hl)
    jp z,pp_drop
    ld a,(hl)
    or 0x18
    ld (hl),a
    ld hl,_chat_put_brk
    ld (hl),27
    inc hl
    ld (hl),0
    inc hl
    ld a,(_spectrum_study_ws + 267 + 3)
    rlca
    ld a,10
    jr c,pp_stop
    ld a,0x7d
pp_stop:
    ld (hl),a
    inc hl
    inc hl
    ld (hl),37
    inc hl
    ld (hl),7
    inc hl
    ld b,27
    xor a
pp_zero:
    ld (hl),a
    inc hl
    djnz pp_zero
    ld hl,pp_comment
    push hl
    ld hl,_chat_put_line + 3
    push hl
    call _spectrum_append_text
    ld hl,(_spectrum_study_ws + 196)
    ld a,h
    or l
    jr z,pp_row
    ld a,32
    ld (_chat_put_line + 10),a
    ld a,(_spectrum_study_ws + 215)
    push af
    inc sp
    ld de,pp_dots + 2
    bit 0,l
    jr nz,pp_odd
    ld de,pp_dots
pp_odd:
    inc hl
    srl h
    rr l
    push de
    push hl
    ld hl,_chat_put_line + 11
    push hl
    call _spectrum_append_u16
    push hl
    call _spectrum_append_text
    ld de,_spectrum_study_ws + 267
    push de
    push hl
    call _panel_move
    pop af
    pop af
    inc sp
pp_row:
    call _chat_row
    xor a
    ld (_chat_put_pos),a
pp_scan:
    pop de
    pop bc
    push bc
    ld a,c
    or a
    jr z,pp_scanned
    ld b,a
pp_loop:
    ld a,(de)
    inc de
    ld c,a
    ld a,(_chat_scan_kind)
    or a
    jr nz,pp_pgn
    ld a,c
    and 0x7f
    jr pp_emit
pp_pgn:
    ld a,(_chat_put_stop)
    cp c
    jr z,pp_end_pop
    cp 10
    jr nz,pp_not_cr
    ld a,c
    cp 13
    jr z,pp_end_pop
pp_not_cr:
    ld hl,_chat_put_command
    ld a,(hl)
    or a
    jr z,pp_not_cmd
    ld a,c
    cp 0x5d
    jr nz,pp_next
    ld (hl),0
    jr pp_next
pp_not_cmd:
    ld a,c
    cp 0x5b
    jr nz,pp_emit
    ld (hl),1
    jr pp_next
pp_emit:
    cp 127
    jr nc,pp_next
    cp 33
    jr nc,pp_put
    ld a,(_chat_put_pos)
    or a
    jr z,pp_next
    ld a,32
pp_put:
    push bc
    push de
    ld l,a
    call _chat_put
    pop de
    pop bc
    ld a,(_chat_put_row)
    cp 9
    jr z,pp_full_pop
pp_next:
    djnz pp_loop
pp_scanned:
    pop bc
    ld a,(_chat_scan_kind)
    or a
    jr z,pp_end
    ld a,b
    cp 64
    jr nz,pp_result
    ld hl,_chat_read_offset
    ld a,(hl)
    add a,64
    ld (hl),a
    jr nc,pp_more
    ld b,3
pp_carry:
    inc hl
    inc (hl)
    jr nz,pp_more
    djnz pp_carry
pp_more:
    xor a
    ld (_chat_read_op),a
    ld a,3
    ld (_spectrum_study_ws + 198),a
    ld l,1
    ret
pp_result:
    ld a,(_chat_put_stop)
    sub 10
    sub 1
    sbc a,a
    and 1
    ld (_spectrum_study_ws + 202),a
    jr pp_end
pp_end_pop:
    pop bc
pp_end:
    ld hl,(_chat_put_pos)
    ld h,0
    ld de,_chat_put_line + 3
    add hl,de
    ld (hl),0
    call _chat_row
    jr pp_done
pp_drop:
    pop af
pp_full_pop:
    pop af
pp_done:
    ld hl,_spectrum_study_ws + 439
    res 4,(hl)
    ld a,1
    ld (_spectrum_study_ws + 199),a
    ld (_spectrum_study_ws + 198),a
    ld l,a
    ret
pp_comment:
    defm "COMMENT"
    defb 0
pp_dots:
    defm "... "
    defb 0
#endasm
}
#else
static uint8_t chat_paint(void)
{
    spectrum_study_t *w = SPECTRUM_STUDY_CONTEXT(0);
    study_chat_t *s = chat_state;
    const uint8_t *src = w->input;
    uint8_t got = w->io_len;
    uint8_t left = got;
    uint8_t c;

    if (!w->result || !chat_read_valid()) {
        w->result = 0u;
        goto done;
    }
    if (w->chat & STUDY_CHAT_FRESH) {
        w->pgn_op = SPECTRUM_PGN_FINISH;
        w->request = STUDY_PGN;
        return 1u;
    }
    if (!w->kind && got) {
        left = src[0];
        if (src[1] != 0x81u || left > 32u ||
            got < (uint8_t)(2u + ((left + 1u) & 0xfeu))) {
            w->result = 0u;
            goto done;
        }
        src += 2;
    }
    if (!(w->chat & STUDY_CHAT_WRAP)) {
        /* Start below INFO's painted rows (4 or 5 in note_row), else at 0. */
        s->row = w->note_row;
        if (w->chat & STUDY_CHAT_SHOWN) {
            study_chat_clear(STUDY_CHAT_Y(s->row));
        }
        w->chat &= (uint8_t)~STUDY_CHAT_SHOWN;
        if (!got) {
            goto done;
        }
        w->chat |= STUDY_CHAT_WRAP | STUDY_CHAT_SHOWN;
        s->line[1] = (char)STUDY_PANEL_COL;
        s->line[2] = (char)STUDY_NOTE_ATTR;
        s->brk = STUDY_PANEL_WIDTH;
        s->command = 0u;
        s->stop = (uint8_t)(s->entry[STUDY_NOTE_PLY + 1u] & 0x80u ? '\n' : '}');
        memset(chat_text, 0, STUDY_PANEL_WIDTH); /* panel_move ends no row */
        spectrum_append_text(chat_text, "COMMENT");
        if (w->cursor) {
            chat_text[7] = ' ';
            panel_move(spectrum_append_text(
                spectrum_append_u16(chat_text + 8,
                                    (uint16_t)((w->cursor + 1u) >> 1)),
                (w->cursor & 1u) ? ". " : "... "), s->entry, w->san_mode);
        }
        chat_row();
        s->pos = 0u;
    }
#if STUDY_ASM_KERNELS
    c = chat_scan(src, left);
    if (c == 1u) {
        goto end;
    }
    if (c == 2u) {
        goto done;
    }
#else
    while (left--) {
        c = *src++;
        if (!w->kind) {
            c &= 0x7fu; /* STJ2 ASCII: the high byte also carries bit 15. */
        } else {
            if (c == s->stop || (s->stop == '\n' && c == '\r')) {
                goto end;
            }
            if (s->command) {
                s->command = (uint8_t)(c != ']');
                continue;
            }
            if (c == '[') {
                s->command = 1u;
                continue;
            }
        }
        if (c <= '~' && (s->pos || c > ' ')) {
            /* Blanks count once each, none at a note row's start. */
            chat_put(c <= ' ' ? ' ' : (char)c);
            if (s->row == NETCHESSZX_CHAT_ROWS) {
                goto done;
            }
        }
    }
#endif
    if (w->kind) {
        if (got == sizeof(w->input)) {
            w->io_offset += sizeof(w->input);
            w->io_op = STUDY_READ_SOURCE;
            w->request = STUDY_IO;
            return 1u;
        }
        w->result = (uint8_t)(s->stop == '\n'); /* Line comments end at EOF. */
    }
end:
    chat_text[s->pos] = '\0';
    chat_row();
done:
    /* STUDY's phase 11, as after a panel repaint. */
    w->chat &= (uint8_t)~STUDY_CHAT_WRAP;
    w->owner = STUDY_UI;
    w->request = STUDY_UI;
    return 1u;
}
#endif

uint8_t pgn_parse_san_ovl(uint8_t *ctx) __z88dk_fastcall
{
    spectrum_study_t *w = SPECTRUM_STUDY_CONTEXT(ctx);
    spectrum_pgn_state_t *state = &w->source.pgn;
    const netchesszx_pgn_san_t *san = &state->san;
    netchesszx_action_t *req = &state->action;
    uint8_t side = (uint8_t)w->depth & 1u;

    if (w->owner == STUDY_PGN) {
        return chat_paint();
    }
    state->status = (int8_t)netchesszx_pgn_parse_san(state->parser.text, &state->san);
    w->request = STUDY_SOURCE;
    if (state->status < 0) {
        return 1u;
    }
    req->from = (uint8_t)((san->from_file & 0x0fu) |
        (san->from_rank == NETCHESSZX_PGN_ANY ? 0xf0u :
         (uint8_t)((7u - san->from_rank) << 4)));
    req->to = san->to;
    if (san->castle) {
        req->from = side ? 0x04u : 0x74u;
        req->to = (uint8_t)((side ? 0u : 56u) +
                            (san->castle == 1u ? 6u : 2u));
    }
    req->promo = (char)((strchr(san_pieces, san->piece) - san_pieces + 1) |
                        (san->capture << 7));
    w->phase = 23u;
    w->request = STUDY_RESOLVE;
    return 1u;
}
