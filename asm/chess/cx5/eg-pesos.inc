; Pesos de alfil y caballo contra rey: ocho distancias de rey al rey solo y cuatro distancias al borde.
; En la primera fila la distancia es |fila - columna|. Afinados en un PC simulando esta misma busqueda.
eg_tabs:
    defb 12,12,29,44,52,73,97,110,17,3,-28,-30   ; rey solo
    defb 0,-10,9,9,-3,-10,-10,0,2,2,-8,8   ; alfil
    defb 0,4,0,2,-15,-9,-10,-12,-9,-3,-3,1   ; caballo
    defb 0,0,-1,-18,-35,-32,-25,-41,2,2,6,-1   ; rey
ASSERT (eg_tabs & 255) <= 208
EG_BASE EQU 93
ASSERT ((eg_slot - 1) ^ (eg_slot + 4)) < 256 && (eg_slot & 255) > 0 && (eg_slot & 255) < 252
