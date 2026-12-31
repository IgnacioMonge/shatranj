SECTION code_user

PUBLIC test_start
PUBLIC test_done
PUBLIC test_result
PUBLIC _setup_choice
PUBLIC _setup_focus_choice
PUBLIC _setup_focus_board_theme
PUBLIC _setup_game_focus
PUBLIC _setup_defined_mask
PUBLIC _setup_visible_mask
PUBLIC _setup_cursor
PUBLIC _setup_room_editing
PUBLIC _setup_edit_row
PUBLIC _setup_timezone_text
PUBLIC _setup_timezone_value
PUBLIC _setup_config_dirty
PUBLIC _setup_time_focus
PUBLIC _setup_action_focus
PUBLIC _setup_port_text
PUBLIC _setup_edit_backup
PUBLIC _netchesszx_review_flags
PUBLIC _netchesszx_review_every_x
PUBLIC _netchesszx_session_role
PUBLIC _netchesszx_transport
PUBLIC _netchesszx_local_color
PUBLIC _netchesszx_host_color
PUBLIC _netchesszx_host_color_ready
PUBLIC _netchesszx_notation
PUBLIC _netchesszx_movement_hints
PUBLIC _netchesszx_board_theme_index
PUBLIC _netchesszx_piece_set_index
PUBLIC _netchesszx_timezone
PUBLIC _netchesszx_timezone_last
PUBLIC _netchesszx_rtc_available
PUBLIC _netchesszx_direct_port
PUBLIC _edit_buf
PUBLIC _edit_max
PUBLIC _spectrum_gui_edit_bind
PUBLIC _spectrum_gui_edit_key
PUBLIC _spectrum_gui_edit_hide
PUBLIC _spectrum_gui_edit_show
PUBLIC _spectrum_append_u16
PUBLIC _spectrum_info_line
PUBLIC _spectrum_next_3d_start_view
PUBLIC _netchesszx_audio_mute
PUBLIC _setup_restart_requested
IFDEF NETCHESSZX_SPECTRANEXT
PUBLIC _spxn_xfs_firmware_probe
ENDIF

EXTERN _time_config_step_ovl_entry
EXTERN _time_config_init_ovl_entry
EXTERN _time_config_ui_ovl_entry
EXTERN _time_config_commit_ovl_entry

CTX_KEY    EQU 0x5fe0
CTX_FORCE  EQU 0x5fe1
CTX_ACTION EQU 0x5fe4
CTX_NOTICE EQU 0x5fe5
CTX_FLAGS  EQU 0x5fe6
CTX_UPD    EQU 0x5fe7
ROW_TIME   EQU 4
ROW_NAME   EQU 11

INCLUDE "asm/app/player_name_layout.inc"
IFDEF NETCHESSZX_SPECTRANEXT
INCLUDE "asm/app/link_match_layout.inc"
ENDIF

test_start:
    ld sp, 0xff00
    ld a, 0xff
    ld (test_result), a
    xor a
    ld (0x5fed), a
    ld (CTX_UPD), a
IFNDEF NETCHESSZX_NEXT
    ; Offline COLOR belongs to the human, independently of saved JOIN and
    ; host COLOR. Commit and an in-Setup SAVE preserve network identity.
    ld a, 1
    ld (_netchesszx_session_role), a
    ld (_setup_choice), a
    ld (_netchesszx_transport), a
    ld (_setup_choice + 1), a
    xor a
    ld (_netchesszx_host_color), a
    ld (_netchesszx_host_color_ready), a
    ld b, 2
test_computer_color:
    push bc
    ld a, b
    dec a
    ld (_setup_choice + 2), a
    ld hl, 0xc001
    ld (_setup_defined_mask), hl
    call _time_config_commit_ovl_entry
    pop bc
    ld a, (_netchesszx_local_color)
    inc a
    cp b
    jp nz, test_bad_save_success
    ld a, (_netchesszx_review_flags)
    and 8                        ; SAVE keeps GAME: CPU.
    jp z, test_bad_save_success
    ld hl, 0xc001
    ld (CTX_FORCE), hl
    ld a, 7
    ld (CTX_KEY), a
    push bc
    call _time_config_init_ovl_entry
    pop bc
    ld a, (_setup_choice + 2)
    inc a
    cp b
    jp nz, test_bad_save_success
    ld a, (_setup_focus_choice + 2)
    inc a
    cp b
    jp nz, test_bad_save_success
    ld a, (_netchesszx_session_role)
    dec a
    jp nz, test_bad_save_success
    ld a, (_netchesszx_transport)
    dec a
    jp nz, test_bad_save_success
    ld a, (_netchesszx_host_color)
    or a
    jp nz, test_bad_save_success
    ld a, (_netchesszx_host_color_ready)
    or a
    jp nz, test_bad_save_success
    ld a, 13
    ld (CTX_KEY), a
    ld a, 2
    ld (_setup_action_focus), a
    push bc
    call _time_config_step_ovl_entry
    pop bc
    ld a, (CTX_ACTION)
    cp 3
    jp nz, test_bad_save_action
    djnz test_computer_color
ENDIF

    ; Missing (0), invalid (4) and I/O-error (5) boot records open the full
    ; menu with CREATE+DIRECT defaults, dirty SAVE/START, and cursor on GAME.
    xor a
    ld (_netchesszx_session_role), a
    ld (_netchesszx_host_color), a
    inc a
    ld (_netchesszx_local_color), a
    ld hl, 0x3003
    ld (CTX_FORCE), hl
    ld (_setup_defined_mask), hl
    ld a, 4                        ; Invalid boot record.
    ld (CTX_KEY), a
    call _time_config_init_ovl_entry
    ld hl, (_setup_defined_mask)
    ld de, 0x0fff
    or a
    sbc hl, de
    jp nz, test_bad_identity
    ld a, (_setup_cursor)
    or a
    jp nz, test_bad_identity
    ld a, (_setup_config_dirty)
    dec a
    jp nz, test_bad_identity
    ld a, (_setup_action_focus)
    dec a
    jp nz, test_bad_identity
    ; Boot error 5 (I/O) has bit 0 set without bit 1: still dirty on GAME.
    ld a, 5
    ld (CTX_KEY), a
    call _time_config_init_ovl_entry
    ld a, (_setup_cursor)
    or a
    jp nz, test_bad_identity
    ld a, (_setup_config_dirty)
    dec a
    jp nz, test_bad_identity
    ld a, (_setup_action_focus)
    dec a
    jp nz, test_bad_identity
    ; No link: the same record opens as GAME: CPU, answered and focused.
    ld a, 2
    ld (_setup_restart_requested), a
    ld a, 4
    ld (CTX_KEY), a
    call _time_config_init_ovl_entry
    xor a
    ld (_setup_restart_requested), a
    ld hl, (_setup_defined_mask)
    ld de, 0xcfff
    or a
    sbc hl, de
    jp nz, test_bad_identity
    ; A saved GAME: REVIEW stays REVIEW without a link.
    ld a, 2
    ld (_setup_restart_requested), a
    ld (CTX_KEY), a
    ld hl, _netchesszx_review_flags
    set 6, (hl)
    call _time_config_init_ovl_entry
    xor a
    ld (_setup_restart_requested), a
    ld hl, _netchesszx_review_flags
    res 6, (hl)
    ld a, (_setup_defined_mask + 1)
    and 0xf0
    cp 0x30
    jp nz, test_bad_identity
    ld a, 10
    ld (CTX_KEY), a
    call _time_config_init_ovl_entry
    ld hl, (_setup_defined_mask)
    ld de, 0xcfff
    or a
    sbc hl, de
    jp nz, test_bad_identity
    ld a, (_setup_choice + 2)
    dec a
    jp nz, test_bad_identity
    ld a, (_setup_focus_choice + 2)
    dec a
    jp nz, test_bad_identity
    ld a, (_setup_config_dirty)
    dec a
    jp nz, test_bad_identity

    ; SAVE success reinitialises a complete menu as clean EDIT/START with
    ; START focused. The app restores visible_mask before invoking this UI.
    ld a, 'X'
    ld (PEER_NAME), a
    ld (PLAYER_NAME_LINE), a
IFDEF NETCHESSZX_SPECTRANEXT
    ld (LINK_MATCH_SAVED_NAME), a
    xor a
    ld (LINK_MATCH_PHASE), a
ENDIF
    ld a, 3
    ld (CTX_KEY), a
    call _time_config_init_ovl_entry
    ld a, (_setup_choice + 2)
    or a
    jp nz, test_bad_identity
IFDEF NETCHESSZX_SPECTRANEXT
    ld a, (LINK_MATCH_SAVED_NAME)
    cp 0xfe
    jp nz, test_bad_name_prefix
    ; An in-Setup SAVE with a live lobby (LINK_MATCH_PHASE != 0) keeps the
    ; captured cartridge name instead of marking it unread again.
    ld a, 'M'
    ld (LINK_MATCH_SAVED_NAME), a
    ld a, 5
    ld (LINK_MATCH_PHASE), a
    ld a, 3
    ld (CTX_KEY), a
    call _time_config_init_ovl_entry
    xor a
    ld (LINK_MATCH_PHASE), a
    ld a, (LINK_MATCH_SAVED_NAME)
    cp 'M'
    jp nz, test_bad_name_prefix
ENDIF
    ld a, (PEER_NAME)
    or a
    jp nz, test_bad_name_prefix
    ld hl, PLAYER_NAME_LINE
    ld de, test_name_prefix
    ld b, 6
test_check_name_prefix:
    ld a, (de)
    cp (hl)
    jp nz, test_bad_name_prefix
    inc hl
    inc de
    djnz test_check_name_prefix
    ; Init keeps a valid saved name and drops a damaged one.
    ld hl, test_name_valid
    call test_init_with_name
    ld a, (PLAYER_NAME)
    cp 'A'
    jp nz, test_bad_name_prefix
    ld a, (PLAYER_NAME + 9)
    cp 'Z'
    jp nz, test_bad_name_prefix
    ld hl, test_name_damaged
    call test_init_with_name
    ld a, (PLAYER_NAME)
    or a
    jp nz, test_bad_name_prefix
    ; Eleven valid characters and no NUL: the tail lost its terminator, so
    ; the name is dropped, not truncated, and the scan stops at the tail.
    ld hl, test_name_unterminated
    call test_init_with_name
    ld a, (PLAYER_NAME)
    or a
    jp nz, test_bad_name_prefix
    ld a, 3
    ld (CTX_KEY), a
    call _time_config_init_ovl_entry
    ld hl, (_setup_defined_mask)
    ld de, 0x0fff
    or a
    sbc hl, de
    jp nz, test_bad_save_success
    ld hl, (_setup_visible_mask)
    ld a, h
    or l
    jp nz, test_bad_save_success
    ld a, (_setup_cursor)
    cp 10
    jp nz, test_bad_save_success
    ld a, (_setup_config_dirty)
    or a
    jp nz, test_bad_save_success
    ld a, (_setup_action_focus)
    cp 2
    jp nz, test_bad_save_success
    ld a, (CTX_FLAGS)
    cp 0x30
    jp nz, test_bad_save_success
    ld hl, 0x0fff
    ld (_setup_visible_mask), hl
    ld a, 0x20
    ld (CTX_FLAGS), a
    ld a, 0x0e
    ld (0x517c), a
    ld a, 0xee
    ld (0x517d), a
    ld a, 0xce
    ld (0x517e), a
    call _time_config_ui_ovl_entry
    ld de, test_action_edit
    call test_compare_action
    jp nz, test_bad_save_success
    ld a, (0x5a72)
    cp 0x07
    jp nz, test_bad_save_success
    ld a, (0x5a76)
    cp 0x46
    jp nz, test_bad_save_success
    ld a, (0x5a79)
    cp 0x45
    jp nz, test_bad_save_success
    ld a, (0x5a7c)
    cp 0x38
    jp nz, test_bad_save_success
    ld a, (0x5a7f)
    cp 0x07
    jp nz, test_bad_save_success
    ld a, (0x517c)
    cp 0x3b
    jp nz, test_bad_save_success
    ld a, (0x517d)
    cp 0xbb
    jp nz, test_bad_save_success
    ld a, (0x517e)
    cp 0x38
    jp nz, test_bad_save_success

    ; SAVE failure reinitialises the same complete menu as dirty SAVE/START
    ; with SAVE focused, so retry and START remain available.
    ld a, 2
    ld (CTX_KEY), a
    call _time_config_init_ovl_entry
    ld hl, (_setup_defined_mask)
    ld de, 0x0fff
    or a
    sbc hl, de
    jp nz, test_bad_save_failure
    ld a, (_setup_cursor)
    cp 10
    jp nz, test_bad_save_failure
    ld a, (_setup_config_dirty)
    cp 1
    jp nz, test_bad_save_failure
    ld a, (_setup_action_focus)
    cp 1
    jp nz, test_bad_save_failure
    ld hl, 0x0fff
    ld (_setup_visible_mask), hl
    ld a, 0x20
    ld (CTX_FLAGS), a
    call _time_config_ui_ovl_entry
    ld de, test_action_save
    call test_compare_action
    jp nz, test_bad_save_failure
    ld a, (0x5a79)
    cp 0x38
    jp nz, test_bad_save_failure
    ld a, 32
    ld (CTX_KEY), a
    call _time_config_step_ovl_entry
    ld a, (CTX_ACTION)
    cp 4
    jp nz, test_bad_save_action

    ; Clean complete state invokes START directly; choosing EDIT returns to
    ; GAME without dirtying the saved configuration.
    ld a, 3
    ld (CTX_KEY), a
    call _time_config_init_ovl_entry
    ld a, 32
    ld (CTX_KEY), a
    call _time_config_step_ovl_entry
    ld a, (CTX_ACTION)
    cp 3
    jp nz, test_bad_save_action

    ; START and SAVE go to a missing endpoint; only CREATE+DIRECT's fixed IP
    ; (and REVIEW and CPU, which use no network) may stay undefined.
    ld hl, 0x0ff3
    ld bc, 0x0001                ; JOIN, DIRECT: the IP
    ld de, 0x0302
    call test_missing_endpoint
    ld hl, 0x0ff7
    ld bc, 0x0001                ; JOIN, DIRECT: the port
    ld de, 0x0503
    call test_missing_endpoint
    ld hl, 0x0ff3
    ld bc, 0x0101                ; JOIN, MQTT: the room
    ld de, 0x0402
    call test_missing_endpoint
    ld hl, 0x0ff3
    ld bc, 0x0000                ; CREATE, DIRECT: the port
    ld de, 0x0503
    call test_missing_endpoint
    ld hl, 0x0ffb
    ld bc, 0x0000
    ld de, 0x000a
    call test_missing_endpoint
    ld hl, 0xcff3
    ld bc, 0x0001
    call test_missing_endpoint
    ld a, 3
    ld (CTX_KEY), a
    call _time_config_init_ovl_entry

    ; HELP (0), SAVE/EDIT (1), START/LOAD (2): LEFT reaches SAVE then HELP and
    ; stops; ENTER on HELP returns ACTION_HELP (7); RIGHT steps back to START.
    ld a, 0x83
    ld (CTX_KEY), a
    call _time_config_step_ovl_entry
    ld a, (_setup_action_focus)
    cp 1
    jp nz, test_bad_review
    ld a, 0x83
    ld (CTX_KEY), a
    call _time_config_step_ovl_entry
    ld a, (_setup_action_focus)
    or a
    jp nz, test_bad_review
    ld a, 0x83
    ld (CTX_KEY), a
    call _time_config_step_ovl_entry
    ld a, (_setup_action_focus)
    or a
    jp nz, test_bad_review
    ld a, 13
    ld (CTX_KEY), a
    call _time_config_step_ovl_entry
    ld a, (CTX_ACTION)
    cp 7
    jp nz, test_bad_review
    ld a, 0x84
    ld (CTX_KEY), a
    call _time_config_step_ovl_entry
    ld a, (_setup_action_focus)
    cp 1
    jp nz, test_bad_review
    ld a, 0x84
    ld (CTX_KEY), a
    call _time_config_step_ovl_entry
    ld a, (_setup_action_focus)
    cp 2
    jp nz, test_bad_review

    ; A saved GAME: REVIEW opens with EDIT/LOAD and LOAD focused.
    ld a, 0x40
    ld (_netchesszx_review_flags), a
    ld a, 3
    ld (CTX_KEY), a
    call _time_config_init_ovl_entry
    ld a, (_setup_defined_mask + 1)
    and 0x30
    cp 0x30
    jp nz, test_bad_review
    ld a, (_setup_action_focus)
    cp 2
    jp nz, test_bad_review
    ; In-Setup SAVE keeps the unfinished network answers and REVIEW focus.
    ld hl, 0x3003
    ld (CTX_FORCE), hl
    ld a, 7
    ld (CTX_KEY), a
    call _time_config_init_ovl_entry
    ld hl, (_setup_defined_mask)
    ld de, 0x3003
    or a
    sbc hl, de
    jp nz, test_bad_review
    ld hl, _setup_defined_mask + 1
    set 4, (hl)
    ld a, 1
    ld (_setup_action_focus), a
    ld hl, 0x0fff
    ld (_setup_visible_mask), hl
    ld a, 0x20
    ld (CTX_FLAGS), a
    ld a, 0x0e
    ld (0x517c), a
    call _time_config_ui_ovl_entry
    ld de, test_action_review
    call test_compare_action
    jp nz, test_bad_review
    ld a, (0x5a79)
    cp 0x38
    jp nz, test_bad_review
    ld a, (0x5a7c)
    cp 0x44
    jp nz, test_bad_review
    ld a, (0x517c)
    cp 0x0e
    jp nz, test_bad_review
    ; EDIT returns to GAME, preserving REVIEW and the clean state.
    ld a, 13
    ld (CTX_KEY), a
    call _time_config_step_ovl_entry
    ld a, (_setup_cursor)
    or a
    jp nz, test_bad_review
    ld a, 10
    ld (_setup_cursor), a
    ; Dirty SAVE still saves; LOAD remains independently reachable.
    ld a, 1
    ld (_setup_config_dirty), a
    ld a, 13
    ld (CTX_KEY), a
    call _time_config_step_ovl_entry
    ld a, (CTX_ACTION)
    cp 4
    jp nz, test_bad_review
    ld a, 0x84
    ld (CTX_KEY), a
    call _time_config_step_ovl_entry
    ld a, (_setup_action_focus)
    cp 2
    jp nz, test_bad_review
    ld a, 32
    ld (CTX_KEY), a
    call _time_config_step_ovl_entry
    ld a, (CTX_ACTION)
    cp 6
    jp nz, test_bad_review
    ld a, (_setup_config_dirty)
    dec a
    jp nz, test_bad_review

    ; Under REVIEW TIME's cursor row holds AUTO, EVERY, NOTES and INFO
    ; (_setup_action_focus 0-3), which MENU_CONFIG prints as TIME's row. ENTER
    ; flips AUTO, NOTES or INFO (flag bits 2, 4, 5), rolls it and RENDERs
    ; both lines (AUTO brings EVERY in or out). LEFT/RIGHT stay on their
    ; line and skip EVERY while AUTO is off. ENTER on EVERY types 1-99
    ; seconds over an empty field (stored XOR 3); 0 or nothing keeps the
    ; value; a sign is not passed to the field.
    ld a, ROW_TIME
    ld (_setup_cursor), a
    xor a
    ld (_setup_action_focus), a
    ld (_netchesszx_review_flags), a
    ld (_netchesszx_review_every_x), a
    ld a, 0x84
    call test_review_key
    ld a, (_setup_action_focus)
    or a
    jp nz, test_bad_review_options
    ld a, 13
    ld bc, 0x2b04
    call test_review_toggle
    jp nz, test_bad_review_options
    ld a, 0x84
    call test_review_key
    ld a, (_setup_action_focus)
    dec a
    jp nz, test_bad_review_options
    ld a, (CTX_FLAGS)
    cp 0x02
    jp nz, test_bad_review_options
    ld a, 13
    call test_review_key
    ld a, (_setup_room_editing)
    dec a
    jp nz, test_bad_review_every
    ld a, (_setup_edit_row)
    cp ROW_TIME
    jp nz, test_bad_review_every
    ld hl, (_edit_buf)
    ld de, _setup_edit_backup + 6
    or a
    sbc hl, de
    jp nz, test_bad_review_every
    ld a, (de)
    or a
    jp nz, test_bad_review_every
    ld a, (CTX_FLAGS)
    cp 0x1d
    jp nz, test_bad_review_every
    xor a
    ld (edit_key_seen), a
    ld a, '+'
    call test_review_key
    ld a, (edit_key_seen)
    or a
    jp nz, test_bad_review_every
    ld a, '7'
    call test_review_key
    ld a, (edit_key_seen)
    cp '7'
    jp nz, test_bad_review_every
    ld a, (CTX_FLAGS)
    cp 0x15
    jp nz, test_bad_review_every
    ld a, (CTX_FORCE)
    cp 0x10
    jp nz, test_bad_review_every
    ; The stub editor leaves the buffer alone: type it here.
    ld hl, '7'
    ld (_setup_edit_backup + 6), hl
    ld a, 13
    call test_review_key
    ld a, (_netchesszx_review_every_x)
    cp 7 ^ 3
    jp nz, test_bad_review_every
    ld a, (_setup_room_editing)
    or a
    jp nz, test_bad_review_every
    ld a, (CTX_FLAGS)
    cp 0x3d
    jp nz, test_bad_review_every
    ld a, 32
    call test_review_key
    ld hl, '0'
    ld (_setup_edit_backup + 6), hl
    ld a, 13
    call test_review_key
    ld a, 32
    call test_review_key
    ld a, 13
    call test_review_key
    ld a, (_netchesszx_review_every_x)
    cp 7 ^ 3
    jp nz, test_bad_review_every
    ld a, (_setup_room_editing)
    or a
    jp nz, test_bad_review_every
    ; TIME is not drawn under REVIEW.
    ld hl, 0
    ld (last_time_line), hl
    ld a, 0x10
    ld (CTX_FLAGS), a
    call _time_config_ui_ovl_entry
    ld hl, (last_time_line)
    ld a, h
    or l
    jp nz, test_bad_review_options
    ld a, 0x83
    call test_review_key
    ld a, (_setup_action_focus)
    or a
    jp nz, test_bad_review_options
    ld a, 2
    ld (_setup_action_focus), a
    ld a, 32
    ld bc, 0x2b14
    call test_review_toggle
    jp nz, test_bad_review_options
    ld a, 0x84
    call test_review_key
    ld a, 13
    ld bc, 0x2b34
    call test_review_toggle
    jp nz, test_bad_review_options
    ld a, 0x83
    call test_review_key
    ld a, (_setup_action_focus)
    cp 2
    jp nz, test_bad_review_options
    xor a
    ld (_netchesszx_review_flags), a
    ld a, 10
    ld (_setup_cursor), a
    ld hl, _setup_defined_mask + 1
    res 4, (hl)
    ; Repaint the same loaded overlay after REVIEW, in both editable states.
    ld a, 1
    ld (_setup_config_dirty), a
    ld a, 0x20
    ld (CTX_FLAGS), a
    call _time_config_ui_ovl_entry
    ld de, test_action_save
    call test_compare_action
    jp nz, test_bad_save_failure
    xor a
    ld (_setup_config_dirty), a
    call _time_config_ui_ovl_entry
    ld de, test_action_edit
    call test_compare_action
    jp nz, test_bad_save_success
    ld a, 1
    ld (_setup_action_focus), a
    ld a, 32
    ld (CTX_KEY), a
    call _time_config_step_ovl_entry
    ld a, (_setup_cursor)
    or a
    jp nz, test_bad_save_action
    ld a, (_setup_config_dirty)
    or a
    jp nz, test_bad_save_action
    ld a, (CTX_FORCE)
    cp 1
    jp nz, test_bad_save_action
    ld a, (CTX_FLAGS)
    cp 0x2a
    jp nz, test_bad_save_action

    ; TIME draws the marker beside the focused source and moves it without
    ; replacing the existing BRIGHT focus attributes.
    ld hl, test_timezone_valid
    ld de, _setup_timezone_text
    ld bc, 4
    ldir
    ld a, ROW_TIME
    ld (_setup_cursor), a
    ld hl, 0x0fff
    ld (_setup_visible_mask), hl
    ld a, 1
    ld (_netchesszx_rtc_available), a
    xor a
    ld (_setup_time_focus), a
    ld a, 0x10
    ld (CTX_FLAGS), a
    call _time_config_ui_ovl_entry
    ld hl, (last_info_line)
    ld de, 6
    add hl, de
    ld a, (hl)
    cp 92
    jp nz, test_bad_time_marker
    ld de, 10
    add hl, de
    ld a, (hl)
    cp ' '
    jp nz, test_bad_time_marker
    ld a, 1
    ld (_setup_time_focus), a
    call _time_config_ui_ovl_entry
    ld hl, (last_info_line)
    ld de, 6
    add hl, de
    ld a, (hl)
    cp ' '
    jp nz, test_bad_time_marker
    ld de, 10
    add hl, de
    ld a, (hl)
    cp 92
    jp nz, test_bad_time_marker

    ; Accepting RTC paints TIME from the step itself, already without its
    ; marker: the resident's timezone action reuses the overlay context
    ; (RTC probe, clock sync) before it asks for the repaint.
    ld a, ROW_TIME
    ld (_setup_cursor), a
    xor a
    ld (_setup_time_focus), a
    ld (_setup_room_editing), a
    ld hl, 0
    ld (last_time_line), hl
    ld a, 13
    ld (CTX_KEY), a
    call _time_config_step_ovl_entry
    ld a, (_setup_cursor)
    cp ROW_NAME
    jp nz, test_bad_rtc_accept
    ld a, (CTX_ACTION)
    cp 5
    jp nz, test_bad_rtc_accept
    ; The TIME line itself (not ACTION, drawn after it) has neither marker.
    ld hl, (last_time_line)
    ld a, h
    or l
    jp z, test_bad_rtc_accept
    ld de, 6
    add hl, de
    ld a, (hl)
    cp ' '
    jp nz, test_bad_rtc_accept
    ld de, 10
    add hl, de
    ld a, (hl)
    cp ' '
    jp nz, test_bad_rtc_accept

    ; ENTER on a valid displayed UTC value opens it for editing. This must
    ; work even when RTC is available and UTC is the selected fallback.
    ld hl, test_timezone_valid
    ld de, _setup_timezone_text
    ld bc, 4
    ldir
    ld a, ROW_TIME
    ld (_setup_cursor), a
    ld a, 1
    ld (_setup_time_focus), a
    ld a, 1
    ld (_netchesszx_rtc_available), a
    xor a
    ld (_setup_room_editing), a
    ; Arrows switch TIME values without opening the editor.
    ld a, 0x83
    ld (CTX_KEY), a
    call _time_config_step_ovl_entry
    ld a, (_setup_time_focus)
    or a
    jp nz, test_bad_accept
    ld a, (_setup_room_editing)
    or a
    jp nz, test_bad_accept
    ld a, 0x84
    ld (CTX_KEY), a
    call _time_config_step_ovl_entry
    ld a, (_setup_time_focus)
    cp 1
    jp nz, test_bad_accept
    ld a, (_setup_room_editing)
    or a
    jp nz, test_bad_accept
    ld a, 13
    ld (CTX_KEY), a
    call _time_config_step_ovl_entry
    ld a, (_setup_room_editing)
    cp 1
    jp nz, test_bad_accept
    ld a, (_setup_cursor)
    cp ROW_TIME
    jp nz, test_bad_accept
    ld a, (_setup_edit_row)
    cp ROW_TIME
    jp nz, test_bad_accept
    ld a, 13
    ld (CTX_KEY), a
    call _time_config_step_ovl_entry
    ld a, (CTX_ACTION)
    cp 5
    jp nz, test_bad_timezone_action
    ; Accepting TIME hands focus to NAME, the next row on screen.
    ld a, (_setup_cursor)
    cp ROW_NAME
    jp nz, test_bad_timezone_action
    ld a, (_setup_defined_mask)
    and 0x10
    jp z, test_bad_timezone_action

    ; An invalid displayed UTC value still opens the editor.
    ld hl, test_timezone_invalid
    ld de, _setup_timezone_text
    ld bc, 4
    ldir
    ld a, ROW_TIME
    ld (_setup_cursor), a
    xor a
    ld (_netchesszx_rtc_available), a
    ld (_setup_room_editing), a
    ld a, 32
    ld (CTX_KEY), a
    call _time_config_step_ovl_entry
    ld a, (_setup_room_editing)
    cp 1
    jp nz, test_bad_invalid
    xor a
    ld (_setup_room_editing), a

    ; Outside editing, ordinary characters cannot open the TIME editor.
    ld hl, test_timezone_valid
    ld de, _setup_timezone_text
    ld bc, 4
    ldir
    ld a, ROW_TIME
    ld (_setup_cursor), a
    ld a, '-'
    ld (CTX_KEY), a
    call _time_config_step_ovl_entry
    ld a, (_setup_room_editing)
    or a
    jp nz, test_bad_direct_edit
    ld a, (_setup_timezone_text)
    cp '+'
    jp nz, test_bad_direct_edit

    ; Digits are ignored too; SPACE/ENTER is the only entry to editing.
    xor a
    ld (edit_key_seen), a
    ld a, '7'
    ld (CTX_KEY), a
    call _time_config_step_ovl_entry
    ld a, (_setup_room_editing)
    or a
    jp nz, test_bad_direct_edit
    ld a, (edit_key_seen)
    or a
    jp nz, test_bad_direct_edit

    ; With RTC focused, typing is ignored and cannot open UTC editing.
    xor a
    ld (_setup_room_editing), a
    ld (_setup_time_focus), a
    ld a, 1
    ld (_netchesszx_rtc_available), a
    ld a, '8'
    ld (CTX_KEY), a
    call _time_config_step_ovl_entry
    ld a, (_setup_room_editing)
    or a
    jp nz, test_bad_rtc_typing
    ld a, (CTX_FLAGS)
    or a
    jp nz, test_bad_rtc_typing

    ; Committing Setup transfers the choices, without keeping a second copy.
    ld a, 1
    ld (_setup_choice), a
    xor a
    ld (_setup_choice + 1), a
    ld (_setup_choice + 2), a
    call _time_config_commit_ovl_entry
    ld a, (_netchesszx_session_role)
    dec a
    jp nz, test_bad_identity
    ld a, (_netchesszx_transport)
    or a
    jp nz, test_bad_identity
    ld a, (_netchesszx_local_color)
    dec a
    jp nz, test_bad_identity
    ld a, (_netchesszx_host_color_ready)
    or a
    jp nz, test_bad_identity

    xor a
    ld (_setup_choice), a
    ld a, 1
    ld (_setup_choice + 1), a
    ld (_setup_choice + 2), a
    call _time_config_commit_ovl_entry
    ld a, (_netchesszx_local_color)
    dec a
    jp nz, test_bad_identity
    ld a, (_netchesszx_host_color_ready)
    dec a
    jp nz, test_bad_identity

    ; Reused workspace rebuilds from the current identity, not old choices.
    xor a
    ld (_setup_choice + 2), a
    ld (CTX_KEY), a
    call _time_config_init_ovl_entry
    ld a, (_setup_choice + 2)
    dec a
    jp nz, test_bad_identity
IFDEF NETCHESSZX_SPECTRANEXT
    ; LINK focus starts on the stored link: MQTT 0, DIRECT 1, MATCH 2.
    ld a, 1
    ld (_netchesszx_transport), a
    ld (LINK_MATCH), a
    ld c, LINK_FOCUS_MQTT
    call test_init_link_focus
    xor a
    ld (_netchesszx_transport), a
    ld c, LINK_FOCUS_MATCH
    call test_init_link_focus
    xor a
    ld (LINK_MATCH), a
    ld c, LINK_FOCUS_DIRECT
    call test_init_link_focus

    ; Matchmaking needs firmware 1.2 or later, compared as numbers.
    ld hl, test_fw_1_2
    ld a, 1
    call test_fw_case
    ld hl, test_fw_1_10
    ld a, 1
    call test_fw_case
    ld hl, test_fw_2_0
    ld a, 1
    call test_fw_case
    ld hl, test_fw_1_1
    xor a
    call test_fw_case
    ld hl, test_fw_0_9
    xor a
    call test_fw_case
    ld hl, test_fw_1
    xor a
    call test_fw_case
    ; No operation 15 (older than 1.0): the stale reply is not parsed.
    ld a, 1
    ld (test_fw_l), a
    ld hl, test_fw_1_2
    xor a
    call test_fw_case
    xor a
    ld (test_fw_l), a
    ; The reply buffer lies outside the overlay page (0x2000-0x2fff).
    ld a, (test_fw_buf + 1)
    sub 0x20
    cp 0x10
    jp c, test_bad_fw_buffer

    ; 1.1 firmware: a saved MATCH record opens as an unsaved DIRECT menu on
    ; GAME with the LINK focus on DIRECT (and endpoint rows cleared for JOIN).
    ld hl, test_fw_1_1
    ld (test_fw_reply), hl
    ld a, 1
    ld (_netchesszx_session_role), a
    ld (LINK_MATCH), a
    call test_init_saved
    ld a, (LINK_MATCH)
    or a
    jp nz, test_bad_match_fallback
    ld a, (LINK_FOCUS)
    cp LINK_FOCUS_DIRECT
    jp nz, test_bad_match_fallback
    ld hl, (_setup_defined_mask)
    ld de, 0x0ff3
    or a
    sbc hl, de
    jp nz, test_bad_match_fallback
    ld a, (_setup_cursor)
    or a
    jp nz, test_bad_match_fallback
    ld a, (_setup_config_dirty)
    dec a
    jp nz, test_bad_match_fallback
    xor a
    ld (_netchesszx_session_role), a
    ; The same firmware leaves a saved DIRECT record complete and clean.
    call test_init_saved
    call test_check_saved_complete
    ; Matchmaking firmware keeps a saved MATCH record as it is.
    ld hl, test_fw_1_2
    ld (test_fw_reply), hl
    ld a, 1
    ld (LINK_MATCH), a
    call test_init_saved
    ld a, (LINK_MATCH)
    dec a
    jp nz, test_bad_match_fallback
    ld a, (LINK_FOCUS)
    cp LINK_FOCUS_MATCH
    jp nz, test_bad_match_fallback
    call test_check_saved_complete
ENDIF

    ; CAPS+1 (0x90) no longer opens a taboption menu in Setup.
    xor a
    ld (0x5fed), a
    ld (CTX_ACTION), a
    ld a, 0x90
    ld (CTX_KEY), a
    call _time_config_step_ovl_entry
    ld a, (0x5fed)
    or a
    jp nz, test_bad_menu
    ld a, (CTX_ACTION)
    or a
    jp nz, test_bad_menu

    ; Conditional UPDATE button on Row 19 (CTX_UPD = 2): cols 18..21 in bright red (0x42),
    ; HELP/EDIT/START shifted right by 4 cells, focus 3 selectable via LEFT from HELP.
    xor a
    ld (_setup_action_focus), a
    ld (_setup_config_dirty), a
    ld a, 10
    ld (_setup_cursor), a
    ld hl, 0x0fff
    ld (_setup_defined_mask), hl
    ld (_setup_visible_mask), hl
    ld a, 2
    ld (CTX_UPD), a
    ld a, 0x83
    ld (CTX_KEY), a
    call _time_config_step_ovl_entry
    ld a, (_setup_action_focus)
    cp 3
    jp nz, test_bad_menu
    ld a, 0x83
    ld (CTX_KEY), a
    call _time_config_step_ovl_entry
    ld a, (_setup_action_focus)
    cp 3
    jp nz, test_bad_menu
    ld a, 0x20
    ld (CTX_FLAGS), a
    ld a, 0x0e
    ld (0x517c), a
    ld a, 0xee
    ld (0x517d), a
    ld a, 0xce
    ld (0x517e), a
    call _time_config_ui_ovl_entry
    ld de, test_action_upd
    call test_compare_action
    jp nz, test_bad_menu
    ld a, (0x5a72)
    cp 0x38
    jp nz, test_bad_menu
    ld a, (0x5a76)
    cp 0x46
    jp nz, test_bad_menu
    ld a, (0x5a79)
    cp 0x45
    jp nz, test_bad_menu
    ld a, (0x5a7c)
    cp 0x44
    jp nz, test_bad_menu
    ld a, (0x5a7f)
    cp 0x07
    jp nz, test_bad_menu
    ld a, (0x517c)
    cp 0x3b
    jp nz, test_bad_menu
    ld a, (0x517d)
    cp 0xbb
    jp nz, test_bad_menu
    ld a, (0x517e)
    cp 0x38
    jp nz, test_bad_menu
    ld a, 13
    ld (CTX_KEY), a
    call _time_config_step_ovl_entry
    ld a, (CTX_ACTION)
    cp 8
    jp nz, test_bad_menu
    ld a, (CTX_NOTICE)
    cp 2
    jp nz, test_bad_menu
    ld a, (CTX_FLAGS)
    cp 8
    jp nz, test_bad_menu
    ld a, 0x84
    ld (CTX_KEY), a
    call _time_config_step_ovl_entry
    ld a, (_setup_action_focus)
    or a
    jp nz, test_bad_menu
    ld a, 0x20
    ld (CTX_FLAGS), a
    call _time_config_ui_ovl_entry
    ld a, (0x5a72)
    cp 0x42
    jp nz, test_bad_menu
    ld a, (0x5a76)
    cp 0x38
    jp nz, test_bad_menu
    xor a
    ld (CTX_UPD), a

    xor a
    jp test_store_result

; ENTER on START, then on SAVE. HL = defined mask, C = role, B = transport,
; E = expected cursor, D = expected notice (0: the action goes through).
test_missing_endpoint:
    ld (_setup_defined_mask), hl
    ld (_setup_choice), bc
    ld a, 1
    ld (_setup_config_dirty), a
    ld bc, 0x0203                ; START's focus and action
    call test_missing_action
    ld bc, 0x0104                ; SAVE's
test_missing_action:
    push de
    push bc
    ld a, 10
    ld (_setup_cursor), a
    ld a, b
    ld (_setup_action_focus), a
    ld a, 13
    ld (CTX_KEY), a
    call _time_config_step_ovl_entry
    pop bc
    pop de
    ld a, (_setup_cursor)
    cp e
    jp nz, test_bad_save_action
    ld a, (CTX_NOTICE)
    cp d
    jp nz, test_bad_save_action
    ld a, d
    or a
    ld a, (CTX_ACTION)
    jr z, test_missing_none
    or a
    jp nz, test_bad_save_action
    ld a, (CTX_FORCE)            ; The row to repaint: 4 or 8.
    rrca
    rrca
    inc a
    cp e
    jp nz, test_bad_save_action
    ld a, (CTX_FLAGS)
    cp 0x2a
    ret z
    jp test_bad_save_action
test_missing_none:
    cp c
    ret z
    jp test_bad_save_action

IFDEF NETCHESSZX_SPECTRANEXT
; C = expected LINK focus after a plain init.
test_init_link_focus:
    ld a, 0xff
    ld (LINK_FOCUS), a
    xor a
    ld (CTX_KEY), a
    push bc
    call _time_config_init_ovl_entry
    pop bc
    ld a, (LINK_FOCUS)
    cp c
    ret z
    pop hl
    ld a, 13
    jr test_store_result
ENDIF

test_bad_identity: ld a, 10
    jr test_store_result

test_bad_accept:      ld a, 1
    jr test_store_result
test_bad_invalid:     ld a, 2
    jr test_store_result
test_bad_direct_edit: ld a, 3
    jr test_store_result
test_bad_rtc_typing:  ld a, 4
    jr test_store_result
test_bad_save_success: ld a, 5
    jr test_store_result
test_bad_save_failure: ld a, 6
    jr test_store_result
test_bad_save_action:  ld a, 7
    jr test_store_result
test_bad_timezone_action: ld a, 8
    jr test_store_result
test_bad_time_marker: ld a, 9
    jr test_store_result
test_bad_name_prefix: ld a, 11
    jr test_store_result
test_bad_rtc_accept: ld a, 12
    jr test_store_result
test_bad_menu:       ld a, 17
    jr test_store_result

test_bad_review_options: ld a, 23
    jr test_store_result
test_bad_review_every: ld a, 24
    jr test_store_result
test_bad_review: ld a, 21
test_store_result:
    ld (test_result), a
test_done:
    jp test_done

IFDEF NETCHESSZX_SPECTRANEXT
; HL = firmware reply, A = expected LINK_MATCH_OK after a plain DIRECT init.
test_fw_case:
    ld (test_fw_reply), hl
    ld c, a
    xor a
    ld (LINK_MATCH), a
    ld (CTX_KEY), a
    dec a
    ld (LINK_MATCH_OK), a
    push bc
    call _time_config_init_ovl_entry
    pop bc
    ld a, (LINK_MATCH_OK)
    cp c
    ret z
    pop hl
    ld a, 14
    jp test_store_result

; Init from a saved, complete record (INIT_CLEAN | INIT_COMPLETE).
test_init_saved:
    ld a, 3
    ld (CTX_KEY), a
    jp _time_config_init_ovl_entry

test_check_saved_complete:
    ld hl, (_setup_defined_mask)
    ld de, 0x0fff
    or a
    sbc hl, de
    jr nz, test_check_saved_bad
    ld a, (_setup_config_dirty)
    or a
    ret z
test_check_saved_bad:
    pop hl
test_bad_match_fallback:
    ld a, 15
    jp test_store_result
test_bad_fw_buffer:
    ld a, 16
    jp test_store_result

; Operation 15 stub: copies the NUL-terminated test_fw_reply to HL and
; returns test_fw_l in L (bit 0 set: the operation failed).
_spxn_xfs_firmware_probe:
    ld (test_fw_buf), hl
    ex de, hl
    ld hl, (test_fw_reply)
test_fw_copy:
    ld a, (hl)
    ld (de), a
    inc hl
    inc de
    or a
    jr nz, test_fw_copy
    ld a, (test_fw_l)
    ld l, a
    ret

test_fw_reply: DEFW test_fw_1_2
test_fw_l:     DEFB 0
test_fw_buf:   DEFW 0
test_fw_1_2:   DEFB "1.2-6e04d77b",0
test_fw_1_10:  DEFB "1.10-0",0
test_fw_2_0:   DEFB "2.0-0",0
test_fw_1_1:   DEFB "1.1-0",0
test_fw_0_9:   DEFB "0.9-0",0
test_fw_1:     DEFB "1",0
ENDIF

; HL = name to install before a SAVE-success init.
test_init_with_name:
    ld de, PLAYER_NAME
    ld bc, 11
    ldir
    ld a, 3
    ld (CTX_KEY), a
    jp _time_config_init_ovl_entry

test_review_key:
    ld (CTX_KEY), a
    jp _time_config_step_ovl_entry
; A = ENTER/SPACE, B = CTX_FLAGS, C = review flags expected. Z when the
; option flipped and asked MENU_CONFIG for TIME's row.
test_review_toggle:
    push bc
    call test_review_key
    pop bc
    ld a, (_netchesszx_review_flags)
    cp c
    ret nz
    ld a, (CTX_FORCE)
    cp 0x10
    ret nz
    ld a, (CTX_FLAGS)
    cp b
    ret

test_compare_action:
    ld hl, (last_info_line)
test_compare_action_byte:
    ld a, (de)
    cp (hl)
    ret nz
    inc de
    inc hl
    or a
    jr nz, test_compare_action_byte
    ret

_spectrum_gui_edit_bind:
    ld (_edit_buf), hl
    ret
_spectrum_gui_edit_key:
    ld a, l
    ld (edit_key_seen), a
    ld l, 1
    ret
_spectrum_gui_edit_hide:
_spectrum_gui_edit_show:
    ret
_spectrum_append_u16:
    pop af
    pop de
    pop hl
    push af
    ret
_spectrum_info_line:
    ld (last_info_line), hl
    ; Also keep the last TIME line: ACTION is drawn after it in one UI call.
    push hl
    inc hl
    ld a, (hl)
    cp 'T'
    jr nz, info_line_done
    inc hl
    ld a, (hl)
    cp 'I'
    jr nz, info_line_done
    pop hl
    ld (last_time_line), hl
    ret
info_line_done:
    pop hl
    ret

test_name_prefix:      DEFB "MNAME "
test_action_save:      DEFB 19, "        HELP  SAVE  START",0
test_action_edit:      DEFB 19, "        HELP  EDIT  START",0
test_action_upd:       DEFB 19, "UPDATE  HELP  EDIT  START",0
test_action_review:    DEFB 19, "        HELP  EDIT  LOAD ",0
test_name_valid:       DEFB "A0-9_MNZYZ",0
test_name_damaged:     DEFB "IGn",0
test_name_unterminated: DEFB "ABCDEFGHIJK"
test_timezone_valid:   DEFB "+02",0
test_timezone_invalid: DEFB "+14",0
test_result: DEFB 0xff
edit_key_seen: DEFB 0
last_info_line: DEFW 0
last_time_line: DEFW 0
_setup_choice: DEFS 7,0
_setup_focus_choice: DEFS 7,0
_setup_focus_board_theme: DEFB 0
_setup_game_focus: DEFB 0
_setup_defined_mask: DEFW 0
_setup_visible_mask: DEFW 0x0fff
_setup_cursor: DEFB 0
_setup_room_editing: DEFB 0
_setup_edit_row: DEFB 0
_setup_timezone_text: DEFS 4,0
_setup_timezone_value: DEFB 0
_setup_config_dirty: DEFB 0
_setup_time_focus: DEFB 0
_setup_action_focus: DEFB 0
_setup_port_text: DEFS 6,0
_setup_edit_backup: DEFS 17,0
_netchesszx_review_flags: DEFB 0
_netchesszx_review_every_x: DEFB 0
_netchesszx_session_role: DEFB 0
_netchesszx_transport: DEFB 0
_netchesszx_local_color: DEFB 0
_netchesszx_host_color: DEFB 0
_netchesszx_host_color_ready: DEFB 0
_netchesszx_notation: DEFB 0
_netchesszx_movement_hints: DEFB 0
_netchesszx_board_theme_index: DEFB 0
_netchesszx_piece_set_index: DEFB 0
_netchesszx_timezone: DEFB 0
_netchesszx_timezone_last: DEFB 0
_netchesszx_rtc_available: DEFB 0
_netchesszx_direct_port: DEFW 5000
_spectrum_next_3d_start_view: DEFB 0    ; VIEW 2D/3D (Spectranext has the ULA 3D board)
_netchesszx_audio_mute: DEFB 0          ; SOUND ON/OFF
_setup_restart_requested: DEFB 0
_edit_buf: DEFW 0
_edit_max: DEFB 0
