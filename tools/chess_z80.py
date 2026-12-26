"""Run a production CX5 image with a PAL Spectrum interrupt clock."""

import functools
from pathlib import Path
import struct

import z80

from build_cx5 import (
    CLASSIC_HIGH, CLASSIC_RELAC_AT, CLASSIC_RELAC_SIZE, CLASSIC_SIZE,
    CLASSIC_THINK_AT, CLASSIC_THINK_VARS, CLASSIC_WORK_END, CLASSIC_WORKSPACE,
    HIGH, IM2, NEXT_HIGH, NEXT_SIZE, SPECTRANEXT_SIZE, SPXN_EVAL, SPXN_HIGH,
    SPXN_RELAC_AT, SPXN_RELAC_SIZE, SPXN_WIN_A, SPXN_WORK_END, SPXN_WORKSPACE,
    THINK_AT, THINK_VARS_SIZE, classic_relac, memory_map,
)
import gen_nn32


@functools.lru_cache(maxsize=1)
def default_nn32():
    """Cached 8-bank NN32 payload and Z80N instruction offsets for Next 2 MB."""
    blob, _ = gen_nn32.build_banks(defines={"NN_BH_HI": 0x3E, "NN_STACK_OK_VAR": 0x6EFF})
    spots = gen_nn32.z80n_spots(defines={"NN_BH_HI": 0x3E, "NN_STACK_OK_VAR": 0x6EFF})
    return blob, spots

FRAME = 69888
BUDGET = (484 * 2 + 5) * FRAME


def snapshot(board):
    cells = "".join(
        p.symbol() if (p := board.piece_at(i ^ 56)) else "." for i in range(64)
    )
    rights = sum(1 << i for i, c in enumerate("KQkq") if c in board.castling_xfen())
    ep = 255 if board.ep_square is None else board.ep_square ^ 56
    return cells.encode("ascii") + bytes((not board.turn, rights, ep))


def guard_writes(cpu, target, mapped=None, answer=None):
    """Trap writes outside CX5's memory while its code is executing."""
    cartridge = target == "Spectranext"
    # CX5 patches its own instructions. Keep input, vectors and bank metadata
    # protected. Only forbidden addresses need a Python callback.
    if target == "Classic":
        writable = [
            (0x200A, 0x2010), (0x2053, 0x3000), (0x3000, 0x3BE0),
            (0x5B00, 0x5C00),
            (0x6500, 0x65CC if mapped is not None else 0x65C0),
            (0x9000, CLASSIC_THINK_AT),
            (0x3E00, 0x3FC0),
            (CLASSIC_WORKSPACE, CLASSIC_WORK_END),
        ]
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
            (0, 0x2000),  # the transposition table, a page at a time
            (0x200A, 0x2010), (0x2053, 0x4000), (0x9000, 0xC000),
            (0x63C0, 0x6480), (0x6500, 0x65C0), (0x6640, 0x67C0),  # EV_B1/B2/W
            (0x6800, 0x6F80), (0x7000, 0x7E00),  # ARENA, EVAL/ROWS, stack below IM2
        ]
    else:
        writable = [
            (0x200A, 0x2010), (0x2053, 0x3000), (0x9000, 0xBC00),
            (0x6500, 0x65C0), (0x6640, 0x67C0),  # EV_B2/W
            (0x5DC0, 0x5E80),  # EV_B1
            (0x3000, 0x3BE0), (0x6800, 0x6F80),
        ]
    cpu.mark_addrs(0, 65536, cpu.WRITE_MARK)
    for first, end in writable:
        cpu.unmark_addrs(first, end - first, cpu.WRITE_MARK)
    for row in range(5):  # trace.inc draws four pairs, one column apart
        for pair in range(4):
            cpu.unmark_addrs(0x4AD3 + row * 256 + pair * 3, 2, cpu.WRITE_MARK)
    if mapped is not None:
        cpu.unmark_addrs(0x599F, 1, cpu.WRITE_MARK)  # THINK ink
        for row in range(4):
            cpu.unmark_addrs(0x4A9F + row * 256, 1, cpu.WRITE_MARK)

    mem = cpu.memory
    # THINK's thread, stack and interrupt routine live in page 90 (Next), 0xB300 (Classic), Page 4 / 0x6E09 (SpectraNext).
    isr, stack = (
        (0x8000, 0x8000)
        if target == "Next"
        else (
            (0x6E09 if cartridge else CLASSIC_THINK_AT, 0xFB00 if cartridge else CLASSIC_WORK_END)
            if mapped is not None
            else (0x2121, CLASSIC_WORK_END if target == "Classic" else 0xFA00)
        )
    )

    def write(address, value):
        pc = cpu.pc  # z80 has already fetched the operands
        if mapped is not None and (not mapped() or not any(lo <= pc < hi for lo, hi in code)):
            mem[address] = value
            return
        # Bridge setup of CX5's request block (0x2006..0x2009, 0x2010..0x2052) and
        # copying the 8-byte answer back to app_workspace from THINK's own page are
        # allowed, while CX5 code itself cannot mutate inputs or app RAM.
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
        if target == "Next" and 0x8000 <= pc < 0xA000 and 0x8026 <= address < 0xA000:
            mem[address] = value
            return
        # CALL, saved IX/IY and an interrupt can precede the private stack.
        if address >= stack and cpu.sp - 2 <= address < cpu.sp:
            mem[address] = value
            return
        if (pc in (isr + 8, 0x2121 + 8) or (cartridge and pc in (0x6E09 + 8, 0x2121 + 8))) and address in (
            0x5C78,
            0x5C79,
        ):  # cpu_isr / think_isr / nn_isr / spxn_think_isr
            mem[address] = value
            return
        if pc == isr + 12 and address >= stack and cpu.sp <= address <= cpu.sp + 1:
            mem[address] = value
            return
        where = f"next PC={pc:#06x}"
        if mem[pc - 3] in (0x22, 0x32) and struct.unpack_from("<H", mem, pc - 2)[0] == address:
            where = f"PC={pc - 3:#06x} ({where})"
        raise AssertionError(f"CX5 {target} illegal write at {address:#06x}, {where}")

    # In a linked game the bridge and ISR can also run with CX5 mapped.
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


class Z80Engine:
    def __init__(self, file, guard=False, kpk=None, ram_2mb=True, wrap_7bit=False, nn32=None):
        self.image = Path(file).read_bytes()
        self.guard = guard
        self.kpk = kpk
        self.ram_2mb = ram_2mb
        self.wrap_7bit = wrap_7bit
        self.nn32 = nn32
        self.keys = ()  # half-rows whose first key is held: 0x7F SPACE, 0xFE CAPS SHIFT
        self.reset()

    def reset(self):
        """Forget the previous game, as the firmware does at CPU START."""
        self.spans = memory_map(self.image)
        self.tt_pages_mem = {}
        self.nn_pages_mem = None
        if len(self.image) == NEXT_SIZE and type(self) is Z80Engine:
            blob, spots = default_nn32()
            src = self.nn32 if self.nn32 is not None else blob
            assert src[8 * 8192 : 9 * 8192] == blob[8 * 8192 : 9 * 8192], "NN32 page 104 spots mismatch"
            self.nn_pages_mem = {
                96 + i: bytearray(src[8192 * i : 8192 * (i + 1)]) for i in range(16)
            }
            self._nn_ro = {p: bytes(self.nn_pages_mem[p]) for p in gen_nn32.NN32_RO_PAGES}
            self._nn_spots = spots

    def table_pages(self, machine):
        """The emulated Z80 lacks NEXTREG/Z80N: map Next MMUs, KPK, and NN32."""
        if len(self.image) != NEXT_SIZE:
            return {}
        pages = self.tt_pages_mem
        nn = self.nn_pages_mem
        page = None
        mmu4 = 90
        mmu6 = 0
        mmu7 = 1
        p90_mem = bytearray(8192)
        p0_mem = bytearray(8192)
        p1_mem = bytearray(8192)

        def flush():
            if page is None:
                return
            if self.kpk is not None and 92 <= page < 95:
                expected = self.kpk[(page - 92) * 8192 : (page - 91) * 8192]
                assert bytes(machine.memory[:0x2000]) == expected, f"KPK page {page} modified"
                return
            if page in self._nn_ro:
                assert bytes(machine.memory[:0x2000]) == self._nn_ro[page], f"NN32 page {page} modified"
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
                assert self.ram_2mb, f"NN32 page {nxt} mapped on 1 MB Next"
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
                        assert self.ram_2mb and nxt in nn, f"unexpected MMU4 page {nxt}"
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
                        assert self.ram_2mb and (nxt in gen_nn32.NN32_T0_PAGES or 96 <= nxt < 102), (
                            f"unexpected MMU6 page {nxt}"
                        )
                        machine.set_memory_block(0xC000, self._nn_ro[nxt])
                    mmu6 = nxt
            elif reg == 0x57:
                if nxt != mmu7:
                    if mmu7 == 1:
                        p1_mem[:] = machine.memory[0xE000:0x10000]
                    else:
                        assert bytes(machine.memory[0xE000:0x10000]) == self._nn_ro[mmu7]
                    if nxt == 1:
                        machine.set_memory_block(0xE000, bytes(p1_mem))
                    else:
                        assert self.ram_2mb and nxt in gen_nn32.NN32_T1_PAGES, f"unexpected MMU7 page {nxt}"
                        machine.set_memory_block(0xE000, self._nn_ro[nxt])
                    mmu7 = nxt
            else:
                raise AssertionError(f"unexpected NEXTREG {reg:#x}={nxt}")

        def select(m):
            pc = m.pc
            if pc >= 0x8000 and mmu4 != 90 and pc not in cx5_spots:
                return False
            if pc not in cx5_spots:
                return False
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

        self._spot_t = 0

        def handle_spot(m):
            pc = m.pc
            if mmu4 == 104 and pc in self._nn_spots:
                op = self._nn_spots[pc]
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
                return select(m)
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
                or (at + 3 < len(blob) and blob[at + 1] == 0x91 and blob[at + 2] == 0x54)
            )
        }
        self._flush_mmu0 = flush
        all_pcs = cx5_spots | set(self._nn_spots)
        return {pc: handle_spot for pc in all_pcs}

    def execute(self, position, cycles=BUDGET, depth=None, start=0, observers=None):
        machine = z80.Z80Machine()
        if self.guard:
            guard_writes(machine, {
                CLASSIC_SIZE: "Classic", NEXT_SIZE: "Next", SPECTRANEXT_SIZE: "Spectranext"
            }.get(len(self.image), "Reference"))
        mem = machine.memory
        # The firmware leaves anything in the RAM it lends.
        machine.set_memory_block(0x1000, b"\xa5" * 0xB000)
        for address, data in self.spans:
            machine.set_memory_block(address, data)
        bank = 14
        if len(self.image) == CLASSIC_SIZE:
            bank13 = bytearray(8192)
            off = CLASSIC_RELAC_AT - 0x2000
            bank13[off : off + CLASSIC_RELAC_SIZE] = classic_relac()[0]
            bank14 = bytearray(8192)

            def out(port, value):
                nonlocal bank
                if (port & 255) == 0xE3 and value == 0:
                    assert bank == 14, (port, value, bank)
                    return
                assert (port & 255) == 0xE3 and value in (0x8D, 0x8E), (port, value)
                target = value & 63
                if target != bank:
                    if bank == 14:
                        bank14[:] = mem[0x2000:0x4000]
                    mem[0x2000:0x4000] = bank13 if target == 13 else bank14
                    bank = target

            machine.set_output_callback(out)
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
                assert not m.iff1, "SETPAGEA with interrupts enabled"
                assert m.a in (0xC4, 0xD1), hex(m.a)
                assert 0xE500 <= m.sp < 0xF500, hex(m.sp)
                ret = struct.unpack_from("<H", mem, m.sp)[0]
                assert 0x9000 <= ret < 0xB000, hex(ret)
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
        # LD A,$7e (page 89 on Next) or $c0 / LD I,A / IM 2 / EI / CALL $2000 / DI
        im2_page = 0x7E if len(self.image) == NEXT_SIZE else 0xC0
        if len(self.image) != NEXT_SIZE:
            machine.set_memory_block(0xC000, IM2)
        machine.set_memory_block(0xC200, bytes((0x3E, im2_page)) + bytes.fromhex("ed47 ed5e fb cd0020 f3"))
        machine.pc, machine.sp = 0xC200, 0xFDF0
        machine.set_breakpoint(0xC20B)
        observers = self.table_pages(machine) | (observers or {})
        self._last_mmu0_flush = getattr(self, "_flush_mmu0", None)
        for pc in observers:
            machine.set_breakpoint(pc)
        # A match may impose a tighter per-move cap than LEVEL's adaptive clock.
        stop = cycles - 5 * FRAME
        machine.set_input_callback(
            lambda port: 254 if (elapsed >= stop or (port >> 8) in self.keys) else 255
        )
        mem[0x2010:0x2053] = position
        limit = struct.unpack_from("<H", mem, 0x2006)[0]
        frames = min(limit, cycles // FRAME - 5)
        if frames < 1:
            raise ValueError("Insufficient budget for the frame clock")
        struct.pack_into("<H", mem, 0x2006, frames)
        depths = mem[0x2009]
        if depth is not None:
            mem[0x2009] = depth
        struct.pack_into("<H", mem, 0x5C78, start)
        elapsed = 0
        tick = FRAME
        self._spot_t = 0
        while machine.pc != 0xC20B:
            before = machine.frame_tick
            machine.ticks_to_stop = max(1, tick - elapsed)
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
            # The emulator rounds a slice to the last instruction and wraps at 100k.
            elapsed += (machine.frame_tick - before) % 100000
            if elapsed >= tick:
                # INT stays asserted for the first 32 T, including DD/FD prefixes.
                steps = 0
                while elapsed < tick + 32 and machine.pc != 0xC20B:
                    steps += 1
                    assert steps < 64, f"INT window stuck at {machine.pc:#06x}"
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
                tick += FRAME
            if elapsed > cycles:
                raise TimeoutError(f"CX5 at {machine.pc:#06x} after {elapsed} T")
        if machine.sp != 0xFDF0 or bytes(mem[0x2010:0x2053]) != position:
            raise RuntimeError("Search changed caller stack or position")
        if len(self.image) == CLASSIC_SIZE:
            assert bank == 14, bank
        if spxn_relac_end is not None:
            assert spxn_page_a == 0xC4, hex(spxn_page_a)
        struct.pack_into("<H", mem, 0x2006, limit)
        mem[0x2009] = depths
        if self._last_mmu0_flush is not None:
            self._last_mmu0_flush()
        # The firmware keeps the engine's pages, including its recent positions.
        self.spans = [(a, bytes(mem[a : a + len(data)])) for a, data in self.spans]
        self.elapsed = elapsed
        self.frames = (struct.unpack_from("<H", mem, 0x5C78)[0] - start) & 65535
        self.depth, self.status, self.nodes = struct.unpack_from("<BBI", mem, 0x200A)
        self.score = struct.unpack_from("<h", mem, 0x2059)[0]
        self.move = bytes(mem[0x2053:0x2059]).split(b"\0")[0].decode("ascii")
        return self.move, elapsed

    def choose(self, board, cycles):
        return self.execute(snapshot(board), cycles)
