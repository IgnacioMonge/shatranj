#!/usr/bin/env python3
"""Compare app.c cold resident functions (APP_COLD_ASM=1 vs 0).

Covers Classic, Next and SpectraNext:
- connection_preflight_run
- session_setup_run (including SpectraNext lobby sync/finish)
- handle_opponent_disconnected_with
- current_theme_prefs
- clock_sync_run (Classic; Next/SpectraNext alias spectrum_link_sync_time)
"""

from __future__ import annotations

import re
from itertools import product
from pathlib import Path

import c2asm_calls as calls
from c2asm_calls import Case, Stub

ENTRIES = {
    "Classic": (
        "clock_sync_run",
        "connection_preflight_run",
        "session_setup_run",
        "handle_opponent_disconnected_with",
        "current_theme_prefs",
    ),
    "Next": (
        "connection_preflight_run",
        "session_setup_run",
        "handle_opponent_disconnected_with",
        "current_theme_prefs",
    ),
    "SpectraNext": (
        "connection_preflight_run",
        "session_setup_run",
        "handle_opponent_disconnected_with",
        "current_theme_prefs",
    ),
}

THEME = "_netchesszx_board_theme_index"
SET = "_netchesszx_piece_set_index"
HINTS = "_netchesszx_movement_hints"
MUTE = "_netchesszx_audio_mute"
VIEW3D = "_spectrum_next_3d_start_view"
TZ = "_netchesszx_timezone"
TZ_LAST = "_netchesszx_timezone_last"
RTC = "_netchesszx_rtc_available"
RESTART = "_setup_restart_requested"
PREFLIGHT_MSG = "_preflight_retry_msg"
CONFIRM = "_confirm_action"
TURN = "_local_turn"
VIEW = "_spectrum_setup_view"
OVL_ERR = "_spectrum_app_overlay_load_error"
MSG_PF = "_msg_preflight_failed"
MSG_RET = "_msg_retrying"


def peer_name_addr(label: str) -> str:
    return "0x3f3b" if label == "Next" else "0x65ea"


def stubs(_label: str) -> list[Stub]:
    return [
        Stub("netchesszx_piece_set_load", "L"),
        Stub("spectrum_gui_notify_msg", "LH"),
        Stub("spectrum_net_apply_rtc_clock"),
        Stub("spectrum_net_sync_time"),
        Stub("notify_info", body="    ld hl,(a_hl)\n    call log_cstr"),
        Stub("notify_error", "LH"),
        Stub("spectrum_net_preflight_run", "L"),
        Stub("spectrum_net_runtime_clock_ready"),
        Stub("preflight_clock_run"),
        Stub(
            "spectrum_gui_draw_status",
            body="    ld hl,(_preflight_retry_msg)\n    call log_cstr",
        ),
        Stub(
            "spectrum_setup_open",
            "L",
            body="    ld a,(a_hl)\n    cp 0x80\n    jr nz,sso_skip\n"
            "    ld hl,_spectrum_app_overlay_load_error\n"
            "    ld (_preflight_retry_msg),hl\nsso_skip:",
        ),
        Stub("spectrum_board_reset"),
        Stub("spectrum_setup_apply_initial_view"),
        Stub("spectrum_gui_animate_board_pieces"),
        Stub("status_show_phase", "L"),
        Stub("spectrum_update_take_notice"),
        Stub("spectrum_update_pulse"),
        Stub("suppress_current_key"),
        Stub("spectrum_input_poll_event"),
        Stub("spectrum_net_runtime_wait_frame"),
        Stub("spectrum_gui_about_visible"),
        Stub("setup_review_key", "L"),
        Stub("spectrum_setup_step", "L"),
        Stub("setup_lobby_sync", "L"),
        Stub("setup_lobby_finish", "L"),
        Stub("cursor_hide"),
        Stub("clear_disconnected_session_state"),
        Stub("edit_stop_clear"),
        Stub("reset_board_moves_chat"),
        Stub("spectrum_gui_moves_header"),
        Stub("spectrum_gui_hide_board_pieces"),
        Stub("restore_about_full_board_if_visible"),
        Stub("spectrum_gui_set_connected", "L"),
        Stub("spectrum_audio_cue", "L"),
    ]


def watch(label: str) -> list[tuple[str, int]]:
    out = [
        (THEME, 1),
        (SET, 1),
        (HINTS, 1),
        (MUTE, 1),
        (VIEW3D, 1),
        (TZ, 1),
        (TZ_LAST, 1),
        (RTC, 1),
        (RESTART, 1),
        (CONFIRM, 1),
        (TURN, 1),
    ]
    out.append((peer_name_addr(label), 9))
    if label == "SpectraNext":
        out.append(("0x62a6", 1))
    return out


EXTRA = "\n".join(
    (
        f"{THEME}: DEFB 0",
        f"{SET}: DEFB 0",
        f"{HINTS}: DEFB 0",
        f"{MUTE}: DEFB 0",
        f"{VIEW3D}: DEFB 0",
        f"{TZ}: DEFB 0",
        f"{TZ_LAST}: DEFB 0",
        f"{RTC}: DEFB 0",
        f"{RESTART}: DEFB 0",
        f"{PREFLIGHT_MSG}: DEFW 0",
        f"{CONFIRM}: DEFB 0",
        f"{TURN}: DEFB 0",
        f"{VIEW}: DEFS 55",
        f'{OVL_ERR}: DEFM "File read failed", 0',
        f'{MSG_PF}: DEFM "ESP/WiFi failed", 0',
        f'{MSG_RET}: DEFM "RETRYING...", 0',
        "log_cstr:",
        "    ld a,(hl)",
        "    or a",
        "    ret z",
        "    call log_a",
        "    inc hl",
        "    jr log_cstr",
    )
) + "\n"


def prepare_asm(label: str, module: str, _tmp: Path) -> str:
    # Non-Classic builds emit inline _msg_preflight_failed/_msg_retrying inside
    # connection_preflight_run; point them at EXTRA so C and ASM share symbols.
    if label == "Classic":
        return module
    module = module.replace("_msg_preflight_failed:", "_unused_pf:").replace(
        "_msg_retrying:", "_unused_ret:"
    )
    return re.sub(
        r"(?i)PUBLIC\s+(_msg_(?:preflight_failed|retrying))",
        r"EXTERN \1",
        module,
    )


def cases(label: str) -> list[Case]:
    out: list[Case] = []

    # current_theme_prefs: bit-packing across valid values and high-bit noise.
    for th, st, hi, mu, v3 in product(
        (0, 5, 7, 0xFA), (0, 2, 0xFD), (0, 1, 0xFE), (0, 1, 0xFF), (0, 1, 0xFE)
    ):
        if (th & 7) in (0, 5) or (st & 3) == 2:
            out.append(
                Case(
                    "current_theme_prefs",
                    init={
                        THEME: bytes([th]),
                        SET: bytes([st]),
                        HINTS: bytes([hi]),
                        MUTE: bytes([mu]),
                        VIEW3D: bytes([v3]),
                    },
                )
            )

    # clock_sync_run (Classic only).
    if label == "Classic":
        for tz, rtc_ret, restart, sync_ret in product(
            (0, 127, 0xFE), (0, 1, 0x55), (0, 2, 0x85, 0x87), (0, 1)
        ):
            out.append(
                Case(
                    "clock_sync_run",
                    init={
                        TZ: bytes([tz]),
                        TZ_LAST: bytes([0xF5]),
                        RTC: bytes([0xAA]),
                        RESTART: bytes([restart]),
                    },
                    calls=[(rtc_ret, {}), (sync_ret, {})]
                    if tz == 127
                    else [(sync_ret, {})],
                )
            )

    # connection_preflight_run: all quiet/rc/clock_ready combinations.
    for quiet, rc, clk_ready in product((0, 1), (0, 1, 2, 3, 4), (0, 1)):
        out.append(
            Case(
                "connection_preflight_run",
                hl=0x5A00 | quiet,
                calls=[(0, {}), (0xA500 | rc, {}), (clk_ready, {}), (0, {})],
            )
        )

    # handle_opponent_disconnected_with: both local_turn branches.
    for turn in (0, 1):
        out.append(
            Case(
                "handle_opponent_disconnected_with",
                stack=b"\x34\x12",
                ret=0,
                init={CONFIRM: bytes([9]), TURN: bytes([turn])},
                calls=[(0, {})] * 12,
            )
        )

    # session_setup_run (all 3 targets, plus SpectraNext lobby sync/finish).
    setup_combos = [
        # (load_ok, online, cfg, view_rej, cpu, dirty)
        (1, 1, 0, 0, 0, 0),
        (0, 1, 3, 0, 0, 1),
        (1, 0, 0, 0, 0, 0),
        (1, 0, 0x80, 0, 0, 1),
        (1, 1, 4, 0, 0, 0),
        (1, 1, 5, 1, 0, 1),
        (1, 0, 0, 1, 0, 0),
        (0, 0, 0x80, 0, 0x4000, 0),
        (1, 1, 3, 0, 0x4000, 1),
        (0, 1, 4, 1, 0x4000, 0),
        (1, 0, 5, 0, 0x4000, 1),
    ]
    lobby_variants = (
        (
            (1, 1, 0x04, 0),  # wanted = 1 (match, code_on, row visible, host)
            (0, 1, 0x04, 0),  # link_match = 0 -> wanted = 0
            (1, 0, 0x04, 0),  # code_on = 0 -> wanted = 0
            (1, 1, 0x00, 0),  # row hidden -> wanted = 0
            (1, 1, 0x04, 1),  # role JOIN -> wanted = 0
        )
        if label == "SpectraNext"
        else ((0, 0, 0, 0),)
    )
    for idx, (load_ok, online, cfg, view_rej, cpu, dirty) in enumerate(setup_combos):
        lm, co, vis, role = lobby_variants[idx % len(lobby_variants)]
        upd_notice = (idx & 1) if label != "SpectraNext" else 0
        seq = [(load_ok, {})]
        if not load_ok:
            seq.append((1, {}))
        seq.extend(
            [
                (0, {}),  # spectrum_setup_open
                (0, {}),  # spectrum_board_reset
                (view_rej, {}),  # spectrum_setup_apply_initial_view
                (0, {}),  # spectrum_gui_animate_board_pieces
                (0, {}),  # status_show_phase
            ]
        )
        if label != "SpectraNext":
            seq.append((upd_notice, {}))  # spectrum_update_take_notice
        if cfg in (4, 5) or (not view_rej and (not online or not upd_notice)):
            seq.append((0, {}))
        seq.extend(
            [
                (0, {}),  # suppress_current_key
                (0, {}),
                (0, {}),  # poll 0 -> wait_frame
            ]
        )
        if label != "SpectraNext":
            seq.append((0, {}))  # spectrum_update_pulse
        if label == "SpectraNext":
            seq.append((0, {}))  # setup_lobby_sync
        seq.extend(
            [
                (ord("r"), {}),
                (2, {}),
                (0, {}),  # review key
                (ord("x"), {}),
                (0, {}),
                (0, {}),  # step -> 0
                (13, {}),
                (0, {}),
                (
                    1,
                    {
                        f"{VIEW}+15": cpu.to_bytes(2, "little"),
                        f"{VIEW}+33": bytes([dirty]),
                    },
                ),
            ]
        )
        if label == "SpectraNext":
            seq.append((0, {}))  # setup_lobby_finish
        init = {
            SET: bytes([2]),
            RESTART: bytes([0x05]),
            peer_name_addr(label): b"OLDNAME\x00\x00",
        }
        if label == "SpectraNext":
            init.update(
                {
                    "0x62a6": bytes([2]),
                    "0x5bd7": bytes([lm]),
                    "0x5bfb": bytes([co]),
                    f"{VIEW}+17": bytes([vis, 0]),
                    f"{VIEW}+0": bytes([role]),
                }
            )
        out.append(
            Case(
                "session_setup_run",
                stack=bytes([cfg, online]),
                init=init,
                calls=seq,
            )
        )

    return out


MUTANTS = {
    "Classic": (
        (r"call\s+_spectrum_net_apply_rtc_clock", "ld l,0"),
        (r"call\s+c,_spectrum_gui_draw_status", "nop"),
        (r"call\s+z,_preflight_clock_run", "nop"),
        (r"call\s+nz,_cursor_hide", "nop"),
        (r"ld\s+bc,9\s+ldir", "ld bc,4\n    ldir"),
        (r"ld\s+a,\(_netchesszx_audio_mute\)", "xor a"),
    ),
    "Next": (
        (r"call\s+c,_spectrum_gui_draw_status", "nop"),
        (r"call\s+z,_preflight_clock_run", "nop"),
        (r"call\s+nz,_cursor_hide", "nop"),
        (r"ld\s+bc,9\s+ldir", "ld bc,4\n    ldir"),
        (r"ld\s+a,\(_netchesszx_audio_mute\)", "xor a"),
    ),
    "SpectraNext": (
        (r"call\s+c,_spectrum_gui_draw_status", "nop"),
        (r"call\s+z,_spectrum_net_sync_time", "nop"),
        (r"call\s+nz,_cursor_hide", "nop"),
        (r"ld\s+a,\(_netchesszx_audio_mute\)", "xor a"),
    ),
}


if __name__ == "__main__":
    all_targets = list(calls.TARGETS) + list(calls.SPXN_TARGETS)
    calls.SPXN_TARGETS = ()
    for target in all_targets:
        label = target[0]
        calls.TARGETS = (target,)
        entries = ENTRIES[label]
        c_entries = (
            (*entries, "setup_lobby_wanted") if label == "SpectraNext" else entries
        )
        calls.check(
            f"app_cold_{label.lower()}",
            calls.SOURCE,
            entries,
            c_entries,
            "-DAPP_COLD_ASM=0",
            stubs=stubs,
            cases=cases,
            watch=watch,
            prepare_asm=prepare_asm,
            extra=EXTRA,
            defines=("-DATLAS_PGN_TEXT",),
            mutants=MUTANTS[label],
            batch=20,
        )
