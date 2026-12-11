SECTION code_user
PUBLIC _study_step_ovl_entry
EXTERN _study_step_ovl

    DEFB 1
    DW _study_step_ovl_entry

DEFC _study_step_ovl_entry = _study_step_ovl
