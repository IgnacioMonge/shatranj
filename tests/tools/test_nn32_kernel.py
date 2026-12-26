#!/usr/bin/env python3
"""Verify the Z80N H=32 NNUE v2 kernel (`nn32.asm`) against Python reference math."""

from __future__ import annotations

import random
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TOOLS_DIR = ROOT / "tools"
PYCHESS_DIR = ROOT / "build" / "pychess"
sys.path.insert(0, str(TOOLS_DIR))
if PYCHESS_DIR.exists():
    sys.path.insert(0, str(PYCHESS_DIR))

import chess
import gen_nn32
import z80

PAGE_SIZE = gen_nn32.PAGE_SIZE
BH_HI = 0x3E
STACK_OK_ADDR = 0x6EFF
CALL_TRAMPOLINE = 0x7CF0
RETURN_SENTINEL = 0x7CFA
FRAMES_COUNTER = 0x5C78

NX = {0x30: 2, 0x31: 2, 0x33: 2, 0x92: 3, 0x91: 4}
PV = (0, 0, 1, 1, 2, 4, 0)


def phase_of(board: chess.Board) -> int:
    return sum(PV[pc.piece_type] for pc in board.piece_map().values())


def ob_of(phase: int) -> int:
    if phase <= 6:
        return 0
    if phase <= 12:
        return 1
    if phase <= 18:
        return 2
    return 3


def kb_mir_of(ksq64: int) -> tuple[int, int]:
    file = ksq64 & 7
    mir = 7 if file >= 4 else 0
    kb = 1 if (file ^ mir) >= 2 else 0
    return kb, mir


def load_reference():
    h, act, ob_cnt, kb_cnt, r, cst, w_raw, b1_raw, t_raw = gen_nn32.load_model()
    assert (h, act, ob_cnt, kb_cnt, r) == (32, 1, 4, 2, 2)
    sb = lambda x: x - 256 if x > 127 else x
    q = [
        [[sb(x) for x in w_raw[(kb * 768 + i) * 32 : (kb * 768 + i + 1) * 32]] for i in range(768)]
        for kb in range(kb_cnt)
    ]
    b1 = [list(b1_raw[kb * 32 : (kb + 1) * 32]) for kb in range(kb_cnt)]

    def acc(board: chess.Board) -> bytes:
        wk_sq = board.king(chess.WHITE)
        bk_sq = board.king(chess.BLACK)
        wk64 = 60 if wk_sq is None else (wk_sq ^ 56)
        bk_flip64 = 60 if bk_sq is None else bk_sq
        kb_w, mir_w = kb_mir_of(wk64)
        kb_b, mir_b = kb_mir_of(bk_flip64)
        aw = list(b1[kb_w])
        ab = list(b1[kb_b])
        for sq, pc in board.piece_map().items():
            sq64 = sq ^ 56
            b = 0 if pc.color else 1
            k = pc.piece_type - 1
            rw = q[kb_w][(b * 6 + k) * 64 + (sq64 ^ mir_w)]
            rb = q[kb_b][((b ^ 1) * 6 + k) * 64 + ((sq64 ^ 56) ^ mir_b)]
            for j in range(32):
                aw[j] = (aw[j] + rw[j]) & 255
                ab[j] = (ab[j] + rb[j]) & 255
        return bytes(aw + ab)

    def net(board: chess.Board) -> int:
        a = acc(board)
        own, oth = (a[:32], a[32:]) if board.turn else (a[32:], a[:32])
        ob = ob_of(phase_of(board))
        t0_off = (ob * 2 + 0) * 8192
        t1_off = (ob * 2 + 1) * 8192
        s = sum(t_raw[t0_off + 256 * j + own[j]] + t_raw[t1_off + 256 * j + oth[j]] for j in range(32)) + cst[ob]
        return (s + (r >> 1)) >> 1

    return cst, acc, net


def assemble_with_listing(defines: dict[str, int]):
    _, _, _, _, r, cst, _, b1, _ = gen_nn32.load_model()
    header = "".join(f"{k} EQU {v}\n" for k, v in defines.items())
    with tempfile.TemporaryDirectory(prefix="cx5_nn32_test_") as tmp:
        folder = Path(tmp)
        (folder / "nn32_meta.inc").write_text(gen_nn32._meta_scalars(cst, r, b1), encoding="ascii")
        (folder / "nn32_aligned.inc").write_text(gen_nn32._meta_aligned(), encoding="ascii")
        (folder / "nn32_loops.inc").write_text(gen_nn32._loops_inc(), encoding="ascii")
        (folder / "top.asm").write_text(header + 'INCLUDE "nn32.asm"\n', encoding="ascii")
        subprocess.run(
            ["z88dk-z80asm", "-b", "-m", "-l", f"-I={gen_nn32.SOURCE}", f"-I={folder}", "top.asm"],
            cwd=folder,
            check=True,
        )
        kernel_bin = (folder / "top.bin").read_bytes()
        lis_text = (folder / "top.lis").read_text(encoding="ascii", errors="ignore")
    spots = {}
    for line in lis_text.splitlines():
        m = re.match(r"\s*\d+\s+([0-9A-Fa-f]{4,6})\s+(?:ED|ed)\s*(30|31|33|91|92)", line)
        if m:
            addr = 0x8000 + int(m.group(1), 16)
            op = int(m.group(2), 16)
            spots[addr] = op
    blob, sym = gen_nn32.build_banks(defines=defines)
    assert kernel_bin == blob[8 * PAGE_SIZE : 8 * PAGE_SIZE + len(kernel_bin)]
    return blob, sym, spots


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
    def __init__(self, blob: bytes, sym: dict[str, int], spots: dict[int, int]):
        self.sym = sym
        self.spots = spots
        self.pages = {96 + i: blob[i * PAGE_SIZE : (i + 1) * PAGE_SIZE] for i in range(16)}
        self.ram_p0 = bytes((0x30 + (i & 15)) for i in range(PAGE_SIZE))
        self.ram_p1 = bytes((0x50 + (i & 15)) for i in range(PAGE_SIZE))
        self.guard_mmu2 = bytes((0x70 + (i & 15)) for i in range(PAGE_SIZE))
        self.guard_mmu5 = bytes((0x90 + (i & 15)) for i in range(PAGE_SIZE))

        self.m = z80.Z80Machine()
        self.mmu = {0: 0xFF, 1: 14, 2: 10, 3: 89, 4: 104, 5: 91, 6: 0, 7: 1}
        mem = self.m.memory
        self.m.set_memory_block(0x0000, b"\xA5" * PAGE_SIZE)
        self.m.set_memory_block(0x2000, b"\xAA" * PAGE_SIZE)
        self.m.set_memory_block(0x2121, b"\xC3\x00\x80")  # jp nn_isr
        self.m.set_memory_block(0x4000, self.guard_mmu2)
        mem[FRAMES_COUNTER : FRAMES_COUNTER + 2] = b"\x00\x00"
        self.m.set_memory_block(0x6000, b"\x00" * PAGE_SIZE)
        self.m.set_memory_block(0x7E00, b"\x21" * 257)
        self.m.set_memory_block(0x8000, self.pages[104])
        self.m.set_memory_block(0xA000, self.guard_mmu5)
        self.m.set_memory_block(0xC000, self.ram_p0)
        self.m.set_memory_block(0xE000, self.ram_p1)

        for pc in self.spots:
            self.m.set_breakpoint(pc)
        self.m.set_breakpoint(RETURN_SENTINEL)

    def _map_mmu(self, reg: int, page: int) -> None:
        slot = reg - 0x50
        self.mmu[slot] = page
        if slot == 0:
            assert page in range(96, 102), f"unexpected MMU0 page {page}"
            self.m.set_memory_block(0x0000, self.pages[page])
        elif slot == 6:
            assert page == 0 or page in gen_nn32.NN32_T0_PAGES or 96 <= page < 102, (
                f"unexpected MMU6 page {page}"
            )
            self.m.set_memory_block(0xC000, self.pages[page] if page else self.ram_p0)
        elif slot == 7:
            assert page == 1 or page in gen_nn32.NN32_T1_PAGES, f"unexpected MMU7 page {page}"
            self.m.set_memory_block(0xE000, self.pages[page] if page != 1 else self.ram_p1)
        else:
            raise AssertionError(f"unexpected MMU write reg={reg:#x} page={page}")

    def call(
        self,
        entry_addr: int,
        *,
        ix: int = 0x6A00,
        iy: int = 0x5C3A,
        irq_period: int | None = None,
    ) -> tuple[int, int, int]:
        m = self.m
        mem = m.memory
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

        def exec_spot() -> None:
            nonlocal ticks
            op = self.spots[m.pc]
            if op == 0x31:
                m.hl = (m.hl + m.a) & 0xFFFF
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
            m.pc += NX[op]

        while m.pc != RETURN_SENTINEL:
            before = m.frame_tick
            if irq_period:
                m.ticks_to_stop = max(1, min(1000, next_irq - ticks))
            else:
                m.ticks_to_stop = 200000
            m.run()
            ticks += (m.frame_tick - before) % 100000
            if m.pc in self.spots:
                exec_spot()
            elif m.pc != RETURN_SENTINEL and ticks >= next_irq:
                limit = next_irq + 32
                steps = 0
                while ticks < limit and m.pc != RETURN_SENTINEL:
                    steps += 1
                    assert steps < 64, f"INT window stuck at {m.pc:#06x}"
                    before = m.frame_tick
                    accepted = m.on_handle_active_int()
                    if not accepted:
                        if m.pc in self.spots:
                            exec_spot()
                        else:
                            m.ticks_to_stop = 1
                            m.run()
                    ticks += (m.frame_tick - before) % 100000
                    if accepted:
                        irqs += 1
                        break
                next_irq += irq_period

        assert m.sp == 0x7DF0, hex(m.sp)
        assert m.ix == ix and m.iy == iy, (hex(m.ix), hex(m.iy))
        assert not m.iff1, "nn_init/nn_eval must return with DI"
        assert self.mmu[1] == 14 and self.mmu[2] == 10 and self.mmu[3] == 89 and self.mmu[5] == 91
        assert self.mmu[6] == 0 and self.mmu[7] == 1, self.mmu
        assert bytes(mem[0xC000:0xE000]) == self.ram_p0
        assert bytes(mem[0xE000:0x10000]) == self.ram_p1
        assert bytes(mem[0x4000:FRAMES_COUNTER]) == mmu2_a
        assert bytes(mem[FRAMES_COUNTER + 2 : 0x6000]) == mmu2_b
        assert bytes(mem[0xA000:0xC000]) == mmu5_before
        frames_after = int.from_bytes(mem[FRAMES_COUNTER : FRAMES_COUNTER + 2], "little")
        assert (frames_after - frames_before) & 0xFFFF == irqs, (frames_before, frames_after, irqs)
        nn_irq_after = mem[self.sym["nn_irq_flag"]]
        assert nn_irq_after == 0, f"nn_irq_flag not cleared: {nn_irq_after}"
        d_signed = m.hl - (65536 if m.hl >= 32768 else 0)
        return d_signed, m.a, irqs

    def acc_slice(self, ply: int) -> bytes:
        base = self.sym["acc_buf"] + 64 * ply
        return bytes(self.m.memory[base : base + 64])


def random_board(rng: random.Random, plies: int) -> chess.Board:
    b = chess.Board()
    for _ in range(plies):
        if b.is_game_over():
            break
        b.push(rng.choice(list(b.legal_moves)))
    return b


def main() -> int:
    cst, ref_acc, ref_net = load_reference()
    defines = {"NN_BH_HI": BH_HI, "NN_STACK_OK_VAR": STACK_OK_ADDR}
    blob, sym, spots = assemble_with_listing(defines)
    init_vec = sym["nn_init_vec"]
    eval_vec = sym["nn_eval_vec"]
    assert init_vec == 0x8020 and eval_vec == 0x8023, (hex(init_vec), hex(eval_vec))

    h = Harness(blob, sym, spots)
    rng = random.Random(20261224)

    # 1. Root init across 60 diverse positions (covering all OB buckets and king buckets/mirrors).
    extra_roots = [
        "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1",           # ob=3 (phase 24)
        "4k3/8/8/8/8/8/3Q4/3QK2R w K - 0 1",                                  # 3-piece + extra Q boundary
        "QQ2k3/8/8/8/8/8/8/Q3K3 w - - 0 1",                                   # phase > 24? 3Q=12, wait:
        "QQQ1k3/8/8/8/8/8/8/QQQQK3 w - - 0 1",                                # phase = 28 (> 24)
        "4k3/8/8/8/8/8/1N6/1K6 w - - 0 1",                                    # ob=0, W king file b
        "4k3/8/8/8/8/8/2R1B1N1/2K5 w - - 0 1",                                # ob=0 (4) -> ob=1 with Q
        "4k3/8/8/8/8/8/3Q2R1/4K2B w - - 0 1",                                 # ob=1 (7)
        "1r2k3/8/8/8/8/8/2QR4/6K1 w - - 0 1",                                 # ob=1 (8), kstate flips
        "r3k3/8/8/8/8/8/2QRRN2/7K w - - 0 1",                                 # ob=2 (13)
        "r2qk3/8/8/8/8/8/2QRRN2/K7 b - - 0 1",                                # ob=3 (19)
    ]
    for i in range(60):
        b = chess.Board(extra_roots[i]) if i < len(extra_roots) else random_board(rng, rng.randrange(1, 90))
        write_bh(h.m.memory, b)
        h.call(init_vec, irq_period=(1200 if i % 10 == 0 else None))
        assert h.m.memory[STACK_OK_ADDR] == 0
        assert h.acc_slice(0) == ref_acc(b), f"root acc mismatch #{i}: {b.fen()}"
        write_frame_meta(h.m.memory, 0x6A00, b, ply=0, left=5, flags=2)
        got, _, _ = h.call(eval_vec, ix=0x6A00)
        want = ref_net(b)
        assert got == want, f"ply=0 net mismatch #{i}: got {got}, want {want}"

    # 2. Normal & king moves (400 cases, 0->1->2->3 stored+leaf+fast-path, quiet+capture).
    normal_cases = []
    while len(normal_cases) < 400:
        b0 = random_board(rng, rng.randrange(2, 80))
        if b0.is_game_over():
            continue
        ms1 = list(b0.legal_moves)
        m1 = rng.choice(ms1)
        b1 = b0.copy()
        b1.push(m1)
        if b1.is_game_over():
            continue
        ms2 = list(b1.legal_moves)
        m2 = rng.choice(ms2)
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

    for i, (b0, m1, m2, m3) in enumerate(normal_cases):
        write_bh(h.m.memory, b0)
        h.call(init_vec)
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
        got2, _, _ = h.call(eval_vec, ix=0x6A00 + 104)
        assert got2 == ref_net(b2) and h.acc_slice(2) == ref_acc(b2)
        assert h.m.memory[STACK_OK_ADDR] == 2

        b3 = b2.copy()
        b3.push(m3)
        write_parent_move(h.m.memory, 0x6A00 + 104, b2, m3)
        write_bh(h.m.memory, b3)
        want = ref_net(b3)
        want_acc = ref_acc(b3)
        for left in (0, 2, 250):
            h.m.memory[STACK_OK_ADDR] = 2
            write_frame_meta(h.m.memory, 0x6A00 + 156, b3, ply=3, left=left, flags=0)
            got, _, _ = h.call(eval_vec, ix=0x6A00 + 156)
            assert got == want, f"normal #{i} left={left}: got {got}, want {want}"
            if 1 <= left < 128:
                assert h.acc_slice(3) == want_acc, f"normal stored acc #{i}"
                assert h.m.memory[STACK_OK_ADDR] == 3

    # 3. Special positions: promotions (quiet & capture), castling (K/Q/k/q), EP (W/B), king flips.
    special_fens = [
        "3rk3/4P3/8/8/8/8/8/4K3 w - - 0 1",     # white quiet + capture promos
        "4k3/8/8/8/8/8/3p4/2Q1K3 b - - 0 1",     # black quiet + capture promos
        "r3k2r/8/8/8/8/8/8/R3K2R w KQkq - 0 1",  # white K/Q castling (kb/mir transitions)
        "r3k2r/8/8/8/8/8/8/R3K2R b KQkq - 0 1",  # black k/q castling
        "4k3/8/8/2PpP3/8/8/8/4K3 w - d6 0 1",     # white EP
        "4k3/8/8/8/3pP3/8/8/4K3 b - e3 0 1",     # black EP
    ]
    special_count = 0
    for fen in special_fens:
        b0 = chess.Board(fen)
        for m in b0.legal_moves:
            if not (m.promotion or b0.is_castling(m) or b0.is_en_passant(m)):
                continue
            special_count += 1
            write_bh(h.m.memory, b0)
            h.call(init_vec)
            write_parent_move(h.m.memory, 0x6A00, b0, m)
            b1 = b0.copy()
            b1.push(m)
            write_bh(h.m.memory, b1)
            want = ref_net(b1)
            want_acc = ref_acc(b1)
            for left in (0, 2, 254):
                h.m.memory[STACK_OK_ADDR] = 0
                write_frame_meta(h.m.memory, 0x6A00 + 52, b1, ply=1, left=left, flags=0)
                got, _, _ = h.call(eval_vec, ix=0x6A00 + 52)
                assert got == want, f"special {b0.fen()} {m.uci()} left={left}: got {got}, want {want}"
                if 1 <= left < 128:
                    assert h.acc_slice(1) == want_acc
    assert special_count == 23, special_count

    # 4. Explicit Finny hit/miss + mirror-flip + promo-then-backtrack + phase boundary + deep ancestor chains.
    finny_root = chess.Board("r3k2r/4Pppp/8/8/8/8/PPPP2PP/R3K2R w KQkq - 0 1")
    write_bh(h.m.memory, finny_root)
    h.call(init_vec)
    write_frame_meta(h.m.memory, 0x6A00, finny_root, ply=0, left=8, flags=2)
    # Test repeated Finny trips: e1->d1 (kb=1,mir=0), d1->c1, back to O-O (g1: kb=0,mir=7), O-O-O (c1),
    # then promote d7xd8=Q/e8 and verify Finny catches promotion piece-type change on return to c1.
    seq_moves = ["e1d1", "e8d8", "d1c1", "d8c8"]
    b = finny_root.copy()
    for idx_m, uci in enumerate(seq_moves, start=1):
        mv = chess.Move.from_uci(uci)
        write_parent_move(h.m.memory, 0x6A00 + 52 * (idx_m - 1), b, mv)
        b = b.copy()
        b.push(mv)
        write_frame_meta(h.m.memory, 0x6A00 + 52 * idx_m, b, ply=idx_m, left=0, flags=0)
    # Jump straight to ply=4 with stack_ok=0 -> hits Finny on both W & B!
    write_bh(h.m.memory, b)
    h.m.memory[STACK_OK_ADDR] = 0
    got_jmp, _, _ = h.call(eval_vec, ix=0x6A00 + 52 * 4)
    assert got_jmp == ref_net(b) and h.m.memory[STACK_OK_ADDR] == 3
    # Now store at ply=2 (after e1d1 -> e8d8) and descend into promo d7d8q then switch king bucket back to b1!
    b2 = finny_root.copy()
    b2.push(chess.Move.from_uci("e1d1"))
    b2.push(chess.Move.from_uci("e8c8" if "e8c8" in [m.uci() for m in b2.legal_moves] else "e8f8"))
    write_bh(h.m.memory, finny_root)
    h.call(init_vec)
    b1k = finny_root.copy()
    mv_w = chess.Move.from_uci("e1g1")
    write_parent_move(h.m.memory, 0x6A00, finny_root, mv_w)
    b1k.push(mv_w)
    write_frame_meta(h.m.memory, 0x6A00 + 52, b1k, ply=1, left=4, flags=0)
    mv_b = chess.Move.from_uci("e8c8")
    write_parent_move(h.m.memory, 0x6A00 + 52, b1k, mv_b)
    b2k = b1k.copy()
    b2k.push(mv_b)
    write_frame_meta(h.m.memory, 0x6A00 + 104, b2k, ply=2, left=4, flags=0)
    write_bh(h.m.memory, b2k)
    h.m.memory[STACK_OK_ADDR] = 0
    got_k2, _, _ = h.call(eval_vec, ix=0x6A00 + 104)
    assert got_k2 == ref_net(b2k) and h.acc_slice(2) == ref_acc(b2k)
    # Promo at ply 3, then backtrack to ply 3 alt (Re1) and king g1f1 (Finny hit with slot changes!).
    b3p = b2k.copy()
    mv_p = chess.Move.from_uci("e7e8q")
    assert mv_p in b2k.legal_moves
    write_parent_move(h.m.memory, 0x6A00 + 104, b2k, mv_p)
    b3p.push(mv_p)
    write_frame_meta(h.m.memory, 0x6A00 + 156, b3p, ply=3, left=3, flags=0)
    write_bh(h.m.memory, b3p)
    assert h.call(eval_vec, ix=0x6A00 + 156)[0] == ref_net(b3p)
    b4k = b3p.copy()
    mv_b4 = chess.Move.from_uci("c8b7")
    assert mv_b4 in b3p.legal_moves
    write_parent_move(h.m.memory, 0x6A00 + 156, b3p, mv_b4)
    b4k.push(mv_b4)
    write_frame_meta(h.m.memory, 0x6A00 + 208, b4k, ply=4, left=0, flags=0)
    write_bh(h.m.memory, b4k)
    assert h.call(eval_vec, ix=0x6A00 + 208)[0] == ref_net(b4k)
    # Backtrack to ply 3 with stack_ok clamped to 2 (undoing d7d8q promo and moving W king g1->f2, flipping kb 0->1!)
    h.m.memory[STACK_OK_ADDR] = 2
    mv_alt = chess.Move.from_uci("g1f2")
    assert mv_alt in b2k.legal_moves
    b3a = b2k.copy()
    b3a.push(mv_alt)
    write_parent_move(h.m.memory, 0x6A00 + 104, b2k, mv_alt)
    write_frame_meta(h.m.memory, 0x6A00 + 156, b3a, ply=3, left=0, flags=0)
    write_bh(h.m.memory, b3a)
    assert h.call(eval_vec, ix=0x6A00 + 156)[0] == ref_net(b3a)

    # 5. Null moves + deep 17-ply multi-bucket ancestor chains + backtrack invalidation.
    tree_fens = [
        "r3k2r/pppq1ppp/2npbn2/2b1p3/2B1P3/2NPBN2/PPPQ1PPP/R3K2R w KQkq - 0 1",
        "4k3/1P6/8/3pP3/8/8/6p1/R3K2R w KQ d6 0 1",
    ]
    for tidx, fen in enumerate(tree_fens):
        root = chess.Board(fen)
        write_bh(h.m.memory, root)
        h.call(init_vec)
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
        got17, _, _ = h.call(eval_vec, ix=0x6A00 + 52 * 17)
        assert got17 == ref_net(states[17]), f"tree#{tidx} ply17: got {got17}, want {ref_net(states[17])}"
        assert h.m.memory[STACK_OK_ADDR] == 16

        # Null move at ply 4 (leaf then store) after backtracking stack_ok to 3.
        write_bh(h.m.memory, states[4])
        h.m.memory[STACK_OK_ADDR] = 3
        h.m.memory[0x6A00 + 52 * 4 + 14] = 0
        got4, _, _ = h.call(eval_vec, ix=0x6A00 + 52 * 4)
        assert got4 == ref_net(states[4]) and h.m.memory[STACK_OK_ADDR] == 3
        h.m.memory[0x6A00 + 52 * 4 + 14] = 2
        got4s, _, _ = h.call(eval_vec, ix=0x6A00 + 52 * 4)
        assert got4s == ref_net(states[4]) and h.m.memory[STACK_OK_ADDR] == 4

        # Backtrack to ply 2 with stack_ok clamped to 1, switch move.
        b1 = states[1]
        alts = [m for m in b1.legal_moves if not b1.is_en_passant(m)]
        alt_mv = alts[-1]
        b2_alt = b1.copy()
        b2_alt.push(alt_mv)
        write_parent_move(h.m.memory, 0x6A00 + 52 * 1, b1, alt_mv)
        write_frame_meta(h.m.memory, 0x6A00 + 52 * 2, b2_alt, ply=2, left=0, flags=0)
        write_bh(h.m.memory, b2_alt)
        h.m.memory[STACK_OK_ADDR] = 1
        got2, _, _ = h.call(eval_vec, ix=0x6A00 + 52 * 2)
        assert got2 == ref_net(b2_alt)

    # 6. Mid-kernel IM2 interrupts via 0x2121 -> 0x8000 (nn_isr) across init, Finny, leaf, and store.
    b_int = chess.Board("r1bqk2r/pppp1ppp/2n2n2/2b1p3/2B1P3/3P1N2/PPP2PPP/RNBQK2R w KQkq - 0 1")
    write_bh(h.m.memory, b_int)
    total_irqs = 0
    _, irq_a, n_irq = h.call(init_vec, irq_period=700)
    assert n_irq >= 1 and irq_a == 1
    total_irqs += n_irq

    mv_int = chess.Move.from_uci("e1g1")
    b_after = b_int.copy()
    b_after.push(mv_int)
    write_bh(h.m.memory, b_after)
    for left, period in ((0, 650), (3, 750)):
        h.m.memory[STACK_OK_ADDR] = 0
        write_parent_move(h.m.memory, 0x6A00, b_int, mv_int)
        write_frame_meta(h.m.memory, 0x6A00 + 52, b_after, ply=1, left=left, flags=0)
        got, irq_a, n_irq = h.call(eval_vec, ix=0x6A00 + 52, irq_period=period)
        assert got == ref_net(b_after)
        assert n_irq >= 1 and irq_a == 1
        total_irqs += n_irq

    # Mid-kernel IRQs across same-page, cross-page, and kb_w != kb_b fused capture paths.
    cap_irq_cases = [
        # Same-page capture (N x P, kb_w == kb_b = 1)
        ("r1bqk2r/pppp1ppp/2n2n2/2b1p3/2B1P3/3P1N2/PPP2PPP/RNBQK2R w KQkq - 0 1", "f3e5"),
        # Cross-page capture (B x P, kb_w == kb_b = 1)
        ("r1bqk2r/pppp1ppp/2n2n2/2b1p3/2B1P3/3P1N2/PPP2PPP/RNBQK2R w KQkq - 0 1", "c4f7"),
        # Cross-page capture with kb_w != kb_b (B x N, white king g1 kb=1, black king d8 kb=0)
        ("r2qkb1r/ppp2ppp/2n2n2/3pp3/2B1P1b1/3P1N2/PPP2PPP/RNBQ1RK1 w kq - 0 1", "c4d5"),
        # Same-page capture with kb_w != kb_b (N x P, white king g1 kb=1, black king d8 kb=0)
        ("r2qkb1r/ppp2ppp/2n2n2/3pp3/2B1P1b1/3P1N2/PPP2PPP/RNBQ1RK1 w kq - 0 1", "f3e5"),
    ]
    for fen, uci in cap_irq_cases:
        b_cap = chess.Board(fen)
        mv_cap = chess.Move.from_uci(uci)
        b_cap_after = b_cap.copy()
        b_cap_after.push(mv_cap)
        write_bh(h.m.memory, b_cap)
        h.call(init_vec)
        write_bh(h.m.memory, b_cap_after)
        for left, period in ((0, 500), (3, 650)):
            h.m.memory[STACK_OK_ADDR] = 0
            write_parent_move(h.m.memory, 0x6A00, b_cap, mv_cap)
            write_frame_meta(h.m.memory, 0x6A00 + 52, b_cap_after, ply=1, left=left, flags=0)
            got, irq_a, n_irq = h.call(eval_vec, ix=0x6A00 + 52, irq_period=period)
            assert got == ref_net(b_cap_after), (fen, uci, left, got, ref_net(b_cap_after))
            assert n_irq >= 1 and irq_a == 1
            total_irqs += n_irq

    print(
        f"[OK] test_nn32_kernel: 60 root, {len(normal_cases)}x3 normal, "
        f"{special_count}x3 special, Finny+OB/KB+deep+null+clamp, {total_irqs} mid-kernel IRQs -> 0 diffs"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
