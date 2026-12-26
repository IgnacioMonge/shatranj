#!/usr/bin/env python3
"""Generate the exact 24,576-byte KPK bitbase for ZX Spectrum Next CX+1.0.

Layout matches tools/cx2lab/build_kpk.c:
  - 2 * 64 * 64 * 24 = 196,608 states packed LSB-first into 24,576 bytes.
  - sq64 = rank * 8 + file (rank 0 = rank 1, rank 7 = rank 8).
  - Canonicalization mirrors files (x ^= 7) when the White pawn file >= 4.
  - Index = ((stm * 64 + wk) * 64 + bk) * 24 + pf * 6 + (pr - 1), pr in 1..6.
  - Bit 1 = White wins, 0 = draw (or illegal).
"""

from __future__ import annotations

import argparse
import hashlib
from pathlib import Path

NSTATES = 2 * 64 * 64 * 24
OUT_BYTES = NSTATES // 8
EXPECTED_SHA256 = "654a0406d9bb9f45e0b920e2bbcaafc8a8437ee636b0519b91f6a116b929e7ec"

UNK = 0
WIN = 1
DRAW = 2
ILL = 3


def _build_king_tables() -> tuple[tuple[tuple[int, ...], ...], tuple[int, ...]]:
    moves: list[tuple[int, ...]] = []
    adj_mask: list[int] = []
    for sq in range(64):
        r, f = sq >> 3, sq & 7
        nbrs = []
        mask = 0
        for dr in (-1, 0, 1):
            nr = r + dr
            if 0 <= nr < 8:
                for df in (-1, 0, 1):
                    nf = f + df
                    if 0 <= nf < 8:
                        nsq = (nr << 3) | nf
                        mask |= 1 << nsq
                        if dr or df:
                            nbrs.append(nsq)
        moves.append(tuple(nbrs))
        adj_mask.append(mask)
    return tuple(moves), tuple(adj_mask)


def _wp_attack_mask(wp: int) -> int:
    pr, pf = wp >> 3, wp & 7
    nr = pr + 1
    if nr >= 8:
        return 0
    mask = 0
    if pf > 0:
        mask |= 1 << ((nr << 3) | (pf - 1))
    if pf < 7:
        mask |= 1 << ((nr << 3) | (pf + 1))
    return mask


def _kpk_promo_is_win(
    wk: int,
    bk: int,
    promo_sq: int,
    king_moves: tuple[tuple[int, ...], ...],
    adj_mask: tuple[int, ...],
) -> bool:
    if bk == promo_sq:
        return False
    promo_bit = 1 << promo_sq
    if (adj_mask[bk] & promo_bit) and not (adj_mask[wk] & promo_bit):
        return False
    qr, qf = promo_sq >> 3, promo_sq & 7
    br, bf = bk >> 3, bk & 7
    if br == qr or bf == qf or abs(br - qr) == abs(bf - qf):
        return True
    wk_adj = adj_mask[wk]
    # Check whether Black has any legal move against WK + Q.
    for nsq in king_moves[bk]:
        if wk_adj & (1 << nsq):
            continue
        if nsq == promo_sq:
            return True
        nr, nf = nsq >> 3, nsq & 7
        if not (nr == qr or nf == qf or abs(nr - qr) == abs(nf - qf)):
            return True
    # Q stalemates; try underpromoting to a Rook.
    if br == qr or bf == qf:
        return True
    for nsq in king_moves[bk]:
        if wk_adj & (1 << nsq) or nsq == promo_sq:
            continue
        if (nsq >> 3) != qr and (nsq & 7) != qf:
            return True
    return False


def generate_kpk() -> bytes:
    king_moves, adj_mask = _build_king_tables()
    wp_att = tuple(_wp_attack_mask(sq) for sq in range(64))

    # Precompute promo win table for rank-7 pawns (pf in 0..3).
    wp_table = tuple((pr << 3) | pf for pf in range(4) for pr in range(1, 7))
    promo_win = [False] * (4 * 64 * 64)
    for pf in range(4):
        psq = (7 << 3) | pf
        for wk in range(64):
            base = (pf * 64 + wk) * 64
            for bk in range(64):
                promo_win[base + bk] = _kpk_promo_is_win(
                    wk, bk, psq, king_moves, adj_mask
                )

    st = bytearray(NSTATES)
    # Initialize illegal positions.
    for wk in range(64):
        wk_adj = adj_mask[wk]
        wk_base = wk * 64
        for bk in range(64):
            if wk == bk or (wk_adj & (1 << bk)):
                off0 = (wk_base + bk) * 24
                off1 = (4096 + wk_base + bk) * 24
                st[off0 : off0 + 24] = bytes([ILL]) * 24
                st[off1 : off1 + 24] = bytes([ILL]) * 24
                continue
            off0 = (wk_base + bk) * 24
            off1 = (4096 + wk_base + bk) * 24
            bk_bit = 1 << bk
            for p_idx in range(24):
                wp = wp_table[p_idx]
                if wk == wp or bk == wp:
                    st[off0 + p_idx] = ILL
                    st[off1 + p_idx] = ILL
                elif wp_att[wp] & bk_bit:
                    st[off0 + p_idx] = ILL

    # Precompute canonical pawn successor index deltas.
    # When White's king moves from wk onto file >= 4? Only pawn file decides mirroring.
    # Since pf in 0..3, mirroring never changes for a given p_idx!
    # Therefore:
    #   - stm=0->1: offset + 98304 (4096 * 24)
    #   - stm=1->0: offset - 98304
    changed = True
    iters = 0
    while changed:
        changed = False
        iters += 1
        # White to move (stm = 0)
        for wk in range(64):
            wk_nbrs = king_moves[wk]
            wk_base = wk * 64
            for bk in range(64):
                if wk == bk or (adj_mask[wk] & (1 << bk)):
                    continue
                bk_adj = adj_mask[bk]
                base = (wk_base + bk) * 24
                b_base = 98304 + (wk_base + bk) * 24
                for p_idx in range(24):
                    idx = base + p_idx
                    if st[idx] != UNK:
                        continue
                    wp = wp_table[p_idx]
                    any_win = False
                    any_unk = False
                    # White king moves
                    for nwk in wk_nbrs:
                        if nwk == wp or (bk_adj & (1 << nwk)):
                            continue
                        s = st[98304 + (nwk * 64 + bk) * 24 + p_idx]
                        if s == WIN:
                            any_win = True
                            break
                        if s == UNK:
                            any_unk = True
                    # White pawn pushes
                    if not any_win:
                        pr = wp >> 3
                        pf = p_idx // 6
                        n1 = wp + 8
                        if n1 != wk and n1 != bk:
                            if pr == 6:
                                if promo_win[(pf * 64 + wk) * 64 + bk]:
                                    any_win = True
                            else:
                                s = st[b_base + p_idx + 1]
                                if s == WIN:
                                    any_win = True
                                else:
                                    if s == UNK:
                                        any_unk = True
                                    if pr == 1:
                                        n2 = wp + 16
                                        if n2 != wk and n2 != bk:
                                            s2 = st[b_base + p_idx + 2]
                                            if s2 == WIN:
                                                any_win = True
                                            elif s2 == UNK:
                                                any_unk = True
                    if any_win:
                        st[idx] = WIN
                        changed = True
                    elif not any_unk:
                        st[idx] = DRAW
                        changed = True

        # Black to move (stm = 1)
        for wk in range(64):
            wk_adj = adj_mask[wk]
            wk_base = wk * 64
            for bk in range(64):
                if wk == bk or (wk_adj & (1 << bk)):
                    continue
                bk_nbrs = king_moves[bk]
                base = 98304 + (wk_base + bk) * 24
                for p_idx in range(24):
                    idx = base + p_idx
                    if st[idx] != UNK:
                        continue
                    wp = wp_table[p_idx]
                    att = wp_att[wp]
                    any_draw = False
                    any_unk = False
                    legal = False
                    for nbk in bk_nbrs:
                        bit = 1 << nbk
                        if wk_adj & bit:
                            continue
                        if nbk == wp:
                            legal = True
                            any_draw = True
                            break
                        if att & bit:
                            continue
                        legal = True
                        s = st[(wk_base + nbk) * 24 + p_idx]
                        if s == DRAW:
                            any_draw = True
                            break
                        if s == UNK:
                            any_unk = True
                    if any_draw or not legal:
                        st[idx] = DRAW
                        changed = True
                    elif not any_unk:
                        st[idx] = WIN
                        changed = True

    out = bytearray(OUT_BYTES)
    for byte_idx in range(OUT_BYTES):
        off = byte_idx << 3
        val = 0
        for bit in range(8):
            if st[off + bit] == WIN:
                val |= 1 << bit
        out[byte_idx] = val
    data = bytes(out)
    digest = hashlib.sha256(data).hexdigest()
    if digest != EXPECTED_SHA256:
        raise ValueError(
            f"KPK bitbase SHA-256 mismatch: got {digest}, expected {EXPECTED_SHA256}"
        )
    return data


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="destination kpk.bin path")
    args = parser.parse_args()
    data = generate_kpk()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    # Write atomically only when changed, matching write_build_config conventions.
    if not args.output.exists() or args.output.read_bytes() != data:
        tmp = args.output.with_suffix(args.output.suffix + ".tmp")
        tmp.write_bytes(data)
        tmp.replace(args.output)
    print(f"[OK] KPK bitbase: {len(data)} bytes, SHA-256 {EXPECTED_SHA256}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
