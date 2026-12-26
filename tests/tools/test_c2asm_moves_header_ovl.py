#!/usr/bin/env python3
"""Run the MOVES column header of status_ovl.c (MENU_LOGIC) on a Z80.

status_ovl.c is compiled with its ASM header and with STATUS_ASM_KERNELS=0,
the C reference. Both paint a simulated screen and their label calls are
logged; the logs must match byte for byte. The ASM run must also OR
moves_header_rows into the eight scanlines at the layout's disc bytes, in
the white and the black column, and leave every other byte alone.
"""

from __future__ import annotations

import re
import sys
import tempfile
from pathlib import Path

from c2asm_vectors import (
    INTERPRETER,
    LOG_ADDR,
    compile_module,
    link_and_run,
)
from asm_harness import ROOT

sys.path.insert(0, str(ROOT / "tools"))
from gen_ui_layout import layout_asm  # noqa: E402

SOURCE = ROOT / "src/spectrum/overlay/status_ovl.c"
SPAN = 16  # bytes logged per scanline, from two before the panel column
LABEL = 14  # row, column, attribute, ten cells, NUL

OPS = r"""
op_table:
    DEFW op_poke, op_fill, op_call, op_vram

; DEFB review: status_moves_header_ovl(ctx), then log L and the scanlines.
op_call:
    call fetch
    ld (ctx_byte), a
    ld hl, ctx_byte
    call _status_moves_header_ovl
    ld a, l
    call log_a
    call check_ixiy
    ld a, 0xfe
    call log_a
    ld hl, PIXELS - 2
    ld c, 8
call_rows:
    push hl
    ld b, SPAN
    call log_block
    pop hl
    inc h
    dec c
    jr nz, call_rows
    jp next_op

; DEFB value: fill the logged scanline spans.
op_vram:
    call fetch
    ld hl, PIXELS - 2
    ld c, 8
vram_rows:
    push hl
    ld b, SPAN
vram_fill:
    ld (hl), a
    inc hl
    djnz vram_fill
    pop hl
    inc h
    dec c
    jr nz, vram_rows
    jp next_op

_spectrum_gui_side_panels_visible:
    ld a, (side_visible)
    ld l, a
    ret

; Cache stubs: log 'W' or 'B' and the eleven text bytes, return the seed.
_moves_header_white_new:
    ld a, 0x57
    call log_a
    call log_text
    ld a, (white_new)
    ld l, a
    ret
_moves_header_black_new:
    ld a, 0x42
    call log_a
    call log_text
    ld a, (black_new)
    ld l, a
    ret

; Log eleven bytes: the text up to its NUL, then zeros.
log_text:
    ld bc, 0x0b00
log_text_loop:
    ld a, c
    or a
    jr nz, log_text_zero
    ld a, (hl)
    inc hl
    or a
    jr nz, log_text_put
    inc c
log_text_zero:
    xor a
log_text_put:
    call log_a
    djnz log_text_loop
    ret

_spectrum_render_ikkle_at:
    ld a, 0x52
    call log_a
    ld b, LABEL
    jp log_block

ctx_byte: DEFB 0
side_visible: DEFB 0
white_new: DEFB 0
black_new: DEFB 0
_netchesszx_local_color: DEFB 0
"""

OP_POKE, OP_FILL, OP_CALL, OP_VRAM = 1, 2, 3, 4


def layout(family: str) -> dict[str, int]:
    values: dict[str, int] = {}
    text = layout_asm(ROOT / f"src/spectrum/ui/layout_{family}.h")
    for name, expr in re.findall(r"^(\w+) EQU (.+)$", text, re.MULTILINE):
        try:
            values[name] = int(eval(expr, {}, values))  # noqa: S307 - generated EQUs
        except (NameError, SyntaxError):
            pass
    return values


def c_rows() -> list[list[int]]:
    source = SOURCE.read_text(encoding="utf-8")
    table = source.split("static const uint8_t moves_header_rows[8][4] = {", 1)[1]
    table = table.split("};", 1)[0]
    rows = [
        [int(v, 16) for v in re.findall(r"0x([0-9a-f]+)u", row)]
        for row in re.findall(r"\{([^}]*)\}", table)
    ]
    assert len(rows) == 8 and all(len(r) == 4 for r in rows)
    return rows


class Script:
    def __init__(self) -> None:
        self.lines: list[str] = []
        self.cases: list[tuple[str, int, int]] = []

    def poke(self, target: str, value: int) -> None:
        self.lines.append(f"    DEFB {OP_POKE}\n    DEFW {target}\n    DEFB {value}")

    def text(self, target: str, value: bytes, size: int = 11) -> None:
        self.lines.append(f"    DEFB {OP_FILL}\n    DEFW {target}\n    DEFB {size}, 0")
        for i, b in enumerate(value[:size]):
            self.poke(f"{target} + {i}", b)

    def call(self, tag: str, review: int, vram: int) -> None:
        self.lines.append(f"    DEFB {OP_VRAM}, {vram}")
        self.lines.append(f"    DEFB {OP_CALL}, {review}")
        self.cases.append((tag, review, vram))

    def source(self) -> str:
        return "script:\n" + "\n".join(self.lines) + "\n    DEFB 0\n"


def build_script() -> Script:
    s = Script()
    for review, visible, color, white, black, local, peer, vram, tag in (
        (1, 0, 0, 1, 1, b"ALICE", b"BOB", 0x00, "review"),
        (0, 0, 0, 1, 1, b"ALICE", b"BOB", 0x5A, "hidden"),
        (0, 1, 0, 1, 1, b"ALICE", b"BOB", 0xFF, "local_white"),
        (0, 1, 1, 1, 1, b"ALICE", b"BOB", 0x5A, "local_black"),
        (0, 1, 0, 1, 1, b"", b"BOB", 0x00, "no_local"),
        (0, 1, 1, 1, 1, b"", b"", 0x00, "no_names"),
        (0, 1, 0, 0, 1, b"CONSTANTIN", b"ABCDEFGHIJK", 0x81, "black_only"),
        (0, 1, 1, 1, 0, b"CONSTANTIN", b"Z", 0x24, "white_only"),
        (0, 1, 0, 0, 0, b"A", b"B", 0x00, "unchanged"),
    ):
        s.poke("side_visible", visible)
        s.poke("_netchesszx_local_color", color)
        s.poke("white_new", white)
        s.poke("black_new", black)
        s.text("PLAYER", local)
        s.text("PEER", peer)
        s.call(tag, review, vram)
    s.poke("side_visible", 1)
    s.poke("white_new", 1)
    s.poke("black_new", 1)
    s.text("PLAYER", b"ALICE")
    s.text("PEER", b"SHATRANJ")
    s.poke("_netchesszx_local_color", 0)
    s.call("cpu_black", 0, 0x00)
    s.poke("_netchesszx_local_color", 1)
    s.call("cpu_white", 0, 0x5A)
    s.call("cpu_review", 1, 0x00)
    return s


def expected_vram(review: int, visible: int, vram: int, lay: dict[str, int]) -> bytes:
    rows = c_rows()
    black = (
        lay["NETCHESSZX_MOVES_HEADER_BLACK_ICON_BYTE_COL"]
        - lay["NETCHESSZX_INFO_PANEL_COL"]
    )
    assert (
        lay["NETCHESSZX_MOVES_HEADER_DIVIDER_BYTE_COL"]
        == lay["NETCHESSZX_MOVES_HEADER_BLACK_ICON_BYTE_COL"]
    )
    out = b""
    for scan in range(8):
        span = bytearray([vram] * SPAN)
        if review or visible:
            for col, value in (
                (0, rows[scan][0]),
                (1, rows[scan][1]),
                (black, rows[scan][2]),
                (black + 1, rows[scan][3]),
            ):
                span[2 + col] |= value
        out += bytes(span)
    return out


def run_target(
    label: str, family: str, defines: tuple[str, ...], player: int, peer: int
) -> None:
    lay = layout(family)
    row = lay["NETCHESSZX_INFO_HEADER_ROW"]
    pixels = (
        0x4000
        + (row & 0x18) * 0x100
        + (row & 7) * 0x20
        + lay["NETCHESSZX_INFO_PANEL_COL"]
    )
    script = build_script()
    harness = (
        f"LOG_ADDR EQU 0x{LOG_ADDR:04x}\nPIXELS EQU 0x{pixels:04x}\nSPAN EQU {SPAN}\n"
        f"LABEL EQU {LABEL}\nPLAYER EQU 0x{player:04x}\nPEER EQU 0x{peer:04x}\n"
        + INTERPRETER
        + OPS
        + script.source()
    )
    logs = {}
    with tempfile.TemporaryDirectory(prefix="c2asm_moves_") as name:
        tmp = Path(name)
        for kind, extra in (("asm", ()), ("c", ("-DSTATUS_ASM_KERNELS=0",))):
            module = compile_module(SOURCE, tmp / f"status_{kind}.asm", defines + extra)
            if kind == "asm":
                assert "_moves_header_label:" not in module
            logs[kind] = link_and_run(
                tmp, kind, module, harness, (), ("_status_moves_header_ovl",)
            )
    assert logs["asm"] == logs["c"], f"{label}: ASM and C reference logs differ"

    log = logs["asm"]
    pos = 0
    params = {
        tag: values
        for tag, *values in (
            ("review", 1, 0, b"WHITE", b"BLACK", 1, 1, b"WHITE", b"BLACK"),
            ("hidden", 0, 0, b"", b"", 0, 0, None, None),
            ("local_white", 0, 1, b"ALICE", b"BOB", 1, 1, b"ALICE", b"BOB"),
            ("local_black", 0, 1, b"BOB", b"ALICE", 1, 1, b"BOB", b"ALICE"),
            ("no_local", 0, 1, b"WHITE", b"BOB", 1, 1, b"WHITE", b"BOB"),
            ("no_names", 0, 1, b"WHITE", b"BLACK", 1, 1, b"WHITE", b"BLACK"),
            (
                "black_only",
                0,
                1,
                b"CONSTANTIN",
                b"ABCDEFGHIJK",
                0,
                1,
                None,
                b"ABCDEFGHIJ",
            ),
            ("white_only", 0, 1, b"Z", b"CONSTANTIN", 1, 0, b"Z", None),
            ("unchanged", 0, 1, b"A", b"B", 0, 0, None, None),
            ("cpu_black", 0, 1, b"ALICE", b"SHATRANJ", 1, 1, b"ALICE", b"SHATRANJ"),
            ("cpu_white", 0, 1, b"SHATRANJ", b"ALICE", 1, 1, b"SHATRANJ", b"ALICE"),
            ("cpu_review", 1, 1, b"WHITE", b"BLACK", 1, 1, b"WHITE", b"BLACK"),
        )
    }
    for tag, review, vram in script.cases:
        _, visible, white, black, wnew, bnew, wlabel, blabel = params[tag]
        drawn = bool(review or visible)
        if drawn:
            for mark, text, new, cell, col in (
                (
                    b"W",
                    white,
                    wnew,
                    wlabel,
                    lay["NETCHESSZX_MOVES_HEADER_WHITE_TEXT_COL"],
                ),
                (
                    b"B",
                    black,
                    bnew,
                    blabel,
                    lay["NETCHESSZX_MOVES_HEADER_BLACK_TEXT_COL"],
                ),
            ):
                assert log[pos : pos + 1] == mark, (tag, mark)
                assert log[pos + 1 : pos + 12].split(b"\0")[0] == text, (
                    tag,
                    log[pos : pos + 12],
                )
                pos += 12
                if new:
                    spec = (
                        bytes((row, col, lay["NETCHESSZX_ATTR_STATUS"]))
                        + cell.ljust(10)
                        + b"\0"
                    )
                    assert log[pos : pos + 1 + LABEL] == b"R" + spec, (
                        tag,
                        log[pos : pos + 15],
                    )
                    pos += 1 + LABEL
        assert log[pos : pos + 1] == b"\x01", (tag, "return")
        pos += 1
        assert log[pos : pos + 1] == b"\xfe", (tag, "vram marker")
        pos += 1
        assert log[pos : pos + 8 * SPAN] == expected_vram(review, visible, vram, lay), (
            tag
        )
        pos += 8 * SPAN
    assert pos == len(log), (pos, len(log))
    print(f"MOVES header ASM vector passed: {label} ({len(script.cases)} cases)")


def main() -> None:
    run_target("Classic", "zx", ("-DNETCHESSZX_HIGH_SCRATCH",), 0x65DF, 0x65EA)
    run_target(
        "Next",
        "next",
        ("-DNETCHESSZX_NEXT", "-DNETCHESSZX_NEXT_BANKING"),
        0x3F30,
        0x3F3B,
    )


if __name__ == "__main__":
    main()
