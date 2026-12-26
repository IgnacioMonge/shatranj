; Rutinas completas que ocupan el relleno del nucleo anterior a 0x2121. No dependen de su posicion.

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

; Orden 2: olvidar la ultima jugada del motor (la partida retrocede una decision).
; Orden 3: partida nueva. El motor no distingue por si mismo deshacer de repetir.
cx_history:
    ld de,cx_ring
    ld b,6*RINGN
    jr nz,cx_forget               ; Z viene de CP 2 en cpu_start
    ld hl,cx_ring+6
    ld bc,6*RINGN-6
    ldir
    ld b,6
cx_forget:
    xor a
cx_wipe:
    ld (de),a
    inc de
    djnz cx_wipe
    ret
