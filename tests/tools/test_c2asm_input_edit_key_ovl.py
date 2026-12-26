#!/usr/bin/env python3
"""Run input_edit_key_ovl (src/spectrum/overlay/input_edit_ovl.c) as the
hand-written Z80 of Classic and Next and as its C (INPUT_EDIT_KEY_ASM=0):
every key code 0-255 on each editor state of STATES (empty, mid, full, cursor
at both ends, NOTE prompt, promotion preview, history empty and full, About
page shown). The C helpers both builds share (edit_draw_cell, edit_set_text,
promotion_render, ...) run as compiled; the resident renderers and editor
helpers are stubs that log their call and scramble the registers. Both builds
must return 1, leave the same editor state, buffer, history and context, and
make the same calls in the same order. The ASM may not reach deeper into the
stack than the C (sentinel page). A copy of the ASM with a marker after each
label and conditional branch must reach every marker, and seeded mutants of
the ASM must each fail some case."""

from __future__ import annotations

import re
import tempfile
from pathlib import Path

from c2asm_calls import instrument, seen
from c2asm_vectors import (
    INTERPRETER,
    LOG_ADDR,
    SPXN_TARGETS,
    compile_module,
    link_and_run,
)
from asm_harness import (
    ROOT,
    execute_vector,
    required_tool,
    symbol_address,
)

SOURCE = ROOT / "src/spectrum/overlay/input_edit_ovl.c"
LOWRAM = (ROOT / "src/spectrum/lowram_map.h").read_text(encoding="utf-8")


def lowram(name: str) -> int:
    return int(re.search(rf"#define {name} (0x[0-9a-fA-F]+)", LOWRAM).group(1), 16)


INPUT_ADDR = lowram("NETCHESSZX_LOWRAM_LOCAL_INPUT_ADDR")
INPUT_SIZE = lowram("NETCHESSZX_LOWRAM_LOCAL_INPUT_SIZE")
HISTORY_ADDR = lowram("NETCHESSZX_LOWRAM_INPUT_HISTORY_ADDR")
HISTORY_SIZE = lowram("NETCHESSZX_LOWRAM_INPUT_HISTORY_SIZE")
SLOT = HISTORY_SIZE // 2
NONE = 0xFF
PROMPT = "COMMENT: "
STACK_LOW = 0xFE00  # sentinel page under the harness stack
SCRIPT_SIZE = 1024
LOG_BUDGET = 0xFE00 - LOG_ADDR - 512
COVER_BYTES = 256
# Call tags and their payload: render_input_cell / render_square spec,
# render_input HL, note_counter, notify_persistent text, floor, max_len.
TAGS = {
    ord("C"): 3,
    ord("Q"): 3,
    ord("I"): 2,
    ord("N"): 0,
    ord("P"): 29,
    ord("F"): 0,
    ord("X"): 0,
}
TAIL = 6 + INPUT_SIZE + 4  # return, five variables, buffer, two diffs, stack mark

# (mode, text, cursor, history count, history pos, About shown, board flipped)
FULL = "".join(chr(ord("A") + i % 26) for i in range(INPUT_SIZE - 1))
STATES = (
    (1, "", 0, 0, NONE, 0, 0),
    (1, "hello world", 11, 2, NONE, 0, 0),
    (1, "hello world", 0, 1, 0, 0, 0),
    (1, "hello world", 5, 2, 1, 0, 0),
    (1, "hello world", 5, 2, 0, 0, 0),
    (1, FULL, len(FULL), 2, 0, 0, 0),
    (1, FULL, 0, 2, NONE, 0, 0),
    (1, FULL, 21, 1, 0, 0, 0),
    (1, FULL[:-1], 20, 1, NONE, 0, 0),
    (1, "a", 1, 2, 1, 0, 0),
    (0, "abc", 3, 1, NONE, 0, 0),
    (3, PROMPT, 9, 2, NONE, 0, 0),
    (3, PROMPT + "abc", 9, 2, NONE, 0, 0),
    (3, PROMPT + "x" * 32, 20, 2, NONE, 0, 0),
    (3, PROMPT + "y" * 31, 40, 1, NONE, 0, 0),
    (2, "e7e8q", 0, 2, NONE, 0, 0),
    (2, "d2d1r", 3, 0, NONE, 0, 1),
    (1, "hello world", 6, 2, 1, 1, 0),
    (0, "abc", 1, 2, NONE, 1, 0),
)
HISTORY = ("e2e4 first slot", "Nf3 then a long chat line here!")
PROBE_KEYS = (
    8,
    0x81,
    0x82,
    0x83,
    0x84,
    0x88,
    0x89,
    0x90,
    ord("a"),
    ord(" "),
    0x7E,
    0x7F,
    0x1F,
    0x85,
)

OPS = r"""
op_table:
    DEFW op_keys
    DEFW op_cover

; DEFB state, first key, key count (0 = 256)
op_keys:
    call fetch
    ld e, a
    ld d, 0
    ld hl, state_table
    add hl, de
    add hl, de
    ld a, (hl)
    inc hl
    ld h, (hl)
    ld l, a
    ld (state_ptr), hl
    call fetch
    ld (next_key), a
    call fetch
    ld (keys_left), a
key_loop:
    ld hl, (state_ptr)
    ld a, (hl)
    ld (_local_input_mode), a
    inc hl
    ld a, (hl)
    ld (_local_input_len), a
    inc hl
    ld a, (hl)
    ld (_local_input_cursor), a
    inc hl
    ld a, (hl)
    ld (_input_history_count), a
    inc hl
    ld a, (hl)
    ld (_input_history_pos), a
    inc hl
    ld a, (hl)
    ld (_spectrum_gui_about_visible_state), a
    inc hl
    ld a, (hl)
    ld (_spectrum_board_view_flipped), a
    inc hl
    ld de, INPUT_ADDR       ; buffer and history are contiguous
    ld bc, INPUT_SIZE + HISTORY_SIZE
    ldir
    ld a, (next_key)
    ld (ctx), a
    ld hl, ctx
    ld de, ctx_copy
    ld bc, 8
    ldir
    ld hl, STACK_LOW
    ld b, 0
seed_stack:
    ld (hl), 0xa5
    inc hl
    djnz seed_stack
    ld hl, ctx
    ld bc, 0x5555
    ld de, 0x6666
    ld a, 0x77
    call _input_edit_key_ovl
    ld a, l
    ld (ret_l), a
    ld hl, STACK_LOW
scan_stack:
    ld a, (hl)
    cp 0xa5
    jr nz, scanned
    inc l
    jr nz, scan_stack
scanned:
    ld (stack_mark), hl
    call check_ixiy
    ld a, 'E'
    call log_a
    ld a, (ret_l)
    call log_a
    ld a, (_local_input_len)
    call log_a
    ld a, (_local_input_cursor)
    call log_a
    ld a, (_local_input_mode)
    call log_a
    ld a, (_input_history_count)
    call log_a
    ld a, (_input_history_pos)
    call log_a
    ld hl, INPUT_ADDR
    ld b, INPUT_SIZE
    call log_block
    ld hl, ctx              ; the context must come back unchanged
    ld de, ctx_copy
    ld b, 8
    call diff_block
    ld hl, (state_ptr)      ; and the history (read only here)
    ld de, 7 + INPUT_SIZE
    add hl, de
    ex de, hl
    ld hl, HISTORY_ADDR
    ld b, HISTORY_SIZE
    call diff_block
    ld hl, (stack_mark)
    call log_hl
    ld hl, next_key
    inc (hl)
    ld hl, keys_left
    dec (hl)
    jp nz, key_loop
    jp next_op

; Log the OR of (HL) xor (DE) over B bytes.
diff_block:
    ld c, 0
diff_loop:
    ld a, (de)
    xor (hl)
    or c
    ld c, a
    inc hl
    inc de
    djnz diff_loop
    ld a, c
    jp log_a

op_cover:
    ld a, 'V'
    call log_a
    ld hl, cover
    ld b, COVER_BYTES
    call log_block
    jp next_op

; Resident stubs: log the call and return with every register changed.
_spectrum_render_input_cell:
    ld a, 'C'
    jr stub_spec
_spectrum_render_square:
    ld a, 'Q'
stub_spec:
    call log_a
    ld b, 3
    call log_block
    jr stub_trash
_spectrum_render_input:
    ld a, 'I'
    call log_a
    call log_hl
    jr stub_trash
_spectrum_editor_note_counter:
    ld a, 'N'
    call log_a
    jr stub_trash
_spectrum_gui_notify_persistent:
    ld a, 'P'
    call log_a
    ld b, 29
    call log_block
stub_trash:
    ld hl, 0xdead
    ld d, h
    ld e, l
    ld b, h
    ld c, l
    xor a
    ret
; asm/spectrum/editor_state.asm: max_len 41 in NOTE (mode 3), else 42;
; floor 9 in NOTE, else 0. Result in L, the rest scrambled.
_spectrum_editor_max_len:
    ld a, 'X'
    call log_a
    ld hl, 41 * 256 + 42
    jr stub_mode
_spectrum_editor_floor:
    ld a, 'F'
    call log_a
    ld hl, 9 * 256
stub_mode:
    ld a, (_local_input_mode)
    cp 3
    jr nz, stub_mode_set
    ld l, h
stub_mode_set:
    ld h, 0xde
    ld bc, 0xdead
    ld de, 0xbeef
    ld a, 0x5a
    scf
    ret

; Editor variables, apart and out of their resident order.
_local_input_cursor: DEFB 0
    DEFB 0x99
_input_history_pos: DEFB 0
_local_input_mode: DEFB 0
    DEFB 0x99
_local_input_len: DEFB 0
_input_history_count: DEFB 0
_spectrum_gui_about_visible_state: DEFB 0
_spectrum_board_view_flipped: DEFB 0
ctx: DEFB 0, 0x11, 0x22, 0x33, 0x44, 0x55, 0x66, 0x77
ctx_copy: DEFS 8
ret_l: DEFB 0
stack_mark: DEFW 0
state_ptr: DEFW 0
next_key: DEFB 0
keys_left: DEFB 0
PUBLIC cover
cover: DEFS COVER_BYTES
"""

# (pattern, replacement) inside input_edit_key_ovl's body: each mutant must
# change some record.
MUTANTS = (
    (r"(cp\s+)0x90", r"\g<1>0x91"),
    (r"(iek_promotion:\s+ld\s+a,)2", r"\g<1>3"),
    (r"(ld\s+a,)5", r"\g<1>4"),
    (
        r"(ld\s+a,)0xff(\s+ld\s+\(_input_history_pos\),a\s+ld\s+hl,iek_promotion_text)",
        r"\g<1>0xfe\2",
    ),
    (r"(ld\s+hl,iek_promotion_text)", r"\1+1"),
    (r"(iek_preview:\s+sub\s+)0x81", r"\g<1>0x80"),
    (r"(cp\s+)4(\s+ret\s+nc)", r"\g<1>5\2"),
    (r"(sbc\s+a,a\s+add\s+a,a\s+)cpl", r"\1neg"),
    (r"(and\s+)3", r"\g<1>7"),
    (r"(ld\s+\(\s*0x5eb2\s+\+ )4", r"\g<1>5"),
    (r'"qrbn"', r'"qrnb"'),
    (r"(ld\s+a,\(_local_input_mode\)\s+cp\s+)2", r"\g<1>3"),
    (r"(cp\s+)8(\s+jr\s+z,iek_backspace)", r"\g<1>9\2"),
    (r"(sub\s+)0x81(\s+jr\s+z,iek_up)", r"\g<1>0x80\2"),
    (r"(jr\s+z,)iek_down", r"\1iek_up"),
    (r"(jr\s+z,)iek_left", r"\1iek_home"),
    (r"(jr\s+z,)iek_right", r"\1iek_end"),
    (r"(sub\s+)4(\s+jr\s+z,iek_home)", r"\g<1>5\2"),
    (r"(jr\s+z,)iek_end", r"\1iek_right"),
    (r"(cp\s+)32", r"\g<1>33"),
    (r"(cp\s+)127", r"\g<1>126"),
    (r"(cp\s+l\s+ret\s+)nc", r"\1c"),
    (r"(ld\s+hl,_local_input_len\s+)inc(\s+\(hl\))", r"\1dec\2"),
    (r"(ld\s+c,a\s+)inc(\s+c)", r"\1dec\2"),
    (
        r"(ld\s+hl,\s*)0x5eb2(\s+add\s+hl,de\s+ld\s+d,h\s+ld\s+e,l\s+inc\s+de)",
        r"\g<1>0x5eb3\2",
    ),
    (r"(ld\s+a,)d(\s+ld\s+e,b)", r"\1e\2"),
    (r"(lddr\s+ld\s+)\(de\)", r"\1(hl)"),
    (r"(jr\s+)iek_reset_redraw", r"\1iek_redraw"),
    (r"(cp\s+l\s+)ret\s+z(\s+ret\s+c)", r"\1nop\2"),
    (r"(ret\s+c\s+)dec(\s+a\s+jr)", r"\1inc\2"),
    (r"(ret\s+nc\s+)inc(\s+a\s+jr)", r"\1dec\2"),
    (r"(iek_home:\s+call\s+_spectrum_editor_floor\s+ld\s+a,)l", r"\1h"),
    (r"(iek_end:\s+ld\s+a,\()_local_input_len", r"\1_local_input_cursor"),
    (
        r"(iek_cursor_to:\s+ld\s+hl,_local_input_cursor\s+cp\s+\(hl\)\s+)ret\s+z",
        r"\1nop",
    ),
    (r"(ld\s+b,)c(\s+jr\s+iek_redraw)", r"\1a\2"),
    (r"(cp\s+\(hl\)\s+)ret\s+nc(\s+dec\s+\(hl\))", r"\1nop\2"),
    (
        r"(ld\s+hl,\s*)0x5eb2(\s+add\s+hl,de\s+ld\s+d,h\s+ld\s+e,l\s+inc\s+hl)",
        r"\g<1>0x5eb1\2",
    ),
    (r"(ld\s+e,l\s+)inc(\s+hl\s+iek_shift_down:)", r"\1dec\2"),
    (r"(or\s+a\s+jr\s+)nz(,iek_shift_down)", r"\1z\2"),
    (r"(ld\s+b,\(hl\)\s+)dec(\s+\(hl\))", r"\1inc\2"),
    (r"(iek_reset_redraw:\s+ld\s+a,)0xff", r"\g<1>0xfe"),
    (r"(iek_redraw:\s+push\s+bc\s+ld\s+b,)0", r"\g<1>1"),
    (r"(cp\s+b\s+jr\s+)c", r"\1z"),
    (r"(jp\s+)_edit_cursor_show", r"\1_spectrum_editor_note_counter"),
    (r"(inc\s+a\s+)ret\s+z(\s+dec\s+\(hl\))", r"\1nop\2"),
    (r"(dec\s+a\s+jr\s+)nz(,iek_slot)", r"\1z\2"),
    (r"(ld\s+hl,)iek_empty", r"\1iek_pieces"),
    (r"(ld\s+a,\(_input_history_count\)\s+or\s+a\s+)ret\s+z", r"\1nop"),
    (r"(cp\s+)3\b", r"\g<1>4"),
    (r"(cp\s+c\s+jr\s+)nc", r"\1c"),
    (r"(iek_slot:\s+ld\s+a,\(_input_history_count\)\s+)dec\s+a", r"\1nop"),
    (r"add\s+hl,hl\s+add\s+hl,hl", "add hl,hl"),
    (r"(ld\s+de,\s*)0x5edd", r"\g<1>0x5ede"),
)


def state_bytes(state: tuple) -> bytes:
    mode, text, cursor, count, pos, about, flipped = state
    buffer = text.encode("ascii") + b"\0"
    buffer += bytes(0xC0 + i for i in range(INPUT_SIZE - len(buffer)))
    history = b""
    for line in HISTORY:
        slot = line.encode("ascii") + b"\0"
        history += slot + b"*" * (SLOT - len(slot))
    return (
        bytes((mode, len(text), cursor, count, pos, about, flipped)) + buffer + history
    )


def bound(state: tuple, key: int) -> int:
    """Log bytes one case can write at most."""
    redraw = (
        4 * (len(state[1]) - state[2] + 3) + 2 if key == 8 or 32 <= key < 127 else 0
    )
    return 1 + TAIL + 40 + redraw


def cases() -> list[tuple[int, int]]:
    """Probe keys on every state first (mutants usually die there), then
    every key on every state."""
    probe = [(s, k) for s in range(len(STATES)) for k in PROBE_KEYS]
    return probe + [(s, k) for s in range(len(STATES)) for k in range(256)]


def scripts(all_cases: list[tuple[int, int]], cover: bool) -> list[bytes]:
    runs, current, size = [], [], 0
    for case in all_cases:
        cost = bound(STATES[case[0]], case[1])
        if current and size + cost > LOG_BUDGET:
            runs.append(current)
            current, size = [], 0
        current.append(case)
        size += cost
    runs.append(current)
    out = []
    for run in runs:
        script, start = bytearray(), 0
        while start < len(run):
            state, first = run[start]
            end = start + 1
            while end < len(run) and run[end] == (state, first + end - start):
                end += 1
            script += bytes((1, state, first, (end - start) & 0xFF))
            start = end
        script += bytes((2,)) if cover else b""
        script += b"\0"
        assert len(script) <= SCRIPT_SIZE
        out.append(bytes(script))
    return out


def harness(script: bytes) -> str:
    table = "state_table:\n" + "".join(
        f"    DEFW state{i}\n" for i in range(len(STATES))
    )
    table += "".join(
        f"state{i}:\n    DEFB {', '.join(str(b) for b in state_bytes(s))}\n"
        for i, s in enumerate(STATES)
    )
    pad = SCRIPT_SIZE - len(script)
    return (
        f"LOG_ADDR EQU 0x{LOG_ADDR:04x}\nSTACK_LOW EQU 0x{STACK_LOW:04x}\n"
        f"INPUT_ADDR EQU 0x{INPUT_ADDR:04x}\nINPUT_SIZE EQU {INPUT_SIZE}\n"
        f"HISTORY_ADDR EQU 0x{HISTORY_ADDR:04x}\nHISTORY_SIZE EQU {HISTORY_SIZE}\n"
        f"COVER_BYTES EQU {COVER_BYTES}\n"
        + INTERPRETER
        + OPS
        + table
        + "script:\n    DEFB "
        + ", ".join(str(b) for b in script)
        + f"\n    DEFS {pad}\n"
    )


def records(log: bytes) -> tuple[list[tuple[bytes, bytes, int]], bytes]:
    """Per case: calls, state after the call, lowest stack address; and the
    marker dump of a coverage run."""
    out, pos = [], 0
    while pos < len(log) and log[pos] != ord("V"):
        start = pos
        while log[pos] != ord("E"):
            pos += 1 + TAGS[log[pos]]
        tail = log[pos + 1 : pos + 1 + TAIL]
        assert len(tail) == TAIL, pos
        out.append((log[start:pos], tail[:-2], int.from_bytes(tail[-2:], "little")))
        pos += 1 + TAIL
    return out, log[pos + 1 :]


class Build:
    """One linked build; later scripts patch its script and rerun it."""

    def __init__(self, tmp: Path, name: str, module: str, first: bytes):
        self.binary = tmp / f"{name}.bin"
        self.first = link_and_run(
            tmp, name, module, harness(first), (), ("_input_edit_key_ovl",)
        )
        self.symbols = self.binary.with_suffix(".map").read_text(encoding="utf-8")
        self.image = self.binary.read_bytes()

    def run(self, index: int, script: bytes) -> bytes:
        if index == 0:
            return self.first
        image = bytearray(self.image)
        at = symbol_address(self.symbols, "script") - 0x8000
        image[at : at + len(script)] = script
        self.binary.write_bytes(image)
        result, output, pc, _, _ = execute_vector(
            required_tool("z88dk-ticks"), self.binary, self.symbols, counter=400_000_000
        )
        assert pc == symbol_address(self.symbols, "test_done"), (hex(pc), output)
        assert result == 0, hex(result)
        ram = self.binary.with_suffix(".ram").read_bytes()
        end = int.from_bytes(
            ram[symbol_address(self.symbols, "log_ptr") :][:2], "little"
        )
        assert LOG_ADDR <= end < STACK_LOW, hex(end)
        return bytes(ram[LOG_ADDR:end])


def compare(asm: list, c: list, where: str) -> None:
    assert len(asm) == len(c), (where, len(asm), len(c))
    for index, (got, want) in enumerate(zip(asm, c)):
        assert got[:2] == want[:2], (
            where,
            index,
            got[0],
            want[0],
            got[1].hex(),
            want[1].hex(),
        )
        assert got[2] >= want[2], (where, index, hex(got[2]), hex(want[2]))
        assert want[1][0] == 1 and want[1][-2:] == b"\0\0", (where, index)


def run_target(label: str, defines: tuple[str, ...]) -> None:
    with tempfile.TemporaryDirectory(prefix="c2asm_input_edit_key_") as name:
        tmp = Path(name)
        asm = compile_module(SOURCE, tmp / "asm.asm", defines)
        c = compile_module(SOURCE, tmp / "c.asm", (*defines, "-DINPUT_EDIT_KEY_ASM=0"))
        assert "iek_key:" in asm and "_edit_insert_char:" not in asm
        assert "iek_key:" not in c and "_edit_insert_char:" in c
        head, rest = asm.split("_input_edit_key_ovl:", 1)
        body, tail = rest.split("\n;\t---------------------------------", 1)
        tail = "\n;\t---------------------------------" + tail

        plain, covered = scripts(cases(), False), scripts(cases(), True)
        native = Build(tmp, "asm", asm, plain[0])
        reference = Build(tmp, "c", c, plain[0])
        marked, live, _ = instrument(body, 0)
        assert 2 * len(live) <= COVER_BYTES
        probe = Build(
            tmp,
            "cover",
            "EXTERN cover\n" + head + "_input_edit_key_ovl:" + marked + tail,
            covered[0],
        )
        want, hit, count, events = [], bytearray(COVER_BYTES), 0, b""
        for index, script in enumerate(plain):
            expected, _ = records(reference.run(index, script))
            got, _ = records(native.run(index, script))
            compare(got, expected, f"{label} run {index}")
            traced, dump = records(probe.run(index, covered[index]))
            compare(traced, expected, f"{label} instrumented run {index}")
            hit = bytearray(a | b for a, b in zip(hit, dump))
            want.append(expected)
            count += len(expected)
            events += b"".join(record[0] for record in expected)
        missed = [m for m in live if not seen(hit, m)]
        assert not missed, (label, "markers not reached", missed)
        assert count == len(cases()), count
        assert events.count(b"P") >= len(STATES) and events.count(b"I") > 50, events[
            :64
        ]

        for n, (pattern, repl) in enumerate(MUTANTS):
            mutated, hits = re.subn(pattern, repl, body, count=1)
            assert hits == 1, ("mutant pattern missing", pattern)
            try:
                mutant = Build(
                    tmp,
                    f"mutant{n}",
                    head + "_input_edit_key_ovl:" + mutated + tail,
                    plain[0],
                )
                for index, script in enumerate(plain):
                    compare(
                        records(mutant.run(index, script))[0], want[index], "mutant"
                    )
            except (AssertionError, KeyError, IndexError):
                # A crash or a different log is a catch; failing to assemble is not.
                assert (tmp / f"mutant{n}.bin").exists(), (
                    "mutant does not assemble",
                    pattern,
                )
                continue
            raise AssertionError(f"{label}: mutant {pattern!r} survived")
    print(
        f"[OK] {label} INPUT_EDIT key: ASM = C on {count} cases "
        f"({len(STATES)} states x 256 keys + probes), stack no deeper, "
        f"{len(live)} branch markers reached, {len(MUTANTS)} mutants caught"
    )


def main() -> None:
    run_target("Classic", ("-DNETCHESSZX_HIGH_SCRATCH",))
    run_target("Next", ("-DNETCHESSZX_NEXT", "-DNETCHESSZX_NEXT_BANKING"))
    for label, _, defines in SPXN_TARGETS:
        run_target(label, defines)


if __name__ == "__main__":
    main()
