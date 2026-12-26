#!/usr/bin/env python3
"""Run the CONFIG record kernels (src/spectrum/config/app_config_format.h and
src/spectrum/overlay/config_ovl.c) as the hand-written Z80 and as their C
(CONFIG_ASM_KERNELS=0) over stored, first and refused saves, records with any
byte in every field, and validation of records broken one field at a time.
Both must return the same value and leave the same settings and record, the
ASM may not reach deeper into the stack than the C, and seeded mutants of the
ASM must fail."""

from __future__ import annotations

import random
import re
import struct
import tempfile
from pathlib import Path

from c2asm_calls import helpers
from c2asm_vectors import ALL_TARGETS as TARGETS
from c2asm_vectors import Vector, compile_functions
from asm_harness import ROOT

SOURCE = "src/spectrum/overlay/config_ovl.c"
ASM_NAMES = (
    "netchesszx_app_config_crc8",
    "netchesszx_app_config_validate",
    "config_view_identity",
    "config_view_host",
    "config_view_player",
    "config_set_player",
    "config_pack",
    "config_pack_for_save",
    "config_apply",
)
C_NAMES = (
    "netchesszx_app_config_crc8",
    "netchesszx_app_config_has_nul",
    "netchesszx_app_config_room_valid",
    "netchesszx_app_config_ipv4_valid",
    "netchesszx_app_config_timezone_valid",
    "netchesszx_app_config_validate",
    "config_pack_review",
    "config_pack",
    "config_apply",
    "config_pack_for_save",
)
SCRATCH = {"Classic": 0x672B, "Next": 0x3C78, "SpectraNext": 0x672B}
PLAYER = {"Classic": 0x65DF, "Next": 0x3F30, "SpectraNext": 0x65DF}
LINK, CODE, CODE_ON = 0x5BD7, 0x5BF5, 0x5BFB  # Spectranext fixed low RAM

FIELDS = (  # harness label, size
    ("_netchesszx_session_role", 1),
    ("_netchesszx_transport", 1),
    ("_netchesszx_local_color", 1),
    ("_netchesszx_host_color", 1),
    ("_netchesszx_host_color_ready", 1),
    ("_netchesszx_notation", 1),
    ("_netchesszx_movement_hints", 1),
    ("_netchesszx_board_theme_index", 1),
    ("_netchesszx_piece_set_index", 1),
    ("_netchesszx_direct_host", 16),
    ("_netchesszx_direct_port", 2),
    ("_netchesszx_timezone", 1),
    ("_netchesszx_timezone_last", 1),
    ("_netchesszx_review_flags", 1),
    ("_netchesszx_review_every_x", 1),
    ("_netchesszx_audio_mute", 1),
    ("_netchesszx_cpu_level", 1),
    ("_netchesszx_mqtt_code", 17),
    ("_spectrum_next_3d_start_view", 1),
    ("_setup_config_record", 58),
    ("guard", 4),
)
STATE = sum(size for _, size in FIELDS)
LOW = 11 + 1 + 1 + 6
CASE = 2 + STATE + LOW
STACK = 64
RECORD = 1 + STATE + LOW + 6 + STACK
BATCH = 80
VALIDATE, SAVE, APPLY = range(3)

HARNESS = """
SECTION code_user
test_start:
    ld sp, 0xff00
    ld ix, 0x1234
    ld iy, 0x5c3a
    ld hl, case_data
    ld (case_ptr), hl
    ld hl, result_data
    ld (result_ptr), hl
next_case:
    ld hl, (case_ptr)
    ld de, c_op
    ld bc, 2
    ldir
    ld de, state
    ld bc, STATE
    ldir
    ld de, PLAYER
    ld bc, 11
    ldir
    ld de, LINK
    ldi
    ld de, CODE_ON
    ldi
    ld de, CODE
    ld bc, 6
    ldir
    ld (case_ptr), hl
    ld hl, 0xff00 - STACK - 64
    ld de, 0xff00 - STACK - 63
    ld bc, STACK + 63
    ld (hl), 0xa5
    ldir
    ld a, (c_op)
    or a
    jr z, op_validate
    dec a
    jr z, op_save
    call _config_apply
    ld l, 0
    jr case_done
op_validate:
    ld hl, _setup_config_record
    call _netchesszx_app_config_validate
    jr case_done
op_save:
    ld a, (c_stored)
    ld l, a
    call _config_pack_for_save
case_done:
    ld (r_sp), sp
    ld (r_ix), ix
    ld (r_iy), iy
    ld sp, 0xfdf0
    ld a, l
    ld de, (result_ptr)
    ld (de), a
    inc de
    ld hl, state
    ld bc, STATE
    ldir
    ld hl, PLAYER
    ld bc, 11
    ldir
    ld hl, LINK
    ldi
    ld hl, CODE_ON
    ldi
    ld hl, CODE
    ld bc, 6
    ldir
    ld hl, r_sp
    ld bc, 6
    ldir
    ld hl, 0xff00 - STACK
    ld bc, STACK
    ldir
    ld (result_ptr), de
    ld sp, 0xff00
    ld ix, 0x1234
    ld iy, 0x5c3a
    ld hl, case_count
    dec (hl)
    jp nz, next_case
    xor a
    ld (test_result), a
test_done:
    jp test_done

; char *spectrum_append_text(char *dst, const char *src) __z88dk_callee
_spectrum_append_text:
    pop bc
    pop de
    pop hl
    push bc
at_loop:
    ld a, (hl)
    ld (de), a
    inc hl
    inc de
    or a
    jr nz, at_loop
    dec de
    ex de, hl
    ret

_config_default_code: defm "NC0000", 0
case_ptr: defw 0
result_ptr: defw 0
case_count: defb 0
c_op: defb 0
c_stored: defb 0
r_sp: defw 0
r_ix: defw 0
r_iy: defw 0
test_result: defb 255
"""

# (pattern matched once in the ASM, replacement, targets)
MUTANTS = (
    (r"ld b,6\ncv_magic:", "ld b,5\ncv_magic:"),
    (r"(call _netchesszx_app_config_crc8\n)cp \(hl\)", r"\1cp a"),
    (r"cp 0xc0", "cp 0xc1"),
    (r"cp 0x28", "cp 0x30"),
    (r"cp 127\n", "cp 126\n"),
    (r"(cv_rtc:\ninc hl\nld a,\(hl\)\nadd a,)11", r"\g<1>12"),
    (r"(cv_rtc:(?:\n.*){3}\ncp )25", r"\g<1>26"),
    (r"(jr z,cv_rtc\nadd a,11\ncp )25", r"\g<1>24"),
    (r"or \(hl\)\njr z,cv_no", "and (hl)\njr z,cv_no"),
    (r"ld bc,17", "ld bc,16"),
    (r"ld c,14", "ld c,13"),
    (r"bit 4,a", "bit 5,a"),
    (r"and 6\ncp 6", "and 6\ncp 4"),
    (r"xor 3\ndec a", "xor 2\ndec a"),
    (r"cp 99", "cp 100"),
    (r"(cv_host:\npush hl\nld c,)16", r"\g<1>15"),
    (r"pop bc\njr nz,cv_no", "pop bc\njr c,cv_no"),
    (r"jr z,cv_link", "jr cv_link", "SpectraNext"),
    (r"jr nz,cv_no\njr cv_yes\ncv_link:", "jr cv_yes\ncv_link:", "SpectraNext"),
    (r"bit 1,d\njr nz,cv_room", "bit 1,d\njr c,cv_room"),
    (r"bit 0,d", "bit 3,d"),
    (r"cp 0x4e", "cp 0x4f"),
    (r"sub 0x43\ncp 3", "sub 0x43\ncp 4"),
    (r"ld b,4", "ld b,3"),
    (r"sub 0x11", "sub 0x12"),
    (r"cp_clear:\nld \(hl\),c", "cp_clear:\nld (hl),b"),
    (r"ld bc,0x3a00", "ld bc,0x3900"),
    (r"jr nz,cp_role\ninc c", "jr nz,cp_role\nset 1,c"),
    (r"jr nz,cp_direct", "jr z,cp_direct"),
    (r"IF 1\njr z,cp_code", "IF 1", "SpectraNext"),
    (r"set 3,c", "set 2,c", "SpectraNext"),
    (r"ld hl,_netchesszx_notation", "ld hl,_netchesszx_movement_hints"),
    (r"pop hl\nor l\n", "pop hl\nor h\n"),
    (r"ld hl,_netchesszx_timezone_last\n", "ld hl,_netchesszx_timezone\n"),
    (r"ld de,_setup_config_record\+46", "ld de,_setup_config_record+47"),
    (r"or 0x80", "or 0x81"),
    (r"(jr z,cp_view\nld a,)3", r"\g<1>1"),
    (r"cp_text:\nld a,\(hl\)\nldi", "cp_text:\nldi\nld a,(hl)"),
    (r"and 0x48", "and 0x40"),
    (r"and 0x48", "and 0x08"),
    (r"and 8\n", "and 4\n"),
    (r"or 2\nrrca", "rrca"),
    (r"and 0xf7", "and 0xff"),
    (r"jr nc,ca_network", "jr ca_network"),
    (r"(jr nc,ca_network\n)rlca", r"\1rrca"),
    (r"and 0x3f", "and 0x1f"),
    (r"jr z,cs_first", "jr nz,cs_first"),
    (r"ld bc,35", "ld bc,18"),
    (r"(cs_first:\nld a,)2", r"\g<1>3"),
    (r"ld \(_setup_config_record\+29\),a", "nop"),
    (r"call cp_review", "nop"),
    (r"ld e,a\nand 1\npush af", "ld e,a\nand 2\npush af"),
    (r"and 7\n", "and 3\n"),
    (r"(rrca\nrrca\nrrca\nand )3", r"\g<1>1"),
    (r"and 2\nld b,a", "and 3\nld b,a"),
    (r"and 1\nld c,a", "and 5\nld c,a", "SpectraNext"),
    (r"ld \(_config_match_code\),a", "nop", "SpectraNext"),
    (r"(ld bc,16\nldir\n)xor a\n", r"\1ld a,1\n"),
    (r"sub 3\n", "sub 2\n"),
    (r"jr c,ca_review\nxor a", "jr c,ca_review"),
    (r"(jr c,ca_review\nxor a\n)ld b,a", r"\1nop"),
    (r"srl a", "rra"),
    (r"sbc a,a\ninc a", "sbc a,a\ndec a"),
    (r"cp 20\njr c,ca_level", "cp 21\njr c,ca_level"),  # THINK: LEVEL + 10
    (r"ldir\ninc hl\nld de,_config_player_name", "ldir\nld de,_config_player_name"),
    (r"ld c,11", "ld c,10"),
)


def crc(record: bytes) -> int:
    value = 0
    for byte in record[:45]:
        value ^= byte
        for _ in range(8):
            value = ((value << 1) ^ (7 if value & 0x80 else 0)) & 255
    return value


ROOMS = (b"NC0000", b"ND12AF", b"NE9F0A")
HOSTS = (b"", b"1.2.3.4", b"192.168.100.200")


def good_record(rng: random.Random, match: bool) -> bytearray:
    record = bytearray(58)
    record[:6] = b"SHCF\x01\x2e"
    record[6] = rng.choice((0, 1, 2, 3) + ((4, 5, 8, 12, 13) if match else ()))
    record[7] = rng.randrange(8) | rng.randrange(5) << 3 | rng.randrange(3) << 6
    record[8] = rng.choice((127, 0, 13, 245, 2))
    record[9] = rng.choice((0, 13, 245, 1))
    record[10:12] = rng.choice((b"\x88\x13", b"\x01\x00", b"\x00\x01"))
    record[12:18] = rng.choice(ROOMS)
    record[24:26] = bytes((rng.randrange(10), rng.randrange(2)))
    review = rng.choice((0, 0x80, 0xC1, 0xF6))
    record[26:28] = bytes((review, rng.choice((1, 2, 99)) ^ 3))
    record[28] = rng.choice((0, 3))
    host = rng.choice(HOSTS[1:] if record[6] & 7 == 1 else HOSTS)
    record[29 : 29 + len(host)] = host
    record[45] = crc(record)
    name = bytes(rng.randrange(0x41, 0x5B) for _ in range(rng.randrange(11)))
    record[46:] = name + b"\0" + bytes(rng.randrange(256) for _ in range(11 - len(name)))
    return record


def state(rng: random.Random, **fixed: bytes) -> bytes:
    text = lambda options, size: (
        lambda t: t + b"\0" + bytes(rng.randrange(256) for _ in range(size - 1 - len(t)))
    )(rng.choice(options))
    values = {
        "_netchesszx_session_role": bytes((rng.randrange(2),)),
        "_netchesszx_transport": bytes((rng.randrange(2),)),
        "_netchesszx_local_color": bytes((rng.randrange(2),)),
        "_netchesszx_host_color": bytes((rng.randrange(2),)),
        "_netchesszx_notation": bytes((rng.randrange(2),)),
        "_netchesszx_movement_hints": bytes((rng.randrange(2),)),
        "_netchesszx_board_theme_index": bytes((rng.randrange(5),)),
        "_netchesszx_piece_set_index": bytes((rng.randrange(3),)),
        "_netchesszx_direct_host": text((*HOSTS, b"1.2.3", b"255.255.255.2"), 16),
        "_netchesszx_direct_port": rng.choice((b"\x88\x13", b"\0\0", b"\x01\x00")),
        "_netchesszx_timezone": bytes((rng.choice((127, 0, 13, 245)),)),
        "_netchesszx_timezone_last": bytes((rng.choice((0, 13, 245)),)),
        "_netchesszx_review_flags": bytes((rng.choice((0, 0x40, 0x41, 0x72, 8, 0x3A)),)),
        "_netchesszx_review_every_x": bytes((rng.choice((1, 2, 99)) ^ 3,)),
        "_netchesszx_audio_mute": bytes((rng.randrange(2),)),
        "_netchesszx_cpu_level": bytes((rng.randrange(10),)),
        "_netchesszx_mqtt_code": text((*ROOMS, b"", b"NC123", b"ROOMNAME12345678"), 17),
        "_spectrum_next_3d_start_view": bytes((rng.choice((0, 1)),)),
        **fixed,
    }
    data = b""
    for label, size in FIELDS:
        value = values.get(label) or bytes(rng.randrange(256) for _ in range(size))
        assert len(value) == size, label
        data += value
    return data


def low(rng: random.Random) -> bytes:
    name = bytes(rng.randrange(0x41, 0x5B) for _ in range(rng.randrange(11)))
    name += b"\0" + bytes(rng.randrange(256) for _ in range(10 - len(name)))
    code = bytes(rng.randrange(1, 256) for _ in range(6))
    return name + bytes((rng.randrange(2), rng.randrange(2))) + code


def broken(rng: random.Random, match: bool) -> list[bytes]:
    """Valid records, then each field out of range with a correct CRC."""
    edits = [(offset, value) for offset in range(6) for value in (0, 255)]
    edits += [(6, v) for v in range(16)] + [(6, 1 << b) for b in range(4, 8)]
    edits += [(7, v) for v in range(0, 256, 8)]
    edits += [(o, v) for o in (8, 9) for v in (126, 127, 128, 12, 13, 14, 244, 245, 246)]
    edits += [(10, 0), (11, 0)]
    edits += [(o, v) for o in range(12, 18)
              for v in b"MNOBCDEF/09:@AFG\0"]
    edits += [(18, 1)]
    edits += [(26, v) for v in range(256) if v & 0x88 or v < 8]
    edits += [(27, v ^ 3) for v in (0, 1, 98, 99, 100, 255)]
    records = [bytes(good_record(rng, match)) for _ in range(40)]
    for offset, value in edits:
        for _ in range(2):
            record = good_record(rng, match)
            if 12 <= offset <= 18:  # only MQTT reads ROOM
                record[6] = 2 | rng.randrange(2)
            record[offset] = value
            record[45] = crc(record)
            records.append(bytes(record))
    for _ in range(12):  # no NUL in ROOM or HOST; short and exact fits
        record = good_record(rng, match)
        record[6] = rng.randrange(4)
        start, size = rng.choice(((12, 17), (29, 16)))
        record[start : start + size] = b"1" * size
        if rng.randrange(2):
            record[start + size - 1] = 0
        record[45] = crc(record)
        records.append(bytes(record))
    for _ in range(8):
        record = good_record(rng, match)
        record[45] ^= 1 << rng.randrange(8)
        records.append(bytes(record))
    both = good_record(rng, match)  # port bytes nonzero one at a time
    both[10:12] = b"\0\0"
    both[45] = crc(both)
    return records + [bytes(both)]


def cases(rng: random.Random, match: bool) -> list[bytes]:
    out = []
    for record in broken(rng, match):
        out.append(bytes((VALIDATE, 0)) + state(rng, _setup_config_record=record) + low(rng))
    for _ in range(400):
        record = bytes(good_record(rng, match))
        out.append(
            bytes((SAVE, rng.randrange(2)))
            + state(rng, _setup_config_record=record)
            + low(rng)
        )
    for index in range(256):
        record = good_record(rng, match)
        record[6] = rng.randrange(16 if match else 4)
        record[7] = index
        for offset in (8, 9, 10, 11, *range(12, 45), *range(46, 58)):
            record[offset] = rng.randrange(256)
        record[24] = rng.choice((0, 9, 10, 11, 0x85, 0xD1, index))
        record[25] = rng.choice((0, 1, index))
        record[28] = rng.choice((0, 2, 3, 4, index))
        out.append(bytes((APPLY, 0)) + state(rng, _setup_config_record=bytes(record)) + low(rng))
    # LEVEL around 10 and, with THINK on the Next, 20. Its own generator keeps
    # the other cases as they were.
    level = random.Random(24)
    for value in (9, 10, 19, 20, 21):
        record = good_record(level, match)
        record[24] = value
        out.append(bytes((APPLY, 0)) + state(level, _setup_config_record=bytes(record)) + low(level))
    rng.shuffle(out)
    return out


def functions_text(names, defines, tmp) -> tuple[str, dict[str, int]]:
    text = compile_functions(SOURCE, names, defines, tmp)
    module = (tmp / "config_ovl.asm").read_text(encoding="utf-8")
    aliases = dict(re.findall(r"defc\s+(_config_\w+)\s*=\s*(0x[0-9a-fA-F]+)", module))
    drop = (";", "EXTERN ", "GLOBAL ", "PUBLIC ", "SECTION ")
    lines = (re.sub(r"\s+", " ", line.split(";")[0]).strip() for line in text.splitlines())
    text = "\n".join(
        re.sub(r" ?([,+]) ?", r"\1", line)
        for line in lines
        if line and not line.upper().startswith(drop)
    )
    return text, {key: int(value, 16) for key, value in aliases.items()}


def ipv4_asm() -> str:
    kernels = (ROOT / "asm/spectrum/shrink_kernels.asm").read_text()
    parser = kernels[
        kernels.index("netchesszx_load_stack_args2:") : kernels.index(
            "_netchesszx_asm_proto_copy_token:"
        )
    ] + kernels[
        kernels.index("_netchess_mqtt_session_parse_u16_token:") : kernels.index(
            "_netchesszx_asm_line_has:"
        )
    ]
    config = (ROOT / "asm/overlay/config/entry_config.asm").read_text()
    return parser + config[config.index("_netchesszx_app_config_ipv4_valid:") :]


def build(tmp: Path, name: str, functions: str, where: dict, extra: str) -> Vector:
    equ = "".join(f"{key} EQU 0x{value:04x}\n" for key, value in where.items())
    text = (
        equ
        + f"STATE EQU {STATE}\nSTACK EQU {STACK}\n"
        + HARNESS
        + "state:\n"
        + "".join(f"{label}: defs {size}\n" for label, size in FIELDS)
        + "group_start:\n" + functions + "\ngroup_end:\n" + extra + helpers()
        + f"\ncase_data: defs {BATCH * CASE}\nresult_data: defs {BATCH * RECORD}\n"
    )
    vector = Vector(tmp, name, text, ["__SDCC_IX"])
    assert vector.address("result_data") + BATCH * RECORD < 0xFD00
    return vector


def run(vector: Vector, batch: list[bytes]) -> list[bytes]:
    def seed(patch):
        patch("case_count", bytes((len(batch),)))
        patch("case_data", b"".join(batch))

    data = vector.run(seed, counter=2_000_000_000).data(
        "result_data", len(batch) * RECORD
    )
    return [data[i * RECORD : (i + 1) * RECORD] for i in range(len(batch))]


ABI = struct.pack("<HHH", 0xFF00, 0x1234, 0x5C3A)
END = 1 + STATE + LOW


def depth(record: bytes) -> int:
    stack = record[END + 6 :]
    return STACK - next((i for i, b in enumerate(stack) if b != 0xA5), STACK)


def compare(got: list[bytes], want: list[bytes], where: str) -> None:
    for index, (a, c) in enumerate(zip(got, want)):
        assert a[:END] == c[:END], (where, index, a[:END].hex(), c[:END].hex())
        assert a[END : END + 6] == c[END : END + 6] == ABI, (where, index)


def main() -> None:
    with tempfile.TemporaryDirectory(prefix="c2asm_config_") as directory:
        tmp = Path(directory)
        for target, _, defines in TARGETS:
            match = target == "SpectraNext"
            rng = random.Random(0xC0F1)
            script = cases(rng, match)
            batches = [script[i : i + BATCH] for i in range(0, len(script), BATCH)]
            configure = compile_functions(
                "src/spectrum/session/identity.c",
                ("netchesszx_session_configure",),
                defines,
                tmp,
            )
            configure = "\n".join(
                line for line in configure.splitlines()
                if not line.lstrip().startswith((";", "GLOBAL", "PUBLIC", "SECTION"))
            ) + "\n"
            asm, aliases = functions_text(ASM_NAMES, defines, tmp)
            c, _ = functions_text(C_NAMES, (*defines, "-DCONFIG_ASM_KERNELS=0"), tmp)
            assert "cv_head:" in asm and "cv_head:" not in c
            where = {"PLAYER": PLAYER[target], "LINK": LINK, "CODE": CODE,
                     "CODE_ON": CODE_ON, **aliases}
            assert aliases["_config_player_name"] == PLAYER[target]
            assert aliases["_config_saved"] == SCRATCH[target]
            if match:
                assert aliases["_config_link_match"] == LINK
                assert aliases["_config_match_code"] == CODE
                assert aliases["_config_code_on"] == CODE_ON
            c_vector = build(tmp, f"c_{target}", c, where, configure)
            asm_vector = build(tmp, f"asm_{target}", asm, where, configure + ipv4_asm())
            want = [run(c_vector, batch) for batch in batches]
            got = [run(asm_vector, batch) for batch in batches]
            for index, (a, b) in enumerate(zip(got, want)):
                compare(a, b, f"{target} batch {index}")
            flat = [record for batch in want for record in batch]
            seen = {(case[0], case[1], record[0]) for case, record in zip(script, flat)}
            assert seen == {
                (VALIDATE, 0, 0), (VALIDATE, 0, 1), (APPLY, 0, 0),
                (SAVE, 0, 0), (SAVE, 0, 1), (SAVE, 1, 0), (SAVE, 1, 1),
            }, seen
            deepest = [max(depth(r) for batch in runs for r in batch) for runs in (got, want)]
            assert 0 < deepest[0] <= deepest[1] < STACK, deepest
            caught = 0
            for number, (pattern, replacement, *only) in enumerate(MUTANTS):
                if only and target not in only:
                    continue
                found = len(re.findall(pattern, asm))
                assert found == 1, (target, "mutant pattern", pattern, found)
                vector = build(
                    tmp, f"m{number}_{target}", re.sub(pattern, replacement, asm),
                    where, configure + ipv4_asm(),
                )
                try:
                    for index, batch in enumerate(batches):
                        compare(run(vector, batch), want[index], "mutant")
                except AssertionError:
                    caught += 1
                    continue
                raise AssertionError(f"{target}: mutant {pattern!r} survived")
            sizes = [
                v.address("group_end") - v.address("group_start")
                for v in (asm_vector, c_vector)
            ]
            print(
                f"[OK] {target} CONFIG record: ASM = C on {len(script)} cases, "
                f"{caught} mutants caught; stack {deepest[0]} B, C {deepest[1]} B; "
                f"code {sizes[0]} B, C {sizes[1]} B"
            )


if __name__ == "__main__":
    main()
