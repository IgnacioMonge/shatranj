void spectrum_uart_flush(uint16_t frames) NETCHESSZX_FASTCALL
{
    uint16_t cap = 2048u;

    uart_ring_head = uart_ring_tail;
    if (frames == 0u) {
        return;
    }
    while (frames-- != 0u && cap != 0u) {
        while (cap != 0u && net_uart_ready()) {
            (void)net_uart_read();
            --cap;
        }
        spectrum_frame_wait();
    }
    while (cap != 0u && net_uart_ready()) {
        (void)net_uart_read();
        --cap;
    }
    /* Frame presentation may have pumped input into the ring during this discard. */
    uart_ring_head = uart_ring_tail;
#ifdef NETCHESSZX_NEXT
    net_uart_rx_error = 0u; /* explicit discard establishes a new RX boundary */
#endif
}
