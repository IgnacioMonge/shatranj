#!/usr/bin/env python3
"""Spectranext VIEW 3D: the kernel image at 0x1000 and the resident bridge
(asm/spectrum/board3d_ula_spxn.inc) against a model of the cartridge ROM.

The model maps 4 KB pages into the 0x1000/0x2000 windows by copy (written
back on POPPAGE, as the SRAM keeps the kernel's state), keeps PUSHPAGE's
displaced page on the caller's stack, clobbers IX/IY in PAGEIN and BC/DE/HL
in every entry, requires interrupts off in every entry, and fails if the frame
interrupt reaches 0x0038 while the cartridge is in. z88dk-ticks raises an
interrupt every 69888 T and drops it under DI; in IM 2 it reads the vector at
I*256+255.
"""

from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "tests/tools"))
import ula_3d_assets as U  # noqa: E402
from ula_3d_sheet import escultura_art, isometric_art  # noqa: E402
from gen_ula_3d_kernel import assemble  # noqa: E402
from gen_overlay_defs import parse_map  # noqa: E402
from test_ula_3d_kernel import ADDRESSES, CHANGE, FULL, RES, State  # noqa: E402

ORG = 0x1000
CACHE = 0x6D3A               # NETCHESSZX_LOWRAM_SPXN_C3D_CACHE_ADDR
FRAME = 69888
KERNEL_A, KERNEL_B, HOME_A, HOME_B = 0xC5, 0xC6, 0x01, 0x02
RESULT = 0xF000
FIELDS = ("sp", "iy", "i", "iff", "cart_in", "cur_a", "cur_b", "dirty",
          "frames", "im1_during", "im1_after", "pageins", "ix_changed")

DRIVER = r"""
INCLUDE "asm/ula3d/board3d_ula_contract.inc"
c3d_cache EQU 0x{cache:04x}

ORG 0x8000
test_start:
    di
    ld sp, 0xff00
    im 1
    ld a, 0x3f
    ld i, a
    ld hl, 0xc000                   ; the cartridge's own pages in both windows
    ld de, 0x1000
    ld bc, 0x2000
    ldir
    ld hl, steps
    ld ix, 0x{result:04x}
    ld b, {count}
step:
    push bc
    push ix
    ld de, c3d_cache
    ld bc, 129
    ldir
    ld de, 0x{res:04x}
    ld bc, 16
    ldir
    ld a, (hl)
    inc hl
    ld (c3d_dirty), a
    ld a, (hl)
    inc hl
    ld (next3d_mode), a
    push hl
    ld hl, (0x5c78)
    ld (frames0), hl
    ld a, (im1_hits)
    ld (im1_0), a
    ld iy, 0x5c3a
    ld ix, 0x1234
    ei
    call next3d_present
    ld (sp_after), sp
    ld (ix_after), ix
    ld (iy_after), iy
    ld a, i
    ld (i_after), a
    ld a, 0
    jp po, step_iff
    inc a
step_iff:
    ld (iff_after), a
    ld hl, (0x5c78)
    ld de, (frames0)
    or a
    sbc hl, de
    ld (frames_delta), hl
    ld a, (im1_hits)
    ld (im1_1), a
    halt                            ; IM 1 again: this frame reaches 0x0038
    di
    pop hl
    pop ix
    ld de, (sp_after)
    ld (ix+0), e
    ld (ix+1), d
    ld de, (iy_after)
    ld (ix+2), e
    ld (ix+3), d
    ld a, (i_after)
    ld (ix+4), a
    ld a, (iff_after)
    ld (ix+5), a
    ld a, (cart_in)
    ld (ix+6), a
    ld a, (cur_a)
    ld (ix+7), a
    ld a, (cur_b)
    ld (ix+8), a
    ld a, (c3d_dirty)
    ld (ix+9), a
    ld de, (frames_delta)
    ld (ix+10), e
    ld (ix+11), d
    ld a, (im1_0)
    ld c, a
    ld a, (im1_1)
    sub c
    ld (ix+12), a
    ld a, (im1_hits)
    sub c
    ld (ix+13), a
    ld a, (pageins)
    ld (ix+14), a
    ex de, hl                       ; keep the step pointer
    ld hl, (ix_after)
    ld bc, 0x1234
    or a
    sbc hl, bc
    ld a, h
    or l
    ld (ix+15), a
    ex de, hl
    ld de, 16
    add ix, de
    pop bc
    dec b
    jp nz, step
test_done:
    jr test_done

INCLUDE "asm/spectrum/board3d_ula_spxn.inc"

fail:
    ld (test_error), a
    di
    jp test_done

; ROM model ------------------------------------------------------------
mock_stray:                         ; 0x0000: a stray IM 2 vector or jump
    ld a, 7
    jp fail

mock_im1:
    push af
    ld a, (cart_in)
    or a
    ld a, 1
    jp nz, fail                     ; IM 1 would run the cartridge flash
    push hl
    ld hl, (0x5c78)
    inc hl
    ld (0x5c78), hl
    ld hl, im1_hits
    inc (hl)
    pop hl
    pop af
    ei
    ret

mock_check_di:
    push af
    ld a, i
    ld a, 2
    jp pe, fail
    pop af
    ret

mock_check_cart:
    call mock_check_di
    push af
    ld a, (cart_in)
    or a
    ld a, 3
    jp z, fail
    pop af
    ret

mock_pagein:
    call mock_check_di
    ld a, (cart_in)
    or a
    ld a, 4
    jp nz, fail
    ld a, 1
    ld (cart_in), a
    ld hl, pageins
    inc (hl)
    ld bc, 0xdead
    ld d, b
    ld e, c
    ld h, b
    ld l, c
    ld ix, 0xdead
    ld iy, 0xdead
    ret

mock_pageout:
    call mock_check_cart
    xor a
    ld (cart_in), a
    ret

mock_push_a:
    call mock_check_cart
    ld c, 0x10
    ld de, cur_a
    jr mock_push
mock_push_b:
    call mock_check_cart
    ld c, 0x20
    ld de, cur_b
mock_push:                          ; A = new page, C = window, DE = its slot
    ld b, a
    pop hl                          ; return address
    ld a, (de)
    push bc                         ; displaced word: B new (ignored), C window
    ex (sp), hl                     ; ... becomes C window, old page in L
    ld h, c
    ld l, a
    ex (sp), hl                     ; stack: window/old page; HL = return
    push hl
    ld a, b
    ex de, hl                       ; HL = slot
    jp mock_map

mock_pop_a:
    call mock_check_cart
    ld c, 0x10
    ld de, cur_a
    jr mock_pop
mock_pop_b:
    call mock_check_cart
    ld c, 0x20
    ld de, cur_b
mock_pop:
    pop hl                          ; return address
    ex (sp), hl                     ; HL = displaced word, stack = return
    ld a, h
    cp c
    ld a, 5
    jp nz, fail                     ; popped another window's word
    ld a, l
    ex de, hl                       ; HL = slot
    ; fall through
mock_map:                           ; A = new page, HL = slot, C = window
    ld b, a
    ld a, (hl)
    ld (hl), b
    push bc
    call mock_backing
    ld d, a
    ld e, 0
    ld h, c
    ld l, e
    ld bc, 0x1000
    ldir                            ; window -> displaced page (SRAM keeps it)
    pop bc
    ld a, b
    call mock_backing
    ld h, a
    ld l, 0
    ld d, c
    ld e, l
    ld bc, 0x1000
    ldir                            ; new page -> window
    ld bc, 0xdead
    ld d, b
    ld e, c
    ld h, b
    ld l, c
    ret

mock_backing:                       ; A = page -> A = backing page (high byte)
    ld e, a
    cp 0x{kernel_a:02x}
    ld a, 0xa0
    ret z
    ld a, e
    cp 0x{kernel_b:02x}
    ld a, 0xb0
    ret z
    ld a, e
    cp 0x{home_a:02x}
    ld a, 0xc0
    ret z
    ld a, e
    cp 0x{home_b:02x}
    ld a, 0xd0
    ret z
    ld a, 6
    jp fail

test_error: defb 0
cart_in: defb 0
cur_a: defb 0x{home_a:02x}
cur_b: defb 0x{home_b:02x}
pageins: defb 0
im1_hits: defb 0
im1_0: defb 0
im1_1: defb 0
frames0: defw 0
frames_delta: defw 0
sp_after: defw 0
iy_after: defw 0
ix_after: defw 0
i_after: defb 0
iff_after: defb 0
next3d_mode: defb 0
c3d_dirty: defb 0
c3d_spxn_pages: defb 0x{kernel_a:02x}, 0x{kernel_b:02x}
steps:
    BINARY "steps.bin"
"""

VECTORS = {0x0000: "mock_stray", 0x0038: "mock_im1", 0x007C: "mock_pageout", 0x3E81: "mock_push_a",
           0x3E84: "mock_pop_a", 0x3E87: "mock_push_b", 0x3E8A: "mock_pop_b",
           0x3FF9: "mock_pagein"}


def home_page(seed):
    return bytes((i * seed + 1) & 0xFF for i in range(4096))


class SpectranextView3DTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.assembler = shutil.which("z88dk-z80asm")
        cls.ticks = shutil.which("z88dk-ticks")
        if not cls.assembler or not cls.ticks:
            raise unittest.SkipTest("z88dk-z80asm and z88dk-ticks are required")
        cls.temporary = tempfile.TemporaryDirectory(prefix="spxn_view3d_")
        cls.work = Path(cls.temporary.name)
        cls.arts = (U.Art(), isometric_art(), escultura_art())
        cls.symbols = assemble(ORG, ADDRESSES, cls.work / "kernel.bin", cls.assembler)
        cls.image = (cls.work / "kernel.bin").read_bytes()

    @classmethod
    def tearDownClass(cls):
        if hasattr(cls, "temporary"):
            cls.temporary.cleanup()

    def run_steps(self, steps, cycles=80_000_000):
        """steps: (State, req, mode). Returns (RAM, results per step)."""
        blocks = b"".join(state.block(req)[:-1] + bytes((req, mode))
                          for state, req, mode in steps)
        (self.work / "steps.bin").write_bytes(blocks)
        driver = self.work / "driver.asm"
        driver.write_text(DRIVER.format(
            cache=CACHE, result=RESULT, count=len(steps), res=RES,
            kernel_a=KERNEL_A, kernel_b=KERNEL_B, home_a=HOME_A, home_b=HOME_B))
        binary = self.work / "driver.bin"
        run = subprocess.run([self.assembler, "-b", "-m", f"-I={ROOT}", f"-o={binary}",
                              str(driver)], cwd=self.work, capture_output=True, text=True)
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
        symbols = parse_map(binary.with_suffix(".map"))
        memory = bytearray(65536)
        memory[0xA000:0xC000] = self.image
        memory[0xC000:0xD000] = home_page(7)
        memory[0xD000:0xE000] = home_page(13)
        for at, name in VECTORS.items():
            target = symbols[name]
            memory[at:at + 3] = bytes((0xC3, target & 0xFF, target >> 8))
        code = binary.read_bytes()
        memory[0x8000:0x8000 + len(code)] = code
        self.assertLess(0x8000 + len(code), RESULT)
        mem_file = self.work / "memory.bin"
        mem_file.write_bytes(bytes(memory))
        out = self.work / "ram.bin"
        run = subprocess.run(
            [self.ticks, "-pc", f"{symbols['test_start']:04x}",
             "-end", f"{symbols['test_done']:04x}", "-counter", str(cycles),
             "-int", str(FRAME), "-output", str(out), str(mem_file)],
            capture_output=True, text=True,
        )
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
        ram = out.read_bytes()
        self.assertEqual(int.from_bytes(ram[0x10006:0x10008], "little"), symbols["test_done"],
                         "driver did not finish within the cycle budget")
        self.assertEqual(ram[symbols["test_error"]], 0, "ROM model fault")
        results = []
        for index in range(len(steps)):
            raw = ram[RESULT + 16 * index:RESULT + 16 * index + 16]
            results.append(dict(zip(FIELDS, (
                raw[0] | raw[1] << 8, raw[2] | raw[3] << 8, raw[4], raw[5], raw[6],
                raw[7], raw[8], raw[9], raw[10] | raw[11] << 8, raw[12], raw[13],
                raw[14], raw[15]))))
        return ram, results, symbols

    def assert_restored(self, ram, result, pageins):
        self.assertEqual(result["sp"], 0xFF00 - 6, "stack unbalanced")
        self.assertEqual(result["iy"], 0x5C3A)
        self.assertEqual(result["ix_changed"], 0, "IX not restored")
        self.assertEqual(result["i"], 0x3F)
        self.assertEqual(result["iff"], 1)
        self.assertEqual(result["cart_in"], 0)
        self.assertEqual((result["cur_a"], result["cur_b"]), (HOME_A, HOME_B))
        self.assertEqual(result["pageins"], pageins)
        self.assertEqual(result["im1_during"], 0, "IM 1 counted a frame inside the call")
        self.assertEqual(result["im1_after"], 1, "IM 1 not restored after the call")
        # The cartridge's own pages are back in the windows, unchanged.
        self.assertEqual(ram[0x1000:0x2000], home_page(7))
        self.assertEqual(ram[0x2000:0x3000], home_page(13))

    def assert_screen(self, ram, state, label):
        bitmap, attrs = U.window_from_screen(ram[0x4000:0x5B00])
        art = self.arts[state.piece_set]
        want = U.render(art, state.pieces, state.display_flags(), state.flip,
                        state.coord, state.theme)
        self.assertEqual((bitmap, attrs), want, label)

    def test_image_layout(self):
        self.assertEqual(self.image[:257], bytes((0x11,)) * 257)
        self.assertEqual(self.image[0x101:0x103], b"\x33\x44")
        self.assertEqual(self.image[0x103], 0xC3)
        # push hl; ld hl,(FRAMES); inc hl; ld (FRAMES),hl; pop hl; ei; reti
        self.assertEqual(self.image[0x111:0x11D],
                         bytes.fromhex("e52a785c2322785ce1fbed4d"))
        self.assertLessEqual(self.symbols["c3d_state_end"], ORG + 0x1E00)

    def test_full_then_move(self):
        a = State("r2q1rk1/ppp2ppp/2np1n2/2b1p1B1/2B1P1b1/2NP1N2/PPP2PPP/R2Q1RK1", coord=19)
        b = State("r2q1rk1/ppp2ppp/2np1n2/2b1p1B1/2B1P3/2NP1b2/PPP2PPP/R2Q1RK1", coord=45)
        ram, results, symbols = self.run_steps([(a, FULL, 1), (b, CHANGE, 1)])
        self.assert_restored(ram, results[0], 1)
        self.assert_restored(ram, results[1], 2)
        self.assertEqual(results[0]["dirty"], 0)
        # A full redraw spans several frames, counted by the image's IM 2 ISR.
        self.assertGreaterEqual(results[0]["frames"], 2)
        self.assertGreaterEqual(results[1]["frames"], 1)
        self.assert_screen(ram, b, "move after full")
        # The kernel's shown state stayed in its SRAM page between calls.
        self.assertEqual(ram[0xA000:0xA101], self.image[:0x101])

    def test_set_switch_survives_cartridge_page_restore(self):
        steps = []
        for target in (2, 0, 1, 2):
            state = State(piece_set=target)
            steps.append((state, CHANGE if steps else FULL, 1))
            with self.subTest(sets=[step[0].piece_set for step in steps]):
                ram, results, _ = self.run_steps(steps)
                self.assert_restored(ram, results[-1], len(steps))
                self.assert_screen(ram, state, f"switch to set {target}")

    def test_idle_requests_leave_the_cartridge_alone(self):
        state = State()
        ram, results, _ = self.run_steps([
            (state, FULL, 0),            # 2D view
            (state, 0, 1),               # nothing changed
            (state, 0x80 | FULL, 1),     # suspended under a panel
        ])
        for result in results:
            self.assertEqual(result["pageins"], 0)
            self.assertEqual(result["sp"], 0xFF00 - 6)
            self.assertEqual(result["iff"], 1)
        self.assertEqual(results[2]["dirty"], 0x80 | FULL)
        self.assertEqual(ram[0x4000:0x5B00], bytes(0x1B00))


if __name__ == "__main__":
    unittest.main()
