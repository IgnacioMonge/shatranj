#!/usr/bin/env python3
"""Guard the Spectrum/Next transport buffer-ownership contract.

Every guarded function is checked in each of its definitions: the C
reference and, where net.c carries one, the __naked ASM body selected by
NETCHESSZX_SDCC_IY. C comments and the ';' comments inside #asm blocks are
blanked before any token search, so a comment cannot satisfy a check.
"""

from __future__ import annotations

import argparse
import re
from pathlib import Path

C_COMMENT_OR_LITERAL_RE = re.compile(
    r'/\*.*?\*/|//[^\n]*|"(?:\\.|[^"\\\n])*"|\'(?:\\.|[^\'\\\n])*\'', re.S
)
ASM_BLOCK_RE = re.compile(r"^[ \t]*#asm\b.*?^[ \t]*#endasm\b", re.S | re.M)
STREAM_MAX_CONTRACT_RE = re.compile(r"\bMQTT_STREAM_MAX\s*==\s*223u?\b")
STREAM_APPEND = "MQTT_STREAM[mqtt_stream_len++] = spectrum_uart_read()"
STREAM_FULL = "mqtt_stream_len >= MQTT_STREAM_MAX"


def fail(msg: str) -> None:
    raise SystemExit(f"[ERR] transport contract: {msg}")


def _spaces(text: str) -> str:
    return re.sub(r"[^\n]", " ", text)


def blank_comments(source: str) -> str:
    """Blank comments, keeping offsets, newlines and string literals."""

    def asm_block(match: re.Match) -> str:
        lines = []
        for line in match[0].split("\n"):
            code, sep, comment = line.partition(";")
            lines.append(code + _spaces(sep + comment))
        return "\n".join(lines)

    def c_token(match: re.Match) -> str:
        token = match[0]
        return token if token[0] in "\"'" else _spaces(token)

    source = ASM_BLOCK_RE.sub(asm_block, source)
    return C_COMMENT_OR_LITERAL_RE.sub(c_token, source)


def fn_bodies(source: str, name: str) -> list[tuple[bool, str]]:
    """Every definition of name(): (is_asm, body), in source order."""
    bodies = [
        ("#asm" in match.group("body"), match.group("body"))
        for match in re.finditer(
            rf"\b{name}\s*\([^)]*\)(?:\s+[_A-Za-z]\w*)*\s*\{{(?P<body>.*?)\n\}}",
            source,
            re.S,
        )
    ]
    if not bodies:
        fail(f"missing {name}()")
    return bodies


def c_body(source: str, name: str) -> str:
    """The single C definition of name()."""
    bodies = [body for is_asm, body in fn_bodies(source, name) if not is_asm]
    if len(bodies) != 1:
        fail(f"{name}() must have exactly one C definition")
    return bodies[0]


def check_drain_c(body: str) -> None:
    append = body.find(STREAM_APPEND)
    if append < 0:
        fail("MQTT stream append must read UART into MQTT_STREAM[mqtt_stream_len++]")
    # The capacity check must sit in the same preprocessor branch, before the
    # stream append; the discard path may read earlier.
    branch = max(body.rfind("\n#", 0, append), 0)
    if body.find(STREAM_FULL, branch, append) < 0:
        fail("MQTT stream capacity must be checked before consuming UART")


def check_drain_asm(body: str) -> None:
    lines = [line.strip().lower() for line in body.splitlines()]
    try:
        start = next(
            i for i, l in enumerate(lines) if re.fullmatch(r"ld\s+a,\s*\(_mqtt_stream_len\)", l)
        )
        read = next(
            i for i, l in enumerate(lines)
            if i > start and re.fullmatch(r"call\s+_(?:spectrum_uart_read|spxn_recv)", l)
        )
    except StopIteration:
        fail("MQTT ASM pump must load _mqtt_stream_len and then read UART or socket")
    between = lines[start:read]
    if not any(re.fullmatch(r"cp\s+223", l) for l in between) or not any(
        re.match(r"j[rp]\s+nc\s*,", l) for l in between
    ):
        fail("MQTT ASM pump must compare against MQTT_STREAM_MAX before reading")


def check_scratch(source: str, where: str) -> None:
    body = c_body(source, "spectrum_net_payload_scratch")
    if "direct_rx_payload2" in body:
        fail(f"{where}: payload_scratch() aliases the MQTT queued-publish buffer")
    mqtt, inactive, direct = body.partition("direct_rx_payload")
    if "netchesszx_transport_is_mqtt()" not in mqtt:
        fail(f"{where}: payload_scratch() must select storage by active transport")
    if not inactive:
        fail(f"{where}: MQTT payload scratch must use inactive DIRECT storage")
    if "SPECTRUM_MQTT_PACKET_SCRATCH" not in direct:
        fail(f"{where}: DIRECT payload scratch must use inactive MQTT storage")


def check_tree(root: Path) -> None:
    app_c = blank_comments((root / "src/spectrum/app/app.c").read_text(encoding="utf-8"))
    net_c = blank_comments((root / "src/spectrum/transport/net.c").read_text(encoding="utf-8"))
    link_h = (root / "src/spectrum/transport/link.h").read_text(encoding="utf-8")

    if "Transport contract shared by Spectrum and Next" not in link_h:
        fail("missing link.h ownership contract")
    # net.c serves the host tests; platform.c is the one linked on the Z80.
    for relative in ("src/spectrum/transport/net.c", "src/spectrum/platform/platform.c"):
        source = blank_comments((root / relative).read_text(encoding="utf-8"))
        check_scratch(source, relative)

    for is_asm, body in fn_bodies(net_c, "mqtt_drain_uart_budget"):
        if is_asm:
            if not STREAM_MAX_CONTRACT_RE.search(net_c):
                fail("MQTT ASM pump needs the MQTT_STREAM_MAX == 223 static contract")
            check_drain_asm(body)
        else:
            check_drain_c(body)
    c_body(net_c, "mqtt_drain_uart_budget")

    stream_source = blank_comments(
        (root / "src/spectrum/transport/mqtt_stream_mode.inc").read_text(encoding="utf-8")
    )
    stream_body = c_body(stream_source, "mqtt_enter_stream_mode")
    if "!spectrum_uart_send_string(\"AT+CIPSEND\")" not in stream_body:
        fail("MQTT stream entry must propagate AT+CIPSEND TX failure")
    if "!spectrum_uart_send_crlf()" not in stream_body:
        fail("MQTT stream entry must propagate CRLF TX failure")

    chat_body = c_body(app_c, "send_local_chat")
    if "NETCHESSZX_NEXT" in chat_body:
        fail("send_local_chat() must stay client-agnostic")
    if "spectrum_link_payload_scratch()" not in chat_body:
        fail("send_local_chat() must use link scratch storage")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", default=".")
    args = parser.parse_args()
    check_tree(Path(args.root))
    print("[OK] transport contract: active-backend buffers stay isolated")


if __name__ == "__main__":
    main()
