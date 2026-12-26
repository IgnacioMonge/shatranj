"""Pack the 2048-byte self-contained opening book for CX1.0 (Classic, SpectraNext, Next).

Zero third-party dependencies so production Makefile/CI builds need only Python stdlib.

Binary layout (2048 bytes exact):
  Header (130 bytes):
    0..1    : uint16_t LE checksum word making sum(1024 uint16 LE words) & 0xFFFF == 0xB00C
    2..129  : uint8_t bucket_len[128] (byte length of each bucket, 0..255)
  Payload (1918 bytes, offsets 130..2047):
    Buckets 0..127 packed contiguously, zero-padded to 2048 bytes.
    Each bucket contains 0 or more variable-length position records:
      tag[0..2] : 24-bit LE tag = crc32(snap[:66]) & 0xFFFFFF
      moves[]   : 1..8 uint16_t LE words:
                  bits 0..5   = from_sq (0..63, a8 = 0)
                  bits 6..11  = to_sq   (0..63, a8 = 0)
                  bits 12..14 = cum_weight (0..7; last move always 7)
                  bit 15      = last_flag (1 on last move of position)
    Bucket index = (crc32(snap[:66]) >> 25) & 0x7F -> 31-bit effective key.
"""

import argparse
from pathlib import Path
import struct
import zlib

from write_build_config import replace_if_changed

BOOK_SIZE = 2048
BUCKETS = 128
HEADER_SIZE = 2 + BUCKETS  # 130
PAYLOAD_MAX = BOOK_SIZE - HEADER_SIZE  # 1918
MAGIC = 0xB00C


def fen_to_snap66(fen: str) -> bytes:
    """Convert FEN to the first 66 bytes of spectrum_board_snapshot_t (cells[64], side, rights)."""
    parts = fen.split()
    if len(parts) < 3:
        raise ValueError(f"Bad FEN: {fen}")
    rows = parts[0].split("/")
    if len(rows) != 8:
        raise ValueError(f"Bad board in FEN: {fen}")
    cells = []
    for row in rows:
        for ch in row:
            if "1" <= ch <= "8":
                cells.extend("." * int(ch))
            elif ch in "PNBRQKpnbrqk":
                cells.append(ch)
            else:
                raise ValueError(f"Bad piece char {ch!r} in FEN: {fen}")
    if len(cells) != 64:
        raise ValueError(f"FEN did not expand to 64 squares: {fen}")
    side = 0 if parts[1] == "w" else 1 if parts[1] == "b" else None
    if side is None:
        raise ValueError(f"Bad side in FEN: {fen}")
    rights = 0
    for i, c in enumerate("KQkq"):
        if c in parts[2]:
            rights |= 1 << i
    return "".join(cells).encode("ascii") + bytes((side, rights))


def uci_to_sq(sq: str) -> int:
    """Convert algebraic square ('a8'..'h1') to snapshot index 0..63 (a8 = 0)."""
    if len(sq) != 2 or sq[0] not in "abcdefgh" or sq[1] not in "12345678":
        raise ValueError(f"Bad square: {sq!r}")
    file_idx = ord(sq[0]) - ord("a")
    rank_idx = 8 - int(sq[1])
    return rank_idx * 8 + file_idx


def snap66_hash(snap66: bytes) -> tuple[int, int]:
    """Return (bucket 0..127, tag24 0..0xFFFFFF) from IEEE CRC-32 of snap66."""
    if len(snap66) != 66:
        raise ValueError(f"Expected 66-byte snapshot prefix, got {len(snap66)}")
    crc = zlib.crc32(snap66) & 0xFFFFFFFF
    return (crc >> 25) & 0x7F, crc & 0xFFFFFF


def read_tsv(path: Path) -> list[tuple[str, bytes, list[tuple[int, int, int]]]]:
    """Read repertoire TSV -> [(fen, snap66, [(from_sq, to_sq, weight_eighths), ...])]."""
    rows = []
    for lineno, line in enumerate(path.read_text(encoding="ascii").splitlines(), 1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        fields = line.split("\t")
        if len(fields) != 4:
            raise ValueError(f"{path.name}:{lineno}: expected 4 tab-separated fields")
        fen, _ply, _reach, moves_str = fields
        snap66 = fen_to_snap66(fen)
        side = snap66[64]
        moves = []
        total_w = 0
        for token in moves_str.split():
            uci, frac = token.split(":")
            if len(uci) != 4:
                raise ValueError(f"{path.name}:{lineno}: promotion/bad UCI {uci!r}")
            num_s, den_s = frac.split("/")
            num, den = int(num_s), int(den_s)
            if den != 8 or not (1 <= num <= 8):
                raise ValueError(f"{path.name}:{lineno}: bad weight {frac!r}")
            f_sq = uci_to_sq(uci[:2])
            t_sq = uci_to_sq(uci[2:4])
            # Sanity ownership check matching Z80 runtime guard
            fc, tc = snap66[f_sq], snap66[t_sq]
            if side == 0:
                if not (65 <= fc <= 90) or (65 <= tc <= 90):
                    raise ValueError(f"{path.name}:{lineno}: ownership mismatch {uci} in {fen}")
            else:
                if not (97 <= fc <= 122) or (97 <= tc <= 122):
                    raise ValueError(f"{path.name}:{lineno}: ownership mismatch {uci} in {fen}")
            total_w += num
            moves.append((f_sq, t_sq, num))
        if total_w != 8:
            raise ValueError(f"{path.name}:{lineno}: move weights sum to {total_w}, expected 8")
        rows.append((fen, snap66, moves))
    return rows


def pack_rows(rows: list[tuple[str, bytes, list[tuple[int, int, int]]]]) -> tuple[bytes, dict]:
    """Pack parsed rows into the exact 2048-byte Spectrum opening book image."""
    buckets: list[list[bytes]] = [[] for _ in range(BUCKETS)]
    seen = set()
    total_moves = 0
    for fen, snap66, moves in rows:
        bidx, tag = snap66_hash(snap66)
        if (bidx, tag) in seen:
            raise ValueError(f"Duplicate/colliding 31-bit key for {fen}")
        seen.add((bidx, tag))
        rec = bytearray((tag & 0xFF, (tag >> 8) & 0xFF, (tag >> 16) & 0xFF))
        cum = 0
        for i, (f_sq, t_sq, w) in enumerate(moves):
            cum += w
            cw = cum - 1
            last = 1 if i == len(moves) - 1 else 0
            if last and cw != 7:
                raise ValueError(f"Last move cumulative weight must be 7 for {fen}")
            word = f_sq | (t_sq << 6) | (cw << 12) | (last << 15)
            rec += struct.pack("<H", word)
            total_moves += 1
        buckets[bidx].append(bytes(rec))

    blobs = [b"".join(b) for b in buckets]
    lengths = [len(b) for b in blobs]
    if any(n > 255 for n in lengths):
        raise ValueError(f"Bucket exceeds 255 bytes (max {max(lengths)})")
    payload = b"".join(blobs)
    if len(payload) > PAYLOAD_MAX:
        raise ValueError(f"Payload {len(payload)} exceeds {PAYLOAD_MAX} bytes")

    image = bytearray(BOOK_SIZE)
    image[2:HEADER_SIZE] = bytes(lengths)
    image[HEADER_SIZE : HEADER_SIZE + len(payload)] = payload
    words = struct.unpack_from("<1024H", image, 0)
    chk = (MAGIC - sum(words[1:])) & 0xFFFF
    struct.pack_into("<H", image, 0, chk)
    return bytes(image), {
        "positions": len(seen),
        "moves": total_moves,
        "payload_bytes": len(payload),
        "free_bytes": PAYLOAD_MAX - len(payload),
        "max_bucket_bytes": max(lengths),
    }


def lookup_snap(image: bytes, snap66: bytes, draw: int) -> str | None:
    """Bit-exact Python mirror of asm/spectrum/computer_book.inc."""
    if len(image) != BOOK_SIZE:
        return None
    words = struct.unpack_from("<1024H", image, 0)
    if (sum(words) & 0xFFFF) != MAGIC:
        return None
    bidx, tag = snap66_hash(snap66)
    lengths = image[2:HEADER_SIZE]
    blen = lengths[bidx]
    if blen == 0:
        return None
    off = HEADER_SIZE + sum(lengths[:bidx])
    end = off + blen
    side = snap66[64]
    p = off
    while p < end:
        rtag = image[p] | (image[p + 1] << 8) | (image[p + 2] << 16)
        p += 3
        if rtag == tag:
            while p < end:
                w = struct.unpack_from("<H", image, p)[0]
                p += 2
                if ((w >> 12) & 7) >= draw:
                    f_sq = w & 63
                    t_sq = (w >> 6) & 63
                    fc, tc = snap66[f_sq], snap66[t_sq]
                    if side == 0:
                        if not (65 <= fc <= 90) or (65 <= tc <= 90):
                            return None
                    else:
                        if not (97 <= fc <= 122) or (97 <= tc <= 122):
                            return None
                    return (
                        chr(ord("a") + (f_sq & 7))
                        + chr(ord("8") - (f_sq >> 3))
                        + chr(ord("a") + (t_sq & 7))
                        + chr(ord("8") - (t_sq >> 3))
                    )
                if w & 0x8000:
                    return None
        else:
            while p < end:
                hi = image[p + 1]
                p += 2
                if hi & 0x80:
                    break
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="Input repertoire TSV (tools/opening_book.tsv)")
    parser.add_argument("output", type=Path, help="Output 2048-byte binary image")
    args = parser.parse_args()
    rows = read_tsv(args.source)
    image, stats = pack_rows(rows)
    # Self-verify every position for all 8 draw slots
    for fen, snap66, moves in rows:
        expected = {
            chr(ord("a") + (f & 7)) + chr(ord("8") - (f >> 3)) + chr(ord("a") + (t & 7)) + chr(ord("8") - (t >> 3))
            for f, t, _ in moves
        }
        seen = set()
        for draw in range(8):
            mv = lookup_snap(image, snap66, draw)
            if mv not in expected:
                raise RuntimeError(f"Self-check failed for {fen} draw={draw}: got {mv}")
            seen.add(mv)
        if seen != expected:
            raise RuntimeError(f"Unreachable move for {fen}: {expected - seen}")
    replace_if_changed(args.output, image)
    print(
        f"Opening book: {stats['positions']} positions, {stats['moves']} moves, "
        f"{stats['payload_bytes']}/{PAYLOAD_MAX} payload B (max bucket {stats['max_bucket_bytes']} B) -> {args.output}"
    )


if __name__ == "__main__":
    main()
