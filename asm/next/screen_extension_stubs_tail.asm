set_square_attr_2x2:                  call next_ext_call
                                      DEFB next_ext_set_square_attr_2x2 - next_extension_org
EXTERN next3d_suspend

_spectrum_next_sprites_hide_all:     call next3d_suspend
                                     call next_ext_call
                                     DEFB next_ext_sprites_hide_all - next_extension_org
draw_char64_pixels_at_tmp:           call next_ext_call
                                     DEFB next_ext_draw_char64 - next_extension_org
_spectrum_key_edit_pressed:          call next_ext_call
                                     DEFB next_ext_key_edit_pressed - next_extension_org
_spectrum_input_flush_until_release: call next_ext_call
                                     DEFB next_ext_input_flush - next_extension_org
_spectrum_input_suppress_until_release: call next_ext_call
                                     DEFB next_ext_input_suppress - next_extension_org
_spectrum_input_frame_tick:          call next_ext_call
                                     DEFB next_ext_input_frame_tick - next_extension_org
_netchesszx_board_theme_apply:       call next_ext_call
                                     DEFB next_ext_board_theme_apply - next_extension_org
compute_screen_base:                 call next_ext_call
                                     DEFB next_ext_compute_screen_base - next_extension_org
compute_attr_base:                   call next_ext_call
                                     DEFB next_ext_compute_attr_base - next_extension_org
draw_one_board_square:               call next_ext_call
                                     DEFB next_ext_draw_one_board_square - next_extension_org
next_marker_set_hint_current_square: call next_ext_call
                                     DEFB next_ext_marker_set_hint - next_extension_org
next_marker_set_mark_current_square: call next_ext_call
                                     DEFB next_ext_marker_set_mark - next_extension_org
draw_square_mark:                    call next_ext_call
                                     DEFB next_ext_draw_square_mark - next_extension_org
next_draw_legal_hints:               call next_ext_call
                                     DEFB next_ext_draw_legal_hints - next_extension_org
clear_right_pixel_band_abs:          call next_ext_call
                                     DEFB next_ext_clear_right_pixel_band - next_extension_org
compute_pixel_base:                  call next_ext_call
                                     DEFB next_ext_compute_pixel_base - next_extension_org
pixel_down_hl:                       call next_ext_call
                                     DEFB next_ext_pixel_down_hl - next_extension_org
draw_text64_line_attr_fast:          call next_ext_call
                                     DEFB next_ext_draw_text64_line_attr - next_extension_org
; Log panel renderer (asm/ula/log_view.inc) in the extension bank.
PUBLIC _spectrum_render_moves_scroll, _spectrum_render_chat_scroll
_spectrum_render_move_at:            call next_ext_call
                                     DEFB next_ext_render_move_at - next_extension_org
_spectrum_render_moves:              call next_ext_call
                                     DEFB next_ext_render_moves - next_extension_org
_spectrum_render_chat:               call next_ext_call
                                     DEFB next_ext_render_chat - next_extension_org
_spectrum_render_chat_at:            call next_ext_call
                                     DEFB next_ext_render_chat_at - next_extension_org
_spectrum_render_input:              call next_ext_call
                                     DEFB next_ext_render_input - next_extension_org
_spectrum_render_input_cell:         call next_ext_call
                                     DEFB next_ext_render_input_cell - next_extension_org
_spectrum_render_moves_scroll:       call next_ext_call
                                     DEFB next_ext_render_moves_scroll - next_extension_org
_spectrum_render_chat_scroll:        call next_ext_call
                                     DEFB next_ext_render_chat_scroll - next_extension_org
