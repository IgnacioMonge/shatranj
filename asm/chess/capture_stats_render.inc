; Chess capture renderer composed into ABOUT alongside the timing page.
INCLUDE "asm/chess/capture_stats_layout.inc"

gs_y_captured EQU 130
gs_y_initials EQU 136

; Emit at the existing locations in ABOUT. Both tables follow gs_type order.
MACRO chess_stats_weights
gs_weights: defb 9,5,3,3,1
gs_initials: defm "QRBNP"
ENDM

MACRO chess_stats_captures
; Each side's 12-character block starts at white's label column or black's
; value column, so black never enters white's columns: "CAPTURED:" with the
; material right-aligned, then one initial per captured piece, five per row
; at a two half-column pitch (three 6-pixel rows hold the 15 captures of a
; king-against-king finish).
; C = block's first half-column, x12/x84.
gs_capture_col:
    ld a, (gs_side)
    or a
    ld c, 3
    ret z
    ld c, gs_col_black
    ret

chess_stats_render_captures:
    xor a
    ld (gs_type), a
    ld h, a
    ld l, a
    ld (gs_material), hl
    call gs_capture_col
    ld a, c
    ld (gs_icon_col), a
    ld a, gs_y_initials
    ld (gs_icon_row), a
    ld b, a
; Erase all old initials so takeback and partial samples cannot leave tails.
gs_clear_captures:
    push bc
    call gs_capture_col
    ld hl, gs_spaces+23
    call gs_text
    pop bc
    ld a, b
    add a, 6
    ld b, a
    cp gs_y_initials+18
    jr nz, gs_clear_captures
gs_capture_type:
    push ix
    pop hl
    ld de, TURN_STATS_SIZE + CHESS_CAPTURES_SIZE - 1
    add hl, de
    ld a, (gs_type)
    ld e, a
    ld d, 0
    or a
    sbc hl, de
    ld a, (gs_side)
    or a
    ld a, (hl)
    jr z, gs_capture_nibble
    rrca
    rrca
    rrca
    rrca
gs_capture_nibble:
    and 15
    ld (gs_left), a
    jr z, gs_capture_next
gs_capture_one:
    ld a, (gs_icon_row)
    ld b, a
    cp gs_y_initials+18
    jr nc, gs_capture_value
    ld a, (gs_type)
    ld e, a
    ld d, 0
    ld hl, gs_initials
    add hl, de
    ld a, (hl)
    ld hl, gs_spec+3
    ld (hl), a
    inc hl
    ld (hl), d
    dec hl
    ld a, (gs_icon_col)
    ld c, a
    call gs_text
gs_capture_value:
    ld a, (gs_type)
    ld e, a
    ld d, 0
    ld hl, gs_weights
    add hl, de
    ld e, (hl)
    ld hl, (gs_material)
    add hl, de
    ld (gs_material), hl
    call gs_capture_col
    ld a, c
    add a, 10
    ld hl, gs_icon_col
    inc (hl)
    inc (hl)
    cp (hl)
    jr nz, gs_capture_step
    sub 10
    ld (hl), a
    ld hl, gs_icon_row
    ld a, (hl)
    add a, 6
    ld (hl), a
gs_capture_step:
    ld hl, gs_left
    dec (hl)
    jr nz, gs_capture_one
gs_capture_next:
    ld a, (gs_type)
    inc a
    ld (gs_type), a
    cp CHESS_CAPTURES_SIZE
    jr c, gs_capture_type
    ; Material right-aligned at the block's end; clear only its three digits
    ; so the static "CAPTURED:" survives refreshes.
    ld a, 6
    call gs_attr
    call gs_capture_col
    ld a, c
    add a, 9
    ld c, a
    ld b, gs_y_captured
    ld hl, gs_spaces+29
    call gs_text
    ld hl, (gs_material)
    ld de, gs_spec+3
    call gs_uint
    call gs_capture_col
    ld a, c
    add a, 12
    ld b, gs_y_captured
    jp gs_text_end
ENDM
