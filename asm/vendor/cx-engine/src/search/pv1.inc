IF P_KEYS
IFNDEF QCAP_IN_P14
IFNDEF QCAP_IN_P14
IFDEF TT_KEEP
cx_hist_keep:                     ; deshacer y partida nueva cambian el historial del que dependen las notas
    ld a,1                        ; conserva Z para cx_history
    ld (cx_tt_dirty),a
    jp cx_history
ENDIF
cx_reply: defs 4
cx_pv1:   defs 3                  ; origen, destino y promocion, como cpu_pick; justo tras cx_reply
; Si THINK pide la jugada prevista (cpu_keys = 0xff, comprobado en cx_marks) y la raiz
; coincide con cx_reply, publica PV[1], la consume y vuelve sin buscar.
cx_pv1_check:
    ld hl,cx_reply
    ld de,ROOT+S_ZK
    ld b,4
cx_pv1_same:
    ld a,(de)
    cp (hl)
    ret nz
    inc hl
    inc de
    djnz cx_pv1_same
    ld de,cpu_pick                ; HL = cx_pv1, B = 0
    ld c,3
    ldir                          ; HL = cx_pv1 + 3, B = 0
    dec hl
    dec hl
    ld (hl),b                     ; consume PV[1]: impide doble disparo
    call cpu_publish
    jp cpu_return
; La raiz acaba de subir alfa y su jugada sigue hecha. Guarda PV[1] si el hijo subio alfa (bit 2).
cx_pv1_note:
    xor a
    bit 2,(ix+FRAME+S_STAGE)
    jr z,cx_pv1_none
    ld a,(ix+FRAME+S_BM)
    ld c,a
    and 31
    ld l,a
    ld h,BH
    ld a,(hl)
    ld (cx_pv1),a
    ld a,c
    rlca
    rlca
    rlca
    and 7
    ld (cx_pv1+2),a
    ld a,(ix+FRAME+S_BM+1)
cx_pv1_none:
    ld (cx_pv1+1),a
    ret
ENDIF
ENDIF
ENDIF
ENDIF
