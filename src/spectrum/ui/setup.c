#include "spectrum/ui/setup.h"
#include "spectrum/app/setup_ports.h"
#include "spectrum/config/setup_menu.h"
#include "spectrum/config/session.h"
#include "spectrum/ui/gui.h"
#include "spectrum/ui/board_view.h"
#include "spectrum/ui/presentation.h"
#include "spectrum/board3d_caps.h"
#if defined(NETCHESSZX_BOARD_3D) && !defined(NETCHESSZX_HOST_SESSION_TEST)
#include "spectrum/ui/render.h"
#endif
#include "spectrum/platform/input.h"
#include "common/ui_messages.h"

#define setup_focus_choice spectrum_setup_view.focus_choice
#define setup_focus_board_theme spectrum_setup_view.focus_board_theme
#define setup_defined_mask spectrum_setup_view.defined_mask
#define setup_visible_mask spectrum_setup_view.visible_mask
#define setup_edit_row spectrum_setup_view.edit_row
#define setup_focus_color setup_focus_choice[SETUP_CHOICE_COLOR]
#define setup_focus_piece_set setup_focus_choice[SETUP_CHOICE_SET]

/* Resident ASM operations own writes to the phase-shared storage. */
void spectrum_setup_set_visible(uint16_t mask) NETCHESSZX_FASTCALL;
void spectrum_setup_accept_set(void);
void spectrum_setup_sync_visuals(void);

#ifdef NETCHESSZX_HOST_SESSION_TEST
/* Host session tests link Setup without the resident dispatcher, whose
   QAOP/5-8 arrow aliases the application's keys still use. */
uint8_t netchesszx_setup_nav_key_alias(uint8_t key);
uint8_t netchesszx_setup_nav_key_alias(uint8_t key)
{
    if (key == '5' || key == 'o') {
        return 0x83u;
    }
    if (key == '6' || key == 'a') {
        return 0x82u;
    }
    if (key == '7' || key == 'q') {
        return 0x81u;
    }
    if (key == '8' || key == 'p') {
        return 0x84u;
    }
    return key;
}

/* Host session tests link Setup without the application: no browser or help. */
uint8_t spectrum_setup_review(uint8_t key) { (void)key; return 0u; }
void spectrum_setup_help(void) {}
void spectrum_setup_info(uint8_t mode) { (void)mode; }
uint8_t spectrum_help_active(void) { return 0u; }
uint8_t spectrum_help_open(uint8_t page) NETCHESSZX_FASTCALL { (void)page; return 0u; }
uint8_t spectrum_help_step(uint8_t key) NETCHESSZX_FASTCALL { (void)key; return 0u; }
void spectrum_help_close(void) {}
#endif

#define notify_error(text) spectrum_gui_notify((text), 1u)
#define notify_error_msg(id) spectrum_gui_notify_msg(SPECTRUM_GUI_MSG_PACK((id), SPECTRUM_GUI_MSG_KIND_ERROR))

static void session_setup_sync_board_view(void)
{
    spectrum_gui_set_board_view(setup_focus_color);
}

#ifndef SETUP_STEP_ASM
#if defined(NETCHESSZX_SDCC_IY) && !defined(NETCHESSZX_HOST_TEST)
#define SETUP_STEP_ASM 1
#else
#define SETUP_STEP_ASM 0
#endif
#endif

#if SETUP_STEP_ASM
#ifdef NETCHESSZX_NEXT
#define SETUP_STEP_ASM_NEXT 1
#else
#define SETUP_STEP_ASM_NEXT 0
#endif
#if defined(NETCHESSZX_BOARD_3D) && !defined(NETCHESSZX_HOST_SESSION_TEST)
#define SETUP_STEP_ASM_3D 1
#else
#define SETUP_STEP_ASM_3D 0
#endif

typedef char spectrum_setup_step_check[
    offsetof(spectrum_setup_view_t, focus_choice) + SETUP_CHOICE_COLOR == 9u &&
    offsetof(spectrum_setup_view_t, focus_choice) + SETUP_CHOICE_SET == 12u &&
    offsetof(spectrum_setup_view_t, focus_board_theme) == 14u &&
    offsetof(spectrum_setup_view_t, defined_mask) == 15u &&
    offsetof(spectrum_setup_view_t, visible_mask) == 17u &&
    offsetof(spectrum_setup_view_t, edit_row) == 21u &&
    sizeof(spectrum_setup_view.defined_mask) == 2u &&
    sizeof(spectrum_setup_view.visible_mask) == 2u &&
    sizeof(netchesszx_timezone) == 1u &&
    sizeof(netchesszx_board_theme_index) == 1u &&
    sizeof(netchesszx_piece_set_index) == 1u &&
    NETCHESSZX_SETUP_CTX_KEY == 0u && NETCHESSZX_SETUP_CTX_FORCE_LO == 1u &&
    NETCHESSZX_SETUP_CTX_FORCE_HI == 2u && NETCHESSZX_SETUP_CTX_CLEAR_FROM == 3u &&
    NETCHESSZX_SETUP_CTX_ACTION == 4u && NETCHESSZX_SETUP_CTX_NOTICE == 5u &&
    NETCHESSZX_SETUP_CTX_FLAGS == 6u &&
    NETCHESSZX_SETUP_FLAG_RENDER == 0x01u && NETCHESSZX_SETUP_FLAG_PAINT == 0x02u &&
    NETCHESSZX_SETUP_FLAG_EDIT == 0x04u && NETCHESSZX_SETUP_FLAG_SUPPRESS == 0x08u &&
    NETCHESSZX_SETUP_FLAG_TIME_UI == 0x10u &&
    NETCHESSZX_SETUP_FLAG_ACTION_UI == 0x20u && NETCHESSZX_SETUP_FLAG_VIEW == 0x40u &&
    NETCHESSZX_SETUP_ACTION_SET == 2u && NETCHESSZX_SETUP_ACTION_START == 3u &&
    NETCHESSZX_SETUP_ACTION_SAVE == 4u && NETCHESSZX_SETUP_ACTION_TIMEZONE == 5u &&
    NETCHESSZX_SETUP_ACTION_REVIEW == 6u && NETCHESSZX_SETUP_ACTION_HELP == 7u &&
    NETCHESSZX_SETUP_ACTION_INFO == 8u &&
    SETUP_MASK_BOARD == 0x0080u && SETUP_MASK_SET == 0x0100u &&
    SETUP_MASK_ALL == 0x0fffu &&
    SETUP_ROW_LINK_FIRST == 1u && SETUP_ROW_LINK_SECOND == 2u &&
    SETUP_ROW_TIME == 4u && SETUP_CLEAR_NONE == 0xffu &&
    SPECTRUM_GUI_MSG_PACK(SPECTRUM_GUI_MSG_SAVE_FAIL, SPECTRUM_GUI_MSG_KIND_ERROR) == 0x011du &&
    SPECTRUM_GUI_MSG_PACK(SPECTRUM_GUI_MSG_SETUP_KEYS, SPECTRUM_GUI_MSG_KIND_INFO) == 0x0033u &&
    SPECTRUM_GUI_MSG_PACK(SPECTRUM_GUI_MSG_BAD_IP, SPECTRUM_GUI_MSG_KIND_ERROR) == 0x0129u &&
    SPECTRUM_GUI_MSG_PACK(SPECTRUM_GUI_MSG_INVALID_MQTT_ROOM, SPECTRUM_GUI_MSG_KIND_ERROR) == 0x012bu &&
    SPECTRUM_GUI_MSG_PACK(SPECTRUM_GUI_MSG_BAD_PORT, SPECTRUM_GUI_MSG_KIND_ERROR) == 0x012au &&
    SPECTRUM_GUI_MSG_PACK(SPECTRUM_GUI_MSG_BAD_TIMEZONE, SPECTRUM_GUI_MSG_KIND_ERROR) == 0x0128u
    ? 1 : -1];

/* The #else C in Z80, with session_setup_save, session_setup_apply_set and
   session_setup_notice folded in. IX frame: (ix-2) key, (ix-1) timezone and
   (ix-4) visible mask from entry; (ix-6) notice, (ix-5) flags, (ix-8) clear
   row, (ix-7) action and (ix-10) force mask as DISPATCH left them; then the
   computed visible mask on top. View and context bytes are read and written
   at the same points around every call as the C does. */
uint8_t spectrum_setup_step(uint8_t key) NETCHESSZX_FASTCALL __naked
{
    (void)key;
#asm
    EXTERN _netchesszx_asm_enter_ix_hl
    EXTERN _netchesszx_asm_leave_ix
    call _netchesszx_asm_enter_ix_hl
    ld a,(_netchesszx_timezone)
    ld h,a
    push hl                             ; (ix-2) key, (ix-1) timezone
    ld hl,(_spectrum_setup_view + 17)
    push hl                             ; (ix-4) visible mask
    call _spectrum_help_active
    ld a,l
    or a
    jr z,sstep_dispatch
    ld l,(ix-2)
    call _spectrum_help_step
    ld a,l
    or a
    call z,_spectrum_setup_redraw
    jp sstep_suppress
sstep_dispatch:
    ld l,(ix-2)
    call _netchesszx_setup_dispatch_overlay
    ld a,l
    or a
    jr nz,sstep_loaded
    inc a
    push af                             ; is_error = 1
    inc sp
    ld hl,_spectrum_app_overlay_load_error
    push hl
    call _spectrum_gui_notify
    pop af
    inc sp
    jp sstep_zero
sstep_loaded:
    ld hl,NETCHESSZX_LOWRAM_OVERLAY_CONTEXT_ADDR + 1
    ld e,(hl)
    inc hl
    ld d,(hl)                           ; DE = force mask
    inc hl
    ld c,(hl)                           ; C = clear row
    inc hl
    ld b,(hl)                           ; B = action
    inc hl
    ld a,(hl)
    inc hl
    ld h,(hl)
    ld l,a
    push hl                             ; (ix-6) notice, (ix-5) flags
    push bc                             ; (ix-8) clear row, (ix-7) action
    push de                             ; (ix-10) force mask
    ld a,b
    ld l,(ix-2)
    cp 3                                ; START
    jr nz,sstep_not_start
    call _spectrum_setup_start
    jp _netchesszx_asm_leave_ix
sstep_not_start:
    cp 6                                ; REVIEW
    jr nz,sstep_not_review
    call _spectrum_setup_review
    jp _netchesszx_asm_leave_ix
sstep_not_review:
    cp 7                                ; HELP
    jr nz,sstep_not_help
    call _spectrum_setup_help
    jp sstep_suppress
sstep_not_help:
    cp 8                                ; INFO (0=ABOUT, 1=UPDATE)
    jr nz,sstep_not_info
    ld l,(ix-6)                         ; notice = mode
    call _spectrum_setup_info
    jp sstep_suppress
sstep_not_info:
    cp 4                                ; SAVE
    jp z,sstep_save
    cp 5                                ; TIMEZONE
    jr nz,sstep_visible
    ld l,(ix-1)
    call _spectrum_setup_apply_timezone
sstep_visible:
    bit 0,(ix-5)                        ; RENDER, except SET
    jr z,sstep_theme
    ld a,(ix-7)
    cp 2
    jr z,sstep_theme
    ld hl,(_spectrum_setup_view + 15)
    call _netchesszx_setup_compute_visible
    push hl                             ; the visible mask for the render
    ld hl,NETCHESSZX_LOWRAM_OVERLAY_CONTEXT_ADDR
    ld a,(ix-2)
    ld (hl),a                           ; KEY
    inc hl
    ld a,(ix-10)
    ld (hl),a                           ; FORCE_LO
sstep_theme:
    bit 7,(ix-10)                       ; the BOARD row
    jr z,sstep_paint
    ld a,(_spectrum_setup_view + 14)
    ld hl,_netchesszx_board_theme_index
    cp (hl)
    jr z,sstep_paint
    push af
    inc sp
    call _netchesszx_board_theme_apply
    inc sp
IF SETUP_STEP_ASM_NEXT
    call _spectrum_gui_restore_board_area
ENDIF
sstep_paint:
IF SETUP_STEP_ASM_3D
    bit 6,(ix-5)                        ; VIEW
    call nz,_spectrum_next_3d_apply_setup_view
ENDIF
    bit 1,(ix-5)                        ; PAINT
    call nz,_netchesszx_setup_paint_attrs
    ld a,(ix-7)
    cp 2                                ; SET
    jp z,sstep_set
    bit 0,(ix-5)                        ; RENDER
    jr z,sstep_edit
    ld l,(ix-4)
    ld h,(ix-3)
    call _spectrum_setup_set_visible
    pop hl                              ; HL = the computed visible mask
    ld e,(ix-10)
    ld d,(ix-9)
    ld b,(ix-8)
    ld c,0
    call srender
sstep_edit:
    bit 2,(ix-5)                        ; EDIT
    jr z,sstep_time
    ld hl,(_spectrum_setup_view + 21)
    ld a,l
    cp 4                                ; the TIME row
    jr z,sstep_time
    ld h,0
    call _netchesszx_setup_render_edit_line
sstep_time:
    ld a,(ix-5)
    rra
    jr c,sstep_sync                     ; RENDER drew TIME and ACTION
    and 0x18                            ; TIME_UI or ACTION_UI, shifted
    call nz,_netchesszx_setup_time_ui
sstep_sync:
    call _session_setup_sync_board_view
    ld a,(ix-6)
    cp 7
    jr nc,sstep_flag                    ; no such notice
    add a,a
    ld e,a
    ld d,0
    ld hl,sstep_notices
    add hl,de
    ld a,(hl)
    inc hl
    ld h,(hl)
    ld l,a
    or h
    call nz,_spectrum_gui_notify_msg
sstep_flag:
    bit 3,(ix-5)                        ; SUPPRESS
    jr z,sstep_zero
sstep_suppress:
    ld l,(ix-2)
    call _spectrum_input_suppress_until_release
sstep_zero:
    ld l,0
    jp _netchesszx_asm_leave_ix

sstep_set:
    ld hl,(_spectrum_setup_view + 12)
    call _spectrum_setup_preview_piece_set
    ld a,(_netchesszx_piece_set_index)
    ld hl,_spectrum_setup_view + 12
    cp (hl)
    jr nz,sstep_set_other               ; a set that did not load
    call _spectrum_setup_accept_set
    jr sstep_set_render
sstep_set_other:
    call _spectrum_setup_sync_visuals
sstep_set_render:
    ld hl,(_spectrum_setup_view + 15)
    call _netchesszx_setup_compute_visible
    ld de,0x0100                        ; the SET row
    ld bc,0xff00                        ; CLEAR_NONE, not full
    call srender
    jr sstep_suppress

sstep_save:
    ld hl,(_spectrum_setup_view + 17)
    push hl                             ; visible mask
    ld hl,(_spectrum_setup_view + 15)
    push hl                             ; defined mask
    call _netchesszx_setup_time_commit
    ld a,l
    or a
    jr z,sstep_zero
    call _spectrum_setup_save_config
    pop de                              ; DE = defined mask
    ld (NETCHESSZX_LOWRAM_OVERLAY_CONTEXT_ADDR + 1),de
    ld a,l
    push af                             ; A = saved
    or 2
    bit 6,d                             ; COMPUTER SAVE keeps its mode.
    jr nz,sstep_save_special
    bit 4,d                             ; defined bit 12
    jr z,sstep_save_init
sstep_save_special:
    or 4
sstep_save_init:
    push de
    ld l,a
    call _netchesszx_setup_time_init
    pop hl
    bit 4,h
    call nz,_netchesszx_setup_compute_visible
    pop af
    pop hl                              ; HL = visible mask
    push af
    call _spectrum_setup_set_visible
    call _netchesszx_setup_time_ui
    pop af
    or a
    jr nz,sstep_suppress
    ld hl,0x011d                        ; SAVE FAIL, error
    call _spectrum_gui_notify_msg
    jr sstep_suppress

; C = full, B = clear row, DE = force mask, HL = visible.
srender:
    ld a,b
    dec a
    jr nz,srender_dirty
    ld a,(_spectrum_setup_view + 17)
    and 2
    jr z,srender_dirty
    ; LINK_FIRST with LINK shown clears from LINK_SECOND. SDCC drops the C
    ; force bit 1 clear (no store), so the LINK row stays dirty here too.
    inc b
srender_dirty:
    ld a,(_spectrum_setup_view + 17)
    xor l
    or e
    ld e,a
    ld a,(_spectrum_setup_view + 18)
    xor h
    or d
    ld d,a
    push bc                             ; full, clear row
    push de                             ; force mask
    call _spectrum_setup_set_visible
    call _netchesszx_setup_render_overlay
    pop af
    pop af
    ld hl,0x00ff
    call _netchesszx_setup_render_edit_line
    jp _netchesszx_setup_time_ui

sstep_notices:
    defw 0, 0x0033, 0, 0x0129, 0x012b, 0x012a, 0x0128
#endasm
}

/* The #else C below: both end in a full render, then the board view. */
void spectrum_setup_open(uint8_t flags) NETCHESSZX_FASTCALL __naked
{
    (void)flags;
#asm
    push hl                             ; L = flags
    call _spectrum_help_close
    pop hl
    call _netchesszx_setup_time_init
    ld a,(_spectrum_setup_view + 14)
    push af
    inc sp
    call _netchesszx_board_theme_apply
    inc sp
    ld hl,(_spectrum_setup_view + 15)
    call _netchesszx_setup_compute_visible
    ld de,0                             ; no forced row
    jr ssetup_full
#endasm
}

void spectrum_setup_redraw(void) __naked
{
#asm
    ld hl,(_spectrum_setup_view + 15)
    call _netchesszx_setup_compute_visible
    push hl
    call _spectrum_setup_sync_visuals
    ld a,0x30                           ; TIME_UI and ACTION_UI
    ld (NETCHESSZX_LOWRAM_OVERLAY_CONTEXT_ADDR + 6),a
    pop hl
    ld de,0x0fff                        ; every row
ssetup_full:
    ld bc,0xff01                        ; CLEAR_NONE, full
    call srender
    jp _session_setup_sync_board_view
#endasm
}
#else
static const uint16_t setup_notice_messages[] = {
    0u,
    SPECTRUM_GUI_MSG_PACK(SPECTRUM_GUI_MSG_SETUP_KEYS, SPECTRUM_GUI_MSG_KIND_INFO),
    0u, /* Pending is handled by the initiating action, not a new notice. */
    SPECTRUM_GUI_MSG_PACK(SPECTRUM_GUI_MSG_BAD_IP, SPECTRUM_GUI_MSG_KIND_ERROR),
    SPECTRUM_GUI_MSG_PACK(SPECTRUM_GUI_MSG_INVALID_MQTT_ROOM, SPECTRUM_GUI_MSG_KIND_ERROR),
    SPECTRUM_GUI_MSG_PACK(SPECTRUM_GUI_MSG_BAD_PORT, SPECTRUM_GUI_MSG_KIND_ERROR),
    SPECTRUM_GUI_MSG_PACK(SPECTRUM_GUI_MSG_BAD_TIMEZONE, SPECTRUM_GUI_MSG_KIND_ERROR)
};

static void session_setup_notice(uint8_t notice) NETCHESSZX_FASTCALL
{
    if (notice < sizeof(setup_notice_messages) / sizeof(setup_notice_messages[0])) {
        uint16_t message = setup_notice_messages[notice];
        if (message != 0u) {
            spectrum_gui_notify_msg(message);
        }
    }
}

static void session_setup_render(uint8_t full,
                                 uint16_t force_dirty,
                                 uint8_t clear_from,
                                 uint16_t visible)
{
    /* Changing the seat invalidates endpoints, not the unchanged LINK row. */
    if (clear_from == SETUP_ROW_LINK_FIRST && (setup_visible_mask & 2u)) {
        clear_from = SETUP_ROW_LINK_SECOND;
        force_dirty &= (uint16_t)~2u;
    }
    force_dirty |= visible ^ setup_visible_mask;
    spectrum_setup_set_visible(visible);
    netchesszx_setup_render_overlay(force_dirty,
        (uint16_t)full | ((uint16_t)clear_from << 8));
    netchesszx_setup_render_edit_line(0xffu);
    netchesszx_setup_time_ui();
}

static void session_setup_apply_set(uint8_t key)
{
    spectrum_setup_preview_piece_set(setup_focus_piece_set);
    /* A set that does not load leaves the loaded one committed. */
    if (setup_focus_piece_set == netchesszx_piece_set_index) {
        spectrum_setup_accept_set();
    } else {
        spectrum_setup_sync_visuals();
    }
    session_setup_render(0u, SETUP_MASK_SET, SETUP_CLEAR_NONE,
                         netchesszx_setup_compute_visible(setup_defined_mask));
    spectrum_input_suppress_until_release(key);
}

static void session_setup_save(uint8_t key)
{
    uint16_t visible_mask = setup_visible_mask;
    uint16_t defined_mask = setup_defined_mask;
    uint8_t saved;

    if (!netchesszx_setup_time_commit()) {
        return;
    }
    saved = spectrum_setup_save_config();
    netchesszx_setup_overlay_context[NETCHESSZX_SETUP_CTX_FORCE_LO] = (uint8_t)defined_mask;
    netchesszx_setup_overlay_context[NETCHESSZX_SETUP_CTX_FORCE_HI] = (uint8_t)(defined_mask >> 8);
    netchesszx_setup_time_init((uint8_t)(saved | 2u |
        ((defined_mask & (0x1000u | SETUP_GAME_COMPUTER)) ? 4u : 0u)));
    if (defined_mask & 0x1000u) {
        /* CONFIG also overwrote EVERY's label/value in the shared arena. */
        (void)netchesszx_setup_compute_visible(defined_mask);
    }
    spectrum_setup_set_visible(visible_mask);
    netchesszx_setup_time_ui();
    if (!saved) {
        notify_error_msg(SPECTRUM_GUI_MSG_SAVE_FAIL);
    }
    spectrum_input_suppress_until_release(key);
}

uint8_t spectrum_setup_step(uint8_t key) NETCHESSZX_FASTCALL
{
    uint8_t flags;
    uint8_t action;
    uint8_t notice;
    uint16_t force_dirty;
    uint8_t clear_from;
    uint16_t visible = 0u;
    uint16_t previous_visible = setup_visible_mask;
    int8_t previous_timezone = netchesszx_timezone;

    if (spectrum_help_active()) {
        if (!spectrum_help_step(key)) {
            spectrum_setup_redraw();
        }
        spectrum_input_suppress_until_release(key);
        return 0u;
    }

    /* The dispatcher maps QAOP and 5-8 to arrows outside text fields. */
    if (!netchesszx_setup_dispatch_overlay(key)) {
        notify_error(spectrum_app_overlay_load_error);
        return 0u;
    }
    flags = netchesszx_setup_overlay_context[NETCHESSZX_SETUP_CTX_FLAGS];
    action = netchesszx_setup_overlay_context[NETCHESSZX_SETUP_CTX_ACTION];
    notice = netchesszx_setup_overlay_context[NETCHESSZX_SETUP_CTX_NOTICE];
    force_dirty = (uint16_t)netchesszx_setup_overlay_context[NETCHESSZX_SETUP_CTX_FORCE_LO] |
                  ((uint16_t)netchesszx_setup_overlay_context[NETCHESSZX_SETUP_CTX_FORCE_HI] << 8);
    clear_from = netchesszx_setup_overlay_context[NETCHESSZX_SETUP_CTX_CLEAR_FROM];

    if (action == NETCHESSZX_SETUP_ACTION_START) {
        return spectrum_setup_start(key);
    }
    if (action == NETCHESSZX_SETUP_ACTION_SAVE) {
        session_setup_save(key);
        return 0u;
    }
    if (action == NETCHESSZX_SETUP_ACTION_REVIEW) {
        return spectrum_setup_review(key);
    }
    if (action == NETCHESSZX_SETUP_ACTION_HELP) {
        spectrum_setup_help();
        spectrum_input_suppress_until_release(key);
        return 0u;
    }
    if (action == NETCHESSZX_SETUP_ACTION_INFO) {
        spectrum_setup_info(notice);
        spectrum_input_suppress_until_release(key);
        return 0u;
    }
    if (action == NETCHESSZX_SETUP_ACTION_TIMEZONE) {
        spectrum_setup_apply_timezone(previous_timezone);
    }
    if ((flags & NETCHESSZX_SETUP_FLAG_RENDER) &&
        action != NETCHESSZX_SETUP_ACTION_SET) {
        /* Compute while SETUP is loaded, before PAINT loads MENU_CONFIG.
           The private compute entry consumes context bytes 0 and 1. */
        visible = netchesszx_setup_compute_visible(setup_defined_mask);
        netchesszx_setup_overlay_context[NETCHESSZX_SETUP_CTX_KEY] = key;
        netchesszx_setup_overlay_context[NETCHESSZX_SETUP_CTX_FORCE_LO] = (uint8_t)force_dirty;
    }
    if (force_dirty & SETUP_MASK_BOARD) {
        volatile uint8_t board_theme = setup_focus_board_theme;

        if (netchesszx_board_theme_index != board_theme) {
            spectrum_presentation_apply_theme(board_theme);
        }
    }
    /* ENTER/SPACE roll the cursor's new value in first: confirm VIEW before
       PAINT repaints row values and attributes. */
#if defined(NETCHESSZX_BOARD_3D) && !defined(NETCHESSZX_HOST_SESSION_TEST)
    if (flags & NETCHESSZX_SETUP_FLAG_VIEW) {
        spectrum_next_3d_apply_setup_view();
    }
#endif
    if (flags & NETCHESSZX_SETUP_FLAG_PAINT) {
        netchesszx_setup_paint_attrs();
    }
    if (action == NETCHESSZX_SETUP_ACTION_SET) {
        session_setup_apply_set(key);
        return 0u;
    }
    if (flags & NETCHESSZX_SETUP_FLAG_RENDER) {
        /* Endpoint editing can update visibility while choosing the next row. */
        spectrum_setup_set_visible(previous_visible);
        session_setup_render(0u, force_dirty, clear_from, visible);
    }
    if (flags & NETCHESSZX_SETUP_FLAG_EDIT) {
        if (setup_edit_row != SETUP_ROW_TIME) {
            netchesszx_setup_render_edit_line(setup_edit_row);
        }
    }
    /* RENDER already drew TIME and ACTION from the same flags. */
    if ((flags & (NETCHESSZX_SETUP_FLAG_TIME_UI |
                  NETCHESSZX_SETUP_FLAG_ACTION_UI)) &&
        !(flags & NETCHESSZX_SETUP_FLAG_RENDER)) {
        netchesszx_setup_time_ui();
    }
    session_setup_sync_board_view();
    session_setup_notice(notice);
    if (flags & NETCHESSZX_SETUP_FLAG_SUPPRESS) {
        spectrum_input_suppress_until_release(key);
    }
    return 0u;
}

void spectrum_setup_open(uint8_t flags) NETCHESSZX_FASTCALL
{
    spectrum_help_close();
    netchesszx_setup_time_init(flags);
    netchesszx_board_theme_apply(setup_focus_board_theme);
    session_setup_render(1u, 0u, SETUP_CLEAR_NONE,
                         netchesszx_setup_compute_visible(setup_defined_mask));
    session_setup_sync_board_view();
}

/* After a review the overlay context holds the study's bytes, not the
   TIME/ACTION paint flags that Setup entry left there; request both rows. */
void spectrum_setup_redraw(void)
{
    uint16_t visible = netchesszx_setup_compute_visible(setup_defined_mask);

    spectrum_setup_sync_visuals();
    netchesszx_setup_overlay_context[NETCHESSZX_SETUP_CTX_FLAGS] =
        NETCHESSZX_SETUP_FLAG_TIME_UI | NETCHESSZX_SETUP_FLAG_ACTION_UI;
    session_setup_render(1u, SETUP_MASK_ALL, SETUP_CLEAR_NONE, visible);
    session_setup_sync_board_view();
}
#endif

#if defined(NETCHESSZX_BOARD_3D) && !defined(NETCHESSZX_HOST_SESSION_TEST)
uint8_t spectrum_setup_apply_initial_view(void)
{
    uint8_t previous_view = spectrum_next_3d_start_view;

    spectrum_next_3d_apply_setup_view();
    if (previous_view == spectrum_next_3d_start_view) {
        return 0u;
    }
    /* ROW_VIEW = 14 (0x4000); ULA 3D also swaps ROW_SET labels. */
    netchesszx_setup_overlay_context[NETCHESSZX_SETUP_CTX_KEY] = 0u;
    netchesszx_setup_overlay_context[NETCHESSZX_SETUP_CTX_FORCE_LO] = 0u;
    netchesszx_setup_overlay_context[NETCHESSZX_SETUP_CTX_FORCE_HI] =
#ifdef NETCHESSZX_ULA_3D
        (uint8_t)(0x40u | (SETUP_MASK_SET >> 8));
#else
        0x40u;
#endif
    netchesszx_setup_paint_attrs();
    return 1u;
}
#endif
