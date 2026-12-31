#!/usr/bin/env python3
"""Tests for tools/publish_update_feed.py (raw HTTP/1.0 verifier + two-phase GitLab publish)."""

from __future__ import annotations

import hashlib
import os
import socket
import stat
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "tests/tools"))

import build_update_feed  # noqa: E402
import publish_update_feed  # noqa: E402
from test_build_update_feed import make_fake_classic_tap, make_fake_next_nex  # noqa: E402


def _git(args: list[str], cwd: Path) -> str:
    proc = subprocess.run(
        ["git", *args], cwd=str(cwd), capture_output=True, text=True, check=True
    )
    return proc.stdout.strip()


def init_bare_pages_repo(root: Path) -> tuple[Path, Path]:
    """Create a bare git remote simulating IgnacioMonge/shatranjzx with 0.0.0 seed files."""
    bare = root / "remote.git"
    seed = root / "seed"
    _git(["init", "--bare", "-b", "main", str(bare)], cwd=root)
    _git(["clone", str(bare), str(seed)], cwd=root)
    _git(["config", "user.email", "test@example.com"], cwd=seed)
    _git(["config", "user.name", "Test"], cwd=seed)
    (seed / ".gitlab-ci.yml").write_text("pages:\n  script: [echo ok]\n", encoding="utf-8")
    (seed / "public" / "updates" / "1.6.1").mkdir(parents=True, exist_ok=True)
    (seed / "public" / "index.html").write_text("<html>Shatranj updates</html>\n", encoding="utf-8")
    (seed / "public" / "updates" / "1.6.1" / "SHATRANJ.tap").write_bytes(b"OLD_161_TAP")
    old_sha = hashlib.sha256(b"OLD").hexdigest()
    (seed / "public" / "updates" / "classic.txt").write_text(
        f"SHATRANJ-UPD 1\nV 0.0.0\nF SHATRANJ.tap 3 {old_sha}\n", encoding="ascii"
    )
    (seed / "public" / "updates" / "next.txt").write_text(
        f"SHATRANJ-UPD 1\nV 0.0.0\nF SHATRANJ.nex 512 {old_sha}\n", encoding="ascii"
    )
    _git(["add", "."], cwd=seed)
    _git(["commit", "-m", "Seed GitLab Pages site"], cwd=seed)
    _git(["push", "origin", "main"], cwd=seed)
    return bare, seed


def read_bare_tree(bare: Path, rev: str = "main") -> dict[str, bytes]:
    """Read every file at rev in a bare git repository."""
    out = _git(["ls-tree", "-r", "--name-only", rev], cwd=bare)
    files: dict[str, bytes] = {}
    for rel in out.splitlines():
        if not rel:
            continue
        proc = subprocess.run(
            ["git", "show", f"{rev}:{rel}"], cwd=str(bare), capture_output=True, check=True
        )
        files[rel] = proc.stdout
    return files


class RawHttp10Server:
    """Minimal raw TCP HTTP/1.0 server driven by a live bare git repository or scripted responses."""

    def __init__(self, handler) -> None:
        self._handler = handler
        self._sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._sock.bind(("127.0.0.1", 0))
        self.port = self._sock.getsockname()[1]
        self._sock.listen(16)
        self._sock.settimeout(0.2)
        self._stop = threading.Event()
        self.requests: list[tuple[str, bytes]] = []
        self._thread = threading.Thread(target=self._serve, daemon=True)
        self._thread.start()

    def _serve(self) -> None:
        while not self._stop.is_set():
            try:
                conn, _ = self._sock.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            with conn:
                conn.settimeout(2.0)
                req = b""
                while b"\r\n\r\n" not in req and len(req) < 8192:
                    chunk = conn.recv(4096)
                    if not chunk:
                        break
                    req += chunk
                first = req.split(b"\r\n", 1)[0].decode("latin-1")
                parts = first.split(" ")
                path = parts[1] if len(parts) >= 2 else "/"
                self.requests.append((path, req))
                resp = self._handler(path, req)
                conn.sendall(resp)

    def close(self) -> None:
        self._stop.set()
        self._sock.close()
        self._thread.join(timeout=2.0)

    def __enter__(self) -> RawHttp10Server:
        return self

    def __exit__(self, *args) -> None:
        self.close()


def http_resp(status: str, body: bytes, extra_headers: list[str] | None = None,
              include_cl: bool = True) -> bytes:
    headers = [f"HTTP/1.0 {status}"]
    if include_cl:
        headers.append(f"Content-Length: {len(body)}")
    if extra_headers:
        headers.extend(extra_headers)
    headers.append("Connection: close")
    return ("\r\n".join(headers) + "\r\n\r\n").encode("latin-1") + body


def build_staged_feed(root: Path, version: str = "1.6.2",
                      host: str = "127.0.0.1", path: str = "/shatranjzx/updates") -> Path:
    classic = root / "stage_classic"
    classic.mkdir(exist_ok=True)
    (classic / "SHATRANJ.tap").write_bytes(make_fake_classic_tap(host, path, version))
    nex = root / "SHATRANJ.nex"
    nex.write_bytes(make_fake_next_nex(host, path, version))
    feed = root / "feed"
    rc = build_update_feed.main([
        "--version", version,
        "--out-dir", str(feed),
        "--classic-dir", str(classic),
        "--next-nex", str(nex),
        "--expect-host", host,
        "--expect-path", path,
    ])
    assert rc == 0
    return feed


class PublishUpdateFeedTests(unittest.TestCase):
    def test_http10_rejects_redirect_gzip_chunked_and_bad_cl(self) -> None:
        cases = [
            ("/redir302", http_resp("302 Found", b"", ["Location: https://gitlab.com/users/sign_in"])),
            ("/redir308", http_resp("308 Permanent Redirect", b"", ["Location: http://other.example/"])),
            ("/gzip", http_resp("200 OK", b"abc", ["Content-Encoding: gzip"])),
            ("/chunked", http_resp("200 OK", b"3\r\nabc\r\n0\r\n\r\n", ["Transfer-Encoding: chunked"], include_cl=False)),
            ("/badcl", http_resp("200 OK", b"short", ["Content-Length: 999"], include_cl=False)),
            ("/notfound", http_resp("404 Not Found", b"nope")),
        ]
        table = dict(cases)
        with RawHttp10Server(lambda p, _: table[p]) as srv:
            for path, _ in cases:
                with self.assertRaises(publish_update_feed.HttpCheckError, msg=path):
                    publish_update_feed.http10_get("127.0.0.1", srv.port, path, timeout_sec=2.0)

    def test_dry_run_does_not_push_to_remote(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            bare, _ = init_bare_pages_repo(root)
            head_before = _git(["rev-parse", "main"], cwd=bare)
            feed = build_staged_feed(root)
            rc = publish_update_feed.main([
                "--feed-dir", str(feed),
                "--version", "1.6.2",
                "--repo-url", str(bare),
                "--host", "127.0.0.1",
                "--port", "80",
                "--url-path", "/shatranjzx/updates",
                "--expect-host", "127.0.0.1",
                "--expect-path", "/shatranjzx/updates",
            ])
            self.assertEqual(rc, 0)
            self.assertEqual(_git(["rev-parse", "main"], cwd=bare), head_before)

    def test_two_phase_publish_with_propagation_lag_and_history_preservation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            bare, _ = init_bare_pages_repo(root)
            feed = build_staged_feed(root)
            seen_commits: list[str] = []
            lag_counts: dict[str, int] = {}

            def handler(url_path: str, req: bytes) -> bytes:
                # Confirm exact raw HTTP/1.0 request without cookies or Accept-Encoding.
                self.assertIn(b" HTTP/1.0\r\n", req)
                self.assertNotIn(b"Accept-Encoding:", req)
                self.assertNotIn(b"Cookie:", req)
                prefix = "/shatranjzx/updates/"
                if not url_path.startswith(prefix):
                    return http_resp("404 Not Found", b"")
                rel = "public/updates/" + url_path[len(prefix):]
                files = read_bare_tree(bare, "main")
                if rel not in files:
                    return http_resp("404 Not Found", b"")
                # During Phase 1 binary polling, manifests in bare remote MUST still be old 0.0.0!
                if rel.startswith("public/updates/1.6.2/"):
                    lag_counts[rel] = lag_counts.get(rel, 0) + 1
                    if lag_counts[rel] <= 4:  # 2x 404 lag + 2x stable_hits during Phase 1
                        self.assertIn(b"V 0.0.0\n", files["public/updates/classic.txt"])
                        self.assertIn(b"V 0.0.0\n", files["public/updates/next.txt"])
                    if lag_counts[rel] <= 2:
                        return http_resp("404 Not Found", b"propagating")
                seen_commits.append(_git(["rev-parse", "--short", "main"], cwd=bare))
                return http_resp("200 OK", files[rel])

            with RawHttp10Server(handler) as srv:
                rc = publish_update_feed.main([
                    "--push",
                    "--feed-dir", str(feed),
                    "--version", "1.6.2",
                    "--repo-url", str(bare),
                    "--host", "127.0.0.1",
                    "--port", str(srv.port),
                    "--url-path", "/shatranjzx/updates",
                    "--expect-host", "127.0.0.1",
                    "--expect-path", "/shatranjzx/updates",
                    "--timeout-sec", "10",
                    "--interval-sec", "0.02",
                    "--stable-hits", "2",
                    "--stable-delay-sec", "0.01",
                ])
                self.assertEqual(rc, 0)

                # Verify git history has exact 2 new commits in order: binaries then manifests.
                log = _git(["log", "--format=%s", "-n", "3", "main"], cwd=bare).splitlines()
                self.assertEqual(log, [
                    "Publish Shatranj 1.6.2 update manifests",
                    "Stage Shatranj 1.6.2 update binaries",
                    "Seed GitLab Pages site",
                ])
                phase1_files = _git(["show", "--name-only", "--pretty=format:", "main~1"], cwd=bare).splitlines()
                self.assertEqual(sorted(f for f in phase1_files if f), [
                    "public/updates/1.6.2/SHATRANJ.nex",
                    "public/updates/1.6.2/SHATRANJ.tap",
                ])
                phase2_files = _git(["show", "--name-only", "--pretty=format:", "main"], cwd=bare).splitlines()
                self.assertEqual(sorted(f for f in phase2_files if f), [
                    "public/updates/classic.txt",
                    "public/updates/next.txt",
                ])
                # Existing index, CI, and previous 1.6.1 folder must survive intact.
                final_tree = read_bare_tree(bare, "main")
                self.assertEqual(final_tree["public/updates/1.6.1/SHATRANJ.tap"], b"OLD_161_TAP")
                self.assertIn(b"Shatranj updates", final_tree["public/index.html"])
                self.assertIn(".gitlab-ci.yml", final_tree)

                # --verify-only passes both with --feed-dir and standalone (manifest-driven).
                for extra in (["--feed-dir", str(feed)], []):
                    rc_v = publish_update_feed.main([
                        "--verify-only",
                        *extra,
                        "--version", "1.6.2",
                        "--host", "127.0.0.1",
                        "--port", str(srv.port),
                        "--url-path", "/shatranjzx/updates",
                        "--timeout-sec", "3",
                        "--interval-sec", "0.02",
                        "--stable-hits", "1",
                        "--stable-delay-sec", "0",
                    ])
                    self.assertEqual(rc_v, 0)

    def test_phase1_failure_aborts_before_publishing_manifests(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            bare, _ = init_bare_pages_repo(root)
            feed = build_staged_feed(root)

            # Server returns 302 login redirect on every request -> Phase 1 must fail and never push Phase 2!
            with RawHttp10Server(
                lambda _p, _r: http_resp("302 Found", b"", ["Location: https://gitlab.com/users/sign_in"])
            ) as srv:
                rc = publish_update_feed.main([
                    "--push",
                    "--feed-dir", str(feed),
                    "--version", "1.6.2",
                    "--repo-url", str(bare),
                    "--host", "127.0.0.1",
                    "--port", str(srv.port),
                    "--url-path", "/shatranjzx/updates",
                    "--expect-host", "127.0.0.1",
                    "--expect-path", "/shatranjzx/updates",
                    "--timeout-sec", "0.15",
                    "--interval-sec", "0.05",
                    "--stable-hits", "1",
                ])
                self.assertEqual(rc, 1)

            # Remote MUST still serve the previous 0.0.0 manifests!
            tree = read_bare_tree(bare, "main")
            self.assertIn(b"V 0.0.0\n", tree["public/updates/classic.txt"])
            self.assertIn(b"V 0.0.0\n", tree["public/updates/next.txt"])
            top_msg = _git(["log", "-1", "--format=%s", "main"], cwd=bare)
            self.assertEqual(top_msg, "Stage Shatranj 1.6.2 update binaries")

    def test_refuses_repo_missing_gitlab_pages_files(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            bare = root / "bad.git"
            seed = root / "bad_seed"
            _git(["init", "--bare", "-b", "main", str(bare)], cwd=root)
            _git(["clone", str(bare), str(seed)], cwd=root)
            _git(["config", "user.email", "test@example.com"], cwd=seed)
            _git(["config", "user.name", "Test"], cwd=seed)
            (seed / "README.md").write_text("empty\n", encoding="utf-8")
            _git(["add", "."], cwd=seed)
            _git(["commit", "-m", "init"], cwd=seed)
            _git(["push", "origin", "main"], cwd=seed)
            feed = build_staged_feed(root)
            rc = publish_update_feed.main([
                "--feed-dir", str(feed),
                "--version", "1.6.2",
                "--repo-url", str(bare),
                "--host", "127.0.0.1",
                "--url-path", "/shatranjzx/updates",
            ])
            self.assertEqual(rc, 1)

    def test_work_dir_reuse_removes_readonly_git_objects(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            bare, _ = init_bare_pages_repo(root)
            feed = build_staged_feed(root)
            work_dir = root / "work"
            args = [
                "--feed-dir", str(feed),
                "--version", "1.6.2",
                "--repo-url", str(bare),
                "--host", "127.0.0.1",
                "--port", "80",
                "--url-path", "/shatranjzx/updates",
                "--work-dir", str(work_dir),
            ]
            self.assertEqual(publish_update_feed.main(args), 0)
            ro_file = work_dir / "site" / ".git" / "objects" / "readonly.pack"
            ro_file.parent.mkdir(parents=True, exist_ok=True)
            ro_file.write_bytes(b"PACK")
            os.chmod(ro_file, stat.S_IREAD)
            self.assertEqual(publish_update_feed.main(args), 0)

    def test_load_feed_validates_binaries_without_expect_host(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            feed = build_staged_feed(root)
            bad_tap = make_fake_classic_tap(
                "127.0.0.1", "/shatranjzx/updates", "1.6.2", include_nets=False
            )
            tap_path = feed / "1.6.2" / "SHATRANJ.tap"
            tap_path.write_bytes(bad_tap)
            bad_sha = hashlib.sha256(bad_tap).hexdigest()
            (feed / "classic.txt").write_text(
                f"SHATRANJ-UPD 1\nV 1.6.2\nF SHATRANJ.tap {len(bad_tap)} {bad_sha}\n",
                encoding="ascii",
            )
            with self.assertRaisesRegex(ValueError, "neural net blocks"):
                publish_update_feed.load_feed(feed, targets=("classic",))


if __name__ == "__main__":
    unittest.main()
