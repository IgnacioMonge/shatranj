/* Shared body keeps host coverage identical after the Next overlay move. */
#define MQTT_STREAM_ACTIVE 0x01u

uint8_t mqtt_enter_stream_mode(void)
{
    mqtt_stream_active = 0u;
    mqtt_stream_len = 0u;
    mqtt_discard_remaining = 0u;
#ifdef NETCHESSZX_SPECTRANEXT
    mqtt_stream_active = MQTT_STREAM_ACTIVE;
    return 1u;
#else
    if (!spectrum_net_at_cmd("AT+CIPMODE=1", WAIT_MED)) {
        goto fail;
    }

    reset_line_buf();
    if (!spectrum_uart_send_string("AT+CIPSEND") ||
        !spectrum_uart_send_crlf()) {
        goto fail;
    }
    if (!wait_for_prompt(WAIT_MED)) {
        goto fail;
    }

    reset_line_buf();
    mqtt_stream_active = MQTT_STREAM_ACTIVE;
    return 1u;

fail:
    mqtt_abort_stream_mode();
    return 0u;
#endif
}
