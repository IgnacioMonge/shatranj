"""Host Z80 execution harness for CX1.0 / CX+1.0 (CE02 and Mailbox ABI v1).

Provides:
  - fen_to_snapshot(fen): pure-stdlib converter to 67-byte CX snapshot.
  - Z80Engine: runs Shatranj CE02 images (ref, classic, spectranext, next).
  - GenericZ80Engine: runs generic-flat Mailbox ABI v1 images at any CX_ORG,
    with strict zero-I/O trap and strict write guard.
"""

from __future__ import annotations

import functools
from pathlib import Path
import struct

import z80

from build_engine import (
    CLASSIC_HIGH,
    CLASSIC_RELAC_AT,
    CLASSIC_RELAC_SIZE,
    CLASSIC_SIZE,
    CLASSIC_THINK_AT,
    CLASSIC_THINK_VARS,
    CLASSIC_WORK_END,
    CLASSIC_WORKSPACE,
    HIGH,
    IM2,
    NEXT_HIGH,
    NEXT_SIZE,
    SPECTRANEXT_SIZE,
    SPXN_EVAL,
    SPXN_HIGH,
    SPXN_RELAC_AT,
    SPXN_RELAC_SIZE,
    SPXN_WIN_A,
    SPXN_WORK_END,
    SPXN_WORKSPACE,
    THINK_AT,
    classic_relac,
    map_symbols,
    memory_map,
    net_sets,
    resolve_net_layout,
    select_net,
)
import gen_nn32

FRAME = 69888
BUDGET = (484 * 2 + 5) * FRAME

# ABI v1 constants (must match include/cx_abi.inc)
CX_CMD_INFO = 0
CX_CMD_NEW_GAME = 1
CX_CMD_SEARCH = 2
CX_CMD_UNDO_HIST = 3
CX_CMD_BOOK_PROBE = 4
CX_CMD_PERFT = 5

CX_STATUS_OK = 0
CX_STATUS_MATE = 1
CX_STATUS_STALEMATE = 2
CX_STATUS_MOVE = 3
CX_STATUS_BOOK_MOVE = 4
CX_STATUS_BAD_CMD = 0xFF

CX_FLAG_NO_TRACE = 1
CX_FLAG_NO_BOOK = 2
CX_FLAG_PONDER = 4

CX_OFF_MAGIC = 0x03
CX_OFF_ABI_VER = 0x05
CX_OFF_VER_MAJOR = 0x06
CX_OFF_VER_MINOR = 0x07
CX_OFF_CAPS = 0x08
CX_OFF_BUDGET = 0x0A
CX_OFF_MAX_DEPTH = 0x0C
CX_OFF_NOISE = 0x0D
CX_OFF_FLAGS = 0x0E
CX_OFF_ABORT = 0x0F
CX_OFF_POSITION = 0x10
CX_OFF_MOVE_STR = 0x53
CX_OFF_SCORE = 0x59
CX_OFF_STATUS = 0x5B
CX_OFF_DEPTH_DONE = 0x5C
CX_OFF_NODES = 0x5D
CX_OFF_MOVE_BIN = 0x61
CX_OFF_PV = 0x64
CX_OFF_CLOCK_VAL = 0x6C
CX_OFF_VEC_CLOCK = 0x6E
CX_OFF_VEC_ABORT = 0x70
CX_OFF_VEC_TRACE = 0x72
CX_OFF_SCRATCH_BASE = 0x74
CX_OFF_SCRATCH_SIZE = 0x76

STARTPOS_FEN = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1"


def fen_to_snapshot(fen: str) -> bytes:
    """Convert a FEN string to the 67-byte CX position snapshot (stdlib only)."""
    parts = fen.split()
    if len(parts) < 4:
        raise ValueError(f"FEN requires at least 4 fields: {fen!r}")
    rows = parts[0].split("/")
    if len(rows) != 8:
        raise ValueError(f"FEN must have 8 ranks: {fen!r}")
    cells: list[str] = []
    for row in rows:
        for ch in row:
            if "1" <= ch <= "8":
                cells.extend("." * int(ch))
            elif ch in "PNBRQKpnbrqk":
                cells.append(ch)
            else:
                raise ValueError(f"Bad piece char {ch!r} in FEN: {fen!r}")
    if len(cells) != 64:
        raise ValueError(f"FEN did not expand to 64 squares: {fen!r}")
    if parts[1] == "w":
        side = 0
    elif parts[1] == "b":
        side = 1
    else:
        raise ValueError(f"Bad side {parts[1]!r} in FEN: {fen!r}")
    rights = 0
    for i, ch in enumerate("KQkq"):
        if ch in parts[2]:
            rights |= 1 << i
    ep_str = parts[3]
    if ep_str == "-":
        ep = 255
    else:
        if len(ep_str) != 2 or ep_str[0] not in "abcdefgh" or ep_str[1] not in "12345678":
            raise ValueError(f"Bad en-passant square {ep_str!r} in FEN: {fen!r}")
        file_idx = ord(ep_str[0]) - ord("a")
        rank_idx = 8 - int(ep_str[1])
        ep = rank_idx * 8 + file_idx
    return "".join(cells).encode("ascii") + bytes((side, rights, ep))


def snapshot(board) -> bytes:
    """Convert a python-chess Board to a 67-byte CX snapshot."""
    cells = "".join(
        p.symbol() if (p := board.piece_at(i ^ 56)) else "." for i in range(64)
    )
    rights = sum(1 << i for i, c in enumerate("KQkq") if c in board.castling_xfen())
    ep = 255 if board.ep_square is None else board.ep_square ^ 56
    return cells.encode("ascii") + bytes((not board.turn, rights, ep))


def sq64_to_uci(sq: int) -> str:
    return chr(ord("a") + (sq & 7)) + chr(ord("8") - (sq >> 3))


@functools.lru_cache(maxsize=8)
def default_nn32(model_path: str | None = None):
    """Cached NN32 page map and Z80N instruction offsets for Next 2 MB (v2 or NQV3)."""
    mp = Path(model_path) if model_path is not None else gen_nn32.DEFAULT_MODEL
    defines = {"NN_BH_HI": 0x3E, "NN_STACK_OK_VAR": 0x6EFF}
    pages, _, meta = gen_nn32.build_pages(defines=defines, model_path=mp)
    spots = gen_nn32.z80n_spots(defines=defines, model_path=mp)
    return pages, meta, spots


def guard_writes(cpu, target, mapped=None, answer=None, net=False):
    """Trap writes outside CX's memory while Shatranj CE02 code is executing."""
    cartridge = target == "Spectranext"
    if target == "Classic":
        writable = [
            (0x200A, 0x2010), (0x2053, 0x3000), (0x3000, 0x3BE0),
            (0x5B00, 0x5C00),
            (0x6500, 0x65CC if mapped is not None else 0x65C0),
            (0x9000, CLASSIC_THINK_AT),
            (0x3E00, 0x3FC0),
            (CLASSIC_WORKSPACE, CLASSIC_WORK_END),
        ]
        if net:  # CX_HAL_NET_MAP notes the bank for THINK
            writable.append((CLASSIC_THINK_VARS - 1, CLASSIC_THINK_VARS))
            writable.extend([(0x3C80, 0x3CF0), (0x3D80, 0x3DF0)])  # accumulators
        if mapped is not None:
            writable.extend([(CLASSIC_THINK_AT, 0xB600), (0xFDFE, 0xFE00)])
    elif cartridge:
        writable = [
            (0x200A, 0x2010), (0x2053, 0x3000),
            (0x1000, 0x13E0), (0x1400, 0x2000),
            (0x6820, 0x6C20), (0x9000, 0xB000),
            (SPXN_WORKSPACE, SPXN_WORK_END if mapped is not None else 0xFB00),
        ]
        if mapped is None:
            writable.append((SPXN_WIN_A, SPXN_WIN_A + 1))
        else:
            writable.append((0x6500, 0x650C))
    elif target == "Next":
        writable = [
            (0, 0x2000),
            (0x200A, 0x2010), (0x2053, 0x4000), (0x9000, 0xC000),
            (0x63C0, 0x6480), (0x6500, 0x65C0), (0x6640, 0x67C0),
            (0x6800, 0x6F80), (0x7000, 0x7E00),
        ]
    else:
        writable = [
            (0x200A, 0x2010), (0x2053, 0x3000), (0x9000, 0xBC00),
            (0x6500, 0x65C0), (0x6640, 0x67C0),
            (0x5DC0, 0x5E80),
            (0x3000, 0x3BE0), (0x6800, 0x6F80),
        ]
    cpu.mark_addrs(0, 65536, cpu.WRITE_MARK)
    for first, end in writable:
        cpu.unmark_addrs(first, end - first, cpu.WRITE_MARK)
    for row in range(5):
        for pair in range(4):
            cpu.unmark_addrs(0x4AD3 + row * 256 + pair * 3, 2, cpu.WRITE_MARK)
    if mapped is not None:
        cpu.unmark_addrs(0x599F, 1, cpu.WRITE_MARK)
        for row in range(4):
            cpu.unmark_addrs(0x4A9F + row * 256, 1, cpu.WRITE_MARK)

    mem = cpu.memory
    isr, stack = (
        (0x8000, 0x8000)
        if target == "Next"
        else (
            (0x6E09 if cartridge else CLASSIC_THINK_AT, 0xFB00 if cartridge else CLASSIC_WORK_END)
            if mapped is not None
            else (0xC1C1 if net else 0x2121, CLASSIC_WORK_END if target == "Classic" else 0xFA00)
        )
    )

    def write(address, value):
        pc = cpu.pc
        if mapped is not None and (not mapped() or not any(lo <= pc < hi for lo, hi in code)):
            mem[address] = value
            return
        if mapped is not None and (
            0x2006 <= address < 0x200A
            or 0x2010 <= address < 0x2053
            or (answer is not None and answer <= address < answer + 67)
        ):
            if (target == "Classic" and CLASSIC_THINK_AT <= pc < 0xB600) or (
                cartridge and 0x1000 <= pc < 0x1600
            ):
                mem[address] = value
                return
        if target == "Classic" and net and 0x2000 <= address < 0x4000 and mem[CLASSIC_THINK_VARS - 1] in (0x89, 0x8A):
            mem[address] = value
            return
        if target == "Next" and (
            0x8000 <= pc < 0xA000
            or (0x222E <= pc <= 0x232F or 0x3211 <= pc <= 0x32E2 or 0x3400 <= pc <= 0x3451)
        ) and (
            0x8026 <= address < 0xA000 or 0xE026 <= address < 0x10000
        ):
            mem[address] = value
            return
        if address >= stack and cpu.sp - 2 <= address < cpu.sp:
            mem[address] = value
            return
        if (pc in (isr + 8, 0x2121 + 8) or (cartridge and pc in (0x6E09 + 8, 0x2121 + 8))) and address in (
            0x5C78,
            0x5C79,
        ):
            mem[address] = value
            return
        if pc == isr + 12 and address >= stack and cpu.sp <= address <= cpu.sp + 1:
            mem[address] = value
            return
        where = f"next PC={pc:#06x}"
        if mem[pc - 3] in (0x22, 0x32) and struct.unpack_from("<H", mem, pc - 2)[0] == address:
            where = f"PC={pc - 3:#06x} ({where})"
        raise AssertionError(f"CX {target} illegal write at {address:#06x}, {where}")

    high_end = 0x9000 + (
        CLASSIC_HIGH if target == "Classic"
        else SPXN_HIGH if cartridge
        else NEXT_HIGH if target == "Next"
        else HIGH
    )
    code = [(0x2000, 0x4000), (0x9000, high_end)]
    if target == "Next":
        code.append((0x7000, 0x7800))
    if target == "Classic" and mapped is not None:
        code += [(CLASSIC_THINK_AT, 0xB600)]
    if cartridge:
        code += [(0x1000, 0x2000), (0x6820, 0x6F48), (SPXN_EVAL, 0xB000)]
    cpu.set_write_callback(write)


def divmmc(machine, bank13, net=None):
    """The output callback that maps divMMC banks at 0x2000: 14 the engine, 13 the book's, 5..10 the net's."""
    mem = machine.memory
    banks = {13: bytes(bank13), 14: bytearray(8192)}
    if net:
        banks |= {5 + i: bytearray(net[8192 * i : 8192 * (i + 1)]) for i in range(len(net) // 8192)}

    def out(port, value):
        if (port & 255) == 0xE3 and value == 0:
            assert out.bank == 14, (port, value, out.bank)
            return
        assert (port & 255) == 0xE3 and value & 0xC0 == 0x80 and value & 63 in banks, (port, value)
        target = value & 63
        if target != out.bank:
            if out.bank != 13:
                banks[out.bank][:] = mem[0x2000:0x4000]
            mem[0x2000:0x4000] = banks[target]
            out.bank = target

    out.bank = 14
    return out


class Z80Engine:
    """Runner for legacy Shatranj CE02 images (bytes or path)."""

    def __init__(self, image_or_path, guard=False, kpk=None, ram_2mb=True, wrap_7bit=False, nn32=None,
                 *, frame_t=FRAME, page_t=0, net=None, nn32_model=None, net_layout="auto"):
        self.net = net_sets(net) if net else None  # Classic: its divMMC banks 5..10, for each net
        self.net_layout = resolve_net_layout(len(self.net) // 49152, net_layout) if self.net else net_layout
        self.frame_t = frame_t
        self.page_t = page_t
        if isinstance(image_or_path, (bytes, bytearray)):
            self.image = bytes(image_or_path)
        else:
            self.image = Path(image_or_path).read_bytes()
        self.guard = guard
        self.kpk = kpk
        self.ram_2mb = ram_2mb
        self.wrap_7bit = wrap_7bit
        self.nn32 = nn32
        self.nn32_model = str(Path(nn32_model).resolve()) if nn32_model is not None else None
        self.keys = ()
        self.reset()

    def reset(self):
        self.spans = memory_map(self.image)
        self.tt_pages_mem = {}
        self.nn_pages_mem = None
        if len(self.image) == NEXT_SIZE and type(self) is Z80Engine:
            pages, meta, (spots104, spots105) = default_nn32(self.nn32_model)
            if self.nn32 is not None:
                if isinstance(self.nn32, dict):
                    assert self.nn32[104] == pages[104] and self.nn32[105] == pages[105]
                    self.nn_pages_mem = {p: bytearray(b) for p, b in self.nn32.items()}
                else:
                    assert self.nn32[8 * 8192 : 10 * 8192] == pages[104] + pages[105]
                    self.nn_pages_mem = {
                        96 + i: bytearray(self.nn32[8192 * i : 8192 * (i + 1)]) for i in range(16)
                    }
            else:
                self.nn_pages_mem = {p: bytearray(b) for p, b in pages.items()}
            self._nn_ro = {
                p: bytes(b) for p, b in self.nn_pages_mem.items()
                if p not in (gen_nn32.NN32_CODE_PAGE, gen_nn32.NN32_COLD_PAGE)
            }
            self._nn_spots104 = spots104
            self._nn_spots105 = spots105

    def table_pages(self, machine):
        if len(self.image) != NEXT_SIZE:
            return {}
        pages = self.tt_pages_mem
        nn = self.nn_pages_mem
        page = None
        mmu4, mmu6, mmu7 = 90, 0, 1
        p90_mem, p0_mem, p1_mem = bytearray(8192), bytearray(8192), bytearray(8192)

        def flush():
            if page is None:
                return
            if self.kpk is not None and 92 <= page < 95:
                assert bytes(machine.memory[:0x2000]) == self.kpk[(page - 92) * 8192 : (page - 91) * 8192]
                return
            if page in self._nn_ro:
                assert bytes(machine.memory[:0x2000]) == self._nn_ro[page]
                return
            if not self.ram_2mb and not self.wrap_7bit and page >= 112:
                return
            eff = (page & 127) if self.wrap_7bit else page
            if self.wrap_7bit and eff == 0:
                machine.memory[0xC000:0xE000] = machine.memory[:0x2000]
                return
            pages[eff] = bytes(machine.memory[:0x2000])

        def load(nxt):
            if self.kpk is not None and 92 <= nxt < 95:
                machine.set_memory_block(0, self.kpk[(nxt - 92) * 8192 : (nxt - 91) * 8192])
                return
            if nxt in self._nn_ro:
                assert self.ram_2mb
                machine.set_memory_block(0, self._nn_ro[nxt])
                return
            if not self.ram_2mb and not self.wrap_7bit and nxt >= 112:
                machine.set_memory_block(0, b"\xff" * 0x2000)
                return
            eff = (nxt & 127) if self.wrap_7bit else nxt
            if self.wrap_7bit and eff == 0:
                machine.set_memory_block(0, bytes(machine.memory[0xC000:0xE000]))
                return
            machine.set_memory_block(0, pages.get(eff, b"\xa5" * 0x2000))

        def set_mmu(reg, nxt):
            nonlocal page, mmu4, mmu6, mmu7
            # NEXTREG n,n costs three more T-states than NEXTREG n,A.
            if self.page_t:
                self._spot_t += self.page_t + (3 if machine.memory[machine.pc + 1] == 0x91 else 0)
            if reg == 0x50:
                flush()
                page = nxt
                load(page)
            elif reg == 0x54:
                if nxt != mmu4:
                    if mmu4 == 90:
                        p90_mem[:] = machine.memory[0x8000:0xA000]
                    else:
                        nn[mmu4][:] = machine.memory[0x8000:0xA000]
                    if nxt == 90:
                        machine.set_memory_block(0x8000, bytes(p90_mem))
                    else:
                        assert self.ram_2mb and nxt in nn and nxt != mmu7
                        machine.set_memory_block(0x8000, bytes(nn[nxt]))
                    mmu4 = nxt
            elif reg == 0x56:
                if nxt != mmu6:
                    if mmu6 == 0:
                        p0_mem[:] = machine.memory[0xC000:0xE000]
                    else:
                        assert bytes(machine.memory[0xC000:0xE000]) == self._nn_ro[mmu6]
                    if nxt == 0:
                        machine.set_memory_block(0xC000, bytes(p0_mem))
                    else:
                        assert self.ram_2mb and nxt in self._nn_ro, f'unexpected MMU6 page {nxt}'
                        machine.set_memory_block(0xC000, self._nn_ro[nxt])
                    mmu6 = nxt
            elif reg == 0x57:
                if nxt != mmu7:
                    if mmu7 == 1:
                        p1_mem[:] = machine.memory[0xE000:0x10000]
                    elif mmu7 == 104:
                        nn[104][:] = machine.memory[0xE000:0x10000]
                    else:
                        assert bytes(machine.memory[0xE000:0x10000]) == self._nn_ro[mmu7]
                    if nxt == 1:
                        machine.set_memory_block(0xE000, bytes(p1_mem))
                    elif nxt == 104:
                        assert self.ram_2mb and mmu4 != 104
                        machine.set_memory_block(0xE000, bytes(nn[104]))
                    else:
                        assert self.ram_2mb and nxt in self._nn_ro, f'unexpected MMU7 page {nxt}'
                        machine.set_memory_block(0xE000, self._nn_ro[nxt])
                    mmu7 = nxt
            else:
                raise AssertionError(f"unexpected NEXTREG {reg:#x}={nxt}")

        self._spot_t = 0

        def handle_spot(m):
            pc = m.pc
            if pc in p14_ed33_spots:
                m.bc = (m.bc + m.a) & 0xFFFF
                m.pc = (pc + 2) & 0xFFFF
                self._spot_t += 8
                return True
            spots = self._nn_spots104 if mmu4 == 104 else (self._nn_spots105 if mmu4 == 105 else None)
            if spots is not None and pc in spots:
                op = spots[pc]
                if op == 0x30:
                    m.de = ((m.de >> 8) * (m.de & 255)) & 0xFFFF
                    m.pc = (pc + 2) & 0xFFFF
                    self._spot_t += 8
                elif op == 0x31:
                    m.hl = (m.hl + m.a) & 0xFFFF
                    m.pc = (pc + 2) & 0xFFFF
                    self._spot_t += 8
                elif op == 0x32:
                    m.de = (m.de + m.a) & 0xFFFF
                    m.pc = (pc + 2) & 0xFFFF
                    self._spot_t += 8
                elif op == 0x33:
                    m.bc = (m.bc + m.a) & 0xFFFF
                    m.pc = (pc + 2) & 0xFFFF
                    self._spot_t += 8
                elif op == 0x92:
                    set_mmu(m.memory[pc + 2], m.a)
                    m.pc = (pc + 3) & 0xFFFF
                elif op == 0x91:
                    set_mmu(m.memory[pc + 2], m.memory[pc + 3])
                    m.pc = (pc + 4) & 0xFFFF
                else:
                    raise AssertionError(hex(op))
                return True
            if pc in cx5_spots and (mmu4 == 90 or pc < 0x8000 or pc >= 0xA000):
                op = m.memory[pc + 1]
                reg = m.memory[pc + 2]
                if op == 0x92:
                    set_mmu(reg, m.a)
                    m.pc = (pc + 3) & 0xFFFF
                elif op == 0x91:
                    set_mmu(reg, m.memory[pc + 3])
                    m.pc = (pc + 4) & 0xFFFF
                else:
                    return False
                return True
            return False

        regions = (
            (0x2000, self.image[:8192]),
            (0x7000, self.image[8192 + 0x1000 : 8192 + 0x1800]),
            (0x9000, self.image[THINK_AT + 0x1000 : THINK_AT + 0x1000 + NEXT_HIGH]),
        )
        cx5_spots = {
            base + at
            for base, blob in regions
            for at in range(len(blob) - 2)
            if blob[at] == 0xED and (
                (blob[at + 1] == 0x92 and blob[at + 2] == 0x50)
                or (at + 3 < len(blob) and blob[at + 1] == 0x91 and blob[at + 2] in (0x54, 0x57))
            )
        }
        p14_ed33_spots: set[int] = set()
        if self.image[0x12D:0x130] == b"\x0a\x96\x2c":
            p14 = self.image[:8192]
            for lo, hi in ((0x212D, 0x232F), (0x2B1E, 0x2B7F), (0x3140, 0x3211)):
                for addr in range(lo, hi - 1):
                    if p14[addr - 0x2000] == 0xED and p14[addr - 0x2000 + 1] == 0x33:
                        p14_ed33_spots.add(addr)
        self._flush_mmu0 = flush
        return {pc: handle_spot for pc in (cx5_spots | p14_ed33_spots | set(self._nn_spots104) | set(self._nn_spots105))}

    def execute(self, position: bytes, cycles: int = BUDGET, depth: int | None = None, start: int = 0, observers=None):
        machine = z80.Z80Machine()
        if self.guard:
            guard_writes(
                machine,
                {CLASSIC_SIZE: "Classic", NEXT_SIZE: "Next", SPECTRANEXT_SIZE: "Spectranext"}.get(
                    len(self.image), "Reference"
                ),
                net=bool(self.net),
            )
        mem = machine.memory
        machine.set_memory_block(0x1000, b"\xa5" * 0xB000)
        for address, data in self.spans:
            machine.set_memory_block(address, data)
        if len(self.image) == CLASSIC_SIZE:
            bank13 = bytearray(8192)
            off = CLASSIC_RELAC_AT - 0x2000
            bank13[off : off + CLASSIC_RELAC_SIZE] = classic_relac()[0]
            net = self.net
            if net and len(net) > 49152:
                n = len(net) // 49152
                off = 49152 * select_net(position, n, self.net_layout)
                net = net[off : off + 49152]
            banks = divmmc(machine, bank13, net)
            machine.set_output_callback(banks)
        if len(self.image) == SPECTRANEXT_SIZE and bytes(mem[0x2121:0x2124]) == b"\xc3\x09\x6e":
            machine.set_memory_block(0x6E09, bytes.fromhex("e5 2a785c 23 22785c e1 fb ed4d"))
        spxn_page_a = 0xC4
        spxn_relac_end = None
        if len(self.image) == SPECTRANEXT_SIZE:
            spxn_page1 = bytearray(4096)
            spxn_relac_end = SPXN_RELAC_AT + SPXN_RELAC_SIZE
            spxn_relac_page = bytearray(4096)
            spxn_relac_page[SPXN_RELAC_AT - 0x1000 : spxn_relac_end - 0x1000] = self.image[
                4096 : 4096 + SPXN_RELAC_SIZE
            ]
            machine.set_memory_block(0x3E33, b"\xc9")

            def spxn_set_page_a(m):
                nonlocal spxn_page_a
                assert not m.iff1 and m.a in (0xC4, 0xD1)
                if m.a == spxn_page_a:
                    return
                if spxn_page_a == 0xC4:
                    spxn_page1[:] = mem[0x1000:0x2000]
                    mem[0x1000:0x2000] = spxn_relac_page
                else:
                    assert bytes(mem[0x1000:0x2000]) == bytes(spxn_relac_page)
                    mem[0x1000:0x2000] = spxn_page1
                spxn_page_a = m.a

            observers = {0x3E33: spxn_set_page_a} | (observers or {})

        im2_page = 0x7E if len(self.image) == NEXT_SIZE else 0xFE if self.net else 0xC0
        if self.net:  # as in the game: the engine's interrupt routine, out of the banks
            machine.set_memory_block(0xFE00, b"\xc1" * 257)
            machine.set_memory_block(0xC1C1, bytes(mem[0x2121:0x212D]))
        elif len(self.image) != NEXT_SIZE:
            machine.set_memory_block(0xC000, IM2)
        machine.set_memory_block(0xC200, bytes((0x3E, im2_page)) + bytes.fromhex("ed47 ed5e fb cd0020 f3"))
        machine.pc, machine.sp = 0xC200, 0xFDF0
        machine.set_breakpoint(0xC20B)
        observers = self.table_pages(machine) | (observers or {})
        self._last_mmu0_flush = getattr(self, "_flush_mmu0", None)
        for pc in observers:
            machine.set_breakpoint(pc)
        stop = cycles - 5 * self.frame_t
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
        elapsed = 0
        tick = self.frame_t
        self._spot_t = 0
        while machine.pc != 0xC20B:
            before = machine.frame_tick
            # frame_tick wraps at 100,000 T, well before a 28 MHz interrupt.
            machine.ticks_to_stop = max(1, min(90000, tick - elapsed))
            if machine.pc in observers:
                prev_pc = machine.pc
                observers[prev_pc](machine)
                if machine.pc == prev_pc:
                    machine.step_over_breakpoint()
                if self._spot_t:
                    elapsed += self._spot_t
                    self._spot_t = 0
            else:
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
                        if machine.pc in observers:
                            prev_pc = machine.pc
                            observers[prev_pc](machine)
                            if machine.pc == prev_pc:
                                machine.step_over_breakpoint()
                            if self._spot_t:
                                elapsed += self._spot_t
                                self._spot_t = 0
                        else:
                            machine.ticks_to_stop = 1
                            machine.run()
                    elapsed += (machine.frame_tick - before) % 100000
                    if accepted:
                        break
                tick += self.frame_t
            if elapsed > cycles:
                raise TimeoutError(f"CX at {machine.pc:#06x} after {elapsed} T")
        if machine.sp != 0xFDF0 or bytes(mem[0x2010:0x2053]) != position:
            raise RuntimeError("Search changed caller stack or position")
        if len(self.image) == CLASSIC_SIZE:
            assert banks.bank == 14
        if spxn_relac_end is not None:
            assert spxn_page_a == 0xC4
        struct.pack_into("<H", mem, 0x2006, limit)
        mem[0x2009] = depths
        if self._last_mmu0_flush is not None:
            self._last_mmu0_flush()
        self.spans = [(a, bytes(mem[a : a + len(data)])) for a, data in self.spans]
        self.elapsed = elapsed
        self.frames = (struct.unpack_from("<H", mem, 0x5C78)[0] - start) & 65535
        self.depth, self.status, self.nodes = struct.unpack_from("<BBI", mem, 0x200A)
        self.score = struct.unpack_from("<h", mem, 0x2059)[0]
        self.move = bytes(mem[0x2053:0x2059]).split(b"\0")[0].decode("ascii")
        return self.move, elapsed

    def choose(self, board, cycles):
        return self.execute(snapshot(board), cycles)


class GenericZ80Engine:
    """Runner for platform-agnostic generic-flat Mailbox ABI v1 images.

    Enforces ZERO port I/O (any IN or OUT raises AssertionError) and strict
    RAM write boundaries around [org, code_end), [scratch_base, scratch_end),
    caller stack, and CX_CLOCK_ADDR.
    """

    def __init__(
        self,
        image: bytes,
        symbols: bytes | dict[str, int],
        *,
        strict: bool = True,
        frame_tstates: int = FRAME,
        extra_writable: list[tuple[int, int]] | None = None,
        extra_blobs: list[tuple[int, bytes]] | None = None,
    ):
        self.image = bytes(image)
        self.syms = map_symbols(symbols) if isinstance(symbols, (bytes, bytearray)) else dict(symbols)
        self.org = self.syms["cpu_entry"]
        self.code_end = self.syms["cx_code_end"]
        self.scratch_base = self.syms["CX_SCRATCH_BASE"]
        self.scratch_end = self.syms["CX_SCRATCH_END"]
        self.clock_addr = self.syms["CX_CLOCK_ADDR"]
        self.strict = strict
        self.frame_tstates = frame_tstates
        self.extra_writable = list(extra_writable or [])
        self.extra_blobs = list(extra_blobs or [])
        if self.image[3:6] != b"CX\x01":
            raise ValueError(f"Bad ABI v1 header at +3: {self.image[3:6]!r}")
        self.ram = bytearray(65536)
        # Fill unmapped memory with 0xA5 so uninitialized reads stand out.
        self.ram[:] = b"\xa5" * 65536
        self.ram[self.org : self.org + len(self.image)] = self.image
        for addr, blob in self.extra_blobs:
            self.ram[addr : addr + len(blob)] = blob
        # Keep caller code and stack together on a free page, even with scratch below code.
        occupied = [
            (self.org, self.code_end), (self.scratch_base, self.scratch_end),
            (self.clock_addr, self.clock_addr + 2), *self.extra_writable,
            *((addr, addr + len(blob)) for addr, blob in self.extra_blobs),
        ]
        for page in range(0xFF00, -1, -256):
            if all(page + 256 <= lo or page >= hi for lo, hi in occupied):
                self.stub_addr, self.stack_top = page, page + 0xF0
                break
        else:
            raise ValueError("No free page for the Z80 caller")
        self.reset_state()

    def reset_state(self) -> None:
        self.ticks = 0
        self.elapsed = 0
        self.status = 0
        self.depth = 0
        self.nodes = 0
        self.score = 0
        self.move = ""
        self.move_bin = (0, 0, 0)
        self.pv = [(255, 255)] * 4

    def _install_guards(self, machine) -> None:
        if not self.strict:
            return

        def trap_in(port):
            raise AssertionError(f"Forbidden IN port={port:#06x} at PC={machine.pc:#06x}")

        def trap_out(port, value):
            raise AssertionError(
                f"Forbidden OUT port={port:#06x} val={value:#04x} at PC={machine.pc:#06x}"
            )

        machine.set_input_callback(trap_in)
        machine.set_output_callback(trap_out)

        writable = [
            (self.org, self.code_end),
            (self.scratch_base, self.scratch_end),
            (self.clock_addr, self.clock_addr + 2),
            (self.stack_top - 64, self.stack_top + 2),
            *self.extra_writable,
        ]
        machine.mark_addrs(0, 65536, machine.WRITE_MARK)
        for lo, hi in writable:
            if hi > lo:
                machine.unmark_addrs(lo, hi - lo, machine.WRITE_MARK)

        def trap_write(address, value):
            raise AssertionError(
                f"Illegal write at {address:#06x}={value:#04x}, next PC={machine.pc:#06x}"
            )

        machine.set_write_callback(trap_write)

    def _sync_fields(self) -> None:
        base = self.org
        self.move = bytes(self.ram[base + CX_OFF_MOVE_STR : base + CX_OFF_MOVE_STR + 6]).split(b"\0")[0].decode("ascii", errors="replace")
        self.score = struct.unpack_from("<h", self.ram, base + CX_OFF_SCORE)[0]
        self.status = self.ram[base + CX_OFF_STATUS]
        self.depth = self.ram[base + CX_OFF_DEPTH_DONE]
        self.nodes = struct.unpack_from("<I", self.ram, base + CX_OFF_NODES)[0]
        self.move_bin = tuple(self.ram[base + CX_OFF_MOVE_BIN : base + CX_OFF_MOVE_BIN + 3])
        self.pv = [
            (self.ram[base + CX_OFF_PV + 2 * i], self.ram[base + CX_OFF_PV + 2 * i + 1])
            for i in range(4)
        ]

    def call_cmd(
        self,
        cmd: int,
        *,
        cycles: int = BUDGET,
        abort_after_frames: int | None = None,
        abort_event=None,
        start_ticks: int = 0,
    ) -> int:
        machine = z80.Z80Machine()
        machine.set_memory_block(0, bytes(self.ram))
        self._install_guards(machine)
        mem = machine.memory

        # Stub: LD IX, 0x1234 / LD IY, 0x5678 / LD A, cmd / CALL org / HALT
        stub = bytes((
            0xDD, 0x21, 0x34, 0x12,
            0xFD, 0x21, 0x78, 0x56,
            0x3E, cmd & 0xFF,
            0xCD, self.org & 0xFF, (self.org >> 8) & 0xFF,
            0x00,
        ))
        stop_pc = self.stub_addr + len(stub) - 1
        mem[self.stub_addr : self.stub_addr + len(stub)] = stub
        machine.pc = self.stub_addr
        machine.sp = self.stack_top
        machine.set_breakpoint(stop_pc)

        ticks = start_ticks & 0xFFFF
        struct.pack_into("<H", mem, self.clock_addr, ticks)
        elapsed = 0
        next_tick = self.frame_tstates
        frames_done = 0

        while machine.pc != stop_pc:
            before = machine.frame_tick
            # frame_tick wraps at 100,000 T, so cap each run slice below 100,000 T.
            machine.ticks_to_stop = max(1, min(90000, next_tick - elapsed))
            machine.run()
            elapsed += (machine.frame_tick - before) % 100000
            if elapsed >= next_tick:
                ticks = (ticks + 1) & 0xFFFF
                frames_done += 1
                struct.pack_into("<H", mem, self.clock_addr, ticks)
                if (
                    (abort_after_frames is not None and frames_done >= abort_after_frames)
                    or (abort_event is not None and abort_event.is_set())
                ):
                    mem[self.org + CX_OFF_ABORT] = 1
                next_tick += self.frame_tstates
            if elapsed > cycles:
                raise TimeoutError(f"Generic CX timed out at PC={machine.pc:#06x} after {elapsed} T")

        if machine.sp != self.stack_top:
            raise RuntimeError(f"SP corrupted: got {machine.sp:#06x}, expected {self.stack_top:#06x}")
        if machine.ix != 0x1234:
            raise RuntimeError(f"IX corrupted: got {machine.ix:#06x}")
        if machine.iy != 0x5678:
            raise RuntimeError(f"IY corrupted: got {machine.iy:#06x}")

        ret_a = machine.a
        self.ram[:] = mem[:]
        self.elapsed = elapsed
        self.ticks = ticks
        self._sync_fields()
        return ret_a

    def set_vec(self, offset: int, addr: int) -> None:
        struct.pack_into("<H", self.ram, self.org + offset, addr & 0xFFFF)

    def info(self) -> dict:
        status = self.call_cmd(CX_CMD_INFO)
        b = self.org
        return {
            "status": status,
            "magic": bytes(self.ram[b + CX_OFF_MAGIC : b + CX_OFF_MAGIC + 2]),
            "abi_ver": self.ram[b + CX_OFF_ABI_VER],
            "engine_ver": (self.ram[b + CX_OFF_VER_MAJOR], self.ram[b + CX_OFF_VER_MINOR]),
            "caps": struct.unpack_from("<H", self.ram, b + CX_OFF_CAPS)[0],
            "scratch_base": struct.unpack_from("<H", self.ram, b + CX_OFF_SCRATCH_BASE)[0],
            "scratch_size": struct.unpack_from("<H", self.ram, b + CX_OFF_SCRATCH_SIZE)[0],
        }

    def new_game(self) -> int:
        return self.call_cmd(CX_CMD_NEW_GAME)

    def undo_history(self) -> int:
        return self.call_cmd(CX_CMD_UNDO_HIST)

    def book_probe(self, pos: bytes) -> int:
        if len(pos) != 67:
            raise ValueError(f"Expected 67-byte snapshot, got {len(pos)}")
        self.ram[self.org + CX_OFF_POSITION : self.org + CX_OFF_POSITION + 67] = pos
        return self.call_cmd(CX_CMD_BOOK_PROBE)

    def perft(self, pos: bytes, depth: int, cycles: int = BUDGET * 4) -> int:
        if len(pos) != 67:
            raise ValueError(f"Expected 67-byte snapshot, got {len(pos)}")
        self.ram[self.org + CX_OFF_POSITION : self.org + CX_OFF_POSITION + 67] = pos
        self.ram[self.org + CX_OFF_MAX_DEPTH] = depth & 0xFF
        self.ram[self.org + CX_OFF_ABORT] = 0
        self.call_cmd(CX_CMD_PERFT, cycles=cycles)
        return self.nodes

    def search(
        self,
        pos: bytes,
        *,
        depth: int | None = 7,
        budget: int = 484,
        noise: int = 0,
        flags: int = 0,
        abort_after_frames: int | None = None,
        abort_event=None,
        start_ticks: int = 0,
        cycles: int | None = None,
    ) -> dict:
        if len(pos) != 67:
            raise ValueError(f"Expected 67-byte snapshot, got {len(pos)}")
        b = self.org
        self.ram[b + CX_OFF_POSITION : b + CX_OFF_POSITION + 67] = pos
        struct.pack_into("<H", self.ram, b + CX_OFF_BUDGET, budget & 0xFFFF)
        eff_depth = 7 if depth is None else (depth & 0xFF)
        self.ram[b + CX_OFF_MAX_DEPTH] = eff_depth
        self.ram[b + CX_OFF_NOISE] = noise & 0xFF
        self.ram[b + CX_OFF_FLAGS] = flags & 0xFF
        self.ram[b + CX_OFF_ABORT] = 0
        if cycles is None:
            cap_frames = (budget * 2 + 64) if (eff_depth & 0x7F) >= 7 else (budget + 64)
            cycles = max(BUDGET, cap_frames * self.frame_tstates)
        ret = self.call_cmd(
            CX_CMD_SEARCH,
            cycles=cycles,
            abort_after_frames=abort_after_frames,
            abort_event=abort_event,
            start_ticks=start_ticks,
        )
        return {
            "ret": ret,
            "status": self.status,
            "move": self.move,
            "move_bin": self.move_bin,
            "score": self.score,
            "depth": self.depth,
            "nodes": self.nodes,
            "pv": list(self.pv),
            "elapsed": self.elapsed,
        }
