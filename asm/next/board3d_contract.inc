; Private Next renderer protocol. Called only under DI, with kernel in MMU2
; and its snapshot/scratch bank in MMU4; return DI. No ROM or resident calls.
B3_RESET EQU 0
B3_CELL EQU 1                   ; B=display square (row*8+col), C=piece character
B3_MARK EQU 2                   ; B=display square, C=ORed hint1/mark2/selected4
B3_PRESENT EQU 3                ; B=set*2+flip, C=display square+1 (0=none); A=0 done/1 busy/2 swap
B3_COMMIT EQU 4                 ; D=BOARD theme0..4; swap completed back buffer, A=0
B3_SYNC EQU 5                   ; HL=128-byte cache in permanent MMU1 or >=0xa000
B3_RECOMMIT EQU 6               ; D=BOARD theme0..4; re-apply front buffer, A=0 ok/1 unbuilt
B3_KERNEL_PAGE EQU 80
B3_STATE_PAGE EQU 81
B3_RESOURCE_PAGE EQU 70
B3_BUFFER_A_PAGE EQU 82         ; banks 41-43
B3_BUFFER_B_PAGE EQU 18         ; banks 9-11
B3_SCRATCH EQU 0x9b00           ; 1024 decoded frame bytes
B3_BOARD EQU 0x5e00             ; 64 presentation characters
B3_MARKS EQU 0x5e40             ; 64 square flags
B3_SNAPSHOT EQU 0x5e80          ; 64 characters + 64 flags for current redraw
B3_VARS EQU 0x5f00              ; kernel-owned 256 bytes; last byte survives RESET
