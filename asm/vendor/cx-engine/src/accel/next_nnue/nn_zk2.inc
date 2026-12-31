; ZX Spectrum Next cold 48-bit TT helpers & secondary Zobrist routines in ROWS.
; Hot quiet-move fast path lives in 0-wait page 14 (src/accel/next_nnue/nn_zk2_hot.inc).
;
; Key definition (paired with 32-bit S_ZK which already mixes STM, S_CASTLE, S_EP):
;   NN_ZK2_LO = XOR(ZT[page, (sq^mask + 117)&0xFF]) [^ epoch_lo]
;   NN_ZK2_HI = XOR(ZT[page, (sq^mask + 116)&0xFF]) [^ epoch_hi]
; Also hosts:
;   - nn_zk2_root: root key + epoch isolation + root TT move seed into HASH[0]
;   - nn_tt_to_hash: translate slot-independent TT move (from_sq, to_sq) -> (slot, to_sq)
;   - nn_tt_hit: preserve deeper TT entries (d=5..6) against shallow d=1..4 overwrites
;
; Pure Z80 only. Preserves IX, IY, and all shadow registers (no EXX / EX AF,AF').

; Compute root (NN_ZK2_LO[0], NN_ZK2_HI[0]) after cx_begin, and when pure, seed HASH[0]
; from any inherited cross-move TT move at S_FLAGS=0. Preserves IX, IY.
nn_zk2_root:
    ld de, 0
    ld b, 32
nzk2_rlp:
    dec b
    ld l, b
    ld h, BH
    ld l, (hl)
    ld a, l
    cp 0x7f
    jr z, nzk2_rgone
    ld a, (hl)
    call nn_zk2_piece               ; preserves B, IX, IY
nzk2_rgone:
    ld a, b
    or a
    jr nz, nzk2_rlp
    ld a, (nn_zk2_pure_now)
    or a
    jr nz, nzk2_rpure
    ld hl, (nn_zk2_epoch)
    inc hl
    ld (nn_zk2_epoch), hl
    ld a, e
    xor l
    ld e, a
    ld a, d
    xor h
    ld d, a
    ld a, e
    ld (NN_ZK2_LO), a
    ld a, d
    ld (NN_ZK2_HI), a
    ret
nzk2_rpure:
    ld a, e
    ld (NN_ZK2_LO), a
    ld a, d
    ld (NN_ZK2_HI), a
    ; Seed root HASH[0] from cross-move TT entry (stored at ply>=1 with S_FLAGS=0).
    ld (ix + S_FLAGS), 0
    call cx_find                    ; Z=1 & HL=way+3 on hit; preserves IX, IY
    ld (ix + S_FLAGS), 2            ; restore root S_FLAGS=2 (does not affect Z!)
    ret nz
    ld b, (hl)                      ; from_sq (0x44..0xBB, or 0)
    inc l
    ld c, (hl)                      ; to_sq
    ld a, c
    or a
    ret z
    jr nn_tt_to_hash

; Cold promotion and capture/EP/castle tails for nn_zk2_child (B = ply | 0x80 preserved!).
nzk2_promo:
    ld l, (ix + S_FROM)
    call nn_zk2_piece
    ld a, (ix + S_PUT)
    ld l, (ix + S_TO)
    call nn_zk2_piece
nzk2_cold:
    ld a, (ix + S_TAKEN)
    or a
    jr z, nzk2_pass
    ld l, (ix + S_TO)
    call nn_zk2_piece
nzk2_pass:
    ld a, (ix + S_SPEC)
    or a
    jp z, nzk2_done
    ld a, (ix + S_PASS)
    or a
    jr z, nzk2_rook
    ld l, a
    ld a, (ix + S_PASSMAN)
    call nn_zk2_piece
    jp nzk2_done
nzk2_rook:
    ld a, (ix + S_ROOK)
    or a
    jp z, nzk2_done
    ld l, a
    ld a, (ix + S_MAN)
    xor 2
    push af
    call nn_zk2_piece
    pop af
    ld l, (ix + S_EXTRA)
    call nn_zk2_piece
    jp nzk2_done

; Copy (NN_ZK2_LO[ply], NN_ZK2_HI[ply]) -> [ply+1] on null move (pieces unchanged).
; Preserves BC, DE, IX, IY and guarantees CF = 0 (required by cu_null: sbc hl,de).
nn_zk2_null:
    ld h, NN_ZK2_LO >> 8
    ld a, (ix + S_PLY)
    or 0x80                         ; clears CF = 0!
    ld l, a
    ld a, (hl)
    inc l
    ld (hl), a                      ; NN_ZK2_LO[ply+1]
    dec l
    set 6, l
    ld a, (hl)
    inc l
    ld (hl), a                      ; NN_ZK2_HI[ply+1]
    ld a, (ix + S_ZK + 3)           ; preserves CF = 0
    ret

; Mix piece A (1..6, 0x81..0x86) at mailbox square L into E (LO) and D (HI).
; Preserves BC, IX, IY. Clobbers A, HL.
nn_zk2_piece:
    ld h, l                         ; save sq in H
    rlca
    add a, a
    add a, (cz_tab & 255) - 4
    ld l, a
    ld a, h
    ld h, cz_tab / 256
    xor (hl)                        ; A = sq ^ flip_mask
    inc l
    ld h, (hl)                      ; H = ZT page
    add a, 117
    ld l, a
    ld a, (hl)
    xor e
    ld e, a
    dec l                           ; stride -1 (+116)
    ld a, (hl)
    xor d
    ld d, a
    ret

; Translate slot-independent TT move (B = from_sq, C = to_sq) -> (slot 0..31, C)
; and write to HASH[S_KEY]. Preserves HL, IX, IY.
nn_tt_to_hash:
    ld a, b
    or a
    ret z                           ; empty/promo sentinel
    push hl
    push bc                         ; save C = to_sq
    ld h, BH
    ld l, 0
    bit 7, (ix + S_COLOR)
    jr z, ntth_w
    ld l, 16
ntth_w:
    ld bc, 16
    cpir                            ; Z=1 iff found; L = slot + 1
    pop bc                          ; C = to_sq
    jr nz, ntth_done
    ld a, l
    dec a                           ; A = slot (0..15 or 16..31)
    ld l, (ix + S_KEY)
    ld h, HASH / 256
    ld (hl), a
    inc h
    ld (hl), c
ntth_done:
    pop hl
    ret

; Preserve deeper TT entries on cx_hit (prevents d=1..4 from clobbering cross-move d=5..6).
; Entry: HL = way + 3, E = new_bound | cx_gen | S_LEFT, stack top = return score HL.
nn_tt_hit:
    ld a, l
    add a, 4
    ld l, a                         ; HL = way + 7 (old meta)
    ld a, (hl)
    and 15                          ; old_depth
    ld c, a
    ld a, e
    and 15                          ; new_depth = S_LEFT
    cp c                            ; CF = 1 iff new_depth < old_depth
    jr nc, nth_replace
    ; Keep deeper old entry intact, refresh gen to current cx_gen.
    ld a, (hl)
    and 0xcf
    ld c, a
    ld a, (cx_gen)
    or c
    ld (hl), a
    pop hl                          ; restore cx_store return score HL
    ret
nth_replace:
    ld a, l
    sub 4
    ld l, a                         ; restore HL = way + 3
    jp cx_hit_go
