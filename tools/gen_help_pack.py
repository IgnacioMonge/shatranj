#!/usr/bin/env python3
"""Generate the 3072-byte (8 x 384 B) Shatranj right-panel ikkle-4 Help pack.

Record format (decoded by asm/overlay/menu_logic/help_render.asm):
  0x00                         end of record (padded with 0x00 to 384 bytes)
  0x01, row                    horizontal divider via draw_right_hline(row)
  abs_y (>= 32), half_col, attr, ASCII bytes..., 0x00
                               direct _spectrum_render_ikkle_abs_at span
"""

from __future__ import annotations

import argparse
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
UI_ASSETS = ROOT / "assets/spectrum/ui_runtime_assets.asm"

HELP_PAGE_SIZE = 384
HELP_PAGE_COUNT = 8
HELP_TOTAL_BYTES = HELP_PAGE_COUNT * HELP_PAGE_SIZE
HELP_TOPIC_SLOTS = 11

CMD_END = 0x00
CMD_HLINE = 0x01

RIGHT_HALF_MIN = 36
RIGHT_HALF_MAX = 64
BODY_LEFT_ATTR = 0x45
BODY_TEXT_ATTR = 0x07
HEADER_ATTR = 0x06
FOOTER_ATTR = 0x06
INDEX_NUM_ATTR = 0x45
INDEX_TEXT_ATTR = 0x07

# Special indices in timer_ikkle_packed that do not render their ASCII glyph
# (e.g. index 6 '&' and 32 '@' render a hollow box, 3..5 are custom HUD glyphs).
FORBIDDEN_CHARS = frozenset("#$%&@")


def _load_allowed_glyphs(ui_path: Path = UI_ASSETS) -> frozenset[str]:
    text = ui_path.read_text(encoding="ascii")
    if "timer_ikkle_packed:" not in text:
        raise ValueError(f"{ui_path}: timer_ikkle_packed not found")
    # Every printable ASCII char 32..95 (except forbidden HUD/box slots) is packed.
    return frozenset(chr(c) for c in range(32, 96) if chr(c) not in FORBIDDEN_CHARS)


def validate_span(
    abs_y: int,
    half_col: int,
    attr: int,
    text: str,
    *,
    allowed: frozenset[str],
    context: str,
) -> bytes:
    if not text:
        raise ValueError(f"{context}: empty text span")
    if not (32 <= abs_y <= 164):
        raise ValueError(f"{context}: abs_y {abs_y} outside rows 4..20 (32..164)")
    if not (RIGHT_HALF_MIN <= half_col < RIGHT_HALF_MAX):
        raise ValueError(f"{context}: half_col {half_col} outside {RIGHT_HALF_MIN}..{RIGHT_HALF_MAX - 1}")
    if half_col + len(text) > RIGHT_HALF_MAX:
        raise ValueError(
            f"{context}: '{text}' (col {half_col}, len {len(text)}) reaches half_col "
            f"{half_col + len(text)} > {RIGHT_HALF_MAX}"
        )
    if not (0 <= attr <= 0xFF):
        raise ValueError(f"{context}: invalid attr {attr:#x}")
    bad = [ch for ch in text if ch not in allowed]
    if bad:
        raise ValueError(f"{context}: unsupported ikkle-4 char(s) {bad!r} in {text!r}")
    return bytes([abs_y, half_col, attr]) + text.encode("ascii") + b"\x00"


def encode_index_page(allowed: frozenset[str]) -> bytes:
    buf = bytearray()
    buf += validate_span(34, 37, HEADER_ATTR, "SHATRANJ HELP", allowed=allowed, context="p0 header")
    buf += bytes([CMD_HLINE, 5])
    topics = (
        "CONNECTION SETUP",
        "GAME SETUP",
        "BOARD + MOVES",
        "TEXT LINE + OFFERS",
        "TOP MENU (CAPS+1)",
        "SAVES, FILES + LINKS",
        "REVIEW SETUP/PLAY",
    )
    for idx, title in enumerate(topics):
        row = 6 + idx
        abs_y = row * 8 + 2
        buf += validate_span(abs_y, 36, INDEX_NUM_ATTR, f"{idx + 1}.", allowed=allowed, context=f"p0 t{idx + 1} num")
        buf += validate_span(abs_y, 39, INDEX_TEXT_ATTR, title, allowed=allowed, context=f"p0 t{idx + 1} title")
    buf += bytes([CMD_HLINE, 14])
    quick = (
        ("EDIT ", "GAME: CAPS+1 FOR MENU"),
        ("SPACE", "PICK PIECE / SQUARE"),
        ("ENTER", "TYPE MOVE OR CHAT"),
        ("BREAK", "CAPS+SPC CLOSES / NO"),
    )
    for idx, (key, desc) in enumerate(quick):
        abs_y = 122 + idx * 6
        buf += validate_span(abs_y, 36, BODY_LEFT_ATTR, key, allowed=allowed, context=f"p0 q{idx} key")
        buf += validate_span(abs_y, 42, BODY_TEXT_ATTR, desc, allowed=allowed, context=f"p0 q{idx} desc")
    buf += validate_span(162, 37, FOOTER_ATTR, "UP/DN+ENT  1-7  BREAK: EXIT", allowed=allowed, context="p0 footer")
    buf.append(CMD_END)
    if len(buf) > HELP_PAGE_SIZE:
        raise ValueError(f"Help index page exceeds {HELP_PAGE_SIZE} bytes ({len(buf)})")
    return bytes(buf).ljust(HELP_PAGE_SIZE, b"\x00")


def encode_topic_page(
    page_num: int,
    header: str,
    lines: tuple[tuple[str, str], ...],
    allowed: frozenset[str],
) -> bytes:
    buf = bytearray()
    buf += validate_span(34, 37, HEADER_ATTR, header.ljust(21), allowed=allowed, context=f"p{page_num} header")
    buf += bytes([CMD_HLINE, 5])
    if len(lines) > 18:
        raise ValueError(f"Help page {page_num} has {len(lines)} lines, max 18")
    for idx, (label, desc) in enumerate(lines):
        abs_y = 50 + idx * 6
        if abs_y + 3 > 159:
            raise ValueError(f"Help page {page_num} line {idx} reaches y={abs_y + 3} > 159")
        lbl = label.rstrip()
        if lbl:
            if len(lbl) > 5:
                raise ValueError(f"p{page_num} l{idx} label '{lbl}' exceeds 5 half-cols")
            buf += validate_span(abs_y, 36, BODY_LEFT_ATTR, lbl, allowed=allowed, context=f"p{page_num} l{idx} lbl")
        dsc = desc.rstrip()
        if dsc:
            buf += validate_span(abs_y, 42, BODY_TEXT_ATTR, dsc, allowed=allowed, context=f"p{page_num} l{idx} desc")
    for idx in range(len(lines), HELP_TOPIC_SLOTS):
        abs_y = 50 + idx * 6
        buf += validate_span(abs_y, 36, BODY_LEFT_ATTR, " ", allowed=allowed, context=f"p{page_num} l{idx} blank")
    buf += validate_span(162, 36, FOOTER_ATTR, f"<> {page_num}/7 I: INDEX  BREAK: EXIT", allowed=allowed, context=f"p{page_num} footer")
    buf.append(CMD_END)
    if len(buf) > HELP_PAGE_SIZE:
        raise ValueError(f"Help page {page_num} ({header}) exceeds {HELP_PAGE_SIZE} bytes ({len(buf)})")
    return bytes(buf).ljust(HELP_PAGE_SIZE, b"\x00")


TOPICS: tuple[tuple[str, tuple[tuple[str, str], ...]], ...] = (
    (
        "1. CONNECTION SETUP",
        (
            ("GAME ", "CREATE / JOIN / REVIEW"),
            ("LINK ", "DIRECT: IP + PORT"),
            ("", "MQTT: ROOM + BROKER"),
            ("MATCH", "SPECTRANEXT 1.2+ LOBBY"),
            ("TIME ", "RTC OR UTC OFFSET"),
            ("NAME ", "10 CHARS MAX"),
            ("KEYS ", "UP/DOWN MOVE FOCUS"),
            ("", "LEFT/RIGHT WITHIN ROW"),
            ("", "ENTER/SPC SET OR EDIT"),
            ("SAVE ", "STORE / EDIT: CHANGE"),
            ("START", "CONNECT / REVIEW: LOAD"),
        ),
    ),
    (
        "2. GAME SETUP",
        (
            ("NOTAT", "COORD E2E4 / SAN E4"),
            ("COLOR", "WHITE/BLACK (NOT JOIN)"),
            ("VIEW ", "2D / 3D"),
            ("SOUND", "ON/OFF (REVIEW: OFF)"),
            ("BOARD", "5 COLOR THEMES"),
            ("SET  ", "ULA PIECES BY VIEW"),
            ("2D   ", "BERRY SPICY PIXEL"),
            ("3D   ", "CLASSIC ISOMET SCULPT"),
            ("NEXT ", "CALIF MPCHESS TOTOY"),
            ("HINT ", "LEGAL DOTS IN PLAY"),
            ("HELP ", "OPENS THIS MANUAL"),
        ),
    ),
    (
        "3. BOARD + MOVES",
        (
            ("MOVE ", "ARROWS / QAOP / 5-8"),
            ("SPACE", "PICK PIECE, THEN PLAY"),
            ("", "SAME SQUARE CANCELS"),
            ("PROMO", "<> OR Q/R/B/N + ENTER"),
            ("HINTS", "DOTS ON LEGAL SQUARES"),
            ("FLIP ", "ROTATES BOARD VIEW"),
            ("VIEW ", "TOGGLES 2D / 3D BOARD"),
            ("ENTER", "OPENS > INPUT LINE"),
            ("BREAK", "CANCELS > OR PICK"),
        ),
    ),
    (
        "4. TEXT LINE + OFFERS",
        (
            ("ENTER", "OPENS > PROMPT LINE"),
            ("MOVE ", "TYPE E2E4 OR SAN (E4)"),
            ("", "PRESS ENTER TO SEND"),
            ("CHAT ", "OTHER TEXT SENDS CHAT"),
            ("OFFER", "CAPS+1 -> OFFER TAB"),
            ("TKBCK", "REQUEST 1-PLY UNDO"),
            ("DRAW ", "OFFER OR ACCEPT DRAW"),
            ("RESGN", "CONFIRM WITH Y"),
            ("NOTE ", "ADD NOTE TO SAVED STJ"),
            ("BREAK", "CLOSES > PROMPT"),
        ),
    ),
    (
        "5. TOP MENU (CAPS+1)",
        (
            ("OPEN ", "EDIT (CAPS+1) TOGGLES"),
            ("TABS ", "LEFT/RIGHT PICK TAB"),
            ("ITEMS", "UP/DN + ENTER/SPC GO"),
            ("FILE ", "SAVE/LOAD/FAV BROWSER"),
            ("NTWRK", "DISCN OR RESET MATCH"),
            ("OFFER", "TKBCK DRAW RESGN NOTE"),
            ("THEME", "BOARD ASSET HINTS FLIP"),
            ("", "VIEW + MUTE/SOUND"),
            ("STATS", "RECORD + GAME CLOCK"),
            ("INFO ", "HELP MANUAL / ABOUT"),
        ),
    ),
    (
        "6. SAVES + LINKS",
        (
            ("FILE ", "OPENS SAVED GAMES DIR"),
            ("", "STJ PLAY / PGN STUDY"),
            ("ENTER", "SAVE OR LOAD SLOT"),
            ("F KEY", "TOGGLES * FAVOURITE"),
            ("E KEY", "ERASES SELECTED FILE"),
            ("S KEY", "SAVE / OVERWRITE? Y/N"),
            ("NET  ", "DIRECT TCP OR MQTT"),
            ("", "ROOM CODE RECONNECTS"),
            ("SYNC ", "AUTO RECOVERY ON DROP"),
            ("BREAK", "CANCELS WAIT OR EXIT"),
        ),
    ),
    (
        "7. REVIEW SETUP/PLAY",
        (
            ("LIST ", "ALL / PGN / SAVED"),
            ("AUTO ", "PLAY ON LOAD"),
            ("EVERY", "1-99 SEC WITH AUTO ON"),
            ("NOTES", "SHOW MOVE COMMENTS"),
            ("INFO ", "SHOW GAME DETAILS"),
            ("KEYS ", "O/P STEP, Q/A 1ST/LAST"),
            ("TAB  ", "FILE PLAY THEME HELP"),
            ("FILE ", "OPEN ANOTHER PGN / STJ"),
            ("PLAY ", "START/STOP OR GOTO"),
            ("THEME", "BOARD ASSET FLIP VIEW"),
            ("", "COORD/SAN"),
        ),
    ),
)


def build_help_pack(ui_path: Path = UI_ASSETS) -> bytes:
    allowed = _load_allowed_glyphs(ui_path)
    records = [encode_index_page(allowed)]
    for idx, (header, lines) in enumerate(TOPICS, start=1):
        records.append(encode_topic_page(idx, header, lines, allowed))
    pack = b"".join(records)
    if len(pack) != HELP_TOTAL_BYTES:
        raise AssertionError(f"help pack {len(pack)} bytes != {HELP_TOTAL_BYTES}")
    return pack


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    pack = build_help_pack()
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_bytes(pack)
    print(f"[OK] {args.out}: {len(pack)} bytes ({HELP_PAGE_COUNT} pages x {HELP_PAGE_SIZE} B)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
