#ifndef SPECTRUM_STUDY_SOURCE_IMPL_H
#define SPECTRUM_STUDY_SOURCE_IMPL_H
#include "spectrum/study/panel.h"
#include "spectrum/config/session.h"
#ifndef STUDY_SOURCE_PGN
static uint16_t word(const uint8_t *p) __z88dk_fastcall
{
    return (uint16_t)p[0] | ((uint16_t)p[1] << 8);
}
#endif

/* Packed in one register: action low byte, phase high byte. */
#if !STUDY_ASM_KERNELS
static uint8_t request_packed(uint16_t action_phase) __z88dk_fastcall
{
    spectrum_study_t *w = SPECTRUM_STUDY_CONTEXT(0);
    w->phase = (uint8_t)(action_phase >> 8);
    w->owner = STUDY_SOURCE;
    w->request = (uint8_t)action_phase;
    return 1u;
}
#define request(action, phase) \
    request_packed((uint16_t)((action) | ((uint16_t)(phase) << 8)))

/* Setup's NOTES or INFO keeps the game's split panel: the moves area above
   and CHAT below (the STUDY overlay then keeps CHAT's title and rule). */
static void panel_rows(void)
{
    spectrum_study_t *w = SPECTRUM_STUDY_CONTEXT(0);
    uint8_t split = (uint8_t)(netchesszx_review_flags &
                              (NETCHESSZX_REVIEW_NOTES | NETCHESSZX_REVIEW_INFO));

    w->panel_neg_rows = split ? (uint16_t)(0u - NETCHESSZX_MOVE_ROWS)
                              : (uint16_t)(0u - STUDY_PANEL_ROWS);
    w->panel_neg_half = split ? (uint16_t)(0u - NETCHESSZX_MOVE_ROWS / 2u)
                              : (uint16_t)(0u - STUDY_PANEL_ROWS / 2u);
    if (netchesszx_review_flags & NETCHESSZX_REVIEW_INFO) {
        w->chat = STUDY_CHAT_INFO | STUDY_CHAT_FRESH;
    }
}

static uint8_t failure(uint8_t error) __z88dk_fastcall
{
    spectrum_study_t *w = SPECTRUM_STUDY_CONTEXT(0);
    w->error = error;
    w->ui_phase = 8u;
    w->request = STUDY_UI;
    return 1u;
}

static void move_text(uint16_t packed)
{
    spectrum_study_t *w = SPECTRUM_STUDY_CONTEXT(0);
    uint8_t from = NETCHESSZX_JOURNAL_FROM(packed);
    uint8_t to = NETCHESSZX_JOURNAL_TO(packed);
    uint8_t promo = NETCHESSZX_JOURNAL_PROMO(packed);

    w->record.packed[0] = (uint8_t)packed;
    w->record.packed[1] = (uint8_t)(packed >> 8);
    w->move[0] = (char)('a' + (from & 7u));
    w->move[1] = (char)('8' - (from >> 3));
    w->move[2] = (char)('a' + (to & 7u));
    w->move[3] = (char)('8' - (to >> 3));
    w->move[4] = promo ? "qrbn"[promo - 1u] : '\0';
    w->move[5] = '\0';
}

static uint8_t io(uint8_t op, uint8_t len,
                   uint32_t offset, uint8_t phase) NETCHESSZX_CALLEE
{
    spectrum_study_t *w = SPECTRUM_STUDY_CONTEXT(0);
    w->io_op = op;
    w->io_len = len;
    w->io_offset = offset;
    return request(STUDY_IO, phase);
}
#else
typedef char study_source_asm_contract[
    offsetof(spectrum_study_t, io_offset) == 180u &&
    offsetof(spectrum_study_t, request) == 198u &&
    offsetof(spectrum_study_t, owner) == 199u &&
    offsetof(spectrum_study_t, phase) == 200u &&
    offsetof(spectrum_study_t, ui_phase) == 201u &&
    offsetof(spectrum_study_t, io_op) == 204u &&
    offsetof(spectrum_study_t, io_len) == 205u &&
    offsetof(spectrum_study_t, pgn_op) == 209u &&
    offsetof(spectrum_study_t, error) == 211u &&
    offsetof(spectrum_study_t, record) == 411u &&
    offsetof(spectrum_study_t, move) == 426u &&
    offsetof(spectrum_study_t, panel_neg_rows) == 432u &&
    offsetof(spectrum_study_t, panel_neg_half) == 434u &&
    offsetof(spectrum_study_t, chat) == 439u &&
    STUDY_UI == 1u && STUDY_SOURCE == 2u && STUDY_IO == 3u &&
    STUDY_PGN == 12u &&
    NETCHESSZX_REVIEW_NOTES == 0x10u && NETCHESSZX_REVIEW_INFO == 0x20u &&
    STUDY_CHAT_INFO == 1u && STUDY_CHAT_FRESH == 4u &&
    NETCHESSZX_MOVE_ROWS == 7u && STUDY_PANEL_ROWS == 19u ? 1 : -1];

static uint8_t request_packed(uint16_t action_phase) __z88dk_fastcall __naked
{
    (void)action_phase;
#asm
    ld de,_spectrum_study_ws + 198
    ld a,l
    ld (de),a
    inc de
    ld a,2
    ld (de),a
    inc de
    ld a,h
    ld (de),a
    ld l,1
    ret
#endasm
}
#define request(action, phase) \
    request_packed((uint16_t)((action) | ((uint16_t)(phase) << 8)))

/* Setup's NOTES or INFO keeps the game's split panel: the moves area above
   and CHAT below (the STUDY overlay then keeps CHAT's title and rule). */
static void panel_rows(void) __naked
{
#asm
    ld a,(_netchesszx_review_flags)
    ld c,a
    and 0x30
    ld hl,0xffed
    ld de,0xfff7
    jr z,pr_store
    ld l,0xf9
    ld e,0xfd
pr_store:
    ld (_spectrum_study_ws + 432),hl
    ex de,hl
    ld (_spectrum_study_ws + 434),hl
    bit 5,c
    ret z
    ld a,5
    ld (_spectrum_study_ws + 439),a
    ret
#endasm
}

static uint8_t failure(uint8_t error) __z88dk_fastcall __naked
{
    (void)error;
#asm
    ld a,l
    ld (_spectrum_study_ws + 211),a
    ld a,8
    ld (_spectrum_study_ws + 201),a
    ld a,1
    ld (_spectrum_study_ws + 198),a
    ld l,a
    ret
#endasm
}

static void move_text(uint16_t packed) __naked
{
    (void)packed;
#asm
    pop bc
    pop hl
    push hl
    push bc
    ld (_spectrum_study_ws + 411),hl
    ld de,_spectrum_study_ws + 426
    ld b,h
    ld a,l
    call mt_sq
    add hl,hl
    add hl,hl
    ld a,h
    call mt_sq
    ld a,b
    rrca
    rrca
    rrca
    rrca
    and 7
    jr z,mt_end
    ld c,a
    ld b,0
    ld hl,mt_promos - 1
    add hl,bc
    ld a,(hl)
mt_end:
    ld (de),a
    inc de
    xor a
    ld (de),a
    ret
mt_sq:
    ld c,a
    and 7
    add a,0x61
    ld (de),a
    inc de
    ld a,c
    rrca
    rrca
    rrca
    and 7
    ld c,a
    ld a,0x38
    sub c
    ld (de),a
    inc de
    ret
mt_promos:
    DEFM "qrbn"
#endasm
}

static uint8_t io(uint8_t op, uint8_t len,
                   uint32_t offset, uint8_t phase) NETCHESSZX_CALLEE __naked
{
    (void)op;
    (void)len;
    (void)offset;
    (void)phase;
#asm
    pop bc
    pop hl
    ld (_spectrum_study_ws + 204),hl
    pop hl
    ld (_spectrum_study_ws + 180),hl
    pop hl
    ld (_spectrum_study_ws + 182),hl
    pop de
    dec sp
    push bc
    ld h,e
    ld l,3
    jp _request_packed
#endasm
}
#endif

/* Unpadded and monotonic: later shorter texts use spectrum_gui_set_status*. */
static void progress(uint16_t done)
{
    spectrum_study_t *w = SPECTRUM_STUDY_CONTEXT(0);
    char buf[32];
    char *end = spectrum_append_text(buf, "VALIDATING GAME... ");

#ifdef STUDY_SOURCE_PGN
    (void)w;
    spectrum_append_u16(end, done);
#else
    end = spectrum_append_u16(end, done);
    *end++ = '/';
    spectrum_append_u16(end, w->count);
#endif
    spectrum_render_status(buf);
}

#ifdef STUDY_SOURCE_PGN
#if !STUDY_ASM_KERNELS
static uint8_t pgn(uint8_t op, uint8_t phase)
{
    spectrum_study_t *w = SPECTRUM_STUDY_CONTEXT(0);
    w->pgn_op = op;
    return request(STUDY_PGN, phase);
}
#else
static uint8_t pgn(uint8_t op, uint8_t phase) __naked
{
    (void)op;
    (void)phase;
#asm
    pop bc
    pop hl
    push hl
    push bc
    ld a,l
    ld (_spectrum_study_ws + 209),a
    ld l,12
    jp _request_packed
#endasm
}
#endif
#endif

/* PLAY > GOTO, which the review UI requests here (owner STUDY_UI) because
   STUDY has no room for it. Up to three digits on the input row, DELETE
   drops the last, BREAK, EDIT or TAB cancel, ENTER goes to the position
   after White's move n (ply 2n-1; 0 is the start). An unavailable move
   stays in the field for correction.
   The walk starts from the nearest of the start (RESET), the end (RESTORE)
   or here, and continues in STUDY's phase 7; nothing to do returns to the
   key wait. */
#ifndef STUDY_SOURCE_PGN
#if STUDY_ASM_KERNELS
typedef char study_goto_asm_contract[
    offsetof(spectrum_study_t, total) == 194 &&
    offsetof(spectrum_study_t, cursor) == 196 &&
    offsetof(spectrum_study_t, request) == 198 &&
    offsetof(spectrum_study_t, ui_phase) == 201 &&
    offsetof(spectrum_study_t, result) == 202 &&
    offsetof(spectrum_study_t, key_held) == 219 &&
    offsetof(spectrum_study_t, input) == 347 &&
    offsetof(spectrum_study_t, target) == 436 &&
    offsetof(spectrum_study_t, jump) == 438 &&
    STUDY_UI == 1 && STUDY_RESET == 4 && STUDY_RESTORE == 10 &&
    SPECTRUM_GUI_KEY_MENU == 0x90 ? 1 : -1];

/* DE is the digits' end (input + 0..3); the low byte tells how many. The
   parse fits 16 bits (n <= 999), so 2t - c borrows only when the start is
   nearer, and 2t - c - total - 1 only when the end is not. */
static uint8_t goto_prompt(void) __naked
{
#asm
    ld hl,gp_text
    call _spectrum_render_input
    ld de,_spectrum_study_ws + 347
    ld a,2
    ld (_spectrum_study_ws + 201),a
gp_keep:
    push de
gp_wait:
    call _spectrum_frame_wait
    call _spectrum_key_poll
    ld a,l
    ld hl,_spectrum_study_ws + 219
    cp (hl)
    jr z,gp_wait
    ld (hl),a
    or a
    jr z,gp_wait
    pop de
    cp 13
    jr z,gp_enter
    cp 8
    jr z,gp_delete
    cp 27
    jr z,gp_ui
    cp 0x8a
    jr z,gp_ui
    cp 0x90
    jr z,gp_ui
    ld b,a
    sub '0'
    cp 10
    jr nc,gp_keep
    ld a,e
    cp +((_spectrum_study_ws + 350) & 0xff)
    jr z,gp_keep
    ld a,b
    ld (de),a
    ld a,e
    inc de
    jr gp_cell
gp_delete:
    ld a,e
    cp +((_spectrum_study_ws + 347) & 0xff)
    jr z,gp_keep
    dec de
    ld a,e
    ld b,' '
gp_cell:
    sub +((_spectrum_study_ws + 347 - 11) & 0xff)
    ld c,a
    push de
    ld hl,0
    push hl
    push bc
    add hl,sp                  ; column, glyph, zero cursor mode
    call _spectrum_render_input_cell
    pop bc
    pop bc
    jr gp_wait
gp_ui:
    ld a,1
gp_request:
    ld (_spectrum_study_ws + 198),a
    ld hl,gp_text + 11
    call _spectrum_render_input
    ld l,1
    ret
gp_enter:
    ld a,e
    cp +((_spectrum_study_ws + 347) & 0xff)
    jr z,gp_ui
    xor a
    ld (de),a
    ld hl,0
    ld b,h                     ; the prefix before each digit fits in C (0..99)
    ld de,_spectrum_study_ws + 347
gp_parse:
    ld a,(de)
    sub '0'
    jr c,gp_ply
    inc de
    ld c,l
    add hl,hl
    add hl,hl
    add hl,bc
    add hl,hl
    ld c,a
    add hl,bc
    jr gp_parse
gp_ply:
    add hl,hl
    ld a,h
    or l
    jr z,gp_bound
    dec hl
gp_bound:
    ld bc,(_spectrum_study_ws + 194)
    push hl
    scf
    sbc hl,bc                  ; carry if the requested ply <= total
    pop hl
    jp nc,gp_keep              ; DE still points to the end of the digits
    ld (_spectrum_study_ws + 436),hl
    ld de,(_spectrum_study_ws + 196)
    or a
    sbc hl,de
    jr z,gp_ui
    ld a,1
    ld (_spectrum_study_ws + 438),a
    ld a,7
    ld (_spectrum_study_ws + 201),a
    add hl,de
    add hl,hl
    sbc hl,de
    jr c,gp_start
    scf
    sbc hl,bc
    jr c,gp_here
    ld h,b
    ld l,c
    ld a,10
    jr gp_anchor
gp_start:
    ld hl,0
    ld a,4
gp_anchor:
    ld (_spectrum_study_ws + 196),hl
    jr gp_request
gp_here:
    ld a,1
    ld (_spectrum_study_ws + 202),a
    jr gp_request
gp_text:
    DEFM "GOTO MOVE: "
    DEFB 0
#endasm
}
#else
static uint8_t goto_prompt(void)
{
    spectrum_study_t *w = SPECTRUM_STUDY_CONTEXT(0);
    uint8_t len = 0u;
    char cell[3] = {0, 0, 0};
    uint16_t ply = 0u;
    uint8_t k;

    spectrum_render_input("GOTO MOVE: ");
    for (;;) {
        spectrum_frame_wait();
        k = spectrum_key_poll();
        if (k == w->key_held) {
            continue;
        }
        w->key_held = k;
        if (k == 13u) {
            uint8_t i;
            ply = 0u;
            for (i = 0; i < len; ++i) {
                ply = (uint16_t)(ply * 10u + (uint8_t)(w->input[i] - '0'));
            }
            if (ply) {
                ply = (uint16_t)(ply + ply - 1u);
            }
            if (ply <= w->total) {
                break;
            }
        } else if (k == 8u && len) {
            cell[0] = (char)(11u + --len);
            cell[1] = ' ';
            spectrum_render_input_cell(cell);
        } else if (k == 27u || k == 0x8au || k == SPECTRUM_GUI_KEY_MENU) {
            len = 0u;
            break;
        } else if ((uint8_t)(k - '0') < 10u && len < 3u) {
            cell[0] = (char)(11u + len);
            cell[1] = (char)k;
            w->input[len++] = k;
            spectrum_render_input_cell(cell);
        }
    }
    spectrum_render_input("");
    w->ui_phase = 2u;
    k = STUDY_UI;
    if (len) {
        w->target = ply;
        if (ply != w->cursor) {
            w->jump = 1u;
            w->ui_phase = 7u;
            ply = (uint16_t)(ply + ply);
            if (ply < w->cursor) {
                w->cursor = 0u;
                k = STUDY_RESET;
            } else if ((uint16_t)(ply - w->cursor) > w->total) {
                w->cursor = w->total;
                k = STUDY_RESTORE;
            } else {
                w->result = 1u; /* no board effect: the walk starts here */
            }
        }
    }
    w->request = k;
    return 1u;
}
#endif

#endif /* !STUDY_SOURCE_PGN: REVIEW owns both formats' GOTO prompt */
#endif
