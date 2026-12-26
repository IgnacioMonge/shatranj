#include "spectrum/ui/interaction.h"
#include "spectrum/app/ux_ports.h"
#include "spectrum/ui/board_view.h"
#include "common/space/space.h"

/* Capture the ID once: z88dk -SO3 miscompiles repeated global byte casts.
   This also keeps the Shatranj coordinate conversion in one small adapter. */
static void redraw_cell(space_cell_t cell) NETCHESSZX_FASTCALL
{
    spectrum_gui_redraw_square((uint8_t)cell, (uint8_t)(cell >> 8));
}
/* Arguments below are side-effect-free IDs. */
#define MARK(cell, selected) spectrum_gui_mark_cursor((uint8_t)(cell), (uint8_t)((cell) >> 8), (selected))

/* Row in the low byte, column in the high one. */
static space_cell_t cell_cursor;
static space_cell_t selected_position;

void cursor_home(uint16_t square) NETCHESSZX_FASTCALL
{
    cell_cursor = square;
    selected_position = SPACE_CELL_NONE;
}

void cursor_refresh(void)
{
    redraw_cell(cell_cursor);
}

void cursor_request_hints(void)
{
    if (selected_position != SPACE_CELL_NONE) {
        movement_hints_show(selected_position);
    }
}

#ifndef BOARD_CURSOR_ASM
#if defined(NETCHESSZX_SDCC_IY) && !defined(NETCHESSZX_HOST_TEST)
#define BOARD_CURSOR_ASM 1
#else
#define BOARD_CURSOR_ASM 0
#endif
#endif

#if BOARD_CURSOR_ASM
typedef char board_cursor_check[
    SPACE_CELL_NONE == 0xffffu && sizeof(selected_position) == 2u &&
    UX_MOVE_FAILED == 0u && UX_MOVE_REJECTED == 1u &&
    UX_MOVE_EDITING == 3u ? 1 : -1];

/* The #else C in Z80: cursor_hide, cursor_show, cursor_move and
   spectrum_ux_board_activate share cursor_redraw_square and the MARK and
   none-selected tails. selected_position is read and written at the same
   points around every call as the C does: move intents re-enter cursor_hide. */
void cursor_hide(void) __naked
{
#asm
    PUBLIC _cursor_show
    PUBLIC _cursor_move
    PUBLIC _spectrum_ux_board_activate
    ld hl,(_cell_cursor)
    push hl
    call _movement_hints_clear
    call _spectrum_gui_clear_cursor_coords
    ld hl,(_selected_position)
    ld a,h
    and l
    inc a
    jr z,bcur_hide_cell                 ; none selected: A = 0, redraw the cell
    call _redraw_cell
    pop de
    push de
    ld hl,(_selected_position)
    xor a
    sbc hl,de
    jr nz,bcur_hide_cell                ; A = 0: another cell, redraw it
    inc a
bcur_hide_cell:
    pop hl
    or a
    call z,_redraw_cell
bcur_none:                              ; nothing selected (0xffff)
    ld hl,0xffff
    ld (_selected_position),hl
    ret

_cursor_move:                           ; L = key, 0x81..0x84
    push hl
    call _spectrum_ux_can_navigate
    ld a,l
    or a
    pop hl
    ret z
    push hl
    call _spectrum_gui_is_board_flipped
    pop de
    ld a,e
    sub 0x81                            ; 0 up, 1 down, 2 left, 3 right
    inc l
    dec l
    jr z,bcur_direction
    xor 1
bcur_direction:
    ld de,(_cell_cursor)                ; DE = old
    ld hl,_cell_cursor
    rra                                 ; carry = forward, kept up to the jr c
    bit 0,a
    jr z,bcur_axis
    inc hl                              ; the column
bcur_axis:
    ld a,(hl)
    inc a
    jr c,bcur_step
    dec a
    dec a
bcur_step:
    bit 3,a                             ; 8 or 0xff: off the board
    ret nz
    ld (hl),a
    ld hl,(_cell_cursor)
    push hl                             ; next
    ex de,hl
    call bcur_redraw_square             ; cursor_redraw_square(old)
    call _cursor_request_hints
    call _spectrum_ux_move_pending
    pop de                              ; DE = next
    ld a,h
    or l
    ret nz
    ld hl,(_selected_position)
    sbc hl,de                           ; carry clear from or l
    jr z,bcur_mark_sel                  ; mark next, selected
    jr bcur_show_cell                   ; mark next, unselected

_cursor_show:
    call _spectrum_ux_can_navigate
    ld a,l
    or a
    ret z
    ld de,(_cell_cursor)
    ld hl,(_selected_position)
    or a
    sbc hl,de
    jr z,bcur_mark_sel                  ; mark cell, selected
    add hl,de
    ld a,h
    and l
    inc a
    jr z,bcur_show_cell
    push de
    ex de,hl
    call bcur_mark_sel                  ; mark the selection, selected
    pop de
bcur_show_cell:
    xor a                               ; mark DE, unselected
    jr bcur_mark

bcur_redraw_square:                     ; cursor_redraw_square(HL)
    push hl
    call _redraw_cell
    call _spectrum_ux_local_turn
    pop de
    ld a,l
    or a
    ret z
    ld hl,(_selected_position)
    sbc hl,de                           ; carry clear from or a
    ret nz
bcur_mark_sel:                          ; mark DE, selected
    ld a,1
bcur_mark:                              ; mark_cursor(E, D, A); the callee pops them
    push af
    inc sp
    push de
    call _spectrum_gui_mark_cursor
    ret

_spectrum_ux_board_activate:
    ld de,(_cell_cursor)
    ld hl,(_selected_position)
    ld a,h
    and l
    inc a
    jr nz,bact_selected
    push de
    ex de,hl
    call _spectrum_ux_selectable        ; HL = the cell word
    pop de
    ld a,l
    or a
    jr z,bact_notice
bact_select:
    ld (_selected_position),de
    push de
    call _cursor_request_hints
    call _cursor_show
    pop de
bact_notice:
    ex de,hl
    call _spectrum_ux_selection_notice
bact_one:
    ld l,1
    ret
bact_selected:
    or a
    sbc hl,de
    jr z,bact_deselect
    push de
    ex de,hl
    call _spectrum_ux_selectable
    pop de
    ld a,l
    or a
    jr z,bact_send
    push de
    call _movement_hints_clear
    ld hl,(_selected_position)
    call _redraw_cell
    pop de
    jr bact_select
bact_deselect:
    push de
    call _movement_hints_clear
    call bcur_none
    pop hl
    call _redraw_cell
bact_show:
    call _cursor_show
    jr bact_one
bact_send:
    ld hl,(_selected_position)
    push de                             ; to = cell
    push hl                             ; from = selected
    call _spectrum_ux_move_intent
    pop af
    pop af
    ld a,l
    cp 3                                ; editing
    jr z,bact_one
    or a                                ; failed: return 0
    ret z
    dec a                               ; rejected
    ld hl,(_selected_position)
    jr nz,bact_accept
    call bcur_redraw_square
    call _cursor_request_hints
    jr bact_show
bact_accept:
    call _redraw_cell
    call bcur_none
    jr bact_show
#endasm
}
#else
static void cursor_redraw_square(space_cell_t cell) NETCHESSZX_FASTCALL
{
    redraw_cell(cell);
    if (spectrum_ux_local_turn() && selected_position == cell) {
        MARK(cell, 1u);
    }
}

void cursor_hide(void)
{
    space_cell_t cell = cell_cursor;
    movement_hints_clear();
    spectrum_gui_clear_cursor_coords();
    if (selected_position != SPACE_CELL_NONE) {
        redraw_cell(selected_position);
        if (selected_position != cell) {
            redraw_cell(cell);
        }
    } else {
        redraw_cell(cell);
    }
    selected_position = SPACE_CELL_NONE;
}

void cursor_show(void)
{
    space_cell_t cell;
    if (!spectrum_ux_can_navigate()) {
        return;
    }
    cell = cell_cursor;
    if (selected_position == cell) {
        MARK(cell, 1u);
        return;
    }
    if (selected_position != SPACE_CELL_NONE) {
        MARK(selected_position, 1u);
    }
    MARK(cell, 0u);
}

void cursor_move(uint8_t key) NETCHESSZX_FASTCALL
{
    space_cell_t old = cell_cursor;
    space_cell_t next;
    uint8_t direction;
    uint8_t coord;
    if (!spectrum_ux_can_navigate()) {
        return;
    }
    /* 0 up, 1 down, 2 left, 3 right, as seen on the screen. */
    direction = (uint8_t)(key - 0x81u);
    if (spectrum_gui_is_board_flipped()) {
        direction ^= 1u;
    }
    coord = (direction & 2u) ? (uint8_t)(old >> 8) : (uint8_t)old;
    coord = (direction & 1u) ? (uint8_t)(coord + 1u) : (uint8_t)(coord - 1u);
    if (coord > 7u) {
        return;
    }
    next = (direction & 2u) ?
        (space_cell_t)((old & 0x00ffu) | ((uint16_t)coord << 8)) :
        (space_cell_t)((old & 0xff00u) | coord);
    cell_cursor = next;
    cursor_redraw_square(old);
    cursor_request_hints();
    if (spectrum_ux_move_pending() == 0u) {
        MARK(next, (uint8_t)(selected_position == next));
    }
}

uint8_t spectrum_ux_board_activate(void)
{
    space_cell_t cell = cell_cursor;
    uint8_t move_rc;
    if (selected_position == SPACE_CELL_NONE) {
        if (!spectrum_ux_selectable(cell)) {
            spectrum_ux_selection_notice(cell);
            return 1u;
        }
    } else {
        if (selected_position == cell) {
            movement_hints_clear();
            selected_position = SPACE_CELL_NONE;
            redraw_cell(cell);
            cursor_show();
            return 1u;
        }
        if (!spectrum_ux_selectable(cell)) {
            goto send_move;
        }
        movement_hints_clear();
        redraw_cell(selected_position);
    }
    selected_position = cell;
    cursor_request_hints();
    cursor_show();
    spectrum_ux_selection_notice(cell);
    return 1u;

send_move:
    move_rc = spectrum_ux_move_intent(selected_position, cell);
    if (move_rc == UX_MOVE_EDITING) {
        return 1u;
    }
    if (move_rc == UX_MOVE_FAILED) {
        return 0u;
    }
    if (move_rc == UX_MOVE_REJECTED) {
        cursor_redraw_square(selected_position);
        cursor_request_hints();
        cursor_show();
        return 1u;
    }
    redraw_cell(selected_position);
    selected_position = SPACE_CELL_NONE;
    cursor_show();
    return 1u;
}
#endif

#ifdef NETCHESSZX_HOST_TEST
uint16_t spectrum_ux_cursor_position(void)
{
    space_cell_t cell = cell_cursor;
    return (uint16_t)((uint8_t)cell * 8u + (cell >> 8));
}

uint16_t spectrum_ux_selected_position(void)
{
    return selected_position == SPACE_CELL_NONE ? 0xffffu :
        (uint16_t)((uint8_t)selected_position * 8u + (selected_position >> 8));
}
#endif
