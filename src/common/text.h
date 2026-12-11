#ifndef NETCHESSZX_COMMON_TEXT_H
#define NETCHESSZX_COMMON_TEXT_H

#ifdef __cplusplus
extern "C" {
#endif

/* Return the suffix after a complete prefix, or NULL on mismatch.
   Implemented in common/protocol/game_protocol.c; keep that translation unit
   linked for users of this declaration; the desktop glob skips C files at the
   root of common. */
#ifdef NETCHESSZX_SDCC_IY
/* Z80: the callee pops its arguments, sparing each caller's cleanup. */
#define NETCHESSZX_TEXT_CALLEE __z88dk_callee
#else
#define NETCHESSZX_TEXT_CALLEE
#endif
const char *netchess_after_prefix(const char *text, const char *prefix)
    NETCHESSZX_TEXT_CALLEE;
/* Nonzero only when text equals token; implemented beside the above. */
unsigned char netchess_text_is(const char *text, const char *token)
    NETCHESSZX_TEXT_CALLEE;

#ifdef __cplusplus
}
#endif

#endif
