; Return FRAMES in HL for the node deadline. Sample the live path at most
; once per eight frames. THINK disables BREAK and keeps the path private.
cpu_trace:
    ld c,(ix+S_PLY)
    inc c
    dec c
    ret z
    ld (trace_last+1),a
    push ix
    ld ix,ROOT
    ld e,0xd3                    ; ULA x152 y114, inside the chat clear band
    ld b,4
trace_move:
    dec c
    jp m,trace_empty
    ld a,(ix+FRAME+S_FLAGS)      ; never show a null move or its descendants
    or a
    jr nz,trace_empty
    ld a,(ix+S_FROM)
    call trace_square
    ld a,(ix+S_TO)
    jr trace_to
trace_empty:
    xor a
    ld c,a
    call trace_square            ; returns A = 0
trace_to:
    call trace_square
    inc e
    push bc
    ld bc,FRAME
    add ix,bc
    pop bc
    djnz trace_move
    pop ix
    ret

; A mailbox square (0x44 = A8), or zero to erase both characters.
trace_square:
    push bc
    ld d,0x4a
    ld hl,ck_vector+8             ; cinco ceros en una misma pagina en todos los equipos
    ld b,h
    ld c,l
    or a
    jr z,trace_pair
    ld h,trace_font / 256
    ld b,h
    sub 0x44
    ld c,a
    call trace_glyph
    ld a,c
    ld c,l
    rrca
    rrca
    rrca
    rrca
    call trace_glyph
trace_pair:
    ld a,(bc)
    xor (hl)
    and 0xf0
    xor (hl)
    ld (de),a
    inc bc
    inc l
    inc d
    ld a,d
    sub 0x4f
    jr nz,trace_pair
    inc e
    pop bc
    ret
trace_glyph:
    and 7
    ld l,a
    add a,a
    add a,a
    add a,l
    ld l,a
    ret
    ASSERT (ck_vector / 256) == ((ck_vector+12) / 256)

IFDEF DIVMMC_GAME_SP
; The synchronous caller saved a main RAM stack (>= 0xC000, bit 6 set).
; THINK saved its private stack in 0xB5F4..0xB5FF (bit 6 clear).
    ASSERT (DIVMMC_GAME_SP & 0x4000) == 0
trace_nmi:
    ld hl,(cpu_save)
    bit 6,h
    jr nz,trace_stack
    ld hl,(DIVMMC_GAME_SP)
trace_stack:
    di
    ld (trace_sp+1),sp
    ld sp,hl
    call cpu_unmap
    ld a,0x8e
    out (0xe3),a
trace_sp:
    ld sp,0
    ei
    ret

; DI, main RAM stack. An NMI fetch under CONMEM executed RET but latched
; automap. Release it via the esxDOS RET before fetching the Spectrum PUSH AF.
cpu_unmap:
    xor a
    out (0xe3),a
    ld a,(0x0066)
    cp 0xc9
    ret nz
    call 0x1ffa
    call 0x0066                   ; the menu
IF P_NNC
    ld a,0x18                     ; it can overwrite the net's banks: JR, the tables alone until the next search
    ld (nnc_gate),a
ENDIF
    ret
ENDIF
