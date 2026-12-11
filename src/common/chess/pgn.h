#ifndef NETCHESSZX_CHESS_PGN_H
#define NETCHESSZX_CHESS_PGN_H

#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

#define NETCHESSZX_PGN_TOKEN_MAX 15u
#define NETCHESSZX_PGN_TAG_NAME_MAX 15u
#define NETCHESSZX_PGN_TAG_VALUE_MAX 127u
#define NETCHESSZX_PGN_RAV_MAX 16u
#define NETCHESSZX_PGN_ANY 0xffu

enum {
    NETCHESSZX_PGN_NONE = 0,
    NETCHESSZX_PGN_MOVE = 1,
    NETCHESSZX_PGN_RESULT = 2,
    NETCHESSZX_PGN_DONE = 3,
    NETCHESSZX_PGN_NOTE = 4,
    NETCHESSZX_PGN_ERR_NULL = -1,
    NETCHESSZX_PGN_ERR_SYNTAX = -2,
    NETCHESSZX_PGN_ERR_LIMIT = -3,
    NETCHESSZX_PGN_ERR_UNSUPPORTED = -4,
    NETCHESSZX_PGN_ERR_RESULT = -5,
    NETCHESSZX_PGN_ERR_MULTIPLE = -6,
    NETCHESSZX_PGN_ERR_TRAILING = -7,
    NETCHESSZX_PGN_ERR_FINISHED = -8
};

enum {
    NETCHESSZX_PGN_RESULT_NONE = 0,
    NETCHESSZX_PGN_WHITE_WINS = 1,
    NETCHESSZX_PGN_BLACK_WINS = 2,
    NETCHESSZX_PGN_DRAW = 3,
    NETCHESSZX_PGN_UNFINISHED = 4
};

/* Syntax only: legality, uniqueness and check/mate claims need a rules adapter.
   File/rank constraints are 0..7 (a/1 first) or ANY; to is a8-first 0..63.
   Piece is uppercase, promotion lowercase or zero; castle is 0/1/2
   (none/king side/queen side); suffix is 0/1/2 (none/check/mate). */
typedef struct {
    char piece;
    uint8_t from_file;
    uint8_t from_rank;
    uint8_t to;
    char promotion;
    uint8_t capture;
    uint8_t castle;
    uint8_t suffix;
} netchesszx_pgn_san_t;

/* Caller-owned fixed storage. Fields other than offset/result are private.
   offset counts consumed bytes, including the byte that caused an error. */
typedef struct {
    uint32_t offset;
    char text[NETCHESSZX_PGN_TAG_VALUE_MAX + 1u];
    char tag[NETCHESSZX_PGN_TAG_NAME_MAX + 1u];
    uint8_t len;
    uint8_t tag_len;
    uint8_t state;
    uint8_t rav_depth;
    uint8_t line_start;
    uint8_t result;
    uint8_t header_result;
    uint8_t nag_value;
    uint8_t nag_digits;
    uint8_t has_move;
    uint8_t movetext;
    uint8_t number_pending;
    uint8_t finished;
    uint8_t tag_active;
    int8_t error;
} netchesszx_pgn_parser_t;

void netchesszx_pgn_init(netchesszx_pgn_parser_t *parser);
/* Consumes exactly one byte. MOVE writes out; other results leave it intact.
   A '*' ending SAN returns MOVE and also sets parser.result. NOTE marks the
   first visible byte of a main-line {...} or ; comment, outside [...]
   commands (offset - 1 is its position). Events are tentative until finish
   returns DONE. Errors are sticky. */
int netchesszx_pgn_feed(netchesszx_pgn_parser_t *parser, uint8_t byte,
                       netchesszx_pgn_san_t *out);
/* Flushes EOF, requires one result and balanced syntax. Safe to repeat. */
int netchesszx_pgn_finish(netchesszx_pgn_parser_t *parser);
/* Failure leaves out intact. Accepts the standard !/? annotation suffixes. */
int netchesszx_pgn_parse_san(const char *text, netchesszx_pgn_san_t *out);

#ifdef __cplusplus
}
#endif

#endif
