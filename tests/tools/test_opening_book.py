"""Verify the 2048-byte opening book packer, bounds safety, and Z80 cx_ring parity."""

from pathlib import Path
import random
import struct
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "build" / "pychess")]

import z80
import build_cx5
import pack_opening_book as pb

BOOK_DATA = 0x2900
BOOK_CODE = 0x3100
SNAP_ADDR = 0xFF20
LEVEL_ADDR = 0x8000
CALL_ADDR = 0xC000


def assemble_book_code(tmp: Path) -> bytes:
    (tmp / "classic_think_defs.asm").write_text(
        f"_netchesszx_cpu_level EQU {LEVEL_ADDR:#x}\n", encoding="ascii"
    )
    out = tmp / "book_classic_page.bin"
    subprocess.run(
        [
            "z88dk-z80asm",
            "-b",
            "-m",
            f"-I={tmp}",
            f"-I={ROOT}",
            f"-O={tmp}",
            "-o=book_classic_page.bin",
            str(ROOT / "asm/spectrum/book_classic_page.asm"),
        ],
        check=True,
    )
    return out.read_bytes()


def run_z80_call(cpu: z80.Z80Machine, entry: int, de_val: int = 0) -> tuple[bool, int]:
    """Call entry with DE=de_val; return (Z_flag, ticks)."""
    mem = cpu.memory
    mem[CALL_ADDR] = 0xCD
    struct.pack_into("<H", mem, CALL_ADDR + 1, entry)
    cpu.pc = CALL_ADDR
    cpu.sp = 0xFDF0
    cpu.de = de_val
    cpu.ix = 0xBEEF
    cpu.iy = 0x5C3A
    cpu.set_breakpoint(CALL_ADDR + 3)
    ticks = 0
    while cpu.pc != CALL_ADDR + 3:
        before = cpu.frame_tick
        cpu.ticks_to_stop = 100_000
        cpu.run()
        ticks += (cpu.frame_tick - before) % 100_000
        assert ticks < 200_000, f"Timeout at PC={cpu.pc:#06x}"
    assert cpu.ix == 0xBEEF and cpu.iy == 0x5C3A, "IX/IY clobbered"
    return bool(cpu.f & 0x40), ticks


def fix_checksum(buf: bytearray) -> bytes:
    """Recompute offset 0..1 so 16-bit LE word sum == BOOK_MAGIC (0xB00C)."""
    words = struct.unpack_from("<1024H", buf, 0)
    chk = (pb.MAGIC - sum(words[1:])) & 0xFFFF
    struct.pack_into("<H", buf, 0, chk)
    return bytes(buf)


def cx5_s_zk24(zt: bytes, snap67: bytes) -> bytes:
    """Exact Python mirror of CX5 cx_begin's 24-bit S_ZK[0..2] (E, D, C)."""
    e = d = c = 0
    tbl = "PNBRQK"
    for sq in range(64):
        ch = chr(snap67[sq])
        if ch == ".":
            continue
        code = (tbl.index(ch.upper()) + 1) | (0x80 if ch.islower() else 0)
        mb = (sq & 0x38) + sq + 0x44
        h = code - 1
        l = (h & 0x80) ^ (8 if (h & 1) else 0) ^ mb
        page = ((h & 6) >> 1) * 256
        e ^= zt[page + (l & 255)]
        d ^= zt[page + ((l + 1) & 255)]
        c ^= zt[page + ((l + 2) & 255)]
    side = snap67[64]
    if side:
        e ^= 0xFF
    e ^= snap67[65]
    ep = snap67[66]
    if ep < 64:
        f = ep & 7
        pushed = ep + 8 if side == 0 else ep - 8
        pawn = ord("P") if side == 0 else ord("p")
        can_ep = (f > 0 and snap67[pushed - 1] == pawn) or (f < 7 and snap67[pushed + 1] == pawn)
        if can_ep:
            d ^= (ep & 0x38) + ep + 0x44
    return bytes((e, d, c))


def apply_snap_move(snap67: bytes, uci: str) -> bytes:
    """Apply a legal non-EP non-promotion move to snap67."""
    s = bytearray(snap67)
    f_sq = pb.uci_to_sq(uci[:2])
    t_sq = pb.uci_to_sq(uci[2:4])
    p = s[f_sq]
    s[f_sq] = ord(".")
    s[t_sq] = p
    if (p | 0x20) == ord("k"):
        if t_sq == f_sq + 2:
            s[f_sq + 1] = s[f_sq + 3]
            s[f_sq + 3] = ord(".")
        elif t_sq == f_sq - 2:
            s[f_sq - 1] = s[f_sq - 4]
            s[f_sq - 4] = ord(".")
    masks = {0: 0xF7, 4: 0xF3, 7: 0xFB, 56: 0xFD, 60: 0xFC, 63: 0xFE}
    s[65] &= masks.get(f_sq, 0xFF) & masks.get(t_sq, 0xFF)
    s[66] = (f_sq + t_sq) // 2 if ((p | 0x20) == ord("p") and abs(t_sq - f_sq) == 16) else 0xFF
    s[64] ^= 1
    return bytes(s)


def main():
    tsv = ROOT / "asm/vendor/cx-engine/src/book/opening_book.tsv"
    rows = pb.read_tsv(tsv)
    image, stats = pb.pack_rows(rows)
    assert len(image) == pb.BOOK_SIZE
    assert stats["positions"] >= 250
    assert stats["max_bucket_bytes"] <= 255
    print(f"[OK] Packed {stats['positions']} positions, {stats['moves']} moves, {stats['payload_bytes']}/1918 B")

    cx_img, cx_map_bytes = build_cx5.assemble()
    zt = cx_img[build_cx5.LOW : build_cx5.LOW + 768]

    with tempfile.TemporaryDirectory(prefix="book_z80_") as td:
        code = assemble_book_code(Path(td))
        assert len(code) == 786
        print(f"[OK] Assembled book_classic_page.bin ({len(code)} B)")

        cpu = z80.Z80Machine()
        mem = cpu.memory
        cpu.set_memory_block(0x9000, zt)
        cpu.set_memory_block(BOOK_DATA, image)
        cpu.set_memory_block(BOOK_CODE, code)

        # 1. Corrupt single bit -> checksum rejects
        mem[BOOK_DATA] ^= 0x01
        run_z80_call(cpu, BOOK_CODE)
        mem[LEVEL_ADDR] = 0
        mem[SNAP_ADDR : SNAP_ADDR + 67] = rows[0][1] + b"\xff"
        hit, _ = run_z80_call(cpu, BOOK_CODE + 3, SNAP_ADDR)
        assert not hit, "Corrupted checksum should miss"

        # 2. Adversarial 2-bit corruptions that PRESERVE 0xB00C checksum!
        # (a) Sum of bucket lengths > 1918 while preserving 0xB00C -> book_init must reject
        bad_len = bytearray(image)
        bad_len[2] = min(255, bad_len[2] + 20)
        cpu.set_memory_block(BOOK_DATA, fix_checksum(bad_len))
        run_z80_call(cpu, BOOK_CODE)
        mem[SNAP_ADDR : SNAP_ADDR + 67] = rows[0][1] + b"\xff"
        hit, _ = run_z80_call(cpu, BOOK_CODE + 3, SNAP_ADDR)
        assert not hit, "Overflowing bucket_len sum with valid checksum must reject"

        # (b) Clear last_flag (bit 7) in the LAST bucket (ending at byte 2048) while preserving 0xB00C
        #     AND set sentinel trap at BOOK_DATA+2048 so any OOB data read fails!
        last_bkt = max(b for b in range(pb.BUCKETS) if image[2 + b] > 0)
        assert last_bkt == pb.BUCKETS - 1, f"Expected non-empty last bucket 127, got {last_bkt}"
        off = pb.HEADER_SIZE + sum(image[2 : 2 + last_bkt])
        blen = image[2 + last_bkt]
        assert off + blen == pb.BOOK_SIZE, f"Expected last bucket to end at {pb.BOOK_SIZE}, got {off + blen}"
        known_keys = {pb.snap66_hash(r[1]) for r in rows}
        last_bkt_row = next(r for r in rows if pb.snap66_hash(r[1])[0] == last_bkt)

        # Build a genuinely unknown position hashing to last_bkt (127)
        fake_last_bkt = None
        for n in range(1, 50000):
            cand = bytearray(rows[0][1])
            cand[16] = ord("P") if (n & 1) else ord("N")
            cand[17] = ord("a") + ((n >> 1) & 15)
            cand[18] = ord("A") + ((n >> 5) & 15)
            cand[19] = ord("0") + ((n >> 9) & 7)
            k = pb.snap66_hash(bytes(cand))
            if k[0] == last_bkt and k not in known_keys:
                fake_last_bkt = bytes(cand)
                break
        assert fake_last_bkt is not None and fake_last_bkt != rows[0][1]

        # Guard data reads right past BOOK_DATA+2048 (distinguishing data reads from code fetches at 0x3100)
        oob_reads = []
        cpu.mark_addrs(BOOK_DATA + pb.BOOK_SIZE, 256, cpu.READ_MARK)
        def on_read(addr):
            if not (cpu.pc - 4 <= addr <= cpu.pc + 4):
                oob_reads.append((cpu.pc, addr))
            return mem[addr]
        cpu.set_read_callback(on_read)

        # (b1) Skip-loop overrun at end of book: clear bit 7 on every byte in bucket 127, query unknown fake_last_bkt
        bad_flag = bytearray(image)
        for i in range(off, off + blen):
            bad_flag[i] &= 0x7F
        cpu.set_memory_block(BOOK_DATA, fix_checksum(bad_flag))
        run_z80_call(cpu, BOOK_CODE)
        mem[SNAP_ADDR : SNAP_ADDR + 67] = fake_last_bkt + b"\xff"
        hit, _ = run_z80_call(cpu, BOOK_CODE + 3, SNAP_ADDR)
        assert not hit and not oob_reads, f"Bucket 127 skip overrun: hit={hit} oob={oob_reads}"

        # (b2) Match-loop overrun at end of book: keep matching tag in bucket 127, zero cum_weight + last_flag
        _, match_tag = pb.snap66_hash(last_bkt_row[1])
        match_tag_bytes = bytes((match_tag & 0xFF, (match_tag >> 8) & 0xFF, (match_tag >> 16) & 0xFF))
        bad_match = bytearray(image)
        tag_pos = bytes(bad_match[off : off + blen]).find(match_tag_bytes)
        assert tag_pos >= 0
        for i in range(off + tag_pos + 3, off + blen):
            bad_match[i] &= 0x0F
        cpu.set_memory_block(BOOK_DATA, fix_checksum(bad_match))
        run_z80_call(cpu, BOOK_CODE)
        mem[0x5C78] = 7
        cpu.r = 0
        mem[SNAP_ADDR : SNAP_ADDR + 67] = last_bkt_row[1] + b"\xff"
        hit, _ = run_z80_call(cpu, BOOK_CODE + 3, SNAP_ADDR)
        assert not hit and not oob_reads, f"Bucket 127 match overrun: hit={hit} oob={oob_reads}"

        # (c) Truncated bucket 127 length = 2 (mid-tag) and = 4 (mid-move) preserving 0xB00C
        for trunc_len in (2, 4):
            bad_trunc = bytearray(image)
            bad_trunc[2 + last_bkt] = trunc_len
            cpu.set_memory_block(BOOK_DATA, fix_checksum(bad_trunc))
            run_z80_call(cpu, BOOK_CODE)
            for probe_snap in (last_bkt_row[1], fake_last_bkt):
                mem[SNAP_ADDR : SNAP_ADDR + 67] = probe_snap + b"\xff"
                hit, _ = run_z80_call(cpu, BOOK_CODE + 3, SNAP_ADDR)
                assert not hit and not oob_reads, f"Truncated bucket 127 (len={trunc_len}): hit={hit} oob={oob_reads}"
        cpu.unmark_addrs(BOOK_DATA + pb.BOOK_SIZE, 256, cpu.READ_MARK)
        print(f"[OK] Adversarial 0xB00C-preserving corruptions on bucket {last_bkt} (end={off + blen}) safely rejected with 0 OOB reads")

        # Restore valid image and run book_init
        cpu.set_memory_block(BOOK_DATA, image)
        _, init_ticks = run_z80_call(cpu, BOOK_CODE)
        print(f"[OK] book_init checksum + payload bounds valid ({init_ticks} T)")

        # 3. Verify LEVEL gating: 0..4 and 10..14 hit (LEVEL 5..9), 5..9 and 15..19 miss (LEVEL 0..4)
        for raw in range(20):
            mem[LEVEL_ADDR] = raw
            mem[SNAP_ADDR : SNAP_ADDR + 67] = rows[0][1] + b"\xff"
            hit, _ = run_z80_call(cpu, BOOK_CODE + 3, SNAP_ADDR)
            expected_hit = (raw % 10) < 5
            assert hit == expected_hit, f"LEVEL raw={raw}: hit={hit}, expected={expected_hit}"
        print("[OK] LEVEL 5..9 (and +THINK) hit; LEVEL 0..4 (and +THINK) skip book")

        # 4. Verify EVERY SINGLE position x all 8 FRAMES values (0..7) + bit-exact cx_ring Zobrist!
        mem[LEVEL_ADDR] = 0
        max_ticks = 0
        total_runs = 0
        for fen, snap66, moves in rows:
            ep_str = fen.split()[3]
            ep_byte = 0xFF if ep_str == "-" else pb.uci_to_sq(ep_str)
            snap67 = snap66 + bytes((ep_byte,))
            root_zk = cx5_s_zk24(zt, snap67)
            expected_counts = {
                chr(ord("a") + (f & 7)) + chr(ord("8") - (f >> 3)) + chr(ord("a") + (t & 7)) + chr(ord("8") - (t >> 3)): w
                for f, t, w in moves
            }
            observed = {}
            for fr in range(8):
                mem[0x5C78] = fr
                cpu.r = 0
                mem[SNAP_ADDR : SNAP_ADDR + 67] = snap67
                hit, t = run_z80_call(cpu, BOOK_CODE + 3, SNAP_ADDR)
                assert hit, f"Z80 miss for {fen} fr={fr}"
                out = bytes(mem[SNAP_ADDR : SNAP_ADDR + 14])
                assert out[4:8] == b"\x00\x00\x00\x00", f"Bad tail/score {out!r} for {fen}"
                mv = out[:4].decode("ascii")
                exp_reply_zk = cx5_s_zk24(zt, apply_snap_move(snap67, mv))
                assert out[8:11] == exp_reply_zk, f"reply_zk mismatch for {fen} {mv}: {out[8:11].hex()} vs {exp_reply_zk.hex()}"
                assert out[11:14] == root_zk, f"root_zk mismatch for {fen}: {out[11:14].hex()} vs {root_zk.hex()}"
                observed[mv] = observed.get(mv, 0) + 1
                max_ticks = max(max_ticks, t)
                total_runs += 1
            assert observed == expected_counts, f"Weight mismatch for {fen}: Z80={observed} vs {expected_counts}"
        print(f"[OK] All {len(rows)} positions x 8 draws ({total_runs} Z80 runs) exact moves + bit-exact cx_ring S_ZK; max {max_ticks} T ({max_ticks / 3500:.1f} ms @ 3.5 MHz)")

        # 5. Cross-check cx5_s_zk24 against REAL CX5 engine's cx_ring on start position (proves Python oracle == CX5!)
        import chess_z80
        sym = build_cx5.map_symbols(cx_map_bytes)
        with tempfile.NamedTemporaryFile(suffix=".bin", delete=False) as tf:
            tf.write(cx_img)
            cx_path = Path(tf.name)
        try:
            eng = chess_z80.Z80Engine(cx_path)
            ring_seen = {}
            def capture_ring(m):
                off = sym["cx_ring"]
                ring_seen["val"] = bytes(m.memory[off : off + 6])
            mv_cx, _ = eng.execute(rows[0][1] + b"\xff", depth=1, observers={sym["cpu_return"]: capture_ring})
            exp_root = cx5_s_zk24(zt, rows[0][1] + b"\xff")
            exp_rep = cx5_s_zk24(zt, apply_snap_move(rows[0][1] + b"\xff", mv_cx))
            assert ring_seen["val"] == exp_rep + exp_root, (ring_seen["val"].hex(), (exp_rep + exp_root).hex())
            print(f"[OK] Verified cx5_s_zk24 matches real CX5 cx_ring bit-for-bit ({mv_cx}: {ring_seen['val'].hex()})")
        finally:
            cx_path.unlink(missing_ok=True)

        # 6. Verify misses leave snapshot untouched and return NZ
        known_snaps = {s for _, s, _ in rows}
        rng = random.Random(99)
        tested = 0
        while tested < 200:
            fake = bytearray(rows[0][1])
            fake[rng.randrange(64)] = ord(".")
            fake[rng.randrange(64)] = ord("P")
            if bytes(fake) in known_snaps:
                continue
            snap67 = bytes(fake) + b"\xff"
            mem[SNAP_ADDR : SNAP_ADDR + 67] = snap67
            hit, _ = run_z80_call(cpu, BOOK_CODE + 3, SNAP_ADDR)
            assert not hit
            assert bytes(mem[SNAP_ADDR : SNAP_ADDR + 67]) == snap67
            tested += 1
        print(f"[OK] {tested} unknown positions miss cleanly and preserve snapshot")


if __name__ == "__main__":
    main()
