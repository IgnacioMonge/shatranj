SECTION code_user

INCLUDE "ui_layout.inc"
INCLUDE "asm/app/board3d_caps.inc"

IFDEF NETCHESSZX_BOARD_3D
EXTERN _spectrum_next_3d_start_view
ENDIF

PUBLIC _time_config_ui_ovl_entry
PUBLIC _time_config_step_ovl_entry
PUBLIC _time_config_init_ovl_entry
PUBLIC _time_config_commit_ovl_entry

EXTERN _spectrum_info_line
EXTERN _setup_restart_requested
EXTERN _spectrum_gui_edit_bind
EXTERN _spectrum_gui_edit_key
EXTERN _spectrum_gui_edit_hide
EXTERN _spectrum_gui_edit_show
EXTERN _spectrum_append_u16
EXTERN _setup_choice
EXTERN _setup_focus_choice
EXTERN _setup_focus_board_theme
EXTERN _setup_game_focus
EXTERN _setup_defined_mask
EXTERN _setup_visible_mask
EXTERN _setup_cursor
EXTERN _setup_room_editing
EXTERN _setup_edit_row
EXTERN _setup_timezone_text
EXTERN _setup_timezone_value
EXTERN _setup_config_dirty
EXTERN _setup_time_focus
EXTERN _setup_action_focus
EXTERN _setup_port_text
EXTERN _netchesszx_session_role
EXTERN _netchesszx_transport
EXTERN _netchesszx_local_color
EXTERN _netchesszx_host_color
EXTERN _netchesszx_host_color_ready
EXTERN _netchesszx_notation
EXTERN _netchesszx_movement_hints
EXTERN _netchesszx_board_theme_index
EXTERN _netchesszx_piece_set_index
EXTERN _netchesszx_timezone
EXTERN _netchesszx_timezone_last
EXTERN _netchesszx_rtc_available
EXTERN _netchesszx_direct_port
EXTERN _edit_buf
EXTERN _edit_max
EXTERN _setup_edit_backup
EXTERN _netchesszx_review_flags
EXTERN _netchesszx_review_every_x

INCLUDE "asm/app/overlay_layout.inc"
CTX             EQU OVL_CONTEXT
CTX_KEY         EQU CTX + 0
CTX_FORCE_LO    EQU CTX + 1
CTX_FORCE_HI    EQU CTX + 2
CTX_CLEAR_FROM  EQU CTX + 3
CTX_ACTION      EQU CTX + 4
CTX_NOTICE      EQU CTX + 5
CTX_FLAGS       EQU CTX + 6
CTX_UPD_AVAIL   EQU CTX + 7

KEY_LEFT        EQU 0x83
KEY_RIGHT       EQU 0x84
KEY_END         EQU 0x89
KEY_CANCEL      EQU 0x8a
FLAG_RENDER     EQU 0x01
FLAG_PAINT      EQU 0x02
FLAG_EDIT       EQU 0x04
FLAG_SUPPRESS   EQU 0x08
FLAG_TIME_UI    EQU 0x10
FLAG_ACTION_UI  EQU 0x20
ACTION_START    EQU 3
ACTION_SAVE     EQU 4
ACTION_TIMEZONE EQU 5
ACTION_REVIEW   EQU 6
ACTION_HELP     EQU 7
ACTION_INFO     EQU 8
NOTICE_SELECT   EQU 1
NOTICE_BAD_ROOM EQU 4               ; BAD_IP is 3
NOTICE_BAD_PORT EQU 5
NOTICE_BAD_TZ   EQU 6
ROW_LINK2       EQU 2
ROW_PORT        EQU 3               ; DIRECT's PORT or MQTT's broker
ROW_TIME        EQU 4
ROW_COLOR       EQU 5
ROW_NOTATION    EQU 6
ROW_ACTION      EQU 10
ROW_NAME        EQU 11
MASK_ALL        EQU 0x0fff
; GAME: REVIEW is defined-mask bit 12 (bit 4 of its high byte). Its options
; take TIME's cursor row: _setup_action_focus picks AUTO (0), EVERY (1),
; NOTES (2) or INFO (3); netchesszx_review_flags (session.h) holds AUTO in
; bit 2, NOTES in bit 4 and INFO in bit 5: bit (focus + 2). MENU_CONFIG
; prints them as TIME's row; EVERY's text is in the endpoint backup, its
; value after the 6-byte "EVERY" label.
REVIEW_CHOSEN   EQU 4
COMPUTER_CHOSEN EQU 6               ; GAME: CPU
REVIEW_AUTO     EQU 0x04
REVIEW_EVERY_BIAS EQU 3
REVIEW_EVERY_VALUE EQU _setup_edit_backup + 6
REVIEW_EVERY_COL EQU NETCHESSZX_INFO_TEXT_COL + 20
INIT_CLEAN      EQU 0x01
INIT_COMPLETE   EQU 0x02
TIME_RTC        EQU 127
INCLUDE "asm/app/player_name_layout.inc"
IFDEF NETCHESSZX_SPECTRANEXT
INCLUDE "asm/app/link_match_layout.inc"
EXTERN _spxn_xfs_firmware_probe
; Firmware build version reply, in the overlay scratch.
TC_FW_VERSION   EQU OVL_SCRATCH
ENDIF

    DEFB 4
    DW _time_config_ui_ovl_entry
    DW _time_config_step_ovl_entry
    DW _time_config_init_ovl_entry
    DW _time_config_commit_ovl_entry

_time_config_init_ovl_entry:
    ld a, (CTX_KEY)
    ld (tc_init_flags), a
    ; Every Setup precedes a connection: rebuild the "MNAME " prefix of the
    ; advisory line (low RAM holds no image data) and start with no peer.
    ld hl, tc_name_prefix
    ld de, PLAYER_NAME_LINE
    ld bc, tc_name_prefix_end - tc_name_prefix
    ldir
    ; DE = PLAYER_NAME. The saved name tail sits outside the 1.2 record CRC,
    ; so a damaged tail becomes no name rather than garbage on the wire:
    ; every character must be valid and the NUL must lie within the
    ; PLAYER_NAME_MAX + 1 bytes CONFIG copied (the scan never reads beyond).
    ex de, hl
    ld b, PLAYER_NAME_MAX + 1
tc_name_check:
    ld a, (hl)
    inc hl
    or a
    jr z, tc_name_checked
    cp '-'
    jr z, tc_name_next
    cp '_'
    jr z, tc_name_next
    sub '0'
    cp 10
    jr c, tc_name_next
    sub 'A' - '0'
    cp 26
    jr nc, tc_name_bad
tc_name_next:
    djnz tc_name_check
tc_name_bad:
    xor a
    ld (PLAYER_NAME), a
tc_name_checked:
    ld (PEER_NAME), a
IFDEF NETCHESSZX_SPECTRANEXT
    ; Mark the name unread for CREATE unless Setup's live lobby already
    ; owns the socket; retries and in-Setup saves preserve the captured name.
    ld a, (LINK_MATCH_PHASE)
    or a
    jr nz, tc_name_kept
    ld a, 0xfe
    ld (LINK_MATCH_SAVED_NAME), a
tc_name_kept:
ENDIF
    ld hl, _setup_choice
    ld a, (_netchesszx_session_role)
    ld (hl), a
    inc hl
    ld a, (_netchesszx_transport)
    ld (hl), a
    inc hl
    ld a, (_netchesszx_host_color)
    ld (hl), a
    inc hl
    ld a, (_netchesszx_notation)
    ld (hl), a
    inc hl
    ld a, (_netchesszx_movement_hints)
    ld (hl), a
    inc hl
    ld a, (_netchesszx_piece_set_index)
    ld (hl), a
    inc hl
    ld a, (_netchesszx_timezone)
    cp TIME_RTC
    jr nz, tc_init_numeric_time
    ld a, (_netchesszx_timezone_last)
    ld (_setup_timezone_value), a
    ld a, (_netchesszx_rtc_available)
    or a
    jr z, tc_init_utc
    ld a, 1
    jr tc_init_source
tc_init_numeric_time:
    ld (_setup_timezone_value), a
tc_init_utc:
    xor a
tc_init_source:
    ld (hl), a
    ld hl, _setup_choice
    ld de, _setup_focus_choice
    ld bc, 7
    ldir
IFDEF NETCHESSZX_SPECTRANEXT
    ; MATCH needs matchmaking firmware, build 1.2 or later: 1.0 and 1.1
    ; resolve no @match.spx name (FuseX 0.4 reports "1.2-6e04d77b"). The
    ; reply buffer must lie outside the overlay page. The floor stays at
    ; 1.2 although the lobby uses mailbox channel 1, reviewed only on 1.4:
    ; FuseX 0.8 serves that channel and reports "1.2-f844ddb7".
    ld hl, TC_FW_VERSION
    call _spxn_xfs_firmware_probe
    ld de, 0
    bit 0, l
    jr nz, tc_fw_compare            ; no operation 15: older than 1.0
    ld hl, TC_FW_VERSION
    call tc_fw_number
    ld d, c
    ld a, (hl)
    cp '.'
    jr nz, tc_fw_minor
    inc hl
tc_fw_minor:
    call tc_fw_number
    ld e, c
tc_fw_compare:
    ld hl, 0x0101
    or a
    sbc hl, de
    sbc a, a                        ; 0xff when DE (major.minor) > 1.1
    and 1
    ld (LINK_MATCH_OK), a
    jr nz, tc_init_link
    ; A saved MATCH link opens as DIRECT, incomplete and unsaved: JOIN needs
    ; an address the MATCH record never had to hold.
    ld hl, LINK_MATCH
    cp (hl)
    jr z, tc_init_link
    ld (hl), a
    ld (tc_init_flags), a
tc_init_link:
    ; LINK focus in screen order: MQTT, DIRECT, then MATCH (DIRECT + flag).
    ld a, (_setup_choice + 1)
    or a
    ld a, LINK_FOCUS_MQTT
    jr nz, tc_init_link_focus
    ld a, (LINK_MATCH)
    or a
    ld a, LINK_FOCUS_DIRECT
    jr z, tc_init_link_focus
    inc a
tc_init_link_focus:
    ld (LINK_FOCUS), a
ENDIF
    ld a, (_netchesszx_board_theme_index)
    ld (_setup_focus_board_theme), a
    ld (_setup_game_focus), a
    ld hl, MASK_ALL
    ld a, (tc_init_flags)
    bit 1, a
    jr nz, tc_init_defined_complete
IFDEF NETCHESSZX_SPECTRANEXT
    ; A saved JOIN+MATCH dropped to DIRECT has no stored IP: leave rows 2-3
    ; undefined so SAVE/START guide the user to the IP field.
    ld a, (_setup_choice)
    or a
    jr z, tc_init_defined_store
    ld l, (MASK_ALL & 0xff) & 0xf3
ENDIF
    jr tc_init_defined_store
tc_init_defined_complete:
    ld hl, MASK_ALL | 0xc000    ; CPU chosen and focused after computer_play.
    bit 3, a
    jr nz, tc_init_defined_store
    ld h, MASK_ALL >> 8
    bit 2, a                    ; REVIEW/CPU SAVE keeps endpoint validity bits.
    jr z, tc_init_defined_review
    ld hl, (CTX_FORCE_LO)
tc_init_defined_review:
    ld a, (_netchesszx_review_flags)
    bit 6, a
    jr z, tc_init_defined_store
    ld a, h
    or 0x30
    ld h, a
tc_init_defined_store:
    ; No link (bit 1 of setup_restart_requested): GAME offers REVIEW and CPU
    ; only, so CPU, answered and focused, stands in for CREATE or JOIN.
    ld a, (_setup_restart_requested)
    and 2
    jr z, tc_init_defined_linked
    ld a, h
    and 0x50
    jr nz, tc_init_defined_linked
    ld a, h
    or 0xc0
    ld h, a
    set 0, l
tc_init_defined_linked:
    ld (_setup_defined_mask), hl
    bit 6, h
    jr z, tc_init_color_ready
    ld a, (_netchesszx_local_color)
    ld (_setup_choice + 2), a
    ld (_setup_focus_choice + 2), a
tc_init_color_ready:
    ld hl, 0
    ld (_setup_visible_mask), hl
    ld a, (tc_init_flags)
    and INIT_COMPLETE
    jr z, tc_init_cursor
    ld a, ROW_ACTION
tc_init_cursor:
    ld (_setup_cursor), a
    xor a
    ld (_setup_room_editing), a
    ld a, 2
    ld (_setup_edit_row), a
    ; Clean (EDIT/START, focus START) only when both COMPLETE and CLEAN are
    ; set: boot error 5 (IO) has bit 0 set without bit 1.
    ld a, (tc_init_flags)
    and INIT_COMPLETE | INIT_CLEAN
    cp INIT_COMPLETE | INIT_CLEAN
    ld a, 0
    jr nz, tc_init_dirty_set
    inc a
tc_init_dirty_set:
    inc a
    ld (_setup_action_focus), a
    dec a
    xor INIT_CLEAN
    ld (_setup_config_dirty), a
    ld a, (_setup_choice + 6)
    xor 1
    ld (_setup_time_focus), a
    ld hl, (_netchesszx_direct_port)
    push hl
    ld hl, _setup_port_text
    push hl
    call _spectrum_append_u16
    call tc_write_timezone_text_core
    ld a, FLAG_TIME_UI | FLAG_ACTION_UI
    ld (CTX_FLAGS), a
    jp tc_ret1

_time_config_commit_ovl_entry:
INCLUDE "asm/session/identity_setup.inc"
    ; CONFIG overwrites the defined mask: GAME: CPU goes to SAVE as bit 3 of
    ; the review flags (NETCHESSZX_REVIEW_CPU), which no review reads.
    ld hl, _netchesszx_review_flags
    res 3, (hl)
    ld a, (_setup_defined_mask + 1)
    bit COMPUTER_CHOSEN, a
    jr z, tc_commit_options
    set 3, (hl)
tc_commit_options:
    ld a, (_setup_choice + 3)
    ld (_netchesszx_notation), a
    ld a, (_setup_choice + 4)
    ld (_netchesszx_movement_hints), a
    ld a, (_setup_timezone_value)
    ld (_netchesszx_timezone_last), a
    ld a, (_setup_choice + 6)
    or a
    jr z, tc_commit_utc
    ld a, (_netchesszx_rtc_available)
    or a
    jr z, tc_commit_utc
    ld a, TIME_RTC
    jr tc_commit_timezone
tc_commit_utc:
    ld a, (_setup_timezone_value)
tc_commit_timezone:
    ld (_netchesszx_timezone), a
    jp tc_ret1

_time_config_step_ovl_entry:
    call tc_clear_ctx
    ld a, (_setup_room_editing)
    or a
    jp nz, tc_edit_key
    ld a, (_setup_cursor)
    cp ROW_ACTION
    jp z, tc_action_key
    cp ROW_TIME
    jp nz, tc_ret1
    ld hl, _setup_defined_mask + 1
    bit REVIEW_CHOSEN, (hl)
    jr nz, tc_review_key
    ld a, (tc_key)
    call tc_is_select
    jr z, tc_time_select
    sub KEY_LEFT
    jr z, tc_time_left
    dec a
    jr z, tc_time_right
    jp tc_ret1

tc_time_left:
    ld a, (_netchesszx_rtc_available)
    or a
    jr z, tc_time_right
    xor a
    jr tc_time_set_focus
tc_time_right:
    ld a, 1
tc_time_set_focus:
    ld (_setup_time_focus), a
tc_flag_paint:
    ld a, FLAG_TIME_UI
    jp tc_or_flags

tc_time_select:
    ld a, (_netchesszx_rtc_available)
    or a
    jr z, tc_begin_edit
    ld a, (_setup_time_focus)
    or a
    jr nz, tc_begin_edit
    ld a, 1
    ld (_setup_choice + 6), a
    jp tc_define_time

tc_begin_edit:
    call tc_begin_edit_bind
tc_begin_edit_flags:
    ld a, FLAG_EDIT | FLAG_TIME_UI | FLAG_SUPPRESS
    jp tc_or_review
tc_begin_edit_bind:
    ld hl, _setup_timezone_text + 1
; HL = a field of up to two characters, typed on TIME's row.
tc_bind_two:
    ld a, ROW_TIME
    ld (_setup_edit_row), a
    ld a, 1
    ld (_setup_room_editing), a
    ld a, 2
    ld (_edit_max), a
    jp _spectrum_gui_edit_bind

; GAME: REVIEW. LEFT/RIGHT move along AUTO/EVERY or NOTES/INFO (EVERY only
; while AUTO is on); ENTER/SPACE flip AUTO, NOTES or INFO, or type EVERY.
tc_review_key:
    ld hl, _setup_action_focus
    ld a, (tc_key)
    call tc_is_select
    jr z, tc_review_select
    sub KEY_LEFT
    cp 2
    jp nc, tc_ret1
    ; The other option on the line: EVERY only while AUTO is on (else the
    ; focus stays on AUTO).
    ld a, (hl)
    xor 1
    cp 1
    jr nz, tc_review_focus
    ld a, (_netchesszx_review_flags)
    and REVIEW_AUTO
    rrca
    rrca
tc_review_focus:
    ld (hl), a
    ld a, FLAG_PAINT
    jp tc_review_paint
tc_review_select:
    ld a, (hl)
    ld b, a
    dec a
    jr z, tc_every_begin
    inc b
    ld a, REVIEW_AUTO
    jr tc_review_bit_next
tc_review_bit:
    add a, a
tc_review_bit_next:
    djnz tc_review_bit
    ld hl, _netchesszx_review_flags
    xor (hl)
    ld (hl), a
    ld a, 1
    ld (_setup_config_dirty), a
    ; The value rolls; RENDER then reprints both lines, which AUTO changes
    ; (EVERY comes or goes).
    ld a, FLAG_RENDER | FLAG_PAINT | FLAG_ACTION_UI | FLAG_SUPPRESS
    jp tc_review_paint
tc_every_begin:
    ; The field starts empty over the value.
    ld hl, REVIEW_EVERY_VALUE
    ld (hl), a
    call tc_bind_two
    jr tc_begin_edit_flags

; Under REVIEW the field is EVERY's: a sign lands in TIME's hidden text,
; which the edit's end rewrites.
tc_edit_key:
    ld a, (tc_key)
    cp '+'
    jr z, tc_edit_sign
    cp '-'
    jr z, tc_edit_sign
    cp KEY_CANCEL
    jr z, tc_edit_cancel
    cp 8
    jr z, tc_edit_apply
    call tc_is_select
    jr z, tc_edit_confirm
    cp KEY_LEFT
    jr c, tc_edit_char
    cp KEY_END + 1
    jr c, tc_edit_apply
tc_edit_char:
    call tc_time_char
    or a
    jp z, tc_ret1
tc_edit_apply:
    ld l, a
    call _spectrum_gui_edit_key
    ld a, l
    or a
    jp z, tc_ret1
    ld a, FLAG_EDIT | FLAG_TIME_UI
    jp tc_or_review

tc_edit_sign:
    ld (_setup_timezone_text), a
    ld a, FLAG_EDIT | FLAG_TIME_UI
    jp tc_or_flags

tc_time_char:
    cp '0'
    jr c, tc_time_invalid
    cp '9' + 1
    ret c
tc_time_invalid:
    xor a
    ret

tc_every_confirm:
    ; 1-99 seconds; an empty field or 0 keeps the value.
    ld hl, REVIEW_EVERY_VALUE
    call tc_parse_u8
    jr z, tc_edit_cancel
    ld a, d
    or a
    jr z, tc_edit_cancel
    xor REVIEW_EVERY_BIAS
    ld hl, _netchesszx_review_every_x
    cp (hl)
    jr z, tc_edit_cancel
    ld (hl), a
    ld a, 1
    ld (_setup_config_dirty), a
    ld a, FLAG_ACTION_UI
    ld (CTX_FLAGS), a
tc_edit_cancel:
    call _spectrum_gui_edit_hide
    xor a
    ld (_setup_room_editing), a
    call tc_write_timezone_text_core
    ld a, NOTICE_SELECT
    ld (CTX_NOTICE), a
    ld a, FLAG_EDIT | FLAG_TIME_UI | FLAG_SUPPRESS
    jp tc_or_review

tc_edit_confirm:
    ld a, (_setup_defined_mask + 1)
    bit REVIEW_CHOSEN, a
    jr nz, tc_every_confirm
    call tc_parse_timezone
    jr nz, tc_edit_ok
    ld a, NOTICE_BAD_TZ
    ld (CTX_NOTICE), a
    jp tc_ret1
tc_edit_ok:
    call _spectrum_gui_edit_hide
    call tc_write_timezone_text_core
    xor a
    ld (_setup_room_editing), a
    ld (_setup_choice + 6), a
tc_define_time:
    ld a, ACTION_TIMEZONE
    ld (CTX_ACTION), a
    ld hl, _setup_defined_mask
    set 4, (hl)
    call tc_mark_dirty
    ; NAME follows TIME in screen order; its line carries its own marker.
    ld a, ROW_NAME
    ld (_setup_cursor), a
    ld a, NOTICE_SELECT
    ld (CTX_NOTICE), a
    ; The resident applies this TIMEZONE action before it asks for the TIME
    ; and ACTION repaint. Choosing RTC probes the RTC (PCF8563 uses CTX_FLAGS
    ; as scratch) and may sync the clock through this shared context, so the
    ; flags were lost and TIME kept its marker beside the NAME cursor. Paint
    ; both now from the final state; the step cleared CTX_FLAGS on entry.
    ld a, FLAG_RENDER | FLAG_TIME_UI | FLAG_ACTION_UI | FLAG_SUPPRESS
    ld (CTX_FLAGS), a
    jp _time_config_ui_ovl_entry

; Screen order is UPDATE (3, when CTX_UPD_AVAIL != 0), HELP (0), SAVE/EDIT (1), START/LOAD (2).
tc_action_key:
    ld a, (tc_key)
    call tc_is_select
    jr z, tc_action_select
    sub KEY_LEFT
    jr z, tc_action_left
    dec a
    jp nz, tc_ret1
    ld a, (_setup_action_focus)
    inc a
    and 3
    cp 3
    jp z, tc_ret1
    jr tc_action_set_focus
tc_action_left:
    ld a, (_setup_action_focus)
    cp 3
    jp z, tc_ret1
    or a
    jr z, tc_action_left_upd
    dec a
    jr tc_action_set_focus
tc_action_left_upd:
    ld a, (CTX_UPD_AVAIL)
    or a
    jp z, tc_ret1
    ld a, 3
tc_action_set_focus:
    ld (_setup_action_focus), a
    ld a, FLAG_ACTION_UI
    jp tc_or_flags
tc_action_select:
    ld a, (_setup_action_focus)
    cp 3
    jr z, tc_action_upd
    or a
    jr z, tc_action_help
    dec a
    jr nz, tc_action_start
    ld a, (_setup_config_dirty)
    or a
    jr z, tc_action_edit
    ld a, ACTION_SAVE
    jr tc_action_network
tc_action_upd:
    ld a, (CTX_UPD_AVAIL)
    or a
    jp z, tc_ret1
    ld a, 2
    ld (CTX_NOTICE), a
    ld a, ACTION_INFO
    jr tc_action_set
tc_action_help:
    ld a, ACTION_HELP
    jr tc_action_set
tc_action_edit:
    xor a
    ld (_setup_cursor), a
    inc a
    ld (CTX_FORCE_LO), a
    ld a, FLAG_PAINT | FLAG_ACTION_UI | FLAG_SUPPRESS
    jp tc_or_flags
tc_action_start:
    ld hl, _setup_defined_mask + 1
    ld a, ACTION_START
    bit REVIEW_CHOSEN, (hl)
    jr z, tc_action_network
    ld a, ACTION_REVIEW
    jr tc_action_set

; A = SAVE or START. CREATE and JOIN need their endpoint (rows 2 and 3): the
; cursor goes to the missing one instead. REVIEW and CPU use no network.
tc_action_network:
    ld c, a
    ld hl, (_setup_defined_mask)
    ld a, h
    and (1 << REVIEW_CHOSEN) | (1 << COMPUTER_CHOSEN)
    jr nz, tc_action_ready
    ld a, l
    ld hl, (_setup_choice)      ; L = ROLE, H = TRANSPORT
    inc h
    dec h
    ld b, NOTICE_BAD_ROOM
    jr nz, tc_action_missing
    dec b                       ; BAD_IP
    inc l
    dec l
    jr nz, tc_action_missing
    or 1 << ROW_LINK2           ; CREATE+DIRECT's IP is fixed.
tc_action_missing:
    ld hl, _setup_cursor
    bit ROW_LINK2, a
    ld de, ROW_LINK2 * 256 + (1 << ROW_LINK2)
    jr z, tc_action_go
    bit ROW_PORT, a
    jr nz, tc_action_ready
    ld de, ROW_PORT * 256 + (1 << ROW_PORT)
    ld b, NOTICE_BAD_PORT
tc_action_go:
    ld (hl), d
    ld a, e
    ld (CTX_FORCE_LO), a
    ld a, b
    ld (CTX_NOTICE), a
    ld a, FLAG_PAINT | FLAG_ACTION_UI | FLAG_SUPPRESS
    jp tc_or_flags
tc_action_ready:
    ld a, c
tc_action_set:
    ld (CTX_ACTION), a
    ld a, FLAG_SUPPRESS
    jp tc_or_flags

; Z for ENTER and SPACE.
tc_is_select:
    cp 13
    ret z
    cp 32
    ret

tc_mark_dirty:
    ld a, 1
    ld (_setup_config_dirty), a
    ld (_setup_action_focus), a
    ret

tc_parse_timezone:
    ld hl, _setup_timezone_text
    ld c, 0
    ld a, (hl)
    cp '-'
    jr nz, tc_pt_plus
    inc c
    inc hl
    jr tc_pt_digits
tc_pt_plus:
    cp '+'
    jr nz, tc_pt_digits
    inc hl
tc_pt_digits:
    call tc_parse_u8
    ret z
    ld a, c
    or a
    ld a, d
    jr z, tc_pt_positive
    cp 12
    jr nc, tc_pt_fail
    neg
    jr tc_pt_store
tc_pt_positive:
    cp 14
    jr nc, tc_pt_fail
tc_pt_store:
    ld (_setup_timezone_value), a
    or 1
    ret

; HL = one or two decimal digits, NUL-terminated. NZ with D = their value;
; Z otherwise. Keeps C.
tc_parse_u8:
    ld d, 0
    ld b, d
tc_pt_loop:
    ld a, (hl)
    or a
    jr z, tc_pt_done
    sub '0'
    cp 10
    jr nc, tc_pt_fail
    ld e, a
    ld a, d
    add a, a
    ld d, a
    add a, a
    add a, a
    add a, d
    add a, e
    ld d, a
    inc b
    inc hl
    jr tc_pt_loop
tc_pt_done:
    ld a, b
    or a
    ret z
    cp 3
    ret c
tc_pt_fail:
    xor a
    ret

tc_write_timezone_text_core:
    ld hl, _setup_timezone_text
    ld (hl), '+'
    ld a, (_setup_timezone_value)
    or a
    jp p, tc_wtz_value
    ld (hl), '-'
    neg
tc_wtz_value:
    inc hl
    cp 10
    jr c, tc_wtz_units
    ld (hl), '1'
    inc hl
    sub 10
tc_wtz_units:
    add a, '0'
    ld (hl), a
    inc hl
    ld (hl), 0
    ret

tc_clear_ctx:
    xor a
    ld hl, CTX_FORCE_LO
    ld b, 6
tc_clear_loop:
    ld (hl), a
    inc hl
    djnz tc_clear_loop
    dec a
    ld (CTX_CLEAR_FROM), a
    ret
; A = flags. Under GAME: REVIEW the field is EVERY's, which MENU_CONFIG
; prints: RENDER its lines (TIME's row) too.
tc_or_review:
    ld hl, _setup_defined_mask + 1
    bit REVIEW_CHOSEN, (hl)
    jr z, tc_or_flags
    or FLAG_RENDER
; A = flags; MENU_CONFIG repaints the review options (TIME's row).
tc_review_paint:
    ld hl, CTX_FORCE_LO
    set ROW_TIME, (hl)
tc_or_flags:
    ld hl, CTX_FLAGS
    or (hl)
    ld (hl), a
tc_ret1:
    ld l, 1
    ret

_time_config_ui_ovl_entry:
    ld a, (CTX_FLAGS)
    bit 4, a
    jr z, tc_ui_check_action
    ld a, (_setup_defined_mask + 1)
    bit REVIEW_CHOSEN, a
    jr nz, tc_ui_review_options
    ld a, (_setup_visible_mask)
    bit 4, a
    call nz, tc_ui_time
tc_ui_check_action:
    ld a, (CTX_FLAGS)
    bit 5, a
    jr z, tc_ui_done
    ld a, (_setup_visible_mask + 1)
    bit 2, a
    call nz, tc_ui_action
tc_ui_done:
    jr tc_ret1
tc_ui_review_options:
    ; GAME: REVIEW: MENU_CONFIG prints AUTO..INFO; EVERY's typed cell blinks.
    ld a, (_setup_room_editing)
    or a
    ld hl, NETCHESSZX_SETUP_SCREEN_ROW_ENDPOINT + REVIEW_EVERY_COL * 256
    call nz, _spectrum_gui_edit_show
    jr tc_ui_check_action

tc_ui_time_flags:
    ld d, 0
    ld a, (_setup_choice + 6)
    xor c
    jr z, tc_ui_time_selected
    ld a, (_setup_defined_mask)
    bit 4, a
    jr z, tc_ui_time_selected
    inc d
tc_ui_time_selected:
    ld e, 0
    ld a, (_setup_cursor)
    cp ROW_TIME
    ret nz
    ld a, (_setup_time_focus)
    xor c
    ret nz
    inc e
    ret

tc_ui_time:
    ld hl, NETCHESSZX_SETUP_TIME_HEADER_ATTR
    ld b, NETCHESSZX_SETUP_TIME_HEADER_WIDTH
    ld a, NETCHESSZX_ATTR_SETUP_HEADER
    call tc_ui_attr_span
    ld a, (_netchesszx_rtc_available)
    or a
    jr z, tc_ui_time_utc
    ld c, 0
    call tc_ui_time_flags
    ld hl, NETCHESSZX_SETUP_TIME_FIRST_OPTION_ATTR
    ld b, NETCHESSZX_SETUP_TIME_RTC_WIDTH
    call tc_ui_option_span
tc_ui_time_utc:
    ld c, 1
    call tc_ui_time_flags
    call tc_is_editing_time
    jr z, tc_ui_time_utc_paint
    ld d, 0
    ld e, a
tc_ui_time_utc_paint:
    ld hl, NETCHESSZX_SETUP_TIME_FIRST_OPTION_ATTR
    ld a, (_netchesszx_rtc_available)
    or a
    jr z, tc_ui_time_utc_positioned
    ld l, NETCHESSZX_SETUP_TIME_RTC_UTC_ATTR_COL
tc_ui_time_utc_positioned:
    ld b, NETCHESSZX_SETUP_TIME_UTC_WIDTH
    call tc_ui_option_span
    call tc_ui_draw_time
    call tc_is_editing_time
    ret z
    ld l, NETCHESSZX_SETUP_TIME_EDIT_ROW
    ld h, NETCHESSZX_SETUP_TIME_EDIT_UTC_COL
    ld a, (_netchesszx_rtc_available)
    or a
    jr z, tc_ui_time_edit_positioned
    ld h, NETCHESSZX_SETUP_TIME_EDIT_RTC_COL
tc_ui_time_edit_positioned:
    jp _spectrum_gui_edit_show

; Returns A=1, NZ if editing ROW_TIME; A=0, Z otherwise. Preserves BC/DE/HL.
tc_is_editing_time:
    ld a, (_setup_room_editing)
    or a
    ret z
    ld a, (_setup_edit_row)
    cp ROW_TIME
    ld a, 0
    ret nz
    inc a
    ret

tc_ui_draw_time:
    ld a, (_netchesszx_rtc_available)
    or a
    ld hl, tc_ui_prefix_utc
    ld bc, NETCHESSZX_SETUP_TIME_UTC_PREFIX_SIZE
    jr z, tc_ui_time_prefix
    ld hl, tc_ui_prefix_rtc
    ld c, NETCHESSZX_SETUP_TIME_RTC_PREFIX_SIZE
tc_ui_time_prefix:
    ld de, tc_ui_line_buf
    ldir
    ld hl, _setup_timezone_text
tc_ui_time_value:
    ld a, (hl)
    ld (de), a
    inc hl
    inc de
    or a
    jr nz, tc_ui_time_value
    ; Both marker cells are spaces of the copied prefix (UTC's 16 lies past
    ; the value's terminator).
    ld a, (_setup_cursor)
    cp ROW_TIME
    jr nz, tc_ui_time_draw
    ld hl, tc_ui_line_buf + NETCHESSZX_SETUP_TIME_RTC_MARKER_INDEX
    ld a, (_netchesszx_rtc_available)
    or a
    jr z, tc_ui_time_mark
    ld a, (_setup_time_focus)
    or a
    jr z, tc_ui_time_mark
    ld hl, tc_ui_line_buf + NETCHESSZX_SETUP_TIME_UTC_MARKER_INDEX
tc_ui_time_mark:
    ld (hl), NETCHESSZX_SETUP_CURSOR_GLYPH
tc_ui_time_draw:
    ld hl, tc_ui_line_buf
    jp _spectrum_info_line

tc_ui_action:
    ld hl, NETCHESSZX_SETUP_ACTION_UPDATE_ATTR
    ld e, 0xff
    ld a, (_setup_cursor)
    cp ROW_ACTION
    jr nz, tc_ui_action_attr_upd
    ld a, (_setup_action_focus)
    ld e, a
tc_ui_action_attr_upd:
    ld a, (CTX_UPD_AVAIL)
    or a
    ld a, NETCHESSZX_ATTR_TEXT
    jr z, tc_ui_action_upd_paint
    ld a, e
    cp 3
    ld a, NETCHESSZX_ATTR_SETUP_ACTION_FOCUS
    jr z, tc_ui_action_upd_paint
    ld a, (0x5c78)
    and 0x30
    cp 0x30
    ld a, NETCHESSZX_ATTR_SETUP_ACTION_UPDATE
    jr nz, tc_ui_action_upd_paint
    xor a
tc_ui_action_upd_paint:
    ld b, 4
    call tc_ui_attr_span
    ld d, NETCHESSZX_ATTR_SETUP_ACTION_HELP
    ld c, 0
    ; Fixed right-aligned action spans: cols 18..21 UPDATE/blank, 22..30 actions.
    ASSERT NETCHESSZX_SETUP_ACTION_UPDATE_ATTR + 4 = NETCHESSZX_SETUP_ACTION_HELP_ATTR
    ASSERT NETCHESSZX_SETUP_ACTION_HELP_ATTR + NETCHESSZX_SETUP_ACTION_WIDTH = NETCHESSZX_SETUP_ACTION_SAVE_ATTR
    ASSERT NETCHESSZX_SETUP_ACTION_SAVE_ATTR + NETCHESSZX_SETUP_ACTION_WIDTH = NETCHESSZX_SETUP_ACTION_START_ATTR
    ASSERT NETCHESSZX_ATTR_SETUP_ACTION_HELP - 1 = NETCHESSZX_ATTR_SETUP_ACTION_SAVE
    ASSERT NETCHESSZX_ATTR_SETUP_ACTION_SAVE - 1 = NETCHESSZX_ATTR_SETUP_ACTION_START
tc_ui_action_attr_loop:
    ld a, c
    cp e
    ld a, d
    jr nz, tc_ui_action_attr_paint
    ld a, NETCHESSZX_ATTR_SETUP_ACTION_FOCUS
tc_ui_action_attr_paint:
    ld b, NETCHESSZX_SETUP_ACTION_WIDTH
    call tc_ui_attr_span
    dec d
    inc c
    ld a, c
    cp 3
    jr nz, tc_ui_action_attr_loop
    ld (hl), NETCHESSZX_ATTR_TEXT       ; col 31 trailing attr
tc_ui_action_labels:
    ld hl, tc_ui_start_text
    ld a, (_setup_defined_mask + 1)
    bit REVIEW_CHOSEN, a
    jr z, tc_ui_action_start
    ld hl, tc_ui_load_text
tc_ui_action_start:
    ld de, tc_ui_start_label
    ld bc, 5
    ldir
    ld a, (_setup_config_dirty)
    or a
    ld hl, tc_ui_edit_text
    jr z, tc_ui_action_draw
    ld hl, tc_ui_save_text
tc_ui_action_draw:
    ld de, tc_ui_action_label
    ld bc, 4
    ldir
    ld a, (CTX_UPD_AVAIL)
    or a
    ld hl, tc_ui_upd_blank
    jr z, tc_ui_action_print
    ld hl, tc_ui_upd_text
tc_ui_action_print:
    ld de, tc_ui_action_upd_slot
    ld bc, 6
    ldir
    ld hl, tc_ui_action_line
    call _spectrum_info_line
    ld a, (_setup_defined_mask + 1)
    bit REVIEW_CHOSEN, a
    ret nz
    ; Center 5-char START (19 px) by -2 px inside its fixed 3-byte span (28..30).
    ld hl, 0x517e
tc_ui_shift_start_go:
    ld b, 6
tc_ui_shift_start_row:
    ld c, 2
tc_ui_shift_start_bit:
    sla (hl)
    dec hl
    rl (hl)
    dec hl
    rl (hl)
    inc hl
    inc hl
    dec c
    jr nz, tc_ui_shift_start_bit
    inc h
    djnz tc_ui_shift_start_row
    ret

tc_ui_option_span:
    ld a, e
    or a
    jr z, tc_ui_option_plain
    ld a, d
    or a
    ld a, NETCHESSZX_ATTR_SETUP_FOCUS
    jr z, tc_ui_attr_span
    dec a
    jr tc_ui_attr_span
tc_ui_option_plain:
    ld a, d
    or a
    ld a, NETCHESSZX_ATTR_SETUP_SELECTED
    jr nz, tc_ui_attr_span
    ld a, NETCHESSZX_ATTR_TEXT
tc_ui_attr_span:
    ld (hl), a
    inc hl
    djnz tc_ui_attr_span
    ret

tc_ui_prefix_rtc:
    DEFB NETCHESSZX_SETUP_SCREEN_ROW_TIME, "TIME  RTC       UTC "
tc_ui_prefix_utc:
    DEFB NETCHESSZX_SETUP_SCREEN_ROW_TIME, "TIME  UTC "
tc_ui_save_text:
    DEFM "SAVE"
tc_ui_edit_text:
    DEFM "EDIT"
tc_ui_start_text:
    DEFM "START"
tc_ui_load_text:
    DEFM "LOAD "
tc_ui_upd_text:
    DEFM "UPDATE"
tc_ui_upd_blank:
    DEFM "      "
tc_ui_action_line:
    DEFB NETCHESSZX_SETUP_SCREEN_ROW_ACTION
tc_ui_action_upd_slot:
    DEFM "        HELP  "
tc_ui_action_label:
    DEFM "      "
tc_ui_start_label:
    DEFB "START", 0
; Built and drawn inside one UI call. SpectraNext's TC_FW_VERSION shares the
; address but is read only during INIT.
tc_ui_line_buf EQU OVL_SCRATCH
; No TIME_CONFIG input operation overwrites its context key.
tc_key EQU CTX_KEY
tc_init_flags:
    DEFB 0

IFDEF NETCHESSZX_SPECTRANEXT
; HL = decimal digits. Returns C = their value (mod 256) and HL at the
; first non-digit. Clobbers AF and B.
tc_fw_number:
    ld c, 0
tc_fw_digit:
    ld a, (hl)
    sub '0'
    cp 10
    ret nc
    ld b, a
    ld a, c
    add a, a
    add a, a
    add a, c
    add a, a
    add a, b
    ld c, a
    inc hl
    jr tc_fw_digit
ENDIF

tc_name_prefix:
    DEFM "MNAME "
tc_name_prefix_end:
