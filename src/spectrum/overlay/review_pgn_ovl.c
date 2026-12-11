#define STUDY_SOURCE_PGN 1
#include "spectrum/overlay/overlay_api.h"
#include "spectrum/study/study.h"
#include "spectrum/platform/text.h"
#include "common/savegame/journal.h"
#include "common/chess/pgn_internal.h"
#include <string.h>
#include "spectrum/study/source_impl.h"

/* INFO stages five tags in io (free until the first record) while the
   tags own the parser's text, laid out as spectrum_study_info_t: each name
   with the offset and size of its slot. Slots after the names end with a
   NUL left from the cleared arena, and all stay below the cache path
   SpectraNext's REVIEW_IO copies to io's end. */
#define INFO_EVENT 20u
#define INFO_DATE 43u
#define INFO_ROUND 54u
static const char info_tags[] = "White\0Black\0Event\0Date\0\0Round";
static const uint8_t info_slots[][2] = {
    {0u, STUDY_INFO_NAME}, {STUDY_INFO_NAME, STUDY_INFO_NAME},
    {INFO_EVENT, 22u}, {INFO_DATE, 10u}, {INFO_ROUND, 8u}
};
typedef char info_slots_fit[
    offsetof(spectrum_study_info_t, event) == INFO_EVENT &&
    offsetof(spectrum_study_info_t, date) == INFO_DATE &&
    offsetof(spectrum_study_info_t, round) == INFO_ROUND &&
    sizeof(spectrum_study_info_t) == INFO_ROUND + 8u + 1u &&
    sizeof(spectrum_study_info_t) <= 80u - STUDY_XFS_CACHE_PATH_SIZE ? 1 : -1];

static void info_tag(void)
{
    spectrum_study_t *w = SPECTRUM_STUDY_CONTEXT(0);
    const char *value = w->source.pgn.parser.text;
    const char *name = info_tags;
    const uint8_t *slot = info_slots[0];
    char *p;
    uint8_t n;

    if (spectrum_streq(w->source.pgn.parser.tag, "Duration")) {
        n = (uint8_t)strlen(value);
        w->duration[0] = '\0';
        if (n == 7u || n == 8u) {
            p = w->duration;
            if (n == 7u) {
                *p++ = '0';
            }
            memcpy(p, value, n + 1u);
            for (n = 0u; n != 8u; ++n) {
                if (n == 2u || n == 5u ? w->duration[n] != ':' :
                    (uint8_t)(w->duration[n] - '0') > 9u) {
                    break;
                }
            }
            if (n != 8u || w->duration[3] > '5' || w->duration[6] > '5') {
                w->duration[0] = '\0';
            }
        }
        return;
    }
    /* "?" and "-" mark an unknown value: keep the colour word or nothing. */
    if (*value == '?' || (*value == '-' && !value[1])) {
        return;
    }
    while (!spectrum_streq(name, w->source.pgn.parser.tag)) {
        name += 6;
        slot += 2;
        if (slot == (const uint8_t *)(info_slots + 5)) {
            return;
        }
    }
    p = (char *)w->io + slot[0];
    n = slot[1];
    do {
        *p++ = *value;
        if (*value) {
            ++value;
        }
    } while (--n);
}

/* Once the move text starts (or ends without moves), io holds records and
   the parser's tag text is done: PGN_TAG paints INFO from ui.info. */
static void info_keep(void)
{
    spectrum_study_t *w = SPECTRUM_STUDY_CONTEXT(0);

    if ((w->chat & STUDY_CHAT_INFO) && !w->depth) {
        memcpy(&w->source.ui.info, w->io, sizeof(spectrum_study_info_t));
    }
}

/* review_pgn_step_ovl below runs in ASM wherever the study kernels do; a
   test may predefine 0 for its C. */
#ifndef REVIEW_PGN_STEP_ASM
#define REVIEW_PGN_STEP_ASM STUDY_ASM_KERNELS
#endif

#if REVIEW_PGN_STEP_ASM
#ifdef SPECTRUM_STUDY_RAM_CACHE
#define RP_BATCH 446
#else
#define RP_BATCH 444
#endif
typedef char review_pgn_step_asm_contract[
    offsetof(spectrum_study_t, source.pgn.parser.offset) == 0 &&
    offsetof(spectrum_study_t, source.pgn.parser.state) == 150 &&
    offsetof(spectrum_study_t, source.pgn.parser.tag_active) == 161 &&
    offsetof(spectrum_study_t, source.pgn.san.promotion) == 167 &&
    offsetof(spectrum_study_t, source.pgn.san.suffix) == 170 &&
    offsetof(spectrum_study_t, source.pgn.action.to) == 173 &&
    offsetof(spectrum_study_t, source.pgn.status) == 175 &&
    offsetof(spectrum_study_t, source_offset) == 176 &&
    offsetof(spectrum_study_t, depth) == 192 &&
    offsetof(spectrum_study_t, phase) == 200 &&
    offsetof(spectrum_study_t, result) == 202 &&
    offsetof(spectrum_study_t, io_len) == 205 &&
    offsetof(spectrum_study_t, input_pos) == 206 &&
    offsetof(spectrum_study_t, input_len) == 207 &&
    offsetof(spectrum_study_t, pgn_op) == 209 &&
    offsetof(spectrum_study_t, eof) == 210 &&
    offsetof(spectrum_study_t, error) == 211 &&
    offsetof(spectrum_study_t, snapshot_current) == 212 &&
    offsetof(spectrum_study_t, check) == 214 &&
    offsetof(spectrum_study_t, path) == 224 &&
    offsetof(spectrum_study_t, io) == 267 &&
    offsetof(spectrum_study_t, record) == 411 &&
    offsetof(spectrum_study_t, chat) == 439 &&
    offsetof(spectrum_study_t, notes) == 440 &&
    offsetof(spectrum_study_t, note_ply) == 442 &&
    offsetof(spectrum_study_t, batch_count) == RP_BATCH &&
    sizeof(((spectrum_study_t *)0)->path) == 43 &&
    STUDY_RECORD_SIZE == 15 && STUDY_NOTE_PLY == 2 && STUDY_NOTE_OFFSET == 4 &&
    STUDY_NOTE_LINE == 0x8000u && PGN_LINE == 3 &&
    STUDY_CHAT_INFO == 1 && STUDY_CHAT_NOTES == 2 &&
    NETCHESSZX_REVIEW_NOTES == 0x10 &&
    NETCHESSZX_PGN_MOVE == 1 && NETCHESSZX_PGN_DONE == 3 &&
    NETCHESSZX_PGN_NOTE == 4 && SPECTRUM_BOARD_CHECK == 1 &&
    SPECTRUM_BOARD_CHECK_MATE == 2 && SPECTRUM_BOARD_STALEMATE == 3 &&
    SPECTRUM_PGN_TAG == 0 && SPECTRUM_PGN_INIT == 1 &&
    SPECTRUM_PGN_FINISH == 2 && SPECTRUM_PGN_FEED == 3 &&
    SPECTRUM_PGN_PARSE_SAN == 4 &&
    STUDY_SOURCE == 2 && STUDY_RESET == 4 && STUDY_APPLY == 6 &&
    STUDY_SNAPSHOT == 9 && STUDY_STJ_NOTES == 16 &&
    STUDY_READ_SOURCE == 0 && STUDY_WRITE_CACHE == 1 &&
    STUDY_CREATE_CACHE == 3 && STUDY_WRITE_NOTE == 8 ? 1 : -1];

/* The C below, step for step: the same calls with the same arguments and
   results, which tests/tools/test_c2asm_review_pgn_step_ovl.py checks.
   strlen and the extension compare are inline. E keeps result through the
   phase chain. Callees may change every register but IX and IY; every path
   returns 1 in L through a source_impl.h helper. */
uint8_t review_pgn_step_ovl(uint8_t *ctx) __z88dk_fastcall __naked
{
    (void)ctx;
#asm
    ld a,(_spectrum_study_ws + 202)
    ld e,a
    ld a,(_spectrum_study_ws + 200)
rp_dispatch:
    or a
    jp z,rp_p0
    sub 3
    jr z,rp_p3
    sub 4
    jp z,rp_p7
    dec a
    jr z,rp_p8
    sub 11
    jr z,rp_p19
    dec a
    jp z,rp_p20
    dec a
    jp z,rp_p21
    sub 2
    jp z,rp_p23
    sub 2
    jp z,rp_p25
    dec a
    jp z,rp_p26
    dec a
    jr z,rp_p27
    dec a
    jp z,rp_p28
    dec a
    jp z,rp_p29
    dec a
    jr z,rp_p30
    jr rp_fail4
rp_p27:
    ld a,e
    or a
    jr z,rp_fail3
    ld hl,0x1110
    jr rp_request
rp_p19:
    ld hl,0x1401
    jr rp_pgn
rp_p3:
    ld a,e
    or a
    jr z,rp_fail1
    ld hl,0
    ld (_spectrum_study_ws + 176),hl
    ld (_spectrum_study_ws + 178),hl
    ld (_spectrum_study_ws + 192),hl
    ld (_spectrum_study_ws + 206),hl
    ld hl,0x1304
    jr rp_request
rp_p8:
    ld a,e
    or a
    jr z,rp_fail1
    xor a
    ld (_spectrum_study_ws + RP_BATCH),a
; The board state STUDY_APPLY measured becomes the result phase 25 checks.
rp_check:
    ld a,(_spectrum_study_ws + 214)
    ld (_spectrum_study_ws + 202),a
    ld hl,0x1902
    jr rp_request
rp_p30:
    ld a,e
    or a
    jr z,rp_fail1
    ld hl,(_spectrum_study_ws + 440)
    inc hl
    ld (_spectrum_study_ws + 440),hl
    ld hl,(_spectrum_study_ws + 192)
    inc hl
    ld (_spectrum_study_ws + 442),hl
rp_source:
    ld hl,0x1402
rp_request:
    jp _request_packed
rp_fail4:
    ld l,4
    jr rp_fail
rp_fail1:
    ld l,1
    jr rp_fail
rp_fail3:
    ld l,3
rp_fail:
    jp _failure
; pgn(L op, H phase): the caller pops.
rp_pgn:
    push hl
    call _pgn
    pop af
    ret
; io(L op, H len, BC:DE offset, A phase): the helper pops its frame.
rp_io_zero:
    ld de,0
rp_io_word:
    ld bc,0
rp_io:
    push af
    inc sp
    push bc
    push de
    push hl
    call _io
    ret
rp_p21:
    ld a,(_spectrum_study_ws + 175)
    or a
    jp m,rp_fail4
    ld hl,_spectrum_study_ws + 439
    bit 0,(hl)
    jr z,rp_untagged
    ld a,(_spectrum_study_ws + 209)
    ld hl,_spectrum_study_ws + 161
    or (hl)
    call z,_info_tag
rp_untagged:
    ld a,(_spectrum_study_ws + 175)
    dec a
    jr nz,rp_event
    call _info_keep
    ld hl,0x1604
    jr rp_pgn
; A note: status 4, NOTES on, the ply not yet noted and a 24-bit offset.
rp_event:
    cp 3
    jr nz,rp_source
    ld a,(_spectrum_study_ws + 439)
    and 2
    jr z,rp_source
    ld hl,(_spectrum_study_ws + 192)
    ld de,(_spectrum_study_ws + 442)
    sbc hl,de
    jr c,rp_source
    ld a,(_spectrum_study_ws + 3)
    or a
    jr nz,rp_source
    add hl,de
    ld a,(_spectrum_study_ws + 150)
    cp 3
    jr nz,rp_entry
    set 7,h
rp_entry:
    ld (_spectrum_study_ws + 413),hl
; The offset - 1 in 24 bits: the carry of offset + 0xffff is the low word
; no-borrow.
    ld hl,(_spectrum_study_ws)
    ld a,(_spectrum_study_ws + 2)
    ld de,0xffff
    add hl,de
    adc a,e
    ld (_spectrum_study_ws + 415),hl
    ld (_spectrum_study_ws + 417),a
    ld a,30
    ld hl,0x0008
    jr rp_io_zero
rp_p25:
    ld a,e
    cp 4
    jp nc,rp_fail4
; A suffix must match the result: 1 check, 2 mate, none for 0 or stalemate.
    ld a,(_spectrum_study_ws + 170)
    or a
    jr z,rp_suffix
    cp e
    jp nz,rp_fail4
    cp 3
    jp z,rp_fail4
rp_suffix:
    ld hl,(_spectrum_study_ws + 192)
    ld a,l
    and 7
    jp nz,rp_source
    push hl
    call _progress
    pop af
    jp rp_source
rp_p20:
    ld hl,(_spectrum_study_ws + 206)
    ld a,h
    cp l
    jr nz,rp_feed
    ld a,(_spectrum_study_ws + 210)
    or a
    ld hl,0x1a02
    jp nz,rp_pgn
    ld de,(_spectrum_study_ws + 176)
    ld bc,(_spectrum_study_ws + 178)
    ld a,28
    ld hl,0x4000
    jp rp_io
rp_feed:
    ld a,(_spectrum_study_ws + 161)
    or a
    ld hl,0x1500
    jp nz,rp_pgn
    ld l,3
    jp rp_pgn
rp_p26:
    ld a,(_spectrum_study_ws + 175)
    cp 3
    jp nz,rp_fail4
    call _info_keep
    ld hl,(_spectrum_study_ws + 440)
    ld a,h
    or l
    jr nz,rp_noted
    ld hl,_spectrum_study_ws + 439
    res 1,(hl)
rp_noted:
    ld a,(_spectrum_study_ws + RP_BATCH)
    or a
    ld c,29
    jr nz,rp_flush
rp_p29:
    ld a,(_spectrum_study_ws + 202)
    or a
    jp z,rp_fail1
    xor a
    ld (_spectrum_study_ws + RP_BATCH),a
    ld (_spectrum_study_ws + 212),a
    ld hl,0x1b09
    jp rp_request
; Batch the record in io; four of them, or the 955th ply, go to the cache.
rp_p7:
    ld a,e
    or a
    jp z,rp_fail4
    ld a,(_spectrum_study_ws + RP_BATCH)
    ld l,a
    ld h,0
    ld d,h
    ld e,l
    add hl,hl
    add hl,hl
    add hl,hl
    add hl,hl
    sbc hl,de
    ld de,_spectrum_study_ws + 267
    add hl,de
    ex de,hl
    ld hl,_spectrum_study_ws + 411
    ld bc,15
    ldir
    ld hl,_spectrum_study_ws + RP_BATCH
    inc (hl)
    ld a,(hl)
    ld hl,(_spectrum_study_ws + 192)
    inc hl
    ld (_spectrum_study_ws + 192),hl
    ld c,8
    cp 4
    jr z,rp_flush
    ld de,955
    or a
    sbc hl,de
    jp nz,rp_check
; io(WRITE_CACHE, batch_count * 15, depth - batch_count, C phase).
rp_flush:
    ld a,(_spectrum_study_ws + RP_BATCH)
    ld e,a
    ld d,0
    ld hl,(_spectrum_study_ws + 192)
    or a
    sbc hl,de
    ex de,hl
    ld b,a
    add a,a
    add a,a
    add a,a
    add a,a
    sub b
    ld h,a
    ld l,1
    ld a,c
    jp rp_io_word
; offset + 0x40 sets bit 31 or carries out exactly when offset > 0x7fffffbf.
rp_p28:
    ld a,e
    or a
    jp z,rp_fail1
    ld hl,(_spectrum_study_ws + 176)
    ld bc,0x40
    add hl,bc
    ld hl,(_spectrum_study_ws + 178)
    ld c,b
    adc hl,bc
    jp c,rp_fail1
    jp m,rp_fail1
    ld a,(_spectrum_study_ws + 205)
    ld h,a
    ld l,b
    ld (_spectrum_study_ws + 206),hl
    ld c,a
    ld hl,(_spectrum_study_ws + 176)
    add hl,bc
    ld (_spectrum_study_ws + 176),hl
    jr nc,rp_eof
    ld hl,(_spectrum_study_ws + 178)
    inc hl
    ld (_spectrum_study_ws + 178),hl
rp_eof:
    cp 1
    sbc a,a
    and 1
    ld (_spectrum_study_ws + 210),a
    jp rp_source
rp_p23:
    ld a,e
    or a
    jp z,rp_fail4
    ld hl,(_spectrum_study_ws + 192)
    ld de,32767
    sbc hl,de
    jp z,rp_fail4
; record = (to >> 2 | promotion bits) << 8 | (to & 3) << 6 | result & 63.
    ld a,(_spectrum_study_ws + 173)
    rrca
    rrca
    ld c,a
    and 0x3f
    ld d,a
    ld a,(_spectrum_study_ws + 167)
    or a
    jr z,rp_pack
    ld e,0x10
    cp 0x71
    jr z,rp_promo
    ld e,0x20
    cp 0x72
    jr z,rp_promo
    ld e,0x30
    cp 0x62
    jr z,rp_promo
    ld e,0x40
rp_promo:
    ld a,d
    or e
    ld d,a
rp_pack:
    ld a,c
    and 0xc0
    ld e,a
    ld a,(_spectrum_study_ws + 202)
    and 63
    or e
    ld e,a
    push de
    call _move_text
    pop af
    ld hl,0x0706
    jp rp_request
; Phase 0: n = (uint8_t)(strlen - 4), from the CPIR count; then ".pgn" in
; any case.
rp_p0:
    ld hl,_spectrum_study_ws + 224
    xor a
    ld b,a
    ld c,a
    cpir
    ld a,c
    cpl
    sub 4
    cp 39
    jp nc,rp_fail4
    ld e,a
    ld d,0
    ld hl,_spectrum_study_ws + 224
    add hl,de
    ld a,(hl)
    cp 0x2e
    jp nz,rp_fail4
    ld de,rp_pgn_ext
    ld b,3
rp_ext:
    inc hl
    ld a,(hl)
    or 0x20
    ex de,hl
    cp (hl)
    ex de,hl
    jp nz,rp_fail4
    inc de
    djnz rp_ext
    ld hl,0
    ld (_spectrum_study_ws + 210),hl
    call _panel_rows
    ld a,(_netchesszx_review_flags)
    and 0x10
    jr z,rp_create
    ld hl,_spectrum_study_ws + 439
    set 1,(hl)
rp_create:
    ld a,3
    ld hl,0x0003
    jp rp_io_zero
rp_pgn_ext:
    DEFM "pgn"
#endasm
}
#else
uint8_t review_pgn_step_ovl(uint8_t *ctx) __z88dk_fastcall
{
    spectrum_study_t *w = SPECTRUM_STUDY_CONTEXT(ctx);
    uint16_t record;

    switch (w->phase) {
    case 0: {
        uint8_t n = (uint8_t)(strlen(w->path) - 4u);
        const char *ext;
        if (n >= sizeof(w->path) - 4u) {
            return failure(4u);
        }
        ext = w->path + n;
        if (ext[0] != '.' || (ext[1] | 0x20u) != 'p' ||
            (ext[2] | 0x20u) != 'g' || (ext[3] | 0x20u) != 'n') {
            return failure(4u);
        }
        w->error = 0u;
        w->eof = 0u;
        panel_rows();
        if (netchesszx_review_flags & NETCHESSZX_REVIEW_NOTES) {
            w->chat |= STUDY_CHAT_NOTES;
        }
        return io(STUDY_CREATE_CACHE, 0u, 0u, 3u);
    }
    case 3:
        if (!w->result) {
            return failure(1u);
        }
        w->source_offset = 0u;
        w->depth = 0u;
        w->input_pos = 0u;
        w->input_len = 0u;
        return request(STUDY_RESET, 19u);
    case 7:
        if (!w->result) {
            return failure(4u);
        }
        memcpy(w->io + w->batch_count * STUDY_RECORD_SIZE,
               &w->record, STUDY_RECORD_SIZE);
        ++w->batch_count;
        ++w->depth;
        /* Keep the complete 955-record RAM prefix at its byte boundary. */
        if (w->batch_count == 4u || w->depth == 955u) {
            return io(STUDY_WRITE_CACHE, w->batch_count * STUDY_RECORD_SIZE,
                      (uint32_t)(w->depth - w->batch_count), 8u);
        }
        w->result = w->check;
        return request(STUDY_SOURCE, 25u);
    case 8:
        if (!w->result) {
            return failure(1u);
        }
        w->batch_count = 0u;
        /* STUDY_APPLY already measured the board for the SAN suffix. */
        w->result = w->check;
        return request(STUDY_SOURCE, 25u);
    case 19:
        return pgn(SPECTRUM_PGN_INIT, 20u);
    case 20:
        if (w->input_pos == w->input_len) {
            if (w->eof) {
                return pgn(SPECTRUM_PGN_FINISH, 26u);
            }
            return io(STUDY_READ_SOURCE, 64u, w->source_offset, 28u);
        }
        return pgn(w->source.pgn.parser.tag_active ?
                   SPECTRUM_PGN_TAG : SPECTRUM_PGN_FEED, 21u);
    case 21:
        if (w->source.pgn.status < 0) {
            return failure(4u);
        }
        if ((w->chat & STUDY_CHAT_INFO) && w->pgn_op == SPECTRUM_PGN_TAG &&
            !w->source.pgn.parser.tag_active) {
            info_tag();
        }
        if (w->source.pgn.status == NETCHESSZX_PGN_MOVE) {
            info_keep();
            return pgn(SPECTRUM_PGN_PARSE_SAN, 22u);
        }
        /* A note belongs to the ply it follows; a ply keeps its first. The
           last record's undo slot, already batched, becomes the entry. */
        if (w->source.pgn.status == NETCHESSZX_PGN_NOTE &&
            (w->chat & STUDY_CHAT_NOTES) && w->note_ply <= w->depth &&
            !((const uint8_t *)&w->source.pgn.parser.offset)[3]) {
            uint32_t at = w->source.pgn.parser.offset - 1u;
            uint16_t ply = w->depth;
            uint8_t *entry = (uint8_t *)&w->record;

            if (w->source.pgn.parser.state == PGN_LINE) {
                ply |= STUDY_NOTE_LINE;
            }
            entry[STUDY_NOTE_PLY] = (uint8_t)ply;
            entry[STUDY_NOTE_PLY + 1u] = (uint8_t)(ply >> 8);
            memcpy(entry + STUDY_NOTE_OFFSET, &at, 3u);
            return io(STUDY_WRITE_NOTE, 0u, 0u, 30u);
        }
        return request(STUDY_SOURCE, 20u);
    case 22:
        return failure(4u); /* PGN_SAN sends successful requests to RULES. */
    case 23: {
        uint8_t to = w->source.pgn.action.to;
        uint8_t high = to >> 2;
        char promo = w->source.pgn.san.promotion;

        /* 0x80 | from; zero when no move, or more than one, matches. */
        if (!w->result || w->depth == 32767u) {
            return failure(4u);
        }
        /* Pack bytewise: zsdcc loses to's two low bits in the word shift. */
        if (promo) {
            high |= promo == 'q' ? 0x10u : promo == 'r' ? 0x20u :
                    promo == 'b' ? 0x30u : 0x40u;
        }
        record = ((uint16_t)high << 8) | (uint8_t)(to << 6) | (w->result & 63u);
        move_text(record);
        return request(STUDY_APPLY, 7u);
    }
    case 25:
        /* A missing +/# is accepted; a present one must match. */
        if (w->result > SPECTRUM_BOARD_STALEMATE ||
            (w->source.pgn.san.suffix &&
             w->source.pgn.san.suffix !=
                 (w->result == SPECTRUM_BOARD_CHECK_MATE ? 2u :
                  w->result == SPECTRUM_BOARD_CHECK ? 1u : 0u))) {
            return failure(4u);
        }
        if (!((uint8_t)w->depth & 7u)) {
            progress(w->depth);
        }
        return request(STUDY_SOURCE, 20u);
    case 26:
        if (w->source.pgn.status != NETCHESSZX_PGN_DONE) {
            return failure(4u);
        }
        info_keep();
        /* Without notes, steps need no CHAT repaint. */
        if (!w->notes) {
            w->chat &= (uint8_t)~STUDY_CHAT_NOTES;
        }
        if (w->batch_count) {
            return io(STUDY_WRITE_CACHE, w->batch_count * STUDY_RECORD_SIZE,
                      (uint32_t)(w->depth - w->batch_count), 29u);
        }
        /* fall through */
    case 29:
        if (!w->result) {
            return failure(1u);
        }
        w->batch_count = 0u;
        w->snapshot_current = 0u;
        return request(STUDY_SNAPSHOT, 27u);
    case 27:
        if (!w->result) {
            return failure(3u);
        }
        break;
    case 30:
        if (!w->result) {
            return failure(1u);
        }
        ++w->notes;
        w->note_ply = (uint16_t)(w->depth + 1u);
        return request(STUDY_SOURCE, 20u);
    case 28:
        if (!w->result || w->source_offset > 0x7fffffbfu) {
            return failure(1u);
        }
        w->input_len = w->io_len;
        w->input_pos = 0u;
        w->source_offset += w->io_len;
        w->eof = (uint8_t)(w->io_len == 0u);
        return request(STUDY_SOURCE, 20u);
    default:
        return failure(4u);
    }
    return request(STUDY_STJ_NOTES, 17u);
}
#endif
