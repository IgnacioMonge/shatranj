; Parametros de busqueda. Poda, reducciones, precios de captura y reloj salen de un ajuste
; conjunto por autojuego (docs/experiments-classic.md); el resto son los de B0.
IFNDEF P_QS
P_QS EQU 7
ENDIF
IFNDEF P_CHKEXT
P_CHKEXT EQU 0
ENDIF
IFNDEF P_RAZOR
P_RAZOR EQU 16
ENDIF
IFNDEF P_STAT1
P_STAT1 EQU 13
ENDIF
IFNDEF P_NULL
P_NULL EQU 5
ENDIF
IFNDEF P_NULLR
P_NULLR EQU 3
ENDIF
IFNDEF P_STAT_CAP
P_STAT_CAP EQU P_NULL
ENDIF
IFNDEF P_LMRFROM
P_LMRFROM EQU 7
ENDIF
IFNDEF P_LMRRATE
P_LMRRATE EQU 118
ENDIF
; Jugadas restantes a partir de las que no se reduce, y masa de piezas minima para la jugada nula.
IFNDEF P_LMRDMAX
P_LMRDMAX EQU 10
ENDIF
IFNDEF P_NULLMASS
P_NULLMASS EQU 5
ENDIF
; Solo Next: segunda reduccion desde la jugada P_LMR2M (0 = no) con P_LMR2D o mas jugadas restantes.
IFNDEF P_LMR2M
P_LMR2M EQU 0
ENDIF
IFNDEF P_LMR2D
P_LMR2D EQU 5
ENDIF
IFNDEF P_LMP1
P_LMP1 EQU 15
ENDIF
IFNDEF P_LMP2
P_LMP2 EQU 18
ENDIF
IFNDEF P_LMPRATE
P_LMPRATE EQU 145
ENDIF
IFNDEF P_ASP
P_ASP EQU 5
ENDIF
; Extracciones ordenadas por nodo antes de tomar la lista en orden de generacion (0 = siempre ordenar).
IFNDEF P_SORTMAX
P_SORTMAX EQU 0
ENDIF
; Tabla de transposicion real (0/1), numero de entradas de 8 B (potencia de 2, 64..1024),
; repeticion exacta en el arbol (0/1) y desprecio de las tablas en unidades (peon = 41).
IFNDEF P_TT
P_TT EQU 0
ENDIF
IFNDEF TT_N
TT_N EQU 256
ENDIF
IFNDEF P_REP
P_REP EQU 0
ENDIF
IFNDEF P_CONTEMPT
P_CONTEMPT EQU 0
ENDIF
P_KEYS EQU P_TT+P_REP
; Futilidad en el generador: las tranquilas cuyo hijo cortaria al entrar se guardan marcadas y,
; al extraerlas, cuentan como legales sin hacerlas. Valor = jugadas restantes maximas del nodo (0 no, 1..4).
IFNDEF P_FUT
P_FUT EQU 0
ENDIF
; Generador de evasiones: en jaque solo se guardan las jugadas que el filtro ev_try dejaria pasar.
IFNDEF P_EVA
P_EVA EQU 0
ENDIF
; Generador dedicado de evasiones + jugada de tabla previa + ct_pin de jaque unico (en XBASE).
IFNDEF P_EVA2
P_EVA2 EQU 0
ENDIF
; Generador rapido de capturas por color (modos 1 y 2) + filtro rapido para umbral >= 216 (en XBASE).
IFNDEF P_QCAP
P_QCAP EQU 0
ENDIF
; Oraculo de la futilidad: las jugadas marcadas se hacen igualmente y una prueba observa al hijo.
IFNDEF P_FUTDBG
P_FUTDBG EQU 0
ENDIF
; Con P_FUT: las jugadas que el hijo corta siempre (clase 7) no se guardan en la lista; el nodo
; solo anota que existieron (S_STAGE bit 5) y, si al final no hay ninguna legal, se repite sin futilidad.
IFNDEF P_FUTDROP
P_FUTDROP EQU 0
ENDIF
; Modo perft (cpu_mode 1), solo para las pruebas de legalidad. La version de juego no lo lleva.
IFNDEF P_PERFT
P_PERFT EQU 0
ENDIF
; CX5. Profundidad maxima en el nivel 7 (los niveles 1..6 conservan su tope) y turnos que recuerda cx_ring.
IFNDEF P_DEEP
P_DEEP EQU 9
ENDIF
IFNDEF RINGN
RINGN EQU 16
ENDIF
; Premio incremental al avanzar un peon sin rivales delante (5 y 10). Las tablas de la raiz ya valoran los pasados.
IFNDEF P_PASO
P_PASO EQU 1
ENDIF
; Precio de captura para la poda con nota estatica: ct_delta y cg_floor usan los mismos.
IFNDEF P_VP
P_VP EQU 34
ENDIF
IFNDEF P_VN
P_VN EQU 91
ENDIF
IFNDEF P_VB
P_VB EQU 102
ENDIF
IFNDEF P_VR
P_VR EQU 155
ENDIF
IFNDEF P_VQ
P_VQ EQU 247
ENDIF
; Reloj de LEVEL 5 a 9, en dieciseisavos del nivel que se restan del tope de 32 (2 niveles):
; con la misma jugada P_STREAK vueltas y sin caer la nota mas de P_DROP, parar a (32-P_STB)/16;
; si no, a (32-P_UNC)/16.
IFNDEF P_STB
P_STB EQU 25
ENDIF
IFNDEF P_UNC
P_UNC EQU 21
ENDIF
IFNDEF P_STREAK
P_STREAK EQU 5
ENDIF
IFNDEF P_DROP
P_DROP EQU 11
ENDIF
; Recortes de ciclos 0-diff (C1..C5), apagados por defecto para conservar referencia.
IFNDEF P_FTRY
P_FTRY EQU 0
ENDIF
IFNDEF P_FGEN
P_FGEN EQU 0
ENDIF
IFNDEF P_FQCAP
P_FQCAP EQU 0
ENDIF
IFNDEF P_QCHN
P_QCHN EQU 4
ENDIF
IFNDEF P_FNODE
P_FNODE EQU 0
ENDIF
IFNDEF P_FP14
P_FP14 EQU 0
ENDIF
; Ronda 2 de recortes de ciclos 0-diff (P_FTRY2), apagado por defecto.
IFNDEF P_FTRY2
P_FTRY2 EQU 0
ENDIF
; Red NNUE H=32 8-bit solo Next 2 MB (bancos 48..52), apagada por defecto.
IFNDEF P_NN32
P_NN32 EQU 0
ENDIF
IFNDEF P_NN32_MARGIN
P_NN32_MARGIN EQU 45
ENDIF
IFNDEF P_NN32_CACHE
P_NN32_CACHE EQU 0
ENDIF
; Correccion de la nota estatica en Classic: amenazas de las dos ultimas jugadas y una red en bancos de la divMMC (nnc.inc).
; Solo se corrige si la nota de las tablas queda a menos de P_NNC_HI por encima de la ventana o como mucho a P_NNC_LO por debajo.
IFNDEF P_NNC
P_NNC EQU 0
ENDIF
IFNDEF P_NNC_HI
P_NNC_HI EQU 64
ENDIF
IFNDEF P_NNC_LO
P_NNC_LO EQU 64
ENDIF
IFNDEF NNC_BANK
NNC_BANK EQU 5
ENDIF
IFNDEF NNC_WIDE
NNC_WIDE EQU 2
ENDIF
IFNDEF NNC_NETS
NNC_NETS EQU 1
ENDIF
IFNDEF NNC_CACHE
IF P_NNC && NNC_NETS == 1 && NNC_BANK + NNC_WIDE <= 9
NNC_CACHE EQU 1
ELSE
NNC_CACHE EQU 0
ENDIF
ENDIF
; Poda estatica con 2 a 4 jugadas restantes (P_STAT1 con una). Sin red, el doble de P_STAT1.
IFNDEF P_STAT2
P_STAT2 EQU 2*P_STAT1
ENDIF
; Margen de la poda por futilidad con 1 a 3 jugadas restantes.
IFNDEF P_FUT1
P_FUT1 EQU 37
ENDIF
IFNDEF P_FUT2
P_FUT2 EQU 25
ENDIF
IFNDEF P_FUT3
P_FUT3 EQU 14
ENDIF
; Reloj nominal de una jugada, en cuadros de 50 Hz.
IFNDEF P_FRAMES
P_FRAMES EQU 484
ENDIF
; Comparacion rapida byte a byte en cpu_raise y ret c en cn_stand (0-diff).
IFNDEF P_FRAISE
P_FRAISE EQU 0
ENDIF
