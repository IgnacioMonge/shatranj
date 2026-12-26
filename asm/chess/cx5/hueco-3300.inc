; Rutinas completas que ocupan el relleno del nucleo anterior a 0x3300. No dependen de su posicion.

; Entradas filtradas del generador. HL = casilla de destino en el tablero.
cx_evq:
    ld a,(cpu_kind)
    cp 6
    jr z,cx_evq_ok
    ld h,MARK / 256
    ld a,(hl)
    ld h,BH
cx_evq_cp:
    cp 0
    ret nz
cx_evq_ok:
    push bc
    ld c,l
    inc h                         ; lo mismo que cg_quiet
    jp cg_quiet+3
cx_evc:
    ex af,af'
    ld a,(cpu_kind)
    cp 6
    jr z,cx_evc_ok
    ld h,MARK / 256
    ld a,(hl)
    ld h,BH
cx_evc_cp:
    cp 0
    ret nz
cx_evc_ok:
    ex af,af'
    and 7
IF P_FQCAP
    jp cg_cap_post
ELSE
    add a,a
    jp cg_capture+3
ENDIF

; C means cutoff (P_FRAISE keeps the score in HL). With C clear, Z means no change.
cpu_raise:
IF P_FRAISE
    ld a,(ix+S_LO)
    sub l
    ld a,(ix+S_LO+1)
    sbc a,h
    jr nc,cr_same
    ld (ix+S_LO),l
    ld (ix+S_LO+1),h
    ld a,l
    sub (ix+S_HI)
    ld a,h
    sbc a,(ix+S_HI+1)
    ccf
    ret c
    or 1                          ; High byte can be zero even on a borrow.
    ret
ELSE
    ld e,(ix+S_LO)
    ld d,(ix+S_LO+1)
    or a
    sbc hl,de
    jr c,cr_same
    ret z
    add hl,de
    ld (ix+S_LO),l
    ld (ix+S_LO+1),h
    ld e,(ix+S_HI)
    ld d,(ix+S_HI+1)
    ex de,hl
    sbc hl,de
    ret nz
    scf
    ret
ENDIF
cr_same:
    xor a
    ret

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
