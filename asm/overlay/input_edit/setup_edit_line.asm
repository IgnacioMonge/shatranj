SECTION code_user

PUBLIC _input_edit_setup_line_ovl
PUBLIC setup_edit_line_buf
PUBLIC setup_edit_line_buf_end

EXTERN _spectrum_info_line
EXTERN _setup_choice
EXTERN _setup_visible_mask
EXTERN _setup_room_editing
EXTERN _setup_edit_row
EXTERN _setup_cursor
EXTERN _setup_port_text
EXTERN _edit_max
EXTERN _netchesszx_mqtt_code
EXTERN _netchesszx_direct_host
EXTERN _last_ip
EXTERN _spectrum_gui_edit_show

INCLUDE "ui_layout.inc"
INCLUDE "asm/app/player_name_layout.inc"
IFDEF NETCHESSZX_SPECTRANEXT
INCLUDE "asm/app/overlay_layout.inc"
INCLUDE "asm/app/link_match_layout.inc"
ENDIF

ROW_TIME   EQU 4
ROW_COLOR  EQU 5
ROW_ACTION EQU 10
ROW_NAME   EQU 11

_input_edit_setup_line_ovl:
IFDEF NETCHESSZX_SPECTRANEXT
    ; Context byte 1: wait dots (0-3) after CODE ON while no code has come.
    inc de
    ld a, (de)
    ld (setup_edit_dots), a
    dec de
ENDIF
    ld a, (de)
    cp 0xff
    jr nz, setup_edit_line_one
    ld hl, (_setup_visible_mask)
    push hl
    bit 3, h
    call nz, setup_edit_line_name
    pop hl
    bit 2, l
    jr z, setup_edit_line_all_row_3
    push hl
    call setup_edit_line_row_2
    pop hl
setup_edit_line_all_row_3:
    bit 3, l
    call nz, setup_edit_line_row_3
    ld l, 1
    ret
setup_edit_line_one:
    cp ROW_NAME
    jr nz, setup_edit_line
    call setup_edit_line_name
    ld l, 1
    ret
setup_edit_line_row_2:
    ld a, 2
    jr setup_edit_line
setup_edit_line_row_3:
    ld a, 3
setup_edit_line:
    ld (setup_edit_row), a
    ld a, (_setup_choice + 1)
    or a
    jr z, setup_edit_direct
    ld a, 1
    ld (setup_edit_flags), a
    ld hl, _netchesszx_mqtt_code
    jr setup_edit_selected
setup_edit_direct:
IFDEF NETCHESSZX_SPECTRANEXT
    ; MATCH: CREATE shows whether the lobby asks for a joining code (one
    ; OFF/ON slot; ON registers the lobby from Setup and shows the code the
    ; controller picks); JOIN types the code of the host it will pick
    ; (empty for public hosts).
    ld a, (LINK_MATCH)
    or a
    jr z, setup_edit_ip
    ld a, (_setup_choice)
    or a
    jr nz, setup_edit_match_code
    xor a
    ld (setup_edit_flags), a
    ld (OVL_CONTEXT + 2), a
    ld a, (LINK_MATCH_CODE_ON)
    or a
    ld hl, setup_edit_code_off
    jp z, setup_edit_draw_line
    ; ON: the slot, then the lobby's code, or the resident's wait dots
    ; until the controller sends one.
    ld hl, setup_edit_code_on
    ld de, setup_edit_line_buf
    ld bc, 13
    ldir
    ex de, hl
    ld de, LINK_MATCH_CODE
    ld a, (de)
    or a
    jp nz, setup_edit_room_host
    ld a, (setup_edit_dots)
    and 3
    jr z, setup_edit_dots_done
    ld b, a
setup_edit_dots_loop:
    ld (hl), '.'
    inc hl
    djnz setup_edit_dots_loop
setup_edit_dots_done:
    ld (hl), 0
    jp setup_edit_draw
setup_edit_match_code:
    ld a, 4
    ld (setup_edit_flags), a
    ld hl, LINK_MATCH_CODE
    jr setup_edit_selected
setup_edit_ip:
ENDIF
    ld a, 8
    ld (setup_edit_flags), a
    ld a, (_setup_choice)
    or a
    jr nz, setup_edit_join_host
    ld hl, _last_ip
    jr setup_edit_selected
setup_edit_join_host:
    ld hl, _netchesszx_direct_host
setup_edit_selected:
    ld a, (_setup_room_editing)
    or a
    jr z, setup_edit_have_cursor
    ld a, (_setup_edit_row)
    ld c, a
    ld a, (setup_edit_row)
    cp c
    jr nz, setup_edit_have_cursor
    ld a, (setup_edit_flags)
    or 2
    ld (setup_edit_flags), a
setup_edit_have_cursor:
    push hl
    ld hl, setup_edit_line_buf
    ld a, (setup_edit_row)
    call setup_edit_screen_row
    ld (hl), a
    inc hl
    ld a, (setup_edit_flags)
    bit 0, a
    ld de, setup_edit_label_room
    jr nz, setup_edit_copy_label
    ld de, setup_edit_label_ip
IFDEF NETCHESSZX_SPECTRANEXT
    bit 2, a
    jr z, setup_edit_copy_label
    ld de, setup_edit_label_code
ENDIF
setup_edit_copy_label:
    ld b, 6
setup_edit_copy_label_loop:
    ld a, (de)
    ld (hl), a
    inc de
    inc hl
    djnz setup_edit_copy_label_loop
    pop de
    ld a, (setup_edit_flags)
    bit 3, a
    jr nz, setup_edit_direct_copy
    ld b, 0
setup_edit_copy_text_loop:
    ld a, b
    cp 6
    jr nc, setup_edit_after_text
    ld a, (de)
    or a
    jr z, setup_edit_after_text
    ld (hl), a
    inc de
    inc hl
    inc b
    jr setup_edit_copy_text_loop
setup_edit_after_text:
    ld a, (setup_edit_flags)
    bit 0, a
    jr z, setup_edit_terminate
    ld a, 6
    sub b
    jr z, setup_edit_room_gap
    ld b, a
setup_edit_room_pad:
    ld (hl), ' '
    inc hl
    djnz setup_edit_room_pad
setup_edit_room_gap:
    ld b, 4
setup_edit_room_gap_loop:
    ld (hl), ' '
    inc hl
    djnz setup_edit_room_gap_loop
    ; The room's second letter names its broker; none while it is typed.
    ld a, (_netchesszx_mqtt_code + 1)
    sub 'C'
    cp 3
    jr nc, setup_edit_terminate
    ld de, setup_edit_brokers
    or a
    jr z, setup_edit_room_host
    ld b, a
setup_edit_room_skip:
    ld a, (de)
    inc de
    or a
    jr nz, setup_edit_room_skip
    djnz setup_edit_room_skip
setup_edit_room_host:
    ld a, (de)
    ld (hl), a
    inc de
    inc hl
    or a
    jr nz, setup_edit_room_host
    jr setup_edit_draw
setup_edit_direct_copy:
    ld b, 0
    ld a, (de)
    or a
    jr nz, setup_edit_direct_ip
    ld (hl), '_'
    inc hl
    inc b
    jr setup_edit_direct_colon
setup_edit_direct_ip:
    ld a, (de)
    or a
    jr z, setup_edit_direct_colon
    ld (hl), a
    inc de
    inc hl
    inc b
    ld a, b
    cp 15
    jr c, setup_edit_direct_ip
setup_edit_direct_colon:
    ld a, 15
    sub b
    jr z, setup_edit_direct_colon_fixed
    ld b, a
setup_edit_direct_pad:
    ld (hl), ' '
    inc hl
    djnz setup_edit_direct_pad
setup_edit_direct_colon_fixed:
    ld (hl), ':'
    inc hl
    ld de, _setup_port_text
setup_edit_direct_port:
    ld a, (de)
    or a
    jr z, setup_edit_terminate
    ld (hl), a
    inc de
    inc hl
    jr setup_edit_direct_port
setup_edit_terminate:
    ld (hl), 0
setup_edit_draw:
    ld hl, setup_edit_line_buf
IFDEF NETCHESSZX_SPECTRANEXT
setup_edit_draw_line:
ENDIF
    call _spectrum_info_line
    ld a, (setup_edit_flags)
    bit 1, a
    jr z, setup_edit_done
    ld a, (setup_edit_row)
    call setup_edit_screen_row
    ld l, a
    ld h, 43
    ld a, (setup_edit_flags)
    bit 0, a
    jr nz, setup_edit_room_cursor
    bit 3, a
    jr z, setup_edit_show
    ld a, (_edit_max)
    cp 5
    jr nz, setup_edit_show
    ld h, 59
    jr setup_edit_show
setup_edit_room_cursor:
    ; The field starts at the broker letter, after the fixed N.
    ld h, 44
setup_edit_show:
    call _spectrum_gui_edit_show
setup_edit_done:
    ld l, 1
    ret

; A = logical row (never GAME). Returns its screen row: PORT (3) shares the
; endpoint's line, and SCREEN_ROW_BASE puts LINK (1) on GAME's.
setup_edit_screen_row:
    cp ROW_ACTION
    jr z, setup_edit_screen_row_action
    cp ROW_TIME
    jr z, setup_edit_screen_row_time
    cp 3
    jr nz, setup_edit_screen_row_normal
    dec a
setup_edit_screen_row_normal:
    ld e, a
    cp ROW_COLOR
    ld a, e
    jr c, setup_edit_screen_row_base
    add a, NETCHESSZX_SETUP_GAME_ROW_OFFSET
setup_edit_screen_row_base:
    add a, NETCHESSZX_SETUP_SCREEN_ROW_BASE
    ret
setup_edit_screen_row_time:
    ld a, NETCHESSZX_SETUP_SCREEN_ROW_TIME
    ret
setup_edit_screen_row_action:
    ld a, NETCHESSZX_SETUP_SCREEN_ROW_ACTION
    ret

; "NAME  <name>" on its row, and the edit cursor while NAME is edited.
setup_edit_line_name:
    ld de, setup_edit_line_buf
    ld hl, setup_edit_label_name
    ld bc, 7
    ldir
    ld hl, PLAYER_NAME
setup_edit_name_copy:
    ld a, (hl)
    ld (de), a
    inc hl
    inc de
    or a
    jr nz, setup_edit_name_copy
    ; The line owns NAME's focus marker, as TIME's does: MENU_CONFIG paints
    ; the same glyph cell, but every full redraw of this line erases it.
    ; Editing NAME shows the blinking cursor instead.
    ld a, (_setup_room_editing)
    or a
    jr z, setup_edit_name_marker
    ld a, (_setup_edit_row)
    cp ROW_NAME
    jr z, setup_edit_name_cursor
setup_edit_name_marker:
    ld a, (_setup_cursor)
    cp ROW_NAME
    jr nz, setup_edit_name_draw
    ld a, NETCHESSZX_SETUP_CURSOR_GLYPH
    ld (setup_edit_line_buf + NETCHESSZX_SETUP_NAME_MARKER_INDEX), a
setup_edit_name_draw:
    ld hl, setup_edit_line_buf
    jp _spectrum_info_line
setup_edit_name_cursor:
    ld hl, setup_edit_line_buf
    call _spectrum_info_line
    ld hl, (NETCHESSZX_SETUP_NAME_VALUE_COL << 8) | NETCHESSZX_SETUP_SCREEN_ROW_NAME
    jp _spectrum_gui_edit_show

setup_edit_label_room:
    DEFB "ROOM  "
setup_edit_label_ip:
    DEFB "IP    "
setup_edit_label_name:
    DEFB NETCHESSZX_SETUP_SCREEN_ROW_NAME, "NAME  "
; Room letters C, D and E (docs/wire-contract.md).
setup_edit_brokers:
    DEFB "HIVEMQ", 0, "MOSQUITTO", 0, "EMQX", 0
IFDEF NETCHESSZX_SPECTRANEXT
setup_edit_code_off:
    DEFB NETCHESSZX_SETUP_SCREEN_ROW_ENDPOINT, "CODE  OFF", 0
setup_edit_code_on:
    DEFB NETCHESSZX_SETUP_SCREEN_ROW_ENDPOINT, "CODE  ON    "
setup_edit_label_code:
    DEFB "CODE  "
ENDIF
setup_edit_row:
    DEFB 0
setup_edit_flags:
    DEFB 0
IFDEF NETCHESSZX_SPECTRANEXT
setup_edit_dots:
    DEFB 0
ENDIF
setup_edit_line_buf:
    ; Row + "IP    " + 15-char host + ':' + 5-char port + NUL.
    DEFS 29
setup_edit_line_buf_end:
