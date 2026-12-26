#!/usr/bin/env python3
"""Read Shatranj saves: STJ1, STJ2, 60-byte legacy snapshots and SHATJRNL.TMP.

STJ2 (docs/save-format-stj2.md) adds a 32-byte INFO block after the STJ1
header and private notes inside the body. A headerless TMP is a body, so it
may hold note words too.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

STJ_MAGIC = b"STJ1"
STJ2_MAGIC = b"STJ2"
STJ_HEADER_SIZE = 76
STJ2_HEADER_SIZE = 108
STJ_VERSION = 1
STJ2_VERSION = 2
STJ_FLAG_COMPLETE = 0x01
MAX_WORDS = 32767
CRC_INIT = 0xFFFF
WIRE_SIZE = 45
B64_SIZE = 60
UNDO_ONE = 0x8000
NOTE_START_HI = 0x81
NOTE_MAX = 32
NOTES_PER_GAME = 64
INFO_OFFSET = 76
INFO_SIZE = 32
PROMO = ("", "q", "r", "b", "n")
PROMO_ES = ("", "dama", "torre", "alfil", "caballo")
PIECE_TABLE = ".PNBRQK?pnbrqk"
B64_ALPHABET = (
    "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_"
)
NAME_CHARS = b"ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-_"
LINKS = {0: "?", 1: "DIRECT", 2: "MQTT", 3: "MATCH"}
RESULTS = {0: "*", 1: "1-0", 2: "0-1", 3: "1/2-1/2"}
REASONS = {0: "", 1: "jaque mate", 2: "abandono", 3: "ahogado",
           4: "tablas acordadas"}


def crc16_ccitt(data: bytes, crc: int = CRC_INIT) -> int:
    for byte in data:
        crc ^= byte << 8
        for _ in range(8):
            if crc & 0x8000:
                crc = ((crc << 1) ^ 0x1021) & 0xFFFF
            else:
                crc = (crc << 1) & 0xFFFF
    return crc


def crc8(data: bytes) -> int:
    crc = 0
    for byte in data:
        crc ^= byte
        for _ in range(8):
            if crc & 0x80:
                crc = ((crc << 1) ^ 0x07) & 0xFF
            else:
                crc = (crc << 1) & 0xFF
    return crc


def square_name(index: int) -> str:
    return "abcdefgh"[index & 7] + "87654321"[index >> 3]


def record_text(rec: int) -> str:
    if rec & 0x8000:
        if rec == UNDO_ONE:
            return "TAKEBACK"
        return f"CONTROL 0x{rec:04x}"
    frm = rec & 63
    to = (rec >> 6) & 63
    promo = (rec >> 12) & 7
    move = square_name(frm) + square_name(to)
    if 1 <= promo <= 4:
        return move + PROMO[promo]
    if promo:
        return f"{move}?promo={promo}"
    return move


def note_text_ok(word: int) -> bool:
    """Text word: 0xa0xx..0xfexx, both characters 0x20..0x7e."""
    first, second = word & 0xFF, (word >> 8) ^ 0x80
    return bool(word & 0x8000) and 0x20 <= first <= 0x7E and 0x20 <= second <= 0x7E


def decode_body(body: bytes, version: int = STJ2_VERSION,
                complete: bool = False) -> tuple[list[int], list[tuple], str | None]:
    """Strict body decode: words read, events and the first error.

    Events are ("MOVE", ply, word, index), ("UNDO", ply before, word, index)
    and ("NOTE", ply, text, index of the start word). Below version 2 the only
    control is UNDO_ONE. With a complete history an UNDO may not go below ply 0;
    a partial one may start after the game began.
    """
    if len(body) & 1:
        return [], [], "longitud impar"
    words = [body[i] | (body[i + 1] << 8) for i in range(0, len(body), 2)]
    out: list[int] = []
    events: list[tuple] = []
    ply = 0
    i = 0
    while i < len(words):
        rec = words[i]
        if not rec & 0x8000:
            promo = (rec >> 12) & 7
            if promo > 4:
                return out, events, f"palabra {i}: promoción {promo}"
            ply += 1
            events.append(("MOVE", ply, rec, i))
            out.append(rec)
            i += 1
        elif rec == UNDO_ONE:
            if complete and ply == 0:
                return out, events, f"palabra {i}: TAKEBACK sin jugada"
            events.append(("UNDO", ply, rec, i))
            ply -= 1
            out.append(rec)
            i += 1
        elif version >= STJ2_VERSION and rec >> 8 == NOTE_START_HI and \
                (rec & 0xFF) <= NOTE_MAX:
            length = rec & 0xFF
            count = (length + 1) // 2
            text = bytearray()
            for k in range(count):
                if i + 1 + k >= len(words):
                    return out, events, f"palabra {i}: nota cortada"
                word = words[i + 1 + k]
                if not note_text_ok(word):
                    return out, events, f"palabra {i + 1 + k}: texto de nota 0x{word:04x}"
                text += bytes((word & 0xFF, (word >> 8) ^ 0x80))
            events.append(("NOTE", ply, text[:length].decode("ascii"), i))
            out.extend(words[i:i + 1 + count])
            i += 1 + count
        elif version >= STJ2_VERSION and note_text_ok(rec):
            return out, events, f"palabra {i}: texto de nota sin inicio 0x{rec:04x}"
        else:
            return out, events, f"palabra {i}: control 0x{rec:04x}"
    return out, events, None


def decode_records(body: bytes, version: int = STJ_VERSION) -> tuple[list[int], str | None]:
    """Words of a body and the first error (STJ1 records by default)."""
    words, _, err = decode_body(body, version)
    return words, err


def notes_by_ply(events: list[tuple]) -> dict[int, str]:
    """The note each ply keeps: the last one, unless empty or undone."""
    notes: dict[int, str] = {}
    for kind, ply, value, _ in events:
        if kind == "NOTE":
            if value:
                notes[ply] = value
            else:
                notes.pop(ply, None)
        elif kind == "UNDO":
            notes.pop(ply, None)
    return notes


def body_summary(events: list[tuple]) -> dict:
    moves = sum(1 for e in events if e[0] == "MOVE")
    undos = sum(1 for e in events if e[0] == "UNDO")
    notes = sum(1 for e in events if e[0] == "NOTE")
    ply = 0
    for kind, at, _, _ in events:
        if kind == "MOVE":
            ply = at
        elif kind == "UNDO":
            ply = at - 1
    return {"moves": moves, "undos": undos, "notes": notes, "final_ply": ply}


def b64_encode(wire: bytes) -> bytes:
    if len(wire) != WIRE_SIZE:
        raise ValueError("wire")
    out = bytearray()
    for i in range(0, WIRE_SIZE, 3):
        block = (wire[i] << 16) | (wire[i + 1] << 8) | wire[i + 2]
        for shift in (18, 12, 6, 0):
            out.append(ord(B64_ALPHABET[(block >> shift) & 63]))
    return bytes(out)


def b64_decode(text: bytes) -> bytes | None:
    if len(text) != B64_SIZE:
        return None
    try:
        chars = text.decode("ascii")
    except UnicodeDecodeError:
        return None
    out = bytearray()
    for i in range(0, B64_SIZE, 4):
        try:
            a, b, c, d = (B64_ALPHABET.index(ch) for ch in chars[i : i + 4])
        except ValueError:
            return None
        out.append(((a << 2) | (b >> 4)) & 0xFF)
        out.append(((b << 4) | (c >> 2)) & 0xFF)
        out.append(((c << 6) | d) & 0xFF)
    return bytes(out)


def unpack_wire(wire: bytes) -> dict | str:
    if len(wire) != WIRE_SIZE:
        return "wire distinto de 45 B"
    if wire[43] != 1 or crc8(wire[:44]) != wire[44]:
        return "CRC o versión del snapshot"
    cells = []
    for packed in wire[:32]:
        hi, lo = packed >> 4, packed & 0x0F
        if hi >= len(PIECE_TABLE) or lo >= len(PIECE_TABLE) or hi == 7 or lo == 7:
            return "pieza reservada"
        cells.append(PIECE_TABLE[hi])
        cells.append(PIECE_TABLE[lo])
    meta = wire[32]
    if meta & 0x80:
        return "bit reservado en meta"
    castle = (meta >> 2) & 0x0F
    flags = wire[36]
    rights = ""
    rights += "K" if castle & 1 else ""
    rights += "Q" if castle & 2 else ""
    rights += "k" if castle & 4 else ""
    rights += "q" if castle & 8 else ""
    state_bits = []
    if flags & 1:
        state_bits.append("activa")
    if flags & 2:
        state_bits.append("terminada")
    if flags & 4:
        state_bits.append("jaque")
    ep = wire[33]
    return {
        "cells": "".join(cells),
        "side": "negras" if meta & 1 else "blancas",
        "host": "negras" if (meta >> 1) & 1 else "blancas",
        "castle": rights or "-",
        "flipped": bool(meta & 0x40),
        "ep": "-" if ep == 0xFF else square_name(ep),
        "ply": wire[34] | (wire[35] << 8),
        "flags": flags,
        "state": ", ".join(state_bits) if state_bits else "inactiva",
        "game_clock": f"{wire[37]:02d}:{wire[38]:02d}:{wire[39]:02d}",
        "move_clock": f"{wire[40]:02d}:{wire[41]:02d}:{wire[42]:02d}",
    }


def unpack_info(info: bytes) -> tuple[dict, list[str]]:
    """INFO fields for display and the values the spec does not define."""
    issues = []

    def name(raw: bytes, label: str) -> str:
        text = raw.split(b"\0", 1)[0]
        if any(c not in NAME_CHARS for c in text) or any(raw[len(text):]):
            issues.append(f"INFO: nombre de {label} no válido")
        return "".join(chr(c) if c in NAME_CHARS else "?" for c in text)

    date = info[24] | (info[25] << 8)
    time = info[26] | (info[27] << 8)
    when = None
    if date:
        when = (f"{(date >> 9) + 1980:04d}-{(date >> 5) & 15:02d}-"
                f"{date & 31:02d} {time >> 11:02d}:{(time >> 5) & 63:02d}")
    for value, table, label in ((info[20], LINKS, "LINK"),
                                (info[21], RESULTS, "RESULT"),
                                (info[22], REASONS, "REASON")):
        if value not in table:
            issues.append(f"INFO: {label} {value} no definido")
    if info[23] > NOTES_PER_GAME:
        issues.append(f"INFO: NOTES {info[23]} supera {NOTES_PER_GAME}")
    return {
        "white": name(info[0:10], "blancas"),
        "black": name(info[10:20], "negras"),
        "link": LINKS.get(info[20], f"#{info[20]}"),
        "result": RESULTS.get(info[21], f"#{info[21]}"),
        "reason": REASONS.get(info[22], f"#{info[22]}"),
        "notes": info[23],
        "date": date,
        "time": time,
        "start": when,
    }, issues


def format_board(cells: str) -> list[str]:
    lines = ["    a b c d e f g h"]
    for rank in range(8):
        row = cells[rank * 8 : rank * 8 + 8]
        lines.append(f"  {8 - rank} " + " ".join(row))
    return lines


def parse_stj(data: bytes, version: int) -> dict:
    """STJ1 or STJ2 whose magic and version this reader knows."""
    hsize = STJ_HEADER_SIZE if version == STJ_VERSION else STJ2_HEADER_SIZE
    header = bytearray(data[:hsize])
    stored_hdr_crc = header[14] | (header[15] << 8)
    header[14] = 0
    header[15] = 0
    hdr_crc = crc16_ccitt(header)
    flags = data[5]
    n = data[8] | (data[9] << 8)
    body_crc = data[10] | (data[11] << 8)
    reserved = data[12] | (data[13] << 8)
    complete = bool(flags & STJ_FLAG_COMPLETE)
    need = hsize + n * 2
    body = data[hsize:need]
    extra = data[need:]
    records, events, rec_err = decode_body(body, version, complete)
    got_crc = crc16_ccitt(body) if len(body) == n * 2 else None
    snap = unpack_wire(b64_decode(data[16:76]) or b"")
    issues = []
    if (data[6] | (data[7] << 8)) != hsize:
        issues.append("tamaño de cabecera")
    if flags & ~STJ_FLAG_COMPLETE:
        issues.append(f"flags 0x{flags:02x}")
    if reserved:
        issues.append("reservado")
    if hdr_crc != stored_hdr_crc:
        issues.append("CRC de cabecera")
    if n > MAX_WORDS:
        issues.append(f"más de {MAX_WORDS} palabras")
    if len(data) < need:
        issues.append(f"cuerpo corto ({len(body)} B, n={n})")
    elif extra:
        issues.append(f"{len(extra)} B de más")
    trailing_torn_note = (
        version >= STJ2_VERSION
        and not complete
        and rec_err is not None
        and rec_err.endswith(": nota cortada")
    )
    if rec_err and not trailing_torn_note:
        issues.append(rec_err)
    if got_crc is not None and got_crc != body_crc:
        issues.append("CRC del diario")
    info = None
    remarks = []
    if trailing_torn_note:
        remarks.append(f"{rec_err} (admitida al final de historial parcial)")
    summary = body_summary(events)
    if version >= STJ2_VERSION:
        info, info_issues = unpack_info(data[INFO_OFFSET:INFO_OFFSET + INFO_SIZE])
        issues.extend(info_issues)
        # INFO.NOTES is the writer's cap counter: a cold resume restarts it
        # while the body keeps its notes. A difference is normal, not damage.
        if rec_err is None and summary["notes"] != info["notes"]:
            remarks.append(f"INFO.NOTES={info['notes']} y el cuerpo tiene "
                           f"{summary['notes']} notas")
    return {
        "kind": "STJ1" if version == STJ_VERSION else "STJ2",
        "version": version,
        "n": n,
        "complete": complete,
        "hdr_crc_ok": hdr_crc == stored_hdr_crc,
        "body_crc_ok": got_crc == body_crc,
        "records": records,
        "events": events,
        "summary": summary,
        "notes": notes_by_ply(events) if complete else {},
        "info": info,
        "snapshot": snap,
        "issues": issues,
        "remarks": remarks,
        "size": len(data),
    }


def parse_stj1(data: bytes) -> dict:
    return parse_stj(data, STJ_VERSION)


def stj_rejected(data: bytes, kind: str, issue: str) -> dict:
    return {
        "kind": kind,
        "version": data[4] if len(data) > 4 else None,
        "issues": [issue],
        "size": len(data),
        "records": [],
        "events": [],
        "notes": {},
        "info": None,
        "n": 0,
        "complete": False,
        "hdr_crc_ok": False,
        "body_crc_ok": False,
        "snapshot": issue,
    }


def parse_bytes(data: bytes, name: str = "") -> dict:
    # "ST" can never start a body: as a word it is a move with promotion 5.
    if len(data) >= 4 and data[:3] == b"STJ":
        kind = "STJ" + (chr(data[3]) if 0x20 < data[3] < 0x7F else "?")
        if len(data) < 8:
            return stj_rejected(data, kind, "cabecera truncada")
        version = data[4]
        if version > STJ2_VERSION:
            return stj_rejected(data, f"STJ{version}",
                                f"versión {version}: fichero más nuevo que STJ2")
        if (data[:4], version) == (STJ_MAGIC, STJ_VERSION):
            hsize = STJ_HEADER_SIZE
        elif (data[:4], version) == (STJ2_MAGIC, STJ2_VERSION):
            hsize = STJ2_HEADER_SIZE
        else:
            return stj_rejected(data, kind,
                                f"firma {kind} y versión {version} no cuadran")
        if len(data) < hsize:
            return stj_rejected(data, kind, "cabecera truncada")
        return parse_stj(data, version)
    if len(data) == B64_SIZE and not name.upper().endswith(".TMP"):
        snap = unpack_wire(b64_decode(data) or b"")
        return {
            "kind": "LEGACY",
            "n": 0,
            "complete": False,
            "hdr_crc_ok": True,
            "body_crc_ok": True,
            "records": [],
            "events": [],
            "notes": {},
            "info": None,
            "snapshot": snap,
            "issues": [] if isinstance(snap, dict) else [str(snap)],
            "size": len(data),
        }
    # A TMP is the body of the live game from its first word: STJ2 rules.
    records, events, rec_err = decode_body(data, STJ2_VERSION)
    return {
        "kind": "TMP",
        "n": len(records),
        "complete": rec_err is None and not (len(data) & 1),
        "hdr_crc_ok": True,
        "body_crc_ok": True,
        "records": records,
        "events": events,
        "summary": body_summary(events),
        "notes": notes_by_ply(events),
        "info": None,
        "snapshot": None,
        "issues": [rec_err] if rec_err else [],
        "size": len(data),
    }


def format_info(info: dict) -> str:
    result = f"{info['result']} {info['reason']}".rstrip()
    return (f"{info['white'] or '?'} - {info['black'] or '?'}  {info['link']}  "
            f"inicio {info['start'] or 'sin fecha'}  {result}  "
            f"notas={info['notes']}")


def format_report(path: str, parsed: dict) -> str:
    kind = parsed["kind"]
    lines = [f"{kind}  {path}  {parsed['size']} B"]
    known = kind in ("STJ1", "STJ2") and "summary" in parsed
    if known:
        hist = "completo" if parsed["complete"] else "parcial"
        lines.append(
            f"  historial    {hist}   n={parsed['n']}   "
            f"CRC cabecera {'ok' if parsed['hdr_crc_ok'] else 'MAL'}   "
            f"CRC diario {'ok' if parsed['body_crc_ok'] else 'MAL'}"
        )
        if parsed["info"] is not None:
            lines.append(f"  INFO         {format_info(parsed['info'])}")
        elif kind == "STJ1":
            lines.append("  INFO         no hay (STJ1)")
    elif kind == "LEGACY":
        lines.append("  snapshot de 60 B, sin diario (carga parcial en Classic)")
    elif kind == "TMP":
        lines.append("  temporal sin cabecera (palabras de 2 B)")
    else:
        lines.append("  no se lee")
    for issue in parsed.get("issues") or []:
        lines.append(f"  AVISO        {issue}")
    for remark in parsed.get("remarks") or []:
        lines.append(f"  nota         {remark}")
    snap = parsed.get("snapshot")
    if isinstance(snap, dict):
        moves = (snap["ply"] + 1) // 2
        lines.append(
            f"  instantánea  ply {snap['ply']} ({moves} jug.)  "
            f"turno {snap['side']}  host {snap['host']}"
        )
        lines.append(
            f"  estado       {snap['state']}  enroque {snap['castle']}  "
            f"al paso {snap['ep']}  "
            f"vista {'volteada' if snap['flipped'] else 'normal'}"
        )
        lines.append(
            f"  relojes      partida {snap['game_clock']}  "
            f"turno {snap['move_clock']}"
        )
        lines.append("  tablero")
        lines.extend(format_board(snap["cells"]))
    elif isinstance(snap, str) and known:
        lines.append(f"  instantánea  no se pudo leer ({snap})")
    records = parsed.get("records") or []
    if not known and kind != "TMP":
        return "\n".join(lines)
    summary = parsed.get("summary") or body_summary(parsed.get("events") or [])
    if summary["notes"] or kind != "STJ1":
        lines.append(
            f"  diario       {len(records)} palabras: {summary['moves']} jugadas, "
            f"{summary['undos']} TAKEBACK, {summary['notes']} notas; "
            f"ply final {summary['final_ply']}"
        )
    elif records or kind != "LEGACY":
        lines.append(f"  diario       {len(records)} registros")
    # Words count moves, takebacks and notes: the ply is not the word count.
    if known and parsed["complete"] and isinstance(snap, dict):
        agree = "cuadra" if summary["final_ply"] == snap["ply"] else "NO cuadra"
        lines.append(f"  ply          cuerpo {summary['final_ply']}, instantánea "
                     f"{snap['ply']} ({agree}); {parsed['n']} palabras")
    for event_kind, ply, value, index in parsed.get("events") or []:
        if event_kind == "NOTE":
            label = f"NOTA ply {ply}"
            lines.append(f"    {index:3d}  {label:10s}  \"{value}\"")
            continue
        label = record_text(value)
        extra = ""
        if event_kind == "MOVE":
            promo = (value >> 12) & 7
            if 1 <= promo <= 4:
                extra = f"  ({PROMO_ES[promo]})"
        lines.append(f"    {index:3d}  {label:10s}  {value:04x}{extra}")
    notes = parsed.get("notes") or {}
    if notes:
        lines.append("  notas por ply")
        for ply, text in sorted(notes.items()):
            lines.append(f"    ply {ply:3d}  \"{text}\"")
    elif summary["notes"] and not parsed["complete"]:
        lines.append("  notas por ply: historial parcial, sin plies absolutos")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Muestra cabecera, INFO, tablero, jugadas y notas de un "
        ".STJ (STJ1 o STJ2) o SHATJRNL.TMP."
    )
    parser.add_argument("files", nargs="+", help="ficheros .STJ o .TMP")
    args = parser.parse_args(argv)
    rc = 0
    for i, name in enumerate(args.files):
        path = Path(name)
        if i:
            print()
        if not path.is_file():
            print(f"no existe  {path}", file=sys.stderr)
            rc = 1
            continue
        parsed = parse_bytes(path.read_bytes(), path.name)
        print(format_report(str(path), parsed))
        if parsed.get("issues"):
            rc = 1
    return rc


if __name__ == "__main__":
    sys.exit(main())
