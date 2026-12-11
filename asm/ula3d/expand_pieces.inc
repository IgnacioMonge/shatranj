; White-side ink and opacity are packed by the asset generator. On a set
; change, derive the black-side ink by inverting only the opaque pixels.
c3d_expand_pieces:
    ld a, (C3D_RES_SET)
    cp 3
    jr c, cep_valid_set
    xor a
cep_valid_set:
    inc a
cep_set_ready:
    ld hl, c3d_planes_ready
    cp (hl)
    ret z
    ld (hl), a
    dec a
    ld hl, c3d_piece_source
    ld de, c3d_sprite_dir
    ld bc, (c3d_piece_source_end - c3d_piece_source) / 2
    jr z, cep_set_source
    ld hl, c3d_piece_source_iso
    ld de, c3d_sprite_dir_iso
    ld bc, (c3d_piece_source_iso_end - c3d_piece_source_iso) / 2
    dec a
    jr z, cep_set_source
    ld hl, c3d_piece_source_esc
    ld de, c3d_sprite_dir_esc
    ld bc, (c3d_piece_source_esc_end - c3d_piece_source_esc) / 2
cep_set_source:
    ld (cse_dir + 1), de
    ld a, C3D_REQ_FULL              ; unchanged squares still need the new pieces
    ld (c3d_req), a
    ld de, c3d_planes
cep_invert:
    ld a, (hl)
    inc hl
    xor (hl)                       ; opaque ink becomes paper, and vice versa
    ld (de), a
    inc de
    ldi                            ; copy the opacity byte and count one pair
    jp pe, cep_invert
    ret
