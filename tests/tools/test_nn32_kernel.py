#!/usr/bin/env python3
"""Verify the Z80N CX+2.0 3xH128 Q-split NNUE kernel (P104+P105+P14) against Python reference math."""

from __future__ import annotations

import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TOOLS_DIR = ROOT / "asm/vendor/cx-engine/tools"
PYCHESS_DIR = ROOT / "build" / "pychess"
sys.path.insert(0, str(TOOLS_DIR))
if PYCHESS_DIR.exists():
    sys.path.insert(0, str(PYCHESS_DIR))

import build_engine
import chess
import gen_nn32
import z80

PAGE_SIZE = gen_nn32.PAGE_SIZE
BH_HI = 0x3E
IRQ_FLAG_ADDR = 0x6EFE
STACK_OK_ADDR = 0x6EFF
CALL_TRAMPOLINE = 0x7CF0
RETURN_SENTINEL = 0x7CFA
FRAMES_COUNTER = 0x5C78

NX = {0x30: 2, 0x31: 2, 0x32: 2, 0x33: 2, 0x92: 3, 0x91: 4}


def net_id_of(board: chess.Board) -> int:
    pieces = board.piece_map().values()
    if len(pieces) >= 25:
        return 2
    return 1 if any(pc.piece_type == chess.QUEEN for pc in pieces) else 0


def load_reference():
    model = gen_nn32.load_nqv3()
    assert (model.n_nets, model.h, model.kb, model.ob, model.phase_rule, model.own_mode, model.r_shift) == (
        3, 128, 1, 1, 5, 0, 1
    ), model
    sb = lambda x: x - 256 if x > 127 else x
    q_nets = []
    b1_nets = []
    t_nets = []
    cst_nets = []
    for sub in model.nets:
        q_nets.append([[sb(x) for x in sub.w_raw[i * 128 : (i + 1) * 128]] for i in range(768)])
        b1_nets.append(list(sub.b1_raw))
        t_nets.append(sub.t_raw)
        cst_nets.append(sub.cst[0])

    def acc(board: chess.Board, net_id: int) -> bytes:
        q = q_nets[net_id]
        aw = list(b1_nets[net_id])
        ab = list(b1_nets[net_id])
        for sq, pc in board.piece_map().items():
            sq64 = sq ^ 56
            b = 0 if pc.color else 1
            k = pc.piece_type - 1
            rw = q[(b * 6 + k) * 64 + sq64]
            rb = q[((b ^ 1) * 6 + k) * 64 + (sq64 ^ 56)]
            for j in range(128):
                aw[j] = (aw[j] + rw[j]) & 255
                ab[j] = (ab[j] + rb[j]) & 255
        return bytes(aw + ab)

    def net(board: chess.Board, net_id: int) -> int:
        a = acc(board, net_id)
        own, oth = (a[:128], a[128:]) if board.turn else (a[128:], a[:128])
        t_raw = t_nets[net_id]
        t0_off = 0
        t1_off = 128 * 256
        s = sum(t_raw[t0_off + 256 * j + own[j]] + t_raw[t1_off + 256 * j + oth[j]] for j in range(128))
        s = (s + cst_nets[net_id]) & 0xFFFF
        if s >= 32768:
            s -= 65536
        return s >> model.r_shift

    return model, acc, net


def sq_mb(sq: int) -> int:
    s = sq ^ 56
    return 0x44 + (s >> 3) * 16 + (s & 7)


def piece_code(pc: chess.Piece) -> int:
    return pc.piece_type | (0 if pc.color else 0x80)


def write_bh(mem, board: chess.Board) -> None:
    base = BH_HI << 8
    for i in range(256):
        mem[base + i] = 0x7F
    w_slot = 0
    b_slot = 16
    for sq in chess.SQUARES:
        pc = board.piece_at(sq)
        if pc is None:
            continue
        mb = sq_mb(sq)
        mem[base + mb] = piece_code(pc)
        if pc.color:
            assert w_slot < 16
            mem[base + w_slot] = mb
            w_slot += 1
        else:
            assert b_slot < 32
            mem[base + b_slot] = mb
            b_slot += 1


def write_frame_meta(mem, ix: int, board: chess.Board, ply: int, left: int, flags: int) -> None:
    mem[ix + 0] = 0x00 if board.turn else 0x80
    mem[ix + 5] = ply
    mem[ix + 14] = left
    mem[ix + 36] = flags


def write_parent_move(mem, parent_ix: int, board_before: chess.Board, move: chess.Move | None) -> None:
    for off in (15, 16, 17, 18, 19, 22, 23, 24, 51):
        mem[parent_ix + off] = 0
    if move is None:
        return
    mover = board_before.piece_at(move.from_square)
    assert mover is not None
    mcode = piece_code(mover)
    pcode = ((0 if mover.color else 0x80) | move.promotion) if move.promotion else mcode
    mem[parent_ix + 15] = sq_mb(move.from_square)
    mem[parent_ix + 16] = mcode
    mem[parent_ix + 17] = sq_mb(move.to_square)
    mem[parent_ix + 18] = pcode
    if board_before.is_en_passant(move):
        ep_sq = (move.to_square & 7) + (move.from_square & 56)
        ep_mb = sq_mb(ep_sq)
        mem[parent_ix + 22] = ep_mb
        mem[parent_ix + 51] = ep_mb
    elif board_before.is_castling(move):
        rank_base = move.from_square & 56
        if chess.square_file(move.to_square) == 6:
            r_from, r_to = rank_base + 7, rank_base + 5
        else:
            r_from, r_to = rank_base + 0, rank_base + 3
        rf_mb = sq_mb(r_from)
        mem[parent_ix + 23] = rf_mb
        mem[parent_ix + 24] = sq_mb(r_to)
        mem[parent_ix + 51] = rf_mb
    else:
        cap = board_before.piece_at(move.to_square)
        mem[parent_ix + 19] = piece_code(cap) if cap else 0


class Harness:
    def __init__(
        self,
        pages: dict[int, bytes],
        meta: dict,
        sym: dict[str, int],
        spots104: dict[int, int],
        spots105: dict[int, int],
        p14_image: bytes,
    ):
        self.sym = sym
        self.spots104 = spots104
        self.spots105 = spots105
        self.ro_pages = set(meta["ro_pages"])
        self.ro_orig = {p: pages[p] for p in self.ro_pages}
        self.pages = {p: bytearray(b) for p, b in pages.items()}
        self.ram_p0 = bytes((0x30 + (i & 15)) for i in range(PAGE_SIZE))
        self.ram_p1 = bytes((0x50 + (i & 15)) for i in range(PAGE_SIZE))
        self.guard_mmu2 = bytes((0x70 + (i & 15)) for i in range(PAGE_SIZE))
        self.guard_mmu5 = bytes((0x90 + (i & 15)) for i in range(PAGE_SIZE))

        self.p14_ed33 = set()
        for lo, hi in ((0x212D, 0x232F), (0x2B1E, 0x2B7F), (0x3140, 0x3211)):
            for addr in range(lo, hi - 1):
                if p14_image[addr - 0x2000] == 0xED and p14_image[addr - 0x2000 + 1] == 0x33:
                    self.p14_ed33.add(addr)
        assert len(self.p14_ed33) == 64, len(self.p14_ed33)

        self.m = z80.Z80Machine()
        self.mmu = {0: 0xFF, 1: 14, 2: 10, 3: 89, 4: 90, 5: 91, 6: 0, 7: 1}
        mem = self.m.memory
        self.m.set_memory_block(0x0000, b"\xA5" * PAGE_SIZE)
        self.m.set_memory_block(0x2000, p14_image)
        self.m.set_memory_block(0x2121, b"\xC3\x00\x80")  # jp nn_isr
        self.m.set_memory_block(0x4000, self.guard_mmu2)
        mem[FRAMES_COUNTER : FRAMES_COUNTER + 2] = b"\x00\x00"
        self.m.set_memory_block(0x6000, b"\x00" * PAGE_SIZE)
        self.m.set_memory_block(0x7E00, b"\x21" * 257)
        self.m.set_memory_block(0x8000, bytes(self.pages[104]))
        self.m.set_memory_block(0xA000, self.guard_mmu5)
        self.m.set_memory_block(0xC000, self.ram_p0)
        self.m.set_memory_block(0xE000, self.ram_p1)

        for pc in self.p14_ed33 | set(self.spots104) | set(self.spots105):
            self.m.set_breakpoint(pc)
        self.m.set_breakpoint(RETURN_SENTINEL)

    def _map_mmu(self, reg: int, page: int) -> None:
        slot = reg - 0x50
        old = self.mmu[slot]
        mem = self.m.memory
        if slot == 4:
            if old in (104, 105):
                self.pages[old][:] = mem[0x8000:0xA000]
            assert page in (90, 104, 105) and page != self.mmu[7], (slot, page, self.mmu)
            if page in (104, 105):
                self.m.set_memory_block(0x8000, bytes(self.pages[page]))
        elif slot == 0:
            assert page in self.ro_pages, f"unexpected MMU0 page {page}"
            self.m.set_memory_block(0x0000, bytes(self.pages[page]))
        elif slot == 6:
            if old in self.ro_pages:
                assert bytes(mem[0xC000:0xE000]) == self.ro_orig[old], f"RO page {old} modified"
            assert page == 0 or page in self.ro_pages, f"unexpected MMU6 page {page}"
            self.m.set_memory_block(0xC000, bytes(self.pages[page]) if page else self.ram_p0)
        elif slot == 7:
            if old == 104:
                self.pages[104][:] = mem[0xE000:0x10000]
            elif old in self.ro_pages:
                assert bytes(mem[0xE000:0x10000]) == self.ro_orig[old], f"RO page {old} modified"
            assert page in (1, 104) or page in self.ro_pages, f"unexpected MMU7 page {page}"
            if page == 1:
                self.m.set_memory_block(0xE000, self.ram_p1)
            elif page == 104:
                assert self.mmu[4] != 104
                self.m.set_memory_block(0xE000, bytes(self.pages[104]))
            else:
                self.m.set_memory_block(0xE000, bytes(self.pages[page]))
        else:
            raise AssertionError(f"unexpected MMU write reg={reg:#x} page={page}")
        self.mmu[slot] = page

    def _run_entry(
        self,
        entry_addr: int,
        *,
        mmu4_page: int,
        mmu7_page: int = 1,
        ix: int = 0x6A00,
        iy: int = 0x5C3A,
        irq_period: int | None = None,
        expect_di: bool = True,
    ) -> tuple[int, int, int, int, int, int]:
        m = self.m
        mem = m.memory
        self._map_mmu(0x54, mmu4_page)
        self._map_mmu(0x57, mmu7_page)
        tramp = bytes((
            0x3E, 0x7E, 0xED, 0x47, 0xED, 0x5E, 0xFB,
            0xCD, entry_addr & 255, entry_addr >> 8,
            0x76, 0x00, 0x00,
        ))
        mem[CALL_TRAMPOLINE : CALL_TRAMPOLINE + len(tramp)] = tramp
        m.pc = CALL_TRAMPOLINE
        m.sp = 0x7DF0
        m.ix = ix
        m.iy = iy

        ticks = 0
        irqs = 0
        next_irq = irq_period if irq_period else 10**9
        frames_before = int.from_bytes(mem[FRAMES_COUNTER : FRAMES_COUNTER + 2], "little")
        mmu2_a = bytes(mem[0x4000:FRAMES_COUNTER])
        mmu2_b = bytes(mem[FRAMES_COUNTER + 2 : 0x6000])
        mmu5_before = bytes(mem[0xA000:0xC000])

        def exec_spot() -> bool:
            nonlocal ticks
            if m.pc in self.p14_ed33:
                m.bc = (m.bc + m.a) & 0xFFFF
                ticks += 8
                m.pc = (m.pc + 2) & 0xFFFF
                return True
            spots = self.spots104 if self.mmu[4] == 104 else (self.spots105 if self.mmu[4] == 105 else {})
            if m.pc not in spots:
                return False
            op = spots[m.pc]
            if op == 0x31:
                m.hl = (m.hl + m.a) & 0xFFFF
                ticks += 8
            elif op == 0x32:
                m.de = (m.de + m.a) & 0xFFFF
                ticks += 8
            elif op == 0x33:
                m.bc = (m.bc + m.a) & 0xFFFF
                ticks += 8
            elif op == 0x30:
                m.de = ((m.de >> 8) * (m.de & 0xFF)) & 0xFFFF
                ticks += 8
            elif op == 0x92:
                self._map_mmu(mem[m.pc + 2], m.a)
                ticks += 17
            elif op == 0x91:
                self._map_mmu(mem[m.pc + 2], mem[m.pc + 3])
                ticks += 20
            else:
                raise AssertionError(hex(op))
            m.pc = (m.pc + NX[op]) & 0xFFFF
            return True

        while m.pc != RETURN_SENTINEL:
            before = m.frame_tick
            if irq_period:
                m.ticks_to_stop = max(1, min(1000, next_irq - ticks))
            else:
                m.ticks_to_stop = 200000
            m.run()
            ticks += (m.frame_tick - before) % 100000
            if m.pc != RETURN_SENTINEL and exec_spot():
                continue
            if m.pc != RETURN_SENTINEL and ticks >= next_irq:
                limit = next_irq + 32
                steps = 0
                while ticks < limit and m.pc != RETURN_SENTINEL:
                    steps += 1
                    assert steps < 64, f"INT window stuck at {m.pc:#06x}"
                    before = m.frame_tick
                    accepted = m.on_handle_active_int()
                    if not accepted:
                        if not exec_spot():
                            m.ticks_to_stop = 1
                            m.run()
                    ticks += (m.frame_tick - before) % 100000
                    if accepted:
                        irqs += 1
                        break
                next_irq += irq_period
            elif m.pc != RETURN_SENTINEL:
                m.step_over_breakpoint()

        assert m.sp == 0x7DF0, hex(m.sp)
        assert m.ix == ix and m.iy == iy, (hex(m.ix), hex(m.iy))
        cf = m.f & 1
        if expect_di and not cf:
            assert not m.iff1, "nn_init/nn_eval must return with DI"
        assert self.mmu[1] == 14 and self.mmu[2] == 10 and self.mmu[3] == 89 and self.mmu[5] == 91
        assert self.mmu[6] == 0, self.mmu
        assert bytes(mem[0xC000:0xE000]) == self.ram_p0
        assert bytes(mem[0x4000:FRAMES_COUNTER]) == mmu2_a
        assert bytes(mem[FRAMES_COUNTER + 2 : 0x6000]) == mmu2_b
        assert bytes(mem[0xA000:0xC000]) == mmu5_before
        frames_after = int.from_bytes(mem[FRAMES_COUNTER : FRAMES_COUNTER + 2], "little")
        assert (frames_after - frames_before) & 0xFFFF == irqs, (frames_before, frames_after, irqs)

        # Flush MMU7 and MMU4 back to page backing store.
        self._map_mmu(0x57, 1)
        assert bytes(mem[0xE000:0x10000]) == self.ram_p1
        self._map_mmu(0x54, 90)
        d_signed = m.hl - (65536 if m.hl >= 32768 else 0)
        return d_signed, m.a, m.b, m.c, cf, irqs

    def call_init(self, *, irq_period: int | None = None) -> tuple[int, int, int, int]:
        _, irq_a, b_reg, c_reg, _, irqs = self._run_entry(
            0x8020, mmu4_page=105, mmu7_page=104, irq_period=irq_period, expect_di=True
        )
        assert self.m.memory[IRQ_FLAG_ADDR] == 0
        return irq_a, b_reg, c_reg, irqs

    def call_eval(
        self,
        *,
        ix: int = 0x6A00,
        iy: int = 0x5C3A,
        irq_period: int | None = None,
    ) -> tuple[int, int, int, bool]:
        d_signed, irq_a, _, _, cf, irqs = self._run_entry(
            0x8023, mmu4_page=104, mmu7_page=1, ix=ix, iy=iy, irq_period=irq_period, expect_di=True
        )
        used_cold = bool(cf)
        if cf:
            _, _, _, _, _, irqs_c = self._run_entry(
                0x8023, mmu4_page=105, mmu7_page=104, ix=ix, iy=iy, irq_period=irq_period, expect_di=False
            )
            d_signed, irq_a, _, _, cf2, irqs_g = self._run_entry(
                0x8026, mmu4_page=104, mmu7_page=1, ix=ix, iy=iy, irq_period=irq_period, expect_di=True
            )
            assert cf2 == 0
            irqs += irqs_c + irqs_g
        assert self.m.memory[IRQ_FLAG_ADDR] == 0
        return d_signed, irq_a, irqs, used_cold

    def acc_slice(self, ply: int) -> bytes:
        base = self.sym["acc_buf"] - 0x8000 + 256 * ply
        return bytes(self.pages[104][base : base + 256])


def random_board(rng: random.Random, plies: int) -> chess.Board:
    b = chess.Board()
    for _ in range(plies):
        if b.is_game_over():
            break
        b.push(rng.choice(list(b.legal_moves)))
    return b


def main() -> int:
    model, ref_acc, ref_net = load_reference()
    defines = {"NN_BH_HI": BH_HI, "NN_STACK_OK_VAR": STACK_OK_ADDR}
    pages, sym, meta = gen_nn32.build_pages(defines=defines)
    spots104, spots105 = gen_nn32.z80n_spots(defines=defines)
    p14_image = build_engine.shatranj_next()[0][:PAGE_SIZE]
    assert sym["nn_eval_vec"] == 0x8023 and sym["nn_gp_run_vec"] == 0x8026
    assert meta["total_pages"] == 62 and len(meta["ro_pages"]) == 60

    h = Harness(pages, meta, sym, spots104, spots105, p14_image)
    rng = random.Random(20261230)

    # 1. Root init across 60 diverse positions covering all 3 Q-split nets (net0 -Q, net1 +Q, net2 >=25p).
    extra_roots = [
        "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1",           # net 2 (32p)
        "r1bqk2r/pppp1ppp/2n2n2/2b1p3/2B1P3/5N2/PPPP1PPP/RNBQ1RK1 b kq - 0 5",  # net 2 (32p)
        "r2q1rk1/ppp2ppp/2n1bn2/3p4/3P4/2N1BN2/PPP2PPP/R2Q1RK1 w - - 0 10",   # net 1 (24p +Q)
        "r4rk1/ppp2ppp/2n1bn2/3p4/3P4/2N1BN2/PPP2PPP/R4RK1 w - - 0 12",       # net 0 (22p -Q)
        "4k3/ppp2ppp/8/8/8/8/PPP2PPP/4K3 w - - 0 1",                          # net 0 (14p -Q)
        "4k3/ppp2ppp/8/3q4/3Q4/8/PPP2PPP/4K3 b - - 0 1",                      # net 1 (16p +Q)
        "r2qk2r/ppp2ppp/2n2n2/3p4/3P4/2N2N2/PPP2PPP/R2QKB1R w KQkq - 0 1",    # net 2 (25p)
        "r4rk1/pp3ppp/2n2n2/3p4/3P4/2N2N2/PP3PPP/R4RK1 b - - 0 1",            # net 0 (20p -Q)
        "3q1rk1/pp3ppp/5n2/3p4/3P4/5N2/PP3PPP/3Q1RK1 w - - 0 1",              # net 1 (18p +Q)
        "r1b2rk1/pp3ppp/2n5/3p4/3P4/2N5/PP3PPP/R1B2RK1 w - - 0 1",            # net 0 (18p -Q)
    ]
    seen_nets = set()
    for i in range(60):
        b = chess.Board(extra_roots[i]) if i < len(extra_roots) else random_board(rng, rng.randrange(1, 90))
        nid = net_id_of(b)
        seen_nets.add(nid)
        write_bh(h.m.memory, b)
        _, b_reg, c_reg, _ = h.call_init(irq_period=(1200 if i % 10 == 0 else None))
        assert h.m.memory[STACK_OK_ADDR] == 0
        assert b_reg == ((nid << 2) | model.own_mode), (i, nid, b_reg)
        assert c_reg == gen_nn32.NN32_NET_SALTS[nid], (i, nid, c_reg)
        assert h.acc_slice(0) == ref_acc(b, nid), f"root acc mismatch #{i}: {b.fen()}"
        write_frame_meta(h.m.memory, 0x6A00, b, ply=0, left=5, flags=2)
        got, _, _, used_cold = h.call_eval(ix=0x6A00)
        assert not used_cold
        want = ref_net(b, nid)
        assert got == want, f"ply=0 net mismatch #{i} (net {nid}): got {got}, want {want}"
    assert seen_nets == {0, 1, 2}, seen_nets

    # 2. Normal & king moves (400 cases, 0->1->2->3 stored+leaf+fast-path, quiet+capture, king stays hot!).
    normal_cases = []
    while len(normal_cases) < 400:
        b0 = random_board(rng, rng.randrange(2, 80))
        if b0.is_game_over():
            continue
        m1 = rng.choice(list(b0.legal_moves))
        b1 = b0.copy()
        b1.push(m1)
        if b1.is_game_over():
            continue
        m2 = rng.choice(list(b1.legal_moves))
        b2 = b1.copy()
        b2.push(m2)
        ms3 = [m for m in b2.legal_moves if not m.promotion and not b2.is_castling(m) and not b2.is_en_passant(m)]
        if not ms3:
            continue
        caps = [m for m in ms3 if b2.is_capture(m)]
        king_mvs = [m for m in ms3 if b2.piece_type_at(m.from_square) == chess.KING]
        if king_mvs and rng.random() < 0.25:
            m3 = rng.choice(king_mvs)
        elif caps and rng.random() < 0.5:
            m3 = rng.choice(caps)
        else:
            m3 = rng.choice(ms3)
        normal_cases.append((b0, m1, m2, m3))

    hot_king_moves = 0
    for i, (b0, m1, m2, m3) in enumerate(normal_cases):
        nid = net_id_of(b0)
        write_bh(h.m.memory, b0)
        h.call_init()
        write_frame_meta(h.m.memory, 0x6A00, b0, ply=0, left=8, flags=2)
        b1 = b0.copy()
        b1.push(m1)
        b2 = b1.copy()
        b2.push(m2)
        write_parent_move(h.m.memory, 0x6A00, b0, m1)
        write_frame_meta(h.m.memory, 0x6A00 + 52, b1, ply=1, left=4, flags=0)
        write_parent_move(h.m.memory, 0x6A00 + 52, b1, m2)
        write_frame_meta(h.m.memory, 0x6A00 + 104, b2, ply=2, left=4, flags=0)
        write_bh(h.m.memory, b2)
        got2, _, _, _ = h.call_eval(ix=0x6A00 + 104)
        assert got2 == ref_net(b2, nid) and h.acc_slice(2) == ref_acc(b2, nid)
        assert h.m.memory[STACK_OK_ADDR] == 2

        b3 = b2.copy()
        b3.push(m3)
        write_parent_move(h.m.memory, 0x6A00 + 104, b2, m3)
        write_bh(h.m.memory, b3)
        want = ref_net(b3, nid)
        want_acc = ref_acc(b3, nid)
        is_king = b2.piece_type_at(m3.from_square) == chess.KING
        for left in (0, 2, 250):
            h.m.memory[STACK_OK_ADDR] = 2
            write_frame_meta(h.m.memory, 0x6A00 + 156, b3, ply=3, left=left, flags=0)
            got, _, _, used_cold = h.call_eval(ix=0x6A00 + 156)
            assert got == want, f"normal #{i} left={left}: got {got}, want {want}"
            assert not used_cold, f"normal/king move unexpectedly used cold path #{i} {m3.uci()}"
            if is_king and left == 0:
                hot_king_moves += 1
            if 1 <= left < 128:
                assert h.acc_slice(3) == want_acc, f"normal stored acc #{i}"
                assert h.m.memory[STACK_OK_ADDR] == 3
    assert hot_king_moves > 20, hot_king_moves

    # 3. Special moves: promotions (quiet & capture), castling (K/Q/k/q), EP (W/B) -> P105 cold fallback.
    special_fens = [
        "3rk3/4P3/8/8/8/8/8/4K3 w - - 0 1",     # white quiet + capture promos
        "4k3/8/8/8/8/8/3p4/2Q1K3 b - - 0 1",     # black quiet + capture promos
        "r3k2r/8/8/8/8/8/8/R3K2R w KQkq - 0 1",  # white K/Q castling
        "r3k2r/8/8/8/8/8/8/R3K2R b KQkq - 0 1",  # black k/q castling
        "4k3/8/8/2PpP3/8/8/8/4K3 w - d6 0 1",     # white EP
        "4k3/8/8/8/3pP3/8/8/4K3 b - e3 0 1",     # black EP
    ]
    special_count = 0
    for fen in special_fens:
        b0 = chess.Board(fen)
        nid = net_id_of(b0)
        for m in b0.legal_moves:
            if not (m.promotion or b0.is_castling(m) or b0.is_en_passant(m)):
                continue
            special_count += 1
            write_bh(h.m.memory, b0)
            h.call_init()
            write_parent_move(h.m.memory, 0x6A00, b0, m)
            b1 = b0.copy()
            b1.push(m)
            write_bh(h.m.memory, b1)
            want = ref_net(b1, nid)
            want_acc = ref_acc(b1, nid)
            for left in (0, 2, 254):
                h.m.memory[STACK_OK_ADDR] = 0
                write_frame_meta(h.m.memory, 0x6A00 + 52, b1, ply=1, left=left, flags=0)
                got, _, _, used_cold = h.call_eval(ix=0x6A00 + 52)
                assert used_cold, f"special {m.uci()} should run P105 cold path"
                assert got == want, f"special {b0.fen()} {m.uci()} left={left}: got {got}, want {want}"
                if 1 <= left < 128:
                    assert h.acc_slice(1) == want_acc
    assert special_count == 23, special_count

    # 4. Null moves + deep 17-ply chains (including ply >= NN_MAX_PLY=16) + backtrack invalidation.
    tree_fens = [
        "r3k2r/pppq1ppp/2npbn2/2b1p3/2B1P3/2NPBN2/PPPQ1PPP/R3K2R w KQkq - 0 1",
        "4k3/1P6/8/3pP3/8/8/6p1/R3K2R w KQ d6 0 1",
    ]
    for tidx, fen in enumerate(tree_fens):
        root = chess.Board(fen)
        nid = net_id_of(root)
        write_bh(h.m.memory, root)
        h.call_init()
        write_frame_meta(h.m.memory, 0x6A00, root, ply=0, left=8, flags=2)

        states = [root.copy()]
        b = root.copy()
        for ply in range(1, 18):
            parent_ix = 0x6A00 + 52 * (ply - 1)
            child_ix = 0x6A00 + 52 * ply
            if ply in (4, 11) and not b.is_check():
                write_parent_move(h.m.memory, parent_ix, b, None)
                b = b.copy()
                b.turn = not b.turn
                b.ep_square = None
                flags = 1
            else:
                specials = [m for m in b.legal_moves if m.promotion or b.is_castling(m) or b.is_en_passant(m)]
                mv = specials[0] if specials else rng.choice(list(b.legal_moves))
                write_parent_move(h.m.memory, parent_ix, b, mv)
                b = b.copy()
                b.push(mv)
                flags = 0
            write_frame_meta(h.m.memory, child_ix, b, ply=ply, left=(1 if ply < 17 else 4), flags=flags)
            states.append(b.copy())

        write_bh(h.m.memory, states[17])
        h.m.memory[STACK_OK_ADDR] = 0
        got17, _, _, _ = h.call_eval(ix=0x6A00 + 52 * 17)
        assert got17 == ref_net(states[17], nid), f"tree#{tidx} ply17: got {got17}, want {ref_net(states[17], nid)}"
        assert h.m.memory[STACK_OK_ADDR] == 15

        write_bh(h.m.memory, states[4])
        h.m.memory[STACK_OK_ADDR] = 3
        h.m.memory[0x6A00 + 52 * 4 + 14] = 0
        got4, _, _, _ = h.call_eval(ix=0x6A00 + 52 * 4)
        assert got4 == ref_net(states[4], nid) and h.m.memory[STACK_OK_ADDR] == 3
        h.m.memory[0x6A00 + 52 * 4 + 14] = 2
        got4s, _, _, _ = h.call_eval(ix=0x6A00 + 52 * 4)
        assert got4s == ref_net(states[4], nid) and h.m.memory[STACK_OK_ADDR] == 4

        b1 = states[1]
        alts = [m for m in b1.legal_moves if not b1.is_en_passant(m)]
        alt_mv = alts[-1]
        b2_alt = b1.copy()
        b2_alt.push(alt_mv)
        write_parent_move(h.m.memory, 0x6A00 + 52 * 1, b1, alt_mv)
        write_frame_meta(h.m.memory, 0x6A00 + 52 * 2, b2_alt, ply=2, left=0, flags=0)
        write_bh(h.m.memory, b2_alt)
        h.m.memory[STACK_OK_ADDR] = 1
        got2, _, _, _ = h.call_eval(ix=0x6A00 + 52 * 2)
        assert got2 == ref_net(b2_alt, nid)

    # 5. Mid-kernel IM2 interrupts via 0x2121 -> 0x8000 (nn_isr) across init (P105), cold, hot leaf/store, and captures.
    b_int = chess.Board("r1bqk2r/pppp1ppp/2n2n2/2b1p3/2B1P3/3P1N2/PPP2PPP/RNBQK2R w KQkq - 0 1")
    nid_int = net_id_of(b_int)
    write_bh(h.m.memory, b_int)
    total_irqs = 0
    irq_a, _, _, n_irq = h.call_init(irq_period=1200)
    assert n_irq >= 1 and irq_a == 1
    total_irqs += n_irq

    mv_int = chess.Move.from_uci("e1g1")
    b_after = b_int.copy()
    b_after.push(mv_int)
    write_bh(h.m.memory, b_after)
    for left, period in ((0, 900), (3, 1100)):
        h.m.memory[STACK_OK_ADDR] = 0
        write_parent_move(h.m.memory, 0x6A00, b_int, mv_int)
        write_frame_meta(h.m.memory, 0x6A00 + 52, b_after, ply=1, left=left, flags=0)
        got, irq_a, n_irq, used_cold = h.call_eval(ix=0x6A00 + 52, irq_period=period)
        assert used_cold and got == ref_net(b_after, nid_int)
        assert n_irq >= 1 and irq_a == 1
        total_irqs += n_irq

    cap_irq_cases = [
        ("r1bqk2r/pppp1ppp/2n2n2/2b1p3/2B1P3/3P1N2/PPP2PPP/RNBQK2R w KQkq - 0 1", "f3e5"),
        ("r1bqk2r/pppp1ppp/2n2n2/2b1p3/2B1P3/3P1N2/PPP2PPP/RNBQK2R w KQkq - 0 1", "c4f7"),
        ("r2qkb1r/ppp2ppp/2n2n2/3pp3/2B1P1b1/3P1N2/PPP2PPP/RNBQ1RK1 w kq - 0 1", "c4d5"),
        ("r2qkb1r/ppp2ppp/2n2n2/3pp3/2B1P1b1/3P1N2/PPP2PPP/RNBQ1RK1 w kq - 0 1", "e1g1"),
    ]
    for fen, uci in cap_irq_cases:
        b_cap = chess.Board(fen)
        mv_cap = chess.Move.from_uci(uci)
        if mv_cap not in b_cap.legal_moves:
            continue
        nid_c = net_id_of(b_cap)
        b_cap_after = b_cap.copy()
        b_cap_after.push(mv_cap)
        write_bh(h.m.memory, b_cap)
        h.call_init()
        write_bh(h.m.memory, b_cap_after)
        for left, period in ((0, 800), (3, 950)):
            h.m.memory[STACK_OK_ADDR] = 0
            write_parent_move(h.m.memory, 0x6A00, b_cap, mv_cap)
            write_frame_meta(h.m.memory, 0x6A00 + 52, b_cap_after, ply=1, left=left, flags=0)
            got, irq_a, n_irq, _ = h.call_eval(ix=0x6A00 + 52, irq_period=period)
            assert got == ref_net(b_cap_after, nid_c), (fen, uci, left, got, ref_net(b_cap_after, nid_c))
            assert n_irq >= 1 and irq_a == 1
            total_irqs += n_irq

    print(
        f"[OK] test_nn32_kernel (CX+2.0 3xH128 Q-split): 60 root (3/3 nets), "
        f"{len(normal_cases)}x3 normal ({hot_king_moves} hot king), "
        f"{special_count}x3 special, deep+null+clamp, {total_irqs} mid-kernel IRQs -> 0 diffs"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
