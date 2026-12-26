; Help manual page renderer inside MENU_LOGIC (SPECTRUM_OVL_STATUS_HELP = 3).
; Renders into the right panel (cols 18..31, rows 4..20) using the resident
; ikkle-4 renderer and DAT payload without disturbing the board.

EXTERN ovl_dat_read
EXTERN _spectrum_info_clear_tail
EXTERN _spectrum_render_ikkle_abs_at
EXTERN compute_screen_base
EXTERN compute_attr_base

IFDEF NETCHESSZX_NEXT_BANKING
help_dat_offset EQU 2041
help_buf EQU 0x3B2B
ELSE
IFDEF NETCHESSZX_SPECTRANEXT
help_dat_offset EQU 7513
help_buf EQU 0x662B
ELSE
INCLUDE "asm/esxdos/classic_dat.inc"
help_dat_offset EQU classic_help_dat
help_buf EQU 0x6616
ENDIF
ENDIF

help_panel_col EQU 18
help_panel_width EQU 14
help_attr_key EQU 0x45
help_attr_text EQU 0x07
help_attr_sel EQU 0x38

; Context bytes at HL/DE:
;   +0: page (0 = index, 1..7 = topic)
;   +1: sel (0..6)
;   +2: mode (0 = full render, 1 = index cursor move,
;             2 = topic->topic in-place, 3 = index<->topic)
;   +3: prev_sel (0..6, modes 1 and 3)
    push ix
    push iy
    ex de, hl
    ld e, (hl)                  ; E = page
    inc hl
    ld d, (hl)                  ; D = sel
    inc hl
    ld a, (hl)                  ; A = mode
    ld (help_mode), a
    inc hl
    ld b, (hl)                  ; B = prev_sel
    dec a
    jr nz, help_read_dat        ; mode != 1 -> DAT load + draw

    push de
    ld a, b
    call help_unhighlight_row
    pop de
    ld a, d
    call help_highlight_row
    jp help_ok

help_read_dat:
    push bc
    push de
    ld a, e
    ld l, a
    add a, a
    add a, l
    ld h, a
    ld l, 0
    srl h
    rr l                        ; HL = page * 384
    ld de, help_dat_offset
    add hl, de
    ld de, help_buf
    ld bc, 384
    call ovl_dat_read
    pop de
    pop bc
    jp c, help_fail

    push de
    ld a, (help_mode)
    or a
    jr z, help_clear_full
    cp 2
    jr z, help_prep_done        ; mode 2: no full clear; wipe only text Y bands
    ; Mode 3 (index <-> topic): clear old index bar, rows 6..20, and header band
    ; while preserving row 4 attr and the row 5 divider.
    ld a, e
    or a
    jr z, help_m3_wipe
    push de
    ld a, b
    call help_unhighlight_row
    pop de
help_m3_wipe:
    ld hl, 0                    ; clear rows 6 (6 + 0) to 20
    call _spectrum_info_clear_tail
    ld a, 34
    call help_clear_4scans
    jr help_prep_done
help_clear_full:
    ld hl, 0xFE                 ; clear right panel from row 4 (6 + (-2)) to 20
    call _spectrum_info_clear_tail
help_prep_done:
    xor a
    ld (help_last_y), a

    ld hl, help_buf
help_cmd_loop:
    ld a, (hl)
    or a
    jr z, help_cmd_done
    cp 1
    jr z, help_do_hline
    ld c, a                     ; C = abs_y
    ld a, (help_mode)
    cp 2
    jr nz, help_render_span
    ld a, (help_last_y)
    cp c
    jr z, help_render_span
    ld a, c
    ld (help_last_y), a
    cp 34
    jr z, help_render_span
    cp 162
    jr z, help_render_span
    call help_clear_4scans      ; preserves HL
help_render_span:
    push hl
    call _spectrum_render_ikkle_abs_at
    pop hl
    ld bc, 3
    add hl, bc
help_skip_str:
    ld a, (hl)
    inc hl
    or a
    jr nz, help_skip_str
    jr help_cmd_loop

help_do_hline:
    inc hl
    ld a, (hl)                  ; A = row
    inc hl
    ld c, a
    ld a, (help_mode)
    cp 2
    jr z, help_cmd_loop         ; mode 2 keeps row 5 divider untouched
    cp 3
    jr nz, help_draw_hline
    ld a, c
    cp 5
    jr z, help_cmd_loop         ; mode 3 keeps row 5 divider; redraws row 14
help_draw_hline:
    push hl
    ld a, c
    call compute_screen_base
    ld a, l
    add a, help_panel_col
    ld l, a
    ld b, help_panel_width
help_hline_loop:
    ld (hl), 0xff
    inc hl
    djnz help_hline_loop
    pop hl
    jr help_cmd_loop

help_cmd_done:
    pop de
    ld a, e
    or a
    jr nz, help_paint_topic_cols
    ld a, d
    call help_highlight_row
    jr help_ok

help_paint_topic_cols:
    ld a, (help_mode)
    cp 2
    jr z, help_ok               ; mode 2 already has cols 18..20 cyan
    ; Keep cols 18..20 cyan across rows 6..19 so 6px straddling rows stay crisp.
    ld hl, 0x5800 + 6 * 32 + help_panel_col
    ld de, 32 - 3
    ld a, help_attr_key
    ld b, 14
help_ptc_loop:
    ld (hl), a
    inc hl
    ld (hl), a
    inc hl
    ld (hl), a
    inc hl
    add hl, de
    djnz help_ptc_loop

help_ok:
    pop iy
    pop ix
    ld hl, 1
    ret

help_fail:
    pop iy
    pop ix
    ld hl, 0
    ret

; Clear 4 pixel scanlines at Y = A across right panel (cols 18..31).
; Preserves HL. Clobbers A, BC, DE.
help_clear_4scans:
    push hl
    ld b, a                     ; save abs_y
    rrca
    rrca
    rrca
    and 0x1f
    call compute_screen_base    ; preserves B
    ld a, b
    and 7
    add a, h
    ld h, a
    ld a, l
    add a, help_panel_col
    ld l, a
    ld c, 4
help_c4s_row:
    push hl
    ld d, h
    ld e, l
    inc de
    ld (hl), 0
    push bc
    ld bc, help_panel_width - 1
    ldir
    pop bc
    pop hl
    inc h
    ld a, h
    and 7
    jr nz, help_c4s_next
    ld a, l
    add a, 32
    ld l, a
    jr c, help_c4s_next
    ld a, h
    sub 8
    ld h, a
help_c4s_next:
    dec c
    jr nz, help_c4s_row
    pop hl
    ret

help_mode:
    DEFB 0
help_last_y:
    DEFB 0

help_unhighlight_row:
    call help_topic_row_attr
    ld (hl), help_attr_key
    inc hl
    ld b, help_panel_width - 1
    ld a, help_attr_text
help_fill_attr:
    ld (hl), a
    inc hl
    djnz help_fill_attr
    ret

help_highlight_row:
    call help_topic_row_attr
    ld b, help_panel_width
    ld a, help_attr_sel
    jr help_fill_attr

help_topic_row_attr:
    add a, 6
help_row_attr_ptr:
    call compute_attr_base
    ld a, l
    add a, help_panel_col
    ld l, a
    ret
