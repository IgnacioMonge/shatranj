"""Run the production overwrite publisher against injected filesystem faults."""
from __future__ import annotations

import tempfile
import binascii
from pathlib import Path

from test_spectrum_asm_vectors import (
    ROOT, assemble_vector, execute_vector, required_tool, symbol_address,
    run_journal_scenario, journal_stj, JOURNAL_LOADED, JOURNAL_SNAPSHOT,
    journal_body, JOURNAL_INFO,
)

from overwrite_fs import NAMES, model


def intent(name="01692010"):
    body = b"SWP1" + name.encode()
    return body + binascii.crc_hqx(body, 0xffff).to_bytes(2, "little")


def scenario(tmp: Path, label: str, action: str, present: dict[int, int | bytes], *,
             new: str = "01692011", old: str = "01692010",
             rename_fail: int = 0, unlink_fail: int = 255,
             probe_fail: int = 255, next_target: bool = False, **faults) -> dict:
    setup = ["ld hl,0xc000\n ld de,0xc001\n ld bc,0x9ff\n ld (hl),0\n ldir"]
    data = []
    for index, value in present.items():
        content = bytes([value]) if isinstance(value, int) else value
        addr = 0xc000 + index * 0x100
        setup.append(f"ld a,1\n ld ({addr}),a\n ld hl,{len(content)}\n ld ({addr+1}),hl")
        if content:
            data.append(f"file_{index}: defb " + ",".join(str(v) for v in content))
            setup.append(f"ld hl,file_{index}\n ld de,{addr+16}\n ld bc,{len(content)}\n ldir")
    for symbol, value in faults.items():
        reg = "hl" if symbol in ("fs_budget", "fs_read_fail_call", "fs_read_limit") else "a"
        setup.append(f"ld {reg},{value}\n ld ({symbol}),{reg}")
    source = f"""
SECTION code_user
EXTERN _overwrite_{action}_ovl
test_start:
    ld sp, 0xff00
    ld iy, 0x5c3a
    ld ix, 0x1234
    ld a, 0xc3
    ld (8), a
    ld hl, test_rom
    ld (9), hl
    ld hl, old_name
    ld (0x5fe0), hl
    ld hl, new_name
    ld (0x5fe2), hl
    ld a, {rename_fail}
    ld (rename_fail), a
    ld a, {unlink_fail}
    ld (unlink_fail), a
    ld a, {probe_fail}
    ld (probe_fail), a
    {chr(10).join(setup)}
    call _overwrite_{action}_ovl
    ld (returned), hl
    ld (stack), sp
    xor a
    ld (test_result), a
test_done: jp test_done
test_result: defb 255
returned: defw 0
stack: defw 0
old_name: defm "{old}"
    defb 0
new_name: defm "{new}"
    defb 0
{model().replace("0169201", old[:2] + "69201") if old.startswith("C") else model()}
{chr(10).join(data)}
"""
    harness = tmp / f"{label}.asm"
    harness.write_text(source)
    binary = harness.with_suffix(".bin")
    map_text = assemble_vector(required_tool("z80asm"), harness, [
        ROOT / "asm/overlay/storage/overwrite.asm",
        ROOT / "asm/esxdos/esx_saveload.asm",
        ROOT / "asm/esxdos/esx_fsync.asm",
        ROOT / "asm/esxdos/esx_frename.asm",
    ], binary, defines=["NETCHESSZX_NEXT", "NETCHESSZX_NEXT_BANKING"]
       if next_target else [])
    result, output, pc, _, _ = execute_vector(
        required_tool("z88dk-ticks"), binary, map_text,
        counter=500_000, cpu="z80n" if next_target else "z80")
    assert result == 0 and pc == symbol_address(map_text, "test_done"), output
    ram = binary.with_suffix(".ram").read_bytes()
    active = {}
    for i in range(len(NAMES)):
        addr = 0xc000 + i * 0x100
        size = int.from_bytes(ram[addr+1:addr+3], "little")
        if ram[addr]:
            content = bytes(ram[addr+16:addr+16+size])
            active[i] = content[0] if size == 1 else content
    returned = symbol_address(map_text, "returned")
    stack = symbol_address(map_text, "stack")
    assert int.from_bytes(ram[stack:stack + 2], "little") == 0xff00
    return {"files": active, "result": ram[returned], "ctx": ram[0x5fe4]}


def xfs_vectors(tmp: Path) -> None:
    from xfs_model import XFS_PUBLIC, xfs_files, xfs_init, xfs_model

    for label, files, new_name, failures in (
        ("refresh", {"slot0": (b"new", True)}, "01692011", {}),
        ("same", {"slot0": (b"new", True)}, "01692010", {}),
        ("regressed", {"slot0": (b"new", True)}, "01682010", {}),
        ("favourite", {"slot0": (b"new", True), "tmp": (b"", True)}, "01692011", {}),
        ("marker_collision", {"slot0": (b"new", True), "new": (b"foreign", True)}, "01692011", {}),
        ("target_collision", {"slot0": (b"new", True), "slot1": (b"foreign", True)}, "01692011", {}),
        ("rename_failure", {"slot0": (b"new", True)}, "01692011", {"fail_rename_call": 1}),
        # XFS already replaced the original: an uncertain NEW probe keeps it.
        ("probe_uncertain", {"slot0": (b"new", True)}, "01692011", {"fail_open_call": 1}),
    ):
        init, data = xfs_init(files)
        backend = xfs_model(**failures)
        for before, after in (("SHATRCV0.RCV", "01692010.STJ"),
                              ("SHATRCV1.RCV", "01692011.STJ"),
                              ("SHATJRNL.TMP", "01692010.STF"),
                              ("SHATJRNL.NEW", "01692011.STF")):
            backend = backend.replace(before, after)
        source = f"""
SECTION code_user
EXTERN _overwrite_publish_ovl
{XFS_PUBLIC}
test_start:
    ld sp, 0xff00
{init}
    ld hl, old_name
    ld (0x5fe0), hl
    ld hl, new_name
    ld (0x5fe2), hl
    call _overwrite_publish_ovl
    ld (returned), hl
    xor a
    ld (test_result), a
test_done: jp test_done
test_result: defb 255
returned: defw 0
old_name: defm "01692010"
    defb 0
new_name: defm "{new_name}"
    defb 0
{data}
{backend}
"""
        harness = tmp / f"xfs_overwrite_{label}.asm"
        harness.write_text(source)
        binary = harness.with_suffix(".bin")
        symbols = assemble_vector(required_tool("z80asm"), harness,
            [ROOT / "asm/overlay/storage/overwrite.asm"], binary,
            defines=["NETCHESSZX_SPECTRANEXT"])
        result, output, pc, _, _ = execute_vector(required_tool("z88dk-ticks"),
            binary, symbols, counter=1_000_000)
        assert result == 0 and pc == symbol_address(symbols, "test_done"), (label, output)
        ram = binary.with_suffix(".ram").read_bytes()
        assert ram[symbol_address(symbols, "returned")] == 1, (label, ram[0x5fe4])
        assert ram[symbol_address(symbols, "xm_bad_paths")] == 0, label
        active = xfs_files(ram)
        if label == "refresh":
            assert active["slot0"] is None and active["slot1"] == (b"new", True), active
        else:
            assert active["slot0"] == (b"new", True), (label, active)
            for name in ("slot1", "tmp", "new"):
                assert active[name] == files.get(name), (label, active)


def main() -> None:
    with tempfile.TemporaryDirectory() as directory:
        tmp = Path(directory)
        xfs_vectors(tmp)
        for nxt in (False, True):
            old_stj = journal_stj(JOURNAL_LOADED, b"")
            history = journal_body(["e2e4", "e7e5", "g1f3"])
            staged = run_journal_scenario(
                tmp, f"stage_history_{nxt}", [("info", JOURNAL_INFO), ("stage", "01")],
                files={"STJ": old_stj, "NEW": history}, pend=0x81, next_target=nxt)
            assert staged["STJ"] == old_stj and staged["NEW"] == history, staged
            assert staged["TMP"] == journal_stj(JOURNAL_SNAPSHOT, history, info=JOURNAL_INFO), staged
            for label, fault in (("ok", []), ("write", [("poke16", "fs_budget", 20)]),
                                 ("verify", [("poke", "fs_corrupt_close", 1)])):
                staged = run_journal_scenario(
                    tmp, f"stage_{label}_{nxt}", [*fault, ("stage", "01")],
                    files={"STJ": old_stj}, next_target=nxt)
                assert staged["STJ"] == old_stj, (label, staged)
                assert staged["steps"][-1][0] == (1 if label == "ok" else 0), (label, staged)
                if label == "ok":
                    assert staged["TMP"] == journal_stj(JOURNAL_SNAPSHOT, b"", info=bytes(32)), staged
                    assert staged["stage_name"] == "01000000", staged
            def run(label, action="publish", present=None, **kw):
                if present is None:
                    present = {0: 17} if action == "prepare" else {0: 17, 3: 34}
                if action == "publish" and 6 not in present:
                    present = {**present, 6: intent()}
                return scenario(tmp, f"{label}_{nxt}", action,
                                present,
                                next_target=nxt, **kw)
            assert run("new_stamp") == {"files": {1: 34}, "result": 1, "ctx": 0}
            for slot in ("C1", "C9", "CA"):
                old = slot + "692010"
                result = run("cpu_" + slot, old=old, new=slot + "692011",
                             present={0: 17, 3: 34, 6: intent(old)})
                assert result == {"files": {1: 34}, "result": 1, "ctx": 0}, result
            assert run("same_stamp", new="01692010")["files"] == {0: 34}
            assert run("unknown_clock", new="01000000")["files"] == {0: 34}
            assert run("regressed_clock", new="01682010")["files"] == {0: 34}
            assert run("favourite", present={0: 17, 3: 34, 4: 99})["files"] == {0: 34, 4: 99}
            assert run("foreign_marker", present={0: 17, 3: 34, 5: 99})["files"] == {0: 34, 5: 99}
            assert run("collision", present={0: 17, 1: 99, 3: 34})["files"] == {0: 34, 1: 99}
            s = run("backup_fail", rename_fail=1)
            assert s["result"] == 0 and s["files"] == {0: 17}, s
            s = run("publish_fail", rename_fail=2)
            assert s["result"] == 0 and s["files"] == {0: 17}, s
            s = run("rollback_fail", rename_fail=6)
            assert s["result"] == 0 and s["files"] == {2: 17, 3: 34, 6: intent()}, s
            s = run("cleanup_fail", unlink_fail=2)
            assert s["result"] == 1 and s["files"] == {0: 34, 2: 17, 6: intent()}, s
            s = run("stamp_fail", rename_fail=4)
            assert s["result"] == 1 and s["files"] == {0: 34}, s
            s = run("probe_error", probe_fail=1)
            assert s["result"] == 0 and s["files"] == {0: 17, 3: 34, 6: intent()}, s
            assert run("cut_before_commit", "repair", {2: 17, 6: intent()})["files"] == {0: 17}
            assert run("cut_after_commit", "repair", {0: 34, 2: 17, 6: intent()})["files"] == {0: 34}
            assert run("prepare", "prepare")["files"] == {0: 17, 6: intent()}
            for label, fault in (("disk_full", {"fs_budget": 4}),
                                  ("sync", {"fs_sync_fail": 1}),
                                  ("write_close", {"fs_close_fail": 7}),
                                  ("readback", {"fs_read_fail_call": 1}),
                                  ("corrupt", {"fs_corrupt_close": 7})):
                s = run(f"intent_{label}", "prepare", **fault)
                assert s["result"] == 0 and s["files"] == {0: 17}, s
            assert run("unmarked_backup", "repair", {2: 17})["files"] == {2: 17}
            assert run("unmarked_temp", "repair", {3: 34})["files"] == {3: 34}
            assert run("foreign_sob_repair", "repair", {0: 17, 7: 99})["files"] == {0: 17, 7: 99}
            assert run("foreign_sob_prepare", "prepare", {0: 17, 7: 99})["files"] == {0: 17, 6: intent(), 7: 99}
            assert run("foreign_sob_publish", present={0: 17, 3: 34, 7: 99})["files"] == {1: 34, 7: 99}
            for label, marker in (("foreign", b"foreign"), ("empty", b""), ("partial", b"SWP1"),
                                  ("torn", b"SWP10169"), ("crc", b"SWP101692010xx")):
                files = {0: 17, 2: 99, 3: 34, 6: marker}
                s = run(f"id_{label}", "repair", files)
                # A torn create (an SWP1 prefix under 14 B) drops only the ID.
                kept = files if label in ("foreign", "crc") else {0: 17, 2: 99, 3: 34}
                assert s == {"files": kept, "result": 1, "ctx": 0}, s
                assert run(f"id_{label}_reopen", "repair", s["files"]) == s
            files = {0: 17, 2: 99, 3: 34, 6: intent()}
            s = run("short_marker_read", "repair", files, fs_read_limit=6)
            assert s["result"] == 0 and s["files"] == files, s
            for reserved in (2, 3, 6):
                files = {0: 17, reserved: 99}
                s = run(f"reserved_{reserved}", "prepare", files)
                assert s["result"] == 0 and s["files"] == files, s
            s = run("bad_name", "prepare", old="../escape")
            assert s["ctx"] == 1 and s["files"] == {0: 17}, s
            for old in ("00692010", "11692010", "19692010"):
                assert run(f"invalid_{old}", "prepare", old=old)["ctx"] == 1
    print("Overwrite publication, rollback, repair, metadata and collision vectors passed")


if __name__ == "__main__":
    main()
