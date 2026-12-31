; Fast compact pure-Z80 SHA-256 streaming kernel for Classic and Next updaters.
; Preserves IX and IY across all public entry points.
; Per-context caller buffer: 104 B (IX points to state):
;   IX + 0   .. IX + 31  : H[0..7] (little-endian uint32)
;   IX + 32  .. IX + 95  : BUF[0..63] (64 B input block)
;   IX + 96  .. IX + 99  : total_bytes (uint32 LE)
;   IX + 100             : buf_len (0..63)
; Non-reentrant per-block working arrays live in SECTION bss_user (0 file bytes).

; Non-reentrant per-block working arrays (363 B): placed at fixed top-of-window
; scratch via UPD_SHA_SCRATCH_ADDR so cold binaries emit 0 BSS zero bytes.
IFDEF UPD_SHA_SCRATCH_ADDR
DEFC sha_v_buf = UPD_SHA_SCRATCH_ADDR
DEFC sha_w     = sha_v_buf + 288
DEFC sha_t1    = sha_w + 64
DEFC sha_acc   = sha_t1 + 4
DEFC sha_k_ptr = sha_acc + 4
DEFC sha_round = sha_k_ptr + 2
ELSE
SECTION bss_user

sha_v_buf: DEFS 288                     ; Rolling V = a..h across 64 rounds (256..288 -> 0..31)
sha_w:     DEFS 64                      ; W[0..15] (16 x uint32 LE)
sha_t1:    DEFS 4
sha_acc:   DEFS 4
sha_k_ptr: DEFS 2
sha_round: DEFS 1
ENDIF

SECTION code_user

PUBLIC _sha256_z80_init
PUBLIC _sha256_z80_update
PUBLIC _sha256_z80_final

; void sha256_z80_init(uint8_t *state) __z88dk_fastcall
; HL = state (104 bytes). Preserves IX and IY.
_sha256_z80_init:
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
    push ix
    ex de, hl                           ; HL = state, DE = len
    push de
    push bc
    push hl
    pop ix                              ; IX = state
    pop de                              ; DE = data
    pop bc                              ; BC = len

    ; total_bytes += BC
    ld a, (ix + 96)
    add a, c
    ld (ix + 96), a
    ld a, (ix + 97)
    adc a, b
    ld (ix + 97), a
    jr nc, sha_upd_loop
    inc (ix + 98)
    jr nz, sha_upd_loop
    inc (ix + 99)

sha_upd_loop:
    ld a, b
    or c
    jr z, sha_upd_done
    ld a, (ix + 100)                    ; buf_len
    or a
    jr nz, sha_upd_buf
    ; buf_len == 0: transform directly if len >= 64
    ld a, b
    or a
    jr nz, sha_upd_direct
    ld a, c
    cp 64
    jr c, sha_upd_buf
sha_upd_direct:
    push de
    push bc
    ex de, hl                           ; HL = data
    call sha_transform
    pop bc
    pop hl
    ld de, 64
    add hl, de
    ex de, hl                           ; DE = data + 64
    ld a, c
    sub 64
    ld c, a
    jr nc, sha_upd_loop
    dec b
    jr sha_upd_loop

sha_upd_buf:
    ld a, 64
    sub (ix + 100)
    ld h, 0
    ld l, a                             ; HL = space left (1..64)
    or a
    sbc hl, bc
    jr c, sha_upd_copy
    ld a, c                             ; len <= space -> A = len
sha_upd_copy:
    ; A = take (1..64), DE = data, BC = old len
    push bc
    push af
    ld a, (ix + 100)
    add a, 32
    ld c, a
    ld b, 0
    push ix
    pop hl
    add hl, bc                          ; HL = IX + 32 + buf_len (dst)
    ex de, hl                           ; HL = data (src), DE = dst
    pop af
    ld c, a
    ld b, 0
    push bc                             ; save take
    ldir
    ex de, hl                           ; DE = new data ptr
    pop bc                              ; BC = take
    ld a, (ix + 100)
    add a, c
    ld (ix + 100), a
    pop hl                              ; HL = old len
    or a
    sbc hl, bc
    ld b, h
    ld c, l                             ; BC = remaining len
    ld a, (ix + 100)
    cp 64
    jr nz, sha_upd_loop
    ld (ix + 100), 0
    push de
    push bc
    push ix
    pop hl
    ld bc, 32
    add hl, bc                          ; HL = BUF (IX + 32)
    call sha_transform
    pop bc
    pop de
    jr sha_upd_loop

sha_upd_done:
    pop ix
    ret

; void sha256_z80_final(uint8_t *state, uint8_t *out32) __z88dk_callee
; Stack on entry: [ret][state][out32]. Preserves IX and IY.
_sha256_z80_final:
    pop hl                              ; ret
    pop de                              ; state
    ex (sp), hl                         ; HL = out32, (sp) = ret
    push ix
    push hl                             ; save out32
    ex de, hl
    push hl
    pop ix                              ; IX = state

    ; Save total_bytes before padding overwrites BUF
    ld l, (ix + 96)
    ld h, (ix + 97)
    ld e, (ix + 98)
    ld d, (ix + 99)
    push de
    push hl

    ; Append 0x80 at BUF[buf_len] = IX + 32 + buf_len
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
    inc a                               ; A = buf_len + 1 (1..64)
    ld c, a
    cp 57
    jr c, sha_fin_pad_tail
    ld a, 64
    sub c
    jr z, sha_fin_xform1
    ld b, a
    xor a
sha_fin_z1:
    ld (hl), a
    inc hl
    djnz sha_fin_z1
sha_fin_xform1:
    push ix
    pop hl
    ld bc, 32
    add hl, bc
    call sha_transform
    push ix
    pop hl
    ld bc, 32
    add hl, bc
    ld c, 0

sha_fin_pad_tail:
    ld a, 56
    sub c
    jr z, sha_fin_len
    ld b, a
    xor a
sha_fin_z2:
    ld (hl), a
    inc hl
    djnz sha_fin_z2

sha_fin_len:
    pop hl
    pop de
    xor a
    ld (ix + 88), a                     ; BUF[56]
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
    call sha_transform

    ; Write H[0..7] (IX+0..31 LE) big-endian to out32
    pop de                              ; DE = out32
    push ix
    pop hl
    ld b, 8
sha_fin_out:
    push bc
    ld c, (hl)                          ; B0
    inc hl
    ld b, (hl)                          ; B1
    inc hl
    ld a, (hl)                          ; B2
    inc hl
    push hl
    ld h, (hl)                          ; B3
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
    djnz sha_fin_out

    pop ix
    ret

; ---- SHA-256 block transform ----
; Input: HL = 64-byte big-endian message block, IX = state.
; Preserves IX, IY.
sha_transform:
    push ix                             ; save state pointer for H update & return

    ; Load 16 big-endian words from (HL) into sha_w[0..15] (LE).
    ex de, hl                           ; DE = src block
    ld hl, sha_w
    ld b, 16
sha_load_w:
    ld a, (de)                          ; B3
    inc de
    ld c, (de)                          ; B2
    inc de
    push bc
    ld b, a                             ; B3
    ld a, (de)                          ; B1
    inc de
    push af
    ld a, (de)                          ; B0
    inc de
    ld (hl), a                          ; +0 = B0
    inc hl
    pop af
    ld (hl), a                          ; +1 = B1
    inc hl
    ld (hl), c                          ; +2 = B2
    inc hl
    ld (hl), b                          ; +3 = B3
    inc hl
    pop bc
    djnz sha_load_w

    ; Copy state->H[0..7] -> sha_v_buf + 256
    pop hl
    push hl                             ; HL = state
    ld de, sha_v_buf + 256
    ld bc, 32
    ldir
    ld ix, sha_v_buf + 256

    ld hl, sha256_k_le
    ld (sha_k_ptr), hl
    xor a
    ld (sha_round), a

sha_round_loop:
    ld a, (sha_round)
    cp 16
    jr c, sha_round_t1

    ; Message schedule: W[r&15] += s0(W[(r+1)&15]) + W[(r+9)&15] + s1(W[(r+14)&15])
    add a, 14
    call sha_w_hl
    call sha_load_hl
    call sha_s1
    ld (sha_t1), hl
    ld (sha_t1 + 2), de                 ; T1 = s1

    ld a, (sha_round)
    inc a
    call sha_w_hl
    call sha_load_hl
    call sha_s0
    ld bc, sha_t1
    call sha_add_bc                     ; + s1

    ld a, (sha_round)
    add a, 9
    call sha_w_bc
    call sha_add_bc                     ; + W[(r+9)&15]

    ld a, (sha_round)
    call sha_w_bc
    push bc
    call sha_add_bc                     ; + W[r&15]
    pop bc
    call sha_store_bc                   ; store back to W[r&15]

sha_round_t1:
    ; T1 = S1(e) + h + Ch(e,f,g) + K[r] + W[r&15]
    ld l, (ix + 16)
    ld h, (ix + 17)
    ld e, (ix + 18)
    ld d, (ix + 19)                     ; e
    call sha_big_s1
    ld a, l
    add a, (ix + 28)
    ld l, a
    ld a, h
    adc a, (ix + 29)
    ld h, a
    ld a, e
    adc a, (ix + 30)
    ld e, a
    ld a, d
    adc a, (ix + 31)
    ld d, a
    ld (sha_t1), hl
    ld (sha_t1 + 2), de                 ; T1 = S1(e) + h

    ; Ch(e, f, g) = ((f ^ g) & e) ^ g -> DEHL
    push ix
    ld hl, sha_acc
    ld b, 4
sha_ch_loop:
    ld c, (ix + 24)
    ld a, (ix + 20)
    xor c
    and (ix + 16)
    xor c
    ld (hl), a
    inc hl
    inc ix
    djnz sha_ch_loop
    pop ix
    ld hl, (sha_acc)
    ld de, (sha_acc + 2)

    ld bc, sha_t1
    call sha_add_bc                     ; + S1(e) + h

    ld bc, (sha_k_ptr)
    call sha_add_bc                     ; + K[r], advances BC by 4
    ld (sha_k_ptr), bc

    ld a, (sha_round)
    call sha_w_bc
    call sha_add_bc                     ; + W[r&15]
    ld (sha_t1), hl
    ld (sha_t1 + 2), de                 ; T1 final

    ; T2 = S0(a) + Maj(a,b,c)
    ld l, (ix + 0)
    ld h, (ix + 1)
    ld e, (ix + 2)
    ld d, (ix + 3)                      ; a
    call sha_big_s0
    push de
    push hl                             ; push S0(a)

    ; Maj(a,b,c) = (a & b) | (c & (a | b)) -> DEHL
    push ix
    ld hl, sha_acc
    ld b, 4
sha_maj_loop:
    ld c, (ix + 0)
    ld a, (ix + 4)
    and c
    ld d, a
    ld a, (ix + 4)
    or c
    and (ix + 8)
    or d
    ld (hl), a
    inc hl
    inc ix
    djnz sha_maj_loop
    pop ix
    ld hl, (sha_acc)
    ld de, (sha_acc + 2)

    ; DEHL += popped S0(a) -> T2
    pop bc
    ld a, l
    add a, c
    ld l, a
    ld a, h
    adc a, b
    ld h, a
    pop bc
    ld a, e
    adc a, c
    ld e, a
    ld a, d
    adc a, b
    ld d, a

    push de
    push hl                             ; push T2

    ; e_new (IX+12) = old d (IX+12) + T1
    ld l, (ix + 12)
    ld h, (ix + 13)
    ld e, (ix + 14)
    ld d, (ix + 15)
    ld bc, sha_t1
    call sha_add_bc
    ld (ix + 12), l
    ld (ix + 13), h
    ld (ix + 14), e
    ld (ix + 15), d

    ; Step rolling pointer backwards: V_new[1..7] = old[a,b,c,d+T1,e,f,g]
    ld de, -4
    add ix, de

    ; a_new (IX+0) = T1 + T2
    ld hl, (sha_t1)
    ld de, (sha_t1 + 2)
    pop bc                              ; T2 low16
    ld a, l
    add a, c
    ld l, a
    ld a, h
    adc a, b
    ld h, a
    pop bc                              ; T2 high16
    ld a, e
    adc a, c
    ld e, a
    ld a, d
    adc a, b
    ld d, a
    ld (ix + 0), l
    ld (ix + 1), h
    ld (ix + 2), e
    ld (ix + 3), d

    ld hl, sha_round
    inc (hl)
    bit 6, (hl)                         ; < 64?
    jp z, sha_round_loop

    ; IX is now sha_v_buf. Add sha_v_buf[0..7] into saved state->H[0..7].
    push ix
    pop de                              ; DE = sha_v_buf
    pop ix                              ; IX = state
    push ix
    pop hl                              ; HL = &H[0]
    ld b, 8
sha_add_hv:
    push bc
    ld a, (de)
    add a, (hl)
    ld (hl), a
    inc de
    inc hl
    ld a, (de)
    adc a, (hl)
    ld (hl), a
    inc de
    inc hl
    ld a, (de)
    adc a, (hl)
    ld (hl), a
    inc de
    inc hl
    ld a, (de)
    adc a, (hl)
    ld (hl), a
    inc de
    inc hl
    pop bc
    djnz sha_add_hv
    ret

; ---- 32-bit DEHL arithmetic helpers ----

; Input: A = W index. Output: HL = &sha_w[A&15]. Destroys AF, BC.
sha_w_hl:
    and 15
    add a, a
    add a, a
    ld c, a
    ld b, 0
    ld hl, sha_w
    add hl, bc
    ret

; Input: A = W index. Output: BC = &sha_w[A&15]. Preserves DEHL.
sha_w_bc:
    push hl
    call sha_w_hl
    ld b, h
    ld c, l
    pop hl
    ret

; Input: HL = ptr. Output: DEHL = *ptr. Destroys BC.
sha_load_hl:
    ld c, (hl)
    inc hl
    ld b, (hl)
    inc hl
    ld e, (hl)
    inc hl
    ld d, (hl)
    ld h, b
    ld l, c
    ret

; Input: BC = ptr, DEHL = value. Preserves DEHL; advances BC by 3.
sha_store_bc:
    ld a, l
    ld (bc), a
    inc bc
    ld a, h
    ld (bc), a
    inc bc
    ld a, e
    ld (bc), a
    inc bc
    ld a, d
    ld (bc), a
    ret

; Input: BC = ptr, DEHL = acc. Output: DEHL += *ptr, BC += 4.
sha_add_bc:
    ld a, (bc)
    inc bc
    add a, l
    ld l, a
    ld a, (bc)
    inc bc
    adc a, h
    ld h, a
    ld a, (bc)
    inc bc
    adc a, e
    ld e, a
    ld a, (bc)
    inc bc
    adc a, d
    ld d, a
    ret

; sha_acc ^= DEHL (DEHL preserved)
sha_xor_acc:
    ld bc, sha_acc
    ld a, (bc)
    xor l
    ld (bc), a
    inc bc
    ld a, (bc)
    xor h
    ld (bc), a
    inc bc
    ld a, (bc)
    xor e
    ld (bc), a
    inc bc
    ld a, (bc)
    xor d
    ld (bc), a
    ret

; DEHL ^= sha_acc
sha_xor_acc_out:
    ld bc, sha_acc
    ld a, (bc)
    xor l
    ld l, a
    inc bc
    ld a, (bc)
    xor h
    ld h, a
    inc bc
    ld a, (bc)
    xor e
    ld e, a
    inc bc
    ld a, (bc)
    xor d
    ld d, a
    ret

sha_rotr8:
    ld a, l
    ld l, h
    ld h, e
    ld e, d
    ld d, a
    ret

sha_rotr3:
    ld a, l
    rra
    rr d
    rr e
    rr h
    rr l
sha_rotr2:
    ld a, l
    rra
    rr d
    rr e
    rr h
    rr l
sha_rotr1:
    ld a, l
    rra
    rr d
    rr e
    rr h
    rr l
    ret

sha_rotl3:
    ld a, d
    rla
    rl l
    rl h
    rl e
    rl d
sha_rotl2:
    ld a, d
    rla
    rl l
    rl h
    rl e
    rl d
sha_rotl1:
    ld a, d
    rla
    rl l
    rl h
    rl e
    rl d
    ret

sha_shr3:
    srl d
    rr e
    rr h
    rr l
sha_shr2:
    srl d
    rr e
    rr h
    rr l
    srl d
    rr e
    rr h
    rr l
    ret

; s0(x) = ROTR 7 ^ ROTR 18 ^ SHR 3
sha_s0:
    push de
    push hl
    call sha_rotr8
    call sha_rotl1
    ld (sha_acc), hl
    ld (sha_acc + 2), de
    call sha_rotr8
    call sha_rotr3
    call sha_xor_acc
    pop hl
    pop de
    call sha_shr3
    jp sha_xor_acc_out

; s1(x) = ROTR 17 ^ ROTR 19 ^ SHR 10
sha_s1:
    push de
    push hl
    ex de, hl
    call sha_rotr1
    ld (sha_acc), hl
    ld (sha_acc + 2), de
    call sha_rotr2
    call sha_xor_acc
    pop hl
    pop de
    ld l, h
    ld h, e
    ld e, d
    ld d, 0
    call sha_shr2
    jp sha_xor_acc_out

; S0(a) = ROTR 2 ^ ROTR 13 ^ ROTR 22
sha_big_s0:
    call sha_rotr2
    ld (sha_acc), hl
    ld (sha_acc + 2), de
    call sha_rotr8
    call sha_rotr3
    call sha_xor_acc
    call sha_rotr8
    call sha_rotr1
    jp sha_xor_acc_out

; S1(e) = ROTR 6 ^ ROTR 11 ^ ROTR 25
sha_big_s1:
    call sha_rotr8
    call sha_rotl2
    ld (sha_acc), hl
    ld (sha_acc + 2), de
    call sha_rotr8
    call sha_rotl3
    call sha_xor_acc
    ex de, hl
    call sha_rotl2
    jp sha_xor_acc_out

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
