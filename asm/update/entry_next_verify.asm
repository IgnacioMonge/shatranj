; Next cold updater Page 80 jump table at fixed offset 0 (0x6000).
SECTION code_user
PUBLIC update_next_verify_org
EXTERN _upd_next_verify_and_install

update_next_verify_org:
    jp _upd_next_verify_and_install
