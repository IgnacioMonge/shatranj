SECTION code_user
PUBLIC _review_pgn_step_ovl_entry
EXTERN _review_pgn_step_ovl

    DEFB 1
    DW _review_pgn_step_ovl_entry

DEFC _review_pgn_step_ovl_entry = _review_pgn_step_ovl
