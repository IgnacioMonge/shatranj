/* MQTT_CONNECT owns the Next copy; SpectraNext keeps it in esp_at.c. */
#ifndef ESP_PROMPT_ASM
#if defined(NETCHESSZX_SDCC_IY) && !defined(NETCHESSZX_HOST_TEST)
#define ESP_PROMPT_ASM 1
#else
#define ESP_PROMPT_ASM 0
#endif
#endif

#if !ESP_PROMPT_ASM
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
#else
typedef char esp_prompt_asm_contract['>' == 0x3e ? 1 : -1];

uint8_t wait_for_prompt(uint16_t frames) NETCHESSZX_FASTCALL __naked
{
    (void)frames;
#asm
wfp_frame:
    ld a,h
    or l
    ret z
    dec hl
    push hl
    ld b,255
wfp_rx:
    push bc
    call _spectrum_uart_ready
    ld a,l
    or a
    jr z,wfp_after_rx
    call _spectrum_uart_read
    pop bc
    ld a,l
    cp 0x3e
    jr nz,wfp_next_rx
    pop hl
#ifdef NETCHESSZX_NEXT
    call _spectrum_uart_error
    ld a,l
    sub 1
    sbc a,a
    and 1
    ld l,a
#else
    ld l,1
#endif
    ret
wfp_next_rx:
    djnz wfp_rx
    jr wfp_end_frame
wfp_after_rx:
    pop bc
wfp_end_frame:
#ifdef NETCHESSZX_NEXT
    call _spectrum_uart_error
    ld a,l
    or a
    jr z,wfp_wait
    pop hl
    ld l,0
    ret
wfp_wait:
#endif
    call _net_wait_frame
    pop hl
    jr wfp_frame
#endasm
}
#endif
