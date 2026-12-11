#!/usr/bin/env python3
"""Package existing Spectrum build artifacts and their required notices as a ZIP."""

from __future__ import annotations

import argparse
import tempfile
import zipfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
ARTIFACTS = {
    "classic": ("SHATRANJ.tap", "SHATRANJ.OVL", "SHATRANJ.DAT"),
    "next": ("SHATRANJ.nex",),
    "spectranext": ("SHATRANJ.tap", "SHATRANJ.OVL", "SHATRANJ.DAT"),
}
REQUIRED_LICENSES = (
    "CC-BY-4.0.txt",
    "CC-BY-NC-SA-4.0.txt",
    "GPL-3.0.txt",
    "Qt-LGPL-3.0.txt",
)
LICHESS_LICENSE = "LICENSE.lichess-AGPL-3.0.txt"


def package_release(target: str, artifacts_dir: Path, output: Path,
                    root: Path = ROOT) -> None:
    files = {name: artifacts_dir / name for name in ARTIFACTS[target]}
    files.update({name: root / name for name in ("LICENSE", "THIRD_PARTY_NOTICES.md")})
    files.update({f"licenses/{name}": root / "licenses" / name
                  for name in REQUIRED_LICENSES})
    files.update({path.relative_to(root).as_posix(): path
                  for path in sorted((root / "licenses").rglob("*")) if path.is_file()})
    files[f"licenses/{LICHESS_LICENSE}"] = root / "assets" / "lichess" / LICHESS_LICENSE
    files["licenses/UartZX-MIT.txt"] = root / "asm/vendor/uartzx/LICENSE"
    for source in files.values():
        if not source.is_file():
            raise FileNotFoundError(f"required package input is missing: {source}")
        if source.resolve() == output.resolve():
            raise ValueError(f"output would overwrite a package input: {source}")

    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(prefix=f".{output.name}.", suffix=".tmp",
                                     dir=output.parent, delete=False) as temporary:
        staging = Path(temporary.name)
    try:
        with zipfile.ZipFile(staging, "w", compression=zipfile.ZIP_DEFLATED,
                             strict_timestamps=False) as archive:
            for name, source in files.items():
                archive.write(source, name)
        staging.replace(output)
    finally:
        staging.unlink(missing_ok=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--target", choices=ARTIFACTS, required=True)
    parser.add_argument("--artifacts-dir", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True,
                        help="destination ZIP path, including the release version")
    args = parser.parse_args()
    try:
        package_release(args.target, args.artifacts_dir, args.output)
    except (OSError, ValueError) as error:
        parser.exit(1, f"[ERR] {error}\n")
    print(f"[OK] {args.target} release package: {args.output}")


if __name__ == "__main__":
    main()
