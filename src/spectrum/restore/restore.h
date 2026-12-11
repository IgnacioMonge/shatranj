#ifndef NETCHESSZX_SPECTRUM_RESTORE_H
#define NETCHESSZX_SPECTRUM_RESTORE_H

#include <stdint.h>

#include "spectrum/board/board.h"
#include "common/savegame/savegame_format.h"

uint8_t spectrum_restore_build_b64(const spectrum_board_snapshot_t *snap,
                                   const netchesszx_save_meta_t *meta,
                                   char *b64);
#if defined(NETCHESSZX_SDCC_IY) && !defined(NETCHESSZX_HOST_TEST)
/* The Z80 entry shares the build entry's stack order (see restore.c). */
uint8_t spectrum_restore_decode_ctx(const spectrum_board_snapshot_t *snap,
                                    netchesszx_save_meta_t *meta,
                                    const char *b64);
#define spectrum_restore_decode(b64, snap, meta) \
    spectrum_restore_decode_ctx((snap), (meta), (b64))
#else
uint8_t spectrum_restore_decode(const char *b64,
                                spectrum_board_snapshot_t *snap,
                                netchesszx_save_meta_t *meta);
#endif

#endif
