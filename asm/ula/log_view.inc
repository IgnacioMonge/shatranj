IFDEF NETCHESSZX_NEXT
; Next runs the row heads beside the log view in the extension bank;
; ULA builds run them from GUI_LOG (asm/overlay/gui_log/log_at.inc).
_spectrum_render_move_at:
    ld de, NETCHESSZX_MOVE_LINES_BASE
    ld bc, NETCHESSZX_INFO_MOVES_FIRST_Y * 256 + NETCHESSZX_MOVE_SLOT_SIZE
    jr render_log_at

render_log_at:
    ld (move_ptr), hl
    or a
    sbc hl, de
    ld d, b
    ld b, 0
render_log_at_row_loop:
    ld a, l
    cp c
    jr c, render_log_at_row_ready
    sub c
    ld l, a
    inc b
    jr render_log_at_row_loop
render_log_at_row_ready:
    ld a, d
render_log_at_y_loop:
    inc b
    dec b
    jr z, render_log_at_y_ready
    add a, NETCHESSZX_INFO_TIGHT_LINE_STEP
    djnz render_log_at_y_loop
render_log_at_y_ready:
    ld (tmp_scan), a
    dec a
    ld b, NETCHESSZX_INFO_TIGHT_LINE_STEP
    call clear_right_pixel_band_abs
    ld a, 1
    ld (render_skip_clear), a
ENDIF
; Every move row sits above the chat area; the Y alone picks the renderer.
ASSERT NETCHESSZX_INFO_MOVES_FIRST_Y + (NETCHESSZX_MOVE_ROWS - 1) * NETCHESSZX_INFO_TIGHT_LINE_STEP < NETCHESSZX_INFO_CHAT_FIRST_Y
render_current_log_line:
    ld a, (tmp_scan)
    cp NETCHESSZX_INFO_CHAT_FIRST_Y
    jp nc, render_chat_current_line

render_move_current_line:
    ld a, ATTR_TEXT
    ld (current_attr), a
    ld hl, (move_ptr)
    ld a, (tmp_scan)
    ld b, a
    ld c, NETCHESSZX_INFO_TEXT_COL
    call draw_ikkle_text_abs_y
    ld hl, (move_ptr)
    ld de, NETCHESSZX_MOVE_BLACK_OFFSET
    add hl, de
    ld a, (tmp_scan)
    ld b, a
    ld c, NETCHESSZX_MOVE_BLACK_COL
    jp draw_ikkle_text_abs_y

; ULA builds assemble the log scroll into GUI_LOG, its only caller.
IFDEF NETCHESSZX_NEXT
INCLUDE "asm/ula/log_scroll.inc"
ENDIF

_spectrum_render_moves:
    ld de, NETCHESSZX_INFO_MOVES_CLEAR_Y * 256 + NETCHESSZX_INFO_MOVES_CLEAR_HEIGHT
    ld bc, NETCHESSZX_MOVE_ROWS * 256 + NETCHESSZX_MOVE_SLOT_SIZE
    ld a, NETCHESSZX_INFO_MOVES_FIRST_Y
    jr render_log_rows

_spectrum_render_chat:
    ld de, NETCHESSZX_INFO_CHAT_CLEAR_Y * 256 + NETCHESSZX_INFO_CHAT_CLEAR_HEIGHT
    ld bc, NETCHESSZX_CHAT_ROWS * 256 + NETCHESSZX_CHAT_SLOT_SIZE
    ld a, NETCHESSZX_INFO_CHAT_FIRST_Y
; D/E = clear band Y/height, B/C = rows/slot size, A = first row Y.
render_log_rows:
    ld (move_ptr), hl
    ld (tmp_scan), a
    push bc
    ld a, d
    ld b, e
    call clear_right_pixel_band_abs
    pop bc
rlr_loop:
    push bc
    call render_current_log_line
    pop bc
    ld hl, (move_ptr)
    ld e, c
    ld d, 0
    add hl, de
    ld (move_ptr), hl
    ld a, (tmp_scan)
    add a, NETCHESSZX_INFO_TIGHT_LINE_STEP
    ld (tmp_scan), a
    djnz rlr_loop
    ret

IFDEF NETCHESSZX_NEXT
_spectrum_render_chat_at:
    ld de, NETCHESSZX_CHAT_LINES_BASE
    ld bc, NETCHESSZX_INFO_CHAT_FIRST_Y * 256 + NETCHESSZX_CHAT_SLOT_SIZE
    jp render_log_at

ENDIF

render_chat_current_line:
    ld a, ATTR_TEXT
    ld (current_attr), a
    ld hl, (move_ptr)
    ld a, (hl)
    and 0x7f
    ; Chat is black-paper UI: these glyph choices are intentionally inverted
    ; versus the white-paper move header.
    cp 'B'
    ld hl, chat_icon_white
    jr z, rc_draw_label
    cp 'W'
    ld hl, chat_icon_black
    jr z, rc_draw_label
    jr rc_draw_ikkle_line
rc_draw_label:
    call draw_chat_icon_at
    ld a, ATTR_TEXT
    ld (current_attr), a
rc_draw_ikkle_line:
    ld hl, (move_ptr)
    inc hl
    ld a, (tmp_scan)
    ld b, a
    ld c, NETCHESSZX_CHAT_TIME_COL
    jp draw_ikkle_text_abs_y

draw_chat_icon_at:
    ex de, hl
    ld a, (tmp_scan)
    ld c, NETCHESSZX_CHAT_ICON_BYTE_COL

; DE = 5-byte pattern pointer, A = top pixel Y, C = screen byte column.
blit_5_scanlines:
    call compute_pixel_base
    ld a, c
    add a, l
    ld l, a
    ld b, 5
b5s_loop:
    ld a, (de)
    ld (hl), a
    inc de
    call pixel_down_hl
    djnz b5s_loop
    ret

_spectrum_render_input:
    ld (notice_ptr), hl
    ld a, NETCHESSZX_INPUT_ROW
    ld c, ATTR_TEXT
    call clear_text_row
    ld a, ATTR_TEXT
    ld (current_attr), a
    ld b, NETCHESSZX_INPUT_ROW
    ld c, 0
    ld d, 1
    ld hl, input_prompt_msg
    call draw_text64_line_attr_fast
    ld b, NETCHESSZX_INPUT_ROW
    ld c, 2
    ld d, 31                  ; bytes: 62 half-width glyphs, bounded to 0x57ff
    ld hl, (notice_ptr)
    jp draw_text64_line_attr_fast

_spectrum_render_input_cell:
    ld a, (hl)
    add a, 2
    cp 64
    ret nc
    ld d, a
    inc hl
    ld a, (hl)
    ld (tmp_char), a
    inc hl
    ld a, (hl)
    ld (mark_mode), a

    ld a, d
    ld (tmp_col), a
    ld a, NETCHESSZX_INPUT_ROW
    ld (tmp_row), a

    ld a, ATTR_TEXT
    ld (current_attr), a
    ld a, (tmp_char)
    call draw_char64_at_tmp

    ld a, (mark_mode)
    or a
    ret z
    jp draw_input_cursor_at_tmp
