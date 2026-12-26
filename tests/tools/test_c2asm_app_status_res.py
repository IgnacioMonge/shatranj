#!/usr/bin/env python3
"""Compare the game status and turn ports of src/spectrum/app/app.c, C and ASM.

app.c is compiled with the production resident flags twice: with the
hand-written Z80 of status_refresh_game(), turn_set_notice() and
local_controls_reset() (APP_STATUS_ASM=1, plus the app_submit_game_ply()
and app_submit_game_active() accessors they read the session through,
linked as real code and left out of the ASM size) and with their C
reference (APP_STATUS_ASM=0). Both run under the harness of c2asm_calls.Family.
Every callee is a stub that logs, in call order, its index, its arguments
and the variables (the session state, status_phase_current,
game_check_state and local_turn), with the text behind a text argument,
and returns with the registers and flags scrambled;
after each call a scripted variable may change, so a read moved across a
call shows up. A case passes when both logs, the final state, SP, IX and IY
match, no logged callee sees a deeper stack under the ASM (per call), and
the ASM reaches no deeper overall (0xA5 sentinels).

The turn-label modes and the check state that GAME_TURN_LABEL_SHOW() names
are game tokens app.c may not name, so no typedef pins them: the cases
below do, with every parity and check-state pair (check states 0, 1, 2,
0x80 and 0xFF; plies 0, 1, 0x0100, 0x0101, 0xFFFE and 0xFFFF).

A second pass marks every label and conditional branch of both versions;
every marker must be reached. A C-against-C run checks the harness first.
Seeded mutants of the ASM must each fail some case; a mutant that does not
assemble aborts the run.
"""

from __future__ import annotations

import random
import re

from c2asm_calls import Family, Layout, pair_harness, pair_stub_text

ENTRIES = ("status_refresh_game", "turn_set_notice", "local_controls_reset")
REFRESH, TURN, RESET = range(3)
# status_refresh_game() stays a C game-active test in front of the ASM body;
# the accessors come last so their bytes can be taken off the ASM size.
ACCESSOR = "app_submit_game_ply"
ACCESSOR_ACTIVE = "app_submit_game_active"
NATIVE = ("status_refresh_active",) + ENTRIES + (ACCESSOR, ACCESSOR_ACTIVE)
RETURNS = (0, 0, 0)
STATE_SIZE = 16
LAYOUT = Layout(
    variables=(
        ("_netchesszx_session_state", STATE_SIZE),
        ("_status_phase_current", 1),
        ("_game_check_state", 1),
        ("_local_turn", 1),
    ),
    args=2,
    li=0,
    data=0,
    queue=1,
    mut_pairs=9,
)
# Variable offsets: the game ply, game_status_active, then the app bytes.
PLY_LOW, PLY_HIGH, ACTIVE = 0, 1, 11
STATUS, CHECK, LOCAL = STATE_SIZE, STATE_SIZE + 1, STATE_SIZE + 2
BATCH = 100

STUBS = (
    ("_status_show_phase", "L", "v"),
    ("_spectrum_gui_set_turn_label", "L", "v"),
    ("_cursor_hide", "", "v"),
    ("_cursor_show", "", "v"),
    ("_cursor_reset_default_square", "", "v"),
    ("_notify_info", "TEXT", "v"),
    ("_spectrum_gui_notify_msg", "HL", "v"),
    ("_edit_stop_clear", "", "v"),
    ("_spectrum_input_flush_until_release", "", "v"),
    ("_cursor_home", "HL", "v"),
)
ARGUMENTS = {
    "": "",
    "L": "    ld a,l\n    call log_a\n",
    "HL": "    call log_hl\n",
    "TEXT": "    call log_str\n",
}
RESULTS = {"v": "    jp scramble\n"}


def status_harness(cover: bool, entries) -> str:
    return pair_harness(
        LAYOUT,
        cover,
        entries,
        RETURNS,
        BATCH,
        log_size=700,
        depth_size=64,
        frame_size=2,
        extra="",
    )


class StatusFamily(Family):
    """The ASM size and branch count without the linked accessors."""

    ACCESSOR_BYTES = 8

    def run_target(self, label, defines, native, reference, inputs, tmp):
        body = native[native.index(f"_{ACCESSOR}:") :]
        assert re.fullmatch(
            rf"_{ACCESSOR}:\s+ld\s+hl,\s*\(_netchesszx_session_state\)\s+ret\s+"
            rf"_{ACCESSOR_ACTIVE}:\s+ld\s+hl,\s*"
            rf"\(_netchesszx_session_state\s*\+\s*{ACTIVE}\)\s+ret\s*",
            body,
        ), (label, "accessor body changed", body)
        branches, markers, asm_size, c_size = super().run_target(
            label, defines, native, reference, inputs, tmp
        )
        # Their entry labels are two markers.
        return branches - 2, markers, asm_size - self.ACCESSOR_BYTES, c_size


# --- Cases -------------------------------------------------------------------

PLIES = (0, 1, 2, 0x0100, 0x0101, 0xFFFE, 0xFFFF)
CHECKS = (0, 1, 2, 0x80, 0xFF)
ACTIVES = (0, 1, 0x80)
TARGETS_MUT = (PLY_LOW, PLY_HIGH, ACTIVE, STATUS, CHECK, LOCAL)
FLAGS = (0, 1, 2, 0x80, 0xFF)
MUT_VALUES = (0x01, 0x80, 0xFF, 0x04)


def mutations(rng: random.Random) -> list[tuple[int, int, int]]:
    if rng.random() < 0.4:
        return []
    return [
        (call, rng.choice(TARGETS_MUT), rng.choice(MUT_VALUES))
        for call in range(LAYOUT.mut_pairs)
        if rng.random() < 0.3
    ]


def state(rng: random.Random, ply, active) -> int:
    data = bytearray(rng.randrange(256) for _ in range(STATE_SIZE))
    data[0:2] = ply.to_bytes(2, "little")
    data[ACTIVE] = active
    return int.from_bytes(data, "little")


def case(
    rng,
    ply=None,
    active=None,
    status=None,
    check=None,
    mut=None,
    kind=REFRESH,
    low=None,
    args=None,
) -> bytes:
    """low: the L of a fastcall entry; args: the HL of turn_set_notice()."""
    hl = rng.randrange(65536)
    if kind == TURN and args is not None:
        hl = int.from_bytes(args, "little")
    if low is not None:
        hl = (hl & 0xFF00) | low
    return LAYOUT.record(
        kind,
        hl,
        bytes(rng.randrange(256) for _ in range(LAYOUT.args)) if args is None else args,
        {
            "_local_turn": rng.randrange(256),
            "_netchesszx_session_state": state(
                rng,
                rng.choice(PLIES) if ply is None else ply,
                rng.choice(ACTIVES) if active is None else active,
            ),
            "_status_phase_current": rng.randrange(256) if status is None else status,
            "_game_check_state": rng.choice(CHECKS) if check is None else check,
        },
        queue=b"\0",
        mut=mutations(rng) if mut is None else mut,
    )


def directed(rng: random.Random) -> list[tuple[str, bytes]]:
    out = []
    # Every phase with and without the stale bit and other high bits, game
    # active or not.
    for active in ACTIVES:
        for phase in range(8):
            for high in (0x00, 0x80, 0x38, 0xB8, 0x40, 0xC0):
                out.append(
                    (
                        f"refresh a{active} status {phase | high:02x}",
                        case(rng, active=active, status=phase | high, mut=[]),
                    )
                )
    # The turn label: every parity and check-state pair, phase repainted or not.
    for ply in (0, 1, 0x0100, 0x0101, 0xFFFE, 0xFFFF):
        for check in CHECKS:
            for status in (0x04, 0x84, 0x03):
                out.append(
                    (
                        f"label p{ply:x} c{check:x} s{status:x}",
                        case(rng, ply=ply, active=1, check=check, status=status, mut=[]),
                    )
                )
    # The ply and the check state are read after status_show_phase().
    for target in (PLY_LOW, PLY_HIGH, CHECK, ACTIVE, STATUS):
        for value in MUT_VALUES:
            out.append(
                (
                    f"refresh mutate v{target} x{value:x}",
                    case(rng, active=1, status=0x03, mut=[(0, target, value)]),
                )
            )
    # turn_set_notice(): every pair of flag classes, game active or not,
    # status repainted or not.
    for local in FLAGS:
        for show in FLAGS:
            for active in ACTIVES:
                for status in (0x04, 0x03, 0x84):
                    out.append(
                        (
                            f"turn l{local:x} n{show:x} a{active:x} s{status:x}",
                            case(
                                rng,
                                kind=TURN,
                                args=bytes((local, show)),
                                active=active,
                                status=status,
                                mut=[],
                            ),
                        )
                    )
    # local_controls_reset(): every flag class, game active or not.
    for local in FLAGS:
        for active in ACTIVES:
            for status in (0x04, 0x03, 0x84):
                for check in (0, 1):
                    out.append(
                        (
                            f"reset l{local:x} a{active:x} s{status:x} c{check}",
                            case(
                                rng,
                                kind=RESET,
                                low=local,
                                active=active,
                                status=status,
                                check=check,
                                mut=[],
                            ),
                        )
                    )
    # A variable changed after each call in turn: a read or a store moved
    # across a call shows up.
    for call in range(LAYOUT.mut_pairs):
        for target in TARGETS_MUT:
            for value in (0x01, 0xFF):
                for local in (0, 1):
                    out.append(
                        (
                            f"turn mutate c{call} v{target} l{local}",
                            case(
                                rng,
                                kind=TURN,
                                args=bytes((local, 1)),
                                active=rng.choice((0, 1)),
                                status=0x03,
                                mut=[(call, target, value)],
                            ),
                        )
                    )
                    out.append(
                        (
                            f"reset mutate c{call} v{target} l{local}",
                            case(
                                rng,
                                kind=RESET,
                                low=local,
                                active=rng.choice((0, 1)),
                                status=0x03,
                                mut=[(call, target, value)],
                            ),
                        )
                    )
    return out


def cases(rng: random.Random) -> list[tuple[str, bytes]]:
    result = directed(rng)
    for n in range(1500):
        result.append((f"random-{n}", case(rng)))
    for n in range(1500):
        kind = rng.choice((TURN, RESET))
        result.append(
            (
                f"random-turn-{n}",
                case(
                    rng,
                    kind=kind,
                    low=rng.choice(FLAGS),
                    args=bytes((rng.choice(FLAGS), rng.choice(FLAGS))),
                ),
            )
        )
    # Mixed order: the mutant probe (the first batches) then covers every kind.
    rng.shuffle(result)
    return result


# (description, pattern, replacement) on the ASM text; each must match once
# and fail some case.
MUTANTS = (
    ("active test", r"jp\s+NZ,_status_refresh_active", "jp Z,_status_refresh_active"),
    ("phase mask", r"and\s+0x87", "and 0x07"),
    ("phase GAME", r"cp\s+4", "cp 3"),
    ("phase argument", r"ld\s+l,4", "ld l,3"),
    ("repaint test", r"call\s+nz,_status_show_phase", "call z,_status_show_phase"),
    ("ply byte", r"(call\s+_app_submit_game_ply\s+)ld\s+a,l", r"\1ld a,h"),
    ("ply bit", r"and\s+1(\s+ld\s+l,a)", r"and 3\1"),
    ("check state", r"(ld\s+a,\(_game_check_state\)\s+)dec\s+a", r"\1sub 2"),
    ("check branch", r"jr\s+nz,ast_label", "jr z,ast_label"),
    ("check mode", r"set\s+1,l", "set 0,l"),
    (
        "turn argument bytes",
        r"(_turn_set_notice:\s+)ex\s+de,hl",
        r"\1ld e,h\n ld d,l",
    ),
    ("turn hide", r"push\s+de\s+call\s+_cursor_hide\s+pop\s+de", ""),
    ("turn local test", r"jr\s+z,atn_remote", "jr nz,atn_remote"),
    (
        "turn local flag",
        r"inc\s+e\s+dec\s+e(\s+jr\s+z,atn_remote)",
        r"inc d\n dec d\1",
    ),
    (
        "turn store order",
        r"(call\s+_cursor_reset_default_square\s+)(ld\s+hl,_local_turn\s+ld\s+\(hl\),1\s+)",
        r"\2\1",
    ),
    ("turn local value", r"ld\s+\(hl\),1", "ld (hl),0"),
    (
        "turn refresh order",
        r"(ld\s+\(hl\),1\s+)(call\s+_status_refresh_game\s+)",
        r"\2\1",
    ),
    (
        "turn notice test",
        r"(ld\s+hl,atn_your_turn\s+call\s+)nz(,_notify_info)",
        r"\1z\2",
    ),
    ("turn notice text", r'"Your turn"', '"Your turm"'),
    ("turn cursor show", r"jp\s+_cursor_show", "ret"),
    ("remote value", r"xor\s+a(\s+ld\s+\(_local_turn\),a)", r"ld a,1\1"),
    (
        "remote refresh",
        r"(ld\s+\(_local_turn\),a\s+)push\s+de\s+call\s+_status_refresh_game\s+pop\s+de",
        r"\1",
    ),
    ("remote notice test", r"ret\s+z(\s+ld\s+hl,0x0006)", r"ret nz\1"),
    ("remote message", r"ld\s+hl,0x0006", "ld hl,0x0106"),
    (
        "reset call order",
        r"(call\s+_edit_stop_clear\s+)(call\s+_spectrum_input_flush_until_release\s+)",
        r"\2\1",
    ),
    ("reset home cell", r"ld\s+hl,0x0406", "ld hl,0x0604"),
    (
        "reset home order",
        r"(ld\s+hl,0x0406\s+call\s+_cursor_home\s+)(pop\s+de\s+ld\s+d,1\s+inc\s+e\s+dec\s+e\s+jr\s+nz,atn_set\s+)",
        r"\2\1",
    ),
    ("reset notice flag", r"ld\s+d,1", "ld d,0"),
    ("reset local test", r"jr\s+nz,atn_set", "jr z,atn_set"),
    ("reset active", r"ld\s+d,l(\s+jr\s+atn_remote)", r"ld d,1\1"),
)

FAMILY = StatusFamily(
    "status",
    "APP_STATUS_ASM",
    ENTRIES,
    RETURNS,
    NATIVE,
    ENTRIES,
    status_harness,
    pair_stub_text(STUBS, ARGUMENTS, RESULTS),
    MUTANTS,
    BATCH,
    probe_batches=16,
    facts=False,
)


def main() -> int:
    return FAMILY.main(cases(random.Random(0x57A7)))


if __name__ == "__main__":
    raise SystemExit(main())
