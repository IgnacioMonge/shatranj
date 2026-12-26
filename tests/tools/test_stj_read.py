#!/usr/bin/env python3
"""stj_read.py decodes STJ1, STJ2, 60-byte legacy snapshots, and headerless TMP."""

from __future__ import annotations

import contextlib
import io
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from tools.stj_read import (  # noqa: E402
    CRC_INIT,
    STJ2_HEADER_SIZE,
    STJ_HEADER_SIZE,
    UNDO_ONE,
    b64_encode,
    crc16_ccitt,
    crc8,
    format_report,
    main,
    parse_bytes,
    record_text,
)

SAMPLES = ROOT / "tests/fixtures/stj"

START = (
    "rnbqkbnr"
    "pppppppp"
    "........"
    "........"
    "........"
    "........"
    "PPPPPPPP"
    "RNBQKBNR"
)
PIECE_TABLE = ".PNBRQK?pnbrqk"


def pack_wire(cells: str = START, ply: int = 0, flags: int = 1) -> bytes:
    wire = bytearray(45)
    for i in range(32):
        hi = PIECE_TABLE.index(cells[i * 2])
        lo = PIECE_TABLE.index(cells[i * 2 + 1])
        wire[i] = (hi << 4) | lo
    wire[32] = (ply & 1) | (0x0F << 2)
    wire[33] = 0xFF
    wire[34] = ply & 0xFF
    wire[35] = ply >> 8
    wire[36] = flags
    wire[43] = 1
    wire[44] = crc8(wire[:44])
    return bytes(wire)


def pack_stj1(records: list[int], complete: bool = True) -> bytes:
    body = bytearray()
    for rec in records:
        body.append(rec & 0xFF)
        body.append(rec >> 8)
    header = bytearray(STJ_HEADER_SIZE)
    header[0:4] = b"STJ1"
    header[4] = 1
    header[5] = 1 if complete else 0
    header[6] = STJ_HEADER_SIZE
    header[8] = len(records) & 0xFF
    header[9] = len(records) >> 8
    jcrc = crc16_ccitt(body)
    header[10] = jcrc & 0xFF
    header[11] = jcrc >> 8
    header[16:76] = b64_encode(pack_wire(ply=len(records)))
    hcrc = crc16_ccitt(header)
    header[14] = hcrc & 0xFF
    header[15] = hcrc >> 8
    return bytes(header) + bytes(body)


def pack_move(frm: int, to: int, promo: int = 0) -> int:
    return (frm & 63) | ((to & 63) << 6) | ((promo & 7) << 12)


def note(text: str) -> list[int]:
    raw = text.encode("ascii") + (b" " if len(text) & 1 else b"")
    return [0x8100 | len(text)] + [
        raw[i] | ((0x80 | raw[i + 1]) << 8) for i in range(0, len(raw), 2)
    ]


def pack_info(notes: int, white: bytes = b"ANA", black: bytes = b"BEA",
              link: int = 1, result: int = 1, reason: int = 2) -> bytes:
    info = bytearray(32)
    info[0:len(white)] = white
    info[10:10 + len(black)] = black
    info[20:24] = bytes((link, result, reason, notes))
    info[24:28] = bytes((0x7E, 0x5D, 0xA0, 0x80))
    return bytes(info)


def pack_stj2(words: list[int], ply: int, notes: int | None = None,
              complete: bool = True, info: bytes | None = None) -> bytes:
    if notes is None:
        notes = sum(1 for w in words if w >> 8 == 0x81)
    v1 = bytearray(pack_stj1(words, complete))
    header = bytearray(STJ2_HEADER_SIZE)
    header[0:STJ_HEADER_SIZE] = v1[0:STJ_HEADER_SIZE]
    header[0:5] = b"STJ2\x02"
    header[6] = STJ2_HEADER_SIZE
    header[14:16] = b"\0\0"
    header[16:76] = b64_encode(pack_wire(ply=ply))
    header[76:108] = info if info is not None else pack_info(notes)
    hcrc = crc16_ccitt(header)
    header[14] = hcrc & 0xFF
    header[15] = hcrc >> 8
    return bytes(header) + bytes(v1[STJ_HEADER_SIZE:])


def words_bytes(words: list[int]) -> bytes:
    return b"".join(bytes((w & 0xFF, w >> 8)) for w in words)


def test_empty_crc():
    assert crc16_ccitt(b"") == CRC_INIT


def test_e2e4_text():
    rec = pack_move(52, 36)
    assert record_text(rec) == "e2e4"
    assert record_text(UNDO_ONE) == "TAKEBACK"
    assert record_text(pack_move(12, 4, 1)) == "e7e8q"


def test_stj1_three_moves_and_takeback():
    records = [
        pack_move(52, 36),
        pack_move(12, 28),
        pack_move(53, 45),
        UNDO_ONE,
    ]
    data = pack_stj1(records)
    assert len(data) == 84
    parsed = parse_bytes(data)
    assert parsed["kind"] == "STJ1"
    assert parsed["n"] == 4
    assert parsed["complete"] is True
    assert parsed["hdr_crc_ok"] and parsed["body_crc_ok"]
    assert parsed["issues"] == []
    assert [record_text(r) for r in parsed["records"]] == [
        "e2e4",
        "e7e5",
        "f2f3",
        "TAKEBACK",
    ]
    report = format_report("demo.STJ", parsed)
    assert "n=4" in report
    assert "completo" in report
    assert "e2e4" in report
    assert "TAKEBACK" in report


def test_tmp_and_legacy_and_bad_crc():
    rec = pack_move(52, 36)
    tmp = bytes((rec & 0xFF, rec >> 8))
    parsed = parse_bytes(tmp)
    assert parsed["kind"] == "TMP"
    assert parsed["records"] == [rec]

    parsed = parse_bytes(tmp * 30, "SHATJRNL.TMP")
    assert parsed["kind"] == "TMP"
    assert parsed["records"] == [rec] * 30

    snap = b64_encode(pack_wire())
    parsed = parse_bytes(snap)
    assert parsed["kind"] == "LEGACY"
    assert parsed["snapshot"]["ply"] == 0
    assert parsed["snapshot"]["cells"] == START

    broken = bytearray(pack_stj1([rec]))
    broken[10] ^= 1
    parsed = parse_bytes(bytes(broken))
    assert "CRC del diario" in parsed["issues"]


def test_cli_roundtrip_file():
    data = pack_stj1([pack_move(52, 36, 0), pack_move(12, 4, 1)])
    with tempfile.NamedTemporaryFile(suffix=".STJ", delete=False) as fh:
        fh.write(data)
        name = fh.name
    parsed = parse_bytes(Path(name).read_bytes())
    Path(name).unlink()
    assert [record_text(r) for r in parsed["records"]] == ["e2e4", "e7e8q"]
    assert "dama" in format_report(name, parsed)


def test_samples_v1_and_v2():
    v1 = parse_bytes((SAMPLES / "PARTIDA1.STJ").read_bytes())
    v2 = parse_bytes((SAMPLES / "PARTIDA2.STJ").read_bytes())
    assert v1["kind"] == "STJ1" and v1["issues"] == [] and v1["info"] is None
    assert v2["kind"] == "STJ2" and v2["issues"] == []
    assert v1["n"] == 9 and v2["n"] == 52 and v2["size"] == 212
    assert v1["summary"]["final_ply"] == v2["summary"]["final_ply"] == 7
    assert v2["snapshot"]["ply"] == 7
    assert v2["summary"]["notes"] == 6
    moves = [record_text(e[2]) for e in v2["events"] if e[0] != "NOTE"]
    assert moves == [record_text(r) for r in v1["records"]]
    info = v2["info"]
    assert (info["white"], info["black"], info["link"]) == ("IGNACIO", "PEPE", "MQTT")
    assert (info["result"], info["reason"], info["notes"]) == ("*", "", 6)
    assert info["start"] == "2026-11-30 16:05"
    assert v2["notes"] == {0: "AMISTOSA CON PEPE", 1: "abro con e4",
                           5: "mejor la espanola"}
    report = format_report("PARTIDA2.STJ", v2)
    assert "IGNACIO - PEPE  MQTT  inicio 2026-11-30 16:05" in report
    assert "52 palabras: 8 jugadas, 1 TAKEBACK, 6 notas; ply final 7" in report
    assert "cuerpo 7, instantánea 7 (cuadra)" in report
    assert "ply 7 (4 jug.)" in report
    assert 'NOTA ply 5  "italiana?"' in report
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        assert main([str(SAMPLES / "PARTIDA1.STJ"), str(SAMPLES / "PARTIDA2.STJ")]) == 0
    assert out.getvalue().count("notas por ply") == 1


def test_stj2_notes_semantics():
    e2e4, e7e5 = pack_move(52, 36), pack_move(12, 28)
    words = (note("z") + [e2e4] + note("abc") + note("abd") + [e7e5]
             + note("gone") + [UNDO_ONE, e7e5] + note("") + note("x"))
    parsed = parse_bytes(pack_stj2(words, 2))
    assert parsed["issues"] == []
    assert parsed["notes"] == {0: "z", 1: "abd", 2: "x"}
    words = [e2e4] + note("kept") + [e7e5] + note("mine") + note("")
    parsed = parse_bytes(pack_stj2(words, 2))
    assert parsed["issues"] == [] and parsed["notes"] == {1: "kept"}
    full = "".join(chr(c) for c in range(0x20, 0x40))
    parsed = parse_bytes(pack_stj2(note(full), 0))
    assert parsed["issues"] == [] and parsed["notes"] == {0: full}
    # 64 notes are the writer's limit; INFO.NOTES is only that counter.
    many = []
    for i in range(64):
        many += [pack_move(i % 64, (i + 9) % 64)] + note("N%02d" % i)
    parsed = parse_bytes(pack_stj2(many, 64))
    assert parsed["issues"] == [] and len(parsed["notes"]) == 64
    parsed = parse_bytes(pack_stj2(many + note(""), 64))
    assert any("NOTES 65 supera 64" in i for i in parsed["issues"])
    parsed = parse_bytes(pack_stj2(note("a"), 0, notes=2))
    assert parsed["issues"] == [], parsed["issues"]
    assert parsed["remarks"] == ["INFO.NOTES=2 y el cuerpo tiene 1 notas"]


def test_stj2_rejections():
    e2e4 = pack_move(52, 36)
    good = pack_stj2([e2e4] + note("hi"), 1)
    assert parse_bytes(good)["issues"] == []
    cases = {
        "nota cortada": [e2e4, 0x8103, 0xE261],
        "texto de nota 0x0934": [0x8102, e2e4],
        "texto de nota 0x8000": [e2e4, 0x8104, 0xE261, UNDO_ONE],
        "texto de nota sin inicio": [e2e4, 0xE261],
        "texto de nota 0xa01f": [0x8102, 0xA01F],
        "texto de nota 0xff41": [0x8102, 0xFF41],
        "control 0x8121": [0x8121],
        "control 0x8200": [0x8200],
        "control 0x8001": [0x8001],
        "TAKEBACK sin jugada": [UNDO_ONE],
    }
    for issue, words in cases.items():
        parsed = parse_bytes(pack_stj2(words, 0, notes=1))
        assert any(issue in i for i in parsed["issues"]), (issue, parsed["issues"])
    # STJ1 keeps UNDO_ONE as its only control.
    parsed = parse_bytes(pack_stj1([e2e4] + note("hi")))
    assert any("control 0x8102" in i for i in parsed["issues"])
    newer = bytearray(good)
    newer[3:5] = b"3\x03"
    parsed = parse_bytes(bytes(newer))
    assert parsed["kind"] == "STJ3"
    assert parsed["issues"] == ["versión 3: fichero más nuevo que STJ2"]
    assert "no se lee" in format_report("X.STJ", parsed)
    mixed = bytearray(good)
    mixed[4] = 1
    assert parse_bytes(bytes(mixed))["issues"] == ["firma STJ2 y versión 1 no cuadran"]
    corrupt = bytearray(good)
    corrupt[100] ^= 1
    assert parse_bytes(bytes(corrupt))["issues"] == ["CRC de cabecera"]
    assert parse_bytes(good + b"\0\0")["issues"] == ["2 B de más"]
    assert any("cuerpo corto" in i for i in parse_bytes(good[:-2])["issues"])
    assert parse_bytes(good[:100])["issues"] == ["cabecera truncada"]
    info = pack_info(1, white=b"ana", link=7)
    parsed = parse_bytes(pack_stj2(note("a"), 0, info=info))
    assert "INFO: nombre de blancas no válido" in parsed["issues"]
    assert "INFO: LINK 7 no definido" in parsed["issues"]
    reserved = bytearray(pack_info(1))
    reserved[28:32] = b"\1\2\3\4"
    assert parse_bytes(pack_stj2(note("a"), 0, info=bytes(reserved)))["issues"] == []


def test_tmp_with_notes_and_partial_history():
    e2e4 = pack_move(52, 36)
    tmp = words_bytes(note("ok") + [e2e4] + note("one"))
    parsed = parse_bytes(tmp, "SHATJRNL.TMP")
    assert parsed["kind"] == "TMP" and parsed["issues"] == []
    assert parsed["records"] == note("ok") + [e2e4] + note("one")
    assert parsed["notes"] == {0: "ok", 1: "one"}
    assert "notas por ply" in format_report("SHATJRNL.TMP", parsed)
    parsed = parse_bytes(words_bytes([e2e4, 0x8102]), "SHATJRNL.TMP")
    assert parsed["issues"] == ["palabra 1: nota cortada"]
    # A partial history may undo past its start and has no absolute plies.
    parsed = parse_bytes(pack_stj2([UNDO_ONE] + note("p"), 3, complete=False))
    assert parsed["issues"] == [] and parsed["notes"] == {}
    assert "historial parcial" in format_report("P.STJ", parsed)

    # T1: partial STJ2 admits a trailing torn note (header or mid-text) as a
    # remark, returning CLI exit 0; complete STJ2, interior corruption, bad CRC
    # and headerless TMP still fail with issues and exit 1.
    e7e5 = pack_move(12, 28)
    for torn_words, expected_word in (
        ([e2e4, e7e5, 0x8102], "palabra 2: nota cortada"),
        ([e2e4, e7e5, 0x8104, 0xE261], "palabra 2: nota cortada"),
    ):
        partial_data = pack_stj2(torn_words, 2, notes=0, complete=False)
        parsed = parse_bytes(partial_data)
        assert parsed["issues"] == [], parsed["issues"]
        assert any(expected_word in r for r in parsed["remarks"]), parsed["remarks"]
        with tempfile.NamedTemporaryFile(suffix=".STJ", delete=False) as fh:
            fh.write(partial_data)
            fname = fh.name
        try:
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                assert main([fname]) == 0, out.getvalue()
            assert expected_word in out.getvalue()
        finally:
            Path(fname).unlink()

        complete_data = pack_stj2(torn_words, 2, notes=0, complete=True)
        parsed_complete = parse_bytes(complete_data)
        assert any(expected_word in i for i in parsed_complete["issues"])

        bad_crc = bytearray(partial_data)
        bad_crc[10] ^= 1
        assert "CRC del diario" in parse_bytes(bytes(bad_crc))["issues"]

    interior_bad = pack_stj2([e2e4, 0x8102, e7e5], 2, notes=0, complete=False)
    assert any("texto de nota" in i for i in parse_bytes(interior_bad)["issues"])


if __name__ == "__main__":
    test_empty_crc()
    test_e2e4_text()
    test_stj1_three_moves_and_takeback()
    test_tmp_and_legacy_and_bad_crc()
    test_cli_roundtrip_file()
    test_samples_v1_and_v2()
    test_stj2_notes_semantics()
    test_stj2_rejections()
    test_tmp_with_notes_and_partial_history()
    print("stj_read tests ok")
