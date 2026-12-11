clear_board_coords:
    ld a, NETCHESSZX_GAME_BOARD_TOP_ROW - 1
    call compute_screen_base
    ld a, NETCHESSZX_GAME_BOARD_LEFT_COL - 1
    add a, l
    ld e, a
    ld d, h
    ld c, 17
    call clear_pixels_8

    ld a, NETCHESSZX_GAME_BOARD_TOP_ROW
    call compute_screen_base
    ld a, NETCHESSZX_GAME_BOARD_LEFT_COL - 1
    add a, l
    ld l, a
    ld b, 128
cbc_rank_scan:
    ld (hl), 0
    call pixel_down_hl
    djnz cbc_rank_scan
    ret

; Cell i gets file index i (7 - i flipped) and rank index file xor 7;
; board_col/board_row end at 8 as the separate loops left them.
draw_board_coords:
    call board_light_line_attr
    ld (current_attr), a
    xor a

coord_loop:
    ld (board_col), a
    ld (board_row), a
    cp 8
    ret nc
    ld b, a
    ld a, (_spectrum_gui_board_flipped)
    or a
    ld a, b
    jr z, coord_draw
    xor 7
coord_draw:
    push af
    call draw_file_letter_centered
    pop af
    xor 7
    call draw_rank_digit_centered
    ld a, (board_col)
    inc a
    jr coord_loop

; A = rank pattern index (0-7, '1'-'8').
draw_rank_digit_centered:
    push af

    ld a, (board_row)
    add a, a
    add a, NETCHESSZX_GAME_BOARD_TOP_ROW
    call compute_attr_base
    ld a, NETCHESSZX_GAME_BOARD_LEFT_COL - 1
    add a, l
    ld l, a
    ld a, (current_attr)
    ld (hl), a
    ld de, 32
    add hl, de
    ld (hl), a

    pop af
    ld hl, rank_digit_patterns
    call coord_sprite_ptr
    ld a, (board_row)
    add a, a
    add a, a
    add a, a
    add a, a
    add a, NETCHESSZX_GAME_BOARD_TOP_ROW * 8 + 5
    ld c, NETCHESSZX_GAME_BOARD_LEFT_COL - 1
    jp blit_5_scanlines

coord_sprite_ptr:
    ld e, a
    add a, a
    add a, a
    add a, e
    ld e, a
    ld d, 0
    add hl, de
    ex de, hl
    ret

; A = file pattern index (0-7, 'A'-'H').
draw_file_letter_centered:
    push af

    ld hl, ula_attr_board_top_m1
    ld a, (board_col)
    add a, a
    add a, NETCHESSZX_GAME_BOARD_LEFT_COL
    ld c, a
    add a, l
    ld l, a
    ld a, (current_attr)
    ld (hl), a

    pop af
    ld hl, file_letter_patterns
    call coord_sprite_ptr
    ld hl, ula_screen_board_top_m1 + 0x0100
    ld a, c
    add a, l
    ld l, a
    ld b, 5
dflc_loop:
    ld a, (de)
    inc de
    rrca
    rrca
    rrca
    rrca
    srl a
    ld (hl), a
    jr nc, dflc_no_carry
    inc l
    set 7, (hl)
    dec l
dflc_no_carry:
    inc h
    djnz dflc_loop
    ret

; Invert board_row/board_col in place. Used to paint the logical cell at
; its flipped display square and then restore the loop counters.
flip_board_row_col:
    ld a, 7
    ld hl, board_row
    sub (hl)
    ld (hl), a
    ld a, 7
    ld hl, board_col
    sub (hl)
    ld (hl), a
    ret

; A = piece at the current logical board_row/board_col. Honor flip so a
; full-board blit never appears in the unflipped orientation first.
draw_board_square_view:
    ld c, a
    ld a, (_spectrum_gui_board_pieces_visible)
    or a
    jr nz, dbsv_piece_ready
    ld c, ' '
dbsv_piece_ready:
    ld a, (_spectrum_gui_board_flipped)
    or a
    ld a, c
    jp z, draw_one_board_square
    push bc
    call flip_board_row_col
    pop bc
    ld a, c
    call draw_one_board_square
    jp flip_board_row_col

