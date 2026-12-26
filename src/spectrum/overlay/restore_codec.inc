/* RESTORE chess snapshot codec (game-owned): piece nibbles, board and
   metadata packing, and position checks. Included once by restore_ovl.c
   after its CRC8; it shares that file's wire buffer and RESTORE_ASM_KERNELS. */

static const char restore_piece_table[] = NETCHESSZX_SAVE_PIECE_TABLE;
#ifndef NETCHESSZX_RESTORE_BUILD_ONLY
static const uint8_t restore_timer_max[6] = {99u, 59u, 59u, 99u, 59u, 59u};
#endif

#if RESTORE_ASM_KERNELS
/* HL -> char. Returns its piece-table nibble in A with CF clear, or CF set
   for '?'/unknown; HL advances either way. Preserves BC and DE. */
static void restore_find_piece(void) __naked
{
#asm
    ld a,(hl)
    inc hl
    cp '?'
    scf
    ret z
    push hl
    push bc
    ld hl,_restore_piece_table
    ld bc,14
    cpir
    ld a,13
    scf
    jr nz,restore_find_done
    sub c
restore_find_done:
    pop bc
    pop hl
    ret
#endasm
}
#else
/* Returns the piece-table nibble for ch, or -1 for '?'/unknown. */
static int8_t restore_find_piece(char ch)
{
    uint8_t i;

    for (i = 0u; i < NETCHESSZX_SAVE_PIECE_COUNT; ++i) {
        if (restore_piece_table[i] == ch) {
            return i == NETCHESSZX_SAVE_PIECE_RESERVED ? -1 : (int8_t)i;
        }
    }
    return -1;
}
#endif

#ifndef NETCHESSZX_RESTORE_BUILD_ONLY
#if !RESTORE_ASM_KERNELS
/* Returns the piece char for a nibble, or -1 for '?'/invalid. */
static int8_t restore_nibble_to_piece(uint8_t nibble) __z88dk_fastcall
{
    if (nibble >= NETCHESSZX_SAVE_PIECE_COUNT ||
        restore_piece_table[nibble] == '?') {
        return -1;
    }
    return (int8_t)restore_piece_table[nibble];
}
#endif
#endif

#if RESTORE_ASM_KERNELS
static uint8_t restore_pack_wire(const spectrum_board_snapshot_t *snap,
                                 const netchesszx_save_meta_t *meta) __naked
{
    (void)snap;
    (void)meta;
#asm
    ld hl,2
    add hl,sp
    ld e,(hl)
    inc hl
    ld d,(hl)
    inc hl
    ld a,(hl)
    inc hl
    ld h,(hl)
    ld l,a
    push hl                     ; meta
    ex de,hl                    ; HL = snap->cells
    ld de,_restore_wire
    ld b,32
restore_pack_pair:
    call _restore_find_piece
    jr c,restore_pack_fail
    add a,a
    add a,a
    add a,a
    add a,a
    ld c,a
    call _restore_find_piece
    jr c,restore_pack_fail
    or c
    ld (de),a
    inc de
    djnz restore_pack_pair
    ld a,(hl)                   ; side -> bit 0
    and 1
    ld c,a
    inc hl
    ld a,(hl)                   ; castle -> bits 2..5
    and 15
    add a,a
    add a,a
    or c
    ld (de),a                   ; byte 32; the meta bits are ORed in below
    inc de
    inc hl
    ld a,(hl)                   ; ep: every negative square is EP_NONE
    or a
    jp p,restore_pack_ep
    ld a,255
restore_pack_ep:
    ld (de),a
    inc de
    pop hl                      ; meta: ply low, ply high, flags
    ldi
    ldi
    ldi
    ld a,(hl)                   ; host_color -> bit 1
    and 1
    add a,a
    ld c,a
    inc hl
    ld a,(hl)                   ; view_flags flip -> bit 6
    and 1
    rrca
    rrca
    or c
    ld c,a
    ld a,(_restore_wire+32)
    or c
    ld (_restore_wire+32),a
    inc hl
    ld bc,6
    ldir                        ; timers
    ld a,1                      ; NETCHESSZX_SAVE_WIRE_VERSION
    ld (de),a
    inc de
    ld hl,_restore_wire
    ld b,44
    call _restore_crc8
    ld (de),a
    ld l,1
    ret
restore_pack_fail:
    pop hl
    ld l,0
    ret
#endasm
}
#else
static uint8_t restore_pack_wire(const spectrum_board_snapshot_t *snap,
                                 const netchesszx_save_meta_t *meta)
{
    uint8_t i;
    int8_t hi;
    int8_t lo;

    for (i = 0u; i < 32u; ++i) {
        hi = restore_find_piece(snap->cells[(uint8_t)(i * 2u)]);
        lo = restore_find_piece(snap->cells[(uint8_t)(i * 2u + 1u)]);
        if (hi < 0 || lo < 0) {
            return 0u;
        }
        restore_wire[i] = (uint8_t)((hi << 4) | lo);
    }
    restore_wire[32] = (uint8_t)((snap->side & 1u) |
                                 ((meta->host_color & 1u) << 1) |
                                 ((snap->castle & 0x0fu) << 2) |
                                 ((meta->view_flags & NETCHESSZX_SAVE_VIEW_FLIPPED) << 6));
    restore_wire[33] = snap->ep < 0 ? NETCHESSZX_SAVE_EP_NONE : (uint8_t)snap->ep;
    restore_wire[34] = (uint8_t)meta->ply;
    restore_wire[35] = (uint8_t)(meta->ply >> 8);
    restore_wire[36] = meta->flags;
    for (i = 0u; i < 6u; ++i) {
        restore_wire[(uint8_t)(37u + i)] = meta->timers[i];
    }
    restore_wire[43] = NETCHESSZX_SAVE_WIRE_VERSION;
    restore_wire[44] = restore_crc8(restore_wire, 44u);
    return 1u;
}
#endif

#ifndef NETCHESSZX_RESTORE_BUILD_ONLY
#if RESTORE_ASM_KERNELS
/* Local attack test: calling RULES from RESTORE would nest overlays.
   A = square, C = 0x20 when black attacks (else 0), DE = cells. Returns CF
   set when attacked. Clobbers AF, B, HL and IX; preserves C and DE.
   Squares walk in 0x88 form, so any off-board step sets a 0x88 bit. */
static void restore_square_attacked(void) __naked
{
#asm
    ld h,a
    and 0x38
    add a,h
    ld h,a
    ld ix,restore_attack_steps
    ld b,8
restore_attack_knight:
    ld l,h
    call restore_attack_probe
    jr c,restore_attack_knight_next
    xor c                       ; attacker pieces become upper case
    cp 'N'
    jr z,restore_attack_yes
restore_attack_knight_next:
    inc ix
    djnz restore_attack_knight
    ld b,8
restore_attack_ray:
    ld l,h
    call restore_attack_probe
    jr c,restore_attack_next
    jr z,restore_attack_far
    xor c
    cp 'K'
    jr z,restore_attack_yes
    cp 'P'
    jr nz,restore_attack_piece
    bit 2,b                     ; B = 7..4 are the bishop rays
    jr z,restore_attack_next
    ld a,(ix+0)                 ; black pawns sit on the up rays (step bit 5)
    xor c
    and 0x20
    jr z,restore_attack_yes
    jr restore_attack_next
restore_attack_far:
    call restore_attack_probe
    jr c,restore_attack_next
    jr z,restore_attack_far
    xor c
restore_attack_piece:
    cp 'Q'
    jr z,restore_attack_yes
    bit 2,b
    jr z,restore_attack_rook
    xor 0x10                    ; bishop rays look for 'B' as 'R'
restore_attack_rook:
    cp 'R'
    jr z,restore_attack_yes
restore_attack_next:
    inc ix
    djnz restore_attack_ray
    or a
    ret
restore_attack_yes:
    scf
    ret
; L += step; CF = off board, else A = cell and Z = empty ('.' | 0x20).
restore_attack_probe:
    ld a,l
    add a,(ix+0)
    ld l,a
    and 0x88
    scf
    ret nz
    ld a,l
    and 7
    add a,l
    rrca
    push hl
    ld l,a
    ld h,0
    add hl,de
    ld a,(hl)
    or 0x20
    xor '.'
    ld a,(hl)
    pop hl
    ret
; 8 knight jumps, then rays for B = 8..1: rook, 4 bishops, 3 rooks.
restore_attack_steps:
    defb 0xdf,0xe1,0xee,0xf2,0x0e,0x12,0x1f,0x21
    defb 0xf0,0xef,0xf1,0x0f,0x11,0x10,0xff,0x01
#endasm
}

static uint8_t restore_unpack_wire(spectrum_board_snapshot_t *snap,
                                   netchesszx_save_meta_t *meta) __naked
{
    (void)snap;
    (void)meta;
#asm
    push ix
    ld hl,4
    add hl,sp
    ld e,(hl)
    inc hl
    ld d,(hl)                   ; DE = snap
    inc hl
    ld a,(hl)
    inc hl
    or (hl)
    push de                     ; keep snap; restore_unpack_fail pops it
    jp z,restore_unpack_fail    ; meta == 0, out of jr range
    ld a,d
    or e
    jr z,restore_unpack_fail
    ld a,(_restore_wire+43)
    dec a                       ; NETCHESSZX_SAVE_WIRE_VERSION
    jr nz,restore_unpack_fail
    ld hl,_restore_wire
    ld b,44
    call _restore_crc8
    cp (hl)
    jr nz,restore_unpack_fail
    ld hl,_restore_wire+37
    ld de,_restore_timer_max
    ld b,6
restore_unpack_timer:
    ld a,(de)
    cp (hl)
    jr c,restore_unpack_fail
    inc de
    inc hl
    djnz restore_unpack_timer
    pop de
    push de                     ; DE = snap->cells
    ld hl,_restore_wire
    ld b,32
restore_unpack_pair:
    ld a,(hl)
    and 15
    call restore_unpack_piece
    jr c,restore_unpack_fail
    ld c,a
    ld a,(hl)
    rrca
    rrca
    rrca
    rrca
    and 15
    call restore_unpack_piece
    jr c,restore_unpack_fail
    ld (de),a
    inc de
    ld a,c
    ld (de),a
    inc de
    inc hl
    djnz restore_unpack_pair
    ex de,hl                    ; HL = cells + 64, scanned downwards
    ld de,0xffff                ; D = white king square, E = black king square
    ld bc,0x401f                ; square = B - 1; C - 1 = 30 pieces besides the kings
restore_unpack_scan:
    dec hl
    ld a,(hl)
    cp 'K'
    jr z,restore_unpack_white_king
    cp 'k'
    jr z,restore_unpack_black_king
    cp '.'
    jr z,restore_unpack_scan_next
    dec c
    jr z,restore_unpack_fail    ; more than 32 pieces: Next has 32 sprites
    or 0x20
    cp 'p'
    jr nz,restore_unpack_scan_next
    ld a,b
    sub 9
    cp 48
    jr nc,restore_unpack_fail   ; pawn on the first or last row
    jr restore_unpack_scan_next
restore_unpack_white_king:
    inc d
    jr nz,restore_unpack_fail   ; second white king
    ld d,b
    dec d
    jr restore_unpack_scan_next
restore_unpack_black_king:
    inc e
    jr nz,restore_unpack_fail
    ld e,b
    dec e
restore_unpack_scan_next:
    djnz restore_unpack_scan
    ld a,d
    or e
    jp p,restore_unpack_kings   ; both kings present
; Mid-body so every check reaches it with jr.
restore_unpack_fail:
    ld l,0
    pop de
    pop ix
    ret
restore_unpack_kings:
    ld a,(_restore_wire+36)
    and 0xf8                    ; ~NETCHESSZX_SAVE_FLAGS_MASK
    jr nz,restore_unpack_fail
    ld a,(_restore_wire+32)
    ld c,a
    rlca
    jr c,restore_unpack_fail
    ld a,c
    and 1
    ld bc,64
    add hl,bc                   ; HL = &snap->side; Z still holds side == 0
    ld (hl),a
    ld a,e                      ; white to move: the idle black king
    ld c,0
    jr z,restore_unpack_attack
    ld a,d
    ld c,0x20
restore_unpack_attack:
    pop de
    push de
    push hl
    call _restore_square_attacked
    pop hl
    jr c,restore_unpack_fail    ; the side not to move is in check (X-05)
    ld a,(_restore_wire+32)
    ld b,a
    rrca
    rrca
    and 15
    inc hl
    ld (hl),a                   ; snap->castle
    inc hl
    ex de,hl                    ; DE = &snap->ep
    ld hl,8
    add hl,sp
    ld a,(hl)
    inc hl
    ld h,(hl)
    ld l,a                      ; HL = meta
    inc hl
    inc hl
    inc hl
    ld a,b
    rrca
    and 1
    ld (hl),a                   ; meta->host_color
    inc hl
    ld a,b
    rlca
    rlca
    and 1
    ld (hl),a                   ; meta->view_flags
    ld a,(_restore_wire+33)
    ld c,a
    inc a
    jr z,restore_unpack_ep      ; EP_NONE
    ld a,c
    and 0xf8
    bit 0,b
    jr z,restore_unpack_ep_row
    sub 0x18
restore_unpack_ep_row:
    cp 0x10                     ; row 2 with white to move, row 5 with black
    jr nz,restore_unpack_fail
restore_unpack_ep:
    ld a,c
    ld (de),a                   ; snap->ep; EP_NONE reads back as -1
    ld de,(_restore_wire+34)
    dec hl
    dec hl
    dec hl
    dec hl
    ld (hl),e
    inc hl
    ld (hl),d                   ; meta->ply
    ld a,e
    xor b
    rrca
    jr c,restore_unpack_fail    ; side != ply & 1
    inc hl
    ld a,(_restore_wire+36)
    ld (hl),a                   ; meta->flags
    inc hl
    inc hl
    inc hl
    ex de,hl
    ld hl,_restore_wire+37
    ld bc,6
    ldir                        ; meta->timers
    pop de
    pop ix
    ld l,1
    ret
; A = nibble. Returns its piece char with CF clear, or CF set for '?' and
; nibbles past the table. Preserves BC, DE and HL.
restore_unpack_piece:
    cp 14
    ccf
    ret c
    push hl
    ld hl,_restore_piece_table
    add a,l
    ld l,a
    jr nc,restore_unpack_piece_page
    inc h
restore_unpack_piece_page:
    ld a,(hl)
    pop hl
    cp '?'
    scf
    ret z
    ccf
    ret
#endasm
}
#else
/* (row, col) steps: 4 rook rays, 4 bishop rays, 8 knight jumps. */
static const int8_t restore_attack_steps[32] = {
    -1, 0, 1, 0, 0, -1, 0, 1,
    -1, -1, -1, 1, 1, -1, 1, 1,
    -2, -1, -2, 1, -1, -2, -1, 2, 1, -2, 1, 2, 2, -1, 2, 1
};

/* Local attack test: calling RULES from RESTORE would nest overlays. */
static uint8_t restore_square_attacked(const char *cells, uint8_t square,
                                       uint8_t by_black)
{
    uint8_t case_bit = by_black ? 0x20u : 0u;
    /* Bishop rays 8/10 step up a row, 12/14 down: where pawn attackers sit. */
    uint8_t pawn_ray = by_black ? 8u : 12u;
    uint8_t i;
    uint8_t first;
    int8_t dr;
    int8_t dc;
    int8_t r;
    int8_t c;
    char piece;

    for (i = 0u; i < 32u; i += 2u) {
        dr = restore_attack_steps[i];
        dc = restore_attack_steps[(uint8_t)(i + 1u)];
        r = (int8_t)(square >> 3);
        c = (int8_t)(square & 7u);
        first = 1u;
        for (;;) {
            r = (int8_t)(r + dr);
            c = (int8_t)(c + dc);
            if ((uint8_t)r >= 8u || (uint8_t)c >= 8u) {
                break;
            }
            /* Attacker pieces become upper case; '.' becomes '.' or 0x0e. */
            piece = (char)(cells[(uint8_t)((r << 3) + c)] ^ case_bit);
            if (i >= 16u) {
                if (piece == 'N') {
                    return 1u;
                }
                break;
            }
            if ((piece | 0x20) != '.') {
                if (piece == 'Q' || piece == (i < 8u ? 'R' : 'B') ||
                    (first && (piece == 'K' ||
                               (piece == 'P' &&
                                (uint8_t)(i - pawn_ray) < 4u)))) {
                    return 1u;
                }
                break;
            }
            first = 0u;
        }
    }
    return 0u;
}

static uint8_t restore_unpack_wire(spectrum_board_snapshot_t *snap,
                                   netchesszx_save_meta_t *meta)
{
    uint8_t i;
    uint8_t packed;
    uint8_t white_kings = 0u;
    uint8_t black_kings = 0u;
    uint8_t white_king_sq = 0u;
    uint8_t black_king_sq = 0u;
    uint8_t pieces = 0u;
    char piece;

    if (snap == 0 || meta == 0 || restore_wire[43] != NETCHESSZX_SAVE_WIRE_VERSION ||
        restore_crc8(restore_wire, 44u) != restore_wire[44]) {
        return 0u;
    }
    for (i = 0u; i < 6u; ++i) {
        if (restore_wire[(uint8_t)(37u + i)] > restore_timer_max[i]) {
            return 0u;
        }
    }
    for (i = 0u; i < 32u; ++i) {
        int8_t hi;
        int8_t lo;

        packed = restore_wire[i];
        hi = restore_nibble_to_piece((uint8_t)(packed >> 4));
        lo = restore_nibble_to_piece((uint8_t)(packed & 0x0fu));
        if (hi < 0 || lo < 0) {
            return 0u;
        }
        snap->cells[(uint8_t)(i * 2u)] = (char)hi;
        snap->cells[(uint8_t)(i * 2u + 1u)] = (char)lo;
    }
    for (i = 0u; i < 64u; ++i) {
        piece = snap->cells[i];
        if (piece != '.') {
            ++pieces;
        }
        if (piece == 'K') {
            ++white_kings;
            white_king_sq = i;
        } else if (piece == 'k') {
            ++black_kings;
            black_king_sq = i;
        } else if ((uint8_t)(i - 8u) >= 48u &&
                   (piece == 'P' || piece == 'p')) {
            return 0u;
        }
    }
    /* Next draws the pieces from 32 sprites. */
    if (white_kings != 1u || black_kings != 1u || pieces > 32u) {
        return 0u;
    }
    packed = restore_wire[32];
    if ((packed & 0x80u) != 0u ||
        (restore_wire[36] & (uint8_t)~NETCHESSZX_SAVE_FLAGS_MASK) != 0u) {
        return 0u;
    }
    snap->side = (uint8_t)(packed & 1u);
    /* The side not to move must not be in check (X-05). */
    if (restore_square_attacked(snap->cells,
                                snap->side ? white_king_sq : black_king_sq,
                                snap->side)) {
        return 0u;
    }
    meta->host_color = (uint8_t)((packed >> 1) & 1u);
    snap->castle = (uint8_t)((packed >> 2) & 0x0fu);
    meta->view_flags = (uint8_t)((packed >> 6) & NETCHESSZX_SAVE_VIEW_FLIPPED);
    packed = restore_wire[33];
    if (!NETCHESSZX_SAVE_EP_VALID(snap->side, packed)) {
        return 0u;
    }
    snap->ep = packed == NETCHESSZX_SAVE_EP_NONE ? -1 : (int8_t)packed;
    meta->ply = (uint16_t)restore_wire[34] | ((uint16_t)restore_wire[35] << 8);
    if (snap->side != (uint8_t)(meta->ply & 1u)) {
        return 0u;
    }
    meta->flags = restore_wire[36];
    for (i = 0u; i < 6u; ++i) {
        meta->timers[i] = restore_wire[(uint8_t)(37u + i)];
    }
    return 1u;
}
#endif
#endif
