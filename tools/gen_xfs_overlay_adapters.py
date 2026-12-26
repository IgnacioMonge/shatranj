#!/usr/bin/env python3
"""Write the SpectraNext XFS adapter once per overlay, with only what it calls.

The driver's adapters/xfs_compat.asm links every esx_* entry into every
overlay copy. Each overlay listed in OVERLAY_ENTRIES gets its own aggregate
instead: the driver members it reaches from the entries it calls, unmodified
and in the driver aggregate's order, because mkdir falls through into
mkdir_selected, opendir into opendir_selected and commit into path_result.
The dependencies are each member's archive-mode EXTERN list (the one the
driver's spectranext_xfs.lib resolves) plus the labels its jumps and loads
name. The members the resident loader already has (RESIDENT) stay out and the
overlay calls those.

OUTPUT stays the whole adapter (INCLUDE of the driver file) for any XFS
overlay without an entry list. A list that misses an entry the resident lacks
fails that overlay's link.

usage: gen_xfs_overlay_adapters.py ADAPTER OUTPUT
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

sys.dont_write_bytecode = True

_TOOLS = Path(__file__).resolve().parent
if str(_TOOLS) not in sys.path:
    sys.path.insert(0, str(_TOOLS))

from gen_overlay_atlas import replace_if_changed  # noqa: E402

# Adapter entries each overlay's objects leave undefined (z88dk-z80nm, SpectraNext
# build of f913a44). The data names (_esx_handle, _esx_buf, ...) come from the
# bindings member, which every aggregate links.
OVERLAY_ENTRIES: dict[str, tuple[str, ...]] = {
    "BOARD": (
        "_esx_fopen", "_esx_fcreate", "_esx_fopen_update", "_esx_fread",
        "_esx_fwrite", "_esx_fclose", "_esx_mkdir",
    ),
    "SAVELOAD": (
        "_esx_fopen", "_esx_fcreate", "_esx_fopen_update", "_esx_fopen_write_trunc",
        "_esx_fread", "_esx_fwrite", "_esx_fclose", "_esx_funlink", "_esx_frename",
        "_esx_mkdir", "_esx_commit", "_spxn_xfs_fseek", "_esx_fseek_end",
    ),
    # FILEUI includes both game and review modes on SpectraNext.
    "FILEUI": ("_esx_opendir", "_esx_readdir", "_esx_fclose",
                     "_esx_fopen", "_esx_fcreate", "_esx_frename", "_esx_commit", "_esx_fread", "_esx_mkdir"),
    "CONTROL": (
        "_esx_fopen", "_esx_fcreate", "_esx_fopen_update", "_esx_fread",
        "_esx_fwrite", "_esx_fclose", "_esx_funlink", "_esx_mkdir",
        "_spxn_xfs_fseek",
    ),
    "CONFIG": (
        "_esx_fopen", "_esx_fread", "_esx_fclose", "_esx_mkdir", "_esx_opendir",
        "_esx_commit",
    ),
    "RECOVERY": (
        "_esx_fopen", "_esx_fopen_write_trunc", "_esx_fread", "_esx_fwrite",
        "_esx_fclose", "_esx_funlink", "_esx_frename", "_esx_mkdir",
        "_spxn_xfs_fseek",
    ),
    "REVIEW_IO": (
        "_esx_fopen", "_esx_fcreate", "_esx_fopen_update", "_esx_fread",
        "_esx_fwrite", "_esx_fclose", "_esx_funlink", "_esx_mkdir",
    ),
    "PGN_TEXT": ("_esx_fopen", "_esx_fclose", "_esx_frename", "_esx_funlink"),
}
ALWAYS = ("bindings",)
# Defined by asm/esxdos/xfs_loader_spectranext.asm with the driver's contracts.
RESIDENT = (
    "_esx_fopen", "_esx_fread", "_esx_fclose", "_spxn_xfs_fseek",
    "xfs_open", "xfs_select_slot0", "xfs_clear_state", "xfs_publish_handle",
)
# The driver aggregate runs on into its open here.
FALLS_INTO_OPEN = "fopen_write_trunc"

_MEMBER_RE = re.compile(r'^\s*INCLUDE\s+"\.\./lib/xfs_compat/(\w+)\.asm"', re.M)
_COMMON_RE = re.compile(r'^\s*INCLUDE\s+"\.\./lib/xfs_compat/common\.inc"', re.M)
_LABEL_RE = re.compile(r"^(\w+):", re.M)
_ARCHIVE_RE = re.compile(r"IFNDEF\s+SPXN_AGGREGATE(.*?)ENDIF", re.S)
_EXTERN_RE = re.compile(r"\bEXTERN\s+(\w+)")
_OPERAND_RE = re.compile(r"^\s+(?:jp|jr|call|djnz|ld)\s+(.*)$", re.M | re.I)
_NAME_RE = re.compile(r"[A-Za-z_]\w*")


def overlay_adapter_path(base: Path, overlay: str) -> Path:
    """build/xfs_compat.asm -> build/xfs_compat_fileui.asm for FILEUI."""
    return base.with_name(f"{base.stem}_{overlay.lower()}{base.suffix}")


class Driver:
    """The driver aggregate's member order and each member's dependencies."""

    def __init__(self, adapter: Path) -> None:
        self.adapter = adapter.resolve()
        self.lib = self.adapter.parent.parent / "lib" / "xfs_compat"
        text = self.adapter.read_text(encoding="utf-8")
        if not _COMMON_RE.search(text):
            raise SystemExit(f"[ERR] {adapter}: no lib/xfs_compat/common.inc include")
        self.order = _MEMBER_RE.findall(text)
        if not self.order:
            raise SystemExit(f"[ERR] {adapter}: no lib/xfs_compat members")
        self.labels: dict[str, set[str]] = {}
        self.names: dict[str, set[str]] = {}
        for member in self.order:
            source = re.sub(r";.*", "", (self.lib / f"{member}.asm").read_text(encoding="utf-8"))
            self.labels[member] = set(_LABEL_RE.findall(source))
            archive = _ARCHIVE_RE.search(source)
            names = set(_EXTERN_RE.findall(archive.group(1))) if archive else set()
            for operands in _OPERAND_RE.findall(source):
                names.update(_NAME_RE.findall(operands))
            self.names[member] = names
        self.owner = {label: member for member, labels in self.labels.items()
                      for label in labels}
        self.resident = {self.owner[name] for name in RESIDENT if name in self.owner}

    def members_for(self, entries: tuple[str, ...]) -> list[str]:
        missing = [entry for entry in entries if entry not in self.owner]
        if missing:
            raise SystemExit(f"[ERR] {self.adapter}: no member defines {' '.join(missing)}")
        absent = [member for member in ALWAYS if member not in self.labels]
        if absent:
            raise SystemExit(f"[ERR] {self.adapter}: no member {' '.join(absent)}")
        needed: set[str] = set()
        pending = [self.owner[entry] for entry in entries] + list(ALWAYS)
        while pending:
            member = pending.pop()
            if member in needed or member in self.resident:
                continue
            needed.add(member)
            pending.extend(self.owner[name] for name in self.names[member]
                           if name in self.owner)
        return [member for member in self.order if member in needed]

    def aggregate(self, overlay: str, entries: tuple[str, ...]) -> str:
        members = self.members_for(entries)
        left_out = [member for member in self.order if member not in members]
        lib = self.lib.as_posix()
        lines = [
            f"; Generated by tools/gen_xfs_overlay_adapters.py for {overlay}; do not edit.",
            f"; Driver aggregate: {self.adapter.as_posix()}",
            f"; Entries called: {' '.join(entries)}",
            f"; Left out: {' '.join(left_out) or 'nothing'}",
            f'INCLUDE "{lib}/common.inc"',
            "IFNDEF SPXN_AGGREGATE",
            "defc SPXN_AGGREGATE=1",
            "ENDIF",
        ]
        called = set().union(*(self.names[member] for member in members))
        if FALLS_INTO_OPEN in members:
            called.add("xfs_open")
        lines.extend(f"EXTERN {name}" for name in RESIDENT if name in called)
        for member in members:
            lines.append(f'INCLUDE "{lib}/{member}.asm"')
            if member == FALLS_INTO_OPEN:
                lines.append("    jp xfs_open")
        return "\n".join(lines) + "\n"


def write_adapters(adapter: Path, output: Path) -> list[Path]:
    driver = Driver(adapter)
    output.parent.mkdir(parents=True, exist_ok=True)
    written = [output]
    output.write_text(f'INCLUDE "{driver.adapter.as_posix()}"\n', encoding="utf-8")
    for overlay, entries in OVERLAY_ENTRIES.items():
        path = overlay_adapter_path(output, overlay)
        replace_if_changed(path, driver.aggregate(overlay, entries).encode("utf-8"))
        written.append(path)
    return written


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print(__doc__.strip().splitlines()[-1], file=sys.stderr)
        return 2
    write_adapters(Path(argv[0]), Path(argv[1]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
