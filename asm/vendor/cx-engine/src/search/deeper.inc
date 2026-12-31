; Fin de una iteracion: A = profundidad de la siguiente y NZ, o Z si hay que parar.
; LEVEL 5-9: cpu_max = 7 en juego normal, 9 al ponderar y 0x87 tras el acierto.
cx_deeper:
    ld a,(cpu_max)
    and 0x7f
    cp 7
IF P_NN32
    jp nc,nn_clock
ELSE
    jp nc,cx_clock
ENDIF
cx_capped:
    ld hl,cpu_depth
    cp (hl)
    ret z
    ld a,(cpu_score+1)
    cp 0x7e
    ret z
    ld a,(hl)
    inc a
    ret
