draw_square_mark:
IFDEF NETCHESSZX_ULA_3D
    ld a, (next3d_mode)
    or a
    jp nz, c3d_store_mark
ENDIF
    call compute_square_bc
    ld a, b
    call compute_attr_base
    ld a, c
    add a, l
    ld l, a
    ld a, (hl)
    and 0x78
    ld d, a
    ld hl, board_theme_mark_inks
    ld a, (_netchesszx_board_theme_index)
    add a, l
    ld l, a
    jr nc, dsm_theme
    inc h
dsm_theme:
    ld a, (hl)
    or d
    call set_square_attr_2x2

    ; Save the lower half. Each half has C side rows and 8-C solid rows.
    ld a, b
    inc a
    call dsm_addr
    push hl
    ld a, b
    call dsm_addr
    ld de, 0x8001
    ld bc, 0x0107
    ld a, (tmp_attr)
    or a
    jr z, dsm_border
    ld de, 0xc003
    ld bc, 0x0206
dsm_border:
    call dsm_solid
    ld b, c
    call dsm_sides
    pop hl
    ld b, c
    call dsm_sides
    ld a, 8
    sub c
    ld b, a

dsm_solid:
    ld (hl), 0xff
    inc l
    ld (hl), 0xff
    dec l
    inc h
    djnz dsm_solid
    ret

dsm_addr:
    call compute_screen_base
    ld a, c
    add a, l
    ld l, a
    ret

dsm_sides:
    ld a, (hl)
    or d
    ld (hl), a
    inc l
    ld a, (hl)
    or e
    ld (hl), a
    dec l
    inc h
    djnz dsm_sides
    ret
