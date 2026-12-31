; Next cold updater Page 78 jump table at fixed offset 0 (0x6000).
SECTION code_user
PUBLIC update_next_fetch_org
EXTERN _upd_next_fetch_common
EXTERN _upd_next_download_file
EXTERN _upd_fetch_install_flag

update_next_fetch_org:
    jp unf_boot
    jp _upd_next_download_file
    jp unf_install

unf_boot:
    xor a
    jr unf_go
unf_install:
    ld a, 1
unf_go:
    ld (_upd_fetch_install_flag), a
    jp _upd_next_fetch_common
