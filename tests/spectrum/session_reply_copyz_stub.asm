; asm/spectrum/text.asm reuses this resident loop from shrink_kernels.asm. Vectors
; that link text.asm without the kernels take this copy.
SECTION code_user
PUBLIC session_reply_copyz
session_reply_copyz:
    ld a, (bc)
    inc bc
    ld (de), a
    inc de
    or a
    jr nz, session_reply_copyz
    ret
