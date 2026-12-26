draw_board:
    ld hl, (board_ptr)
    xor a
; A = square 0..63, row * 8 + column; HL = its piece.
board_piece_loop:
    push hl
    push af
    ld c, a
    and 7
    ld (board_col), a
    xor c
    rrca
    rrca
    rrca
    ld (board_row), a
    ld a, (hl)
    call draw_board_square_view
    pop af
    pop hl
    inc hl
    inc a
    cp 64
    jr c, board_piece_loop
    ret

INCLUDE "asm/ula/board_frame.inc"

restore_board_frame_attrs:
IFDEF NETCHESSZX_ULA_3D
    ld a, (next3d_mode)
    or a
    ret nz
rbfa_2d:
ENDIF
    ; ABOUT asset leaves only frame bits in the right/bottom border bytes.
    call board_light_line_attr
    ld (tmp_attr), a
    ld a, NETCHESSZX_GAME_BOARD_TOP_ROW - 1
    call restore_board_attr_hline
    ld a, NETCHESSZX_GAME_BOARD_TOP_ROW + 16
    call restore_board_attr_hline
    ld hl, ula_attr_board_top
    ld a, NETCHESSZX_GAME_BOARD_LEFT_COL - 1
    add a, l
    ld l, a
    ld b, 16
    ld a, (tmp_attr)
rbfa_side_loop:
    ld (hl), a
    ld de, 17
    add hl, de
    ld (hl), a
    ld de, 15
    add hl, de
    djnz rbfa_side_loop
    ret

restore_board_attr_hline:
    call compute_attr_base
    ld a, NETCHESSZX_GAME_BOARD_LEFT_COL - 1
    add a, l
    ld l, a
    ld b, 18
    ld a, (tmp_attr)
rbah_loop:
    ld (hl), a
    inc hl
    djnz rbah_loop
    ret

board_light_line_attr:
IFDEF BOARD_2D_NEXT
    ld a, (_netchesszx_board_theme_index)
    or a
    jr z, blla_classic
    ld a, NEXT_BOARD_COORD_LINE_ATTR
    ret
blla_classic:
ENDIF
    ld a, (_netchesszx_board_light_attr)
    ld d, a
    and 0x40
    ld e, a
    ld a, d
    and 0x38
    rrca
    rrca
    rrca
    or e
    ret

clear_square_pixels_2x2:
    ld e, c
    ld c, b
    ld d, 2
csp_row_loop:
    ld a, c
    call compute_screen_base
    ld a, e
    add a, l
    ld l, a
    ld b, 8
    xor a
csp_scan_loop:
    ld (hl), a
    inc l
    ld (hl), a
    dec l
    inc h
    djnz csp_scan_loop
    inc c
    dec d
    jr nz, csp_row_loop
    ret

set_square_attr_2x2:
    ld d, a
    ld a, b
    call compute_attr_base
    ld a, c
    add a, l
    ld l, a
    ld a, d
    ld (hl), a
    inc hl
    ld (hl), a
    ld de, 31
    add hl, de
    ld (hl), a
    inc hl
    ld (hl), a
    ret
