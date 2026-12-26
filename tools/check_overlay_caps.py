#!/usr/bin/env python3
"""Check source-level overlay resident-symbol capabilities."""

from __future__ import annotations

import argparse
import json
import re
import sys
from itertools import product
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))

from gen_overlay_defs import (  # noqa: E402
    LINK_ONLY_SYMBOLS,
    OPTIONAL_SYMBOLS,
    PORT_OPTIONAL_SYMBOLS,
    REQUIRED_SYMBOLS,
)
from build_overlays import overlay_specs  # noqa: E402


DEFAULT_POLICY = Path("docs/overlay_capabilities.json")

ASM_KNOWN = (
    set(REQUIRED_SYMBOLS) | set(LINK_ONLY_SYMBOLS)
    | set(OPTIONAL_SYMBOLS) | set(PORT_OPTIONAL_SYMBOLS)
)
C_KNOWN = {name[1:] if name.startswith("_") else name for name in ASM_KNOWN}

LOCAL_OVERLAY_NAMES = {
    "review_io_ovl": "review_io",
    "review_info_ovl": "review_info",
    "review_ovl": "review",
    "study_ovl": "study",
    "review_pgn_ovl": "review_pgn",
    "pgn_text_ovl": "pgn_text",
    "pgn_tag_ovl": "pgn_tag",
    "pgn_san_ovl": "pgn_san",

    "board_apply_ovl": "board",
    "config_ovl": "config",
    "control_ovl": "control",
    "direct_ovl": "direct",
    "fileui_ovl": "fileui",
    "gui_log_ovl": "gui_log",
    "input_edit_ovl": "input_edit",
    "menu_config_ovl": "menu_config",
    "mqtt_connect_ovl": "mqtt_connect",
    "mqtt_tx_ovl": "mqtt_tx",
    "recovery_ovl": "recovery",
    "recovery_clock_ovl": "recovery",
    "restore_ovl": "restore",
    "setup_ovl": "setup",
    "status_ovl": "status",
    "time_ovl": "time",
}
# Sources whose overlay is not their folder or file name
# (tools/build_overlays.py); a shared one is checked against each overlay.
SHARED_OVERLAY_SOURCES = {
    "asm/overlay/edit/edit_buf.asm": ("setup", "time_config"),
    "asm/overlay/storage/overwrite.asm": ("pgn_text",),
    "src/spectrum/overlay/review_notes_ovl.c": ("board",),
    "src/spectrum/overlay/spxn_link_ovl.c": ("direct",),
    "src/spectrum/overlay/spxn_connect_ovl.c": ("direct", "mqtt_connect"),
}
INCLUDED_OVERLAY_SOURCES = {
    Path(source).as_posix(): spec.name.lower()
    for spec in overlay_specs({})
    for source in spec.extra_inputs
    if source.endswith(("_ovl.c", ".inc"))
}

ASM_EXTERN_RE = re.compile(r"^\s*EXTERN\s+(.+)", re.IGNORECASE)
ASM_DEFC_RE = re.compile(
    r"^\s*DEFC\s+(_spectrum_board_view_[A-Za-z0-9_]*)\s*=\s*([A-Za-z_][A-Za-z0-9_@.]*)"
)
C_TOKEN_RE = re.compile(r"\b[A-Za-z_][A-Za-z0-9_]*\b")
C_BLOCK_COMMENT_RE = re.compile(r"/\*.*?\*/", re.DOTALL)
C_LINE_COMMENT_RE = re.compile(r"//.*?$", re.MULTILINE)
C_INCLUDE_RE = re.compile(r'^\s*#\s*include\s*[<"]([^>"\n]+)[>"]', re.MULTILINE)
ASM_INCLUDE_RE = re.compile(r'^\s*INCLUDE\s+"([^"]+)"', re.IGNORECASE | re.MULTILINE)
C_DECLARATION_RE = re.compile(
    r"^[ \t]*(?!return\b)(?:extern\s+[^;{}#]+|"
    r"(?:[A-Za-z_]\w*[\s*]+)+[A-Za-z_]\w*\s*\([^;{}#]*\)[^;{}#]*);",
    re.MULTILINE,
)
C_DEFINE_RE = re.compile(
    r"^[ \t]*#[ \t]*define[ \t]+([A-Za-z_]\w*)(?:\([^\n]*?\))?[ \t]*([^\n]*)",
    re.MULTILINE,
)
# Resident code that an overlay carries and copies out: it runs after the
# overlay has returned, so the overlay capabilities do not apply to it.
STAGED_RESIDENT_SOURCES = {
    "asm/spectrum/computer_spxn_run.inc",
    "src/spectrum/study/study_run_asm.inc",
}
BANNED_SYMBOLS = {
    "spectrum_board_cells": "board snapshot pointer must not be imported by overlays",
    "_spectrum_board_cells": "board snapshot pointer must not be imported by overlays",
    "spectrum_board_apply_trusted_move": "overlay dispatcher must not be imported by overlays",
    "spectrum_gui_add_chat": "overlay dispatcher must not be imported by overlays",
    "spectrum_gui_add_move": "overlay dispatcher must not be imported by overlays",
    "netchesszx_session_format_busy": "overlay dispatcher must not be imported by overlays",
}


def strip_c_comments(text: str) -> str:
    text = C_BLOCK_COMMENT_RE.sub("", text)
    return C_LINE_COMMENT_RE.sub("", text)


def canonical_symbol(symbol: str) -> str:
    return symbol[1:] if symbol.startswith("_") else symbol


def classify(symbol: str) -> str:
    name = canonical_symbol(symbol)
    raw = symbol

    if raw.startswith(("___sdcc", "____sdcc", "__mul", "__div", "__mod")):
        return "runtime"
    if name.startswith("l_") or name.startswith("asm_"):
        return "runtime"
    if name in {
        "memcmp",
        "memcpy",
        "memset",
        "strcmp",
        "strcmp_callee",
        "strlen",
        "strlen_fastcall",
    }:
        return "libc"
    if name.startswith("spectrum_uart_"):
        return "uart"
    if name.startswith("spxtime_") or name.startswith("spxudp_"):
        return "spectranext_time"
    if name.startswith("spxn_"):
        return "spectranext_net"
    if name.startswith("esx_") or name.startswith("spxf_"):
        return "storage"
    if name.startswith("spectrum_net_") or name in {
        "last_ip",
        "net_wait_frame",
        "read_line",
        "reset_line_buf",
        "wait_for_prompt",
    }:
        return "net"
    if name.startswith("spectrum_mqtt_"):
        return "mqtt"
    if name.startswith("mqtt_"):
        return "mqtt"
    if name in {"spectrum_overlay_exec", "spectrum_overlay_exec_cached"}:
        return "overlay_exec"
    if name.startswith("spectrum_overlay_") or name == "overlay_code_slot":
        return "overlay"
    if name.startswith("spectrum_append_") or name == "spectrum_streq":
        return "text"
    if name == "spectrum_frame_wait":
        return "time"
    if name.startswith("spectrum_render_") or name in {
        "compute_square_bc",
        "compute_attr_base",
        "compute_screen_base",
        "font_packed",
        "font_lut",
        "set_square_attr_2x2",
        "render_square_hint_loaded",
        "board_row",
        "board_col",
        "tmp_attr",
    }:
        return "render"
    if name.startswith("spectrum_info_") or name.startswith("spectrum_setup_"):
        return "gui"
    if name.startswith("spectrum_gui_"):
        return "gui"
    if name.startswith(("spectrum_key_", "spectrum_input_")):
        return "input"
    if name.startswith("spectrum_board_view_"):
        return "board_view"
    if name.startswith("spectrum_board_") or name in {
        "side_to_move",
        "castle_rights",
        "ep_square",
        "netchesszx_hinted_rows",
    }:
        return "board"
    if name.startswith("direct_") or name in {
        "line_buf",
        "active_link",
        "line_pos",
    }:
        return "direct_state"
    if name in {
        "last_ply_seen",
        "spectrum_moves_header_shown",
        "move_line_count",
        "chat_line_count",
        "setup_choice",
        "setup_focus_choice",
        "setup_focus_board_theme",
        "setup_defined_mask",
        "setup_visible_mask",
        "setup_cursor",
        "setup_room_editing",
        "setup_edit_row",
        "setup_port_text",
        "setup_timezone_text",
        "setup_timezone_value",
        "setup_config_dirty",
        "setup_game_focus",
        "setup_time_focus",
        "setup_action_focus",
        "setup_edit_was_dirty",
        "setup_edit_backup",
        "spectrum_next_3d_start_view",
    }:
        return "gui_state"
    if name.startswith("netchesszx_session_"):
        return "session"
    if name.startswith("netchesszx_"):
        return "config"
    return "resident"


def overlays_for_path(path: Path) -> tuple[str, ...]:
    rel = path.as_posix()
    if rel in SHARED_OVERLAY_SOURCES:
        return SHARED_OVERLAY_SOURCES[rel]
    if rel in INCLUDED_OVERLAY_SOURCES:
        return (INCLUDED_OVERLAY_SOURCES[rel],)
    if rel.startswith("src/spectrum/overlay/") and path.suffix == ".c":
        name = LOCAL_OVERLAY_NAMES.get(path.stem)
        return (name,) if name else ()
    parts = path.parts
    if len(parts) >= 3 and parts[0] == "asm" and parts[1] == "overlay":
        group = parts[2]
        if group in {
            "review_io",
            "review",
            "study",
            "review_pgn",
            "pgn_text",
            "pgn_tag",
            "pgn_san",
            "review_files",

            "board",
            "about",
            "config",
            "control",
            "direct",
            "fileui",
            "journal",
            "gui_log",
            "hints",
            "input_edit",
            "menu_config",
            "menu_logic",
            "mqtt_connect",
            "mqtt_tx",
            "recovery",
            "setup",
            "time",
            "time_config",
            "status",
            "rules",
            "restore",
            "saveload",
        }:
            return (group,)
    return ()


def iter_sources(root: Path) -> list[Path]:
    paths: set[Path] = set()
    for base in (root / "src" / "spectrum" / "overlay", root / "asm" / "overlay"):
        if not base.exists():
            continue
        paths.update(
            path
            for path in base.rglob("*")
            if path.suffix in {".c", ".asm"} and path.name not in {"overlay.c"}
        )
    session = root / "src" / "spectrum" / "session"
    if session.exists():
        paths.update(session.glob("*_ovl.c"))
    paths.update(root / rel for rel in INCLUDED_OVERLAY_SOURCES if (root / rel).exists())
    return sorted(paths)


def local_sources(path: Path, root: Path) -> list[tuple[Path, bool]]:
    assembly = path.suffix == ".asm" or path.relative_to(root).parts[0] == "asm"
    pending = [path]
    seen: set[Path] = set()
    sources = []
    while pending:
        source = pending.pop().resolve()
        if source in seen:
            continue
        seen.add(source)
        sources.append((source, assembly))
        text = source.read_text(encoding="utf-8", errors="replace")
        if assembly:
            text = "\n".join(line.split(";", 1)[0] for line in text.splitlines())
            includes = ASM_INCLUDE_RE.findall(text)
            search = (source.parent, root, root / "build")
        else:
            includes = C_INCLUDE_RE.findall(strip_c_comments(text))
            search = (source.parent, root / "src")
        for name in includes:
            for base in search:
                candidate = (base / name).resolve()
                if candidate.is_relative_to(root) and candidate.is_file():
                    pending.append(candidate)
                    break
    return sources


def scan_c_sources(sources: list[tuple[Path, bool]]) -> dict[Path, set[str]]:
    tokens: dict[Path, set[str]] = {}
    macros = []
    for path, assembly in sources:
        if assembly:
            continue
        text = strip_c_comments(path.read_text(encoding="utf-8", errors="replace"))
        if path.suffix == ".h":
            # Declarations and unused macros expose names without importing them.
            text = C_DECLARATION_RE.sub("", text).replace("\\\n", "")
            macros.extend((path, match[1], match[2]) for match in C_DEFINE_RE.finditer(text))
            text = C_DEFINE_RE.sub("", text)
        tokens[path] = set(C_TOKEN_RE.findall(text))
    used = set().union(*tokens.values())
    while macros:
        pending = []
        for path, name, replacement in macros:
            if name not in used:
                pending.append((path, name, replacement))
                continue
            expanded = set(C_TOKEN_RE.findall(replacement))
            tokens[path].update(expanded)
            used.update(expanded)
        if len(pending) == len(macros):
            break
        macros = pending
    return {path: names & (C_KNOWN | BANNED_SYMBOLS.keys())
            for path, names in tokens.items()}


def scan_asm_symbols(path: Path) -> set[str]:
    text = path.read_text(encoding="utf-8", errors="replace")
    symbols = set()
    for raw_line in text.splitlines():
        line = raw_line.split(";", 1)[0]
        match = ASM_EXTERN_RE.match(line)
        if not match:
            continue
        for symbol in (name.strip() for name in match.group(1).split(",")):
            if symbol in ASM_KNOWN or canonical_symbol(symbol) in BANNED_SYMBOLS:
                symbols.add(symbol)
    return symbols


def load_policy(path: Path) -> dict[str, object]:
    return json.loads(path.read_text(encoding="utf-8"))


def scan_board_view_aliases(root: Path) -> dict[str, str]:
    aliases: dict[str, str] = {}
    path = root / "asm" / "spectrum" / "screen.asm"
    if not path.exists():
        return aliases
    for raw_line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = raw_line.split(";", 1)[0]
        match = ASM_DEFC_RE.match(line)
        if match:
            aliases[match.group(1)] = match.group(2)
    return aliases


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("."))
    parser.add_argument("--policy", type=Path, default=DEFAULT_POLICY)
    parser.add_argument("--report", action="store_true")
    parser.add_argument("--fail-debt", action="store_true")
    args = parser.parse_args(argv)

    root = args.root.resolve()
    policy = load_policy(args.policy)
    overlays = policy.get("overlays", {})
    expected_board_view_aliases = dict(policy.get("board_view_aliases", {}))
    actual_board_view_aliases = scan_board_view_aliases(root)
    unexpected = []
    unassigned = []
    debt = []
    seen = 0
    checked: set[tuple[str, Path, str]] = set()

    for symbol, target in sorted(actual_board_view_aliases.items()):
        expected = expected_board_view_aliases.get(symbol)
        if expected != target:
            unexpected.append(
                (
                    "resident",
                    "asm/spectrum/screen.asm",
                    symbol,
                    f"board_view_alias->{target}",
                )
            )
    for symbol, expected in sorted(expected_board_view_aliases.items()):
        if actual_board_view_aliases.get(symbol) != expected:
            unexpected.append(
                (
                    "resident",
                    "asm/spectrum/screen.asm",
                    symbol,
                    f"missing board_view_alias->{expected}",
                )
            )

    for path in iter_sources(root):
        rel = path.relative_to(root)
        names = overlays_for_path(rel)
        if not names:
            unassigned.append(rel.as_posix())
            continue
        sources = local_sources(path, root)
        c_symbols = scan_c_sources(sources)
        for overlay, (source, assembly) in product(names, sources):
            overlay_policy = overlays.get(overlay, {})
            allowed_caps = set(overlay_policy.get("allowed_caps", []))
            debt_caps = set(overlay_policy.get("debt_caps", {}).keys())
            allowed_symbols = set(overlay_policy.get("allowed_symbols", []))
            debt_symbols = set(overlay_policy.get("debt_symbols", {}).keys())
            rel = source.relative_to(root)
            if rel.as_posix() in STAGED_RESIDENT_SOURCES:
                continue
            symbols = scan_asm_symbols(source) if assembly else c_symbols[source]
            for symbol in sorted(symbols):
                if (overlay, source, symbol) in checked:
                    continue
                checked.add((overlay, source, symbol))
                seen += 1
                cap = classify(symbol)
                cname = canonical_symbol(symbol)
                if symbol in BANNED_SYMBOLS or cname in BANNED_SYMBOLS:
                    unexpected.append((overlay, rel.as_posix(), symbol, "banned"))
                    continue
                if (
                    cname in allowed_symbols
                    or symbol in allowed_symbols
                    or cap in allowed_caps
                ):
                    if args.report:
                        print(f"[OK] {overlay}: {rel.as_posix()} uses {symbol} ({cap})")
                    continue
                if cname in debt_symbols or symbol in debt_symbols or cap in debt_caps:
                    debt.append((overlay, rel.as_posix(), symbol, cap))
                    if args.report:
                        print(f"[DEBT] {overlay}: {rel.as_posix()} uses {symbol} ({cap})")
                    continue
                unexpected.append((overlay, rel.as_posix(), symbol, cap))

    if unexpected or unassigned or (args.fail_debt and debt):
        for rel in unassigned:
            print(f"[ERR] unassigned overlay source: {rel}", file=sys.stderr)
        for overlay, rel, symbol, cap in unexpected:
            print(
                f"[ERR] overlay {overlay}: {rel} imports {symbol} ({cap})",
                file=sys.stderr,
            )
        if args.fail_debt:
            for overlay, rel, symbol, cap in debt:
                print(
                    f"[ERR] overlay debt still present {overlay}: {rel} imports {symbol} ({cap})",
                    file=sys.stderr,
                )
        return 1

    print(
        f"[OK] overlay capabilities: no unexpected imports ({len(debt)} debt, {seen} checked)"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
