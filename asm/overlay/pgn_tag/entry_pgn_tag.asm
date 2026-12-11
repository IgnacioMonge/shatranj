SECTION code_user

EXTERN _pgn_tag_ovl, _pgn_init_ovl, _pgn_finish_ovl
PUBLIC _pgn_tag_ovl_entry, _pgn_init_ovl_entry, _pgn_finish_ovl_entry

    DEFB 3
    DW _pgn_tag_ovl_entry
    DW _pgn_init_ovl_entry
    DW _pgn_finish_ovl_entry

DEFC _pgn_tag_ovl_entry = _pgn_tag_ovl
DEFC _pgn_init_ovl_entry = _pgn_init_ovl
DEFC _pgn_finish_ovl_entry = _pgn_finish_ovl
