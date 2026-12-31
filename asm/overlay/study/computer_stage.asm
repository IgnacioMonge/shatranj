; SpectraNext: the boot has STUDY copy the CX5 bridge over the loader that
; filled the cartridge pages, and stages the one-shot CX1.2 boot probe into
; the dead TT top (0xF400) for main() to call after CONFIG loads.
SECTION code_user
PUBLIC _computer_install_ovl

INCLUDE "asm/spectrum/computer_spxn_stage.inc"

_computer_install_ovl:
    ld hl, computer_image
    ld de, computer_stage
    ld bc, computer_image_end - computer_image
    ldir
    ld hl, computer_probe_image
    ld de, computer_probe_stage
    ld bc, computer_probe_image_end - computer_probe_image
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
ASSERT computer_reserve_dyn = computer_stage + computer_reserve_dyn_at
ASSERT spxn_im2_entry = computer_stage + computer_im2_entry_at
ASSERT computer_stage_used <= computer_stage_end

computer_probe_image:
defc COMPUTER_STAGE_PROBE = 1
PHASE computer_probe_stage
INCLUDE "asm/spectrum/computer_spxn_run.inc"
computer_probe_used:
DEPHASE
computer_probe_image_end:
ASSERT computer_probe_net_entry = computer_probe_stage
ASSERT computer_probe_used <= 0xf500
