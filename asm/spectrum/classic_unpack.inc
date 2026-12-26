; Classic ZX0 v1, based on Einar Saukas' standard decoder.
IFDEF cbz_source
ASSERT cbz_input_end = 0xf800
ASSERT cbz_source > 0x7000
ASSERT 0x7000 + cbz_size < cbz_input_end
classic_unpack:
    di
    exx                            ; L' = rear pawn, B' = offsets until next step
    ld l, loading_second
    ld b, l
    exx
    ld hl, cbz_source
    ld bc, cbz_checksum
    ld ix, cbz_limits
    call cbz_decode
    jr nz, cbz_error
    ei
    jp 0x7000
cbz_error:
    call loading_hide
    ld a, 2
    out (254), a
    halt
    jr cbz_error
cbz_limits:
    DEFB cbz_input_end / 256, 0x70
    DEFW 0x7000 + cbz_size

; After the CRT takes over the stack, the 3D decode must stay inside BOOT.
loading_step:
    ld a, (ix+1)
    cp 0x70
    ret nz
    jp loading_frame
ENDIF

; Both cold-boot calls run under DI. HL = stream, BC = checksum, IX points
; to input end page, first output page and exclusive output end. Return Z
; on success. A malformed stream can fail at any depth inside an Elias code.
cbz_sp: DEFW 0
cbz_decode:
    ld (cbz_sp), sp
    push bc
    ld d, (ix+1)
    ld e, 0
    push de
    ld bc, 0xffff
    push bc
    ld a, 0x80
cbz_literals:
    call cbz_elias
    ex af, af'                     ; park the bit buffer through all bounds checks
    call cbz_room
    push hl
    add hl, bc
    jp c, cbz_invalid
    ld a, h
    cp (ix+0)                      ; an end marker must still follow
    jp nc, cbz_invalid
    pop hl
    ex af, af'
    ldir
    add a, a
    jr c, cbz_offset
    call cbz_elias
cbz_copy:
    ex af, af'
    call cbz_room
    push hl
    sbc hl, de                     ; cbz_room returned with carry clear
    sbc hl, bc                     ; never overwrite unread input
    jp c, cbz_invalid
    pop hl
    ex (sp), hl
    push hl
    add hl, de
    jp nc, cbz_invalid
    ld a, h
    cp (ix+1)                      ; back-reference must reach decoded data
    jp c, cbz_invalid
    ex af, af'
    ldir
    pop hl
    ex (sp), hl
    add a, a
    jr nc, cbz_literals
cbz_offset:
    pop bc
    call cbz_elias
    ex af, af'
IFDEF cbz_source
    exx
    djnz cbz_no_frame
    call loading_step
cbz_no_frame:
    exx
ENDIF
    ld a, b
    or a
    jr nz, cbz_end_marker
    sub c
    ld b, a
    ld a, h
    cp (ix+0)
    jp nc, cbz_invalid
    ex af, af'
    ld c, (hl)
    inc hl
    scf
    rr b
    rr c
    push bc
    ld bc, 1
    call nc, cbz_backtrack
    inc bc
    jr cbz_copy

cbz_elias:
    ld bc, 1
cbz_bit:
    add a, a
    jr nz, cbz_test
    ld a, h
    cp (ix+0)
    jp nc, cbz_invalid
    ld a, (hl)
    inc hl
    rla                            ; CP supplied the new sentinel bit
cbz_test:
    ret c
cbz_backtrack:
    add a, a
    rl c
    rl b
    jp c, cbz_invalid
    jr cbz_bit

cbz_room:
    ld a, b
    or c
    jr z, cbz_invalid              ; LDIR with BC=0 would copy 64 KiB
    ld a, e
    add a, c
    ld a, d
    adc a, b
    jr c, cbz_invalid
    cp (ix+3)                      ; only the final page needs a low-byte check
    jr nz, cbz_page
    ld a, e
    add a, c
    cp (ix+2)
    ret z
cbz_page:
    ccf
    ret nc
    jr cbz_invalid

cbz_end_marker:
    dec b
    ld a, b
    or c                           ; only offset code 256 ends the stream
    jr nz, cbz_invalid
    ld b, (ix+0)
    sbc hl, bc
    jr nz, cbz_invalid
    ex de, hl
    ld c, (ix+2)
    ld b, (ix+3)
    sbc hl, bc
    jr nz, cbz_invalid
    ; Check both running sums over the full image, including BSS.
    pop hl
    ld a, c
    neg                            ; carry for a partial first block
    ld a, b
    adc a, 0
    sub h                          ; output starts on a page boundary
    ld b, c
    ld c, a
    ld de, 0
cbz_sum:
    ld a, (hl)
    add a, e
    ld e, a
    adc a, d                       ; count wraps when ZX0 repeats a damaged byte
    ld d, a
    inc hl
    djnz cbz_sum
    dec c
    jr z, cbz_check
IFDEF cbz_source
    ld a, c
    and 15                         ; keep turning every 4 KiB of checksum
    jr nz, cbz_sum
    exx
    call loading_step
    exx
ENDIF
    jr cbz_sum
cbz_check:
    pop hl
    or a
    sbc hl, de
    ret
cbz_invalid:
    ld sp, (cbz_sp)
    or 1
    ret
