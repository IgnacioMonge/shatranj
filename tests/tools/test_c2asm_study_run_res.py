#!/usr/bin/env python3
"""Run spectrum_study_run, the resident STUDY request loop, on a Z80.

study.c is compiled with the production resident flags for Classic (with
and without the RAM cache that grows the workspace), Next and SpectraNext
twice: with its ASM spectrum_study_run and with STUDY_RUN_ASM=0, the C
reference. Each case seeds the arena and overlay context with a pattern,
the file name, Setup's notation and the review flags, a stream of callee
results and a queue of overlay effects, then runs the loop to its return.
spectrum_append_text is the real one. Every other callee is a stub that
folds its id, its arguments and the workspace (the context too, for an
overlay call) into a call hash and returns the next scripted result with
the other registers and flags scrambled. Each overlay call applies the
next queued group of workspace writes and returns its result; with none
left it requests EXIT. The two logs (return, call hash and count,
workspace and context) must match byte for byte.

The deepest stack at any callee entry and the deepest byte touched may not
be deeper in ASM. A cover build adds a marker after every label and
conditional branch of both bodies: every marker must be reached. Seeded
mutants of the ASM must each change the log. Last, both compiled sizes
are reported; the ASM must be smaller on every target.
"""

from __future__ import annotations

import os
import random
import re
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from c2asm_vectors import INTERPRETER, LOG_ADDR, compile_functions, link_and_run
from test_c2asm_review_step_ovl import HARNESS as STEP_HARNESS
from test_c2asm_session_control_res import instrument
from test_spectrum_asm_vectors import required_tool

SOURCE = "src/spectrum/study/study.c"
ENTRY = "_spectrum_study_run"
TARGETS = (
    ("Classic", ("-DNETCHESSZX_HIGH_SCRATCH", "-DNETCHESSZX_CLASSIC_BOOT")),
    ("Classic 2D", ("-DNETCHESSZX_HIGH_SCRATCH",)),
    ("Next", ("-DNETCHESSZX_NEXT", "-DNETCHESSZX_NEXT_BANKING")),
    (
        "SpectraNext",
        ("-DNETCHESSZX_SPECTRANEXT", "-DNETCHESSZX_FS_XFS", "-DNETCHESSZX_TZ=0"),
    ),
)
WS = 0x5CB6  # NETCHESSZX_LOWRAM_MOVE_LOG_ADDR
CTX = 0x5FE0  # NETCHESSZX_LOWRAM_OVERLAY_CONTEXT_ADDR
WS_SIZE = CTX + 8 - WS  # the arena, the gap and the overlay context
COVER = 0xF000
COVER_SIZE = 1024
RECORD = 1 + 2 + 1 + 2 + 8 + 1 + 1
SCRIPT_BUDGET = 5000
BATCH_MAX = 120
OP_CASE, OP_DUMP = 3, 4

# Workspace offsets (study.h; the source's contract pins them).
REQUEST, OWNER, UI_PHASE, RESULT, KEY, IO_OP = 198, 199, 201, 202, 203, 204
INPUT_POS, INPUT_LEN, KIND, PGN_OP, ERROR, SNAPSHOT = 206, 207, 208, 209, 211, 212
CACHE_OWNED, TOTAL, CHAT, KEY_HELD = 213, 194, 439, 219
CTX7 = CTX + 7 - WS

# The helpers of the step tests: workspace hash, stub entry, argument folds
# and register scramblers.
HELPERS = STEP_HARNESS[
    STEP_HARNESS.index("; HL = hash of the workspace.") : STEP_HARNESS.index(
        "_spectrum_render_status:"
    )
]

HARNESS = r"""
op_table:
    DEFW op_poke, op_fill, op_case, op_dump

; DEFB seed; the name and its NUL; DEFB notation, review flags; DEFB n and n
; results; DEFB m and m queue bytes (the group count, then per group its
; result, its write count and DEFW offset, DEFB value per write).
op_case:
    call fetch
    ld e, a
    ld hl, WS
    ld bc, WS_SIZE
case_fill:
    ld (hl), e
    ld a, e
    add a, a
    add a, a
    add a, e
    add a, 0x35
    ld e, a
    inc hl
    dec bc
    ld a, b
    or c
    jr nz, case_fill
    ld hl, name_buf
case_name:
    push hl
    call fetch
    pop hl
    ld (hl), a
    inc hl
    or a
    jr nz, case_name
    call fetch
    ld (_spectrum_setup_view + 3), a
    call fetch
    ld (_netchesszx_review_flags), a
    ld hl, results
    call fetch_block
    ld (res_ptr), hl
    ld hl, queue
    call fetch_block
    ld hl, queue + 1
    ld (queue_ptr), hl
    ld hl, results
    ld (res_ptr), hl
    ld hl, 0
    ld (call_hash), hl
    xor a
    ld (call_count), a
    ld (deepest), a
    ld (toggle), a
    ld hl, 0xfe00
    ld de, 0xfe01
    ld bc, 0xff
    ld (hl), 0xa5
    ldir
    ld hl, name_buf
    call ENTRY
    ld a, l
    ld (step_l), a
    ld hl, 0xfe00
case_depth:
    ld a, (hl)
    cp 0xa5
    jr nz, case_log
    inc l
    jr nz, case_depth
case_log:
    xor a
    sub l
    ld (touched), a
    ld a, (step_l)
    call log_a
    ld hl, (call_hash)
    call log_hl
    ld a, (call_count)
    call log_a
    call ws_hash
    call log_hl
    ld hl, CTX
    ld b, 8
    call log_block
    ld a, (deepest)
    call log_a
    ld a, (touched)
    call log_a
    jp next_op

; HL = buffer: its count and that many bytes from the script.
fetch_block:
    push hl
    call fetch
    pop hl
    ld (hl), a
    or a
    ret z
    ld b, a
fetch_block_loop:
    inc hl
    push hl
    call fetch
    pop hl
    ld (hl), a
    djnz fetch_block_loop
    ret

op_dump:
    ld hl, COVER
    ld c, COVER_SIZE / 256
dump_loop:
    ld b, 0
    call log_block
    dec c
    jr nz, dump_loop
    jp next_op

; stub_enter, then stop a runaway loop.
enter:
    call stub_enter
    push af
    ld a, (call_count)
    cp 250
    jr nc, enter_runaway
    pop af
    ret
enter_runaway:
    ld a, 0xe7
    jp fail

; A = the next scripted result, 0 once they run out.
next_result:
    push hl
    ld hl, results
    ld a, (hl)
    or a
    jr z, next_none
    dec (hl)
    ld hl, (res_ptr)
    inc hl
    ld (res_ptr), hl
    ld a, (hl)
next_none:
    pop hl
    ret

_spectrum_input_flush_until_release:
    ld a, 0x01
    jr stub_void
_spectrum_input_frame_tick:
    ld a, 0x02
    jr stub_void
_spectrum_setup_next_piece_set:
    ld a, 0x04
    jr stub_void
_spectrum_board_reset:
    ld a, 0x05
    jr stub_void
_spectrum_frame_wait:
    ld a, 0x15
    jr stub_void
_spectrum_gui_tick:
    ld a, 0x17
stub_void:
    call enter
    jp scramble

; Scripted keys, then a and b in turn so HELP always sees a new key.
_spectrum_key_poll:
    ld a, 0x03
    call enter
    ld a, (results)
    or a
    jr nz, stub_result_tail
    ld hl, toggle
    inc (hl)
    ld a, (hl)
    and 1
    add a, 0x61
    jp ret_l

_spectrum_board_check_state:
    ld a, 0x0b
    call enter
stub_result_tail:
    call next_result
    jp ret_l

_spectrum_board_is_legal_move:
    ld a, 0x06
    jr stub_ptr
_spectrum_board_resolve:
    ld a, 0x07
    jr stub_ptr
_spectrum_board_san_append_suffix:
    ld a, 0x0a
    jr stub_ptr
_spectrum_board_undo_restore:
    ld a, 0x0c
    jr stub_ptr
_spectrum_board_snapshot_restore:
    ld a, 0x0e
    jr stub_ptr
_spectrum_render_board_area:
    ld a, 0x13
stub_ptr:
    call enter
    ld a, l
    call hash_a
    ld a, h
    call hash_a
    jr stub_result_tail

_spectrum_info_show_game:
    ld a, 0x0f
    jr stub_byte
_spectrum_gui_show_board_page:
    ld a, 0x10
    jr stub_byte
_spectrum_gui_set_board_pieces_visible:
    ld a, 0x11
    jr stub_byte
_spectrum_help_open:
    ld a, 0x14
    jr stub_byte
_spectrum_help_step:
    ld a, 0x16
stub_byte:
    call enter
    ld a, l
    call hash_a
    jr stub_result_tail

; Stack arguments the caller pops: fold and complement them.
_spectrum_board_move_san_base:
    ld a, 0x08
    jr stub_args2
_spectrum_board_apply_trusted_move_with_undo:
    ld a, 0x09
stub_args2:
    call enter
    ld b, 4
    call hash_args
    jr stub_result_tail
_spectrum_restore_decode_ctx:
    ld a, 0x0d
    call enter
    ld b, 6
    call hash_args
    jr stub_result_tail

_spectrum_board_cells:
    ld a, 0x12
    call enter
    call next_result
    ld l, a
    ld h, 0x7e
    jp keep_hl

; exec_cached(E overlay, D entry), callee-pops: fold it and the context,
; apply the next queued group of workspace writes and return its result.
; With none left, request EXIT and return 1.
_spectrum_overlay_exec_cached:
    ld a, 0x30
    call enter
    ld b, 2
    call hash_args
    ld hl, CTX
    ld b, 8
exec_ctx:
    ld a, (hl)
    call hash_a
    inc hl
    djnz exec_ctx
    ld hl, queue + 1
    ld a, (hl)
    or a
    jr nz, exec_group
    ld (WS + 198), a
    inc a
    jr exec_done
exec_group:
    dec (hl)
    ld hl, (queue_ptr)
    inc hl
    ld a, (hl)
    push af
    inc hl
    ld b, (hl)
    ld a, b
    or a
    jr z, exec_end
exec_write:
    inc hl
    ld e, (hl)
    inc hl
    ld d, (hl)
    inc hl
    ld a, (hl)
    push hl
    ld hl, WS
    add hl, de
    ld (hl), a
    pop hl
    djnz exec_write
exec_end:
    ld (queue_ptr), hl
    pop af
exec_done:
    pop hl
    pop de
    push hl
    jp ret_l
"""

GLOBALS = """
_spectrum_setup_view: DEFS 8
_netchesszx_review_flags: DEFB 0
name_buf: DEFS 40
results: DEFS 256
queue: DEFS 256
res_ptr: DEFW 0
queue_ptr: DEFW 0
toggle: DEFB 0
call_hash: DEFW 0
call_count: DEFB 0
deepest: DEFB 0
touched: DEFB 0
step_l: DEFB 0
"""


def harness() -> str:
    equates = (
        f"LOG_ADDR EQU 0x{LOG_ADDR:04x}\nWS EQU 0x{WS:04x}\nWS_SIZE EQU {WS_SIZE}\n"
        f"CTX EQU 0x{CTX:04x}\nCOVER EQU 0x{COVER:04x}\nCOVER_SIZE EQU {COVER_SIZE}\n"
        f"ENTRY EQU {ENTRY}\n"
    )
    return equates + INTERPRETER + HARNESS + HELPERS + GLOBALS


class Case:
    """One run: the name, Setup state, callee results and overlay effects."""

    def __init__(self, rng: random.Random, name: bytes, notation: int, flags: int):
        self.seed = rng.randrange(1, 256)
        self.name, self.notation, self.flags = name, notation, flags
        self.results: list[int] = []
        self.groups: list[tuple[int, list[tuple[int, int]]]] = []

    def effect(self, result: int = 1, **writes: int) -> "Case":
        fields = {
            "request": REQUEST,
            "owner": OWNER,
            "ui_phase": UI_PHASE,
            "io_op": IO_OP,
            "pos": INPUT_POS,
            "length": INPUT_LEN,
            "kind": KIND,
            "pgn_op": PGN_OP,
            "error": ERROR,
            "snapshot": SNAPSHOT,
            "cache": CACHE_OWNED,
            "total": TOTAL,
            "chat": CHAT,
            "ctx7": CTX7,
            "key": KEY,
            "key_held": KEY_HELD,
            "san_last": 418 + 7,
        }
        self.groups.append((result, [(fields[k], v & 0xFF) for k, v in writes.items()]))
        return self

    def script(self) -> bytes:
        queue = bytearray((len(self.groups),))
        for result, writes in self.groups:
            queue += bytes((result, len(writes)))
            for offset, value in writes:
                queue += offset.to_bytes(2, "little") + bytes((value,))
        assert len(self.results) < 256 and len(queue) < 256
        return (
            bytes((OP_CASE, self.seed))
            + self.name
            + b"\0"
            + bytes((self.notation, self.flags, len(self.results)))
            + bytes(self.results)
            + bytes((len(queue),))
            + bytes(queue)
        )


def batches(cases: list[Case]) -> list[list[Case]]:
    out, current, size = [], [], 0
    for case in cases:
        length = len(case.script())
        if current and (size + length > SCRIPT_BUDGET or len(current) >= BATCH_MAX):
            out.append(current)
            current, size = [], 0
        current.append(case)
        size += length
    if current:
        out.append(current)
    return out


def script_text(batch: list[Case], dump: bool) -> str:
    data = b"".join(case.script() for case in batch)
    if dump:
        data += bytes((OP_DUMP,))
    lines = ["script:"]
    for at in range(0, len(data), 32):
        lines.append("    DEFB " + ", ".join(str(b) for b in data[at : at + 32]))
    return "\n".join(lines) + "\n    DEFB 0\n"


# --- Module ------------------------------------------------------------------


def module(body: str) -> str:
    """The compiled function as a module: its externals declared."""
    declared = set(re.findall(r"EXTERN\s+(\w+)", body))
    defined = set(re.findall(r"^(\w+):", body, re.MULTILINE))
    code = "\n".join(line.split(";")[0] for line in body.split("\n"))
    used = set(re.findall(r"\b(_\w+)\b", code)) - defined - declared
    return (
        "SECTION code_compiler\n"
        + "".join(f"EXTERN {name}\n" for name in sorted(used))
        + f"PUBLIC {ENTRY}\n"
        + body
    )


def size(text: str, tmp: Path) -> int:
    asm = tmp / "size_probe.asm"
    asm.write_text(text, encoding="ascii")
    obj = tmp / "size_probe.o"
    run = subprocess.run(
        [required_tool("z80asm"), f"-o={obj}", str(asm)],
        cwd=tmp,
        capture_output=True,
        text=True,
        check=False,
    )
    assert run.returncode == 0, run.stdout + run.stderr
    nm = subprocess.run(
        [required_tool("z88dk-z80nm"), "-a", str(obj)],
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    return sum(int(m) for m in re.findall(r"Section \w+: (\d+) bytes", nm))


def cover(body: str, first: int) -> tuple[str, list[int], int]:
    start = body.index(f"{ENTRY}:\n")
    end = body.find("\n\tSECTION rodata_compiler")
    end = len(body) if end < 0 else end
    text, live, free = instrument(body[start:end], first)
    text = text.replace("(cover+", f"(0x{COVER:04x}+")
    return body[:start] + text + body[end:], live, free


def run_batches(tmp: Path, tag: str, text: str, cases: list[Case], dump: bool):
    groups = batches(cases)
    base = harness()

    def run(index: int) -> bytes:
        own = tmp / f"{tag}.{index}"
        own.mkdir()
        log = link_and_run(
            own, tag, text, base + script_text(groups[index], dump), (), (ENTRY,)
        )
        assert LOG_ADDR + len(log) <= COVER, "log reaches the cover table"
        return log

    with ThreadPoolExecutor(min(4, os.cpu_count() or 1)) as pool:
        logs = list(pool.map(run, range(len(groups))))
    records, hit = [], bytearray(COVER_SIZE)
    for group, log in zip(groups, logs):
        body = log[: RECORD * len(group)]
        assert len(log) == RECORD * len(group) + (COVER_SIZE if dump else 0), tag
        records += [body[i : i + RECORD] for i in range(0, len(body), RECORD)]
        if dump:
            for i, value in enumerate(log[len(body) :]):
                hit[i] |= value
    return records, hit


def compare(label: str, cases: list[Case], asm: list[bytes], ref: list[bytes]) -> None:
    for index, (case, a, c) in enumerate(zip(cases, asm, ref)):
        assert a[:-2] == c[:-2], (
            f"{label}: ASM and C differ in case {index}: name {case.name!r}, "
            f"notation {case.notation}, flags {case.flags:#x}, results "
            f"{case.results}, effects {case.groups}\n asm {a.hex()}\n   c {c.hex()}"
        )


def seen(hit: bytearray, index: int) -> bool:
    return hit[2 * index] != 0 or hit[2 * index + 1] != 0


# --- Cases -------------------------------------------------------------------

NAMES = (b"GAME.PGN", b"game.pgn", b"G.PGn", b"GAME.STJ", b"A", b"", b"LONGNAME.PG")


def case(rng: random.Random, name: bytes | None = None, **kw) -> Case:
    out = Case(
        rng,
        rng.choice(NAMES) if name is None else name,
        kw.pop("notation", rng.choice((0, 1, 2))),
        kw.pop("flags", rng.choice((0, 0x10, 0x20, 0x30, 0xCF))),
    )
    out.results = kw.pop("results", [])
    assert not kw, kw
    return out


def targeted(rng: random.Random) -> list[Case]:
    out = []
    # Validation keys: ESC and BREAK cancel, others go on.
    for key in (27, 0x8A, 0x91, 0, 0x41):
        c = case(rng, b"X.STJ", results=[key, 1, 0x91])
        c.effect(owner=2, request=4).effect(owner=2, request=2).effect(request=0)
        out.append(c)
    # Every effect, owned by SOURCE (keys polled) or UI.
    for action in range(3, 18):
        for owner in (1, 2):
            for result in (0, 1):
                c = case(rng, results=[0x41, result, 1, result, 0x91])
                c.effect(owner=owner, request=action, snapshot=rng.choice((0, 1)))
                c.effect(result, request=action, pgn_op=rng.choice((0, 3, 4)))
                out.append(c)
    # APPLY: SAN base ok or not, the move applied or not; a stale last SAN
    # byte shows the clear.
    for owner in (1, 2):
        for san_ok in (0, 1):
            for applied in (0, 1):
                for key in (0x41, 0):
                    c = case(rng, results=[key, san_ok, applied, 3, 2])
                    c.effect(owner=owner, request=6, san_last=0x5A)
                    out.append(c)
    # The first UI paint and its repeats; HELP with its keys.
    for ui_phase in (2, 3):
        for flags in (0, 0x10, 0x20):
            c = case(rng, flags=flags, results=[1, 0x7E, 0, 1])
            c.effect(owner=1, request=1, ui_phase=ui_phase)
            c.effect(request=1, ui_phase=2).effect(request=0)
            out.append(c)
    for opened in (0, 1):
        for total in (0, 3):
            for chat in (0, 1, 2, 8, 0xF4, 0xFF):
                keys = [opened, 0, 5, 5, 0, 6, 1, 7, 0]
                c = case(rng, results=keys)
                c.effect(owner=1, request=17, total=total, chat=chat, key_held=0)
                c.effect(request=1, ui_phase=2).effect(request=0)
                out.append(c)
    # Overlay choice: UI, STJ or PGN source by kind and owner, notes, info.
    for name in (b"A.PGN", b"A.STJ"):
        for owner in (0, 1, 2):
            for action in (1, 2, 3, 15, 16):
                c = case(rng, name, results=[0x41])
                c.effect(owner=owner, request=action).effect(request=0)
                out.append(c)
    # PGN: every operation, the input window, consumed bytes, next request.
    for op in (0, 1, 2, 3, 4, 5):
        for pos, length in ((0, 64), (10, 40), (40, 40)):
            for again in (12, 2):
                c = case(rng, results=[0x41, 0x41])
                c.effect(owner=2, request=12, pgn_op=op, pos=pos, length=length)
                c.effect(1, request=again, ctx7=rng.randrange(40))
                c.effect(request=0)
                out.append(c)
    # Overlay load failures: UI with or without a cache to delete, the
    # pending cleanup (ui_phase 9) and other requests.
    for action in (1, 2, 3, 12, 15, 16, 9):
        for cache in (0, 1):
            for ui_phase in (9, 4):
                c = case(rng, results=[0x41, 0x41])
                c.effect(owner=2, request=action, cache=cache, ui_phase=ui_phase)
                c.effect(0).effect(0, ui_phase=ui_phase).effect(request=0)
                out.append(c)
    # The exit report: error and the FILE key.
    for error in (0, 1):
        for key in (0x91, 0x90):
            c = case(rng, results=[key])
            c.effect(owner=2, request=0, error=error, key=key)
            out.append(c)
    return out


FIELDS = (
    ("request", tuple(range(0, 18)) + (1, 2, 1, 2)),
    ("owner", (1, 2)),
    ("ui_phase", (2, 9, 0, 8)),
    ("pgn_op", (0, 1, 2, 3, 4, 5)),
    ("pos", (0, 5, 64)),
    ("length", (0, 5, 64)),
    ("kind", (0, 1)),
    ("snapshot", (0, 1)),
    ("cache", (0, 1)),
    ("total", (0, 1)),
    ("chat", (0, 3, 8, 0xFF)),
    ("ctx7", (0, 7, 64)),
    ("error", (0, 1)),
)


def randomised(rng: random.Random, count: int) -> list[Case]:
    out = []
    for _ in range(count):
        c = case(
            rng,
            results=[
                rng.choice((0, 1, 2, 3, 27, 0x8A, 0x91, rng.randrange(256)))
                for _ in range(rng.randrange(40))
            ],
        )
        for _ in range(rng.randrange(1, 10)):
            writes = dict(rng.sample(FIELDS, rng.randrange(4)))
            writes = {k: rng.choice(v) for k, v in writes.items()}
            c.effect(rng.choice((1, 1, 1, 0)), **writes)
        out.append(c)
    return out


def cases_for(label: str) -> list[Case]:
    rng = random.Random(f"study-run-{label}")
    return targeted(rng) + randomised(rng, 500)


# Each replaces the first match in the ASM body; every one must diverge.
MUTANTS: tuple[tuple[str, str, str], ...] = (
    ("zero fill length", "\tld\tbc, 461  - 1", "\tld\tbc, 460  - 1"),
    ("kind letter", "\tsub\t0x6e", "\tsub\t0x6d"),
    ("break key", "\tcp\t0x8a", "\tcp\t0x8b"),
    ("cancel phase", "\tld\ta,10\n", "\tld\ta,11\n"),
    ("effect chain", "\tsub\t2\n\tjr\tz,sr_next_set", "\tsub\t3\n\tjr\tz,sr_next_set"),
    ("decode meta", "+ 127", "+ 128"),
    ("snapshot entry", "\tld\tde,0x0101", "\tld\tde,0x0201"),
    ("SAN clear", "\tld\tb,8\n", "\tld\tb,7\n"),
    ("help page", "\tld\tl,7\n", "\tld\tl,6\n"),
    ("chat bits", "\tand\t0x0b", "\tand\t0x03"),
    ("help window", "\tld\thl,0x0103", "\tld\thl,0x0203"),
    ("info entry", "\tld\thl,0x020b", "\tld\thl,0x030b"),
    ("SAN op", "\tcp\t4\n\tjr\tnz,sr_exec", "\tcp\t5\n\tjr\tnz,sr_exec"),
    ("lost bit", "\tld\t(ix+1),4", "\tld\t(ix+1),5"),
    ("cleanup phase", "\tcp\t9\n", "\tcp\t8\n"),
    ("failed request", "\tadd\ta,0xff", "\tadd\ta,0xfe"),
    ("file key", "\tcp\t0x91", "\tcp\t0x90"),
    ("consumed input", "\tsub\t(hl)\n", "\tadd\ta,(hl)\n"),
    ("panel flags", "\tand\t0x30", "\tand\t0x10"),
    (
        "first paint",
        "\tcp\t2\n\tjr\tnz,sr_painted\n\tor\t(ix+0)",
        "\tcp\t3\n\tjr\tnz,sr_painted\n\tor\t(ix+0)",
    ),
)


def check_target(label: str, defines: tuple[str, ...], mutants) -> dict:
    cases = cases_for(label)
    with tempfile.TemporaryDirectory(prefix="c2asm_run_") as name:
        tmp = Path(name)
        bodies = {
            kind: compile_functions(SOURCE, (ENTRY[1:],), defines + flags, tmp)
            for kind, flags in (("asm", ()), ("c", ("-DSTUDY_RUN_ASM=0",)))
        }
        assert "sr_dispatch" in bodies["asm"] and "sr_dispatch" not in bodies["c"]
        sizes = {kind: size(module(bodies[kind]), tmp) for kind in bodies}
        records = {
            kind: run_batches(tmp, kind, module(bodies[kind]), cases, False)[0]
            for kind in bodies
        }
        compare(label, cases, records["asm"], records["c"])
        asm_cover, asm_live, free = cover(bodies["asm"], 0)
        c_cover, c_live, _ = cover(bodies["c"], free)
        hit = bytearray(COVER_SIZE)
        for tag, body in (("cover_asm", asm_cover), ("cover_c", c_cover)):
            _, part = run_batches(tmp, tag, module(body), cases, True)
            for i, value in enumerate(part):
                hit[i] |= value
        for kind, live in (("ASM", asm_live), ("C", c_live)):
            missed = [i for i in live if not seen(hit, i)]
            assert not missed, (label, f"{kind} markers missed", missed)
        killed = 0
        for name_, pattern, replacement in mutants:
            assert pattern in bodies["asm"], (label, name_, "pattern missing")
            broken = module(bodies["asm"].replace(pattern, replacement, 1))
            got, _ = run_batches(tmp, f"mutant{killed}", broken, cases, False)
            assert any(a[:-2] != c[:-2] for a, c in zip(got, records["c"])), (
                label,
                f"mutant {name_} survived",
            )
            killed += 1
    depth = {
        kind: (
            max(r[-2] for r in records[kind]),
            max(r[-1] or 256 for r in records[kind]),
        )
        for kind in records
    }
    assert depth["asm"][0] <= depth["c"][0] and depth["asm"][1] <= depth["c"][1], (
        label,
        "ASM stack deeper",
        depth,
    )
    assert sizes["asm"] < sizes["c"], (label, "ASM not smaller", sizes)
    return {
        "cases": len(cases),
        "sizes": sizes,
        "depth": depth,
        "markers": (len(asm_live), len(c_live)),
        "mutants": killed,
    }


def main() -> None:
    for label, defines in TARGETS:
        result = check_target(label, defines, MUTANTS if label == "Classic" else ())
        print(
            f"spectrum_study_run ASM vector passed: {label} ({result['cases']} runs; "
            f"C {result['sizes']['c']} B -> ASM {result['sizes']['asm']} B; "
            f"{result['markers'][0]} ASM and {result['markers'][1]} C markers "
            f"reached; stack at callee entry C {result['depth']['c'][0]} / ASM "
            f"{result['depth']['asm'][0]} B, touched C {result['depth']['c'][1]} / "
            f"ASM {result['depth']['asm'][1]} B; {result['mutants']} mutants killed)"
        )


if __name__ == "__main__":
    main()
