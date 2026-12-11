#include "spectrum/transport/esp_at.h"
#include "spectrum/transport/link.h"
#include "spectrum/transport/next_baud_recovery.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static uint8_t clock_ready;
static uint8_t clock_hour;
static uint8_t clock_minute;
static uint8_t clock_second;
static uint16_t fat_date;
static uint16_t fat_time;
static const uint8_t *uart_feed;
static uint16_t uart_feed_len;
static uint16_t uart_feed_pos;
static uint16_t uart_read_count;
static uint16_t frame_count;
static uint8_t uart_continuous;
static uint8_t uart_continuous_byte;
static uint8_t uart_string_ok = 1u;
static uint8_t uart_crlf_ok = 1u;
static uint8_t uart_tx_failed, reply_after_tx_recovery;
static void feed_uart(const char *text);
#define UART_READ_GUARD 1024u
#define EXPECTED_UART_DRAIN_BUDGET 255u
#ifdef NETCHESSZX_NEXT
#define TEST_BAUD_115200 115200ul
#define TEST_BAUD_230400 230400ul

static uint8_t uart_fault, inject_uart_fault;
static uint8_t hard_reset_count;
static uint8_t hard_reset_replies;
static uint8_t soft_recovery_replies;
static uint8_t soft_escape_seen;
static uint16_t uart_string_calls;
static uint32_t uart_baud = TEST_BAUD_115200;
static uint32_t esp_baud = TEST_BAUD_115200;
static uint32_t at_bauds[4];
static uint8_t at_baud_count;
static uint8_t baud_115200_count;
static uint8_t baud_230400_count;
static uint8_t bridgezx_baud_emulation;
static uint8_t pending_at;
static uint8_t pending_uart_115200;
static uint8_t uart_115200_commands;
static uint8_t flow_supported, fpga_flow, esp_flow;
static uint8_t flow_enable_calls, flow_disable_calls, blocked_tx_calls;
struct flow_reply {
    const char *command;
    const char *reply;
    uint8_t changed_flow;
    uint8_t tx_fail;
};
static const struct flow_reply *flow_script;
static uint8_t flow_script_len, flow_script_pos;
static uint8_t flow_ack_received;
static void feed_uart(const char *text);
#endif
static void check(int condition, const char *message);

extern char line_buf[];
extern char last_ip[];

void spectrum_net_runtime_wait_frame(void)
{
    ++frame_count;
}

void spectrum_net_runtime_wait_frame_plain(void)
{
}

void spectrum_net_runtime_set_clock(uint8_t hour, uint8_t minute, uint8_t second)
{
    clock_ready = 1u;
    clock_hour = hour;
    clock_minute = minute;
    clock_second = second;
}

uint8_t spectrum_net_runtime_clock_ready(void)
{
    return clock_ready;
}

void spectrum_net_runtime_set_fat_stamp(uint16_t date, uint16_t time)
{
    fat_date = date;
    fat_time = time;
}

uint16_t spectrum_net_runtime_fat_date(void)
{
    return fat_date;
}

uint16_t spectrum_net_runtime_fat_time(void)
{
    return fat_time;
}

void spectrum_net_runtime_publish_ip_status(const char *ip)
{
    (void)ip;
}

uint8_t spectrum_uart_error(void)
{
#ifdef NETCHESSZX_NEXT
    return uart_fault;
#else
    return 0u;
#endif
}

void spectrum_uart_init(void)
{
    uart_tx_failed = 0u;
#ifdef NETCHESSZX_NEXT
    uart_fault = 0u;
    uart_baud = TEST_BAUD_115200;
    fpga_flow = 0u;
    ++baud_115200_count;
#endif
}

#ifdef NETCHESSZX_NEXT
uint8_t net_uart_flow_supported(void) { return flow_supported; }
void net_uart_flow_disable(void)
{
    fpga_flow = 0u;
    ++flow_disable_calls;
}
void net_uart_flow_enable(void)
{
    check(flow_ack_received && uart_feed_pos == uart_feed_len && esp_flow == 3u,
          "FPGA flow is enabled only after the ESP flow command was confirmed");
    fpga_flow = 1u;
    ++flow_enable_calls;
}

void spectrum_uart_set_baud_230400(void)
{
    uart_fault = 0u;
    uart_baud = TEST_BAUD_230400;
    ++baud_230400_count;
}

void spectrum_uart_hard_reset(void)
{
    ++hard_reset_count;
    esp_baud = TEST_BAUD_115200;
}

#endif

void spectrum_uart_flush(uint16_t frames)
{
#ifdef NETCHESSZX_NEXT
    if (frames != 0u) {
        uart_fault = 0u;
    }
#else
    (void)frames;
#endif
}

uint8_t spectrum_uart_send_string(const char *s)
{
    if (uart_tx_failed) {
#ifdef NETCHESSZX_NEXT
        ++blocked_tx_calls;
#endif
        return 0u;
    }
#ifdef NETCHESSZX_NEXT
    ++uart_string_calls;
    if (flow_script != NULL) {
        check(flow_script_pos < flow_script_len,
              "flow negotiation sends no unexpected extra command");
        check(strcmp(s, flow_script[flow_script_pos].command) == 0,
              "flow negotiation follows the expected command sequence");
        if (flow_script[flow_script_pos].tx_fail) {
            ++flow_script_pos;
            uart_tx_failed = 1u;
            return 0u;
        }
    }
    pending_at = (uint8_t)(strcmp(s, "AT") == 0);
    pending_uart_115200 =
        (uint8_t)(strcmp(s, "AT+UART_CUR=115200,8,1,0,0") == 0);
    if (pending_at && at_baud_count < 4u) {
        at_bauds[at_baud_count++] = uart_baud;
    }
    if (strcmp(s, "+++") == 0) {
        soft_escape_seen = 1u;
    }
#else
    (void)s;
#endif
    return uart_string_ok;
}

uint8_t spectrum_uart_send_bytes(const uint8_t *data, uint8_t len)
{
    (void)data;
    (void)len;
    return 1u;
}

uint8_t spectrum_uart_send_crlf(void)
{
    if (reply_after_tx_recovery && !uart_tx_failed) {
        reply_after_tx_recovery = 0u;
        feed_uart("OK\n");
    }
#ifdef NETCHESSZX_NEXT
    if (flow_script != NULL) {
        const struct flow_reply *step = &flow_script[flow_script_pos++];

        check(uart_baud == esp_baud, "flow commands use the ESP's working baud");
        if (strcmp(step->command, "AT+UART_CUR=115200,8,1,0,3") == 0) {
            check(!fpga_flow, "ESP flow is configured while FPGA flow is disabled");
            flow_ack_received = (uint8_t)(strcmp(step->reply, "OK\n") == 0);
            esp_flow = step->changed_flow;
        } else if (strcmp(step->command, "AT+UART_CUR=115200,8,1,0,0") == 0) {
            check(!fpga_flow, "fallback disables FPGA flow before restoring the ESP");
            esp_flow = step->changed_flow;
        }
        feed_uart(step->reply);
    } else if (bridgezx_baud_emulation && pending_at && uart_baud == esp_baud) {
        feed_uart("OK\n");
    } else if (bridgezx_baud_emulation && pending_uart_115200 &&
               uart_baud == esp_baud && esp_baud == TEST_BAUD_230400) {
        esp_baud = TEST_BAUD_115200;
        ++uart_115200_commands;
    } else if (hard_reset_count && hard_reset_replies) {
        hard_reset_replies = 0u;
        feed_uart("OK\n");
    } else if (soft_escape_seen && soft_recovery_replies) {
        feed_uart("OK\n");
    }
    pending_at = 0u;
    pending_uart_115200 = 0u;
#endif
    return uart_crlf_ok;
}

uint8_t spectrum_uart_ready(void)
{
    if (uart_continuous) {
        return (uint8_t)(uart_read_count < UART_READ_GUARD);
    }
    return (uint8_t)(uart_feed_pos < uart_feed_len);
}

uint8_t spectrum_uart_read(void)
{
#ifdef NETCHESSZX_NEXT
    uart_fault |= inject_uart_fault;
#endif
    ++uart_read_count;
    if (uart_continuous) {
        return uart_continuous_byte;
    }
    if (uart_feed_pos >= uart_feed_len) {
        return 0u;
    }
    return uart_feed[uart_feed_pos++];
}

static void check(int condition, const char *message)
{
    if (!condition) {
        fprintf(stderr, "FAIL: %s\n", message);
        exit(1);
    }
}

static void reset_clock(void)
{
    clock_ready = 0u;
    clock_hour = 0u;
    clock_minute = 0u;
    clock_second = 0u;
    fat_date = 0u;
    fat_time = 0u;
}

static void feed_uart(const char *text)
{
    uart_feed = (const uint8_t *)text;
    uart_feed_len = (uint16_t)strlen(text);
    uart_feed_pos = 0u;
    uart_read_count = 0u;
    frame_count = 0u;
    uart_continuous = 0u;
    reset_line_buf();
}

static void test_read_line(void)
{
    feed_uart("OK\n");
    check(read_line(0u), "zero-frame read consumes only available UART data");
    feed_uart("");
    check(!read_line(0u), "zero-frame read returns immediately when UART is idle");

    feed_uart("\r\nOK\r\n");
    check(read_line(1u), "reads CRLF line");
    check(strcmp(line_buf, "OK") == 0, "CR stripped and empty line ignored");

    feed_uart("12345678901234567890123456789012345678901234567\n");
    check(read_line(1u), "reads max line");
    check(strlen(line_buf) == 47u, "max line length");

    feed_uart("123456789012345678901234567890123456789012345678\nOK\n");
    check(read_line(1u), "overflow resets and skips overflowing line");
    check(strcmp(line_buf, "OK") == 0, "next line after overflow");

    feed_uart("\n\nA\n");
    check(read_line(1u), "empty lines skipped before payload");
    check(strcmp(line_buf, "A") == 0, "payload after empty lines");
}

static void test_continuous_rx_budget(void)
{
    static const uint8_t recovery[] = "\nOK\n";

    feed_uart("");
    uart_continuous = 1u;
    uart_continuous_byte = 0u;
    check(!read_line(0u), "zero-frame continuous RX remains nonblocking");
    check(uart_read_count == EXPECTED_UART_DRAIN_BUDGET && frame_count == 0u,
          "zero-frame read has a finite byte budget without waiting");

    uart_continuous = 0u;
    uart_feed = recovery;
    uart_feed_len = sizeof(recovery) - 1u;
    uart_feed_pos = 0u;
    check(read_line(1u) && strcmp(line_buf, "OK") == 0,
          "overlong NUL garbage recovers across the budget boundary");

    feed_uart("");
    uart_continuous = 1u;
    uart_continuous_byte = (uint8_t)'X';
    check(!wait_for_prompt(2u), "continuous garbage cannot hide prompt timeout");
    check(uart_read_count == (uint16_t)(2u * EXPECTED_UART_DRAIN_BUDGET) &&
              frame_count == 2u,
          "prompt timeout advances once per bounded UART pass");
    uart_continuous = 0u;
}

static void test_capture_ip(void)
{
    last_ip[0] = '\0';
    netchesszx_esp_at_test_capture_ip("+CIFSR:STAIP,\"192.168.1.44\"");
    check(strcmp(spectrum_net_last_ip(), "192.168.1.44") == 0,
          "captures STAIP");

    netchesszx_esp_at_test_capture_ip("+CIFSR:STAIP,\"255.255.255.255\"");
    check(strcmp(spectrum_net_last_ip(), "255.255.255.255") == 0,
          "maximum IPv4 remains NUL terminated and does not overwrite state");

    netchesszx_esp_at_test_capture_ip("+CIFSR:STAIP,\"1234567890123456\"");
    check(strcmp(spectrum_net_last_ip(), "123456789012345") == 0,
          "truncates malformed STAIP to the IPv4 width");

    netchesszx_esp_at_test_capture_ip("+CIFSR:APIP,\"10.0.0.1\"");
    check(strcmp(spectrum_net_last_ip(), "123456789012345") == 0,
          "ignores non-STAIP lines");

    netchesszx_esp_at_test_capture_ip("+CIFSR:STAIP,\"0.0.0.0\"");
    check(spectrum_net_last_ip()[0] == '\0', "zero IP clears last_ip");
}

static void test_capture_msdos_time(void)
{
    uint16_t date;
    uint16_t time;

    reset_clock();
    date = (uint16_t)(((uint16_t)46u << 9) | ((uint16_t)7u << 5) | 7u);
    time = (uint16_t)(((uint16_t)14u << 11) | ((uint16_t)5u << 5) | 29u);
    check(netchesszx_esp_at_test_capture_msdos_time(date, time),
          "captures RTC MS-DOS time");
    check(clock_hour == 14u && clock_minute == 5u && clock_second == 58u,
          "RTC MS-DOS time fields");
    check(fat_date == date && fat_time == time, "RTC FAT stamp");

    reset_clock();
    check(netchesszx_esp_at_test_validate_msdos_time(date, time, 0u),
          "detects RTC MS-DOS time without applying it");
    check(!clock_ready && fat_date == 0u && fat_time == 0u,
          "RTC capability probe preserves runtime clock and FAT stamp");

    reset_clock();
    date = (uint16_t)(((uint16_t)43u << 9) | ((uint16_t)7u << 5) | 7u);
    check(!netchesszx_esp_at_test_capture_msdos_time(date, time),
          "rejects old RTC date");
    check(!clock_ready, "old RTC date does not set clock");

    reset_clock();
    date = (uint16_t)(((uint16_t)46u << 9) | ((uint16_t)7u << 5) | 7u);
    time = (uint16_t)(((uint16_t)14u << 11) | ((uint16_t)5u << 5) | 30u);
    check(!netchesszx_esp_at_test_capture_msdos_time(date, time),
          "rejects invalid RTC seconds");
}

static void test_capture_rtc_year_bounds(void)
{
    const uint16_t time = (uint16_t)(((uint16_t)14u << 11) |
                                     ((uint16_t)5u << 5) | 29u);
    uint16_t date;

    reset_clock();
    date = (uint16_t)(((uint16_t)44u << 9) | ((uint16_t)1u << 5) | 1u);
    check(netchesszx_esp_at_test_capture_msdos_time(date, time),
          "accepts 2024-01-01 RTC date");

    reset_clock();
    date = (uint16_t)(((uint16_t)55u << 9) | ((uint16_t)12u << 5) | 31u);
    check(netchesszx_esp_at_test_capture_msdos_time(date, time),
          "accepts 2035-12-31 RTC date");

    reset_clock();
    date = (uint16_t)(((uint16_t)56u << 9) | ((uint16_t)1u << 5) | 1u);
    check(!netchesszx_esp_at_test_capture_msdos_time(date, time),
          "rejects 2036-01-01 RTC date");
    check(!clock_ready, "rejected 2036-01-01 does not set clock");
}

static void test_at_tx_failure(void)
{
    feed_uart("OK\n");
    uart_string_ok = 0u;
    check(!spectrum_net_at_cmd("AT", 1u), "AT string TX failure propagates");
    check(uart_feed_pos == 0u, "AT string failure does not wait for response");

    uart_string_ok = 1u;
    uart_crlf_ok = 0u;
    check(!spectrum_net_at_cmd("AT", 1u), "AT CRLF TX failure propagates");
    check(uart_feed_pos == 0u, "AT CRLF failure does not wait for response");

    uart_crlf_ok = 1u;
    check(spectrum_net_at_cmd("AT", 1u), "AT succeeds after complete TX");
}

#ifdef NETCHESSZX_NEXT
static void test_next_bridgezx_baud_recovery(void)
{
    feed_uart("");
    uart_baud = TEST_BAUD_115200;
    esp_baud = TEST_BAUD_230400;
    at_baud_count = 0u;
    baud_115200_count = 0u;
    baud_230400_count = 0u;
    uart_115200_commands = 0u;
    hard_reset_count = 0u;
    soft_escape_seen = 0u;
    bridgezx_baud_emulation = 1u;
    netchesszx_esp_at_test_recovery_begin();

    check(spectrum_next_preflight_command_mode(),
          "Next restores the baud inherited from BridgeZX");
    check(at_baud_count == 3u &&
              at_bauds[0] == TEST_BAUD_115200 &&
              at_bauds[1] == TEST_BAUD_230400 &&
              at_bauds[2] == TEST_BAUD_115200,
          "Next tries normal baud before inherited 230400 and restored 115200");
    check(baud_230400_count == 1u && baud_115200_count == 1u,
          "BridgeZX recovery switches each local baud exactly once");
    check(uart_115200_commands == 1u,
          "BridgeZX recovery normalizes ESP UART_CUR to 115200");
    check(uart_baud == TEST_BAUD_115200 && esp_baud == TEST_BAUD_115200,
          "both UART endpoints finish at 115200");
    check(hard_reset_count == 0u,
          "BridgeZX baud recovery avoids the physical ESP reset");
    check(!soft_escape_seen,
          "BridgeZX baud recovery avoids the transparent-mode escape delay");

    feed_uart("");
    uart_baud = TEST_BAUD_115200;
    esp_baud = 460800ul;
    at_baud_count = 0u;
    baud_115200_count = 0u;
    baud_230400_count = 0u;
    uart_115200_commands = 0u;
    hard_reset_count = 0u;
    netchesszx_esp_at_test_recovery_begin();
    check(spectrum_next_preflight_command_mode(),
          "unknown inherited baud reaches the bounded hard-reset fallback");
    check(uart_baud == TEST_BAUD_115200 &&
              baud_230400_count == 1u && baud_115200_count >= 1u,
          "failed BridgeZX probe restores the local 115200 invariant");
    check(uart_115200_commands == 0u,
          "failed 230400 probe does not send a UART reconfiguration");
    check(hard_reset_count == 1u,
          "unknown baud spends at most the existing single reset budget");
    bridgezx_baud_emulation = 0u;
}

static void test_next_hard_reset_fallback(void)
{
    uint16_t calls_after_first;

    feed_uart("");
    hard_reset_count = 0u;
    hard_reset_replies = 1u;
    netchesszx_esp_at_test_recovery_begin();
    check(spectrum_net_ensure_command_mode(),
          "Next hard reset retries command mode once");
    check(hard_reset_count == 1u, "Next recovery performs one hard reset");

    feed_uart("");
    hard_reset_count = 0u;
    hard_reset_replies = 0u;
    netchesszx_esp_at_test_recovery_begin();
    check(!spectrum_net_ensure_command_mode(),
          "Next recovery propagates failure after hard reset");
    check(hard_reset_count == 1u, "Next recovery never loops hard resets");

    feed_uart("");
    hard_reset_count = 0u;
    hard_reset_replies = 0u;
    uart_string_calls = 0u;
    netchesszx_esp_at_test_recovery_begin();
    check(!spectrum_net_ensure_command_mode(),
          "scoped recovery reports first command-mode failure");
    calls_after_first = uart_string_calls;
    soft_escape_seen = 0u;
    soft_recovery_replies = 1u;
    check(spectrum_net_ensure_command_mode(),
          "spent reset budget still permits soft command-mode recovery");
    soft_recovery_replies = 0u;
    check(hard_reset_count == 1u,
          "scoped recovery spends at most one hard reset across calls");
    check(uart_string_calls > (uint16_t)(calls_after_first + 1u),
          "spent recovery still performs the soft escape sequence");
}

static void test_next_command_mode_clears_rx_fault(void)
{
    feed_uart("");
    bridgezx_baud_emulation = 1u;       /* AT at the ESP rate answers OK */
    uart_baud = esp_baud = TEST_BAUD_115200;
    hard_reset_count = 0u;
    uart_fault = 4u;
    netchesszx_esp_at_test_recovery_begin();
    check(spectrum_net_ensure_command_mode(),
          "RX fault: command mode recovers");
    check(hard_reset_count == 0u && uart_fault == 0u,
          "RX fault: cleared without spending the hard reset");
    bridgezx_baud_emulation = 0u;
}

static void start_flow_script(const struct flow_reply *script, uint8_t len)
{
    feed_uart("");
    flow_script = script;
    flow_script_len = len;
    flow_script_pos = 0u;
    flow_supported = 1u;
    fpga_flow = esp_flow = flow_ack_received = 0u;
    flow_enable_calls = flow_disable_calls = blocked_tx_calls = 0u;
    uart_fault = inject_uart_fault = uart_tx_failed = 0u;
    bridgezx_baud_emulation = soft_recovery_replies = hard_reset_replies = 0u;
    reply_after_tx_recovery = 0u;
    uart_baud = esp_baud = TEST_BAUD_115200;
}

static void finish_flow_script(void)
{
    check(flow_script_pos == flow_script_len,
          "flow negotiation completes every expected command and verification");
    flow_script = NULL;
    flow_supported = 0u;
}

static void test_next_flow_negotiation(void)
{
    static const struct flow_reply success[] = {
        {"AT+UART_CUR=115200,8,1,0,3", "OK\n", 3u, 0u},
        {"AT", "OK\n", 3u, 0u}
    };
    static const struct flow_reply rejected[] = {
        {"AT+UART_CUR=115200,8,1,0,3", "ERROR\n", 0u, 0u},
        {"AT+UART_CUR=115200,8,1,0,0", "OK\n", 0u, 0u},
        {"AT", "OK\n", 0u, 0u}
    };
    static const struct flow_reply lost_ack[] = {
        {"AT+UART_CUR=115200,8,1,0,3", "", 3u, 0u},
        {"AT+UART_CUR=115200,8,1,0,0", "OK\n", 0u, 0u},
        {"AT", "OK\n", 0u, 0u}
    };
    static const struct flow_reply probe_failed[] = {
        {"AT+UART_CUR=115200,8,1,0,3", "OK\n", 3u, 0u},
        {"AT", "ERROR\n", 3u, 0u},
        {"AT+UART_CUR=115200,8,1,0,0", "OK\n", 0u, 0u},
        {"AT", "OK\n", 0u, 0u}
    };
    static const struct flow_reply fallback_rejected[] = {
        {"AT+UART_CUR=115200,8,1,0,3", "ERROR\n", 0u, 0u},
        {"AT+UART_CUR=115200,8,1,0,0", "ERROR\n", 0u, 0u}
    };
    static const struct flow_reply fallback_unverified[] = {
        {"AT+UART_CUR=115200,8,1,0,3", "", 3u, 0u},
        {"AT+UART_CUR=115200,8,1,0,0", "OK\n", 0u, 0u},
        {"AT", "ERROR\n", 0u, 0u}
    };
    static const struct flow_reply ready_config[] = {
        {"AT+UART_CUR=115200,8,1,0,3", "ready\n", 0u, 0u},
        {"AT+UART_CUR=115200,8,1,0,0", "OK\n", 0u, 0u},
        {"AT", "OK\n", 0u, 0u}
    };
    static const struct flow_reply prefixed_ack[] = {
        {"AT+UART_CUR=115200,8,1,0,3", "OKAY\n", 3u, 0u},
        {"AT+UART_CUR=115200,8,1,0,0", "OK\n", 0u, 0u},
        {"AT", "OK\n", 0u, 0u}
    };
    static const struct flow_reply ready_fallback[] = {
        {"AT+UART_CUR=115200,8,1,0,3", "ERROR\n", 0u, 0u},
        {"AT+UART_CUR=115200,8,1,0,0", "ready\n", 0u, 0u}
    };
    static const struct flow_reply ready_probe[] = {
        {"AT+UART_CUR=115200,8,1,0,3", "OK\n", 3u, 0u},
        {"AT", "ready\n", 0u, 0u},
        {"AT+UART_CUR=115200,8,1,0,0", "OK\n", 0u, 0u},
        {"AT", "OK\n", 0u, 0u}
    };
    static const struct flow_reply ready_fallback_probe[] = {
        {"AT+UART_CUR=115200,8,1,0,3", "ERROR\n", 0u, 0u},
        {"AT+UART_CUR=115200,8,1,0,0", "OK\n", 0u, 0u},
        {"AT", "ready\n", 0u, 0u}
    };
    static const struct {
        const struct flow_reply *script;
        uint8_t len, result, enables, final_flow;
        const char *label;
    } cases[] = {
        {success, 2u, 1u, 1u, 1u, "flow: confirmed configuration enables FPGA RTS/CTS"},
        {rejected, 3u, 1u, 0u, 0u, "flow: rejection restores verified flow-off operation"},
        {lost_ack, 3u, 1u, 0u, 0u, "flow: lost ACK restores the ESP even after it changed"},
        {probe_failed, 4u, 1u, 1u, 0u, "flow: failed enabled probe restores verified fallback"},
        {fallback_rejected, 2u, 0u, 0u, 0u, "flow: rejected fallback cannot report success"},
        {fallback_unverified, 3u, 0u, 0u, 0u, "flow: fallback requires a working AT probe"},
        {ready_config, 3u, 1u, 0u, 0u, "flow: ready is no acknowledgement of ESP flow setup"},
        {prefixed_ack, 3u, 1u, 0u, 0u, "flow: OKAY is no exact acknowledgement"},
        {ready_fallback, 2u, 0u, 0u, 0u, "flow: ready cannot confirm fallback configuration"},
        {ready_probe, 4u, 1u, 1u, 0u, "flow: ready after enabling requires verified fallback"},
        {ready_fallback_probe, 3u, 0u, 0u, 0u, "flow: ready cannot verify the fallback AT probe"}
    };
    uint8_t i;

    for (i = 0u; i < sizeof(cases) / sizeof(cases[0]); ++i) {
        start_flow_script(cases[i].script, cases[i].len);
        check(spectrum_next_negotiate_flow() == cases[i].result, cases[i].label);
        check(flow_enable_calls == cases[i].enables && fpga_flow == cases[i].final_flow,
              "flow: FPGA state agrees with the confirmed negotiation result");
        check(esp_flow == (cases[i].final_flow ? 3u : 0u),
              "flow: fallback restores ESP flow off");
        check(flow_disable_calls == (cases[i].final_flow ? 1u : 2u),
              "flow: failed negotiation explicitly disables FPGA flow");
        finish_flow_script();
    }
}

static void test_next_flow_tx_fail_stop(void)
{
    static const struct flow_reply failed[] = {
        {"AT+UART_CUR=115200,8,1,0,3", "", 0u, 1u}
    };
    uint8_t init_count = baud_115200_count;

    start_flow_script(failed, 1u);
    check(!spectrum_next_negotiate_flow(), "flow: TX timeout fails negotiation");
    check(uart_tx_failed && blocked_tx_calls == 1u && !flow_enable_calls && !fpga_flow,
          "flow: fallback cannot send after TX fail-stop");
    check(baud_115200_count == init_count,
          "flow: negotiation does not restart UART to clear TX fail-stop");
    finish_flow_script();
    uart_tx_failed = 0u;
}

static void test_next_flow_unknown_board(void)
{
    uint16_t calls = uart_string_calls;

    flow_supported = 0u;
    fpga_flow = 1u;
    flow_enable_calls = flow_disable_calls = 0u;
    check(spectrum_next_negotiate_flow(), "flow: unknown board retains fallback support");
    check(!fpga_flow && !flow_enable_calls && flow_disable_calls == 1u &&
              uart_string_calls == calls,
          "flow: unknown board never configures ESP RTS/CTS");
}

static void test_next_flow_preflight_and_reconnect(void)
{
    static const struct flow_reply script[] = {
        {"AT", "OK\n", 0u, 0u},
        {"AT+UART_CUR=115200,8,1,0,3", "OK\n", 3u, 0u},
        {"AT", "OK\n", 3u, 0u},
        {"AT", "OK\n", 3u, 0u},
        {"AT+UART_CUR=115200,8,1,0,3", "OK\n", 3u, 0u},
        {"AT", "OK\n", 3u, 0u}
    };
    uint8_t init_count = baud_115200_count;
    uint8_t fast_count = baud_230400_count;

    start_flow_script(script, 6u);
    check(spectrum_next_preflight_command_mode(), "flow: normal-baud preflight negotiates");
    check(baud_115200_count == init_count && baud_230400_count == fast_count,
          "flow: working 115200 preflight does not change baud");
    check(spectrum_next_ensure_command_mode(), "flow: reconnect renegotiates after UART init");
    check(baud_115200_count == (uint8_t)(init_count + 1u) &&
              flow_enable_calls == 2u && flow_disable_calls == 2u && fpga_flow,
          "flow: reconnect restores the flow configuration reset by UART init");
    finish_flow_script();
}
#endif

#ifdef NETCHESSZX_NEXT
static void test_uart_fault_rejects_reply(void)
{
    feed_uart("OK\n");
    inject_uart_fault = 4u;
    check(!read_line(1u), "fault rejects complete AT reply");
    feed_uart(">");
    check(!wait_for_prompt(1u), "fault rejects prompt");
    inject_uart_fault = uart_fault = 0u;
    feed_uart("OK\n");
    check(read_line(1u), "clean boundary accepts AT reply");
}
#endif

static void test_command_mode_clears_tx_failure(void)
{
    feed_uart("");
    uart_tx_failed = reply_after_tx_recovery = 1u;
    check(spectrum_net_ensure_command_mode(),
          "command-mode recovery reinitializes UartZX TX fail-stop");
    check(!uart_tx_failed, "TX fail-stop cleared at recovery boundary");
}

int main(void)
{
    test_read_line();
    test_continuous_rx_budget();
    test_capture_ip();
#ifndef NETCHESSZX_NEXT
    test_capture_msdos_time();
#endif
    test_capture_rtc_year_bounds();
    test_at_tx_failure();
    test_command_mode_clears_tx_failure();
#ifdef NETCHESSZX_NEXT
    test_uart_fault_rejects_reply();
    test_next_bridgezx_baud_recovery();
    test_next_hard_reset_fallback();
    test_next_command_mode_clears_rx_fault();
    test_next_flow_negotiation();
    test_next_flow_tx_fail_stop();
    test_next_flow_unknown_board();
    test_next_flow_preflight_and_reconnect();
#endif
    puts("esp_at tests ok");
    return 0;
}
