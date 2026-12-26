; JOURNAL overlay (Classic): LOAD, SAVE, ERASE and STAGE over the shared
; codec (asm/overlay/journal/stj_codec.asm), under SAVELOAD's entry numbers.
; The persist append is SAVELOAD entry 4. State contract and bit layout:
; asm/spectrum/journal.asm.

SECTION code_user

PUBLIC _journal_load_ovl_entry
PUBLIC _journal_save_ovl_entry
PUBLIC _journal_erase_ovl_entry
PUBLIC _journal_stage_ovl_entry

    DEFB 4
    DW _journal_load_ovl_entry
    DW _journal_save_ovl_entry
    DW _journal_erase_ovl_entry
    DW _journal_stage_ovl_entry

INCLUDE "asm/app/overlay_layout.inc"
NETCHESSZX_OVERLAY_CONTEXT EQU OVL_CONTEXT

IFNDEF ATLAS_JOURNAL

_journal_load_ovl_entry:
_journal_save_ovl_entry:
_journal_erase_ovl_entry:
_journal_stage_ovl_entry:
    ld a, 2
    ld (NETCHESSZX_OVERLAY_CONTEXT + 4), a
    ld hl, 0
    ret

ELSE

EXTERN _stj_load_ovl
EXTERN _stj_save_ovl
EXTERN _saveload_erase_nczs_ovl
EXTERN _stj_stage_ovl

DEFC _journal_load_ovl_entry = _stj_load_ovl
DEFC _journal_save_ovl_entry = _stj_save_ovl
DEFC _journal_erase_ovl_entry = _saveload_erase_nczs_ovl
DEFC _journal_stage_ovl_entry = _stj_stage_ovl

ENDIF
