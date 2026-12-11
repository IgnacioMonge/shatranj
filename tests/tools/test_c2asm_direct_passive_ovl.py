#!/usr/bin/env python3
"""Run both passive AT grammars and staged bursts through the Z80 receiver."""
from test_c2asm_direct_feed_ovl import CLASSIC_OPS, CLASSIC_STATE, Script, run_layout as run_rx_layout
from test_spectrum_asm_vectors import ROOT


def run_layout(label, defines, spill, script, ops, publics):
    kernels = (ROOT / "asm/spectrum/shrink_kernels.asm").read_text(encoding="ascii")
    # The parser must exercise the real resident routine and its argument ABI.
    helpers = kernels[
        kernels.index("netchesszx_load_stack_args2:"):
        kernels.index("; DIRECT assembles the role-owner parser")
    ] + kernels[
        kernels.index("_netchess_mqtt_session_parse_u16_token:"):
        kernels.index("_netchesszx_asm_line_has:")
    ]
    return run_rx_layout(label, defines, spill, script, ops + helpers, publics)


def script() -> Script:
    s = Script(CLASSIC_STATE, (("slot0", 48), ("slot1", 48), ("spill", 51), ("line", 48)))
    for separator, end in ((",", ":"), (":", ",")):
        for head in range(3):
            s.reset()
            s.fill("SPILL+49", 2, 0)
            s.poke("_direct_rx_head", head)
            s.poke("_direct_ipd_accept", 4)
            s.feed(f"+CIPRECVDATA{separator}32{end}" + "A\nB\nC\nD\n" * 4)
            s.snap("captured")
            # Finish the AT transaction as direct_receive_ovl does after OK.
            s.poke("_direct_ipd_accept", 1)
            s.fill("SPILL+49", 2, 0)
            for _ in range(16):
                s.deq("burst")
            s.snap("drained")
        for length in (0, 1, 9, 10, 99, 100, 159, 160, 161, 255, 256, 65536):
            s.reset()
            s.fill("SPILL+49", 2, 0)
            s.poke("_direct_ipd_accept", 4)
            s.line(f"+CIPRECVDATA{separator}{length}{end}", f"len{length}")
            s.snap(f"state{length}")
        s.reset()
        s.fill("SPILL+49", 2, 0)
        s.poke("_direct_ipd_accept", 4)
        s.feed(f"+CIPRECVDATA{separator}{end}\0{end}")
        s.snap("uart_nul")
    for idx, (active, notice) in enumerate((
        (0xFF, "+IPD,12\r\n"),
        (2, "+IPD,2,12\r\n"),
        (2, "+IPD,3,12\r\n"),
        (2, "+IPD,5,12\r\n"),
    )):
        s.reset()
        s.fill("SPILL+49", 2, 0)
        s.poke("_active_link", active)
        s.feed(notice)
        s.snap(f"notice{idx}")
    s.reset()
    s.fill("SPILL+49", 2, 0)
    s.poke("_direct_ipd_accept", 4)
    s.feed("+CIPRECVDATA," + "0" * 34 + ":")
    s.snap("limit")
    return s


def header_cases():
    for separator, end in ((",", ":"), (":", ",")):
        for number in ("0", "160", "161", "256", "65535", "65536", "000160",
                       "0" * 30 + "160", "0" * 32 + "1", "999999999999999"):
            value = int(number)
            yield f"+CIPRECVDATA{separator}{number}{end}", value if value <= 160 else None
        for suffix in (end, "-1" + end, "+1" + end, " 1" + end,
                       "1;", "1" + separator, "1" + end + "x", "1" + end + end):
            yield f"+CIPRECVDATA{separator}{suffix}", None
        # UART NUL bytes can leave line_pos beyond the visible C string.
        yield f"+CIPRECVDATA{separator}{end}\0{end}", 0
        yield f"+CIPRECVDATA{separator}1{end}\0junk", 1
    yield "+CIPRECVDATA!1:", None
    yield "+CIPRECVFAIL,1:", None


def header_script():
    s = Script(CLASSIC_STATE, (("slot0", 48), ("slot1", 48), ("spill", 211), ("line", 48)))
    for text, _ in header_cases():
        s.reset()
        for index, name in enumerate(CLASSIC_STATE):
            if name != "_line_pos":
                s.poke("_direct_ipd_remaining+1" if name == "_direct_ipd_remaining_hi" else name,
                       0x20 + index)
        s.poke("_direct_ipd_accept", 0x77)
        s.fill("SPILL", 211, 0xA5)
        s.fill("_direct_rx_payload", 48, 0xA6)
        s.fill("_direct_rx_payload2", 48, 0xA7)
        s.fill("_line_buf", 48, 0xA8)
        s.line(text, "header_rc")
        s.snap("header_state")
    return s


def check_headers(r):
    for (text, value), rc, state in zip(header_cases(), r["header_rc"], r["header_state"]):
        assert rc == int(value is not None), (text, rc)
        expected = {name: 0x20 + index for index, name in enumerate(CLASSIC_STATE)}
        expected["_line_pos"] = len(text)
        expected["_direct_ipd_accept"] = 0x77
        recognized = 15 <= len(text) < 48 and text.startswith("+CIPRECVDATA")
        cursor, pending = (2, 1) if recognized else (0xA5, 0xA5)
        line = text.encode("latin-1") + b"\0" + b"\xa8" * (47 - len(text))
        if value is not None:
            expected["_line_pos"] = 0
            expected["_direct_ipd_remaining"] = value
            expected["_direct_ipd_remaining_hi"] = 0
            expected["_direct_ipd_accept"] = (0x77 & ~4) | (8 if value else 0)
            cursor = 0
            line = b"\0" * 6 + line[6:]
        assert {name: state[name] for name in CLASSIC_STATE} == expected, text
        assert state["spill"] == b"\xa5" * 49 + bytes((cursor, pending)) + b"\xa5" * 160, text
        assert state["slot0"] == b"\xa6" * 48 and state["slot1"] == b"\xa7" * 48, text
        assert state["line"] == line, text


def main() -> None:
    ops = CLASSIC_OPS.replace(
        "ld b, a\n    ld de, _line_buf", "ld b, a\n    ld (_line_pos), a\n    ld de, _line_buf"
    ).replace(
        "call _direct_parse_ipd_header_ovl", "call _direct_parse_recv_header_ovl"
    ).replace(
        "ld hl, SPILL\n    ld b, 49",
        "ld hl, SPILL\n    ld b, 51",
    )
    publics = ("_direct_feed_uart_byte_ovl", "_direct_feed_payload_byte_ovl",
               "_direct_parse_recv_header_ovl", "_direct_tail_slot_ovl",
               "_direct_tail_payload_ovl", "_direct_payload_slot_ovl")
    for label, defines, spill in (
        ("Classic", ("-DNETCHESSZX_HIGH_SCRATCH",), 0x64FA),
        ("Next", ("-DNETCHESSZX_NEXT", "-DNETCHESSZX_NEXT_BANKING"), 0x39F9),
    ):
        s = script()
        r = run_layout(label, defines + ("-DDIRECT_PASSIVE_RX=1",), spill, s, ops, publics)
        assert r["burst"] == [(0, x) for _ in range(6) for x in (b"A", b"B", b"C", b"D") * 4]
        assert all(x["_direct_ipd_remaining"] == 32 and x["_direct_rx_count"] == 0
                   and x["spill"][49:51] == b"\x20\x01"
                   for x in r["captured"])
        assert all(x["_direct_ipd_remaining"] == 0 and x["_direct_rx_count"] == 0
                   for x in r["drained"])
        for length in (0, 1, 9, 10, 99, 100, 159, 160, 161, 255, 256, 65536):
            assert r[f"len{length}"] == [int(length <= 160)] * 2
            assert all(x["_direct_ipd_remaining"] == (length if length <= 160 else 0)
                       and x["spill"][50] == 1
                       for x in r[f"state{length}"])
        assert r["notice0"][0]["_direct_ipd_link"] == 0 and r["notice0"][0]["spill"][49:51] == b"\x00\x02"
        assert r["notice1"][0]["_direct_ipd_link"] == 2 and r["notice1"][0]["spill"][49:51] == b"\x00\x02"
        assert r["notice2"][0]["_direct_intruder_link"] == 3 and r["notice2"][0]["spill"][49:51] == b"\x00\x00"
        assert r["notice3"][0]["_direct_intruder_link"] == 0xFF and r["notice3"][0]["spill"][49:51] == b"\x00\x00"
        assert r["limit"][0]["_line_pos"] == 48 and r["limit"][0]["_direct_ipd_remaining"] == 0
        assert r["limit"][0]["spill"][49:51] == b"\x00\x00"
        assert all(x["_line_pos"] == 0 and x["_direct_ipd_remaining"] == 0
                   and x["_direct_ipd_accept"] == 0 and x["spill"][49:51] == b"\x00\x01"
                   for x in r["uart_nul"])
        header_ops = ops.replace("ld hl, SPILL\n    ld b, 51", "ld hl, SPILL\n    ld b, 211")
        check_headers(run_layout(label, defines + ("-DDIRECT_PASSIVE_RX=1",), spill,
                                 header_script(), header_ops, publics))
        print(f"DIRECT passive Z80 PASS: {label}, both AT formats, 3 queue heads, 16-line bursts")


if __name__ == "__main__":
    main()
