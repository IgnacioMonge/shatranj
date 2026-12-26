#include "common/savegame/savegame_format.h"
#include "spectrum/config/session.h"
#include "spectrum/session/mqtt_wire.h"
#include "spectrum/session/poll.h"
#include "spectrum/session/state.h"
#include "spectrum/transport/link.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#ifdef NETCHESSZX_SPECTRANEXT
uint8_t net_uart_direct_idle_ticks =
    NETCHESSZX_SESSION_DIRECT_3S_POLLS_AT(NETCHESSZX_SESSION_FRAME_HZ);
#endif

static int16_t stub_read_result;
static const char *stub_payload;
static uint8_t stub_payload_flags;
static uint8_t stub_background_drain_count;
static uint8_t stub_partial_copy;
static uint8_t stub_send_ping_count;
static uint8_t stub_send_ping_ok = 1u;
static uint8_t stub_send_ack_ping_count;
static uint8_t stub_send_ack_ping_ok = 1u;
static uint8_t stub_publish_offline_count;
static uint8_t stub_publish_offline_ok = 1u;
static uint8_t stub_publish_offline_route;

static void require_u8(const char *label, uint8_t got, uint8_t want);
static void seed_ping(netchesszx_session_ping_t *ping, uint8_t misses);

static void reset_stubs(void)
{
    stub_read_result = SPECTRUM_LINK_READ_TIMEOUT;
    stub_payload = "";
    stub_payload_flags = 0u;
    stub_background_drain_count = 0u;
    stub_partial_copy = 0u;
    stub_send_ping_count = 0u;
    stub_send_ping_ok = 1u;
    stub_send_ack_ping_count = 0u;
    stub_send_ack_ping_ok = 1u;
    stub_publish_offline_count = 0u;
    stub_publish_offline_ok = 1u;
    stub_publish_offline_route = 0xffu;
}

int16_t spectrum_net_read_payload(char *payload, uint8_t payload_cap)
{
    if (stub_read_result >= 0 && payload_cap != 0u) {
        if (stub_partial_copy) {
            size_t len = strlen(stub_payload);

            if (len > payload_cap) {
                len = payload_cap;
            }
            memcpy(payload, stub_payload, len);
        } else {
            strncpy(payload, stub_payload, (size_t)payload_cap - 1u);
            payload[payload_cap - 1u] = '\0';
        }
    }
    return stub_read_result;
}

void spectrum_net_background_drain(void)
{
    ++stub_background_drain_count;
}

void spectrum_net_background_drain_clock(void)
{
    ++stub_background_drain_count;
}

uint8_t spectrum_net_payload_flags(void)
{
    return stub_payload_flags;
}

uint8_t netchesszx_session_send_ping(void)
{
    ++stub_send_ping_count;
    return stub_send_ping_ok;
}

uint8_t netchesszx_session_send_ack_ping(void)
{
    ++stub_send_ack_ping_count;
    return stub_send_ack_ping_ok;
}

uint8_t netchesszx_session_mqtt_publish_offline(uint8_t route)
{
    stub_publish_offline_route = route;
    ++stub_publish_offline_count;
    return stub_publish_offline_ok;
}

static void check_mqtt_failed_ping_cleans_own_presence(uint8_t role)
{
    char payload[SPECTRUM_LINK_PAYLOAD_MAX];
    netchesszx_session_ping_t ping;
    netchesszx_session_poll_result_t out;

    reset_stubs();
    netchesszx_session_configure(role, NETCHESSZX_TRANSPORT_MQTT,
                                 NETCHESSZX_COLOR_WHITE);
    netchesszx_session_peer_mark_ready();
    netchesszx_session_ping_reset(&ping);
    ping.idle_ticks = (uint8_t)(NETCHESSZX_SESSION_MQTT_4_8S_POLLS - 1u);
    stub_send_ping_ok = 0u;

    require_u8("failed mqtt ping disconnect", netchesszx_session_poll(
                   &ping, payload, sizeof(payload), &out),
               NETCHESSZX_SESSION_POLL_DISCONNECTED);
    require_u8("failed mqtt ping send", stub_send_ping_count, 1u);
    require_u8("failed mqtt ping offline cleanup",
               stub_publish_offline_count, 1u);
    require_u8("failed mqtt ping offline route",
               stub_publish_offline_route,
               NETCHESSZX_SESSION_ROUTE_PRESENCE);
}

static void test_mqtt_failed_ping_cleans_own_presence(void)
{
    check_mqtt_failed_ping_cleans_own_presence(NETCHESSZX_SESSION_ROLE_JOIN);
    check_mqtt_failed_ping_cleans_own_presence(NETCHESSZX_SESSION_ROLE_HOST);
}

static void require_u8(const char *label, uint8_t got, uint8_t want)
{
    if (got != want) {
        fprintf(stderr, "%s: got %u want %u\n", label, got, want);
        exit(1);
    }
}

static void test_move_event_defers_liveness(void)
{
    char payload[SPECTRUM_LINK_PAYLOAD_MAX];
    netchesszx_session_ping_t ping;
    netchesszx_session_poll_result_t out;

    reset_stubs();
    netchesszx_session_configure(NETCHESSZX_SESSION_ROLE_HOST,
                                 NETCHESSZX_TRANSPORT_DIRECT,
                                 NETCHESSZX_COLOR_WHITE);
    netchesszx_session_ping_reset(&ping);
    ping.idle_ticks = 42u;
    ping.misses = 3u;
    stub_read_result = 0;
    stub_payload = "MOVE 1 e2e4";

    require_u8("poll event",
               netchesszx_session_poll(&ping, payload, sizeof(payload), &out),
               NETCHESSZX_SESSION_POLL_EVENT);
    require_u8("event tag", (uint8_t)out.event, NETCHESSZX_SESSION_EVENT_MOVE);
    require_u8("retained", out.retained, 0u);
    require_u8("background drain", stub_background_drain_count, 1u);
    require_u8("direct move idle deferred", ping.idle_ticks, 42u);
    require_u8("direct move misses deferred", ping.misses, 3u);
}

static void test_retained_side_effect_event_ignored(void)
{
    char payload[SPECTRUM_LINK_PAYLOAD_MAX];
    netchesszx_session_ping_t ping;
    netchesszx_session_poll_result_t out;

    reset_stubs();
    netchesszx_session_configure(NETCHESSZX_SESSION_ROLE_HOST,
                                 NETCHESSZX_TRANSPORT_MQTT,
                                 NETCHESSZX_COLOR_WHITE);
    netchesszx_session_ping_reset(&ping);
    stub_read_result = 0;
    stub_payload = "MOVE 1 e2e4";
    stub_payload_flags = SPECTRUM_LINK_PAYLOAD_RETAINED;

    require_u8("retained poll",
               netchesszx_session_poll(&ping, payload, sizeof(payload), &out),
               NETCHESSZX_SESSION_POLL_NONE);
    require_u8("retained ignored event",
               (uint8_t)out.event,
               NETCHESSZX_SESSION_EVENT_UNKNOWN);
}

static void test_short_restore_frame_does_not_use_stale_tail(void)
{
    char payload[SPECTRUM_LINK_PAYLOAD_MAX];
    netchesszx_session_ping_t ping;
    netchesszx_session_poll_result_t out;
    uint8_t i;

    reset_stubs();
    netchesszx_session_configure(NETCHESSZX_SESSION_ROLE_HOST,
                                 NETCHESSZX_TRANSPORT_DIRECT,
                                 NETCHESSZX_COLOR_WHITE);
    netchesszx_session_ping_reset(&ping);
    stub_read_result = 0;
    stub_payload = "RS00 ";
    stub_partial_copy = 1u;
    for (i = 0u; i < sizeof(payload); ++i) {
        payload[i] = 'A';
    }
    payload[NETCHESSZX_SAVE_RESTORE_FRAME_MAX] = '\0';

    require_u8("short restore poll",
               netchesszx_session_poll(&ping, payload, sizeof(payload), &out),
               NETCHESSZX_SESSION_POLL_EVENT);
    require_u8("short restore event",
               (uint8_t)out.event,
               NETCHESSZX_SESSION_EVENT_UNKNOWN);
}

static void test_direct_guest_timeout_sends_ping(void)
{
    char payload[SPECTRUM_LINK_PAYLOAD_MAX];
    netchesszx_session_ping_t ping;
    netchesszx_session_poll_result_t out;
    uint8_t i;

    reset_stubs();
    netchesszx_session_configure(NETCHESSZX_SESSION_ROLE_JOIN,
                                 NETCHESSZX_TRANSPORT_DIRECT,
                                 NETCHESSZX_COLOR_WHITE);
    netchesszx_session_ping_reset(&ping);
    stub_read_result = SPECTRUM_LINK_READ_TIMEOUT;

    /* DIRECT guest owns keepalive PING. */
    for (i = 0u; i < NETCHESSZX_SESSION_DIRECT_3S_POLLS; ++i) {
        require_u8("timeout poll",
                   netchesszx_session_poll(&ping, payload, sizeof(payload), &out),
                   NETCHESSZX_SESSION_POLL_NONE);
    }
    require_u8("send ping count", stub_send_ping_count, 1u);
}

static void test_direct_failed_ping_disconnects(void)
{
    char payload[SPECTRUM_LINK_PAYLOAD_MAX];
    netchesszx_session_ping_t ping;
    netchesszx_session_poll_result_t out;
    uint16_t i;

    reset_stubs();
    netchesszx_session_configure(NETCHESSZX_SESSION_ROLE_JOIN,
                                 NETCHESSZX_TRANSPORT_DIRECT,
                                 NETCHESSZX_COLOR_WHITE);
    netchesszx_session_ping_reset(&ping);
    stub_read_result = SPECTRUM_LINK_READ_TIMEOUT;
    stub_send_ping_ok = 0u;

    for (i = 0u; i < (uint16_t)(NETCHESSZX_SESSION_DIRECT_3S_POLLS -
                                 1u); ++i) {
        require_u8("failed ping timeout poll",
                   netchesszx_session_poll(&ping, payload, sizeof(payload), &out),
                   NETCHESSZX_SESSION_POLL_NONE);
    }
    require_u8("failed ping disconnect",
               netchesszx_session_poll(&ping, payload, sizeof(payload), &out),
               NETCHESSZX_SESSION_POLL_DISCONNECTED);
    require_u8("failed ping count", stub_send_ping_count, 1u);
    require_u8("failed ping not counted as sent", ping.misses, 0u);
    require_u8("failed ping not pending", ping.direct_pending, 0u);
}


static void test_direct_host_timeout_is_passive(void)
{
    char payload[SPECTRUM_LINK_PAYLOAD_MAX];
    netchesszx_session_ping_t ping;
    netchesszx_session_poll_result_t out;
    uint16_t i;

    reset_stubs();
    netchesszx_session_configure(NETCHESSZX_SESSION_ROLE_HOST,
                                 NETCHESSZX_TRANSPORT_DIRECT,
                                 NETCHESSZX_COLOR_WHITE);
    netchesszx_session_ping_reset(&ping);
    stub_read_result = SPECTRUM_LINK_READ_TIMEOUT;

    /* Three missed 3-window waits: 27 seconds at 50 Hz. */
    for (i = 0u; i < (uint16_t)(NETCHESSZX_SESSION_DIRECT_3S_POLLS *
                                 9u - 1u); ++i) {
        require_u8("passive host timeout poll",
                   netchesszx_session_poll(&ping, payload, sizeof(payload), &out),
                   NETCHESSZX_SESSION_POLL_NONE);
    }
    require_u8("passive host sends no ping", stub_send_ping_count, 0u);
    require_u8("passive host lost",
               netchesszx_session_poll(&ping, payload, sizeof(payload), &out),
               NETCHESSZX_SESSION_POLL_DISCONNECTED);
}

static void test_mqtt_waiting_peer_does_not_run_liveness(void)
{
    char payload[SPECTRUM_LINK_PAYLOAD_MAX];
    netchesszx_session_ping_t ping;
    netchesszx_session_poll_result_t out;
    uint16_t i;

    reset_stubs();
    netchesszx_session_configure(NETCHESSZX_SESSION_ROLE_HOST,
                                 NETCHESSZX_TRANSPORT_MQTT,
                                 NETCHESSZX_COLOR_WHITE);
    netchesszx_session_peer_reset();
    netchesszx_session_ping_reset(&ping);
    stub_read_result = SPECTRUM_LINK_READ_TIMEOUT;
    /* Only peer PING is suppressed here; broker PINGREQ is transport-owned. */

    for (i = 0u; i < 720u; ++i) {
        require_u8("waiting peer timeout poll",
                   netchesszx_session_poll(&ping, payload, sizeof(payload), &out),
                   NETCHESSZX_SESSION_POLL_NONE);
    }
    require_u8("waiting peer sends no ping", stub_send_ping_count, 0u);
    require_u8("waiting peer idle unchanged", ping.idle_ticks, 0u);
    require_u8("waiting peer misses unchanged", ping.misses, 0u);

    netchesszx_session_peer_mark_ready();
    for (i = 0u; i < NETCHESSZX_SESSION_MQTT_4_8S_POLLS; ++i) {
        require_u8("ready peer timeout poll",
                   netchesszx_session_poll(&ping, payload, sizeof(payload), &out),
                   NETCHESSZX_SESSION_POLL_NONE);
    }
    require_u8("ready peer sends ping", stub_send_ping_count, 1u);
}

static void test_mqtt_broker_activity_does_not_mask_peer_loss(void)
{
    char payload[SPECTRUM_LINK_PAYLOAD_MAX];
    netchesszx_session_ping_t ping;
    netchesszx_session_poll_result_t out;

    /* A broker PINGRESP is consumed as a transport timeout: it proves the
       broker is alive, not the peer, and must not reset the session miss
       counter. At the limit, the next idle tick declares the peer lost. */
    reset_stubs();
    netchesszx_session_configure(NETCHESSZX_SESSION_ROLE_HOST,
                                 NETCHESSZX_TRANSPORT_MQTT,
                                 NETCHESSZX_COLOR_WHITE);
    netchesszx_session_peer_mark_ready();
    netchesszx_session_ping_reset(&ping);
    ping.idle_ticks = (uint8_t)(NETCHESSZX_SESSION_MQTT_4_8S_POLLS - 1u);
    ping.misses = 4u;
    stub_read_result = SPECTRUM_LINK_READ_TIMEOUT;

    require_u8("mqtt activity poll",
               netchesszx_session_poll(&ping, payload, sizeof(payload), &out),
               NETCHESSZX_SESSION_POLL_EVENT);
    require_u8("mqtt activity peer loss",
               (uint8_t)out.event,
               NETCHESSZX_SESSION_EVENT_BYE);
    require_u8("mqtt activity releases peer", stub_publish_offline_count, 1u);
    require_u8("mqtt activity misses kept", ping.misses, 4u);
}

static void test_mqtt_guest_loss_is_logical_bye(void)
{
    char payload[SPECTRUM_LINK_PAYLOAD_MAX];
    netchesszx_session_ping_t ping;
    netchesszx_session_poll_result_t out;

    reset_stubs();
    netchesszx_session_configure(NETCHESSZX_SESSION_ROLE_JOIN,
                                 NETCHESSZX_TRANSPORT_MQTT,
                                 NETCHESSZX_COLOR_WHITE);
    netchesszx_session_peer_mark_ready();
    netchesszx_session_ping_reset(&ping);
    ping.idle_ticks = (uint8_t)(NETCHESSZX_SESSION_MQTT_4_8S_POLLS - 1u);
    ping.misses = 4u;
    stub_read_result = SPECTRUM_LINK_READ_TIMEOUT;

    require_u8("guest liveness poll", netchesszx_session_poll(
                   &ping, payload, sizeof(payload), &out),
               NETCHESSZX_SESSION_POLL_EVENT);
    require_u8("guest liveness event", (uint8_t)out.event,
               NETCHESSZX_SESSION_EVENT_BYE);
    require_u8("guest liveness payload empty", (uint8_t)payload[0], 0u);
    require_u8("guest liveness no offline publish",
               stub_publish_offline_count, 0u);
}

static void test_mqtt_host_release_failure_disconnects(void)
{
    char payload[SPECTRUM_LINK_PAYLOAD_MAX];
    netchesszx_session_ping_t ping;
    netchesszx_session_poll_result_t out;

    reset_stubs();
    netchesszx_session_configure(NETCHESSZX_SESSION_ROLE_HOST,
                                 NETCHESSZX_TRANSPORT_MQTT,
                                 NETCHESSZX_COLOR_WHITE);
    netchesszx_session_peer_mark_ready();
    netchesszx_session_ping_reset(&ping);
    ping.idle_ticks = (uint8_t)(NETCHESSZX_SESSION_MQTT_4_8S_POLLS - 1u);
    ping.misses = 4u;
    stub_read_result = SPECTRUM_LINK_READ_TIMEOUT;
    stub_publish_offline_ok = 0u;

    require_u8("host release failure poll", netchesszx_session_poll(
                   &ping, payload, sizeof(payload), &out),
               NETCHESSZX_SESSION_POLL_DISCONNECTED);
    require_u8("host release failure publishes both seats",
               stub_publish_offline_count, 2u);
}


static void test_mqtt_only_live_peer_payload_resets_liveness(void)
{
    char payload[SPECTRUM_LINK_PAYLOAD_MAX];
    netchesszx_session_ping_t ping;
    netchesszx_session_poll_result_t out;

    reset_stubs();
    netchesszx_session_configure(NETCHESSZX_SESSION_ROLE_JOIN,
                                 NETCHESSZX_TRANSPORT_MQTT,
                                 NETCHESSZX_COLOR_WHITE);
    netchesszx_mqtt_session_id = 78u;
    netchesszx_session_peer_reset();
    netchesszx_session_peer_mark_ready();
    netchesszx_session_ping_reset(&ping);
    ping.idle_ticks = 42u;
    ping.misses = 3u;

    stub_read_result = 0;
    stub_payload = "O W 77";
    require_u8("stale online poll",
               netchesszx_session_poll(&ping, payload, sizeof(payload), &out),
               NETCHESSZX_SESSION_POLL_EVENT);
    require_u8("stale online idle kept", ping.idle_ticks, 42u);
    require_u8("stale online misses kept", ping.misses, 3u);

    stub_payload = "F W 78";
    stub_payload_flags = SPECTRUM_LINK_PAYLOAD_RETAINED;
    require_u8("retained offline poll",
               netchesszx_session_poll(&ping, payload, sizeof(payload), &out),
               NETCHESSZX_SESSION_POLL_NONE);
    require_u8("retained offline idle kept", ping.idle_ticks, 42u);
    require_u8("retained offline misses kept", ping.misses, 3u);

    stub_payload = "F B 78";
    stub_payload_flags = 0u;
    require_u8("local offline poll",
               netchesszx_session_poll(&ping, payload, sizeof(payload), &out),
               NETCHESSZX_SESSION_POLL_EVENT);
    require_u8("local offline idle kept", ping.idle_ticks, 42u);
    require_u8("local offline misses kept", ping.misses, 3u);

    stub_payload = "O W 78";
    require_u8("current online poll",
               netchesszx_session_poll(&ping, payload, sizeof(payload), &out),
               NETCHESSZX_SESSION_POLL_EVENT);
    require_u8("current online idle kept", ping.idle_ticks, 42u);
    require_u8("current online misses kept", ping.misses, 3u);

    stub_payload = "CHAT live";
    require_u8("live peer poll",
               netchesszx_session_poll(&ping, payload, sizeof(payload), &out),
               NETCHESSZX_SESSION_POLL_EVENT);
    require_u8("live peer idle reset", ping.idle_ticks, 0u);
    require_u8("live peer misses reset", ping.misses, 0u);
}

static void check_ack_reset_liveness_requires_pending_reset(uint8_t transport)
{
    char payload[SPECTRUM_LINK_PAYLOAD_MAX];
    netchesszx_session_ping_t ping;
    netchesszx_session_poll_result_t out;

    reset_stubs();
    netchesszx_session_configure(NETCHESSZX_SESSION_ROLE_JOIN,
                                 transport,
                                 NETCHESSZX_COLOR_WHITE);
    netchesszx_session_peer_mark_ready();
    netchesszx_session_set_control_pending(0u);
    stub_read_result = 0;
    stub_payload = "ACK RESET";

    seed_ping(&ping, 3u);
    require_u8("unsolicited reset ack poll", netchesszx_session_poll(
                   &ping, payload, sizeof(payload), &out),
               NETCHESSZX_SESSION_POLL_EVENT);
    require_u8("unsolicited reset ack event", out.event,
               NETCHESSZX_SESSION_EVENT_ACK_RESET);
    require_u8("unsolicited reset ack idle kept", ping.idle_ticks, 42u);
    require_u8("unsolicited reset ack misses kept", ping.misses, 3u);

    netchesszx_session_set_control_pending(CONTROL_PENDING_RESET);
    require_u8("matched reset ack poll", netchesszx_session_poll(
                   &ping, payload, sizeof(payload), &out),
               NETCHESSZX_SESSION_POLL_EVENT);
    require_u8("matched reset ack idle reset", ping.idle_ticks, 0u);
    require_u8("matched reset ack misses reset", ping.misses, 0u);
}

static void test_ack_reset_liveness_requires_pending_reset(void)
{
    check_ack_reset_liveness_requires_pending_reset(NETCHESSZX_TRANSPORT_DIRECT);
    check_ack_reset_liveness_requires_pending_reset(NETCHESSZX_TRANSPORT_MQTT);
}

static void seed_ping(netchesszx_session_ping_t *ping, uint8_t misses)
{
    netchesszx_session_ping_reset(ping);
    ping->idle_ticks = 42u;
    ping->misses = misses;
}

static void test_invalid_direct_replies_preserve_liveness(void)
{
    static const char *const invalid[] = {
        "NACK RESETX", "ACK DRAWjunk", "NACK RESIGN", "ACK 12X", "NACK "
    };
    char payload[SPECTRUM_LINK_PAYLOAD_MAX];
    netchesszx_session_ping_t ping;
    netchesszx_session_poll_result_t out;
    unsigned i;

    reset_stubs();
    netchesszx_session_configure(NETCHESSZX_SESSION_ROLE_HOST,
                                 NETCHESSZX_TRANSPORT_DIRECT,
                                 NETCHESSZX_COLOR_WHITE);
    stub_read_result = 0;
    for (i = 0u; i < sizeof(invalid) / sizeof(invalid[0]); ++i) {
        seed_ping(&ping, 3u);
        stub_payload = invalid[i];
        require_u8("invalid reply poll",
                   netchesszx_session_poll(&ping, payload, sizeof(payload), &out),
                   NETCHESSZX_SESSION_POLL_EVENT);
        require_u8("invalid reply event", out.event, NETCHESSZX_SESSION_EVENT_UNKNOWN);
        require_u8("invalid reply idle kept", ping.idle_ticks, 42u);
        require_u8("invalid reply misses kept", ping.misses, 3u);
    }
}

static void test_mqtt_ping_liveness_guards(void)
{
    char payload[SPECTRUM_LINK_PAYLOAD_MAX];
    netchesszx_session_ping_t ping;
    netchesszx_session_poll_result_t out;

    reset_stubs();
    netchesszx_session_configure(NETCHESSZX_SESSION_ROLE_JOIN,
                                 NETCHESSZX_TRANSPORT_MQTT,
                                 NETCHESSZX_COLOR_WHITE);
    netchesszx_session_peer_reset();
    stub_read_result = 0;

    seed_ping(&ping, 3u);
    stub_payload = "PING";
    stub_payload_flags = SPECTRUM_LINK_PAYLOAD_RETAINED;
    require_u8("retained ping poll",
               netchesszx_session_poll(&ping, payload, sizeof(payload), &out),
               NETCHESSZX_SESSION_POLL_NONE);
    require_u8("retained ping no ack", stub_send_ack_ping_count, 0u);
    require_u8("retained ping idle kept", ping.idle_ticks, 42u);
    require_u8("retained ping misses kept", ping.misses, 3u);

    stub_payload_flags = 0u;
    require_u8("pre-peer ping poll",
               netchesszx_session_poll(&ping, payload, sizeof(payload), &out),
               NETCHESSZX_SESSION_POLL_NONE);
    require_u8("pre-peer ping no ack", stub_send_ack_ping_count, 0u);
    require_u8("pre-peer ping idle kept", ping.idle_ticks, 42u);

    netchesszx_session_peer_mark_ready();
    require_u8("live peer ping poll",
               netchesszx_session_poll(&ping, payload, sizeof(payload), &out),
               NETCHESSZX_SESSION_POLL_NONE);
    require_u8("live peer ping ack", stub_send_ack_ping_count, 1u);
    require_u8("live peer ping idle reset", ping.idle_ticks, 0u);
    require_u8("live peer ping misses reset", ping.misses, 0u);

    seed_ping(&ping, 0u);
    stub_payload = "ACK PING";
    require_u8("unsolicited ack poll",
               netchesszx_session_poll(&ping, payload, sizeof(payload), &out),
               NETCHESSZX_SESSION_POLL_NONE);
    require_u8("unsolicited ack idle kept", ping.idle_ticks, 42u);

    seed_ping(&ping, 2u);
    require_u8("live ack poll",
               netchesszx_session_poll(&ping, payload, sizeof(payload), &out),
               NETCHESSZX_SESSION_POLL_NONE);
    require_u8("live ack idle reset", ping.idle_ticks, 0u);
    require_u8("live ack misses reset", ping.misses, 0u);

    seed_ping(&ping, 2u);
    stub_payload_flags = SPECTRUM_LINK_PAYLOAD_RETAINED;
    require_u8("retained ack poll",
               netchesszx_session_poll(&ping, payload, sizeof(payload), &out),
               NETCHESSZX_SESSION_POLL_NONE);
    require_u8("retained ack idle kept", ping.idle_ticks, 42u);
    require_u8("retained ack misses kept", ping.misses, 2u);
}

static void test_mqtt_setup_liveness_guards(void)
{
    char payload[SPECTRUM_LINK_PAYLOAD_MAX];
    netchesszx_session_ping_t ping;
    netchesszx_session_poll_result_t out;

    reset_stubs();
    netchesszx_session_configure(NETCHESSZX_SESSION_ROLE_JOIN,
                                 NETCHESSZX_TRANSPORT_MQTT,
                                 NETCHESSZX_COLOR_WHITE);
    netchesszx_mqtt_session_id = 78u;
    netchesszx_session_peer_reset();
    stub_read_result = 0;

    seed_ping(&ping, 3u);
    stub_payload = "H B 88";
    require_u8("fresh pregame host poll",
               netchesszx_session_poll(&ping, payload, sizeof(payload), &out),
               NETCHESSZX_SESSION_POLL_EVENT);
    require_u8("fresh pregame host idle kept", ping.idle_ticks, 42u);

    seed_ping(&ping, 3u);
    stub_payload = "H W 78";
    require_u8("exact active host poll",
               netchesszx_session_poll(&ping, payload, sizeof(payload), &out),
               NETCHESSZX_SESSION_POLL_EVENT);
    require_u8("exact active host idle kept", ping.idle_ticks, 42u);

    seed_ping(&ping, 3u);
    stub_payload = "H B 88";
    require_u8("foreign active host poll",
               netchesszx_session_poll(&ping, payload, sizeof(payload), &out),
               NETCHESSZX_SESSION_POLL_EVENT);
    require_u8("foreign active host idle kept", ping.idle_ticks, 42u);
    require_u8("foreign active host misses kept", ping.misses, 3u);

    netchesszx_session_configure(NETCHESSZX_SESSION_ROLE_HOST,
                                 NETCHESSZX_TRANSPORT_MQTT,
                                 NETCHESSZX_COLOR_WHITE);
    netchesszx_mqtt_session_id = 78u;
    netchesszx_session_peer_reset();
    seed_ping(&ping, 3u);
    ping.idle_ticks = (uint8_t)(NETCHESSZX_SESSION_MQTT_4_8S_POLLS - 1u);
    stub_payload = "J 78";
    require_u8("initial join poll",
               netchesszx_session_poll(&ping, payload, sizeof(payload), &out),
               NETCHESSZX_SESSION_POLL_EVENT);
    require_u8("initial join idle kept", ping.idle_ticks,
               (uint8_t)(NETCHESSZX_SESSION_MQTT_4_8S_POLLS - 1u));

    netchesszx_session_peer_mark_ready();
    stub_payload = "PING";
    require_u8("post-bootstrap ping poll",
               netchesszx_session_poll(&ping, payload, sizeof(payload), &out),
               NETCHESSZX_SESSION_POLL_NONE);
    require_u8("post-bootstrap ping ack", stub_send_ack_ping_count, 1u);
    require_u8("post-bootstrap ping idle reset", ping.idle_ticks, 0u);
    require_u8("post-bootstrap ping misses reset", ping.misses, 0u);

    seed_ping(&ping, 3u);
    stub_payload = "J 78";
    require_u8("duplicate pregame join poll",
               netchesszx_session_poll(&ping, payload, sizeof(payload), &out),
               NETCHESSZX_SESSION_POLL_EVENT);
    require_u8("duplicate pregame join idle kept", ping.idle_ticks, 42u);

    seed_ping(&ping, 3u);
    require_u8("active duplicate join poll",
               netchesszx_session_poll(&ping, payload, sizeof(payload), &out),
               NETCHESSZX_SESSION_POLL_EVENT);
    require_u8("active duplicate join idle kept", ping.idle_ticks, 42u);
}

static void test_direct_ping_is_consumed_and_acked_each_time(void)
{
    char payload[SPECTRUM_LINK_PAYLOAD_MAX];
    netchesszx_session_ping_t ping;
    netchesszx_session_poll_result_t out;

    reset_stubs();
    netchesszx_session_configure(NETCHESSZX_SESSION_ROLE_HOST,
                                 NETCHESSZX_TRANSPORT_DIRECT,
                                 NETCHESSZX_COLOR_WHITE);
    netchesszx_session_ping_reset(&ping);
    ping.direct_pending = 1u;
    ping.misses = 4u;
    stub_read_result = 0;
    stub_payload = "PING";

    require_u8("direct ping poll",
               netchesszx_session_poll(&ping, payload, sizeof(payload), &out),
               NETCHESSZX_SESSION_POLL_NONE);
    require_u8("direct ping ack count", stub_send_ack_ping_count, 1u);
    require_u8("direct ping pending", ping.direct_pending, 0u);
    require_u8("direct ping misses", ping.misses, 0u);

    require_u8("direct ping duplicate poll",
               netchesszx_session_poll(&ping, payload, sizeof(payload), &out),
               NETCHESSZX_SESSION_POLL_NONE);
    require_u8("direct ping duplicate ack count", stub_send_ack_ping_count, 2u);
}

static void test_direct_ack_ping_is_consumed(void)
{
    char payload[SPECTRUM_LINK_PAYLOAD_MAX];
    netchesszx_session_ping_t ping;
    netchesszx_session_poll_result_t out;

    reset_stubs();
    netchesszx_session_configure(NETCHESSZX_SESSION_ROLE_HOST,
                                 NETCHESSZX_TRANSPORT_DIRECT,
                                 NETCHESSZX_COLOR_WHITE);
    netchesszx_session_ping_reset(&ping);
    ping.direct_pending = 1u;
    ping.misses = 2u;
    stub_read_result = 0;
    stub_payload = "ACK PING";

    require_u8("direct ack ping poll",
               netchesszx_session_poll(&ping, payload, sizeof(payload), &out),
               NETCHESSZX_SESSION_POLL_NONE);
    require_u8("direct ack pending", ping.direct_pending, 0u);
    require_u8("direct ack misses", ping.misses, 0u);
}

static void test_read_disconnect(void)
{
    char payload[SPECTRUM_LINK_PAYLOAD_MAX];
    netchesszx_session_ping_t ping;
    netchesszx_session_poll_result_t out;

    reset_stubs();
    netchesszx_session_ping_reset(&ping);
    stub_read_result = -2;

    require_u8("disconnect poll",
               netchesszx_session_poll(&ping, payload, sizeof(payload), &out),
               NETCHESSZX_SESSION_POLL_DISCONNECTED);
}

int main(void)
{
    test_move_event_defers_liveness();
    test_invalid_direct_replies_preserve_liveness();
    test_retained_side_effect_event_ignored();
    test_short_restore_frame_does_not_use_stale_tail();
    test_direct_guest_timeout_sends_ping();
    test_direct_failed_ping_disconnects();
    test_direct_host_timeout_is_passive();
    test_mqtt_waiting_peer_does_not_run_liveness();
    test_mqtt_failed_ping_cleans_own_presence();
    test_mqtt_broker_activity_does_not_mask_peer_loss();
    test_mqtt_guest_loss_is_logical_bye();
    test_mqtt_host_release_failure_disconnects();
    test_mqtt_only_live_peer_payload_resets_liveness();
    test_ack_reset_liveness_requires_pending_reset();
    test_mqtt_ping_liveness_guards();
    test_mqtt_setup_liveness_guards();
    test_direct_ping_is_consumed_and_acked_each_time();
    test_direct_ack_ping_is_consumed();
    test_read_disconnect();
    puts("session poll tests ok");
    return 0;
}
