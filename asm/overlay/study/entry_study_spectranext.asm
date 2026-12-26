SECTION code_user
EXTERN _study_step_ovl, _study_install_ovl, _computer_install_ovl

    DEFB 3
    DW _study_step_ovl
    DW _study_install_ovl
    DW _computer_install_ovl
