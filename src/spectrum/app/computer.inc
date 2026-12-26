/* Offline play: the network game's own keys, menu and commit path, with CX5 as
   the peer. Nothing reaches the wire (netchesszx_session_send_text and its
   siblings), and the computer answers here what a peer would answer there.
   Setup has relinquished app_workspace before the first engine request. */
extern uint8_t computer_search(spectrum_board_snapshot_t *position) NETCHESSZX_FASTCALL;
extern uint8_t computer_load(void);
#ifndef NETCHESSZX_NEXT_BANKING
extern uint8_t computer_unload(void);
#endif
extern void computer_wait_frame(void);
extern void computer_think(void);
extern void computer_cancel(void);

static uint8_t computer_calm;

#if !defined(COMPUTER_PLAY_ASM) && defined(NETCHESSZX_SDCC_IY) && \
    !defined(NETCHESSZX_HOST_TEST) && APP_SUBMIT_ASM
#define COMPUTER_PLAY_ASM 1
#endif

/* After each of the computer's moves: whether it stands better and how long the
   game has been level and quiet (computer_calm). computer_wood sums 1 a piece
   and 2 more for each rank a pawn has left, so every capture, pawn move and
   promotion lowers it and no other move changes it. It starts at 224: one
   byte holds it, and only three pieces without pawns come under 4.
   Levels 0 to 4 play with noise in their score: the material, 16 a pawn,
   replaces it there. A pawn is 41 in the engine's score; level is 10 or less,
   but 48 with three pieces left: the engine gives a lone bishop or knight up
   to 40, and any other piece far more. The kings' values cancel out. */
static uint8_t computer_wood;

#ifndef COMPUTER_CALM_COUNT
#define COMPUTER_CALM_COUNT 0x7Fu
#define COMPUTER_CALM_NO_EDGE 0x80u
#endif

#if COMPUTER_PLAY_ASM
typedef char computer_judge_asm_contract[NETCHESSZX_COLOR_WHITE == 0 ? 1 : -1];

static void computer_judge(void) __naked
{
#asm
    call _spectrum_board_cells
    ld bc,0x4000                        ; B = squares left, C = wood
    ld e,c                              ; E = white minus black
cj_square:
    ld a,(hl)
    cp 0x41
    jr c,cj_next                        ; empty
    inc c
    ld d,a
    or 0x20
    cp 0x70
    jr nz,cj_piece
    ld a,b                              ; B - 1 is the square from the other end
    dec a
    bit 5,d
    jr nz,cj_pawn
    cpl
cj_pawn:
    and 0x38
    rrca
    rrca                                ; 2 * ranks left
    add a,c
    ld c,a
    ld a,1
    jr cj_value
cj_piece:
    cp 0x71
    ld a,9
    jr z,cj_value                       ; queen
    sbc a,a
    add a,a
    add a,5                             ; rook 5; bishop, knight and king 3
cj_value:
    bit 5,d
    jr z,cj_add
    neg
cj_add:
    add a,e
    ld e,a
cj_next:
    inc hl
    djnz cj_square
    call _session_fact_local_color      ; Z = white
    ld a,e
    jr nz,cj_side
    neg                                 ; the computer is black
cj_side:
    ld l,a
    rla
    sbc a,a
    ld h,a
    add hl,hl
    add hl,hl
    add hl,hl
    add hl,hl
    ld a,(_netchesszx_cpu_level)        ; counts from level 5; THINK OFF adds 10
    inc a
    ld e,a
    add a,a
    add a,e
    and 0x10                            ; 3 * (n + 1) has it for levels 0 to 4
    jr nz,cj_level
    ld hl,(_app_workspace+6)
cj_level:
    ex de,hl
    ld hl,_computer_wood
    ld a,(hl)
    ld (hl),c
    cp c
    jr nz,cj_restless
    cp 4
    ld a,10
    jr nc,cj_limit
    ld a,48                             ; a lone bishop or knight wins nothing
cj_limit:
    ld l,a
    ld h,b
    add hl,de
    add a,a
    sub l
    sbc a,a
    or h                                ; Z = -limit <= score <= limit
    ld a,(_computer_calm)
    jr z,cj_count
cj_restless:
    ld a,0xff
cj_count:
    inc a
    add a,a
    dec de
    rl d                                ; carry = score <= 0
    rra
    ld (_computer_calm),a
    ret
#endasm
}
#else
static void computer_judge(void)
{
    const char *cell = spectrum_board_cells();
    int16_t score = *(const int16_t *)(restore_snapshot.cells + 6);
    uint8_t wood = 0u;
    int8_t edge = 0;
    uint16_t level;
    uint8_t i;

    for (i = 0u; i < 64u; ++i) {
        uint8_t piece = (uint8_t)cell[i];
        uint8_t black = piece & 0x20u;
        int8_t value;

        if (piece < 'A') {
            continue;
        }
        ++wood;
        switch (piece | 0x20u) {
        case 'p':
            wood += (uint8_t)(((black ? (uint8_t)~i : i) & 0x38u) >> 2);
            value = 1;
            break;
        case 'q':
            value = 9;
            break;
        case 'r':
            value = 5;
            break;
        default:
            value = 3;
            break;
        }
        edge = (int8_t)(black ? edge - value : edge + value);
    }
    if (netchesszx_local_is_white()) {
        edge = (int8_t)-edge;
    }
    i = netchesszx_cpu_level; /* counts from level 5; THINK OFF adds 10 */
    if ((uint8_t)(i >= 10u ? i - 10u : i) >= 5u) {
        score = (int16_t)(edge * 16);
    }
    i = wood < 4u ? 48u : 10u; /* a lone bishop or knight wins nothing */
    level = (uint16_t)score + i;
    if (wood == computer_wood && level <= (uint8_t)(i + i)) {
        ++computer_calm;
    } else {
        computer_calm = 0u;
    }
    computer_calm &= COMPUTER_CALM_COUNT;
    if (score <= 0) {
        computer_calm |= COMPUTER_CALM_NO_EDGE;
    }
    computer_wood = wood;
}
#endif

#if !COMPUTER_PLAY_ASM
static void computer_apply_loaded(const netchesszx_save_meta_t *meta) NETCHESSZX_FASTCALL
{
    uint8_t prev_color;
    uint8_t color;

    if (!computer_load()) {
        SESSION_APP_BEGIN_SETUP_EXIT();
        notify_error_msg(SPECTRUM_GUI_MSG_LOAD_FAIL);
        return;
    }
    color = (meta->flags & (NETCHESSZX_SAVE_FLAG_ACTIVE |
                            NETCHESSZX_SAVE_FLAG_GAME_OVER)) ==
                    NETCHESSZX_SAVE_FLAG_ACTIVE
                ? (uint8_t)(meta->ply & 1u)
                : meta->host_color;
#ifdef NETCHESSZX_JOURNAL_HOOK
    if (spectrum_stj_info_load[NETCHESSZX_STJ_INFO_SIZE]) {
        uint8_t w = app_streq_peer((const char *)spectrum_stj_info_load);
        uint8_t b = app_streq_peer(
            (const char *)(spectrum_stj_info_load + NETCHESSZX_STJ_INFO_BLACK));
        if (w != b) {
            color = w ? NETCHESSZX_COLOR_BLACK : NETCHESSZX_COLOR_WHITE;
        }
    }
#endif
    prev_color = netchesszx_session_set_cpu_color(color);
#ifdef SPECTRUM_BOARD_RESTORE_CAN_FAIL
    if (!saveload_apply_snapshot(meta, color)) {
        netchesszx_session_set_cpu_color(prev_color);
        notify_error_msg(SPECTRUM_GUI_MSG_LOAD_FAIL);
        return;
    }
#else
    (void)prev_color;
    saveload_apply_snapshot(meta, color);
#endif
    computer_calm = 0u;
    computer_wood = 0u;
    spectrum_gui_moves_header();
    notify_info_msg(SPECTRUM_GUI_MSG_LOAD_OK);
}
#else
typedef char computer_apply_loaded_asm_contract[
    offsetof(netchesszx_save_meta_t, ply) == 0u &&
    offsetof(netchesszx_save_meta_t, flags) == 2u &&
    offsetof(netchesszx_save_meta_t, host_color) == 3u &&
    NETCHESSZX_SAVE_FLAG_ACTIVE == 1u &&
    NETCHESSZX_SAVE_FLAG_GAME_OVER == 2u &&
    NETCHESSZX_STJ_INFO_SIZE == 32u &&
    NETCHESSZX_STJ_INFO_BLACK == 10u &&
    NETCHESSZX_COLOR_WHITE == 0u &&
    NETCHESSZX_COLOR_BLACK == 1u &&
    SPECTRUM_GUI_MSG_PACK(SPECTRUM_GUI_MSG_LOAD_FAIL,
                          SPECTRUM_GUI_MSG_KIND_ERROR) == 0x011eu &&
    SPECTRUM_GUI_MSG_PACK(SPECTRUM_GUI_MSG_LOAD_OK,
                          SPECTRUM_GUI_MSG_KIND_INFO) == 0x001cu ? 1 : -1];

static void computer_apply_loaded(const netchesszx_save_meta_t *meta)
    NETCHESSZX_FASTCALL __naked
{
    (void)meta;
#asm
    push hl
    call _computer_load
    ld a,l
    or a
    jr nz,cal_loaded
    pop hl
    ld hl,_setup_restart_requested
    set 0,(hl)
#ifdef SPECTRUM_BOARD_RESTORE_CAN_FAIL
    jr cal_fail
#else
    ld hl,0x011e
    jp _spectrum_gui_notify_msg
#endif
cal_loaded:
    pop hl
    push hl
    ld c,(hl)
    inc hl
    inc hl
    ld a,(hl)
    and 3
    dec a
    ld a,c
    jr z,cal_parity
    inc hl
    ld a,(hl)
    jr cal_have_color
cal_parity:
    and 1
cal_have_color:
#ifdef NETCHESSZX_JOURNAL_HOOK
    ld c,a
    ld a,(_spectrum_stj_info_load+32)
    or a
    ld a,c
    jr z,cal_stj_done
    push af
    ld hl,_spectrum_stj_info_load
    call _app_streq_peer
    push hl
    ld hl,_spectrum_stj_info_load+10
    call _app_streq_peer
    pop bc
    ld a,c
    cp l
    jr z,cal_stj_keep
    pop de
    or a
    ld a,1
    jr nz,cal_stj_done
    dec a
    jr cal_stj_done
cal_stj_keep:
    pop af
cal_stj_done:
#endif
    pop de
    push af
    push de
    ld l,a
    call _netchesszx_session_set_cpu_color
    pop de
    pop af
#ifdef SPECTRUM_BOARD_RESTORE_CAN_FAIL
    push hl
#endif
    push af
    inc sp
    push de
    call _saveload_apply_snapshot
    pop bc
    inc sp
#ifdef SPECTRUM_BOARD_RESTORE_CAN_FAIL
    ld a,l
    pop hl
    or a
    jr nz,cal_ok
    call _netchesszx_session_set_cpu_color
cal_fail:
    ld hl,0x011e
    jp _spectrum_gui_notify_msg
cal_ok:
#endif
    xor a
    ld (_computer_calm),a
    ld (_computer_wood),a
    call _spectrum_gui_moves_header
    ld hl,0x001c
    jp _spectrum_gui_notify_msg
#endasm
}
#endif

#if COMPUTER_PLAY_ASM
#ifndef NETCHESSZX_NEXT_BANKING
#define COMPUTER_PLAY_XFS 1
#else
#define COMPUTER_PLAY_XFS 0
#endif
typedef char computer_play_asm_contract[
    SPECTRUM_STATUS_PLATFORM_BITS(SPECTRUM_STATUS_PLATFORM_COMPUTER) == 0x38 &&
    LOCAL_MOVE_SENT == 2 && LOCAL_KEY_CHAT_SENT == 2 &&
    CONFIRM_DISCONNECT == 1 && CONFIRM_NONE == 0 && KEY_CANCEL == 0x8a ? 1 : -1];

extern void computer_play(void);

static void computer_play_section(void) __naked
{
#asm
    SECTION code_user
    PUBLIC _computer_play
_computer_play:
    EXTERN _computer_wait_frame, _computer_think, _computer_cancel
    call _netchesszx_session_enter_cpu
    push hl
    ld a,0x38
    ld (_status_phase_current),a
    call _netchesszx_session_peer_mark_ready
    ld hl,_taboption_computer_menu
    call _taboption_set_menu
IF COMPUTER_PLAY_XFS
    ld hl,cp_loading
    call _notify_info
ENDIF
    call _computer_load
    ld a,l
    or a
    jp z,cp_failed
    call _spectrum_input_flush_until_release
    call _reset_auto_start
cp_loop:
    ld a,(_setup_restart_requested)
    rra                                 ; SESSION_APP_BEGIN_SETUP_EXIT()
    jp c,cp_leave
    call _computer_wait_frame
    call _app_submit_game_active
    ld a,l
    or a
    jr nz,cp_active
    call _computer_cancel
    jr cp_key
cp_active:
    ld a,(_local_turn)
    or a
    jr z,cp_turn
    call _computer_think                ; THINK: search while the player thinks
    jr cp_key
cp_turn:
    ld hl,_app_workspace
    push hl
    call _spectrum_board_snapshot_save
    pop hl
    push hl
    call _computer_search
    ld a,l
    cp 3
    pop hl
    jp nz,cp_failed
    push hl
    call _send_local_move
    pop bc
    ld a,l
    cp 2
    jp nz,cp_failed
    call _suppress_current_key
    call _spectrum_gui_reset_chat       ; clears the last ANALYSIS
    jr cp_commit
cp_key:
    call _spectrum_input_poll_event
    ; Leave here: the shared exit retires a network game recovery.
    ld a,l
    cp 0x79
    jr nz,cp_local_key
    ld a,(_confirm_action)
    dec a
    jp z,cp_leave
cp_local_key:
    call _process_local_key
    ld a,l
    cp 2
    call z,_notify_local_move_rejected
cp_commit:
    call _session_fact_pending_ply
    jr z,cp_reply
    ld hl,(_local_turn)
    push hl
    ld hl,0
    push hl
    call _apply_pending_local_move
    pop bc
    pop hl
    ld a,(_local_turn)
    cp l
    jr nz,cp_judge
    call _session_fact_game_over
    jp z,cp_failed
    jr cp_reply
cp_judge:
    or a
    call nz,_computer_judge             ; the computer moved
cp_reply:
    ; The computer answers a draw offer, or makes one, from its last judgement.
    ; A restart reloads the engine.
    call _session_computer_reply
    ld a,l
    or a
    jp nz,cp_loop
cp_failed:
    ld hl,cp_unavailable
    call _notify_error
cp_wait:
    call _spectrum_input_poll_event
    ld a,l
    cp 0x8a
    jp z,cp_leave
    call _spectrum_net_runtime_wait_frame_plain
    jr cp_wait
cp_unavailable:
    DEFM "CPU unavailable - BREAK"
    DEFB 0
IF COMPUTER_PLAY_XFS
cp_loading:
    DEFM "Loading CPU..."
    DEFB 0
ENDIF
cp_leave:
IF COMPUTER_PLAY_XFS
    call _spectrum_input_flush_until_release
    call _computer_unload
    ld a,l
    or a
    jp z,cp_failed
ELSE
    call _computer_cancel
ENDIF
    pop hl
    call _netchesszx_session_leave_cpu
    xor a
    ld (_confirm_action),a
    ld hl,_taboption_menu
    call _taboption_set_menu
    call _cursor_hide
    call _movement_hints_clear
    jp _clear_disconnected_session_state
#endasm
}

static void computer_code_compiler_resume(void) __naked
{
#asm
    SECTION code_compiler
#endasm
}
#else
static void computer_play(void) {
    uint8_t key;
    uint16_t saved_identity;
    char *move = restore_snapshot.cells;

    saved_identity = netchesszx_session_enter_cpu();
    status_phase_current =
        SPECTRUM_STATUS_PLATFORM_BITS(SPECTRUM_STATUS_PLATFORM_COMPUTER);
    netchesszx_session_peer_mark_ready();
    taboption_set_menu(taboption_computer_menu);
#ifndef NETCHESSZX_NEXT_BANKING
    notify_info("Loading CPU...");
#endif
    if (!computer_load()) {
        goto failed;
    }
    spectrum_input_flush_until_release();
    reset_auto_start();
    while (!(setup_restart_requested & 1u)) {
        computer_wait_frame();
        key = netchesszx_session_view()->game_status_active;
        if (key && !local_turn) {
            spectrum_board_snapshot_save(&restore_snapshot);
            if (computer_search(&restore_snapshot) != 3u ||
                send_local_move(move) != LOCAL_MOVE_SENT) {
                goto failed;
            }
            suppress_current_key();
            spectrum_gui_reset_chat(); /* clears the last ANALYSIS */
        } else {
            if (key) {
                computer_think();
            } else {
                computer_cancel();
            }
            key = spectrum_input_poll_event();
            /* Leave here: the shared exit retires a network game's recovery. */
            if (key == 'y' && confirm_action == CONFIRM_DISCONNECT) {
                break;
            }
            if (process_local_key(key) == LOCAL_KEY_CHAT_SENT) {
                notify_local_move_rejected();
            }
        }
        if (netchesszx_session_view()->pending_local_ply) {
            key = local_turn;
            apply_pending_local_move(0);
            if (key != local_turn) {
                if (local_turn) { /* the computer moved */
                    computer_judge();
                }
            } else if (!netchesszx_session_view()->game_over) {
                goto failed;
            }
        }
        /* The computer answers a draw offer, or makes one, from its last
           judgement. A restart reloads the engine first. */
        if (!session_computer_reply()) {
            goto failed;
        }
    }
    goto leave;

failed:
    notify_error("CPU unavailable - BREAK");
    while (spectrum_input_poll_event() != KEY_CANCEL) {
        spectrum_net_runtime_wait_frame_plain();
    }
leave:
#ifndef NETCHESSZX_NEXT_BANKING
    spectrum_input_flush_until_release();
    if (!computer_unload()) {
        goto failed;
    }
#else
    computer_cancel();
#endif
    netchesszx_session_leave_cpu(saved_identity);
    confirm_action = CONFIRM_NONE;
    taboption_set_menu(taboption_menu);
    cursor_hide();
    movement_hints_clear();
    clear_disconnected_session_state();
}
#endif
