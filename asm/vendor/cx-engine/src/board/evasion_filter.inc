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
