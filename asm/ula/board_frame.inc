square_parity:
    ld a, (board_row)
    ld d, a
    ld a, (board_col)
    add a, d
    and 1
    ret

draw_board_frame:
    ld hl, ula_screen_board_top_m1 + 0x700
    call draw_board_hline
    ld hl, ula_screen_board_bottom
    call draw_board_hline

    ; Each ULA row keeps the two border bytes 17 columns apart.
    ld hl, ula_screen_board_top + NETCHESSZX_GAME_BOARD_LEFT_COL - 1
    ld b, 128
dbf_scan:
    set 0, (hl)
    ld c, l
    ld a, l
    add a, 17
    ld l, a
    set 7, (hl)
    ld l, c
    call pixel_down_hl
    djnz dbf_scan
    ret

draw_board_hline:
    ld a, NETCHESSZX_GAME_BOARD_LEFT_COL - 1
    add a, l
    ld l, a
    ld a, (hl)
    or 0x01
    ld (hl), a
    inc l
    ld b, 16
dbh_mid:
    ld (hl), 0xff
    inc l
    djnz dbh_mid
    ld a, (hl)
    or 0x80
    ld (hl), a
    ret
