#!/usr/bin/env python3
"""Per-overlay SpectraNext XFS aggregates (tools/gen_xfs_overlay_adapters.py)."""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))

from build_overlays import SPXN_XFS_LOCAL_SYMBOLS, overlay_specs  # noqa: E402
from gen_overlay_defs import PORT_OPTIONAL_SYMBOLS  # noqa: E402
from gen_xfs_overlay_adapters import (  # noqa: E402
    OVERLAY_ENTRIES,
    RESIDENT,
    Driver,
    overlay_adapter_path,
    write_adapters,
)

# A driver in the real layout: mkdir falls through into mkdir_selected in the
# aggregate (its EXTERN names it), fwrite reaches io_fail only by a jump, and
# the resident loader already has the opens, fclose and select_slot0.
MEMBERS = {
    "fopen": "_esx_fopen:\nPUBLIC _esx_fopen\n    jp xfs_open\n",
    "fopen_write_trunc": ("_esx_fopen_write_trunc:\nPUBLIC _esx_fopen_write_trunc\n"
                          "    ld a, 2\n"),
    "open": ("IFNDEF SPXN_AGGREGATE\nEXTERN xfs_open_selected\nENDIF\n"
             "xfs_open:\n    call xfs_select_slot0\n"),
    "open_selected": "xfs_open_selected:\n    ret\n",
    "fread": "_esx_fread:\nPUBLIC _esx_fread\n    ret\n",
    "fwrite": "_esx_fwrite:\nPUBLIC _esx_fwrite\n    jr nz, xfs_io_fail ; write\n    ret\n",
    "fclose": "_esx_fclose:\nPUBLIC _esx_fclose\n    jr nz, xfs_io_fail ; close\n    ret\n",
    "io_fail": "xfs_io_fail:\n    ret\n",
    "mkdir": ("_esx_mkdir:\nPUBLIC _esx_mkdir\nIFNDEF SPXN_AGGREGATE\n"
              "EXTERN xfs_mkdir_selected\nENDIF\n    call xfs_select_slot0\n"),
    "mkdir_selected": "xfs_mkdir_selected:\n    ret\n",
    "opendir": "_esx_opendir:\nPUBLIC _esx_opendir\n    call _esx_fclose\n    ret\n",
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
        assert driver.members_for(("_esx_mkdir", "_esx_fwrite")) == [
            "fwrite", "io_fail", "mkdir", "mkdir_selected", "bindings"]


def test_resident_members_stay_out() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        driver = Driver(fake_driver(Path(tmp)))
        assert driver.members_for(("_esx_fopen", "_esx_fread", "_esx_fclose",
                                   "_esx_opendir")) == ["opendir", "bindings"]
        text = driver.aggregate("X", ("_esx_fopen", "_esx_fclose", "_esx_opendir"))
        assert "EXTERN _esx_fclose\n" in text and "xfs_open" not in text
        lines = driver.aggregate("X", ("_esx_fopen_write_trunc",)).splitlines()
        assert "EXTERN xfs_open" in lines
        at = next(i for i, line in enumerate(lines) if "/fopen_write_trunc.asm" in line)
        assert lines[at + 1] == "    jp xfs_open"


def test_resident_has_every_name() -> None:
    text = (ROOT / "asm/esxdos/xfs_loader_spectranext.asm").read_text(encoding="utf-8")
    for name in RESIDENT:
        assert f"\nPUBLIC {name}\n" in text and f"\n{name}:\n" in text, name
        assert name in PORT_OPTIONAL_SYMBOLS and name not in SPXN_XFS_LOCAL_SYMBOLS, name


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
        for name in ("fcreate", "fopen_update", "funlink",
                     "frename", "commit", "fseek", "fseek_end", "readdir"):
            label = "_spxn_xfs_fseek" if name == "fseek" else f"_esx_{name}"
            (lib / f"{name}.asm").write_text(f"{label}:\n    ret\n", encoding="utf-8")
        adapter.write_text(adapter.read_text(encoding="utf-8") + "".join(
            f'INCLUDE "../lib/xfs_compat/{name}.asm"\n'
            for name in ("fcreate", "fopen_update", "funlink", "frename", "commit",
                         "fseek", "fseek_end", "readdir")), encoding="utf-8")
        output = root / "build" / "xfs_compat.asm"
        written = write_adapters(adapter, output)
        assert output.read_text(encoding="utf-8").startswith(
            f'INCLUDE "{adapter.resolve().as_posix()}"')
        assert len(written) == 1 + len(OVERLAY_ENTRIES)
        fileui = overlay_adapter_path(output, "FILEUI")
        text = fileui.read_text(encoding="utf-8")
        assert "/fopen.asm" not in text and "/opendir.asm" in text
        review = overlay_adapter_path(output, "REVIEW_IO").read_text(encoding="utf-8")
        for member in ("fwrite", "fcreate", "fopen_update", "funlink"):
            assert f"/{member}.asm" in review
        for member in ("fopen", "fread", "fclose", "select_slot0"):
            assert f"/{member}.asm" not in review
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
        test_resident_members_stay_out,
        test_resident_has_every_name,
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
