IF P_KEYS
; ---------------------------------------------------------------------------

; Nodo interior fuera de la raiz. C y HL = nota si el nodo ya esta resuelto.
cx_probe:
IF P_REP
    ; Repeticion: la posicion ya esta en el camino actual o en el historial
    ; reciente de la partida. Solo tras una jugada reversible.
    ld a,(ix+S_FLAGS)
    or (ix+S_TAKEN-FRAME)
    jr nz,cx_table
    ld a,(ix+S_MAN-FRAME)
    and 7
    dec a
    jr z,cx_table
    ld c,(ix+S_ZK)
    ld a,(ix+S_PLY)
    sub 4
    jr c,cx_past                  ; ply 1..3 (two legal plies cannot repeat ply-2)
    srl a
    inc a
    ld b,a
    push ix
    pop hl
    ld de,S_ZK-4*FRAME
    add hl,de
    ld de,-2*FRAME
cx_anc:
    ld a,(hl)
    cp c
    call z,cx_same
IFDEF QCAP_IN_P14
    jp z,cx_cycle
ELSE
    jr z,cx_cycle
ENDIF
    add hl,de
    djnz cx_anc
cx_past:
    ; Posiciones de la partida. RMARK filtra por el primer byte.
    ld h,RMARK / 256
    ld l,c
    ld a,(hl)
    or a
    jr z,cx_table
IFDEF QCAP_IN_P14
    jp cx_oldgo
ELSE
    INCLUDE "src/search/rep_oldgo.inc"
ENDIF
ENDIF
cx_table:
IF P_TT
IF P_FNODE
    ld (ix+S_STAGE),8             ; guardar el resultado al salir por cn_score
ELSE
    set 3,(ix+S_STAGE)            ; guardar el resultado al salir por cn_score
ENDIF
    call cx_find
    jr nz,cx_miss
    ld b,(hl)
    inc l
    ld c,(hl)
    inc l
    ld a,c
    or a
    jr z,cx_nomove
    ; La jugada guardada pasa a ser la jugada de tabla de este nodo.
IF P_NN32
    call nn_tt_to_hash
ELSE
    push hl
    ld l,(ix+S_KEY)
    ld h,HASH / 256
    ld (hl),b
    inc h
    ld (hl),c
    pop hl
ENDIF
cx_nomove:
    ld e,(hl)
    inc l
    ld d,(hl)
    inc l
    ld c,(hl)
    ld a,c
IFDEF TT_GEN
    and 15
ELSE
    and 63
ENDIF
    cp (ix+S_LEFT)
    jr c,cx_miss
    bit 7,c
    jr z,cx_hi
    ld l,(ix+S_LO)
    ld h,(ix+S_LO+1)
    sbc hl,de                     ; cp (ix+S_LEFT) dejo C a cero
    jr nc,cx_bound
    bit 6,c
    jr z,cx_miss
cx_hi:
    ld l,(ix+S_HI)
    ld h,(ix+S_HI+1)
    ex de,hl
    or a
    sbc hl,de
    jr nc,cx_ret_de
    bit 7,c
    jr z,cx_miss
cx_bound:
    add hl,de
    scf
    ret
cx_ret_de:
    ex de,hl
    scf
    ret
ENDIF
cx_miss:
    or a
    ret
IF P_REP
IFNDEF QCAP_IN_P14
    INCLUDE "src/search/rep_same.inc"
ENDIF
ENDIF

IF P_TT
IFDEF TT_GEN
cx_find_gen:
    ld a,(cx_gen)
    or e
    ld e,a
ENDIF
; Entrada del cubo en HL, claves en B,C,D; busca en ambas vias de 8 B.
; Salida: Z y HL = via + 3 si acierta, o NZ si fallan ambas. Conserva E.
cx_find:
cx_slot:
    ld a,(ix+S_FLAGS)
    rrca
    xor (ix+S_ZK)
    ld b,a
IF P_NN32
    ld h,NN_ZK2_LO>>8
    ld l,(ix+S_PLY)
    set 7,l
    ld a,(hl)
    xor (ix+S_ZK+1)
    ld c,a
    set 6,l
    ld d,(hl)
    ld a,(ix+S_ZK+2)
cx_tt_net:
    xor 0
IFDEF TT_PAGE
    ld h,a
ENDIF
    xor d
    ld d,a
ELSE
    ld a,(ix+S_VALUE+1)
    rlca
    xor (ix+S_ZK+1)
    ld c,a
    ld a,(ix+S_ZK+2)
IFDEF TT_PAGE
    ld h,a
ENDIF
    xor (ix+S_VALUE)
    ld d,a
ENDIF
IFDEF TT_PAGE
IFNDEF TT_PAGES
TT_PAGES EQU 8
ENDIF
    ld a,h                        ; bits 1..k: pagina de 8K; bit 0 + ZK+3: cubo de 16 B
    rrca
cx_tt_mask:
    and TT_PAGES-1
cx_tt_base:
    or TT_PAGE
    CX_HAL_TT_PAGE_A
    ld a,h
    and 1
    ld h,a
    ld l,(ix+S_ZK+3)
    add hl,hl
    add hl,hl
    add hl,hl
    add hl,hl
    jr cx_fway

IFNDEF QCAP_IN_P14
    INCLUDE "src/tt/tt_paged.inc"
ENDIF
ASSERT TT == 0 && TT_N == TT_PAGES*1024 && (TT_PAGE & (TT_PAGES-1)) == 0
ELSE
ASSERT TT_N == 512
    ld a,(ix+S_ZK+3)
    rlca
    rlca
    rlca
    rlca
    ld h,a
    and 0xf0
    ld l,a
    xor h
    add a,TT / 256
    ld h,a
ENDIF
IF P_FNODE
cx_fway:
    ld a,(hl)
    cp b
    jr nz,cx_fnext0
    inc l
    ld a,(hl)
    cp c
    jr nz,cx_fnext
    inc l
    ld a,(hl)
    cp d
    jr nz,cx_fnext
    inc l
    cp a
    ret
cx_fnext:
    ld a,l
    and 0xf0
    ld l,a
cx_fnext0:
    set 3,l
cx_fway1:
    ld a,(hl)
    cp b
    ret nz
    inc l
    ld a,(hl)
    cp c
    ret nz
    inc l
    ld a,(hl)
    cp d
    ret nz
    inc l
    cp a
    ret
ELSE
cx_fway:
    ld a,(hl)
    cp b
    jr nz,cx_fnext
    inc l                         ; cubos de 16 B alineados: L no da la vuelta
    ld a,(hl)
    cp c
    jr nz,cx_fnext
    inc l
    ld a,(hl)
    cp d
    jr nz,cx_fnext
    inc l
    cp a                          ; Z = 1, HL = via + 3
    ret
cx_fnext:
    bit 3,l
    ret nz                        ; NZ: fallo en ambas vias
    ld a,l
    and 0xf0
    or 8
    ld l,a
    jr cx_fway
ENDIF

IFNDEF QCAP_IN_P14
    INCLUDE "src/tt/tt_replace.inc"
ENDIF

IF P_REP
; cx_dep es el antepasado mas alto del que depende la nota del nodo en curso (255: ninguno).
; Cada nodo aparta el valor de su padre en S_DEP y al salir deja el menor de los dos.
cx_depsave:
    ld a,(cx_dep)
    ld (ix+S_DEP),a
    inc a
    ret z
cx_depin:
    ld a,255
    ld (cx_dep),a
    ret
IFNDEF QCAP_IN_P14
    INCLUDE "src/search/rep_depout.inc"
ENDIF
ENDIF

ENDIF
cx_dep:   defb 255
IFDEF TT_KEEP
cx_tt_dirty: defb 1
ENDIF
IFDEF TT_GEN
cx_gen:   defb 0
ASSERT P_DEEP < 16
ENDIF
