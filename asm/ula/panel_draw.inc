INCLUDE "asm/app/player_name_layout.inc"

; Classic paints the banner once from the boot capsule. The Next extension
; also receives the outer Classic assembler flags.
IFDEF NETCHESSZX_CLASSIC_BOOT
IFNDEF NETCHESSZX_NEXT
DEFC panel_banner_at_boot = 1
ENDIF
ENDIF

clear_screen:
    xor a
    out (0xfe), a
IFDEF panel_banner_at_boot
    ; The boot capsule painted the banner (rows 0-1) once: clear rows 2-23.
    ; Rows 0-1 are bytes 0x00-0x3F of each of the first third's 8 scanlines.
    ld hl, SCREEN_BASE + 0x40
cs_first_third:
    ld (hl), a
    inc l
    jr nz, cs_first_third
    ld l, 0x40
    inc h
    bit 3, h
    jr z, cs_first_third
    ld l, a
    ld d, h
    ld e, 1
    ld bc, 4095
    ld (hl), a
    ldir

    ld hl, ATTR_BASE + 64
    ld de, ATTR_BASE + 65
    ld a, ATTR_TEXT
    ld (hl), a
    ld bc, 703
    ldir
    ret
ELSE

    ld hl, SCREEN_BASE
    ld de, SCREEN_BASE + 1
    ld bc, 6143
    ld (hl), a
    ldir

    ld h, d
    ld l, e
    inc de
    ld a, ATTR_TEXT
    ld (hl), a
    ld bc, 767
    ldir
    ret
ENDIF

IFNDEF panel_banner_at_boot
INCLUDE "asm/ula/banner.inc"
ENDIF

draw_menu:
    ld (mark_mode), a
    ld a, NETCHESSZX_MENU_ROW
    ld c, ATTR_STATUS
    call fill_attr_line
    ld a, ATTR_STATUS
    ld (current_attr), a
    call clear_menu_pixels
    ld hl, (taboption_menu_ptr)
    ld b, (hl)
    inc hl
    ld a, (hl)
    inc hl
    ld h, (hl)
    ld l, a
    ld c, NETCHESSZX_MENU_FILE_TEXT_COL
dm_tab_loop:
    push bc
    call draw_tab_text_at
    pop bc
    inc hl
    ld a, (tmp_col)
    inc a
    ld c, a
    djnz dm_tab_loop
dm_tabs_done:
    ld a, (mark_mode)
    dec a
    call taboption_find_tab
    jr c, dmc_found
    xor a
draw_menu_cursor:
    call taboption_find_tab
    ret nc
dmc_found:
    dec c
    srl c
    ld d, 0x01
    jr c, dmc_even_col
    ld d, 0x1f
    dec b
dmc_even_col:
    srl b
    sbc a, a
    and 0x78
    or 0x80
    ld e, a
    set 6, c
    ld h, (ula_screen_menu >> 8) + 1
dmc_scan_loop:
    ld l, c
    ld a, (hl)
    xor d
    ld (hl), a
    inc l
    push bc
dmc_mid_loop:
    ld a, (hl)
    cpl
    ld (hl), a
    inc l
    djnz dmc_mid_loop
    pop bc
    ld a, (hl)
    xor e
    ld (hl), a
    inc h
    ld a, h
    cp (ula_screen_menu >> 8) + 7
    jr nz, dmc_scan_loop
    ret

draw_menu_partial:
    ld (mark_mode), a
    and 0x38
    srl a
    srl a
    srl a
    call draw_menu_cursor
    ld a, (mark_mode)
    and 0x07
    jr draw_menu_cursor

clear_menu_pixels:
    ld hl, ula_screen_menu
    xor a
    ld b, 32
cmp_sep_loop:
    ld (hl), a
    inc l
    djnz cmp_sep_loop
    ld a, l
    sub 32
    ld l, a
    inc h
    ld c, 7
    xor a
cmp_scan_loop:
    ld b, 20
    push hl
cmp_px_loop:
    ld (hl), a
    inc l
    djnz cmp_px_loop
    pop hl
    inc h
    dec c
    jr nz, cmp_scan_loop
    ret

draw_tab_text_at:
    ld a, c
    ld (tmp_col), a
    ld a, NETCHESSZX_MENU_ROW
    jp draw_ikkle_row_scan2

hide_menu:
    call clear_menu_pixels
    ld hl, ula_attr_menu
    ld b, 20
    ld a, ATTR_TEXT
hm_left_attr:
    ld (hl), a
    inc hl
    djnz hm_left_attr
    ld b, 12
    ld a, ATTR_TIMER
hm_right_attr:
    ld (hl), a
    inc hl
    djnz hm_right_attr
    jp draw_banner_separator

draw_game_panel_title:
    jr nz,draw_review_title
    call draw_ikkle_inline
    DEFB NETCHESSZX_INFO_CHAT_TITLE_ROW, NETCHESSZX_INFO_TEXT_COL, ATTR_CHAT_TITLE
    DEFW chat_msg
    jr draw_game_panel_rule
draw_review_title:
    dec l
    jr nz,draw_analysis_title
    call draw_ikkle_inline
    DEFB NETCHESSZX_INFO_CHAT_TITLE_ROW, NETCHESSZX_INFO_TEXT_COL, ATTR_CHAT_TITLE
    DEFW review_info_title
    jr draw_game_panel_rule
draw_analysis_title:
    call draw_ikkle_inline
    DEFB NETCHESSZX_INFO_CHAT_TITLE_ROW, NETCHESSZX_INFO_PANEL_COL * 2, ATTR_CHAT_TITLE
    DEFW analysis_title
draw_game_panel_rule:
    ld a, NETCHESSZX_INFO_CHAT_HLINE_ROW
    jp draw_right_hline_full_left
analysis_title:
    DEFB "ANALYSIS",0
review_info_title:
    DEFB "INFO",0

draw_moves_header:
    ld de, ula_screen_info_header + NETCHESSZX_INFO_PANEL_COL
    ld c, 13
    call clear_pixels_8

    ld hl, ula_attr_info_header + NETCHESSZX_INFO_PANEL_COL
    ld b, NETCHESSZX_INFO_PANEL_WIDTH_BYTES
dmh_attr_loop:
    ld (hl), ATTR_STATUS
    inc hl
    djnz dmh_attr_loop
    ; Discs, divider and player labels: STATUS overlay (moves header entry),
    ; painted by spectrum_gui_moves_header() once the panels are visible.
    ; The row is blank now, so both labels must be drawn again.
    xor a
    ld (_spectrum_moves_header_shown), a
    ld (_spectrum_moves_header_shown + PLAYER_NAME_MAX + 1), a
    ret
