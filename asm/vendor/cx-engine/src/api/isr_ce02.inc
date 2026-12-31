eg_slot: defs 5                   ; fichas de rey, caballo, alfil y rey solo
    defs 0x121-($-cpu_entry)
cpu_isr:
    push hl
    CX_HAL_CLOCK_HL
    inc hl
    CX_HAL_CLOCK_WRITE_HL
    pop hl
    ei
    reti
ASSERT cpu_isr-cpu_entry == 0x121
