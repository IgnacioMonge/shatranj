#include "spectrum/platform/uart.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static uint8_t tx_failures;
static uint8_t tx_always_fail;
static unsigned tx_calls;
static uint8_t tx[600];
static unsigned tx_len;
static uint8_t rx[600];
static unsigned rx_pos, rx_len;
static uint8_t pump_during_wait;
static uint8_t continuous_rx;
static unsigned raw_reads;
uint8_t setup_restart_requested;

void spectrum_frame_wait(void)
{
    if (pump_during_wait) {
        rx[rx_len++] = 'R';
        spectrum_uart_background_pump();
    }
}
#ifdef NETCHESSZX_NEXT
uint8_t net_uart_rx_error;
uint8_t net_uart_tx_failed;
uint16_t net_uart_tx_budget;
static unsigned tx_busy;
static uint8_t inject_tx_error, inject_rx_error, inject_read_error;
void net_uart_hard_reset(void) {}
void net_uart_set_baud_230400(void) {}
#endif

void net_uart_init(void)
{
    rx_pos = rx_len = 0u;
#ifdef NETCHESSZX_NEXT
    net_uart_rx_error = 0u;
    net_uart_tx_failed = 0u;
    net_uart_tx_budget = 4096u;
#endif
}

uint8_t net_uart_send(uint8_t c)
{
#ifdef NETCHESSZX_NEXT
    uint8_t ready = 0u;

    if (net_uart_tx_failed) {
        return 1u;
    }
    while (net_uart_tx_budget != 0u) {
        --net_uart_tx_budget;
        spectrum_uart_background_pump();
        ++tx_calls;
        net_uart_rx_error |= inject_tx_error;
        if (tx_busy == 0u) {
            ready = 1u;
            break;
        }
        --tx_busy;
    }
    if (!ready) {
        net_uart_tx_failed = 1u;
        return 1u;
    }
    net_uart_rx_error |= inject_tx_error;
#else
    ++tx_calls;
#endif
    if (tx_always_fail) {
#ifdef NETCHESSZX_NEXT
        net_uart_tx_failed = 1u;
#endif
        return 1u;
    }
    if (tx_failures != 0u) {
        --tx_failures;
#ifdef NETCHESSZX_NEXT
        net_uart_tx_failed = 1u;
#endif
        return 1u;
    }
    tx[tx_len++] = c;
    return 0u;
}

uint8_t net_uart_ready(void)
{
#ifdef NETCHESSZX_NEXT
    net_uart_rx_error |= inject_rx_error;
#endif
    return (uint8_t)(continuous_rx || rx_pos < rx_len);
}

uint8_t net_uart_read(void)
{
    ++raw_reads;
#ifdef NETCHESSZX_NEXT
    net_uart_rx_error |= inject_read_error;
#endif
    return continuous_rx ? 'Q' : (rx_pos < rx_len ? rx[rx_pos++] : 0u);
}

static void check(uint8_t condition, const char *message)
{
    if (!condition) {
        fprintf(stderr, "FAIL: %s\n", message);
        exit(1);
    }
}

int main(void)
{
    static const uint8_t data[] = {'A', 'B'};

    check(spectrum_uart_send_string("AB"), "string TX succeeds");
    check(tx_calls == 2u, "string TX byte count");

    tx_calls = 0u;
    tx_failures = 1u;
    check(!spectrum_uart_send_string("A"), "string TX failure propagates");
    check(tx_calls == 1u, "TX failure is not retried");

    tx_calls = 0u;
    tx_failures = 0u;
    spectrum_uart_init();
    check(spectrum_uart_send_crlf(), "CRLF TX succeeds");
    check(tx_calls == 2u, "CRLF TX byte count");

    tx_calls = 0u;
    tx_failures = 1u;
    check(!spectrum_uart_send_bytes(data, sizeof(data)),
          "backend timeout aborts the block");
    check(tx_calls == 1u, "block timeout is not retried");

    tx_calls = 0u;
    tx_always_fail = 1u;
    spectrum_uart_init();
    check(!spectrum_uart_send_bytes(data, sizeof(data)),
          "persistent TX busy fails");
    check(tx_calls == 1u, "persistent failure aborts first byte");

    tx_always_fail = 0u;
    spectrum_uart_init();
    for (unsigned i = 0; i < sizeof(rx); ++i) rx[i] = (uint8_t)i;
    rx_len = sizeof(rx);
    spectrum_uart_background_pump();
    check(rx_pos == 255u, "ring has 255 usable positions");
    for (unsigned i = 0; i < 200u; ++i)
        check(spectrum_uart_ready() && spectrum_uart_read() == (uint8_t)i,
              "first ring segment including zero");
    spectrum_uart_background_pump();
    for (unsigned i = 200u; i < sizeof(rx); ++i)
        check(spectrum_uart_ready() && spectrum_uart_read() == (uint8_t)i,
              "ring wrap preserves order before hardware tail");
    check(!spectrum_uart_ready() && spectrum_uart_read() == 0u, "empty read");
    spectrum_uart_init();
    pump_during_wait = 1u;
    spectrum_uart_flush(2u);
    pump_during_wait = 0u;
    check(rx_pos == 2u && !spectrum_uart_ready(),
          "flush discards bytes pumped during every frame wait");
    spectrum_uart_init();
    memcpy(rx, "AB", 2u);
    rx_len = 2u;
    setup_restart_requested = 4u;
    spectrum_uart_background_pump();
    check(rx_pos == 0u, "background pump skips HW RX during GAME: CPU");
    rx_len = 0u;
    check(!spectrum_uart_ready(), "paused pump leaves the RX ring empty");
    rx_len = 2u;
    setup_restart_requested = 0u;
    spectrum_uart_background_pump();
    check(rx_pos == 2u && spectrum_uart_ready() &&
          spectrum_uart_read() == 'A' && spectrum_uart_read() == 'B',
          "background pump resumes once GAME: CPU ends");
#ifdef NETCHESSZX_NEXT
    spectrum_uart_init();
    tx_calls = tx_len = 0u;
    tx_busy = 3u;
    memcpy(rx, "\0RX", 3u);
    rx_len = 3u;
    check(spectrum_uart_send_string("AB") && tx_calls == 5u,
          "TX busy retries only the unsent byte");
    check(rx_pos == 3u && spectrum_uart_ready() && spectrum_uart_read() == 0u &&
          spectrum_uart_read() == 'R' && spectrum_uart_read() == 'X',
          "RX including zero progresses before and during TX busy");
    check(tx_len == 2u && memcmp(tx, "AB", 2u) == 0,
          "busy retries do not duplicate TX data");

    spectrum_uart_init();
    tx_calls = tx_len = 0u;
    tx_busy = 4093u;
    check(spectrum_uart_send_string("A") && spectrum_uart_send_crlf(),
          "command and CRLF can consume the global transaction budget");
    check(!spectrum_uart_send_bytes(data, sizeof(data)) && tx_calls == 4096u,
          "payload cannot replenish the shared command budget");
    check(net_uart_tx_failed && tx_len == 3u && memcmp(tx, "A\r\n", 3u) == 0,
          "global timeout latches fail-stop before another byte");
    check(!spectrum_uart_send_string("B") && tx_calls == 4096u,
          "a new command cannot clear TX fail-stop");
    spectrum_uart_flush(1u);
    check(!spectrum_uart_send_crlf(), "RX recovery does not clear TX fail-stop");
    spectrum_uart_init();
    check(spectrum_uart_send_string("C"), "explicit initialization recovers TX");

    spectrum_uart_init();
    tx_calls = tx_len = 0u;
    tx_busy = 4097u;
    check(!spectrum_uart_send_string("A") && tx_calls == 4096u && tx_len == 0u,
          "persistent TX busy has a finite whole-transaction budget");
    tx_busy = 0u;

    spectrum_uart_init();
    rx_len = 4u;
    spectrum_uart_background_pump();
    net_uart_rx_error = 4u;
    check(!spectrum_uart_ready(), "fault suppresses previously buffered bytes");
    check(spectrum_uart_send_string("A"), "RX fault does not prevent TX");
    check(spectrum_uart_error() == 4u, "fault remains sticky");
    spectrum_uart_flush(0u);
    check(spectrum_uart_error() == 4u, "zero-frame flush cannot clear hardware fault");
    continuous_rx = 1u;
    raw_reads = 0u;
    spectrum_uart_flush(20u);
    continuous_rx = 0u;
    check(raw_reads == 2048u && !spectrum_uart_error(),
          "raw discard under a latched error keeps its 2048-byte cap");
    spectrum_uart_set_baud_230400();
    check(!spectrum_uart_error() && !spectrum_uart_ready(),
          "baud probe clears ring and fault through initialization");
    rx_len = 4u;
    inject_rx_error = 0x40u;
    check(!spectrum_uart_ready(), "error discovered during status suppresses ready");
    inject_rx_error = 0u;
    spectrum_uart_flush(1u);
    check(!spectrum_uart_error() && !spectrum_uart_ready(), "explicit discard clears fault");
    net_uart_rx_error = 4u;
    pump_during_wait = 1u;
    spectrum_uart_flush(1u);
    pump_during_wait = 0u;
    check(rx_pos == rx_len && !spectrum_uart_error() && !spectrum_uart_ready(),
          "flush drains HW FIFO bytes arriving during final frame wait under fault");
    inject_tx_error = 4u;
    tx_calls = 0u;
    check(spectrum_uart_send_string("AB") && tx_calls == 2u,
          "RX fault discovered during TX preserves the complete message");
    inject_tx_error = 0u;
    check(spectrum_uart_error() == 4u, "TX poll retains RX fault");
    spectrum_uart_init();
    tx_len = 0u;
    check(spectrum_uart_send_string("AT+CIPSEND=3") && spectrum_uart_send_crlf(),
          "CIPSEND command queued");
    tx_len = 0u;
    tx_busy = 2u;
    inject_tx_error = 0x40u;
    check(spectrum_uart_send_bytes(data, sizeof(data)) &&
          spectrum_uart_send_bytes((const uint8_t *)"\n", 1u),
          "RX fault during busy does not truncate CIPSEND body or newline");
    check(tx_len == 3u && memcmp(tx, "AB\n", 3u) == 0 &&
          spectrum_uart_error() == 0x40u, "complete body retains the RX fault");
    inject_tx_error = 0u;
    spectrum_uart_init();
    check(!spectrum_uart_error(), "init clears fault");
    rx[0] = 'Q';
    rx_len = 1u;
    inject_read_error = 0x40u;
    check(spectrum_uart_read() == 0u && spectrum_uart_error() == 0x40u,
          "uncached read suppresses byte when its status read detects error");
    inject_read_error = 0u;
    spectrum_uart_init();
#endif
    puts("uart platform tests ok");
    return 0;
}
