; Next cold updater Page 79 jump table at fixed offset 0 (0x6000).
; Calling convention: DE = raw_buf, HL = len -> L = result.
SECTION code_user
PUBLIC update_next_check_org
EXTERN _upd_next_check_boot
EXTERN _upd_auto_is_off
EXTERN _upd_next_parse_install
EXTERN _upd_confirm_yn

update_next_check_org:
    jp upd_chk_boot_trampoline
    jp _upd_auto_is_off
    jp upd_chk_parse_trampoline
    jp _upd_confirm_yn

upd_chk_boot_trampoline:
    push hl
    push de
    call _upd_next_check_boot
    pop de
    pop bc
    ret

upd_chk_parse_trampoline:
    push hl
    push de
    call _upd_next_parse_install
    pop de
    pop bc
    ret
