/* MQTT_CONNECT owns the Next copy; Classic and host keep it in esp_at.c. */
uint8_t wait_for_prompt(uint16_t frames) NETCHESSZX_FASTCALL
{
    while (frames-- != 0u) {
        uint8_t budget = 255u;

        while (budget-- != 0u && spectrum_uart_ready()) {
            uint8_t c = spectrum_uart_read();

            if (c == '>') {
#ifdef NETCHESSZX_NEXT
                return (uint8_t)(spectrum_uart_error() == 0u);
#else
                return 1u;
#endif
            }
        }
#ifdef NETCHESSZX_NEXT
        if (spectrum_uart_error()) {
            return 0u;
        }
#endif
        net_wait_frame();
    }
    return 0u;
}
