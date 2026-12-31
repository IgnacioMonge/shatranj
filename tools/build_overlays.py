#!/usr/bin/env python3
"""Assemble Shatranj overlays incrementally and optionally check one overlay's size.

The overlay recipe used to live in a shell script because a Make
recipe is one Windows command line (8191 characters). This file keeps that
work off the Make command line. Objects are rebuilt only when their sources
change; a moved resident symbol (overlay_defs.asm) only relinks. C overlays also
watch src/common and src/spectrum headers and this builder.
`make overlay-size OVERLAY=SETUP` refreshes the config stamp, rebuilds one
overlay against an existing map, and refuses a stamp newer than that map.
"""

from __future__ import annotations

import argparse
import json
import re
import os
import shlex
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

sys.dont_write_bytecode = True

_TOOLS = Path(__file__).resolve().parent
if str(_TOOLS) not in sys.path:
    sys.path.insert(0, str(_TOOLS))

from gen_overlay_atlas import (  # noqa: E402
    BLOCK_SIZE, ORDER, PAGE_SIZE, paged_overlay_path, place_overlays, replace_if_changed,
)
from gen_overlay_defs import EDITOR_PRIVATE_SYMBOLS, SETUP_PRIVATE_SYMBOLS, parse_map  # noqa: E402
from gen_xfs_overlay_adapters import OVERLAY_ENTRIES as XFS_OVERLAY_ENTRIES  # noqa: E402
from gen_xfs_overlay_adapters import overlay_adapter_path  # noqa: E402

ROOT = _TOOLS.parent
BUILDER_PATH = Path(__file__).resolve()


@dataclass(frozen=True)
class OverlaySpec:
    name: str
    asm: tuple[str, ...]
    c_sources: tuple[tuple[str, tuple[str, ...]], ...]
    extra_inputs: tuple[str, ...] = ()
    local_symbols: tuple[str, ...] = ()
    # Extra z80asm -D flags for this overlay's ASM objects only.
    asm_defines: tuple[str, ...] = ()
    # Resolve new cold-only runtime helpers locally, without pulling them resident.
    link_libc: bool = False

    def excluded_resident_symbols(self) -> tuple[str, ...]:
        return self.local_symbols + (
            () if self.name == "INPUT_EDIT" else EDITOR_PRIVATE_SYMBOLS
        ) + (
            () if self.name in ("MENU_CONFIG", "SETUP", "INPUT_EDIT", "TIME_CONFIG")
            else SETUP_PRIVATE_SYMBOLS
        )


SPXN_XFS_LOCAL_SYMBOLS = (
    "_spxn_xfs_dir_scratch",
    "_spxn_xfs_state_end",
    "_esx_handle",
    "_esx_buf",
    "_esx_count",
    "_esx_result",
)


# SDCC's allocator explodes on study_ovl.c above budget 10000 and the code is
# not smaller: 3000 built 1547 B in 4 s, 50000 built 1572 B in 382 s (Classic;
# Next and SpectraNext also lose 25 B). Later flags win. Re-measure if it grows.
STUDY_C_FLAGS = ("-Cs--max-allocs-per-node3000",)


def env_value(env: dict[str, str], name: str) -> str:
    return env.get(name, "").strip()


def env_paths(env: dict[str, str], name: str) -> tuple[str, ...]:
    return tuple(part for part in env_value(env, name).split() if part)


def overlay_block_size(env: dict[str, str]) -> int:
    raw = env_value(env, "OVERLAY_BLOCK_SIZE")
    size = int(raw, 0) if raw else BLOCK_SIZE
    if size not in (2048, 4096, 8192):
        raise SystemExit(f"invalid OVERLAY_BLOCK_SIZE: {size}")
    return size


def overlay_size_limit(env: dict[str, str], block_size: int) -> int:
    raw = env_value(env, "OVERLAY_SIZE_LIMIT")
    size = int(raw, 0) if raw else block_size
    if size <= 0 or size > block_size:
        raise SystemExit(f"invalid OVERLAY_SIZE_LIMIT: {size}")
    return size


def xfs_adapter(xfs_overlay: tuple[str, ...], name: str) -> tuple[str, ...]:
    """The XFS adapter NAME links: its own aggregate of the entries it calls
    (tools/gen_xfs_overlay_adapters.py), else the driver's whole adapter."""
    if not xfs_overlay or name not in XFS_OVERLAY_ENTRIES:
        return xfs_overlay
    return (overlay_adapter_path(Path(xfs_overlay[0]), name).as_posix(),)


def overlay_specs(env: dict[str, str]) -> list[OverlaySpec]:
    next_ui = "-DNETCHESSZX_NEXT" in shlex.split(env_value(env, "ZX_OVL_CFLAGS"))
    spectranext = "-DNETCHESSZX_SPECTRANEXT" in shlex.split(env_value(env, "ZX_OVL_CFLAGS"))
    next_flow = ("asm/uart/next_flow.asm",) if next_ui else ()
    next_flow_inputs = ("asm/vendor/uartzx/src/next_flow.inc",) if next_ui else ()
    layout_inputs = (
        (Path(env_value(env, "BUILD_DIR") or "build") / "ui_layout.inc").as_posix(),
        f"src/spectrum/ui/layout_{'next' if next_ui else 'zx'}.h",
        "src/spectrum/ui/log_contract.h",
    )
    edit_buf = env_value(env, "EDIT_BUF_OVL") or "asm/overlay/edit/edit_buf.asm"
    esx_common = env_paths(env, "ESX_COMMON_ASM")
    esx_fileui = env_paths(env, "ESX_FILEUI_ASM")
    esx_saveload = env_paths(env, "ESX_SAVELOAD_ASM")
    # Three independent capabilities: the JOURNAL overlay is packaged, the
    # resident hook (ASM append inside SAVELOAD) is enabled, and the STJ1
    # codec replaces the C LOAD/SAVE inside SAVELOAD.
    journal_extra = "JOURNAL" in env_value(env, "ATLAS_EXTRA").split()
    recovery_extra = "RECOVERY" in env_value(env, "ATLAS_EXTRA").split()
    journal_hook = env_value(env, "JOURNAL_HOOK").strip() == "1"
    stj_saveload = env_value(env, "STJ_SAVELOAD").strip() == "1"
    # The journal owns SHATJRNL.* (read/write TMP); CONFIG keeps esx_saveload.
    esx_journal = (
        ("asm/esxdos/esx_journal.asm",)
        if esx_saveload and (journal_extra or journal_hook)
        else ()
    )
    saveload_esx = esx_journal if journal_hook else esx_saveload
    saveload_journal = (
        ("asm/overlay/saveload/journal_append.asm",
         "asm/overlay/saveload/game_stats.asm") if journal_hook else ()
    )
    atomic = env_paths(env, "SPXN_ATOMIC_SRC")
    resolve_c = env_paths(env, "SPXN_RESOLVE_C")
    connect_c = ("src/spectrum/overlay/spxn_connect_ovl.c", ("-DSPXN_Z80_IO",))
    match_c = env_paths(env, "SPXN_MATCH_C")
    xfs_overlay = env_paths(env, "SPXN_XFS_OVERLAY_ASM")
    if stj_saveload:
        saveload_stj = (
            "asm/overlay/journal/stj_codec.asm",
            "asm/overlay/journal/stj_saveload.asm",
        ) + (() if xfs_overlay else ("asm/esxdos/esx_fseek_set.asm",))
    else:
        saveload_stj = ()
    # XFS targets have no F_SYNC/F_SEEK esxDOS wrappers; the adapter owns them.
    saveload_esxdos = () if xfs_overlay else ("asm/esxdos/esx_fsync.asm",)
    # Game recovery: RECOVERY writes checkpoints; the cold resume probe/stage
    # rides in CONTROL, which has the room. Both share the slot store.
    # SpectraNext links the XFS adapter instead of the esxDOS wrappers and
    # writes checkpoints with the product's atomic replace (no F_SYNC).
    recovery_store = ("asm/overlay/recovery/rcv_store.asm",)
    recovery_fs = esx_saveload or xfs_overlay
    control_resume = (
        (
            *recovery_store,
            "asm/overlay/recovery/rcv_resume.asm",
            *(esx_saveload or xfs_adapter(xfs_overlay, "CONTROL")),
        )
        if recovery_extra and recovery_fs and journal_hook
        else ()
    )
    # The move-list replay of SHATJRNL.NEW rides in SAVELOAD's journal append
    # (Classic, Next); SpectraNext's SAVELOAD is full, so RECOVERY hosts it.
    journal_replay = ("asm/overlay/journal/journal_replay.inc",)
    recovery_replay = (
        ("asm/overlay/recovery/rcv_replay.asm",)
        if xfs_overlay and journal_hook
        else ()
    )
    recovery_asm = (
        "asm/overlay/recovery/entry_recovery.asm",
        *recovery_store,
        *recovery_replay,
        *(esx_saveload or xfs_adapter(xfs_overlay, "RECOVERY")),
        *(() if xfs_overlay else ("asm/esxdos/esx_fsync.asm",)),
    )
    recovery_c = (
        ("src/spectrum/overlay/recovery_ovl.c", ()),
        ("src/spectrum/overlay/recovery_clock_ovl.c", ()),
        ("src/spectrum/overlay/restore_ovl.c",
         ("-DNETCHESSZX_RESTORE_BUILD_ONLY",)),
        *((src, ()) for src in (atomic if xfs_overlay else ())),
    )
    xfs_locals = SPXN_XFS_LOCAL_SYMBOLS if xfs_overlay else ()
    clock_c = env_paths(env, "SPXN_CLOCK_C")
    clock_headers = env_paths(env, "SPXN_CLOCK_HEADERS")
    mqtt_flags = tuple(shlex.split(env_value(env, "MQTT_CONNECT_OVL_CFLAGS")))
    config_flags = tuple(shlex.split(env_value(env, "CONFIG_OVL_CFLAGS")))
    clock_flags = tuple(shlex.split(env_value(env, "SPXN_CLOCK_OVL_CFLAGS")))

    specs = [
        OverlaySpec(
            "RULES",
            ("asm/overlay/rules/entry_rules.asm", "asm/overlay/rules/rules_stub.asm"),
            (),
            ("asm/app/board_hints_contract.inc", "asm/app/rules_hints_coordinator.inc",
             "asm/app/rules_hints_state.inc", "asm/spectrum/rules_hints_view.inc"),
        ),
        OverlaySpec(
            "BOARD",
            ("asm/overlay/board/entry_board.asm", "asm/overlay/board/helpers.asm",
             "asm/overlay/review_io/file_ports.asm", *(
                 xfs_adapter(xfs_overlay, "BOARD")
                 or ("asm/esxdos/esx_fileio_spectalk.asm",))),
            (("src/spectrum/overlay/board_apply_ovl.c", ()),
             ("src/spectrum/overlay/review_notes_ovl.c", ())),
            ("src/spectrum/board/board_apply_impl.h",),
            SPXN_XFS_LOCAL_SYMBOLS if xfs_overlay else (),
            ("-DSTUDY_NOTES_IO",) + (() if xfs_overlay else
                ("-DESX_NO_CREATE_NEW", "-DESX_NO_MKDIR")),
            link_libc=True,
        ),
        OverlaySpec(
            "GUI_LOG",
            ("asm/overlay/gui_log/entry_gui_log.asm",),
            (("src/spectrum/overlay/gui_log_ovl.c", ()),),
        ),
        OverlaySpec(
            "MQTT_CONNECT",
            ("asm/overlay/mqtt_connect/entry_mqtt_connect.asm",) + next_flow,
            (
                ("src/spectrum/overlay/mqtt_connect_ovl.c", mqtt_flags),
                *((connect_c,) if spectranext else ()),
                *((src, ()) for src in resolve_c),
            ),
            ("src/spectrum/session/mqtt_connect_actions_ovl.c",
             "src/spectrum/session/mqtt_presence_ovl.c",
             "src/common/protocol/mqtt_session_presence.inc",
             "src/spectrum/transport/mqtt_build.inc") + next_flow_inputs + (
                ("src/spectrum/transport/esp_prompt.inc",
                 "src/spectrum/transport/mqtt_stream_mode.inc",
                 "src/spectrum/platform/uart_flush.inc")
             ),
        ),
        OverlaySpec(
            "MQTT_TX",
            ("asm/overlay/mqtt_tx/entry_mqtt_tx.asm",
             *(("asm/overlay/mqtt_tx/rtc_probe.asm",)
               if not (next_ui or spectranext) else ())),
            (
                ("src/spectrum/overlay/mqtt_tx_ovl.c", ()),
            ),
            ("src/spectrum/session/mqtt_tx_actions_ovl.c",
             "src/spectrum/transport/mqtt_build.inc"),
        ),
        # SpectraNext DIRECT keeps only the data phase; LINK below sets the
        # link up.
        OverlaySpec(
            "DIRECT",
            ("asm/overlay/direct/entry_direct_spectranext.asm" if spectranext
             else "asm/overlay/direct/entry_direct.asm",) + next_flow,
            (("src/spectrum/overlay/direct_ovl.c",
              ("-DDIRECT_OVL_DATA",) if spectranext else ()),),
            (*(str(Path(src).with_suffix(".h")) for src in match_c),
             "src/spectrum/session/direct_handshake_ovl.c") if spectranext
            else ("src/spectrum/overlay/direct_passive.inc",
                  "src/spectrum/session/direct_handshake_ovl.c") + next_flow_inputs,
        ),
        OverlaySpec(
            "MENU_CONFIG",
            ("asm/overlay/menu_config/entry_menu_config.asm",),
            (),
            layout_inputs + (("assets/next/theme_constants.asm", "assets/next/piece_set_menu.asm")
                             if next_ui else ()),
        ),
        OverlaySpec(
            "MENU_LOGIC",
            ("asm/overlay/menu_logic/entry_menu_logic.asm",),
            (("src/spectrum/overlay/status_ovl.c", ()),),
            ("src/spectrum/ui/help_keys.inc",
             "asm/overlay/menu_logic/changelog.asm",
             "asm/overlay/menu_logic/help_render.asm"),
        ),
        OverlaySpec(
            "SETUP",
            ("asm/overlay/setup/entry_setup.asm", edit_buf),
            (),
        ),
        OverlaySpec(
            "INPUT_EDIT",
            (
                "asm/overlay/input_edit/entry_input_edit.asm",
                "asm/overlay/input_edit/setup_edit_line.asm",
            ),
            (("src/spectrum/overlay/input_edit_ovl.c", ()),),
            ("src/spectrum/ui/chess_promotion.inc", "src/spectrum/ui/editor.h"),
        ),
        OverlaySpec(
            "SAVELOAD",
            (
                "asm/overlay/saveload/entry_saveload.asm",

                *saveload_esx,
                *saveload_journal,
                *saveload_stj,
                *saveload_esxdos,
                *xfs_adapter(xfs_overlay, "SAVELOAD"),
            ),
            (),
            esx_common
            + (journal_replay if saveload_journal and not xfs_overlay else ()),
            SPXN_XFS_LOCAL_SYMBOLS if xfs_overlay else (),
            # The journal append truncates TMP and the STJ codec creates its
            # file; neither makes /SYS.
            asm_defines=()
            if xfs_overlay
            else () if stj_saveload
            else ("-DESX_NO_CREATE_NEW",),
        ),
        OverlaySpec(
            "RESTORE",
            ("asm/overlay/restore/entry_restore.asm",),
            (("src/spectrum/overlay/restore_ovl.c", ()),
             ("src/spectrum/overlay/review_info_ovl.c", ())),
            ("src/spectrum/overlay/restore_codec.inc",),
        ),
        # ABOUT borrows the retained DAT through the resident seam; a local XFS
        # adapter would VCLOSE it on close and break the next borrow.
        OverlaySpec(
            "ABOUT",
            ("asm/overlay/about/entry_about.asm",),
            (),
        ),
        OverlaySpec(
            "FILEUI",
            (
                "asm/overlay/fileui/entry_fileui.asm",
                *esx_fileui,
                *xfs_adapter(xfs_overlay, "FILEUI"),
            ),
            (("src/spectrum/overlay/fileui_ovl.c", ()),),
            esx_common,
            SPXN_XFS_LOCAL_SYMBOLS if xfs_overlay else (),
            link_libc=bool(xfs_overlay),
        ),
        OverlaySpec(
            "CONTROL",
            (
                "asm/overlay/control/entry_control.asm",
                *control_resume,
            ),
            (
                ("src/spectrum/overlay/control_ovl.c", ()),
            ),
            (esx_common + ("asm/overlay/recovery/rcv_layout.inc",))
            if control_resume else (),
            xfs_locals if control_resume else (),
            asm_defines=() if xfs_overlay else ("-DESX_NO_CREATE_NEW", "-DESX_NO_MKDIR"),
        ),
        OverlaySpec(
            "CONFIG",
            (
                "asm/overlay/config/entry_config.asm",
                *esx_saveload,
                *xfs_adapter(xfs_overlay, "CONFIG"),
            ),
            (
                ("src/spectrum/overlay/config_ovl.c", config_flags),
            ),
            esx_common,
            SPXN_XFS_LOCAL_SYMBOLS if xfs_overlay else (),
            asm_defines=() if xfs_overlay else ("-DESX_NO_CREATE", "-DESX_NO_MKDIR"),
        ),
        OverlaySpec(
            "TIME_CONFIG",
            ("asm/overlay/time_config/entry_time_config.asm", edit_buf),
            (),
            ("asm/session/identity_setup.inc", *layout_inputs),
        ),
    ]
    if journal_extra:
        specs.append(
            OverlaySpec(
                "JOURNAL",
                (
                    "asm/overlay/journal/entry_journal.asm",
                    "asm/overlay/journal/stj_codec.asm",
                    "asm/overlay/journal/stj_saveload.asm",
                    *esx_journal,
                    "asm/esxdos/esx_fsync.asm",
                    "asm/esxdos/esx_fseek_set.asm",
                    *xfs_overlay,
                ),
                (),
                esx_common,
                SPXN_XFS_LOCAL_SYMBOLS if xfs_overlay else (),
                asm_defines=(),
            )
        )
    # SpectraNext keeps TIME at id 17 and LINK at 18 (ATLAS_EXTRA="TIME LINK
    # RECOVERY").
    if clock_c:
        specs.append(
            OverlaySpec(
                "TIME",
                ("asm/overlay/time/entry_time.asm",),
                (
                    ("src/spectrum/overlay/time_ovl.c", clock_flags),
                    *((src, clock_flags) for src in clock_c),
                    *((src, ()) for src in resolve_c),
                ),
                clock_headers,
            )
        )
    if spectranext:
        # DIRECT's link setup: TCP listen, connect and accept, MATCH lobby and
        # picker.
        specs.append(
            OverlaySpec(
                "LINK",
                ("asm/overlay/direct/entry_link_spectranext.asm",
                 "asm/overlay/direct/match_picker.asm"),
                (
                    ("src/spectrum/overlay/direct_ovl.c", ("-DDIRECT_OVL_LINK",)),
                    ("src/spectrum/overlay/spxn_link_ovl.c", ()),
                    connect_c,
                    *((src, ()) for src in resolve_c),
                    # Channel 1: Setup's XFS and DNS calls cannot take a lobby reply.
                    *((src, ("-DSPXINFO_STRING_ONLY",) if Path(src).name == "spxinfo.c"
                       else ("-DSPXMATCH_CHANNEL1",))
                      for src in match_c),
                ),
                ("src/spectrum/overlay/match_picker.inc",)
                + tuple(str(Path(src).with_suffix(".h")) for src in match_c),
            )
        )
    if recovery_extra:
        specs.append(
            OverlaySpec(
                "RECOVERY",
                recovery_asm,
                recovery_c,
                esx_common + ("asm/overlay/recovery/rcv_layout.inc",
                              "src/spectrum/overlay/restore_codec.inc")
                + (journal_replay if recovery_replay else ()),
                xfs_locals,
                () if xfs_overlay else ("-DESX_NO_CREATE_NEW",),
            )
        )
    study_extra = set(env_value(env, "ATLAS_EXTRA").split())
    for name, stem in (("REVIEW_IO", "review_io"), ("REVIEW", "review"),
                       ("STUDY", "study"), ("REVIEW_PGN", "review_pgn")):
        if name not in study_extra:
            continue
        specs.append(OverlaySpec(
            name,
            ("asm/overlay/study/entry_study_spectranext.asm"
             if name == "STUDY" and xfs_overlay
             else f"asm/overlay/{stem}/entry_{stem}.asm",) + (
                ("asm/overlay/review_io/file_ports.asm", *(
                    xfs_adapter(xfs_overlay, "REVIEW_IO")
                    or ("asm/esxdos/esx_fileio_spectalk.asm",)))
                if name == "REVIEW_IO" else ()) + (
                ("asm/overlay/study/computer_stage.asm",)
                if name == "STUDY" and xfs_overlay else ()),
            ((f"src/spectrum/overlay/{stem}_ovl.c",
              STUDY_C_FLAGS if name == "STUDY" else ()),) + (
                (("src/common/savegame/journal.c", ("-DNETCHESSZX_JOURNAL_CRC_ONLY",)),)
                if name == "REVIEW" else ()),
            (),
            SPXN_XFS_LOCAL_SYMBOLS if name == "REVIEW_IO" and xfs_overlay else (),
            ("-DESX_NO_CREATE_NEW", "-DESX_NO_MKDIR")
            if name == "REVIEW_IO" and not xfs_overlay else (),
            link_libc=True,
        ))
    for name, stem, sources in (
        ("PGN_TEXT", "pgn_text", (("src/common/chess/pgn.c", ("-DNETCHESSZX_PGN_LEX_ONLY",)),)),
        ("PGN_TAG", "pgn_tag", (("src/common/chess/pgn_tags.c", ()),)),
        ("PGN_SAN", "pgn_san", (("src/common/chess/pgn_san.c", ()),)),
    ):
        if name in study_extra:
            specs.append(OverlaySpec(
                name, (f"asm/overlay/{stem}/entry_{stem}.asm",) + (
                    ("asm/overlay/storage/overwrite.asm",
                     *(esx_saveload or xfs_adapter(xfs_overlay, "PGN_TEXT")),
                     *(() if xfs_overlay else ("asm/esxdos/esx_fsync.asm",
                                               "asm/esxdos/esx_frename.asm")))
                    if name == "PGN_TEXT" else ()),
                sources + ((f"src/spectrum/overlay/{stem}_ovl.c", ()),),
                ("src/common/chess/pgn_tokens.inc",),
                SPXN_XFS_LOCAL_SYMBOLS if name == "PGN_TEXT" and xfs_overlay else (),
                ("-DESX_NO_CREATE", "-DESX_NO_MKDIR")
                if name == "PGN_TEXT" and not xfs_overlay else (),
                link_libc=True,
            ))
    if "REVIEW_FILES" in study_extra:
        # The FILE browser again, built for Setup review (see fileui_ovl.c).
        specs.append(OverlaySpec(
            "REVIEW_FILES",
            ("asm/overlay/review_files/entry_review_files.asm", *esx_fileui,
             *xfs_adapter(xfs_overlay, "REVIEW_FILES")),
            (("src/spectrum/overlay/fileui_ovl.c", ("-DFILEUI_REVIEW",)),),
            esx_common,
            SPXN_XFS_LOCAL_SYMBOLS if xfs_overlay else (),
            link_libc=True,
        ))
    return specs


def normalize_overlay_name(name: str, specs: list[OverlaySpec]) -> str:
    raw = name.strip().replace("-", "_")
    if not raw:
        raise SystemExit("overlay-size requires OVERLAY=NAME (for example SETUP)")
    wanted = raw.upper()
    aliases = {spec.name.upper(): spec.name for spec in specs}
    if wanted in aliases:
        return aliases[wanted]
    available = ", ".join(spec.name for spec in specs)
    raise SystemExit(f"unknown overlay {name!r}; expected one of: {available}")


def overlay_output(build_dir: Path, zx_name: str, spec: OverlaySpec) -> Path:
    return build_dir / f"{zx_name}_{spec.name}.OVL"


def spectrum_headers(root: Path = ROOT) -> list[Path]:
    found: list[Path] = []
    for tree in (root / "src" / "common", root / "src" / "spectrum"):
        if tree.is_dir():
            found.extend(sorted(path for path in tree.rglob("*.h") if path.is_file()))
    return found


_ASM_INCLUDE_RE = re.compile(r'^\s*INCLUDE\s+"([^"]+)"', re.I | re.M)


def asm_includes(sources: list[Path], search: list[Path]) -> list[Path]:
    """Transitive INCLUDE closure of ASM sources, resolved like z80asm.

    A stale overlay is worse than a slow build: an EQU moved in an included
    file must rebuild every overlay that assembles it. Includes are resolved
    against the including file's directory, then each search directory (the
    repository root and the build directory, which holds ui_layout.inc).
    An unresolvable include is returned as the path it would have had next to
    its includer: that path does not exist, so is_stale() forces a rebuild and
    the assembler reports the missing file instead of the builder reusing a
    binary assembled from a file that is gone.
    """
    found: list[Path] = []
    seen: set[Path] = set()
    pending = list(sources)
    while pending:
        source = pending.pop()
        try:
            text = source.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        for name in _ASM_INCLUDE_RE.findall(text):
            for base in (source.parent, *search):
                candidate = (base / name).resolve()
                if candidate.is_file():
                    break
            else:
                candidate = (source.parent / name).resolve()
            if candidate not in seen:
                seen.add(candidate)
                found.append(candidate)
                if candidate.is_file():
                    pending.append(candidate)
    return found


def spec_inputs(
    spec: OverlaySpec,
    overlay_defs: Path,
    config_stamp: Path | None,
    *,
    builder: Path | None = None,
    headers: list[Path] | None = None,
    build_dir: Path | None = None,
) -> list[Path]:
    inputs = [overlay_defs, builder if builder is not None else BUILDER_PATH]
    if config_stamp is not None:
        inputs.append(config_stamp)
    inputs.extend(Path(path) for path in spec.asm)
    search = [ROOT] + ([build_dir] if build_dir is not None else [])
    inputs.extend(asm_includes(
        [path if path.is_absolute() else ROOT / path
         for path in (Path(item) for item in spec.asm)],
        search))
    for path, _flags in spec.c_sources:
        source = Path(path)
        inputs.append(source)
        if source.is_absolute() and source.suffix == ".c":
            # SpectraNext's C entry files include their archive members.
            members = source.parent / "lib" / source.stem
            inputs.extend(members.glob("*.c"))
            inputs.extend(members.glob("*.h"))
    inputs.extend(Path(path) for path in spec.extra_inputs)
    if spec.c_sources:
        inputs.append(_TOOLS / "netchesszx_copt")
        inputs.extend(spectrum_headers() if headers is None else headers)
    return inputs


def resolve_config_stamp(build_dir: Path) -> Path | None:
    spectrum = build_dir / "spectrum_config.json"
    if spectrum.exists():
        return spectrum
    nex = build_dir / "nex_config.json"
    if nex.exists():
        return nex
    return None


def require_map_current_for_size_check(map_path: Path, stamp: Path | None) -> None:
    if stamp is None:
        raise SystemExit(
            f"[ERR] overlay-size needs {map_path.parent / 'spectrum_config.json'}; "
            "run make tap so the config stamp exists"
        )
    try:
        map_mtime = map_path.stat().st_mtime
        stamp_mtime = stamp.stat().st_mtime
    except OSError as exc:
        raise SystemExit(f"[ERR] overlay-size cannot stat map/config: {exc}") from exc
    if stamp_mtime > map_mtime:
        raise SystemExit(
            f"[ERR] overlay-size config stamp {stamp} is newer than {map_path}; "
            "relink TAP/NEX so the map matches the current flags"
        )


def require_slot_matches_block_size(slot: int, block_size: int = BLOCK_SIZE) -> None:
    expected = {2048: 0x6800, 4096: 0x2000, 8192: 0x6000}[block_size]
    if slot != expected:
        raise SystemExit(
            f"[ERR] overlay slot {slot:#06x} does not match {block_size}-byte cap "
            f"(expected {expected:#06x})"
        )


def is_stale(output: Path, inputs: list[Path]) -> bool:
    if not output.exists():
        return True
    try:
        out_mtime = output.stat().st_mtime
    except OSError:
        return True
    for source in inputs:
        try:
            if source.stat().st_mtime > out_mtime:
                return True
        except OSError:
            return True
    return False


def deps_manifest(build_dir: Path, spec: OverlaySpec) -> Path:
    return build_dir / "ovl" / spec.name / "inputs.txt"


def _deps_text(inputs: list[Path]) -> str:
    return "".join(
        f"{path}\n" for path in sorted({Path(item).resolve().as_posix()
                                        for item in inputs}))


def deps_changed(manifest: Path, inputs: list[Path]) -> bool:
    """True when the resolved input set differs from the last build.

    Modification times cannot see an input that disappears or an include that
    starts resolving to an older file elsewhere on the search path; the set
    recorded after each successful build can.
    """
    try:
        return manifest.read_text(encoding="utf-8") != _deps_text(inputs)
    except OSError:
        return True


def write_deps(manifest: Path, inputs: list[Path]) -> None:
    manifest.parent.mkdir(parents=True, exist_ok=True)
    manifest.write_text(_deps_text(inputs), encoding="utf-8")


def split_cmd(value: str) -> list[str]:
    if not value.strip():
        raise SystemExit("missing assembler or compiler command")
    return shlex.split(value)


def run_cmd(cmd: list[str], cwd: Path | None = None) -> None:
    result = subprocess.run(cmd, cwd=cwd, check=False)
    if result.returncode != 0:
        raise SystemExit(result.returncode)


def z80asm_object(work_dir: Path, source: Path) -> Path:
    nested = work_dir / source.with_suffix(".o")
    if nested.exists():
        return nested
    flat = work_dir / f"{source.stem}.o"
    if flat.exists():
        return flat
    adjacent = source.with_suffix(".o")
    if adjacent.exists():
        return adjacent
    raise SystemExit(f"z80asm produced no object for {source}")


def assemble_asm(z80asm: list[str], work_dir: Path, source: Path) -> Path:
    work_dir.mkdir(parents=True, exist_ok=True)
    run_cmd([*z80asm, f"-O={work_dir.as_posix()}", source.as_posix()])
    return z80asm_object(work_dir, source)


def rooted_cflags(env: dict[str, str]) -> list[str]:
    """ZX_OVL_CFLAGS for a compile outside BUILD_DIR, which it is relative to."""
    build_dir_up = env_value(env, "BUILD_DIR_UP") or "../"
    return [flag.replace(build_dir_up, f"{ROOT.as_posix()}/")
            for flag in shlex.split(env_value(env, "ZX_OVL_CFLAGS"))]


def compile_c(
    zcc: list[str],
    cflags: list[str],
    extra: tuple[str, ...],
    source: Path,
    output: Path,
) -> None:
    """Compile in the object's directory: zcc rewrites zcc_opt.def in its cwd,
    which concurrent overlays must not share."""
    output.parent.mkdir(parents=True, exist_ok=True)
    run_cmd(
        [*zcc, "+z80", *cflags, *extra, "-c", (ROOT / source).as_posix(),
         "-o", output.resolve().as_posix()],
        cwd=output.parent,
    )


def write_overlay_defs(python: str, map_path: Path, overlay_defs: Path) -> None:
    result = subprocess.run(
        [python, str(_TOOLS / "gen_overlay_defs.py"), str(map_path)],
        check=False,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if result.stderr:
        sys.stderr.write(result.stderr)
    if result.returncode != 0:
        raise SystemExit(result.returncode)
    replace_if_changed(overlay_defs, result.stdout.encode("utf-8"))


def filter_local_symbols(source: Path, output: Path, symbols: tuple[str, ...]) -> Path:
    if not symbols:
        return source
    excluded = set(symbols)
    lines = []
    for line in source.read_text(encoding="utf-8").splitlines(keepends=True):
        fields = line.split()
        if len(fields) >= 2 and fields[0] in ("PUBLIC", "DEFC"):
            if fields[1] in excluded:
                continue
        lines.append(line)
    output.write_text("".join(lines), encoding="utf-8")
    return output


def overlay_slot(map_path: Path) -> int:
    symbols = parse_map(map_path)
    slot = symbols.get("_overlay_code_slot")
    if slot is None:
        raise SystemExit(f"[ERR] _overlay_code_slot not found in {map_path}")
    return slot


def build_one_overlay(
    spec: OverlaySpec,
    *,
    env: dict[str, str],
    build_dir: Path,
    zx_name: str,
    overlay_defs: Path,
    slot: int,
    size_limit: int,
    force: bool,
    headers: list[Path] | None = None,
) -> Path:
    output = overlay_output(build_dir, zx_name, spec)
    stamp = resolve_config_stamp(build_dir)
    inputs = spec_inputs(spec, overlay_defs, stamp, headers=headers,
                         build_dir=build_dir)
    manifest = deps_manifest(build_dir, spec)
    work_dir = build_dir / "ovl" / spec.name
    # overlay_defs.asm only reaches the link: a moved resident symbol relinks
    # every overlay and recompiles none. The manifest's date is the objects'.
    compile_needed = (
        force or deps_changed(manifest, inputs)
        or is_stale(manifest, [path for path in inputs if path != overlay_defs])
        or objects_missing(spec, work_dir))
    if not compile_needed and not is_stale(output, [overlay_defs, manifest]):
        print(f"  skip {spec.name} ({output.stat().st_size} bytes)")
        return output

    if compile_needed:
        work_dir.mkdir(parents=True, exist_ok=True)
        z80asm = [*split_cmd(env_value(env, "ZX_Z80ASM") or "z80asm"),
                  f"-I={build_dir.as_posix()}"]
        zcc = split_cmd(env_value(env, "ZCC") or "zcc")
        cflags = rooted_cflags(env)
        started = time.time()
        for asm in spec.asm:
            assemble_asm([*z80asm, *spec.asm_defines], work_dir, Path(asm))
        for index, (source, extra) in enumerate(spec.c_sources):
            obj = work_dir / f"{Path(source).stem}_{index}.o"
            compile_c(zcc, cflags, extra, Path(source), obj)
        write_deps(manifest, inputs)
        # A source saved during the compile stays newer than these objects.
        os.utime(manifest, (started, started))

    produced = link_overlay(spec, env=env, build_dir=build_dir,
                            overlay_defs=overlay_defs, origin=slot,
                            binary_name=output.name)
    if produced.resolve() != output.resolve():
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_bytes(produced.read_bytes())
    size = output.stat().st_size
    if size > size_limit:
        raise SystemExit(
            f"[ERR] {spec.name} overlay too large: {size} bytes (max {size_limit})"
        )
    action = "built" if compile_needed else "relinked"
    print(f"  {action} {spec.name}: {size}/{size_limit} bytes")
    return output


def overlay_objects(spec: OverlaySpec, work_dir: Path) -> list[Path]:
    return [z80asm_object(work_dir, Path(asm)) for asm in spec.asm] + [
        work_dir / f"{Path(source).stem}_{index}.o"
        for index, (source, _extra) in enumerate(spec.c_sources)
    ]


def objects_missing(spec: OverlaySpec, work_dir: Path) -> bool:
    try:
        return not all(path.exists() for path in overlay_objects(spec, work_dir))
    except SystemExit:
        return True


def link_overlay(
    spec: OverlaySpec,
    *,
    env: dict[str, str],
    build_dir: Path,
    overlay_defs: Path,
    origin: int,
    binary_name: str,
) -> Path:
    """Link the overlay's compiled objects at ORIGIN; return the binary path."""
    work_dir = build_dir / "ovl" / spec.name
    z80asm = [*split_cmd(env_value(env, "ZX_Z80ASM") or "z80asm"),
              f"-I={build_dir.as_posix()}"]
    objects = overlay_objects(spec, work_dir)
    link_defs = filter_local_symbols(
        overlay_defs, work_dir / "overlay_defs_local.asm",
        spec.excluded_resident_symbols(),
    )
    defs_o = work_dir / link_defs.with_suffix(".o").name
    defs_o.unlink(missing_ok=True)
    (work_dir / f"{link_defs.stem}.o~").unlink(missing_ok=True)
    if spec.link_libc:
        zcc = split_cmd(env_value(env, "ZCC") or "zcc")
        cflags = shlex.split(env_value(env, "ZX_OVL_CFLAGS"))
        defs_object = assemble_asm(z80asm, work_dir, link_defs)
        clib = next((flag for flag in cflags if flag.startswith("-clib=")), "-clib=sdcc_iy")
        run_cmd([
            *zcc, "+zx", "-vn", clib, "--no-crt", "-m", f"-Cl-r0x{origin:04X}",
            *(path.resolve().as_posix() for path in objects),
            defs_object.resolve().as_posix(),
            "-o", (work_dir / binary_name).resolve().as_posix(),
        ], cwd=work_dir)
    else:
        run_cmd(
            [
                *z80asm,
                f"-O={work_dir.as_posix()}",
                "-b",
                "-m",
                f"-r0x{origin:04X}",
                f"-o={binary_name}",
                *(path.as_posix() for path in objects),
                link_defs.as_posix(),
            ]
        )
    produced = work_dir / binary_name
    if not produced.exists():
        nested = work_dir / "build" / binary_name
        if nested.exists():
            produced = nested
    if not produced.exists():
        raise SystemExit(f"[ERR] linker did not write {binary_name} in {work_dir}")
    return produced


def relink_paged(
    specs: list[OverlaySpec],
    *,
    env: dict[str, str],
    build_dir: Path,
    zx_name: str,
    overlay_defs: Path,
    slot: int,
    force: bool,
) -> None:
    """Pass 2 for Spectranext: relink each overlay at its logical-page offset.

    Placement comes from the pass-1 sizes in atlas order, the same packing
    gen_overlay_atlas.py repeats and validates. Pass-1 binaries stay at the
    page base for the host Z80 tests.
    """
    by_name = {spec.name: spec for spec in specs}
    order = ORDER + env_value(env, "ATLAS_EXTRA").split()
    ordered = [by_name[name] for name in order]
    flats = [overlay_output(build_dir, zx_name, spec) for spec in ordered]
    tail_tokens = shlex.split(env_value(env, "ATLAS_TAIL_ARGS"))
    has_borrowed = "--borrowed-out" in tail_tokens
    relac_reserve = 0
    if "--relac-reserve" in tail_tokens:
        idx = tail_tokens.index("--relac-reserve")
        if idx + 1 < len(tail_tokens):
            relac_reserve = int(tail_tokens[idx + 1])
    placement = place_overlays(
        order,
        [flat.stat().st_size for flat in flats],
        cx12_tiers=has_borrowed,
        relac_reserve=relac_reserve,
    )
    for spec, flat, (_page, offset) in zip(ordered, flats, placement):
        target = paged_overlay_path(build_dir, zx_name, spec.name)
        note = target.with_suffix(".origin")
        origin = f"{slot + offset:#06x}\n"
        if (not force and target.exists() and note.exists()
                and note.read_text(encoding="ascii") == origin
                and target.stat().st_mtime >= flat.stat().st_mtime):
            continue
        if offset:
            produced = link_overlay(spec, env=env, build_dir=build_dir,
                                    overlay_defs=overlay_defs, origin=slot + offset,
                                    binary_name=target.name)
            data = produced.read_bytes()
        else:
            data = flat.read_bytes()
        if len(data) != flat.stat().st_size:
            raise SystemExit(f"[ERR] {spec.name} changed size when relinked at {origin.strip()}")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        note.write_text(origin, encoding="ascii")


def pack_atlas(env: dict[str, str], python: str) -> None:
    build_dir = Path(env_value(env, "BUILD_DIR") or "build")
    zx_name = env_value(env, "ZX_NAME") or "SHATRANJ"
    zx_ovl = Path(env_value(env, "ZX_OVL") or f"release/{zx_name}.OVL")
    atlas_table = Path(
        env_value(env, "OVL_ATLAS_TABLE") or str(build_dir / "overlay_atlas_table.asm")
    )
    extra_args = shlex.split(env_value(env, "ATLAS_EXTRA_ARGS"))
    extra_args += shlex.split(env_value(env, "ATLAS_TAIL_ARGS"))
    binding_args = shlex.split(env_value(env, "ATLAS_BINDING_ARGS"))
    cmd = [
        python,
        str(_TOOLS / "gen_overlay_atlas.py"),
        "--build-dir",
        str(build_dir),
        "--name",
        zx_name,
        "--out",
        str(zx_ovl),
        "--asm-out",
        str(atlas_table),
        "--changed-stamp",
        str(build_dir / "overlay_atlas_table.changed"),
        "--sizes-out",
        str(build_dir / "overlay_sizes.json"),
        "--block-size",
        str(overlay_block_size(env)),
        "--size-limit",
        str(overlay_size_limit(env, overlay_block_size(env))),
        *extra_args,
        *binding_args,
    ]
    run_cmd(cmd)


def maybe_rebuild_resident(env: dict[str, str]) -> None:
    build_dir = Path(env_value(env, "BUILD_DIR") or "build")
    atlas_table = Path(
        env_value(env, "OVL_ATLAS_TABLE") or str(build_dir / "overlay_atlas_table.asm")
    )
    stamp = build_dir / "overlay_atlas_table.changed"
    changed = stamp.read_text(encoding="ascii").strip() if stamp.exists() else "0"
    atlas_final = env_value(env, "ATLAS_FINAL")
    zx_ovl = env_value(env, "ZX_OVL")
    make = env_value(env, "MAKE") or "make"
    if changed == "1" and atlas_final != "1":
        print(
            "[INFO] overlay atlas table changed; rebuilding resident with baked offsets"
        )
        run_cmd(
            [*split_cmd(make), "-o", str(atlas_table), "ATLAS_FINAL=1", zx_ovl]
        )
        raise SystemExit(0)
    if changed == "1" and atlas_final == "1":
        raise SystemExit("[ERR] overlay atlas table changed during final pass")


def size_check_lines(
    name: str,
    size: int,
    baseline: dict[str, object] | None,
    *,
    fail_on_growth: bool,
    fail_on_missing_baseline: bool,
    size_limit: int = BLOCK_SIZE,
) -> tuple[list[str], list[str]]:
    info: list[str] = []
    errors: list[str] = []
    free = size_limit - size
    if size > size_limit:
        errors.append(f"{name} {size} bytes exceeds {size_limit}")
        return info, errors

    overlays = baseline.get("overlays") if isinstance(baseline, dict) else None
    before = overlays.get(name) if isinstance(overlays, dict) else None
    if not isinstance(before, int):
        info.append(f"[OK] OVL_{name}: {size}/{size_limit} bytes ({free} free)")
        if fail_on_missing_baseline:
            errors.append(f"OVL_{name} missing in baseline")
        elif baseline is not None:
            info.append(f"[WARN] OVL_{name}: missing in baseline")
        return info, errors

    delta = size - before
    if delta == 0:
        info.append(
            f"[OK] OVL_{name}: {size}/{size_limit} bytes ({free} free, same as baseline)"
        )
        return info, errors
    sign = "+" if delta > 0 else ""
    info.append(
        f"[INFO] OVL_{name}: {before} -> {size} bytes ({sign}{delta}), "
        f"{free} free of {size_limit}"
    )
    if fail_on_growth and delta > 0:
        errors.append(f"OVL_{name} grew by {delta} bytes")
    return info, errors


def load_baseline(path: Path | None) -> dict[str, object] | None:
    if path is None:
        return None
    if not path.exists():
        return None
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise SystemExit(f"size baseline is not an object: {path}")
    return data


def print_pack_summary(
    build_dir: Path, zx_name: str, zx_ovl: Path, specs: list[OverlaySpec]
) -> None:
    sizes = []
    for spec in specs:
        path = overlay_output(build_dir, zx_name, spec)
        sizes.append(f"{spec.name} {path.stat().st_size} bytes")
    total = zx_ovl.stat().st_size
    print(f"[OK] {zx_name}.OVL atlas: {', '.join(sizes)}, total {total} bytes")


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--only", help="build a single overlay (SETUP, GUI_LOG, ...)")
    parser.add_argument(
        "--size-check",
        action="store_true",
        help="compare --only overlay size with the configured cap and optional baseline",
    )
    parser.add_argument("--baseline", type=Path)
    parser.add_argument("--fail-on-growth", action="store_true")
    parser.add_argument("--fail-on-missing-baseline", action="store_true")
    parser.add_argument(
        "--force", action="store_true", help="rebuild even if outputs are fresh"
    )
    parser.add_argument(
        "--list", action="store_true", help="print overlay names and exit"
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None, env: dict[str, str] | None = None) -> int:
    args = parse_args(argv if argv is not None else sys.argv[1:])
    environ = env if env is not None else dict(os.environ)
    specs = overlay_specs(environ)
    block_size = overlay_block_size(environ)
    size_limit = overlay_size_limit(environ, block_size)
    if args.list:
        print("\n".join(spec.name for spec in specs))
        return 0

    build_dir = Path(env_value(environ, "BUILD_DIR") or "build")
    zx_name = env_value(environ, "ZX_NAME") or "SHATRANJ"
    map_path = build_dir / f"{zx_name}.map"
    overlay_defs = Path(
        env_value(environ, "OVL_DEFS") or str(build_dir / "overlay_defs.asm")
    )
    python = env_value(environ, "PYTHON") or sys.executable

    if not map_path.exists():
        raise SystemExit(
            f"[ERR] overlay build needs {map_path}; run make tap once to create it"
        )

    only = (args.only or "").strip()
    if args.size_check and not only:
        raise SystemExit("[ERR] overlay-size requires OVERLAY=NAME (for example SETUP)")
    selected = specs
    if only:
        name = normalize_overlay_name(only, specs)
        selected = [spec for spec in specs if spec.name == name]
        if not selected:
            raise SystemExit(f"unknown overlay {args.only!r}")

    stamp = resolve_config_stamp(build_dir)
    if args.size_check:
        require_map_current_for_size_check(map_path, stamp)

    write_overlay_defs(python, map_path, overlay_defs)
    slot = overlay_slot(map_path)
    require_slot_matches_block_size(slot, block_size)
    print(f"  overlay_code_slot = {slot:#06x}")
    headers = spectrum_headers()
    if "-DNETCHESSZX_NEXT" not in shlex.split(env_value(environ, "ZX_OVL_CFLAGS")):
        headers = [p for p in headers if p.name not in ("layout_next.h", "presentation_next.h")]

    with ThreadPoolExecutor(os.cpu_count()) as pool:
        built = list(pool.map(
            lambda spec: build_one_overlay(
                spec,
                env=environ,
                build_dir=build_dir,
                zx_name=zx_name,
                overlay_defs=overlay_defs,
                slot=slot,
                size_limit=size_limit,
                force=args.force,
                headers=headers,
            ),
            selected,
        ))

    if args.size_check:
        if len(selected) != 1:
            raise SystemExit("--size-check requires --only NAME")
        spec = selected[0]
        size = built[0].stat().st_size
        baseline = load_baseline(args.baseline)
        info, errors = size_check_lines(
            spec.name,
            size,
            baseline,
            fail_on_growth=args.fail_on_growth,
            fail_on_missing_baseline=args.fail_on_missing_baseline,
            size_limit=size_limit,
        )
        for line in info:
            print(line)
        if errors:
            for line in errors:
                print(f"[ERR] {line}", file=sys.stderr)
            return 1
        return 0

    if only:
        return 0

    if block_size == PAGE_SIZE:
        relink_paged(specs, env=environ, build_dir=build_dir, zx_name=zx_name,
                     overlay_defs=overlay_defs, slot=slot, force=args.force)
    pack_atlas(environ, python)
    maybe_rebuild_resident(environ)
    zx_ovl = Path(env_value(environ, "ZX_OVL") or f"release/{zx_name}.OVL")
    print_pack_summary(build_dir, zx_name, zx_ovl, specs)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
