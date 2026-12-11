; uint8_t netchesszx_asm_direct_parse_role_owner(const char *owner,
;                                               uint8_t *white_owner)
; HOST -> 0, GUEST -> 1 in *white_owner; L = 1 on a match.
_netchesszx_asm_direct_parse_role_owner:
    call netchesszx_load_stack_args2
    ld hl, 0
    ld a, d                             ; null owner: missing prefix
    or e
    ret z

    ld a, (de)
    cp 'H'
    jr nz, dpro_guest
    inc de
    ld a, (de)
    cp 'O'
    ret nz
    jr dpro_st_tail

dpro_guest:
    cp 'G'
    ret nz
    inc de
    ld a, (de)
    cp 'U'
    ret nz
    inc de
    ld a, (de)
    cp 'E'
    ret nz
    inc h
dpro_st_tail:
    inc de
    ld a, (de)
    cp 'S'
    ret nz
    inc de
    ld a, (de)
    cp 'T'
    ret nz
    inc de
    ld a, (de)
    or a
    ret nz
    ld a, h
    ld (bc), a
    inc l
    ret
