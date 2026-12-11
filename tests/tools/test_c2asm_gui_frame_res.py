#!/usr/bin/env python3
"""Run the resident GUI frame cluster of src/spectrum/ui/gui.c as the
hand-written Z80 of Classic and Next and as its C (GUI_FRAME_ASM=0):
spectrum_gui_present_tick, notify_internal, spectrum_gui_set_turn_label,
spectrum_gui_set_status, render_game_timer_only and spectrum_gui_draw_status,
with the C helpers the ASM folds in (build_status_line, render_notice,
move_marker_render/clear/place) on the C side.

Scripted stubs stand in for every callee and log, in call order, the
arguments and the bytes their pointer arguments reach. Both builds must
leave the same marker, notice, timer and low-RAM state, log the same calls,
hand the stack arguments of notify_internal back unchanged, keep SP, IX and
IY, and the ASM may not reach deeper into the stack than the C. Seeded
mutants of the ASM text must fail."""

from __future__ import annotations

import random
import re
import tempfile
from pathlib import Path

from c2asm_vectors import TARGETS, Vector, compile_functions
from test_c2asm_session_presence_res import helpers
from test_spectrum_asm_vectors import ROOT

SOURCE = "src/spectrum/ui/gui.c"
ASM_NAMES = (
    "spectrum_gui_set_status",
    "render_game_timer_only",
    "spectrum_gui_set_turn_label",
    "notify_internal",
    "spectrum_gui_present_tick",
    "spectrum_gui_draw_status",
)
C_NAMES = (
    "build_status_line",
    "spectrum_gui_set_status",
    "render_game_timer_only",
    "move_marker_render",
    "move_marker_clear",
    "move_marker_place",
    "spectrum_gui_set_turn_label",
    "render_notice",
    "notify_internal",
    "spectrum_gui_present_tick",
    "spectrum_gui_draw_status",
)
# Reported sizes: (label, ASM functions, C functions with the folded helpers)
GROUPS = (
    (
        "set status",
        ("spectrum_gui_set_status",),
        ("spectrum_gui_set_status", "build_status_line"),
    ),
    ("game timer", ("render_game_timer_only",), ("render_game_timer_only",)),
    (
        "turn marker",
        ("spectrum_gui_set_turn_label",),
        (
            "spectrum_gui_set_turn_label",
            "move_marker_clear",
            "move_marker_place",
            "move_marker_render",
        ),
    ),
    (
        "notice",
        ("notify_internal", "spectrum_gui_draw_status"),
        ("notify_internal", "render_notice", "spectrum_gui_draw_status"),
    ),
    ("present tick", ("spectrum_gui_present_tick",), ("spectrum_gui_present_tick",)),
)

OPS = ("tick", "notify", "turn", "status", "timer", "draw")
STATE = 12  # mode, frames, visible, y, col, help, about, force, ticks, error, success, lines
CASE = 23
LOG_MAX = 64
RECORD = STATE + 1 + 29 + 24 + 5 + 1 + LOG_MAX + 8
BATCH = 160
ABI = b"\x00\xff\x34\x12\x3a\x5c"


def lowram(name: str) -> int:
    text = (ROOT / "src/spectrum/lowram_map.h").read_text(encoding="utf-8")
    return int(re.search(rf"#define {name} (0x[0-9a-fA-F]+)u?\b", text).group(1), 16)


NOTICE = lowram("NETCHESSZX_LOWRAM_NOTICE_TEXT_ADDR")
SAVE = lowram("NETCHESSZX_LOWRAM_GAME_TIMER_SAVE_ADDR")


def build_pool() -> tuple[bytes, dict[int, int]]:
    rng = random.Random(0x6F1)
    pool = bytearray()
    starts = {}
    for length in (0, 1, 2, 5, 27, 28, 29, 30, 40, 52, 53, 54, 70):
        starts[length] = len(pool)
        pool += bytes(rng.randrange(1, 256) for _ in range(length)) + b"\0"
    pool += bytes(rng.choice((0, 0x20, rng.randrange(256))) for _ in range(300))
    return bytes(pool), starts


POOL, STARTS = build_pool()

HARNESS = f"""
SECTION code_user
INCLUDE "asm/spectrum/timer_roll_layout.inc"
_gui_notice_cells EQU {NOTICE}
test_start:
    ld sp,0xff00
    ld ix,0x1234
    ld iy,0x5c3a
    ld hl,case_data
    ld (case_ptr),hl
    ld hl,result_data
    ld (result_ptr),hl
    ld hl,(case_count)
    ld (case_left),hl
frame_case:
    ld hl,(case_ptr)
    ld de,k_op
    ld bc,{CASE}
    ldir
    ld (case_ptr),hl
    ld hl,k_state
    ld de,state_block
    ld bc,{STATE}
    ldir
    ld a,(k_menu)
    ld (timer_roll_state_addr + 5),a
    ld a,(k_cells)
    call pool_at
    ld de,{NOTICE}
    ld bc,29
    ldir
    ld a,(k_save)
    call pool_at
    ld de,{SAVE}
    ld bc,24
    ldir
    ld a,(k_line)
    call pool_at
    ld (line_ptr),hl
    ld hl,(k_text)
    ld de,pool
    add hl,de
    ld (text_ptr),hl
    ld hl,rec_args
    ld b,{6 + LOG_MAX}
zero_log:
    ld (hl),0
    inc hl
    djnz zero_log
    ld hl,log_buf
    ld (log_ptr),hl
    ld hl,0xfe00
    ld b,0xf0
fill_stack:
    ld (hl),0xa5
    inc hl
    djnz fill_stack
    ld bc,0x5555
    ld de,0x6666
    ld a,(k_arg)
    ld l,a
    ld h,0x77
    ld a,(k_op)
    cp 1
    jr z,op_notify
    cp 2
    jr z,op_turn
    cp 3
    jr z,op_status
    cp 4
    jr z,op_timer
    cp 5
    jr z,op_draw
    call _spectrum_gui_present_tick
    jr op_done
op_turn:
    call _spectrum_gui_set_turn_label
    jr op_done
op_status:
    ld hl,(text_ptr)
    call _spectrum_gui_set_status
    jr op_done
op_timer:
    call _render_game_timer_only
    jr op_done
op_draw:
    call _spectrum_gui_draw_status
    jr op_done
op_notify:
    ld a,(k_nticks)
    push af
    inc sp
    ld hl,(k_nerror)
    push hl
    ld hl,(text_ptr)
    push hl
    ld hl,0x7777
    call _notify_internal
    pop hl
    ld (rec_args),hl
    pop hl
    ld (rec_args + 2),hl
    dec sp
    pop af
    ld (rec_args + 4),a
op_done:
    ld (saved_sp),sp
    ld (saved_ix),ix
    ld (saved_iy),iy
    ld hl,0xfe00
    ld b,0xf0
scan_stack:
    ld a,(hl)
    cp 0xa5
    jr nz,scanned
    inc hl
    djnz scan_stack
scanned:
    ld (stack_low),hl
    ld hl,(log_ptr)
    ld de,log_buf
    or a
    sbc hl,de
    ld a,l
    ld (log_len),a
    ld a,(timer_roll_state_addr + 5)
    ld (rec_menu),a
    ld hl,{NOTICE}
    ld de,rec_cells
    ld bc,29
    ldir
    ld hl,{SAVE}
    ld de,rec_save
    ld bc,24
    ldir
    ld hl,state_block
    ld de,(result_ptr)
    ld bc,{RECORD}
    ldir
    ld (result_ptr),de
    ld hl,(case_left)
    dec hl
    ld (case_left),hl
    ld a,h
    or l
    jp nz,frame_case
    xor a
    ld (test_result),a
test_done:
    jp test_done

; HL = pool + A
pool_at:
    ld hl,pool
    add a,l
    ld l,a
    adc a,h
    sub l
    ld h,a
    ret

; Callee stubs: log a kind byte and the arguments, then trash A, BC, DE, HL.
_spectrum_editor_preview_tick:
    ld a,'E'
    jr log_kind
_timer_roll_tick:
    ld a,'R'
    jr log_kind
_render_clock_only:
    ld a,'C'
    jr log_kind
_build_game_timer_line:
    ex de,hl
    ld hl,(line_ptr)
    ld bc,24
    ldir
    ld a,'G'
    jr log_kind
_spectrum_gui_time_changed:
    ld a,'T'
    jr log_kind_l
_spectrum_render_turn_label:
    ld a,'L'
log_kind_l:
    call log_a
    ld a,l
    jr log_kind
_spectrum_render_ikkle_abs_at:
    ld a,'I'
    ld b,5
    jr log_kind_block
_spectrum_render_status:
    ld a,'B'
    ld b,54
    jr log_kind_block
_spectrum_render_game_timer_clear:
    ld a,'K'
    ld b,24
    jr log_kind_block
_netchesszx_asm_timer_game:
    ld a,'Y'
    ld b,24
    jr log_kind_block
_spectrum_render_notice:
    ld a,'N'
    jr log_notice
_spectrum_render_notice_error:
    ld a,'X'
    jr log_notice
_spectrum_render_notice_success:
    ld a,'S'
log_notice:
    call log_a
    ld a,l
    call log_a
    ld a,h
    call log_a
    ld b,29
    jr log_block
log_kind_block:
    call log_a
log_block:
    ld a,(hl)
    call log_a
    inc hl
    djnz log_block
    jr stub_trash
log_kind:
    call log_a
stub_trash:
    ld bc,0xdead
    ld de,0xbeef
    ld hl,0x5a5a
    ld a,0xc3
    ret
log_a:
    push hl
    ld hl,(log_ptr)
    ld (hl),a
    inc hl
    ld (log_ptr),hl
    pop hl
    ret

k_op: defb 0
k_arg: defb 0
k_nerror: defb 0
k_nsuccess: defb 0
k_nticks: defb 0
k_text: defw 0
k_state: defs {STATE}
k_menu: defb 0
k_cells: defb 0
k_save: defb 0
k_line: defb 0
state_block:
_move_marker_mode: defb 0
_move_marker_frames: defb 0
_move_marker_visible: defb 0
_move_marker_y: defb 0
_move_marker_col: defb 0
_help_state: defb 0
_spectrum_gui_about_visible_state: defb 0
_timer_force_redraw: defb 0
_notice_ticks: defb 0
_notice_error: defb 0
_notice_success: defb 0
_move_line_count: defb 0
rec_menu: defb 0
rec_cells: defs 29
rec_save: defs 24
rec_args: defs 5
log_len: defb 0
log_buf: defs {LOG_MAX}
stack_low: defw 0
saved_sp: defw 0
saved_ix: defw 0
saved_iy: defw 0
log_ptr: defw 0
line_ptr: defw 0
text_ptr: defw 0
case_ptr: defw 0
result_ptr: defw 0
case_left: defw 0
case_count: defw 0
test_result: defb 255
pool: defs {len(POOL)}
case_data: defs {BATCH * CASE}
result_data: defs {BATCH * RECORD}
frame_code:
"""
LOG_AT = STATE + 1 + 29 + 24 + 5  # log length byte, then the log
LOW_AT = LOG_AT + 1 + LOG_MAX  # lowest stack address, then SP, IX, IY

# (pattern, replacement[, the only target that assembles it]) in the ASM text.
CLASSIC = "Classic"
MUTANTS = (
    # spectrum_gui_set_status
    (r"(ld\s+b,)53", r"\g<1>52"),
    (r"(jr\s+)nz(,gui_status_put)", r"\g<1>z\2"),
    (r"(ld\s+a,)0x20", r"\g<1>0x21"),
    (r"dec(\s+de\s+gui_status_put:)", r"inc\1"),
    (r"(ld\s+\(hl\),)b(\s+pop\s+hl)", r"\g<1>a\2"),
    (r"(ld\s+hl,)-54", r"\g<1>-56"),
    (r"(ld\s+hl,)54", r"\g<1>52"),
    (r"jp(\s+)_render_clock_only", r"ret\1"),
    # render_game_timer_only
    (r"(timer_roll_state_addr\s*\+\s*)5", r"\g<1>4"),
    (r"(jr\s+)nz(,gui_game_roll)", r"\g<1>z\2"),
    (r"(ld\s+a,\(de\)\s+or\s+a\s+jr\s+)z(,gui_game_roll)", r"\g<1>nz\2"),
    (r"xor(\s+)a(\s+ld\s+\(de\),a)", r"or\1a\2"),
    (r"(ld\s+bc,)24", r"\g<1>23"),
    (
        r"call(\s+)_spectrum_render_game_timer_clear",
        r"call\1_netchesszx_asm_timer_game",
    ),
    (r"(ld\s+hl,)-24", r"\g<1>-26"),
    (r"(ld\s+hl,)24(\s+add\s+hl,sp\s+ld\s+sp,hl\s+ret)", r"\g<1>22\2"),
    # spectrum_gui_set_turn_label, gui_marker_render
    (r"(cp\s+)4(\s+jr\s+z,gui_turn_cleared)", r"\g<1>3\2"),
    (r"(ld\s+d,)l", r"\1h"),
    (r"xor(\s+)a(\s+call\s+gui_marker_render\s+ld)", r"ld\1a,1\2"),
    (r"(ld\s+l,)d", r"\1e"),
    (r"(ld\s+a,)d(\s+cp\s+5)", r"\1e\2"),
    (r"(pop\s+hl\s+pop\s+)de", r"\1hl"),
    (r"(ld\s+a,)4(\s+ld\s+\(_move_marker_mode\),a)", r"\g<1>3\2"),
    (
        r"xor(\s+)a(\s+ld\s+\(_move_marker_visible\),a\s+gui_turn_cleared:)",
        r"ld\1a,2\2",
    ),
    (r"(cp\s+)5", r"\g<1>6"),
    (r"xor(\s+)a(\s+ld\s+\(_move_marker_frames\),a)", r"ld\1a,2\2"),
    (r"inc(\s+a\s+ld\s+\(_move_marker_visible\),a)", r"dec\1"),
    (
        r"(_spectrum_gui_about_visible_state\)\s+)dec(\s+a\s+jr\s+z,gui_turn_place)",
        r"\1inc\2",
        CLASSIC,
    ),
    (r"(cp\s+)4(\s+ret\s+nc)", r"\g<1>3\2"),
    (r"(ld\s+c,)37", r"\g<1>38"),
    (r"(bit\s+)0(,l)", r"\g<1>1\2"),
    (r"(ld\s+c,)51", r"\g<1>52"),
    (r"(ld\s+c,51\s+or\s+a\s+jr\s+)z", r"\g<1>nz"),
    (r"dec(\s+a\s+gui_turn_row:)", r"inc\1"),
    (r"(cp\s+)7", r"\g<1>8"),
    (r"(ld\s+a,)6(\s+gui_turn_y:)", r"\g<1>5\2"),
    (r"(add\s+a,)51", r"\g<1>50"),
    (r"(ld\s+a,)1(\s+gui_marker_render:)", r"\g<1>0\2"),
    (r"(ld\s+hl,)0x2007", r"\g<1>0x2107"),
    (r"(ld\s+hl,)0x2007", r"\g<1>0x2006"),
    (r"(ld\s+h,)0x5f", r"\g<1>0x5e"),
    (r"(ld\s+a,\(_help_state\)\s+or\s+a\s+ret\s+)nz", r"\g<1>z"),
    (r"(_spectrum_gui_about_visible_state\)\s+or\s+a\s+ret\s+)nz", r"\g<1>z", CLASSIC),
    (r"(ld\s+e,)a(\s+push\s+de)", r"\g<1>h\2"),
    (r"(ld\s+a,\()_move_marker_col(\)\s+ld\s+h,a)", r"\1_move_marker_y\2"),
    (r"(ld\s+a,\()_move_marker_y(\)\s+ld\s+l,a)", r"\1_move_marker_col\2"),
    # notify_internal, gui_notice_render, spectrum_gui_draw_status
    (r"(ld\s+\()_notice_error(\),hl)", r"\1_notice_ticks\2"),
    (r"push(\s+)hl(\s+)push(\s+)de(\s+push\s+bc)", r"push\1de\2push\3hl\4"),
    (r"(ld\s+hl,)6", r"\g<1>5"),
    (r"(ld\s+b,)28", r"\g<1>29"),
    (r"(ld\s+\(hl\),a\s+or\s+a\s+jr\s+)z(,gui_notice_copied)", r"\g<1>nz\2"),
    (r"(ld\s+\(hl\),)b(\s+gui_notice_copied:)", r"\g<1>a\2"),
    (r"(_spectrum_gui_about_visible_state\)\s+dec\s+a\s+ret\s+)z", r"\g<1>nz", CLASSIC),
    (r"(ld\s+hl,_gui_notice_cells)(\s+ld\s+a,\(_notice_error\))", r"\1 + 1\2"),
    (r"(ld\s+a,\(_notice_error\)\s+or\s+a\s+jp\s+)nz", r"\g<1>z"),
    (r"(ld\s+a,\(_notice_success\)\s+or\s+a\s+jp\s+)nz", r"\g<1>z"),
    (r"call(\s+)_render_clock_only(\s+jp\s+gui_notice_render)", r"nop\1\2"),
    (r"(jp\s+)gui_notice_render", r"\1gui_notice_copied", CLASSIC),
    # spectrum_gui_present_tick
    (r"(cp\s+)4(\s+jr\s+z,gui_tick_notice)", r"\g<1>3\2"),
    (r"inc(\s+\(hl\))", r"dec\1"),
    (r"(cp\s+)25", r"\g<1>24"),
    (r"(cp\s+)25", r"\g<1>26"),
    (r"(jr\s+)c(,gui_tick_notice)", r"\g<1>nc\2"),
    (r"(ld\s+\(hl\),)0(\s+ld\s+hl,_move_marker_visible)", r"\g<1>1\2"),
    (r"(xor\s+)1", r"\g<1>3"),
    (r"(ld\s+hl,_notice_error\s+ld\s+a,\(hl\)\s+or\s+a\s+jr\s+)nz", r"\g<1>z"),
    (r"(dec\s+hl\s+or\s+\(hl\)\s+jr\s+)z", r"\g<1>nz"),
    (r"dec(\s+\(hl\)\s+jr\s+nz,gui_tick_time)", r"inc\1"),
    (r"(dec\s+\(hl\)\s+jr\s+)nz(,gui_tick_time)", r"\g<1>z\2"),
    (r"(ld\s+\(_gui_notice_cells)(\),a)", r"\1 + 1\2"),
    (r"(ld\s+\()_notice_success(\),a)", r"\1_notice_error\2"),
    (r"(dec\s+a\s+jr\s+)z(,gui_tick_time)", r"\g<1>nz\2", CLASSIC),
    (r"(call\s+_spectrum_render_notice)\b", r"\1_error"),
    (r"pop(\s+)hl(\s+jp\s+_spectrum_gui_time_changed)", r"ld\1l,0\2"),
)


def cases() -> list[bytes]:
    rng = random.Random(0x5A7E)
    pick = rng.choice
    texts = {
        1: [STARTS[n] for n in (0, 1, 2, 27, 28, 29, 30, 40)],
        3: [STARTS[n] for n in (0, 1, 5, 52, 53, 54, 70)],
    }
    out = []
    for index in range(8 * BATCH):
        op = index % len(OPS)
        if op in texts:
            text = (
                pick(texts[op]) if rng.random() < 0.8 else rng.randrange(len(POOL) - 80)
            )
        else:
            text = 0
        arg = rng.randrange(256)
        if op == 2:
            arg = pick((0, 1, 2, 3, 4, 5, 5, 6, 7, 0x85, 0xFF))
        state = (
            pick((0, 1, 2, 3, 4, 4, 4, 5, 6, 7)),
            pick((0, 23, 24, 24, 25, 26, 254, 255)),
            pick((0, 1, 1, 2, 0x80, 0xFF)),
            rng.randrange(256),
            rng.randrange(256),
            pick((0, 0, 0, 0, 1, 0x80)),
            pick((0, 0, 1, 2)),
            pick((0, 1, 2)),
            pick((0, 1, 1, 2, 250, 255)),
            pick((0, 0, 1, 0x80)),
            pick((0, 1, 2)),
            pick((0, 1, 2, 6, 7, 8, 255)),
        )
        out.append(
            bytes((op, arg, pick((0, 1, 0x80)), pick((0, 1, 2)), pick((0, 7, 250))))
            + text.to_bytes(2, "little")
            + bytes(state)
            + bytes((pick((0, 0, 1, 0x80)),))
            + bytes(rng.randrange(256) for _ in range(3))
        )
    assert all(len(case) == CASE for case in out)
    return out


def with_ends(text: str, names: tuple[str, ...]) -> str:
    starts = {name: text.index(f"_{name}:\n") for name in names}
    parts = []
    for name, start in starts.items():
        end = min((s for s in starts.values() if s > start), default=len(text))
        parts.append(text[start:end] + f"\nend_{name}:\n")
    return "".join(parts)


def build(tmp: Path, name: str, function: str, defines: tuple[str, ...]) -> Vector:
    function = re.sub(r"^\s*EXTERN\s.*$", "", function, flags=re.M)
    vector = Vector(
        tmp,
        name,
        HARNESS + function + helpers(),
        [d[2:] for d in defines if d.startswith("-D")] + ["__SDCC_IX"],
    )
    assert vector.address("result_data") + BATCH * RECORD <= vector.address(
        "frame_code"
    )
    assert vector.address("frame_code") + 0x800 < 0xFE00
    return vector


def run(vector: Vector, batch: list[bytes]) -> list[bytes]:
    def seed(patch):
        patch("case_count", len(batch).to_bytes(2, "little"))
        patch("pool", POOL)
        patch("case_data", b"".join(batch))

    ram = vector.run(seed, counter=60_000_000)
    data = ram.data("result_data", len(batch) * RECORD)
    return [data[i * RECORD : (i + 1) * RECORD] for i in range(len(batch))]


def compare(asm: list[bytes], c: list[bytes], batch: list[bytes], where: str) -> None:
    low = lambda record: int.from_bytes(record[LOW_AT : LOW_AT + 2], "little")
    for got, want, case in zip(asm, c, batch):
        assert got[:LOW_AT] == want[:LOW_AT], (where, case.hex(), got.hex(), want.hex())
        assert got[LOW_AT + 2 :] == want[LOW_AT + 2 :] == ABI, (where, case.hex())
        assert low(got) >= low(want), (where, case.hex(), hex(low(got)), hex(low(want)))


def coverage(records: list[bytes], batch: list[bytes]) -> None:
    logs = [r[LOG_AT + 1 : LOG_AT + 1 + r[LOG_AT]] for r in records]
    assert max(r[LOG_AT] for r in records) < LOG_MAX
    for kind in b"ERCGTLIBKYNXS":
        assert sum(kind in log for log in logs) > 20, chr(kind)
    for op in (0, 2):  # blink and turn marker renders, visible and blank
        marks = [log for log, case in zip(logs, batch) if case[0] == op]
        for glyph in (b"_", b" "):
            mark = re.compile(rb"I..\x07" + glyph + rb"\x00", re.S)
            assert sum(bool(mark.search(log)) for log in marks) > 8, (op, glyph)
    notifies = [r for r, case in zip(records, batch) if case[0] == 1]
    assert all(
        r[STATE + 1 + 29 + 24 : STATE + 1 + 29 + 24 + 2] != b"\0\0" for r in notifies
    )


def main() -> None:
    script = cases()
    batches = [script[i : i + BATCH] for i in range(0, len(script), BATCH)]
    with tempfile.TemporaryDirectory(prefix="c2asm_gui_frame_") as directory:
        tmp = Path(directory)
        for target, _, defines in TARGETS:
            asm = with_ends(
                compile_functions(SOURCE, ASM_NAMES, defines, tmp), ASM_NAMES
            )
            c = with_ends(
                compile_functions(
                    SOURCE, C_NAMES, (*defines, "-DGUI_FRAME_ASM=0"), tmp
                ),
                C_NAMES,
            )
            assert "gui_marker_render:" in asm and "gui_marker_render" not in c
            asm_vector = build(tmp, f"asm_{target}", asm, defines)
            c_vector = build(tmp, f"c_{target}", c, defines)
            want = [run(c_vector, batch) for batch in batches]
            for index, batch in enumerate(batches):
                compare(
                    run(asm_vector, batch),
                    want[index],
                    batch,
                    f"{target} batch {index}",
                )
            coverage([r for chunk in want for r in chunk], script)
            caught = 0
            for n, (pattern, repl, *only) in enumerate(MUTANTS):
                assert len(re.findall(pattern, asm)) == 1, ("mutant pattern", pattern)
                if only and only[0] != target:
                    continue
                mutated = re.sub(pattern, repl, asm, count=1)
                vector = build(tmp, f"mutant{n}_{target}", mutated, defines)
                try:
                    for index, batch in enumerate(batches):
                        compare(run(vector, batch), want[index], batch, "mutant")
                except AssertionError:
                    caught += 1
                    continue
                raise AssertionError(
                    f"{target}: mutant {pattern!r} -> {repl!r} survived"
                )
            sizes = []
            total = [0, 0]
            for label, asm_names, c_names in GROUPS:
                a = sum(
                    asm_vector.address(f"end_{n}") - asm_vector.address(f"_{n}")
                    for n in asm_names
                )
                b = sum(
                    c_vector.address(f"end_{n}") - c_vector.address(f"_{n}")
                    for n in c_names
                )
                sizes.append(f"{label} {a}/{b}")
                total[0] += a
                total[1] += b
            print(
                f"[OK] {target} GUI frame cluster: ASM = C on {len(script)} cases, "
                f"stack no deeper, {caught} mutants caught; ASM {total[0]} B, "
                f"C {total[1]} B (ASM/C: {', '.join(sizes)})"
            )


if __name__ == "__main__":
    main()
