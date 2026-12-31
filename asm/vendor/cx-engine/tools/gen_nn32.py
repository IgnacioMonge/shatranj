#!/usr/bin/env python3
"""Generate Next 2 MB runtime pages for CX5/CX+ NNUE (legacy v2 H=32 and NQV3 H=32 / H=64 / H=128).

Bank 52 holds both Page 104 (hot kernel: nn32/nn64/nn128_kernel.asm)
and Page 105 (cold init/fallback/net-switcher kernel: nn32/nn64/nn128_cold.asm).
Data pages (W1 weights and T LUTs) are allocated strictly inside the 62 free
2 MB Next pages (96..103, 106..127, 192..223), skipping TT (128..191),
KPK (92..94), and game/updater banks (0..45, 78..81).
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
import hashlib
from pathlib import Path
import re
import struct
import subprocess
import tempfile

from build_engine import parse_map

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "src/accel/next_nnue"
LEGACY_MODEL = SOURCE / "q_g3_ob4_kb2.bin"
EXPECTED_LEGACY_MODEL_SHA256 = "e40df577694f9bc956ec6b199b4f9ef26b41761bf3eda87e42d1ae259659e866"
DEFAULT_MODEL = SOURCE / "cx2_3xH128_qsplit.nqv3"
EXPECTED_MODEL_SHA256 = "2a4de5c956af16e0746773d138d23a57160288f7c2da2adaa7dcb9663cce7e90"

MAGIC_Q_V2 = 0x3256514E
MAGIC_Q_V3 = 0x3356514E
NQV3_FLAG_ANTI = 1
NQV3_FLAG_OWN_HALF = 2
NQV3_FLAG_OWN_ZERO = 4
NQV3_FLAG_THREATS19 = 8

PAGE_SIZE = 8192
BANK_SIZE = 16384
NN32_BANK_COUNT = 8  # Legacy 1-net: Banks 48..55 (pages 96..111 = 131,072 bytes)
NN32_WEIGHT_PAGE_BASE = 96
NN32_T0_PAGES = (102, 106, 108, 110)
NN32_T1_PAGES = (103, 107, 109, 111)
NN32_CODE_PAGE = 104
NN32_COLD_PAGE = 105
NN32_RO_PAGES = (96, 97, 98, 99, 100, 101, 102, 103, 106, 107, 108, 109, 110, 111)
NN32_NET_SALTS = (0x00, 0x29, 0x53, 0x7D, 0xA7, 0xD1)
FREE_DATA_SEGMENTS = ((96, 104), (106, 128), (192, 224))  # 8 + 22 + 32 = 62 pages


@dataclass(frozen=True)
class SubNet:
    cst: tuple[int, ...]  # rounded +(R>>1), length OB
    ob_map: bytes         # 32 bytes: phase=min(ph,31) -> ob
    threats: bytes        # 19 bytes
    w_raw: bytes          # KB * 768 * H int8
    b1_raw: bytes         # KB * H uint8
    t_raw: bytes          # OB * 2 * H * 256 uint8


@dataclass(frozen=True)
class NNModel:
    n_nets: int
    h: int
    kb: int
    ob: int
    flags: int
    r_shift: int
    phase_rule: int
    kb_rule: int
    act: int
    own_mode: int
    nets: tuple[SubNet, ...]


def _phase_bucket_v2(ph: int) -> int:
    return 0 if ph <= 6 else (1 if ph <= 12 else (2 if ph <= 18 else 3))


def load_nqv3(model_path: Path = DEFAULT_MODEL) -> NNModel:
    """Load either legacy v2 (MAGIC_Q_V2) or frozen NQV3 (MAGIC_Q_V3) model."""
    model_path = Path(model_path)
    raw = model_path.read_bytes()
    if model_path.resolve() == DEFAULT_MODEL.resolve():
        digest = hashlib.sha256(raw).hexdigest()
        if digest != EXPECTED_MODEL_SHA256:
            raise ValueError(f"Unexpected {model_path} SHA-256: {digest}")
    elif model_path.resolve() == LEGACY_MODEL.resolve():
        digest = hashlib.sha256(raw).hexdigest()
        if digest != EXPECTED_LEGACY_MODEL_SHA256:
            raise ValueError(f"Unexpected {model_path} SHA-256: {digest}")
    if len(raw) < 24:
        raise ValueError(f"Truncated NN32 model file: {model_path}")
    magic = struct.unpack_from("<I", raw, 0)[0]

    if magic == MAGIC_Q_V2:
        _, h, act, ob, kb, r = struct.unpack_from("<I5i", raw, 0)
        if (h, act, ob, kb, r) != (32, 1, 4, 2, 2):
            raise ValueError(
                f"Unsupported NN32 v2 header: H={h}, ACT={act}, OB={ob}, KB={kb}, R={r}"
            )
        w_len = kb * 768 * h
        b1_len = kb * h
        t_len = ob * 2 * h * 256
        hdr_len = 24 + 4 * ob
        if len(raw) != hdr_len + w_len + b1_len + t_len:
            raise ValueError(f"Unexpected NN32 v2 model length: {len(raw)}")
        raw_cst = struct.unpack_from(f"<{ob}i", raw, 24)
        cst = tuple(c + (r >> 1) for c in raw_cst)
        ob_map = bytes(_phase_bucket_v2(ph) for ph in range(32))
        w_off = hdr_len
        b1_off = w_off + w_len
        t_off = b1_off + b1_len
        sub = SubNet(
            cst=cst,
            ob_map=ob_map,
            threats=bytes(19),
            w_raw=raw[w_off:b1_off],
            b1_raw=raw[b1_off:t_off],
            t_raw=raw[t_off:],
        )
        return NNModel(
            n_nets=1, h=32, kb=2, ob=4, flags=0, r_shift=1,
            phase_rule=0, kb_rule=1, act=1, own_mode=2, nets=(sub,),
        )

    if magic == MAGIC_Q_V3:
        if len(raw) < 32:
            raise ValueError(f"Truncated NQV3 header: {model_path}")
        _, ver, n_nets, h, kb, ob, flags, r_shift, phase_rule, kb_rule, act, _sc = struct.unpack_from(
            "<IBBBBBBBBBBH", raw, 0
        )
        if ver != 3 or h not in (32, 64, 128):
            raise ValueError(
                f"Unsupported NQV3 header: ver={ver} n_nets={n_nets} H={h} KB={kb} OB={ob}"
            )
        if h == 32 and (not (1 <= n_nets <= 6) or not (1 <= kb <= 4) or not (1 <= ob <= 8)):
            raise ValueError(
                f"Unsupported NQV3 H=32 header: n_nets={n_nets} KB={kb} OB={ob}"
            )
        if h == 64 and (not (1 <= n_nets <= 6) or kb != 1 or ob != 1 or kb_rule != 0):
            raise ValueError(
                f"Unsupported NQV3 H=64 header (requires 1..6 nets, KB=1, OB=1, kb_rule=0): "
                f"n_nets={n_nets} KB={kb} OB={ob} kb_rule={kb_rule}"
            )
        if h == 128 and (not (1 <= n_nets <= 3) or kb != 1 or ob != 1 or kb_rule != 0):
            raise ValueError(
                f"Unsupported NQV3 H=128 header (requires 1..3 nets, KB=1, OB=1, kb_rule=0): "
                f"n_nets={n_nets} KB={kb} OB={ob} kb_rule={kb_rule}"
            )
        if flags & NQV3_FLAG_ANTI:
            raise ValueError("NQV3 ANTI=1 is disabled (discarded by ablation #43; use ANTI=0)")
        if flags & NQV3_FLAG_THREATS19:
            raise ValueError("NQV3 THREATS19=1 was removed after Gate-2 REJECT (#92; use T19=0)")
        if not (0 <= r_shift <= 3) or not (0 <= phase_rule <= 5) or not (0 <= kb_rule <= 3):
            raise ValueError(
                f"Unsupported NQV3 params: r_shift={r_shift} phase_rule={phase_rule} kb_rule={kb_rule}"
            )
        own_mode = 0 if (flags & NQV3_FLAG_OWN_ZERO) else (1 if (flags & NQV3_FLAG_OWN_HALF) else 2)
        w_len = kb * 768 * h
        b1_len = kb * h
        t_len = ob * 2 * h * 256
        sub_len = 4 * ob + 32 + 19 + w_len + b1_len + t_len
        if len(raw) != 32 + n_nets * sub_len:
            raise ValueError(f"Unexpected NQV3 length {len(raw)}, expected {32 + n_nets * sub_len}")
        nets = []
        pos = 32
        for _ in range(n_nets):
            cst = struct.unpack_from(f"<{ob}i", raw, pos)
            pos += 4 * ob
            ob_map = raw[pos : pos + 32]
            pos += 32
            threats = raw[pos : pos + 19]
            pos += 19
            w_raw = raw[pos : pos + w_len]
            pos += w_len
            b1_raw = raw[pos : pos + b1_len]
            pos += b1_len
            t_raw = raw[pos : pos + t_len]
            pos += t_len
            nets.append(SubNet(cst=cst, ob_map=ob_map, threats=threats, w_raw=w_raw, b1_raw=b1_raw, t_raw=t_raw))
        return NNModel(
            n_nets=n_nets, h=h, kb=kb, ob=ob, flags=flags, r_shift=r_shift,
            phase_rule=phase_rule, kb_rule=kb_rule, act=act, own_mode=own_mode,
            nets=tuple(nets),
        )

    raise ValueError(f"Unknown NN32 magic {magic:#x} in {model_path}")


def load_model(model_path: Path = LEGACY_MODEL):
    """Legacy-compatible loader returning (h, act, ob, kb, r, cst, w_raw, b1_raw, t_raw) for 1-net models."""
    m = load_nqv3(model_path)
    if m.n_nets != 1:
        raise ValueError(f"load_model() expects 1-net model, got n_nets={m.n_nets}; use load_nqv3()")
    r = 1 << m.r_shift
    sub = m.nets[0]
    unrounded_cst = tuple(c - (r >> 1) for c in sub.cst)
    return m.h, m.act, m.ob, m.kb, r, unrounded_cst, sub.w_raw, sub.b1_raw, sub.t_raw


def pack_kb_weights_3pages(w_raw: bytes, kb_idx: int) -> list[bytes]:
    """Pack one KB slice (768 * 32 int8) into 3 x 8K pages."""
    def w_block(b: int, k: int) -> bytes:
        base = (kb_idx * 768 + (b * 6 + k) * 64) * 32
        return w_raw[base : base + 64 * 32]

    out = []
    for pair in range(3):
        page = bytearray()
        for k in (pair * 2, pair * 2 + 1):
            for b in range(2):
                page += w_block(b, k)
        assert len(page) == PAGE_SIZE
        out.append(bytes(page))
    return out


def pack_weights_pages(w_raw: bytes) -> bytes:
    """Legacy helper: pack KB=2 * 768 * 32 int8 weights into 6 x 8K pages."""
    pages = bytearray()
    for kb in range(2):
        for pg in pack_kb_weights_3pages(w_raw, kb):
            pages += pg
    return bytes(pages)


def allocate_pages(model: NNModel) -> tuple[list[list[int]], list[list[int]]]:
    """Allocate 2 MB Next data pages for each net's W1 (3p/KB) and T (2p/OB adjacent pairs).

    Returns (net_kb_bases, net_t0_pages) strictly inside FREE_DATA_SEGMENTS (62 pages).
    """
    if model.n_nets == 1 and model.kb == 2 and model.ob == 4:
        return [[96, 99]], [[102, 106, 108, 110]]

    need_w = model.n_nets * model.kb      # 3-page contiguous blocks
    need_t = model.n_nets * model.ob      # 2-page adjacent pairs
    total_pages = need_w * 3 + need_t * 2
    if total_pages > 62:
        raise ValueError(
            f"Model needs {total_pages + 2} pages (> 64 free pages in b.48..63 + b.96..111): "
            f"{model.n_nets}x H={model.h} KB={model.kb} OB={model.ob}"
        )

    # Search exact integer split of 3-page W blocks across the 3 segments [8, 22, 32]
    # so every remaining page in each segment can hold 2-page T pairs!
    segs = [hi - lo for lo, hi in FREE_DATA_SEGMENTS]  # [8, 22, 32]
    split = None
    for w0 in range(segs[0] // 3, -1, -1):
        for w1 in range(segs[1] // 3, -1, -1):
            w2 = need_w - w0 - w1
            if 0 <= w2 <= segs[2] // 3:
                rem_pairs = (segs[0] - 3 * w0) // 2 + (segs[1] - 3 * w1) // 2 + (segs[2] - 3 * w2) // 2
                if rem_pairs >= need_t:
                    split = (w0, w1, w2)
                    break
        if split is not None:
            break
    if split is None:
        raise ValueError(
            f"Cannot pack {need_w} x 3p W-blocks + {need_t} x 2p T-pairs into segments {segs}"
        )

    w_bases: list[int] = []
    t_bases: list[int] = []
    for (lo, hi), wc in zip(FREE_DATA_SEGMENTS, split):
        cur = lo
        for _ in range(wc):
            w_bases.append(cur)
            cur += 3
        while cur + 2 <= hi and len(t_bases) < need_t:
            t_bases.append(cur)
            cur += 2

    assert len(w_bases) == need_w and len(t_bases) == need_t
    net_kb_bases = []
    net_t0_pages = []
    wi = ti = 0
    for _ in range(model.n_nets):
        net_kb_bases.append(w_bases[wi : wi + model.kb])
        wi += model.kb
        net_t0_pages.append(t_bases[ti : ti + model.ob])
        ti += model.ob

    # Strict hardware-safety validation: NEVER touch TT 128..191, KPK 92..94, updater 78..81, code 104..105!
    used: set[int] = set()
    allowed = set(range(96, 104)) | set(range(106, 128)) | set(range(192, 224))
    for kbs in net_kb_bases:
        for b in kbs:
            for p in (b, b + 1, b + 2):
                assert p in allowed and p not in used, f"Illegal/dup W page {p}"
                used.add(p)
    for t0s in net_t0_pages:
        for t0 in t0s:
            for p in (t0, t0 + 1):
                assert p in allowed and p not in used, f"Illegal/dup T page {p}"
                used.add(p)
    return net_kb_bases, net_t0_pages


def pack_w1_h128_pages(w_raw: bytes) -> list[tuple[bytes, bytes]]:
    """Pack KB=1 H=128 W1 (768 * 128 = 12 * 8192 B) into 6 (even=own, odd=opp) 8 KiB page pairs."""
    if len(w_raw) != 768 * 128:
        raise ValueError(f"Expected 98304 B for H=128 KB=1 W1, got {len(w_raw)}")
    pairs: list[tuple[bytes, bytes]] = []
    for pt in range(6):
        own_pg = w_raw[pt * PAGE_SIZE : (pt + 1) * PAGE_SIZE]
        opp_pg = w_raw[(6 + pt) * PAGE_SIZE : (7 + pt) * PAGE_SIZE]
        pairs.append((own_pg, opp_pg))
    return pairs


def allocate_pages_h128(model: NNModel) -> tuple[list[list[int]], list[tuple[int, int]]]:
    """Allocate 2 MB Next data pages for H=128 KB=1 OB=1 (1..3 nets, <= 62 data pages).

    Each net needs:
      - 2 contiguous 4-page blocks for T0 (4p) and T1 (4p) = 8 pages
      - 6 even/odd adjacent page pairs for W1 (P, N, B, R, Q, K) = 12 pages
    Total = 20 data pages/net (3 nets = 60 data + 2 code = 62/64 free pages).
    """
    assert model.h == 128 and model.kb == 1 and model.ob == 1
    need_quads = model.n_nets * 2
    need_pairs = model.n_nets * 6

    t_quads: list[int] = []
    w_pairs: list[int] = []
    for lo, hi in FREE_DATA_SEGMENTS:
        cur = lo
        while cur + 4 <= hi and len(t_quads) < need_quads:
            t_quads.append(cur)
            cur += 4
        while cur + 2 <= hi and len(w_pairs) < need_pairs:
            assert (cur & 1) == 0, f"Unaligned even W1 pair page {cur}"
            w_pairs.append(cur)
            cur += 2

    if len(t_quads) != need_quads or len(w_pairs) != need_pairs:
        raise ValueError(
            f"Cannot allocate {need_quads}x4p T + {need_pairs}x2p W1 for {model.n_nets}x H=128"
        )

    net_w_even: list[list[int]] = []
    net_t_bases: list[tuple[int, int]] = []
    for k in range(model.n_nets):
        net_w_even.append(w_pairs[k * 6 : (k + 1) * 6])
        net_t_bases.append((t_quads[k * 2], t_quads[k * 2 + 1]))

    # Strict hardware-safety validation: NEVER touch TT 128..191, KPK 92..94, updater 78..81, code 104..105!
    used: set[int] = set()
    allowed = set(range(96, 104)) | set(range(106, 128)) | set(range(192, 224))
    for w_evens in net_w_even:
        for base in w_evens:
            assert (base & 1) == 0, f"Non-even W1 base page {base}"
            for p in (base, base + 1):
                assert p in allowed and p not in used, f"Illegal/dup W1 page {p}"
                used.add(p)
    for t0, t1 in net_t_bases:
        for base in (t0, t1):
            for p in range(base, base + 4):
                assert p in allowed and p not in used, f"Illegal/dup T page {p}"
                used.add(p)
    return net_w_even, net_t_bases


def pack_w1_h64_pages(w_raw: bytes) -> list[bytes]:
    """Pack KB=1 H=64 W1 (768 * 64 = 6 * 8192 B) into 6 x 8 KiB pages (lower 4K=own, upper 4K=opp)."""
    if len(w_raw) != 768 * 64:
        raise ValueError(f"Expected 49152 B for H=64 KB=1 W1, got {len(w_raw)}")
    half = PAGE_SIZE // 2  # 4096 B = 64 sq * 64 B
    pages: list[bytes] = []
    for pt in range(6):
        own_4k = w_raw[pt * half : (pt + 1) * half]
        opp_4k = w_raw[(6 + pt) * half : (7 + pt) * half]
        pg = own_4k + opp_4k
        assert len(pg) == PAGE_SIZE
        pages.append(pg)
    return pages


def allocate_pages_h64(model: NNModel) -> tuple[list[list[int]], list[tuple[int, int]]]:
    """Allocate 2 MB Next data pages for H=64 KB=1 OB=1 (1..6 nets, <= 62 data pages).

    Each net needs:
      - 2 contiguous 2-page pairs for T0 (2p) and T1 (2p) = 4 pages
      - 6 single 8 KiB pages for W1 (P, N, B, R, Q, K; both own & opp views in each page!) = 6 pages
    Total = 10 data pages/net (6 nets = 60 data + 2 code = 62/64 free pages).
    """
    assert model.h == 64 and model.kb == 1 and model.ob == 1
    need_pairs = model.n_nets * 2
    need_singles = model.n_nets * 6

    t_pairs: list[int] = []
    w_singles: list[int] = []
    for lo, hi in FREE_DATA_SEGMENTS:
        cur = lo
        while cur + 2 <= hi and len(t_pairs) < need_pairs:
            t_pairs.append(cur)
            cur += 2
        while cur < hi and len(w_singles) < need_singles:
            w_singles.append(cur)
            cur += 1

    if len(t_pairs) != need_pairs or len(w_singles) != need_singles:
        raise ValueError(
            f"Cannot allocate {need_pairs}x2p T + {need_singles}x1p W1 for {model.n_nets}x H=64"
        )

    net_w_pages: list[list[int]] = []
    net_t_bases: list[tuple[int, int]] = []
    for k in range(model.n_nets):
        net_w_pages.append(w_singles[k * 6 : (k + 1) * 6])
        net_t_bases.append((t_pairs[k * 2], t_pairs[k * 2 + 1]))

    used: set[int] = set()
    allowed = set(range(96, 104)) | set(range(106, 128)) | set(range(192, 224))
    for w_pgs in net_w_pages:
        for p in w_pgs:
            assert p in allowed and p not in used, f"Illegal/dup W1 page {p}"
            used.add(p)
    for t0, t1 in net_t_bases:
        for base in (t0, t1):
            for p in (base, base + 1):
                assert p in allowed and p not in used, f"Illegal/dup T page {p}"
                used.add(p)
    return net_w_pages, net_t_bases


def _defb_lines(data: bytes, per_line: int = 16) -> str:
    return "\n".join(
        "    defb " + ",".join(f"0x{b:02x}" for b in data[i : i + per_line])
        for i in range(0, len(data), per_line)
    )


def _kstate_tables(kb_rule: int) -> tuple[bytes, bytes]:
    """Generate 256-byte mailbox-indexed king state tables for White and Black (matches nn_v3_common.h)."""
    ks_w = bytearray(256)
    ks_b = bytearray(256)
    for s in range(64):
        mb = 0x44 + (s >> 3) * 16 + (s & 7)
        file = s & 7
        for view, tab in ((0, ks_w), (1, ks_b)):
            if kb_rule == 0:
                tab[mb] = 0
                continue
            rh = (7 - (s >> 3)) if view == 0 else (s >> 3)
            mir = 1 if file >= 4 else 0
            fm = file ^ (7 if mir else 0)
            if kb_rule == 1:
                kb = 1 if fm >= 2 else 0
            elif kb_rule == 2:
                kb = 2 if rh >= 2 else (1 if fm >= 2 else 0)
            elif kb_rule == 3:
                kb = (2 if rh >= 1 else 0) + (1 if fm >= 2 else 0)
            else:
                raise ValueError(f"Unsupported kb_rule {kb_rule}")
            tab[mb] = (kb << 1) | mir
    return bytes(ks_w), bytes(ks_b)


def _ph_page_inc(net0: SubNet, t0_pages: list[int]) -> str:
    """Two 256-byte aligned hot lookup pages in P104 (preloaded for Net 0, phase 0..127 safe):
      Page A (nn_ph_page):
        +0x00..0x7F: nn_ph_t0[phase]   (T0 page for phase 0..127)
        +0xC0..0xC7: nn_pv_tab[8]      (piece phase weights)
      Page B (nn_ph_page + 256):
        +0x00..0x7F: nn_ph_b_lo[phase] (rounded bias lo, inc h)
        +0x80..0xFF: nn_ph_b_hi[phase] (rounded bias hi, set 7, l)
    """
    ob_for = [net0.ob_map[min(ph, 31)] for ph in range(128)]
    ph_t0 = [t0_pages[ob] for ob in ob_for]
    ph_blo = [net0.cst[ob] & 0xFF for ob in ob_for]
    ph_bhi = [(net0.cst[ob] >> 8) & 0xFF for ob in ob_for]
    pv_tab = [0, 0, 1, 1, 2, 4, 0, 0]
    page_a = bytearray(256)
    page_a[0x00:0x80] = bytes(ph_t0)
    page_a[0xC0:0xC8] = bytes(pv_tab)
    page_b = bytes(ph_blo) + bytes(ph_bhi)
    return "\n".join([
        "    align 256",
        "ASSERT ($ & 255) == 0",
        "nn_ph_page:",
        _defb_lines(bytes(page_a)),
        "ASSERT ($ & 255) == 0",
        _defb_lines(page_b),
        "nn_pv_tab   EQU nn_ph_page + 0xc0",
    ]) + "\n"


def _cold_meta(model: NNModel, net_kb_bases: list[list[int]], net_t0_pages: list[list[int]]) -> str:
    pv_tab = "0, 0, 1, 1, 2, 4, 0, 0"
    bit_tab = "1, 2, 4, 8, 16, 32, 64, 128"
    ks_w, ks_b = _kstate_tables(model.kb_rule)
    lines = [
        f"nn_c_pv_tab:    defb {pv_tab}",
        f"nn_bit_tab:     defb {bit_tab}",
    ]
    for k, sub in enumerate(model.nets):
        lines.append(f"nn_b1_net{k}:")
        lines.append(_defb_lines(sub.b1_raw))
    if model.n_nets > 1:
        lines.append("nn_net_desc:")
        for k, sub in enumerate(model.nets):
            kbs = list(net_kb_bases[k])
            while len(kbs) < 4:
                kbs.append(kbs[0])
            t0s = list(net_t0_pages[k])
            while len(t0s) < 8:
                t0s.append(t0s[0])
            c_lo = [(sub.cst[i] & 0xFF) if i < model.ob else (sub.cst[0] & 0xFF) for i in range(8)]
            c_hi = [((sub.cst[i] >> 8) & 0xFF) if i < model.ob else ((sub.cst[0] >> 8) & 0xFF) for i in range(8)]
            lines.append(f"    ; net {k} (64 bytes)")
            lines.append(_defb_lines(bytes(kbs + t0s + c_lo + c_hi)))
            lines.append(_defb_lines(sub.ob_map))
            lines.append(f"    defw nn_b1_net{k}")
            lines.append(f"    defb 0x{NN32_NET_SALTS[k]:02x}, 0x00")
    lines.extend([
        "    align 256",
        "ASSERT ($ & 255) == 0",
        "nn_kstate_w:",
        _defb_lines(ks_w),
        "ASSERT ($ & 255) == 0",
        "nn_kstate_b:",
        _defb_lines(ks_b),
    ])
    return "\n".join(lines) + "\n"


def _meta_aligned(kb0_page: int) -> str:
    piece_page = [0] * 256
    piece_slot = [0] * 256
    for idx in range(6):
        pg = kb0_page + (idx >> 1)
        piece_page[1 + idx] = pg
        piece_page[0x81 + idx] = pg
        slot_w = (idx & 1) << 4
        piece_slot[1 + idx] = slot_w
        piece_slot[0x81 + idx] = slot_w | 0x08

    sq_hi = [0] * 256
    sq_lo = [0] * 256
    for s in range(64):
        mb = 0x44 + (s >> 3) * 16 + (s & 7)
        sq_hi[mb] = s >> 3
        sq_lo[mb] = (s & 7) << 5

    return "\n".join([
        "    align 256",
        "ASSERT ($ & 255) == 0",
        "piece_page:",
        _defb_lines(bytes(piece_page)),
        "ASSERT ($ & 255) == 0",
        "piece_slot:",
        _defb_lines(bytes(piece_slot)),
        "ASSERT piece_slot == piece_page + 256",
        "ASSERT ($ & 255) == 0",
        "sq_hi:",
        _defb_lines(bytes(sq_hi)),
        "ASSERT ($ & 255) == 0",
        "sq_lo:",
        _defb_lines(bytes(sq_lo)),
        "ASSERT sq_lo == sq_hi + 256",
    ]) + "\n"


def _hot_loops_inc() -> str:
    """H=32 hot loop wrappers calling shared 0-wait BRAM Page 14 (0x2000..0x3FFF) loops."""
    return "\n".join([
        "nn_leaf_half:",
        "    call 0x3140",
        "    jp 0x3140",
        "nn_stored_half:",
        "    call 0x2b1e",
        "    jp 0x2b1e",
        "nn_store_half:",
        "    call 0x3400",
        "    call 0x3400",
        "    call 0x3400",
        "    jp 0x3400",
        "nn_store_eval_half:",
        "    call 0x222e",
        "    jp 0x222e",
        "nn_store_cap32:",
        "    call 0x3211",
        "    jp 0x3211",
        "nn_leaf_cap32:",
        "    call 0x212d",
        "    jp 0x212d",
        "",
    ])


def _cold_loops_inc() -> str:
    out = []
    out.append("nn_c_store_half:")
    out.extend([
        "    ld a,(bc)\n    sub (hl)\n    inc l\n    inc c\n"
        "    exx\n    add a,(hl)\n    inc l\n    ld (de),a\n    inc e\n    exx"
    ] * 32)
    out.append("    ret")

    out.append("nn_victim_half:")
    out.extend([
        "    ld a,(de)\n    sub (hl)\n    ld (bc),a\n    inc e\n    inc l\n    inc c"
    ] * 32)
    out.append("    ret")

    out.append("nn_add_w32:")
    out.extend(["    ld a,(de)\n    add a,(hl)\n    ld (de),a\n    inc e\n    inc l"] * 32)
    out.append("    ret")

    out.append("nn_sub_w32:")
    out.extend(["    ld a,(de)\n    sub (hl)\n    ld (de),a\n    inc e\n    inc l"] * 32)
    out.append("    ret\n")
    return "\n".join(out)


def _h128_aligned_inc(w_even_net0: list[int]) -> str:
    piece_page = [0] * 256
    for pt in range(6):
        ev = w_even_net0[pt]
        assert (ev & 1) == 0
        piece_page[1 + pt] = ev
        piece_page[0x81 + pt] = ev | 1

    sq_hi = [0] * 256
    sq_lo = [0] * 256
    for s in range(64):
        mb = 0x44 + (s >> 3) * 16 + (s & 7)
        sq_hi[mb] = s >> 1
        sq_lo[mb] = (s & 1) << 7

    return "\n".join([
        "    align 256",
        "ASSERT ($ & 255) == 0",
        "piece_page:",
        _defb_lines(bytes(piece_page)),
        "ASSERT ($ & 255) == 0",
        "sq_hi:",
        _defb_lines(bytes(sq_hi)),
        "ASSERT ($ & 255) == 0",
        "sq_lo:",
        _defb_lines(bytes(sq_lo)),
        "ASSERT sq_lo == sq_hi + 256",
    ]) + "\n"


def _h128_cold_meta(
    model: NNModel,
    net_w_even: list[list[int]],
    net_t_bases: list[tuple[int, int]],
) -> str:
    lines: list[str] = []
    for k, sub in enumerate(model.nets):
        lines.append(f"nn_b1_net{k}:")
        lines.append(_defb_lines(sub.b1_raw))
    if model.n_nets > 1:
        lines.append("nn_net_desc:")
        for k, sub in enumerate(model.nets):
            t0, t1 = net_t_bases[k]
            cst16 = sub.cst[0] & 0xFFFF
            head = bytes(net_w_even[k]) + bytes([t0, t1, cst16 & 0xFF, (cst16 >> 8) & 0xFF])
            lines.append(f"    ; net {k} (32 bytes)")
            lines.append(_defb_lines(head))
            lines.append(f"    defw nn_b1_net{k}")
            lines.append(f"    defb 0x{NN32_NET_SALTS[k]:02x}" + ", 0x00" * 19)
    return "\n".join(lines) + "\n"


def _h128_hot_loops_inc() -> str:
    out = []

    out.append("nn_leaf_32:")
    out.extend([
        "    ld a,(bc)\n    sub (hl)\n    inc l\n    inc c\n"
        "    exx\n    add a,(hl)\n    inc l\n    ld e,a\n"
        "    inc d\n    ld a,(de)\n    defb 0xed, 0x33\n    exx"
    ] * 32)
    out.append("    ret")

    out.append("nn_stored_32:")
    out.extend(["    ld e,(hl)\n    inc l\n    inc d\n    ld a,(de)\n    defb 0xed, 0x33"] * 32)
    out.append("    ret")

    out.append("nn_store_16:")
    out.extend([
        "    ld a,(bc)\n    sub (hl)\n    inc l\n    inc c\n"
        "    exx\n    add a,(hl)\n    inc l\n    ld (de),a\n    inc e\n    exx"
    ] * 16)
    out.append("    ret")

    out.append("nn_store_eval_32:")
    out.extend([
        "    ld a,(bc)\n    sub (hl)\n    inc l\n    inc c\n"
        "    exx\n    add a,(hl)\n    inc l\n    ld e,a\n"
        "    inc d\n    ld a,(de)\n    defb 0xed, 0x33\n    ld a,e\n"
        "    exx\n    ld (de),a\n    inc e"
    ] * 32)
    out.append("    ret")

    out.append("nn_store_cap_16:")
    out.extend([
        "    ld a,(bc)\n    sub (hl)\n    inc l\n    ex de,hl\n    sub (hl)\n"
        "    inc l\n    inc c\n    exx\n    add a,(hl)\n    inc l\n"
        "    ld (de),a\n    inc e\n    exx"
    ] * 16)
    out.append("    ret")

    out.append("nn_leaf_cap_16:")
    out.extend([
        "    ld a,(bc)\n    sub (hl)\n    inc l\n    ex de,hl\n    sub (hl)\n"
        "    inc l\n    inc c\n    exx\n    add a,(hl)\n    inc l\n"
        "    ld e,a\n    inc d\n    ld a,(de)\n    defb 0xed, 0x33\n    exx"
    ] * 16)
    out.append("    ret\n")
    return "\n".join(out)


def _h128_cold_loops_inc() -> str:
    out = []
    out.append("nn_c_store_32:")
    out.extend([
        "    ld a,(bc)\n    sub (hl)\n    inc l\n    inc c\n"
        "    exx\n    add a,(hl)\n    inc l\n    ld (de),a\n    inc e\n    exx"
    ] * 32)
    out.append("    ret")

    out.append("nn_victim_32:")
    out.extend([
        "    ld a,(de)\n    sub (hl)\n    ld (bc),a\n    inc e\n    inc l\n    inc c"
    ] * 32)
    out.append("    ret")

    out.append("nn_add_w32:")
    out.extend(["    ld a,(de)\n    add a,(hl)\n    ld (de),a\n    inc e\n    inc l"] * 32)
    out.append("    ret")

    out.append("nn_sub_w32:")
    out.extend(["    ld a,(de)\n    sub (hl)\n    ld (de),a\n    inc e\n    inc l"] * 32)
    out.append("    ret\n")
    return "\n".join(out)


def _extract_spots(lis_text: str) -> dict[int, int]:
    spots: dict[int, int] = {}
    for line in lis_text.splitlines():
        m = re.match(r"\s*\d+\s+([0-9A-Fa-f]{4,6})\s+(?:ED|ed)\s*(30|31|32|33|91|92)", line)
        if m:
            spots[0x8000 + int(m.group(1), 16)] = int(m.group(2), 16)
    return spots


def _h64_aligned_inc(w_pages_net0: list[int]) -> str:
    piece_page = [0] * 256
    piece_half = [0] * 256
    for pt in range(6):
        pg = w_pages_net0[pt]
        piece_page[1 + pt] = pg
        piece_page[0x81 + pt] = pg
        piece_half[1 + pt] = 0x00
        piece_half[0x81 + pt] = 0x10

    sq_hi = [0] * 256
    sq_lo = [0] * 256
    for s in range(64):
        mb = 0x44 + (s >> 3) * 16 + (s & 7)
        sq_hi[mb] = s >> 2
        sq_lo[mb] = (s & 3) << 6

    return "\n".join([
        "    align 256",
        "ASSERT ($ & 255) == 0",
        "piece_page:",
        _defb_lines(bytes(piece_page)),
        "ASSERT ($ & 255) == 0",
        "piece_half:",
        _defb_lines(bytes(piece_half)),
        "ASSERT piece_half == piece_page + 256",
        "ASSERT ($ & 255) == 0",
        "sq_hi:",
        _defb_lines(bytes(sq_hi)),
        "ASSERT ($ & 255) == 0",
        "sq_lo:",
        _defb_lines(bytes(sq_lo)),
        "ASSERT sq_lo == sq_hi + 256",
    ]) + "\n"


def _h64_cold_meta(
    model: NNModel,
    net_w_pages: list[list[int]],
    net_t_bases: list[tuple[int, int]],
) -> str:
    lines: list[str] = []
    for k, sub in enumerate(model.nets):
        lines.append(f"nn_b1_net{k}:")
        lines.append(_defb_lines(sub.b1_raw))
    if model.n_nets > 1:
        lines.append("nn_net_desc:")
        for k, sub in enumerate(model.nets):
            t0, t1 = net_t_bases[k]
            cst16 = sub.cst[0] & 0xFFFF
            head = bytes(net_w_pages[k]) + bytes([t0, t1, cst16 & 0xFF, (cst16 >> 8) & 0xFF])
            lines.append(f"    ; net {k} (16 bytes)")
            lines.append(_defb_lines(head))
            lines.append(f"    defw nn_b1_net{k}")
            lines.append(f"    defb 0x{NN32_NET_SALTS[k]:02x}, 0x00, 0x00, 0x00")
    return "\n".join(lines) + "\n"


def _h64_hot_loops_inc() -> str:
    out = []

    out.append("nn_leaf_64:")
    out.extend([
        "    ld a,(bc)\n    sub (hl)\n    inc l\n    inc c\n"
        "    exx\n    add a,(hl)\n    inc l\n    ld e,a\n"
        "    inc d\n    ld a,(de)\n    defb 0xed, 0x33\n    exx"
    ] * 64)
    out.append("    ret")

    out.append("nn_stored_64:")
    out.extend(["    ld e,(hl)\n    inc l\n    inc d\n    ld a,(de)\n    defb 0xed, 0x33"] * 64)
    out.append("    ret")

    out.append("nn_store_eval_64:")
    out.extend([
        "    ld a,(bc)\n    sub (hl)\n    inc l\n    inc c\n"
        "    exx\n    add a,(hl)\n    inc l\n    ld e,a\n"
        "    inc d\n    ld a,(de)\n    defb 0xed, 0x33\n    ld a,e\n"
        "    exx\n    ld (de),a\n    inc e"
    ] * 64)
    out.append("    ret")

    out.append("nn_store_32:")
    out.extend([
        "    ld a,(bc)\n    sub (hl)\n    inc l\n    inc c\n"
        "    exx\n    add a,(hl)\n    inc l\n    ld (de),a\n    inc e\n    exx"
    ] * 32)
    out.append("    ret")

    out.append("nn_store_cap_32:")
    out.extend([
        "    ld a,(bc)\n    sub (hl)\n    inc l\n    ex de,hl\n    sub (hl)\n"
        "    inc l\n    inc c\n    exx\n    add a,(hl)\n    inc l\n"
        "    ld (de),a\n    inc e\n    exx"
    ] * 32)
    out.append("    ret")

    out.append("nn_leaf_cap_32:")
    out.extend([
        "    ld a,(bc)\n    sub (hl)\n    inc l\n    ex de,hl\n    sub (hl)\n"
        "    inc l\n    inc c\n    exx\n    add a,(hl)\n    inc l\n"
        "    ld e,a\n    inc d\n    ld a,(de)\n    defb 0xed, 0x33\n    exx"
    ] * 32)
    out.append("    ret\n")
    return "\n".join(out)


def _assemble_kernel_h64(
    model: NNModel,
    assembler: str,
    defines: dict[str, int] | None,
    with_spots: bool,
):
    net_w_pages, net_t_bases = allocate_pages_h64(model)
    t0_0, t1_0 = net_t_bases[0]
    cst0 = model.nets[0].cst[0] & 0xFFFF

    defs104 = dict(defines or {})
    defs104.update({
        "NN_R_SHIFT": model.r_shift,
        "NN_NET0_T0": t0_0,
        "NN_NET0_T1": t1_0,
        "NN_NET0_CST": cst0,
    })
    header104 = "".join(f"{k} EQU {v}\n" for k, v in defs104.items())

    with tempfile.TemporaryDirectory(prefix="cx5_nn64_") as tmp:
        folder = Path(tmp)
        (folder / "nn64_aligned.inc").write_text(_h64_aligned_inc(net_w_pages[0]), encoding="ascii")
        (folder / "top104.asm").write_text(
            f'{header104}INCLUDE "nn64_kernel.asm"\n', encoding="ascii"
        )
        cmd104 = [assembler, "-b", "-m"]
        if with_spots:
            cmd104.append("-l")
        cmd104.extend([f"-I={SOURCE}", f"-I={folder}", "top104.asm"])
        subprocess.run(cmd104, cwd=folder, check=True)
        code104 = (folder / "top104.bin").read_bytes()
        if len(code104) > PAGE_SIZE:
            raise ValueError(f"NN64 hot kernel (P104) exceeds 8 KiB: {len(code104)} bytes")
        syms104 = parse_map(folder / "top104.map")
        spots104 = _extract_spots((folder / "top104.lis").read_text(encoding="ascii", errors="replace")) if with_spots else {}

        p104_exports = {
            "P104_TARGET_PLY": syms104["nn_target_ply"] + 0x6000,
            "P104_LEAF_FLAG": syms104["nn_leaf_flag"] + 0x6000,
            "P104_LOCAL_OK": syms104["nn_local_ok"] + 0x6000,
            "P104_LAST_TOP": syms104["nn_last_top"] + 0x6000,
            "P104_CUR_T0_BASE": syms104["nn_cur_t0_base"] + 0x6000,
            "P104_EVAL_WPTR": syms104["nn_eval_wptr"] + 0x6000,
            "P104_EVAL_BPTR": syms104["nn_eval_bptr"] + 0x6000,
            "P104_HAS": syms104["nn_has"] + 0x6000,
            "P104_PIECE_PAGE": syms104["piece_page"] + 0x6000,
            "P104_SQ_HI": syms104["sq_hi"] + 0x6000,
            "P104_SCRATCH": syms104["scratch"] + 0x6000,
            "P104_ACC_BUF": syms104["acc_buf"] + 0x6000,
            "NN_N_NETS": model.n_nets,
            "NN_PHASE_RULE": model.phase_rule,
            "NN_OWN_MODE": model.own_mode,
        }
        defs105 = dict(defines or {})
        defs105.update(p104_exports)
        header105 = "".join(f"{k} EQU {v}\n" for k, v in defs105.items())
        (folder / "nn64_cold_loops.inc").write_text(_h128_cold_loops_inc(), encoding="ascii")
        (folder / "nn64_cold_meta.inc").write_text(_h64_cold_meta(model, net_w_pages, net_t_bases), encoding="ascii")
        (folder / "top105.asm").write_text(
            f'{header105}INCLUDE "nn64_cold.asm"\n', encoding="ascii"
        )
        cmd105 = [assembler, "-b", "-m"]
        if with_spots:
            cmd105.append("-l")
        cmd105.extend([f"-I={SOURCE}", f"-I={folder}", "top105.asm"])
        subprocess.run(cmd105, cwd=folder, check=True)
        code105 = (folder / "top105.bin").read_bytes()
        if len(code105) > PAGE_SIZE:
            raise ValueError(f"NN64 cold kernel (P105) exceeds 8 KiB: {len(code105)} bytes")
        syms105 = parse_map(folder / "top105.map")
        spots105 = _extract_spots((folder / "top105.lis").read_text(encoding="ascii", errors="replace")) if with_spots else {}

    syms = dict(syms104)
    syms["nn32_cold_end"] = syms105["nn32_cold_end"]
    syms["nn_c_org"] = syms105["nn_c_org"]
    if with_spots:
        return (code104, code105), syms, (spots104, spots105)
    return (code104, code105), syms


def _assemble_kernel_h128(
    model: NNModel,
    assembler: str,
    defines: dict[str, int] | None,
    with_spots: bool,
):
    net_w_even, net_t_bases = allocate_pages_h128(model)
    t0_0, t1_0 = net_t_bases[0]
    cst0 = model.nets[0].cst[0] & 0xFFFF

    defs104 = dict(defines or {})
    defs104.update({
        "NN_R_SHIFT": model.r_shift,
        "NN_NET0_T0": t0_0,
        "NN_NET0_T1": t1_0,
        "NN_NET0_CST": cst0,
    })
    header104 = "".join(f"{k} EQU {v}\n" for k, v in defs104.items())

    with tempfile.TemporaryDirectory(prefix="cx5_nn128_") as tmp:
        folder = Path(tmp)
        (folder / "nn128_aligned.inc").write_text(_h128_aligned_inc(net_w_even[0]), encoding="ascii")
        (folder / "top104.asm").write_text(
            f'{header104}INCLUDE "nn128_kernel.asm"\n', encoding="ascii"
        )
        cmd104 = [assembler, "-b", "-m"]
        if with_spots:
            cmd104.append("-l")
        cmd104.extend([f"-I={SOURCE}", f"-I={folder}", "top104.asm"])
        subprocess.run(cmd104, cwd=folder, check=True)
        code104 = (folder / "top104.bin").read_bytes()
        if len(code104) > PAGE_SIZE:
            raise ValueError(f"NN128 hot kernel (P104) exceeds 8 KiB: {len(code104)} bytes")
        syms104 = parse_map(folder / "top104.map")
        spots104 = _extract_spots((folder / "top104.lis").read_text(encoding="ascii", errors="replace")) if with_spots else {}

        p104_exports = {
            "P104_TARGET_PLY": syms104["nn_target_ply"] + 0x6000,
            "P104_LEAF_FLAG": syms104["nn_leaf_flag"] + 0x6000,
            "P104_LOCAL_OK": syms104["nn_local_ok"] + 0x6000,
            "P104_LAST_TOP": syms104["nn_last_top"] + 0x6000,
            "P104_CUR_T0_BASE": syms104["nn_cur_t0_base"] + 0x6000,
            "P104_EVAL_WPTR": syms104["nn_eval_wptr"] + 0x6000,
            "P104_EVAL_BPTR": syms104["nn_eval_bptr"] + 0x6000,
            "P104_HAS": syms104["nn_has"] + 0x6000,
            "P104_PIECE_PAGE": syms104["piece_page"] + 0x6000,
            "P104_SQ_HI": syms104["sq_hi"] + 0x6000,
            "P104_SCRATCH": syms104["scratch"] + 0x6000,
            "P104_ACC_BUF": syms104["acc_buf"] + 0x6000,
            "NN_N_NETS": model.n_nets,
            "NN_PHASE_RULE": model.phase_rule,
            "NN_OWN_MODE": model.own_mode,
        }
        defs105 = dict(defines or {})
        defs105.update(p104_exports)
        header105 = "".join(f"{k} EQU {v}\n" for k, v in defs105.items())
        (folder / "nn128_cold_loops.inc").write_text(_h128_cold_loops_inc(), encoding="ascii")
        (folder / "nn128_cold_meta.inc").write_text(_h128_cold_meta(model, net_w_even, net_t_bases), encoding="ascii")
        (folder / "top105.asm").write_text(
            f'{header105}INCLUDE "nn128_cold.asm"\n', encoding="ascii"
        )
        cmd105 = [assembler, "-b", "-m"]
        if with_spots:
            cmd105.append("-l")
        cmd105.extend([f"-I={SOURCE}", f"-I={folder}", "top105.asm"])
        subprocess.run(cmd105, cwd=folder, check=True)
        code105 = (folder / "top105.bin").read_bytes()
        if len(code105) > PAGE_SIZE:
            raise ValueError(f"NN128 cold kernel (P105) exceeds 8 KiB: {len(code105)} bytes")
        syms105 = parse_map(folder / "top105.map")
        spots105 = _extract_spots((folder / "top105.lis").read_text(encoding="ascii", errors="replace")) if with_spots else {}

    syms = dict(syms104)
    syms["nn32_cold_end"] = syms105["nn32_cold_end"]
    syms["nn_c_org"] = syms105["nn_c_org"]
    if with_spots:
        return (code104, code105), syms, (spots104, spots105)
    return (code104, code105), syms


def assemble_kernel(
    assembler: str = "z88dk-z80asm",
    defines: dict[str, int] | None = None,
    *,
    model_path: Path = DEFAULT_MODEL,
    with_spots: bool = False,
):
    model = load_nqv3(model_path)
    if model.h == 64:
        return _assemble_kernel_h64(model, assembler, defines, with_spots)
    if model.h == 128:
        return _assemble_kernel_h128(model, assembler, defines, with_spots)
    net_kb_bases, net_t0_pages = allocate_pages(model)
    kb0 = list(net_kb_bases[0])
    while len(kb0) < 4:
        kb0.append(kb0[0])

    defs104 = dict(defines or {})
    defs104.update({
        "NN_R_SHIFT": model.r_shift,
        "NN_KB0_PAGE": kb0[0],
        "NN_KB1_PAGE": kb0[1],
        "NN_KB2_PAGE": kb0[2],
        "NN_KB3_PAGE": kb0[3],
    })
    header104 = "".join(f"{k} EQU {v}\n" for k, v in defs104.items())

    with tempfile.TemporaryDirectory(prefix="cx5_nn32_") as tmp:
        folder = Path(tmp)
        (folder / "nn32_hot_loops.inc").write_text(_hot_loops_inc(), encoding="ascii")
        (folder / "nn32_aligned.inc").write_text(_meta_aligned(kb0[0]), encoding="ascii")
        (folder / "nn32_ph_page.inc").write_text(_ph_page_inc(model.nets[0], net_t0_pages[0]), encoding="ascii")
        (folder / "top104.asm").write_text(
            f'{header104}INCLUDE "nn32_kernel.asm"\n', encoding="ascii"
        )
        cmd104 = [assembler, "-b", "-m"]
        if with_spots:
            cmd104.append("-l")
        cmd104.extend([f"-I={SOURCE}", f"-I={folder}", "top104.asm"])
        subprocess.run(cmd104, cwd=folder, check=True)
        code104 = (folder / "top104.bin").read_bytes()
        if len(code104) > PAGE_SIZE:
            raise ValueError(f"NN32 hot kernel (P104) exceeds 8 KiB: {len(code104)} bytes")
        syms104 = parse_map(folder / "top104.map")
        spots104 = _extract_spots((folder / "top104.lis").read_text(encoding="ascii", errors="replace")) if with_spots else {}

        # Export Page 104 shared symbols shifted by +0x6000 (MMU7 0xE000..0xFFFF) to Page 105!
        p104_exports = {
            "P104_TARGET_PLY": syms104["nn_target_ply"] + 0x6000,
            "P104_LEAF_FLAG": syms104["nn_leaf_flag"] + 0x6000,
            "P104_LOCAL_OK": syms104["nn_local_ok"] + 0x6000,
            "P104_LAST_TOP": syms104["nn_last_top"] + 0x6000,
            "P104_CUR_PHASE": syms104["nn_cur_phase"] + 0x6000,
            "P104_FAST_WS": syms104["nn_fast_ws"] + 0x6000,
            "P104_EVAL_WPTR": syms104["nn_eval_wptr"] + 0x6000,
            "P104_EVAL_BPTR": syms104["nn_eval_bptr"] + 0x6000,
            "P104_KB_BASE": syms104["nn_kb_base"] + 0x6000,
            "P104_PIECE_PAGE": syms104["piece_page"] + 0x6000,
            "P104_SQ_HI": syms104["sq_hi"] + 0x6000,
            "P104_PH_PAGE": syms104["nn_ph_page"] + 0x6000,
            "P104_META": syms104["nn_meta_page"] + 0x6000,
            "P104_HAS": syms104["nn_has"] + 0x6000,
            "P104_WS": syms104["nn_ws"] + 0x6000,
            "P104_BS": syms104["nn_bs"] + 0x6000,
            "P104_PH": syms104["nn_ph"] + 0x6000,
            "P104_ACC_BUF": syms104["acc_buf"] + 0x6000,
            "NN_N_NETS": model.n_nets,
            "NN_PHASE_RULE": model.phase_rule,
            "NN_OWN_MODE": model.own_mode,
        }
        defs105 = dict(defines or {})
        defs105.update(p104_exports)
        header105 = "".join(f"{k} EQU {v}\n" for k, v in defs105.items())
        (folder / "nn32_cold_loops.inc").write_text(_cold_loops_inc(), encoding="ascii")
        (folder / "nn32_cold_meta.inc").write_text(_cold_meta(model, net_kb_bases, net_t0_pages), encoding="ascii")
        (folder / "top105.asm").write_text(
            f'{header105}INCLUDE "nn32_cold.asm"\n', encoding="ascii"
        )
        cmd105 = [assembler, "-b", "-m"]
        if with_spots:
            cmd105.append("-l")
        cmd105.extend([f"-I={SOURCE}", f"-I={folder}", "top105.asm"])
        subprocess.run(cmd105, cwd=folder, check=True)
        code105 = (folder / "top105.bin").read_bytes()
        if len(code105) > PAGE_SIZE:
            raise ValueError(f"NN32 cold kernel (P105) exceeds 8 KiB: {len(code105)} bytes")
        syms105 = parse_map(folder / "top105.map")
        spots105 = _extract_spots((folder / "top105.lis").read_text(encoding="ascii", errors="replace")) if with_spots else {}

    syms = dict(syms104)
    syms["nn32_cold_end"] = syms105["nn32_cold_end"]
    syms["nn_c_org"] = syms105["nn_c_org"]
    if with_spots:
        return (code104, code105), syms, (spots104, spots105)
    return (code104, code105), syms


def z80n_spots(
    defines: dict[str, int] | None = None,
    assembler: str = "z88dk-z80asm",
    *,
    model_path: Path = DEFAULT_MODEL,
) -> tuple[dict[int, int], dict[int, int]]:
    _, _, spots = assemble_kernel(assembler, defines, model_path=model_path, with_spots=True)
    return spots


def build_pages(
    assembler: str = "z88dk-z80asm",
    defines: dict[str, int] | None = None,
    *,
    model_path: Path = DEFAULT_MODEL,
) -> tuple[dict[int, bytes], dict[str, int], dict]:
    """Build exact {page_no: 8192 B} map for any v2 or NQV3 H=32 / H=128 model (<= 64 pages)."""
    model = load_nqv3(model_path)
    (code104, code105), symbols = assemble_kernel(assembler, defines, model_path=model_path)

    pages: dict[int, bytes] = {
        NN32_CODE_PAGE: code104.ljust(PAGE_SIZE, b"\0"),
        NN32_COLD_PAGE: code105.ljust(PAGE_SIZE, b"\0"),
    }
    if model.h == 64:
        net_w_pages, net_t_bases = allocate_pages_h64(model)
        for k, sub in enumerate(model.nets):
            w_pgs = pack_w1_h64_pages(sub.w_raw)
            for pt, pg_blob in enumerate(w_pgs):
                pages[net_w_pages[k][pt]] = pg_blob
            t0, t1 = net_t_bases[k]
            pages[t0] = sub.t_raw[0 : PAGE_SIZE]
            pages[t0 + 1] = sub.t_raw[PAGE_SIZE : 2 * PAGE_SIZE]
            pages[t1] = sub.t_raw[2 * PAGE_SIZE : 3 * PAGE_SIZE]
            pages[t1 + 1] = sub.t_raw[3 * PAGE_SIZE : 4 * PAGE_SIZE]
        meta = {
            "n_nets": model.n_nets,
            "h": model.h,
            "kb": model.kb,
            "ob": model.ob,
            "own_mode": model.own_mode,
            "has_thr19": bool(model.flags & NQV3_FLAG_THREATS19),
            "r_shift": model.r_shift,
            "phase_rule": model.phase_rule,
            "kb_rule": model.kb_rule,
            "total_pages": len(pages),
            "w_pages": net_w_pages,
            "t_bases": net_t_bases,
            "ro_pages": tuple(sorted(p for p in pages if p not in (NN32_CODE_PAGE, NN32_COLD_PAGE))),
        }
        return pages, symbols, meta
    if model.h == 128:
        net_w_even, net_t_bases = allocate_pages_h128(model)
        for k, sub in enumerate(model.nets):
            w_pairs = pack_w1_h128_pages(sub.w_raw)
            for pt, (own_pg, opp_pg) in enumerate(w_pairs):
                ev = net_w_even[k][pt]
                pages[ev] = own_pg
                pages[ev | 1] = opp_pg
            t0, t1 = net_t_bases[k]
            for i in range(4):
                pages[t0 + i] = sub.t_raw[i * PAGE_SIZE : (i + 1) * PAGE_SIZE]
                pages[t1 + i] = sub.t_raw[(4 + i) * PAGE_SIZE : (5 + i) * PAGE_SIZE]
        meta = {
            "n_nets": model.n_nets,
            "h": model.h,
            "kb": model.kb,
            "ob": model.ob,
            "own_mode": model.own_mode,
            "has_thr19": bool(model.flags & NQV3_FLAG_THREATS19),
            "r_shift": model.r_shift,
            "phase_rule": model.phase_rule,
            "kb_rule": model.kb_rule,
            "total_pages": len(pages),
            "w_even": net_w_even,
            "t_bases": net_t_bases,
            "ro_pages": tuple(sorted(p for p in pages if p not in (NN32_CODE_PAGE, NN32_COLD_PAGE))),
        }
        return pages, symbols, meta

    net_kb_bases, net_t0_pages = allocate_pages(model)
    for k, sub in enumerate(model.nets):
        for kb_idx, base_pg in enumerate(net_kb_bases[k]):
            w3 = pack_kb_weights_3pages(sub.w_raw, kb_idx)
            for off, blob in enumerate(w3):
                pages[base_pg + off] = blob
        for ob_idx, t0_pg in enumerate(net_t0_pages[k]):
            t_off = ob_idx * 2 * PAGE_SIZE
            pages[t0_pg] = sub.t_raw[t_off : t_off + PAGE_SIZE]
            pages[t0_pg + 1] = sub.t_raw[t_off + PAGE_SIZE : t_off + 2 * PAGE_SIZE]

    meta = {
        "n_nets": model.n_nets,
        "h": model.h,
        "kb": model.kb,
        "ob": model.ob,
        "own_mode": model.own_mode,
        "has_thr19": bool(model.flags & NQV3_FLAG_THREATS19),
        "r_shift": model.r_shift,
        "phase_rule": model.phase_rule,
        "kb_rule": model.kb_rule,
        "total_pages": len(pages),
        "kb_bases": net_kb_bases,
        "t0_pages": net_t0_pages,
        "ro_pages": tuple(sorted(p for p in pages if p not in (NN32_CODE_PAGE, NN32_COLD_PAGE))),
    }
    return pages, symbols, meta


def build_banks(
    assembler: str = "z88dk-z80asm",
    defines: dict[str, int] | None = None,
    *,
    model_path: Path = LEGACY_MODEL,
):
    """Build legacy 8-bank (131,072 B, pages 96..111) blob for 1-net KB=2 OB=4 models."""
    pages, symbols, _ = build_pages(assembler, defines, model_path=model_path)
    if set(pages) != set(range(96, 112)):
        raise ValueError(
            f"Model spans pages outside 96..111 ({len(pages)} pages); use build_pages() instead of build_banks()"
        )
    blob = b"".join(pages[p] for p in range(96, 112))
    if len(blob) != NN32_BANK_COUNT * BANK_SIZE:
        raise ValueError(f"NN32 bank blob size mismatch: {len(blob)}")
    return blob, symbols


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--model", type=Path, default=DEFAULT_MODEL)
    parser.add_argument("--assembler", default="z88dk-z80asm")
    parser.add_argument("--bh-hi", type=lambda s: int(s, 0), default=0x3E)
    parser.add_argument("--stack-ok", type=lambda s: int(s, 0), default=0x6EFF)
    args = parser.parse_args(argv)
    defines = {"NN_BH_HI": args.bh_hi, "NN_STACK_OK_VAR": args.stack_ok}
    pages, symbols, meta = build_pages(args.assembler, defines, model_path=args.model)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    if set(pages) == set(range(96, 112)):
        blob = b"".join(pages[p] for p in range(96, 112))
        args.output.write_bytes(blob)
    else:
        # Write ordered page table binary (magic 'NP32', u16 count, [u8 page, 8192B]*)
        out = bytearray(struct.pack("<4sH", b"NP32", len(pages)))
        for p in sorted(pages):
            out.append(p)
            out.extend(pages[p])
        args.output.write_bytes(bytes(out))
    print(
        f"NN32 ({meta['n_nets']}x H={meta['h']} KB={meta['kb']} OB={meta['ob']} OWN={meta['own_mode']} "
        f"T19={int(meta['has_thr19'])} pages={meta['total_pages']}/64), "
        f"P104={symbols['nn32_end'] - symbols['nn_org']} B, "
        f"P105={symbols['nn32_cold_end'] - symbols['nn_c_org']} B -> {args.output}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
