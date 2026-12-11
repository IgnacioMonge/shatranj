#include "spectrum/fileui/fileui.h"
#include "spectrum/lowram_map.h"
#include "spectrum/overlay/overlay_api.h"
#include "spectrum/overlay/overlay.h"
#include "spectrum/saveload/saveload.h"
#include "spectrum/ui/render.h"

/* Grid geometry mirrors fileui_ovl.c. Navigation runs fully resident so a
   cursor move never reloads the FILEUI overlay from SD (network polling
   keeps swapping transport overlays into the slot). */
#define FILEUI_SLOTS 10u


#define FILEUI_KEY_UP 0x81u
#define FILEUI_KEY_DOWN 0x82u

#if defined(NETCHESSZX_SDCC_IY) && \
    !defined(NETCHESSZX_HOST_TEST) && !defined(FILEUI_KEYS_ASM)
#define FILEUI_KEYS_ASM 1
#endif

/* Resident ASM (screen_dispatch.inc): 7/q up, 6/a down, 5/o and 8/p sideways. */
uint8_t netchesszx_setup_nav_key_alias(uint8_t key) __z88dk_fastcall;

static uint8_t fileui_sel;
/* Review mode (Setup) pages through every game; the game browser has
   exactly ten slots and never leaves page 0. */
uint8_t spectrum_fileui_review;
#define fileui_review spectrum_fileui_review
static uint16_t fileui_page;
/* Shared with the FILEUI overlay (written there during RENDER) and the
   screen.asm selection-attr helper. In review mode used_mask flags
   whether any entry follows the current page. */
uint8_t spectrum_fileui_count;
uint16_t spectrum_fileui_used_mask;
/* Filled by the overlay while the local input editor is inactive. */
#define fileui_name ((char *)NETCHESSZX_LOWRAM_LOCAL_INPUT_ADDR)

static uint8_t fileui_exec(uint8_t entry, uint8_t mode)
{
    volatile uint8_t *ctx = spectrum_overlay_context;

    uint16_t name_ptr = (uint16_t)fileui_name;

#ifndef NETCHESSZX_SPECTRANEXT
rescan:
#endif
    ctx[SPECTRUM_OVL_CTX_FILEUI_KEY] = mode;
    ctx[SPECTRUM_OVL_CTX_FILEUI_SEL] = fileui_sel;
    SPECTRUM_OVL_CTX_SET16(SPECTRUM_OVL_CTX_FILEUI_PAGE,
                           SPECTRUM_OVL_CTX_FILEUI_PAGE_HI, fileui_page);
    SPECTRUM_OVL_CTX_SET16(SPECTRUM_OVL_CTX_FILEUI_NAME_LO,
                           SPECTRUM_OVL_CTX_FILEUI_NAME_HI, name_ptr);
    /* Classic and Next split FILEUI/REVIEW_FILES; SpectraNext keeps one overlay. */
#ifdef NETCHESSZX_SPECTRANEXT
    if (!spectrum_overlay_exec_cached(SPECTRUM_OVL_FILEUI, entry)) {
#else
    if (!spectrum_overlay_exec_cached(
            fileui_review && (uint8_t)(mode - 'E') >= 3u ? SPECTRUM_OVL_REVIEW_FILES : SPECTRUM_OVL_FILEUI,
            entry)) {
#endif
        return SPECTRUM_FILEUI_ACT_FAIL;
    }
#ifndef NETCHESSZX_SPECTRANEXT
    if (ctx[SPECTRUM_OVL_CTX_FILEUI_ACTION] == SPECTRUM_OVL_FILEUI_ACT_REPAIR) {
        if (!spectrum_saveload_repair()) {
            return SPECTRUM_FILEUI_ACT_FAIL;
        }
        mode = SPECTRUM_OVL_FILEUI_RENDER_AFTER_REPAIR;
        goto rescan;
    }
#endif
    /* F's resolve/refresh distinguishes storage failure from loader failure. */
    return mode == 'f' && ctx[SPECTRUM_OVL_CTX_FILEUI_ACTION] == SPECTRUM_FILEUI_ACT_FAIL
        ? SPECTRUM_FILEUI_ACT_IO : ctx[SPECTRUM_OVL_CTX_FILEUI_ACTION];
}

static uint8_t fileui_open(uint8_t review) __z88dk_fastcall
{
    fileui_review = review;
    fileui_page = 0u;
    fileui_sel = 0u;
    return (uint8_t)(fileui_exec(SPECTRUM_OVL_FILEUI_RENDER, 0u) !=
                     SPECTRUM_FILEUI_ACT_FAIL);
}

uint8_t spectrum_fileui_open_render(void)
{
    return fileui_open(0u);
}

uint8_t spectrum_fileui_open_review(void)
{
    return fileui_open(1u);
}

/* Page change: the overlay repaints every row and the new selection. */
static uint8_t fileui_turn_page(uint8_t sel) __z88dk_fastcall
{
    uint8_t action;

    fileui_sel = sel;
    action = fileui_exec(SPECTRUM_OVL_FILEUI_RENDER, 1u);
    /* Never RENDER's raw action: only FAIL or NONE reach the caller. */
    return action == SPECTRUM_FILEUI_ACT_FAIL ? action : SPECTRUM_FILEUI_ACT_NONE;
}

uint8_t spectrum_fileui_rerender(void)
{
    /* List-only refresh: no frame wipe, rows self-clear in place. */
    if (fileui_exec(SPECTRUM_OVL_FILEUI_RENDER, 1u) == SPECTRUM_FILEUI_ACT_FAIL) {
        return 0u;
    }
    /* An erase emptied the last review page: step back onto the previous
       page's last row instead of showing an empty list. */
    if (fileui_review && spectrum_fileui_count == 0u && fileui_page != 0u) {
        --fileui_page;
        /* FAIL (0xff) + 1 = 0, NONE + 1 = 1: cheaper than a compare. */
        return (uint8_t)(fileui_turn_page((uint8_t)(FILEUI_SLOTS - 1u)) + 1u);
    }
    /* A review page that shrank (erase) keeps the cursor on a real row; the
       game browser selects free slots too, so it never clamps. */
    if (fileui_review && fileui_sel >= spectrum_fileui_count &&
        spectrum_fileui_count != 0u) {
        spectrum_render_fileui_select(fileui_sel);
        fileui_sel = (uint8_t)(spectrum_fileui_count - 1u);
        spectrum_render_fileui_select((uint16_t)(1u << 8) | fileui_sel);
    }
    return 1u;
}

static uint8_t fileui_toggle_favourite(void)
{
    uint8_t action = fileui_exec(SPECTRUM_OVL_FILEUI_PICK, 'f');
    if (action != SPECTRUM_FILEUI_ACT_LOAD) { return action; }
    action = fileui_exec(SPECTRUM_OVL_FILEUI_PICK, 'F');
    if (action != SPECTRUM_FILEUI_ACT_NONE) { return action; }
    action = fileui_exec(SPECTRUM_OVL_FILEUI_RENDER, 'f');
    return action >= SPECTRUM_FILEUI_ACT_IO ? action : SPECTRUM_FILEUI_ACT_NONE;
}

#if FILEUI_KEYS_ASM
#if FILEUI_SLOTS != 10u || FILEUI_KEY_UP != 0x81u || FILEUI_KEY_DOWN != 0x82u || \
    SPECTRUM_OVL_FILEUI_PICK != 1u || SPECTRUM_FILEUI_ACT_NONE != 0u || \
    SPECTRUM_FILEUI_ACT_LOAD != 1u || SPECTRUM_FILEUI_ACT_SAVE != 2u || \
    SPECTRUM_FILEUI_ACT_ERASE != 3u || SPECTRUM_FILEUI_ACT_OVERWRITE != 4u || \
    SPECTRUM_FILEUI_ACT_FAIL != 0xffu
#error FILEUI key dispatcher constants changed
#endif
/* Keep the public SDCC stack ABI; the two existing fastcalls need no frame. */
uint8_t spectrum_fileui_send_key(uint8_t key) __naked
{
    (void)key;
#asm
    ld hl,2
    add hl,sp
    ld l,(hl)
    call _netchesszx_setup_nav_key_alias
    ld a,(_fileui_sel)
    ld b,a
    ld a,l
    cp 0x81
    jr z,fileui_key_up
    cp 0x82
    jr z,fileui_key_down
    cp 13
    jr z,fileui_key_pick
    cp 32
    jr z,fileui_key_pick
    or 32
    cp 102
    jr z,fileui_key_favourite
    cp 115
    jr z,fileui_key_save
    cp 101
    jp nz,fileui_key_none
    ld hl,_spectrum_fileui_count
    ld c,a
    ld a,b
    cp (hl)
    jp nc,fileui_key_none
    ld a,c
    jr fileui_key_pick
fileui_key_save:
    ld a,(_spectrum_fileui_review)
    or a
    jp nz,fileui_key_none
    ld a,115
fileui_key_pick:
    push af
    ld hl,1
    push hl
    call _fileui_exec
    pop bc
    pop bc
    ld a,l
    inc a
    ret z
    ld a,l
    cp 2
    ret z
    dec a
    jr nz,fileui_key_none
    ld a,b
    cp 101
    ld l,1
    jr z,fileui_key_erase
    cp 115
    ret nz
    ld l,4
    ret
fileui_key_erase:
    ld l,3
    ret
fileui_key_favourite:
    ld a,(_spectrum_fileui_review)
    or a
    jr z,fileui_key_none
    ld hl,_spectrum_fileui_count
    ld a,b
    cp (hl)
    jr nc,fileui_key_none
    jp _fileui_toggle_favourite
fileui_key_up:
    ld a,b
    or a
    jr z,fileui_key_prev_page
    dec a
    jr fileui_key_paint
fileui_key_prev_page:
    ld hl,(_fileui_page)
    ld a,h
    or l
    jr z,fileui_key_none
    dec hl
    ld (_fileui_page),hl
    ld l,9
    jp _fileui_turn_page
fileui_key_down:
    ld a,(_spectrum_fileui_review)
    or a
    ld a,b
    jr z,fileui_key_game_down
    inc a
    ld hl,_spectrum_fileui_count
    cp (hl)
    jr c,fileui_key_paint
    ld hl,(_spectrum_fileui_used_mask)
    ld a,h
    or l
    jr z,fileui_key_none
    ld hl,(_fileui_page)
    inc hl
    ld a,h
    or l
    jr z,fileui_key_none
    ld (_fileui_page),hl
    ld l,0
    jp _fileui_turn_page
fileui_key_game_down:
    cp 9
    jr z,fileui_key_none
    inc a
fileui_key_paint:
    ld (_fileui_sel),a
    ld l,a
    ld h,1
    push hl
    ld l,b
    ld h,0
    call _spectrum_render_fileui_select
    pop hl
    call _spectrum_render_fileui_select
fileui_key_none:
    ld l,0
    ret
#endasm
}
#else
uint8_t spectrum_fileui_send_key(uint8_t key)
{
    uint8_t sel;
    uint8_t prev;
    uint8_t saved;
    uint8_t picked;

    key = netchesszx_setup_nav_key_alias(key);
    /* Loaded after the call so they need not survive it. */
    sel = fileui_sel;
    prev = sel;
    if (key == FILEUI_KEY_UP) {
        if (sel != 0u) {
            --sel;
        } else if (fileui_page != 0u) {
            --fileui_page;
            return fileui_turn_page((uint8_t)(FILEUI_SLOTS - 1u));
        }
    } else if (key == FILEUI_KEY_DOWN) {
        if (fileui_review ? (uint8_t)(sel + 1u) < spectrum_fileui_count
                          : sel != (uint8_t)(FILEUI_SLOTS - 1u)) {
            ++sel;
        } else if (fileui_review && spectrum_fileui_used_mask != 0u &&
                   fileui_page != 0xffffu) {
            ++fileui_page;
            return fileui_turn_page(0u);
        }
    } else if ((key == 'f' || key == 'F') && fileui_review &&
               sel < spectrum_fileui_count) {
        return fileui_toggle_favourite();
    } else if (key == 13u || key == ' ' || key == 'e' || key == 'E' ||
               ((key == 's' || key == 'S') && !fileui_review)) {
        saved = (uint8_t)(sel < spectrum_fileui_count);
        if ((key == 'e' || key == 'E') && !saved) {
            return SPECTRUM_FILEUI_ACT_NONE;
        }
        picked = fileui_exec(SPECTRUM_OVL_FILEUI_PICK, 0u);
        if (picked == SPECTRUM_FILEUI_ACT_FAIL) {
            return SPECTRUM_FILEUI_ACT_FAIL;
        }
        if (picked == 1u) {
            if (key == 'e' || key == 'E') { return SPECTRUM_FILEUI_ACT_ERASE; }
            return (key == 's' || key == 'S') ? SPECTRUM_FILEUI_ACT_OVERWRITE
                                              : SPECTRUM_FILEUI_ACT_LOAD;
        }
        if (picked == 2u) {
            return SPECTRUM_FILEUI_ACT_SAVE;
        }
        return SPECTRUM_FILEUI_ACT_NONE;
    } else {
        return SPECTRUM_FILEUI_ACT_NONE;
    }

    if (sel != prev) {
        fileui_sel = sel;
        /* Attr-only repaint (taboption-style inversion), fully
           resident: no overlay reload, no flicker. */
        spectrum_render_fileui_select(prev);
        spectrum_render_fileui_select((uint16_t)(1u << 8) | sel);
    }
    return SPECTRUM_FILEUI_ACT_NONE;
}
#endif

const char *spectrum_fileui_selected_name(void)
{
    return fileui_name;
}

uint8_t spectrum_fileui_erase_completed(void)
{
    return (uint8_t)(fileui_exec(SPECTRUM_OVL_FILEUI_PICK,
        fileui_review ? 'E' : 'G') == SPECTRUM_FILEUI_ACT_NONE);
}
