#!/usr/bin/env python3
"""Run the FILE browser row renderer and free slot search of fileui_ovl.c on
a Z80.

fileui_ovl.c is linked twice: FILEUI (game mode) and REVIEW_FILES
(-DFILEUI_REVIEW). Each mode is compiled with its ASM row renderer and with
FILEUI_ASM_KERNELS=0, the C reference. The same rows go through both, and the
specs the renderer receives must match byte for byte and the expected text.
"""

from __future__ import annotations

import tempfile
from pathlib import Path

from c2asm_vectors import (
    INTERPRETER,
    LOG_ADDR,
    compile_module,
    link_and_run,
)
from asm_harness import ROOT
from asm_data import parse_defb_with_offsets

SOURCE = ROOT / "src/spectrum/overlay/fileui_ovl.c"
SPEC = 28  # 3 header bytes, 24 text cells, NUL

OPS = r"""
op_table:
    DEFW op_row
    DEFW op_gen

; DEFB slot, DEFW name: fileui_row(slot, name); the renderer logs the spec.
op_row:
    call fetch
    ld c, a
    call fetch_word
    push de
    ld a, c
    push af
    inc sp
    call _fileui_row
    pop af
    inc sp
    call check_ixiy
    jp next_op

_spectrum_render_ikkle_at:
    ld b, SPEC
    jp log_block
"""

# DEFW used slots, DEFB setup_restart_requested: fileui_gen_slot(out); logs the
# action and the text.
GEN = r"""
op_gen:
    call fetch_word
    ld (_spectrum_fileui_used_mask), de
    call fetch
    ld (_setup_restart_requested), a
    ld hl, gen_out
    ld (hl), 0xa5
    inc hl
    ld (hl), 0xa5
    inc hl
    ld (hl), 0xa5
    dec hl
    dec hl
    call _fileui_gen_slot
    ld a, l
    call log_a
    ld hl, gen_out
    ld b, 3
    call log_block
    jp next_op
gen_out: DEFS 3
_spectrum_fileui_used_mask: DEFW 0
_setup_restart_requested: DEFB 0
; z88dk libsrc/l/sdcc helper of the C reference (IX relative, keeps BC).
____sdcc_2_copy_src_mhl_dst_deix:
    push ix
    ex (sp), hl
    add hl, de
    ex de, hl
    pop hl
    ld a, (hl)
    ld (de), a
    inc hl
    inc de
    ld a, (hl)
    ld (de), a
    ret
"""
GEN_MASKS = [(1 << n) - 1 for n in range(11)] + [0x3FE, 0x155, 0x1FF, 0xFDFF, 0xFFFF]

# (label, name bytes or None) in the order the script renders them.
NAMES = (
    ("game1", b"015AF930\0"),
    ("cpu1", b"C15AF930\0"),
    ("cpu10", b"CA5AF930\0"),
    ("game10", b"10VCVN59\0"),
    ("undated", b"02000000\0"),
    ("one_minute", b"03000001\0"),
    ("lower", b"04abcd12\0"),
    ("controls", b"05 \xff&V99\0"),
    ("pgn", b"MYGAME\0\0P"),
    ("pgn_full", b"ABCDEFGH" + b"P"),
    ("pgn_empty", b"\0\0\0\0\0\0\0\0P"),
    ("starred_pgn", b"ABCDEFGH" + bytes((ord("P") | 128,))),
    ("starred_stj", b"015AF930" + bytes((128,))),
    ("free", None),
)


def build_script() -> tuple[str, list[str]]:
    lines, data, order = [], [], []
    for slot in range(10):
        for label, name in NAMES:
            if slot not in (0, 9) and label not in ("game1", "free"):
                continue
            target = f"name_{label}" if name is not None else "0"
            lines.append(f"    DEFB 1, {slot}\n    DEFW {target}")
            order.append(f"{label}@{slot}")
    for label, name in NAMES:
        if name is not None:
            data.append(f"name_{label}: DEFB {', '.join(str(b) for b in name)}")
    script = "script:\n" + "\n".join(lines) + "\n    DEFB 0\n" + "\n".join(data) + "\n"
    return script, order


def expected(label: str, slot: int, review: bool) -> bytes:
    name = dict(NAMES)[label]
    if name is None:
        attr, text = 7, b"" if review else b"-FREE-"
    elif review and (name[8] & 127) == ord("P"):
        attr, text = 5, name[:8].split(b"\0")[0]
    else:
        attr = 5
        text = b"GAME" + (b"10" if name[1:2] == b"0" else name[1:2])
        if name[:1] == b"C":
            text = b"CPU " + (b"10" if name[1:2] == b"A" else name[1:2])
        text = text.ljust(9)
        stamp = name[2:8]
        if stamp != b"000000":

            def b32(c: int) -> int:
                return (c - 55 if c >= 0x41 else c - 48) & 0xFF

            def two(v: int) -> bytes:
                return bytes((0x30 + v // 10, 0x30 + v % 10))

            text += (
                two(b32(stamp[2]))
                + b"-"
                + two(b32(stamp[1]))
                + b"-"
                + two((b32(stamp[0]) + 20) & 0xFF)
                + b" "
                + two(b32(stamp[3]))
                + b":"
                + stamp[4:6]
            )
    if review:
        text = (b"*" if name is not None and name[8] & 128 else b" ") + text
        text = (
            text.ljust(25)
            + (b"PGN" if name is not None and (name[8] & 127) == ord("P") else b"STJ")
            if name is not None
            else b""
        )
    return bytes((9 + slot, 4, attr)) + text.ljust(28 if review else 24) + b"\0"


def run_mode(
    label: str, defines: tuple[str, ...], review: bool, runtime_review: bool = False
) -> None:
    spec = 32 if review else 28
    script, order = build_script()
    state = (
        f"_spectrum_fileui_review: DEFB {1 if review else 0}\n"
        if runtime_review
        else ""
    )
    harness = (
        f"LOG_ADDR EQU 0x{LOG_ADDR:04x}\nSPEC EQU {spec}\n"
        + INTERPRETER
        + OPS
        + state
        + script
    )
    game = not review or runtime_review
    publics = ("_fileui_row",)
    if game:
        publics += ("_fileui_gen_slot",)
        harness = harness.replace(
            "\n    DEFB 0\n",
            "".join(
                f"\n    DEFB 2\n    DEFW {mask}\n    DEFB {cpu}"
                for cpu in (3, 4)
                for mask in GEN_MASKS
            )
            + "\n    DEFB 0\n",
        ).replace("script:\n", GEN + "script:\n")
    else:
        harness = harness.replace("    DEFW op_gen\n", "")
    logs = {}
    with tempfile.TemporaryDirectory(prefix="c2asm_fileui_") as name:
        tmp = Path(name)
        for kind, extra in (("asm", ()), ("c", ("-DFILEUI_ASM_KERNELS=0",))):
            module = compile_module(SOURCE, tmp / f"fileui_{kind}.asm", defines + extra)
            if kind == "asm":
                assert "_fileui_two:" not in module and "_fileui_b32:" not in module
            logs[kind] = link_and_run(tmp, kind, module, harness, publics)
    assert logs["asm"] == logs["c"], f"{label}: ASM and C reference rows differ"
    rows = spec * len(order)
    want = b""
    for cpu in (False, True) if game else ():
        for mask in GEN_MASKS:
            free = next((n for n in range(1, 11) if not mask >> (n - 1) & 1), 0)
            name = b"C" + b"-123456789A"[free : free + 1] if cpu else b"%02d" % free
            want += bytes((4 if cpu else 2,)) + name + b"\0" if free else b"\0\xa5\xa5\xa5"
    assert logs["asm"][rows:] == want, (label, logs["asm"][rows:], want)
    for index, tag in enumerate(order):
        case, slot = tag.split("@")
        got = logs["asm"][index * spec : (index + 1) * spec]
        want = expected(case, int(slot), review)
        assert got == want, (label, tag, got, want)
    print(f"FILE row ASM vector passed: {label} ({len(order)} rows)")


def main() -> None:
    for target, asset_dir, defines in (
        ("Classic", "spectrum", ("-DNETCHESSZX_HIGH_SCRATCH",)),
        ("Next", "next", ("-DNETCHESSZX_NEXT", "-DNETCHESSZX_NEXT_BANKING")),
    ):
        assets, offsets = parse_defb_with_offsets(
            (ROOT / "assets" / asset_dir / "ui_runtime_assets.asm").read_text()
        )
        star = offsets["timer_ikkle_packed"] + 2 * (ord("*") - 32)
        assert assets[star : star + 2] == bytes((0x4E, 0xA0)), (
            f"{target}: favourite glyph"
        )
        run_mode(f"{target} FILEUI", defines, review=False)
        run_mode(f"{target} REVIEW_FILES", (*defines, "-DFILEUI_REVIEW"), review=True)
    run_mode(
        "SpectraNext FILEUI(game)",
        ("-DNETCHESSZX_SPECTRANEXT",),
        review=False,
        runtime_review=True,
    )
    run_mode(
        "SpectraNext FILEUI(review)",
        ("-DNETCHESSZX_SPECTRANEXT",),
        review=True,
        runtime_review=True,
    )


if __name__ == "__main__":
    main()
