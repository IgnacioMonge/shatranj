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
IF P_NN32
    call nn_zk2_root
ENDIF
