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
IFDEF CX_ABI_V1
    ld (cpu_result),hl
ELSE
    ld (cpu_done),hl
ENDIF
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
    ld h,cpu_entry / 256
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
IF P_NNC
    call nnc_root                 ; eg_root y despues la red
ELSE
    call eg_root                  ; finales especiales; devuelve DE = 0x8000
ENDIF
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
IF P_PERFT
    ld a,(cpu_mode)
    or a
    call z,cx_begin
ELSE
    call cx_begin
ENDIF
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

cx_arm:
    CX_HAL_ARM_LOCK
    CX_HAL_CLOCK_HL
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
    CX_HAL_ARM_UNLOCK
    ret

cpu_publish:
IF P_KEYS
    ld hl,(cx_reply)
    ld (cx_ring),hl
    ld a,(cx_reply+2)
    ld (cx_ring+2),a
ENDIF
IFDEF CX_ABI_V1
    call cx_publish_bin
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

