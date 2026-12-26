; Classic divMMC bank 13 opening book lookup and state at 0x3100..0x3411.
; Loaded once with the 2048-byte opening book (0x2900..0x30FF) from SHATRANJ.DAT
; during _computer_load. Entry points at fixed offsets 0x3100 and 0x3103.
INCLUDE "classic_think_defs.asm"
INCLUDE "asm/esxdos/classic_dat.inc"

BOOK_DATA       EQU 0x2900
BOOK_CODE_ORG   EQU 0x3100

ORG BOOK_CODE_ORG

book_classic_entry:
    jp book_init                        ; 0x3100
    jp book_probe                       ; 0x3103

INCLUDE "asm/spectrum/computer_book.inc"

book_valid: DEFB 0
book_tag:   DEFS 3

book_classic_end:
ASSERT book_classic_end - book_classic_entry = classic_book_code_size
