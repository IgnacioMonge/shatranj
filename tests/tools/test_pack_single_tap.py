#!/usr/bin/env python3
"""Single Classic TAP: fixed payload offsets, valid blocks and overflow errors."""

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))

from check_tap_image import TapImageError, parse_blocks, tap_block  # noqa: E402
from pack_single_tap import (  # noqa: E402
    DAT_BASE,
    NET_BASE,
    NET_COUNT,
    NET_SIZE,
    NET_STRIDE,
    OVL_BASE,
    OVL_MAX_SIZE,
    pack,
)


def fails(*args: bytes) -> bool:
    try:
        pack(*args)
    except TapImageError:
        return True
    return False


program = tap_block(0xFF, b"p" * 25000)
dat = b"d" * 33422
ovl = b"o" * 45873
net = b"".join(bytes([0x10 + i]) * NET_SIZE for i in range(NET_COUNT))
tap = pack(program, dat, ovl, net)
assert tap.startswith(program)
assert tap[DAT_BASE : DAT_BASE + len(dat)] == dat
assert tap[OVL_BASE : OVL_BASE + len(ovl)] == ovl
for i in range(NET_COUNT):
    at = NET_BASE + i * NET_STRIDE
    assert tap[at : at + NET_SIZE] == net[i * NET_SIZE : (i + 1) * NET_SIZE]
# Program (1) + pad/DAT (2) + pad/OVL (2) + pad (1) + 6 net blocks = 12 blocks.
assert len(parse_blocks(tap)) == 6 + NET_COUNT
assert pack(program, dat, ovl) == tap[: OVL_BASE + len(ovl) + 1]
# Verify Block 3 auto-updater DAT headroom (42,752 B) fits before OVL_BASE.
tap_big_dat = pack(program, b"u" * 42752, ovl, net)
assert tap_big_dat[DAT_BASE : DAT_BASE + 42752] == b"u" * 42752
assert tap_big_dat[OVL_BASE : OVL_BASE + len(ovl)] == ovl

assert fails(tap_block(0xFF, bytes(DAT_BASE)), dat, ovl)
assert fails(program, bytes(OVL_BASE - DAT_BASE), ovl)
assert fails(program, dat, bytes(OVL_MAX_SIZE + 1))
assert fails(program, dat, ovl, net[:-1])
assert fails(program, dat, ovl, net + b"\0")

for name in ("asm/esxdos/overlay_loader.asm", "asm/spectrum/classic_boot.asm"):
    text = (ROOT / name).read_text(encoding="utf-8")
    assert int(re.search(r"^classic_dat_base EQU (\w+)", text, re.M)[1], 0) == DAT_BASE, name
    seg = int(re.search(r"^classic_ovl_segment EQU (\w+)", text, re.M)[1], 0)
    off = int(re.search(r"^classic_ovl_offset EQU (\w+)", text, re.M)[1], 0)
    assert (seg << 16) + off == OVL_BASE, name
about = (ROOT / "asm/overlay/about/entry_about.asm").read_text(encoding="utf-8")
assert int(re.search(r"ld de, (0x\w+) \+ about_payload_offset", about)[1], 0) == DAT_BASE
think = (ROOT / "asm/spectrum/think_classic_page.asm").read_text(encoding="utf-8")
assert int(re.search(r"^classic_net_segment EQU (\w+)", think, re.M)[1], 0) << 16 == NET_BASE

print("[OK] Single Classic TAP offsets and limits")
