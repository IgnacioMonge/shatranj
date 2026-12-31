IF P_FUT
; Posiciones que una jugada futil podria repetir: las de la partida con el turno del hijo (marca 1 o 4 de
; RMARK) y las del camino a cuatro plies de el (marca 2).
cx_replist:
    ld a,(ix+S_PLY)
    ld d,1
    bit 0,a
    jr z,cx_repeven
    ld d,4
cx_repeven:
    cp 3
    jr c,cx_repset
    set 1,d
    push de
    ld a,0xce                     ; SET 1,(HL)
    call cx_reppath
    pop de
cx_repset:
    ld a,d
    ld (cx_repn),a
    ret
cx_repunmark:
    xor a
    ld (cx_repn),a
    ld a,0x8e                     ; RES 1,(HL)
cx_reppath:
    ld (cx_repop+1),a
    ld a,(ix+S_PLY)
    sub 3
    srl a
    inc a
    ld b,a
    push ix
    pop hl
    ld de,S_ZK-3*FRAME
    add hl,de
    ld de,-2*FRAME
cx_repstep:
    push hl
    ld l,(hl)
    ld h,RMARK / 256
cx_repop:
    set 1,(hl)
    pop hl
    add hl,de
    djnz cx_repstep
    ret
ENDIF
