#include "spectrum/overlay/overlay_api.h"
#include "spectrum/lowram_map.h"
#include "spectrum/config/session.h"
#include "spectrum/platform/text.h"
#include "spectrum/session/event.h"
#include "spectrum/transport/link.h"
#include "spectrum/ui/layout.h"

#include <string.h>

/* The MOVES header, and on Classic and Next the phase line, run in ASM on
   the target; host builds keep the C. A test may predefine 0 to compile the
   C reference for the Z80 vectors. */
#ifndef STATUS_ASM_KERNELS
#if defined(NETCHESSZX_SDCC_IY) && !defined(NETCHESSZX_HOST_TEST)
#define STATUS_ASM_KERNELS 1
#else
#define STATUS_ASM_KERNELS 0
#endif
#endif

#define STATUS_PHASE_CONNECTION_SETUP 0u
#define STATUS_PHASE_GAME_SETUP 1u
#define STATUS_PHASE_CONNECTING 2u
#define STATUS_PHASE_CONNECTED 3u
#define STATUS_PHASE_GAME 4u

#if defined(NETCHESSZX_FIXED_LOW_RAM) && !defined(NETCHESSZX_HOST_TEST)
static __at(NETCHESSZX_LOWRAM_OVERLAY_SCRATCH_ADDR)
    char status_line_ovl[SPECTRUM_OVL_STATUS_LINE_SIZE];
#else
static char status_line_ovl[SPECTRUM_OVL_STATUS_LINE_SIZE];
#endif

#define STATUS_LINE_END (status_line_ovl + SPECTRUM_OVL_STATUS_LINE_TEXT_SIZE)

/* SpectraNext keeps the C below for its MATCH endpoint. */
#if STATUS_ASM_KERNELS && !defined(NETCHESSZX_SPECTRANEXT)
typedef char status_phase_asm_contract[
    SPECTRUM_OVL_STATUS_LINE_TEXT_SIZE == 53 &&
    (NETCHESSZX_LOWRAM_OVERLAY_SCRATCH_ADDR & 0xffu) + 53u <= 0xffu &&
    SPECTRUM_STATUS_PHASE_MASK == 7 && SPECTRUM_STATUS_PLATFORM_SHIFT == 3 &&
    (SPECTRUM_STATUS_PHASE_MASK | SPECTRUM_STATUS_PLATFORM_MASK) == 0x3f &&
    STATUS_PHASE_CONNECTION_SETUP == 0 && STATUS_PHASE_GAME_SETUP == 1 &&
    STATUS_PHASE_CONNECTING == 2 && STATUS_PHASE_CONNECTED == 3 &&
    STATUS_PHASE_GAME == 4 ? 1 : -1];

/* The session view in C, so the ASM reads no session storage: the status
   keeps its phase and platform, bit 7 marks MQTT and bit 6 the host. */
static uint8_t status_identity(uint8_t status) __z88dk_fastcall
{
    status &= SPECTRUM_STATUS_PHASE_MASK | SPECTRUM_STATUS_PLATFORM_MASK;
    if (netchesszx_transport_is_mqtt()) {
        status |= 0x80u;
    }
    if (netchesszx_session_is_host()) {
        status |= 0x40u;
    }
    return status;
}

/* The C below in Z80, with status_append_endpoint folded in. HL is p all
   the way. The line never crosses a page, so p < STATUS_LINE_END is a test
   of L. spb_append is status_append with DE = src; spb_or_dash first swaps
   an empty DE for "-". B counts the phase down
   from phase - 1. The platform codes follow the NUL of " VS ", so skipping
   platform + 1 NULs from there lands on the code. _smh_peer_name is the
   peer name, aliased below for the MOVES header. */
static void status_build_phase(uint8_t status) __z88dk_fastcall __naked
{
    (void)status;
#asm
    call _status_identity
    ld c,l                  ; C = status, MQTT and host bits
    ld hl,_status_line_ovl
    ld (hl),0
    ld a,c
    and 7                   ; phase
    ld de,spb_connection
    jr z,spb_or_dash
    ld de,spb_game
    dec a
    jr z,spb_or_dash
    cp 4
    ret nc                  ; phase 5..7: the line stays empty
    ld b,a
    bit 7,c
    jr z,spb_direct
    ld de,spb_mqtt
    call spb_append
    ld de,_netchesszx_mqtt_code
    call spb_or_dash
    jr spb_role
spb_direct:
    ld de,spb_direct_text
    call spb_append
    ld de,_netchesszx_direct_host
    bit 6,c
    jr z,spb_host           ; a guest shows the address it dials
    push bc
    push hl
    call _spectrum_net_last_ip
    ex de,hl
    pop hl
    pop bc
spb_host:
    call spb_or_dash
    ld de,spb_colon
    call spb_append
    ld a,l
    cp +((_status_line_ovl + 49) & 0xff)
    jr nc,spb_role          ; under five bytes left: no port
    push bc
    ld de,(_netchesszx_direct_port)
    push de
    push hl
    call _spectrum_append_u16
    pop bc
spb_role:
    ld de,spb_host_text
    bit 6,c
    jr nz,spb_role_text
    ld de,spb_guest_text
spb_role_text:
    call spb_append
    djnz spb_connected      ; phase 3 or 4
    ld de,spb_connecting
    ld a,c
    and 0xc0
    cp 0x40
    jr nz,spb_append        ; listening is a direct host only
    ld de,spb_listening
spb_or_dash:
    ld a,(de)
    or a
    jr nz,spb_append
    ld de,spb_dash
spb_append:
    ld a,l
    cp +((_status_line_ovl + 53) & 0xff)
    ld a,0
    jr nc,spb_put           ; at the end: only the NUL
    ld a,(de)
spb_put:
    ld (hl),a
    or a
    ret z
    inc hl
    inc de
    jr spb_append
spb_connected:
    djnz spb_vs             ; phase 4
    push bc
    push hl
    call _netchesszx_session_peer_ready
    ld a,l
    pop hl
    pop bc
    ld de,spb_waiting
    or a
    jr z,spb_append
spb_vs:
    ld de,spb_vs_text
    call spb_append
    ld a,c
    rrca
    rrca
    rrca
    and 7                   ; platform
    inc a
    ld b,a
    ld de,spb_codes
spb_skip:
    ld a,(de)
    inc de
    or a
    jr nz,spb_skip
    djnz spb_skip
    call spb_append
    push hl
    ld hl,spb_bot + 2
    push hl
    ld hl,_smh_peer_name
    push hl
    call _spectrum_streq
    ld a,l
    pop hl
    or a
    ret z
    ld de,spb_bot
    jr spb_append
spb_connection:
    DEFM "CONNECTION SETUP", 0
spb_game:
    DEFM "GAME SETUP", 0
spb_mqtt:
    DEFM "MQTT ROOM ", 0
spb_direct_text:
    DEFM "DIRECT ", 0
spb_dash:
    DEFM "-", 0
spb_colon:
    DEFM ":", 0
spb_host_text:
    DEFM " (HOST)", 0
spb_guest_text:
    DEFM " (GUEST)", 0
spb_listening:
    DEFM " - LISTENING", 0
spb_connecting:
    DEFM " - CONNECTING", 0
spb_waiting:
    DEFM " - WAITING", 0
spb_bot:
    DEFM ": STOCKFISH", 0
spb_vs_text:
    DEFM " VS "
spb_codes:
    DEFM 0, "?", 0, "ZX", 0, "NXT", 0, "MAC", 0, "LNX", 0, "PC", 0
    DEFM "SPCX", 0, "?", 0
#endasm
}
#else
static char *status_append(char *p, const char *src)
{
    while (*src != '\0' && p < STATUS_LINE_END) {
        *p++ = *src++;
    }
    *p = '\0';
    return p;
}

static char *status_append_endpoint(char *p)
{
    const char *host;

    if (netchesszx_transport_is_mqtt()) {
        p = status_append(p, "MQTT ROOM ");
        return status_append(p,
            netchesszx_mqtt_code[0] != '\0'
                ? (const char *)netchesszx_mqtt_code : "-");
    }
#ifdef NETCHESSZX_SPECTRANEXT
    if (netchesszx_link_match) {
        p = status_append(p, "MATCH");
        /* The host's generated code, or the guest's typed one. */
        if (netchesszx_match_code[0] != '\0') {
            p = status_append(p, " ");
            p = status_append(p, netchesszx_match_code);
        }
        return p;
    }
#endif
    p = status_append(p, "DIRECT ");
    host = netchesszx_session_is_host() ? spectrum_net_last_ip() :
                                         netchesszx_direct_host;
    p = status_append(p, host[0] != '\0' ? host : "-");
    p = status_append(p, ":");
    if ((uint16_t)(STATUS_LINE_END - p) >= 5u) {
        p = spectrum_append_u16(p, netchesszx_direct_port);
    }
    return p;
}

/* The Qt client reserves this name for its engine autopilot; the suffix
   doubles as the name to compare against (skip the ": "). */
static const char status_bot_suffix[] = ": STOCKFISH";

/* Indexed by NETCHESS_PLAT_* (dense 0..6); the packed status field is 3 bits,
   so 7 is the only out-of-range value. A table is smaller than a switch. */
static const char *const status_platform_codes[8] = {
    "?", "ZX", "NXT", "MAC", "LNX", "PC", "SPCX", "?"
};

static void status_build_phase(uint8_t status)
{
    char *p = status_line_ovl;
    uint8_t phase = SPECTRUM_STATUS_UNPACK_PHASE(status);
    uint8_t platform = SPECTRUM_STATUS_UNPACK_PLATFORM(status);

    const char *tail;

    status_line_ovl[0] = '\0';
    if (phase == STATUS_PHASE_CONNECTION_SETUP) {
        tail = "CONNECTION SETUP";
    } else if (phase == STATUS_PHASE_GAME_SETUP) {
        tail = "GAME SETUP";
    } else if (phase >= STATUS_PHASE_CONNECTING && phase <= STATUS_PHASE_GAME) {
        p = status_append_endpoint(p);
        p = status_append(p, netchesszx_session_is_host() ? " (HOST)" :
                                                            " (GUEST)");
        if (phase == STATUS_PHASE_CONNECTING) {
            if (!netchesszx_transport_is_mqtt() &&
#ifdef NETCHESSZX_SPECTRANEXT
                !netchesszx_link_match &&
#endif
                netchesszx_session_is_host()) {
                tail = " - LISTENING";
            } else {
                tail = " - CONNECTING";
            }
        } else if (phase == STATUS_PHASE_CONNECTED &&
                   !netchesszx_session_peer_ready()) {
            tail = " - WAITING";
        } else {
            p = status_append(p, " VS ");
            p = status_append(p, status_platform_codes[platform]);
            if (!spectrum_streq(netchesszx_peer_name, status_bot_suffix + 2)) {
                return;
            }
            tail = status_bot_suffix;
        }
    } else {
        return;
    }
    (void)status_append(p, tail);
}
#endif

uint8_t status_phase_ovl(uint8_t *ctx) __z88dk_fastcall
{
    status_build_phase(ctx[SPECTRUM_OVL_CTX_STATUS_PHASE]);
    spectrum_gui_set_status(status_line_ovl);
    return 1u;
}

/* MOVES column header, pixels only (resident code owns the attributes).
   Each colour disc sits two pixels right of its column's byte boundary and
   straddles two bytes; each label starts one ikkle column after its disc.
   Discs are 6x6 on scanlines 1..6, one pixel clear of the cell top and
   bottom. The repaint is in place: divider and discs are ORed (idempotent)
   and each label is padded to the full name width, so the ikkle renderer
   overwrites every cell once instead of the row being blanked and redrawn.
   The resident panel restore blanks the row when it first appears.
   A known player name replaces the colour word under that player's colour. */
#ifndef MOVES_HEADER_SCREEN
#define MOVES_HEADER_SCREEN ((uint8_t *)0x4000u) /* host tests substitute */
#endif
#define MOVES_HEADER_PIXELS \
    (MOVES_HEADER_SCREEN + \
     (NETCHESSZX_INFO_HEADER_ROW & 0x18u) * 0x100u + \
     (NETCHESSZX_INFO_HEADER_ROW & 0x07u) * 0x20u + \
     NETCHESSZX_INFO_PANEL_COL)
#define MOVES_HEADER_BLACK_BYTE \
    (NETCHESSZX_MOVES_HEADER_BLACK_ICON_BYTE_COL - NETCHESSZX_INFO_PANEL_COL)

/* A resident cache per label (white, black) records the text it last showed,
   zero after the header row is blanked. An unchanged label is not repainted,
   so a peer name arriving only rewrites that one label. */
#ifdef NETCHESSZX_HOST_TEST
/* Host model of the firmware pair in entry_menu_logic.asm; the including
   test owns the two text buffers. */
static uint8_t moves_header_new(const char *text, char *shown)
{
    uint8_t changed = (uint8_t)(strcmp(text, shown) != 0);

    strcpy(shown, text);
    return changed;
}
#define moves_header_white_new(text) \
    moves_header_new((text), spectrum_moves_header_shown[0])
#define moves_header_black_new(text) \
    moves_header_new((text), spectrum_moves_header_shown[1])
#else
extern uint8_t moves_header_white_new(const char *text) __z88dk_fastcall;
extern uint8_t moves_header_black_new(const char *text) __z88dk_fastcall;
#endif

#if STATUS_ASM_KERNELS
typedef char status_moves_header_asm_contract[
    (NETCHESSZX_INFO_HEADER_ROW & 0x18u) * 0x100u +
            (NETCHESSZX_INFO_HEADER_ROW & 0x07u) * 0x20u +
            NETCHESSZX_INFO_PANEL_COL == 0xb2 &&
    MOVES_HEADER_BLACK_BYTE == 7 && NETCHESSZX_INFO_HEADER_ROW == 5 &&
    NETCHESSZX_MOVES_HEADER_DISC_SHIFT == 2 &&
    NETCHESSZX_ATTR_STATUS == 0x38 && NETCHESS_PLAYER_NAME_MAX == 10 &&
    NETCHESSZX_MOVES_HEADER_WHITE_TEXT_COL == 39 &&
    NETCHESSZX_MOVES_HEADER_BLACK_TEXT_COL == 53 &&
    SPECTRUM_OVL_CTX_STATUS_REVIEW == 0 ? 1 : -1];

#ifndef NETCHESSZX_FIXED_LOW_RAM
#error "the MOVES header ASM reads the fixed low-RAM name buffers"
#endif
/* Link-time names for the fixed name buffers (no storage): the ASM loads
   their addresses without repeating the low-RAM map. */
static __at(NETCHESSZX_LOWRAM_PLAYER_NAME_LINE_ADDR +
            NETCHESS_PROTO_NAME_PREFIX_LEN) char smh_player_name[1];
static __at(NETCHESSZX_LOWRAM_PEER_NAME_ADDR) char smh_peer_name[1];

/* The session view in C, so the ASM reads no session storage. */
static uint8_t smh_local_color(void)
{
    return netchesszx_session_identity_local_color();
}

/* Same header as the C below. The disc rows stay within one screen line,
   so each scanline is the next H with the same L. Per scanline the table
   holds the two white disc bytes and the first black byte: the second black
   byte equals the second white one in every row of the C table. smh_label
   is moves_header_label with A = column and DE = text. */
uint8_t status_moves_header_ovl(uint8_t *ctx) __z88dk_fastcall __naked
{
    (void)ctx;
#asm
    ld a,(hl)
    push af
    or a
    jr nz,smh_draw
    call _spectrum_gui_side_panels_visible
    ld a,l
    or a
    jr nz,smh_draw
    pop af
    ld l,1
    ret
smh_draw:
    ld hl,0x40b2
    ld de,smh_rows
    ld b,8
smh_scan:
    ld a,(de)
    or (hl)
    ld (hl),a
    inc de
    inc l
    ld a,(de)
    ld c,a
    or (hl)
    ld (hl),a
    inc de
    ld a,l
    add a,6
    ld l,a
    ld a,(de)
    or (hl)
    ld (hl),a
    inc de
    inc l
    ld a,c
    or (hl)
    ld (hl),a
    ld a,l
    sub 8
    ld l,a
    inc h
    djnz smh_scan
    pop af
    ld hl,smh_white
    ld de,smh_black
    or a
    jr nz,smh_labels
    call _smh_local_color
    ld de,_smh_player_name
    ld bc,_smh_peer_name
    ld a,l
    or a
    jr z,smh_pick
    ld a,e
    ld e,c
    ld c,a
    ld a,d
    ld d,b
    ld b,a
smh_pick:
    ld hl,smh_white
    ld a,(de)
    or a
    jr z,smh_peer
    ex de,hl
smh_peer:
    ld de,smh_black
    ld a,(bc)
    or a
    jr z,smh_labels
    ld d,b
    ld e,c
smh_labels:
    push de
    push hl
    call _moves_header_white_new
    pop de
    ld a,l
    or a
    ld a,39
    call nz,smh_label
    pop hl
    push hl
    call _moves_header_black_new
    pop de
    ld a,l
    or a
    ld a,53
    call nz,smh_label
    ld l,1
    ret
smh_label:
    ld hl,_status_line_ovl
    ld (hl),5
    inc hl
    ld (hl),a
    inc hl
    ld (hl),0x38
    inc hl
    ld b,10
sml_copy:
    ld a,(de)
    or a
    jr z,sml_pad
    ld (hl),a
    inc hl
    inc de
    djnz sml_copy
    jr sml_end
sml_pad:
    ld (hl),32
    inc hl
    djnz sml_pad
sml_end:
    ld (hl),b
    ld hl,_status_line_ovl
    jp _spectrum_render_ikkle_at
smh_rows:
    DEFB 0x00,0x00,0x80, 0x0f,0x00,0x8f, 0x10,0x80,0x9f, 0x10,0x80,0x9f
    DEFB 0x10,0x80,0x9f, 0x10,0x80,0x9f, 0x0f,0x00,0x8f, 0x00,0x00,0x80
smh_white:
    DEFM "WHITE"
    DEFB 0
smh_black:
    DEFM "BLACK"
    DEFB 0
#endasm
}
#else
/* Per scanline: white disc (two bytes), then black disc with the divider in
   bit 7 of its first byte. Discs are 0x3c,0x42x4,0x3c (outline) and
   0x3c,0x7ex4,0x3c (filled), shifted right by the layout's two pixels. */
#if NETCHESSZX_MOVES_HEADER_DISC_SHIFT != 2u
#error "moves header disc table assumes a two-pixel shift"
#endif
static const uint8_t moves_header_rows[8][4] = {
    { 0x00u, 0x00u, 0x80u, 0x00u },
    { 0x0fu, 0x00u, 0x8fu, 0x00u },
    { 0x10u, 0x80u, 0x9fu, 0x80u },
    { 0x10u, 0x80u, 0x9fu, 0x80u },
    { 0x10u, 0x80u, 0x9fu, 0x80u },
    { 0x10u, 0x80u, 0x9fu, 0x80u },
    { 0x0fu, 0x00u, 0x8fu, 0x00u },
    { 0x00u, 0x00u, 0x80u, 0x00u }
};

static void moves_header_label(uint8_t col, const char *text)
{
    char *p = status_line_ovl + 3;
    char *end = p + NETCHESS_PLAYER_NAME_MAX;

    status_line_ovl[0] = (char)NETCHESSZX_INFO_HEADER_ROW;
    status_line_ovl[1] = (char)col;
    status_line_ovl[2] = (char)NETCHESSZX_ATTR_STATUS;
    while (*text != '\0' && p < end) {
        *p++ = *text++;
    }
    while (p < end) {
        *p++ = ' ';
    }
    *p = '\0';
    spectrum_render_ikkle_at(status_line_ovl);
}

uint8_t status_moves_header_ovl(uint8_t *ctx) __z88dk_fastcall
{
    uint8_t *p = MOVES_HEADER_PIXELS;
    const char *white = "WHITE";
    const char *black = "BLACK";
    const char *local = netchesszx_player_name;
    const char *peer = netchesszx_peer_name;
    uint8_t scan;

    uint8_t review = ctx[SPECTRUM_OVL_CTX_STATUS_REVIEW];

    if (!review && !spectrum_gui_side_panels_visible()) {
        return 1u;
    }
    {
        const uint8_t *row = moves_header_rows[0];

        for (scan = 8u; scan != 0u; --scan) {
            *p++ |= *row++;
            *p |= *row++;
            p += MOVES_HEADER_BLACK_BYTE - 1u;
            *p++ |= *row++;
            *p |= *row++;
            p += 0x100u - MOVES_HEADER_BLACK_BYTE - 1u;
        }
    }
    /* A review has no players: it keeps the colour words. */
    if (!review) {
        if (!netchesszx_local_is_white()) {
            local = netchesszx_peer_name;
            peer = netchesszx_player_name;
        }
        if (local[0] != '\0') {
            white = local;
        }
        if (peer[0] != '\0') {
            black = peer;
        }
    }
    if (moves_header_white_new(white)) {
        moves_header_label(NETCHESSZX_MOVES_HEADER_WHITE_TEXT_COL, white);
    }
    if (moves_header_black_new(black)) {
        moves_header_label(NETCHESSZX_MOVES_HEADER_BLACK_TEXT_COL, black);
    }
    return 1u;
}
#endif

#if defined(NETCHESSZX_SDCC_IY) && !defined(NETCHESSZX_HOST_TEST) && defined(NETCHESSZX_NEXT)
/* help_render's entry reads the context from DE; this one copies HL there. */
uint8_t help_render_ovl_entry_hl(volatile uint8_t *ctx) __z88dk_fastcall;

/* Was the resident help_draw: help_render reads page, sel, mode, prev. */
static void status_help_draw(uint8_t page, uint8_t sel, uint8_t mode,
                             uint8_t prev)
{
    uint8_t state = spectrum_overlay_context[4];

    spectrum_overlay_context[0] = page;
    spectrum_overlay_context[1] = sel;
    spectrum_overlay_context[2] = mode;
    spectrum_overlay_context[3] = prev;
    (void)help_render_ovl_entry_hl(spectrum_overlay_context);
    spectrum_overlay_context[4] = state;
}

/* Help keys (was resident spectrum_help_step): ctx[0] = key, ctx[4] =
   help state in and out. Returns 0 when Help closes, else 1. */
uint8_t status_help_step_ovl(void)
{
    uint8_t key = spectrum_overlay_context[0];
    uint8_t page;
    uint8_t prev_page;
    uint8_t sel;
    uint8_t prev;
    uint8_t mode;
    uint8_t nav;

    if (!key) {
        return 1u;
    }
    if (key == 0x8au || key == 27u || key == 12u) {
        spectrum_overlay_context[4] = 0u;
        return 0u;
    }
    prev_page = spectrum_overlay_context[4] & 0x0fu;
    page = prev_page;
    sel = (uint8_t)((spectrum_overlay_context[4] >> 4) & 0x07u);
    prev = sel;
    if (key >= '1' && key <= '7') {
        page = (uint8_t)(key - '0');
        if (page == prev_page) {
            return 1u;
        }
        sel = (uint8_t)(page - 1u);
        mode = prev_page ? 2u : 3u;
        spectrum_overlay_context[4] = (uint8_t)(0x80u | (sel << 4) | page);
        status_help_draw(page, sel, mode, prev);
        return 1u;
    }
    nav = (uint8_t)(key | 0x20u);
    if (page == 0u) {
        if (key == 0x81u || nav == 'q') {
            sel = sel ? (uint8_t)(sel - 1u) : 6u;
        } else if (key == 0x82u || nav == 'a') {
            sel = sel < 6u ? (uint8_t)(sel + 1u) : 0u;
        } else if (key == 13u || key == 32u || key == 0x84u || nav == 'p') {
            page = (uint8_t)(sel + 1u);
            spectrum_overlay_context[4] = (uint8_t)(0x80u | (sel << 4) | page);
            status_help_draw(page, sel, 3u, prev);
            return 1u;
        } else {
            return 1u;
        }
        spectrum_overlay_context[4] = (uint8_t)(0x80u | (sel << 4));
        status_help_draw(0u, sel, 1u, prev);
        return 1u;
    }
    if (nav == 'i') {
        sel = (uint8_t)(page - 1u);
        page = 0u;
        mode = 3u;
    } else {
        if (key == 0x83u || nav == 'o' || key == 0x81u || nav == 'q') {
            page = page > 1u ? (uint8_t)(page - 1u) : 7u;
        } else if (key == 0x84u || nav == 'p' || key == 0x82u || nav == 'a') {
            page = page < 7u ? (uint8_t)(page + 1u) : 1u;
        } else {
            return 1u;
        }
        sel = (uint8_t)(page - 1u);
        mode = 2u;
    }
    spectrum_overlay_context[4] = (uint8_t)(0x80u | (sel << 4) | page);
    status_help_draw(page, sel, mode, prev);
    return 1u;
}
#endif
