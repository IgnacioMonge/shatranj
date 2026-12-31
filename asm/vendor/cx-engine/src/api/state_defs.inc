; IX is one ply. The child follows it, so make never overwrites the parent.
IF P_NNC
FRAME       EQU 54
S_EVAL      EQU 52               ; nota estatica corregida por la red (nnc.inc); la escribe cn_static
ELSE
FRAME       EQU 52
S_EVAL      EQU S_VALUE          ; la nota estatica es la de las tablas
ENDIF
S_COLOR     EQU 0
S_KING      EQU 1
S_THEIR     EQU 2
S_CASTLE    EQU 3
S_EP        EQU 4
S_PLY       EQU 5
S_VALUE     EQU 6
S_LO        EQU 8
S_HI        EQU 10
S_CHECK     EQU 12               ; 0 safe, 1 full scan, 2 leaper, 1+2*step slider
S_LEGAL     EQU 13
S_LEFT      EQU 14
S_FROM      EQU 15
S_MAN       EQU 16
S_TO        EQU 17
S_PUT       EQU 18
S_TAKEN     EQU 19
S_FIRST     EQU 20
S_PASS      EQU 22
S_ROOK      EQU 23
S_EXTRA     EQU 24
S_PASSMAN   EQU 25
S_QUIET     EQU 26
S_PUSH      EQU 27
S_SLOT      EQU 28
S_LIMIT     EQU 29
S_CASTLED   EQU 30
S_KEY       EQU 31
S_BEST      EQU 32
S_KILLER    EQU 34
S_FLAGS     EQU 36
S_MCODE     EQU 37
S_RATING    EQU 38
S_CUT       EQU 39
S_STAGE     EQU 40               ; bit 0 jugada de tabla probada, bit 1 killer probada, bit 7 tranquilas sin generar
S_HMOVE     EQU 41               ; jugada de tabla probada antes de generar (codigo, destino)
S_ZK        EQU 43               ; clave de posicion de 32 bits
S_BM        EQU 47               ; ultima jugada que subio alfa (codigo, destino)
S_DEP       EQU 50               ; cx_dep al entrar en el nodo
S_SPEC      EQU 51               ; no cero: enroque o captura al paso. Si es cero, S_PASS y S_ROOK no valen
ROOT        EQU XRAM
IFNDEF STACK_TOP
STACK_TOP   EQU WORK + 0x3e0
ENDIF
BH          EQU WORK / 256
IFNDEF MAX_PLY
MAX_PLY     EQU 13
ENDIF
HASH        EQU ARENA
HISTORY     EQU ARENA + 512
MOVES       EQU ARENA + 768
IFNDEF MOVES_LIMIT
LIMIT       EQU ARENA + 1920
ELSE
LIMIT       EQU MOVES_LIMIT
ENDIF
ASSERT (LIMIT & 255) >= 2         ; cg_bound compara LIMIT-2..LIMIT dentro de una sola pagina
cx_previous EQU ROOT + (MAX_PLY+1)*FRAME
cx_streak   EQU cx_previous+2
IFNDEF TT_PAGE                   ; con la tabla paginada, el resto de esa RAM queda libre
ASSERT cx_streak+1 <= XRAM + 0x300
ELSE
IF ARENA >= XRAM
ASSERT cx_streak+1 <= ARENA
ENDIF
ENDIF
ASSERT (ARENA & 255) == 0 && (RMARK & 255) == 0 && (MARK & 255) == 0 && (TT & 255) == 0
ASSERT (EV_W & 63) == 0 && (EV_B1 & 63) == 0 && (EV_B2 & 63) == 0
