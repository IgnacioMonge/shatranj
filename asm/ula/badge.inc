; SpecTalkZX theme 1: four bright bars on black, each four pixels wide.
; Two ULA character rows share the ink sequence and eight pixel pairs.
draw_badge:
    ld de, badge_pattern
    ld hl, NETCHESSZX_BADGE_TOP_PIXELS
    call badge_row
    ld hl, NETCHESSZX_BADGE_BOTTOM_PIXELS
    call badge_row
    ld hl, NETCHESSZX_BADGE_TOP_ATTRS
    call badge_attrs
    ld hl, NETCHESSZX_BADGE_BOTTOM_ATTRS
badge_attrs:
    ld (hl), NETCHESSZX_BADGE_ATTR_0
    inc hl
    ld (hl), NETCHESSZX_BADGE_ATTR_1
    inc hl
    ld (hl), NETCHESSZX_BADGE_ATTR_2
    inc hl
    ld (hl), NETCHESSZX_BADGE_ATTR_3
    ret

badge_row:
    ld c, 4
badge_pair:
    ld a, (de)
    inc de
    call badge_scanline
    call badge_scanline
    dec c
    jr nz, badge_pair
    ret

badge_scanline:
    push hl
    ld b, 4
badge_cell:
    ld (hl), a
    inc l
    djnz badge_cell
    pop hl
    inc h
    ret
