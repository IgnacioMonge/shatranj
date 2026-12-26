#!/usr/bin/env python3
"""Build optional Next 640x256 board assets offline; never alter source assets."""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import tempfile
from pathlib import Path
import struct

from PIL import Image

from next_3d_art import LEVELS, PALETTE16, Screen
from next_3d_piece_sets import draw_piece
from next_bundle_codec import CodecError, decompress_classic_zx0

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "assets/next/board3d"
PAGE_BYTES = 8192
BUDGET_BYTES = 4 * 16384
DICT_BYTES = 1632
DICT_SHA256 = "56cdb187bc232370e1939e982dd21d474390b3cb481ee5e0b91b59e5d50b8b56"
FRAME_END = 19
PIECES = "PRNBQK"
PIECE_SETS = ("cali", "mpchess", "totoy")
FRAME_KEYS = tuple(
    (rank, white, kind)
    for rank in range(8)
    for white in (False, True)
    for kind in PIECES
)
# Reuse adjacent projection scales only in ranks 4 and 5 of the new sets.
SHARED_RANKS = {3: 2, 4: 5}
PALETTE_INDEX = {rgb: i for i, rgb in enumerate(PALETTE16)}
BACKGROUND = dict(x=64, y=64, width=288, height=144, columns=144, data_bytes=20736)


def indexed(image):
    result = Image.new("P", image.size)
    result.putpalette([c for rgb in PALETTE16 for c in rgb] + [0] * 720)
    result.putdata([PALETTE_INDEX[rgb] for rgb in image.convert("RGB").getdata()])
    return result


def palette_bytes():
    result = bytearray()
    for rgb in PALETTE16:
        r, g, b = (LEVELS.index(c) for c in rgb)
        result.extend(((r << 5) | (g << 2) | (b >> 1), b & 1))
    return bytes(result)


def board_image():
    screen = Screen(640)
    screen.board()
    return indexed(screen.image)


def background_bytes(image):
    # Layer 2 640 mode stores one left/right pixel pair down each column.
    return bytes(
        (image.getpixel((x, y)) << 4) | image.getpixel((x + 1, y))
        for x in range(64, 352, 2)
        for y in range(64, 208)
    )


def coordinate_pixels(flipped):
    name = "flipped" if flipped else "normal"
    with Image.open(SOURCE / f"coordinates_{name}.png") as mask:
        if mask.size != (640, 256) or mask.mode != "1":
            raise ValueError(f"invalid coordinate source: {name}")
        return [(x, y) for x in range(640) for y in range(256) if mask.getpixel((x, y))]


def coordinate_glyph(x, y, geometry):
    if y >= 195:
        return min(
            range(8),
            key=lambda col: abs(x - geometry.point(*geometry.project(col + 0.5, 8))[0]),
        )
    return 8 + min(
        range(8),
        key=lambda row: abs(y - geometry.point(*geometry.project(-0.35, row + 0.5))[1]),
    )


def coordinate_bytes(pixels):
    geometry = Screen()
    return struct.pack("<H", len(pixels)) + b"".join(
        struct.pack("<HB", x | (coordinate_glyph(x, y, geometry) << 10), y)
        for x, y in pixels
    )


def frame_image(rank, kind, white, piece_set="cali"):
    screen = Screen(640)
    screen.shadow(4, rank + 0.5, kind)
    if piece_set == "cali":
        screen.piece(4, rank + 0.5, kind, white)
    else:
        draw_piece(screen, 4, rank + 0.5, kind, white, piece_set)
    center_x, center_y = screen.point(*screen.project(4, rank + 0.5))
    center_pair = center_x // 2
    bounds = screen.image.getbbox()
    x0, y0, x1, y1 = bounds
    x0 -= x0 % 2
    x1 += x1 % 2
    height = (y1 - y0 + 3) // 4 * 4
    crop = screen.image.crop((x0, y0, x1, y0 + height))
    return crop, (x0 // 2 - center_pair, y0 - center_y), (center_pair, center_y)


def encode_frame(image):
    """Column-major blocks: 2-bit opacity per row, then four packed colors."""
    data = bytearray()
    pixels = image.load()
    for x in range(0, image.width, 2):
        for y in range(0, image.height, 4):
            mask = 0
            colors = []
            for row in range(4):
                color = 0
                for half in range(2):
                    rgba = pixels[x + half, y + row]
                    if rgba[3]:
                        mask |= (2 >> half) << (row * 2)
                        color |= PALETTE_INDEX[rgba[:3]] << (4 if half == 0 else 0)
                colors.append(color)
            data.extend((mask, *colors))
    return bytes(data)


def decode_frame(data, columns, height):
    image = Image.new("RGBA", (columns * 2, height))
    pixels = image.load()
    offset = 0
    for x in range(0, image.width, 2):
        for y in range(0, height, 4):
            mask, *colors = data[offset : offset + 5]
            offset += 5
            for row, color in enumerate(colors):
                for half in range(2):
                    if mask & ((2 >> half) << (row * 2)):
                        index = (color >> 4) if half == 0 else color & 15
                        pixels[x + half, y + row] = (*PALETTE16[index], 255)
    if offset != len(data):
        raise ValueError("frame length does not match descriptor")
    return image


def generate(output_dir, tramazx="tramazx"):
    executable = shutil.which(tramazx)
    if executable is None:
        raise CodecError(f"TramaZX compressor not found: {tramazx}")
    executable = Path(executable).resolve()
    dict_path = SOURCE / "max1632.dict"
    dictionary = dict_path.read_bytes()
    if len(dictionary) != DICT_BYTES or hashlib.sha256(dictionary).hexdigest() != DICT_SHA256:
        raise CodecError(f"invalid TramaZX Max dictionary: {dict_path}")
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    board = board_image()
    bg_bytes = background_bytes(board)
    coordinates = [coordinate_pixels(False), coordinate_pixels(True)]
    coords_bytes = b"".join(coordinate_bytes(p) for p in coordinates)
    prefix_bytes = len(bg_bytes) + len(coords_bytes)
    head_cap = PAGE_BYTES - (prefix_bytes % PAGE_BYTES)
    table, descriptors = bytearray(), []
    images = {}
    for piece_set in PIECE_SETS:
        aliases = {} if piece_set == "cali" else SHARED_RANKS
        for rank, white, kind in FRAME_KEYS:
            source_rank = aliases.get(rank, rank)
            key = piece_set, source_rank, white, kind
            if key not in images:
                image, (dx, dy), center = frame_image(source_rank, kind, white, piece_set)
                raw = encode_frame(image)
                if len(raw) > 1024:
                    raise ValueError("decoded piece frame exceeds 1KiB staging")
                images[key] = raw, dict(
                    columns=image.width // 2, height=image.height,
                    x_offset_pair=dx, y_offset=dy,
                    center_pair=center[0], center_y=center[1], raw_bytes=len(raw),
                )
            descriptors.append(dict(piece_set=piece_set, rank=rank, source_rank=source_rank,
                                    kind=kind, white=white, **images[key][1]))

    unique_frames = []
    with tempfile.TemporaryDirectory(prefix="next_3d_") as folder:
        work = Path(folder)
        (work / "max1632.dict").write_bytes(dictionary)
        command = [executable, "--compact", str(FRAME_END), "--short", "--dict", "max1632.dict"]
        for i, (key, (raw, _)) in enumerate(images.items()):
            name = f"{i}.bin"
            (work / name).write_bytes(raw)
            subprocess.run([*command, name], cwd=work, check=True, stdout=subprocess.DEVNULL)
            data = (work / (name + ".tzc")).read_bytes()
            restored, end = decompress_classic_zx0(
                data, prefix=dictionary, short_end=FRAME_END, max_output=len(raw)
            )
            if restored != raw or end != len(data) or len(data) > PAGE_BYTES:
                raise CodecError(f"invalid Compact frame {key}")
            unique_frames.append((key, data))
    # Group similar frames so the offset table also compresses well in the boot bundle.
    def packing_order(frame):
        piece_set, _, white, kind = frame[0]
        return white, piece_set, PIECES.index(kind)

    pages = [bytearray()]
    caps = [head_cap]
    placements = {}
    for key, data in sorted(unique_frames, key=packing_order):
        for p, buf in enumerate(pages):
            if len(buf) + len(data) <= caps[p]:
                placements[key] = (p, len(buf))
                buf.extend(data)
                break
        else:
            placements[key] = (len(pages), 0)
            pages.append(bytearray(data))
            caps.append(PAGE_BYTES)
    page_bases = [0]
    for p in range(len(pages) - 1):
        page_bases.append(page_bases[-1] + caps[p])
    frames = bytearray()
    for p, buf in enumerate(pages):
        if p < len(pages) - 1:
            frames.extend(buf.ljust(caps[p], b"\0"))
        else:
            frames.extend(buf)
    sizes = {key: len(data) for key, data in unique_frames}
    for d in descriptors:
        key = (d["piece_set"], d["source_rank"], d["white"], d["kind"])
        p, local_off = placements[key]
        offset = page_bases[p] + local_off
        d["offset"] = offset
        d["packed_bytes"] = sizes[key]
        table.extend(offset.to_bytes(3, "little"))
        table.extend(
            struct.pack(
                "<BBbb",
                d["columns"],
                d["height"],
                d["x_offset_pair"],
                d["y_offset"],
            )
        )
    resources = {
        "dictionary": dictionary,
        "palette": palette_bytes(),
        "background": bg_bytes,
        "coordinates": coords_bytes,
        "table": bytes(table),
        "frames": bytes(frames),
    }
    combined = bg_bytes + coords_bytes + bytes(frames)
    sections = {
        "background": dict(offset=0, bytes=len(bg_bytes)),
        "coordinates": dict(offset=len(bg_bytes), bytes=len(coords_bytes)),
        "frames": dict(offset=prefix_bytes, bytes=len(frames)),
    }
    total = len(combined)
    layout = dict(
        width=640,
        height=256,
        bpp=4,
        palette=PALETTE16,
        palette_encoding="RRRGGGBB,B-low-bit",
        background=BACKGROUND,
        piece_sets=PIECE_SETS,
        frame_order="set, rank, black PRNBQK, white PRNBQK",
        frame_table_entry_bytes=7,
        frame_offset_base="next_3d_frames.bin",
        frame_page_bytes=PAGE_BYTES,
        frame_codec="TramaZX Compact short",
        frame_end=FRAME_END,
        decoded_frame_limit=1024,
        coordinate_encoding="normal count u16le + (x | glyph<<10 u16le,y u8), then flipped count + pixels",
        coordinate_counts=[len(p) for p in coordinates],
        coordinate_color=14,
        resource_bytes={key: len(value) for key, value in resources.items()},
        sections=sections,
        total_bytes=total,
        budget_bytes=BUDGET_BYTES,
        frames=descriptors,
        projection=dict(
            center_x=204,
            top_y=79,
            depth_y=109,
            half_width_x=27,
            perspective=0.15,
            depth_scale=0.85,
            piece_height_y=15.6,
            piece_scale=0.96,
        ),
    )
    (output_dir / "next_3d.bin").write_bytes(combined)
    for name, data in resources.items():
        (output_dir / f"next_3d_{name}.bin").write_bytes(data)
    (output_dir / "next_3d_layout.json").write_text(json.dumps(layout, indent=2) + "\n")
    preview = board.convert("RGB")
    for rank, white in ((0, False), (1, False), (6, True), (7, True)):
        kinds = "PPPPPPPP" if rank in (1, 6) else "RNBQKBNR"
        for col, kind in enumerate(kinds):
            image, (dx, dy), _ = frame_image(rank, kind, white)
            screen = Screen(640)
            cx, cy = screen.point(*screen.project(col + 0.5, rank + 0.5))
            preview.paste(image, ((cx // 2 + dx) * 2, cy + dy), image)
    for point in coordinates[0]:
        preview.putpixel(point, PALETTE16[14])
    indexed(preview).save(output_dir / "next_3d_preview.png", bits=4)
    if total > BUDGET_BYTES:
        raise ValueError(
            f"3D resources use {total} bytes, exceed {BUDGET_BYTES}; artwork preserved"
        )
    return layout


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--tramazx", default="tramazx")
    args = parser.parse_args()
    layout = generate(args.output_dir, args.tramazx)
    print(f"Next 3D: {len(layout['frames'])} frames, "
          f"{layout['total_bytes']}/{BUDGET_BYTES} resource bytes")


if __name__ == "__main__":
    main()
