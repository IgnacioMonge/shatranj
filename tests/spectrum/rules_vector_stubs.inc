; Display and theme symbols rules_stub.asm links against, for the vector
; harnesses; included after their code so nothing falls through into it.
PUBLIC _spectrum_board_view_redraw_square
PUBLIC _netchesszx_board_theme_index
PUBLIC _netchesszx_hinted_rows
PUBLIC _spectrum_board_view_flipped
PUBLIC board_theme_hint_inks
PUBLIC compute_square_bc
PUBLIC compute_attr_base
PUBLIC set_square_attr_2x2
PUBLIC compute_screen_base
PUBLIC board_row
PUBLIC board_col
PUBLIC tmp_attr
PUBLIC render_square_hint_loaded

_spectrum_board_view_redraw_square:
compute_square_bc:
set_square_attr_2x2:
render_square_hint_loaded:
    ret

; A Next-built draw_square_hint offsets these bases by at most 0x07FF: its attribute read
; and dots stay in 0x4000..0x47FF, below the image loaded at 0x8000.
compute_attr_base:
compute_screen_base:
    ld hl, 0x4000
    ret

_netchesszx_board_theme_index: DEFB 0
_netchesszx_hinted_rows: DEFS 8, 0
_spectrum_board_view_flipped: DEFB 0
board_theme_hint_inks: DEFB 0
board_row: DEFB 0
board_col: DEFB 0
tmp_attr: DEFB 0
