SECTION code_user
PUBLIC _app_workspace
PUBLIC _netchesszx_board_theme_index, _netchesszx_piece_set_index
EXTERN _spectrum_setup_set_visible, _spectrum_setup_accept_set
test_start:
    ld sp, 0xff00
    ld iy, 0x5c3a
    ld a, 2
    ld (_app_workspace + 12), a
    ld hl, 0x1234
    call _spectrum_setup_set_visible
    ; The 0x5a fill has defined-mask bit 12 (GAME: REVIEW) set and SET
    ; (bit 8) clear: SET's first answer goes to START; without REVIEW, to
    ; HINTS.
    call _spectrum_setup_accept_set
    ld a, (_app_workspace + 19)
    ld (review_cursor), a
    ld hl, _app_workspace + 16
    res 4, (hl)
    res 0, (hl)
    call _spectrum_setup_accept_set
    ld a, (_app_workspace + 19)
    ld (first_cursor), a
    ; An answered SET keeps the cursor on SET.
    ld a, 8
    ld (_app_workspace + 19), a
    call _spectrum_setup_accept_set
    ld (saved_sp), sp
    ld (saved_iy), iy
    xor a
    ld (test_result), a
test_done: jp test_done
test_result: DEFB 255
saved_sp: DEFW 0
saved_iy: DEFW 0
review_cursor: DEFB 0
first_cursor: DEFB 0
_app_workspace: DEFS 55, 0x5a
_netchesszx_board_theme_index: DEFB 0
_netchesszx_piece_set_index: DEFB 0
