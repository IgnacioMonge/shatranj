; A checked child only needs to stop one known attacker here. cpu_try
; still verifies every survivor against all attacks, including double check.
ck_slider:
    call ck_ray
    ret nz
    ld a,e
    add a,a
    ld (ix+S_CHECK),a             ; cn_all adds one to the doubled signed step
    xor a
    ret
