ck_jump:
    ld (ix+S_CHECK),1            ; preserve Z, cn_all increments this to two
    ret
IF P_FTRY && P_FTRY2
ct_discard_exx:
    exx
    jp ct_discard
ENDIF
