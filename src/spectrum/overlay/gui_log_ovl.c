#include "spectrum/overlay/overlay_api.h"
#include "spectrum/lowram_map.h"
#include "spectrum/ui/layout.h"
#include "common/ui_messages.h"
#include "common/chess/move_coords.h"


#define move_lines ((char *)NETCHESSZX_LOWRAM_MOVE_LOG_ADDR)
#define chat_lines ((char *)NETCHESSZX_LOWRAM_CHAT_LOG_ADDR)

extern uint16_t last_ply_seen;
extern uint8_t move_line_count;
#if !defined(NETCHESSZX_HOST_TEST) || defined(NETCHESSZX_SPECTRANEXT)
void spectrum_uart_background_pump(void);
void spectrum_render_board_coords(void);
extern uint8_t board_coords_dirty;
extern uint8_t active_coord_valid;
void spectrum_gui_set_board_pieces_visible(uint8_t visible) __z88dk_fastcall;
void spectrum_gui_hide_board_pieces(void);
extern uint8_t spectrum_gui_board_pieces_visible;
extern uint8_t spectrum_gui_about_visible_state;
extern uint8_t spectrum_gui_side_panels_visible_state;
extern uint8_t setup_restart_requested;
#if defined(NETCHESSZX_BOARD_3D) && !defined(NETCHESSZX_HOST_TEST)
extern uint8_t next3d_mode;
#endif
#endif
#ifdef NETCHESSZX_SPECTRANEXT
void spectrum_gui_flash_square(uint8_t row, uint8_t col);
#endif

void gui_log_copy_move(char *out, const char *move) __z88dk_callee;
uint16_t gui_log_parse_ply(const char *text) __z88dk_fastcall;
void clear_move_line(char *line) __z88dk_fastcall;
void scroll_move_lines(char *base) __z88dk_fastcall;
char *move_line_at(uint8_t index) __z88dk_fastcall;

#if !defined(NETCHESSZX_HOST_TEST) || defined(NETCHESSZX_SPECTRANEXT)
static void gui_log_sync_board_coords(void)
{
    if (!board_coords_dirty) {
        return;
    }
    spectrum_render_board_coords();
    active_coord_valid = 0u;
    board_coords_dirty = 0u;
}

static void gui_log_animation_wait(uint8_t frames) __z88dk_fastcall
{
    while (frames-- != 0u) {
        spectrum_frame_wait();
        spectrum_uart_background_pump();
        spectrum_gui_tick();
        spectrum_uart_background_pump();
    }
}

static void gui_log_reveal_board(uint8_t step) __z88dk_fastcall
{
    uint8_t i;

    for (i = 0u; i < 8u; ++i) {
        spectrum_gui_redraw_square(0u, i);
        spectrum_gui_redraw_square(7u, (uint8_t)(7u - i));
        gui_log_animation_wait(step);
    }
    for (i = 0u; i < 8u; ++i) {
        spectrum_gui_redraw_square(1u, (uint8_t)(7u - i));
        spectrum_gui_redraw_square(6u, i);
        gui_log_animation_wait(step);
    }
}

uint8_t gui_log_animate_board_ovl(uint8_t *ctx) __z88dk_fastcall
{
    (void)ctx;
    gui_log_sync_board_coords();
#if defined(NETCHESSZX_BOARD_3D) && !defined(NETCHESSZX_HOST_TEST)
    if (next3d_mode != 0u) {
        spectrum_gui_set_board_pieces_visible(1u);
        spectrum_gui_redraw_board_squares();
        return 1u;
    }
#endif
    if (spectrum_gui_board_pieces_visible) {
        spectrum_gui_hide_board_pieces();
    }
    spectrum_gui_set_board_pieces_visible(1u);
    gui_log_reveal_board(1u);
    return 1u;
}

uint8_t gui_log_morph_board_ovl(uint8_t *ctx) __z88dk_fastcall
{
    (void)ctx;
    if (!spectrum_gui_board_pieces_visible) {
        return gui_log_animate_board_ovl(ctx);
    }
    gui_log_sync_board_coords();
    /* All 64 squares: a game or review holds pieces off the home ranks. */
    spectrum_gui_redraw_board_squares();
    return 1u;
}

uint8_t gui_log_restore_side_panels_ovl(uint8_t *ctx) __z88dk_fastcall
{
    (void)ctx;
    spectrum_gui_about_visible_state = 0u;
    spectrum_gui_side_panels_visible_state = 1u;
    spectrum_info_show_game(setup_restart_requested & 4u ?
                            SPECTRUM_PANEL_ANALYSIS : SPECTRUM_PANEL_CHAT);
    spectrum_render_moves(move_lines);
    spectrum_render_chat(chat_lines);
    return 1u;
}
#endif

#ifdef NETCHESSZX_SPECTRANEXT
uint8_t gui_log_apply_move_ovl(uint8_t *ctx) __z88dk_fastcall
{
    const char *move = (const char *)((uint16_t)ctx[0] |
                                      ((uint16_t)ctx[1] << 8));
    const char *board = (const char *)NETCHESSZX_LOWRAM_CHESS_BOARD_ADDR;
    uint16_t coords;
    uint8_t from_col;
    uint8_t from_row;
    uint8_t to_col;
    uint8_t to_row;
    char piece;

    if (spectrum_gui_about_visible_state) {
        return 1u;
    }
    coords = netchesszx_move_parse_coords(move);
    if (coords == NETCHESSZX_MOVE_COORDS_INVALID) {
        return 1u;
    }
    from_col = NETCHESSZX_MOVE_FROM_INDEX(coords);
    to_col = NETCHESSZX_MOVE_TO_INDEX(coords);
    from_row = (uint8_t)(from_col >> 3);
    to_row = (uint8_t)(to_col >> 3);
    from_col &= 7u;
    to_col &= 7u;

    spectrum_gui_redraw_square(from_row, from_col);
    spectrum_gui_redraw_square(to_row, to_col);
    spectrum_gui_flash_square(to_row, to_col);

    piece = board[(uint8_t)((to_row << 3) + to_col)];
    if ((piece == 'P' || piece == 'p') && from_col != to_col) {
        spectrum_gui_redraw_square(from_row, to_col);
    }
    if ((piece == 'K' || piece == 'k') &&
        from_row == to_row && from_col == 4u) {
        if (to_col == 6u) {
            spectrum_gui_redraw_square(from_row, 7u);
            spectrum_gui_redraw_square(from_row, 5u);
        } else if (to_col == 2u) {
            spectrum_gui_redraw_square(from_row, 0u);
            spectrum_gui_redraw_square(from_row, 3u);
        }
    }
    return 1u;
}
#endif

/* The firmware runs gui_log_add_move_ovl as hand-written Z80;
   GUI_LOG_ADD_ASM=0 builds its C, the host path and the reference of
   tests/tools/test_c2asm_gui_log_add_ovl.py. */
#ifndef GUI_LOG_ADD_ASM
#if defined(NETCHESSZX_SDCC_IY) && !defined(NETCHESSZX_HOST_TEST)
#define GUI_LOG_ADD_ASM 1
#else
#define GUI_LOG_ADD_ASM 0
#endif
#endif

#if !GUI_LOG_ADD_ASM
static char *new_move_line(uint8_t index, uint8_t render)
{
    char *base = move_lines;

    if (index >= NETCHESSZX_MOVE_ROWS) {
        scroll_move_lines(base);
        if (render) {
            spectrum_render_moves_scroll();
        }
        index = NETCHESSZX_MOVE_ROWS - 1u;
    }
    base = move_line_at(index);
    clear_move_line(base);
    return base;
}

static void gui_log_reserve_next_move_line(uint8_t render)
{
    char *line;

    if (move_line_count < NETCHESSZX_MOVE_ROWS) {
        return;
    }
    line = new_move_line(move_line_count, render);
    --move_line_count;
    if (render) {
        spectrum_render_move_at(line);
    }
}

static void gui_log_add_move(const char *ply, const char *move, uint8_t render)
{
    char *line;
    char *out;
    uint16_t ply_num;
    uint8_t is_black;

    ply_num = gui_log_parse_ply(ply);
    if (ply_num == 0u) {
        ++last_ply_seen;
        ply_num = last_ply_seen;
    } else {
        last_ply_seen = ply_num;
    }
    is_black = (uint8_t)((ply_num & 1u) == 0u);

    if (is_black) {
        if (move_line_count == 0u) {
            line = new_move_line(0u, render);
            line[0] = '\0';
            move_line_count = 1u;
        } else {
            line = move_line_at((uint8_t)(move_line_count - 1u));
        }
        out = line + NETCHESSZX_MOVE_BLACK_OFFSET;
    } else {
        line = new_move_line(move_line_count, render);
        if (move_line_count < NETCHESSZX_MOVE_ROWS) {
            ++move_line_count;
        }
        out = line;
    }
    gui_log_copy_move(out, move);
    if (render) {
        spectrum_render_move_at(line);
    }
}
#endif

#if defined(NETCHESSZX_SDCC_IY) && !defined(NETCHESSZX_HOST_TEST)
typedef char gui_mark_layout[
    SPECTRUM_OVL_CTX_GUI_MOVE_PLY_LO == 0 &&
    SPECTRUM_OVL_CTX_GUI_RENDER == 4 &&
    NETCHESSZX_MOVE_BLACK_OFFSET == 18 &&
    NETCHESSZX_MOVE_SUFFIX_DRAW == 0x3du &&
    NETCHESSZX_MOVE_SUFFIX_RESIGN == 0x24u ? 1 : -1];

static void gui_log_mark_last_move_ctx(uint8_t *ctx) __z88dk_fastcall __naked
{
    (void)ctx;
#asm
    ld a,(_move_line_count)
    or a
    ret z
    ld c,(hl)               ; C = suffix (ctx[0])
    ld a,c
    or a
    ret z
    ld de,4
    add hl,de
    ld b,(hl)               ; B = render flags (ctx[4], bit 0)
    ld hl,(_last_ply_seen)
    ld a,h
    or l
    ret z
    ld a,l                  ; bit 0: 1 = white, 0 = black
    push af
    push bc
    ld a,(_move_line_count)
    dec a
    ld l,a
    ld h,0
    call _move_line_at      ; HL = line
    pop bc
    pop af
    push hl                 ; save line for render
    rra
    jr c,glml_white
    ld de,18                ; NETCHESSZX_MOVE_BLACK_OFFSET
    add hl,de
glml_white:
    inc hl
    inc hl
    ld a,(hl)
    cp ':'
    jr nz,glml_pop
    ld de,10                ; out + 12 (last move column out[6..12])
    add hl,de
    ld e,7
glml_trim:
    ld a,(hl)
    cp ' '
    jr nz,glml_found
    dec hl
    dec e
    jr nz,glml_trim
glml_pop:
    pop hl
    ret
glml_found:
    cp '#'
    jr z,glml_pop
    cp 0x3d                 ; NETCHESSZX_MOVE_SUFFIX_DRAW ('=')
    jr z,glml_pop
    cp 0x24                 ; NETCHESSZX_MOVE_SUFFIX_RESIGN ('$')
    jr z,glml_pop
    ld a,e
    cp 7
    jr z,glml_write
    inc hl
glml_write:
    ld (hl),c
    pop hl                  ; restore line
    bit 0,b
    ret z
    jp _spectrum_render_move_at
#endasm
}
#else
static void gui_log_mark_last_move(char suffix, uint8_t render)
{
    char *line;
    char *out;
    uint8_t len = 7u;
    char last;

    if (move_line_count == 0u || last_ply_seen == 0u || suffix == '\0') {
        return;
    }
    line = move_line_at((uint8_t)(move_line_count - 1u));
    out = (last_ply_seen & 1u) == 0u ? line + NETCHESSZX_MOVE_BLACK_OFFSET
                                     : line;
    if (out[2] != ':') {
        return;
    }
    while (len != 0u && out[5u + len] == ' ') {
        --len;
    }
    if (len == 0u) {
        return;
    }
    last = out[5u + len];
    if (last == '#' || last == NETCHESSZX_MOVE_SUFFIX_DRAW ||
        last == NETCHESSZX_MOVE_SUFFIX_RESIGN) {
        return;
    }
    if (len == 7u) {
        --len;
    }
    out[6u + len] = suffix;
    if (render) {
        spectrum_render_move_at(line);
    }
}
#endif

#if GUI_LOG_ADD_ASM
typedef char gui_add_layout[
    SPECTRUM_OVL_CTX_GUI_MOVE_PLY_LO == 0 && SPECTRUM_OVL_CTX_GUI_MOVE_PLY_HI == 1 &&
    SPECTRUM_OVL_CTX_GUI_MOVE_TEXT_LO == 2 && SPECTRUM_OVL_CTX_GUI_MOVE_TEXT_HI == 3 &&
    SPECTRUM_OVL_CTX_GUI_RENDER == 4 && NETCHESSZX_MOVE_BLACK_OFFSET == 18 &&
    NETCHESSZX_MOVE_ROWS == 7 ? 1 : -1];

/* The C below in Z80, with gui_log_add_move, new_move_line and
   gui_log_reserve_next_move_line folded in. */
uint8_t gui_log_add_move_ovl(uint8_t *ctx) __z88dk_fastcall __naked
{
    (void)ctx;
#asm
    push hl
    ld de,4
    add hl,de
    ld c,(hl)               ; C = render byte (ctx[4])
    pop hl
    ld a,c
    add a,a
    jr c,glam_reserve       ; 0x80: keep a free row for the next move
    add a,a
    jr nc,glam_add
    call _gui_log_mark_last_move_ctx    ; 0x40: suffix on the last move
    jr glam_done
glam_reserve:
    ld a,c
    and 1
    ld c,a                  ; render = bit 0
    ld a,(_move_line_count)
    cp 7                    ; NETCHESSZX_MOVE_ROWS
    jr c,glam_done
    call glam_new_line      ; A >= 7: scrolls
    push hl
    ld hl,_move_line_count
    dec (hl)
    pop hl
    jr glam_render
glam_add:
    ld e,(hl)
    inc hl
    ld d,(hl)               ; DE = ply text
    inc hl
    ld a,(hl)
    inc hl
    ld h,(hl)
    ld l,a                  ; HL = move text
    push hl
    push bc
    ex de,hl
    call _gui_log_parse_ply
    ld a,h
    or l
    jr nz,glam_ply
    ld hl,(_last_ply_seen)  ; no number: the ply after the last one
    inc hl
glam_ply:
    ld (_last_ply_seen),hl
    pop bc
    ld a,(_move_line_count)
    bit 0,l
    jr z,glam_black
    call glam_new_line      ; White opens row A = count
    ld d,h
    ld e,l                  ; DE = line, HL = out
    ld a,(_move_line_count)
    cp 7
    jr nc,glam_copy
    inc a
    ld (_move_line_count),a
    jr glam_copy
glam_black:
    or a
    jr nz,glam_black_row
    call glam_new_line      ; Black first: row A = 0, White column empty
    ld (hl),0
    ld a,1
    ld (_move_line_count),a
    jr glam_black_out
glam_black_row:
    dec a
    ld l,a
    call _move_line_at
glam_black_out:
    push hl
    ld de,18                ; NETCHESSZX_MOVE_BLACK_OFFSET
    add hl,de
    pop de                  ; DE = line, HL = out
glam_copy:
    ex (sp),hl              ; HL = move text, stack: out
    ex de,hl
    ex (sp),hl              ; HL = out, DE = move text, stack: line
    push bc
    push de
    push hl
    call _gui_log_copy_move ; callee: pops out and move
    pop bc
    pop hl                  ; HL = line
glam_render:
    ld a,c
    or a
    call nz,_spectrum_render_move_at
glam_done:
    ld l,1
    ret

; A = row, C = render. Returns HL = that row, cleared; a row past the last
; one scrolls the log first. Keeps C.
glam_new_line:
    cp 7
    jr c,glam_line
    ld l,0
    call _move_line_at      ; HL = move_lines
    push bc
    call _scroll_move_lines
    pop bc
    push bc
    ld a,c
    or a
    call nz,_spectrum_render_moves_scroll
    pop bc
    ld a,6
glam_line:
    ld l,a
    call _move_line_at
    push hl
    call _clear_move_line
    pop hl
    ret
#endasm
}
#else
uint8_t gui_log_add_move_ovl(uint8_t *ctx) __z88dk_fastcall
{
    uint8_t render = ctx[SPECTRUM_OVL_CTX_GUI_RENDER];
    const char *ply;
    const char *move;

    if (render & 0x80u) {
        gui_log_reserve_next_move_line((uint8_t)(render & 1u));
        return 1u;
    }
    if (render & 0x40u) {
#if defined(NETCHESSZX_SDCC_IY) && !defined(NETCHESSZX_HOST_TEST)
        gui_log_mark_last_move_ctx(ctx);
#else
        gui_log_mark_last_move((char)ctx[SPECTRUM_OVL_CTX_GUI_MOVE_PLY_LO],
                               (uint8_t)(render & 1u));
#endif
        return 1u;
    }
    ply =
        (const char *)((uint16_t)ctx[SPECTRUM_OVL_CTX_GUI_MOVE_PLY_LO] |
                       ((uint16_t)ctx[SPECTRUM_OVL_CTX_GUI_MOVE_PLY_HI] << 8));
    move =
        (const char *)((uint16_t)ctx[SPECTRUM_OVL_CTX_GUI_MOVE_TEXT_LO] |
                       ((uint16_t)ctx[SPECTRUM_OVL_CTX_GUI_MOVE_TEXT_HI] << 8));

    gui_log_add_move(ply, move, render);
    return 1u;
}
#endif

#if defined(NETCHESSZX_SDCC_IY) && !defined(NETCHESSZX_HOST_TEST)
typedef char gui_remove_layout[
    SPECTRUM_OVL_CTX_GUI_MOVE_PLY_LO == 0 && SPECTRUM_OVL_CTX_GUI_MOVE_PLY_HI == 1 &&
    SPECTRUM_OVL_CTX_GUI_RENDER == 4 && NETCHESSZX_MOVE_BLACK_OFFSET == 18 &&
    NETCHESSZX_MOVE_BLACK_TEXT_SIZE == 13 ? 1 : -1];

uint8_t gui_log_remove_last_move_ovl(uint8_t *ctx) __z88dk_fastcall __naked
{
    (void)ctx;
#asm
    ld e,(hl)
    inc hl
    ld d,(hl)
    ld a,d
    or e
    jr z,gui_remove_done
    ld a,(_move_line_count)
    or a
    jr z,gui_remove_done
    inc hl
    inc hl
    inc hl
    push hl                 ; read ctx[RENDER] after updating the log
    dec a
    bit 0,e
    jr z,gui_remove_locate
    ld (_move_line_count),a ; undoing White drops the whole row
gui_remove_locate:
    ld l,a
    push de
    call _move_line_at
    pop de
    push hl
    push de
    bit 0,e
    jr z,gui_remove_black
    call _clear_move_line
    jr gui_remove_cleared
gui_remove_black:
    ld de,18
    add hl,de
    ld b,13
    ld a,32
gui_remove_space:
    ld (hl),a
    inc hl
    djnz gui_remove_space
    ld (hl),0
gui_remove_cleared:
    pop de
    dec de
    ld (_last_ply_seen),de
    pop hl                  ; start of affected row
    pop de
    ld a,(de)
    or a
    call nz,_spectrum_render_move_at
gui_remove_done:
    ld l,1
    ret
#endasm
}
#else
static void gui_log_clear_black_move(char *line)
{
    uint8_t i;

    line += NETCHESSZX_MOVE_BLACK_OFFSET;
    for (i = 0u; i < NETCHESSZX_MOVE_BLACK_TEXT_SIZE; ++i) {
        *line++ = ' ';
    }
    *line = '\0';
}

uint8_t gui_log_remove_last_move_ovl(uint8_t *ctx) __z88dk_fastcall
{
    uint16_t ply = (uint16_t)ctx[SPECTRUM_OVL_CTX_GUI_MOVE_PLY_LO] |
                   ((uint16_t)ctx[SPECTRUM_OVL_CTX_GUI_MOVE_PLY_HI] << 8);
    char *line;

    if (ply == 0u || move_line_count == 0u) {
        return 1u;
    }

    if ((ply & 1u) == 0u) {
        line = move_line_at((uint8_t)(move_line_count - 1u));
        gui_log_clear_black_move(line);
    } else {
        --move_line_count;
        line = move_line_at(move_line_count);
        clear_move_line(line);
    }
    last_ply_seen = (uint16_t)(ply - 1u);
    if (ctx[SPECTRUM_OVL_CTX_GUI_RENDER] != 0u) {
        spectrum_render_move_at(line);
    }
    return 1u;
}
#endif
