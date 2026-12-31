#include <stdio.h>
#include <string.h>

#ifndef __at
#define __at(address)
#endif

#include "spectrum/transport/mqtt_min.h"

static uint8_t host_mqtt_packet[SPECTRUM_MQTT_PACKET_MAX];
#undef SPECTRUM_MQTT_PACKET_SCRATCH
#define SPECTRUM_MQTT_PACKET_SCRATCH host_mqtt_packet

#include "spectrum/transport/mqtt_min.c"
#include "spectrum/overlay/overlay_context.h"
static volatile uint8_t host_overlay_context[32];
#undef spectrum_overlay_context
#define spectrum_overlay_context host_overlay_context
#include "spectrum/transport/net.c"
#include "spectrum/overlay/mqtt_connect_ovl.c"

static int failures;
static uint8_t at_ok;
static uint8_t send_ok;
static uint8_t prompt_ok;
static uint8_t fail_ack_send;
static unsigned ack_send_calls;
static uint16_t last_puback_id;
static unsigned ensure_calls;
static unsigned overlay_exec_calls;
static unsigned plain_frames;
static unsigned uart_init_calls, uart_flush_frames, line_reset_calls;
char line_buf[SPECTRUM_NET_LINE_MAX];
char last_ip[NETCHESSZX_LOWRAM_LAST_IP_SIZE];
static const uint8_t *uart_data;
static uint8_t uart_len;
static uint8_t uart_pos;
static uint8_t capture_tx, tx_fail_after, captured_tx[64], captured_tx_len;
static unsigned captured_tx_calls;
static const uint8_t *tx_incoming;
static uint8_t tx_incoming_len;
volatile uint8_t spectrum_input_pending_event;
#ifdef NETCHESSZX_NEXT
static uint8_t uart_fault, inject_uart_fault;
static uint8_t flow_supported;
static unsigned flow_enable_calls, flow_disable_calls, flow_config_calls;
static unsigned flow_probe_calls, uart_tx_begin_calls;
uint8_t spectrum_uart_error(void) { return uart_fault; }
uint8_t net_uart_flow_supported(void) { return flow_supported; }
void net_uart_flow_enable(void) { ++flow_enable_calls; }
void net_uart_flow_disable(void) { ++flow_disable_calls; }
void spectrum_uart_tx_begin(void) { ++uart_tx_begin_calls; }
#endif

void net_wait_frame(void) {}
void spectrum_net_guard_wait(uint16_t frames) { (void)frames; }
void spectrum_net_runtime_wait_frame_plain(void) { ++plain_frames; }
/* DIRECT READ stub: the host context cannot carry a 64-bit payload pointer. */
static const char *overlay_read_line;
static char *overlay_read_payload;
static uint8_t overlay_read_link;
#ifdef NETCHESSZX_NEXT
static uint16_t overlay_saw_ipd;
static uint8_t overlay_saw_fault;
static uint8_t overlay_queue_spliced_line;
#endif
uint8_t spectrum_overlay_exec_cached(uint8_t overlay_id, uint8_t entry_id)
{
    ++overlay_exec_calls;
    (void)overlay_id;
    (void)entry_id;
#ifdef NETCHESSZX_NEXT
    overlay_saw_ipd = direct_ipd_remaining;
    overlay_saw_fault = uart_fault;
    uart_fault |= inject_uart_fault;
    if (overlay_queue_spliced_line) {
        memcpy(direct_rx_payload, "SPLICED", 8u);
        direct_rx_head = 0u;
        direct_rx_count = 1u;
    }
#endif
    if (overlay_read_line != NULL) {
        strcpy(overlay_read_payload, overlay_read_line);
        return overlay_read_link;
    }
    return 0u;
}
static uint8_t overlay_exec_result;
uint8_t spectrum_overlay_exec(uint8_t overlay_id, uint8_t entry_id)
{
    ++overlay_exec_calls;
    (void)overlay_id;
    (void)entry_id;
#ifdef NETCHESSZX_NEXT
    uart_fault |= inject_uart_fault;
#endif
    return overlay_exec_result;
}
uint8_t spectrum_uart_ready(void)
{
#ifdef NETCHESSZX_NEXT
    uart_fault |= inject_uart_fault;
#endif
    return (uint8_t)(uart_pos < uart_len);
}
uint8_t spectrum_uart_read(void) { return uart_data[uart_pos++]; }
void spectrum_uart_init(void) { ++uart_init_calls; }
void spectrum_uart_flush(uint16_t frames)
{
    uart_flush_frames = frames;
#ifdef NETCHESSZX_NEXT
    uart_fault = 0u; /* platform.c: an explicit discard clears the RX latch */
#endif
}

uint8_t spectrum_net_at_cmd(const char *cmd, uint16_t frames)
{
    strcpy(line_buf, at_ok ? "OK" : "ERROR");
#ifdef NETCHESSZX_NEXT
    if (strcmp(cmd, "AT+UART_CUR=115200,8,1,0,3") == 0) {
        ++flow_config_calls;
    } else if (strcmp(cmd, "AT") == 0) {
        ++flow_probe_calls;
    }
#endif
    (void)cmd;
    (void)frames;
    return at_ok;
}

uint8_t spectrum_net_ensure_command_mode(void)
{
    ++ensure_calls;
    return 1u;
}

uint8_t spectrum_uart_send_string(const char *text)
{
    (void)text;
    return send_ok;
}

uint8_t spectrum_uart_send_crlf(void)
{
    return send_ok;
}

uint8_t spectrum_uart_send_bytes(const uint8_t *data, uint8_t len)
{
    uint8_t i;

    if (capture_tx) {
        ++captured_tx_calls;
        for (i = 0u; i < len; ++i) {
            if (captured_tx_len == tx_fail_after ||
                captured_tx_len == sizeof(captured_tx)) {
                return 0u;
            }
            captured_tx[captured_tx_len++] = data[i];
            if (captured_tx_len == 2u) {
                uart_data = tx_incoming;
                uart_len = tx_incoming_len;
                uart_pos = 0u;
            }
        }
        return 1u;
    }
    if (len == 4u && data[0u] == 0x40u) {
        ++ack_send_calls;
        last_puback_id = (uint16_t)(((uint16_t)data[2] << 8) | data[3]);
    }
    return (uint8_t)!fail_ack_send;
}

uint8_t wait_for_prompt(uint16_t frames)
{
    (void)frames;
    return prompt_ok;
}

void reset_line_buf(void)
{
    ++line_reset_calls;
    line_buf[0] = '\0';
}

static void check(int ok, const char *label)
{
    if (!ok) {
        printf("FAIL: %s\n", label);
        ++failures;
    }
}

static void set_stream(const uint8_t *data, uint8_t len)
{
    memcpy(MQTT_STREAM, data, len);
    mqtt_stream_len = len;
}

static void set_uart(const uint8_t *data, uint8_t len)
{
    uart_data = data;
    uart_len = len;
    uart_pos = 0u;
}

static void test_garbage_compacts_once_to_packet(void)
{
    static const uint8_t stream[] = { 0x01u, 0xffu, 0x30u, 0x02u, 0u, 1u };

    set_stream(stream, sizeof(stream));
    check(mqtt_take_stream_packet() == 4, "garbage: finds MQTT packet");
    check(mqtt_stream_len == 4u, "garbage: discarded prefix once");
    check(MQTT_STREAM[0] == 0x30u && MQTT_STREAM[3] == 1u,
          "garbage: packet stays intact");
}

static void test_garbage_keeps_fragment_start(void)
{
    static const uint8_t stream[] = { 0x01u, 0xffu, 0xd0u };

    set_stream(stream, sizeof(stream));
    check(mqtt_take_stream_packet() == 0, "fragment: waits for final byte");
    check(mqtt_stream_len == 1u && MQTT_STREAM[0] == 0xd0u,
          "fragment: keeps possible packet start");
    MQTT_STREAM[mqtt_stream_len++] = 0u;
    check(mqtt_take_stream_packet() == 2, "fragment: completes PINGRESP");
}

static void test_unsuback_framing_and_consume(void)
{
    static const uint8_t stream[] = { 0x01u, 0xffu, 0xb0u, 0x02u, 0x00u, 0x07u };
    static const uint8_t unsuback[] = { 0xb0u, 0x02u, 0x00u, 0x07u };
    char payload[8] = "old";
    uint8_t i;

    mqtt_reset_session_state();
    set_stream(stream, sizeof(stream));
    check(mqtt_take_stream_packet() == 4 && mqtt_stream_len == 4u &&
              MQTT_STREAM[0u] == 0xb0u && MQTT_STREAM[3u] == 0x07u,
          "UNSUBACK: compacts garbage and accepts 0xB0 header");

    mqtt_reset_session_state();
    for (i = 0u; i < 3u; ++i) {
        MQTT_STREAM[mqtt_stream_len++] = unsuback[i];
        check(mqtt_take_stream_packet() == 0,
              "UNSUBACK: waits for remaining fragmented bytes");
    }
    MQTT_STREAM[mqtt_stream_len++] = unsuback[3u];
    check(mqtt_take_stream_packet() == 4, "UNSUBACK: completes after 4th byte");

    mqtt_reset_session_state();
    mqtt_stream_active = MQTT_STREAM_ACTIVE;
    ack_send_calls = 0u;
    mqtt_broker_keepalive.misses = 1u;
    set_stream(unsuback, sizeof(unsuback));
    check(spectrum_net_mqtt_read_payload(payload, sizeof(payload)) ==
              SPECTRUM_NET_READ_TIMEOUT &&
              mqtt_stream_len == 0u && ack_send_calls == 0u &&
              mqtt_broker_keepalive.misses == 0u &&
              strcmp(payload, "old") == 0,
          "UNSUBACK: read consumes unexpected packet cleanly without PUBACK");
}

static void test_read_controls_then_publish(void)
{
    static const uint8_t stream[] = {
        0xd0, 0, 0xd0, 1, 0, 0x40, 2, 0, 1,
        0x32, 8, 0, 1, 't', 0xab, 0xcd, 'A', 0, 'B',
        0x33, 9, 0, 4, '/', 'w', '2', 'b', 0x12, 0x34, 'X'
    };
    char payload[8] = "old";
    uint8_t i;

    mqtt_reset_session_state();
    mqtt_stream_active = MQTT_STREAM_ACTIVE;
    ack_send_calls = 0;
    set_stream(stream, sizeof(stream));
    for (i = 0; i < 3; ++i) {
        mqtt_broker_keepalive.misses = 1;
        check(spectrum_net_mqtt_read_payload(payload, sizeof(payload)) ==
                  SPECTRUM_NET_READ_TIMEOUT &&
                  mqtt_broker_keepalive.misses == 0 && ack_send_calls == 0 &&
                  net_payload_flags == 0 && strcmp(payload, "old") == 0,
              "read: each control frame counts as activity and yields a timeout");
    }
    check(spectrum_net_mqtt_read_payload(payload, sizeof(payload)) ==
              SPECTRUM_NET_READ_TIMEOUT && net_payload_flags == 0 &&
              ack_send_calls == 1 && last_puback_id == 0xabcd,
          "read: a QoS1 payload containing NUL is discarded and acknowledged");
    check(spectrum_net_mqtt_read_payload(payload, sizeof(payload)) == 0 &&
              strcmp(payload, "X") == 0 && mqtt_stream_len == 0 &&
              net_payload_flags == (SPECTRUM_LINK_PAYLOAD_RETAINED |
                                    SPECTRUM_LINK_PAYLOAD_GAME_ROUTE) &&
              ack_send_calls == 2 && last_puback_id == 0x1234,
          "read: the following PUBLISH keeps its content, route and packet ID");
}

static void test_oversized_packet_does_not_disconnect(void)
{
    uint8_t stream[MQTT_STREAM_MAX];
    uint16_t pos = 0u;

    mqtt_reset_session_state();
    stream[pos++] = 0x30u;
    stream[pos++] = 0xa1u;
    stream[pos++] = 0x01u; /* 161-byte body: above the 160-byte cap. */
    memset(stream + pos, 'X', 161u);
    pos = (uint16_t)(pos + 161u);
    stream[pos++] = 0xd0u;
    stream[pos++] = 0u;
    set_stream(stream, (uint8_t)pos);

    check(mqtt_take_stream_packet() == 0,
          "oversized packet: discards without disconnecting");
    check(mqtt_stream_len == 2u,
          "oversized packet: preserves following packet");
    check(mqtt_take_stream_packet() == 2,
          "oversized packet: accepts the next broker packet");
}

static void test_fragmented_oversized_packet_does_not_desync(void)
{
    uint8_t stream[103u];

    mqtt_reset_session_state();
    mqtt_stream_active = MQTT_STREAM_ACTIVE;
    stream[0u] = 0x30u;
    stream[1u] = 0xa1u;
    stream[2u] = 0x01u;
    memset(stream + 3u, 'X', 100u);
    set_stream(stream, sizeof(stream));
    set_uart(stream, 0u);
    check(mqtt_read_stream_packet() == SPECTRUM_NET_MQTT_READ_TIMEOUT &&
              mqtt_discard_remaining == 61u,
          "fragmented oversized packet: remembers remaining body");

    memset(stream, 'X', 40u);
    set_uart(stream, 40u);
    check(mqtt_read_stream_packet() == SPECTRUM_NET_MQTT_READ_TIMEOUT &&
              mqtt_discard_remaining == 21u,
          "fragmented oversized packet: drains middle fragment");

    set_uart(stream, 0u);
    check(mqtt_read_stream_packet() == SPECTRUM_NET_MQTT_READ_TIMEOUT &&
              mqtt_discard_remaining == 21u,
          "fragmented oversized packet: idle preserves remaining body");

    memset(stream, 'X', 21u);
    stream[21u] = 0xd0u;
    stream[22u] = 0u;
    set_uart(stream, 23u);
    check(mqtt_read_stream_packet() == 2 && mqtt_discard_remaining == 0u &&
              MQTT_STREAM[0u] == 0xd0u && MQTT_STREAM[1u] == 0u,
          "fragmented oversized packet: resumes at exact packet boundary");
}

static void test_large_publish_discard_preserves_following_frames(void)
{
    static const uint16_t lengths[] = { 300u, 16383u };
    static const uint8_t following[] = { 0xd0u, 0u, 0x30u, 4u, 0u, 1u, 'a', 'X' };
    uint8_t chunk[72u];
    uint8_t header[3u];
    uint16_t left;
    uint8_t prefix;
    uint8_t i;

    for (i = 0u; i < 2u; ++i) {
        mqtt_reset_session_state();
        mqtt_stream_active = MQTT_STREAM_ACTIVE;
        ack_send_calls = 0u;
        header[0u] = i == 0u ? 0x33u : 0x31u; /* Retained QoS1, then QoS0. */
        header[1u] = (uint8_t)(0x80u | (lengths[i] & 0x7fu));
        header[2u] = (uint8_t)(lengths[i] >> 7);
        set_stream(header, 2u);
        check(mqtt_take_stream_packet() == 0 && mqtt_discard_remaining == 0u,
              "large PUBLISH: fragmented RemainingLength waits");
        MQTT_STREAM[mqtt_stream_len++] = header[2u];
        MQTT_STREAM[mqtt_stream_len++] = 0u;
        MQTT_STREAM[mqtt_stream_len++] = 1u;
        MQTT_STREAM[mqtt_stream_len++] = 'a';
        prefix = 3u;
        if (i == 0u) {
            MQTT_STREAM[mqtt_stream_len++] = 0x12u;
            MQTT_STREAM[mqtt_stream_len++] = 0x34u;
            prefix = 5u;
        }
        check(mqtt_take_stream_packet() == 0 &&
                  mqtt_discard_remaining == lengths[i] - prefix &&
                  mqtt_stream_len == 0u, "large PUBLISH: tracks the full body");
        memset(chunk, 0, sizeof(chunk));
        chunk[0u] = 0xd0u; /* Packet-like body bytes must stay discarded. */
        left = (uint16_t)(lengths[i] - prefix);
        while (left > 61u) {
            set_uart(chunk, 61u);
            check(mqtt_read_stream_packet() == SPECTRUM_NET_MQTT_READ_TIMEOUT &&
                      mqtt_discard_remaining == left - 61u && mqtt_stream_len == 0u,
                  "large PUBLISH: drains bounded fragments without parsing its body");
            left = (uint16_t)(left - 61u);
        }
        memcpy(chunk + left, following, sizeof(following));
        set_uart(chunk, (uint8_t)(left + sizeof(following)));
        check(mqtt_read_stream_packet() == 2 && mqtt_discard_remaining == 0u &&
                  mqtt_stream_active && MQTT_STREAM[0u] == 0xd0u,
              "large PUBLISH: connection resumes at PINGRESP");
        mqtt_consume_stream_packet(2u);
        check(mqtt_read_stream_packet() == 6 && MQTT_STREAM[0u] == 0x30u &&
                  MQTT_STREAM[5u] == 'X', "large PUBLISH: following PUBLISH survives");
        check(ack_send_calls == 0u, "oversized QoS1 discard does not guess a PUBACK ID");
    }
    mqtt_discard_remaining = 300u;
    mqtt_abort_stream_mode();
    check(mqtt_discard_remaining == 0u, "abort clears oversized discard");
    mqtt_discard_remaining = 300u;
    mqtt_reset_session_state();
    check(mqtt_discard_remaining == 0u, "session reset clears oversized discard");
}

static void test_direct_queued_payloads_skip_overlay(void)
{
    char payload[8];

    direct_rx_head = 2u;
    direct_rx_count = 3u;
    memcpy(DIRECT_RX_SPILL, "ONE", 4u);
    DIRECT_RX_SPILL[SPECTRUM_NET_PAYLOAD_MAX] = 3;
    memcpy(direct_rx_payload, "TWO", 4u);
    direct_rx_link = 1u;
    memcpy(direct_rx_payload2, "THREE", 6u);
    direct_rx_link2 = 2u;
    overlay_exec_calls = 0u;

    check(direct_read_payload(payload, sizeof(payload)) == 3 &&
              strcmp(payload, "ONE") == 0 && direct_rx_head == 0u &&
              direct_rx_count == 2u && overlay_exec_calls == 0u,
          "DIRECT queue: spill head bypasses overlay");
    check(direct_read_payload(payload, 3u) == 1 &&
              strcmp(payload, "TW") == 0 && direct_rx_head == 1u &&
              direct_rx_count == 1u && overlay_exec_calls == 0u,
          "DIRECT queue: resident pop preserves truncation and order");
    check(direct_read_payload(payload, 0u) == 2 &&
              direct_rx_head == 2u && direct_rx_count == 0u &&
              overlay_exec_calls == 0u,
          "DIRECT queue: zero-capacity pop still advances queue");

    direct_rx_head = 0u;
    direct_rx_count = 1u;
    direct_intruder_link = 4u;
    overlay_exec_calls = 0u;
    check(direct_read_payload(payload, sizeof(payload)) ==
              SPECTRUM_NET_READ_TIMEOUT && direct_rx_count == 1u &&
              overlay_exec_calls == 1u,
          "DIRECT queue: pending intruder retains overlay ordering");
    direct_intruder_link = 0xffu;
    direct_rx_count = 0u;
}

static void test_unrepresentable_remaining_length_aborts_stream(void)
{
    static const uint8_t lengths[][2] = {
        { 0x80u, 0x80u }, /* Continuation past the supported two bytes. */
        { 0xffu, 0xffu }  /* Still requires a third RemainingLength byte. */
    };
    static const char topic[] = "netchesszx/v1/NC0000/w2b";
    uint8_t stream[MQTT_STREAM_MAX];
    char payload[SPECTRUM_NET_PAYLOAD_MAX];
    uint8_t i;

    memset(stream, 'X', sizeof(stream));
    stream[0u] = 0x30u;
    stream[3u] = 0u;
    stream[4u] = sizeof(topic) - 1u;
    memcpy(stream + 5u, topic, sizeof(topic) - 1u);
    stream[200u] = 0xd0u; /* Body bytes must never become a PINGRESP. */
    stream[201u] = 0u;
    for (i = 0u; i < 2u; ++i) {
        mqtt_reset_session_state();
        mqtt_stream_active = MQTT_STREAM_ACTIVE;
        ensure_calls = 0u;
        stream[1u] = lengths[i][0u];
        stream[2u] = lengths[i][1u];
        set_stream(stream, sizeof(stream));
        set_uart(stream, 0u);
        check(spectrum_net_mqtt_read_payload(payload, sizeof(payload)) == -2,
              "unrepresentable length: reports link failure");
        check(!mqtt_stream_active && mqtt_stream_len == 0u &&
                  mqtt_discard_remaining == 0u && ensure_calls == 1u,
              "unrepresentable length: clears stream and restores command mode");
    }
    mqtt_stream_active = MQTT_STREAM_ACTIVE;
    stream[0u] = 0x90u; /* Oversized SUBACK is not ignorable application data. */
    stream[1u] = 0xacu;
    stream[2u] = 0x02u;
    set_stream(stream, 3u);
    check(mqtt_take_stream_packet() == -2 && !mqtt_stream_active,
          "oversized control packet aborts instead of being silently discarded");
}

static void test_stream_entry_failure_restores_command_mode(void)
{
    at_ok = 0u;
    send_ok = 1u;
    prompt_ok = 1u;
    ensure_calls = 0u;
    mqtt_stream_active = 1u;
    mqtt_stream_len = 7u;
    mqtt_discard_remaining = 300u;

    check(!mqtt_enter_stream_mode(), "entry failure: reports failure");
    check(ensure_calls == 1u, "entry failure: restores command mode");
    check(!mqtt_stream_active && mqtt_stream_len == 0u && mqtt_discard_remaining == 0u,
          "entry failure: clears software stream state");

    at_ok = 1u;
    send_ok = 0u;
    ensure_calls = 0u;
    check(!mqtt_enter_stream_mode(), "send failure: reports failure");
    check(ensure_calls == 1u, "send failure: restores command mode");

    send_ok = 1u;
    prompt_ok = 0u;
    ensure_calls = 0u;
    check(!mqtt_enter_stream_mode(), "prompt failure: reports failure");
    check(ensure_calls == 1u, "prompt failure: restores command mode");

    prompt_ok = 1u;
    ensure_calls = 0u;
    check(mqtt_enter_stream_mode(), "entry success: enters stream mode");
    check(ensure_calls == 0u && mqtt_stream_active,
          "entry success: leaves command recovery idle");
}

static void test_connack_wait_break_peeks_without_consuming(void)
{
    static const uint8_t partial[] = { 0x20u };   /* CONNACK header only */

    mqtt_reset_session_state();
    mqtt_stream_active = MQTT_STREAM_ACTIVE;
    set_uart(partial, sizeof(partial));
    spectrum_input_pending_event = 0x8au;
    plain_frames = 0u;
    check(!mqtt_wait_packet_ovl(SPECTRUM_MQTT_CONNACK) &&
              uart_pos == 0u && plain_frames == 0u,
          "CONNACK wait: BREAK aborts the wait");
    check(spectrum_input_pending_event == 0x8au,
          "CONNACK wait: BREAK stays queued for the caller");
    spectrum_input_pending_event = 0u;
}

static void test_three_publish_packets_survive_suback_wait(void)
{
    static const char *const topics[] = {
        "netchesszx/v1/NC0000/w2b",
        "netchesszx/v1/NC0000/ack_w",
        "netchesszx/v1/NC0000/b2w"
    };
    static const char *const payloads[] = { "ONE", "TWO", "THREE" };
    const uint8_t *ack = mqtt_packet_ovl;
    char payload[SPECTRUM_NET_PAYLOAD_MAX];
    uint8_t expected_flags;
    uint8_t i;
    uint8_t len;
    uint8_t pos = 0u;

    mqtt_reset_session_state();
    for (i = 0u; i < 3u; ++i) {
        len = spectrum_mqtt_publish(MQTT_STREAM + pos,
                                    (uint8_t)(MQTT_STREAM_MAX - pos),
                                    (uint16_t)(i + 1u),
                                    topics[i], payloads[i],
                                    (uint8_t)(i == 0u));
        check(len != 0u, "publish queue: fixture packet built");
        pos = (uint8_t)(pos + len);
    }
    MQTT_STREAM[pos++] = 0x90u;
    MQTT_STREAM[pos++] = 0x03u;
    MQTT_STREAM[pos++] = 0u;
    MQTT_STREAM[pos++] = 4u;
    MQTT_STREAM[pos++] = 0u;
    mqtt_stream_len = pos;
    mqtt_stream_active = 1u;

    check(mqtt_wait_packet_ovl(SPECTRUM_MQTT_SUBACK),
          "publish queue: third publish does not abort SUBACK wait");
    check(ack[2u] == 0u && ack[3u] == 4u && mqtt_payload_count == 3u,
          "publish queue: all three payloads retained");

    for (i = 0u; i < 3u; ++i) {
        check(spectrum_net_mqtt_read_payload(payload, sizeof(payload)) == 0 &&
                  strcmp(payload, payloads[i]) == 0,
              "publish queue: payload order preserved");
        expected_flags = (uint8_t)(
            (i == 0u ? SPECTRUM_LINK_PAYLOAD_RETAINED : 0u) |
            (i != 1u ? SPECTRUM_LINK_PAYLOAD_GAME_ROUTE : 0u));
        check(spectrum_net_payload_flags() == expected_flags,
              "publish queue: route and retained flags preserved");
    }
}

static void test_puback_send_failure_aborts_suback_wait(void)
{
    mqtt_reset_session_state();
    mqtt_stream_len = spectrum_mqtt_publish(MQTT_STREAM, MQTT_STREAM_MAX, 1u,
                                            "netchesszx/v1/NC0000/w2b", "X", 0u);
    check(mqtt_stream_len == 31u, "PUBACK failure: short QoS1 packet built");
    mqtt_stream_active = MQTT_STREAM_ACTIVE;
    ensure_calls = 0u;
    fail_ack_send = 1u;
    check(!mqtt_wait_packet_ovl(SPECTRUM_MQTT_SUBACK),
          "PUBACK failure: fails SUBACK wait");
    fail_ack_send = 0u;
    check(ensure_calls == 1u && !mqtt_stream_active && mqtt_stream_len == 0u &&
              mqtt_payload_count == 0u && mqtt_payload_head == 0u,
          "PUBACK failure: abort clears stream and payload queue");
}

static void test_mqtt_cancel_clears_queue_before_direct(void)
{
    uint8_t len;

    mqtt_reset_session_state();
    len = spectrum_mqtt_publish(MQTT_STREAM, MQTT_STREAM_MAX, 1u,
                                "netchesszx/v1/NC0000/meta", "H W 77", 1u);
    check(len != 0u, "F4 cancel: retained H W 77 packet built");
    mqtt_stream_len = len;
    mqtt_stream_active = MQTT_STREAM_ACTIVE;
    /* Break out after the retained PUBLISH has been queued while awaiting SUBACK. */
    check(!mqtt_wait_packet_ovl(SPECTRUM_MQTT_SUBACK),
          "F4 cancel: SUBACK wait ends without SUBACK");
    check(mqtt_payload_count == 1u, "F4 cancel: retained PUBLISH entered queue");
    mqtt_abort_stream_mode();
    check(!mqtt_stream_active && mqtt_stream_len == 0u &&
              mqtt_payload_count == 0u && mqtt_payload_head == 0u,
          "F4 cancel: abort clears queued MQTT payloads before DIRECT");
}

static void test_suback_wait_control_dispatch(void)
{
    static const uint8_t controls[][4] = {
        { 0xd0u, 0u, 0u, 0u },
        { 0x40u, 2u, 0u, 1u },
        { 0xd0u, 1u, 0u, 0u },
        { 0x20u, 2u, 0u, 0u }
    };
    static const uint8_t lengths[] = { 2u, 4u, 3u, 4u };
    static const uint8_t suback[] = { 0x90u, 3u, 0u, 4u, 0u };
    uint8_t i;

    for (i = 0u; i < sizeof(lengths); ++i) {
        mqtt_reset_session_state();
        set_stream(controls[i], lengths[i]);
        memcpy(MQTT_STREAM + mqtt_stream_len, suback, sizeof(suback));
        mqtt_stream_len = (uint8_t)(mqtt_stream_len + sizeof(suback));
        mqtt_stream_active = MQTT_STREAM_ACTIVE;
        check(mqtt_wait_packet_ovl(SPECTRUM_MQTT_SUBACK) == (i < 2u),
              "SUBACK dispatch: accepts only PUBACK and two-byte PINGRESP");
        if (i < 2u) {
            check(!mqtt_stream_len &&
                      memcmp(mqtt_packet_ovl, suback, sizeof(suback)) == 0,
                  "SUBACK dispatch: hands off wanted packet after control");
        } else {
            check(mqtt_stream_len == lengths[i] + sizeof(suback) &&
                      memcmp(MQTT_STREAM, controls[i], lengths[i]) == 0,
                  "SUBACK dispatch: rejected packet remains unconsumed");
        }
    }
}

static void test_full_publish_queue_does_not_consume_packet(void)
{
    uint8_t len;

    mqtt_reset_session_state();
    len = spectrum_mqtt_publish(MQTT_STREAM, MQTT_STREAM_MAX, 1u,
                                "netchesszx/v1/NC0000/w2b", "X", 0u);
    check(len != 0u, "full queue: QoS1 packet built");
    mqtt_stream_len = len;
    mqtt_stream_active = MQTT_STREAM_ACTIVE;
    mqtt_payload_count = MQTT_PAYLOAD_QUEUE_COUNT;
    ack_send_calls = 0u;
    check(!mqtt_wait_packet_ovl(SPECTRUM_MQTT_SUBACK) &&
              mqtt_stream_len == len && MQTT_STREAM[0u] == 0x32u &&
              mqtt_payload_count == MQTT_PAYLOAD_QUEUE_COUNT && !ack_send_calls,
          "full queue: wait fails without consuming or acknowledging PUBLISH");
}

static void test_binary_rx_during_transparent_tx(void)
{
    static const uint8_t outgoing[] = {
        0x30u, 9u, 0u, 1u, 't', 0u, 0x80u, 0xffu, '\r', '\n', '>'
    };
    static const uint8_t incoming[] = {
        0xd0u, 0u,
        0x32u, 8u, 0u, 1u, 't', 0x80u, 0xffu, 'A', 0u, 'B',
        0x32u, 7u, 0u, 1u, 't', 0xabu, 0xcdu, 'O', 'N',
        0x30u, 6u, 0u, 1u, 't', 'T', 'W', 'O'
    };
    char payload[8] = "old";

    mqtt_reset_session_state();
    mqtt_stream_active = MQTT_STREAM_ACTIVE;
    set_uart(incoming, 0u);
    tx_incoming = incoming;
    tx_incoming_len = sizeof(incoming);
    captured_tx_len = 0u;
    captured_tx_calls = 0u;
    tx_fail_after = 0xffu;
    capture_tx = 1u;
    check(mqtt_send_raw_packet(outgoing, sizeof(outgoing)) &&
              captured_tx_calls == 1u && captured_tx_len == sizeof(outgoing) &&
              memcmp(captured_tx, outgoing, sizeof(outgoing)) == 0,
          "duplex MQTT: transparent TX preserves every binary byte once");
    capture_tx = 0u;
    check(uart_len == sizeof(incoming) && mqtt_read_stream_packet() == 2 &&
              uart_pos == sizeof(incoming) && mqtt_stream_len == sizeof(incoming) &&
              memcmp(MQTT_STREAM, incoming, sizeof(incoming)) == 0,
          "duplex MQTT: broker bytes arriving during TX retain binary content and order");
    mqtt_consume_stream_packet(2u);
    ack_send_calls = 0u;
    check(spectrum_net_mqtt_read_payload(payload, sizeof(payload)) ==
              SPECTRUM_NET_READ_TIMEOUT &&
              ack_send_calls == 1u && last_puback_id == 0x80ffu,
          "duplex MQTT: binary NUL payload is rejected with its exact PUBACK ID");
    check(spectrum_net_mqtt_read_payload(payload, sizeof(payload)) == 0 &&
              strcmp(payload, "ON") == 0 && ack_send_calls == 2u &&
              last_puback_id == 0xabcdu,
          "duplex MQTT: first valid PUBLISH follows the discarded binary packet");
    check(spectrum_net_mqtt_read_payload(payload, sizeof(payload)) == 0 &&
              strcmp(payload, "TWO") == 0 && mqtt_stream_len == 0u,
          "duplex MQTT: second valid PUBLISH stays ordered");

    mqtt_reset_session_state();
    mqtt_stream_active = MQTT_STREAM_ACTIVE;
    set_uart(incoming, 0u);
    ensure_calls = 0u;
    captured_tx_len = 0u;
    captured_tx_calls = 0u;
    tx_fail_after = 6u;
    capture_tx = 1u;
    check(!mqtt_send_raw_packet(outgoing, sizeof(outgoing)) &&
              captured_tx_calls == 1u && captured_tx_len == tx_fail_after &&
              memcmp(captured_tx, outgoing, tx_fail_after) == 0,
          "duplex MQTT: partial TX failure preserves exactly the accepted binary prefix");
    check(ensure_calls == 1u && !mqtt_stream_active && mqtt_stream_len == 0u,
          "duplex MQTT: partial failure restores command mode once");
    check(!mqtt_send_raw_packet(outgoing, sizeof(outgoing)) &&
              captured_tx_calls == 1u && captured_tx_len == tx_fail_after &&
              ensure_calls == 1u,
          "duplex MQTT: inactive stream cannot replay an accepted prefix");
    capture_tx = 0u;
    set_uart(incoming, 0u);
}

static void test_closed_stream_reports_link_loss(void)
{
    char payload[8] = "old";

    mqtt_reset_session_state();
    set_uart(NULL, 0u);
    ack_send_calls = 0u;
    check(mqtt_read_stream_packet() == -2,
          "closed stream: raw read reports link loss without waiting");
    check(spectrum_net_mqtt_read_payload(payload, sizeof(payload)) == -2 &&
              strcmp(payload, "old") == 0 && ack_send_calls == 0u,
          "closed stream: payload read reports link loss without keepalive");

    mqtt_stream_active = MQTT_STREAM_ACTIVE;
    mqtt_stream_len = 0u;
    check(mqtt_read_stream_packet() == SPECTRUM_NET_MQTT_READ_TIMEOUT &&
              mqtt_stream_active == MQTT_STREAM_ACTIVE,
          "empty active stream: stays timeout rather than false disconnect");
}

#ifdef NETCHESSZX_NEXT
static void test_next_mqtt_flow_reconnect(void)
{
    unsigned calls = ensure_calls;

    at_ok = 1u;
    strcpy(last_ip, "192.168.1.2");
    flow_supported = 0u;
    flow_enable_calls = flow_disable_calls = flow_config_calls = flow_probe_calls = 0u;
    check(radio_warm_up_ovl(), "MQTT warm-up: unknown board keeps flow disabled");
    check(ensure_calls == calls + 1u && flow_disable_calls == 1u &&
              !flow_enable_calls && !flow_config_calls && !flow_probe_calls,
          "MQTT warm-up: unknown board skips ESP flow commands");
    flow_supported = 1u;
    check(radio_warm_up_ovl() && radio_warm_up_ovl(),
          "MQTT reconnect: command-mode recovery negotiates flow each time");
    check(ensure_calls == calls + 3u && flow_disable_calls == 3u &&
              flow_config_calls == 2u && flow_enable_calls == 2u && flow_probe_calls == 2u,
          "MQTT reconnect: every recovery restores and verifies RTS/CTS");
    flow_supported = 0u;
}

static void test_next_mqtt_tx_budget(void)
{
    static const uint8_t packet[] = {0xc0u, 0u};
    unsigned calls = uart_tx_begin_calls;

    mqtt_stream_active = MQTT_STREAM_ACTIVE;
    fail_ack_send = 0u;
    check(mqtt_send_raw_packet(packet, sizeof(packet)) &&
              uart_tx_begin_calls == calls + 1u,
          "MQTT TX: each transparent packet begins exactly one TX budget");
    fail_ack_send = 1u;
    check(!mqtt_send_raw_packet(packet, sizeof(packet)) &&
              uart_tx_begin_calls == calls + 2u && !mqtt_stream_active,
          "MQTT TX: failed packet gets one budget and aborts the stream");
    fail_ack_send = 0u;
}

static void test_uart_discontinuity(void)
{
    char payload[32] = "old";
    static const uint8_t reply[] = {0xd0u, 0u};
    mqtt_reset_session_state();
    mqtt_stream_active = 1u;
    uart_data = reply;
    uart_len = sizeof(reply);
    uart_pos = 0u;
    inject_uart_fault = 4u;
    check(mqtt_read_stream_packet() == -2, "RX error during drain rejects packet");
    inject_uart_fault = 0u;
    mqtt_payload_count = 1u;
    check(spectrum_net_mqtt_read_payload(payload, sizeof(payload)) == -2,
          "RX error rejects queued payload");
    uart_fault = 0u;
    inject_uart_fault = 0x40u;
    uart_flush_frames = 0u;
    direct_rx_count = 0u;
    direct_ipd_remaining = 7u;
    direct_ipd_accept = 1u;
    direct_rx_payload_len = 3u;
    direct_peer_valid = 1u;
    line_reset_calls = 0u;
    check(direct_read_payload(payload, sizeof(payload)) ==
              SPECTRUM_NET_READ_TIMEOUT && payload[0] == 0,
          "DIRECT RX fault resyncs as a read timeout");
    check(uart_flush_frames == 1u && direct_ipd_remaining == 0u &&
              direct_ipd_accept == 0u && direct_rx_payload_len == 0u &&
              line_reset_calls == 1u && direct_peer_valid == 1u,
          "DIRECT RX fault drops only the in-flight line");
    inject_uart_fault = uart_fault = 0u;
    direct_peer_valid = 0u;
    mqtt_reset_session_state();
}

static void test_next_rx_fault_keeps_queued_lines(void)
{
    char payload[8];

    memcpy(direct_rx_payload, "ONE", 4u);
    direct_rx_link = 1u;
    direct_rx_head = 0u;
    direct_rx_count = 1u;
    direct_intruder_link = 0xffu;
    uart_flush_frames = 0u;
    uart_fault = 4u;
    check(direct_read_payload(payload, sizeof(payload)) == 1 &&
              strcmp(payload, "ONE") == 0 && uart_flush_frames == 1u,
          "DIRECT RX fault keeps complete queued lines");
    inject_uart_fault = uart_fault = 0u;
    direct_peer_valid = 0u;
}

static void test_next_overlay_line_after_rx_fault_is_dropped(void)
{
    char payload[8];

    direct_rx_count = 0u;
    direct_ipd_remaining = 5u;
    overlay_read_line = "SPLICED";
    overlay_read_payload = payload;
    overlay_read_link = 1u;
    uart_fault = 0u;
    inject_uart_fault = 4u;
    uart_flush_frames = 0u;
    check(direct_read_payload(payload, sizeof(payload)) ==
              SPECTRUM_NET_READ_TIMEOUT && payload[0] == '\0',
          "DIRECT RX fault during the overlay drops its line");
    check(uart_fault == 0u && uart_flush_frames == 1u &&
              direct_rx_count == 0u && direct_ipd_remaining == 0u,
          "DIRECT RX fault during the overlay resyncs to a clean latch");
    inject_uart_fault = uart_fault = 0u;
    overlay_read_line = NULL;
}

static void test_next_overlay_rx_fault_drops_untrusted_queue(void)
{
    char payload[8];

    direct_rx_count = 0u;
    direct_ipd_remaining = 0u;
    overlay_read_line = "GOOD";
    overlay_read_payload = payload;
    overlay_read_link = 1u;
    overlay_queue_spliced_line = 1u;
    uart_fault = 0u;
    inject_uart_fault = 4u;
    check(direct_read_payload(payload, sizeof(payload)) ==
              SPECTRUM_NET_READ_TIMEOUT && payload[0] == '\0' &&
              direct_rx_count == 0u,
          "DIRECT overlay RX fault discards every potentially spliced line");
    overlay_queue_spliced_line = 0u;
    inject_uart_fault = 0u;
    overlay_read_line = NULL;
    check(direct_read_payload(payload, sizeof(payload)) ==
              SPECTRUM_NET_READ_TIMEOUT && payload[0] == '\0',
          "DIRECT next poll cannot deliver a line queued across an RX gap");
}

static void test_next_rx_fault_resyncs_before_overlay(void)
{
    char payload[8];

    direct_rx_count = 0u;
    direct_ipd_remaining = 5u;
    overlay_read_line = "MOVE";
    overlay_read_payload = payload;
    overlay_read_link = 1u;
    uart_fault = 4u;
    inject_uart_fault = 0u;
    uart_flush_frames = 0u;
    check(direct_read_payload(payload, sizeof(payload)) == 1 &&
              strcmp(payload, "MOVE") == 0,
          "DIRECT pending RX fault still reads the next line");
    check(overlay_saw_ipd == 0u && overlay_saw_fault == 0u &&
              uart_flush_frames == 1u,
          "DIRECT pending RX fault resyncs before the overlay frames");
    inject_uart_fault = uart_fault = 0u;
    overlay_read_line = NULL;
}

static void test_next_send_resyncs_rx_fault(void)
{
    uart_fault = 4u;
    inject_uart_fault = 0u;
    uart_flush_frames = 0u;
    overlay_exec_calls = 0u;
    (void)direct_send_text("X");
    check(uart_flush_frames == 1u && overlay_exec_calls == 1u,
          "DIRECT send resyncs a pending RX fault before the overlay");
    uart_fault = 0u;
    inject_uart_fault = uart_fault = 0u;
    direct_peer_valid = 0u;
}

static void test_next_wait_connect_rx_fault_fails_link(void)
{
    overlay_exec_result = 0u;
    inject_uart_fault = 4u;
    check(spectrum_net_wait_pc_connect() == SPECTRUM_LINK_FAILED,
          "WAIT: idle batch with an RX fault fails the listen");
    inject_uart_fault = uart_fault = 0u;
    check(spectrum_net_wait_pc_connect() == 0u,
          "WAIT: idle batch without an RX fault keeps waiting");
    overlay_exec_result = 1u;
    inject_uart_fault = 4u;
    check(spectrum_net_wait_pc_connect() == 1u,
          "WAIT: a connected peer survives a pending RX fault");
    inject_uart_fault = uart_fault = 0u;
    overlay_exec_result = 0u;
}
#endif

int main(void)
{
    direct_rx_count = direct_rx_head = direct_rx_payload_len = 2u;
    direct_ipd_remaining = 5u;
    direct_ipd_accept = direct_ipd_link = direct_link_closed = direct_peer_valid = 1u;
    direct_intruder_link = 3u;
    line_buf[0] = 'x';
    spectrum_net_start_uart();
    check(uart_init_calls == 1u && uart_flush_frames == 25u &&
          line_reset_calls == 1u && line_buf[0] == '\0' &&
          direct_rx_count == 0u && direct_rx_head == 0u &&
          direct_rx_payload_len == 0u && direct_ipd_remaining == 0u &&
          direct_ipd_accept == 0u && direct_ipd_link == 0u &&
          direct_link_closed == 0u && direct_peer_valid == 0u &&
          direct_intruder_link == 0xffu, "UART startup resets all receive state once");
    test_garbage_compacts_once_to_packet();
    test_garbage_keeps_fragment_start();
    test_unsuback_framing_and_consume();
    test_read_controls_then_publish();
    test_oversized_packet_does_not_disconnect();
    test_fragmented_oversized_packet_does_not_desync();
    test_large_publish_discard_preserves_following_frames();
    test_unrepresentable_remaining_length_aborts_stream();
    test_stream_entry_failure_restores_command_mode();
    test_three_publish_packets_survive_suback_wait();
    test_connack_wait_break_peeks_without_consuming();
    test_puback_send_failure_aborts_suback_wait();
    test_mqtt_cancel_clears_queue_before_direct();
    test_suback_wait_control_dispatch();
    test_full_publish_queue_does_not_consume_packet();
    test_binary_rx_during_transparent_tx();
    test_direct_queued_payloads_skip_overlay();
    test_closed_stream_reports_link_loss();
#ifdef NETCHESSZX_NEXT
    test_next_mqtt_flow_reconnect();
    test_next_mqtt_tx_budget();
    test_uart_discontinuity();
    test_next_rx_fault_keeps_queued_lines();
    test_next_overlay_line_after_rx_fault_is_dropped();
    test_next_overlay_rx_fault_drops_untrusted_queue();
    test_next_rx_fault_resyncs_before_overlay();
    test_next_send_resyncs_rx_fault();
    test_next_wait_connect_rx_fault_fails_link();
#endif

    if (failures != 0) {
        printf("%d MQTT stream tests failed\n", failures);
        return 1;
    }
    puts("MQTT stream tests passed");
    return 0;
}
