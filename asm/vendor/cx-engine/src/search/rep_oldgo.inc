cx_oldgo:
    ld hl,cx_ring+6
    bit 0,(ix+S_PLY)
    jr nz,cx_old_set
    ld hl,cx_ring+9
cx_old_set:
    ld de,6
    ld b,RINGN-1
cx_old:
    ld a,(hl)
    cp c
    call z,cx_same
    jr z,cx_draw
    add hl,de
    djnz cx_old
IFDEF QCAP_IN_P14
    jp cx_table
ELSE
    jr cx_table
ENDIF
; Repite un antepasado de este camino, en el ply 2B-2 (o 2B-1 si este es impar).
; La raiz esta en todos los caminos y no condiciona la nota.
cx_cycle:
    ld a,(ix+S_PLY)
    and 1
    add a,b
    add a,b
    sub 2
    jr z,cx_draw
    ld hl,cx_dep
    cp (hl)
    jr nc,cx_draw
    ld (hl),a
cx_draw:
    ASSERT P_CONTEMPT == 0        ; la misma nota que el ahogado
    scf
    jp cn_draw_value
