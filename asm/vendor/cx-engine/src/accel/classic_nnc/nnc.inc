; Classic: correction of the static score with the threats around the last move and a small net.
;
; The net has 8 * NNC_WIDE units per side and is antisymmetric: score = sum f(ours) - sum f(theirs), f >= 0.
; Every 8 units occupy an 8 KiB bank mapped at NNC_WIN (NNC_BASE*256) only inside nnc_net and nnc_root, via
; CX_HAL_NET_* (divMMC 0x2000..0x3FFF on Classic; Page A+B 0x1000..0x2FFF on Spectranext). With NNC_NETS = 3
; the root chooses among three nets by the number of pieces:
;   NNC_PW..+0x17FF weights: page = NNC_PW + block * 8 + unit, low = square ^ low bits of the piece; piece 0..5 own
;                   PNBRQK, 6..11 the rival's, block = piece / 4. Squares are mailbox squares - 0x44, which leave
;                   bits 3 and 7 free for the piece; Black sees the board upside down (^ 0x70), and a side whose
;                   king starts the search on files e-h sees it mirrored (^ 7)
;   page NNC_PT + j lower half: output of unit j for accumulators 0..127 (negative ones give 0)
;   upper halves:   low bits of the pieces and constants, pages of the pieces for their owner, the same for the rival,
;                   accumulators by ply of the side to move in NNC_ACC, the same for the other side (the other way
;                   round in every second bank), host's marks, and the inner loops (nnc_bank.inc)
; Accumulators live in NNC_ACC..NNC_ACC+1 so targets with NNC_AVOID_TRAP=1 keep 0x3D00..0x3DFF free of code.
; They are brought up to date only when a node needs its own score: nnc_ok = last ply that is right on the current line.

IFNDEF NNC_BANK
NNC_BANK    EQU 5
ENDIF
IFNDEF NNC_WIDE
NNC_WIDE    EQU 2
ENDIF
IFNDEF NNC_NETS
NNC_NETS    EQU 1                           ; 3: a net of its own for up to 16 pieces at the root, 17 to 24, and more
ENDIF
IFNDEF NNC_CACHE_4K
NNC_CACHE_4K EQU 0                          ; 1: single 4 KiB cache page at NNC_WIN+0x1000..+0x1FFF (1,016 slots)
ENDIF
IFNDEF NNC_MARK
NNC_MARK    EQU 0x3843                      ; "C8": bank code/ABI version at NNC_INFO+2 (0x3853 "S8" on Spectranext)
ENDIF
ASSERT NNC_BASE == 0x20 || NNC_BASE == 0x10
ASSERT NNC_NETS == 1 || NNC_NETS == 3 && NNC_WIDE == 2
ASSERT NNC_CACHE == 0 || (NNC_NETS == 1 && NNC_BANK + NNC_WIDE <= NNC_CACHE_FIRST && (NNC_CACHE_4K || (NNC_CACHE_FIRST & 1) == 1))
ASSERT NNC_CACHE_4K == 0 || NNC_CACHE == 1
NNC_END     EQU NNC_SLOT_BASE + NNC_WIDE
NNC_WIN     EQU NNC_BASE * 256
NNC_WIN_END EQU NNC_WIN + 8192
NNC_PW      EQU NNC_BASE
NNC_PT      EQU NNC_BASE + 0x18
NNC_ACC     EQU NNC_PT + 4
NNC_LOW     EQU NNC_PT * 256 + 0x80         ; indexed by the piece's code rotated left; pages of the weights at + 256 and + 512
NNC_INFO    EQU NNC_LOW + 16                ; "NNC8", 8 biases, NNC_PARS bytes for nnc_par, 7 if the net mirrors
NNC_PARS    EQU 19
NNC_BIAS    EQU NNC_INFO + 4
NNC_MIRROR  EQU NNC_BIAS + 8 + NNC_PARS
NNC_STAMP   EQU NNC_WIN + 0x1df8            ; cache magic + bank shadow; net banks keep CRC at NNC_CRC
NNC_CRC     EQU NNC_STAMP + 2

; Main-RAM scratch for the net (defaults to the slack between the move list and THINK's page).
IFNDEF NNC_RAM
NNC_RAM     EQU LIMIT + 8
ENDIF
IFNDEF NNC_HIT_BASE
NNC_HIT_BASE EQU (NNC_RAM & 0xff00) + 0xa0
ENDIF
IFNDEF NNC_STACK
NNC_STACK   EQU (NNC_RAM & 0xff00) + 0x100
ENDIF
IFNDEF NNC_STAGE
NNC_STAGE   EQU MOVES
ENDIF
nnc_ok      EQU NNC_RAM
IF NNC_CACHE == 1
nnc_zk      EQU nnc_ok + 1                  ; deepest ply along the current line with valid S_ZK in QS
nnc_sp      EQU nnc_zk + 1
ELSE
nnc_sp      EQU nnc_ok + 1
ENDIF
nnc_par     EQU nnc_sp + 2                  ; tempo; hit by a cheaper piece NBRQ, loose NBRQ, victims NBRQ, 0 and Q for rooks, older victims NBRQ
nnc_cheap   EQU nnc_par + 1 - 2             ; indexed by type 2..5
nnc_loose   EQU nnc_cheap + 4
nnc_victim  EQU nnc_loose + 4
nnc_rook    EQU nnc_victim + 6
nnc_old     EQU nnc_rook + 2 - 2
nnc_hit     EQU NNC_HIT_BASE                ; by ply: square of the last dearer piece that the move into it hits, or 0
ASSERT ((nnc_ok ^ NNC_STACK - 1) & 0xff00) == 0
ASSERT NNC_ACC * 256 + 0x180 + (MAX_PLY + 1) * 8 <= NNC_WIN + 0x1df0 ; leave room for header/stamp
ASSERT nnc_par + NNC_PARS <= nnc_hit && NNC_STACK - (nnc_hit + MAX_PLY + 1) >= 64

; Replaces cn_static: writes S_EVAL and returns HL = S_EVAL + 4, CF = 0. S_EVAL is the tables' score when that is
; P_NNC_HI above the window or more than P_NNC_LO below it, and otherwise half of it plus the net and the threats.
nnc_static:
    ld l,(ix+S_VALUE)
    ld h,(ix+S_VALUE+1)
nnc_gate:
    jr nnc_store                  ; LD A,n while there is a net
    ld e,(ix+S_HI)
    ld d,(ix+S_HI+1)
    or a
    sbc hl,de
    jr c,nnc_low
    ld a,h
    or a
    jr nz,nnc_skip
    ld a,l
    cp P_NNC_HI
    jr c,nnc_eval
nnc_skip:
    add hl,de
nnc_store:
    ld (ix+S_EVAL),l
    ld (ix+S_EVAL+1),h
    ld de,4
    add hl,de
    ret
nnc_low:
    add hl,de
    ld e,(ix+S_LO)
    ld d,(ix+S_LO+1)
    or a
    sbc hl,de
    jr nc,nnc_eval
    ld a,h
    inc a
    jr nz,nnc_skip
    ld a,l
    cp 256 - P_NNC_LO
    jr c,nnc_skip
nnc_eval:
    add hl,de
    ld a,h
    add a,0x80
    rra
    ld h,a
    rr l
    push hl                       ; half of the tables' score, bias 0x8000
    call nnc_threats
    push de                       ; E = tempo + threats
IF NNC_CACHE == 1
    ld a,(ix+S_LEFT)
    dec a
    cp 127
    call nc,nc_ensure_zk          ; QS nodes (S_LEFT <= 0): lazily update S_ZK via cz_child
ENDIF
IF NNC_CACHE == 2
    ld a,(ix+S_LEFT)
    or a
    call z,nc_zk1                 ; S_LEFT == 0 (horizon QS, interior parent): 1-step cz_child, S=0
ENDIF
IF NNC_CACHE == 3
    ld a,(ix+S_LEFT)
    dec a
    cp 127                        ; CF = 1 iff S_LEFT in 1..127 (interior)
ENDIF
    ld (nnc_sp),sp
    ld sp,NNC_STACK
nnc_di:
    di                            ; NOP under THINK, whose interrupts do not need the engine's bank
IF NNC_CACHE
IF NNC_CACHE == 2
    jp m,nc_bypass                ; deep QS (S_LEFT < 0): skip cache
ENDIF
IF NNC_CACHE == 3
    jr nc,nc_bypass               ; QS (S_LEFT <= 0): skip cache
ENDIF
    ; Direct-mapped 4-byte cache (two 8 KiB banks, or single 4 KiB page at NNC_WIN+0x1000 when NNC_CACHE_4K=1).
    ; Slot: [0]=tag_hi (!=0), [1]=tag_lo, [2]=score_lo, [3]=score_hi. Clear [0]=0 first, commit [0]=tag_hi last.
IF NNC_CACHE_4K
    ld a,(ix+S_ZK+1)
    and 0x0f
    or NNC_BASE + 0x10            ; upper 4 KiB half of NNC_WIN
    ld h,a
    ld a,(ix+S_ZK)
    and 0xfc
    cp 0xf8
    jr nz,nc_nh
    res 3,h                       ; avoid NNC_STAMP..NNC_STAMP+3 (1,016 reachable entries)
nc_nh:
ELSE
    ld a,(ix+S_ZK+1)
    and 0x1f
IF (NNC_BASE & 0x1f) == 0
    or NNC_BASE
ELSE
    add a,NNC_BASE
ENDIF
    ld h,a
    ld a,(ix+S_ZK)
    ld c,a
    and 0xfc
    cp 0xf8
    jr nz,nc_nh
IF (NNC_BASE & 0x1f) == 0
    res 4,h                       ; avoid NNC_STAMP..NNC_STAMP+3 (4,064 reachable entries)
ELSE
    res 3,h                       ; avoid NNC_STAMP..NNC_STAMP+3 when NNC_BASE is not 8 KiB-aligned
ENDIF
nc_nh:
ENDIF
    ld l,a
    ld e,(ix+S_ZK+2)
    ld a,(ix+S_ZK+3)
    or a
    jr nz,nc_nz
    inc a                         ; non-zero tag_hi so zeroed empty slots never hit
nc_nz:
    ld d,a
IF NNC_CACHE_4K
    CX_HAL_NET_CACHE_MAP
ELSE
    ld a,c
    and 1
    CX_HAL_NET_CACHE_MAP
    ld c,a
ENDIF
    ld a,(hl)
    cp d
    jr nz,nc_miss
    inc l
    ld a,(hl)
    cp e
    jr nz,nc_m1
    inc l
    ld c,(hl)
    inc l
    ld b,(hl)
IF NNC_CACHE != 1
    exx                           ; BC' = cached net score (same sign convention as nnc_net)
ENDIF
    jr nc_done
nc_m1:
    dec l
nc_miss:
IF NNC_CACHE == 1
IF NNC_CACHE_4K
    push hl
    push de
    call nnc_net                  ; BC' = net, or minus the net if NNC_WIDE is even
    exx                           ; active BC = net score (cache hit already leaves it in BC)
    pop de
    pop hl
    CX_HAL_NET_CACHE_MAP
ELSE
    ld a,c
    push af
    push hl
    push de
    call nnc_net                  ; BC' = net, or minus the net if NNC_WIDE is even
    exx                           ; active BC = net score (cache hit already leaves it in BC)
    pop de
    pop hl
    pop af
    CX_HAL_NET_MAP
ENDIF
    ld (hl),0                     ; invalidate before writing payload (safe if THINK cancels mid-store)
    inc l
    ld (hl),e
    inc l
    ld (hl),c
    inc l
    ld (hl),b
ELSE
    push bc
    push hl
    push de
    call nnc_net                  ; BC' = net, or minus the net if NNC_WIDE is even
    pop de
    pop hl
    pop bc
    ld a,c
    CX_HAL_NET_MAP
    ld (hl),0                     ; invalidate before writing payload (safe if THINK cancels mid-store)
    inc l
    ld (hl),e
    inc l
    exx
    push bc
    exx
    pop bc
    ld (hl),c
    inc l
    ld (hl),b
ENDIF
    dec l
    dec l
    dec l
    ld (hl),d                     ; commit tag_hi last
IF NNC_CACHE > 1
    jr nc_done
nc_bypass:
    call nnc_net
ENDIF
nc_done:
ELSE
    call nnc_net                  ; BC' = net, or minus the net if NNC_WIDE is even
ENDIF
    CX_HAL_NET_RESTORE
nnc_ei:
    ei
    ld sp,(nnc_sp)
    pop hl
    ld a,l
    rla
    sbc a,a
    ld h,a
    pop de
    add hl,de
IF NNC_CACHE == 1
IF NNC_WIDE & 1
    add hl,bc
ELSE
    or a
    sbc hl,bc
ENDIF
nnc_scored:                       ; for lab/rivals/nncheck.c, as nnc_store
    ld (ix+S_EVAL),l
    ld (ix+S_EVAL+1),h
    ld de,4
    add hl,de
    ret
ELSE
    push hl
    exx
    pop hl
IF NNC_WIDE & 1
    add hl,bc
ELSE
    or a
    sbc hl,bc
ENDIF
    jp nnc_store
ENDIF

; E = tempo + threats: is the piece that has just moved hanging, does it hit a dearer piece, and is there still
; a dearer piece that our last move hit? "Hanging" = the first attacker cpu_attacked finds is cheaper, or nobody guards it.
nnc_threats:
    ld a,(nnc_par)
    ld e,a
    ld a,(ix+S_FLAGS)
    or a
    ret nz                        ; null move
    ld a,(ix+S_PLY)
    add a,nnc_hit & 255
    ld (nt_note+1),a
    dec a
    ld l,a
    ld h,nnc_hit / 256
    ld a,(hl)
    or a
    jr z,nt_last
    cp (ix+S_FROM-FRAME)
    jr z,nt_last                  ; it has moved
    ld l,a
    ld h,BH
    ld b,h
    ld c,(ix+S_TO-2*FRAME)
    ld a,(bc)
    or a
    jr z,nt_last                  ; what hit it has been taken en passant
    xor (ix+S_COLOR)
    jp m,nt_last                  ; or by the piece that stands there now
    ld a,(hl)
    and 7
    add a,nnc_old & 255
    call nt_add
nt_last:
    ld a,(ix+S_PUT-FRAME)
    and 7
    cp 6
    ret z
    ld b,a
    ld c,(ix+S_TO-FRAME)
    ld d,(ix+S_COLOR)
    ld h,BH
    dec a
    jp z,nt_pawn
    push de
    ; In quiescence cpu_try has already dropped a dearer piece that takes on an attacked square.
    ld a,(ix+S_QUIET-FRAME)
    or a
    jr z,nt_look
    ld a,(ix+S_MAN-FRAME)
    and 7
    cp b
    jr nz,nt_look
    ld a,(ix+S_TAKEN-FRAME)
    and 7
    cp b
    jr nc,nt_look
    cp 2
    jr nz,nt_near
    ld a,b
    cp 3
    jr z,nt_look
nt_near:
    ld a,(ix+S_THEIR-FRAME)
    sub c
    add a,17
    cp 35
    jr nc,nt_free
nt_look:
    call cpu_attacked
    jr nz,nt_free
    ld a,(hl)
    and 7
    cp b
    jr nc,nt_guard
    cp 2
    jr nz,nt_cheap
    ld a,b
    cp 3
    jr nz,nt_cheap                ; knight and bishop are worth the same
nt_guard:
    ld a,d
    xor 0x80
    ld d,a
    call cpu_attacked
    jr z,nt_free
    ld a,nnc_loose & 255
    jr nt_bad
nt_cheap:
    ld a,nnc_cheap & 255
nt_bad:
    pop de
    add a,b
    call nt_add
    jr nt_hits
nt_free:
    pop de
nt_hits:
    ld a,b
    cp 3
    jp c,nt_knight
    jp z,nt_bishop
    cp 5
    ret z                         ; nothing is dearer than a queen
    ld hl,nt_lines
    ld a,nnc_rook & 255           ; a rook gains nothing from a rook
nt_rays:
    push hl
    ld h,BH
    exx
    pop hl
    ld c,a
    ld b,4
nt_ray:
    ld a,(hl)
    inc hl
    exx
    ld b,a
    ld l,c
nt_next:
    ld a,l
    add a,b
    ld l,a
    ld a,(hl)
    or a
    jr z,nt_next
    xor d
    sub 4
    cp 2
    call c,nt_major
    exx
    djnz nt_ray
    exx
    ret
; A = 0 (rook) or 1 (queen) at HL seen from the side to move: add base in C'.
nt_major:
    exx
    add a,c
    exx
nt_hit:                           ; the piece at HL is hit
    call nt_add
    ret z                         ; a rook that hits a rook
    ld a,l
nt_note:
    ld (nnc_hit),a                ; patched with the ply
    ret

; BC' = net for the side to move at IX, with its sign changed if NNC_WIDE is even. Keeps IX.
nnc_net:
    ld a,(ix+S_PLY)
    ld hl,nnc_ok
    ld b,(hl)
    ld (hl),a
    sub b
    dec a
    jr z,nnc_score
    ld b,a                        ; plies above this one that were never scored
    ld de,-FRAME
nn_up:
    add ix,de
    djnz nn_up
    ld b,a
    ld iyl,1                      ; intermediate plies only update accumulators
nn_down:
    push bc
    call nnc_update
    pop bc
    ld de,FRAME
    add ix,de
    djnz nn_down
nnc_score:
    ld iyl,0

; Accumulators of the ply at IX from those of the ply above, and BC' as nnc_net (when IYL = 0).
nnc_update:
nnc_first:
    ld a,NNC_SLOT_BASE            ; patched at the root if there are several nets, as the comparisons with NNC_END
    CX_HAL_NET_MAP
    ld a,(ix+S_PLY)
    add a,a
    add a,a
    add a,a
    add a,0x80
    ld e,a                        ; low byte of this ply's accumulators
    ld a,(ix+S_FLAGS)
    or (ix+S_SPEC-FRAME)
    jp nz,nu_slow                 ; null move, castling, en passant
    ld a,(ix+S_MAN-FRAME)
    cp (ix+S_PUT-FRAME)
    jp nz,nu_slow                 ; promotion
    call nn_kind
    ex af,af'                     ; A' = page of the piece as the side to move sees it
    ld h,b                        ; and as the mover does
    ld a,(ix+S_FROM-FRAME)
    sub 0x44
    xor c
    ld l,a
    ld a,(ix+S_TO-FRAME)
    sub 0x44
    xor c
    ld b,a                        ; B = arrival
    ld c,l                        ; C = departure
    ld a,e
    exx
    ld l,a
    ld h,NNC_ACC + 1              ; the mover's view is the second one of this ply
    ld d,NNC_PT
    ld bc,0
    exx
    sub 8
    ld iyh,a                      ; IYH = low byte of ply-above accumulators (free in quiet and *_acc)
    ld e,a
    ld d,NNC_ACC                  ; and the first one of the ply above
    ld a,(ix+S_TAKEN-FRAME)
    or a
    jr nz,nu_take
    or iyl
    jr nz,nu_quiet_acc
IF NNC_NETS == 1 && NNC_WIDE == 4
nu_quiet:
    call nq_body
    ld a,NNC_SLOT_BASE + 1
    call nq_step
    ld a,NNC_SLOT_BASE + 2
    call nq_step
    ld a,NNC_SLOT_BASE + 3
nq_step:
    CX_HAL_NET_MAP
    dec d
    ld e,iyh
    ld a,h
    sub 7
    ld h,a
    exx
    ld d,NNC_PT
    inc h
    ld a,l
    sub 7
    ld l,a
    exx
nq_body:
    call nnc_quiet
    ld a,b
nx_to:
    xor 0xf0                      ; patched at the root by the kings' sides
    ld b,a
    ld a,c
nx_from:
    xor 0xf0
    ld c,a
    ld e,iyh
    inc d
    ld a,h
    sub 7
    ex af,af'                     ; A' = page of the view just done
    ld h,a
    exx
    ld d,NNC_PT
    xor a
    sub c
    ld c,a
    sbc a,a
    sub b
    ld b,a
    ld a,l
    sub 7
    ld l,a
    dec h
    exx
    jp nnc_quiet
ELSE
nu_quiet:
    call nnc_quiet
    ld a,b
nx_to:
    xor 0xf0                      ; patched at the root by the kings' sides
    ld b,a
    ld a,c
nx_from:
    xor 0xf0
    ld c,a
    ld e,iyh
    inc d
    ld a,h
    sub 7
    ex af,af'
    ld h,a
    exx
    ld d,NNC_PT
    xor a
    sub c
    ld c,a
    sbc a,a
    sub b
    ld b,a
    ld a,l
    sub 7
    ld l,a
    dec h
    exx
    call nnc_quiet
    CX_HAL_NET_NEXT
nu_endq:
    cp NNC_END
    ret z
    CX_HAL_NET_MAP
    dec d
    ld e,iyh
    ld a,h
    sub 7
    ld h,a
    exx
    ld d,NNC_PT
    inc h
    ld a,l
    sub 7
    ld l,a
    exx
    jr nu_quiet
ENDIF
nu_quiet_acc:
    call nnc_quiet_acc
    call nu_turn
    ld a,l
    sub 7
    ld l,a
    dec h
    exx
    call nnc_quiet_acc
    call nu_next
    ret z
    exx
    inc h
    ld a,l
    sub 7
    ld l,a
    exx
    jr nu_quiet_acc

nu_take:
    ld l,a
    ld a,b
    and 0x77                      ; the square in the mover's view
    exx
    push hl                       ; save accumulators here
    ld e,a
    exx
    ld a,l
    exx
    call nn_kind
    ld a,c
    and 0x88
    xor 0x80                      ; the mover sees a rival's piece
    or e
    ld l,a                        ; HL = the victim's weights
    ld a,iyl
    or a
    jr nz,nu_take_acc
    pop iy                        ; IY = accumulators here
    push bc                       ; B = the victim's page as the side to move sees it
    ld d,NNC_PT
    ld bc,0
    exx
nu_taken:
    call nnc_take
    ld a,b
nx_to2:
    xor 0xf0
    ld b,a
    ld a,c
nx_from2:
    xor 0xf0
    ld c,a
    ld a,e
    sub 7
    ld e,a
    inc d
    ld a,h
    sub 7
    ex af,af'
    ld h,a
    exx
    ld d,NNC_PT
    xor a
    sub c
    ld c,a
    sbc a,a
    sub b
    ld b,a
    ld a,l
nx_victim:
    xor 0xf0
    ld e,a
    ld a,h
    sub 7
    pop hl                        ; H = the victim's page in the view that comes now
    push af                       ; and A in the one just done
    ld l,e
    dec iyh
    exx
    call nnc_take
    CX_HAL_NET_NEXT
nu_endt:
    cp NNC_END
    jr z,nu_popped
    CX_HAL_NET_MAP
    dec d
    ld a,e
    sub 7
    ld e,a
    ld a,h
    sub 7
    ld h,a
    exx
    ld d,NNC_PT
    ld a,h
    sub 7
    ld h,a
    inc iyh
    exx
    jr nu_taken
nu_popped:
    pop af
    ret
nu_take_acc:
    pop de                        ; DE = accumulators here (IY untouched)
    push bc                       ; B = the victim's page as the side to move sees it
    exx
nu_taken_acc:
    call nnc_take_acc
    dec h                         ; nnc_take_acc runs 2x4 units (H += 8); match sub 7 in nu_turn
    call nu_turn
    dec d                         ; the other view of this ply's accumulators
    ld a,e
    sub 8
    ld e,a
    ld a,l
nx_victim2:
    xor 0xf0
    ld c,a
    ld a,h
    sub 8
    pop hl                        ; H = the victim's page in the view that comes now
    push af                       ; and A in the one just done
    ld l,c
    exx
    call nnc_take_acc
    dec h
    call nu_next
    jr z,nu_popped
    exx
    ld a,h
    sub 8
    ld h,a
    inc d
    ld a,e
    sub 8
    ld e,a
    exx
    jr nu_taken_acc

; Next bank for intermediate plies (D' and BC' unused, IYH = ply-above low byte).
nu_next:
    CX_HAL_NET_NEXT
nu_end:
    cp NNC_END
    ret z
    CX_HAL_NET_MAP
    dec d
    ld e,iyh
    ld a,h
    sub 7
    ld h,a
    ret

; Switch views for intermediate plies (skips D' and nn_neg, IYH = ply-above low byte). Leaves the alternate set.
nu_turn:
    ld a,b
nx_to3:
    xor 0xf0
    ld b,a
    ld a,c
nx_from3:
    xor 0xf0
    ld c,a
    ld e,iyh
    inc d
    ld a,h
    sub 7
    ex af,af'
    ld h,a
    exx
    ret

; Null move, castling, en passant and promotion: copy the ply above, change pieces one by one, add up.
nu_slow:
    exx
    ld bc,0
    exx
    xor a
ns_bank:
    ld (np_role+1),a
    push de
    ld a,e
    sub 8
    ld l,a
    ld h,NNC_ACC + 1
    ld d,NNC_ACC
    push de
    push hl
    ld bc,8
    ldir                          ; the side to move was the other view above
    pop hl
    dec h
    pop de
    push de
    inc d
    ld c,8
    ldir
    pop hl
    ld a,(ix+S_FLAGS)
    or a
    jr nz,nn_sum
    ld d,0xff
    ld a,(ix+S_MAN-FRAME)
    ld c,(ix+S_FROM-FRAME)
    call nn_piece
    ld c,(ix+S_TO-FRAME)
    ld a,(ix+S_TAKEN-FRAME)
    or a
    call nz,nn_piece
    ld a,(ix+S_SPEC-FRAME)
    or a
    jr z,nu_put
    ld c,(ix+S_PASS-FRAME)
    inc c
    dec c
    ld a,(ix+S_PASSMAN-FRAME)
    jr nz,nu_gone                 ; en passant
    ld c,(ix+S_EXTRA-FRAME)
    inc d
    ld a,(ix+S_COLOR-FRAME)
    or 4
    push af
    call nn_piece
    pop af
    dec d
    ld c,(ix+S_ROOK-FRAME)
nu_gone:
    call nn_piece
nu_put:
    inc d
    ld a,(ix+S_PUT-FRAME)
    ld c,(ix+S_TO-FRAME)
    call nn_piece

; BC' += outputs of the first page minus those of the second (when IYL = 0). HL = accumulators.
nn_sum:
    ld a,iyl
    or a
    jr nz,ns_next
    push hl
    exx
    pop hl
    call nn_neg
    inc h
    call ns_view
    call nn_neg
    ld a,l
    sub 8
    ld l,a
    dec h
    call ns_view
    exx
ns_next:
    pop de
    CX_HAL_NET_NEXT
nn_end:
    cp NNC_END
    ret z
    CX_HAL_NET_MAP
    exx
    call nn_neg
    exx
    ld a,(np_role+1)
    xor 0x80
    jp ns_bank

; Piece A enters (D = 0) or leaves (D = 0xff) mailbox square C in both views at HL. Keeps D and HL.
nn_piece:
    push hl
    ld b,a
    xor (ix+S_COLOR)
np_role:
    xor 0                         ; 0x80 in the banks whose pages have changed sides
    rla
    jr nc,np_first
    inc h                         ; its owner's view is the second one
np_first:
    push hl
    ld a,c
    sub 0x44
    ld e,a
    ld a,b
    call nn_kind
    ld a,c
    xor e
    ld l,a
    ld e,h                        ; page for the rival
    ld h,b
    pop bc
    call np_view
    ld a,l
nx_piece:
    xor 0xf0
    ld l,a
    ld h,e
    ld a,c
    sub 8
    ld c,a
    ld a,b
    xor (NNC_ACC + 1) ^ NNC_ACC
    ld b,a
    call np_view
    pop hl
    ret

; Start of a search, once the board is set: use the net if it is there and the position is not a special ending.
nnc_root:
    call eg_root
    push de
    ld a,0x18                     ; JR
    ld (nnc_gate),a
    ld a,(ct_window)
    cp 0x7a
    jp nz,nr_off
    ld hl,(cpu_pieces)
    ld a,l
    add a,h
    cp 8
    jp c,nr_off
IF NNC_NETS > 1
    dec a
    and 0x18
    jr nz,nr_phase
    ld a,8
nr_phase:
    rrca
    rrca                          ; 2, 4 or 6
    add a,NNC_SLOT_BASE - NNC_WIDE
    ld (nnc_first+1),a
    add a,NNC_WIDE
    ld (nu_end+1),a
    ld (nu_endq+1),a
    ld (nu_endt+1),a
    ld (nn_end+1),a
    ld (nr_end+1),a
ENDIF
    ld hl,WORK                    ; the board is not mapped with the net
    ld de,NNC_STAGE
    ld bc,256
    ldir
    ld (nnc_sp),sp
    ld sp,NNC_STACK
    CX_HAL_NET_THINK
    ld hl,0                       ; NOP
    jr z,nr_think
    ld hl,0xf3fb                  ; DI and EI
    di
nr_think:
    ld a,h
    ld (nnc_di),a
    ld a,l
    ld (nnc_ei),a
    ld (nr_ei),a
    xor a
    ld (np_role+1),a
IF NNC_NETS > 1
    ld a,(nnc_first+1)
ELSE
    ld a,NNC_SLOT_BASE
ENDIF
nr_bank:
    CX_HAL_NET_MAP
    ld hl,(NNC_INFO + 2)
    ld de,NNC_MARK                ; "C8" (Classic) / "S8" (Spectranext): bank code/ABI version
    or a
    sbc hl,de
    jp nz,nr_absent
    call nr_init                  ; biases, nnc_par, NNC_LOW mirrors; returns A = mir_w ^ mir_b ^ 0xf0
    ld (nx_to+1),a
    ld (nx_from+1),a
    ld (nx_to2+1),a
    ld (nx_from2+1),a
    ld (nx_to3+1),a
    ld (nx_from3+1),a
    ld (nx_victim+1),a
    ld (nx_victim2+1),a
    ld (nx_piece+1),a
    ld hl,NNC_STAGE + 31
nr_piece:
    push hl
    ld l,(hl)
    ld c,l
    ld a,l
    cp 0x7f
    ld a,(hl)
    ld hl,NNC_ACC * 256 + 0x80
    ld d,0
    call nz,nn_piece
    pop hl
    dec l
    jp p,nr_piece
    ld hl,np_role+1
    ld a,(hl)
    xor 0x80
    ld (hl),a
    CX_HAL_NET_NEXT
nr_end:
    cp NNC_END
    jr nz,nr_bank
IF NNC_CACHE != 1
    xor a
    ld (nnc_ok),a
ENDIF
IF NNC_CACHE
    call nc_st                    ; DE = 16-bit (net, mir_w, mir_b) stamp; last net bank still mapped
    ld bc,NNC_CACHE_FIRST * 256 + 0x43 ; B = first cache bank (shadow at NNC_STAMP+1), C = 'C' (magic at NNC_STAMP)
nc_chk_b:
    CX_HAL_NET_CACHE_RAW
    ld hl,(NNC_STAMP)
    or a
    sbc hl,bc
    jr nz,nc_wipe
    ld hl,(NNC_CRC)
    sbc hl,de                     ; CF = 0 from equal sbc hl,bc above
    jr z,nc_b_ok
nc_wipe:
    dec c
    ld (NNC_STAMP),bc             ; no magic while it is wiped, and the bank's number where an NMI looks for it
    exx
IF NNC_CACHE_4K
    ld hl,NNC_WIN + 0x1000
    ld de,NNC_WIN + 0x1001
    ld bc,NNC_STAMP - (NNC_WIN + 0x1000) - 1
ELSE
    ld hl,NNC_WIN
    ld de,NNC_WIN + 1
    ld bc,NNC_STAMP - NNC_WIN - 1
ENDIF
    ld (hl),l
    ldir
    ld l,(NNC_STAMP + 4) & 255    ; the header at NNC_STAMP..NNC_STAMP+3 stays
    ld e,(NNC_STAMP + 5) & 255
    ld (hl),c
    ld bc,NNC_WIN_END - (NNC_STAMP + 4) - 1
    ldir
    exx
    inc c
    ld (NNC_CRC),de               ; 16-bit (net, mir_w, mir_b) stamp at NNC_CRC
    ld (NNC_STAMP),bc             ; and last, 'C' at NNC_STAMP, with bank shadow at NNC_STAMP+1
nc_b_ok:
IF NNC_CACHE_4K == 0
    inc b
    bit 0,b                       ; first->second (bit 0 = 0, loop); second->done (bit 0 = 1)
    jr z,nc_chk_b
ENDIF
ENDIF
    ld a,0x3e                     ; LD A,n
    ld (nnc_gate),a
nr_absent:
    CX_HAL_NET_RESTORE
nr_ei:
    ei
    ld sp,(nnc_sp)
nr_off:
    pop de
    ret
