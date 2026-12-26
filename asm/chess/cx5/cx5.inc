; Rutinas anadidas por CX5.
; Inicio de busqueda: tabla vacia, clave de la raiz e historial de la partida.
cx_begin:
IF P_TT && P_REP
    call cx_depin
ELSE
    ld a,255
    ld (cx_dep),a
ENDIF
IF P_TT
IFDEF TT_PAGE
    call cx_tt_begin
ELSE
    ld hl,TT
    ld de,TT+1
    ld bc,TT_N*8-1
    ld (hl),0
    ldir
ENDIF
ENDIF
    ; La casilla al paso de la entrada solo cuenta si hay un peon que pueda capturar.
    ld a,(ix+S_EP)
    or a
    jr z,cx_epset
    bit 7,(ix+S_COLOR)
    jr z,cx_epup
    sub 32
cx_epup:
    add a,16
    ld l,a                        ; casilla del peon que acaba de avanzar dos
    ld c,(ix+S_COLOR)
    call cx_ep
    jr z,cx_epset
    ld (ix+S_EP),0
cx_epset:
    ld bc,0
    ld d,b
    ld e,b
    ld a,32
cx_root:
    dec a
    push af
    ld l,a
    ld h,BH
    ld l,(hl)
    ld a,l
    cp 0x7f
    jr z,cx_gone
    ld a,(hl)
    call cz_piece
cx_gone:
    pop af
    jr nz,cx_root
    ld a,e
    bit 7,(ix+S_COLOR)
    jr z,cx_white
    cpl
cx_white:
    xor (ix+S_CASTLE)
    ld e,a
    ld (ix+S_ZK),a
    ld a,d
    xor (ix+S_EP)
    ld d,a
    ld (ix+S_ZK+1),a
    ld (ix+S_ZK+2),c
    ld (ix+S_ZK+3),b
    ld hl,cx_ring+6*RINGN-7
    ld de,cx_ring+6*RINGN-1
    ld bc,6*RINGN-6
    lddr
    ld hl,ROOT+S_ZK+2
    ld c,3
    lddr
    ; Sigue en cx_marks.

; Marca en RMARK el primer byte de cada posicion recordada: bit 0 tras jugada propia, bit 2 con el motor al turno.
cx_marks:
    xor a
    ld hl,RMARK
    ld b,a
cx_mkz:
    ld (hl),a
    inc l
    djnz cx_mkz
IF P_FUT
    ld (cx_repn),a                ; una busqueda cortada por el reloj pudo dejarlo activo
ENDIF
    ld de,cx_ring+6
    ld b,RINGN-1
    ld h,RMARK / 256
cx_marknext:
    ld a,(de)
    ld l,a
    set 0,(hl)
    inc de
    inc de
    inc de
    ld a,(de)
    ld l,a
    set 2,(hl)
    inc de
    inc de
    inc de
    djnz cx_marknext
    ld a,(cpu_keys)
    inc a
    ret nz
    ld a,(cx_pv1+1)
    or a
    ret z
    jp cx_pv1_check
; Fin de una iteracion: A = profundidad de la siguiente y NZ, o Z si hay que parar.
; LEVEL 5-9: cpu_max = 7 en juego normal, 9 al ponderar y 0x87 tras el acierto.
cx_deeper:
    ld a,(cpu_max)
    and 0x7f
    cp 7
    jp nc,cx_clock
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

IF P_TT
; Guarda la nota HL con la que sale el nodo. Conserva HL.
cx_store:
IF P_REP
    ld a,(cx_dep)
    and (ix+S_DEP)
    inc a
    jr z,cx_free                  ; ninguna nota pendiente depende del camino
    call cx_depout
    ret c
cx_free:
ENDIF
    ld a,h
    cp 2
    ret c
    cp 0xfe
    ret nc                        ; notas de mate y ventanas abiertas no se guardan
    push hl
    ld e,(ix+S_HI)
    ld d,(ix+S_HI+1)
    or a
    sbc hl,de
    ld a,0x40                     ; corte: cota inferior
    jr nc,cx_kind
    ld a,0x80                     ; nada subio alfa: cota superior
    bit 2,(ix+S_STAGE)
    jr z,cx_kind
    ld a,0xc0                     ; exacta
cx_kind:
    or (ix+S_LEFT)
    ld e,a
IFDEF TT_GEN
    call cx_find_gen
ELSE
    call cx_find
ENDIF
    jr z,cx_hit
    jp cx_pnew
cx_hit:
    bit 6,e
    jr nz,cx_move
    inc l                         ; misma posicion sin jugada nueva: conservar la anterior
    inc l
    jr cx_value
cx_new:
    ld (hl),b
    inc l
    ld (hl),c
    inc l
    ld (hl),d
    inc l
    bit 6,e
    jr nz,cx_move
    xor a
    ld (hl),a
    inc l
    ld (hl),a
    inc l
    jr cx_value
cx_move:
    ld a,(ix+S_QUIET)
    or a
    jr z,cx_move_bm
    ; Solo capturas: ct_raised no anota S_BM y solo el corte llega aqui; la jugada es la actual.
    ld a,(ix+S_MCODE)
    ld (hl),a
    inc l
    ld a,(ix+S_TO)
    jr cx_move_to
cx_move_bm:
    ld a,(ix+S_BM)
    ld (hl),a
    inc l
    ld a,(ix+S_BM+1)
cx_move_to:
    ld (hl),a
    inc l
cx_value:
    pop bc
    ld (hl),c
    inc l
    ld (hl),b
    inc l
    ld (hl),e
    ld h,b
    ld l,c
    ret
ENDIF

; L += H * distancia de rey entre A y E.
ev_span:
    push de
    ld d,a
    and 0x70
    ld b,a
    ld a,e
    and 0x70
    sub b
    jr nc,ev_dy
    neg
ev_dy:
    rrca
    rrca
    rrca
    rrca
    ld b,a
    ld a,d
    and 7
    ld d,a
    ld a,e
    and 7
    sub d
    jr nc,ev_dx
    neg
ev_dx:
    cp b
    jr nc,ev_far
    ld a,b
ev_far:
    pop de
    or a
    ret z
    ld b,a
    ld a,l
ev_add:
    add a,h
    djnz ev_add
    ld l,a
    ret
