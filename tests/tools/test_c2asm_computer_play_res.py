#!/usr/bin/env python3
"""Run the GAME: CPU loop (src/spectrum/app/computer.inc), the answers that
stand for its peer (session_computer_reply) and the judgement behind its draws
(computer_judge) as hand-written Z80 and as their C
on the three targets. Every call is a stub: the script sets the keys, the
engine's answer and the session fields each one leaves behind."""

from __future__ import annotations

import random

from c2asm_calls import Case, Stub, check

STATE = "_netchesszx_session_state"
# Offsets the C names through netchesszx_session_view().
PLY, PENDING, RESIGN, ACTIVE, OVER, CONTROL = 0, 2, 9, 11, 12, 14
RESTART, TURN, CONFIRM = (
    "_setup_restart_requested",
    "_local_turn",
    "_confirm_action",
)
SCORE = "_app_workspace+6"
ROLE = "_netchesszx_session_role"
HOST_COLOR = "_netchesszx_host_color"
PHASE = "_status_phase_current"
CALM, WOOD = "_computer_calm", "_computer_wood"
COLOR, LEVEL, CELLS = "_netchesszx_local_color", "_netchesszx_cpu_level", "test_cells"
STJ_LOAD, TEST_META = "_spectrum_stj_info_load", "test_meta"
EXTRA = f"""
{STATE}: DEFS 24
{RESTART}: DEFB 0
{TURN}: DEFW 0
{CONFIRM}: DEFB 0
{ROLE}: DEFB 0
{HOST_COLOR}: DEFB 0
{PHASE}: DEFB 0
_app_workspace: DEFS 16
_taboption_computer_menu: DEFB 0
_taboption_menu: DEFB 0
{COLOR}: DEFB 0
{LEVEL}: DEFB 0
{CALM}: DEFB 0
{WOOD}: DEFB 0
{CELLS}: DEFS 64
{STJ_LOAD}: DEFS 33
{TEST_META}: DEFS 11
_spectrum_board_cells:
    ld hl,{CELLS}
    ret
_app_submit_game_active:
    ld hl,({STATE}+{ACTIVE})
    ret
_session_fact_pending_ply:
    ld hl,({STATE}+{PENDING})
    ld a,h
    or l
    ld l,a
    ret
_session_fact_role:
    ld a,({ROLE})
    ld l,a
    or a
    ret
_session_fact_local_color:
    ld a,({COLOR})
    ld l,a
    or a
    ret
_session_fact_game_over:
    ld a,({STATE}+{OVER})
    ld l,a
    or a
    ret
log_cstr:
    ld a,(hl)
    or a
    jp z,log_a
    call log_a
    inc hl
    jr log_cstr
"""
STUBS = (
    Stub("netchesszx_session_enter_cpu"),
    Stub("netchesszx_session_leave_cpu", "LH"),
    Stub("netchesszx_session_peer_mark_ready"),
    Stub("taboption_set_menu"),
    Stub("computer_load"),
    Stub("reset_auto_start"),
    Stub("computer_wait_frame"),
    Stub("computer_think"),
    Stub("computer_cancel"),
    Stub("spectrum_net_runtime_wait_frame_plain"),
    Stub("spectrum_board_snapshot_save"),
    Stub("computer_search"),
    Stub("send_local_move"),
    Stub("suppress_current_key"),
    Stub("spectrum_gui_reset_chat"),
    Stub("spectrum_input_poll_event"),
    Stub("spectrum_input_flush_until_release"),
    Stub("notify_info", body="    ld hl,(a_hl)\n    call log_cstr"),
    Stub("process_local_key", "L"),
    Stub("notify_local_move_rejected"),
    Stub("apply_pending_local_move", stack=2),
    Stub("notify_error"),
    Stub("cursor_hide"),
    Stub("movement_hints_clear"),
    Stub("clear_disconnected_session_state"),
    Stub("session_control_handle_event", stack=3),
)
VALUES = {
    STATE + f"+{ACTIVE}": (b"\x00", b"\x01", b"\x01", b"\x01"),
    TURN: (b"\x00", b"\x00", b"\x01"),
    STATE + f"+{PENDING}": (b"\x00\x00", b"\x00\x00", b"\x05\x00", b"\x00\x01"),
    STATE + f"+{OVER}": (b"\x00", b"\x01"),
    STATE + f"+{CONTROL}": tuple(bytes([b]) for b in (0, 0, 0, 1, 0x81, 2, 0x82, 4, 0x84)),
    STATE + f"+{RESIGN}": (b"\x00", b"\x00", b"\x01"),
    STATE + f"+{PLY}": tuple(
        n.to_bytes(2, "little") for n in (0, 39, 40, 41, 79, 80, 255, 256, 0x8000, 0xFFFF)
    ),
    SCORE: tuple(
        (n & 0xFFFF).to_bytes(2, "little") for n in (0, 1, -1, 256, -256, 32767, -32767)
    ),
    CONFIRM: (b"\x00", b"\x01", b"\x02"),
    # The count, and bit 7 when the computer stands no better.
    CALM: tuple(bytes([n | edge]) for n in (0, 3, 4, 9, 10, 11) for edge in (0, 0x80)),
}
RETURNS = (0, 1, 1, 2, 2, 3, 3, 3, 0x79, 0x79, 0x8A, 0x20)


def cases(label: str) -> list[Case]:
    rng = random.Random(0xC1A5)
    out = []

    def seed(**fixed):
        cells = {key: rng.choice(values) for key, values in VALUES.items()}
        cells[ROLE] = bytes([rng.randrange(2)])
        cells[COLOR] = bytes([rng.randrange(2)])
        cells[HOST_COLOR] = bytes([rng.randrange(2)])
        cells[RESTART] = b"\x04"
        return cells

    for _ in range(260):
        load_ok = rng.choice((0, 1, 1, 1, 1, 1))
        calls = [(rng.randrange(65536), {}), (0, {}), (0, {})]
        if label != "Next":
            calls.append((0, {}))
        # A failed first load, sometimes; later calls draw from RETURNS.
        calls.append((load_ok, {}))
        if load_ok:
            calls.append((0, {}))
        for step in range(rng.randrange(2, 26)):
            writes = {}
            for key in rng.sample(sorted(VALUES), rng.randrange(0, 3)):
                writes[key] = rng.choice(VALUES[key])
            if rng.random() < 0.12:
                writes[RESTART] = bytes([rng.choice((4, 5))])
            calls.append((rng.choice(RETURNS), writes))
        calls[-1][1][RESTART] = b"\x05"
        # BREAK always ends the wait after a failure.
        calls += [(0x8A, {RESTART: b"\x05"})] * 24
        out.append(Case("computer_play", init=seed(), calls=calls, ret=0))
    # The hunt for a clean commit: search, send, then an applied move.
    for over in (0, 1):
        for turn in (0, 1):
            out.append(
                Case(
                    "computer_play",
                    init=seed()
                    | {STATE + f"+{ACTIVE}": b"\x01", TURN: b"\x00",
                       STATE + f"+{CONTROL}": b"\x00", STATE + f"+{RESIGN}": b"\x00"},
                    calls=[
                        (0x0101, {}),
                        (0, {}),
                        (0, {}),
                        *([(0, {})] if label != "Next" else []),
                        (1, {}),
                        (0, {}),
                        (0, {}),
                        (0, {}),
                        (0, {}),
                        (3, {}),
                        (2, {STATE + f"+{PENDING}": b"\x05\x00"}),
                        (0, {}),
                        (0, {}),
                        (0, {STATE + f"+{OVER}": bytes([over]), TURN: bytes([turn]),
                             RESTART: b"\x05"}),
                        *[(0x8A, {RESTART: b"\x05"})] * 12,
                    ],
                    ret=0,
                )
            )
    return out


def reply_cases(label: str) -> list[Case]:
    rng = random.Random(0x5EED)
    plies, calms = VALUES[STATE + f"+{PLY}"], VALUES[CALM]
    out = []
    for control in (0, 1, 0x81, 2, 0x82, 4, 0x84, 3):
        for resign in (0, 1):
            for ply in plies:
                # The judgement only matters to a draw offer and to a turn with
                # nothing pending.
                for calm in calms if control in (0, 2, 0x82) else [rng.choice(calms)]:
                    # Its own offer waits for the player's turn.
                    for turn in (0, 1) if control == 0 else (rng.randrange(2),):
                        out.append(
                            Case(
                                "session_computer_reply",
                                init={
                                    STATE + f"+{CONTROL}": bytes([control]),
                                    STATE + f"+{RESIGN}": bytes([resign]),
                                    STATE + f"+{PLY}": ply,
                                    CALM: calm,
                                    TURN: bytes([turn]),
                                },
                                calls=[(1, {}), (1, {})],
                            )
                        )
        out.append(
            Case(
                "session_computer_reply",
                init={STATE + f"+{CONTROL}": bytes([control]), CALM: b"\x05"},
                calls=[(0, {}), (0, {})],
            )
        )
    return out


def wood(cells: bytes) -> int:
    """One a piece, two more for each rank a pawn has left."""
    total = 0
    for i, piece in enumerate(cells):
        total += piece != ord(".")
        total += 2 * {ord("P"): i // 8, ord("p"): 7 - i // 8}.get(piece, 0)
    return total % 256


def crowded(pieces: int, each: int, last: int) -> bytes:
    """Sixteen pawns and other pieces. The two pawns of a file have `each`
    ranks left together, the two of the last file `last`."""
    cells = [ord(".")] * 64
    for column in range(8):
        ranks = last if column == 7 else each
        cells[8 * (ranks // 2) + column] = ord("P")
        cells[8 * (7 - ranks + ranks // 2) + column] = ord("p")
    for piece in b"KkQqRrBbNnRrBbNn"[: pieces - 16]:
        cells[cells.index(ord("."))] = piece
    return bytes(cells)


def judge_cases(label: str) -> list[Case]:
    rng = random.Random(0xD2A3)
    start = b"rnbqkbnrpppppppp" + b"." * 32 + b"PPPPPPPPRNBQKBNR"
    nine = b"QQQQQQQQQRRBBNNK" + b"." * 47 + b"k"  # the largest edge, 103
    boards = [start, nine, nine.swapcase()]
    boards += [start.replace(piece, b".", 1) for piece in (b"P", b"p", b"N", b"b", b"R", b"q")]
    # One pawn at a time on every rank, and bare kings.
    boards += [b"k" + b"." * (i - 1) + p + b"." * (62 - i) + b"K"
               for i in range(8, 56, 5) for p in (b"P", b"p", b".")]
    boards += [bytes(rng.choice(b"PNBRQKpnbrqk......") for _ in range(64)) for _ in range(8)]
    # A lone minor piece is level up to 48, a pawn or a rook is not.
    lone = [b"k.K" + piece + b"." * 60 for piece in (b"B", b"n", b"R", b"p", b".")]
    levels = range(20)
    scores = (0, 1, 10, -10, 11, -11, 256, -256, 32767, -32767)
    picks = [(start, 0, level, score, 0) for level in levels for score in scores]
    picks += [
        (cells, color, 4, score, 0)
        for cells in lone
        for color in (0, 1)
        for score in (11, 48, -48, 49, -49)
    ]
    # At eight a rank these sums were 256 to 259 and 512 to 515: in one byte,
    # three pieces left. Their limit is 10.
    full = [crowded(24 + n, 3, 8) for n in range(4)]
    full += [crowded(32, 8, 4)] + [crowded(24 + n, 8, 5) for n in range(1, 4)]
    picks += [
        (cells, color, 4, score, 0)
        for cells in full
        for color in (0, 1)
        for score in (10, 11, 30, 48, -11, -48)
    ]
    # Only material tells these apart from a pawn more or less.
    even = [b"k.K" + pieces.rjust(20, b".").ljust(61, b".")
            for pieces in (b"Qbbb", b"qRNP", b"Rnpp", b"Bppp", b"Nppp", b"rBb.BP")]
    picks += [(cells, color, 5, 11, 0) for cells in lone + even for color in (0, 1)]
    picks += [
        (cells, color, rng.choice(levels), rng.choice(scores), off)
        for cells in boards
        for color in (0, 1)
        for off in (0, 0, 0, 1)
    ]
    return [
        Case(
            "computer_judge",
            init={
                CELLS: cells,
                COLOR: bytes([color]),
                LEVEL: bytes([level]),
                SCORE: (score & 0xFFFF).to_bytes(2, "little"),
                WOOD: bytes([(wood(cells) + off) % 256]),
                CALM: bytes([rng.choice((0, 3, 9, 0x80, 0x83, 0x89))]),
            },
            ret=0,
        )
        for cells, color, level, score, off in picks
    ]


MUTANTS = (
    (r"(_computer_search\s+ld\s+a,l\s+cp\s+)3", r"\g<1>2"),
    (r"(_send_local_move\s+pop\s+bc\s+ld\s+a,l\s+cp\s+)2", r"\g<1>1"),
    (r"(cp\s+0x)79", r"\g<1>59"),
    (r"call\s+z,\s*_notify_local_move_rejected", "call nz,_notify_local_move_rejected"),
    (r"(_session_fact_game_over\s+jp\s+)z", r"\1nz"),
    (r"(rra\s+jp\s+)c,", r"\1nc,"),
    (r"(cp\s+0x)8a", r"\g<1>8b"),
)
REPLY_MUTANTS = (
    (r"(ld\s+bc,-)40", r"\g<1>41"),
    (r"(and\s+0x)7f", r"\g<1>ff"),
    (r"(and\s+0x7f\s+cp\s+)10", r"\g<1>11"),
    (r"and\s+0x7f(\s+cp\s+10)", r"or a\1"),
    (r"xor\s+\(hl\)", "xor a"),
    (r"cp\s+4\s", "cp 5\n"),
    (r"(ld\s+a,)6(\s)", r"\g<1>5\2"),
    (r"(ld\s+a,)8(\s)", r"\g<1>7\2"),
    (r"(ld\s+bc,-)80", r"\g<1>81"),
    (r"(_computer_calm\)\s+cp\s+)4", r"\g<1>5"),
    (r"(cp\s+)3(\s)", r"\g<1>7\2"),
    (r"(_local_turn\)\s+or\s+a\s+jr\s+)z", r"\1nz"),
)
JUDGE_MUTANTS = (
    (r"(and\s+)0x38", r"\g<1>0x30"),
    (r"rrca(\s+)rrca", r"nop\1nop"),
    (r"(ld\s+a,)9(\s)", r"\g<1>8\2"),
    (r"(add\s+a,)5(\s)", r"\g<1>4\2"),
    (r"(sbc\s+a,a\s+)add\s+a,a", r"\1nop"),
    (r"(and\s+)0x10", r"\g<1>0x20"),
    (r"(ld\s+a,)10(\s)", r"\g<1>9\2"),
    (r"(ld\s+a,)48", r"\g<1>47"),
    (r"(cp\s+)4(\s)", r"\g<1>3\2"),
    (r"(ld\s+\(hl\),)c", r"\g<1>b"),
    (r"dec\s+de", "nop"),
    (r"(rl\s+)d", r"\1e"),
)


def watch(label: str) -> list[tuple[str, int]]:
    return [(CONFIRM, 1), (ROLE, 1), (HOST_COLOR, 1), (PHASE, 1), (CALM, 1), (WOOD, 1), (SCORE, 2)]


def cpu_identity_cases(label: str) -> list[Case]:
    out = []
    for role in (0, 1, 0x5A):
        for host in (0, 1, 0xA5):
            for local in (0, 1, 0x3C):
                out.append(
                    Case(
                        "netchesszx_session_enter_cpu",
                        init={ROLE: bytes([role]), HOST_COLOR: bytes([host]), COLOR: bytes([local])},
                        ret=2,
                    )
                )
                out.append(
                    Case(
                        "netchesszx_session_leave_cpu",
                        hl=(host << 8) | role,
                        init={ROLE: b"\xee", HOST_COLOR: b"\xee", COLOR: bytes([local])},
                        ret=0,
                    )
                )
    for prev in (0, 1, 0x7E):
        for c in (0, 1, 2, 0xFF):
            out.append(
                Case(
                    "netchesszx_session_set_cpu_color",
                    hl=c,
                    init={HOST_COLOR: b"\xee", COLOR: bytes([prev])},
                    ret=1,
                )
            )
    return out


def apply_loaded_cases(label: str) -> list[Case]:
    out = []
    meta_idle = b"\x00\x00\x01\x01\x00" + b"\x00" * 6
    out.append(
        Case(
            "computer_apply_loaded",
            hl=TEST_META,
            init={TEST_META: meta_idle, RESTART: b"\x04", STJ_LOAD: b"\x00" * 33},
            calls=[(0, {})],
            ret=0,
        )
    )
    configs = [
        (flags, ply, host, 0, 0, 0, ply & 1)
        for flags in (0, 1, 2, 3, 4, 7)
        for ply in (0, 1, 0x0102)
        for host in (0, 1)
    ]
    configs += [
        (1, 0, 1, 1, w, b, prev)
        for w, b in ((0, 0), (1, 0), (0, 1), (1, 1), (2, 1))
        for prev in (0, 1)
    ]
    for flags, ply, host, stj, w, b, prev in configs:
        meta = (
            ply.to_bytes(2, "little")
            + bytes([flags, host, 0])
            + b"\x11\x22\x33\x44\x55\x66"
        )
        for applied in (0, 1) if label == "Classic" and (flags in (1, 3)) else (1,):
            out.append(
                Case(
                    "computer_apply_loaded",
                    hl=TEST_META,
                    init={
                        TEST_META: meta,
                        RESTART: b"\x04",
                        COLOR: bytes([prev]),
                        CALM: b"\x09",
                        WOOD: b"\x22",
                        STJ_LOAD: b"WHITE\0\0\0\0\0BLACK\0\0\0\0\0" + b"\x00" * 12 + bytes([stj]),
                    },
                    calls=[
                        (1, {}),
                        *([(w, {}), (b, {})] if stj else []),
                        (prev, {}),
                        (applied, {}),
                    ],
                    ret=0,
                )
            )
    return out


APPLY_LOADED_MUTANTS = (
    (r"(set\s+0,\s*\(hl\))", "res 0,(hl)"),
    (r"(ld\s+a,\(hl\)\s+and\s+)3", r"\g<1>1"),
    (r"(cp\s+)l(\s+jr\s+z,cal_stj_keep)", r"\1a\2"),
    (r"(ld\s+hl,0x011e)", "ld hl,0x011f"),
    (r"(ld\s+hl,0x001c)", "ld hl,0x001d"),
)


def main() -> None:
    common = dict(
        watch=watch,
        extra=EXTRA,
        defines=("-DATLAS_PGN_TEXT",),
    )
    stubs = {
        label: [
            *STUBS,
            *([Stub("computer_unload")] if label != "Next" else []),
        ]
        for label in ("Classic", "Next", "SpectraNext")
    }
    CPU_IDENTITY_MUTANTS = (
        (r"(ld\s+e,\(hl\)\s+ld\s+\(hl\),)0", r"\g<1>1"),
        (r"ex\s+de,hl", "nop"),
        (r"ld\s+a,h(\s+ld\s+\(_netchesszx_host_color\),a)", r"ld a,l\1"),
        (r"ld\s+l,e", "ld l,a"),
        (r"(ld\s+\(_netchesszx_local_color\),a\s+)ld\s+\(_netchesszx_host_color\),a", r"\1nop"),
    )
    check(
        "session_cpu_identity",
        "src/spectrum/session/identity.c",
        ("netchesszx_session_enter_cpu", "netchesszx_session_leave_cpu", "netchesszx_session_set_cpu_color"),
        ("netchesszx_session_enter_cpu", "netchesszx_session_leave_cpu", "netchesszx_session_set_cpu_color"),
        "-DSESSION_IDENTITY_ASM=0",
        stubs=lambda label: (),
        watch=lambda label: [(ROLE, 1), (HOST_COLOR, 1), (COLOR, 1)],
        cases=cpu_identity_cases,
        mutants=CPU_IDENTITY_MUTANTS,
        extra=f"{ROLE}: DEFB 0\n{HOST_COLOR}: DEFB 0\n{COLOR}: DEFB 0\n",
    )
    check(
        "computer_apply_loaded",
        "src/spectrum/app/app.c",
        ("computer_apply_loaded",),
        ("computer_apply_loaded",),
        "-DCOMPUTER_PLAY_ASM=0",
        stubs=lambda label: (
            Stub("computer_load"),
            Stub("spectrum_gui_notify_msg", "LH"),
            Stub("app_streq_peer", body="    ld hl,(a_hl)\n    ld b,10\n    call log_block"),
            Stub("netchesszx_session_set_cpu_color", "L"),
            Stub(
                "saveload_apply_snapshot",
                body=(
                    "    ld hl,2\n    add hl,sp\n    ld e,(hl)\n    inc hl\n"
                    "    ld d,(hl)\n    inc hl\n    ld a,(hl)\n    call log_a\n"
                    "    ex de,hl\n    ld b,11\n    call log_block"
                ),
            ),
            Stub("spectrum_gui_moves_header"),
        ),
        watch=lambda label: [(RESTART, 1), (COLOR, 1), (CALM, 1), (WOOD, 1)],
        cases=apply_loaded_cases,
        mutants=APPLY_LOADED_MUTANTS,
        extra=EXTRA,
        defines=("-DATLAS_PGN_TEXT",),
    )
    check(
        "computer_play",
        "src/spectrum/app/app.c",
        ("computer_judge", "computer_play", "session_computer_reply"),
        ("computer_play", "session_computer_reply", "computer_judge"),
        "-DCOMPUTER_PLAY_ASM=0",
        stubs=stubs.__getitem__,
        cases=cases,
        mutants=(*MUTANTS, (r"pop\s+hl(\s+call\s+_netchesszx_session_leave_cpu)", r"pop bc\1")),
        batch=10,
        **common,
    )
    check(
        "computer_reply",
        "src/spectrum/app/app.c",
        ("session_computer_reply",),
        ("session_computer_reply",),
        "-DCOMPUTER_REPLY_ASM=0",
        stubs=lambda label: [Stub("computer_load"),
                             Stub("session_control_handle_event", stack=3)],
        cases=reply_cases,
        mutants=REPLY_MUTANTS,
        **common,
    )
    check(
        "computer_judge",
        "src/spectrum/app/app.c",
        ("computer_judge",),
        ("computer_judge",),
        "-DCOMPUTER_PLAY_ASM=0",
        stubs=lambda label: [],
        cases=judge_cases,
        mutants=JUDGE_MUTANTS,
        batch=30,
        **common,
    )


if __name__ == "__main__":
    main()
