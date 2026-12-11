; Log row heads: GUI_LOG is their only caller. They pick the row of HL
; and clear it, then the resident render_current_log_line paints it.
_spectrum_render_chat_at:
    ld de, chat_lines
    ld bc, NETCHESSZX_INFO_CHAT_FIRST_Y * 256 + NETCHESSZX_CHAT_SLOT_SIZE
    jr render_log_at

_spectrum_render_move_at:
    ld de, move_lines
    ld bc, NETCHESSZX_INFO_MOVES_FIRST_Y * 256 + NETCHESSZX_MOVE_SLOT_SIZE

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
    jp render_current_log_line
