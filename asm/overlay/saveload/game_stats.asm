; SAVELOAD composes turn timing and the game's capture update before journal I/O.
; The byte-for-byte host oracle is common/chess/game_stats.c.
SECTION code_user
INCLUDE "asm/app/overlay_layout.inc"
INCLUDE "asm/app/turn_stats_layout.inc"

PUBLIC _game_stats_append
PUBLIC _game_stats_note
EXTERN _spectrum_game_stats
EXTERN _spectrum_journal_pend
EXTERN _netchesszx_session_state
EXTERN _spectrum_time_snapshot

gs_base EQU _spectrum_game_stats + TURN_STATS_BASE
gs_flags EQU _spectrum_game_stats + TURN_STATS_FLAGS
gs_undo EQU _spectrum_game_stats + TURN_STATS_UNDO

_game_stats_append:
    push ix
    xor a
    ld (OVL_CONTEXT + 7), a        ; capture ran even if subsequent I/O fails
    ld hl, (OVL_CONTEXT)
    ld a, h
    or a
    jr nz, gs_move
    ld a, l
    or a
    jr z, gs_takeback
    ; Applied snapshot (1/3): no timed history in saves, even with a journal.
    ld hl, (_netchesszx_session_state)
    ld c, 1
    call gs_reset
    jr gs_done
gs_move:
    ld a, (_spectrum_journal_pend)
    bit 7, a
    jr nz, gs_pending_sample
    ld a, (gs_flags)
    bit 6, a                   ; a previous SAVELOAD page-in lost a sample
    jr z, gs_record
gs_pending_sample:
    ld hl, (_netchesszx_session_state)
    dec hl
    call gs_start
gs_record:
    ld hl, (_netchesszx_session_state)
    dec hl
    call gs_side_entry
    push ix
    pop hl
    ld de, gs_undo
    ld bc, TURN_STATS_SIDE_SIZE
    ldir
    ld a, (gs_flags)
    ld (de), a
    or 0x20
    ld (gs_flags), a
    call gs_seconds
    ld (gs_sample), hl
    sbc a, a                   ; 0xff: the sample itself saturated
    ld e, (ix+0)
    ld d, (ix+1)
    add hl, de
    jr c, gs_sum_capped
    inc a
    jr nz, gs_sum_store
gs_sum_capped:
    ld a, (gs_side)
    inc a
    add a, a                   ; TOTAL_LIMIT_WHITE << side
    ld hl, gs_flags
    or (hl)
    ld (hl), a
    ld hl, 65535
gs_sum_store:
    ld (ix+0), l
    ld (ix+1), h
    push ix
    pop hl
    inc hl
    inc hl
    ld c, 0                    ; longest: replace when the sample is larger
    call gs_extreme
    ld c, 1                    ; fastest: replace when the sample is smaller
    call gs_extreme
    ld a, 1
    call chess_stats_capture
gs_done:
    pop ix
    ret

gs_takeback:
    ld hl, (_netchesszx_session_state)
    ld a, (gs_flags)
    and 0x20
    jr nz, gs_undo_valid
    ld c, 1
    call gs_reset
    jr gs_done
gs_undo_valid:
    call gs_side_entry
    push ix
    pop de
    ld hl, gs_undo
    ld bc, TURN_STATS_SIDE_SIZE
    ldir
    ld a, (hl)
    and 0xdf
    ld (gs_flags), a
    ld a, 255
    call chess_stats_capture
    jr gs_done

; HL -> value(2), AT(1); C=0 longest, 1 fastest. AT 0 always replaces and
; ties keep the first occurrence. Returns HL past the AT byte.
gs_extreme:
    ld e, (hl)
    inc hl
    ld d, (hl)
    inc hl
    ld a, (hl)
    or a
    jr z, gs_extreme_take
    push hl
    ld hl, (gs_sample)
    dec c
    jr z, gs_extreme_cmp       ; fastest: sample - current
    ex de, hl                  ; longest: current - sample
gs_extreme_cmp:
    or a
    sbc hl, de
    pop hl
    jr nc, gs_extreme_next
gs_extreme_take:
    ld de, (gs_sample)
    dec hl
    ld (hl), d
    dec hl
    ld (hl), e
    inc hl
    inc hl
    ld de, (_netchesszx_session_state)
    srl d
    rr e
    jr nc, gs_at_ready
    inc de
gs_at_ready:
    ld a, d
    or a
    ld a, e
    jr z, gs_at_store
    ld a, 255                  ; move 255 or later
gs_at_store:
    ld (hl), a
gs_extreme_next:
    inc hl
    ret

; A note is about to consume the armed switch: the stats of the previous game
; go now, because the next move will not see it.
_game_stats_note:
    ld a, (_spectrum_journal_pend)
    or a
    ret p
    ld hl, (_netchesszx_session_state)
; HL=base ply, A=the armed switch.
gs_start:
    and 0x40
    rlca
    rlca                       ; 0x40 -> PARTIAL (0x01)
    ld c, a
; HL=base ply, C=initial flags: 0 or PARTIAL. One fill clears both
; adjacent slots before setting the core's timing metadata.
gs_reset:
    push hl
    push bc
    ld hl, _spectrum_game_stats
    ld de, _spectrum_game_stats + 1
    ld bc, TURN_STATS_SIZE + GAME_STATS_SLOT_SIZE - 1
    ld (hl), 0
    ldir
    pop bc
    ld a, c
    ld (gs_flags), a
    pop hl
    ld (gs_base), hl
    ret

; L parity selects the mover: ply-1 for commit, ply-after for TAKEBACK.
gs_side_entry:
    ld a, l
    and 1
    ld (gs_side), a
    ld ix, _spectrum_game_stats
    ret z
    ld ix, _spectrum_game_stats + TURN_STATS_SIDE_SIZE
    ret

; HL=clamped TURN seconds, carry iff overflow. Maximum 99 additions; no
; arithmetic library, I/O, nested overlay or interrupt-state changes.
gs_seconds:
    call _spectrum_time_snapshot
    ld de, 8
    add hl, de
    ld b, (hl)
    inc hl
    ld c, (hl)
    inc hl
    ld a, (hl)
    push af
    ld hl, 0
    ld de, 3600
    ld a, b
    or a
    jr z, gs_minutes
gs_hours:
    add hl, de
    jr c, gs_seconds_cap
    djnz gs_hours
gs_minutes:
    ld b, c
    ld de, 60
    ld a, b
    or a
    jr z, gs_seconds_tail
gs_minutes_loop:
    add hl, de
    jr c, gs_seconds_cap
    djnz gs_minutes_loop
gs_seconds_tail:
    pop af
    ld e, a
    ld d, 0
    add hl, de
    ret nc
    jr gs_seconds_capped
gs_seconds_cap:
    pop af
gs_seconds_capped:
    ld hl, 65535
    scf
    ret

INCLUDE "asm/chess/capture_stats.inc"

; Overlay-local workspace for the timing and game routines.
gs_side: defb 0
gs_delta: defb 0
gs_sample: defw 0
