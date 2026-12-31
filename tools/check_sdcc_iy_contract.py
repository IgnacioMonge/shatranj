#!/usr/bin/env python3
"""Check the SDCC/IY ABI assumptions used by handwritten Z80 stubs."""

import argparse
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path


PROBE_SOURCE = r"""
#include <stdint.h>

extern uint8_t abi_pair(uint8_t first, uint8_t second);
extern void abi_one(uint8_t value);
extern void abi_mix(uint8_t *first, uint8_t value, uint8_t *last);
extern uint8_t abi_buf[2];

uint8_t abi_probe(void)
{
    return abi_pair(0x12u, 0x34u);
}

void abi_probe_bytes(void)
{
    abi_one(0x56u);
    abi_mix(abi_buf, 0x78u, abi_buf + 1);
}
"""

WORD_PUSH = r"push\t(?:hl|de|bc)\n"
SATURATED_NEG_INDEX_RE = re.compile(r"\b0xfffffff[0-9a-e](?![0-9a-f])", re.IGNORECASE)
INLINE_ASM_RE = re.compile(r"(?is)#asm\b.*?#endasm")


def strip_comments(text: str, suffix: str) -> str:
    if suffix in (".c", ".h"):
        stripped = re.sub(r"/\*.*?\*/", " ", text, flags=re.S)
        stripped = re.sub(r"//[^\n]*", "", stripped)
        return INLINE_ASM_RE.sub(
            lambda match: re.sub(r";[^\n]*", "", match.group(0)), stripped
        )
    return "\n".join(line.split(";", 1)[0] for line in text.splitlines())


def find_saturated_neg_indices(text: str, suffix: str) -> list[tuple[int, str]]:
    cleaned = strip_comments(text, suffix)
    hits = []
    for lineno, line in enumerate(cleaned.splitlines(), 1):
        match = SATURATED_NEG_INDEX_RE.search(line)
        if match:
            hits.append((lineno, match.group(0)))
    return hits


def check_saturated_neg_indices(root: Path, asm_paths: list[Path] | None = None) -> bool:
    candidates = []
    for top in ("asm", "src"):
        top_dir = root / top
        if not top_dir.exists():
            continue
        for path in sorted(top_dir.rglob("*")):
            if path.suffix in (".asm", ".inc", ".c", ".h") and path.is_file():
                candidates.append((path, path.relative_to(root).as_posix()))
    seen = {path.resolve() for path, _ in candidates}
    for extra in asm_paths or ():
        resolved = extra.resolve()
        if resolved in seen or not extra.is_file():
            continue
        seen.add(resolved)
        try:
            label = resolved.relative_to(root).as_posix()
        except ValueError:
            label = str(extra)
        candidates.append((extra, label))

    violations = []
    for path, label in candidates:
        text = path.read_text(encoding="utf-8", errors="replace")
        for lineno, token in find_saturated_neg_indices(text, path.suffix.lower()):
            violations.append(f"{label}:{lineno} ({token})")
    if violations:
        print(
            "[ERR] 32-bit negative literal saturated by z80asm: "
            + ", ".join(violations)
        )
        return False
    print(f"[OK] no z80asm-saturated 0xfffffff[0-9a-e] constants ({len(candidates)} files)")
    return True


def lone_byte_push(asm_text, name, value, between_words):
    """Return an error unless `value` reaches `name` as one pushed byte."""
    call_index = asm_text.find(f"call\t_{name}")
    if call_index < 0:
        return f"{name} call not found"
    segment = asm_text[asm_text.rfind("call\t", 0, call_index) + 1 : call_index]
    byte = re.escape(f"ld\ta,{value}\npush\taf\ninc\tsp\n")
    pattern = WORD_PUSH + ".*" + byte + ".*" + WORD_PUSH if between_words else byte
    if not re.search(pattern, segment, re.S):
        return f"expected uint8 {value} pushed as one byte before {name}"
    return None


def run(argv, cwd):
    return subprocess.run(
        argv,
        cwd=cwd,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        check=False,
    )


def normalize(text):
    return "\n".join(line.strip().lower() for line in text.splitlines())


def check_rst8_iy_file(path, label):
    lines = []
    for source_line in path.read_text(encoding="utf-8").splitlines():
        line = source_line.split(";", 1)[0].strip().lower()
        if line:
            lines.append(line)

    rst_indices = [index for index, line in enumerate(lines) if line == "rst 8"]
    if not rst_indices:
        print(f"[ERR] {label} has no esxDOS RST 8 sites")
        return False
    for index in rst_indices:
        before = lines[:index]
        if before and before[-1] == "ld iy, 0x5c3a":
            before.pop()
        if (not before or index + 2 >= len(lines) or
                before[-1] != "push iy" or
                not lines[index + 1].startswith("defb 0x") or
                lines[index + 2] != "pop iy"):
            print(f"[ERR] {label} RST 8 at site {index} does not preserve IY")
            return False
    print(f"[OK] {label} preserves IY at {len(rst_indices)} RST 8 sites")
    return True


def conditional_lines(path):
    lines = []
    guards = []
    for source_line in path.read_text(encoding="utf-8").splitlines():
        line = source_line.split(";", 1)[0].strip().lower()
        directive = line.lstrip("#").strip().split()
        if directive and directive[0] in ("ifdef", "ifndef"):
            guards.append(
                directive[0] == "ifdef"
                if directive[1] == "netchesszx_next_banking" else None
            )
        elif directive and directive[0] == "else" and guards:
            if guards[-1] is not None:
                guards[-1] = not guards[-1]
        elif directive and directive[0] == "endif" and guards:
            guards.pop()
        elif line:
            lines.append((line, True in guards, False not in guards))
    return lines


def asm_equ(path, name):
    match = re.search(
        rf"(?mi)^{re.escape(name)}\s+equ\s+(0x[0-9a-f]+|[0-9]+)\s*$",
        path.read_text(encoding="utf-8"),
    )
    if not match:
        raise ValueError(f"{name} not found in {path}")
    return int(match.group(1), 0)


def check_next_rst8_mmu1(path, label, extension_page):
    lines = conditional_lines(path)

    rst_indices = [
        index for index, (line, _, active) in enumerate(lines)
        if active and line == "rst 8"
    ]
    enter = "defb 0xed, 0x91, 0x51, 0xff"
    leaves = {
        "defb 0xed, 0x91, 0x51, next_extension_page",
        f"defb 0xed, 0x91, 0x51, 0x{extension_page:02x}",
    }
    if not rst_indices:
        print(f"[ERR] {label} has no Next RST 8 sites")
        return False
    if any(active and not guarded for line, guarded, active in lines if line == enter or line in leaves):
        print(f"[ERR] {label} has an MMU1 write outside NETCHESSZX_NEXT_BANKING")
        return False
    for index in rst_indices:
        before = lines[max(0, index - 3):index]
        after = lines[index + 1:index + 4]
        if (not any(line == enter and guarded and active for line, guarded, active in before) or
                not any(line in leaves and guarded and active for line, guarded, active in after)):
            print(f"[ERR] {label} RST 8 at site {index} does not expose and restore MMU1 ROM")
            return False
    print(f"[OK] {label} protects MMU1 at {len(rst_indices)} RST 8 sites")
    return True


def rst8_sources(root):
    sources = set()
    for top in ("asm", "src"):
        for path in sorted((root / top).rglob("*")):
            if path.suffix not in (".asm", ".inc", ".c", ".h") or not path.is_file():
                continue
            for source_line in path.read_text(encoding="utf-8", errors="replace").splitlines():
                if " ".join(source_line.split(";", 1)[0].lower().split()) == "rst 8":
                    sources.add(path.relative_to(root).as_posix())
                    break
    return sources


def main(argv):
    parser = argparse.ArgumentParser()
    parser.add_argument("--zcc", default="zcc")
    parser.add_argument("--build-dir", default="build")
    parser.add_argument("--root", default=".")
    parser.add_argument("--sources-only", action="store_true")
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args(argv)

    if args.self_test:
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            (d / "asm/x").mkdir(parents=True)
            (d / "asm/x/new.inc").write_text("    RST 8 ; probe\n", encoding="utf-8")
            (d / "src").mkdir()
            (d / "src/y.c").write_text("    rst 8\n", encoding="utf-8")
            assert rst8_sources(d) == {"asm/x/new.inc", "src/y.c"}, rst8_sources(d)
            mmu1_ok = d / "asm/x/mmu1_ok.asm"
            mmu1_ok.write_text(
                "IFDEF NETCHESSZX_NEXT_BANKING\n"
                "    DEFB 0xed, 0x91, 0x51, 0xff\n"
                "    rst 8\n"
                "    defb 0x9a\n"
                "    DEFB 0xed, 0x91, 0x51, next_extension_page\n"
                "ELSE\n"
                "    rst 8\n"
                "    defb 0x9a\n"
                "ENDIF\n",
                encoding="utf-8",
            )
            assert check_next_rst8_mmu1(mmu1_ok, "selftest_ok", 0x20)
            mmu1_bad = d / "asm/x/mmu1_bad.asm"
            mmu1_bad.write_text(
                "    rst 8\n"
                "    defb 0x9a\n",
                encoding="utf-8",
            )
            assert not check_next_rst8_mmu1(mmu1_bad, "selftest_bad", 0x20)
        mix = "call\t_abi_one\npush\thl\nld\ta,0x78\npush\taf\ninc\tsp\ndec\thl\npush\thl\ncall\t_abi_mix"
        assert lone_byte_push("ld\ta,0x56\npush\taf\ninc\tsp\ncall\t_abi_one", "abi_one", "0x56", False) is None
        assert lone_byte_push(mix, "abi_mix", "0x78", True) is None
        assert lone_byte_push(mix.replace("push\taf\ninc\tsp", "push\taf"), "abi_mix", "0x78", True)
        assert lone_byte_push(mix.replace("dec\thl\npush\thl\n", ""), "abi_mix", "0x78", True)
        assert find_saturated_neg_indices("\tld hl,0xfffffffc ; bad\n", ".asm") == [(1, "0xfffffffc")]
        assert not find_saturated_neg_indices("; 0xfffffffc\nld hl,0xffffffff\n", ".asm")
        assert find_saturated_neg_indices("/* 0xfffffffc */\nreturn p[-4];\n", ".c") == []
        assert find_saturated_neg_indices("x = 0xfffffffe;\n", ".c") == [(1, "0xfffffffe")]
        print("[OK] RST 8 source scan self-test")
        return 0

    root = Path(args.root).resolve()
    iy_contracts = (
        ("asm/esxdos/overlay_loader.asm", "Classic overlay loader"),
        ("asm/overlay/about/entry_about.asm", "Classic About overlay"),
        ("asm/overlay/mqtt_tx/rtc_probe.asm", "Classic RTC probe"),
        ("asm/spectrum/classic_boot.asm", "Classic boot capsule"),
        ("asm/spectrum/think_classic_page.asm", "Classic net loader"),
    )
    next_mmu1_contracts = (
        ("asm/esxdos/esx_fileio_spectalk.asm", "Next file I/O"),
        ("asm/esxdos/esx_fileui.asm", "Next favourite file I/O"),

        ("src/spectrum/overlay/mqtt_tx_ovl.c", "Next MQTT_TX RTC"),
        ("asm/esxdos/esx_fseek_set.asm", "Next SAVELOAD F_SEEK"),
        ("asm/esxdos/esx_fsync.asm", "Next SAVELOAD F_SYNC"),
        ("asm/esxdos/esx_frename.asm", "Next overwrite F_RENAME"),
        ("asm/overlay/review_io/file_ports.asm", "Next REVIEW_IO seek"),
        ("asm/overlay/about/entry_about.asm", "Next About overlay"),
        ("asm/update/esx_cwd_io.asm", "Updater CWD esxDOS I/O"),
    )
    covered = rst8_sources(root)
    missing = sorted(covered - {path for path, _ in iy_contracts + next_mmu1_contracts})
    if missing:
        print(f"[ERR] RST 8 sources without an IY/MMU1 contract: {' '.join(missing)}")
        return 1
    print(f"[OK] every RST 8 source has an IY/MMU1 contract ({len(covered)} files)")

    for path, label in iy_contracts:
        if not check_rst8_iy_file(root / path, label):
            return 1

    extension_page = asm_equ(
        root / "asm/next/extension_bank_layout.asm", "next_extension_page"
    )
    for path, label in next_mmu1_contracts:
        if not check_next_rst8_mmu1(root / path, label, extension_page):
            return 1
    if not check_saturated_neg_indices(root):
        return 1
    if args.sources_only:
        return 0

    zcc = shutil.which(args.zcc) or args.zcc
    build_dir = Path(args.build_dir)
    if not build_dir.is_absolute():
        build_dir = root / build_dir
    probe_dir = build_dir / "abi_probe_sdcc_iy"
    probe_dir.mkdir(parents=True, exist_ok=True)

    source_path = probe_dir / "abi_probe.c"
    source_path.write_text(PROBE_SOURCE, encoding="ascii")

    for old in probe_dir.glob("abi_probe*"):
        if old != source_path:
            old.unlink()

    cmd = [
        zcc,
        "+z80",
        "-vn",
        "-clib=sdcc_iy",
        "-SO3",
        "-compiler=sdcc",
        "-Cs--no-reg-params",
        "--opt-code-size",
        "--fomit-frame-pointer",
        "-S",
        str(source_path.name),
        "-o",
        "abi_probe",
    ]
    result = run(cmd, probe_dir)
    if result.returncode != 0:
        sys.stdout.write(result.stdout)
        print("[ERR] SDCC/IY ABI probe compile failed")
        return result.returncode

    asm_files = sorted(probe_dir.glob("abi_probe*.asm"))
    if not asm_files and (probe_dir / "abi_probe").exists():
        asm_files = [probe_dir / "abi_probe"]
    if not asm_files:
        print("[ERR] SDCC/IY ABI probe did not emit asm")
        return 1

    asm_text = normalize(asm_files[0].read_text(encoding="utf-8", errors="replace"))
    packed_word_patterns = [
        ("ld\thl,0x3412", "push\thl"),
        ("ld\tde,0x3412", "push\tde"),
        ("ld\tbc,0x3412", "push\tbc"),
    ]
    call_index = asm_text.find("call\t_abi_pair")
    if call_index < 0:
        print("[ERR] SDCC/IY ABI changed: abi_pair call not found")
        return 1
    before_call = asm_text[:call_index]
    if not any(load in before_call and push in before_call for load, push in packed_word_patterns):
        print("[ERR] SDCC/IY ABI changed: expected uint8,uint8 packed word 0x3412 before abi_pair")
        return 1

    for name, value, between_words in (
        ("abi_one", "0x56", False),
        ("abi_mix", "0x78", True),
    ):
        error = lone_byte_push(asm_text, name, value, between_words)
        if error:
            print(f"[ERR] SDCC/IY ABI changed: {error}")
            return 1

    extra_asm = [*asm_files, *sorted(build_dir.rglob("*.asm")), *sorted(build_dir.rglob("*.lis"))]
    if not check_saturated_neg_indices(root, extra_asm):
        return 1

    print("[OK] SDCC/IY ABI probe: uint8,uint8 packed word; lone uint8 one byte")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
