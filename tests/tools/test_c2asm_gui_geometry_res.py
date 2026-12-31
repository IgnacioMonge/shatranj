#!/usr/bin/env python3
"""Run the resident GUI geometry ASM (gui.c, chess_move_view.inc) on a Z80
against a C model: clock, square, cursor, prepare/apply move and flash.

The production gui.c is compiled with zcc; the functions under test, their
compiled C callers and the production ASM kernels they use are linked with
renderer stubs that log every emitted descriptor in order."""

from __future__ import annotations
import os

import random
import re
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from c2asm_vectors import TARGETS, Vector, compile_functions
from asm_harness import ROOT, required_tool, sdcc_ix_helpers


def lowram(name: str) -> int:
    text = "".join((ROOT / "src/spectrum" / header).read_text(encoding="utf-8")
                   for header in ("lowram_map.h", "game_lowram.h"))
    return int(re.search(rf"#define {name} (0x[0-9a-fA-F]+)\b", text).group(1), 16)


BOARD = lowram("NETCHESSZX_LOWRAM_CHESS_BOARD_ADDR")
CLOCK_SAVE = lowram("NETCHESSZX_LOWRAM_CLOCK_SAVE_ADDR")
FLASH_ATTR = 0x46
RECORD = 10
LOG_MAX = 80


def asm_slice(path: str, start: str, end: str) -> str:
    text = (ROOT / path).read_text(encoding="ascii")
    return text[text.index(start) : text.index(end)]


KERNELS = (
    asm_slice(
        "asm/spectrum/shrink_kernels.asm",
        "_netchesszx_asm_move_parse_coords:",
        "_netchesszx_asm_move_syntax_ok:",
    )
    + asm_slice(
        "asm/spectrum/shrink_kernels.asm",
        "netchesszx_put_timer_digit_de_b:",
        "; DE = hours, BC = minutes, HL = seconds.",
    )
    + asm_slice(
        "asm/spectrum/shrink_kernels.asm",
        "_netchesszx_asm_leave_ix:",
        "_netchesszx_asm_enter_ix_hl:",
    )
    + asm_slice(
        "asm/spectrum/text.asm", "_spectrum_streq:", "; char *spectrum_append_text"
    )
)

# Renderer stubs: kind byte plus the first 9 spec bytes, then trash A/BC/DE/HL.
STUBS = (
    "".join(
        f"{label}:\n    ld a,{ord(kind)}\n    jr log_event\n"
        for label, kind in (
            ("_spectrum_render_square", "S"),
            ("_spectrum_render_square_with_hint", "H"),
            ("_spectrum_render_square_attr", "A"),
            ("_spectrum_render_square_mark", "M"),
            ("_spectrum_render_square_mark_with_hint", "N"),
            ("_spectrum_render_board_coord_mark", "C"),
            ("_spectrum_render_clock", "K"),
            ("_netchesszx_asm_timer_clock", "T"),
        )
    )
    + f"""
_wait_frames:
    ld a,l
    ld (wait_arg),a
    ld hl,wait_arg
    ld a,{ord("W")}
log_event:
    push hl
    ld hl,(log_ptr)
    ld (hl),a
    inc hl
    ex de,hl
    pop hl
    ld bc,{RECORD - 1}
    ldir
    ld (log_ptr),de
    ld bc,0xdead
    ld de,0xbeef
    ld hl,0x5a5a
    ld a,0x77
    ret
_spectrum_time_snapshot:
    ld hl,time_view
    ld bc,0xdead
    ld de,0xbeef
    ret
"""
)

HARNESS = (
    f"""
SECTION code_user
test_start:
    ld sp,0xff00
    ld hl,board_seed
    ld de,{BOARD}
    ld bc,64
    ldir
    ld hl,clock_seed
    ld de,{CLOCK_SAVE}
    ld bc,8
    ldir
    ld hl,log_buf
    ld (log_ptr),hl
    ld ix,0x1234
    ld iy,0x5c3a
    ld bc,0x5555
    ld de,0x6666
    ld a,(op)
    or a
    jr nz,op_square
    call _render_clock_only
    jr op_done
op_square:
    dec a
    jr nz,op_mark
    ld hl,(arg_rc)
    push hl
    call _spectrum_gui_redraw_square
    pop af
    jr op_done
op_mark:
    dec a
    jr nz,op_prepare
    ld a,(arg_sel)
    push af
    inc sp
    ld hl,(arg_rc)
    push hl
    call _spectrum_gui_mark_cursor
    jr op_done
op_prepare:
    dec a
    jr nz,op_apply
    ld hl,move_buf
    call _spectrum_gui_prepare_move
    jr op_done
op_apply:
    ld hl,move_buf
    call _spectrum_gui_apply_move
op_done:
    ld (saved_sp),sp
    ld (saved_ix),ix
    ld (saved_iy),iy
    ld hl,{CLOCK_SAVE}
    ld de,clock_after
    ld bc,8
    ldir
    xor a
    ld (test_result),a
test_done:
    jp test_done
"""
    + STUBS
    + KERNELS
    + f"""
test_result: DEFB 255
op: DEFB 0
arg_rc: DEFW 0
arg_sel: DEFB 0
saved_sp: DEFW 0
saved_ix: DEFW 0
saved_iy: DEFW 0
wait_arg: DEFS {RECORD}
log_ptr: DEFW 0
_spectrum_gui_board_flipped: DEFB 0
_spectrum_gui_board_pieces_visible: DEFB 0
_spectrum_gui_about_visible_state: DEFB 0
_active_coord_valid: DEFB 0
_active_coord_row: DEFB 0
_active_coord_col: DEFB 0
_clock_force_redraw: DEFB 0
time_view: DEFS 11
clock_seed: DEFS 8
clock_after: DEFS 8
board_seed: DEFS 64
move_buf: DEFS 8
log_buf: DEFS {RECORD * LOG_MAX}
"""
)

PREFIX = {"S": 3, "H": 5, "A": 3, "M": 3, "N": 6, "C": 3, "K": 8, "T": 7, "W": 1}
OPS = {"clock": 0, "square": 1, "mark": 2, "prepare": 3, "apply": 4}

START = b"rnbqkbnrpppppppp................................PPPPPPPPRNBQKBNR"


def parse(move: bytes) -> tuple[int, int] | None:
    """shrink_kernels.asm netchesszx_asm_move_parse_coords."""
    index = []
    for i in (0, 2):
        col = (move[i] - ord("a")) & 0xFF
        row = (ord("8") - move[i + 1]) & 0xFF
        if col >= 8 or row >= 8:
            return None
        index.append(row * 8 + col)
    return None if index[0] == index[1] else (index[0], index[1])


def digits(value: int) -> bytes:
    """shrink_kernels.asm netchesszx_put_timer_digit_de_b."""
    return bytes(((ord("0") + value // 10) & 0xFF, ord("0") + value % 10))


@dataclass
class Case:
    name: str
    op: str
    board: bytes = START
    flipped: int = 0
    visible: int = 1
    about: int = 0
    active: tuple[int, int, int] = (0, 0, 0)
    force: int = 0
    save: bytes = bytes(8)
    time: bytes = bytes(11)
    row: int = 0
    col: int = 0
    sel: int = 0
    move: bytes = b""


@dataclass
class Gui:
    """gui.c / chess_move_view.inc C bodies."""

    case: Case
    log: list = field(default_factory=list)

    def __post_init__(self) -> None:
        c = self.case
        self.valid, self.arow, self.acol = c.active
        self.force, self.save = c.force, bytearray(c.save)

    def disp(self, x: int) -> int:
        return (7 - x) & 0xFF if self.case.flipped else x

    def cell(self, r: int, c: int) -> int:
        return ord(".") if r >= 8 or c >= 8 else self.case.board[(r << 3) + c]

    def emit(self, kind: str, spec) -> None:
        self.log.append((kind, bytes(spec)))

    def square(self, r: int, c: int) -> None:
        visible = self.case.visible
        spec = [self.disp(r), self.disp(c), self.cell(r, c) if visible else ord(".")]
        self.emit("H", spec + [r, c]) if visible else self.emit("S", spec)

    def clear_coords(self) -> None:
        if self.valid:
            self.emit("C", [self.arow, self.acol, 0])
            self.valid = 0

    def mark(self, r: int, c: int, sel: int) -> None:
        if self.case.about:
            return
        dr, dc = self.disp(r), self.disp(c)
        if not (self.valid and self.arow == dr and self.acol == dc):
            self.clear_coords()
            self.emit("C", [dr, dc, 1])
            self.valid, self.arow, self.acol = 1, dr, dc
        spec = [dr, dc, int(sel != 0)]
        if self.case.visible:
            self.emit("N", spec + [r, c, self.cell(r, c)])
        else:
            self.emit("M", spec)

    def flash(self, r: int, c: int) -> None:
        for _ in range(2):
            self.emit("A", [self.disp(r), self.disp(c), FLASH_ATTR])
            self.emit("W", [6])
            self.square(r, c)
            self.emit("W", [6])

    def prepare(self, move: bytes) -> None:
        coords = None if self.case.about else parse(move)
        if coords is None:
            return
        r, c = coords[0] >> 3, coords[0] & 7
        if self.cell(r, c) != ord("."):
            self.flash(r, c)

    def apply(self, move: bytes) -> None:
        coords = None if self.case.about else parse(move)
        if coords is None:
            return
        fr, fc, tr, tc = coords[0] >> 3, coords[0] & 7, coords[1] >> 3, coords[1] & 7
        self.square(fr, fc)
        self.square(tr, tc)
        self.flash(tr, tc)
        piece = self.cell(tr, tc)
        if piece in b"Pp" and fc != tc:
            self.square(fr, tc)
        if piece in b"Kk" and fr == tr and fc == 4:
            if tc == 6:
                self.square(fr, 7)
                self.square(fr, 5)
            elif tc == 2:
                self.square(fr, 0)
                self.square(fr, 3)

    def clock(self) -> None:
        hour, minute, _second, valid = self.case.time[:4]
        text = bytearray(b"--:-- \0")
        if valid:
            text[0:2] = digits(hour)
            text[3:5] = digits(minute)
        if self.force or self.save[0] == 0:
            self.save[0:7] = text
            self.emit("K", b"[" + text[0:5] + b"]\0")
            self.force = 0
            return
        if self.save[0:7] == text:
            return
        self.emit("T", text)

    def run(self) -> None:
        c = self.case
        if c.op == "clock":
            self.clock()
        elif c.op == "square":
            if not c.about:
                self.square(c.row, c.col)
        elif c.op == "mark":
            self.mark(c.row, c.col, c.sel)
        elif c.op == "prepare":
            self.prepare((c.move + b"\0").ljust(8, b"\xaa"))
        elif c.op == "flash":
            self.flash(c.row, c.col)
        else:
            self.apply((c.move + b"\0").ljust(8, b"\xaa"))


def put(board: bytes, square: str, piece: str) -> bytes:
    index = (ord("8") - ord(square[1])) * 8 + ord(square[0]) - ord("a")
    return board[:index] + piece.encode() + board[index + 1 :]


def time_bytes(hour: int, minute: int, valid: int) -> bytes:
    return bytes((hour, minute, 7, valid)).ljust(11, b"\0")


CASTLED = put(put(put(put(START, "e1", "."), "h1", "."), "g1", "K"), "f1", "R")
LONG = put(put(put(put(START, "e8", "."), "a8", "."), "c8", "k"), "d8", "r")
EP = put(put(START, "d5", "P"), "e6", ".")
PROMOTED = put(START, "a8", "Q")

CASES = [
    Case(
        "clock-valid-force",
        "clock",
        force=1,
        time=time_bytes(9, 5, 1),
        save=b"12:34 \0\xee",
    ),
    Case("clock-empty-save", "clock", time=time_bytes(23, 59, 1)),
    Case("clock-invalid-force", "clock", force=1, time=time_bytes(9, 5, 0)),
    Case("clock-same", "clock", time=time_bytes(10, 0, 1), save=b"10:00 \0\xee"),
    Case("clock-changed", "clock", time=time_bytes(10, 1, 1), save=b"10:00 \0\xee"),
    Case(
        "clock-invalid-changed", "clock", time=time_bytes(1, 2, 0), save=b"10:00 \0\xee"
    ),
    Case("clock-invalid-same", "clock", time=time_bytes(1, 2, 0), save=b"--:-- \0\xee"),
    Case("clock-valid-2", "clock", time=time_bytes(0, 0, 2), save=b"--:-- \0\xee"),
    Case("clock-wide", "clock", force=1, time=time_bytes(123, 99, 1)),
    Case("clock-save-longer", "clock", time=time_bytes(10, 0, 1), save=b"10:00 X\0"),
    Case("square-visible", "square", row=6, col=4),
    Case("square-flipped", "square", flipped=1, row=0, col=1),
    Case("square-hidden", "square", visible=0, row=7, col=7),
    Case("square-hidden-flipped", "square", visible=0, flipped=1, row=2, col=5),
    Case("square-about", "square", about=1, row=0, col=0),
    Case("square-off-board", "square", row=8, col=3),
    Case("square-off-board-flipped", "square", flipped=1, row=1, col=255),
    Case("mark-new", "mark", row=6, col=4, sel=1),
    Case("mark-same", "mark", row=6, col=4, active=(1, 6, 4)),
    Case("mark-same-flipped", "mark", flipped=1, row=6, col=4, active=(1, 1, 3)),
    Case("mark-moved", "mark", row=5, col=4, sel=7, active=(1, 6, 4)),
    Case("mark-stale-coords", "mark", row=6, col=4, active=(0, 6, 4)),
    Case("mark-hidden", "mark", visible=0, row=0, col=7, active=(1, 3, 3)),
    Case("mark-about", "mark", about=1, row=1, col=1),
    Case("mark-off-board", "mark", row=9, col=0),
    Case("prepare-piece", "prepare", move=b"e2e4"),
    Case("prepare-flipped", "prepare", flipped=1, move=b"g8f6"),
    Case("prepare-empty", "prepare", move=b"e4e5"),
    Case("prepare-hidden", "prepare", visible=0, move=b"b1c3"),
    Case("prepare-invalid", "prepare", move=b"e2e2"),
    Case("prepare-about", "prepare", about=1, move=b"e2e4"),
    Case(
        "apply-quiet",
        "apply",
        board=put(put(START, "e2", "."), "e4", "P"),
        move=b"e2e4",
    ),
    Case(
        "apply-flipped",
        "apply",
        flipped=1,
        board=put(put(START, "g1", "."), "f3", "N"),
        move=b"g1f3",
    ),
    Case("apply-short-castle", "apply", board=CASTLED, move=b"e1g1"),
    Case("apply-short-castle-flipped", "apply", board=CASTLED, flipped=1, move=b"e1g1"),
    Case("apply-long-castle", "apply", board=LONG, move=b"e8c8"),
    Case("apply-king-step", "apply", board=put(START, "f1", "K"), move=b"e1f1"),
    Case("apply-king-not-e", "apply", board=put(START, "b1", "K"), move=b"d1b1"),
    Case("apply-king-rank", "apply", board=put(START, "g2", "K"), move=b"e1g2"),
    Case("apply-king-e3", "apply", board=put(START, "c3", "k"), move=b"e3c3"),
    Case("apply-en-passant", "apply", board=put(EP, "e6", "P"), move=b"d5e6"),
    Case(
        "apply-pawn-capture-black", "apply", board=put(START, "d3", "p"), move=b"e4d3"
    ),
    Case("apply-pawn-straight", "apply", board=put(START, "e3", "p"), move=b"e4e3"),
    Case("apply-promotion", "apply", board=PROMOTED, move=b"a7a8q"),
    Case(
        "apply-promotion-capture", "apply", board=put(START, "b8", "q"), move=b"a7b8q"
    ),
    Case("apply-pawn-files-4-apart", "apply", board=put(START, "e3", "P"), move=b"a2e3"),
    Case("apply-hidden", "apply", visible=0, board=CASTLED, move=b"e1g1"),
    Case("apply-invalid", "apply", move=b"e9e4"),
    Case("apply-about", "apply", about=1, move=b"e2e4"),
]


def random_cases(count: int) -> list[Case]:
    rng = random.Random(0x6E0)
    cells = b"PPpp....KkQqRrBbNn"
    files, ranks = b"abcdefghz", b"123456789"
    cases = []
    for i in range(count):
        board = bytes(rng.choice(cells) for _ in range(64))
        move = bytes(
            (rng.choice(files), rng.choice(ranks), rng.choice(files), rng.choice(ranks))
        )
        if rng.random() < 0.3:
            move = rng.choice((b"e1g1", b"e1c1", b"e8g8", b"e8c8", b"e1e2"))
        save = rng.choice((bytes(8), b"10:00 \0\xee", b"--:-- \0\xee"))
        cases.append(
            Case(
                f"random-{i}",
                rng.choice(tuple(OPS)),
                board=board,
                flipped=rng.choice((0, 1)),
                visible=rng.choice((0, 1, 1)),
                about=rng.choice((0, 0, 0, 1)),
                active=(rng.choice((0, 1)), rng.randrange(8), rng.randrange(8)),
                force=rng.choice((0, 0, 1)),
                save=save,
                time=time_bytes(
                    rng.choice((10, 23)), rng.choice((0, 1)), rng.choice((0, 1))
                ),
                row=rng.choice((0, 3, 7, 8)),
                col=rng.randrange(8),
                sel=rng.choice((0, 1, 2)),
                move=move,
            )
        )
    return cases


def decode(raw: bytes) -> list[tuple[str, bytes]]:
    log = []
    for i in range(0, len(raw), RECORD):
        kind = chr(raw[i])
        if kind == "\0":
            break
        log.append((kind, raw[i + 1 : i + 1 + PREFIX[kind]]))
    return log


FLASH_CASES = [
    Case("flash-visible", "flash", row=6, col=4),
    Case("flash-flipped", "flash", flipped=1, row=0, col=1),
    Case("flash-hidden", "flash", visible=0, row=7, col=7),
    Case("flash-corner", "flash", board=PROMOTED, row=0, col=0),
    Case("flash-row-col-differ", "flash", row=1, col=6),
]


def run_target(label: str, defines: tuple[str, ...]) -> int:
    # Classic and SpectraNext apply moves in GUI_LOG, flashing through the
    # resident spectrum_gui_flash_square(row, col) wrapper instead.
    spxn = ("-DNETCHESSZX_SPECTRANEXT" in defines) or ("-DNETCHESSZX_CLASSIC_BOOT" in defines)
    last = "spectrum_gui_flash_square" if spxn else "spectrum_gui_apply_move"
    with tempfile.TemporaryDirectory(prefix="c2asm_gui_geometry_") as name:
        tmp = Path(name)
        gui = compile_functions(
            "src/spectrum/ui/gui.c",
            (
                "render_clock_only",
                "render_square_from_board",
                "spectrum_gui_redraw_square",
                "spectrum_gui_clear_cursor_coords",
                "spectrum_gui_mark_cursor",
                "spectrum_gui_prepare_move",
                last,
            ),
            defines,
            tmp,
        )
        for name_ in ("_render_clock_only:",) + (() if spxn else ("_spectrum_gui_apply_move:",)):
            body = gui.split(name_, 1)[1].split("\n_", 1)[0]
            assert "(ix" not in body, (name_, body)
        gui = re.sub(r"^\s*EXTERN\s.*$", "", gui, flags=re.M)
        helpers = "".join(
            path.read_text(encoding="ascii")
            for path in sdcc_ix_helpers(required_tool("z80asm"))
        )
        vector = Vector(
            tmp,
            "gui_geometry",
            (HARNESS.replace("    ld hl,move_buf\n    call _spectrum_gui_apply_move\n",
                             "    ld hl,(arg_rc)\n    push hl\n"
                             "    call _spectrum_gui_flash_square\n    pop af\n")
             if spxn else HARNESS) + gui + helpers,
            [d[2:] for d in defines if d.startswith("-D")] + ["__SDCC_IX"],
        )
        cases = CASES + random_cases(60)
        if spxn:
            cases = [c for c in cases if c.op != "apply"] + FLASH_CASES
        for case in cases:

            def seed(patch) -> None:
                patch("op", bytes((OPS["apply" if case.op == "flash" else case.op],)))
                patch("arg_rc", bytes((case.row, case.col)))
                patch("arg_sel", bytes((case.sel,)))
                patch("board_seed", case.board)
                patch("clock_seed", case.save)
                patch("time_view", case.time)
                patch("move_buf", (case.move + b"\0").ljust(8, b"\xaa"))
                for symbol, value in (
                    ("_spectrum_gui_board_flipped", case.flipped),
                    ("_spectrum_gui_board_pieces_visible", case.visible),
                    ("_spectrum_gui_about_visible_state", case.about),
                    ("_active_coord_valid", case.active[0]),
                    ("_active_coord_row", case.active[1]),
                    ("_active_coord_col", case.active[2]),
                    ("_clock_force_redraw", case.force),
                ):
                    patch(symbol, bytes((value,)))

            ram = vector.run(seed, counter=400_000)
            model = Gui(case)
            model.run()
            where = f"GUI {label} {case.name}"
            got = decode(ram.data("log_buf", RECORD * LOG_MAX))
            assert got == model.log, (where, got, model.log)
            assert (
                ram.byte("_active_coord_valid"),
                ram.byte("_active_coord_row"),
                ram.byte("_active_coord_col"),
            ) == (model.valid, model.arow, model.acol), where
            assert ram.byte("_clock_force_redraw") == model.force, where
            assert ram.data("clock_after", 8) == bytes(model.save), (
                where,
                ram.data("clock_after", 8),
                bytes(model.save),
            )
            assert ram.abi() == (0xFF00, 0x1234, 0x5C3A), (where, ram.abi())
        return len(cases)


def main() -> int:
    targets = [(label, defines) for label, _next_target, defines in TARGETS]
    spxn = Path(os.environ.get("SPXN_DIR", "C:/dev/SpectraNext/driver"))
    if spxn.is_dir():
        targets.append(("SpectraNext", ("-DNETCHESSZX_SPECTRANEXT",
                                        "-DNETCHESSZX_FS_XFS", f"-I{spxn}")))
    else:
        print(f"SpectraNext layout skipped: no SPXN_DIR at {spxn}")
    for label, defines in targets:
        count = run_target(label, defines)
        print(f"Resident GUI geometry ASM vector passed ({label}, {count} cases)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
