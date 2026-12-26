#include "spectrum/overlay/overlay_api.h"
#include "spectrum/study/study.h"
#include "spectrum/platform/text.h"
#include "common/savegame/journal.h"
#include <string.h>

#include "spectrum/study/source_impl.h"

typedef char study_header_fits[
    offsetof(spectrum_study_t, io) + NETCHESSZX_STJ2_HEADER_SIZE <=
    offsetof(spectrum_study_t, input) + sizeof(((spectrum_study_t *)0)->input)
    ? 1 : -1];

/* review_step_ovl below runs in ASM wherever the study kernels do; a test
   may predefine 0 for its C. */
#ifndef REVIEW_STEP_ASM
#define REVIEW_STEP_ASM STUDY_ASM_KERNELS
#endif

/* The ASM step validates the header inline, at rs_header. */
#if !REVIEW_STEP_ASM
static void header_check(void)
{
    spectrum_study_t *w = SPECTRUM_STUDY_CONTEXT(0);
    uint8_t *header = STUDY_HEADER_BYTES(w);
    uint8_t size = NETCHESSZX_STJ1_HEADER_SIZE;
    uint16_t crc = word(header + 14u);
    uint8_t version = header[4];

    w->error = 2u;
    /* "STJ1\1" or "STJ2\2": the digit matches the version byte. Five
       compares are shorter than memcmp(), which nothing else here links. */
    if (header[0] != 'S' || header[1] != 'T' || header[2] != 'J' ||
        (uint8_t)(version - 1u) > 1u || header[3] != (uint8_t)('0' + version)) {
        return;
    }
    if (version == 2u) {
        size = NETCHESSZX_STJ2_HEADER_SIZE;
    }
    if (w->io_len < size || (header[5] & 0xfeu) ||
        word(header + 6u) != size || word(header + 12u)) {
        return;
    }
    header[14] = header[15] = 0u;
    w->count = word(header + 8u);
    if (crc != netchesszx_crc16_ccitt(0xffffu, header, size) || w->count > 32767u) {
        return;
    }
    w->source_offset = size;
    w->expected_crc = word(header + 10u);
    w->error = header[5] ? 0u : 5u;
    memcpy(w->source.stj.b64, header + 16u, 60u);
    if (size == NETCHESSZX_STJ2_HEADER_SIZE) {
        memcpy(w->source.stj.info, header + NETCHESSZX_STJ_INFO_OFFSET,
               NETCHESSZX_STJ_INFO_SIZE);
    }
}
#endif

#if REVIEW_STEP_ASM
#ifdef SPECTRUM_STUDY_RAM_CACHE
#define RS_NOTE_LOW 456
#else
#define RS_NOTE_LOW 454
#endif
typedef char review_step_asm_contract[
    offsetof(spectrum_study_t, source.stj.b64) == 67 &&
    offsetof(spectrum_study_t, source.stj.meta.ply) == 127 &&
    sizeof(spectrum_board_snapshot_t) == 67 &&
    offsetof(spectrum_study_t, source_offset) == 176 &&
    offsetof(spectrum_study_t, count) == 184 &&
    offsetof(spectrum_study_t, seen) == 186 &&
    offsetof(spectrum_study_t, crc) == 188 &&
    offsetof(spectrum_study_t, expected_crc) == 190 &&
    offsetof(spectrum_study_t, depth) == 192 &&
    offsetof(spectrum_study_t, owner) == 199 &&
    offsetof(spectrum_study_t, phase) == 200 &&
    offsetof(spectrum_study_t, result) == 202 &&
    offsetof(spectrum_study_t, io_len) == 205 &&
    offsetof(spectrum_study_t, input_pos) == 206 &&
    offsetof(spectrum_study_t, input_len) == 207 &&
    offsetof(spectrum_study_t, eof) == 210 &&
    offsetof(spectrum_study_t, error) == 211 &&
    offsetof(spectrum_study_t, snapshot_current) == 212 &&
    offsetof(spectrum_study_t, path) == 224 &&
    offsetof(spectrum_study_t, io) == 267 &&
    offsetof(spectrum_study_t, input) == 347 &&
    offsetof(spectrum_study_t, record) == 411 &&
    offsetof(spectrum_study_t, note_low) == RS_NOTE_LOW &&
    offsetof(spectrum_study_t, source.stj.info) == 138 &&
    STUDY_RECORD_SIZE == 15 && NETCHESSZX_STJ2_HEADER_SIZE == 108 &&
    NETCHESSZX_STJ1_HEADER_SIZE == 76 && NETCHESSZX_STJ_INFO_OFFSET == 76 &&
    NETCHESSZX_STJ_INFO_SIZE == 32 &&
    STUDY_UI == 1 && STUDY_SOURCE == 2 && STUDY_IO == 3 && STUDY_RESET == 4 &&
    STUDY_LEGAL == 5 && STUDY_APPLY == 6 && STUDY_UNDO == 7 &&
    STUDY_DECODE == 8 && STUDY_SNAPSHOT == 9 && STUDY_RESTORE == 10 &&
    STUDY_STJ_NOTES == 16 && STUDY_READ_SOURCE == 0 &&
    STUDY_WRITE_CACHE == 1 && STUDY_CREATE_CACHE == 3 &&
    STUDY_READ_HEADER == 5 ? 1 : -1];

/* The C below, step for step: the same calls with the same arguments and
   results, which tests/tools/test_c2asm_review_step_ovl.py checks. strlen and
   both memcmp calls of the step are inline loops. A phase table gives each
   handler and the error a zero result reports (0: the phase reads no
   result). Callees may change every register but IX and IY; every path
   returns 1 in L through a source_impl.h helper or goto_prompt. */
uint8_t review_step_ovl(uint8_t *ctx) __z88dk_fastcall __naked
{
    (void)ctx;
#asm
    ld a,(_spectrum_study_ws + 199)
    dec a
    jp z,_goto_prompt
    ld a,(_spectrum_study_ws + 200)
    cp 15
    jp nc,rs_fail3
rs_dispatch:
    ld e,a
    ld d,0
    ld hl,rs_codes
    add hl,de
    ld a,(_spectrum_study_ws + 202)
    or a
    jr nz,rs_go
    or (hl)
    ld l,a
    jp nz,rs_fail
rs_go:
    ld hl,rs_table
    add hl,de
    add hl,de
    ld a,(hl)
    inc hl
    ld h,(hl)
    ld l,a
    jp (hl)
; Phase 4. A keeps the bytes left and Z the end of the records across
; progress, as the C keeps left and its compare.
rs_p4:
    ld hl,(_spectrum_study_ws + 206)
    ld a,h
    sub l
    jr nz,rs_left
    ld hl,_spectrum_study_ws + 210
    or (hl)
    jp z,rs_read
    xor a
rs_left:
    ld hl,(_spectrum_study_ws + 186)
    ld de,(_spectrum_study_ws + 184)
    or a
    sbc hl,de
    add hl,de
    push af
    jr z,rs_progress
    ld a,l
    and 7
    jr nz,rs_quiet
rs_progress:
    push hl
    call _progress
    pop af
rs_quiet:
    pop af
    jp nz,rs_record
    ld hl,(_spectrum_study_ws + RS_NOTE_LOW)
    or h
    or l
    ld a,11
    ld (_spectrum_study_ws + 200),a
    jr nz,rs_fail2
    ld hl,(_spectrum_study_ws + 188)
    ld de,(_spectrum_study_ws + 190)
    sbc hl,de
    jr nz,rs_fail2
    ld hl,_spectrum_study_ws + 211
    ld a,(hl)
    sub 5
    jr nz,rs_ply
    ld (hl),a
    ld hl,0x0d0a
    jr rs_request
rs_ply:
    ld hl,(_spectrum_study_ws + 127)
    ld de,(_spectrum_study_ws + 192)
    or a
    sbc hl,de
    jr nz,rs_fail2
    ld a,1
    ld (_spectrum_study_ws + 212),a
    ld hl,0x0c09
    jr rs_request
; The snapshot io holds must equal the decoded final position.
rs_p12:
    ld hl,_spectrum_study_ws + 267
    ld de,_spectrum_study_ws
    ld b,67
rs_same:
    ld a,(de)
    cp (hl)
    jr nz,rs_fail2
    inc hl
    inc de
    djnz rs_same
rs_p13:
    ld hl,0x1110
    jr rs_request
rs_p9:
    ld a,(_spectrum_study_ws + 205)
    cp 15
    jr nz,rs_fail1
    ld hl,0x0a07
    jr rs_request
rs_fail1:
    ld l,1
    jr rs_fail
rs_fail2:
    ld l,2
    jr rs_fail
rs_fail3:
    ld l,3
rs_fail:
    jp _failure
rs_p10:
    ld hl,(_spectrum_study_ws + 192)
    dec hl
    jr rs_depth
rs_p8:
    ld hl,(_spectrum_study_ws + 192)
    inc hl
rs_depth:
    ld (_spectrum_study_ws + 192),hl
rs_next:
    ld hl,(_spectrum_study_ws + 186)
    inc hl
    ld (_spectrum_study_ws + 186),hl
rs_source:
    ld hl,0x0402
rs_request:
    jp _request_packed
; The record pointer stays on the stack across the CRC, as in the C.
rs_record:
    cp 2
    jr c,rs_fail1
    ld hl,_spectrum_study_ws + 206
    ld e,(hl)
    inc (hl)
    inc (hl)
    ld d,0
    ld hl,_spectrum_study_ws + 347
    add hl,de
    push hl
    ld e,2
    push de
    push hl
    ld hl,(_spectrum_study_ws + 188)
    push hl
    call _netchesszx_crc16_ccitt
    pop af
    pop af
    pop af
    ld (_spectrum_study_ws + 188),hl
    pop hl
    ld e,(hl)
    inc hl
    ld d,(hl)
    ld hl,(_spectrum_study_ws + RS_NOTE_LOW)
    ld a,h
    or l
    jr nz,rs_note
; Below 0x5000: a move with promotion 0..4. Bit 15 asks for the notes.
    ld a,d
    cp 0x50
    jr nc,rs_high
    ld a,(_spectrum_study_ws + 211)
    cp 5
    jr z,rs_next
    push de
    call _move_text
    pop af
    ld hl,0x0605
    jr rs_request
rs_high:
    ld hl,0x1010
    rla
    jr c,rs_request
    jr rs_fail3
; Note text: a low byte in 0x20..0x7e, a high one in 0xa0..0xfe.
rs_note:
    ld a,e
    sub 0x20
    cp 0x5f
    jr nc,rs_fail3
    ld a,d
    sub 0xa0
    cp 0x5f
    jr nc,rs_fail3
    dec hl
    ld (_spectrum_study_ws + RS_NOTE_LOW),hl
    jr rs_next
rs_p6:
    ld hl,0x0706
    jr rs_request
rs_p3:
    ld hl,0
    ld (_spectrum_study_ws + 192),hl
    ld (_spectrum_study_ws + 186),hl
    ld (_spectrum_study_ws + 206),hl
    dec hl
    ld (_spectrum_study_ws + 188),hl
    ld hl,0x0404
    jr rs_request
; eof = io_len < 64: the carry of the compare, rotated into A.
rs_p14:
    ld a,(_spectrum_study_ws + 205)
    ld h,a
    ld l,0
    ld (_spectrum_study_ws + 206),hl
    cp 64
    ld a,l
    rla
    ld (_spectrum_study_ws + 210),a
    jp rs_source
rs_p7:
    ld hl,_spectrum_study_ws + 411
    ld de,_spectrum_study_ws + 267
    ld bc,15
    ldir
    ld de,(_spectrum_study_ws + 192)
    ld a,8
    ld hl,0x0f01
    jr rs_io_word
rs_p2:
    ld a,(_spectrum_study_ws + 211)
    or a
    jr nz,rs_p3
    ld a,3
    ld hl,0x0003
; io(L op, H len, BC:DE offset, A phase): the helper pops its frame.
rs_io_zero:
    ld de,0
rs_io_word:
    ld bc,0
rs_io:
    push af
    inc sp
    push bc
    push de
    push hl
    call _io
    ret
; The next block: source_offset + 2 * seen in 32 bits.
rs_read:
    ld hl,(_spectrum_study_ws + 186)
    add hl,hl
    ld de,(_spectrum_study_ws + 176)
    add hl,de
    ex de,hl
    ld hl,(_spectrum_study_ws + 178)
    jr nc,rs_read_low
    inc hl
rs_read_low:
    ld b,h
    ld c,l
    ld a,14
    ld hl,0x4000
    jr rs_io
; Phase 0: strlen by CPIR; BC + 4 carries when the name is under 4 bytes.
rs_p0:
    ld hl,_spectrum_study_ws + 224
    xor a
    ld b,a
    ld c,a
    cpir
    ld hl,4
    add hl,bc
    jp c,rs_fail2
    ex de,hl
    ld hl,_spectrum_study_ws + 223
    sbc hl,de
    ld de,rs_stj
    push de
    push hl
    call _spectrum_streq
    ld a,l
    or a
    jp z,rs_fail2
    ld hl,0
    ld (_spectrum_study_ws + 210),hl
    call _panel_rows
    ld a,1
    ld hl,0x6c05
    jr rs_io_zero
rs_p1:
    ld a,(_spectrum_study_ws + 205)
    cp 60
    jr nz,rs_header
    ld hl,_spectrum_study_ws + 267
    ld de,_spectrum_study_ws + 67
    ld bc,60
    ldir
    ld hl,0x0501
    ld (_spectrum_study_ws + 210),hl
    dec bc
    ld (_spectrum_study_ws + 190),bc
    jp rs_decode
rs_bad:
    jp rs_fail2
; header_check() of the C: the header is io (267). error stays 2, and
; the step fails 2, until every check passes. The CRC sees error 2, CRC
; bytes 14..15 cleared and count set, as in the C.
rs_header:
    cp 76
    jp c,rs_fail1
    ld c,a
    ld a,2
    ld (_spectrum_study_ws + 211),a
    ld hl,_spectrum_study_ws + 267
    ld a,(hl)
    cp 'S'
    jr nz,rs_bad
    inc hl
    ld a,(hl)
    cp 'T'
    jr nz,rs_bad
    inc hl
    ld a,(hl)
    cp 'J'
    jr nz,rs_bad
    inc hl
    ld a,(_spectrum_study_ws + 271)
    ld b,a
    dec a
    cp 2
    jr nc,rs_bad
    ld a,b
    add a,'0'
    cp (hl)
    jr nz,rs_bad
; size: 76 for STJ1, 108 for STJ2; io_len must hold it.
    djnz rs_stj2
    ld b,76
    jr rs_size
rs_stj2:
    ld b,108
rs_size:
    ld a,c
    cp b
    jr c,rs_bad
    ld hl,_spectrum_study_ws + 272
    ld a,(hl)
    and 0xfe
    jr nz,rs_bad
    inc hl
    ld a,(hl)
    cp b
    jr nz,rs_bad
    inc hl
    ld a,(hl)
    or a
    jr nz,rs_bad
    ld hl,(_spectrum_study_ws + 279)
    ld a,h
    or l
    jr nz,rs_bad
    ld hl,(_spectrum_study_ws + 281)
    push hl
    ld h,a
    ld l,a
    ld (_spectrum_study_ws + 281),hl
    ld hl,(_spectrum_study_ws + 275)
    ld (_spectrum_study_ws + 184),hl
    ld c,b
    ld b,a
    push bc
    ld hl,_spectrum_study_ws + 267
    push hl
    ld hl,0xffff
    push hl
    call _netchesszx_crc16_ccitt
    pop af
    pop af
    pop af
    pop de
    or a
    sbc hl,de
    jr nz,rs_bad
    ld a,(_spectrum_study_ws + 185)
    rla
    jp c,rs_fail2
; Passed: size (header[6]) as the 32-bit source offset, the expected CRC,
; error 0 with history or 5 without, the position and the STJ2 INFO.
    ld a,(_spectrum_study_ws + 273)
    ld l,a
    ld h,0
    ld (_spectrum_study_ws + 176),hl
    ld l,h
    ld (_spectrum_study_ws + 178),hl
    ld hl,(_spectrum_study_ws + 277)
    ld (_spectrum_study_ws + 190),hl
    ld a,(_spectrum_study_ws + 272)
    dec a
    and 5
    ld (_spectrum_study_ws + 211),a
    ld hl,_spectrum_study_ws + 283
    ld de,_spectrum_study_ws + 67
    ld bc,60
    ldir
    ld a,(_spectrum_study_ws + 273)
    cp 108
    jr nz,rs_decode
    ld de,_spectrum_study_ws + 138
    ld c,32
    ldir
rs_decode:
    ld hl,0x0208
    jp _request_packed
rs_stj:
    DEFM ".STJ"
    DEFB 0
rs_codes:
    DEFB 0, 1, 2, 1, 0, 3, 3, 3, 1, 1, 3, 3, 2, 2, 1
rs_table:
    DEFW rs_p0, rs_p1, rs_p2, rs_p3, rs_p4, rs_fail3, rs_p6, rs_p7
    DEFW rs_p8, rs_p9, rs_p10, rs_fail3, rs_p12, rs_p13, rs_p14
#endasm
}
#else
/* One step never invokes another overlay. Board/rules/decoder/I/O effects
   return to the resident dispatcher, then resume at phase. */
uint8_t review_step_ovl(uint8_t *ctx) __z88dk_fastcall
{
    spectrum_study_t *w = SPECTRUM_STUDY_CONTEXT(ctx);
    uint16_t record;
    uint8_t *p;
    uint8_t left;

    /* Validation hands the arena to STUDY_UI for good; its only request
       here is GOTO's prompt. */
    if (w->owner == STUDY_UI) {
        return goto_prompt();
    }
    switch (w->phase) {
    case 0:
        record = (uint16_t)strlen(w->path);
        /* REVIEW_PGN owns .PGN; the resident streq instead of strcmp. */
        if (record < 4u || !spectrum_streq(w->path + (uint16_t)(record - 4u), ".STJ")) {
            return failure(2u);
        }
        w->error = 0u;
        w->eof = 0u;
        panel_rows();
        return io(STUDY_READ_HEADER, NETCHESSZX_STJ2_HEADER_SIZE, 0u, 1u);
    case 1:
        if (w->result && w->io_len == 60u) {
            /* Legacy snapshot: the file is the base64 position alone, a
               history-less body of no records that is never read. */
            memcpy(w->source.stj.b64, w->io, 60u);
            w->error = 5u;
            w->eof = 1u;
            w->expected_crc = 0xffffu;
        } else if (!w->result || w->io_len < NETCHESSZX_STJ1_HEADER_SIZE) {
            return failure(1u);
        } else {
            header_check();
        }
        if (w->error == 2u) {
            return failure(2u);
        }
        return request(STUDY_DECODE, 2u);
    case 2:
        if (!w->result) {
            return failure(2u);
        }
        if (!w->error) {
            return io(STUDY_CREATE_CACHE, 0u, 0u, 3u);
        }
        /* No history (error 5): the body is still checked, uncached, then
           the saved position is shown with nothing to step. */
        /* Fall through - phase 3 starts that read. */
    case 3:
        if (!w->result) {
            return failure(1u);
        }
        w->depth = 0u;
        w->seen = 0u;
        w->crc = 0xffffu;
        w->input_pos = 0u;
        w->input_len = 0u;
        return request(STUDY_RESET, 4u);
    case 4:
        /* Records come from 64-byte blocks; a short block marks EOF. */
        left = (uint8_t)(w->input_len - w->input_pos);
        if (!left && !w->eof) {
            /* Buffer empty: seen counts every consumed record, undo included. */
            return io(STUDY_READ_SOURCE, 64u,
                      w->source_offset + (uint16_t)(w->seen << 1), 14u);
        }
        /* After the reload return: one paint per seen value, never phase 14. */
        if (w->seen == w->count) {
            progress(w->seen);
            /* Phase 11 keeps its number: bytes after EOF, CRC and ply. */
            w->phase = 11u;
            if (left || w->note_low || w->crc != w->expected_crc) {
                return failure(2u);
            }
            if (w->error == 5u) {
                w->error = 0u;
                return request(STUDY_RESTORE, 13u);
            }
            if (w->depth != w->source.stj.meta.ply) {
                return failure(2u);
            }
            w->snapshot_current = 1u;
            return request(STUDY_SNAPSHOT, 12u);
        }
        if (!((uint8_t)w->seen & 7u)) {
            progress(w->seen);
        }
        /* Full blocks are even, so a 0/1-byte tail here implies EOF. */
        if (left < 2u) {
            return failure(1u);
        }
        p = &w->input[w->input_pos];
        w->input_pos += 2u;
        w->crc = netchesszx_crc16_ccitt(w->crc, p, 2u);
        record = word(p);
        /* Old phase 5 (record checks) continues here; nothing requests 5. */
        if (w->note_low) {
            if (!NETCHESSZX_JOURNAL_IS_NOTE_TEXT(record)) {
                return failure(3u);
            }
            --w->note_low;
            goto next_record;
        }
        if (record & 0x8000u) {
            return request(STUDY_STJ_NOTES, 16u);
        }
        if (NETCHESSZX_JOURNAL_PROMO(record) > 4u) {
            return failure(3u);
        }
        if (w->error == 5u) {
            goto next_record;
        }
        move_text(record);
        return request(STUDY_LEGAL, 6u);
    case 6:
        /* depth <= seen < count <= 32767 before applying this move. */
        if (!w->result) {
            return failure(3u);
        }
        return request(STUDY_APPLY, 7u);
    case 7:
        if (!w->result) {
            return failure(3u);
        }
        memcpy(w->io, &w->record, STUDY_RECORD_SIZE);
        return io(STUDY_WRITE_CACHE, STUDY_RECORD_SIZE,
                  (uint32_t)w->depth, 8u);
    case 8:
        if (!w->result) {
            return failure(1u);
        }
        ++w->depth;
        goto next_record;
    case 9:
        if (!w->result || w->io_len != STUDY_RECORD_SIZE) {
            return failure(1u);
        }
        /* REVIEW_IO already copied the record to w->record. */
        return request(STUDY_UNDO, 10u);
    case 10:
        if (!w->result) {
            return failure(3u);
        }
        --w->depth;
next_record:
        ++w->seen;
        return request(STUDY_SOURCE, 4u);
    case 12:
        if (!w->result || memcmp(w->io, &w->source.stj.final,
                                 sizeof(spectrum_board_snapshot_t))) {
            return failure(2u);
        }
        break;
    case 13:
        if (!w->result) {
            return failure(2u);
        }
        break;
    case 14:
        if (!w->result) {
            return failure(1u);
        }
        w->input_len = w->io_len;
        w->input_pos = 0u;
        w->eof = (uint8_t)(w->io_len < 64u);
        return request(STUDY_SOURCE, 4u);
    default:
        return failure(3u);
    }
    return request(STUDY_STJ_NOTES, 17u);
}
#endif
