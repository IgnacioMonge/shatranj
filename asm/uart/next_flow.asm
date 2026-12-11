; Cold Next flow controls, linked only into DIRECT and MQTT_CONNECT overlays.
SECTION code_user

PUBLIC _net_uart_flow_enable, _net_uart_flow_disable, _net_uart_flow_supported

UART_SELECT EQU 0x153B
UART_FRAME EQU 0x163B
NEXTREG_SELECT EQU 0x243B

INCLUDE "asm/vendor/uartzx/src/next_flow.inc"

; Cold overlays own interrupts: all private controls return with IFF disabled.
_net_uart_flow_enable:
    di
    jp uart_flow_enable
_net_uart_flow_disable:
    di
    jp uart_flow_disable

; NextReg 0x0F: exactly 0x02 identifies the supported Issue4 board.
; Unknown boards stay off; preserve selector, owning DI across the register pair.
_net_uart_flow_supported:
    di
    ld bc, NEXTREG_SELECT
    in d, (c)
    ld a, 0x0F
    out (c), a
    inc b
    in a, (c)
    ld l, 0
    cp 2
    jr nz, next_uart_flow_board_done
    inc l
next_uart_flow_board_done:
    dec b
    out (c), d
    ret
