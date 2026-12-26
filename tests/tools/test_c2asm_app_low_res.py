#!/usr/bin/env python3
"""Compare Block B1+B2 app.c & transitions.inc functions (APP_LOW_ASM=1 vs 0).

Covers in one compile pass per target (Classic, Next, SpectraNext):
- movement_hints_clear
- movement_hints_show
- fileui_erase_selected
- game_stats_render
- game_stats_refresh
- help_open
- about_open
- local_turn_now
- recovery_checkpoint
- local_save_game
- restore_decode_session (with restore_host_color_ok in C)
- local_load_game
- apply_pending_local_move
- cursor_select_or_move
- menu_note
- menu_disconnect
- menu_reset
- menu_hints
- game_start_local
- session_busy
- session_game_over_idle
- parse_u16
"""

from __future__ import annotations

from c2asm_calls import Case, Stub, check

STATE = "_netchesszx_session_state"
ROLE = "_netchesszx_session_role"
HOST_COLOR = "_netchesszx_host_color"
MOVEMENT_HINTS = "_netchesszx_movement_hints"
HINTED_ROWS = "_netchesszx_hinted_rows"
HINTS_ROW = "_hints_selected_row"
HINTS_COL = "_hints_selected_col"
LOCAL_TURN = "_local_turn"
RESTART = "_setup_restart_requested"
RECOVERY = "_recovery_state"
TB_LOCAL = "_takeback_snapshot_local"
CONFIRM = "_confirm_action"
UNDO = "_spectrum_stats_undo"
STJ_INFO = "_spectrum_stj_info_load"
WORKSPACE = "_app_workspace"
DECODE_META = "decode_meta"
SAN_TEXT = "san_text"
PARSE_VAL = "parse_val"

EXTRA = f"""
{STATE}: DEFS 25
_netchesszx_session_peer_ready_state: DEFB 0
{ROLE}: DEFB 0
_netchesszx_transport: DEFB 0
_netchesszx_host_color_ready: DEFB 0
_netchesszx_local_color: DEFB 0
{HOST_COLOR}: DEFB 0
{MOVEMENT_HINTS}: DEFB 0
{HINTED_ROWS}: DEFS 8
{HINTS_ROW}: DEFB 0
{HINTS_COL}: DEFB 0
{LOCAL_TURN}: DEFB 0
{RESTART}: DEFB 0
{RECOVERY}: DEFB 0
{TB_LOCAL}: DEFB 0
{CONFIRM}: DEFB 0
{UNDO}: DEFS 5
{STJ_INFO}: DEFS 33
{WORKSPACE}: DEFS 67
{DECODE_META}: DEFS 11
{PARSE_VAL}: DEFW 0
{SAN_TEXT}:
    DEFM "Nf3+"
    DEFB 0
_msg_restore_rq:
    DEFM "RESTORE RQ"
    DEFB 0
_spectrum_app_overlay_load_error:
    DEFM "Overlay load error"
    DEFB 0
log_z:
    ld a,(hl)
    call log_a
    ld a,(hl)
    or a
    ret z
    inc hl
    jr log_z
log_eq_ws:
    ld de,{WORKSPACE}
    or a
    sbc hl,de
    ld a,0
    jr z,lew_zero
    inc a
lew_zero:
    jp log_a
log_hl_block:
    ld a,(hl)
    inc hl
    ld h,(hl)
    ld l,a
    ld b,11
    jp log_block
"""

STUBS = (
    Stub("spectrum_board_clear_legal_hints"),
    Stub("spectrum_board_show_legal_hints", stack=2),
    Stub("saveload_flags"),
    Stub(
        "spectrum_recovery_capture",
        callee=3,
        body=(
            "    ld hl,2\n    add hl,sp\n    ld a,(hl)\n    call log_a\n"
            "    inc hl\n    ld e,(hl)\n    inc hl\n    ld d,(hl)\n"
            "    ld a,d\n    or e\n    jr z,src_zero\n"
            "    ld a,1\n    call log_a\n    ex de,hl\n    call log_eq_ws\n"
            "    jr src_done\nsrc_zero:\n    call log_a\nsrc_done:"
        ),
    ),
    Stub(
        "spectrum_saveload_overwrite",
        callee=4,
        body=(
            "    ld hl,2\n    add hl,sp\n    ld e,(hl)\n    inc hl\n    ld d,(hl)\n"
            "    inc hl\n    push hl\n    ex de,hl\n    call log_z\n    pop hl\n"
            "    ld e,(hl)\n    inc hl\n    ld d,(hl)\n    ex de,hl\n    call log_eq_ws"
        ),
    ),
    Stub(
        "spectrum_saveload_write",
        callee=4,
        body=(
            "    ld hl,2\n    add hl,sp\n    ld e,(hl)\n    inc hl\n    ld d,(hl)\n"
            "    inc hl\n    push hl\n    ex de,hl\n    call log_z\n    pop hl\n"
            "    ld e,(hl)\n    inc hl\n    ld d,(hl)\n    ex de,hl\n    call log_eq_ws"
        ),
    ),
    Stub("spectrum_gui_notify_msg", "LH"),
    Stub(
        "spectrum_restore_decode_ctx",
        body=(
            "    ld hl,2\n    add hl,sp\n    ld e,(hl)\n    inc hl\n    ld d,(hl)\n"
            "    inc hl\n    push hl\n    ex de,hl\n    call log_eq_ws\n    pop hl\n"
            "    ld e,(hl)\n    inc hl\n    ld d,(hl)\n    inc hl\n    push de\n"
            "    ld e,(hl)\n    inc hl\n    ld d,(hl)\n    ex de,hl\n    call log_eq_ws\n"
            "    pop de\n    ld hl,decode_meta\n    ld bc,11\n    ldir"
        ),
    ),
    Stub("spectrum_recovery_read", body="    ld hl,(a_hl)\n    call log_eq_ws"),
    Stub(
        "spectrum_saveload_read",
        callee=4,
        body=(
            "    ld hl,2\n    add hl,sp\n    ld e,(hl)\n    inc hl\n    ld d,(hl)\n"
            "    inc hl\n    push hl\n    ex de,hl\n    call log_z\n    pop hl\n"
            "    ld e,(hl)\n    inc hl\n    ld d,(hl)\n    ex de,hl\n    call log_eq_ws"
        ),
    ),
    Stub(
        "computer_apply_loaded",
        body="    ld hl,(a_hl)\n    ld b,11\n    call log_block",
    ),
    Stub(
        "spectrum_restore_build_b64",
        body=(
            "    ld hl,2\n    add hl,sp\n    ld e,(hl)\n    inc hl\n    ld d,(hl)\n"
            "    inc hl\n    push hl\n    ex de,hl\n    call log_eq_ws\n    pop hl\n"
            "    push hl\n    call log_hl_block\n    pop hl\n"
            "    inc hl\n    inc hl\n    ld e,(hl)\n    inc hl\n    ld d,(hl)\n"
            "    ex de,hl\n    call log_eq_ws"
        ),
    ),
    Stub("session_tcp_send", body="    ld hl,(a_hl)\n    call log_z"),
    Stub("spectrum_saveload_result"),
    Stub(
        "move_san_prepare",
        body=(
            "    ld hl,2\n    add hl,sp\n    ld e,(hl)\n    inc hl\n    ld d,(hl)\n"
            "    inc hl\n    push hl\n    ex de,hl\n    call log_z\n    pop hl\n"
            "    ld e,(hl)\n    inc hl\n    ld d,(hl)\n"
            "    ld hl,san_text\n    ld bc,5\n    ldir"
        ),
    ),
    Stub(
        "move_display_text",
        body=(
            "    ld hl,2\n    add hl,sp\n    ld e,(hl)\n    inc hl\n    ld d,(hl)\n"
            "    inc hl\n    push hl\n    ex de,hl\n    call log_z\n    pop hl\n"
            "    ld e,(hl)\n    inc hl\n    ld d,(hl)\n    ld a,d\n    or e\n"
            "    jr z,mdt_zero\n    ld a,1\n    call log_a\n"
            "    ex de,hl\n    call log_z\n    jr mdt_done\nmdt_zero:\n"
            "    call log_a\nmdt_done:"
        ),
    ),
    Stub(
        "spectrum_board_apply_trusted_move_with_undo",
        body=(
            "    ld hl,2\n    add hl,sp\n    ld e,(hl)\n    inc hl\n    ld d,(hl)\n"
            "    inc hl\n    push hl\n    ex de,hl\n    call log_z\n    pop hl\n"
            "    ld e,(hl)\n    inc hl\n    ld d,(hl)\n    ld hl,_spectrum_stats_undo\n"
            "    or a\n    sbc hl,de\n    ld a,0\n    jr z,sbau_eq\n    inc a\n"
            "sbau_eq:\n    call log_a"
        ),
    ),
    Stub("pending_local_clear"),
    Stub("notify_local_move_rejected"),
    Stub("cursor_show"),
    Stub("takeback_snapshot_save", "LH"),
    Stub(
        "finish_applied_move",
        body=(
            "    ld hl,2\n    add hl,sp\n    ld e,(hl)\n    inc hl\n    ld d,(hl)\n"
            "    ex de,hl\n    call log_z\n    ld hl,4\n    add hl,sp\n"
            "    ld e,(hl)\n    inc hl\n    ld d,(hl)\n    ex de,hl\n    call log_z\n"
            "    ld hl,8\n    add hl,sp\n    ld a,(hl)\n    call log_a\n"
            "    ld hl,11\n    add hl,sp\n    ld a,(hl)\n    call log_a\n"
            "    ld hl,6\n    add hl,sp\n    ld c,(hl)\n    inc hl\n    ld b,(hl)\n"
            "    inc hl\n    inc hl\n    ld e,(hl)\n    inc hl\n    ld d,(hl)\n"
            "    ld h,d\n    ld l,e\n    or a\n    sbc hl,bc\n    ld a,0\n"
            "    jr z,fam_eq_san\n    inc a\nfam_eq_san:\n    call log_a\n"
            "    ex de,hl\n    call log_z"
        ),
    ),
    Stub("notify_wait_opponent_ack"),
    Stub("netchesszx_session_send_start_game"),
    Stub("suppress_key_until_release", "L"),
    Stub("spectrum_ux_board_activate"),
    Stub("spectrum_fileui_selected_name"),
    Stub("spectrum_saveload_erase", body="    ld hl,(a_hl)\n    call log_z"),
    Stub("spectrum_fileui_erase_completed"),
    Stub("spectrum_fileui_rerender"),
    Stub("spectrum_render_game_stats"),
    Stub("spectrum_gui_show_board_page", "L"),
    Stub("about_restore_game"),
    Stub("notify_error", body="    ld hl,(a_hl)\n    call log_z"),
    Stub("spectrum_gui_about_visible"),
    Stub("spectrum_help_open", "L"),
    Stub("suppress_current_key"),
    Stub("spectrum_gui_restore_side_panels"),
    Stub("spectrum_help_close"),
    Stub("spectrum_gui_clear_cursor_coords"),
    Stub("spectrum_next_sprites_hide_all"),
    Stub("spectrum_board3d_suspend"),
    Stub("spectrum_gui_show_about"),
    Stub("cursor_hide"),
    Stub("netchesszx_input_edit_begin_overlay", "L"),
    Stub("session_confirm_prompt", "LH"),
    Stub("cursor_sync_hints_and_show"),
    Stub(
        "netchess_mqtt_session_parse_u16_token",
        callee=4,
        body=(
            "    ld hl,2\n    add hl,sp\n    ld e,(hl)\n    inc hl\n    ld d,(hl)\n"
            "    inc hl\n    push hl\n    ld a,d\n    or e\n    jr z,put_p_null\n"
            "    ld a,1\n    call log_a\n    ex de,hl\n    call log_z\n    jr put_out\n"
            "put_p_null:\n    call log_a\nput_out:\n    pop hl\n"
            "    ld e,(hl)\n    inc hl\n    ld d,(hl)\n    ld a,d\n    or e\n"
            "    jr z,put_out_null\n    ld a,1\n    call log_a\n"
            "    ld hl,parse_val\n    ldi\n    ldi\n    jr put_done\n"
            "put_out_null:\n    call log_a\nput_done:"
        ),
    ),
)

META_ADDR = 0x5F80
NAME_ADDR = 0x5F90
NOTA_ADDR = 0x5FA0
MD_RET_ADDR = 0x5FB0


def meta_bytes(ply: int, flags: int, host_color: int) -> bytes:
    return (
        ply.to_bytes(2, "little")
        + bytes([flags, host_color, 0])
        + b"\x11\x22\x33\x44\x55\x66"
    )


def cases(label: str) -> list[Case]:
    out: list[Case] = []

    # 1. movement_hints_clear: all zeros vs each byte position nonzero.
    out.append(
        Case(
            "movement_hints_clear",
            init={HINTED_ROWS: b"\x00" * 8, HINTS_ROW: b"\x02", HINTS_COL: b"\x03"},
            calls=[],
            ret=0,
        )
    )
    for pos in (0, 3, 7):
        rows = bytearray(8)
        rows[pos] = 0x80 if pos == 7 else 0x01
        out.append(
            Case(
                "movement_hints_clear",
                init={HINTED_ROWS: bytes(rows), HINTS_ROW: b"\x04", HINTS_COL: b"\x05"},
                calls=[(0, {})],
                ret=0,
            )
        )

    # 2. movement_hints_show: disabled hints, !local_turn, pending_ply!=0, same row/col, diff row, diff col.
    for mh, lt, pply, sr, sc, rq_r, rq_c in (
        (0, 1, 0, 1, 2, 3, 4),
        (1, 0, 0, 1, 2, 3, 4),
        (1, 1, 1, 1, 2, 3, 4),
        (1, 1, 0x0100, 1, 2, 3, 4),
        (1, 1, 0, 3, 4, 3, 4),
        (1, 1, 0, 3, 4, 3, 5),
        (1, 1, 0, 3, 4, 2, 4),
    ):
        calls = (
            [(0, {})]
            if mh and lt and pply == 0 and (sr != rq_r or sc != rq_c)
            else []
        )
        out.append(
            Case(
                "movement_hints_show",
                hl=(rq_c << 8) | rq_r,
                init={
                    MOVEMENT_HINTS: bytes([mh]),
                    LOCAL_TURN: bytes([lt]),
                    STATE: b"\x00\x00" + pply.to_bytes(2, "little"),
                    HINTS_ROW: bytes([sr]),
                    HINTS_COL: bytes([sc]),
                },
                calls=calls,
                ret=0,
            )
        )

    # 3. recovery_checkpoint: computer ply=0, computer ply!=0, net cap ok, net cap fail with warn=0 / warn=1.
    for restart, gply, flags_ret, cap_ret, rec_state in (
        (4, 0, 0x05, 1, 0),
        (4, 7, 0x01, 1, 0),
        (0, 1, 0x03, 1, 0),
        (0, 1, 0x01, 0, 0),
        (0, 1, 0x01, 0, 2),
        (0, 1, 0x01, 0, 1),
    ):
        calls = []
        if restart:
            if gply == 0:
                calls = [(flags_ret, {}), (cap_ret, {})]
        else:
            calls = [(flags_ret, {}), (cap_ret, {})]
        out.append(
            Case(
                "recovery_checkpoint",
                init={
                    RESTART: bytes([restart]),
                    STATE: gply.to_bytes(2, "little"),
                    RECOVERY: bytes([rec_state]),
                },
                calls=calls,
                ret=0,
            )
        )

    # 4. local_save_game: free slot vs overwrite, capture fail, io fail, ok.
    for slot_name, cap_ret, io_ret in (
        (b"G1\x00", 0, 0),
        (b"G1\x00", 1, 0),
        (b"G1\x00", 1, 1),
        (b"SAVED123\x00", 1, 0),
        (b"SAVED123\x00", 1, 1),
    ):
        calls = [(0x07, {}), (cap_ret, {})]
        if cap_ret:
            calls += [(io_ret, {}), (0, {})]
        else:
            calls += [(0, {})]
        out.append(
            Case(
                "local_save_game",
                hl=NAME_ADDR,
                init={hex(NAME_ADDR): slot_name},
                calls=calls,
                ret=1,
            )
        )

    # 5. restore_decode_session: decode 0, decode 1 with computer/net matching and mismatching host color.
    for dec_ret, restart, meta_hc, host_c in (
        (0, 0, 1, 1),
        (0, 4, 0, 1),
        (1, 4, 0, 1),
        (1, 0, 1, 1),
        (1, 0, 0, 1),
    ):
        out.append(
            Case(
                "restore_decode_session",
                hl=META_ADDR,
                init={
                    RESTART: bytes([restart]),
                    HOST_COLOR: bytes([host_c]),
                    DECODE_META: meta_bytes(12, 1, meta_hc),
                    hex(META_ADDR): b"\xaa" * 11,
                },
                calls=[(dec_ret, {})],
                ret=1,
            )
        )

    # 6. local_load_game: blocked variants, name==0/!=0, read fail (err==5 / err!=5),
    # decode fail (err==5 / err!=5), computer active, build_b64 fail, tcp send ok/fail.
    for block_off, block_val in ((2, 1), (4, 0x10), (9, 1), (10, 0x80), (10, 0x40), (10, 0x10), (13, 1), (14, 1)):
        st = bytearray(25)
        st[block_off] = block_val
        out.append(
            Case(
                "local_load_game",
                hl=NAME_ADDR,
                init={hex(NAME_ADDR): b"FILE0001\x00", STATE: bytes(st)},
                calls=[(0, {})],
                ret=0,
            )
        )

    load_scenarios = [
        # (use_file, read_ok, dec_ok, err_res, restart, meta_hc, host_c, b64_ok, tcp_ok)
        (0, 0, 0, 0, 0, 0, 0, 0, 0),
        (0, 0, 0, 5, 0, 0, 0, 0, 0),
        (1, 0, 0, 5, 0, 0, 0, 0, 0),
        (1, 1, 0, 1, 0, 0, 0, 0, 0),
        (1, 1, 1, 5, 0, 0, 1, 0, 0),  # host color mismatch -> ERR_NEWER checked!
        (1, 1, 1, 5, 4, 0, 1, 0, 0),  # computer active -> computer_apply_loaded
        (0, 1, 1, 0, 4, 1, 0, 0, 0),  # computer resume
        (1, 1, 1, 5, 0, 1, 1, 0, 0),  # build_b64 fail -> plain 0x011e (no err_newer)
        (1, 1, 1, 0, 0, 0, 0, 1, 0),  # tcp fail -> clear rx_mask 0
        (1, 1, 1, 0, 0, 1, 1, 1, 1),  # tcp ok -> wait approval
    ]
    for use_file, read_ok, dec_ok, err_res, restart, meta_hc, host_c, b64_ok, tcp_ok in load_scenarios:
        st = bytearray(25)
        st[10] = 0x20  # unblocked rx bit outside 0xd0
        calls = [(read_ok, {})]
        if read_ok:
            calls.append((dec_ok, {}))
            if dec_ok and (restart or meta_hc == host_c):
                if restart:
                    calls.append((0, {}))
                else:
                    calls.append((b64_ok, {}))
                    if b64_ok:
                        calls.append((tcp_ok, {}))
                        if tcp_ok:
                            calls.append((0, {}))
                    else:
                        calls.append((0, {}))
            else:
                calls += [(err_res, {}), (0, {})]
        else:
            calls += [(err_res, {}), (0, {})]
        out.append(
            Case(
                "local_load_game",
                hl=NAME_ADDR if use_file else 0,
                init={
                    hex(NAME_ADDR): b"SLOT1234\x00",
                    STATE: bytes(st),
                    RESTART: bytes([restart]),
                    HOST_COLOR: bytes([host_c]),
                    STJ_INFO + "+32": b"\x01",
                    DECODE_META: meta_bytes(23, 3, meta_hc),
                },
                calls=calls,
                ret=0,
            )
        )

    # 7. apply_pending_local_move: pply==0, reject, san ok/fallback (nota=0/str, net/computer, turn=0/1).
    out.append(
        Case(
            "apply_pending_local_move",
            stack=b"\x00\x00",
            init={STATE: b"\x00\x00\x00\x00"},
            calls=[],
            ret=0,
        )
    )
    for pply, san_ok, nota, apply_ok, restart, lturn in (
        (1, 0, b"e4\x00", 0, 0, 1),
        (25, 1, b"", 1, 0, 1),
        (65535, 0, b"", 1, 4, 0),
        (10, 0, b"Nf3\x00", 1, 4, 1),
    ):
        st = bytearray(25)
        st[2:4] = pply.to_bytes(2, "little")
        st[16:21] = b"g1f3\x00"
        calls = [(san_ok, {})]
        if not san_ok:
            calls.append((MD_RET_ADDR, {}))
        calls.append((apply_ok, {}))
        if apply_ok:
            calls += [(0, {}), (0, {})]
        else:
            calls += [(0, {}), (0, {}), (0, {})]
        out.append(
            Case(
                "apply_pending_local_move",
                stack=(NOTA_ADDR if nota else 0).to_bytes(2, "little"),
                init={
                    STATE: bytes(st),
                    RESTART: bytes([restart]),
                    LOCAL_TURN: bytes([lturn]),
                    TB_LOCAL: b"\x00",
                    hex(NOTA_ADDR): nota or b"\x00",
                    hex(MD_RET_ADDR): b"disp\x00",
                },
                calls=calls,
                ret=0,
            )
        )

    # 8. cursor_select_or_move: inactive (game_start_local returns 0/1), control busy/cancel,
    # !local_turn, pending_ply!=0, activate (0/1).
    for active, ctl, lturn, pply, gsl_role, gsl_send, act_ret in (
        (0, 0, 1, 0, 1, 0, 0),
        (0, 0, 1, 0, 0, 0, 0),
        (0, 0, 1, 0, 0, 1, 0),
        (1, 2, 1, 0, 0, 0, 0),
        (1, 0x82, 0, 0, 0, 0, 0),
        (1, 0, 1, 1, 0, 0, 0),
        (1, 0, 1, 0, 0, 0, 0),
        (1, 0, 1, 0, 0, 0, 1),
    ):
        st = bytearray(25)
        st[11] = active
        st[14] = ctl
        st[2:4] = pply.to_bytes(2, "little")
        calls = []
        if not active:
            if gsl_role:
                calls.append((0, {}))
            else:
                calls += [(0, {}), (gsl_send, {})]
                if not gsl_send:
                    calls.append((0, {}))
                else:
                    calls += [(0, {}), (0, {})]
        elif ctl and not (ctl & 0x80):
            calls.append((0, {}))
        elif not lturn:
            calls.append((0, {}))
        elif pply:
            calls.append((0, {}))
        else:
            calls.append((act_ret, {}))
        out.append(
            Case(
                "cursor_select_or_move",
                hl=0x0D,
                init={STATE: bytes(st), ROLE: bytes([gsl_role]), LOCAL_TURN: bytes([lturn])},
                calls=calls,
                ret=1,
            )
        )

    # 9. game_start_local directly: active, not host, start_pending, send fail, send ok.
    for active, role, sp, send_ok in (
        (1, 0, 0, 0),
        (0, 1, 0, 0),
        (0, 0, 1, 0),
        (0, 0, 0, 0),
        (0, 0, 0, 1),
    ):
        st = bytearray(25)
        st[11] = active
        st[12] = 1
        st[13] = sp
        calls = []
        if not active:
            if role:
                calls.append((0, {}))
            elif sp:
                calls.append((0, {}))
            else:
                calls += [(0, {}), (send_ok, {})]
                if not send_ok:
                    calls.append((0, {}))
                else:
                    calls += [(0, {}), (0, {})]
        out.append(
            Case(
                "game_start_local",
                stack=b"\x20",
                init={STATE: bytes(st), ROLE: bytes([role])},
                calls=calls,
                ret=1,
            )
        )

    # 10. fileui_erase_selected: erase fail, rerender fail (cleaned 0/1), cleaned=0/1.
    for erase_ok, cleaned, rerender_ok in (
        (0, 0, 0),
        (1, 0, 0),
        (1, 1, 0),
        (1, 0, 1),
        (1, 1, 1),
    ):
        calls = [(NAME_ADDR, {}), (erase_ok, {})]
        if erase_ok:
            calls += [(cleaned, {}), (rerender_ok, {})]
        out.append(
            Case(
                "fileui_erase_selected",
                init={hex(NAME_ADDR): b"SAVED9\x00"},
                calls=calls,
                ret=1,
            )
        )

    # 11. game_stats_render & game_stats_refresh
    for rendered, confirm in ((1, 4), (0, 4), (0, 1), (0, 0)):
        calls = [(rendered, {}), (0, {})]
        if not rendered:
            calls += [(0, {}), (0, {})]
        out.append(
            Case(
                "game_stats_render",
                init={CONFIRM: bytes([confirm])},
                calls=calls,
                ret=0,
            )
        )
    for visible in (0, 2, 3, 4):
        calls = [(visible, {})]
        if visible == 3:
            calls += [(1, {}), (0, {})]
        out.append(Case("game_stats_refresh", calls=calls, ret=0))

    # 12. help_open & about_open
    for open_ok in (0, 1):
        calls = [(open_ok, {}), (0, {})]
        if not open_ok:
            calls.append((0, {}))
        out.append(Case("help_open", calls=calls, ret=0))
    for show_ok in (0, 1):
        calls = [(0, {})]  # spectrum_help_close
        if True:
            # HINTED_ROWS all zero -> no spectrum_board_clear_legal_hints
            pass
        calls.append((0, {}))  # spectrum_gui_clear_cursor_coords
        if label in ("Classic", "SpectraNext"):
            calls.append((0, {}))  # spectrum_board3d_suspend
        calls.append((show_ok, {}))  # spectrum_gui_show_about
        if show_ok:
            calls.append((0, {}))  # suppress_current_key
        else:
            calls += [(0, {}), (0, {})]  # about_restore_game, notify_error
        out.append(
            Case(
                "about_open",
                init={HINTED_ROWS: b"\x00" * 8},
                calls=calls,
                ret=0,
            )
        )

    # 13. local_turn_now: color (0, 1, 2) x ply (0, 1, 2, 3).
    for lcolor in (0, 1, 2):
        for ply in (0, 1, 2, 3):
            out.append(
                Case(
                    "local_turn_now",
                    init={
                        "_netchesszx_local_color": bytes([lcolor]),
                        STATE: ply.to_bytes(2, "little"),
                    },
                    ret=1,
                )
            )

    # 14. menu_note: pending_local_ply zero vs high/low/equal-bytes nonzero.
    for pply in (0, 1, 0x0200, 0x0101):
        calls = [(0, {})] if pply else [(0, {}), (0, {})]
        out.append(
            Case(
                "menu_note",
                init={STATE: b"\x00\x00" + pply.to_bytes(2, "little")},
                calls=calls,
                ret=0,
            )
        )

    # 15. menu_disconnect: computer off/on.
    for restart in (0, 4):
        out.append(
            Case(
                "menu_disconnect",
                init={RESTART: bytes([restart]), CONFIRM: b"\x00"},
                calls=[(0, {}), (0, {})],
                ret=0,
            )
        )

    # 16. menu_reset: inactive, busy, idle.
    for active, ctl in ((0, 0), (1, 1), (1, 0)):
        st = bytearray(25)
        st[11] = active
        st[14] = ctl
        calls = [(0, {})] if (not active or ctl) else [(0, {}), (0, {})]
        out.append(
            Case(
                "menu_reset",
                init={STATE: bytes(st), CONFIRM: b"\x00"},
                calls=calls,
                ret=0,
            )
        )

    # 17. menu_hints: off->on (with hinted rows untouched) and on->off (with hinted rows cleared).
    for mh, hinted in ((0, b"\x01" + b"\x00" * 7), (1, b"\x00" * 8), (1, b"\x04" + b"\x00" * 7)):
        calls = []
        if mh == 1 and any(hinted):
            calls.append((0, {}))  # spectrum_board_clear_legal_hints
        calls += [(0, {}), (0, {})]  # cursor_sync_hints_and_show, spectrum_gui_notify_msg
        out.append(
            Case(
                "menu_hints",
                init={MOVEMENT_HINTS: bytes([mh]), HINTED_ROWS: hinted},
                calls=calls,
                ret=0,
            )
        )

    # 18. session_busy: all zero + each field's low/high byte + resign_pending.
    for pply, tply, resign, ctl, conf in (
        (0, 0, 0, 0, 0),
        (1, 0, 0, 0, 0),
        (0x0100, 0, 0, 0, 0),
        (0, 1, 0, 0, 0),
        (0, 0x0200, 0, 0, 0),
        (0, 0, 1, 0, 0),
        (0, 0, 0, 1, 0),
        (0, 0, 0, 0x80, 0),
        (0, 0, 0, 0, 4),
    ):
        st = bytearray(25)
        st[2:4] = pply.to_bytes(2, "little")
        st[4:6] = tply.to_bytes(2, "little")
        st[9] = resign
        st[14] = ctl
        out.append(
            Case(
                "session_busy",
                init={STATE: bytes(st), CONFIRM: bytes([conf])},
                ret=1,
            )
        )

    # 19. session_game_over_idle: host (0) vs guest (1, 2).
    for role in (0, 1, 2):
        out.append(
            Case(
                "session_game_over_idle",
                init={ROLE: bytes([role]), CONFIRM: b"\x00"},
                calls=[(0, {})],
                ret=0,
            )
        )

    # 20. parse_u16: null text, fail parse, ok zero, ok 0x8100 pointer (low byte 0!), ok max.
    for text_ptr, text_bytes, tok_ret, tok_val in (
        (0, b"\x00", 0, 0x1234),
        (NAME_ADDR, b"abc\x00", 0, 0x1234),
        (NAME_ADDR, b"0\x00", NAME_ADDR + 1, 0),
        (NAME_ADDR, b"1337\x00", 0x8100, 1337),
        (NAME_ADDR, b"65535\x00", 0x0042, 65535),
    ):
        out.append(
            Case(
                "parse_u16",
                stack=text_ptr.to_bytes(2, "little"),
                init={
                    hex(NAME_ADDR): text_bytes,
                    PARSE_VAL: tok_val.to_bytes(2, "little"),
                },
                calls=[(tok_ret, {})],
                ret=2,
            )
        )
    return out


MUTANTS = (
    (r"(djnz\s+mhc_scan\s+)call\s+nz,_spectrum_board_clear_legal_hints", r"\1call z,_spectrum_board_clear_legal_hints"),
    (r"(cp\s+d\s+)ret\s+z", r"\1ret nz"),
    (r"(_recovery_state\s+bit\s+1,\(hl\)\s+)ret\s+nz", r"\1ret z"),
    (r"(inc\s+de\s+ld\s+a,\(de\)\s+or\s+a\s+)jr\s+z,lsg_write", r"\1jr nz,lsg_write"),
    (r"(_session_fact_host_color\s+cp\s+c\s+)jr\s+z,rds_one", r"\1jr nz,rds_one"),
    (r"(cp\s+5\s+)jr\s+nz,llg_notify", r"\1jr z,llg_notify"),
    (r"(_spectrum_board_apply_trusted_move_with_undo\s+pop\s+de\s+pop\s+bc\s+ld\s+a,l\s+or\s+a\s+)jr\s+nz,aplm_ok", r"\1jr z,aplm_ok"),
    (r"(rlca\s+)jr\s+nc,csm_wait", r"\1jr c,csm_wait"),
    (r"(call\s+_netchesszx_session_send_start_game\s+ld\s+a,l\s+or\s+a\s+)jr\s+nz,gsl_started", r"\1jr z,gsl_started"),
    (r"(call\s+_spectrum_saveload_erase\s+ld\s+a,l\s+or\s+a\s+)jr\s+z,fes_io", r"\1jr nz,fes_io"),
    (r"(call\s+_spectrum_fileui_rerender\s+pop\s+de\s+ld\s+a,l\s+or\s+a\s+ld\s+l,0xff\s+)ret\s+z", r"\1ret nz"),
    (r"(_confirm_action\)\s+)sub\s+4", r"\1sub 3"),
    (r"(call\s+_spectrum_gui_about_visible\s+ld\s+a,l\s+)cp\s+3", r"\1cp 2"),
    (r"(call\s+_spectrum_help_open\s+ld\s+a,l\s+or\s+a\s+)jp\s+nz,_suppress_current_key", r"\1jp z,_suppress_current_key"),
    (r"(call\s+_spectrum_gui_show_about\s+ld\s+a,l\s+or\s+a\s+)jp\s+nz,_suppress_current_key", r"\1jp z,_suppress_current_key"),
    (r"(_session_fact_local_color\s+sub\s+1\s+sbc\s+a,a\s+)xor\s+b", r"\1and b"),
    (r"(call\s+_session_fact_pending_ply\s+)jp\s+nz,_notify_wait_opponent_ack", r"\1jp z,_notify_wait_opponent_ack"),
    (r"(call\s+_session_confirm_prompt\s+)jp\s+_suppress_current_key", r"\1ret"),
    (r"(call\s+_app_submit_game_active\s+ld\s+a,l\s+or\s+a\s+ld\s+hl,0x0107\s+)jr\s+z,mr_notify", r"\1jr nz,mr_notify"),
    (r"(_netchesszx_movement_hints\s+ld\s+a,\(hl\)\s+xor\s+1\s+ld\s+\(hl\),a\s+push\s+af\s+)call\s+z,_movement_hints_clear", r"\1call nz,_movement_hints_clear"),
    (r"(_netchesszx_session_state\+4\)\s+ld\s+a,h\s+or\s+l\s+)or\s+d", r"\1nop"),
    (r"(_netchesszx_session_role\)\s+or\s+a\s+ld\s+hl,0x0232\s+)jr\s+nz,sgoi_notify", r"\1jr z,sgoi_notify"),
    (r"(call\s+_netchess_mqtt_session_parse_u16_token\s+pop\s+de\s+ld\s+a,h\s+)or\s+l", r"\1ld a,l"),
)


def main() -> None:
    check(
        "app_low",
        "src/spectrum/app/app.c",
        (
            "movement_hints_clear",
            "movement_hints_show",
            "fileui_erase_selected",
            "game_stats_render",
            "game_stats_refresh",
            "help_open",
            "about_open",
            "local_turn_now",
            "recovery_checkpoint",
            "local_save_game",
            "restore_decode_session",
            "local_load_game",
            "apply_pending_local_move",
            "cursor_select_or_move",
            "menu_note",
            "menu_disconnect",
            "menu_reset",
            "menu_hints",
            "game_start_local",
            "session_busy",
            "session_game_over_idle",
            "parse_u16",
            "app_submit_game_active",
            "app_submit_game_ply",
            "session_app_facts",
            "session_app_commits",
        ),
        (
            "movement_hints_clear",
            "movement_hints_show",
            "fileui_erase_selected",
            "game_stats_render",
            "game_stats_refresh",
            "help_open",
            "about_open",
            "local_turn_now",
            "recovery_checkpoint",
            "local_save_game",
            "restore_host_color_ok",
            "restore_decode_session",
            "local_load_game",
            "apply_pending_local_move",
            "cursor_select_or_move",
            "menu_note",
            "menu_disconnect",
            "menu_reset",
            "menu_hints",
            "game_start_local",
            "session_busy",
            "session_game_over_idle",
            "parse_u16",
        ),
        "-DAPP_LOW_ASM=0",
        stubs=lambda label: STUBS,
        watch=lambda label: [
            (STATE, 25),
            (HINTED_ROWS, 8),
            (HINTS_ROW, 1),
            (HINTS_COL, 1),
            (MOVEMENT_HINTS, 1),
            (RECOVERY, 1),
            (TB_LOCAL, 1),
            (CONFIRM, 1),
            (STJ_INFO + "+32", 1),
            (WORKSPACE, 16),
        ],
        cases=cases,
        mutants=MUTANTS,
        extra=EXTRA,
        defines=("-DATLAS_PGN_TEXT",),
        batch=15,
    )


if __name__ == "__main__":
    main()
