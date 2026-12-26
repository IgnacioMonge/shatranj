#include "spectrum/saveload/saveload.h"
#include "spectrum/overlay/overlay.h"

#if SPECTRUM_SAVELOAD_LOAD != SPECTRUM_OVL_SAVELOAD_LOAD_NCZS || \
    SPECTRUM_SAVELOAD_SAVE != SPECTRUM_OVL_SAVELOAD_SAVE_NCZS || \
    SPECTRUM_SAVELOAD_ERASE != SPECTRUM_OVL_SAVELOAD_ERASE_NCZS || \
    SPECTRUM_SAVELOAD_STAGE != SPECTRUM_OVL_SAVELOAD_STAGE
#error SAVELOAD operations must match the overlay entry ABI
#endif
#if SPECTRUM_RECOVERY_WRITE != SPECTRUM_OVL_RECOVERY_WRITE || \
    SPECTRUM_RECOVERY_CAPTURE != SPECTRUM_OVL_RECOVERY_CAPTURE || \
    SPECTRUM_RECOVERY_REPLAY != SPECTRUM_OVL_RECOVERY_REPLAY || \
    SPECTRUM_RECOVERY_RETIRE != SPECTRUM_OVL_RECOVERY_RETIRE || \
    SPECTRUM_RECOVERY_RESUME != SPECTRUM_OVL_CONTROL_RECOVERY_RESUME
#error RECOVERY operations must match the overlay entry ABI
#endif

/* Classic: JOURNAL holds the file operations under the same numbers, and
   SAVELOAD keeps the move append, which asm/spectrum/journal.asm calls. */
#if !defined(NETCHESSZX_NEXT) && !defined(NETCHESSZX_NEXT_BANKING) && \
    !defined(NETCHESSZX_SPECTRANEXT)
#define SAVELOAD_FILE_OVERLAY SPECTRUM_OVL_JOURNAL
#else
#define SAVELOAD_FILE_OVERLAY SPECTRUM_OVL_SAVELOAD
#endif

#ifdef NETCHESSZX_JOURNAL_HOOK
extern uint8_t spectrum_journal_pend;
#if SPECTRUM_SAVELOAD_ERR_NEWER != SPECTRUM_OVL_SAVELOAD_ERR_NEWER
#error SAVELOAD result codes must match the overlay context ABI
#endif
uint8_t spectrum_saveload_result(void)
{
    return spectrum_overlay_context[SPECTRUM_OVL_CTX_SAVELOAD_RESULT];
}
#endif

#if defined(NETCHESSZX_SDCC_IY) && !defined(NETCHESSZX_HOST_TEST)
#define SAVELOAD_TARGET 1
#if !defined(SAVELOAD_RUN_ASM) && defined(NETCHESSZX_RECOVERY)
#define SAVELOAD_RUN_ASM 1
#endif
#endif

#if SAVELOAD_RUN_ASM
/* Overlay numbers the ASM reads (the dispatcher's carry a "u"). */
#if defined(NETCHESSZX_SPECTRANEXT)
#define SAVELOAD_RUN_XFS 1
#define SAVELOAD_RUN_FILE 10
#define SAVELOAD_RUN_RECOVERY 19
#define SAVELOAD_RUN_STORAGE 24
#else
#define SAVELOAD_RUN_XFS 0
#ifdef NETCHESSZX_NEXT
#define SAVELOAD_RUN_FILE 10
#define SAVELOAD_RUN_RECOVERY 17
#define SAVELOAD_RUN_STORAGE 22
#else
#define SAVELOAD_RUN_FILE 17
#define SAVELOAD_RUN_RECOVERY 18
#define SAVELOAD_RUN_STORAGE 23
#endif
#endif
#ifdef ATLAS_PGN_TEXT
#define SAVELOAD_RUN_OVERWRITE 1
#else
#define SAVELOAD_RUN_OVERWRITE 0
#endif
#if defined(NETCHESSZX_JOURNAL_HOOK) && !defined(NETCHESSZX_SPECTRANEXT)
#define SAVELOAD_RUN_JOURNAL_SETTLE 1
#else
#define SAVELOAD_RUN_JOURNAL_SETTLE 0
#endif
typedef char saveload_run_asm_contract[
    SAVELOAD_FILE_OVERLAY == SAVELOAD_RUN_FILE &&
    SPECTRUM_OVL_SAVELOAD == 10 &&
    SPECTRUM_OVL_SAVELOAD_JOURNAL_APPEND == 4 &&
    SPECTRUM_OVL_SAVELOAD_ERR_IO == 3 &&
    SPECTRUM_OVL_RECOVERY == SAVELOAD_RUN_RECOVERY &&
    SPECTRUM_OVL_PGN_TEXT == SAVELOAD_RUN_STORAGE &&
    SPECTRUM_OVL_CONTROL == 14 && SPECTRUM_SAVELOAD_LOAD == 0 &&
    SPECTRUM_SAVELOAD_SAVE == 1 && SPECTRUM_SAVELOAD_ERASE == 2 &&
    SPECTRUM_SAVELOAD_STAGE == 3 && SPECTRUM_RECOVERY_WRITE == 0 &&
    SPECTRUM_RECOVERY_CAPTURE == 1 && SPECTRUM_RECOVERY_RESUME == 2 &&
    SPECTRUM_RECOVERY_REPLAY == 2 && SPECTRUM_RECOVERY_RETIRE == 3 &&
    SPECTRUM_STORAGE_PREPARE == 0x18 && SPECTRUM_STORAGE_PUBLISH == 0x19 &&
    SPECTRUM_STORAGE_REPAIR == 0x1a && SPECTRUM_OVL_SAVELOAD_OK == 0 &&
    SPECTRUM_OVL_CTX_SAVELOAD_NAME_LO == 0 &&
    SPECTRUM_OVL_CTX_SAVELOAD_BUF_LO == 2 &&
    SPECTRUM_OVL_CTX_SAVELOAD_RESULT == 4 &&
    SPECTRUM_OVL_CTX_RECOVERY_FLAGS == 5 ? 1 : -1];

static void saveload_run_asm(void) __naked
{
#asm
    EXTERN _spectrum_overlay_context
    EXTERN _spectrum_overlay_exec_cached
IF SAVELOAD_RUN_JOURNAL_SETTLE
    EXTERN _spectrum_journal_pend
ENDIF
    PUBLIC _spectrum_saveload_write
    PUBLIC _spectrum_saveload_read
    PUBLIC _spectrum_saveload_overwrite
    PUBLIC _spectrum_saveload_repair
    PUBLIC _spectrum_saveload_erase
    PUBLIC _spectrum_recovery_read
    PUBLIC _spectrum_recovery_write
    PUBLIC _spectrum_recovery_capture
    PUBLIC _spectrum_recovery_retire

_spectrum_recovery_retire:
    ld hl,SAVELOAD_RUN_RECOVERY+0x0300
    jp _spectrum_overlay_exec_cached

_spectrum_recovery_read:
    ld de,14+0x0200                     ; CONTROL, RECOVERY_RESUME
    jr sl_buffer
_spectrum_recovery_write:
    ld de,SAVELOAD_RUN_RECOVERY
; HL = the buffer, DE = the pair; no name.
sl_buffer:
    ld b,h
    ld c,l
    ex de,hl
    ld de,0
    jr sl_run

; callee(flags, output)
_spectrum_recovery_capture:
    pop hl
    dec sp
    pop af
    pop de
    push hl
    ld (_spectrum_overlay_context+5),a
    ld hl,SAVELOAD_RUN_RECOVERY+0x0100
    jr sl_name

IF SAVELOAD_RUN_XFS
    PUBLIC _spectrum_recovery_replay
_spectrum_recovery_replay:
    ld a,l
    add a,a
    inc a
    ld e,a
    ld d,0
    ld hl,SAVELOAD_RUN_RECOVERY+0x0200
    jr sl_name
ENDIF

_spectrum_saveload_erase:
    ex de,hl
    ld hl,SAVELOAD_RUN_FILE+0x0200
    jr sl_name
_spectrum_saveload_repair:
IF SAVELOAD_RUN_OVERWRITE
    ld hl,SAVELOAD_RUN_STORAGE+0x0300
    ld de,0
ELSE
    ld l,1
    ret
ENDIF
; HL = the pair, DE = the name; no buffer.
sl_name:
    ld bc,0
    jr sl_run

; callee(name, buffer)
_spectrum_saveload_write:
    ld h,1
    ld l,SAVELOAD_RUN_FILE
    pop af
    pop de
    pop bc
    push af
    jr sl_run
_spectrum_saveload_read:
    pop af
    pop de
    pop bc
    push af
IF SAVELOAD_RUN_JOURNAL_SETTLE
    ld a,(_spectrum_journal_pend)
    bit 7,a
    jr z,sl_read_go
    and 0x41
    jr z,sl_read_go
    push de
    push bc
    ld hl,2
    ld (_spectrum_overlay_context),hl
    ld hl,10+0x0400                     ; SAVELOAD, JOURNAL_APPEND (settle only)
    call _spectrum_overlay_exec_cached
    pop bc
    pop de
    ld a,(_spectrum_journal_pend)
    or a
    jp p,sl_read_go
    ld a,3                              ; SPECTRUM_OVL_SAVELOAD_ERR_IO
    ld (_spectrum_overlay_context+4),a
    ld l,0
    ret
sl_read_go:
ENDIF
    ld hl,SAVELOAD_RUN_FILE
; HL = entry * 256 + overlay, DE = name, BC = buffer. Returns L = 1 and NZ when
; the overlay ran and left SAVELOAD_OK, else L = 0 and Z.
sl_run:
    ld (_spectrum_overlay_context),de
    ld (_spectrum_overlay_context+2),bc
    ld a,0xff
    ld (_spectrum_overlay_context+4),a
    call _spectrum_overlay_exec_cached
    ld a,l
    or a
    ret z
    ld a,(_spectrum_overlay_context+4)
    sub 1
    sbc a,a
    and 1
    ld l,a
    ret

; callee(name, buffer): prepare the swap, stage the game under the two
; characters of its slot and publish it under the stamped name STAGE returns.
_spectrum_saveload_overwrite:
IF SAVELOAD_RUN_OVERWRITE
    pop hl
    pop de
    pop bc
    push hl
    push de
    push bc
    ld hl,SAVELOAD_RUN_STORAGE+0x0100
    call sl_run
    pop bc
    pop de
    ret z
    ld hl,-10
    add hl,sp
    ld sp,hl                            ; char stamped[9]
    ld (_spectrum_overlay_context+5),hl
    push hl
    push de
    push bc
    ld hl,0
    push hl
    ex de,hl
    ld e,(hl)
    inc hl
    ld d,(hl)
    push de                             ; char slot[3]
    ex de,hl
    ld hl,0
    add hl,sp
    ex de,hl
    ld hl,SAVELOAD_RUN_FILE+0x0300
    call sl_run
    pop de
    pop de
    pop bc
    pop de
    jr nz,sl_staged
    call _spectrum_saveload_repair
sl_not_saved:
    pop bc
    ld l,0
    jr sl_unframe
sl_staged:
IF SAVELOAD_RUN_XFS
    push de
    ld hl,SAVELOAD_RUN_FILE+0x0100
    call sl_run
    pop de
    jr z,sl_not_saved
ENDIF
    pop bc
    ld hl,SAVELOAD_RUN_STORAGE+0x0200
    call sl_run
sl_unframe:
    pop af
    pop af
    pop af
    pop af
    pop af
    ret
ELSE
    pop hl
    pop de
    pop bc
    push hl
    ld l,0
    ret
ENDIF
#endasm
}
#else
#ifdef SAVELOAD_TARGET
static
#endif
uint8_t spectrum_saveload_run(uint8_t entry, const char *name,
                              const char *buf)
{
    volatile uint8_t *ctx = spectrum_overlay_context;
    uint16_t name_ptr = (uint16_t)name;
    uint16_t buf_ptr = (uint16_t)buf;
    uint8_t overlay = SAVELOAD_FILE_OVERLAY;

    if (entry == SPECTRUM_SAVELOAD_OVERWRITE) {
#ifndef ATLAS_PGN_TEXT
        return 0u;
#else
        char slot[3];
        char stamped[9];
        uint16_t stamp_ptr = (uint16_t)stamped;

        if (!spectrum_saveload_run(SPECTRUM_STORAGE_PREPARE, name, buf)) {
            return 0u;
        }
        slot[0] = name[0];
        slot[1] = name[1];
        slot[2] = '\0';
        SPECTRUM_OVL_CTX_SET16(5u, 6u, stamp_ptr);
        if (!spectrum_saveload_run(SPECTRUM_SAVELOAD_STAGE, slot, buf)) {
            (void)spectrum_saveload_repair();
            return 0u;
        }
#ifdef NETCHESSZX_SPECTRANEXT
        if (!spectrum_saveload_write(name, buf)) { return 0u; }
#endif
        return spectrum_saveload_run(SPECTRUM_STORAGE_PUBLISH, name, stamped);
#endif
    }

    if (entry >= SPECTRUM_STORAGE_PREPARE && entry <= SPECTRUM_STORAGE_REPAIR) {
#ifndef ATLAS_PGN_TEXT
        return (uint8_t)(entry == SPECTRUM_STORAGE_REPAIR);
#else
        overlay = SPECTRUM_OVL_PGN_TEXT;
        entry -= SPECTRUM_STORAGE_PREPARE - 1u;
#endif
    }

#ifdef NETCHESSZX_RECOVERY
    else if (entry & SPECTRUM_RECOVERY_DISPATCH) {
        overlay = (entry & SPECTRUM_RECOVERY_CONTROL)
            ? SPECTRUM_OVL_CONTROL : SPECTRUM_OVL_RECOVERY;
        entry &= 0x1fu;
    }
#endif

#if !defined(SAVELOAD_TARGET) && defined(NETCHESSZX_JOURNAL_HOOK) && \
    !defined(NETCHESSZX_SPECTRANEXT)
    if (overlay == SAVELOAD_FILE_OVERLAY && entry == SPECTRUM_SAVELOAD_LOAD &&
        (spectrum_journal_pend & 0x80u) != 0u &&
        (spectrum_journal_pend & 0x41u) != 0u) {
        SPECTRUM_OVL_CTX_SET16(SPECTRUM_OVL_CTX_SAVELOAD_NAME_LO,
                               SPECTRUM_OVL_CTX_SAVELOAD_NAME_HI, 2u);
        (void)spectrum_overlay_exec_cached(SPECTRUM_OVL_SAVELOAD,
                                           SPECTRUM_OVL_SAVELOAD_JOURNAL_APPEND);
        if ((spectrum_journal_pend & 0x80u) != 0u) {
            ctx[SPECTRUM_OVL_CTX_SAVELOAD_RESULT] = SPECTRUM_OVL_SAVELOAD_ERR_IO;
            return 0u;
        }
    }
#endif

    SPECTRUM_OVL_CTX_SET16(SPECTRUM_OVL_CTX_SAVELOAD_NAME_LO,
                           SPECTRUM_OVL_CTX_SAVELOAD_NAME_HI, name_ptr);
    SPECTRUM_OVL_CTX_SET16(SPECTRUM_OVL_CTX_SAVELOAD_BUF_LO,
                           SPECTRUM_OVL_CTX_SAVELOAD_BUF_HI, buf_ptr);
    ctx[SPECTRUM_OVL_CTX_SAVELOAD_RESULT] = 0xffu;
    if (!spectrum_overlay_exec_cached(overlay, entry)) {
        return 0u;
    }
    return (uint8_t)(ctx[SPECTRUM_OVL_CTX_SAVELOAD_RESULT] == SPECTRUM_OVL_SAVELOAD_OK);
}

#ifdef NETCHESSZX_RECOVERY
void spectrum_recovery_retire(void)
{
    (void)spectrum_overlay_exec_cached(SPECTRUM_OVL_RECOVERY,
                                       SPECTRUM_RECOVERY_RETIRE);
}

uint8_t spectrum_recovery_capture(uint8_t flags, char *output) NETCHESSZX_CALLEE
{
    spectrum_overlay_context[SPECTRUM_OVL_CTX_RECOVERY_FLAGS] = flags;
    return spectrum_saveload_run(SPECTRUM_RECOVERY_CAPTURE |
                                     SPECTRUM_RECOVERY_DISPATCH,
                                 output, (const char *)0);
}
#endif

#ifdef SAVELOAD_TARGET
uint8_t spectrum_saveload_write(const char *name, const char *b64) __z88dk_callee
{
    return spectrum_saveload_run(SPECTRUM_SAVELOAD_SAVE, name, b64);
}

uint8_t spectrum_saveload_overwrite(const char *name, const char *b64) __z88dk_callee
{
    return spectrum_saveload_run(SPECTRUM_SAVELOAD_OVERWRITE, name, b64);
}

uint8_t spectrum_saveload_repair(void)
{
    return spectrum_saveload_run(SPECTRUM_STORAGE_REPAIR, 0, 0);
}

uint8_t spectrum_saveload_read(const char *name, const char *b64) __z88dk_callee
{
#if defined(NETCHESSZX_JOURNAL_HOOK) && !defined(NETCHESSZX_SPECTRANEXT)
    if ((spectrum_journal_pend & 0x80u) != 0u &&
        (spectrum_journal_pend & 0x41u) != 0u) {
        SPECTRUM_OVL_CTX_SET16(SPECTRUM_OVL_CTX_SAVELOAD_NAME_LO,
                               SPECTRUM_OVL_CTX_SAVELOAD_NAME_HI, 2u);
        (void)spectrum_overlay_exec_cached(SPECTRUM_OVL_SAVELOAD,
                                           SPECTRUM_OVL_SAVELOAD_JOURNAL_APPEND);
        if ((spectrum_journal_pend & 0x80u) != 0u) {
            spectrum_overlay_context[SPECTRUM_OVL_CTX_SAVELOAD_RESULT] =
                SPECTRUM_OVL_SAVELOAD_ERR_IO;
            return 0u;
        }
    }
#endif
    return spectrum_saveload_run(SPECTRUM_SAVELOAD_LOAD, name, b64);
}

uint8_t spectrum_saveload_erase(const char *name) __z88dk_fastcall
{
    return spectrum_saveload_run(SPECTRUM_SAVELOAD_ERASE, name, 0);
}

#ifdef NETCHESSZX_RECOVERY
uint8_t spectrum_recovery_read(const char *b64) __z88dk_fastcall
{
    return spectrum_saveload_run(SPECTRUM_RECOVERY_RESUME |
                                     SPECTRUM_RECOVERY_CONTROL |
                                     SPECTRUM_RECOVERY_DISPATCH, 0, b64);
}

uint8_t spectrum_recovery_write(const char *b64) __z88dk_fastcall
{
    return spectrum_saveload_run(SPECTRUM_RECOVERY_WRITE |
                                     SPECTRUM_RECOVERY_DISPATCH, 0, b64);
}

uint8_t spectrum_recovery_replay(uint8_t black_to_move) __z88dk_fastcall
{
    return spectrum_saveload_run(SPECTRUM_RECOVERY_REPLAY |
                                     SPECTRUM_RECOVERY_DISPATCH,
                                 (const char *)(black_to_move ? 3u : 1u), 0);
}
#endif
#endif
#endif
