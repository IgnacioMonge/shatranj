#!/usr/bin/env python3
"""Generate resident symbol definitions for Shatranj overlays.

Overlays link against absolute resident symbols from the main .map. Any
resident helper used only from an overlay must be required/optional here,
link-only, or matched by AUTO_RUNTIME_PREFIXES; otherwise linking must fail.
"""

import re
import sys
from pathlib import Path


EDITOR_PRIVATE_SYMBOLS = (
    "_local_input_len",
    "_local_input_cursor",
    "_local_input_mode",
    "_input_history_count",
    "_input_history_pos",
)

SETUP_PRIVATE_SYMBOLS = (
    "_setup_choice",
    "_setup_focus_choice",
    "_setup_focus_board_theme",
    "_setup_defined_mask",
    "_setup_visible_mask",
    "_setup_cursor",
    "_setup_room_editing",
    "_setup_edit_row",
    "_setup_port_text",
    "_setup_timezone_text",
    "_setup_timezone_value",
    "_setup_config_dirty",
    "_setup_game_focus",
    "_setup_time_focus",
    "_setup_action_focus",
    "_setup_edit_was_dirty",
    "_setup_edit_backup",
)

REQUIRED_SYMBOLS = [
    "_overlay_code_slot",
    "_spectrum_overlay_context",
    "_spectrum_overlay_loaded_id",
    "_spectrum_overlay_exec",
    "_spectrum_overlay_exec_cached",
    "_NETCHESS_PROTO_GAME_START",
    "ovl_close_overlay_file",
    "ovl_dat_read",
    "_spectrum_frame_wait",
    "_spectrum_gui_tick",
    "_spectrum_key_poll",
    "_spectrum_uart_send_string",
    "_spectrum_uart_send_bytes",
    "_spectrum_uart_send_crlf",
    "_spectrum_uart_ready",
    "_spectrum_uart_read",
    "_spectrum_append_text",
    "_spectrum_append_u16",
    "_spectrum_streq",
    "_spectrum_gui_set_status",
    "_spectrum_gui_draw_status",
    "_spectrum_gui_set_connected",
    "_spectrum_gui_notify",
    "_spectrum_gui_notify_persistent",
    "_notify_internal",
    "_spectrum_gui_add_move",
    "_spectrum_gui_side_panels_visible",
    "_spectrum_gui_add_chat",
    "_spectrum_gui_prepare_move",
    "_spectrum_gui_apply_move",
    "_spectrum_gui_set_input",
    "_spectrum_gui_redraw_board_squares",
    "_spectrum_gui_redraw_square",
    "_spectrum_gui_toggle_board_view",
    "_spectrum_gui_restore_board_area",
    "_spectrum_gui_handle_menu_key",
    "_spectrum_gui_hide_menu",
    "_taboption_set_menu",
    "_taboption_menu",
    "_netchesszx_board_theme_apply",
    "_spectrum_board_view_redraw_square",
    "_spectrum_net_runtime_clock_ready",
    "_spectrum_gui_time_changed",
    "_spectrum_time_state",
    "_spectrum_time_clock_frames",
    "_spectrum_time_day_delta",
    "_spectrum_time_runtime_fat_date",
    "_spectrum_net_last_ip",
    "_spectrum_render_board",
    "_spectrum_render_status",
    "_spectrum_render_connection",
    "_spectrum_info_show_preflight",
    "_spectrum_info_line",
    "_spectrum_render_moves",
    "_spectrum_render_chat",
    "_spectrum_render_square",
    "_spectrum_render_square_attr",
    "_spectrum_render_square_mark",
    "_spectrum_render_input",
    "_spectrum_render_input_cell",
    "_spectrum_editor_note_counter",
    "_spectrum_editor_floor",
    "_spectrum_editor_max_len",
    "compute_square_bc",
    "compute_attr_base",
    "set_square_attr_2x2",
    "compute_screen_base",
    "board_row",
    "board_col",
    "tmp_attr",
    "board_theme_hint_inks",
    "render_square_hint_loaded",
    "_spectrum_gui_board_flipped",
    "_spectrum_board_view_flipped",
    "_netchesszx_board_theme_index",
    "_netchesszx_hinted_rows",
    "_spectrum_board_reset",
    "_spectrum_board_cells",
    "_spectrum_board_cell",
    "_side_to_move",
    "_castle_rights",
    "_ep_square",
    "_last_ply_seen",
    "_move_line_count",
    "_chat_line_count",
    *SETUP_PRIVATE_SYMBOLS,
    "_setup_config_record",
    "_netchesszx_session_peer_ready",
    "_spectrum_render_ikkle_at",
    "_spectrum_render_ikkle_abs_at",
    "_spectrum_render_fileui_frame",
    "_spectrum_render_fileui_select",
    "_spectrum_fileui_count",
    "_spectrum_fileui_used_mask",
    "_spectrum_fileui_review",
    *EDITOR_PRIVATE_SYMBOLS,
    "_spectrum_gui_edit_hide",
    "_spectrum_gui_edit_show",
    "_edit_buf",
    "_edit_max",
    "_edit_len",
    "_edit_pos",
]

SPECTRANEXT_OMITTABLE_REQUIRED_SYMBOLS = {
    "_spectrum_uart_flush",
    "_spectrum_uart_send_string",
    "_spectrum_uart_send_bytes",
    "_spectrum_uart_send_crlf",
    "_spectrum_uart_ready",
    "_spectrum_uart_read",
}

LINK_ONLY_SYMBOLS = [
    "ovl_read_chunked",
    "ovl_bank_copy",
    "ovl_piece_cache_ready",
    "ovl_review_ram_capacity",
    "_spectrum_classic_128k",
    "_spectrum_uart_init",
    "_spectrum_uart_set_baud_230400",
    # Next MQTT_CONNECT owns stream entry and prompt polling.
    "_spectrum_uart_error",
    "_mqtt_discard_remaining",
    "_netchesszx_session_state",
    "_spectrum_time_snapshot",
    "_spectrum_next_3d_start_view",
    "c3d_ready",
    # Frame helpers targeted by tools/netchesszx_copt.
    "_netchesszx_asm_leave_ix",
    "_netchesszx_asm_enter_ix_hl",
    "_netchesszx_asm_ld_hl_ix4",
    "_netchesszx_asm_ld_hl_ix6",
    "_netchesszx_asm_ld_hl_ixm2",
    "_netchesszx_asm_ld_hl_ixm4",
    "_netchesszx_asm_ld_bc_ix4",
    "_netchesszx_asm_ld_de_ix6",
    "_netchesszx_asm_ld_de_sp2",
    "_netchesszx_asm_ld_hl_ix_d",
]

OPTIONAL_SYMBOLS = [
    # Classic's MQTT_TX has the clock setters; host builds link them.
    "_spectrum_net_runtime_set_clock",
    "_spectrum_net_runtime_set_fat_stamp",
    # Classic assembles both into MQTT_CONNECT.
    "_spectrum_uart_flush",
    "_spectrum_net_start_uart",
    # Classic MQTT_CONNECT runs the UART flush itself.
    "_uart_ring_head",
    "_uart_ring_tail",
    "_net_uart_ready",
    "_net_uart_read",
    "_direct_reset_rx_state",
    "_net_uart_direct_idle_ticks",
    "clear_right_pixel_band_abs",
    "draw_text64_line_attr_fast",
    "current_attr",
    "_spectrum_input_suppress_until_release",
    "_spectrum_input_pending_event",
    # Classic and SpectraNext Setup headers live in MENU_CONFIG; Next keeps
    # the API.
    "_spectrum_info_show_setup",
    "_spectrum_info_show_game_setup",
    "clear_right_panel_rows",
    "draw_ikkle_inline",
    "draw_right_hline",
    "game_setup_msg",
    "session_setup_msg",
    # Classic MENU_CONFIG clears Setup lines with the resident panel clears.
    "clear_right_text_row",
    "_spectrum_info_clear_tail",
    # Classic Setup row walk, resident for SETUP and MENU_CONFIG.
    "setup_row_step",
    "setup_row_order_step",
    "setup_row_shown",
    "setup_row_mask_has_bc",
    "setup_row_bit_bc",
    "setup_row_visible",
    # Classic VIEW 3D: RULES asks the ULA 3D kernel for a redraw.
    "next3d_mode",
    "_next3d_mode",
    "c3d_change",
    # REVIEW's THEME > VIEW switches the board view from STUDY.
    "_spectrum_next_3d_toggle",
    # Packed font: the changelog page (ULA targets) and Next's Setup roll.
    "font_packed",
    "font_lut",
    "_spectrum_game_stats",
    "piece_sprites_16x16",
    "_netchesszx_board_light_attr",
    "_spectrum_stats_undo",
    "_spectrum_journal_fd",
    "_spectrum_journal_pend",
    "_spectrum_journal_warning",
    "_spectrum_journal_count",
    "_spectrum_journal_crc",
    "_spectrum_rcv_cache",
    # STJ2 INFO: SAVE/LOAD (JOURNAL or SAVELOAD) and RECOVERY's fill.
    "_spectrum_stj_info",
    "_spectrum_stj_info_load",
    "_netchesszx_asm_move_parse_coords",
    "_spectrum_uart_background_pump",
    "_spectrum_render_board_coords",
    "_board_coords_dirty",
    "_active_coord_valid",
    "render_current_log_line",
    "move_ptr",
    "render_skip_clear",
    "_spectrum_gui_flash_square",
    "_spectrum_gui_board_pieces_visible",
    "_spectrum_gui_hide_board_pieces",
    "_spectrum_gui_set_board_pieces_visible",
    "_spectrum_gui_about_visible_state",
    "_spectrum_gui_side_panels_visible_state",
    "_spectrum_moves_header_shown",
    "_spectrum_info_show_game",
    # The review panel drops CHAT unless Setup's NOTES/INFO keep it
    # (_spectrum_info_clear_tail and _netchesszx_review_flags, listed above).
    # ULA log scroll: resident on Next, assembled into GUI_LOG elsewhere.
    "_spectrum_render_moves_scroll",
    # Next: extension-bank stubs; ULA builds keep these in GUI_LOG.
    "_spectrum_render_move_at",
    "_spectrum_render_chat_at",
    "_spectrum_render_chat_scroll",
    "compute_pixel_base",
    "pixel_down_hl",
    "tmp_scan",
    # Setup's value roll (MENU_CONFIG) on Classic and Spectranext; Next
    # decodes font_packed itself (its font_scanline is in the extension page).
    "font_scanline",
    "piece_scan",
    "_netchess_after_prefix",
    "_netchess_text_is",
    "_netchess_direct_hello_guest",
    "_netchess_direct_host_hello_prefix",
    "_netchess_direct_start_prefix",
    "netchesszx_load_stack_args2",
    "_netchess_mqtt_session_parse_u16_token",
    "_netchess_mqtt_session_parse_host",
    "_netchess_mqtt_session_parse_sid_end",
    "_netchesszx_session_peer_ready_state",
    "_NETCHESS_PROTO_ACK_PREFIX",
    "_NETCHESS_PROTO_NACK_PREFIX",
    "_NETCHESS_PROTO_MOVE_PREFIX",
    "_NETCHESS_PROTO_CHAT_PREFIX",
    "_NETCHESS_PROTO_DRAW",
    "_NETCHESS_PROTO_CANCEL_DRAW",
    "_NETCHESS_PROTO_CANCEL_RESET",
    "_netchess_proto_takeback_ply",
    "_NETCHESS_PROTO_ACK_RESIGN",
    "_NETCHESS_PROTO_NACK_RESET",
    "_NETCHESS_PROTO_BYE",
    "_NETCHESS_PROTO_TAKEBACK_PREFIX",
    "_line_buf",
    "_last_ip",
    "_direct_rx_payload",
    "_direct_rx_payload2",
    "_direct_rx_link",
    "_direct_rx_link2",
    "_direct_rx_count",
    "_direct_rx_head",
    "_direct_rx_payload_len",
    "_direct_ipd_remaining",
    "_direct_ipd_accept",
    "_direct_ipd_link",
    "_direct_link_closed",
    "_direct_peer_valid",
    "_direct_intruder_link",
    "_active_link",
    "_line_pos",
    "_net_wait_frame",
    "_reset_line_buf",
    "_read_line",
    "_line_has",
    "_netchesszx_asm_line_has",
    "_netchesszx_asm_direct_pop",
    "_wait_for_ok",
    "_wait_for_prompt",
    "_mqtt_next_id",
    "_mqtt_stream_len",
    "_mqtt_packet",
    "_at_cmd",
    "_guard_wait",
    "_spectrum_net_at_cmd",
    "_spectrum_net_guard_wait",
    "_spectrum_net_ensure_command_mode",
    "_spectrum_net_query_ip_with_retry",
    "_spectrum_net_background_drain",
    "_spectrum_net_at_cipclose",
    "_spectrum_net_at_cipmode_0",
    "_spectrum_net_at_cipmux_0",
    "_spectrum_net_at_cipserver_0",
    "_mqtt_enter_stream_mode",
    "_mqtt_abort_stream_mode",
    "_mqtt_send_raw_packet",
    "_mqtt_send_packet",
    "_mqtt_read_stream_packet",
    "_mqtt_consume_stream_packet",
    "_mqtt_payload_slot",
    "_mqtt_puback_id",
    "_mqtt_stream_active",
    "_mqtt_payload_count",
    "_mqtt_payload_head",
    "_netchesszx_asm_net_copy",
    "_mqtt_wait_packet",
    "_mqtt_wait_suback_into",
    "_mqtt_wait_suback",
    "_mqtt_subscribe_suffix",
    "_mqtt_publish_suffix",
    "_netchesszx_session_configure",
    "_netchesszx_session_role",
    "_netchesszx_transport",
    "_netchesszx_local_color",
    "_netchesszx_host_color",
    "_netchesszx_host_color_ready",
    "_netchesszx_notation",
    "_netchesszx_movement_hints",
    "_netchesszx_piece_set_index",
    # Setup's session-only REVIEW options: LIST for REVIEW_FILES, AUTO and
    # EVERY for STUDY.
    "_netchesszx_review_flags",
    "_netchesszx_review_every_x",
    # AY cues: GUI_LOG rings OFFER/CHAT; SETUP, MENU_CONFIG and CONFIG own
    # the SOUND byte.
    "_spectrum_audio_cue",
    "_netchesszx_audio_mute",
    "_netchesszx_cpu_level",
    "_setup_restart_requested",
    "_netchesszx_text_game_start",
    "_netchesszx_mqtt_host",
    "_netchesszx_mqtt_code",
    "_netchesszx_mqtt_port",
    "_netchesszx_mqtt_session_id",
    "_netchesszx_direct_host",
    "_netchesszx_direct_port",
    "_netchesszx_timezone",
    "_netchesszx_timezone_last",
    "_netchesszx_rtc_available",
    "_spectrum_net_mqtt_side_suffix",
    "_spectrum_net_mqtt_out_ack_suffix",
    "_spectrum_net_mqtt_in_suffix",
    "_spectrum_net_mqtt_in_ack_suffix",
    "_spectrum_net_mqtt_peer_presence_suffix",
    "_spectrum_net_mqtt_presence_suffix",
    "_spectrum_net_mqtt_presence_payload",
    "_spectrum_net_mqtt_setup_payload",
    "_spectrum_net_sync_time",
    "_netchesszx_asm_mqtt_strlen8",
    "_spectrum_mqtt_publish",
    "_spectrum_mqtt_type",
    "_spectrum_mqtt_parse_publish",
    "_memcmp",
    "_memcpy",
    "_memset",
    "_strcmp",
    "_strcmp_callee",
    "_strlen",
    "_strlen_fastcall",
    "l_gchar1",
    "l_gchar2",
    "l_gchar3",
    "asm0_memcpy",
    "asm1_memcpy",
    "asm_memcpy",
    "asm_strcmp",
    "asm_strlen",
    "l_eq",
    "l_gchar",
    "l_gcharspsp",
    "l_ge",
    "l_gint",
    "l_gint1sp",
    "l_gint3sp",
    "l_gint4sp",
    "l_gint5sp",
    "l_gint6sp",
    "l_gint7sp",
    "l_gint8sp",
    "l_g2intspsp",
    "l_gintspsp",
    "l_asl",
    "l_asr_u_hl_by_e",
    "l_uge",
    "l_le",
    "l_lneg",
    "l_ne",
    "l_pint",
    "l_asr_u",
    "l_sxt",
    "l_gt",
]

# STUDY carries the review controller that runs from the overlay loading stage
# and the CX5 bridge that runs over the boot's overlay loader.
STUDY_STAGE_SYMBOLS = (
    "_spxn_overlay_page_table",
    "computer_exchange",
    "computer_set_level",
    "ovl_verify_fingerprint",
    "_spectrum_board_apply_trusted_move_with_undo",
    "_spectrum_board_check_state",
    "_spectrum_board_is_legal_move",
    "_spectrum_board_move_san_base",
    "_spectrum_board_resolve",
    "_spectrum_board_san_append_suffix",
    "_spectrum_board_snapshot_restore",
    "_spectrum_board_undo_restore",
    "_spectrum_gui_show_board_page",
    "_spectrum_help_open",
    "_spectrum_help_step",
    "_spectrum_input_flush_until_release",
    "_spectrum_input_frame_tick",
    "_spectrum_render_board_area",
    "_spectrum_restore_decode_ctx",
    "_spectrum_setup_next_piece_set",
    "_spectrum_setup_view",
)

SPECTRANEXT_ONLY_SYMBOLS = {
    *STUDY_STAGE_SYMBOLS,
    "_netchesszx_asm_move_parse_coords",
    "_spectrum_gui_flash_square",
}

PORT_OPTIONAL_SYMBOLS = [
    *STUDY_STAGE_SYMBOLS,
    "_spxn_detect",
    "_spxn_status",
    "_spxn_resolve",
    "_spxn_poll",
    "_spxn_send",
    "_spxn_send_all",
    "_spxn_recv",
    "_spxn_close",
    # State and close paths shared by LINK, MQTT_CONNECT and the resident.
    "_spxn_private_state",
    "_spxn_private_listen_fd",
    "_spxn_private_conn_fd",
    "_spxn_private_have_listen",
    "spxn_close_a",
    "_spxn_private_rom_close",
    "_spxn_internal_stream_fd",  # spxmatch_socket_index in DIRECT
    "_spxtime_idle",
    "_spxn_rom_detect",
    "_spxn_rom_hlcall",
    "_spxn_rom_ixcall",
    "_spxn_rom_error",
    "_spxn_rom_error_clear",
    "_spxn_rom_error_set",
    "_spxn_rom_last_error",  # spxf_replace.asm preserves errors across cleanup
    "_spxn_regs",
    "_spxn_rom_held",  # spxmatch.c in DIRECT
    "_esx_fopen",
    "_esx_fcreate",
    "_esx_freplace",
    "_esx_fopen_write_trunc",
    "_esx_fread",
    "_esx_fwrite",
    "_esx_fclose",
    "_esx_funlink",
    "_esx_opendir",
    "_esx_readdir",
    "_esx_mkdir",
    "_esx_commit",
    "_spxf_replace_atomic",
    "_spxn_xfs_fseek",
    # The rest of the resident loader's XFS seam the overlay adapters jump to
    # (RESIDENT in gen_xfs_overlay_adapters.py).
    "xfs_open",
    "xfs_select_slot0",
    "xfs_clear_state",
    "xfs_publish_handle",
    "_spxn_xfs_firmware_probe",
    "_spxn_dat_bind",
    "_spxn_xfs_dir_scratch",
    "_spxn_xfs_state_end",
    "_esx_handle",
    "_esx_buf",
    "_esx_count",
    "_esx_result",
    "_direct_rx_discard",
    # Setup's cursor-key alias, reused by the DIRECT MATCH picker.
    "_netchesszx_setup_nav_key_alias",
]

AUTO_RUNTIME_PREFIXES = (
    "___sdcc",
    "____sdcc",
    "__mul",
    "__div",
    "__mod",
)


def parse_map(path):
    symbols = {}
    pattern = re.compile(r"^(\w+)\s+=\s+\$([0-9A-Fa-f]+)\s+;")
    with path.open("r", encoding="utf-8", errors="replace") as handle:
        for line in handle:
            match = pattern.match(line)
            if match:
                symbols[match.group(1)] = int(match.group(2), 16)
    return symbols


def overlay_symbol_enabled(name, symbols):
    return name not in SPECTRANEXT_ONLY_SYMBOLS or "_spxn_detect" in symbols


def required_overlay_symbols(symbols):
    return [
        name
        for name in REQUIRED_SYMBOLS
        if name not in SPECTRANEXT_OMITTABLE_REQUIRED_SYMBOLS
        or "_spxn_detect" not in symbols
    ]


def main(argv):
    if len(argv) != 2:
        print("Usage: gen_overlay_defs.py <map_file>", file=sys.stderr)
        return 2

    map_path = Path(argv[1])
    symbols = parse_map(map_path)
    required = required_overlay_symbols(symbols)
    missing = [name for name in required if name not in symbols]

    print(";; AUTO-GENERATED by tools/gen_overlay_defs.py -- DO NOT EDIT")
    print(";; Resident symbols for Shatranj overlay linking")
    print()
    emitted = set()
    for name in (
        REQUIRED_SYMBOLS + LINK_ONLY_SYMBOLS + OPTIONAL_SYMBOLS + PORT_OPTIONAL_SYMBOLS
    ):
        if name in symbols and overlay_symbol_enabled(name, symbols):
            print(f"PUBLIC {name}")
            print(f"DEFC {name} = ${symbols[name]:04X}")
            emitted.add(name)
        elif name in required:
            print(f";; MISSING {name}")
    for name in sorted(symbols):
        if name in emitted:
            continue
        if name.startswith(AUTO_RUNTIME_PREFIXES):
            print(f"PUBLIC {name}")
            print(f"DEFC {name} = ${symbols[name]:04X}")
            emitted.add(name)

    if missing:
        print("Missing symbols: " + ", ".join(missing), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
