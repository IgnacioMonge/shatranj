SECTION code_user

; Spectranext Setup MATCH contract (assembled with NETCHESSZX_SPECTRANEXT):
; ENTER/SPACE on an answered LINK cycles MQTT/DIRECT/MATCH and commits in
; place; arrows only move. MATCH stores DIRECT plus the low-RAM flag,
; answers the endpoint rows itself and never focuses them. Without
; matchmaking firmware (LINK_MATCH_OK 0) LINK cycles MQTT and DIRECT only.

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
PUBLIC _setup_config_dirty
PUBLIC _setup_game_focus
PUBLIC _setup_action_focus
PUBLIC _setup_edit_backup
PUBLIC _netchesszx_mqtt_code
PUBLIC _netchesszx_direct_host
PUBLIC _netchesszx_direct_port
PUBLIC _line_buf
PUBLIC _NETCHESS_PROTO_CANCEL_DRAW
PUBLIC _NETCHESS_PROTO_CANCEL_TAKEBACK_PREFIX
PUBLIC _NETCHESS_PROTO_NACK_PREFIX
PUBLIC _spectrum_net_payload_scratch
PUBLIC _netchesszx_session_send_ack_text
PUBLIC _spectrum_gui_edit_bind
PUBLIC _spectrum_gui_edit_key
PUBLIC _spectrum_gui_edit_hide
PUBLIC _edit_buf
PUBLIC _edit_max
PUBLIC _spectrum_next_3d_start_view
PUBLIC _netchesszx_audio_mute
PUBLIC _netchesszx_cpu_level
PUBLIC _setup_restart_requested
PUBLIC _netchesszx_review_flags
PUBLIC _netchesszx_review_every_x

EXTERN _setup_step_ovl_entry
EXTERN _setup_compute_visible_ovl_entry
EXTERN setup_row_step

INCLUDE "asm/app/link_match_layout.inc"

CTX_KEY EQU 0x5fe0
test_visible_out EQU CTX_KEY
CTX_CLEAR EQU 0x5fe3
CTX_FLAGS EQU 0x5fe6
CTX_NOTICE EQU 0x5fe5

KEY_LEFT EQU 0x83
KEY_RIGHT EQU 0x84

test_start:
    ld sp, 0xff00
    ld a, 0xff
    ld (test_result), a
    ld hl, test_port_default
    ld de, _setup_port_text
    ld bc, 5
    ldir
    ld a, 1
    ld (LINK_MATCH_OK), a

    ; ENTER/SPACE on an answered LINK step MQTT -> DIRECT -> MATCH -> MQTT
    ; in screen order and commit each value; the cursor stays on LINK.
    xor a
    ld (LINK_MATCH), a
    ld (LINK_MATCH_CODE), a
    ld a, 1
    ld (_setup_choice + 1), a
    ld (_setup_cursor), a
    ld a, LINK_FOCUS_MQTT
    ld (LINK_FOCUS), a
    ld hl, 0x0003
    ld (_setup_defined_mask), hl
    ld (_setup_visible_mask), hl
    ld a, 13
    call test_step
    ld a, (LINK_FOCUS)
    cp LINK_FOCUS_DIRECT
    jp nz, test_bad_cycle
    ld a, (_setup_choice + 1)
    or a
    jp nz, test_bad_cycle
    ld a, (_setup_cursor)
    dec a
    jp nz, test_bad_cycle
    ld a, 32
    call test_step
    ld a, (LINK_MATCH)
    dec a
    jp nz, test_bad_cycle
    ld a, (_setup_cursor)
    dec a
    jp nz, test_bad_cycle
    ld a, 13
    call test_step
    ld a, (LINK_FOCUS)
    cp LINK_FOCUS_MQTT
    jp nz, test_bad_cycle
    ld a, (LINK_MATCH)
    or a
    jp nz, test_bad_cycle
    ld a, (_setup_choice + 1)
    dec a
    jp nz, test_bad_cycle
    ; LEFT/RIGHT move between GAME and LINK and change no value.
    ld a, KEY_LEFT
    call test_step
    ld a, (_setup_cursor)
    or a
    jp nz, test_bad_cycle
    ld a, KEY_RIGHT
    call test_step
    ld a, (_setup_cursor)
    dec a
    jp nz, test_bad_cycle
    ld a, (LINK_FOCUS)
    cp LINK_FOCUS_MQTT
    jp nz, test_bad_cycle

    ; CREATE, stepping LINK from DIRECT to MATCH: DIRECT plus the flag, both
    ; endpoint rows answered, cursor stays on LINK.
    xor a
    ld (_setup_choice), a
    ld (LINK_MATCH), a
    ld (_setup_choice + 1), a
    ld a, LINK_FOCUS_DIRECT
    call test_select_link_step
    ld a, (LINK_MATCH)
    cp 1
    jp nz, test_bad_create_match
    ld a, (_setup_choice + 1)
    or a
    jp nz, test_bad_create_match
    ld a, (_setup_defined_mask)
    and 0x0e
    cp 0x0e
    jp nz, test_bad_create_match
    ld a, (_setup_cursor)
    cp 1
    jp nz, test_bad_create_match
    ld a, (_setup_room_editing)
    or a
    jp nz, test_bad_create_match

    ; Navigation reaches the CODE row (2) but never PORT (3): TIME up is
    ; CODE, CODE up is LINK.
    ld a, 4
    ld (_setup_cursor), a
    ld hl, 0x0fff
    ld (_setup_visible_mask), hl
    xor a
    call test_nav
    ld a, (_setup_cursor)
    cp 2
    jp nz, test_bad_nav
    xor a
    call test_nav
    ld a, (_setup_cursor)
    cp 1
    jp nz, test_bad_nav

    ; CREATE: ENTER or SPACE on CODE flips OFF/ON, clears any shown code and
    ; redraws the row (its text changes); the cursor stays. An arrow only
    ; moves, and CODE has no partner on its line.
    ld a, 2
    ld (_setup_cursor), a
    xor a
    ld (LINK_MATCH_CODE_ON), a
    ld a, '7'
    ld (LINK_MATCH_CODE), a
    ld a, KEY_RIGHT
    call test_step
    ld a, (LINK_MATCH_CODE_ON)
    or a
    jp nz, test_bad_code
    ld a, (_setup_cursor)
    cp 2
    jp nz, test_bad_code
    ld a, 13
    call test_step
    ld a, (LINK_MATCH_CODE_ON)
    cp 1
    jp nz, test_bad_code
    ld a, (LINK_MATCH_CODE)
    or a
    jp nz, test_bad_code
    ld a, (CTX_FLAGS)
    and 3
    cp 3
    jp nz, test_bad_code
    ld a, (_setup_room_editing)
    or a
    jp nz, test_bad_code
    ld a, (_setup_cursor)
    cp 2
    jp nz, test_bad_code
    ld a, 32
    call test_step
    ld a, (LINK_MATCH_CODE_ON)
    or a
    jp nz, test_bad_code

    ; JOIN: select on CODE edits the low-RAM code with NAME's characters,
    ; four at most; ENTER confirms as typed and steps to TIME.
    ld a, 1
    ld (_setup_choice), a
    ld a, 2
    ld (_setup_cursor), a
    ld a, 'X'
    ld (LINK_MATCH_CODE), a
    xor a
    ld (LINK_MATCH_CODE + 1), a
    ld a, 32
    call test_step
    ld a, (_setup_room_editing)
    cp 1
    jp nz, test_bad_code
    ld a, (_setup_edit_row)
    cp 2
    jp nz, test_bad_code
    ld hl, (_edit_buf)
    ld de, LINK_MATCH_CODE
    or a
    sbc hl, de
    jp nz, test_bad_code
    ld a, (_edit_max)
    cp LINK_MATCH_CODE_MAX
    jp nz, test_bad_code
    ld a, (_setup_edit_backup)
    cp 'X'
    jp nz, test_bad_code
    ld a, 'q'
    call test_step
    ld a, (test_edit_key)
    cp 'Q'
    jp nz, test_bad_code
    ld a, '.'
    call test_step
    ld a, (test_edit_key)
    cp 'Q'
    jp nz, test_bad_code
    ld a, 13
    call test_step
    ld a, (_setup_room_editing)
    or a
    jp nz, test_bad_code
    ld a, (_setup_cursor)
    cp 4
    jp nz, test_bad_code
    xor a
    ld (_setup_choice), a
    ld a, 1
    ld (_setup_cursor), a

    ; JOIN+MATCH needs no IP either: stepping DIRECT -> MATCH answers rows 2-3
    ; and keeps cursor on LINK.
    ld a, 1
    ld (_setup_choice), a
    xor a
    ld (_netchesszx_direct_host), a
    ld (LINK_MATCH), a
    ld (_setup_choice + 1), a
    ld a, LINK_FOCUS_DIRECT
    call test_select_link_step
    ld a, (_setup_cursor)
    cp 1
    jp nz, test_bad_join_match
    ld a, (_setup_defined_mask)
    and 0x0c
    cp 0x0c
    jp nz, test_bad_join_match

    ; A complete JOIN menu shows ACTION in MATCH and in DIRECT, also while
    ; the IP is missing (TIME_CONFIG stops SAVE and START there).
    ld a, 1
    ld (LINK_MATCH), a
    ld bc, 0x03df
    call test_visible
    ld a, h
    and 0x04
    jp z, test_bad_join_action
    xor a
    ld (LINK_MATCH), a
    ld bc, 0x03d3
    call test_visible
    ld a, h
    and 0x04
    jp z, test_bad_join_action

    ; CREATE DIRECT -> MATCH changes only the flag. It must still count as a
    ; change: MATCH answers the endpoint rows itself and requests endpoint
    ; redraw (0xfe); the cursor stays on LINK.
    xor a
    ld (_setup_choice), a
    ld (_setup_choice + 1), a
    ld (_setup_room_editing), a
    ld (LINK_MATCH), a
    ld a, 1
    ld (_setup_cursor), a
    ld hl, 0x0fff
    ld (_setup_defined_mask), hl
    ld (_setup_visible_mask), hl
    ld a, LINK_FOCUS_DIRECT
    ld (LINK_FOCUS), a
    ld a, 32
    call test_step
    ld a, (LINK_MATCH)
    cp 1
    jp nz, test_bad_flag_change
    ld a, (CTX_CLEAR)
    cp 0xfe
    jp nz, test_bad_flag_change
    ld a, (_setup_defined_mask)
    and 0x0c
    cp 0x0c
    jp nz, test_bad_flag_change
    ld a, (_setup_cursor)
    cp 1
    jp nz, test_bad_flag_change

    ; Complete JOIN menu, MQTT -> DIRECT -> MATCH: with no IP, DIRECT leaves
    ; the endpoint unanswered; MATCH answers it without one, a typed joining
    ; code survives both steps and the cursor stays on LINK.
    ld a, 1
    ld (_setup_choice), a
    ld (_setup_choice + 1), a
    ld (_setup_cursor), a
    ld a, '7'
    ld (LINK_MATCH_CODE), a
    xor a
    ld (LINK_MATCH), a
    ld (_netchesszx_direct_host), a
    ld hl, 0x03ff
    ld (_setup_defined_mask), hl
    ld hl, 0x0fff
    ld (_setup_visible_mask), hl
    ld a, LINK_FOCUS_MQTT
    ld (LINK_FOCUS), a
    ld a, 32
    call test_step
    ld a, (_setup_defined_mask)
    and 0x0c
    jp nz, test_bad_complete_match
    ld a, 32
    call test_step
    ld a, (LINK_MATCH)
    cp 1
    jp nz, test_bad_complete_match
    ld a, (_setup_defined_mask)
    and 0x0c
    cp 0x0c
    jp nz, test_bad_complete_match
    ld a, (_setup_cursor)
    cp 1
    jp nz, test_bad_complete_match
    ld a, (LINK_MATCH_CODE)
    cp '7'
    jp nz, test_bad_complete_match

    ; The next step wraps MATCH -> MQTT: it clears the flag and stores MQTT.
    ld a, 32
    call test_step
    ld a, (LINK_MATCH)
    or a
    jp nz, test_bad_mqtt
    ld a, (_setup_choice + 1)
    cp 1
    jp nz, test_bad_mqtt

    ; Firmware without matchmaking: ENTER alternates MQTT and DIRECT, and
    ; LINK's own painter owns the notice.
    xor a
    ld (LINK_MATCH_OK), a
    ld (_setup_room_editing), a
    ld a, 13
    call test_step
    ld a, (LINK_FOCUS)
    cp LINK_FOCUS_DIRECT
    jp nz, test_bad_no_match
    ld a, (_setup_choice + 1)
    or a
    jp nz, test_bad_no_match
    ld a, 13
    call test_step
    ld a, (LINK_FOCUS)
    cp LINK_FOCUS_MQTT
    jp nz, test_bad_no_match
    ld a, (_setup_choice + 1)
    cp 1
    jp nz, test_bad_no_match
    ld a, (CTX_NOTICE)
    or a
    jp nz, test_bad_no_match

    ; Moving onto LINK leaves its warning to the LINK painter; moving off
    ; restores the normal hint.
    xor a
    ld (_setup_cursor), a
    ld a, KEY_RIGHT
    call test_step
    ld a, (_setup_cursor)
    cp 1
    jp nz, test_bad_no_match
    ld a, (CTX_NOTICE)
    or a
    jp nz, test_bad_no_match
    ld a, KEY_LEFT
    call test_step
    ld a, (_setup_cursor)
    or a
    jp nz, test_bad_no_match
    ld a, (CTX_NOTICE)
    cp 1
    jp nz, test_bad_no_match

    ; ENTER on an answered GAME steps CREATE -> JOIN in place: the cursor
    ; stays on GAME and the previous role's code is cleared before redraw.
    ld a, '7'
    ld (LINK_MATCH_CODE), a
    xor a
    ld (_setup_cursor), a
    ld (_setup_choice), a
    ld (_setup_focus_choice), a
    ld hl, 0x03ff
    ld (_setup_defined_mask), hl
    ld a, 13
    call test_step
    ld a, (_setup_cursor)
    or a
    jp nz, test_bad_no_match
    ld a, (_setup_choice)
    cp 1
    jp nz, test_bad_no_match
    ld a, (LINK_MATCH_CODE)
    or a
    jp nz, test_bad_no_match

    xor a
    jr test_store_result

; A = current LINK focus. Complete menu with cursor on LINK, then SELECT.
test_select_link_step:
    ld (LINK_FOCUS), a
    ld hl, 0x0fff
    ld (_setup_defined_mask), hl
    ld (_setup_visible_mask), hl
    ld a, 1
    ld (_setup_cursor), a
    xor a
    ld (_setup_room_editing), a
    ld a, 32
; A = key.
test_step:
    ld (CTX_KEY), a
    jp _setup_step_ovl_entry

; A = 0 up / 1 down, the row walk MENU_CONFIG gives UP and DOWN.
test_nav:
    call setup_row_step
    ld (_setup_cursor), a
    ret

; BC = defined mask. Returns HL = visible mask.
test_visible:
    ld (test_visible_out), bc
    call _setup_compute_visible_ovl_entry
    ld hl, (test_visible_out)
    ret

test_bad_cycle:
    ld a, 1
    jr test_store_result
test_bad_create_match:
    ld a, 2
    jr test_store_result
test_bad_nav:
    ld a, 3
    jr test_store_result
test_bad_join_match:
    ld a, 4
    jr test_store_result
test_bad_join_action:
    ld a, 5
    jr test_store_result
test_bad_flag_change:
    ld a, 6
    jr test_store_result
test_bad_complete_match:
    ld a, 7
    jr test_store_result
test_bad_mqtt:
    ld a, 8
    jr test_store_result
test_bad_no_match:
    ld a, 9
    jr test_store_result
test_bad_code:
    ld a, 10
test_store_result:
    ld (test_result), a
test_done:
    jp test_done

test_result:
    defb 0xff
test_port_default:
    defb "5000", 0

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
_setup_config_dirty:
    defb 0
_setup_game_focus:
    defb 0
_setup_action_focus:
    defb 0
_setup_edit_backup:
    defs 17, 0
_netchesszx_mqtt_code:
    defs 8, 0
_netchesszx_direct_host:
    defs 18, 0
_netchesszx_direct_port:
    defw 5000
_spectrum_next_3d_start_view:       ; VIEW 2D/3D (Spectranext has the ULA 3D board)
    defb 0
_setup_restart_requested:
    defb 0
_netchesszx_cpu_level:
_netchesszx_audio_mute:             ; SOUND ON/OFF
    defb 0
_netchesszx_review_flags:
    defb 0
_netchesszx_review_every_x:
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
    defb "NACK ", 0
_line_buf:
    defs 128, 0
_spectrum_net_payload_scratch:
    defs 128, 0

_edit_buf:
    defw 0
_edit_max:
    defb 0
_spectrum_gui_edit_bind:
    ld (_edit_buf), hl
    ret
_spectrum_gui_edit_key:
    ld a, l
    ld (test_edit_key), a
    ret
test_edit_key:
    defb 0
_spectrum_gui_edit_hide:
    ret
