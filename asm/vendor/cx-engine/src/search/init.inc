; Inicio de busqueda: deshacer cualquier parche que dejara una busqueda cortada a medias.
cx_init:
IF P_FUT && P_FGEN
    ld a,1
    ld (cx_dropped),a
ENDIF
    CX_HAL_CLOCK_A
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

