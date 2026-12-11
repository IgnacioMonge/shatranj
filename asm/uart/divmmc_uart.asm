; Shatranj SDCC/IY ABI over the vendored UartZX divMMC/ZX-Uno core.
SECTION code_user

PUBLIC _net_uart_init, _net_uart_send, _net_uart_read
PUBLIC _net_uart_ready, _net_uart_ready_fast, uartRead
EXTERN _spectrum_uart_background_pump

INCLUDE "asm/vendor/uartzx/src/divmmc_fast_open.inc"
INCLUDE "asm/vendor/uartzx/src/divmmc_tx_fail.inc"
INCLUDE "asm/vendor/uartzx/src/divmmc_try_write_fast.inc"
INCLUDE "asm/vendor/uartzx/src/divmmc_ready.inc"

DEFC _net_uart_init = uart_init
DEFC uartRead = uart_read
DEFC _net_uart_ready_fast = _net_uart_ready

; fastcall L = pending byte. Each busy sample leaves it unsent.
_net_uart_send:
    ld h, 0                     ; 256 attempts per byte
divmmc_send_attempt:
    call uart_try_write_fast
    jr nc, divmmc_send_ok
    jr z, divmmc_send_failed    ; Z=1: a previous timeout forbids further I/O
    push hl
    call _spectrum_uart_background_pump  ; a full ring leaves RX in hardware
    pop hl
    dec h
    jr nz, divmmc_send_attempt
    call uart_tx_fail
divmmc_send_failed:
    ld l, 1
    ret
divmmc_send_ok:
    ld l, 0
    ret

_net_uart_ready:
    call uart_ready
    ld l, 0
    ret nc
    inc l
    ret

_net_uart_read:
    call uart_read
    ld l, a
    ret c
    ld l, 0
    ret

SECTION bss_user
INCLUDE "asm/vendor/uartzx/src/divmmc_vars.inc"
