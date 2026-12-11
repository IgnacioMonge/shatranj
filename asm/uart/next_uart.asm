; Shatranj SDCC/IY ABI and recovery policy over the vendored UartZX Next core.
SECTION code_user

PUBLIC _net_uart_init, _net_uart_send, _net_uart_rx_error
PUBLIC _net_uart_read, _net_uart_ready, _net_uart_ready_fast
PUBLIC _net_uart_direct_idle_ticks, _net_uart_hard_reset
PUBLIC _net_uart_set_baud_230400
PUBLIC _net_uart_tx_failed, _net_uart_tx_budget
EXTERN _spectrum_uart_background_pump

INCLUDE "asm/vendor/uartzx/src/next_core_try.inc"
INCLUDE "asm/vendor/uartzx/src/next_baud_230400.inc"
INCLUDE "asm/vendor/uartzx/src/next_try_write.inc"

DEFC _net_uart_rx_error = uart_rx_errors
DEFC _net_uart_tx_failed = uart_tx_failed
DEFC _net_uart_ready_fast = _net_uart_ready

_net_uart_init:
    call uart_init
    ld hl, 4096
    ld (_net_uart_tx_budget), hl
    ; Session pacing is application policy, independent of the baud table.
    di
    ld bc, NEXTREG_SELECT
    ld a, 0x05
    out (c), a
    inc b
    in a, (c)
    ei
    and 4
    ld a, 75
    jr z, next_uart_store_idle_ticks
    ld a, 90
next_uart_store_idle_ticks:
    ld (_net_uart_direct_idle_ticks), a
    ret

; fastcall L input, L=0 queued / L=1 failed. Shared transaction budget.
; Service RX on every attempt; RX faults never truncate TX.
_net_uart_send:
    ld a, (uart_tx_failed)
    or a
    jr nz, next_uart_send_failed
next_uart_send_attempt:
    push hl
    ld hl, (_net_uart_tx_budget)
    ld a, h
    or l
    jr z, next_uart_send_exhausted
    dec hl
    ld (_net_uart_tx_budget), hl
    call _spectrum_uart_background_pump
    pop hl
    ld a, l
    call uart_try_write
    jr c, next_uart_send_attempt
    ld l, 0
    ret
next_uart_send_exhausted:
    pop hl
    inc a
    ld (uart_tx_failed), a
next_uart_send_failed:
    ld l, 1
    ret

; Raw status poll also serves the bounded discard under a latched RX fault.
; Platform ready/read gate delivery; every status reader captures clear-on-read bits.
_net_uart_ready:
    ld bc, UART_TX
    in a, (c)
    and UART_STATUS_MASK
    cp UART_RX_OVERFLOW
    call nc, uart_latch_rx_error
    and 1
    ld l, a
    ret

_net_uart_read:
    call uart_read_raw
    ld l, a
    ret c
    ld l, 0
    ret

_net_uart_set_baud_230400:
    ld hl, uart_baud_230400
    jp uart_set_baud

; Last-resort ESP reset through NextReg 0x02 bit 7.
; Uses ROM IM1 frame interrupts and returns with interrupts enabled. The CRT
; selects IM1 only on its exit path, so establish it here before either EI.
_net_uart_hard_reset:
    di
    im 1
    ld bc, NEXTREG_SELECT
    ld a, NEXTREG_RESET
    out (c), a
    ld bc, NEXTREG_DATA
    ld a, 0x80
    out (c), a
    ei
    ld b, 25
next_uart_reset_hold:
    halt
    djnz next_uart_reset_hold

    di
    ld bc, NEXTREG_SELECT
    ld a, NEXTREG_RESET
    out (c), a
    ld bc, NEXTREG_DATA
    xor a
    out (c), a
    ei
    ld b, 180
next_uart_reset_boot:
    halt
    djnz next_uart_reset_boot
    ret

SECTION bss_user
INCLUDE "asm/vendor/uartzx/src/next_vars.inc"
_net_uart_tx_budget: DEFW 0

SECTION data_user
; Two-frame DIRECT read timeouts per three seconds, refreshed by init.
_net_uart_direct_idle_ticks: DEFB 75
