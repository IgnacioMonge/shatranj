#!/usr/bin/env python3
"""Check overlay entry tables, aliases, and dispatcher register ABI."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import sys

from gen_abi_manifest import active_lines, parse_constants
from gen_overlay_atlas import ORDER


LABEL_RE = re.compile(r"^([A-Za-z0-9_.$]+):")
DEFC_RE = re.compile(
    r"^\s*DEFC\s+([A-Za-z0-9_.$]+)\s*=\s*([A-Za-z0-9_.$]+)\s*$"
)
DW_RE = re.compile(r"^\s+DW\s+([A-Za-z0-9_.$]+)\s*$")
DEFB_COUNT_RE = re.compile(r"^\s+DEFB\s+(\d+)\s*$")
DEFINE_RE = re.compile(r"^#define\s+(SPECTRUM_OVL_[A-Za-z0-9_]+)\s+(.+)$")
EQU_RE = re.compile(r"^(SPECTRUM_OVL_[A-Za-z0-9_]+)\s+EQU\s+(\d+)\s*$")
ASM_EQU_RE = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*)\s+EQU\s+(0x[0-9A-Fa-f]+|\d+)\s*$")
LOWRAM_DEFINE_RE = re.compile(
    r"^#define\s+(NETCHESSZX_LOWRAM_[A-Za-z0-9_]+_ADDR)\s+"
    r"(0x[0-9A-Fa-f]+|\d+)\s*$"
)

C_WRAPPERS = {
    "asm/overlay/review_io/entry_review_io.asm::_review_io_ovl_entry": "_review_io_ovl",
    "asm/overlay/review/entry_review.asm::_review_step_ovl_entry": "_review_step_ovl",
    "asm/overlay/study/entry_study.asm::_study_step_ovl_entry": "_study_step_ovl",
    "asm/overlay/review_pgn/entry_review_pgn.asm::_review_pgn_step_ovl_entry": "_review_pgn_step_ovl",
    "asm/overlay/pgn_text/entry_pgn_text.asm::_pgn_feed_ovl_entry": "_pgn_feed_ovl",
    "asm/overlay/pgn_tag/entry_pgn_tag.asm::_pgn_tag_ovl_entry": "_pgn_tag_ovl",
    "asm/overlay/pgn_tag/entry_pgn_tag.asm::_pgn_init_ovl_entry": "_pgn_init_ovl",
    "asm/overlay/pgn_tag/entry_pgn_tag.asm::_pgn_finish_ovl_entry": "_pgn_finish_ovl",
    "asm/overlay/pgn_san/entry_pgn_san.asm::_pgn_parse_san_ovl_entry": "_pgn_parse_san_ovl",
    "asm/overlay/board/entry_board.asm::_board_review_notes_ovl_entry":
        "_review_notes_ovl",
    "asm/overlay/board/entry_board.asm::_board_apply_ovl_entry":
        "_board_apply_trusted_ovl",
    "asm/overlay/board/entry_board.asm::_board_snapshot_restore_ovl_entry":
        "_board_snapshot_restore_ovl",
    "asm/overlay/board/entry_board.asm::_board_undo_restore_ovl_entry":
        "_board_undo_restore_ovl",
    "asm/overlay/control/entry_control.asm::_control_classify_ovl_entry":
        "_control_classify_ovl",
    "asm/overlay/config/entry_config.asm::_config_load_ovl_entry":
        "_config_load_ovl",
    "asm/overlay/config/entry_config.asm::_config_save_ovl_entry":
        "_config_save_ovl",
    "asm/overlay/direct/entry_direct.asm::_direct_read_payload_ovl_entry":
        "_direct_read_payload_ovl",
    "asm/overlay/direct/entry_direct.asm::_direct_send_text_ovl_entry":
        "_direct_send_text_ovl",
    "asm/overlay/fileui/entry_fileui.asm::_fileui_render_ovl_entry":
        "_fileui_render_ovl",
    "asm/overlay/fileui/entry_fileui.asm::_fileui_pick_ovl_entry":
        "_fileui_pick_ovl",
    "asm/overlay/review_files/entry_review_files.asm::_review_files_render_ovl_entry":
        "_fileui_render_ovl",
    "asm/overlay/review_files/entry_review_files.asm::_review_files_pick_ovl_entry":
        "_fileui_pick_ovl",
    "asm/overlay/gui_log/entry_gui_log.asm::_gui_log_add_move_ovl_entry":
        "_gui_log_add_move_ovl",
    "asm/overlay/gui_log/entry_gui_log.asm::_gui_log_add_chat_ovl_entry":
        "_gui_log_add_chat_ovl",
    "asm/overlay/gui_log/entry_gui_log.asm::_gui_log_notify_msg_ovl_entry":
        "_gui_log_notify_msg_ovl",
    "asm/overlay/gui_log/entry_gui_log.asm::_gui_log_remove_last_move_ovl_entry":
        "_gui_log_remove_last_move_ovl",
    "asm/overlay/gui_log/entry_gui_log.asm::_gui_log_animate_board_ovl_entry":
        "_gui_log_animate_board_ovl",
    "asm/overlay/gui_log/entry_gui_log.asm::_gui_log_morph_board_ovl_entry":
        "_gui_log_morph_board_ovl",
    "asm/overlay/gui_log/entry_gui_log.asm::_gui_log_restore_side_panels_ovl_entry":
        "_gui_log_restore_side_panels_ovl",
    "asm/overlay/input_edit/entry_input_edit.asm::_input_edit_render_ovl_entry":
        "_input_edit_render_ovl",
    "asm/overlay/input_edit/entry_input_edit.asm::_input_edit_begin_empty_ovl_entry":
        "_input_edit_begin_empty_ovl",
    "asm/overlay/input_edit/entry_input_edit.asm::_input_edit_stop_clear_ovl_entry":
        "_input_edit_stop_clear_ovl",
    "asm/overlay/input_edit/entry_input_edit.asm::_input_edit_key_ovl_entry":
        "_input_edit_key_ovl",
    "asm/overlay/input_edit/entry_input_edit.asm::_input_edit_history_add_ovl_entry":
        "_input_edit_history_add_ovl",
    "asm/overlay/input_edit/entry_input_edit.asm::_input_edit_setup_line_ovl_entry":
        "_input_edit_setup_line_ovl",
    "asm/overlay/menu_logic/entry_menu_logic.asm::_status_phase_ovl_entry":
        "_status_phase_ovl",
    "asm/overlay/menu_logic/entry_menu_logic.asm::_status_moves_header_ovl_entry":
        "_status_moves_header_ovl",
    "asm/overlay/mqtt_tx/entry_mqtt_tx.asm::_mqtt_tx_send_text_ovl_entry":
        "_mqtt_tx_send_text_ovl",
    "asm/overlay/mqtt_tx/entry_mqtt_tx.asm::_mqtt_tx_publish_setup_ovl_entry":
        "_mqtt_tx_publish_setup_ovl",
    "asm/overlay/restore/entry_restore.asm::_restore_build_frame_ovl_entry":
        "_restore_build_frame_ovl",
    "asm/overlay/restore/entry_restore.asm::_restore_decode_ovl_entry":
        "_restore_decode_ovl",
    "asm/overlay/saveload/entry_saveload.asm::_saveload_load_nczs_ovl_entry":
        "_saveload_load_nczs_ovl",
    "asm/overlay/saveload/entry_saveload.asm::_saveload_save_nczs_ovl_entry":
        "_saveload_save_nczs_ovl",
    "asm/overlay/saveload/entry_saveload.asm::_saveload_erase_nczs_ovl_entry":
        "_saveload_erase_nczs_ovl",
    "asm/overlay/saveload/entry_saveload.asm::_saveload_journal_append_ovl_entry":
        "_saveload_journal_append_ovl",
    "asm/overlay/saveload/entry_saveload.asm::_saveload_stage_ovl_entry":
        "_saveload_stage_ovl",
    # JOURNAL delegates to the shared STJ1 codec (asm/overlay/journal/
    # stj_codec.asm) so Next can link the same codec inside SAVELOAD.
    "asm/overlay/journal/entry_journal.asm::_journal_load_ovl_entry":
        "_stj_load_ovl",
    "asm/overlay/journal/entry_journal.asm::_journal_save_ovl_entry":
        "_stj_save_ovl",
    "asm/overlay/journal/entry_journal.asm::_journal_erase_ovl_entry":
        "_saveload_erase_nczs_ovl",
    "asm/overlay/journal/entry_journal.asm::_journal_stage_ovl_entry":
        "_stj_stage_ovl",
    "asm/overlay/pgn_text/entry_pgn_text.asm::_storage_prepare_ovl_entry":
        "_overwrite_prepare_ovl",
    "asm/overlay/pgn_text/entry_pgn_text.asm::_storage_publish_ovl_entry":
        "_overwrite_publish_ovl",
    "asm/overlay/pgn_text/entry_pgn_text.asm::_storage_repair_ovl_entry":
        "_overwrite_repair_ovl",
    "asm/overlay/recovery/entry_recovery.asm::_recovery_capture_ovl_entry":
        "_recovery_capture_ovl",
    "asm/overlay/recovery/entry_recovery.asm::_recovery_retire_ovl_entry":
        "_recovery_retire_ovl",
    # RECOVERY builds alias the resume probe/stage; others keep an ASM stub.
    "asm/overlay/control/entry_control.asm::_control_recovery_resume_ovl_entry":
        "_recovery_resume_ovl",
}

ASM_ENTRIES = {
    "asm/overlay/journal/entry_journal.asm::_journal_load_ovl_entry",
    "asm/overlay/journal/entry_journal.asm::_journal_save_ovl_entry",
    "asm/overlay/journal/entry_journal.asm::_journal_erase_ovl_entry",
    "asm/overlay/journal/entry_journal.asm::_journal_stage_ovl_entry",
    "asm/overlay/saveload/entry_saveload.asm::_saveload_stage_ovl_entry",
    "asm/overlay/pgn_text/entry_pgn_text.asm::_storage_prepare_ovl_entry",
    "asm/overlay/pgn_text/entry_pgn_text.asm::_storage_publish_ovl_entry",
    "asm/overlay/pgn_text/entry_pgn_text.asm::_storage_repair_ovl_entry",
    "asm/overlay/recovery/entry_recovery.asm::_recovery_write_ovl_entry",
    # SpectraNext journal builds jump to rcv_replay.asm; others return.
    "asm/overlay/recovery/entry_recovery.asm::_recovery_replay_ovl_entry",
    "asm/overlay/recovery/entry_recovery.asm::_recovery_config_commit_ovl_entry",
    "asm/overlay/control/entry_control.asm::_control_recovery_resume_ovl_entry",
    "asm/overlay/about/entry_about.asm::_about_render_ovl_entry",
    "asm/overlay/about/entry_about.asm::_game_stats_render_ovl_entry",
    "asm/overlay/about/entry_about.asm::_about_update_toggle_ovl_entry",
    "asm/overlay/menu_logic/entry_menu_logic.asm::_chlog_render_ovl_entry",
    "asm/overlay/menu_logic/entry_menu_logic.asm::_help_render_ovl_entry",
    "asm/overlay/board/entry_board.asm::_board_snapshot_save_ovl_entry",
    "asm/overlay/control/entry_control.asm::_control_format_busy_ovl_entry",
    "asm/overlay/gui_log/entry_gui_log.asm::_gui_log_apply_move_ovl_entry",
    "asm/overlay/input_edit/entry_input_edit.asm::input_edit_parse_move_ovl_entry",
    "asm/overlay/menu_config/entry_menu_config.asm::_menu_config_run_ovl_entry",
    "asm/overlay/menu_config/entry_menu_config.asm::_menu_config_paint_attrs_ovl_entry",
    "asm/overlay/menu_config/entry_menu_config.asm::_menu_config_edit_line_ovl_entry",
    "asm/overlay/menu_config/entry_menu_config.asm::_menu_config_validate_ip_ovl_entry",
    "asm/overlay/menu_config/entry_menu_config.asm::_menu_config_render_ovl_entry",
    "asm/overlay/menu_config/entry_menu_config.asm::_menu_config_nav_ovl_entry",
    "asm/overlay/time_config/entry_time_config.asm::_time_config_ui_ovl_entry",
    "asm/overlay/time_config/entry_time_config.asm::_time_config_step_ovl_entry",
    "asm/overlay/time_config/entry_time_config.asm::_time_config_init_ovl_entry",
    "asm/overlay/time_config/entry_time_config.asm::_time_config_commit_ovl_entry",
    "asm/overlay/setup/entry_setup.asm::_setup_compute_visible_ovl_entry",
    "asm/overlay/setup/entry_setup.asm::_setup_step_ovl_entry",
}

PRIVATE_ENTRY_MACROS = {
    "SPECTRUM_OVL_INPUT_EDIT_PARSE_MOVE_PRIVATE",
    "SPECTRUM_OVL_INPUT_EDIT_SETUP_LINE_PRIVATE",
    "SPECTRUM_OVL_MENU_CONFIG_NAV_PRIVATE",
    "SPECTRUM_OVL_SETUP_COMPUTE_VISIBLE_PRIVATE",
    "SPECTRUM_OVL_GUI_LOG_ANIMATE_PRIVATE",
    "SPECTRUM_OVL_GUI_LOG_MORPH_PRIVATE",
    "SPECTRUM_OVL_GUI_LOG_RESTORE_PANELS_PRIVATE",
    "SPECTRUM_OVL_GUI_LOG_APPLY_MOVE_PRIVATE",
    "SPECTRUM_OVL_CONTROL_FORMAT_BUSY_PRIVATE",
}

ENTRY_TABLES = {
    "asm/overlay/review_io/entry_review_io.asm": [("SPECTRUM_OVL_REVIEW_IO_RUN", "_review_io_ovl_entry")],
    "asm/overlay/review/entry_review.asm": [("SPECTRUM_OVL_REVIEW_STEP", "_review_step_ovl_entry")],
    "asm/overlay/study/entry_study.asm": [("SPECTRUM_OVL_STUDY_STEP", "_study_step_ovl_entry")],
    "asm/overlay/review_pgn/entry_review_pgn.asm": [("SPECTRUM_OVL_REVIEW_PGN_STEP", "_review_pgn_step_ovl_entry")],
    "asm/overlay/pgn_text/entry_pgn_text.asm": [
        ("SPECTRUM_OVL_PGN_TEXT_FEED", "_pgn_feed_ovl_entry"),
        ("SPECTRUM_OVL_STORAGE_PREPARE", "_storage_prepare_ovl_entry"),
        ("SPECTRUM_OVL_STORAGE_PUBLISH", "_storage_publish_ovl_entry"),
        ("SPECTRUM_OVL_STORAGE_REPAIR", "_storage_repair_ovl_entry"),
    ],
    "asm/overlay/pgn_tag/entry_pgn_tag.asm": [
        ("SPECTRUM_OVL_PGN_TAG_FEED", "_pgn_tag_ovl_entry"),
        ("SPECTRUM_OVL_PGN_TAG_INIT", "_pgn_init_ovl_entry"),
        ("SPECTRUM_OVL_PGN_TAG_FINISH", "_pgn_finish_ovl_entry"),
    ],
    "asm/overlay/pgn_san/entry_pgn_san.asm": [
        ("SPECTRUM_OVL_PGN_SAN_PARSE", "_pgn_parse_san_ovl_entry"),
    ],
    "asm/overlay/about/entry_about.asm": [
        ("SPECTRUM_OVL_ABOUT_RENDER", "_about_render_ovl_entry"),
        ("SPECTRUM_OVL_ABOUT_STATS", "_game_stats_render_ovl_entry"),
        ("SPECTRUM_OVL_ABOUT_UPDATE_TOGGLE", "_about_update_toggle_ovl_entry"),
    ],
    "asm/overlay/board/entry_board.asm": [
        ("SPECTRUM_OVL_BOARD_APPLY", "_board_apply_ovl_entry"),
        ("SPECTRUM_OVL_BOARD_SNAPSHOT_SAVE", "_board_snapshot_save_ovl_entry"),
        ("SPECTRUM_OVL_BOARD_SNAPSHOT_RESTORE", "_board_snapshot_restore_ovl_entry"),
        ("SPECTRUM_OVL_BOARD_UNDO_RESTORE", "_board_undo_restore_ovl_entry"),
        ("SPECTRUM_OVL_BOARD_REVIEW_NOTES", "_board_review_notes_ovl_entry"),
    ],
    "asm/overlay/control/entry_control.asm": [
        ("SPECTRUM_OVL_CONTROL_CLASSIFY", "_control_classify_ovl_entry"),
        ("SPECTRUM_OVL_CONTROL_FORMAT_BUSY_PRIVATE", "_control_format_busy_ovl_entry"),
        ("SPECTRUM_OVL_CONTROL_RECOVERY_RESUME", "_control_recovery_resume_ovl_entry"),
    ],
    "asm/overlay/config/entry_config.asm": [
        ("SPECTRUM_OVL_CONFIG_LOAD", "_config_load_ovl_entry"),
        ("SPECTRUM_OVL_CONFIG_SAVE", "_config_save_ovl_entry"),
    ],
    "asm/overlay/direct/entry_direct.asm": [
        ("SPECTRUM_OVL_DIRECT_LISTEN", "_direct_listen_ovl"),
        ("SPECTRUM_OVL_DIRECT_CONNECT", "_direct_connect_ovl"),
        ("SPECTRUM_OVL_DIRECT_WAIT_CONNECT", "_direct_wait_pc_connect_ovl"),
        ("SPECTRUM_OVL_DIRECT_READ", "_direct_read_payload_ovl_entry"),
        ("SPECTRUM_OVL_DIRECT_SEND", "_direct_send_text_ovl_entry"),
        ("SPECTRUM_OVL_DIRECT_HANDSHAKE", "_direct_handshake_ovl"),
    ],
    "asm/overlay/gui_log/entry_gui_log.asm": [
        ("SPECTRUM_OVL_GUI_LOG_ADD_MOVE", "_gui_log_add_move_ovl_entry"),
        ("SPECTRUM_OVL_GUI_LOG_ADD_CHAT", "_gui_log_add_chat_ovl_entry"),
        ("SPECTRUM_OVL_GUI_LOG_NOTIFY_MSG", "_gui_log_notify_msg_ovl_entry"),
        (
            "SPECTRUM_OVL_GUI_LOG_REMOVE_LAST_MOVE",
            "_gui_log_remove_last_move_ovl_entry",
        ),
        ("SPECTRUM_OVL_GUI_LOG_ANIMATE_PRIVATE", "_gui_log_animate_board_ovl_entry"),
        ("SPECTRUM_OVL_GUI_LOG_MORPH_PRIVATE", "_gui_log_morph_board_ovl_entry"),
        ("SPECTRUM_OVL_GUI_LOG_RESTORE_PANELS_PRIVATE", "_gui_log_restore_side_panels_ovl_entry"),
        ("SPECTRUM_OVL_GUI_LOG_APPLY_MOVE_PRIVATE", "_gui_log_apply_move_ovl_entry"),
    ],
    "asm/overlay/menu_config/entry_menu_config.asm": [
        ("SPECTRUM_OVL_MENU_CONFIG_RUN", "_menu_config_run_ovl_entry"),
        ("SPECTRUM_OVL_MENU_CONFIG_PAINT_ATTRS", "_menu_config_paint_attrs_ovl_entry"),
        ("SPECTRUM_OVL_MENU_CONFIG_VALIDATE_IP", "_menu_config_validate_ip_ovl_entry"),
        ("SPECTRUM_OVL_MENU_CONFIG_EDIT_LINE", "_menu_config_edit_line_ovl_entry"),
        ("SPECTRUM_OVL_MENU_CONFIG_RENDER", "_menu_config_render_ovl_entry"),
        ("SPECTRUM_OVL_MENU_CONFIG_NAV_PRIVATE", "_menu_config_nav_ovl_entry"),
    ],
    "asm/overlay/menu_logic/entry_menu_logic.asm": [
        ("SPECTRUM_OVL_STATUS_PHASE", "_status_phase_ovl_entry"),
        ("SPECTRUM_OVL_STATUS_MOVES_HEADER", "_status_moves_header_ovl_entry"),
        ("SPECTRUM_OVL_STATUS_CHLOG", "_chlog_render_ovl_entry"),
        ("SPECTRUM_OVL_STATUS_HELP", "_help_render_ovl_entry"),
        ("SPECTRUM_OVL_STATUS_HELP_STEP", "_status_help_step_ovl"),
    ],
    "asm/overlay/mqtt_connect/entry_mqtt_connect.asm": [
        ("SPECTRUM_OVL_MQTT_CONNECT_START", "_mqtt_connect_start_ovl"),
        ("SPECTRUM_OVL_MQTT_CONNECT_ACTIVATE", "_mqtt_activate_side_ovl"),
        ("SPECTRUM_OVL_NET_PREFLIGHT", "_net_preflight_ovl"),
        ("SPECTRUM_OVL_MQTT_CONNECT_PROBE_SEAT", "_mqtt_probe_seat_ovl"),
        ("SPECTRUM_OVL_MQTT_CONNECT_CLASSIFY", "_mqtt_classify_presence_ovl"),
        ("SPECTRUM_OVL_MQTT_CONNECT_HOST_FLAGS", "_mqtt_host_flags_ovl"),
    ],
    "asm/overlay/mqtt_tx/entry_mqtt_tx.asm": [
        ("SPECTRUM_OVL_MQTT_TX_SEND_TEXT", "_mqtt_tx_send_text_ovl_entry"),
        ("SPECTRUM_OVL_MQTT_TX_PUBLISH_SETUP", "_mqtt_tx_publish_setup_ovl_entry"),
        ("SPECTRUM_OVL_MQTT_TX_SYNC_TIME", "_mqtt_tx_sync_time_ovl"),
        ("SPECTRUM_OVL_MQTT_TX_PUBLISH_PRESENCE", "_mqtt_tx_publish_presence_ovl"),
        ("SPECTRUM_OVL_MQTT_TX_CLOCK_RETRY_START", "_mqtt_tx_clock_retry_start_ovl"),
        ("SPECTRUM_OVL_MQTT_TX_CLOCK_RETRY_POLL", "_mqtt_tx_clock_retry_poll_ovl"),
        ("SPECTRUM_OVL_MQTT_TX_RTC_CLOCK", "_mqtt_tx_rtc_clock_ovl"),
    ],
    "asm/overlay/restore/entry_restore.asm": [
        ("SPECTRUM_OVL_RESTORE_BUILD_FRAME", "_restore_build_frame_ovl_entry"),
        ("SPECTRUM_OVL_RESTORE_DECODE", "_restore_decode_ovl_entry"),
        ("SPECTRUM_OVL_RESTORE_REVIEW_INFO", "_review_info_ovl"),
    ],
    "asm/overlay/rules/entry_rules.asm": [
        ("SPECTRUM_OVL_RULES_PLAY", "_rules_play_ovl"),
        ("SPECTRUM_OVL_RULES_CHECK", "_rules_check_ovl"),
        ("SPECTRUM_OVL_HINTS_SHOW", "_rules_hints_ovl"),
        ("SPECTRUM_OVL_HINTS_CLEAR", "_rules_hints_clear_ovl"),
        ("SPECTRUM_OVL_RULES_RESOLVE", "_rules_resolve_ovl"),
    ],
    "asm/overlay/fileui/entry_fileui.asm": [
        ("SPECTRUM_OVL_FILEUI_RENDER", "_fileui_render_ovl_entry"),
        ("SPECTRUM_OVL_FILEUI_PICK", "_fileui_pick_ovl_entry"),
    ],
    "asm/overlay/review_files/entry_review_files.asm": [
        ("SPECTRUM_OVL_REVIEW_FILES_RENDER", "_review_files_render_ovl_entry"),
        ("SPECTRUM_OVL_REVIEW_FILES_PICK", "_review_files_pick_ovl_entry"),
    ],
    "asm/overlay/saveload/entry_saveload.asm": [
        ("SPECTRUM_OVL_SAVELOAD_LOAD_NCZS", "_saveload_load_nczs_ovl_entry"),
        ("SPECTRUM_OVL_SAVELOAD_SAVE_NCZS", "_saveload_save_nczs_ovl_entry"),
        ("SPECTRUM_OVL_SAVELOAD_ERASE_NCZS", "_saveload_erase_nczs_ovl_entry"),
        ("SPECTRUM_OVL_SAVELOAD_STAGE", "_saveload_stage_ovl_entry"),
        ("SPECTRUM_OVL_SAVELOAD_JOURNAL_APPEND",
         "_saveload_journal_append_ovl_entry"),
    ],
    "asm/overlay/journal/entry_journal.asm": [
        ("SPECTRUM_OVL_JOURNAL_LOAD", "_journal_load_ovl_entry"),
        ("SPECTRUM_OVL_JOURNAL_SAVE", "_journal_save_ovl_entry"),
        ("SPECTRUM_OVL_JOURNAL_ERASE", "_journal_erase_ovl_entry"),
        ("SPECTRUM_OVL_JOURNAL_STAGE", "_journal_stage_ovl_entry"),
    ],
    "asm/overlay/recovery/entry_recovery.asm": [
        ("SPECTRUM_OVL_RECOVERY_WRITE", "_recovery_write_ovl_entry"),
        ("SPECTRUM_OVL_RECOVERY_CAPTURE", "_recovery_capture_ovl_entry"),
        ("SPECTRUM_OVL_RECOVERY_REPLAY", "_recovery_replay_ovl_entry"),
        ("SPECTRUM_OVL_RECOVERY_RETIRE", "_recovery_retire_ovl_entry"),
        ("SPECTRUM_OVL_RECOVERY_CONFIG_COMMIT", "_recovery_config_commit_ovl_entry"),
    ],
    "asm/overlay/input_edit/entry_input_edit.asm": [
        ("SPECTRUM_OVL_INPUT_EDIT_RENDER", "_input_edit_render_ovl_entry"),
        ("SPECTRUM_OVL_INPUT_EDIT_BEGIN_EMPTY", "_input_edit_begin_empty_ovl_entry"),
        ("SPECTRUM_OVL_INPUT_EDIT_STOP_CLEAR", "_input_edit_stop_clear_ovl_entry"),
        ("SPECTRUM_OVL_INPUT_EDIT_KEY", "_input_edit_key_ovl_entry"),
        ("SPECTRUM_OVL_INPUT_EDIT_HISTORY_ADD", "_input_edit_history_add_ovl_entry"),
        (
            "SPECTRUM_OVL_INPUT_EDIT_PARSE_MOVE_PRIVATE",
            "input_edit_parse_move_ovl_entry",
        ),
        (
            "SPECTRUM_OVL_INPUT_EDIT_SETUP_LINE_PRIVATE",
            "_input_edit_setup_line_ovl_entry",
        ),
    ],
    "asm/overlay/setup/entry_setup.asm": [
        ("SPECTRUM_OVL_SETUP_STEP", "_setup_step_ovl_entry"),
        (
            "SPECTRUM_OVL_SETUP_COMPUTE_VISIBLE_PRIVATE",
            "_setup_compute_visible_ovl_entry",
        ),
    ],
    "asm/overlay/time_config/entry_time_config.asm": [
        ("SPECTRUM_OVL_TIME_CONFIG_UI", "_time_config_ui_ovl_entry"),
        ("SPECTRUM_OVL_TIME_CONFIG_STEP", "_time_config_step_ovl_entry"),
        ("SPECTRUM_OVL_TIME_CONFIG_INIT", "_time_config_init_ovl_entry"),
        ("SPECTRUM_OVL_TIME_CONFIG_COMMIT", "_time_config_commit_ovl_entry"),
    ],
}


def check_wrappers(root: Path) -> list[str]:
    errors: list[str] = []
    seen: set[str] = set()
    for path in sorted((root / "asm" / "overlay").glob("*/entry_*.asm")):
        rel = path.relative_to(root).as_posix()
        lines = path.read_text(encoding="utf-8").splitlines()
        for i, line in enumerate(lines):
            alias = DEFC_RE.match(line)
            if alias and alias.group(1).endswith("_ovl_entry"):
                symbol, callee = alias.groups()
                key = f"{rel}::{symbol}"
                seen.add(key)
                expected = C_WRAPPERS.get(key)
                if expected is None:
                    errors.append(f"{path}:{i + 1}: unclassified overlay entry {symbol}")
                elif callee != expected:
                    errors.append(
                        f"{path}:{i + 1}: {symbol} aliases {callee} != {expected}"
                    )
                continue
            match = LABEL_RE.match(line)
            if not match or not match.group(1).endswith("_ovl_entry"):
                continue
            symbol = match.group(1)
            key = f"{rel}::{symbol}"
            seen.add(key)
            if key not in ASM_ENTRIES:
                errors.append(f"{path}:{i + 1}: {symbol} must be a DEFC alias")
    for key in sorted((set(C_WRAPPERS) | ASM_ENTRIES) - seen):
        errors.append(f"missing classified overlay entry {key}")
    return errors


def check_dispatchers(root: Path) -> list[str]:
    errors: list[str] = []
    expected = [
        "pop de",
        "pop iy",
        "pop ix",
        "ld bc, ovl_return",
        "push bc",
        "push de",
        "ld de, _spectrum_overlay_context",
        "ld h, d",
        "ld l, e",
        "di",
        "ret",
    ]
    for rel in (
        "asm/esxdos/overlay_loader.asm",
        "asm/next/overlay_loader_next.asm",
    ):
        path = root / rel
        lines = path.read_text(encoding="utf-8").splitlines()
        decoded = instructions_after_label(lines, "_spectrum_overlay_exec_cached")
        # Fastcall: L = ovl_id and H = entry_id, stored after the nested guard.
        if decoded[:2] + decoded[3:4] != [
            "ld a, (ovl_call_active)",
            "or a",
            "ld (ovl_id), hl",
        ] or not decoded[2].endswith("nested_fail"):
            errors.append(f"{path}: dispatcher must store the packed overlay arguments directly")
        if not re.search(r"(?m)^ovl_id:\s+DEFS 1\novl_entry_id:\s+DEFS 1$", "\n".join(lines)):
            errors.append(f"{path}: overlay and entry ids must be adjacent")
        if "ovl_call_loaded:" not in lines:
            errors.append(f"{path}: missing ovl_call_loaded")
            continue
        instructions = instructions_after_label(lines, "ovl_call_loaded")
        if rel == "asm/esxdos/overlay_loader.asm":
            text = "\n".join(line.strip().lower() for line in lines)
            required = (
                "call spxn_push_page_b",
                "call spxn_pop_page_b",
                "ld a, (ovl_entry_id)",
                "ld hl, _overlay_code_slot",
                "ld hl, ovl_atlas_page_of",
                "ld hl, (ovl_spxn_base)",
                "ld bc, ovl_spxn_return",
                "ld bc, ovl_return",
                "ld de, _spectrum_overlay_context",
                "ld h, d",
                "ld l, e",
            )
            if any(item not in text for item in required):
                errors.append(f"{path}: Spectranext Page-B dispatcher contract incomplete")
        else:
            if instructions[-len(expected):] != expected:
                errors.append(f"{path}: dispatcher must pass context in both DE and HL")
            if instructions[:2] != ["ld a, (ovl_entry_id)", "ld hl, _overlay_code_slot"]:
                errors.append(f"{path}: dispatcher must consume the canonical entry id directly")

        selector = instructions_after_label(lines, "ovl_select_atlas_entry")
        if selector[:1] == ["call ovl_atlas_size"]:
            # Classic shares the id check with its 128K bank copy.
            selector = instructions_after_label(lines, "ovl_atlas_size")
        if selector[:4] != [
            "ld a, (ovl_id)",
            "cp ovl_atlas_count",
            "jr nc, ovl_select_bad",
            "add a, a",
        ]:
            errors.append(f"{path}: atlas selector must consume the canonical overlay id directly")
    return errors


def instructions_after_label(lines: list[str], label: str) -> list[str]:
    try:
        start = lines.index(f"{label}:")
    except ValueError:
        return []
    instructions: list[str] = []
    for raw_line in lines[start + 1:]:
        if LABEL_RE.match(raw_line):
            break
        instruction = raw_line.split(";", 1)[0].strip().lower()
        if instruction.startswith(("public ", "extern ", "include ")):
            continue
        if instruction:
            instructions.append(re.sub(r"\s+", " ", instruction))
    return instructions


def check_rules_stack_contract(root: Path) -> list[str]:
    path = root / "asm" / "overlay" / "rules" / "rules_stub.asm"
    text = path.read_text(encoding="utf-8")
    include = "asm/app/rules_hints_coordinator.inc"
    if f'INCLUDE "{include}"' in text:
        text = text.replace(f'INCLUDE "{include}"', (root / include).read_text(encoding="utf-8"))
    lines = text.splitlines()
    errors: list[str] = []
    expected_prefix = ["push ix", "push iy", "call rules_import_board"]

    for entry in ("_rules_hints_ovl", "_rules_play_ovl", "_rules_check_ovl"):
        instructions = instructions_after_label(lines, entry)
        if instructions[:3] != expected_prefix:
            errors.append(f"{path}: {entry} must save IX/IY before importing board")

    helper = instructions_after_label(lines, "rules_import_board")
    if not helper or helper[-1] != "ret":
        errors.append(f"{path}: rules_import_board must return directly")
    if any(instruction.startswith(("push ", "pop ")) for instruction in helper):
        errors.append(f"{path}: rules_import_board must not change the caller stack")
    return errors


def check_setup_editability(root: Path) -> list[str]:
    path = root / "asm" / "overlay" / "setup" / "entry_setup.asm"
    lines = path.read_text(encoding="utf-8").splitlines()
    errors: list[str] = []
    endpoint = instructions_after_label(lines, "su_room_editable")
    if endpoint != [
        "ld a, (_setup_choice + 1)",
        "or a",
        "jr nz, su_re_mqtt",
        "ld a, (_setup_cursor)",
        "cp 3",
        "jr z, su_re_port",
        "cp 2",
        "jr nz, su_re_false",
        "ld hl, _netchesszx_direct_host",
        "ifdef netchesszx_spectranext",
        "ld a, (link_match)",
        "or a",
        "call nz, su_re_code",
        "endif",
        "ld a, (_setup_choice)",
        "or a",
        "ret",
    ]:
        errors.append(f"{path}: ROOM/IP editability must follow transport and role")
    port = instructions_after_label(lines, "su_re_port")
    if port != [
        "ld hl, _setup_port_text",
        "inc a",
        "ret",
    ]:
        errors.append(f"{path}: PORT must remain a separate DIRECT-only control")
    mqtt = instructions_after_label(lines, "su_re_mqtt")
    if mqtt != [
        "ld a, (_setup_cursor)",
        "cp 2",
        "jr nz, su_re_false",
        "ld hl, _netchesszx_mqtt_code + 2",
        "inc a",
        "ret",
    ]:
        errors.append(f"{path}: MQTT ROOM must remain the only editable MQTT endpoint")
    prepare = instructions_after_label(lines, "su_prepare_complete_connection")
    if prepare != [
        "ld hl, _setup_defined_mask",
        "ld a, (hl)",
        "and 0xf3",
        "ld (hl), a",
        "ld a, setup_clear_endpoint",
        "ld (ctx_clear_from), a",
        "call su_endpoint_valid",
        "call nz, su_set_defined_rows_2_3",
        "ret",
    ]:
        errors.append(f"{path}: changing GAME/LINK must refresh endpoint "
                      "defined bits from stored values")
    endpoint_valid = instructions_after_label(lines, "su_endpoint_valid")
    if endpoint_valid != [
        "ld a, (_setup_choice + 1)",
        "or a",
        "jr nz, su_validate_room",
        "ifdef netchesszx_spectranext",
        "ld a, (link_match)",
        "or a",
        "ret nz",
        "endif",
        "ld hl, (_netchesszx_direct_port)",
        "ld a, h",
        "or l",
        "ret z",
        "ld a, (_setup_choice)",
        "or a",
        "jp nz, su_validate_ip",
        "inc a",
        "ret",
    ]:
        errors.append(f"{path}: CREATE DIRECT must keep a valid PORT and "
                      "static IP defined")
    # The row walk is shared with MENU_CONFIG (resident on Classic).
    rows_path = root / "asm" / "app" / "setup_rows.inc"
    rows = rows_path.read_text(encoding="utf-8").splitlines()
    # Only the SpectraNext MATCH rule may sit between the row and its mask.
    focus = instructions_after_label(rows, "setup_row_visible")
    if not focus or focus[0] != "ld e, a" or (
            len(focus) > 1 and focus[1] != "ifdef netchesszx_spectranext"):
        errors.append(f"{rows_path}: endpoint controls must remain navigable")
    if len(focus) > 1 and instructions_after_label(
            rows, "setup_row_va_not_match") != ["ld a, e", "endif"]:
        errors.append(f"{rows_path}: MATCH must hand the row back to the mask rule")
    focus_mask = instructions_after_label(rows, "setup_row_va_mask")
    if focus_mask != [
        "cp row_link2",
        "jr nz, setup_row_va_audio",
        "ld a, (_setup_choice + 1)",
        "or a",
        "jr nz, setup_row_va_bit_restore",
        "ld a, (_setup_choice)",
        "or a",
        "jr z, setup_row_false",
    ]:
        errors.append(f"{rows_path}: CREATE DIRECT must skip static IP navigation")
    if instructions_after_label(rows, "setup_row_va_bit_restore") != ["ld a, e"]:
        errors.append(f"{rows_path}: endpoint navigation must restore its logical row")
    if instructions_after_label(rows, "setup_row_va_audio") != [
        "cp row_audio",
        "jr nz, setup_row_shown",
        "ld hl, _setup_defined_mask + 1",
        "bit 4, (hl)",
        "jr nz, setup_row_false",
    ]:
        errors.append(f"{rows_path}: GAME REVIEW must skip read-only SOUND navigation")
    # Row 3 is DIRECT's PORT or MQTT's broker: only the visible mask hides it.
    if "setup_row_va_check_port" in "\n".join(rows):
        errors.append(f"{rows_path}: row 3 must navigate PORT for DIRECT and "
                      "the broker for MQTT")
    return errors


def parse_overlay_defines(
    path: Path, defines: set[str] | None = None
) -> dict[str, int]:
    values: dict[str, int] = {}
    aliases: dict[str, str] = {}
    lines = (path.read_text(encoding="utf-8").splitlines()
             if defines is None else active_lines(path, defines))
    for raw_line in lines:
        match = DEFINE_RE.match(raw_line.strip())
        if not match:
            continue
        name, raw_value = match.groups()
        value_text = raw_value.split("/*", 1)[0].strip().rstrip("uUlL")
        if value_text.isdigit():
            values[name] = int(value_text)
        else:
            aliases[name] = value_text
    changed = True
    while changed:
        changed = False
        for name, alias in list(aliases.items()):
            if alias in values:
                values[name] = values[alias]
                del aliases[name]
                changed = True
    return values


def parse_screen_equ(path: Path) -> dict[str, int]:
    values: dict[str, int] = {}
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        match = EQU_RE.match(raw_line.strip())
        if match:
            values[match.group(1)] = int(match.group(2))
    return values


def parse_int(value: str) -> int:
    return int(value, 16 if value.lower().startswith("0x") else 10)


def parse_lowram_defines(path: Path) -> dict[str, int]:
    values: dict[str, int] = {}
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        match = LOWRAM_DEFINE_RE.match(raw_line.strip())
        if match:
            values[match.group(1)] = parse_int(match.group(2))
    return values


def parse_asm_equ(path: Path) -> dict[str, int]:
    values: dict[str, int] = {}
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        match = ASM_EQU_RE.match(raw_line.strip())
        if match:
            values[match.group(1)] = parse_int(match.group(2))
    return values


def check_expected_addr(
    errors: list[str],
    rel: str,
    expected: int | None,
    actual_values: dict[str, int],
    actual_name: str,
) -> None:
    actual = actual_values.get(actual_name)
    if expected is None:
        errors.append(f"{rel}: missing low-RAM expected address for {actual_name}")
    elif actual is None:
        errors.append(f"{rel}: missing EQU {actual_name}")
    elif actual != expected:
        errors.append(
            f"{rel}: {actual_name} is 0x{actual:04X}, expected 0x{expected:04X}"
        )


def check_lowram_addresses(root: Path) -> list[str]:
    errors: list[str] = []
    lowram = parse_lowram_defines(root / "src" / "spectrum" / "lowram_map.h")
    lowram.update(parse_lowram_defines(root / "src" / "spectrum" / "game_lowram.h"))
    screen = parse_asm_equ(root / "asm" / "spectrum" / "screen.asm")
    hints = parse_asm_equ(root / "asm" / "app" / "board_hints_contract.inc")
    loader = parse_asm_equ(root / "asm" / "esxdos" / "overlay_loader.asm")
    context = lowram.get("NETCHESSZX_LOWRAM_OVERLAY_CONTEXT_ADDR")
    rules_board = lowram.get("NETCHESSZX_LOWRAM_RULES_BOARD_ADDR")

    check_expected_addr(
        errors,
        "asm/app/board_hints_contract.inc",
        rules_board,
        hints,
        "NETCHESSZX_RULES_BOARD_BASE",
    )
    check_expected_addr(
        errors,
        "asm/spectrum/screen.asm",
        context,
        screen,
        "NETCHESSZX_OVERLAY_CONTEXT",
    )
    check_expected_addr(
        errors,
        "asm/esxdos/overlay_loader.asm",
        context,
        loader,
        "_spectrum_overlay_context",
    )
    return errors


def parse_entry_table(path: Path) -> tuple[int, list[str]] | None:
    entries: list[str] = []
    count: int | None = None
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.split(";", 1)[0]
        if count is None:
            count_match = DEFB_COUNT_RE.match(line)
            if count_match:
                count = int(count_match.group(1))
            continue
        match = DW_RE.match(line)
        if not match:
            if entries:
                break
            continue
        value = match.group(1)
        entries.append(value)
        if len(entries) == count:
            break
    if count is None:
        return None
    return count, entries


# Preprocessor view of overlay.h per shipped target, as its Makefile builds it.
TARGET_DEFINES = {
    "classic": set(),
    "next": {"NETCHESSZX_NEXT", "NETCHESSZX_NEXT_BANKING"},
    "spectranext": {"NETCHESSZX_SPECTRANEXT"},
}
# Entry tables whose ids differ per target, checked against that target's
# overlay.h (the others against every definition in the file).
TABLE_TARGETS = {
    "asm/overlay/direct/entry_direct.asm": "classic",
    "asm/overlay/direct/entry_direct_spectranext.asm": "spectranext",
    "asm/overlay/direct/entry_link_spectranext.asm": "spectranext",
    "asm/overlay/study/entry_study_spectranext.asm": "spectranext",
    "asm/overlay/time/entry_time.asm": "spectranext",
}
# Composition roots that mirror overlay.h ids/entries as EQUs.
SCREEN_ROOTS = {
    "classic": ("asm/spectrum/screen.asm", "asm/app/board_hints_contract.inc"),
    "next": ("asm/next/screen.asm",),
}


def overlay_macro(name: str) -> str:
    return "SPECTRUM_OVL_STATUS" if name == "MENU_LOGIC" else f"SPECTRUM_OVL_{name}"


def atlas_extras(root: Path) -> dict[str, list[str]]:
    """Return each target's ATLAS_EXTRA order from the Makefile."""
    text = (root / "Makefile").read_text(encoding="utf-8")
    study = re.search(r"^STUDY_OVERLAYS\s*:=\s*(.+)$", text, re.M)
    default = re.search(r"^ATLAS_EXTRA\s*\?=\s*(.+)$", text, re.M)
    if not study or not default:
        return {}
    study_names = study.group(1).split()

    def expand(value: str) -> list[str]:
        return [name for token in value.split()
                for name in (study_names if token == "$(STUDY_OVERLAYS)" else [token])]

    extras = {"classic": expand(default.group(1))}
    for profile, value in re.findall(
            r"ATLAS_SEED_PROFILE=(\w+) ATLAS_EXTRA='([^']*)'", text):
        extras[profile] = expand(value)
    return extras


def check_target_overlay_ids(root: Path) -> list[str]:
    """Check atlas indexes and ownership ranges for every target."""
    errors: list[str] = []
    header = root / "src" / "spectrum" / "overlay" / "overlay.h"
    policy = root / "docs" / "overlay_capabilities.json"
    owners = {name.upper(): overlay["owner"]
              for name, overlay in json.loads(policy.read_text(encoding="utf-8"))["overlays"].items()
              if "owner" in overlay}
    for name in ("ABOUT", "JOURNAL", "RECOVERY", "RESTORE", "SAVELOAD"):
        if owners.get(name) != "mixed":
            errors.append(f"{policy.relative_to(root)}: {name} must have mixed ownership")
    extras = atlas_extras(root)
    for target in TARGET_DEFINES:
        if target not in extras:
            errors.append(f"Makefile: ATLAS_EXTRA for {target} not found")
    names = set(ORDER).union(owners, *extras.values())
    for target, defines in TARGET_DEFINES.items():
        values = parse_overlay_defines(header, defines)
        atlas = ORDER + extras.get(target, [])
        errors.extend(check_overlay_ranges(header, defines, target, atlas, owners))
        for name in sorted(names):
            macro = overlay_macro(name)
            index = atlas.index(name) if name in atlas else None
            if values.get(macro) != index:
                errors.append(
                    f"{header.relative_to(root).as_posix()}: {target} {macro} "
                    f"{values.get(macro)!r} != atlas index {index!r}"
                )
        for rel in SCREEN_ROOTS.get(target, ()):
            for macro, value in parse_screen_equ(root / rel).items():
                if macro in values and values[macro] != value:
                    errors.append(
                        f"{rel}: {macro} {value} != overlay.h {target} {values[macro]}"
                    )
    return errors


def check_overlay_ranges(
    header: Path, defines: set[str], target: str, atlas: list[str], owners: dict[str, str]
) -> list[str]:
    bounds = {
        item["name"]: item["value"]
        for item in parse_constants(header, "NETCHESSZX_OVERLAY_", defines=defines)
    }
    core_first = bounds.get("NETCHESSZX_OVERLAY_CORE_FIRST")
    optional_first = bounds.get("NETCHESSZX_OVERLAY_OPTIONAL_FIRST")
    count = bounds.get("NETCHESSZX_OVERLAY_COUNT")
    if (core_first != 2 or count != len(atlas) or not isinstance(optional_first, int)
            or not core_first < optional_first < count):
        return [f"{header}: {target} invalid overlay ID range boundaries "
                f"{core_first!r}, {optional_first!r}, {count!r} for {len(atlas)} entries"]

    errors: list[str] = []
    if atlas[:core_first] != ["RULES", "BOARD"]:
        errors.append(f"{header}: {target} requires RULES and BOARD at IDs 0 and 1")
    if len(set(atlas)) != count:
        errors.append(f"{header}: {target} atlas has duplicate entries")
    for index, name in enumerate(atlas):
        expected = ("core", "mixed") if core_first <= index < optional_first else ("game",)
        owner = owners.get(name)
        if owner not in expected:
            errors.append(f"{header}: {target} {name} at ID {index} has owner {owner!r}, "
                          f"expected {' or '.join(expected)}")
    return errors


# SpectraNext runs every overlay under DI from cartridge Page B; only the
# resident frame_wait opens an interrupt window. An overlay EI or HALT must
# sit in a branch the SpectraNext build cannot take.
SPXN_DEFINE = "NETCHESSZX_SPECTRANEXT"
SPXN_ABSENT_DEFINES = {"NETCHESSZX_NEXT", "NETCHESSZX_NEXT_BANKING",
                       "NETCHESSZX_NEXT_RESIDENT", "NETCHESSZX_CLASSIC_BOOT"}
SPXN_IRQ_RE = re.compile(r"(?i)^\s*(?:\w+:\s*)?(?:ei|halt)\b|\bintrinsic_(?:ei|halt)\b")


def spxn_condition(directive: str, expr: str) -> bool | None:
    """Whether SpectraNext takes a conditional branch; None if unknown."""
    if directive in ("ifdef", "ifndef"):
        name = expr.split()[0] if expr.split() else ""
        taken = True if name == SPXN_DEFINE else (
            False if name in SPXN_ABSENT_DEFINES else None)
        return taken if directive == "ifdef" or taken is None else not taken
    if "||" in expr:
        return None
    for term in (term.replace(" ", "") for term in expr.split("&&")):
        if term == f"!defined({SPXN_DEFINE})" or any(
                term == f"defined({name})" for name in SPXN_ABSENT_DEFINES):
            return False
    return None


def check_spectranext_interrupts(root: Path) -> list[str]:
    errors: list[str] = []
    for base in ("asm/overlay", "src/spectrum/overlay"):
        c_tree = base.startswith("src")
        for path in sorted((root / base).rglob("*")):
            if path.suffix not in (".asm", ".inc", ".c", ".h"):
                continue
            frames: list[bool | None] = []
            lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
            for line_no, raw_line in enumerate(lines, 1):
                code = raw_line.split("//" if c_tree else ";", 1)[0]
                match = re.match(r"\s*#\s*(\w+)\s*(.*)" if c_tree else r"\s*(\w+)\s*(.*)",
                                 code)
                directive = match.group(1).lower() if match else ""
                if directive in ("if", "ifdef", "ifndef"):
                    frames.append(spxn_condition(directive, match.group(2)))
                elif directive == "elif" and frames:
                    frames[-1] = None
                elif directive == "else" and frames:
                    frames[-1] = None if frames[-1] is None else not frames[-1]
                elif directive == "endif" and frames:
                    frames.pop()
                elif False not in frames and SPXN_IRQ_RE.search(code):
                    errors.append(
                        f"{path.relative_to(root).as_posix()}:{line_no}: EI/HALT "
                        f"reachable in a SpectraNext overlay ({raw_line.strip()})"
                    )
    return errors


def check_entry_tables(root: Path) -> list[str]:
    errors: list[str] = []
    overlay_values = parse_overlay_defines(
        root / "src" / "spectrum" / "overlay" / "overlay.h"
    )
    screen_values = parse_screen_equ(root / "asm" / "spectrum" / "screen.asm")
    screen_values.update(parse_screen_equ(root / "asm" / "app" / "board_hints_contract.inc"))
    next_screen_values = parse_screen_equ(root / "asm" / "next" / "screen.asm")
    errors.extend(check_target_overlay_ids(root))

    tables = dict(ENTRY_TABLES)
    # SpectraNext splits DIRECT: the data phase stays in DIRECT, LINK sets the
    # link up. Their entry ids are SpectraNext's own.
    tables["asm/overlay/direct/entry_direct_spectranext.asm"] = [
        ("SPECTRUM_OVL_DIRECT_READ", "_direct_read_payload_ovl"),
        ("SPECTRUM_OVL_DIRECT_SEND", "_direct_send_text_ovl"),
        ("SPECTRUM_OVL_DIRECT_CLOSE", "_direct_close_wait_ovl"),
        ("SPECTRUM_OVL_DIRECT_HANDSHAKE", "_direct_handshake_ovl"),
    ]
    tables["asm/overlay/direct/entry_link_spectranext.asm"] = [
        *ENTRY_TABLES["asm/overlay/direct/entry_direct.asm"][:3],
        ("SPECTRUM_OVL_DIRECT_MATCH_SETUP", "_direct_match_setup_ovl"),
    ]
    # SpectraNext's STUDY also installs the review controller and CX5's bridge.
    tables["asm/overlay/study/entry_study_spectranext.asm"] = [
        ("SPECTRUM_OVL_STUDY_STEP", "_study_step_ovl"),
        ("SPECTRUM_OVL_STUDY_INSTALL", "_study_install_ovl"),
        ("SPECTRUM_OVL_STUDY_COMPUTER", "_computer_install_ovl"),
    ]
    # SpectraNext TIME dispatches its C entries directly, without wrappers.
    tables["asm/overlay/time/entry_time.asm"] = [
        ("SPECTRUM_OVL_TIME_SYNC", "_spectranext_time_sync_ovl"),
        ("SPECTRUM_OVL_TIME_CLOCK_RETRY_START", "_spectranext_time_retry_start_ovl"),
        ("SPECTRUM_OVL_TIME_CLOCK_RETRY_POLL", "_spectranext_time_retry_poll_ovl"),
        ("SPECTRUM_OVL_TIME_CLOCK_RETRY_CANCEL", "_spectranext_time_retry_cancel_ovl"),
    ]
    header = root / "src" / "spectrum" / "overlay" / "overlay.h"
    target_values = {
        target: {**overlay_values, **parse_overlay_defines(header, TARGET_DEFINES[target])}
        for target in ("classic", "spectranext")
    }
    for rel, expected in tables.items():
        path = root / rel
        values = target_values[TABLE_TARGETS[rel]] if rel in TABLE_TARGETS else overlay_values
        parsed = parse_entry_table(path)
        if parsed is None:
            errors.append(f"{path}: missing DEFB count + DW entry table")
            continue
        count, entries = parsed
        if count != len(expected):
            errors.append(f"{path}: DEFB count {count} != expected {len(expected)}")
        if entries != [symbol for _, symbol in expected]:
            errors.append(f"{path}: entry table order mismatch: {entries}")
        for index, (macro, _) in enumerate(expected):
            if macro in PRIVATE_ENTRY_MACROS:
                if macro in overlay_values:
                    errors.append(f"{path}: private entry {macro} leaked into overlay.h")
                if screen_values.get(macro) != index:
                    errors.append(
                        f"{path}: private {macro} in screen.asm is {screen_values.get(macro)!r}, expected {index}"
                    )
                if next_screen_values.get(macro, index) != index:
                    errors.append(
                        f"{path}: private {macro} in asm/next/screen.asm is "
                        f"{next_screen_values[macro]!r}, expected {index}"
                    )
                continue
            if values.get(macro) != index:
                errors.append(
                    f"{path}: {macro} in overlay.h is {values.get(macro)!r}, expected {index}"
                )
            if macro in screen_values and screen_values[macro] != index:
                errors.append(
                    f"{path}: {macro} in screen.asm is {screen_values[macro]!r}, expected {index}"
                )
    return errors


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", default=".")
    args = parser.parse_args(argv)

    root = Path(args.root)
    errors: list[str] = []
    errors.extend(check_wrappers(root))
    errors.extend(check_dispatchers(root))
    errors.extend(check_rules_stack_contract(root))
    errors.extend(check_setup_editability(root))
    errors.extend(check_entry_tables(root))
    errors.extend(check_lowram_addresses(root))
    errors.extend(check_spectranext_interrupts(root))

    if errors:
        for error in errors:
            print(f"[ERR] {error}", file=sys.stderr)
        return 1
    print("[OK] overlay entry ABI")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
