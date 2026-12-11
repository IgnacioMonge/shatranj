#include "spectrum/overlay/overlay_api.h"
#include "spectrum/lowram_map.h"
#include "spectrum/ui/editor.h"
#include "spectrum/platform/text.h"

#define KEY_UP 0x81u
#define KEY_DOWN 0x82u
#define KEY_LEFT 0x83u
#define KEY_RIGHT 0x84u
#define KEY_HOME 0x88u
#define KEY_END 0x89u
#ifndef local_input
#define INPUT_HISTORY_SIZE 2u
#define INPUT_HISTORY_NONE 0xffu
#define LOCAL_INPUT_MAX ((uint8_t)(NETCHESSZX_LOWRAM_LOCAL_INPUT_SIZE - 1u))
#define INPUT_HISTORY_TEXT_MAX ((uint8_t)((NETCHESSZX_LOWRAM_INPUT_HISTORY_SIZE / INPUT_HISTORY_SIZE) - 1u))

#define local_input ((char *)NETCHESSZX_LOWRAM_LOCAL_INPUT_ADDR)
#define input_history ((char *)NETCHESSZX_LOWRAM_INPUT_HISTORY_ADDR)
#define input_history_slot(index) \
    (input_history + ((uint16_t)(index) * (INPUT_HISTORY_TEXT_MAX + 1u)))
#endif

extern uint8_t local_input_len;
extern uint8_t local_input_cursor;
extern uint8_t local_input_mode;
extern uint8_t input_history_count;
extern uint8_t input_history_pos;
extern uint8_t spectrum_gui_about_visible_state;

/* Classic and Next run input_edit_key_ovl as hand-written Z80, with
   edit_insert_char, edit_backspace, edit_redraw_from, edit_cursor_to and
   the history helpers folded in; INPUT_EDIT_KEY_ASM=0 builds their C, the
   host path and the reference of tests/tools/test_c2asm_input_edit_key_ovl.py. */
#ifndef INPUT_EDIT_KEY_ASM
#if defined(NETCHESSZX_SDCC_IY) && !defined(NETCHESSZX_HOST_TEST) && \
    !defined(NETCHESSZX_SPECTRANEXT)
#define INPUT_EDIT_KEY_ASM 1
#else
#define INPUT_EDIT_KEY_ASM 0
#endif
#endif

static uint8_t input_has_text_ovl(const char *text) __z88dk_fastcall
{
    while (*text != '\0') {
        if (*text != ' ') {
            return 1u;
        }
        ++text;
    }
    return 0u;
}

/* Cells past the text draw as spaces, which also erases a shortened tail. */
static void edit_draw_cell(uint8_t pos, uint8_t cursor) NETCHESSZX_CALLEE
{
    char spec[3];

    if (spectrum_gui_about_visible_state) {
        return;
    }
    spec[0] = (char)pos;
    spec[1] = pos < local_input_len ? local_input[pos] : ' ';
    spec[2] = (char)cursor;
    spectrum_render_input_cell(spec);
}

static void edit_cursor_show(void)
{
    edit_draw_cell(local_input_cursor, 1u);
    spectrum_editor_note_counter();
}

#include "spectrum/ui/chess_promotion.inc"

static void edit_render_impl(void)
{
    uint8_t cursor = local_input_cursor;

    if (spectrum_gui_about_visible_state) {
        return;
    }
    if (local_input_mode == SPECTRUM_EDITOR_PREVIEW) {
        promotion_render();
        return;
    }
    if (cursor > local_input_len) {
        cursor = local_input_len;
    }
    spectrum_render_input(local_input);
    edit_draw_cell(cursor, 1u);
    spectrum_editor_note_counter();
}

#if !INPUT_EDIT_KEY_ASM
static void edit_redraw_from(uint8_t start, uint8_t old_len) NETCHESSZX_CALLEE
{
    uint8_t i;

    for (i = start; i < local_input_len ||
                    (i <= old_len && i <= LOCAL_INPUT_MAX); ++i) {
        edit_draw_cell(i, 0u);
    }
    edit_cursor_show();
}
#endif

static void edit_history_nav_reset(void)
{
    input_history_pos = INPUT_HISTORY_NONE;
}

static void edit_set_text(const char *text) __z88dk_fastcall
{
    uint8_t n = 0u;

    while (n < LOCAL_INPUT_MAX && text[n] != '\0') {
        local_input[n] = text[n];
        ++n;
    }
    local_input[n] = '\0';
    local_input_len = n;
    local_input_cursor = n;
    edit_render_impl();
}

#if !INPUT_EDIT_KEY_ASM
static void edit_insert_char(uint8_t key) __z88dk_fastcall
{
    char c = (char)key;
    uint8_t old_cursor;
    uint8_t old_len;
    uint8_t i;

    if (key < 32u || key >= 127u ||
        local_input_len >= spectrum_editor_max_len()) {
        return;
    }
    old_cursor = local_input_cursor;
    old_len = local_input_len;
    i = (uint8_t)(local_input_len + 1u);
    while (i != local_input_cursor) {
        local_input[i] = local_input[(uint8_t)(i - 1u)];
        --i;
    }
    local_input[local_input_cursor] = c;
    ++local_input_len;
    ++local_input_cursor;
    edit_history_nav_reset();
    if (old_cursor == old_len) {
        edit_draw_cell(old_cursor, 0u);
        edit_cursor_show();
    } else {
        edit_redraw_from(old_cursor, old_len);
    }
}

static void edit_backspace(void)
{
    uint8_t old_len;
    uint8_t i;
    char ch;

    /* NOTE keeps the cursor and deletions out of its "COMMENT: " prompt. */
    if (local_input_cursor <= spectrum_editor_floor()) {
        return;
    }
    old_len = local_input_len;
    i = local_input_cursor;
    do {
        ch = local_input[i];
        local_input[(uint8_t)(i - 1u)] = ch;
        ++i;
    } while (ch != '\0');
    --local_input_cursor;
    --local_input_len;
    edit_history_nav_reset();
    edit_redraw_from(local_input_cursor, old_len);
}

static void edit_cursor_to(uint8_t cursor) __z88dk_fastcall
{
    uint8_t old_cursor = local_input_cursor;

    if (old_cursor != cursor) {
        local_input_cursor = cursor;
        edit_draw_cell(old_cursor, 0u);
        edit_cursor_show();
    }
}

static void edit_history_up(void)
{
    uint8_t index;

    /* NOTE never recalls chat lines. Its position therefore stays NONE,
       which also keeps edit_history_down a no-op there. */
    if (input_history_count == 0u ||
        local_input_mode == SPECTRUM_EDITOR_NOTE) {
        return;
    }
    if (input_history_pos == INPUT_HISTORY_NONE) {
        input_history_pos = 0u;
    } else if ((uint8_t)(input_history_pos + 1u) < input_history_count) {
        ++input_history_pos;
    }
    index = (uint8_t)(input_history_count - 1u - input_history_pos);
    edit_set_text(input_history_slot(index));
}

static void edit_history_down(void)
{
    if (input_history_pos == INPUT_HISTORY_NONE) {
        return;
    }
    if (input_history_pos == 0u) {
        input_history_pos = INPUT_HISTORY_NONE;
        edit_set_text("");
        return;
    }
    --input_history_pos;
    edit_set_text(input_history_slot(input_history_count - 1u - input_history_pos));
}
#endif

uint8_t input_edit_render_ovl(uint8_t *ctx) __z88dk_fastcall
{
    (void)ctx;
    edit_render_impl();
    return 1u;
}

/* Context byte 0: 1 = chat/move line, SPECTRUM_EDITOR_NOTE = NOTE prompt. */
uint8_t input_edit_begin_empty_ovl(uint8_t *ctx) __z88dk_fastcall
{
    local_input_mode = ctx[SPECTRUM_OVL_CTX_INPUT_KEY];
    edit_history_nav_reset();
    edit_set_text(local_input_mode == SPECTRUM_EDITOR_NOTE ?
                  SPECTRUM_EDITOR_NOTE_PROMPT : "");
    return 1u;
}

uint8_t input_edit_stop_clear_ovl(uint8_t *ctx) __z88dk_fastcall
{
    (void)ctx;
    if (local_input_mode == SPECTRUM_EDITOR_PREVIEW) {
        promotion_restore();
    }
    local_input[0] = '\0';
    local_input_len = 0u;
    local_input_cursor = 0u;
    local_input_mode = 0u;
    edit_history_nav_reset();
    spectrum_gui_set_input("");
    return 1u;
}

#if INPUT_EDIT_KEY_ASM
typedef char input_edit_key_layout[
    SPECTRUM_OVL_CTX_INPUT_KEY == 0 && SPECTRUM_EDITOR_PROMOTION_BEGIN == 0x90u &&
    KEY_UP == 0x81u && KEY_DOWN == 0x82u && KEY_LEFT == 0x83u &&
    KEY_RIGHT == 0x84u && KEY_HOME == 0x88u && KEY_END == 0x89u &&
    SPECTRUM_EDITOR_PREVIEW == 2u && SPECTRUM_EDITOR_NOTE == 3u &&
    INPUT_HISTORY_NONE == 0xffu && INPUT_HISTORY_TEXT_MAX + 1u == 32u ? 1 : -1];

/* The C below in Z80. It relies on the editor invariants every writer keeps:
   cursor <= length <= LOCAL_INPUT_MAX and history pos NONE or < count. */
uint8_t input_edit_key_ovl(uint8_t *ctx) __z88dk_fastcall __naked
{
    (void)ctx;
#asm
    call iek_key
    ld l,1
    ret

; Handlers placed before the dispatcher stay in reach of its jr.
iek_promotion:
    ld a,2                  ; SPECTRUM_EDITOR_PREVIEW
    ld (_local_input_mode),a
    xor a
    ld (_local_input_cursor),a
    ld a,5
    ld (_local_input_len),a
    ld a,0xff               ; INPUT_HISTORY_NONE
    ld (_input_history_pos),a
    ld hl,iek_promotion_text
    call _spectrum_gui_notify_persistent
    jp _promotion_render

iek_preview:
    sub 0x81                ; KEY_UP..KEY_RIGHT = 0..3
    cp 4
    ret nc
    rra                     ; carry: KEY_DOWN or KEY_RIGHT
    sbc a,a
    add a,a
    cpl                     ; +1, else -1 (+3 mod 4)
    ld hl,_local_input_cursor
    add a,(hl)
    and 3
    ld (hl),a
    ld e,a
    ld d,0
    ld hl,iek_pieces
    add hl,de
    ld a,(hl)
    ld (NETCHESSZX_LOWRAM_LOCAL_INPUT_ADDR + 4),a
    jp _promotion_render

iek_down:
    ld hl,_input_history_pos
    ld a,(hl)
    inc a
    ret z                   ; NONE
    dec (hl)                ; 0 becomes NONE
    dec a
    jr nz,iek_slot
    ld hl,iek_empty
    jp _edit_set_text
iek_up:
    ld a,(_input_history_count)
    or a
    ret z
    ld c,a
    ld a,(_local_input_mode)
    cp 3                    ; SPECTRUM_EDITOR_NOTE never recalls
    ret z
    ld hl,_input_history_pos
    ld a,(hl)
    inc a                   ; NONE + 1 = 0, below any count
    cp c
    jr nc,iek_slot
    ld (hl),a
; HL = input_history_pos: recall slot count - 1 - pos.
iek_slot:
    ld a,(_input_history_count)
    dec a
    sub (hl)
    ld l,a
    ld h,0
    add hl,hl
    add hl,hl
    add hl,hl
    add hl,hl
    add hl,hl               ; 32-byte slots
    ld de,NETCHESSZX_LOWRAM_INPUT_HISTORY_ADDR
    add hl,de
    jp _edit_set_text

iek_key:
    ld b,(hl)               ; B = key (ctx[0])
    ld a,b
    cp 0x90                 ; SPECTRUM_EDITOR_PROMOTION_BEGIN
    jr z,iek_promotion
    ld a,(_local_input_mode)
    cp 2                    ; SPECTRUM_EDITOR_PREVIEW
    ld a,b
    jr z,iek_preview
    cp 8
    jr z,iek_backspace
    sub 0x81                ; KEY_UP
    jr z,iek_up
    dec a                   ; KEY_DOWN
    jr z,iek_down
    dec a                   ; KEY_LEFT
    jr z,iek_left
    dec a                   ; KEY_RIGHT
    jr z,iek_right
    sub 4                   ; KEY_HOME
    jr z,iek_home
    dec a                   ; KEY_END
    jr z,iek_end
    ld a,b                  ; edit_insert_char: printable keys, while there is room
    cp 32
    ret c
    cp 127
    ret nc
    push bc
    call _spectrum_editor_max_len
    pop de                  ; D = key
    ld a,(_local_input_len)
    cp l
    ret nc
    ld hl,_local_input_len
    inc (hl)
    ld hl,_local_input_cursor
    ld c,(hl)               ; C = old cursor
    inc (hl)
    ld b,a                  ; B = old length
    push bc                 ; redraw old cursor..old length
    sub c
    ld c,a
    inc c                   ; C = bytes from the cursor to the NUL
    ld a,d
    ld e,b
    ld b,0
    ld d,b
    ld hl,NETCHESSZX_LOWRAM_LOCAL_INPUT_ADDR
    add hl,de               ; HL = the NUL
    ld d,h
    ld e,l
    inc de
    lddr                    ; the tail and its NUL move up one
    ld (de),a               ; DE = old cursor
    pop bc
    jr iek_reset_redraw

iek_left:
    call _spectrum_editor_floor
    ld a,(_local_input_cursor)
    cp l
    ret z
    ret c
    dec a
    jr iek_cursor_to
iek_right:
    ld a,(_local_input_cursor)
    ld hl,_local_input_len
    cp (hl)
    ret nc
    inc a
    jr iek_cursor_to
iek_home:
    call _spectrum_editor_floor
    ld a,l
    jr iek_cursor_to
iek_end:
    ld a,(_local_input_len)
iek_cursor_to:
    ld hl,_local_input_cursor
    cp (hl)
    ret z
    ld c,(hl)
    ld (hl),a
    ld b,c                  ; the old cursor cell alone
    jr iek_redraw

iek_backspace:
    call _spectrum_editor_floor
    ld a,l
    ld hl,_local_input_cursor
    cp (hl)
    ret nc                  ; NOTE: never into the prompt
    dec (hl)
    ld e,(hl)
    ld d,0
    ld hl,NETCHESSZX_LOWRAM_LOCAL_INPUT_ADDR
    add hl,de
    ld d,h
    ld e,l
    inc hl
iek_shift_down:
    ld a,(hl)
    ldi
    or a
    jr nz,iek_shift_down
    ld hl,_local_input_len
    ld b,(hl)               ; B = old length
    dec (hl)
    ld a,(_local_input_cursor)
    ld c,a
iek_reset_redraw:
    ld a,0xff               ; INPUT_HISTORY_NONE
    ld (_input_history_pos),a
; edit_redraw_from: cells C..B plain, then the cursor. A length never passes
; the last buffer cell, so its bound is old length + 1 for insert and delete.
iek_redraw:
    push bc
    ld b,0
    push bc
    call _edit_draw_cell    ; callee: pops pos (C) and cursor flag (B)
    pop bc
    ld a,c
    inc c
    cp b
    jr c,iek_redraw
    jp _edit_cursor_show

iek_pieces:
    DEFM "qrbn"
iek_promotion_text:
    DEFM "ARROWS: PIECE  ENTER: SELECT"
iek_empty:
    DEFB 0
#endasm
}
#else
uint8_t input_edit_key_ovl(uint8_t *ctx) __z88dk_fastcall
{
    uint8_t key = ctx[SPECTRUM_OVL_CTX_INPUT_KEY];

    if (key == SPECTRUM_EDITOR_PROMOTION_BEGIN) {
        local_input_mode = SPECTRUM_EDITOR_PREVIEW;
        local_input_cursor = 0u;
        local_input_len = 5u;
        edit_history_nav_reset();
        spectrum_gui_notify_persistent("ARROWS: PIECE  ENTER: SELECT");
        promotion_render();
    } else if (local_input_mode == SPECTRUM_EDITOR_PREVIEW) {
        if (key >= KEY_UP && key <= KEY_RIGHT) {
            local_input_cursor = (uint8_t)((local_input_cursor +
                ((key == KEY_UP || key == KEY_LEFT) ? 3u : 1u)) & 3u);
            local_input[4] = "qrbn"[local_input_cursor];
            promotion_render();
        }
    } else
    if (key == 8u) {
        edit_backspace();
    } else if (key == KEY_LEFT) {
        if (local_input_cursor > spectrum_editor_floor()) {
            edit_cursor_to((uint8_t)(local_input_cursor - 1u));
        }
    } else if (key == KEY_RIGHT) {
        if (local_input_cursor < local_input_len) {
            edit_cursor_to((uint8_t)(local_input_cursor + 1u));
        }
    } else if (key == KEY_UP) {
        edit_history_up();
    } else if (key == KEY_DOWN) {
        edit_history_down();
    } else if (key == KEY_HOME) {
        edit_cursor_to(spectrum_editor_floor());
    } else if (key == KEY_END) {
        edit_cursor_to(local_input_len);
    } else {
        edit_insert_char(key);
    }
    return 1u;
}
#endif

uint8_t input_edit_history_add_ovl(uint8_t *ctx) __z88dk_fastcall
{
    const char *text =
        (const char *)((uint16_t)ctx[SPECTRUM_OVL_CTX_PTR_LO] |
                       ((uint16_t)ctx[SPECTRUM_OVL_CTX_PTR_HI] << 8));
    char *slot;
    uint8_t i;

    if (!input_has_text_ovl(text)) {
        return 1u;
    }
    /* A stored slot is NUL-terminated within it, so a longer text that
       was cut short never matches. */
    if (input_history_count != 0u &&
        spectrum_streq(input_history_slot(input_history_count - 1u), text)) {
        return 1u;
    }
    if (input_history_count < INPUT_HISTORY_SIZE) {
        slot = input_history_slot(input_history_count);
        ++input_history_count;
    } else {
        char *dst = input_history_slot(0u);
        const char *src = input_history_slot(1u);

        for (i = 0u; i <= INPUT_HISTORY_TEXT_MAX; ++i) {
            dst[i] = src[i];
        }
        slot = input_history_slot(INPUT_HISTORY_SIZE - 1u);
    }
    for (i = 0u; i < INPUT_HISTORY_TEXT_MAX && text[i] != '\0'; ++i) {
        slot[i] = text[i];
    }
    slot[i] = '\0';
    return 1u;
}
