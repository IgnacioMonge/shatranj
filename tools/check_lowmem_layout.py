#!/usr/bin/env python3
"""Verify the Classic or banking-Next low-memory layout against its linker map."""

import argparse
from pathlib import Path
import re
import sys

PIECE_SPRITES_SIZE = 12 * 32
MQTT_STREAM_MAX = 223
MQTT_PACKET_MAX = 160
NEXT_SPRITE_STAGE_BYTES = 256
NEXT_PALETTE_STAGE_BYTES = 512
HELP_BUF_SIZE = 384
RULES_TMP_SIZE = 64
MIN_SP_GAP = 512
MIN_SP_GAP_WARN = 768


def parse_symbol(text, name):
    m = re.search(r"^%s\s*=\s*\$([0-9A-Fa-f]+)" % re.escape(name), text, re.M)
    if not m:
        raise SystemExit("[ERR] symbol %s not found in map" % name)
    return int(m.group(1), 16)


def parse_first_symbol(text, names):
    for name in names:
        m = re.search(r"^%s\s*=\s*\$([0-9A-Fa-f]+)" % re.escape(name),
                      text, re.M)
        if m:
            return int(m.group(1), 16)
    raise SystemExit("[ERR] none of symbols %s found in map" % ", ".join(names))


def parse_optional_symbol(text, name):
    m = re.search(r"^%s\s*=\s*\$([0-9A-Fa-f]+)" % re.escape(name),
                  text, re.M)
    return int(m.group(1), 16) if m else None


def active_text(path, defines):
    lines = []
    frames = []
    active = True
    for raw_line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        directive = raw_line.strip().lstrip("#").split()
        keyword = directive[0].upper() if directive else ""
        if keyword in ("IFDEF", "IFNDEF", "IF"):
            condition = True
            if keyword in ("IFDEF", "IFNDEF") and len(directive) > 1:
                condition = directive[1] in defines
                if keyword == "IFNDEF":
                    condition = not condition
            frames.append((active, condition))
            active = active and condition
        elif keyword == "ELSE" and frames:
            parent, condition = frames[-1]
            active = parent and not condition
        elif keyword == "ELIF" and frames:
            parent, _ = frames[-1]
            frames[-1] = (parent, True)
            active = False
        elif keyword == "ENDIF" and frames:
            active, _ = frames.pop()
        elif active:
            lines.append(raw_line)
    return "\n".join(lines)


def included_paths(path, text):
    """ASM INCLUDEs of an active text, resolved from the repository root."""
    for include in re.findall(r'^\s*INCLUDE\s+"([^"]+)"', text, re.M):
        for base in Path(path).resolve().parents:
            if (base / include).exists():
                yield base / include
                break


def parse_const(path, name, defines=frozenset(), depth=0):
    text = active_text(path, defines)
    matches = re.findall(
        r"^(?:#define\s+)?%s\s+(?:EQU\s+)?(?:0x([0-9A-Fa-f]+)|([0-9]+))u?"
        % re.escape(name),
        text,
        re.M,
    )
    # "name EQU ALIAS": resolve ALIAS in this file or one of its INCLUDEs
    # (asm/app/overlay_layout.inc owns OVL_CONTEXT and OVL_SCRATCH).
    alias = re.findall(r"^%s\s+EQU\s+([A-Za-z_]\w*)\s*(?:;.*)?$"
                       % re.escape(name), text, re.M)
    if not matches and len(alias) == 1 and depth < 4:
        for source in [path, *included_paths(path, text)]:
            try:
                return parse_const(source, alias[0], defines, depth + 1)
            except SystemExit:
                pass
    if len(matches) != 1:
        raise SystemExit("[ERR] %s not found in %s" % (name, path))
    value = matches[0]
    return int(value[0], 16) if value[0] else int(value[1], 10)


def assert_no_overlap(label, start, size, other_label, other_start, other_size):
    end = start + size
    other_end = other_start + other_size
    if start < other_end and other_start < end:
        raise SystemExit(
            "[ERR] %s 0x%04x..0x%04x overlaps %s 0x%04x..0x%04x"
            % (label, start, end - 1, other_label, other_start, other_end - 1)
        )


def classic_frame_clock_end(text, bss_end, defines=frozenset()):
    frame_clock_path = Path("asm/spectrum/frame_clock.asm")
    vector_page = parse_const(frame_clock_path, "frame_clock_vector_page", defines)
    vector_offset = parse_const(frame_clock_path, "frame_clock_vector_offset", defines)
    vector_pointer = parse_const(frame_clock_path, "frame_clock_vector_pointer", defines)
    vector_table = parse_const(frame_clock_path, "frame_clock_vector_table", defines)
    vector_fill = parse_const(frame_clock_path, "frame_clock_vector_fill", defines)
    vector_jump = parse_const(frame_clock_path, "frame_clock_vector_jump", defines)
    vector_reservation = parse_symbol(text, "_spectrum_frame_clock_vector_reservation")
    jump_symbol = parse_symbol(text, "_spectrum_frame_clock_vector_jump")
    table_symbol = parse_symbol(text, "_spectrum_frame_clock_vector_table")
    vector_head = parse_symbol(text, "__bss_frame_clock_vector_head")
    vector_end = parse_symbol(text, "__bss_frame_clock_vector_tail")
    if vector_pointer != (vector_page << 8) | vector_offset:
        raise SystemExit("[ERR] Classic IM2 vector encoding mismatch")
    if vector_table != vector_page << 8 or vector_pointer != vector_table + 0xff:
        raise SystemExit("[ERR] Classic IM2 table must span the vector page")
    # Every table byte is the fill, so any bus byte reaches the JP at fill*0x0101.
    if (vector_fill != vector_page - 1 or vector_jump != vector_fill * 0x0101 or
            vector_jump + 3 > vector_table):
        raise SystemExit("[ERR] Classic IM2 trampoline must sit at (page-1)*0x0101 below the table")
    if 0x40 <= vector_page <= 0x7f:
        raise SystemExit("[ERR] Classic IM2 vector uses the ULA snow range")
    if 0x40 <= vector_fill <= 0x7f:
        raise SystemExit("[ERR] Classic IM2 trampoline uses the ULA snow range")
    if vector_head != vector_jump or jump_symbol != vector_jump:
        raise SystemExit("[ERR] Classic IM2 trampoline requires its fixed BSS section head")
    if table_symbol != vector_table:
        raise SystemExit("[ERR] Classic IM2 table symbol does not match the vector page")
    if vector_reservation != vector_pointer:
        raise SystemExit("[ERR] Classic IM2 pointer reservation moved")
    if vector_end != vector_table + 257:
        raise SystemExit("[ERR] Classic IM2 table requires its fixed 257-byte BSS section")
    if bss_end > vector_head:
        raise SystemExit("[ERR] Classic resident BSS overlaps the fixed IM2 vector")
    # The high scratch sits right above the IM2 table, out of the stack's way:
    # an optional boot-zeroed block, then the DIRECT receive slots.
    high_head = parse_optional_symbol(text, "__bss_high_scratch_head")
    if high_head is not None:
        high_tail = parse_symbol(text, "__bss_high_scratch_tail")
        if high_head != vector_end:
            raise SystemExit("[ERR] Classic high scratch must start right after the IM2 table")
        if high_tail > 0x10000:
            raise SystemExit("[ERR] Classic high scratch runs past 0xFFFF")
        # Their DEFS width must match the C bound that fills each slot.
        payload_max = parse_const(Path("src/spectrum/transport/link.h"),
                                  "SPECTRUM_LINK_PAYLOAD_MAX", defines)
        slots = [parse_symbol(text, name) for name in (
            "_direct_rx_payload", "_direct_rx_payload2",
            "_direct_rx_payload_end")]
        zero_end = parse_optional_symbol(text, "_classic_high_zero_end")
        if slots[0] != (high_head if zero_end is None else zero_end):
            raise SystemExit("[ERR] Classic high scratch: only the boot-zeroed "
                             "block may precede the DIRECT slots")
        if slots[1] == slots[0] + payload_max:
            high_slots = slots
        else:
            # The boot capsule paints the banner once; the second slot then
            # reuses the banner info and version texts in the loaded DAT.
            screen = Path("asm/spectrum/screen.asm").read_text(encoding="utf-8")
            offsets = dict(
                (name, int(offset)) for name, offset in re.findall(
                    r"(?m)^(\w+) EQU NETCHESSZX_ASSET_BASE \+ (\d+)$", screen))
            dead = offsets["banner_info_top_msg"]
            if (slots[1] != parse_symbol(text, "asset_load_addr") + dead or
                    offsets["taboption_game_sub_labels"] - dead < payload_max):
                raise SystemExit("[ERR] Classic second DIRECT slot must sit on "
                                 "the dead DAT banner texts")
            high_slots = [slots[0], slots[2]]
        if high_slots != [slots[0] + n * payload_max
                          for n in range(len(high_slots))]:
            raise SystemExit("[ERR] Classic DIRECT receive slots must hold "
                             "SPECTRUM_LINK_PAYLOAD_MAX (%d) bytes each"
                             % payload_max)
        if high_tail != slots[-1]:
            raise SystemExit("[ERR] Classic high scratch must end with the DIRECT slots")
    # The stack runs from below the trampoline down to the resident BSS.
    return bss_end


def assert_computer_layout(text, target):
    """CX5 takes this RAM while loaded/thinking (asm/spectrum/computer_*.asm|inc)."""
    first, end = {"classic": (0x9000, 0xB600), "next": (0x0000, 0xC000),
                  "spectranext": (0x9000, 0xB000)}[target]
    names = ["_computer_load", "_computer_search", "_computer_think",
             "_computer_wait_frame", "_app_workspace", "__BSS_END_tail",
             "ponder_state", "ponder_move", "_side_to_move",
             "_netchesszx_cpu_level",
             "_spectrum_gui_side_panels_visible_state"]
    names += {
        "classic": ["frame_clock_isr", "_computer_unload", "_computer_cancel",
                    "_uart_ring", "_spectrum_net_runtime_wait_frame",
                    "_timer_roll_tick", "_session_begin_event",
                    "_spectrum_net_payload_scratch", "_status_show_endpoint",
                    "_netchesszx_session_peer_ready",
                    "_netchesszx_session_peer_mark_ready",
                    "_spectrum_net_last_ip", "_netchesszx_session_send_text"],
        "spectranext": ["_computer_unload", "_computer_cancel",
                        "_spectrum_spxn_frame_wait", "spxn_call",
                        "spxn_resume", "spxn_pause", "spxn_driver",
                        "_spectrum_net_runtime_wait_frame",
                        "_timer_roll_tick", "_session_begin_event",
                        "_spectrum_net_payload_scratch", "_status_show_endpoint",
                        "_netchesszx_session_peer_ready",
                        "_netchesszx_session_peer_mark_ready",
                        "_spectrum_net_last_ip", "_netchesszx_session_send_text"],
        "next": ["nextreg_read", "computer_gate"],
    }[target]
    if parse_symbol(text, "_computer_search") < parse_symbol(text, "_computer_load"):
        raise SystemExit("[ERR] the CPU bridge no longer starts at _computer_load")
    for name in names:
        address = parse_symbol(text, name)
        if first <= address < end:
            raise SystemExit("[ERR] %s at 0x%04x is in the RAM the CPU engine "
                             "takes (0x%04x..0x%04x)" % (name, address, first, end - 1))
    if target in ("classic", "spectranext"):
        hot_end = parse_symbol(text, "_session_begin_event")
        if hot_end >= first:
            raise SystemExit("[ERR] _session_begin_event at 0x%04x must remain below 0x%04x"
                             % (hot_end, first))
        post_hot = parse_symbol(text, "_timer_roll_tick")
        if post_hot < end:
            raise SystemExit("[ERR] _timer_roll_tick at 0x%04x must start at/above 0x%04x"
                             % (post_hot, end))
        # Here: tests import this module without tools/ on their path.
        import build_cx5
        ws_limit, work_end = {
            "classic": (build_cx5.CLASSIC_WORKSPACE, build_cx5.CLASSIC_WORK_END),
            "spectranext": (build_cx5.SPXN_WORKSPACE, build_cx5.SPXN_NET_WORK_END),
        }[target]
        stack_top = parse_first_symbol(
            text, ("__register_sp", "TAR__register_sp")) or 0x10000
        gap = stack_top - work_end
        if gap < MIN_SP_GAP:
            raise SystemExit("[ERR] GAME: CPU leaves %d stack bytes above 0x%04x, "
                             "below %d byte floor" % (gap, work_end, MIN_SP_GAP))
        print("[OK] GAME: CPU stack gap: %d >= %d bytes" % (gap, MIN_SP_GAP))
        ram_end = max(
            v for v in (
                parse_optional_symbol(text, k)
                for k in ("__BSS_END_tail", "__DATA_END_tail",
                          "__bss_lib_tail", "__bss_stdlib_tail",
                          "__bss_string_tail")
            ) if v is not None
        )
        if ram_end > ws_limit:
            raise SystemExit("[ERR] %s RAM top 0x%04x exceeds CX5 workspace 0x%04x"
                             % (target, ram_end, ws_limit))
        expected_ponder = 0x65C0 if target == "classic" else 0x6500
        ponder_state = parse_symbol(text, "ponder_state")
        ponder_move = parse_symbol(text, "ponder_move")
        if ponder_state != expected_ponder or ponder_move != expected_ponder + 6:
            raise SystemExit("[ERR] %s ponder state 0x%04x/0x%04x != expected 0x%04x"
                             % (target, ponder_state, ponder_move, expected_ponder))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--map", required=True)
    ap.add_argument(
        "--target", choices=("classic", "next", "spectranext"), required=True
    )
    args = ap.parse_args()

    with open(args.map, "r", encoding="utf-8", errors="replace") as fh:
        text = fh.read()

    assert_computer_layout(text, args.target)
    overlay_slot = parse_symbol(text, "_overlay_code_slot")
    is_next = args.target == "next"
    is_spectranext = args.target == "spectranext"
    defines = frozenset(
        ("NETCHESSZX_NEXT_BANKING",)
        if is_next
        else (("NETCHESSZX_SPECTRANEXT",) if is_spectranext else ())
    )
    expected_slot = 0x6000 if is_next else (0x2000 if is_spectranext else 0x6800)
    sprites = parse_symbol(text, "piece_sprites_16x16")
    assets_end = sprites + PIECE_SPRITES_SIZE
    stream = parse_symbol(text, "_mqtt_stream")
    packet = parse_const(Path("src/spectrum/transport/mqtt_min.h"),
                         "SPECTRUM_MQTT_SCRATCH_BASE", defines)
    lowram_path = Path("src/spectrum/lowram_map.h")
    game_lowram_path = Path("src/spectrum/game_lowram.h")
    lowram_scratch = parse_const(
        lowram_path,
        "NETCHESSZX_NEXT_OVERLAY_SCRATCH_ADDR"
        if is_next
        else "NETCHESSZX_LOWRAM_OVERLAY_SCRATCH_ADDR",
        defines,
    )
    overlay_scratch = parse_symbol(text, "_overlay_scratch_base")
    spxn_page_table = parse_optional_symbol(text, "_spxn_overlay_page_table")
    if is_spectranext and spxn_page_table is None:
        raise SystemExit("[ERR] Spectranext page table missing")
    lowram_limit = spxn_page_table if is_spectranext else overlay_slot
    overlay_scratch_size = parse_const(
        lowram_path, "NETCHESSZX_LOWRAM_OVERLAY_SCRATCH_SIZE")
    timer_roll = parse_const(
        lowram_path, "NETCHESSZX_LOWRAM_TIMER_ROLL_ADDR", defines)
    timer_roll_size = parse_const(
        lowram_path, "NETCHESSZX_LOWRAM_TIMER_ROLL_SIZE", defines)
    menu_labels = parse_const(
        Path("asm/spectrum/timer_roll_layout.inc"),
        "taboption_game_sub_labels", defines)
    timer_roll_state = parse_const(
        lowram_path, "NETCHESSZX_LOWRAM_TIMER_ROLL_STATE_ADDR", defines)
    timer_roll_state_size = parse_const(
        lowram_path, "NETCHESSZX_LOWRAM_TIMER_ROLL_STATE_SIZE", defines)
    time_last_frame = parse_const(
        lowram_path, "NETCHESSZX_LOWRAM_TIME_LAST_FRAME_ADDR", defines)
    time_move_phase = parse_const(
        lowram_path, "NETCHESSZX_LOWRAM_TIME_MOVE_PHASE_ADDR", defines)
    menu_visible = parse_const(
        lowram_path, "NETCHESSZX_LOWRAM_MENU_VISIBLE_ADDR", defines)
    menu_focus = parse_const(
        lowram_path, "NETCHESSZX_LOWRAM_MENU_FOCUS_ADDR", defines)
    menu_item = parse_const(
        lowram_path, "NETCHESSZX_LOWRAM_MENU_ITEM_ADDR", defines)
    lowram_editor_input = parse_const(
        lowram_path, "NETCHESSZX_LOWRAM_LOCAL_INPUT_ADDR", defines)
    lowram_editor_size = parse_const(
        lowram_path, "NETCHESSZX_LOWRAM_LOCAL_INPUT_SIZE", defines)
    chat_message_max = parse_const(
        Path("src/spectrum/ui/log_contract.h"),
        "NETCHESSZX_CHAT_MESSAGE_TEXT_MAX", defines)
    editor_input = parse_const(
        Path("asm/spectrum/editor_state.asm"), "editor_input", defines)
    editor_input_max = parse_const(
        Path("asm/spectrum/editor_state.asm"), "editor_input_max", defines)
    direct_rx_spill = parse_const(
        Path("asm/spectrum/shrink_kernels.asm"), "direct_rx_spill", defines)
    linked_last_frame = parse_symbol(text, "_last_frame_count")
    linked_move_phase = parse_symbol(text, "_spectrum_time_move_frame_phase")
    overlay_context = parse_const(
        lowram_path, "NETCHESSZX_LOWRAM_OVERLAY_CONTEXT_ADDR", defines)
    overlay_context_size = parse_const(
        lowram_path, "NETCHESSZX_LOWRAM_OVERLAY_CONTEXT_SIZE", defines)
    hinted_rows = parse_const(
        game_lowram_path, "NETCHESSZX_LOWRAM_HINTED_ROWS_ADDR", defines)
    hinted_rows_size = parse_const(
        game_lowram_path, "NETCHESSZX_LOWRAM_HINTED_ROWS_SIZE", defines)
    gui_state = parse_const(
        lowram_path, "NETCHESSZX_LOWRAM_GUI_STATE_ADDR", defines)
    mqtt_overlay_scratch = parse_const(
        Path("asm/overlay/mqtt_connect/entry_mqtt_connect.asm"),
        "mqtt_packet_ovl", defines)
    rules_path = Path("asm/overlay/rules/rules_stub.asm")
    rules_tmp = parse_const(rules_path, "r_tmp", defines)
    gui_log_scratch = parse_const(
        Path("asm/overlay/gui_log/entry_gui_log.asm"),
        "gui_log_msg_scratch", defines)
    rules_tmp_size = parse_const(
        Path("asm/overlay/rules/rules_stub.asm"), "rules_tmp_size")

    if stream < assets_end:
        raise SystemExit(
            "[ERR] mqtt_stream at 0x%04x overlaps runtime assets ending at "
            "0x%04x (piece sprites corrupt under MQTT). Raise "
            "SPECTRUM_MQTT_RUNTIME_ASSETS_END in mqtt_min.h." % (stream, assets_end)
        )
    if assets_end > lowram_limit:
        raise SystemExit(
            "[ERR] runtime assets end 0x%04x beyond overlay slot 0x%04x"
            % (assets_end, lowram_limit)
        )
    if not is_next:
        about_path = Path("asm/overlay/about/entry_about.asm")
        about = parse_const(about_path, "about_input", defines)
        about_size = parse_const(about_path, "about_input_size", defines)
        assert_no_overlap("about_work", about, about_size,
                          "mqtt_stream", stream, MQTT_STREAM_MAX)
        if about != packet:
            raise SystemExit(
                "[ERR] time-disjoint ABOUT work must start at MQTT packet scratch"
            )
        if about + about_size > lowram_limit:
            raise SystemExit(
                "[ERR] about_work 0x%04x..0x%04x reaches overlay slot"
                % (about, about + about_size - 1)
            )
    if not is_next and not is_spectranext:
        # Classic MENU_CONFIG links its cold block at the MOVE_LOG/CHAT_LOG arena.
        layout_path = Path("asm/esxdos/classic_bank_layout.inc")
        cold = parse_const(layout_path, "classic_menu_cold_arena")
        cold_slot = parse_const(layout_path, "classic_menu_cold_slot")
        move_log = parse_const(lowram_path, "NETCHESSZX_LOWRAM_MOVE_LOG_ADDR")
        move_log_size = parse_const(lowram_path, "NETCHESSZX_LOWRAM_MOVE_LOG_SIZE")
        chat_log = parse_const(lowram_path, "NETCHESSZX_LOWRAM_CHAT_LOG_ADDR")
        chat_log_size = parse_const(lowram_path, "NETCHESSZX_LOWRAM_CHAT_LOG_SIZE")
        if (cold != move_log or chat_log != move_log + move_log_size or
                cold_slot > move_log_size + chat_log_size):
            raise SystemExit(
                "[ERR] MENU_CONFIG cold block 0x%04x+%d outside the log arena"
                % (cold, cold_slot))
        layout_text = active_text(layout_path, defines)
        if not re.search(
            r"^\s*classic_cache_end\s+EQU\s+classic_cache_base\s*\+\s*"
            r"classic_cache_bank_slots\s*\*\s*classic_cache_slot_size\b",
            layout_text, re.M,
        ) or not re.search(
            r"^\s*classic_piece_tail_addr\s+EQU\s+classic_cache_end\b",
            layout_text, re.M,
        ):
            raise SystemExit(
                "[ERR] unexpected classic_piece_tail_addr definition in %s"
                % layout_path)
        bank_tail_end = (
            parse_const(layout_path, "classic_cache_base")
            + parse_const(layout_path, "classic_cache_bank_slots")
            * parse_const(layout_path, "classic_cache_slot_size")
            + cold_slot
        )
        if bank_tail_end > 0xF9D7:
            raise SystemExit(
                "[ERR] Classic paged cache tail 0x%04x exceeds 0xF9D7 ceiling"
                % bank_tail_end)
    if overlay_slot != expected_slot:
        raise SystemExit(
            "[ERR] linked overlay slot 0x%04x != fixed 0x%04x"
            % (overlay_slot, expected_slot)
        )
    if is_spectranext and spxn_page_table != 0x6800:
        raise SystemExit("[ERR] Spectranext page table moved from 0x6800")
    if is_spectranext:
        # One page-table byte per packed 4 KiB page, then the staging buffer.
        page_count = parse_symbol(text, "ovl_atlas_page_count")
        page_stage = parse_symbol(text, "spxn_overlay_stage")
        backend_start = parse_symbol(text, "_spxn_overlay_loader_start")
        backend_end = parse_symbol(text, "_spxn_overlay_loader_end")
        if (spxn_page_table + page_count > page_stage or
                page_stage > backend_start or
                backend_start != 0x6E00 or backend_end > 0x7000):
            raise SystemExit(
                "[ERR] Spectranext overlay backend/page table exceeds 0x6800..0x6fff"
            )
    if (lowram_scratch != overlay_scratch or
            mqtt_overlay_scratch != overlay_scratch or
            rules_tmp != overlay_scratch or
            gui_log_scratch != overlay_scratch):
        raise SystemExit(
            "[ERR] overlay scratch mismatch: map 0x%04x, header 0x%04x, "
            "MQTT 0x%04x, rules 0x%04x, GUI log 0x%04x"
            % (overlay_scratch, lowram_scratch, mqtt_overlay_scratch,
               rules_tmp, gui_log_scratch)
        )
    codec_path = Path("asm/overlay/journal/stj_codec.asm")
    append_path = Path("asm/overlay/saveload/journal_append.asm")
    if is_next:
        # Next runs esxDOS with MMU1 = ROM, so 0x3C78 cannot be a file
        # buffer: both use SAVELOAD's 160-byte overlay-BSS ja_io_buf.
        codec_text = active_text(codec_path, defines)
        append_text = active_text(append_path, defines)
        if ("stj_scratch EQU ja_io_buf" not in codec_text or
                "journal_append_buf EQU ja_io_buf" not in append_text or
                not re.search(r"^ja_io_buf:\s*\n\s*defs 160", append_text,
                              re.M)):
            raise SystemExit(
                "[ERR] Next journal file buffer must be SAVELOAD's "
                "160-byte ja_io_buf"
            )
        journal_scratch = append_scratch = overlay_scratch
    else:
        journal_scratch = parse_const(codec_path, "stj_scratch", defines)
        append_scratch = parse_const(append_path, "journal_append_buf",
                                     defines)
    header_size = parse_const(codec_path, "STJ_HDR_SIZE", defines)
    codec_chunk = parse_const(codec_path, "STJ_CHUNK_SIZE", defines)
    append_chunk = parse_const(append_path, "JA_CHUNK", defines)
    codec_used = header_size + codec_chunk
    append_used = append_chunk
    if is_spectranext:
        codec_used += 2 * parse_const(codec_path, "STJ_PATH_SIZE", defines)
        append_used += parse_const(append_path, "JA_PATH_SIZE", defines)
    # Record pairs and all per-chunk counters must fit in one byte.
    if (journal_scratch != overlay_scratch or
            append_scratch != overlay_scratch or
            not 0 < codec_chunk < 256 or codec_chunk % 2 or
            not 0 < append_chunk < 256 or append_chunk % 2 or
            max(codec_used, append_used) > overlay_scratch_size):
        raise SystemExit(
            "[ERR] journal scratch mismatch: codec 0x%04x, append "
            "0x%04x, map 0x%04x" % (journal_scratch, append_scratch,
                                    overlay_scratch)
        )
    if is_spectranext:
        # SpectraNext replays SHATJRNL.NEW from RECOVERY: one chunk plus the
        # staged path in the same overlay scratch.
        replay_path = Path("asm/overlay/recovery/rcv_replay.asm")
        replay_buf = parse_const(replay_path, "journal_append_buf", defines)
        replay_chunk = parse_const(replay_path, "JA_CHUNK", defines)
        replay_used = replay_chunk + parse_const(replay_path, "JA_PATH_SIZE",
                                                 defines)
        if (replay_buf != overlay_scratch or
                not 0 < replay_chunk < 256 or replay_chunk % 2 or
                replay_used > overlay_scratch_size):
            raise SystemExit(
                "[ERR] RECOVERY replay scratch mismatch: 0x%04x + %d bytes, "
                "map 0x%04x" % (replay_buf, replay_used, overlay_scratch)
            )
    if overlay_scratch_size != MQTT_PACKET_MAX:
        raise SystemExit(
            "[ERR] overlay scratch size %d != MQTT packet size %d"
            % (overlay_scratch_size, MQTT_PACKET_MAX)
        )
    if is_spectranext:
        loader_path = Path("asm/esxdos/overlay_loader.asm")
        stage = parse_const(loader_path, "spxn_overlay_stage", defines)
        chunk = parse_const(loader_path, "spxn_overlay_chunk", defines)
        header_stage = parse_const(
            lowram_path, "NETCHESSZX_LOWRAM_SPXN_OVERLAY_STAGE_ADDR", defines)
        header_chunk = parse_const(
            lowram_path, "NETCHESSZX_LOWRAM_SPXN_OVERLAY_STAGE_SIZE", defines)
        boot = parse_const(loader_path, "spxn_boot_org", defines)
        load_chunk = parse_const(
            lowram_path, "NETCHESSZX_LOWRAM_SPXN_LOAD_CHUNK_SIZE", defines)
        if (stage != header_stage or chunk != load_chunk or
                stage < spxn_page_table + page_count or
                stage + chunk + 2 > boot or
                parse_symbol(text, "__spxn_boot_head") != boot or
                parse_symbol(text, "__spxn_boot_tail") > stage + header_chunk or
                stage + header_chunk + 2 > backend_start):
            raise SystemExit("[ERR] Spectranext overlay staging overlaps low CODE")
        chunk = header_chunk
        # VIEW 3D cache: the stage tail below app_workspace (lowram_map.h).
        workspace_size = parse_const(
            lowram_path, "NETCHESSZX_LOWRAM_SPXN_APP_WORKSPACE_SIZE", defines)
        cache_size = parse_const(
            lowram_path, "NETCHESSZX_LOWRAM_SPXN_C3D_CACHE_SIZE", defines)
        cache = parse_symbol(text, "c3d_cache")
        if cache != stage + chunk - workspace_size - cache_size:
            raise SystemExit(
                "[ERR] Spectranext VIEW 3D cache 0x%04x != stage tail 0x%04x"
                % (cache, stage + chunk - workspace_size - cache_size))
        # STJ2 INFO pair: asm/spectrum/journal.asm DEFCs, below the cache.
        stj = parse_symbol(text, "_spectrum_stj_info")
        stj_size = parse_const(
            lowram_path, "NETCHESSZX_LOWRAM_SPXN_STJ_INFO_SIZE", defines)
        if (stj != cache - stj_size or
                parse_symbol(text, "_spectrum_stj_info_load") != stj + 32):
            raise SystemExit(
                "[ERR] Spectranext STJ INFO 0x%04x != below cache 0x%04x"
                % (stj, cache - stj_size))
    if rules_tmp_size != RULES_TMP_SIZE or rules_tmp_size > overlay_scratch_size:
        raise SystemExit(
            "[ERR] rules scratch size %d invalid for %d-byte overlay scratch"
            % (rules_tmp_size, overlay_scratch_size)
        )
    overlay_scratch_end = overlay_scratch + overlay_scratch_size
    if overlay_scratch_end > lowram_limit:
        raise SystemExit(
            "[ERR] overlay scratch 0x%04x..0x%04x reaches overlay slot"
            % (overlay_scratch, overlay_scratch_end - 1)
        )
    if (not is_next and
            not (about <= overlay_scratch and
                 overlay_scratch_end <= about + about_size)):
        raise SystemExit(
            "[ERR] time-disjoint ABOUT work no longer contains overlay scratch"
        )
    assert_no_overlap("timer roll arena", timer_roll, timer_roll_size,
                      "overlay scratch", overlay_scratch,
                      overlay_scratch_size)
    # Player identity ("MNAME <name>" line + peer name) must survive every
    # time-disjoint user of the surrounding scratch.
    identity = parse_const(
        lowram_path, "NETCHESSZX_LOWRAM_PLAYER_NAME_LINE_ADDR", defines)
    identity_size = (
        parse_const(lowram_path, "NETCHESSZX_LOWRAM_PLAYER_NAME_LINE_SIZE") +
        parse_const(lowram_path, "NETCHESSZX_LOWRAM_PEER_NAME_SIZE"))
    turn_stats = identity + identity_size
    turn_stats_size = parse_const(lowram_path, "NETCHESSZX_LOWRAM_TURN_STATS_SIZE")
    game_stats = turn_stats + turn_stats_size
    game_stats_size = parse_const(lowram_path, "NETCHESSZX_LOWRAM_GAME_STATS_SLOT_SIZE")
    captures_size = parse_const(game_lowram_path, "NETCHESSZX_LOWRAM_CHESS_CAPTURES_SIZE")
    if turn_stats_size != 28 or game_stats_size != 5:
        raise SystemExit("[ERR] statistics require a 28-byte timing record and a 5-byte game slot")
    if captures_size != parse_const(Path("src/common/chess/game_stats.h"),
                                    "GAME_STATS_CAPTURE_SIZE") or captures_size > game_stats_size:
        raise SystemExit("[ERR] chess capture record does not match its fixed low-RAM slot")
    if parse_symbol(text, "_spectrum_game_stats") != turn_stats:
        raise SystemExit("[ERR] turn stats do not match the fixed low-RAM map")
    if game_stats + game_stats_size > (0x4000 if is_next else lowram_limit):
        raise SystemExit("[ERR] game stats exceed their low-RAM window")
    identity_neighbours = [
        ("mqtt_stream", stream, MQTT_STREAM_MAX),
        ("MQTT packet scratch", packet, MQTT_PACKET_MAX),
        ("overlay scratch", overlay_scratch, overlay_scratch_size),
        ("timer roll arena", timer_roll, timer_roll_size),
    ]
    if is_next:
        next_stages = Path("asm/next/extension_bank_layout.asm")
        next_3d_cache = parse_const(lowram_path, "NETCHESSZX_NEXT_3D_CACHE_ADDR", defines)
        next_3d_cache_size = parse_const(lowram_path, "NETCHESSZX_NEXT_3D_CACHE_SIZE", defines)
        if parse_symbol(text, "next3d_cache") != next_3d_cache:
            raise SystemExit("[ERR] linked next3d_cache does not match low-RAM map")
        if parse_const(next_stages, "next_3d_cache", defines) != next_3d_cache:
            raise SystemExit("[ERR] extension layout next_3d_cache does not match low-RAM map")
        if next_3d_cache + next_3d_cache_size > 0x4000:
            raise SystemExit("[ERR] Next 3D cache exceeds the permanent low-RAM page")
        identity_neighbours += [
            ("Next sprite stage",
             parse_const(next_stages, "next_sprite_stage", defines),
             NEXT_SPRITE_STAGE_BYTES),
            ("Next palette stage",
             parse_const(next_stages, "next_palette_stage", defines),
             NEXT_PALETTE_STAGE_BYTES),
            ("Next 3D cache", next_3d_cache, next_3d_cache_size),
        ]
        for label, start, size in identity_neighbours[:-1]:
            assert_no_overlap("Next 3D cache", next_3d_cache, next_3d_cache_size,
                              label, start, size)
        if identity + identity_size > 0x4000:
            raise SystemExit("[ERR] Next player identity leaves its low page")
    else:
        identity_neighbours.append(("about_work", about, about_size))
        if identity + identity_size > lowram_limit:
            raise SystemExit("[ERR] player identity reaches overlay slot")
    if is_spectranext:
        identity_neighbours.append((
            "XFS directory scratch",
            parse_const(lowram_path, "NETCHESSZX_LOWRAM_XFS_DIR_SCRATCH_ADDR",
                        defines),
            parse_const(lowram_path, "NETCHESSZX_LOWRAM_XFS_DIR_SCRATCH_SIZE")))
        # The cartridge stages one DIRECT recv (cursor, length, packet) in the
        # inactive MQTT stream just below the identity.
        pending = parse_const(
            lowram_path, "NETCHESSZX_LOWRAM_SPXN_DIRECT_PENDING_CURSOR_ADDR",
            defines)
        pending_data = parse_const(
            lowram_path, "NETCHESSZX_LOWRAM_SPXN_DIRECT_PENDING_DATA_ADDR",
            defines)
        identity_neighbours.append((
            "DIRECT pending recv", pending,
            pending_data + MQTT_PACKET_MAX - pending))
    for label, start, size in identity_neighbours:
        assert_no_overlap("turn stats", turn_stats, turn_stats_size, label, start, size)
        assert_no_overlap("game stats slot", game_stats, game_stats_size, label, start, size)
        assert_no_overlap("player identity", identity, identity_size,
                          label, start, size)
    if not is_next:
        ponder_state = parse_symbol(text, "ponder_state")
        ponder_move = parse_symbol(text, "ponder_move")
        if ponder_state < stream or ponder_move + 6 > identity:
            raise SystemExit("[ERR] ponder block 0x%04x..0x%04x leaves idle MQTT slot 0x%04x..0x%04x"
                             % (ponder_state, ponder_move + 5, stream, identity - 1))
        if is_spectranext and ponder_move + 6 > pending:
            raise SystemExit("[ERR] Spectranext ponder block 0x%04x..0x%04x overlaps DIRECT recv 0x%04x"
                             % (ponder_state, ponder_move + 5, pending))
    if timer_roll_state != overlay_context + overlay_context_size or \
            timer_roll_state + timer_roll_state_size > hinted_rows:
        raise SystemExit("[ERR] timer roll state exceeds its fixed low-RAM gap")
    if gui_state != hinted_rows + hinted_rows_size or gui_state + 7 != 0x5FFF:
        raise SystemExit("[ERR] GUI state does not fill the fixed low-RAM tail")
    gui_symbols = (
        ("_notice_ticks", 0),
        ("_notice_error", 1),
        ("_notice_success", 2),
        ("_last_ply_seen", 3),
        ("_move_line_count", 5),
        ("_chat_line_count", 6),
    )
    for symbol, offset in gui_symbols:
        if parse_symbol(text, symbol) != gui_state + offset:
            raise SystemExit(
                "[ERR] %s does not match its fixed low-RAM address" % symbol
            )
    if linked_last_frame != time_last_frame or linked_move_phase != time_move_phase:
        raise SystemExit(
            "[ERR] frame timing state does not match its fixed low-RAM map"
        )
    if (menu_visible != time_move_phase + 1 or
            menu_focus != menu_visible + 1 or
            menu_item != menu_focus + 1 or menu_item + 1 != hinted_rows):
        raise SystemExit("[ERR] top-menu state does not fill its low-RAM gap")
    if direct_rx_spill != assets_end:
        raise SystemExit(
            "[ERR] DIRECT ASM spill 0x%04x != runtime assets end 0x%04x"
            % (direct_rx_spill, assets_end)
        )
    # The runtime DAT address comes from the selected screen root's layout.
    screen_root = Path("asm/next/screen.asm" if is_next else "asm/spectrum/screen.asm")
    asset_offsets = dict(re.findall(
        r"(?m)^(\w+) EQU NETCHESSZX_ASSET_BASE \+ (\d+)$",
        screen_root.read_text(encoding="utf-8")))
    expected_menu_labels = (parse_const(screen_root, "NETCHESSZX_ASSET_BASE") +
                            int(asset_offsets["taboption_game_sub_labels"]))
    if not is_next:
        # Piece-set reloads start at piece_sprites_16x16; the spare slots end
        # before it and hold relocated state.
        asset_base = parse_const(screen_root, "NETCHESSZX_ASSET_BASE")
        name_size = 1 + parse_const(Path("src/common/protocol/platform_protocol.h"),
                                    "NETCHESS_PLAYER_NAME_MAX")
        spare_high = int(asset_offsets["dat_spare_high"])
        if (parse_symbol(text, "_spectrum_moves_header_shown") != asset_base + spare_high or
                int(asset_offsets["piece_sprites_16x16"]) - spare_high != 2 * name_size):
            raise SystemExit("[ERR] MOVES cache must fill the high spare DAT slot exactly")
        if is_spectranext and parse_const(
                lowram_path, "NETCHESSZX_LOWRAM_SPXN_DAT_SPARE_ADDR", defines) != (
                    asset_base + int(asset_offsets["dat_spare_low"])):
            raise SystemExit("[ERR] Setup lobby state must sit on the low spare DAT slot")
    if menu_labels != expected_menu_labels:
        raise SystemExit(
            "[ERR] menu Roller labels 0x%04x != runtime DAT 0x%04x"
            % (menu_labels, expected_menu_labels)
        )
    if editor_input != lowram_editor_input:
        raise SystemExit(
            "[ERR] resident editor input does not match its fixed low-RAM map"
        )
    if (editor_input_max != chat_message_max or
            editor_input_max + 1 != lowram_editor_size):
        raise SystemExit(
            "[ERR] resident editor limit does not match chat/low-RAM contracts"
        )
    if not is_next:
        if timer_roll != overlay_scratch_end or \
                timer_roll + timer_roll_size > lowram_limit:
            raise SystemExit("[ERR] Classic timer roll arena exceeds low RAM")

    next_layout = Path("asm/next/extension_bank_layout.asm")
    if is_next:
        stage = parse_const(next_layout, "next_sprite_stage", defines)
        palette_stage = parse_const(next_layout, "next_palette_stage", defines)
        stage_match = re.search(
            r"^next_sprite_stage\s*=\s*\$([0-9A-Fa-f]+)", text, re.M)
        if stage_match:
            linked_stage = int(stage_match.group(1), 16)
            if linked_stage != stage:
                raise SystemExit(
                    "[ERR] linked/source Next sprite stage mismatch"
                )
            stage = linked_stage
        assert_no_overlap("next_sprite_stage", stage, NEXT_SPRITE_STAGE_BYTES,
                          "mqtt_stream", stream, MQTT_STREAM_MAX)
        assert_no_overlap("next_sprite_stage", stage, NEXT_SPRITE_STAGE_BYTES,
                          "MQTT packet scratch", packet, MQTT_PACKET_MAX)
        if packet + MQTT_PACKET_MAX != stage:
            raise SystemExit(
                "[ERR] MQTT packet scratch must end at Next sprite stage"
            )
        if stage + NEXT_SPRITE_STAGE_BYTES != overlay_scratch:
            raise SystemExit(
                "[ERR] Next sprite stage must end at overlay scratch 0x%04x"
                % overlay_scratch
            )
        if stage + NEXT_SPRITE_STAGE_BYTES > lowram_limit:
            raise SystemExit(
                "[ERR] next_sprite_stage 0x%04x..0x%04x reaches overlay slot"
                % (stage, stage + NEXT_SPRITE_STAGE_BYTES - 1)
            )
        if overlay_scratch_end != palette_stage:
            raise SystemExit(
                "[ERR] Next overlay scratch must end at palette stage"
            )
        if palette_stage + NEXT_PALETTE_STAGE_BYTES > 0x4000:
            raise SystemExit(
                "[ERR] Next palette stage exceeds permanent slot-1 page"
            )
        if timer_roll != palette_stage + NEXT_PALETTE_STAGE_BYTES or \
                timer_roll + timer_roll_size > 0x4000:
            raise SystemExit("[ERR] Next timer roll arena exceeds slot 1")
    help_path = Path("asm/overlay/menu_logic/help_render.asm")
    help_buf = parse_const(help_path, "help_buf", defines)
    if "ld bc, %d" % HELP_BUF_SIZE not in active_text(help_path, defines):
        raise SystemExit("[ERR] help_render.asm read size must stay %d bytes"
                         % HELP_BUF_SIZE)
    help_limit = 0x4000 if is_next else lowram_limit
    if help_buf < assets_end or help_buf + HELP_BUF_SIZE > help_limit:
        raise SystemExit(
            "[ERR] help_buf 0x%04x..0x%04x leaves its low-RAM window"
            % (help_buf, help_buf + HELP_BUF_SIZE - 1)
        )
    help_protected = [
        ("mqtt_stream", stream, MQTT_STREAM_MAX),
        ("timer roll arena", timer_roll, timer_roll_size),
        ("player identity", identity, identity_size),
        ("turn stats", turn_stats, turn_stats_size),
        ("game stats slot", game_stats, game_stats_size),
    ]
    if is_next:
        help_protected.append(("Next 3D cache", next_3d_cache, next_3d_cache_size))
        help_protected.append(("Next palette stage", palette_stage, NEXT_PALETTE_STAGE_BYTES))
    if is_spectranext:
        help_protected.append(("DIRECT pending recv", pending,
                               pending_data + MQTT_PACKET_MAX - pending))
    for label, start, size in help_protected:
        assert_no_overlap("help_buf", help_buf, HELP_BUF_SIZE, label, start, size)
    bss_candidates = [
        parse_optional_symbol(text, name)
        for name in ("__BSS_END_tail", "__BSS_END", "__bss_end",
                     "__bss_lib_tail", "__bss_compiler_tail", "__bss_user_tail")
    ]
    bss_end = max(value for value in bss_candidates if value is not None)
    stack_top = parse_first_symbol(text,
                                  ("__register_sp", "TAR__register_sp"))
    if stack_top == 0:
        stack_top = 0x10000
    if not is_next and not is_spectranext:
        im2_jump = parse_symbol(text, "_spectrum_frame_clock_vector_jump")
        if stack_top > im2_jump:
            raise SystemExit("[ERR] Classic stack must start below the IM2 trampoline")
        paged_bank_gap = stack_top - bank_tail_end
        if paged_bank_gap < 1024:
            raise SystemExit(
                "[ERR] Classic SP 0x%04x minus paged cache ceiling 0x%04x leaves %d B (< 1024 B)"
                % (stack_top, bank_tail_end, paged_bank_gap)
            )
        bss_end = classic_frame_clock_end(text, bss_end, defines)
        print(
            "[OK] Classic IM2 frame clock: table 0x%04x..0x%04x, jump 0x%04x; "
            "snow-safe fixed BSS reservation"
            % (parse_symbol(text, "_spectrum_frame_clock_vector_table"),
               parse_symbol(text, "_spectrum_frame_clock_vector_table") + 256,
               parse_symbol(text, "_spectrum_frame_clock_vector_jump"))
        )
    stack_gap = stack_top - bss_end
    if stack_gap < MIN_SP_GAP:
        raise SystemExit(
            "[ERR] SP 0x%04x minus BSS_END 0x%04x leaves %d bytes, "
            "below %d byte floor"
            % (stack_top, bss_end, stack_gap, MIN_SP_GAP)
        )
    if stack_gap < MIN_SP_GAP_WARN:
        print(
            "[WARN] SP 0x%04x minus BSS_END 0x%04x leaves %d bytes, "
            "below %d byte warning"
            % (stack_top, bss_end, stack_gap, MIN_SP_GAP_WARN)
        )
    print("[OK] SP gap hard floor: %d >= %d bytes"
          % (stack_gap, MIN_SP_GAP))
    print(
        "[OK] lowmem layout: assets end 0x%04x <= mqtt_stream 0x%04x"
        % (assets_end, stream)
    )
    print(
        "[OK] linked overlay scratch: 0x%04x..0x%04x; header/slot match"
        % (overlay_scratch, overlay_scratch_end - 1)
    )
    xfs_state_end = parse_optional_symbol(text, "_spxn_xfs_state_end")
    if xfs_state_end is not None:
        xfs_state = parse_const(lowram_path,
                                "NETCHESSZX_LOWRAM_XFS_STATE_ADDR", defines)
        xfs_state_size = parse_const(lowram_path,
                                     "NETCHESSZX_LOWRAM_XFS_STATE_SIZE", defines)
        xfs_scratch = parse_const(
            lowram_path, "NETCHESSZX_LOWRAM_XFS_DIR_SCRATCH_ADDR", defines)
        linked_scratch = parse_symbol(text, "_spxn_xfs_dir_scratch")
        bss_user = parse_symbol(text, "__bss_user_head")
        bss_user_size = parse_symbol(text, "__bss_user_size")
        low_bss_end = parse_symbol(text, "__BSS_END_tail")
        bss_user_limit = parse_const(
            lowram_path, "NETCHESSZX_LOWRAM_SPXN_BSS_USER_LIMIT", defines)
        net_state = parse_symbol(text, "_active_link")
        keepalive = parse_symbol(text, "_mqtt_broker_keepalive")

        if xfs_state_end != xfs_state + xfs_state_size:
            raise SystemExit("[ERR] linked XFS state binding mismatch")
        if linked_scratch != xfs_scratch:
            raise SystemExit("[ERR] linked XFS directory scratch mismatch")
        if bss_user != parse_const(
                lowram_path, "NETCHESSZX_LOWRAM_SPXN_BSS_USER_ADDR", defines):
            raise SystemExit("[ERR] Spectranext bss_user anchor mismatch")
        if (bss_user_size > bss_user_limit or
                bss_user + bss_user_size > xfs_state or
                low_bss_end > xfs_state):
            raise SystemExit("[ERR] Spectranext bss_user exceeds reserved range")
        # The C variables, between the stage's first 1 KB and the CPU bridge's.
        bss_c = parse_symbol(text, "__bss_compiler_head")
        bss_c_end = parse_symbol(text, "__bss_compiler_tail")
        bss_c_limit = parse_const(
            lowram_path, "NETCHESSZX_LOWRAM_SPXN_BSS_LIMIT", defines)
        if bss_c != parse_const(
                lowram_path, "NETCHESSZX_LOWRAM_SPXN_BSS_ADDR", defines):
            raise SystemExit("[ERR] Spectranext bss_compiler anchor mismatch")
        if (bss_c_end > bss_c + bss_c_limit or
                bss_c + bss_c_limit > parse_symbol(text, "computer_snapshot") or
                parse_symbol(text, "computer_table") + 1024 > bss_c):
            raise SystemExit("[ERR] Spectranext bss_compiler exceeds its range")
        stj_info = parse_optional_symbol(text, "_spectrum_stj_info")
        dyn_count = parse_const(
            Path("asm/spectrum/computer_spxn_stage.inc"), "computer_dyn_count", defines
        )
        if stj_info is not None and dyn_count >= stj_info:
            raise SystemExit(
                "[ERR] Spectranext computer_dyn_count 0x%04x reaches _spectrum_stj_info 0x%04x"
                % (dyn_count, stj_info)
            )
        # The CX5 bridge takes the place of the overlay preloader after the boot.
        if (parse_symbol(text, "computer_stage") != backend_start or
                parse_symbol(text, "computer_stage_end") !=
                parse_symbol(text, "ovl_spxn_map")):
            raise SystemExit("[ERR] Spectranext CPU bridge range mismatch")
        if net_state != xfs_state_end or keepalive + 2 > 0x5C00:
            raise SystemExit("[ERR] Spectranext transport-state binding mismatch")
        for forbidden in ("_uart_ring", "_net_uart_init", "_line_buf"):
            if parse_optional_symbol(text, forbidden) is not None:
                raise SystemExit(
                    "[ERR] Spectranext image retains inactive UART symbol %s"
                    % forbidden
                )
        print(
            "[OK] Spectranext lowmem: bss_user 0x%04x..0x%04x, "
            "XFS 0x%04x..0x%04x, net 0x%04x..0x%04x"
            % (bss_user, bss_user + bss_user_size - 1,
               xfs_state, xfs_state_end - 1,
               net_state, keepalive + 1)
        )
        print("[OK] Spectranext C variables: 0x%04x..0x%04x, %d bytes free"
              % (bss_c, bss_c_end - 1, bss_c + bss_c_limit - bss_c_end))
    return 0


if __name__ == "__main__":
    sys.exit(main())
