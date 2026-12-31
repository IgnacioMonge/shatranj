; Compact Z80 ASM manifest parser & version comparator matching
; src/common/update/update_manifest.c byte-for-byte.
; Zero static RAM / zero BSS; preserves IX and IY across all entry points.
; Calling convention: SDCC -clib=sdcc_iy -compiler=sdcc -Cs--no-reg-params.

SECTION code_user

PUBLIC _shatranj_version_parse
PUBLIC _shatranj_version_is_newer
PUBLIC _shatranj_update_manifest_parse

; Carry set iff '0' <= A <= '9'. Preserves A, BC, DE, HL.
um_is_digit:
    cp '0'
    ccf
    ret nc
    cp '9' + 1
    ret

; Carry set iff A is ASCII alphanumeric ('0'-'9', 'A'-'Z', 'a'-'z'). Preserves BC, DE, HL.
um_is_alnum:
    call um_is_digit
    ret c
    or 0x20
    cp 'a'
    ccf
    ret nc
    cp 'z' + 1
    ret

; Parse decimal uint16 at HL -> CF=1, DE=val, HL=next (rejects leading zero & >65535).
um_parse_u16:
    ld a, (hl)
    call um_is_digit
    ret nc
    cp '0'
    jr nz, upu_nonzero
    inc hl
    ld a, (hl)
    ld de, 0
    call um_is_digit
    ccf
    ret
upu_nonzero:
    ld de, 0
upu_loop:
    ld a, (hl)
    call um_is_digit
    jr nc, upu_ok
    sub '0'
    ld c, a
    ld a, d
    cp 0x19                             ; 6553 >> 8
    jr c, upu_mul
    ret nz
    ld a, e
    cp 0x99                             ; 6553 & 0xFF
    jr c, upu_mul
    ret nz
    ld a, c
    cp 6                                ; allow d <= 5 when DE == 6553
    ret nc
upu_mul:
    push hl
    ld h, d
    ld l, e
    add hl, hl                          ; 2x
    add hl, hl                          ; 4x
    add hl, de                          ; 5x
    add hl, hl                          ; 10x
    ld b, 0
    add hl, bc                          ; 10x + d
    ex de, hl
    pop hl
    inc hl
    jr upu_loop
upu_ok:
    scf
    ret

; Internal: parse version string HL into 7-byte struct DE.
; Does not modify *DE on failure (CF=0). Preserves IX and IY.
um_ver_parse_hl_de:
    ld a, h
    or l
    ret z
    ld a, d
    or e
    ret z
    push de                             ; save out
    call um_parse_u16
    jr nc, uvp_fail0
    push de                             ; save major
    ld a, (hl)
    cp '.'
    jr nz, uvp_fail1
    inc hl
    call um_parse_u16
    jr nc, uvp_fail1
    push de                             ; save minor
    ld de, 0                            ; default patch = 0
    ld a, (hl)
    cp '.'
    jr nz, uvp_chk_tail
    inc hl
    call um_parse_u16
    jr nc, uvp_fail2
uvp_chk_tail:
    push de                             ; save patch
    ld c, 0                             ; is_dev = 0
    ld a, (hl)
    or a
    jr z, uvp_write
    ld de, um_str_dash_dev
    ld b, 4
uvp_dev_pfx:
    ld a, (de)
    cp (hl)
    jr nz, uvp_fail3
    inc hl
    inc de
    djnz uvp_dev_pfx
    ld a, (hl)
    call um_is_alnum
    jr nc, uvp_fail3
uvp_dev_loop:
    inc hl
    ld a, (hl)
    or a
    jr z, uvp_dev_ok
    call um_is_alnum
    jr nc, uvp_fail3
    jr uvp_dev_loop
uvp_dev_ok:
    ld c, 1
uvp_write:
    ; Stack: [patch][minor][major][out]. C = is_dev.
    ld hl, 6
    add hl, sp
    ld e, (hl)
    inc hl
    ld d, (hl)
    ex de, hl
    ld de, 6
    add hl, de                          ; HL = out + 6
    ld (hl), c                          ; out->is_dev
    dec hl
    ld b, 3
uvp_wr_u16:
    pop de
    ld (hl), d
    dec hl
    ld (hl), e
    dec hl
    djnz uvp_wr_u16
    pop de                              ; discard saved out
    scf
    ret
uvp_fail3:
    pop de
uvp_fail2:
    pop de
uvp_fail1:
    pop de
uvp_fail0:
    pop de
    or a                                ; CF=0
    ret

; uint8_t shatranj_version_parse(const char *text, shatranj_version_t *out)
; Stack: (SP+2..3)=text, (SP+4..5)=out
_shatranj_version_parse:
    pop bc
    pop hl
    pop de
    push de
    push hl
    push bc
    call um_ver_parse_hl_de
    ld hl, 0
    ret nc
    inc l
    ret

; uint8_t shatranj_version_is_newer(const char *current_ver, const char *remote_ver)
; Frame: IX+0..6=cur, IX+7..13=rem, IX+14..15=saved IX, IX+16..17=ret,
;        IX+18..19=current_ver, IX+20..21=remote_ver.
_shatranj_version_is_newer:
    push ix
    ld hl, -14
    add hl, sp
    ld sp, hl
    push hl
    pop ix

    ld l, (ix + 18)
    ld h, (ix + 19)
    push ix
    pop de
    call um_ver_parse_hl_de
    jr nc, uvin_ret0

    push ix
    pop hl
    ld de, 7
    add hl, de
    ex de, hl
    ld l, (ix + 20)
    ld h, (ix + 21)
    call um_ver_parse_hl_de
    jr nc, uvin_ret0

    ld a, (ix + 13)                     ; rem.is_dev
    or a
    jr nz, uvin_ret0

    ld b, 3
uvin_cmp:
    ld l, (ix + 7)
    ld h, (ix + 8)
    ld e, (ix + 0)
    ld d, (ix + 1)
    or a
    sbc hl, de
    jr c, uvin_ret0
    jr nz, uvin_ret1
    inc ix
    inc ix
    djnz uvin_cmp
    ld l, (ix + 0)                      ; all equal -> cur.is_dev (IX+6 originally)
    jr uvin_done
uvin_ret0:
    ld l, 0
    jr uvin_done
uvin_ret1:
    ld l, 1
uvin_done:
    ld h, 0
    ex de, hl
    ld hl, 14
    add hl, sp
    ld sp, hl
    pop ix
    ex de, hl
    ret

; Zero 164-byte shatranj_update_manifest_t at HL. Clobbers AF, BC, DE, HL.
um_zero_out:
    ld d, h
    ld e, l
    inc de
    ld (hl), 0
    ld bc, 163
    ldir
    ret

; Read non-empty line <= 96 chars from IX+0..1 (cur_ptr) / IX+2..3 (rem_len).
; Rejects NUL bytes, lone CR, empty lines, >96 chars.
; Output on CF=1: HL=line_ptr (IX+4..5), B=C=line_len (IX+6); cur_ptr/rem_len advanced.
um_read_line:
    ld l, (ix + 0)
    ld h, (ix + 1)
    ld e, (ix + 2)
    ld d, (ix + 3)
    ld (ix + 4), l
    ld (ix + 5), h
    ld a, d
    or e
    ret z                               ; CF=0: EOF
    ld c, 0
url_scan:
    ld a, (hl)
    or a
    ret z                               ; CF=0: embedded NUL
    cp 10                               ; '\n'
    jr z, url_lf
    cp 13                               ; '\r'
    jr z, url_cr
    inc hl
    dec de
    inc c
    ld a, c
    cp 97                               ; max 96 chars
    jr nc, url_fail
    ld a, d
    or e
    jr nz, url_scan
    jr url_eol
url_cr:
    dec de
    ld a, d
    or e
    ret z                               ; CF=0: CR at EOF
    inc hl
    ld a, (hl)
    cp 10
    jr nz, url_fail
url_lf:
    inc hl
    dec de
url_eol:
    ld a, c
    or a
    ret z                               ; CF=0: empty line
    ld (ix + 0), l
    ld (ix + 1), h
    ld (ix + 2), e
    ld (ix + 3), d
    ld (ix + 6), c
    ld l, (ix + 4)
    ld h, (ix + 5)
    ld b, c
    scf
    ret
url_fail:
    or a
    ret

; Match 12-char filename HL against allowlist for target A (0 Classic, 1 Next).
; Returns A = bitmask (1/2/4) or 0 if disallowed.
um_file_mask:
    push af
    ld de, um_str_shatranj_dot
    ld b, 9
ufm_pfx:
    ld a, (de)
    cp (hl)
    jr nz, ufm_no_pop
    inc hl
    inc de
    djnz ufm_pfx
    pop af
    ld de, um_str_tap
    or a
    jr z, ufm_ext
    ld de, um_str_nex
ufm_ext:
    ld b, 3
ufm_ext_loop:
    ld a, (de)
    cp (hl)
    jr nz, ufm_zero
    inc de
    inc hl
    djnz ufm_ext_loop
    ld a, 1
    ret
ufm_no_pop:
    pop af
ufm_zero:
    xor a
    ret

; Read lowercase hex nibble at (HL) -> CF=1, A=0..15 or CF=0. Preserves BC, DE, HL.
um_hex_nibble:
    ld a, (hl)
    call um_is_digit
    jr nc, uhn_alpha
    sub '0'
    scf
    ret
uhn_alpha:
    cp 'a'
    ccf
    ret nc
    cp 'f' + 1
    ret nc
    sub 'a' - 10
    scf
    ret

; uint8_t shatranj_update_manifest_parse(const char *buf, uint16_t len,
;                                        uint8_t target,
;                                        shatranj_update_manifest_t *out)
; Entry stack: (SP+2..3)=buf, (SP+4..5)=len, (SP+6)=target (1 B), (SP+7..8)=out.
; Frame (after -20):
;   IX+0..1=cur_ptr, IX+2..3=rem_len, IX+4..5=line_ptr, IX+6=line_len/rem_chars
;   IX+7=expected_count, IX+8=expected_mask, IX+9=seen_mask, IX+10..11=cur_file_ptr
;   IX+12..18=ver_tmp (reused as IX+12=digits, IX+13=size_hi during F lines)
;   IX+19=file_rem, IX+20..21=saved_ix, IX+22..23=ret
;   IX+24..25=buf, IX+26..27=len, IX+28=target, IX+29..30=out
_shatranj_update_manifest_parse:
    push ix
    ld ix, 0
    add ix, sp
    ld l, (ix + 9)
    ld h, (ix + 10)
    ld a, h
    or l
    jr nz, ump_has_out
    pop ix
    ret                                 ; HL=0

ump_has_out:
    call um_zero_out
    ld hl, -20
    add hl, sp
    ld sp, hl
    push hl
    pop ix

    ; Check buf != 0, 1 <= len <= 512, target in {0, 1}
    ld l, (ix + 24)
    ld h, (ix + 25)
    ld a, h
    or l
    jp z, ump_fail
    ld (ix + 0), l
    ld (ix + 1), h

    ld l, (ix + 26)
    ld h, (ix + 27)
    ld a, h
    or l
    jp z, ump_fail
    ld (ix + 2), l
    ld (ix + 3), h
    dec hl
    ld a, h
    cp 2
    jp nc, ump_fail                     ; len > 512

    ld a, (ix + 28)
    or a
    jr nz, ump_chk_next
    ld (ix + 7), 1                      ; Classic: 1 file (single SHATRANJ.tap), mask 1
    ld (ix + 8), 1
    jr ump_init_ok
ump_chk_next:
    dec a
    jp nz, ump_fail
    ld (ix + 7), 1                      ; Next: 1 file, mask 1
    ld (ix + 8), 1
ump_init_ok:
    ld (ix + 9), 0                      ; seen_mask = 0
    ld l, (ix + 29)
    ld h, (ix + 30)
    ld de, 17
    add hl, de
    ld (ix + 10), l                     ; cur_file_ptr = out + 17
    ld (ix + 11), h

    ; Line 1: exact "SHATRANJ-UPD 1"
    call um_read_line
    jp nc, ump_fail
    ld a, b
    cp 14
    jp nz, ump_fail
    ld de, um_str_magic
ump_cmp_magic:
    ld a, (de)
    cp (hl)
    jp nz, ump_fail
    inc de
    inc hl
    djnz ump_cmp_magic

    ; Line 2: "V <version>", 5 <= line_len <= 17
    call um_read_line
    jp nc, ump_fail
    ld a, b
    cp 5
    jp c, ump_fail
    cp 18
    jp nc, ump_fail
    ld a, (hl)
    cp 'V'
    jp nz, ump_fail
    inc hl
    ld a, (hl)
    cp ' '
    jp nz, ump_fail
    inc hl
    ld c, b
    dec c
    dec c
    ld b, 0                             ; BC = version strlen
    ld e, (ix + 29)
    ld d, (ix + 30)                     ; DE = out->version
    push de
    ldir
    xor a
    ld (de), a                          ; NUL terminate
    pop hl                              ; HL = out->version
    push ix
    pop de
    ld bc, 12
    ex de, hl
    add hl, bc
    ex de, hl                           ; DE = IX+12 (ver_tmp), HL = out->version
    call um_ver_parse_hl_de
    jp nc, ump_fail
    ld a, (ix + 18)                     ; ver.is_dev must be 0
    or a
    jp nz, ump_fail

    ; File lines loop
    ld a, (ix + 7)
    ld (ix + 19), a
ump_file_loop:
    call um_read_line
    jp nc, ump_fail
    ld a, b
    cp 72
    jp c, ump_fail
    ld a, (hl)
    cp 'F'
    jp nz, ump_fail
    inc hl
    ld a, (hl)
    cp ' '
    jp nz, ump_fail
    inc hl
    dec b
    dec b

    ; Copy filename (1..12 bytes) up to ' ' into cur_file_ptr->name
    ld e, (ix + 10)
    ld d, (ix + 11)
    ld c, 0                             ; name_len
umf_name_loop:
    ld a, b
    or a
    jp z, ump_fail
    ld a, (hl)
    cp ' '
    jr z, umf_name_end
    ld a, c
    cp 12
    jp nc, ump_fail
    ld a, (hl)
    ld (de), a
    inc hl
    inc de
    inc c
    dec b
    jr umf_name_loop
umf_name_end:
    ld a, c
    cp 12
    jp nz, ump_fail                     ; all allowed names are exactly 12 chars
    xor a
    ld (de), a
    inc hl                              ; consume ' '
    dec b
    jp z, ump_fail

    push hl
    push bc
    ld l, (ix + 10)
    ld h, (ix + 11)
    ld a, (ix + 28)
    call um_file_mask
    pop bc
    pop hl
    or a
    jp z, ump_fail
    ld c, a
    ld a, (ix + 9)
    and c
    jp nz, ump_fail                     ; duplicate target file
    ld a, (ix + 9)
    or c
    ld (ix + 9), a

    ; Parse size: first char '1'..'9', up to 7 digits, followed by ' '
    ld a, (hl)
    cp '1'
    jp c, ump_fail
    cp '9' + 1
    jp nc, ump_fail
    ld (ix + 6), b                      ; remaining line chars
    ld (ix + 12), 0                     ; digits = 0
    ld (ix + 13), 0                     ; size bits 16..23
    ld de, 0                            ; size bits 0..15

umf_size_loop:
    ld a, (ix + 6)
    or a
    jp z, ump_fail
    ld a, (hl)
    call um_is_digit
    jr nc, umf_size_end
    inc (ix + 12)
    ld a, (ix + 12)
    cp 8
    jp nc, ump_fail
    ld a, (hl)
    sub '0'
    ld b, a                             ; B = digit
    push hl
    ld l, e
    ld h, d
    ld c, (ix + 13)                     ; C:HL = x, (ix+13):DE = x
    add hl, hl
    rl c                                ; 2x
    add hl, hl
    rl c                                ; 4x
    add hl, de
    ld a, c
    adc a, (ix + 13)
    ld c, a                             ; 5x
    add hl, hl
    rl c                                ; 10x
    ld a, c
    ld c, b
    ld b, 0
    add hl, bc
    adc a, 0
    ld (ix + 13), a
    ex de, hl                           ; (ix+13):DE = 10x + d
    pop hl
    inc hl
    dec (ix + 6)
    jr umf_size_loop

umf_size_end:
    ld a, (ix + 6)
    or a
    jp z, ump_fail
    ld a, (hl)
    cp ' '
    jp nz, ump_fail
    inc hl
    dec (ix + 6)

    ; Size bounds: Classic 1..524288 (0x080000), Next 512..1048576 (0x000200..0x100000)
    ld c, 8
    ld a, (ix + 28)
    or a
    jr z, umf_chk_max
    ld c, 0x10
    ld a, (ix + 13)
    or a
    jr nz, umf_chk_max
    ld a, d
    cp 2
    jp c, ump_fail
umf_chk_max:
    ld a, (ix + 13)
    cp c
    jr c, umf_size_ok
    jp nz, ump_fail
    ld a, d
    or e
    jp nz, ump_fail
umf_size_ok:
    ld a, (ix + 6)
    cp 64
    jp nz, ump_fail

    ; Store little-endian uint32 size at cur_file_ptr + 13..16, then decode 32-byte sha256
    push hl                             ; hex source
    ld l, (ix + 10)
    ld h, (ix + 11)
    ld bc, 13
    add hl, bc
    ld (hl), e
    inc hl
    ld (hl), d
    inc hl
    ld a, (ix + 13)
    ld (hl), a
    inc hl
    ld (hl), 0
    inc hl                              ; HL = cur_file_ptr + 17 (sha256)
    ex de, hl                           ; DE = sha256 dst
    pop hl                              ; HL = hex source

    ld b, 32
umf_hex_loop:
    call um_hex_nibble
    jp nc, ump_fail
    add a, a
    add a, a
    add a, a
    add a, a
    ld c, a
    inc hl
    call um_hex_nibble
    jp nc, ump_fail
    or c
    ld (de), a
    inc hl
    inc de
    djnz umf_hex_loop

    ; Advance cur_file_ptr += 49
    ld l, (ix + 10)
    ld h, (ix + 11)
    ld de, 49
    add hl, de
    ld (ix + 10), l
    ld (ix + 11), h

    dec (ix + 19)
    jp nz, ump_file_loop

    ; Must consume entire buffer and match all expected files
    ld a, (ix + 2)
    or (ix + 3)
    jr nz, ump_fail
    ld a, (ix + 9)
    cp (ix + 8)
    jr nz, ump_fail

    ld l, (ix + 29)
    ld h, (ix + 30)
    ld de, 16
    add hl, de
    ld a, (ix + 7)
    ld (hl), a
    ld l, 1
    jr ump_exit

ump_fail:
    ld l, (ix + 29)
    ld h, (ix + 30)
    call um_zero_out
    ld l, 0
ump_exit:
    ld h, 0
    ex de, hl
    ld hl, 20
    add hl, sp
    ld sp, hl
    pop ix
    ex de, hl
    ret

um_str_dash_dev:
    DEFM "-dev"
um_str_magic:
    DEFM "SHATRANJ-UPD 1"
um_str_shatranj_dot:
    DEFM "SHATRANJ."
um_str_tap:
    DEFM "tap"
um_str_nex:
    DEFM "nex"
