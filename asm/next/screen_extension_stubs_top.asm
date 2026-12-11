PUBLIC _spectrum_render_ikkle_at
PUBLIC _spectrum_render_ikkle_abs_at
PUBLIC _spectrum_render_fileui_select
PUBLIC _spectrum_render_fileui_frame
EXTERN next3d_refresh, next3d_mode, next3d_mark_coord

_spectrum_render_board:              call next3d_refresh
                                     call next_ext_call
                                     DEFB next_ext_render_board - next_extension_org
_spectrum_render_board_area:         call next3d_refresh
                                     call next_ext_call
                                     DEFB next_ext_render_board_area - next_extension_org
_spectrum_render_board_coords:       call next_ext_call
                                     DEFB next_ext_render_board_coords - next_extension_org
_spectrum_render_board_coord_mark:   ld a, (next3d_mode)
                                     or a
                                     jp nz, next3d_mark_coord
                                     call next_ext_call
                                     DEFB next_ext_render_board_coord_mark - next_extension_org
_spectrum_render_status:             call next_ext_call
                                     DEFB next_ext_render_status - next_extension_org
_spectrum_render_status_error:       call next_ext_call
                                     DEFB next_ext_render_status_error - next_extension_org
_spectrum_render_clock:              call next_ext_call
                                     DEFB next_ext_render_clock - next_extension_org
_spectrum_render_game_timer_clear:   call next_ext_call
                                     DEFB next_ext_render_game_timer_clear - next_extension_org
_spectrum_render_turn_label:         call next_ext_call
                                     DEFB next_ext_render_turn_label - next_extension_org
_spectrum_render_notice:             call next_ext_call
                                     DEFB next_ext_render_notice - next_extension_org
_spectrum_render_notice_error:       call next_ext_call
                                     DEFB next_ext_render_notice_error - next_extension_org
_spectrum_render_notice_success:     call next_ext_call
                                     DEFB next_ext_render_notice_success - next_extension_org
_spectrum_render_connection:         call next_ext_call
                                     DEFB next_ext_render_connection - next_extension_org
_spectrum_render_menu:               call next_ext_call
                                     DEFB next_ext_render_menu - next_extension_org
_spectrum_info_show_game:            call next_ext_call
                                     DEFB next_ext_info_show_game - next_extension_org
_spectrum_info_show_setup:           call next_ext_call
                                     DEFB next_ext_info_show_setup - next_extension_org
_spectrum_info_show_game_setup:      call next_ext_call
                                     DEFB next_ext_info_show_game_setup - next_extension_org
_spectrum_render_ikkle_at:           call next_ext_call
                                     DEFB next_ext_render_ikkle_at - next_extension_org
_spectrum_render_ikkle_abs_at:       call next_ext_call
                                     DEFB next_ext_render_ikkle_abs_at - next_extension_org
_spectrum_render_fileui_select:      call next_ext_call
                                     DEFB next_ext_render_fileui_select - next_extension_org
_spectrum_render_fileui_frame:       call next_ext_call
                                     DEFB next_ext_render_fileui_frame - next_extension_org
_spectrum_info_show_preflight:       call next_ext_call
                                     DEFB next_ext_info_show_preflight - next_extension_org
_spectrum_info_clear_tail:           call next_ext_call
                                     DEFB next_ext_info_clear_tail - next_extension_org
_spectrum_info_line:                 call next_ext_call
                                     DEFB next_ext_info_line - next_extension_org
