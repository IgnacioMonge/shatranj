#include "spectrum/overlay/overlay_api.h"
#include "spectrum/study/study.h"
#include "spectrum/study/panel.h"
#include "spectrum/ui/presentation.h"
#include "spectrum/config/session.h"
#include "spectrum/session/timing.h"
#include "common/savegame/journal.h"
#include <string.h>
#ifdef NETCHESSZX_NEXT
#include "spectrum/study/panel_move.h"
#endif

void spectrum_render_ikkle_abs_at(const char *spec) __z88dk_fastcall;

/* study_step_ovl below, with its key wait, marker and failure helpers, runs
   in ASM wherever the kernels do; a test may predefine 0 for its C. */
#ifndef STUDY_STEP_ASM
#define STUDY_STEP_ASM STUDY_ASM_KERNELS
#endif

#if STUDY_ASM_KERNELS
/* taboption enters a callback with JP (HL), so each callback is one NOP of
   this slide and HL - study_file indexes its key in the table below. */
void study_notat(void);
void study_flip(void);
void study_board(void);
void study_asset(void);
#ifdef NETCHESSZX_BOARD_3D
void study_view(void);
#endif
void study_play(void);
void study_goto(void);
void study_help(void);
void study_exit(void);
typedef char study_menu_keys_contract[
    offsetof(spectrum_study_t, key) == 203 &&
    SPECTRUM_GUI_KEY_MENU_FILE == 0x91 && STUDY_KEY_NOTAT == 0x97 &&
    SPECTRUM_GUI_KEY_MENU_FLIP == 0x8b && SPECTRUM_GUI_KEY_MENU_THEME == 0x8f &&
    SPECTRUM_GUI_KEY_MENU_ASSET == 0x95 && STUDY_KEY_VIEW == 0x98 &&
    STUDY_KEY_PLAY == 0x99 && STUDY_KEY_GOTO == 0x9a &&
    STUDY_KEY_HELP == 0x9b ? 1 : -1];

static void study_file(void) __naked
{
#asm
    PUBLIC _study_notat
    PUBLIC _study_flip
    PUBLIC _study_board
    PUBLIC _study_asset
#ifdef NETCHESSZX_BOARD_3D
    PUBLIC _study_view
#endif
    PUBLIC _study_play
    PUBLIC _study_goto
    PUBLIC _study_help
    PUBLIC _study_exit
    nop
_study_notat:
    nop
_study_flip:
    nop
_study_board:
    nop
_study_asset:
    nop
#ifdef NETCHESSZX_BOARD_3D
_study_view:
    nop
#endif
_study_play:
    nop
_study_goto:
    nop
_study_help:
    nop
_study_exit:
    ld de,study_menu_keys - _study_file
    add hl,de
    ld a,(hl)
    ld (_spectrum_study_ws + 203),a
    ret
study_menu_keys:
    DEFB 0x91, 0x97, 0x8b, 0x8f, 0x95
#ifdef NETCHESSZX_BOARD_3D
    DEFB 0x98
#endif
    DEFB 0x99, 0x9a, 0x9b, 0x8a
#endasm
}
#else
static void study_file(void) { SPECTRUM_STUDY_CONTEXT(0)->key = SPECTRUM_GUI_KEY_MENU_FILE; }
static void study_notat(void) { SPECTRUM_STUDY_CONTEXT(0)->key = STUDY_KEY_NOTAT; }
static void study_flip(void) { SPECTRUM_STUDY_CONTEXT(0)->key = SPECTRUM_GUI_KEY_MENU_FLIP; }
static void study_board(void) { SPECTRUM_STUDY_CONTEXT(0)->key = SPECTRUM_GUI_KEY_MENU_THEME; }
static void study_asset(void) { SPECTRUM_STUDY_CONTEXT(0)->key = SPECTRUM_GUI_KEY_MENU_ASSET; }
#ifdef NETCHESSZX_BOARD_3D
static void study_view(void) { SPECTRUM_STUDY_CONTEXT(0)->key = STUDY_KEY_VIEW; }
#endif
static void study_play(void) { SPECTRUM_STUDY_CONTEXT(0)->key = STUDY_KEY_PLAY; }
static void study_goto(void) { SPECTRUM_STUDY_CONTEXT(0)->key = STUDY_KEY_GOTO; }
static void study_help(void) { SPECTRUM_STUDY_CONTEXT(0)->key = STUDY_KEY_HELP; }
static void study_exit(void) { SPECTRUM_STUDY_CONTEXT(0)->key = 0x8au; }
#endif

/* PLAY is five wide because its group rolls five-character actions into it;
   START becomes STOP while playing. THEME holds BOARD, ASSET, FLIP, optional
   VIEW, and the notation toggle (COORD or SAN, as in Setup's NOTAT row;
   written when the menu opens). HELP opens topic 7; EXIT leaves review. */
static char menu_labels[] = "FILE\0PLAY \0THEME\0HELP\0EXIT";
static char menu_groups[] = "START" "GOTO " "BOARD" "ASSET" "FLIP "
#ifdef NETCHESSZX_BOARD_3D
                            "VIEW "
#endif
                            "COORD";
/* START/STOP sits at menu_groups[0]; COORD/SAN sits last before NUL. */
#define MENU_START_LABEL menu_groups
#define MENU_NOTAT_LABEL (menu_groups + sizeof(menu_groups) - 6u)

/* One per child label, then FILE, HELP and EXIT. */
static void (*const menu_callbacks[STUDY_MENU_CALLBACKS])(void) = {
    study_play, study_goto, study_board, study_asset, study_flip,
#ifdef NETCHESSZX_BOARD_3D
    study_view,
#endif
    study_notat, study_file, study_help, study_exit
};

const spectrum_study_menu_t spectrum_study_menu = {
    5u, menu_labels, menu_groups, menu_callbacks,
    {STUDY_MENU_TAB(STUDY_MENU_CALLBACKS - 3u, 0u), STUDY_MENU_TAB(0u, 2u),
     STUDY_MENU_TAB(2u, STUDY_MENU_CALLBACKS - 5u),
     STUDY_MENU_TAB(STUDY_MENU_CALLBACKS - 2u, 0u),
     STUDY_MENU_TAB(STUDY_MENU_CALLBACKS - 1u, 0u)}
};

#if STUDY_ASM_KERNELS
typedef char study_kernels_asm_contract[
    offsetof(spectrum_study_t, record) +
            offsetof(spectrum_study_record_t, undo) == 413 &&
    offsetof(spectrum_board_undo_t, from) == 0 &&
    offsetof(spectrum_board_undo_t, to) == 1 &&
    SPECTRUM_BOARD_UNDO_INDEX_MASK == 0x3f &&
    offsetof(spectrum_study_t, total) == 194 &&
    offsetof(spectrum_study_t, cursor) == 196 &&
    offsetof(spectrum_study_t, ui_phase) == 201 &&
    offsetof(spectrum_study_t, io_op) == 204 &&
    offsetof(spectrum_study_t, view_valid) == 216 &&
    offsetof(spectrum_study_t, view_row) == 220 &&
    offsetof(spectrum_study_t, marked) == 222 &&
    offsetof(spectrum_study_t, panel_neg_rows) == 432 &&
    offsetof(spectrum_study_t, panel_neg_half) == 434 &&
    offsetof(spectrum_study_t, target) == 436 &&
    offsetof(spectrum_study_t, jump) == 438 &&
    STUDY_PANEL_ROWS == 19 && STUDY_PAINT_WINDOW == 6 ? 1 : -1];

/* Same squares as the C below. They pop vacated-first: the Next draws
   pieces from 32 sprite slots, so on an apply (ui_phase 6) `to` pops after
   `from` and the rook's target after its corner, on an undo the reverse; the
   en passant victim needs no order. */
static void board_redraw_move(void) __naked
{
#asm
    ld hl,(_spectrum_study_ws + 413)
    ld a,l
    and 0x3f
    ld e,a
    ld a,h
    and 0x3f
    ld d,a
    ld a,(_spectrum_study_ws + 201)
    cp 6
    ld a,e
    jr nz,brm_ends
    ld a,d
brm_ends:
    push af
    xor d
    xor e
    push af
    ld b,2
    ld a,d
    xor e
    and 7
    jr z,brm_draw
    ld a,e
    and 0x38
    ld c,a
    ld a,d
    and 7
    ld l,a
    or c
    push af
    inc b
    ld a,e
    and 7
    cp 4
    jr nz,brm_draw
    ld a,d
    and 0x38
    cp c
    jr nz,brm_draw
    ld a,l
    ld h,7
    cp 6
    jr z,brm_castle
    ld h,0
    cp 2
    jr nz,brm_draw
brm_castle:
    ld a,c
    or h
    ld h,a
    ld a,l
    add a,4
    rra
    or c
    ld l,a
    ld a,(_spectrum_study_ws + 201)
    cp 6
    ld a,h
    jr nz,brm_rooks
    ld a,l
brm_rooks:
    push af
    xor h
    xor l
    push af
    inc b
    inc b
brm_draw:
    pop af
    push bc
    ld c,a
    and 7
    ld b,a
    ld a,c
    rrca
    rrca
    rrca
    and 7
    ld c,a
    push bc
    call _spectrum_gui_redraw_square
    pop bc
    pop bc
    djnz brm_draw
    ret
#endasm
}
#else
/* Redraws only the squares one step (or its undo) can change: from, to,
   the en passant victim and the castling rook. Extra candidates redraw
   unchanged squares, which is harmless. The Next draws pieces from 32
   sprite slots, so a square is vacated before a piece lands on another: on
   an apply (ui_phase 6) `to` and the rook's target are redrawn after `from`
   and the rook's corner, on an undo before them. */
static void board_redraw_move(void)
{
    spectrum_study_t *w = SPECTRUM_STUDY_CONTEXT(0);
    const spectrum_board_undo_t *undo = &w->record.undo;
    uint8_t sq[5];
    uint8_t n = 2u;
    uint8_t from = (uint8_t)(undo->from & SPECTRUM_BOARD_UNDO_INDEX_MASK);
    uint8_t to = (uint8_t)(undo->to & SPECTRUM_BOARD_UNDO_INDEX_MASK);
    uint8_t rank = (uint8_t)(from & 0x38u);
    uint8_t to_col = (uint8_t)(to & 7u);
    uint8_t apply = (uint8_t)(w->ui_phase == 6u);

    sq[apply] = from;
    sq[1u - apply] = to;
    if ((uint8_t)(from & 7u) != to_col) {
        sq[n++] = (uint8_t)(rank | to_col);
        /* King e-file to g/c on its rank: the rook moved too. */
        if ((uint8_t)(from & 7u) == 4u && (uint8_t)(to & 0x38u) == rank &&
            (to_col == 6u || to_col == 2u)) {
            sq[(uint8_t)(n + apply)] = (uint8_t)(rank | (to_col == 6u ? 7u : 0u));
            sq[(uint8_t)(n + 1u - apply)] = (uint8_t)(rank | ((to_col + 4u) >> 1));
            n += 2u;
        }
    }
    do {
        --n;
        spectrum_gui_redraw_square((uint8_t)(sq[n] >> 3), (uint8_t)(sq[n] & 7u));
    } while (n != 0u);
}
#endif

#if !STUDY_STEP_ASM
/* ply is 1-based and inside the painted window, so the row offset fits
   eight bits; 0 (start) and 0xffff (window just repainted) mark nothing. */
static void panel_mark(uint16_t ply, char c)
{
    spectrum_study_t *w = SPECTRUM_STUDY_CONTEXT(0);
    char *spec = (char *)w->input;

    if ((uint16_t)(ply + 1u) <= 1u) {
        return;
    }
    --ply;
    spec[0] = (char)STUDY_PANEL_Y((uint8_t)(ply >> 1) - (uint8_t)w->view_row);
    spec[1] = (char)(((uint8_t)ply & 1u) ? STUDY_PANEL_BLACK_MARK_COL
                                         : STUDY_PANEL_WHITE_MARK_COL);
    spec[2] = (char)NETCHESSZX_ATTR_TEXT;
    spec[3] = c;
    spec[4] = '\0';
    spectrum_render_ikkle_abs_at(spec);
}
#endif

#if STUDY_ASM_KERNELS
/* Same window rule as the C below, in 16 bits: HL = row, DE = total, then
   the clamped top. Carry from adding a negated row count means the value
   was at least that count. */
static uint8_t panel_follow(void) __naked
{
#asm
    ld hl,(_spectrum_study_ws + 196)
    ld a,h
    or l
    jr z,pfw_row
    dec hl
pfw_row:
    srl h
    rr l
    ld de,(_spectrum_study_ws + 194)
    ld a,(_spectrum_study_ws + 216)
    or a
    jr z,pfw_window
    ld a,d
    or e
    jr z,pfw_keep
    push hl
    ld bc,(_spectrum_study_ws + 220)
    sbc hl,bc
    ld bc,(_spectrum_study_ws + 432)
    add hl,bc
    pop hl
    jr nc,pfw_keep
pfw_window:
    inc de
    srl d
    rr e
    ex de,hl
    ld bc,(_spectrum_study_ws + 432)
    add hl,bc
    jr c,pfw_top
    ld hl,0
pfw_top:
    ex de,hl
    ld bc,(_spectrum_study_ws + 434)
    add hl,bc
    jr c,pfw_centre
    ld hl,0
pfw_centre:
    push hl
    or a
    sbc hl,de
    pop hl
    jr c,pfw_store
    ex de,hl
pfw_store:
    ld (_spectrum_study_ws + 220),hl
; NOTAT in study_step_ovl enters here to repaint the window.
pfw_mark:
    ld hl,0xffff
    ld (_spectrum_study_ws + 222),hl
    ld a,6
    ld (_spectrum_study_ws + 204),a
    ld l,1
    ret
pfw_keep:
    ld l,0
    ret
#endasm
}
#else
/* Returns 1 and requests a repaint when the panel is new (REVIEW_IO then
   adds the header) or the current row is off screen, centred on that row. */
static uint8_t panel_follow(void)
{
    spectrum_study_t *w = SPECTRUM_STUDY_CONTEXT(0);
    uint16_t rows = (uint16_t)(0u - w->panel_neg_rows);
    uint16_t row = w->cursor;
    uint16_t top = (uint16_t)((w->total + 1u) >> 1);

    if (row != 0u) {
        --row;
    }
    row >>= 1;
    if (w->view_valid) {
        /* A saved position alone has no cache and nothing to list. */
        if (!w->total || (uint16_t)(row - w->view_row) < rows) {
            return 0u;
        }
    }
    /* top: the game's last window, unless the row centred in a window
       starts earlier. */
    top = top >= rows ? (uint16_t)(top - rows) : 0u;
    rows = (uint16_t)(0u - w->panel_neg_half);
    row = row >= rows ? (uint16_t)(row - rows) : 0u;
    if (row < top) {
        top = row;
    }
    w->view_row = top;
    w->marked = 0xffffu; /* new window: no marker yet, notice refreshed */
    w->io_op = STUDY_PAINT_WINDOW;
    return 1u;
}
#endif

/* Packed in one register: action low byte, UI phase high byte. */
static uint8_t effect_packed(uint16_t action_phase) __z88dk_fastcall
{
    spectrum_study_t *w = SPECTRUM_STUDY_CONTEXT(0);
    if ((uint8_t)action_phase != STUDY_UI) {
        /* The descriptor and callbacks live in STUDY, not the next overlay. */
        spectrum_gui_hide_menu();
        taboption_set_menu(taboption_menu);
        w->menu_open = 0u;
    }
    w->owner = STUDY_UI;
    w->ui_phase = (uint8_t)(action_phase >> 8);
    w->request = (uint8_t)action_phase;
    return 1u;
}
#define effect(action, phase) \
    effect_packed((uint16_t)((action) | ((uint16_t)(phase) << 8)))

#if !STUDY_STEP_ASM || defined(NETCHESSZX_NEXT)
static uint8_t fail(void)
{
    spectrum_study_t *w = SPECTRUM_STUDY_CONTEXT(0);
    w->error = 1u;
    return effect(STUDY_UI, 8u);
}
#endif

#if !STUDY_STEP_ASM
/* Returns 0 when playback is due: EVERY seconds (1..99) of frames without
   a key. 99 s of frames overflow eight bits, so seconds and frames count
   apart. */
static uint8_t key(void)
{
    spectrum_study_t *w = SPECTRUM_STUDY_CONTEXT(0);
    uint8_t k;
    uint8_t secs = netchesszx_review_every();
    uint8_t left = (uint8_t)NETCHESSZX_SESSION_FRAME_RATE;

    for (;;) {
        spectrum_frame_wait();
        k = spectrum_key_poll();
        if (!k) {
            w->key_held = 0u;
        } else if (k != w->key_held) {
            w->key_held = k;
            return k;
        }
        if (w->playing && !w->menu_open && !--left) {
            if (!--secs) {
                return 0u;
            }
            left = (uint8_t)NETCHESSZX_SESSION_FRAME_RATE;
        }
    }
}

static uint8_t closing(uint8_t k)
{
    return (uint8_t)(k == 27u || k == 0x8au);
}
#endif

static uint8_t cache(uint16_t cursor, uint8_t phase)
{
    spectrum_study_t *w = SPECTRUM_STUDY_CONTEXT(0);
    w->io_op = STUDY_READ_CACHE;
    w->io_len = STUDY_RECORD_SIZE;
    w->io_offset = (uint32_t)cursor;
    return effect(STUDY_IO, phase);
}

/* GOTO's walk after each board effect (the source overlay's prompt chose
   the start, the end or here): one undo or apply per pass toward target,
   no square repaint, then the whole board once on arrival and the key
   wait, whose pass moves the marker and the notice. */
#ifdef NETCHESSZX_NEXT
/* Validation has finished: io retains four cache records across board
   effects; batch_count and input_pos no longer belong to the PGN parser. */
static uint8_t goto_record(void)
{
    spectrum_study_t *w = SPECTRUM_STUDY_CONTEXT(0);
    uint8_t backward = (uint8_t)(w->cursor > w->target);
    const uint8_t *record = w->io + w->input_pos;

    memcpy(&w->record, record, STUDY_RECORD_SIZE);
    memset(w->move, 0, sizeof(w->move));
    if (!(record[1] & 0x80u) && (uint8_t)((record[1] >> 4) & 7u) <= 4u) {
        panel_move(w->move, record, 0u);
    }
    if (!backward && !w->move[0]) {
        return fail();
    }
    --w->batch_count;
    w->input_pos = backward ? (uint8_t)(w->input_pos - STUDY_RECORD_SIZE)
                            : (uint8_t)(w->input_pos + STUDY_RECORD_SIZE);
    return effect(backward ? STUDY_UNDO : STUDY_APPLY, backward ? 5u : 6u);
}
#endif

#if STUDY_ASM_KERNELS && !defined(NETCHESSZX_NEXT)
static uint8_t goto_step(void) __naked
{
#asm
    ld hl,(_spectrum_study_ws + 436)
    ld de,(_spectrum_study_ws + 196)
    or a
    sbc hl,de
    jr z,gs_arrive
    ex de,hl
    ld a,4
    jr nc,gs_read
    dec hl
    dec a
gs_read:
    push af
    inc sp
    push hl
    call _cache
    pop af
    inc sp
    ret
gs_arrive:
    xor a
    ld (_spectrum_study_ws + 438),a
    call _spectrum_gui_redraw_board_squares
    ld hl,0x0201
    jp _effect_packed
#endasm
}
#else
static uint8_t goto_step(void)
{
    spectrum_study_t *w = SPECTRUM_STUDY_CONTEXT(0);

    if (w->cursor == w->target) {
        w->jump = 0u;
        spectrum_gui_redraw_board_squares();
        return effect(STUDY_UI, 2u);
    }
#ifdef NETCHESSZX_NEXT
    if (w->batch_count) {
        return goto_record();
    }
    {
        uint16_t cursor = w->cursor;
        uint16_t target = w->target;
        uint8_t backward = (uint8_t)(cursor > target);
        uint16_t left = backward ? (uint16_t)(cursor - target)
                                 : (uint16_t)(target - cursor);
        uint8_t count = left < 4u ? (uint8_t)left : 4u;
        uint8_t len = (uint8_t)(count * STUDY_RECORD_SIZE);
        w->batch_count = count;
        w->input_pos = backward ? (uint8_t)(len - STUDY_RECORD_SIZE) : 0u;
        w->io_offset = (uint32_t)(backward ? (uint16_t)(cursor - count) : cursor);
        w->io_op = STUDY_READ_CACHE;
        w->io_len = len;
    }
    return effect(STUDY_IO, 13u);
#else
    if (w->cursor > w->target) {
        return cache((uint16_t)(w->cursor - 1u), 3u);
    }
    return cache(w->cursor, 4u);
#endif
}
#endif

#if STUDY_STEP_ASM
#if !STUDY_ASM_KERNELS
#error "STUDY_STEP_ASM ends in the panel_follow and goto_step kernels"
#endif
typedef char study_step_asm_contract[
    offsetof(spectrum_study_t, io_offset) == 180 &&
    offsetof(spectrum_study_t, total) == 194 &&
    offsetof(spectrum_study_t, cursor) == 196 &&
    offsetof(spectrum_study_t, request) == 198 &&
    offsetof(spectrum_study_t, ui_phase) == 201 &&
    offsetof(spectrum_study_t, result) == 202 &&
    offsetof(spectrum_study_t, key) == 203 &&
    offsetof(spectrum_study_t, io_op) == 204 &&
    offsetof(spectrum_study_t, io_len) == 205 &&
    offsetof(spectrum_study_t, error) == 211 &&
    offsetof(spectrum_study_t, cache_owned) == 213 &&
    offsetof(spectrum_study_t, san_mode) == 215 &&
    offsetof(spectrum_study_t, view_valid) == 216 &&
    offsetof(spectrum_study_t, playing) == 217 &&
    offsetof(spectrum_study_t, menu_open) == 218 &&
    offsetof(spectrum_study_t, key_held) == 219 &&
    offsetof(spectrum_study_t, view_row) == 220 &&
    offsetof(spectrum_study_t, marked) == 222 &&
    offsetof(spectrum_study_t, input) == 347 &&
    offsetof(spectrum_study_t, move) == 426 &&
    offsetof(spectrum_study_t, jump) == 438 &&
    offsetof(spectrum_study_t, chat) == 439 &&
#ifdef NETCHESSZX_NEXT
    offsetof(spectrum_study_t, batch_count) == 444 &&
#endif
    STUDY_EXIT == 0 && STUDY_UI == 1 && STUDY_SOURCE == 2 && STUDY_IO == 3 &&
    STUDY_RESET == 4 && STUDY_APPLY == 6 && STUDY_UNDO == 7 &&
    STUDY_RESTORE == 10 && STUDY_NEXT_SET == 13 && STUDY_HELP == 17 &&
    STUDY_DELETE_CACHE == 4 && STUDY_PAINT_WINDOW == 6 &&
    STUDY_PAINT_CHAT == 7 && STUDY_RECORD_SIZE == 15 &&
    (STUDY_CHAT_FRESH | STUDY_CHAT_NOTES) == 6 &&
    NETCHESSZX_REVIEW_AUTO == 4 && NETCHESSZX_REVIEW_EVERY_BIAS == 3 &&
    SPECTRUM_GUI_KEY_MENU == 0x90 && SPECTRUM_GUI_KEY_MENU_FILE == 0x91 &&
    SPECTRUM_GUI_KEY_MENU_FLIP == 0x8b && SPECTRUM_GUI_KEY_MENU_THEME == 0x8f &&
    SPECTRUM_GUI_KEY_MENU_ASSET == 0x95 && STUDY_KEY_NOTAT == 0x97 &&
    STUDY_KEY_VIEW == 0x98 && STUDY_KEY_PLAY == 0x99 &&
    STUDY_KEY_GOTO == 0x9a && STUDY_KEY_HELP == 0x9b &&
    STUDY_PANEL_Y(0) == 0x33 && STUDY_PANEL_Y(1) == 0x39 &&
    STUDY_PANEL_WHITE_MARK_COL == 0x29 && STUDY_PANEL_BLACK_MARK_COL == 0x33 &&
    NETCHESSZX_ATTR_TEXT == 7 && STUDY_PANEL_MARK == 0x3e &&
#if defined(NETCHESSZX_NEXT)
    NETCHESSZX_SESSION_DIRECT_3S_POLLS_AT(60u) == 0x5a &&
#else
    NETCHESSZX_SESSION_FRAME_RATE == 50 &&
#endif
    MENU_START_LABEL == menu_groups &&
#ifdef NETCHESSZX_BOARD_3D
    MENU_NOTAT_LABEL == menu_groups + 30 ? 1 : -1];
#else
    MENU_NOTAT_LABEL == menu_groups + 25 ? 1 : -1];
#endif

/* The C below, step for step: the same calls with the same arguments and
   results, which tests/tools/test_c2asm_study_ui_ovl.py checks. Only stores
   that no callee reads move. Callees may change every register but IX and
   IY, so nothing is kept across a call. All paths return 1 in L: through
   effect_packed, cache, goto_step or goto_record, or ss_done. */
uint8_t study_step_ovl(uint8_t *ctx) __z88dk_fastcall __naked
{
    (void)ctx;
#asm
    ld a,(_spectrum_study_ws + 201)
    cp 2
    jp nz,ss_phase
    ld a,(_spectrum_study_ws + 216)
    or a
    jr nz,ss_painted
    ld a,(_netchesszx_review_flags)
    and 4
    ld (_spectrum_study_ws + 217),a
    ld hl,ss_status
    call _spectrum_gui_set_status
    ld hl,ss_none
    call _spectrum_render_input
ss_painted:
    call ss_cmp
    jr nz,ss_follow
    xor a
    ld (_spectrum_study_ws + 217),a
ss_follow:
    call _panel_follow
    dec l
    jr z,ss_repaint
    ld hl,(_spectrum_study_ws + 222)
    ld de,(_spectrum_study_ws + 196)
    or a
    sbc hl,de
    jr nz,ss_mark
    ld a,(_spectrum_study_ws + 203)
    cp 0x99
    jr nz,ss_wait
ss_mark:
    add hl,de
    ld c,0x20
    call ss_panel_mark
; marked moves before the second mark, which does not read it.
    ld hl,(_spectrum_study_ws + 196)
    ld (_spectrum_study_ws + 222),hl
    ld c,0x3e
    call ss_panel_mark
    xor a
    ld (_spectrum_study_ws + 203),a
    ld hl,ss_review
    ld a,(_spectrum_study_ws + 217)
    or a
    jr z,ss_mode
; The PLAY tab label holds the same text, and nothing rewrites it.
    ld hl,_menu_labels + 5
ss_mode:
    push hl
    ld hl,_spectrum_study_ws + 347
    push hl
    call _spectrum_append_text
    ld de,(_spectrum_study_ws + 196)
    push de
    push hl
    call _spectrum_append_u16
    ld (hl),0x2f
    inc hl
    ld de,(_spectrum_study_ws + 194)
    push de
    push hl
    call _spectrum_append_u16
    ld hl,_spectrum_study_ws + 347
    ld a,(_spectrum_study_ws + 213)
    or a
    jr nz,ss_notice
    ld hl,ss_saved
ss_notice:
    call _spectrum_gui_notify_persistent
    ld a,(_spectrum_study_ws + 439)
    and 6
    jr z,ss_wait
    ld a,7
    ld (_spectrum_study_ws + 204),a
ss_repaint:
    ld hl,0x0b03
    jp _effect_packed
; key(): E counts seconds, D frames; a new key returns, a held one does not.
ss_wait:
    ld a,(_netchesszx_review_every_x)
    xor 3
    ld e,a
ss_second:
#ifdef NETCHESSZX_NEXT
    ld a,(_net_uart_direct_idle_ticks)
    cp 0x5a
    ld d,60
    jr z,ss_frame
#endif
    ld d,50
ss_frame:
    push de
    call _spectrum_frame_wait
    call _spectrum_key_poll
    pop de
    ld a,l
    ld hl,_spectrum_study_ws + 219
    cp (hl)
    jr z,ss_held
    ld (hl),a
    or a
    jr nz,ss_key
ss_held:
    ld hl,(_spectrum_study_ws + 217)
    ld a,l
    or a
    jr z,ss_frame
    ld a,h
    or a
    jr nz,ss_frame
    dec d
    jr nz,ss_frame
    dec e
    jr nz,ss_second
    jp ss_due
ss_key:
    ld hl,_spectrum_study_ws + 218
    cp 0x90
    jr nz,ss_not_tab
    inc (hl)
    dec (hl)
    jr nz,ss_tab
    ld hl,ss_stop_start
    ld a,(_spectrum_study_ws + 217)
    ld de,_menu_groups
    call ss_copy5
    ld hl,ss_coord_san
    ld a,(_spectrum_study_ws + 215)
#ifdef NETCHESSZX_BOARD_3D
    ld de,_menu_groups + 30
#else
    ld de,_menu_groups + 25
#endif
    call ss_copy5
    ld hl,_spectrum_study_menu
    call _taboption_set_menu
    ld hl,_spectrum_study_ws + 218
ss_tab:
    ld a,(hl)
    xor 1
    ld (hl),a
    ld a,0x90
    jr ss_menu
ss_not_tab:
    inc (hl)
    dec (hl)
    jr z,ss_nav
ss_menu:
    ld hl,_spectrum_study_ws + 203
    ld (hl),0
    cp 27
    jr z,ss_menu_close
    cp 0x8a
    jr z,ss_menu_close
    ld l,a
    call _spectrum_gui_handle_menu_key
    ld a,(_spectrum_study_ws + 203)
    or a
    jr z,ss_menu_kept
    jr ss_menu_shut
ss_menu_close:
    call _spectrum_gui_hide_menu
ss_menu_shut:
    xor a
    ld (_spectrum_study_ws + 218),a
ss_menu_kept:
    ld a,(_spectrum_study_ws + 218)
    or a
    jr nz,ss_menu_key
    ld hl,_taboption_menu
    call _taboption_set_menu
ss_menu_key:
    ld a,(_spectrum_study_ws + 203)
ss_nav:
    cp 27
    jp z,ss_exit
    cp 0x8a
    jp z,ss_exit
    cp 0x91
    jp z,ss_exit
    ld c,a
    ld hl,_spectrum_study_ws + 217
    or a
    jr z,ss_special
    cp 0x99
    jr z,ss_special
    inc (hl)
    dec (hl)
    jr z,ss_special
    ld (hl),0
    ld hl,_spectrum_study_ws + 203
    ld (hl),0x99
; A and C hold the key from here on; each test leaves A alone.
ss_special:
    cp 0x97
    jr nz,ss_play_key
    ld hl,_spectrum_study_ws + 215
    ld a,(hl)
    xor 1
    ld (hl),a
    call pfw_mark
    jp ss_repaint
ss_play_key:
    cp 0x99
    jr nz,ss_theme
    ld a,(_spectrum_study_ws + 217)
    or a
    ld a,0
    jr nz,ss_playing
    call ss_cmp
    rla
ss_playing:
    ld (_spectrum_study_ws + 217),a
; PLAY goes on with A = 0x99, which no test below matches: UI.
    ld a,c
ss_theme:
    cp 0x8f
    jr nz,ss_view
    ld a,(_netchesszx_board_theme_index)
    inc a
    push af
    inc sp
    call _netchesszx_board_theme_apply
    inc sp
#ifdef NETCHESSZX_NEXT
    call _spectrum_gui_restore_board_area
#endif
    jr ss_ui
ss_view:
#ifdef NETCHESSZX_BOARD_3D
    cp 0x98
    jr nz,ss_flip
    call _spectrum_next_3d_toggle
    call _spectrum_gui_restore_board_area
    jr ss_ui
ss_flip:
#endif
    cp 0x8b
    jr nz,ss_asset
    call _spectrum_gui_toggle_board_view
    jr ss_ui
ss_asset:
    ld hl,0x0c0d
    cp 0x95
    jr z,ss_effect
    cp 0x9a
    jr nz,ss_help
#ifdef NETCHESSZX_NEXT
    xor a
    ld (_spectrum_study_ws + 444),a
#endif
    ld hl,0x0202
    jr ss_effect
ss_help:
    ld hl,0x0211
    cp 0x9b
    jr z,ss_effect
    sub 0x81
    jr z,ss_first
    dec a
    jr z,ss_last
    dec a
    jr z,ss_prev
    dec a
    jr z,ss_next
    ld a,c
    or 0x20
    cp 0x61
    jr z,ss_last
    sub 0x6f
    jr z,ss_prev
    dec a
    jr z,ss_next
    dec a
    jr nz,ss_ui
ss_first:
    ld hl,_spectrum_study_ws + 196
    ld a,(hl)
    ld (hl),0
    inc hl
    or (hl)
    ld (hl),0
    jr z,ss_ui
    ld hl,0x0704
    jr ss_effect
ss_last:
    call ss_cmp
    jr nc,ss_ui
    ld (_spectrum_study_ws + 196),de
    ld hl,0x070a
    jr ss_effect
ss_ui:
    ld hl,0x0201
ss_effect:
    jp _effect_packed
ss_prev:
    ld hl,(_spectrum_study_ws + 196)
    ld a,h
    or l
    jr z,ss_ui
    dec hl
    ld a,3
    jr ss_cache
ss_next:
    call ss_cmp
    jr nc,ss_ui
ss_due:
    ld hl,(_spectrum_study_ws + 196)
    ld a,4
ss_cache:
#ifdef NETCHESSZX_NEXT
    push af
    inc sp
    push hl
    call _cache
    pop af
    inc sp
    ret
#else
; goto_step ends in the same cache call.
    jp gs_read
#endif
ss_fail:
    ld hl,0x0801
    ld a,l
    ld (_spectrum_study_ws + 211),a
    jr ss_effect
ss_record:
    ld a,(_spectrum_study_ws + 205)
    cp 15
    jr nz,ss_fail
    ld hl,0x0507
    bit 0,c
    jr nz,ss_effect
    ld a,(_spectrum_study_ws + 426)
    or a
    jr z,ss_fail
    ld hl,0x0606
    jr ss_effect
; Phases other than 2. C keeps the phase; A is phase - 1 after the result.
ss_phase:
    cp 12
    jr z,ss_ui
    ld c,a
    sub 8
    jr z,ss_failed
    dec a
    jr z,ss_cleanup
    dec a
#ifdef NETCHESSZX_NEXT
    jp z,ss_setup
#else
    jr z,ss_setup
#endif
    ld a,c
    cp 5
    jr nz,ss_result
    ld hl,(_spectrum_study_ws + 196)
    dec hl
    ld (_spectrum_study_ws + 196),hl
ss_result:
    ld a,(_spectrum_study_ws + 202)
    or a
    jr z,ss_fail
    ld a,c
    dec a
    jr z,ss_ui
    cp 10
    jr z,ss_ui
    cp 4
    jr c,ss_record
#ifdef NETCHESSZX_NEXT
    cp 12
    jp z,ss_batch
#endif
    cp 7
    jr nc,ss_fail
    cp 5
    jr nz,ss_moved
    ld hl,(_spectrum_study_ws + 196)
    inc hl
    ld (_spectrum_study_ws + 196),hl
ss_moved:
    ld a,(_spectrum_study_ws + 438)
    or a
    jp nz,_goto_step
    ld hl,ss_ui
    push hl
    ld a,c
    cp 7
    jp z,_spectrum_gui_redraw_board_squares
    jp _board_redraw_move
ss_cleanup:
    xor a
    ld (_spectrum_study_ws + 213),a
    ld a,(_spectrum_study_ws + 202)
    ld hl,_spectrum_study_ws + 211
    or (hl)
    jr nz,ss_done
    inc (hl)
    ld hl,ss_cleanup_failed
    call ss_notify
ss_done:
    xor a
    ld (_spectrum_study_ws + 198),a
    ld l,1
    ret
ss_failed:
    ld hl,ss_none
    call _spectrum_render_input
    ld a,(_spectrum_study_ws + 211)
    ld hl,ss_io_failed
    dec a
    jr z,ss_failed_notice
    ld hl,ss_bad_stj
    dec a
    jr z,ss_failed_notice
    ld hl,ss_bad_pgn
    sub 2
    jr z,ss_failed_notice
    ld hl,ss_bad_history
ss_failed_notice:
    call ss_notify
ss_setup:
    ld hl,_spectrum_study_ws + 211
    ld a,(hl)
    cp 5
    jr nz,ss_setup_status
    ld (hl),0
ss_setup_status:
#ifdef NETCHESSZX_NEXT
    ld hl,ss_game_setup
#else
    EXTERN game_setup_msg       ; the DAT copy keeps STUDY in a divMMC tail slot
    ld hl,game_setup_msg
#endif
    call _spectrum_gui_set_status
; playing and menu_open clear together: neither call reads them.
ss_exit:
    ld hl,0
    ld (_spectrum_study_ws + 217),hl
    call _spectrum_gui_hide_menu
    ld hl,_taboption_menu
    call _taboption_set_menu
    ld a,(_spectrum_study_ws + 213)
    or a
    jr z,ss_done
    ld a,4
    ld (_spectrum_study_ws + 204),a
    ld hl,0x0903
    jp _effect_packed
#ifdef NETCHESSZX_NEXT
ss_batch:
    ld a,(_spectrum_study_ws + 444)
    ld b,a
    inc b
    ld a,(_spectrum_study_ws + 205)
ss_batch_len:
    dec b
    jr z,ss_batch_read
    sub 15
    jp c,ss_fail
    jr ss_batch_len
ss_batch_read:
    or a
    jp nz,ss_fail
    jp _goto_record
#endif
ss_notify:
    ld a,1
    push af
    inc sp
    push hl
    call _spectrum_gui_notify
    pop af
    inc sp
    ret
; Z: cursor == total; carry: cursor < total. DE = total.
ss_cmp:
    ld hl,(_spectrum_study_ws + 196)
    ld de,(_spectrum_study_ws + 194)
    or a
    sbc hl,de
    ret
; Five bytes to DE from HL, or from HL + 5 when A is zero.
ss_copy5:
    ld bc,5
    or a
    jr nz,ss_copy
    add hl,bc
ss_copy:
    ldir
    ret
; panel_mark(HL = ply, C = mark), the spec in the input scratch.
ss_panel_mark:
    ld a,h
    or l
    ret z
    ld a,h
    and l
    inc a
    ret z
    dec hl
    srl h
    rr l
    ld d,0x29
    jr nc,ss_mark_col
    ld d,0x33
ss_mark_col:
    ld a,l
    ld hl,_spectrum_study_ws + 220
    sub (hl)
    ld b,a
    add a,a
    add a,b
    add a,a
    add a,0x33
    ld hl,_spectrum_study_ws + 347
    push hl
    ld (hl),a
    inc hl
    ld (hl),d
    inc hl
    ld (hl),7
    inc hl
    ld (hl),c
    inc hl
    ld (hl),0
    pop hl
    jp _spectrum_render_ikkle_abs_at
    SECTION rodata_compiler
ss_status:
    DEFM "REVIEW MODE: Q/A FIRST/LAST  O/P STEP  BREAK: EXIT"
ss_none:
    DEFB 0
ss_review:
    DEFM "REVIEW "
    DEFB 0
ss_saved:
    DEFM "SAVED POSITION, NO MOVES"
    DEFB 0
ss_stop_start:
    DEFM "STOP START"
ss_coord_san:
    DEFM "COORD SAN "
ss_cleanup_failed:
    DEFM "STUDY CACHE CLEANUP FAILED"
    DEFB 0
ss_io_failed:
    DEFM "STUDY I/O FAILED"
    DEFB 0
ss_bad_stj:
    DEFM "INVALID STJ FILE"
    DEFB 0
ss_bad_pgn:
    DEFM "INVALID / UNSUPPORTED PGN"
    DEFB 0
ss_bad_history:
    DEFM "INVALID GAME HISTORY"
    DEFB 0
#ifdef NETCHESSZX_NEXT
ss_game_setup:
    DEFM "GAME SETUP"
    DEFB 0
#endif
    SECTION code_compiler
#endasm
}
#else
uint8_t study_step_ovl(uint8_t *ctx) __z88dk_fastcall
{
    spectrum_study_t *w = SPECTRUM_STUDY_CONTEXT(ctx);
    uint8_t k;
    uint8_t nav;
    /* Validation has finished: its input buffer is now UI text scratch. */
    char *line = (char *)w->input;
    char *end;

    switch (w->ui_phase) {
    case 1:
    case 11:
        if (!w->result) {
            return fail();
        }
        /* Fall through. */
    case 12:
        return effect(STUDY_UI, 2u);
    case 2:
        if (!w->view_valid) {
            /* Painted once: steps only touch the marker, the notice and
               the squares that changed. AUTO plays from here as PLAY
               would (nonzero is playing); the check below keeps a game
               without moves still. */
            w->playing = (uint8_t)(netchesszx_review_flags & NETCHESSZX_REVIEW_AUTO);
            spectrum_gui_set_status(
                "REVIEW MODE: Q/A FIRST/LAST  O/P STEP  BREAK: EXIT");
            spectrum_render_input("");
        }
        if (w->cursor == w->total) {
            w->playing = 0u;
        }
        if (panel_follow()) {
            goto repaint;
        }
        /* Consume PLAY/STOP without discarding the painted marker's index. */
        if (w->marked != w->cursor || w->key == STUDY_KEY_PLAY) {
            panel_mark(w->marked, ' ');
            panel_mark(w->cursor, STUDY_PANEL_MARK);
            w->marked = w->cursor;
            w->key = 0u;
            end = spectrum_append_u16(spectrum_append_text(line,
                                       w->playing ? "PLAY " : "REVIEW "),
                                       w->cursor);
            *end++ = '/';
            spectrum_append_u16(end, w->total);
            spectrum_gui_notify_persistent(w->cache_owned ? (const char *)line
                                                          : "SAVED POSITION, NO MOVES");
            if (w->chat & (STUDY_CHAT_FRESH | STUDY_CHAT_NOTES)) {
                w->io_op = STUDY_PAINT_CHAT;
                goto repaint;
            }
        }
        k = key();
        if (!k) {
            return cache(w->cursor, 4u);
        }
        if (k == SPECTRUM_GUI_KEY_MENU) {
            if (!w->menu_open) {
                memcpy(MENU_START_LABEL, w->playing ? "STOP " : "START", 5u);
                memcpy(MENU_NOTAT_LABEL, &"COORD SAN "[w->san_mode ? 0u : 5u], 5u);
                taboption_set_menu(&spectrum_study_menu);
            }
            w->menu_open ^= 1u;
        }
        if (k == SPECTRUM_GUI_KEY_MENU || w->menu_open) {
            w->key = 0u;
            if (closing(k)) {
                spectrum_gui_hide_menu();
                w->menu_open = 0u;
            } else {
                (void)spectrum_gui_handle_menu_key(k);
                if (w->key) {
                    w->menu_open = 0u;
                }
            }
            if (!w->menu_open) {
                taboption_set_menu(taboption_menu);
            }
            k = w->key;
        }
        if (closing(k) || k == SPECTRUM_GUI_KEY_MENU_FILE) {
            break;
        }
        if (w->playing && k && k != STUDY_KEY_PLAY) {
            w->playing = 0u;
            w->key = STUDY_KEY_PLAY;
        }
        nav = (uint8_t)(k | 0x20u);
        if (k == 0x83u || nav == 'o') {
            if (w->cursor) {
                return cache((uint16_t)(w->cursor - 1u), 3u);
            }
        } else if (k == 0x84u || nav == 'p') {
            if (w->cursor < w->total) {
                return cache(w->cursor, 4u);
            }
        } else if (k == 0x81u || nav == 'q') {
            if (w->cursor) {
                w->cursor = 0u;
                return effect(STUDY_RESET, 7u);
            }
        } else if (k == 0x82u || nav == 'a') {
            if (w->cursor < w->total) {
                w->cursor = w->total;
                return effect(STUDY_RESTORE, 7u);
            }
        } else {
            if (k == STUDY_KEY_NOTAT) {
                w->san_mode ^= 1u;
                w->marked = 0xffffu;
                w->io_op = STUDY_PAINT_WINDOW;
                goto repaint;
            }
            if (k == SPECTRUM_GUI_KEY_MENU_FLIP) {
                spectrum_gui_toggle_board_view();
            } else if (k == SPECTRUM_GUI_KEY_MENU_THEME) {
                spectrum_presentation_apply_theme((uint8_t)(netchesszx_board_theme_index + 1u));
#ifdef NETCHESSZX_BOARD_3D
            } else if (k == STUDY_KEY_VIEW) {
                /* As THEME > VIEW in play, without the game cursor or hints:
                   the frame wait presents the 3D board, the repaint the 2D. */
                spectrum_next_3d_toggle();
                spectrum_gui_restore_board_area();
#endif
            } else if (k == SPECTRUM_GUI_KEY_MENU_ASSET) {
                return effect(STUDY_NEXT_SET, 12u);
            } else if (k == STUDY_KEY_GOTO) {
                /* The prompt runs in the source overlay, which requests
                   the walk's first effect itself (STUDY has no room). */
#ifdef NETCHESSZX_NEXT
                w->batch_count = 0u;
#endif
                return effect(STUDY_SOURCE, 2u);
            } else if (k == STUDY_KEY_PLAY) {
                w->playing = (uint8_t)(!w->playing && w->cursor < w->total);
            } else if (k == STUDY_KEY_HELP) {
                return effect(STUDY_HELP, 2u);
            }
        }
        return effect(STUDY_UI, 2u);
#ifdef NETCHESSZX_NEXT
    case 13:
        if (!w->result || w->io_len != w->batch_count * STUDY_RECORD_SIZE) {
            return fail();
        }
        return goto_record();
#endif
    case 3:
    case 4:
        if (!w->result || w->io_len != STUDY_RECORD_SIZE) {
            return fail();
        }
        /* REVIEW_IO copied the record and wrote its move (empty: bad). */
        if (w->ui_phase == 3u) {
            return effect(STUDY_UNDO, 5u);
        }
        if (!w->move[0]) {
            return fail();
        }
        return effect(STUDY_APPLY, 6u);
    case 5:
        --w->cursor;
        /* Fall through - every board effect must succeed before repaint. */
    case 6:
    case 7:
        if (!w->result) {
            return fail();
        }
        if (w->ui_phase == 6u) {
            ++w->cursor;
        }
        if (w->jump) {
            return goto_step();
        }
        if (w->ui_phase == 7u) {
            spectrum_gui_redraw_board_squares();   /* Q/A jump */
        } else {
            board_redraw_move();
        }
        return effect(STUDY_UI, 2u);
    case 9:
        w->cache_owned = 0u;
        if (!w->result && !w->error) {
            /* Report a cleanup failure only when it is the first error. */
            w->error = 1u;
            spectrum_gui_notify("STUDY CACHE CLEANUP FAILED", 1u);
        }
        w->request = STUDY_EXIT;
        return 1u;
    case 8:
        spectrum_render_input("");
        /* Errors go to the notice row like every other error, without a key
           wait; the caller keeps the file list open when nothing was drawn. */
        spectrum_gui_notify(w->error == 1u ? "STUDY I/O FAILED" :
            w->error == 2u ? "INVALID STJ FILE" :
            w->error == 4u ? "INVALID / UNSUPPORTED PGN" : "INVALID GAME HISTORY",
            1u);
        /* Fall through - the status row drops the progress or review help. */
    case 10:
        /* BREAK: mirror the status_ovl.c phase text over the progress. A
           history-less STJ still holds review_ovl.c's sentinel 5, not an
           error; case 8 arrives with 1..4 and keeps it. */
        if (w->error == 5u) {
            w->error = 0u;
        }
        spectrum_gui_set_status("GAME SETUP");
        break;
    default:
        return fail();
    }
    w->playing = 0u;
    spectrum_gui_hide_menu();
    taboption_set_menu(taboption_menu);
    w->menu_open = 0u;
    if (!w->cache_owned) {
        w->request = STUDY_EXIT;
        return 1u;
    }
    w->io_op = STUDY_DELETE_CACHE;
    return effect(STUDY_IO, 9u);
repaint:
    /* The panel window, or CHAT (REVIEW_IO hands it on): one call site. */
    return effect(STUDY_IO, 11u);
}
#endif

#if STUDY_ASM_KERNELS && defined(NETCHESSZX_SPECTRANEXT)
#include "spectrum/study/study_run_layout.h"
#define STUDY_STAGE NETCHESSZX_LOWRAM_SPXN_OVERLAY_STAGE_ADDR
typedef char study_stage_contract[
    NETCHESSZX_LOWRAM_SPXN_BSS_ADDR - STUDY_STAGE >= 1024 ? 1 : -1];

/* Copy the controller to the overlay loading stage; spectrum_study_run of
   study.c enters it there once this overlay has returned. */
uint8_t study_install_ovl(void) __naked
{
#asm
    ld hl,study_run_image
    ld de,STUDY_STAGE
    ld bc,study_run_end - study_run_image
    ldir
    ld l,1
    ret
study_run_image:
    PHASE STUDY_STAGE
#endasm
#define SR_STAGED
#include "spectrum/study/study_run_asm.inc"
#asm
    DEPHASE
study_run_end:
    ASSERT study_run_end - study_run_image <= 1024
#endasm
}
#endif
