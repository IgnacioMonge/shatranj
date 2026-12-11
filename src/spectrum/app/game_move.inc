/* Chess move text and post-move verdict behind the GAME_MOVE_* ports
   (game_ports.inc): SAN or coordinate display, the check suffix, and
   check, mate and stalemate after a move. Game-owned; included once by
   app.c at this point. */

/* The move-text ports below as hand-written Z80 (APP_MOVE_TEXT_ASM), under
   #else. Their C comes first, as the text that
   tests/tools/test_classic_overlay_dispatch.py runs with gcc; it is the
   host-test path and the reference that
   tests/tools/test_c2asm_app_move_text_res.py compares the ASM with
   (APP_MOVE_TEXT_ASM=0). The calling conventions stay those of the C:
   session/loop_asm.inc calls move_san_prepare(), move_display_text() and
   finish_applied_move() with their stack frames. app.c may not name session
   storage: the ASM reads the game ply through mvt_game_ply().
   move_display_with_check_suffix() is folded into finish_applied_move(). */
#ifndef APP_MOVE_TEXT_ASM
#if defined(NETCHESSZX_SDCC_IY) && !defined(NETCHESSZX_HOST_TEST) && \
    !defined(NETCHESSZX_HOST_SESSION_TEST) && !defined(NETCHESSZX_SPECTRANEXT)
#define APP_MOVE_TEXT_ASM 1
#else
#define APP_MOVE_TEXT_ASM 0
#endif
#endif

#if !APP_MOVE_TEXT_ASM
static const char *move_display_text(const char *move, const char *notation)
{
    if (netchesszx_notation_is_san() &&
        notation != 0 &&
        notation[0] != '\0') {
        return notation;
    }
    return move;
}

static const char *move_display_with_check_suffix(const char *move,
                                                   char *out,
                                                   uint8_t state)
{
    char *p = out;
    uint8_t count = 0u;

    while (*move != '\0' && count < GAME_MOVE_TEXT_LEN) {
        *p++ = *move++;
        ++count;
    }
    *p++ = state == SPECTRUM_BOARD_CHECK_MATE ? '#' : '+';
    *p = '\0';
    return out;
}

static uint8_t move_san_prepare(const char *move, char *out)
{
    return (uint8_t)(netchesszx_notation_is_san() &&
                     spectrum_board_move_san_base(move, out) != 0u);
}

static void finish_applied_move(const char *ply_text,
                                 const char *move,
                                 char *san,
                                 uint8_t san_ready,
                                 const char *display,
                                 uint8_t next_local_turn)
{
    char move_check_display[GAME_MOVE_TEXT_LEN + 2u];
    uint8_t state;

    if (san_ready) {
        state = spectrum_board_san_append_suffix(san);
        display = san;
    } else {
        state = spectrum_board_check_state();
        if (!netchesszx_notation_is_san() &&
            (state == SPECTRUM_BOARD_CHECK || state == SPECTRUM_BOARD_CHECK_MATE)) {
            display = move_display_with_check_suffix(move,
                                                      move_check_display,
                                                      state);
        }
    }
    spectrum_gui_add_move(ply_text, display);
    /* Open White's next row while GUI_LOG still owns the Classic overlay
       slot; a finished game gets no new row. */
    if (state <= SPECTRUM_BOARD_CHECK && GAME_SIDE_TO_MOVE_IS_FIRST()) {
        spectrum_gui_prepare_move_row();
    }
    /* The opponent's-turn notice is a GUI_LOG message too: show it now, not
       after the journal I/O has evicted that overlay. */
    if (!(next_local_turn | state)) {           /* opponent's turn, no check */
        notify_info_msg(SPECTRUM_GUI_MSG_OPPONENT_TURN);
    }
    spectrum_journal_after_move(move);
    /* The next turn starts once this one is captured: the seconds spent
       animating and checkpointing the move belong to the player now on the
       clock, as the peer counts them, not to nobody. */
    spectrum_app_move_timer_reset();
    spectrum_gui_apply_move(move);
    pending_local_clear();
    game_check_state = state == SPECTRUM_BOARD_CHECK
        ? SPECTRUM_BOARD_CHECK
        : SPECTRUM_BOARD_CHECK_NONE;
    if (state == SPECTRUM_BOARD_CHECK_MATE) {
        end_game_over(next_local_turn == 0u ? msg_checkmate_won : msg_checkmate_lost);
        spectrum_audio_cue(AUDIO_CUE_MATE);     /* over end_game_over's END */
        return;
    }
    if (state == SPECTRUM_BOARD_STALEMATE) {
        end_game_over(msg_stalemate);
        return;
    }
    turn_set_notice(next_local_turn,
                    (uint8_t)(next_local_turn &
                              (state != SPECTRUM_BOARD_CHECK)));
    recovery_checkpoint();
    game_stats_refresh();
    if (next_local_turn) {
        spectrum_audio_cue(state);              /* the opponent's MOVE or CHECK */
    }
}

static const char *move_san_or_fallback(const char *move, char *san)
{
    if (move_san_prepare(move, san)) {
        return san;
    }
    return move;
}
#else
#ifdef NETCHESSZX_JOURNAL_HOOK
#define MVT_JOURNAL 1
#else
#define MVT_JOURNAL 0
#endif
#ifdef NETCHESSZX_RECOVERY
#define MVT_RECOVERY 1
#else
#define MVT_RECOVERY 0
#endif

/* The ASM below hard-codes these values. */
typedef char app_move_text_asm_check[
    SPECTRUM_BOARD_CHECK_NONE == 0u && SPECTRUM_BOARD_CHECK == 1u &&
    SPECTRUM_BOARD_CHECK_MATE == 2u && SPECTRUM_BOARD_STALEMATE == 3u &&
    AUDIO_CUE_MATE == SPECTRUM_BOARD_CHECK_MATE &&
    GAME_MOVE_TEXT_LEN == 5u && NETCHESSZX_NOTATION_SAN == 1u &&
    sizeof(netchesszx_notation) == 1u && sizeof(game_check_state) == 1u &&
    SPECTRUM_GUI_MSG_PACK(SPECTRUM_GUI_MSG_OPPONENT_TURN,
                          SPECTRUM_GUI_MSG_KIND_INFO) == 0x0006u &&
    ('+' ^ 0x08) == '#' ? 1 : -1];

/* The game ply: the first player is to move when it is even. */
static uint16_t mvt_game_ply(void)
{
    return netchesszx_session_view()->game_ply;
}

/* HL = notation when the notation is SAN and it is a non-empty text, else
   move. */
static const char *move_display_text(const char *move, const char *notation) __naked
{
    (void)move;
    (void)notation;
#asm
    pop bc
    pop hl
    pop de
    push de
    push hl
    push bc
    ld a,(_netchesszx_notation)
    dec a
    ret nz
    ld a,d
    or e
    ret z
    ld a,(de)
    or a
    ret z
    ex de,hl
    ret
#endasm
}

/* L = 1 when the notation is SAN and the board writes the SAN of move to
   out, else 0. */
static uint8_t move_san_prepare(const char *move, char *out) __naked
{
    (void)move;
    (void)out;
#asm
    ld l,0
    ld a,(_netchesszx_notation)
    dec a
    ret nz
    pop bc
    pop hl
    pop de
    push de
    push hl
    push bc
    push de
    push hl
    call _spectrum_board_move_san_base
    pop af
    pop af
    ld a,l
    sub 1
    sbc a,a
    inc a
    ld l,a
    ret
#endasm
}

/* IX frame: ply_text +4, move +6, san +8, san_ready +10, display +11,
   next_local_turn +13. After the first call the state replaces san_ready.
   The check-suffix text goes in 7 bytes under SP until the move is logged. */
static void finish_applied_move(const char *ply_text,
                                 const char *move,
                                 char *san,
                                 uint8_t san_ready,
                                 const char *display,
                                 uint8_t next_local_turn) __naked
{
    (void)ply_text;
    (void)move;
    (void)san;
    (void)san_ready;
    (void)display;
    (void)next_local_turn;
#asm
    EXTERN _netchesszx_asm_ld_hl_ix4
    EXTERN _netchesszx_asm_ld_hl_ix6
    EXTERN _netchesszx_asm_ld_hl_ix_d
    EXTERN _netchesszx_asm_leave_ix
    call ___sdcc_enter_ix
    ld a,(ix+10)
    or a
    jr z,mvt_finish_check
    call _netchesszx_asm_ld_hl_ix_d
    DEFB 8
    push hl
    call _spectrum_board_san_append_suffix
    ld (ix+10),l
    pop hl
    jr mvt_finish_log
mvt_finish_check:
    call _spectrum_board_check_state
    ld (ix+10),l
    ld a,l
    dec a
    ld c,a
    call _netchesszx_asm_ld_hl_ix_d
    DEFB 11
    ; A = 0 for check, 1 for mate: coordinates get the suffix.
    cp 2
    jr nc,mvt_finish_log
    ld a,(_netchesszx_notation)
    dec a
    jr z,mvt_finish_log
    ld hl,-7
    add hl,sp
    ld sp,hl
    push hl
    ex de,hl
    call _netchesszx_asm_ld_hl_ix6
    ld b,5
mvt_finish_copy:
    ld a,(hl)
    or a
    jr z,mvt_finish_sign
    ld (de),a
    inc de
    inc hl
    djnz mvt_finish_copy
mvt_finish_sign:
    ; 0x2b (plus) for check, 0x23 (hash) for mate, then NUL.
    ld a,c
    rlca
    rlca
    rlca
    xor 0x2b
    ld (de),a
    inc de
    xor a
    ld (de),a
    pop hl
mvt_finish_log:
    ; HL = the display text.
    push hl
    call _netchesszx_asm_ld_hl_ix4
    push hl
    call _spectrum_gui_add_move
    ld sp,ix
    ld a,(ix+10)
    cp 2
    jr nc,mvt_finish_notice
    call _mvt_game_ply
    bit 0,l
    call z,_spectrum_gui_prepare_move_row
mvt_finish_notice:
    ld a,(ix+13)
    or (ix+10)
    jr nz,mvt_finish_apply
    ld hl,0x0006
    call _spectrum_gui_notify_msg
mvt_finish_apply:
IF MVT_JOURNAL
    call _netchesszx_asm_ld_hl_ix6
    call _spectrum_journal_after_move
ENDIF
    call _spectrum_app_move_timer_reset
    call _netchesszx_asm_ld_hl_ix6
    call _spectrum_gui_apply_move
    call _pending_local_clear
    ld a,(ix+10)
    ld hl,_game_check_state
    ld (hl),0
    cp 2
    jr c,mvt_finish_turn
    cp 4
    jr c,mvt_finish_over
    xor a
mvt_finish_turn:
    ; A = NONE or CHECK (any other state goes as NONE): game_check_state.
    ld (hl),a
    ; turn_set_notice(next, next AND state is not CHECK) as one word.
    ld l,(ix+13)
    xor 1
    and l
    ld h,a
    push hl
    call _turn_set_notice
    pop af
IF MVT_RECOVERY
    call _recovery_checkpoint
ENDIF
    call _game_stats_refresh
    ld l,(ix+10)
    ld a,(ix+13)
    or a
mvt_finish_cue:
    call nz,_spectrum_audio_cue
    jp _netchesszx_asm_leave_ix
mvt_finish_over:
    ; A = 2 for mate, 3 for stalemate.
    ld hl,_msg_stalemate
    rra
    jr c,mvt_finish_end
    ld hl,_msg_checkmate_won
    ld a,(ix+13)
    or a
    jr z,mvt_finish_end
    ld hl,_msg_checkmate_lost
mvt_finish_end:
    push hl
    call _end_game_over
    pop af
    ld a,(ix+10)
    ld l,a
    xor 3
    jr mvt_finish_cue
#endasm
}

/* HL = san when move_san_prepare(move, san) writes it, else move. */
static const char *move_san_or_fallback(const char *move, char *san) __naked
{
    (void)move;
    (void)san;
#asm
    pop bc
    pop hl
    pop de
    push de
    push hl
    push bc
    push de
    push hl
    call _move_san_prepare
    ld a,l
    pop hl
    pop de
    or a
    ret z
    ex de,hl
    ret
#endasm
}
#endif
