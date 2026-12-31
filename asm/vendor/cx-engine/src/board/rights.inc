; cpu_prune vive en cxext.asm (CE02-CLAUDE-X).
cpu_rights:
    sub 0x50
    cp 0x60
    ret c
    ld c,a
    and 15
    cp 4
    jr z,cr_q
    cp 8
    jr z,cr_k
    cp 11
    ret nz
    ld a,1
    jr cr_side
cr_q:
    ld a,2
    jr cr_side
cr_k:
    ld a,3
cr_side:
    bit 7,c
    jr z,cr_mask
    add a,a
    add a,a
cr_mask:
    cpl
    and b
    ld b,a
    ret
