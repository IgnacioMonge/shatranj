#!/usr/bin/env python3
"""Static integration checks for the consumer-owned SpectraNext build seam."""

import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from tools.gen_overlay_atlas import (  # noqa: E402
    COMPUTER_IDLE, ORDER, paged_overlay_path)


def source(path):
    return (ROOT / path).read_text(encoding="utf-8")


class SpectraNextBuildTests(unittest.TestCase):
    def test_size_gate_rejects_missing_baseline_growth_and_stack_floor(self):
        with tempfile.TemporaryDirectory() as tmp_name:
            work = Path(tmp_name)
            symbols = work / "image.map"
            sizes = work / "overlays.json"
            baseline = work / "baseline.json"
            symbols.write_text("__DATA_END_tail = $8000 ;\n"
                               "__bss_user_head = $8000 ;\n"
                               "__bss_user_tail = $8100 ;\n"
                               "__register_sp = $FE00 ;\n")
            sizes.write_text('{"RULES": 123}')
            args = ["--map", str(symbols), "--overlay-sizes", str(sizes)]
            for flag, length in (("--code-bin", 4352), ("--tap", 4500),
                                 ("--ovl", 500), ("--dat", 10)):
                path = work / flag[2:]
                path.write_bytes(bytes(length))
                args += [flag, str(path)]
            command = ["make", "--no-print-directory", "-s",
                       "-o", "spectranext-driver-check",
                       "-o", "spectranext-computer-test",
                       "-o", "spectranext-size-report", "-o", "spectranext-abi-check",
                       "spectranext-size-check",
                       f"PYTHON={sys.executable}",
                       "SPXN_SIZE_ARGS=" + " ".join(f'"{arg}"' for arg in args),
                       f"SPXN_SIZE_BASELINE={baseline.as_posix()}"]

            def gate():
                return subprocess.run(command, cwd=ROOT, capture_output=True, text=True)

            missing = gate()
            self.assertNotEqual(missing.returncode, 0)
            self.assertIn("size baseline missing", missing.stderr)
            subprocess.run([sys.executable, "tools/gen_size_report.py", *args,
                            "--write-baseline", str(baseline)], cwd=ROOT,
                           capture_output=True, text=True, check=True)
            accepted = gate()
            self.assertEqual(accepted.returncode, 0, accepted.stderr)
            original = symbols.read_text()
            for changed, message in (
                (original.replace("$8000", "$8001", 1), "RESIDENT grew by 1"),
                (original.replace("$8100", "$8101"), "SP_GAP shrank by 1"),
                (original.replace("$FE00", "$82FF"), "below hard floor 512"),
            ):
                with self.subTest(message=message):
                    symbols.write_text(changed)
                    rejected = gate()
                    self.assertNotEqual(rejected.returncode, 0)
                    self.assertIn(message, rejected.stderr)
            symbols.write_text(original)
            sizes.write_text('{"RULES": 124}')
            rejected = gate()
            self.assertNotEqual(rejected.returncode, 0)
            self.assertIn("OVL_RULES grew by 1", rejected.stderr)

    def test_driver_gate_requires_the_pinned_clean_revision(self):
        with tempfile.TemporaryDirectory() as tmp_name:
            work = Path(tmp_name)
            driver = work / "driver"
            driver.mkdir()
            source_file = driver / "spxn.c"
            source_file.write_text("original\n")

            def git(*args):
                return subprocess.run(["git", *args], cwd=work, check=True,
                                      capture_output=True, text=True).stdout.strip()

            git("init", "-q")
            git("add", "driver")
            git("-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                "commit", "-qm", "Fixture")
            revision = git("rev-parse", "HEAD")

            def gate(expected=revision):
                return subprocess.run(
                    ["make", "--no-print-directory", "-s", "spectranext-driver-check",
                     f"SPXN_DIR={driver.as_posix()}", f"SPXN_DRIVER_REVISION={expected}"],
                    cwd=ROOT, capture_output=True, text=True)

            accepted = gate()
            self.assertEqual(accepted.returncode, 0, accepted.stderr)
            wrong = gate("0" * 40)
            self.assertNotEqual(wrong.returncode, 0)
            self.assertIn("driver must be at", wrong.stderr)
            source_file.write_text("modified\n")
            dirty = gate()
            self.assertNotEqual(dirty.returncode, 0)
            self.assertIn("driver has local changes", dirty.stderr)
            source_file.write_text("original\n")
            (driver / "extra.h").write_text("untracked\n")
            untracked = gate()
            self.assertNotEqual(untracked.returncode, 0)
            self.assertIn("driver has local changes", untracked.stderr)

    def test_busy_reply_survives_overlay_packet_scratch_reuse(self):
        app = source("src/spectrum/app/app.c")
        spxn = app.split(
            "#if defined(NETCHESSZX_SPECTRANEXT) && !defined(NETCHESSZX_HOST_TEST)",
            1)[1].split("#else", 1)[0]
        self.assertIn("netchesszx_session_format_busy(ply)", spxn)
        self.assertLess(spxn.index("netchesszx_session_format_busy(ply)"),
                        spxn.index("spectrum_link_payload_scratch()"))
        self.assertIn("spectrum_append_text(payload,", spxn)
        self.assertIn("session_tcp_control_reply(payload)", spxn)
        self.assertIn("session_tcp_reply(payload)", spxn)
        self.assertLess(spxn.index("spectrum_link_payload_scratch()"),
                        spxn.index("session_tcp_control_reply(payload)"))

        classic = app.split(
            "#if defined(NETCHESSZX_SPECTRANEXT) && !defined(NETCHESSZX_HOST_TEST)",
            1)[1].split("#else", 1)[1].split("#endif", 1)[0]
        self.assertIn("payload = spectrum_link_payload_scratch();", classic)
        self.assertIn("spectrum_append_text(out, NETCHESS_PROTO_NACK_PREFIX);", classic)
        self.assertIn("session_tcp_control_reply(payload)", classic)
        self.assertIn("session_tcp_reply(payload)", classic)

    def test_overlay_block_size_is_target_selectable(self):
        atlas = ROOT / "tools" / "gen_overlay_atlas.py"
        # The cartridge's own overlays, so GAME: CPU finds its idle pages.
        extra = sorted(COMPUTER_IDLE - set(ORDER))
        command = [
            sys.executable,
            str(atlas),
            "--build-dir",
            "build",
            "--name",
            "SHATRANJ",
            "--out",
            "atlas.OVL",
            *(arg for name in extra for arg in ("--extra", name)),
        ]

        def environment(cap=None):
            env = os.environ.copy()
            if cap is None:
                env.pop("OVERLAY_BLOCK_SIZE", None)
            else:
                env["OVERLAY_BLOCK_SIZE"] = str(cap)
            return env

        def builder_size(cap=None):
            result = subprocess.run(
                [
                    sys.executable,
                    "-c",
                    "from tools.build_overlays import BLOCK_SIZE; print(BLOCK_SIZE)",
                ],
                cwd=ROOT,
                env=environment(cap),
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            return result.stdout.strip()

        with tempfile.TemporaryDirectory() as tmp_name:
            root = Path(tmp_name)
            build = root / "build"
            build.mkdir()

            def run(size, cap=None):
                for name in ORDER + extra:
                    # No entries, so the Spectranext relink copy is identical.
                    # RULES has the size under test. The idle overlays fill
                    # the five pages of GAME: CPU and the others are small:
                    # 26 overlays of 2049 bytes would need 26 pages.
                    length = (size if name == "RULES" else
                              2048 if name in COMPUTER_IDLE else 1000)
                    data = bytes(1) + b"x" * (length - 1)
                    (build / f"SHATRANJ_{name}.OVL").write_bytes(data)
                    paged = paged_overlay_path(build, "SHATRANJ", name)
                    paged.parent.mkdir(parents=True, exist_ok=True)
                    paged.write_bytes(data)
                return subprocess.run(
                    command,
                    cwd=root,
                    env=environment(cap),
                    capture_output=True,
                    text=True,
                    check=False,
                )

            self.assertEqual(builder_size(), "2048")
            self.assertEqual(run(2048).returncode, 0)
            self.assertNotEqual(run(2049).returncode, 0)
            self.assertEqual(builder_size(4096), "4096")
            output = root / "atlas.OVL"
            fixed_time = 1_000_000_000

            for cap in (4096, 8192):
                accepted = run(2049, cap)
                self.assertEqual(accepted.returncode, 0, accepted.stderr)
                original = output.read_bytes()
                os.utime(output, ns=(fixed_time, fixed_time))
                unchanged = run(2049, cap)
                self.assertEqual(unchanged.returncode, 0, unchanged.stderr)
                self.assertEqual(output.read_bytes(), original)
                self.assertEqual(output.stat().st_mtime_ns, fixed_time)
                changed = run(2050, cap)
                self.assertEqual(changed.returncode, 0, changed.stderr)
                self.assertNotEqual(output.read_bytes(), original)
                self.assertNotEqual(output.stat().st_mtime_ns, fixed_time)
            self.assertNotEqual(run(4097, 4096).returncode, 0)

    def test_current_backend_composition(self):
        makefile = source("Makefile")

        for token in (
            "src/spectrum/transport/spxn_resident.c",
            "$(SPXN_DIR_ABS)/spxresolve.c",
            "$(SPXN_DIR_ABS)/spxn_stream.c",
            "$(SPXN_DIR_ABS)/spxn_rom.asm",
            "$(SPXN_DIR_ABS)/spxudp.c",
            "$(SPXN_DIR_ABS)/lib/spxtime/spxtime_parse_sntp.c",
            "$(SPXN_DIR_ABS)/spxudp.h",
            "$(SPXN_DIR_ABS)/spxtime.h",
            "$(SPXN_DIR_ABS)/spxn_rom.h",
            "$(SPXN_DIR_ABS)/spxn.h",
            "$(SPXN_DIR_ABS)/adapters/xfs_compat.asm",
            "NET_BACKEND=spectranext",
            "FS_BACKEND=xfs",
            "UART_BACKEND=none",
            "DAT_PLATFORM_FLAG := --spectranext",
            "RELEASE_DIR=$(RELEASE_DIR)/Spectranext",
        ):
            self.assertIn(token, makefile)
        resident_c = re.search(
            r"SPXN_RESIDENT_C := (?P<body>.*?)(?:\n[^ \t]|\Z)",
            makefile,
            re.DOTALL,
        ).group("body")
        resident_asm = re.search(
            r"SPXN_RESIDENT_ASM := (?P<body>.*?)(?:\n[^ \t]|\Z)",
            makefile,
            re.DOTALL,
        ).group("body")
        self.assertNotIn("spxresolve.c", resident_c)
        self.assertNotIn("xfs_compat.asm", resident_asm)
        self.assertIn("xfs_loader_spectranext.asm", resident_asm)
        self.assertIn("SPXN_RESOLVE_C", source("tools/build_overlays.py"))
        self.assertIn("SPXN_XFS_OVERLAY_ASM", source("tools/build_overlays.py"))
        self.assertNotIn("netchesszx_xfs.asm", makefile)
        self.assertNotIn("gen_spectranext_installer.py", makefile)
        tap_recipe = makefile[
            makefile.index("tap-spectranext:"):
            makefile.index("spectranext-size-report:")
        ]
        self.assertNotIn("max-allocs-per-node", tap_recipe)
        # One shared SDCC allocation budget for every target; no per-target
        # hard-coded value.
        self.assertEqual(makefile.count("-Cs--max-allocs-per-node"), 1)
        self.assertIn("-Cs--max-allocs-per-node$(MAX_ALLOCS_PER_NODE)", makefile)
        self.assertEqual(
            re.findall(r"max-allocs-per-node(?:[= ]\"?)?([^\s\"\\]+)", makefile),
            ["$(MAX_ALLOCS_PER_NODE)"] * makefile.count("max-allocs-per-node"),
        )

    def test_pageb_overlay_backend_contract(self):
        makefile = source("Makefile")
        loader = source("asm/esxdos/overlay_loader.asm").lower()
        platform = source("src/spectrum/platform/platform.c").lower()
        time_config = source("asm/overlay/time_config/entry_time_config.asm").lower()

        self.assertIn("overlay_block_size=4096", makefile.lower())
        self.assertIn("overlay_size_limit=4096", makefile.lower())
        self.assertIn("-dspxn_rom_held", makefile.lower())
        self.assertIn("-dspxn_rom_held_external", makefile.lower())
        for token in (
            "_overlay_code_slot equ 0x2000",
            "_spxn_overlay_page_table equ 0x6800",
            "org 0x6e00",
            "spxn_overlay_stage equ 0x6820",
            "spxn_overlay_chunk equ 1150",
            "spxn_overlay_chunk_size equ spxn_overlay_stage + spxn_overlay_chunk",
            "call spxn_reserve_page",
            "call ovl_read_chunked",
            "call spxn_set_page_b",
            "call spxn_push_page_b",
            "call spxn_pop_page_b",
            "call spxn_free_page",
            "ld bc, ovl_spxn_return",
        ):
            self.assertIn(token, loader)
        self.assertNotIn("spxn_service", loader)
        self.assertIn("_spxn_rom_held equ ovl_atlas_file_fingerprint + 3", loader)
        self.assertIn("call _spxn_xfs_init", loader)
        self.assertIn("--low-code-bin", makefile.lower())
        self.assertIn("spxn_low_org := 0x6ca0", makefile.lower())
        self.assertIn("spxn_boot_org equ 0x6ca0", loader)
        self.assertNotRegex(loader, r"\bout\s*\([^)]*0[013]3b")
        self.assertRegex(loader, r"ovl_spxn_map:[\s\S]*?call spxn_pagein[\s\S]*?call spxn_push_page_b")
        self.assertRegex(loader, r"ovl_spxn_return:[\s\S]*?call spxn_pop_page_b[\s\S]*?call spxn_pageout")
        self.assertIn(
            "ld (_spxn_rom_held), a\novl_spxn_frame_done:", loader
        )
        return_block = loader[loader.index("ovl_spxn_return:"):
                              loader.index("_spectrum_spxn_frame_wait:")]
        self.assertIn("ld (ovl_spxn_return_value), hl", return_block)
        self.assertIn("ld hl, (ovl_spxn_return_value)", return_block)
        self.assertNotIn("ld h, 0", return_block)
        self.assertIn("spectrum_spxn_frame_wait();", platform)
        self.assertLess(
            loader.index("ld a, (ovl_call_active)"),
            loader.index("ld (ovl_id), hl"),
        )
        self.assertIn(
            "call spxn_pagein\n    ld a, (ovl_spxn_page_count)\n    ld b, a",
            loader,
        )
        # No RTC: the ROM call stays in Classic's MQTT_TX probe.
        self.assertNotIn("rst 8", time_config)

    def test_manifest_routes_current_driver(self):
        manifest = json.loads(source("packaging/spectranext/port.json"))

        self.assertEqual(manifest["schema"], 2)
        self.assertEqual(manifest["product"]["stem"], "SHATRANJ")
        self.assertEqual(
            manifest["checks"]["spectranext"],
            [["make", "tap-spectranext", "SPXN_DIR={spectranext}/driver"]],
        )
        self.assertTrue(all(manifest["capabilities"].values()))

    def test_spectranext_clock_startup_contract(self):
        app = source("src/spectrum/app/app.c")
        makefile = source("Makefile")

        clock_ui = re.search(
            r"#ifndef NETCHESSZX_SPECTRANEXT\s+"
            r"static void preflight_clock_line.*?CLOCK WAIT.*?"
            r"CLOCK OK.*?CLOCK FAIL.*?#endif",
            app,
            re.DOTALL,
        )
        self.assertIsNotNone(clock_ui)

        connection_start = re.search(
            r"static\s+uint8_t\s+connection_preflight_run\s*\(", app
        )
        self.assertIsNotNone(connection_start)
        connection_end = re.search(
            r"static\s+void\s+status_show_connection_setup\s*\(",
            app[connection_start.start() :],
        )
        self.assertIsNotNone(connection_end)
        connection = app[
            connection_start.start() : connection_start.start() + connection_end.start()
        ]
        self.assertRegex(connection, r"if\s*\(\s*!quiet\s*&&")
        self.assertRegex(connection, r"\bclock_sync_run\s*\(")
        self.assertRegex(
            connection,
            r"#ifdef NETCHESSZX_SPECTRANEXT\s+"
            r"\(void\)clock_sync_run\(\);\s+#else\s+"
            r"preflight_clock_run\(\);\s+#endif",
        )

        main = app[app.index("int main(void)") :]
        setup = re.search(
            r"config_state\s*=\s*session_setup_run\s*\(\s*config_state\b[^;]*\)\s*;",
            main,
        )
        preflight_call = re.search(
            r"while\s*\(\s*!\s*connection_preflight_run\s*\(\s*warm_restart\s*\)\s*\)",
            main,
        )
        self.assertIsNotNone(setup)
        self.assertIsNotNone(preflight_call)
        self.assertLess(preflight_call.start(), setup.start())

        after_setup = main[setup.end() :]
        before_setup = main[: setup.start()]
        self.assertNotIn("clock_sync_run", after_setup)
        self.assertIn("spectrum_link_clock_retry_start();", before_setup)
        self.assertIn("spectrum_link_clock_retry_cancel();", after_setup)
        self.assertNotIn("netchesszx_timezone != warm_restart", after_setup)

        self.assertRegex(
            makefile,
            r"(?m)^\s*TIME_HOST\s*\?=\s*time\.google\.com\s*$",
        )
        spectranext_flags = re.search(
            r"ifeq\s*\(\s*\$\(NET_BACKEND\)\s*,\s*spectranext\s*\)"
            r".*?^\s*ZX_TARGET_CFLAGS\s*\+=.*?^\s*endif\s*$",
            makefile,
            re.DOTALL | re.MULTILINE,
        )
        self.assertIsNotNone(spectranext_flags)
        self.assertIn("-DNETCHESSZX_TZ=0", spectranext_flags.group(0))
        self.assertEqual(makefile.count("-DNETCHESSZX_TZ=0"), 1)

    def test_connection_setup_keeps_the_visible_board(self):
        app = source("src/spectrum/app/app.c")
        main = app[app.index("int main(void)") :]
        setup_match = re.search(
            r"connection_setup:\s*(?P<body>.*?)"
            r"(?=\bif\s*\(\s*netchesszx_transport_is_mqtt\s*\(\s*\)\s*\))",
            main,
            re.DOTALL,
        )
        self.assertIsNotNone(setup_match)
        setup = setup_match.group("body")

        session = re.search(
            r"\bconfig_state\s*=\s*session_setup_run\s*"
            r"\(\s*config_state\b[^;]*\)\s*;",
            setup,
        )
        self.assertIsNotNone(session)
        after_session = setup[session.end() :]

        board = re.search(
            r"\bspectrum_board_reset\s*\(\s*\)\s*;.*?"
            r"\bspectrum_gui_set_board_snapshot\s*\(\s*"
            r"spectrum_board_cells\s*\(\s*\)\s*\)\s*;",
            after_session,
            re.DOTALL,
        )
        self.assertIsNotNone(board)
        after_board = after_session[board.end() :]

        restore_side = re.search(
            r"\bspectrum_gui_restore_side_panels\s*\(\s*\)\s*;",
            after_board,
        )
        self.assertIsNotNone(restore_side)
        self.assertNotIn("spectrum_gui_restore_board_area", after_board[: restore_side.start()])

    def test_installer_output_is_replaced_only_after_staging_succeeds(self):
        makefile = source("Makefile")
        target = re.search(
            r"(?ms)^spectranext-port-build:.*?\n(?P<body>(?:\t.*\n)+)",
            makefile,
        )
        self.assertIsNotNone(target)
        body = target.group("body")
        self.assertIn('stage="$$out.stage"', body)
        self.assertIn('previous="$$out.previous"', body)
        self.assertLess(body.index('installer \\'), body.index('mv "$$out" "$$previous"'))
        self.assertIn('if mv "$$stage" "$$out"', body)
        self.assertIn('mv "$$previous" "$$out"', body)


if __name__ == "__main__":
    unittest.main()
