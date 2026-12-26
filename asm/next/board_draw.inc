
defc BOARD_2D_NEXT = 1
INCLUDE "asm/ula/board_2d.inc"

draw_one_board_square:
    cp '.'
    jr nz, dobs_piece_ready
    ld a, ' '
dobs_piece_ready:
    ld (piece_char), a
IFDEF NETCHESSZX_NEXT_EXTENSION
    ld a, (next3d_mode)
    or a
    jr z, dobs_2d
    call next_square_sprite_slot
    ld e, a
    ld d, 0
    ld hl, next3d_cache
    add hl, de
    ld a, (piece_char)
    ld (hl), a
    ld de, 64
    add hl, de
    ld (hl), 0
    ld a, 1
    ld (next3d_cache_dirty), a
    ret
dobs_2d:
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
    push de
    push bc
    call clear_square_pixels_2x2
    pop bc
    pop de
    ld a, d
    call set_square_attr_2x2
    call next_marker_release_current_square
    call next_draw_board_square_sprite

    ld a, (piece_char)
    cp ' '
    jr z, next_hide_square_sprite
    ld a, (piece_char)
    jr next_draw_piece_sprite_16x16

next_draw_piece_sprite_16x16:
    call next_piece_pattern_for_char
    jr c, next_hide_square_sprite
    ld (tmp_char), a
    call next_square_sprite_slot
    ld hl, piece_slot_squares
    call next_find_or_alloc_slot
    ret c
    add a, NEXT_PIECE_SPRITE_SLOT_BASE
    ld bc, NEXT_SPRITE_SLOT_PORT
    out (c), a
    call next_write_square_sprite_xy
    ld a, (tmp_char)
    or NEXT_SPRITE_VISIBLE
    out (c), a
    ret

next_hide_square_sprite:
    call next_square_sprite_slot
    ld hl, piece_slot_squares
    call next_find_slot
    ret c
    ld (hl), NEXT_EMPTY_SLOT
    add a, NEXT_PIECE_SPRITE_SLOT_BASE
    jp next_hide_hardware_sprite

next_draw_board_square_sprite:
    call next_square_sprite_slot
    add a, NEXT_BOARD_SPRITE_SLOT_BASE
    ld bc, NEXT_SPRITE_SLOT_PORT
    out (c), a
    call next_write_square_sprite_xy
    call square_parity
    ld e, a
    ld a, (_netchesszx_board_theme_index)
    add a, a
    add a, e
    add a, NEXT_BOARD_PATTERN_BASE
    or NEXT_SPRITE_VISIBLE
    out (c), a
    ret

INCLUDE "asm/next/board_hints_next_view.inc"

next_marker_set_mark_current_square:
    ld a, (mark_mode)
    or a
    ld a, NEXT_MARKER_FLAG_MARK
    jr z, next_marker_or_current_square
    or NEXT_MARKER_FLAG_SELECTED

next_marker_or_current_square:
    ld (tmp_char), a
IFDEF NETCHESSZX_NEXT_EXTENSION
    ld a, (next3d_mode)
    or a
    jr z, nmos_2d
    call next_square_sprite_slot
    ld e, a
    ld d, 0
    ld hl, next3d_cache + 64
    add hl, de
    ld a, (tmp_char)
    or (hl)
    ld (hl), a
    ld a, 1
    ld (next3d_cache_dirty), a
    ret
nmos_2d:
ENDIF
    call next_square_sprite_slot
    ld hl, marker_slot_squares
    call next_find_or_alloc_slot
    ret c

    ld de, 32                       ; flags follow the marker slots
    add hl, de
    ld e, a
    ld a, (tmp_char)
    or (hl)
    ld (hl), a
    ld d, a
    ld a, e
    add a, NEXT_MARKER_SPRITE_SLOT_BASE
    ld bc, NEXT_SPRITE_SLOT_PORT
    out (c), a
    call next_write_square_sprite_xy
    ; Flags 1..3 select hint, cursor or both. Selection overrides them.
    ld a, d
    cp NEXT_MARKER_FLAG_SELECTED
    jr c, nmuf_pattern_ready
    ld a, NEXT_MARKER_FLAG_SELECTED
nmuf_pattern_ready:
    add a, NEXT_MARKER_PATTERN_BASE + NEXT_SPRITE_VISIBLE - 1
    out (c), a
    ret

next_marker_release_current_square:
    call next_square_sprite_slot
    ld hl, marker_slot_squares
    call next_find_slot
    ret c
    ld (hl), NEXT_EMPTY_SLOT
    ld de, 32
    add hl, de
    ld (hl), 0
    add a, NEXT_MARKER_SPRITE_SLOT_BASE
    jr next_hide_hardware_sprite

next_find_or_alloc_slot:
    ld d, a
    push hl
    call next_find_slot
    pop bc
    ret nc
    ld h, b
    ld l, c
    ld a, NEXT_EMPTY_SLOT
    call next_find_slot
    ret c
    ld (hl), d
    ret

; A = square or empty sentinel, HL = table. Return A = index, HL = slot.
next_find_slot:
    ld bc, 32
    cpir
    jr z, nfs_found
    scf
    ret
nfs_found:
    dec hl
    ld a, 31
    sub c
    ret

next_hide_hardware_sprite:
    ld bc, NEXT_SPRITE_SLOT_PORT
    out (c), a
    ld bc, NEXT_SPRITE_ATTR_PORT
    xor a
    out (c), a
    out (c), a
    out (c), a
    out (c), a
    ret

next_write_square_sprite_xy:
    ld bc, NEXT_SPRITE_ATTR_PORT
    ld a, (board_col)
    add a, a
    add a, a
    add a, a
    add a, a
    add a, NEXT_SPRITE_X_BASE
    out (c), a
    ld a, (board_row)
    add a, a
    add a, a
    add a, a
    add a, a
    add a, NEXT_SPRITE_Y_BASE
    out (c), a
    xor a
    out (c), a
    ret

_spectrum_next_sprites_hide_all:
    ld d, 0
next_hide_all_loop:
    ld a, d
    call next_hide_hardware_sprite
    inc d
    ld a, d
    cp 128
    jr nz, next_hide_all_loop

next_sprite_tables_reset:
    ld hl, piece_slot_squares
    ld b, 64
    ld a, NEXT_EMPTY_SLOT
nstr_slots_loop:
    ld (hl), a
    inc hl
    djnz nstr_slots_loop
    ld b, 32
    xor a
nstr_flags_loop:
    ld (hl), a
    inc hl
    djnz nstr_flags_loop
    ret

next_square_sprite_slot:
    ld a, (board_row)
    add a, a
    add a, a
    add a, a
    ld d, a
    ld a, (board_col)
    add a, d
    ret

next_piece_pattern_for_char:
    ld c, 0
    cp 'a'
    jr c, npp_upper_ready
    sub 32
    ld c, 6
npp_upper_ready:
    ld (tmp_char), a
    ld hl, psfc_piece_chars
    ld b, 6
npp_match:
    cp (hl)
    jr z, npp_found
    inc hl
    djnz npp_match
    scf
    ret
npp_found:
    ld a, 6
    sub b
    add a, c
    or a
    ret

