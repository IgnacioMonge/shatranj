IFDEF DIVMMC_GAME_SP
; Sample every fourth node or root table block. Keep DI out of normal play:
; four stale samples only request a check, never open the menu by themselves.
cx_sample_frame:
    ld hl,cx_samples
    ld a,(0x5c78)
cx_frame:
    cp 0
    ld (cx_frame+1),a
    jr nz,cx_fresh
    dec (hl)
    ret nz
cx_fresh:
    ld (hl),4                     ; keeps Z: the fourth stale sample
    ret nz
    jp trace_nmi
cx_samples:
    defb 4
ENDIF
