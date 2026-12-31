#!/usr/bin/env python3
"""Two-phase GitLab Pages publisher and raw HTTP/1.0 verifier for Shatranj updates.

Safety guarantees:
- Dry-run by default: never runs `git push` unless `--push` is passed explicitly.
- Phase 1 stages and pushes ONLY versioned binaries (`public/updates/<ver>/...`),
  then verifies every binary URL anonymously over raw HTTP/1.0 (no TLS, no cookies,
  no redirects, no gzip/chunked, exact size and SHA-256 across consecutive checks).
- Phase 2 stages and pushes manifests (`classic.txt`, `next.txt`) ONLY after every
  Phase 1 binary passes live HTTP/1.0 verification, then verifies both manifests
  and their referenced binaries end-to-end.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import shutil
import socket
import stat
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path

from build_update_feed import (
    atomic_copy_file,
    parse_manifest,
    sha256_file,
    validate_host,
    validate_url_path,
    validate_version,
    verify_binary_update_config,
)

DEFAULT_REPO_URL = "https://gitlab.com/IgnacioMonge/shatranjzx.git"
DEFAULT_BRANCH = "main"
DEFAULT_SITE_SUBDIR = "public/updates"
DEFAULT_HOST = "ignaciomonge.gitlab.io"
DEFAULT_PORT = 80
DEFAULT_URL_PATH = "/shatranjzx/updates"
DEFAULT_TIMEOUT_SEC = 900.0
DEFAULT_INTERVAL_SEC = 20.0
DEFAULT_STABLE_HITS = 2
DEFAULT_STABLE_DELAY_SEC = 3.0
DEFAULT_HTTP_TIMEOUT_SEC = 20.0

MANIFEST_NAMES = {"classic": "classic.txt", "next": "next.txt"}


class PublishError(RuntimeError):
    """Raised when staging, git publish, or HTTP/1.0 verification fails."""


class HttpCheckError(PublishError):
    """Raised when a raw HTTP/1.0 probe does not match the Spectrum client contract."""


@dataclass(frozen=True)
class TargetFeed:
    target: str
    manifest_name: str
    manifest_path: Path
    manifest_bytes: bytes
    manifest_sha256: str
    version: str
    filename: str
    file_path: Path
    file_size: int
    file_sha256: str


def http10_get(
    host: str,
    port: int,
    url_path: str,
    *,
    timeout_sec: float = DEFAULT_HTTP_TIMEOUT_SEC,
) -> tuple[int, dict[str, str], bytes]:
    """Fetch one URL exactly like asm/update/upd_http_z80.asm (raw HTTP/1.0, no redirects)."""
    if not url_path.startswith("/"):
        raise HttpCheckError(f"URL path must start with '/': {url_path!r}")
    request = (
        f"GET {url_path} HTTP/1.0\r\n"
        f"Host: {host}\r\n"
        f"Connection: close\r\n"
        f"\r\n"
    ).encode("ascii")

    chunks: list[bytes] = []
    try:
        with socket.create_connection((host, port), timeout=timeout_sec) as sock:
            sock.settimeout(timeout_sec)
            sock.sendall(request)
            while True:
                chunk = sock.recv(65536)
                if not chunk:
                    break
                chunks.append(chunk)
    except OSError as exc:
        raise HttpCheckError(f"socket error fetching http://{host}:{port}{url_path}: {exc}") from exc

    raw = b"".join(chunks)
    sep = raw.find(b"\r\n\r\n")
    sep_len = 4
    if sep < 0:
        sep = raw.find(b"\n\n")
        sep_len = 2
    if sep < 0:
        raise HttpCheckError(f"malformed HTTP response (missing header terminator) for {url_path}")

    head_raw = raw[:sep]
    body = raw[sep + sep_len :]
    head_lines = head_raw.replace(b"\r\n", b"\n").decode("latin-1").split("\n")
    if not head_lines:
        raise HttpCheckError(f"empty HTTP response for {url_path}")

    status_parts = head_lines[0].split(" ", 2)
    if len(status_parts) < 2 or not status_parts[0].startswith("HTTP/1.") or not status_parts[1].isdigit():
        raise HttpCheckError(f"invalid HTTP status line for {url_path}: {head_lines[0]!r}")
    status = int(status_parts[1])

    headers: dict[str, str] = {}
    for line in head_lines[1:]:
        if ":" not in line:
            continue
        key, val = line.split(":", 1)
        headers[key.strip().lower()] = val.strip()

    if status != 200:
        loc = f" -> Location: {headers['location']}" if "location" in headers else ""
        raise HttpCheckError(f"HTTP {status} for http://{host}:{port}{url_path}{loc}")

    content_encoding = headers.get("content-encoding", "").lower()
    if content_encoding and content_encoding != "identity":
        raise HttpCheckError(
            f"unsupported Content-Encoding={content_encoding!r} for {url_path} "
            "(Spectrum Z80 requires uncompressed body)"
        )

    transfer_encoding = headers.get("transfer-encoding", "").lower()
    if transfer_encoding and transfer_encoding != "identity":
        raise HttpCheckError(
            f"unsupported Transfer-Encoding={transfer_encoding!r} for {url_path} "
            "(Spectrum Z80 does not decode chunked responses)"
        )

    if "content-length" in headers:
        cl_text = headers["content-length"]
        if not cl_text.isdigit():
            raise HttpCheckError(f"invalid Content-Length={cl_text!r} for {url_path}")
        if int(cl_text) != len(body):
            raise HttpCheckError(
                f"Content-Length mismatch for {url_path}: header={cl_text}, received={len(body)}"
            )

    return status, headers, body


def verify_url_once(
    host: str,
    port: int,
    url_path: str,
    *,
    expected_size: int | None = None,
    expected_sha256: str | None = None,
    expected_bytes: bytes | None = None,
    http_timeout_sec: float = DEFAULT_HTTP_TIMEOUT_SEC,
) -> tuple[int, str, bytes]:
    _, _, body = http10_get(host, port, url_path, timeout_sec=http_timeout_sec)
    digest = hashlib.sha256(body).hexdigest()
    if expected_size is not None and len(body) != expected_size:
        raise HttpCheckError(
            f"size mismatch for {url_path}: got {len(body)} B, expected {expected_size} B"
        )
    if expected_sha256 is not None and digest != expected_sha256:
        raise HttpCheckError(
            f"SHA-256 mismatch for {url_path}: got {digest}, expected {expected_sha256}"
        )
    if expected_bytes is not None and body != expected_bytes:
        raise HttpCheckError(f"payload bytes mismatch for {url_path}")
    return len(body), digest, body


def wait_for_url(
    host: str,
    port: int,
    url_path: str,
    *,
    expected_size: int | None = None,
    expected_sha256: str | None = None,
    expected_bytes: bytes | None = None,
    timeout_sec: float = DEFAULT_TIMEOUT_SEC,
    interval_sec: float = DEFAULT_INTERVAL_SEC,
    stable_hits: int = DEFAULT_STABLE_HITS,
    stable_delay_sec: float = DEFAULT_STABLE_DELAY_SEC,
    http_timeout_sec: float = DEFAULT_HTTP_TIMEOUT_SEC,
    log_prefix: str = "[CHECK]",
) -> tuple[int, str, bytes]:
    """Poll until a URL passes anonymous HTTP/1.0 checks `stable_hits` times in a row."""
    if stable_hits < 1:
        raise ValueError("stable_hits must be >= 1")
    deadline = time.monotonic() + max(0.0, timeout_sec)
    attempt = 0
    consecutive = 0
    last_error = ""
    last_result: tuple[int, str, bytes] | None = None

    while True:
        attempt += 1
        try:
            last_result = verify_url_once(
                host,
                port,
                url_path,
                expected_size=expected_size,
                expected_sha256=expected_sha256,
                expected_bytes=expected_bytes,
                http_timeout_sec=http_timeout_sec,
            )
            consecutive += 1
            if consecutive >= stable_hits:
                size, digest, _ = last_result
                print(
                    f"{log_prefix} OK http://{host}:{port}{url_path} "
                    f"({size} B, sha256={digest[:16]}..., hits={consecutive}/{stable_hits})"
                )
                return last_result
            if stable_delay_sec > 0:
                time.sleep(min(stable_delay_sec, max(0.0, deadline - time.monotonic())))
            continue
        except HttpCheckError as exc:
            consecutive = 0
            last_error = str(exc)
            now = time.monotonic()
            remaining = deadline - now
            if remaining <= 0:
                raise HttpCheckError(
                    f"timed out verifying http://{host}:{port}{url_path} "
                    f"after {attempt} attempt(s): {last_error}"
                ) from exc
            wait_s = min(interval_sec, remaining)
            print(
                f"{log_prefix} waiting ({attempt}, {remaining:.0f}s left): {last_error}",
                flush=True,
            )
            if wait_s > 0:
                time.sleep(wait_s)


def load_feed(
    feed_dir: Path,
    *,
    targets: tuple[str, ...] = ("classic", "next"),
    expected_version: str = "",
    expect_host: str = "",
    expect_path: str = "",
    allow_version_mismatch: bool = False,
) -> list[TargetFeed]:
    """Read and cross-check staged manifests and payloads before any publish action."""
    if not feed_dir.is_dir():
        raise PublishError(f"feed directory does not exist: {feed_dir}")
    want_version = validate_version(expected_version) if expected_version else ""
    want_host = validate_host(expect_host) if expect_host else ""
    want_path = validate_url_path(expect_path) if expect_path else ""
    if want_path and not want_host:
        raise PublishError("--expect-path requires --expect-host")

    items: list[TargetFeed] = []
    seen_version: str | None = None
    for target in targets:
        manifest_name = MANIFEST_NAMES[target]
        manifest_path = feed_dir / manifest_name
        if not manifest_path.is_file():
            raise PublishError(f"missing staged manifest: {manifest_path}")
        manifest_bytes = manifest_path.read_bytes()
        version, entries = parse_manifest(manifest_bytes, target)
        if want_version and version != want_version:
            raise PublishError(
                f"{manifest_path} version {version!r} does not match expected {want_version!r}"
            )
        if seen_version is not None and version != seen_version:
            raise PublishError(
                f"feed targets disagree on version: {seen_version!r} vs {version!r}"
            )
        seen_version = version
        filename, size, digest = entries[0]
        file_path = feed_dir / version / filename
        if not file_path.is_file():
            raise PublishError(f"missing staged binary referenced by {manifest_name}: {file_path}")
        actual_size, actual_digest = sha256_file(file_path)
        if actual_size != size or actual_digest != digest:
            raise PublishError(
                f"staged binary mismatch for {file_path}: "
                f"got ({actual_size} B, {actual_digest}), manifest expects ({size} B, {digest})"
            )
        verify_binary_update_config(
            target,
            file_path,
            expect_host=want_host,
            expect_path=want_path,
            expect_version="" if (not want_host or allow_version_mismatch) else version,
        )
        items.append(
            TargetFeed(
                target=target,
                manifest_name=manifest_name,
                manifest_path=manifest_path,
                manifest_bytes=manifest_bytes,
                manifest_sha256=hashlib.sha256(manifest_bytes).hexdigest(),
                version=version,
                filename=filename,
                file_path=file_path,
                file_size=size,
                file_sha256=digest,
            )
        )
    if not items:
        raise PublishError("no targets selected")
    return items


def _run_git(args: list[str], *, cwd: Path | None = None) -> str:
    proc = subprocess.run(
        ["git", *args],
        cwd=str(cwd) if cwd is not None else None,
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        cmd = " ".join(["git", *args])
        detail = (proc.stderr or proc.stdout).strip()
        raise PublishError(f"command failed ({cmd}): {detail}")
    return proc.stdout.strip()


def _rmtree_readonly(path: Path) -> None:
    def _retry(func, target, _exc) -> None:
        try:
            os.chmod(target, stat.S_IWRITE)
        except OSError:
            pass
        func(target)

    if sys.version_info >= (3, 12):
        shutil.rmtree(path, onexc=_retry)
    else:
        shutil.rmtree(path, onerror=_retry)


def _prepare_checkout(repo_url: str, branch: str, work_dir: Path) -> Path:
    checkout = work_dir / "site"
    if checkout.exists():
        _rmtree_readonly(checkout)
    _run_git(["clone", "--branch", branch, "--single-branch", repo_url, str(checkout)])
    ci_file = checkout / ".gitlab-ci.yml"
    index_file = checkout / "public" / "index.html"
    if not ci_file.is_file():
        raise PublishError(f"target repo is missing .gitlab-ci.yml: {repo_url}")
    if not index_file.is_file() or index_file.stat().st_size == 0:
        raise PublishError(f"target repo is missing non-empty public/index.html: {repo_url}")
    return checkout


def _commit_if_changed(checkout: Path, rel_paths: list[str], message: str) -> bool:
    _run_git(["add", "--", *rel_paths], cwd=checkout)
    staged = _run_git(["diff", "--cached", "--name-only"], cwd=checkout)
    if not staged:
        return False
    _run_git(["commit", "-m", message], cwd=checkout)
    return True


def verify_live_feed(
    host: str,
    port: int,
    url_path: str,
    *,
    targets: tuple[str, ...] = ("classic", "next"),
    feed_items: list[TargetFeed] | None = None,
    expected_version: str = "",
    timeout_sec: float = DEFAULT_TIMEOUT_SEC,
    interval_sec: float = DEFAULT_INTERVAL_SEC,
    stable_hits: int = DEFAULT_STABLE_HITS,
    stable_delay_sec: float = DEFAULT_STABLE_DELAY_SEC,
    http_timeout_sec: float = DEFAULT_HTTP_TIMEOUT_SEC,
) -> list[tuple[str, int, str]]:
    """Verify live anonymous HTTP/1.0 manifests and their referenced binaries."""
    want_version = validate_version(expected_version) if expected_version else ""
    results: list[tuple[str, int, str]] = []

    if feed_items is not None:
        for item in feed_items:
            m_url = f"{url_path}/{item.manifest_name}"
            size, digest, body = wait_for_url(
                host,
                port,
                m_url,
                expected_size=len(item.manifest_bytes),
                expected_sha256=item.manifest_sha256,
                expected_bytes=item.manifest_bytes,
                timeout_sec=timeout_sec,
                interval_sec=interval_sec,
                stable_hits=stable_hits,
                stable_delay_sec=stable_delay_sec,
                http_timeout_sec=http_timeout_sec,
                log_prefix="[VERIFY-MANIFEST]",
            )
            parse_manifest(body, item.target)
            results.append((m_url, size, digest))

            f_url = f"{url_path}/{item.version}/{item.filename}"
            f_size, f_digest, _ = wait_for_url(
                host,
                port,
                f_url,
                expected_size=item.file_size,
                expected_sha256=item.file_sha256,
                timeout_sec=timeout_sec,
                interval_sec=interval_sec,
                stable_hits=stable_hits,
                stable_delay_sec=stable_delay_sec,
                http_timeout_sec=http_timeout_sec,
                log_prefix="[VERIFY-BIN]",
            )
            results.append((f_url, f_size, f_digest))
        return results

    seen_version: str | None = None
    for target in targets:
        manifest_name = MANIFEST_NAMES[target]
        m_url = f"{url_path}/{manifest_name}"
        size, digest, body = wait_for_url(
            host,
            port,
            m_url,
            timeout_sec=timeout_sec,
            interval_sec=interval_sec,
            stable_hits=stable_hits,
            stable_delay_sec=stable_delay_sec,
            http_timeout_sec=http_timeout_sec,
            log_prefix="[VERIFY-MANIFEST]",
        )
        version, entries = parse_manifest(body, target)
        if want_version and version != want_version:
            raise PublishError(
                f"live {m_url} reports version {version!r}, expected {want_version!r}"
            )
        if seen_version is not None and version != seen_version:
            raise PublishError(f"live manifests disagree on version: {seen_version!r} vs {version!r}")
        seen_version = version
        results.append((m_url, size, digest))

        filename, exp_size, exp_sha = entries[0]
        f_url = f"{url_path}/{version}/{filename}"
        f_size, f_digest, _ = wait_for_url(
            host,
            port,
            f_url,
            expected_size=exp_size,
            expected_sha256=exp_sha,
            timeout_sec=timeout_sec,
            interval_sec=interval_sec,
            stable_hits=stable_hits,
            stable_delay_sec=stable_delay_sec,
            http_timeout_sec=http_timeout_sec,
            log_prefix="[VERIFY-BIN]",
        )
        results.append((f_url, f_size, f_digest))
    return results


def publish_two_phase(
    items: list[TargetFeed],
    *,
    repo_url: str,
    branch: str,
    site_subdir: str,
    host: str,
    port: int,
    url_path: str,
    push: bool,
    work_dir: Path | None = None,
    timeout_sec: float = DEFAULT_TIMEOUT_SEC,
    interval_sec: float = DEFAULT_INTERVAL_SEC,
    stable_hits: int = DEFAULT_STABLE_HITS,
    stable_delay_sec: float = DEFAULT_STABLE_DELAY_SEC,
    http_timeout_sec: float = DEFAULT_HTTP_TIMEOUT_SEC,
) -> dict[str, object]:
    """Run two-phase GitLab publish (binaries first + verify, then manifests + verify)."""
    version = items[0].version
    temp_ctx = tempfile.TemporaryDirectory(prefix="shatranj-gitlab-pub-") if work_dir is None else None
    try:
        base_work = Path(temp_ctx.name) if temp_ctx is not None else work_dir
        assert base_work is not None
        base_work.mkdir(parents=True, exist_ok=True)
        checkout = _prepare_checkout(repo_url, branch, base_work)
        site_dir = checkout / site_subdir

        # Phase 1: stage versioned binaries ONLY.
        phase1_rels: list[str] = []
        for item in items:
            dst = site_dir / item.version / item.filename
            atomic_copy_file(item.file_path, dst)
            phase1_rels.append(dst.relative_to(checkout).as_posix())
        phase1_committed = _commit_if_changed(
            checkout,
            phase1_rels,
            f"Stage Shatranj {version} update binaries",
        )
        phase1_sha = _run_git(["rev-parse", "--short", "HEAD"], cwd=checkout)

        if push:
            if phase1_committed:
                print(f"[PHASE 1] pushing binaries commit {phase1_sha} to {repo_url} ({branch})...")
                _run_git(["push", "origin", branch], cwd=checkout)
            else:
                print(f"[PHASE 1] binaries for {version} already present in {branch}; verifying live URLs...")
            for item in items:
                f_url = f"{url_path}/{item.version}/{item.filename}"
                wait_for_url(
                    host,
                    port,
                    f_url,
                    expected_size=item.file_size,
                    expected_sha256=item.file_sha256,
                    timeout_sec=timeout_sec,
                    interval_sec=interval_sec,
                    stable_hits=stable_hits,
                    stable_delay_sec=stable_delay_sec,
                    http_timeout_sec=http_timeout_sec,
                    log_prefix="[PHASE 1]",
                )
        else:
            print(f"[DRY-RUN] Phase 1 commit prepared locally ({phase1_sha}): {phase1_rels}")

        # Phase 2: stage manifests ONLY after Phase 1 binaries are live and verified.
        phase2_rels: list[str] = []
        for item in items:
            dst = site_dir / item.manifest_name
            atomic_copy_file(item.manifest_path, dst)
            phase2_rels.append(dst.relative_to(checkout).as_posix())
        phase2_committed = _commit_if_changed(
            checkout,
            phase2_rels,
            f"Publish Shatranj {version} update manifests",
        )
        phase2_sha = _run_git(["rev-parse", "--short", "HEAD"], cwd=checkout)

        verified_urls: list[tuple[str, int, str]] = []
        if push:
            if phase2_committed:
                print(f"[PHASE 2] pushing manifests commit {phase2_sha} to {repo_url} ({branch})...")
                _run_git(["push", "origin", branch], cwd=checkout)
            else:
                print(f"[PHASE 2] manifests for {version} already up to date; verifying live feed...")
            verified_urls = verify_live_feed(
                host,
                port,
                url_path,
                feed_items=items,
                timeout_sec=timeout_sec,
                interval_sec=interval_sec,
                stable_hits=stable_hits,
                stable_delay_sec=stable_delay_sec,
                http_timeout_sec=http_timeout_sec,
            )
            print(f"[OK] Shatranj {version} live and verified on http://{host}:{port}{url_path}")
        else:
            print(f"[DRY-RUN] Phase 2 commit prepared locally ({phase2_sha}): {phase2_rels}")
            print("[DRY-RUN] Remote untouched. Re-run with --push to publish.")

        return {
            "version": version,
            "pushed": push,
            "phase1_committed": phase1_committed,
            "phase1_sha": phase1_sha,
            "phase2_committed": phase2_committed,
            "phase2_sha": phase2_sha,
            "verified": verified_urls,
        }
    finally:
        if temp_ctx is not None:
            temp_ctx.cleanup()


def _parse_targets(raw: str) -> tuple[str, ...]:
    parts = tuple(p.strip().lower() for p in raw.split(",") if p.strip())
    if not parts or any(p not in MANIFEST_NAMES for p in parts):
        raise ValueError(f"invalid --targets {raw!r} (expected comma-separated classic,next)")
    return tuple(dict.fromkeys(parts))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--feed-dir", type=Path,
                        help="directory produced by tools/build_update_feed.py")
    parser.add_argument("--version", default="", help="expected release version X.Y or X.Y.Z")
    parser.add_argument("--targets", default="classic,next",
                        help="comma-separated targets to publish/verify (default: classic,next)")
    parser.add_argument("--repo-url", default=DEFAULT_REPO_URL)
    parser.add_argument("--branch", default=DEFAULT_BRANCH)
    parser.add_argument("--site-subdir", default=DEFAULT_SITE_SUBDIR)
    parser.add_argument("--host", default=DEFAULT_HOST)
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    parser.add_argument("--url-path", default=DEFAULT_URL_PATH)
    parser.add_argument("--expect-host", default="",
                        help="verify staged binaries embed this UPDATE_HOST before publishing")
    parser.add_argument("--expect-path", default="",
                        help="verify staged binaries embed this UPDATE_PATH before publishing")
    parser.add_argument("--allow-version-mismatch", action="store_true",
                        help="allow embedded binary VERSION to differ from manifest version")
    parser.add_argument("--work-dir", type=Path,
                        help="optional working directory for git clone (default: temporary dir)")
    parser.add_argument("--timeout-sec", type=float, default=DEFAULT_TIMEOUT_SEC)
    parser.add_argument("--interval-sec", type=float, default=DEFAULT_INTERVAL_SEC)
    parser.add_argument("--stable-hits", type=int, default=DEFAULT_STABLE_HITS)
    parser.add_argument("--stable-delay-sec", type=float, default=DEFAULT_STABLE_DELAY_SEC)
    parser.add_argument("--http-timeout-sec", type=float, default=DEFAULT_HTTP_TIMEOUT_SEC)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--push", action="store_true",
                      help="actually push Phase 1 binaries and Phase 2 manifests to GitLab")
    mode.add_argument("--verify-only", action="store_true",
                      help="skip git and verify live HTTP/1.0 endpoints only")
    args = parser.parse_args(argv)

    try:
        targets = _parse_targets(args.targets)
        host = validate_host(args.host)
        url_path = validate_url_path(args.url_path)
        if not 1 <= args.port <= 65535:
            raise ValueError(f"invalid --port: {args.port}")
        if args.verify_only:
            feed_items = (
                load_feed(
                    args.feed_dir,
                    targets=targets,
                    expected_version=args.version,
                    expect_host=args.expect_host,
                    expect_path=args.expect_path,
                    allow_version_mismatch=args.allow_version_mismatch,
                )
                if args.feed_dir is not None
                else None
            )
            verify_live_feed(
                host,
                args.port,
                url_path,
                targets=targets,
                feed_items=feed_items,
                expected_version=args.version,
                timeout_sec=args.timeout_sec,
                interval_sec=args.interval_sec,
                stable_hits=args.stable_hits,
                stable_delay_sec=args.stable_delay_sec,
                http_timeout_sec=args.http_timeout_sec,
            )
            print(f"[OK] Verified live feed at http://{host}:{args.port}{url_path}")
            return 0

        if args.feed_dir is None:
            raise PublishError("--feed-dir is required unless --verify-only is used")
        feed_items = load_feed(
            args.feed_dir,
            targets=targets,
            expected_version=args.version,
            expect_host=args.expect_host,
            expect_path=args.expect_path,
            allow_version_mismatch=args.allow_version_mismatch,
        )
        publish_two_phase(
            feed_items,
            repo_url=args.repo_url,
            branch=args.branch,
            site_subdir=args.site_subdir,
            host=host,
            port=args.port,
            url_path=url_path,
            push=args.push,
            work_dir=args.work_dir,
            timeout_sec=args.timeout_sec,
            interval_sec=args.interval_sec,
            stable_hits=args.stable_hits,
            stable_delay_sec=args.stable_delay_sec,
            http_timeout_sec=args.http_timeout_sec,
        )
    except (OSError, ValueError, PublishError) as exc:
        print(f"[ERR] {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
