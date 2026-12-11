SECTION code_user

PUBLIC _spectrum_render_board
PUBLIC _spectrum_render_board_area
PUBLIC _spectrum_restore_game_center
PUBLIC _spectrum_render_status
PUBLIC _spectrum_render_status_error
PUBLIC _spectrum_render_clock
PUBLIC _spectrum_render_game_timer_clear
PUBLIC _spectrum_render_turn_label
PUBLIC _spectrum_render_notice
PUBLIC _spectrum_render_notice_error
PUBLIC _spectrum_render_notice_success
PUBLIC _spectrum_render_connection
PUBLIC _spectrum_render_menu
PUBLIC _spectrum_info_show_game
PUBLIC _spectrum_render_board_coord_mark
IFNDEF NETCHESSZX_CLASSIC_BOOT
PUBLIC _spectrum_info_show_setup
PUBLIC _spectrum_info_show_game_setup
ELSE
PUBLIC game_setup_msg
PUBLIC session_setup_msg
ENDIF
PUBLIC _spectrum_info_show_preflight
PUBLIC _spectrum_info_clear_tail
PUBLIC _spectrum_info_line
PUBLIC _spectrum_render_board_coords
PUBLIC _spectrum_render_square
PUBLIC _spectrum_render_square_attr
PUBLIC _spectrum_render_square_with_hint
PUBLIC _spectrum_render_square_mark
PUBLIC _spectrum_render_square_mark_with_hint
PUBLIC compute_square_bc
PUBLIC compute_attr_base
PUBLIC set_square_attr_2x2
PUBLIC compute_screen_base
PUBLIC board_row
PUBLIC board_col
PUBLIC tmp_attr
PUBLIC tmp_row
PUBLIC tmp_col
PUBLIC tmp_char
PUBLIC tmp_scan
PUBLIC draw_char64_pixels_at_tmp
PUBLIC _spectrum_render_moves
PUBLIC _spectrum_render_chat
PUBLIC _spectrum_render_input
PUBLIC _spectrum_render_input_cell
PUBLIC _spectrum_input_frame_tick
PUBLIC _netchesszx_board_theme_apply
PUBLIC _spectrum_input_parse_move
PUBLIC _netchesszx_setup_render_edit_line
PUBLIC _netchesszx_setup_compute_visible
PUBLIC _netchesszx_setup_paint_attrs
PUBLIC _netchesszx_setup_render_overlay
PUBLIC _netchesszx_setup_step_overlay
PUBLIC _netchesszx_setup_dispatch_overlay
PUBLIC _netchesszx_setup_time_ui
PUBLIC _netchesszx_setup_time_init
PUBLIC _netchesszx_setup_time_commit
PUBLIC _netchesszx_setup_nav_key_alias
PUBLIC _netchesszx_confirm_key_alias
PUBLIC _netchesszx_asm_timer_game
PUBLIC _netchesszx_asm_timer_clock
PUBLIC _netchesszx_asm_menu_roll
PUBLIC _netchesszx_asm_menu_key
PUBLIC _netchesszx_config_load_overlay
PUBLIC _netchesszx_config_save_overlay
PUBLIC _netchesszx_config_defaults_overlay
PUBLIC _spectrum_board_view_redraw_square
PUBLIC _spectrum_board_view_flipped

EXTERN _spectrum_gui_board_flipped
EXTERN _spectrum_gui_board_pieces_visible
EXTERN _spectrum_gui_redraw_square
EXTERN _netchesszx_movement_hints
EXTERN _netchesszx_hinted_rows
EXTERN _netchesszx_board_theme_index
EXTERN _netchesszx_board_light_attr
EXTERN _netchesszx_board_dark_attr
EXTERN _spectrum_overlay_exec
EXTERN _spectrum_overlay_exec_cached
EXTERN _spectrum_gui_edit_tick
EXTERN _spectrum_gui_about_visible_state
EXTERN _spectrum_frame_wait
EXTERN _spectrum_uart_background_pump
EXTERN netchesszx_load_stack_args2

SCREEN_BASE EQU 0x4000
ATTR_BASE   EQU 0x5800
NETCHESSZX_ASSET_BASE EQU 0x6001
NETCHESSZX_OVERLAY_CONTEXT EQU 0x5fe0
SPECTRUM_OVL_INPUT_EDIT EQU 9
SPECTRUM_OVL_INPUT_EDIT_PARSE_MOVE_PRIVATE EQU 5
SPECTRUM_OVL_INPUT_EDIT_SETUP_LINE_PRIVATE EQU 6
SPECTRUM_OVL_MENU_CONFIG EQU 6
SPECTRUM_OVL_MENU_CONFIG_RUN EQU 0
SPECTRUM_OVL_MENU_CONFIG_PAINT_ATTRS EQU 1
SPECTRUM_OVL_MENU_CONFIG_VALIDATE_IP EQU 2
SPECTRUM_OVL_MENU_CONFIG_EDIT_LINE EQU 3
SPECTRUM_OVL_MENU_CONFIG_RENDER EQU 4
SPECTRUM_OVL_MENU_CONFIG_NAV_PRIVATE EQU 5
SPECTRUM_OVL_SETUP EQU 8
SPECTRUM_OVL_SETUP_STEP EQU 0
SPECTRUM_OVL_SETUP_COMPUTE_VISIBLE_PRIVATE EQU 1
SPECTRUM_OVL_CONTROL_FORMAT_BUSY_PRIVATE EQU 1
SPECTRUM_OVL_GUI_LOG_ANIMATE_PRIVATE EQU 4
SPECTRUM_OVL_GUI_LOG_MORPH_PRIVATE EQU 5
SPECTRUM_OVL_GUI_LOG_RESTORE_PANELS_PRIVATE EQU 6
SPECTRUM_OVL_GUI_LOG_APPLY_MOVE_PRIVATE EQU 7
SPECTRUM_OVL_TIME_CONFIG EQU 16
SPECTRUM_OVL_TIME_CONFIG_UI EQU 0
SPECTRUM_OVL_TIME_CONFIG_STEP EQU 1
SPECTRUM_OVL_TIME_CONFIG_INIT EQU 2
SPECTRUM_OVL_TIME_CONFIG_COMMIT EQU 3
SPECTRUM_OVL_CONFIG EQU 15
SPECTRUM_OVL_CONFIG_LOAD EQU 0
SPECTRUM_OVL_CONFIG_SAVE EQU 1
SPECTRUM_OVL_CONFIG_DEFAULTS EQU 2
DEFC _spectrum_board_view_redraw_square = _spectrum_gui_redraw_square
DEFC _spectrum_board_view_flipped = _spectrum_gui_board_flipped
expand_2x EQU NETCHESSZX_ASSET_BASE
font_lut EQU NETCHESSZX_ASSET_BASE + 16
chat_icon_white EQU NETCHESSZX_ASSET_BASE + 26
chat_icon_black EQU NETCHESSZX_ASSET_BASE + 32
timer_ikkle_packed EQU NETCHESSZX_ASSET_BASE + 38
font_packed EQU NETCHESSZX_ASSET_BASE + 166
badge_pattern EQU NETCHESSZX_ASSET_BASE + 454
conn_pattern EQU NETCHESSZX_ASSET_BASE + 462
rank_digit_patterns EQU NETCHESSZX_ASSET_BASE + 470
file_letter_patterns EQU NETCHESSZX_ASSET_BASE + 510
psfc_piece_chars EQU NETCHESSZX_ASSET_BASE + 550
title_msg EQU NETCHESSZX_ASSET_BASE + 556
chat_msg EQU NETCHESSZX_ASSET_BASE + 567
session_setup_msg EQU NETCHESSZX_ASSET_BASE + 572
game_setup_msg EQU NETCHESSZX_ASSET_BASE + 589
preflight_setup_msg EQU NETCHESSZX_ASSET_BASE + 600
input_prompt_msg EQU NETCHESSZX_ASSET_BASE + 622
white_turn_msg EQU NETCHESSZX_ASSET_BASE + 625
black_turn_msg EQU NETCHESSZX_ASSET_BASE + 639
white_check_msg EQU NETCHESSZX_ASSET_BASE + 653
black_check_msg EQU NETCHESSZX_ASSET_BASE + 665
dat_spare_low EQU NETCHESSZX_ASSET_BASE + 677
taboption_game_labels EQU NETCHESSZX_ASSET_BASE + 685
moves_white_msg EQU NETCHESSZX_ASSET_BASE + 720
moves_black_msg EQU NETCHESSZX_ASSET_BASE + 726
board_theme_mark_inks EQU NETCHESSZX_ASSET_BASE + 732
board_theme_light_attrs EQU NETCHESSZX_ASSET_BASE + 737
board_theme_dark_attrs EQU NETCHESSZX_ASSET_BASE + 742
banner_info_top_msg EQU NETCHESSZX_ASSET_BASE + 747
version_banner_msg EQU NETCHESSZX_ASSET_BASE + 781
taboption_game_sub_labels EQU NETCHESSZX_ASSET_BASE + 797
dat_spare_high EQU NETCHESSZX_ASSET_BASE + 867
piece_sprites_16x16 EQU NETCHESSZX_ASSET_BASE + 889
IFDEF NETCHESSZX_CLASSIC_BOOT
; The boot capsule paints the banner once; after that the banner info and
; version slots are dead and hold the second DIRECT receive slot (the first
; stays above the IM2 vector, asm/esxdos/overlay_loader.asm).
PUBLIC _direct_rx_payload2
_direct_rx_payload2 EQU banner_info_top_msg
ASSERT taboption_game_sub_labels - banner_info_top_msg >= 48
ENDIF

; The last spare DAT bytes hold the MOVES header cache: DAT is RAM, loads zero
; there and piece-set reloads start after it. Saves resident DATA on Classic
; and stack gap on SpectraNext.
PUBLIC _spectrum_moves_header_shown
_spectrum_moves_header_shown EQU dat_spare_high

INCLUDE "ui_layout.inc"
INCLUDE "asm/app/board3d_caps.inc"
RENDER_ATTRS_ONLY EQU 2
; 9 * 6px lines + 2px lead-in, stop before notice row 21 (Y=168).
NETCHESSZX_MOVE_LINES_BASE EQU 0x5cb6
NETCHESSZX_CHAT_LINES_BASE EQU 0x5d96

SECTION bss_user

board_ptr:    DEFS 2
notice_ptr:   DEFS 2
text_ptr:     DEFS 2
move_ptr:     DEFS 2
tmp_row:      DEFS 1
tmp_col:      DEFS 1
tmp_char:     DEFS 1
tmp_attr:     DEFS 1
tmp_scan:     DEFS 1
current_attr: DEFS 1
board_row:    DEFS 1
board_col:    DEFS 1
board_iter:   DEFS 2
piece_row:    DEFS 1
piece_col:    DEFS 1
piece_char:   DEFS 1
piece_scan:   DEFS 1
conn_attr:    DEFS 1
sprite_ptr:   DEFS 2
mark_mode:    DEFS 1
INCLUDE "asm/platform/input_state.inc"
render_skip_clear: DEFS 1
IFDEF NETCHESSZX_SPECTRANEXT
; Spectranext bss_user is capped below the XFS state at 0x5B50: keep this
; byte in resident data so the CRT's __sp_or_ret still fits.
SECTION data_user
ikkle_tall:   DEFB 0
ELSE
ikkle_tall:   DEFS 1
ENDIF

SECTION code_user

INCLUDE "asm/platform/input_queue.inc"

INCLUDE "asm/spectrum/board_open.inc"
INCLUDE "asm/ula/panel_entries.inc"



_spectrum_render_square:
    call read_square_spec
    jp draw_one_board_square

_spectrum_render_square_attr:
IFDEF NETCHESSZX_ULA_3D
    ld a, (next3d_mode)
    or a
    jp nz, _spectrum_render_square_mark
ENDIF
    call read_square_spec
    ld d, a
    call compute_square_bc
    ld a, d
    jp set_square_attr_2x2

INCLUDE "asm/spectrum/board_hints_view.inc"

INCLUDE "asm/app/board_hints_show.inc"

INCLUDE "asm/app/screen_dispatch.inc"
INCLUDE "asm/ula/log_view.inc"



INCLUDE "asm/ula/panel_draw.inc"
INCLUDE "asm/ula/board_coords.inc"
INCLUDE "asm/spectrum/board_draw.inc"
IFNDEF NETCHESSZX_CLASSIC_BOOT
INCLUDE "asm/ula/scaled_text.inc"
ENDIF
INCLUDE "asm/spectrum/piece_draw.inc"
INCLUDE "asm/ula/text.inc"
INCLUDE "asm/ula/panel_primitives.inc"
INCLUDE "asm/spectrum/board_theme.inc"
INCLUDE "asm/ula/address.inc"
IFNDEF NETCHESSZX_CLASSIC_BOOT
INCLUDE "asm/ula/badge.inc"
ENDIF
INCLUDE "asm/spectrum/board_mark.inc"
IFDEF NETCHESSZX_ULA_3D
INCLUDE "asm/spectrum/board3d_ula.inc"
ENDIF


INCLUDE "asm/spectrum/setup_state.inc"
IFDEF NETCHESSZX_CLASSIC_BOOT
; One copy of the Setup row walk for SETUP and MENU_CONFIG (room for VIEW).
PUBLIC setup_row_step, setup_row_order_step, setup_row_shown
PUBLIC setup_row_mask_has_bc, setup_row_bit_bc, setup_row_visible
INCLUDE "asm/app/setup_rows_layout.inc"
INCLUDE "asm/app/setup_rows.inc"
ENDIF
INCLUDE "asm/spectrum/timer_roll.asm"
