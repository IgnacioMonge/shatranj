#!/usr/bin/env python3
"""Verify that a Spectrum TAP loads all initialized data and zeroed BSS."""

from __future__ import annotations

import argparse
import re
import sys
from dataclasses import dataclass
from pathlib import Path


if __package__:
    from .next_bundle_codec import CodecError, decompress_classic_zx0
else:
    from next_bundle_codec import CodecError, decompress_classic_zx0


CLASSIC_PACKED_END = 0xF800
MAP_SYMBOL = re.compile(r"^(\w+)\s+=\s+\$([0-9A-Fa-f]+)\s+;", re.MULTILINE)


class TapImageError(ValueError):
    pass


@dataclass(frozen=True)
class TapImage:
    load_address: int
    payload: bytes
    initialized_bytes: int
    bss_bytes: int
    data_after_compiler: int


def parse_map(text: str) -> dict[str, int]:
    return {name: int(value, 16) for name, value in MAP_SYMBOL.findall(text)}


def required_symbol(symbols: dict[str, int], name: str) -> int:
    try:
        return symbols[name]
    except KeyError as exc:
        raise TapImageError(f"map symbol missing: {name}") from exc


def parse_blocks(blob: bytes) -> list[tuple[int, bytes]]:
    blocks: list[tuple[int, bytes]] = []
    offset = 0

    while offset < len(blob):
        if offset + 2 > len(blob):
            raise TapImageError("truncated TAP block length")
        size = int.from_bytes(blob[offset : offset + 2], "little")
        offset += 2
        if size < 2 or offset + size > len(blob):
            raise TapImageError("invalid TAP block size")
        block = blob[offset : offset + size]
        offset += size
        checksum = 0
        for value in block:
            checksum ^= value
        if checksum != 0:
            raise TapImageError("invalid TAP block checksum")
        blocks.append((block[0], block[1:-1]))

    return blocks


def tap_block(flag: int, payload: bytes) -> bytes:
    body = bytes((flag,)) + payload
    checksum = 0
    for value in body:
        checksum ^= value
    block = body + bytes((checksum,))
    return len(block).to_bytes(2, "little") + block


def tape_header(
    block_type: int, name: str, length: int, parameter1: int, parameter2: int,
) -> bytes:
    encoded_name = name.encode("ascii")[:10].ljust(10, b" ")
    return (
        bytes((block_type,)) + encoded_name + length.to_bytes(2, "little")
        + parameter1.to_bytes(2, "little") + parameter2.to_bytes(2, "little")
    )


def basic_loader(
    clear_address: int, load_count: int, entry_address: int, intro_address: int | None = None,
) -> bytes:
    def val(number: int) -> bytes:
        return b'\xb0"' + str(number).encode("ascii") + b'"'  # VAL "n"

    load = b'\xef""\xaf:'  # LOAD "" CODE:
    body = b""
    if intro_address is not None:
        # Black ink on black paper hides the ROM's "Bytes:" lines.
        body = b"".join(bytes((token,)) + val(0) + b":" for token in (0xE7, 0xDA, 0xD9))  # BORDER, PAPER, INK
    body += b"\xfd" + val(clear_address) + b":"  # CLEAR
    if intro_address is not None:
        # The first block draws the loading screen. PRINT AT 11,0; keeps the
        # later "Bytes:" lines on rows 12 and 14, which INTRO leaves alone.
        body += load + b"\xf9\xc0" + val(intro_address) + b":\xf5\xac" + val(11) + b"," + val(0) + b";:"
        load_count -= 1
    body += load * load_count
    body += b"\xf9\xc0" + val(entry_address) + b"\r"  # RANDOMIZE USR
    return bytes((0, 10)) + len(body).to_bytes(2, "little") + body


def code_pair(name: str, payload: bytes, load_address: int) -> bytes:
    header = tape_header(3, name, len(payload), load_address, 0)
    return tap_block(0, header) + tap_block(0xFF, payload)


def validate_classic_boot_tap(
    tap: bytes, boot_code: bytes, boot_org: int, resident_org: int,
    clear_address: int, entry_address: int, packed_org: int | None = None,
    intro_code: bytes = b"",
) -> None:
    blocks = parse_blocks(tap)
    origins = (boot_org, resident_org)
    if packed_org is not None:
        origins = (CLASSIC_PACKED_END, boot_org, packed_org)
    if len(blocks) != 2 + 2 * len(origins):
        raise TapImageError(
            f"Classic boot TAP must contain BASIC and {len(origins)} CODE pairs, found "
            f"{len(blocks)} blocks"
        )
    basic_header, basic_data = blocks[0], blocks[1]
    if basic_header[0] != 0 or len(basic_header[1]) != 17 \
            or basic_header[1][0] != 0 or basic_data[0] != 0xFF:
        raise TapImageError("Classic boot TAP does not start with BASIC")
    expected_loader = basic_loader(
        clear_address, len(origins), entry_address,
        None if packed_org is None else CLASSIC_PACKED_END,
    )
    if basic_data[1] != expected_loader:
        raise TapImageError("Classic boot BASIC loader bytes differ")
    header = basic_header[1]
    if int.from_bytes(header[11:13], "little") != len(expected_loader) \
            or int.from_bytes(header[13:15], "little") != 10 \
            or int.from_bytes(header[15:17], "little") != len(expected_loader):
        raise TapImageError("Classic boot BASIC header differs")

    for pair, expected_org in enumerate(origins, 1):
        index = 2 * pair
        header_flag, code_header = blocks[index]
        data_flag, payload = blocks[index + 1]
        if header_flag != 0 or len(code_header) != 17 or code_header[0] != 3 \
                or data_flag != 0xFF:
            raise TapImageError("Classic boot TAP has an invalid CODE pair")
        declared = int.from_bytes(code_header[11:13], "little")
        load_address = int.from_bytes(code_header[13:15], "little")
        if load_address != expected_org or declared != len(payload):
            raise TapImageError("Classic boot TAP CODE order or length differs")
    if blocks[3 if packed_org is None else 5][1] != boot_code:
        raise TapImageError("Classic boot capsule payload differs")
    if clear_address != boot_org - 1:
        raise TapImageError("Classic boot CLEAR must end immediately below capsule")
    if packed_org is None:
        if intro_code or entry_address != resident_org:
            raise TapImageError("Classic boot must enter the resident CRT")
    else:
        if not intro_code or blocks[3][1] != intro_code:
            raise TapImageError("Classic INTRO payload differs")
        if not boot_org <= entry_address < boot_org + len(boot_code):
            raise TapImageError("Classic unpacker entry outside boot capsule")
        if (
            packed_org <= resident_org
            or packed_org + len(blocks[7][1]) != CLASSIC_PACKED_END
        ):
            raise TapImageError("Classic packed CODE span differs")
    if boot_org + len(boot_code) > resident_org:
        raise TapImageError("Classic boot capsule reaches resident ORG")


def find_code_block(blob: bytes, org: int) -> tuple[int, bytes]:
    blocks = parse_blocks(blob)
    matches: list[tuple[int, bytes]] = []

    for index, (flag, header) in enumerate(blocks):
        if flag != 0 or len(header) != 17 or header[0] != 3:
            continue
        load_address = int.from_bytes(header[13:15], "little")
        if load_address != org:
            continue
        if index + 1 >= len(blocks):
            raise TapImageError("code header has no data block")
        data_flag, payload = blocks[index + 1]
        if data_flag != 0xFF:
            raise TapImageError("code header is not followed by a data block")
        declared = int.from_bytes(header[11:13], "little")
        if declared != len(payload):
            raise TapImageError(
                f"code header length {declared} != data block length {len(payload)}"
            )
        matches.append((declared, payload))

    if len(matches) != 1:
        raise TapImageError(
            f"expected one CODE block at 0x{org:04X}, found {len(matches)}"
        )
    return matches[0]


def validate_image(
    symbols: dict[str, int], code: bytes, tap: bytes, org: int,
    load_org: int | None = None, low_code: bytes = b"",
    boot_code: bytes = b"", boot_org: int | None = None,
    clear_address: int | None = None, entry_address: int | None = None,
    zx0_map: dict[str, int] | None = None,
    intro_code: bytes = b"",
) -> TapImage:
    data_compiler_tail = required_symbol(symbols, "__data_compiler_tail")
    data_end = required_symbol(symbols, "__DATA_END_tail")
    bss_head = required_symbol(symbols, "__BSS_head")
    ram_end = max(
        required_symbol(symbols, "__BSS_END_tail"),
        symbols.get("__bss_lib_tail", 0),
        symbols.get("__bss_compiler_tail", 0),
        symbols.get("__bss_user_tail", 0),
    )

    if not org <= data_compiler_tail <= data_end <= bss_head <= ram_end:
        raise TapImageError("invalid DATA/BSS ordering in linker map")

    resident_size = ram_end - org
    if len(code) != resident_size:
        raise TapImageError(
            f"CODE.bin length {len(code)} != RAM_END - ORG ({resident_size})"
        )

    if load_org is None:
        load_org = org
    if load_org > org:
        raise TapImageError("TAP load origin is above resident ORG")
    prefix_size = org - load_org
    if len(low_code) > prefix_size:
        raise TapImageError("low CODE section reaches resident ORG")
    expected_payload = low_code + bytes(prefix_size - len(low_code)) + code

    packed_org = None
    if zx0_map is None:
        declared, payload = find_code_block(tap, load_org)
    else:
        if not boot_code or low_code or load_org != org or entry_address is not None:
            raise TapImageError("ZX0 requires a Classic boot capsule and its linked entry")
        entry_address = required_symbol(zx0_map, "classic_unpack")
        packed_org = required_symbol(zx0_map, "cbz_source")
        intro_end = CLASSIC_PACKED_END + len(intro_code)
        if (
            required_symbol(zx0_map, "loading_start") != CLASSIC_PACKED_END
            or required_symbol(zx0_map, "loading_end") != intro_end
            or intro_end > required_symbol(symbols, "REGISTER_SP")
        ):
            raise TapImageError("Classic INTRO span differs from pre-CRT stack space")
        if required_symbol(zx0_map, "cbz_input_end") != CLASSIC_PACKED_END or \
                required_symbol(zx0_map, "cbz_size") != len(code):
            raise TapImageError("Classic decoder limits differ from linked image")
        packed_size, stream = find_code_block(tap, packed_org)
        try:
            payload, consumed = decompress_classic_zx0(stream, max_output=len(code))
        except CodecError as exc:
            raise TapImageError(str(exc)) from exc
        if consumed != packed_size:
            raise TapImageError("trailing bytes in Classic ZX0 stream")
        declared = len(payload)
    if declared != len(expected_payload):
        raise TapImageError(
            f"TAP CODE length {declared} != expected {len(expected_payload)}"
        )
    if payload != expected_payload:
        raise TapImageError("TAP CODE payload differs from linked sections")

    bss_offset = bss_head - load_org
    if any(payload[bss_offset:]):
        raise TapImageError("TAP BSS contains non-zero bytes")

    if boot_code:
        if boot_org is None or clear_address is None or entry_address is None:
            raise TapImageError("Classic boot validation arguments are incomplete")
        validate_classic_boot_tap(
            tap, boot_code, boot_org, org, clear_address, entry_address, packed_org,
            intro_code,
        )

    return TapImage(
        load_address=load_org,
        payload=payload,
        initialized_bytes=bss_offset,
        bss_bytes=ram_end - bss_head,
        data_after_compiler=data_end - data_compiler_tail,
    )


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--map", type=Path, required=True)
    parser.add_argument("--code-bin", type=Path, required=True)
    parser.add_argument("--tap", type=Path, required=True)
    parser.add_argument("--org", type=lambda value: int(value, 0), required=True)
    parser.add_argument("--load-org", type=lambda value: int(value, 0))
    parser.add_argument("--low-code-bin", type=Path)
    parser.add_argument("--boot-bin", type=Path)
    parser.add_argument("--intro-bin", type=Path)
    parser.add_argument("--boot-zx0-map", type=Path)
    parser.add_argument("--boot-org", type=lambda value: int(value, 0))
    parser.add_argument("--clearaddr", type=lambda value: int(value, 0))
    parser.add_argument("--usraddr", type=lambda value: int(value, 0))
    args = parser.parse_args(argv)

    try:
        image = validate_image(
            parse_map(args.map.read_text(encoding="utf-8", errors="replace")),
            args.code_bin.read_bytes(),
            args.tap.read_bytes(),
            args.org,
            args.load_org,
            args.low_code_bin.read_bytes() if args.low_code_bin else b"",
            args.boot_bin.read_bytes() if args.boot_bin else b"",
            args.boot_org,
            args.clearaddr,
            args.usraddr,
            parse_map(args.boot_zx0_map.read_text()) if args.boot_zx0_map else None,
            args.intro_bin.read_bytes() if args.intro_bin else b"",
        )
    except (OSError, TapImageError) as exc:
        print(f"[ERR] TAP image contract: {exc}", file=sys.stderr)
        return 1

    end = image.load_address + len(image.payload)
    print(
        f"[OK] TAP image: 0x{image.load_address:04X}..0x{end - 1:04X}, "
        f"{len(image.payload)} bytes; initialized {image.initialized_bytes}, "
        f"BSS {image.bss_bytes} zero bytes, "
        f"post-compiler DATA {image.data_after_compiler}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
