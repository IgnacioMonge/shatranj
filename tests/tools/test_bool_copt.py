#!/usr/bin/env python3
"""Check boolean diamonds in real SDCC output and preserve all AF/label entries."""

from __future__ import annotations

import subprocess
import tempfile
from pathlib import Path

from test_spectrum_asm_vectors import (
    ROOT, assemble_vector, execute_vector, required_tool, symbol_address,
)


RULES = (ROOT / "tools/netchesszx_bool_copt",
         ROOT / "tools/netchesszx_overlay_copt")
MARKER = "; peephole netchess-bool-diamond-"


def optimize(source: str, rules: Path = RULES[0]) -> str:
    run = subprocess.run([required_tool("z88dk-copt"), str(rules)],
                         input=source, capture_output=True, text=True)
    assert run.returncode == 0, run.stdout + run.stderr
    assert not run.stderr, run.stderr
    return run.stdout


def diamond(name: str, condition: str) -> str:
    return (f"{name}:\n\tjr\t{condition},l_{name}_zero\n"
            f"\tld\ta,0x01\n\tjr\tl_{name}_end\n"
            f"l_{name}_zero:\n\txor\ta,a\nl_{name}_end:\n")


def compiler_probe(tmp: Path) -> None:
    source = tmp / "probe.c"
    source.write_text("unsigned char eq(unsigned char a, unsigned char b) "
                      "{ return a == b; }\n"
                      "unsigned char ne(unsigned char a, unsigned char b) "
                      "{ return a != b; }\n"
                      "void tern(unsigned char a, unsigned char *out) "
                      "{ *out = a ? 1 : 0; }\n", encoding="ascii")
    flags = [required_tool("zcc"), "+z80", "-vn", "-clib=sdcc_iy", "-SO3",
             "-compiler=sdcc", "-Cs--no-reg-params", "--opt-code-size",
             "--fomit-frame-pointer", "-Cs--max-allocs-per-node50000"]
    output = []
    for name, custom in (("raw", []), *((rules.stem, [f"-custom-copt-rules={rules}"])
                                      for rules in RULES)):
        asm = tmp / f"{name}.asm"
        run = subprocess.run([*flags, *custom, "-S", str(source), "-o", str(asm)],
                             cwd=tmp, capture_output=True, text=True)
        assert run.returncode == 0, run.stdout + run.stderr
        output.append(asm.read_text())
    assert MARKER not in output[0]
    assert "\txor\ta, a\n" in output[0], output[0]
    for rules, folded in zip(RULES, output[1:]):
        assert folded.count(MARKER + "nz") == 2, folded
        assert folded.count(MARKER + "z") == 1, folded
        assert optimize(output[0], rules) == folded
    assert output[1] == output[2]


def main() -> None:
    with tempfile.TemporaryDirectory(prefix="bool-copt-") as directory:
        tmp = Path(directory)
        compiler_probe(tmp)
        original = "".join(diamond(f"original_{c}", c).replace(
            "\txor\ta,a", "\txor\ta, a" if c == "Z" else "\txor\ta,a")
            + "\tret\n" for c in ("NZ", "Z"))
        folded = optimize(original.replace("original_", "folded_"))
        assert folded.count(MARKER) == 2
        # Equal generated code lets both rule files share the exhaustive vectors.
        assert optimize(original.replace("original_", "folded_"), RULES[1]) == folded
        # The DE-clobbering push-frame helper is gone: a pushed frame argument
        # becomes a call to the HL-only load helper followed by the same push.
        frame_arg = "\tld\tl,(ix+4)\n\tld\th,(ix+5)\n\tpush\thl\n"
        for rules in RULES:
            out = optimize(frame_arg, rules)
            assert "call\t_netchesszx_asm_ld_hl_ix4" in out
            assert out.endswith("\tpush\thl\n")
            assert "push_frame_arg" not in out
        # Any other adjacent IX-frame HL load becomes CALL + the signed offset.
        for rules in RULES:
            for low, high in (("+10", "+11"), ("-6", "-5"), ("-128", "-127"),
                              ("+126", "+127")):
                out = optimize(f"\tld\tl,(ix{low})\n\tld\th,(ix{high})\n", rules)
                assert out.startswith("\tEXTERN\t_netchesszx_asm_ld_hl_ix_d\n"
                                      "\tcall\t_netchesszx_asm_ld_hl_ix_d\n"
                                      f"\tdefb\t{low}\n"), out
            for kept in ("\tld\tl,(ix+10)\n\tld\th,(ix+12)\n",
                         "\tld\th,(ix+11)\n\tld\tl,(ix+10)\n",
                         "\tld\tl,(iy+10)\n\tld\th,(iy+11)\n"):
                assert optimize(kept, rules) == kept, (rules, kept)
        # Execute the helper for every signed d: HL equals the inline load and
        # AF (255 distinct F values), BC, DE, IX and SP come back unchanged.
        kernels = (ROOT / "asm/spectrum/shrink_kernels.asm").read_text(encoding="ascii")
        helper = kernels[kernels.index("_netchesszx_asm_ld_hl_ix_d:"):
                         kernels.index("; Custom COPT turns the 5-byte")]
        frame = bytes((i * 37 + 11) & 0xFF for i in range(257))
        cases = []
        for d in range(-128, 127):
            hl = frame[128 + d] | frame[129 + d] << 8
            af, bc, de = 0xA500 | (d & 0xFF), (0x1234 ^ d) & 0xFFFF, (0x5678 + d) & 0xFFFF
            cases.append(f"""
    ld bc,{bc}
    ld de,{af}
    push de
    pop af
    ld de,{de}
    call _netchesszx_asm_ld_hl_ix_d
    defb {d}
    ld (got),hl
    ld (got+2),bc
    ld (got+4),de
    ld (got+6),sp
    ld (got+8),ix
    push af
    pop hl
    ld (got+10),hl
    call check
    defw {hl},{bc},{de},0xff00,frame+128,{af}
""")
        harness = tmp / "ix_d.asm"
        harness.write_text("SECTION code_user\ntest_start:\n    ld sp,0xff00\n"
                           "    ld ix,frame+128\n" + "".join(cases) + """
    xor a
    jr test_store
check:
    pop hl
    ld de,got
    ld b,12
check_loop:
    ld a,(de)
    cp (hl)
    jr nz,test_fail
    inc hl
    inc de
    djnz check_loop
    jp (hl)
test_fail:
    ld a,1
test_store:
    ld (test_result),a
test_done:
    halt
test_result:
    defb 255
got:
    defs 12
frame:
    defb """ + ",".join(map(str, frame)) + "\n" + helper, encoding="ascii")
        binary = tmp / "ix_d.bin"
        mapping = assemble_vector(required_tool("z80asm"), harness, [], binary)
        result, log, pc, *_ = execute_vector(required_tool("z88dk-ticks"), binary,
                                            mapping, counter=20000000)
        assert pc == symbol_address(mapping, "test_done"), log
        assert result == 0, log
        # Only exact adjacent instructions and compiler-style label tokens match.
        for condition in ("NZ", "Z"):
            probe = diamond("guard", condition)
            for guarded in (probe.replace("l_guard_zero:", "different:"),
                            probe.replace("\txor\ta,a", "\tinc\ta"),
                            probe.replace("\tld\ta,0x01", "\tld\ta,0x02"),
                            probe.replace("\txor\ta,a", "\txor\ta, a+1"),
                            probe.replace("l_guard_end", "l_guard_end+1"),
                            probe.replace("\tld\ta,0x01", "entry:\n\tld\ta,0x01"),
                            probe.replace("l_guard_zero:", "l_guard_zero:\nentry:"),
                            probe.replace("\tjr\tl_guard_end", "entry:\n\tjr\tl_guard_end"),
                            '\tdefm "' + probe.replace("\n", "\\n") + '"\n'):
                for rules in RULES:
                    assert optimize(guarded, rules) == guarded, (rules, guarded)

        checks = []
        for condition in ("NZ", "Z"):
            for entry in ("", "_zero", "_end"):
                before = f"original_{condition}" if not entry else f"l_original_{condition}{entry}"
                after = before.replace("original_", "folded_")
                checks.append(f"""
    push de
    pop af
    call {before}
    push af
    pop hl
    push de
    pop af
    call {after}
    push af
    pop bc
    ld a,h
    cp b
    jp nz,test_fail
    ld a,l
    cp c
    jp nz,test_fail
""")
        harness = tmp / "vectors.asm"
        harness.write_text("""
SECTION code_user
test_start:
    ld sp,0xff00
    ld de,0
test_loop:
""" + "".join(checks) + """
    inc de
    ld a,d
    or e
    jp nz,test_loop
    xor a
    jr test_store
test_fail:
    ld a,1
test_store:
    ld (test_result),a
test_done:
    halt
test_result:
    defb 255
""" + original + folded, encoding="ascii")
        binary = tmp / "vectors.bin"
        mapping = assemble_vector(required_tool("z80asm"), harness, [], binary)
        result, log, pc, *_ = execute_vector(required_tool("z88dk-ticks"), binary,
                                            mapping, counter=1000000000)
        assert pc == symbol_address(mapping, "test_done"), log
        assert result == 0, log

        # An enclosing JR at either signed displacement limit remains in range.
        spans = ("SECTION code_user\n\tjr\tforward_end\n\tdefs\t120\n"
                 + diamond("forward", "NZ") + "forward_end:\nbackward_start:\n"
                 "\tdefs\t119\n" + diamond("backward", "Z")
                 + "\tjr\tbackward_start\n")
        assert optimize(spans, RULES[1]) == optimize(spans)
        sizes = []
        for name, content in (("before", spans), ("after", optimize(spans))):
            asm = tmp / f"{name}.asm"
            asm.write_text(content, encoding="ascii")
            binary = tmp / f"{name}.bin"
            assemble_vector(required_tool("z80asm"), asm, [], binary)
            sizes.append(binary.stat().st_size)
        assert sizes[0] - sizes[1] == 4, sizes
    print("Resident/overlay boolean COPT passed: 3 real SDCC hits each (2 NZ, 1 Z); "
          "393216 shared AF/entry comparisons; "
          "JR displacement limits; 2 bytes saved per diamond; "
          "IX-frame HL helper exact for d = -128..126")


if __name__ == "__main__":
    main()
