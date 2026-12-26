; INTRO occupies future stack space only while BASIC's stack is below BOOT.
; It loads first: BASIC calls loading_start on a black screen before BOOT
; exists, so it must return with IY and HL' intact and call nothing outside.
; The hidden top third holds eight shifts of each sprite, the middle one a
; 32x24 frame. The pawns and caption stay in the bottom third, which BOOT
; never stages SD data into.
SECTION intro
ORG cbz_input_end

loading_height EQU 23
loading_rows EQU 3 * loading_height      ; white, black and the shared outline
loading_pace EQU 160                     ; new ZX0 offsets between two steps
loading_second EQU 0x80 + 24             ; rear pawn after BASIC's first frame
loading_plane EQU 3 * loading_height     ; bytes per shifted sprite

loading_start:
    xor a
    ld hl, loading_text
    ld de, 0x50ae                       ; x112, y168
    ld bc, 0x0820
loading_letter_row:
    REPT 4
    ldi
    ENDR
    ld e, 0xae
    inc d
    djnz loading_letter_row

    ; Expand the three planes to three bytes per row. The blank byte
    ; catches the carry for all seven shifts, even across row boundaries.
    ld hl, loading_pieces
    ld de, 0x4000
    ld bc, loading_rows * 256 + loading_rows * 2
loading_expand:
    ldi
    ldi
    ld (de), a
    inc e
    djnz loading_expand
    ld hl, 0x4000
    ld d, 0x41
    ld c, 7
loading_shift:
    xor a
    ld l, a
    ld e, a
    ld b, loading_rows * 3
loading_shift_byte:
    ld a, (hl)
    rra
    ld (de), a
    inc l
    inc e
    djnz loading_shift_byte
    inc h
    inc d
    dec c
    jr nz, loading_shift

    ld l, 0x80 + 26                     ; rear pawn starts on the right, in black
    call loading_frame
    ld hl, 0x5a2e                       ; x112, y136
loading_attr_row:
    ld b, 4
loading_ink:
    ld (hl), 0x47
    inc l
    djnz loading_ink
    ld a, l
    add a, 28
    ld l, a
    cp 0x8e                             ; leave one blank row before the caption
    jr c, loading_attr_row
    ret nz
    ld l, 0xae
    jr loading_attr_row

; L = rear pawn. Returns the next L and B = offsets until the next step.
loading_frame:
    push hl
    ld a, l
    ld hl, 0x5800                       ; zero attributes above the animation
    ld de, 0x4800
    ld bc, 24 * 4 + 1                   ; visible bytes start at 0x4801
    ldir
    call loading_at
    ; The rear pawn goes straight onto black. Its outer padding is zero.
    ld bc, loading_height * 256 + loading_plane
loading_back:
    REPT 3
    ldi
    ENDR
    inc e
    djnz loading_back

    pop hl
    push hl
    ld a, 0x80 + 32                     ; mirror x and swap colours
    sub l
    ld b, a
    call loading_at
    ; Folding 8*x around 128 gives 128+8*abs(x-16).
    ld a, b
    add a, a
    add a, a
    add a, a
    jp m, loading_apart
    neg
loading_apart:
    cp 128 + 7 * 8                      ; no mask when the pawns are apart
    jr nc, loading_front
    push de
    push hl
    ld l, 2 * loading_plane             ; shadows must also hide the rear piece
    dec c
    call loading_stamp
    inc c
    pop hl
    pop de
loading_front:
    call loading_stamp
    ld hl, 0x4801
    ld de, 0x502e
    ld b, 24
loading_blit:
    push bc
    push de
    ld bc, 4
    ldir
    pop de
    inc d
    bit 3, d
    jr z, loading_same_row
    ld d, 0x50
    ld a, e
    add a, 32
    ld e, a
loading_same_row:
    pop bc
    djnz loading_blit
    ld b, loading_pace
    pop hl
    dec l
    dec l
    ld a, l
    and 31
    cp 6
    ret nz
    ld a, l
    xor 0x80 + (26 ^ 6)                 ; switch depth after 10 two-pixel steps
    ld l, a
    ret

; A = x with bit 7 set for black. Both pieces share the same baseline.
loading_at:
    ld e, a
    and 7
    or 0x40
    ld h, a
    ld a, e
    rlca
    sbc a, a
    and loading_plane
    ld l, a
    ld a, e
    rrca
    rrca
    rrca
    and 3
    ld e, a
    ret

; C=0 paints the sprite, C=255 erases its silhouette.
loading_stamp:
    ld b, loading_height
loading_row:
    REPT 3
    ld a, (de)
    xor c
    or (hl)
    xor c
    ld (de), a
    inc l
    inc e
    ENDR
    inc e
    djnz loading_row
    ret

loading_pieces:
    INCBIN "assets/spectrum/loading.bin"
ASSERT $ - loading_pieces = loading_rows * 2

loading_text:                           ; loading
    DEFB 0x40,0x00,0x50,0x00, 0x40,0x00,0x40,0x00
    DEFB 0x46,0x71,0xd7,0x1c, 0x49,0x0a,0x54,0xa4
    DEFB 0x49,0x3a,0x54,0xa4, 0x49,0x4a,0x54,0x9c
    DEFB 0x26,0x39,0xd4,0x84, 0x00,0x00,0x00,0x38
loading_end:
ASSERT cbz_input_end + (loading_end - loading_start) <= classic_boot_im2_jump - 1
