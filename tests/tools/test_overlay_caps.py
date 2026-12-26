#!/usr/bin/env python3
"""Negative checks for overlay resident-symbol capabilities."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BANNED = (
    "spectrum_board_apply_trusted_move",
    "spectrum_gui_add_chat",
    "spectrum_gui_add_move",
    "netchesszx_session_format_busy",
)


def run_checker(fixture: Path, policy: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [
            sys.executable,
            str(ROOT / "tools" / "check_overlay_caps.py"),
            "--root",
            str(fixture),
            "--policy",
            str(policy),
        ],
        capture_output=True,
        text=True,
        check=False,
    )


def main() -> int:
    with tempfile.TemporaryDirectory() as tmp:
        fixture = Path(tmp)
        session = fixture / "src" / "spectrum" / "session"
        session.mkdir(parents=True)
        connect = session / "mqtt_connect_actions_ovl.c"
        tx = session / "mqtt_tx_actions_ovl.c"
        connect.write_text("spectrum_append_text\n", encoding="utf-8")
        tx.write_text("spectrum_net_mqtt_presence_payload\n", encoding="utf-8")
        policy = fixture / "policy.json"
        policy.write_text(
            json.dumps(
                {
                    "overlays": {
                        "mqtt_connect": {"allowed_caps": ["text"]},
                        "mqtt_tx": {"allowed_caps": ["net"]},
                    }
                }
            ),
            encoding="utf-8",
        )

        result = run_checker(fixture, policy)
        assert result.returncode == 0, result.stderr

        # C includes inherit their overlay's policy, including shared cyclic headers.
        included = session / "calls.inc"
        header = fixture / "src" / "common" / "calls.h"
        header.parent.mkdir(parents=True)
        included.write_text('#include "common/calls.h"\nspectrum_gui_set_status(0);\n',
                            encoding="utf-8")
        header.write_text(
            '#include "../spectrum/session/calls.inc"\n'
            'void spectrum_gui_add_chat(char who, const char *text);\n'
            '#define UNUSED_CALL spectrum_gui_add_chat\n'
            'static uint8_t helper(void) {\n'
            '    return spectrum_key_poll();\n}\n',
            encoding="utf-8",
        )
        connect.write_text('#include "calls.inc"\n', encoding="utf-8")
        tx.write_text('#include "calls.inc"\n', encoding="utf-8")
        result = run_checker(fixture, policy)
        assert result.returncode == 1
        for overlay in ("mqtt_connect", "mqtt_tx"):
            assert (f"overlay {overlay}: src/common/calls.h imports "
                    "spectrum_key_poll (input)") in result.stderr
            assert (f"overlay {overlay}: src/spectrum/session/calls.inc imports "
                    "spectrum_gui_set_status (gui)") in result.stderr
        assert "spectrum_gui_add_chat" not in result.stderr
        included.write_text('#include "common/calls.h"\n', encoding="utf-8")

        header.write_text(
            '#include "../spectrum/session/calls.inc"\n'
            '#define CALL_ALIAS CALL\n'
            '#define CALL() \\\n    spectrum_append_text(0, 0)\n'
            'static void helper(void) { CALL_ALIAS(); }\n',
            encoding="utf-8",
        )
        result = run_checker(fixture, policy)
        assert result.returncode == 1
        assert ("overlay mqtt_tx: src/common/calls.h imports "
                "spectrum_append_text (text)") in result.stderr
        assert "overlay mqtt_connect:" not in result.stderr
        header.write_text("static void helper(void) { spectrum_key_poll(); }\n",
                          encoding="utf-8")
        policy_data = json.loads(policy.read_text(encoding="utf-8"))
        for overlay in ("mqtt_connect", "mqtt_tx"):
            policy_data["overlays"][overlay]["allowed_caps"].append("input")
        policy.write_text(json.dumps(policy_data), encoding="utf-8")
        result = run_checker(fixture, policy)
        assert result.returncode == 0, result.stderr
        header.write_text("static void helper(void) { spectrum_gui_add_chat(0, 0); }\n",
                          encoding="utf-8")
        result = run_checker(fixture, policy)
        assert result.returncode == 1
        assert "imports spectrum_gui_add_chat (banned)" in result.stderr
        connect.write_text("spectrum_append_text\n", encoding="utf-8")
        tx.write_text("spectrum_net_mqtt_presence_payload\n", encoding="utf-8")

        # ASM INCLUDE uses ASM EXTERN matching, even when the include is outside asm/overlay.
        assembly = fixture / "asm/overlay/mqtt_connect/probe.asm"
        assembly.parent.mkdir(parents=True)
        assembly.write_text('INCLUDE "asm/shared.inc"\n', encoding="utf-8")
        asm_header = fixture / "asm/shared.inc"
        asm_header.write_text('INCLUDE "shared.inc"\nEXTERN _spectrum_uart_flush\n',
                              encoding="utf-8")
        result = run_checker(fixture, policy)
        assert result.returncode == 1
        assert ("overlay mqtt_connect: asm/shared.inc imports "
                "_spectrum_uart_flush (uart)") in result.stderr
        asm_header.write_text("EXTERN _spectrum_append_text\n", encoding="utf-8")
        result = run_checker(fixture, policy)
        assert result.returncode == 0, result.stderr

        setup = fixture / "src" / "spectrum" / "overlay" / "setup_ovl.c"
        setup.parent.mkdir(parents=True)
        setup.write_text("\n".join(BANNED), encoding="utf-8")
        setup_asm = fixture / "asm/overlay/setup/entry_setup.asm"
        setup_asm.parent.mkdir(parents=True)
        setup_asm.write_text(
            "EXTERN _netchesszx_session_format_busy\nEXTERN ovl_read_chunked\n",
            encoding="utf-8",
        )
        policy_data = json.loads(policy.read_text(encoding="utf-8"))
        policy_data["overlays"]["setup"] = {"allowed_caps": ["board", "gui"]}
        policy.write_text(json.dumps(policy_data), encoding="utf-8")
        connect.write_text(
            "spectrum_append_text\nspectrum_gui_set_status\n"
            + "\n".join(BANNED[:2]),
            encoding="utf-8",
        )
        tx.write_text(
            "spectrum_net_mqtt_presence_payload\n" + BANNED[2], encoding="utf-8"
        )
        result = run_checker(fixture, policy)
        assert result.returncode == 1
        for symbol, overlay, source in (
            (BANNED[0], "mqtt_connect", connect),
            (BANNED[1], "mqtt_connect", connect),
            (BANNED[2], "mqtt_tx", tx),
        ):
            rel = source.relative_to(fixture).as_posix()
            assert f"overlay {overlay}: {rel} imports {symbol} (banned)" in result.stderr
        setup_rel = setup.relative_to(fixture).as_posix()
        for symbol in BANNED:
            assert f"overlay setup: {setup_rel} imports {symbol} (banned)" in result.stderr
        assert (f"overlay setup: {setup_asm.relative_to(fixture).as_posix()} imports "
                "_netchesszx_session_format_busy (banned)") in result.stderr
        assert (f"overlay setup: {setup_asm.relative_to(fixture).as_posix()} imports "
                "ovl_read_chunked (resident)") in result.stderr
        assert (
            "overlay mqtt_connect: "
            f"{connect.relative_to(fixture).as_posix()} imports "
            "spectrum_gui_set_status (gui)"
        ) in result.stderr

        connect.write_text("spectrum_append_text\n", encoding="utf-8")
        tx.write_text("spectrum_net_mqtt_presence_payload\n", encoding="utf-8")
        setup.write_text("spectrum_gui_set_status\n", encoding="utf-8")
        setup_asm.write_text("", encoding="utf-8")
        unassigned = session / "future_actions_ovl.c"
        unassigned.write_text("spectrum_append_text\n", encoding="utf-8")
        result = run_checker(fixture, policy)
        assert result.returncode == 1
        assert (
            f"unassigned overlay source: {unassigned.relative_to(fixture).as_posix()}"
            in result.stderr
        )
        unassigned.unlink()
        # Any overlay source outside the known folders and names is reported,
        # every symbol of an EXTERN list counts, and a shared source answers
        # to each overlay that links it.
        unknown = fixture / "asm/overlay/future/probe.asm"
        unknown.parent.mkdir(parents=True)
        unknown.write_text("", encoding="utf-8")
        result = run_checker(fixture, policy)
        assert result.returncode == 1
        assert "unassigned overlay source: asm/overlay/future/probe.asm" in result.stderr
        unknown.unlink()
        assembly = fixture / "asm/overlay/mqtt_connect/probe.asm"
        assembly.write_text(
            "EXTERN _spectrum_append_text, _spectrum_uart_flush ; two\n", encoding="utf-8")
        shared = fixture / "asm/overlay/edit/edit_buf.asm"
        shared.parent.mkdir(parents=True)
        shared.write_text("EXTERN _edit_len, _edit_pos\n", encoding="utf-8")
        result = run_checker(fixture, policy)
        assert result.returncode == 1 and "unassigned" not in result.stderr
        assert ("overlay mqtt_connect: asm/overlay/mqtt_connect/probe.asm imports "
                "_spectrum_uart_flush (uart)") in result.stderr
        for group in ("setup", "time_config"):
            assert (f"overlay {group}: asm/overlay/edit/edit_buf.asm imports "
                    "_edit_pos (resident)") in result.stderr
        assembly.unlink()
        shared.unlink()
        # Every new study group must be checked in both C and ASM sources.
        for group in ("review_io", "review", "study", "review_pgn",
                      "pgn_text", "pgn_tag", "pgn_san"):
            source = setup.parent / f"{group}_ovl.c"
            source.write_text("spectrum_uart_flush\n", encoding="utf-8")
            assembly = fixture / f"asm/overlay/{group}/probe.asm"
            assembly.parent.mkdir(parents=True)
            assembly.write_text("EXTERN _spectrum_uart_flush\n", encoding="utf-8")
            result = run_checker(fixture, policy)
            for path, symbol in ((source, "spectrum_uart_flush"),
                                 (assembly, "_spectrum_uart_flush")):
                assert (f"overlay {group}: {path.relative_to(fixture).as_posix()} "
                        f"imports {symbol} (uart)") in result.stderr
            source.unlink()
            assembly.unlink()
    print("Overlay capability negative check ok")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
