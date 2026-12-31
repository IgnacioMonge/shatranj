; Platform-agnostic live PV writer and optional vector callbacks for generic_flat.
; Writes up to 4 root PV moves into cx_pv[0..7] as (from_sq, to_sq) in 0..63
; (0xFF = empty). Zero screen or hardware I/O.

cpu_trace:
    ld c,(ix+S_PLY)
    inc c
    dec c
    ret z
    ld (trace_last+1),a
    push ix
    ld ix,ROOT
    ld de,cx_pv
    ld b,4
cx_tr_move:
    dec c
    jp m,cx_tr_empty
    ld a,(ix+FRAME+S_FLAGS)      ; hide null moves and their descendants
    or a
    jr nz,cx_tr_empty
    ld a,(ix+S_FROM)
    call cx_mb_sq64
    ld (de),a
    inc de
    ld a,(ix+S_TO)
    call cx_mb_sq64
    ld (de),a
    inc de
    jr cx_tr_next
cx_tr_empty:
    ld a,0xff
    ld (de),a
    inc de
    ld (de),a
    inc de
    xor a
    ld c,a
cx_tr_next:
    push bc
    ld bc,FRAME
    add ix,bc
    pop bc
    djnz cx_tr_move
    pop ix
IF CX_HAL_VECTORS
    ld hl,(cx_vec_trace)
    ld a,h
    or l
    ret z
    push ix
    push iy
    ld a,(cpu_depth)
    ex de,hl
    ld hl,cx_pv
    call cx_vec_call_de
    pop iy
    pop ix
ENDIF
    ret

; Return CF=1 iff depth 1 has completed (cpu_done != 0) and host requested abort
; via cx_abort (+0x0F) or optional cx_vec_abort callback (CX_HAL_VECTORS=1).
cx_hal_check_abort:
    ld a,(cpu_done)
    or a
    ret z                         ; never abort before depth 1 completes (CF=0)
    ld a,(cx_abort)
    or a
    jr nz,cx_hca_yes
IF CX_HAL_VECTORS
    ld hl,(cx_vec_abort)
    ld a,h
    or l
    ret z                         ; or l cleared CF
    push bc
    push de
    push ix
    push iy
    ex de,hl
    call cx_vec_call_de           ; returns CF=1 to abort
    pop iy
    pop ix
    pop de
    pop bc
    ret
ELSE
    ret                           ; or a cleared CF
ENDIF
cx_hca_yes:
    scf
    ret

IF CX_HAL_VECTORS
cx_vec_call_de:
    push de
    ret

; Read clock via cx_vec_clock if non-zero, else CX_CLOCK_ADDR.
cx_hal_clock_a:
    push hl
    ld hl,(cx_vec_clock)
    ld a,h
    or l
    jr z,cx_hca_mem
    push bc
    push de
    push ix
    push iy
    ex de,hl
    call cx_vec_call_de           ; returns ticks in HL
    pop iy
    pop ix
    pop de
    pop bc
    ld a,l
    pop hl
    ret
cx_hca_mem:
    ld a,(CX_CLOCK_ADDR)
    pop hl
    ret

cx_hal_clock_hl:
    push af
    ld hl,(cx_vec_clock)
    ld a,h
    or l
    jr z,cx_hchl_mem
    push bc
    push de
    push ix
    push iy
    ex de,hl
    call cx_vec_call_de           ; returns ticks in HL
    pop iy
    pop ix
    pop de
    pop bc
    pop af
    ret
cx_hchl_mem:
    ld hl,(CX_CLOCK_ADDR)
    pop af
    ret

cx_hal_clock_de:
    push hl
    call cx_hal_clock_hl
    ex de,hl
    pop hl
    ret
ENDIF
