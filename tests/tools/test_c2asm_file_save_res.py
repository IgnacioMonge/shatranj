#!/usr/bin/env python3
"""Compare FILE saves and Y/N notices with the resident C reference.
Classic and SpectraNext format the prompt in FILEUI before app.c checks
whether to show it. Next still builds it in app.c."""

from __future__ import annotations

import itertools
from pathlib import Path

from c2asm_calls import Case, Stub, check
from test_c2asm_fileui_entry_ovl import OVERLAY_TARGETS, function_text

NAME = 0x5EB2  # NETCHESSZX_LOWRAM_LOCAL_INPUT_ADDR
CPU, PEND, FD = "_setup_restart_requested", "_spectrum_journal_pend", "_spectrum_journal_fd"
CONFIRM = "_confirm_action"
PLY = "_netchesszx_session_state"
EXTRA = f"""
{CPU}: DEFB 0
{PEND}: DEFB 0
{FD}: DEFB 0
{CONFIRM}: DEFB 0
{PLY}: DEFS 24
_app_submit_game_ply:
    ld hl,({PLY})
    ret
_spectrum_journal_warning_text:
    DEFM "History incomplete"
    DEFB 0
_spectrum_app_overlay_load_error:
    DEFM "File read failed"
    DEFB 0
_spectrum_fileui_selected_name:
    ld hl,{NAME}
    ret
"""
LOG_TEXT = """
    ld hl,(a_hl)
log_text:
    ld a,(hl)
    call log_a
    ld a,(hl)
    inc hl
    or a
    jr nz,log_text
"""
STUBS = (
    Stub("local_save_game", "LH"),
    Stub("spectrum_fileui_rerender"),
    Stub("about_restore_game"),
    Stub("notify_error", body=LOG_TEXT),
)
SLOTS = [b"%02d" % n for n in range(1, 11)] + [b"C%d" % n for n in range(1, 10)] + [b"CA"]


def with_formatter(label: str, module: str, tmp: Path) -> str:
    if label == "Next":
        return module
    formatter = function_text("fileui_format_prompt", dict(OVERLAY_TARGETS)[label], tmp, label)
    entry = "_fileui_overwrite_prompt:"
    pick = f"{entry}\n    ld hl,{NAME}\n    call _fileui_format_prompt"
    return module.replace(entry, pick) + formatter + "\n"


def name(text: bytes) -> dict[str, bytes]:
    # Poison the prompt so an omitted NUL cannot reuse an earlier case's.
    return {str(NAME): (text + b"\0").ljust(32, b"\xa5")}


def cases(label: str) -> list[Case]:
    out = []
    for slot, stamp in itertools.product(SLOTS, (b"", b"5AF930")):
        out.append(Case("fileui_overwrite_prompt", ret=0, init=name(slot + stamp)
                        | {CPU: b"\x00", PEND: b"\x80", FD: b"\x40", CONFIRM: b"\x00"}))
    # A note at ply 0 leaves PEND at 0: only the plies tell that game is empty.
    for pend, fd, cpu, ply in itertools.product((0, 1, 0x40, 0x80, 0x81, 0xC0),
                                                (0, 5, 0x40, 0x85), (3, 4, 12), (0, 1, 0x100)):
        out.append(Case("fileui_overwrite_prompt", ret=0, init=name(b"C3")
                        | {CPU: bytes([cpu]), PEND: bytes([pend]), FD: bytes([fd]),
                           PLY: ply.to_bytes(2, "little"), CONFIRM: b"\x00"}))
    for cpu, saved, drawn in itertools.product((0, 4), (0, 1), (0, 1, 0x80)):
        out.append(Case("fileui_save_selected", ret=0, init=name(b"C3" if cpu else b"03")
                        | {CONFIRM: b"\x0d", CPU: bytes([cpu])},
                        calls=[(saved, {}), (drawn, {})]))
    return out


MUTANTS = (
    (r"jr\s+z,fss_refresh", "jr nz,fss_refresh"),
    (r"(and\s+)4", r"\g<1>2"),
    (r"(_app_submit_game_ply\s+ld\s+a,)h", r"\1l"),
    (r"or\s+\(hl\)", "nop"),
    (r"(and\s+)0x40", r"\g<1>0x80"),
    (r"(ld\s+a,)13", r"\g<1>12"),
    (r"jr\s+z,fop_verb", "jr nz,fop_verb"),
    (r"jr\s+z,fop_kind", "jr nz,fop_kind"),
    (r"(cp\s+)0x41", r"\g<1>0x42"),
    (r"(cp\s+)0x30", r"\g<1>0x31"),
    (r"fop_kind:", "fop_kind:\n    inc de"),
    (r"xor\s+a", "ld a,1"),
    (r"bit\s+3,\s*a", "bit 2,a"),
    (r"(bit\s+3,\s*a\s+)ret\s+nz", r"\1ret z"),
    (r"ret\s+nz", "ret z"),
)


def main() -> None:
    functions = ("fileui_save_selected", "fileui_overwrite_prompt")
    check(
        "file_save",
        "src/spectrum/app/app.c",
        functions,
        functions,
        "-DAPP_FILE_KEYS_ASM=0",
        stubs=lambda label: STUBS,
        watch=lambda label: [(CONFIRM, 1), (str(NAME), 9), (str(NAME + 32), 1)],
        prepare_asm=with_formatter,
        cases=cases,
        mutants=MUTANTS,
        extra=EXTRA,
        defines=("-DATLAS_PGN_TEXT",),
    )


if __name__ == "__main__":
    main()
