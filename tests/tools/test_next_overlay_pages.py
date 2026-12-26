#!/usr/bin/env python3
"""Focused contract for Next 4K overlays plus mirrored resident code."""

from __future__ import annotations

import subprocess
import sys
import tempfile
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))

from gen_abi_manifest import (  # noqa: E402
    MANIFEST_VERSION,
    compare_manifests,
    parse_constants,
    parse_api_header,
)
from asm_source import read_asm
from gen_next_nex import (  # noqa: E402
    LOADER_COMPRESSED_BANK_BASE,
    LOADER_MAX_BUNDLE_BANKS,
    LOADER_RAW_BANK_BASE,
    LOADER_RAW_BANK_COUNT,
    MAIN_BANKS,
    OVERLAY_EXEC_SIZE,
    OVERLAY_PAGE_COUNT,
    PAGE_SIZE,
    RESIDENT_MIRROR_BASE,
    RESIDENT_MIRROR_END,
    BundleRegion,
    NEXT_EXTRA_PAGES,
    render_overlay_pages,
    resident_length,
    BOOT_ORG, BOOT_SYMBOLS, RESIDENT_LOADER_SYMBOLS, validate_boot,
    validate_extra_pages,
    validate_resident_mirror,
)
from gen_overlay_atlas import FINGERPRINT_OFFSET, HEADER_LEN, MAGIC, ORDER, build_header  # noqa: E402
from gen_size_report import (  # noqa: E402
    check_hard_limits, classic_cache, classic_cache_lines, compare_reports, next_pages,
)
from check_overlay_entry_abi import check_target_overlay_ids  # noqa: E402

EXTRAS = ["RECOVERY", "REVIEW_IO", "REVIEW", "STUDY", "REVIEW_PGN", "PGN_TEXT", "PGN_TAG", "PGN_SAN",
          "REVIEW_FILES"]


def source_int(text: str, name: str, operator: str) -> int:
    match = re.search(
        rf"(?m)^{re.escape(name)}\s*{operator}\s*(0x[0-9a-fA-F]+|[0-9]+)$",
        text,
    )
    assert match, name
    return int(match.group(1), 0)


def run_atlas(
    root: Path, block_size: int | None, size_limit: int | None = None
) -> subprocess.CompletedProcess[str]:
    cmd = [
        sys.executable,
        str(ROOT / "tools/gen_overlay_atlas.py"),
        "--build-dir",
        str(root),
        "--name",
        "SHATRANJ",
        "--out",
        str(root / "SHATRANJ.OVL"),
        "--asm-out",
        str(root / "overlay_atlas_table.asm"),
    ]
    for name in EXTRAS:
        cmd += ["--extra", name]
    if block_size is not None:
        cmd += ["--block-size", str(block_size)]
    if size_limit is not None:
        cmd += ["--size-limit", str(size_limit)]
    return subprocess.run(cmd, text=True, capture_output=True, check=False)


def write_overlays(root: Path, first_size: int) -> None:
    for index, name in enumerate([*ORDER, *EXTRAS]):
        size = first_size if index == 0 else index + 1
        (root / f"SHATRANJ_{name}.OVL").write_bytes(bytes([index]) * size)


def check_abi_calling_conventions() -> None:
    with tempfile.TemporaryDirectory() as directory:
        header = Path(directory) / "api.h"
        header.write_text(
            "void plain(void);\n"
            "void native_fast(unsigned char key) __z88dk_fastcall;\n"
            "void macro_fast(unsigned char key) NETCHESSZX_FASTCALL;\n"
            "void native_callee(unsigned char a, unsigned char b) __z88dk_callee;\n"
            "void macro_callee(unsigned char a, unsigned char b) NETCHESSZX_CALLEE;\n",
            encoding="ascii",
        )
        conventions = {item["name"]: item["calling_convention"]
                       for item in parse_api_header(header, Path(directory))}
        assert conventions == {"plain": "z88dk_c", "native_fast": "fastcall",
                               "macro_fast": "fastcall", "native_callee": "callee",
                               "macro_callee": "callee"}


def pump_rom_errors(uart: str, platform: str) -> list[str]:
    """next_copy_pump runs the UART pump while MMU0 maps the bundle page, so
    nothing it reaches may enter or read the ROM window 0x0000..0x1FFF."""
    errors: list[str] = []
    pump = platform.split("#else\n/* RX ring under the UART wrappers.", 1)[1]
    pump = pump.split("void spectrum_uart_background_pump(void)", 1)[1]
    pump = pump.split("void spectrum_uart_init(void)", 1)[0]
    native = "\n".join(re.findall(r"#asm\n(.*?)#endasm", pump, re.DOTALL))
    c_body = re.sub(r"#asm\n.*?#endasm", "", pump, flags=re.DOTALL)
    calls = set(re.findall(r"\b(\w+)\s*\(", c_body)) - {"while", "if", "uart_ring_next"}
    local = set(re.findall(r"(?m)^(\w+):", native))
    for raw in native.splitlines():
        code = raw.split(";", 1)[0].strip().lower()
        if code.startswith("rst ") or re.search(r"\(0x[01]?[0-9a-f]{1,3}\)", code):
            errors.append(f"pump: {code}")
        words = code.replace(",", " ").split()
        if words and words[0] in ("call", "jp", "jr", "djnz"):
            target = words[-1]
            if target not in local:
                calls.add(target.lstrip("_"))
    if calls != {"net_uart_ready", "net_uart_read"}:
        errors.append(f"pump calls {sorted(calls)}")
    labels = {name: index for index, name in enumerate(
        re.findall(r"(?m)^(\w+):", uart))}
    pending, seen = ["_net_uart_ready", "_net_uart_read"], set()
    while pending:
        label = pending.pop()
        if label in seen:
            continue
        seen.add(label)
        if label not in labels:
            errors.append(f"{label}: not a local next_uart.asm routine")
            continue
        body = uart.split(f"\n{label}:", 1)[1].splitlines()[1:]
        for raw in body:
            code = raw.split(";", 1)[0].strip().lower()
            if re.match(r"\w+:|defc\b", code):
                break
            words = code.replace(",", " ").split()
            if not words:
                continue
            if words[0] == "rst" or re.search(r"\(0x[01]?[0-9a-f]{1,3}\)", code):
                errors.append(f"{label}: {code}")
            if words[0] in ("call", "jp", "jr", "djnz"):
                target = raw.split(";", 1)[0].replace(",", " ").split()[-1]
                if target.startswith("("):
                    errors.append(f"{label}: indirect {code}")
                else:
                    pending.append(target)
    return errors


def check_pump_rom_free() -> None:
    uart = read_asm(ROOT / "asm/uart/next_uart.asm")
    platform = (ROOT / "src/spectrum/platform/platform.c").read_text(encoding="utf-8")
    assert pump_rom_errors(uart, platform) == []
    status = "_net_uart_ready:\n    ld bc, UART_TX\n    in a, (c)\n"
    assert status in uart
    for mutation in ("    rst 0x10\n", "    call 0x0d6b\n", "    ld a, (0x1234)\n",
                     "    call _spectrum_frame_wait\n"):
        assert pump_rom_errors(uart.replace(status, status + mutation), platform), mutation
    assert pump_rom_errors(uart, platform.replace(
        "        uart_ring_tail = next;\n",
        "        uart_ring_tail = next;\n        spectrum_frame_wait();\n"))
    for mutation in ("    rst 0x10\n", "    ld a, (0x1234)\n",
                     "    call _spectrum_frame_wait\n"):
        assert pump_rom_errors(uart, platform.replace(
            "    call _net_uart_read\n", "    call _net_uart_read\n" + mutation)), mutation


def check_extra_pages() -> None:
    assert NEXT_EXTRA_PAGES == (24, 25, 26, 27, 28, 29, 30, 31)
    window = range(LOADER_COMPRESSED_BANK_BASE,
                   LOADER_COMPRESSED_BANK_BASE + LOADER_MAX_BUNDLE_BANKS)
    # Every expanded page is in use, including the 3D kernel and background.
    shipped = [BundleRegion("bundle", 0, bytes(40 * PAGE_SIZE))]
    validate_extra_pages(shipped, window, LOADER_RAW_BANK_BASE, LOADER_RAW_BANK_COUNT)
    try:
        validate_extra_pages(shipped, range(8, 12), LOADER_RAW_BANK_BASE, LOADER_RAW_BANK_COUNT)
    except SystemExit as exc:
        assert "page 24 is outside the NEX bundle" in str(exc), exc
    else:
        raise AssertionError("unowned compressed pages accepted")
    assert next_pages({}) is None
    assert next_pages({"next_compressed_page_base": 24}) == {
        "extra_pages": list(NEXT_EXTRA_PAGES), "extra_bytes": 8 * PAGE_SIZE}
    try:
        next_pages({"next_compressed_page_base": 16})
    except SystemExit as exc:
        assert "compressed page base" in str(exc)
    else:
        raise AssertionError("stale loader page base accepted")


def main() -> int:
    check_abi_calling_conventions()
    check_extra_pages()
    # The staged TAP can stay identical while either release budget grows.
    baseline = {"artifacts": {"tap": 100, "nex": 200, "next_extension": 50}}
    larger = {"artifacts": {"tap": 100, "nex": 200 + 16384, "next_extension": 52}}
    assert compare_reports(baseline, larger, True, True) == [
        "NEX grew by 16384 bytes", "NEXT_EXTENSION grew by 2 bytes",
    ]
    assert not compare_reports(baseline, larger, False, True)
    # A larger Classic DAT can leave the TAP and overlay sizes unchanged.
    classic = {"classic_cache": {}, "artifacts": {"dat": 100}}
    padded = {"classic_cache": {}, "artifacts": {"dat": 102}}
    assert compare_reports(classic, padded, True, True) == ["DAT grew by 2 bytes"]
    assert not compare_reports(classic, padded, False, True)
    check_pump_rom_free()
    from test_next_paging import main as check_paging

    check_paging()
    assert len(ORDER) + len(EXTRAS) == OVERLAY_PAGE_COUNT == 26
    assert resident_length(
        {"__data_compiler_tail": 0xF010, "__DATA_END_tail": 0xF011}, 0xF000
    ) == 0x11
    with tempfile.TemporaryDirectory(prefix="next_overlay_pages_") as temp_name:
        root = Path(temp_name)
        write_overlays(root, OVERLAY_EXEC_SIZE)
        result = run_atlas(root, PAGE_SIZE, OVERLAY_EXEC_SIZE)
        assert result.returncode == 0, result.stderr
        paged = (root / "SHATRANJ.OVL").read_bytes()
        assert len(paged) == OVERLAY_PAGE_COUNT * PAGE_SIZE
        for index in range(OVERLAY_PAGE_COUNT):
            split = index * PAGE_SIZE + OVERLAY_EXEC_SIZE
            assert not any(paged[split : (index + 1) * PAGE_SIZE])
        mirror = bytes(range(256)) * (OVERLAY_EXEC_SIZE // 256)
        mirrored = render_overlay_pages(paged, mirror)
        for index in range(OVERLAY_PAGE_COUNT):
            start = index * PAGE_SIZE
            split = start + OVERLAY_EXEC_SIZE
            end = start + PAGE_SIZE
            assert mirrored[start:split] == paged[start:split]
            assert mirrored[split:end] == mirror
        table = (root / "overlay_atlas_table.asm").read_text(encoding="ascii")
        assert f"ovl_atlas_count EQU {OVERLAY_PAGE_COUNT}" in table
        assert "DW 4096" in table

        contaminated = bytearray(paged)
        contaminated[OVERLAY_EXEC_SIZE] = 1
        try:
            render_overlay_pages(bytes(contaminated), mirror)
        except SystemExit as exc:
            assert "mirror half" in str(exc)
        else:
            raise AssertionError("non-empty resident mirror half accepted")

        (root / "SHATRANJ_RULES.OVL").write_bytes(bytes(OVERLAY_EXEC_SIZE + 1))
        result = run_atlas(root, PAGE_SIZE, OVERLAY_EXEC_SIZE)
        assert result.returncode != 0 and "too large" in result.stderr

        (root / "SHATRANJ_RULES.OVL").unlink()
        result = run_atlas(root, PAGE_SIZE, OVERLAY_EXEC_SIZE)
        assert result.returncode != 0

        result = run_atlas(root, OVERLAY_EXEC_SIZE, PAGE_SIZE)
        assert result.returncode != 0 and "size limit" in result.stderr
        result = run_atlas(root, PAGE_SIZE, 0)
        assert result.returncode != 0 and "size limit" in result.stderr

        write_overlays(root, 2049)
        result = run_atlas(root, None)
        assert result.returncode != 0 and "too large" in result.stderr
        write_overlays(root, 2048)
        result = run_atlas(root, None)
        assert result.returncode == 0, result.stderr
        classic = (root / "SHATRANJ.OVL").read_bytes()
        assert classic.startswith(MAGIC)
        assert len(classic) < OVERLAY_PAGE_COUNT * PAGE_SIZE

    writable = {
        "__data_compiler_head": 0xF000,
        "__data_compiler_tail": 0xF010,
        "__data_user_head": 0xF010,
        "__data_user_tail": 0xF011,
        "__bss_compiler_head": 0xF100,
        "__bss_compiler_tail": 0xF200,
        "__bss_user_head": 0xF200,
        "__bss_user_tail": 0xF210,
    }
    validate_resident_mirror(writable)
    writable["__data_compiler_head"] = RESIDENT_MIRROR_BASE
    writable["__data_compiler_tail"] = RESIDENT_MIRROR_END
    try:
        validate_resident_mirror(writable)
    except SystemExit as exc:
        assert "writable section" in str(exc)
    else:
        raise AssertionError("writable resident mirror accepted")

    boot = b"boot"
    installer = {name: 0x8000 for name in RESIDENT_LOADER_SYMBOLS}
    installer.update({name: BOOT_ORG for name in BOOT_SYMBOLS})
    installer.update(__next_boot_head=BOOT_ORG, __next_boot_tail=BOOT_ORG + len(boot),
                     __DATA_END_tail=0x9000)
    validate_boot(installer, boot)
    for name, value in (("next_map_slot3", RESIDENT_MIRROR_BASE),
                        ("next_map_slot0", BOOT_ORG),
                        ("next_install_overlay_mirrors", 0x5000),
                        ("__next_boot_head", BOOT_ORG - 1),
                        ("__next_boot_tail", BOOT_ORG + 1),
                        ("__next_boot_tail", RESIDENT_MIRROR_BASE + 1)):
        try:
            validate_boot({**installer, name: value}, boot)
        except SystemExit as exc:
            assert "Next" in str(exc)
        else:
            raise AssertionError(f"unsafe boot map accepted: {name}={value:#x}")

    loader = (ROOT / "asm/next/overlay_loader_next.asm").read_text(encoding="utf-8")
    load = loader[loader.index("ovl_load:") : loader.index("ovl_load_fail:")]
    cached = loader[loader.index("ovl_ensure_loaded:") : loader.index("ovl_load:")]
    select = loader[
        loader.index("ovl_select_atlas_entry:") : loader.index("ovl_close_overlay_file:")
    ]
    assert "call next_map_slot3" in load
    assert "next_copy_bundle" not in load
    assert "next_map_slot3" not in cached
    assert "cp 16" in select
    assert "_overlay_code_slot EQU 0x6000" in loader
    install = loader[
        loader.index("next_install_overlay_mirrors:") :
        loader.index("; A = first MMU page of a compressed 16K bank")
    ]
    assert "next_map_slot3" not in loader[loader.index("next_expand_bundle:"):]
    assert "call next_map_slot2" in install
    assert "ld hl, 0x7000" in install
    assert "ld de, 0x5000" in install
    assert "ld a, next_overlay_page_base" in install
    assert "ld b, next_overlay_page_count" in install
    assert "ld bc, 0x1000" in install
    assert source_int(loader, "next_overlay_page_count", r"EQU") == OVERLAY_PAGE_COUNT
    # The compressed pages overlap the default shadow Layer 2 range.
    assert loader.count("layer2_port") == 2
    assert re.findall(r"ld bc, layer2_port\n +([^\n]+)\n +out \(c\), a", loader) == [
        "ld a, 2", "xor a",
    ]

    makefile = (ROOT / "Makefile").read_text(encoding="utf-8")
    compressed_page = source_int(loader, "next_compressed_page_base", r"EQU")
    assert source_int(makefile, "NEXT_BUNDLE_BANK_BASE", r":=") == LOADER_COMPRESSED_BANK_BASE == 12
    assert compressed_page == LOADER_COMPRESSED_BANK_BASE * 2
    bundle_page = source_int(loader, "next_bundle_page_base", r"EQU")
    assert compressed_page + 2 * source_int(makefile, "NEXT_MAX_BUNDLE_BANKS", r":=") == bundle_page
    overlay_page = source_int(loader, "next_overlay_page_base", r"EQU")
    bundle_pages = source_int(loader, "next_bundle_page_count", r"EQU")
    overlay_offset = source_int(makefile, "NEXT_OVERLAY_OFFSET", r":=")
    assert overlay_offset % PAGE_SIZE == 0
    assert overlay_page == bundle_page + overlay_offset // PAGE_SIZE
    assert bundle_pages == LOADER_RAW_BANK_COUNT * 2
    contract = re.sub(r"[ \t]*;.*", "", (ROOT / "asm/next/board3d_contract.inc").read_text())
    assert source_int(contract, "B3_KERNEL_PAGE", r"EQU") == 37
    assert source_int(contract, "B3_RESOURCE_PAGE", r"EQU") == overlay_page + OVERLAY_PAGE_COUNT == 70
    assert bundle_page + bundle_pages == 72

    header_path = ROOT / "src/spectrum/overlay/overlay.h"
    next_constants = {
        item["name"]: item["value"]
        for item in parse_constants(
            header_path,
            "SPECTRUM_OVL_",
            defines={"NETCHESSZX_NEXT", "NETCHESSZX_NEXT_BANKING"},
        )
    }
    classic_constants = {
        item["name"]: item["value"]
        for item in parse_constants(header_path, "SPECTRUM_OVL_")
    }
    assert "SPECTRUM_OVL_BLOCK_SIZE" not in next_constants
    assert "SPECTRUM_OVL_JOURNAL" not in next_constants
    assert next_constants["SPECTRUM_OVL_RECOVERY"] == 17
    assert classic_constants["SPECTRUM_OVL_RECOVERY"] == 18
    for offset, name in enumerate(EXTRAS[1:], 1):
        assert next_constants[f"SPECTRUM_OVL_{name}"] == 17 + offset
        assert classic_constants[f"SPECTRUM_OVL_{name}"] == 18 + offset
    # Every target's ids follow ORDER + its Makefile ATLAS_EXTRA, and the
    # composition roots' EQU copies match; mutations must be reported.
    assert check_target_overlay_ids(ROOT) == []
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        for rel in ("Makefile", "src/spectrum/overlay/overlay.h",
                    "asm/spectrum/screen.asm", "asm/app/board_hints_contract.inc",
                    "asm/next/screen.asm", "docs/overlay_capabilities.json"):
            (work / rel).parent.mkdir(parents=True, exist_ok=True)
            (work / rel).write_text((ROOT / rel).read_text(encoding="utf-8"),
                                    encoding="utf-8")
        assert check_target_overlay_ids(work) == []
        id_header = work / "src/spectrum/overlay/overlay.h"
        pristine = id_header.read_text(encoding="utf-8")
        id_header.write_text(pristine.replace(
            "NETCHESSZX_OVERLAY_OPTIONAL_FIRST 18u", "NETCHESSZX_OVERLAY_OPTIONAL_FIRST 19u"),
            encoding="utf-8")
        assert any("next REVIEW_IO at ID 18" in error for error in check_target_overlay_ids(work))

        work_makefile = work / "Makefile"
        makefile_text = work_makefile.read_text(encoding="utf-8")
        work_makefile.write_text(makefile_text.replace(
            "ATLAS_SEED_PROFILE=next ATLAS_EXTRA='RECOVERY $(STUDY_OVERLAYS)'",
            "ATLAS_SEED_PROFILE=next ATLAS_EXTRA='REVIEW_IO RECOVERY REVIEW STUDY "
            "REVIEW_PGN PGN_TEXT PGN_TAG PGN_SAN REVIEW_FILES'"), encoding="utf-8")
        id_header.write_text(pristine.replace(
            "#define SPECTRUM_OVL_RECOVERY 17u", "#define SPECTRUM_OVL_RECOVERY 18u"
        ).replace(
            "#define SPECTRUM_OVL_REVIEW_IO 18u", "#define SPECTRUM_OVL_REVIEW_IO 17u"
        ), encoding="utf-8")
        errors = check_target_overlay_ids(work)
        assert any("next REVIEW_IO at ID 17" in error for error in errors)
        assert not any("atlas index" in error for error in errors)
        work_makefile.write_text(makefile_text, encoding="utf-8")
        id_header.write_text(pristine, encoding="utf-8")

        policy = work / "docs/overlay_capabilities.json"
        policy_text = policy.read_text(encoding="utf-8")
        policy.write_text(policy_text.replace(
            '"restore": {\n      "owner": "mixed"', '"restore": {\n      "owner": "core"'),
            encoding="utf-8")
        assert any("RESTORE must have mixed ownership" in error
                   for error in check_target_overlay_ids(work))
        policy.write_text(policy_text, encoding="utf-8")

        id_header.write_text(pristine.replace(
            "#ifndef NETCHESSZX_NEXT\n#ifndef NETCHESSZX_SPECTRANEXT\n",
            "#ifndef NETCHESSZX_SPECTRANEXT\n#ifndef NETCHESSZX_UNUSED\n"),
            encoding="utf-8")
        assert any("next SPECTRUM_OVL_JOURNAL" in error
                   for error in check_target_overlay_ids(work))
        id_header.write_text(pristine, encoding="utf-8")
        next_screen = work / "asm/next/screen.asm"
        next_screen.write_text(next_screen.read_text(encoding="utf-8").replace(
            "SPECTRUM_OVL_INPUT_EDIT EQU 9", "SPECTRUM_OVL_INPUT_EDIT EQU 8"),
            encoding="utf-8")
        assert any("asm/next/screen.asm: SPECTRUM_OVL_INPUT_EDIT" in error
                   for error in check_target_overlay_ids(work))

    manifest = {
        "version": MANIFEST_VERSION,
        "api": [],
        "overlay_constants": [],
        "overlay_context_constants": [],
        "session_route_constants": [],
        "resident_symbols": [],
        "missing_required": [],
        "markers": {"_overlay_code_slot": "0x6000"},
    }
    baseline = dict(manifest)
    baseline["markers"] = {"_overlay_code_slot": "0x6800"}
    assert any(
        "_overlay_code_slot" in error
        for error in compare_manifests(baseline, manifest, False)
    )

    classic_loader = (ROOT / "asm/esxdos/overlay_loader.asm").read_text(
        encoding="utf-8"
    )
    assert "_overlay_code_slot EQU 0x6800" in classic_loader
    assert "cp 8" in classic_loader
    assert source_int(classic_loader, "ovl_atlas_fingerprint_offset", r"EQU") == FINGERPRINT_OFFSET
    # Classic also includes JOURNAL; its full table must fit before the fingerprint.
    entries = [(HEADER_LEN + i * 16, 16) for i in range(OVERLAY_PAGE_COUNT + 1)]
    header = build_header(entries)
    assert len(header) == HEADER_LEN and 8 + 4 * len(entries) <= FINGERPRINT_OFFSET
    assert "0xed, 0x91" not in classic_loader.lower()
    assert "OVERLAY_BLOCK_SIZE=8192" in makefile
    assert "OVERLAY_SIZE_LIMIT=4096" in makefile
    assert source_int(makefile, "NEXT_ZX_ORG", r":=") == RESIDENT_MIRROR_BASE
    assert MAIN_BANKS[0] == (5, 0x4000)
    assert "ZX_ORG=$(NEXT_ZX_ORG)" in makefile
    flat_makefile = " ".join(makefile.split())
    assert "$(wildcard asm/platform/input_*.inc)" in flat_makefile
    assert "RESIDENT_INCLUDE_DEPS += $(UX_ASM_INCLUDES)" in flat_makefile
    nex_inputs = makefile[
        makefile.index("NEXT_NEX_INPUTS :=") : makefile.index(".NOTPARALLEL:")
    ]
    assert "$(RESIDENT_INCLUDE_DEPS)" in nex_inputs
    assert "tools/build_overlays.py" in nex_inputs
    assert "$(EDITOR_STATE_ASM)" in nex_inputs
    assert "$(JOURNAL_ASM)" in nex_inputs
    assert (
        "RESIDENT_INCLUDE_DEPS='$(RESIDENT_INCLUDE_DEPS) "
        "$(NEXT_GRAPHICS_BANK_LAYOUT) $(NEXT_EXTENSION_INCLUDES)'"
        in flat_makefile
    )
    assert source_int(makefile, "NEXT_MIN_SP_GAP", r":=") == 3072
    assert "--min-sp-gap $(NEXT_MIN_SP_GAP)" in makefile
    # 128K atlas headroom and cache claims are separate from game allocations.
    assert classic_cache({"ovl_atlas_count": 27}) is None
    limits = {"classic_cache_slots": 35, "classic_review_id": 28}
    for count, review, free, unassigned, warnings in (
        (26, 7, 9, 2, 0),
        (27, 7, 8, 1, 0),
        (28, 7, 7, 0, 1),
        (29, 0, 6, 6, 1),
        (35, 0, 0, 0, 1),
    ):
        cache = classic_cache({"ovl_atlas_count": count, **limits})
        assert cache["review_cache_claim_slots"] == review
        assert cache["atlas_free_slots"] == free
        assert cache["unassigned_slots"] == unassigned
        lines = classic_cache_lines(cache)
        assert sum(line.startswith("[WARN]") for line in lines) == warnings, (count, lines)
    try:
        classic_cache({"ovl_atlas_count": 36, **limits})
    except SystemExit as exc:
        assert "36 overlays for 35 cache slots" in str(exc)
    else:
        raise AssertionError("Classic atlas exceeded the 128K cache slots")
    assert not check_hard_limits(
        {"memory": {"register_sp_gap_bytes": 3072}}, 3072
    )
    assert check_hard_limits(
        {"memory": {"register_sp_gap_bytes": 3071}}, 3072
    )
    print("Next mirrored direct-MMU overlay layout ok")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
