; Place the resident text routines in the main image before MENU_CONFIG
; opens its separately loaded mc_cold section.
SECTION code_home
SECTION code_user

PUBLIC test_start
; MENU_CONFIG's swatch table outside NEXT_BANKING (menu_config_dat_light_attrs).
test_dat_light_attrs EQU 0x6001 + 737
PUBLIC test_done
PUBLIC test_result
PUBLIC _spectrum_info_line
PUBLIC clear_right_panel_rows
PUBLIC clear_right_text_row
PUBLIC _spectrum_info_clear_tail
PUBLIC draw_ikkle_inline
PUBLIC draw_right_hline
PUBLIC game_setup_msg
PUBLIC session_setup_msg
; Next calls its resident headers.
PUBLIC _spectrum_info_show_setup
PUBLIC _spectrum_info_show_game_setup
IFDEF NETCHESSZX_CLASSIC_BOOT
; MENU_CONFIG's cold block: the runner copies the linked section into
; test_mc_cold_image, which both stand-ins below serve.
PUBLIC ovl_dat_read
PUBLIC ovl_bank_copy
PUBLIC ovl_piece_cache_ready
INCLUDE "asm/esxdos/classic_bank_layout.inc"
ENDIF
PUBLIC _setup_focus_choice
PUBLIC _setup_focus_board_theme
PUBLIC _setup_visible_mask
PUBLIC _setup_cursor
PUBLIC _setup_room_editing
PUBLIC _setup_edit_row
PUBLIC _setup_port_text
PUBLIC _setup_timezone_text
PUBLIC _setup_config_dirty
PUBLIC _setup_game_focus
PUBLIC _setup_time_focus
PUBLIC _setup_action_focus
PUBLIC _netchesszx_mqtt_code
PUBLIC _netchesszx_direct_host
PUBLIC _netchesszx_board_theme_index
PUBLIC _last_ip
PUBLIC _spectrum_overlay_context
PUBLIC _setup_choice
PUBLIC _setup_defined_mask
PUBLIC _setup_edit_backup
PUBLIC _netchesszx_review_flags
PUBLIC _netchesszx_review_every_x
PUBLIC _edit_max
; The value roll's resident imports (frame wait, UART pump, 4x6 font).
PUBLIC _spectrum_frame_wait
PUBLIC _spectrum_uart_background_pump
PUBLIC font_scanline
PUBLIC tmp_scan

EXTERN _menu_config_paint_attrs_ovl_entry
EXTERN _netchesszx_audio_mute
EXTERN _menu_config_render_ovl_entry
EXTERN _menu_config_nav_ovl_entry
EXTERN _menu_config_run_ovl_entry
EXTERN _input_edit_setup_line_ovl
EXTERN _spectrum_gui_edit_show

INCLUDE "ui_layout.inc"
INCLUDE "asm/app/player_name_layout.inc"
INCLUDE "asm/app/board3d_caps.inc"
IFDEF NETCHESSZX_ULA_3D
EXTERN _spectrum_next_3d_start_view
ENDIF
IFDEF NETCHESSZX_SPECTRANEXT
PUBLIC _spectrum_gui_notify_persistent
INCLUDE "asm/app/link_match_layout.inc"
ENDIF

; Setup's logical TIME row (ROW_TIME, asm/app/setup_rows_layout.inc).
TEST_ROW_TIME EQU 4

test_start:
    jp test_current_contract

test_current_contract:
    ld sp, 0xff00
    ld a, 0xff
    ld (test_result), a
IFDEF NETCHESSZX_SPECTRANEXT
    ; Matchmaking firmware unless a case says otherwise.
    ld a, 1
    ld (LINK_MATCH_OK), a
ENDIF
IFDEF NETCHESSZX_ULA_3D
    call test_set_under_view_3d
ENDIF
    ; GAME shows one value: its marker is the left half of the value's first
    ; cell (char 5) and the value spans cells 3-6, for every value.
    ld hl, 1
    ld (_setup_visible_mask), hl
    ld (_spectrum_overlay_context), hl
    ld (_setup_defined_mask), hl
    xor a
    ld (_setup_cursor), a
    ld (_setup_choice), a
    ld (_setup_focus_choice), a
    ld a, 0x0a
    ld (0x42d5), a
    call _menu_config_paint_attrs_ovl_entry
    ld de, test_game_create
    call test_game_value
    jp nz, test_bad_game_width

    ld a, 1
    ld (_setup_choice), a
    ld (_setup_focus_choice), a
    call _menu_config_paint_attrs_ovl_entry
    ld de, test_game_join
    call test_game_value
    jp nz, test_bad_game_width

    ld a, 0x30
    ld (_setup_defined_mask + 1), a
    call _menu_config_paint_attrs_ovl_entry
    ld de, test_game_review
    call test_game_value
    jp nz, test_bad_game_width
    ; REVIEW's options: LIST in LINK's slot; AUTO and EVERY (only while AUTO
    ; is on) on the endpoint's line, NOTES and INFO on TIME's. The focused
    ; option (cursor on TIME's row, sub-focus in _setup_action_focus) takes
    ; the focus attribute; the others don't.
    ld hl, 0x05f3
    ld (_setup_visible_mask), hl
    ld a, TEST_ROW_TIME
    ld (_setup_cursor), a
    ld a, 1
    ld (_setup_action_focus), a
    ld a, 0x15                  ; LIST PGN, AUTO ON, NOTES ON, INFO OFF
    ld hl, test_review_on_lines
    call test_review_lines
    jp nz, test_bad_review_options
    ld hl, 0x58fc               ; all of "12 SEC", including the final C
    ld b, 4
    ld c, NETCHESSZX_ATTR_SETUP_FOCUS_SELECTED
    call test_attr_run
    jp nz, test_bad_review_options
    ld a, (0x58f5)              ; AUTO's
    cp NETCHESSZX_ATTR_SETUP_FOCUS_SELECTED
    jp z, test_bad_review_options
    ; AUTO OFF: RENDER leaves EVERY's label and value empty.
    ld a, 3
    ld (_setup_action_focus), a
    ld a, 0x22                  ; LIST SAVED, AUTO OFF, NOTES OFF, INFO ON
    ld hl, test_review_off_lines
    call test_review_lines
    jp nz, test_bad_review_options
    ld hl, 0x591c               ; INFO's value cells
    ld b, 2
    ld c, NETCHESSZX_ATTR_SETUP_FOCUS_SELECTED
    call test_attr_run
    jp nz, test_bad_review_options
    ld hl, test_every_text
    ld de, _setup_edit_backup
    ld bc, test_every_text_end - test_every_text
    ldir
    ld hl, 1
    ld (_setup_visible_mask), hl
    xor a
    ld (_setup_cursor), a
    ld (_setup_action_focus), a
    ld (_netchesszx_review_flags), a
    ld a, 0x30
    ld (_setup_defined_mask + 1), a
    ; A focused candidate (not the committed value) is bright white.
    ld a, 0x20
    ld (_setup_defined_mask + 1), a
    call _menu_config_paint_attrs_ovl_entry
    ld a, (0x58d8)
    cp NETCHESSZX_ATTR_SETUP_FOCUS
    jp nz, test_bad_game_width
    xor a
    ld (_setup_defined_mask + 1), a

    ; ENTER rolls GAME's next value (JOIN after CREATE) into place over six
    ; frames without printing a line; the marker's nibble stays.
    xor a
    ld (_setup_choice), a
    inc a
    ld (_setup_focus_choice), a
    ld a, 13
    ld hl, 0x41d5
    ld de, test_roll_join
    call test_roll
    jp nz, test_bad_roll
    ; SPACE rolls NOTAT (a marker in its own cell) on to COORD.
    ld hl, 0x0041
    ld (_setup_visible_mask), hl
    ld (_setup_defined_mask), hl
    ld a, 6
    ld (_setup_cursor), a
    ld a, 1
    ld (_setup_choice + 3), a
    xor a
    ld (_setup_focus_choice + 3), a
    ld a, 32
    ld hl, 0x49b6
    ld de, test_roll_coord
    call test_roll
    jp nz, test_bad_roll
    xor a
    ld (_setup_cursor), a
    ld (_setup_choice), a
    ld (_setup_choice + 3), a
    ld (_setup_focus_choice), a
    xor a
    ld (_setup_choice), a
    ld (_setup_focus_choice), a

    ld hl, 0x03ff
    ld (_setup_visible_mask), hl
    ld (_spectrum_overlay_context), hl
    ld (_setup_defined_mask), hl
    xor a
    ld (_setup_cursor), a
    ld (_setup_config_dirty), a
    ld a, 1
    ld (render_context + 2), a
    ld de, render_context
    call test_render_setup
    ld a, (setup_calls)
    cp 1
    jp nz, test_bad_current_full
    ld a, (game_setup_calls)
    cp 1
    jp nz, test_bad_current_full
    xor a
    ld (render_context + 2), a
    ld (render_context), a
    ld (render_context + 1), a
    ld (_spectrum_overlay_context), a
    ld (_spectrum_overlay_context + 1), a
    ld a, 0xff
    ld (render_context + 3), a
    xor a
    ld (line_calls), a
    ld de, render_context
    call test_render_ctx
    ld a, (setup_calls)
    cp 1
    jp nz, test_bad_current_incremental
    ld a, (line_calls)
    or a
    jp nz, test_bad_current_incremental

    ; Requesting BOARD alone must not repaint LINK or the GAME SETUP header.
    ld hl, 0x0080
    ld (_spectrum_overlay_context), hl
    xor a
    ld (line_calls), a
    ld (game_setup_calls), a
    ld de, render_context
    call test_render_ctx
    ld a, (line_calls)
    cp 1
    jp nz, test_bad_current_incremental
    ld a, (game_setup_calls)
    or a
    jp nz, test_bad_current_incremental

    ; Changing seat before completion (clear from row 2) clears the
    ; endpoint row, not GAME's line, which also holds LINK's label; a new
    ; LINK (clear from row 1) keeps that line too.
    ld hl, 3
    ld (_setup_visible_mask), hl
    ld hl, 0xfffc
    ld (_spectrum_overlay_context), hl
    ld a, 2
    call test_clear_keeps_game_line
    jp nz, test_bad_current_incremental
    ld a, 1
    call test_clear_keeps_game_line
    jp nz, test_bad_current_incremental

    ; GAME entering REVIEW (CLEAR_REVIEW): NAME clears; GAME's line
    ; reprints with LIST for LINK, the endpoint's and TIME's lines with
    ; REVIEW's options (AUTO/EVERY, NOTES/INFO), NOTAT/COLOR and VIEW/SOUND
    ; reprint (toggling SOUND read-only OFF), SET's without HINT. BOARD,
    ; shown before and after, is neither cleared nor reprinted, and neither
    ; header is drawn again.
    ld hl, 0x05f3
    ld (_setup_visible_mask), hl
    ld a, 0x10                  ; REVIEW chosen
    ld (_setup_defined_mask + 1), a
    ld hl, 0x0e0d              ; GAME | (complete visible XOR REVIEW)
    ld de, test_review_poison_in
    call test_review_render
    jp nz, test_bad_review_render
    ld a, (line_calls)
    cp 6
    jp nz, test_bad_review_render
    ld a, (0x48b3)
    cp 0xa5
    jp nz, test_bad_review_render
    ld a, (0x48f3)
    cp 0xa5
    jp nz, test_bad_review_render
    ld hl, (last_line_ptr)
    ld a, (hl)
    cp NETCHESSZX_SETUP_SCREEN_ROW_SET
    jp nz, test_bad_review_render
    ld de, 1 + 17
    add hl, de
    ld a, (hl)
    cp ' '
    jp nz, test_bad_review_render
    ; Leaving REVIEW for an unfinished CREATE (GAME and LINK shown): the
    ; options' lines, GAME SETUP's rows, its header and ACTION clear; GAME's
    ; line gets LINK.
    ld hl, 0x0003
    ld (_setup_visible_mask), hl
    xor a
    ld (_setup_defined_mask + 1), a
    ld hl, 0x05f1              ; GAME | (REVIEW XOR unfinished visible)
    ld de, test_review_poison_out
    call test_review_render
    jp nz, test_bad_review_render
    ld a, (line_calls)
    dec a
    jp nz, test_bad_review_render
    ld a, (last_line_row)
    cp NETCHESSZX_SETUP_SCREEN_ROW_GAME
    jp nz, test_bad_review_render

    ld hl, 0x03ff
    ld (_setup_visible_mask), hl
    ld (_spectrum_overlay_context), hl
    ld a, 0xff
    ld (render_context + 3), a

    ; JOIN+MQTT renders NC#### while the editor cursor starts at the broker
    ; letter, after N.
    ld hl, test_room
    ld de, _netchesszx_mqtt_code
    ld bc, 7
    ldir
    ld a, 1
    ld (_setup_choice + 1), a
    ld (_setup_room_editing), a
    ld a, 2
    ld (_setup_edit_row), a
    ld a, 4
    ld (render_context), a
    ld de, render_context
    call test_render_setup
    ld hl, (last_line_ptr)
    ld de, 7
    add hl, de
    ld de, test_room
    ld b, 6
test_current_room_text:
    ld a, (de)
    cp (hl)
    jp nz, test_bad_current_room
    inc de
    inc hl
    djnz test_current_room_text
    ld a, (last_edit_col)
    cp 44
    jp nz, test_bad_current_room

    ; A masked attribute repaint touches BOARD but leaves GAME unchanged.
    ld a, 0xa5
    ld (0x58d5), a
    ld (0x59f5), a
    ld a, 0x80
    ld (0x5fe1), a
    xor a
    ld (0x5fe2), a
    ld a, 7
    ld (_setup_cursor), a
    call _menu_config_paint_attrs_ovl_entry
    ld a, (0x58d5)
    cp 0xa5
    jp nz, test_bad_current_mask
    ld a, (0x59f5)
    cp 0xa5
    jp z, test_bad_current_mask

    ; GAME gets the 4x8 chevron marker before its one value, wherever the
    ; value is; vertical focus clears it on the old row.
    xor a
    ld (_setup_cursor), a
    ld (_setup_focus_choice), a
    ld a, 1
    ld (0x5fe1), a
    call _menu_config_paint_attrs_ovl_entry
    ld hl, 0x41d5
    call test_marker_left_on
    ld hl, 0x41d9
    call test_marker_left_off

    ld a, 1
    ld (_setup_focus_choice), a
    call _menu_config_paint_attrs_ovl_entry
    ld hl, 0x41d5
    call test_marker_left_on
    ld hl, 0x41d9
    call test_marker_left_off

    ; LINK, on GAME's line, puts its marker in the left half of its value's
    ; first cell (char 19), not in the label's last cell as GAME SETUP's
    ; rows do.
    ld a, 1
    ld (_setup_cursor), a
    ld (_setup_focus_choice + 1), a
    ld a, 3
    ld (0x5fe1), a
    call _menu_config_paint_attrs_ovl_entry
    ld hl, 0x41d5
    call test_marker_left_off
    ld hl, 0x41d9
    call test_marker_left_off
    ld hl, 0x41dc
    call test_marker_left_on
    ld hl, 0x41db
    call test_marker_right_off

    ; GAME SETUP's left options start on an even half-column. Their marker
    ; occupies the right nibble: bit 1 is the line and bit 0 is the
    ; one-pixel gap: NOTAT's at char 6, COLOR's, right of it, at char 20;
    ; NOTAT's goes when COLOR takes the focus.
    ld a, 6
    ld (_setup_cursor), a
    xor a
    ld (_setup_focus_choice + 3), a
    ld a, 0x40
    ld (0x5fe1), a
    call _menu_config_paint_attrs_ovl_entry
    ld hl, 0x49b5
    call test_marker_right_on
    ld a, 5
    ld (_setup_cursor), a
    xor a
    ld (_setup_focus_choice + 2), a
    ld a, 0x20
    ld (0x5fe1), a
    call _menu_config_paint_attrs_ovl_entry
    ld hl, 0x49bc
    call test_marker_right_on
    ld hl, 0x49b5
    call test_marker_right_off

    xor a
    ld (0x5fe1), a

    ; BOARD keeps each chip's theme colour. Focus is BRIGHT plus the shared
    ; chevron marker and the 4-pixel bar on scanline 7.
    ld hl, test_dat_light_attrs
    ld (hl), 0x38
    inc hl
    ld (hl), 0x31
    inc hl
    ld (hl), 0x3a
    inc hl
    ld (hl), 0x29
    inc hl
    ld (hl), 0x62
    ld hl, 0x03ff
    ld (_setup_visible_mask), hl
    ld (_setup_defined_mask), hl
    ld a, 7
    ld (_setup_cursor), a
    ld a, 0x80
    ld (0x5fe1), a
    xor a
    ld (0x5fe2), a
    ld (_setup_focus_board_theme), a
    call _menu_config_paint_attrs_ovl_entry
    ld a, (0x59f6)
    cp 0x78
    jp nz, test_bad_board_focus
    ld a, (0x4ff6)
    cp 0xf0
    jp nz, test_bad_board_focus
    ld a, (0x59f8)
    cp 0x31
    jp nz, test_bad_board_focus
    ld a, (0x4ff8)
    or a
    jp nz, test_bad_board_focus
    ld hl, 0x49f5
    call test_marker_right_on
    ld hl, 0x49f7
    call test_marker_right_off
    ld a, 1
    ld (_setup_focus_board_theme), a
    call _menu_config_paint_attrs_ovl_entry
    ld a, (0x59f8)
    cp 0x71
    jp nz, test_bad_board_focus
    ld a, (0x4ff6)
    or a
    jp nz, test_bad_board_focus
    ld a, (0x4ff8)
    cp 0xf0
    jp nz, test_bad_board_focus
    ld hl, 0x49f5
    call test_marker_right_off
    ld hl, 0x49f7
    call test_marker_right_on
    ld a, 2
    ld (_setup_focus_board_theme), a
    call _menu_config_paint_attrs_ovl_entry
    ld a, (0x59f8)
    cp 0x31
    jp nz, test_bad_board_focus
    ld a, (0x59fa)
    cp 0x7a
    jp nz, test_bad_board_focus
    ld a, (0x4ffa)
    cp 0xf0
    jp nz, test_bad_board_focus
    ld a, (0x4ff8)
    or a
    jp nz, test_bad_board_focus
    ld hl, 0x49f7
    call test_marker_right_off
    ld hl, 0x49f9
    call test_marker_right_on
    ld a, 4
    ld (_setup_focus_board_theme), a
    call _menu_config_paint_attrs_ovl_entry
    ld a, (0x59f6)
    cp 0x38
    jp nz, test_bad_board_focus
    ld a, (0x59fe)
    cp 0x62
    jp nz, test_bad_board_focus
    ld a, (0x4ffe)
    cp 0xf0
    jp nz, test_bad_board_focus
    ld a, (0x59ff)
    cp 0x07
    jp nz, test_bad_board_focus
    ld a, (0x4fff)
    or a
    jp nz, test_bad_board_focus
    ld hl, 0x49f9
    call test_marker_right_off
    ld hl, 0x49fd
    call test_marker_right_on
    xor a
    ld (0x5fe1), a
    ld (0x5fe2), a

    ; Worst-case DIRECT edit line. The host is deliberately longer than
    ; the 15-character render clamp, so the clamp is what truncates it;
    ; with a five-digit port that fills setup_edit_line_buf to its
    ; final byte and leaves zero margin. The
    ; Python runner reads both addresses from the map and compares the
    ; whole rendered line.
    xor a
    ld (line_calls), a
    ld (_setup_choice), a
    ld (_setup_choice + 1), a
    ld (_setup_room_editing), a
    ld (edit_line_row), a
    ld hl, test_long_ip
    ld de, _last_ip
    ld bc, 18
    ldir
    ld hl, test_long_port
    ld de, _setup_port_text
    ld bc, 6
    ldir
    ld de, edit_line_row
    call _input_edit_setup_line_ovl
    ld a, (line_calls)
    cp 1
    jp nz, test_bad_edit_line_worst

    ; DIRECT: 15-char IP uses attrs 21-28. ':' shares PORT[0]'s cell at 29
    ; and inherits PORT colour. Five port digits occupy 29-31 on-screen.
    ld hl, 0x03ff
    ld (_setup_visible_mask), hl
    ld (_setup_defined_mask), hl
    xor a
    ld (_last_ip + 15), a
    ld (_setup_choice), a
    ld (_setup_choice + 1), a
    ld (_setup_room_editing), a
    ld a, 2
    ld (_setup_cursor), a
    ld hl, 0x41fd
    ld de, test_colon_plain_pixels
    call test_copy_six_scanlines
    ld hl, 0x58f5
    ld b, 11
    ld a, 0xa5
test_poison_direct_attrs:
    ld (hl), a
    inc hl
    djnz test_poison_direct_attrs
    call _menu_config_paint_attrs_ovl_entry
    ld hl, 0x58f5
    ld b, 8
test_direct_ip_focus_attrs:
    ld a, (hl)
    cp 0x46
    jp nz, test_bad_direct_ip_focus_attr
    inc hl
    djnz test_direct_ip_focus_attrs
    ld a, (0x58fd)
    cp 0x05
    jp nz, test_bad_direct_colon_attr
    ld hl, 0x41fd
    call test_colon_plain
    ld a, 3
    ld (_setup_cursor), a
    call _menu_config_paint_attrs_ovl_entry
    ld a, (0x58fc)
    cp 0x05
    jp nz, test_bad_direct_ip_idle_attr
    ld hl, 0x58fd
    ld b, 3
test_direct_port_focus_attrs:
    ld a, (hl)
    cp 0x46
    jp nz, test_bad_direct_port_focus_attr
    inc hl
    djnz test_direct_port_focus_attrs
    ld hl, 0x41fd
    call test_colon_marked
    ld a, 2
    ld (_setup_cursor), a
    call _menu_config_paint_attrs_ovl_entry
    ld hl, 0x41fd
    call test_colon_plain

    ld a, 1
    ld (_setup_room_editing), a
    ld a, 2
    ld (_setup_edit_row), a
    ld (edit_line_row), a
    ld a, 15
    ld (_edit_max), a
    ld de, edit_line_row
    call _input_edit_setup_line_ovl
    ld a, (last_edit_col)
    cp 43
    jp nz, test_bad_direct_edit_col
    ld a, 3
    ld (_setup_edit_row), a
    ld (edit_line_row), a
    ld a, 5
    ld (_edit_max), a
    ld de, edit_line_row
    call _input_edit_setup_line_ovl
    ld a, (last_edit_col)
    cp 59
    jp nz, test_bad_direct_edit_col
    xor a
    ld (_setup_room_editing), a

    ; Completed CREATE: CONNECTION changes must not touch GAME SETUP.
    xor a
    ld (line_calls), a
    ld (game_setup_calls), a
    xor a
    ld (0x48b2), a
    ld (0x48b3), a
    ld (0x48b4), a
    ld a, 0xa5
    ld (0x48d2), a
    ld (0x59f5), a
    ld hl, 0x03ff
    ld (_setup_visible_mask), hl
    ld hl, 0x0004
    ld (_spectrum_overlay_context), hl
    xor a
    ld (render_context + 2), a
    ld a, 0xfe
    ld (render_context + 3), a
    ld de, render_context
    call test_render_setup
    ld a, (game_setup_calls)
    or a
    jp nz, test_bad_endpoint_idle
    ld a, (line_calls)
    cp 2
    jp nz, test_bad_endpoint_idle
    ld a, (0x48b2)
    or a
    jp nz, test_bad_endpoint_idle
    ld a, (0x48d2)
    cp 0xa5
    jp nz, test_bad_endpoint_idle
    ld a, (0x59f5)
    cp 0xa5
    jp nz, test_bad_endpoint_idle

    ; An endpoint step whose CTX lacks COLOR's bit (COLOR's visibility did
    ; not change) neither clears nor redraws NOTAT's line and below.
    xor a
    ld (line_calls), a
    ld (game_setup_calls), a
    ld hl, 0x07df
    ld (_setup_visible_mask), hl
    ld de, render_context
    call test_render_setup
    ld a, (game_setup_calls)
    or a
    jp nz, test_bad_hidden_color
    ld a, (0x48b2)
    or a
    jp nz, test_bad_hidden_color
    ld a, (0x48d2)
    cp 0xa5
    jp nz, test_bad_hidden_color
    ld a, (0x59f5)
    cp 0xa5
    jp nz, test_bad_hidden_color

    ; JOIN -> CREATE restores COLOR beside NOTAT without redrawing the GAME
    ; SETUP header: NOTAT's line reprints, and VIEW's, on NOTAT's bit.
    xor a
    ld (line_calls), a
    ld (game_setup_calls), a
    ld hl, 0x03ff
    ld (_setup_visible_mask), hl
    ld hl, 0x0024
    ld (_spectrum_overlay_context), hl
    ld de, render_context
    call test_render_setup
    ld a, (game_setup_calls)
    or a
    jp nz, test_bad_endpoint_color
    ld a, (line_calls)
    cp 4
    jp nz, test_bad_endpoint_color
    ld a, (0x48d2)
    cp 0xa5
    jp nz, test_bad_endpoint_color
    ld a, (0x59f5)
    cp 0xa5
    jp nz, test_bad_endpoint_color

    ; NAME: "NAME  <name>" on its own screen row, cursor after the label.
    ld hl, test_player_name
    ld de, PLAYER_NAME
    ld bc, 8
    ldir
    xor a
    ld (line_calls), a
    ld (_setup_room_editing), a
    ld a, 5
    ld (_setup_cursor), a
    ld a, 11
    ld (edit_line_row), a
    ld de, edit_line_row
    call _input_edit_setup_line_ovl
    ld a, (line_calls)
    cp 1
    jp nz, test_bad_name_line
    ld a, (last_line_row)
    cp NETCHESSZX_SETUP_SCREEN_ROW_NAME
    jp nz, test_bad_name_line
    ld hl, (last_line_ptr)
    inc hl
    ld de, test_name_line
    ld b, 14
test_name_line_cmp:
    ld a, (de)
    cp (hl)
    jp nz, test_bad_name_line
    inc hl
    inc de
    djnz test_name_line_cmp
    ; Focus on NAME puts the marker glyph in the line itself, so a redraw
    ; cannot erase it; editing NAME replaces it with the blinking cursor.
    ld a, 11
    ld (_setup_cursor), a
    ld de, edit_line_row
    call _input_edit_setup_line_ovl
    ld hl, (last_line_ptr)
    ld de, 6
    add hl, de
    ld a, (hl)
    cp NETCHESSZX_SETUP_CURSOR_GLYPH
    jp nz, test_bad_name_line
    inc hl
    ld a, (hl)
    cp 'I'
    jp nz, test_bad_name_line
    ld a, 1
    ld (_setup_room_editing), a
    ld a, 11
    ld (_setup_edit_row), a
    xor a
    ld (last_edit_col), a
    ld de, edit_line_row
    call _input_edit_setup_line_ovl
    ld a, (last_edit_col)
    cp NETCHESSZX_SETUP_NAME_VALUE_COL
    jp nz, test_bad_name_line
    ld hl, (last_line_ptr)
    ld de, 6
    add hl, de
    ld a, (hl)
    cp ' '
    jp nz, test_bad_name_line
    xor a
    ld (_setup_room_editing), a
    ; A full redraw only draws NAME once it is visible.
    ld (line_calls), a
    dec a
    ld (edit_line_row), a
    ld hl, 0x0003
    ld (_setup_visible_mask), hl
    ld de, edit_line_row
    call _input_edit_setup_line_ovl
    ld a, (line_calls)
    or a
    jp nz, test_bad_name_line
    ld hl, 0x0803
    ld (_setup_visible_mask), hl
    ld de, edit_line_row
    call _input_edit_setup_line_ovl
    ld a, (line_calls)
    cp 1
    jp nz, test_bad_name_line

    ; NAME attrs: header on the label, value span sized to the name.
    ld hl, 0x0bff
    ld (_setup_visible_mask), hl
    ld (_setup_defined_mask), hl
    ld a, 11
    ld (_setup_cursor), a
    call test_poison_name_attrs
    call _menu_config_paint_attrs_ovl_entry
    ld hl, NETCHESSZX_SETUP_NAME_LABEL_ATTR
    ld b, 3
    ld c, NETCHESSZX_ATTR_SETUP_HEADER
    call test_attr_run
    jp nz, test_bad_name_attrs
    ld b, 4
    ld c, NETCHESSZX_ATTR_SETUP_FOCUS_SELECTED
    call test_attr_run
    jp nz, test_bad_name_attrs
    ld a, (hl)
    cp 0xa5
    jp nz, test_bad_name_attrs
    ld a, 5
    ld (_setup_cursor), a
    call _menu_config_paint_attrs_ovl_entry
    ld hl, NETCHESSZX_SETUP_NAME_VALUE_ATTR
    ld b, 4
    ld c, NETCHESSZX_ATTR_SETUP_SELECTED
    call test_attr_run
    jp nz, test_bad_name_attrs
    ; Hidden NAME row keeps its cells untouched.
    ld hl, 0x03ff
    ld (_setup_visible_mask), hl
    call test_poison_name_attrs
    call _menu_config_paint_attrs_ovl_entry
    ld hl, NETCHESSZX_SETUP_NAME_LABEL_ATTR
    ld b, 9
    ld c, 0xa5
    call test_attr_run
    jp nz, test_bad_name_attrs

IFDEF NETCHESSZX_SPECTRANEXT
    ; Spectranext MATCH: CREATE's row is the CODE slot (OFF, then ON),
    ; JOIN's the typed code (empty here); neither draws a cursor while not
    ; editing.
    ld a, 1
    ld (LINK_MATCH), a
    xor a
    ld (LINK_MATCH_CODE), a
    ld (LINK_MATCH_CODE_ON), a
    xor a
    ld (_setup_choice), a
    ld (_setup_choice + 1), a
    ld (_setup_room_editing), a
    ld (last_edit_col), a
    ld a, 2
    ld (edit_line_row), a
    ld de, edit_line_row
    call _input_edit_setup_line_ovl
    ld a, (last_edit_col)
    or a
    jp nz, test_bad_match_line
    ld a, (last_line_row)
    cp NETCHESSZX_SETUP_SCREEN_ROW_ENDPOINT
    jp nz, test_bad_match_line
    ld hl, (last_line_ptr)
    inc hl
    ld de, test_lobby_line
test_match_line_text:
    ld a, (de)
    cp (hl)
    jp nz, test_bad_match_line
    inc de
    inc hl
    or a
    jr nz, test_match_line_text
    ld a, 1
    ld (LINK_MATCH_CODE_ON), a
    ; ON without a code yet: the resident's wait dots (context byte 1).
    ld a, 2
    ld (edit_line_dots), a
    ld de, edit_line_row
    call _input_edit_setup_line_ovl
    ld hl, (last_line_ptr)
    inc hl
    ld de, test_lobby_wait_line
test_match_wait_text:
    ld a, (de)
    cp (hl)
    jp nz, test_bad_match_line
    inc de
    inc hl
    or a
    jr nz, test_match_wait_text
    xor a
    ld (edit_line_dots), a
    ld hl, test_lobby_code
    ld de, LINK_MATCH_CODE
    ld bc, 5
    ldir
    ld a, 8
    ld (0x5fe2), a
    ld de, edit_line_row
    call _input_edit_setup_line_ovl
    ld a, (0x5fe2)
    or a
    jp nz, test_bad_match_line
    ld hl, (last_line_ptr)
    inc hl
    ld de, test_lobby_on_line
test_match_on_text:
    ld a, (de)
    cp (hl)
    jp nz, test_bad_match_line
    inc de
    inc hl
    or a
    jr nz, test_match_on_text
    xor a
    ld (LINK_MATCH_CODE_ON), a
    ld (LINK_MATCH_CODE), a
    ; JOIN picks the host in the application list.
    ld a, 1
    ld (_setup_choice), a
    ld de, edit_line_row
    call _input_edit_setup_line_ovl
    ld hl, (last_line_ptr)
    inc hl
    ld de, test_match_line
test_match_join_text:
    ld a, (de)
    cp (hl)
    jp nz, test_bad_match_line
    inc de
    inc hl
    or a
    jr nz, test_match_join_text
    xor a
    ld (_setup_choice), a

    ; LINK shows one value in cells 10-13 of GAME's line: MATCH, selected
    ; and focused. CREATE's CODE row lights its slot (selected, unfocused),
    ; paints the code cells plain, touches nothing past them and keeps
    ; PORT's ':' marker off.
    ld hl, 0x03ff
    ld (_setup_visible_mask), hl
    ld (_setup_defined_mask), hl
    ld a, 1
    ld (_setup_cursor), a
    ld a, LINK_FOCUS_MATCH
    ld (LINK_FOCUS), a
    xor a
    ld (0x5fe1), a
    ld (0x5fe2), a
    ld a, 0x5a
    ld (NETCHESSZX_SETUP_PORT_MARKER_TOP), a
    ld hl, 0x58d2
    ld b, 14
    call test_poison_attrs
    ld hl, 0x58f2
    ld b, 14
    call test_poison_attrs
    call _menu_config_paint_attrs_ovl_entry
    call test_game_link_attrs
    jp nz, test_bad_match_link_attrs
    ld hl, 0x58f5
    ld b, 3
    ld c, 0x05
    call test_attr_run
    jp nz, test_bad_match_endpoint_attrs
    ; The lobby code cells share the read-only cyan.
    ld b, 3
    ld c, 0x05
    call test_attr_run
    jp nz, test_bad_match_endpoint_attrs
    ld b, 5
    ld c, 0xa5
    call test_attr_run
    jp nz, test_bad_match_endpoint_attrs
    ld a, (NETCHESSZX_SETUP_PORT_MARKER_TOP)
    cp 0x5a
    jp nz, test_bad_match_endpoint_attrs

    ; Off LINK the committed value is cyan: MATCH, then DIRECT.
    ld a, 4
    ld (_setup_cursor), a
    call _menu_config_paint_attrs_ovl_entry
    ld hl, 0x58dc
    ld b, 4
    ld c, 0x05
    call test_attr_run
    jp nz, test_bad_match_link_attrs
    ld hl, test_link_match_line
    call test_link_line
    jp nz, test_bad_match_link_attrs
    xor a
    ld (LINK_MATCH), a
    call _menu_config_paint_attrs_ovl_entry
    ld hl, 0x58dc
    ld b, 4
    ld c, 0x05
    call test_attr_run
    jp nz, test_bad_match_link_attrs
    ld hl, test_link_direct_line
    call test_link_line
    jp nz, test_bad_match_link_attrs

    ; Firmware without matchmaking: the focused DIRECT is committed (yellow)
    ; and fills the line's last four cells.
    xor a
    ld (LINK_MATCH_OK), a
    inc a
    ld (_setup_cursor), a
    ld a, LINK_FOCUS_DIRECT
    ld (LINK_FOCUS), a
    ld hl, 0x58d2
    ld b, 14
    call test_poison_attrs
    call _menu_config_paint_attrs_ovl_entry
    call test_game_link_attrs
    jp nz, test_bad_no_match_link
    ld hl, test_link_direct_line
    call test_link_line
    jp nz, test_bad_no_match_link
    ; With matchmaking firmware the focused MATCH shows.
    ld a, 1
    ld (LINK_MATCH_OK), a
    ld a, LINK_FOCUS_MATCH
    ld (LINK_FOCUS), a
    ld hl, test_link_match_line
    call test_link_line
    jp nz, test_bad_no_match_link
    call test_link_notice_contract
ENDIF

IFDEF NETCHESSZX_BOARD_3D
    ; UP/DOWN walk NOTAT, COLOR beside it, then VIEW and SOUND below,
    ; under GAME: REVIEW (COLOR shown, HINTS hidden), in a game and in JOIN,
    ; where COLOR hides and NOTAT's line holds NOTAT alone.
    ld hl, 0x05f3
    ld (_setup_visible_mask), hl
    ld hl, 0x1fff
    ld (_setup_defined_mask), hl
    ld hl, test_review_nav
    call test_nav_table
    ld hl, 0x07ff
    ld (_setup_visible_mask), hl
    ld hl, 0x0fff
    ld (_setup_defined_mask), hl
    ld hl, test_game_nav
    call test_nav_table
    ld hl, 0x0bdf
    ld (_setup_visible_mask), hl
    ld hl, test_join_nav
    call test_nav_table
ENDIF

    ; REVIEW's options take UP/DOWN in reading order on TIME's row: AUTO,
    ; EVERY (only while AUTO is on), NOTES, INFO; past either end the cursor
    ; leaves the row.
    ld hl, 0x05f3
    ld (_setup_visible_mask), hl
    ld hl, 0x1fff
    ld (_setup_defined_mask), hl
    ld hl, test_block_nav
    call test_block_table
    jp nz, test_bad_block_nav
    xor a
    ld (_netchesszx_review_flags), a

    ; NOTAT opens COLOR's line and VIEW SOUND's, below: label, marker
    ; placeholder and value; COLOR and SOUND take the same columns at
    ; LINK's char 14 (netchesszx_audio_mute = 1: OFF).
    ld hl, 0x0061
    ld (_setup_visible_mask), hl
    ld hl, 0x0fff
    ld (_setup_defined_mask), hl
    xor a
    ld (_setup_cursor), a
    ld (_setup_choice), a
    ld (_setup_choice + 2), a
    ld (_setup_choice + 3), a
    ld (0x5fe0), a
    ld (0x5fe1), a
    ld (0x5fe2), a
IFDEF NETCHESSZX_ULA_3D
    ld (_spectrum_next_3d_start_view), a
ENDIF
    inc a
    ld (_netchesszx_audio_mute), a
    call test_poison_pair_logs
    call _menu_config_paint_attrs_ovl_entry
    ld de, test_notat_color_line
    call test_pair_lines
    jp nz, test_bad_audio_line
    ; JOIN hides COLOR: NOTAT keeps its line alone, VIEW and SOUND theirs.
    ld hl, 0x0041
    ld (_setup_visible_mask), hl
    call test_poison_pair_logs
    call _menu_config_paint_attrs_ovl_entry
    ld de, test_notat_line
    call test_pair_lines
    jp nz, test_bad_audio_line
    ; Under GAME: REVIEW, SOUND renders read-only OFF (magenta label, cyan
    ; value) without mutating _netchesszx_audio_mute, and returns to ON when
    ; REVIEW is cleared.
    xor a
    ld (_netchesszx_audio_mute), a
    ld hl, 0x05f3
    ld (_setup_visible_mask), hl
    ld hl, 0x1fff
    ld (_setup_defined_mask), hl
    ld hl, 0x59d9
    ld b, 6
    ld a, 0xa5
test_poison_review_sound:
    ld (hl), a
    inc hl
    djnz test_poison_review_sound
    call test_poison_pair_logs
    call _menu_config_paint_attrs_ovl_entry
    ld de, test_notat_color_line
    call test_pair_lines
    jp nz, test_bad_audio_line
    ld a, (_netchesszx_audio_mute)
    or a
    jp nz, test_bad_audio_line
    ld hl, 0x59d9
    ld b, 4
    ld c, NETCHESSZX_ATTR_SETUP_HEADER
    call test_attr_run
    jp nz, test_bad_audio_line
    ld b, 2
    ld c, NETCHESSZX_ATTR_SETUP_SELECTED
    call test_attr_run
    jp nz, test_bad_audio_line
    ld hl, 0x0fff
    ld (_setup_defined_mask), hl
    call test_poison_pair_logs
    call _menu_config_paint_attrs_ovl_entry
    ld de, test_view_sound_on_line
    ld hl, line_log + 128
    call test_line_cmp
    jp nz, test_bad_audio_line
    ld a, 1
    ld (_netchesszx_audio_mute), a

    ; A finished CREATE turned JOIN (ENDPOINT render, CTX with COLOR's bit):
    ; COLOR's line clears, pixels and attributes, and NOTAT's half and the
    ; VIEW/SOUND line reprint; GAME SETUP's header stays.
    ld a, 1
    ld (_setup_choice), a
    ld hl, 0x0bdf
    ld a, 1
    call test_endpoint_color
    jp nz, test_bad_join_endpoint
    ld a, (0x48bb)
    or a
    jp nz, test_bad_join_endpoint
    ld a, (0x59bd)
    cp NETCHESSZX_ATTR_TEXT
    jp nz, test_bad_join_endpoint
    ld de, test_notat_line
    call test_pair_lines
    jp nz, test_bad_join_endpoint
    ; Back to CREATE: COLOR's half comes back beside NOTAT, nothing clears.
    xor a
    ld (_setup_choice), a
    ld hl, 0x0bff
    inc a
    call test_endpoint_color
    jp nz, test_bad_create_endpoint
    ld a, (0x48bb)
    cp 0xa5
    jp nz, test_bad_create_endpoint
    ld de, test_notat_color_line
    call test_pair_lines
    jp nz, test_bad_create_endpoint
    ; A JOIN endpoint change that leaves COLOR hidden touches neither line.
    ld a, 1
    ld (_setup_choice), a
    ld hl, 0x0bdf
    xor a
    call test_endpoint_color
    jp nz, test_bad_join_endpoint
    ld a, (0x48bb)
    cp 0xa5
    jp nz, test_bad_join_endpoint
    ld a, (line_log + 96)
    inc a
    jp nz, test_bad_join_endpoint
    ld a, (line_log + 128)
    inc a
    jp nz, test_bad_join_endpoint

    ; GAME leaving REVIEW for a finished JOIN: COLOR's line clears and
    ; NOTAT's half reprints, as do VIEW and SOUND below.
    ld hl, 0x0bdf
    ld (_setup_visible_mask), hl
    ld hl, 0x0fff
    ld (_setup_defined_mask), hl
    call test_poison_pair_logs
    ld a, 0xa5
    ld (0x48bb), a
    ld hl, 0x0e2d              ; GAME | (REVIEW XOR finished JOIN)
    ld (_spectrum_overlay_context), hl
    ld hl, 0xfd00
    ld (_spectrum_overlay_context + 2), hl
    ld de, _spectrum_overlay_context
    call _menu_config_render_ovl_entry
    ld a, (0x48bb)
    or a
    jp nz, test_bad_join_review
    ld de, test_notat_line
    call test_pair_lines
    jp nz, test_bad_join_review
    xor a
    ld (_setup_choice), a
    ld (_netchesszx_audio_mute), a
    ld a, 0xff
    ld (render_context + 3), a

IFDEF NETCHESSZX_CLASSIC_BOOT
    call test_cold_block
ENDIF

    ; Leave the worst-case DIRECT line in the shared buffer for the runner.
    ld a, 2
    ld (edit_line_row), a
    ld de, edit_line_row
    call _input_edit_setup_line_ovl

    xor a
    jp test_store_result

IFDEF NETCHESSZX_BOARD_3D
; HL = rows of (cursor, key, cursor after), ended by 0.
test_nav_table:
    ld a, (hl)
    or a
    ret z
    ld (_setup_cursor), a
    inc hl
    ld a, (hl)
    ld (0x5fe0), a
    inc hl
    push hl
    ld de, 0x5fe0
    call _menu_config_nav_ovl_entry
    pop hl
    ld a, (_setup_cursor)
    cp (hl)
    jp nz, test_bad_review_nav
    inc hl
    ld a, (test_nav_case)
    add a, 16
    ld (test_nav_case), a
    jr test_nav_table
test_review_nav:
    DEFB 6, 0x82, 5
    DEFB 5, 0x82, 14
    DEFB 14, 0x82, 7
    DEFB 7, 0x81, 14
    DEFB 14, 0x81, 5
    DEFB 5, 0x81, 6
    DEFB 8, 0x82, 10
    DEFB 10, 0x81, 8
    DEFB 0
test_game_nav:
    DEFB 6, 0x82, 5
    DEFB 7, 0x81, 15
    DEFB 8, 0x82, 9
    DEFB 9, 0x82, 10
    DEFB 10, 0x81, 9
    DEFB 0
test_join_nav:
    DEFB 11, 0x82, 6
    DEFB 6, 0x82, 14
    DEFB 14, 0x81, 6
    DEFB 6, 0x81, 11
    DEFB 0
; Result 128 + 16 * case + the cursor reached.
test_bad_review_nav:
    ld b, a
    ld a, (test_nav_case)
    add a, b
    add a, 128
    jp test_store_result
test_nav_case: DEFB 0
ENDIF

test_poison_name_attrs:
    ld hl, NETCHESSZX_SETUP_NAME_LABEL_ATTR
    ld b, 9
    ld a, 0xa5
test_poison_name_loop:
    ld (hl), a
    inc hl
    djnz test_poison_name_loop
    ret

IFDEF NETCHESSZX_SPECTRANEXT
; HL = first cell, B = count.
test_poison_attrs:
    ld (hl), 0xa5
    inc hl
    djnz test_poison_attrs
    ret

test_bad_match_line:         ld a, 41
    jp test_store_result
test_bad_match_link_attrs:   ld a, 42
    jp test_store_result
test_bad_match_endpoint_attrs: ld a, 43
    jp test_store_result
test_bad_no_match_link:      ld a, 44
    jp test_store_result

; HL = expected GAME line text after its row byte. Z when a LINK-only dirty
; render draws exactly that line: LINK shares it, so GAME repaints too.
test_link_line:
    push hl
    ld hl, test_link_ctx
    call test_render_rows
    pop de
    ld a, NETCHESSZX_SETUP_SCREEN_ROW_GAME
    jp test_last_line

; Z when GAME's line (from 0x58d2) holds GAME's label, its committed CREATE
; (cyan, unfocused), LINK's label and LINK's focused committed value.
test_game_link_attrs:
    ld hl, 0x58d2
    ld bc, 0x0300 | NETCHESSZX_ATTR_SETUP_HEADER
    call test_attr_run
    ret nz
    ld bc, 0x0400 | NETCHESSZX_ATTR_SETUP_SELECTED
    call test_attr_run
    ret nz
    ld bc, 0x0300 | NETCHESSZX_ATTR_SETUP_HEADER
    call test_attr_run
    ret nz
    ld bc, 0x0400 | NETCHESSZX_ATTR_SETUP_FOCUS_SELECTED
    jp test_attr_run

test_match_line: DEFB "CODE  ", 0
test_lobby_line: DEFB "CODE  OFF", 0
test_lobby_on_line: DEFB "CODE  ON    7Q2X", 0
test_lobby_wait_line: DEFB "CODE  ON    ..", 0
test_lobby_code: DEFB "7Q2X", 0
test_link_direct_line: DEFB "GAME ", 1, "CREATE  LINK ", 1, "DIRECT ", 0
test_link_match_line:  DEFB "GAME ", 1, "CREATE  LINK ", 1, "MATCH  ", 0
; Render context: LINK's text, incremental, no clear.
test_link_ctx:   DEFB 0x02, 0, 0, 0xff
ENDIF

; HL = 4-byte render context (text mask, full, clear-from) to run through
; the production entry as netchesszx_setup_render_overlay passes it.
test_render_rows:
    ld de, _spectrum_overlay_context
    push de
    ld bc, 4
    ldir
    pop de
    jp _menu_config_render_ovl_entry

; A = clear-from row. Z when an incremental render that prints nothing
; clears the endpoint row (7) but keeps GAME's line (6) and LINK's label.
test_clear_keeps_game_line:
    ld (render_context + 3), a
    ld a, 0xa5
    ld (0x40da), a
    ld (0x40f3), a
    xor a
    ld (line_calls), a
    ld de, render_context
    call test_render_setup
    ld a, (line_calls)
    or a
    ret nz
    ld a, (0x40f3)
    or a
    ret nz
    ld a, (0x40da)
    cp 0xa5
    ret

; HL = forced rows, DE = 0-ended list of screen bytes (low, high) that a
; CLEAR_REVIEW render must clear. Poisons them and COLOR's and BOARD's label
; bytes, renders, and returns Z when the list came back blank and neither
; the panel nor a header was drawn.
test_review_render:
    ld (_spectrum_overlay_context), hl
    ld hl, 0xfd00
    ld (_spectrum_overlay_context + 2), hl
    xor a
    ld (line_calls), a
    ld (setup_calls), a
    ld (game_setup_calls), a
    ld a, 0xa5
    ld (0x48b3), a
    ld (0x48f3), a
    ld c, a
    push de
    call test_review_bytes
    ld de, _spectrum_overlay_context
    call _menu_config_render_ovl_entry
    pop de
    ld a, (setup_calls)
    ld hl, game_setup_calls
    or (hl)
    ret nz
    ld c, 0
; DE = list; C = 0 checks every byte is blank, else writes C to each.
test_review_bytes:
    ld a, (de)
    or a
    ret z
    ld l, a
    inc de
    ld a, (de)
    inc de
    ld h, a
    ld a, c
    or a
    jr z, test_review_check
    ld (hl), c
    jr test_review_bytes
test_review_check:
    or (hl)
    ret nz
    jr test_review_bytes
; Label bytes (column 19) of the endpoint and NAME lines (7, 9) ...
test_review_poison_in:
    DEFW 0x4833
    DEFB 0
; ... and of the endpoint's and TIME's lines (7, 8: REVIEW's options), GAME
; SETUP's header and hline (11, 12), COLOR, NOTAT, BOARD, SET (13-16) and
; ACTION (19).
test_review_poison_out:
    DEFW 0x40f3, 0x4813, 0x4873, 0x4893, 0x48b3, 0x48d3, 0x48f3, 0x5013
    DEFW 0x5073
    DEFB 0

; A = review flags, HL = the three expected lines (GAME's, the endpoint's,
; TIME's). Paints every option row; Z when the printed lines match.
test_review_lines:
    ld (_netchesszx_review_flags), a
    push hl
    xor a
    ld (0x5fe0), a
    ld (0x5fe1), a
    ld (0x5fe2), a
    call _menu_config_paint_attrs_ovl_entry
    pop de
    ld hl, line_log
    call test_line_cmp
    ret nz
    ld hl, line_log + 32
    call test_line_cmp
    ret nz
    ld hl, line_log + 64
    jp test_line_cmp
test_review_on_lines:
    DEFB "GAME ", 1, "REVIEW  LIST ", 1, "PGN    ", 0
    DEFB "AUTO ", 1, "ON      EVERY", 1, "12 SEC ", 0
    DEFB "NOTES", 1, "ON      INFO ", 1, "OFF    ", 0
test_review_off_lines:
    DEFB "GAME ", 1, "REVIEW  LIST ", 1, "SAVED  ", 0
    DEFB "AUTO ", 1, "OFF          ", 1, "       ", 0
    DEFB "NOTES", 1, "OFF     INFO ", 1, "ON     ", 0
test_every_text:
    DEFB "EVERY", 0, "12 SEC", 0
test_every_text_end:

; HL = rows of (cursor, sub-focus, review flags, key, cursor after, sub-focus
; after), ended by cursor 0. Z when every step lands there; else
; test_block_case holds the failing row's index.
test_block_table:
    ld a, (hl)
    or a
    ret z
    ld (_setup_cursor), a
    inc hl
    ld a, (hl)
    ld (_setup_action_focus), a
    inc hl
    ld a, (hl)
    ld (_netchesszx_review_flags), a
    inc hl
    ld a, (hl)
    ld (0x5fe0), a
    inc hl
    push hl
    ld de, 0x5fe0
    call _menu_config_nav_ovl_entry
    pop hl
    ld a, (_setup_cursor)
    cp (hl)
    ret nz
    inc hl
    ld a, (_setup_action_focus)
    cp (hl)
    ret nz
    inc hl
    ld a, (test_block_case)
    inc a
    ld (test_block_case), a
    jr test_block_table
test_block_nav:
    DEFB 1, 0, 0x00, 0x82, TEST_ROW_TIME, 0      ; LIST DOWN: AUTO
    DEFB TEST_ROW_TIME, 0, 0x00, 0x82, TEST_ROW_TIME, 2   ; AUTO OFF: EVERY skipped
    DEFB TEST_ROW_TIME, 2, 0x00, 0x82, TEST_ROW_TIME, 3
    DEFB TEST_ROW_TIME, 3, 0x00, 0x82, 6, 3          ; INFO DOWN: NOTAT
    DEFB 6, 0, 0x00, 0x81, TEST_ROW_TIME, 3          ; NOTAT UP: INFO
    DEFB TEST_ROW_TIME, 2, 0x00, 0x81, TEST_ROW_TIME, 0
    DEFB TEST_ROW_TIME, 0, 0x00, 0x81, 1, 0          ; AUTO UP: LIST
    DEFB TEST_ROW_TIME, 0, 0x04, 0x82, TEST_ROW_TIME, 1   ; AUTO ON: EVERY
    DEFB TEST_ROW_TIME, 1, 0x04, 0x82, TEST_ROW_TIME, 2
    DEFB TEST_ROW_TIME, 2, 0x04, 0x81, TEST_ROW_TIME, 1
    DEFB 0
test_block_case: DEFB 0

; A = screen row, DE = expected text: Z when the last printed line is that
; row with that text.
test_last_line:
    ld hl, (last_line_ptr)
    cp (hl)
    ret nz
    inc hl
    jr test_line_cmp

; DE = expected GAME line after its row byte. Z when the marker, the four
; value cells (focused and committed) and the printed line all match.
test_game_value:
    ld a, (0x42d5)
    cp 0x4a
    ret nz
    ld hl, 0x58d5
    ld b, 4
    ld c, NETCHESSZX_ATTR_SETUP_FOCUS_SELECTED
    call test_attr_run
    ret nz
    ld hl, (last_line_ptr)
    ld a, (hl)
    cp NETCHESSZX_SETUP_SCREEN_ROW_GAME
    ret nz
    inc hl
; DE = expected text, HL = printed text: Z when equal through DE's NUL.
test_line_cmp:
    ld a, (de)
    cp (hl)
    ret nz
    inc de
    inc hl
    or a
    jr nz, test_line_cmp
    ret
; Option lines: label, a marker placeholder (1, printed blank) before the
; value, and blanks to the panel's 27 characters.
test_game_create: DEFB "GAME ", 1, "CREATE               ", 0
test_game_join:   DEFB "GAME ", 1, "JOIN                 ", 0
test_game_review: DEFB "GAME ", 1, "REVIEW               ", 0
test_notat_color_line: DEFB "NOTAT ", 1, "COORD  COLOR ", 1, "WHITE ", 0
test_notat_line:       DEFB "NOTAT ", 1, "COORD               ", 0
test_view_sound_line:  DEFB "VIEW  ", 1, "2D     SOUND ", 1, "OFF   ", 0
test_view_sound_on_line: DEFB "VIEW  ", 1, "2D     SOUND ", 1, "ON    ", 0

; Marks the logged NOTAT and VIEW lines unprinted.
test_poison_pair_logs:
    ld a, 0xff
    ld (line_log + 96), a
    ld (line_log + 128), a
    ret

; DE = NOTAT's expected line. Z when NOTAT's and VIEW's lines printed so.
test_pair_lines:
    ld hl, line_log + 96
    call test_line_cmp
    ret nz
    ld de, test_view_sound_line
    ld hl, line_log + 128
    jp test_line_cmp

; HL = visible rows, A = 1 when CTX carries COLOR's bit. An ENDPOINT render
; with COLOR's label pixels and value attribute poisoned and both shared
; lines marked unprinted. Z when GAME SETUP's header was not drawn.
test_endpoint_color:
    ld (_setup_visible_mask), hl
    rrca
    rrca
    rrca
    or 0x05                     ; GAME and IP, as SETUP's ENDPOINT force
    ld l, a
    ld h, 0
    ld (_spectrum_overlay_context), hl
    call test_poison_pair_logs
    ld a, 0xa5
    ld (0x48bb), a
    ld (0x59bd), a
    xor a
    ld (game_setup_calls), a
    ld (render_context + 2), a
    ld a, 0xfe
    ld (render_context + 3), a
    ld de, render_context
    call test_render_ctx
    ld a, (game_setup_calls)
    or a
    ret

; A = ENTER/SPACE for the cursor's row, HL = VRAM byte of the value's
; first cell on scanline 1, DE = expected rows (width, then 6 x width
; bytes). Z when the step painted no line, waited six frames and left
; scanlines 1-6 as expected.
test_roll:
    push hl
    push de
    ld (0x5fe0), a
    xor a
    ld (line_calls), a
    ld (test_frames), a
    call _menu_config_paint_attrs_ovl_entry
    xor a
    ld (0x5fe0), a
    pop de
    pop hl
    ld a, (line_calls)
    or a
    ret nz
    ld a, (test_frames)
    cp 6
    ret nz
    ld a, (de)
    inc de
    ld (test_roll_width), a
    ld c, 6
test_roll_row:
    push hl
    ld a, (test_roll_width)
    ld b, a
test_roll_byte:
    ld a, (de)
    cp (hl)
    jr nz, test_roll_fail
    inc de
    inc hl
    djnz test_roll_byte
    pop hl
    inc h
    dec c
    jr nz, test_roll_row
    ret
test_roll_fail:
    pop hl
    ret
test_roll_width: DEFB 0
test_frames: DEFB 0
; The font stub below draws a printable character as its own code, so a
; cell holds (left char & 0xf0) | (right char & 0x0f) on every scanline.
; GAME's first cell keeps the marker nibble (scanlines 1-6: 0, 4, 2, 2, 4, 0).
test_roll_join:
    DEFB 4
    DEFB 0x0a, 0x49, 0x40, 0x00
    DEFB 0x4a, 0x49, 0x40, 0x00
    DEFB 0x2a, 0x49, 0x40, 0x00
    DEFB 0x2a, 0x49, 0x40, 0x00
    DEFB 0x4a, 0x49, 0x40, 0x00
    DEFB 0x0a, 0x49, 0x40, 0x00
test_roll_coord:
    DEFB 3
    DEFB 0x4f, 0x42, 0x40
    DEFB 0x4f, 0x42, 0x40
    DEFB 0x4f, 0x42, 0x40
    DEFB 0x4f, 0x42, 0x40
    DEFB 0x4f, 0x42, 0x40
    DEFB 0x4f, 0x42, 0x40

_spectrum_frame_wait:
    ld hl, test_frames
    inc (hl)
_spectrum_uart_background_pump:
    ret
font_scanline:
    cp 33
    ret nc
    xor a
    ret
tmp_scan: DEFB 0

; HL = first cell, B = count, C = expected. Z on match; HL after the run.
test_attr_run:
    ld a, (hl)
    cp c
    ret nz
    inc hl
    djnz test_attr_run
    ret

test_bad_name_line:          ld a, 39
    jp test_store_result
test_bad_name_attrs:         ld a, 40
    jp test_store_result

test_bad_current_full:       ld a, 23
    jp test_store_result
test_bad_current_incremental: ld a, 24
    jp test_store_result
test_bad_current_room:       ld a, 25
    jp test_store_result
test_bad_current_mask:       ld a, 26
    jp test_store_result
test_bad_edit_line_worst:    ld a, 27
    jp test_store_result
test_bad_hidden_color:       ld a, 28
    jp test_store_result
test_bad_direct_colon_attr:  ld a, 29
    jp test_store_result
test_bad_direct_ip_focus_attr: ld a, 30
    jp test_store_result
test_bad_direct_port_focus_attr: ld a, 31
    jp test_store_result
test_bad_direct_edit_col:    ld a, 32
    jp test_store_result
test_bad_direct_ip_idle_attr: ld a, 33
    jp test_store_result
test_bad_endpoint_idle:      ld a, 34
    jp test_store_result
test_bad_endpoint_color:     ld a, 35
    jp test_store_result
test_bad_board_focus:        ld a, 36
    jp test_store_result
test_bad_focus_marker:       ld a, 37
    jp test_store_result
test_bad_port_colon_pixels:  ld a, 38
    jp test_store_result
    ld sp, 0xff00
    ld a, 0xff
    ld (test_result), a
    ld (0x5fe3), a

    ; Production DAT board-light attribute table.
    ld hl, test_dat_light_attrs
    ld (hl), 0x38
    inc hl
    ld (hl), 0x31
    inc hl
    ld (hl), 0x3a
    inc hl
    ld (hl), 0x29
    inc hl
    ld (hl), 0x62
    xor a
    ld (_setup_cursor), a
    ld (_setup_game_focus), a
    ld (_setup_focus_board_theme), a
    ld (_setup_focus_choice + 2), a
    ld (_setup_focus_choice + 3), a
    ld (_setup_focus_choice + 4), a
    ld (_setup_focus_choice + 5), a
    ld a, 1
    ld (_setup_focus_choice + 1), a
    ld (_setup_config_dirty), a
    ld hl, 0x03ff
    ld (_setup_visible_mask), hl
    ld a, 1
    ld (render_context + 2), a
    ld de, render_context
    call test_render_setup
    xor a
    ld (render_context + 2), a

    ld a, (0x58d2)
    cp 0x03
    jp nz, test_bad_label
    ld a, (0x58d5)
    cp 0x39
    jp nz, test_bad_game
    ld a, (0x58d9)
    cp 0x06
    jp nz, test_bad_game
    ld a, (0x5a35)
    cp 0x05
    jp nz, test_bad_set
    ld a, (0x5a99)
    cp 0x45
    jp nz, test_bad_action
    ld a, (0x58f5)
    cp 0x38
    jp nz, test_bad_input_box

    ; JOIN + DIRECT paints its editable IP box before focus enters IP.
    ld a, 1
    ld (_setup_focus_choice), a
    xor a
    ld (_setup_focus_choice + 1), a
    ld a, 0x07
    ld (render_context), a
    ld de, render_context
    call test_render_setup
    xor a
    ld (render_context), a
    ld hl, 0x58f5
    ld b, 8
test_ip_input_span:
    ld a, (hl)
    cp 0x38
    jp nz, test_bad_input_box
    inc hl
    djnz test_ip_input_span
    ld a, (0x5a9d)
    cp 0x44
    jp nz, test_bad_action

    ; One full attribute cell per swatch; selected theme gets a yellow tick.
    ld a, (0x5a15)
    cp 0x38
    jp nz, test_bad_swatch_attr
    ld a, (0x5a16)
    cp 0x06
    jp nz, test_bad_swatch_spacer
    ld a, (0x5115)
    cp 0x0f
    jp nz, test_bad_swatch_regular
    ld a, (0x5516)
    cp 0x3c
    jp nz, test_bad_swatch_marker
    ld a, (0x5616)
    cp 0x3c
    jp nz, test_bad_swatch_marker

    ; Focus swaps INK/PAPER and theme five never spills into col 31.
    ld a, 6
    ld (_setup_cursor), a
    ld a, 4
    ld (_netchesszx_board_theme_index), a
    ld a, 0xa5
    ld (0x511e), a
    ld a, 0xa5
    ld (0x58d2), a
    call _menu_config_paint_attrs_ovl_entry
    ld a, (0x5a1e)
    cp 0x54
    jp nz, test_bad_swatch_five
    ld a, (0x5a1f)
    cp 0x07
    jp nz, test_bad_swatch_spacer
    ld a, (0x511e)
    cp 0xa5
    jp nz, test_bad_swatch_focus
    ld a, (0x521e)
    cp 0x0f
    jp nz, test_bad_swatch_focus
    ld a, (0x511f)
    or a
    jp nz, test_bad_swatch_spill
    ld a, (0x5516)
    cp 0x3c
    jp nz, test_bad_swatch_marker
    ld a, (0x551f)
    or a
    jp nz, test_bad_swatch_marker
    ld a, (0x58d2)
    cp 0xa5
    jp nz, test_bad_masked_paint

    ; Confirming a preview moves only the persistent marker and BOARD attrs.
    ld a, 4
    ld (_setup_focus_board_theme), a
    ld a, 0x40
    ld (render_context), a
    ld de, render_context
    call test_render_setup
    xor a
    ld (render_context), a
    ld a, (0x5516)
    or a
    jp nz, test_bad_swatch_marker
    ld a, (0x551f)
    cp 0x3c
    jp nz, test_bad_swatch_marker
    ld a, (0x561f)
    cp 0x3c
    jp nz, test_bad_swatch_marker
    ld a, (0x5a1f)
    cp 0x06
    jp nz, test_bad_swatch_marker

    ; DIRECT needs four cells at its odd half-column; MQTT needs three.
    xor a
    ld (_setup_cursor), a
    ld a, 1
    ld (_setup_game_focus), a
    xor a
    ld (_setup_focus_choice + 1), a
    call _menu_config_paint_attrs_ovl_entry
    ld hl, 0x58d9
    ld b, 4
test_direct_span:
    ld a, (hl)
    cp 0x39
    jp nz, test_bad_game_width
    inc hl
    djnz test_direct_span
    ld a, (hl)
    cp 0x07
    jp nz, test_bad_game_width
    ld a, 1
    ld (_setup_focus_choice + 1), a
    call _menu_config_paint_attrs_ovl_entry
    ld hl, 0x58d9
    ld b, 3
test_mqtt_span:
    ld a, (hl)
    cp 0x39
    jp nz, test_bad_game_width
    inc hl
    djnz test_mqtt_span
    ld a, (hl)
    cp 0x07
    jp nz, test_bad_game_width

    ; PORT input is exactly five characters: three attribute cells.
    ld a, 2
    ld (_setup_cursor), a
    xor a
    ld (_setup_focus_choice + 1), a
    call _menu_config_paint_attrs_ovl_entry
    ld hl, 0x5915
    ld b, 3
test_port_span:
    ld a, (hl)
    cp 0x39
    jp nz, test_bad_port_width
    inc hl
    djnz test_port_span
    ld a, (hl)
    cp 0x07
    jp nz, test_bad_port_width

    ; An ACTION-only dirty render emits one line and never clears the panel.
    xor a
    ld (line_calls), a
    ld (setup_calls), a
    ld (game_setup_calls), a
    ld de, render_context
    call test_render_setup
    ld a, (setup_calls)
    or a
    jp nz, test_bad_incremental
    ld a, (game_setup_calls)
    or a
    jp nz, test_bad_incremental
    ld a, (line_calls)
    cp 1
    jp nz, test_bad_incremental
    ld a, (last_line_row)
    cp 20
    jp nz, test_bad_incremental

    ; Full render still owns the one required panel clear and all ten rows.
    xor a
    ld (line_calls), a
    ld (setup_calls), a
    ld (game_setup_calls), a
    ld a, 1
    ld (render_context + 2), a
    ld de, render_context
    call test_render_setup
    ld a, (setup_calls)
    cp 1
    jp nz, test_bad_full
    ld a, (game_setup_calls)
    cp 1
    jp nz, test_bad_full
    ld a, (line_calls)
    cp 10
    jp nz, test_bad_full

    ; First-run rendering hides GAME SETUP until CONNECTION SETUP completes.
    xor a
    ld (line_calls), a
    ld (setup_calls), a
    ld (game_setup_calls), a
    ld hl, 0x000f
    ld (_setup_visible_mask), hl
    ld a, 1
    ld (render_context + 2), a
    ld a, 0xff
    ld (render_context + 3), a
    ld de, render_context
    call test_render_setup
    ld a, (setup_calls)
    cp 1
    jp nz, test_bad_hidden_setup
    ld a, (game_setup_calls)
    or a
    jp nz, test_bad_hidden_setup
    ld a, (line_calls)
    cp 4
    jp nz, test_bad_hidden_setup
    ld a, (0x5a15)
    cp 0x07
    jp nz, test_bad_hidden_attrs
    ld a, (0x5a99)
    cp 0x07
    jp nz, test_bad_hidden_attrs

    ; The one-time reveal draws only GAME SETUP and its six rows.
    ld a, 3
    ld (_setup_cursor), a
    call _menu_config_paint_attrs_ovl_entry
    ld a, 4
    ld (_setup_cursor), a
    xor a
    ld (line_calls), a
    ld (setup_calls), a
    ld (game_setup_calls), a
    ld hl, 0x03ff
    ld (_setup_visible_mask), hl
    xor a
    ld (render_context + 2), a
    ld a, 0xfe
    ld (render_context + 3), a
    ld de, render_context
    call test_render_setup
    ld a, (setup_calls)
    or a
    jp nz, test_bad_hidden_setup
    ld a, (game_setup_calls)
    cp 1
    jp nz, test_bad_hidden_setup
    ld a, (line_calls)
    cp 6
    jp nz, test_bad_hidden_setup
    ld a, (0x5935)
    cp 0x06
    jp nz, test_bad_reveal_focus
    ld a, 0xff
    ld (render_context + 3), a

    xor a
    ld (_setup_config_dirty), a
    ld a, 9
    ld (_setup_cursor), a
    ld a, 1
    ld (_setup_action_focus), a
    call _menu_config_paint_attrs_ovl_entry
    ld a, (0x5a9d)
    cp 0x60
    jp nz, test_bad_start
    ld a, (0x5a9c)
    cp 0x07
    jp nz, test_bad_start

    ; SAVE/EDIT uses its cyan ink as paper with high-contrast black ink.
    ld a, 1
    ld (_setup_config_dirty), a
    xor a
    ld (_setup_action_focus), a
    call _menu_config_paint_attrs_ovl_entry
    ld hl, 0x5a99
    ld b, 3
test_save_focus_span:
    ld a, (hl)
    cp 0x68
    jp nz, test_bad_save_focus
    inc hl
    djnz test_save_focus_span
    ld a, (hl)
    cp 0x07
    jp nz, test_bad_save_focus

    ; Vertical movement stays inside MENU_CONFIG and preserves SETUP rules.
    ld hl, 0x03ff
    ld (_setup_visible_mask), hl
    xor a
    ld (_setup_choice), a
    ld (_setup_choice + 1), a
    ld a, 1
    ld (_setup_cursor), a
    ld a, 0x82
    ld (_spectrum_overlay_context), a
    ld de, _spectrum_overlay_context
    call _menu_config_nav_ovl_entry
    ld a, (_setup_cursor)
    cp 3
    jp nz, test_bad_nav
    ld hl, (_spectrum_overlay_context + 1)
    ld de, 0x000a
    or a
    sbc hl, de
    jp nz, test_bad_nav

    ld a, 4
    ld (_setup_game_focus), a
    ld a, 1
    ld (_setup_focus_board_theme), a
    ld a, 7
    ld (_setup_cursor), a
    ld a, 0x82
    ld (_spectrum_overlay_context), a
    ld de, _spectrum_overlay_context
    call _menu_config_nav_ovl_entry
    ld a, (_setup_cursor)
    cp 8
    jp nz, test_bad_nav
    ld a, (_setup_focus_board_theme)
    cp 4
    jp nz, test_bad_nav
    ld hl, (_spectrum_overlay_context + 1)
    ld de, 0x0180
    or a
    sbc hl, de
    jp nz, test_bad_nav

    ld a, 1
    ld (_setup_config_dirty), a
    ld a, 9
    ld (_setup_cursor), a
    ld a, 0x82
    ld (_spectrum_overlay_context), a
    ld de, _spectrum_overlay_context
    call _menu_config_nav_ovl_entry
    ld a, (_setup_cursor)
    cp 10
    jp nz, test_bad_nav
    ld a, (_setup_action_focus)
    cp 1
    jp nz, test_bad_nav
    ld a, (_spectrum_overlay_context + 6)
    cp 0x22
    jp nz, test_bad_nav

    ; DOWN on bottom ROW_ACTION keeps focus and leaves CTX_FLAGS = 0 (no redraw/blink).
    ld a, 10
    ld (_setup_cursor), a
    ld a, 1
    ld (_setup_config_dirty), a
    xor a
    ld (_setup_action_focus), a
    ld a, 0x82
    ld (_spectrum_overlay_context), a
    ld de, _spectrum_overlay_context
    call _menu_config_nav_ovl_entry
    ld a, (_setup_cursor)
    cp 10
    jp nz, test_bad_nav
    ld a, (_setup_action_focus)
    or a
    jp nz, test_bad_nav
    ld a, (_spectrum_overlay_context + 6)
    or a
    jp nz, test_bad_nav

    xor a
    ld (_setup_config_dirty), a
    ld a, 1
    ld (_setup_action_focus), a
    ld a, 0x82
    ld (_spectrum_overlay_context), a
    ld de, _spectrum_overlay_context
    call _menu_config_nav_ovl_entry
    ld a, (_setup_cursor)
    cp 10
    jp nz, test_bad_nav
    ld a, (_setup_action_focus)
    dec a
    jp nz, test_bad_nav
    ld a, (_spectrum_overlay_context + 6)
    or a
    jp nz, test_bad_nav
    xor a
    jp test_store_result

IFDEF NETCHESSZX_SPECTRANEXT
test_link_notice_contract:
    ; Old/unknown firmware: GAME down enters LINK, UP restores the normal hint.
    ; Supported firmware keeps navigation silent.
    ld hl, 0x03ff
    ld (_setup_visible_mask), hl
    xor a
    ld (LINK_MATCH_OK), a
    ld (_setup_cursor), a
    ld (test_notice_calls), a
    ld a, 0x82
    call test_link_notice_nav
    ld a, (_setup_cursor)
    cp 1
    jp nz, test_bad_nav
    ld a, (0x5fe5)
    or a
    jp nz, test_bad_nav
    call _menu_config_paint_attrs_ovl_entry
    ld a, (test_notice_calls)
    cp 1
    jp nz, test_bad_nav
    ; GAME: CPU shows THINK in that row: no MATCH notice.
    ld hl, _setup_defined_mask + 1
    set 6, (hl)
    call _menu_config_paint_attrs_ovl_entry
    ld hl, _setup_defined_mask + 1
    res 6, (hl)
    ld a, (test_notice_calls)
    cp 1
    jp nz, test_bad_nav
    ld a, LINK_FOCUS_MQTT
    ld (LINK_FOCUS), a
    call _menu_config_paint_attrs_ovl_entry
    ld a, (test_notice_calls)
    cp 2
    jp nz, test_bad_nav
    ld a, 0x81
    call test_link_notice_nav
    ld a, (_setup_cursor)
    or a
    jp nz, test_bad_nav
    ld a, (0x5fe5)
    cp 1
    jp nz, test_bad_nav
    call _menu_config_paint_attrs_ovl_entry
    ld a, (test_notice_calls)
    cp 2
    jp nz, test_bad_nav
    ld a, 1
    ld (LINK_MATCH_OK), a
    ld a, 0x82
    call test_link_notice_nav
    ld a, (0x5fe5)
    or a
    jp nz, test_bad_nav
    call _menu_config_paint_attrs_ovl_entry
    ld a, (test_notice_calls)
    cp 2
    jp nz, test_bad_nav
    ret

test_link_notice_nav:
    ld (0x5fe0), a
    ld de, 0x5fe0
    jp _menu_config_nav_ovl_entry

_spectrum_gui_notify_persistent:
    ld de, test_firmware_notice
test_notice_text:
    ld a, (de)
    cp (hl)
    jp nz, test_bad_no_match_link
    inc de
    inc hl
    or a
    jr nz, test_notice_text
    ld hl, test_notice_calls
    inc (hl)
    ret

test_notice_calls: DEFB 0
test_firmware_notice: DEFB "MATCH NEEDS FIRMWARE 1.2+", 0
ENDIF

IFDEF NETCHESSZX_ULA_3D
; VIEW 3D keeps SET focusable and all three of its values selectable; the
; confirmed VIEW picks the names (CLASSIC/ISOMET/SCULPT or BERRY/SPICY/PIXEL).
TEST_KEY_UP EQU 0x81
TEST_KEY_DOWN EQU 0x82
test_set_under_view_3d:
    ld hl, 0x03ff
    ld (_setup_visible_mask), hl
    ld (_setup_defined_mask), hl
    ld a, 1
    ld (_spectrum_next_3d_start_view), a
    ld de, test_set_text_trad               ; unfocused: the committed value
    call test_set_labels
    ld bc, TEST_KEY_DOWN * 256 + 7          ; BOARD, down
    call test_set_nav
    cp 8                                    ; SET remains focusable in 3D
    jp nz, test_bad_set_view
    ld bc, TEST_KEY_UP * 256 + 9
    call test_set_nav
    cp 8
    jp nz, test_bad_set_view
    call test_set_paint
    ld a, (hl)
    cp NETCHESSZX_ATTR_SETUP_HEADER
    jp nz, test_bad_set_view
    ld c, NETCHESSZX_ATTR_SETUP_FOCUS_SELECTED
    call test_set_value_attrs
    ; A focused candidate is bright white and shows its own name.
    ld a, 1
    ld (_setup_focus_choice + 5), a
    call test_set_paint
    ld c, NETCHESSZX_ATTR_SETUP_FOCUS
    call test_set_value_attrs
    ld de, test_set_text_isom
    call test_set_labels
    ld a, 2
    ld (_setup_choice + 5), a
    ld (_setup_focus_choice + 5), a
    call test_set_paint
    ld c, NETCHESSZX_ATTR_SETUP_FOCUS_SELECTED
    call test_set_value_attrs
    ld de, test_set_text_form
    call test_set_labels
    ld hl, 0x02ff                           ; SET unanswered
    ld (_setup_defined_mask), hl
    ld bc, TEST_KEY_DOWN * 256 + 7
    call test_set_nav
    cp 8
    jp nz, test_bad_set_view
    ld hl, 0x03ff
    ld (_setup_defined_mask), hl
    xor a
    ld (_spectrum_next_3d_start_view), a
    ld de, test_set_text_pixl
    call test_set_labels
    ld bc, TEST_KEY_DOWN * 256 + 7
    call test_set_nav
    cp 8
    jp nz, test_bad_set_view
    call test_set_paint
    ld a, (hl)
    cp NETCHESSZX_ATTR_SETUP_HEADER
    jp nz, test_bad_set_view
    ld c, NETCHESSZX_ATTR_SETUP_FOCUS_SELECTED
    call test_set_value_attrs
    ; Off SET the committed value is cyan.
    ld a, 9
    ld (_setup_cursor), a
    call test_set_paint
    ld c, NETCHESSZX_ATTR_SETUP_SELECTED
    call test_set_value_attrs
    xor a
    ld (_setup_choice + 5), a
    ld (_setup_focus_choice + 5), a
    ld (_setup_cursor), a
    ret

; C = expected attribute of SET's four value cells (char 7 on).
test_set_value_attrs:
    ld hl, NETCHESSZX_SETUP_SET_ATTR + 4
    ld b, 4
    call test_attr_run
    jp nz, test_bad_set_view
    ret

; A SET-only dirty render replaces the complete row: SET's value and HINT's.
test_set_labels:
    push de
    ld hl, test_set_render_context
    call test_render_rows
    pop de
    ld a, NETCHESSZX_SETUP_SCREEN_ROW_SET
    call test_last_line
    jp nz, test_bad_set_view
    ret
; Render context: SET's text (bit 8), incremental, no clear.
test_set_render_context: DEFB 0x00, 0x01, 0, 0xff
test_set_text_trad: DEFB "SET   ", 1, "CLASSIC   HINT ", 1, "OFF ", 0
test_set_text_isom: DEFB "SET   ", 1, "ISOMET    HINT ", 1, "OFF ", 0
test_set_text_form: DEFB "SET   ", 1, "SCULPT    HINT ", 1, "OFF ", 0
test_set_text_pixl: DEFB "SET   ", 1, "PIXEL     HINT ", 1, "OFF ", 0

; C = cursor, B = key -> A = cursor after MENU_CONFIG's step.
test_set_nav:
    ld a, c
    ld (_setup_cursor), a
    ld a, b
    ld (0x5fe0), a                          ; OVL_CONTEXT key
    call _menu_config_nav_ovl_entry
    ld a, (_setup_cursor)
    ret

; Every row's attributes (no force mask); HL = SET's header cell.
test_set_paint:
    xor a
    ld (0x5fe0), a
    ld (0x5fe1), a
    ld (0x5fe2), a
    call _menu_config_paint_attrs_ovl_entry
    ld hl, NETCHESSZX_SETUP_SET_ATTR
    ret

test_bad_set_view:       ld a, 45
    jp test_store_result
ENDIF

test_bad_label:          ld a, 1
    jp test_store_result
test_bad_game:           ld a, 2
    jp test_store_result
test_bad_set:            ld a, 3
    jp test_store_result
test_bad_action:         ld a, 4
    jp test_store_result
test_bad_swatch_attr:    ld a, 5
    jp test_store_result
test_bad_swatch_spacer:  ld a, 6
    jp test_store_result
test_bad_swatch_regular: ld a, 7
    jp test_store_result
test_bad_swatch_five:    ld a, 8
    jp test_store_result
test_bad_swatch_focus:   ld a, 9
    jp test_store_result
test_bad_swatch_spill:   ld a, 10
    jp test_store_result
test_bad_game_width:     ld a, 11
    jp test_store_result
test_bad_port_width:     ld a, 12
    jp test_store_result
test_bad_incremental:    ld a, 13
    jp test_store_result
test_bad_full:           ld a, 14
    jp test_store_result
test_bad_start:          ld a, 15
    jp test_store_result
test_bad_save_focus:     ld a, 16
    jp test_store_result
test_bad_swatch_marker:  ld a, 17
    jp test_store_result
test_bad_masked_paint:   ld a, 18
    jp test_store_result
test_bad_input_box:      ld a, 19
    jp test_store_result
test_bad_hidden_setup:   ld a, 20
    jp test_store_result
test_bad_hidden_attrs:   ld a, 21
    jp test_store_result
test_bad_reveal_focus:   ld a, 22
    jp test_store_result
test_bad_nav:            ld a, 23
    jp test_store_result
test_bad_roll:           ld a, 46
                         jr test_store_result
test_bad_review_render:  ld a, 47
                         jr test_store_result
test_bad_review_options: ld a, 48
                         jr test_store_result
test_bad_audio_line:     ld a, 49
                         jr test_store_result
test_bad_join_endpoint:  ld a, 72
                         jr test_store_result
test_bad_create_endpoint: ld a, 73
                         jr test_store_result
test_bad_join_review:    ld a, 74
                         jr test_store_result
IFDEF NETCHESSZX_CLASSIC_BOOT
test_bad_cold_load:      ld a, 60
                         jr test_store_result
ENDIF
test_bad_block_nav:
    ld a, (test_block_case)
    add a, 49
test_store_result:
    ld (test_result), a
test_done:
    jp test_done

test_render_setup:
    call test_render_ctx
    ld de, render_edit_all
    jp _input_edit_setup_line_ovl

; Production passes DE = the context; these runners keep RENDER's full flag
; and clear row in their own block at DE, which Classic reads at the context.
test_render_ctx:
    ld h, d
    ld l, e
    inc hl
    inc hl
    ld a, (hl)
    ld (_spectrum_overlay_context + 2), a
    inc hl
    ld a, (hl)
    ld (_spectrum_overlay_context + 3), a
    jp _menu_config_render_ovl_entry

IFDEF NETCHESSZX_CLASSIC_BOOT
; The block loaded once: the arena started zeroed. A wipe (reset_logs)
; reloads it on the next entry; a failed read leaves the entry with L = 0
; and the block unloaded; the 128K cache copies it without a read.
test_cold_block:
    ld a, (test_cold_reads)
    dec a
    jp nz, test_bad_cold_load
    call test_cold_matches
    jp nz, test_bad_cold_load
    call test_cold_wipe
    call _menu_config_paint_attrs_ovl_entry
    ld a, (test_cold_reads)
    cp 2
    jp nz, test_bad_cold_load
    call test_cold_matches
    jp nz, test_bad_cold_load
    call test_cold_wipe
    ld a, 1
    ld (test_cold_fail), a
    call _menu_config_paint_attrs_ovl_entry
    ld a, l
    or a
    jp nz, test_bad_cold_load
    ld (test_cold_fail), a
    call _menu_config_paint_attrs_ovl_entry  ; the short read left no sentinel
    ld a, (test_cold_reads)
    cp 4
    jp nz, test_bad_cold_load
    call test_cold_wipe
    ld a, 1
    ld (ovl_piece_cache_ready), a
    call _menu_config_paint_attrs_ovl_entry
    xor a
    ld (ovl_piece_cache_ready), a
    ld a, (test_cold_reads)
    cp 4
    jp nz, test_bad_cold_load
    ld a, (test_cold_copies)
    dec a
    jp nz, test_bad_cold_load
    call test_cold_matches
    jp nz, test_bad_cold_load
    ret

test_cold_wipe:
    ld hl, classic_menu_cold_arena
    ld de, classic_menu_cold_arena + 1
    ld bc, 475
    ld (hl), 0
    ldir
    ret

; Z when the arena holds the whole image.
test_cold_matches:
    ld hl, classic_menu_cold_arena
    ld de, test_mc_cold_image
    ld bc, classic_menu_cold_slot
test_cold_matches_loop:
    ld a, (de)
    cp (hl)
    ret nz
    inc hl
    inc de
    dec bc
    ld a, b
    or c
    jr nz, test_cold_matches_loop
    ret

; HL = DAT offset, DE = destination, BC = count. CF on a forced failure,
; which still writes the first byte, as a short read would.
ovl_dat_read:
    ld a, (test_cold_reads)
    inc a
    ld (test_cold_reads), a
    push de
    push bc
    ld bc, classic_menu_cold_dat
    or a
    sbc hl, bc
    pop bc
    pop de
    jp nz, test_bad_cold_load
    ld a, (test_cold_fail)
    or a
    jr z, test_cold_copy
    ld a, (test_mc_cold_image)
    ld (de), a
    scf
    ret

; A = 0x7FFD latch, HL = bank address, DE = destination, BC = count.
ovl_bank_copy:
    cp classic_menu_cold_bank
    jp nz, test_bad_cold_load
    push de
    ld de, classic_menu_cold_addr
    or a
    sbc hl, de
    pop de
    jp nz, test_bad_cold_load
    ld a, (test_cold_copies)
    inc a
    ld (test_cold_copies), a
test_cold_copy:
    ld hl, test_mc_cold_image
    ldir
    or a
    ret

test_cold_reads: DEFB 0
test_cold_copies: DEFB 0
test_cold_fail: DEFB 0
ovl_piece_cache_ready: DEFB 0
test_mc_cold_image: DEFS classic_menu_cold_slot, 0
ENDIF

_spectrum_info_line:
    ld (last_line_ptr), hl
    ld a, (hl)
    ld (last_line_row), a
    ; GAME's, the endpoint's and TIME's lines are also kept, 32 bytes each,
    ; then NOTAT's and VIEW's.
    push bc
    push de
    sub NETCHESSZX_SETUP_SCREEN_ROW_GAME
    cp 3
    jr c, test_line_log
    sub NETCHESSZX_SETUP_SCREEN_ROW_COLOR - NETCHESSZX_SETUP_SCREEN_ROW_GAME - 3
    cp 3
    jr c, test_line_unlogged
    cp 5
    jr nc, test_line_unlogged
test_line_log:
    rrca
    rrca
    rrca
    push hl
    ld hl, line_log
    ld e, a
    ld d, 0
    add hl, de
    ex de, hl
    pop hl
    inc hl
    ld bc, 28
    ldir
test_line_unlogged:
    pop de
    pop bc
    ld hl, line_calls
    inc (hl)
    ret

; Execute the production headers, checking each inline descriptor and hline.
clear_right_panel_rows:
    ld hl, setup_calls
    inc (hl)
    ret

; The resident panel clears (asm/ula/panel_entries.inc and
; panel_primitives.inc): L = first line - 6 .. the notice; A = one line's
; 14 cells, pixels then ATTR_TEXT. This copy also clobbers C and DE.
_spectrum_info_clear_tail:
    ld a, l
    add a, NETCHESSZX_INFO_SETUP_LINE_BASE_ROW
test_clear_tail_loop:
    cp NETCHESSZX_INFO_PANEL_CLEAR_LIMIT_ROW
    ret nc
    push af
    call clear_right_text_row
    pop af
    inc a
    jr test_clear_tail_loop

clear_right_text_row:
    ld c, a
    and 7
    rrca
    rrca
    rrca
    add a, NETCHESSZX_INFO_PANEL_COL
    ld e, a
    ld a, c
    and 0x18
    add a, 0x40
    ld d, a
    ld b, 8
test_clear_row_pixels:
    push bc
    push de
    ld h, d
    ld l, e
    ld (hl), 0
    inc de
    ld bc, NETCHESSZX_INFO_PANEL_WIDTH_BYTES - 1
    ldir
    pop de
    pop bc
    inc d
    djnz test_clear_row_pixels
    ld l, e
    ld a, c
    srl a
    srl a
    srl a
    add a, 0x58
    ld h, a
    ld (hl), NETCHESSZX_ATTR_TEXT
    ld d, h
    ld e, l
    inc de
    ld bc, NETCHESSZX_INFO_PANEL_WIDTH_BYTES - 1
    ldir
    ret

draw_ikkle_inline:
    pop hl
    ld a, (hl)
    inc hl
    cp NETCHESSZX_INFO_SETUP_GAME_HEADER_ROW
    jr z, test_header_game
    cp NETCHESSZX_INFO_SETUP_HEADER_ROW
    jp nz, test_bad_current_full
    ld de, session_setup_msg
    ld a, NETCHESSZX_INFO_SETUP_HLINE_ROW
    jr test_header_descriptor
test_header_game:
    push hl
    ld hl, game_setup_calls
    inc (hl)
    pop hl
    ld de, game_setup_msg
    ld a, NETCHESSZX_INFO_SETUP_GAME_HLINE_ROW
test_header_descriptor:
    ld (test_header_hline), a
    ld a, (hl)
    cp NETCHESSZX_INFO_TEXT_COL
    jp nz, test_bad_current_full
    inc hl
    ld a, (hl)
    cp NETCHESSZX_ATTR_MOVES_TITLE
    jp nz, test_bad_current_full
    inc hl
    ld a, (hl)
    cp e
    jp nz, test_bad_current_full
    inc hl
    ld a, (hl)
    cp d
    jp nz, test_bad_current_full
    inc hl
    jp (hl)

draw_right_hline:
    ld hl, test_header_hline
    cp (hl)
    jp nz, test_bad_current_full
    ret

test_header_hline: DEFB 0
game_setup_msg: DEFB 0
session_setup_msg: DEFB 0

_spectrum_info_show_setup:
    ld hl, setup_calls
    inc (hl)
    ret

_spectrum_info_show_game_setup:
    ld hl, game_setup_calls
    inc (hl)
    ret

test_marker_left_on:
    ld de, test_marker_left_pixels
    ld c, 0xf0
    jr test_marker_on_scan
test_marker_left_off:
    ld b, 6
test_marker_left_scan_loop:
    ld a, (hl)
    and 0xf0
    jp nz, test_bad_focus_marker
    inc h
    djnz test_marker_left_scan_loop
    ret

test_marker_right_off:
    ld b, 6
test_marker_right_scan_loop:
    ld a, (hl)
    and 0x0f
    jp nz, test_bad_focus_marker
    inc h
    djnz test_marker_right_scan_loop
    ret

test_marker_right_on:
    ld de, test_marker_right_pixels
    ld c, 0x0f
test_marker_on_scan:
    ex de, hl
    ld b, 6
test_marker_on_scan_loop:
    ld a, (de)
    and c
    cp (hl)
    jp nz, test_bad_focus_marker
    inc d
    inc hl
    djnz test_marker_on_scan_loop
    ret

test_marker_left_pixels:
    DEFB 0x00, 0x40, 0x20, 0x20, 0x40, 0x00
test_marker_right_pixels:
    DEFB 0x00, 0x04, 0x02, 0x02, 0x04, 0x00

test_copy_six_scanlines:
    ld b, 6
test_copy_six_scanlines_loop:
    ld a, (de)
    ld (hl), a
    inc de
    inc h
    djnz test_copy_six_scanlines_loop
    ret

test_colon_plain:
    ld de, test_colon_plain_pixels
    jr test_colon_scan
test_colon_marked:
    ld de, test_colon_marked_pixels
test_colon_scan:
    ld b, 6
test_colon_scan_loop:
    ld a, (de)
    cp (hl)
    jp nz, test_bad_port_colon_pixels
    inc de
    inc h
    djnz test_colon_scan_loop
    ret

test_colon_plain_pixels:
    DEFB 0x0b, 0x0b, 0x8b, 0x0b, 0x0b, 0x8b
test_colon_marked_pixels:
    DEFB 0x0b, 0x4b, 0x2b, 0x2b, 0x4b, 0x0b

render_context:
    DEFB 0x00, 0x02, 0x00, 0xff
render_edit_all:
    DEFB 0xff
line_calls: DEFB 0
setup_calls: DEFB 0
game_setup_calls: DEFB 0
last_line_row: DEFB 0
last_line_ptr: DEFW 0
line_log: DEFS 160, 0
last_edit_col: DEFB 0
test_player_name: DEFB "IGNACIO",0
test_name_line: DEFB "NAME  IGNACIO",0
test_room: DEFB "NC1234",0
edit_line_row: DEFB 0
edit_line_dots: DEFB 0
test_long_ip: DEFB "192.168.100.20055", 0
test_long_port: DEFB "65535", 0
test_result: DEFB 0xff
_setup_focus_choice: DEFS 7, 0
_setup_focus_board_theme: DEFB 0
_setup_visible_mask: DEFW 0x03ff
_setup_cursor: DEFB 0
_setup_room_editing: DEFB 0
_setup_edit_row: DEFB 0
_setup_port_text: DEFS 6, 0
_setup_timezone_text: DEFS 4, 0
_setup_config_dirty: DEFB 0
_setup_game_focus: DEFB 0
_setup_time_focus: DEFB 0
_setup_action_focus: DEFB 0
_netchesszx_mqtt_code: DEFS 17, 0
_netchesszx_direct_host: DEFS 16, 0
_netchesszx_board_theme_index: DEFB 0
_last_ip: DEFS 18, 0
_spectrum_overlay_context: DEFS 4, 0
_setup_choice: DEFS 7, 0
_setup_defined_mask: DEFW 0
_setup_edit_backup: DEFB "EVERY", 0, "12 SEC", 0
    DEFS 4, 0
_netchesszx_review_flags: DEFB 0
_netchesszx_review_every_x: DEFB 12 ^ 3
_edit_max: DEFB 0
_spectrum_gui_edit_show:
    ld a, h
    ld (last_edit_col), a
    ret
