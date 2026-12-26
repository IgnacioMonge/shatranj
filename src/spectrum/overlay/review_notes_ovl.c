#include "spectrum/overlay/overlay_api.h"
#include "spectrum/study/study.h"
#include "spectrum/config/session.h"
#include "spectrum/platform/text.h"
#include "common/savegame/journal.h"
#include <string.h>

extern uint8_t esx_handle;
extern uint16_t esx_buf;
extern uint16_t esx_count;
extern uint16_t esx_result;
void esx_fopen(const char *path) __z88dk_fastcall;
void esx_fcreate(const char *path) __z88dk_fastcall;
#ifdef NETCHESSZX_SPECTRANEXT
void esx_mkdir(const char *path) __z88dk_fastcall;
typedef char review_notes_dir_is_cfg[sizeof(STUDY_DIR) == 6u ? 1 : -1];
#endif
void study_open_update(const char *path) __z88dk_fastcall;
uint8_t esx_fclose(void);
void esx_fwrite(void);
uint8_t study_seek32(const uint32_t *offset) __z88dk_fastcall;
uint8_t study_read(void);

/* review_notes_ovl and note_file run in ASM on Classic and Next; it reuses
   review_end_step's ASM tail. SpectraNext and host builds keep the C. A test
   may predefine 0 for the C reference. */
#ifndef REVIEW_NOTES_ASM
#if STUDY_ASM_KERNELS && defined(NETCHESSZX_SDCC_IY) && \
    !defined(NETCHESSZX_HOST_TEST) && !defined(NETCHESSZX_SPECTRANEXT)
#define REVIEW_NOTES_ASM 1
#else
#define REVIEW_NOTES_ASM 0
#endif
#endif
#if REVIEW_NOTES_ASM && !STUDY_ASM_KERNELS
#error "REVIEW_NOTES_ASM needs STUDY_ASM_KERNELS"
#endif

#if !REVIEW_NOTES_ASM
static uint16_t word(const uint8_t *p) __z88dk_fastcall
{
    return (uint16_t)p[0] | ((uint16_t)p[1] << 8);
}
#endif

static const char review_notes_notes_path[] = STUDY_DIR "SHATNOT.TMP";
static const char review_notes_cache_path[] = STUDY_DIR "SHATREV.TMP";

/* BOARD has spare cold space; REVIEW's reader and I/O slots are full.
   Import borrows note_low for text words still to consume. The sorted
   disk stack changes only at notes and UNDO; INFO.NOTES is only a hint. */
typedef char note_path_fits[sizeof(review_notes_cache_path) <=
    sizeof(((spectrum_study_t *)0)->io) - STUDY_RECORD_SIZE ? 1 : -1];

#if !REVIEW_NOTES_ASM
static uint8_t note_file(const char *path, uint16_t index, uint8_t write)
    NETCHESSZX_CALLEE
{
    spectrum_study_t *w = SPECTRUM_STUDY_CONTEXT(0);
    uint8_t ok = 0u;

#ifdef NETCHESSZX_SPECTRANEXT
    /* ROM arguments cannot point into the cartridge overlay window. */
    char *copy = (char *)w->io + sizeof(w->io) - sizeof(review_notes_cache_path);
    spectrum_append_text(copy, path);
    path = copy;
#endif
    if (write) {
        if (w->notes) {
            study_open_update(path);
        } else {
            w->cache_owned |= STUDY_NOTES_OWNED;
#ifdef NETCHESSZX_SPECTRANEXT
            ((char *)path)[4] = '\0';
            esx_mkdir(path);
            ((char *)path)[4] = '/';
#endif
            esx_fcreate(path);
        }
    } else {
        esx_fopen(path);
    }
    if (!esx_handle) {
        return 0u;
    }
    w->io_offset = (uint32_t)index * STUDY_RECORD_SIZE;
    if (study_seek32(&w->io_offset)) {
        esx_buf = (uint16_t)w->io;
        esx_count = STUDY_RECORD_SIZE;
        if (write) {
            esx_fwrite();
            ok = 1u;
        } else {
            ok = study_read();
        }
        ok = (uint8_t)(ok && esx_result == STUDY_RECORD_SIZE);
    }
    return esx_fclose() ? 0u : ok;
}
#endif

#if STUDY_ASM_KERNELS
typedef char review_end_asm_contract[
    STUDY_IO == 3 && STUDY_STJ_NOTES == 16 &&
    STUDY_WRITE_CACHE == 1 && STUDY_READ_CACHE == 2 &&
    STUDY_RECORD_SIZE == 15 && STUDY_SAN_SIZE == 8 &&
    SPECTRUM_BOARD_CHECK_MATE == 2 && SPECTRUM_BOARD_STALEMATE == 3 &&
    NETCHESSZX_SAVE_FLAG_GAME_OVER == 2 &&
    NETCHESSZX_STJ_RESULT_WHITE == 1 && NETCHESSZX_STJ_RESULT_BLACK == 2 &&
    NETCHESSZX_STJ_RESULT_DRAW == 3 && NETCHESSZX_STJ_REASON_CHECKMATE == 1 &&
    NETCHESSZX_STJ_REASON_RESIGNATION == 2 &&
    NETCHESSZX_STJ_REASON_STALEMATE == 3 &&
    offsetof(spectrum_study_t, phase) == offsetof(spectrum_study_t, owner) + 1u &&
    offsetof(spectrum_study_t, io_len) == offsetof(spectrum_study_t, io_op) + 1u &&
    NETCHESSZX_STJ_INFO_REASON == NETCHESSZX_STJ_INFO_RESULT + 1u ? 1 : -1];

__at(NETCHESSZX_LOWRAM_MOVE_LOG_ADDR + offsetof(spectrum_study_t, source.pgn.parser.result))
uint8_t rn_pgn_result;
__at(NETCHESSZX_LOWRAM_MOVE_LOG_ADDR + offsetof(spectrum_study_t, source.stj.info) + NETCHESSZX_STJ_INFO_RESULT)
uint8_t rn_stj_result;
__at(NETCHESSZX_LOWRAM_MOVE_LOG_ADDR + offsetof(spectrum_study_t, source.stj.meta.flags))
uint8_t rn_stj_flags;
__at(NETCHESSZX_LOWRAM_MOVE_LOG_ADDR + offsetof(spectrum_study_t, io_offset))
uint32_t rn_io_offset;
__at(NETCHESSZX_LOWRAM_MOVE_LOG_ADDR + offsetof(spectrum_study_t, depth))
uint16_t rn_depth;
__at(NETCHESSZX_LOWRAM_MOVE_LOG_ADDR + offsetof(spectrum_study_t, request))
uint8_t rn_request;
__at(NETCHESSZX_LOWRAM_MOVE_LOG_ADDR + offsetof(spectrum_study_t, owner))
uint8_t rn_owner;
__at(NETCHESSZX_LOWRAM_MOVE_LOG_ADDR + offsetof(spectrum_study_t, phase))
uint8_t rn_phase;
__at(NETCHESSZX_LOWRAM_MOVE_LOG_ADDR + offsetof(spectrum_study_t, result))
uint8_t rn_result;
__at(NETCHESSZX_LOWRAM_MOVE_LOG_ADDR + offsetof(spectrum_study_t, io_op))
uint8_t rn_io_op;
__at(NETCHESSZX_LOWRAM_MOVE_LOG_ADDR + offsetof(spectrum_study_t, io_len))
uint8_t rn_io_len;
__at(NETCHESSZX_LOWRAM_MOVE_LOG_ADDR + offsetof(spectrum_study_t, kind))
uint8_t rn_kind;
__at(NETCHESSZX_LOWRAM_MOVE_LOG_ADDR + offsetof(spectrum_study_t, cache_owned))
uint8_t rn_cache_owned;
__at(NETCHESSZX_LOWRAM_MOVE_LOG_ADDR + offsetof(spectrum_study_t, check))
uint8_t rn_check;
__at(NETCHESSZX_LOWRAM_MOVE_LOG_ADDR + offsetof(spectrum_study_t, io) + offsetof(spectrum_study_record_t, san))
char rn_io_san[STUDY_SAN_SIZE];

/* Handle phases 17..19 for end-of-game SAN suffix patching: 0 = finish,
   1 = STUDY_IO requested, 2 = I/O error. */
static uint8_t review_end_step(void) __naked
{
#asm
    ld a,(_rn_phase)
    cp 17
    jr nz,rn_not17
    ld a,(_rn_cache_owned)
    or a
    jr z,rn_done0
    ld hl,(_rn_depth)
    ld a,h
    or l
    jr z,rn_done0
    call rn_suffix
    or a
    jr z,rn_done0
    ld hl,18 * 256 + 16     ; owner = STUDY_STJ_NOTES (16), phase = 18
    ld (_rn_owner),hl
    ld l,2                  ; STUDY_READ_CACHE
rn_io:
    ld h,15                 ; STUDY_RECORD_SIZE
    ld (_rn_io_op),hl       ; writes io_op (L) and io_len (H)
    ld hl,(_rn_depth)
    dec hl
    ld (_rn_io_offset),hl
    ld hl,0
    ld (_rn_io_offset + 2),hl
    ld a,3                  ; STUDY_IO
    ld (_rn_request),a
    ld l,1
    ret
rn_not17:
    cp 18
    jr z,rn_p18
    ld a,(_rn_result)
    or a
    jr nz,rn_done0
rn_err:
    ld l,2
    ret
rn_done0:
    ld l,0
    ret
rn_p18:
    ld a,(_rn_result)
    or a
    jr z,rn_err
    ld a,(_rn_io_len)
    cp 15
    jr nz,rn_err
    ld hl,_rn_io_san
    ld b,7                  ; STUDY_SAN_SIZE - 1
rn_scan:
    ld a,(hl)
    or a
    jr z,rn_scan_end
    inc hl
    djnz rn_scan
rn_scan_end:
    ld a,b
    cp 7
    jr z,rn_done0           ; empty SAN
    dec hl
    ld a,(hl)
    cp '#'
    jr z,rn_done0           ; preserve checkmate '#'
    ld a,b
    or a
    jr z,rn_write_san       ; len == 7: overwrite 7th char
    inc hl                  ; len < 7: append after last char
rn_write_san:
    push hl
    call rn_suffix
    pop hl
    ld (hl),a
    inc hl
    ld (hl),0
    ld a,19
    ld (_rn_phase),a
    ld l,1                  ; STUDY_WRITE_CACHE
    jr rn_io
rn_suffix:
    ld hl,(_rn_stj_result)  ; L = res, H = reason
    ld a,(_rn_kind)
    ld e,a
    or a
    jr z,rn_have_meta
    ld a,(_rn_pgn_result)
    ld l,a
    ld h,0
rn_have_meta:
    ld a,h
    dec a
    jr z,rn_none            ; NETCHESSZX_STJ_REASON_CHECKMATE
    ld a,(_rn_check)
    ld b,a
    ld a,e
    or a
    jr z,rn_chk_mate_done
    ld a,b
    cp 2                    ; SPECTRUM_BOARD_CHECK_MATE
    jr z,rn_none
rn_chk_mate_done:
    ld a,h
    cp 3                    ; >= NETCHESSZX_STJ_REASON_STALEMATE
    jr nc,rn_draw
    ld a,l
    cp 3                    ; NETCHESSZX_STJ_RESULT_DRAW
    jr z,rn_draw
    ld a,b
    cp 3                    ; SPECTRUM_BOARD_STALEMATE
    jr nz,rn_chk_resign
    ld a,e
    or a
    jr nz,rn_draw
    ld a,(_rn_stj_flags)
    and 2                   ; NETCHESSZX_SAVE_FLAG_GAME_OVER
    jr nz,rn_draw
rn_chk_resign:
    ld a,h
    cp 2                    ; NETCHESSZX_STJ_REASON_RESIGNATION
    jr z,rn_resign
    ld a,l
    dec a
    cp 2                    ; (uint8_t)(res - 1) < 2
    jr c,rn_resign
rn_none:
    xor a
    ret
rn_draw:
    ld a,0x3d
    ret
rn_resign:
    ld a,0x24
    ret
#endasm
}
#else
static char review_end_suffix(void)
{
    spectrum_study_t *w = SPECTRUM_STUDY_CONTEXT(0);
    uint8_t res = w->source.stj.info[NETCHESSZX_STJ_INFO_RESULT];
    uint8_t reason = w->source.stj.info[NETCHESSZX_STJ_INFO_REASON];

    if (w->kind) {
        res = w->source.pgn.parser.result;
        reason = 0u;
    }
    if (reason == NETCHESSZX_STJ_REASON_CHECKMATE ||
        (w->kind && w->check == SPECTRUM_BOARD_CHECK_MATE)) {
        return '\0';
    }
    if (reason >= NETCHESSZX_STJ_REASON_STALEMATE ||
        res == NETCHESSZX_STJ_RESULT_DRAW ||
        (w->check == SPECTRUM_BOARD_STALEMATE &&
         (w->kind || (w->source.stj.meta.flags & NETCHESSZX_SAVE_FLAG_GAME_OVER)))) {
        return '=';
    }
    if (reason == NETCHESSZX_STJ_REASON_RESIGNATION ||
        (uint8_t)(res - 1u) < 2u) {
        return '$';
    }
    return '\0';
}

static uint8_t review_end_step(void)
{
    spectrum_study_t *w = SPECTRUM_STUDY_CONTEXT(0);
    char suffix = review_end_suffix();

    if (w->phase == 17u) {
        if (w->cache_owned && w->depth && suffix) {
            w->owner = STUDY_STJ_NOTES;
            w->phase = 18u;
            goto rw_last;
        }
    } else if (w->phase == 18u) {
        if (!w->result || w->io_len != STUDY_RECORD_SIZE) {
            return 2u;
        }
        {
            char *san = ((spectrum_study_record_t *)w->io)->san;
            char *p = san;
            while (*p) {
                ++p;
            }
            if (p != san && p[-1] != '#') {
                if (p == san + (STUDY_SAN_SIZE - 1u)) {
                    --p;
                }
                *p++ = suffix;
                *p = '\0';
                w->phase = 19u;
rw_last:
                w->io_op = (uint8_t)(w->phase == 18u ? STUDY_READ_CACHE
                                                     : STUDY_WRITE_CACHE);
                w->io_len = STUDY_RECORD_SIZE;
                w->io_offset = (uint32_t)(w->depth - 1u);
                w->request = STUDY_IO;
                return 1u;
            }
        }
    } else if (!w->result) {
        return 2u;
    }
    return 0u;
}
#endif

#if REVIEW_NOTES_ASM
typedef char review_notes_asm_contract[
    STUDY_UI == 1 && STUDY_SOURCE == 2 && STUDY_IO == 3 && STUDY_RESET == 4 &&
    STUDY_READ_CACHE == 2 && STUDY_RECORD_SIZE == 15u &&
    STUDY_NOTES_OWNED == 2u && STUDY_CHAT_NOTES == 2u &&
    STUDY_NOTE_PLY == 2u && STUDY_NOTE_OFFSET == 4u &&
    NETCHESSZX_REVIEW_NOTES == 0x10u && NETCHESSZX_STJ2_HEADER_SIZE == 108u &&
    NETCHESSZX_JOURNAL_UNDO_ONE == 0x8000u && NETCHESSZX_JOURNAL_NOTE_MAX == 32u &&
    NETCHESSZX_JOURNAL_IS_NOTE_START(0x8100u) &&
    NETCHESSZX_JOURNAL_IS_NOTE_START(0x81ffu) &&
    !NETCHESSZX_JOURNAL_IS_NOTE_START(0x80ffu) &&
    !NETCHESSZX_JOURNAL_IS_NOTE_START(0x8200u) &&
    !NETCHESSZX_JOURNAL_IS_NOTE_START(0x0100u) &&
    !NETCHESSZX_JOURNAL_IS_NOTE_START(0xc100u) &&
    NETCHESSZX_JOURNAL_NOTE_LEN(0x81a5u) == 0xa5u &&
    NETCHESSZX_JOURNAL_NOTE_WORDS(0u) == 0u &&
    NETCHESSZX_JOURNAL_NOTE_WORDS(1u) == 1u &&
    NETCHESSZX_JOURNAL_NOTE_WORDS(32u) == 16u &&
    offsetof(spectrum_study_t, owner) == offsetof(spectrum_study_t, request) + 1u &&
    sizeof(((spectrum_study_t *)0)->source_offset) == 4u &&
    sizeof(((spectrum_study_t *)0)->count) == 2u &&
    sizeof(((spectrum_study_t *)0)->seen) == 2u &&
    sizeof(((spectrum_study_t *)0)->total) == 2u &&
    sizeof(((spectrum_study_t *)0)->cursor) == 2u &&
    sizeof(((spectrum_study_t *)0)->notes) == 2u &&
    sizeof(((spectrum_study_t *)0)->note_low) == 2u &&
    sizeof(((spectrum_study_t *)0)->note_high) == 2u ? 1 : -1];

static __at(NETCHESSZX_LOWRAM_MOVE_LOG_ADDR + offsetof(spectrum_study_t, source_offset))
uint32_t rnv_source_offset;
static __at(NETCHESSZX_LOWRAM_MOVE_LOG_ADDR + offsetof(spectrum_study_t, count))
uint16_t rnv_count;
static __at(NETCHESSZX_LOWRAM_MOVE_LOG_ADDR + offsetof(spectrum_study_t, seen))
uint16_t rnv_seen;
static __at(NETCHESSZX_LOWRAM_MOVE_LOG_ADDR + offsetof(spectrum_study_t, total))
uint16_t rnv_total;
static __at(NETCHESSZX_LOWRAM_MOVE_LOG_ADDR + offsetof(spectrum_study_t, cursor))
uint16_t rnv_cursor;
static __at(NETCHESSZX_LOWRAM_MOVE_LOG_ADDR + offsetof(spectrum_study_t, ui_phase))
uint8_t rnv_ui_phase;
static __at(NETCHESSZX_LOWRAM_MOVE_LOG_ADDR + offsetof(spectrum_study_t, input_pos))
uint8_t rnv_input_pos;
static __at(NETCHESSZX_LOWRAM_MOVE_LOG_ADDR + offsetof(spectrum_study_t, error))
uint8_t rnv_error;
static __at(NETCHESSZX_LOWRAM_MOVE_LOG_ADDR + offsetof(spectrum_study_t, io))
uint8_t rnv_io[STUDY_RECORD_SIZE];
static __at(NETCHESSZX_LOWRAM_MOVE_LOG_ADDR + offsetof(spectrum_study_t, input))
uint8_t rnv_input[2];
static __at(NETCHESSZX_LOWRAM_MOVE_LOG_ADDR + offsetof(spectrum_study_t, chat))
uint8_t rnv_chat;
static __at(NETCHESSZX_LOWRAM_MOVE_LOG_ADDR + offsetof(spectrum_study_t, notes))
uint16_t rnv_notes;
static __at(NETCHESSZX_LOWRAM_MOVE_LOG_ADDR + offsetof(spectrum_study_t, note_low))
uint16_t rnv_note_low;
static __at(NETCHESSZX_LOWRAM_MOVE_LOG_ADDR + offsetof(spectrum_study_t, note_high))
uint16_t rnv_note_high;

/* As the C below. rno_file is note_file: HL = path, DE = record index,
   CF = write; A = 0 with Z on failure. */
uint8_t review_notes_ovl(uint8_t *ctx) __z88dk_fastcall __naked
{
    (void)ctx;
#asm
    ld a,(_rn_phase)
    cp 17
    jp nc,rno_end
    ld a,2                  ; STUDY_SOURCE
    ld (_rn_request),a
    ld a,(_rnv_input_pos)
    sub 2                   ; the byte index wraps, as in the C
    ld l,a
    ld h,0
    ld de,_rnv_input
    add hl,de
    ld e,(hl)
    inc hl
    ld d,(hl)               ; DE = rec
    ld a,(_rnv_error)
    cp 5
    jr z,rno_reserved
    ld a,d
    xor 0x80
    or e
    jr z,rno_undo           ; NETCHESSZX_JOURNAL_UNDO_ONE: E = len = 0
    ld a,(_rnv_source_offset)
    cp 108                  ; NETCHESSZX_STJ2_HEADER_SIZE
    jr nz,rno_reserved
    ld a,d
    cp 0x81                 ; NETCHESSZX_JOURNAL_IS_NOTE_START
    jr nz,rno_malformed
    ld a,e
    cp 33                   ; NETCHESSZX_JOURNAL_NOTE_MAX + 1
    jr nc,rno_malformed
    inc a
    srl a
    ld l,a
    ld h,0
    ld (_rnv_note_low),hl   ; NETCHESSZX_JOURNAL_NOTE_WORDS(len)
rno_undo:
    bit 0,d                 ; Z: UNDO_ONE (D = 0x80), NZ: note start (0x81)
    jr nz,rno_notes
    ld hl,(_rn_depth)
    ld a,h
    or l
    jr z,rno_malformed
rno_notes:
    ld hl,(_rnv_notes)
    ld a,h
    or l                    ; CF = 0: read
    jr z,rno_notes_done
    push de
    dec hl
    ex de,hl
    ld hl,_review_notes_notes_path
    call rno_file
    pop de
    jr z,rno_io_error
    ld hl,(_rnv_io + 2)     ; STUDY_NOTE_PLY; CF = 0 after rno_file
    ld bc,(_rn_depth)
    sbc hl,bc
    jr nz,rno_notes_done
    ld hl,(_rnv_notes)
    dec hl
    ld (_rnv_notes),hl
rno_notes_done:
    bit 0,d
    jr nz,rno_note
    ld a,9
    ld (_rn_phase),a
    ld l,2                  ; STUDY_READ_CACHE
    jp rn_io                ; io_len, io_offset = depth - 1, STUDY_IO, L = 1
rno_reserved:
    ld a,d                  ; a high-bit word other than UNDO_ONE is malformed
    xor 0x80
    jr nz,rno_next
    or e
    jr nz,rno_malformed
rno_next:
    ld hl,(_rnv_seen)
    inc hl
    ld (_rnv_seen),hl
    ld a,4
    ld (_rn_phase),a
    ld l,1
    ret
rno_io_error:
    ld a,1
    jr rno_failed
rno_malformed:
    ld a,3
rno_failed:
    ld (_rnv_error),a
    ld a,8
    ld (_rnv_ui_phase),a
    ld a,1                  ; STUDY_UI
    ld (_rn_request),a
    ld l,a
    ret
rno_note:
    ld a,e
    or a
    jr z,rno_next
    ld a,(_netchesszx_review_flags)
    and 0x10                ; NETCHESSZX_REVIEW_NOTES
    jr z,rno_next
    ld hl,(_rn_depth)
    ld a,h
    or l                    ; CF = 0: read
    jr z,rno_blank
    dec hl
    ex de,hl
    ld hl,_review_notes_cache_path
    call rno_file
    jr z,rno_io_error
    jr rno_ply
rno_blank:
    ld hl,_rnv_io
    ld b,15                 ; STUDY_RECORD_SIZE
rno_blank_loop:
    ld (hl),a
    inc hl
    djnz rno_blank_loop
rno_ply:
    ld hl,(_rn_depth)
    ld (_rnv_io + 2),hl     ; STUDY_NOTE_PLY
    ld hl,(_rnv_seen)
    add hl,hl
    ld a,(_rnv_source_offset + 2)
    adc a,0
    ld de,(_rnv_source_offset)
    add hl,de
    adc a,0
    ld (_rnv_io + 4),hl     ; STUDY_NOTE_OFFSET: 3 bytes of source_offset + 2 * seen
    ld (_rnv_io + 6),a
    ld de,(_rnv_notes)
    ld hl,_review_notes_notes_path
    scf                     ; write
    call rno_file
    jr z,rno_io_error
    ld hl,(_rnv_notes)
    inc hl
    ld (_rnv_notes),hl
    jp rno_next
rno_end:
    call _review_end_step
    ld a,l
    dec a
    ret z                   ; 1: I/O requested
    inc a
    jr nz,rno_io_error      ; 2: I/O error
    ld hl,(_rnv_count)
    add hl,hl
    ld de,(_rnv_source_offset)
    add hl,de
    ld (_rnv_source_offset),hl
    ld hl,(_rnv_source_offset + 2)
    jr nc,rno_end_carry
    inc hl
rno_end_carry:
    ld (_rnv_source_offset + 2),hl
    ld hl,(_rnv_notes)
    ld a,h
    or l
    jr z,rno_end_chat
    ld hl,_rnv_chat
    set 1,(hl)              ; STUDY_CHAT_NOTES
rno_end_chat:
    ld hl,(_rn_depth)
    ld (_rnv_total),hl
    ld hl,0
    ld (_rnv_cursor),hl
    ld (_rnv_note_low),hl
    ld (_rnv_note_high),hl
    ld a,(_rn_cache_owned)
    or a
    ld hl,0x0101            ; request = owner = STUDY_UI
    ld a,2
    jr z,rno_end_ui
    ld l,4                  ; request = STUDY_RESET
    dec a
rno_end_ui:
    ld (_rn_request),hl
    ld (_rnv_ui_phase),a
    ld l,1
    ret
rno_file:
    push de
    push af                 ; F keeps the write flag
    jr nc,rno_fopen
    ld a,d
    or e
    jr nz,rno_update
    ld a,(_rn_cache_owned)
    or 2                    ; STUDY_NOTES_OWNED
    ld (_rn_cache_owned),a
    call _esx_fcreate
    jr rno_opened
rno_update:
    call _study_open_update
    jr rno_opened
rno_fopen:
    call _esx_fopen
rno_opened:
    pop bc                  ; C bit 0 = write
    pop hl                  ; HL = index
    ld a,(_esx_handle)
    or a
    ret z                   ; not opened: nothing to close
    push bc
    ld b,h
    ld c,l
    xor a
    add hl,hl
    adc a,a
    add hl,hl
    adc a,a
    add hl,hl
    adc a,a
    add hl,hl
    adc a,a
    sbc hl,bc               ; AHL = 16 * index - index, exact for 16 bits
    sbc a,0
    ld (_rn_io_offset),hl
    ld l,a
    ld h,0
    ld (_rn_io_offset + 2),hl
    ld hl,_rn_io_offset
    call _study_seek32
    pop bc
    ld a,l
    or a
    jr z,rno_close
    ld hl,_rnv_io
    ld (_esx_buf),hl
    ld hl,15                ; STUDY_RECORD_SIZE
    ld (_esx_count),hl
    bit 0,c
    jr z,rno_read
    call _esx_fwrite
    jr rno_check
rno_read:
    call _study_read
    ld a,l
    or a
    jr z,rno_close
rno_check:
    ld hl,(_esx_result)
    ld a,l
    xor 15                  ; STUDY_RECORD_SIZE
    or h
    sub 1
    sbc a,a                 ; 0xff when the whole record moved
rno_close:
    push af
    call _esx_fclose
    pop bc                  ; B = ok
    ld a,l
    sub 1
    sbc a,a                 ; 0xff when closed
    and b
    ret
#endasm
}
#else
uint8_t review_notes_ovl(uint8_t *ctx) __z88dk_fastcall
{
    spectrum_study_t *w = SPECTRUM_STUDY_CONTEXT(ctx);
    uint16_t rec;
    uint32_t offset;
    uint8_t len;

    if (w->phase >= 17u) {
        uint8_t step = review_end_step();

        if (step == 1u) {
            return 1u;
        }
        if (step != 0u) {
            goto io_error;
        }
        /* CHAT checks short source reads against the validated physical EOF. */
        w->source_offset += (uint16_t)(w->count << 1);
        w->note_low = w->note_high = 0u;
        if (w->notes) {
            w->chat |= STUDY_CHAT_NOTES;
        }
        w->total = w->depth;
        w->cursor = 0u;
        w->ui_phase = w->cache_owned ? 1u : 2u;
        w->owner = STUDY_UI;
        w->request = w->cache_owned ? STUDY_RESET : STUDY_UI;
        return 1u;
    }
    w->request = STUDY_SOURCE;
    /* Subtract within the bounded byte index: zsdcc loses the pointer high
       byte when subtracting from the already-added input pointer. */
    rec = word(&w->input[(uint8_t)(w->input_pos - 2u)]);
    if (w->error == 5u) {
        if ((uint8_t)(rec >> 8) == 0x80u && rec != NETCHESSZX_JOURNAL_UNDO_ONE) {
            goto malformed;
        }
        goto next;
    }
    if (rec != NETCHESSZX_JOURNAL_UNDO_ONE) {
        /* Preserve the legacy reader's handling of reserved high-bit words. */
        if ((uint8_t)w->source_offset != NETCHESSZX_STJ2_HEADER_SIZE) {
            if ((uint8_t)(rec >> 8) == 0x80u) {
                goto malformed;
            }
            goto next;
        }
        if (!NETCHESSZX_JOURNAL_IS_NOTE_START(rec) ||
            (len = NETCHESSZX_JOURNAL_NOTE_LEN(rec)) > NETCHESSZX_JOURNAL_NOTE_MAX) {
            goto malformed;
        }
        w->note_low = NETCHESSZX_JOURNAL_NOTE_WORDS(len);
    } else {
        len = 0u;
    }
    if (rec == NETCHESSZX_JOURNAL_UNDO_ONE && !w->depth) {
        goto malformed;
    }
    if (w->notes) {
        if (!note_file(review_notes_notes_path, (uint16_t)(w->notes - 1u), 0u)) {
            goto io_error;
        }
        if (word(w->io + STUDY_NOTE_PLY) == w->depth) {
            --w->notes;
        }
    }
    if (rec == NETCHESSZX_JOURNAL_UNDO_ONE) {
        w->io_op = STUDY_READ_CACHE;
        w->io_len = STUDY_RECORD_SIZE;
        w->io_offset = (uint16_t)(w->depth - 1u);
        w->phase = 9u;
        w->request = STUDY_IO;
        return 1u;
    }
    if (len && (netchesszx_review_flags & NETCHESSZX_REVIEW_NOTES)) {
        if (w->depth) {
            if (!note_file(review_notes_cache_path, (uint16_t)(w->depth - 1u), 0u)) {
                goto io_error;
            }
        } else {
            memset(w->io, 0, STUDY_RECORD_SIZE);
        }
        w->io[STUDY_NOTE_PLY] = (uint8_t)w->depth;
        w->io[STUDY_NOTE_PLY + 1u] = (uint8_t)(w->depth >> 8);
        offset = w->source_offset + ((uint32_t)w->seen << 1);
        memcpy(w->io + STUDY_NOTE_OFFSET, &offset, 3u);
        if (!note_file(review_notes_notes_path, w->notes, 1u)) {
            goto io_error;
        }
        ++w->notes;
    }
next:
    ++w->seen;
    w->phase = 4u;
    return 1u;
io_error:
    w->error = 1u;
    goto failed;
malformed:
    w->error = 3u;
failed:
    w->ui_phase = 8u;
    w->request = STUDY_UI;
    return 1u;
}
#endif
