/* Regression tests for DIRECT +IPD framing: +IPD delimits a TCP block, not a
   protocol line. TCP/ESP may coalesce two lines into one block or split one
   line across blocks; only \n ends a message (docs/wire-contract.md). */
#include <stdio.h>
#include <string.h>

/* Active-mode reference; the passive prototype has its own UART peer. */
#define DIRECT_PASSIVE_RX 0
#include "spectrum/overlay/direct_ovl.c"

/* Resident symbols the overlay imports. */
char line_buf[SPECTRUM_NET_LINE_MAX];
char direct_rx_payload[SPECTRUM_NET_PAYLOAD_MAX];
char direct_rx_payload2[SPECTRUM_NET_PAYLOAD_MAX];
uint8_t direct_rx_link;
uint8_t direct_rx_link2;
uint8_t active_link;
uint8_t line_pos;
uint8_t direct_rx_count;
uint8_t direct_rx_head;
uint8_t direct_rx_payload_len;
uint16_t direct_ipd_remaining;
uint8_t direct_ipd_accept;
uint8_t direct_ipd_link;
uint8_t direct_link_closed;
uint8_t direct_peer_valid;
uint8_t direct_intruder_link;
char netchesszx_direct_host[NETCHESSZX_DIRECT_HOST_MAX + 1u];
uint16_t netchesszx_direct_port;
static const uint8_t *uart_feed;
static size_t uart_feed_len;
static size_t uart_feed_pos;
static size_t uart_release_pos[2];
static uint16_t uart_release_frame[2];
static uint8_t uart_release_count;
static uint8_t uart_release_index;
static uint16_t frame_count;
static uint16_t uart_read_count;
static uint8_t uart_continuous;
static uint8_t uart_continuous_byte;
static uint16_t cancel_frame;
static char uart_tx[96];
static size_t uart_tx_len;
#define UART_READ_GUARD 1024u
#define EXPECTED_UART_DRAIN_BUDGET 255u

void reset_line_buf(void)
{
    line_pos = 0u;
    line_buf[0] = '\0';
}

void net_wait_frame(void) { ++frame_count; }
uint8_t spectrum_uart_ready(void)
{
    if (uart_continuous) {
        return (uint8_t)(uart_read_count < UART_READ_GUARD);
    }
    if (uart_release_index < uart_release_count &&
        uart_feed_pos == uart_release_pos[uart_release_index]) {
        if (frame_count < uart_release_frame[uart_release_index]) {
            return 0u;
        }
        ++uart_release_index;
    }
    return uart_feed_pos < uart_feed_len;
}
uint8_t spectrum_uart_read(void)
{
    ++uart_read_count;
    if (uart_continuous) {
        return uart_continuous_byte;
    }
    return uart_feed[uart_feed_pos++];
}
static uint8_t capture_tx(const uint8_t *data, size_t len)
{
    if (uart_tx_len + len >= sizeof(uart_tx)) {
        return 0u;
    }
    memcpy(uart_tx + uart_tx_len, data, len);
    uart_tx_len += len;
    uart_tx[uart_tx_len] = '\0';
    return 1u;
}
uint8_t spectrum_uart_send_string(const char *s)
{
    return capture_tx((const uint8_t *)s, strlen(s));
}
uint8_t spectrum_uart_send_bytes(const uint8_t *d, uint8_t n)
{
    return capture_tx(d, n);
}
uint8_t spectrum_uart_send_crlf(void)
{
    return capture_tx((const uint8_t *)"\r\n", 2u);
}
uint8_t spectrum_key_poll(void)
{
    return cancel_frame != 0u && frame_count >= cancel_frame
        ? DIRECT_KEY_CANCEL : 0u;
}
void spectrum_net_guard_wait(uint16_t frames) { (void)frames; }
uint8_t spectrum_net_at_cmd(const char *cmd, uint16_t frames)
{
    (void)cmd;
    (void)frames;
    return 1u;
}
uint8_t spectrum_net_ensure_command_mode(void) { return 1u; }
static int failures;

static void check(int ok, const char *label)
{
    if (!ok) {
        printf("FAIL: %s\n", label);
        ++failures;
    }
}

static void reset_state(void)
{
    /* Mirrors direct_reset_rx_state() in net.c. */
    direct_rx_count = 0u;
    direct_rx_head = 0u;
    direct_rx_payload_len = 0u;
    direct_ipd_remaining = 0u;
    direct_ipd_accept = 0u;
    direct_ipd_link = 0u;
    direct_link_closed = 0u;
    direct_peer_valid = 0u;
    direct_intruder_link = 0xffu;
    active_link = 0u;
    uart_feed = 0;
    uart_feed_len = 0u;
    uart_feed_pos = 0u;
    uart_release_count = 0u;
    uart_release_index = 0u;
    frame_count = 0u;
    uart_read_count = 0u;
    uart_continuous = 0u;
    cancel_frame = 0u;
    uart_tx_len = 0u;
    uart_tx[0] = '\0';
    reset_line_buf();
}

static void feed(const char *bytes, size_t len)
{
    size_t i;

    for (i = 0u; i < len; ++i) {
        (void)direct_feed_uart_byte_ovl((uint8_t)bytes[i]);
    }
}

static void feed_str(const char *bytes)
{
    feed(bytes, strlen(bytes));
}

static void release_uart_at(uint8_t index, size_t pos, uint16_t frame)
{
    uart_release_pos[index] = pos;
    uart_release_frame[index] = frame;
    uart_release_count = (uint8_t)(index + 1u);
}

static uint8_t dequeue(char *out, uint8_t cap)
{
    uint8_t ctx[3];

    direct_host_test_ptr = out;
    ctx[DIRECT_CTX_PTR_LO] = 0u;
    ctx[DIRECT_CTX_PTR_HI] = 0u;
    ctx[DIRECT_CTX_PAYLOAD_CAP] = cap;
    return direct_read_payload_ovl(ctx);
}

/* Two 36-byte RESTORE frames coalesced into one +IPD block (PC sends both
   chunks back to back; Nagle/ESP merges them). Old code rejected any block
   over 48 bytes, losing both frames. */
static void test_coalesced_lines(void)
{
    char out[SPECTRUM_NET_PAYLOAD_MAX];
    const char *l1 = "RS00 AAAAAAAAAAAAAAAAAAAAAAAAAAAAAA";
    const char *l2 = "RS01 BBBBBBBBBBBBBBBBBBBBBBBBBBBBBB";

    reset_state();
    feed_str("+IPD,0,72:");
    feed_str(l1);
    feed_str("\n");
    feed_str(l2);
    feed_str("\n");

    check(direct_rx_count == 2u, "coalesced: two payloads queued");
    check(dequeue(out, sizeof(out)) == 0u, "coalesced: first link id");
    check(strcmp(out, l1) == 0, "coalesced: first payload");
    check(dequeue(out, sizeof(out)) == 0u, "coalesced: second link id");
    check(strcmp(out, l2) == 0, "coalesced: second payload");
    check(dequeue(out, sizeof(out)) == (uint8_t)SPECTRUM_NET_READ_TIMEOUT,
          "coalesced: queue empty after both");
}

/* A peer burst may arrive after the CIPSEND prompt but before SEND OK. The
   blocking send wait must preserve every complete line while it drains the
   ESP response behind them. */
static void test_three_lines_during_send_wait(void)
{
    static const uint8_t replies[] =
        ">\r\n+IPD,0,14:ONE\nTWO\nTHREE\n\r\nSEND OK\r\n";
    char out[SPECTRUM_NET_PAYLOAD_MAX];

    reset_state();
    active_link = 0u;
    uart_feed = replies;
    uart_feed_len = sizeof(replies) - 1u;

    check(direct_send_payload_ovl("PING", active_link),
          "send burst: local payload handed off");
    check(dequeue(out, sizeof(out)) == 0u && strcmp(out, "ONE") == 0,
          "send burst: first payload");
    check(dequeue(out, sizeof(out)) == 0u && strcmp(out, "TWO") == 0,
          "send burst: second payload");
    check(dequeue(out, sizeof(out)) == 0u && strcmp(out, "THREE") == 0,
          "send burst: third payload");
}

/* Local TX or an intruder close may run after RX stopped inside +IPD. */
static void test_commands_preserve_partial_header(void)
{
    static const uint8_t send_reply[] =
        "12:MOVE 1 e2e4\n>\r\nSEND OK\r\n";
    static const uint8_t close_reply[] = "12:MOVE 1 e2e4\nOK\r\n";
    char out[SPECTRUM_NET_PAYLOAD_MAX];
    uint8_t close;

    for (close = 0u; close < 2u; ++close) {
        reset_state();
        feed_str("+IPD,0,");
        uart_feed = close ? close_reply : send_reply;
        uart_feed_len = strlen((const char *)uart_feed);
        if (close) {
            direct_intruder_link = 2u;
            direct_reject_intruder_ovl();
        } else {
            strcpy(direct_tx_scratch, "PING");
            check(direct_send_payload_ovl(direct_tx_scratch, active_link),
                  "partial header: local send succeeds");
        }
        check(dequeue(out, sizeof(out)) == 0u &&
                  strcmp(out, "MOVE 1 e2e4") == 0,
              "partial header: command preserves incoming MOVE");
        check(strcmp(uart_tx, close ? "AT+CIPCLOSE=2\r\n"
                                   : "AT+CIPSEND=0,5\r\nPING\n") == 0,
              "partial header: command bytes unchanged");
    }
}

/* A guest that re-announced HELLO before this host answered leaves one HELLO
   queued; its HELLO + MACH + MNAME answer then needed four slots and MNAME,
   the last line, was dropped (Classic host vs Next guest). Identical HELLOs
   from the same link share one slot; any other line still queues. */
static void test_duplicate_hello_keeps_identity_burst(void)
{
    char out[SPECTRUM_NET_PAYLOAD_MAX];
    uint8_t head;

    for (head = 0u; head < SPECTRUM_NET_DIRECT_RX_QUEUE_COUNT; ++head) {
        reset_state();
        direct_rx_head = head;
        feed_str("+IPD,0,19:HELLO DIRECT GUEST\n");
        /* The duplicate arrives split across blocks. */
        feed_str("+IPD,0,7:HELLO D");
        feed_str("+IPD,0,12:IRECT GUEST\n");
        check(direct_rx_count == 1u, "dup hello: duplicate shares slot");
        feed_str("+IPD,0,40:HELLO DIRECT GUEST\nMACH NXT\nMNAME NEXTY\n");
        check(direct_rx_count == 3u, "dup hello: identity burst fits");
        check(dequeue(out, sizeof(out)) == 0u &&
                  strcmp(out, "HELLO DIRECT GUEST") == 0,
              "dup hello: one HELLO kept");
        check(dequeue(out, sizeof(out)) == 0u && strcmp(out, "MACH NXT") == 0,
              "dup hello: MACH kept");
        check(dequeue(out, sizeof(out)) == 0u &&
                  strcmp(out, "MNAME NEXTY") == 0,
              "dup hello: MNAME kept");
        check(dequeue(out, sizeof(out)) == (uint8_t)SPECTRUM_NET_READ_TIMEOUT,
              "dup hello: queue drained");
    }
}

/* Only an identical HELLO is redundant: a conflicting HELLO must reach the
   session (it answers BYE), and a HELLO after another frame still queues. */
static void test_distinct_hello_still_queues(void)
{
    char out[SPECTRUM_NET_PAYLOAD_MAX];

    reset_state();
    feed_str("+IPD,0,29:HELLO DIRECT HOST WHITE=HOST\n");
    feed_str("+IPD,0,30:HELLO DIRECT HOST WHITE=GUEST\n");
    check(direct_rx_count == 2u, "distinct hello: conflicting HELLO queued");
    check(dequeue(out, sizeof(out)) == 0u &&
              strcmp(out, "HELLO DIRECT HOST WHITE=HOST") == 0,
          "distinct hello: first HELLO");
    check(dequeue(out, sizeof(out)) == 0u &&
              strcmp(out, "HELLO DIRECT HOST WHITE=GUEST") == 0,
          "distinct hello: conflicting HELLO kept");

    reset_state();
    feed_str("+IPD,0,19:HELLO DIRECT GUEST\n");
    feed_str("+IPD,0,5:PING\n");
    feed_str("+IPD,0,19:HELLO DIRECT GUEST\n");
    check(direct_rx_count == 3u, "distinct hello: non-adjacent HELLO queued");
}

static void test_max_payload_in_spill(void)
{
    char header[24];
    char max_line[SPECTRUM_NET_PAYLOAD_MAX];
    char out[SPECTRUM_NET_PAYLOAD_MAX];

    reset_state();
    active_link = 4u;
    memset(max_line, 'X', SPECTRUM_NET_PAYLOAD_MAX - 1u);
    max_line[SPECTRUM_NET_PAYLOAD_MAX - 1u] = '\0';
    memset(DIRECT_RX_SPILL, 0xa5, SPECTRUM_NET_PAYLOAD_MAX + 1u);

    feed_str("+IPD,4,2:A\n");
    feed_str("+IPD,4,2:B\n");
    (void)snprintf(header, sizeof(header), "+IPD,4,%u:",
                   (unsigned)SPECTRUM_NET_PAYLOAD_MAX);
    feed_str(header);
    feed(max_line, SPECTRUM_NET_PAYLOAD_MAX - 1u);
    feed_str("\n");

    check(DIRECT_RX_SPILL[SPECTRUM_NET_PAYLOAD_MAX - 1u] == '\0',
          "spill max: payload terminator preserved");
    check((uint8_t)DIRECT_RX_SPILL[SPECTRUM_NET_PAYLOAD_MAX] == 4u,
          "spill max: link stored beyond payload terminator");
    check(dequeue(out, sizeof(out)) == 4u && strcmp(out, "A") == 0,
          "spill max: first payload");
    check(dequeue(out, sizeof(out)) == 4u && strcmp(out, "B") == 0,
          "spill max: second payload");
    check(dequeue(out, sizeof(out)) == 4u &&
              memcmp(out, max_line, sizeof(max_line)) == 0,
          "spill max: third maximum payload");
}

/* One line split across two +IPD blocks. Old code queued the first fragment
   as a complete message, forging two bogus payloads. */
static void test_split_line(void)
{
    char out[SPECTRUM_NET_PAYLOAD_MAX];

    reset_state();
    feed_str("+IPD,0,20:RS00 AAAAAAAAAAAAAAA");
    check(direct_rx_count == 0u, "split: partial not queued at block end");

    feed_str("+IPD,0,16:AAAAAAAAAAAAAAA\n");
    check(direct_rx_count == 1u, "split: one payload after \\n");
    check(dequeue(out, sizeof(out)) == 0u, "split: link id");
    check(strcmp(out, "RS00 AAAAAAAAAAAAAAAAAAAAAAAAAAAAAA") == 0,
          "split: reassembled payload");
}

static void test_split_line_different_link(void)
{
    char out[SPECTRUM_NET_PAYLOAD_MAX];

    reset_state();
    active_link = 0xffu;
    feed_str("+IPD,0,13:HELLO DIRECT ");
    check(direct_rx_count == 0u, "cross-link split: partial not queued");

    feed_str("+IPD,1,6:GUEST\n");
    check(direct_rx_count == 1u,
          "cross-link split: second link remains independently queued");
    check(dequeue(out, sizeof(out)) == 1u,
          "cross-link split: queued payload keeps second link id");
    check(strcmp(out, "GUEST") == 0,
          "cross-link split: fragments never splice");

    reset_state();
    active_link = 0u;
    feed_str("+IPD,0,5:PART1");
    feed_str("+IPD,1,6:GUEST\n");
    feed_str("+IPD,0,1:\n");
    check(direct_rx_count == 1u,
          "cross-link split: intruder preserves active partial");
    check(dequeue(out, sizeof(out)) == 0u && strcmp(out, "PART1") == 0,
          "cross-link split: active continuation keeps its link");
}

static void test_embedded_nul_discards_block(void)
{
    static const uint8_t malformed_ping[] = {
        'P', 'I', 'N', 'G', 0u, 'J', 'U', 'N', 'K', '\n'
    };
    static const uint8_t malformed_restore_tail[] = {
        0u, 'X', 'X', 'X', 'X', '\n'
    };
    char out[SPECTRUM_NET_PAYLOAD_MAX];
    const char *restore_prefix = "RS00 AAAAAAAAAAAAAAAAAAAAAAAAAAAAAA";

    reset_state();
    feed_str("+IPD,0,10:");
    feed((const char *)malformed_ping, sizeof(malformed_ping));
    check(direct_rx_count == 0u && direct_rx_payload_len == 0u,
          "embedded NUL: malformed PING discarded");

    feed_str("+IPD,0,5:PONG\n");
    check(direct_rx_count == 1u,
          "embedded NUL: next block queued");
    check(dequeue(out, sizeof(out)) == 0u && strcmp(out, "PONG") == 0,
          "embedded NUL: next block delivered");

    reset_state();
    feed_str("+IPD,0,41:");
    feed(restore_prefix, strlen(restore_prefix));
    feed((const char *)malformed_restore_tail,
         sizeof(malformed_restore_tail));
    check(direct_rx_count == 0u && direct_rx_payload_len == 0u,
          "embedded NUL: malformed RESTORE discarded");
}

static void test_invalid_line_state_crosses_ipd_blocks(void)
{
    static const uint8_t nul_block[] = { 'B', 'A', 'D', 0u };
    char overflow[SPECTRUM_NET_PAYLOAD_MAX];
    char out[SPECTRUM_NET_PAYLOAD_MAX];

    reset_state();
    feed_str("+IPD,0,4:");
    feed((const char *)nul_block, sizeof(nul_block));
    feed_str("+IPD,0,8:DROP\nOK\n");
    check(direct_rx_count == 1u,
          "split invalid NUL: resumes after LF inside next block");
    check(dequeue(out, sizeof(out)) == 0u && strcmp(out, "OK") == 0,
          "split invalid NUL: prefix and invalid tail discarded");

    reset_state();
    memset(overflow, 'X', sizeof(overflow));
    feed_str("+IPD,0,48:");
    feed(overflow, sizeof(overflow));
    feed_str("+IPD,0,5:Y\nOK\n");
    check(direct_rx_count == 1u,
          "split overflow: resumes after LF inside next block");
    check(dequeue(out, sizeof(out)) == 0u && strcmp(out, "OK") == 0,
          "split overflow: whole oversized line discarded");
}

static void test_large_block_header(void)
{
    reset_state();
    strcpy(line_buf, "+IPD,0,0:");
    check(!direct_parse_ipd_header_ovl(), "zero block: header rejected");

    reset_state();
    strcpy(line_buf, "+IPD,0,2048:");

    check(direct_parse_ipd_header_ovl(), "large block: header accepted");
    check(direct_ipd_remaining == 2048u, "large block: length preserved");

    reset_state();
    strcpy(line_buf, "+IPD,7:");
    check(direct_parse_ipd_header_ovl(), "implicit link: header accepted");
    check(direct_ipd_link == 0u && direct_ipd_remaining == 7u,
          "implicit link: fields preserved");

    reset_state();
    strcpy(line_buf, "+IPD,04,7:");
    check(direct_parse_ipd_header_ovl() && direct_ipd_link == 4u &&
              direct_ipd_remaining == 7u,
          "padded link: header accepted");

    reset_state();
    strcpy(line_buf, "+IPD,4,7,1:");
    check(!direct_parse_ipd_header_ovl(), "extra field: header rejected");
    check(direct_ipd_remaining == 0u && !direct_ipd_accept,
          "extra field: parser state unchanged");

    reset_state();
    strcpy(line_buf, "+IPD,4,:");
    check(!direct_parse_ipd_header_ovl(), "empty length: header rejected");
}

static void test_two_frame_read_cadence(void)
{
    static const uint8_t delayed[] = "+IPD,0,5:PING\n";
    static const uint8_t prefixed[] = "OK\r\n+IPD,0,5:PONG\n";
    char out[SPECTRUM_NET_PAYLOAD_MAX];

    reset_state();
    uart_feed = delayed;
    uart_feed_len = sizeof(delayed) - 1u;
    release_uart_at(0u, 0u, 1u);
    check(dequeue(out, sizeof(out)) == 0u,
          "two-frame read: delayed payload delivered");
    check(strcmp(out, "PING") == 0, "two-frame read: delayed payload exact");
    check(frame_count == 1u, "two-frame read: one empty frame elapsed");

    reset_state();
    uart_feed = prefixed;
    uart_feed_len = sizeof(prefixed) - 1u;
    check(dequeue(out, sizeof(out)) == (uint8_t)SPECTRUM_NET_READ_TIMEOUT,
          "two-frame read: line event short-circuits second drain");
    check(dequeue(out, sizeof(out)) == 0u && strcmp(out, "PONG") == 0,
          "two-frame read: next poll delivers queued payload");
}

static void test_bounded_uart_drain(void)
{
    static uint8_t split[250u + sizeof("+IPD,0,5:PING\n") - 1u];
    static const uint8_t recovery[] = "\nOK\n";
    char out[SPECTRUM_NET_PAYLOAD_MAX];

    reset_state();
    memset(split, '\r', 250u);
    memcpy(split + 250u, "+IPD,0,5:PING\n",
           sizeof("+IPD,0,5:PING\n") - 1u);
    uart_feed = split;
    uart_feed_len = sizeof(split);
    check(direct_drain_uart_ovl() == 0u &&
              uart_feed_pos == EXPECTED_UART_DRAIN_BUDGET,
          "DIRECT drain stops at its byte budget");
    check(direct_drain_uart_ovl() == 2u &&
              dequeue(out, sizeof(out)) == 0u && strcmp(out, "PING") == 0,
          "+IPD parser survives a drain-budget boundary");

    reset_state();
    uart_continuous = 1u;
    uart_continuous_byte = 0u;
    cancel_frame = 1u;
    check(direct_wait_for_ok_ovl(4u, 1u) == SPECTRUM_LINK_CANCELLED,
          "continuous NUL garbage cannot hide cancellation");
    check(uart_read_count == EXPECTED_UART_DRAIN_BUDGET && frame_count == 1u,
          "cancellation advances after one bounded UART pass");

    uart_continuous = 0u;
    uart_feed = recovery;
    uart_feed_len = sizeof(recovery) - 1u;
    uart_feed_pos = 0u;
    check(direct_drain_uart_ovl() == 1u && strcmp(line_buf, "OK") == 0,
          "overlong NUL garbage recovers on the following line");

    reset_state();
    uart_continuous = 1u;
    uart_continuous_byte = (uint8_t)'X';
    check(!direct_wait_for_prompt_ovl(2u),
          "continuous garbage cannot hide DIRECT prompt timeout");
    check(uart_read_count == (uint16_t)(2u * EXPECTED_UART_DRAIN_BUDGET) &&
              frame_count == 2u,
          "DIRECT prompt timeout advances once per bounded pass");
}

static void test_impossible_block_does_not_swallow_prompt(void)
{
    static const uint8_t replies[] = "+IPD,0,2049:>\r\nSEND OK\r\n";

    reset_state();
    active_link = 0u;
    uart_feed = replies;
    uart_feed_len = sizeof(replies) - 1u;

    check(direct_send_payload_ovl("ACK PING", active_link),
          "impossible block: prompt remains visible");
    check(direct_ipd_remaining == 0u,
          "impossible block: receive count not poisoned");
    check(strcmp(uart_tx, "AT+CIPSEND=0,9\r\nACK PING\n") == 0,
          "impossible block: ACK PING remains byte exact");
}

/* Dequeuing a completed line must not clobber a partial line still gathering
   in the other slot. */
static void test_dequeue_keeps_partial(void)
{
    char out[SPECTRUM_NET_PAYLOAD_MAX];

    reset_state();
    feed_str("+IPD,0,9:LINE1\nPAR");
    check(direct_rx_count == 1u, "partial: first line queued");
    check(dequeue(out, sizeof(out)) == 0u, "partial: dequeue link id");
    check(strcmp(out, "LINE1") == 0, "partial: dequeued line");

    feed_str("+IPD,0,3:T1\n");
    check(direct_rx_count == 1u, "partial: continued line queued");
    check(dequeue(out, sizeof(out)) == 0u, "partial: continuation link id");
    check(strcmp(out, "PART1") == 0, "partial: continuation payload");
}

static void test_intruder_gets_busy_before_close(void)
{
    static const uint8_t replies[] = ">\r\nSEND OK\r\nOK\r\n";

    reset_state();
    uart_feed = replies;
    uart_feed_len = sizeof(replies) - 1u;
    direct_peer_valid = 1u;
    direct_intruder_link = 2u;
    direct_reject_intruder_ovl();

    check(strcmp(uart_tx,
                 "AT+CIPSEND=2,5\r\nBUSY\nAT+CIPCLOSE=2\r\n") == 0,
          "intruder: BUSY sent before close");
    check(direct_intruder_link == 0xffu, "intruder: rejection consumed");
}

static void test_unvalidated_peer_does_not_claim_busy(void)
{
    static const uint8_t replies[] = "OK\r\n";

    reset_state();
    uart_feed = replies;
    uart_feed_len = sizeof(replies) - 1u;
    direct_intruder_link = 2u;
    direct_reject_intruder_ovl();

    check(strcmp(uart_tx, "AT+CIPCLOSE=2\r\n") == 0,
          "handshake intruder: close without false BUSY");
}

/* The PC aborts immediately after receiving BUSY. ESP-AT may then report
   ERROR for that CIPSEND before accepting CIPCLOSE=<intruder>. The ERROR
   belongs to the intruder command and must not poison the active peer link. */
static void test_intruder_send_error_keeps_active_link(void)
{
    static const uint8_t replies[] = ">\r\nERROR\r\nOK\r\n";

    reset_state();
    uart_feed = replies;
    uart_feed_len = sizeof(replies) - 1u;
    direct_peer_valid = 1u;
    direct_intruder_link = 2u;
    direct_reject_intruder_ovl();

    check(!direct_link_closed,
          "intruder send error: active link remains open");
}

static void test_active_close_during_intruder_rejection_survives(void)
{
    static const uint8_t replies[] = ">\r\n0,CLOSED\r\nOK\r\n";

    reset_state();
    uart_feed = replies;
    uart_feed_len = sizeof(replies) - 1u;
    direct_peer_valid = 1u;
    direct_intruder_link = 2u;
    direct_reject_intruder_ovl();

    check(direct_link_closed,
          "intruder rejection: real active close remains observable");
}

static void test_busy_payload_precedes_close(void)
{
    static const uint8_t replies[] =
        ">\r\n+IPD,0,5:BUSY\n\r\n0,CLOSED\r\n";
    char out[SPECTRUM_NET_PAYLOAD_MAX];

    reset_state();
    active_link = 0u;
    uart_feed = replies;
    uart_feed_len = sizeof(replies) - 1u;

    check(direct_send_payload_ovl("HELLO DIRECT GUEST", active_link),
          "busy-close: queued payload keeps send alive");
    check(dequeue(out, sizeof(out)) == 0u,
          "busy-close: payload delivered before close");
    check(strcmp(out, "BUSY") == 0, "busy-close: busy payload");
    check(dequeue(out, sizeof(out)) == 0xfeu,
          "busy-close: close delivered after payload");
}

static void test_close_without_payload_fails_send(void)
{
    static const uint8_t replies[] = ">\r\n0,CLOSED\r\n";
    char out[SPECTRUM_NET_PAYLOAD_MAX];

    reset_state();
    active_link = 0u;
    uart_feed = replies;
    uart_feed_len = sizeof(replies) - 1u;

    check(!direct_send_payload_ovl("HELLO DIRECT GUEST", active_link),
          "close-only: send fails without payload");
    check(dequeue(out, sizeof(out)) == 0xfeu,
          "close-only: close remains observable");
}

static void test_delayed_esp_send_succeeds(void)
{
    static const uint8_t replies[] = ">\r\nSEND OK\r\n";

    reset_state();
    active_link = 0u;
    uart_feed = replies;
    uart_feed_len = sizeof(replies) - 1u;
    release_uart_at(0u, 0u, 3u);
    release_uart_at(1u, 1u, 8u);

    check(direct_send_payload_ovl("PING", active_link),
          "slow ESP: delayed prompt and SEND OK succeed");
    check(frame_count >= 8u && frame_count < WAIT_DIRECT_PROMPT,
          "slow ESP: product waits for delayed replies by frame");
    check(strcmp(uart_tx, "AT+CIPSEND=0,5\r\nPING\n") == 0,
          "slow ESP: outgoing PING remains byte exact");
}

static void test_esp_error_before_close_fails_send(void)
{
    static const uint8_t replies[] = ">\r\nERROR\r\n";

    reset_state();
    active_link = 0u;
    uart_feed = replies;
    uart_feed_len = sizeof(replies) - 1u;
    release_uart_at(0u, 0u, 2u);
    release_uart_at(1u, 1u, 5u);

    check(!direct_send_payload_ovl("PING", active_link),
          "slow ESP: ERROR fails handoff before CLOSED");
    check(!direct_link_closed,
          "slow ESP: send failure is distinct from link close");
    check(frame_count >= 5u && frame_count < WAIT_DIRECT_SEND_OK,
          "slow ESP: ERROR terminates the bounded wait early");
}

static void test_listen_command_exact(void)
{
    static const uint8_t replies[] = "OK\r\n";

    reset_state();
    netchesszx_direct_port = 4242u;
    uart_feed = replies;
    uart_feed_len = sizeof(replies) - 1u;
    check(direct_listen_ovl(), "listen command: server accepts OK");
    check(strcmp(uart_tx, "AT+CIPSERVER=1,4242\r\n") == 0,
          "listen command: wire bytes exact");
}

static void test_wait_connect_esp_ready_fails_link(void)
{
    static const uint8_t replies[] = "ready\r\n";

    reset_state();
    uart_feed = replies;
    uart_feed_len = sizeof(replies) - 1u;
    check(direct_wait_pc_connect_ovl() == SPECTRUM_LINK_FAILED &&
              active_link == 0xffu,
          "wait: ESP reboot line fails the listen");
}

static void test_wait_connect_ready_after_boot_noise(void)
{
    static const uint8_t replies[] = "\x80\xfe\x13 rl\r\nready\r\n";

    reset_state();
    uart_feed = replies;
    uart_feed_len = sizeof(replies) - 1u;
    check(direct_wait_pc_connect_ovl() == SPECTRUM_LINK_FAILED &&
              active_link == 0xffu,
          "wait: ESP reboot after boot noise fails the listen");
}

static void test_wait_connect_accepts_connect_line(void)
{
    static const uint8_t replies[] = "0,CONNECT\r\n";

    reset_state();
    uart_feed = replies;
    uart_feed_len = sizeof(replies) - 1u;
    check(direct_wait_pc_connect_ovl() == 1u && active_link == 0u,
          "wait: CONNECT line still accepts the peer");
}

int main(void)
{
    test_coalesced_lines();
    test_three_lines_during_send_wait();
    test_commands_preserve_partial_header();
    test_duplicate_hello_keeps_identity_burst();
    test_distinct_hello_still_queues();
    test_max_payload_in_spill();
    test_split_line();
    test_split_line_different_link();
    test_embedded_nul_discards_block();
    test_invalid_line_state_crosses_ipd_blocks();
    test_large_block_header();
    test_two_frame_read_cadence();
    test_bounded_uart_drain();
    test_impossible_block_does_not_swallow_prompt();
    test_dequeue_keeps_partial();
    test_intruder_gets_busy_before_close();
    test_unvalidated_peer_does_not_claim_busy();
    test_intruder_send_error_keeps_active_link();
    test_active_close_during_intruder_rejection_survives();
    test_busy_payload_precedes_close();
    test_close_without_payload_fails_send();
    test_delayed_esp_send_succeeds();
    test_esp_error_before_close_fails_send();
    test_listen_command_exact();
    test_wait_connect_esp_ready_fails_link();
    test_wait_connect_ready_after_boot_noise();
    test_wait_connect_accepts_connect_line();

    if (failures != 0) {
        printf("%d failure(s)\n", failures);
        return 1;
    }
    printf("direct ipd tests passed\n");
    return 0;
}
