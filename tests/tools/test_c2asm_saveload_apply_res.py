#!/usr/bin/env python3
"""Compare R2+R3 app.c functions (APP_SAVELOAD_ASM=1 vs 0) across targets.

Covers in one compile pass per target:
- about_restore_game
- fileui_open, fileui_load_open (exercising fileui_open_body)
- saveload_apply_snapshot
- game_start_state
- apply_takeback_snapshot
"""

from __future__ import annotations

from c2asm_calls import Case, Stub, check

STATE = "_netchesszx_session_state"
RESTART = "_setup_restart_requested"
CONFIRM = "_confirm_action"
LOCAL_TURN = "_local_turn"
CHECK_STATE = "_game_check_state"
TB_PLY = "_takeback_snapshot_ply"
TB_LOCAL = "_takeback_snapshot_local"
TB_CHECK = "_takeback_snapshot_check_state"
RECOVERY = "_recovery_state"
EDITOR = "_spectrum_editor_active"
NEXT3D = "_next3d_mode"
JPEND = "_spectrum_journal_pend"
JWARN = "_spectrum_journal_warning"
STATS = "_spectrum_game_stats"
UNDO = "_spectrum_stats_undo"
WORKSPACE = "_app_workspace"
LOCAL_COLOR = "_netchesszx_local_color"
TEST_META = "test_meta"

EXTRA = f"""
{STATE}: DEFS 25
_netchesszx_session_peer_ready_state: DEFB 0
_netchesszx_session_role: DEFB 0
_netchesszx_transport: DEFB 0
_netchesszx_host_color_ready: DEFB 0
_netchesszx_host_color: DEFB 0
{RESTART}: DEFB 0
{CONFIRM}: DEFB 0
{LOCAL_TURN}: DEFB 0
{CHECK_STATE}: DEFB 0
{TB_PLY}: DEFW 0
{TB_LOCAL}: DEFB 0
{TB_CHECK}: DEFB 0
{RECOVERY}: DEFB 0
{EDITOR}: DEFB 0
{NEXT3D}: DEFB 0
{JPEND}: DEFB 0
{JWARN}: DEFB 0
{STATS}: DEFS 28
{UNDO}: DEFS 5
{WORKSPACE}: DEFS 67
{LOCAL_COLOR}: DEFB 0
{TEST_META}: DEFS 11
_spectrum_app_overlay_load_error:
    DEFM "File read failed"
    DEFB 0
log_z:
    ld a,(hl)
    call log_a
    ld a,(hl)
    or a
    ret z
    inc hl
    jr log_z
"""

STUBS = (
    Stub("spectrum_render_about_off"),
    Stub("spectrum_gui_about_visible"),
    Stub("spectrum_gui_restore_board_area"),
    Stub("spectrum_gui_restore_game_center"),
    Stub("netchesszx_input_edit_render_overlay"),
    Stub("cursor_sync_hints_and_show"),
    Stub("suppress_current_key"),
    Stub("spectrum_help_close"),
    Stub("movement_hints_clear"),
    Stub("spectrum_gui_clear_cursor_coords"),
    Stub("spectrum_next_sprites_hide_all"),
    Stub("spectrum_board3d_suspend"),
    Stub("spectrum_gui_show_board_page", "L"),
    Stub("spectrum_fileui_open_render"),
    Stub("notify_error", body="    ld hl,(a_hl)\n    call log_z"),
    Stub("pending_takeback_clear"),
    Stub(
        "spectrum_board_snapshot_restore",
        body=(
            "    ld hl,(a_hl)\n    ld de,_app_workspace\n    or a\n"
            "    sbc hl,de\n    ld a,0\n    jr z,sbsr_ok\n    inc a\n"
            "sbsr_ok:\n    call log_a"
        ),
    ),
    Stub("spectrum_stj_info_clear"),
    Stub("spectrum_gui_set_board_view", "L"),
    Stub("spectrum_stj_info_arm"),
    Stub("spectrum_gui_reset_logs"),
    Stub("spectrum_journal_after_move", "LH"),
    Stub("spectrum_recovery_replay", "L"),
    Stub(
        "spectrum_gui_add_move",
        body=(
            "    ld hl,2\n    add hl,sp\n    ld e,(hl)\n    inc hl\n"
            "    ld d,(hl)\n    inc hl\n    ld a,(hl)\n    call log_a\n"
            "    inc hl\n    ld a,(hl)\n    call log_a\n"
            "    ex de,hl\n    call log_z"
        ),
    ),
    Stub("spectrum_gui_set_board_pieces_visible", "L"),
    Stub("spectrum_gui_redraw_board_squares"),
    Stub("spectrum_gui_prepare_move_row"),
    Stub("spectrum_app_game_timer_start"),
    Stub("local_turn_now"),
    Stub("turn_set_notice", "LH"),
    Stub("spectrum_app_game_timer_stop"),
    Stub("cursor_hide"),
    Stub("status_refresh_game"),
    Stub(
        "spectrum_app_game_timer_restore",
        body="    ld hl,(a_hl)\n    ld b,6\n    call log_block",
    ),
    Stub("recovery_checkpoint"),
    Stub("game_stats_refresh"),
    Stub("spectrum_gui_is_board_flipped"),
    Stub("spectrum_gui_hide_board_pieces"),
    Stub("spectrum_gui_are_board_pieces_visible"),
    Stub("spectrum_board_reset"),
    Stub("spectrum_journal_new_game"),
    Stub("spectrum_gui_reset_moves"),
    Stub("spectrum_gui_animate_board_pieces"),
    Stub("spectrum_gui_set_connected", "L"),
    Stub("status_show_phase", "L"),
    Stub("local_controls_reset", "L"),
    Stub("cursor_show"),
    Stub("pending_local_clear"),
    Stub(
        "spectrum_board_undo_restore",
        body=(
            "    ld hl,(a_hl)\n    ld de,_spectrum_stats_undo\n    or a\n"
            "    sbc hl,de\n    ld a,0\n    jr z,sbur_ok\n    inc a\n"
            "sbur_ok:\n    call log_a"
        ),
    ),
    Stub(
        "spectrum_gui_add_chat",
        body=(
            "    ld hl,2\n    add hl,sp\n    ld a,(hl)\n    call log_a\n"
            "    inc hl\n    ld e,(hl)\n    inc hl\n    ld d,(hl)\n"
            "    ex de,hl\n    call log_z"
        ),
    ),
    Stub("spectrum_gui_remove_last_move", "LH"),
    Stub("spectrum_journal_after_takeback"),
    Stub("takeback_clear"),
    Stub("spectrum_app_move_timer_reset"),
)

PTR_TEST_META = b"\x00"  # replaced dynamically in case stack via Case(hl=...)


def meta_bytes(ply: int, flags: int) -> bytes:
    return (
        ply.to_bytes(2, "little")
        + bytes([flags, 0, 0])
        + b"\x12\x34\x56\x78\x9a\xbc"
    )


def cases(label: str) -> list[Case]:
    out: list[Case] = []
    apply_ret = 1 if label == "Classic" else 0

    # 1. about_restore_game
    for about in (0, 1, 2, 3):
        for editor in (0, 1):
            for turn in (0, 1):
                calls = []
                if label != "Next":
                    calls.append((about, {}))
                out.append(
                    Case(
                        "about_restore_game",
                        init={RESTART: b"\x0d", EDITOR: bytes([editor]), LOCAL_TURN: bytes([turn])},
                        calls=calls,
                        ret=0,
                    )
                )

    # 2. fileui_open & fileui_load_open
    for fn in ("fileui_open", "fileui_load_open"):
        for ok in (0, 1):
            out.append(
                Case(
                    fn,
                    init={RESTART: b"\x05"},
                    calls=[
                        (0, {}),
                        (0, {}),
                        (0, {}),
                        *([(0, {})] if True else []),
                        (0, {}),
                        (ok, {}),
                    ],
                    ret=0,
                )
            )
            # Note on call order before fileui_open_render:
            # help_close, hints_clear, clear_coords, hide_board (always defined on all 3 targets), show_board_page, open_render
            # Wait: check exact order! The previous append already passed 6 calls -> keep 6!

    # Wait: let's add separate clean helper cases for saveload_apply_snapshot using TEST_META!
    # We pass test_meta address via EXTRA global pointer, or pass via init/stack?
    # Wait: c2asm_calls.Case(stack=...) cannot contain symbolic labels directly!
    # Instead, let's define a tiny C/ASM trampoline OR call _saveload_apply_snapshot?
    # Wait: look how c2asm_calls.Case works: stack is raw bytes!
    # So we add a 6-byte wrapper? NO! Look at EXTRA: we can use a fixed address `0x5F80` for meta?
    # Wait: earlier link_and_run complained only because DEFC wasn't a `:` symbol AND was referenced by C code (`_spectrum_stj_info_load`)!
    # Nothing in C code references a harness-only address `0x5F80`! So `init={"0x5f80": meta}` + `stack=b"\x80\x5f" + bytes([flipped])` works at a fixed address with zero symbol conflict!
    meta_addr = 0x5F80
    meta_lo_hi = meta_addr.to_bytes(2, "little")

    saveload_configs = [
        (0, 0x00, 0x01, 0, 0, 0, 0, 0) if label == "Classic" else (1, 0x00, 0x01, 0, 0, 0, 0, 0),
        (1, 0x10, 0x01, 1, 1, 0, 0, 1),
        (1, 0x00, 0x02, 0, 0, 1, 1, 0),
        (1, 0x10, 0x05, 0x0102, 1, 0, 1, 1),
        (1, 0x00, 0x07, 0x0103, 0, 1, 0, 0),
        (1, 0x10, 0x00, 2, 1, 0, 0, 1),
    ]
    for restore_ok, rx_mask, flags, ply, flipped, next3d, replay, turn in saveload_configs:
        c = [(0, {}), (0, {}), (restore_ok, {})]
        if restore_ok:
            if rx_mask & 0x10:
                c.append((0, {}))
            c.append((0, {}))
            if label == "Next" and next3d == 0:
                c.append((0, {}))
            c.append((0, {}))
            c.append((0, {}))
            if label == "SpectraNext":
                c.append((replay, {}))
                if replay == 0:
                    c.append((0, {}))
                c.append((0, {}))
            else:
                c.append((0, {}))
            c.append((0, {}))
            c.append((0, {}))
            if (flags & 1) and not (flags & 2):
                if (ply & 1) == 0:
                    c.append((0, {}))
                c.append((0, {}))
                c.append((turn, {}))
                c.append((0, {}))
            else:
                c.append((0, {}))
                c.append((0, {}))
                c.append((0, {}))
            c.append((0, {}))
            c.append((0, {}))
            c.append((0, {}))
        out.append(
            Case(
                "saveload_apply_snapshot",
                stack=meta_lo_hi + bytes([flipped]),
                init={
                    "0x5f80": meta_bytes(ply, flags),
                    STATE + "+10": bytes([rx_mask]),
                    NEXT3D: bytes([next3d]),
                    JPEND: b"\x01",
                    JWARN: b"\x01",
                    CONFIRM: b"\x09",
                    LOCAL_TURN: b"\x01",
                    RECOVERY: b"\x03",
                    CHECK_STATE: b"\x00",
                    STATS + "+19": b"\xaa\xaa",
                },
                calls=c,
                ret=apply_ret,
            )
        )

    # 4. game_start_state
    for local_color, flipped, active, over, visible, turn in (
        (0, 0, 0, 0, 1, 1),
        (0, 1, 1, 0, 1, 0),
        (1, 0, 0, 1, 1, 1),
        (1, 1, 0, 0, 0, 0),
    ):
        local_black = 1 if local_color != 0 else 0
        c = [(flipped, {})]
        if flipped != local_black:
            c.append((0, {}))
        c.append((0, {}))
        c.append((visible, {}))
        c.append((0, {}))
        c.append((0, {}))
        c.append((0, {}))
        c.append((0, {}))
        c.append((0, {}))
        if active or over or not visible:
            c.append((0, {}))
        c.append((0, {}))
        c.append((0, {}))
        c.append((0, {}))
        c.append((turn, {}))
        c.append((0, {}))
        c.append((0, {}))
        out.append(
            Case(
                "game_start_state",
                init={
                    LOCAL_COLOR: bytes([local_color]),
                    STATE: b"\x34\x12",
                    STATE + "+9": b"\x01\x00" + bytes([active, over, 1]),
                    CHECK_STATE: b"\x01",
                    RECOVERY: b"\x05",
                },
                calls=c,
                ret=0,
            )
        )

    # 5. apply_takeback_snapshot
    out.append(
        Case(
            "apply_takeback_snapshot",
            init={TB_PLY: b"\x00\x00"},
            calls=[],
            ret=apply_ret,
        )
    )
    for ply, undo_ok, local_color, tb_local, tb_check, turn in (
        *(((1, 0, 0, 1, 0, 1),) if label == "Classic" else ()),
        (1, 1, 0, 1, 1, 1),
        (0x0100, 1, 1, 0, 2, 0),
        (2, 1, 0, 0, 0, 1),
    ):
        c = [(0, {}), (0, {}), (undo_ok, {})]
        if undo_ok:
            c += [
                (0, {}),
                (0, {}),
                (0, {}),
                (0, {}),
                (0, {}),
                (0, {}),
                (turn, {}),
                (0, {}),
                (0, {}),
                (0, {}),
            ]
        out.append(
            Case(
                "apply_takeback_snapshot",
                init={
                    TB_PLY: ply.to_bytes(2, "little"),
                    TB_LOCAL: bytes([tb_local]),
                    TB_CHECK: bytes([tb_check]),
                    LOCAL_COLOR: bytes([local_color]),
                    CHECK_STATE: b"\x00",
                    STATE: b"\x00\x00",
                    STATE + "+12": b"\x01",
                },
                calls=c,
                ret=apply_ret,
            )
        )
    return out


MUTANTS = (
    (r"(cp\s+2\s+)jr\s+c,", r"\1jr nc,"),
    (r"(ld\s+hl,_setup_restart_requested\s+)res\s+3,\(hl\)", r"\1set 3,(hl)"),
    (r"(ld\s+hl,_setup_restart_requested\s+)set\s+3,\(hl\)", r"\1res 3,(hl)"),
    (r"(and\s+4\s+rrca\s+)rrca", r"\1nop"),
    (r"(ld\s+de,)5(\s+add\s+hl,de\s+call\s+_spectrum_app_game_timer_restore)", r"\g<1>4\2"),
    (r"(_session_fact_restore_rx\s+)jr\s+z,sas_view", r"\1jr nz,sas_view"),
    (r"(cp\s+l\s+)call\s+nz,_spectrum_gui_hide_board_pieces", r"\1call z,_spectrum_gui_hide_board_pieces"),
    (r"(ld\s+a,0xd7\s+)jr\s+z,ats_side", r"\1jr nz,ats_side"),
    (r"(ld\s+a,\(_game_check_state\)\s+dec\s+a\s+)jr\s+nz,ats_notice", r"\1jr z,ats_notice"),
)


def main() -> None:
    check(
        "saveload_apply",
        "src/spectrum/app/app.c",
        (
            "about_restore_game",
            "fileui_open",
            "saveload_apply_snapshot",
            "game_start_state",
            "apply_takeback_snapshot",
            "app_submit_game_active",
            "app_submit_game_ply",
            "session_app_facts",
            "session_app_commits",
        ),
        (
            "about_restore_game",
            "fileui_open_body",
            "fileui_open",
            "fileui_load_open",
            "saveload_apply_snapshot",
            "game_start_state",
            "apply_takeback_snapshot",
        ),
        "-DAPP_SAVELOAD_ASM=0",
        stubs=lambda label: STUBS,
        watch=lambda label: [
            (STATE, 15),
            (RESTART, 1),
            (CONFIRM, 1),
            (LOCAL_TURN, 1),
            (CHECK_STATE, 1),
            (RECOVERY, 1),
            (JPEND, 1),
            (JWARN, 1),
            (STATS + "+19", 2),
        ],
        cases=cases,
        mutants=MUTANTS,
        extra=EXTRA,
        defines=("-DATLAS_PGN_TEXT",),
        batch=15,
    )


if __name__ == "__main__":
    main()
