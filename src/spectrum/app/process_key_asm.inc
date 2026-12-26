/* process_local_key() as hand-written Z80 (APP_KEY_ASM). Its C in app.c is
   the host-test path and the reference that
   tests/tools/test_c2asm_process_key_res.py compares this ASM with
   (APP_KEY_ASM=0). The ASM keeps every call, argument, state write and
   callee result of the C in the same order, and no callee sees a deeper
   stack than under the C. Session state is read only through the
   session_fact_* entries of transitions.inc. C holds the key. BREAK on a
   game-over restart prompt, which the C turns into N, jumps straight to
   session_reject_confirm. Blocks are ordered so that most jumps stay
   relative; pkey_one returns 1 and pkey_suppress suppresses the key first. */

#ifdef NETCHESSZX_HOST_SESSION_TEST
#error "process_key_asm.inc lacks the HOST_SESSION_TEST menu keys"
#endif

#ifdef NETCHESSZX_RECOVERY
#define APP_KEY_RESUME 1
#else
#define APP_KEY_RESUME 0
#endif

/* The ASM hard-codes these values. */
typedef char process_key_layout_check[
    sizeof(spectrum_editor_active) == 1u && sizeof(confirm_action) == 1u &&
    SPECTRUM_EDITOR_PREVIEW == 2u && CONFIRM_NONE == 0u &&
    CONFIRM_DISCONNECT == 1u && CONFIRM_RESET_ACCEPT == 3u &&
    CONFIRM_RESTART_GAME == 4u && CONFIRM_FILE_ERASE == 10u &&
    CONFIRM_NOTE_SAVE == 12u && CONFIRM_FILE_OVERWRITE == 13u &&
    SPECTRUM_EDITOR_NOTE_PROMPT_LEN == 9u &&
    NETCHESSZX_SESSION_ROLE_HOST == 0u &&
    KEY_UP == 0x81u && KEY_DOWN == 0x82u && KEY_LEFT == 0x83u &&
    KEY_RIGHT == 0x84u && KEY_CANCEL == 0x8au &&
    SPECTRUM_GUI_KEY_MENU == 0x90u &&
    SPECTRUM_FILEUI_ACT_IO == 0xfeu && SPECTRUM_FILEUI_ACT_FAIL == 0xffu &&
    SPECTRUM_GUI_MSG_PACK(SPECTRUM_GUI_MSG_RESTART_GAME_CONFIRM, SPECTRUM_GUI_MSG_KIND_ERROR) == 0x0113u &&
    SPECTRUM_GUI_MSG_PACK(SPECTRUM_GUI_MSG_RESET_REQUEST, SPECTRUM_GUI_MSG_KIND_ERROR) == 0x010au &&
    SPECTRUM_GUI_MSG_PACK(SPECTRUM_GUI_MSG_RESTART_REQUEST, SPECTRUM_GUI_MSG_KIND_ERROR) == 0x010bu &&
    SPECTRUM_GUI_MSG_PACK(SPECTRUM_GUI_MSG_RESTART_WAIT, SPECTRUM_GUI_MSG_KIND_WAIT) == 0x0232u &&
    SPECTRUM_GUI_MSG_PACK(SPECTRUM_GUI_MSG_OPPONENT_READY_GO, SPECTRUM_GUI_MSG_KIND_WAIT) == 0x0204u &&
    SPECTRUM_GUI_MSG_PACK(SPECTRUM_GUI_MSG_LOAD_WAITING_APPROVAL, SPECTRUM_GUI_MSG_KIND_WAIT) == 0x0221u &&
    SPECTRUM_GUI_MSG_PACK(SPECTRUM_GUI_MSG_TYPE_MOVE_CHAT, SPECTRUM_GUI_MSG_KIND_INFO) == 0x003bu &&
    SPECTRUM_GUI_MSG_PACK(SPECTRUM_GUI_MSG_WAITING_RESIGN_ACK, SPECTRUM_GUI_MSG_KIND_WAIT) == 0x023du
    ? 1 : -1];
#ifdef NETCHESSZX_RECOVERY
typedef char process_key_resume_check[CONFIRM_RESUME == 11u ? 1 : -1];
#endif
#if NETCHESSZX_ABOUT_HAS_CHANGELOG
typedef char process_key_chlog_check[
    NETCHESSZX_CHLOG_TITLE_ATTR_ADDR == 0x588cu &&
    NETCHESSZX_CHLOG_TITLE_ATTR == 0x45u ? 1 : -1];
#endif

static uint8_t process_local_key(uint8_t key) __naked __z88dk_fastcall
{
    (void)key;
#asm
    ld c,l
    ld a,(_spectrum_editor_active)
    cp 2
    jr nz,pkey_any
    ld a,(_confirm_action)
    or a
    push bc
    call nz,_input_stop_and_show_cursor
    pop bc
pkey_any:
    ld a,c
    or a
    ld l,1
    ret z
    push bc
    call _spectrum_gui_about_visible
    pop bc
    rr l
    jp c,pkey_page
    ld a,(_spectrum_editor_active)
    or a
    jr z,pkey_no_ed_cfm
    ld a,(_confirm_action)
    or a
    jr z,pkey_offer
    ld a,c
    cp 0x90
    jr nz,pkey_edit_go
    ld c,0x8a
pkey_edit_go:
    ld l,c
    jp pkey_edit
pkey_no_ed_cfm:
    ; After the game: S opens the statistics, BREAK answers a restart prompt.
    call _session_fact_game_over
    jr z,pkey_offer
    ld a,(_confirm_action)
    ld b,a
    sub 3
    cp 2
    ld a,c
    jr nc,pkey_over_stats
    cp 0x8a
    jp z,_session_reject_confirm
    cp 0x73
    jr nz,pkey_offer
pkey_stats:
    push bc
    call _spectrum_gui_fileui_visible
    pop bc
    inc l
    dec l
    jr nz,pkey_offer
    call _game_stats_open
    jr pkey_one_a
pkey_over_stats:
    cp 0x73
    jr nz,pkey_offer
    inc b
    dec b
    jr nz,pkey_offer
    call _session_fact_control_pending
    jr nz,pkey_offer
    call _session_fact_role
    jr nz,pkey_stats
pkey_offer:
    ld hl,_confirm_action
    ld a,c
    cp 13
    jr nz,pkey_confirm
    ld a,(hl)
    sub 4
    jr nz,pkey_confirm
    ld (hl),a
pkey_confirm:
    ld a,(hl)
    or a
    jp nz,pkey_cfm
    ; Peer and transfer gates.
    call _session_fact_peer
    jr nz,pkey_transfer
    ld a,c
    cp 0x8a
    jp z,pkey_setup
    call _notify_wait_opponent
    jr pkey_one_a
pkey_transfer:
    push bc
    call _restore_transfer_pending
    pop bc
    inc l
    dec l
    jr z,pkey_file
    ld a,c
    cp 0x8a
    ld hl,0x0221
    jp nz,pkey_notify_suppress
    call _restore_cancel_pending_request
    inc l
    dec l
    ret z
    jr pkey_one_a
pkey_edit:
    ld a,c
    cp 0x8a
    jr nz,pkey_edit_enter
    call _input_stop_and_show_cursor
    jr pkey_one_a
pkey_edit_enter:
    cp 13
    jp z,_input_submit
    ld a,(_spectrum_editor_active)
    cp 2
    jr nz,pkey_edit_hot
    call _netchesszx_setup_nav_key_alias
    xor a
    jr pkey_edit_key
pkey_edit_hot:
    push bc
    call _spectrum_editor_append_hot
    pop bc
    inc l
    dec l
    ld l,c
pkey_edit_key:
    call z,_netchesszx_input_edit_key_overlay
pkey_one_a:
    ld l,1
    ret
    ; FILE browser, help, menu, then the editor or the board.
pkey_file:
    push bc
    call _spectrum_gui_fileui_visible
    pop bc
    inc l
    dec l
    ld l,c
    jp nz,_fileui_process_key
    push bc
    call _spectrum_help_active
    pop bc
    inc l
    dec l
    jr z,pkey_menu
    ld a,c
    cp 0x90
    jr nz,pkey_help_step
    push bc
    call _spectrum_help_close
    call _spectrum_gui_restore_side_panels
    pop bc
pkey_menu:
    ld a,c
    cp 0x90
    jr nz,pkey_menu_key
    ld a,(_spectrum_editor_active)
    or a
    push bc
    call nz,_input_stop_and_show_cursor
    pop bc
pkey_menu_key:
    ld l,c
    call _spectrum_gui_handle_menu_key
    ld a,l
    or a
    jr z,pkey_one_b
    ld c,a
    ld a,(_spectrum_editor_active)
    or a
    jr nz,pkey_edit
    ld a,c
    cp 13
    jr nz,pkey_board_over
    call _session_fact_pending_ply
    jr nz,pkey_wait_ack
    call _cursor_hide
    ld l,1
    call _netchesszx_input_edit_begin_overlay
    ld hl,0x003b
    jp pkey_notify
pkey_help_step:
    ld l,c
    call _spectrum_help_step
    inc l
    dec l
    call z,_spectrum_gui_restore_side_panels
    jp pkey_suppress
pkey_wait_ack:
    call _notify_wait_opponent_ack
    jr pkey_one_b
pkey_board_over:
    call _session_fact_game_over
    jr z,pkey_nav
    ld a,c
    cp 0x8a
    jr z,pkey_setup
    call _spectrum_gui_hide_menu
    call _session_fact_resign_pending
    ld hl,0x023d
    jr nz,pkey_notify_suppress
    call _session_fact_control_pending
    jr z,pkey_over_idle
    call _notify_wait_opponent_ack
    jr pkey_suppress
pkey_over_idle:
    call _session_game_over_idle
    jr pkey_suppress
pkey_nav:
    ld l,c
    call _netchesszx_setup_nav_key_alias
    ld a,l
    cp 0x20
    jp z,_cursor_select_or_move
    sub 0x81
    cp 4
    call c,_cursor_move
pkey_one_b:
    ld l,1
    ret
    ; About or statistics page: any key closes it.
pkey_page:
IF NETCHESSZX_ABOUT_HAS_CHANGELOG
    push bc
    call _spectrum_gui_about_visible
    pop bc
    dec l
    ld a,c
    or 0x20
    xor 0x63
    or l
    jr nz,pkey_page_close
    ld a,(0x588c)
    cp 0x45
    jr z,pkey_page_close
    call _spectrum_render_chlog
    inc l
    dec l
    jr nz,pkey_suppress
pkey_page_close:
ENDIF
    call _about_restore_game
    ld a,(_confirm_action)
    ld hl,0x0113
    cp 4
    jr z,pkey_notify
    cp 3
    jr nz,pkey_page_wait
    call _session_fact_game_over
    ld hl,0x010a
    jr z,pkey_notify
    inc l
    jr pkey_notify
pkey_page_wait:
    call _session_fact_game_over
    ld hl,0x0232
    jr z,pkey_one
pkey_notify:
    call _spectrum_gui_notify_msg
pkey_one:
    ld l,1
    ret
pkey_setup:
    call _disconnect_to_setup
pkey_suppress:
    call _suppress_current_key
    jr pkey_one
pkey_notify_suppress:
    call _spectrum_gui_notify_msg
    jr pkey_suppress
    ; A Y/N prompt is up (A = its kind).
pkey_cfm:
    cp 13
    jr nz,pkey_file_alias
    ld a,c
    cp 0x8a
    jp z,_session_reject_confirm
    or 0x20
    cp 0x6e
    jp z,_session_reject_confirm
    cp 0x79
    jp nz,pkey_one
    call _fileui_save_selected
    jp pkey_suppress
pkey_file_alias:
    cp 10
    jr nz,pkey_alias_done
    ld l,c
    call _netchesszx_confirm_key_alias
    ld c,l
pkey_alias_done:
    ld a,c
    cp 0x6e
    jr z,pkey_no
    cp 0x79
    jr nz,pkey_one
    ld a,(_confirm_action)
IF APP_KEY_RESUME
    cp 11
    jr z,pkey_resume_yes
ENDIF
    cp 12
    jr z,pkey_note_yes
    cp 10
    jr nz,pkey_yes
    call _fileui_erase_selected
    ld a,l
    add a,2
    jp nc,_session_reject_confirm
    srl a
    ld (_confirm_action),a
    jr c,pkey_erase_fail
    call _fileui_io_error
    jr pkey_suppress
pkey_erase_fail:
    call _about_restore_game
    ld hl,_spectrum_app_overlay_load_error
    call _notify_error
    jr pkey_suppress
pkey_yes:
    dec a
    jp nz,_session_accept_confirm
    ld (_confirm_action),a
    call _spectrum_recovery_retire
    jr pkey_setup
pkey_no:
IF APP_KEY_RESUME
    ld a,(_confirm_action)
    sub 11
    jp nz,_session_reject_confirm
    ld (_confirm_action),a
    call _spectrum_recovery_retire
    ld hl,0x0204
    jp pkey_notify_suppress
pkey_resume_yes:
    xor a
    ld (_confirm_action),a
    ld h,a
    ld l,a
    call _local_load_game
    jp pkey_suppress
ELSE
    jp _session_reject_confirm
ENDIF
pkey_note_yes:
    ; The bare comment word ends at local_input+8; any other note
    ; starts at +9.
    xor a
    ld (_confirm_action),a
    ld hl,NETCHESSZX_LOWRAM_LOCAL_INPUT_ADDR+8
    or (hl)
    jr z,pkey_note_go
    inc hl
pkey_note_go:
    call _note_store
    jp pkey_suppress
#endasm
}
