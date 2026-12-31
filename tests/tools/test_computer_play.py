"""Run local games in the linked firmware with scripted keys and modeled paging."""

import argparse
import base64
import hashlib
import struct
import sys
import tempfile
from pathlib import Path

import test_chess_engine as vectors

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "build" / "pychess")]
import chess
import z80
from build_cx5 import (
    CLASSIC_SIZE,
    CLASSIC_THINK_AT,
    CLASSIC_WORK_END,
    NEXT,
    NEXT_HIGH,
    SPECTRANEXT,
    SPECTRANEXT_SIZE,
    SPXN_CPU_IO_AT,
    SPXN_EVAL,
    SPXN_HIGH,
    SPXN_NET_WORK_END,
    SPXN_RELAC_AT,
    SPXN_RELAC_SIZE,
    SPXN_ROWS_SIZE,
    SPXN_VECTORS,
    SPXN_WIN_A,
    SPXN_WORKSPACE,
    THINK_AT,
    assemble,
    classic,
    map_symbols,
    next_think,
    shatranj_classic_net,
    shatranj_spectranext_net,
    spectranext,
    spectranext_think,
    target_image,
)
from chess_z80 import Z80Engine, default_nn32, guard_writes, snapshot, FRAME, BUDGET
from gen_next_nex import (
    COMPUTER_BANK,
    COMPUTER_KPK_BANK,
    NEX_BANK_ORDER,
    TT_BANKS,
)
from gen_overlay_atlas import (
    COMPUTER_IDLE,
    COMPUTER_PAGES,
    FINGERPRINT_OFFSET,
    HEADER_LEN,
    PAGE_LEN_OFFSET,
    PAGE_SIZE,
)
from gen_overlay_defs import parse_map
from pack_single_tap import DAT_BASE, NET_BASE, NET_COUNT, NET_SIZE, NET_STRIDE
from test_c2asm_computer_play_res import wood

CANCEL, UP, DOWN, RIGHT, MENU = 0x8A, 0x81, 0x82, 0x84, 0x90
ENTER, SPACE, YES, NO = 13, 32, ord("y"), ord("n")
RESET = [MENU, RIGHT, ENTER, YES]  # GAME > RESET
LEAVE = [MENU, RIGHT, DOWN, ENTER, YES]  # GAME > LEAVE
LEAVE_FROM_GAME = [MENU, DOWN, ENTER, YES]  # GAME > LEAVE after RESET
LOAD_CPU = [MENU, DOWN, ENTER]  # FILE > LOAD
RESIGN = [MENU, RIGHT, RIGHT, DOWN, ENTER, YES]  # OFFER > RESGN
# SPECTRUM_GUI_MSG_*
GAME_STARTED, DRAW_REJECTED, DRAW_OFFERED, RESTART_OFFER, NO_TAKEBACK = 14, 15, 17, 19, 26
LOAD_OK = 28
NOTE_SAVED, NOTE_CONFIRM, LEAVE_CONFIRM = 57, 64, 65
LOAD_FEN = "r1bq1rk1/ppp2ppp/2np1n2/2b1p3/2B1P3/2NP1N2/PPP2PPP/R1BQ1RK1 w - - 0 1"
TURN_STATS_FLAGS = 18  # asm/app/turn_stats_layout.inc
# Bishop and knight, two bishops, the wrong bishop and a lone pawn: CX5 swaps its
# evaluation for these, with code of its own in every memory layout.
ENDINGS = (
    "8/8/8/4k3/8/8/8/2B1K1N1 w - - 0 1",
    "2b1k1n1/8/8/8/4K3/8/8/8 b - - 0 1",
    "8/8/8/4k3/8/8/8/2B1KB2 w - - 0 1",
    "8/8/4k3/8/P7/8/8/2B1K3 b - - 0 1",
    "8/8/4k3/8/8/4K3/4P3/8 w - - 0 1",
)
# The king table of the side ahead must not wrap below zero at a corner far from
# the rival king: the engine trades rooks instead of walking its king there.
CORNERS = {
    "8/1K3ppp/8/8/8/1R6/5PPP/7k w - - 0 1": "b3g3",
    "7K/5ppp/1r6/8/8/8/1k3PPP/8 b - - 0 1": "b6g6",
}


# A queen, a knight and a bishop left hanging, and the moves that win them.
HANGING = {
    "rnb1kbnr/pppp1ppp/8/4p3/4P2q/5N2/PPPP1PPP/RNBQKB1R w KQkq - 0 1": ("f3h4",),
    "r1bqkbnr/pppp1ppp/8/8/3nP3/5N2/PPP2PPP/RNBQKB1R w KQkq - 0 1": ("f3d4", "d1d4"),
    "rn1qkbnr/ppp2ppp/3p4/4p3/4P1b1/7P/PPPP1PP1/RNBQKBNR w KQkq - 0 1": ("h3g4", "d1g4"),
}
DOUBLED = (  # the most advanced pawn counts for either side
    "8/8/3P3k/3P4/8/K7/3P4/8 b - - 0 1",
    "8/7K/4P3/4P1k1/8/8/8/8 b - - 0 1",
)
NO_SCORE = 0x4000  # cx_clock: neither level nor a mate
TIMED_FRAMES = (96, 144, 216, 324, 484)  # LEVEL 5..9 at 50 Hz
CLASSIC_FRAMES = (*TIMED_FRAMES[:4], 510)
CLASSIC_PHASE_FRAMES = (
    (75, 113, 169, 254, 400),   # slot 0: 8..16 +Q (400/511)
    (96, 144, 216, 323, 510),   # slot 1: 8..16 noQ (510/511)
    (141, 211, 317, 476, 750),  # slot 2: 17..24 +Q (750/511)
    (138, 207, 311, 466, 735),  # slot 3: 17..24 noQ (735/511)
    (120, 180, 271, 406, 640),  # slot 4: 25..28 (640/511)
    (92, 138, 207, 311, 490),   # slot 5: 29..32 (490/511)
    (61, 92, 137, 206, 325),    # slot 6: <8 pieces (325/511, no net)
)
# Per-slot CX1.2 search constants patched by Bank 13 net_cfg_apply (row 7 = computer.bin defaults).
# Columns (16): P_STREAK, P_DROP, P_LMRRATE, P_LMP1, P_LMPRATE, P_RAZOR, FUT1, FUT2, FUT3,
#               P_NNC_HI, (256 - P_NNC_LO), P_STAT1, P_STAT2, P_LMRFROM, (P_LMP2 - 1), P_ASP.
CLASSIC_PHASE_PARAMS = (
    (4, 9, 126, 17, 162, 20, 37, 32,  9, 46, 192, 6, 18,  8, 16, 5),  # slot 0 (8..16 +Q)
    (4, 9, 129, 14, 156, 14, 35, 30,  9, 53, 187, 5, 17,  8, 16, 5),  # slot 1 (8..16 noQ)
    (4, 9, 119, 18, 157, 18, 42, 31,  9, 56, 189, 6, 18,  8, 16, 5),  # slot 2 (17..24 +Q)
    (4, 9, 121, 15, 159, 17, 38, 32,  9, 48, 207, 5, 17,  8, 16, 5),  # slot 3 (17..24 noQ)
    (4, 9, 123, 17, 160, 15, 36, 29, 10, 53, 194, 6, 13, 11, 14, 6),  # slot 4 (25..28)
    (4, 9, 127, 18, 155, 16, 31, 25, 10, 66, 199, 6, 13, 11, 14, 6),  # slot 5 (29..32)
    (4, 9, 126, 16, 159, 17, 38, 32,  8, 55, 199, 7, 19,  8, 18, 5),  # slot 6 (<8 pieces)
    (5, 11, 126, 16, 159, 17, 38, 32, 9, 55, 199, 6, 18,  9, 17, 6),  # row 7: defaults
)
# (address, column_index, transform) for all 20 patched sites (4 in Bank 14, 16 in MAIN).
CLASSIC_PARAM_SITES = (
    (0xA3BC, 0, lambda v: v),            # P_STREAK (MAIN)
    (0xA38F, 1, lambda v: v),            # P_DROP (MAIN)
    (0x296E, 2, lambda v: v),            # P_LMRRATE (Bank 14)
    (0x979B, 2, lambda v: v),            # P_LMRRATE (MAIN)
    (0x94CF, 3, lambda v: v),            # P_LMP1 copy #1 (MAIN)
    (0x97A3, 3, lambda v: v),            # P_LMP1 copy #2 (MAIN)
    (0x9664, 4, lambda v: v),            # P_LMPRATE (MAIN)
    (0x9419, 5, lambda v: v),            # P_RAZOR (MAIN)
    (0x9883, 6, lambda v: v),            # FUT1 (MAIN)
    (0x9884, 7, lambda v: v),            # FUT2 (MAIN)
    (0x9885, 8, lambda v: v),            # FUT3 (MAIN)
    (0xA49D, 9, lambda v: v),            # P_NNC_HI (MAIN)
    (0xA4BE, 10, lambda v: v),           # 256 - P_NNC_LO (MAIN)
    (0x9558, 11, lambda v: v),           # P_STAT1 (MAIN)
    (0x955D, 12, lambda v: v),           # P_STAT2 (MAIN)
    (0x2967, 13, lambda v: v),           # P_LMRFROM (Bank 14)
    (0x9793, 13, lambda v: (v - 1) & 255),  # P_LMRFROM - 1 (MAIN)
    (0x966E, 14, lambda v: v),           # P_LMP2 - 1 (MAIN)
    (0x3060, 15, lambda v: (-v) & 255),  # -P_ASP (Bank 14)
    (0x3067, 15, lambda v: (2 * v) & 255),  # 2 * P_ASP (Bank 14)
)


def patch_classic_params(image: bytes, row: int) -> bytes:
    """Return a Classic engine image with CLASSIC_PHASE_PARAMS[row] applied to all 20 sites."""
    buf = bytearray(image)
    vals = CLASSIC_PHASE_PARAMS[row]
    for addr, col, fn in CLASSIC_PARAM_SITES:
        off = (addr - 0x2000) if addr < 0x4000 else (8192 + addr - 0x9000)
        buf[off] = fn(vals[col])
    return bytes(buf)


SPXN_L9_DIV5 = (80, 102, 150, 147, 128, 98, 65, 102)  # slots 0..6 + row 7 fallback (510)
SPXN_NET_SIZE = 32768
SPXN_NET_COUNT = 6
SPXN_ROM_SETPAGEA_VEC = bytes.fromhex("c3 5a 0f")
SPXN_ROM_SETPAGEB_VEC = bytes.fromhex("c3 65 0f")
SPXN_ROM_SETPAGEA_BODY = bytes.fromhex("c5 01 3b 00 32 06 3f ed 79 c1 c9")
SPXN_ROM_SETPAGEB_BODY = bytes.fromhex("c5 01 3b 01 32 07 3f ed 79 c1 c9")


def _spxn_level_row(l9_div5: int) -> tuple[int, ...]:
    """Exact integer scaling of asm/spectrum/computer_level.inc (IFDEF THINK_SPXN)."""
    l9 = l9_div5 * 5
    l5 = (3 * l9 + 8) >> 4
    l6 = (l5 * 3 + 1) >> 1
    l7 = (l6 * 3 + 1) >> 1
    l8 = (l7 * 3 + 1) >> 1
    return (l5, l6, l7, l8, l9)


SPXN_PHASE_FRAMES = tuple(_spxn_level_row(v) for v in SPXN_L9_DIV5[:7])
SPXN_FALLBACK_FRAMES = _spxn_level_row(SPXN_L9_DIV5[7])


def spxn_param_sites(bridge):
    """Return the 20 symbolic (addr, col, transform) CX1.2 SPSA patch sites for Spectranext."""
    return (
        (bridge["spxn_patch_streak"], 0, lambda v: v),
        (bridge["spxn_patch_drop"], 1, lambda v: v),
        (bridge["spxn_patch_lmrrate_lo"], 2, lambda v: v),
        (bridge["spxn_patch_lmrrate_hi"], 2, lambda v: v),
        (bridge["spxn_patch_lmp1_a"], 3, lambda v: v),
        (bridge["spxn_patch_lmp1_b"], 3, lambda v: v),
        (bridge["spxn_patch_lmprate"], 4, lambda v: v),
        (bridge["spxn_patch_razor"], 5, lambda v: v),
        (bridge["spxn_patch_fut1"], 6, lambda v: v),
        (bridge["spxn_patch_fut2"], 7, lambda v: v),
        (bridge["spxn_patch_fut3"], 8, lambda v: v),
        (bridge["spxn_patch_nnc_hi"], 9, lambda v: v),
        (bridge["spxn_patch_nnc_lo"], 10, lambda v: v),
        (bridge["spxn_patch_stat1"], 11, lambda v: v),
        (bridge["spxn_patch_stat2"], 12, lambda v: v),
        (bridge["spxn_patch_lmrfrom_lo"], 13, lambda v: v),
        (bridge["spxn_patch_lmrfrom_hi"], 13, lambda v: (v - 1) & 255),
        (bridge["spxn_patch_lmp2"], 14, lambda v: v),
        (bridge["spxn_patch_asp_lo"], 15, lambda v: (-v) & 255),
        (bridge["spxn_patch_asp_hi"], 15, lambda v: (2 * v) & 255),
    )


def patch_spxn_params(image: bytes, bridge, row: int) -> bytes:
    """Return a Spectranext engine image with CLASSIC_PHASE_PARAMS[row] applied to all 20 sites."""
    buf = bytearray(image)
    vals = CLASSIC_PHASE_PARAMS[row]
    for addr, col, fn in spxn_param_sites(bridge):
        if 0x2000 <= addr < 0x3000:
            off = addr - 0x2000
        elif 0x1000 <= addr < 0x2000:
            off = 4096 + addr - 0x1000
        else:
            assert 0x9000 <= addr < 0xB000, hex(addr)
            off = 8192 + addr - 0x9000
        buf[off] = fn(vals[col])
    return bytes(buf)


def _spxn_net_match7(position: bytes) -> int:
    """7-bucket piece-count + queen selector matching think_spxn_page.asm net_match7."""
    count = 0
    queens = False
    for b in position[:64]:
        if b != ord("."):
            count += 1
            if b in (ord("Q"), ord("q")):
                queens = True
    if count < 8:
        return 6
    if count > 28:
        return 5
    if count > 24:
        return 4
    if count > 16:
        return 2 if queens else 3
    return 0 if queens else 1


def spxn_guard_writes(cpu, paging=None, answer=None, *, page_a_fn=None, page_b_fn=None,
                      net_pages_fn=None, cache_page=None):
    """Strict write guard for Spectranext CX1.2 (linked firmware or standalone SpxnNetEngine)."""
    writable = [
        (0x200A, 0x2010),
        (0x2053, 0x3000),
        (0x1000, 0x13E0),
        (0x1400, 0x2000),
        (0x6820, 0x6C20),
        (0x9000, 0xB000),
        (SPXN_WORKSPACE, SPXN_NET_WORK_END),
    ]
    if paging is not None:
        writable.extend([
            (0x6500, 0x6574),  # ponder_*, computer_dyn_pages, think_ring, book_*, spxn_cur_l9
            (0x6CF5, 0x6CF9),  # computer_ram_swapped, computer_net_phase, computer_ovl_borrowed, computer_dyn_count
            (0x5BFC, 0x5BFE),  # spxn_net_avail, spxn_direct_staged
        ])
    cpu.mark_addrs(0, 65536, cpu.WRITE_MARK)
    for first, end in writable:
        cpu.unmark_addrs(first, end - first, cpu.WRITE_MARK)
    for row in range(5):
        for pair in range(4):
            cpu.unmark_addrs(0x4AD3 + row * 256 + pair * 3, 2, cpu.WRITE_MARK)
    if paging is not None:
        cpu.unmark_addrs(0x599F, 1, cpu.WRITE_MARK)
        for row in range(4):
            cpu.unmark_addrs(0x4A9F + row * 256, 1, cpu.WRITE_MARK)

    mem = cpu.memory
    code = [
        (0x0F5A, 0x0F70),
        (0x1000, 0x2000),
        (0x2000, 0x3000),
        (0x6820, 0x6F48),
        (0x9000, 0x9000 + SPXN_HIGH),
        (SPXN_EVAL, 0xB000),
    ]

    def write(address, value):
        pc = cpu.pc
        if paging is not None and (not paging.engine_mapped() or not any(lo <= pc < hi for lo, hi in code)):
            mem[address] = value
            return
        # Real ROM SETPAGEA/B at 0x0F5A..0x0F6F update sysvars 0x3F06/0x3F07 and push BC.
        if 0x0F5A <= pc < 0x0F70 and (
            address in (0x3F06, 0x3F07) or (cpu.sp - 2 <= address < cpu.sp)
        ):
            mem[address] = value
            return
        # Main-RAM IM2 handler at 0x6E6E updates FRAMES (0x5C78..0x5C79) and swaps stack top.
        if 0x6E6E <= pc <= 0x6E7D and (
            address in (0x5C78, 0x5C79) or (cpu.sp - 2 <= address <= cpu.sp + 1)
        ):
            mem[address] = value
            return
        # THINK/net_cfg running from Page 4 (0x1000..0x2000) sets engine header/position/answer.
        if paging is not None and paging.think_mapped() and 0x1000 <= pc < 0x2000 and (
            0x2006 <= address < 0x200A
            or 0x2010 <= address < 0x2053
            or (answer is not None and answer <= address < answer + 67)
        ):
            mem[address] = value
            return
        # 4 KiB NNC cache in Page B (P9) and NNC bank pages in Page A/B may write anywhere in window.
        win_a = paging.windows["a"] if paging is not None else (page_a_fn() if page_a_fn else None)
        win_b = paging.windows["b"] if paging is not None else (page_b_fn() if page_b_fn else None)
        net_set = paging.net_pages_set() if paging is not None else (net_pages_fn() if net_pages_fn else ())
        c_page = paging.cache_page if paging is not None else cache_page
        if 0x2000 <= address < 0x3000 and (win_b == c_page or win_b in net_set):
            mem[address] = value
            return
        if 0x1000 <= address < 0x2000 and win_a in net_set:
            mem[address] = value
            return
        # Caller stack push above SPXN_THINK_VARS (game stack during computer_gate / standalone caller).
        if address >= 0xFB00 and cpu.sp - 2 <= address < cpu.sp:
            mem[address] = value
            return
        where = f"next PC={pc:#06x}"
        if mem[pc - 3] in (0x22, 0x32) and struct.unpack_from("<H", mem, pc - 2)[0] == address:
            where = f"PC={pc - 3:#06x} ({where})"
        raise AssertionError(f"CX Spectranext illegal write at {address:#06x}, {where}")

    cpu.set_write_callback(write)


class SpxnNetEngine:
    """Standalone Z80 runner for shatranj-spectranext-net with real ROM SETPAGEA/B and 4 KiB cache."""

    def __init__(self, image_or_path, guard=True, *, frame_t=FRAME, net=None, bridge=None):
        self.image = bytes(image_or_path) if isinstance(image_or_path, (bytes, bytearray)) else Path(image_or_path).read_bytes()
        assert len(self.image) == SPECTRANEXT_SIZE, len(self.image)
        self.guard = guard
        self.frame_t = frame_t
        self.net = bytes(net) if net else None
        if self.net is not None:
            assert len(self.net) in (SPXN_NET_SIZE, SPXN_NET_COUNT * SPXN_NET_SIZE), len(self.net)
        self.bridge = bridge if bridge is not None else parse_map(ROOT_BUILD / "spectranext/think_spxn_page.map")
        self.keys = ()
        self.reset()

    def reset(self):
        self.spans = [
            (0x2000, self.image[:4096]),
            (0x1000, self.image[4096:8192]),
            (0x9000, self.image[8192:16384]),
            (0x6820, self.image[20480:21504]),
        ]

    def execute(self, position: bytes, cycles: int = BUDGET, depth: int | None = None, start: int = 0):
        machine = z80.Z80Machine()
        mem = machine.memory
        eng_p0, eng_p1, relac_page, cache_page = 0xC4, 0xC5, 0xD2, 0xCD
        net_ids = (0xD5, 0xD6, 0xD7, 0xC9, 0xCA, 0xCB, 0xCC, 0xCE)
        net_blob = None
        if self.net is not None:
            if len(self.net) == SPXN_NET_SIZE:
                net_blob = self.net
            else:
                slot = _spxn_net_match7(position)
                if slot < SPXN_NET_COUNT:
                    net_blob = self.net[slot * SPXN_NET_SIZE : (slot + 1) * SPXN_NET_SIZE]
        pages = {
            eng_p0: bytearray(self.spans[0][1]),
            eng_p1: bytearray(self.spans[1][1]),
            relac_page: bytearray(4096),
            cache_page: bytearray(4096),
        }
        pages[relac_page][SPXN_RELAC_AT - 0x1000 : SPXN_RELAC_AT - 0x1000 + SPXN_RELAC_SIZE] = (
            self.image[4096 : 4096 + SPXN_RELAC_SIZE]
        )
        if net_blob is not None:
            for i, pid in enumerate(net_ids):
                pages[pid] = bytearray(net_blob[i * 4096 : (i + 1) * 4096])
        win = {"a": eng_p1, "b": eng_p0}

        if self.guard:
            spxn_guard_writes(
                machine,
                page_a_fn=lambda: win["a"],
                page_b_fn=lambda: win["b"],
                net_pages_fn=lambda: net_ids if net_blob is not None else (),
                cache_page=cache_page,
            )

        machine.set_memory_block(0x1000, b"\xa5" * 0xB000)
        for address, data in self.spans:
            machine.set_memory_block(address, data)
        machine.set_memory_block(0x3E33, SPXN_ROM_SETPAGEA_VEC)
        machine.set_memory_block(0x3E36, SPXN_ROM_SETPAGEB_VEC)
        machine.set_memory_block(0x0F5A, SPXN_ROM_SETPAGEA_BODY)
        machine.set_memory_block(0x0F65, SPXN_ROM_SETPAGEB_BODY)
        mem[self.bridge["spxn_relac_page"]] = relac_page
        mem[self.bridge["spxn_relac_p1"]] = eng_p1
        mem[SPXN_WIN_A] = eng_p1
        mem[SPXN_WIN_A + 1] = eng_p0
        mem[self.bridge["spxn_eng_p0"]] = eng_p0
        mem[self.bridge["spxn_eng_p1"]] = eng_p1
        net_table = (*net_ids, cache_page) if net_blob is not None else (
            eng_p1, eng_p0, eng_p0, eng_p0, eng_p0, eng_p0, eng_p0, eng_p0, cache_page
        )
        mem[self.bridge["spxn_net_pages"] : self.bridge["spxn_net_pages"] + 9] = bytes(net_table)
        machine.set_memory_block(0xAB00, bytes([0x6E]) * 257)
        machine.set_memory_block(0x6E6E, bytes.fromhex("e5 2a785c 23 22785c e1 fb ed4d"))

        def out(port, value):
            assert port in (0x003B, 0x013B) and value in pages, (hex(port), hex(value))
            w = "a" if port == 0x003B else "b"
            base = 0x1000 if w == "a" else 0x2000
            old = win[w]
            if old == relac_page:
                assert bytes(mem[base : base + 4096]) == bytes(pages[relac_page])
            else:
                pages[old][:] = mem[base : base + 4096]
            mem[base : base + 4096] = pages[value]
            win[w] = value

        machine.set_output_callback(out)
        machine.set_memory_block(0xC200, bytes((0x3E, 0xAB)) + bytes.fromhex("ed47 ed5e fb cd0020 f3"))
        machine.pc, machine.sp = 0xC200, 0xFDF0
        machine.set_breakpoint(0xC20B)
        stop = cycles - 5 * self.frame_t
        elapsed = 0
        machine.set_input_callback(
            lambda port: 254 if (elapsed >= stop or (port >> 8) in self.keys) else 255
        )
        mem[0x2010:0x2053] = position
        limit = struct.unpack_from("<H", mem, 0x2006)[0]
        frames = min(limit, cycles // self.frame_t - 5)
        struct.pack_into("<H", mem, 0x2006, frames)
        depths = mem[0x2009]
        if depth is not None:
            mem[0x2009] = depth
        struct.pack_into("<H", mem, 0x5C78, start)
        tick = self.frame_t
        while machine.pc != 0xC20B:
            before = machine.frame_tick
            machine.ticks_to_stop = max(1, min(90000, tick - elapsed))
            machine.run()
            elapsed += (machine.frame_tick - before) % 100000
            if elapsed >= tick:
                steps = 0
                while elapsed < tick + 32 and machine.pc != 0xC20B:
                    steps += 1
                    assert steps < 64
                    before = machine.frame_tick
                    accepted = machine.on_handle_active_int()
                    if not accepted:
                        machine.ticks_to_stop = 1
                        machine.run()
                    elapsed += (machine.frame_tick - before) % 100000
                    if accepted:
                        assert machine.pc == 0x6E6E, hex(machine.pc)
                        break
                tick += self.frame_t
            if elapsed > cycles:
                raise TimeoutError(f"CX Spectranext at {machine.pc:#06x} after {elapsed} T")
        assert machine.sp == 0xFDF0 and bytes(mem[0x2010:0x2053]) == position
        assert win["a"] == eng_p1 and win["b"] == eng_p0, win
        assert mem[SPXN_WIN_A] == eng_p1 and mem[SPXN_WIN_A + 1] == eng_p0
        struct.pack_into("<H", mem, 0x2006, limit)
        mem[0x2009] = depths
        self.spans = [(a, bytes(mem[a : a + len(data)])) for a, data in self.spans]
        self.elapsed = elapsed
        self.frames = (struct.unpack_from("<H", mem, 0x5C78)[0] - start) & 65535
        self.depth, self.status, self.nodes = struct.unpack_from("<BBI", mem, 0x200A)
        self.score = struct.unpack_from("<h", mem, 0x2059)[0]
        self.move = bytes(mem[0x2053:0x2059]).split(b"\0")[0].decode("ascii")
        return self.move, elapsed

    def choose(self, board, cycles):
        return self.execute(snapshot(board), cycles)


def typed(text):
    return [ENTER, *text.encode(), ENTER]


def encode_b64_save(board, ply, host_color, view_flags, flags=1, timers=b"\x00" * 6):
    table = ".PNBRQK?pnbrqk"
    snap = snapshot(board)
    wire = bytearray(45)
    for i in range(32):
        wire[i] = (table.index(chr(snap[2 * i])) << 4) | table.index(chr(snap[2 * i + 1]))
    wire[32] = (
        (snap[64] & 1)
        | ((host_color & 1) << 1)
        | ((snap[65] & 0x0F) << 2)
        | ((view_flags & 1) << 6)
    )
    wire[33] = snap[66]
    wire[34], wire[35] = ply & 0xFF, (ply >> 8) & 0xFF
    wire[36] = flags
    wire[37:43] = timers
    wire[43] = 1
    crc = 0
    for byte in wire[:44]:
        crc ^= byte
        for _ in range(8):
            crc = ((crc << 1) ^ 0x07) & 0xFF if crc & 0x80 else (crc << 1) & 0xFF
    wire[44] = crc
    return base64.urlsafe_b64encode(wire)


def check_raise(engine, sym):
    """Check both bounds, including 0x0002 - 0xfffe with a zero high byte."""
    cpu = z80.Z80Machine()
    for address, data in engine.spans:
        cpu.set_memory_block(address, data)
    cpu.ix = sym["ROOT"]
    cpu.set_breakpoint(0x4000)
    for lo, hi in ((1, 0xFFFE), (0x7FFF, 0x8001)):
        for score in (lo - 1, lo, lo + 1, hi - 1, hi, hi + 1):
            struct.pack_into("<HH", cpu.memory, cpu.ix + sym["S_LO"], lo, hi)
            cpu.hl, cpu.sp, cpu.pc = score, 0xFDF0, sym["cpu_raise"]
            struct.pack_into("<H", cpu.memory, cpu.sp, 0x4000)
            cpu.ticks_to_stop = 1000
            while cpu.run() == cpu._END_OF_FRAME:
                pass
            assert cpu.pc == 0x4000
            assert struct.unpack_from("<HH", cpu.memory, cpu.ix + sym["S_LO"]) == (max(lo, score), hi)
            assert bool(cpu.f & 1) == (score >= hi)
            if score >= hi:
                assert cpu.hl == score  # cn_stand returns directly on cutoff
            else:
                assert bool(cpu.f & 0x40) == (score <= lo)


def check_clock(engine, sym):
    """Run the actual root commit at the soft limits, across FRAMES wrap."""
    cpu = z80.Z80Machine()
    mem = cpu.memory
    for address, data in engine.spans:
        cpu.set_memory_block(address, data)
    for name in ("cs_next", "cpu_return"):
        cpu.set_breakpoint(sym[name])
    def run_commit():
        cpu.ticks_to_stop = 5000
        while cpu.run() == cpu._END_OF_FRAME:
            pass

    start = 65532
    mem[sym["cpu_pick"] : sym["cpu_pick"] + 3] = bytes((0xA4, 0x84, 0))
    # Stops in sixteenths of LEVEL below the cap: P_STB once the move has held
    # for P_STREAK iterations without dropping over P_DROP, P_UNC otherwise.
    held, fall = sym["P_STREAK"] - 1, sym["P_DROP"]
    for budget in (*TIMED_FRAMES, CLASSIC_FRAMES[4], 115, 580):
        stable = budget * sym["P_STB"] // 16
        soft = budget * 2 - stable
        late = budget * 2 - budget * sym["P_UNC"] // 16
        struct.pack_into("<H", mem, sym["cpu_frames"], budget)
        hit_limit = budget + budget // 2 + budget // 4
        hit_soft = hit_limit - stable
        assert soft < late
        for maximum, streak, ticks, drop, changed, stop in (
            (7, held - 1, soft, 0, False, False),
            (7, held, soft - 1, 0, False, False),
            (7, held, soft, fall, False, True),
            (7, held, soft, fall + 1, False, False),
            (7, held, late - 1, 0, True, False),
            (7, held, late, 0, True, True),
            (0x87, held, hit_soft - 1, 0, False, False),
            (0x87, held, hit_soft, 0, False, True),
        ):
            mem[sym["cpu_max"]] = maximum
            limit = hit_limit if maximum == 0x87 else budget * 2
            struct.pack_into("<H", mem, sym["cpu_until"], (start + limit) & 65535)
            struct.pack_into("<H", mem, 0x5C78, (start + ticks) & 65535)
            struct.pack_into("<H", mem, sym["cx_previous"], 0x0184)
            mem[sym["cx_streak"]] = streak
            mem[sym["cpu_pv"]] = 0x21 if changed else 1
            mem[sym["cpu_depth"]] = 4
            struct.pack_into("<h", mem, sym["cpu_score"], 0)
            cpu.hl, cpu.sp, cpu.pc = 0x8000 - drop, 0xFDF0, sym["cs_commit"]
            run_commit()
            assert cpu.pc == sym["cpu_return" if stop else "cs_next"], (
                maximum,
                budget,
                ticks,
                drop,
                changed,
            )
            assert mem[sym["cx_streak"]] == (1 if changed else streak + 1)
    # Signed 16-bit overflow in cx_score: huge drop must not stop early, huge gain may stop.
    budget = 484
    soft = budget * 2 - budget * sym["P_STB"] // 16
    struct.pack_into("<H", mem, sym["cpu_frames"], budget)
    struct.pack_into("<H", mem, sym["cpu_until"], (start + budget * 2) & 65535)
    for prev_score, new_score, stop in ((20000, -20000, False), (-20000, 20000, True)):
        mem[sym["cpu_max"]] = 7
        struct.pack_into("<H", mem, 0x5C78, (start + soft) & 65535)
        struct.pack_into("<H", mem, sym["cx_previous"], 0x0184)
        mem[sym["cx_streak"]] = held
        mem[sym["cpu_pv"]] = 1
        mem[sym["cpu_depth"]] = 4
        struct.pack_into("<h", mem, sym["cpu_score"], prev_score)
        cpu.hl, cpu.sp, cpu.pc = (0x8000 + new_score) & 65535, 0xFDF0, sym["cs_commit"]
        run_commit()
        assert cpu.pc == sym["cpu_return" if stop else "cs_next"], (prev_score, new_score)
    # cx_arm must keep interrupts off across reading FRAMES and writing cpu_until.
    assert mem[sym["cx_arm"]] == 0xF3
    assert bytes(mem[sym["cx_deadline"] + 3 : sym["cx_deadline"] + 5]) == b"\xfb\xc9"
    # Unlimited THINK ponder (cpu_max = 9) updates streak, ignores clock, caps at depth 9 or mate.
    for streak, depth, score_hl, changed, stop in (
        (0, 1, 0x8000, True, False),
        (1, 5, 0x8000, False, False),
        (2, 6, 0x8000 - 25, False, False),
        (2, 8, 0x8000, False, False),
        (2, 9, 0x8000, False, True),
        (2, 4, 0xFE00, False, True),
    ):
        mem[sym["cpu_max"]] = 9
        struct.pack_into("<H", mem, 0x5C78, (start + 1000) & 65535)
        struct.pack_into("<H", mem, sym["cpu_until"], start)
        struct.pack_into("<H", mem, sym["cx_previous"], 0x0184)
        mem[sym["cx_streak"]] = streak
        mem[sym["cpu_pv"]] = 0x21 if changed else 1
        mem[sym["cpu_depth"]] = depth
        struct.pack_into("<h", mem, sym["cpu_score"], 0)
        cpu.hl, cpu.sp, cpu.pc = score_hl, 0xFDF0, sym["cs_commit"]
        run_commit()
        assert cpu.pc == sym["cpu_return" if stop else "cs_next"], (
            streak,
            depth,
            hex(score_hl),
            changed,
        )
        assert mem[sym["cx_streak"]] == (1 if changed else streak + 1)


def check_engine(engine, reference, *, skip_kpk_parity=False, skip_eval_parity=False):
    """Verify replies, legality, corners, Kd6, BREAK, doubled, hanging, and clock."""
    for fen in (*ENDINGS, *CORNERS, *(fen for fen, _ in vectors.PERFT), vectors.MATE_IN_ONE):
        replies = []
        for player in (engine, reference):
            player.reset()
            board = chess.Board(fen)
            player.execute(snapshot(board), 2_000_000_000, 3)
            assert board.parse_uci(player.move) in board.legal_moves, (fen, player.move)
            replies.append((player.move, player.score, player.depth, player.nodes))
        if not skip_eval_parity and not (skip_kpk_parity and len(board.piece_map()) <= 7):
            assert replies[0] == replies[1], (fen, replies)
        if fen in CORNERS:
            if skip_eval_parity:
                assert replies[0][1] > 50 and replies[0][0] not in ("b7a8", "b2a1"), (fen, replies)
            else:
                assert replies[0][0] == CORNERS[fen], (fen, replies)
    # Kd6 saves both pieces. A second visit must beat conceding a minor,
    # even with the tempo bonus at the leaf following the capture.
    ending = chess.Board("8/2N5/1k6/1B1K4/8/8/8/8 w - - 0 1")
    for board, only in ((ending, "d5d6"), (ending.mirror(), "d4d3")):
        engine.reset()
        for _ in range(2):
            engine.execute(snapshot(board), depth=2)
            assert engine.move == only, (board.fen(), engine.move, engine.score)
    # SPACE or CAPS SHIFT alone, which the player uses on the board, stop nothing.
    fen = vectors.PERFT[1][0]
    answers = []
    for keys in ((), (0x7F,), (0xFE,)):
        engine.reset()
        engine.keys = keys
        engine.execute(snapshot(chess.Board(fen)), 2_000_000_000, 3)
        answers.append((engine.move, engine.score, engine.depth, engine.nodes))
    assert answers[0][2] == 3 and len(set(answers)) == 1, answers
    # BREAK before the first ply ends: the previous search's score must not stay.
    engine.keys = (0x7F, 0xFE)
    engine.execute(snapshot(chess.Board(fen)))
    engine.keys = ()
    assert engine.status == 3 and not engine.depth and engine.score == NO_SCORE, engine.score
    for fen in DOUBLED:
        scores = []
        for board in (chess.Board(fen), chess.Board(fen).mirror()):
            engine.reset()
            engine.execute(snapshot(board), depth=1)
            scores.append(engine.score)
        assert abs(scores[0] - scores[1]) <= 1, (fen, scores)
    # LEVEL 3 and 4: noise must not revive a move the search has refuted.
    for fen, wins in HANGING.items():
        for noise, depth in ((6, 2), (5, 3)):
            for start in range(0, 65536, 8192):
                engine.reset()
                address, data = engine.spans[0]
                assert address == 0x2000
                engine.spans[0] = address, data[:0x74] + bytes((noise,)) + data[0x75:]
                engine.execute(snapshot(chess.Board(fen)), 2_000_000_000, depth, start)
                assert engine.move in wins, (fen, noise, start, engine.move)
    engine.reset()
    for status, move in enumerate(("g6g7", "g6f7"), 1):
        board = chess.Board(vectors.MATE_IN_ONE)
        board.push_uci(move)
        engine.choose(board, BUDGET)
        assert engine.status == status and not engine.move
    longest = 0
    for fen, _ in vectors.PERFT + [(vectors.MATE_IN_ONE, ())]:
        board = chess.Board(fen)
        engine.reset()
        move, ticks = engine.execute(snapshot(board), start=65532)
        assert engine.status == 3 and board.parse_uci(move) in board.legal_moves
        longest = max(longest, ticks)
    assert move == "g6g7"
    for reply, extended in (("b8c6", True), ("c7c6", False)):
        board = chess.Board()
        board.push_uci("e2e4")
        board.push_uci(reply)
        engine.reset()
        engine.execute(snapshot(board), 980 * FRAME, start=65532)
        assert board.parse_uci(engine.move) in board.legal_moves
        if skip_eval_parity:
            assert 212 <= engine.frames <= 968, engine.frames
            if extended:
                engine.reset()
                _, elapsed = engine.choose(board, 35_000_000)
                assert elapsed <= 35_000_000
        elif extended:
            assert 484 < engine.frames <= 968, engine.frames
            engine.reset()
            _, elapsed = engine.choose(board, 35_000_000)
            assert elapsed <= 35_000_000
        else:
            assert 212 <= engine.frames < 484, engine.frames
    print(f"[OK] reference replies, mate, stalemate, FRAMES wrap, max {longest} T")


def classic_dat_bytes(release):
    tap = (release / "SHATRANJ.tap").read_bytes()
    (block_len,) = struct.unpack_from("<H", tap, DAT_BASE - 3)
    assert tap[DAT_BASE - 1] == 0xFF and block_len >= 2
    return tap[DAT_BASE : DAT_BASE + block_len - 2]


def classic_net_bytes(release):
    tap = (release / "SHATRANJ.tap").read_bytes()
    out = bytearray()
    for i in range(NET_COUNT):
        at = NET_BASE + i * NET_STRIDE
        (block_len,) = struct.unpack_from("<H", tap, at - 3)
        assert tap[at - 1] == 0xFF and block_len == NET_SIZE + 2, (i, hex(at), block_len)
        out.extend(tap[at : at + NET_SIZE])
    return bytes(out)


class Classic:
    """divMMC banks 5..10 and 12..14 behind port 0xe3, and the esxDOS calls that load the net."""

    folder, overlay_base, sp, swapped = "", 0x6800, 0xFDF0, (0x9000, 0xB600)
    tap = None  # single SHATRANJ.tap, or None when the card lacks it
    net = None  # concatenated 6x32 KiB Classic nets for Z80Engine/assertions, or None
    net_copy = 11 * FRAME  # its 32 KiB reach the banks before the first answer, even one from the book
    net_error = None  # the call that fails: 0x9d F_READ or 0x9f F_SEEK, and which one

    def __init__(self, cpu, sym, release):
        self.cpu, self.mem, self.sym = cpu, cpu.memory, sym
        self.dat = classic_dat_bytes(release)
        think = parse_map(ROOT_BUILD / "think_classic_page.map")
        sym.update((name, think[name]) for name in (
            "driver", "driver_wait", "to_game", "think_regs", "slice", "computer_level_store",
            "computer_ring", "COMPUTER_RING_LEN"))
        self.think_head = (ROOT_BUILD / "think_classic_page.bin").read_bytes()[:16]
        self.book_valid = parse_map(ROOT_BUILD / "book_classic_page.map")["book_valid"]
        self.banks = {bank: bytearray(8192) for bank in (5, 6, 7, 8, 9, 10, 12, 13, 14)}
        for bank in (12, 13, 14):  # cached overlays, as after a 48K boot
            self.banks[bank][0x1DE0:0x1DE2] = bytes((0x80 | bank, ord("Z")))
        self.bank = 0
        self.automap = False
        self.select_rom()
        self.mem[0x1FFA] = 0xC9
        cpu.set_output_callback(self.out)
        cpu.set_memory_block(0xFE00, bytes([0xFD]) * 257)
        self.mem[0xFDFD] = 0xC3
        struct.pack_into("<H", self.mem, 0xFDFE, sym["frame_clock_isr"])
        self.mode = bytes.fromhex("3efe ed47 ed5e")
        # RST 8 skips the call number after it; the handler stands for esxDOS.
        cpu.set_memory_block(0x08, bytes.fromhex("e3 23 e3"))
        self.traps = {0x0B: self.esxdos}
        self.offset = None  # of SHATRANJ.TAP, while open
        self.calls = []

    def esxdos(self):
        cpu, mem = self.cpu, self.mem
        (after,) = struct.unpack_from("<H", mem, cpu.sp - 2)
        call = mem[after - 1]
        self.calls.append(call)
        assert not self.bank, "esxDOS called with CONMEM set"
        failed = self.net_error == (call, self.calls.count(call))
        if call == 0x9A:
            assert bytes(mem[cpu.ix : cpu.ix + 13]) == b"SHATRANJ.TAP\0" and cpu.a == ord("*") and cpu.b == 1
            assert self.offset is None, "SHATRANJ.TAP opened twice"
            failed = failed or self.tap is None
            if not failed:
                self.offset, cpu.a = 0, 7
        else:
            assert self.offset is not None and cpu.a == 7, (hex(call), cpu.a)
            if call == 0x9B:
                self.offset = None
            elif call == 0x9F:
                assert cpu.l == 0, "F_SEEK from the start"
                if not failed:
                    self.offset = cpu.bc << 16 | cpu.de
            else:
                assert call == 0x9D, hex(call)
                assert 0xEB00 <= cpu.ix and cpu.ix + cpu.bc <= 0xFB00, "only the engine's table is free"
                data = b"" if failed else self.tap[self.offset : self.offset + cpu.bc]
                mem[cpu.ix : cpu.ix + len(data)] = data
                self.offset += len(data)
                cpu.bc = len(data)
        cpu.hl = cpu.de = cpu.ix = cpu.iy = 0xDEAD  # esxDOS keeps none of them
        cpu.f = cpu.f & 254 | failed

    def engine_mapped(self):
        return self.bank == 14

    def think_mapped(self):
        return bytes(self.mem[CLASSIC_THINK_AT : CLASSIC_THINK_AT + len(self.think_head)]) == self.think_head

    def select_rom(self):
        self.mem[0x66] = 0xC9 if self.bank or self.automap else 0xF5  # RET or PUSH AF

    def out(self, port, value):
        assert port & 255 == 0xE3 and value in (
            0, 0x85, 0x86, 0x87, 0x88, 0x89, 0x8A, 0x8C, 0x8D, 0x8E
        ), (port, value)
        if self.bank:
            self.banks[self.bank][:] = self.mem[0x2000:0x4000]
        self.bank = value & 63
        self.select_rom()
        self.mem[0x2000:0x4000] = self.banks.get(self.bank, bytes(8192))

    def idle(self):
        assert not self.bank and not self.automap
        if self.banks[14][3:6] == b"CE\x02":  # esxDOS reads this in its NMI
            assert all(self.banks[bank][0x1DF9] == bank for bank in (12, 13, 14))
            # Their overlay cache signatures are gone: a hit would run the engine.
            assert all(self.banks[bank][0x1DE0] == 0 for bank in (12, 13, 14))

    def disable_book(self):
        self.banks[13][self.book_valid - 0x2000] = 0


class Spectranext:
    """20-page cartridge SRAM pool ($C4..$D7), real ROM SETPAGEA/B, RESERVEPAGE/FREEPAGE, and slot-0 XFS."""

    folder, overlay_base, sp, swapped = "spectranext", 0x2000, 0xFFFE, (0x9000, 0xB000)
    net = None  # 6x32 KiB SHATRANJ.NET bytes, or None when absent on slot 0
    net_copy = 12 * FRAME  # 8 x 4 KiB LDIR (~10 frames) + XFS overhead
    extra_free_pages = 3  # free dynamic SRAM pages beyond 17 OVL pages ($D5..$D7)
    ovl_override = None  # override 0:SHATRANJ.OVL bytes (or False for missing)
    xfs_fault = None  # optional (op, filename, nth) or callable(op, name, count) -> bool

    def __init__(self, cpu, sym, release, *, extra_free_pages=None, slot0_files=None,
                 launch_slot=0, remote_files=None):
        self.cpu, self.mem, self.sym = cpu, cpu.memory, sym
        self.dat = (release / "Spectranext/SHATRANJ.DAT").read_bytes()
        think = parse_map(ROOT_BUILD / "spectranext/think_spxn_page.map")
        sym.update((name, think[name]) for name in (
            "slice", "computer_level_store", "computer_ring", "COMPUTER_RING_LEN",
            "spxn_cur_l9", "spxn_net_pages", "spxn_win_a", "spxn_win_b",
            "spxn_eng_p0", "spxn_eng_p1",
        ))
        self.book_valid = think["book_valid"]
        atlas = (release / "Spectranext/SHATRANJ.OVL").read_bytes()
        self.ovl = atlas
        assert atlas[:5] == b"NZOA\x02"
        page_count = atlas[8]
        all_sizes = struct.unpack_from(f"<{page_count}H", atlas, PAGE_LEN_OFFSET)
        assert all_sizes[:COMPUTER_PAGES] == (0,) * COMPUTER_PAGES, all_sizes[:COMPUTER_PAGES]
        assert all(1 <= size <= PAGE_SIZE for size in all_sizes[COMPUTER_PAGES:])
        assert len(atlas) == HEADER_LEN + sum(all_sizes)
        assert self.dat[0x7DFC:0x7E00] == atlas[FINGERPRINT_OFFSET:HEADER_LEN]
        assert len(self.dat) == 0x7E00 + COMPUTER_PAGES * PAGE_SIZE
        self.atlas = [
            self.dat[0x7E00 + i * PAGE_SIZE : 0x7E00 + (i + 1) * PAGE_SIZE]
            for i in range(COMPUTER_PAGES)
        ]
        at, raw_pages = HEADER_LEN, list(self.atlas)
        for size in all_sizes[COMPUTER_PAGES:]:
            raw_pages.append(atlas[at : at + size])
            at += size
        self.raw_pages = raw_pages
        self.page_count = page_count
        self.base_page = 0xC4
        self.eng_p0 = self.base_page
        self.eng_p1 = self.base_page + 1
        self.think_page = self.base_page + 4
        self.cache_page = self.base_page + 9
        self.cx12_ovl_pages = tuple(self.base_page + p for p in range(5, 11))
        self.pages = {
            self.base_page + i: bytearray(p.ljust(PAGE_SIZE, b"\0"))
            for i, p in enumerate(raw_pages)
        }
        # Page 0 is read-only ROM page 0 (transiently selected by PUSHPAGEA with A=0).
        self.rom_page0 = bytes((i * 19 + 3) & 255 for i in range(PAGE_SIZE))
        self.pages[0] = bytearray(self.rom_page0)
        n_dyn = self.extra_free_pages if extra_free_pages is None else extra_free_pages
        self.free_dyn_pool = [self.base_page + page_count + i for i in range(n_dyn)]
        self.reserved_dyn = []
        self.windows = {"a": 1, "b": 2}
        for page, factor in ((1, 7), (2, 13)):
            self.pages[page] = bytearray(
                (i * factor + 1) & 255 for i in range(PAGE_SIZE)
            )
            self.mem[page * 0x1000 : (page + 1) * 0x1000] = self.pages[page]
        cpu.set_memory_block(
            0x6E00,
            (ROOT_BUILD / "spectranext/SHATRANJ_spxn_overlay_backend.bin").read_bytes(),
        )
        # The boot has STUDY copy the bridge (and optional cold-boot probe) into RAM.
        study = parse_map(ROOT_BUILD / "spectranext/ovl/STUDY/SHATRANJ_STUDY.map")
        study_ovl = (ROOT_BUILD / "spectranext/SHATRANJ_STUDY.OVL").read_bytes()
        bridge = study_ovl[
            study["computer_image"] - 0x2000 : study["computer_image_end"] - 0x2000
        ]
        assert study["computer_load"] == sym["computer_stage"]
        assert study["computer_unload"] == sym["computer_stage"] + 3
        cpu.set_memory_block(sym["computer_stage"], bridge)
        if "computer_probe_image" in study:
            probe_img = study_ovl[
                study["computer_probe_image"] - 0x2000 : study["computer_probe_image_end"] - 0x2000
            ]
            cpu.set_memory_block(study["computer_probe_stage"], probe_img)
        table = sym["_spxn_overlay_page_table"]
        self.mem[table : table + page_count] = bytes(
            range(self.base_page, self.base_page + page_count)
        )
        self.relac_slot = sym["spxn_relac_page_slot"] - table
        self.relac_page = self.base_page + self.relac_slot
        self.relac_prefix = raw_pages[self.relac_slot]
        self.rom = False
        # Real ROM SETPAGEA/B stubs (93 T each) driving ports 0x003B / 0x013B + sysvars 0x3F06/0x3F07.
        cpu.set_memory_block(0x3E33, SPXN_ROM_SETPAGEA_VEC)
        cpu.set_memory_block(0x3E36, SPXN_ROM_SETPAGEB_VEC)
        cpu.set_memory_block(0x0F5A, SPXN_ROM_SETPAGEA_BODY)
        cpu.set_memory_block(0x0F65, SPXN_ROM_SETPAGEB_BODY)
        cpu.set_output_callback(self.out)
        # IM1 uses a minimal FRAMES ISR.
        cpu.set_memory_block(0x38, bytes.fromhex("e5 2a785c 23 22785c e1 fb ed4d"))
        self.mode = bytes.fromhex("3e3f ed47 ed56")
        # Slot-0 XFS state (4 concurrent ROM handle limit) + launch slot ($3F6F).
        self.mount = launch_slot
        self.mem[0x3F6F] = launch_slot
        self.remote_files = dict(remote_files or {})
        self.files = {}
        if slot0_files is not None:
            for k, v in slot0_files.items():
                if v is not None:
                    self.files[k] = v
        else:
            if self.ovl_override is False:
                pass
            elif self.ovl_override is not None:
                self.files["SHATRANJ.OVL"] = self.ovl_override
            else:
                self.files["SHATRANJ.OVL"] = self.ovl
            if self.net is not None:
                self.files["SHATRANJ.NET"] = self.net
        self.handles = {}
        self.xfs_log = []
        self.xfs_counts = {}
        self.xfs_fault = type(self).xfs_fault
        self.traps = {
            0x3FF9: self.pagein,
            0x007C: self.pageout,
            0x3E81: lambda: self.push("a"),
            0x3E84: lambda: self.pop("a"),
            0x3E87: lambda: self.push("b"),
            0x3E8A: lambda: self.pop("b"),
            0x3E9F: self.reserve_page,
            0x3EA2: self.free_page,
            sym["_spxn_rom_hlcall"]: self.rom_call,
            sym["_spxn_rom_ixcall"]: self.rom_call,
        }

    def net_pages_set(self):
        return set(self.reserved_dyn) | {
            self.base_page + p for p in (5, 6, 7, 8, 10)
        }

    def engine_mapped(self):
        return self.rom and self.windows["a"] != 1 and self.windows["b"] != 2

    def think_mapped(self):
        return self.rom and self.windows["a"] == self.think_page

    def out(self, port, value):
        if port == 0x003B:
            self.show("a", value, allow_ei=True)
        elif port == 0x013B:
            self.show("b", value, allow_ei=True)
        elif (port & 0xFF) == 0xFE:
            return
        else:
            raise AssertionError(f"Unexpected Spectranext OUT port={port:#06x} val={value:#04x}")

    def pagein(self):
        # Hardware M1 trap at $3FF9 executes a 1-byte RET ($C9), preserving all registers.
        assert not self.rom and not self.cpu.iff1
        self.rom = True

    def pageout(self):
        assert self.rom and not self.cpu.iff1 and self.windows == {"a": 1, "b": 2}
        self.rom = False

    def reserve_page(self):
        assert self.rom and not self.cpu.iff1
        assert self.cpu.a != 0, "RESERVEPAGE requires non-zero owner tag in A"
        self.cpu.hl = self.cpu.de = self.cpu.bc = 0xDEAD
        if not self.free_dyn_pool:
            self.cpu.a = 0xFD
            self.cpu.f |= 1
            return
        page = self.free_dyn_pool.pop(0)
        self.reserved_dyn.append(page)
        self.pages[page] = bytearray(b"\x5a" * PAGE_SIZE)
        self.cpu.a = page
        self.cpu.f &= 254

    def free_page(self):
        assert self.rom and not self.cpu.iff1
        page = self.cpu.a
        assert page in self.reserved_dyn, (hex(page), [hex(p) for p in self.reserved_dyn])
        assert self.windows["a"] != page and self.windows["b"] != page, (hex(page), self.windows)
        self.reserved_dyn.remove(page)
        del self.pages[page]
        self.free_dyn_pool.append(page)
        self.free_dyn_pool.sort()
        self.cpu.hl = self.cpu.de = self.cpu.bc = 0xDEAD
        self.cpu.f &= 254

    def _xfs_should_fail(self, op, name):
        key = (op, name)
        cnt = self.xfs_counts.get(key, 0) + 1
        self.xfs_counts[key] = cnt
        flt = self.xfs_fault
        if flt is None:
            return False
        if callable(flt):
            return bool(flt(op, name, cnt))
        return flt == (op, name, cnt)

    def rom_call(self):
        assert not self.rom, f"ROM XFS call {self.cpu.hl:#06x} while cartridge already paged in"
        cpu, mem = self.cpu, self.mem
        regs = self.sym["_spxn_regs"]
        vec = cpu.hl
        a = mem[regs]
        bc, de, hl = struct.unpack_from("<HHH", mem, regs + 1)

        def finish(carry, ra=a, rbc=bc, rde=de, rhl=hl):
            struct.pack_into("<BHHH", mem, regs, ra & 0xFF, rbc & 0xFFFF, rde & 0xFFFF, rhl & 0xFFFF)
            if carry:
                mem[self.sym["_spxn_rom_last_error"]] = ra & 0xFF
            cpu.a = ra & 0xFF
            cpu.f = (cpu.f & 0xFE) | (1 if carry else 0)
            cpu.hl = 1 if carry else 0

        if vec == 0x3EE7:  # ROM_SETMOUNTPOINT
            self.mount = a
            mem[0x3F6F] = a
            finish(False)
        elif vec == 0x3EB1:  # ROM_OPEN
            end = hl
            while end < hl + 64 and mem[end] != 0:
                end += 1
            name = bytes(mem[hl:end]).decode("ascii", errors="replace")
            assert self.mount == 0, (self.mount, name)
            if self._xfs_should_fail("OPEN", name) or name not in self.files or len(self.handles) >= 4:
                self.xfs_log.append(("OPEN_ERR", name, None))
                finish(True, ra=0x05)
            else:
                fd = next(i for i in range(4) if i not in self.handles)
                self.handles[fd] = {"name": name, "data": self.files[name], "pos": 0}
                self.xfs_log.append(("OPEN", name, fd))
                finish(False, ra=fd)
        elif vec == 0x3EC9:  # ROM_READ
            fd, dst, cnt = a, de, bc
            assert fd in self.handles, (fd, self.handles)
            h = self.handles[fd]
            name = h["name"]
            if self._xfs_should_fail("READ", name):
                self.xfs_log.append(("READ_ERR", name, cnt))
                finish(True, ra=0x05)
            else:
                chunk = h["data"][h["pos"] : h["pos"] + cnt]
                mem[dst : dst + len(chunk)] = chunk
                h["pos"] += len(chunk)
                self.xfs_log.append(("READ", name, len(chunk)))
                finish(False, rbc=len(chunk))
        elif vec == 0x3ECF:  # ROM_LSEEK
            fd = a
            whence = bc & 0xFF
            offset = struct.unpack("<i", struct.pack("<HH", hl, de))[0]
            assert fd in self.handles, (fd, self.handles)
            h = self.handles[fd]
            name = h["name"]
            if whence == 0:
                new_pos = offset
            elif whence == 1:
                new_pos = h["pos"] + offset
            elif whence == 2:
                new_pos = len(h["data"]) + offset
            else:
                raise AssertionError(f"Unsupported LSEEK whence={whence}")
            if self._xfs_should_fail("LSEEK", name) or new_pos < 0:
                self.xfs_log.append(("LSEEK_ERR", name, (whence, offset)))
                finish(True, ra=0x05)
            else:
                h["pos"] = new_pos
                self.xfs_log.append(("LSEEK", name, new_pos))
                finish(False, rde=(new_pos >> 16) & 0xFFFF, rhl=new_pos & 0xFFFF)
        elif vec == 0x3ED2:  # ROM_VCLOSE
            fd = a
            assert fd in self.handles, (fd, self.handles)
            name = self.handles.pop(fd)["name"]
            self.xfs_log.append(("CLOSE", name, fd))
            finish(False)
        elif vec == 0x3EF0:  # ROM_SPECTRANEXT
            if a == 6:  # CONTROLLER_ENGINE ("cp")
                def cstr(ptr):
                    end = ptr
                    while end < ptr + 64 and mem[end] != 0:
                        end += 1
                    return bytes(mem[ptr:end]).decode("ascii", errors="replace")
                op, src, dst = cstr(bc), cstr(hl), cstr(de)
                if op == "cp":
                    pool = self.remote_files.get(self.mount, {}) if self.mount != 0 else self.files
                    if self._xfs_should_fail("CP", src) or src not in pool:
                        self.xfs_log.append(("CP_ERR", (self.mount, src, dst), None))
                        finish(True, ra=0x03)
                    else:
                        self.files[dst] = pool[src]
                        self.xfs_log.append(("CP", (self.mount, src, dst), len(pool[src])))
                        finish(False)
                else:
                    finish(True, ra=0xFF)
            else:
                finish(False)
        else:
            raise AssertionError(f"Unhandled Spectranext ROM vector {vec:#06x}")

    def show(self, window, page, *, allow_ei=False):
        assert self.rom and page in self.pages, (self.rom, window, hex(page))
        if not allow_ei:
            assert not self.cpu.iff1, (window, hex(page), hex(self.cpu.pc))
        elif self.cpu.iff1:
            im = self.cpu._Z80State__int_mode[0]
            assert im == 2 and self.cpu.i == SPXN_VECTORS, (
                f"EI active during SETPAGE{window.upper()} without IM2 (IM={im} I={self.cpu.i:#04x})"
            )
        if window == "a" and page == self.relac_page:
            assert self.cpu.pc == 0x0F63, hex(self.cpu.pc)
            (ret,) = struct.unpack_from("<H", self.mem, self.cpu.sp + 2)
            if self.sym["spxn_set_engine_a"] <= ret < self.sym["spxn_enter_think"]:
                assert self.windows["a"] == self.think_page, hex(self.windows["a"])
            else:
                assert SPXN_WORKSPACE <= self.cpu.sp < 0xFB00, hex(self.cpu.sp)
                assert 0x9000 <= ret < 0xB000, hex(ret)
        base = 0x1000 if window == "a" else 0x2000
        old = self.windows[window]
        if old == 0:
            assert bytes(self.mem[base : base + PAGE_SIZE]) == self.rom_page0, "ROM page 0 modified"
        else:
            self.pages[old][:] = self.mem[base : base + PAGE_SIZE]
        self.mem[base : base + PAGE_SIZE] = self.pages[page]
        self.windows[window] = page

    def push(self, window):
        self.cpu.sp -= 2
        saved = (0x1000 if window == "a" else 0x2000) | self.windows[window]
        struct.pack_into("<H", self.mem, self.cpu.sp, saved)
        self.show(window, self.cpu.a)

    def pop(self, window):
        (saved,) = struct.unpack_from("<H", self.mem, self.cpu.sp)
        assert saved & 0xFF00 == (0x1000 if window == "a" else 0x2000)
        self.cpu.sp += 2
        self.show(window, saved & 255)

    def idle(self):
        assert not self.rom and self.windows == {"a": 1, "b": 2}

    def left(self):
        assert not self.reserved_dyn, f"leaked RESERVEPAGE pages: {[hex(p) for p in self.reserved_dyn]}"
        assert not self.handles, f"leaked XFS handles: {self.handles}"
        for page, raw in enumerate(self.raw_pages):
            pid = self.base_page + page
            if page < COMPUTER_PAGES:
                assert bytes(self.pages[pid]) == raw, f"overlay page {page}"
            else:
                assert bytes(self.pages[pid][: len(raw)]) == raw, f"overlay page {page}"
                if page not in range(5, 11) and page != self.relac_slot:
                    assert bytes(self.pages[pid]) == raw.ljust(PAGE_SIZE, b"\0"), (
                        f"untouched overlay page {page} modified"
                    )

    def disable_book(self):
        self.mem[self.book_valid] = 0


class Next:
    """MMU registers 0x50..0x57, the CPU speed, NEX banks 44..63 & 96..110
    (engine + KPK bitbase + CX+2.0 3xH128 NNUE) and the pages of CX+2.0's table."""

    folder, overlay_base, swapped = "nex", 0x6000, (0x6000, 0xC000)
    refresh = 0  # bit 2 of register 5: 60 Hz
    ram_2mb = True

    def __init__(self, cpu, sym, release):
        self.cpu, self.mem, self.sym = cpu, cpu.memory, sym
        nex = (release / "Next/SHATRANJ.nex").read_bytes()
        assert nex[:4] == b"Next" and nex[8] == 1 and nex[18 + COMPUTER_BANK] == 1
        assert nex[18 + COMPUTER_KPK_BANK] == 1 and nex[18 + COMPUTER_KPK_BANK + 1] == 1
        nn_pages, nn_meta, (self.p104_spots, self.p105_spots) = default_nn32()
        nn_banks = sorted({p // 2 for p in nn_pages})
        assert all(nex[18 + b] == 1 for b in nn_banks) and not (set(nn_banks) & TT_BANKS)
        assert all(nex[18 + b] == 0 for b in TT_BANKS)
        (self.sp,) = struct.unpack_from("<H", nex, 12)
        self.image = nex_bank_slice(nex, COMPUTER_BANK, 2)
        self.kpk = nex_bank_slice(nex, COMPUTER_KPK_BANK, 2)[: 3 * 8192]
        self.nn_pages = nex_nn32_pages(nex, nn_pages)
        assert self.nn_pages == nn_pages
        self.nn_ro_pages = set(nn_meta["ro_pages"])
        page_ids = [0, 1, 4, 5, 14, *range(24, 33), 0x26, *range(88, 95), *sorted(self.nn_pages), 0xFF]
        if self.ram_2mb:
            page_ids.extend(range(128, 192))
        self.pages = {page: bytearray([page & 255]) * 8192 for page in page_ids}
        self.pages[0][:] = self.mem[0xC000:0xE000]
        self.pages[1][:] = self.mem[0xE000:0x10000]
        for i in range(4):
            self.pages[88 + i][:] = self.image[8192 * i :][:8192]
        for i in range(3):
            self.pages[92 + i][:] = self.kpk[8192 * i :][:8192]
        for p, blob in self.nn_pages.items():
            self.pages[p][:] = blob
        self.registers = {
            0x05: self.refresh, 0x07: 0, 0x50: 0xFF, 0x51: 32,
            0x53: 0x26, 0x54: 4, 0x55: 5, 0x56: 0, 0x57: 1,
        }
        self.resting = dict(self.registers)
        self.select = 0
        cpu.set_output_callback(self.out)
        cpu.set_memory_block(0x38, bytes.fromhex("e5 2a785c 23 22785c e1 fb ed4d"))
        self.rom = bytes(self.mem[:0x2000])
        self.mode = bytes.fromhex("3e3f ed47 ed56")
        # Screen stubs return at once: ex (sp),hl / pop hl / ret.
        cpu.set_memory_block(sym["next_ext_call"], b"\xe3\xe1\xc9")
        # The emulated Z80 lacks NEXTREG/Z80N: trap them cleanly across banks 88..91, P14, P104, and P105.
        think = parse_map(ROOT_BUILD / "nex/think_page.map")
        sym.update((name, think[name]) for name in (
            "driver", "slice", "computer_level_store", "computer_ring", "COMPUTER_RING_LEN"))
        self.book_valid = think["book_valid"]
        self.p90_nextregs = {
            base + i
            for base, code in (
                (sym["computer_gate"], bytes(self.mem[sym["computer_gate"] :][:14])),
                (0x8000, self.image[THINK_AT:][: think["think_next_end"] - 0x8000]),
                (0x2000, self.image[:8192]),
                (0x7000, self.image[8192 + 0x1000 : 8192 + 0x1800]),
                (0x9000, self.image[THINK_AT + 0x1000 : THINK_AT + 0x1000 + NEXT_HIGH]),
            )
            for i in range(len(code) - 2)
            if code[i] == 0xED
            and code[i + 1] in (0x91, 0x92)
            and code[i + 2] in self.registers
        }
        p14 = self.image[:8192]
        self.p14_ed33_spots = {
            addr
            for lo, hi in ((0x212D, 0x232F), (0x2B1E, 0x2B7F), (0x3140, 0x3211))
            for addr in range(lo, hi - 1)
            if p14[addr - 0x2000] == 0xED and p14[addr - 0x2000 + 1] == 0x33
        }
        self.nextregs = self.p90_nextregs | self.p14_ed33_spots | set(self.p104_spots) | set(self.p105_spots)
        self.traps = {}

    def engine_mapped(self):
        return self.registers[0x54] in (90, 104, 105)

    def think_mapped(self):
        return self.engine_mapped()

    def out(self, port, value):
        if port == 0x243B:
            self.select = value
        else:
            assert port == 0x253B, hex(port)
            self.write(self.select, value)

    def write(self, register, value):
        if register != 0x07:
            base = (register - 0x50) * 8192
            old = self.registers[register]
            if 92 <= old < 95:
                assert bytes(self.mem[base : base + 8192]) == self.kpk[(old - 92) * 8192 : (old - 91) * 8192], (
                    f"KPK page {old} modified"
                )
            elif old in self.nn_ro_pages:
                assert bytes(self.mem[base : base + 8192]) == self.nn_pages[old], (
                    f"NNUE RO page {old} modified"
                )
            elif old in self.pages:
                self.pages[old][:] = self.mem[base : base + 8192]
            if value in self.pages:
                self.mem[base : base + 8192] = self.pages[value]
            else:
                assert not self.ram_2mb and value >= 112, f"unexpected Next page {value}"
                self.mem[base : base + 8192] = b"\xff" * 8192
        self.registers[register] = value

    def nextreg(self):
        pc = self.cpu.pc
        if pc in self.p14_ed33_spots and self.registers[0x51] == 14:
            self.cpu.bc = (self.cpu.bc + self.cpu.a) & 0xFFFF
            self.cpu.pc = (pc + 2) & 0xFFFF
            return True
        mmu4 = self.registers[0x54]
        spots = self.p104_spots if mmu4 == 104 else (self.p105_spots if mmu4 == 105 else None)
        if spots is not None and pc in spots:
            op = spots[pc]
            if op == 0x30:
                self.cpu.de = ((self.cpu.de >> 8) * (self.cpu.de & 255)) & 0xFFFF
                self.cpu.pc = (pc + 2) & 0xFFFF
            elif op == 0x31:
                self.cpu.hl = (self.cpu.hl + self.cpu.a) & 0xFFFF
                self.cpu.pc = (pc + 2) & 0xFFFF
            elif op == 0x32:
                self.cpu.de = (self.cpu.de + self.cpu.a) & 0xFFFF
                self.cpu.pc = (pc + 2) & 0xFFFF
            elif op == 0x33:
                self.cpu.bc = (self.cpu.bc + self.cpu.a) & 0xFFFF
                self.cpu.pc = (pc + 2) & 0xFFFF
            elif op in (0x91, 0x92):
                immediate = op == 0x91
                self.write(self.mem[pc + 2], self.mem[pc + 3] if immediate else self.cpu.a)
                self.cpu.pc = (pc + (4 if immediate else 3)) & 0xFFFF
            else:
                raise AssertionError(hex(op))
            return True
        if pc in self.p90_nextregs and (mmu4 == 90 or pc < 0x8000 or pc >= 0xA000):
            if self.mem[pc] == 0xED and self.mem[pc + 1] in (0x91, 0x92) and self.mem[pc + 2] in self.registers:
                immediate = self.mem[pc + 1] == 0x91
                self.write(self.mem[pc + 2], self.mem[pc + 3] if immediate else self.cpu.a)
                self.cpu.pc = (pc + (4 if immediate else 3)) & 0xFFFF
                return True
        return False

    def idle(self):
        assert self.registers == self.resting
        assert bytes(self.mem[:0x2000]) == self.rom, "CX5's table over the ROM"
        for i in range(3):
            assert bytes(self.pages[92 + i]) == self.kpk[8192 * i : 8192 * (i + 1)], (
                f"KPK page {92 + i} modified"
            )
        for p in self.nn_ro_pages:
            assert bytes(self.pages[p]) == self.nn_pages[p], (
                f"NNUE RO page {p} modified"
            )

    def disable_book(self):
        self.pages[90][self.book_valid - 0x8000] = 0


def nex_bank_slice(nex, start_bank, count):
    order = [b for b in NEX_BANK_ORDER if nex[18 + b]]
    pos = order.index(start_bank)
    assert order[pos : pos + count] == list(range(start_bank, start_bank + count)), order
    start = 512 + pos * 16384
    return nex[start : start + count * 16384]


def nex_nn32_pages(nex, ref_pages):
    order = [b for b in NEX_BANK_ORDER if nex[18 + b]]
    bank_pos = {b: i for i, b in enumerate(order)}
    out = {}
    for p in sorted(ref_pages):
        b = p // 2
        assert b in bank_pos, f"NEX missing NNUE bank {b} for page {p}"
        off = 512 + bank_pos[b] * 16384 + (p & 1) * 8192
        out[p] = nex[off : off + 8192]
    return out


def play(target, release, black, ending=False, interrupt=False, think=None, script=None,
         restart=False, level=None, no_book=False, start_frames=65532, book_think=False,
         edge=None, nmi=None, load_cpu=False):
    """Keep the real turn, board, verdict and stopwatch paths. Stub display and I/O.

    think: the reference engine (or True for timed LEVEL >= 5); the human (Black)
    turns THINK on, plays the move it guessed, then another one. script: those
    two moves without THINK, each after 40 idle frames. restart: RESET while
    THINK is searching its reply, instead of playing on. edge: THINK's searches
    end that many T before the interrupt. nmi: press the divMMC button on Classic
    during that phase; esxDOS must open its menu once. All return the moves,
    the engine's history of repeated positions and the idle frames' timing."""
    build = ROOT_BUILD / target.folder
    sym = parse_map(build / "SHATRANJ.map")
    cpu = z80.Z80Machine()
    mem = cpu.memory
    cpu.set_memory_block(sym["__CODE_head"], (build / "SHATRANJ_CODE.bin").read_bytes())
    paging = target(cpu, sym, release)
    if target is Spectranext:
        spxn_guard_writes(cpu, paging, sym["_app_workspace"])
    else:
        guard_writes(cpu, target.__name__, paging.engine_mapped, sym["_app_workspace"])
    cpu.sp, cpu.iy, cpu.pc = paging.sp, 0x5C3A, 0x4000
    mem[sym["_spectrum_overlay_loaded_id"]] = 0xFF
    session, timer = sym["_netchesszx_session_state"], sym["_spectrum_time_state"]
    stats = sym["_spectrum_game_stats"]
    setup_sp = 0
    # GAME, LEVEL (5 rolls through 9 to 0), COLOR, RIGHT, START
    setup_keys = [(0, SPACE), (5, SPACE), (10, RIGHT), (10, SPACE)]
    if level is None:
        level = 0 if ending else 4 if think or script else 5
    budget = 484 if level < 5 else (
        CLASSIC_FRAMES if target is Classic
        else SPXN_FALLBACK_FRAMES if target is Spectranext
        else TIMED_FRAMES
    )[level - 5]
    if target is Next and Next.refresh:
        budget += budget // 5
    max_budget = (
        max(budget, *(row[level - 5] for row in CLASSIC_PHASE_FRAMES))
        if target is Classic and level >= 5
        else max(budget, *(row[level - 5] for row in SPXN_PHASE_FRAMES))
        if target is Spectranext and level >= 5
        else budget
    )
    setup_keys[1:1] = [(13, SPACE)] * ((level - 5) % 10)
    if not think:
        setup_keys[1:1] = [(1, SPACE)]  # THINK is ON by default; turn it OFF, LEVEL keeps it
    expected = {LEAVE_CONFIRM}
    if interrupt:
        keys = [0, *RESIGN, UP, NO]
        expected = {RESTART_OFFER}
    elif ending and black:  # mated: take the offer and leave the next game
        keys = [0, UP, YES, 0, *LEAVE]
        expected |= {RESTART_OFFER}
    elif ending:
        keys = [SPACE, UP, SPACE, CANCEL]
        expected = set()
    elif book_think:
        keys = ["WAIT", "BOOK_REPLY", "WAIT", *RESET, "WAIT", CANCEL, *LEAVE_FROM_GAME]
    elif restart:
        keys = ["WAIT", *RESET, "WAIT", CANCEL, *LEAVE_FROM_GAME]
    elif load_cpu:
        keys = [
            *typed("e2e4"),
            "WAIT",
            "POKE_CALM",
            *LOAD_CPU,
            ord("s"),
            "CHECK_NO_PROMPT",
            ENTER,
            "LEGAL_REPLY",
            "WAIT",
            CANCEL,
            *LEAVE,
        ]
        expected = {LOAD_OK, LEAVE_CONFIRM}
    elif think:
        keys = ["WAIT", "GUESS", "WAIT", "OTHER", "WAIT", CANCEL, *LEAVE]
    elif script:
        keys = ["WAIT", *typed(script[0]), "WAIT", *typed(script[1]), "WAIT", CANCEL, *LEAVE]
        expected = set()
    elif black:
        keys = [0, "LATE", *typed("e7e5"), 0, 0, CANCEL, "OFFER", YES, UP, NO]
        expected = {DRAW_OFFERED, RESTART_OFFER}
    else:
        keys = [SPACE, UP, UP, SPACE, 0, 0, CANCEL]
        keys += [MENU, RIGHT, RIGHT, UP, ENTER, *b"plan", ENTER, YES]  # OFFER > NOTE
        keys += typed("hello") + typed("/takeback") + typed("/draw")
        keys += [YES, "OFFER", NO, *typed("/draw"), YES, UP, NO]
        expected = {NOTE_CONFIRM, NOTE_SAVED, NO_TAKEBACK, DRAW_REJECTED, DRAW_OFFERED, RESTART_OFFER}
    total = len(keys)
    board = chess.Board(vectors.MATE_IN_ONE if ending else vectors.START)
    searches, budgets, moves, events, notices, traps = [], [], [], [], [], {}
    started = saved = search_return = None
    break_held = interrupt
    traces, spinner = set(), set()
    restarted = False
    # Idle frames: how long after its interrupt each poll came (with THINK, only
    # those with the engine thinking ahead), polls more than a frame apart, and
    # the part of the frame the game kept before the engine went on.
    guess, ring, lags, late, last, waited, share = None, b"", [], 0, None, 0, []
    rings = []
    stops = []  # THINK's state at the end of each wait
    replying = 0  # consecutive idle frames with THINK searching its reply
    painted = False  # the 3D board had its turn since the last idle poll
    load_phase = None  # None -> "loaded" -> "searched"
    prepare_rows_before_load = 0
    expected_black = black
    poked_wood = False

    def read(port):
        if port == 0x253B:
            return paging.registers[paging.select]
        # Hold CAPS SHIFT + SPACE from the first engine node through the next scan.
        held = (
            break_held
            and started is not None
            and (target is not Spectranext or paging.engine_mapped())
            and port in (0xFEFE, 0x7FFE)
        )
        return 254 if held else 255

    cpu.set_input_callback(read)
    overlays = {
        idx: (name, (build / f"SHATRANJ_{name}.OVL").read_bytes())
        for idx, name in (
            (0, "RULES"),
            (1, "BOARD"),
            (8, "SETUP"),
            (9, "INPUT_EDIT"),
            (10, "SAVELOAD"),
            (11, "RESTORE"),
            (16, "TIME_CONFIG"),
        )
    }
    active = {name for name, _ in overlays.values()} | {"FILEUI", "PGN_TEXT", "RECOVERY"}
    assert not COMPUTER_IDLE.intersection(active)

    def word(address):
        return struct.unpack_from("<H", mem, address)[0]

    def put(address, value):
        struct.pack_into("<H", mem, address, value)

    def trap(address, name):
        traps[address] = name
        cpu.set_breakpoint(address)

    pressed = menu_delay = bank13_before = None
    reply_frames = 0

    def press_nmi():
        nonlocal pressed
        pressed = elapsed
        cpu.sp -= 2
        put(cpu.sp, cpu.pc)
        cpu.iff1 = False
        cpu.pc = 0x66

    if target is Classic:
        trap(0x66, "esxdos_nmi")
        trap(0x1FFA, "esxdos_unmap")
        for address in range(0x3D00, 0x3E00):  # a fetch here maps the divMMC even under CONMEM
            trap(address, "divmmc_entry")
        if nmi == "wait":  # a finished search, until the interrupt takes it back
            trap(sym["driver_wait"], "driver_wait")
        elif nmi == "switch":  # THINK's registers saved, its stack not yet left
            trap(sym["to_game"], "to_game")
        elif nmi == "idle":
            trap(sym["_spectrum_net_runtime_wait_frame_plain"], "idle")
        elif nmi == "relac":
            cx_sym = map_symbols(classic()[1])
            engine_bin = classic_dat_bytes(release)[12288 : 12288 + CLASSIC_SIZE]
            ldir_at = engine_bin.index(b"\xed\xb0", 8192 + cx_sym["ev_fetch_relac"] - 0x9000)
            trap(0x9000 + ldir_at - 8192, "relac_ldir")

    cpu.set_memory_block(
        cpu.pc, paging.mode + b"\xfb\xcd" + struct.pack("<H", sym["_main"])
    )
    for name in (
        "spectrum_gui_animate_board_pieces spectrum_gui_hide_board_pieces "
        "spectrum_gui_add_move spectrum_gui_add_chat spectrum_gui_clear_cursor_coords spectrum_gui_redraw_square "
        "spectrum_gui_notify spectrum_gui_notify_persistent "
        "spectrum_gui_set_turn_label spectrum_gui_prepare_move "
        "spectrum_gui_set_connected spectrum_gui_reset_moves spectrum_gui_present_tick "
        "spectrum_gui_time_changed spectrum_gui_mark_last_move spectrum_gui_set_input "
        "spectrum_audio_cue spectrum_audio_step spectrum_input_flush_until_release "
        "status_show_phase status_show_endpoint game_stats_refresh spectrum_help_close "
        "spectrum_gui_draw_board spectrum_gui_restore_side_panels "
        "spectrum_gui_redraw_board_squares spectrum_gui_redraw_board_view "
        "spectrum_gui_moves_header spectrum_board3d_suspend spectrum_next_sprites_hide_all "
        "spectrum_render_about_off spectrum_render_moves "
        "spectrum_gui_reset_logs status_show_connection_setup spectrum_next_3d_apply_setup_view "
        "netchesszx_setup_render_overlay netchesszx_setup_render_edit_line netchesszx_setup_time_ui "
        "netchesszx_setup_paint_attrs spectrum_input_suppress_until_release "
        "spectrum_uart_background_pump"
    ).split():
        if "_" + name in sym:
            mem[sym["_" + name]] = 0xC9
    if not load_cpu and "_spectrum_gui_prepare_move_row" in sym:
        mem[sym["_spectrum_gui_prepare_move_row"]] = 0xC9
    for name in (
        "spectrum_input_poll_event spectrum_overlay_exec spectrum_overlay_exec_cached "
        "spectrum_gui_mark_cursor spectrum_gui_apply_move notify_error "
        "send_move_wire spectrum_net_mqtt_send_routed spectrum_recovery_capture "
        "spectrum_recovery_retire spectrum_gui_notify_msg "
        "spectrum_net_runtime_wait_frame notify_local_move_rejected spectrum_setup_open "
        "netchesszx_config_load_overlay netchesszx_piece_set_load connection_preflight_run "
        "spectrum_net_apply_rtc_clock spectrum_net_sync_time "
        "retry_after_error spectrum_assets_load spectrum_setup_apply_initial_view "
        "spectrum_gui_restore_board_area"
    ).split():
        if "_" + name in sym:
            trap(sym["_" + name], name)
    if load_cpu:
        for name in (
            "spectrum_fileui_open_render spectrum_fileui_send_key "
            "spectrum_saveload_read spectrum_recovery_replay "
            "spectrum_gui_prepare_move_row"
        ).split():
            if "_" + name in sym:
                trap(sym["_" + name], name)
    trap(sym["_computer_search"], "_computer_search")
    if target is not Next:
        trap(sym["_computer_unload"], "_computer_unload")
    if think:
        trap(sym["slice"], "slice")
    if edge is not None:
        driver = sym["spxn_driver" if target is Spectranext else "driver"]
        trap(driver + 3, "ended")  # call 0x2000 is back
    if think or script:
        trap(sym["computer_level_store"], "noise_off")
        trap(sym["next3d_present"], "next3d_present")
    if target is not Next:
        trap(sym["ovl_dat_read"], "ovl_dat_read")
    for address, action in paging.traps.items():
        trap(address, action)
    for address in getattr(paging, "nextregs", ()):
        trap(address, "nextreg")
    cold = bytes(mem[paging.swapped[0] : paging.swapped[1]])
    elapsed, tick, resume = 0, FRAME, False
    put(0x5C78, start_frames)
    put(sym["_last_frame_count"], start_frames)
    peer = parse_map(build / "ovl/MENU_LOGIC/SHATRANJ_MENU_LOGIC.map")["_smh_peer_name"]
    append = parse_map(build / "ovl/SAVELOAD/SHATRANJ_SAVELOAD.map")["ja_append"]

    def place():
        pos = snapshot(board)
        mem[0x5F60:0x5FA0] = pos[:64]
        mem[0x5FA0:0x5FE0] = bytes({75: 6, 107: 250, 81: 5, 46: 0}[c] for c in pos[:64])
        mem[sym["_castle_rights"]] = 0
        put(sym["_cell_cursor"], 0x0502)  # f6

    while True:
        # A frame holds eight times the cycles at 28 MHz.
        speed = 1
        if target is Next and paging.registers[0x07] == 3:
            speed = 8
        before = cpu.frame_tick
        if resume:
            cpu.step_over_breakpoint()
            resume = False
        else:
            cpu.ticks_to_stop = max(1, min(FRAME, int((tick - elapsed) * speed)))
            cpu.run()
        elapsed += (cpu.frame_tick - before) % 100000 / speed
        assert elapsed < 120_000_000, (
            hex(cpu.pc),
            hex(cpu.sp),
            moves,
            keys,
            events[-8:],
        )
        if cpu.pc in traps:
            name = traps[cpu.pc]
            if name == "esxdos_unmap":
                assert paging.automap and not paging.bank and not cpu.iff1
                paging.automap = False
                paging.select_rom()
                resume = True
                continue
            assert name != "divmmc_entry", f"code at 0x{cpu.pc:04x} in bank {paging.bank} opens the NMI menu"
            if name == "esxdos_nmi":
                assert pressed is not None and menu_delay is None, "unsolicited NMI menu"
                if paging.bank or paging.automap:
                    assert elapsed == pressed, "software NMI with esxDOS still mapped"
                    # The fetch latches automap even under CONMEM. RET leaves IFF1 clear.
                    paging.automap = True
                else:  # Native NMI or CALL $0066 with automap and a RAM return address.
                    assert cpu.sp >= CLASSIC_WORK_END + 32 and word(cpu.sp) >= 0x4000, (
                        f"Classic NMI stack 0x{cpu.sp:04x} outside safe main RAM stack "
                        f"(>= 0x{CLASSIC_WORK_END + 32:04x})"
                    )
                    # Realistic 32-byte esxDOS NMI register push frame below SP.
                    mem[cpu.sp - 32 : cpu.sp] = bytes([0x5A]) * 32
                    menu_delay = round(elapsed - pressed)
                    for bank in range(5, 11):
                        start = 0x4000 + (bank - 5) * 8192
                        paging.banks[bank] = bytearray(mem[start : start + 8192])
                    cpu.set_memory_block(0x67, bytes.fromhex("f1 ed45"))  # menu restores AF, RETN
                resume = True
                continue
            if name == "relac_ldir":
                if not paging.think_mapped() or bytes(mem[cpu.pc : cpu.pc + 2]) != b"\xed\xb0":
                    resume = True
                    continue
                assert paging.bank == 13, paging.bank
                bank13_before = bytes(mem[0x2000:0x4000])
                cpu.clear_breakpoint(cpu.pc)
                del traps[cpu.pc]
                press_nmi()
                continue
            if name in ("driver_wait", "to_game", "idle"):
                if paging.think_mapped() and (
                    name == "driver_wait"
                    or name == "to_game" and cpu.sp == sym["think_regs"]
                    or name == "idle" and len(searches) == 1
                ):
                    cpu.clear_breakpoint(cpu.pc)
                    del traps[cpu.pc]
                    press_nmi()
                else:
                    resume = True
                continue
            if name in ("nextreg", "noise_off", "slice"):
                if name == "nextreg":
                    if (target is Next and not paging.engine_mapped()
                            and not (sym["computer_gate"] <= cpu.pc < sym["computer_gate"] + 14)):
                        resume = True  # firmware/overlay code at engine addresses
                        continue
                elif target is Next and not paging.think_mapped():
                    resume = True
                    continue
                elif name != "nextreg" and not paging.think_mapped():
                    resume = True
                    continue
            if name == "nextreg":
                if not paging.nextreg():
                    resume = True
                continue
            if name == "noise_off":
                cpu.bc &= 0xFF00  # LEVEL 4 without its noise, as the reference
                resume = True
                continue
            if name == "ended":
                if paging.engine_mapped() and elapsed + edge < tick:
                    tick = elapsed + edge
                resume = True
                continue
            if name == "slice":
                if keys and keys[0] == "WAIT":
                    share.append(elapsed - (tick - FRAME))
                resume = True
                continue
            think_page = target is Classic and paging.think_mapped() and CLASSIC_THINK_AT <= cpu.pc < 0xB600
            if (paging.engine_mapped() or think_page) and search_return is None and not callable(name):
                resume = True  # CX5/THINK runs at addresses the firmware owns
                continue
            if search_return is not None:
                # The engine's code runs at addresses the firmware owns.
                done = name == "searched" and cpu.sp == search_sp
                if not (done or callable(name)):
                    resume = True
                    continue
            if name == "_computer_unload":
                # The UART guards read this flag while CX5 holds the cold RAM.
                assert mem[sym["_setup_restart_requested"]] & 4, "CPU flag cleared early"
                resume = True
                continue
            if name == "_computer_search":
                if no_book:
                    paging.disable_book()
                if load_cpu and load_phase == "loaded":
                    assert mem[sym["_setup_restart_requested"]] == 4
                    assert mem[sym["_netchesszx_local_color"]] == 1
                    assert mem[sym["_netchesszx_host_color"]] == 1
                    assert mem[sym["_spectrum_gui_board_flipped"]] == 1, "board not oriented to loaded player color"
                    assert events.count("spectrum_gui_prepare_move_row") == prepare_rows_before_load + 1, events[-10:]
                    assert mem[sym["_computer_calm"]] == 0
                    assert mem[sym["_computer_wood"]] == 0
                    poked_wood = False
                    assert mem[sym["ponder_state"]] == 0
                    assert LOAD_OK in notices, notices
                    load_phase = "searched"
                search_sp = cpu.sp + 2
                first, end = paging.swapped
                started, saved = elapsed, bytes(mem[first:end])
                answer = cpu.hl
                search_return = word(cpu.sp)
                trap(search_return, "searched")
                resume = True
                continue
            if name == "searched":
                searches.append(round(elapsed - started))
                score = bytes(mem[answer + 6 : answer + 8])
                first, end = paging.swapped
                limit = (
                    (100 if target is Next else 200)
                    if level < 5
                    else 20 + max_budget * 2
                )
                assert cpu.l == 3 and searches[-1] <= FRAME * limit, searches
                if target is Next:
                    assert bytes(mem[first:end]) == saved, "borrowed RAM changed"
                if target is Next:
                    assert paging.pages[14][:3] == paging.pages[88][:3]
                raw_engine = (
                    paging.pages[14] if target is Next
                    else paging.pages[paging.eng_p0] if target is Spectranext
                    else paging.banks[14]
                )
                frames = struct.unpack_from("<H", raw_engine, 6)[0]
                if target is Classic and level >= 5:
                    net_ph = mem[sym["computer_net_phase"]]
                    nom = (
                        CLASSIC_PHASE_FRAMES[net_ph][level - 5]
                        if net_ph < 7
                        else CLASSIC_FRAMES[level - 5]
                    )
                elif target is Spectranext and level >= 5:
                    net_ph = mem[sym["computer_net_phase"]]
                    nom = (
                        SPXN_PHASE_FRAMES[net_ph][level - 5]
                        if net_ph < 7
                        else SPXN_FALLBACK_FRAMES[level - 5]
                    )
                else:
                    nom = budget
                budgets.append(nom)
                wanted = nom
                if think and len(searches) == 2 and not restart and not load_cpu:
                    if stops[0] == 4:
                        wanted = 0x3FFF
                assert frames == wanted, (frames, wanted)
                offset = sym["computer_ring"] - 0x2000
                last_ring = ring
                ring = bytes(raw_engine[offset : offset + sym["COMPUTER_RING_LEN"]])
                rings.append(ring)
                paging.idle()
                del traps[search_return]
                cpu.clear_breakpoint(search_return)
                search_return = None
                continue
            ret = word(cpu.sp)
            cpu.sp += 2
            if callable(name):
                # A cartridge ROM call keeps its own stack words above RET.
                name()
                cpu.pc = ret
                continue
            events.append(name)
            if name == "ovl_dat_read":
                paging.idle()
                data = paging.dat[cpu.hl : cpu.hl + cpu.bc]
                assert len(data) == cpu.bc, (hex(cpu.hl), cpu.bc)
                mem[cpu.de : cpu.de + cpu.bc] = data
                cpu.f &= 254
            elif name == "spectrum_setup_open":
                if setup_sp:
                    assert cpu.sp == setup_sp, (cpu.sp, setup_sp)
                    assert cpu.l & 10 == 10, "complete live CPU setup"
                    break
                setup_sp = cpu.sp
                if think:
                    mem[sym["_spectrum_gui_side_panels_visible_state"]] = 1
                if load_cpu:
                    mem[sym["_netchesszx_host_color"]] = 0
                put(sym["_setup_defined_mask"], 0x3021)
                put(sym["_setup_visible_mask"], 0x05F3)
                for field in ("_setup_choice", "_setup_focus_choice"):
                    base = sym[field]
                    mem[base : base + 7] = bytes([1, 0, not black, black, 0, 0, 0])
                mem[sym["_netchesszx_local_color"]] = not black
                mem[sym["_setup_action_focus"]] = 2
            elif name in (
                "spectrum_assets_load",
                "netchesszx_piece_set_load",
                "retry_after_error",
            ):
                cpu.hl = 1
            elif name in (
                "spectrum_net_apply_rtc_clock",
                "spectrum_net_sync_time",
            ):
                assert started is None, (name, "called after CPU started")
                assert events.count(name) == 1, (name, "called more than once at cold boot")
                cpu.hl = 0
            elif name in (
                "netchesszx_config_load_overlay",
                "connection_preflight_run",
                "spectrum_setup_apply_initial_view",
                "spectrum_recovery_replay",
            ):
                cpu.hl = 0
            elif name == "spectrum_gui_restore_board_area":
                mem[sym["_spectrum_gui_about_visible_state"]] = 0
            elif name == "spectrum_fileui_open_render":
                assert mem[sym["_setup_restart_requested"]] == 12
                cpu.hl = 1
            elif name == "spectrum_fileui_send_key":
                key_arg = mem[cpu.sp]
                if key_arg == ord("s"):
                    cpu.set_memory_block(0x5EB2, b"C168JF26\0")
                    cpu.hl = 4  # SPECTRUM_FILEUI_ACT_OVERWRITE
                elif key_arg == ENTER:
                    cpu.hl = 1  # SPECTRUM_FILEUI_ACT_LOAD
                else:
                    raise AssertionError(("unexpected fileui key", key_arg))
            elif name == "spectrum_saveload_read":
                name_ptr = word(cpu.sp)
                b64_ptr = word(cpu.sp + 2)
                cpu.sp += 4  # __z88dk_callee
                assert bytes(mem[name_ptr : name_ptr + 9]) == b"C168JF26\0"
                board = chess.Board(LOAD_FEN)
                moves.clear()
                prepare_rows_before_load = events.count("spectrum_gui_prepare_move_row")
                b64 = encode_b64_save(board, 14, host_color=0, view_flags=0) + b"\0"
                cpu.set_memory_block(b64_ptr, b64)
                stj = (
                    b"SHATRANJ\0".ljust(10, b"\0") + b"ANA\0".ljust(10, b"\0")
                ).ljust(32, b"\0") + bytes([32])
                cpu.set_memory_block(sym["_spectrum_stj_info_load"], stj)
                mem[sym["_spectrum_journal_pend"]] = 0x40
                expected_black = 1
                load_phase = "loaded"
                cpu.hl = 1
            elif name == "spectrum_input_poll_event" and setup_keys:
                row, key = setup_keys.pop(0)
                mem[sym["_setup_cursor"]] = row
                if row:
                    assert word(sym["_setup_defined_mask"]) & 0x4000
                    assert word(sym["_setup_visible_mask"]) == 0x3FF3
                    # ENGINE's and LEVEL's bits mean REVIEW in the defined mask.
                    assert not word(sym["_setup_defined_mask"]) & 0x3000
                cpu.hl = key
            elif name == "spectrum_input_poll_event" and keys[0] == "WAIT":
                paging.idle()
                assert mem[sym["_netchesszx_cpu_level"]] == (
                    (level - 5) % 10 + (0 if think else 10)
                )
                state = mem[sym["ponder_state"]]
                icon = bytes(mem[0x4A9F:0x4E9F:256])
                if think and state & 1:
                    if any(icon):
                        assert mem[0x599F] == 6
                        assert all(row & ~mask == 0 for row, mask in zip(icon, (6, 9, 9, 6)))
                        assert sum(row.bit_count() for row in icon) == 7
                        spinner.add(icon)
                else:
                    assert not any(icon), (state, icon)
                if state & 1 or script:
                    lags.append(elapsed - (tick - FRAME))
                if last is not None and elapsed - last > 1.5 * FRAME:
                    late += 1
                assert painted or not waited, "THINK never presents the 3D board"
                last, painted = elapsed, False
                waited += 1
                # The first turn waits for the answer at LEVEL 4 (or past LEVEL
                # frames at timed LEVEL >= 5 to verify unlimited ponder); the
                # second plays another move while the engine is still searching.
                timed_wait = (budgets[-1] if budgets else max_budget) * 2 + 10
                # After a book move no PV[1] predicts the player, so a two-ply
                # search guesses. Its own PV[1] must not answer the reply search:
                # that one would end at once (state 4) without a node.
                replying = replying + 1 if state == 3 else 0
                assert not (book_think and state == 4), "THINK skipped its reply search"
                ready = (
                    replying > 30
                    if book_think
                    else state == 3 and waited > timed_wait
                    if (think and level >= 5 and not guess and (not restart or nmi == "reply"))
                    else state in (4, 6) or ((guess or restart) and state == 3 and waited > 5)
                )
                if ready if think else waited == 40:
                    stops.append(state)
                    keys.pop(0)
                    last, waited = None, 0
                cpu.hl = 0
            elif name == "spectrum_input_poll_event" and keys[0] == "BOOK_REPLY":
                reply = "d7d5" if moves[0] == "d2d4" else "e7e5"
                keys[:1] = typed(reply)
                cpu.hl = keys.pop(0)
            elif name == "spectrum_input_poll_event" and keys[0] in ("GUESS", "OTHER"):
                if keys[0] == "GUESS":
                    guess = bytes(mem[sym["ponder_move"] :][:6]).split(b"\0")[0].decode()
                    move = guess
                else:
                    move = next(m.uci() for m in board.legal_moves if m.uci() != guess)
                keys[:1] = typed(move)
                cpu.hl = keys.pop(0)
            elif name == "spectrum_input_poll_event" and keys[0] == "LATE":
                # Ply 80 comes with this move: CX5 must answer it, not offer a draw.
                put(session, 79)
                mem[sym["_computer_calm"]] = 10
                keys.pop(0)
                cpu.hl = 0
            elif name == "spectrum_input_poll_event" and keys[0] == "POKE_CALM":
                assert mem[sym["ponder_state"]] in (4, 6), mem[sym["ponder_state"]]
                assert mem[sym["_netchesszx_host_color"]] == 0
                mem[sym["_computer_calm"]] = 10
                mem[sym["_computer_wood"]] = 99
                poked_wood = True
                keys.pop(0)
                cpu.hl = 0
            elif name == "spectrum_input_poll_event" and keys[0] == "CHECK_NO_PROMPT":
                assert mem[sym["_confirm_action"]] == 0, "FILE > LOAD asked overwrite on S"
                keys.pop(0)
                cpu.hl = 0
            elif name == "spectrum_input_poll_event" and keys[0] == "LEGAL_REPLY":
                assert load_phase == "searched" and len(moves) == 1, (load_phase, moves)
                assert mem[sym["_netchesszx_local_color"]] == 1
                assert mem[sym["_netchesszx_host_color"]] == 1
                reply_move = next(m.uci() for m in board.legal_moves)
                keys[:1] = typed(reply_move)
                cpu.hl = keys.pop(0)
            elif name == "spectrum_input_poll_event" and keys[0] == "OFFER":
                # As if past move 40 after ten level, quiet moves.
                assert not mem[session + 14]
                put(session, 80)
                mem[sym["_computer_calm"]] = 10
                keys.pop(0)
                cpu.hl = 0
            elif name == "spectrum_input_poll_event":
                assert keys, (moves, events[-8:])
                paging.idle()
                assert mem[sym["_netchesszx_local_color"]] == expected_black
                assert mem[sym["_setup_restart_requested"]] == (
                    12 if load_cpu and mem[sym["_spectrum_gui_about_visible_state"]] == 2 else 4
                )
                assert bytes(mem[peer : peer + 9]) == b"SHATRANJ\0"
                assert mem[sym["_status_phase_current"]] & 0x38 == 0x38
                assert not any(mem[0x5D96:0x5E92]), "chat log"
                if interrupt:  # BREAK plays the best move found and is no exit
                    assert len(moves) == 1 and searches[0] < FRAME * 40, searches
                    break_held = False
                if ending and not black and len(keys) == total:
                    place()
                if searches and mem[sym["_local_turn"]] and not mem[session + 12] and not poked_wood:
                    assert mem[sym["_computer_wood"]] == wood(bytes(mem[0x5F60:0x5FA0]))
                if not load_cpu and word(session) == 81:  # CX5 has answered "LATE"
                    assert len(moves) == 3 and not mem[session + 14], moves
                    assert DRAW_OFFERED not in notices
                    put(session, len(moves))
                if not load_cpu and word(session) == 80:  # its offer stands until this answer
                    assert mem[session + 14] == 3 and not mem[sym["_computer_calm"]] & 127
                    assert keys[0] in (YES, NO) and notices[-1] == DRAW_OFFERED
                    put(session, len(moves))
                cpu.hl = keys.pop(0)
                if keys == [UP, NO] and not black and not ending:
                    # The second offer, as if past move 20 and with no edge.
                    assert bytes(mem[answer + 6 : answer + 8]) == score
                    put(session, 40)
                    mem[sym["_computer_calm"]] |= 128
                if cpu.hl == YES and RESTART_OFFER in notices and not restarted:
                    assert board.is_checkmate() and word(session) == 1
                    restarted = True
                    board.reset()
                    moves.clear()
                if (restart or book_think) and cpu.hl == YES and keys[:1] == ["WAIT"]:
                    board.reset()
                    moves.clear()
                if cpu.hl == CANCEL:
                    assert not mem[sym["_spectrum_journal_pend"]], "no move was appended"
                if cpu.hl == CANCEL and (restart or book_think):
                    assert word(session) == len(moves) == 1, moves
                elif cpu.hl == CANCEL and load_cpu:
                    assert word(session) == 17 and len(moves) == 3, (word(session), moves)
                    assert mem[sym["_netchesszx_cpu_level"]] == (level - 5) % 10
                    labels = sym["taboption_cpu_labels"]
                    assert mem[labels : labels + 20] == b"SAVE LOAD RESETLEAVE"
                elif cpu.hl == CANCEL and (think or script):
                    assert word(session) == len(moves) == 5, moves
                    if think:  # THINK stays active from Setup until LEAVE
                        assert mem[sym["_netchesszx_cpu_level"]] == (level - 5) % 10
                        labels = sym["taboption_cpu_labels"]
                        assert mem[labels : labels + 20] == b"SAVE LOAD RESETLEAVE"
                elif cpu.hl == CANCEL:
                    assert (
                        word(session) == len(moves) == (1 if ending else 2 + black)
                    ), moves
                    assert not word(session + 2)
                    assert bool(mem[session + 12]) == bool(ending)
                    if ending:
                        assert board.is_stalemate()
                    else:
                        assert mem[sym["_local_turn"]] and mem[timer + 4]
                        assert abs(mem[timer + 7] - sum(searches) / FRAME / 50) < 1.5
            elif name == "spectrum_gui_apply_move":
                move = bytes(mem[cpu.hl : cpu.hl + 6]).split(b"\0")[0].decode("ascii")
                if not moves and not expected_black:
                    assert move == ("f6f7" if ending else "e2e4"), move
                if black and len(moves) == 1 and not (think or script):
                    assert move == "e7e5"
                if think and hasattr(think, "execute") and len(moves) in (2, 4):  # LEVEL 4, 3 plies
                    think.reset()
                    think.execute(snapshot(board), 2_000_000_000, 3)
                    assert move == think.move, (move, think.move, moves)
                else:
                    assert board.parse_uci(move) in board.legal_moves, (move, moves)
                board.push_uci(move)
                moves.append(move)
                assert bytes(mem[0x5F60:0x5FA0]) == snapshot(board)[:64]
            elif name == "next3d_present":
                painted = True
            elif name == "spectrum_gui_mark_cursor":
                cpu.sp += 3  # __z88dk_callee
            elif name == "spectrum_gui_prepare_move_row":
                pass
            elif name == "spectrum_recovery_capture":
                assert not word(session), "only the start date, once"
                cpu.sp += 3  # __z88dk_callee
                cpu.hl = 1
            elif name.startswith("spectrum_overlay_exec"):
                paging.idle()
                overlay, entry = cpu.l, cpu.h
                assert overlay in overlays, (overlay, entry, events[-8:])
                base = target.overlay_base
                cached = target is not Spectranext
                if not cached or mem[sym["_spectrum_overlay_loaded_id"]] != overlay:
                    cpu.set_memory_block(base, overlays[overlay][1])
                    if overlay == 10:
                        # Stub disk I/O after packing the move. test_journal_hook covers it.
                        cpu.set_memory_block(append, b"\xaf\x32" + struct.pack(
                            "<H", sym["_spectrum_journal_pend"]) + b"\x21\x01\x00\xc9")
                    mem[sym["_spectrum_overlay_loaded_id"]] = overlay
                assert entry < mem[base]
                cpu.sp -= 2
                put(cpu.sp, ret)
                ret = word(base + 1 + entry * 2)
                cpu.hl = cpu.de = sym["_spectrum_overlay_context"]
            elif name == "notify_error" and not (think or script):
                assert mem[session + 12]
            elif name == "spectrum_gui_notify_msg":
                notices.append(cpu.l)
                if cpu.l == GAME_STARTED and ending and black and not restarted:
                    place()
            elif name == "notify_local_move_rejected":
                assert not (black or ending) and not mem[sym["_spectrum_editor_active"]]
            else:
                raise AssertionError((name, moves, keys, events[-10:]))
            cpu.pc = ret
        if elapsed >= tick:
            if (nmi and pressed is None and paging.engine_mapped() and cpu.iff1
                    and cpu.index_rp_kind == z80.HL and cpu.pc not in traps):
                if nmi == "search" and search_return is not None and word(0x200C) > 8:
                    press_nmi()
                elif search_return is None and mem[sym["ponder_state"]] == {"guess": 1, "reply": 3}.get(nmi):
                    assert word(0x2006) == 0x3FFF
                    if nmi == "guess" or (reply_frames >= 16 and word(0x200C) > 8):
                        press_nmi()
                    reply_frames += 1
            if search_return is not None and level == 5:
                # The four coordinate pairs occupy two bytes each, with a gap.
                line = bytes(mem[0x4AD3 + row * 256 + col]
                             for row in range(5) for col in range(11) if col % 3 != 2)
                if any(line):
                    traces.add(line)
            # PAL INT is held for 32 T, including a DD/FD instruction prefix.
            steps = 0
            while elapsed < tick + 32 and (cpu.pc not in traps or traps[cpu.pc] == "nextreg"):
                steps += 1
                assert steps < 128, f"INT window stuck at {cpu.pc:#06x}"
                before = cpu.frame_tick
                taken = cpu.on_handle_active_int()
                if not taken:
                    if cpu.pc in traps:
                        if not paging.nextreg():
                            cpu.step_over_breakpoint()
                    else:
                        cpu.ticks_to_stop = 1
                        cpu.run()
                elapsed += (cpu.frame_tick - before) % 100000 / speed
                if taken:
                    if target is Spectranext:
                        im = cpu._Z80State__int_mode[0]
                        if paging.rom:
                            assert im == 2 and cpu.pc == sym["computer_stage"] + 0x6E, (
                                f"Spectranext ROM-in INT jumped to {cpu.pc:#06x} (IM={im})"
                            )
                        else:
                            assert cpu.pc == 0x0038, f"Spectranext ROM-out INT jumped to {cpu.pc:#06x}"
                    break
            tick += FRAME
    if nmi:
        assert pressed is not None, f"never interrupted {nmi}"
        assert menu_delay is not None, f"no NMI menu during {nmi}"
        if nmi == "relac":
            assert bank13_before is not None and bytes(paging.banks[13]) == bank13_before
        print(f"[OK] Classic NMI during {nmi}: menu after {menu_delay} T")
    assert "spectrum_recovery_capture" in events, "INFO has no start date"
    assert events.count("connection_preflight_run") == 1
    assert events.count("spectrum_setup_open") == 2
    assert events.count("netchesszx_config_load_overlay") == 1
    # G1: offline cold boot must invoke the target's exact clock check once,
    # strictly between connection_preflight_run and the first Setup open.
    if target is Classic:
        assert events.count("spectrum_net_apply_rtc_clock") == 1
        assert events.count("spectrum_net_sync_time") == 0
        assert (events.index("connection_preflight_run")
                < events.index("spectrum_net_apply_rtc_clock")
                < events.index("spectrum_setup_open"))
    elif target is Next:
        assert events.count("spectrum_net_sync_time") == 1
        assert events.count("spectrum_net_apply_rtc_clock") == 0
        assert (events.index("connection_preflight_run")
                < events.index("spectrum_net_sync_time")
                < events.index("spectrum_setup_open"))
    net_copy = (
        Classic.net_copy if target is Classic and Classic.net
        else Spectranext.net_copy if target is Spectranext and Spectranext.net
        else 0
    )
    instant = 2 * FRAME + net_copy
    if level == 5 and not interrupt and not book_think and any(s >= instant for s in searches):
        assert len(traces) > 1, "CX5 did not update its analysis"
    if think:
        assert len(spinner) > 1, "THINK indicator did not rotate"
    assert cpu.iy == 0x5C3A and not keys
    paging.idle()
    if think:
        assert not mem[sym["ponder_state"]]
    if target is Spectranext:
        paging.left()
    if target is not Next:
        assert bytes(mem[paging.swapped[0] : paging.swapped[1]]) == cold, "cold RAM not restored"
    assert not (mem[session + 11] or mem[session + 12] or mem[timer + 4])
    assert not mem[sym["_setup_restart_requested"]] & 4, "still GAME: CPU"
    assert expected <= set(notices), notices
    assert not mem[peer], "LEAVE kept the CPU opponent"
    assert mem[sym["_spectrum_journal_pend"]] == 0x80, "Setup kept the last game's history"
    assert any(mem[stats : stats + 19]) and bool(mem[stats + TURN_STATS_FLAGS] & 1) == bool(load_cpu)
    if load_cpu:
        assert mem[sym["_netchesszx_host_color"]] == 0, "LEAVE lost saved host_color"
        assert not (mem[sym["_setup_restart_requested"]] & 0x0C)
        print(f"[OK] {target.__name__} FILE > LOAD {moves} (legacy Black rescue + THINK reset + resume)")
        return
    if book_think:
        assert len(searches) == 3, searches
        assert searches[0] < instant and searches[2] < 2 * FRAME, searches
        assert searches[1] < 20 * FRAME, searches  # book hit + cancel of active THINK slice
        assert stops == [3, 3, 3], stops
        # Book hits populate and shift cx_ring cleanly; RESET clears old history.
        assert rings[0][:6] != b"\x00" * 6 and rings[0][6:12] == b"\x00" * 6
        assert rings[1][:6] != b"\x00" * 6 and rings[1][6:12] == rings[0][:6]
        assert rings[2][:6] != b"\x00" * 6 and rings[2][6:12] == b"\x00" * 6
        print(f"[OK] {target.__name__} THINK LEVEL 5 + live book + RESET + cx_ring {searches} T")
        return
    if restart:
        assert len(searches) == 2 and stops[0] == 3, (searches, stops)
        assert ring == last_ring, "RESET kept THINK's history"
        print("[OK] RESET forgets the reply THINK was searching")
        return
    if think or script:
        assert len(searches) == 3 and not late, (searches, late)
        if think:
            if level >= 5:
                slack = 5 if target is Next else 20
                assert stops == [3, 3, 3], stops
                assert (
                    (budgets[1] * 3 // 16 - 2) * FRAME
                    <= searches[1]
                    <= (budgets[1] * 7 // 4 + slack) * FRAME
                ), (searches, budgets)
                assert (
                    (budgets[2] * 7 // 16 - 2) * FRAME
                    <= searches[2]
                    <= (budgets[2] * 2 + slack) * FRAME
                ), (searches, budgets)
            else:
                assert stops == [4, 3, 3], stops  # answered in time, cut short, turned off
                # The guessed move had its answer ready; the other one waited for it.
                assert searches[1] < FRAME // 4 and searches[2] > FRAME, searches
        return moves, ring, sorted(lags), sorted(share), searches
    assert len(searches) == (1 if interrupt else 2 if black else int(not ending))
    print(f"[OK] human {'black' if black else 'white'} {moves} {searches} T")


def check_borrowed_pages(release):
    """A failed RESET on the cartridge still gives the overlays their pages."""
    build = ROOT_BUILD / Spectranext.folder
    sym = parse_map(build / "SHATRANJ.map")
    sym.setdefault("spxn_net_avail", parse_map(build / "think_spxn_page.map")["spxn_net_avail"])
    study = parse_map(build / "ovl/STUDY/SHATRANJ_STUDY.map")
    load, unload = sym["_computer_load"], sym["_computer_unload"]
    done = 0x4000

    def setup_cpu(im1=False, on_input=None, on_halt=None):
        cpu = z80.Z80Machine()
        mem = cpu.memory
        cpu.set_memory_block(
            sym["__CODE_head"], (build / "SHATRANJ_CODE.bin").read_bytes()
        )
        cold_ram = bytes(mem[0x9000:0xB000])
        mem[study["computer_block"]] = 0
        mem[study["computer_ram_swapped"]] = 0
        mem[sym["spxn_net_avail"]] = 0
        paging = Spectranext(cpu, sym, release)
        if im1:
            cpu.im = 1
            cpu.iy = 0x5C3A
            cpu.set_memory_block(0x38, bytes.fromhex("fb ed4d"))
        if on_input is not None:
            cpu.set_input_callback(on_input)
        for address in (done, sym["ovl_dat_read"], *paging.traps):
            cpu.set_breakpoint(address)

        def call(address, fail=0, fail_when=None):
            """Return L and the reads made; read `fail` or `fail_when` returns carry."""
            count = 0
            cpu.sp = 0xFEFE
            struct.pack_into("<H", mem, cpu.sp, done)
            cpu.pc = address
            for _ in range(10_000):
                cpu.ticks_to_stop = FRAME
                cpu.run()
                if cpu.pc == done:
                    paging.idle()
                    return cpu.l, count
                if cpu.halted:
                    if on_halt is not None:
                        on_halt()
                    assert cpu.on_handle_active_int()
                    continue
                if cpu.pc != sym["ovl_dat_read"] and cpu.pc not in paging.traps:
                    continue
                (ret,) = struct.unpack_from("<H", mem, cpu.sp)
                cpu.sp += 2
                if cpu.pc in paging.traps:
                    paging.traps[cpu.pc]()
                else:
                    count += 1
                    bad = count == fail or (fail_when is not None and fail_when(count))
                    cpu.f = cpu.f & 254 | bad
                    if not bad:
                        data = paging.dat[cpu.hl : cpu.hl + cpu.bc]
                        mem[cpu.de : cpu.de + cpu.bc] = data
                cpu.pc = ret
            raise AssertionError(hex(cpu.pc))

        return cpu, mem, cold_ram, paging, call

    # Cold load followed by warm RESET (0 DAT reads) and clean unload.
    cpu, mem, cold_ram, paging, call = setup_cpu()
    loaded, reads = call(load)
    assert loaded == 1
    assert call(load) == (1, 0)
    assert call(unload)[0] == 1
    assert bytes(mem[0x9000:0xB000]) == cold_ram
    paging.left()

    # Failing any of the cold load reads leaves unload restoring cold state cleanly.
    for failed in range(1, reads + 1):
        cpu, mem, cold_ram, paging, call = setup_cpu()
        assert call(load, failed) == (0, failed)
        unloaded = call(unload)
        assert (unloaded == (1, 0)) if failed <= 2 else (unloaded[0] == 1)
        assert bytes(mem[0x9000:0xB000]) == cold_ram
        paging.left()
    print(f"[OK] warm RESET (0 reads) + overlay pages return after any of {reads} failed cold reads")

    # Holding SPACE during TNFS transfer waits for release in resident
    # ovl_dat_read / ovl_spxn_wait_space_up and retries both plain and held Page B.
    for rom_held in (0, 1):
        space_held = [False]
        halted = [0]
        reads_seen = [0]
        pos = [0]
        rom_out_at_halt = []

        def space_port(port):
            if port == 0x7FFE:
                return 0xBE if space_held[0] else 0xBF
            return 0xFF

        def release_space():
            halted[0] += 1
            rom_out_at_halt.append(not paging.rom)
            space_held[0] = False

        cpu = z80.Z80Machine()
        mem = cpu.memory
        cpu.set_memory_block(
            sym["__CODE_head"], (build / "SHATRANJ_CODE.bin").read_bytes()
        )
        paging = Spectranext(cpu, sym, release)
        cpu.im = 1
        cpu.iy = 0x5C3A
        cpu.set_memory_block(0x38, bytes.fromhex("fb ed4d"))
        cpu.set_input_callback(space_port)
        if rom_held:
            paging.rom = True
            paging.windows["b"] = paging.eng_p1
            mem[0x2000:0x3000] = paging.pages[paging.eng_p1]
            mem[sym["_spxn_rom_held"]] = 1
            mem[sym["ovl_spxn_current_page"]] = paging.eng_p1
        else:
            mem[sym["_spxn_rom_held"]] = 0

        def bind_trap():
            pos[0] = cpu.hl
            mem[sym["_esx_handle"]] = 2
            cpu.hl = 1

        def fread_trap():
            reads_seen[0] += 1
            buf = struct.unpack_from("<H", mem, sym["_esx_buf"])[0]
            cnt = struct.unpack_from("<H", mem, sym["_esx_count"])[0]
            if reads_seen[0] == 1:
                space_held[0] = True
                struct.pack_into("<H", mem, sym["_esx_result"], 0)
                return
            chunk = paging.dat[pos[0] : pos[0] + cnt]
            pos[0] += len(chunk)
            mem[buf : buf + len(chunk)] = chunk
            struct.pack_into("<H", mem, sym["_esx_result"], len(chunk))

        def fclose_trap():
            cpu.hl = 0

        def pageout_trap():
            assert paging.rom and not cpu.iff1
            paging.rom = False

        dat_traps = {
            **paging.traps,
            0x007C: pageout_trap,
            sym["_spxn_dat_bind"]: bind_trap,
            sym["_esx_fread"]: fread_trap,
            sym["_esx_fclose"]: fclose_trap,
        }
        for address in (done, *dat_traps):
            cpu.set_breakpoint(address)
        cpu.sp = 0xFEFE
        struct.pack_into("<H", mem, cpu.sp, done)
        cpu.hl = 0x2A00
        cpu.de = 0x6820
        cpu.bc = 1024
        cpu.pc = sym["ovl_dat_read"]
        for _ in range(10_000):
            cpu.ticks_to_stop = FRAME
            cpu.run()
            if cpu.pc == done:
                break
            if cpu.halted:
                release_space()
                assert cpu.on_handle_active_int()
                continue
            if cpu.pc in dat_traps:
                (ret,) = struct.unpack_from("<H", mem, cpu.sp)
                cpu.sp += 2
                dat_traps[cpu.pc]()
                cpu.pc = ret
        assert cpu.pc == done and not (cpu.f & 1)
        assert reads_seen[0] == 2 and halted[0] == 1
        assert bytes(mem[0x6820 : 0x6820 + 1024]) == paging.dat[0x2A00 : 0x2A00 + 1024]
        assert rom_out_at_halt == [True]
        if rom_held:
            assert paging.rom and paging.windows["b"] == paging.eng_p1
            assert mem[sym["_spxn_rom_held"]] == 1
        else:
            paging.idle()
    print("[OK] SpectraNext ovl_dat_read waits for SPACE release and retries (plain + held Page B)")

    # Cold-boot preload fills pages 0..4 from SHATRANJ.DAT before running real
    # STUDY (page 3) to install computer_stage, with zero overlay-exec mocking.
    boot_bin = (ROOT_BUILD / "spectranext/SHATRANJ_spxn_boot.bin").read_bytes()
    study_bin = (ROOT_BUILD / "spectranext/SHATRANJ_STUDY.OVL").read_bytes()[
        study["computer_image"] - 0x2000 : study["computer_image_end"] - 0x2000
    ]
    real_ovl = (release / "Spectranext/SHATRANJ.OVL").read_bytes()
    real_dat = (release / "Spectranext/SHATRANJ.DAT").read_bytes()
    for bad_fp in (False, True):
        cpu = z80.Z80Machine()
        mem = cpu.memory
        cpu.set_memory_block(sym["__spxn_boot_head"], boot_bin)
        cpu.set_memory_block(
            0x6E00,
            (ROOT_BUILD / "spectranext/SHATRANJ_spxn_overlay_backend.bin").read_bytes(),
        )
        cpu.set_memory_block(sym["__CODE_head"], (build / "SHATRANJ_CODE.bin").read_bytes())
        mem[sym["_spxn_overlay_page_table"] : sym["_spxn_overlay_page_table"] + 32] = bytes(32)
        mem[0x6820:0x6CA0] = bytes([0xCC]) * (0x6CA0 - 0x6820)
        dat_blob = (
            real_dat[:0x7DFC] + bytes((real_dat[0x7DFC] ^ 1,)) + real_dat[0x7DFD:]
            if bad_fp else real_dat
        )
        pages = {0xC3 + i: bytearray([0xFF]) * PAGE_SIZE for i in range(17)}
        pages[2] = bytearray(mem[0x2000:0x3000])
        next_page = [0]
        rom_on = [False]
        win_b = [2]
        b_stack = []
        handle = [None]
        pos = [0]
        frees = [0]

        def rom_in():
            assert not rom_on[0] and not cpu.iff1
            rom_on[0] = True
            cpu.ix = cpu.iy = 0xDEAD

        def rom_out():
            assert rom_on[0] and not cpu.iff1 and not b_stack
            rom_on[0] = False

        def set_b(page):
            assert rom_on[0] and page in pages
            pages[win_b[0]][:] = mem[0x2000:0x3000]
            mem[0x2000:0x3000] = pages[page]
            win_b[0] = page

        def push_b():
            b_stack.append(win_b[0])
            set_b(cpu.a)

        def pop_b():
            set_b(b_stack.pop())

        def reserve():
            assert rom_on[0]
            idx = next_page[0]
            next_page[0] += 1
            assert idx < 17
            cpu.a = 0xC3 + idx
            cpu.f &= 254

        def free():
            assert rom_on[0]
            frees[0] += 1

        def open_here():
            handle[0] = "ovl"
            pos[0] = 0
            mem[sym["_esx_handle"]] = 3
            cpu.f &= 254

        def dat_bind():
            handle[0] = "dat"
            pos[0] = cpu.hl
            mem[sym["_esx_handle"]] = 2
            cpu.hl = 1

        def fread():
            blob = real_ovl if handle[0] == "ovl" else dat_blob
            buf = struct.unpack_from("<H", mem, sym["_esx_buf"])[0]
            cnt = struct.unpack_from("<H", mem, sym["_esx_count"])[0]
            chunk = blob[pos[0] : pos[0] + cnt]
            pos[0] += len(chunk)
            mem[buf : buf + len(chunk)] = chunk
            struct.pack_into("<H", mem, sym["_esx_result"], len(chunk))

        def fclose():
            handle[0] = None
            cpu.hl = 0

        boot_traps = {
            0x3FF9: rom_in,
            0x007C: rom_out,
            0x3E36: lambda: set_b(cpu.a),
            0x3E87: push_b,
            0x3E8A: pop_b,
            0x3E9F: reserve,
            0x3EA2: free,
            sym["_spxn_detect"]: lambda: setattr(cpu, "hl", 1),
            sym["_spxn_xfs_firmware_probe"]: lambda: setattr(cpu, "hl", 0),
            sym["_spxn_xfs_open_here"]: open_here,
            sym["_spxn_dat_bind"]: dat_bind,
            sym["_esx_fread"]: fread,
            sym["_esx_fclose"]: fclose,
        }
        cpu.set_memory_block(0x38, bytes.fromhex("e5 2a785c 23 22785c e1 fb ed4d"))
        cpu.im = 1
        cpu.iy = 0x5C3A
        cpu.set_breakpoint(done)
        for address in boot_traps:
            cpu.set_breakpoint(address)

        def call_boot(entry, arg_hl=0):
            cpu.sp = 0xFEFE
            struct.pack_into("<H", mem, cpu.sp, done)
            cpu.hl = arg_hl
            cpu.pc = entry
            for _ in range(50_000):
                cpu.ticks_to_stop = FRAME
                cpu.run()
                if cpu.pc == done:
                    assert not rom_on[0] and not b_stack
                    return
                if cpu.pc in boot_traps:
                    (ret,) = struct.unpack_from("<H", mem, cpu.sp)
                    cpu.sp += 2
                    boot_traps[cpu.pc]()
                    cpu.pc = ret
            raise AssertionError(hex(cpu.pc))

        call_boot(sym["ovl_spxn_preload_all"])
        if bad_fp:
            assert cpu.f & 1 and frees[0] == 17 and next_page[0] == 17
            assert mem[sym["ovl_spxn_pages_ready"]] == 0
            assert mem[sym["ovl_spxn_page_count"]] == 0
            assert handle[0] is None
        else:
            assert not (cpu.f & 1) and frees[0] == 0 and next_page[0] == 17
            assert mem[sym["ovl_spxn_pages_ready"]] == 1
            assert mem[sym["ovl_spxn_page_count"]] == 17
            assert handle[0] is None
            for page_idx in range(COMPUTER_PAGES):
                expected_page = real_dat[0x7E00 + page_idx * PAGE_SIZE : 0x7E00 + (page_idx + 1) * PAGE_SIZE]
                assert bytes(pages[0xC3 + page_idx]) == expected_page, f"borrowed page {page_idx}"
            # Now run unmocked STUDY on borrowed Page 3 to install computer_stage.
            mem[sym["ovl_call_active"]] = 0
            call_boot(sym["_spectrum_overlay_exec_cached"], 0x0216)
            assert cpu.l == 1 and cpu.iy == 0x5C3A
            assert bytes(mem[sym["computer_stage"] : sym["computer_stage"] + len(study_bin)]) == study_bin
    print("[OK] SpectraNext boot fills borrowed pages 0..4 before real STUDY Page 3 install")


def engine_image(target, release):
    if target is Next:
        nex = (release / "Next/SHATRANJ.nex").read_bytes()
        assert nex[8] == 1, f"Next NEX ram_req must be 1 for 2 MB NN32 banks, got {nex[8]}"
        return nex_bank_slice(nex, COMPUTER_BANK, 2)
    if target is Spectranext:
        data = (release / "Spectranext/SHATRANJ.DAT").read_bytes()
        assets = (ROOT_BUILD / "spectranext/SHATRANJ.DAT").read_bytes()
        assert data[:0x2A00] == assets.ljust(0x2A00, b"\0")
        assert len(data) == 0x7E00 + COMPUTER_PAGES * PAGE_SIZE
        return data[0x2A00:0x7E00]
    return classic_dat_bytes(release)[12288 : 12288 + CLASSIC_SIZE]


def check_bridge(name, engine):
    map_paths = {
        "classic": ROOT_BUILD / "think_classic_page.map",
        "spectranext": ROOT_BUILD / "spectranext/think_spxn_page.map",
        "next": ROOT_BUILD / "nex/think_page.map",
    }
    bridge = parse_map(map_paths[name])
    for sym_name, symbol in (
        ("computer_depth", "P_DEEP"),
        ("computer_until", "cpu_until"),
        ("computer_noise", "cpu_noise"),
        ("computer_keys", "cpu_keys"),
        ("computer_ring", "cx_ring"),
    ):
        assert bridge[sym_name] == engine[symbol], (name, sym_name, symbol, hex(engine[symbol]))
    assert bridge["COMPUTER_RING_LEN"] == engine["cx_ring_end"] - engine["cx_ring"]
    assert engine["cpu_isr"] == 0x2121
    return bridge


def check_early_hit(target, engine, cx, bridge):
    """Interrupt the first THINK slice on either side of cx_arm, then hit across FRAMES wrap."""
    in_classic = target is Classic
    if in_classic:
        page = (ROOT_BUILD / "think_classic_page.bin").read_bytes()
    else:
        build = ROOT_BUILD / target.folder
        head = parse_map(build / "SHATRANJ.map")["__CODE_head"]
        resident = (build / "SHATRANJ_CODE.bin").read_bytes()  # run the real nextreg_read
    position = snapshot(chess.Board(vectors.AFTER_E4))
    # LD A,vectors / LD I,A / IM 2 / EI / CALL reply / CALL slice
    code = (
        bytes((0x3E, 0xFE if in_classic else bridge["think_vectors"]))
        + bytes.fromhex("ed47 ed5e fb cd")
        + struct.pack("<HBH", bridge["reply"], 0xCD, bridge["slice"])
    )

    def until(pc):
        cpu.set_breakpoint(pc)
        cpu.ticks_to_stop = 90000
        cpu.run()
        assert cpu.pc == pc, (case, hex(cpu.pc), hex(pc))
        cpu.clear_breakpoint(pc)

    tables = (
        (("cold", CLASSIC_FRAMES), *((f"phase{i}", t) for i, t in enumerate(CLASSIC_PHASE_FRAMES)))
        if in_classic
        else (("std", TIMED_FRAMES),)
    )
    for refresh in (0,) if in_classic else (0, 4):
        for tag, frame_set in tables:
            for level, frames in enumerate(frame_set, 5):
                budget = frames + (frames // 5 if refresh else 0)
                for stop in ("driver", "cpu_start", "cs_map", "cx_arm", "cpu_prepare"):
                    case = (target.__name__, tag, 60 if refresh else 50, level, stop)
                    cpu = z80.Z80Machine()
                    mem = cpu.memory
                    if in_classic:
                        cpu.set_memory_block(bridge["think_isr"], page)
                        if tag != "cold":
                            struct.pack_into("<5H", mem, bridge["classic_level_frames"], *frame_set)
                        cpu.set_memory_block(0xFE00, b"\xfd" * 257)
                        mem[0xFDFD] = 0xC3  # resume fills in the IM2 jump target
                    else:
                        cpu.set_memory_block(head, resident)
                        cpu.set_input_callback(lambda port: refresh if port == 0x253B else 255)
                    for address, data in engine.spans:
                        cpu.set_memory_block(address, data)
                    cpu.set_memory_block(bridge["NETCHESSZX_CHESS_BOARD"], position[:64])
                    cpu.set_memory_block(bridge["_side_to_move"], position[64:])
                    mem[bridge["_netchesszx_cpu_level"]] = level - 5
                    mem[cx["cpu_keys"]] = 255
                    struct.pack_into("<H", mem, 0x5C78, 65532)
                    cpu.set_memory_block(0x4000, code)
                    cpu.pc, cpu.sp = 0x4000, 0xFDF0
                    until(bridge["driver"] if stop == "driver" else cx[stop])
                    assert mem[cx["cpu_max"]] == cx["P_DEEP"], case
                    accepted = cpu.on_handle_active_int()
                    assert accepted, case
                    until(0x4000 + len(code))
                    (hit,) = struct.unpack_from("<H", mem, 0x5C78)
                    assert hit == 65533 and mem[bridge["ponder_state"]] == 3, case
                    # Enter after a book miss with the predicted snapshot in DE and on the stack.
                    cpu.pc, cpu.de = bridge["search_no_book"], 0x4100
                    cpu.set_memory_block(cpu.de, position)
                    cpu.sp -= 4
                    struct.pack_into("<HH", mem, cpu.sp, cpu.de, 0x4000)
                    for pc in (bridge["search_hit_finish"], cx["cpu_prepare"]):
                        until(pc)
                        (deadline,) = struct.unpack_from("<H", mem, cx["cpu_until"])
                        limit = (deadline - hit) & 65535
                        assert limit == budget + budget // 2 + budget // 4, (case, hex(pc), limit, budget)


def main():
    with tempfile.TemporaryDirectory(prefix="computer-play-") as directory:
        run(Path(directory) / "engine.bin")


def check_next_features(scratch, symbols, kpk, nn32=None):
    """Verify CX+1.0 2 MB TT setup (pages 128..191), TT_KEEP/GEN/reset, and KPK."""
    def patched_bytes(eng):
        p88 = dict(eng.spans)[0x2000]
        return p88[symbols["cx_tt_mask"] + 1 - 0x2000], p88[symbols["cx_tt_base"] + 1 - 0x2000]

    # 1. Fixed 2 MB TT configuration (64 pages: 128..191) and TT_KEEP/GEN/reset
    want = (63, 128)
    label = "2 MB"
    eng = Z80Engine(scratch, guard=True, kpk=kpk, nn32=nn32, ram_2mb=True)
    eng.execute(snapshot(chess.Board()), depth=2)
    got = patched_bytes(eng)
    assert got == want, (label, got, want)
    # TT_KEEP: second search reuses TT without wiping and increments cx_gen by 0x10.
    p88_before = dict(eng.spans)[0x2000]
    gen_addr = symbols["cx_gen"]
    dirty_addr = symbols["cx_tt_dirty"]
    gen0 = p88_before[gen_addr - 0x2000]
    assert p88_before[dirty_addr - 0x2000] == 0
    eng.execute(snapshot(chess.Board(vectors.AFTER_E4)), depth=2)
    p88_after = dict(eng.spans)[0x2000]
    assert p88_after[dirty_addr - 0x2000] == 0
    assert p88_after[gen_addr - 0x2000] == ((gen0 + 0x10) & 0x30)
    # cpu_mode = 3 marks TT dirty again (run directly via engine entry).
    cpu = z80.Z80Machine()
    for addr, data in eng.spans:
        cpu.set_memory_block(addr, data)
    cpu.memory[0x2008] = 3
    cpu.set_memory_block(0xC200, b"\xcd\x00\x20")
    cpu.pc, cpu.sp = 0xC200, 0xFDF0
    cpu.set_breakpoint(0xC203)
    cpu.ticks_to_stop = 50000
    cpu.run()
    assert cpu.pc == 0xC203 and cpu.memory[dirty_addr] == 1, label
    print(f"[OK] CX+1.0 TT ({label}): mask={got[0]} base={got[1]}, TT_KEEP/GEN/reset ok")

    # 2. Exact KPK bitbase parity on the linked Z80 engine (24 diverse positions)
    kpk_fens = (
        "8/8/8/4k3/8/4K3/4P3/8 w - - 0 1",   # opposition win (W)
        "8/8/8/4k3/8/4K3/4P3/8 b - - 0 1",   # opposition draw (B)
        "8/7k/8/8/7P/7K/8/8 w - - 0 1",      # h-pawn draw
        "8/7k/8/8/7P/7K/8/8 b - - 0 1",      # h-pawn draw (B)
        "k7/8/1K6/P7/8/8/8/8 w - - 0 1",     # a-pawn draw
        "8/8/8/8/8/3k4/4p3/4K3 b - - 0 1",   # mirrored Black pawn
        "8/8/8/8/8/3k4/4p3/4K3 w - - 0 1",   # mirrored Black pawn (W)
        "8/4p3/8/4k3/8/4K3/8/8 b - - 0 1",   # Black e-pawn
        "8/4p3/8/4k3/8/4K3/8/8 w - - 0 1",   # Black e-pawn (W)
        "8/8/8/8/1p6/8/1k6/1K6 b - - 0 1",   # Black b-pawn
        "8/8/8/8/6p1/8/6k1/6K1 b - - 0 1",   # Black g-pawn
        "8/8/8/8/p7/k7/8/K7 b - - 0 1",      # Black a-pawn
        "8/8/8/8/7p/7k/8/7K b - - 0 1",      # Black h-pawn
        "8/8/2k5/8/2P5/2K5/8/8 w - - 0 1",   # c-pawn opposition
        "8/8/5k2/8/5P2/5K2/8/8 w - - 0 1",   # f-pawn mirrored
        "8/8/8/2p5/2k5/8/2K5/8 b - - 0 1",   # Black c-pawn
        "8/8/8/5p2/5k2/8/5K2/8 b - - 0 1",   # Black f-pawn
        "8/1P6/1K6/8/8/8/8/1k6 w - - 0 1",   # rank 7 b-pawn
        "8/6P1/6K1/8/8/8/8/6k1 w - - 0 1",   # rank 7 g-pawn
        "8/8/8/8/8/2k5/2p5/2K5 b - - 0 1",   # Black rank 2 stalemate trick
        "8/8/8/8/8/1k6/1p6/1K6 w - - 0 1",   # Black rank 2 White to move
        "8/8/4k3/4P3/4K3/8/8/8 w - - 0 1",   # pawn ahead opposition
        "8/8/4k3/4P3/4K3/8/8/8 b - - 0 1",   # pawn ahead Black to move
        "8/4k3/4P3/4K3/8/8/8/8 b - - 0 1",   # rank 6 stalemate/draw check
    )

    def ref_kpk_score(board):
        wk = board.king(chess.WHITE)
        bk = board.king(chess.BLACK)
        wp = list(board.pieces(chess.PAWN, chess.WHITE))
        bp = list(board.pieces(chess.PAWN, chess.BLACK))
        if wp:
            k1, k2, p1, stm = wk, bk, wp[0], 0 if board.turn else 1
        else:
            k1, k2, p1, stm = bk ^ 56, wk ^ 56, bp[0] ^ 56, 1 if board.turn else 0
        if (p1 & 7) >= 4:
            k1 ^= 7; k2 ^= 7; p1 ^= 7
        pf, pr = p1 & 7, p1 >> 3
        idx = ((stm * 64 + k1) * 64 + k2) * 24 + pf * 6 + (pr - 1)
        win = (kpk[idx >> 3] >> (idx & 7)) & 1
        base = 0x8000 if board.turn else 0x7FFF
        if not win:
            return base
        d = max(abs((k1 >> 3) - (pr + 1)), abs((k1 & 7) - pf))
        s = 72 + 10 * pr + (7 - d)
        return base + s if stm == 0 else base - s

    eng = Z80Engine(scratch, guard=True, kpk=kpk, ram_2mb=True)
    for fen in kpk_fens:
        board = chess.Board(fen)
        eng.reset()
        cpu = z80.Z80Machine()
        for addr, data in eng.spans:
            cpu.set_memory_block(addr, data)
        # Initialize mailbox and piece lists via a depth-1 search, then call cx_kpk_eval directly.
        mem = cpu.memory
        mem[0x2010:0x2053] = snapshot(board)
        cpu.set_memory_block(0xC200, b"\xcd\x00\x20\x00")
        cpu.memory[0x2009] = 1
        cpu.pc, cpu.sp = 0xC200, 0xFDF0
        cpu.set_breakpoint(0xC203)
        obs = eng.table_pages(cpu)
        for pc in obs:
            cpu.set_breakpoint(pc)
        while cpu.pc != 0xC203:
            if cpu.pc in obs:
                obs[cpu.pc](cpu)
                cpu.step_over_breakpoint()
            else:
                cpu.ticks_to_stop = 50000
                cpu.run()
        # Verify cx_kpk_eval returns exact offset-binary score for root position.
        cpu.ix = symbols["ROOT"]
        cpu.set_memory_block(0xC300, b"\xcd" + struct.pack("<H", symbols["cx_kpk_eval"]))
        cpu.pc, cpu.sp = 0xC300, 0xFDF0
        cpu.set_breakpoint(0xC303)
        while cpu.pc != 0xC303:
            if cpu.pc in obs:
                obs[cpu.pc](cpu)
                cpu.step_over_breakpoint()
            else:
                cpu.ticks_to_stop = 50000
                cpu.run()
        want = ref_kpk_score(board)
        assert cpu.f & 0x40, f"expected Z=1 for KPK {fen}"
        assert not (cpu.f & 0x01), f"expected CF=0 for KPK {fen}"
        assert cpu.hl == want, (fen, hex(cpu.hl), hex(want))

    # 3. Search play checks: rank-7 promotion, drawn rook pawn, KRP->KPK trade
    eng = Z80Engine(scratch, guard=True, kpk=kpk, ram_2mb=True)
    eng.execute(snapshot(chess.Board("8/4P3/4K3/8/8/8/8/4k3 w - - 0 1")), depth=3)
    assert eng.move == "e7e8q", eng.move
    eng.reset()
    eng.execute(snapshot(chess.Board("8/7k/8/8/7P/7K/8/8 w - - 0 1")), depth=3)
    assert eng.score == 0, eng.score
    eng.reset()
    eng.execute(snapshot(chess.Board("8/8/3k4/8/4K3/4P3/8/8 w - - 0 1")), depth=3)
    assert eng.score > 50, (eng.move, eng.score)
    print(f"[OK] CX+1.0 KPK bitbase: {len(kpk_fens)}/{len(kpk_fens)} exact Z80 parity + promotion/draw/win")


def check_next_nn32_defer(release, bridge, kpk, nn32):
    """Trigger an IM2 tick inside NN32 page 104 during THINK reply, pause via think_nn_defer, and resume."""
    build = ROOT_BUILD / Next.folder
    sym = parse_map(build / "SHATRANJ.map")
    cpu = z80.Z80Machine()
    mem = cpu.memory
    cpu.set_memory_block(sym["__CODE_head"], (build / "SHATRANJ_CODE.bin").read_bytes())
    paging = Next(cpu, sym, release)
    guard_writes(cpu, "Next", paging.engine_mapped, sym["_app_workspace"])
    cpu.set_input_callback(lambda port: paging.registers[paging.select] if port == 0x253B else 255)
    paging.disable_book()
    position = snapshot(chess.Board(vectors.AFTER_E4))
    cpu.set_memory_block(bridge["NETCHESSZX_CHESS_BOARD"], position[:64])
    cpu.set_memory_block(bridge["_side_to_move"], position[64:])
    mem[bridge["_netchesszx_cpu_level"]] = 4  # LEVEL 9 + THINK (default ON)
    start_frames = 65532
    struct.pack_into("<H", mem, 0x5C78, start_frames)
    code = (
        bytes(paging.mode)
        + bytes.fromhex("fb cd")
        + struct.pack("<H", sym["_computer_load"])
        + b"\xc3\x00\x41"
    )
    done = 0x4100
    cpu.set_memory_block(0x4000, code)
    all_traps = set(paging.nextregs)
    for addr in all_traps:
        cpu.set_breakpoint(addr)
    cpu.set_breakpoint(done)

    def run_until(stop_cond, budget_t=5_000_000):
        t = 0
        while not stop_cond():
            before = cpu.frame_tick
            cpu.ticks_to_stop = 20000
            cpu.run()
            t += (cpu.frame_tick - before) % 100000
            assert t < budget_t, (hex(cpu.pc), paging.registers)
            if cpu.pc in all_traps:
                if not paging.nextreg():
                    cpu.step_over_breakpoint()
            elif cpu.pc == 0x8023 and paging.registers[0x54] != 104:
                cpu.step_over_breakpoint()
        return t

    cpu.pc, cpu.sp, cpu.iy = 0x4000, paging.sp, 0x5C3A
    run_until(lambda: cpu.pc == done)
    assert cpu.l == 1
    cpu.set_breakpoint(0x8023)

    # Start THINK reply via computer_gate -> slice into driver -> wait until MMU4 = 104 reaches nn_eval_vec (0x8023).
    call_reply = (
        bytes.fromhex("fb 2e") + bytes((sym["think_reply"] & 255,))
        + bytes.fromhex("cd") + struct.pack("<H", sym["computer_gate"])
        + bytes.fromhex("2e") + bytes((sym["think_slice"] & 255,))
        + bytes.fromhex("cd") + struct.pack("<H", sym["computer_gate"])
        + b"\x00"
    )
    reply_done = 0x4200 + len(call_reply) - 1
    cpu.set_breakpoint(reply_done)
    cpu.set_memory_block(0x4200, call_reply)
    cpu.pc = 0x4200
    run_until(lambda: cpu.pc == 0x8023 and paging.registers[0x54] == 104)
    cpu.clear_breakpoint(0x8023)
    # Advance a bit inside nn_eval while MMU4=104 and EI is enabled, then inject one IM2 tick.
    step_t = 0
    while step_t < 200 or not cpu.iff1:
        before = cpu.frame_tick
        cpu.ticks_to_stop = 100
        cpu.run()
        step_t += (cpu.frame_tick - before) % 100000
        if cpu.pc in all_traps:
            if not paging.nextreg():
                cpu.step_over_breakpoint()
        assert step_t < 100000 and paging.registers[0x54] == 104
    assert cpu.on_handle_active_int(), "expected IM2 acceptance inside nn_eval"

    # Let nn_isr record nn_irq_flag, finish nn_eval, restore MMU6/7/4, and pause via think_nn_defer.
    run_until(lambda: cpu.pc == reply_done)
    (hit_frames,) = struct.unpack_from("<H", mem, 0x5C78)
    assert hit_frames == (start_frames + 1) & 0xFFFF, (hit_frames, start_frames)
    assert mem[bridge["ponder_state"]] == 3
    assert paging.registers[0x54] == 4 and paging.registers[0x56] == 0 and paging.registers[0x57] == 1

    # Resume and finish search for the predicted position.
    ws = sym["_app_workspace"]
    mem[ws : ws + 67] = position
    call_search = (
        bytes.fromhex("21") + struct.pack("<H", ws)
        + bytes.fromhex("cd") + struct.pack("<H", sym["_computer_search"])
        + b"\x00"
    )
    search_done = 0x4300 + len(call_search) - 1
    cpu.set_breakpoint(search_done)
    cpu.set_memory_block(0x4300, call_search)
    cpu.pc = 0x4300
    run_until(lambda: cpu.pc == search_done)
    assert cpu.l == 3
    mv = bytes(mem[ws : ws + 6]).split(b"\0")[0].decode("ascii")
    assert chess.Board(vectors.AFTER_E4).parse_uci(mv) in chess.Board(vectors.AFTER_E4).legal_moves
    paging.idle()
    print(f"[OK] Next NN32 mid-kernel IM2 -> think_nn_defer -> pause/resume clean (move {mv})")


def run(scratch):
    global ROOT_BUILD
    targets = {t.__name__.lower(): t for t in (Classic, Spectranext, Next)}
    addresses = {"spectranext": SPECTRANEXT, "next": NEXT}
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("build", type=Path)
    parser.add_argument("release", type=Path)
    parser.add_argument("--targets", nargs="+", choices=targets, default=list(targets))
    parser.add_argument("--candidate", action="store_true")
    args = parser.parse_args()
    ROOT_BUILD, release = args.build, args.release
    image, text = assemble(candidate=args.candidate)
    print(f"CX5 reference SHA-256 {hashlib.sha256(image).hexdigest()}", flush=True)
    scratch.write_bytes(image)
    reference = Z80Engine(scratch)
    check_clock(reference, map_symbols(text))
    for name in args.targets:
        target = targets[name]
        print(target.__name__, flush=True)
        spxn_expected_net = None
        if target is Classic:
            _, target_text = classic()
        elif target is Spectranext:
            _, spxn_expected_net, target_text = shatranj_spectranext_net()
        else:
            _, target_text = assemble(addresses[name], candidate=args.candidate)
        symbols = map_symbols(target_text)
        bridge = check_bridge(name, symbols)
        packed = engine_image(target, release)
        expected = target_image(name, image)
        kpk = None
        nn32 = None
        if target is Next:
            expected = next_think(expected, (ROOT_BUILD / "nex/think_page.bin").read_bytes())
            nex = (release / "Next/SHATRANJ.nex").read_bytes()
            kpk = nex_bank_slice(nex, COMPUTER_KPK_BANK, 2)[: 3 * 8192]
            nn_ref_pages, _, _ = default_nn32()
            nn32 = nex_nn32_pages(nex, nn_ref_pages)
        if target is Spectranext:
            expected = spectranext_think(
                expected, (ROOT_BUILD / "spectranext/think_spxn_page.bin").read_bytes()
            )
            cpu_io_path = ROOT_BUILD / "spectranext/spxn_cpu_io.bin"
            if cpu_io_path.is_file():
                cpu_io = cpu_io_path.read_bytes()
                io_off = len(expected) - SPXN_ROWS_SIZE + SPXN_CPU_IO_AT
                expected = expected[:io_off] + cpu_io + expected[io_off + len(cpu_io) :]
            atlas = (release / "Spectranext/SHATRANJ.OVL").read_bytes()
            expected = expected[:-4] + atlas[FINGERPRINT_OFFSET:HEADER_LEN]
            spxn_net_file = (release / "Spectranext/SHATRANJ.NET").read_bytes()
            assert spxn_net_file == spxn_expected_net, (
                f"spectranext: stale SHATRANJ.NET ({len(spxn_net_file)} vs {len(spxn_expected_net)})"
            )
        if target is Classic:
            classic_dat = classic_dat_bytes(release)
            assert classic_dat[9216:12288] == (ROOT_BUILD / "help_pack.bin").read_bytes()
            classic_tail = (
                (ROOT_BUILD / "think_classic_page.bin").read_bytes()
                + (ROOT_BUILD / "opening_book.bin").read_bytes()
                + (ROOT_BUILD / "book_classic_page.bin").read_bytes()
                + (ROOT_BUILD / "net_classic_page.bin").read_bytes()
                + (ROOT_BUILD / "cx5_classic_relac.bin").read_bytes()
            )
            assert classic_dat[12288 + CLASSIC_SIZE : 12288 + CLASSIC_SIZE + len(classic_tail)] == classic_tail
            classic_upd = (ROOT_BUILD / "classic_updater.bin").read_bytes()
            assert classic_dat[0x8300 : 0x8300 + len(classic_upd)] == classic_upd
            classic_net_cfg = (ROOT_BUILD / "net_cfg_classic_page.bin").read_bytes()
            assert len(classic_net_cfg) == 512
            assert classic_dat[0xA800 : 0xA800 + 512] == classic_net_cfg
        assert packed == expected, f"{name}: stale CX5 image, run make engine-check SPXN_DIR=..."
        scratch.write_bytes(packed)
        if target is Spectranext:
            Spectranext.net = spxn_expected_net
            engine = SpxnNetEngine(packed, guard=True, net=None, bridge=bridge)
            spxn_netted = SpxnNetEngine(packed, guard=True, net=Spectranext.net, bridge=bridge)
            spxn_netted_p5 = SpxnNetEngine(
                patch_spxn_params(packed, bridge, 5), guard=True, net=Spectranext.net, bridge=bridge
            )
        else:
            # Classic's banks 5..10 are blank without embedded nets.
            engine = Z80Engine(scratch, guard=True, kpk=kpk, nn32=nn32, net=bytes(49152) if target is Classic else None)
        check_raise(engine, symbols)
        if target in (Classic, Next):
            check_early_hit(target, engine, symbols, bridge)
        if target is Next:
            check_next_features(scratch, symbols, kpk, nn32)
            check_next_nn32_defer(release, bridge, kpk, nn32)
            check_engine(engine, reference, skip_kpk_parity=True, skip_eval_parity=True)
        elif target is Classic:  # its margins are the net's own, also when it plays with the tables
            Classic.tap = (release / "SHATRANJ.tap").read_bytes()
            Classic.net = classic_net_bytes(release)
            netted = Z80Engine(packed, guard=True, net=Classic.net)
            netted_p5 = Z80Engine(patch_classic_params(packed, 5), guard=True, net=Classic.net)
            check_engine(engine, reference, skip_eval_parity=True)
            check_engine(netted, reference, skip_eval_parity=True)
            check_nets(release, netted, engine)
        else:
            check_engine(engine, reference, skip_eval_parity=True)
            check_engine(spxn_netted, reference, skip_eval_parity=True)
            check_spectranext_cx12(release, bridge, symbols, packed, Spectranext.net, engine)
        check_opening_book(target, release)
        for ending in (False, True):
            for black in (False, True):
                play(target, release, black, ending)
        play(target, release, True, interrupt=True, no_book=True)
        if target is Classic:  # without nets in the TAP, with THINK too
            Classic.tap, saved_tap = Classic.tap[:NET_BASE], Classic.tap
            Classic.net, nets = None, Classic.net
            check_think(target, release, engine)
            play(target, release, True, no_book=True)
            Classic.tap, Classic.net = saved_tap, nets
        elif target is Spectranext:  # without SHATRANJ.NET on slot 0, with THINK too
            saved_spxn_net = Spectranext.net
            Spectranext.net = None
            check_think(target, release, engine)
            play(target, release, True, no_book=True)
            Spectranext.net = saved_spxn_net
    if "spectranext" in args.targets:
        check_borrowed_pages(release)
    for name in args.targets:
        target = targets[name]
        print(f"{target.__name__} THINK", flush=True)
        judge = {
            Next: True,
            Classic: netted_p5 if target is Classic else None,
            Spectranext: spxn_netted_p5 if target is Spectranext else None,
        }.get(target, reference)
        play(target, release, True, think=True, level=5, book_think=True)
        play(target, release, True, think=judge, restart=True)
        if target is Classic:
            play(target, release, True, level=9, no_book=True)
            play(target, release, True, nmi="search", no_book=True)
            play(target, release, True, nmi="relac", no_book=True)
            play(target, release, True, nmi="idle", no_book=True)
            for phase in ("guess", "reply", "wait", "switch"):
                play(target, release, True, think=True, restart=True, level=5, no_book=True, nmi=phase)
        play(target, release, False, think=True, level=4, load_cpu=True)
        for refresh in ((4, 0) if target is Next else (0,)):
            Next.refresh = refresh
            check_think(target, release, judge)
            check_think_timed(target, release)
        Next.refresh = 0


def net_roots():
    """Positions on both sides of every limit of the 7-slot CX1.2 choice, with and without queens."""
    for queens in ("Qq", "Q", "q", ""):
        for count in (32, 29, 28, 25, 24, 17, 16, 8, 7, 3):
            board = chess.Board()
            gone = [sq for sq in (chess.D1, chess.D8) if board.piece_at(sq).symbol() not in queens]
            # Pawns, minor pieces and rooks of both sides in turn.
            gone += [f + 8 * r for f in range(8) for r in (1, 6)]
            gone += [f + 8 * r for f in (1, 6, 2, 5, 0, 7) for r in (0, 7)]
            for square in gone[: 32 - count]:
                board.remove_piece_at(square)
            board.castling_rights = 0
            if len(board.piece_map()) == count and board.is_valid():
                slot = 6 if count < 8 else (5 if count > 28 else 4 if count > 24 else 2 * (count > 16) + (not queens))
                yield board, slot


def check_nets(release, netted, tables):
    """The bridge puts each root's net in banks 5..8, reads the card only then, and plays with the tables without it."""
    full_tap, nets, done = Classic.tap, Classic.net, 0x4000
    sym = parse_map(ROOT_BUILD / "SHATRANJ.map")

    def start():
        cpu = z80.Z80Machine()
        cpu.set_memory_block(sym["__CODE_head"], (ROOT_BUILD / "SHATRANJ_CODE.bin").read_bytes())
        paging = Classic(cpu, sym, release)
        guard_writes(cpu, "Classic", paging.engine_mapped, sym["_app_workspace"])
        traps = {**paging.traps, sym["ovl_dat_read"]: "dat", sym["computer_level_store"]: "noise_off"}
        for address in (done, *traps):
            cpu.set_breakpoint(address)
        cpu.set_input_callback(lambda port: 255)
        cpu.memory[sym["_netchesszx_cpu_level"]] = 9  # LEVEL 4, three plies, as Z80Engine's below

        def call(name, hl=0):
            cpu.sp, cpu.pc, cpu.hl = 0xFDF0, sym[name], hl
            cpu.ix, cpu.iy = 0x1234, 0x5C3A
            struct.pack_into("<H", cpu.memory, cpu.sp, done)
            paging.calls.clear()
            for _ in range(5000):
                cpu.ticks_to_stop = FRAME
                cpu.run()
                if cpu.pc == done:
                    break
                action = traps.get(cpu.pc)
                if action is None:
                    continue
                if action == "noise_off" or paging.engine_mapped():
                    if action == "noise_off" and paging.think_mapped():
                        cpu.bc &= 0xFF00
                    cpu.step_over_breakpoint()
                    continue
                (ret,) = struct.unpack_from("<H", cpu.memory, cpu.sp)
                cpu.sp += 2
                if action == "dat":
                    cpu.memory[cpu.de : cpu.de + cpu.bc] = paging.dat[cpu.hl : cpu.hl + cpu.bc]
                    cpu.f &= 254
                else:
                    action()
                cpu.pc = ret
            assert cpu.pc == done, hex(cpu.pc)
            assert (cpu.sp, cpu.ix, cpu.iy) == (0xFDF2, 0x1234, 0x5C3A), (hex(cpu.sp), hex(cpu.ix), hex(cpu.iy))
            assert not paging.bank and paging.offset is None, "CONMEM or SHATRANJ.TAP left open"
            return cpu.l

        def search(board):
            at = sym["_app_workspace"]
            cpu.memory[at : at + 67] = snapshot(board)
            assert call("_computer_search", at) == 3
            return bytes(cpu.memory[at : at + 6]).split(b"\0")[0].decode(), bytes(cpu.memory[at + 6 : at + 8])

        assert call("_computer_load") == 1
        assert not paging.calls, "the net waits for the first search"
        return cpu, paging, call, search

    think_clock = parse_map(ROOT_BUILD / "think_classic_page.map")["classic_level_frames"]
    def clock_table(cpu):
        return struct.unpack_from("<5H", cpu.memory, think_clock)

    # Confirm base computer.bin holds exact default row 7 at all 20 patch sites.
    for addr, col, fn in CLASSIC_PARAM_SITES:
        off = (addr - 0x2000) if addr < 0x4000 else (8192 + addr - 0x9000)
        want = fn(CLASSIC_PHASE_PARAMS[7][col])
        assert netted.image[off] == want, (hex(addr), netted.image[off], want)

    def assert_params(cpu, paging, row):
        vals = CLASSIC_PHASE_PARAMS[row]
        for addr, col, fn in CLASSIC_PARAM_SITES:
            got = paging.banks[14][addr - 0x2000] if addr < 0x4000 else cpu.memory[addr]
            want = fn(vals[col])
            assert got == want, (row, hex(addr), got, want)

    net_engines = {
        k: Z80Engine(patch_classic_params(netted.image, k), guard=True, net=(nets if k < 6 else bytes(49152)))
        for k in range(7)
    }

    def expect(engine, board):
        engine.reset()
        engine.execute(snapshot(board), 2_000_000_000, 3)
        return engine.move, struct.pack("<h", engine.score)

    def loaded(paging, net):
        want = nets[32768 * net : 32768 * (net + 1)]
        got = b"".join(paging.banks[bank] for bank in range(5, 9))
        # The engine keeps the root's sums and its patched operands in the banks.
        same = sum(a == b for a, b in zip(got, want))
        assert same > 32768 * 9 // 10 and all(got[at : at + 4] == want[at : at + 4] for at in range(0x1890, 32768, 8192)), (net, same)

    reload = [0x9A, 0x9F, *[0x9D] * 8, 0x9B]
    roots, seen, changed = list(net_roots()), set(), 0
    for board, slot in roots:
        cpu, paging, call, search = start()
        assert clock_table(cpu) == CLASSIC_FRAMES, "cold image must keep fallback 510"
        assert_params(cpu, paging, 7)
        assert search(board) == expect(net_engines[slot], board), board.fen()
        assert paging.calls == (reload if slot < 6 else []), (board.fen(), slot, [hex(c) for c in paging.calls])
        assert clock_table(cpu) == CLASSIC_PHASE_FRAMES[slot], (slot, clock_table(cpu))
        assert_params(cpu, paging, slot)
        if slot < 6:
            loaded(paging, slot)
            changed += expect(tables, board) != expect(net_engines[slot], board)
        seen.add(slot)
        search(board)
        assert not paging.calls, "the same slot was read again"
    assert seen == set(range(7)) and changed > sum(s < 6 for _, s in roots) // 2, (seen, changed)

    # One game through all 7 slots: only a change to a net slot (0..5) reads the card; slot 6 skips SD.
    cpu, paging, call, search = start()
    last = None
    for board, slot in roots:
        search(board)
        want_calls = [] if (slot == last or slot == 6) else reload
        assert paging.calls == want_calls, (board.fen(), slot, last, paging.calls)
        assert clock_table(cpu) == CLASSIC_PHASE_FRAMES[slot], (slot, clock_table(cpu))
        assert_params(cpu, paging, slot)
        if slot < 6:
            loaded(paging, slot)
        last = slot
    # esxDOS's menu writes over the banks: any lost mark reloads the active net (0..5).
    net_board, net_slot = next((b, s) for b, s in roots if s == 0)
    search(net_board)
    for bank in range(5, 9):
        paging.banks[bank][:] = b"\xa5" * 8192
        search(net_board)
        assert paging.calls == reload, (bank, paging.calls)
        assert clock_table(cpu) == CLASSIC_PHASE_FRAMES[net_slot], (bank, clock_table(cpu))
        assert_params(cpu, paging, net_slot)
        loaded(paging, net_slot)
    # Read error during an active phase switch must revert both clock (510) and all 20 params (row 7).
    p2_board, p2_net = next((b, n) for b, n in roots if n == 2)
    p0_board, _ = next((b, n) for b, n in roots if n == 0)
    search(p2_board)
    assert clock_table(cpu) == CLASSIC_PHASE_FRAMES[2]
    assert_params(cpu, paging, p2_net)
    Classic.net_error = (0x9D, 3)
    assert search(p0_board) == expect(tables, p0_board), "phase-switch read error fallback"
    assert cpu.memory[sym["computer_net_phase"]] == 0xFE
    assert clock_table(cpu) == CLASSIC_FRAMES, ("read error did not restore 510", clock_table(cpu))
    assert_params(cpu, paging, 7)
    Classic.net_error = None
    assert call("_computer_unload") == 1

    # A missing, truncated, or corrupted single TAP: the tables play, and the card is not read again.
    board, net = roots[0]
    assert net < 6
    net_off = NET_BASE + net * NET_STRIDE
    bad = bytearray(full_tap)
    bad[net_off + 8192 * 3 + 0x1892] ^= 1
    for case, tap_data, error in (
        ("missing", None, None),
        ("empty", b"", None),
        ("no-net", full_tap[:NET_BASE], None),
        ("short", full_tap[: net_off + NET_SIZE - 1], None),
        ("old", bytes(bad), None),
        ("seek", full_tap, (0x9F, 1)),
        *((f"read {n}", full_tap, (0x9D, n)) for n in (1, 2, 5, 8)),
    ):
        Classic.tap, Classic.net_error = tap_data, error
        cpu, paging, call, search = start()
        assert search(board) == expect(tables, board), case
        assert clock_table(cpu) == CLASSIC_FRAMES, (case, clock_table(cpu))
        assert_params(cpu, paging, 7)
        assert paging.calls and paging.calls[-1] == (0x9A if tap_data is None else 0x9B), (case, paging.calls)
        search(roots[-1][0])
        assert not paging.calls, (case, "the card was read again")
        Classic.tap, Classic.net_error = full_tap, None
        assert call("_computer_unload") == 1 and call("_computer_load") == 1
        assert search(board) == expect(net_engines[net], board), (case, "GAME: CPU again finds the file")
        assert clock_table(cpu) == CLASSIC_PHASE_FRAMES[net], (case, clock_table(cpu))
        assert_params(cpu, paging, net)
    print(f"[OK] Classic CX1.2 nets, 7-slot clock & 20-site params: {len(roots)} roots, changes, slot-6 skip, lost banks, bad files and active-phase revert")


def check_spectranext_cx12(release, bridge, symbols, packed, spxn_nets, tables):
    """Linked Spectranext CX1.2 verification: parity vs Classic, 5-case fallback, IM2/SETPAGE stress, and OVL restore."""
    build = ROOT_BUILD / Spectranext.folder
    sym = parse_map(build / "SHATRANJ.map")
    sym.setdefault("spxn_net_avail", bridge["spxn_net_avail"])
    sym.setdefault("spxn_direct_staged", sym["spxn_net_avail"] + 1)
    sites = spxn_param_sites(bridge)
    done = 0x4000
    real_ovl = (release / "Spectranext/SHATRANJ.OVL").read_bytes()

    # Confirm base Spectranext CX1.2 image holds exact row-7 defaults at all 20 SPSA patch sites.
    for addr, col, fn in sites:
        if 0x2000 <= addr < 0x3000:
            off = addr - 0x2000
        elif 0x1000 <= addr < 0x2000:
            off = 4096 + addr - 0x1000
        else:
            off = 8192 + addr - 0x9000
        want = fn(CLASSIC_PHASE_PARAMS[7][col])
        assert packed[off] == want, (hex(addr), packed[off], want)

    # Confirm Z80 computer_set_level matches SPXN_PHASE_FRAMES / SPXN_FALLBACK_FRAMES for all 8x5 (slot, level) pairs.
    think_bin = (ROOT_BUILD / "spectranext/think_spxn_page.bin").read_bytes()
    lvl_cpu = z80.Z80Machine()
    lvl_cpu.set_memory_block(0x1000, think_bin)
    lvl_cpu.set_memory_block(0x2000, packed[:4096])
    lvl_cpu.memory[bridge["computer_keys"]] = 0
    lvl_cpu.set_breakpoint(done)
    for row, l9_div5 in enumerate(SPXN_L9_DIV5):
        want_row = SPXN_PHASE_FRAMES[row] if row < 7 else SPXN_FALLBACK_FRAMES
        lvl_cpu.memory[bridge["spxn_cur_l9"]] = l9_div5
        for idx, want_frames in enumerate(want_row):
            lvl_cpu.memory[bridge["_netchesszx_cpu_level"]] = idx
            lvl_cpu.sp = 0xFDF0
            struct.pack_into("<H", lvl_cpu.memory, lvl_cpu.sp, done)
            lvl_cpu.pc = bridge["computer_set_level"]
            lvl_cpu.ticks_to_stop = 5000
            lvl_cpu.run()
            assert lvl_cpu.pc == done, (row, idx, hex(lvl_cpu.pc))
            got_frames = struct.unpack_from("<H", lvl_cpu.memory, 0x2006)[0]
            assert got_frames == want_frames, (row, idx + 5, got_frames, want_frames)

    def assert_params(cpu, paging, row):
        vals = CLASSIC_PHASE_PARAMS[row]
        for addr, col, fn in sites:
            if 0x2000 <= addr < 0x3000:
                got = paging.pages[paging.eng_p0][addr - 0x2000]
            elif 0x1000 <= addr < 0x2000:
                got = paging.pages[paging.eng_p1][addr - 0x1000]
            else:
                got = cpu.memory[addr]
            want = fn(vals[col])
            assert got == want, (row, hex(addr), got, want)

    def start(extra_free_pages=3, slot0_files=None, *, noise_off=True, level_byte=9,
              enable_im2=False, inject_im2=False, stub_think=False,
              launch_slot=0, remote_files=None):
        cpu = z80.Z80Machine()
        mem = cpu.memory
        cpu.set_memory_block(sym["__CODE_head"], (build / "SHATRANJ_CODE.bin").read_bytes())
        cold_ram = bytes(mem[0x9000:0xB000])
        paging = Spectranext(
            cpu, sym, release, extra_free_pages=extra_free_pages, slot0_files=slot0_files,
            launch_slot=launch_slot, remote_files=remote_files,
        )
        spxn_guard_writes(cpu, paging, sym["_app_workspace"])
        mem[sym["ovl_spxn_pages_ready"]] = 1
        mem[sym["_netchesszx_cpu_level"]] = level_byte
        if stub_think:
            for stub_name in (
                "_spectrum_net_runtime_wait_frame_plain",
                "spectrum_spxn_frame_woke",
                "_spectrum_gui_tick",
            ):
                if stub_name in sym:
                    mem[sym[stub_name]] = 0xC9
        traps = {**paging.traps, sym["ovl_dat_read"]: "dat"}
        if noise_off:
            traps[sym["computer_level_store"]] = "noise_off"
        # Optional deliberate IM2 breakpoints at SETPAGEA/B OUT and nnc_bank.inc.
        im2_stats = {
            "rom_in": 0,
            "rom_out": 0,
            "setpage_a": 0,
            "setpage_b": 0,
            "nnc_bank": 0,
        }
        inj_pcs = {}
        if inject_im2:
            inj_pcs = {
                "a": (0x0F61, "inj_setpage_a"),  # OUT ($003B),A right after LD ($3F06),A
                "b": (0x0F6C, "inj_setpage_b"),  # OUT ($013B),A right after LD ($3F07),A
                "nnc": (symbols["nnc_quiet"], "inj_nnc_bank"),  # hot nnc_bank.inc loop in Page B
            }
        for addr in (done, *traps):
            cpu.set_breakpoint(addr)
        keys_held = {"break": False}

        def read_port(port):
            if keys_held["break"] and paging.engine_mapped() and port in (0xFEFE, 0x7FFE):
                return 254
            return 255

        cpu.set_input_callback(read_port)
        cpu._Z80State__int_mode[0] = 1
        cpu.iff1 = True
        cpu.iy = 0x5C3A

        def deliver_int():
            before_rom = paging.rom
            im = cpu._Z80State__int_mode[0]
            taken = cpu.on_handle_active_int()
            if taken:
                if before_rom:
                    assert im == 2 and cpu.pc == sym["computer_stage"] + 0x6E, (
                        f"ROM-in INT jumped to {cpu.pc:#06x} (IM={im})"
                    )
                    im2_stats["rom_in"] += 1
                else:
                    assert cpu.pc == 0x0038, f"ROM-out INT jumped to {cpu.pc:#06x}"
                    im2_stats["rom_out"] += 1
            return taken

        def call(addr_or_name, hl=0, *, max_frames=8000, extra_traps=None, check_regs=True,
                 inj_budget=None):
            addr = sym[addr_or_name] if isinstance(addr_or_name, str) else addr_or_name
            added = []
            if extra_traps:
                for t_addr, fn in extra_traps.items():
                    if t_addr not in traps:
                        cpu.set_breakpoint(t_addr)
                        added.append(t_addr)
            if inj_budget is None:
                inj_rem = {"a": 4, "b": 4, "nnc": 4} if inject_im2 else {"a": 0, "b": 0, "nnc": 0}
            else:
                inj_rem = dict(inj_budget)
            active_inj = {}
            for key, (ipc, iname) in inj_pcs.items():
                if inj_rem.get(key, 0) > 0:
                    active_inj[ipc] = (key, iname)
                    cpu.set_breakpoint(ipc)
            cpu.sp, cpu.pc, cpu.hl = 0xFDF0, addr, hl
            cpu.ix, cpu.iy = 0x1234, 0x5C3A
            struct.pack_into("<H", mem, cpu.sp, done)
            paging.xfs_log.clear()
            elapsed = 0
            tick = FRAME
            limit_t = max_frames * FRAME
            try:
                while elapsed < limit_t:
                    before = cpu.frame_tick
                    cpu.ticks_to_stop = max(1, min(FRAME, tick - elapsed)) if enable_im2 else FRAME
                    cpu.run()
                    elapsed += (cpu.frame_tick - before) % 100000
                    if cpu.pc == done:
                        break
                    if extra_traps and cpu.pc in extra_traps:
                        (ret,) = struct.unpack_from("<H", mem, cpu.sp)
                        cpu.sp += 2
                        extra_traps[cpu.pc]()
                        cpu.pc = ret
                        continue
                    if cpu.pc in active_inj:
                        key, iname = active_inj[cpu.pc]
                        ok_cond = paging.rom and cpu.iff1 and (
                            key != "nnc" or paging.windows["b"] in paging.net_pages_set()
                        )
                        if ok_cond and inj_rem[key] > 0:
                            inj_rem[key] -= 1
                            assert deliver_int(), f"expected IM2 at {iname}"
                            stat_key = {"a": "setpage_a", "b": "setpage_b", "nnc": "nnc_bank"}[key]
                            im2_stats[stat_key] += 1
                            if inj_rem[key] == 0:
                                ipc = inj_pcs[key][0]
                                del active_inj[ipc]
                                cpu.clear_breakpoint(ipc)
                        else:
                            cpu.step_over_breakpoint()
                        continue
                    action = traps.get(cpu.pc)
                    if action == "noise_off":
                        if paging.think_mapped():
                            cpu.bc &= 0xFF00
                        cpu.step_over_breakpoint()
                        continue
                    if action is not None:
                        if action == "dat" and paging.engine_mapped():
                            cpu.step_over_breakpoint()
                            continue
                        (ret,) = struct.unpack_from("<H", mem, cpu.sp)
                        cpu.sp += 2
                        if action == "dat":
                            data = paging.dat[cpu.hl : cpu.hl + cpu.bc]
                            assert len(data) == cpu.bc, (hex(cpu.hl), cpu.bc)
                            mem[cpu.de : cpu.de + cpu.bc] = data
                            cpu.f &= 254
                        else:
                            action()
                        cpu.pc = ret
                        continue
                    if enable_im2 and elapsed >= tick:
                        steps = 0
                        while elapsed < tick + 32 and cpu.pc != done and cpu.pc not in traps and cpu.pc not in active_inj:
                            steps += 1
                            assert steps < 128, hex(cpu.pc)
                            b2 = cpu.frame_tick
                            taken = deliver_int()
                            if not taken:
                                cpu.ticks_to_stop = 1
                                cpu.run()
                            elapsed += (cpu.frame_tick - b2) % 100000
                            if taken:
                                break
                        tick += FRAME
                assert cpu.pc == done, (addr_or_name, hex(cpu.pc), hex(cpu.sp))
                if check_regs:
                    assert (cpu.sp, cpu.iy) == (0xFDF2, 0x5C3A), (
                        addr_or_name, hex(cpu.sp), hex(cpu.iy)
                    )
                paging.idle()
                assert not paging.handles, f"leaked XFS handle after {addr_or_name}: {paging.handles}"
                return cpu.l
            finally:
                for ipc in list(active_inj):
                    cpu.clear_breakpoint(ipc)
                for t_addr in added:
                    cpu.clear_breakpoint(t_addr)

        def search(board, *, allow_break=False):
            at = sym["_app_workspace"]
            mem[at : at + 67] = snapshot(board)
            paging.disable_book()
            assert call("_computer_search", at) == 3
            mv = bytes(mem[at : at + 6]).split(b"\0")[0].decode("ascii")
            sc = bytes(mem[at + 6 : at + 8])
            if not allow_break:
                assert board.parse_uci(mv) in board.legal_moves, (board.fen(), mv)
            return mv, sc

        return cpu, mem, cold_ram, paging, call, search, im2_stats, keys_held

    def expect(engine, board):
        engine.reset()
        engine.execute(snapshot(board), 2_000_000_000, 3)
        return engine.move, struct.pack("<h", engine.score)

    def net_reads_for(xfs_log, filename):
        return [ev for ev in xfs_log if ev[1] == filename]

    # === SUITE A: Bit-exact Z80 search parity vs Classic CX1.2 across all 7 slots ===
    classic_packed, classic_nets, _ = shatranj_classic_net()
    classic_engines = {
        k: Z80Engine(
            patch_classic_params(classic_packed, k),
            guard=True,
            net=(classic_nets if k < 6 else bytes(49152)),
        )
        for k in range(7)
    }
    spxn_engines = {
        k: SpxnNetEngine(
            patch_spxn_params(packed, bridge, k),
            guard=True,
            net=(spxn_nets if k < 6 else None),
            bridge=bridge,
        )
        for k in range(7)
    }
    roots = list(net_roots())
    seen_slots, changed_vs_tables = set(), 0
    for board, slot in roots:
        cpu, mem, cold_ram, paging, call, search, _, _ = start()
        call("_computer_probe_net")
        assert mem[sym["spxn_net_avail"]] == 1
        assert call("_computer_load") == 1
        assert len(paging.reserved_dyn) == 3 and mem[sym["computer_dyn_count"]] == 3
        assert len(set(paging.reserved_dyn)) == 3
        assert not (set(paging.reserved_dyn) & set(range(paging.base_page, paging.base_page + paging.page_count)))
        assert mem[bridge["spxn_cur_l9"]] == SPXN_L9_DIV5[7]
        assert_params(cpu, paging, 7)
        assert not net_reads_for(paging.xfs_log, "SHATRANJ.NET"), "net must load lazily on first search"

        got = search(board)
        want_classic = expect(classic_engines[slot], board)
        want_spxn = expect(spxn_engines[slot], board)
        assert got == want_classic == want_spxn, (board.fen(), slot, got, want_classic, want_spxn)
        assert mem[bridge["spxn_cur_l9"]] == SPXN_L9_DIV5[slot], (slot, mem[bridge["spxn_cur_l9"]])
        assert_params(cpu, paging, slot)
        net_evs = net_reads_for(paging.xfs_log, "SHATRANJ.NET")
        if slot < 6:
            assert sum(ev[2] for ev in net_evs if ev[0] == "READ") == SPXN_NET_SIZE, net_evs
            assert net_evs[0][0] == "OPEN" and net_evs[-1][0] == "CLOSE", net_evs
            assert mem[sym["computer_ovl_borrowed"]] == 0x3F
            changed_vs_tables += expect(tables, board) != want_classic
        else:
            assert not net_evs, (slot, net_evs)
            assert mem[sym["computer_ovl_borrowed"]] == 0
        seen_slots.add(slot)

        # Repeat same slot: 0 XFS reads of SHATRANJ.NET and bit-exact warm repeat vs Classic.
        classic_engines[slot].execute(snapshot(board), 2_000_000_000, 3)
        want_classic_warm = (classic_engines[slot].move, struct.pack("<h", classic_engines[slot].score))
        assert search(board) == want_classic_warm, (board.fen(), slot)
        assert not net_reads_for(paging.xfs_log, "SHATRANJ.NET"), "repeat slot re-read SHATRANJ.NET"
        assert call("_computer_unload") == 1
        assert bytes(mem[0x9000:0xB000]) == cold_ram
        paging.left()
    assert seen_slots == set(range(7)) and changed_vs_tables > sum(s < 6 for _, s in roots) // 2, (
        seen_slots, changed_vs_tables
    )

    # Continuous multi-slot game: reads SHATRANJ.NET only on phase switch to 0..5, skips slot 6.
    cpu, mem, cold_ram, paging, call, search, _, _ = start()
    call("_computer_probe_net")
    assert mem[sym["spxn_net_avail"]] == 1 and call("_computer_load") == 1
    last_slot = None
    for board, slot in roots:
        search(board)
        net_evs = net_reads_for(paging.xfs_log, "SHATRANJ.NET")
        if slot == 6 or slot == last_slot:
            assert not net_evs, (board.fen(), slot, last_slot, net_evs)
        else:
            assert sum(ev[2] for ev in net_evs if ev[0] == "READ") == SPXN_NET_SIZE, net_evs
        assert mem[bridge["spxn_cur_l9"]] == SPXN_L9_DIV5[slot]
        assert_params(cpu, paging, slot)
        last_slot = slot
    assert call("_computer_unload") == 1
    assert bytes(mem[0x9000:0xB000]) == cold_ram
    paging.left()
    print(f"[OK] Spectranext CX1.2 Suite A: {len(roots)}/{len(roots)} roots bit-exact vs Classic, 20 sites, 7 clocks, lazy XFS")

    # === SUITE B: Complete 5-case fallback matrix & dynamic CORE (0x5BFC) ===
    b_net0, _ = next((b, s) for b, s in roots if s == 0)
    b_net2, _ = next((b, s) for b, s in roots if s == 2)
    b_net4, _ = next((b, s) for b, s in roots if s == 4)

    # Build Classic "C8" (0x20) and 0x10-relocated "C8" (S8->C8) bad SHATRANJ.NET variants.
    spxn_c8_mark = bytearray(spxn_nets)
    for net_i in range(SPXN_NET_COUNT):
        for bank_j in range(4):
            off = net_i * SPXN_NET_SIZE + bank_j * 8192 + 0x1892
            assert spxn_c8_mark[off : off + 2] == b"S8"
            spxn_c8_mark[off : off + 2] = b"C8"
    bad_ovl_fp = bytearray(real_ovl)
    bad_ovl_fp[124] ^= 0xFF

    # Cases 1, 2 (truncated + Classic C8 + reloc C8), 3 (missing OVL + bad OVL fingerprint).
    probe_fail_cases = (
        ("missing-NET", {"SHATRANJ.OVL": real_ovl}),
        ("short-NET", {"SHATRANJ.OVL": real_ovl, "SHATRANJ.NET": spxn_nets[:-1]}),
        ("classic-C8-NET", {"SHATRANJ.OVL": real_ovl, "SHATRANJ.NET": classic_nets}),
        ("reloc-C8-NET", {"SHATRANJ.OVL": real_ovl, "SHATRANJ.NET": bytes(spxn_c8_mark)}),
        ("missing-OVL", {"SHATRANJ.NET": spxn_nets}),
        ("bad-OVL-fp", {"SHATRANJ.OVL": bytes(bad_ovl_fp), "SHATRANJ.NET": spxn_nets}),
    )
    for label, files in probe_fail_cases:
        cpu, mem, cold_ram, paging, call, search, _, _ = start(slot0_files=files)
        call("_computer_probe_net")
        assert mem[sym["spxn_net_avail"]] == 0, label
        if label in ("missing-OVL", "bad-OVL-fp"):
            assert not net_reads_for(paging.xfs_log, "SHATRANJ.NET"), (label, paging.xfs_log)
        assert call("_computer_load") == 1, label
        assert not paging.reserved_dyn and mem[sym["computer_dyn_count"]] == 0, label
        assert mem[sym["computer_net_phase"]] == 0xFE, label
        assert search(b_net2) == expect(tables, b_net2), label
        assert not net_reads_for(paging.xfs_log, "SHATRANJ.NET"), label
        assert mem[bridge["spxn_cur_l9"]] == SPXN_L9_DIV5[7], label
        assert_params(cpu, paging, 7)
        assert mem[sym["computer_ovl_borrowed"]] == 0, label
        assert call("_computer_unload") == 1, label
        assert bytes(mem[0x9000:0xB000]) == cold_ram
        paging.left()

    # Case 4: <3 free RESERVEPAGE pages (2, 1, 0) at _computer_load -> clean FREEPAGE rollback, 0x5BFC=0, latched 0xFE.
    for free_n in (2, 1, 0):
        cpu, mem, cold_ram, paging, call, search, _, _ = start(extra_free_pages=free_n)
        call("_computer_probe_net")
        assert mem[sym["spxn_net_avail"]] == 1
        assert call("_computer_load") == 1, f"load must fall back cleanly with {free_n} free pages"
        assert not paging.reserved_dyn and mem[sym["computer_dyn_count"]] == 0, (free_n, paging.reserved_dyn)
        assert len(paging.free_dyn_pool) == free_n, (free_n, paging.free_dyn_pool)
        assert mem[sym["spxn_net_avail"]] == 0, free_n
        assert mem[sym["computer_net_phase"]] == 0xFE, free_n
        assert search(b_net2) == expect(tables, b_net2), free_n
        assert not net_reads_for(paging.xfs_log, "SHATRANJ.NET"), free_n
        assert mem[bridge["spxn_cur_l9"]] == SPXN_L9_DIV5[7], free_n
        assert_params(cpu, paging, 7)
        assert call("_computer_unload") == 1
        assert bytes(mem[0x9000:0xB000]) == cold_ram
        paging.left()

    # Case 5: Mid-game XFS READ error during phase switch (net 2 -> net 0) flips 0x5BFC 1->0, restores row 7 + 510, latches 0xFE.
    cpu, mem, cold_ram, paging, call, search, _, _ = start()
    call("_computer_probe_net")
    assert mem[sym["spxn_net_avail"]] == 1 and call("_computer_load") == 1
    assert search(b_net2) == expect(classic_engines[2], b_net2)
    assert mem[bridge["spxn_cur_l9"]] == SPXN_L9_DIV5[2]
    assert_params(cpu, paging, 2)
    paging.xfs_counts.clear()
    paging.xfs_fault = ("READ", "SHATRANJ.NET", 3)
    assert search(b_net0) == expect(tables, b_net0), "phase-switch XFS READ error must fall back to tables"
    assert mem[sym["spxn_net_avail"]] == 0, "0x5BFC did not flip 1 -> 0 on read error"
    assert mem[sym["computer_net_phase"]] == 0xFE
    assert mem[bridge["spxn_cur_l9"]] == SPXN_L9_DIV5[7]
    assert_params(cpu, paging, 7)
    paging.xfs_fault = None
    assert search(b_net4) == expect(tables, b_net4)
    assert not net_reads_for(paging.xfs_log, "SHATRANJ.NET"), "latched 0xFE must not re-read SHATRANJ.NET"
    assert call("_computer_unload") == 1
    assert bytes(mem[0x9000:0xB000]) == cold_ram
    paging.left()
    print("[OK] Spectranext CX1.2 Suite B: 5-case fallback matrix (missing/short/C8/OVL/<3-pages/mid-game-err) + 0x5BFC ok")

    # === SUITE C: Active 50 Hz IM2 during SETPAGEA/SETPAGEB & nnc_bank.inc in search & THINK ===
    cpu, mem, cold_ram, paging, call, search, im2_stats, _ = start(
        enable_im2=True, inject_im2=True, stub_think=True, level_byte=9
    )
    call("_computer_probe_net")
    assert mem[sym["spxn_net_avail"]] == 1 and call("_computer_load") == 1
    board_c = chess.Board(vectors.AFTER_E4)
    mv0, sc0 = search(board_c)
    assert (mv0, sc0) == expect(classic_engines[5], board_c), (mv0, sc0)
    assert mem[symbols["nnc_di"]] == 0, mem[symbols["nnc_di"]]
    assert im2_stats["setpage_a"] > 0 and im2_stats["setpage_b"] > 0 and im2_stats["nnc_bank"] > 0, im2_stats
    assert im2_stats["rom_in"] >= 3, im2_stats

    # Now drive THINK (_computer_think -> _computer_wait_frame slices -> _computer_search hit) with mid-SETPAGE IM2!
    board_c.push_uci(mv0)
    saved_snap = snapshot(board_c)

    def sync_board(b):
        snap = snapshot(b)
        mem[bridge["NETCHESSZX_CHESS_BOARD"] : bridge["NETCHESSZX_CHESS_BOARD"] + 64] = snap[:64]
        mem[bridge["_side_to_move"]] = snap[64]
        mem[bridge["_castle_rights"]] = snap[65]
        mem[bridge["_ep_square"]] = snap[66]

    sync_board(board_c)
    undo_stack = []

    def trap_apply():
        # cdecl right-to-left: push hl (undo); push de (move); call -> ret popped, so move is at sp+0.
        mv_ptr = struct.unpack_from("<H", mem, cpu.sp)[0]
        assert mv_ptr == bridge["ponder_move"], hex(mv_ptr)
        mv_str = bytes(mem[mv_ptr : mv_ptr + 6]).split(b"\0")[0].decode("ascii")
        undo_stack.append(board_c.copy())
        board_c.push_uci(mv_str)
        sync_board(board_c)
        cpu.hl = 1

    def trap_undo():
        prev = undo_stack.pop()
        board_c.set_fen(prev.fen())
        sync_board(board_c)

    think_traps = {
        sym["_spectrum_board_apply_trusted_move_with_undo"]: trap_apply,
        sym["_spectrum_board_undo_restore"]: trap_undo,
    }
    before_think_stats = dict(im2_stats)
    # Run THINK slices: finish any 2-ply guess, then inject deliberate IM2 mid-SETPAGEA/B & nnc_quiet during reply!
    think_inj = {"a": 2, "b": 2, "nnc": 2}
    no_inj = {"a": 0, "b": 0, "nnc": 0}
    for _ in range(120):
        call("_computer_think", extra_traps=think_traps, inj_budget=no_inj)
        st = mem[sym["ponder_state"]]
        if st in (1, 3):
            # Inject one targeted micro-race per slice during reply (state 3), then let 50 Hz frames progress.
            if st == 3 and think_inj["a"] > 0:
                slice_inj = {"a": 1, "b": 0, "nnc": 0}
            elif st == 3 and think_inj["b"] > 0:
                slice_inj = {"a": 0, "b": 1, "nnc": 0}
            elif st == 3 and think_inj["nnc"] > 0:
                slice_inj = {"a": 0, "b": 0, "nnc": 1}
            else:
                slice_inj = no_inj
            before_slice = dict(im2_stats)
            call("_computer_wait_frame", extra_traps=think_traps, inj_budget=slice_inj)
            if im2_stats["setpage_a"] > before_slice["setpage_a"]:
                think_inj["a"] -= 1
            if im2_stats["setpage_b"] > before_slice["setpage_b"]:
                think_inj["b"] -= 1
            if im2_stats["nnc_bank"] > before_slice["nnc_bank"]:
                think_inj["nnc"] -= 1
            assert mem[symbols["nnc_di"]] == 0
        if mem[sym["ponder_state"]] == 4:
            break
    assert mem[sym["ponder_state"]] == 4, mem[sym["ponder_state"]]
    assert im2_stats["setpage_a"] >= before_think_stats["setpage_a"] + 2, (im2_stats, before_think_stats)
    assert im2_stats["setpage_b"] >= before_think_stats["setpage_b"] + 2, (im2_stats, before_think_stats)
    assert im2_stats["nnc_bank"] >= before_think_stats["nnc_bank"] + 2, (im2_stats, before_think_stats)

    # Play the predicted move (ponder_move) and verify THINK hit returns bit-exact Classic CX1.2 answer.
    guessed = bytes(mem[bridge["ponder_move"] : bridge["ponder_move"] + 6]).split(b"\0")[0].decode("ascii")
    board_c.push_uci(guessed)
    sync_board(board_c)
    mv1, sc1 = search(board_c)
    assert (mv1, sc1) == expect(classic_engines[5], board_c), (guessed, mv1, sc1)
    assert mem[symbols["nnc_di"]] == 0
    assert call("_computer_unload") == 1
    assert bytes(mem[0x9000:0xB000]) == cold_ram
    paging.left()
    print(f"[OK] Spectranext CX1.2 Suite C: live IM2 inside SETPAGEA({im2_stats['setpage_a']})/SETPAGEB({im2_stats['setpage_b']})/nnc_bank({im2_stats['nnc_bank']}), {im2_stats['rom_in']} ROM-in 0x6E6E ticks, THINK hit {guessed}->{mv1}")

    # === SUITE D: Full overlay restoration & lazy swap-in (P0..P16 byte-exact + 0 leaked RESERVEPAGE) ===
    # D1: Multi-phase game (slots 5 -> 2 -> 0 -> 6) + THINK active -> _computer_unload -> P0..P16 byte-exact.
    cpu, mem, cold_ram, paging, call, search, _, keys_held = start(enable_im2=True, stub_think=True, level_byte=9)
    call("_computer_probe_net")
    assert call("_computer_load") == 1
    b_slot5 = chess.Board()
    b_slot6, _ = next((b, s) for b, s in roots if s == 6)
    for b, s in ((b_slot5, 5), (b_net2, 2), (b_net0, 0), (b_slot6, 6)):
        assert search(b) == expect(classic_engines[s], b), s
    assert call("_computer_unload") == 1
    assert mem[sym["computer_ovl_borrowed"]] == 0
    assert mem[sym["computer_dyn_count"]] == 0
    assert mem[sym["computer_ram_swapped"]] == 0
    assert bytes(mem[0x9000:0xB000]) == cold_ram
    paging.left()

    # D2: BREAK during active CX1.2 search (with P5..P10 borrowed) -> clean exit & full _computer_unload.
    cpu, mem, cold_ram, paging, call, search, _, keys_held = start(enable_im2=True, level_byte=0)  # LEVEL 5 timed
    call("_computer_probe_net")
    assert call("_computer_load") == 1
    keys_held["break"] = True
    mv_brk, _ = search(chess.Board(vectors.AFTER_E4), allow_break=True)
    keys_held["break"] = False
    assert mem[sym["computer_ovl_borrowed"]] == 0x3F
    assert call("_computer_unload") == 1
    assert bytes(mem[0x9000:0xB000]) == cold_ram
    paging.left()

    # D3 & D4: Unmocked ovl_ensure_loaded lazy swap-in of P9 (ABOUT=12, STATUS=7) and P7/P8/P10 (19, 13, 11).
    cpu, mem, cold_ram, paging, call, search, _, _ = start()
    call("_computer_probe_net")
    assert call("_computer_load") == 1
    want_start = expect(classic_engines[5], b_slot5)
    assert search(b_slot5) == want_start
    assert mem[sym["computer_ovl_borrowed"]] == 0x3F and mem[sym["computer_net_phase"]] == 5

    # D3: P9 cache eviction via ABOUT (12) and STATUS (7) preserves net phase & reloads with 0 SHATRANJ.NET reads!
    for ovl_id, label in ((12, "ABOUT"), (7, "STATUS")):
        assert mem[sym["ovl_atlas_page_of"] + ovl_id] == 9, (label, ovl_id)
        mem[sym["ovl_id"]] = ovl_id
        call("ovl_ensure_loaded")
        assert not (cpu.f & 1), label
        p9_raw = paging.raw_pages[9]
        assert bytes(paging.pages[paging.base_page + 9][: len(p9_raw)]) == p9_raw, f"{label} P9 not restored"
        assert mem[sym["computer_ovl_borrowed"]] == 0x2F, (label, hex(mem[sym["computer_ovl_borrowed"]]))
        assert mem[sym["computer_net_phase"]] == 5, (label, mem[sym["computer_net_phase"]])
        assert mem[bridge["spxn_net_pages"] + 1] == paging.eng_p0, label
        # Next search reclaims P9 in-place with ZERO SHATRANJ.NET XFS reads and exact net-5 reply.
        assert search(b_slot5) == want_start, label
        assert not net_reads_for(paging.xfs_log, "SHATRANJ.NET"), f"{label} P9 eviction caused net reload"
        assert mem[sym["computer_ovl_borrowed"]] == 0x3F

    # D4: Net page eviction via RECOVERY (19 -> P7), FILEUI (13 -> P8), RESTORE (11 -> P10).
    for ovl_id, page_idx, bit, label in (
        (19, 7, 2, "RECOVERY"),
        (13, 8, 3, "FILEUI"),
        (11, 10, 5, "RESTORE"),
    ):
        assert mem[sym["ovl_atlas_page_of"] + ovl_id] == page_idx, (label, ovl_id)
        mem[sym["ovl_id"]] = ovl_id
        call("ovl_ensure_loaded")
        assert not (cpu.f & 1), label
        p_raw = paging.raw_pages[page_idx]
        assert bytes(paging.pages[paging.base_page + page_idx][: len(p_raw)]) == p_raw, f"{label} P{page_idx} not restored"
        assert mem[sym["computer_ovl_borrowed"]] == (0x3F & ~(1 << bit)), (
            label, hex(mem[sym["computer_ovl_borrowed"]])
        )
        assert mem[sym["computer_net_phase"]] == 0xFF, (label, mem[sym["computer_net_phase"]])
        assert mem[bridge["spxn_net_pages"] + 1] == paging.eng_p0, label
        # Next search reloads net 5 cleanly from 0:SHATRANJ.NET and returns exact net-5 reply.
        assert search(b_slot5) == want_start, label
        net_evs = net_reads_for(paging.xfs_log, "SHATRANJ.NET")
        assert sum(ev[2] for ev in net_evs if ev[0] == "READ") == SPXN_NET_SIZE, (label, net_evs)
        assert mem[sym["computer_ovl_borrowed"]] == 0x3F and mem[sym["computer_net_phase"]] == 5

    # D5: Fail-closed _computer_unload on 3rd page (P7) READ error -> retry reads only remaining P7..P10.
    paging.xfs_counts.clear()
    # Each page restore does 2 READs on SHATRANJ.OVL (4 B fingerprint + page payload): P5=#1,#2; P6=#3,#4; P7=#5,#6.
    paging.xfs_fault = ("READ", "SHATRANJ.OVL", 6)
    assert call("_computer_unload") == 0, "unload must fail closed on P7 READ error"
    assert mem[sym["computer_ovl_borrowed"]] == 0x3C, hex(mem[sym["computer_ovl_borrowed"]])
    assert mem[sym["computer_ram_swapped"]] == 1, "must not unswap cold RAM on failed unload"
    assert mem[sym["computer_dyn_count"]] == 3, "must not free dyn pages before OVL restore completes"
    for p in (5, 6):
        assert bytes(paging.pages[paging.base_page + p][: len(paging.raw_pages[p])]) == paging.raw_pages[p]
    paging.xfs_fault = None
    assert call("_computer_unload") == 1, "retry unload must succeed"
    ovl_opens = [ev for ev in paging.xfs_log if ev[0] == "OPEN" and ev[1] == "SHATRANJ.OVL"]
    assert len(ovl_opens) == 4, f"retry must restore only remaining 4 pages P7..P10, got {len(ovl_opens)} opens"
    assert mem[sym["computer_ovl_borrowed"]] == 0
    assert mem[sym["computer_ram_swapped"]] == 0
    assert mem[sym["computer_dyn_count"]] == 0
    assert bytes(mem[0x9000:0xB000]) == cold_ram
    paging.left()

    # D6: Direct HTTPS launch (launch_slot=2) ALWAYS stages /SNXOVL.TMP + /SNXNET.TMP
    # via controller cp ($3EF0 op 6) and NEVER reuses local flash 0:SHATRANJ.OVL or
    # 0:SHATRANJ.NET (even when an identical install exists on slot 0). Also verifies
    # lazy P9/P8 restore from /SNXOVL.TMP persists across a mid-game CX1.0 fallback.
    atlas = (release / "Spectranext/SHATRANJ.OVL").read_bytes()
    stale_ovl = bytearray(atlas)
    stale_ovl[FINGERPRINT_OFFSET] ^= 0xFF
    for label, s0 in (
        ("empty slot 0", {}),
        ("stale local OVL preserved", {"SHATRANJ.OVL": bytes(stale_ovl)}),
        ("matching local install ignored", {"SHATRANJ.OVL": atlas, "SHATRANJ.NET": spxn_nets}),
    ):
        cpu, mem, cold_ram, paging, call, search, _, _ = start(
            slot0_files=s0,
            launch_slot=2,
            remote_files={2: {"SHATRANJ.OVL": atlas, "SHATRANJ.NET": spxn_nets}},
        )
        call("_computer_probe_net")
        assert mem[sym["spxn_net_avail"]] == 1, (label, mem[sym["spxn_net_avail"]])
        assert mem[sym["spxn_direct_staged"]] == 1, (label, mem[sym["spxn_direct_staged"]])
        cp_evs = [ev for ev in paging.xfs_log if ev[0] == "CP"]
        assert [(ev[1], ev[2]) for ev in cp_evs] == [
            ((2, "SHATRANJ.OVL", "/SNXOVL.TMP"), len(atlas)),
            ((2, "SHATRANJ.NET", "/SNXNET.TMP"), len(spxn_nets)),
        ], (label, cp_evs)
        if "SHATRANJ.OVL" in s0:
            assert paging.files["SHATRANJ.OVL"] == s0["SHATRANJ.OVL"], "must not overwrite local flash OVL"
        assert call("_computer_load") == 1
        assert search(b_slot5) == want_start, label
        assert sum(ev[2] for ev in net_reads_for(paging.xfs_log, "/SNXNET.TMP") if ev[0] == "READ") == SPXN_NET_SIZE
        # Must NEVER open local flash SHATRANJ.NET or SHATRANJ.OVL on Direct HTTPS.
        assert not any(ev[0] == "OPEN" and ev[1] in ("SHATRANJ.OVL", "SHATRANJ.NET") for ev in paging.xfs_log), (label, paging.xfs_log)
        # Lazy restore of P9 (ABOUT=12) and P8 (FILEUI=13) reads /SNXOVL.TMP, not SHATRANJ.OVL.
        for ovl_id in (12, 13):
            mem[sym["ovl_id"]] = ovl_id
            call("ovl_ensure_loaded")
            assert not (cpu.f & 1), (label, ovl_id)
            assert any(ev[0] == "OPEN" and ev[1] == "/SNXOVL.TMP" for ev in paging.xfs_log), paging.xfs_log
        assert search(b_slot5) == want_start, label
        assert call("_computer_unload") == 1
        assert bytes(mem[0x9000:0xB000]) == cold_ram
        paging.left()

    # Mid-game /SNXNET.TMP failure on Direct HTTPS (empty slot 0): spxn_net_avail flips
    # 1 -> 0, but spxn_direct_staged stays 1 so P5..P10 restore still reads /SNXOVL.TMP.
    cpu, mem, cold_ram, paging, call, search, _, _ = start(
        slot0_files={},
        launch_slot=2,
        remote_files={2: {"SHATRANJ.OVL": atlas, "SHATRANJ.NET": spxn_nets}},
    )
    call("_computer_probe_net")
    assert mem[sym["spxn_net_avail"]] == 1 and mem[sym["spxn_direct_staged"]] == 1
    assert call("_computer_load") == 1
    assert search(b_slot5) == want_start
    paging.files.pop("/SNXNET.TMP", None)
    assert search(b_net0) == expect(tables, b_net0)
    assert mem[sym["spxn_net_avail"]] == 0
    assert mem[sym["spxn_direct_staged"]] == 1
    mem[sym["ovl_id"]] = 12
    call("ovl_ensure_loaded")
    assert not (cpu.f & 1)
    assert call("_computer_unload") == 1
    assert bytes(mem[0x9000:0xB000]) == cold_ram
    paging.left()

    # Direct HTTPS without SHATRANJ.NET on remote -> cp fails cleanly -> CX1.0 fallback,
    # even when a matching local flash install exists on slot 0.
    cpu, mem, cold_ram, paging, call, search, _, _ = start(
        slot0_files={"SHATRANJ.OVL": atlas, "SHATRANJ.NET": spxn_nets},
        launch_slot=2,
        remote_files={2: {"SHATRANJ.OVL": atlas}},
    )
    call("_computer_probe_net")
    assert mem[sym["spxn_net_avail"]] == 0
    assert mem[sym["spxn_direct_staged"]] == 0
    assert call("_computer_load") == 1
    assert search(b_slot5) == expect(tables, b_slot5)
    assert call("_computer_unload") == 1
    paging.left()
    print("[OK] Spectranext CX1.2 Suite D: multi-phase+BREAK unload, lazy P9/P7/P8/P10 swap-in, fail-closed P7 retry, isolated Direct HTTPS cp staging (P0..P16 + 0 leaks)")


def check_opening_book(target, release):
    """Live opening book hits instantly on LEVEL 5, varies by FRAMES, and cancels THINK cleanly."""
    white_moves, black_moves = set(), set()
    net_copy = (
        Classic.net_copy if target is Classic and Classic.net
        else Spectranext.net_copy if target is Spectranext and Spectranext.net
        else 0
    )
    instant = 2 * FRAME + net_copy
    for fr in range(8):
        moves_w, _, _, _, searches_w = play(
            target, release, True, script=["e7e5", "g8f6"], level=5, start_frames=fr
        )
        assert searches_w[0] < instant, (target.__name__, fr, searches_w)
        assert moves_w[0] in ("e2e4", "d2d4", "c2c4"), moves_w
        white_moves.add(moves_w[0])
    assert white_moves == {"e2e4", "d2d4", "c2c4"}, white_moves
    # Human plays 1.e4: CPU Black answers from book with variety across FRAMES.
    for fr in range(8):
        build = ROOT_BUILD / target.folder
        sym = parse_map(build / "SHATRANJ.map")
        if target is Spectranext:
            sym.setdefault("spxn_net_avail", parse_map(build / "think_spxn_page.map")["spxn_net_avail"])
        cpu = z80.Z80Machine()
        mem = cpu.memory
        cpu.set_memory_block(sym["__CODE_head"], (build / "SHATRANJ_CODE.bin").read_bytes())
        paging = target(cpu, sym, release)
        if target is Spectranext:
            spxn_guard_writes(cpu, paging, sym["_app_workspace"])
            cpu.set_input_callback(lambda port: 255)
        else:
            guard_writes(cpu, target.__name__, paging.engine_mapped, sym["_app_workspace"])
            if target is Next:
                cpu.set_input_callback(
                    lambda port: paging.registers[paging.select] if port == 0x253B else 255
                )
        # Load via _computer_load, then call _computer_search on 1.e4 directly.
        done = 0x4000
        cpu.sp, cpu.iy = paging.sp, 0x5C3A
        cpu.set_memory_block(0x4100, paging.mode + b"\xfb")
        mem[sym["_netchesszx_cpu_level"]] = 0  # LEVEL 5
        traps = {done: "done"}
        if target is not Next:
            traps[sym["ovl_dat_read"]] = "ovl_dat_read"
        for addr, act in paging.traps.items():
            traps[addr] = act
        for addr in getattr(paging, "nextregs", ()):
            traps[addr] = "nextreg"
        for addr in traps:
            cpu.set_breakpoint(addr)

        def call_fn(addr, hl_val=0):
            struct.pack_into("<H", mem, 0x4100 + len(paging.mode) + 1, 0xCD)
            mem[0x4100 + len(paging.mode) + 1] = 0xCD
            struct.pack_into("<H", mem, 0x4100 + len(paging.mode) + 2, addr)
            mem[0x4100 + len(paging.mode) + 4] = 0xC3
            struct.pack_into("<H", mem, 0x4100 + len(paging.mode) + 5, done)
            cpu.pc, cpu.hl = 0x4100, hl_val
            ticks = 0
            while cpu.pc != done:
                before = cpu.frame_tick
                cpu.ticks_to_stop = FRAME
                cpu.run()
                ticks += (cpu.frame_tick - before) % 100000
                assert ticks < 20 * FRAME, hex(cpu.pc)
                if cpu.pc in traps and cpu.pc != done:
                    act = traps[cpu.pc]
                    if act == "nextreg":
                        if not paging.nextreg():
                            cpu.step_over_breakpoint()
                        continue
                    (ret,) = struct.unpack_from("<H", mem, cpu.sp)
                    cpu.sp += 2
                    if callable(act):
                        act()
                    elif act == "ovl_dat_read":
                        data = paging.dat[cpu.hl : cpu.hl + cpu.bc]
                        mem[cpu.de : cpu.de + cpu.bc] = data
                        cpu.f &= 254
                    cpu.pc = ret
            return cpu.l, ticks

        if target is Spectranext:
            call_fn(sym["_computer_probe_net"])
            assert mem[sym["spxn_net_avail"]] == (1 if Spectranext.net else 0)
        assert call_fn(sym["_computer_load"])[0] == 1
        board = chess.Board()
        board.push_uci("e2e4")
        ws = sym["_app_workspace"]
        mem[ws : ws + 67] = snapshot(board)
        struct.pack_into("<H", mem, 0x5C78, fr)
        cpu.r = 0
        res, ticks = call_fn(sym["_computer_search"], ws)
        assert res == 3 and ticks < instant, (res, ticks)
        mv = bytes(mem[ws : ws + 6]).split(b"\0")[0].decode("ascii")
        assert bytes(mem[ws + 6 : ws + 8]) == b"\x00\x00"
        assert mv in ("e7e5", "c7c5", "c7c6", "e7e6"), mv
        black_moves.add(mv)
        if target is not Next:
            assert call_fn(sym["_computer_unload"])[0] == 1
        if target is Spectranext:
            paging.left()
    assert black_moves == {"e7e5", "c7c5", "c7c6", "e7e6"}, black_moves
    print(f"[OK] {target.__name__} opening book: White={sorted(white_moves)} Black(1.e4)={sorted(black_moves)} (<{instant / FRAME:.0f} frames)")


def steady(target, ahead):
    """Three polls come late after a move on the board. On Classic and Spectranext
    CX1.2, three more come when nnc_root builds root accumulators for THINK's reply;
    on Next CX+2.0 (H=128), up to two more when an IM2 tick defers until root
    accumulator init (~237k T @ 28 MHz, <= 0.43 frame) finishes for THINK's guess and reply."""
    if target in (Classic, Spectranext):
        return ahead[-7] < FRAME // 4 and ahead[-4] < FRAME * 3 // 10
    if target is Next:
        return ahead[-6] < FRAME // 4 and ahead[-4] < FRAME // 2
    return ahead[-4] < FRAME // 4


def check_think_timed(target, release):
    moves, ring, ahead, share, searches = play(
        target, release, True, think=True, level=5, no_book=True
    )
    plain_moves, plain_ring, idle, _, plain_searches = play(
        target, release, True, script=moves[1::2], level=5, no_book=True
    )
    if plain_moves == moves:
        assert plain_ring == ring, "THINK changed the history of repeated positions"
    else:
        assert moves[:2] == plain_moves[:2], (target.__name__, moves, plain_moves)
        assert ring[9:18] == plain_ring[9:18], "THINK corrupted pre-divergence cx_ring history"
        assert ring[18:] == b"\x00" * (len(ring) - 18), "THINK leaked extra cx_ring entries"
        assert all(ring[i : i + 3] != b"\x00\x00\x00" for i in range(0, 18, 3)), ring[:18].hex()
    # Post-search frames catch up last_frame_count via spectrum_app_tick in both runs
    # (linear in search duration); every steady-state frame and the THINK delta over
    # a same-length search stay well under 1/4 frame.
    scaled_idle = idle[-1] * max(1.0, max(searches) / max(plain_searches))
    assert steady(target, ahead) and ahead[-1] - scaled_idle < FRAME // 4, (
        ahead[-8:],
        idle[-8:],
        searches,
        plain_searches,
    )
    print(
        f"[OK] {target.__name__} THINK LEVEL 5 unlimited {moves} {searches} T;"
        f" poll (median/steady-max): {ahead[len(ahead) // 2]:.0f}/{ahead[-4]:.0f}"
        f" (without THINK: {idle[len(idle) // 2]:.0f}/{idle[-4]:.0f})"
    )


def check_think(target, release, reference):
    # THINK leaves the history of repeated positions as a game without it.
    moves, ring, ahead, share, searches = play(target, release, True, think=reference)
    _, plain_ring, idle, _, _ = play(target, release, True, script=moves[1::2])
    assert plain_ring == ring, "THINK changed the history of repeated positions"
    # Fluid as without THINK: a poll every frame, early in it (delta < 1/4 frame).
    if target is Next:
        assert ahead[-1] < FRAME // 4, (ahead[-8:], idle[-8:])
    else:
        most = FRAME * 3 // 5 if target is Classic else FRAME * 2 // 3
        assert steady(target, ahead) and ahead[-1] < most, (ahead[-8:], idle[-8:])
        assert ahead[-1] - idle[-1] < FRAME // 4, (ahead[-8:], idle[-8:])
    # A search that ends right before the interrupt must not lose it.
    for edge in (1, 40, 320):
        play(target, release, True, think=reference, edge=edge)
    hz = 60 if (target is Next and Next.refresh) else 50
    print(
        f"[OK] {target.__name__} THINK at {hz} Hz {moves} {searches} T;"
        f" poll after the interrupt (T at 3.5 MHz,"
        f" median/max): {ahead[len(ahead) // 2]:.0f}/{ahead[-1]:.0f} in {len(ahead)}"
        f" frames ahead, {idle[len(idle) // 2]:.0f}/{idle[-1]:.0f} without THINK;"
        f" game share {100 * share[len(share) // 2] / FRAME:.1f}%"
        f"/{100 * share[-1] / FRAME:.1f}% of the frame"
    )


if __name__ == "__main__":
    main()
