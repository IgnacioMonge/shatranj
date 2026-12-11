SECTION code_user

; SpectraNext LINK: sets the DIRECT link up (TCP listen, connect and accept,
; MATCH lobby and picker) from direct_ovl.c built with -DDIRECT_OVL_LINK.
; The entry ids are SPECTRUM_OVL_DIRECT_LISTEN..MATCH_SETUP; the data phase
; stays in DIRECT (entry_direct_spectranext.asm).
EXTERN _direct_listen_ovl
EXTERN _direct_connect_ovl
EXTERN _direct_wait_pc_connect_ovl
EXTERN _direct_match_setup_ovl

    DEFB 4
    DW _direct_listen_ovl
    DW _direct_connect_ovl
    DW _direct_wait_pc_connect_ovl
    DW _direct_match_setup_ovl
