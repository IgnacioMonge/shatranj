/* The body of spectrum_study_run. Classic and Next keep it resident (study.c);
   the STUDY overlay of SpectraNext carries it and copies it to the overlay
   loading stage (study_ovl.c). */
/* The C of study.c, call for call: the same callees with the same arguments,
   workspace and results, which tests/tools/test_c2asm_study_run_res.py
   checks. C keeps the action across the loop body; drawn and lost live in
   a two-byte frame at IX. Callees may change every register but IX and IY. */
#ifdef SR_STAGED
#asm
    EXTERN _netchesszx_review_flags
    EXTERN _spectrum_append_text
    EXTERN _spectrum_board_apply_trusted_move_with_undo
    EXTERN _spectrum_board_cells
    EXTERN _spectrum_board_check_state
    EXTERN _spectrum_board_is_legal_move
    EXTERN _spectrum_board_move_san_base
    EXTERN _spectrum_board_reset
    EXTERN _spectrum_board_resolve
    EXTERN _spectrum_board_san_append_suffix
    EXTERN _spectrum_board_snapshot_restore
    EXTERN _spectrum_board_undo_restore
    EXTERN _spectrum_frame_wait
    EXTERN _spectrum_gui_set_board_pieces_visible
    EXTERN _spectrum_gui_show_board_page
    EXTERN _spectrum_gui_tick
    EXTERN _spectrum_help_open
    EXTERN _spectrum_help_step
    EXTERN _spectrum_info_show_game
    EXTERN _spectrum_input_flush_until_release
    EXTERN _spectrum_input_frame_tick
    EXTERN _spectrum_key_poll
    EXTERN _spectrum_overlay_exec_cached
    EXTERN _spectrum_render_board_area
    EXTERN _spectrum_restore_decode_ctx
    EXTERN _spectrum_setup_next_piece_set
    EXTERN _spectrum_setup_view
#endasm
#endif
#asm
    push ix
    ld bc,0
    push bc
    ld ix,0
    add ix,sp
    push hl
    ld hl,SR_WS
    ld de,SR_WS + 1
    ld bc,SR_SIZE - 1
    ld (hl),0
    ldir
    ld hl,sr_dir
    push hl
    ld hl,SR_WS + 224
    push hl
    call _spectrum_append_text
    push hl
    call _spectrum_append_text
; kind: the name ends in n or N (.PGN).
    dec hl
    ld a,(hl)
    or 0x20
    sub 0x6e
    sub 1
    sbc a,a
    and 1
    ld (SR_WS + 208),a
    ld a,(_spectrum_setup_view + 3)
    dec a
    sub 1
    sbc a,a
    and 1
    ld (SR_WS + 215),a
    ld a,2
    ld (SR_WS + 198),a
    call _spectrum_input_flush_until_release
sr_loop:
    ld a,(SR_WS + 198)
    or a
    jp z,sr_exit
    ld c,a
    ld a,(SR_WS + 199)
    cp 2
    jr nz,sr_dispatch
    ld a,c
    dec a
    jr z,sr_dispatch
; Validation never waits for a frame, so scan the keyboard here.
    push bc
    call _spectrum_input_frame_tick
    call _spectrum_key_poll
    pop bc
    ld a,l
    ld (SR_WS + 203),a
    cp 0x1b
    jr z,sr_cancel
    cp 0x8a
    jr nz,sr_dispatch
sr_cancel:
    ld a,10
    ld (SR_WS + 201),a
    ld a,1
    ld (SR_WS + 198),a
    jr sr_loop
sr_dispatch:
    ld a,c
    sub 4
    jr z,sr_reset
    dec a
    jr z,sr_legal
    dec a
    jr z,sr_apply
    dec a
    jr z,sr_undo
    dec a
    jr z,sr_decode
    dec a
    jr z,sr_snapshot
    dec a
    jr z,sr_restore
    dec a
    jr z,sr_check
    sub 2
    jr z,sr_next_set
    dec a
    jp nz,sr_default
    ld hl,SR_WS + 172
    call _spectrum_board_resolve
    jr sr_result_l
sr_next_set:
    call _spectrum_setup_next_piece_set
    jr sr_owner
sr_reset:
    call _spectrum_board_reset
    ld a,1
    jr sr_result
sr_legal:
    ld hl,SR_WS + 426
    call _spectrum_board_is_legal_move
    jr sr_result_l
sr_undo:
    ld hl,SR_WS + 413
    call _spectrum_board_undo_restore
    jr sr_result_l
sr_restore:
    ld hl,SR_WS
    call _spectrum_board_snapshot_restore
    jr sr_result_l
sr_check:
    call _spectrum_board_check_state
    jr sr_result_l
sr_decode:
    ld hl,SR_WS + 67
    push hl
    ld hl,SR_WS + 127
    push hl
    ld hl,SR_WS
    push hl
    call _spectrum_restore_decode_ctx
    pop af
    pop af
    pop af
    jr sr_result_l
sr_snapshot:
    ld a,(SR_WS + 212)
    or a
    ld hl,SR_WS
    jr z,sr_snapshot_from
    ld hl,SR_WS + 267
sr_snapshot_from:
    ld (SR_CTX),hl
    ld hl,0x0101
    call _spectrum_overlay_exec_cached
sr_result_l:
    ld a,l
sr_result:
    ld (SR_WS + 202),a
; Effects return to their owner.
sr_owner:
    ld a,(SR_WS + 199)
    ld (SR_WS + 198),a
    jp sr_loop
; Validation also records the SAN with its +/# for the panel.
sr_apply:
    ld c,0
    ld a,(SR_WS + 199)
    cp 2
    jr nz,sr_apply_move
    ld hl,SR_WS + 418
    ld b,8
sr_san_clear:
    ld (hl),c
    inc hl
    djnz sr_san_clear
    ld hl,SR_WS + 418
    push hl
    ld hl,SR_WS + 426
    push hl
    call _spectrum_board_move_san_base
    pop af
    pop af
    ld c,l
sr_apply_move:
    push bc
    ld hl,SR_WS + 413
    push hl
    ld hl,SR_WS + 426
    push hl
    call _spectrum_board_apply_trusted_move_with_undo
    pop af
    pop af
    pop bc
    ld a,l
    ld (SR_WS + 202),a
    or a
    jr z,sr_owner
    ld a,(SR_WS + 199)
    cp 2
    jr nz,sr_owner
    ld a,c
    or a
    jr z,sr_check_state
    ld hl,SR_WS + 418
    call _spectrum_board_san_append_suffix
    jr sr_suffix
sr_check_state:
    call _spectrum_board_check_state
sr_suffix:
    ld a,l
    ld (SR_WS + 214),a
    jr sr_owner
; The game panel and its moves header, as the first paint and after HELP.
sr_show_game:
    ld a,(_netchesszx_review_flags)
    and 0x30
    ld l,0
    jr z,sr_panel
    ld l,2
sr_panel:
    call _spectrum_info_show_game
    ld a,1
    ld (SR_CTX),a
    ld hl,0x0107
    jp _spectrum_overlay_exec_cached
sr_default:
    ld a,c
    dec a
    jr nz,sr_painted
    ld a,(SR_WS + 201)
    cp 2
    jr nz,sr_painted
    or (ix+0)
    cp 2
    jr nz,sr_painted
    push bc
    call sr_show_game
    ld (ix+0),1
    ld l,0
    call _spectrum_gui_show_board_page
    ld l,1
    call _spectrum_gui_set_board_pieces_visible
    call _spectrum_board_cells
    call _spectrum_render_board_area
    pop bc
sr_painted:
    ld a,c
    cp 17
    jr nz,sr_overlay
    ld l,7
    call _spectrum_help_open
    ld a,l
    or a
    jr z,sr_help_done
    call _spectrum_input_flush_until_release
sr_help_key:
    call _spectrum_frame_wait
    call _spectrum_gui_tick
    call _spectrum_key_poll
    ld a,l
    or a
    jr z,sr_help_key
    call _spectrum_help_step
    ld a,l
    or a
    jr nz,sr_help_key
    call _spectrum_input_flush_until_release
    call sr_show_game
    ld hl,0xffff
    ld (SR_WS + 222),hl
    ld hl,SR_WS + 439
    ld a,(hl)
    and 0x0b
    jr z,sr_help_total
    ld a,(hl)
    and 0xf7
    or 4
    ld (hl),a
sr_help_total:
    ld hl,(SR_WS + 194)
    ld a,h
    or l
    jr z,sr_help_done
    ld a,6
    ld (SR_WS + 204),a
    ld a,11
    ld (SR_WS + 201),a
    ld hl,0x0103
    ld (SR_WS + 198),hl
    jp sr_loop
sr_help_done:
    ld a,2
    ld (SR_WS + 201),a
    dec a
    ld (SR_WS + 198),a
    jp sr_loop
; The overlay for UI and SOURCE (STJ or PGN), REVIEW_IO for the rest.
sr_overlay:
    ld e,SR_IO + 2
    dec a
    jr z,sr_entry
    ld e,SR_IO
    dec a
    jr nz,sr_entry
    inc e
    ld a,(SR_WS + 208)
    or a
    jr z,sr_entry
    ld a,(SR_WS + 199)
    dec a
    jr z,sr_entry
    ld e,SR_IO + 3
sr_entry:
    ld d,0
    ld a,c
    ld hl,0x0401
    cp 16
    jr z,sr_board
    ld hl,0x020b
    cp 15
    jr z,sr_board
    cp 12
    jr nz,sr_exec
; PGN: ctx[5..6] the next input byte, ctx[7] the bytes left.
    ld hl,(SR_WS + 206)
    ld a,h
    sub l
    ld (SR_CTX + 7),a
    ld h,d
    ld de,SR_WS + 347
    add hl,de
    ld (SR_CTX + 5),hl
    ld de,SR_IO + 4
    ld a,(SR_WS + 209)
    cp 3
    jr nc,sr_pgn_san
    ld e,SR_IO + 5
    ld d,a
    jr sr_exec
sr_pgn_san:
    cp 4
    jr nz,sr_exec
    ld e,SR_IO + 6
sr_exec:
    ex de,hl
sr_board:
    push bc
    call _spectrum_overlay_exec_cached
    pop bc
    ld a,l
    or a
    jr nz,sr_ran
; Nothing loaded. A lost UI is the caller to report (bit 2), after the
; cache cleanup, which cannot depend on the UI image.
    ld a,c
    dec a
    jr nz,sr_failed
    ld (ix+1),4
    ld a,(SR_WS + 213)
    or a
    jr z,sr_failed
    ld a,4
    ld (SR_WS + 204),a
    push bc
    ld hl,SR_IO
    call _spectrum_overlay_exec_cached
    pop bc
; A failed cache delete (phase 9 pending) keeps any earlier notice.
sr_failed:
    xor a
    ld (SR_WS + 202),a
    ld a,(SR_WS + 201)
    cp 9
    jr nz,sr_notice
    ld a,c
    dec a
    jr nz,sr_reported
sr_notice:
    ld a,1
    ld (SR_WS + 211),a
    ld a,8
    ld (SR_WS + 201),a
sr_reported:
    ld a,c
    dec a
    add a,0xff
    sbc a,a
    and 1
    ld (SR_WS + 198),a
    jp sr_loop
; UI, SOURCE and the notes choose their next request; PGN may have.
sr_ran:
    ld a,c
    cp 16
    jp z,sr_loop
    cp 3
    jp c,sr_loop
    cp 12
    jp nz,sr_owner
    ld a,(SR_WS + 209)
    cp 3
    jr z,sr_consumed
    or a
    jr nz,sr_pgn_next
sr_consumed:
    ld a,(SR_WS + 207)
    ld hl,SR_CTX + 7
    sub (hl)
    ld (SR_WS + 206),a
sr_pgn_next:
    ld a,(SR_WS + 198)
    cp 12
    jp nz,sr_loop
    jp sr_owner
sr_exit:
    call _spectrum_input_flush_until_release
    ld a,(ix+0)
    or a
    jr z,sr_bits
    ld l,2
    call _spectrum_gui_show_board_page
sr_bits:
    pop bc
    pop ix
    ld a,c
    or b
    ld c,a
    ld a,(SR_WS + 211)
    or a
    jr z,sr_no_error
    set 1,c
sr_no_error:
    ld a,(SR_WS + 203)
    cp 0x91
    jr nz,sr_return
    set 3,c
sr_return:
    ld l,c
    ret
sr_dir:
    DEFM STUDY_DIR
    DEFB 0
#endasm
