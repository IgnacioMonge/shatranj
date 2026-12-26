; Rutinas y datos anadidos por CE02-CLAUDE-X.
; Scores are offset binary. Complementing both bytes reverses the perspective
; (equal is $8000 on White's turn, $7fff on Black's).
cpu_node:
IF P_PERFT
    ld a,(cpu_mode)
    or a
    jr z,cn_search
    ld a,(cpu_depth)
    cp (ix+S_PLY)
    jr nz,cn_all
    ld hl,(cpu_nodes)
    inc hl
    ld (cpu_nodes),hl
    ld a,h
    or l
    ret nz
    ld hl,(cpu_nodes+2)
    inc hl
    ld (cpu_nodes+2),hl
    ret
ENDIF
cn_search:
    ld hl,(cpu_nodes)
    inc hl
    ld (cpu_nodes),hl
    ld a,(0x5c78)
cn_frame:
    cp 0
IFDEF QCAP_IN_P14
    jp nz,cn_tick
ELSE
IFDEF DIVMMC_GAME_SP
    jr z,cn_same
ELSE
    jr z,cn_limit
ENDIF
    ld (cn_frame+1),a
    ld hl,(0x5c78)
    ld de,(cpu_until)
    or a
    sbc hl,de
    jp p,cpu_return
    ld a,(cpu_keys)
    cp 0xff
    jr z,cn_limit                 ; THINK (0xFF): skip BREAK port read and ANALYSIS
    in a,(0xfe)
    rra
    jr c,cn_trace
    ld a,0xfe                     ; CAPS SHIFT: both keys make BREAK
    in a,(0xfe)
    rra
    jr c,cn_trace
    ld a,(cpu_result)
    or a
    jp nz,cpu_return              ; BREAK requests the best verified move
cn_trace:
    ld a,(0x5c78)
    and 0xf8
trace_last:
    cp 1
    call nz,cpu_trace
IFDEF DIVMMC_GAME_SP
    jr cn_limit
cn_same:
    ld a,l
    and 3
    call z,cx_sample_frame        ; also under THINK: an NMI leaves interrupts off
ENDIF
ENDIF
cn_limit:
    ld a,(ix+S_PLY)
IF P_NN32
    ld h,NN_D_VALID>>8
    ld l,a
    ld (hl),0
    dec a
    ld l,NN_STACK_OK&255
    cp (hl)
    jr nc,cn_nn_ok
    ld (hl),a
cn_nn_ok:
    inc a
ENDIF
    cp MAX_PLY
    jp nc,cn_static
cn_all:
IF P_FNODE
    ld d,(ix+FRAME+S_COLOR)
    ld c,(ix+S_KING)
    call cpu_king_in_check
    jr nz,cn_safe
    inc (ix+S_CHECK)
    ld a,(ix+S_THEIR)
    ld (ix+FRAME+S_KING),a
IF P_PERFT
    ld a,(cpu_mode)
    or a
    jr nz,cn_chk_zero_stage
ENDIF
IF P_KEYS
    ld a,(ix+S_LEFT)
    dec a
    cp 127
    jr nc,cn_chk_zero_stage
    ld a,(ix+S_PLY)
    or a
    jr z,cn_chk_zero_stage
    call cx_probe
    ret c
IF P_TT && P_REP
    call cx_depsave
ENDIF
IF P_CHKEXT
    ld a,(cpu_mode)
    or a
    jr nz,cn_chk_init
    ld a,(ix+S_PLY)
    or a
    jr z,cn_chk_init
    ld a,(ix+S_LEFT)
    dec a
    cp P_CHKEXT
    jr nc,cn_chk_init
    inc (ix+S_LEFT)
ENDIF
    jr cn_chk_init
ENDIF
cn_chk_zero_stage:
    ld (ix+S_STAGE),0
cn_chk_init:
    xor a
    ld (ix+S_LEGAL),a
    ld (ix+S_QUIET),a
    jp cn_plain
cn_safe:
IF P_PERFT
    ld a,(cpu_mode)
    or a
    jr nz,cn_plain_stage0
ENDIF
    ld a,(ix+S_LEFT)
    dec a                         ; 0 o negativo: quiescencia
    jp p,cn_inner
cn_stand:
    call cn_static
    call cpu_raise
IF P_FRAISE
    ret c
ELSE
    jr c,cn_ret_lo
ENDIF
    ld a,(ix+S_LEFT)
    dec a
    cp 256-P_QS
    jr nc,cn_captures
cn_ret_lo:
    ld l,(ix+S_LO)
    ld h,(ix+S_LO+1)
    ret
cn_captures:
    ld (ix+S_STAGE),0
cn_cap_init:
    xor a
    ld (ix+S_LEGAL),a
    ld (ix+S_CHECK),a
    inc a
    ld (ix+S_QUIET),a
    ld a,(ix+S_THEIR)
    ld (ix+FRAME+S_KING),a
    jr cn_plain
cn_inner:
    ld a,(ix+S_PLY)
    or a
    jr z,cn_plain_stage0
IF P_KEYS
    call cx_probe
    ret c
ENDIF
    call cpu_prune
    ret c
IF P_TT && P_REP
    call cx_depsave
ENDIF
    ld a,(ix+S_LEFT)
    dec a
cx_razor_j:
    jr nz,cn_staged
    ld l,(ix+S_VALUE)
    ld h,(ix+S_VALUE+1)
IF P_NN32
    call nn_add_hl_d
ENDIF
    ld de,P_RAZOR
    add hl,de
    ld e,(ix+S_LO)
    ld d,(ix+S_LO+1)
    sbc hl,de                     ; add hl,de dejo C a cero
    jr c,cn_cap_init
cn_staged:
    jp cx_staged
cn_plain_stage0:
    ld (ix+S_STAGE),0
    xor a
    ld (ix+S_LEGAL),a
    ld (ix+S_QUIET),a
    ld (ix+S_CHECK),a
    ld a,(ix+S_THEIR)
    ld (ix+FRAME+S_KING),a
ELSE
    xor a
    ld (ix+S_LEGAL),a
    ld (ix+S_QUIET),a
    ld (ix+S_CHECK),a
    ld (ix+S_STAGE),a
    ld (ix+FRAME+S_FLAGS),a
    ld d,(ix+FRAME+S_COLOR)
    ld c,(ix+S_KING)
    ld a,(ix+S_THEIR)
    ld (ix+FRAME+S_KING),a
    call cpu_king_in_check
    jr nz,cn_safe
    inc (ix+S_CHECK)
IF P_KEYS
IF P_PERFT
    ld a,(cpu_mode)
    or a
    jr nz,cn_plain
ENDIF
    ld a,(ix+S_LEFT)
    dec a
    cp 127
    jr nc,cn_nochk
    ld a,(ix+S_PLY)
    or a
    jr z,cn_nochk
    call cx_probe
    ret c
IF P_TT && P_REP
    call cx_depsave
ENDIF
cn_nochk:
ENDIF
IF P_CHKEXT
    ; Extension de jaque: un ply mas en nodos interiores cerca de las hojas.
    ld a,(cpu_mode)
    or a
    jr nz,cn_plain
    ld a,(ix+S_PLY)
    or a
    jr z,cn_plain
    ld a,(ix+S_LEFT)
    dec a
    cp P_CHKEXT
    jr nc,cn_plain
    inc (ix+S_LEFT)
ENDIF
    jr cn_plain
cn_safe:
IF P_PERFT
    ld a,(cpu_mode)
    or a
    jr nz,cn_plain
ENDIF
    ld a,(ix+S_LEFT)
    dec a                         ; 0 o negativo: quiescencia
    jp p,cn_inner
cn_stand:
    call cn_static
    call cpu_raise
    jr c,cn_qscore
    ld a,(ix+S_LEFT)
    dec a
    cp 256-P_QS
cn_qscore:
    jp c,cn_score
cn_captures:
    inc (ix+S_QUIET)
    jr cn_plain
cn_inner:
    ld a,(ix+S_PLY)
    or a
    jr z,cn_plain
IF P_KEYS
    call cx_probe
    ret c
ENDIF
    call cpu_prune
    ret c
IF P_TT && P_REP
    call cx_depsave
ENDIF
    ld a,(ix+S_LEFT)
    dec a
cx_razor_j:
    jr nz,cn_staged
    ld l,(ix+S_VALUE)
    ld h,(ix+S_VALUE+1)
IF P_NN32
    call nn_add_hl_d
ENDIF
    ld de,P_RAZOR
    add hl,de
    ld e,(ix+S_LO)
    ld d,(ix+S_LO+1)
    sbc hl,de                     ; add hl,de dejo C a cero
    jr c,cn_captures
cn_staged:
    jp cx_staged
ENDIF
cn_plain:
    ld a,(ix+S_QUIET)
    ld (cx_mode),a
IF P_EVA
    ld a,(ix+S_CHECK)
    or a
IF P_EVA2
    jp nz,cx_ev_entry
ELSE
    jp nz,cx_evasion
ENDIF
ENDIF
    call cpu_generate
cn_listed:
    ld (ix+S_BEST),e
    ld (ix+S_BEST+1),d
    jr cn_have_end                ; DE ya es el final de la lista
cn_loop:
    ld e,(ix+S_BEST)
    ld d,(ix+S_BEST+1)
cn_have_end:
IF P_FNODE
    ld l,(ix+S_FIRST)
    ld h,(ix+S_FIRST+1)
    ld a,l
    cp e
    jr nz,cn_select
    ld a,h
    cp d
    jp z,cx_empty
cn_select:
    ; The first free byte is never a priority. Child lists may reuse it.
    ld a,255
    ld (de),a
    push hl
    ld de,3
IF P_FTRY2=0 || P_SORTMAX!=0
    ld b,h
    ld c,l
ENDIF
IF P_SORTMAX
    ld a,(ix+S_LEGAL)
    cp P_SORTMAX
    jr c,cn_sorted
    ld a,(ix+S_PLY)
    or a
    jr nz,cn_head_pop
cn_sorted:
ENDIF
    ld a,(hl)
    cp 254
    jr z,cn_head_pop
cn_scan_head:
    add hl,de
    cp (hl)
    jp nc,cn_scan_head
    ld a,(hl)
    cp 255
    jr z,cn_head_pop
    ld b,h
    ld c,l
    cp 254
    jr nc,cn_picked
cn_scan:
    add hl,de
    cp (hl)
    jp nc,cn_scan
    ld a,(hl)
    cp 255
    jr z,cn_picked
    ld b,h
    ld c,l
    cp 254
    jr c,cn_scan
cn_picked:
    pop hl
    ld d,b
    ld e,c
    ld a,(de)
    ld (ix+S_RATING),a
    ldi
    ld a,(de)
    ld (ix+S_MCODE),a
    ldi
    ld a,(de)
    ld (ix+S_TO),a
    ldi
    jr cn_first_set
cn_head_pop:
    pop hl
    ld a,(hl)
    ld (ix+S_RATING),a
    inc hl
    ld a,(hl)
    ld (ix+S_MCODE),a
    inc hl
    ld a,(hl)
    ld (ix+S_TO),a
    inc hl
cn_first_set:
    ld (ix+S_FIRST),l
    ld (ix+S_FIRST+1),h
    ld a,(ix+S_STAGE)
    and 0x93                      ; los bits que miran cx_picked y cx_dup
    jp nz,cx_picked
ELSE
    ld l,(ix+S_FIRST)
    ld h,(ix+S_FIRST+1)
    ld a,l
    cp e
    jr nz,cn_select
    ld a,h
    cp d
    jp z,cx_empty
cn_select:
    ; The first free byte is never a priority. Child lists may reuse it.
    ld a,255
    ld (de),a
    push hl
    ld de,3
    ld b,h
    ld c,l
IF P_SORTMAX
    ; Tras varias jugadas legales sin corte el orden ya no compensa su coste.
    ld a,(ix+S_LEGAL)
    cp P_SORTMAX
    jr c,cn_sorted
    ld a,(ix+S_PLY)
    or a
    jr nz,cn_picked
cn_sorted:
ENDIF
    ld a,(hl)
    cp 254
    jr z,cn_picked
cn_scan:
    add hl,de
    cp (hl)
    jp nc,cn_scan
    ld a,(hl)
    cp 255
    jr z,cn_picked
    ld b,h
    ld c,l
    cp 254
    jr c,cn_scan
cn_picked:
    pop hl
    ld d,b
    ld e,c
    ld a,(de)
    ld (ix+S_RATING),a
    ldi
    ld a,(de)
    ld (ix+S_MCODE),a
    ldi
    ld a,(de)
    ld (ix+S_TO),a
    ldi
    ld (ix+S_FIRST),l
    ld (ix+S_FIRST+1),h
    ld a,(ix+S_STAGE)
    and 0x93                      ; los bits que miran cx_picked y cx_dup
    jp nz,cx_picked
ENDIF
cn_normal:
IF P_PERFT
    ld a,(cpu_mode)
    or a
    jr nz,cn_make
ENDIF
    ld a,(ix+S_LEGAL)
    cp P_LMP1
    jr c,cn_make
    ld b,a
    ld a,(ix+S_PLY)
    or a
    jr z,cn_make
    ld a,(ix+S_CHECK)
    or a
    jr nz,cn_make
    call cx_lmp
    jr c,cn_score
cn_make:
    call cpu_try                  ; el generador ya dejo solo evasiones
    jp nc,cn_loop
cn_cut:
    ld a,(ix+S_TAKEN)
    or a
    call z,cpu_reward
    jr cn_score
cn_end:
    ld a,(ix+S_LEGAL)
    or (ix+S_QUIET)
    jr nz,cn_score
IF P_FUTDROP || (P_TT && P_REP)
    ld a,(ix+S_STAGE)
ENDIF
IF P_FUTDROP
    bit 5,a
    jr z,cn_none
    ; Ninguna jugada legal entre las guardadas, pero hubo descartadas por futiles:
    ; repetir el nodo con la lista completa para distinguir el ahogado.
IFDEF QCAP_IN_P14
    jp cx_redo
ELSE
cx_redo:
    ld (ix+S_STAGE),8            ; el nodo sigue siendo de los que se guardan
    jp cn_plain
ENDIF
cn_none:
ENDIF
IF P_TT && P_REP
    bit 3,a
    call nz,cx_depout
ENDIF
    ld l,(ix+S_PLY)
    ld h,1
    ld a,(ix+S_CHECK)
    or a
    ret nz
IFDEF QCAP_IN_P14
    jp cn_draw_value
ELSE
cn_draw_value:
    ld hl,0x8000
    bit 7,(ix+S_COLOR)
    ret z
    dec hl
    ret
ENDIF
cn_static:
    ld l,(ix+S_VALUE)
cn_static_hi:
    ld h,(ix+S_VALUE+1)
    ld de,4
    add hl,de
    ret
cn_score:
    ld l,(ix+S_LO)
    ld h,(ix+S_LO+1)
IF P_TT
    bit 3,(ix+S_STAGE)
    jp nz,cx_store
ENDIF
    ret

; Clear carry to keep searching. At a shallow non-check node require
; enough material surplus to absorb one or two quiet moves.
cpu_prune:
    call cn_static
    ld e,(ix+S_HI)
    ld d,(ix+S_HI+1)
    sbc hl,de                     ; cn_static dejo C a cero
    jr c,cu_no
    ld a,(ix+S_LEFT)
    cp P_NULL
IFDEF QCAP_IN_P14
    jp nc,cu_null
ELSE
    jr nc,cu_null
ENDIF
    ld b,a
    ld a,h
    or a
    jr nz,cu_yes
    ld a,P_STAT1
    dec b
    jr z,cu_one
    add a,a
cu_one:
    cp l
    ret nc
cu_yes:
    ex de,hl                      ; DE = beta
    scf
    ret
cu_no:
    or a
    ret
IFNDEF QCAP_IN_P14
    INCLUDE "cx_cu_null.inc"
ENDIF

; ---------------------------------------------------------------------------
; Generacion por etapas en nodos interiores sin jaque:
;   1) jugada de tabla validada, sin generar nada;
;   2) capturas y promociones (generador gx_quick_ex con prueba de captura perdedora);
;   3) killer validada;
;   4) tranquilas, anadidas a la lista. Las capturas perdedoras (105) siguen en ella.
; El orden de prueba es el de B0 salvo empates de prioridad y las tranquilas de
; prioridad 150 o mas (historial y jaque), que B0 prueba antes de la killer.
cx_staged:
IF P_FNODE
    xor a
    ld (ix+S_LEGAL),a
    ld (ix+S_QUIET),a
    ld (ix+S_CHECK),a
IF P_TT
    ld (ix+S_STAGE),0x88
ELSE
    ld (ix+S_STAGE),0x80
ENDIF
    ld a,(ix+S_THEIR)
    ld (ix+FRAME+S_KING),a
ELSE
    set 7,(ix+S_STAGE)
ENDIF
    ld l,(ix+S_FIRST)
    ld h,(ix+S_FIRST+1)
    ld (ix+S_BEST),l
    ld (ix+S_BEST+1),h
    ld l,(ix+S_KEY)
    ld h,HASH / 256
    ld b,(hl)
    inc h
    ld c,(hl)
    ld a,c
    or a
    jr z,cx_captures
    call cx_valid
    jr nz,cx_captures
    set 0,(ix+S_STAGE)
    ld (ix+S_HMOVE),b
    ld (ix+S_HMOVE+1),c
    ld a,254
    call cx_try_move
    jp c,cn_cut
cx_captures:
    ld a,2
    ld (cx_mode),a
    call cpu_generate
    jp cn_listed

cx_try_move:
    ld (ix+S_MCODE),b
    ld (ix+S_TO),c
    ld (ix+S_RATING),a
    jp cpu_try

; B = S_LEGAL (>= P_LMP1). C si la jugada tardia se poda.
cx_lmp:
    ASSERT P_LMP2 > 0
    ld a,(ix+S_RATING)
    cp P_LMPRATE
    ret nc
    ld a,(ix+S_LEFT)
    cp 2
    ret c
    ret nz
    ld a,P_LMP2-1
    cp b
    ret

; La lista se ha agotado. Si faltan las tranquilas, generarlas.
cx_empty:
    bit 7,(ix+S_STAGE)
    jp z,cn_end
    jr cx_advance

; Jugada extraida en un nodo por etapas.
cx_picked:
    ld c,a
    jp p,cx_dup                   ; and 0x93 en cn_picked dejo S = bit 7
    ld a,(ix+S_RATING)
    cp 150
    jp nc,cx_dup
    ; Por debajo de la killer: devolver la jugada a la lista y completar la generacion.
    ; HL ya vale (ix+S_FIRST) desde cn_picked.
    ld c,a
    dec hl
    ld a,(ix+S_TO)
    ld (hl),a
    dec hl
    ld a,(ix+S_MCODE)
    ld (hl),a
    dec hl
    ld (hl),c
    ld (ix+S_FIRST),l
    ld (ix+S_FIRST+1),h
cx_advance:
    res 7,(ix+S_STAGE)
    ld c,(ix+S_KILLER+1)
    ld a,c
    or a
    jr z,cx_quiets
    ld b,(ix+S_KILLER)
    bit 0,(ix+S_STAGE)
    jr z,cx_killer
    ld a,b
    cp (ix+S_HMOVE)
    jr nz,cx_killer
    ld a,c
    cp (ix+S_HMOVE+1)
    jr z,cx_quiets
cx_killer:
    ld h,BH
    ld l,c
    ld a,(hl)
    or a
    jr nz,cx_quiets               ; una killer ha de ser tranquila
    call cx_valid
    jr nz,cx_quiets
    set 1,(ix+S_STAGE)
    ld a,149
    call cx_try_move
    jp c,cn_cut
cx_quiets:
    ld a,0xc9                     ; RET: sin capturas ni promociones en esta pasada
    ld (cg_capture),a
    ld (cg_choices),a
    ld (gx_hit),a                 ; ni de rey y caballo
    ld hl,0x0718                  ; JR cg_diag_end
    ld (cg_diag),hl
    xor a
    ld (cx_mode),a
IF P_FUT
    ; Umbrales de futilidad de este nodo segun sus jugadas restantes.
    ld a,(ix+S_LEFT)
    dec a
cx_futtop:
    cp P_FUT                      ; eg_root lo deja en 0 con la evaluacion por nodo
    jr nc,cx_nofut
    ld e,a
    ld d,0
    ld hl,cx_futk
    add hl,de
    ld c,(hl)
    inc hl
    ld b,(hl)
    ld l,(ix+S_LO)
    ld h,(ix+S_LO+1)
    ld e,(ix+S_VALUE)
    ld d,(ix+S_VALUE+1)
IF P_NN32
    call nn_add_de_d
ENDIF
    sbc hl,de                     ; add hl,de dejo C a cero
    jr nc,cx_futdiff
    bit 7,h
    jr z,cx_nofut                 ; alfa mas de 32768 bajo la estatica: la resta desborda
cx_futdiff:
    ld a,b
    call cx_futn
    ld (cx_f7val+1),a
    ld b,a
    ld a,c
    call cx_futn
    ld (cx_f6val+1),a
    or b
    jr z,cx_nofut
    ld (cx_futon),a
    set 4,(ix+S_STAGE)
IF P_REP
    ; Con alfa por debajo de tablas, repetir puede subirla: anotar las posiciones repetibles.
    ; Con una jugada restante el hijo no comprueba la repeticion.
    xor a
    ld (cx_repn),a
    bit 7,(ix+S_LO+1)
    jr nz,cx_nofut
    ld a,(ix+S_LEFT)
    dec a
    call nz,cx_replist
ENDIF
cx_nofut:
ENDIF
    ld e,(ix+S_BEST)
    ld d,(ix+S_BEST+1)
    call cpu_generate_de
    call cx_unpatch
IF P_FUT && P_FGEN
    call cx_drop_sync
ENDIF
IF P_FUT && P_REP
    push de                       ; fin de la lista
    ld a,(cx_repn)
    and 2
    call nz,cx_repunmark
    pop de
ENDIF
    jp cn_listed

; No repetir la jugada de tabla ni la killer ya probadas.
cx_dup:
IF P_FUT
    ld b,0
    ld a,(ix+S_MCODE)
    cp 0xc0
    jr c,cx_dup0
    ; Jugada marcada por el generador: B guarda la marca.
    ld b,a
    and 0x1f
    ld (ix+S_MCODE),a
cx_dup0:
ELSE
    ld a,(ix+S_MCODE)
ENDIF
    ld d,a
    bit 0,c
    jr z,cx_dup_killer
    cp (ix+S_HMOVE)
    jr nz,cx_dup_killer
    ld a,(ix+S_TO)
    cp (ix+S_HMOVE+1)
    jr z,cx_dupskip
cx_dup_killer:
    bit 1,c
    jr z,cx_go
    ld a,d
    cp (ix+S_KILLER)
    jr nz,cx_go
    ld a,(ix+S_TO)
    cp (ix+S_KILLER+1)
cx_dupskip:
    jp z,cn_loop
cx_go:
IF P_FUT
    ld a,b
    or a
    jp z,cn_normal
    bit 5,b
    jr nz,cx_virtual
    ld a,(ix+S_LEGAL)
    cp P_LMRFROM-1                ; ct_hash compara despues de contar la jugada
    jp c,cn_normal
    ld a,(ix+S_RATING)
    cp P_LMRRATE
    jp nc,cn_normal
cx_virtual:
    ; El hijo cortaria al entrar: misma poda tardia que cn_normal y cuenta como legal.
    ld a,(ix+S_LEGAL)
    cp P_LMP1
    jr c,cx_count
    ld b,a
    call cx_lmp
    jp c,cn_score
cx_count:
    ; Legalidad sin hacer la jugada: solo una pieza clavada puede exponer al rey.
    ; Si el rayo del rey queda abierto al vaciar el origen, decide la ruta normal.
    ld l,(ix+S_MCODE)
    ld h,BH
    ld a,(hl)
    ld d,a
    ld c,(ix+S_KING)
    cp c
IFDEF QCAP_IN_P14
    jp z,cx_king
ELSE
    jr z,cx_king
ENDIF
    call ck_line
    jr z,cx_legal
    ld l,d
    ld h,BH
    ld d,(ix+FRAME+S_COLOR)
    ld a,(hl)
    ld (hl),0
    push hl
    push af
    call ck_ray
    pop de
    pop hl
    ld (hl),d
    jp z,cn_normal
cx_legal:
IF P_FUTDBG
    jp cn_normal                  ; oraculo: hacer la jugada y observar al hijo
ENDIF
    inc (ix+S_LEGAL)
cx_next:
    jp cn_loop
IFNDEF QCAP_IN_P14
; Jugada futil de rey: solo importa si es la primera legal del nodo. No hay jaque, asi que
; ninguna linea pasa por la casilla de salida y basta mirar el destino.
cx_king:
IF P_FUTDBG=0
    ld a,(ix+S_LEGAL)
    or a
    jr nz,cx_next
ENDIF
    ld c,(ix+S_TO)
    ld d,(ix+FRAME+S_COLOR)
    call cpu_attacked
    jr nz,cx_legal
    jr cx_next
ENDIF
ELSE
    jp cn_normal
ENDIF

IF P_FUT
; A = k (0 = clase inactiva), HL = alfa - estatica. Devuelve el operando del CP, 0..205.
cx_futn:
    or a
    ret z
    push hl
    ld e,a
    ld d,0
    add hl,de
    ld e,l
    ld a,h
    pop hl
    add a,a
    jr c,cx_futn0
    jr nz,cx_futmax
    ld a,e
    cp 206
    ret c
cx_futmax:
    ld a,205
    ret
cx_futn0:
    xor a
    ret
; Umbrales de esta pieza: los del nodo, mas el premio por pieza amenazada que llega en L
; (0 o 15), o -10 para peones (margen del premio de peon pasado).
cx_futset:
    ld a,(cpu_kind)
    cp 6
    push de
    jr nz,cx_futline
    ld a,l
    ld (cx_futprem+1),a
    jr cx_futoff                  ; el enroque se genera sin futilidad; cx_futking la activa despues
cx_futking:
    push de
cx_futprem:
    ld l,0
cx_futline:
    ld d,l
    push bc
    ld a,c
    ld hl,cg_their+1
    ld c,(hl)
    call ck_line
    jr z,cx_futpop
    ; Pieza alineada con el rey rival. Solo descubre jaque si es la primera desde el rey
    ; y detras hay una pieza propia que ataca por esa linea: entonces el hijo no cortaria.
    pop hl
    push hl
    push de
    ld a,l
    ld (cx_futsq+1),a
    ld d,h
    call ck_ray
    ld a,l
cx_futsq:
    cp 0
    call z,ck_scan
    pop de
    jr nz,cx_futpop
    pop bc
    jr cx_futoff
cx_futpop:
    pop bc
cx_futfree:
IF P_PASO                        ; el margen de peon solo cubre el premio de cf_pass
    ld a,(cpu_kind)
    dec a
    jr nz,cx_futboth
    ld d,-10
ENDIF
cx_futboth:
IF P_REP
    ld a,(cx_repn)
    or a
    call nz,cx_repman
ENDIF
cx_f7val:
    ld a,0
IF P_PASO
    call cx_futadj
ELSE
    or a
    jr z,cx_f7z
    add a,d
cx_f7z:
ENDIF
    ld h,a
    ld l,0xfe                     ; CP n
    ld a,(cpu_kind)
    cp 6
    jr nz,cx_futpiece
    ld a,(ix+S_LEGAL)
    or a
    jr nz,cx_futpiece
    ; Rey en un nodo sin jugada legal conocida: no descartar, guardar marcada. Al extraerla
    ; cx_king comprueba si es legal, para no confundir el nodo con un ahogado.
    ld a,h
    or a
    jr z,cx_futoff
    ld (cg_fut6+1),a
    ld h,0
    ld (cg_fut),hl
    ld a,0xe0
    jr cx_futmark
cx_futoff:
    ld hl,0x0a18                  ; JR cg_keep
    ld (cg_fut),hl
    pop de
    ret
cx_futpiece:
    ld (cg_fut),hl
cx_f6val:
    ld a,0
IF P_PASO
    call cx_futadj
ELSE
    or a
    jr z,cx_f6z
    add a,d
cx_f6z:
ENDIF
    ld (cg_fut6+1),a
    ld a,0xc0
cx_futmark:
    ld (cg_mark6+1),a
    pop de
    ret
IF P_REP
cx_repn: defb 0                ; 0 = nada que comprobar; si no, marcas de RMARK que valen en este nodo
ENDIF
IF P_PASO
cx_futadj:
    or a
    ret z
    add a,d
    ret c
    bit 7,d
    ret z
    xor a
    ret
ENDIF
; Por jugadas restantes 1..4: k6 = cx_futk[d-1], k7 = cx_futk[d].
cx_futk: defb 0,37,25,14,0
cx_futon: defb 0
ENDIF

IF P_PERFT
    INCLUDE "hueco-2cfa.inc"     ; sin P_PERFT va en el nucleo
ENDIF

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
    INCLUDE "cx_oldgo.inc"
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
    push hl
    ld l,(ix+S_KEY)
    ld h,HASH / 256
    ld (hl),b
    inc h
    ld (hl),c
    pop hl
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
    INCLUDE "cx_same.inc"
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
    defb 0xed,0x92,0x50           ; NEXTREG 0x50,A: hasta la sonda siguiente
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
    INCLUDE "cx_tt_begin.inc"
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
    INCLUDE "cx_pnew.inc"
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
    INCLUDE "cx_depout.inc"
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
IFNDEF QCAP_IN_P14
IFDEF TT_KEEP
cx_hist_keep:                     ; deshacer y partida nueva cambian el historial del que dependen las notas
    ld a,1                        ; conserva Z para cx_history
    ld (cx_tt_dirty),a
    jp cx_history
ENDIF
cx_reply: defs 4
cx_pv1:   defs 3                  ; origen, destino y promocion, como cpu_pick; justo tras cx_reply
; Si THINK pide la jugada prevista (cpu_keys = 0xff, comprobado en cx_marks) y la raiz
; coincide con cx_reply, publica PV[1], la consume y vuelve sin buscar.
cx_pv1_check:
    ld hl,cx_reply
    ld de,ROOT+S_ZK
    ld b,4
cx_pv1_same:
    ld a,(de)
    cp (hl)
    ret nz
    inc hl
    inc de
    djnz cx_pv1_same
    ld de,cpu_pick                ; HL = cx_pv1, B = 0
    ld c,3
    ldir                          ; HL = cx_pv1 + 3, B = 0
    dec hl
    dec hl
    ld (hl),b                     ; consume PV[1]: impide doble disparo
    call cpu_publish
    jp cpu_return
; La raiz acaba de subir alfa y su jugada sigue hecha. Guarda PV[1] si el hijo subio alfa (bit 2).
cx_pv1_note:
    xor a
    bit 2,(ix+FRAME+S_STAGE)
    jr z,cx_pv1_none
    ld a,(ix+FRAME+S_BM)
    ld c,a
    and 31
    ld l,a
    ld h,BH
    ld a,(hl)
    ld (cx_pv1),a
    ld a,c
    rlca
    rlca
    rlca
    and 7
    ld (cx_pv1+2),a
    ld a,(ix+FRAME+S_BM+1)
cx_pv1_none:
    ld (cx_pv1+1),a
    ret
ENDIF
ENDIF

IF P_EVA
IFNDEF QCAP_IN_P14
; ---------------------------------------------------------------------------
cx_qdirs: defb 1,-1,15,-15,16,-16,17,-17,0
cx_stamp: defb 0
ENDIF
ENDIF
