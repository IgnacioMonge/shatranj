cpu_gain:
    call cpu_worth
    add a,e
    ld e,a
    ret nc
    inc d
    ret
