SECTION code_user
PUBLIC _review_io_ovl_entry
EXTERN _review_io_ovl

    DEFB 1
    DW _review_io_ovl_entry

DEFC _review_io_ovl_entry = _review_io_ovl
