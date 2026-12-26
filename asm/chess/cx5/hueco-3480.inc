; Rutinas completas que ocupan el relleno del nucleo anterior a 0x3480. No dependen de su posicion.

; L = peon que avanzo dos casillas, C = color que captura. Z si tiene un peon al lado.
cx_ep:
    inc c
    ld h,BH
    dec l
    ld a,(hl)
    cp c
    ret z
    inc l
    inc l
    ld a,(hl)
    cp c
    ret

IF P_FUT
; La jugada a C tiene geometria de jaque y HL apunta a su vector. NZ si da jaque: peon o caballo,
; o pieza de linea sin nada entre el rey y el destino. Conserva BC, DE.
cx_clear:
    ld a,(cpu_kind)
    cp 3
    ret c
    push bc
    push de
    ld b,(hl)
    ld a,c
    ld d,a
    ld hl,cg_their+1
    ld c,(hl)
    sub c
    ld e,a
    call ck_ray                   ; L = primera casilla ocupada desde el rey
    ld a,d
    cp l
    bit 7,e
    jr z,cx_clearup
    ccf
cx_clearup:
    pop de
    pop bc
    sbc a,a
    ret
ENDIF

; Inicio de busqueda: deshacer cualquier parche que dejara una busqueda cortada a medias.
cx_init:
IF P_FUT && P_FGEN
    ld a,1
    ld (cx_dropped),a
ENDIF
    ld a,(0x5c78)
    xor 0x80
    ld (cn_frame+1),a
IF P_EVA
    call cx_evrestore
    xor a
    ld (cx_stamp),a
    ld hl,MARK
    ld b,a
cx_init_z:
    ld (hl),a
    inc l
    djnz cx_init_z
ENDIF
; Restaura las entradas del generador tras la pasada de tranquilas. Conserva DE.
cx_unpatch:
    ld a,0xe6                     ; AND n
    ld (cg_capture),a
    ld a,0xc5                     ; PUSH BC
    ld (cg_choices),a
    ld a,0xa8                     ; XOR B
    ld (gx_hit),a
    ld hl,0xcd2d                  ; DEC L / CALL ...
    ld (cg_diag),hl
IF P_FUT
    xor a
    ld (cx_futon),a
    ld hl,0x0a18                  ; JR cg_keep
    ld (cg_fut),hl
ENDIF
    ret

IF P_FGEN=0
cx_time_left:
    or a
    sbc hl,de
    bit 7,h
    ret z
    ld a,P_DEEP
    jp cx_capped
ENDIF
