#!/usr/bin/env python3
"""Run the file browser's resident overlay calls (src/spectrum/fileui/fileui.c)
as hand-written Z80 and as their C (FILEUI_EXEC_ASM=0) on the three targets:
open, refresh, page turn, favourite and the refresh after an erase."""

from __future__ import annotations

import itertools

from c2asm_calls import Case, Stub, check

CONTEXT = 0x5FE0
SEL, REVIEW, COUNT = "_fileui_sel", "_spectrum_fileui_review", "_spectrum_fileui_count"
PAGE, MASK = "_fileui_page", "_spectrum_fileui_used_mask"
EXTRA = f"""
PUBLIC _spectrum_overlay_context
_spectrum_overlay_context EQU {CONTEXT}
PUBLIC _spectrum_fileui_used_mask
{SEL}: DEFB 0
{REVIEW}: DEFB 0
{COUNT}: DEFB 0
{PAGE}: DEFW 0
{MASK}: DEFW 0
"""
ACTIONS = (0, 1, 2, 5, 0xFD, 0xFE, 0xFF)


def call(result: int, action: int, **writes: int):
    cells = {f"{CONTEXT + 3}": bytes([action])}
    if "count" in writes:
        cells[COUNT] = bytes([writes["count"]])
    return result, cells


def cases(label: str) -> list[Case]:
    out = []
    for review, page, (sel, count) in itertools.product(
        (0, 1), (0, 1, 0x100), ((0, 0), (3, 10), (9, 4), (9, 10), (4, 5), (5, 5))
    ):
        init = {
            SEL: bytes([sel]),
            REVIEW: bytes([review]),
            PAGE: page.to_bytes(2, "little"),
            COUNT: b"\x07",
        }
        first = [call(1, 0, count=count), call(0, 1), call(1, 0xFF), call(1, 5)]
        for start in first:
            for then in (call(1, 0), call(1, 0xFF), call(0, 0)):
                out.append(
                    Case("spectrum_fileui_rerender", init=init, calls=[start, then, then])
                )
    for review, name in itertools.product(
        (0, 1),
        (
            "spectrum_fileui_open_render",
            "spectrum_fileui_open_review",
            "spectrum_fileui_erase_completed",
            "fileui_turn_page",
            "fileui_toggle_favourite",
        ),
    ):
        init = {SEL: b"\x03", REVIEW: bytes([review]), PAGE: b"\x02\x01"}
        for action in ACTIONS:
            for then in ((1, 0), (1, 1), (1, 0xFE), (1, 0xFF), (0, 0)):
                out.append(
                    Case(
                        name,
                        hl=0x6608,
                        init=init,
                        calls=[call(1, action), call(*then), call(*then), call(1, 0)],
                    )
                )
        out.append(Case(name, hl=0x6608, init=init, calls=[call(0, 0)]))
    return out


MUTANTS = (
    (r"(sub\s+)0x45(\s+cp\s+3)", r"\g<1>0x46\2"),
    (r"(_fileui_turn_page:\s+ld\s+a,)l", r"\1h"),
    (r"(ld\s+hl,0x01)66", r"\g<1>46"),
    (r"(ld\s+hl,0x00)66", r"\g<1>46"),
    (r"(cp\s+0xfe\s+ret\s+)nc", r"\1c"),
    (r"(ld\s+l,)9(\s+call\s+_fileui_turn)", r"\g<1>8\2"),
    (r"call\s+c,\s*fileui_key_paint", "call nc,fileui_key_paint"),
    (r"(cp\s+)5(\s+jr\s+nz,fileui_exec_action)", r"\g<1>4\2"),
    (r"(cp\s+0x66\s+ret\s+)nz", r"\1z"),
    (r"(ld\s+hl,0x01)47", r"\g<1>45"),
    (r"(ld\s+a,)1(\s+defb\s+0x11)", r"\g<1>0\2"),
)


def main() -> None:
    check(
        "fileui_exec",
        "src/spectrum/fileui/fileui.c",
        # The key dispatcher owns the repaint tail of the refresh.
        ("fileui_exec_asm", "spectrum_fileui_send_key"),
        (
            "fileui_exec",
            "fileui_open",
            "spectrum_fileui_open_render",
            "spectrum_fileui_open_review",
            "fileui_turn_page",
            "spectrum_fileui_rerender",
            "fileui_toggle_favourite",
            "spectrum_fileui_erase_completed",
        ),
        "-DFILEUI_EXEC_ASM=0",
        stubs=lambda label: [
            Stub("spectrum_overlay_exec_cached", "LH"),
            Stub("spectrum_saveload_repair"),
            Stub("spectrum_render_fileui_select", "LH"),
            Stub("netchesszx_setup_nav_key_alias", "L"),
        ],
        watch=lambda label: [(str(CONTEXT), 8), (SEL, 1), (REVIEW, 1), (PAGE, 2)],
        cases=cases,
        mutants=MUTANTS,
        extra=EXTRA,
    )


if __name__ == "__main__":
    main()
