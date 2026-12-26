; SpectraNext THINK image in borrowed cartridge Page 4 at 0x1000..0x1fff.
; Executed via computer_gate (Page 0 at 0x2000, Page 4 at 0x1000, DI, IM 1).
; CX5 engine entries switch to Page 1 (0x1000) and IM 2 (I = spxn_vectors, vectors at
; 0xAB00 -> 0x6E09) via resident unpaged spxn_call / spxn_resume.
INCLUDE "asm/spectrum/computer_spxn_stage.inc"
INCLUDE "cx5_spxn.inc"
INCLUDE "spxn_think_defs.asm"

NETCHESSZX_CHESS_BOARD EQU 0x5f60
spxn_isr_plain EQU computer_stage + computer_isr_plain_at

ASSERT computer_think_vars = spxn_think_vars
think_vector    EQU spxn_think_vars
think_game_sp   EQU think_vector + 2
think_engine_sp EQU think_game_sp + 2
think_regs      EQU think_engine_sp + 2
think_regs_end  EQU think_regs + 20
think_stack     EQU think_regs_end
think_stack_end EQU think_stack + 12
ASSERT think_stack_end = spxn_win_a

ORG 0x1000

think_entry:
    jp load
    jp search
    jp slice
    jp turn
    jp reply
    jp cancel
    jp warm

load:
    call load_head
    ret nz
    call spxn_stage_relac
load_reset:
    ld a, 3
    ld (0x2008), a
    call spxn_call
    xor a
    ld (0x2008), a
    call book_init
    ld l, 1
    ret

warm:
    call load_head
    ret nz
    jr load_reset

load_head:
    ld hl, (0x2003)
    ld de, 0x4543                       ; "CE", interface version 2
    or a
    sbc hl, de
    ld l, 0
    ret nz
    ld a, (0x2005)
    cp 2
    ret nz
    ld hl, spxn_isr_plain
    ld (think_vector), hl
    call cancel
    xor a
    ret

defc THINK_SPXN = 1
INCLUDE "asm/spectrum/think_core.inc"

finish:
    ld hl, spxn_isr_plain
    jp spxn_resume

INCLUDE "asm/spectrum/think_ring.inc"

INCLUDE "asm/spectrum/computer_level.inc"

think_ring: DEFS COMPUTER_RING_LEN
book_valid: DEFB 0
book_tag:   DEFS 3
think_vars_end:
ASSERT think_vars_end <= 0x13e0

INCLUDE "asm/spectrum/computer_book.inc"

BOOK_DATA:
    INCBIN "opening_book.bin"

; Move stowed relac.inc from Engine Page 1 dead WORK/ARENA zeros (0x2000)
; to the reserved non-borrowed OVL page tail (0x26AC..0x2FFF) before
; cpu_start clears WORK/ARENA, and patch Page A immediates in XBASE.
; Page B is Engine Page 0 at entry and after each POPPAGEB (0x3E8A).
spxn_stage_relac:
    ld a, (_spxn_overlay_page_table + 1)
    ld (spxn_relac_p1), a
    ld (spxn_win_a), a
    call 0x3e87
    ld hl, 0x2000
    ld de, 0xe500
    ld bc, spxn_relac_size
    ldir
    call 0x3e8a
    ld a, (spxn_relac_page_slot)
    ld (spxn_relac_page), a
    call 0x3e87
    ld hl, 0xe500
    ld de, 0x1000 + spxn_relac_at
    ld bc, spxn_relac_size
    ldir
    call 0x3e8a
    ret

think_spxn_end:
ASSERT (think_spxn_end - think_entry) <= 4096
