; Mailbox ABI v1 command dispatcher (used by generic_flat target).
; Entry:  A = CX_CMD_* (0..5).
; Exit:   A = CX_STATUS_* (also stored in cx_status at +0x5B).
; Saves:  IX, IY, caller SP.

cx_dispatch:
    push ix
    push iy
    cp CX_CMD_INFO
    jr z,cx_d_info
    cp CX_CMD_NEW_GAME
    jr z,cx_d_new
    cp CX_CMD_SEARCH
    jr z,cx_d_search
    cp CX_CMD_UNDO_HIST
    jr z,cx_d_undo
    cp CX_CMD_BOOK_PROBE
    jr z,cx_d_book
    cp CX_CMD_PERFT
    jr z,cx_d_perft
    ld a,CX_STATUS_BAD_CMD
cx_d_ret:
    ld (cpu_result),a
    pop iy
    pop ix
    ret

cx_d_info:
IF P_BOOK
    call cx_book_ensure
ENDIF
    xor a                         ; CX_STATUS_OK
    jr cx_d_ret

cx_d_new:
    ld a,3
    ld (cpu_mode),a
    cp 2                          ; NZ for cx_history (new game)
    call cx_history
    xor a
    jr cx_d_ret

cx_d_undo:
    ld a,2
    ld (cpu_mode),a
    cp 2                          ; Z for cx_history (undo one engine turn)
    call cx_history
    xor a
    jr cx_d_ret

cx_d_book:
IF P_BOOK
    call cx_book_run
    jr cx_d_ret
ELSE
    ld a,CX_STATUS_BAD_CMD
    jr cx_d_ret
ENDIF

cx_d_perft:
IF P_PERFT
    ld a,1
    ld (cpu_mode),a
    call cpu_start
    xor a
    jr cx_d_ret
ELSE
    ld a,CX_STATUS_BAD_CMD
    jr cx_d_ret
ENDIF

cx_d_search:
    ; Reset cx_move_bin and cx_pv before book probe or search.
    ld hl,0
    ld (cx_move_bin),hl
    ld a,l
    ld (cx_move_bin+2),a
    ld hl,cx_pv
    ld b,8
cx_d_clrpv:
    ld (hl),0xff
    inc hl
    djnz cx_d_clrpv
IF P_BOOK
    ld a,(cx_flags)
    and CX_FLAG_NO_BOOK
    jr nz,cx_d_nobook
    call cx_book_run
    cp CX_STATUS_BOOK_MOVE
    jr nz,cx_d_nobook
    call cx_book_record
    ld a,CX_STATUS_BOOK_MOVE
    jr cx_d_ret
cx_d_nobook:
ENDIF
    ; Sync CX_FLAG_PONDER -> cpu_keys so rep_marks.inc stays target-independent.
    ld a,(cx_flags)
    and CX_FLAG_PONDER
    ld a,0x7f
    jr z,cx_d_keys
    ld a,0xff
cx_d_keys:
    ld (cpu_keys),a
    xor a
    ld (cpu_mode),a
    call cpu_start
    ld a,(cpu_result)
    pop iy
    pop ix
    ret

; Populate cx_move_bin (from_sq 0..63, to_sq 0..63, promo 0/2..5) from cpu_pick.
cx_publish_bin:
    ld a,(cpu_pick)
    call cx_mb_sq64
    ld (cx_move_bin),a
    ld a,(cpu_pick+1)
    call cx_mb_sq64
    ld (cx_move_bin+1),a
    ld a,(cpu_pick+2)
    and 7
    ld (cx_move_bin+2),a
    ret

; Convert mailbox square (0x44=a8 .. 0xBB=h1) to 0..63. Preserves BC, DE, HL.
cx_mb_sq64:
    push bc
    sub 0x44
    ld c,a
    and 0x70
    rrca
    ld b,a
    ld a,c
    and 7
    or b
    pop bc
    ret

IF P_BOOK
cx_book_inited: defb 0
book_valid:     defb 0
book_tag:       defs 3
cx_book_buf:    defs 67

cx_book_ensure:
    ld a,(cx_book_inited)
    or a
    ret nz
    inc a
    ld (cx_book_inited),a
    jp book_init

; Probe opening book without mutating cpu_input. Returns A = 4 (hit) or 0 (miss).
cx_book_run:
    call cx_book_ensure
    ld hl,cpu_input
    ld de,cx_book_buf
    ld bc,67
    ldir
    ld de,cx_book_buf
    call book_probe
    jr z,cx_bk_hit
    xor a                         ; CX_STATUS_OK (miss)
    ret
cx_bk_hit:
    ; Copy coordinate move (6 B) and score (0x0000) into mailbox.
    ld hl,cx_book_buf
    ld de,cpu_move
    ld bc,6
    ldir
    ld hl,0
    ld (cpu_score),hl
    ld (cpu_nodes),hl
    ld (cpu_nodes+2),hl
    ld (cpu_result),hl
    ; Convert ASCII move ("e2e4") to binary squares (0..63, promo=0).
    ld hl,cx_book_buf
    ld a,(hl)
    sub 'a'
    ld c,a
    inc hl
    ld a,'8'
    sub (hl)
    add a,a
    add a,a
    add a,a
    or c
    ld (cx_move_bin),a
    inc hl
    ld a,(hl)
    sub 'a'
    ld c,a
    inc hl
    ld a,'8'
    sub (hl)
    add a,a
    add a,a
    add a,a
    or c
    ld (cx_move_bin+1),a
    xor a
    ld (cx_move_bin+2),a
    ld a,CX_STATUS_BOOK_MOVE
    ret

; Record (reply_zk, root_zk) in cx_ring so repetition tracking sees played book lines.
cx_book_record:
    ld hl,cx_ring+6*RINGN-7
    ld de,cx_ring+6*RINGN-1
    ld bc,6*RINGN-6
    lddr
    ld hl,cx_book_buf+8
    ld de,cx_ring
    ld bc,6
    ldir
    ret
ENDIF
