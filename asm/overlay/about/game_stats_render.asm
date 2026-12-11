; ABOUT entry 1: FILE-sized, read-only current-game statistics page.
; Uses only resident pixel/text helpers; never loads another overlay.
; The page combines core turn timing with the game-owned capture panel.
EXTERN _spectrum_game_stats
EXTERN _netchesszx_session_state
EXTERN _spectrum_journal_pend
EXTERN _netchesszx_local_color
EXTERN _netchesszx_board_light_attr
EXTERN _spectrum_render_fileui_frame, _spectrum_render_ikkle_abs_at
EXTERN _spectrum_frame_wait, _spectrum_append_u16
EXTERN compute_screen_base
EXTERN _spectrum_gui_about_visible_state

INCLUDE "asm/app/player_name_layout.inc"
INCLUDE "asm/app/overlay_layout.inc"
INCLUDE "asm/app/turn_stats_layout.inc"
INCLUDE "asm/chess/capture_stats_render.inc"
IFDEF NETCHESSZX_NEXT_BANKING
gs_asset_base EQU 0x3500
ELSE
gs_asset_base EQU 0x6001
ENDIF
gs_scratch EQU OVL_SCRATCH
; Working data lives in the loaded overlay's scratch (lowram_map.h), not in
; the image. Entry zeroes gs_zero and the gs_spec header; every other byte is
; written before it is read. Nothing this page calls touches the scratch.
gs_zero EQU gs_scratch          ; empty timing record and game slot
gs_spec EQU gs_zero + TURN_STATS_SIZE + GAME_STATS_SLOT_SIZE ; y, column, attr, text
gs_flags EQU gs_spec + 36
gs_side EQU gs_flags + 1
gs_row EQU gs_side + 1
gs_kind EQU gs_row + 1
gs_type EQU gs_kind + 1
gs_left EQU gs_type + 1
gs_icon_row EQU gs_left + 1
gs_icon_col EQU gs_icon_row + 1
gs_white_share EQU gs_icon_col + 1
gs_count EQU gs_white_share + 1
gs_entry EQU gs_count + 2
gs_material EQU gs_entry + 2
; Pixel rows of the 4x4 text; value columns are ikkle half-columns.
gs_y_result EQU 66
gs_y_partial EQU 74
gs_y_names EQU 82
gs_y_footer EQU 162
gs_col_white EQU 8
gs_col_black EQU 21

gs_render_page:
    push ix
    push iy
IFDEF NETCHESSZX_SDCC_IY
IFNDEF NETCHESSZX_SPECTRANEXT
    ei
ENDIF
ENDIF
    ld hl, gs_zero
    ld de, gs_zero + 1
    ld bc, gs_spec + 2 - gs_zero
    ld (hl), b
    ldir
    ld ix, _spectrum_game_stats
    ld a, (_spectrum_journal_pend)
    bit 7, a
    jr z, gs_sample_live
    and 0x40
    rlca
    rlca
    ld ix, gs_zero
    jr gs_sample_ready
gs_sample_live:
    ld a, (ix+TURN_STATS_FLAGS)
    bit 6, a
    jr z, gs_sample_ready
    ld ix, gs_zero
    ld a, 1
gs_sample_ready:
    ld (gs_flags), a
    ld a, (_spectrum_gui_about_visible_state)
    cp 3
    jr z, gs_update_page
    call _spectrum_render_fileui_frame
    ld hl, 0x5800+5*32+1
    ld de, 32
    ld c, 16
gs_hide_row:
    push hl
    ld b, 16
gs_hide_cell:
    ld (hl), 0
    inc hl
    djnz gs_hide_cell
    pop hl
    add hl, de
    dec c
    jr nz, gs_hide_row
    ; FILE's header rule would cut through the result bar.
    ld a, 8
    call compute_screen_base
    inc l
    ld b, 16
gs_clear_rule:
    ld (hl), 0
    inc hl
    djnz gs_clear_rule
    call gs_title
    xor a
    ld (gs_side), a
    call gs_names
    ld a, 1
    ld (gs_side), a
    call gs_names
    ld hl, gs_labels
    call gs_specs
    jr gs_update_result
gs_update_page:
    ld a, (_netchesszx_session_state+12)
    or a
    jr z, gs_result_done
gs_update_result:
IFDEF NETCHESSZX_NEXT_BANKING
    ld a, 0x38                ; standard gray PAPER, black INK on every Next theme
ELSE
    ld a, (_netchesszx_board_light_attr)
ENDIF
    call gs_attr
    ld hl, gs_spaces
    ld bc, gs_y_result*256+2
    call gs_text
    ld hl, gs_in_progress
    ld a, (_netchesszx_session_state+12) ; game_over; checked by app.c
    or a
    jr z, gs_result_ready
    ld hl, (_spectrum_game_stats+TURN_STATS_UNDO)
    ld a, h
    or l
    jr nz, gs_result_ready
    ld hl, gs_over
gs_result_ready:
    ld b, gs_y_result
    call gs_center
gs_result_done:
    call gs_share
    ld (gs_white_share), a
    xor a
    ld (gs_side), a
gs_side_loop:
    call gs_metrics
    call chess_stats_render_captures
    ld a, (gs_side)
    inc a
    ld (gs_side), a
    cp 2
    jr c, gs_side_loop
    ; PARTIAL qualifies the whole sample: the row between result and names.
    ld a, 7
    call gs_attr
    ld hl, gs_spaces
    ld bc, gs_y_partial*256+2
    call gs_text
    ld a, (gs_flags)
    rra
    jr nc, gs_no_partial
    ld hl, gs_partial
    ld b, gs_y_partial
    call gs_center
gs_no_partial:
    ld a, (_spectrum_gui_about_visible_state)
    cp 3
    call nz, gs_reveal
    pop iy
    pop ix
    ld hl, 1
    ret

; HL=string, B=pixel row. Centre within the 32 ikkle columns of FILE.
gs_center:
    push hl
    ld c, 0
gs_length:
    ld a, (hl)
    or a
    jr z, gs_length_done
    inc hl
    inc c
    ld a, c
    cp 32
    jr c, gs_length
gs_length_done:
    ; The approved 17-character result starts at x40 on the 4-pixel grid.
    ld a, c
    cp 17
    jr nz, gs_center_width
    dec c
gs_center_width:
    ld a, 32
    sub c
    srl a
    add a, 2
    ld c, a
    pop hl
; HL=string, B=pixel row, C=ikkle half-column.
gs_text:
    ld a, b
    ld (gs_spec), a
    ld a, c
    ld (gs_spec+1), a
    ld a, 34
    sub c
    ld b, a
    ld de, gs_spec+3
gs_copy_text:
    ld a, (hl)
    or a
    jr z, gs_text_done
    ld (de), a
    inc hl
    inc de
    djnz gs_copy_text
gs_text_done:
    xor a
    ld (de), a
    ld hl, gs_spec
    jp _spectrum_render_ikkle_abs_at

; Keep the initial draw hidden until reveal; visible updates use their band ink.
gs_attr:
    ld c, a
    ld a, (_spectrum_gui_about_visible_state)
    or a
    ret z
    ld a, c
    ld (gs_spec+2), a
    ret

; Packed static rows: y,col,text,NUL; terminated by y zero.
gs_specs:
    ld a, (hl)
    or a
    ret z
    ld b, a
    inc hl
    ld c, (hl)
    inc hl
    push hl
    call gs_text
    pop hl
gs_spec_next:
    ld a, (hl)
    inc hl
    or a
    jr nz, gs_spec_next
    jr gs_specs

; C = this side's value column.
gs_value_col:
    ld a, (gs_side)
    or a
    ld c, gs_col_white
    ret z
    ld c, gs_col_black
    ret

; Both header groups start 4 px inside their 64-pixel half of the page.
gs_name_col:
    ld a, (gs_side)
    or a
    ld c, 3
    ret z
    ld c, 19
    ret

gs_names:
    ld hl, PLAYER_NAME
    ld de, PEER_NAME
    ld a, (_netchesszx_local_color)
    ld c, a
    ld a, (gs_side)
    xor c
    jr z, gs_name_side
    ex de, hl
gs_name_side:
    ld a, (hl)
    or a
    jr nz, gs_name_ready
    ld hl, gs_white
    ld a, (gs_side)
    or a
    jr z, gs_name_ready
    ld hl, gs_black
gs_name_ready:
    call gs_name_col
    inc c
    inc c
    ld b, gs_y_names
    call gs_text
    ld a, 10
    call compute_screen_base
    inc h
    call gs_name_col
    ld a, c
    srl a
    add a, l
    ld l, a
    ; Both origins are three pixels into a byte; patterns already span two bytes.
    ld de, gs_disc_white
    ld a, (gs_side)
    or a
    jr z, gs_disc_start
    ld de, gs_disc_black
gs_disc_start:
    ld b, 6
gs_disc_row:
    ld a, (de)
    or (hl)
    ld (hl), a
    inc de
    inc l
    ld a, (de)
    or (hl)
    ld (hl), a
    inc de
    dec l
    inc h
    djnz gs_disc_row
    ret

; Floor/ceil half for black/white, without overflowing ply 65535.
gs_half:
    srl h
    rr l
    ret nc
    ld a, (gs_side)
    or a
    ret nz
    inc hl
    ret

; A = white's rounded share of both totals, 255 without recorded time.
; Scales the 17-bit sum below 640 so white*100 + sum/2 fits 16 bits
; (common/stats/turn_stats.c: turn_stats_white_share).
gs_share:
    ld l, (ix+0)
    ld h, (ix+1)
    ld e, (ix+TURN_STATS_SIDE_SIZE)
    ld d, (ix+TURN_STATS_SIDE_SIZE+1)
    push hl
    add hl, de
    pop de
    sbc a, a
    and 1
    ld c, a
    or h
    or l
    ld a, 255
    ret z
gs_share_scale:
    ld a, c
    or a
    jr nz, gs_share_half
    ld a, h
    cp 2
    jr c, gs_share_div
    jr nz, gs_share_half
    ld a, l
    cp 0x80
    jr c, gs_share_div
gs_share_half:
    srl c
    rr h
    rr l
    srl d
    rr e
    jr gs_share_scale
gs_share_div:
    push hl
    ex de, hl
    add hl, hl
    add hl, hl
    push hl
    add hl, hl
    add hl, hl
    add hl, hl
    push hl
    add hl, hl
    pop bc
    add hl, bc
    pop bc
    add hl, bc
    pop bc
    push bc
    srl b
    rr c
    add hl, bc
    pop bc
    call gs_div
    ld a, l
    ret

gs_metrics:
    ld a, 7
    call gs_attr
    ld l, (ix+TURN_STATS_BASE)
    ld h, (ix+TURN_STATS_BASE+1)
    call gs_half
    push hl
    ld hl, (_netchesszx_session_state)
    call gs_half
    pop de
    or a
    sbc hl, de
    jr nc, gs_count_ready
    ld hl, 0
gs_count_ready:
    ld a, (_spectrum_game_stats+TURN_STATS_FLAGS)
    bit 6, a
    jr nz, gs_count_empty
    ld a, (_spectrum_journal_pend)
    bit 7, a
    jr z, gs_count_live
gs_count_empty:
    ld hl, 0
gs_count_live:
    ld (gs_count), hl
    push ix
    pop hl
    ld a, (gs_side)
    or a
    jr z, gs_entry_ready
    ld de, TURN_STATS_SIDE_SIZE
    add hl, de
gs_entry_ready:
    ld (gs_entry), hl
    ld hl, gs_rows
gs_metric_loop:
    ld a, (hl)
    or a
    ret z
    ld (gs_row), a
    inc hl
    ld a, (hl)
    inc hl
    push hl
    ld (gs_kind), a
    push af
    call gs_value_col
    ld a, (gs_row)
    ld b, a
    ld hl, gs_spaces+20
    call gs_text
    pop af
    and 15
    ld e, a
    ld d, 0
    ld hl, (gs_entry)
    add hl, de
    ld e, (hl)
    inc hl
    ld d, (hl)
    ex de, hl
    ld a, (gs_kind)
    or a
    jr z, gs_m_time
    ld de, (gs_count)
    ld a, d
    or e
    jr z, gs_m_empty
    ld a, (gs_kind)
    and 0xf0
    cp 0x20
    jr z, gs_m_duration
    jr nc, gs_m_at
    ; AVG: a saturated total has no meaningful mean.
    call gs_limit_flag
    jr nz, gs_m_empty
    ld b, d
    ld c, e
    call gs_div
    jr gs_m_duration
gs_m_at:
    ld a, l
    inc a
    push af
    ld h, 0
    ld de, gs_spec+3
    call gs_uint
    pop af
    jr nz, gs_m_value
    jr gs_m_plus
gs_m_empty:
    ld hl, gs_empty_text
    jr gs_m_text
gs_m_time:
    call gs_duration
    call gs_limit_flag
    jr z, gs_m_value
gs_m_plus:
    ld a, '+'
    call gs_char
    xor a
    ld (de), a
    jr gs_m_value
gs_m_duration:
    call gs_duration
gs_m_value:
    ld hl, gs_spec+3
gs_m_text:
    call gs_value_col
    ld a, (gs_row)
    ld b, a
    call gs_text
    ld a, (gs_kind)
    or a
    call z, gs_m_share
    pop hl
    jp gs_metric_loop

; NZ when this side's total saturated (TOTAL_LIMIT_WHITE << side).
gs_limit_flag:
    ld a, (gs_side)
    ld c, 2
    or a
    jr z, gs_limit_mask
    sla c
gs_limit_mask:
    ld a, (gs_flags)
    and c
    ret

; Right-aligned share after TIME, omitted without time or after saturation.
gs_m_share:
    ld a, (gs_flags)
    and 6
    ret nz
    ld a, (gs_white_share)
    ld c, a
    inc a
    ret z
    ld a, (gs_side)
    or a
    ld a, c
    jr z, gs_share_side
    ld a, 100
    sub c
gs_share_side:
    ld l, a
    ld h, 0
    ld de, gs_spec+3
    call gs_uint
    ld a, '%'
    call gs_char
    xor a
    ld (de), a
    ld a, (gs_row)
    ld b, a
; DE -> NUL of the text at gs_spec+3, B = pixel row: right-align it to end
; one half-column before the next column / the frame (share).
gs_text_right:
    call gs_value_col
    ld a, c
    add a, 12
; A = half-column just past the text's last character (material).
gs_text_end:
    ex de, hl
    ld de, gs_spec+3
    or a
    sbc hl, de
    sub l
    ld c, a
    ld hl, gs_spec+3
    jp gs_text

; HL / BC -> HL quotient, DE remainder. BC <= 32768, nonzero.
gs_div:
    ld de, 0
    ld a, 16
gs_div_bit:
    add hl, hl
    rl e
    rl d
    push hl
    ex de, hl
    or a
    sbc hl, bc
    jr nc, gs_div_take
    add hl, bc
    ex de, hl
    pop hl
    jr gs_div_next
gs_div_take:
    ex de, hl
    pop hl
    inc l
gs_div_next:
    dec a
    jr nz, gs_div_bit
    ret

; HL seconds -> NUL string at gs_spec+3, DE points to its NUL.
; TIME pads minutes to two digits; the other durations do not.
gs_duration:
    ld bc, 3600
    call gs_div
    push de
    ld de, gs_spec+3
    ld a, h
    or l
    jr z, gs_no_hours
    call gs_uint
    ld a, ':'
    call gs_char
    ld a, 1
    jr gs_duration_pad
gs_no_hours:
    ld a, (gs_kind)
    or a
    ld a, 0
    jr nz, gs_duration_pad
    inc a
gs_duration_pad:
    pop hl
    push de
    push af
    ld bc, 60
    call gs_div
    pop bc
    ; Exchange the saved output cursor for seconds; HL retains minutes.
    ex de, hl
    ex (sp), hl
    ex de, hl
    ld a, b
    or a
    jr z, gs_duration_minute
    call gs_uint2
    jr gs_duration_seconds
gs_duration_minute:
    call gs_uint
gs_duration_seconds:
    ld a, ':'
    call gs_char
    pop hl
    jp gs_uint2
gs_uint2:
    ld a, l
    cp 10
    jr nc, gs_uint
    ld a, '0'
    call gs_char
gs_uint:
    push hl
    push de
    call _spectrum_append_u16
    ex de, hl
    ret
gs_char:
    ld (de), a
    inc de
    ret

chess_stats_captures

; Exact font_packed -> font_lut -> expand_2x banner at x32; Next moves down 8 px.
gs_title:
    ld hl, gs_title_text
IFDEF NETCHESSZX_NEXT_BANKING
    ld de, 0x42c4             ; y50
ELSE
    ld de, 0x42a4             ; y42
ENDIF
gs_title_char:
    ld a, (hl)
    or a
    ret z
    push hl
    push de
    sub 32
    ld l, a
    ld h, 0
    ld c, a
    ld b, 0
    add hl, hl
    add hl, bc
    ld bc, gs_asset_base+166
    add hl, bc
    ld b, 3
gs_title_byte:
    ld c, (hl)
    push bc
    push hl
    ld a, c
    rrca
    rrca
    rrca
    rrca
    call gs_title_nibble
    pop hl
    pop bc
    ld a, c
    push bc
    push hl
    call gs_title_nibble
    pop hl
    pop bc
    inc hl
    djnz gs_title_byte
    pop de
    inc e
    pop hl
    inc hl
    jr gs_title_char
gs_title_nibble:
    and 15
    ld l, a
    ld h, 0
    ld bc, gs_asset_base+16
    add hl, bc
    ld a, (hl)
    rrca
    rrca
    rrca
    rrca
    and 15
    ld l, a
    ld h, 0
    ld bc, gs_asset_base
    add hl, bc
    ld a, (hl)
    ld (de), a
    inc d
    ld (de), a
    inc d
    ld a, d
    and 7
    ret nz
    ld a, d
    sub 8
    ld d, a
    ld a, e
    add a, 32
    ld e, a
    ret

; Only FILE attributes change during the reveal; side panels remain live.
; Title starts in row 6 on Next, row 5 elsewhere; result/names stay in rows 8/10.
gs_reveal:
    ld de, gs_reveal_attrs
    ld hl, 0x5800+5*32+1
gs_reveal_row:
    ld a, (de)
    inc de
    inc a
    ret z
    dec a
    jr nz, gs_reveal_cells
IFDEF NETCHESSZX_NEXT_BANKING
    ld a, 0x38                ; standard gray PAPER, black INK on every Next theme
ELSE
    ld a, (_netchesszx_board_light_attr)
ENDIF
gs_reveal_cells:
    push de
    push hl
    ld b, 16
gs_reveal_cell:
    ld (hl), a
    inc hl
    djnz gs_reveal_cell
    pop hl
    ld de, 32
    add hl, de
    push hl
    call _spectrum_frame_wait
    pop hl
    pop de
    jr gs_reveal_row
gs_reveal_attrs:
IFDEF NETCHESSZX_NEXT_BANKING
    defb 7,0x47,7,0,7,0,7,7,7,7,7,6,7,7,7,6,255
ELSE
    defb 0x47,7,7,0,7,0,7,7,7,7,7,6,7,7,7,6,255
ENDIF

; y, kind << 4 | side-entry offset: 0 TIME, 1 AVG, 2 duration, 3 AT.
gs_rows:
    defb 91,0x00, 97,0x10, 103,0x22, 109,0x34, 115,0x25, 121,0x37, 0
gs_labels:
    defb 91,3,"TIME",0,97,3,"AVG",0,103,3,"MAX",0,109,3,"AT",0
    defb 115,3,"MIN",0,121,3,"AT",0,gs_y_captured,3,"CAPTURED:",0
    defb gs_y_captured,gs_col_black,"CAPTURED:",0
    defb gs_y_footer,12,"ANY KEY: BACK",0,0
gs_title_text: defb "GAME STATS",0
gs_over: defb "GAME OVER",0
gs_in_progress: defb "IN PROGRESS",0
gs_partial: defb "PARTIAL: SINCE LOAD",0
gs_empty_text: defb "--",0
gs_spaces: defs 32,32
    defb 0
gs_white: defb "WHITE",0
gs_black: defb "BLACK",0
gs_disc_white: defb 7,128,8,64,8,64,8,64,8,64,7,128
gs_disc_black: defb 7,128,15,192,15,192,15,192,15,192,7,128
chess_stats_weights
gs_render_end:
