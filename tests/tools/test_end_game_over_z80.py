#!/usr/bin/env python3
"""Exercise the linked end-game dispatcher, state resets and ordered effects."""

import argparse
from pathlib import Path
import subprocess
import tempfile

from test_spectrum_asm_vectors import ROOT, required_tool, symbol_address


FIELDS = (
    "pending_local_ply",
    "takeback_pending_ply",
    "last_accepted_takeback_ply",
    "last_control_accept",
    "restore_rx_mask",
    "game_status_active",
    "game_over",
    "control_pending",
    "pending_local_move",
)
GLOBALS = (
    "local_turn",
    "game_check_state",
    "confirm_action",
    "takeback_snapshot_ply",
    "takeback_snapshot_local",
)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("build", type=Path)
    args = parser.parse_args()
    mapping = (args.build / "SHATRANJ.map").read_text()
    code = (args.build / "SHATRANJ_CODE.bin").read_bytes()

    def address(name):
        return symbol_address(mapping, "_" + name)

    origin = symbol_address(mapping, "__CODE_head")
    next_target = any(
        line.startswith("NETCHESSZX_NEXT ") for line in mapping.splitlines()
    )

    with tempfile.TemporaryDirectory(prefix="end-game-over-z80-") as directory:
        temp = Path(directory)
        # Compile layout/constants from the same headers, without guessed offsets.
        probe = temp / "layout.c"
        probe.write_text(
            '#include <stddef.h>\n#include "spectrum/session/state.h"\n'
            '#include "spectrum/session/identity.h"\n#include "spectrum/ui/log_contract.h"\n'
            '#include "spectrum/app/game_stats.h"\n'
            "const uint16_t layout[] = {sizeof(netchesszx_session_state_t),"
            "NETCHESSZX_LOWRAM_TURN_STATS_ADDR+TURN_STATS_UNDO,"
            "NETCHESSZX_CHAT_EVENT_SIDE_FLAG,NETCHESSZX_COLOR_WHITE,"
            "NETCHESSZX_COLOR_BLACK,CONTROL_PENDING_DRAW_SENT,"
            "CONTROL_PENDING_DRAW_WAIT,CONTROL_PENDING_DRAW_CANCEL,"
            + ",".join(
                f"offsetof(netchesszx_session_state_t,{field})" for field in FIELDS
            )
            + "};\n",
            encoding="ascii",
        )
        layout_file = temp / "layout.bin"
        compiled = subprocess.run(
            [
                required_tool("zcc"),
                "+zx",
                "-vn",
                "-clib=sdcc_iy",
                "--no-crt",
                *(
                    ["-DNETCHESSZX_NEXT", "-DNETCHESSZX_NEXT_BANKING"]
                    if next_target
                    else []
                ),
                "-Cl-r0x8000",
                f"-I{ROOT / 'src'}",
                str(probe),
                "-o",
                str(layout_file),
            ],
            cwd=temp,
            capture_output=True,
            text=True,
        )
        assert compiled.returncode == 0, compiled.stdout + compiled.stderr
        layout = layout_file.read_bytes()
        values = [
            int.from_bytes(layout[i : i + 2], "little")
            for i in range(0, len(layout), 2)
        ]
        size, result, flag, white, black, *rest = values
        local_draw, offsets = set(rest[:3]), dict(zip(FIELDS, rest[3:]))
        state = address("netchesszx_session_state")
        globals_ = [address(name) for name in GLOBALS]
        snapshot = (
            f"""
 ld hl,{state}
 ld bc,{size}
 call log_block
"""
            + "".join(f" ld a,({at})\n call log_a\n" for at in globals_[:3])
            + f"""
 ld hl,({globals_[3]})
 call log_hl
 ld a,({globals_[4]})
 call log_a
"""
        )
        harness = temp / "harness.asm"
        harness.write_text(
            f"""SECTION code_user
PUBLIC test_start,test_done,saved_sp,saved_ix,saved_iy,log_ptr
PUBLIC chat_stub,edit_stub,cursor_stub,timer_stub,status_stub,notice_stub,recovery_stub,stats_stub,mark_stub
test_start:
 di
 ld sp,0xff00
 ld ix,0x1234
 ld iy,0x5c3a
 ld hl,0x0100
 ld (log_ptr),hl
 xor a
 ld (pending),a
case_loop:
 ld hl,seed
 ld de,{state}
 ld bc,{size}
 ldir
 ld a,(pending)
 ld ({state + offsets["control_pending"]}),a
 ld a,0xa5
"""
            + "".join(f" ld ({at}),a\n" for at in globals_[:3])
            + f"""
 ld ({globals_[4]}),a
 ld hl,0xa5a5
 ld ({globals_[3]}),hl
 ld hl,0xabcd
 ld ({result}),hl
 ld hl,(message)
 push hl
 call {address("end_game_over")}
 pop bc
 ld a,(pending)
 inc a
 ld (pending),a
 jp nz,case_loop
 ld (saved_sp),sp
 ld (saved_ix),ix
 ld (saved_iy),iy
test_done: halt
log_a:
 push hl
 ld hl,(log_ptr)
 ld (hl),a
 inc hl
 ld (log_ptr),hl
 pop hl
 ret
log_hl:
 ld a,l
 call log_a
 ld a,h
 jp log_a
log_block:
 ld a,(hl)
 call log_a
 inc hl
 dec bc
 ld a,b
 or c
 jr nz,log_block
 ret
chat_stub:
 ld a,1
 call log_a
 ld hl,2
 add hl,sp
 ld a,(hl)
 call log_a
 inc hl
 ld e,(hl)
 inc hl
 ld d,(hl)
 ex de,hl
 call log_hl
 ld a,({state + offsets["control_pending"]})
 jp log_a
edit_stub: ld a,2
 jp log_a
cursor_stub: ld a,3
 jp log_a
timer_stub:
 ld a,4
 call log_a
{snapshot}
 ld hl,({result})
 jp log_hl
status_stub:
 ld a,5
 call log_a
 ld hl,({result})
 jp log_hl
notice_stub:
 ld a,6
 call log_a
 call log_hl
 ld hl,({result})
 jp log_hl
recovery_stub: ld a,7
 jp log_a
stats_stub:
 ld a,8
 call log_a
 ld hl,({result})
 jp log_hl
mark_stub:
 ld a,9
 call log_a
 ld a,l
 jp log_a
saved_sp: defw 0
saved_ix: defw 0
saved_iy: defw 0
log_ptr: defw 0
pending: defb 0
PUBLIC message
message: defw 0
seed: defs {size},0xa5
""",
            encoding="ascii",
        )
        binary = temp / "harness.bin"
        subprocess.run(
            [
                required_tool("z80asm"),
                "-b",
                "-m",
                "-r=16384",
                "-O=.",
                f"-o={binary.name}",
                str(harness),
            ],
            cwd=temp,
            check=True,
            capture_output=True,
        )
        symbols = binary.with_suffix(".map").read_text()

        def at(name):
            return symbol_address(symbols, name)

        base = bytearray(65536)
        base[origin : origin + len(code)] = code
        base[0x4000 : 0x4000 + len(binary.read_bytes())] = binary.read_bytes()
        # SOUND OFF: a 48K beeps the END cue for 25 ms, and 256 calls a run
        # would outlast the cycle budget; test_audio_cues.py covers the cue.
        base[address("netchesszx_audio_mute")] = 1
        for target, stub in (
            ("spectrum_gui_mark_last_move", "mark"),
            ("spectrum_gui_add_chat", "chat"),
            ("edit_stop_clear", "edit"),
            ("cursor_hide", "cursor"),
            ("spectrum_app_game_timer_stop", "timer"),
            ("status_show_endpoint", "status"),
            ("notify_error", "notice"),
            ("recovery_checkpoint", "recovery"),
            ("game_stats_refresh", "stats"),
        ):
            dest = address(target)
            base[dest : dest + 3] = b"\xc3" + at(stub + "_stub").to_bytes(2, "little")

        messages = {
            name: address(name)
            for name in (
                "msg_opponent_resign",
                "msg_resignation_lost",
                "msg_draw_agreed",
                "msg_checkmate_won",
                "msg_checkmate_lost",
                "msg_stalemate",
            )
        }
        messages["unknown"] = 0x4567
        for name in ("msg_opponent_resign", "msg_resignation_lost", "msg_draw_agreed"):
            alias = messages[name] ^ 0x100
            assert alias not in messages.values()
            messages[name + "_same_low_byte"] = alias
        source, dumped = temp / "input.bin", temp / "output.ram"
        count = 0
        for color in (white, black):
            for name, message in messages.items():
                ram = base.copy()
                ram[address("netchesszx_local_color")] = color
                ram[at("message") : at("message") + 2] = message.to_bytes(2, "little")
                source.write_bytes(ram)
                subprocess.run(
                    [
                        required_tool("z88dk-ticks"),
                        "-mz80n" if next_target else "-mz80",
                        "-l",
                        "0",
                        "-pc",
                        f"{at('test_start'):x}",
                        "-end",
                        f"{at('test_done'):x}",
                        "-counter",
                        "10000000",
                        "-output",
                        str(dumped),
                        str(source),
                    ],
                    check=True,
                    capture_output=True,
                )
                got = dumped.read_bytes()

                def word(pos):
                    return int.from_bytes(got[pos : pos + 2], "little")

                assert word(0x10006) == at("test_done"), (name, "did not return")
                assert [word(at("saved_" + reg)) for reg in ("sp", "ix", "iy")] == [
                    0xFF00,
                    0x1234,
                    0x5C3A,
                ], (name, "SP/IX/IY")
                expected = bytearray()
                for pending in range(256):
                    if name == "msg_stalemate":
                        expected += bytes((9, ord("=")))
                    elif name in (
                        "msg_opponent_resign",
                        "msg_resignation_lost",
                        "msg_draw_agreed",
                    ):
                        suffix = ord("=" if name == "msg_draw_agreed" else "$")
                        local = name == "msg_resignation_lost" or (
                            name == "msg_draw_agreed" and pending in local_draw
                        )
                        side = ord("W" if local == (color == white) else "B") | flag
                        expected += (
                            bytes((9, suffix, 1, side))
                            + message.to_bytes(2, "little")
                            + bytes((pending,))
                        )
                    final = bytearray([0xA5] * size)
                    for field in FIELDS:
                        start = offsets[field]
                        width = 2 if field.endswith("ply") else 1
                        final[start : start + width] = bytes(width)
                    final[offsets["game_over"]] = 1
                    expected += (
                        bytes((2, 3, 4)) + final + bytes(6) + bytes.fromhex("cdab")
                    )
                    expected += (
                        bytes((5, 0xCD, 0xAB, 6)) + message.to_bytes(2, "little") * 2
                    )
                    expected += bytes((7, 8)) + message.to_bytes(2, "little")
                assert len(expected) + 0x100 < 0x3F00, (
                    "log overlaps permanent Next data"
                )
                actual = got[0x100 : word(at("log_ptr"))]
                assert actual == expected, (
                    name,
                    color,
                    next(
                        (
                            (
                                i,
                                actual[max(0, i - 5) : i + 8].hex(),
                                expected[max(0, i - 5) : i + 8].hex(),
                            )
                            for i, (a, b) in enumerate(zip(actual, expected))
                            if a != b
                        ),
                        ("length", len(actual), len(expected)),
                    ),
                )
                count += 256
        print(
            f"end-game linked Z80 ok: {count} vectors, both colors, all pending bytes"
        )


if __name__ == "__main__":
    main()
