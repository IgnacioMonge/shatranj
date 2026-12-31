; Classic cold updater entry at fixed offset 0 (0x9000).
; L = mode: 0 = boot check, non-zero = install.
SECTION code_user
PUBLIC update_classic_org
EXTERN _spectrum_update_classic_boot
EXTERN _spectrum_update_classic_install

update_classic_org:
    ld a, l
    or a
    jp z, _spectrum_update_classic_boot
    jp _spectrum_update_classic_install
