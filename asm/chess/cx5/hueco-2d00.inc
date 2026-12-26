; Rutinas completas que ocupan el relleno del nucleo anterior a 0x2d00. No dependen de su posicion.

IF P_FUT
; Parte fija de la clave del hijo para la pieza de tipo cpu_kind en C, color B.
cx_repman:
    ld a,(cpu_kind)
    dec a
    rrca                          ; bit 7: segundo tipo de la pagina
    ld h,a
    and 3
    add a,ZT / 256
    ld (cx_reppage+1),a
    bit 7,h
    ld h,a
    ld a,b
    jr z,cx_repfirst
    xor 8
cx_repfirst:
    ld (cx_repflip+1),a
    xor c
    ld l,a
    ld a,(ix+S_ZK)
    cpl
    xor (hl)
    ld (cx_reppre+1),a
    ret
ENDIF

; Clave de posicion de 32 bits: piezas, turno, enroque y captura al paso. Cada pagina de bytes aleatorios sirve a dos
; tipos de pieza: peon y caballo, alfil y torre, dama y rey. El segundo usa la casilla con el bit 3
; cambiado (columnas 12-3 en vez de 4-11) y las negras, con el bit 7 cambiado. La clave de una
; pieza son los cuatro bytes desde su casilla, con vuelta dentro de la pagina.
; A = pieza, L = casilla. Mezcla en E,D,C,B. Destruye A,HL.
cz_piece:
    dec a
    ld h,a
    and 0x80
    bit 0,h
    jr z,cz_first
    xor 8
cz_first:
    xor l
    ld l,a
    ld a,h
    and 6
    rrca
    add a,ZT / 256
    ld h,a
    ld a,(hl)
    xor e
    ld e,a
    inc l
    ld a,(hl)
    xor d
    ld d,a
    inc l
    ld a,(hl)
    xor c
    ld c,a
    inc l
    ld a,(hl)
    xor b
    ld b,a
    ret

; Posiciones de los ultimos RINGN turnos del motor: [tras su jugada][al empezar a pensar], 24 bits cada una.
; El primer registro es el de esta busqueda. Vive en la pagina que el firmware conserva entre jugadas.
cx_ring:
    defs 6*RINGN
cx_ring_end:

IF P_EVA2=0
cx_evrestore:
    ld hl,0x4dc5                  ; PUSH BC / LD C,L
    ld (cg_quiet),hl
    ld a,0x24                     ; INC H
    ld (cg_quiet+2),a
    ld hl,0x07e6                  ; AND 7
    ld (cg_capture),hl
    ld a,0x87                     ; ADD A,A
    ld (cg_capture+2),a
    ret
ENDIF

gfs_knights:
    ld a,c
    add a,-33
    ld l,a
    call gx_one                   ; conserva L: la pareja esta a dos casillas
    inc l
    inc l
    call gx_one
    ld a,c
    add a,-18
    ld l,a
    call gx_one
    ld a,c
    add a,-14
    ld l,a
    call gx_one
    ld a,c
    add a,14
    ld l,a
    call gx_one
    ld a,c
    add a,18
    ld l,a
    call gx_one
    ld a,c
    add a,31
    ld l,a
    call gx_one
    inc l
    inc l
    call gx_one
    jp cg_next
