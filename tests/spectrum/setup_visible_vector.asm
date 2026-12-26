SECTION code_user

PUBLIC test_start
PUBLIC test_done
PUBLIC test_result
PUBLIC _setup_choice
PUBLIC _setup_focus_choice
PUBLIC _setup_focus_board_theme
PUBLIC _setup_defined_mask
PUBLIC _setup_visible_mask
PUBLIC _setup_cursor
PUBLIC _setup_room_editing
PUBLIC _setup_edit_row
PUBLIC _setup_port_text
PUBLIC _setup_timezone_text
PUBLIC _setup_timezone_value
PUBLIC _setup_config_dirty
PUBLIC _setup_game_focus
PUBLIC _setup_time_focus
PUBLIC _setup_action_focus
PUBLIC _setup_edit_was_dirty
PUBLIC _setup_edit_backup
PUBLIC _netchesszx_mqtt_code
PUBLIC _netchesszx_direct_host
PUBLIC _netchesszx_direct_port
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
PUBLIC _netchesszx_review_flags
PUBLIC _netchesszx_review_every_x
PUBLIC _netchesszx_audio_mute
PUBLIC _netchesszx_cpu_level
PUBLIC _setup_restart_requested
PUBLIC _line_buf
PUBLIC _NETCHESS_PROTO_CANCEL_DRAW
PUBLIC _NETCHESS_PROTO_CANCEL_TAKEBACK_PREFIX
PUBLIC _NETCHESS_PROTO_NACK_PREFIX
PUBLIC _spectrum_net_payload_scratch
PUBLIC _netchesszx_session_send_ack_text

EXTERN _setup_step_ovl_entry
EXTERN _setup_compute_visible_ovl_entry
EXTERN su_validate_ip
EXTERN setup_row_step

INCLUDE "asm/app/player_name_layout.inc"
EXTERN _spectrum_gui_edit_bind
EXTERN _spectrum_gui_edit_key
EXTERN _spectrum_gui_edit_hide
EXTERN _spectrum_append_u16
EXTERN _netchess_mqtt_session_parse_u16_token
EXTERN _edit_buf
EXTERN _edit_max

CTX_KEY EQU 0x5fe0
test_visible_out EQU CTX_KEY
CTX_FORCE EQU 0x5fe1
CTX_CLEAR EQU 0x5fe3
CTX_ACTION EQU 0x5fe4
CTX_NOTICE EQU 0x5fe5
CTX_FLAGS EQU 0x5fe6

test_start:
    jp test_current_contract

; Legacy init/commit vectors intentionally remain below as historical failure
; labels, but are unreachable.  TIME_CONFIG owns initialization and commit.
test_current_contract:
    ld sp, 0xff00
    ld a, 0xff
    ld (test_result), a

    ; The compact validator reuses the resident decimal parser but preserves
    ; dotted-quad syntax, the 0..255 range and the three-digit segment cap.
    ld hl, test_ip_max
    call test_copy_ip
    call su_validate_ip
    jp z, test_bad_ip_validator
    ld hl, test_ip_leading_zeroes
    call test_copy_ip
    call su_validate_ip
    jp z, test_bad_ip_validator
    ld hl, test_ip_256
    call test_copy_ip
    call su_validate_ip
    jp nz, test_bad_ip_validator
    ld hl, test_ip_four_digits
    call test_copy_ip
    call su_validate_ip
    jp nz, test_bad_ip_validator
    ld hl, test_ip_short
    call test_copy_ip
    call su_validate_ip
    jp nz, test_bad_ip_validator
    ld hl, test_ip_empty_segment
    call test_copy_ip
    call su_validate_ip
    jp nz, test_bad_ip_validator
    ld hl, test_ip_trailing_dot
    call test_copy_ip
    call su_validate_ip
    jp nz, test_bad_ip_validator

    ; TIME_CONFIG supplies defined rows; private compute-visible entry must
    ; expose all twelve logical rows, including TIME=4, ACTION=10, NAME=11.
    ld hl, 0x03ff
    ld (test_visible_out), hl
    ld a, 1
    ld (_setup_choice + 1), a
    call _setup_compute_visible_ovl_entry
    ld hl, (test_visible_out)
    ld de, 0x0fff
    or a
    sbc hl, de
    jp nz, test_bad_current_visible

    ld hl, (test_visible_out)
    ld (_setup_visible_mask), hl

    ; CREATE+DIRECT keeps the static IP rendered but never focuses it. With a
    ; valid stored port, toggling LINK from MQTT to DIRECT keeps the cursor on
    ; LINK and marks IP/PORT defined; navigation in either direction skips
    ; logical row 2.
    xor a
    ld (_setup_choice), a
    ld a, 1
    ld (_setup_choice + 1), a
    ld (_setup_focus_choice + 1), a
    xor a
    ld (_setup_focus_choice), a
    ld hl, 0x0fff
    ld (_setup_defined_mask), hl
    ld (_setup_visible_mask), hl
    ld a, 1
    ld (_setup_cursor), a
    ld hl, test_port_default
    ld de, _setup_port_text
    ld bc, 5
    ldir
    ld hl, 5000
    ld (_netchesszx_direct_port), hl
    ld a, 32
    ld (CTX_KEY), a
    call _setup_step_ovl_entry
    ld a, (_setup_cursor)
    cp 1
    jp nz, test_bad_create_direct_port
    ld a, (_setup_choice + 1)
    or a
    jp nz, test_bad_create_direct_port
    ld a, (_setup_room_editing)
    or a
    jp nz, test_bad_create_direct_port
    ld a, (_setup_defined_mask)
    and 0x0c
    cp 0x0c
    jp nz, test_bad_create_direct_port
    ; Explicit SELECT edits even a valid default port.
    ld a, 3
    ld (_setup_cursor), a
    ld hl, 0x000f
    ld (_setup_visible_mask), hl
    ld a, 32
    ld (CTX_KEY), a
    call _setup_step_ovl_entry
    ld a, (_setup_cursor)
    cp 3
    jp nz, test_bad_default_port
    ld a, (_setup_room_editing)
    cp 1
    jp nz, test_bad_default_port
    ld hl, (_edit_buf)
    ld de, _setup_port_text
    or a
    sbc hl, de
    jp nz, test_bad_default_port
    ld a, (_edit_max)
    cp 5
    jp nz, test_bad_default_port
    ld a, 0x8a
    ld (CTX_KEY), a
    call _setup_step_ovl_entry
    ld a, (_setup_room_editing)
    or a
    jp nz, test_bad_default_port
    ; Endpoint arrows navigate only; they never reopen the editor.
    ld a, 0x83
    ld (CTX_KEY), a
    call _setup_step_ovl_entry
    ld a, (_setup_room_editing)
    or a
    jp nz, test_bad_default_port
    ld a, 0x84
    ld (CTX_KEY), a
    call _setup_step_ovl_entry
    ld a, (_setup_room_editing)
    or a
    jp nz, test_bad_default_port
    ld a, 4
    ld (_setup_cursor), a
    ld hl, 0x001f
    ld (_setup_visible_mask), hl
    xor a
    call test_nav
    ld a, (_setup_cursor)
    cp 3
    jp nz, test_bad_create_direct_port

    ; SPACE on a complete CREATE connection's answered LINK moves MQTT to
    ; DIRECT and keeps the cursor on LINK: IP is static and the stored port
    ; stays valid, so nothing opens for editing.
    xor a
    ld (_setup_choice), a
    ld (_setup_room_editing), a
    ld a, 1
    ld (_setup_choice + 1), a
    ld (_setup_focus_choice + 1), a
    ld (_setup_cursor), a
    ld hl, 0x03ff
    ld (_setup_defined_mask), hl
    ld hl, 0x07ff
    ld (_setup_visible_mask), hl
    ld a, 32
    ld (CTX_KEY), a
    call _setup_step_ovl_entry
    ld a, (_setup_cursor)
    cp 1
    jp nz, test_bad_complete_create_direct_port
    ld a, (_setup_choice + 1)
    or a
    jp nz, test_bad_complete_create_direct_port
    ld a, (_setup_room_editing)
    or a
    jp nz, test_bad_complete_create_direct_port

    ; Selecting DIRECT with an invalid/zero port leaves the endpoint undefined
    ; (so SAVE/START guide to PORT) and keeps the cursor on LINK; explicit
    ; SELECT on PORT binds setup_port_text.
    xor a
    ld (_setup_choice), a
    ld (_setup_port_text), a
    ld (_setup_room_editing), a
    ld hl, 0
    ld (_netchesszx_direct_port), hl
    ld hl, 0x0fff
    ld (_setup_defined_mask), hl
    ld (_setup_visible_mask), hl
    ld a, 1
    ld (_setup_choice + 1), a
    ld (_setup_focus_choice + 1), a
    ld (_setup_cursor), a
    ld a, 32
    ld (CTX_KEY), a
    call _setup_step_ovl_entry
    ld a, (_setup_cursor)
    cp 1
    jp nz, test_bad_empty_port_edit
    ld a, (_setup_defined_mask)
    and 0x0c
    jp nz, test_bad_empty_port_edit
    ld a, 3
    ld (_setup_cursor), a
    ld a, 32
    ld (CTX_KEY), a
    call _setup_step_ovl_entry
    ld a, (_setup_room_editing)
    cp 1
    jp nz, test_bad_empty_port_edit
    ld hl, (_edit_buf)
    ld de, _setup_port_text
    or a
    sbc hl, de
    jp nz, test_bad_empty_port_edit
    ld a, (_edit_max)
    cp 5
    jp nz, test_bad_empty_port_edit
    ld a, 0x8a
    ld (CTX_KEY), a
    call _setup_step_ovl_entry

    ; JOIN+DIRECT still focuses editable IP first.
    ld a, 1
    ld (_setup_choice), a
    ld a, 4
    ld (_setup_cursor), a
    xor a
    call test_nav
    ld a, (_setup_cursor)
    cp 3
    jp nz, test_bad_join_direct_ip
    xor a
    call test_nav
    ld a, (_setup_cursor)
    cp 2
    jp nz, test_bad_join_direct_ip
    ; Outside the editor, LEFT/RIGHT move between the two endpoint fields.
    ld a, 0x84
    ld (CTX_KEY), a
    call _setup_step_ovl_entry
    ld a, (_setup_cursor)
    cp 3
    jp nz, test_bad_join_direct_endpoint_focus
    ld a, (_setup_room_editing)
    or a
    jp nz, test_bad_join_direct_endpoint_focus
    ld a, 0x83
    ld (CTX_KEY), a
    call _setup_step_ovl_entry
    ld a, (_setup_cursor)
    cp 2
    jp nz, test_bad_join_direct_endpoint_focus
    ld a, (_setup_room_editing)
    or a
    jp nz, test_bad_join_direct_endpoint_focus

    ; An invalid JOIN+MQTT room enters editing on SELECT.
    xor a
    ld (_netchesszx_mqtt_code), a
    ld a, 1
    ld (_setup_choice), a
    ld (_setup_choice + 1), a
    ld a, 2
    ld (_setup_cursor), a
    ld a, 32
    ld (CTX_KEY), a
    call _setup_step_ovl_entry
    ld a, (_setup_room_editing)
    cp 1
    jp nz, test_bad_invalid_room_edit
    xor a
    ld (_setup_room_editing), a

    ; Explicit SELECT edits even a valid generated room.
    ld hl, test_room
    ld de, _netchesszx_mqtt_code
    ld bc, 7
    ldir
    xor a
    ld (_setup_choice), a
    ld a, 1
    ld (_setup_choice + 1), a
    ld a, 2
    ld (_setup_cursor), a
    ld a, 32
    ld (CTX_KEY), a
    call _setup_step_ovl_entry
    ld a, (_setup_cursor)
    cp 2
    jp nz, test_bad_default_room
    ld a, (_setup_room_editing)
    cp 1
    jp nz, test_bad_default_room
    ld a, 0x8a
    ld (CTX_KEY), a
    call _setup_step_ovl_entry
    ld a, (_setup_room_editing)
    or a
    jp nz, test_bad_default_room
    ld a, 0x83
    ld (CTX_KEY), a
    call _setup_step_ovl_entry
    ld a, (_setup_room_editing)
    or a
    jp nz, test_bad_default_room
    ld a, 0x84
    ld (CTX_KEY), a
    call _setup_step_ovl_entry
    ld a, (_setup_room_editing)
    or a
    jp nz, test_bad_default_room

    ; JOIN+MQTT enters editing with SPACE, not an arrow, and exposes the
    ; broker letter and four hexadecimal characters after the immutable N.
    ; Arrows navigate; only SPACE/ENTER opens a field.
    ld a, 1
    ld (_setup_choice), a
    ld (_setup_choice + 1), a
    ld a, 2
    ld (_setup_cursor), a
    ld a, 32
    ld (CTX_KEY), a
    call _setup_step_ovl_entry
    ld hl, (_edit_buf)
    ld de, _netchesszx_mqtt_code + 1
    or a
    sbc hl, de
    jp nz, test_bad_room_format
    ld a, (_edit_max)
    cp 5
    jp nz, test_bad_room_format
    ; A complete room keeps its letter in the field.
    ld a, (_netchesszx_mqtt_code + 1)
    cp 'C'
    jp nz, test_bad_room_format
    ld a, 'f'
    ld (CTX_KEY), a
    call _setup_step_ovl_entry
    ld a, (CTX_FLAGS)
    cp 4
    jp nz, test_bad_room_letter
    ld a, (test_last_edit_key)
    cp 'F'
    jp nz, test_bad_room_letter
    ld a, 'G'
    ld (CTX_KEY), a
    call _setup_step_ovl_entry
    ld a, (CTX_FLAGS)
    or a
    jp nz, test_bad_room_letter
    ld a, '7'
    ld (CTX_KEY), a
    call _setup_step_ovl_entry
    ld a, (CTX_FLAGS)
    cp 4
    jp nz, test_bad_room_digit
    xor a
    ld (_netchesszx_mqtt_code + 5), a
    ld a, 13
    ld (CTX_KEY), a
    call _setup_step_ovl_entry
    ld a, (CTX_NOTICE)
    cp 4
    jp nz, test_bad_room_fifth
    ld a, (_setup_room_editing)
    cp 1
    jp nz, test_bad_room_fifth
    ld a, '4'
    ld (_netchesszx_mqtt_code + 5), a
    ld a, '5'
    ld (_netchesszx_mqtt_code + 6), a
    xor a
    ld (_netchesszx_mqtt_code + 7), a
    ld a, 13
    ld (CTX_KEY), a
    call _setup_step_ovl_entry
    ld a, (CTX_NOTICE)
    cp 4
    jp nz, test_bad_room_fifth_notice
    ld a, (_setup_room_editing)
    cp 1
    jp nz, test_bad_room_fifth_edit
    xor a
    ld (_netchesszx_mqtt_code + 6), a
    ld a, 13
    ld (CTX_KEY), a
    call _setup_step_ovl_entry
    ld a, (_setup_room_editing)
    or a
    jp nz, test_bad_room_confirm

    ; Selecting MQTT for JOIN preserves a valid room, marks rows 2-3 defined
    ; and keeps the cursor on LINK without entering the editor.
    ld hl, test_room
    ld de, _netchesszx_mqtt_code
    ld bc, 7
    ldir
    ld a, 1
    ld (_setup_choice), a
    xor a
    ld (_setup_choice + 1), a
    ld (_setup_focus_choice + 1), a
    ld (_setup_room_editing), a
    ld hl, 0x0fdf
    ld (_setup_defined_mask), hl
    ld (_setup_visible_mask), hl
    ld a, 1
    ld (_setup_cursor), a
    ld a, 32
    ld (CTX_KEY), a
    call _setup_step_ovl_entry
    ld hl, _netchesszx_mqtt_code
    ld de, test_room
    ld b, 7
test_preserved_room_loop:
    ld a, (de)
    cp (hl)
    jp nz, test_bad_room_preserve
    inc de
    inc hl
    djnz test_preserved_room_loop
    ld a, (_setup_cursor)
    cp 1
    jp nz, test_bad_room_preserve
    ld a, (_setup_defined_mask)
    and 0x0c
    cp 0x0c
    jp nz, test_bad_room_preserve
    ld a, (_setup_room_editing)
    or a
    jp nz, test_bad_room_preserve

    ; An invalid stored JOIN room is normalised to NC plus an empty editable
    ; suffix and leaves rows 2-3 undefined; selecting ROOM opens the editor
    ; empty after N and ESC restores NC.
    xor a
    ld (_setup_choice + 1), a
    ld (_setup_focus_choice + 1), a
    ld (_netchesszx_mqtt_code), a
    ld hl, 0x0fdf
    ld (_setup_defined_mask), hl
    ld a, 1
    ld (_setup_cursor), a
    ld a, 32
    ld (CTX_KEY), a
    call _setup_step_ovl_entry
    ld a, (_setup_defined_mask)
    and 0x0c
    jp nz, test_bad_room_init
    ld a, (_setup_cursor)
    cp 1
    jp nz, test_bad_room_init
    ld a, 2
    ld (_setup_cursor), a
    ld a, 32
    ld (CTX_KEY), a
    call _setup_step_ovl_entry
    ld a, (_netchesszx_mqtt_code)
    cp 'N'
    jp nz, test_bad_room_init
    ld hl, (_netchesszx_mqtt_code + 1)
    ld a, h
    or l
    jp nz, test_bad_room_init
    ld a, (_setup_cursor)
    cp 2
    jp nz, test_bad_room_init
    ld a, (_setup_room_editing)
    cp 1
    jp nz, test_bad_room_init
    ld hl, (_edit_buf)
    ld de, _netchesszx_mqtt_code + 1
    or a
    sbc hl, de
    jp nz, test_bad_room_init
    ld a, (_edit_max)
    cp 5
    jp nz, test_bad_room_init
    ld a, 0x8a
    ld (CTX_KEY), a
    call _setup_step_ovl_entry
    ld hl, (_netchesszx_mqtt_code)
    ld de, 0x434e
    or a
    sbc hl, de
    jp nz, test_bad_room_init
    ld a, (_netchesszx_mqtt_code + 2)
    or a
    jp nz, test_bad_room_init

    ; CREATE+MQTT maps all seed nibbles into hexadecimal room characters
    ; when switching LINK from DIRECT to MQTT in CREATE.
    ld hl, 0xabcd
    ld (0x5c78), hl
    ld hl, 0x0fff
    ld (_setup_defined_mask), hl
    xor a
    ld (_setup_focus_choice), a
    ld (_setup_choice), a
    ld (_setup_choice + 1), a
    ld (_setup_focus_choice + 1), a
    ld a, 1
    ld (_setup_cursor), a
    ld a, 32
    ld (CTX_KEY), a
    call _setup_step_ovl_entry
    ld hl, _netchesszx_mqtt_code
    ld de, test_created_room
    ld b, 7
test_created_room_loop:
    ld a, (de)
    cp (hl)
    jp nz, test_bad_room_create
    inc de
    inc hl
    djnz test_created_room_loop

    ; MQTT's row 3 is the room's broker, beside ROOM: DOWN reaches it.
    ld hl, test_room
    ld de, _netchesszx_mqtt_code
    ld bc, 7
    ldir
    ld a, 1
    ld (_setup_choice + 1), a
    ld hl, 0x000f
    ld (_setup_visible_mask), hl
    ld a, 2
    ld (_setup_cursor), a
    ld a, 1
    call test_nav
    ld a, (_setup_cursor)
    cp 3
    jp nz, test_bad_broker_nav
    ; SPACE rolls its letter C, D, E, C in place, marks the record dirty and
    ; redraws the line.
    xor a
    ld (_setup_config_dirty), a
    ld a, 32
    ld (CTX_KEY), a
    call _setup_step_ovl_entry
    ld a, (_netchesszx_mqtt_code + 1)
    cp 'D'
    jp nz, test_bad_broker_roll
    ld a, (_setup_cursor)
    cp 3
    jp nz, test_bad_broker_roll
    ld a, (_setup_room_editing)
    or a
    jp nz, test_bad_broker_roll
    ld a, (_setup_config_dirty)
    or a
    jp z, test_bad_broker_roll
    ld a, (CTX_FLAGS)
    and 0x0b
    cp 0x0b
    jp nz, test_bad_broker_roll
    call _setup_step_ovl_entry
    ld a, (_netchesszx_mqtt_code + 1)
    cp 'E'
    jp nz, test_bad_broker_roll
    call _setup_step_ovl_entry
    ld a, (_netchesszx_mqtt_code + 1)
    cp 'C'
    jp nz, test_bad_broker_roll
    ; A typed ND or NE room confirms; NF is refused with ROOM's notice.
    ld a, 'D'
    call test_broker_confirm
    jp nz, test_bad_broker_letter
    ld a, 'E'
    call test_broker_confirm
    jp nz, test_bad_broker_letter
    ld a, 'F'
    call test_broker_confirm
    jp z, test_bad_broker_letter
    ld a, 0x8a
    ld (CTX_KEY), a
    call _setup_step_ovl_entry

    ; Navigation skips no visible row and reaches ACTION after eleven
    ; DOWNs (ten on SpectraNext): NOTAT, COLOR, VIEW and SOUND hold two lines.
    ld a, 1
    ld (_setup_choice + 1), a
    ld hl, 0x07ff
    ld (_setup_visible_mask), hl
    xor a
    ld (_setup_cursor), a
    ld b, 11
IFDEF NETCHESSZX_SPECTRANEXT
    dec b
ENDIF
test_walk_down:
    push bc
    ld a, 1
    call test_nav
    pop bc
    djnz test_walk_down
    ld a, (_setup_cursor)
    cp 10
    jp nz, test_bad_current_navigation

    ; Selecting HINTS toggles it in place, dirties the record and requests
    ; ACTION repaint so EDIT becomes SAVE immediately.
    ld hl, 0x0fff
    ld (_setup_defined_mask), hl
    ld (_setup_visible_mask), hl
    xor a
    ld (_setup_choice), a
    ld (_setup_choice + 1), a
    ld (_setup_choice + 4), a
    ld (_setup_focus_choice + 4), a
    ld (_setup_config_dirty), a
    ld a, 9
    ld (_setup_cursor), a
    ld a, 32
    ld (CTX_KEY), a
    call _setup_step_ovl_entry
    ld a, (_setup_cursor)
    cp 9
    jp nz, test_bad_current_hints_cursor
    ld a, (_setup_choice + 4)
    dec a
    jp nz, test_bad_current_hints_cursor
    ld a, (CTX_FLAGS)
    and 0x20
    jp z, test_bad_current_hints_action
    ld hl, (_setup_defined_mask)
    ld (test_visible_out), hl
    call _setup_compute_visible_ovl_entry
    ld hl, (test_visible_out)
    ld de, 0x0fff
    or a
    sbc hl, de
    jp nz, test_bad_current_hints_visible
    ld a, (_setup_config_dirty)
    or a
    jp z, test_bad_current_hints_action

    ; BOARD previews every theme in order, but leaving without SELECT restores
    ; the last confirmed theme. SELECT promotes the preview to confirmed.
    ld a, 7
    ld (_setup_cursor), a
    xor a
    ld (_setup_focus_board_theme), a
    ld (_setup_game_focus), a
    ld (_netchesszx_board_theme_index), a
    ld a, 0x84
    ld (CTX_KEY), a
    call _setup_step_ovl_entry
    ld a, (_setup_focus_board_theme)
    cp 1
    jp nz, test_bad_board_preview
    ld a, (CTX_FLAGS)
    and 0x08
    jp z, test_bad_board_preview
    call _setup_step_ovl_entry
    ld a, (_setup_focus_board_theme)
    cp 2
    jp nz, test_bad_board_preview
    call _setup_step_ovl_entry
    ld a, (_setup_focus_board_theme)
    cp 3
    jp nz, test_bad_board_preview
    call _setup_step_ovl_entry
    ld a, (_setup_focus_board_theme)
    cp 4
    jp nz, test_bad_board_preview
    call _setup_step_ovl_entry
    ld a, (_setup_focus_board_theme)
    or a
    jp nz, test_bad_board_preview

    ld a, 7
    ld (_setup_cursor), a
    ld a, 4
    ld (_setup_focus_board_theme), a
    ld (_netchesszx_board_theme_index), a
    ld a, 32
    ld (CTX_KEY), a
    call _setup_step_ovl_entry
    ld a, (_setup_game_focus)
    cp 4
    jp nz, test_bad_board_select

    ; A finished CREATE menu (HINTS defined) that switches to JOIN must keep
    ; GAME SETUP and ACTION visible. IP/PORT are invalidated; COLOR is
    ; JOIN-hidden.
    xor a
    ld (_setup_choice), a
    ld (_setup_choice + 1), a
    ld (_setup_cursor), a
    ld (_netchesszx_direct_host), a
    ld (_setup_focus_choice), a
    ld hl, 0x03ff
    ld (_setup_defined_mask), hl
    ld hl, 0x07ff
    ld (_setup_visible_mask), hl
    ld a, 32
    ld (CTX_KEY), a
    call _setup_step_ovl_entry
    ld hl, (_setup_defined_mask)
    ld (test_visible_out), hl
    call _setup_compute_visible_ovl_entry
    ld hl, (test_visible_out)
    ld a, l
    and 0xc0
    cp 0xc0
    jp nz, test_bad_join_keeps_game_setup
    ld a, h
    and 0x07
    cp 0x07
    jp nz, test_bad_join_keeps_game_setup
    ld hl, (test_visible_out)
    ld (_setup_visible_mask), hl

    ; Returning to CREATE reveals COLOR during endpoint refresh. The reducer
    ; marks that newly visible row explicitly for MENU_CONFIG, next to GAME,
    ; whose new value rolls in. From JOIN, ENTER passes REVIEW's focus first.
    xor a
    ld (_setup_cursor), a
    ld hl, _setup_defined_mask + 1
    set 7, (hl)                  ; Skip REVIEW and COMPUTER to CREATE.
    ld a, 13
    ld (CTX_KEY), a
    call _setup_step_ovl_entry
    ld a, (_setup_choice)
    or a
    jp nz, test_bad_create_restores_color
    ld a, (_setup_cursor)
    or a
    jp nz, test_bad_create_restores_color
    ld a, (CTX_CLEAR)
    cp 0xfe
    jp nz, test_bad_create_restores_color
    ld hl, (CTX_FORCE)
    ld de, 0x0025
    or a
    sbc hl, de
    jp nz, test_bad_create_restores_color
    jp test_player_name

; Always-expanded network menu: CREATE shows all 12 logical rows (0x0fff)
; including NAME (row 11) and COLOR (row 5); JOIN hides COLOR (0x0fdf).
test_player_name:
    xor a
    ld (_setup_choice), a
    ld (_setup_room_editing), a
    ld a, 1
    ld (_setup_choice + 1), a
    ld hl, 0x0fff
    ld (test_visible_out), hl
    call _setup_compute_visible_ovl_entry
    ld hl, (test_visible_out)
    ld de, 0x0fff
    or a
    sbc hl, de
    jp nz, test_bad_player_name_visible
    ; JOIN hides COLOR while keeping every other row visible.
    ld a, 1
    ld (_setup_choice), a
    ld hl, 0x0fdf
    ld (test_visible_out), hl
    call _setup_compute_visible_ovl_entry
    xor a
    ld (_setup_choice), a
    ld hl, (test_visible_out)
    ld de, 0x0fdf
    or a
    sbc hl, de
    jp nz, test_bad_player_name_visible

    ; TIME <-> NAME <-> NOTAT, never through logical order.
    ld hl, 0x0bff
    ld (_setup_visible_mask), hl
    ld hl, 0x0bff
    ld (_setup_defined_mask), hl
    ld a, 4
    ld (_setup_cursor), a
    ld a, 1
    call test_step_row
    cp 11
    jp nz, test_bad_player_name_order
    ld (_setup_cursor), a
    ld a, 1
    call test_step_row
    cp 6
    jp nz, test_bad_player_name_order
    ld (_setup_cursor), a
    xor a
    call test_step_row
    cp 11
    jp nz, test_bad_player_name_order
    ld (_setup_cursor), a
    xor a
    call test_step_row
    cp 4
    jp nz, test_bad_player_name_order
    ld a, 10
    ld (_setup_cursor), a
    ld a, 1
    call test_step_row
    cp 10
    jp nz, test_bad_player_name_order
    ; JOIN hides COLOR: NAME and NOTAT step as before.
    ld hl, 0x0bdf
    ld (_setup_visible_mask), hl
    ld a, 11
    ld (_setup_cursor), a
    ld a, 1
    call test_step_row
    cp 6
    jp nz, test_bad_player_name_order
    ld (_setup_cursor), a
    xor a
    call test_step_row
    cp 11
    jp nz, test_bad_player_name_order

    ; SELECT on NAME binds the ten-character editor to the low-RAM name.
    ld hl, test_name_before
    ld de, PLAYER_NAME
    ld bc, 11
    ldir
    ld a, 11
    ld (_setup_cursor), a
    ld a, 13
    ld (CTX_KEY), a
    call _setup_step_ovl_entry
    ld a, (_setup_room_editing)
    cp 1
    jp nz, test_bad_player_name_edit
    ld a, (_setup_edit_row)
    cp 11
    jp nz, test_bad_player_name_edit
    ld hl, (_edit_buf)
    ld de, PLAYER_NAME
    or a
    sbc hl, de
    jp nz, test_bad_player_name_edit
    ld a, (_edit_max)
    cp 10
    jp nz, test_bad_player_name_edit
    ; Lower case is folded; punctuation other than '-' and '_' is refused.
    ld a, 'n'
    call test_name_key
    cp 'N'
    jp nz, test_bad_player_name_keys
    ld a, '_'
    call test_name_key
    cp '_'
    jp nz, test_bad_player_name_keys
    ld a, '7'
    call test_name_key
    cp '7'
    jp nz, test_bad_player_name_keys
    ld a, '!'
    call test_name_key
    or a
    jp nz, test_bad_player_name_keys
    ld a, ' '
    ld (test_last_edit_key), a
    ; An empty name is a valid answer: confirm defines NAME and moves on to
    ; NOTAT, GAME SETUP's first row.
    xor a
    ld (PLAYER_NAME), a
    ld hl, 0x001f
    ld (_setup_defined_mask), hl
    ld hl, 0x081f
    ld (_setup_visible_mask), hl
    ld a, 13
    ld (CTX_KEY), a
    call _setup_step_ovl_entry
    ld a, (_setup_room_editing)
    or a
    jp nz, test_bad_player_name_confirm
    ld a, (_setup_defined_mask + 1)
    and 0x08
    jp z, test_bad_player_name_confirm
    ld a, (_setup_cursor)
    cp 6
    jp nz, test_bad_player_name_confirm
    ld a, (_setup_config_dirty)
    or a
    jp z, test_bad_player_name_confirm
    ; ESC restores the previous name.
    ld hl, test_name_before
    ld de, PLAYER_NAME
    ld bc, 11
    ldir
    ld a, 11
    ld (_setup_cursor), a
    ld a, 13
    ld (CTX_KEY), a
    call _setup_step_ovl_entry
    xor a
    ld (PLAYER_NAME), a
    ld a, 0x8a
    ld (CTX_KEY), a
    call _setup_step_ovl_entry
    ld a, (PLAYER_NAME)
    cp 'O'
    jp nz, test_bad_player_name_confirm

    ; An empty NAME takes a typed key as its first character: the key opens
    ; the editor and types itself. A NAME with text ignores it.
    xor a
    ld (_setup_room_editing), a
    ld (PLAYER_NAME), a
    ld a, 11
    ld (_setup_cursor), a
    ld a, 'a'
    call test_name_key
    cp 'A'
    jp nz, test_bad_type_first
    ld a, (_setup_room_editing)
    cp 1
    jp nz, test_bad_type_first
    ld a, (_setup_edit_row)
    cp 11
    jp nz, test_bad_type_first
    ld a, 0x8a
    ld (CTX_KEY), a
    call _setup_step_ovl_entry
    ld hl, test_name_before
    ld de, PLAYER_NAME
    ld bc, 11
    ldir
    ld a, 'c'
    call test_name_key
    or a
    jp nz, test_bad_type_first
    ld a, (_setup_room_editing)
    or a
    jp nz, test_bad_type_first

    ; LEFT/RIGHT move to the other control on the line: SET <-> HINTS and
    ; GAME <-> LINK, never to a hidden one.
    ld hl, 0x0bff
    ld (_setup_visible_mask), hl
    ld a, 8
    ld (_setup_cursor), a
    ld a, 0x84
    ld (CTX_KEY), a
    call _setup_step_ovl_entry
    ld a, (_setup_cursor)
    cp 9
    jp nz, test_bad_partner
    ld hl, (CTX_FORCE)
    ld de, 0x0300
    or a
    sbc hl, de
    jp nz, test_bad_partner
    ld a, 0x83
    ld (CTX_KEY), a
    call _setup_step_ovl_entry
    ld a, (_setup_cursor)
    cp 8
    jp nz, test_bad_partner
    xor a
    ld (_setup_cursor), a
    ld a, 0x84
    ld (CTX_KEY), a
    call _setup_step_ovl_entry
    ld a, (_setup_cursor)
    cp 1
    jp nz, test_bad_partner
    ld hl, 0x0001
    ld (_setup_visible_mask), hl
    xor a
    ld (_setup_cursor), a
    ld a, 0x84
    ld (CTX_KEY), a
    call _setup_step_ovl_entry
    ld a, (_setup_cursor)
    or a
    jp nz, test_bad_partner

    ; JOIN+DIRECT: an accepted IP keeps the valid stored port defined and
    ; continues at TIME instead of walking the user through PORT.
    ld a, 1
    ld (_setup_choice), a
    xor a
    ld (_setup_choice + 1), a
    ld (_setup_room_editing), a
    ld (_setup_defined_mask + 1), a
    ld a, 3
    ld (_setup_defined_mask), a
    ld hl, 0x000f
    ld (_setup_visible_mask), hl
    ld hl, test_port_default
    ld de, _setup_port_text
    ld bc, 5
    ldir
    ld hl, test_ip_max
    call test_copy_ip
    ld a, 2
    ld (_setup_cursor), a
    ld a, 13
    ld (CTX_KEY), a
    call _setup_step_ovl_entry
    ld a, (_setup_room_editing)
    cp 1
    jp nz, test_bad_join_ip_port
    ld a, 13
    ld (CTX_KEY), a
    call _setup_step_ovl_entry
    ld a, (_setup_room_editing)
    or a
    jp nz, test_bad_join_ip_port
    ld a, (_setup_defined_mask)
    and 0x0c
    cp 0x0c
    jp nz, test_bad_join_ip_port
    ld a, (_setup_cursor)
    cp 4
    jp nz, test_bad_join_ip_port
    ; Without a valid port the accepted IP still stops on PORT.
    xor a
    ld (_setup_port_text), a
    ld (_setup_room_editing), a
    ld a, 3
    ld (_setup_defined_mask), a
    ld a, 2
    ld (_setup_cursor), a
    ld a, 13
    ld (CTX_KEY), a
    call _setup_step_ovl_entry
    ld a, 13
    ld (CTX_KEY), a
    call _setup_step_ovl_entry
    ld a, (_setup_defined_mask)
    and 0x0c
    cp 0x04
    jp nz, test_bad_join_ip_port
    ld a, (_setup_cursor)
    cp 3
    jp nz, test_bad_join_ip_port

    ; Returning from JOIN to CREATE keeps the complete menu intact, uses
    ; CLEAR_ENDPOINT (0xfe), keeps cursor on GAME and restores endpoint bits
    ; when the stored port is valid.
    ld a, 1
    ld (_setup_choice), a
    xor a
    ld (_setup_choice + 1), a
    ld (_setup_focus_choice), a
    ld (_setup_focus_choice + 1), a
    ld (_setup_cursor), a
    ld (_setup_room_editing), a
    ld hl, 5000
    ld (_netchesszx_direct_port), hl
    ld hl, 0x8fff
    ld (_setup_defined_mask), hl
    ld hl, 0x0fdf
    ld (_setup_visible_mask), hl
    ld a, 32
    ld (CTX_KEY), a
    call _setup_step_ovl_entry
    ld hl, (_setup_defined_mask)
    ld de, 0x0fff
    or a
    sbc hl, de
    jp nz, test_bad_game_wipe
    ld a, (CTX_CLEAR)
    cp 0xfe
    jp nz, test_bad_game_wipe
    ld a, (_setup_cursor)
    or a
    jp nz, test_bad_game_wipe

    ; ENTER on a complete menu's answered GAME/LINK commits the next value
    ; and keeps the cursor: the value rolls (PAINT on its row) and the rows
    ; below render. GAME CREATE -> JOIN, then LINK MQTT -> DIRECT.
    xor a
    ld (_setup_choice), a
    ld (_setup_focus_choice), a
    inc a
    ld (_setup_choice + 1), a
    ld (_setup_focus_choice + 1), a
    xor a
    call test_answered
    jp nz, test_bad_reselect_game
    ld a, (_setup_choice)
    cp 1
    jp nz, test_bad_reselect_game
    ld a, 1
    call test_answered
    jp nz, test_bad_reselect_mqtt
    ld a, (_setup_choice + 1)
    or a
    jp nz, test_bad_reselect_mqtt

    ; Confirming emptied endpoint text is refused with that field's notice
    ; and reopens the editor on it: ROOM, IP, then PORT.
    ld hl, test_room
    ld de, _netchesszx_mqtt_code
    ld bc, 7
    ldir
    ld a, 1
    ld (_setup_choice), a
    ld (_setup_choice + 1), a
    ld a, 2
    ld de, _netchesszx_mqtt_code + 1
    call test_empty_confirm
    jp nz, test_bad_empty_room
    cp 4
    jp nz, test_bad_empty_room
    xor a
    ld (_setup_choice + 1), a
    ld hl, test_ip_max
    call test_copy_ip
    ld a, 2
    ld de, _netchesszx_direct_host
    call test_empty_confirm
    jp nz, test_bad_empty_ip
    cp 3
    jp nz, test_bad_empty_ip
    ld hl, test_port_default
    ld de, _setup_port_text
    ld bc, 5
    ldir
    ld a, 3
    ld de, _setup_port_text
    call test_empty_confirm
    jp nz, test_bad_empty_port
    cp 5
    jp nz, test_bad_empty_port

    ; GAME: REVIEW (defined-mask bit 12 chosen, 13 focused). ENTER cycles
    ; CREATE, JOIN, REVIEW in place: REVIEW keeps the cursor on GAME and
    ; leaves GAME, COLOR, NOTAT, BOARD, SET and ACTION; CREATE leaves it
    ; again. LEFT/RIGHT find no partner there. Entering and leaving roll
    ; GAME and ask MENU_CONFIG for CLEAR_REVIEW: only the rows that go and
    ; come change, never the whole panel.
    xor a
    ld (_setup_room_editing), a
    ld (_setup_cursor), a
    ld (_setup_focus_choice), a
    ld (_setup_choice), a
    ld hl, 0x0fff
    ld (_setup_defined_mask), hl
    ld (_setup_visible_mask), hl
    ld a, 13
    call test_review_key
    ld a, (_setup_choice)
    cp 1
    jp nz, test_bad_review_mode
    ld a, 13
    call test_review_key
    ld a, (_setup_defined_mask + 1)
    and 0x30
    cp 0x30
    jp nz, test_bad_review_mode
    ld a, (_netchesszx_review_flags)
    and 0x40
    jp z, test_bad_review_mode
    call test_review_toggle_ctx
    jp nz, test_bad_review_mode
    ld a, (_setup_cursor)
    or a
    jp nz, test_bad_review_mode
    ld hl, (_setup_defined_mask)
    ld (test_visible_out), hl
    call _setup_compute_visible_ovl_entry
    ld hl, (test_visible_out)
    ld de, 0x05f3
    or a
    sbc hl, de
    jp nz, test_bad_review_mode
    ld (_setup_visible_mask), de
    ; Under REVIEW, SOUND (row 15) stays read-only OFF and UP/DOWN skip it.
    ld a, 5
    ld (_setup_cursor), a
    ld a, 1
    call test_step_row
    cp 7
    jp nz, test_bad_review_mode
    ld (_setup_cursor), a
    xor a
    call test_step_row
    cp 5
    jp nz, test_bad_review_mode
    xor a
    ld (_setup_cursor), a
    ; RIGHT moves to LIST, in LINK's slot. ENTER rolls ALL, PGN, SAVED in
    ; place (LIST's paint and roll), keeping the cursor and the other
    ; review options; LEFT goes back to GAME.
    ld a, 0x84
    call test_review_key
    ld a, (_setup_cursor)
    dec a
    jp nz, test_bad_review_list
    ld a, 0xfc
    ld (_netchesszx_review_flags), a
    xor a
    ld (_setup_config_dirty), a
    ld a, 13
    call test_review_key
    ld a, 13
    call test_review_key
    ld a, (_netchesszx_review_flags)
    cp 0xfe
    jp nz, test_bad_review_list
    ld a, (_setup_config_dirty)
    dec a
    jp nz, test_bad_review_list
    ld a, 13
    call test_review_key
    ld a, (_netchesszx_review_flags)
    cp 0xfc
    jp nz, test_bad_review_list
    ld a, (_setup_cursor)
    dec a
    jp nz, test_bad_review_list
    ld a, (CTX_FORCE)
    cp 2
    jp nz, test_bad_review_list
    ld a, (CTX_FLAGS)
    and 0x0a
    cp 0x0a
    jp nz, test_bad_review_list
    ld a, 0x83
    call test_review_key
    ld a, (_setup_cursor)
    or a
    jp nz, test_bad_review_mode
    ld a, 13
    call test_review_key
    ; COMPUTER follows REVIEW, preserves the online role/link and exposes
    ; COLOR plus START even with no configured endpoint.
    ld a, (_setup_defined_mask + 1)
    and 0xf0
    cp 0xc0
    jp nz, test_bad_review_mode
    ld a, (_setup_choice)
    cp 1
    jp nz, test_bad_review_mode
    ld hl, 0xc001                ; No network endpoint was ever answered.
    ld (test_visible_out), hl
    call _setup_compute_visible_ovl_entry
    ld hl, (test_visible_out)
    ld de, 0x3ff3                ; THINK, ENGINE and LEVEL too
    or a
    sbc hl, de
    jp nz, test_bad_review_mode
    ld a, 13
    call test_review_key
    ld a, (_setup_defined_mask + 1)
    and 0x30
    jp nz, test_bad_review_mode
    ld a, (_netchesszx_review_flags)
    and 0x40
    jp nz, test_bad_review_mode
    call test_review_toggle_ctx
    jp nz, test_bad_review_mode
    ld a, (_setup_choice)
    or a
    jp nz, test_bad_review_mode
    ld a, (_setup_cursor)
    or a
    jp nz, test_bad_review_mode
    ; No link: GAME rolls between CPU and REVIEW and never reaches CREATE.
    ld a, 2
    ld (_setup_restart_requested), a
    ld hl, 0xcff3
    ld (_setup_defined_mask), hl
    ld a, 13
    call test_review_key
    ld a, (_setup_defined_mask + 1)
    and 0xf0
    cp 0x30
    jp nz, test_bad_review_mode
    ld a, 13
    call test_review_key
    ld a, (_setup_defined_mask + 1)
    and 0xf0
    cp 0xc0
    jp nz, test_bad_review_mode
    xor a
    ld (_setup_restart_requested), a
    ; SAVE under CPU reloaded CREATE over a JOIN whose IP and PORT (or room)
    ; were open. Back to CREATE answers them again, unless the port is bad.
    ld hl, 5000
    xor a
    call test_cpu_to_create
    cp 0x0c
    jp nz, test_bad_cpu_create
    ld hl, 0
    xor a
    call test_cpu_to_create
    jp nz, test_bad_cpu_create
    ld hl, test_room
    ld de, _netchesszx_mqtt_code
    ld bc, 7
    ldir
    ld hl, 0
    ld a, 1
    call test_cpu_to_create
    cp 0x0c
    jp nz, test_bad_cpu_create
    xor a
    ld (_setup_choice + 1), a
    ld (_setup_focus_choice + 1), a
    ; Outside REVIEW, COLOR <-> SOUND <-> BOARD resumes normally.
    ld hl, 0x07ff
    ld (_setup_visible_mask), hl
    ld a, 5
    ld (_setup_cursor), a
    ld a, 1
    call test_step_row
    cp 15
    jp nz, test_bad_review_mode
    ld a, 7
    ld (_setup_cursor), a
    xor a
    call test_step_row
    cp 15
    jp nz, test_bad_review_mode
    xor a
    ld (_setup_cursor), a
    ld (_setup_room_editing), a
    jp test_store_result
test_review_key:
    ld (CTX_KEY), a
    jp _setup_step_ovl_entry
; HL = stored port, A = link. Z and A = the defined bits of rows 2 and 3.
test_cpu_to_create:
    ld (_netchesszx_direct_port), hl
    ld (_setup_choice + 1), a
    ld (_setup_focus_choice + 1), a
    xor a
    ld (_setup_choice), a
    ld hl, 0xcff3
    ld (_setup_defined_mask), hl
    ld a, 13
    call test_review_key
    ld a, (_setup_defined_mask)
    and 0x0c
    ret
test_bad_cpu_create:
    ld a, 101
    jp test_store_result
test_bad_review_list:
    ld a, 49
    jp test_store_result
; Z when a REVIEW toggle asked for CLEAR_REVIEW, GAME's roll (PAINT and its
; force bit), RENDER, TIME/ACTION and SUPPRESS.
test_review_toggle_ctx:
    ld a, (CTX_CLEAR)
    cp 0xfd
    ret nz
    ld a, (CTX_FORCE)
    and 1
    xor 1
    ret nz
    ld a, (CTX_FLAGS)
    and 0x3b
    cp 0x3b
    ret
test_bad_review_mode:
    ld a, 41
    jp test_store_result
test_bad_join_ip_port:
    ld a, 99
    jp test_store_result
test_bad_type_first:
    ld a, 80
    jp test_store_result
test_bad_partner:
    ld a, 81
    jp test_store_result
test_bad_game_wipe:
    ld a, 70
    jp test_store_result
test_bad_game_first:
    ld a, 71
    jp test_store_result
test_bad_reselect_game:
    ld a, 72
    jp test_store_result
test_bad_reselect_mqtt:
    ld a, 73
    jp test_store_result
test_bad_reselect_direct:
    ld a, 74
    jp test_store_result
test_bad_broker_nav:
    ld a, 82
    jp test_store_result
test_bad_broker_roll:
    ld a, 83
    jp test_store_result
test_bad_broker_letter:
    ld a, 84
    jp test_store_result

; A = broker letter. Types NA1234 over ROOM's editor and confirms it.
; Z when the room was accepted (the editor closed), else NZ.
test_broker_confirm:
    push af
    ld hl, test_room
    ld de, _netchesszx_mqtt_code
    ld bc, 7
    ldir
    pop af
    ld (_netchesszx_mqtt_code + 1), a
    ld a, 1
    ld (_setup_choice), a
    ld (_setup_choice + 1), a
    ld (_setup_room_editing), a
    ld a, 2
    ld (_setup_cursor), a
    ld (_setup_edit_row), a
    ld a, 13
    ld (CTX_KEY), a
    call _setup_step_ovl_entry
    ld a, (_setup_room_editing)
    or a
    ret
test_bad_empty_room:
    ld a, 75
    jp test_store_result
test_bad_empty_ip:
    ld a, 76
    jp test_store_result
test_bad_empty_port:
    ld a, 77
    jp test_store_result

; A = endpoint cursor, DE = its editable text. SELECT opens the editor on DE,
; then ENTER on emptied text must reopen it there. Returns NZ on any
; structural failure, else A = the notice.
test_empty_confirm:
    ld (_setup_cursor), a
    xor a
    ld (_setup_room_editing), a
    push de
    ld a, 32
    ld (CTX_KEY), a
    call _setup_step_ovl_entry
    pop de
    call test_editing_de
    ret nz
    xor a
    ld (de), a
    push de
    ld a, 13
    ld (CTX_KEY), a
    call _setup_step_ovl_entry
    pop de
    call test_editing_de
    ret nz
    ld a, (CTX_NOTICE)
    ret

; Z when the editor is open on DE. Preserves DE.
test_editing_de:
    ld a, (_setup_room_editing)
    dec a
    ret nz
    ld hl, (_edit_buf)
    or a
    sbc hl, de
    ret

; A = cursor (0 GAME, 1 LINK). ENTER on a complete menu (ACTION visible).
; Z when the cursor stayed, the row is marked to roll (PAINT and its bit in
; CTX_FORCE) and the rows below render.
test_answered:
    ld (_setup_cursor), a
    ld (test_answered_row), a
    xor a
    ld (_setup_room_editing), a
    ld hl, 0x03ff
    ld (_setup_defined_mask), hl
    ld hl, 0x07ff
    ld (_setup_visible_mask), hl
    ld a, 13
    ld (CTX_KEY), a
    call _setup_step_ovl_entry
    ld a, (CTX_FLAGS)
    and 0x03
    cp 0x03
    ret nz
    ld a, (_setup_room_editing)
    or a
    ret nz
    ld a, (test_answered_row)
    ld hl, _setup_cursor
    cp (hl)
    ret nz
    inc a
    ld b, a
    ld hl, CTX_FORCE
    and (hl)
    cp b
    ret
test_answered_row:
    DEFB 0

; DE = expected CTX_FORCE / defined mask. Z when equal.
test_force_is:
    ld hl, (CTX_FORCE)
    jr test_hl_is
test_mask_is:
    ld hl, (_setup_defined_mask)
test_hl_is:
    or a
    sbc hl, de
    ret

; A = direction (1 down, 0 up). Exercises the Setup visual-order stepper.
test_step_row:
    jp setup_row_step
; A = 0 up / 1 down, the row walk MENU_CONFIG gives UP and DOWN.
test_nav:
    call setup_row_step
    ld (_setup_cursor), a
    ret

; A = typed key while editing NAME. Returns the key forwarded to the editor.
test_name_key:
    ld (CTX_KEY), a
    xor a
    ld (test_last_edit_key), a
    call _setup_step_ovl_entry
    ld a, (test_last_edit_key)
    ret

test_bad_player_name_visible:
    ld a, 60
    jp test_store_result
test_bad_player_name_order:
    ld a, 61
    jp test_store_result
test_bad_player_name_edit:
    ld a, 62
    jp test_store_result
test_bad_player_name_keys:
    ld a, 63
    jp test_store_result
test_bad_player_name_confirm:
    ld a, 64
    jp test_store_result

test_bad_current_visible:
    ld a, 21
    jp test_store_result
test_bad_current_navigation:
    ld a, 22
    jp test_store_result
test_bad_current_hints_action:
    ld a, 42
    jp test_store_result
test_bad_current_hints_cursor:
    ld a, 40
    jp test_store_result
test_bad_current_hints_visible:
    ld a, 41
    jp test_store_result
test_bad_default_port:
    ld a, 27
    jp test_store_result
test_bad_default_room:
    ld a, 28
    jp test_store_result
test_bad_invalid_room_edit:
    ld a, 29
    jp test_store_result
test_bad_room_preserve:
    ld a, 43
    jp test_store_result
test_bad_empty_port_edit:
    ld a, 44
    jp test_store_result
test_bad_complete_create_direct_port:
    ld a, 45
    jp test_store_result
test_bad_create_direct_port:
    ld a, 24
    jp test_store_result
test_bad_join_direct_ip:
    ld a, 25
    jp test_store_result
test_bad_join_keeps_game_setup:
    ld a, 46
    jp test_store_result
test_bad_create_restores_color:
    ld a, 47
    jp test_store_result
test_bad_ip_validator:
    ld a, 48
    jp test_store_result

    ; First run: dirty, GAME focused, SAVE active.
    ld a, 0xfc
    ld (CTX_KEY), a
    call _setup_step_ovl_entry
    ld a, (_setup_config_dirty)
    cp 1
    jp nz, test_bad_first_run
    ld a, (_setup_cursor)
    or a
    jp nz, test_bad_first_run
    ld hl, (_setup_visible_mask)
    ld de, 0x000f
    or a
    sbc hl, de
    jp nz, test_bad_first_run

    ; Completing CONNECTION SETUP reveals GAME SETUP once, with a full render.
    ld a, 3
    ld (_setup_cursor), a
    ld a, 0x82
    ld (CTX_KEY), a
    call _setup_step_ovl_entry
    ld hl, (_setup_visible_mask)
    ld de, 0x03ff
    or a
    sbc hl, de
    jp nz, test_bad_reveal
    ld a, (_setup_cursor)
    cp 4
    jp nz, test_bad_reveal
    ld a, (CTX_CLEAR)
    cp 0xfe
    jp nz, test_bad_reveal
    ld a, (CTX_FLAGS)
    cp 0x09
    jp nz, test_bad_reveal

    ; Dirty action invokes SAVE.
    ld a, 9
    ld (_setup_cursor), a
    xor a
    ld (_setup_action_focus), a
    ld a, 32
    ld (CTX_KEY), a
    call _setup_step_ovl_entry
    ld a, (CTX_ACTION)
    cp 4
    jp nz, test_bad_save

    ; Saving is optional: RIGHT reaches START while dirty and invokes it.
    ld a, 0x84
    ld (CTX_KEY), a
    call _setup_step_ovl_entry
    ld a, (_setup_action_focus)
    cp 1
    jp nz, test_bad_dirty_start
    ld a, 32
    ld (CTX_KEY), a
    call _setup_step_ovl_entry
    ld a, (CTX_ACTION)
    cp 3
    jp nz, test_bad_dirty_start

    ; DOWN on the action row is inert; EDIT is the explicit return to GAME.
    ld a, 0x82
    ld (CTX_KEY), a
    call _setup_step_ovl_entry
    ld a, (_setup_cursor)
    cp 9
    jp nz, test_bad_action_wrap

    ; Loaded/saved config focuses START and invokes it directly.
    ld a, 0xfe
    ld (CTX_KEY), a
    call _setup_step_ovl_entry
    ld a, (_setup_config_dirty)
    or a
    jp nz, test_bad_clean
    ld a, (_setup_cursor)
    cp 9
    jp nz, test_bad_clean
    ld a, (_setup_action_focus)
    cp 1
    jp nz, test_bad_clean
    ld a, 32
    ld (CTX_KEY), a
    call _setup_step_ovl_entry
    ld a, (CTX_ACTION)
    cp 3
    jp nz, test_bad_start

    ; EDIT returns to GAME without making the configuration dirty.
    xor a
    ld (_setup_action_focus), a
    ld a, 32
    ld (CTX_KEY), a
    call _setup_step_ovl_entry
    ld a, (_setup_cursor)
    or a
    jp nz, test_bad_edit
    ld a, (_setup_config_dirty)
    or a
    jp nz, test_bad_edit

    ; BOARD navigation previews only. Leaving restores the confirmed theme;
    ; SELECT confirms the per-game theme without dirtying connection config.
    ld a, 6
    ld (_setup_cursor), a
    xor a
    ld (_setup_focus_board_theme), a
    ld (_netchesszx_board_theme_index), a
    ld (_setup_config_dirty), a
    ld a, 0x84
    ld (CTX_KEY), a
    call _setup_step_ovl_entry
    ld a, (_netchesszx_board_theme_index)
    cp 1
    jp nz, test_bad_board_preview
    ld a, (_setup_focus_board_theme)
    or a
    jp nz, test_bad_board_preview
    ld a, (_setup_config_dirty)
    or a
    jp nz, test_bad_board_preview
    ld a, (CTX_FLAGS)
    cp 0x0a
    jp nz, test_bad_board_preview
    ld a, 0x82
    ld (CTX_KEY), a
    call _setup_step_ovl_entry
    ld a, (_setup_cursor)
    cp 7
    jp nz, test_bad_board_restore
    ld a, (_netchesszx_board_theme_index)
    or a
    jp nz, test_bad_board_restore
    ld a, 6
    ld (_setup_cursor), a
    ld a, 1
    ld (_netchesszx_board_theme_index), a
    ld a, 32
    ld (CTX_KEY), a
    call _setup_step_ovl_entry
    ld a, (_setup_focus_board_theme)
    cp 1
    jp nz, test_bad_board_select
    ld a, (_setup_config_dirty)
    or a
    jp nz, test_bad_board_select

IFNDEF NETCHESSZX_NEXT
    ; Classic can select RTC just like Next; probing happens after Setup.
    ld a, 3
    ld (_setup_cursor), a
    xor a
    ld (_setup_time_focus), a
    ld (_setup_focus_choice + 6), a
    ld (_setup_room_editing), a
    ld a, 32
    ld (CTX_KEY), a
    call _setup_step_ovl_entry
    ld a, (_setup_room_editing)
    or a
    jp nz, test_bad_classic_time
    ld a, (_setup_focus_choice + 6)
    cp 1
    jp nz, test_bad_classic_time
    ld a, (CTX_FLAGS)
    cp 0x09
    jp nz, test_bad_classic_time
    xor a
    ld (_setup_focus_choice + 6), a
    ld (_setup_config_dirty), a
ENDIF

    ; Three timezone digits must not wrap the 8-bit accumulator into range.
    ld hl, test_timezone_overflow
    ld de, _setup_timezone_text
    ld bc, 4
    ldir
    ld a, 3
    ld (_setup_edit_row), a
    ld a, 1
    ld (_setup_room_editing), a
    ld a, 13
    ld (CTX_KEY), a
    call _setup_step_ovl_entry
    ld a, (_setup_room_editing)
    cp 1
    jp nz, test_bad_timezone_overflow
    ld a, (CTX_NOTICE)
    cp 4
    jp nz, test_bad_timezone_overflow
    xor a
    ld (_setup_room_editing), a

    ; Decimal port editing rejects 16-bit overflow and accepts 65535.
    xor a
    ld (_setup_focus_choice + 1), a
    ld a, 2
    ld (_setup_cursor), a
    ld (_setup_edit_row), a
    ld a, 1
    ld (_setup_room_editing), a
    ld hl, test_port_overflow
    ld de, _setup_port_text
    ld bc, 6
    ldir
    ld a, 13
    ld (CTX_KEY), a
    call _setup_step_ovl_entry
    ld a, (_setup_room_editing)
    cp 1
    jp nz, test_bad_port_overflow
    ld hl, test_port_max
    ld de, _setup_port_text
    ld bc, 6
    ldir
    ld a, 13
    ld (CTX_KEY), a
    call _setup_step_ovl_entry
    ld a, (_setup_room_editing)
    or a
    jp nz, test_bad_port_max
    ld a, 0xfd
    ld (CTX_KEY), a
    call _setup_step_ovl_entry
    ld hl, (_netchesszx_direct_port)
    ld de, 0xffff
    or a
    sbc hl, de
    jp nz, test_bad_port_max

    ; Per-game binary choices never dirty the connection configuration.
    xor a
    ld (_setup_config_dirty), a
    ld (_setup_focus_choice + 2), a
    ld a, 4
    ld (_setup_cursor), a
    ld a, 0x84
    ld (CTX_KEY), a
    call _setup_step_ovl_entry
    ld hl, (CTX_FORCE)
    ld de, 0
    or a
    sbc hl, de
    jp nz, test_bad_dirty_mask
    ld a, (CTX_FLAGS)
    cp 0x0a
    jp nz, test_bad_dirty_mask
    ld a, 0x83
    ld (CTX_KEY), a
    call _setup_step_ovl_entry
    ld hl, (CTX_FORCE)
    ld de, 0
    or a
    sbc hl, de
    jp nz, test_bad_dirty_mask
    ld a, (CTX_FLAGS)
    cp 0x0a
    jp nz, test_bad_dirty_mask
    xor a
    ld (_setup_cursor), a
    ld (_setup_game_focus), a
    ld a, 32
    ld (CTX_KEY), a
    call _setup_step_ovl_entry
    ld hl, (CTX_FORCE)
    ld de, 0x0207
    or a
    sbc hl, de
    jp nz, test_bad_dirty_mask

    ; START rejects an empty JOIN+DIRECT host even if IP was never edited.
    ld a, 1
    ld (_setup_focus_choice), a
    xor a
    ld (_setup_focus_choice + 1), a
    ld (_netchesszx_direct_host), a
    ld a, 9
    ld (_setup_cursor), a
    ld a, 1
    ld (_setup_action_focus), a
    ld a, 32
    ld (CTX_KEY), a
    call _setup_step_ovl_entry
    ld a, (CTX_ACTION)
    or a
    jp nz, test_bad_start_ip
    ld a, (CTX_NOTICE)
    cp 3
    jp nz, test_bad_start_ip

    ; Repeating an already-selected horizontal focus is a true no-op.
    xor a
    ld (_setup_cursor), a
    ld (_setup_game_focus), a
    ld a, 0x83
    ld (CTX_KEY), a
    call _setup_step_ovl_entry
    ld a, (CTX_FLAGS)
    or a
    jp nz, test_bad_focus_repeat
    xor a
    jr test_store_result

test_bad_first_run:
    ld a, 3
    jr test_store_result
test_bad_save:
    ld a, 4
    jr test_store_result
test_bad_clean:
    ld a, 5
    jr test_store_result
test_bad_start:
    ld a, 6
    jr test_store_result
test_bad_edit:
    ld a, 7
    jr test_store_result
test_bad_port_overflow:
    ld a, 8
    jr test_store_result
test_bad_port_max:
    ld a, 9
    jr test_store_result
test_bad_dirty_mask:
    ld a, 10
    jr test_store_result
test_bad_dirty_start:
    ld a, 11
    jr test_store_result
test_bad_action_wrap:
    ld a, 12
    jr test_store_result
test_bad_board_preview:
    ld a, 13
    jr test_store_result
test_bad_board_restore:
    ld a, 14
    jr test_store_result
test_bad_board_select:
    ld a, 15
    jr test_store_result
test_bad_reveal:
    ld a, 16
    jr test_store_result
test_bad_classic_time:
    ld a, 17
    jr test_store_result
test_bad_timezone_overflow:
    ld a, 18
    jr test_store_result
test_bad_start_ip:
    ld a, 19
    jr test_store_result
test_bad_focus_repeat:
    ld a, 20
    jr test_store_result
test_bad_room_format:
    ld a, 30
    jr test_store_result
test_bad_room_init:
    ld a, 31
    jr test_store_result
test_bad_room_letter:
    ld a, 32
    jr test_store_result
test_bad_room_digit:
    ld a, 33
    jr test_store_result
test_bad_room_partial:
    ld a, 34
    jr test_store_result
test_bad_room_confirm:
    ld a, 35
    jr test_store_result
test_bad_room_create:
    ld a, 36
    jr test_store_result
test_bad_room_fifth:
    ld a, 37
    jr test_store_result
test_bad_room_fifth_notice:
    ld a, 38
    jr test_store_result
test_bad_room_fifth_edit:
    ld a, 39
    jr test_store_result
test_bad_join_direct_endpoint_focus:
    ld a, 40
test_store_result:
    ld (test_result), a
test_done:
    jp test_done

test_result:
    defb 0xff
test_port_overflow:
    defb "65536",0
test_port_max:
    defb "65535",0
test_port_default:
    defb "1883",0
test_timezone_overflow:
    defb "260",0
test_room:
    defb "NC1234",0
test_created_room:
    defb "NCABCD",0
test_ip_max:
    defb "255.255.255.255",0
test_ip_leading_zeroes:
    defb "001.002.003.004",0
test_ip_256:
    defb "256.0.0.1",0
test_ip_four_digits:
    defb "0000.0.0.1",0
test_ip_short:
    defb "1.2.3",0
test_ip_empty_segment:
    defb "1..2.3",0
test_ip_trailing_dot:
    defb "1.2.3.4.",0

test_copy_ip:
    ld de, _netchesszx_direct_host
test_copy_ip_loop:
    ld a, (hl)
    ld (de), a
    inc hl
    inc de
    or a
    jr nz, test_copy_ip_loop
    ret

test_name_before:
    defb "OLD", 0, 0, 0, 0, 0, 0, 0, 0

_setup_choice:
    defs 7, 0
_setup_focus_choice:
    defs 8, 0
_setup_focus_board_theme:
    defb 0
_setup_defined_mask:
    defw 0
_setup_visible_mask:
    defw 0
_setup_cursor:
    defb 0
_setup_room_editing:
    defb 0
_setup_edit_row:
    defb 0
_setup_port_text:
    defs 8, 0
_setup_timezone_text:
    defs 4, 0
_setup_timezone_value:
    defb 0
_setup_config_dirty:
    defb 0
_setup_game_focus:
    defb 0
_setup_time_focus:
    defb 0
_setup_action_focus:
    defb 0
_setup_edit_was_dirty:
    defb 0
_setup_edit_backup:
    defs 17, 0
_netchesszx_mqtt_code:
    defs 8, 0
_netchesszx_direct_host:
    defs 18, 0
_netchesszx_direct_port:
    defw 1883
_netchesszx_session_role:
    defb 0
_netchesszx_transport:
    defb 1
_netchesszx_local_color:
    defb 0
_netchesszx_host_color:
    defb 0
_netchesszx_host_color_ready:
    defb 1
_netchesszx_notation:
    defb 0
_netchesszx_movement_hints:
    defb 0
_netchesszx_board_theme_index:
    defb 0
_netchesszx_piece_set_index:
    defb 0
_netchesszx_timezone:
    defb 0
_netchesszx_timezone_last:
    defb 0
_netchesszx_review_flags:
    defb 0
_netchesszx_review_every_x:
    defb 0
_netchesszx_cpu_level:
_netchesszx_audio_mute:
    defb 0
_setup_restart_requested:
    defb 0

_netchesszx_session_send_ack_text:
    ret

; shrink_kernels.asm aliases ACK, DRAW and TAKEBACK to tails of these.
_NETCHESS_PROTO_CANCEL_DRAW:
    defm "CANCEL DRAW"
    defb 0
_NETCHESS_PROTO_CANCEL_TAKEBACK_PREFIX:
    defm "CANCEL TAKEBACK "
    defb 0
_NETCHESS_PROTO_NACK_PREFIX:
    defb "NACK ",0
_line_buf:
    defs 128, 0
_spectrum_net_payload_scratch:
    defs 128, 0

_edit_buf:
    defw 0
_edit_max:
    defb 0
test_last_edit_key:
    defb 0
_spectrum_gui_edit_bind:
    ld (_edit_buf), hl
    ret
_spectrum_gui_edit_key:
    ld a, l
    ld (test_last_edit_key), a
    ret
_spectrum_gui_edit_hide:
    ret
