#ifndef NETCHESSZX_PGN_INTERNAL_H
#define NETCHESSZX_PGN_INTERNAL_H

#include "common/chess/pgn.h"

enum {
    PGN_SCAN, PGN_TOKEN, PGN_BRACE, PGN_LINE, PGN_NAG,
    PGN_TAG_NAME, PGN_TAG_SPACE, PGN_TAG_VALUE, PGN_TAG_ESCAPE,
    PGN_TAG_END, PGN_BOM1, PGN_BOM2
};

/* Non-null initialized parser: public feed validates pointers; native entries
   receive the Study-owned workspace through the fixed overlay context. */
int8_t netchesszx_pgn_lex(netchesszx_pgn_parser_t *parser, uint8_t byte);
int8_t netchesszx_pgn_tag_feed(netchesszx_pgn_parser_t *parser, uint8_t byte);

#endif
