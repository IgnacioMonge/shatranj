#include "spectrum/platform/platform.h"
#include "spectrum/platform/uart.h"
#include "spectrum/lowram_map.h"
#include "spectrum/board3d_caps.h"

#ifdef NETCHESSZX_SPECTRANEXT
extern void spectrum_net_background_drain(void);
#else
extern void net_uart_init(void);
extern uint8_t net_uart_send(uint8_t c) NETCHESSZX_FASTCALL;
extern uint8_t net_uart_ready(void);
extern uint8_t net_uart_read(void);
#ifdef NETCHESSZX_NEXT
extern uint8_t net_uart_rx_error;
extern void net_uart_hard_reset(void);
extern void net_uart_set_baud_230400(void);
extern uint16_t net_uart_tx_budget;
#endif
#endif

#if defined(NETCHESSZX_SPECTRANEXT) && !defined(NETCHESSZX_HOST_TEST)
extern void spectrum_spxn_frame_wait(void);
#endif

#ifndef NETCHESSZX_HOST_TEST
void spectrum_frame_wait(void)
{
#ifdef NETCHESSZX_SDCC_IY
/* FILEUI calls this compiler helper through the resident symbol map. Keep
   the existing runtime dependency even if resident C no longer pulls it in.
   The exported alias emits no instructions or data. The bcix variant is only
   pulled by the SpectraNext TIME overlay (driver spxtime.c); scoping it keeps
   Classic and Next residents byte-identical. */
#asm
    EXTERN ____sdcc_2_copy_src_mhl_dst_deix
    PUBLIC netchesszx_overlay_copy2_runtime
    defc netchesszx_overlay_copy2_runtime = ____sdcc_2_copy_src_mhl_dst_deix
#endasm
#ifdef NETCHESSZX_SPECTRANEXT
#asm
    EXTERN ____sdcc_2_copy_src_mhl_dst_bcix
    PUBLIC netchesszx_overlay_copy2_bcix_runtime
    defc netchesszx_overlay_copy2_bcix_runtime = ____sdcc_2_copy_src_mhl_dst_bcix
#endasm
#endif
#endif
#if defined(NETCHESSZX_SPECTRANEXT)
    spectrum_spxn_frame_wait();
#else
    /* Next's ROM IM1 expects IY=$5C3A while interrupts are enabled. Classic
       uses a resident IM2 frame ISR, but keeps the same sdcc_iy contract for
       shared live-interrupt code. Handwritten ASM that borrows IY must run
       under DI and restore it before any EI path. */
#asm
    EXTERN _spectrum_input_frame_tick
    EXTERN _spectrum_audio_step
    ei
    halt
    push af
    push bc
    push de
    push hl
    call _spectrum_input_frame_tick
    call _spectrum_audio_step
#ifdef NETCHESSZX_BOARD_3D
    EXTERN next3d_present
    call next3d_present
#endif
    pop hl
    pop de
    pop bc
    pop af
#endasm
#endif
}
#endif

#ifdef NETCHESSZX_SPECTRANEXT
void spectrum_uart_background_pump(void)
{
    spectrum_net_background_drain();
}
#else
/* RX ring under the UART wrappers. Calls to spectrum_uart_background_pump()
   stockpile pending HW bytes during multi-frame UI waits and between selected
   esxDOS calls. The pump does not run inside a synchronous esxDOS RST 8; the
   Classic UART-ESP setup relies on its required CTS flow control there.
   Readers drain the ring first via the wrappers below, so byte order is
   preserved and every consumer (DIRECT overlay, esp_at line parser, MQTT
   stream) is covered without changes. Lives in the reclaimed printer buffer
   (see lowram_map.h) so it costs no BSS; indices are uint8_t, so 256 is the
   ceiling. */
#define SPECTRUM_UART_RING_SIZE NETCHESSZX_LOWRAM_UART_RING_SIZE
#ifdef NETCHESSZX_FIXED_LOW_RAM
static __at(NETCHESSZX_LOWRAM_UART_RING_ADDR) uint8_t uart_ring[SPECTRUM_UART_RING_SIZE];
#else
static uint8_t uart_ring[SPECTRUM_UART_RING_SIZE];
#endif
uint8_t uart_ring_head;
uint8_t uart_ring_tail;

#ifdef NETCHESSZX_NEXT
void spectrum_uart_tx_begin(void)
{
    net_uart_tx_budget = 4096u;
}
#endif

#define uart_ring_next(i) ((uint8_t)(((uint8_t)(i) + 1u) & (SPECTRUM_UART_RING_SIZE - 1u)))

#ifndef UART_PUMP_ASM
#if defined(NETCHESSZX_NEXT) && defined(NETCHESSZX_SDCC_IY) && \
    defined(NETCHESSZX_FIXED_LOW_RAM) && !defined(NETCHESSZX_HOST_TEST)
#define UART_PUMP_ASM 1
#else
#define UART_PUMP_ASM 0
#endif
#endif

void spectrum_uart_background_pump(void)
#if UART_PUMP_ASM
__naked
{
    /* C body below: stop before consuming a byte when the ring is full. */
#asm
uart_pump_next:
    call _net_uart_ready
    ld a,l
    or a
    ret z
    ld a,(_net_uart_rx_error)
    or a
    ret nz
    ld hl,_uart_ring_tail
    ld a,(hl)
    inc a
    ld c,a
    ld a,(_uart_ring_head)
    cp c
    ret z
    push bc
    ld l,(hl)
    ld h,+(_uart_ring / 256)
    push hl
    call _net_uart_read
    ld a,l
    pop hl
    ld (hl),a
    pop bc
    ld a,c
    ld (_uart_ring_tail),a
    jr uart_pump_next
#endasm
}
#else
{
    uint8_t next;

    while (net_uart_ready()) {
#ifdef NETCHESSZX_NEXT
        if (net_uart_rx_error) {
            break;
        }
#endif
        next = uart_ring_next(uart_ring_tail);
        if (next == uart_ring_head) {
            break; /* full: the backend retains any prefetched byte */
        }
        uart_ring[uart_ring_tail] = net_uart_read();
        uart_ring_tail = next;
    }
}
#endif

void spectrum_uart_init(void)
{
    uart_ring_head = 0u;
    uart_ring_tail = 0u;
    net_uart_init();
}

#ifdef NETCHESSZX_NEXT
void spectrum_uart_set_baud_230400(void)
{
    spectrum_uart_init();
    net_uart_set_baud_230400();
}

uint8_t spectrum_uart_error(void)
{
    return net_uart_rx_error;
}

void spectrum_uart_hard_reset(void)
{
    net_uart_hard_reset();
}
#endif

#if defined(NETCHESSZX_NEXT) || defined(NETCHESSZX_SPECTRANEXT) || defined(NETCHESSZX_HOST_TEST)
#include "spectrum/platform/uart_flush.inc"
#endif

uint8_t spectrum_uart_send_string(const char *s) NETCHESSZX_FASTCALL
{
#ifdef NETCHESSZX_NEXT
    spectrum_uart_tx_begin(); /* shared by command, CRLF and any CIPSEND body */
#endif
    while (*s != '\0') {
        if (net_uart_send((uint8_t)*s++) != 0u) {
            return 0u;
        }
    }
    return 1u;
}

uint8_t spectrum_uart_send_bytes(const uint8_t *data, uint8_t len)
{
    while (len-- != 0u) {
        if (net_uart_send(*data++) != 0u) {
            return 0u;
        }
    }
    return 1u;
}

uint8_t spectrum_uart_send_crlf(void)
{
#ifdef NETCHESSZX_NEXT
    static const uint8_t crlf[] = {'\r', '\n'};
    return spectrum_uart_send_bytes(crlf, 2u);
#else
    if (net_uart_send('\r') != 0u) {
        return 0u;
    }
    return (uint8_t)(net_uart_send('\n') == 0u);
#endif
}

#if defined(NETCHESSZX_SDCC_IY) && defined(NETCHESSZX_FIXED_LOW_RAM) && \
    !defined(NETCHESSZX_HOST_TEST)
typedef char uart_ring_native_contract[
    SPECTRUM_UART_RING_SIZE == 0x100u &&
    (NETCHESSZX_LOWRAM_UART_RING_ADDR & 0xffu) == 0u ? 1 : -1];
/* The C bodies below, sharing one block: the page-aligned 256-byte ring
   indexes with H = page and wraps with INC; Next masks the backend result
   with the RX error latch exactly as the C does. */
uint8_t spectrum_uart_ready(void) __naked
{
#asm
    PUBLIC _spectrum_uart_read
#endasm
#ifdef NETCHESSZX_NEXT
#asm
    ld a,(_net_uart_rx_error)
    or a
    jr nz,uart_ring_zero
    ld hl,_uart_ring_head
    ld a,(_uart_ring_tail)
    sub (hl)
    ld l,1
    ret nz
    call _net_uart_ready
uart_ring_mask:
    ld a,(_net_uart_rx_error)
    or a
    ret z
uart_ring_zero:
    ld l,0
    ret
_spectrum_uart_read:
    ld a,(_net_uart_rx_error)
    or a
    jr nz,uart_ring_zero
    ld hl,_uart_ring_head
    ld a,(_uart_ring_tail)
    sub (hl)
    jr z,uart_ring_read_hw
    ld a,(hl)
    inc (hl)
    ld l,a
    ld h,+(_uart_ring / 256)
    ld l,(hl)
    ret
uart_ring_read_hw:
    call _net_uart_read
    jr uart_ring_mask
#endasm
#else
#asm
    ld hl,_uart_ring_head
    ld a,(_uart_ring_tail)
    sub (hl)
    jp z,_net_uart_ready
    ld l,1
    ret
_spectrum_uart_read:
    ld hl,_uart_ring_head
    ld a,(_uart_ring_tail)
    sub (hl)
    jp z,_net_uart_read
    ld a,(hl)
    inc (hl)
    ld l,a
    ld h,+(_uart_ring / 256)
    ld l,(hl)
    ret
#endasm
#endif
}
#else
uint8_t spectrum_uart_ready(void)
{
#ifdef NETCHESSZX_NEXT
    uint8_t ready;
    if (net_uart_rx_error) {
        return 0u;
    }
#endif
    if (uart_ring_head != uart_ring_tail) {
        return 1u;
    }
#ifdef NETCHESSZX_NEXT
    ready = net_uart_ready();
    return net_uart_rx_error ? 0u : ready;
#else
    return net_uart_ready();
#endif
}

uint8_t spectrum_uart_read(void)
{
    uint8_t c;

#ifdef NETCHESSZX_NEXT
    if (net_uart_rx_error) {
        return 0u;
    }
#endif
    if (uart_ring_head != uart_ring_tail) {
        c = uart_ring[uart_ring_head];
        uart_ring_head = uart_ring_next(uart_ring_head);
        return c;
    }
#ifdef NETCHESSZX_NEXT
    c = net_uart_read();
    return net_uart_rx_error ? 0u : c;
#else
    return net_uart_read();
#endif
}
#endif
#endif
