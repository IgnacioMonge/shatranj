; Evaluacion preparada en la raiz. Sustituye a las tablas de fabrica con vectores por peon y rey.
; Cada casilla de cada tipo de pieza recibe, para cada bando:
;   1. las filas de filas.inc y filas3.inc (tres fases, segun las piezas que quedan),
;   2. la suma de una ventana de 15 x 15 por cada peon y rey de la raiz (datos en relac.inc),
;   3. los peones pasados segun la fila y la distancia de los reyes a la casilla de delante.
; La busqueda solo lee las tablas: nada de esto cuesta ciclos en los nodos.
; Las sumas van modulo 256; ev_fix recorta los dos extremos que pueden salirse.
ELIST       EQU ARENA + 0x400     ; listas: vista*64 + ancla*16, con la cuenta delante. Anclas: peon, rey, peon rival, rey rival
EFILE       EQU ELIST + 0x80      ; fila del peon rival mas avanzado por columna, con un margen a cada lado
ECODE       EQU ELIST + 0x90      ; los 16 valores de la fase
EWIN        EQU ARENA + 0x300     ; ventana expandida: 15 filas de 16 B
ASSERT (ELIST & 255) == 0 && (EWIN & 255) == 0 && (ECODE & 15) == 0

cpu_prepare:
    ld hl,ELIST
    ld de,ELIST+1
    ld bc,127
    ld (hl),b
    ldir
    ld de,cpu_input
    ld bc,0x4000                  ; B casillas, C piezas que quedan
ev_cell:
IF P_NNC
    ld a,(de)
    and 0x20
    ld l,a
    ld a,(de)
    and 0xdf
ELSE
    ld a,(de)
    ld l,0
    bit 5,a
    jr z,ev_upper
    ld l,32
ev_upper:
    and 0xdf
ENDIF
    cp 'P'
    jr z,ev_anchor
    cp 'K'
    jr nz,ev_mass
    set 4,l
ev_anchor:
    push de
    ld a,e
    sub cpu_input & 255
    ld e,a
    and 0x38
    add a,e
    ld e,a                        ; fila * 16 + columna
    ld h,ELIST / 256
    push hl
    call ev_put
    pop hl
    ld a,l
    xor 0x60                      ; la vista de las negras, con propio y rival cambiados
    ld l,a
    ld a,e
    xor 0x70
    ld e,a
    call ev_put
    pop de
    jr ev_next
ev_mass:
IF P_NNC
    cp 'N'
    jr z,ev_one
    cp 'B'
    jr z,ev_one
    cp 'R'
    jr z,ev_two
    cp 'Q'
    jr nz,ev_next
    inc c
    inc c
ev_two:
    inc c
ev_one:
    inc c
ELSE
    cp 'Q'
    jr nz,ev_rook
    inc c
    inc c
    jr ev_two
ev_rook:
    cp 'R'
    jr z,ev_two
    cp 'N'
    jr z,ev_one
    cp 'B'
    jr nz,ev_next
    jr ev_one
ev_two:
    inc c
ev_one:
    inc c
ENDIF
ev_next:
    inc de
    djnz ev_cell
    ld a,c
    ld hl,ce_default
    ld de,er_mg
    cp 14
    jr nc,ev_phase
    ld hl,ce_endgame
    ld de,er_eg
    cp 7
    jr nc,ev_phase
    ld hl,ce_final
    ld de,er_fin
ev_phase:
    push de
IFDEF RELAC_FETCH
    call ev_fetch_relac
ELSE
    call ce_unpack
ENDIF
    pop hl
    push hl
    ld bc,9
    add hl,bc
    ld de,ECODE
    ld c,16
    ldir

; Ventanas. Cada bloque: ancla * 16 + tipo, desplazamiento y filas de 8 nibbles (|dx| 0..7): dy -6..6 con
; peones, que nunca estan en la primera ni en la ultima fila, y dy -7..7 con reyes.
    ld b,(hl)
    inc hl
ev_block:
    push bc
    ld a,(hl)
    inc hl
    ld (ev_which+1),a
IF P_NNC
    ld c,(hl)
    inc hl
    ld d,ECODE / 256
    ld b,15
    and 16
    ld a,7
    jr nz,ev_king
    ld a,16+7
    ld b,13
ev_king:
    exx
    ld h,EWIN / 256
    ld l,a
    ld d,h
    exx
ev_row:
    exx
    ld e,l
    exx
    push bc
    ld b,4
ev_byte:
    ld a,(hl)
    rrca
    rrca
    rrca
    rrca
    and 15
    or ECODE & 255
    ld e,a
    ld a,(de)
    add a,c
    exx
    ld (hl),a
    inc l
    ld (de),a
    dec e
    exx
    ld a,(hl)
    inc hl
    and 15
    or ECODE & 255
    ld e,a
    ld a,(de)
    add a,c
    exx
    ld (hl),a
    inc l
    ld (de),a
    dec e
    exx
    djnz ev_byte
    pop bc
    exx
    ld a,l
    add a,8
    ld l,a
    exx
    djnz ev_row
ELSE
    ld de,EWIN+7
    ld b,15
    and 16
    jr nz,ev_king
    ld e,16+7
    ld b,13
ev_king:
    ld a,(hl)
    inc hl
    ld (ev_off+1),a
ev_row:
    ld c,e
    push bc
    ld b,4
ev_byte:
    ld a,(hl)
    rrca
    rrca
    rrca
    rrca
    call ev_nibble
    ld a,(hl)
    call ev_nibble
    inc hl
    djnz ev_byte
    pop bc
    ld a,e
    add a,8
    ld e,a
    djnz ev_row
ENDIF
    push hl
IFDEF CX_POLL_ROOT
    call cx_sample_frame          ; building the root tables takes several frames
    ld c,b                         ; B = 0 after DJNZ
ELSE
    ld c,0                        ; bit 6: vista en las listas; bit 1: bando en cw_addr
ENDIF
ev_view:
ev_which:
    ld a,0
    ld e,a
    and 0x30
    ld l,a
    ld a,c
    and 0x40
    add a,l
    ld l,a
    ld h,ELIST / 256
    ld a,e
    call ev_table                 ; DE = tabla del tipo
    ld b,(hl)
    inc b
    jr ev_enter
ev_each:
    inc l
    push hl
    push bc
    push de
    ld a,0x77
    sub (hl)
    ld h,EWIN / 256
    ld l,a
    ex de,hl
    ld b,8
ev_line:
    ld a,(de)
    add a,(hl)
    ld (hl),a
    inc l
    inc e
    ld a,(de)
    add a,(hl)
    ld (hl),a
    inc l
    inc e
    ld a,(de)
    add a,(hl)
    ld (hl),a
    inc l
    inc e
    ld a,(de)
    add a,(hl)
    ld (hl),a
    inc l
    inc e
    ld a,(de)
    add a,(hl)
    ld (hl),a
    inc l
    inc e
    ld a,(de)
    add a,(hl)
    ld (hl),a
    inc l
    inc e
    ld a,(de)
    add a,(hl)
    ld (hl),a
    inc l
    inc e
    ld a,(de)
    add a,(hl)
    ld (hl),a
    inc l
IF P_NNC
    ld a,e
    add a,9
ELSE
    inc e
    ld a,e
    add a,8
ENDIF
    ld e,a
    djnz ev_line
    pop de
    pop bc
    pop hl
ev_enter:
    djnz ev_each
    ld a,c
    xor 0x42
    ld c,a
    jr nz,ev_view
    pop hl
    pop bc
    dec b
    jp nz,ev_block

; Peones pasados. IY = parametros de la fase: valor por fila propia 2..7, peso de la distancia del rey
; rival, del propio y de una pieza rival delante.
    pop iy
    ld c,0
ev_pview:
    ld hl,EFILE
    ld b,10
ev_clear:
    ld (hl),8
    inc l
    djnz ev_clear
    ld a,c
    and 0x40
    add a,17
    ld l,a
    ld a,(hl)
    ld (ev_mine+1),a
    ld a,l
    add a,32
    ld l,a
    ld a,(hl)
    ld (ev_theirs+1),a
    ld a,l
    sub 17
    ld l,a
    ld b,(hl)
    inc b
    jr ev_penter
ev_pawn:
    inc l
    ld a,(hl)
    ld d,a
    push hl
    and 7
    add a,(EFILE & 255)+1
    ld l,a
    ld a,d
    rrca
    rrca
    rrca
    rrca
    and 7
    cp (hl)
    jr nc,ev_behind
    ld (hl),a
ev_behind:
    pop hl
ev_penter:
    djnz ev_pawn
    xor a
    call ev_table
    ld (ev_dest+1),de
    ld b,8                        ; columna B - 1
ev_file:
    ld hl,EFILE-1
    ld a,l
    add a,b
    ld l,a
    ld a,(hl)
    inc l
    cp (hl)
    jr c,ev_min1
    ld a,(hl)
ev_min1:
    inc l
    cp (hl)
    jr c,ev_min2
    ld a,(hl)
ev_min2:
    inc a
    ld (ev_limit+1),a
    ld d,0                        ; fila - 1, la de la casilla de delante
ev_rank:
    ld a,d
    inc a
    cp 7
    jr z,ev_filedone
ev_limit:
    cp 0
    jr z,ev_filedone
    call ev_passer
    inc d
    jr ev_rank
ev_filedone:
    djnz ev_file
    ld a,c
    xor 0x42
    ld c,a
    jr nz,ev_pview

; Las sumas van modulo 256: un peon por debajo de cero queda en cero y una dama por encima de 255 en 255.
ev_fix:
    xor a
    call ev_table
    ld b,64
ev_fixp:
    ld a,(de)
    cp 192
    jr c,ev_fixp2
    xor a
    ld (de),a
ev_fixp2:
    inc e
    djnz ev_fixp
    ld a,4
    call ev_table
    ld b,64
ev_fixq:
    ld a,(de)
    cp 80
    jr nc,ev_fixq2
    ld a,255
    ld (de),a
ev_fixq2:
    inc e
    djnz ev_fixq
    ld a,c
    xor 2
    ld c,a
    jr nz,ev_fix
    ret

; D = fila - 1 (0..5), B = columna + 1. Suma el valor del pasado en la tabla de peones.
ev_passer:
    push bc
    dec b
    ld a,5
    sub d
    ld (ev_rowval+2),a
    ld a,d
    rlca
    rlca
    rlca
    rlca
    or b
    ld e,a                        ; casilla de delante
    xor a
    ld l,a
    ld a,d
    cp 4
    jr nc,ev_plain                ; filas propias 2 y 3: solo el valor de la fila
    ; pieza rival (no peon) en la casilla de delante
    ld a,e
    and 0x70
    rrca
    ld l,a
    ld a,e
    and 7
    or l
    bit 1,c
    jr z,ev_look
    xor 0x38
ev_look:
    add a,cpu_input & 255
    ld l,a
    ld h,cpu_input / 256
    ld a,(hl)
    bit 1,c
    jr z,ev_case
    xor 0x20                      ; rival en minusculas para los dos bandos
ev_case:
    ld l,0
    cp 'a'
    jr c,ev_free
    cp 'p'
    jr z,ev_free
    ld l,(iy+8)
ev_free:
ev_theirs:
    ld a,0
    ld h,(iy+6)
    call ev_span
ev_mine:
    ld a,0
    ld h,(iy+7)
    call ev_span
    ; por (fila propia - 3) / 2
    ld a,4
    sub d
    ld b,a
    xor a
ev_times:
    add a,l
    djnz ev_times
    sra a
    ld l,a
ev_plain:
ev_rowval:
    ld a,(iy+0)
    add a,l
    ld c,a
    ; fila * 8 + columna de la casilla del peon
    ld a,e
    and 0x70
    rrca
    ld l,a
    ld a,e
    and 7
    or l
    add a,8
ev_dest:
    ld hl,0
    add a,l
    ld l,a
    ld a,(hl)
    add a,c
    ld (hl),a
    pop bc
    ret

ev_put:
    inc (hl)
    ld a,(hl)
    add a,l
    ld l,a
    ld (hl),e
    ret

; A = tipo en los bits 0..2, C bit 1 = bando. DE = tabla. Conserva BC, HL.
ev_table:
    and 7
    add a,a
    add a,a
    bit 1,c
    jr z,ev_tside
    add a,2
ev_tside:
    push hl
    add a,cw_addr & 255
    ld l,a
    ld h,cw_addr / 256
    ld e,(hl)
    inc l
    ld d,(hl)
    pop hl
    ret

IF P_NNC == 0
; A = nibble en los bits 0..3. Escribe su valor en las dos columnas simetricas y las separa.
ev_nibble:
    push hl
    and 15
    or ECODE & 255
    ld l,a
    ld h,ECODE / 256
    ld a,(hl)
ev_off:
    add a,0
    ld h,d
    ld l,e
    ld (hl),a
    ld l,c
    ld (hl),a
    inc e
    dec c
    pop hl
    ret
ENDIF
