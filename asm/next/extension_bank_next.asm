SECTION code_user

INCLUDE "next_graphics_defs.asm"

; Stable entry table used by resident screen stubs.
    jp _spectrum_render_board
    jp _spectrum_render_board_area
    jp _spectrum_render_board_coords
    jp _spectrum_render_board_coord_mark
    jp _spectrum_render_status
    jp next_retired_timer_char
    jp _spectrum_render_clock
    jp _spectrum_render_game_timer_clear
    jp next_retired_timer_char   ; retain retired slots; no resident stubs
    jp next_retired_timer_char
    jp _spectrum_render_turn_label
    jp _spectrum_render_notice
    jp _spectrum_render_notice_error
    jp _spectrum_render_notice_success
    jp _spectrum_render_connection
    jp _spectrum_render_menu
    jp _spectrum_info_show_game
    jp _spectrum_info_show_setup
    jp _spectrum_info_show_game_setup
    jp _spectrum_render_ikkle_at
    jp _spectrum_render_ikkle_abs_at
    jp _spectrum_render_fileui_select
    jp _spectrum_render_fileui_frame
    jp _spectrum_info_show_preflight
    jp _spectrum_info_clear_tail
    jp _spectrum_info_line
    jp set_square_attr_2x2
    jp _spectrum_next_sprites_hide_all
    jp draw_char64_pixels_at_tmp
    jp _spectrum_key_edit_pressed
    jp _spectrum_input_flush_until_release
    jp _spectrum_input_suppress_until_release
    jp _spectrum_input_frame_tick
    jp _netchesszx_board_theme_apply
    jp compute_screen_base
    jp compute_attr_base
    jp draw_one_board_square
    jp next_marker_set_hint_current_square
    jp next_retired_timer_char   ; retired: its callers are in this page
    jp draw_square_mark
    jp next_draw_legal_hints
    jp clear_right_pixel_band_abs
    jp next_retired_timer_char   ; retired: only log_view used it
    jp compute_pixel_base
    jp pixel_down_hl
    jp next_retired_timer_char   ; retired: only log_view used it
    jp draw_text64_line_attr_fast
    jp next_retired_timer_char   ; retired: only log_view used it
    jp next_retired_timer_char   ; retired: only log_view used it
    jp next_graphics_bank_init
    jp next_graphics_bank_set
    jp next_graphics_bank_about
    jp _spectrum_render_move_at
    jp _spectrum_render_moves
    jp _spectrum_render_chat
    jp _spectrum_render_chat_at
    jp _spectrum_render_input
    jp _spectrum_render_input_cell
    jp _spectrum_render_moves_scroll
    jp _spectrum_render_chat_scroll

next_retired_timer_char:
    ret

INCLUDE "asm/next/screen.asm"
INCLUDE "asm/next/graphics_bank_next.asm"
