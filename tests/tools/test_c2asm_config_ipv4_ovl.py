#!/usr/bin/env python3
"""Compare CONFIG/SETUP IPv4 ASM with the C format reference on a Z80."""

from pathlib import Path
import tempfile

from c2asm_vectors import INTERPRETER, LOG_ADDR, TARGETS, compile_module, link_and_run
from test_spectrum_asm_vectors import ROOT


SOURCE = r"""
#include "spectrum/config/app_config_format.h"
typedef char record_contract[NETCHESSZX_APP_CONFIG_HOST_OFF == 29 &&
    NETCHESSZX_APP_CONFIG_READ_SIZE == 58 ? 1 : -1];
uint8_t test_ip(const uint8_t *text) __z88dk_fastcall
{ return netchesszx_app_config_ipv4_valid(text); }
uint8_t test_record(const uint8_t *record) __z88dk_fastcall
{ return netchesszx_app_config_validate(record); }
"""

OPS = r"""
op_table: DEFW op_ip, op_record
op_ip:
    ld de, _netchesszx_direct_host
    call copy_input
    ld hl, _netchesszx_direct_host
    call _test_ip
    ld a, l
    call log_a
    call su_validate_ip
    call log_a
    ld a, 0
    jr z, ip_zero
    inc a
ip_zero:
    call log_a
    ld de, _netchesszx_direct_host
    call verify_input
    jp next_op
op_record:
    ld de, record
    call copy_input
    ld hl, record
    call _test_record
    ld a, l
    call log_a
    ld de, record
    call verify_input
    jp next_op
copy_input:
    call fetch
    ld (input_size), a
    ld b, a
    ld hl, (script_ptr)
    ld (input_start), hl
copy_loop:
    call fetch
    ld (de), a
    inc de
    djnz copy_loop
    ret
verify_input:
    ld hl, (input_start)
    ld a, (input_size)
    ld b, a
verify_loop:
    ld a, (de)
    cp (hl)
    ld a, 0xeb
    jp nz, fail
    inc hl
    inc de
    djnz verify_loop
    ret
input_start: DEFW 0
input_size: DEFB 0
record: DEFS 58
_netchesszx_direct_host: DEFS 256
"""


def ip_valid(text: str) -> bool:
    groups = text.split(".")
    return len(groups) == 4 and all(
        1 <= len(g) <= 3 and all("0" <= c <= "9" for c in g) and int(g) <= 255
        for g in groups
    )


def ip_cases() -> list[str]:
    cases = ["0.0.0.0", "255.255.255.255", "001.002.003.004", "000.000.000.000"]
    for position in range(4):
        for word in (
            "",
            "0",
            "00",
            "000",
            "0000",
            "9",
            "99",
            "255",
            "256",
            "999",
            "65535",
            "65536",
            "-1",
            "+1",
            " 1",
            "1 ",
            "1a",
        ):
            parts = ["1"] * 4
            parts[position] = word
            cases.append(".".join(parts))
    cases += [
        "",
        ".",
        "1",
        "1.2",
        "1.2.3",
        "1.2.3.4.5",
        "1.2.3.4.",
        "1.2.3.4x",
        "1.2.3.4\n",
        "1..2.3.4",
        "1/2.3.4",
        "1.2.3.\xff",
        "0" * 240 + ".1.1.1",
    ]
    return list(dict.fromkeys(cases))


def make_record(host: bytes, review: int = 0, every: int = 3,
                room: bytes = b"NC12AF", flags: int = 1) -> bytes:
    record = bytearray(58)
    record[:6] = b"SHCF\x01\x2e"
    record[6] = flags  # 1: DIRECT JOIN, which requires a valid address.
    record[8:10] = b"\x02\x02"
    record[10:12] = b"\x88\x13"
    record[12:12 + len(room) + 1] = room + b"\0"
    record[26:28] = bytes((review, every ^ 3))
    record[29:45] = host.ljust(16, b"\0")
    crc = 0
    for byte in record[:45]:
        crc ^= byte
        for _ in range(8):
            crc = ((crc << 1) ^ (7 if crc & 0x80 else 0)) & 255
    record[45] = crc
    return bytes(record)


def main() -> None:
    cases = ip_cases()
    records = [
        (make_record(t.encode("latin-1")), ip_valid(t)) for t in cases if len(t) <= 15
    ]
    records += [
        (make_record(b"1" * 16), False),
        (make_record(b"0000.000.000.000"), False),
    ]
    records += [
        (make_record(b"192.168.1.2", flags, every),
         not (flags & 8 or flags & 3 == 3) and 1 <= every <= 99)
        for flags in (0x80, 0xC0, 0xF6, 0x83, 0x88, 0xFF)
        for every in (0, 1, 3, 99, 100)
    ]
    # MQTT records validate the room: N, broker letter C-E, four digits.
    records += [
        (make_record(b"", room=room, flags=3),
         room[:1] == b"N" and room[1:2] in (b"C", b"D", b"E")
         and len(room) == 6 and all(c in b"0123456789ABCDEF" for c in room[2:]))
        for room in (b"NC12AF", b"ND12AF", b"NE0000", b"NF12AF", b"NB12AF",
                     b"NA12AF", b"ND12AG", b"XD12AF", b"ND12A", b"NE12AF0")
    ]
    script = ["script:"]
    expected = bytearray()
    for text in cases:
        data = text.encode("latin-1") + b"\0"
        script.append("DEFB 1," + str(len(data)) + "," + ",".join(map(str, data)))
        expected.extend([ip_valid(text)] * 3)
    for record, valid in records:
        script.append("DEFB 2,58," + ",".join(map(str, record)))
        expected.append(valid)
    script.append("DEFB 0")
    kernels = (ROOT / "asm/spectrum/shrink_kernels.asm").read_text()
    parser = kernels[
        kernels.index("netchesszx_load_stack_args2:") : kernels.index(
            "; DIRECT assembles the role-owner parser"
        )
    ]
    parser += kernels[
        kernels.index("_netchess_mqtt_session_parse_u16_token:") : kernels.index(
            "_netchesszx_asm_line_has:"
        )
    ]
    setup = (ROOT / "asm/overlay/setup/entry_setup.asm").read_text()
    setup = setup[setup.index("su_validate_ip:") : setup.index("su_parse_port:")]
    setup += "\nPUBLIC su_validate_ip\nEXTERN _netchesszx_direct_host\n"
    setup += "EXTERN _netchess_mqtt_session_parse_u16_token\nsu_scratch: DEFS 2\n"
    config = (ROOT / "asm/overlay/config/entry_config.asm").read_text()
    config = config[config.index("PUBLIC _netchesszx_app_config_ipv4_valid") :]
    harness = f"LOG_ADDR EQU {LOG_ADDR}\n" + INTERPRETER + OPS + parser
    harness += "\n" + "\n".join(script) + "\n"
    for target, _, defines in TARGETS:
        with tempfile.TemporaryDirectory(prefix="config_ipv4_") as directory:
            tmp = Path(directory)
            source = tmp / "format.c"
            source.write_text(SOURCE)
            for kind, extra in (("asm", ()), ("c", ("-DCONFIG_ASM_KERNELS=0",))):
                module = compile_module(
                    source, tmp / f"format_{kind}.asm", defines + extra
                )
                log = link_and_run(
                    tmp,
                    kind,
                    module,
                    harness,
                    (),
                    imports=("_test_ip", "_test_record", "su_validate_ip"),
                    extra=(setup, config) if kind == "asm" else (setup,),
                )
                assert log == expected, (
                    target,
                    kind,
                    [
                        (i, a, b)
                        for i, (a, b) in enumerate(zip(log, expected))
                        if a != b
                    ][:10],
                )
        print(
            f"CONFIG IPv4 {target}: {len(cases)} parser / {len(records)} record cases, ASM/C/SETUP PASS"
        )


if __name__ == "__main__":
    main()
