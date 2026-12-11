SECTION code_user

EXTERN _restore_build_frame_ovl
EXTERN _restore_decode_ovl

EXTERN _review_info_ovl

    DEFB 3
    DW _restore_build_frame_ovl_entry
    DW _restore_decode_ovl_entry
    DW _review_info_ovl

DEFC _restore_build_frame_ovl_entry = _restore_build_frame_ovl

DEFC _restore_decode_ovl_entry = _restore_decode_ovl
