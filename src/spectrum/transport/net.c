#include "spectrum/transport/net.h"

#include "spectrum/session/identity.h"
#include "spectrum/platform/net_runtime.h"
#include "spectrum/transport/mqtt_min.h"
#ifdef NETCHESSZX_SPECTRANEXT
#ifndef NETCHESSZX_HOST_TEST
#include "spxn.h"
#include "spxn_rom.h"
#include "spxn_stream.h"
#include "spxtime.h"
#endif
#else
#include "spectrum/transport/esp_at.h"
#endif
#include "spectrum/lowram_map.h"
#include "spectrum/overlay/overlay.h"
#include "spectrum/platform/platform.h"
#include "spectrum/session/timing.h"
#ifdef NETCHESSZX_SPECTRANEXT
#include "spectrum/platform/text.h"
#endif

#ifdef NETCHESSZX_SDCC_IY
void netchesszx_asm_net_copy(uint8_t *dst, const uint8_t *src, uint16_t len);
void netchesszx_asm_net_move(uint8_t *dst, const uint8_t *src, uint16_t len);
#ifndef NETCHESSZX_SPECTRANEXT
uint8_t netchesszx_asm_direct_pop(void);
#endif
#define net_copy netchesszx_asm_net_copy
#define net_move netchesszx_asm_net_move
#else
static void net_copy(uint8_t *dst, const uint8_t *src, uint16_t len)
{
    while (len-- != 0u) { *dst++ = *src++; }
}

static void net_move(uint8_t *dst, const uint8_t *src, uint16_t len)
{
    if (dst < src) {
        while (len-- != 0u) { *dst++ = *src++; }
    } else {
        dst += len; src += len;
        while (len-- != 0u) { *--dst = *--src; }
    }
}
#endif

#define WAIT_MED 500
#define WAIT_POLL 2
#define MQTT_STREAM_BACKGROUND_DRAIN_BUDGET 64u

#ifndef NETCHESSZX_SPECTRANEXT
#ifdef NETCHESSZX_HOST_TEST
static char direct_rx_spill[SPECTRUM_NET_PAYLOAD_MAX + 1u];
#define DIRECT_RX_SPILL direct_rx_spill
#else
#define DIRECT_RX_SPILL ((char *)SPECTRUM_MQTT_RUNTIME_ASSETS_END)
#endif
#if (SPECTRUM_MQTT_RUNTIME_ASSETS_END + SPECTRUM_NET_PAYLOAD_MAX + 1u) > \
    SPECTRUM_MQTT_SCRATCH_BASE
#error "DIRECT spill exceeds inactive MQTT stream storage"
#endif
#endif

#if defined(NETCHESSZX_SPECTRANEXT) && defined(NETCHESSZX_FIXED_LOW_RAM)
#define SPXN_NET_AT(address) __at(address)
#else
#define SPXN_NET_AT(address)
#endif

SPXN_NET_AT(NETCHESSZX_LOWRAM_SPXN_ACTIVE_LINK_ADDR) uint8_t active_link;
#ifdef NETCHESSZX_HIGH_SCRATCH
/* Classic: the esxDOS loader owns both slots above the IM2 vector. */
extern char direct_rx_payload[SPECTRUM_NET_PAYLOAD_MAX];
extern char direct_rx_payload2[SPECTRUM_NET_PAYLOAD_MAX];
#else
SPXN_NET_AT(NETCHESSZX_LOWRAM_SPXN_DIRECT_RX_ADDR)
char direct_rx_payload[SPECTRUM_NET_PAYLOAD_MAX];
SPXN_NET_AT(NETCHESSZX_LOWRAM_SPXN_DIRECT_RX2_ADDR)
char direct_rx_payload2[SPECTRUM_NET_PAYLOAD_MAX];
#endif
#ifndef NETCHESSZX_SPECTRANEXT
uint8_t direct_rx_link;
uint8_t direct_rx_link2;
#endif
SPXN_NET_AT(NETCHESSZX_LOWRAM_SPXN_DIRECT_COUNT_ADDR) uint8_t direct_rx_count;
SPXN_NET_AT(NETCHESSZX_LOWRAM_SPXN_DIRECT_HEAD_ADDR) uint8_t direct_rx_head;
SPXN_NET_AT(NETCHESSZX_LOWRAM_SPXN_DIRECT_LEN_ADDR)
uint8_t direct_rx_payload_len;
#ifdef NETCHESSZX_SPECTRANEXT
SPXN_NET_AT(NETCHESSZX_LOWRAM_SPXN_DIRECT_DISCARD_ADDR)
uint8_t direct_rx_discard;
#else
uint16_t direct_ipd_remaining;
uint8_t direct_ipd_accept;
uint8_t direct_ipd_link;
#endif
SPXN_NET_AT(NETCHESSZX_LOWRAM_SPXN_DIRECT_CLOSED_ADDR)
uint8_t direct_link_closed;
#ifndef NETCHESSZX_SPECTRANEXT
uint8_t direct_peer_valid;
/* Link id of a third party that connected while a session is active; 0xff =
   none. The DIRECT overlay closes it without dropping the active session. */
uint8_t direct_intruder_link = 0xffu;
#endif
static SPXN_NET_AT(NETCHESSZX_LOWRAM_SPXN_FLAGS_ADDR)
uint8_t net_payload_flags;
#define CLOCK_RETRY_ACTIVE 0x01u
#define CLOCK_RETRY_MQTT_SCRATCH 0x02u
static uint8_t clock_retry_pending;
#ifdef NETCHESSZX_SPECTRANEXT
#ifdef NETCHESSZX_HOST_TEST
uint8_t net_uart_direct_idle_ticks;
uint8_t spxn_direct_pending_cursor;
uint8_t spxn_direct_pending_length;
uint8_t spxn_direct_pending_scratch[SPECTRUM_MQTT_PACKET_MAX];
#define NET_DIRECT_PENDING_CURSOR spxn_direct_pending_cursor
#define NET_DIRECT_PENDING_LENGTH spxn_direct_pending_length
#define NET_DIRECT_PENDING_SCRATCH spxn_direct_pending_scratch
#else
#define NET_DIRECT_PENDING_CURSOR \
    (*(uint8_t *)NETCHESSZX_LOWRAM_SPXN_DIRECT_PENDING_CURSOR_ADDR)
#define NET_DIRECT_PENDING_LENGTH \
    (*(uint8_t *)NETCHESSZX_LOWRAM_SPXN_DIRECT_PENDING_LENGTH_ADDR)
#define NET_DIRECT_PENDING_SCRATCH \
    ((void *)NETCHESSZX_LOWRAM_SPXN_DIRECT_PENDING_DATA_ADDR)
#endif
#endif

void direct_reset_rx_state(void);
static uint8_t mqtt_drain_uart_budget(uint8_t budget) __z88dk_fastcall;
void mqtt_abort_stream_mode(void);

#ifdef NETCHESSZX_SPECTRANEXT
#ifdef NETCHESSZX_FIXED_LOW_RAM
__at(NETCHESSZX_LOWRAM_LAST_IP_ADDR)
#endif
char last_ip[NETCHESSZX_LOWRAM_LAST_IP_SIZE];

void net_wait_frame(void)
{
    spectrum_net_runtime_wait_frame_plain();
}

void spxn_send_idle(void)
{
    spectrum_net_runtime_wait_frame_plain();
}

void spxtime_idle(void)
{
    spectrum_net_runtime_wait_frame_plain();
}

#ifndef NETCHESSZX_SDCC_IY
const char *spectrum_net_last_ip(void)
{
    return last_ip;
}
#endif

#endif

static char *clock_retry_scratch(uint8_t use_mqtt_scratch) NETCHESSZX_FASTCALL
{
    if (use_mqtt_scratch) {
        return direct_rx_payload;
    }
#ifdef NETCHESSZX_HOST_TEST
    {
        static char host_scratch[SPECTRUM_MQTT_PACKET_MAX];
        return host_scratch;
    }
#else
    return (char *)SPECTRUM_MQTT_PACKET_SCRATCH;
#endif
}

static void clock_retry_set_context(uint8_t use_mqtt_scratch) NETCHESSZX_FASTCALL
{
    uint16_t state_addr = (uint16_t)clock_retry_scratch(use_mqtt_scratch);

    spectrum_overlay_context[0] = (uint8_t)state_addr;
    spectrum_overlay_context[1] = (uint8_t)(state_addr >> 8);
}

void spectrum_net_clock_retry_start(void)
{
    uint8_t use_mqtt_scratch = netchesszx_transport_is_mqtt();

#ifdef NETCHESSZX_SPECTRANEXT
    if (clock_retry_pending) {
        spectrum_net_clock_retry_cancel();
    }
#endif
    clock_retry_set_context(use_mqtt_scratch);
#ifdef NETCHESSZX_SPECTRANEXT
    clock_retry_pending = spectrum_overlay_exec_cached(
        SPECTRUM_OVL_TIME, SPECTRUM_OVL_TIME_CLOCK_RETRY_START);
#else
    clock_retry_pending = spectrum_overlay_exec_cached(
        SPECTRUM_OVL_MQTT_TX, SPECTRUM_OVL_MQTT_TX_CLOCK_RETRY_START);
#endif
    if (clock_retry_pending) {
        clock_retry_pending = CLOCK_RETRY_ACTIVE |
            (use_mqtt_scratch ? CLOCK_RETRY_MQTT_SCRATCH : 0u);
    }
}

void spectrum_net_clock_retry_cancel(void)
{
#ifdef NETCHESSZX_SPECTRANEXT
    if (!clock_retry_pending) {
        return;
    }
    clock_retry_set_context(
        (uint8_t)((clock_retry_pending & CLOCK_RETRY_MQTT_SCRATCH) != 0u));
    (void)spectrum_overlay_exec_cached(
        SPECTRUM_OVL_TIME, SPECTRUM_OVL_TIME_CLOCK_RETRY_CANCEL);
#endif
    clock_retry_pending = 0u;
}

static void spectrum_net_transport_drain(void)
{
#ifdef NETCHESSZX_SPECTRANEXT
    if (netchesszx_transport_is_mqtt()) {
        (void)mqtt_drain_uart_budget(MQTT_STREAM_BACKGROUND_DRAIN_BUDGET);
    } else if (NET_DIRECT_PENDING_LENGTH == 0u && active_link != 0xffu) {
        /* 0xff: the DIRECT listener or the MATCH lobby socket is waiting for
           a peer (the overlay's DIRECT_LISTENER_ACTIVE). Nothing arrives on
           it before it pairs, and the ROM poll on it costs ~100 ms per
           frame, which stretched the lobby's one-second steps to five. */
        uint8_t events = (uint8_t)spxn_poll();

        if ((events & SPXN_POLLNVAL) != 0u) {
            direct_link_closed = 1u;
        } else if ((events & SPXN_POLLIN) != 0u) {
            uint8_t got = (uint8_t)spxn_recv(
                NET_DIRECT_PENDING_SCRATCH, SPECTRUM_MQTT_PACKET_MAX);

            if (got == 0u || got > SPECTRUM_MQTT_PACKET_MAX) {
                direct_link_closed = 1u;
            } else {
                NET_DIRECT_PENDING_CURSOR = 0u;
                NET_DIRECT_PENDING_LENGTH = got;
            }
        } else if ((events & SPXN_POLLHUP) != 0u) {
            direct_link_closed = 1u;
        }
    }
    return;
#else
    if (!netchesszx_transport_is_mqtt()) {
        /* DIRECT: stockpile raw UART bytes in the platform ring while the app
           is blocked; the DIRECT overlay parses them on its next read. */
        spectrum_uart_background_pump();
        return;
    }
    (void)mqtt_drain_uart_budget(MQTT_STREAM_BACKGROUND_DRAIN_BUDGET);
#endif
}

/* Overlay ABI: keep this a raw transport pump. Dispatching another overlay
   here would overwrite the caller's code and return into the wrong bank.
   Resident Classic and SpectraNext guard and dispatch it via hot platform.c so
   net.c can stay in the borrowed cold window during GAME: CPU. */
#ifdef NETCHESSZX_HOST_TEST
void spectrum_net_background_drain(void)
#else
void spectrum_net_transport_drain_raw(void)
#endif
{
    spectrum_net_transport_drain();
}

void spectrum_net_background_drain_clock(void)
{
    if (clock_retry_pending) {
        uint8_t use_mqtt_scratch =
            (uint8_t)((clock_retry_pending & CLOCK_RETRY_MQTT_SCRATCH) != 0u);

        if (use_mqtt_scratch != (uint8_t)(netchesszx_transport_is_mqtt() != 0u)) {
            spectrum_net_clock_retry_cancel();
        } else {
            clock_retry_set_context(use_mqtt_scratch);
#ifdef NETCHESSZX_SPECTRANEXT
            use_mqtt_scratch = spectrum_overlay_exec_cached(
                SPECTRUM_OVL_TIME, SPECTRUM_OVL_TIME_CLOCK_RETRY_POLL);
#else
            use_mqtt_scratch = spectrum_overlay_exec_cached(
                SPECTRUM_OVL_MQTT_TX, SPECTRUM_OVL_MQTT_TX_CLOCK_RETRY_POLL);
#endif
            if (use_mqtt_scratch) {
                return;
            }
            clock_retry_pending = 0u;
        }
    }
    spectrum_net_transport_drain();
}

uint8_t spectrum_net_payload_flags(void)
{
    return net_payload_flags;
}

#ifndef NETCHESSZX_SDCC_IY
char *spectrum_net_payload_scratch(void)
{
    /* Each transport lends storage owned only by the inactive backend:
       MQTT uses the first DIRECT queue slot (the second stores a queued
       publish); DIRECT uses the MQTT packet scratch below the overlay slot. */
    if (netchesszx_transport_is_mqtt()) {
        return direct_rx_payload;
    }
#ifdef NETCHESSZX_HOST_TEST
    return clock_retry_scratch(0u);
#else
    return (char *)SPECTRUM_MQTT_PACKET_SCRATCH;
#endif
}
#endif

#if defined(NETCHESSZX_NEXT) || defined(NETCHESSZX_SPECTRANEXT) || defined(NETCHESSZX_HOST_TEST)
void spectrum_net_start_uart(void)
{
#ifdef NETCHESSZX_SPECTRANEXT
    spxn_close();
#else
    spectrum_uart_init();
    spectrum_uart_flush(25u);
#endif
    direct_reset_rx_state();
}
#endif

void direct_reset_rx_state(void)
{
    direct_rx_count = 0u;
    direct_rx_head = 0u;
    direct_rx_payload_len = 0u;
#ifdef NETCHESSZX_SPECTRANEXT
    direct_rx_discard = 0u;
    NET_DIRECT_PENDING_CURSOR = 0u;
    NET_DIRECT_PENDING_LENGTH = 0u;
    direct_link_closed = 0u;
#else
    direct_ipd_remaining = 0u;
    direct_ipd_accept = 0u;
    direct_ipd_link = 0u;
    direct_link_closed = 0u;
    direct_peer_valid = 0u;
    direct_intruder_link = 0xffu;
    reset_line_buf();
#endif
}

void spectrum_net_direct_peer_mark_valid(void)
{
#ifndef NETCHESSZX_SPECTRANEXT
    direct_peer_valid = 1u;
#endif
}


/* The overlay with LISTEN, CONNECT, WAIT_CONNECT and MATCH_SETUP: SpectraNext
   keeps them in LINK, out of the data-phase DIRECT. */
#ifdef NETCHESSZX_SPECTRANEXT
#define DIRECT_LINK_OVL SPECTRUM_OVL_LINK
#else
#define DIRECT_LINK_OVL SPECTRUM_OVL_DIRECT
#endif

uint8_t spectrum_net_listen(void)
{
    direct_reset_rx_state();
    return spectrum_overlay_exec(DIRECT_LINK_OVL,
                                 SPECTRUM_OVL_DIRECT_LISTEN);
}

uint8_t spectrum_net_connect_host(void)
{
    direct_reset_rx_state();
    return spectrum_overlay_exec(DIRECT_LINK_OVL,
                                 SPECTRUM_OVL_DIRECT_CONNECT);
}

#ifdef NETCHESSZX_SPECTRANEXT
void spectrum_net_close_direct(uint8_t wait_frames) NETCHESSZX_FASTCALL
{
    spectrum_overlay_context[SPECTRUM_OVL_CTX_DIRECT_CLOSE_WAIT] = wait_frames;
    (void)spectrum_overlay_exec(SPECTRUM_OVL_DIRECT, SPECTRUM_OVL_DIRECT_CLOSE);
}

/* Leave the lobby open while the app replaces the picker with game panels. */
uint8_t spectrum_net_select_host(void)
{
    uint8_t result;
    spectrum_net_close_direct(0u);
    direct_reset_rx_state();
    spectrum_overlay_context[SPECTRUM_OVL_CTX_DIRECT_UNMARK] = SPECTRUM_OVL_DIRECT_MATCH_UNMARK;
    (void)spectrum_overlay_exec(DIRECT_LINK_OVL,
                                SPECTRUM_OVL_DIRECT_CONNECT);
    spectrum_overlay_context[SPECTRUM_OVL_CTX_DIRECT_UNMARK] = SPECTRUM_OVL_DIRECT_MATCH_PICK;
    result = spectrum_overlay_exec(DIRECT_LINK_OVL, SPECTRUM_OVL_DIRECT_CONNECT);
    spectrum_overlay_context[SPECTRUM_OVL_CTX_DIRECT_UNMARK] = 0u;
    return result;
}

uint8_t spectrum_net_join_host(void)
{
    uint8_t result;

    spectrum_overlay_context[SPECTRUM_OVL_CTX_DIRECT_UNMARK] = SPECTRUM_OVL_DIRECT_MATCH_JOIN;
    result = spectrum_overlay_exec(DIRECT_LINK_OVL, SPECTRUM_OVL_DIRECT_CONNECT);
    spectrum_overlay_context[SPECTRUM_OVL_CTX_DIRECT_UNMARK] = 0u;
    return result;
}

/* Setup's CODE row drives the host lobby a frame at a time. */
uint8_t spectrum_net_match_setup(uint8_t want) NETCHESSZX_FASTCALL
{
    spectrum_overlay_context[SPECTRUM_OVL_CTX_DIRECT_MATCH_WANT] = want;
    return spectrum_overlay_exec(DIRECT_LINK_OVL,
                                 SPECTRUM_OVL_DIRECT_MATCH_SETUP);
}
#endif

uint8_t spectrum_net_wait_pc_connect(void)
{
    uint8_t rc;

    /* Flush stale RX state from any previous session so a reconnect is accepted
       cleanly. Without this, leftover direct_rx_count / direct_link_closed /
       active_link from the dropped peer make the accept return instantly on the
       dead link, then bail, alternating DISCONNECTED/WAITING forever. */
    direct_reset_rx_state();
    rc = spectrum_overlay_exec(DIRECT_LINK_OVL,
                               SPECTRUM_OVL_DIRECT_WAIT_CONNECT);
#ifdef NETCHESSZX_NEXT
    /* An RX fault surfaces at the end of the WAIT_LONG batch; the re-listen
       (ensure_command_mode) clears the latch. */
    if (rc == 0u && spectrum_uart_error()) {
        rc = SPECTRUM_LINK_FAILED;
    }
#endif
    return rc;
}

#ifdef NETCHESSZX_NEXT
/* Complete queued lines predate the RX gap; PING/retransmit recover the lost one. */
static void direct_rx_resync(void)
{
    spectrum_uart_flush(1u);
    direct_ipd_remaining = 0u;
    direct_ipd_accept = 0u;
    direct_rx_payload_len = 0u;
    reset_line_buf();
}
#endif

#ifndef NET_RX_ASM
#if defined(NETCHESSZX_SDCC_IY) && !defined(NETCHESSZX_HOST_TEST)
#define NET_RX_ASM 1
#else
#define NET_RX_ASM 0
#endif
#endif

#if !NET_RX_ASM
static int16_t direct_read_payload(char *payload, uint8_t payload_cap)
{
    uint16_t payload_addr = (uint16_t)payload;
    uint8_t link;

    if (payload_cap != 0u) {
        payload[0] = '\0';
    }
    spectrum_overlay_context[0] = (uint8_t)payload_addr;
    spectrum_overlay_context[1] = (uint8_t)(payload_addr >> 8);
    spectrum_overlay_context[2] = payload_cap;
#ifdef NETCHESSZX_NEXT
    /* A latch set between polls (esxDOS I/O) must not let the overlay frame
       post-gap bytes against the stale +IPD length. */
    if (spectrum_uart_error()) {
        direct_rx_resync();
    }
#endif
#ifndef NETCHESSZX_SPECTRANEXT
    if (direct_rx_count != 0u &&
        (direct_intruder_link == 0xffu || direct_ipd_remaining != 0u)) {
#ifdef NETCHESSZX_SDCC_IY
        link = netchesszx_asm_direct_pop();
#else
        const char *source = direct_rx_head == 0u ? direct_rx_payload
                             : (direct_rx_head == 1u ? direct_rx_payload2
                                                    : DIRECT_RX_SPILL);
        uint8_t n = 0u;

        if (payload_cap != 0u) {
            while (source[n] != '\0' &&
                   n < (uint8_t)(payload_cap - 1u)) {
                payload[n] = source[n];
                ++n;
            }
            payload[n] = '\0';
        }
        link = direct_rx_head == 0u ? direct_rx_link
               : (direct_rx_head == 1u ? direct_rx_link2
                                       : (uint8_t)DIRECT_RX_SPILL[
                                             SPECTRUM_NET_PAYLOAD_MAX]);
        --direct_rx_count;
        if (++direct_rx_head >= SPECTRUM_NET_DIRECT_RX_QUEUE_COUNT) {
            direct_rx_head = 0u;
        }
#endif
        goto read_done;
    }
#endif
    link = spectrum_overlay_exec_cached(SPECTRUM_OVL_DIRECT,
                                         SPECTRUM_OVL_DIRECT_READ);
#ifdef NETCHESSZX_NEXT
    /* The overlay may also have queued lines spliced across the RX gap. */
    if (spectrum_uart_error()) {
        direct_rx_resync();
        direct_rx_count = 0u;
        if (payload_cap != 0u) {
            payload[0] = '\0';
        }
        return SPECTRUM_NET_READ_TIMEOUT;
    }
#endif
    goto read_done; /* keep the label used when the direct path is compiled out */
read_done:
    if (link == 0u && payload_cap != 0u && payload[0] == '\0') {
        return SPECTRUM_NET_READ_TIMEOUT;
    }
    /* The overlay returns status codes truncated to a byte: 0xfd is
       READ_TIMEOUT (-3), 0xfe is link-closed (-2). Sign-extend so the
       poll layer sees the negative values again; real link ids stay in
       0..4. Without this a timeout came back as +253, was taken for a
       payload, and stale caller data was re-classified on every poll tick:
       PING/RESET ghost-event storms on the DIRECT link. */
    return (int16_t)(int8_t)link;
}
#endif

static uint8_t direct_send_text(const char *text) __z88dk_fastcall
{
    uint16_t text_addr = (uint16_t)text;

#ifdef NETCHESSZX_NEXT
    /* Sends fail under the latch, and the HELLO after a connect precedes any read. */
    if (spectrum_uart_error()) {
        direct_rx_resync();
    }
#endif
    spectrum_overlay_context[0] = (uint8_t)text_addr;
    spectrum_overlay_context[1] = (uint8_t)(text_addr >> 8);
    return spectrum_overlay_exec_cached(SPECTRUM_OVL_DIRECT,
                                        SPECTRUM_OVL_DIRECT_SEND);
}

static SPXN_NET_AT(NETCHESSZX_LOWRAM_SPXN_MQTT_ID_ADDR) uint16_t mqtt_next_id;
static SPXN_NET_AT(NETCHESSZX_LOWRAM_SPXN_MQTT_STREAM_LEN_ADDR)
uint8_t mqtt_stream_len;
static SPXN_NET_AT(NETCHESSZX_LOWRAM_SPXN_MQTT_STREAM_ACTIVE_ADDR)
uint8_t mqtt_stream_active;
SPXN_NET_AT(NETCHESSZX_LOWRAM_SPXN_MQTT_QUEUE_COUNT_ADDR)
uint8_t mqtt_payload_count;
static SPXN_NET_AT(NETCHESSZX_LOWRAM_SPXN_MQTT_QUEUE_HEAD_ADDR)
uint8_t mqtt_payload_head;
static SPXN_NET_AT(NETCHESSZX_LOWRAM_SPXN_MQTT_RESERVED_ADDR)
uint16_t mqtt_discard_remaining;
static SPXN_NET_AT(NETCHESSZX_LOWRAM_SPXN_MQTT_KEEPALIVE_ADDR)
spectrum_mqtt_broker_keepalive_t mqtt_broker_keepalive;
#define MQTT_STREAM_MAX 223u
#define MQTT_STREAM_BASE SPECTRUM_MQTT_RUNTIME_ASSETS_END
#define MQTT_STREAM_DRAIN_BUDGET 64u
#if MQTT_STREAM_BASE < SPECTRUM_MQTT_RUNTIME_ASSETS_END
#error "MQTT stream overlaps runtime assets"
#endif
#if MQTT_STREAM_MAX < (SPECTRUM_MQTT_PACKET_MAX + MQTT_STREAM_DRAIN_BUDGET - 1u)
#error "MQTT_STREAM_MAX must hold one near-complete MQTT packet plus one UART drain"
#endif
#if SPECTRUM_MQTT_SCRATCH_BASE < (MQTT_STREAM_BASE + MQTT_STREAM_MAX)
#error "MQTT scratch overlaps mqtt_stream"
#endif
#ifndef NETCHESSZX_NEXT_BANKING
/* Classic/Spectranext player identity lives between the stream and scratch. */
#if NETCHESSZX_LOWRAM_PLAYER_NAME_LINE_ADDR < (MQTT_STREAM_BASE + MQTT_STREAM_MAX)
#error "player identity overlaps mqtt_stream"
#endif
#if NETCHESSZX_LOWRAM_PEER_NAME_END > SPECTRUM_MQTT_SCRATCH_BASE
#error "player identity overlaps MQTT packet scratch"
#endif
#endif
#ifdef NETCHESSZX_NEXT_BANKING
#define SPECTRUM_MQTT_SCRATCH_LIMIT 0x3b78u
#else
#define SPECTRUM_MQTT_SCRATCH_LIMIT 0x6800u
#endif
#if (SPECTRUM_MQTT_SCRATCH_BASE + SPECTRUM_MQTT_PACKET_MAX) > \
    SPECTRUM_MQTT_SCRATCH_LIMIT
#error "MQTT scratch overlaps overlay slot"
#endif
#ifdef NETCHESSZX_HOST_TEST
static uint8_t mqtt_stream[MQTT_STREAM_MAX];
#else
static __at(MQTT_STREAM_BASE) uint8_t mqtt_stream[MQTT_STREAM_MAX];
#endif
#define MQTT_PACKET SPECTRUM_MQTT_PACKET_SCRATCH
#define MQTT_STREAM mqtt_stream
#define MQTT_PAYLOAD_SLOT_SIZE (SPECTRUM_NET_PAYLOAD_MAX + 2u)
#if (MQTT_PAYLOAD_QUEUE_COUNT * MQTT_PAYLOAD_SLOT_SIZE) > SPECTRUM_MQTT_PACKET_MAX
#error "MQTT payload queue exceeds inactive packet scratch"
#endif

static void mqtt_reset_session_state(void);

uint8_t spectrum_net_mqtt_subscribe_side(void)
{
    return spectrum_overlay_exec(SPECTRUM_OVL_MQTT_CONNECT,
                                 SPECTRUM_OVL_MQTT_CONNECT_ACTIVATE);
}

uint8_t spectrum_net_mqtt_subscribe_seat(void)
{
    return spectrum_overlay_exec(SPECTRUM_OVL_MQTT_CONNECT,
                                 SPECTRUM_OVL_MQTT_CONNECT_PROBE_SEAT);
}

/* Firmware: MQTT_CONNECT owns it. */
#ifdef NETCHESSZX_HOST_TEST
#include "spectrum/transport/mqtt_stream_mode.inc"
#endif

void mqtt_abort_stream_mode(void)
{
    mqtt_stream_active = 0u;
    mqtt_stream_len = 0u;
    mqtt_discard_remaining = 0u;
    mqtt_payload_count = 0u;
    mqtt_payload_head = 0u;
#ifdef NETCHESSZX_SPECTRANEXT
    spxn_close();
#else
    (void)spectrum_net_ensure_command_mode();
#endif
}

#ifndef MQTT_DRAIN_ASM
#if defined(NETCHESSZX_SDCC_IY) && !defined(NETCHESSZX_HOST_TEST)
#define MQTT_DRAIN_ASM 1
#else
#define MQTT_DRAIN_ASM 0
#endif
#endif

#if MQTT_DRAIN_ASM
typedef char mqtt_drain_native_contract[
    MQTT_STREAM_MAX == 223u && sizeof(mqtt_discard_remaining) == 2u ? 1 : -1];
#ifdef NETCHESSZX_SPECTRANEXT
typedef char mqtt_drain_spxn_contract[
    SPXN_POLLIN == 4 && SPXN_POLLHUP == 2 && SPXN_POLLNVAL == 128 ? 1 : -1];
/* Socket branch of the C body below: L = budget, returns L = 0/1/2. One
   POLLIN grant reads once into the stream's free bytes, or over the stream
   while an oversized PUBLISH is being discarded. */
static uint8_t mqtt_drain_uart_budget(uint8_t budget) __z88dk_fastcall __naked
{
    (void)budget;
#asm
    ld a,(_mqtt_stream_active)
    or a
    jr z,mqtt_drain_idle
    push hl
    call _spxn_poll
    pop bc                          ; C = budget
    bit 7,h
    jr nz,mqtt_drain_abort
    ld a,l
    and 0x86                        ; POLLNVAL | POLLIN | POLLHUP
    bit 2,a
    jr nz,mqtt_drain_readable
    or a
    jr nz,mqtt_drain_abort
mqtt_drain_idle:
    ld l,a
    ret
mqtt_drain_readable:
    ld de,_mqtt_stream
    ld hl,(_mqtt_discard_remaining)
    ld a,h
    or l
    jr nz,mqtt_drain_room
    ld a,(_mqtt_stream_len)
    cp 223                          ; MQTT_STREAM_MAX
    jr nc,mqtt_drain_full
    ld l,a
    add hl,de
    ex de,hl                        ; DE = first free byte
    cpl
    sub 32                          ; A = 223 - length, carry clear
    ld l,a
    ld h,0
mqtt_drain_room:                    ; HL = bytes wanted, carry clear
    ld b,0
    sbc hl,bc
    jr nc,mqtt_drain_recv
    add hl,bc
    ld c,l
mqtt_drain_recv:
    push bc
    push de
    call _spxn_recv
    dec hl
    ld a,h
    or a                            ; 1..255 bytes read, else an error
    jr nz,mqtt_drain_abort
    ld b,a
    ld c,l
    inc c
    ld hl,(_mqtt_discard_remaining)
    ld a,h
    or l
    jr z,mqtt_drain_append
    sbc hl,bc
    ld (_mqtt_discard_remaining),hl
    jr mqtt_drain_any
mqtt_drain_append:
    ld hl,_mqtt_stream_len
    ld a,(hl)
    add a,c
    ld (hl),a
mqtt_drain_any:
    ld l,1
    ret
mqtt_drain_abort:
    call _mqtt_abort_stream_mode
mqtt_drain_full:
    ld l,2
    ret
#endasm
}
#else
/* UART branch of the C body below: L = budget, returns L = 0/1/2. Ready is
   polled before the full check, and a byte that does not fit is not read. */
static uint8_t mqtt_drain_uart_budget(uint8_t budget) __z88dk_fastcall __naked
{
    (void)budget;
#asm
    ld b,l
    ld c,0
    ld a,(_mqtt_stream_active)
    or a
    jr z,mqtt_drain_done
    inc b
    jr mqtt_drain_next
mqtt_drain_byte:
    push bc
    call _spectrum_uart_ready
    pop bc
    ld a,l
    or a
    jr z,mqtt_drain_done
    ld hl,(_mqtt_discard_remaining)
    ld a,h
    or l
    jr z,mqtt_drain_stream
    dec hl
    ld (_mqtt_discard_remaining),hl
    push bc
    call _spectrum_uart_read
    pop bc
    jr mqtt_drain_any
mqtt_drain_stream:
    ld a,(_mqtt_stream_len)
    cp 223                          ; mqtt_stream_len >= MQTT_STREAM_MAX
    jr nc,mqtt_drain_full           ; full: the byte stays in the ring
    push bc
    call _spectrum_uart_read        ; only now spectrum_uart_read()
    pop bc
    ld a,l
    ld hl,_mqtt_stream_len
    ld e,(hl)
    inc (hl)
    ld d,0
    ld hl,_mqtt_stream
    add hl,de
    ld (hl),a
mqtt_drain_any:
    ld c,1
mqtt_drain_next:
    djnz mqtt_drain_byte
mqtt_drain_done:
    ld l,c
    ret
mqtt_drain_full:
    ld l,2
    ret
#endasm
}
#endif
#else
static uint8_t mqtt_drain_uart_budget(uint8_t budget) __z88dk_fastcall
{
#ifdef NETCHESSZX_SPECTRANEXT
    int16_t flags;
    int16_t got;

    if (!mqtt_stream_active) {
        return 0u;
    }
    flags = spxn_poll();
    if (flags < 0) {
        mqtt_abort_stream_mode();
        return 2u;
    }
    if ((flags & SPXN_POLLIN) != 0) {
        /* One POLLIN grant authorizes exactly this RECV. A HUP flag is
           handled only after the final readable bytes are copied. */
        if (mqtt_discard_remaining != 0u) {
            if (budget > mqtt_discard_remaining) {
                budget = (uint8_t)mqtt_discard_remaining;
            }
            got = spxn_recv(MQTT_STREAM, budget);
            if (got <= 0) {
                mqtt_abort_stream_mode();
                return 2u;
            }
            mqtt_discard_remaining = (uint16_t)(mqtt_discard_remaining - got);
            return 1u;
        }
        if (mqtt_stream_len >= MQTT_STREAM_MAX) {
            return 2u;
        }
        if (budget > (uint8_t)(MQTT_STREAM_MAX - mqtt_stream_len)) {
            budget = (uint8_t)(MQTT_STREAM_MAX - mqtt_stream_len);
        }
        got = spxn_recv(MQTT_STREAM + mqtt_stream_len, budget);
        if (got <= 0) {
            mqtt_abort_stream_mode();
            return 2u;
        }
        mqtt_stream_len = (uint8_t)(mqtt_stream_len + (uint8_t)got);
        return 1u;
    }
    if ((flags & (SPXN_POLLHUP | SPXN_POLLNVAL)) != 0) {
        mqtt_abort_stream_mode();
        return 2u;
    }
    return 0u;
#else
    uint8_t any = 0u;

    if (!mqtt_stream_active) {
        return 0u;
    }

    while (budget-- != 0u && spectrum_uart_ready()) {
        if (mqtt_discard_remaining != 0u) {
            (void)spectrum_uart_read();
            --mqtt_discard_remaining;
            any = 1u;
            continue;
        }
        if (mqtt_stream_len >= MQTT_STREAM_MAX) {
            /* Full: leave the byte in the UART/ring. Reading it before this
               check dropped it and desynced the MQTT parser. */
            return 2u;
        }
        MQTT_STREAM[mqtt_stream_len++] = spectrum_uart_read();
        any = 1u;
    }

    return any;
#endif
}
#endif

#ifndef MQTT_READ_ASM
#if defined(NETCHESSZX_SDCC_IY) && !defined(NETCHESSZX_HOST_TEST)
#define MQTT_READ_ASM 1
#else
#define MQTT_READ_ASM 0
#endif
#endif
#ifdef NETCHESSZX_NEXT
#define MQTT_READ_ASM_NEXT 1
#else
#define MQTT_READ_ASM_NEXT 0
#endif

#if !MQTT_READ_ASM
static uint8_t mqtt_fill_stream(uint16_t frames) __z88dk_fastcall
{
    if (!mqtt_stream_active) {
        return 0u;
    }

    while (frames-- != 0u) {
        uint8_t drained = mqtt_drain_uart_budget(MQTT_STREAM_DRAIN_BUDGET);

        if (drained != 0u) {
            return drained == 2u ? 0u : 1u;
        }
        spectrum_net_runtime_wait_frame_plain();
    }
    return 0u;
}
#endif

static void mqtt_consume_stream_packet(uint8_t total) __z88dk_fastcall
{
    mqtt_stream_len = (uint8_t)(mqtt_stream_len - total);
    if (mqtt_stream_len != 0u) {
        net_move(MQTT_STREAM, MQTT_STREAM + total, mqtt_stream_len);
    }
}

#ifndef MQTT_TAKE_ASM
#if defined(NETCHESSZX_SDCC_IY) && !defined(NETCHESSZX_HOST_TEST)
#define MQTT_TAKE_ASM 1
#else
#define MQTT_TAKE_ASM 0
#endif
#endif

/* Return a view length; the caller consumes the stream after copying/parsing. */
#if MQTT_TAKE_ASM
typedef char mqtt_take_native_contract[
    SPECTRUM_MQTT_PACKET_MAX == 160u && sizeof(mqtt_stream_len) == 1u &&
    sizeof(mqtt_discard_remaining) == 2u ? 1 : -1];
/* The C body below in Z80: HL = 0 (nothing whole yet), the packet length,
   or -2 after closing the stream on a header it cannot follow. */
static int16_t mqtt_take_stream_packet(void) __naked
{
#asm
    ld hl,(_mqtt_discard_remaining)
    ld a,h
    or l
    jr nz,mqtt_take_none
    ld a,(_mqtt_stream_len)
    ld c,a
    ld hl,_mqtt_stream
    ld b,0                          ; B = garbage bytes before a header
mqtt_take_scan:
    ld a,b
    inc a
    cp c
    jr nc,mqtt_take_scanned         ; keep the last byte: it may open a packet
    ld a,(hl)
    cp 0x20
    jr z,mqtt_take_scanned
    cp 0x40
    jr z,mqtt_take_scanned
    cp 0x90
    jr z,mqtt_take_scanned
    cp 0xb0
    jr z,mqtt_take_scanned
    cp 0xd0
    jr z,mqtt_take_scanned
    and 0xf0
    cp 0x30
    jr z,mqtt_take_scanned
    inc hl
    inc b
    jr mqtt_take_scan
mqtt_take_none:
    ld hl,0
    ret
mqtt_take_scanned:
    ld a,b
    or a
    ld l,a
    call nz,_mqtt_consume_stream_packet
    ld a,(_mqtt_stream_len)
    cp 2
    jr c,mqtt_take_none
    ld c,a                          ; C = stream length
    ld hl,_mqtt_stream + 1
    ld a,(hl)
    and 0x7f
    add a,2
    ld e,a
    ld d,0                          ; DE = packet size
    bit 7,(hl)
    jr z,mqtt_take_sized
    ld a,c
    cp 3
    jr c,mqtt_take_none
    inc hl
    bit 7,(hl)
    jr nz,mqtt_take_abort           ; a third length byte never fits
    ld h,(hl)
    ld l,0
    srl h
    rr l                            ; HL = second length byte << 7
    inc hl
    add hl,de
    ex de,hl
mqtt_take_sized:
    ld hl,160                       ; SPECTRUM_MQTT_PACKET_MAX
    or a
    sbc hl,de
    jr nc,mqtt_take_fits
    ld a,(_mqtt_stream)
    and 0xf0
    cp 0x30
    jr nz,mqtt_take_abort           ; only an oversized PUBLISH is skipped
    ex de,hl
    ld b,0
    sbc hl,bc                       ; size - length, carry clear from the cp
    jr c,mqtt_take_skip
    jr z,mqtt_take_skip
    ld (_mqtt_discard_remaining),hl
    xor a
    ld (_mqtt_stream_len),a
    jr mqtt_take_none
mqtt_take_skip:
    add hl,bc                       ; L = size: the whole packet is here
    call _mqtt_consume_stream_packet
    jr mqtt_take_none
mqtt_take_fits:
    ld a,c
    cp e
    jr c,mqtt_take_none
    push de
    ld hl,_mqtt_broker_keepalive
    call _spectrum_mqtt_broker_keepalive_reset
    pop hl
    ret
mqtt_take_abort:
    call _mqtt_abort_stream_mode
    ld hl,-2
    ret
#endasm
}
#else
static int16_t mqtt_take_stream_packet(void)
{
    uint8_t discard = 0u;
    uint16_t packet_size;
    uint8_t b;

    if (mqtt_discard_remaining != 0u) {
        return 0;
    }

    /* Keep the last byte when no header survives: it may be the first byte of
       the next fragmented packet. Compact only once after discarded garbage. */
    while (discard + 1u < mqtt_stream_len) {
        b = MQTT_STREAM[discard];
        if ((b & 0xf0u) == 0x30u || b == 0x20u || b == 0x40u ||
            b == 0x90u || b == 0xb0u || b == 0xd0u) {
            break;
        }
        ++discard;
    }
    if (discard != 0u) {
        mqtt_consume_stream_packet(discard);
    }
    if (mqtt_stream_len < 2u) {
        return 0;
    }

    b = (uint8_t)MQTT_STREAM[1u];
    packet_size = (uint8_t)((b & 0x7fu) + 2u);
    if ((b & 0x80u) != 0u) {
        if (mqtt_stream_len < 3u) {
            return 0;
        }
        b = (uint8_t)MQTT_STREAM[2u];
        if ((b & 0x80u) != 0u) {
            mqtt_abort_stream_mode();
            return -2;
        }
        packet_size += 1u + ((uint16_t)b << 7);
    }
    if (packet_size > SPECTRUM_MQTT_PACKET_MAX) {
        if ((MQTT_STREAM[0u] & 0xf0u) != 0x30u) {
            mqtt_abort_stream_mode();
            return -2;
        }
        /* shortcut: oversized QoS1 has no retained ID; ACK support needs a prefix parser. */
        if (packet_size > mqtt_stream_len) {
            mqtt_discard_remaining = packet_size - mqtt_stream_len;
            mqtt_stream_len = 0u;
        } else {
            mqtt_consume_stream_packet((uint8_t)packet_size);
        }
        return 0;
    }
    if (mqtt_stream_len < (uint8_t)packet_size) {
        return 0;
    }

    spectrum_mqtt_broker_keepalive_reset(&mqtt_broker_keepalive);
    return (uint8_t)packet_size;
}
#endif

static uint8_t *mqtt_payload_slot(uint8_t slot) __z88dk_fastcall
{
    if (slot == 1u) {
        return MQTT_PACKET + MQTT_PAYLOAD_SLOT_SIZE;
    }
    if (slot == 2u) {
        return MQTT_PACKET + (2u * MQTT_PAYLOAD_SLOT_SIZE);
    }
    return MQTT_PACKET;
}

#if MQTT_READ_ASM
typedef char mqtt_read_native_contract[
    WAIT_POLL == 2 && MQTT_STREAM_DRAIN_BUDGET == 64u &&
    MQTT_PAYLOAD_QUEUE_COUNT == 3u && SPECTRUM_NET_MQTT_READ_TIMEOUT == -4 &&
    SPECTRUM_NET_READ_TIMEOUT == -3 && SPECTRUM_MQTT_KEEPALIVE_NONE == 0u &&
    SPECTRUM_MQTT_KEEPALIVE_SEND == 1u &&
    SPECTRUM_MQTT_PINGREQ_HEADER == 0xc0u ? 1 : -1];
/* The C body below with mqtt_fill_stream folded in: one whole packet now,
   else up to WAIT_POLL frames for more bytes and one more look. */
static int16_t mqtt_read_stream_packet(void) __naked
{
#asm
IF MQTT_READ_ASM_NEXT
    call _spectrum_uart_error
    ld a,l
    or a
    jr nz,mqtt_stream_lost
ENDIF
    call _mqtt_take_stream_packet
    ld a,h
    or l
    ret nz
    ld a,(_mqtt_stream_active)
    or a
    jr z,mqtt_stream_lost
    ld b,2                          ; WAIT_POLL
mqtt_stream_fill:
    push bc
    ld l,64                         ; MQTT_STREAM_DRAIN_BUDGET
    call _mqtt_drain_uart_budget
    pop bc
    ld a,l
    or a
    jr nz,mqtt_stream_drained
    push bc
    call _spectrum_net_runtime_wait_frame_plain
    pop bc
    djnz mqtt_stream_fill
    xor a
    jr mqtt_stream_filled
mqtt_stream_drained:
    sub 2                           ; 2: the stream is full, nothing new
mqtt_stream_filled:                 ; A = 0 when no byte arrived
IF MQTT_READ_ASM_NEXT
    push af
    call _spectrum_uart_error
    pop af
    inc l
    dec l
    jr nz,mqtt_stream_lost
ENDIF
    or a
    jr z,mqtt_stream_empty
    call _mqtt_take_stream_packet
    ld a,h
    or l
    ret nz
mqtt_stream_timeout:
    ld hl,-4                        ; SPECTRUM_NET_MQTT_READ_TIMEOUT
    ret
mqtt_stream_empty:
    ld a,(_mqtt_stream_active)
    or a
    jr nz,mqtt_stream_timeout
mqtt_stream_lost:
    ld hl,-2
    ret
#endasm
}
#else
static int16_t mqtt_read_stream_packet(void)
{
    int16_t got;
    uint8_t filled;

#ifdef NETCHESSZX_NEXT
    if (spectrum_uart_error()) {
        return -2;
    }
#endif
    got = mqtt_take_stream_packet();
    if (got != 0) {
        return got;
    }
    if (!mqtt_stream_active) {
        return -2;
    }
    filled = mqtt_fill_stream(WAIT_POLL);
#ifdef NETCHESSZX_NEXT
    if (spectrum_uart_error()) {
        return -2;
    }
#endif
    if (!filled) {
        return mqtt_stream_active ? SPECTRUM_NET_MQTT_READ_TIMEOUT : -2;
    }
    got = mqtt_take_stream_packet();
    return got == 0 ? SPECTRUM_NET_MQTT_READ_TIMEOUT : got;
}
#endif

uint8_t mqtt_send_raw_packet(const uint8_t *packet, uint8_t len)
{
    if (mqtt_stream_active) {
#ifdef NETCHESSZX_SPECTRANEXT
        if (spxn_send_all(packet, len, 150u) == SPXN_OK) {
            return 1u;
        }
#else
        /* Transparent (CIPMODE=1) writes give no synchronous TCP status.
           The read path sends broker PINGREQs and closes the link after
           missing PINGRESPs, independently of peer liveness. */
#ifdef NETCHESSZX_NEXT
        spectrum_uart_tx_begin();
#endif
        if (spectrum_uart_send_bytes(packet, len)) {
            return 1u;
        }
#endif
        mqtt_abort_stream_mode();
    }
    return 0u;
}

#if !MQTT_READ_ASM
static int16_t mqtt_broker_keepalive_timeout(void)
{
    uint8_t ping[2u];
    uint8_t event = spectrum_mqtt_broker_keepalive_timeout(
        &mqtt_broker_keepalive);

    if (event == SPECTRUM_MQTT_KEEPALIVE_NONE) {
        return SPECTRUM_NET_MQTT_READ_TIMEOUT;
    }
    if (event == SPECTRUM_MQTT_KEEPALIVE_LOST) {
        return -2;
    }
    ping[0u] = SPECTRUM_MQTT_PINGREQ_HEADER;
    ping[1u] = 0u;
    return mqtt_send_raw_packet(ping, 2u)
        ? SPECTRUM_NET_MQTT_READ_TIMEOUT : -2;
}
#endif

#if MQTT_READ_ASM
/* HL = packet id: sends PUBACK 40 02 hi lo from the stack, nothing for 0. */
static void mqtt_puback_id(uint16_t packet_id) __z88dk_fastcall __naked
{
    (void)packet_id;
#asm
    ld a,h
    or l
    ret z
    ld a,h
    ld h,l
    ld l,a
    push hl                         ; id, high byte first
    ld hl,0x0240
    push hl
    ld hl,0
    add hl,sp
    ld a,4
    push af
    inc sp
    push hl
    call _mqtt_send_raw_packet
    pop af
    inc sp
    pop af
    pop af
    ret
#endasm
}
#else
static void mqtt_puback_id(uint16_t packet_id) __z88dk_fastcall
{
    uint8_t ack[4];

    if (packet_id == 0u) {
        return;
    }
    ack[0u] = 0x40u;
    ack[1u] = 0x02u;
    ack[2u] = (uint8_t)(packet_id >> 8);
    ack[3u] = (uint8_t)packet_id;
    (void)mqtt_send_raw_packet(ack, 4u);
}
#endif

static void mqtt_reset_session_state(void)
{
    mqtt_stream_len = 0u;
    mqtt_stream_active = 0u;
    mqtt_discard_remaining = 0u;
    mqtt_payload_count = 0u;
    mqtt_payload_head = 0u;
    net_payload_flags = 0u;
    spectrum_mqtt_broker_keepalive_reset(&mqtt_broker_keepalive);
    mqtt_next_id = 1u;
}

uint8_t spectrum_net_preflight_run(uint8_t quiet) NETCHESSZX_FASTCALL
{
    spectrum_overlay_context[SPECTRUM_OVL_CTX_PREFLIGHT_QUIET] = quiet;
#if defined(NETCHESSZX_SPECTRANEXT) && defined(NETCHESSZX_HOST_TEST)
    extern uint8_t netchesszx_host_nextreg_peripheral_1;

    net_uart_direct_idle_ticks =
        NETCHESSZX_SESSION_DIRECT_3S_POLLS_FROM_NEXTREG(
            netchesszx_host_nextreg_peripheral_1);
#endif
    if (!spectrum_overlay_exec_cached(SPECTRUM_OVL_NET_CONNECT,
                                      SPECTRUM_OVL_NET_PREFLIGHT)) {
        return SPECTRUM_LINK_PREFLIGHT_OVL_FAIL;
    }
    if (spectrum_overlay_context[SPECTRUM_OVL_CTX_PREFLIGHT_OK]) {
        return SPECTRUM_LINK_PREFLIGHT_OK;
    }
    if (spectrum_overlay_context[SPECTRUM_OVL_CTX_PREFLIGHT_RETRY] == SPECTRUM_OVL_PREFLIGHT_RETRY_AGAIN) {
        return SPECTRUM_LINK_PREFLIGHT_RETRYING;
    }
    return SPECTRUM_LINK_PREFLIGHT_FAILED;
}

#ifdef NETCHESSZX_SPECTRANEXT
uint8_t spectrum_net_sync_time(void)
{
    return spectrum_overlay_exec_cached(SPECTRUM_OVL_TIME,
                                        SPECTRUM_OVL_TIME_SYNC);
}
#endif

uint8_t spectrum_net_mqtt_connect(uint8_t flags) NETCHESSZX_FASTCALL
{
    mqtt_reset_session_state();
    spectrum_overlay_context[NETCHESSZX_MQTT_CONNECT_CTX_FLAGS] = flags;
    return spectrum_overlay_exec(SPECTRUM_OVL_MQTT_CONNECT,
                                 SPECTRUM_OVL_MQTT_CONNECT_START);
}

#if MQTT_READ_ASM
/* The C body below with the broker keepalive folded in. Stack: payload,
   payload_cap. A queued payload first, else one packet from the stream. */
int16_t spectrum_net_mqtt_read_payload(char *payload, uint8_t payload_cap) __naked
{
    (void)payload;
    (void)payload_cap;
#asm
    xor a
    ld (_net_payload_flags),a
IF MQTT_READ_ASM_NEXT
    call _spectrum_uart_error
    ld a,l
    or a
    jr nz,mqtt_read_lost
ENDIF
    ld hl,2
    add hl,sp
    ld e,(hl)
    inc hl
    ld d,(hl)
    inc hl
    ld c,(hl)                       ; DE = payload, C = payload_cap
    ld hl,_mqtt_payload_count
    ld a,(hl)
    or a
    jr z,mqtt_read_stream
    dec (hl)
    ld hl,_mqtt_payload_head
    ld a,(hl)
    ld b,a
    inc a
    cp 3                            ; MQTT_PAYLOAD_QUEUE_COUNT
    jr nz,mqtt_read_head
    xor a
mqtt_read_head:
    ld (hl),a
    ld l,b
    push bc
    push de
    call _mqtt_payload_slot         ; HL = length, flags, text
    pop de
    pop bc
    ld a,(hl)
    cp c
    jr nc,mqtt_read_idle            ; the text and its NUL must fit
    ld c,a
    ld b,0
    inc bc
    inc hl
    ld a,(hl)
    inc hl
    ldir
    ld (_net_payload_flags),a
    ld hl,0
    ret
mqtt_read_stream:
    push bc
    push de
    call _mqtt_read_stream_packet
    dec hl
    bit 7,h
    jr z,mqtt_read_packet           ; HL = packet length - 1
    ld a,l
    cp 0xfb                         ; SPECTRUM_NET_MQTT_READ_TIMEOUT - 1
    jr nz,mqtt_read_lost_args
    ld hl,_mqtt_broker_keepalive
    call _spectrum_mqtt_broker_keepalive_timeout
    ld a,l
    or a
    jr z,mqtt_read_idle_args        ; no PINGREQ is due
    dec a
    jr nz,mqtt_read_lost_args       ; the broker stopped answering
    ld hl,0x00c0                    ; PINGREQ: c0 00
    push hl
    ld h,a
    ld l,a
    add hl,sp
    ld a,2
    push af
    inc sp
    push hl
    call _mqtt_send_raw_packet
    pop af
    inc sp
    pop af
    ld a,l
    or a
    jr z,mqtt_read_lost_args
mqtt_read_idle_args:
    pop af
    pop af
mqtt_read_idle:
    ld hl,-3                        ; SPECTRUM_NET_READ_TIMEOUT
    ret
mqtt_read_lost_args:
    pop af
    pop af
mqtt_read_lost:
    ld hl,-2
    ret
mqtt_read_packet:
    inc l
    pop de                          ; payload
    pop bc                          ; C = payload_cap
    ld b,l
    push bc                         ; B = packet length, for the consume
    push hl                         ; packet id
    push hl                         ; flags
    ld hl,0
    add hl,sp
    push hl                         ; &flags
    inc hl
    inc hl
    push hl                         ; &packet id
    ld a,c
    push af
    inc sp
    push de
    push bc
    inc sp
    ld hl,_mqtt_stream
    push hl
    call _spectrum_mqtt_parse_publish
    ex de,hl                        ; DE = payload length or an error
    pop af
    pop af
    pop af
    pop af
    pop af
    pop bc                          ; C = flags
    bit 7,d
    jr nz,mqtt_read_rejected
    ld a,c
    ld (_net_payload_flags),a
mqtt_read_rejected:
    pop hl                          ; packet id
    ex (sp),hl                      ; H = packet length
    push de
    ld l,h
    call _mqtt_consume_stream_packet
    pop de
    pop hl
    push de
    call _mqtt_puback_id            ; a control packet left id 0: no PUBACK
    pop de
    bit 7,d
    jr nz,mqtt_read_idle
    ld hl,0
    ret
#endasm
}
#else
int16_t spectrum_net_mqtt_read_payload(char *payload, uint8_t payload_cap)
{
    uint8_t *slot;
    uint16_t packet_id;
    int16_t got;
    uint8_t packet_len;
    uint8_t flags;

    net_payload_flags = 0u;
#ifdef NETCHESSZX_NEXT
    if (spectrum_uart_error()) {
        return -2;
    }
#endif
    if (mqtt_payload_count != 0u) {
        slot = mqtt_payload_slot(mqtt_payload_head);
        mqtt_payload_head = (uint8_t)(mqtt_payload_head + 1u);
        if (mqtt_payload_head == MQTT_PAYLOAD_QUEUE_COUNT) {
            mqtt_payload_head = 0u;
        }
        --mqtt_payload_count;
        if (payload_cap == 0u || slot[0u] >= payload_cap) {
            return SPECTRUM_NET_READ_TIMEOUT;
        }
        net_copy((uint8_t *)payload,
                 slot + 2u,
                 (uint16_t)(slot[0u] + 1u));
        net_payload_flags = slot[1u];
        return 0;
    }

    got = mqtt_read_stream_packet();
    if (got == SPECTRUM_NET_MQTT_READ_TIMEOUT) {
        got = mqtt_broker_keepalive_timeout();
        if (got == SPECTRUM_NET_MQTT_READ_TIMEOUT) {
            return SPECTRUM_NET_READ_TIMEOUT;
        }
    }
    if (got <= 0) {
        return -2;
    }

    /* The PUBLISH parser clears packet_id for control packets, so they can
       use the same consume/ack path as a rejected PUBLISH. */
    packet_len = (uint8_t)got;
    got = spectrum_mqtt_parse_publish(MQTT_STREAM,
                                       packet_len,
                                       payload,
                                       payload_cap,
                                       &packet_id,
                                       &flags);
    mqtt_consume_stream_packet(packet_len);
    mqtt_puback_id(packet_id);
    if (got < 0) {
        return SPECTRUM_NET_READ_TIMEOUT;
    }
    net_payload_flags = flags;
    return 0;
}
#endif

#if NET_RX_ASM
/* The #asm below reads the transport through its session view: L = 0/1. */
static uint8_t net_rx_is_mqtt(void)
{
    return netchesszx_transport_is_mqtt();
}

#ifdef NETCHESSZX_SPECTRANEXT
#define NET_RX_ASM_QUEUE 0
#define NET_RX_ASM_READ 0x0005
#else
#define NET_RX_ASM_QUEUE 1
#define NET_RX_ASM_READ 0x0305
#endif
typedef char net_rx_native_contract[
    ((SPECTRUM_OVL_DIRECT_READ << 8) | SPECTRUM_OVL_DIRECT) == NET_RX_ASM_READ &&
    SPECTRUM_NET_READ_TIMEOUT == -3 &&
    NETCHESSZX_LOWRAM_OVERLAY_CONTEXT_SIZE >= 3u &&
#if NET_RX_ASM_QUEUE
    sizeof(direct_rx_count) == 1u && sizeof(direct_intruder_link) == 1u &&
    sizeof(direct_ipd_remaining) == 2u &&
#endif
    sizeof(net_payload_flags) == 1u ? 1 : -1];
/* The C body below with direct_read_payload folded in. Stack: payload,
   payload_cap. MQTT jumps on with the same arguments; DIRECT takes a queued
   line (SpectraNext queues in the overlay only), else the overlay read.
   MQTT_READ_ASM_NEXT is the Next switch. */
int16_t spectrum_net_read_payload(char *payload, uint8_t payload_cap) __naked
{
    (void)payload;
    (void)payload_cap;
#asm
    xor a
    ld (_net_payload_flags),a
    call _net_rx_is_mqtt
    dec l
    jp z,_spectrum_net_mqtt_read_payload
    pop hl
    pop de                          ; DE = payload
    pop bc                          ; C = payload_cap
    push bc
    push de
    push hl
    ld a,c
    or a
    jr z,net_rx_context
    xor a
    ld (de),a
net_rx_context:
    ld (NETCHESSZX_LOWRAM_OVERLAY_CONTEXT_ADDR),de
    ld a,c
    ld (NETCHESSZX_LOWRAM_OVERLAY_CONTEXT_ADDR + 2),a
    push bc
    push de
IF MQTT_READ_ASM_NEXT
    call _spectrum_uart_error
    ld a,l
    or a
    call nz,_direct_rx_resync
ENDIF
IF NET_RX_ASM_QUEUE
    ld a,(_direct_rx_count)
    or a
    jr z,net_rx_overlay
    ld a,(_direct_intruder_link)
    inc a
    jr z,net_rx_pop
    ld hl,(_direct_ipd_remaining)
    ld a,h
    or l
    jr z,net_rx_overlay
net_rx_pop:
    call _netchesszx_asm_direct_pop
    jr net_rx_done
net_rx_overlay:
ENDIF
    ld hl,NET_RX_ASM_READ           ; DIRECT overlay, READ entry
    call _spectrum_overlay_exec_cached
IF MQTT_READ_ASM_NEXT
    push hl
    call _spectrum_uart_error
    ld a,l
    pop hl
    or a
    jr nz,net_rx_lost
ENDIF
net_rx_done:                        ; L = link
    pop de
    pop bc
    ld a,l
    rlca
    sbc a,a
    ld h,a                          ; HL = link sign-extended
    ld a,l
    or a
    ret nz
    or c
    ret z                           ; no payload_cap: 0
    ld a,(de)
    or a
    ret nz
net_rx_timeout:
    ld hl,-3                        ; SPECTRUM_NET_READ_TIMEOUT
    ret
IF MQTT_READ_ASM_NEXT
net_rx_lost:
    call _direct_rx_resync
    xor a
    ld (_direct_rx_count),a
    pop de
    pop bc
    or c
    jr z,net_rx_timeout
    xor a
    ld (de),a
    jr net_rx_timeout
ENDIF
#endasm
}
#else
int16_t spectrum_net_read_payload(char *payload, uint8_t payload_cap)
{
    net_payload_flags = 0u;
    if (netchesszx_transport_is_mqtt()) {
        return spectrum_net_mqtt_read_payload(payload, payload_cap);
    }
    return direct_read_payload(payload, payload_cap);
}
#endif

uint8_t spectrum_net_send_text(const char *text) NETCHESSZX_FASTCALL
{
    spectrum_net_background_drain_clock();
    if (netchesszx_transport_is_mqtt()) {
        return spectrum_net_mqtt_publish(text);
    }
    return direct_send_text(text);
}
