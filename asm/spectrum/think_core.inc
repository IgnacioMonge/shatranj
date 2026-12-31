; Shared CX5 THINK state machine included by the Next, Classic, and SpectraNext
; THINK pages. Includers set optional flags before including:
;   THINK_CLASSIC_BOOK  call Bank 13 book_probe at 0x3103 instead of book_probe
;   THINK_NEXT_LIMITS   call limits (60 Hz adjustment) in search instead of computer_set_level
;   THINK_SPXN          route engine/pause/resume/driver through spxn_* helpers

; DE = snapshot of the engine's turn. Opening book runs first on LEVEL 5-9;
; otherwise THINK may hold its answer already, or will finish it now (adaptive
; clock from hit for LEVEL 5-9, or LEVEL 0-4 limits).
search:
    push de
IFDEF THINK_CLASSIC_BOOK
    ld hl, 0x3103                       ; book_probe in Bank 13 (DE = snapshot)
    call book_call
ELSE
    call book_probe
ENDIF
    jr nz, search_no_book
    call cancel
IFDEF THINK_NEXT_LIMITS
    call limits
ELSE
    call computer_set_level
ENDIF
    ld hl, computer_ring + COMPUTER_RING_LEN - 7
    ld de, computer_ring + COMPUTER_RING_LEN - 1
    ld bc, COMPUTER_RING_LEN - 6
    lddr                                ; BC = 0, DE = computer_ring + 5
    pop hl
    ld c, 13
    add hl, bc
    ld c, 6
    lddr                                ; snap[8..13] -> computer_ring[0..5]
    ld l, 3
    ld h, b
    ret
search_no_book:
    ld a, (ponder_state)
    sub 3
    cp 2
    jr nc, search_anew
    ld c, a                             ; 0 = state 3 (running), 1 = state 4 (done)
    ld hl, 0x2010
    ld b, 67
search_compare:
    ld a, (de)
    cp (hl)
    jr nz, search_anew
    inc de
    inc hl
    djnz search_compare
    call ring_clear
    ld a, 0x7f
    ld (computer_keys), a               ; BREAK plays the move found so far
    dec c
    jr z, search_hit_done
    ld a, (computer_noise)
    or a
    jr nz, search_hit_finish
IFDEF THINK_NEXT_LIMITS
    call limits
ELSE
    call computer_set_level
ENDIF
    call computer_arm_hit
search_hit_finish:
    call finish
IFDEF THINK_CLASSIC_BOOK
    ld a, (ponder_state)
    or a
    jr z, search_anew
ENDIF
search_hit_done:
    call close
    jr search_answer
search_anew:
    call cancel
IFDEF THINK_NEXT_LIMITS
    call limits
ELSE
    call computer_set_level
ENDIF
    pop hl
    push hl
    ld de, 0x2010
    ld bc, 67
    ldir
IFDEF THINK_SPXN
    call spxn_call
ELSE
    call 0x2000
ENDIF
search_answer:
    ld hl, 0x2053
    pop de
    ld bc, 8
    ldir
    ld hl, (0x200b)
    ret

; Idle part of a frame: run the second thread until the frame interrupt, also
; when its search ends.
slice:
IFDEF THINK_SPXN
    ld hl, spxn_pause
    call spxn_resume
ELSE
    ld hl, pause
    call resume
ENDIF
    ld a, (ponder_state)
    rra
    jp c, ring_draw
    jp ring_clear

; Z = the player's likely move is ready to put on the board.
turn:
    ld a, (ponder_state)
    or a
    jr nz, guessed
    ; Two plies and exact, saving the history so cancel/miss restores it.
    ld hl, computer_ring
    ld de, think_ring
    call ring_copy
    xor a
    ld (computer_noise), a
    dec a
    ld (computer_keys), a               ; BREAK does not stop this search
    ld a, 2
    ld (0x2009), a
    jr start

guessed:
    ld hl, 0x2053
    ld de, ponder_move
    push de
    ld bc, 6
    ldir
    call ring_back
    ; The guess search noted its own PV[1] for the position `reply` searches
    ; next: without this, CX5 would answer with it instead of searching.
    xor a
    ld (computer_pv1 + 1), a
    ld hl, ponder_state
    ld (hl), 6
    inc hl                              ; ponder_undo
    pop de                              ; ponder_move
    ld a, (0x200b)
    cp 3
    ret
ASSERT ponder_undo == ponder_state + 1

; Start unlimited ponder on the engine's reply until a hit arms LEVEL's timer.
reply:
    ld a, 2
    ld (ponder_state), a
    call computer_set_level
; Prepare board snapshot search with unlimited frames (0x3fff) for next slice.
start:
    ld hl, 0x3fff
    ld (0x2006), hl
    ld hl, NETCHESSZX_CHESS_BOARD
    ld de, 0x2010
    ld bc, 64
    ldir
    ld hl, _side_to_move                ; and the castling rights and ep square
    ld c, 3
    ldir
    ld hl, think_stack_end - 2
    ld (think_engine_sp), hl
IFDEF THINK_SPXN
    ld (hl), spxn_driver & 255
    inc hl
    ld (hl), spxn_driver / 256
ELSE
    ld (hl), driver & 255
    inc hl
    ld (hl), driver / 256
ENDIF
    ld hl, ponder_state
    inc (hl)
    ret
ASSERT _castle_rights == _side_to_move + 1
ASSERT _ep_square == _side_to_move + 2

; Stop any ponder search and restore repeated-position history and indicator.
cancel:
    ld a, (ponder_state)
    or a
    ret z
    push af
    call ring_clear
    pop af
    rra
    jr nc, cancel_stopped
    ld hl, 0
    ld (0x2006), hl                     ; a search yet to start ends at once
    ld hl, (0x5c78)
    ld (computer_until), hl             ; one under way, at its next node
    call finish
cancel_stopped:
    call ring_back
close:
    ld a, 0x7f
    ld (computer_keys), a
    xor a
    ld (ponder_state), a
    ret

ring_back:
    ld hl, think_ring
    ld de, computer_ring
ring_copy:
    ld bc, COMPUTER_RING_LEN
    ldir
    ret
