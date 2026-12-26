#!/usr/bin/env python3
"""Compare the chess UX ports of src/spectrum/app/game_ux.inc, C and ASM.

app.c is compiled with the production resident flags twice: with the
hand-written Z80 (APP_UX_ASM=1, plus the session_fact_* entries of
transitions.inc it reads the local colour through, linked as real code) and
with its C reference (APP_UX_ASM=0), which also holds is_local_piece() and
cursor_try_square(), folded into the ASM. Both run under one harness.
spectrum_board_cell() is a stub that reads a 64-byte board from the case.
Every other callee is a stub that logs, in call order, its index, its
arguments (texts by content, a move buffer also by whether it lies in the
caller frame), the variables and the first bytes of local_input, and returns
a scripted result with the other registers and flags scrambled; after each
call a scripted variable may change. spectrum_append_text() is the real
helper and is not logged: the ASM writes the notice text itself, the text
notify_info() gets is what both must agree on. A case passes when both logs,
the result, the final state, SP, IX and IY match, no logged callee sees a
deeper stack under the ASM (per call), and the ASM reaches no deeper overall
(0xA5 sentinels).

A second pass marks every label and conditional branch of both versions;
every marker must be reached. A C-against-C run checks the harness first.
Seeded mutants of the ASM must each fail some case; a mutant that does not
assemble aborts the run. The harness core is c2asm_calls.Family.
"""

from __future__ import annotations

import random

from c2asm_calls import FACT_STORAGE, Family, Layout, pair_harness, pair_stub_text

ENTRIES = (
    "spectrum_ux_selectable",
    "spectrum_ux_selection_notice",
    "spectrum_ux_move_intent",
    "cursor_reset_default_square",
)
RETURNS = (True, False, True, False)
REFERENCE = (
    "is_local_piece",
    "spectrum_ux_selectable",
    "spectrum_ux_selection_notice",
    "spectrum_ux_move_intent",
    "cursor_try_square",
    "cursor_reset_default_square",
)
LAYOUT = Layout(
    variables=(("_netchesszx_local_color", 1), ("_spectrum_editor_active", 1)),
    args=4,
    li=8,
    data=64,
    queue=8,
    mut_pairs=8,
)
COLOR, EDITOR = 0, 1  # variable offsets
BATCH = 100

STUBS = (
    ("_spectrum_board_cell", "CELL", "cell"),
    ("_notify_info", "TEXT", "v"),
    ("_notify_error", "PTEXT", "v"),
    ("_spectrum_board_is_legal_move", "FTEXT", "q"),
    ("_notify_local_move_rejected", "", "v"),
    ("_cursor_hide", "", "v"),
    ("_cursor_show", "", "v"),
    ("_cursor_home", "HL", "v"),
    ("_netchesszx_input_edit_key_overlay", "L", "editor"),
    ("_send_local_move", "SMOVE", "q"),
)
ARGUMENTS = {
    "": "",
    "HL": "    call log_hl\n",
    "L": "    ld a,l\n    call log_a\n",
    "TEXT": "    call log_str\n",
    "PTEXT": "    call log_hl\n    call log_str\n",
    # HL = a move text: whether it lies in the caller frame, then its text.
    "FTEXT": "    call log_frame\n    call log_str\n",
    # (move), caller-cleared: the same from the stack.
    "SMOVE": """    ld hl,(sp_probe)
    inc hl
    inc hl
    ld a,(hl)
    inc hl
    ld h,(hl)
    ld l,a
    call log_frame
    call log_str
""",
    # (row, col) as one stack word: both, kept in E and D.
    "CELL": """    ld hl,(sp_probe)
    inc hl
    inc hl
    ld b,2
    call log_block
    dec hl
    ld d,(hl)
    dec hl
    ld e,(hl)
""",
}
RESULTS = {
    "v": "    jp scramble\n",
    "q": "    jp stub_queue\n",
    # The board byte at row E, column D, or '.' off the board.
    "cell": f"""    ld a,e
    cp 8
    jr nc,cell_off
    ld a,d
    cp 8
    jr nc,cell_off
    ld a,e
    add a,a
    add a,a
    add a,a
    add a,d
    ld e,a
    ld d,0
    ld hl,case_buf+{LAYOUT.k_data}
    add hl,de
    ld a,(hl)
    jr cell_done
cell_off:
    ld a,0x2e
cell_done:
    push af
    call scramble
    pop af
    ld l,a
    ret
""",
    # The edit overlay sets the editor mode: the next queue byte.
    "editor": """    call queue_pop
    ld (_spectrum_editor_active),a
    jp scramble
""",
}
EXTRA = (
    FACT_STORAGE
    + """_netchesszx_session_state: DEFS 25
_spectrum_app_overlay_load_error:
    DEFM "Overlay load error"
    DEFB 0
; The real helper (asm/spectrum/text.asm), unlogged.
_spectrum_append_text:
    pop af
    pop de
    pop bc
    push af
append_copy:
    ld a,(bc)
    inc bc
    ld (de),a
    inc de
    or a
    jr nz,append_copy
    dec de
    ex de,hl
    ret
"""
)


def ux_harness(cover: bool, entries) -> str:
    return pair_harness(
        LAYOUT,
        cover,
        entries,
        RETURNS,
        BATCH,
        log_size=1400,
        depth_size=96,
        frame_size=6,
        extra=EXTRA,
    )


# --- Cases -------------------------------------------------------------------

PIECES = b"PNBRQKpnbrqk"
ODD = bytes(
    (0x00, 0x20, 0x40, 0x41, 0x5A, 0x5B, 0x60, 0x61, 0x7A, 0x7B, 0x80, 0xC1, 0xE1, 0xFF)
)
COLORS = (0, 1)
MUT_VALUES = (0x01, 0x80, 0xFF, 0x02)


def cell(row: int, col: int) -> int:
    return row | (col << 8)


def own(color: int) -> bytes:
    return PIECES[:6] if color == 0 else PIECES[6:]


def enemy(color: int) -> bytes:
    return PIECES[6:] if color == 0 else PIECES[:6]


def board(rng: random.Random, fill: float = 0.4) -> bytearray:
    return bytearray(
        rng.choice(PIECES) if rng.random() < fill else 0x2E for _ in range(64)
    )


def mutations(rng: random.Random) -> list[tuple[int, int, int]]:
    if rng.random() < 0.5:
        return []
    return [
        (call, rng.choice((COLOR, EDITOR, COLOR, 7)), rng.choice(MUT_VALUES))
        for call in range(LAYOUT.mut_pairs)
        if rng.random() < 0.3
    ]


def case(
    rng,
    kind,
    hl=0,
    args=b"\0\0\0\0",
    color=None,
    editor=None,
    data=None,
    queue=None,
    mut=None,
) -> bytes:
    li = bytes(rng.randrange(256) for _ in range(LAYOUT.li))
    return LAYOUT.record(
        kind,
        hl,
        args,
        {
            "_netchesszx_local_color": rng.choice((0, 0, 1, 1, 0x80, 2))
            if color is None
            else color,
            "_spectrum_editor_active": rng.choice((0, 1, 2, 3, 0x82))
            if editor is None
            else editor,
        },
        li,
        bytes(board(rng) if data is None else data),
        bytes(rng.choice((0, 1, 2, 3, 0x80, 0xFF)) for _ in range(LAYOUT.queue))
        if queue is None
        else bytes(queue) + bytes(LAYOUT.queue - len(queue)),
        mutations(rng) if mut is None else mut,
    )


def move_args(from_cell: int, to_cell: int) -> bytes:
    return from_cell.to_bytes(2, "little") + to_cell.to_bytes(2, "little")


def directed(rng: random.Random) -> list[tuple[str, bytes]]:
    out = []
    # Selectable and notice: every square with empty, own and enemy pieces,
    # and every piece kind and boundary byte on a few squares.
    for kind in (0, 1):
        for color in COLORS + (0x80,):
            for square in range(64):
                row, col = divmod(square, 8)
                pieces = b"." + bytes(
                    (rng.choice(own(color)), rng.choice(enemy(color)))
                )
                if color in COLORS:
                    pieces += bytes((rng.choice(ODD),))
                for piece in pieces:
                    data = board(rng)
                    data[square] = piece
                    out.append(
                        (
                            f"k{kind} c{color} sq{square} {piece:02x}",
                            case(
                                rng,
                                kind,
                                cell(row, col),
                                color=color,
                                data=data,
                                mut=[],
                            ),
                        )
                    )
            for piece in PIECES + ODD + b".":
                for square in (0, 7, 36, 63):
                    row, col = divmod(square, 8)
                    data = board(rng)
                    data[square] = piece
                    out.append(
                        (
                            f"k{kind} c{color} piece {piece:02x}",
                            case(rng, kind, cell(row, col), color=color, data=data),
                        )
                    )
    # Move intent: every source square; promotions both ways, legal or not,
    # with and without the editor preview; near misses send.
    for color in COLORS:
        for square in range(64):
            row, col = divmod(square, 8)
            target = rng.randrange(64)
            out.append(
                (
                    f"move from {square}",
                    case(
                        rng,
                        2,
                        args=move_args(cell(row, col), cell(*divmod(target, 8))),
                        color=color,
                    ),
                )
            )
    for piece, from_row, to_row in ((0x50, 1, 0), (0x70, 6, 7)):
        for col in range(8):
            for to_col in {col, max(col - 1, 0), min(col + 1, 7)}:
                for legal in (0, 1, 0x80):
                    for editor in (0, 1, 2, 3, 0x82):
                        data = board(rng)
                        data[from_row * 8 + col] = piece
                        out.append(
                            (
                                f"promote {piece:02x} c{col}>{to_col} l{legal} e{editor}",
                                case(
                                    rng,
                                    2,
                                    args=move_args(
                                        cell(from_row, col), cell(to_row, to_col)
                                    ),
                                    data=data,
                                    queue=[legal, editor],
                                ),
                            )
                        )
    for piece in (0x50, 0x70, 0x51, 0x71, 0x30, 0x10, 0x2E, 0x4B, 0x6B, 0xD0, 0xF0):
        for to_row in range(8):
            for sent in (0, 1, 2, 3, 0x80, 0xFF):
                col = rng.randrange(8)
                from_row = rng.randrange(8)
                data = board(rng)
                data[from_row * 8 + col] = piece
                out.append(
                    (
                        f"move {piece:02x} to row {to_row} sent {sent}",
                        case(
                            rng,
                            2,
                            args=move_args(
                                cell(from_row, col), cell(to_row, rng.randrange(8))
                            ),
                            data=data,
                            queue=[sent, 2],
                        ),
                    )
                )
    # Default square: the first, the second, one scanned square, none.
    for color in COLORS + (0x80, 2):
        side = 0 if color == 0 else 1
        first, second = (6, 4) if side == 0 else (1, 3)
        for which in ("first", "second", "both", "none"):
            data = bytearray(rng.choice(enemy(side) + b"..") for _ in range(64))
            if which in ("first", "both"):
                data[first * 8 + 4] = rng.choice(own(side))
            if which in ("second", "both"):
                data[second * 8 + 4] = rng.choice(own(side))
            if which == "none" and rng.random() < 0.5:
                data = bytearray(b"." * 64)
            out.append(
                (
                    f"default {which} c{color}",
                    case(rng, 3, color=color, data=data, mut=[]),
                )
            )
        for square in range(64):
            data = bytearray(rng.choice(enemy(side) + b"...") for _ in range(64))
            data[square] = rng.choice(own(side))
            if rng.random() < 0.3:
                later = rng.randrange(square, 64)
                data[later] = rng.choice(own(side))
            out.append(
                (
                    f"default scan {square} c{color}",
                    case(rng, 3, color=color, data=data, mut=[]),
                )
            )
    # The colour changes after a board read.
    for call in range(4):
        for kind in (0, 1, 3):
            data = board(rng, 0.6)
            out.append(
                (
                    f"colour flip after call {call} k{kind}",
                    case(
                        rng,
                        kind,
                        cell(rng.randrange(8), rng.randrange(8)),
                        data=data,
                        mut=[(call, COLOR, 1)],
                    ),
                )
            )
    return out


def cases(rng: random.Random) -> list[tuple[str, bytes]]:
    result = directed(rng)
    for n in range(2000):
        kind = rng.randrange(4)
        hl = cell(rng.randrange(8), rng.randrange(8))
        args = move_args(
            cell(rng.randrange(8), rng.randrange(8)),
            cell(rng.randrange(8), rng.randrange(8)),
        )
        result.append(
            (f"random-{n}", case(rng, kind, hl, args, data=board(rng, rng.random())))
        )
    # Mixed order: the mutant probe (the first batches) then covers every kind.
    rng.shuffle(result)
    return result


# (description, pattern, replacement) on the ASM text; each must match once
# and fail some case.
MUTANTS = (
    # spectrum_ux_selectable and its shared helpers
    (
        "cell argument",
        r"(_spectrum_ux_selectable:\s+push\s+hl\s+call\s+_spectrum_board_cell\s+pop\s+af\s+)ld\s+h,l",
        r"\1ld h,a",
    ),
    ("white side inverted", r"jr\s+z,ux_local_white", "jr nz,ux_local_white"),
    ("black base", r"sub\s+0x20", "sub 0x1f"),
    ("white base", r"sub\s+0x41", "sub 0x40"),
    ("letter range", r"cp\s+26", "cp 27"),
    ("boolean result", r"(sbc\s+a,a\s+)and\s+1", r"\1and 3"),
    ("rank character", r"ld\s+a,0x38", "ld a,0x39"),
    ("file character", r"add\s+a,0x61", "add a,0x60"),
    ("rank from the column", r"(ld\s+a,0x38\s+)sub\s+l", r"\1sub h"),
    # spectrum_ux_selection_notice
    ("empty piece", r"cp\s+0x2e", "cp 0x2f"),
    (
        "empty branch",
        r"(cp\s+0x2e\s+)jr\s+z,ux_notice_square",
        r"\1jr nz,ux_notice_square",
    ),
    ("own piece prefix", r"ld\s+bc,ux_text_sel", "ld bc,ux_text_empty"),
    ("own piece branch", r"(ld\s+bc,ux_text_sel\s+)jr\s+nz", r"\1jr z"),
    ("side line inverted", r"jp\s+z,_notify_info", "jp nz,_notify_info"),
    ("black line", r"ld\s+hl,ux_text_black", "ld hl,ux_text_white"),
    ("notice name", r"(ld\s+\(hl\),)e", r"\1d"),
    ("notice copy", r"(ld\s+\(hl\),a\s+)inc\s+hl(\s+inc\s+bc)", r"\1nop\2"),
    ("notice NUL", r"(ld\s+\(hl\),d\s+inc\s+hl\s+)ld\s+\(hl\),a", r"\1ld (hl),b"),
    ("notice frame", r"ld\s+hl,10(\s+add\s+hl,sp)", r"ld hl,8\1"),
    ("Empty text", r'DEFM\s+"Empty "', 'DEFM "Empty:"'),
    ("Sel text", r'DEFM\s+"Sel "', 'DEFM "Sel:"'),
    ("WHITE text", r'DEFM\s+"You play WHITE"', 'DEFM "You play WHITF"'),
    ("BLACK text", r'DEFM\s+"You play BLACK"', 'DEFM "You play BLACL"'),
    # spectrum_ux_move_intent
    (
        "intent source cell",
        r"(push\s+de\s+push\s+hl\s+call\s+_spectrum_board_cell\s+pop\s+)de(\s+ld\s+a,l\s+pop\s+)hl",
        r"\1hl\2de",
    ),
    ("white pawn", r"xor\s+0x50", "xor 0x51"),
    ("white pawn branch", r"jr\s+z,ux_intent_row", "jr nz,ux_intent_row"),
    ("black pawn", r"cp\s+0x20", "cp 0x21"),
    ("black pawn row", r"ld\s+a,7", "ld a,6"),
    ("target row", r"cp\s+l(\s+jr\s+nz,ux_intent_text)", r"cp h\1"),
    (
        "promotion row branch",
        r"(cp\s+l\s+)jr\s+nz,ux_intent_text",
        r"\1jr z,ux_intent_text",
    ),
    ("promotion piece", r"ld\s+c,0x71", "ld c,0x72"),
    ("move target", r"(push\s+bc\s+call\s+ux_name\s+push\s+hl\s+)ex\s+de,hl", r"\1"),
    ("promotion test", r"jr\s+nz,ux_intent_promote", "jr z,ux_intent_promote"),
    (
        "send frame",
        r"(call\s+_send_local_move\s+pop\s+af\s+ux_intent_ret:\s+pop\s+bc\s+pop\s+bc\s+)pop\s+bc",
        r"\1",
    ),
    ("illegal promotion", r"jr\s+nz,ux_intent_legal", "jr z,ux_intent_legal"),
    ("rejected result", r"ld\s+l,1(\s+jr\s+ux_intent_ret)", r"ld l,2\1"),
    ("cursor hidden", r"call\s+_cursor_hide", "nop"),
    ("local_input copy", r"\+2\s*\),hl", "+3),hl"),
    ("promotion command", r"ld\s+l,0x90", "ld l,0x91"),
    ("preview mode", r"cp\s+2(\s+jr\s+z,ux_intent_editing)", r"cp 3\1"),
    ("preview branch", r"jr\s+z,ux_intent_editing", "jr nz,ux_intent_editing"),
    (
        "overlay error text",
        r"ld\s+hl,_spectrum_app_overlay_load_error",
        "ld hl,_spectrum_app_overlay_load_error+1",
    ),
    ("cursor shown", r"call\s+_cursor_show", "nop"),
    ("editing result", r"ld\s+l,3", "ld l,2"),
    # cursor_reset_default_square
    (
        "white first square",
        r"ld\s+hl,0x0406(\s+jr\s+z,ux_default_first)",
        r"ld hl,0x0405\1",
    ),
    ("side inverted", r"jr\s+z,ux_default_first", "jr nz,ux_default_first"),
    ("black first row", r"ld\s+l,1(\s+ux_default_first:)", r"ld l,2\1"),
    ("second square", r"xor\s+2", "xor 3"),
    (
        "second square skipped",
        r"(ld\s+l,a\s+)call\s+ux_default_try(\s+ld\s+hl,0)",
        r"\1nop\2",
    ),
    ("scan start", r"ld\s+hl,0(\s+ux_default_scan:)", r"ld hl,1\1"),
    ("columns", r"bit\s+3,h", "bit 2,h"),
    ("rows", r"bit\s+3,l", "bit 2,l"),
    ("column reset", r"ld\s+h,0(\s+inc\s+l)", r"ld h,1\1"),
    ("home square", r"ld\s+hl,0x0406(\s+jp\s+_cursor_home)", r"ld hl,0x0407\1"),
    ("try result", r"(or\s+a\s+)ret\s+z(\s+pop\s+af)", r"\1ret nz\2"),
    ("try keeps the square", r"(ld\s+a,l\s+)pop\s+hl(\s+or\s+a\s+ret)", r"\1pop de\2"),
    ("search not ended", r"pop\s+af(\s+jp\s+_cursor_home)", r"nop\1"),
)

FAMILY = Family(
    "ux",
    "APP_UX_ASM",
    ENTRIES,
    RETURNS,
    ENTRIES,
    REFERENCE,
    ux_harness,
    pair_stub_text(STUBS, ARGUMENTS, RESULTS),
    MUTANTS,
    BATCH,
    probe_batches=12,
)


def main() -> int:
    return FAMILY.main(cases(random.Random(0x5A17)))


if __name__ == "__main__":
    raise SystemExit(main())
