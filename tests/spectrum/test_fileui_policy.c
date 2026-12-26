#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define NETCHESSZX_HOST_TEST 1
#define __z88dk_fastcall

char *spectrum_append_text(char *dst, const char *src)
{
    return strcpy(dst, src) + strlen(src);
}

static char *fileui_host_name;
#include "../../src/spectrum/overlay/fileui_ovl.c"

uint8_t netchesszx_review_flags;
uint8_t setup_restart_requested;

static char rendered_row[32u + 4u]; /* board width in half-columns plus descriptor */
static char screen[32][sizeof(rendered_row)];

void spectrum_render_ikkle_at(const char *spec)
{
    memset(rendered_row, 0, sizeof(rendered_row));
    memcpy(rendered_row, spec, strlen(spec + 3) + 4u);
    memcpy(screen[(unsigned char)spec[0]], rendered_row, sizeof(rendered_row));
}

/* Absolute Y lands in the cell row it starts in. */
void spectrum_render_ikkle_abs_at(const char *spec)
{
    memset(rendered_row, 0, sizeof(rendered_row));
    memcpy(rendered_row, spec, strlen(spec + 3) + 4u);
    memcpy(screen[(unsigned char)spec[0] / 8u], rendered_row, sizeof(rendered_row));
}

/* Review-mode fixture: esxDOS short entries in directory order. Only slot
   saves and non-empty .PGN files are games: eleven here, two pages. */
typedef struct { unsigned char attr; const char *name; uint32_t size; } dirent_t;
static const dirent_t review_dir[] = {
    {0x10u, "SUBDIR", 0u},     {0u, "SHATRANJ.CFG", 40u}, {0u, "EMPTY.PGN", 0u},
    {0u, "OPERA.pGn", 900u},   {0u, "NOTES.STJ", 76u},    {0u, "0168JF26.STJ", 76u},
    {0u, "MORPHY.PGN", 1200u}, {0u, "G07.PGN", 1u},       {0u, "G08.PGN", 1u},
    {0u, "G09.PGN", 1u},       {0u, "G10.PGN", 1u},       {0u, "G11.PGN", 1u},
    {0u, "TORNEO~1.PgN", 1u},   {0u, "TORNEO~2.pgn", 1u},  {0u, "G14.PGN", 1u},
};
static unsigned dir_count = sizeof(review_dir) / sizeof(review_dir[0]);
static const dirent_t *dir_entries = review_dir;
static unsigned dir_pos, frames;
static unsigned synthetic_count;
static int open_error, read_error_after = -1, close_error;
static unsigned closes;
#ifdef NETCHESSZX_SPECTRANEXT
static uint8_t rom_error;
uint8_t spxn_rom_error(void) { return rom_error; }
#endif
static int selected;
uint8_t esx_handle;
uintptr_t esx_buf;
uint16_t esx_count, esx_result;
uint8_t spectrum_fileui_count;
uint16_t spectrum_fileui_used_mask;
static char markers[16][50];
static uint8_t marker_sizes[16];
static unsigned marker_opened;
static unsigned marker_count;
static unsigned marker_active_count(void)
{
    unsigned n = 0u, i;
    for (i = 0u; i < marker_count; ++i) {
        if (markers[i][strlen(markers[i]) - 1u] == 'F') { ++n; }
    }
    return n;
}
static int marker_error, marker_write_error;
static int marker_probe_error;
uint8_t esx_fopen(const char *path)
{
    unsigned i;
    esx_handle = 0u;
    for (i = 0u; i < marker_count; ++i) {
        if (!strcmp(markers[i], path)) { esx_handle = 1u; marker_opened = i; }
    }
#ifdef NETCHESSZX_SPECTRANEXT
    rom_error = marker_error ? 3u : esx_handle ? 0u : 2u;
    if (marker_error) { esx_handle = 0u; }
    return rom_error;
#else
    if (marker_error) { esx_handle = 0u; return 6u; }
    return esx_handle ? 0u : 5u;
#endif
}
void esx_fcreate(const char *path)
{
    esx_handle = marker_write_error ? 0u : 1u;
    if (esx_handle) {
        strcpy(markers[marker_count], path);
        marker_sizes[marker_count++] = 0u;
    }
}
#ifdef NETCHESSZX_SPECTRANEXT
static unsigned mkdir_calls;
void esx_mkdir(const char *path)
{
    if (strcmp(path, "/CFG")) { exit(1); }
    ++mkdir_calls;
    esx_result = marker_write_error ? 0u : 1u;
}
#endif
void esx_fread(void)
{
    esx_result = marker_sizes[marker_opened] ? 1u : 0u;
#ifdef NETCHESSZX_SPECTRANEXT
    rom_error = esx_result ? 0u : 0x21u;
#endif
    if (marker_probe_error) {
#ifdef NETCHESSZX_SPECTRANEXT
        esx_result = 0u;
        rom_error = 3u;
#else
        esx_result = 0xffffu;
#endif
    }
}
void esx_funlink(const char *path)
{
    unsigned i;
    esx_result = 0u;
    if (marker_write_error) { return; }
    for (i = 0u; i < marker_count; ++i) {
        if (!strcmp(markers[i], path)) {
            /* The last marker moves onto itself: strcpy must not overlap. */
            memmove(markers[i], markers[--marker_count], sizeof markers[i]);
            marker_sizes[i] = marker_sizes[marker_count];
            esx_result = 1u;
            return;
        }
    }
}
#ifdef NETCHESSZX_SPECTRANEXT
void esx_frename(const char *path)
{
    unsigned i, source = marker_count;
    const char *dst = (const char *)esx_buf;
    esx_result = 0u;
    if (marker_write_error) { return; }
    for (i = 0u; i < marker_count; ++i) {
        if (!strcmp(markers[i], dst)) { return; }
        if (!strcmp(markers[i], path)) { source = i; }
    }
    if (source < marker_count) { strcpy(markers[source], dst); esx_result = 1u; }
}
void esx_commit(const char *path) { (void)path; esx_result = marker_write_error ? 0u : 1u; }
#endif
void spectrum_net_background_drain(void) { }
void spectrum_render_fileui_frame(void) { memset(screen, 0, sizeof(screen)); ++frames; }
void spectrum_render_fileui_select(uint16_t slot_on) { selected = (int)slot_on; }
void esx_opendir(const char *path)
{
#ifdef NETCHESSZX_SPECTRANEXT
    esx_handle = (uint8_t)(!open_error && strcmp(path, "/CFG") == 0);
    rom_error = !esx_handle ? (open_error == 5 ? 0x02u : 0x03u) : 0u;
    esx_result = 0u;
#else
    esx_handle = (uint8_t)(!open_error && strcmp(path, "/SYS/CONFIG") == 0);
    if (!esx_handle) { esx_result = open_error == 5 ? 0u : 0xffffu; }
#endif
    dir_pos = 0u;
}
uint8_t esx_fclose(void) { esx_handle = 0u; ++closes; return (uint8_t)close_error; }
void esx_readdir(void)
{
    unsigned char *ent = (unsigned char *)esx_buf;
    const dirent_t *e;
    size_t n;

    esx_result = 0u;
#ifdef NETCHESSZX_SPECTRANEXT
    rom_error = 0x21u;
#endif
    if (read_error_after >= 0 && dir_pos == (unsigned)read_error_after) {
#ifdef NETCHESSZX_SPECTRANEXT
        rom_error = 0x03u;
#else
        esx_result = 0xffffu;
#endif
        return;
    }
    if (!synthetic_count && dir_pos >= dir_count) { return; }
    if (synthetic_count) {
        static char synthetic_name[16];
        static dirent_t synthetic;
        if (dir_pos >= synthetic_count) { return; }
        (void)snprintf(synthetic_name, sizeof(synthetic_name), "G%07u.PGN", dir_pos++);
        synthetic.attr = 0u;
        synthetic.name = synthetic_name;
        synthetic.size = 1u;
        e = &synthetic;
    } else {
        e = &dir_entries[dir_pos++];
    }
    memset(ent, 0xa5, FILEUI_DIRENT_MAX);
    ent[0] = e->attr;
    n = strlen(e->name) + 1u;
    memcpy(ent + 1, e->name, n);
    ent[n + 1] = 0x60u; ent[n + 2] = 0xbfu; ent[n + 3] = 0x9fu; ent[n + 4] = 0x5du;
    memcpy(ent + n + 5, &e->size, 4u);
    esx_result = 1u;
#ifdef NETCHESSZX_SPECTRANEXT
    rom_error = 0u;
#endif
}

static int review_fail(const char *what) { fprintf(stderr, "FAIL: %s\n", what); return 1; }

#ifndef NETCHESSZX_SPECTRANEXT
static int test_interrupted_overwrite(void)
{
    static const dirent_t entries[] = {
        {0x10u, "SHATSWAP.ID", 0u}, {0u, "0168JF26.SOB", 120u},
        {0u, "SHATSWAP.BAK", 120u}, {0u, "SHATSWAP.ID", 12u}
    };
    unsigned mode;
    uint8_t ctx[8] = {1};

    dir_entries = entries;
    dir_count = sizeof(entries) / sizeof(entries[0]);
    for (mode = 0u; mode <= 1u; ++mode) {
        fileui_review = (uint8_t)mode;
        --dir_count;
        if (!fileui_render_ovl(ctx) || ctx[SPECTRUM_OVL_CTX_FILEUI_ACTION] !=
            SPECTRUM_OVL_FILEUI_ACT_NONE) {
            return review_fail("unmarked backup incorrectly requested repair");
        }
        ++dir_count;
        if (!fileui_render_ovl(ctx) || ctx[SPECTRUM_OVL_CTX_FILEUI_ACTION] !=
            SPECTRUM_OVL_FILEUI_ACT_REPAIR || esx_handle) {
            return review_fail("interrupted overwrite record");
        }
        ctx[SPECTRUM_OVL_CTX_FILEUI_KEY] = SPECTRUM_OVL_FILEUI_RENDER_AFTER_REPAIR;
        fileui_render_ovl(ctx);
        if (ctx[SPECTRUM_OVL_CTX_FILEUI_ACTION] != SPECTRUM_OVL_FILEUI_ACT_NONE) {
            return review_fail("repeated repair request for an unrelated ID file");
        }
        ctx[SPECTRUM_OVL_CTX_FILEUI_KEY] = 1u;
    }
    close_error = 1;
    fileui_render_ovl(ctx);
    if (ctx[SPECTRUM_OVL_CTX_FILEUI_ACTION] != SPECTRUM_OVL_FILEUI_ACT_FAIL) {
        return review_fail("repair after directory close failure");
    }
    close_error = 0;
    dir_entries = review_dir;
    dir_count = sizeof(review_dir) / sizeof(review_dir[0]);
    return 0;
}
#endif

static int test_directory_failures(void)
{
    uint8_t ctx[8] = {0};
    char picked[43];
    unsigned before;
    fileui_review = 1u;
    fileui_host_name = picked;
    spectrum_fileui_count = 3u;

    open_error = 5; /* ENOENT is an empty, not an unreadable, directory. */
    if (!fileui_render_ovl(ctx) || ctx[SPECTRUM_OVL_CTX_FILEUI_ACTION] != 0u ||
        spectrum_fileui_count != 0u || fileui_nth_name(0u, picked, 0u) != 0u) {
        return review_fail("missing directory");
    }
    open_error = 6;
    if (!fileui_render_ovl(ctx) || ctx[SPECTRUM_OVL_CTX_FILEUI_ACTION] != 0xffu ||
        fileui_nth_name(0u, picked, 0u) != 0xffu) {
        return review_fail("directory open error");
    }
    spectrum_fileui_count = 3u;
    fileui_pick_ovl(ctx);
    if (ctx[SPECTRUM_OVL_CTX_FILEUI_ACTION] != 0xffu) {
        return review_fail("directory pick open error");
    }
    open_error = 0;
    read_error_after = 4; /* one accepted row before the error */
    before = closes;
    if (!fileui_render_ovl(ctx) || ctx[SPECTRUM_OVL_CTX_FILEUI_ACTION] != 0xffu ||
        closes != before + 1u || esx_handle != 0u) {
        return review_fail("directory partial read error");
    }
    before = closes;
    if (fileui_nth_name(2u, picked, 0u) != 0xffu || closes != before + 1u) {
        return review_fail("directory pick read error");
    }
    ctx[SPECTRUM_OVL_CTX_FILEUI_SEL] = 2u;
    spectrum_fileui_count = 3u;
    fileui_pick_ovl(ctx);
    if (ctx[SPECTRUM_OVL_CTX_FILEUI_ACTION] != 0xffu) {
        return review_fail("directory pick failure action");
    }
    read_error_after = -1;
    close_error = 0xff;
    before = closes;
    if (!fileui_render_ovl(ctx) || ctx[SPECTRUM_OVL_CTX_FILEUI_ACTION] != 0xffu ||
        closes != before + 1u || fileui_nth_name(0u, picked, 0u) != 0xffu) {
        return review_fail("directory close error");
    }
    close_error = 0;
    frames = 0u;
    return 0;
}

static int test_review_entry_policy(void)
{
    unsigned char ent[FILEUI_DIRENT_MAX];
    char name[FILEUI_NAME_SIZE];
    unsigned slot;
    for (slot = 0; slot < 100u; ++slot) {
        memset(ent, 0, sizeof(ent));
        (void)snprintf((char *)ent + 1, 13u, "%02u000000.STJ", slot);
        ent[18] = 1u;
        if ((fileui_entry_review(ent, name) != 0u) != (slot >= 1u && slot <= 10u)) {
            return review_fail("review save slot policy");
        }
    }
    memcpy(ent + 1, "C1601234.STJ", 13u);
    if (fileui_entry_stj(ent, name) || !fileui_entry_review(ent, name) ||
        strcmp(name, "C1601234") != 0) {
        return review_fail("CPU archive leaked into network slots or missing from REVIEW");
    }
    setup_restart_requested = 4u;
    if (fileui_entry_stj(ent, name) != 1u) { return review_fail("CPU slot 1"); }
    ent[2] = 'A';
    if (fileui_entry_stj(ent, name) != 10u) { return review_fail("CPU slot 10"); }
    ent[2] = 'Z';
    if (fileui_entry_stj(ent, name) || !fileui_entry_review(ent, name)) {
        return review_fail("legacy CPU archive must stay in REVIEW");
    }
    memcpy(ent + 1, "01601234.STJ", 13u);
    if (fileui_entry_stj(ent, name)) { return review_fail("network slot in CPU browser"); }
    /* A free row: the computer's games ask before they save. */
    {
        uint8_t ctx[8] = {0u, 9u};
        uint8_t review = fileui_review;
        static const dirent_t entries[] = {
            {0u, "1068JF26.STJ", 76u}, {0u, "CA68JF26.STJ", 76u}
        };
        char picked[43] = {0};
        char *prompt = picked + FILEUI_NAME_SIZE;

        fileui_host_name = picked;
        fileui_review = 0u;
        spectrum_fileui_count = 0u;
        spectrum_fileui_used_mask = 0x1ffu;
        fileui_pick_ovl(ctx);
        if (ctx[SPECTRUM_OVL_CTX_FILEUI_ACTION] != SPECTRUM_OVL_FILEUI_ACT_OVERWRITE ||
            strcmp(picked, "CA") != 0 || strcmp(prompt, "Save CPU 10? Y/N") != 0) {
            return review_fail("free CPU slot");
        }
        setup_restart_requested = 0u;
        *prompt = '\0';
        fileui_pick_ovl(ctx);
        if (ctx[SPECTRUM_OVL_CTX_FILEUI_ACTION] != SPECTRUM_OVL_FILEUI_ACT_SAVE ||
            strcmp(picked, "10") != 0 || *prompt) {
            return review_fail("free network slot");
        }
        /* S turns LOAD into OVERWRITE only after PICK has returned. */
        dir_entries = entries;
        dir_count = sizeof(entries) / sizeof(entries[0]);
        ctx[SPECTRUM_OVL_CTX_FILEUI_SEL] = 0u;
        spectrum_fileui_count = 1u;
        spectrum_fileui_used_mask = 0x200u;
        picked[32] = '#';
        fileui_pick_ovl(ctx);
        if (ctx[SPECTRUM_OVL_CTX_FILEUI_ACTION] != SPECTRUM_OVL_FILEUI_ACT_LOAD ||
            strcmp(picked, "1068JF26") || strcmp(prompt, "Overwrite GAME 10? Y/N") ||
            picked[32] != '#') {
            return review_fail("existing network slot");
        }
        setup_restart_requested = 4u;
        fileui_pick_ovl(ctx);
        if (ctx[SPECTRUM_OVL_CTX_FILEUI_ACTION] != SPECTRUM_OVL_FILEUI_ACT_OVERWRITE ||
            strcmp(picked, "CA68JF26") || strcmp(prompt, "Overwrite CPU 10? Y/N")) {
            return review_fail("existing CPU slot");
        }
        setup_restart_requested = 12u;
        *prompt = '#';
        spectrum_fileui_count = 1u;
        ctx[SPECTRUM_OVL_CTX_FILEUI_SEL] = 0u;
        fileui_pick_ovl(ctx);
        if (ctx[SPECTRUM_OVL_CTX_FILEUI_ACTION] != SPECTRUM_OVL_FILEUI_ACT_LOAD ||
            strcmp(picked, "CA68JF26")) {
            return review_fail("existing CPU slot in LOAD mode");
        }
        ctx[SPECTRUM_OVL_CTX_FILEUI_SEL] = 1u;
        *prompt = '#';
        fileui_pick_ovl(ctx);
        if (ctx[SPECTRUM_OVL_CTX_FILEUI_ACTION] != SPECTRUM_OVL_FILEUI_ACT_NONE ||
            *prompt != '#') {
            return review_fail("free CPU slot in LOAD mode");
        }
        setup_restart_requested = 4u;
        ctx[SPECTRUM_OVL_CTX_FILEUI_SEL] = 0u;
        *prompt = '#';
        dir_count = 0u;
        fileui_pick_ovl(ctx);
        if (ctx[SPECTRUM_OVL_CTX_FILEUI_ACTION] != SPECTRUM_OVL_FILEUI_ACT_NONE ||
            *prompt != '#') {
            return review_fail("missing game must not format a prompt");
        }
        read_error_after = 0;
        fileui_pick_ovl(ctx);
        read_error_after = -1;
        if (ctx[SPECTRUM_OVL_CTX_FILEUI_ACTION] != SPECTRUM_OVL_FILEUI_ACT_FAIL ||
            *prompt != '#') {
            return review_fail("failed pick must not format a prompt");
        }
        setup_restart_requested = 0u;
        dir_entries = review_dir;
        dir_count = sizeof(review_dir) / sizeof(review_dir[0]);
        fileui_review = review;
    }
#ifdef NETCHESSZX_SPECTRANEXT
    /* Existing XFS names can contain a dot inside an eight-byte save base. */
    memset(ent, 0, sizeof(ent));
    memcpy(ent + 1, "01AB.CDE.STJ", 13u);
    ent[18] = 1u;
    if (!fileui_entry_review(ent, name) || strcmp(name, "01AB.CDE") != 0) {
        return review_fail("save base with embedded dot");
    }
#endif
    memset(ent, 0, sizeof(ent));
    memcpy(ent + 1, "ABCDEFGHI.PGN", 14u);
    ent[23] = 1u;
    if (fileui_entry_review(ent, name)) { return review_fail("long PGN base"); }
    memset(ent, 0, sizeof(ent));
    memcpy(ent + 1, "A.B.PGN", 8u);
    ent[13] = 1u;
    if (!fileui_entry_review(ent, name) || strcmp(name, "A.B") != 0) {
        return review_fail("PGN base with dot");
    }
    memcpy(ent + 1, "\x90!'~1.pGN", 10u);
    ent[15] = 1u;
    if (!fileui_entry_review(ent, name) || strcmp(name, "\x90!'~1") != 0) {
        return review_fail("OEM and punctuation in an SFN");
    }
    /* An empty base would paint as a skipped row and shift every pick. */
    memset(ent, 0, sizeof(ent));
    memcpy(ent + 1, ".PGN", 5u);
    ent[10] = 1u;
    if (fileui_entry_review(ent, name)) { return review_fail("PGN without base"); }
    memset(ent, 0, sizeof(ent));
    memcpy(ent + 1, "GAME.PGN", 9u);
    if (fileui_entry_review(ent, name)) { return review_fail("empty PGN"); }
    ent[14] = 1u;
    if (!fileui_entry_review(ent, name)) { return review_fail("valid PGN"); }
    ent[0] = FILEUI_ATTR_DIR;
    if (fileui_entry_review(ent, name)) { return review_fail("directory PGN"); }
    return 0;
}

static int test_review_mode(void)
{
    uint8_t ctx[8] = {0};
    char picked[43];
    /* A .PGN carries no stamp; the save shows the one in its name, not the
       directory's 31-12-26 23:59. */
    static const char opera[] = "\x09\x04\x05" " OPERA                   PGN";
    static const char game1[] = "\x0a\x04\x05" " GAME1    19-08-26 15:26 STJ";
    static const char header[] = "\x2a\x0c\xc7" "REVIEW GAMES";
    static const char footer[] = "\xa2\x03\x06" "ENTER-LOAD E-ERASE F- Favourite";
    static const char blank[] = "\x0a\x04\x07" "                            ";
    static const char none[] = "\x4a\x04\x07" "-NONE-";

    fileui_review = 1u;
    fileui_host_name = picked;
    /* Directory order; directories, empty files, .CFG and non-slot .STJ are
       skipped; the first page is full and one entry remains. */
    if (!fileui_render_ovl(ctx) || spectrum_fileui_count != 10u ||
        spectrum_fileui_used_mask != 1u || selected != 0x100 || frames != 1u) {
        return review_fail("review page 1 count");
    }
    if (memcmp(screen[9], opera, sizeof(opera)) != 0 ||
        memcmp(screen[10], game1, sizeof(game1)) != 0 ||
        strncmp(screen[11] + 3, " MORPHY  ", 9u) != 0 ||
        strncmp(screen[18] + 3, " TORNEO~2", 9u) != 0) {
        return review_fail("review rows");
    }
    if (memcmp(screen[5], header, sizeof(header)) != 0 ||
        screen[19][0] != 0 || memcmp(screen[20], footer, sizeof(footer)) != 0) {
        return review_fail("review header/footer");
    }
    /* Page 2 repaints every row: the remaining entry, then blanks. */
    ctx[SPECTRUM_OVL_CTX_FILEUI_PAGE] = 1u;
    ctx[SPECTRUM_OVL_CTX_FILEUI_KEY] = 1u;
    if (!fileui_render_ovl(ctx) || spectrum_fileui_count != 1u ||
        spectrum_fileui_used_mask != 0u || frames != 1u ||
        strncmp(screen[9] + 3, " G14     ", 9u) != 0 ||
        memcmp(screen[10], blank, sizeof(blank)) != 0) {
        return review_fail("review page 2");
    }
    /* PICK resolves the absolute list index to the full 8.3 name. */
    if (!fileui_nth_name(1u, picked, 0u) || strcmp(picked, "0168JF26.STJ") != 0 ||
        !fileui_nth_name(8u, picked, 0u) || strcmp(picked, "TORNEO~1.PgN") != 0 ||
        !fileui_nth_name(9u, picked, 0u) || strcmp(picked, "TORNEO~2.pgn") != 0 ||
        !fileui_nth_name(0u, picked, 1u) || strcmp(picked, "G14.PGN") != 0 ||
        fileui_nth_name(1u, picked, 1u)) {
        return review_fail("review pick names");
    }
    /* Cross both the old 250-entry cap and the 256-entry index boundary. */
    synthetic_count = 2565u;
    ctx[SPECTRUM_OVL_CTX_FILEUI_PAGE] = 25u;
    if (!fileui_render_ovl(ctx) || spectrum_fileui_count != 10u ||
        strcmp(screen[9] + 3, " G0000250                PGN") != 0 ||
        !fileui_nth_name(9u, picked, 25u) || strcmp(picked, "G0000259.PGN") != 0) {
        return review_fail("review page 25 and pick 260");
    }
    ctx[SPECTRUM_OVL_CTX_FILEUI_SEL] = 9u;
    fileui_pick_ovl(ctx);
    if (ctx[SPECTRUM_OVL_CTX_FILEUI_ACTION] != 1u || strcmp(picked, "G0000259.PGN") != 0) {
        return review_fail("review PICK page 25");
    }
    ctx[SPECTRUM_OVL_CTX_FILEUI_PAGE] = 0u;
    ctx[SPECTRUM_OVL_CTX_FILEUI_PAGE_HI] = 1u;
    if (!fileui_render_ovl(ctx) || spectrum_fileui_count != 5u ||
        strncmp(screen[9] + 3, " G0002560", 9u) != 0 ||
        !fileui_nth_name(4u, picked, 256u) || strcmp(picked, "G0002564.PGN") != 0 ||
        fileui_nth_name(5u, picked, 256u)) {
        return review_fail("review page 256");
    }
    ctx[SPECTRUM_OVL_CTX_FILEUI_SEL] = 4u;
    fileui_pick_ovl(ctx);
    if (ctx[SPECTRUM_OVL_CTX_FILEUI_ACTION] != 1u || strcmp(picked, "G0002564.PGN") != 0) {
        return review_fail("review PICK high page byte");
    }
    /* The last representable page is reachable without overflowing. */
    synthetic_count = 655360u;
    ctx[SPECTRUM_OVL_CTX_FILEUI_PAGE] = 0xffu;
    ctx[SPECTRUM_OVL_CTX_FILEUI_PAGE_HI] = 0xffu;
    if (!fileui_render_ovl(ctx) || spectrum_fileui_count != 10u ||
        spectrum_fileui_used_mask != 0u ||
        !fileui_nth_name(9u, picked, 0xffffu) || strcmp(picked, "G0655359.PGN") != 0) {
        return review_fail("review last representable page");
    }
    synthetic_count = 0u;
    ctx[SPECTRUM_OVL_CTX_FILEUI_PAGE_HI] = 0u;
    /* An empty folder says so instead of offering free slots. */
    dir_count = 3u;
    ctx[SPECTRUM_OVL_CTX_FILEUI_PAGE] = 0u;
    if (!fileui_render_ovl(ctx) || spectrum_fileui_count != 0u ||
        memcmp(screen[9], none, sizeof(none)) != 0 ||
        memcmp(screen[10], blank, sizeof(blank)) != 0) {
        return review_fail("review empty folder");
    }
    return 0;
}

/* LIST filters where entries are accepted, so RENDER's count and pages and
   PICK's index agree: PGN keeps the ten .PGN files, SAVED the one slot save.
   The other option bits do not filter. */
static int test_review_list(void)
{
    uint8_t ctx[8] = {0};
    char picked[43];

    fileui_review = 1u;
    fileui_host_name = picked;
    dir_count = sizeof(review_dir) / sizeof(review_dir[0]);
    netchesszx_review_flags = NETCHESSZX_REVIEW_LIST_PGN;
    if (!fileui_render_ovl(ctx) || spectrum_fileui_count != 10u ||
        spectrum_fileui_used_mask != 0u ||
        strncmp(screen[9] + 3, " OPERA   ", 9u) != 0 ||
        strncmp(screen[10] + 3, " MORPHY  ", 9u) != 0 ||
        strncmp(screen[18] + 3, " G14     ", 9u) != 0 ||
        !fileui_nth_name(1u, picked, 0u) || strcmp(picked, "MORPHY.PGN") != 0) {
        return review_fail("review LIST PGN");
    }
    netchesszx_review_flags = NETCHESSZX_REVIEW_LIST_SAVED | NETCHESSZX_REVIEW_AUTO |
                              NETCHESSZX_REVIEW_NOTES | NETCHESSZX_REVIEW_INFO;
    if (!fileui_render_ovl(ctx) || spectrum_fileui_count != 1u ||
        spectrum_fileui_used_mask != 0u ||
        strncmp(screen[9] + 3, " GAME1   ", 9u) != 0 ||
        strncmp(screen[10] + 3, "        ", 8u) != 0 ||
        fileui_nth_name(1u, picked, 0u)) {
        return review_fail("review LIST SAVED");
    }
    fileui_pick_ovl(ctx);
    if (ctx[SPECTRUM_OVL_CTX_FILEUI_ACTION] != 1u || strcmp(picked, "0168JF26.STJ") != 0) {
        return review_fail("review LIST SAVED pick");
    }
    netchesszx_review_flags = NETCHESSZX_REVIEW_AUTO | NETCHESSZX_REVIEW_INFO;
    if (!fileui_render_ovl(ctx) || spectrum_fileui_count != 10u ||
        spectrum_fileui_used_mask != 1u ||
        strncmp(screen[10] + 3, " GAME1   ", 9u) != 0) {
        return review_fail("review LIST ALL");
    }
    netchesszx_review_flags = 0u;
    return 0;
}

static void favourite_key(uint8_t *ctx)
{
    ctx[SPECTRUM_OVL_CTX_FILEUI_KEY] = 0u;
    fileui_pick_ovl(ctx);
    if (ctx[SPECTRUM_OVL_CTX_FILEUI_ACTION] != 1u) { return; }
    ctx[SPECTRUM_OVL_CTX_FILEUI_KEY] = 'F';
    fileui_pick_ovl(ctx);
    if (ctx[SPECTRUM_OVL_CTX_FILEUI_ACTION] != 0u) { return; }
    ctx[SPECTRUM_OVL_CTX_FILEUI_KEY] = 1u;
    fileui_render_ovl(ctx);
}

static int test_review_favourites(void)
{
    uint8_t ctx[8] = {0};
    char picked[43];

    fileui_review = 1u;
    fileui_host_name = picked;
    dir_count = sizeof(review_dir) / sizeof(review_dir[0]);
    marker_count = 0u;
    if (!fileui_render_ovl(ctx)) { return review_fail("favourite initial list"); }
    ctx[SPECTRUM_OVL_CTX_FILEUI_KEY] = 'F';
    favourite_key(ctx);
    if (ctx[SPECTRUM_OVL_CTX_FILEUI_ACTION] != 0u || marker_active_count() != 1u ||
        strncmp(screen[9] + 3, "*OPERA   ", 9u) || strcmp(picked, "OPERA.pGn")) {
        return review_fail("favourite toggle and redraw");
    }
    /* A fresh full render reads disk metadata, independent of overlay state. */
    ctx[SPECTRUM_OVL_CTX_FILEUI_KEY] = 0u;
    fileui_render_ovl(ctx);
    if (screen[9][3] != '*') { return review_fail("favourite reopen"); }
    ctx[SPECTRUM_OVL_CTX_FILEUI_KEY] = 'F';
    favourite_key(ctx);
    if (marker_active_count() || screen[9][3] != ' ') { return review_fail("favourite off"); }
    ctx[SPECTRUM_OVL_CTX_FILEUI_KEY] = 'F';
    favourite_key(ctx);
    ctx[SPECTRUM_OVL_CTX_FILEUI_KEY] = 'F';
    favourite_key(ctx);
    if (marker_active_count() || screen[9][3] != ' ') {
        return review_fail("repeated favourite on/off reuses metadata");
    }
    /* The second page uses its real name and preserves selection/page. */
    ctx[SPECTRUM_OVL_CTX_FILEUI_PAGE] = 1u;
    ctx[SPECTRUM_OVL_CTX_FILEUI_SEL] = 0u;
    ctx[SPECTRUM_OVL_CTX_FILEUI_KEY] = 1u;
    fileui_render_ovl(ctx);
    ctx[SPECTRUM_OVL_CTX_FILEUI_KEY] = 'F';
    favourite_key(ctx);
    if (marker_active_count() != 1u || strcmp(picked, "G14.PGN") ||
        strncmp(screen[9] + 3, "*G14", 4u) || ctx[SPECTRUM_OVL_CTX_FILEUI_PAGE] != 1u) {
        return review_fail("favourite paged pick");
    }
    ctx[SPECTRUM_OVL_CTX_FILEUI_KEY] = 'E';
    fileui_pick_ovl(ctx);
    if (marker_active_count() || ctx[SPECTRUM_OVL_CTX_FILEUI_ACTION] != 0u ||
        strcmp(picked, "G14.PGN")) { return review_fail("erase clears favourite"); }
    marker_write_error = 1;
    ctx[SPECTRUM_OVL_CTX_FILEUI_KEY] = 'F';
    favourite_key(ctx);
    if (ctx[SPECTRUM_OVL_CTX_FILEUI_ACTION] != SPECTRUM_OVL_FILEUI_ACT_IO || marker_active_count()) {
        return review_fail("favourite write error");
    }
    marker_write_error = 0;
    marker_error = 1;
    fileui_render_ovl(ctx);
    if (ctx[SPECTRUM_OVL_CTX_FILEUI_ACTION] != 0xffu) {
        return review_fail("favourite read error");
    }
    marker_error = 0;
#ifdef NETCHESSZX_SPECTRANEXT
    mkdir_calls = 0u;
#endif
    /* Equal basenames of different types never share a marker. */
    if (fileui_favourite("SAME", 'P', 'F') != 1u ||
        fileui_favourite("SAME", 0u, 0u) != 0u ||
        fileui_favourite("SAME", 'P', 0u) != 1u) {
        return review_fail("favourite type identity");
    }
#ifdef NETCHESSZX_SPECTRANEXT
    if (mkdir_calls != 1u) {
        return review_fail("favourite materializes /CFG before create");
    }
#endif
    marker_probe_error = 1;
    if (fileui_favourite("SAME", 'P', 0u) != 0xffu) {
        return review_fail("marker probe read failure is visible");
    }
    marker_probe_error = 0;
    /* FILE supplies a bare STJ basename. Cleanup uses it without a rescan. */
    strcpy(picked, "0168JF26");
    if (fileui_favourite(picked, 0u, 'F') != 1u) {
        return review_fail("saved-game favourite fixture");
    }
    fileui_review = 0u;
    ctx[SPECTRUM_OVL_CTX_FILEUI_KEY] = 'G';
    fileui_pick_ovl(ctx);
    if (ctx[SPECTRUM_OVL_CTX_FILEUI_ACTION] != 0u ||
        fileui_favourite(picked, 0u, 0u) != 0u || strcmp(picked, "0168JF26")) {
        return review_fail("game FILE erase cleans favourite");
    }
#ifdef NETCHESSZX_SPECTRANEXT
    strcpy(picked, "01AB.CDE");
    if (fileui_favourite(picked, 0u, 'F') != 1u) {
        return review_fail("dotted save marker fixture");
    }
    fileui_pick_ovl(ctx);
    if (ctx[SPECTRUM_OVL_CTX_FILEUI_ACTION] != 0u ||
        fileui_favourite(picked, 0u, 0u) != 0u || strcmp(picked, "01AB.CDE")) {
        return review_fail("dotted save cleanup preserves bare name");
    }
#endif
    fileui_review = 1u;
    /* A foreign file with a reserved suffix is never mutated. */
    if (fileui_favourite("FOREIGN", 'P', 'F') != 1u) {
        return review_fail("foreign marker fixture");
    }
    marker_sizes[marker_count - 1u] = 1u;
    if (fileui_favourite("FOREIGN", 'P', 'F') != 0xffu ||
        fileui_favourite("FOREIGN", 'P', 'E') != 0u ||
        fileui_favourite("FOREIGN", 'P', 0u) != 0u ||
        marker_sizes[marker_count - 1u] != 1u) {
        return review_fail("nonempty marker collision preserves bytes");
    }
#ifdef NETCHESSZX_SPECTRANEXT
    strcpy(markers[marker_count - 1u] + strlen(markers[marker_count - 1u]) - 1u, "D");
    if (fileui_favourite("FOREIGN", 'P', 'F') != 0xffu ||
        marker_sizes[marker_count - 1u] != 1u) {
        return review_fail("nonempty off marker collision preserves bytes");
    }
#endif
    marker_count = 0u;
    return 0;
}

int main(void)
{
    char names[FILEUI_CANDIDATE_BYTES] = {0};
    char *slot1 = fileui_candidate(names, 1u);
    char *slot2 = fileui_candidate(names, 2u);
    /* The date is the stamp in the name: 016AJF26 = 19-10-26 15:26. */
    static const char saved1[] = "\x0b\x04\x05" "GAME1    19-10-26 15:26 ";
    static const char saved10[] = "\x12\x04\x05" "GAME10   19-10-26 15:26 ";
    static const char no_clock[] = "\x0b\x04\x05" "GAME2                   ";
    static const char free_row[] = "\x12\x04\x07" "-FREE-                  ";
    static const char heading[] = "\x02\x03\x07" "LOAD GAME";
    static const char empty_footer[] = "\x14\x04\x05";
    static const char game_footer[] = "\xa2\x03\x06" "ENTER-LOAD/SAVE S-SAVE E-ERASE";
    FILEUI_TEXT(heading_text, 2u, 3u, 7u, 10, "LOAD GAME");
    FILEUI_TEXT(empty_footer_text, 20u, 4u, 5u, 1, "");

    /* FILEUI_TEXT stores the descriptor ikkle_abs_at reads, unpadded. */
    if (sizeof(heading_text) != sizeof(heading) ||
        memcmp(&heading_text, heading, sizeof(heading)) != 0) {
        fputs("FAIL: FILEUI heading descriptor\n", stderr);
        return 1;
    }
    spectrum_render_ikkle_abs_at((const char *)&empty_footer_text);
    if (memcmp(rendered_row, empty_footer, sizeof(empty_footer)) != 0) {
        fputs("FAIL: FILEUI empty footer descriptor\n", stderr);
        return 1;
    }
    spectrum_render_ikkle_abs_at((const char *)&fileui_footer_game);
    if (memcmp(rendered_row, game_footer, sizeof(game_footer)) != 0 ||
        (unsigned char)rendered_row[1] + strlen(rendered_row + 3) > 34u) {
        fputs("FAIL: FILEUI game footer fits board frame\n", stderr);
        return 1;
    }
    spectrum_render_ikkle_abs_at((const char *)&fileui_footer_cpu);
    if (2u * (unsigned char)rendered_row[1] + strlen(rendered_row + 3) != 36u) {
        fputs("FAIL: FILEUI CPU footer centered over the board\n", stderr);
        return 1;
    }
    spectrum_render_ikkle_abs_at((const char *)&fileui_footer_cpu_load);
    if (strcmp(rendered_row + 3, "ENTER-LOAD E-ERASE") != 0 ||
        2u * (unsigned char)rendered_row[1] + strlen(rendered_row + 3) != 36u) {
        fputs("FAIL: FILEUI CPU load footer centered over the board\n", stderr);
        return 1;
    }

    if (!fileui_keep_newest(slot1, "0168JF26") ||
        fileui_keep_newest(slot1, "0167JF26") ||
        strcmp(slot1, "0168JF26") != 0 ||
        !fileui_keep_newest(slot1, "0169JF26") ||
        strcmp(slot1, "0169JF26") != 0 ||
        !fileui_keep_newest(slot2, "02000000") ||
        strcmp(slot2, "02000000") != 0) {
        fputs("FAIL: FILEUI duplicate policy\n", stderr);
        return 1;
    }
    if (!fileui_keep_newest(slot1, "016AJF26") ||
        strcmp(slot1, "016AJF26") != 0) {
        fputs("FAIL: FILEUI newest name\n", stderr);
        return 1;
    }
    fileui_row(2u, "016AJF26");
    if (memcmp(rendered_row, saved1, sizeof(saved1)) != 0) {
        fputs("FAIL: FILEUI saved row descriptor\n", stderr);
        return 1;
    }
    fileui_row(9u, "106AJF26");
    if (memcmp(rendered_row, saved10, sizeof(saved10)) != 0) {
        fputs("FAIL: FILEUI slot 10 descriptor\n", stderr);
        return 1;
    }
    fileui_row(9u, 0);
    if (memcmp(rendered_row, free_row, sizeof(free_row)) != 0) {
        fputs("FAIL: FILEUI free row descriptor\n", stderr);
        return 1;
    }
    /* A save made before the clock was ready (000000) shows no date. */
    fileui_row(2u, "02000000");
    if (memcmp(rendered_row, no_clock, sizeof(no_clock)) != 0) {
        fputs("FAIL: FILEUI no-clock row descriptor\n", stderr);
        return 1;
    }
    if (test_directory_failures()) { return 1; }
#ifndef NETCHESSZX_SPECTRANEXT
    if (test_interrupted_overwrite()) { return 1; }
#endif
    if (test_review_entry_policy() || test_review_mode() || test_review_list() ||
        test_review_favourites()) {
        return 1;
    }
    puts("FILEUI duplicate policy, review mode and row descriptors ok");
    return 0;
}
