#!/usr/bin/env python3
"""Compare the move-text ports of src/spectrum/app/game_move.inc, C and ASM.

app.c is compiled with the production resident flags twice: with the
hand-written Z80 (APP_MOVE_TEXT_ASM=1, with its mvt_game_ply() view, linked
as real code) and with its C reference (APP_MOVE_TEXT_ASM=0), which also
holds move_display_with_check_suffix(), folded into the ASM. Both run under
the harness of c2asm_calls.Family. The texts the pointer arguments
name (the ply, the move, the SAN buffer, the display or notation text, an
empty text) are copied to address 0 before each run, so a null pointer
reads a non-empty text. Every callee is a stub that logs, in call order, its
index, its arguments (a text pointer as whether it lies in the caller frame,
else its value, then its text), the variables (notation, game_check_state,
game_ply) and returns a scripted result with the other registers and flags
scrambled; after each call a scripted variable may change. A case passes
when both logs, the result (L or HL), the final state, SP, IX and IY match,
no logged callee sees a deeper stack under the ASM (per call), and the ASM
reaches no deeper overall (0xA5 sentinels).

A second pass marks every label and conditional branch of both versions;
every marker must be reached. A C-against-C run checks the harness first.
Seeded mutants of the ASM must each fail some case; a mutant that does not
assemble aborts the run.
"""

from __future__ import annotations

import random

from c2asm_calls import Family, Layout, pair_harness, pair_stub_text

# The texts at address 0: "NUL" (what a null pointer reads), an empty text,
# the ply, the move, the SAN buffer and the display or notation text.
TEXT = 0x0000
EMPTY, PLY, MOVE, SAN, DISP = 0x04, 0x08, 0x10, 0x1C, 0x28
DATA_SIZE = 0x34

ENTRIES = (
    "move_display_text",
    "move_san_prepare",
    "finish_applied_move",
    "move_san_or_fallback",
)
NATIVE = ENTRIES + ("mvt_game_ply",)
RETURNS = (2, 1, 0, 2)
REFERENCE = (
    "move_display_text",
    "move_display_with_check_suffix",
    "move_san_prepare",
    "finish_applied_move",
    "move_san_or_fallback",
)
LAYOUT = Layout(
    variables=(
        ("_netchesszx_notation", 1),
        ("_game_check_state", 1),
        ("_netchesszx_session_state", 2),
        ("_setup_restart_requested", 1),
    ),
    args=10,
    li=0,
    data=DATA_SIZE,
    queue=4,
    mut_pairs=16,
)
NOTATION, CHECK_STATE, PLY_LOW, PLY_HIGH = 0, 1, 2, 3  # variable offsets
BATCH = 100

STUBS = (
    ("_spectrum_board_san_append_suffix", "WTEXT", "q"),
    ("_spectrum_board_check_state", "", "q"),
    ("_spectrum_gui_add_move", "ADD", "v"),
    ("_spectrum_gui_prepare_move_row", "", "v"),
    ("_spectrum_gui_notify_msg", "HL", "v"),
    ("_spectrum_journal_after_move", "WTEXT", "v"),
    ("_spectrum_app_move_timer_reset", "", "v"),
    ("_spectrum_gui_apply_move", "WTEXT", "v"),
    ("_pending_local_clear", "", "v"),
    ("_end_game_over", "SWTEXT", "v"),
    ("_spectrum_audio_cue", "L", "v"),
    ("_turn_set_notice", "HL", "v"),
    ("_recovery_checkpoint", "", "v"),
    ("_game_stats_refresh", "", "v"),
    ("_spectrum_board_move_san_base", "SANB", "q"),
)
# HL = the address of a stack argument: HL = that argument.
LOAD = "    ld a,(hl)\n    inc hl\n    ld h,(hl)\n    ld l,a\n"
ARGUMENTS = {
    "": "",
    "HL": "    call log_hl\n",
    "L": "    ld a,l\n    call log_a\n",
    "WTEXT": "    call log_where\n    call log_str\n",
    # One caller-cleared stack word (two bytes).
    "SW": "    ld hl,(sp_probe)\n    inc hl\n    inc hl\n    ld b,2\n    call log_block\n",
    # One caller-cleared text pointer.
    "SWTEXT": "    ld hl,(sp_probe)\n    inc hl\n    inc hl\n"
    + LOAD
    + "    call log_where\n    call log_str\n",
    # (ply, move): two texts.
    "ADD": "    ld hl,(sp_probe)\n    inc hl\n    inc hl\n    push hl\n"
    + LOAD
    + "    call log_where\n    call log_str\n    pop hl\n    inc hl\n    inc hl\n"
    + LOAD
    + "    call log_where\n    call log_str\n",
    # (move, out): the move text and where out lies.
    "SANB": "    ld hl,(sp_probe)\n    inc hl\n    inc hl\n    push hl\n"
    + LOAD
    + "    call log_where\n    call log_str\n    pop hl\n    inc hl\n    inc hl\n"
    + LOAD
    + "    call log_where\n",
}
RESULTS = {"v": "    jp scramble\n", "q": "    jp stub_queue\n"}
EXTRA = """_msg_checkmate_won:
    DEFM "Checkmate won"
    DEFB 0
_msg_checkmate_lost:
    DEFM "Checkmate lost"
    DEFB 0
_msg_stalemate:
    DEFM "Stalemate"
    DEFB 0
"""


def mvt_harness(cover: bool, entries) -> str:
    return pair_harness(
        LAYOUT,
        cover,
        entries,
        RETURNS,
        BATCH,
        log_size=700,
        depth_size=32,
        frame_size=7,
        extra=EXTRA,
        data_addr=TEXT,
    )


# --- Cases -------------------------------------------------------------------

CHARS = b"abcdefgh12345678NBRQKOx=-+#"
NOTATIONS = (0, 1, 2, 0x81, 0xFF)
PLIES = (0, 1, 2, 0x100, 0x101, 0xFFFE, 0xFFFF)
NEXTS = (0, 1, 0x80, 0xFF)
# The four SPECTRUM_BOARD_* check states and bytes past them.
STATES = (0, 1, 2, 3, 4, 0x81, 0xFF)
MUT_VALUES = (0x01, 0x80, 0xFF, 0x02)


def word(value: int) -> bytes:
    return (value & 0xFFFF).to_bytes(2, "little")


def text(rng: random.Random, length: int) -> bytes:
    return bytes(rng.choice(CHARS) for _ in range(length))


def texts(rng: random.Random, move_len=None, disp_len=None) -> bytes:
    data = bytearray(DATA_SIZE)
    data[0:4] = b"NUL\0"
    for at, size, length in (
        (PLY, 8, rng.randrange(1, 7)),
        (MOVE, 12, rng.randrange(12) if move_len is None else move_len),
        (SAN, 12, rng.randrange(12)),
        (DISP, 12, rng.randrange(1, 12) if disp_len is None else disp_len),
    ):
        data[at : at + length] = text(rng, length)
    return bytes(data)


def mutations(rng: random.Random) -> list[tuple[int, int, int]]:
    if rng.random() < 0.4:
        return []
    return [
        (
            call,
            rng.choice((NOTATION, CHECK_STATE, PLY_LOW, PLY_HIGH, 7)),
            rng.choice(MUT_VALUES),
        )
        for call in range(LAYOUT.mut_pairs)
        if rng.random() < 0.3
    ]


def case(
    rng, kind, args, notation=None, ply=None, data=None, queue=None, mut=None
) -> bytes:
    args = bytes(args) + bytes(
        rng.randrange(256) for _ in range(LAYOUT.args - len(args))
    )
    return LAYOUT.record(
        kind,
        rng.randrange(65536),
        args,
        {
            "_netchesszx_notation": rng.choice(NOTATIONS)
            if notation is None
            else notation,
            "_game_check_state": rng.choice((0, 1, 2, 0x80)),
            "_netchesszx_session_state": rng.choice(PLIES) if ply is None else ply,
            "_setup_restart_requested": rng.choice((0, 4)),
        },
        b"",
        texts(rng) if data is None else data,
        bytes(rng.choice((0, 1, 2, 3)) for _ in range(LAYOUT.queue))
        if queue is None
        else bytes(queue) + bytes(LAYOUT.queue - len(queue)),
        mutations(rng) if mut is None else mut,
    )


def finish_args(ready: int, display: int, next_turn: int) -> bytes:
    return (
        word(PLY)
        + word(MOVE)
        + word(SAN)
        + bytes((ready,))
        + word(display)
        + bytes((next_turn,))
    )


def directed(rng: random.Random) -> list[tuple[str, bytes]]:
    out = []
    # move_display_text: every notation, null, empty, short and long texts.
    for notation in NOTATIONS:
        for pointer in (0, EMPTY, DISP, 0x0100, 0x0001, 0x0003):
            for disp_len in (1, 5, 11):
                out.append(
                    (
                        f"display n{notation} p{pointer:04x} l{disp_len}",
                        case(
                            rng,
                            0,
                            word(MOVE) + word(pointer),
                            notation=notation,
                            data=texts(rng, disp_len=disp_len),
                        ),
                    )
                )
    # move_san_prepare and move_san_or_fallback: every notation and result.
    for kind in (1, 3):
        for notation in NOTATIONS:
            for result in (0, 1, 2, 0x80, 0xFF):
                for out_ptr in (SAN, 0):
                    out.append(
                        (
                            f"san k{kind} n{notation} r{result} o{out_ptr:04x}",
                            case(
                                rng,
                                kind,
                                word(MOVE) + word(out_ptr),
                                notation=notation,
                                queue=[result],
                            ),
                        )
                    )
    # finish_applied_move: san_ready, state, notation, next turn and side.
    for ready in (0, 1, 0x80):
        for state in STATES:
            for notation in (0, 1, 2):
                for next_turn in NEXTS:
                    for ply in (0, 1, 0x100, 0xFFFF):
                        display = rng.choice((DISP, DISP, MOVE, 0))
                        out.append(
                            (
                                f"finish r{ready} s{state} n{notation} t{next_turn} p{ply:x}",
                                case(
                                    rng,
                                    2,
                                    finish_args(ready, display, next_turn),
                                    notation=notation,
                                    ply=ply,
                                    data=texts(rng, move_len=rng.randrange(10)),
                                    queue=[state],
                                    mut=[],
                                ),
                            )
                        )
    # The check suffix: every move length up to and past GAME_MOVE_TEXT_LEN.
    for notation in (0, 2):
        for state in (1, 2):
            for move_len in range(12):
                for next_turn in (0, 1):
                    out.append(
                        (
                            f"suffix n{notation} s{state} l{move_len} t{next_turn}",
                            case(
                                rng,
                                2,
                                finish_args(0, DISP, next_turn),
                                notation=notation,
                                data=texts(rng, move_len=move_len),
                                queue=[state],
                                mut=[],
                            ),
                        )
                    )
    # A variable changes after a given call: the notation after the check
    # state, the ply after the move log, and so on.
    for call in range(4):
        for target in (NOTATION, CHECK_STATE, PLY_LOW, PLY_HIGH):
            for state in STATES:
                out.append(
                    (
                        f"finish mutate c{call} v{target} s{state}",
                        case(
                            rng,
                            2,
                            finish_args(rng.choice((0, 1)), DISP, rng.choice((0, 1))),
                            queue=[state],
                            mut=[(call, target, rng.choice(MUT_VALUES))],
                        ),
                    )
                )
    return out


def cases(rng: random.Random) -> list[tuple[str, bytes]]:
    result = directed(rng)
    for n in range(1500):
        kind = rng.randrange(4)
        if kind == 2:
            args = finish_args(
                rng.choice((0, 1, 0x80)),
                rng.choice((DISP, MOVE, SAN, EMPTY, 0)),
                rng.choice(NEXTS),
            )
        else:
            args = word(rng.choice((MOVE, MOVE, DISP))) + word(
                rng.choice((0, EMPTY, DISP, SAN, 0x0100))
            )
        result.append(
            (
                f"random-{n}",
                # Mostly the four SPECTRUM_BOARD_* check states, some other
                # bytes; a SAN result is any byte.
                case(
                    rng,
                    kind,
                    args,
                    queue=[
                        rng.choice(STATES + (0, 1, 2, 3))
                        if kind == 2
                        else rng.choice((0, 1, 2, 0x80))
                    ],
                ),
            )
        )
    # Mixed order: the mutant probe (the first batches) then covers every kind.
    rng.shuffle(result)
    return result


# (description, pattern, replacement) on the ASM text; each must match once
# and fail some case.
MUTANTS = (
    # move_display_text
    (
        "display arguments",
        r"(_move_display_text:\s+pop\s+bc\s+pop\s+)hl(\s+pop\s+)de",
        r"\1de\2hl",
    ),
    ("display SAN test", r"ret\s+nz(\s+ld\s+a,d)", r"ret z\1"),
    ("display null test", r"(ld\s+a,d\s+or\s+e\s+)ret\s+z", r"\1nop"),
    ("display empty test", r"(ld\s+a,\(de\)\s+or\s+a\s+)ret\s+z", r"\1nop"),
    ("display notation", r"(ld\s+a,\(de\)\s+or\s+a\s+ret\s+z\s+)ex\s+de,hl", r"\1nop"),
    # move_san_prepare
    (
        "prepare not SAN result",
        r"ld\s+l,0(\s+ld\s+a,\(_netchesszx_notation\))",
        r"ld l,1\1",
    ),
    (
        "prepare SAN test",
        r"(ld\s+l,0\s+ld\s+a,\(_netchesszx_notation\)\s+dec\s+a\s+ret\s+)nz",
        r"\1z",
    ),
    (
        "prepare arguments",
        r"(ret\s+nz\s+pop\s+bc\s+pop\s+)hl(\s+pop\s+)de",
        r"\1de\2hl",
    ),
    (
        "prepare argument order",
        r"push\s+de\s+push\s+hl(\s+call\s+_spectrum_board_move_san_base)",
        r"push hl\n    push de\1",
    ),
    ("prepare result zero", r"sub\s+1(\s+sbc\s+a,a\s+inc\s+a)", r"sub 2\1"),
    ("prepare result one", r"(sbc\s+a,a\s+)inc\s+a", r"\1nop"),
    # move_san_or_fallback
    (
        "fallback arguments",
        r"(_move_san_or_fallback:\s+pop\s+bc\s+pop\s+)hl(\s+pop\s+)de",
        r"\1de\2hl",
    ),
    (
        "fallback argument order",
        r"push\s+de\s+push\s+hl(\s+call\s+_move_san_prepare)",
        r"push hl\n    push de\1",
    ),
    ("fallback test", r"(pop\s+de\s+or\s+a\s+ret\s+)z", r"\1nz"),
    ("fallback san", r"(pop\s+de\s+or\s+a\s+ret\s+z\s+)ex\s+de,hl", r"\1nop"),
    # finish_applied_move: the display and the state
    ("san_ready test", r"jr\s+z,mvt_finish_check", "jr nz,mvt_finish_check"),
    ("san argument", r"DEFB\s+8\b", "DEFB 6"),
    (
        "san state",
        r"(call\s+_spectrum_board_san_append_suffix\s+)ld\s+\(ix\+10\),l",
        r"\1ld (ix+10),h",
    ),
    (
        "san display",
        r"(ld\s+\(ix\+10\),l\s+)pop\s+hl(\s+jr\s+mvt_finish_log)",
        r"\1pop de\2",
    ),
    (
        "check state",
        r"(call\s+_spectrum_board_check_state\s+)ld\s+\(ix\+10\),l",
        r"\1ld (ix+10),h",
    ),
    ("suffix state", r"(ld\s+a,l\s+)dec\s+a(\s+ld\s+c,a)", r"\1nop\2"),
    ("display argument", r"DEFB\s+11\b", "DEFB 9"),
    ("suffix range", r"cp\s+2(\s+jr\s+nc,mvt_finish_log)", r"cp 3\1"),
    ("suffix branch", r"jr\s+nc,mvt_finish_log", "jr c,mvt_finish_log"),
    (
        "suffix notation",
        r"(ld\s+a,\(_netchesszx_notation\)\s+dec\s+a\s+)jr\s+z,mvt_finish_log",
        r"\1jr nz,mvt_finish_log",
    ),
    ("suffix buffer", r"ld\s+hl,-7", "ld hl,-5"),
    ("suffix length", r"ld\s+b,5", "ld b,6"),
    ("suffix copy end", r"jr\s+z,mvt_finish_sign", "jr c,mvt_finish_sign"),
    (
        "suffix source",
        r"(ex\s+de,hl\s+)call\s+_netchesszx_asm_ld_hl_ix6(\s+ld\s+b,5)",
        r"\1call _netchesszx_asm_ld_hl_ix4\2",
    ),
    ("suffix kind", r"(mvt_finish_sign:\s+)ld\s+a,c", r"\1ld a,b"),
    ("suffix sign", r"xor\s+0x2b", "xor 0x2a"),
    ("suffix sign shift", r"rlca\s+rlca\s+rlca", "rlca\n    rlca"),
    ("suffix NUL", r"(inc\s+de\s+)xor\s+a(\s+ld\s+\(de\),a\s+pop\s+hl)", r"\1ld a,c\2"),
    ("logged display", r"(mvt_finish_log:\s+)push\s+hl", r"\1push de"),
    (
        "logged ply",
        r"(push\s+hl\s+)call\s+_netchesszx_asm_ld_hl_ix4(\s+push\s+hl\s+call\s+_spectrum_gui_add_move)",
        r"\1call _netchesszx_asm_ld_hl_ix6\2",
    ),
    # the move row and the notice
    ("row state", r"cp\s+2(\s+jr\s+nc,mvt_finish_notice)", r"cp 1\1"),
    ("row branch", r"jr\s+nc,mvt_finish_notice", "jr c,mvt_finish_notice"),
    ("row parity", r"bit\s+0,l", "bit 1,l"),
    (
        "row side",
        r"call\s+z,_spectrum_gui_prepare_move_row",
        "call nz,_spectrum_gui_prepare_move_row",
    ),
    ("notice turn", r"ld\s+a,\(ix\+13\)(\s+or\s+\(ix\+10\))", r"xor a\1"),
    ("notice state", r"(ld\s+a,\(ix\+13\)\s+or\s+)\(ix\+10\)", r"\1(ix+13)"),
    ("notice branch", r"jr\s+nz,mvt_finish_apply", "jr z,mvt_finish_apply"),
    ("notice message", r"ld\s+hl,0x0006", "ld hl,0x0007"),
    # the move applied
    (
        "journal move",
        r"call\s+_netchesszx_asm_ld_hl_ix6(\s+call\s+_spectrum_journal_after_move)",
        r"call _netchesszx_asm_ld_hl_ix4\1",
    ),
    ("move timer", r"call\s+_spectrum_app_move_timer_reset", "nop"),
    (
        "applied move",
        r"call\s+_netchesszx_asm_ld_hl_ix6(\s+call\s+_spectrum_gui_apply_move)",
        r"call _netchesszx_asm_ld_hl_ix4\1",
    ),
    # the verdict
    ("check state cleared", r"ld\s+\(hl\),0(\s+cp\s+2)", r"ld (hl),1\1"),
    ("turn range", r"cp\s+2(\s+jr\s+c,mvt_finish_turn)", r"cp 1\1"),
    ("turn branch", r"jr\s+c,mvt_finish_turn", "jr nc,mvt_finish_turn"),
    ("game over range", r"cp\s+4(\s+jr\s+c,mvt_finish_over)", r"cp 5\1"),
    ("game over branch", r"jr\s+c,mvt_finish_over", "jr nc,mvt_finish_over"),
    ("other state as NONE", r"(jr\s+c,mvt_finish_over\s+)xor\s+a", r"\1nop"),
    ("check state kept", r"(mvt_finish_turn:\s+)ld\s+\(hl\),a", r"\1nop"),
    ("notice turn byte", r"ld\s+l,\(ix\+13\)(\s+xor\s+1)", r"ld l,(ix+10)\1"),
    ("notice shown", r"xor\s+1(\s+and\s+l)", r"xor 0\1"),
    ("notice shown turn", r"(xor\s+1\s+)and\s+l", r"\1and 1"),
    ("recovery", r"call\s+_recovery_checkpoint", "nop"),
    (
        "turn cue",
        r"ld\s+l,\(ix\+10\)(\s+ld\s+a,\(ix\+13\)\s+or\s+a\s+mvt_finish_cue:)",
        r"ld l,(ix+13)\1",
    ),
    (
        "turn cue test",
        r"(ld\s+l,\(ix\+10\)\s+ld\s+a,\(ix\+13\)\s+)or\s+a(\s+mvt_finish_cue:)",
        r"\1or 1\2",
    ),
    ("cue condition", r"call\s+nz,_spectrum_audio_cue", "call z,_spectrum_audio_cue"),
    ("stalemate message", r"ld\s+hl,_msg_stalemate\b", "ld hl,_msg_stalemate+1"),
    ("stalemate bit", r"rra(\s+jr\s+c,mvt_finish_end)", r"rla\1"),
    ("mate or stalemate", r"jr\s+c,mvt_finish_end", "jr nc,mvt_finish_end"),
    ("won message", r"ld\s+hl,_msg_checkmate_won\b", "ld hl,_msg_checkmate_won+1"),
    (
        "won or lost turn",
        r"(ld\s+hl,_msg_checkmate_won\s+)ld\s+a,\(ix\+13\)",
        r"\1ld a,(ix+10)",
    ),
    (
        "won or lost",
        r"(ld\s+hl,_msg_checkmate_won\s+ld\s+a,\(ix\+13\)\s+or\s+a\s+)jr\s+z,mvt_finish_end",
        r"\1jr nz,mvt_finish_end",
    ),
    ("lost message", r"ld\s+hl,_msg_checkmate_lost\b", "ld hl,_msg_checkmate_lost+1"),
    ("mate cue", r"(ld\s+a,\(ix\+10\)\s+)ld\s+l,a(\s+xor\s+3)", r"\1ld l,3\2"),
    ("mate cue test", r"xor\s+3", "xor 2"),
)

FAMILY = Family(
    "move_text",
    "APP_MOVE_TEXT_ASM",
    ENTRIES,
    RETURNS,
    NATIVE,
    REFERENCE,
    mvt_harness,
    pair_stub_text(STUBS, ARGUMENTS, RESULTS),
    MUTANTS,
    BATCH,
    probe_batches=12,
    facts=False,
)


def main() -> int:
    return FAMILY.main(cases(random.Random(0x3B7D)))


if __name__ == "__main__":
    raise SystemExit(main())
