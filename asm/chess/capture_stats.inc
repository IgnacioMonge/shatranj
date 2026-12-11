; SAVELOAD's game-specific capture update, composed after timing.
INCLUDE "asm/chess/capture_stats_layout.inc"
EXTERN _spectrum_stats_undo

; Chess occupies the fixed slot immediately after the timing record.
gs_captured EQU _spectrum_game_stats + TURN_STATS_SIZE
NETCHESSZX_CHESS_BOARD EQU 0x5f60

; A=+1 commit or -1 undo. Existing board undo supplies real captures,
; including en passant. Promotion without taking a piece contributes none.
chess_stats_capture:
    ld (gs_delta), a
    ld a, (_spectrum_stats_undo+2)
    cp '.'
    jr nz, gs_capture_type
    ld a, (_spectrum_stats_undo+1)
    ld c, a
    ld a, (_spectrum_stats_undo+4)
    cp c
    ret nz
    ld a, (gs_delta)
    inc a
    ld a, c
    jr nz, gs_ep_square
    ld a, (_spectrum_stats_undo)
    and 0x3f
gs_ep_square:
    ld l, a
    ld h, 0
    ld de, NETCHESSZX_CHESS_BOARD
    add hl, de
    ld a, (hl)
    or 0x20
    cp 'p'
    ret nz
gs_capture_type:
    or 0x20
    ld hl, gs_types
    ld de, gs_captured
    ld b, CHESS_CAPTURES_SIZE
gs_type_loop:
    cp (hl)
    jr z, gs_capture_count
    inc hl
    inc de
    djnz gs_type_loop
    ret
gs_capture_count:
    ld a, (gs_side)
    or a
    ld a, (de)
    jr z, gs_nibble_ready
    rrca
    rrca
    rrca
    rrca
gs_nibble_ready:
    ld c, a
    and 15
    ld b, a
    ld a, (gs_delta)
    add a, b
    cp 16
    jr nc, gs_capture_partial
    ld b, a
    ld a, c
    and 0xf0
    or b
    ld c, a
    ld a, (gs_side)
    or a
    ld a, c
    jr z, gs_capture_store
    rrca
    rrca
    rrca
    rrca
gs_capture_store:
    ld (de), a
    ret
gs_capture_partial:
    ld hl, gs_flags
    set 0, (hl)
    ret

gs_types: defm "pnbrq"
