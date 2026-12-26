SECTION code_user

PUBLIC _saveload_load_nczs_ovl_entry
PUBLIC _saveload_save_nczs_ovl_entry
PUBLIC _saveload_erase_nczs_ovl_entry
PUBLIC _saveload_journal_append_ovl_entry
PUBLIC _saveload_stage_ovl_entry

EXTERN _saveload_journal_append_ovl
IFNDEF ATLAS_JOURNAL
EXTERN _saveload_load_nczs_ovl
EXTERN _saveload_save_nczs_ovl
EXTERN _saveload_erase_nczs_ovl
EXTERN _saveload_stage_ovl
ENDIF

    DEFB 5
    DW _saveload_load_nczs_ovl_entry
    DW _saveload_save_nczs_ovl_entry
    DW _saveload_erase_nczs_ovl_entry
    DW _saveload_stage_ovl_entry
    DW _saveload_journal_append_ovl_entry

IFDEF ATLAS_JOURNAL
; Classic: saveload.c sends the file operations to JOURNAL under the same
; numbers; here they only fail.
INCLUDE "asm/app/overlay_layout.inc"
_saveload_load_nczs_ovl:
_saveload_save_nczs_ovl:
_saveload_erase_nczs_ovl:
_saveload_stage_ovl:
    ld a, 2
    ld (OVL_CONTEXT + 4), a
    ld hl, 0
    ret
ENDIF

DEFC _saveload_load_nczs_ovl_entry = _saveload_load_nczs_ovl

DEFC _saveload_save_nczs_ovl_entry = _saveload_save_nczs_ovl

DEFC _saveload_erase_nczs_ovl_entry = _saveload_erase_nczs_ovl

DEFC _saveload_journal_append_ovl_entry = _saveload_journal_append_ovl
DEFC _saveload_stage_ovl_entry = _saveload_stage_ovl
