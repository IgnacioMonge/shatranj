; Shatranj local player. Entry page at $2000, extension in EXT.
; Input is an immutable spectrum_board_snapshot_t. The padded mailbox,
; bounded search frames and private stack live in WORK..WORK+$3df.
; 1920 bytes at ARENA hold move ordering and the variable-length move lists.
; FRAMES must run while mapped. Classic unmaps before replaying a divMMC NMI.
INCLUDE "params.inc"
IFDEF RELAC_BANK13
    DEFINE RELAC_FETCH
ENDIF
IFDEF RELAC_SPXN
    DEFINE RELAC_FETCH
ENDIF
IFDEF FAST_SEARCH
IF P_FP14
    DEFINE QCAP_IN_P14
ENDIF
ENDIF
XBASE EQU 0x9000
cpu_entry:
    jp cpu_start
    defb 'C','E',2
cpu_frames: defw 484
cpu_mode:   defb 0                 ; 0 search, 1 perft (P_PERFT), 2 undo one engine move, 3 new game
cpu_max:    defb 7
cpu_done:   defb 0                 ; last fully completed depth
cpu_result: defb 0                 ; 1 mate, 2 stalemate, 3 move
cpu_nodes:  defw 0,0
cpu_input:  defs 67                ; cells[64], side, KQkq bits, ep (-1 absent)
cpu_move:   defs 6                 ; zero-terminated coordinate move
cpu_score:  defw 0
cpu_extension: defw EXT
cpu_save:   defw 0
cpu_until:  defw 0
cpu_depth:  defb 0
cpu_pick:   defs 3
cpu_text:   defb ".PNBRQK"
cpu_promo:  defb "  nbrq"
cpu_pieces: defb 0,0
cpu_noise:  defb 0                 ; LEVEL: 0 exact, n = noise of +-2^(n-1) at the root
cpu_phase:  defb 0,1,1,2,4,0
cpu_mass:   defb 0
ck_type:    defb 0,2,4,8,16,32,0
cpu_pv:     defb 0
cpu_side:   defb 0
cpu_slot:   defb 0
            defb 0
cpu_kind:   defb 0
cpu_only:   defb 0
cpu_bonus:  defb 0
ASSERT cpu_input-cpu_entry == 16
ASSERT cpu_move-cpu_entry == 83
ASSERT cpu_noise-cpu_entry == 0x74

; IX is one ply. The child follows it, so make never overwrites the parent.
FRAME       EQU 52
S_COLOR     EQU 0
S_KING      EQU 1
S_THEIR     EQU 2
S_CASTLE    EQU 3
S_EP        EQU 4
S_PLY       EQU 5
S_VALUE     EQU 6
S_LO        EQU 8
S_HI        EQU 10
S_CHECK     EQU 12               ; 0 safe, 1 full scan, 2 leaper, 1+2*step slider
S_LEGAL     EQU 13
S_LEFT      EQU 14
S_FROM      EQU 15
S_MAN       EQU 16
S_TO        EQU 17
S_PUT       EQU 18
S_TAKEN     EQU 19
S_FIRST     EQU 20
S_PASS      EQU 22
S_ROOK      EQU 23
S_EXTRA     EQU 24
S_PASSMAN   EQU 25
S_QUIET     EQU 26
S_PUSH      EQU 27
S_SLOT      EQU 28
S_LIMIT     EQU 29
S_CASTLED   EQU 30
S_KEY       EQU 31
S_BEST      EQU 32
S_KILLER    EQU 34
S_FLAGS     EQU 36
S_MCODE     EQU 37
S_RATING    EQU 38
S_CUT       EQU 39
S_STAGE     EQU 40               ; bit 0 jugada de tabla probada, bit 1 killer probada, bit 7 tranquilas sin generar
S_HMOVE     EQU 41               ; jugada de tabla probada antes de generar (codigo, destino)
S_ZK        EQU 43               ; clave de posicion de 32 bits
S_BM        EQU 47               ; ultima jugada que subio alfa (codigo, destino)
S_DEP       EQU 50               ; cx_dep al entrar en el nodo
S_SPEC      EQU 51               ; no cero: enroque o captura al paso. Si es cero, S_PASS y S_ROOK no valen
IFNDEF MARK
MARK        EQU 0xa800           ; pagina de casillas que resuelven el jaque (sello por nodo)
ENDIF
IFNDEF RMARK
RMARK       EQU 0xa700           ; primer byte de las claves repetibles: bits 0 y 2 partida, bit 1 camino
ENDIF
IFNDEF XRAM
XRAM        EQU 0xa900           ; marcos de busqueda (768 B) y tabla de transposicion
ENDIF
IFNDEF TT
TT          EQU XRAM + 0x300     ; tabla de transposicion: TT_N entradas de 8 B
ENDIF
IFNDEF EV_W
EV_W        EQU 0x6640
ENDIF
IFNDEF EV_B1                     ; the Next and THINK targets keep it in dedicated RAM
EV_B1       EQU 0x5dc0
ENDIF
IFNDEF EV_B2
EV_B2       EQU 0x6500
ENDIF
IFNDEF XBASE_END
XBASE_END   EQU XBASE + 0x1700
ENDIF
ROOT        EQU XRAM
IFNDEF STACK_TOP
STACK_TOP   EQU WORK + 0x3e0
ENDIF
BH          EQU WORK / 256
IFNDEF MAX_PLY
MAX_PLY     EQU 13
ENDIF
HASH        EQU ARENA
HISTORY     EQU ARENA + 512
MOVES       EQU ARENA + 768
IFNDEF MOVES_LIMIT
LIMIT       EQU ARENA + 1920
ELSE
LIMIT       EQU MOVES_LIMIT
ENDIF
ASSERT (LIMIT & 255) >= 2         ; cg_bound compara LIMIT-2..LIMIT dentro de una sola pagina
cx_previous EQU ROOT + (MAX_PLY+1)*FRAME
cx_streak   EQU cx_previous+2
IFNDEF TT_PAGE                   ; con la tabla paginada, el resto de esa RAM queda libre
ASSERT cx_streak+1 <= XRAM + 0x300
ELSE
IF ARENA >= XRAM
ASSERT cx_streak+1 <= ARENA
ENDIF
ENDIF
ASSERT (ARENA & 255) == 0 && (RMARK & 255) == 0 && (MARK & 255) == 0 && (TT & 255) == 0
ASSERT (EV_W & 63) == 0 && (EV_B1 & 63) == 0 && (EV_B2 & 63) == 0

; Map mailbox L ($44=a8, $bb=h1) to the rank-major square table.
; A is the piece, including bit 7 for Black. Preserve BC, DE.
cw_addr:
    defw EV_W,EV_B1,EV_W+64,EV_B1+64,EV_W+128,EV_B1+128,EV_W+192,EV_B2,EV_W+256,EV_B2+64,EV_W+320,EV_B2+128
ASSERT $ <= 0x2100
cpu_worth:
    rlca
    add a,a
    add a,(cw_fast & 255)-4
    ld (cw_idx+1),a               ; evita guardar DE
    ld h,BH+1                     ; mapa de casillas
    ld a,(hl)
cw_idx:
    ld l,0
    ld h,cw_fast / 256
    xor (hl)
    inc l
    ld h,(hl)
    ld l,a
    ld a,(hl)
    ret

; A checked child only needs to stop one known attacker here. cpu_try
; still verifies every survivor against all attacks, including double check.
ck_slider:
    call ck_ray
    ret nz
    ld a,e
    add a,a
    ld (ix+S_CHECK),a             ; cn_all adds one to the doubled signed step
    xor a
    ret

    INCLUDE "hueco-2121.inc"
eg_slot: defs 5                   ; fichas de rey, caballo, alfil y rey solo
    defs 0x121-($-cpu_entry)
cpu_isr:
    push hl
    ld hl,(0x5c78)
    inc hl
    ld (0x5c78),hl
    pop hl
    ei
    reti
ASSERT cpu_isr-cpu_entry == 0x121

cpu_start:
    ld a,(cpu_mode)
    cp 2
IFDEF TT_KEEP
    jp nc,cx_hist_keep
ELSE
    jp nc,cx_history
ENDIF
    push ix
    push iy
    ld (cpu_save),sp
    ld sp,STACK_TOP
    ; Mapa de casillas: buzon -> fila * 8 + columna, en el orden que usa cpu_worth.
    ld hl,WORK+256+0x44
    ld b,120
cs_map:
    ld a,l
    rrca
    and 0x38
    ld c,a
    ld a,l
    and 7
    or c
    ld (hl),a
    inc l
    djnz cs_map
    ld hl,0x4000                  ; sin nota hasta acabar la profundidad 1: ni igualdad ni mate
    ld (cpu_score),hl
    call cx_arm
    call cpu_prepare
    call cx_init
    ld hl,0
    ld (cpu_nodes),hl
    ld (cpu_nodes+2),hl
    ld (cpu_done),hl
    ld (cpu_move),hl
    ld (cpu_pieces),hl
    ld a,l
    ld (cpu_mass),a
    ld hl,ROOT
    ld de,ROOT+1
    ld bc,cx_streak-ROOT
    ld (hl),a
    ldir
    ld hl,ARENA
    ld de,ARENA+1
    ld bc,MOVES-ARENA-1
    ld (hl),a
    ldir
    ld ix,ROOT
    ld hl,WORK                    ; B = 0 tras ldir anterior, WORK alineada a pagina
cs_work:
    ld (hl),0x7f
    inc l
    djnz cs_work
    ld a,(cpu_input+64)
    rrca
    ld (ix+S_COLOR),a
    ; Turno y ply de cada marco: no cambian durante la busqueda.
    push ix
    ld de,FRAME
    ld bc,MAX_PLY*256
cs_frames:
    add ix,de
    inc c
    xor 0x80
    ld (ix+S_COLOR),a
    ld (ix+S_PLY),c
    djnz cs_frames
    pop ix
    ld (ix+S_FLAGS),2             ; la raiz no tiene jugada anterior
    ld a,(cpu_input+65)
    ld (ix+S_CASTLE),a
    ld a,(cpu_input+66)
    ld c,a
    and 0x38
    add a,c
    add a,0x44
    bit 7,c
    jr z,cs_ep
    xor a
cs_ep:
    ld (ix+S_EP),a
    ld hl,cpu_input
    ld c,0x44
cs_piece:
    ld a,(hl)
    inc hl
    push hl
    cp '.'
    jr nz,cs_man
    xor a
    jr cs_put
cs_man:
    ld b,a
    and 0xdf
    ld hl,cpu_text
cs_find:
    cp (hl)
    jr z,cs_type
    inc hl
    jr cs_find
cs_type:
    ld a,l
    sub cpu_text-cpu_entry
    bit 5,b
    jr z,cs_init
    or 0x80
cs_init:
    ld b,a
    ; Two compact piece lists in the unreachable end of the sentinel belt.
    ld hl,cpu_pieces
    bit 7,b
    jr z,cs_list
    inc hl
cs_list:
    ld a,(hl)
    inc (hl)
    bit 7,b
    jr z,cs_slot
    add a,16
cs_slot:
    ld l,a
    ld h,BH
    ld (hl),c
    ld a,b
    and 7
    cp 6
    jr nz,cs_eval
    ld a,b
    xor (ix+S_COLOR)
    jp m,cs_other
    ld (ix+S_KING),c
    jr cs_eval
cs_other:
    ld (ix+S_THEIR),c
cs_eval:
    ld a,b
    and 7
    add a,cpu_phase-cpu_entry-1
    ld l,a
    ld h,0x20
    ld a,(cpu_mass)
    add a,(hl)
    ld (cpu_mass),a
    ld a,b
cs_put:
    ld h,BH
    ld l,c
    ld (hl),a
    pop hl
    inc c
    ld a,c
    and 15
    cp 12
    jr nz,cs_piece
    ld a,c
    add a,8
    ld c,a
    cp 0xc4
    jr nz,cs_piece
IFDEF KPK_PAGE
    call cx_kpk_root              ; finales especiales y bitbase KPK; devuelve DE = 0x8000
ELSE
    call eg_root                  ; finales especiales; devuelve DE = 0x8000
ENDIF
    ld c,32
cs_sum:
    dec c
    ld h,BH
    ld l,c
    ld l,(hl)
    ld a,l
    cp 0x7f
    jr z,cs_loop
    ld a,(hl)
    call cpu_worth
    ld l,a
    ld h,0
    bit 4,c
    jr z,cs_add
    ex de,hl
    or a
    sbc hl,de
    jr cs_total
cs_add:
    add hl,de
cs_total:
    ex de,hl
cs_loop:
    ld a,c
    or a
    jr nz,cs_sum
    bit 7,(ix+S_COLOR)
    jr z,cs_turn
    ld a,d
    cpl
    ld d,a
    ld a,e
    cpl
    ld e,a
cs_turn:
    ld (ix+S_VALUE),e
    ld (ix+S_VALUE+1),d
    call cpu_mop
IF P_KEYS
    call cx_begin
ENDIF
    ld a,(cpu_mode)
    or a
    ld a,(cpu_max)
    jr nz,cs_next
    ld a,1
cs_next:
    ld (cpu_depth),a
    ld (ix+S_LEFT),a
    ld hl,MOVES
    ld (ROOT+S_FIRST),hl
    ld hl,1
    ld (ROOT+S_LO),hl
    ld hl,0xfffe
    ld (ROOT+S_HI),hl
    call cpu_iteration
    ld a,(cpu_mode)
    or a
    jr nz,cpu_return
    ld a,(ix+S_LEGAL)
    or a
    jr nz,cs_commit
    ld a,(ix+S_CHECK)
    neg
    add a,2
    ld (cpu_result),a
    jr cpu_return
cs_commit:
    ld a,(cpu_pv)
    ld b,a
    ld (HASH),a
    ld a,(cpu_pick+1)
    ld c,a
    ld (HASH+256),a
    ld a,(cpu_depth)
    ld (cpu_done),a
    ld a,h
    xor 0x80
    ld h,a
    ld de,(cpu_score)
    call cx_score
    push bc
    push hl
    call cpu_publish
    pop de
    pop bc
    call cx_deeper
    jr nz,cs_next
cpu_return:
    ld sp,(cpu_save)
    pop iy
    pop ix
    ret

; THINK vuelve a armar el reloj al acertar. Los niveles con ruido usan
; el plazo original tambien como semilla.
cx_arm:
    di
    ld hl,(0x5c78)
    ld de,(cpu_frames)
    add hl,de
    ld a,(cpu_max)
    add a,a                       ; bit 7: el acierto ya fijo el plazo durante la pausa
    jr c,cx_armed
    cp 14                         ; cpu_max = 7, duplicado
    jr nz,cx_deadline
    add hl,de                     ; tope duro de 2 niveles
cx_deadline:
    ld (cpu_until),hl
cx_armed:
    ei
    ret

cpu_publish:
IF P_KEYS
    ld hl,(cx_reply)
    ld (cx_ring),hl
    ld a,(cx_reply+2)
    ld (cx_ring+2),a
ENDIF
    ld de,cpu_move
    ld a,(cpu_pick)
    ld l,a
    call cpu_coord
    ld a,(cpu_pick+1)
    ld l,a
    call cpu_coord
    ld a,(cpu_pick+2)
    or a
    jr z,cp_finish
    and 7
    ld hl,cpu_promo
    add a,l
    ld l,a
    ld a,(hl)
    ld (de),a
    inc de
    xor a
cp_finish:
    ld (de),a
    ld a,3
    ld (cpu_result),a
    ret

; C is a king square, D the attacking colour. Return Z for an attack.
cpu_attacked:
    ld h,BH
    ld e,d                        ; D es 0 o 0x80: E = peon atacante
    inc e
    ld a,c
    add a,15
    bit 7,d
    jr z,ca_pawn
    sub 32
ca_pawn:
    ld l,a
    ld a,e
    cp (hl)
    ret z
    inc l                         ; la otra diagonal esta a dos casillas
    inc l
    cp (hl)
    ret z
    inc e
    ld a,c
    add a,-33
    ld l,a
    ld a,e
    cp (hl)
    ret z
    inc l
    inc l
    cp (hl)
    ret z
    ld a,c
    add a,-18
    ld l,a
    ld a,(hl)
    cp e
    ret z
    ld a,c
    add a,-14
    ld l,a
    ld a,(hl)
    cp e
    ret z
    ld a,c
    add a,14
    ld l,a
    ld a,(hl)
    cp e
    ret z
    ld a,c
    add a,18
    ld l,a
    ld a,(hl)
    cp e
    ret z
    ld a,c
    add a,31
    ld l,a
    ld a,e
    cp (hl)
    ret z
    inc l
    inc l
    cp (hl)
    ret z
    ld a,c
    add a,-17
    ld l,a
    ld a,(hl)
    or a
    jr z,ca_far0
    xor d
    cp 6
    ret z
    jr ca_slider0
ca_far0:
    ld a,l
    add a,-17
    ld l,a
    ld a,(hl)
    or a
    jr z,ca_far0
    xor d
ca_slider0:
    sub 3                         ; alfil 3 o dama 5: quedan 0 y 2
    and 0xfd
    ret z
    ld a,c
    add a,-15
    ld l,a
    ld a,(hl)
    or a
    jr z,ca_far1
    xor d
    cp 6
    ret z
    jr ca_slider1
ca_far1:
    ld a,l
    add a,-15
    ld l,a
    ld a,(hl)
    or a
    jr z,ca_far1
    xor d
ca_slider1:
    sub 3
    and 0xfd
    ret z
    ld a,c
    add a,15
    ld l,a
    ld a,(hl)
    or a
    jr z,ca_far2
    xor d
    cp 6
    ret z
    jr ca_slider2
ca_far2:
    ld a,l
    add a,15
    ld l,a
    ld a,(hl)
    or a
    jr z,ca_far2
    xor d
ca_slider2:
    sub 3
    and 0xfd
    ret z
    ld a,c
    add a,17
    ld l,a
    ld a,(hl)
    or a
    jr z,ca_far3
    xor d
    cp 6
    ret z
    jr ca_slider3
ca_far3:
    ld a,l
    add a,17
    ld l,a
    ld a,(hl)
    or a
    jr z,ca_far3
    xor d
ca_slider3:
    sub 3
    and 0xfd
    ret z
    ld a,c
    add a,-16
    ld l,a
    ld a,(hl)
    or a
    jr z,ca_far4
    xor d
    cp 6
    ret z
    jr ca_slider4
ca_far4:
    ld a,l
    add a,-16
    ld l,a
    ld a,(hl)
    or a
    jr z,ca_far4
    xor d
ca_slider4:
    or 1                          ; torre 4 o dama 5
    cp 5
    ret z
    ld l,c
    dec l
    ld a,(hl)
    or a
    jr z,ca_far5
    xor d
    cp 6
    ret z
    jr ca_slider5
ca_far5:
    dec l
IF P_FGEN
    or (hl)
ELSE
    ld a,(hl)
    or a
ENDIF
    jr z,ca_far5
    xor d
ca_slider5:
    or 1
    cp 5
    ret z
    ld l,c
    inc l
    ld a,(hl)
    or a
    jr z,ca_far6
    xor d
    cp 6
    ret z
    jr ca_slider6
ca_far6:
    inc l
IF P_FGEN
    or (hl)
ELSE
    ld a,(hl)
    or a
ENDIF
    jr z,ca_far6
    xor d
ca_slider6:
    or 1
    cp 5
    ret z
    ld a,c
    add a,16
    ld l,a
    ld a,(hl)
    or a
    jr z,ca_far7
    xor d
    cp 6
    ret z
    jr ca_slider7
ca_far7:
    ld a,l
    add a,16
    ld l,a
    ld a,(hl)
    or a
    jr z,ca_far7
    xor d
ca_slider7:
    or 1
    cp 5
    ret

; cpu_node, el bucle de jugadas y cpu_raise viven en cxext.asm (CE02-CLAUDE-X).

; Generate into the free tail of the shared arena. DE is the write cursor,
; B the colour, C the origin, HL a board pointer. HL' walks the ray table.
; A record is priority, piece slot with promotion in bits 5..7, destination.
cpu_generate:
    ld e,(ix+S_FIRST)
    ld d,(ix+S_FIRST+1)
cpu_generate_de:
IF P_QCAP
    ld a,(cx_mode)               ; 0 todo, 1 capturas de quiescencia, 2 capturas con prueba de perdida
    ld (cpu_only),a
    or a
    jp nz,qc_entry
    ld a,(ix+S_KEY)
    ld l,a
    ld h,HASH / 256
    ld a,(hl)
    ld (cg_hash_slot+1),a
    inc h
    ld a,(hl)
    ld (cg_hash_to+1),a
    ld a,(ix+S_KILLER)
    ld (cg_kill_slot+1),a
    ld a,(ix+S_KILLER+1)
    ld (cg_kill_to+1),a
    ld a,(ix+S_THEIR)
    ld (cg_their+1),a
IF P_FGEN
    ld (cg_drop_their+1),a
ENDIF
    ld b,0
    ; Premio por huir de la ultima pieza rival: sus datos valen para todo el nodo.
    ld a,(ix+S_PLY)
    or a
    jr z,cg_pzero
    ld a,(ix+S_TO-FRAME)
    ld (cg_pto+1),a
    ld a,(ix+S_PUT-FRAME)
    and 7
    add a,ck_type-cpu_entry
    ld l,a
    ld h,0x20
    ld a,(hl)
cg_pzero:
    ld (cg_pmask+1),a             ; 0 en la raiz: sin premio
cg_full_hl:
    ld hl,gx_full_piece
ELSE
    ld a,(ix+S_KEY)
    ld l,a
    ld h,HASH / 256
    ld a,(hl)
    ld (cg_hash_slot+1),a
    inc h
    ld a,(hl)
    ld (cg_hash_to+1),a
    ld a,(ix+S_KILLER)
    ld (cg_kill_slot+1),a
    ld a,(ix+S_KILLER+1)
    ld (cg_kill_to+1),a
    ld a,(ix+S_THEIR)
    ld (cg_their+1),a
IF P_FGEN
    ld (cg_drop_their+1),a
ENDIF
    ld a,(cx_mode)               ; 0 todo, 1 capturas de quiescencia, 2 capturas con prueba de perdida
    ld (cpu_only),a
    ld b,0
    or a
    jr nz,cg_quick
    ; Premio por huir de la ultima pieza rival: sus datos valen para todo el nodo.
    ld a,(ix+S_PLY)
    or a
    jr z,cg_pzero
    ld a,(ix+S_TO-FRAME)
    ld (cg_pto+1),a
    ld a,(ix+S_PUT-FRAME)
    and 7
    add a,ck_type-cpu_entry
    ld l,a
    ld h,0x20
    ld a,(hl)
cg_pzero:
    ld (cg_pmask+1),a             ; 0 en la raiz: sin premio
cg_full_hl:
    ld hl,gx_full_piece
    jr cg_full
cg_quick:
    ld hl,gx_quick_ex
    dec a
    call z,cg_floor
ENDIF
cg_full:
    ld a,b
    ld (cg_need+1),a
    ld (cg_tactical+1),hl
    ld b,(ix+S_COLOR)
    ld hl,cpu_pieces
    xor a
    bit 7,b
    jr z,cg_white
    inc hl
    ld a,16
cg_white:
    ld (cpu_slot),a
    ld c,a
    add a,(hl)
    ld (cg_end_slot+1),a
    ld (ix+S_LIMIT),a
    ld a,c
    jr cg_scan
cg_next:
    ld hl,cpu_slot
    inc (hl)
    ld a,(hl)
cg_end_slot:
    cp 0
    ret z
cg_scan:
    ld l,a
    ld h,BH
    ld c,(hl)
    ld a,c
    cp 0x22
    jr z,cg_next
    ld l,c
    ld a,(hl)
    xor b
    ld (cpu_kind),a
cg_tactical:
    jp gx_full_piece
cg_rank_body:
    ld h,0x20
    ld a,(hl)
    ld (cg_mask+1),a
    ; Only quiet moves need the slot and its history offset.
    ld a,(cpu_slot)
    ld (cg_slot+1),a
    rrca
    rrca
    rrca
    ld (cg_history+1),a
    ld h,BH
    ld l,c
    ld a,(hl)
IF P_FGEN
    call cg_piece_pst
ELSE
    call cpu_worth
    call cg_table
ENDIF
IF P_FUT
    ld l,a
    ld a,(cx_futon)
    or a
    call nz,cx_futset
ENDIF
    ld h,BH
    ld l,c
cg_prepared:
    ld a,(cpu_kind)
    cp 1
    jp z,cg_pawn
    cp 6
    jr nz,cg_man
    ld a,(ix+S_CASTLE)
    or a
    call nz,cpu_castle
IF P_FUT
    ld a,(cx_futon)
    or a
    call nz,cx_futking            ; despues del enroque, que no se descarta
    ld h,BH
ENDIF
    ld a,6
cg_man:
    jp gx_full_steps

IF P_QCAP=0
cg_fast_pawn:
    ld a,c
    bit 7,b
    jr nz,cg_down
    cp 0x60
    jr c,cg_pawn
    sub 16
    ld l,a
    jr cg_diag
cg_down:
    cp 0xa0
    jr nc,cg_pawn
    add a,16
    ld l,a
    jr cg_diag
ENDIF

cg_pawn:
    ld a,-16
    bit 7,b
    jr z,cg_up
    neg
cg_up:
    add a,c
    ld l,a
    ld a,(hl)
    or a
    jr nz,cg_diag
    ld a,l
    and 0xf0
    cp 0x40
    jr z,cg_promote
    cp 0xb0
    jr z,cg_promote
    ld a,(cpu_only)
    or a
    jr nz,cg_diag
    call cg_quiet
    ld a,c
    bit 7,b
    jr z,cg_home
    cpl
cg_home:
    and 0xf0
    cp 0xa0
    jr nz,cg_diag
    push hl
    ld a,l
    add a,l
    sub c
    ld l,a
    ld a,(hl)
    or a
    call z,cg_quiet
    pop hl
    jr cg_diag
cg_promote:
    call cg_choices
cg_diag:                          ; cx_quiets lo salta con JR cg_diag_end
    dec l
    call cg_take
    inc l
    inc l
    call cg_take
cg_diag_end:
    jp cg_next
ASSERT cg_diag_end-cg_diag == 9
cg_take:
    ld a,(hl)
    cp 0x7f
    ret z
    or a
    jr z,cg_ep
    xor b
    ret p
    ld a,l
    and 0xf0
    cp 0x40
    jr z,cg_choices
    cp 0xb0
    jr z,cg_choices
    ld a,(hl)
    jr cg_capture
cg_ep:
    ld a,l
    cp (ix+S_EP)
    ret nz
    ; Al paso: ct_delta no la filtra, asi que el umbral tampoco.
    ld a,(cg_need+1)
    push af
    xor a
    ld (cg_need+1),a
    inc a
    call cg_capture
    pop af
    ld (cg_need+1),a
    ret
cg_choices:
    push bc
    ld b,5
cg_select:
    ld a,b
    rrca
    rrca
    rrca
    ld c,a
    ld a,(cpu_slot)
    or c
    ld c,a
    ld a,b
    cp 5
    ld a,236
    jr z,cg_queen
    ld a,2
cg_queen:
    call cg_store
    dec b
    ld a,b
    cp 1
    jr nz,cg_select
    pop bc
    ret

cg_capture:
    and 7
IF P_FQCAP
cg_need:
    cp 0                          ; quiescencia: victima que no cubre alfa
    ret c
cg_cap_post:
    ASSERT cg_cap_post - cg_capture == 5
    add a,a
    add a,a
    add a,a
    add a,a
    add a,152
ELSE
    add a,a
    add a,a
    add a,a
    add a,a
    add a,152
cg_need:
    cp 0                          ; quiescencia: victima que no cubre alfa
    ret c
ENDIF
    push bc
    ld b,a
    ld a,(cpu_kind)
    ld c,a
    ld a,b
    sub c
    ld b,a
    ld a,(cpu_only)
    dec a
    jr z,cg_good
    ld a,c
    cp 6
    jr z,cg_good
    ld a,(hl)
    and 7
    cp c
    jr nc,cg_good
    push de
    ld c,l
    ld d,(ix+FRAME+S_COLOR)
    call cpu_attacked
    ld l,c
    pop de
    jr nz,cg_good
    ld b,105
cg_good:
    ld a,(cpu_slot)
    ld c,a
    jr cg_rate
cg_quiet:
    push bc
    ld c,l
    inc h                         ; BH -> BH+1, mapa de casillas
    ld a,(hl)
cg_rank:
    xor 0
    ld l,a
cg_page:
    ld h,0
    ld a,(hl)
cg_prior:
    sub 0
IF P_FUT
cg_fut:
    jr cg_keep                    ; CP n7 en los nodos con futilidad activa
    jr c,cg_low
cg_fut6:
    cp 0                          ; n6
    jr c,cg_low6
    cp 220
    jr nc,cg_lowneg
cg_keep:
ASSERT cg_keep-cg_fut == 12
ENDIF
    ld b,a                        ; el historial solo se lee si la jugada no es futil
    ld a,c
cg_history:
    xor 0
    ld l,a
    ld h,HISTORY / 256
    ld a,(hl)
    add a,b
    ld b,a
cg_their:
    ld a,0
    sub c
    jr nc,cg_abs
    neg
cg_abs:
    ; ck_vector = EXT + 0x300. El IF mira EXT porque ck_vector aun no esta definida y valdria 0.
IF EXT & 255
    add a,ck_vector & 255
ENDIF
    ld h,ck_vector / 256
    ld l,a
    ld a,(hl)
cg_mask:
    and 0
    jr z,cg_no_check
    ld a,29
    add a,b
    ld b,a
cg_no_check:
    ld l,c
    ld h,BH
cg_slot:
    ld c,0
    ld a,b
    cp 220
    jr c,cg_test
    ld b,3
cg_test:
    ld a,c
cg_kill_slot:
    cp 0
IF P_FGEN
    jr nz,cg_hash_a
ELSE
    jr nz,cg_hash_slot
ENDIF
    ld a,l
cg_kill_to:
    cp 0
    jr nz,cg_rate
    ld b,149
cg_rate:
    ld a,c
IF P_FGEN
cg_hash_a:
ENDIF
cg_hash_slot:
    cp 0
    jr nz,cg_save
    ld a,l
cg_hash_to:
    cp 0
    jr nz,cg_save
    ld b,254
cg_save:
    ld a,b
cg_inline:
    ld (de),a
    inc de
    ld a,c
    ld (de),a
    inc de
    ld a,l
    ld (de),a
    inc de
    ld a,d
    cp (LIMIT - 1) / 256
    jr nc,cg_bound
cg_stored:
    pop bc
    ret
cg_bound:
    ld a,e
    cp (LIMIT - 2) & 255          ; la jugada siguiente (3 B) debe acabar antes de LIMIT
    jp nc,cpu_return
    jr cg_stored
IF P_FUT
; La jugada no llega a alfa: el hijo cortaria al entrar. Si no da jaque directo se guarda
; marcada en los bits de promocion: 7 = el hijo corta siempre; 6 = corta si la jugada se reduce.
cg_low6:
    ex af,af'
cg_mark6:
    ld a,0xc0                     ; 0xe0 para el rey si el nodo aun no tiene jugada legal
    jr cg_lowgo
cg_lowneg:
    ex af,af'
    ld a,(cg_fut+1)
    or a
    jr z,cg_mark6
cg_low7:
IF P_FUTDROP
    jr cg_drop
ELSE
    ld a,0xe0
    jr cg_lowgo
ENDIF
cg_low:
    ex af,af'
IF P_FUTDROP
cg_drop:
IF P_FGEN
cg_drop_their:
    ld a,0
ELSE
    ld a,(cg_their+1)
ENDIF
    sub c
    jr nc,cg_drop_abs
    neg
cg_drop_abs:
IF EXT & 255
    add a,ck_vector & 255
ENDIF
    ld l,a
    ld h,ck_vector / 256
    ld a,(cg_mask+1)
    and (hl)
    call nz,cx_clear
    jr nz,cg_drop_check
IF P_REP
    ld a,(cx_repn)
    or a
    jr z,cg_dropped
    call cx_reptest
    jr nz,cg_drop_check
cg_dropped:
ENDIF
IF P_FGEN
    ld (cx_dropped),a
    ld l,c
    ld h,BH
    pop bc
    ret
ELSE
    set 5,(ix+S_STAGE)
    ld l,c                        ; el generador sigue el rayo desde HL
    ld h,BH
    jp cg_stored
ENDIF
cg_drop_check:
    ex af,af'
    jp cg_keep
ELSE
    ld a,0xe0
ENDIF
cg_lowgo:
    ld (cg_markv+1),a
    ld a,(cg_their+1)
    sub c
    jr nc,cg_low_abs
    neg
cg_low_abs:
IF EXT & 255
    add a,ck_vector & 255
ENDIF
    ld l,a
    ld h,ck_vector / 256
    ld a,(cg_mask+1)
    and (hl)
    call nz,cx_clear
    jr nz,cg_low_keep
IF P_REP
    ld a,(cx_repn)
    or a
    jr z,cg_futile
    call cx_reptest
    jr z,cg_futile
ELSE
    jr cg_futile
ENDIF
cg_low_keep:
    ex af,af'
    jp cg_keep
cg_futile:
    ex af,af'
    ld b,a
    ld a,(cg_history+1)
    xor c
    ld l,a
    ld h,HISTORY / 256
    ld a,(hl)
    add a,b
    cp 220
    jr c,cg_marked
    ld a,3
cg_marked:
    ld b,a
    ld l,c
    ld h,BH
    ld a,(cg_slot+1)
cg_markv:
    or 0xe0
    ld c,a
    jp cg_save
ENDIF

cpu_castle:
    ld a,(ix+S_CHECK)
    or (ix+S_QUIET)
    ret nz
    ld a,(ix+S_CASTLE)
    bit 7,b
    jr z,cc_rights
    rrca
    rrca
cc_rights:
    and 3
    ret z
    push af
    bit 0,a
    jr z,cc_long
    ld a,1
    call cc_path
cc_long:
    pop af
    bit 1,a
    ld a,-1
    call nz,cc_path
    ret
cc_path:
    add a,c
    ld l,a
    ld a,(hl)
    or a
    ret nz
    push bc
    push de
    push hl
    ld c,l
    ld d,(ix+FRAME+S_COLOR)
    call cpu_attacked
    pop hl
    pop de
    pop bc
    ret z
    ld a,l
    sub c
    add a,l
    ld l,a
    ld a,(hl)
    or a
    ret nz
    push hl
    ld a,l
    cp c
    jr nc,cc_k
    dec l
    ld a,(hl)
    or a
    jr nz,cc_blocked
    dec l
    jr cc_rook
cc_k:
    inc l
cc_rook:
    ld a,(hl)
    xor b
    cp 4
    pop hl
    jp z,cg_quiet
    ret
cc_blocked:
    pop hl
    ret

; Decode only the moves we actually visit. For a pawn, S_PUSH is the
; forward square, whether the move was a push, a capture or en passant.
IF P_FTRY
cpu_try:
    ld a,(ix+S_MCODE)
    ld d,a
    and 31
    ld (ix+S_SLOT),a
    ld l,a
    ld h,BH
    ld e,(hl)
    ld (ix+S_FROM),e
    ld l,e
    ld b,(hl)
    ld (ix+S_MAN),b
    ld (ix+S_PUT),b
    ld c,(ix+S_TO)
    ld (ix+S_SPEC),0
    ld a,b
    and 7
    dec a
    jr z,ct_pawn
    cp 5
    jr nz,ct_board
    ld l,e
    ld a,c
    sub e
    cp 2
    jr z,ct_king
    cp -2
    jr nz,ct_board
    dec l
    ld (ix+S_EXTRA),l
    dec l
    dec l
    dec l
    jr ct_castle
ct_king:
    inc l
    ld (ix+S_EXTRA),l
    inc l
    inc l
ct_castle:
    ld (ix+S_ROOK),l
    ld (ix+S_PASS),0
    ld (ix+S_SPEC),l
    jr ct_board
ct_pawn:
    ld a,-16
    bit 7,b
    jr z,ct_up
    neg
ct_up:
    ld l,a
    add a,e
    ld (ix+S_PUSH),a
    ld a,c
    cp (ix+S_EP)
    jr nz,ct_promote
    sub l
    ld (ix+S_PASS),a
    ld (ix+S_SPEC),a
    ld (ix+S_ROOK),0
ct_promote:
    ld a,d
    rlca
    rlca
    rlca
    and 7
    jr z,ct_board
    or (ix+S_COLOR)
    ld b,a
    ld (ix+S_PUT),b
ct_board:
    ld l,c
    ld d,(hl)
    ld (ix+S_TAKEN),d
    ld a,(ix+S_QUIET)
    or a
    jr z,ct_play
    dec a
    jr z,ct_guarded
    call ct_delta
    ret nc
ct_guarded:
    ld a,(ix+S_MAN)
    and 7
    cp 2
    jr c,ct_play_reload
    cp 6
    jr z,ct_play_reload
    ld c,a
    ld a,(hl)
    and 7
    cp c
    jr nc,ct_play_reload
    cp 2
    jr nz,ct_losing
    ld a,c
    cp 3
    jr z,ct_play_reload
ct_losing:
    ld a,(ix+S_THEIR)
    sub l
    add a,17
    cp 35
    jr c,ct_play_reload
    ld c,l
    ld d,(ix+FRAME+S_COLOR)
    call cpu_attacked
    ret z
    ld l,c
ct_play_reload:
    ld b,(ix+S_PUT)
    ld e,(ix+S_FROM)
    ld c,(ix+S_TO)
    ld d,(ix+S_TAKEN)
ct_play:
    ld (hl),b
    ld l,e
    ld (hl),0
    ld a,(ix+S_SPEC)
    or a
    jr z,ct_check
    ld a,(ix+S_PASS)
    or a
    jr z,ct_rook
    ld l,a
    ld a,(hl)
    ld (ix+S_PASSMAN),a
    ld (hl),0
    ld a,l
    jr ct_remove
ct_rook:
    ld a,(ix+S_ROOK)
    ld l,a
    ld a,(hl)
    ld (hl),0
    ld l,(ix+S_EXTRA)
    ld (hl),a
    ld a,(ix+S_ROOK)
    ld l,(ix+S_LIMIT)
ct_rook_slot:
    dec l
    cp (hl)
    jr nz,ct_rook_slot
    ld (ix+S_CASTLED),l
    ld a,(ix+S_EXTRA)
    ld (hl),a
    jr ct_exposure
ct_check:
    ld a,d
    or a
    jr z,ct_exposure
    ld a,c
ct_remove:
    ld l,16
    bit 7,(ix+S_COLOR)
    jr z,ct_find
    ld l,0
ct_find:
    cp (hl)
    jr z,ct_found
    inc l
    cp (hl)
    jr z,ct_found
    inc l
    cp (hl)
    jr z,ct_found
    inc l
    cp (hl)
    jr z,ct_found
    inc l
    jr ct_find
ct_found:
    ld (ix+S_CASTLED),l
    ld (hl),0x22
ct_exposure:
IF P_FTRY2
    ld a,(ix+S_KING)
    cp e
    jr z,ct_exp_king
    ex af,af'
    ld a,e
    exx
    ld d,a
    ex af,af'
    ld c,a
    jr ct_pin_after
ct_exp_king:
    ld a,c
    exx
    ld c,a
    jr ct_verify
ct_pin_after:
ELSE
    ld a,(ix+S_KING)
    cp e
    jr z,ct_verify
    ld c,a
    ld a,e
ct_pin:
    ld d,a
ENDIF
ELSE
cpu_try:
    ld a,(ix+S_MCODE)
    and 31
    ld (ix+S_SLOT),a
    ld l,a
    ld h,BH
    ld l,(hl)
    ld (ix+S_FROM),l
    ld a,(hl)
    ld (ix+S_MAN),a
    ld (ix+S_PUT),a
    ld (ix+S_SPEC),0
    and 7
    dec a
    jr z,ct_pawn
    cp 5
    jr nz,ct_board
    ld a,(ix+S_TO)
    sub l
    cp 2
    jr z,ct_king
    cp -2
    jr nz,ct_board
    dec l
    ld (ix+S_EXTRA),l
    dec l
    dec l
    dec l
    jr ct_castle
ct_king:
    inc l
    ld (ix+S_EXTRA),l
    inc l
    inc l
ct_castle:
    ld (ix+S_ROOK),l
    ld (ix+S_PASS),0
    ld (ix+S_SPEC),l
    jr ct_board
ct_pawn:
    ld a,-16
    bit 7,(ix+S_MAN)
    jr z,ct_up
    neg
ct_up:
    ld c,a
    add a,l
    ld (ix+S_PUSH),a
    ld a,(ix+S_TO)
    cp (ix+S_EP)
    jr nz,ct_promote
    sub c
    ld (ix+S_PASS),a
    ld (ix+S_SPEC),a
    ld (ix+S_ROOK),0
ct_promote:
    ld a,(ix+S_MCODE)
    rlca
    rlca
    rlca
    and 7
    jr z,ct_board
    or (ix+S_COLOR)
    ld (ix+S_PUT),a
ct_board:
    ld l,(ix+S_TO)
    ld a,(hl)
    ld (ix+S_TAKEN),a
    ; A recapture on a guarded square can only gain if the victim
    ; covers our investment. Never prune promotions or evasions here.
    ld a,(ix+S_QUIET)
    or a
    jr z,ct_play
    dec a                         ; 1: alfa no ha subido y el generador ya aplico ct_delta
    jr z,ct_guarded
    call ct_delta
    ret nc
ct_guarded:
    ld a,(ix+S_MAN)
    and 7
    cp 2
    jr c,ct_play
    cp 6
    jr z,ct_play
    ld c,a
    ld a,(hl)
    and 7
    cp c
    jr nc,ct_play
    cp 2
    jr nz,ct_losing
    ld a,c
    cp 3
    jr z,ct_play
ct_losing:
    ld a,(ix+S_THEIR)
    sub l
    add a,17
    cp 35
    jr c,ct_play
    ld c,l
    ld d,(ix+FRAME+S_COLOR)
    call cpu_attacked
    ret z
    ld l,c
ct_play:
    ld a,(ix+S_PUT)
    ld (hl),a
    ld l,(ix+S_FROM)
    ld (hl),0
    ld a,(ix+S_SPEC)
    or a
    jr z,ct_check
    ld a,(ix+S_PASS)
    or a
    jr z,ct_rook
    ld l,a
    ld a,(hl)
    ld (ix+S_PASSMAN),a
    ld (hl),0
    ld a,l
    jr ct_remove
ct_rook:
    ld a,(ix+S_ROOK)
    ld l,a
    ld a,(hl)
    ld (hl),0
    ld l,(ix+S_EXTRA)
    ld (hl),a
    ld a,(ix+S_ROOK)
    ld l,(ix+S_LIMIT)
ct_rook_slot:
    dec l
    cp (hl)
    jr nz,ct_rook_slot
    ld (ix+S_CASTLED),l
    ld a,(ix+S_EXTRA)
    ld (hl),a
    jr ct_exposure
ct_check:
    ld a,(ix+S_TAKEN)
    or a
    jr z,ct_exposure
    ld a,(ix+S_TO)
ct_remove:
    ld l,16
    bit 7,(ix+S_COLOR)
    jr z,ct_find
    ld l,0
ct_find:
    ld b,1
    cpir
    dec l
ct_found:
    ld (ix+S_CASTLED),l
    ld (hl),0x22
ct_exposure:
    ld c,(ix+S_KING)
    ld a,(ix+S_FROM)
    cp c
    jr nz,ct_pin
    ld c,(ix+S_TO)
    jr ct_verify
ct_pin:
    ld d,a
ENDIF
    ld a,(ix+S_SPEC)
    or (ix+S_CHECK)
IF P_EVA2
    jr nz,ct_pin_chk
ct_pin_go:
ELSE
    jr nz,ct_verify
ENDIF
    ld (ix+FRAME+S_THEIR),c
    ; Only the ray vacated by this piece can expose the king.
    ld a,d
    call ck_line
    jr z,ct_legal
    ld d,(ix+FRAME+S_COLOR)
    call ck_ray
    jp ct_checked
IF P_EVA2
ct_pin_chk:
    ld a,(ix+S_SPEC)
    or a
    jr nz,ct_verify
    bit 6,(ix+S_STAGE)
    jr nz,ct_pin_go
ENDIF
ct_verify:
    ld (ix+FRAME+S_THEIR),c
    ld d,(ix+FRAME+S_COLOR)
    call cpu_attacked
ct_checked:
IF P_FTRY && P_FTRY2
    jp z,ct_discard_exx
ct_legal:
    exx
    ld h,BH
    ld l,(ix+S_SLOT)
    ld (hl),c
    inc (ix+S_LEGAL)
ct_rights:
    ld a,(ix+S_CASTLE)
    or a
    jr z,ct_rights_done
    push bc
    ld h,c
    ld b,a
    ld a,e
    call cpu_rights
    ld a,h
    call cpu_rights
    ld a,b
    pop bc
ct_rights_done:
    ld (ix+FRAME+S_CASTLE),a
    ld (ix+FRAME+S_EP),0
    ld a,b
    and 7
    dec a
    jr nz,ct_value
    ld a,(ix+S_PUSH)
    add a,a
    sub e
    cp c
    jr nz,ct_value
    ; Sin peon rival al lado no hay captura al paso: la posicion es la misma que sin ella.
    push bc
    ld l,c
    ld c,(ix+FRAME+S_COLOR)
    call cx_ep
    pop bc
    jr nz,ct_value
    ld a,(ix+S_PUSH)
    ld (ix+FRAME+S_EP),a
ct_value:
    ld a,(ix+S_PLY)
    or a
    jr nz,ct_first
IF P_FNODE
    ld (ix+FRAME+S_STAGE),a
ENDIF
    ld a,(cpu_result)
    or a
    jr nz,ct_first
    push bc
    push de
IF P_KEYS
    call cz_child                 ; tras fijar los derechos del hijo, que entran en la clave
ENDIF
    call cpu_remember
    call cpu_publish
    pop de
    pop bc
    ld a,(cpu_keys)
    in a,(0xfe)
    rra
    jr c,ct_first
    ld a,0xfe                     ; BREAK, como en cn_search
    in a,(0xfe)
    rra
    jp nc,cpu_return
ELSE
    jp z,ct_discard
ct_legal:
    ld h,BH
    ld l,(ix+S_SLOT)
    ld a,(ix+S_TO)
    ld (hl),a
    inc (ix+S_LEGAL)
ct_rights:
    ld a,(ix+S_CASTLE)
    or a
    jr z,ct_rights_done
    ld b,a
    ld a,(ix+S_FROM)
    call cpu_rights
    ld a,(ix+S_TO)
    call cpu_rights
    ld a,b
ct_rights_done:
    ld (ix+FRAME+S_CASTLE),a
    ld (ix+FRAME+S_EP),0
    ld a,(ix+S_MAN)
    and 7
    cp 1
    jr nz,ct_value
    ld a,(ix+S_PUSH)
    add a,a
    sub (ix+S_FROM)
    cp (ix+S_TO)
    jr nz,ct_value
    ; Sin peon rival al lado no hay captura al paso: la posicion es la misma que sin ella.
    ld l,(ix+S_TO)
    ld c,(ix+FRAME+S_COLOR)
    call cx_ep
    jr nz,ct_value
    ld a,(ix+S_PUSH)
    ld (ix+FRAME+S_EP),a
ct_value:
    ld a,(ix+S_PLY)
    or a
    jr nz,ct_first
IF P_FNODE
    ld (ix+FRAME+S_STAGE),a
ENDIF
    ld a,(cpu_result)
    or a
    jr nz,ct_first
IF P_KEYS
    call cz_child                 ; tras fijar los derechos del hijo, que entran en la clave
ENDIF
    call cpu_remember
    call cpu_publish
    ld a,(cpu_keys)
    in a,(0xfe)
    rra
    jr c,ct_first
    ld a,0xfe                     ; BREAK, como en cn_search
    in a,(0xfe)
    rra
    jp nc,cpu_return
ENDIF
ct_first:
    ld l,(ix+S_BEST)
    ld h,(ix+S_BEST+1)
    ld (ix+FRAME+S_FIRST),l
    ld (ix+FRAME+S_FIRST+1),h
IF P_PERFT
    ld a,(cpu_mode)
    or a
    jp nz,ct_descend
ENDIF
IF P_FTRY
    ld a,(ix+S_LEFT)
    dec a
    ld (ix+FRAME+S_LEFT),a
    ld (ix+S_CUT),0
    dec a
    cp 127
    jr c,ct_key
    ld a,(ix+S_PLY)
    or a
    jr nz,ct_hash
IF P_FTRY2
IF P_KEYS
    exx
    call cz_child
    exx
ENDIF
    jr ct_hash
ct_key:
IF P_KEYS
    exx
    call cz_child
    exx
ENDIF
    ld a,d
    or (ix+S_CHECK)
    jr nz,ct_hash
ELSE
IF P_KEYS
    call cz_child
ENDIF
    jr ct_hash
ct_key:
IF P_KEYS
    call cz_child
ENDIF
    ld a,(ix+S_TAKEN)
    or (ix+S_CHECK)
    jr nz,ct_hash
ENDIF
    ld a,(ix+S_LEFT)
    cp 10
    jr nc,ct_hash
    ld a,(ix+S_LEGAL)
    cp P_LMRFROM
    jr c,ct_hash
    ld a,(ix+S_RATING)
    cp P_LMRRATE
    jr nc,ct_hash
    dec (ix+FRAME+S_LEFT)
    inc (ix+S_CUT)
ct_hash:
    ; The hash table only orders legal moves. Collisions cannot set a score.
IF P_FTRY2
    ld a,d
    ex af,af'
    ld a,b
    cp (ix+S_MAN)
    jp nz,ct_hash_promo
    ld d,e
    rrca
    rrca
    rrca
    add a,d
    ld l,a
    ld h,ZT / 256
    ld e,(hl)
    ld a,l
    sub d
    add a,c
    ld l,a
    ld a,(hl)
    xor e
    xor (ix+S_KEY)
    cpl
    ld (ix+FRAME+S_KEY),a
    ld a,b
    rlca
    add a,a
    add a,(cw_fast & 255)-4
    ld l,a
    ld h,cw_fast / 256
    ld b,(hl)
    inc l
    ld a,(hl)
    ld h,BH+1
    ld l,d
    ld d,(hl)
    ld l,c
    ld e,(hl)
    ld h,a
    ld a,d
    xor b
    ld l,a
    ld d,(hl)
    ld a,e
    xor b
    ld l,a
    ld a,(hl)
    sub d
    ld l,a
    sbc a,a
    ld h,a
    ld e,(ix+S_VALUE)
    ld d,(ix+S_VALUE+1)
    add hl,de
    ex de,hl
    ld l,c
ct_after_pst:
    ex af,af'
    or a
    jr nz,ct_gain
ELSE
    ld b,(ix+S_MAN)
    ld c,(ix+S_TO)
    ld d,(ix+S_FROM)
    ld a,b
    rrca
    rrca
    rrca
    add a,d
    ld l,a
    ld h,ZT / 256
    ld e,(hl)
    ld a,l
    sub d
    add a,c
    ld l,a
    ld a,(hl)
    xor e
    xor (ix+S_KEY)
    cpl
    ld (ix+FRAME+S_KEY),a
    ld a,b
    cp (ix+S_PUT)
    jp nz,ct_promo_pst
    rlca
    add a,a
    add a,(cw_fast & 255)-4
    ld l,a
    ld h,cw_fast / 256
    ld b,(hl)
    inc l
    ld a,(hl)
    ld h,BH+1
    ld l,d
    ld d,(hl)
    ld l,c
    ld e,(hl)
    ld h,a
    ld a,d
    xor b
    ld l,a
    ld d,(hl)
    ld a,e
    xor b
    ld l,a
    ld a,(hl)
    sub d
    ld l,a
    sbc a,a
    ld h,a
    ld e,(ix+S_VALUE)
    ld d,(ix+S_VALUE+1)
    add hl,de
    ex de,hl
    ld l,c
ct_after_pst:
    ld a,(ix+S_TAKEN)
    or a
    jr nz,ct_gain
ENDIF
    ld a,(ix+S_SPEC)
    or a
    jr z,ct_window
    ld a,(ix+S_ROOK)
    or a
    jr nz,ct_castling
    ld l,(ix+S_PASS)
    ld a,(ix+S_PASSMAN)
ct_gain:
    call cpu_gain
    call cf_take
    jr ct_window
ct_castling:
    call cf_king
ct_window:
IF P_PASO
    call cf_pass
ENDIF
    ld a,d
    cpl
    ld (ix+FRAME+S_VALUE+1),a
ct_low:                           ; eg_note entra aqui con el byte alto ya guardado
    ASSERT ct_low == ct_window + 5; eg_root reescribe LD A,D / CPL / DD en ct_window
    ld a,e
    cpl
    ld (ix+FRAME+S_VALUE),a
    ld a,(ix+S_LO)
    cpl
    ld (ix+FRAME+S_HI),a
    ld a,(ix+S_LO+1)
    cpl
    ld (ix+FRAME+S_HI+1),a
    ld a,(ix+S_CUT)
    or a
    jp nz,ct_lmr_win
ct_full:
    ld a,(ix+S_HI)
    cpl
    ld (ix+FRAME+S_LO),a
    ld a,(ix+S_HI+1)
    cpl
    ld (ix+FRAME+S_LO+1),a
ct_descend:
    ld de,FRAME
    add ix,de
    call cpu_node
    ld de,-FRAME
    add ix,de
IF P_PERFT
    ld a,(cpu_mode)
    or a
    jp nz,ct_discard
ENDIF
    ld a,l
    cpl
    ld l,a
    ld a,h
    cpl
    ld h,a
ct_raise:
ELSE
    ld a,(ix+S_LEFT)
    dec a
    ld (ix+FRAME+S_LEFT),a
IF P_KEYS
    ; El hijo necesita clave si es un nodo interior, o si es la respuesta a la raiz.
    dec a
    cp 127
    jr c,ct_key
    ld a,(ix+S_PLY)
    or a
    jr nz,ct_nokey
ct_key:
    call cz_child
ct_nokey:
ENDIF
    ld (ix+S_CUT),0
    ld a,(ix+S_TAKEN)
    or a
    jr nz,ct_hash
    ld a,(ix+S_CHECK)
    or a
    jr nz,ct_hash
    ld a,(ix+S_LEFT)
    cp 2
    jr c,ct_hash
    cp 10                         ; P_DEEP+1 en el Next pierde: docs/cx5-intentos.md
    jr nc,ct_hash
    ld a,(ix+S_LEGAL)
    cp P_LMRFROM
    jr c,ct_hash
    ld a,(ix+S_RATING)
    cp P_LMRRATE
    jr nc,ct_hash
    dec (ix+FRAME+S_LEFT)
    inc (ix+S_CUT)
ct_hash:
    ; The hash table only orders legal moves. Collisions cannot set a score.
    ld b,(ix+S_MAN)
    ld c,(ix+S_TO)
    ld d,(ix+S_FROM)
    ld a,b
    rrca
    rrca
    rrca
    add a,d
    ld l,a
    ld h,ZT / 256                 ; cualquier pagina fija sirve para la clave corta
    ld e,(hl)
    ld a,l
    sub d                         ; quita el origen
    add a,c
    ld l,a
    ld a,(hl)
    xor e
    xor (ix+S_KEY)
    cpl
    ld (ix+FRAME+S_KEY),a
    ld a,b
    ld l,d
    call cpu_worth
    ld e,(ix+S_VALUE)
    ld d,(ix+S_VALUE+1)
    ld l,a
    ld a,e
    sub l
    ld e,a
    jr nc,ct_noborrow
    dec d
ct_noborrow:
    ld l,c
    ld a,(ix+S_PUT)
    call cpu_gain
    ld l,c
    ld a,(ix+S_TAKEN)
    or a
    jr nz,ct_gain
    ld a,(ix+S_SPEC)
    or a
    jr z,ct_window
    ld a,(ix+S_ROOK)
    or a
    jr nz,ct_castling
    ld l,(ix+S_PASS)
    ld a,(ix+S_PASSMAN)
ct_gain:
    call cpu_gain
    call cf_take
    jr ct_window
ct_castling:
    call cf_king
ct_window:
IF P_PASO
    call cf_pass
ENDIF
    ld a,d
    cpl
    ld (ix+FRAME+S_VALUE+1),a
ct_low:                           ; eg_note entra aqui con el byte alto ya guardado
    ASSERT ct_low == ct_window + 5; eg_root reescribe LD A,D / CPL / DD en ct_window
    ld a,e
    cpl
    ld (ix+FRAME+S_VALUE),a
    ld a,(ix+S_LO)
    cpl
    ld (ix+FRAME+S_HI),a
    ld a,(ix+S_LO+1)
    cpl
    ld (ix+FRAME+S_HI+1),a
    ld a,(ix+S_CUT)
    or a
    jr z,ct_full
    ld l,(ix+FRAME+S_HI)
    ld h,(ix+FRAME+S_HI+1)
    dec hl
    ld (ix+FRAME+S_LO),l
    ld (ix+FRAME+S_LO+1),h
    jr ct_descend
ct_full:
    ld a,(ix+S_HI)
    cpl
    ld (ix+FRAME+S_LO),a
    ld a,(ix+S_HI+1)
    cpl
    ld (ix+FRAME+S_LO+1),a
ct_descend:
    ld de,FRAME
    add ix,de
    call cpu_node
    ld de,-FRAME
    add ix,de
IF P_PERFT
    ld a,(cpu_mode)
    or a
    jp nz,ct_discard
ENDIF
    ld a,l
    cpl
    ld l,a
    ld a,h
    cpl
    ld h,a
    ld a,(ix+S_CUT)
    or a
    jr z,ct_raise
    ld e,(ix+S_LO)
    ld d,(ix+S_LO+1)
    or a
    sbc hl,de
    jr c,ct_discard
    jr z,ct_discard
ct_retry:
    ; Re-search a reduced move or a failed aspiration at full depth.
    ld a,(ix+S_LEFT)
    dec a
    ld (ix+FRAME+S_LEFT),a
    ld l,(ix+S_BEST)
    ld h,(ix+S_BEST+1)
    ld (ix+FRAME+S_FIRST),l
    ld (ix+FRAME+S_FIRST+1),h
    ld (ix+S_CUT),0
    ld a,(ix+S_LO)
    cpl
    ld (ix+FRAME+S_HI),a
    ld a,(ix+S_LO+1)
    cpl
    ld (ix+FRAME+S_HI+1),a
    jr ct_full
ct_raise:
ENDIF
    ld a,(ix+S_PLY)
    or a
    jp z,cx_noise                 ; then ci_verify
ct_raise_now:
    call cpu_raise
    jr c,ct_raised
    jr z,ct_discard
ct_raised:
    push af
    ld a,(ix+S_QUIET)
    or a
    jr nz,ct_raised_quiet
    ld l,(ix+S_KEY)
    ld h,HASH / 256
    ld a,(ix+S_MCODE)
    ld (hl),a
    ld (ix+S_BM),a
    inc h
    ld a,(ix+S_TO)
    ld (hl),a
    ld (ix+S_BM+1),a
    set 2,(ix+S_STAGE)
    ld a,(ix+S_PLY)
    or a
    jr nz,ct_raised_done
    call cpu_remember
    ld a,(ix+S_LEGAL)
    cp 2
    call nc,cpu_publish
IF P_FTRY2
ct_raised_done:
    call ct_undo_nc
    pop af
    ret
ct_raised_quiet:
    ld (ix+S_QUIET),2
    jr ct_raised_done
ct_discard:
ct_undo:
ct_undo_nc:
    ld h,BH
    ld l,(ix+S_SLOT)
    ld a,(ix+S_FROM)
    ld (hl),a
    ld l,a
    ld a,(ix+S_MAN)
    ld (hl),a
    ld l,(ix+S_TO)
    ld c,(ix+S_TAKEN)
    ld (hl),c
    ld a,(ix+S_SPEC)
    or a
    jr z,ct_restore
    ld a,(ix+S_ROOK)
    or a
    jr nz,ct_unrook
    ld l,(ix+S_PASS)
    ld a,(ix+S_PASSMAN)
    ld (hl),a
    ld a,l
    jr ct_replace
ct_restore:
    ld a,c
    or a
    ret z
    ld a,l
    jr ct_replace
ct_unrook:
    ld l,(ix+S_EXTRA)
    ld c,(hl)
    ld (hl),0
    ld l,a
    ld (hl),c
ct_replace:
    ld l,(ix+S_CASTLED)
    ld (hl),a
    ret
ELSE
ct_raised_done:
    pop af
    jr ct_undo
ct_raised_quiet:
    ld (ix+S_QUIET),2
    pop af
    jr ct_undo
ct_discard:
    or a
ct_undo:
    push af
    ld h,BH
    ld l,(ix+S_SLOT)
    ld a,(ix+S_FROM)
    ld (hl),a
    ld l,a
    ld a,(ix+S_MAN)
    ld (hl),a
    ld l,(ix+S_TO)
    ld c,(ix+S_TAKEN)
    ld (hl),c
    ld a,(ix+S_SPEC)
    or a
    jr z,ct_restore
    ld a,(ix+S_ROOK)
    or a
    jr nz,ct_unrook
    ld l,(ix+S_PASS)
    ld a,(ix+S_PASSMAN)
    ld (hl),a
    ld a,l
    jr ct_replace
ct_restore:
    ld a,c
    or a
    jr z,ct_out
    ld a,l
    jr ct_replace
ct_unrook:
    ld l,(ix+S_EXTRA)
    ld c,(hl)
    ld (hl),0
    ld l,a
    ld (hl),c
ct_replace:
    ld l,(ix+S_CASTLED)
    ld (hl),a
ct_out:
    pop af
    ret
ENDIF

cpu_remember:
IF P_KEYS
    ld l,(ix+FRAME+S_ZK)
    ld h,(ix+FRAME+S_ZK+1)
    ld (cx_reply),hl
    ld l,(ix+FRAME+S_ZK+2)
    ld h,(ix+FRAME+S_ZK+3)
    ld (cx_reply+2),hl
    call cx_pv1_note
ENDIF
    ld a,(ix+S_MCODE)
    ld (cpu_pv),a
    ld a,(ix+S_FROM)
    ld (cpu_pick),a
    ld a,(ix+S_TO)
    ld (cpu_pick+1),a
    ld a,(ix+S_PUT)
    cp (ix+S_MAN)
    jr nz,cm_promo
    xor a
cm_promo:
    ld (cpu_pick+2),a
    ret

; The precomputed tables already price pawn structure and files.
; Charge the bishop pair only if the capture removes one of the two.
cf_take:
    ld a,(ix+S_TAKEN)
    and 7
    cp 3
    ret nz
cf_bishop:
    ld a,(ix+FRAME+S_COLOR)
    or 3
    ld c,a
    ld a,(ix+S_CASTLED)
    and 16
    ld l,a
    ld h,BH
    ld b,16
cf_other:
    push hl
    ld l,(hl)
    ld a,(hl)
    pop hl
    cp c
    jr z,cf_pair
    inc l
    djnz cf_other
    ret
cf_pair:
    ld hl,6
    add hl,de
    ex de,hl
    ret

cf_king:
    ld l,a
    ld a,(ix+S_MAN)
    xor 2
    ld c,a
    call cpu_worth
    ld l,a
    ld h,0
    ex de,hl
    or a
    sbc hl,de
    ex de,hl
    ld l,(ix+S_EXTRA)
    ld a,c
    jp cpu_gain

; In a sparse ending, help the stronger king approach its opponent.
; Black's table uses reflected ranks.
cpu_mop:
    ld a,(cpu_mass)
    cp 8
    ret nc
    ld a,d
    cp 0x80
    ret c
    jr nz,co_adv
    ld a,e
    cp 38
    ret c
co_adv:
    ld c,(ix+S_THEIR)
    ld a,c
    sub 0x44
    ld c,a
    ld de,EV_W+320
    bit 7,(ix+S_COLOR)
    jr z,co_up
    ld de,EV_B2+128
    ld a,c
    xor 0x70
    ld c,a
co_up:
    ld a,c
    and 0x70
    rrca
    ld l,a
    ld a,c
    and 7
    or l
co_white:
    ld c,a
    and 7
    ld l,a
    ld a,c
    and 0x38
    ld h,a
    ld b,64
    ld a,e
    add a,63
    ld e,a
co_loop:
    ld a,b
    dec a
    and 0x38
    sub h
    jr nc,co_y
    neg
co_y:
    rrca
    rrca
    rrca
    ld c,a
    ld a,b
    dec a
    and 7
    sub l
    jr nc,co_x
    neg
co_x:
    add a,c
    add a,a
    add a,a
    neg
    add a,56                      ; con menos, las esquinas bajan de 0 y dan la vuelta; la constante se cancela
    ld c,a
    ld a,(de)
    add a,c
    ld (de),a
    dec de
    djnz co_loop
    ret

ck_jump:
    ld (ix+S_CHECK),1            ; preserve Z, cn_all increments this to two
    ret
IF P_FTRY && P_FTRY2
ct_discard_exx:
    exx
    jp ct_discard
ENDIF
cpu_end:
IF P_PERFT=0
    INCLUDE "hueco-2d00.inc"
ENDIF                             ; con P_PERFT el nucleo crece y este hueco no alcanza: va en cxext.asm
IF P_PERFT=0
    INCLUDE "eg-pesos.inc"
    INCLUDE "hueco-2cfa.inc"
ELSE
    defs 0xd00-($-cpu_entry)
    defs 257,0x21
ENDIF
    defs 0xe01-($-cpu_entry)
cpu_coord:
    ld a,l
    sub 0x44
    ld c,a
    and 7
    add a,'a'
    ld (de),a
    inc de
    ld a,c
    rrca
    rrca
    rrca
    rrca
    and 7
    neg
    add a,'8'
    ld (de),a
    inc de
    ret

; Reward quiet cutoffs, with saturation below the killer priority.
cpu_reward:
    ld a,(ix+S_MCODE)
    ld (ix+S_KILLER),a
    rrca
    rrca
    rrca
    ld c,a
    ld a,(ix+S_TO)
    ld (ix+S_KILLER+1),a
    xor c
    ld l,a
    ld h,HISTORY / 256
    ld a,(hl)
    cp 64
    ret nc
    add a,9
    ld (hl),a
    ret

; cpu_prune vive en cxext.asm (CE02-CLAUDE-X).
cpu_rights:
    sub 0x50
    cp 0x60
    ret c
    ld c,a
    and 15
    cp 4
    jr z,cr_q
    cp 8
    jr z,cr_k
    cp 11
    ret nz
    ld a,1
    jr cr_side
cr_q:
    ld a,2
    jr cr_side
cr_k:
    ld a,3
cr_side:
    bit 7,c
    jr z,cr_mask
    add a,a
    add a,a
cr_mask:
    cpl
    and b
    ld b,a
    ret

; A new check requires a direct hit, an exposed ray, or a compound move.
; For the initial board and castling/en passant use the full attack test.
IF P_FTRY
ck_flagged:
    dec a
IF P_FNODE
    jp nz,ck_root_chk
ELSE
    jp nz,cpu_attacked            ; raiz: ataque completo
ENDIF
ck_dmiss:
    inc a                         ; tras el pase no hay jaque
    ret
ck_special:
    ld a,(ix+S_FLAGS)
    or a
    jr nz,ck_flagged
IF P_FNODE
    jp ck_root_chk
ELSE
    jp cpu_attacked
ENDIF
cpu_king_in_check:
    ld a,(ix+S_FLAGS)
    or (ix+S_SPEC-FRAME)
    jr nz,ck_special
ELSE
ck_flagged:
    dec a
IF P_FNODE
    jp nz,ck_root_chk            ; raiz: ataque completo
ELSE
    jp nz,cpu_attacked            ; raiz: ataque completo
ENDIF
ck_dmiss:
    inc a                         ; tras el pase no hay jaque
    ret
cpu_king_in_check:
    ld a,(ix+S_FLAGS)
    or a
    jr nz,ck_flagged
    ld a,(ix+S_SPEC-FRAME)
    or a
IF P_FNODE
    jp nz,ck_root_chk
ELSE
    jp nz,cpu_attacked
ENDIF
ENDIF
    ld a,(ix+S_FROM-FRAME)
    sub c
    ld e,a
    jr nc,ck_kabs
    neg
ck_kabs:
IF EXT & 255
    add a,ck_vector & 255
ENDIF
    ld l,a
    ld h,ck_vector / 256
    ld b,(hl)
    bit 5,b
    jr z,ck_direct
    call ck_slider
    ret z
ck_direct:
    ld a,(ix+S_TO-FRAME)
    sub c
    ld e,a
    jr nc,ck_dabs
    neg
ck_dabs:                          ; ck_line aqui mismo: si no hay linea, no hay jaque
IF EXT & 255
    add a,ck_vector & 255
ENDIF
    ld l,a
    ld h,ck_vector / 256
    ld a,(hl)
    or a
    jr z,ck_dmiss
    ld b,a
    ld a,(ix+S_PUT-FRAME)
    and 7
    add a,ck_type-cpu_entry
    ld l,a
    ld h,0x20
    ld a,(hl)
    and b
    jr z,ck_dmiss
    cp 4                         ; knight
    jp z,ck_jump
    jp nc,ck_slider              ; bishop, rook or queen
    ld a,e                       ; white attacks towards lower mailbox addresses
    xor d
    and 0x80
    ret nz
    jp ck_jump

; Stand pat has raised alpha already. A capture must at least
; cover the remaining gap, with headroom for square bonuses.
ct_delta:
    ld a,(ix+S_MCODE)
    and 0xe0
    jr nz,cd_take
    ld a,(hl)
    and 7
    jr z,cd_take
    push hl
    ld l,(ix+S_VALUE)
    ld h,(ix+S_VALUE+1)
IF P_NN32
    call nn_add_hl_d
ENDIF
    ld e,(ix+S_LO)
    ld d,(ix+S_LO+1)
    or a
    sbc hl,de
    ex de,hl
    ld hl,cd_prices-1
    ld c,a
    ld b,0
    add hl,bc
    ld l,(hl)
    ld h,b
    add hl,de
    pop hl
    ret
cd_take:
    scf
    ret
cd_prices:
    defb P_VP,P_VN,P_VB,P_VR,P_VQ

cpu_more:
    INCLUDE "hueco-3000.inc"
    defs 0x1000-($-cpu_entry)
    PHASE EXT
EV_HALF EQU 3*64                  ; three piece-square tables per half
ce_unpack:
    ld de,EV_W
    ld b,48
cn_row:
    ld c,(hl)
    inc hl
    push bc
    ld b,4
cn_pair:
    ld a,(hl)
    and 0xf0
    rrca
    rrca
    rrca
    rrca
    add a,c
    ld (de),a
    inc de
    ld a,(hl)
    and 15
    add a,c
    ld (de),a
    inc de
    inc hl
    djnz cn_pair
    pop bc
    djnz cn_row
cn_share:
    ld hl,EV_W
    ld de,EV_B1
    ld bc,EV_HALF
    ldir
    ld de,EV_B2
    ld c,EV_HALF
    ldir
    ret

; XOR off the mailbox origin and reverse Black's ranks in one lookup.
cw_fast:
    defw EV_W+36,EV_B1+28,EV_W+100,EV_B1+92,EV_W+164,EV_B1+156,EV_W+228,EV_B2+28,EV_W+292,EV_B2+92,EV_W+356,EV_B2+156
ASSERT (cw_fast & 255) <= 232

; At depth three and beyond, search a window around the previous
; score. On either bound repeat at full width using the new move order.
cpu_iteration:
    ld a,(cpu_depth)
    cp 3
    jr c,ci_node
    ld a,(cpu_mode)
    or a
    jr nz,ci_node
    ld hl,(cpu_score)
    ld a,h
    xor 0x80
    ld h,a
    ld de,-P_ASP
    add hl,de
    ld (ROOT+S_LO),hl
    ld de,2*P_ASP
    add hl,de
    ld (ROOT+S_HI),hl
ci_node:
    jp cpu_node
ci_verify:
    ld de,(ROOT+S_HI)
    or a
    sbc hl,de
    jr nc,ci_high
    add hl,de
    ld a,(ROOT+S_LEGAL)
    dec a
    jr nz,ci_raise
    ld de,(ROOT+S_LO)
    or a
    sbc hl,de
    jr c,ci_low
    jr z,ci_low
    add hl,de
ci_raise:
    jp ct_raise_now
; Only the first legal root move can fail low against the initial window.
ci_low:
    ld hl,1
    ld (ROOT+S_LO),hl
    jr ci_re
; This move is already better than all earlier moves in this iteration.
ci_high:
    call cpu_remember
    call cpu_publish
    ld hl,0xfffe
    ld (ROOT+S_HI),hl
ci_re:
    jp ct_retry

; C = king, D = enemy colour, B = vector, E = signed displacement.
; Only the first occupied square can attack. The border is never empty.
ck_ray:
    ld a,b
    rlca
    rlca
    and 3
    jr z,ck_rank
    add a,13
ck_rank:
    inc a
    bit 7,e
    jr z,ck_forward
    neg
ck_forward:
    ld e,a
    ld h,BH
    ld l,c
ck_scan:
    ld a,l
    add a,e
    ld l,a
    ld a,(hl)
    or a
    jr z,ck_scan
    xor d
    cp 5
    ret z
    bit 6,b
    jr z,ck_orthogonal
    inc a
ck_orthogonal:
    cp 4
    ret
    INCLUDE "hueco-3300.inc"
    INCLUDE "cx5.inc"
    INCLUDE "eg-raiz.inc"
    defs EXT + 768 - $
; Bits 1..5 are attack masks. Bits 6..7 encode steps 1, 15, 16, 17.
ck_vector:
    defb 0,48,48,48,48,48,48,48,0,0,0,0,0,0,4
    defb 106,176,234,4,0,0,0,0,0,0,0,0,0,0,0
    defb 104,4,176,4,232,0,0,0,0,0,0,0,0,0,0
    defb 104,0,0,176,0,0,232,0,0,0,0,0,0,0,0
    defb 104,0,0,0,176,0,0,0,232,0,0,0,0,0,0
    defb 104,0,0,0,0,176,0,0,0,0,232,0,0,0,0
    defb 104,0,0,0,0,0,176,0,0,0,0,0,232,0,0
    defb 104,0,0,0,0,0,0,176,0,0,0,0,0,0,232
; The last move may have attacked a piece. Order its evasions
; before reducing this ply, even if they lose square-table points.
IF P_FGEN
cg_piece_pst:
    rlca
    add a,a
    add a,(cw_fast & 255)-4
    ld l,a
    ld h,cw_fast / 256
    ld a,(hl)
    ld (cg_rank+1),a
    inc l
    push hl
    ld h,BH+1
    ld l,c
    xor (hl)
    pop hl
    ld h,(hl)
    ld l,a
    ld a,h
    ld (cg_page+1),a
    ld a,(hl)
ELSE
cg_table:
    push af
    ld a,h
    ld (cg_page+1),a
    ld a,l
    and 0xc0
    bit 7,b
    jr z,cg_base
    xor 0x38
cg_base:
    xor 0x24                      ; el mapa difiere en 0x24 del orden de las tablas
    ld (cg_rank+1),a
    pop af
ENDIF
cg_prioritize:
    sub 32
    ld (cg_prior+1),a
    ld a,(cpu_kind)
    dec a
    ret z
cg_pto:
    ld a,0                        ; destino de la ultima jugada rival
    sub c
    jr nc,cg_delta
    neg
cg_delta:
IF EXT & 255
    add a,ck_vector & 255
ENDIF
    ld l,a
    ld h,ck_vector / 256
    ld a,(hl)
cg_pmask:
    and 0                         ; tipo de esa pieza
    ret z
    ld hl,cg_prior+1
    ld a,(hl)
    sub 15
    ld (hl),a
    ld a,15                       ; A = premio en todas las salidas: las demas devuelven 0
    ret

; Count a pawn push on ranks four through seven only after checking
; all three files in front of it. Ignore enemy pawns already passed.
IF P_PASO
cf_pass:
    ld a,(ix+S_PUT)
    and 7
    dec a
    ret nz
    ld l,(ix+S_TO)
    ld h,BH
    ld a,l
    ld b,-16
    bit 7,(ix+S_COLOR)
    jr z,cf_pushed
    cpl
    ld b,16
cf_pushed:
    and 0xf0
    cp 0x90
    ret nc
    ld a,(ix+FRAME+S_COLOR)
    inc a
    ld c,a
cf_scan:
    ld a,l
    add a,b
    ld l,a
    ld a,(hl)
    cp 0x7f
    jr z,cf_advance
    cp c
    ret z
    dec l
    ld a,(hl)
    cp c
    ret z
    inc l
    inc l
    ld a,(hl)
    cp c
    ret z
    dec l
    jr cf_scan
cf_advance:
    ld hl,5
    ld a,(cpu_mass)
    cp 14
    jr nc,cf_done
    add hl,hl
cf_done:
    add hl,de
    ex de,hl
    ret
ENDIF

cg_store:
    push bc
    jp cg_inline

cpu_gain:
    call cpu_worth
    add a,e
    ld e,a
    ret nc
    inc d
    ret

; Return the vector in B, signed offset in E and NZ on a queen line.
ck_line:
    sub c
    ld e,a
    jr nc,ck_abs
    neg
ck_abs:
IF EXT & 255
    add a,ck_vector & 255
ENDIF
    ld l,a
    ld h,ck_vector / 256
    ld b,(hl)
    bit 5,b
    ret

    INCLUDE "hueco-3480.inc"
    INCLUDE "eg-menores.inc"
cpu_ext_end:
    defs EXT + 1152 - $
    DEPHASE
ASSERT $-cpu_entry == 5248

IFDEF EVAL
; La ventana del Spectranext no alcanza hasta 0x3480: la evaluacion de la raiz y sus filas van en RAM.
    PHASE EVAL
    INCLUDE "eval5.inc"
    INCLUDE "eg-tabla.inc"
    INCLUDE "eg-meta.inc"
ce_eval_end:
    DEPHASE
    PHASE ROWS
    INCLUDE "filas3.inc"
    INCLUDE "filas.inc"
    INCLUDE "eg-peon.inc"
    INCLUDE "eg-color.inc"
IFDEF TT_FAST_WIPE
    INCLUDE "cxtt2mb.inc"
ENDIF
ce_rows_end:
    DEPHASE
IFDEF FAST_SEARCH
; Next: codigo caliente de busqueda y generacion de jugadas en pagina 14 sin esperas.
    PHASE FAST_SEARCH
    INCLUDE "cxext.asm"
    INCLUDE "moves.inc"
IF P_QCAP
    INCLUDE "qcap_hot.inc"
ENDIF
ce_fast_end:
    ASSERT $ <= WORK
    DEPHASE
ENDIF
ELSE
    INCLUDE "eval5.inc"
    INCLUDE "filas3.inc"
    INCLUDE "eg-tabla.inc"
ce_selector_end:
    ASSERT $-cpu_entry <= WORK-0x2000
    ; El mapa de casillas solo usa 0x44..0xbb de su pagina: los dos margenes llevan codigo de la raiz.
    defs WORK+0x100-0x2000-($-cpu_entry)
    INCLUDE "eg-peon.inc"
    ASSERT $-cpu_entry <= WORK+0x144-0x2000
    defs WORK+0x1bc-0x2000-($-cpu_entry)
    INCLUDE "eg-meta.inc"
    INCLUDE "eg-color.inc"
    ASSERT $-cpu_entry <= WORK+0x240-0x2000       ; debajo de la pila, que usa 64 B de los 416 que quedan
    defs STACK_TOP-0x2000-($-cpu_entry)
    INCLUDE "filas.inc"
    ASSERT $-cpu_entry <= 0x1dc0
    defs 0x1dc0-($-cpu_entry)
ENDIF
; ---- CE02-CLAUDE-X: memoria experimental a partir de XBASE ----
    PHASE XBASE
ZT:
    INCLUDE "ztab.inc"
; Files A..H in the high nibble, ranks 8..1 in the low one. Alineada a pagina tras ZT.
trace_font:
    defb 0x4e,0xaa,0xee,0xaa,0xae
    defb 0xce,0xa2,0xc4,0xa4,0xc4
    defb 0x6e,0x88,0x8e,0x8a,0x6e
    defb 0xce,0xa8,0xae,0xa2,0xce
    defb 0xea,0x8a,0xce,0x82,0xe2
    defb 0xee,0x82,0xc6,0x82,0x8e
    defb 0x6e,0x82,0xae,0xa8,0x6e
    defb 0xa4,0xac,0xe4,0xa4,0xae
    ASSERT (trace_font & 255) == 0
IFNDEF FAST_SEARCH
    INCLUDE "cxext.asm"
    INCLUDE "moves.inc"
ENDIF
IF P_EVA2
    INCLUDE "evasion.inc"
ENDIF
IF P_QCAP
    INCLUDE "qcap.inc"
ENDIF
IFNDEF RELAC_FETCH
    INCLUDE "relac.inc"
ELSE
IFDEF RELAC_BANK13
; Copy one relac.inc phase from Classic divMMC Bank 13 (0x3412..0x3D65) into TT
; (wiped later by cx_begin). Runs in XBASE (0x9000+) with RAM stack at TT+0x500.
; Under linked firmware/THINK (I == 0xFE), interrupts stay enabled across LDIR
; and ev_rel_bank (CLASSIC_THINK_VARS - 1) lets resume restore Bank 13 on pause.
ev_rel_bank EQU DIVMMC_GAME_SP - 3
ev_fetch_relac:
    call ce_unpack
    pop bc
    ld (ev_rel_ret),bc
    pop hl
    ld bc,RELAC_MAX
    ld de,TT
    ld a,i
    cp 0xfe
    jr nz,ev_rel_di
    ld (ev_rel_sp),sp
    ld sp,TT+0x500
    ld a,0x8d
    ld (ev_rel_bank),a
    out (0xe3),a
    ldir
    ld a,0x8e
    ld (ev_rel_bank),a
    out (0xe3),a
    ld sp,(ev_rel_sp)
    jr ev_rel_done
ev_rel_di:
    di
    ld (ev_rel_sp),sp
    ld sp,TT+0x500
    ld a,0x8d
    out (0xe3),a
    ldir
    ld a,0x8e
    out (0xe3),a
    ld sp,(ev_rel_sp)
    ei
ev_rel_done:
    ld hl,TT
    push hl
    ld hl,(ev_rel_ret)
    jp (hl)
ev_rel_sp:
    defw 0
ev_rel_ret:
    defw 0
ELSE
; Copy one relac.inc phase from SpectraNext OVL page tail (Page A 0x16AC..0x1FFF)
; into TT (wiped later by cx_begin). Runs in XBASE (0x9000+) with RAM stack at
; TT+0x500 and EI enabled across ldir; SPXN_WIN_A tracks active Page A so THINK
; pause/resume restores relac_page seamlessly, while DI wraps only SETPAGEA (0x3E33).
ASSERT (er_mg / 256) < (er_eg / 256) && (er_eg / 256) < (er_fin / 256)
ev_fetch_relac:
    call ce_unpack
    pop bc
    ld (ev_rel_ret),bc
    pop hl
    ld (ev_rel_src),hl
    ld (ev_rel_sp),sp
    ld sp,TT+0x500
ev_rel_page_op:
    ld a,0xd1
    call ev_rel_switch
    ld hl,(ev_rel_src)
    ld a,h
    cp er_eg / 256
    ld bc,760
    jr nc,ev_rel_len
    ld bc,868
ev_rel_len:
    ld de,TT
    ldir
ev_rel_p1_op:
    ld a,0xc4
    call ev_rel_switch
    ld sp,(ev_rel_sp)
    ld hl,TT
    push hl
    ld hl,(ev_rel_ret)
    jp (hl)
ev_rel_switch:
    push ix
    push iy
    ld (SPXN_WIN_A),a
    di
    call 0x3e33
    ei
    or a
    pop iy
    pop ix
    ret
ev_rel_sp:
    defw 0
ev_rel_ret:
    defw 0
ev_rel_src:
    defw 0
ENDIF
ENDIF
IF P_PERFT=0
    INCLUDE "eg-nodo.inc"
    INCLUDE "azar.inc"
ELSE
cx_noise EQU ci_verify
ENDIF
cpu_keys:   defb 0x7f             ; SPACE's half-row, for BREAK; THINK sets 0xff in the player's turn
    INCLUDE "trace.inc"
; HL negativo si la nota cae mas de P_DROP frente a la vuelta anterior.
cx_score:
    ld (cpu_score),hl
    sbc hl,de                     ; XOR en cs_commit deja C a cero
    ld de,P_DROP
    jp po,cx_scok
    ld de,0x8000
cx_scok:
    add hl,de
    ret
; BC identifica la jugada completa (ficha y promocion, destino).
; Tiempo restante hasta el tope de 2 niveles. Si la jugada se mantiene
; P_STREAK vueltas, parar a los 7/16 del nivel. Si cambia o cae la nota, a 11/16.
; Con cpu_max = 9 (THINK antes del acierto), solo registra racha y sigue a cx_capped.
cx_clock:
    ld hl,(cx_previous)
    ld (cx_previous),bc
    sbc hl,bc                     ; CP 7 dio NC
    ld hl,cx_streak
    jr z,cx_repeat_move
    ld (hl),0
cx_repeat_move:
    inc (hl)
    cp 7
    jp nz,cx_capped
    ld a,(hl)
    bit 7,d
    ld hl,(cpu_frames)
    ld d,h
    ld e,l
    ld b,P_UNC-1
    jr nz,cx_mul
    cp P_STREAK
    jr c,cx_mul
    ld b,P_STB-1
cx_mul:
    add hl,de
    djnz cx_mul
    ld b,4
cx_div:
    srl h
    rr l
    djnz cx_div                   ; nivel * P_STB o P_UNC / 16
cx_time:
    ld de,(0x5c78)
    add hl,de
    ld de,(cpu_until)
IF P_FGEN
cx_time_left:
    or a
    sbc hl,de
    bit 7,h
    ret z
    ld a,P_DEEP
    jp cx_capped
ELSE
    jp cx_time_left
ENDIF
IF P_FGEN
cx_dropped: defb 1
IF P_FUT
cx_drop_sync:
    ld a,(cx_dropped)
    or a
    ret nz
    inc a
    ld (cx_dropped),a
    set 5,(ix+S_STAGE)
    ret
ENDIF
ENDIF
IF P_FNODE
ck_root_chk:
    ld (ix+S_CHECK),0
    jp cpu_attacked
ENDIF
IF P_FTRY
IF P_FTRY2
ct_hash_promo:
    ld b,(ix+S_MAN)
    ld d,e
    ld a,b
    rrca
    rrca
    rrca
    add a,d
    ld l,a
    ld h,ZT / 256
    ld e,(hl)
    ld a,l
    sub d
    add a,c
    ld l,a
    ld a,(hl)
    xor e
    xor (ix+S_KEY)
    cpl
    ld (ix+FRAME+S_KEY),a
    ld a,b
    ld l,d
    call cpu_worth
    ld e,(ix+S_VALUE)
    ld d,(ix+S_VALUE+1)
    ld l,a
    ld a,e
    sub l
    ld e,a
    jr nc,ct_pp_nb
    dec d
ct_pp_nb:
    ld l,c
    ld a,(ix+S_PUT)
    call cpu_gain
    ld l,c
    jp ct_after_pst
ELSE
ct_promo_pst:
    ld l,d
    call cpu_worth
    ld e,(ix+S_VALUE)
    ld d,(ix+S_VALUE+1)
    ld l,a
    ld a,e
    sub l
    ld e,a
    jr nc,ct_pp_nb
    dec d
ct_pp_nb:
    ld l,c
    ld a,(ix+S_PUT)
    call cpu_gain
    ld l,c
    jp ct_after_pst
ENDIF

ct_lmr_win:
    ld l,(ix+FRAME+S_HI)
    ld h,(ix+FRAME+S_HI+1)
    dec hl
    ld (ix+FRAME+S_LO),l
    ld (ix+FRAME+S_LO+1),h
    ld de,FRAME
    add ix,de
    call cpu_node
    ld de,-FRAME
    add ix,de
    ld a,l
    cpl
    ld l,a
    ld a,h
    cpl
    ld h,a
    ld e,(ix+S_LO)
    ld d,(ix+S_LO+1)
    or a
    sbc hl,de
    jp c,ct_discard
    jp z,ct_discard
ct_retry:
    ld a,(ix+S_LEFT)
    dec a
    ld (ix+FRAME+S_LEFT),a
    ld l,(ix+S_BEST)
    ld h,(ix+S_BEST+1)
    ld (ix+FRAME+S_FIRST),l
    ld (ix+FRAME+S_FIRST+1),h
    ld (ix+S_CUT),0
    ld a,(ix+S_LO)
    cpl
    ld (ix+FRAME+S_HI),a
    ld a,(ix+S_LO+1)
    cpl
    ld (ix+FRAME+S_HI+1),a
    jp ct_full
ENDIF
IFDEF QCAP_IN_P14
    INCLUDE "cx_p14_cold.inc"
ENDIF
IFDEF KPK_PAGE
    INCLUDE "cxnext.inc"
ENDIF
IF P_NN32
    INCLUDE "nn32_bridge.inc"
ENDIF
cx_end:
    ASSERT cx_end <= XBASE_END
IF P_PERFT=0
    defs XBASE_END-$            ; bloque libre hasta el fin del codigo en XBASE
ELSE
    defs TT+TT_N*8-$
    INCLUDE "eg-pesos.inc"      ; con P_PERFT no queda sitio en el nucleo ni en el bloque alto
    INCLUDE "hueco-2d00.inc"
    INCLUDE "eg-nodo.inc"
ENDIF
    DEPHASE
