#ifndef SHATRANJ_SPECTRUM_STUDY_RUN_LAYOUT_H
#define SHATRANJ_SPECTRUM_STUDY_RUN_LAYOUT_H

/* Constants of study_run_asm.inc; study.c checks them against the C. */
#define SR_WS NETCHESSZX_LOWRAM_MOVE_LOG_ADDR
#define SR_CTX NETCHESSZX_LOWRAM_OVERLAY_CONTEXT_ADDR
#ifdef SPECTRUM_STUDY_RAM_CACHE
#define SR_SIZE 461
#else
#define SR_SIZE 459
#endif
/* The overlay ids follow REVIEW_IO in one order on every target. */
#if defined(NETCHESSZX_NEXT)
#define SR_IO 18
#elif defined(NETCHESSZX_SPECTRANEXT)
#define SR_IO 20
#else
#define SR_IO 19
#endif

#endif
