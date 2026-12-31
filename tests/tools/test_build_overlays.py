#!/usr/bin/env python3
"""Focused tests for incremental overlay assembly and overlay-size checks."""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))

from build_overlays import (  # noqa: E402
    BLOCK_SIZE,
    BUILDER_PATH,
    OverlaySpec,
    deps_changed,
    filter_local_symbols,
    is_stale,
    normalize_overlay_name,
    overlay_block_size,
    overlay_size_limit,
    overlay_specs,
    require_map_current_for_size_check,
    require_slot_matches_block_size,
    size_check_lines,
    spec_inputs,
    spectrum_headers,
    write_deps,
)
from gen_overlay_atlas import (  # noqa: E402
    COMPUTER_HOT,
    COMPUTER_IDLE,
    COMPUTER_PAGES,
    CX12_BORROW_COUNT,
    CX12_BORROW_FIRST,
    CX12_CACHE_PAGE,
    CX12_RELAC_RESERVE,
    FINGERPRINT_OFFSET,
    HEADER_LEN,
    MAX_PAGES,
    ORDER,
    PAGE_SIZE,
    build_paged_header,
    cx12_borrow_table,
    pack_pages,
    page_lengths,
    paged_image,
    paged_overlay_path,
    place_overlays,
    select_relac_page,
    with_tail,
    write_spxn_table,
)
from gen_overlay_defs import EDITOR_PRIVATE_SYMBOLS, SETUP_PRIVATE_SYMBOLS  # noqa: E402
import build_overlays  # noqa: E402
from check_overlay_entry_abi import (  # noqa: E402
    check_spectranext_interrupts,
    parse_entry_table,
)


CLASSIC_ENV = {
    "EDIT_BUF_OVL": "asm/overlay/edit/edit_buf.asm",
    "ESX_COMMON_ASM": "asm/esxdos/esx_fileio_spectalk.asm",
    "ESX_FILEUI_ASM": "asm/esxdos/esx_fileui.asm",
    "ESX_SAVELOAD_ASM": "asm/esxdos/esx_saveload.asm",
}

STUDY_OVERLAYS = ("REVIEW_IO", "REVIEW", "STUDY", "REVIEW_PGN",
                  "PGN_TEXT", "PGN_TAG", "PGN_SAN", "REVIEW_FILES")


def test_study_specs_are_opt_in_and_preserve_existing_order() -> None:
    for flags, prefix in (("", "JOURNAL RECOVERY"),
                          ("-DNETCHESSZX_NEXT -DNETCHESSZX_NEXT_BANKING", "RECOVERY")):
        env = {**CLASSIC_ENV, "ZX_OVL_CFLAGS": flags, "ATLAS_EXTRA": prefix}
        baseline = overlay_specs(env)
        enabled = overlay_specs({**env, "ATLAS_EXTRA": prefix + " " +
                                 " ".join(reversed(STUDY_OVERLAYS)) + " PGN_TEXT"})
        assert enabled[:len(baseline)] == baseline
        assert tuple(spec.name for spec in enabled[len(baseline):]) == STUDY_OVERLAYS
        assert {spec.name for spec in enabled if spec.link_libc} == set(STUDY_OVERLAYS) | {"BOARD"}
        for name in STUDY_OVERLAYS:
            selected = overlay_specs({**env, "ATLAS_EXTRA": prefix + " " + name})
            assert selected[:-1] == baseline
            assert selected[-1].name == name


def test_study_native_flags_do_not_leak_to_other_sources() -> None:
    specs = overlay_specs({**CLASSIC_ENV, "ATLAS_EXTRA": " ".join(STUDY_OVERLAYS)})
    scoped = {(spec.name, source, flag) for spec in specs
              for source, flags in spec.c_sources for flag in flags
              if flag in {"-DNETCHESSZX_PGN_LEX_ONLY",
                          "-DNETCHESSZX_JOURNAL_CRC_ONLY"}}
    assert scoped == {
        ("PGN_TEXT", "src/common/chess/pgn.c", "-DNETCHESSZX_PGN_LEX_ONLY"),
        ("REVIEW", "src/common/savegame/journal.c", "-DNETCHESSZX_JOURNAL_CRC_ONLY"),
    }


def test_study_common_headers_and_private_tokens_invalidate_overlays() -> None:
    specs = {spec.name: spec for spec in overlay_specs(
        {**CLASSIC_ENV, "ATLAS_EXTRA": " ".join(STUDY_OVERLAYS)})}
    headers = {ROOT / "src/common/chess/pgn.h", ROOT / "src/common/savegame/review.h",
               ROOT / "src/spectrum/study/study.h", ROOT / "src/spectrum/study/pgn.h"}
    for name in STUDY_OVERLAYS:
        assert headers <= _resolved_inputs(specs[name]), name
    private = ROOT / "src/common/chess/pgn_tokens.inc"
    for name in ("PGN_TEXT", "PGN_TAG"):
        assert private in _resolved_inputs(specs[name]), name
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            header, tokens, output = root / "pgn.h", root / "pgn_tokens.inc", root / "page.OVL"
            header.write_bytes((ROOT / "src/common/chess/pgn.h").read_bytes())
            tokens.write_bytes(private.read_bytes())
            output.write_bytes(b"page")
            spec = replace(specs[name], extra_inputs=(str(tokens),))
            inputs = spec_inputs(spec, ROOT / "tools/gen_overlay_defs.py", None, headers=[header])
            inputs = [path if path.is_absolute() else ROOT / path for path in inputs]
            timestamp = int(max(path.stat().st_mtime for path in inputs)) + 10
            for path in (header, tokens, output):
                os.utime(path, (timestamp, timestamp))
            assert not is_stale(output, inputs), name
            for changed in (header, tokens):
                os.utime(changed, (timestamp + 1, timestamp + 1))
                assert is_stale(output, inputs), (name, changed.name)
                os.utime(changed, (timestamp, timestamp))


def test_study_entry_tables_keep_their_public_order_and_counts() -> None:
    expected = {
        "BOARD": ["_board_apply_ovl_entry", "_board_snapshot_save_ovl_entry",
                  "_board_snapshot_restore_ovl_entry", "_board_undo_restore_ovl_entry",
                  "_board_review_notes_ovl_entry"],
        "REVIEW_IO": ["_review_io_ovl_entry"],
        "REVIEW": ["_review_step_ovl_entry"],
        "STUDY": ["_study_step_ovl_entry"],
        "REVIEW_PGN": ["_review_pgn_step_ovl_entry"],
        "PGN_TEXT": ["_pgn_feed_ovl_entry", "_storage_prepare_ovl_entry",
                     "_storage_publish_ovl_entry", "_storage_repair_ovl_entry"],
        "PGN_TAG": ["_pgn_tag_ovl_entry", "_pgn_init_ovl_entry", "_pgn_finish_ovl_entry"],
        "PGN_SAN": ["_pgn_parse_san_ovl_entry"],
        "REVIEW_FILES": ["_review_files_render_ovl_entry", "_review_files_pick_ovl_entry"],
    }
    for spec in overlay_specs({**CLASSIC_ENV, "ATLAS_EXTRA": " ".join(STUDY_OVERLAYS)}):
        if spec.name in expected:
            entries = expected[spec.name]
            assert parse_entry_table(ROOT / spec.asm[0]) == (len(entries), entries), spec.name


def test_libc_link_is_opt_in_and_uses_the_selected_abi_without_a_crt() -> None:
    for libc, clib in ((False, "sdcc_iy"), (True, "sdcc_iy"), (True, "sdcc_ix")):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            defs = root / "overlay_defs.asm"
            defs.write_text("; no resident imports\n", encoding="ascii")
            commands = []

            def assemble(_assembler, work, source):
                obj = work / (source.stem + ".o")
                obj.write_bytes(b"object")
                return obj

            def run(command, cwd=None):
                commands.append(command)
                if "-o" in command:
                    output = Path(command[command.index("-o") + 1])
                    assert cwd == root / "ovl" / "PROBE"  # Never a shared zcc_opt.def.
                else:
                    work = Path(next(arg[3:] for arg in command if arg.startswith("-O=")))
                    output = work / next(arg[3:] for arg in command if arg.startswith("-o="))
                output.write_bytes(b"\xc9")

            with patch.object(build_overlays, "assemble_asm", assemble), \
                    patch.object(build_overlays, "run_cmd", run):
                output = build_overlays.build_one_overlay(
                    OverlaySpec("PROBE", (), (), link_libc=libc),
                    env={"ZX_Z80ASM": "assembler", "ZCC": "compiler",
                         "ZX_OVL_CFLAGS": f"-clib={clib}"},
                    build_dir=root, zx_name="TEST", overlay_defs=defs,
                    slot=0x6800, size_limit=2048, force=True, headers=[])
            assert output.read_bytes() == b"\xc9"
            assert len(commands) == 1
            command = commands[0]
            if libc:
                assert command[:7] == ["compiler", "+zx", "-vn", f"-clib={clib}",
                                       "--no-crt", "-m", "-Cl-r0x6800"]
                assert str(defs) not in command  # Link the assembled, filtered imports.
                assert any(arg.endswith("overlay_defs_local.o") for arg in command)
            else:
                assert command[0] == "assembler"
                assert "--no-crt" not in command and "+zx" not in command


def test_classic_specs_match_atlas_order() -> None:
    names = [spec.name for spec in overlay_specs({**CLASSIC_ENV, "ATLAS_EXTRA": "JOURNAL RECOVERY"})]
    assert names == list(ORDER) + ["JOURNAL", "RECOVERY"]
    assert "TIME" not in names
    assert [spec.name for spec in overlay_specs(CLASSIC_ENV)] == list(ORDER)
    time_config = next(spec for spec in overlay_specs(CLASSIC_ENV)
                       if spec.name == "TIME_CONFIG")
    assert "asm/session/identity_setup.inc" in time_config.extra_inputs


def test_next_menu_tracks_its_visual_data_only_on_next() -> None:
    for flags, expected in (("", ()), ("-DNETCHESSZX_NEXT -DNETCHESSZX_NEXT_BANKING", (
        "assets/next/theme_constants.asm", "assets/next/piece_set_menu.asm"
    ))):
        specs = overlay_specs({**CLASSIC_ENV, "ZX_OVL_CFLAGS": flags})
        menu = next(spec for spec in specs if spec.name == "MENU_CONFIG")
        assert tuple(p for p in menu.extra_inputs if p.startswith("assets/next/")) == expected
        assert "build/ui_layout.inc" in menu.extra_inputs
        family = "next" if flags else "zx"
        assert f"src/spectrum/ui/layout_{family}.h" in menu.extra_inputs


def test_next_flow_is_cold_and_next_only() -> None:
    for flags in ("", "-DNETCHESSZX_NEXT", "-DNETCHESSZX_SPECTRANEXT"):
        for spec in overlay_specs({**CLASSIC_ENV, "ZX_OVL_CFLAGS": flags}):
            expected = flags == "-DNETCHESSZX_NEXT" and spec.name in ("DIRECT", "MQTT_CONNECT")
            assert ("asm/uart/next_flow.asm" in spec.asm) == expected
            assert ("asm/vendor/uartzx/src/next_flow.inc" in spec.extra_inputs) == expected


def test_next_mqtt_stream_inputs_and_resident_builder_exports() -> None:
    from gen_overlay_defs import REQUIRED_SYMBOLS

    helper = "_netchesszx_asm_mqtt_strlen8"
    stream_inputs = {"src/spectrum/transport/esp_prompt.inc",
                     "src/spectrum/transport/mqtt_stream_mode.inc"}
    for flags, marker in (("", ""), ("-DNETCHESSZX_NEXT", "next_extension_restore"),
                          ("-DNETCHESSZX_SPECTRANEXT", "_spxn_detect")):
        specs = {spec.name: spec for spec in overlay_specs({**CLASSIC_ENV, "ZX_OVL_CFLAGS": flags})}
        connect = specs["MQTT_CONNECT"]
        for spec in (connect, specs["MQTT_TX"]):
            assert "src/spectrum/transport/mqtt_build.inc" in spec.extra_inputs
        assert stream_inputs <= set(connect.extra_inputs)
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "resident.map"
            publish = "_spectrum_mqtt_publish"
            resident = [*REQUIRED_SYMBOLS, helper]
            if marker == "next_extension_restore":
                resident.append(publish)
            source.write_text("".join(
                f"{name} = $7000 ; test\n"
                for name in [*resident, *([marker] if marker else [])]
            ), encoding="utf-8")
            result = subprocess.run(
                [sys.executable, str(ROOT / "tools/gen_overlay_defs.py"), str(source)],
                text=True, capture_output=True, check=True,
            )
            assert f"PUBLIC {helper}\n" in result.stdout
            assert (f"PUBLIC {publish}\n" in result.stdout) == (publish in resident)


def test_overlay_inputs_invalidate_firmware_artifacts() -> None:
    inputs = {"asm/chess/capture_stats.inc", "asm/chess/capture_stats_layout.inc",
              "asm/chess/capture_stats_render.inc", "asm/overlay/about/game_stats_render.asm",
              "asm/overlay/saveload/game_stats.asm",
              "src/spectrum/overlay/review_notes_ovl.c",
              "src/spectrum/overlay/review_info_ovl.c"}
    targets = {"ZX_OVL": "probe.OVL", "OVL_ATLAS_TABLE": "probe_atlas.asm",
               "ZX_NEX": "probe.nex"}
    # Query the actual artifact prerequisites using a no-op goal.
    make_db = subprocess.check_output(
        ["make", "-pn", "-f", "Makefile", "-f", "-",
         *(f"{key}={value}" for key, value in targets.items()), "probe-deps"],
        cwd=ROOT, text=True, input=".PHONY: probe-deps\nprobe-deps:\n",
    )
    for target in targets.values():
        rule = next(line for line in make_db.splitlines() if line.startswith(f"{target}:"))
        missing = inputs - set(rule.split())
        assert not missing, f"{target} missing {sorted(missing)}"


def test_fileui_runtime_dependency_is_explicit() -> None:
    from gen_overlay_defs import AUTO_RUNTIME_PREFIXES, REQUIRED_SYMBOLS

    helper = "____sdcc_2_copy_src_mhl_dst_deix"
    assert helper.startswith(AUTO_RUNTIME_PREFIXES)
    assert helper not in REQUIRED_SYMBOLS  # Compiler runtime, not product ABI.
    platform = (ROOT / "src/spectrum/platform/platform.c").read_text(encoding="utf-8")
    assert f"EXTERN {helper}" in platform
    assert f"defc netchesszx_overlay_copy2_runtime = {helper}" in platform


def test_spectranext_adds_time_overlay() -> None:
    env = dict(CLASSIC_ENV)
    env["SPXN_CLOCK_C"] = "/driver/spxudp.c /driver/spxtime.c"
    env["SPXN_CLOCK_HEADERS"] = "/driver/spxudp.h /driver/spxtime.h"
    env["SPXN_ATOMIC_SRC"] = "/driver/spxf_replace.asm"
    env["SPXN_RESOLVE_C"] = "/driver/spxresolve.c"
    env["SPXN_XFS_OVERLAY_ASM"] = "/build/xfs_compat.asm"
    names = [spec.name for spec in overlay_specs(env)]
    assert names == ORDER + ["TIME"]
    time = next(spec for spec in overlay_specs(env) if spec.name == "TIME")
    assert time.extra_inputs == ("/driver/spxudp.h", "/driver/spxtime.h")
    assert "/driver/spxresolve.c" in [path for path, _flags in time.c_sources]
    for name in ("SAVELOAD", "FILEUI", "CONFIG"):
        spec = next(item for item in overlay_specs(env) if item.name == name)
        assert f"/build/xfs_compat_{name.lower()}.asm" in spec.asm
        assert "/build/xfs_compat.asm" not in spec.asm
        assert "_esx_fopen" not in spec.local_symbols
    # ABOUT closes the borrowed DAT with the resident close.
    about = next(item for item in overlay_specs(env) if item.name == "ABOUT")
    assert "/build/xfs_compat.asm" not in about.asm
    assert "_esx_fclose" not in about.local_symbols


def test_spectranext_direct_splits_data_and_link() -> None:
    env = {
        **CLASSIC_ENV,
        "ZX_OVL_CFLAGS": "-DNETCHESSZX_SPECTRANEXT",
        "MQTT_CONNECT_OVL_CFLAGS": "-DMQTT_KEEP",
        "SPXN_RESOLVE_C": "/driver/spxresolve.c",
        "SPXN_MATCH_C": "/driver/spxmatch.c /driver/spxinfo.c",
    }
    specs = overlay_specs(env)
    headers = (str(Path("/driver/spxmatch.h")), str(Path("/driver/spxinfo.h")))
    direct = next(spec for spec in specs if spec.name == "DIRECT")
    # DIRECT keeps the data phase: no resolver, MATCH driver or picker.
    assert direct == OverlaySpec(
        "DIRECT",
        ("asm/overlay/direct/entry_direct_spectranext.asm",),
        (("src/spectrum/overlay/direct_ovl.c", ("-DDIRECT_OVL_DATA",)),),
        headers + ("src/spectrum/session/direct_handshake_ovl.c",),
    )
    link = next(spec for spec in specs if spec.name == "LINK")
    connect = ("src/spectrum/overlay/spxn_connect_ovl.c", ("-DSPXN_Z80_IO",))
    assert [spec.name for spec in specs if connect in spec.c_sources] == ["MQTT_CONNECT", "LINK"]
    assert link == OverlaySpec(
        "LINK",
        ("asm/overlay/direct/entry_link_spectranext.asm",
         "asm/overlay/direct/match_picker.asm"),
        (
            ("src/spectrum/overlay/direct_ovl.c", ("-DDIRECT_OVL_LINK",)),
            ("src/spectrum/overlay/spxn_link_ovl.c", ()),
            connect,
            ("/driver/spxresolve.c", ()),
            ("/driver/spxmatch.c", ("-DSPXMATCH_CHANNEL1",)),
            ("/driver/spxinfo.c", ("-DSPXINFO_STRING_ONLY",)),
        ),
        ("src/spectrum/overlay/match_picker.inc",) + headers,
    )
    assert [(spec.name, source) for spec in specs
            for source, flags in spec.c_sources
            if "-DSPXINFO_STRING_ONLY" in flags] == [("LINK", "/driver/spxinfo.c")]
    without_match = overlay_specs({**env, "SPXN_MATCH_C": ""})
    assert [spec for spec in specs if spec.name not in ("DIRECT", "LINK")] == [
        spec for spec in without_match if spec.name not in ("DIRECT", "LINK")
    ]
    for flags in ("", "-DNETCHESSZX_NEXT -DNETCHESSZX_NEXT_BANKING"):
        direct = next(spec for spec in overlay_specs({**CLASSIC_ENV, "ZX_OVL_CFLAGS": flags})
                      if spec.name == "DIRECT")
        assert direct.c_sources == (("src/spectrum/overlay/direct_ovl.c", ()),)
        assert direct.asm == (("asm/overlay/direct/entry_direct.asm",)
                              + (("asm/uart/next_flow.asm",) if flags else ()))
        assert direct.extra_inputs == (("src/spectrum/overlay/direct_passive.inc",
                                        "src/spectrum/session/direct_handshake_ovl.c")
                                       + (("asm/vendor/uartzx/src/next_flow.inc",) if flags else ()))


def test_spectranext_match_stream_mapping_is_exported() -> None:
    from gen_overlay_defs import REQUIRED_SYMBOLS

    with tempfile.TemporaryDirectory() as tmp:
        source = Path(tmp) / "resident.map"
        source.write_text("".join(
            f"{name} = $7000 ; test\n"
            for name in [*REQUIRED_SYMBOLS, "_spxn_detect", "_spxn_internal_stream_fd"]
        ), encoding="utf-8")
        result = subprocess.run(
            [sys.executable, str(ROOT / "tools/gen_overlay_defs.py"), str(source)],
            text=True, capture_output=True, check=True,
        )
        assert "PUBLIC _spxn_internal_stream_fd\n" in result.stdout
        assert "DEFC _spxn_internal_stream_fd = $7000\n" in result.stdout


def test_local_overlay_symbols_are_removed_from_resident_defs() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        source = root / "overlay_defs.asm"
        output = root / "overlay_defs_local.asm"
        source.write_text(
            "PUBLIC _local\nDEFC _local = $1234\n"
            "PUBLIC _resident\nDEFC _resident = $5678\n",
            encoding="utf-8",
        )
        assert filter_local_symbols(source, output, ("_local",)) == output
        assert output.read_text(encoding="utf-8") == (
            "PUBLIC _resident\nDEFC _resident = $5678\n"
        )


def test_normalize_overlay_name() -> None:
    specs = overlay_specs(CLASSIC_ENV)
    assert normalize_overlay_name("setup", specs) == "SETUP"
    assert normalize_overlay_name("time-config", specs) == "TIME_CONFIG"
    try:
        normalize_overlay_name("hints", specs)
    except SystemExit as exc:
        assert "unknown overlay" in str(exc)
    else:
        raise AssertionError("retired HINTS overlay must be rejected")


def test_is_stale_compares_mtimes() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        output = root / "SETUP.OVL"
        source = root / "entry_setup.asm"
        source.write_text("nop\n", encoding="utf-8")
        output.write_bytes(b"x")
        os.utime(output, (1_700_000_000, 1_700_000_000))
        os.utime(source, (1_700_000_000, 1_700_000_000))
        assert is_stale(output, [source]) is False
        os.utime(source, (1_700_000_001, 1_700_000_001))
        assert is_stale(output, [source]) is True
        assert is_stale(root / "missing.OVL", [source]) is True


def test_size_check_same_and_growth() -> None:
    baseline = {"overlays": {"SETUP": 1964}}
    info, errors = size_check_lines(
        "SETUP",
        1964,
        baseline,
        fail_on_growth=True,
        fail_on_missing_baseline=True,
    )
    assert errors == []
    assert any("same as baseline" in line for line in info)

    info, errors = size_check_lines(
        "SETUP",
        1970,
        baseline,
        fail_on_growth=True,
        fail_on_missing_baseline=True,
    )
    assert errors == ["OVL_SETUP grew by 6 bytes"]
    assert any("+6" in line for line in info)

    info, errors = size_check_lines(
        "SETUP",
        BLOCK_SIZE + 1,
        baseline,
        fail_on_growth=False,
        fail_on_missing_baseline=False,
    )
    assert errors == [f"SETUP {BLOCK_SIZE + 1} bytes exceeds {BLOCK_SIZE}"]


def test_classic_config_links_esx_saveload() -> None:
    spec = next(item for item in overlay_specs(CLASSIC_ENV) if item.name == "CONFIG")
    assert "asm/esxdos/esx_saveload.asm" in spec.asm
    assert "asm/esxdos/esx_fileio_spectalk.asm" in spec.extra_inputs
    assert "asm/esxdos/esx_fopen_update.asm" not in spec.asm
    assert "asm/esxdos/esx_fsync.asm" not in spec.asm


def test_esxdos_wrappers_keep_only_each_overlays_operations() -> None:
    expected = {
        "BOARD": ("-DSTUDY_NOTES_IO", "-DESX_NO_CREATE_NEW", "-DESX_NO_MKDIR"),
        "CONFIG": ("-DESX_NO_CREATE", "-DESX_NO_MKDIR"),
        "SAVELOAD": ("-DESX_NO_CREATE_NEW",),
        "CONTROL": ("-DESX_NO_CREATE_NEW", "-DESX_NO_MKDIR"),
        "JOURNAL": (),
        "RECOVERY": ("-DESX_NO_CREATE_NEW",),
        "REVIEW_IO": ("-DESX_NO_CREATE_NEW", "-DESX_NO_MKDIR"),
        "PGN_TEXT": ("-DESX_NO_CREATE", "-DESX_NO_MKDIR"),
    }
    for platform in ("", "-DNETCHESSZX_NEXT -DNETCHESSZX_NEXT_BANKING"):
        env = {**CLASSIC_ENV, "ZX_OVL_CFLAGS": platform,
               "ATLAS_EXTRA": "JOURNAL RECOVERY REVIEW_IO PGN_TEXT", "JOURNAL_HOOK": "1"}
        for spec in overlay_specs(env):
            assert spec.asm_defines == expected.get(spec.name, ()), spec.name
        saveload = next(item for item in overlay_specs({**env, "STJ_SAVELOAD": "1"})
                        if item.name == "SAVELOAD")
        assert saveload.asm_defines == ()
        # Native esxDOS pruning must never alter the XFS adapter's own profiles.
        for spec in overlay_specs({**env, "SPXN_XFS_OVERLAY_ASM": "/build/xfs.asm"}):
            assert not any(flag.startswith("-DESX_NO_") for flag in spec.asm_defines)


def test_classic_saveload_links_fsync() -> None:
    spec = next(item for item in overlay_specs(CLASSIC_ENV) if item.name == "SAVELOAD")
    assert "asm/esxdos/esx_fsync.asm" in spec.asm
    assert "asm/esxdos/esx_fopen_update.asm" not in spec.asm


def test_journal_capabilities_are_independent() -> None:
    def spec_for(env: dict[str, str], name: str) -> OverlaySpec:
        return next(item for item in overlay_specs(env) if item.name == name)

    append = "asm/overlay/saveload/journal_append.asm"
    codec = "asm/overlay/journal/stj_codec.asm"
    glue = "asm/overlay/journal/stj_saveload.asm"

    # Classic: JOURNAL overlay packaged and hooked; codec stays out of SAVELOAD.
    classic = {**CLASSIC_ENV, "ATLAS_EXTRA": "JOURNAL RECOVERY", "JOURNAL_HOOK": "1"}
    saveload = spec_for(classic, "SAVELOAD")
    assert append in saveload.asm
    assert "asm/esxdos/esx_journal.asm" in saveload.asm
    assert codec not in saveload.asm and glue not in saveload.asm
    assert "asm/esxdos/esx_fseek_set.asm" not in saveload.asm
    journal = spec_for(classic, "JOURNAL")
    assert "asm/esxdos/esx_journal.asm" in journal.asm
    assert codec in journal.asm and glue in journal.asm
    assert "asm/esxdos/esx_fseek_set.asm" in journal.asm
    assert "asm/esxdos/esx_saveload.asm" in spec_for(classic, "CONFIG").asm
    assert "asm/esxdos/esx_journal.asm" not in spec_for(classic, "CONFIG").asm
    recovery = spec_for(classic, "RECOVERY")
    assert "asm/esxdos/esx_saveload.asm" in recovery.asm
    assert "asm/esxdos/esx_fsync.asm" in recovery.asm
    assert "src/spectrum/overlay/recovery_ovl.c" in {
        source for source, _ in recovery.c_sources
    }
    assert dict(recovery.c_sources)["src/spectrum/overlay/restore_ovl.c"] == (
        "-DNETCHESSZX_RESTORE_BUILD_ONLY",
    )
    assert saveload.c_sources == ()
    replay = "asm/overlay/journal/journal_replay.inc"
    rcv_replay = "asm/overlay/recovery/rcv_replay.asm"
    assert replay in saveload.extra_inputs
    assert rcv_replay not in recovery.asm and replay not in recovery.extra_inputs

    # Next final: no JOURNAL overlay; append and STJ1 codec live in SAVELOAD.
    next_env = {
        **CLASSIC_ENV,
        "ATLAS_EXTRA": "RECOVERY",
        "JOURNAL_HOOK": "1",
        "STJ_SAVELOAD": "1",
    }
    names = [spec.name for spec in overlay_specs(next_env)]
    assert "JOURNAL" not in names
    assert names == ORDER + ["RECOVERY"]
    saveload = spec_for(next_env, "SAVELOAD")
    assert append in saveload.asm
    assert codec in saveload.asm and glue in saveload.asm
    assert "asm/esxdos/esx_fseek_set.asm" in saveload.asm
    assert "asm/esxdos/esx_journal.asm" in saveload.asm
    assert "asm/esxdos/esx_saveload.asm" in spec_for(next_env, "CONFIG").asm
    assert "asm/esxdos/esx_journal.asm" not in spec_for(next_env, "CONFIG").asm
    assert saveload.c_sources == ()
    assert replay in saveload.extra_inputs
    assert rcv_replay not in spec_for(next_env, "RECOVERY").asm

    # SpectraNext: TIME id 17 and no JOURNAL overlay. The shared codec owns
    # LOAD/SAVE, without esxDOS wrappers.
    spxn = {
        **CLASSIC_ENV,
        "ATLAS_EXTRA": "TIME RECOVERY",
        "ESX_SAVELOAD_ASM": "",
        "JOURNAL_HOOK": "1",
        "STJ_SAVELOAD": "1",
        "SPXN_CLOCK_C": "/driver/spxudp.c /driver/spxtime.c",
        "SPXN_CLOCK_HEADERS": "/driver/spxudp.h /driver/spxtime.h",
        "SPXN_ATOMIC_SRC": "/driver/spxf_replace.asm",
        "SPXN_RESOLVE_C": "/driver/spxresolve.c",
        "SPXN_XFS_OVERLAY_ASM": "/build/xfs_compat.asm",
    }
    names = [spec.name for spec in overlay_specs(spxn)]
    assert names == ORDER + ["TIME", "RECOVERY"]
    saveload = spec_for(spxn, "SAVELOAD")
    assert append in saveload.asm
    assert codec in saveload.asm and glue in saveload.asm
    assert "asm/esxdos/esx_journal.asm" not in saveload.asm
    assert "asm/esxdos/esx_fseek_set.asm" not in saveload.asm
    assert "asm/esxdos/esx_fsync.asm" not in saveload.asm
    assert saveload.c_sources == ()
    # SpectraNext SAVELOAD is full: RECOVERY hosts the move-list replay.
    assert replay not in saveload.extra_inputs
    recovery = spec_for(spxn, "RECOVERY")
    assert recovery.asm[:3] == (
        "asm/overlay/recovery/entry_recovery.asm",
        "asm/overlay/recovery/rcv_store.asm",
        rcv_replay,
    )
    assert "/build/xfs_compat_recovery.asm" in recovery.asm
    assert replay in recovery.extra_inputs
    assert "_spxn_xfs_fseek" not in recovery.local_symbols


def test_journal_code_is_guarded_by_capabilities() -> None:
    makefile = (ROOT / "Makefile").read_text(encoding="utf-8")
    app = (ROOT / "src/spectrum/app/app.c").read_text(encoding="utf-8")
    entry = (ROOT / "asm/overlay/journal/entry_journal.asm").read_text(
        encoding="utf-8"
    )
    codec = (ROOT / "asm/overlay/journal/stj_codec.asm").read_text(
        encoding="utf-8"
    )
    assert (
        "JOURNAL_FLAG := $(if $(filter JOURNAL,$(ATLAS_EXTRA)),-DATLAS_JOURNAL)"
        in makefile
    )
    assert "JOURNAL_HOOK ?= $(if $(filter JOURNAL,$(ATLAS_EXTRA)),1,0)" in makefile
    assert "STJ_SAVELOAD ?= 0" in makefile
    assert makefile.count("-DNETCHESSZX_SDCC_IY $(JOURNAL_FLAG) $(RECOVERY_FLAG)") == 2
    assert "defined(NETCHESSZX_JOURNAL_HOOK)" in app
    assert "IFNDEF ATLAS_JOURNAL" in entry
    assert "DEFC _journal_load_ovl_entry = _stj_load_ovl" in entry
    assert "IFDEF NETCHESSZX_NEXT_BANKING" in codec
    assert "stj_scratch EQU OVL_SCRATCH" in codec
    assert 'INCLUDE "asm/app/overlay_layout.inc"' in codec


def test_classic_boot_resident_extra_is_idempotent() -> None:
    boot = "asm/spectrum/classic_boot_refs.asm"
    journal = "asm/spectrum/journal.asm"
    with tempfile.TemporaryDirectory() as tmp:
        makefile = Path(tmp) / "Makefile"
        makefile.write_text(
            f"include {ROOT / 'Makefile'}\n"
            ".PHONY: show-resident-extra\n"
            "show-resident-extra:\n\t@echo $(RESIDENT_EXTRA_ASM)\n",
            encoding="utf-8",
        )
        result = subprocess.run(
            [
                "make", "-s", "-f", str(makefile),
                f"RESIDENT_EXTRA_ASM={boot} {journal}",
                "show-resident-extra",
            ],
            cwd=ROOT, capture_output=True, text=True, check=True,
        )
    extras = result.stdout.split()
    assert extras.count(boot) == 1
    assert extras.count(journal) == 1


def test_setup_uses_edit_buf() -> None:
    spec = next(item for item in overlay_specs(CLASSIC_ENV) if item.name == "SETUP")
    assert spec == OverlaySpec(
        "SETUP",
        ("asm/overlay/setup/entry_setup.asm", "asm/overlay/edit/edit_buf.asm"),
        (),
    )


def _resolved_inputs(spec: OverlaySpec, stamp: Path | None = None) -> set[Path]:
    resolved = set()
    for path in spec_inputs(spec, Path("overlay_defs.asm"), stamp):
        resolved.add(path.resolve() if path.is_absolute() else (ROOT / path).resolve())
    return resolved


def test_c_overlay_inputs_include_spectrum_headers_and_builder() -> None:
    spec = next(
        item for item in overlay_specs(CLASSIC_ENV) if item.name == "MENU_LOGIC"
    )
    inputs = _resolved_inputs(spec)
    assert BUILDER_PATH.resolve() in inputs
    assert (ROOT / "tools/netchesszx_copt").resolve() in inputs
    # CONFIG passes a live DE after pushing its frame argument; the resident
    # push-frame helper clobbers DE and must not be applied to overlays.
    assert "_netchesszx_asm_push_frame_arg" not in (
        ROOT / "tools/netchesszx_copt"
    ).read_text(encoding="utf-8")
    assert (ROOT / "src/spectrum/session/event.h").resolve() in inputs
    assert (ROOT / "src/spectrum/config/session.h").resolve() in inputs
    assert (ROOT / "src/spectrum/overlay/overlay_api.h").resolve() in inputs
    headers = {path.resolve() for path in spectrum_headers()}
    assert headers <= inputs
    assert (ROOT / "src/spectrum/session/event.h").resolve() in headers


def test_spectranext_split_driver_members_invalidate_c_overlays() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        driver = Path(tmp)
        source = driver / "spxmatch.c"
        member = driver / "lib/spxmatch/spxmatch_open.c"
        header = member.parent / "common.h"
        member.parent.mkdir(parents=True)
        paths = (source, member, header)
        for path in paths:
            path.touch()
        spec = OverlaySpec("DIRECT", (), ((source.as_posix(), ()),))
        assert {path.resolve() for path in paths} <= _resolved_inputs(spec)


def test_asm_overlay_inputs_include_builder_not_c_headers() -> None:
    spec = next(item for item in overlay_specs(CLASSIC_ENV) if item.name == "SETUP")
    inputs = _resolved_inputs(spec)
    assert BUILDER_PATH.resolve() in inputs
    assert (ROOT / "src/spectrum/session/event.h").resolve() not in inputs
    assert (ROOT / "asm/overlay/setup/entry_setup.asm").resolve() in inputs


def test_header_change_marks_c_overlay_stale() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        output = root / "MENU_LOGIC.OVL"
        header = root / "event.h"
        source = root / "status_ovl.c"
        defs = root / "overlay_defs.asm"
        builder = root / "build_overlays.py"
        for path, text in (
            (header, "enum { X };\n"),
            (source, "int x;\n"),
            (defs, "; defs\n"),
            (builder, "# builder\n"),
        ):
            path.write_text(text, encoding="utf-8")
        output.write_bytes(b"x")
        timestamp = int((ROOT / "tools/netchesszx_copt").stat().st_mtime) + 1
        old = (timestamp, timestamp)
        for path in (output, header, source, defs, builder):
            os.utime(path, old)
        os.utime(header, (timestamp + 1, timestamp + 1))
        spec = OverlaySpec("MENU_LOGIC", (), ((str(source), ()),))
        inputs = spec_inputs(spec, defs, None, builder=builder, headers=[header])
        assert is_stale(output, inputs) is True
        os.utime(header, old)
        assert is_stale(output, inputs) is False


def test_asm_overlay_inputs_follow_includes() -> None:
    spec = next(item for item in overlay_specs(CLASSIC_ENV) if item.name == "SETUP")
    inputs = _resolved_inputs(spec)
    assert (ROOT / "asm/app/player_name_layout.inc").resolve() in inputs


def test_include_change_marks_asm_overlay_stale() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        output = root / "SETUP.OVL"
        builder = root / "build_overlays.py"
        defs = root / "overlay_defs.asm"
        asm = root / "entry_setup.asm"
        inner = root / "layout.inc"
        deeper = root / "gen" / "deep.inc"
        deeper.parent.mkdir()
        for path, text in (
            (builder, "# builder\n"),
            (defs, "; defs\n"),
            (asm, 'INCLUDE "layout.inc"\nnop\n'),
            (inner, 'X EQU 1\n    include "deep.inc"\n'),
            (deeper, "Y EQU 2\n"),
        ):
            path.write_text(text, encoding="utf-8")
        output.write_bytes(b"x")
        old = (1_700_000_000, 1_700_000_000)
        for path in (output, builder, defs, asm, inner, deeper):
            os.utime(path, old)
        spec = OverlaySpec("SETUP", (str(asm),), ())
        inputs = spec_inputs(spec, defs, None, builder=builder, headers=[],
                             build_dir=root / "gen")
        assert is_stale(output, inputs) is False
        os.utime(deeper, (1_700_000_001, 1_700_000_001))
        assert is_stale(output, inputs) is True


def _include_fixture(root: Path) -> tuple[Path, Path, Path, OverlaySpec, Path]:
    """SETUP.OVL built from entry_setup.asm -> layout.inc -> deep.inc (gen/)."""
    output = root / "SETUP.OVL"
    builder = root / "build_overlays.py"
    defs = root / "overlay_defs.asm"
    asm = root / "asm" / "entry_setup.asm"
    inner = root / "asm" / "layout.inc"
    deeper = root / "gen" / "deep.inc"
    asm.parent.mkdir()
    deeper.parent.mkdir()
    for path, text in (
        (builder, "# builder\n"),
        (defs, "; defs\n"),
        (asm, 'INCLUDE "layout.inc"\nnop\n'),
        (inner, 'X EQU 1\nINCLUDE "deep.inc"\n'),
        (deeper, "Y EQU 2\n"),
    ):
        path.write_text(text, encoding="utf-8")
    output.write_bytes(b"x")
    old = (1_700_000_000, 1_700_000_000)
    for path in (output, builder, defs, asm, inner, deeper):
        os.utime(path, old)
    return output, builder, defs, OverlaySpec("SETUP", (str(asm),), ()), deeper


def test_missing_include_marks_asm_overlay_stale() -> None:
    for gone in ("asm/layout.inc", "gen/deep.inc"):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            output, builder, defs, spec, _deeper = _include_fixture(root)

            def inputs() -> list[Path]:
                return spec_inputs(spec, defs, None, builder=builder,
                                   headers=[], build_dir=root / "gen")

            assert is_stale(output, inputs()) is False, gone
            (root / gone).unlink()
            # Nothing that remains is newer than the overlay; only the
            # unresolvable include can force the assembler to run and fail.
            assert is_stale(output, inputs()) is True, gone


def test_include_resolution_change_marks_overlay_stale() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        output, builder, defs, spec, deeper = _include_fixture(root)
        manifest = root / "gen" / "ovl" / "SETUP" / "inputs.txt"

        def inputs() -> list[Path]:
            return spec_inputs(spec, defs, None, builder=builder, headers=[],
                               build_dir=root / "gen")

        assert deps_changed(manifest, inputs()) is True  # never built
        write_deps(manifest, inputs())
        assert deps_changed(manifest, inputs()) is False
        # An older deep.inc next to its includer now shadows gen/deep.inc:
        # every mtime is still older than the overlay, but the assembled
        # source set changed.
        shadow = root / "asm" / "deep.inc"
        shadow.write_text("Y EQU 3\n", encoding="utf-8")
        os.utime(shadow, (1_600_000_000, 1_600_000_000))
        assert is_stale(output, inputs()) is False
        assert deps_changed(manifest, inputs()) is True
        write_deps(manifest, inputs())
        assert deps_changed(manifest, inputs()) is False
        assert deeper.exists()


def test_builder_change_marks_overlay_stale() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        output = root / "SETUP.OVL"
        builder = root / "build_overlays.py"
        defs = root / "overlay_defs.asm"
        asm = root / "entry_setup.asm"
        for path, text in (
            (builder, "# builder\n"),
            (defs, "; defs\n"),
            (asm, "nop\n"),
        ):
            path.write_text(text, encoding="utf-8")
        output.write_bytes(b"x")
        old = (1_700_000_000, 1_700_000_000)
        for path in (output, builder, defs, asm):
            os.utime(path, old)
        spec = OverlaySpec("SETUP", (str(asm),), ())
        inputs = spec_inputs(spec, defs, None, builder=builder, headers=[])
        assert is_stale(output, inputs) is False
        os.utime(builder, (1_700_000_001, 1_700_000_001))
        assert is_stale(output, inputs) is True


def test_c_compiles_keep_their_own_directory_and_rooted_flags() -> None:
    commands = []
    with tempfile.TemporaryDirectory() as tmp, patch.object(
            build_overlays, "run_cmd", lambda command, cwd=None: commands.append((command, cwd))):
        output = Path(tmp) / "ovl" / "PROBE" / "probe_0.o"
        flags = build_overlays.rooted_cflags({
            "BUILD_DIR_UP": "../../",
            "ZX_OVL_CFLAGS": "-I../../src -custom-copt-rules=../../tools/copt -DX"})
        assert flags == [f"-I{ROOT.as_posix()}/src",
                         f"-custom-copt-rules={ROOT.as_posix()}/tools/copt", "-DX"]
        build_overlays.compile_c(["zcc"], flags, ("-DY",), Path("src/probe.c"), output)
        command, cwd = commands[0]
        assert cwd == output.parent
        assert (ROOT / "src/probe.c").as_posix() in command
        assert command[command.index("-o") + 1] == output.resolve().as_posix()


def test_defs_change_relinks_without_recompiling() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        source, defs = root / "probe.c", root / "overlay_defs.asm"
        old = (1_600_000_000, 1_600_000_000)
        source.write_text("int x;\n", encoding="utf-8")
        defs.write_text("; defs\n", encoding="utf-8")
        for path in (source, defs):
            os.utime(path, old)
        compiles, links = [], []

        def compile_c(_zcc, _flags, _extra, _source, output):
            compiles.append(output)
            output.write_bytes(b"object")

        def link(_spec, *, env, build_dir, overlay_defs, origin, binary_name):
            links.append(binary_name)
            produced = build_dir / "ovl" / "PROBE" / binary_name
            produced.write_bytes(b"\xc9")
            return produced

        def build() -> None:
            build_overlays.build_one_overlay(
                OverlaySpec("PROBE", (), ((str(source), ()),)),
                env={"ZCC": "compiler", "ZX_Z80ASM": "assembler"},
                build_dir=root, zx_name="TEST", overlay_defs=defs,
                slot=0x6800, size_limit=2048, force=False, headers=[])

        with patch.object(build_overlays, "compile_c", compile_c), \
                patch.object(build_overlays, "link_overlay", link), \
                patch.object(build_overlays, "resolve_config_stamp", lambda _dir: None):
            build()
            assert (len(compiles), len(links)) == (1, 1)
            build()  # Nothing changed.
            assert (len(compiles), len(links)) == (1, 1)
            now = int(max(path.stat().st_mtime for path in root.rglob("*") if path.is_file())) + 10
            os.utime(defs, (now, now))
            build()  # A moved resident symbol relinks only.
            assert (len(compiles), len(links)) == (1, 2)
            for path in (root / "ovl" / "PROBE" / "probe_0.o", root / "TEST_PROBE.OVL"):
                assert path.exists()
            os.utime(source, (now + 10, now + 10))
            build()  # A changed source recompiles.
            assert (len(compiles), len(links)) == (2, 3)
            os.utime(source, old)
            (root / "ovl" / "PROBE" / "probe_0.o").unlink()
            build()  # A lost object recompiles.
            assert (len(compiles), len(links)) == (3, 4)


def test_study_keeps_its_measured_allocation_budget() -> None:
    specs = overlay_specs({**CLASSIC_ENV, "ATLAS_EXTRA": " ".join(STUDY_OVERLAYS)})
    budgets = {source for spec in specs for source, flags in spec.c_sources
               if any("max-allocs" in flag for flag in flags)}
    assert budgets == {"src/spectrum/overlay/study_ovl.c"}


def test_bootstrap_uses_last_sizes_then_seeds() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        table, seeds, last = root / "table.asm", root / "seeds.json", root / "sizes.json"
        seeds.write_text(json.dumps({"p": {name: 100 for name in ORDER}}), encoding="utf-8")

        def bootstrap() -> str:
            subprocess.run([
                sys.executable, str(ROOT / "tools/gen_overlay_atlas.py"), "--build-dir", tmp,
                "--name", "X", "--out", str(root / "x"), "--asm-out", str(table),
                "--bootstrap-asm", "--seed-json", str(seeds), "--seed-profile", "p",
                "--last-sizes", str(last), "--block-size", "2048",
            ], check=True, env={**os.environ, "OVERLAY_BLOCK_SIZE": "2048"})
            return table.read_text(encoding="ascii")

        assert "    DW 228\n" in bootstrap()  # No previous pack: seeds.
        last.write_text(json.dumps({name: 200 for name in ORDER}), encoding="utf-8")
        assert "    DW 328\n" in bootstrap()  # Previous pack wins.
        last.write_text(json.dumps({"RULES": 200}), encoding="utf-8")
        assert "    DW 228\n" in bootstrap()  # A different overlay set: seeds again.
        last.write_text("not json", encoding="utf-8")
        assert "    DW 228\n" in bootstrap()


def test_resident_objects_declare_their_inline_asm_includes() -> None:
    # A resident object recompiles only for what its rule names; headers are shared.
    makefile = (ROOT / "Makefile").read_text(encoding="utf-8")
    sources = [path for path in (ROOT / "src").rglob("*.c") if path.parent.name != "overlay"]
    found = 0
    for source in sources:
        text = source.read_text(encoding="utf-8", errors="replace")
        for name in re.findall(r'^\s*(?:INCLUDE|BINARY)\s+"([^"]+)"', text, re.M):
            found += 1
            rel = source.relative_to(ROOT).with_suffix(".o").as_posix()
            assert f"$(BUILD_DIR)/res/{rel}: {name}" in makefile, (rel, name)
    assert found  # The scan still sees gui.c.


def test_size_check_rejects_stamp_newer_than_map() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        map_path = root / "SHATRANJ.map"
        stamp = root / "spectrum_config.json"
        map_path.write_text("map\n", encoding="utf-8")
        stamp.write_text("{}\n", encoding="utf-8")
        os.utime(map_path, (1_700_000_000, 1_700_000_000))
        os.utime(stamp, (1_700_000_001, 1_700_000_001))
        try:
            require_map_current_for_size_check(map_path, stamp)
        except SystemExit as exc:
            assert "newer than" in str(exc)
        else:
            raise AssertionError("stamp newer than map must fail overlay-size")
        os.utime(stamp, (1_700_000_000, 1_700_000_000))
        os.utime(map_path, (1_700_000_000, 1_700_000_000))
        require_map_current_for_size_check(map_path, stamp)
        os.utime(map_path, (1_700_000_002, 1_700_000_002))
        require_map_current_for_size_check(map_path, stamp)
        try:
            require_map_current_for_size_check(map_path, None)
        except SystemExit as exc:
            assert "spectrum_config.json" in str(exc)
        else:
            raise AssertionError("missing stamp must fail overlay-size")


def test_slot_matches_block_size() -> None:
    require_slot_matches_block_size(0x6800, 2048)
    require_slot_matches_block_size(0x2000, 4096)
    require_slot_matches_block_size(0x6000, 8192)
    for slot, cap in ((0x2000, 2048), (0x6800, 4096), (0x6800, 8192)):
        try:
            require_slot_matches_block_size(slot, cap)
        except SystemExit:
            pass
        else:
            raise AssertionError("mismatched slot/cap must fail")


def test_overlay_size_limit_can_be_smaller_than_page() -> None:
    assert overlay_block_size({"OVERLAY_BLOCK_SIZE": "8192"}) == 8192
    assert overlay_size_limit({"OVERLAY_SIZE_LIMIT": "4096"}, 8192) == 4096
    assert overlay_size_limit({}, 2048) == 2048
    for value in ("0", "8193"):
        try:
            overlay_size_limit({"OVERLAY_SIZE_LIMIT": value}, 8192)
        except SystemExit:
            pass
        else:
            raise AssertionError("invalid executable overlay limit accepted")

    _info, errors = size_check_lines(
        "NEXT",
        4097,
        None,
        fail_on_growth=False,
        fail_on_missing_baseline=False,
        size_limit=4096,
    )
    assert errors == ["NEXT 4097 bytes exceeds 4096"]


def test_overlay_size_make_refreshes_config_stamp() -> None:
    text = (ROOT / "Makefile").read_text(encoding="utf-8")
    assert "overlay-size: $(BUILD_CONFIG_STAMP)" in text


def test_final_atlas_pass_preserves_converged_table() -> None:
    text = BUILDER_PATH.read_text(encoding="utf-8")
    assert '"-o", str(atlas_table), "ATLAS_FINAL=1"' in text
    makefile = (ROOT / "Makefile").read_text(encoding="utf-8")
    start = makefile.index("ifeq ($(ATLAS_FINAL),1)")
    final_rule = makefile[start:makefile.index("endif", start) + len("endif")]
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root / "atlas").write_text("final offsets")
        (root / "resident").write_text("old offsets")
        (root / "overlay").write_text("final overlays")
        for name in ("atlas", "resident", "overlay"):
            os.utime(root / name, (1, 1))
        (root / "Makefile").write_text(
            "ZX_TAP := resident\n" + final_rule + "\n"
            ".PHONY: FORCE\nFORCE:\n"
            "atlas:\n\t@echo bootstrap > atlas\n"
            "resident: atlas\n\t@echo rebuilt > resident\n"
            "overlay: resident\n\t@echo repacked > overlay\n"
        )
        subprocess.run(["make", "-s", "-o", "atlas", "ATLAS_FINAL=0", "overlay"],
                       cwd=root, check=True)
        assert (root / "resident").read_text() == "old offsets"
        subprocess.run(["make", "-s", "-o", "atlas", "ATLAS_FINAL=1", "overlay"],
                       cwd=root, check=True)
        assert (root / "atlas").read_text() == "final offsets"
        assert (root / "resident").read_text().strip() == "rebuilt"
        assert (root / "overlay").read_text().strip() == "repacked"


def test_editor_imports_are_private_to_input_edit() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        source = Path(tmp) / "defs.asm"
        output = Path(tmp) / "filtered.asm"
        source.write_text("".join(
            f"PUBLIC {name}\nDEFC {name} = $8000\n"
            for name in EDITOR_PRIVATE_SYMBOLS
        ))
        for spec in overlay_specs(CLASSIC_ENV):
            result = filter_local_symbols(source, output, spec.excluded_resident_symbols())
            assert bool(result.read_text()) == (spec.name == "INPUT_EDIT"), spec.name


def test_setup_imports_are_private_to_setup_overlays() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        source = Path(tmp) / "defs.asm"
        output = Path(tmp) / "filtered.asm"
        source.write_text("".join(
            f"PUBLIC {name}\nDEFC {name} = $8000\n"
            for name in SETUP_PRIVATE_SYMBOLS
        ))
        for spec in overlay_specs(CLASSIC_ENV):
            result = filter_local_symbols(source, output, spec.excluded_resident_symbols())
            assert bool(result.read_text()) == (spec.name in (
                "MENU_CONFIG", "SETUP", "INPUT_EDIT", "TIME_CONFIG")), spec.name


# Spectranext overlay sizes measured on 2026-10-29 (atlas order).
SPXN_SIZES = [1796, 1703, 1899, 1449, 432, 4092, 2267, 2041, 2114, 1671, 3802,
              1802, 2391, 2596, 2602, 2874, 1653, 2953, 3154, 1989, 2911, 1539,
              2024, 1930, 1921, 1794, 1426]


def test_spectranext_overlays_keep_interrupts_off() -> None:
    assert check_spectranext_interrupts(ROOT) == []
    cases = {
        "asm/overlay/demo/live.asm": (" ei\n", True),
        "asm/overlay/demo/wait.asm": ("IFDEF NETCHESSZX_SDCC_IY\nwait: halt\nENDIF\n", True),
        "asm/overlay/demo/other.asm": ("IFNDEF NETCHESSZX_SPECTRANEXT\n ei\nENDIF\n", False),
        "asm/overlay/demo/else.asm": ("IFDEF NETCHESSZX_SPECTRANEXT\n nop\nELSE\n ei\nENDIF\n", False),
        "src/spectrum/overlay/live.c": ("#ifdef NETCHESSZX_SDCC_IY\n#asm\n    ei\n#endasm\n#endif\n", True),
        "src/spectrum/overlay/other.c": (
            "#if defined(NETCHESSZX_SDCC_IY) && !defined(NETCHESSZX_SPECTRANEXT)\n"
            "#asm\n    ei\n#endasm\n#endif\n", False),
        "src/spectrum/overlay/either.c": (
            "#if defined(A) || !defined(NETCHESSZX_SPECTRANEXT)\n intrinsic_ei();\n#endif\n", True),
    }
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        for rel, (source, _) in cases.items():
            (root / rel).parent.mkdir(parents=True, exist_ok=True)
            (root / rel).write_text(source, encoding="utf-8")
        flagged = {error.split(":", 1)[0] for error in check_spectranext_interrupts(root)}
    assert flagged == {rel for rel, (_, bad) in cases.items() if bad}, flagged


def test_spxn_pages_pack_first_fit_decreasing() -> None:
    placement = pack_pages(SPXN_SIZES)
    lengths = page_lengths(placement, SPXN_SIZES)
    assert placement == pack_pages(list(SPXN_SIZES))
    assert len(lengths) == 16 <= MAX_PAGES
    spans: dict[int, list[tuple[int, int]]] = {}
    for (page, offset), size in zip(placement, SPXN_SIZES):
        assert offset + size <= lengths[page] <= PAGE_SIZE
        spans.setdefault(page, []).append((offset, offset + size))
    for page_spans in spans.values():
        page_spans.sort()
        assert all(a[1] <= b[0] for a, b in zip(page_spans, page_spans[1:]))
    # Equal sizes keep atlas order: the lower id is placed first.
    assert pack_pages([100, 100]) == [(0, 0), (0, 100)]
    try:
        pack_pages([PAGE_SIZE + 1])
    except SystemExit:
        pass
    else:
        raise AssertionError("an overlay larger than a page must fail")


def test_spxn_paged_image_validates_relinked_entries() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        build = Path(tmp)
        names = ["BIG", "SMALL"]
        # BIG fills most of page 0; SMALL fits behind it at offset 4000.
        flat = [bytes((1, 0x03, 0x20)) + bytes(3997), bytes((1, 0x03, 0x20)) + bytes(29)]
        placement = pack_pages([len(data) for data in flat])
        assert placement == [(0, 0), (0, 4000)]
        for name, data, (_page, offset) in zip(names, flat, placement):
            entry = 0x2003 + offset
            paged = bytes((1,)) + entry.to_bytes(2, "little") + data[3:]
            path = paged_overlay_path(build, "SHATRANJ", name)
            path.parent.mkdir(parents=True)
            path.write_bytes(paged)
        image, placement, lengths = paged_image(build, "SHATRANJ", names, flat, b"x")
        assert lengths == [4032]
        assert image[8] == 1
        assert int.from_bytes(image[9:11], "little") == 4032
        assert image[128 + 4000:128 + 4003] == bytes((1, 0xA3, 0x2F))
        moved = build_paged_header([(0, 0), (0, 4002)], [4034], b"x")
        assert moved[FINGERPRINT_OFFSET:] != image[FINGERPRINT_OFFSET:128]
        # A relink that left SMALL's entry at the page base fails the build.
        paged_overlay_path(build, "SHATRANJ", "SMALL").write_bytes(flat[1])
        try:
            paged_image(build, "SHATRANJ", names, flat, b"x")
        except SystemExit:
            pass
        else:
            raise AssertionError("an unrelocated entry must fail the build")


def test_spxn_cx12_three_tier_packing_and_table() -> None:
    spxn_extra = [
        "TIME", "LINK", "RECOVERY", "REVIEW_IO", "REVIEW",
        "STUDY", "REVIEW_PGN", "PGN_TEXT", "PGN_TAG", "PGN_SAN",
    ]
    names = ORDER + spxn_extra
    baseline = json.loads(
        (ROOT / "docs/size_report.spectranext.baseline.json").read_text(encoding="utf-8")
    )["overlays"]
    seeds = json.loads(
        (ROOT / "tools/overlay_atlas_seeds.json").read_text(encoding="utf-8")
    )["spectranext"]
    for label, size_map in (("baseline", baseline), ("seeds", seeds)):
        sizes = [size_map[name] for name in names]
        placement = place_overlays(names, sizes)
        lengths = with_tail(page_lengths(placement, sizes), 2)
        assert len(lengths) == 17 <= MAX_PAGES, (label, len(lengths))
        by_page: dict[int, set[str]] = {}
        for name, (page, offset), size in zip(names, placement, sizes):
            assert offset + size <= lengths[page] <= PAGE_SIZE
            by_page.setdefault(page, set()).add(name)
        for page in range(COMPUTER_PAGES):
            assert by_page[page] <= COMPUTER_IDLE, (label, page, by_page[page])
        assert by_page[CX12_CACHE_PAGE] == {"MENU_LOGIC", "ABOUT"}, (label, by_page[CX12_CACHE_PAGE])
        hot_pages = set().union(*(by_page[p] for p in range(CX12_BORROW_FIRST + CX12_BORROW_COUNT, 15)))
        assert hot_pages == COMPUTER_HOT, (label, hot_pages)
        relac_page = select_relac_page(
            lengths, 2, CX12_RELAC_RESERVE, min_page=CX12_BORROW_FIRST + CX12_BORROW_COUNT
        )
        assert relac_page == 14, (label, relac_page)
        offsets, cx12_lens = cx12_borrow_table(lengths, tail_pages=2)
        assert len(offsets) == len(cx12_lens) == CX12_BORROW_COUNT == 6
        assert offsets[0] == HEADER_LEN == 128
        assert cx12_lens == lengths[CX12_BORROW_FIRST : CX12_BORROW_FIRST + CX12_BORROW_COUNT]
        for off, length in zip(offsets, cx12_lens):
            assert off + length < 65536
        assert [offsets[i] + cx12_lens[i] for i in range(5)] == offsets[1:]
        with tempfile.TemporaryDirectory() as tmp:
            table = Path(tmp) / "atlas.asm"
            write_spxn_table(
                table, placement, lengths, tail_pages=2, relac_page=relac_page, cx12_borrow=True
            )
            asm = table.read_text(encoding="ascii")
            assert "ovl_atlas_cx12_first EQU 5\n" in asm
            assert "ovl_atlas_cx12_count EQU 6\n" in asm
            assert "ovl_atlas_cx12_cache_page EQU 9\n" in asm
            assert "ovl_atlas_cx12_offsets:\n    DW 0x0080\n" in asm
            assert "ovl_atlas_cx12_lengths:\n" in asm
    # Overflowing the dedicated P9 cache page fails closed.
    bad = dict(baseline)
    bad["MENU_LOGIC"] = 3000
    bad["ABOUT"] = 2000
    try:
        place_overlays(names, [bad[name] for name in names])
    except SystemExit as exc:
        assert "P9 overflow" in str(exc), str(exc)
    else:
        raise AssertionError("P9 cache page overflow must fail")


def main() -> int:
    tests = [
        test_study_specs_are_opt_in_and_preserve_existing_order,
        test_study_native_flags_do_not_leak_to_other_sources,
        test_study_common_headers_and_private_tokens_invalidate_overlays,
        test_study_entry_tables_keep_their_public_order_and_counts,
        test_libc_link_is_opt_in_and_uses_the_selected_abi_without_a_crt,
        test_classic_specs_match_atlas_order,
        test_next_menu_tracks_its_visual_data_only_on_next,
        test_next_flow_is_cold_and_next_only,
        test_next_mqtt_stream_inputs_and_resident_builder_exports,
        test_overlay_inputs_invalidate_firmware_artifacts,
        test_editor_imports_are_private_to_input_edit,
        test_setup_imports_are_private_to_setup_overlays,
        test_local_overlay_symbols_are_removed_from_resident_defs,
        test_spectranext_adds_time_overlay,
        test_spectranext_direct_splits_data_and_link,
        test_spectranext_match_stream_mapping_is_exported,
        test_normalize_overlay_name,
        test_is_stale_compares_mtimes,
        test_size_check_same_and_growth,
        test_classic_config_links_esx_saveload,
        test_esxdos_wrappers_keep_only_each_overlays_operations,
        test_classic_saveload_links_fsync,
        test_journal_capabilities_are_independent,
        test_journal_code_is_guarded_by_capabilities,
        test_classic_boot_resident_extra_is_idempotent,
        test_setup_uses_edit_buf,
        test_c_overlay_inputs_include_spectrum_headers_and_builder,
        test_spectranext_split_driver_members_invalidate_c_overlays,
        test_asm_overlay_inputs_include_builder_not_c_headers,
        test_asm_overlay_inputs_follow_includes,
        test_include_change_marks_asm_overlay_stale,
        test_missing_include_marks_asm_overlay_stale,
        test_include_resolution_change_marks_overlay_stale,
        test_header_change_marks_c_overlay_stale,
        test_builder_change_marks_overlay_stale,
        test_c_compiles_keep_their_own_directory_and_rooted_flags,
        test_defs_change_relinks_without_recompiling,
        test_study_keeps_its_measured_allocation_budget,
        test_bootstrap_uses_last_sizes_then_seeds,
        test_resident_objects_declare_their_inline_asm_includes,
        test_size_check_rejects_stamp_newer_than_map,
        test_slot_matches_block_size,
        test_overlay_size_limit_can_be_smaller_than_page,
        test_overlay_size_make_refreshes_config_stamp,
        test_final_atlas_pass_preserves_converged_table,
        test_spectranext_overlays_keep_interrupts_off,
        test_fileui_runtime_dependency_is_explicit,
        test_spxn_pages_pack_first_fit_decreasing,
        test_spxn_paged_image_validates_relinked_entries,
        test_spxn_cx12_three_tier_packing_and_table,
    ]
    for test in tests:
        test()
        print(f"[OK] {test.__name__}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
