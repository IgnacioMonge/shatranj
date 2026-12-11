#ifndef NETCHESSZX_SPECTRUM_STUDY_PGN_H
#define NETCHESSZX_SPECTRUM_STUDY_PGN_H

#include "common/chess/pgn_resolve.h"

/* All state belongs to offline Study's inactive log arena, never the overlay.
   The PGN overlays address it at the arena's fixed address. action carries
   the RULES_RESOLVE request: from is the file/row filter, to the target,
   promo the piece type and capture flag.
   PARSE_SAN prepares that request and selects Study's next effect directly.
   FEED/TAG: ctx[5..6] retained input pointer, ctx[7] bytes remaining (<=64).
   They advance/decrement those fields until an event, tag handoff or empty.
   With ctx[7]==0 they consume state.byte once, for single-byte callers. */
typedef struct {
    netchesszx_pgn_parser_t parser;
    netchesszx_pgn_san_t san;
    uint8_t byte;
    netchesszx_action_t action;
    int8_t status;
} spectrum_pgn_state_t;

#define SPECTRUM_PGN_TAG 0u
#define SPECTRUM_PGN_INIT 1u
#define SPECTRUM_PGN_FINISH 2u
#define SPECTRUM_PGN_FEED 3u
#define SPECTRUM_PGN_PARSE_SAN 4u

typedef char spectrum_pgn_state_budget[(sizeof(spectrum_pgn_state_t) <= 184u) ? 1 : -1];

#endif
