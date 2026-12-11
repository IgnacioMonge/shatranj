#ifndef NETCHESSZX_CHESS_PGN_RESOLVE_H
#define NETCHESSZX_CHESS_PGN_RESOLVE_H

#include "common/chess/action.h"
#include "common/chess/pgn.h"

#ifdef __cplusplus
extern "C" {
#endif

#define NETCHESSZX_PGN_ERR_ILLEGAL (-9)
#define NETCHESSZX_PGN_ERR_AMBIGUOUS (-10)
#define NETCHESSZX_PGN_ERR_SUFFIX (-11)

/* ASCII cells, '.' empty, uppercase white; side 0 white / 1 black.
   Start cursor at zero. Returns 1 candidate, 0 exhausted, negative on error.
   Candidates still require the existing rules engine's legality check. */
int netchesszx_pgn_next_candidate(const char cells[64], uint8_t side,
                                 const netchesszx_pgn_san_t *san,
                                 uint8_t *cursor, netchesszx_action_t *out);

/* A non-mutating legality callback returns nonzero for a legal action.
   Exactly one matching legal move is required; failure leaves out intact. */
typedef uint8_t (*netchesszx_pgn_legal_fn)(void *, const netchesszx_action_t *);
int netchesszx_pgn_resolve_san(const char cells[64], uint8_t side,
                              const netchesszx_pgn_san_t *san,
                              netchesszx_pgn_legal_fn legal, void *context,
                              netchesszx_action_t *out);
/* Check after the selected action is applied: state uses rules_compact.h's
   NONE/CHECK/MATE/STALEMATE values. Does not change board or descriptor. */
int netchesszx_pgn_suffix_matches(const netchesszx_pgn_san_t *san,
                                 uint8_t check_state);

#ifdef __cplusplus
}
#endif
#endif
