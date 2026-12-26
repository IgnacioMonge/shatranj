SECTION code_user

; The resident wrapper maps page 32 into slot 1 under DI. Bundle reads
; temporarily map slot 0, leaving this code and the asset buffers accessible.

INCLUDE "asm/next/extension_bank_layout.asm"

next_graphics_bank_init:
    call ngb_header_init
    call ngb_sprite_system_init
    call ngb_sprite_upload_set_current
    jp ngb_sprite_upload_common

; asset_set_index was normalized and stored by the resident ABI wrapper.
next_graphics_bank_set:
    ld a, (asset_set_index)
    add a, a
    ld e, a
    ld d, 0
    ld hl, ngb_piece_set_offsets
    add hl, de
    ld a, (hl)
    inc hl
    ld h, (hl)
    ld l, a
    ld bc, next_bundle_dat_offset
    add hl, bc
    ld de, asset_load_addr + asset_piece_offset
    ld bc, piece_sprite_set_size
    push ix
    push iy
    call next_copy_bundle
    call ngb_sprite_upload_set_current
ngb_success:
    pop iy
    pop ix
    ld hl, 1
    ret

ngb_piece_set_offsets:
    DW asset_piece_offset
    DW asset_load_size
    DW asset_load_size + piece_sprite_set_size

next_graphics_bank_about:
    push ix
    push iy
    call ngb_hide_sprites_resident
    ; ABOUT uses the original 256x192 Layer 2 surface.
    DEFB 0xed, 0x91, 0x70, 0
    DEFB 0xed, 0x91, 0x1c, 1
    DEFB 0xed, 0x91, 0x18, 0
    DEFB 0xed, 0x91, 0x18, 255
    DEFB 0xed, 0x91, 0x18, 0
    DEFB 0xed, 0x91, 0x18, 191
    ld hl, next_about_pal_offset
    ld de, next_palette_stage
    ld bc, 512
    call next_copy_bundle
    DEFB 0xed, 0x91, nextreg_palette_control, 0x10
    DEFB 0xed, 0x91, nextreg_palette_index, 0
    ld hl, next_palette_stage
    ld d, 0
    call ngb_palette_upload_pairs
    DEFB 0xed, 0x91, nextreg_layer2_bank, next_about_bank
    jp ngb_success

ngb_sprite_system_init:
    DEFB 0xed, 0x91, nextreg_sprite_transparency_index, next_sprite_transparency
    DEFB 0xed, 0x91, nextreg_palette_control, 0x20
    DEFB 0xed, 0x91, nextreg_palette_index, 0
    ld hl, next_sprite_pal_offset
    ld de, next_palette_stage
    ld bc, next_sprite_palette_size * 2 + next_ula_standard_palette_size
    call next_copy_bundle
    ld hl, next_palette_stage
    ld d, next_sprite_palette_size
    call ngb_palette_upload_pairs
    DEFB 0xed, 0x91, nextreg_palette_control, 0
    DEFB 0xed, 0x91, nextreg_palette_index, 192
    ld d, next_ula_standard_palette_size / 2
    call ngb_palette_upload_pairs
    ; Groups 0/1 mirror classic ULA colours; groups 2/3 are private board/menu
    ; colours. Keep ULA+ enabled for the whole application so theme changes do
    ; not leave the attribute file interpreted under a stale palette mode.
    ld a, nextreg_ula_control
    call nextreg_read
    or 0x08
    DEFB 0xed, 0x92, nextreg_ula_control
    ld a, nextreg_sprite_layer_system
    call nextreg_read
    or 0x01
    DEFB 0xed, 0x92, nextreg_sprite_layer_system
    jp ngb_hide_sprites_resident

; Copy the header to bank 5 page 11 (0x2000..0x27FF) through the existing 512-byte
; staging area so bank 7 page 14 stays free. Slot 0 is restored before each bundle
; read can service the UART.
ngb_header_init:
    ld hl, next_header_bundle_offset
    ld de, 0
    ld b, next_header_size / 512
ngb_header_chunk:
    push bc
    push hl
    push de
    ld de, next_palette_stage
    ld bc, 512
    call next_copy_bundle
    ld a, 0x50
    call nextreg_read
    DEFB 0xed, 0x91, 0x50, 11
    pop de
    ld hl, next_palette_stage
    ld bc, 512
    ldir
    DEFB 0xed, 0x92, 0x50
    pop hl
    inc h
    inc h
    pop bc
    djnz ngb_header_chunk

    DEFB 0xed, 0x91, nextreg_palette_control, 0x30
    DEFB 0xed, 0x91, nextreg_palette_index, 0
    ld hl, next_palette_stage + next_header_palette_offset - (next_header_size - 512)
    ld d, 13
    call ngb_palette_upload_pairs
    DEFB 0xed, 0x91, 0x6e, 0x20 + next_header_map_offset / 256
    DEFB 0xed, 0x91, 0x6f, 0x20
    DEFB 0xed, 0x91, 0x6c, 0
    DEFB 0xed, 0x91, 0x4c, 0
    DEFB 0xed, 0x91, 0x2f, 0
    DEFB 0xed, 0x91, 0x30, 0
    DEFB 0xed, 0x91, 0x31, 0
    DEFB 0xed, 0x91, 0x1c, 8
    DEFB 0xed, 0x91, 0x1b, 16
    DEFB 0xed, 0x91, 0x1b, 143
    DEFB 0xed, 0x91, 0x1b, 32
    DEFB 0xed, 0x91, 0x1b, 47
    DEFB 0xed, 0x91, 0x6b, 0xe1
    ret

ngb_palette_upload_pairs:
    ld bc, nextreg_select
    ld a, nextreg_palette_value_9
    out (c), a
    ld bc, nextreg_data
ngb_palette_upload_loop:
    ld a, (hl)
    out (c), a
    inc hl
    ld a, (hl)
    out (c), a
    inc hl
    dec d
    jr nz, ngb_palette_upload_loop
    ret

ngb_sprite_upload_set_current:
    ld a, (asset_set_index)
    ld h, a
    ld l, 0
    add hl, hl
    add hl, hl
    ld d, h
    ld e, l
    add hl, hl
    add hl, de
    ld de, next_sprite_offset
    add hl, de
    xor a
    ld d, next_sprite_pattern_count
    jr ngb_sprite_upload

ngb_sprite_upload_common:
    ld hl, next_common_sprite_offset
    ld a, next_common_sprite_pattern_base
    ld d, next_board_sprite_pattern_count
    call ngb_sprite_upload
    ld hl, next_marker_sprite_offset
    ld a, next_marker_sprite_pattern_base
    ld d, next_marker_sprite_pattern_count

ngb_sprite_upload:
    ld bc, sprite_slot_port
    out (c), a
ngb_sprite_pattern_loop:
    push de
    push hl
    ld de, next_sprite_stage
    ld bc, 256
    call next_copy_bundle
    pop hl
    inc h
    push hl
    ld hl, next_sprite_stage
    ld bc, sprite_pattern_port
    otir
    pop hl
    pop de
    dec d
    jr nz, ngb_sprite_pattern_loop
    ret
