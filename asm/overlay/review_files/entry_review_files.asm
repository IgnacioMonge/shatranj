SECTION code_user

; The FILE browser (src/spectrum/overlay/fileui_ovl.c) linked with
; -DFILEUI_REVIEW: Setup's read-only game list. Same entry order as FILEUI.
PUBLIC _review_files_render_ovl_entry
PUBLIC _review_files_pick_ovl_entry

EXTERN _fileui_render_ovl
EXTERN _fileui_pick_ovl

    DEFB 2
    DW _review_files_render_ovl_entry
    DW _review_files_pick_ovl_entry

DEFC _review_files_render_ovl_entry = _fileui_render_ovl

DEFC _review_files_pick_ovl_entry = _fileui_pick_ovl
