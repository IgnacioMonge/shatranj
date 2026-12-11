defc ESX_FILEUI = 1
INCLUDE "asm/esxdos/esx_fileio_spectalk.asm"

; Review favourites are separate empty .PGF/.STF files. No game is rewritten.
PUBLIC _esx_fopen, _esx_fcreate, _esx_funlink, _esx_fread
_esx_fopen:
    ld b,1
    jr fileui_open
_esx_fcreate:
    ld b,6             ; create-new, never truncate a name collision
fileui_open:
    push iy
    push ix
    push hl
    pop ix
    ld a,'*'
IFDEF NETCHESSZX_NEXT_BANKING
    DEFB 0xed, 0x91, 0x51, 0xff
ENDIF
    rst 8
    defb 0x9a
IFDEF NETCHESSZX_NEXT_BANKING
    DEFB 0xed, 0x91, 0x51, next_extension_page
ENDIF
    ld l,a
    jr nc,esx_open_ok
    xor a
    ld (_esx_handle),a
    jr esx_pop_ix_iy_ret
_esx_funlink:
    push iy
    push ix
    push hl
    pop ix
    ld a,'*'
IFDEF NETCHESSZX_NEXT_BANKING
    DEFB 0xed, 0x91, 0x51, 0xff
ENDIF
    rst 8
    defb 0xad
IFDEF NETCHESSZX_NEXT_BANKING
    DEFB 0xed, 0x91, 0x51, next_extension_page
ENDIF
    sbc a,a
    inc a
    ld c,a
    ld b,0
    jr esx_io_ok

; Probe one byte: 0 means an empty marker, 1 means a foreign file,
; 0xffff means I/O failure. Shared directory epilogue keeps IX/IY intact.
_esx_fread:
    push iy
    push ix
    ld a,(_esx_handle)
    dec a
    ld ix,(_esx_buf)
    ld bc,1
IFDEF NETCHESSZX_NEXT_BANKING
    DEFB 0xed, 0x91, 0x51, 0xff
ENDIF
    rst 8
    defb 0x9d
IFDEF NETCHESSZX_NEXT_BANKING
    DEFB 0xed, 0x91, 0x51, next_extension_page
ENDIF
    jr c,esx_rd_none
    jr esx_io_ok
