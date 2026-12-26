"""tools/check_transport_contract.py must read code, not comments.

The guarded functions of net.c carry an ASM body for the Spectrum build and
the C reference under #else. The checker inspects every definition it finds,
with C and ASM comments blanked first, so a C token quoted in an ASM comment
(or a C comment) cannot satisfy a check on its own.
"""

import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
import check_transport_contract  # noqa: E402

LINK_H = "/* Transport contract shared by Spectrum and Next */\n"

APP_C = """\
static uint8_t send_local_chat(const char *text)
{
    char *payload = %(scratch)s;
    /* spectrum_link_payload_scratch() is the only legal storage here. */
    return netchesszx_session_send_text(payload) ? 1u : 0u;
}
"""

SCRATCH_C = """\
char *spectrum_net_payload_scratch(void)
{
    if (netchesszx_transport_is_mqtt()) {
        return (char *)direct_rx_payload;
    }
    return (char *)SPECTRUM_MQTT_PACKET_SCRATCH;
}
"""

NET_C = SCRATCH_C + """\

#include "spectrum/transport/mqtt_stream_mode.inc"

#if defined(NETCHESSZX_SDCC_IY) && !defined(NETCHESSZX_HOST_TEST)
%(contract)s
static uint8_t mqtt_drain_uart_budget(uint8_t budget) __z88dk_fastcall __naked
{
#asm
    ld b,l
mqtt_drain_byte:
    call _spectrum_uart_ready
    ld a,l
    or a
    jr z,mqtt_drain_done
    ld hl,(_mqtt_discard_remaining)
    ld a,h
    or l
    jr z,mqtt_drain_stream
    call _spectrum_uart_read
    jr mqtt_drain_next
mqtt_drain_stream:
    ld a,(_mqtt_stream_len)
%(asm_stream)s
mqtt_drain_next:
    djnz mqtt_drain_byte
mqtt_drain_done:
    ld l,0
    ret
mqtt_drain_full:
    ld l,2
    ret
#endasm
}
#else
static uint8_t mqtt_drain_uart_budget(uint8_t budget) __z88dk_fastcall
{
#ifdef NETCHESSZX_SPECTRANEXT
    if (mqtt_stream_len >= MQTT_STREAM_MAX) {
        return 2u;
    }
    return spxn_recv(MQTT_STREAM + mqtt_stream_len, budget) > 0 ? 1u : 2u;
#else
    while (budget-- != 0u && spectrum_uart_ready()) {
        if (mqtt_discard_remaining != 0u) {
            (void)spectrum_uart_read();
            --mqtt_discard_remaining;
            continue;
        }
%(c_stream)s
    }
    return 0u;
#endif
}
#endif
"""

STREAM_MODE_INC = """\
uint8_t mqtt_enter_stream_mode(void)
{
    if (!spectrum_uart_send_string("AT+CIPSEND") ||
        !spectrum_uart_send_crlf()) {
        return 0u;
    }
    return 1u;
}
"""

CONTRACT = (
    "typedef char mqtt_drain_native_contract[\n"
    "    MQTT_STREAM_MAX == 223u && sizeof(mqtt_discard_remaining) == 2u ? 1 : -1];"
)
ASM_OK = (
    "    cp 223                          ; mqtt_stream_len >= MQTT_STREAM_MAX\n"
    "    jr nc,mqtt_drain_full\n"
    "    call _spectrum_uart_read        ; only now spectrum_uart_read()"
)
ASM_READ_FIRST = (
    "    call _spectrum_uart_read        ; mqtt_stream_len >= MQTT_STREAM_MAX\n"
    "    cp 223                          ; spectrum_uart_read()\n"
    "    jr nc,mqtt_drain_full"
)
C_OK = (
    "        if (mqtt_stream_len >= MQTT_STREAM_MAX) {\n"
    "            return 2u;\n"
    "        }\n"
    "        MQTT_STREAM[mqtt_stream_len++] = spectrum_uart_read();"
)
C_READ_FIRST = (
    "        MQTT_STREAM[mqtt_stream_len++] = spectrum_uart_read();\n"
    "        if (mqtt_stream_len >= MQTT_STREAM_MAX) {\n"
    "            return 2u;\n"
    "        }"
)
C_CHECK_IN_COMMENT = (
    "        /* mqtt_stream_len >= MQTT_STREAM_MAX is checked by the caller */\n"
    "        MQTT_STREAM[mqtt_stream_len++] = spectrum_uart_read();"
)


def tree(
    *,
    scratch="spectrum_link_payload_scratch()",
    contract=CONTRACT,
    asm_stream=ASM_OK,
    c_stream=C_OK,
):
    return {
        "src/spectrum/transport/link.h": LINK_H,
        "src/spectrum/app/app.c": APP_C % {"scratch": scratch},
        "src/spectrum/transport/net.c": NET_C
        % {"contract": contract, "asm_stream": asm_stream, "c_stream": c_stream},
        "src/spectrum/transport/mqtt_stream_mode.inc": STREAM_MODE_INC,
        "src/spectrum/platform/platform.c": SCRATCH_C,
    }


class TransportContractGuardTests(unittest.TestCase):
    def run_checker(self, files):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            for relative, contents in files.items():
                path = root / relative
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(contents, encoding="utf-8")
            check_transport_contract.check_tree(root)

    def assert_rejected(self, files, fragment):
        with self.assertRaises(SystemExit) as caught:
            self.run_checker(files)
        self.assertIn(fragment, str(caught.exception))

    def test_repository_passes(self):
        check_transport_contract.check_tree(ROOT)

    def test_fixture_passes(self):
        self.run_checker(tree())

    def test_shared_stream_body_retains_tx_guards(self):
        files = tree()
        files["src/spectrum/transport/mqtt_stream_mode.inc"] = STREAM_MODE_INC.replace(
            '!spectrum_uart_send_crlf()', 'spectrum_uart_send_crlf()'
        )
        self.assert_rejected(files, "CRLF")

    def test_c_reference_must_check_capacity_before_the_stream_read(self):
        # The ASM comments still quote both C tokens in the "right" order.
        self.assert_rejected(tree(c_stream=C_READ_FIRST), "capacity")
        self.assert_rejected(tree(c_stream=C_CHECK_IN_COMMENT), "capacity")

    def test_asm_body_must_compare_before_reading(self):
        self.assert_rejected(tree(asm_stream=ASM_READ_FIRST), "ASM")

    def test_socket_pump_follows_the_same_rule(self):
        self.run_checker(tree(asm_stream=ASM_OK.replace("_spectrum_uart_read  ", "_spxn_recv")))
        self.assert_rejected(
            tree(asm_stream=ASM_READ_FIRST.replace("_spectrum_uart_read  ", "_spxn_recv")), "ASM"
        )

    def test_asm_body_needs_the_stream_max_contract(self):
        self.assert_rejected(tree(contract=""), "MQTT_STREAM_MAX")

    def test_both_scratch_definitions_are_checked(self):
        active = SCRATCH_C.replace("direct_rx_payload", "SWAP").replace(
            "SPECTRUM_MQTT_PACKET_SCRATCH", "direct_rx_payload").replace(
            "SWAP", "SPECTRUM_MQTT_PACKET_SCRATCH")
        queued = SCRATCH_C.replace("direct_rx_payload", "direct_rx_payload2")
        for path in ("src/spectrum/transport/net.c", "src/spectrum/platform/platform.c"):
            for bad in (active, queued):
                files = tree()
                files[path] = files[path].replace(SCRATCH_C, bad)
                self.assert_rejected(files, path)

    def test_c_comments_do_not_satisfy_chat_scratch(self):
        self.assert_rejected(tree(scratch="local_chat_buffer"), "scratch")

    def test_blank_comments_keeps_code_and_literals(self):
        source = (
            'x = "a;//b"; /* spectrum_uart_read() */ y; // z\n'
            "#asm\n    cp 223 ; spectrum_uart_read()\n#endasm\n"
        )
        blank = check_transport_contract.blank_comments(source)
        self.assertEqual(len(blank), len(source))
        self.assertIn('"a;//b"', blank)
        self.assertNotIn("spectrum_uart_read", blank)
        self.assertIn("cp 223", blank)
        self.assertNotIn("z", blank.split("\n")[0][blank.index("y;") :])


if __name__ == "__main__":
    unittest.main()
