; Chess capture renderer composed into ABOUT alongside the timing page.
INCLUDE "asm/chess/capture_stats_layout.inc"

gs_y_captured EQU 130
gs_y_initials EQU 136

; Emit at the existing locations in ABOUT.
MACRO chess_stats_pieces
gs_captured: defm "CAPTURED:"
gs_captured_end:
; Initial and value, queen first: the record's counters run from pawn to queen.
gs_pieces: defb "Q",9,"R",5,"B",3,"N",3,"P",1,0
ENDM

MACRO chess_stats_captures
gs_capture_list EQU gs_material + 1     ; three rows for gs_specs and its end

; Each side's 12-character block starts at white's label column or black's
; value column, so black never enters white's columns: "CAPTURED:" with the
; material right-aligned, then one initial per captured piece, five per row
; at a two half-column pitch (three 6-pixel rows hold the 15 captures of a
; king-against-king finish).
chess_stats_render_captures:
    ld c, 3
    ld a, (gs_side)
    or a
    jr z, gs_capture_col
    ld c, gs_col_black
gs_capture_col:
    ; Every row keeps its blanks, so takeback and partial samples cannot
    ; leave tails.
    ld hl, gs_capture_list
    ld a, gs_y_initials
gs_capture_row:
    ld (hl), a
    inc hl
    ld (hl), c
    inc hl
    ld b, 9
gs_capture_blank:
    ld (hl), ' '
    inc hl
    djnz gs_capture_blank
    ld (hl), b
    inc hl
    add a, 6
    cp gs_y_initials+18
    jr nz, gs_capture_row
    ld (hl), b
    push ix                     ; IX walks the counters: interrupts are on and the ROM's needs IY
    ld de, gs_capture_list+2
    ld hl, gs_pieces
    ld c, b                     ; C = material, at most 135
gs_capture_type:
    ld a, (gs_side)
    or a
    ld a, (ix+TURN_STATS_SIZE+CHESS_CAPTURES_SIZE-1)
    jr z, gs_capture_nibble
    rrca
    rrca
    rrca
    rrca
gs_capture_nibble:
    and 15
    ld b, a
    jr z, gs_capture_next
gs_capture_one:
    ld a, (hl)
    ld (de), a
    inc de
    ld a, (de)                  ; NUL after a row's fifth initial
    inc de
    or a
    jr nz, gs_capture_value
    inc de
    inc de
gs_capture_value:
    inc hl
    ld a, (hl)
    dec hl
    add a, c
    ld c, a
    djnz gs_capture_one
gs_capture_next:
    dec ix
    inc hl
    inc hl
    ld a, (hl)
    or a
    jr nz, gs_capture_type
    pop ix
    ld a, c
    ld (gs_material), a
    ld hl, gs_capture_list
    call gs_specs
    ld a, 6
    call gs_attr
    ld a, 12
    call gs_fill
    ex de, hl
    ld hl, gs_captured
    ld bc, gs_captured_end-gs_captured
    ldir
    ld a, (gs_material)
    ld l, a
    call gs_uint3
    ld hl, gs_buffer
    ld bc, 3*256+gs_y_captured
    jp gs_side_text
ENDM
