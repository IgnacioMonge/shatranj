#!/usr/bin/env python3
"""Per-overlay SpectraNext XFS aggregates (tools/gen_xfs_overlay_adapters.py)."""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))

from build_overlays import overlay_specs  # noqa: E402
from gen_xfs_overlay_adapters import (  # noqa: E402
    OVERLAY_ENTRIES,
    Driver,
    overlay_adapter_path,
    write_adapters,
)

# A driver in the real layout: open falls through into open_selected in the
# aggregate (its EXTERN names it), fclose reaches io_fail only by a jump.
MEMBERS = {
    "fopen": "_esx_fopen:\nPUBLIC _esx_fopen\n    jp xfs_open\n",
    "open": ("IFNDEF SPXN_AGGREGATE\nEXTERN xfs_open_selected\nENDIF\n"
             "xfs_open:\n    call xfs_select_slot0\n"),
    "open_selected": "xfs_open_selected:\n    ret\n",
    "fread": "_esx_fread:\nPUBLIC _esx_fread\n    ret\n",
    "fclose": "_esx_fclose:\nPUBLIC _esx_fclose\n    jr nz, xfs_io_fail ; close\n    ret\n",
    "io_fail": "xfs_io_fail:\n    ret\n",
    "opendir": "_esx_opendir:\nPUBLIC _esx_opendir\n    ret\n",
    "select_slot0": "xfs_select_slot0:\n    ret\n",
    "bindings": "PUBLIC _esx_handle\n",
}


def fake_driver(root: Path) -> Path:
    lib = root / "lib" / "xfs_compat"
    lib.mkdir(parents=True)
    (lib / "common.inc").write_text("defc _esx_handle = $5B50\n", encoding="utf-8")
    for name, body in MEMBERS.items():
        (lib / f"{name}.asm").write_text(body, encoding="utf-8")
    adapter = root / "adapters" / "xfs_compat.asm"
    adapter.parent.mkdir()
    adapter.write_text(
        'INCLUDE "../lib/xfs_compat/common.inc"\n'
        + "".join(f'INCLUDE "../lib/xfs_compat/{name}.asm"\n' for name in MEMBERS),
        encoding="utf-8",
    )
    return adapter


def test_closure_keeps_driver_order_and_fallthrough() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        driver = Driver(fake_driver(Path(tmp)))
        assert driver.members_for(("_esx_fopen",)) == [
            "fopen", "open", "open_selected", "select_slot0", "bindings"]
        assert driver.members_for(("_esx_fclose", "_esx_opendir")) == [
            "fclose", "io_fail", "opendir", "bindings"]


def test_unknown_entry_fails() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        driver = Driver(fake_driver(Path(tmp)))
        try:
            driver.members_for(("_esx_frename",))
        except SystemExit as exc:
            assert "_esx_frename" in str(exc)
        else:
            raise AssertionError("an entry no member defines must fail")


def test_write_adapters_keeps_whole_adapter_and_skips_unchanged() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        adapter = fake_driver(root / "driver")
        lib = root / "driver" / "lib" / "xfs_compat"
        (lib / "fwrite.asm").write_text("_esx_fwrite:\n    ret\n", encoding="utf-8")
        for name in ("fcreate", "fopen_update", "fopen_write_trunc", "funlink",
                     "frename", "mkdir", "commit", "fseek", "fseek_end", "readdir"):
            label = "_spxn_xfs_fseek" if name == "fseek" else f"_esx_{name}"
            (lib / f"{name}.asm").write_text(f"{label}:\n    ret\n", encoding="utf-8")
        adapter.write_text(adapter.read_text(encoding="utf-8") + "".join(
            f'INCLUDE "../lib/xfs_compat/{name}.asm"\n'
            for name in ("fwrite", "fcreate", "fopen_update", "fopen_write_trunc",
                         "funlink", "frename", "mkdir", "commit", "fseek",
                         "fseek_end", "readdir")), encoding="utf-8")
        output = root / "build" / "xfs_compat.asm"
        written = write_adapters(adapter, output)
        assert output.read_text(encoding="utf-8").startswith(
            f'INCLUDE "{adapter.resolve().as_posix()}"')
        assert len(written) == 1 + len(OVERLAY_ENTRIES)
        fileui = overlay_adapter_path(output, "FILEUI")
        text = fileui.read_text(encoding="utf-8")
        assert "/fopen.asm" in text and "/opendir.asm" in text
        review = overlay_adapter_path(output, "REVIEW_IO").read_text(encoding="utf-8")
        for member in ("fopen", "fread", "fwrite", "fclose", "fcreate", "fopen_update", "funlink"):
            assert f"/{member}.asm" in review
        for member in ("opendir", "readdir", "frename", "commit"):
            assert f"/{member}.asm" in text and f"/{member}.asm" not in review
        assert text.index("/common.inc") < text.index("defc SPXN_AGGREGATE=1")
        stamp = fileui.stat().st_mtime_ns
        write_adapters(adapter, output)
        assert fileui.stat().st_mtime_ns == stamp


def test_spectranext_overlays_link_their_own_aggregate() -> None:
    env = {
        "EDIT_BUF_OVL": "asm/overlay/edit/edit_buf.asm",
        "ZX_OVL_CFLAGS": "-DNETCHESSZX_SPECTRANEXT",
        "ATLAS_EXTRA": "TIME RECOVERY REVIEW_IO REVIEW STUDY REVIEW_PGN "
                       "PGN_TEXT PGN_TAG PGN_SAN",
        "JOURNAL_HOOK": "1",
        "STJ_SAVELOAD": "1",
        "SPXN_ATOMIC_SRC": "/driver/spxf_replace.asm",
        "SPXN_XFS_OVERLAY_ASM": "/build/xfs_compat.asm",
    }
    linked = {}
    for spec in overlay_specs(env):
        adapters = [path for path in spec.asm if path.startswith("/build/xfs_compat")]
        if adapters:
            linked[spec.name] = adapters
    assert linked == {name: [f"/build/xfs_compat_{name.lower()}.asm"]
                      for name in OVERLAY_ENTRIES}, linked


def main() -> int:
    tests = [
        test_closure_keeps_driver_order_and_fallthrough,
        test_unknown_entry_fails,
        test_write_adapters_keeps_whole_adapter_and_skips_unchanged,
        test_spectranext_overlays_link_their_own_aggregate,
    ]
    for test in tests:
        test()
        print(f"[OK] {test.__name__}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
