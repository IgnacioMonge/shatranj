; Rutinas completas en el sitio de la tabla IM2 de 0x2d00, que ninguna plataforma usa: cada una
; pone la suya. No dependen de su posicion. cx_mode se escribe.

; B = codigo de jugada (slot), C = destino. Z si es pseudolegal en el tablero actual
; para el bando que mueve. Enroque, promocion y captura al paso devuelven NZ y
; esperan a la lista generada. Conserva BC.
cv_bad:
    or 1
    ret
cx_valid:
    ld a,b
    cp 32
    jr nc,cv_bad
    and 16
    rlca
    rlca
    rlca
    xor (ix+S_COLOR)
    jr nz,cv_bad                  ; slot del otro bando
    ld h,BH
    ld l,b
    ld d,(hl)                     ; origen, o 0x22/0x7f si no hay pieza
    ld l,d
    ld a,(hl)
    xor (ix+S_COLOR)
    ld e,a                        ; tipo 1..6
    dec a
    cp 6
    jr nc,cv_bad
    ld l,c
    ld a,(hl)                     ; ocupante del destino
    or a
    jr z,cv_shape
    cp 0x7f
    jr z,cv_bad
    xor (ix+S_COLOR)
    jp p,cv_bad                   ; pieza propia
cv_shape:
    ld a,e
    dec a
    jr z,cv_pawn
    ld a,c
    sub d
    jr nc,cv_abs
    neg
cv_abs:
    ld l,a                        ; distancia absoluta en el mailbox, 1..119
    ld a,e
    cp 6
    jr z,cv_king
    ld a,l
IF EXT & 255
    add a,ck_vector & 255
ENDIF
    ld l,a
    ld h,ck_vector / 256
    ld a,e
    cp 2
    jr z,cv_knight
    add a,ck_type-cpu_entry
    push hl
    ld l,a
    ld h,0x20
    ld a,(hl)                     ; mascara de alfil, torre o dama
    pop hl
    and (hl)
    jr z,cv_bad
    ld a,(hl)
    rlca
    rlca
    and 3
    jr z,cv_rank
    add a,13
cv_rank:
    inc a                         ; paso 1, 15, 16 o 17
    ld e,a
    ld a,c
    cp d
    jr nc,cv_walk
    ld a,e
    neg
    ld e,a
cv_walk:
    ld h,BH
    ld l,d
cv_step:
    ld a,l
    add a,e
    cp c
    ret z
    ld l,a
    ld a,(hl)
    or a
    jr z,cv_step
    ret                           ; NZ: camino bloqueado
cv_knight:
    ld a,(hl)
    and 4
    jr z,cv_bad
    xor a
    ret
cv_king:
    ld a,l
    cp 1
    ret z
    cp 15
    jr c,cv_bad2
    cp 18
    jr nc,cv_bad2
    xor a
    ret
cv_pawn:
    ld a,c
    and 0xf0
    cp 0x40
    jr z,cv_bad2                   ; promocion
    cp 0xb0
    jr z,cv_bad2
    ld e,-16
    bit 7,(ix+S_COLOR)
    jr z,cv_dir
    ld e,16
cv_dir:
    ld h,BH
    ld l,c
    ld a,c
    sub d
    sub e                         ; 0 avance, -1/+1 captura, e avance doble
    jr z,cv_push
    cp e
    jr z,cv_double
    inc a
    jr z,cv_take
    sub 2
    jr nz,cv_bad2
cv_take:
    ld a,(hl)
    or a
    jr z,cv_bad2                   ; vacia: al paso o nada
    xor a
    ret
cv_push:
    ld a,(hl)
    or a
    ret
cv_double:
    ld a,(hl)
    or a
    ret nz
    ld a,d
    add a,e
    ld l,a
    ld a,(hl)
    or a
    ret nz
    ld a,d
    and 0xf0
    bit 7,e
    jr nz,cv_white
    cp 0x50                       ; negras: fila 7
    ret
cv_white:
    cp 0xa0                       ; blancas: fila 2
    ret
cv_bad2:
    or 1
    ret
cx_mode: defb 0

; Menor prioridad de captura (152 + 16 * victima, o tipo 2..6 si P_FQCAP) que acepta ct_delta con el alfa actual. En B.
cg_floor:
IF P_NN32
    call nn_cg_floor_sub
    ret c
ELSE
    ld a,(ix+S_LO)
    sub (ix+S_VALUE)
    ld c,a
    ld a,(ix+S_LO+1)
    sbc a,(ix+S_VALUE+1)
    ret c
ENDIF
IF P_FQCAP
    ld b,6
    ret nz
    ld a,P_VQ
    cp c
    ret c
    dec b
    ld a,P_VR
    cp c
    ret c
    dec b
    ld a,P_VB
    cp c
    ret c
    dec b
    ld a,P_VN
    cp c
    ret c
    dec b
    ld a,P_VP
    cp c
    ret c
    ld b,0
    ret
ELSE
    ld b,152+6*16
    ret nz
    ld a,P_VQ
    cp c
    ret c
    ld b,152+5*16
    ld a,P_VR
    cp c
    ret c
    ld b,152+4*16
    ld a,P_VB
    cp c
    ret c
    ld b,152+3*16
    ld a,P_VN
    cp c
    ret c
    ld b,152+2*16
    ld a,P_VP
    cp c
    ret c
    ld b,0
    ret
ENDIF
