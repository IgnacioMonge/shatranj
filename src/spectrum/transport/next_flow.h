#ifndef NETCHESSZX_SPECTRUM_NEXT_FLOW_H
#define NETCHESSZX_SPECTRUM_NEXT_FLOW_H

#include "spectrum/transport/esp_at.h"
#include "spectrum/platform/text.h"

#ifdef NETCHESSZX_NEXT
/* These helpers are linked locally into DIRECT/MQTT_CONNECT, never resident. */
extern uint8_t net_uart_flow_supported(void);
extern void net_uart_flow_enable(void);
extern void net_uart_flow_disable(void);
extern char line_buf[];

static const char spectrum_next_at_ping[] = "AT";
static const char spectrum_next_at_uart_115200[] = "AT+UART_CUR=115200,8,1,0,0";

static uint8_t spectrum_next_flow_cmd(const char *cmd, uint16_t frames)
{
    /* The generic AT recovery accepts a reboot banner; negotiation needs its ACK. */
    return (uint8_t)(spectrum_net_at_cmd(cmd, frames) && spectrum_streq(line_buf, "OK"));
}

static uint8_t spectrum_next_negotiate_flow(void)
{
    net_uart_flow_disable();
    if (!net_uart_flow_supported()) {
        return 1u;
    }
    if (spectrum_next_flow_cmd("AT+UART_CUR=115200,8,1,0,3", 30u)) {
        net_uart_flow_enable();
        if (spectrum_next_flow_cmd(spectrum_next_at_ping, 8u)) {
            return 1u;
        }
    }
    /* A lost reply can still mean the ESP changed: restore and verify both ends. */
    net_uart_flow_disable();
    return (uint8_t)(spectrum_next_flow_cmd(spectrum_next_at_uart_115200, 30u) &&
                     spectrum_next_flow_cmd(spectrum_next_at_ping, 8u));
}

static uint8_t spectrum_next_ensure_command_mode(void)
{
    return (uint8_t)(spectrum_net_ensure_command_mode() &&
                     spectrum_next_negotiate_flow());
}
#else
#define spectrum_next_ensure_command_mode spectrum_net_ensure_command_mode
#endif

#endif
