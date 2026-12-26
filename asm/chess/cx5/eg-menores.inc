; Dos piezas menores contra rey solo. Con alfil y caballo, o dos alfiles, activa la evaluacion por nodo.
; C = primera ficha + 3.
eg_minors:
    ld hl,(eg_slot+1)             ; L caballo, H alfil, 255 si falta
    ld a,h
    inc a
    jr z,eg_exit
    inc l
    call z,eg_two
    ld l,h
    xor a
    call eg_colour
    dec a                         ; alfil de casillas blancas: reflejar las columnas
    and 7
    ld (eg_flip+1),a
    ld a,c
    and 16
    add a,a
    add a,a
    add a,a
    ld (eg_side+1),a
    ld a,0xc3                     ; JP eg_kbn
    ld (ct_window),a
    ld hl,eg_kbn
    ld (ct_window+1),hl
    xor a
    ld (cx_futtop+1),a
eg_exit:
    jp eg_none

; Falta el alfil o el caballo: tablas.
eg_lost:
    pop hl                        ; vuelta de eg_square
    ld de,0x8000-6                ; aun con +4 de cn_static, peor que repetir (0 blancas, -1 negras)
    jp eg_note

; HL = ficha. B = casilla de la pieza (fila * 16 + columna), HL = la ficha anterior.
eg_square:
    push hl
    ld l,(hl)
    ld h,BH
    ld a,(hl)
    pop hl
    dec l
    sub 0x44
    jp c,eg_lost                  ; capturada: 0x22
eg_flip:
    xor 0
    ld b,a
    ret
