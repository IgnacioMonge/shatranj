; SpectraNext: the boot has STUDY copy the CX5 bridge over the loader that
; filled the cartridge pages.
SECTION code_user
PUBLIC _computer_install_ovl

INCLUDE "asm/spectrum/computer_spxn_stage.inc"

_computer_install_ovl:
    ld hl, computer_image
    ld de, computer_stage
    ld bc, computer_image_end - computer_image
    ldir
    ld l, 1
    ret

computer_image:
PHASE computer_stage
INCLUDE "asm/spectrum/computer_spxn_run.inc"
computer_stage_used:
DEPHASE
computer_image_end:
ASSERT computer_load = computer_stage
ASSERT computer_unload = computer_stage + computer_unload_at
ASSERT spxn_isr_plain = computer_stage + computer_isr_plain_at
ASSERT spxn_think_isr = computer_stage + computer_think_isr_at
ASSERT computer_stage_used <= computer_stage_end
