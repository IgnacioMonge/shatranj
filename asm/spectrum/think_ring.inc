; ANALYSIS, x=252..255, y=98..101. One gap travels clockwise every eight frames.
; Each frame is two packed bytes: four 4-bit row bitmasks (high nibble first).
ring_draw:
    ld a, (0x5c78)
    and 0x38
    rrca
    rrca
    jr ring_show
ring_clear:
    ld a, 16
ring_show:
    ld e, a
    ld d, 0
    ld hl, ring_pixels
    add hl, de
    ld a, (_spectrum_gui_side_panels_visible_state)
    or a
    ret z
    ld a, 6                     ; yellow on black
    ld (0x599f), a
    ld de, 0x4a9f
    ld b, 2
ring_row:
    ld a, (hl)
    rrca
    rrca
    rrca
    rrca
    and 15
    ld (de), a
    inc d
    ld a, (hl)
    and 15
    ld (de), a
    inc d
    inc hl
    djnz ring_row
    ret
ring_pixels:
    DEFB 0x29, 0x96
    DEFB 0x49, 0x96
    DEFB 0x68, 0x96
    DEFB 0x69, 0x86
    DEFB 0x69, 0x94
    DEFB 0x69, 0x92
    DEFB 0x69, 0x16
    DEFB 0x61, 0x96
    DEFB 0x00, 0x00
