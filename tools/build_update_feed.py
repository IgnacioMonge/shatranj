#!/usr/bin/env python3
"""Build and validate plain-HTTP update manifests and versioned binaries for Classic and Next."""

from __future__ import annotations

import argparse
import hashlib
import os
import re
import shutil
import tempfile
from pathlib import Path

if __package__:
    from .check_tap_image import TapImageError, parse_blocks
else:
    from check_tap_image import TapImageError, parse_blocks

CLASSIC_FILES = ("SHATRANJ.tap",)
NEXT_FILE = "SHATRANJ.nex"
CLASSIC_MAX_SIZE = 524288
NEXT_MIN_SIZE = 512
NEXT_MAX_SIZE = 1048576
MANIFEST_MAX_SIZE = 512
MANIFEST_MAX_LINE = 96
VERSION_MAX_LEN = 15
HOST_MAX_LEN = 32
PATH_MAX_LEN = 64
CLASSIC_DAT_BASE = 0x7000
CLASSIC_UPD_DAT_OFFSET = 0x8300
CLASSIC_UPD_SLOT_SIZE = 9472
CLASSIC_DAT_MIN_SIZE = 0xAA00  # includes 512 B net_cfg_classic_page at 0xA800..0xAA00
CLASSIC_OVL_BASE = 0x12000
CLASSIC_NET_BASE = 0x20000
CLASSIC_NET_SIZE = 32768
CLASSIC_NET_COUNT = 6
CLASSIC_NET_STRIDE = CLASSIC_NET_SIZE + 4
NEX_HEADER_SIZE = 512
NEX_BANK_SIZE = 16384
NEX_OVERLAY_EXEC_SIZE = 0x1000
NEX_BANK_ORDER = (5, 2, 0, 1, 3, 4, *range(6, 112))
NEX_UPDATE_FETCH_BANK = 39
NEX_UPDATE_VERIFY_BANK = 40
VERSION_RE = re.compile(r"^(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)(?:\.(?:0|[1-9][0-9]*))?$")
HEX64_RE = re.compile(r"^[0-9a-f]{64}$")


def validate_version(version: str) -> str:
    """Validate release version matching src/common/update/update_manifest.c."""
    text = version.strip()
    if not text or len(text) > VERSION_MAX_LEN or not VERSION_RE.fullmatch(text):
        raise ValueError(
            f"invalid release version '{version}' "
            f"(expected 1..{VERSION_MAX_LEN} chars X.Y or X.Y.Z, no -dev)"
        )
    for part in text.split("."):
        if int(part) > 65535:
            raise ValueError(f"invalid release version '{version}': component {part} > 65535")
    return text


def validate_host(host: str) -> str:
    text = host.strip()
    if not text or len(text) > HOST_MAX_LEN:
        raise ValueError(f"invalid update host '{host}' (must be 1..{HOST_MAX_LEN} ASCII chars)")
    if any(ord(ch) <= 0x20 or ord(ch) >= 0x7F or ch in "/:@" for ch in text):
        raise ValueError(f"invalid update host '{host}' (host only, no scheme/port/path/spaces)")
    return text


def validate_url_path(path: str) -> str:
    text = path.strip()
    if not text or len(text) > PATH_MAX_LEN or not text.startswith("/"):
        raise ValueError(f"invalid update path '{path}' (expected /... up to {PATH_MAX_LEN} chars)")
    if len(text) > 1 and text.endswith("/"):
        raise ValueError(f"invalid update path '{path}' (must not end with '/')")
    if any(ord(ch) <= 0x20 or ord(ch) >= 0x7F for ch in text):
        raise ValueError(f"invalid update path '{path}' (printable ASCII without spaces only)")
    return text


def atomic_write_bytes(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
        os.replace(tmp_name, path)
    except BaseException:
        Path(tmp_name).unlink(missing_ok=True)
        raise


def atomic_copy_file(src: Path, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{dst.name}.", dir=dst.parent)
    try:
        os.close(fd)
        shutil.copyfile(src, tmp_name)
        os.replace(tmp_name, dst)
    except BaseException:
        Path(tmp_name).unlink(missing_ok=True)
        raise


def sha256_file(path: Path) -> tuple[int, str]:
    data = path.read_bytes()
    return len(data), hashlib.sha256(data).hexdigest()


def parse_manifest(data: bytes, target: str) -> tuple[str, list[tuple[str, int, str]]]:
    """Validate and parse a Classic or Next manifest per docs/update-contract.md."""
    if target not in ("classic", "next"):
        raise ValueError(f"unknown manifest target '{target}'")
    if not data or len(data) > MANIFEST_MAX_SIZE:
        raise ValueError(f"manifest size {len(data)} outside 1..{MANIFEST_MAX_SIZE}")
    if b"\x00" in data:
        raise ValueError("manifest contains NUL byte")
    # Reject lone CR while accepting LF or CRLF.
    if b"\r" in data.replace(b"\r\n", b"\n"):
        raise ValueError("manifest contains lone CR")
    try:
        text = data.replace(b"\r\n", b"\n").decode("ascii")
    except UnicodeDecodeError as exc:
        raise ValueError(f"manifest is not valid ASCII: {exc}") from exc
    if not text.endswith("\n"):
        raise ValueError("manifest must end with newline")
    lines = text[:-1].split("\n")
    if len(lines) != 3:
        raise ValueError(f"manifest must have exactly 3 lines, got {len(lines)}")
    for line in lines:
        if not line or len(line) > MANIFEST_MAX_LINE:
            raise ValueError(f"invalid manifest line length ({len(line)} B): {line!r}")
    if lines[0] != "SHATRANJ-UPD 1":
        raise ValueError(f"unexpected manifest header: {lines[0]!r}")
    if not lines[1].startswith("V "):
        raise ValueError(f"missing version line: {lines[1]!r}")
    version = validate_version(lines[1][2:])
    if lines[1] != f"V {version}":
        raise ValueError(f"extra whitespace in version line: {lines[1]!r}")
    parts = lines[2].split(" ")
    if len(parts) != 4 or parts[0] != "F":
        raise ValueError(f"invalid file record: {lines[2]!r}")
    _, name, size_text, digest = parts
    expected_name, min_size, max_size = (
        ("SHATRANJ.tap", 1, CLASSIC_MAX_SIZE)
        if target == "classic"
        else ("SHATRANJ.nex", NEXT_MIN_SIZE, NEXT_MAX_SIZE)
    )
    if name != expected_name:
        raise ValueError(f"expected filename {expected_name!r}, got {name!r}")
    if not re.fullmatch(r"[1-9][0-9]*", size_text):
        raise ValueError(f"invalid file size token: {size_text!r}")
    size = int(size_text)
    if not min_size <= size <= max_size:
        raise ValueError(f"manifest file size {size} outside {min_size}..{max_size}")
    if not HEX64_RE.fullmatch(digest):
        raise ValueError(f"invalid sha256 digest: {digest!r}")
    return version, [(name, size, digest)]


def _extract_classic_updater(tap_bytes: bytes) -> bytes:
    try:
        blocks = parse_blocks(tap_bytes)
    except TapImageError as exc:
        raise ValueError(f"Classic TAP is invalid: {exc}") from exc
    slot = None
    has_ovl = False
    net_blocks: set[int] = set()
    offset = 3  # Two length bytes and a flag precede each payload.
    for flag, payload in blocks:
        if offset == CLASSIC_DAT_BASE:
            end = CLASSIC_UPD_DAT_OFFSET + CLASSIC_UPD_SLOT_SIZE
            if flag != 0xFF or len(payload) < CLASSIC_DAT_MIN_SIZE:
                raise ValueError(
                    "Classic TAP DAT block at 0x7000 is invalid or missing net_cfg_classic_page"
                )
            slot = payload[CLASSIC_UPD_DAT_OFFSET:end]
        elif offset == CLASSIC_OVL_BASE and flag == 0xFF and payload:
            has_ovl = True
        elif (
            offset >= CLASSIC_NET_BASE
            and (offset - CLASSIC_NET_BASE) % CLASSIC_NET_STRIDE == 0
        ):
            idx = (offset - CLASSIC_NET_BASE) // CLASSIC_NET_STRIDE
            if 0 <= idx < CLASSIC_NET_COUNT and flag == 0xFF and len(payload) == CLASSIC_NET_SIZE:
                net_blocks.add(idx)
        offset += len(payload) + 4
    if slot is None:
        raise ValueError("Classic TAP does not contain a valid DAT updater block at 0x7000")
    if not has_ovl:
        raise ValueError("Classic TAP does not contain a complete OVL data block at 0x12000")
    if len(net_blocks) != CLASSIC_NET_COUNT:
        raise ValueError(
            "Classic TAP does not contain all 6 embedded CX1.2 neural net blocks at 0x20000 "
            f"(found {len(net_blocks)}/{CLASSIC_NET_COUNT})"
        )
    return slot


def _extract_next_updater_pages(nex_bytes: bytes) -> tuple[bytes, bytes]:
    if len(nex_bytes) < NEX_HEADER_SIZE or nex_bytes[:4] != b"Next":
        raise ValueError("Next NEX is missing the 'Next' header")
    if nex_bytes[18 + NEX_UPDATE_FETCH_BANK] != 1 or nex_bytes[18 + NEX_UPDATE_VERIFY_BANK] != 1:
        raise ValueError("Next NEX does not include updater banks 39..40")
    present = [b for b in NEX_BANK_ORDER if nex_bytes[18 + b]]
    if nex_bytes[9] != len(present):
        raise ValueError(
            f"Next NEX declares {nex_bytes[9]} banks but marks {len(present)} present"
        )
    required_size = NEX_HEADER_SIZE + len(present) * NEX_BANK_SIZE
    if len(nex_bytes) < required_size:
        raise ValueError(
            f"Next NEX is truncated: {len(nex_bytes)} B, need at least {required_size} B "
            f"for {len(present)} declared banks"
        )
    idx = present.index(NEX_UPDATE_FETCH_BANK)
    bank39_off = NEX_HEADER_SIZE + idx * NEX_BANK_SIZE
    bank39 = nex_bytes[bank39_off : bank39_off + NEX_BANK_SIZE]
    upd_fetch = bank39[:NEX_OVERLAY_EXEC_SIZE]
    upd_check = bank39[2 * NEX_OVERLAY_EXEC_SIZE : 3 * NEX_OVERLAY_EXEC_SIZE]
    return upd_fetch, upd_check


def verify_binary_update_config(
    target: str,
    binary_path: Path,
    *,
    expect_host: str,
    expect_path: str = "",
    expect_version: str = "",
    raw: bytes | None = None,
) -> None:
    """Validate the payload structure and optionally its embedded updater settings."""
    if raw is None:
        raw = binary_path.read_bytes()
    if target == "classic":
        slot = _extract_classic_updater(raw)
        host_blob, ver_blob = slot, slot
    elif target == "next":
        host_blob, ver_blob = _extract_next_updater_pages(raw)
    else:
        raise ValueError(f"unknown target '{target}'")

    if not expect_host:
        return
    host = validate_host(expect_host)
    url_path = validate_url_path(expect_path) if expect_path else ""
    version = validate_version(expect_version) if expect_version else ""
    host_needle = host.encode("ascii") + b"\x00"
    if host_needle not in host_blob:
        raise ValueError(
            f"{binary_path} ({target}) does not embed expected UPDATE_HOST={host!r} "
            f"(was it built with UPDATE_HOST empty or a different host?)"
        )
    if url_path:
        path_needle = url_path.encode("ascii") + b"\x00"
        if path_needle not in host_blob:
            raise ValueError(
                f"{binary_path} ({target}) does not embed expected UPDATE_PATH={url_path!r}"
            )
    if version:
        ver_needle = version.encode("ascii") + b"\x00"
        if ver_needle not in ver_blob:
            raise ValueError(
                f"{binary_path} ({target}) does not embed expected VERSION={version!r}"
            )


def build_manifest(version: str, entries: list[tuple[str, int, str]], target: str) -> bytes:
    lines = ["SHATRANJ-UPD 1", f"V {version}"]
    for name, size, digest in entries:
        lines.append(f"F {name} {size} {digest}")
    payload = ("\n".join(lines) + "\n").encode("ascii")
    parse_manifest(payload, target)
    return payload


def stage_target(
    target: str,
    version: str,
    out_dir: Path,
    manifest_name: str,
    sources: list[tuple[str, Path, int, int]],
    *,
    expect_host: str = "",
    expect_path: str = "",
    expect_version: str = "",
) -> Path:
    ver_dir = out_dir / version
    entries: list[tuple[str, int, str]] = []
    for name, src, min_size, max_size in sources:
        if not src.is_file():
            raise FileNotFoundError(f"missing update payload: {src}")
        raw = src.read_bytes()
        verify_binary_update_config(
            target, src, raw=raw, expect_host=expect_host,
            expect_path=expect_path, expect_version=expect_version,
        )
        size = len(raw)
        if not min_size <= size <= max_size:
            raise ValueError(f"{src} size {size} outside {min_size}..{max_size}")
        digest = hashlib.sha256(raw).hexdigest()
        dst = ver_dir / name
        atomic_write_bytes(dst, raw)
        copied_size, copied_digest = sha256_file(dst)
        if copied_size != size or copied_digest != digest:
            raise RuntimeError(f"verification failed after copying {dst}")
        entries.append((name, size, digest))

    manifest_path = out_dir / manifest_name
    manifest = build_manifest(version, entries, target)
    atomic_write_bytes(manifest_path, manifest)
    return manifest_path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", required=True, help="release version X.Y or X.Y.Z (no -dev)")
    parser.add_argument("--out-dir", type=Path, required=True)
    parser.add_argument("--classic-dir", type=Path,
                        help="directory holding single SHATRANJ.tap")
    parser.add_argument("--next-nex", type=Path, help="path to SHATRANJ.nex")
    parser.add_argument("--expect-host", default="",
                        help="require packaged binaries to embed this UPDATE_HOST")
    parser.add_argument("--expect-path", default="",
                        help="require packaged binaries to embed this UPDATE_PATH")
    parser.add_argument("--allow-version-mismatch", action="store_true",
                        help="skip checking embedded VERSION inside binaries when --expect-host is set")
    args = parser.parse_args(argv)

    try:
        version = validate_version(args.version)
        expect_host = validate_host(args.expect_host) if args.expect_host.strip() else ""
        expect_path = validate_url_path(args.expect_path) if args.expect_path.strip() else ""
        if expect_path and not expect_host:
            raise ValueError("--expect-path requires --expect-host")
    except ValueError as exc:
        parser.exit(1, f"[ERR] {exc}\n")

    if args.classic_dir is None and args.next_nex is None:
        parser.exit(1, "[ERR] provide --classic-dir and/or --next-nex\n")

    expect_version = "" if (not expect_host or args.allow_version_mismatch) else version

    try:
        if args.classic_dir is not None:
            manifest = stage_target(
                "classic",
                version,
                args.out_dir,
                "classic.txt",
                [(name, args.classic_dir / name, 1, CLASSIC_MAX_SIZE) for name in CLASSIC_FILES],
                expect_host=expect_host,
                expect_path=expect_path,
                expect_version=expect_version,
            )
            print(f"[OK] Classic feed: {manifest}")
        if args.next_nex is not None:
            manifest = stage_target(
                "next",
                version,
                args.out_dir,
                "next.txt",
                [(NEXT_FILE, args.next_nex, NEXT_MIN_SIZE, NEXT_MAX_SIZE)],
                expect_host=expect_host,
                expect_path=expect_path,
                expect_version=expect_version,
            )
            print(f"[OK] Next feed: {manifest}")
    except (OSError, ValueError, RuntimeError) as exc:
        parser.exit(1, f"[ERR] {exc}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
