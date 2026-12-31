; Bits 1..5 are attack masks. Bits 6..7 encode steps 1, 15, 16, 17.
ck_vector:
    defb 0,48,48,48,48,48,48,48,0,0,0,0,0,0,4
    defb 106,176,234,4,0,0,0,0,0,0,0,0,0,0,0
    defb 104,4,176,4,232,0,0,0,0,0,0,0,0,0,0
    defb 104,0,0,176,0,0,232,0,0,0,0,0,0,0,0
    defb 104,0,0,0,176,0,0,0,232,0,0,0,0,0,0
    defb 104,0,0,0,0,176,0,0,0,0,232,0,0,0,0
    defb 104,0,0,0,0,0,176,0,0,0,0,0,232,0,0
    defb 104,0,0,0,0,0,0,176,0,0,0,0,0,0,232
; The last move may have attacked a piece. Order its evasions
; before reducing this ply, even if they lose square-table points.
