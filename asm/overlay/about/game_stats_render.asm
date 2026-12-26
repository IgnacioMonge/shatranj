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
IFDEF NETCHESSZX_NEXT_BANKING
EXTERN pixel_down_hl
ENDIF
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
; the image. Entry zeroes gs_zero, gs_side and the gs_spec header; every
; other byte is written before it is read. Nothing this page calls touches
; the scratch.
gs_zero EQU gs_scratch          ; empty timing record and game slot
gs_side EQU gs_zero + TURN_STATS_SIZE + GAME_STATS_SLOT_SIZE
gs_spec EQU gs_side + 1         ; y, column, attr, text of up to 32 characters
gs_buffer EQU gs_spec + 3
gs_flags EQU gs_buffer + 33
gs_kind EQU gs_flags + 1
gs_white_share EQU gs_kind + 1
gs_count EQU gs_white_share + 1
gs_entry EQU gs_count + 2
gs_material EQU gs_entry + 2    ; capture panel workspace, last
; Pixel rows of the 4x4 text; columns are ikkle half-columns. Text calls
; take them as B = column, C = pixel row.
gs_y_result EQU 66
gs_y_partial EQU 74
gs_y_names EQU 82
gs_y_metrics EQU 91             ; six rows, 6 pixels apart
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
    ; The empty record starts past every ply, so it counts no moves.
    dec bc
    ld (gs_zero+TURN_STATS_BASE), bc
    ld ix, gs_zero
    ld a, (_spectrum_journal_pend)
    bit 7, a
    jr nz, gs_sample_empty
    ld a, (_spectrum_game_stats+TURN_STATS_FLAGS)
    bit 6, a
    jr nz, gs_sample_empty
    ld ix, _spectrum_game_stats
    jr gs_sample_ready
gs_sample_empty:
    rlca
    rlca
    and 1                       ; bit 6 -> PARTIAL
gs_sample_ready:
    ld (gs_flags), a
    ld a, (_spectrum_gui_about_visible_state)
    cp 3
    jr z, gs_update_page
    call _spectrum_render_fileui_frame
    ld hl, 0x5800+5*32+1
    ld e, 16
gs_hide_row:
    xor a
    call gs_fill_row
    dec e
    jr nz, gs_hide_row
    ; FILE's header rule would cut through the result bar.
    ld hl, 0x4801               ; row 8
    call gs_fill_row
    call gs_title
gs_names_loop:
    call gs_names
    call gs_next_side
    jr nz, gs_names_loop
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
    ld bc, 2*256+gs_y_result
    call gs_blank_row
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
    ld c, gs_y_result
    call gs_center
gs_result_done:
    ; White's rounded share of both totals, 255 without recorded time. Scales
    ; the 17-bit sum below 640 so white*100 + sum/2 fits 16 bits
    ; (common/stats/turn_stats.c: turn_stats_white_share).
    ld l, (ix+0)
    ld h, (ix+1)
    ld e, (ix+TURN_STATS_SIDE_SIZE)
    ld d, (ix+TURN_STATS_SIDE_SIZE+1)
    push hl
    add hl, de
    pop de
    jr c, gs_share_half
    ld a, h
    or l
    ld a, 255
    jr z, gs_share_ready
gs_share_scale:
    ld bc, 640
    or a
    sbc hl, bc
    add hl, bc
    jr c, gs_share_div
gs_share_half:                  ; carry = the sum's 17th bit
    rr h
    rr l
    srl d
    rr e
    jr gs_share_scale
gs_share_div:
    ld b, h
    ld c, l
    srl h
    rr l
    ld a, 100
gs_share_times:
    add hl, de
    dec a
    jr nz, gs_share_times
    call gs_div
    ld a, l
gs_share_ready:
    ld (gs_white_share), a
gs_side_loop:
    call gs_metrics
    call chess_stats_render_captures
    call gs_next_side
    jr nz, gs_side_loop
    ; PARTIAL qualifies the whole sample: the row between result and names.
    ld a, 7
    call gs_attr
    ld bc, 2*256+gs_y_partial
    call gs_blank_row
    ld a, (gs_flags)
    rra
    ld hl, gs_partial
    ld c, gs_y_partial
    call c, gs_center
    ld a, (_spectrum_gui_about_visible_state)
    cp 3
    call nz, gs_reveal
    pop iy
    pop ix
    ld hl, 1
    ret

; White first; Z when both sides are done.
gs_next_side:
    ld hl, gs_side
    ld a, (hl)
    xor 1
    ld (hl), a
    ret

; HL=string, C=pixel row. Centre within the 32 ikkle columns of FILE.
gs_center:
    push hl
    ld b, 36                    ; 32 columns from column 2
gs_length:
    ld a, (hl)
    or a
    jr z, gs_length_done
    inc hl
    djnz gs_length
gs_length_done:
    ; The approved 17-character result starts at x40 on the 4-pixel grid.
    ld a, b
    cp 36-17
    jr nz, gs_center_width
    inc b
gs_center_width:
    srl b
    pop hl
    jr gs_text

; A spaces and a NUL in gs_buffer; returns HL=gs_buffer, keeps BC and DE.
gs_fill:
    push bc
    ld b, a
    ld hl, gs_buffer
gs_fill_char:
    ld (hl), ' '
    inc hl
    djnz gs_fill_char
    ld (hl), b
    pop bc
    ld hl, gs_buffer
    ret

gs_blank_row:
    ld a, 32
    call gs_fill
    jr gs_text
; HL=string, B=white's column, C=pixel row; black's blocks share one column.
gs_side_text:
    ld a, (gs_side)
    or a
    jr z, gs_text
    ld b, gs_col_black
; HL=string of at most 32 characters. Returns HL past its NUL.
gs_text:
    ld (gs_spec), bc
    ld de, gs_buffer
gs_copy_text:
    ld a, (hl)
    ldi
    or a
    jr nz, gs_copy_text
    push hl
    ld hl, gs_spec
    call _spectrum_render_ikkle_abs_at
    pop hl
    ret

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
gs_specs_next:
    ld c, a
    inc hl
    ld b, (hl)
    inc hl
    call gs_text
gs_specs:
    ld a, (hl)
    or a
    jr nz, gs_specs_next
    ret

gs_names:
    ld hl, (_netchesszx_local_color)
    ld a, (gs_side)
    xor l
    ld hl, PLAYER_NAME
    jr z, gs_name_side
    ld hl, PEER_NAME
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
    ld bc, 5*256+gs_y_names
    call gs_side_text
    ; Both discs start 4 px inside their 64-pixel half of the page, three
    ; pixels into a byte; patterns already span two bytes.
    ld hl, 0x4941               ; y 81
    ld de, gs_disc_white
    ld a, (gs_side)
    or a
    jr z, gs_disc_start
    ld l, 0x49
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

gs_metrics:
    ld a, 7
    call gs_attr
    ld l, (ix+TURN_STATS_BASE)
    ld h, (ix+TURN_STATS_BASE+1)
    call gs_half
    ex de, hl
    ld hl, (_netchesszx_session_state)
    call gs_half
    or a
    sbc hl, de
    jr nc, gs_count_ready
    ld hl, 0
gs_count_ready:
    ld (gs_count), hl
    push ix
    pop hl
    ld a, (gs_side)
    add a, a
    add a, a
    add a, a
ASSERT TURN_STATS_SIDE_SIZE == 8
    ld e, a
    ld d, 0
    add hl, de
    ld (gs_entry), hl
    ld hl, gs_rows
    ld bc, gs_col_white*256+gs_y_metrics
gs_metric_loop:
    ld a, (hl)
    inc hl
    push hl
    push bc
    ld (gs_kind), a
    and 15
    ld e, a
    ld d, 0
    ld hl, (gs_entry)
    add hl, de
    ld e, (hl)
    inc hl
    ld d, (hl)
    ; One 12-character field: the value, its blanks and TIME's share.
    ld a, 12
    call gs_fill
    ex de, hl                   ; HL = value, DE = cursor
    ld a, (gs_kind)
    sub 0x10
    jr c, gs_m_time
    ld bc, (gs_count)
    ld a, b
    or c
    jr z, gs_m_empty
    ld a, (gs_kind)
    cp 0x20
    jr c, gs_m_average
    cp 0x30
    jr c, gs_m_duration
    ld h, 0
    ld a, l
    inc a
    push af
    call gs_uint
    pop af
    jr nz, gs_m_value
gs_m_plus:
    ld a, '+'
    call gs_char
    jr gs_m_value
gs_m_empty:
    ld a, '-'
    call gs_char
    call gs_char
    jr gs_m_value
gs_m_average:
    ; A saturated total has no meaningful mean.
    call gs_limit_flag
    jr nz, gs_m_empty
    call gs_div
gs_m_duration:
    call gs_duration
gs_m_value:
    ld a, ' '                   ; over the number's NUL
    ld (de), a
    ld b, '0'                   ; m:ss drops the minutes' leading zero
gs_m_show:
    ld hl, gs_buffer
    ld a, (hl)
    cp b
    jr nz, gs_m_text
    inc hl
gs_m_text:
    pop bc
    push bc
    call gs_side_text
    pop bc
    pop hl
    ld a, c
    add a, 6
    ld c, a
    cp gs_y_metrics+6*6
    jr nz, gs_metric_loop
    ret
gs_m_time:
    call gs_duration
    call gs_limit_flag
    jr nz, gs_m_plus
    ld a, ' '
    ld (de), a
    ; Right-aligned share, omitted without time or after saturation.
    ld a, (gs_flags)
    and 6
    jr nz, gs_m_time_ready
    ld a, (gs_white_share)
    ld l, a
    inc a
    jr z, gs_m_time_ready
    ld a, (gs_side)
    or a
    jr z, gs_share_side
    ld a, 100
    sub l
    ld l, a
gs_share_side:
    ld de, gs_buffer+8
    call gs_uint3
    ld a, '%'
    call gs_char
gs_m_time_ready:
    ld b, 0                     ; TIME keeps mm:ss
    jr gs_m_show

; NZ when this side's total saturated (TOTAL_LIMIT_WHITE << side).
gs_limit_flag:
    ld a, (gs_side)
    inc a
    add a, a
    push hl
    ld hl, gs_flags
    and (hl)
    pop hl
    ret

; HL / BC -> HL quotient, BC remainder; keeps DE. BC <= 32768, nonzero.
gs_div:
    push de
    ex de, hl
    ld hl, 0
    ld a, 16
gs_div_bit:
    ex de, hl
    add hl, hl
    ex de, hl
    adc hl, hl
    sbc hl, bc
    jr nc, gs_div_take
    add hl, bc
    dec e
gs_div_take:
    inc e
    dec a
    jr nz, gs_div_bit
    ld b, h
    ld c, l
    ex de, hl
    pop de
    ret

; HL seconds -> [h:]mm:ss and a NUL at DE, which returns on the NUL.
gs_duration:
    ld bc, 3600
    call gs_div
    push bc
    ld a, l
    or a
    jr z, gs_minutes
    call gs_uint
    call gs_colon
gs_minutes:
    pop hl
    ld bc, 60
    call gs_div
    push bc
    call gs_uint2
    call gs_colon
    pop hl
gs_uint2:
    ld a, l
    cp 10
    ld a, '0'
    call c, gs_char
; HL -> decimal and a NUL at DE, which returns on the NUL.
gs_uint:
    push hl
    push de
    call _spectrum_append_u16
    ex de, hl
    ret
gs_colon:
    ld a, ':'
gs_char:
    ld (de), a
    inc de
    ret
; L -> right-aligned in the three blanks at DE.
gs_uint3:
    ld h, 0
    ld a, l
    cp 100
    jr nc, gs_uint
    inc de
    cp 10
    jr nc, gs_uint
    inc de
    jr gs_uint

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
    inc hl
    push hl
    push de
    sub 32                      ; three packed bytes per character
    ld c, a
    add a, a
    add a, c
    ld c, a
    ld b, 0
    ld hl, gs_asset_base+166
    add hl, bc
    ld b, 3
gs_title_byte:
    push hl
    ld c, (hl)
    ld a, c
    rrca
    rrca
    rrca
    rrca
    call gs_title_nibble
    ld a, c
    call gs_title_nibble
    pop hl
    inc hl
    djnz gs_title_byte
    pop de
    inc e
    pop hl
    jr gs_title_char
gs_title_nibble:
    and 15
    add a, (gs_asset_base+16)&255
    ld l, a
    ld h, gs_asset_base/256
    ld a, (hl)
    rrca
    rrca
    rrca
    rrca
    and 15
    add a, gs_asset_base&255
    ld l, a                 ; same page
    ld a, (hl)
    ld (de), a
    inc d
    ld (de), a
    ex de, hl
    call pixel_down_hl
    ex de, hl
    ret

; A into the 16 page cells at HL, which moves 32 bytes on. Clobbers BC.
gs_fill_row:
    ld b, 16
gs_fill_cell:
    ld (hl), a
    inc hl
    djnz gs_fill_cell
    ld c, 16
    add hl, bc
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
    call gs_fill_row
    push hl
    push de
    call _spectrum_frame_wait
    pop de
    pop hl
    jr gs_reveal_row
gs_reveal_attrs:
IFDEF NETCHESSZX_NEXT_BANKING
    defb 7,0x47,7,0,7,0,7,7,7,7,7,6,7,7,7,6,255
ELSE
    defb 0x47,7,7,0,7,0,7,7,7,7,7,6,7,7,7,6,255
ENDIF

; kind << 4 | side-entry offset: 0 TIME, 1 AVG, 2 duration, 3 AT.
gs_rows:
    defb 0x00, 0x10, 0x22, 0x34, 0x25, 0x37
gs_labels:
    defb 91,3,"TIME",0,97,3,"AVG",0,103,3,"MAX",0,109,3,"AT",0
    defb 115,3,"MIN",0,121,3,"AT",0
    defb gs_y_footer,12,"ANY KEY: BACK",0,0
gs_title_text: defb "GAME STATS",0
gs_over: defb "GAME OVER",0
gs_in_progress: defb "IN PROGRESS",0
gs_partial: defb "PARTIAL: SINCE LOAD",0

gs_white: defb "WHITE",0
gs_black: defb "BLACK",0
gs_disc_white: defb 7,128,8,64,8,64,8,64,8,64
gs_disc_black: defb 7,128,15,192,15,192,15,192,15,192,7,128 ; white ends here
chess_stats_pieces
gs_render_end:
