#!/usr/bin/env python3
"""Run the ULA 3D board kernel under z88dk-ticks and compare its screen with
the Python reference renderer (tools/ula_3d_assets.py).

The kernel image is assembled at the Classic address (0x2000) with fake
resident variables; a driver applies a sequence of states (cache, flags,
coordinate, theme, flip, hints) and calls the kernel once per state.
"""

from pathlib import Path
import random
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
import ula_3d_assets as U  # noqa: E402
from ula_3d_sheet import escultura_art, isometric_art  # noqa: E402
from gen_ula_3d_kernel import (MENU_COLD_DAT_OFFSET, MENU_COLD_SLOT,  # noqa: E402
                               append_to_dat, assemble)
from next_bundle_codec import decompress_classic_zx0  # noqa: E402
from gen_overlay_defs import parse_map  # noqa: E402

ORG = 0x2000
RES = 0x5B00                 # theme, piece set, flip, hints_on, 4 spare, 8 hint rows
ADDRESSES = {
    "C3D_RES_THEME": RES,
    "C3D_RES_SET": RES + 1,
    "C3D_RES_FLIP": RES + 2,
    "C3D_RES_HINTS_ON": RES + 3,
    "C3D_RES_HINTED_ROWS": RES + 8,
}
CACHE = ORG + 0x1F00
START = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR"
MIDDLE = "r2q1rk1/ppp2ppp/2np1n2/2b1p1B1/2B1P1b1/2NP1N2/PPP2PPP/R2Q1RK1"
FULL, CHANGE = 2, 1


class State:
    def __init__(self, fen=START, flags=None, coord=None, flip=False, rows=None,
                 hints_on=1, theme=0, piece_set=0):
        self.pieces = U.fen_squares(fen) if "/" in fen else fen
        self.flags = list(flags or [0] * 64)
        self.coord, self.flip, self.rows = coord, flip, list(rows or [0] * 8)
        self.hints_on, self.theme = hints_on, theme
        self.piece_set = piece_set

    def display_flags(self):
        out = list(self.flags)
        if self.hints_on:
            for sq in range(64):
                r, c = divmod(sq, 8)
                lr, lc = (7 - r, 7 - c) if self.flip else (r, c)
                if self.rows[lr] & (1 << lc):
                    out[sq] |= U.FLAG_HINT
        return out

    def block(self, req):
        data = bytearray(self.pieces.encode("ascii"))
        data += bytes(self.flags)
        data.append(0 if self.coord is None else self.coord + 1)
        data += bytes((self.theme, self.piece_set, int(self.flip), self.hints_on, 0, 0, 0, 0))
        data += bytes(self.rows)
        data.append(req)
        return bytes(data)


class KernelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.assembler = shutil.which("z88dk-z80asm")
        cls.ticks = shutil.which("z88dk-ticks")
        if not cls.assembler or not cls.ticks:
            raise unittest.SkipTest("z88dk-z80asm and z88dk-ticks are required")
        cls.temporary = tempfile.TemporaryDirectory(prefix="ula3d_kernel_")
        cls.work = Path(cls.temporary.name)
        cls.symbols = assemble(ORG, ADDRESSES, cls.work / "kernel.bin", cls.assembler)
        cls.image = (cls.work / "kernel.bin").read_bytes()
        cls.art = U.Art()
        cls.arts = (cls.art, isometric_art(), escultura_art())

    @classmethod
    def tearDownClass(cls):
        if hasattr(cls, "temporary"):
            cls.temporary.cleanup()

    def run_steps(self, steps, cycles=60_000_000, *, screen_fill=0):
        """steps: list of (State, req). Returns (64K RAM, cycles of the last call)."""
        org = self.symbols["c3d_base"]
        cache = org + 0x1F00
        entry = self.symbols["c3d_header"] + 2
        blocks = b"".join(state.block(req) for state, req in steps)
        driver = self.work / "driver.asm"
        (self.work / "steps.bin").write_bytes(blocks)
        driver.write_text(f"""
ORG 0x8000
test_start:
    di
    ld sp, 0xff00
    ld hl, steps
    ld b, {len(steps)}
step:
    push bc
    ld de, 0x{cache:04x}
    ld bc, 129
    ldir
    ld de, 0x{RES:04x}
    ld bc, 16
    ldir
    ld a, (hl)
    inc hl
    push hl
    call call_kernel
    pop hl
    pop bc
    djnz step
test_done:
    jr test_done
call_kernel:
    call 0x{entry:04x}
call_done:
    ret
steps:
    BINARY "steps.bin"
""")
        binary = self.work / "driver.bin"
        run = subprocess.run([self.assembler, "-b", "-m", f"-o={binary}", str(driver)],
                             cwd=self.work, capture_output=True, text=True)
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
        symbols = parse_map(binary.with_suffix(".map"))
        memory = bytearray(65536)
        memory[org:org + len(self.image)] = self.image
        memory[0x4000:0x5B00] = bytes([screen_fill]) * 0x1B00
        code = binary.read_bytes()
        memory[0x8000:0x8000 + len(code)] = code
        self.assertLess(0x8000 + len(code), 0xFE00)
        mem_file = self.work / "memory.bin"
        mem_file.write_bytes(bytes(memory))
        out = self.work / "ram.bin"
        run = subprocess.run(
            [self.ticks, "-pc", f"{symbols['test_start']:04x}",
             "-end", f"{symbols['test_done']:04x}", "-counter", str(cycles),
             "-output", str(out), str(mem_file)],
            capture_output=True, text=True,
        )
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
        ram = out.read_bytes()
        self.assertEqual(int.from_bytes(ram[0x10006:0x10008], "little"), symbols["test_done"],
                         "driver did not finish within the cycle budget")
        return ram, int(run.stdout.strip().splitlines()[-1])

    def assert_screen(self, ram, state, label="", *, screen_fill=0):
        bitmap, attrs = U.window_from_screen(ram[0x4000:0x5B00])
        want_bitmap, want_attrs = U.render(
            self.arts[state.piece_set if state.piece_set < 3 else 0],
            state.pieces, state.display_flags(), state.flip, state.coord,
            state.theme)
        if bitmap != want_bitmap or attrs != want_attrs:
            out = ROOT / "build/ula3d-test"
            out.mkdir(parents=True, exist_ok=True)
            U.window_image(bitmap, attrs, 3).save(out / f"{label or 'fail'}-kernel.png")
            U.window_image(want_bitmap, want_attrs, 3).save(out / f"{label or 'fail'}-want.png")
            diffs = [i for i in range(len(bitmap)) if bitmap[i] != want_bitmap[i]]
            where = [(U.VIEW_Y0 + i // U.VIEW_COLS, i % U.VIEW_COLS) for i in diffs[:8]]
            self.fail(f"{label}: {len(diffs)} bitmap bytes differ, first (y, col) {where}; "
                      f"attrs equal: {attrs == want_attrs}")
        # Nothing outside the window may change.
        screen = ram[0x4000:0x5B00]
        for y in range(192):
            for col in range(32):
                inside = col < U.VIEW_COLS and U.VIEW_Y0 <= y < U.VIEW_Y0 + U.VIEW_H
                if not inside:
                    self.assertEqual(screen[U.bitmap_offset(col, y)], screen_fill, (label, y, col))
        for row in range(24):
            for col in range(32):
                if not (col < U.VIEW_COLS and 0 <= row - U.VIEW_Y0 // 8 < U.VIEW_ROWS):
                    self.assertEqual(screen[6144 + row * 32 + col], screen_fill, (label, row, col))

    def test_image_layout(self):
        self.assertEqual(self.image[:2], b"\x33\x44")
        self.assertEqual(self.image[2], 0xC3)
        self.assertLessEqual(self.symbols["c3d_code_end"], 0x3D00)
        self.assertLessEqual(self.symbols["c3d_state_end"], ORG + 0x1DF0)
        self.assertEqual(self.image[0x1DF0:0x1E00], bytes(9) + bytes([15]) + bytes(6))
        self.assertLessEqual(self.symbols["c3d_dirty_list"] + 4 * 12, CACHE)
        self.assertGreaterEqual(self.symbols["c3d_line_tab"], CACHE + 129)
        self.assertLessEqual(self.symbols["c3d_line_tab"] + 2 * U.MAX_RECT_LINES, ORG + 8192)

    def test_spectranext_renderer_and_layout(self):
        original_image, original_symbols = self.image, self.symbols
        org = 0x1000
        try:
            self.symbols = assemble(org, ADDRESSES, self.work / "cart.bin", self.assembler)
            self.image = (self.work / "cart.bin").read_bytes()
            self.assertLessEqual(self.symbols["c3d_state_end"], org + 0x1E00)
            self.assertEqual(self.image[0x1DF0:0x1E00], bytes(16))
            for piece_set in (0, 1, 2):
                state = State(START, piece_set=piece_set)
                ram, cold = self.run_steps([(state, CHANGE)])
                self.assert_screen(ram, state, f"cart-cold-{piece_set}")
                self.assert_planes(ram, piece_set)
                end = State("rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR",
                            piece_set=piece_set)
                ram, move = self.run_steps([(state, FULL), (end, CHANGE)])
                self.assert_screen(ram, end, f"cart-move-{piece_set}")
                if piece_set == 0:
                    self.assertLessEqual(cold, 605_000, "cartridge CALI full redraw budget")
                    self.assertLessEqual(move - cold, 106_000, "cartridge CALI move budget")
                print(f"\ncart set {piece_set}: full cold {cold} T; move {move - cold} T")
            states = [(State(MIDDLE, piece_set=s, flip=True, coord=27), CHANGE)
                      for s in (0, 2, 1, 2, 3, 255)]
            ram, _ = self.run_steps(states)
            self.assert_screen(ram, states[-1][0], "cart-switches")
            self.assert_planes(ram, 255)
        finally:
            self.image, self.symbols = original_image, original_symbols

    def assert_planes(self, ram, piece_set):
        active_set = piece_set if piece_set < 3 else 0
        art = self.arts[active_set]
        suffix = ("", "_iso", "_esc")[active_set]
        directory = self.symbols[f"c3d_sprite_dir{suffix}"]
        cache = self.symbols["c3d_planes"]
        colour_bytes = self.symbols["C3D_COLOUR_BYTES"]
        source = self.symbols[f"c3d_piece_source{suffix}"]
        source_end = self.symbols[f"c3d_piece_source{suffix}_end"]
        for index, sprite in enumerate(art.sprite_order()):
            record = directory + 5 * index
            self.assertEqual(ram[record:record + 3],
                             bytes((sprite["dx"] & 255, sprite["dy"] & 255, sprite["h"])))
            addr = int.from_bytes(ram[record + 3:record + 5], "little")
            expected = bytearray()
            for row in sprite["rows"]:
                mask = sum(0x8000 >> x for x, v in enumerate(row) if v is not None)
                ink = sum(0x8000 >> x for x, v in enumerate(row) if v == 255)
                expected.extend((ink >> 8, mask >> 8, ink & 255, mask & 255))
            start, end = (source, source_end) if index % 12 < 6 else (cache, cache + colour_bytes)
            self.assertGreaterEqual(addr, start)
            self.assertLessEqual(addr + len(expected), end)
            self.assertEqual(ram[addr:addr + len(expected)], expected, sprite["piece"])
        self.assertEqual(ram[self.symbols["c3d_planes_ready"]], active_set + 1)
        active_dir = self.symbols["cse_dir"] + 1
        self.assertEqual(int.from_bytes(ram[active_dir:active_dir + 2], "little"), directory)

    def test_full_start_position(self):
        for piece_set in (0, 1, 2):
            with self.subTest(piece_set=piece_set):
                state = State(START, piece_set=piece_set)
                ram, cycles = self.run_steps([(state, FULL)], screen_fill=0xA5)
                self.assertEqual(ram[0x3DF0:0x3E00], bytes(9) + bytes([15]) + bytes(6))
                self.assert_screen(ram, state, f"start-{piece_set}", screen_fill=0xA5)
                if piece_set == 0:
                    self.assertLessEqual(cycles, 536_000, "CALI full redraw budget")
                print(f"\nset {piece_set}: full redraw, start position {cycles} T")

    def test_first_present_prepares_both_colours(self):
        cache = self.symbols["c3d_planes"]
        end = self.symbols["c3d_state_end"]
        self.assertEqual(self.image[cache - ORG:end - ORG], bytes(end - cache))
        cold_image = self.image
        for piece_set, art in enumerate(self.arts):
            with self.subTest(piece_set=piece_set):
                suffix = ("", "_iso", "_esc")[piece_set]
                source = self.symbols[f"c3d_piece_source{suffix}"]
                packed_size = len(art.piece_source())
                self.assertEqual(self.symbols[f"c3d_piece_source{suffix}_end"] - source, packed_size)
                state = State(START, piece_set=piece_set)
                # First use must force full paint even for a CHANGE request.
                ram, cold = self.run_steps([(state, CHANGE)])
                self.assert_screen(ram, state, f"cold-cache-{piece_set}")
                self.assert_planes(ram, piece_set)

                try:
                    self.image = ram[ORG:ORG + len(self.image)]
                    repaint, warm = self.run_steps([(state, FULL)])
                    self.assert_screen(repaint, state, f"warm-cache-{piece_set}")
                    self.assertEqual(repaint[cache:end], ram[cache:end])
                    self.assertLess(cold - warm, 25_000, "first-use piece preparation")
                    print(f"\nset {piece_set}: cached redraw {warm} T; first-use preparation {cold - warm} T")
                finally:
                    self.image = cold_image

    def test_set_change_rebuilds_shared_cache_and_redraws_unchanged_board(self):
        for old_set, new_set in ((0, 1), (1, 0), (0, 2), (2, 0), (1, 2), (2, 1),
                                 (1, 3), (2, 255), (255, 1), (255, 2)):
            for flip in (False, True):
                with self.subTest(old_set=old_set, new_set=new_set, flip=flip):
                    first = State(MIDDLE, flip=flip, coord=27, piece_set=old_set)
                    last = State(MIDDLE, flip=flip, coord=27, piece_set=new_set)
                    ram, _ = self.run_steps([(first, FULL), (last, CHANGE)])
                    self.assert_screen(ram, last, f"set-{old_set}-{new_set}-{flip}")
                    self.assert_planes(ram, new_set)

    def test_unchanged_sets_reuse_cache(self):
        pieces = U.fen_squares(MIDDLE).replace("p", " ")
        pawn = self.symbols["c3d_planes"]
        cold_image = self.image
        for active_set, piece_sets in ((0, (0, 3, 255)), (1, (1,)), (2, (2,))):
            first = State(pieces, piece_set=active_set)
            ram, _ = self.run_steps([(first, FULL)])
            warm_image = bytearray(ram[ORG:ORG + len(self.image)])
            # An unused black pawn byte exposes any rebuild without affecting the screen.
            sentinel = ram[pawn] ^ 0xFF
            warm_image[pawn - ORG] = sentinel
            try:
                self.image = bytes(warm_image)
                for piece_set in piece_sets:
                    last = State(pieces, piece_set=piece_set)
                    repaint, _ = self.run_steps([(last, FULL)])
                    self.assert_screen(repaint, last, f"retained-cache-{piece_set}")
                    self.assertEqual(repaint[pawn], sentinel)
            finally:
                self.image = cold_image

    def test_full_middlegame_flipped_theme_coord(self):
        for piece_set in (0, 1, 2):
            state = State(MIDDLE, flip=True, coord=19, theme=1, piece_set=piece_set)
            ram, _ = self.run_steps([(state, FULL)])
            self.assert_screen(ram, state, f"middle-flip-{piece_set}")

    def test_full_board_keeps_overlapping_pieces_in_order(self):
        pieces = "PNBRQKpnbrqk" * 5 + "PNBR"
        for piece_set in (0, 1, 2):
            with self.subTest(piece_set=piece_set):
                state = State(pieces, piece_set=piece_set)
                ram, _ = self.run_steps([(state, FULL)])
                self.assert_screen(ram, state, f"dense-{piece_set}")

    def test_theme_change_alone_rewrites_attributes(self):
        # THEME in game: only the index changes; the view keeps one colour
        # on black, and the lit labels are pixels, so they follow it.
        steps = [(State(MIDDLE, coord=27), FULL)]
        for theme in range(1, len(U.THEME_ATTRS)):
            steps.append((State(MIDDLE, coord=27, theme=theme), CHANGE))
        ram, _ = self.run_steps(steps)
        self.assert_screen(ram, steps[-1][0], "theme")
        for window in U.THEME_ATTRS:
            self.assertEqual(window & 0x38, 0, "the window paper must stay black")

    def test_cursor_moves_redraw_only_their_labels(self):
        # A new coordinate redraws the labels it lights or puts out: along a
        # rank only the two file letters, along a file only the two numbers.
        flags = [0] * 64
        flags[36] = 2
        a = State(MIDDLE, flags=flags, coord=36)
        steps = [(a, FULL)]
        ram, base = self.run_steps(steps)
        for sq, what in ((37, "file"), (28, "rank"), (19, "both"), (None, "off")):
            flags = [0] * 64
            if sq is not None:
                flags[sq] = 2
            b = State(MIDDLE, flags=flags, coord=sq)
            ram, cycles = self.run_steps([(a, FULL), (b, CHANGE)])
            self.assert_screen(ram, b, f"cursor-{what}")
            print(f"\ncursor move ({what}): {cycles - base} T")

    def test_marks_and_hints(self):
        flags = [0] * 64
        flags[45] = 2
        flags[52] = 6
        for piece_set in (0, 1, 2):
            state = State(START, flags=flags, rows=[0, 0, 0, 0, 0x10, 0x10, 0, 0x81],
                          coord=45, piece_set=piece_set)
            ram, _ = self.run_steps([(state, FULL)])
            self.assert_screen(ram, state, f"marks-{piece_set}")

    def test_hints_lift_over_the_piece_in_front(self):
        # Every square hinted: captures, the far row behind its pawns, and the
        # cursor on c6, lifted over the c5 bishop. Taking the bishop away and
        # back redraws the c6 hint through the c5 rect.
        flags = [0] * 64
        flags[18] = 2
        rows = [0xFF] * 8
        board = list(U.fen_squares(MIDDLE))
        for piece_set in (0, 1, 2):
            with self.subTest(piece_set=piece_set):
                full = State(MIDDLE, flags=flags, rows=rows, coord=18, piece_set=piece_set)
                ram, _ = self.run_steps([(full, FULL)])
                self.assert_screen(ram, full, f"lift-{piece_set}")
                gone = list(board)
                gone[26] = " "
                empty = State("".join(gone), flags=flags, rows=rows, coord=18,
                              piece_set=piece_set)
                ram, _ = self.run_steps([(full, FULL), (empty, CHANGE)])
                self.assert_screen(ram, empty, f"lift-gone-{piece_set}")
                ram, _ = self.run_steps([(full, FULL), (empty, CHANGE), (full, CHANGE)])
                self.assert_screen(ram, full, f"lift-back-{piece_set}")

    def test_coordinate_masks_normal_and_flipped(self):
        for flip in (False, True):
            pieces = U.fen_squares(MIDDLE)
            if flip:
                pieces = pieces[::-1]
            for rank in range(8):
                first = State(pieces, flip=flip, coord=((rank + 1) % 8) * 9)
                last = State(pieces, flip=flip, coord=rank * 9)
                ram, _ = self.run_steps([(first, FULL), (last, CHANGE)])
                self.assert_screen(ram, last, f"coordinate-{flip}-{rank}")

    def test_incremental_move_matches_full(self):
        for piece_set in (0, 1, 2):
            with self.subTest(piece_set=piece_set):
                start = State(START, piece_set=piece_set)
                end = State("rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR",
                            piece_set=piece_set)
                _, cycles_full = self.run_steps([(start, FULL)])
                ram, cycles = self.run_steps([(start, FULL), (end, CHANGE)])
                self.assert_screen(ram, end, f"move-{piece_set}")
                if piece_set == 0:
                    self.assertLessEqual(cycles - cycles_full, 98_000, "CALI move budget")
                print(f"\nset {piece_set}: move e2e4 {cycles - cycles_full} T")
                ram, _ = self.run_steps([(start, FULL), (end, CHANGE), (end, FULL)])
                self.assert_screen(ram, end, f"full-after-move-{piece_set}")

    def test_incremental_move_to_and_from_near_rank(self):
        for flip in (False, True):
            pieces = U.fen_squares(START)
            if flip:
                pieces = pieces[::-1]
            start = State(pieces, flip=flip, coord=57)
            moved = list(pieces)
            moved[42], moved[57] = moved[57], " "
            end = State("".join(moved), flip=flip, coord=42)
            steps = [(start, FULL), (end, CHANGE)]
            ram, _ = self.run_steps(steps)
            self.assert_screen(ram, end, f"leave-near-rank-{flip}")
            ram, _ = self.run_steps(steps + [(start, CHANGE)])
            self.assert_screen(ram, start, f"return-near-rank-{flip}")

    def test_incremental_cursor_and_selection(self):
        a = State(MIDDLE)
        steps = [(a, FULL)]
        flags = [0] * 64
        for sq in (36, 37, 45, 44, 52):
            flags = [0] * 64
            flags[sq] = 2
            steps.append((State(MIDDLE, flags=flags, coord=sq), CHANGE))
        flags = [0] * 64
        flags[52] = 6
        flags[44] = 2
        last = State(MIDDLE, flags=flags, coord=44, rows=[0, 0, 0, 0, 0x10, 0x10, 0, 0])
        steps.append((last, CHANGE))
        ram, _ = self.run_steps(steps)
        self.assert_screen(ram, last, "cursor")

    def test_flag_changes_match_at_every_step(self):
        # A mark alone redraws its floor box and a hint alone its diamond, so
        # every step is checked, not only the last: marks and hints over and
        # behind pieces, and a piece that comes and goes in front of a hint.
        rng = random.Random(3107)
        for run, (fen, flip) in enumerate(((MIDDLE, False), (START, True), (MIDDLE, True))):
            board = list(U.fen_squares(fen))
            steps = [(State("".join(board), flip=flip, piece_set=run), FULL)]
            rows = [0] * 8
            flags = [0] * 64
            for step in range(14):
                kind = rng.randrange(4)
                if kind == 0:
                    rows = [rng.choice((0, 0, rng.randrange(256))) for _ in range(8)]
                elif kind == 1:
                    flags = [0] * 64
                    for _ in range(rng.randint(0, 2)):
                        flags[rng.randrange(64)] = rng.choice((2, 6))
                elif kind == 2:
                    rows[rng.randrange(8)] ^= 1 << rng.randrange(8)
                else:
                    sq = rng.randrange(64)
                    board[sq] = " " if board[sq] != " " else rng.choice("PNBRQKpnbrqk")
                state = State("".join(board), flags=flags, rows=rows, flip=flip,
                              coord=rng.choice((None, rng.randrange(64))), piece_set=run)
                steps.append((state, CHANGE))
                ram, _ = self.run_steps(steps)
                self.assert_screen(ram, state, f"flags-{run}-{step}")

    def test_every_square_mark_and_hint_alone(self):
        # The selected cursor visits every square, lighting its labels, while
        # one hint hops over the board: each floor box and each diamond box,
        # lifted or not, against every lit label.
        rng = random.Random(2612)
        order = list(range(64))
        rng.shuffle(order)
        steps = [(State(MIDDLE), FULL)]
        for sq, hint in zip(order, order[1:] + order[:1]):
            flags = [0] * 64
            flags[sq] = 6
            rows = [0] * 8
            rows[hint >> 3] = 1 << (hint & 7)
            state = State(MIDDLE, flags=flags, rows=rows, coord=sq)
            steps.append((state, CHANGE))
            ram, _ = self.run_steps(steps)
            self.assert_screen(ram, state, f"square-{sq}")

    def test_hint_toggles_as_the_piece_in_front_changes(self):
        # One call toggles the hint of a square and puts or takes the piece
        # in front of it, which moves the diamond between its two lines: the
        # two rects together must cover the old and the new one.
        def hinted(sq, flip):
            rows = [0] * 8
            r, c = divmod(sq, 8)
            if flip:
                r, c = 7 - r, 7 - c
            rows[r] = 1 << c
            return rows

        for flip, squares in ((False, range(56)), (True, range(0, 56, 5))):
            for sq in squares:
                for piece in "Pq":
                    board = [" "] * 64
                    board[sq] = "n" if sq % 3 == 0 else " "
                    clear = "".join(board)
                    board[sq + 8] = piece
                    front = "".join(board)
                    for a, b in (
                            (State(clear, flip=flip),
                             State(front, flip=flip, rows=hinted(sq, flip))),
                            (State(front, flip=flip, rows=hinted(sq, flip)),
                             State(clear, flip=flip)),
                            (State(clear, flip=flip, rows=hinted(sq, flip)),
                             State(front, flip=flip)),
                            (State(front, flip=flip),
                             State(clear, flip=flip, rows=hinted(sq, flip)))):
                        if piece == "q" and (sq % 7 or a.rows != [0] * 8):
                            continue  # the queen: a sample of the first pair
                        ram, _ = self.run_steps([(a, FULL), (b, CHANGE)])
                        self.assert_screen(ram, b, f"front-{flip}-{sq}-{piece}")

    def test_incremental_budgets(self):
        # CALI, no contention: (before, after, T-state budget of the change).
        def marked(fen, sq, flag=2, rows=None):
            flags = [0] * 64
            flags[sq] = flag
            return State(fen, flags=flags, coord=sq, rows=rows)

        bishop = [0, 0x08, 0x10, 0x0A, 0, 0x0A, 0x11, 0x20]
        for name, a, b, budget in (
                ("cursor on the empty board", marked(" " * 64, 36), marked(" " * 64, 37), 70_000),
                ("cursor over pieces", marked(START, 52), marked(START, 53), 119_000),
                ("select with 8 hints", marked(MIDDLE, 34), marked(MIDDLE, 34, 6, bishop),
                 300_000),
                ("one hint", State(START), State(START, rows=[0, 0, 0, 8, 0, 0, 0, 0]), 34_000),
                ("no change", State(MIDDLE), State(MIDDLE), 15_000)):
            with self.subTest(name=name):
                _, base = self.run_steps([(a, FULL)])
                ram, cycles = self.run_steps([(a, FULL), (b, CHANGE)])
                self.assert_screen(ram, b, name.replace(" ", "-"))
                self.assertLessEqual(cycles - base, budget, name)

    def test_random_sequences(self):
        rng = random.Random(1907)
        chars = "PNBRQKpnbrqk"
        for run in range(3):
            board = list(U.fen_squares(MIDDLE if run else START))
            steps = [(State("".join(board), piece_set=run % 3), FULL)]
            for _ in range(12):
                for _ in range(rng.randint(1, 4)):
                    board[rng.randrange(64)] = rng.choice(chars + "   ")
                flags = [0] * 64
                for _ in range(rng.randint(0, 2)):
                    flags[rng.randrange(64)] = rng.choice((2, 6))
                rows = [rng.choice((0, 0, 0, rng.randrange(256))) for _ in range(8)]
                coord = rng.choice((None, rng.randrange(64)))
                state = State("".join(board), flags=flags, rows=rows, coord=coord,
                              theme=rng.choice(range(len(U.THEME_ATTRS))),
                              piece_set=rng.choice((0, 1, 2, 3, 255)) if run == 2 else run % 3)
                steps.append((state, CHANGE))
            ram, _ = self.run_steps(steps)
            self.assert_screen(ram, steps[-1][0], f"random{run}")


class AppendToDatTests(unittest.TestCase):
    """--menu-cold: MENU_CONFIG's linked cold block fills the zero DAT slot."""

    def dat(self, assets, cold, image=b"K" + bytes(8191)):
        with tempfile.TemporaryDirectory() as tmp:
            dat_in, dat_out = Path(tmp) / "in.dat", Path(tmp) / "out.dat"
            dat_in.write_bytes(assets)
            append_to_dat(dat_in, image, len(assets), dat_out, b"", cold)
            return dat_out.read_bytes()

    def test_cold_block_fills_its_slot(self):
        start, end = MENU_COLD_DAT_OFFSET, MENU_COLD_DAT_OFFSET + MENU_COLD_SLOT
        assets = bytes([0x55]) * start + bytes(MENU_COLD_SLOT) + bytes([0xAA])
        cold = bytes(range(1, 101)) + bytes([0xFF])
        out = self.dat(assets, cold)
        self.assertEqual(out[start:start + len(cold)], cold)
        self.assertFalse(any(out[start + len(cold):end]))
        self.assertEqual(out[:start] + out[end:len(assets)], assets[:start] + bytes([0xAA]))
        slot = out[len(assets):]
        self.assertEqual(len(slot), 3840)
        size = int.from_bytes(slot[:2], "little")
        self.assertFalse(any(slot[4:-size]))
        self.assertEqual(decompress_classic_zx0(slot[-size:]), (b"K" + bytes(8191), size))

    def test_rejects_truncated_or_oversized_3d_image(self):
        with self.assertRaisesRegex(SystemExit, "8192"):
            self.dat(b"", None, bytes(8191))
        with self.assertRaisesRegex(SystemExit, "3840-byte slot"):
            self.dat(b"", None, random.Random(1907).randbytes(8192))

    def test_rejects_used_slot_and_oversize_block(self):
        assets = bytes(MENU_COLD_DAT_OFFSET + MENU_COLD_SLOT)
        used = bytearray(assets)
        used[MENU_COLD_DAT_OFFSET + 7] = 1
        for dat, cold in ((bytes(used), bytes([0xFF])), (assets, bytes(MENU_COLD_SLOT + 1))):
            with self.assertRaises(SystemExit):
                self.dat(dat, cold)


if __name__ == "__main__":
    unittest.main()
