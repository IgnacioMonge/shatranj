#include "spectrum/restore/restore.h"
#include "spectrum/overlay/overlay.h"

#if defined(NETCHESSZX_SDCC_IY) && !defined(NETCHESSZX_HOST_TEST)
/* The inline ASM hardcodes these literals (C macros carry a u suffix). The
   stack holds snap, meta, b64: the context order, so one LDIR stores all. */
typedef char spectrum_restore_asm_contract[
    SPECTRUM_OVL_CTX_RESTORE_SNAP_LO == 0 &&
    SPECTRUM_OVL_CTX_RESTORE_META_LO == 2 &&
    SPECTRUM_OVL_CTX_RESTORE_TEXT_LO == 4 &&
    SPECTRUM_OVL_RESTORE == 11 && SPECTRUM_OVL_RESTORE_BUILD_FRAME == 0 &&
    SPECTRUM_OVL_RESTORE_DECODE == 1 ? 1 : -1];

/* 0x01 is LD BC,nn: it swallows the build entry's LD A,0. */
uint8_t spectrum_restore_decode_ctx(const spectrum_board_snapshot_t *snap,
                                    netchesszx_save_meta_t *meta,
                                    const char *b64) __naked
{
    (void)snap;
    (void)meta;
    (void)b64;
#asm
    EXTERN _spectrum_overlay_context
    ld a,1
    defb 0x01
_spectrum_restore_build_b64:
    ld a,0
    ld d,a
    ld e,11
    ld hl,2
    add hl,sp
    push de
    ld de,_spectrum_overlay_context
    ld bc,6
    ldir
    call _spectrum_overlay_exec_cached
    ret
#endasm
}
#else
uint8_t spectrum_restore_build_b64(const spectrum_board_snapshot_t *snap,
                                   const netchesszx_save_meta_t *meta,
                                   char *b64)
{
    uint16_t snap_ptr = (uint16_t)snap;
    uint16_t meta_ptr = (uint16_t)meta;
    uint16_t text_ptr = (uint16_t)b64;

    SPECTRUM_OVL_CTX_SET16(SPECTRUM_OVL_CTX_RESTORE_SNAP_LO,
                           SPECTRUM_OVL_CTX_RESTORE_SNAP_HI, snap_ptr);
    SPECTRUM_OVL_CTX_SET16(SPECTRUM_OVL_CTX_RESTORE_META_LO,
                           SPECTRUM_OVL_CTX_RESTORE_META_HI, meta_ptr);
    SPECTRUM_OVL_CTX_SET16(SPECTRUM_OVL_CTX_RESTORE_TEXT_LO,
                           SPECTRUM_OVL_CTX_RESTORE_TEXT_HI, text_ptr);
    return spectrum_overlay_exec_cached(SPECTRUM_OVL_RESTORE,
                                        SPECTRUM_OVL_RESTORE_BUILD_FRAME);
}

uint8_t spectrum_restore_decode(const char *b64,
                                spectrum_board_snapshot_t *snap,
                                netchesszx_save_meta_t *meta)
{
    uint16_t text_ptr = (uint16_t)b64;
    uint16_t snap_ptr = (uint16_t)snap;
    uint16_t meta_ptr = (uint16_t)meta;

    SPECTRUM_OVL_CTX_SET16(SPECTRUM_OVL_CTX_RESTORE_TEXT_LO,
                           SPECTRUM_OVL_CTX_RESTORE_TEXT_HI, text_ptr);
    SPECTRUM_OVL_CTX_SET16(SPECTRUM_OVL_CTX_RESTORE_SNAP_LO,
                           SPECTRUM_OVL_CTX_RESTORE_SNAP_HI, snap_ptr);
    SPECTRUM_OVL_CTX_SET16(SPECTRUM_OVL_CTX_RESTORE_META_LO,
                           SPECTRUM_OVL_CTX_RESTORE_META_HI, meta_ptr);
    return spectrum_overlay_exec_cached(SPECTRUM_OVL_RESTORE,
                                        SPECTRUM_OVL_RESTORE_DECODE);
}
#endif
