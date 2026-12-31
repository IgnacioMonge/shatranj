SECTION code_user

INCLUDE "ui_layout.inc"
INCLUDE "asm/app/board3d_caps.inc"

IFDEF NETCHESSZX_NEXT
INCLUDE "assets/next/theme_constants.asm"
ENDIF

PUBLIC _menu_config_run_ovl_entry
PUBLIC _menu_config_paint_attrs_ovl_entry
PUBLIC _menu_config_validate_ip_ovl_entry
PUBLIC _menu_config_edit_line_ovl_entry
PUBLIC _menu_config_render_ovl_entry
PUBLIC _menu_config_nav_ovl_entry

EXTERN _spectrum_info_line
EXTERN _spectrum_frame_wait
EXTERN _spectrum_uart_background_pump
IFDEF NETCHESSZX_NEXT_BANKING
EXTERN font_packed, font_lut
ELSE
EXTERN font_scanline, tmp_scan
ENDIF
IFDEF NETCHESSZX_CLASSIC_BOOT
DEFINE MC_RESIDENT_CLEAR
ENDIF
IFDEF NETCHESSZX_SPECTRANEXT
DEFINE MC_RESIDENT_CLEAR
ENDIF
IFDEF MC_RESIDENT_CLEAR
EXTERN clear_right_text_row
EXTERN _spectrum_info_clear_tail
ENDIF
IFDEF MC_RESIDENT_CLEAR
EXTERN clear_right_panel_rows
EXTERN draw_ikkle_inline
EXTERN draw_right_hline
EXTERN game_setup_msg
EXTERN session_setup_msg
ELSE
EXTERN _spectrum_info_show_game_setup
EXTERN _spectrum_info_show_setup
ENDIF
IFDEF NETCHESSZX_CLASSIC_BOOT
; The cold block (mc_cold_load) comes from the DAT or the 128K bank cache.
EXTERN ovl_dat_read
EXTERN ovl_bank_copy
EXTERN ovl_piece_cache_ready
INCLUDE "asm/esxdos/classic_bank_layout.inc"
ENDIF
EXTERN _spectrum_overlay_context
EXTERN _setup_choice
EXTERN _setup_focus_choice
EXTERN _setup_focus_board_theme
EXTERN _setup_game_focus
EXTERN _setup_visible_mask
EXTERN _setup_defined_mask
EXTERN _setup_cursor
EXTERN _setup_config_dirty
EXTERN _setup_action_focus
EXTERN _setup_room_editing
EXTERN _setup_edit_row
EXTERN _netchesszx_direct_host
EXTERN _netchesszx_review_flags
EXTERN _netchesszx_review_every_x
EXTERN _spectrum_append_u16
EXTERN _setup_edit_backup
EXTERN _last_ip
EXTERN _netchesszx_cpu_level

INCLUDE "asm/app/setup_rows_layout.inc"
IFDEF NETCHESSZX_BOARD_3D
EXTERN _spectrum_next_3d_start_view
ENDIF
; Rows whose value is one resident byte: SOUND.
IFDEF NETCHESSZX_SETUP_AUDIO
EXTERN _netchesszx_audio_mute
ENDIF
SETUP_CLEAR_ENDPOINT EQU 0xfe
SETUP_CLEAR_REVIEW EQU 0xfd
INCLUDE "asm/app/overlay_layout.inc"
CTX_KEY         EQU OVL_CONTEXT
CTX_FORCE_LO    EQU OVL_CONTEXT + 1
CTX_CLEAR_FROM  EQU OVL_CONTEXT + 3
CTX_NOTICE      EQU OVL_CONTEXT + 5
CTX_FLAGS       EQU OVL_CONTEXT + 6
PAINT_MASK_ALL EQU 0x3bff
; GAME: REVIEW (defined-mask bit 12, bit 4 of its high byte) puts LIST in
; LINK's slot and AUTO, EVERY, NOTES and INFO on TIME's row, which
; _setup_action_focus (0-3) walks; netchesszx_review_flags holds LIST in
; bits 0-1, AUTO in bit 2.
REVIEW_CHOSEN   EQU 4
REVIEW_AUTO     EQU 0x04
REVIEW_EVERY_BIAS EQU 3
; Option entries' choice: bit 7 VIEW; bit 6 not under REVIEW; bit 5 only
; under REVIEW, with the option's focus in bits 3-4 and its review-flag
; shift in bits 0-2; 6 SOUND; 7 LEVEL; 8 ENGINE, always its first value; else
; the _setup_choice index.
MC_VIEW_CHOICE  EQU 0x80
MC_AUDIO_CHOICE EQU 6
MC_LEVEL_CHOICE EQU 7
MC_ENGINE_CHOICE EQU 8
MC_THINK_CHOICE EQU 9           ; GAME: CPU's THINK, in LINK's entry
COMPUTER_CHOSEN EQU 6
MC_NOT_REVIEW   EQU 0x40
MC_REVIEW_ONLY  EQU 0x20
MC_LINK_CHOICE  EQU MC_NOT_REVIEW | 1

INCLUDE "asm/app/player_name_layout.inc"
IFDEF NETCHESSZX_SPECTRANEXT
INCLUDE "asm/app/link_match_layout.inc"
EXTERN _spectrum_gui_notify_persistent
ENDIF
KEY_UP          EQU 0x81
KEY_DOWN        EQU 0x82
FLAG_PAINT      EQU 0x02
FLAG_TIME_UI    EQU 0x10
FLAG_ACTION_UI  EQU 0x20

    DEFB 6
    DW _menu_config_run_ovl_entry
    DW _menu_config_paint_attrs_ovl_entry
    DW _menu_config_validate_ip_ovl_entry
    DW _menu_config_edit_line_ovl_entry
    DW _menu_config_render_ovl_entry
    DW _menu_config_nav_ovl_entry

_menu_config_render_ovl_entry:
IFDEF NETCHESSZX_CLASSIC_BOOT
    call mc_cold_load
ENDIF
    push de
    call mc_review_every
    pop de
    ld a, (_setup_cursor)
    call setup_row_shown
    jr nz, menu_config_render_cursor_ready
    xor a
    ld (_setup_cursor), a
menu_config_render_cursor_ready:
IFDEF NETCHESSZX_CLASSIC_BOOT
    ; A cold load spends the entry's DE, which is the context.
    ld de, _spectrum_overlay_context + 2
ELSE
    inc de
    inc de
ENDIF
    ld a, (de)
    or a
    jr z, menu_config_render_incremental
    ; A full render marks every visible row dirty.
    call _spectrum_info_show_setup
    ld hl, (_setup_visible_mask)
    jr menu_config_render_store
menu_config_render_incremental:
    inc de
    ld a, (de)
    cp SETUP_CLEAR_ENDPOINT
    jr nz, menu_config_render_incremental_normal
    ; CONNECTION rows only. Skip the GAME SETUP header and NOTAT..HINTS.
    ; Do not merge CTX force into dirty: render_apply would redraw the
    ; header. CTX carries COLOR's bit when JOIN hides it or CREATE shows
    ; it: its line, NOTAT's too, then reprints (mc_pair); a COLOR that goes
    ; clears it first, attributes included.
    ld a, (_setup_visible_mask)
    ld c, a
    and 0x0c
    ld l, a
    ld h, 0
    ld (menu_config_render_dirty), hl
    ld a, (_spectrum_overlay_context)
    and 1 << ROW_COLOR
    jr z, menu_config_endpoint_text
    or l
    ld l, a
    bit ROW_COLOR, c
    jr nz, menu_config_endpoint_text
    push hl
    ld a, NETCHESSZX_SETUP_SCREEN_ROW_COLOR
    call menu_config_clear_row
    pop hl
menu_config_endpoint_text:
    ld (mc_text_mask), hl
    ld hl, (menu_config_render_dirty)
    jr menu_config_render_apply
menu_config_render_incremental_normal:
    cp SETUP_CLEAR_REVIEW
    jp z, menu_config_render_review
    cp 0xff
    jr z, menu_config_render_force
    cp ROW_ACTION
    jr nz, menu_config_render_clear_normal
    ld a, NETCHESSZX_SETUP_CLEAR_ACTION_FROM - 1
    jr menu_config_render_clear
menu_config_render_clear_normal:
    cp ROW_TIME + 1
    jr nc, menu_config_render_clear_game
    ; CONNECTION rows go two to a line (GAME+LINK, IP+PORT, then TIME): a
    ; pair's first row clears from its own line, the second from the line
    ; below, so LINK keeps GAME's line. (A + 3) / 2 - 1 = (A + 1) / 2: the
    ; ADD clears carry.
    add a, 1
    rra
    jr menu_config_render_clear
menu_config_render_clear_game:
    add a, NETCHESSZX_SETUP_GAME_ROW_OFFSET - 1
menu_config_render_clear:
    ld l, a
    call menu_config_clear_tail
menu_config_render_force:
    ld hl, (_spectrum_overlay_context)
    ld de, (_setup_visible_mask)
    ld a, l
    and e
    ld l, a
    ld a, h
    and d
    ld h, a
menu_config_render_store:
    ld (menu_config_render_dirty), hl
menu_config_render_apply:
    ; Option rows print with their attributes (menu_config_paint_options).
    ; NOTAT (bit 6), GAME SETUP's first row in every game, redraws its
    ; header; BOARD (bit 7) its swatch line.
    ld a, l
    push af
    bit ROW_NOTATION, a
    call nz, _spectrum_info_show_game_setup
    pop af
    rla
    jr nc, menu_config_render_no_board
    ; Paint swatch attrs before pixels so swatches never flash white; the
    ; trailing paint pass restores the focus marker and scan-7 underline.
    call menu_config_paint_board_attrs
    ld hl, menu_config_line_board
    call _spectrum_info_line
menu_config_render_no_board:
    ld hl, (menu_config_render_dirty)
    ld a, (_spectrum_overlay_context + 3)
    cp SETUP_CLEAR_ENDPOINT
    jr z, menu_config_render_endpoint_attrs
    cp SETUP_CLEAR_REVIEW
    jr nz, menu_config_render_text_mask
    ; Entering or leaving REVIEW reprints VIEW/SOUND (SOUND toggles OFF)
    ; and NOTAT without redrawing the GAME SETUP header.
    set ROW_NOTATION, l
menu_config_render_text_mask:
    ld (mc_text_mask), hl
    jr menu_config_paint_attrs_masked
menu_config_render_endpoint_attrs:
    ; CONNECTION-only dirty (ENDPOINT): keep GAME SETUP attrs, including
    ; BOARD swatches, on screen. COLOR attrs follow visibility; a reprinted
    ; NOTAT line gets its own back.
    ld a, (_setup_visible_mask)
    and 1 << ROW_COLOR
    ld hl, (mc_text_mask)
    or l
    or 3
    ld l, a
    jr menu_config_paint_attrs_masked

; L = first line - 1. Clears the info panel's lines from there to the
; notice; Classic runs the same loop resident (_spectrum_info_clear_tail).
ASSERT NETCHESSZX_SETUP_CLEAR_TAIL_ROW_OFFSET + 1 == NETCHESSZX_INFO_SETUP_LINE_BASE_ROW
ASSERT NETCHESSZX_SETUP_CLEAR_LIMIT_ROW == NETCHESSZX_INFO_PANEL_CLEAR_LIMIT_ROW
IFDEF MC_RESIDENT_CLEAR
DEFC menu_config_clear_tail = _spectrum_info_clear_tail
; A = line: pixels and ATTR_TEXT over the panel's 14 cells.
DEFC menu_config_clear_row = clear_right_text_row
ELSE
menu_config_clear_tail:
    ld a, l
    add a, NETCHESSZX_INFO_SETUP_LINE_BASE_ROW
menu_config_clear_tail_loop:
    cp NETCHESSZX_INFO_PANEL_CLEAR_LIMIT_ROW
    ret nc
    push af
    call menu_config_clear_row
    pop af
    inc a
    jr menu_config_clear_tail_loop

menu_config_clear_row:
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
    ld b, NETCHESSZX_CHAR_SCANLINES
menu_config_clear_pixels:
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
    djnz menu_config_clear_pixels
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
ENDIF

_menu_config_paint_attrs_ovl_entry:
IFDEF NETCHESSZX_CLASSIC_BOOT
    call mc_cold_load
ENDIF
    call mc_review_every
    ld hl, (CTX_FORCE_LO)
    ld a, h
    or l
    jr nz, menu_config_paint_entry_masked
    ld hl, PAINT_MASK_ALL
menu_config_paint_entry_masked:
    ; After a step: lines follow the marked rows. ENTER/SPACE moved the
    ; cursor's value forward: it rolls instead (mc_key 1).
    ld (mc_text_mask), hl
    ld a, (CTX_KEY)
    cp 13
    jr z, menu_config_paint_roll
    cp 32
    jr z, menu_config_paint_roll
    ; 2: arrows only move focus; 0: explicit ordinary text repaint.
    rlca
    sbc a, a
    and 2
    jr menu_config_paint_go
menu_config_paint_roll:
    ld a, 1
    jr menu_config_paint_go
menu_config_paint_attrs_masked:
    xor a
menu_config_paint_go:
    ld (mc_key), a
    ld (menu_config_paint_mask), hl
    call menu_config_paint_options
    ld a, (menu_config_paint_mask)
    bit 2, a
    call nz, menu_config_paint_room_attrs
    ld a, (menu_config_paint_mask)
    bit 3, a
    call nz, menu_config_paint_mqtt_attrs
    ld a, (menu_config_paint_mask)
    bit 7, a
    call nz, menu_config_paint_board_attrs
    ld a, (menu_config_paint_mask + 1)
    bit 3, a
    call nz, menu_config_paint_name_attrs
IFDEF NETCHESSZX_SPECTRANEXT
    ld a, (LINK_MATCH_OK)
    or a
    jr nz, menu_config_notice_done
    ld a, (_setup_cursor)
    dec a                   ; LINK row (LIST's under REVIEW, CPU's THINK)
    jr nz, menu_config_notice_done
    ld a, (_setup_defined_mask + 1)
    and (1 << REVIEW_CHOSEN) | (1 << COMPUTER_CHOSEN)
    jr nz, menu_config_notice_done
    ld hl, menu_config_firmware_notice
    call _spectrum_gui_notify_persistent
menu_config_notice_done:
ENDIF
    ld l, 1
    ret

IFDEF NETCHESSZX_SPECTRANEXT
menu_config_firmware_notice:
    DEFB "MATCH NEEDS FIRMWARE 1.2+", 0
ENDIF

_menu_config_nav_ovl_entry:
    xor a
    ld hl, CTX_FORCE_LO
    ld b, 6
menu_config_nav_clear_loop:
    ld (hl), a
    inc hl
    djnz menu_config_nav_clear_loop
    dec a
    ld (CTX_CLEAR_FROM), a
    ; UP steps back (A = 0), DOWN forward (A = 1); other keys change nothing.
    ld a, (CTX_KEY)
    sub KEY_UP
    jr z, menu_config_nav_go
    dec a
    jr nz, menu_config_nav_done
    inc a
ASSERT KEY_DOWN == KEY_UP + 1
menu_config_nav_go:
    ld b, a
    ld a, (_setup_cursor)
    push af                 ; the row being left
    cp ROW_TIME
    jr nz, menu_config_nav_step
    ld a, (_setup_defined_mask + 1)
    bit REVIEW_CHOSEN, a
    jr z, menu_config_nav_step
    ; REVIEW's options in reading order: AUTO, EVERY (only while AUTO is
    ; on), NOTES, INFO; past either end the cursor leaves TIME's row.
    ld hl, _setup_action_focus
    ld a, b
    add a, a
    dec a
    ld c, a
    ld a, (hl)
menu_config_nav_option:
    add a, c
    cp 4
    jr nc, menu_config_nav_step
    ld (hl), a
    dec a
    jr nz, menu_config_nav_paint
    ld a, (_netchesszx_review_flags)
    and REVIEW_AUTO
    ld a, (hl)
    jr z, menu_config_nav_option
    jr menu_config_nav_paint
menu_config_nav_step:
    ld a, b
    call setup_row_step
    ld hl, _setup_cursor
    cp (hl)
    jr nz, menu_config_nav_moved
    pop af
    jr menu_config_nav_done
menu_config_nav_moved:
    ld (hl), a
    ; Arriving on TIME's row: REVIEW's options start from AUTO going down
    ; (D = 1), from INFO going up (unused outside REVIEW).
    cp ROW_TIME
    jr nz, menu_config_nav_action
    ld a, d
    dec a
    and 3
    jr menu_config_nav_focus
menu_config_nav_action:
    cp ROW_ACTION
    jr nz, menu_config_nav_paint
    ld a, (_setup_config_dirty)
    xor 1
    inc a
menu_config_nav_focus:
    ld (_setup_action_focus), a
menu_config_nav_paint:
    pop af
    push af
    call menu_config_nav_mark_row
    pop af
    cp ROW_BOARD
    jr nz, menu_config_nav_mark_next
    ld a, (_setup_game_focus)
    ld (_setup_focus_board_theme), a
menu_config_nav_mark_next:
    ld a, (_setup_cursor)
    call menu_config_nav_mark_row
IFDEF NETCHESSZX_SPECTRANEXT
    ; Entering/leaving LINK refreshes the hint only on unsupported firmware.
    ld a, (LINK_MATCH_OK)
    or a
    jr nz, menu_config_nav_done
    ld a, (CTX_FORCE_LO)
    and 2
    jr z, menu_config_nav_done
    ld a, (_setup_cursor)
    dec a
    jr z, menu_config_nav_notice
    ld a, 1                 ; NOTICE_SELECT
menu_config_nav_notice:
    ld (CTX_NOTICE), a
ENDIF
menu_config_nav_done:
    ld l, 1
    ret

menu_config_nav_mark_row:
    push af
    call setup_row_bit_bc
    ld hl, CTX_FORCE_LO
    ld a, (hl)
    or c
    ld (hl), a
    inc hl
    ld a, (hl)
    or b
    ld (hl), a
    pop af
    ; TIME's row also carries REVIEW's options, which this overlay paints.
    ld d, FLAG_TIME_UI | FLAG_PAINT
    cp ROW_TIME
    jr z, menu_config_nav_mark_flag
    ld d, FLAG_ACTION_UI
    cp ROW_ACTION
    jr z, menu_config_nav_mark_flag
    ld d, FLAG_PAINT
menu_config_nav_mark_flag:
    ld a, (CTX_FLAGS)
    or d
    ld (CTX_FLAGS), a
    ret

IFDEF NETCHESSZX_CLASSIC_BOOT
EXTERN setup_row_step, setup_row_shown, setup_row_bit_bc, setup_row_mask_has_bc
ELSE
INCLUDE "asm/app/setup_rows.inc"
ENDIF

menu_config_header_span:
    ld a, NETCHESSZX_ATTR_SETUP_HEADER
    jp menu_config_attr_span

; A = defined bit, C = setup row. D=1 if defined and not being edited.
; B (span width) and HL are preserved; E is scratch.
menu_config_text_selected_hi:
    push hl
    ld hl, _setup_defined_mask + 1
    jr menu_config_text_selected_go
menu_config_text_selected:
    push hl
    ld hl, _setup_defined_mask
menu_config_text_selected_go:
    ld e, a
    ld d, 0
    ld a, (_setup_room_editing)
    or a
    jr z, menu_config_text_selected_def
    ld a, (_setup_edit_row)
    cp c
    jr z, menu_config_text_selected_done
menu_config_text_selected_def:
    ld a, (hl)
    and e
    jr z, menu_config_text_selected_done
    inc d
menu_config_text_selected_done:
    pop hl
    ret

menu_config_paint_room_attrs:
    ld a, (_setup_visible_mask)
    bit 2, a
    ret z
    ld hl, NETCHESSZX_SETUP_ROOM_LABEL_ATTR
    ld de, NETCHESSZX_SETUP_ROOM_VALUE_ATTR
    push de
    ld b, NETCHESSZX_SETUP_ROOM_HEADER_WIDTH
    call menu_config_header_span
    pop hl
    ld a, (_setup_choice + 1)
    or a
    jr nz, menu_config_room_mqtt
IFDEF NETCHESSZX_SPECTRANEXT
    ld a, (LINK_MATCH)
    or a
    jr nz, menu_config_room_match
ENDIF
    ; DIRECT keeps IP and PORT as independent controls. The 4-pixel shift
    ; puts ':' and PORT[0] in one ULA cell, so PORT's span owns that cell
    ; and ':' inherits PORT's colour. IP never paints into PORT's cell.
    ; Paint the active IP span with its focus/marker once, then clear only
    ; the trailing cells unfocused so the marker and active attrs never blink.
    ld a, 4
    ld c, 2
    call menu_config_text_selected
    call menu_config_focus_box
    call menu_config_direct_ip_width
    ld b, a
    push af
    call menu_config_option_span
    pop af
    sub NETCHESSZX_SETUP_DIRECT_IP_MAX_ATTRS
    ret z
    neg
    ld b, a
    ld e, 0
    jp menu_config_option_ink
menu_config_room_mqtt:
    ld b, NETCHESSZX_SETUP_MQTT_ROOM_ATTRS
    ld a, 4
    ld c, 2
    call menu_config_text_selected
menu_config_room_focus:
    call menu_config_focus_box
    jp menu_config_option_span

IFDEF NETCHESSZX_SPECTRANEXT
; MATCH's CODE row: CREATE's OFF/ON slot and JOIN's typed code share the
; three cells DIRECT's IP starts in; the three after them hold CREATE's
; lobby code (or its wait dots) in the read-only cyan of the other fixed
; values (blank for OFF and JOIN). The row end is left alone: DIRECT's
; PORT cells differ in ink only, invisible once blank.
menu_config_room_match:
    ld a, 4
    ld c, 2
    call menu_config_text_selected
    call menu_config_focus_box
    ld b, 3
    call menu_config_option_span
    ld de, 0x0100
    ld b, 3
    jp menu_config_option_span

ENDIF

menu_config_direct_ip_width:
    push hl
    ld hl, _last_ip
    ld a, (_setup_choice)
    or a
    jr z, menu_config_direct_ip_count
    ld hl, _netchesszx_direct_host
menu_config_direct_ip_count:
    call menu_config_text_width
    pop hl
    cp NETCHESSZX_SETUP_DIRECT_IP_MAX_ATTRS + 1
    ret c
    ld a, NETCHESSZX_SETUP_DIRECT_IP_MAX_ATTRS
    ret

; NAME label, then its value span sized to the name like the DIRECT IP.
menu_config_paint_name_attrs:
    ld a, (_setup_visible_mask + 1)
    bit 3, a
    ret z
    ld hl, NETCHESSZX_SETUP_NAME_LABEL_ATTR
    ld b, NETCHESSZX_SETUP_NAME_HEADER_WIDTH
    call menu_config_header_span
    ld a, 8
    ld c, ROW_NAME
    call menu_config_text_selected_hi
    call menu_config_focus_box
    ; Cells = (length + 2) / 2: the name starts on a cell's right nibble,
    ; and an empty name still owns the one cell of its cursor.
    push hl
    ld hl, PLAYER_NAME
    call menu_config_text_width
    pop hl
    jp menu_config_option_span

; HL = text. Its shifted value occupies (length + 2) / 2 cells, at least 1.
menu_config_text_width:
    ld b, 2
    xor a
menu_config_name_length:
    cp (hl)
    jr z, menu_config_name_length_done
    inc hl
    inc b
    jr menu_config_name_length
menu_config_name_length_done:
    srl b
    ld a, b
    ret

menu_config_paint_mqtt_attrs:
    ld a, (_setup_visible_mask)
    bit 2, a
    ret z
    ld a, (_setup_choice + 1)
    or a
    jr z, menu_config_port_attrs
    ; The broker starts at attr 26 after the 4-pixel value shift: ROOM's
    ; second control, as PORT is IP's.
    ld hl, NETCHESSZX_SETUP_MQTT_JOIN_ATTR
    ld b, NETCHESSZX_SETUP_MQTT_JOIN_ATTRS
    ld a, 8
    ld c, 3
    call menu_config_text_selected
    jr menu_config_room_focus
menu_config_port_attrs:
    ld a, (_setup_visible_mask)
    bit 3, a
    ret z
IFDEF NETCHESSZX_SPECTRANEXT
    ; MATCH has no PORT; its marker would cut into the fixed answer.
    ld a, (LINK_MATCH)
    or a
    ret nz
ENDIF
    ; Colon plus five port digits occupy attrs 29-31 (':' shares PORT[0]'s
    ; cell and therefore PORT's colour). All five digits stay on-screen.
    ld hl, NETCHESSZX_SETUP_PORT_ATTR
    ld b, NETCHESSZX_SETUP_PORT_ATTRS
    ld a, 8
    ld c, 3
    call menu_config_text_selected
    call menu_config_focus_box
    ld a, e
    or a
    jr z, menu_config_port_unfocused
    ; PORT's marker replaces ':' while focused.
    push hl
    ld hl, NETCHESSZX_SETUP_PORT_MARKER_TOP
    res 7, (hl)
    ld h, NETCHESSZX_SETUP_PORT_MARKER_BOTTOM_PAGE
    res 7, (hl)
    pop hl
    jp menu_config_option_span
menu_config_port_unfocused:
    call menu_config_option_span
    ; Restore ':' after removing the PORT marker.
    ld hl, NETCHESSZX_SETUP_PORT_MARKER_TOP
    set 7, (hl)
    ld h, NETCHESSZX_SETUP_PORT_MARKER_BOTTOM_PAGE
    set 7, (hl)
    ret

; C = setup row. Sets E if the cursor is on that row and it is not being edited.
menu_config_focus_box:
    ld e, 0
    ld a, (_setup_room_editing)
    or a
    jr z, menu_config_focus_box_cursor
    ld a, (_setup_edit_row)
    cp c
    ret z
menu_config_focus_box_cursor:
    ld a, (_setup_cursor)
    cp c
    ret nz
    inc e
    ret

menu_config_paint_board_attrs:
    ld a, (_setup_visible_mask)
    rlca
    ret nc
    ld hl, NETCHESSZX_SETUP_BOARD_ATTR
    ld b, NETCHESSZX_SETUP_BOARD_HEADER_WIDTH
    call menu_config_header_span
    ld a, (_setup_cursor)
    cp ROW_BOARD
    ld b, 0
    jr z, menu_config_board_theme
    ld a, (_setup_defined_mask)
    rlca
    ld l, 0xff
    jr nc, menu_config_board_swatches_go
    ld b, 5
menu_config_board_theme:
    ld a, (_setup_focus_board_theme)
    add a, b
    ld l, a
menu_config_board_swatches_go:
; Swatches read the per-platform theme attrs straight from the resident DAT.
; Next replaces only wood with its dedicated ULA+ group-3 colour pair.
IFDEF NETCHESSZX_NEXT_BANKING
menu_config_dat_light_attrs EQU 0x3500 + 771
ELSE
menu_config_dat_light_attrs EQU 0x6001 + 737
ENDIF

menu_config_board_swatches:
    ld c, l
    ld hl, NETCHESSZX_SETUP_BOARD_SWATCH_ATTR
    ld b, 0
    ld de, menu_config_dat_light_attrs
menu_config_board_swatch_loop:
    ld a, (de)
    push de
    call menu_config_board_swatch
    pop de
    inc de
    inc b
    ld a, b
    cp NETCHESSZX_SETUP_BOARD_SWATCH_COUNT
    jr nz, menu_config_board_swatch_loop
    ret
menu_config_board_swatch:
IFDEF NETCHESSZX_NEXT
    cp NEXT_BOARD_WOOD_ATTR
    jr nz, menu_config_board_swatch_attr_ready
    ld a, NEXT_BOARD_WOOD_SWATCH_ATTR
menu_config_board_swatch_attr_ready:
ENDIF
    push af
    ld e, 0
    ld a, c
    cp b
    jr nz, menu_config_board_swatch_marker
    inc e
menu_config_board_swatch_marker:
    call menu_config_option_marker
    pop af
    ld e, a
    ld a, c
    cp b
    ld a, e
    jr z, menu_config_board_swatch_focus
    ld a, b
    add a, 5
    cp c
    ld a, e
    jr nz, menu_config_board_swatch_store
menu_config_board_swatch_focus:
IFDEF NETCHESSZX_NEXT
    ; Keep the ULA+ palette group selected by the theme attribute.
ELSE
    or NETCHESSZX_SETUP_BOARD_SWATCH_FOCUS_BIT
ENDIF
menu_config_board_swatch_store:
    ld (hl), a
    inc hl
    ld (hl), NETCHESSZX_ATTR_TEXT
    inc hl
    ; Keep the original 4-pixel bar under the chip as a second focus cue.
    ld a, b
    add a, a
    add a, NETCHESSZX_SETUP_BOARD_SWATCH_BAR_COL
    ld e, a
    ld d, NETCHESSZX_SETUP_BOARD_SWATCH_BAR_PAGE
    ld a, c
    cp b
    ld a, NETCHESSZX_SETUP_BOARD_SWATCH_BAR_ON
    jr z, menu_config_board_swatch_bar
    xor a
menu_config_board_swatch_bar:
    ld (de), a
    ret


menu_config_option_span:
    call menu_config_option_marker
menu_config_option_ink:
    ld a, e
    or a
    jr z, menu_config_option_not_focused
    ; Ink-only focus: ULA cells are 8 pixels and the font is 4, so a paper
    ; box always spills into the neighbouring glyph. Bright ink on black
    ; paper leaves padding spaces invisible.
    ld a, d
    or a
    ld a, NETCHESSZX_ATTR_SETUP_FOCUS
    jr z, menu_config_attr_span
    dec a
    jr menu_config_attr_span
menu_config_option_not_focused:
    ld a, d
    or a
    ld a, NETCHESSZX_ATTR_SETUP_SELECTED
    jr nz, menu_config_attr_span
    ld a, NETCHESSZX_ATTR_TEXT
menu_config_attr_span:
    ld (hl), a
    inc hl
    djnz menu_config_attr_span
    ret

; HL = first option attribute cell. E != 0 only for the focused option.
; Rows SHIFT_FIRST..SHIFT_LIMIT-1 print 4 pixels left: there the marker is
; the previous cell's right nibble, and that cell takes its colour. Keeps
; BC, DE, HL.
menu_config_option_marker:
    push bc
    push de
    push hl
    call menu_config_marker_locate
    ld a, c
    and NETCHESSZX_ATTR_SETUP_HEADER ^ NETCHESSZX_ATTR_SETUP_FOCUS
    xor NETCHESSZX_ATTR_SETUP_HEADER
    ld (hl), a
    jr menu_config_marker_draw

menu_config_option_marker_pixels:
    push bc
    push de
    push hl
    call menu_config_marker_locate
    jr menu_config_marker_draw

menu_config_marker_locate:
    ; C = 0xff for the focused option, else 0.
    xor a
    sub e
    sbc a, a
    ld c, a
    push hl
    ; Adding the width to HL - limit wraps exactly in [first, limit).
    ; Subtract positively so the immediate stays below the CPU borrowed window.
    ld de, 0x5800 + NETCHESSZX_SETUP_SHIFT_LIMIT_ROW * 32
    or a
    sbc hl, de
    ld de, (NETCHESSZX_SETUP_SHIFT_LIMIT_ROW - NETCHESSZX_SETUP_SHIFT_FIRST_ROW) * 32
    add hl, de
    pop hl
    ld de, menu_config_marker_left
    ret nc
    dec hl
    ld de, menu_config_marker_right
    ret

menu_config_marker_draw:
    ; The cell's pixels share its attribute's L; H = 0x40 | (row & 0x18).
    ; The glyph starts on scanline 2.
    ld a, h
    and 3
    rlca
    rlca
    rlca
    or 0x42
    ld h, a
    ex de, hl
    ld b, menu_config_marker_right - menu_config_marker_left
menu_config_marker_scan:
    ; Focused: screen | glyph. Otherwise: screen & ~glyph.
    ld a, (de)
    xor c
    and (hl)
    ex de, hl
    xor (hl)
    ld (hl), a
    ex de, hl
    inc hl
    inc d
    djnz menu_config_marker_scan
    pop hl
    pop de
    pop bc
    ret

; Classic keeps the data RENDER and PAINT read (to mc_cold_end) in the
; MOVE_LOG/CHAT_LOG arena: Setup never shows the logs, and the arena is
; zeroed on every Setup entry and after every study (spectrum_gui_reset_logs).
; The block is linked at the arena and shipped in the DAT and the 128K cache.
IFDEF NETCHESSZX_CLASSIC_BOOT
SECTION mc_cold
ORG classic_menu_cold_arena
mc_cold_start:
ENDIF
; A 4x4 glyph on scanlines 2-5: the cell's other scanlines stay blank.
menu_config_marker_left:
    DEFB 0x40, 0x20, 0x20, 0x40
menu_config_marker_right:
    DEFB 0x04, 0x02, 0x02, 0x04
IFDEF NETCHESSZX_CLASSIC_BOOT
SECTION code_user
ENDIF

; RUN, VALIDATE_IP and EDIT_LINE have no caller; their slots stay.
_menu_config_run_ovl_entry:
_menu_config_validate_ip_ovl_entry:
_menu_config_edit_line_ovl_entry:
    ld l, 0
    ret

; EVERY's label and value under REVIEW, in the endpoint backup (free while
; REVIEW hides the endpoints): "EVERY", then "n SEC" (1-99), or both
; empty while AUTO is off. Its digits are the field while typed.
mc_review_every:
    ld a, (_setup_defined_mask + 1)
    bit REVIEW_CHOSEN, a
    ret z
    ld a, (_setup_room_editing)
    or a
    ret nz
    ld de, _setup_edit_backup
    ld a, (_netchesszx_review_flags)
    and REVIEW_AUTO
    jr z, mc_every_off
    ld hl, mc_every_label
    ld bc, 6
    ldir
    ld a, (_netchesszx_review_every_x)
    xor REVIEW_EVERY_BIAS
    ld l, a
    ld h, b
    push hl
    push de
    call _spectrum_append_u16
    ex de, hl
    ld hl, mc_every_unit
    ld bc, 5
    ldir
    ret
mc_every_off:
    ld (de), a
    inc de
    ld (de), a
    ret

IFDEF NETCHESSZX_CLASSIC_BOOT
; RENDER and PAINT call this first. A wipe zeroes the block's last byte,
; which a short read never writes: then copy the block from the 128K cache
; (the capsule read it with the piece sets) or read it from the DAT. A
; failed read returns L = 0 from the entry itself: no rows to walk.
mc_cold_load:
    ld a, (mc_cold_end - 1)
    inc a
    ret z
    ld de, mc_cold_start
    ld bc, mc_cold_end - mc_cold_start
    ld a, (ovl_piece_cache_ready)
    or a
    ld hl, classic_menu_cold_dat
    jr z, mc_cold_sd
    ld hl, classic_menu_cold_addr
    ld a, classic_menu_cold_bank
    ei                      ; overlay entries run under DI; flag 2 HALTs
    jp ovl_bank_copy
mc_cold_sd:
    call ovl_dat_read
    ret nc
    pop hl
    jr _menu_config_run_ovl_entry
ENDIF

; GAME entered or left REVIEW: only the rows that come and go change. A
; hidden row's line is cleared unless a shown row shares it: GAME's line
; reprints without LINK, SET's without HINT. A line that is already blank
; stays blank; the rows that stay are neither cleared nor reprinted.
menu_config_render_review:
    ld de, (_setup_visible_mask)
    ld hl, (_spectrum_overlay_context)
    ; GAME's line swaps LINK and LIST; TIME's row its REVIEW options.
    ld a, l
    or (1 << ROW_GAME) | (1 << ROW_TIME)
    ld l, a
    set 0, h                ; SET's shared line replaces HINT on REVIEW.
    ld (_spectrum_overlay_context), hl
    ; The caller includes visibility changes in force. Only removed rows
    ; clear: the new option/editor line overwrites every replacement.
    ld a, (_setup_defined_mask + 1)
    rrca
    rrca
    or e
    cpl
    and 4
    ld b, a                 ; Endpoint blank in the new layout.
    ld a, e
    cpl
    and l
    and 0xfb
    or b
    ld e, a
    ld a, d
    cpl
    and h
    ld d, a
    ld hl, mc_review_lines
    ld b, 14
mcrr_loop:
    ld a, (hl)
    inc hl
    srl d
    rr e
    jr nc, mcrr_next
    or a
    call nz, mcrr_clear
mcrr_next:
    djnz mcrr_loop
    ; GAME SETUP's header goes with its last row (COLOR..HINTS).
    ld hl, (_setup_visible_mask)
    ld a, h
    and 3
    ld h, a
    ld a, l
    and 0xe0
    or h
    jp nz, menu_config_render_force
    ld a, NETCHESSZX_INFO_SETUP_GAME_HEADER_ROW
    call mcrr_clear
    ld a, NETCHESSZX_INFO_SETUP_GAME_HLINE_ROW
    call mcrr_clear
    jp menu_config_render_force
mcrr_clear:
    push bc
    push de
    push hl
    call menu_config_clear_row
    pop hl
    pop de
    pop bc
    ret
IFDEF NETCHESSZX_CLASSIC_BOOT
SECTION mc_cold
ENDIF
; Screen line of each logical row 0-13. 0: the line stays, as GAME's (LINK
; goes with its reprint), or another row clears it (PORT with IP; HINT with
; SET, or with SET's reprint). COLOR's line is NOTAT's too: a NOTAT that
; stays reprints it. NOTAT's bit clears VIEW's and SOUND's line; NOTAT never
; goes without COLOR, which clears NOTAT's. LEVEL goes with ENGINE.
mc_review_lines:
    DEFB 0, 0, NETCHESSZX_SETUP_SCREEN_ROW_ENDPOINT, 0
    DEFB NETCHESSZX_SETUP_SCREEN_ROW_TIME, NETCHESSZX_SETUP_SCREEN_ROW_COLOR
    DEFB NETCHESSZX_SETUP_SCREEN_ROW_VIEW, NETCHESSZX_SETUP_SCREEN_ROW_BOARD
    DEFB NETCHESSZX_SETUP_SCREEN_ROW_SET, 0
    DEFB NETCHESSZX_SETUP_SCREEN_ROW_ACTION, NETCHESSZX_SETUP_SCREEN_ROW_NAME
    DEFB NETCHESSZX_SETUP_SCREEN_ROW_ENDPOINT, 0

mc_every_label:
    DEFB "EVERY", 0
mc_every_unit:
    DEFB " SEC", 0
menu_config_line_board:
    DEFB NETCHESSZX_SETUP_SCREEN_ROW_BOARD, "BOARD  ", 127, "   ", 127, "   ", 127, "   ", 127, "   ", 127, 0

IFDEF NETCHESSZX_CLASSIC_BOOT
SECTION code_user
ENDIF

; ---- Option rows: the label and ONE value, revealed like the taboption.
; An answered row shows its committed value, an unanswered one the value
; ENTER/SPACE would commit. ENTER/SPACE on an answered row roll its next
; value in place. Entries (9 bytes):
; logical row, screen row, _setup_choice index (0xff: VIEW), label char,
; value char, value cells, value count, list (label, then the values). An
; entry with a label char continues the previous entry's line.
MC_LINE_OLD     EQU OVL_SCRATCH
MC_LINE_NEW     EQU OVL_SCRATCH + 32
; mc_field adds column offsets to E only.
ASSERT (MC_LINE_OLD & 0xff) + 64 < 0x100

menu_config_paint_options:
    ; ENTER/SPACE: only the cursor's value changes, and it rolls.
    ld a, (mc_key)
    or a
    jr z, mc_po_text
    ld hl, 0
    ld (mc_text_mask), hl
mc_po_text:
    ; GAME and LINK share a line, as SET and HINT and NOTAT and COLOR do:
    ; either one repaints both.
    ld hl, mc_text_mask + 1
    call mc_pair
    ld hl, menu_config_paint_mask + 1
    call mc_pair
    ; Pass 1: attributes (and roll on ENTER/SPACE). Painting attributes
    ; before text eliminates white-ink flashes on freshly cleared lines.
    ld hl, 0
    ld (mc_focus_hl), hl
    ld de, (menu_config_paint_mask)
    ld hl, mc_attr_entry
    call mc_each
    ; Pass 2: text lines, skipped completely when mc_text_mask is empty.
    ld de, (mc_text_mask)
    ld a, d
    or e
    ret z
    xor a
    ld (MC_LINE_NEW), a
    ld hl, mc_text_entry
    call mc_each
    call mc_flush
    ; Printing cleared the 4x4 focus marker on the focused option line;
    ; restore only that single marker's pixels (its attr is already set).
    ld hl, (mc_focus_hl)
    ld a, h
    or l
    ret z
    ld e, 1
    jp menu_config_option_marker_pixels

; HL = routine, DE = active mask. Calls HL for each visible entry in DE.
mc_each:
    ld (mc_each_call), hl
    ld hl, (_setup_visible_mask)
    ld a, l
    and e
    ld l, a
    ld a, h
    and d
    ld h, a
    or l
    ret z
    ld (mc_eff_mask), hl
    ld hl, menu_config_option_rows
mc_each_loop:
    ld a, (hl)
    inc a
    ret z
    dec a
    push hl
    call setup_row_bit_bc
    ld hl, (mc_eff_mask)
    call setup_row_mask_has_bc
    pop hl
    jr nz, mc_each_hit
    ld de, 9
    add hl, de
    jr mc_each_loop
mc_each_hit:
    call mc_load
    push hl
    ; LINK (choice bit 6) only outside REVIEW; LIST and the REVIEW options
    ; (bit 5) only in it.
    ld a, (_setup_defined_mask + 1)
    and 1 << REVIEW_CHOSEN
    add a, 1 << REVIEW_CHOSEN
    add a, a
ASSERT (2 << REVIEW_CHOSEN) == MC_REVIEW_ONLY
ASSERT MC_NOT_REVIEW == MC_REVIEW_ONLY << 1
    ld hl, mc_choice
    and (hl)
    jr nz, mc_each_skip
mc_each_call EQU $ + 1
    call 0
mc_each_skip:
    pop hl
    jr mc_each_loop

mc_text_entry:
    ld a, (mc_label_col)
    or a
    jr nz, mc_text_field
    call mc_flush
    ld de, MC_LINE_NEW
    call mc_blank
mc_text_field:
    call mc_shown
    ld de, MC_LINE_NEW + 1
; DE = line + 1 (char 0), A = value index. Writes the label, a marker
; placeholder before the value (blank when printed, the screen when rolled)
; and the value.
mc_field:
    push af
    push de
    ld a, (mc_label_col)
    add a, e
    ld e, a
    ld hl, (mc_list)
    call mc_copy
    pop de
    ld a, (mc_mark_col)
    add a, e
    ld e, a
    ld a, 1
    ld (de), a
    inc de
    pop af
    ld hl, (mc_list)
    call mc_text_hl
; Copies HL's text to DE without its NUL; HL ends past the NUL.
mc_copy:
    ld a, (hl)
    inc hl
    or a
    ret z
    ld (de), a
    inc de
    jr mc_copy

; HL = list, A = value index. Returns HL = that value's text.
mc_text_hl:
    inc a
    ld b, a
mc_text_skip:
    ld a, (hl)
    inc hl
    or a
    jr nz, mc_text_skip
    djnz mc_text_skip
    ret


; HL = a mask's high byte: SET's bit 0 or HINT's bit 1 sets both, and
; ENGINE's or LEVEL's alike; then the
; low byte's GAME bit 0 or LINK bit 1 alike (GAME's line also holds LINK),
; and NOTAT's or COLOR's (NOTAT's line holds COLOR; VIEW and SOUND, below,
; go with NOTAT's bit).
MC_PAIR_BITS EQU (1 << (ROW_SET - 8)) | (1 << (ROW_HINTS - 8))
ASSERT MC_PAIR_BITS == ((1 << ROW_GAME) | (1 << ROW_LINK1))
mc_pair:
    call mc_pair_byte
    ld c, (1 << (ROW_ENGINE - 8)) | (1 << (ROW_LEVEL - 8))
    call mc_pair_c
    dec hl
    ld c, (1 << ROW_COLOR) | (1 << ROW_NOTATION)
    call mc_pair_c
mc_pair_byte:
    ld c, MC_PAIR_BITS
mc_pair_c:
    ld a, (hl)
    and c
    ret z
    ld a, (hl)
    or c
    ld (hl), a
    ret

; DE = line: screen row, 27 blanks, NUL. Returns DE = line + 1.
mc_blank:
    ld a, (mc_screen_row)
    ld (de), a
    inc de
    push de
    ld b, 27
    ld a, ' '
mc_blank_loop:
    ld (de), a
    inc de
    djnz mc_blank_loop
    xor a
    ld (de), a
    pop de
    ret

; Prints the pending line, if any.
mc_flush:
    ld hl, MC_LINE_NEW
    ld a, (hl)
    or a
    ret z
    jp _spectrum_info_line

mc_attr_entry:
    call mc_attrs
    call mc_focused
    ret nz
    call mc_values
    ld a, (mc_key)
    dec a
    ret nz
    ; The old value is one step back, wrapping; it rolls up (CF clear).
    ld a, d
    or a
    jr nz, mc_attr_prev
    ld a, (mc_count)
mc_attr_prev:
    dec a
    ld e, a
    or a
; E = old value, D = new value, CF set = roll down. Rolls the value span
; from old to new over six frames, one scanline per frame.
mc_roll:
    push af
    push de
    ld de, MC_LINE_NEW
    call mc_blank
    ld de, MC_LINE_OLD
    call mc_blank
    pop hl
    push hl
    ld a, l
    call mc_field
    pop af
    ld de, MC_LINE_NEW + 1
    call mc_field
    ; The span starts at the value's first cell: its byte column in VRAM.
    call mc_attr_cell
    ld a, h
    sub 0x58
    add a, a
    add a, a
    add a, a
    or 0x41
    ld h, a
    ld (mcr_dest), hl
    ld a, (mc_cells)
    ld (mcr_width), a
    ; Its text starts at the char on that cell's left nibble.
    ld a, (mc_mark_col)
    or 1
    add a, (MC_LINE_OLD + 1) & 0xff
    ld l, a
    ld h, MC_LINE_OLD / 256
    ld d, h
    add a, MC_LINE_NEW - MC_LINE_OLD
    ld e, a
    pop af
    ld bc, 0x0101
    jr nc, mc_roll_go
    ex de, hl
    ld bc, 0x05ff
mc_roll_go:
    ld (mcr_top), hl
    ld (mcr_bottom), de
    ld a, c
    ld (mcr_step), a
    ld a, b
mc_roll_phase:
    push af
    call _spectrum_frame_wait
    pop af
    push af
    call mcr_paint
    call _spectrum_uart_background_pump
    pop af
mcr_step EQU $ + 1
    add a, 0
    cp 7
    jr c, mc_roll_phase
    ret

; A = window start: scanline 1+k shows virtual row A+k of top (0..5) then
; bottom (6..11).
mcr_paint:
    ld c, a
mcr_dest EQU $ + 1
    ld de, 0
mcr_paint_line:
    ld a, c
mcr_top EQU $ + 1
    ld hl, 0
    cp 6
    jr c, mcr_paint_row
    sub 6
mcr_bottom EQU $ + 1
    ld hl, 0
mcr_paint_row:
IFDEF NETCHESSZX_NEXT_BANKING
    ld (mcr_glyph_row), a
ELSE
    ld (tmp_scan), a
ENDIF
    push bc
    push de
mcr_width EQU $ + 1
    ld b, 0
mcr_paint_byte:
    call mcr_glyph
    and 0xf0
    ld c, a
    call mcr_glyph
    and 0x0f
    or c
    ld (de), a
    inc e
    djnz mcr_paint_byte
    pop de
    pop bc
    inc c
    inc d
    ld a, d
    inc a
    and 7
    jr nz, mcr_paint_line
    ret

; HL = text. Returns A = the font row of (HL) in both nibbles, HL + 1. A
; character below 32 keeps the screen byte (the focus marker). Keeps BC, DE.
mcr_glyph:
    ld a, (hl)
    inc hl
IFDEF NETCHESSZX_NEXT_BANKING
    ; Next: the resident decoder sits in the extension page; decode here.
    sub 32
    ret z
    jr c, mcr_glyph_keep
    push hl
    push de
    ld l, a
    ld h, 0
    ld d, h
    ld e, l
    add hl, hl
    add hl, de
mcr_glyph_row EQU $ + 1
    ld a, 0
    rra
    ld e, a
    sbc a, a
    add hl, de
    ld de, font_packed
    add hl, de
    or a
    ld a, (hl)
    jr nz, mcr_glyph_low
    rrca
    rrca
    rrca
    rrca
mcr_glyph_low:
    and 15
    add a, font_lut & 0xff
    ld l, a
    adc a, font_lut / 256
    sub l
    ld h, a
    ld a, (hl)
ELSE
    cp 32
    jr c, mcr_glyph_keep
    push hl
    push de
    call font_scanline
ENDIF
    pop de
    pop hl
    ret
mcr_glyph_keep:
    ld a, (de)
    ret

; HL = mask. NZ when it holds the loaded row's bit.
mc_in_mask:
    ld a, (mc_row)
    call setup_row_bit_bc
    jp setup_row_mask_has_bc

; Z when the cursor is on the loaded row; on TIME's row (REVIEW's options
; only) when _setup_action_focus also picks the entry.
mc_focused:
    ld a, (_setup_cursor)
    ld hl, mc_row
    cp (hl)
    ret nz
    cp ROW_TIME
    jr z, mc_focused_option
    cp a
    ret
mc_focused_option:
    ld a, (mc_choice)
    rrca
    rrca
    rrca
    and 3
    ld hl, _setup_action_focus
    cp (hl)
    ret

; HL = entry. Copies it to mc_row.. and returns HL past it.
mc_load:
    ld de, mc_row
    ld bc, 9
    ldir
    ; GAME: CPU shows THINK in LINK's slot.
    ld a, (mc_choice)
    cp MC_LINK_CHOICE
    jr nz, mc_load_think_done
    ld a, (_setup_defined_mask + 1)
    bit COMPUTER_CHOSEN, a
    jr z, mc_load_think_done
    push hl
    ld hl, mc_think_entry
    ld de, mc_choice
    ld bc, mc_think_entry_end - mc_think_entry
    ldir
    pop hl
mc_load_think_done:
IFDEF NETCHESSZX_SPECTRANEXT
    ; MATCH only with matchmaking firmware.
    ld a, (mc_choice)
    cp MC_LINK_CHOICE
    jr nz, mc_load_link_done
    ld a, (LINK_MATCH_OK)
    add a, 2
    ld (mc_count), a
mc_load_link_done:
ENDIF
IFDEF NETCHESSZX_ULA_3D
    ; SET names follow the confirmed VIEW.
    ld a, (mc_row)
    cp ROW_SET
    ret nz
    ld a, (_spectrum_next_3d_start_view)
    or a
    ret z
    ld de, mc_list_set_3d
    ld (mc_list), de
ENDIF
    ret

; Returns D = candidate, E = committed, B = 0 if the row is undefined.
mc_values:
    ld a, (mc_choice)
IFDEF NETCHESSZX_SETUP_AUDIO
    ld hl, _netchesszx_audio_mute
    cp MC_AUDIO_CHOICE
    jr z, mc_values_audio
ENDIF
    ld d, 0
    cp MC_ENGINE_CHOICE
IFDEF NETCHESSZX_SPECTRANEXT
    jr z, mc_values_engine
ELSE
    jr z, mc_values_answered
ENDIF
    ld hl, _netchesszx_cpu_level
    ; LEVEL shows the level without THINK's ten; THINK, whether it is there.
    ld c, (hl)
    cp MC_THINK_CHOICE
    jr z, mc_values_think
    cp MC_LEVEL_CHOICE
    jr nz, mc_values_level_done
    ld a, c
    sub 10
    jr c, mc_values_byte
    ld d, a
    jr mc_values_answered
mc_values_think:
    ld a, c
    cp 10
    jr c, mc_values_answered
    inc d
mc_values_answered:
    ld e, d
    ld b, 1
    ret
IFDEF NETCHESSZX_SPECTRANEXT
mc_values_engine:
    ld a, (SPXN_NET_AVAIL)
    or a
    jr z, mc_values_answered
    inc d
    jr mc_values_answered
ENDIF
IFDEF NETCHESSZX_SETUP_AUDIO
mc_values_audio:
    ld a, (_setup_defined_mask + 1)
    bit REVIEW_CHOSEN, a
    ld d, 1
    jr nz, mc_values_answered
ENDIF
mc_values_byte:
    ld d, (hl)
    jr mc_values_answered
mc_values_level_done:
IFDEF NETCHESSZX_BOARD_3D
    ld hl, _spectrum_next_3d_start_view
    add a, a
    jr c, mc_values_byte
    rrca
ENDIF
    bit 5, a
    jr nz, mc_values_review
    and 7
    ld c, a
    ld b, 0
    ld hl, _setup_focus_choice
    add hl, bc
    ld d, (hl)
    ld hl, _setup_choice
    add hl, bc
    ld e, (hl)
    ld hl, (_setup_defined_mask)
    call mc_in_mask
    ld b, a
    ld a, (mc_row)
    or a
    jr nz, mc_values_link
    ; GAME: REVIEW is value 2 (defined-mask bit 12 chosen, 13 focused).
    ld a, (_setup_defined_mask + 1)
    bit 7, a
    jr z, mc_values_game_review
    ld d, 3
mc_values_game_review:
    bit 6, a
    jr z, mc_values_game_focus
    ld e, 3
    ld b, a
mc_values_game_focus:
    bit 5, a
    jr z, mc_values_game_chosen
    ld d, 2
mc_values_game_chosen:
    bit 4, a
    ret z
    ld e, 2
    ld b, a
    ret
mc_values_link:
IFDEF NETCHESSZX_SPECTRANEXT
    ; LINK in screen order MQTT, DIRECT, MATCH; MATCH is DIRECT plus a flag.
    dec a
    ret nz
    ld a, (LINK_FOCUS)
    ld d, a
    ld a, e
    or a
    ld e, LINK_FOCUS_MQTT
    ret nz
    ld a, (LINK_MATCH)
    add a, LINK_FOCUS_DIRECT
    ld e, a
ENDIF
    ret
; REVIEW's options (choice MC_REVIEW_ONLY | focus << 3 | shift): the review
; flags shifted right, two bits for LIST (shift 0), else one; EVERY (shift
; 7) shows its single text. Always answered.
mc_values_review:
    and 7
    ld b, a
    ld a, (_netchesszx_review_flags)
    ld c, 3
    jr z, mc_values_flags
    ld c, 1
mc_values_shift:
    rrca
    djnz mc_values_shift
mc_values_flags:
    and c
    ld d, a
    jp mc_values_answered

; A = the value the row shows: focused, the candidate; otherwise the
; committed value, or the candidate while undefined.
mc_shown:
    call mc_values
    call mc_focused
    ld a, d
    ret z
    inc b
    dec b
    ret z
    ld a, e
    ret

; Label header, then the value span: marker and ink by option_span.
mc_attrs:
    call mc_attr_cell
    push hl
    ; HINT's third header cell is its marker cell, painted next.
    ld a, (mc_label_col)
    ld b, 3
    inc a
    srl a
    ld hl, (mc_row_attr)
    add a, l
    ld l, a
    call menu_config_header_span
    call mc_values
    call mc_focused
    ld c, 0
    jr nz, mc_attrs_unfocused
    inc c
    ld a, d
    cp e
    jr z, mc_attrs_unfocused
    ld b, 0
mc_attrs_unfocused:
    ld d, b
    ld e, c
    pop hl
    ld a, e
    or a
    jr z, mc_attrs_span
    ld (mc_focus_hl), hl
mc_attrs_span:
    ld a, (mc_cells)
    ld b, a
    jp menu_config_option_span

; HL = attribute address of the value's first cell; mc_row_attr = the row's.
mc_attr_cell:
    ld a, (mc_screen_row)
    ld l, a
    ld h, 0
    add hl, hl
    add hl, hl
    add hl, hl
    add hl, hl
    add hl, hl
    ld de, NETCHESSZX_SETUP_ATTR_BASE
    add hl, de
    ld (mc_row_attr), hl
    ld a, (mc_mark_col)
    srl a
    inc a
    add a, l
    ld l, a
    ret


; LINK continues GAME's line (its value ends at the panel's last cell);
; HINT: the right column, its value under BOARD's last swatch. COLOR and
; SOUND repeat NOTAT's and VIEW's columns 14 chars over, under LINK's label:
; GAME SETUP's markers sit on even chars, so COLOR's five letters end in the
; panel's last cell.
; LIST takes LINK's slot under REVIEW, whose AUTO/EVERY and NOTES/INFO
; lines are the endpoint's and TIME's: label chars 0 and 14, values 6 and 20.
MC_LINK_LABEL_CHAR EQU 14
MC_RIGHT_LABEL_CHAR EQU 17
MC_SOUND_LABEL_CHAR EQU MC_LINK_LABEL_CHAR
; Outside Classic's cold block, which is full (classic_menu_cold_slot).
mc_list_engine:
IFDEF NETCHESSZX_NEXT
    DEFB "CORE", 0, "CX+2.0", 0
ELSE
IFDEF NETCHESSZX_SPECTRANEXT
    DEFB "CORE", 0, "CX1.0", 0, "CX1.2", 0
ELSE
    DEFB "CORE", 0, "CX1.2", 0
ENDIF
ENDIF
IFDEF NETCHESSZX_CLASSIC_BOOT
SECTION mc_cold
ENDIF
mc_list_level:                  ; value index = netchesszx_cpu_level
    DEFB "LEVEL", 0, "5", 0, "6", 0, "7", 0, "8", 0, "9", 0, "0", 0, "1", 0, "2", 0, "3", 0, "4", 0
; THINK's entry from its choice on, as it replaces LINK's.
mc_think_entry:
    DEFB MC_THINK_CHOICE, MC_LINK_LABEL_CHAR, MC_LINK_LABEL_CHAR + 5, 2, 2
    DEFW mc_list_think
mc_think_entry_end:
mc_list_think:                  ; value index = netchesszx_cpu_level >= 10 (OFF)
    DEFB "THINK", 0, "ON", 0, "OFF", 0
menu_config_option_rows:
    DEFB ROW_GAME, NETCHESSZX_SETUP_SCREEN_ROW_GAME, 0, 0, 5, 4, 4
    DEFW mc_list_game
    DEFB ROW_LINK1, NETCHESSZX_SETUP_SCREEN_ROW_GAME, MC_LINK_CHOICE, MC_LINK_LABEL_CHAR, MC_LINK_LABEL_CHAR + 5, 4, 2
    DEFW mc_list_link
    DEFB ROW_LINK1, NETCHESSZX_SETUP_SCREEN_ROW_GAME, MC_REVIEW_ONLY, MC_LINK_LABEL_CHAR, MC_LINK_LABEL_CHAR + 5, 3, 3
    DEFW mc_list_list
    DEFB ROW_TIME, NETCHESSZX_SETUP_SCREEN_ROW_ENDPOINT, MC_REVIEW_ONLY | (0 << 3) | 2, 0, 5, 2, 2
    DEFW mc_list_auto
    DEFB ROW_TIME, NETCHESSZX_SETUP_SCREEN_ROW_ENDPOINT, MC_REVIEW_ONLY | (1 << 3) | 7, MC_LINK_LABEL_CHAR, MC_LINK_LABEL_CHAR + 5, 4, 1
    DEFW _setup_edit_backup
    DEFB ROW_TIME, NETCHESSZX_SETUP_SCREEN_ROW_TIME, MC_REVIEW_ONLY | (2 << 3) | 4, 0, 5, 2, 2
    DEFW mc_list_notes
    DEFB ROW_TIME, NETCHESSZX_SETUP_SCREEN_ROW_TIME, MC_REVIEW_ONLY | (3 << 3) | 5, MC_LINK_LABEL_CHAR, MC_LINK_LABEL_CHAR + 5, 2, 2
    DEFW mc_list_info
IFDEF NETCHESSZX_NEXT
    DEFB ROW_ENGINE, NETCHESSZX_SETUP_SCREEN_ROW_ENDPOINT, MC_ENGINE_CHOICE, 0, 5, 4, 1
ELSE
    DEFB ROW_ENGINE, NETCHESSZX_SETUP_SCREEN_ROW_ENDPOINT, MC_ENGINE_CHOICE, 0, 5, 3, 1
ENDIF
    DEFW mc_list_engine
    DEFB ROW_LEVEL, NETCHESSZX_SETUP_SCREEN_ROW_ENDPOINT, MC_LEVEL_CHOICE, MC_LINK_LABEL_CHAR, MC_LINK_LABEL_CHAR + 5, 1, 10
    DEFW mc_list_level
    ; NOTAT opens COLOR's line, so JOIN, which hides COLOR, leaves it whole.
    DEFB ROW_NOTATION, NETCHESSZX_SETUP_SCREEN_ROW_COLOR, 3, 0, 6, 3, 2
    DEFW mc_list_notation
    DEFB ROW_COLOR, NETCHESSZX_SETUP_SCREEN_ROW_COLOR, 2, MC_SOUND_LABEL_CHAR, MC_SOUND_LABEL_CHAR + 6, 3, 2
    DEFW mc_list_color
IFDEF NETCHESSZX_BOARD_3D
    DEFB ROW_VIEW, NETCHESSZX_SETUP_SCREEN_ROW_VIEW, MC_VIEW_CHOICE, 0, 6, 1, 2
    DEFW mc_list_view
ENDIF
IFDEF NETCHESSZX_SETUP_AUDIO
    DEFB ROW_AUDIO, NETCHESSZX_SETUP_SCREEN_ROW_VIEW, MC_AUDIO_CHOICE, MC_SOUND_LABEL_CHAR, MC_SOUND_LABEL_CHAR + 6, 2, 2
    DEFW mc_list_audio
ENDIF
    ; Set names take up to 7 characters, ending before HINT's label.
    DEFB ROW_SET, NETCHESSZX_SETUP_SCREEN_ROW_SET, 5, 0, 6, 4, 3
    DEFW mc_list_set
    DEFB ROW_HINTS, NETCHESSZX_SETUP_SCREEN_ROW_SET, 4, MC_RIGHT_LABEL_CHAR, MC_RIGHT_LABEL_CHAR + 5, 2, 2
    DEFW mc_list_hints
    DEFB 0xff
mc_list_game:
    DEFB "GAME", 0, "CREATE", 0, "JOIN", 0, "REVIEW", 0, "CPU", 0
mc_list_link:
IFDEF NETCHESSZX_SPECTRANEXT
    DEFB "LINK", 0, "MQTT", 0, "DIRECT", 0, "MATCH", 0
ELSE
    ; _setup_choice[1]: 0 DIRECT, 1 MQTT.
    DEFB "LINK", 0, "DIRECT", 0, "MQTT", 0
ENDIF
mc_list_color:
    DEFB "COLOR", 0, "WHITE", 0, "BLACK", 0
IFDEF NETCHESSZX_SETUP_AUDIO
mc_list_audio:                  ; value index = netchesszx_audio_mute
    DEFB "SOUND", 0, "ON", 0, "OFF", 0
ENDIF
mc_list_notation:
    DEFB "NOTAT", 0, "COORD", 0, "SAN", 0
mc_list_set:
IFDEF NETCHESSZX_NEXT
INCLUDE "assets/next/piece_set_menu.asm"
ELSE
    DEFB "SET", 0, "BERRY", 0, "SPICY", 0, "PIXEL", 0
ENDIF
IFDEF NETCHESSZX_ULA_3D
mc_list_set_3d:
    DEFB "SET", 0, "CLASSIC", 0, "ISOMET", 0, "SCULPT", 0
ENDIF
mc_list_hints:
    DEFB "HINT", 0, "OFF", 0, "ON", 0
mc_list_list:
    DEFB "LIST", 0, "ALL", 0, "PGN", 0, "SAVED", 0
mc_list_auto:
    DEFB "AUTO", 0, "OFF", 0, "ON", 0
mc_list_notes:
    DEFB "NOTES", 0, "OFF", 0, "ON", 0
mc_list_info:
    DEFB "INFO", 0, "OFF", 0, "ON", 0
IFDEF NETCHESSZX_BOARD_3D
mc_list_view:
    DEFB "VIEW", 0, "2D", 0, "3D", 0
ENDIF
IFDEF NETCHESSZX_CLASSIC_BOOT
    DEFB 0xff               ; mc_cold_load's sentinel: the last byte read
mc_cold_end:
ASSERT mc_cold_end - mc_cold_start <= classic_menu_cold_slot
SECTION code_user
ENDIF

; Mutable render/option scratch follows MC_LINE_NEW (OVL_SCRATCH + 0..60).
menu_config_render_dirty EQU OVL_SCRATCH + 64
menu_config_paint_mask   EQU OVL_SCRATCH + 66
mc_row          EQU OVL_SCRATCH + 68
mc_screen_row   EQU OVL_SCRATCH + 69
mc_choice       EQU OVL_SCRATCH + 70
mc_label_col    EQU OVL_SCRATCH + 71
mc_mark_col     EQU OVL_SCRATCH + 72
mc_cells        EQU OVL_SCRATCH + 73
mc_count        EQU OVL_SCRATCH + 74
mc_list         EQU OVL_SCRATCH + 75
ASSERT mc_list == mc_row + 7
ASSERT mc_think_entry_end - mc_think_entry == mc_row + 9 - mc_choice
mc_row_attr     EQU OVL_SCRATCH + 77
mc_text_mask    EQU OVL_SCRATCH + 79
mc_key          EQU OVL_SCRATCH + 81
mc_eff_mask     EQU OVL_SCRATCH + 82
mc_focus_hl     EQU OVL_SCRATCH + 84
ASSERT mc_focus_hl + 2 <= OVL_SCRATCH + 160

IFDEF MC_RESIDENT_CLEAR
INCLUDE "asm/overlay/menu_config/setup_headers.inc"
ENDIF
