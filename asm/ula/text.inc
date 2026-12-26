draw_char64_at_tmp:
    call draw_char64_pixels_at_tmp
    ld a, (tmp_row)
    call attr_cell_for_tmpcol
    ld a, (current_attr)
    ld (hl), a
    ret

draw_text64_line_attr_fast:
    call draw_text64_line_prepare
    call draw_text64_line_fill_attr
    jr draw_text64_line_pixels_prepared

draw_text64_line_pixels_fast:
    call draw_text64_line_prepare
    jr draw_text64_line_pixels_prepared

draw_text64_line_prepare:
    ld (text_ptr), hl
    ld a, b
    ld (tmp_row), a
    ld a, c
    ld (tmp_col), a
    ld a, d
    ld (tmp_char), a
    ret

draw_text64_line_fill_attr:
    ld a, (tmp_row)
    call attr_cell_for_tmpcol
    ld a, (tmp_char)
    ld b, a
    ld a, (current_attr)
dt64laf_loop:
    ld (hl), a
    inc hl
    djnz dt64laf_loop
    ret

draw_text64_line_pixels_prepared:
    xor a
    call screen_at_tmp
    ex de, hl
    ld hl, (text_ptr)
    ld a, (tmp_col)
    rra
    jr nc, dst64_col_loop
    xor a
    jr dst64_have_left

; Render one byte column (two half-width glyphs across 8 scans) per pass over
; the text so each character's packed 3-byte glyph is addressed once.
dst64_col_loop:
    ld a, (hl)
    or a
    jr z, dst64_have_left
    inc hl
dst64_have_left:
    ld c, a
    ld a, (hl)
    or a
    jr z, dst64_have_pair
    inc hl
dst64_have_pair:
    push hl
    ld b, a
    sub 33
    cp 94
    jr c, dst64_nonblank
    ld a, c
    sub 33
    cp 95
    jr c, dst64_nonblank
    xor a
    ld b, 8
dst64_blank_col:
    ld (de), a
    inc d
    djnz dst64_blank_col
    jr dst64_next_col

dst64_nonblank:
    ld a, b
    sub 33
    cp 94
    ld hl, font_packed
    call c, dst64_glyph_ptr
    push hl
    ld a, c
    sub 33
    cp 94
    ld hl, font_packed
    jr z, dst64_left_swatch
    call c, dst64_glyph_ptr
    jr dst64_emit_col
dst64_left_swatch:
    ld hl, dst64_swatch_packed
dst64_emit_col:
    pop bc
    xor a
    ld (de), a
    inc d
    ld a, 3
dst64_scan_pair:
    push af
    ld a, (bc)
    inc bc
    push bc
    ld b, a
    ld c, (hl)
    inc hl
    push hl
    ; Even scanline: high nibbles of C (left) and B (right).
    ld a, c
    rrca
    rrca
    rrca
    rrca
    call dst64_lut
    xor c
    and 0xf0
    xor c
    ld c, a
    ld a, b
    rrca
    rrca
    rrca
    rrca
    call dst64_lut
    xor c
    and 0x0f
    xor c
    ld (de), a
    inc d
    ; Odd scanline: low nibbles of C (left) and B (right).
    ld a, c
    call dst64_lut
    and 0xf0
    ld c, a
    ld a, b
    call dst64_lut
    and 0x0f
    or c
    ld (de), a
    inc d
    pop hl
    pop bc
    pop af
    dec a
    jr nz, dst64_scan_pair
    xor a
    ld (de), a
    inc d
dst64_next_col:
    ld a, d
    sub 8
    ld d, a
    inc e
    pop hl
    ld a, (tmp_char)
    dec a
    ld (tmp_char), a
    jp nz, dst64_col_loop
    ret

; A = ch - 33 (0..93). Returns HL = font_packed + (A + 1) * 3. Keeps BC, DE.
dst64_glyph_ptr:
    inc a
    ld l, a
    ld h, 0
    add hl, hl
    add a, l
    ld l, a
    jr nc, dst64_gp_no_carry
    inc h
dst64_gp_no_carry:
    ld a, font_packed & 0xff
    add a, l
    ld l, a
    ld a, font_packed / 256
    adc a, h
    ld h, a
    ret

; A low nibble -> font_lut[A & 0x0f]. Keeps BC, DE; clobbers HL.
dst64_lut:
    and 0x0f
    add a, font_lut & 0xff
    ld l, a
    adc a, font_lut / 256
    sub l
    ld h, a
    ld a, (hl)
    ret

; Six scans of 0xff (masked to 0xf0 on the left nibble) for char 127 swatches.
dst64_swatch_packed:
    DEFB 0x99, 0x99, 0x99

draw_char64_pixels_at_tmp:
    ; font_scanline preserves BC. Keep the character in C and the write mask in B.
    push bc
    ld c, a
    xor a
    ld (tmp_scan), a
    call screen_at_tmp
    ld a, (tmp_col)
    rra
    sbc a, a
    xor 0xf0
    ld b, a
    xor a
    call dc64_merge
dc64_scan:
    push hl
    ld a, c
    call font_scanline
    pop hl
    call dc64_merge
    ld a, (tmp_scan)
    inc a
    ld (tmp_scan), a
    cp 6
    jr nz, dc64_scan
    xor a
    call dc64_merge
    pop bc
    ret

dc64_merge:
    xor (hl)
    and b
    xor (hl)
    ld (hl), a
    inc h
    ret

draw_input_cursor_at_tmp:
    ld a, 7
    call screen_at_tmp
    ld a, (tmp_col)
    and 1
    ld b, 0xf0
    jr z, dict_apply
    ld b, 0x0f
dict_apply:
    ld a, (hl)
    or b
    ld (hl), a
    ret

; A = scanline (0-7) in cell row tmp_row; HL = its byte at tmp_col / 2.
; Clobbers A, E.
screen_at_tmp:
    ld e, a
    ld a, (tmp_row)
    add a, a
    add a, a
    add a, a
    add a, e

; A = absolute pixel Y; HL = its byte at tmp_col / 2.
pixel_at_tmpcol:
    call compute_pixel_base

; L += tmp_col / 2 (callers' L never carries into H).
tmpcol_add_l:
    ld a, (tmp_col)
    srl a
    add a, l
    ld l, a
    ret

draw_ikkle_text_abs_y:
    ld a, c
    ld (tmp_col), a
    ld a, b
    jr dita_start

; Cell-row entry: absolute Y = tmp_row * 8 + tmp_scan, column tmp_col.
draw_ikkle_text_at:
    ld a, (tmp_scan)
    ld b, a
    ld a, (tmp_row)
    add a, a
    add a, a
    add a, a
    add a, b

dita_start:
    ld (tmp_scan), a
    ; Attribute bit 7 (never FLASH for text) asks for double height: every
    ; glyph row is drawn twice and the clear/attr spans cover eight lines.
    ld a, (current_attr)
    rlca
    and 1
    ld (ikkle_tall), a
    ld a, (current_attr)
    and 0x7f
    ld (current_attr), a

dita_loop:
    ld a, (tmp_col)
    cp 64
    jr nc, dita_done

    ld a, (hl)
    or a
    jr z, dita_done
    push hl
    push af
    call ikkle_attr_abs_cell
    pop af
    cp 33
    jr c, dita_chk_clear
    cp 128
IFDEF NETCHESSZX_NEXT
    ; Next draws in the extension bank, separate from the timer.
    jr nc, dita_chk_clear
    cp 96
    jr c, dita_no_fold
    sub 32
dita_no_fold:
    sub 32
    add a, a
    ld e, a
    ld d, 0
    ld hl, timer_ikkle_packed
    add hl, de
    ld d, (hl)
    inc hl
    ld e, (hl)
    jr dita_blit_de
dita_chk_clear:
    ld a, (render_skip_clear)
    or a
    jr nz, dita_space
    ld de, 0
dita_blit_de:
    ld a, (tmp_scan)
    call pixel_at_tmpcol
    ; Shift the two packed bytes (E, D) through A, high nibble of D first.
    ld (piece_row), de
ELSE
    jr c, dita_pack
dita_chk_clear:
    ld a, (render_skip_clear)
    or a
    jr nz, dita_space
dita_pack:
    ; Four rows on the stack, private even while the menu uses the timer strip.
    push hl
    push hl
    ld hl, 0
    add hl, sp
    ex de, hl
    push de
    call tr_pack_glyph
    pop de
    ld a, (tmp_scan)
    call pixel_at_tmpcol
ENDIF
    ld b, 4
    ld a, (tmp_col)
    rra
    sbc a, a
    xor 0xf0
    ld c, a
dita_four:
IFDEF NETCHESSZX_NEXT
    push hl
    ld hl, piece_row
    xor a
    rld
    inc hl
    rld
    pop hl
    ld d, a
    rlca
    rlca
    rlca
    rlca
    or d
    ld d, a
ENDIF
    call dita_put
    ld a, (ikkle_tall)
    or a
    jr z, dita_single
    call dita_put
dita_single:
IFNDEF NETCHESSZX_NEXT
    inc de
ENDIF
    djnz dita_four
IFNDEF NETCHESSZX_NEXT
    pop hl
    pop hl
ENDIF

dita_space:
    ld hl, tmp_col
    inc (hl)
    pop hl
    inc hl
    jr dita_loop

dita_done:
    xor a
    ld (render_skip_clear), a
    ret

ikkle_attr_abs_cell:
    ld a, (tmp_scan)
    rrca
    rrca
    rrca
    and 31
    call compute_attr_base
    call tmpcol_add_l
    ld a, (current_attr)
    ld (hl), a
    ld a, (tmp_scan)
    and 7
    ret z
    ; Eight lines always cross an unaligned cell, four only from scan 5.
    cp 5
    jr nc, dita_nextattr
    ld a, (ikkle_tall)
    or a
    ret z
dita_nextattr:
    ld de, 32
    add hl, de
    ld a, (current_attr)
    ld (hl), a
    ret

dita_put:
IFDEF NETCHESSZX_NEXT
    ld a, d
ELSE
    ld a, (de)
ENDIF
    xor (hl)
    and c
    xor (hl)
    ld (hl), a
    jp pixel_down_hl

IFNDEF NETCHESSZX_NEXT
timer_roll_font EQU timer_ikkle_packed
INCLUDE "asm/ula/ikkle_glyph.inc"
ENDIF
