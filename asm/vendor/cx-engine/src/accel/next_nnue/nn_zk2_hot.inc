; Hot quiet-move fast path of nn_zk2_child in 0-wait page 14 (LOW, ~78 B).
; Tail-jumped from cz_done in zobrist_child.inc. Preserves IX, IY, and shadow regs.
; Key (pure piece hash, paired with 32-bit S_ZK which already mixes STM/CASTLE/EP):
;   NN_ZK2_LO = XOR(ZT[page, (sq^mask + 117)&0xFF]) [^ epoch_lo]
;   NN_ZK2_HI = XOR(ZT[page, (sq^mask + 116)&0xFF]) [^ epoch_hi]
nn_zk2_child:
    ld h, NN_ZK2_LO >> 8
    ld a, (ix + S_PLY)
    or 0x80
    ld l, a
    ld b, a                         ; B = ply | 0x80 (preserved across cold paths!)
    ld e, (hl)                      ; E = LO[ply]
    set 6, l
    ld d, (hl)                      ; D = HI[ply]
    ld a, (ix + S_MAN)
    cp (ix + S_PUT)
    jp nz, nzk2_promo               ; cold path in ROWS (preserves B)
    rlca
    add a, a
    add a, (cz_tab & 255) - 4
    ld l, a
    ld h, cz_tab / 256
    ld c, (hl)                      ; C = flip mask
    inc l
    ld h, (hl)                      ; H = ZT page
    ld a, (ix + S_FROM)
    xor c
    add a, 117
    ld l, a
    ld a, (hl)
    xor e
    ld e, a
    dec l                           ; stride -1 (+116), uncorrelated with S_ZK +1 stride
    ld a, (hl)
    xor d
    ld d, a
    ld a, (ix + S_TO)
    xor c
    add a, 117
    ld l, a
    ld a, (hl)
    xor e
    ld e, a
    dec l
    ld a, (hl)
    xor d
    ld d, a
    ld a, (ix + S_TAKEN)
    or (ix + S_SPEC)
    jp nz, nzk2_cold                ; cold capture/EP/castle path in ROWS (preserves B)
nzk2_done:
    ld h, NN_ZK2_LO >> 8
    ld l, b
    inc l                           ; HL = &NN_ZK2_LO[ply+1]
    ld (hl), e
    set 6, l                        ; HL = &NN_ZK2_HI[ply+1]
    ld (hl), d
    ret
