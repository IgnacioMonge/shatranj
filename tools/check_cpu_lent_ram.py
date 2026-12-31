#!/usr/bin/env python3
"""Find program code that reaches the RAM the CPU engine borrows.

GAME: CPU replaces 0x9000..0xB5FF (Classic) or 0x9000..0xAFFF (SpectraNext)
until it ends, so nothing that runs meanwhile may call, jump to or point into
it. check_lowmem_layout.py pins where a list of symbols must be; this one
reads the linked code. It decodes the resident from every label of the map
and reports each call, jump and 16-bit operand outside the borrowed RAM whose
value is inside it, the function tables (DEFW in the sources, addresses in
constant data) and the same operands of every overlay. A caller passes only
when ALLOWED says why it does not run in a CPU game.
"""

from __future__ import annotations

import argparse
import bisect
import re
import sys
from collections import defaultdict
from pathlib import Path

LENT = {"classic": (0x9000, 0xB600), "spectranext": (0x9000, 0xB000)}

ANY = ("*",)
NETWORK = "network game only"
NO_PEER = "the peer's messages: a CPU game only makes ACK/NACK DRAW, ACK RESET, " \
          "ACK RESIGN and DRAW (session_computer_reply)"
NO_TAKEBACK = "a CPU game saves no takeback (app.c, takeback_snapshot_local)"
# Caller: (what it may reach, why it does not while the engine has the RAM).
ALLOWED = {
    "computer_copy_window": (ANY, "the bridge that borrows and returns it"),
    "computer_load_direct": (ANY, "the bridge that borrows and returns it"),
    "_computer_wait_frame": (ANY, "jumps to plain_wait in the THINK image "
                                  "(classic_think_at + 31), which holds that RAM "
                                  "while the engine runs; a label linked there "
                                  "only shares the address"),
    "computer_load_done": (ANY, "calls net_invalidate in the THINK image "
                                "(classic_think_at + 47) to clear bank 5 after loading it"),
    "computer_net_ensure": (ANY, "calls net_check_sig in the THINK image "
                                 "(classic_think_at + 39), loaded by _computer_load"),
    "cne_reload": (ANY, "calls net_load_stream in the THINK image "
                        "(classic_think_at + 50), loaded by _computer_load"),
    "cne_fail": (ANY, "calls net_invalidate in the THINK image "
                      "(classic_think_at + 47), loaded by _computer_load"),
    "ovl_atlas_table": (ANY, "generated data (gen_overlay_atlas.py): file "
                             "boundaries, which sources() cannot see as a table"),
    "ovl_atlas_cx12_offsets": (ANY, "generated data (gen_overlay_atlas.py): CX1.2 "
                                    "borrowable OVL page offsets"),
    "ovl_atlas_cx12_lengths": (ANY, "generated data (gen_overlay_atlas.py): CX1.2 "
                                    "borrowable OVL page lengths"),
    "__Restart_2": (("_main",), "main() waits in computer_play(), which returns the "
                                "RAM first"),
    "cp_leave": (("_clear_disconnected_session_state",), "after _computer_unload"),
    "_send_local_move": (("_send_move_wire", "_session_mqtt_failure_cleanup"),
                         "COMPUTER_ACTIVE() skips the wire"),
    "session_outgoing_route": (("_spectrum_net_mqtt_send_routed",),
                               "bit 2 of setup_restart_requested skips the wire"),
    "_spectrum_net_mqtt_send_routed": (("_spectrum_net_send_text",),
                                       "only session_outgoing_route calls it"),
    "_disconnect_to_setup": (("_disconnect_to_setup_net",
                              "_clear_disconnected_session_state",
                              "_mqtt_abort_stream_mode", "_spectrum_net_close_direct",
                              "_spectrum_net_start_uart"),
                             "COMPUTER_ACTIVE() returns before them"),
    "_disconnect_to_setup_net": (("_clear_disconnected_session_state",
                                  "_mqtt_abort_stream_mode",
                                  "_session_mqtt_failure_cleanup",
                                  "_spectrum_net_close_direct",
                                  "_spectrum_net_start_uart"),
                                 "only _disconnect_to_setup calls it, after COMPUTER_ACTIVE() returns"),
    "_spectrum_net_background_drain": (("_spectrum_net_transport_drain",
                                        "_spectrum_net_transport_drain_raw"),
                                       "bit 2 of setup_restart_requested skips it"),
    "_net_wait_frame": (("_spectrum_net_background_drain_clock",),
                        "the CPU game waits with _computer_wait_frame and ..._plain"),
    "_spectrum_net_runtime_wait_frame": (("_spectrum_net_background_drain_clock",),
                                         "the CPU game waits with "
                                         "_computer_wait_frame and ..._plain"),
    "_spectrum_setup_apply_timezone": (("_clock_sync_run",
                                        "_spectrum_net_clock_retry_cancel",
                                        "_spectrum_net_clock_retry_start",
                                        "_spectrum_net_sync_time"), "Setup only"),
    "_spectrum_update_on_boot": (ANY, "Boot preflight updater runs before Setup and GAME: CPU; borrows and restores 0x9000..0xB5FF like computer_bridge"),
    "_spectrum_update_manual": (ANY, "Setup UPD menu runs only in Setup, never during GAME: CPU; borrows and restores 0x9000..0xB5FF like computer_bridge"),
    "_netchesszx_session_direct_send_hello": (("_spectrum_net_send_text",), NETWORK),
    "_session_begin_link": (("_handle_opponent_disconnected",
                             "_netchesszx_session_direct_send_hello"), NETWORK),
    "_tcp_required": (("_handle_opponent_disconnected",),
                      "after a failed send, and in a CPU game every send succeeds"),
    "_session_mqtt_failure_cleanup": (("_netchesszx_session_mqtt_publish_offline",),
                                      "after a failed send, and in a CPU game every "
                                      "send succeeds"),
    "_session_presence_reset_ping": (("_netchesszx_session_ping_reset",), NETWORK),
    "_netchesszx_session_mqtt_start": (("_spectrum_net_mqtt_connect",), NETWORK),
    "pkey_transfer": (("_restore_cancel_pending_request",),
                      "no board transfer is pending in a CPU game"),
    "_cursor_select_or_move": (("_game_start_local",),
                               "CPU game starts active (game_status_active == 1)"),
    "isub_takeback_busy": (("_game_start_local",),
                           "CPU game starts active (game_status_active == 1)"),
    "session_cfm_cleanup": (("_session_mqtt_failure_cleanup",),
                            "after a failed send, and in a CPU game every send succeeds"),
    "session_cfm_takeback": (("_send_takeback_wire",), NO_TAKEBACK),
    "session_cfm_takeback_accept": (("_apply_takeback_snapshot",
                                     "_session_tcp_move_reply"), NO_PEER),
    "session_cfm_rj_takeback": (("_session_tcp_move_reply",), NO_PEER),
    "_session_control_handle_event": (("_restore_handle_event",), NO_PEER),
    "session_ctl_board_lost": (("_handle_opponent_disconnected",), NO_PEER),
    "session_ctl_cancel_draw": (("_session_cancel_remote_control",), NO_PEER),
    "session_ctl_cancel_takeback": (("_session_cancel_remote_takeback",), NO_PEER),
    "session_ctl_game_start": (("_netchesszx_session_mqtt_can_accept_game_start",),
                               NO_PEER),
    "session_ctl_move_prefix": (("_apply_takeback_snapshot", "_parse_u16"), NO_PEER),
    "session_ctl_tk_reply": (("_apply_takeback_snapshot",), NO_PEER),
    "session_ctl_takeback": (("_parse_u16",), NO_PEER),
    "session_ctl_move_reply": (("_session_tcp_move_reply",), NO_PEER),
    "session_ctl_rejected": (("_notify_control_timeout",),
                             "only for a request cancelled by its timeout"),
    "session_ctl_start_busy": (("_send_busy_move_reply",), NO_PEER),
    "session_ctl_start_valid": (("_session_send_mach",), NO_PEER),
    "sr_pgn_next": (("sr_loop", "sr_owner"), "Setup's offline review, unreachable during GAME: CPU"),
}
# Overlays that a CPU game never loads.
COLD_OVERLAYS = {
    "DIRECT": NETWORK, "LINK": NETWORK, "MQTT_CONNECT": NETWORK, "MQTT_TX": NETWORK,
    "REVIEW_FILES": "Setup's review, before the engine loads",
}

SYMBOL_RE = re.compile(
    r"^(\S+)\s+= \$([0-9A-F]+) ; addr, \w+, \w*, [^,]*, ([^,]*),", re.M)
CONST_RE = re.compile(
    r"^(\S+)\s+= \$([0-9A-F]+) ; const,", re.M)
# SDCC's jump labels and the linker's section marks do not name a function.
INNER_RE = re.compile(r"(?:l_|i_)\w*$|__\w+_(?:head|tail)$")
DEFW_RE = re.compile(r"^[ \t]*(?:\w+:)?[ \t]*DEFW[ \t]+([^;\n]+)", re.I | re.M)
# A label whose first statement is data, not an opcode z80asm lacks.
DATA_LABEL_RE = re.compile(
    r"^(\w+):(?=(?:[ \t]*(?:;[^\n]*)?\n|(?:IF|ELSE|ENDIF)[^\n]*\n|\w+:)*"
    r"[ \t]*(?:DEF[BWMS]|BINARY)\b(?![ \t]+0x(?:ed|dd|fd)\b))", re.I | re.M)
SOURCE_ROOTS = ("asm", "src/spectrum")


def instruction(code: bytes, at: int) -> tuple[int, int | None, str]:
    """Length, 16-bit operand (None without one) and its kind."""
    start = at
    op = code[at]
    prefix = op in (0xDD, 0xFD)
    if prefix:
        at += 1
        op = code[at] if at < len(code) else 0
        if op in (0xDD, 0xFD, 0xED):
            return 1, None, ""

    def word(offset: int) -> int | None:
        pair = code[at + offset:at + offset + 2]
        return int.from_bytes(pair, "little") if len(pair) == 2 else None

    head = at - start
    if op == 0xCB:
        return (4 if prefix else 2), None, ""
    if op == 0xED:
        if at + 1 < len(code) and code[at + 1] & 0xC7 == 0x43:
            return 4, word(2), "data"
        return 2, None, ""
    if op in (0xC3, 0xCD) or op & 0xC7 in (0xC2, 0xC4):
        return head + 3, word(1), "code"
    if op & 0xCF == 0x01 or op in (0x22, 0x2A, 0x32, 0x3A):
        return head + 3, word(1), "data"
    length = head + 1
    if prefix and (op in (0x34, 0x35, 0x36) or (op != 0x76 and (
            op & 0xC7 == 0x46 or op & 0xF8 == 0x70)) or op & 0xC7 == 0x86):
        length += 1
    if op & 0xC7 in (0x06, 0xC6) or op in (
            0x10, 0x18, 0x20, 0x28, 0x30, 0x38, 0xD3, 0xDB):
        length += 1
    return length, None, ""


def parse_map(text: str) -> tuple[dict[int, list[str]], dict[int, str]]:
    names: dict[int, list[str]] = defaultdict(list)
    sections: dict[int, str] = {}
    for name, address, section in SYMBOL_RE.findall(text):
        names[int(address, 16)].append(name)
        sections[int(address, 16)] = section
    return names, sections


def sources(root: Path) -> dict[str, str]:
    return {path.relative_to(root).as_posix(): path.read_text(
                encoding="utf-8", errors="replace").replace("\r\n", "\n")
            for base in SOURCE_ROOTS for path in sorted((root / base).rglob("*"))
            if path.suffix in {".asm", ".inc", ".c", ".h"}}


def references(code: bytes, org: int, names: dict[int, list[str]], data: set[str]):
    """(label, address, value, kind) of every 16-bit operand outside data."""
    edges = sorted({org, *(a for a in names if org <= a < org + len(code))})
    for start, end in zip(edges, edges[1:] + [org + len(code)]):
        if not data.isdisjoint(names.get(start, ())):
            continue
        at = start - org
        while at < end - org:
            length, value, kind = instruction(code, at)
            if value is not None:
                yield start, org + at, value, kind
            at += length


class Resident:
    def __init__(self, text: str, code: bytes, org: int, target: str,
                 files: dict[str, str]) -> None:
        self.files = files
        self.target_name = target
        self.data = {label for body in files.values()
                     for label in DATA_LABEL_RE.findall(body)}
        self.names, self.sections = parse_map(text)
        consts = {name: int(addr, 16) for name, addr in CONST_RE.findall(text)}
        self.computer_unmap = consts.get("computer_unmap")
        self.code, self.org = code, org
        self.first, self.end = LENT[target]
        self.labels = sorted(self.names)

    def lent(self, address: int) -> bool:
        return self.first <= address < self.end

    def is_classic_computer_unmap_call(self, address: int, value: int,
                                       owners: list[str]) -> bool:
        return (
            self.target_name == "classic"
            and self.computer_unmap is not None
            and value == self.computer_unmap
            and "computer_gate" in owners
            and self.code[address - self.org] == 0xCD
        )

    def owners(self, address: int) -> list[str]:
        """The function or routine that holds ADDRESS."""
        at = bisect.bisect_right(self.labels, address) - 1
        while at >= 0:
            outer = [n for n in self.names[self.labels[at]] if not INNER_RE.match(n)]
            if outer:
                return outer
            at -= 1
        return [f"0x{address:04x}"]

    def target(self, address: int) -> list[str]:
        return self.names.get(address) or [f"0x{address:04x}"]

    def scan(self) -> list[tuple[list[str], list[str]]]:
        found = []
        for _, address, value, kind in references(self.code, self.org, self.names,
                                                  self.data):
            if self.lent(address) or not self.lent(value):
                continue
            # A call or jump lands on a label; anything else is a table read
            # as code, and its DEFW are checked from the sources.
            if kind == "code" and value not in self.names:
                continue
            owners = self.owners(address)
            if self.is_classic_computer_unmap_call(address, value, owners):
                continue
            found.append((owners, self.target(value)))
        for start, end in zip(self.labels, self.labels[1:] + [0x10000]):
            if not self.sections[start].startswith(("rodata", "data")) or self.lent(start):
                continue
            block = self.code[max(start - self.org, 0):max(end - self.org, 0)]
            for at in range(len(block) - 1):
                value = int.from_bytes(block[at:at + 2], "little")
                if self.lent(value) and any(
                        n.startswith("_") for n in self.names.get(value, ())):
                    found.append((self.owners(start + at), self.target(value)))
        return found


def tables(resident: Resident):
    """Functions named by the DEFW tables of the sources."""
    address = {name: at for at, names in resident.names.items() for name in names}
    for path, body in resident.files.items():
        for operands in DEFW_RE.findall(body):
            for name in re.findall(r"\b_\w+", operands):
                if resident.lent(address.get(name, 0)):
                    yield [path], [name]


def overlay_references(resident: Resident, text: str, code: bytes, org: int):
    names, _ = parse_map(text)
    for start, _, value, _ in references(code, org, names, resident.data):
        # A constant may fall in the range; a resident address has a name.
        if resident.lent(value) and value in resident.names:
            yield names.get(start, [f"0x{start:04x}"]), resident.target(value)


def allowed(callers: list[str], targets: list[str]) -> bool:
    for caller in callers:
        reach = ALLOWED.get(caller, ((), ""))[0]
        if reach == ANY or any(target in reach for target in targets):
            return True
    return False


def check(resident: Resident, overlays) -> tuple[list[str], int]:
    """OVERLAYS yields (name, map text, code, origin)."""
    errors = []
    found = resident.scan() + list(tables(resident))
    for callers, targets in found:
        if not allowed(callers, targets):
            errors.append(f"{callers[0]} reaches {targets[0]}")
    count = len(found)
    for name, text, code, org in overlays:
        if name in COLD_OVERLAYS:
            continue
        for callers, targets in overlay_references(resident, text, code, org):
            count += 1
            errors.append(f"overlay {name}: {callers[0]} reaches {targets[0]}")
    return sorted(set(errors)), count


def built_overlays(directory: Path, prefix: str):
    for path in sorted(directory.glob(f"*/{prefix}_*.OVL")):
        if path.stem != f"{prefix}_{path.parent.name}":
            continue
        text = path.with_suffix(".map").read_text(encoding="utf-8", errors="replace")
        slot = re.search(r"^_overlay_code_slot\s*= \$([0-9A-F]+)", text, re.M)
        if not slot:
            raise SystemExit(f"[ERR] {path.parent.name}: no _overlay_code_slot in its map")
        yield path.parent.name, text, path.read_bytes(), int(slot[1], 16)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--map", type=Path, required=True)
    parser.add_argument("--code-bin", type=Path, required=True)
    parser.add_argument("--org", type=lambda v: int(v, 0), required=True)
    parser.add_argument("--target", choices=sorted(LENT), required=True)
    parser.add_argument("--overlay-dir", type=Path, required=True)
    parser.add_argument("--root", type=Path, default=Path("."))
    args = parser.parse_args()

    text = args.map.read_text(encoding="utf-8", errors="replace")
    resident = Resident(text, args.code_bin.read_bytes(), args.org, args.target,
                        sources(args.root))
    overlays = list(built_overlays(args.overlay_dir, args.map.stem))
    if not overlays:
        raise SystemExit(f"[ERR] no overlays in {args.overlay_dir}")
    errors, count = check(resident, overlays)
    for error in errors:
        print(f"[ERR] GAME: CPU borrows that RAM: {error}", file=sys.stderr)
    if errors:
        return 1
    print(f"[OK] GAME: CPU borrowed RAM 0x{resident.first:04x}..0x{resident.end - 1:04x}: "
          f"{count} references, all from code a CPU game does not run")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
