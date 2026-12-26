#ifndef NETCHESSZX_SPECTRUM_STUDY_H
#define NETCHESSZX_SPECTRUM_STUDY_H

#include "spectrum/study/pgn.h"
#include "spectrum/board/board.h"
#include "common/savegame/savegame_format.h"
#include "spectrum/lowram_map.h"
#include "spectrum/board3d_caps.h"
#include <stddef.h>

#if defined(NETCHESSZX_CLASSIC_BOOT) && !defined(NETCHESSZX_NEXT) && \
    !defined(NETCHESSZX_SPECTRANEXT)
#define SPECTRUM_STUDY_RAM_CACHE 1
#endif

/* The STUDY step redraw, panel window and GOTO walk, and the source
   overlays' GOTO prompt, run in ASM on the target; host builds keep the C.
   A test may predefine 0 for the C reference. */
#ifndef STUDY_ASM_KERNELS
#if defined(NETCHESSZX_SDCC_IY) && !defined(NETCHESSZX_HOST_TEST)
#define STUDY_ASM_KERNELS 1
#else
#define STUDY_ASM_KERNELS 0
#endif
#endif

enum {
    STUDY_EXIT, STUDY_UI, STUDY_SOURCE, STUDY_IO, STUDY_RESET,
    STUDY_LEGAL, STUDY_APPLY, STUDY_UNDO, STUDY_DECODE,
    STUDY_SNAPSHOT, STUDY_RESTORE, STUDY_CHECK, STUDY_PGN, STUDY_NEXT_SET,
    STUDY_RESOLVE, STUDY_INFO, STUDY_STJ_NOTES, STUDY_HELP
};
enum {
    STUDY_READ_SOURCE, STUDY_WRITE_CACHE, STUDY_READ_CACHE,
    STUDY_CREATE_CACHE, STUDY_DELETE_CACHE, STUDY_READ_HEADER,
    STUDY_PAINT_WINDOW,
    /* SHATNOT.TMP's operations last: REVIEW_IO picks its path by order. */
    STUDY_PAINT_CHAT, STUDY_WRITE_NOTE
};

/* One SHATREV.TMP record per ply: the packed move, its board undo and the
   SAN shown in the review panel (NUL-padded; empty when SAN failed). */
#define STUDY_NOTES_OWNED 2u /* cache_owned: SHATNOT.TMP may exist */
#define STUDY_SAN_SIZE 8u
typedef struct {
    uint8_t packed[2];
    spectrum_board_undo_t undo;
    char san[STUDY_SAN_SIZE];
} spectrum_study_record_t;
#define STUDY_RECORD_SIZE ((uint8_t)sizeof(spectrum_study_record_t))

/* SHATNOT.TMP holds one record-shaped entry per noted ply, in ply order:
   the move's packed and SAN fields as in the cache, so REVIEW_IO prints the
   note's move like the panel, and the undo slot replaced by the ply (bit 15:
   a ';' comment, which ends at the line end) and the 24-bit PGN offset of
   the note's first visible byte. A ply keeps its first note. */
#define STUDY_NOTE_PLY 2u
#define STUDY_NOTE_OFFSET 4u
#define STUDY_NOTE_LINE 0x8000u

/* PGN tags for the CHAT area (Setup's INFO), as REVIEW_PGN stages them in
   io during the tags and keeps them from the move text on: White and Black
   for the moves header labels, Event, Round and Date for the first chat
   lines, each NUL padded and empty when absent. */
#define STUDY_INFO_NAME 10u
typedef struct {
    char name[2][STUDY_INFO_NAME];
    char event[23];
    char date[11];
    char round[9];
} spectrum_study_info_t;
/* What the INFO area shows: metadata and metrics, the current PGN ply's note.
   FRESH: INFO still to paint. SHOWN: the note rows hold text. WRAP: a note
   is being painted over several reads. */
#define STUDY_CHAT_INFO 1u
#define STUDY_CHAT_NOTES 2u
#define STUDY_CHAT_FRESH 4u
#define STUDY_CHAT_SHOWN 8u
#define STUDY_CHAT_WRAP 16u

typedef struct {
    /* First, so the PGN overlays and test_pgn_z80.py find the parser at the
       arena's own address. */
    union {
        spectrum_pgn_state_t pgn;
        struct {
            spectrum_board_snapshot_t final;
            char b64[60];
            netchesszx_save_meta_t meta;
            uint8_t info[32]; /* STJ2 INFO, retained outside the decoder's fields */
        } stj;
        /* After a PGN's tags: final as for STJ (written at the end), and
           INFO's tags in parser bytes the move text no longer uses. */
        struct {
            spectrum_board_snapshot_t final;
            spectrum_study_info_t info;
        } ui;
    } source;
    uint32_t source_offset;
    /* Request: record index for READ/WRITE_CACHE, byte offset otherwise.
       REVIEW_IO converts cache indices to bytes once before seeking. */
    uint32_t io_offset;
    uint16_t count;
    uint16_t seen;
    uint16_t crc;
    uint16_t expected_crc;
    uint16_t depth;
    uint16_t total;
    uint16_t cursor;
    uint8_t request;
    uint8_t owner;
    uint8_t phase;
    uint8_t ui_phase;
    uint8_t result;
    uint8_t key;
    uint8_t io_op;
    uint8_t io_len;
    uint8_t input_pos;
    uint8_t input_len;
    uint8_t kind;
    uint8_t pgn_op;
    uint8_t eof;
    uint8_t error;
    uint8_t snapshot_current;
    uint8_t cache_owned; /* bit 0: SHATREV.TMP; bit 1: SHATNOT.TMP */
    uint8_t check;      /* board state after the last validated ply */
    uint8_t san_mode;   /* panel shows SAN (else coordinates) */
    uint8_t view_valid; /* the move panel shows rows from view_row */
    uint8_t playing;    /* automatic steps; TAB/menu navigation retain playback */
    uint8_t menu_open;  /* the descriptor belongs to the currently loaded UI */
    uint8_t key_held;   /* last raw key, retained across cache/BOARD calls */
    uint16_t view_row;  /* first move pair (0-based) of the panel window */
    uint16_t marked;    /* ply carrying the panel marker, 0 for none */
    char path[43];
    uint8_t io[80];
    uint8_t input[64];
    spectrum_study_record_t record;
    char move[GAME_MOVE_TEXT_LEN + 1u];
    /* Panel rows, negated for the window kernel's 16-bit adds: the whole
       panel (STUDY_PANEL_ROWS), or the game's moves area beside CHAT. These
       and GOTO's pair sit ahead of ram_bytes so the ASM kernels' offsets
       match on every target. */
    uint16_t panel_neg_rows;
    uint16_t panel_neg_half; /* 0 - rows / 2: the window centres the cursor */
    uint16_t target;    /* GOTO's ply while jump walks toward it */
    uint8_t jump;       /* GOTO steps without painting until target */
    uint8_t chat;            /* STUDY_CHAT_* */
    uint16_t notes;          /* SHATNOT.TMP entries */
    uint16_t note_ply;       /* 1 + the last entry's ply, 0 before any */
#ifdef SPECTRUM_STUDY_RAM_CACHE
    uint16_t ram_bytes; /* valid write-through prefix; 0xffff disables RAM */
#endif
    uint8_t batch_count; /* PGN records retained in io until the next write */
    char duration[9]; /* validated explicit PGN elapsed HH:MM:SS, empty if unknown */
    uint16_t note_low;  /* proven note-free interval [low, high), high 0 invalid */
    uint16_t note_high;
    uint8_t note_row;  /* first CHAT row below INFO (0 when NOTES alone) */
} spectrum_study_t;

/* Before replay starts, the STJ header read borrows io and the unused input
   buffer as one span. Address it through the enclosing object's bytes. */
#define STUDY_HEADER_BYTES(w) ((uint8_t *)(w) + offsetof(spectrum_study_t, io))

/* The five-tab profile uses the existing TabOption descriptor layout:
   FILE, PLAY (START/STOP and GOTO), THEME (BOARD, ASSET, FLIP, optional
   VIEW, and COORD/SAN), HELP and EXIT. */
#ifdef NETCHESSZX_BOARD_3D
#define STUDY_MENU_CALLBACKS 10u
#else
#define STUDY_MENU_CALLBACKS 9u
#endif
typedef struct {
    uint8_t count;
    const char *labels;
    const char *sub_labels;
    void (*const *callbacks)(void);
    uint8_t tabs[5]; /* STUDY_MENU_TAB */
} spectrum_study_menu_t;
extern const spectrum_study_menu_t spectrum_study_menu;
/* First child label and callback, and how many; 0 = a direct tab. */
#define STUDY_MENU_TAB(first, count) ((first) * 8u + (count))
enum {
    STUDY_KEY_NOTAT = 0x97u, STUDY_KEY_VIEW = 0x98u, STUDY_KEY_PLAY = 0x99u,
    STUDY_KEY_GOTO = 0x9au, STUDY_KEY_HELP = 0x9bu
};
#ifndef NETCHESSZX_HOST_TEST
typedef char spectrum_study_menu_layout[
    offsetof(spectrum_study_menu_t, callbacks) == 5u &&
    offsetof(spectrum_study_menu_t, tabs) == 7u &&
    sizeof(spectrum_study_menu_t) == 12u ? 1 : -1];
#endif

#define SPECTRUM_STUDY_ARENA_SIZE \
    (NETCHESSZX_LOWRAM_MOVE_LOG_SIZE + NETCHESSZX_LOWRAM_CHAT_LOG_SIZE)
typedef char spectrum_study_budget[
    sizeof(spectrum_study_t) <= SPECTRUM_STUDY_ARENA_SIZE &&
    NETCHESSZX_LOWRAM_MOVE_LOG_END == NETCHESSZX_LOWRAM_CHAT_LOG_ADDR
    ? 1 : -1];
typedef char spectrum_study_source_first[
    offsetof(spectrum_study_t, source) == 0u ? 1 : -1];
/* INFO lives past final and past the longest move-text token, below the
   parser fields the move text keeps using. */
typedef char spectrum_study_info_place[
    offsetof(spectrum_study_t, source.ui.info) >=
        offsetof(spectrum_study_t, source.pgn.parser.text) +
        NETCHESSZX_PGN_TOKEN_MAX + 1u &&
    offsetof(spectrum_study_t, source.ui.info) + sizeof(spectrum_study_info_t) <=
        offsetof(spectrum_study_t, source.pgn.parser.len) ? 1 : -1];
typedef char spectrum_study_record_size[
    sizeof(spectrum_study_record_t) == 15u ? 1 : -1];
/* The panel reads one row (two records) per cache read. */
typedef char spectrum_study_row_fits_io[
    2u * sizeof(spectrum_study_record_t) <= 80u ? 1 : -1];

#ifdef NETCHESSZX_HOST_TEST
extern spectrum_study_t *spectrum_study_host_workspace;
#define SPECTRUM_STUDY_CONTEXT(ctx) ((void)(ctx), spectrum_study_host_workspace)
#else
/* The workspace always sits at the arena (study.c), so zsdcc reaches each
   field as an absolute address instead of through a pointer from ctx. */
static __at(NETCHESSZX_LOWRAM_MOVE_LOG_ADDR) spectrum_study_t spectrum_study_ws;
#define SPECTRUM_STUDY_CONTEXT(ctx) ((void)(ctx), &spectrum_study_ws)
#endif

/* Games are picked from the saved-game folder by the FILE browser. */
#ifdef NETCHESSZX_SPECTRANEXT
#define STUDY_DIR "/CFG/"
#else
#define STUDY_DIR "/SYS/CONFIG/"
#endif
/* sizeof("/CFG/SHATREV.TMP"): SpectraNext's path copy at io's end. A number,
   since zsdcc emits a sizeof'd string literal as dead overlay data. */
#define STUDY_XFS_CACHE_PATH_SIZE 17u

/* Only Setup may enter; the network session and both log buffers are inactive.
   No pointer into this arena survives return to Setup. name is the 8.3 file
   name inside STUDY_DIR; .PGN selects the PGN source, anything else STJ.
   Bit 0: the replay painted the board area and blanked the right panel
   (clear when the game was rejected before anything was drawn). Bit 1: the
   study ended on an error, already reported on the notice row unless bit 2
   says the STUDY overlay itself failed to load and reported nothing.
   Bit 3: FILE requests another pick rather than returning to Setup. */
uint8_t spectrum_study_run(const char *name) __z88dk_fastcall;

#endif
