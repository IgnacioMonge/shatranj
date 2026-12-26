draw_board_clean:
    ld hl, render_skip_clear
    inc (hl)
    push hl
    call draw_board
    pop hl
    dec (hl)
    ret

INCLUDE "asm/ula/board_2d.inc"

draw_one_board_square:
    cp '.'
    jr nz, dobs_piece_ready
    ld a, ' '
dobs_piece_ready:
    ld (piece_char), a
IFDEF NETCHESSZX_ULA_3D
    ld a, (next3d_mode)
    or a
    jp nz, c3d_store_piece
ENDIF
    call square_parity
    jr z, dobs_light
    ld a, (_netchesszx_board_dark_attr)
    jr dobs_attr
dobs_light:
    ld a, (_netchesszx_board_light_attr)
dobs_attr:
    ld d, a
    call compute_square_bc
    ld a, d
    call set_square_attr_2x2
    ld a, (render_skip_clear)
    cp RENDER_ATTRS_ONLY
    ret z
    ld a, (piece_char)
    cp ' '
    jp nz, draw_piece_sprite_16x16
    ld a, (render_skip_clear)
    or a
    ret nz
    jp clear_square_pixels_2x2


