; Self-contained 2048-byte opening book lookup shared by Classic (Bank 13),
; SpectraNext (Cartridge Page 4), and Next (Page 90).
;
; Includer defines:
;   BOOK_DATA             : address of the 2048-byte packed opening book
;   _netchesszx_cpu_level : resident CPU level byte (0..4 / 10..14 = LEVEL 5..9)
;   book_valid, book_tag  : 1 B + 3 B writable RAM (includer places in writable window)
;
; Preserves IX and IY. Uses EXX scratch inside book_probe.
; On hit, writes 14 bytes to DE[0..13]:
;   DE[0..5]  : 6-byte zero-terminated coordinate move
;   DE[6..7]  : 0x0000 opening score
;   DE[8..10] : 24-bit CX5 S_ZK after the book move (for cx_ring[0..2])
;   DE[11..13]: 24-bit CX5 S_ZK of the root position (for cx_ring[3..5])

BOOK_MAGIC      EQU 0xb00c
BOOK_HEADER_LEN EQU 130
BOOK_PAYLOAD    EQU 1918
BOOK_ZT_PAGE    EQU 0x90                ; CX5 ZT table lives at 0x9000 on all 3 targets

; Verify 16-bit LE word checksum == 0xB00C AND sum(bucket_len[0..127]) <= 1918.
book_init:
    ld hl, BOOK_DATA
    ld de, 0
    ld bc, 1024
book_sum:
    ld a, (hl)
    inc hl
    add a, e
    ld e, a
    ld a, (hl)
    inc hl
    adc a, d
    ld d, a
    dec bc
    ld a, b
    or c
    jr nz, book_sum
    ld hl, BOOK_MAGIC
    or a
    sbc hl, de
    ld a, h
    or l
    jr nz, book_init_bad
    ; Verify total bucket payload <= BOOK_PAYLOAD so lookups can never pass BOOK_DATA+2048.
    ld hl, BOOK_DATA + 2
    ld de, 0
    ld b, 128
book_len_sum:
    ld a, (hl)
    inc hl
    add a, e
    ld e, a
    jr nc, book_len_nc
    inc d
book_len_nc:
    djnz book_len_sum
    ld hl, BOOK_PAYLOAD
    or a
    sbc hl, de                          ; carry iff total_payload > BOOK_PAYLOAD
    jr c, book_init_bad
    ld a, 1
    jr book_init_done
book_init_bad:
    xor a
book_init_done:
    ld (book_valid), a
    ret

; DE = 67-byte board snapshot in always-mapped main RAM.
; Returns Z on hit (writes move+score+cx_ring entry to DE[0..13]).
; Returns NZ on miss (leaves DE[0..66] untouched).
book_probe:
    ld a, (book_valid)
    or a
    jp z, book_miss
    ld a, (_netchesszx_cpu_level)
    cp 10
    jr c, book_lvl_ok
    sub 10
book_lvl_ok:
    cp 5                                ; 0..4 = LEVEL 5..9; 5..9 = LEVEL 0..4
    jp nc, book_miss
    push de                             ; save snapshot ptr
    ; IEEE CRC-32 of snap[0..65] (66 bytes). MAIN DE:HL = crc, ALT HL = snap, ALT B = 66.
    ex de, hl
    ld b, 66
    exx
    ld de, 0xffff
    ld hl, 0xffff
    exx
book_crc_byte:
    ld a, (hl)
    inc hl
    exx
    xor l
    ld l, a
    ld b, 8
book_crc_bit:
    srl d
    rr e
    rr h
    rr l
    jr nc, book_crc_next
    ld a, l
    xor 0x20
    ld l, a
    ld a, h
    xor 0x83
    ld h, a
    ld a, e
    xor 0xb8
    ld e, a
    ld a, d
    xor 0xed
    ld d, a
book_crc_next:
    djnz book_crc_bit
    exx
    djnz book_crc_byte
    exx
    ld a, l
    cpl
    ld l, a
    ld a, h
    cpl
    ld h, a
    ld (book_tag), hl                   ; tag[0..1]
    ld a, e
    cpl
    ld (book_tag + 2), a                ; tag[2]
    ld a, d
    cpl
    srl a                               ; A = (crc >> 25) & 0x7F = bucket (0..127)
    ; Walk bucket_len[0..bucket-1] at BOOK_DATA + 2
    ld hl, BOOK_DATA + 2
    ld de, 0
    or a
    jr z, book_bkt_at
    ld b, a
book_bkt_sum:
    ld a, (hl)
    inc hl
    add a, e
    ld e, a
    jr nc, book_bkt_nc
    inc d
book_bkt_nc:
    djnz book_bkt_sum
book_bkt_at:
    ld a, (hl)
    or a
    jp z, book_miss_pop
    ld c, a                             ; C = remaining bytes in bucket (1..255)
    ld hl, BOOK_DATA + BOOK_HEADER_LEN
    add hl, de                          ; HL = bucket start
book_rec_loop:
    ld a, c
    sub 3                               ; need at least 3 bytes for tag
    jp c, book_miss_pop
    ld c, a
    ld a, (book_tag)
    cp (hl)
    inc hl
    jr nz, book_skip2
    ld a, (book_tag + 1)
    cp (hl)
    inc hl
    jr nz, book_skip1
    ld a, (book_tag + 2)
    cp (hl)
    inc hl
    jr z, book_tag_hit
    jr book_skip_moves
book_skip2:
    inc hl
book_skip1:
    inc hl
book_skip_moves:
    ld a, c
    sub 2                               ; need 2 bytes per move word
    jp c, book_miss_pop
    ld c, a
    inc hl                              ; move high byte
    bit 7, (hl)                         ; last_flag?
    inc hl
    jr z, book_skip_moves
    jr book_rec_loop
book_tag_hit:
    ld a, r
    ld b, a
    ld a, (0x5c78)
    xor b
    and 7
    ld b, a                             ; B = draw (0..7); C = remaining bytes in bucket
book_mv_loop:
    ld a, c
    sub 2
    jp c, book_miss_pop
    ld c, a
    ld e, (hl)
    inc hl
    ld d, (hl)
    inc hl
    ld a, d
    rrca
    rrca
    rrca
    rrca
    and 7
    cp b
    jr nc, book_mv_pick
    bit 7, d
    jr z, book_mv_loop
    jp book_miss_pop
book_mv_pick:
    ; Decode from_sq -> C, to_sq -> B
    ld a, e
    and 63
    ld c, a
    ld h, d
    ld l, e
    add hl, hl
    add hl, hl
    ld a, h
    and 63
    ld b, a
    ; Piece-ownership sanity guard on snap[from_sq] and snap[to_sq]
    pop hl                              ; HL = snap_ptr
    push hl
    push bc
    ld bc, 64
    add hl, bc
    ld a, (hl)                          ; side: 0 white, 1 black
    pop bc
    ld e, 'A'
    or a
    jr z, book_chk_from
    ld e, 'a'
book_chk_from:
    pop hl
    push hl
    ld a, l
    add a, c
    ld l, a
    jr nc, book_fc_nc
    inc h
book_fc_nc:
    ld a, (hl)
    sub e
    cp 26
    jp nc, book_miss_pop                ; from_sq does not hold own piece
    pop hl
    push hl
    ld a, l
    add a, b
    ld l, a
    jr nc, book_tc_nc
    inc h
book_tc_nc:
    ld a, (hl)
    sub e
    cp 26
    jp c, book_miss_pop                 ; to_sq holds own piece
    ; Compute root 24-bit CX5 S_ZK into book_tag[0..2] before mutating snap.
    pop hl
    push hl
    push bc
    call book_cx_hash
    ld a, e
    ld (book_tag), a
    ld a, d
    ld (book_tag + 1), a
    ld a, c
    ld (book_tag + 2), a
    ; Apply (C=from_sq, B=to_sq) in-place on snap[0..66], then compute reply S_ZK.
    pop bc
    pop hl
    push hl
    push bc
    call book_apply_move
    pop bc
    pop hl
    push hl
    push bc
    call book_cx_hash                   ; E, D, C = reply S_ZK
    exx                                 ; save reply S_ZK in E', D', C'
    pop bc                              ; C = from_sq, B = to_sq
    pop de                              ; DE = snap_ptr
    ld a, c
    call book_write_sq
    ld a, b
    call book_write_sq
    xor a
    ld (de), a                          ; promo = 0
    inc de
    ld (de), a                          ; nul = 0
    inc de
    ld (de), a                          ; score lo = 0
    inc de
    ld (de), a                          ; score hi = 0
    inc de
    exx                                 ; restore reply S_ZK in E, D, C; snap+8 in DE'
    ld a, e
    exx
    ld (de), a
    inc de
    exx
    ld a, d
    exx
    ld (de), a
    inc de
    exx
    ld a, c
    exx
    ld (de), a
    inc de
    ld hl, book_tag
    ld bc, 3
    ldir                                ; copy root S_ZK to snap[11..13]
    xor a                               ; Z flag set = hit
    ret
book_miss_pop:
    pop de
book_miss:
    or 1                                ; NZ
    ret
book_write_sq:
    push af
    and 7
    add a, 'a'
    ld (de), a
    inc de
    pop af
    rrca
    rrca
    rrca
    and 7
    cpl
    add a, '8' + 1
    ld (de), a
    inc de
    ret

; Compute exact 24-bit CX5 S_ZK (E, D, C) of snap[0..66] at HL using ZT at 0x9000.
book_cx_hash:
    push hl                             ; save snap_ptr
    exx
    ld de, 0                            ; E', D', C' = 24-bit hash accumulator
    ld c, 0
    exx
    ld b, 0                             ; B = sq (0..63)
bch_sq:
    ld a, (hl)
    inc hl
    cp '.'
    jr z, bch_next
    push hl
    ld d, a                             ; D = raw ASCII piece
    and 0xdf                            ; uppercase
    ld hl, book_piece_tbl
    ld c, 1
bch_find:
    cp (hl)
    jr z, bch_found
    inc hl
    inc c
    jr bch_find
bch_found:
    ld a, c                             ; 1..6
    bit 5, d
    jr z, bch_code
    or 0x80
bch_code:
    ld c, a                             ; C = CX5 piece code
    ; Convert sq B (0..63) -> CX5 mailbox L = (B & 0x38) + B + 0x44
    ld a, b
    and 0x38
    add a, b
    add a, 0x44
    ld l, a
    ; Exact cz_piece(A=code, L=mailbox) into alt E', D', C'
    ld a, c
    dec a
    ld h, a
    and 0x80
    bit 0, h
    jr z, bch_first
    xor 8
bch_first:
    xor l
    ld l, a
    ld a, h
    and 6
    rrca
    add a, BOOK_ZT_PAGE
    ld h, a
    ld a, (hl)
    exx
    xor e
    ld e, a
    exx
    inc l
    ld a, (hl)
    exx
    xor d
    ld d, a
    exx
    inc l
    ld a, (hl)
    exx
    xor c
    ld c, a
    exx
    pop hl
bch_next:
    inc b
    bit 6, b
    jr z, bch_sq
    ; HL now points to snap[64] (side, rights, ep)
    ld a, (hl)                          ; side: 0 white, 1 black
    inc hl
    ld b, a                             ; B = side
    or a
    jr z, bch_white
    exx
    ld a, e
    cpl
    ld e, a
    exx
bch_white:
    ld a, (hl)                          ; castling rights
    inc hl
    exx
    xor e
    ld e, a
    exx
    ld a, (hl)                          ; ep square (0..63 or 0xFF)
    pop hl                              ; HL = snap_ptr
    bit 7, a
    jr nz, bch_done
    ; Check whether an own pawn can legally capture en passant (matching cx_ep)
    ld d, a                             ; D = ep_sq
    ld c, 'P'
    bit 0, b
    jr z, bch_ep_w
    ld c, 'p'
    sub 8                               ; black to move: pushed white pawn is at ep - 8
    jr bch_ep_chk
bch_ep_w:
    add a, 8                            ; white to move: pushed black pawn is at ep + 8
bch_ep_chk:
    ld e, a                             ; E = pushed pawn square
    ld a, d
    and 7
    jr z, bch_ep_right                  ; file a: skip left neighbor
    push hl
    ld a, e
    dec a
    add a, l
    ld l, a
    jr nc, bch_epl_nc
    inc h
bch_epl_nc:
    ld a, (hl)
    pop hl
    cp c
    jr z, bch_ep_yes
bch_ep_right:
    ld a, d
    and 7
    cp 7
    jr z, bch_done                      ; file h: skip right neighbor
    ld a, e
    inc a
    add a, l
    ld l, a
    jr nc, bch_epr_nc
    inc h
bch_epr_nc:
    ld a, (hl)
    cp c
    jr nz, bch_done
bch_ep_yes:
    ld a, d
    and 0x38
    add a, d
    add a, 0x44
    exx
    xor d
    ld d, a
    exx
bch_done:
    exx                                 ; return 24-bit S_ZK in E, D, C
    ret

; Mutate snap[0..66] at HL in-place by applying (C=from_sq, B=to_sq).
; Handles normal moves, captures, castling rook, KQkq rights, ep square, and side.
book_apply_move:
    push hl                             ; [sp] = snap_ptr
    ; Read piece at from_sq and clear from_sq
    ld a, l
    add a, c
    ld l, a
    jr nc, bam_f_nc
    inc h
bam_f_nc:
    ld d, (hl)                          ; D = moved piece ASCII
    ld (hl), '.'
    ; Write piece at to_sq
    pop hl
    push hl
    ld a, l
    add a, b
    ld l, a
    jr nc, bam_t_nc
    inc h
bam_t_nc:
    ld (hl), d
    ; Check castling (king moves +-2)
    ld a, d
    or 0x20
    cp 'k'
    jr nz, bam_ep
    ld a, b
    sub c
    cp 2
    jr z, bam_oo
    cp 0xfe
    jr nz, bam_ep
    ; Queenside castling: move rook from C-4 to C-1
    pop hl
    push hl
    ld a, c
    sub 4
    call bam_sq_ptr
    ld e, (hl)
    ld (hl), '.'
    pop hl
    push hl
    ld a, c
    dec a
    call bam_sq_ptr
    ld (hl), e
    jr bam_ep
bam_oo:
    ; Kingside castling: move rook from C+3 to C+1
    pop hl
    push hl
    ld a, c
    add a, 3
    call bam_sq_ptr
    ld e, (hl)
    ld (hl), '.'
    pop hl
    push hl
    ld a, c
    inc a
    call bam_sq_ptr
    ld (hl), e
bam_ep:
    ; Set ep square (0xFF unless pawn moved +-16)
    ld e, 0xff
    ld a, d
    or 0x20
    cp 'p'
    jr nz, bam_meta
    ld a, b
    sub c
    cp 16
    jr z, bam_ep_set
    cp 0xf0
    jr nz, bam_meta
bam_ep_set:
    ld a, c
    add a, b
    srl a
    ld e, a
bam_meta:
    pop hl                              ; HL = snap_ptr
    push de                             ; save E = ep_sq
    ld de, 64
    add hl, de                          ; HL = &snap[64] (side)
    ld a, (hl)
    xor 1
    ld (hl), a                          ; flip side
    inc hl                              ; HL = &snap[65] (rights)
    ld a, c
    call bam_castle_mask
    ld a, b
    call bam_castle_mask
    inc hl                              ; HL = &snap[66] (ep)
    pop de
    ld (hl), e
    ret

; HL = snap_ptr, A = sq (0..63) -> HL = &snap[sq]
bam_sq_ptr:
    add a, l
    ld l, a
    ret nc
    inc h
    ret

; A = square touched, HL = &snap[65]: clear affected castling bits. Preserves HL, BC.
bam_castle_mask:
    push hl
    push bc
    ld c, a
    ld de, book_castle_tbl
    ld b, 6
bcm_loop:
    ld a, (de)
    inc de
    cp c
    jr z, bcm_hit
    inc de
    djnz bcm_loop
    pop bc
    pop hl
    ret
bcm_hit:
    ld a, (de)
    and (hl)
    ld (hl), a
    pop bc
    pop hl
    ret

book_piece_tbl:
    DEFB "PNBRQK"
book_castle_tbl:
    DEFB 0, 0xf7, 4, 0xf3, 7, 0xfb      ; a8 (-q), e8 (-kq), h8 (-k)
    DEFB 56, 0xfd, 60, 0xfc, 63, 0xfe   ; a1 (-Q), e1 (-KQ), h1 (-K)
