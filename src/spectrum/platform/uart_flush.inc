#ifndef UART_FLUSH_ASM
#if defined(NETCHESSZX_SDCC_IY) && !defined(NETCHESSZX_HOST_TEST)
#define UART_FLUSH_ASM 1
#else
#define UART_FLUSH_ASM 0
#endif
#endif

#if UART_FLUSH_ASM
/* Fastcall uint16_t frames in HL; discards up to 2048 bytes across frames.
   Vector: tests/tools/test_c2asm_mqtt_connect_inc_ovl.py. */
typedef char uart_flush_asm_check[sizeof(uint16_t) == 2u ? 1 : -1];

void spectrum_uart_flush(uint16_t frames) NETCHESSZX_FASTCALL __naked
{
    (void)frames;
#asm
    ld a,(_uart_ring_tail)
    ld (_uart_ring_head),a
    ld a,h
    or l
    ret z
    ld de,2048
uf_outer:
    ld a,h
    or l
    jr z,uf_drain
    ld a,d
    or e
    jr z,uf_done
uf_drain:
    ld a,d
    or e
    jr z,uf_drain_end
    push hl
    push de
    call _net_uart_ready
    ld a,l
    or a
    jr z,uf_drain_stop
    call _net_uart_read
    pop de
    pop hl
    dec de
    jr uf_drain
uf_drain_stop:
    pop de
    pop hl
uf_drain_end:
    ld a,h
    or l
    jr z,uf_done
    dec hl
    push hl
    push de
    call _spectrum_frame_wait
    pop de
    pop hl
    jr uf_outer
uf_done:
    ld a,(_uart_ring_tail)
    ld (_uart_ring_head),a
#endasm
#ifdef NETCHESSZX_NEXT
#asm
    xor a
    ld (_net_uart_rx_error),a
#endasm
#endif
#asm
    ret
#endasm
}
#else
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
#endif
