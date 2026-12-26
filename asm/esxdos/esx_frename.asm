; HL = source, esx_buf = destination. esx_result = 1 success, 0 failure.
; Both paths must survive esxDOS mapping MMU1 to ROM on Next.
SECTION code_user
PUBLIC _esx_frename
EXTERN _esx_buf, _esx_result
IFDEF NETCHESSZX_NEXT_BANKING
INCLUDE "asm/next/extension_bank_layout.asm"
DEFC ESX_DRIVE = '$'
ELSE
DEFC ESX_DRIVE = '*'
ENDIF
_esx_frename:
    push iy
    push ix
    push hl
    pop ix
    ld de, (_esx_buf)
    ld a, ESX_DRIVE
IFDEF NETCHESSZX_NEXT_BANKING
    DEFB 0xed, 0x91, 0x51, 0xff
ENDIF
    rst 8
    defb 0xb0
IFDEF NETCHESSZX_NEXT_BANKING
    DEFB 0xed, 0x91, 0x51, next_extension_page
ENDIF
    sbc a, a
    inc a
    ld l, a
    ld h, 0
    ld (_esx_result), hl
    pop ix
    pop iy
    ret
