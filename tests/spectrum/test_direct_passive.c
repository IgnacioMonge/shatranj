/* Byte-accurate AT peer for the passive DIRECT prototype; no ESP or UI needed. */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "spectrum/overlay/direct_ovl.c"

char line_buf[SPECTRUM_NET_LINE_MAX];
char direct_rx_payload[SPECTRUM_NET_PAYLOAD_MAX];
char direct_rx_payload2[SPECTRUM_NET_PAYLOAD_MAX];
uint8_t direct_rx_link, direct_rx_link2, active_link, line_pos;
uint8_t direct_rx_count, direct_rx_head, direct_rx_payload_len;
uint16_t direct_ipd_remaining;
uint8_t direct_ipd_accept, direct_ipd_link, direct_link_closed;
uint8_t direct_peer_valid, direct_intruder_link;
char netchesszx_direct_host[NETCHESSZX_DIRECT_HOST_MAX + 1u];
uint16_t netchesszx_direct_port;

static char incoming[32768], tcp[8192], command[128], sent[8192];
static size_t in_read, in_write, tcp_read, tcp_write, command_len, sent_len;
static size_t reply_end, prompt_at;
static unsigned format, phase, send_left, pulls, frames, checks;
static uint8_t inject, eof, malformed, recv_error, late_append, late_notice, empty_ok, active_command, unsupported;
static unsigned close_delay;
static char late_data[64];
#ifdef NETCHESSZX_NEXT
static uint8_t uart_fault, fault_during_body;
uint8_t net_uart_flow_supported(void) { return 0u; }
void net_uart_flow_enable(void) {}
void net_uart_flow_disable(void) {}
#endif

static void check(int condition, const char *what)
{
    ++checks;
    if (!condition) {
        fprintf(stderr, "FAIL: %s (format=%u phase=%u link=%u)\n",
                what, format, phase, active_link);
        exit(1);
    }
}

static void rx(const void *p, size_t n)
{
    check(in_write + n < sizeof(incoming), "fixture UART capacity");
    memcpy(incoming + in_write, p, n);
    in_write += n;
}

static void line(const char *s) { rx(s, strlen(s)); }

static void notice(void)
{
    char text[48];
    snprintf(text, sizeof(text), active_link == 0xffu ? "+IPD,%u\r\n"
             : "+IPD,0,%u\r\n", (unsigned)(tcp_write - tcp_read));
    line(text);
}

void reset_line_buf(void) { line_pos = 0u; line_buf[0] = '\0'; }
void net_wait_frame(void)
{
    ++frames;
    if (close_delay != 0u && --close_delay == 0u) {
        line("OK\r\n");
        reply_end = in_write;
    }
}
uint8_t spectrum_uart_ready(void)
{
#ifdef NETCHESSZX_NEXT
    if (uart_fault) { return 0u; }
#endif
    return in_read < in_write;
}
uint8_t spectrum_uart_read(void)
{
    uint8_t byte = (uint8_t)incoming[in_read++];
    if (in_read == reply_end) { active_command = 0u; }
    return byte;
}
uint8_t spectrum_key_poll(void) { return 0u; }
void spectrum_net_guard_wait(uint16_t n) { frames += n; }
uint8_t spectrum_net_ensure_command_mode(void) { return 1u; }
uint8_t spectrum_net_at_cmd(const char *s, uint16_t n)
{
    (void)n;
    return !(unsupported && strcmp(s, "AT+CIPRECVMODE=1") == 0);
}

static void handle_command(void)
{
    char header[64];
    unsigned link, want;
    command[command_len] = '\0';
    check(!active_command, "AT commands serialized through final OK");
    if (strncmp(command, "AT+CIPSEND=", 11) == 0) {
        const char *last = strrchr(command, ',');
        send_left = (unsigned)strtoul(last ? last + 1 : command + 11, NULL, 10);
        active_command = 1u;
        if (inject && phase == 0u) { notice(); inject = 0u; }
        /* ESP-AT answers OK, then the bare "> " prompt without CRLF; a
           +IPD printed right behind it shares the prompt's line. */
        line("OK\r\n> ");
        prompt_at = in_write - 2u;
    } else if (strncmp(command, "AT+CIPRECVDATA=", 15) == 0) {
        size_t got;
        active_command = 1u;
        ++pulls;
        if (active_link == 0xffu) {
            check(sscanf(command + 15, "%u", &want) == 1 &&
                  strchr(command + 15, ',') == NULL, "single-link read command");
        } else {
            check(sscanf(command + 15, "%u,%u", &link, &want) == 2 &&
                  link == active_link, "mux read selects active peer");
        }
        check(want == DIRECT_RX_CHUNK, "bounded raw read");
        if (malformed) {
            /* late_notice 1: +IPD before the header; 2: between it and ERROR. */
            if (late_notice == 1u) {
                notice();
                late_notice = 0u;
            }
            line(format == 1u ? "+CIPRECVDATA,161:\r\n" : "+CIPRECVDATA:161,\r\n");
            if (late_notice == 2u) {
                notice();
                late_notice = 0u;
            }
            line(malformed == 1u ? "OK\r\n" : "ERROR\r\n");
            reply_end = in_write;
        } else {
            if (late_notice && tcp_write > tcp_read) {
                /* More bytes land while this read is in flight: the +3's
                   ESP re-announces +IPD with the whole buffered total. */
                size_t n = strlen(late_data);
                memcpy(tcp + tcp_write, late_data, n);
                tcp_write += n;
                notice();
                late_notice = 0u;
            }
            got = tcp_write - tcp_read;
            if (got > want) { got = want; }
            if (got == 0u || recv_error) {
                if (late_notice) {
                    /* The peer's bytes land while the empty follow-up
                       read runs: the ESP prints +IPD before ERROR. */
                    size_t n = strlen(late_data);
                    memcpy(tcp + tcp_write, late_data, n);
                    tcp_write += n;
                    notice();
                    late_notice = 0u;
                }
                /* Empty buffer: ERROR, or a bare OK on the +3's firmware. */
                line(empty_ok && !recv_error ? "OK\r\n" : "ERROR\r\n");
            } else {
                snprintf(header, sizeof(header), format == 1u
                         ? "+CIPRECVDATA,%u:" : "+CIPRECVDATA:%u,", (unsigned)got);
                line(header);
                rx(tcp + tcp_read, got);
                tcp_read += got;
                line("\r\nOK\r\n");
            }
            reply_end = in_write;
            if (late_append) {
                /* More TCP bytes arrive without another +IPD notification. */
                size_t n = strlen(late_data);
                memcpy(tcp + tcp_write, late_data, n);
                tcp_write += n;
                late_append = 0u;
            }
            if (eof && tcp_read == tcp_write) {
                line(active_link == 0xffu ? "CLOSED\r\n" : "0,CLOSED\r\n");
            }
        }
    } else if (strncmp(command, "AT+CIPCLOSE=", 12) == 0) {
        if (close_delay != 0u) {
            /* Slow close: OK arrives close_delay frames later. */
            active_command = 1u;
            line("2,CLOSED\r\n");
        } else {
            line("2,CLOSED\r\nOK\r\n");
        }
    } else if (strncmp(command, "AT+CIPSERVER=", 13) == 0) {
        line("0,CONNECT\r\n");
        notice();
        line("OK\r\n");
    } else {
        check(0, command);
    }
    command_len = 0u;
}

uint8_t spectrum_uart_send_string(const char *s)
{
    size_t n = strlen(s);
    check(command_len + n < sizeof(command), "fixture command capacity");
    memcpy(command + command_len, s, n);
    command_len += n;
    return 1u;
}
uint8_t spectrum_uart_send_crlf(void) { handle_command(); return 1u; }
uint8_t spectrum_uart_send_bytes(const uint8_t *p, uint8_t n)
{
    check(in_read > prompt_at, "CIPSEND body follows the consumed prompt");
#ifdef NETCHESSZX_NEXT
    uart_fault |= fault_during_body;
#endif
    check(n <= send_left && sent_len + n < sizeof(sent), "send length exact");
    memcpy(sent + sent_len, p, n);
    sent_len += n;
    send_left -= n;
    if (!send_left) {
        if (inject && phase == 1u) { notice(); inject = 0u; }
        line(eof ? "\r\nERROR\r\n" : "\r\nRecv 29 bytes\r\n\r\nSEND OK\r\n");
        reply_end = in_write;
    }
    return 1u;
}

static void reset(uint8_t mux)
{
#ifdef NETCHESSZX_NEXT
    uart_fault = fault_during_body = 0u;
#endif
    in_read = in_write = tcp_read = tcp_write = command_len = sent_len = 0u;
    reply_end = 0u;
    pulls = frames = send_left = close_delay = 0u;
    inject = eof = malformed = recv_error = late_append = late_notice = empty_ok = active_command = unsupported = 0u;
    direct_rx_count = direct_rx_head = direct_rx_payload_len = 0u;
    direct_ipd_remaining = direct_ipd_accept = direct_ipd_link = 0u;
    direct_link_closed = 0u;
    direct_intruder_link = 0xffu;
    direct_peer_valid = 1u;
    active_link = mux ? 0u : 0xffu;
    DIRECT_RX_CURSOR = DIRECT_RX_PENDING = 0u;
    reset_line_buf();
}

static void put_tcp(const void *s, size_t n)
{
    check(tcp_write + n < sizeof(tcp), "fixture TCP capacity");
    memcpy(tcp + tcp_write, s, n);
    tcp_write += n;
}

static uint8_t get(char *out)
{
    uint8_t ctx[3] = {0, 0, SPECTRUM_NET_PAYLOAD_MAX};
    direct_host_test_ptr = out;
    return direct_read_payload_ovl(ctx);
}

static void expect(const char *text)
{
    char out[SPECTRUM_NET_PAYLOAD_MAX];
    unsigned tries;
    uint8_t rc = 0xfd;
    for (tries = 0; tries < 100u && rc == 0xfdu; ++tries) { rc = get(out); }
    if (rc != 0u || strcmp(out, text) != 0) {
        fprintf(stderr, "expected %s, got rc=%u %s\n", text, rc, rc == 0u ? out : "");
    }
    check(rc == 0u && strcmp(out, text) == 0, "complete ordered payload");
}

static void test_burst(uint8_t mux, unsigned count)
{
    char text[64], out[48];
    unsigned i;
    reset(mux);
    for (i = 0; i < count; ++i) {
        snprintf(text, sizeof(text), "CHAT %03u abcdefghijklmnopqrstuvwxyz0123456789\n", i);
        put_tcp(text, strlen(text));
    }
    inject = 1u;
    if (phase == 2u) {
        check(mux, "intruder fixture requires mux");
        notice();
        line("+IPD,2,5\r\n");
        while (in_read < in_write) { (void)direct_drain_uart_ovl(); }
        direct_reject_intruder_ovl();
        inject = 0u;
        check(sent_len == 5u && memcmp(sent, "BUSY\n", 5u) == 0, "intruder BUSY");
    } else {
        check(direct_send_payload_ovl("ACK PING", active_link), "send completes under burst");
        check(sent_len == 9u && memcmp(sent, "ACK PING\n", 9u) == 0, "TX bytes preserved");
        check(!active_command, "CIPSEND consumes SEND OK before returning");
    }
    check(pulls == 0u && direct_rx_count == 0u && tcp_read == 0u,
          "sending leaves TCP payload in ESP");
    for (i = 0; i < count; ++i) {
        snprintf(text, sizeof(text), "CHAT %03u abcdefghijklmnopqrstuvwxyz0123456789", i);
        expect(text);
    }
    check(get(out) == 0xfdu && !direct_link_closed, "empty stream remains live");
    check(tcp_read == tcp_write && !DIRECT_RX_PENDING, "drained without relying on another notice");
    printf("PASS AT%u %s phase=%u burst=%u reads=%u\n", format,
           mux ? "MUX" : "single", phase, count, pulls);
}

static void test_boundaries(void)
{
    static const char binary[] = "bad\0tail\nOK\n";
    char long_line[170], out[48];
    unsigned i, late;
    reset(1u);
    memset(long_line, 'X', sizeof(long_line));
    long_line[165] = '\n';
    memcpy(long_line + 166, "YES\n", 4u);
    put_tcp(long_line, sizeof(long_line));
    put_tcp(binary, sizeof(binary) - 1u);
    notice();
    expect("YES");
    expect("OK");
    check(get(out) == 0xfdu, "invalid NUL and overlong lines discarded wholly");

    reset(0u);
    put_tcp("PAR", 3u);
    strcpy(late_data, "TIAL\nONE\nTWO\nTHREE\nFOUR\n");
    late_append = 1u;
    notice();
    expect("PARTIAL");
    expect("ONE"); expect("TWO"); expect("THREE"); expect("FOUR");

    reset(1u);
    active_link = 3u;
    put_tcp("THIRD\n", 6u);
    line("+IPD,3,6\r\n");
    check(get(out) == 3u && strcmp(out, "THIRD") == 0, "nonzero server link preserved");

    reset(1u);
    put_tcp("BUSY\n", 5u);
    inject = eof = 1u;
    phase = 1u;
    check(direct_send_payload_ovl("HELLO DIRECT GUEST", active_link), "final BUSY survives failed TX");
    expect("BUSY");
    check(get(out) == 0xfeu, "EOF follows final data");

    reset(1u);
    put_tcp("HELLO DIRECT GUEST\n", 19u);
    netchesszx_direct_port = 4242u;
    check(direct_listen_ovl(), "listen with early notification");
    check(direct_wait_pc_connect_ovl() == 1u, "early HELLO selects peer");
    expect("HELLO DIRECT GUEST");

    /* The intruder's CIPCLOSE answers after the old 4-frame guard; the
       active peer's read must wait for it instead of taking its OK. */
    reset(1u);
    put_tcp("PING\n", 5u);
    notice();
    line("+IPD,2,5\r\n");
    while (in_read < in_write) { (void)direct_drain_uart_ovl(); }
    close_delay = 10u;
    expect("PING");
    check(close_delay == 0u && !direct_link_closed &&
          sent_len == 5u && memcmp(sent, "BUSY\n", 5u) == 0,
          "late CIPCLOSE OK keeps the active peer");

    /* A guest answers the host HELLO at once: its burst can arrive while the
       empty follow-up CIPRECVDATA is in flight, so +IPD precedes that ERROR. */
    reset(1u);
    put_tcp("HELLO DIRECT GUEST\n", 19u);
    notice();
    expect("HELLO DIRECT GUEST");
    strcpy(late_data, "HELLO DIRECT GUEST\nMNAME JOHN\nMACH PC\n");
    late_notice = 1u;
    expect("HELLO DIRECT GUEST");
    check(!direct_link_closed, "+IPD before the follow-up ERROR keeps the link");
    expect("MNAME JOHN");
    expect("MACH PC");
    check(get(out) == 0xfdu && !direct_link_closed, "idle after the late burst");

    reset(1u);
    put_tcp(" CHAT literal\n>\n", 16u);
    notice();
    expect(" CHAT literal");
    expect(">");
    check(get(out) == 0xfdu && !direct_link_closed, "payload keeps spaces and '>'");

    /* The +3's ESP-AT: the guest burst grows while the read is in flight
       (+IPD,0,38 then +IPD,0,57 before the header), one reply carries all
       of it, and the empty follow-up read answers a bare OK, no header. */
    reset(1u);
    empty_ok = 1u;
    put_tcp("HELLO DIRECT GUEST\nHELLO DIRECT GUEST\n", 38u);
    notice();
    strcpy(late_data, "MNAME JOHN\nMACH PC\n");
    late_notice = 1u;
    expect("HELLO DIRECT GUEST");   /* the repeated HELLO is consumed */
    expect("MNAME JOHN");
    expect("MACH PC");
    check(pulls == 1u && DIRECT_RX_PENDING && !direct_link_closed,
          "re-announced total read in one reply, follow-up still armed");
    check(get(out) == 0xfdu && pulls == 2u && !DIRECT_RX_PENDING &&
          !direct_link_closed,
          "bare OK on the empty follow-up read keeps the link");

    /* A re-announced +IPD may also arrive after the read drained it all:
       that notice finds nothing and gets a bare OK; the link stays. */
    notice();
    check(get(out) == 0xfdu && pulls == 3u && DIRECT_RX_PENDING == 1u &&
          !direct_link_closed,
          "bare OK answering a stale notice keeps the link");
    check(get(out) == 0xfdu && pulls == 4u && !DIRECT_RX_PENDING &&
          !direct_link_closed,
          "its follow-up read drains the pending count");
    put_tcp("PING\n", 5u);
    notice();
    expect("PING");
    check(get(out) == 0xfdu && !direct_link_closed, "live after the stale notice");

    reset(1u);
    unsupported = 1u;
    check(!direct_prepare_link_ovl(), "unsupported passive mode fails explicitly");

    for (i = 1u; i <= 2u; ++i) {
        reset(1u);
        malformed = (uint8_t)i;
        notice();
        memset(DIRECT_RX_DATA, 0xa5, DIRECT_RX_CHUNK);
        check(get(out) == 0xfeu && direct_link_closed && !direct_ipd_remaining,
              "oversized read reply fails closed on OK and ERROR");
        check(DIRECT_RX_DATA[0] == 0xa5 && DIRECT_RX_DATA[159] == 0xa5,
              "invalid reply cannot write staging");
    }

    reset(1u);
    put_tcp("PING\n", 5u);
    notice();
    recv_error = 1u;
    check(get(out) == 0xfeu && direct_link_closed && !direct_ipd_remaining,
          "CIPRECVDATA ERROR with pending data fails closed");

    reset(1u);
    for (i = 0; i < 4u; ++i) {
        put_tcp("CHAT 000 abcdefghijklmnopqrstuvwxyz0123\n", 40u);
    }
    notice();
    for (i = 0; i < 4u; ++i) {
        expect("CHAT 000 abcdefghijklmnopqrstuvwxyz0123");
    }
    malformed = 2u;
    check(get(out) == 0xfeu && direct_link_closed && !direct_ipd_remaining,
          "invalid header followed by ERROR on follow-up read fails closed");

    for (late = 0u; late < 2u; ++late) {
    reset(1u);
    for (i = 0; i < 4u; ++i) {
        put_tcp("CHAT 000 abcdefghijklmnopqrstuvwxyz0123\n", 40u);
    }
    notice();
    for (i = 0; i < 4u; ++i) {
        expect("CHAT 000 abcdefghijklmnopqrstuvwxyz0123");
    }
    put_tcp("PING\n", 5u);
    late_notice = (uint8_t)(1u + late);
    malformed = 2u;
    check(get(out) == 0xfeu && direct_link_closed && !direct_ipd_remaining,
          "+IPD around an invalid header on a follow-up read still fails closed");
    }

    reset(1u);
    for (i = 0; i < 4u; ++i) {
        put_tcp("CHAT 000 abcdefghijklmnopqrstuvwxyz0123\n", 40u);
    }
    notice();
    for (i = 0; i < 4u; ++i) {
        expect("CHAT 000 abcdefghijklmnopqrstuvwxyz0123");
    }
    check(pulls == 1u && DIRECT_RX_PENDING && !direct_link_closed,
          "full 160-byte chunk re-arms follow-up read");
    check(get(out) == 0xfdu && pulls == 2u && !DIRECT_RX_PENDING &&
          !direct_link_closed,
          "empty follow-up CIPRECVDATA ERROR clears pending without closing");
}

int main(void)
{
    unsigned mux, p, n;
    static const unsigned bursts[] = {4, 8, 16, 64};
#ifdef NETCHESSZX_NEXT
    reset(0u);
    fault_during_body = 0x40u;
    check(!direct_send_payload_ovl("PING", active_link), "RX fault rejects the CIPSEND reply");
    check(uart_fault == 0x40u && send_left == 0u && sent_len == 5u &&
          memcmp(sent, "PING\n", 5u) == 0,
          "RX fault preserves the complete CIPSEND body and newline");
#endif
    for (format = 1; format <= 2; ++format) {
        for (mux = 0; mux <= 1; ++mux) {
            for (p = 0; p < (mux ? 3u : 2u); ++p) {
                phase = p;
                for (n = 0; n < sizeof(bursts) / sizeof(bursts[0]); ++n) {
                    test_burst((uint8_t)mux, bursts[n]);
                }
            }
        }
        test_boundaries();
    }
    printf("DIRECT passive: %u assertions passed\n", checks);
    return 0;
}
