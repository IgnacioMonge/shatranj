SECTION code_user

EXTERN _pgn_parse_san_ovl
PUBLIC _pgn_parse_san_ovl_entry

    DEFB 1
    DW _pgn_parse_san_ovl_entry

DEFC _pgn_parse_san_ovl_entry = _pgn_parse_san_ovl
