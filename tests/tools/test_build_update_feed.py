#!/usr/bin/env python3
"""Tests for tools/build_update_feed.py."""

from __future__ import annotations

import contextlib
import hashlib
import io
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))

import build_update_feed  # noqa: E402
from check_tap_image import tap_block  # noqa: E402
from pack_single_tap import pack as pack_classic_tap  # noqa: E402


def make_fake_classic_tap(
    host: str,
    path: str,
    version: str,
    *,
    include_ovl: bool = True,
    include_net_cfg: bool = True,
    include_nets: bool = True,
) -> bytes:
    """Build a parseable TAP with DAT/updater/net_cfg, OVL, and 6x32 KiB CX1.2 nets."""
    dat_len = (
        build_update_feed.CLASSIC_DAT_MIN_SIZE
        if include_net_cfg
        else build_update_feed.CLASSIC_UPD_DAT_OFFSET + build_update_feed.CLASSIC_UPD_SLOT_SIZE
    )
    dat = bytearray(dat_len)
    payload = (
        host.encode("ascii") + b"\x00"
        + path.encode("ascii") + b"\x00"
        + version.encode("ascii") + b"\x00"
    )
    upd_off = build_update_feed.CLASSIC_UPD_DAT_OFFSET
    dat[upd_off : upd_off + len(payload)] = payload
    nets = (
        bytes(build_update_feed.CLASSIC_NET_COUNT * build_update_feed.CLASSIC_NET_SIZE)
        if include_nets
        else b""
    )
    return pack_classic_tap(
        tap_block(0xFF, b"PROGRAM"),
        bytes(dat),
        b"OVL" if include_ovl else b"",
        nets,
    )


def make_fake_next_nex(host: str, path: str, version: str) -> bytes:
    """Build a minimal NEX blob with header + banks 5, 39 (fetch/check), and 40 (verify)."""
    declared_banks = (5, 39, 40)
    header = bytearray(build_update_feed.NEX_HEADER_SIZE)
    header[:4] = b"Next"
    header[9] = len(declared_banks)
    for bank in declared_banks:
        header[18 + bank] = 1
    bank5 = bytearray(build_update_feed.NEX_BANK_SIZE)
    bank39 = bytearray(build_update_feed.NEX_BANK_SIZE)
    bank40 = bytearray(build_update_feed.NEX_BANK_SIZE)
    fetch_blob = host.encode("ascii") + b"\x00" + path.encode("ascii") + b"\x00"
    check_blob = version.encode("ascii") + b"\x00"
    bank39[: len(fetch_blob)] = fetch_blob
    check_off = 2 * build_update_feed.NEX_OVERLAY_EXEC_SIZE
    bank39[check_off : check_off + len(check_blob)] = check_blob
    return bytes(header + bank5 + bank39 + bank40)


class BuildUpdateFeedTests(unittest.TestCase):
    def test_build_classic_and_next_feed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            classic = root / "classic"
            classic.mkdir()
            tap_data = make_fake_classic_tap("ignaciomonge.gitlab.io", "/shatranjzx/updates", "1.6.2")
            (classic / "SHATRANJ.tap").write_bytes(tap_data)

            nex = root / "SHATRANJ.nex"
            nex_data = make_fake_next_nex("ignaciomonge.gitlab.io", "/shatranjzx/updates", "1.6.2")
            nex.write_bytes(nex_data)

            out = root / "feed"
            rc = build_update_feed.main([
                "--version", "1.6.2",
                "--out-dir", str(out),
                "--classic-dir", str(classic),
                "--next-nex", str(nex),
                "--expect-host", "ignaciomonge.gitlab.io",
                "--expect-path", "/shatranjzx/updates",
            ])
            self.assertEqual(rc, 0)

            classic_manifest = (out / "classic.txt").read_text(encoding="ascii").splitlines()
            self.assertEqual(classic_manifest[0], "SHATRANJ-UPD 1")
            self.assertEqual(classic_manifest[1], "V 1.6.2")
            self.assertEqual(len(classic_manifest), 3)
            expected_tap_sha = hashlib.sha256(tap_data).hexdigest()
            self.assertEqual(classic_manifest[2], f"F SHATRANJ.tap {len(tap_data)} {expected_tap_sha}")
            self.assertEqual((out / "1.6.2" / "SHATRANJ.tap").read_bytes(), tap_data)

            next_manifest = (out / "next.txt").read_text(encoding="ascii").splitlines()
            self.assertEqual(next_manifest, [
                "SHATRANJ-UPD 1",
                "V 1.6.2",
                f"F SHATRANJ.nex {len(nex_data)} {hashlib.sha256(nex_data).hexdigest()}",
            ])
            self.assertEqual((out / "1.6.2" / "SHATRANJ.nex").read_bytes(), nex_data)

    def test_version_contract_bounds(self) -> None:
        self.assertEqual(build_update_feed.validate_version("0.0.0"), "0.0.0")
        self.assertEqual(build_update_feed.validate_version("65535.65535.999"), "65535.65535.999")
        for bad in (
            "1.6.2-dev001",
            "01.6.2",
            "1.65536.0",
            "12345.67890.1234",  # 16 chars > 15
            "1",
            "1.2.3.4",
        ):
            with self.assertRaises(ValueError, msg=bad):
                build_update_feed.validate_version(bad)

    def test_rejects_mismatched_or_empty_embedded_host_and_version(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            classic = root / "classic"
            classic.mkdir()
            # Built with UPDATE_HOST= empty.
            (classic / "SHATRANJ.tap").write_bytes(make_fake_classic_tap("", "/updates", "1.6.2"))
            nex = root / "SHATRANJ.nex"
            nex.write_bytes(make_fake_next_nex("ignaciomonge.gitlab.io", "/shatranjzx/updates", "1.6.1"))

            proc_classic = subprocess.run(
                [sys.executable, str(ROOT / "tools/build_update_feed.py"),
                 "--version", "1.6.2", "--out-dir", str(root / "out1"),
                 "--classic-dir", str(classic),
                 "--expect-host", "ignaciomonge.gitlab.io",
                 "--expect-path", "/shatranjzx/updates"],
                capture_output=True, text=True, check=False,
            )
            self.assertNotEqual(proc_classic.returncode, 0)
            self.assertIn("UPDATE_HOST", proc_classic.stderr)

            # Next binary embeds 1.6.1 while staging 1.6.2 -> rejected unless --allow-version-mismatch.
            proc_next = subprocess.run(
                [sys.executable, str(ROOT / "tools/build_update_feed.py"),
                 "--version", "1.6.2", "--out-dir", str(root / "out2"),
                 "--next-nex", str(nex),
                 "--expect-host", "ignaciomonge.gitlab.io",
                 "--expect-path", "/shatranjzx/updates"],
                capture_output=True, text=True, check=False,
            )
            self.assertNotEqual(proc_next.returncode, 0)
            self.assertIn("VERSION", proc_next.stderr)

            rc_override = build_update_feed.main([
                "--version", "1.6.2", "--out-dir", str(root / "out3"),
                "--next-nex", str(nex),
                "--expect-host", "ignaciomonge.gitlab.io",
                "--expect-path", "/shatranjzx/updates",
                "--allow-version-mismatch",
            ])
            self.assertEqual(rc_override, 0)

    def check_rejected_image(self, name: str, data: bytes, reason: str) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            image = root / name
            image.write_bytes(data)
            source = ["--classic-dir", str(root)] if name.endswith(".tap") else ["--next-nex", str(image)]
            for extra in ([], ["--expect-host", "ignaciomonge.gitlab.io"]):
                with self.subTest(name=name, args=extra):
                    stderr = io.StringIO()
                    with contextlib.redirect_stderr(stderr), self.assertRaises(SystemExit) as exc:
                        build_update_feed.main([
                            "--version", "1.6.2", "--out-dir", str(root / "out"), *source, *extra,
                        ])
                    self.assertEqual(exc.exception.code, 1)
                    self.assertIn(reason, stderr.getvalue())
                    self.assertFalse((root / "out").exists())

    def test_rejects_classic_tap_without_complete_ovl(self) -> None:
        args = ("ignaciomonge.gitlab.io", "/updates", "1.6.2")
        self.check_rejected_image("SHATRANJ.tap", make_fake_classic_tap(*args, include_ovl=False), "OVL")
        self.check_rejected_image("SHATRANJ.tap", make_fake_classic_tap(*args)[:-1], "block size")

    def test_rejects_classic_tap_without_net_cfg_or_neural_nets(self) -> None:
        args = ("ignaciomonge.gitlab.io", "/updates", "1.6.2")
        self.check_rejected_image(
            "SHATRANJ.tap",
            make_fake_classic_tap(*args, include_net_cfg=False),
            "net_cfg_classic_page",
        )
        self.check_rejected_image(
            "SHATRANJ.tap",
            make_fake_classic_tap(*args, include_nets=False),
            "neural net blocks",
        )
        # Drop the final 32 KiB net block (0x8004 bytes) cleanly on a block boundary.
        five_nets = make_fake_classic_tap(*args)[: -build_update_feed.CLASSIC_NET_STRIDE]
        self.check_rejected_image("SHATRANJ.tap", five_nets, "found 5/6")

    def test_rejects_next_truncated_after_bank39(self) -> None:
        nex = make_fake_next_nex("ignaciomonge.gitlab.io", "/updates", "1.6.2")
        self.check_rejected_image("SHATRANJ.nex", nex[:-build_update_feed.NEX_BANK_SIZE], "truncated")

    def test_rejects_next_missing_declared_bank_after_bank40(self) -> None:
        nex = bytearray(make_fake_next_nex("ignaciomonge.gitlab.io", "/updates", "1.6.2"))
        nex[9] += 1
        self.check_rejected_image("SHATRANJ.nex", nex, "declares")
        nex[18 + 41] = 1
        self.check_rejected_image("SHATRANJ.nex", nex, "truncated")

    def test_rejects_dev_version_and_missing_files(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            proc = subprocess.run(
                [sys.executable, str(ROOT / "tools/build_update_feed.py"),
                 "--version", "1.6.2-dev001", "--out-dir", str(root / "out"),
                 "--next-nex", str(root / "missing.nex")],
                capture_output=True, text=True, check=False,
            )
            self.assertNotEqual(proc.returncode, 0)
            self.assertIn("invalid release version", proc.stderr)

            nex = root / "SHATRANJ.nex"
            nex.write_bytes(b"tiny")
            proc2 = subprocess.run(
                [sys.executable, str(ROOT / "tools/build_update_feed.py"),
                 "--version", "1.6.2", "--out-dir", str(root / "out"),
                 "--next-nex", str(nex)],
                capture_output=True, text=True, check=False,
            )
            self.assertNotEqual(proc2.returncode, 0)
            self.assertIn("header", proc2.stderr)

    def test_parse_manifest_rejects_contract_violations(self) -> None:
        sha = "0" * 64
        good = f"SHATRANJ-UPD 1\nV 1.6.2\nF SHATRANJ.tap 327701 {sha}\n".encode("ascii")
        ver, entries = build_update_feed.parse_manifest(good, "classic")
        self.assertEqual((ver, entries), ("1.6.2", [("SHATRANJ.tap", 327701, sha)]))
        # CRLF is accepted.
        ver2, _ = build_update_feed.parse_manifest(good.replace(b"\n", b"\r\n"), "classic")
        self.assertEqual(ver2, "1.6.2")
        for bad in (
            good.replace(b"\n", b"\r"),  # lone CR
            good + b"\x00",              # NUL
            good.replace(b"SHATRANJ.tap", b"SHATRANJ.nex"),  # wrong filename for classic
            good.replace(b"1.6.2", b"1.65536.0"),            # u16 overflow
            good.replace(sha.encode(), b"A" * 64),           # uppercase hex
        ):
            with self.assertRaises(ValueError):
                build_update_feed.parse_manifest(bad, "classic")


if __name__ == "__main__":
    unittest.main()
