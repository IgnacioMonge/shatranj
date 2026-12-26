SECTION code_user

PUBLIC test_start
PUBLIC test_done
PUBLIC test_result
PUBLIC _gui_log_add_move_ovl
PUBLIC _gui_log_remove_last_move_ovl
PUBLIC _gui_log_animate_board_ovl
PUBLIC _gui_log_morph_board_ovl
PUBLIC _gui_log_restore_side_panels_ovl
PUBLIC _spectrum_gui_notify
PUBLIC _spectrum_gui_notify_persistent
PUBLIC _notify_internal
PUBLIC clear_right_pixel_band_abs
PUBLIC render_current_log_line
PUBLIC move_ptr
PUBLIC render_skip_clear
PUBLIC _chat_line_count
PUBLIC compute_pixel_base
PUBLIC pixel_down_hl
PUBLIC tmp_scan
PUBLIC piece_scan
PUBLIC _spectrum_audio_cue
PUBLIC _netchesszx_local_color
PUBLIC _setup_restart_requested

EXTERN _gui_log_notify_msg_ovl_entry

test_start:
    ld sp, 0xff00
    ld a, 0xff
    ld (test_result), a
    xor a
    ld (test_id), a
    ld (test_context + 1), a
    ld hl, expected_messages
    ld (expected_ptr), hl

test_message_loop:
    ld a, (test_id)
    cp 68
    jr z, test_kinds
    cp 66                       ; SPECTRUM_GUI_MSG_COUNT
    jr c, test_show_message
    ld a, 4                     ; GAME: CPU
    ld (_setup_restart_requested), a
    ld a, (test_id)
    cp 66
    ld a, 9                     ; SPECTRUM_GUI_MSG_RESET_CONFIRM
    jr z, test_show_message
    ld a, 59                    ; SPECTRUM_GUI_MSG_TYPE_MOVE_CHAT
test_show_message:
    ld (test_context), a
    xor a
    ld (notify_calls), a
    ld hl, test_context
    call _gui_log_notify_msg_ovl_entry
    ld a, l
    cp 1
    jp nz, test_bad_return
    ld a, (notify_calls)
    cp 1
    jp nz, test_bad_call
    ld a, (notify_kind)
    or a
    jp nz, test_bad_kind
    ld hl, (notify_ptr)
    ld de, (expected_ptr)
test_compare_message:
    ld a, (de)
    cp (hl)
    jp nz, test_bad_text
    inc de
    inc hl
    or a
    jr nz, test_compare_message
    ld (expected_ptr), de
    ld hl, test_id
    inc (hl)
    jr test_message_loop

test_kinds:
    ld a, 1
    ld (test_kind), a
test_kind_loop:
    ld (test_context + 1), a
    xor a
    ld (notify_calls), a
    ld hl, test_context
    call _gui_log_notify_msg_ovl_entry
    ld a, l
    cp 1
    jp nz, test_bad_return
    ld a, (notify_calls)
    cp 1
    jp nz, test_bad_call
    ld a, (test_kind)
    ld b, a
    ld a, (notify_kind)
    cp b
    jp nz, test_bad_kind
    ld a, (test_kind)
    inc a
    ld (test_kind), a
    cp 5
    jr c, test_kind_loop

    ld a, 66                    ; first invalid id
    ld (test_context), a
    xor a
    ld (test_context + 1), a
    ld (notify_calls), a
    ld hl, test_context
    call _gui_log_notify_msg_ovl_entry
    ld a, l
    or a
    jp nz, test_bad_invalid
    ld a, (notify_calls)
    or a
    jp nz, test_bad_invalid_call
    xor a
    jr test_store_result

test_bad_return:
    ld a, 1
    jr test_store_result
test_bad_call:
    ld a, 2
    jr test_store_result
test_bad_kind:
    ld a, 3
    jr test_store_result
test_bad_text:
    ld a, 4
    jr test_store_result
test_bad_invalid:
    ld a, 5
    jr test_store_result
test_bad_invalid_call:
    ld a, 6
test_store_result:
    ld (test_result), a
test_done:
    jp test_done

_spectrum_gui_notify:
    ld hl, 2
    add hl, sp
    ld e, (hl)
    inc hl
    ld d, (hl)
    inc hl
    ld a, (hl)
    ex de, hl
    jr notify_record

_spectrum_gui_notify_persistent:
    ld a, 2
    jr notify_record

; GUI_LOG calls notify_internal(text, 0, 1, 250) for SUCCESS (3) and
; notify_internal(text, 1, 0, 250) for ERROR_BRIEF (4).
_notify_internal:
    ld hl, 4
    add hl, sp
    ld a, (hl)                  ; is_error
    inc hl
    cp 2
    jr nc, notify_internal_args
    ld b, a
    xor (hl)                    ; is_success must be the other one
    inc hl
    dec a
    jr nz, notify_internal_args
    ld a, (hl)
    cp 250
    jr nz, notify_internal_args
    ld a, b
    add a, 3
    ld b, a
    ld hl, 2
    add hl, sp
    ld a, (hl)
    inc hl
    ld h, (hl)
    ld l, a
    ld a, b
    jr notify_record
notify_internal_args:
    ld a, 0xee
notify_record:
    ld (notify_ptr), hl
    ld (notify_kind), a
    ld hl, notify_calls
    inc (hl)
    ret

; Keeps the cue (L) under the id being shown; the driver checks which ring.
_spectrum_audio_cue:
    ld a, (test_context)
    ld e, a
    ld d, 0
    ld a, l
    ld hl, test_audio_cues
    add hl, de
    ld (hl), a
    ret

_gui_log_add_move_ovl:
_gui_log_remove_last_move_ovl:
_gui_log_animate_board_ovl:
_gui_log_morph_board_ovl:
_gui_log_restore_side_panels_ovl:
clear_right_pixel_band_abs:
render_current_log_line:
; Resident helpers of the ULA log scroll; this vector never scrolls.
compute_pixel_base:
pixel_down_hl:
    ret

tmp_scan: DEFB 0
move_ptr: DEFW 0
render_skip_clear: DEFB 0
piece_scan: DEFB 0
_chat_line_count: DEFB 0
_netchesszx_local_color: DEFB 0
_setup_restart_requested: DEFB 0
test_audio_cues: DEFS 65

test_context: DEFB 0, 0
test_id: DEFB 0
test_kind: DEFB 0
expected_ptr: DEFW 0
notify_ptr: DEFW 0
notify_kind: DEFB 0
notify_calls: DEFB 0
test_result: DEFB 0xff

expected_messages:
    DEFB "Connecting", 0
    DEFB "Connected", 0
    DEFB "ENTER/SPC=SELECT ARROWS=MOVE", 0
    DEFB "Waiting opponent", 0
    DEFB "READY - PRESS START", 0
    DEFB "Opponent ready - wait", 0
    DEFB "Opponent turn", 0
    DEFB "Game not started", 0
    DEFB "Disconnect? Y/N", 0
    DEFB "REQUEST RESET? y/n", 0
    DEFB "Opponent: Reset? Y/N", 0
    DEFB "S:STATS ACCEPT RESTART? Y/N", 0
    DEFB "RESET rejected", 0
    DEFB "Waiting ACK", 0
    DEFB "GAME STARTED", 0
    DEFB "DRAW rejected", 0
    DEFB "Draw? Y/N", 0
    DEFB "Opponent: Draw? Y/N", 0
    DEFB "Resign? Y/N", 0
    DEFB "Restart game? Y/N", 0
    DEFB "Room conflict", 0
    DEFB "Takeback? Y/N", 0
    DEFB "Opponent: Takeback? Y/N", 0
    DEFB "Takeback requested", 0
    DEFB "Takeback accepted", 0
    DEFB "Takeback rejected", 0
    DEFB "No move to take back", 0
    DEFB "Game saved", 0
    DEFB "Game loaded", 0
    DEFB "Write failed", 0
    DEFB "Load failed", 0
    DEFB "Load unavailable", 0
    DEFB "OPPONENT WANTS LOAD Y/N", 0
    DEFB "Waiting opponent approval", 0
    DEFB "Loading", 0
    DEFB "Load declined", 0
    DEFB "Illegal move", 0
    DEFB "Opponent starts", 0
    DEFB "Starting", 0
    DEFB "BUSY", 0
    DEFB "RTC or UTC -11..+13", 0
    DEFB "Bad IP", 0
    DEFB "Bad port", 0
    DEFB "Invalid MQTT room", 0
    DEFB "CONFIG INVALID", 0
    DEFB "Erase? Y/N", 0
    DEFB "CONFIG I/O ERROR", 0
    DEFB "Resume last game? Y/N", 0
    DEFB "HINTS OFF", 0
    DEFB "HINTS ON", 0
    DEFB "S:STATS  WAITING OPPONENT", 0
    DEFB "ARROWS=MOVE ENTER/SPC=CHANGE", 0
    DEFB "Set load failed", 0
    DEFB "FILE I/O FAILED", 0
    DEFB "Recovery failed", 0
    DEFB "NEWER SAVE VERSION", 0
    DEFB "NOTE LIMIT", 0
    DEFB "NOTE SAVED", 0
    DEFB "NOTE NOT SAVED", 0
    DEFB "Type move/cmd/chat", 0
    DEFB "Waiting host", 0
    DEFB "WAITING RESIGN ACK", 0
    DEFB "Start failed", 0
    DEFB "SOUND OFF", 0
    DEFB "Save note? Y/N", 0
    DEFB "Leave game? Y/N", 0
    DEFB "RESET? y/n", 0
    DEFB "Type move/cmd", 0
