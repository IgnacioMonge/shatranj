/*
 * fileui_ovl.c -- FILE browser overlay: single-column saved-game list
 * inside the board frame, 10 slots with name plus date/time (no extra file
 * I/O). Rows come from a target storage scan (*.STJ, size>0); remaining
 * slots are free and saving there auto-names NNYMDHMM, where YMDHMM encodes
 * the clock at save time. That stamp is the date shown on every target:
 * esxDOS marks each entry with one fixed date when it has no RTC, and XFS
 * keeps none. A .PGN carries no stamp and shows no date.
 *
 * Cursor navigation is handled by the resident spectrum/fileui module so
 * moving around never reloads this overlay; the overlay only renders the
 * list (RENDER, ctx KEY byte = 1 for list-only refresh without the frame
 * wipe) and resolves the selected/generated file name (PICK).
 *
 * In Setup the same browser runs in review mode: it lists the slot saves and
 * the non-empty NAME.PGN files that Setup's LIST keeps, in directory order,
 * ten per page (ctx PAGE byte), and PICK resolves the full 8.3 name for the
 * study. Review rows add a favourite marker and final TYPE column inside
 * the existing board frame. Empty .PGF/.STF files reserve the favourite bit;
 * XFS alternates those with .PGD/.STD when the favourite is off. The two
 * modes exceed one Classic block, so this file is linked twice: FILEUI and
 * REVIEW_FILES (-DFILEUI_REVIEW). The host test links both modes at once.
 */

#include "spectrum/overlay/overlay_api.h"
#include "spectrum/overlay/overlay_context.h"
#include "spectrum/platform/text.h"
#include "spectrum/ui/layout.h"
#include "spectrum/config/session.h"
#include <string.h>
#if defined(NETCHESSZX_SPECTRANEXT) && !defined(NETCHESSZX_HOST_TEST)
#include "spectrum/lowram_map.h"
#endif
/* Resident render helpers stay local; layout.h supplies target presentation
   constants without exposing renderer internals. */
void spectrum_render_ikkle_at(const char *spec) __z88dk_fastcall;
void spectrum_render_ikkle_abs_at(const char *spec) __z88dk_fastcall;
void spectrum_render_fileui_frame(void);
void spectrum_render_fileui_select(uint16_t slot_on) __z88dk_fastcall;

extern uint8_t spectrum_fileui_count;
extern uint16_t spectrum_fileui_used_mask;
extern uint8_t esx_handle;
#ifdef NETCHESSZX_HOST_TEST
/* The host test passes a real pointer; the product stores a 16-bit address. */
extern uintptr_t esx_buf;
#define FILEUI_ADDR(p) ((uintptr_t)(p))
#else
extern uint16_t esx_buf;
#define FILEUI_ADDR(p) ((uint16_t)(p))
#endif
extern uint16_t esx_count;
extern uint16_t esx_result;
uint8_t esx_fopen(const char *path) __z88dk_fastcall;
void esx_fcreate(const char *path) __z88dk_fastcall;
void esx_funlink(const char *path) __z88dk_fastcall;
void esx_fread(void);
uint8_t esx_fclose(void);
void esx_opendir(const char *path) __z88dk_fastcall;
void esx_readdir(void);

#define FILEUI_SLOTS 10u
#define FILEUI_NAME_MAX 8u
#define FILEUI_NAME_SIZE (FILEUI_NAME_MAX + 1u)
#define FILEUI_CANDIDATE_SIZE FILEUI_NAME_SIZE
#define FILEUI_CANDIDATE_BYTES (FILEUI_SLOTS * FILEUI_CANDIDATE_SIZE)
#if FILEUI_CANDIDATE_BYTES > NETCHESSZX_LOWRAM_OVERLAY_SCRATCH_SIZE
#error "FILEUI candidates must fit overlay scratch"
#endif

#ifdef NETCHESSZX_HOST_TEST
static char fileui_host_candidates[FILEUI_CANDIDATE_BYTES];
#define FILEUI_CANDIDATES ((char *)fileui_host_candidates)
#else
#define FILEUI_CANDIDATES \
    ((char *)NETCHESSZX_LOWRAM_OVERLAY_SCRATCH_ADDR)
#endif

/* esxDOS F_READDIR short entry: attr byte, ASCIIZ 8.3 name, 2 bytes time,
   2 bytes date, 4 bytes size. Only the size is read; see the stamp above. */
#define FILEUI_DIRENT_MAX 24u
#define FILEUI_ATTR_DIR 0x10u

#ifdef NETCHESSZX_SPECTRANEXT
static char fileui_dir[] = "/CFG";
#if !defined(NETCHESSZX_HOST_TEST)
#define FILEUI_DIR_ARG ((char *)NETCHESSZX_LOWRAM_OVERLAY_SCRATCH_ADDR)
#define fileui_stage_dir() spectrum_append_text(FILEUI_DIR_ARG, fileui_dir)
#else
#define FILEUI_DIR_ARG fileui_dir
#define fileui_stage_dir() ((void)0)
#endif
#else
static char fileui_dir[] = "/SYS/CONFIG";
#define FILEUI_DIR_ARG fileui_dir
#define fileui_stage_dir() ((void)0)
#endif

#ifdef NETCHESSZX_SPECTRANEXT
uint8_t spxn_rom_error(void);
#endif

static void fileui_open_dir(void)
{
    fileui_stage_dir();
    esx_opendir(FILEUI_DIR_ARG);
#ifdef NETCHESSZX_SPECTRANEXT
    if (!esx_handle) {
        /* XFS errno 2 is ENOENT; other failures must reach the browser. */
        esx_result = spxn_rom_error() == 0x02u ? 0u : 0xffffu;
    }
#endif
}

static void fileui_read_dir(void);

/* The row renderer, entry checks and directory walk run in ASM on the target;
   host builds keep the C. A test may predefine 0 to compile the C reference
   for the Z80 vector. */
#ifndef FILEUI_ASM_KERNELS
#if defined(NETCHESSZX_SDCC_IY) && !defined(NETCHESSZX_HOST_TEST)
#define FILEUI_ASM_KERNELS 1
#else
#define FILEUI_ASM_KERNELS 0
#endif
#endif

#if !FILEUI_ASM_KERNELS
/* Nonzero when READDIR filled ent; zero at the end or on an error. */
static uint8_t fileui_next_entry(unsigned char *ent)
{
    esx_buf = FILEUI_ADDR(ent);
    fileui_read_dir();
    return (uint8_t)(esx_result && esx_result != 0xffffu);
}
#else
/* Nonzero when READDIR filled ent; zero at the end or on an error. */
static uint8_t fileui_next_entry(unsigned char *ent) __naked
{
    (void)ent;
#asm
    pop bc
    pop hl
    push hl
    push bc
    ld (_esx_buf),hl
    call _fileui_read_dir
    ld hl,(_esx_result)
    ld a,h
    or l
    ret z
    inc hl
    ld a,h
    or l
    ld l,0
    ret z
    inc l
    ret
#endasm
}
#endif

static void fileui_read_dir(void)
{
    esx_readdir();
#ifdef NETCHESSZX_SPECTRANEXT
    /* The SDK maps READDIR errors to zero; only errno 0x21 means EOF. */
    if (!esx_result && spxn_rom_error() != 0x21u) {
        esx_result = 0xffffu;
    }
#else
    spectrum_net_background_drain();
#endif
}

#if defined(NETCHESSZX_HOST_TEST)
#define FILEUI_GAME 1
#define FILEUI_REVIEW_MODE 1
static uint8_t fileui_review;
#elif defined(NETCHESSZX_SPECTRANEXT)
#define FILEUI_GAME 1
#define FILEUI_REVIEW_MODE 1
extern uint8_t spectrum_fileui_review;
#define fileui_review spectrum_fileui_review
#elif defined(FILEUI_REVIEW)
#define FILEUI_GAME 0
#define FILEUI_REVIEW_MODE 1
#define fileui_review 1u
#else
#define FILEUI_GAME 1
#define FILEUI_REVIEW_MODE 0
#define fileui_review 0u
#endif
/* Review rows keep the kind in the byte after the base name: NUL for a slot
   save (shown as GAME n), FILEUI_KIND_PGN for NAME.PGN (shown as NAME). */
#define FILEUI_KIND_PGN 'P'
#define FILEUI_FAVOURITE 0x80u
typedef char fileui_path_capacity_check[
    FILEUI_CANDIDATE_BYTES + 50u <= NETCHESSZX_LOWRAM_OVERLAY_SCRATCH_SIZE ? 1 : -1];
/* Sidecar existence is the favourite bit. Separate extensions distinguish a
   PGN from an STJ with the same base; originals keep their bytes and names. */
#ifdef NETCHESSZX_HOST_TEST
static char fileui_host_path[50];
#define FILEUI_PATH fileui_host_path
#elif !defined(NETCHESSZX_NEXT_BANKING)
#define FILEUI_PATH ((char *)NETCHESSZX_LOWRAM_OVERLAY_SCRATCH_ADDR + FILEUI_CANDIDATE_BYTES)
#endif
#ifdef NETCHESSZX_SPECTRANEXT
void esx_frename(const char *path) __z88dk_fastcall;
void esx_commit(const char *path) __z88dk_fastcall;
static uint8_t fileui_marker_close(void)
{
    uint8_t invalid;
    uint8_t err;
    esx_buf = FILEUI_ADDR(FILEUI_PATH + 24u);
    esx_count = 1u;
    esx_fread();
    invalid = (uint8_t)esx_result;
    err = spxn_rom_error();
    if (err && err != 0x21u) { invalid = 0xffu; }
    return (uint8_t)(esx_fclose() | invalid);
}
void esx_mkdir(const char *path) __z88dk_fastcall;
#endif
static uint8_t fileui_favourite(const char *name, uint8_t kind, uint8_t mode)
{
#if defined(NETCHESSZX_NEXT_BANKING) && !defined(NETCHESSZX_HOST_TEST)
    /* Next esxDOS calls map 48K ROM over MMU1 (0x3C78); keep path/probe on stack. */
    char next_path[26];
#define FILEUI_FAV_PATH next_path
#else
#define FILEUI_FAV_PATH FILEUI_PATH
#endif
    char *end = spectrum_append_text(FILEUI_FAV_PATH, fileui_dir);
    uint8_t n = 0u;
    uint8_t error;

    *end++ = '/';
    while (n < FILEUI_NAME_MAX && name[n]) {
        *end++ = name[n++];
    }
    end = spectrum_append_text(end, (kind & 0x7fu) == FILEUI_KIND_PGN ? ".PGF" : ".STF");
#ifdef NETCHESSZX_SPECTRANEXT
    spectrum_append_text(FILEUI_FAV_PATH + 25u, FILEUI_FAV_PATH);
    FILEUI_FAV_PATH[25u + (uint8_t)(end - FILEUI_FAV_PATH) - 1u] = 'D';
#endif
    error = esx_fopen(FILEUI_FAV_PATH);
    if (esx_handle) {
#ifdef NETCHESSZX_SPECTRANEXT
        error = fileui_marker_close();
#else
        esx_buf = FILEUI_ADDR(FILEUI_FAV_PATH + 25u);
        esx_fread();
        error = (uint8_t)esx_result;
        error |= esx_fclose();
#endif
        if (error) {
            /* A foreign nonempty sidecar is neither a favourite nor ours
               to remove during source erasure. Actual I/O errors surface. */
            return error == 1u && mode != 'F' ? 0u : 0xffu;
        }
#if FILEUI_GAME
        if (!mode) { return 1u; }
#ifdef NETCHESSZX_SPECTRANEXT
        /* XFS flash files cannot be unlinked; rename to a filtered tombstone. */
        esx_fopen(FILEUI_FAV_PATH + 25u);
        if (esx_handle) { esx_fclose(); return 0xffu; }
        if (spxn_rom_error() != 2u) { return 0xffu; }
        esx_buf = FILEUI_ADDR(FILEUI_FAV_PATH + 25u);
        esx_frename(FILEUI_FAV_PATH);
#else
        esx_funlink(FILEUI_FAV_PATH);
#endif
        return esx_result ? 0u : 0xffu;
#else
        return 1u;
#endif
    }
#ifdef NETCHESSZX_SPECTRANEXT
    error = spxn_rom_error();
    if (error != 2u) { return 0xffu; }
#else
    (void)end;
    if (error != 5u) { return 0xffu; }
#endif
#if FILEUI_GAME
    if (mode != 'F') { return 0u; }
#ifdef NETCHESSZX_SPECTRANEXT
    /* Reuse the off marker rather than colliding with an old tombstone. */
    esx_fopen(FILEUI_FAV_PATH + 25u);
    if (esx_handle) {
        if (fileui_marker_close()) { return 0xffu; }
        esx_buf = FILEUI_ADDR(FILEUI_FAV_PATH);
        esx_frename(FILEUI_FAV_PATH + 25u);
        return esx_result ? 1u : 0xffu;
    }
    if (spxn_rom_error() != 2u) { return 0xffu; }
    /* Materialize a flash-only /CFG in RAM before creating a new marker. */
    FILEUI_FAV_PATH[25u + 4u] = '\0';
    esx_mkdir(FILEUI_FAV_PATH + 25u);
#endif
    esx_fcreate(FILEUI_FAV_PATH);
    if (!esx_handle || esx_fclose()) { return 0xffu; }
#ifdef NETCHESSZX_SPECTRANEXT
    esx_commit(FILEUI_FAV_PATH);
    if (!esx_result) { return 0xffu; }
#endif
    return 1u;
#else
    (void)mode;
    return 0u;
#endif
#undef FILEUI_FAV_PATH
}

#if defined(NETCHESSZX_HOST_TEST) || defined(NETCHESSZX_SPECTRANEXT)
#define FILEUI_ROW_WIDTH (fileui_review ? NETCHESSZX_FILEUI_REVIEW_LINE_WIDTH : NETCHESSZX_FILEUI_LINE_WIDTH)
#elif FILEUI_REVIEW_MODE
#define FILEUI_ROW_WIDTH 28
#else
#define FILEUI_ROW_WIDTH 24
#endif


#if !FILEUI_ASM_KERNELS
/* Stamp digit of a save name: 0-9 then A-V (year 2020 = 0, 2051 = V). */
static uint8_t fileui_b32(char c) __z88dk_fastcall
{
    if (c >= 'A') {
        return (uint8_t)(c - ('A' - 10));
    }
    return (uint8_t)(c - '0');
}

#endif

#ifdef NETCHESSZX_HOST_TEST
#define fileui_ctx_name(ctx) fileui_host_name
#else
static char *fileui_ctx_name(uint8_t *ctx) NETCHESSZX_FASTCALL
{
    return (char *)((uint16_t)ctx[SPECTRUM_OVL_CTX_FILEUI_NAME_LO] |
                    ((uint16_t)ctx[SPECTRUM_OVL_CTX_FILEUI_NAME_HI] << 8));
}
#endif

/* The directory entry filters are hand-written Z80; the C below
   (FILEUI_ENTRY_ASM=0) is the reference. */
#ifndef FILEUI_ENTRY_ASM
#if defined(NETCHESSZX_SDCC_IY) && !defined(NETCHESSZX_HOST_TEST)
#define FILEUI_ENTRY_ASM 1
#else
#define FILEUI_ENTRY_ASM 0
#endif
#endif

/* XFS names may hold what a path cannot: the review filter drops them. */
#ifdef NETCHESSZX_SPECTRANEXT
#define FILEUI_ASM_XFS_NAMES 1
#else
#define FILEUI_ASM_XFS_NAMES 0
#endif

#if FILEUI_ENTRY_ASM
/* Every constant the ASM spells. */
typedef char fileui_entry_asm_contract[
    FILEUI_ATTR_DIR == 0x10 && FILEUI_NAME_MAX == 8 && FILEUI_KIND_PGN == 0x50 &&
    NETCHESSZX_REVIEW_LIST_PGN == 1 && NETCHESSZX_REVIEW_LIST_SAVED == 2 ? 1 : -1];
#endif

#if FILEUI_GAME
extern uint8_t setup_restart_requested;
#define FILEUI_CPU (setup_restart_requested & 4u)
#define FILEUI_CPU_LOAD (setup_restart_requested & 8u)

/* Accepts a slot save (NN plus six stamp characters, *.STJ, size > 0) and
   copies the name without the extension into out (out[FILEUI_NAME_MAX + 1]). */
#if FILEUI_ENTRY_ASM
/* Same filter as the C below: the name is copied byte by byte up to a NUL
   (a short name leaves its partial copy), out[8] is cleared before the
   extension and size tests, and the slot is read back from out: less
   0x3030, 01..09 give 1..9 and 10 gives 0x100. A high byte of 0 with a
   low byte L of 10 or more falls into the 10 test with A = L, which fails
   it: (L - 1) | L is not 0. A CPU name is CA, the tenth, or C1..C9, which
   the network test then reads as 01..09. */
static uint8_t fileui_entry_stj(const unsigned char *ent, char *out) __naked
{
    (void)ent;
    (void)out;
#asm
    pop bc
    pop hl
    pop de
    push de
    push hl
    push bc
    bit 4,(hl)
    jr nz,fes_zero
    push de
    inc hl
    ld b,8
fes_copy:
    ld a,(hl)
    or a
    jr z,fes_fail
    ld (de),a
    inc hl
    inc de
    djnz fes_copy
    xor a
    ld (de),a
    ld de,fes_ext
    ld b,5
fes_ext_loop:
    ld a,(de)
    cp (hl)
    jr nz,fes_fail
    inc hl
    inc de
    djnz fes_ext_loop
    ld c,4
    add hl,bc
    ld a,(hl)
    inc hl
    or (hl)
    inc hl
    or (hl)
    inc hl
    or (hl)
    jr z,fes_fail
    pop hl
    ld a,(hl)
    inc hl
    ld l,(hl)
    ld h,a
    ld a,(_setup_restart_requested)
    and 4
    jr z,fes_network
    ld a,h
    cp 0x43
    jr nz,fes_zero
    ld a,l
    cp 0x41
    jr z,fes_ten_result
    ld h,0x30
fes_network:
    ld de,0xcfd0
    add hl,de
    ld a,h
    or a
    jr nz,fes_ten
    ld a,l
    cp 10
    ret c
fes_ten:
    dec a
    or l
fes_ten_result:
    ld l,10
    ret z
    jr fes_zero
fes_fail:
    pop hl
fes_zero:
    ld l,0
    ret
fes_ext:
    DEFM ".STJ"
    DEFB 0
#endasm
}
#else
static uint8_t fileui_entry_stj(const unsigned char *ent, char *out)
{
    const unsigned char *p = ent + 1u;
    uint8_t n;

    if (ent[0] & FILEUI_ATTR_DIR) {
        return 0u;
    }
    for (n = 0u; n < FILEUI_NAME_MAX; ++n) {
        if (!p[n]) {
            return 0u;
        }
        out[n] = (char)p[n];
    }
    out[FILEUI_NAME_MAX] = '\0';
    if (p[8] != '.' || p[9] != 'S' || p[10] != 'T' || p[11] != 'J' ||
        p[12] != '\0' || !(p[17] | p[18] | p[19] | p[20])) {
        return 0u;
    }
    if (FILEUI_CPU) {
        if (out[0] != 'C') { return 0u; }
        if (out[1] == 'A') { return 10u; }
        return (uint8_t)(out[1] >= '1' && out[1] <= '9' ? out[1] - '0' : 0);
    }
    if (out[0] == '0' && out[1] >= '1' && out[1] <= '9') {
        return (uint8_t)(out[1] - '0');
    }
    return (uint8_t)((out[0] == '1' && out[1] == '0') ? 10u : 0u);
}
#endif

#endif

#if FILEUI_REVIEW_MODE
/* Review accepts a slot save, a C1..C9 or CA..CZ CPU archive or a non-empty
   NAME.PGN (base name of 1 to 8 characters), copies the base name and marks
   the kind. An empty base
   would leave its list row blank while picks still count it. RENDER and
   PICK both filter here, so LIST keeps counts, pages and picks aligned:
   LIST PGN hides the saves, LIST SAVED the PGN files. */
#if FILEUI_ENTRY_ASM
/* Same filter as the C below. n is the low byte of strlen - 4 (CPIR from
   BC = 0, as the library strlen) and q = p + n is formed from n. PGN ORs
   the XOR of each extension byte with pgn and ignores bit 5; a PGN that
   LIST SAVED hides is rejected at once, as the C rejects it on its S test.
   STJ adds 0xacac (-ST) to the first two extension bytes and 0xb5f8 (-J
   and n 8) to the third and n. The slot test subtracts 0x3031 from the
   first two name bytes: 01..09 give 0..8 and 10 gives 0xff, with a zero
   high byte; C1..C9 pass it as 01..09. out[n] is cleared before out[8] takes the kind, so an
   eight-character PGN keeps P. */
static uint8_t fileui_entry_review(const unsigned char *ent, char *out) __naked
{
    (void)ent;
    (void)out;
#asm
    pop bc
    pop hl
    pop de
    push de
    push hl
    push bc
    bit 4,(hl)
    jr nz,fev_zero
    push de
    inc hl
    push hl
    xor a
    ld b,a
    ld c,a
    cpir
    ld a,0xfb
    sub c
    ld c,a
    dec a
    cp 8
    jr nc,fev_fail
    pop hl
    push hl
    ld b,0
    add hl,bc
    ld a,(hl)
    cp 0x2e
    jr nz,fev_fail
    push hl
    ld de,9
    add hl,de
    ld a,(hl)
    inc hl
    or (hl)
    inc hl
    or (hl)
    inc hl
    or (hl)
    pop hl
    jr z,fev_fail
    inc hl
    ld d,(hl)
    inc hl
    ld e,(hl)
    inc hl
    ld b,(hl)
    ld a,d
    xor 0x70
    ld h,a
    ld a,e
    xor 0x67
    or h
    ld h,a
    ld a,b
    xor 0x6e
    or h
    and 0xdf
    jr nz,fev_stj
    ld a,(_netchesszx_review_flags)
    and 2
    ld a,0x50
    jr z,fev_take
fev_fail:
    pop hl
    pop hl
fev_zero:
    ld l,0
    ret
fev_stj:
    ld hl,0xacac
    add hl,de
    ld a,h
    or l
    ld hl,0xb5f8
    add hl,bc
    or h
    or l
    jr nz,fev_fail
    pop hl
    push hl
    ld a,(hl)
    inc hl
    cp 0x43
    jr nz,fev_slot
    ld a,(hl)
    sub 0x41
    cp 26
    jr c,fev_saved
    ld a,0x30
fev_slot:
    ld l,(hl)
    ld h,a
    ld de,0xcfcf
    add hl,de
    ld a,h
    or a
    jr nz,fev_fail
    ld a,l
    inc a
    cp 10
    jr nc,fev_fail
fev_saved:
    ld a,(_netchesszx_review_flags)
    and 1
    jr nz,fev_fail
fev_take:
IF FILEUI_ASM_XFS_NAMES
    pop hl
    push hl
    ld d,a                          ; kind
    ld b,c
    ld e,0                          ; the character before
fev_name:
    ld a,(hl)
    cp 0x20
    jr c,fev_fail
    cp 0x7f
    jr z,fev_fail
    cp 0x2f                         ; slash
    jr z,fev_fail
    cp 0x5c                         ; backslash
    jr z,fev_fail
    cp 0x3a                         ; colon
    jr z,fev_fail
    cp 0x2e                         ; two dots in a row
    jr nz,fev_name_next
    cp e
    jr z,fev_fail
fev_name_next:
    ld e,a
    inc hl
    djnz fev_name
    cp 0x2e                         ; a final dot
    jr z,fev_fail
    ld a,d
ENDIF
    pop hl
    pop de
    push de
    ld b,0
    ldir
    ex de,hl
    ld (hl),b
    pop hl
    ld c,8
    add hl,bc
    ld (hl),a
    ld l,1
    ret
#endasm
}
#else
static uint8_t fileui_entry_review(const unsigned char *ent, char *out)
{
    const unsigned char *p = ent + 1u;
    uint8_t n;
    uint8_t kind = 0u;

    if (ent[0] & FILEUI_ATTR_DIR) {
        return 0u;
    }
    /* A short directory entry has a NUL and eight metadata bytes. Split on
       the final .xxx so a provider can preserve dots inside a short base. */
    n = (uint8_t)(strlen((const char *)p) - 4u);
    if ((uint8_t)(n - 1u) >= FILEUI_NAME_MAX) {
        return 0u;
    }
    p += n;
    if (p[0] != '.' || !(p[9] | p[10] | p[11] | p[12])) {
        return 0u;
    }
    /* A PGN that LIST hides fails the save test below too. */
    if ((p[1] | 0x20u) == 'p' && (p[2] | 0x20u) == 'g' && (p[3] | 0x20u) == 'n' &&
        !(netchesszx_review_flags & NETCHESSZX_REVIEW_LIST_SAVED)) {
        kind = FILEUI_KIND_PGN;
    } else if (p[1] != 'S' || p[2] != 'T' || p[3] != 'J' || n != 8u ||
               !((ent[1] == '0' && ent[2] >= '1' && ent[2] <= '9') ||
                 (ent[1] == '1' && ent[2] == '0') ||
                 (ent[1] == 'C' && ((ent[2] >= '1' && ent[2] <= '9') ||
                                    (ent[2] >= 'A' && ent[2] <= 'Z')))) ||
               (netchesszx_review_flags & NETCHESSZX_REVIEW_LIST_PGN)) {
        return 0u;
    }
#ifdef NETCHESSZX_SPECTRANEXT
    {
        uint8_t i;
        uint8_t prev = 0u;
        for (i = 0u; i < n; ++i) {
            uint8_t c = (uint8_t)ent[1u + i];
            if (c < 0x20u || c == 0x7fu || c == '/' || c == '\\' ||
                c == ':' || (c == '.' && prev == '.')) {
                return 0u;
            }
            prev = c;
        }
        if (prev == '.') {
            return 0u;
        }
    }
#endif
    memcpy(out, ent + 1u, n);
    out[n] = '\0';
    out[FILEUI_NAME_MAX] = (char)kind;
    return 1u;
}
#endif

#endif

static char *fileui_candidate(char *names, uint8_t slot)
{
    while (--slot != 0u) {
        names += FILEUI_CANDIDATE_SIZE;
    }
    return names;
}

#if FILEUI_GAME && FILEUI_ASM_KERNELS
typedef char fileui_keep_newest_asm_contract[FILEUI_NAME_MAX == 8u ? 1 : -1];

/* Same result and copy as the C below: the stamp bytes 2..7 compare as
   unsigned, the first difference decides. */
static uint8_t fileui_keep_newest(char *candidate, const char *name) __naked
{
    (void)candidate;
    (void)name;
#asm
    pop bc
    pop de
    pop hl
    push hl
    push de
    push bc
    ld a,(de)
    or a
    jr z,fkn_take
    push de
    push hl
    inc de
    inc de
    inc hl
    inc hl
    ld b,6
fkn_cmp:
    ld a,(de)
    cp (hl)
    jr nz,fkn_diff
    inc de
    inc hl
    djnz fkn_cmp
fkn_diff:
    pop hl
    pop de
    jr c,fkn_take
    ld l,0
    ret
fkn_take:
    push hl
    push de
    call _spectrum_append_text
    ld l,1
    ret
#endasm
}
#elif FILEUI_GAME
/* Keep one basename per slot. The compact timestamp suffix sorts oldest to
   newest in byte order, including the 000000 no-clock fallback. */
static uint8_t fileui_newer(const char *name, const char *current)
{
    uint8_t i = 2u;

    while (i < FILEUI_NAME_MAX && name[i] == current[i]) {
        ++i;
    }
    return (uint8_t)(i < FILEUI_NAME_MAX && name[i] > current[i]);
}

static uint8_t fileui_keep_newest(char *candidate, const char *name)
{
    if (candidate[0] != '\0' && !fileui_newer(name, candidate)) {
        return 0u;
    }
    spectrum_append_text(candidate, name);
    return 1u;
}
#endif

#if !FILEUI_ASM_KERNELS
/* Closes the directory: nonzero when the walk or the close failed. */
static uint8_t fileui_close_dir(void)
{
    uint8_t failed = (uint8_t)(esx_result == 0xffffu);

    return (uint8_t)(esx_fclose() | failed);
}

/* Copies the name of the index-th saved game into out. Returns 1 if found.
   Review mode counts list entries instead of slots and returns the full
   8.3 name of the index-th one. */
static uint8_t fileui_nth_name(uint8_t index, char *out
#if FILEUI_REVIEW_MODE
                               , uint16_t pages
#endif
                               )
{
    unsigned char ent[FILEUI_DIRENT_MAX];
    char name[FILEUI_NAME_SIZE];
#if FILEUI_REVIEW_MODE
    uint8_t page_remaining = FILEUI_SLOTS;
#endif
#if FILEUI_GAME
    uint8_t slot;
    uint8_t target_slot = 1u;
    uint16_t bit = 1u;
#endif

    out[0] = '\0';
#if FILEUI_GAME
    while (!fileui_review &&
           (!(spectrum_fileui_used_mask & bit) || index != 0u)) {
        if (spectrum_fileui_used_mask & bit) {
            --index;
        }
        bit <<= 1;
        if (++target_slot > FILEUI_SLOTS) {
            return 0u;
        }
    }
#endif
    fileui_open_dir();
    if (!esx_handle) {
        return esx_result == 0xffffu ? 0xffu : 0u;
    }
    for (;;) {
        if (!fileui_next_entry(ent)) {
            break;
        }
#if FILEUI_REVIEW_MODE
        if (fileui_review) {
            if (!fileui_entry_review(ent, name)) {
                continue;
            }
            if (pages != 0u) {
                if (--page_remaining == 0u) {
                    --pages;
                    page_remaining = FILEUI_SLOTS;
                }
                continue;
            }
            if (index-- == 0u) {
                spectrum_append_text(out, (const char *)ent + 1u);
                break;
            }
            continue;
        }
#endif
#if FILEUI_GAME
        slot = fileui_entry_stj(ent, name);
        if (slot != 0u && slot == target_slot) {
            (void)fileui_keep_newest(out, name);
        }
#endif
    }
    if (fileui_close_dir()) {
        return 0xffu;
    }
    return (uint8_t)(out[0] != '\0');
}
#else
typedef char fileui_nth_asm_contract[
    FILEUI_DIRENT_MAX == 24u && FILEUI_NAME_SIZE == 9u &&
    FILEUI_SLOTS == 10u ? 1 : -1];

/* Closes the directory: nonzero when the walk or the close failed. */
static uint8_t fileui_close_dir(void) __naked
{
#asm
    ld hl,(_esx_result)
    inc hl
    ld a,h
    or l
    ld a,0
    jr nz,fcd_not_ff
    inc a
fcd_not_ff:
    push af
    call _esx_fclose
    pop af
    or l
    ld l,a
    ret
#endasm
}

/* Copies the name of the index-th saved game into out. Returns 1 if found.
   Review mode counts list entries instead of slots and returns the full
   8.3 name of the index-th one. Stack frame below IX:
   ix-35 page_remaining, ix-34 target_slot, ix-33..-10 ent, ix-9..-1 name. */
static uint8_t fileui_nth_name(uint8_t index, char *out
#if FILEUI_REVIEW_MODE
                               , uint16_t pages
#endif
                               ) __naked
{
    (void)index;
    (void)out;
#if FILEUI_REVIEW_MODE
    (void)pages;
#endif
#asm
    call ___sdcc_enter_ix
    ld hl,-35
    add hl,sp
    ld sp,hl
    ld l,(ix+5)
    ld h,(ix+6)
    ld (hl),0
#if FILEUI_GAME
#if FILEUI_REVIEW_MODE
    ld a,(_spectrum_fileui_review)
    or a
    jr nz,fnn_open_dir
#endif
    ld hl,(_spectrum_fileui_used_mask)
    ld c,(ix+4)
    ld b,1
fnn_slot_loop:
    srl h
    rr l
    jr nc,fnn_slot_next
    ld a,c
    or a
    jr z,fnn_slot_found
    dec c
fnn_slot_next:
    inc b
    ld a,b
    cp 11
    jr c,fnn_slot_loop
    ld l,0
    jp fnn_ret
fnn_slot_found:
    ld (ix-34),b
fnn_open_dir:
#endif
#if FILEUI_REVIEW_MODE
    ld (ix-35),10
#endif
    call _fileui_open_dir
    ld a,(_esx_handle)
    or a
    jr nz,fnn_loop
    ld hl,(_esx_result)
    inc hl
    ld a,h
    or l
    ld l,0
    jr nz,fnn_open_ret
    dec l
fnn_open_ret:
    jp fnn_ret
fnn_loop:
    ld hl,2
    add hl,sp
    push hl
    call _fileui_next_entry
    pop bc
    ld a,l
    or a
    jr z,fnn_done
    ld hl,2
    add hl,sp
    ld e,l
    ld d,h
    ld bc,24
    add hl,bc
#if FILEUI_REVIEW_MODE
#if FILEUI_GAME
    ld a,(_spectrum_fileui_review)
    or a
    jr z,fnn_game
#endif
    push hl
    push de
    call _fileui_entry_review
    pop bc
    pop bc
    ld a,l
    or a
    jr z,fnn_loop
    ld l,(ix+7)
    ld h,(ix+8)
    ld a,h
    or l
    jr z,fnn_rev_pick
    dec (ix-35)
    jr nz,fnn_loop
    dec hl
    ld (ix+7),l
    ld (ix+8),h
    ld (ix-35),10
    jr fnn_loop
fnn_rev_pick:
    ld a,(ix+4)
    dec (ix+4)
    or a
    jr nz,fnn_loop
    ld hl,3
    add hl,sp
    push hl
    ld l,(ix+5)
    ld h,(ix+6)
    push hl
    call _spectrum_append_text
    jr fnn_done
#endif
#if FILEUI_GAME
fnn_game:
    push hl
    push de
    call _fileui_entry_stj
    pop bc
    pop bc
    ld a,l
    or a
    jr z,fnn_loop
    cp (ix-34)
    jr nz,fnn_loop
    ld hl,26
    add hl,sp
    push hl
    ld l,(ix+5)
    ld h,(ix+6)
    push hl
    call _fileui_keep_newest
    pop bc
    pop bc
    jr fnn_loop
#endif
fnn_done:
    call _fileui_close_dir
    ld a,l
    or a
    ld l,0xff
    jr nz,fnn_ret
    ld l,(ix+5)
    ld h,(ix+6)
    ld a,(hl)
    or a
    ld l,0
    jr z,fnn_ret
    inc l
fnn_ret:
    ld sp,ix
    pop ix
    ret
#endasm
}
#endif

#if FILEUI_GAME && FILEUI_ASM_KERNELS
typedef char fileui_gen_slot_asm_contract[
    FILEUI_SLOTS == 10u && SPECTRUM_OVL_FILEUI_ACT_SAVE == 2u &&
    SPECTRUM_OVL_FILEUI_ACT_OVERWRITE == 4u ? 1 : -1];

/* Same name and action as the C below. */
static uint8_t fileui_gen_slot(char *out) __z88dk_fastcall __naked
{
    (void)out;
#asm
    ex de,hl
    ld hl,(_spectrum_fileui_used_mask)
    ld bc,0x0a31            ; ten slots, the first one is 1
fg_scan:
    srl h
    rr l
    jr nc,fg_found
    inc c
    djnz fg_scan
    ld l,b
    ret
fg_found:
    ex de,hl
    ld de,0x3002            ; first character, action
    ld a,(_setup_restart_requested)
    and 4
    ld a,c
    jr z,fg_network
    ld de,0x4304
    cp 0x3a
    jr nz,fg_store
    ld a,0x41
    jr fg_store
fg_network:
    cp 0x3a
    jr nz,fg_store
    inc d
    ld a,0x30
fg_store:
    ld (hl),d
    inc hl
    ld (hl),a
    inc hl
    ld (hl),0
    ld l,e
    ret
#endasm
}
#elif FILEUI_GAME
/* The first free slot's name, 01..10 or C1..C9 and CA for the computer's
   games, and its action: those ask before a new save too. 0 when full. */
static uint8_t fileui_gen_slot(char *out) __z88dk_fastcall
{
    uint16_t used = spectrum_fileui_used_mask;
    uint16_t bit = 1u;
    uint8_t n;

    for (n = 1u; n <= FILEUI_SLOTS; ++n) {
        if (!(used & bit)) {
            out[0] = '0';
            out[1] = (char)('0' + n);
            if (n == 10u) {
                out[0] = '1';
                out[1] = '0';
            }
            out[2] = '\0';
            if (FILEUI_CPU) {
                if (n == 10u) {
                    out[1] = 'A';
                }
                out[0] = 'C';
                return SPECTRUM_OVL_FILEUI_ACT_OVERWRITE;
            }
            return SPECTRUM_OVL_FILEUI_ACT_SAVE;
        }
        bit <<= 1;
    }
    return 0u;
}
#endif

/* y is absolute: FILEUI_TEXT_Y(row) matches the cell-row renderer, the
   title sits 2 px under the frame at double height. */
#define FILEUI_TEXT_Y(row) ((uint8_t)((row) * 8u + 2u))
/* Fixed text stored with the y, column and attribute prefix that
   spectrum_render_ikkle_abs_at reads, so it is drawn in place. SIZE is a
   number: SDCC keeps a second copy of a literal under sizeof. The host build
   checks it. */
#ifdef NETCHESSZX_SDCC_IY
#define FILEUI_TEXT_SIZE(size, text) (size)
#else
#define FILEUI_TEXT_SIZE(size, text) ((size) == sizeof(text) ? (size) : -1)
#endif
#define FILEUI_TEXT(name, y, col, attr, size, text) \
    static const struct { \
        uint8_t y_, col_, attr_; \
        char text_[FILEUI_TEXT_SIZE(size, text)]; \
    } name = { (y), (col), (attr), text }

#if FILEUI_ASM_KERNELS
#if FILEUI_REVIEW_MODE
#define FILEUI_ROW_STACK 32
#else
#define FILEUI_ROW_STACK 28
#endif
typedef char fileui_row_asm_contract[
    NETCHESSZX_FILEUI_LINE_WIDTH == 24 && FILEUI_NAME_MAX == 8 &&
    NETCHESSZX_FILEUI_REVIEW_LINE_WIDTH == 28 &&
    NETCHESSZX_FILEUI_COL_ITEM + NETCHESSZX_FILEUI_REVIEW_LINE_WIDTH <= 34 &&
    NETCHESSZX_FILEUI_ROW_FIRST == 9 && NETCHESSZX_FILEUI_COL_ITEM == 4 &&
    NETCHESSZX_ATTR_FILEUI_SAVED == 5 && NETCHESSZX_ATTR_FILEUI_FREE == 7 ? 1 : -1];

/* Same row as the C below. Stack: slot at SP+2, name at SP+3. The row spec
   lives on the stack as in C. Its text cells start as spaces, which
   is the padding the C writes after the name and at the end. fr_b32 writes
   two digits of (stamp digit + C) at HL, as fileui_two(fileui_b32()). */
static void fileui_row(uint8_t slot, const char *name) __naked
{
    (void)slot;
    (void)name;
#asm
    ld hl,2
    add hl,sp
    ld a,(hl)
    add a,9
    inc hl
    ld e,(hl)
    inc hl
    ld d,(hl)
    ld hl,-FILEUI_ROW_STACK
    add hl,sp
    ld sp,hl
    ld (hl),a
    inc hl
    ld (hl),4
    inc hl
    ld a,d
    or e
    ld a,7
    jr z,fr_attr
    ld a,5
fr_attr:
    ld (hl),a
    inc hl
#if FILEUI_GAME && FILEUI_REVIEW_MODE
    ld a,(_spectrum_fileui_review)
    or a
    ld b,24
    jr z,fr_width_ok
    ld b,28
fr_width_ok:
#else
    ld b,FILEUI_ROW_WIDTH
#endif
fr_fill:
    ld (hl),32
    inc hl
    djnz fr_fill
    ld (hl),b
    ld hl,3
    add hl,sp
    ld a,d
    or e
    jp z,fr_free
#if FILEUI_REVIEW_MODE
#if FILEUI_GAME
    ld a,(_spectrum_fileui_review)
    or a
    jr z,fr_game
#endif
    push hl
    ld hl,8
    add hl,de
    ld a,(hl)
    ld c,a
    ld hl,30
    add hl,sp
    and 0x7f
    cp 0x50
    ld (hl),0x53
    jr nz,fr_stj_type
    ld (hl),0x50
fr_stj_type:
    inc hl
    ld (hl),0x54
    jr nz,fr_stj_end
    ld (hl),0x47
fr_stj_end:
    inc hl
    ld (hl),0x4a
    jr nz,fr_type_done
    ld (hl),0x4e
fr_type_done:
    pop hl
    bit 7,c
    jr z,fr_unstarred
    ld (hl),0x2a
fr_unstarred:
    inc hl
    ld a,c
    and 0x7f
    cp 0x50
    jr nz,fr_game
    ld b,8
fr_pgn:
    ld a,(de)
    or a
    jp z,fr_render
    ld (hl),a
    inc hl
    inc de
    djnz fr_pgn
    jp fr_render
fr_game:
#endif
    ld a,(de)
    cp 0x43
    push de
    ex de,hl
    ld hl,fr_kinds
    ld bc,4
    jr z,fr_kind
    add hl,bc
fr_kind:
    ldir
    ex de,hl
    pop de
    inc de
    ld a,(de)
    cp 0x41                 ; CA or 10
    jr z,fr_ten
    cp 0x30
    jr nz,fr_unit
fr_ten:
    ld (hl),0x31
    inc hl
    ld a,0x30
fr_unit:
    ld (hl),a
    inc de
    ld h,d
    ld l,e
    ld b,6
    xor a
fr_or:
    or (hl)
    inc hl
    djnz fr_or
    cp 0x30
    jr z,fr_render
#if FILEUI_GAME && FILEUI_REVIEW_MODE
    ld a,(_spectrum_fileui_review)
    add a,12
    ld l,a
    ld h,0
#else
    ld hl,12 + FILEUI_REVIEW_MODE
#endif
    add hl,sp
    inc de
    inc de
    call fr_b32
    ld (hl),0x2d
    inc hl
    dec de
    call fr_b32
    ld (hl),0x2d
    inc hl
    dec de
    ld c,20
    call fr_b32_c
    inc hl
    inc de
    inc de
    inc de
    call fr_b32
    ld (hl),0x3a
    inc hl
    inc de
    ld a,(de)
    ld (hl),a
    inc hl
    inc de
    ld a,(de)
    ld (hl),a
    jr fr_render
fr_free:
#if FILEUI_GAME
#if FILEUI_REVIEW_MODE
    ld a,(_spectrum_fileui_review)
    or a
    jr nz,fr_render
#endif
    ex de,hl
    ld hl,fr_free_text
    ld bc,6
    ldir
#endif
fr_render:
    ld hl,0
    add hl,sp
    call _spectrum_render_ikkle_at
    ld hl,FILEUI_ROW_STACK
    add hl,sp
    ld sp,hl
    ret
fr_b32:
    ld c,0
fr_b32_c:
    ld a,(de)
    cp 0x41
    jr c,fr_digit
    sub 7
fr_digit:
    sub 0x30
    add a,c
    ld b,0x30
fr_tens:
    cp 10
    jr c,fr_ones
    sub 10
    inc b
    jr fr_tens
fr_ones:
    ld (hl),b
    inc hl
    add a,0x30
    ld (hl),a
    inc hl
    ret
fr_kinds:
    DEFM "CPU GAME"
#if FILEUI_GAME
fr_free_text:
    DEFM "-FREE-"
#endif
#endasm
}
#else
static char *fileui_two(char *q, uint8_t v)
{
    char t = '0';

    while (v >= 10u) {
        v -= 10u;
        ++t;
    }
    *q++ = t;
    *q++ = (char)('0' + v);
    return q;
}

/* "NAME     DD-MM-YY HH:MM" from the save name NNYMDHMM; a .PGN row and a
   save made before the clock was ready (000000) carry no date. */
static void fileui_row(uint8_t slot, const char *name)
{
    char spec[NETCHESSZX_FILEUI_REVIEW_LINE_WIDTH + 4u];
    char *q;
    uint8_t v;

    spec[0] = (char)(NETCHESSZX_FILEUI_ROW_FIRST + slot);
    spec[1] = (char)NETCHESSZX_FILEUI_COL_ITEM;
    spec[2] = (char)(name ? NETCHESSZX_ATTR_FILEUI_SAVED
                         : NETCHESSZX_ATTR_FILEUI_FREE);
    q = spec + 3;
    if (name) {
        v = 1u;
#if FILEUI_REVIEW_MODE
        if (fileui_review) {
            *q++ = (name[FILEUI_NAME_MAX] & FILEUI_FAVOURITE) ? '*' : ' ';
        }
        if (fileui_review && (name[FILEUI_NAME_MAX] & 0x7fu) == FILEUI_KIND_PGN) {
            v = 0u;
            while (v < FILEUI_NAME_MAX && name[v]) {
                *q++ = name[v++];
            }
            v = 0u;
        } else
#endif
        if (name[0] == 'C') {
            *q++ = 'C';
            *q++ = 'P';
            *q++ = 'U';
            *q++ = ' ';
            if (name[1] == 'A') {
                *q++ = '1';
                *q++ = '0';
            } else {
                *q++ = name[1];
            }
        } else {
            *q++ = 'G';
            *q++ = 'A';
            *q++ = 'M';
            *q++ = 'E';
            if (name[1] == '0') {
                *q++ = '1';
            }
            *q++ = name[1];
        }
        while (q < spec + 3u + FILEUI_NAME_MAX + 1u + fileui_review) {
            *q++ = ' ';
        }
        /* Stamp characters are 0-9 and A-V: only 000000 ORs to '0'. */
        if (v && (name[2] | name[3] | name[4] | name[5] | name[6] |
                  name[7]) != '0') {
            q = fileui_two(q, fileui_b32(name[4]));
            *q++ = '-';
            q = fileui_two(q, fileui_b32(name[3]));
            *q++ = '-';
            q = fileui_two(q, (uint8_t)(fileui_b32(name[2]) + 20u));
            *q++ = ' ';
            q = fileui_two(q, fileui_b32(name[5]));
            *q++ = ':';
            *q++ = name[6];
            *q++ = name[7];
        }
    }
#if FILEUI_GAME
    else if (!fileui_review) {
        *q++ = '-';
        *q++ = 'F';
        *q++ = 'R';
        *q++ = 'E';
        *q++ = 'E';
        *q++ = '-';
    }
#endif
    /* Pad so a shrinking line self-clears its old tail. */
    while (q < spec + 3u + FILEUI_ROW_WIDTH) {
        *q++ = ' ';
    }
    *q = '\0';
#if FILEUI_REVIEW_MODE
    if (fileui_review && name) {
        spectrum_append_text(spec + 28u,
            (name[FILEUI_NAME_MAX] & 0x7fu) == FILEUI_KIND_PGN ? "PGN" : "STJ");
    }
#endif
    spectrum_render_ikkle_at(spec);
}
#endif

/* Mode-specific text: the host test links both modes, a product block one. */
#if FILEUI_GAME && FILEUI_REVIEW_MODE
#define FILEUI_BY_MODE(review, game) (fileui_review ? (review) : (game))
#elif FILEUI_REVIEW_MODE
#define FILEUI_BY_MODE(review, game) (review)
#else
#define FILEUI_BY_MODE(review, game) (game)
#endif
#if FILEUI_GAME
FILEUI_TEXT(fileui_footer_cpu_load, FILEUI_TEXT_Y(NETCHESSZX_FILEUI_ROW_FOOTER),
            9u, NETCHESSZX_ATTR_FILEUI_FOOTER,
            19, "ENTER-LOAD E-ERASE");
FILEUI_TEXT(fileui_footer_cpu, FILEUI_TEXT_Y(NETCHESSZX_FILEUI_ROW_FOOTER),
            8u, NETCHESSZX_ATTR_FILEUI_FOOTER,
            21, "ENTER/S-SAVE E-ERASE");
FILEUI_TEXT(fileui_footer_game, FILEUI_TEXT_Y(NETCHESSZX_FILEUI_ROW_FOOTER),
            NETCHESSZX_FILEUI_COL_ITEM - 1u, NETCHESSZX_ATTR_FILEUI_FOOTER,
            31, "ENTER-LOAD/SAVE S-SAVE E-ERASE");
FILEUI_TEXT(fileui_header_game, NETCHESSZX_FILEUI_HEADER_Y,
            NETCHESSZX_FILEUI_COL_HEADER, NETCHESSZX_ATTR_FILEUI_HEADER,
            13, " SAVED GAMES");
FILEUI_TEXT(fileui_legend_game, FILEUI_TEXT_Y(NETCHESSZX_FILEUI_ROW_LEGEND),
            NETCHESSZX_FILEUI_COL_ITEM, NETCHESSZX_ATTR_FILEUI_LEGEND,
            23, "NAME     DATE     TIME");
#endif
#if FILEUI_REVIEW_MODE
FILEUI_TEXT(fileui_footer_review, FILEUI_TEXT_Y(NETCHESSZX_FILEUI_ROW_FOOTER),
            NETCHESSZX_FILEUI_COL_ITEM - 1u, NETCHESSZX_ATTR_FILEUI_FOOTER,
            32, "ENTER-LOAD E-ERASE F- Favourite");
FILEUI_TEXT(fileui_header_review, NETCHESSZX_FILEUI_HEADER_Y,
            NETCHESSZX_FILEUI_COL_HEADER, NETCHESSZX_ATTR_FILEUI_HEADER,
            13, "REVIEW GAMES");
FILEUI_TEXT(fileui_legend_review, FILEUI_TEXT_Y(NETCHESSZX_FILEUI_ROW_LEGEND),
            NETCHESSZX_FILEUI_COL_ITEM, NETCHESSZX_ATTR_FILEUI_LEGEND,
            29, " NAME     DATE     TIME TYPE");
FILEUI_TEXT(fileui_none_review, FILEUI_TEXT_Y(NETCHESSZX_FILEUI_ROW_FIRST),
            NETCHESSZX_FILEUI_COL_ITEM, NETCHESSZX_ATTR_FILEUI_FREE,
            7, "-NONE-");
#endif
#define FILEUI_TEXT_BY_MODE(review, game) \
    FILEUI_BY_MODE((const char *)&(review), (const char *)&(game))

uint8_t fileui_render_ovl(uint8_t *ctx) __z88dk_fastcall
{
#if defined(NETCHESSZX_SDCC_IY) && !defined(NETCHESSZX_SPECTRANEXT)
    /* Work between directory calls and the initial redraw can span frames.
       The sdcc_iy build and wrappers preserve the live-interrupt contract. */
#asm
    ei
#endasm
#endif
    unsigned char ent[FILEUI_DIRENT_MAX];
    char name[FILEUI_NAME_SIZE];
    char *names = FILEUI_CANDIDATES;
    char *candidate = names;
    uint8_t sel = ctx[SPECTRUM_OVL_CTX_FILEUI_SEL];
    uint8_t list_only = ctx[SPECTRUM_OVL_CTX_FILEUI_KEY];
#if FILEUI_REVIEW_MODE
    /* Skipped review entries before this page; a page repaint covers every
       row because the previous page may have been longer. */
    uint16_t skip_pages = (uint16_t)ctx[SPECTRUM_OVL_CTX_FILEUI_PAGE] |
                          ((uint16_t)ctx[SPECTRUM_OVL_CTX_FILEUI_PAGE_HI] << 8);
    uint8_t page_remaining = FILEUI_SLOTS;
#endif
    uint8_t limit;
    uint8_t count = 0u;
    uint8_t slot;
    uint16_t used = 0u;
#if FILEUI_GAME
    uint16_t bit;
#endif

    /* List-only refresh: free rows past the previous count are already
       correct on screen, so only repaint up to it. */
    limit = FILEUI_BY_MODE(FILEUI_SLOTS,
                           list_only == 1u ? spectrum_fileui_count : FILEUI_SLOTS);
    /* RENDER must leave a deterministic ACTION for the resident caller. */
    ctx[SPECTRUM_OVL_CTX_FILEUI_ACTION] = SPECTRUM_OVL_FILEUI_ACT_NONE;
    if (!list_only) {
        spectrum_render_fileui_frame();
        spectrum_render_ikkle_abs_at(
            FILEUI_TEXT_BY_MODE(fileui_header_review, fileui_header_game));
        spectrum_render_ikkle_abs_at(
            FILEUI_TEXT_BY_MODE(fileui_legend_review, fileui_legend_game));
        spectrum_render_ikkle_abs_at(FILEUI_BY_MODE((const char *)&fileui_footer_review,
            FILEUI_CPU ? (FILEUI_CPU_LOAD ? (const char *)&fileui_footer_cpu_load
                                          : (const char *)&fileui_footer_cpu)
                       : (const char *)&fileui_footer_game));
    }
    fileui_open_dir();
    for (slot = 0u; slot < FILEUI_SLOTS; ++slot) {
        *candidate = '\0';
        candidate += FILEUI_CANDIDATE_SIZE;
    }
    if (esx_handle) {
        for (;;) {
            if (!fileui_next_entry(ent)) {
                break;
            }
#ifndef NETCHESSZX_SPECTRANEXT
            /* Publication checks the contents of its intent record after
               the directory handle is closed. */
            if (ent[1] == 'S' && !(ent[0] & FILEUI_ATTR_DIR) &&
                list_only != SPECTRUM_OVL_FILEUI_RENDER_AFTER_REPAIR &&
                spectrum_streq((const char *)ent + 1u, "SHATSWAP.ID")) {
                ctx[SPECTRUM_OVL_CTX_FILEUI_ACTION] = esx_fclose() ?
                    SPECTRUM_OVL_FILEUI_ACT_FAIL : SPECTRUM_OVL_FILEUI_ACT_REPAIR;
                return 1u;
            }
#endif
#if FILEUI_REVIEW_MODE
            if (fileui_review) {
                /* Directory order, parsed straight into the next free row;
                   used flags whether another entry follows this page. */
                candidate = count < FILEUI_SLOTS
                    ? fileui_candidate(names, (uint8_t)(count + 1u)) : name;
                /* A rejected or skipped entry leaves the row free again. */
                if (!fileui_entry_review(ent, candidate)) {
                    *candidate = '\0';
                    continue;
                }
                if (skip_pages != 0u) {
                    if (--page_remaining == 0u) {
                        --skip_pages;
                        page_remaining = FILEUI_SLOTS;
                    }
                    *candidate = '\0';
                } else if (candidate != name) {
                    ++count;
                } else {
                    used = 1u;
                }
                continue;
            }
#endif
#if FILEUI_GAME
            slot = fileui_entry_stj(ent, name);
            if (slot != 0u) {
                candidate = fileui_candidate(names, slot);
                bit = (uint16_t)(1u << (slot - 1u));
                used |= bit;
                (void)fileui_keep_newest(candidate, name);
            }
#endif
        }
        if (fileui_close_dir()) {
            ctx[SPECTRUM_OVL_CTX_FILEUI_ACTION] = SPECTRUM_OVL_FILEUI_ACT_FAIL;
            return 1u;
        }
    } else if (esx_result == 0xffffu) {
        ctx[SPECTRUM_OVL_CTX_FILEUI_ACTION] = SPECTRUM_OVL_FILEUI_ACT_FAIL;
        return 1u;
    }
    /* Review candidates are filled in order, so the slot walk paints them. */
    candidate = names;
    count = 0u;
    for (slot = 0u; slot < FILEUI_SLOTS; ++slot) {
        if (*candidate != '\0') {
#if FILEUI_REVIEW_MODE
            if (fileui_review) {
                uint8_t favourite = fileui_favourite(candidate, (uint8_t)candidate[FILEUI_NAME_MAX], 0u);
                if (favourite == 0xffu) {
                    ctx[SPECTRUM_OVL_CTX_FILEUI_ACTION] = SPECTRUM_OVL_FILEUI_ACT_FAIL;
                    return 1u;
                }
                if (favourite) { candidate[FILEUI_NAME_MAX] |= FILEUI_FAVOURITE; }
            }
#endif
            fileui_row(count++, candidate);
        }
        candidate += FILEUI_CANDIDATE_SIZE;
    }
    for (slot = count; slot < limit; ++slot) {
        fileui_row(slot, 0);
    }
#if FILEUI_REVIEW_MODE
    if (fileui_review && count == 0u) {
        spectrum_render_ikkle_abs_at((const char *)&fileui_none_review);
    }
#endif
    spectrum_fileui_count = count;
    spectrum_fileui_used_mask = used;
    spectrum_render_fileui_select((uint16_t)(1u << 8) | sel);
    return 1u;
}

#if FILEUI_GAME && !defined(NETCHESSZX_NEXT)
/* PICK runs while the name and its stamp are available. Keep the name for
   the subsequent save and write the question in the rest of local_input. */
#if FILEUI_ASM_KERNELS
static void fileui_format_prompt(char *name) __z88dk_fastcall __naked
{
    (void)name;
#asm
    ld c,(hl)
    inc hl
    ld b,(hl)
    inc hl
    ld a,(hl)               ; nonzero stamp means an existing save
    push bc
    ld de,7                 ; name + 2 + 7 = first byte after the name
    add hl,de
    ex de,hl
    ld hl,fop_save
    ld bc,5
    or a
    jr z,fop_verb
    ld hl,fop_overwrite
    ld c,10
fop_verb:
    ldir
    pop hl
    ld a,l
    cp 0x43
    ld a,h                  ; LDIR preserves the slot digit
    ld hl,fop_cpu
    ld c,4
    jr z,fop_kind
    ld hl,fop_game
    inc c
fop_kind:
    ldir
    cp 0x41                 ; CA or 10
    jr z,fop_ten
    cp 0x30
    jr nz,fop_unit
fop_ten:
    ld a,0x31
    ld (de),a
    inc de
    ld a,0x30
fop_unit:
    ld (de),a
    inc de
    ld hl,fop_yn
    ld c,6
    ldir
    ret
fop_save:
    DEFM "Save "
fop_overwrite:
    DEFM "Overwrite "
fop_cpu:
    DEFM "CPU "
fop_game:
    DEFM "GAME "
fop_yn:
    DEFM "? Y/N"
    DEFB 0
#endasm
}
#else
static void fileui_format_prompt(char *name) NETCHESSZX_FASTCALL
{
    char *end = name + FILEUI_NAME_SIZE;
    end = spectrum_append_text(end, name[2] ? "Overwrite " : "Save ");
    end = spectrum_append_text(end, name[0] == 'C' ? "CPU " : "GAME ");
    if (name[0] == '1' || name[1] == 'A') {
        *end++ = '1';
        *end++ = '0';
    } else {
        *end++ = name[1];
    }
    spectrum_append_text(end, "? Y/N");
}
#endif
#endif

/* Resolves the file name for the current selection into the resident
   buffer: ACTION = 1 existing file name, 2 generated free-slot name, 4
   either one in a game with the computer, 0 not found. */
uint8_t fileui_pick_ovl(uint8_t *ctx) __z88dk_fastcall
{
#if defined(NETCHESSZX_SDCC_IY) && !defined(NETCHESSZX_SPECTRANEXT)
#asm
    ei
#endasm
#endif
    uint8_t sel = ctx[SPECTRUM_OVL_CTX_FILEUI_SEL];
    uint8_t count = spectrum_fileui_count;
    char *dst = fileui_ctx_name(ctx);

    uint8_t mode = ctx[SPECTRUM_OVL_CTX_FILEUI_KEY];

    ctx[SPECTRUM_OVL_CTX_FILEUI_ACTION] = 0u;
#if FILEUI_GAME
    /* Mutation arrives after PICK or confirmed erase with the original name. */
    if ((uint8_t)(mode - 'E') < 3u) {
        char *dot = dst;
        uint8_t kind = 0u;
        uint8_t result;
        while (*dot) { ++dot; }
        dot -= 4;
#ifdef NETCHESSZX_SPECTRANEXT
        /* G is FILE's bare save name; XFS permits dots inside that base. */
        if (mode == 'G') { dot = 0; } else
#endif
        if (*dot == '.') {
            kind = (uint8_t)dot[1] & 0xdfu;
            *dot = '\0';
        } else { dot = 0; }
        result = fileui_favourite(dst, kind, mode);
        if (dot) { *dot = '.'; }
        if (result == 0xffu) {
            ctx[SPECTRUM_OVL_CTX_FILEUI_ACTION] = SPECTRUM_OVL_FILEUI_ACT_IO;
        }
        return 1u;
    }
#else
    (void)mode;
#endif
    if (sel < count) {
        ctx[SPECTRUM_OVL_CTX_FILEUI_ACTION] = fileui_nth_name(sel, dst
#if FILEUI_REVIEW_MODE
                , (uint16_t)ctx[SPECTRUM_OVL_CTX_FILEUI_PAGE] |
                  ((uint16_t)ctx[SPECTRUM_OVL_CTX_FILEUI_PAGE_HI] << 8)
#endif
                );
#if FILEUI_GAME
        if (FILEUI_CPU && !FILEUI_CPU_LOAD &&
            ctx[SPECTRUM_OVL_CTX_FILEUI_ACTION] == 1u) {
            ctx[SPECTRUM_OVL_CTX_FILEUI_ACTION] = SPECTRUM_OVL_FILEUI_ACT_OVERWRITE;
        }
    } else if (!fileui_review && !FILEUI_CPU_LOAD) {
        ctx[SPECTRUM_OVL_CTX_FILEUI_ACTION] = fileui_gen_slot(dst);
#endif
    }
#if FILEUI_GAME && !defined(NETCHESSZX_NEXT)
    /* The resident can turn a load into an overwrite on S. REVIEW needs
       the full 8.3 name, including the bytes after the eighth character. */
    if (!fileui_review && (ctx[SPECTRUM_OVL_CTX_FILEUI_ACTION] == 1u ||
        ctx[SPECTRUM_OVL_CTX_FILEUI_ACTION] == SPECTRUM_OVL_FILEUI_ACT_OVERWRITE)) {
        fileui_format_prompt(dst);
    }
#endif
    return 1u;
}
