#!/usr/bin/env python3
"""Generate Next 2 MB 128 KiB (8 x 16 KiB banks) v2 runtime payload for CX5 H=32 NNUE."""

from __future__ import annotations

import argparse
import hashlib
from pathlib import Path
import re
import struct
import subprocess
import tempfile

from gen_overlay_defs import parse_map

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "asm/chess/cx5"
DEFAULT_MODEL = SOURCE / "q_g3_ob4_kb2.bin"
EXPECTED_MODEL_SHA256 = "e40df577694f9bc956ec6b199b4f9ef26b41761bf3eda87e42d1ae259659e866"

MAGIC_Q_V2 = 0x3256514E
PAGE_SIZE = 8192
BANK_SIZE = 16384
NN32_BANK_COUNT = 8  # Banks 48..55 (pages 96..111 = 131,072 bytes)
NN32_WEIGHT_PAGE_BASE = 96
NN32_T0_PAGES = (102, 106, 108, 110)
NN32_T1_PAGES = (103, 107, 109, 111)
NN32_CODE_PAGE = 104
NN32_RO_PAGES = (96, 97, 98, 99, 100, 101, 102, 103, 106, 107, 108, 109, 110, 111)


def load_model(model_path: Path = DEFAULT_MODEL):
    raw = model_path.read_bytes()
    if model_path == DEFAULT_MODEL:
        digest = hashlib.sha256(raw).hexdigest()
        if digest != EXPECTED_MODEL_SHA256:
            raise ValueError(f"Unexpected {model_path} SHA-256: {digest}")
    if len(raw) < 24:
        raise ValueError(f"Truncated NN32 model file: {model_path}")
    magic, h, act, ob, kb, r = struct.unpack_from("<I5i", raw, 0)
    if (magic, h, act, ob, kb, r) != (MAGIC_Q_V2, 32, 1, 4, 2, 2):
        raise ValueError(
            f"Unsupported NN32 v2 header: magic={magic:#x}, H={h}, ACT={act}, OB={ob}, KB={kb}, R={r}"
        )
    w_len = kb * 768 * h
    b1_len = kb * h
    t_len = ob * 2 * h * 256
    hdr_len = 24 + 4 * ob
    if len(raw) != hdr_len + w_len + b1_len + t_len:
        raise ValueError(f"Unexpected NN32 model length: {len(raw)}")
    cst = struct.unpack_from(f"<{ob}i", raw, 24)
    w_off = hdr_len
    b1_off = w_off + w_len
    t_off = b1_off + b1_len
    return h, act, ob, kb, r, cst, raw[w_off:b1_off], raw[b1_off:t_off], raw[t_off:]


def pack_weights_pages(w_raw: bytes) -> bytes:
    """Pack KB=2 * 768 * 32 int8 weights into 6 x 8K pages (pages 96..101).

    Each page holds 2 piece types x 2 perspectives = 4 x (64 sq * 32 B) blocks:
      +0x0000: (b=0, k=2*pair),   +0x0800: (b=1, k=2*pair)
      +0x1000: (b=0, k=2*pair+1), +0x1800: (b=1, k=2*pair+1)
    """
    def w_block(kb: int, b: int, k: int) -> bytes:
        base = (kb * 768 + (b * 6 + k) * 64) * 32
        return w_raw[base : base + 64 * 32]

    pages = bytearray()
    for kb in range(2):
        for pair in range(3):
            page = bytearray()
            for k in (pair * 2, pair * 2 + 1):
                for b in range(2):
                    page += w_block(kb, b, k)
            assert len(page) == PAGE_SIZE
            pages += page
    return bytes(pages)


def _defb_lines(data: bytes, per_line: int = 16) -> str:
    return "\n".join(
        "    defb " + ",".join(f"0x{b:02x}" for b in data[i : i + per_line])
        for i in range(0, len(data), per_line)
    )


def _meta_scalars(cst: tuple[int, ...], r: int, b1: bytes) -> str:
    # Fold +(R >> 1) rounding into cst[ob] so Z80 `sra h; rr l` equals (s + (R >> 1)) >> 1.
    round_bias = [(c + (r >> 1)) & 0xFFFF for c in cst]
    bias_words = ", ".join(f"0x{w:04x}" for w in round_bias)
    ob_t0 = ", ".join(str(p) for p in NN32_T0_PAGES)
    # CX5 piece codes: 1=P, 2=N, 3=B, 4=R, 5=Q, 6=K. Phase weights match qhook_v2.c pv[7].
    pv_tab = "0, 0, 1, 1, 2, 4, 0, 0"
    # King state (kb << 1) | mir_bit indexed by mailbox sq & 15 (files a..h occupy 4..11).
    kstate_tab = "0, 0, 0, 0, 0, 0, 2, 2, 3, 3, 1, 1, 0, 0, 0, 0"
    bit_tab = "1, 2, 4, 8, 16, 32, 64, 128"
    # Precomputed (hi_xor, row_xor, lo_xor, kb_add) for view idx = (v << 2) | (kb << 1) | mir (0..7).
    view_rows = []
    for idx in range(8):
        v = (idx >> 2) & 1
        kb = (idx >> 1) & 1
        mir = idx & 1
        view_rows.append(
            f"0x{0x0F if v else 0x00:02x}, 0x{0x07 if v else 0x00:02x}, "
            f"0x{0xE0 if mir else 0x00:02x}, 0x{3 if kb else 0:02x}"
        )
    return "\n".join([
        f"nn_bias_tab:    defw {bias_words}",
        f"nn_ob_t0:       defb {ob_t0}",
        f"nn_pv_tab:      defb {pv_tab}",
        f"nn_kstate_tab:  defb {kstate_tab}",
        f"nn_bit_tab:     defb {bit_tab}",
        "nn_view_tab:",
        *[f"    defb {row}" for row in view_rows],
        "nn_b1_kb0:",
        _defb_lines(b1[:32]),
        "nn_b1_kb1:",
        _defb_lines(b1[32:64]),
    ]) + "\n"


def _meta_aligned() -> str:
    piece_page = [0] * 256
    piece_slot = [0] * 256
    for idx in range(6):
        pg = NN32_WEIGHT_PAGE_BASE + (idx >> 1)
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


def _loops_inc() -> str:
    out = []

    # Fast fused leaf over one 32-unit half.
    # In: BC = src32, HL = W_from32, HL' = W_to32, D' = 0xBF or 0xDF, BC' = sum.
    # Out: primary regs active, BC' = updated sum.
    out.append("nn_leaf_half:")
    out.extend([
        "    ld a,(bc)\n    sub (hl)\n    inc l\n    inc c\n"
        "    exx\n    add a,(hl)\n    inc l\n    ld e,a\n"
        "    inc d\n    ld a,(de)\n    defb 0xed, 0x33\n    exx"
    ] * 32)
    out.append("    ret")

    # Dot product of one 32-unit accumulator half.
    # In: HL = acc32, D = 0xBF or 0xDF, BC = sum. Out: BC = updated sum.
    out.append("nn_stored_half:")
    out.extend(["    ld e,(hl)\n    inc l\n    inc d\n    ld a,(de)\n    defb 0xed, 0x33"] * 32)
    out.append("    ret")

    # Store one 32-unit diff update: dst'[j] = src[j] - W_from[j] + W_to[j].
    # In: BC = src32, HL = W_from32, DE' = dst32, HL' = W_to32. Safe when dst == src.
    out.append("nn_store_half:")
    out.extend([
        "    ld a,(bc)\n    sub (hl)\n    inc l\n    inc c\n"
        "    exx\n    add a,(hl)\n    inc l\n    ld (de),a\n    inc e\n    exx"
    ] * 32)
    out.append("    ret")

    # Subtract one 32-unit weight vector: dst[j] = src[j] - W_taken[j].
    # In: DE = src32, HL = W_taken32, BC = dst32. Safe when dst == src.
    out.append("nn_victim_half:")
    out.extend([
        "    ld a,(de)\n    sub (hl)\n    ld (bc),a\n    inc e\n    inc l\n    inc c"
    ] * 32)
    out.append("    ret")

    # Accumulate in place: dst[j] += W[j]. In: DE = dst32, HL = W32.
    out.append("nn_add_w32:")
    out.extend(["    ld a,(de)\n    add a,(hl)\n    ld (de),a\n    inc e\n    inc l"] * 32)
    out.append("    ret")

    # Subtract in place: dst[j] -= W[j]. In: DE = dst32, HL = W32.
    out.append("nn_sub_w32:")
    out.extend(["    ld a,(de)\n    sub (hl)\n    ld (de),a\n    inc e\n    inc l"] * 32)
    out.append("    ret")

    # Fused 16-unit store capture update (call twice for 32 units):
    # dst'[j] = src[j] - W_from[j] - W_taken[j] + W_to[j].
    # In: BC = src32, HL = W_from32, DE = W_taken32 (MMU6), DE' = dst32, HL' = W_to32.
    out.append("nn_store_cap16:")
    out.extend([
        "    ld a,(bc)\n    sub (hl)\n    inc l\n    ex de,hl\n    sub (hl)\n"
        "    inc l\n    inc c\n    exx\n    add a,(hl)\n    inc l\n"
        "    ld (de),a\n    inc e\n    exx"
    ] * 16)
    out.append("    ret")

    # Fused 16-unit leaf capture eval (call twice for 32 units; same MMU0 page):
    # sum' += T[src[j] - W_from[j] - W_taken[j] + W_to[j]].
    # In: BC = src32, HL = W_from32, DE = W_taken32, HL' = W_to32, D' = 0xBF/0xDF, BC' = sum.
    out.append("nn_leaf_cap16:")
    out.extend([
        "    ld a,(bc)\n    sub (hl)\n    inc l\n    ex de,hl\n    sub (hl)\n"
        "    inc l\n    inc c\n    exx\n    add a,(hl)\n    inc l\n"
        "    ld e,a\n    inc d\n    ld a,(de)\n    defb 0xed, 0x33\n    exx"
    ] * 16)
    out.append("    ret\n")
    return "\n".join(out)


def assemble_kernel(
    assembler: str = "z88dk-z80asm",
    defines: dict[str, int] | None = None,
    *,
    model_path: Path = DEFAULT_MODEL,
    with_spots: bool = False,
):
    _, _, _, _, r, cst, _, b1, _ = load_model(model_path)
    defs = dict(defines or {})
    header = "".join(f"{k} EQU {v}\n" for k, v in defs.items())
    with tempfile.TemporaryDirectory(prefix="cx5_nn32_") as tmp:
        folder = Path(tmp)
        (folder / "nn32_meta.inc").write_text(_meta_scalars(cst, r, b1), encoding="ascii")
        (folder / "nn32_aligned.inc").write_text(_meta_aligned(), encoding="ascii")
        (folder / "nn32_loops.inc").write_text(_loops_inc(), encoding="ascii")
        (folder / "top.asm").write_text(header + 'INCLUDE "nn32.asm"\n', encoding="ascii")
        cmd = [assembler, "-b", "-m"]
        if with_spots:
            cmd.append("-l")
        cmd.extend([f"-I={SOURCE}", f"-I={folder}", "top.asm"])
        subprocess.run(cmd, cwd=folder, check=True)
        code = (folder / "top.bin").read_bytes()
        symbols = parse_map(folder / "top.map")
        spots: dict[int, int] = {}
        if with_spots:
            lis = (folder / "top.lis").read_text(encoding="ascii", errors="ignore")
            for line in lis.splitlines():
                m = re.match(r"\s*\d+\s+([0-9A-Fa-f]{4,6})\s+(?:ED|ed)\s*(30|31|32|33|91|92)", line)
                if m:
                    spots[0x8000 + int(m.group(1), 16)] = int(m.group(2), 16)
    if len(code) > PAGE_SIZE:
        raise ValueError(f"NN32 kernel page overflow: {len(code)} > {PAGE_SIZE}")
    if with_spots:
        return code, symbols, spots
    return code, symbols


def z80n_spots(
    defines: dict[str, int] | None = None,
    assembler: str = "z88dk-z80asm",
    *,
    model_path: Path = DEFAULT_MODEL,
) -> dict[int, int]:
    _, _, spots = assemble_kernel(assembler, defines, model_path=model_path, with_spots=True)
    return spots


def build_banks(
    assembler: str = "z88dk-z80asm",
    defines: dict[str, int] | None = None,
    *,
    model_path: Path = DEFAULT_MODEL,
):
    _, _, _, _, _, _, w_raw, _, t_raw = load_model(model_path)
    weights_6pages = pack_weights_pages(w_raw)
    kernel_code, symbols = assemble_kernel(assembler, defines, model_path=model_path)
    t_ob0 = t_raw[: 2 * PAGE_SIZE]
    t_ob1_3 = t_raw[2 * PAGE_SIZE :]
    blob = weights_6pages + t_ob0 + kernel_code.ljust(2 * PAGE_SIZE, b"\0") + t_ob1_3
    if len(blob) != NN32_BANK_COUNT * BANK_SIZE:
        raise ValueError(f"NN32 bank blob size mismatch: {len(blob)}")
    return blob, symbols


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--assembler", default="z88dk-z80asm")
    parser.add_argument("--bh-hi", type=lambda s: int(s, 0), default=0x3E)
    parser.add_argument("--stack-ok", type=lambda s: int(s, 0), default=0x6EFF)
    args = parser.parse_args(argv)
    defines = {"NN_BH_HI": args.bh_hi, "NN_STACK_OK_VAR": args.stack_ok}
    blob, symbols = build_banks(args.assembler, defines)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_bytes(blob)
    print(
        f"NN32 banks ({NN32_BANK_COUNT} x 16K = {len(blob)} B), "
        f"kernel {symbols['nn32_end'] - symbols['nn_org']} B -> {args.output}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
