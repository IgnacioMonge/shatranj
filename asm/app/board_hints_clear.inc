PUBLIC _spectrum_board_clear_legal_hints

_spectrum_board_clear_legal_hints:
    ld hl, SPECTRUM_OVL_HINTS + (SPECTRUM_OVL_HINTS_CLEAR * 256)
    jp _spectrum_overlay_exec_cached
