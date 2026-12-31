; Fast table-driven Page-82 SHA-256 kernel for ZX Spectrum Next cold verifier.
; Exploits MMU1 Page 82 (0x2000..0x3FFF) for:
;   - 15 aligned 256-byte bit-shift / combined sigma lookup tables (0x20..0x2B, 0x3A..0x3C)
;   - Unified ascending 4-lane state V (0x2E..0x31), W (0x32..0x35), K (0x36..0x39)
;   - Fast HL-indexed 47 T 32-bit loads, EXX accumulators, and single-pass LUT build.
; Preserves IX, IY, SP, and restores MMU1 = next_extension_page across every call.

IFDEF NETCHESSZX_NEXT_BANKING
INCLUDE "asm/next/extension_bank_layout.asm"

SHA_WORK_PAGE EQU 82
ELSE
; Classic uses DivMMC bank 14 (CONMEM | 14, owned by computer_prepare_window);
; tables use 0x2000..0x3CFF, keeping 0x3DE0..0x3DFF untouched.
SHA_DIVMMC_BANK EQU 0x8e
ENDIF

; Permanent 256-byte LUT pages inside Page 82 (built once in _sha256_z80_init):
T_SHR1        EQU 0x20              ; x >> 1
T_SHR2        EQU 0x21              ; x >> 2
T_SHL1        EQU 0x22              ; (x << 1) & 0xFF
T_SHL2        EQU 0x23              ; (x << 2) & 0xFF
T_SHL5        EQU 0x24              ; (x << 5) & 0xFF
T_SHL6        EQU 0x25              ; (x << 6) & 0xFF
T_S1LO        EQU 0x26              ; (x >> 1) ^ (x >> 3)
T_S1HI        EQU 0x27              ; ((x << 7) ^ (x << 5)) & 0xFF
T_S1X         EQU 0x28              ; T_S1LO ^ T_SHL6
T_S0LO        EQU 0x29              ; (x >> 7) ^ (x >> 3)
T_S0HI        EQU 0x2A              ; ((x << 1) ^ (x << 5)) & 0xFF
T_S1E0        EQU 0x2B              ; (x >> 6) ^ ((x << 7) & 0xFF)
T_S1E1        EQU 0x3A              ; ((x << 2) & 0xFF) ^ (x >> 3)
T_S0A1        EQU 0x3B              ; ((x << 6) & 0xFF) ^ (x >> 5)
T_S0A2        EQU 0x3C              ; ((x << 3) & 0xFF) ^ (x >> 6)

; Page 82 temporary equs unneeded (LUT generator builds all 15 pages in one register pass).

; Page 82 byte-striped arrays:
SHA_V0        EQU 0x2E              ; [h,g,f,e,d,c,b,a] LSB (bytes 0..71)
SHA_V1        EQU 0x2F
SHA_V2        EQU 0x30
SHA_V3        EQU 0x31              ; [h,g,f,e,d,c,b,a] MSB
SHA_W0        EQU 0x32              ; W[0..63] LSB (bytes 0..63)
SHA_W1        EQU 0x33
SHA_W2        EQU 0x34
SHA_W3        EQU 0x35              ; W[0..63] MSB
SHA_K0        EQU 0x36              ; K[0..63] LSB (bytes 0..63)
SHA_K1        EQU 0x37
SHA_K2        EQU 0x38
SHA_K3        EQU 0x39              ; K[0..63] MSB

SECTION code_user

PUBLIC _sha256_z80_init
PUBLIC _sha256_z80_update
PUBLIC _sha256_z80_final

; void sha256_z80_init(uint8_t *state) __z88dk_fastcall
; HL = state (104 bytes). Preserves IX and IY.
_sha256_z80_init:
IFDEF NETCHESSZX_NEXT_BANKING
    DEFB 0xed, 0x91, 0x51, SHA_WORK_PAGE
ELSE
    ld a, SHA_DIVMMC_BANK
    out (0xe3), a
ENDIF
    ex de, hl
    ld hl, sha_h0_le
    ld bc, 32
    ldir
    ld hl, 96 - 32
    add hl, de
    xor a
    ld (hl), a
    inc hl
    ld (hl), a
    inc hl
    ld (hl), a
    inc hl
    ld (hl), a
    inc hl
    ld (hl), a

    ; Transpose 64 K[r] constants into byte-striped SHA_K0..K3 (0x3600..0x393F).
    ld hl, sha256_k_le
    ld c, 0
snf_init_k:
    ld b, SHA_K0
    ld a, (hl)
    inc hl
    ld (bc), a
    inc b
    ld a, (hl)
    inc hl
    ld (bc), a
    inc b
    ld a, (hl)
    inc hl
    ld (bc), a
    inc b
    ld a, (hl)
    inc hl
    ld (bc), a
    inc c
    bit 6, c
    jr z, snf_init_k

    ; Single-pass 256-byte generator building all 15 LUT pages in registers.
    ld l, 0
snf_gen_prim:
    ld a, l
    srl a
    ld h, T_SHR1
    ld (hl), a
    ld b, a                             ; B = x >> 1
    srl a
    ld h, T_SHR2
    ld (hl), a
    srl a
    ld c, a                             ; C = x >> 3
    srl a
    srl a
    ld d, a                             ; D = x >> 5
    srl a
    ld e, a                             ; E = x >> 6
    srl a                               ; A = x >> 7
    xor c
    ld h, T_S0LO
    ld (hl), a                          ; (x >> 7) ^ (x >> 3)
    ld a, b
    xor c
    ld h, T_S1LO
    ld (hl), a                          ; (x >> 1) ^ (x >> 3)
    ld b, a                             ; B = T_S1LO

    ld a, l
    add a, a
    ld h, T_SHL1
    ld (hl), a
    add a, a
    ld h, T_SHL2
    ld (hl), a
    xor c
    ld h, T_S1E1
    ld (hl), a                          ; ((x << 2) & 0xFF) ^ (x >> 3)
    xor c
    add a, a
    xor e
    ld h, T_S0A2
    ld (hl), a                          ; ((x << 3) & 0xFF) ^ (x >> 6)
    xor e
    add a, a
    add a, a
    ld h, T_SHL5
    ld (hl), a
    ld c, a                             ; C = (x << 5) & 0xFF
    ld h, T_SHL1
    ld a, (hl)
    xor c
    ld h, T_S0HI
    ld (hl), a                          ; ((x << 1) ^ (x << 5)) & 0xFF
    ld a, c
    add a, a
    ld h, T_SHL6
    ld (hl), a
    xor d
    ld h, T_S0A1
    ld (hl), a                          ; ((x << 6) & 0xFF) ^ (x >> 5)
    xor d
    xor b
    ld h, T_S1X
    ld (hl), a                          ; T_S1LO ^ T_SHL6
    ld a, c
    add a, a
    add a, a
    ld d, a                             ; D = (x << 7) & 0xFF
    xor c
    ld h, T_S1HI
    ld (hl), a                          ; ((x << 7) ^ (x << 5)) & 0xFF
    ld a, d
    xor e
    ld h, T_S1E0
    ld (hl), a                          ; ((x << 7) & 0xFF) ^ (x >> 6)

    inc l
    jp nz, snf_gen_prim

IFDEF NETCHESSZX_NEXT_BANKING
    DEFB 0xed, 0x91, 0x51, next_extension_page
ELSE
    xor a
    out (0xe3), a
ENDIF
    ret

; void sha256_z80_update(uint8_t *state, const void *data, uint16_t len) __z88dk_callee
; Stack on entry: [ret][state][data][len]. Preserves IX and IY.
_sha256_z80_update:
    pop hl                              ; ret
    pop de                              ; state
    pop bc                              ; data
    ex (sp), hl                         ; HL = len, (sp) = ret
    ld a, h
    or l
    ret z
IFDEF NETCHESSZX_NEXT_BANKING
    DEFB 0xed, 0x91, 0x51, SHA_WORK_PAGE
ELSE
    ld a, SHA_DIVMMC_BANK
    out (0xe3), a
ENDIF
    push ix
    ex de, hl                           ; HL = state, DE = len
    push de
    push bc
    push hl
    pop ix                              ; IX = state
    pop de                              ; DE = data
    pop bc                              ; BC = len

    ld a, (ix + 96)
    add a, c
    ld (ix + 96), a
    ld a, (ix + 97)
    adc a, b
    ld (ix + 97), a
    jr nc, snf_upd_loop
    inc (ix + 98)
    jr nz, snf_upd_loop
    inc (ix + 99)

snf_upd_loop:
    ld a, b
    or c
    jr z, snf_upd_done
    ld a, (ix + 100)
    or a
    jr nz, snf_upd_buf
    ld a, b
    or a
    jr nz, snf_upd_direct
    ld a, c
    cp 64
    jr c, snf_upd_buf
snf_upd_direct:
    push de
    push bc
    ex de, hl
    call snf_transform
    pop bc
    pop hl
    ld de, 64
    add hl, de
    ex de, hl
    ld a, c
    sub 64
    ld c, a
    jr nc, snf_upd_loop
    dec b
    jr snf_upd_loop

snf_upd_buf:
    ld a, 64
    sub (ix + 100)
    ld h, 0
    ld l, a
    or a
    sbc hl, bc
    jr c, snf_upd_copy
    ld a, c
snf_upd_copy:
    push bc
    push af
    ld a, (ix + 100)
    add a, 32
    ld c, a
    ld b, 0
    push ix
    pop hl
    add hl, bc
    ex de, hl
    pop af
    ld c, a
    ld b, 0
    push bc
    ldir
    ex de, hl
    pop bc
    ld a, (ix + 100)
    add a, c
    ld (ix + 100), a
    pop hl
    or a
    sbc hl, bc
    ld b, h
    ld c, l
    ld a, (ix + 100)
    cp 64
    jr nz, snf_upd_loop
    ld (ix + 100), 0
    push de
    push bc
    push ix
    pop hl
    ld bc, 32
    add hl, bc
    call snf_transform
    pop bc
    pop de
    jr snf_upd_loop

snf_upd_done:
    pop ix
IFDEF NETCHESSZX_NEXT_BANKING
    DEFB 0xed, 0x91, 0x51, next_extension_page
ELSE
    xor a
    out (0xe3), a
ENDIF
    ret

; void sha256_z80_final(uint8_t *state, uint8_t *out32) __z88dk_callee
; Stack on entry: [ret][state][out32]. Preserves IX and IY.
_sha256_z80_final:
IFDEF NETCHESSZX_NEXT_BANKING
    DEFB 0xed, 0x91, 0x51, SHA_WORK_PAGE
ELSE
    ld a, SHA_DIVMMC_BANK
    out (0xe3), a
ENDIF
    pop hl                              ; ret
    pop de                              ; state
    ex (sp), hl                         ; HL = out32, (sp) = ret
    push ix
    push hl
    ex de, hl
    push hl
    pop ix

    ld l, (ix + 96)
    ld h, (ix + 97)
    ld e, (ix + 98)
    ld d, (ix + 99)
    push de
    push hl

    ld a, (ix + 100)
    add a, 32
    ld c, a
    ld b, 0
    push ix
    pop hl
    add hl, bc
    ld (hl), 0x80
    inc hl
    ld a, (ix + 100)
    inc a
    ld c, a
    cp 57
    jr c, snf_fin_pad_tail
    ld a, 64
    sub c
    jr z, snf_fin_xform1
    ld b, a
    xor a
snf_fin_z1:
    ld (hl), a
    inc hl
    djnz snf_fin_z1
snf_fin_xform1:
    push ix
    pop hl
    ld bc, 32
    add hl, bc
    call snf_transform
    push ix
    pop hl
    ld bc, 32
    add hl, bc
    ld c, 0

snf_fin_pad_tail:
    ld a, 56
    sub c
    jr z, snf_fin_len
    ld b, a
    xor a
snf_fin_z2:
    ld (hl), a
    inc hl
    djnz snf_fin_z2

snf_fin_len:
    pop hl
    pop de
    xor a
    ld (ix + 88), a
    ld (ix + 89), a
    ld (ix + 90), a
    sla l
    rl h
    rl e
    rl d
    rla
    sla l
    rl h
    rl e
    rl d
    rla
    sla l
    rl h
    rl e
    rl d
    rla
    ld (ix + 91), a
    ld (ix + 92), d
    ld (ix + 93), e
    ld (ix + 94), h
    ld (ix + 95), l

    push ix
    pop hl
    ld bc, 32
    add hl, bc
    call snf_transform

    pop de                              ; DE = out32
    push ix
    pop hl
    ld b, 8
snf_fin_out:
    push bc
    ld c, (hl)
    inc hl
    ld b, (hl)
    inc hl
    ld a, (hl)
    inc hl
    push hl
    ld h, (hl)
    ld l, a
    ld a, h
    ld (de), a
    inc de
    ld a, l
    ld (de), a
    inc de
    ld a, b
    ld (de), a
    inc de
    ld a, c
    ld (de), a
    inc de
    pop hl
    inc hl
    pop bc
    djnz snf_fin_out

    pop ix
IFDEF NETCHESSZX_NEXT_BANKING
    DEFB 0xed, 0x91, 0x51, next_extension_page
ELSE
    xor a
    out (0xe3), a
ENDIF
    ret

; ---- Table-driven fast SHA-256 block transform ----
; Input: HL = 64-byte big-endian block, IX = state.
; Preserves IX, IY.
snf_transform:
    push ix

    ; 1. Load 16 big-endian words into byte-striped SHA_W0..W3[0..15].
    ex de, hl
    ld c, 0
snf_load_w:
    ld b, SHA_W3
    ld a, (de)
    ld (bc), a
    inc de
    dec b
    ld a, (de)
    ld (bc), a
    inc de
    dec b
    ld a, (de)
    ld (bc), a
    inc de
    dec b
    ld a, (de)
    ld (bc), a
    inc de
    inc c
    bit 4, c
    jr z, snf_load_w

    ; 2. Expand W[16..63] keeping C' = r (zero SHA_RND / SHA_T1 RAM writes).
    exx
    ld c, 16
    exx
    ld a, 16
snf_expand_w:
    sub 2
    ld l, a
    ld h, SHA_W0
    ld b, (hl)                          ; w0
    inc h
    ld c, (hl)                          ; w1
    inc h
    ld d, (hl)                          ; w2
    inc h
    ld e, (hl)                          ; w3

    ; s1(x) via LUT -> DE'HL'
    ld h, T_S1X
    ld l, d
    ld a, (hl)
    ld h, T_S1HI
    ld l, e
    xor (hl)
    ld h, T_SHR2
    ld l, c
    xor (hl)
    exx
    ld l, a
    exx
    ld h, T_S1X
    ld l, e
    ld a, (hl)
    ld h, T_S1HI
    ld l, b
    xor (hl)
    ld h, T_SHR2
    ld l, d
    xor (hl)
    exx
    ld h, a
    exx
    ld h, T_S1LO
    ld l, b
    ld a, (hl)
    ld h, T_S1HI
    ld l, c
    xor (hl)
    ld h, T_SHR2
    ld l, e
    xor (hl)
    exx
    ld e, a
    exx
    ld h, T_S1LO
    ld l, c
    ld a, (hl)
    ld h, T_S1HI
    ld l, d
    xor (hl)
    exx
    ld d, a                             ; active Bank 1 DEHL = s1, C = r

    ; DEHL += W[r - 7] + W[r - 16]
    ld a, c
    sub 7
    ld c, a
    ld b, SHA_W0
    ld a, (bc)
    add a, l
    ld l, a
    inc b
    ld a, (bc)
    adc a, h
    ld h, a
    inc b
    ld a, (bc)
    adc a, e
    ld e, a
    inc b
    ld a, (bc)
    adc a, d
    ld d, a

    ld a, c
    sub 9                               ; r - 16
    ld c, a
    ld b, SHA_W0
    ld a, (bc)
    add a, l
    ld l, a
    inc b
    ld a, (bc)
    adc a, h
    ld h, a
    inc b
    ld a, (bc)
    adc a, e
    ld e, a
    inc b
    ld a, (bc)
    adc a, d
    ld d, a

    ; Load W[r - 15] -> Bank 0 B,C,D,E (C' becomes r - 15)
    inc c
    ld a, c
    exx
    ld l, a
    ld h, SHA_W0
    ld b, (hl)
    inc h
    ld c, (hl)
    inc h
    ld d, (hl)
    inc h
    ld e, (hl)

    ; DE'HL' += s0(W[r - 15]) via LUT
    ld h, T_S0LO
    ld l, b
    ld a, (hl)
    ld h, T_S0HI
    ld l, c
    xor (hl)
    ld h, T_SHR2
    ld l, d
    xor (hl)
    ld h, T_SHL6
    ld l, e
    xor (hl)
    exx
    add a, l
    ld l, a
    ex af, af'
    exx
    ld h, T_S0LO
    ld l, c
    ld a, (hl)
    ld h, T_S0HI
    ld l, d
    xor (hl)
    ld h, T_SHR2
    ld l, e
    xor (hl)
    ld h, T_SHL6
    ld l, b
    xor (hl)
    exx
    ld b, a
    ex af, af'
    ld a, h
    adc a, b
    ld h, a
    ex af, af'
    exx
    ld h, T_S0LO
    ld l, d
    ld a, (hl)
    ld h, T_S0HI
    ld l, e
    xor (hl)
    ld h, T_SHR2
    ld l, b
    xor (hl)
    ld h, T_SHL6
    ld l, c
    xor (hl)
    exx
    ld b, a
    ex af, af'
    ld a, e
    adc a, b
    ld e, a
    ex af, af'
    exx
    ld h, T_S0LO
    ld l, e
    ld a, (hl)
    ld h, T_SHL1
    ld l, b
    xor (hl)
    ld h, T_SHR2
    ld l, c
    xor (hl)
    ld h, T_SHL6
    ld l, d
    xor (hl)
    exx
    ld b, a
    ex af, af'
    ld a, d
    adc a, b
    ld d, a                             ; Bank 1 active, C = r - 15

    ld a, c
    add a, 15
    ld c, a
    ld b, SHA_W0
    ld a, l
    ld (bc), a
    inc b
    ld a, h
    ld (bc), a
    inc b
    ld a, e
    ld (bc), a
    inc b
    ld a, d
    ld (bc), a

    inc c
    ld a, c
    exx                                 ; Back to Bank 0 for next r (C' = r)
    cp 64
    jp nz, snf_expand_w

    ; 3. Seed ascending SHA_V0..V3[0..7] = [H[7]..H[0]] = [h,g,f,e,d,c,b,a].
    pop hl
    push hl
    ld c, 7                             ; a at index 7, down to h at index 0
snf_seed_v:
    ld b, SHA_V0
    ld a, (hl)
    inc hl
    ld (bc), a
    inc b
    ld a, (hl)
    inc hl
    ld (bc), a
    inc b
    ld a, (hl)
    inc hl
    ld (bc), a
    inc b
    ld a, (hl)
    inc hl
    ld (bc), a
    dec c
    jp p, snf_seed_v

    exx
    ld c, 0                             ; C' = r = 0
    exx
    xor a                               ; A = r = 0

    ; 4. Compression rounds r = 0..63 (unified ascending index C' = r:
    ;    h=r, g=r+1, f=r+2, e=r+3, d=r+4, c=r+5, b=r+6, a=r+7, a_new=r+8).
snf_round_loop:
    ; Load e (r + 3) -> B=e0, C=e1, D=e2, E=e3
    add a, 3
    ld l, a
    ld h, SHA_V0
    ld b, (hl)
    inc h
    ld c, (hl)
    inc h
    ld d, (hl)
    inc h
    ld e, (hl)

    ; S1(e) via LUT -> DE'HL'
    ld h, T_S1E0
    ld l, b
    ld a, (hl)
    ld h, T_S1E1
    ld l, c
    xor (hl)
    ld h, T_SHL5
    ld l, d
    xor (hl)
    ld h, T_SHR1
    ld l, e
    xor (hl)
    exx
    ld l, a
    exx
    ld h, T_S1E0
    ld l, c
    ld a, (hl)
    ld h, T_S1E1
    ld l, d
    xor (hl)
    ld h, T_SHL5
    ld l, e
    xor (hl)
    ld h, T_SHR1
    ld l, b
    xor (hl)
    exx
    ld h, a
    exx
    ld h, T_S1E0
    ld l, d
    ld a, (hl)
    ld h, T_S1E1
    ld l, e
    xor (hl)
    ld h, T_SHL5
    ld l, b
    xor (hl)
    ld h, T_SHR1
    ld l, c
    xor (hl)
    exx
    ld e, a
    exx
    ld h, T_S1E0
    ld l, e
    ld a, (hl)
    ld h, T_S1E1
    ld l, b
    xor (hl)
    ld h, T_SHL5
    ld l, c
    xor (hl)
    ld h, T_SHR1
    ld l, d
    xor (hl)
    exx
    ld d, a                             ; active DEHL = S1(e)

    ; Add h (V[r]), W[r], K[r] using existing C = r
    ld b, SHA_V0
    ld a, (bc)
    add a, l
    ld l, a
    inc b
    ld a, (bc)
    adc a, h
    ld h, a
    inc b
    ld a, (bc)
    adc a, e
    ld e, a
    inc b
    ld a, (bc)
    adc a, d
    ld d, a

    inc b                               ; SHA_W0 (same C = r!)
    ld a, (bc)
    add a, l
    ld l, a
    inc b
    ld a, (bc)
    adc a, h
    ld h, a
    inc b
    ld a, (bc)
    adc a, e
    ld e, a
    inc b
    ld a, (bc)
    adc a, d
    ld d, a

    inc b                               ; SHA_K0 (same C = r!)
    ld a, (bc)
    add a, l
    ld l, a
    inc b
    ld a, (bc)
    adc a, h
    ld h, a
    inc b
    ld a, (bc)
    adc a, e
    ld e, a
    inc b
    ld a, (bc)
    adc a, d
    ld d, a

    ; Add Ch(e,f,g) reusing e0..e3 in B,C,D,E and zig-zagging f<->g
    ld a, c
    add a, 2                            ; r + 2 (f)
    exx
    ld l, a
    ld h, SHA_V0
    ; Byte 0: f0 -> g0, uses B = e0 (frees B)
    ld a, (hl)
    dec l
    xor (hl)
    and b
    xor (hl)
    exx
    add a, l
    ld l, a
    ex af, af'
    exx
    ; Byte 1: g1 -> f1, uses C = e1 (temp B = g1)
    inc h
    ld b, (hl)
    inc l
    ld a, (hl)
    xor b
    and c
    xor b
    exx
    ld b, a
    ex af, af'
    ld a, h
    adc a, b
    ld h, a
    ex af, af'
    exx
    ; Byte 2: f2 -> g2, uses D = e2
    inc h
    ld a, (hl)
    dec l
    xor (hl)
    and d
    xor (hl)
    exx
    ld b, a
    ex af, af'
    ld a, e
    adc a, b
    ld e, a
    ex af, af'
    exx
    ; Byte 3: g3 -> f3, uses E = e3 (temp B = g3)
    inc h
    ld b, (hl)
    inc l
    ld a, (hl)
    xor b
    and e
    xor b
    exx
    ld b, a
    ex af, af'
    ld a, d
    adc a, b
    ld d, a                             ; active DEHL = T1, C = r

    ; V[r + 4] += T1 (preserves DEHL = T1), then park T1 directly in V[r + 8]
    ld a, c
    add a, 4
    ld c, a                             ; C = r + 4
    ld b, SHA_V0
    ld a, (bc)
    add a, l
    ld (bc), a
    inc b
    ld a, (bc)
    adc a, h
    ld (bc), a
    inc b
    ld a, (bc)
    adc a, e
    ld (bc), a
    inc b
    ld a, (bc)
    adc a, d
    ld (bc), a

    ld a, c
    add a, 4
    ld c, a                             ; C = r + 8 (B is already SHA_V3)
    ld a, d
    ld (bc), a
    dec b
    ld a, e
    ld (bc), a
    dec b
    ld a, h
    ld (bc), a
    dec b
    ld a, l
    ld (bc), a

    ; Load a (r + 7) -> B=a0, C=a1, D=a2, E=a3
    ld a, c
    dec a
    exx
    ld l, a
    ld h, SHA_V0
    ld b, (hl)
    inc h
    ld c, (hl)
    inc h
    ld d, (hl)
    inc h
    ld e, (hl)

    ; S0(a) via LUT -> DE'HL'
    ld h, T_SHR2
    ld l, b
    ld a, (hl)
    ld h, T_S0A1
    ld l, c
    xor (hl)
    ld h, T_S0A2
    ld l, d
    xor (hl)
    ld h, T_SHL2
    ld l, e
    xor (hl)
    exx
    ld l, a
    exx
    ld h, T_SHR2
    ld l, c
    ld a, (hl)
    ld h, T_S0A1
    ld l, d
    xor (hl)
    ld h, T_S0A2
    ld l, e
    xor (hl)
    ld h, T_SHL2
    ld l, b
    xor (hl)
    exx
    ld h, a
    exx
    ld h, T_SHR2
    ld l, d
    ld a, (hl)
    ld h, T_S0A1
    ld l, e
    xor (hl)
    ld h, T_S0A2
    ld l, b
    xor (hl)
    ld h, T_SHL2
    ld l, c
    xor (hl)
    exx
    ld e, a
    exx
    ld h, T_SHR2
    ld l, e
    ld a, (hl)
    ld h, T_S0A1
    ld l, b
    xor (hl)
    ld h, T_S0A2
    ld l, c
    xor (hl)
    ld h, T_SHL2
    ld l, d
    xor (hl)
    exx
    ld d, a                             ; active DEHL = S0(a)

    ; Add Maj(c,b,a) reusing a0..a3 in B,C,D,E via ((b^c)&(a^c))^c (keeps C' = r + 8)
    ld a, c
    sub 3                               ; r + 5 (c)
    exx
    ld l, a
    ld h, SHA_V0
    ; Byte 0: &c0 -> &b0 -> &c0, uses B = a0 (frees B, preserves C=a1, D=a2, E=a3)
    ld a, (hl)
    xor b
    ld b, a
    ld a, (hl)
    inc l
    xor (hl)
    and b
    dec l
    xor (hl)
    exx
    add a, l
    ld l, a
    ex af, af'
    exx
    ; Byte 1: &c1 -> &b1, uses C = a1 (frees C, preserves D=a2, E=a3)
    inc h
    ld a, c
    xor (hl)
    ld c, a
    ld b, (hl)
    inc l
    ld a, (hl)
    xor b
    and c
    xor b
    exx
    ld b, a
    ex af, af'
    ld a, h
    adc a, b
    ld h, a
    ex af, af'
    exx
    ; Byte 2: &b2 -> &c2, uses D = a2
    inc h
    ld c, (hl)
    dec l
    ld a, (hl)
    xor c
    ld b, a
    ld a, d
    xor c
    and b
    xor c
    exx
    ld b, a
    ex af, af'
    ld a, e
    adc a, b
    ld e, a
    ex af, af'
    exx
    ; Byte 3: &c3 -> &b3, uses E = a3
    inc h
    ld c, (hl)
    inc l
    ld a, (hl)
    xor c
    ld b, a
    ld a, e
    xor c
    and b
    xor c
    exx
    ld b, a
    ex af, af'
    ld a, d
    adc a, b
    ld d, a                             ; active DEHL = T2, C is already r + 8

    ; V[r + 8] = T1 + T2 in place
    ld b, SHA_V0
    ld a, (bc)
    add a, l
    ld (bc), a
    inc b
    ld a, (bc)
    adc a, h
    ld (bc), a
    inc b
    ld a, (bc)
    adc a, e
    ld (bc), a
    inc b
    ld a, (bc)
    adc a, d
    ld (bc), a

    ld a, c
    sub 7
    ld c, a                             ; C' = r + 1
    exx                                 ; Bank 0 active, A = r + 1
    cp 64
    jp nz, snf_round_loop

    ; 5. Add final SHA_V0..V3[71..64] into state->H[0..7].
    pop hl
    push hl
    ld c, 71
snf_add_hv:
    ld b, SHA_V0
    ld a, (bc)
    add a, (hl)
    ld (hl), a
    inc hl
    inc b
    ld a, (bc)
    adc a, (hl)
    ld (hl), a
    inc hl
    inc b
    ld a, (bc)
    adc a, (hl)
    ld (hl), a
    inc hl
    inc b
    ld a, (bc)
    adc a, (hl)
    ld (hl), a
    inc hl
    dec c
    ld a, c
    cp 63
    jr nz, snf_add_hv
    pop ix
    ret

sha_h0_le:
    DEFW 0xe667, 0x6a09
    DEFW 0xae85, 0xbb67
    DEFW 0xf372, 0x3c6e
    DEFW 0xf53a, 0xa54f
    DEFW 0x527f, 0x510e
    DEFW 0x688c, 0x9b05
    DEFW 0xd9ab, 0x1f83
    DEFW 0xcd19, 0x5be0

sha256_k_le:
    DEFW 0x2f98, 0x428a, 0x4491, 0x7137, 0xfbcf, 0xb5c0, 0xdba5, 0xe9b5
    DEFW 0xc25b, 0x3956, 0x11f1, 0x59f1, 0x82a4, 0x923f, 0x5ed5, 0xab1c
    DEFW 0xaa98, 0xd807, 0x5b01, 0x1283, 0x85be, 0x2431, 0x7dc3, 0x550c
    DEFW 0x5d74, 0x72be, 0xb1fe, 0x80de, 0x06a7, 0x9bdc, 0xf174, 0xc19b
    DEFW 0x69c1, 0xe49b, 0x4786, 0xefbe, 0x9dc6, 0x0fc1, 0xa1cc, 0x240c
    DEFW 0x2c6f, 0x2de9, 0x84aa, 0x4a74, 0xa9dc, 0x5cb0, 0x88da, 0x76f9
    DEFW 0x5152, 0x983e, 0xc66d, 0xa831, 0x27c8, 0xb003, 0x7fc7, 0xbf59
    DEFW 0x0bf3, 0xc6e0, 0x9147, 0xd5a7, 0x6351, 0x06ca, 0x2967, 0x1429
    DEFW 0x0a85, 0x27b7, 0x2138, 0x2e1b, 0x6dfc, 0x4d2c, 0x0d13, 0x5338
    DEFW 0x7354, 0x650a, 0x0abb, 0x766a, 0xc92e, 0x81c2, 0x2c85, 0x9272
    DEFW 0xe8a1, 0xa2bf, 0x664b, 0xa81a, 0x8b70, 0xc24b, 0x51a3, 0xc76c
    DEFW 0xe819, 0xd192, 0x0624, 0xd699, 0x3585, 0xf40e, 0xa070, 0x106a
    DEFW 0xc116, 0x19a4, 0x6c08, 0x1e37, 0x774c, 0x2748, 0xbcb5, 0x34b0
    DEFW 0x0cb3, 0x391c, 0xaa4a, 0x4ed8, 0xca4f, 0x5b9c, 0x6ff3, 0x682e
    DEFW 0x82ee, 0x748f, 0x636f, 0x78a5, 0x7814, 0x84c8, 0x0208, 0x8cc7
    DEFW 0xfffa, 0x90be, 0x6ceb, 0xa450, 0xa3f7, 0xbef9, 0x78f2, 0xc671
