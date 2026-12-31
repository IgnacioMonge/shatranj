#!/usr/bin/env python3
"""Append the Classic DAT, OVL and six 32 KiB neural nets to one self-reading TAP.

The game opens its own SHATRANJ.TAP and seeks to these fixed offsets. They must
match classic_dat_base, classic_ovl_segment and classic_ovl_offset in
asm/esxdos/overlay_loader.asm and asm/spectrum/classic_boot.asm, the DAT base
in asm/overlay/about/entry_about.asm, and classic_net_segment in
asm/spectrum/think_classic_page.asm.
"""

import argparse
import sys
from pathlib import Path

from check_tap_image import TapImageError, parse_blocks, tap_block

DAT_BASE = 0x7000
OVL_BASE = 0x12000
NET_BASE = 0x20000
NET_SIZE = 32768
NET_COUNT = 6
NET_STRIDE = NET_SIZE + 4  # 32 KiB payload + 2 B len + 1 B flag + 1 B checksum
OVL_MAX_SIZE = min(0xE000, NET_BASE - OVL_BASE - 7)


def _pad_to(tap: bytes, base: int, name: str) -> bytes:
    header_at = base - 3
    need = header_at - len(tap)
    if need == 0:
        return tap
    if need < 4:
        raise TapImageError(
            f"data before the {name} ends {4 - need} bytes too late for 0x{base:X}"
        )
    while need > 0xFFFD + 4:
        tap += tap_block(0xFF, bytes(0x8000))
        need -= 0x8004
    tap += tap_block(0xFF, bytes(need - 4))
    assert len(tap) == header_at
    return tap


def pack(program: bytes, dat: bytes, ovl: bytes, net: bytes = b"") -> bytes:
    parse_blocks(program)
    tap = program
    for name, base, payload, limit in (
        ("DAT", DAT_BASE, dat, 0xFFFD),
        ("OVL", OVL_BASE, ovl, OVL_MAX_SIZE),
    ):
        if not payload:
            continue
        if len(payload) > limit:
            raise TapImageError(
                f"{name} exceeds single-TAP limit ({len(payload)} > {limit} bytes)"
            )
        tap = _pad_to(tap, base, name) + tap_block(0xFF, payload)
        assert tap[base : base + len(payload)] == payload
    if net:
        expected = NET_COUNT * NET_SIZE
        if len(net) != expected:
            raise TapImageError(
                f"net image must be {expected} bytes ({NET_COUNT} x {NET_SIZE}), got {len(net)}"
            )
        tap = _pad_to(tap, NET_BASE, "net")
        for index in range(NET_COUNT):
            chunk = net[index * NET_SIZE : (index + 1) * NET_SIZE]
            tap += tap_block(0xFF, chunk)
            at = NET_BASE + index * NET_STRIDE
            assert tap[at : at + NET_SIZE] == chunk
    parse_blocks(tap)
    return tap


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--release", type=Path, default=Path("release"))
    parser.add_argument("--tap", type=Path, help="program TAP (defaults to --release/SHATRANJ.tap)")
    parser.add_argument("--dat", type=Path, help="Classic DAT (defaults to --release/SHATRANJ.DAT)")
    parser.add_argument("--ovl", type=Path, help="Classic OVL (defaults to --release/SHATRANJ.OVL)")
    parser.add_argument("--net", type=Path, help="optional 196,608-byte Classic net image for 0x20000")
    parser.add_argument("--out", type=Path, default=Path("build/single-tap/SHATRANJ.TAP"))
    args = parser.parse_args()
    tap_path = args.tap or (args.release / "SHATRANJ.tap")
    dat_path = args.dat or (args.release / "SHATRANJ.DAT")
    ovl_path = args.ovl or (args.release / "SHATRANJ.OVL")
    try:
        tap = pack(
            tap_path.read_bytes(),
            dat_path.read_bytes(),
            ovl_path.read_bytes(),
            args.net.read_bytes() if args.net else b"",
        )
    except (OSError, TapImageError) as exc:
        print(f"[FAIL] {exc}", file=sys.stderr)
        return 1
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_bytes(tap)
    print(f"[OK] {args.out}: {len(tap)} bytes")
    return 0


if __name__ == "__main__":
    sys.exit(main())
