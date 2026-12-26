#include "spectrum/overlay/overlay_api.h"
#include "spectrum/study/study.h"
#include "spectrum/study/panel.h"
#include <stddef.h>
#include <string.h>

extern uint8_t esx_handle;
extern uint16_t esx_buf;
extern uint16_t esx_count;
extern uint16_t esx_result;
void esx_fopen(const char *path) __z88dk_fastcall;
void esx_fcreate(const char *path) __z88dk_fastcall;
#ifdef NETCHESSZX_SPECTRANEXT
void esx_mkdir(const char *path) __z88dk_fastcall;
typedef char review_io_dir_is_cfg[sizeof(STUDY_DIR) == 6u ? 1 : -1];
static void review_io_mkdir_parent(char *staged_path) __z88dk_fastcall
{
    staged_path[4] = '\0';
    esx_mkdir(staged_path);
    staged_path[4] = '/';
}
#endif
void study_open_update(const char *path) __z88dk_fastcall;
uint8_t esx_fclose(void);
void esx_fwrite(void);
void esx_funlink(const char *path) __z88dk_fastcall;
uint8_t study_seek32(const uint32_t *offset) __z88dk_fastcall;
uint8_t study_read(void);
void spectrum_render_ikkle_abs_at(const char *spec) __z88dk_fastcall;

#ifdef NETCHESSZX_HOST_TEST
#define study_record_bytes(index) \
    ((uint32_t)(uint16_t)(index) * STUDY_RECORD_SIZE)
#else
typedef char study_record_asm_contract[STUDY_RECORD_SIZE == 15 ? 1 : -1];

/* HL = record index, DEHL = bytes: 16 * index - index, no 32-bit multiply. */
static uint32_t study_record_bytes(uint16_t index) __z88dk_fastcall __naked
{
    (void)index;
#asm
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
    sbc hl,bc
    sbc a,0
    ld e,a
    ld d,0
    ret
#endasm
}
#endif

#ifdef SPECTRUM_STUDY_RAM_CACHE
#define STUDY_RAM_CAPACITY 14336u
#define STUDY_RAM_DISABLED 0xffffu
uint16_t study_ram_capacity(void);
uint8_t study_ram_transfer(uint16_t request) __z88dk_fastcall;

#ifdef NETCHESSZX_HOST_TEST
static int16_t ram_remaining(void)
{
    spectrum_study_t *w = SPECTRUM_STUDY_CONTEXT(0);

    /* Below 0x8000, a negative difference also rejects offsets past the prefix. */
    if ((w->io_offset >> 16) ||
        (((uint16_t)w->io_offset | w->ram_bytes) & 0x8000u)) {
        return -1;
    }
    return (int16_t)(w->ram_bytes - (uint16_t)w->io_offset);
}

static uint8_t ram_read(uint8_t count)
{
    spectrum_study_t *w = SPECTRUM_STUDY_CONTEXT(0);

    if (ram_remaining() < count) {
        return 0u;
    }
    esx_buf = (uint16_t)w->io;
    esx_count = count;
    if (study_ram_transfer((uint16_t)w->io_offset)) {
        esx_result = count;
        return 1u;
    }
    w->ram_bytes = STUDY_RAM_DISABLED;
    return 0u;
}

static void ram_store(void)
{
    spectrum_study_t *w = SPECTRUM_STUDY_CONTEXT(0);
    uint16_t end;

    if (ram_remaining() < 0) {
        return;
    }
    end = (uint16_t)w->io_offset + w->io_len;
    if (end > STUDY_RAM_CAPACITY) {
        /* A write crossing the boundary must not leave an old cached tail. */
        w->ram_bytes = (uint16_t)w->io_offset;
        return;
    }
    esx_buf = (uint16_t)w->io;
    esx_count = w->io_len;
    if (!study_ram_transfer((uint16_t)(0x8000u | (uint16_t)w->io_offset))) {
        w->ram_bytes = STUDY_RAM_DISABLED;
    } else if (end > w->ram_bytes) {
        w->ram_bytes = end;
    }
}
#else
/* Native helpers borrow the same fields; offsetof keeps their aliases in sync. */
__at(NETCHESSZX_LOWRAM_MOVE_LOG_ADDR + offsetof(spectrum_study_t, io_offset))
uint32_t study_ram_offset;
__at(NETCHESSZX_LOWRAM_MOVE_LOG_ADDR + offsetof(spectrum_study_t, ram_bytes))
uint16_t study_ram_bytes;
__at(NETCHESSZX_LOWRAM_MOVE_LOG_ADDR + offsetof(spectrum_study_t, io_len))
uint8_t study_ram_len;
__at(NETCHESSZX_LOWRAM_MOVE_LOG_ADDR + offsetof(spectrum_study_t, io))
uint8_t study_ram_io[80];
uint8_t ram_read(uint8_t count) __z88dk_fastcall;
void ram_store(void);
#endif
#endif

#include "spectrum/study/panel_move.h"

#if STUDY_ASM_KERNELS
typedef char panel_row_layout[
    STUDY_PANEL_WIDTH == 27u &&
    STUDY_PANEL_BLACK_MARK_COL - STUDY_PANEL_COL == 14u &&
    STUDY_RECORD_SIZE == 15u &&
    3u + STUDY_PANEL_WIDTH + 1u <= NETCHESSZX_LOWRAM_OVERLAY_SCRATCH_SIZE
    ? 1 : -1];
__at(NETCHESSZX_LOWRAM_OVERLAY_SCRATCH_ADDR)
char panel_row_line[3u + STUDY_PANEL_WIDTH + 1u];
__at(NETCHESSZX_LOWRAM_MOVE_LOG_ADDR + offsetof(spectrum_study_t, san_mode))
uint8_t panel_san_mode;
__at(NETCHESSZX_LOWRAM_MOVE_LOG_ADDR + offsetof(spectrum_study_t, io))
uint8_t note_entry[STUDY_RECORD_SIZE];

static void panel_paint_row(uint16_t number, uint16_t n) __z88dk_callee __naked
{
    (void)number;
    (void)n;
#asm
    pop hl
    pop de
    pop bc
    push hl
    push bc
    push de
    ld hl, _panel_row_line + 3
    ld (hl), 32
    ld d, h
    ld e, l
    inc de
    ld bc, 26
    ldir
    xor a
    ld (de), a
    pop hl
    pop bc
    ld a, c
    or a
    jr z, ppr_render
    push bc
    push hl
    ld de, _panel_row_line + 3
    ld a, h
    or a
    jr nz, ppr_num_ok
    ld a, l
    cp 100
    jr nc, ppr_num_ok
    inc de
    cp 10
    jr nc, ppr_num_ok
    inc de
ppr_num_ok:
    push de
    call _spectrum_append_u16
    ld (hl), 46
    inc hl
    inc hl
    ld de, _note_entry
    call ppr_move
    pop bc
    ld a, c
    cp 2
    jr c, ppr_render
    ld de, _note_entry + 15
    ld hl, _panel_row_line + 18
    call ppr_move
ppr_render:
    ld hl, _panel_row_line
    jp _spectrum_render_ikkle_abs_at
ppr_move:
    ld a, (_panel_san_mode)
    ld c, a
    push bc
    push de
    push hl
    call _panel_move
    pop af
    pop af
    pop af
    ret
#endasm
}
#endif

/* Paints every panel row from view_row (the whole panel, or the moves area
   above CHAT): one open, one 2-record read per row, rows blanked first so a
   shorter window clears what the last one left. */
static uint8_t panel_paint(const char *path) __z88dk_fastcall
{
    spectrum_study_t *w = SPECTRUM_STUDY_CONTEXT(0);
#if !STUDY_ASM_KERNELS
    char line[3u + STUDY_PANEL_WIDTH + 1u];
    char *q = line + 3;
    char *end;
#endif
    uint16_t left = (uint16_t)(w->total - (w->view_row << 1));
    uint16_t number = w->view_row;
    uint8_t row = 0u;
    uint8_t n;
    uint8_t ok;
#ifdef SPECTRUM_STUDY_RAM_CACHE
    uint8_t opened = 0u;
#endif

    w->view_valid = 1u;
    if (!w->total) {
        return 1u; /* a saved position alone: no cache, nothing to list */
    }
    w->io_offset = study_record_bytes(w->view_row << 1);
#ifdef SPECTRUM_STUDY_RAM_CACHE
    ok = 1u;
#else
    esx_fopen(path);
    if (!esx_handle) {
        return 0u;
    }
    ok = study_seek32(&w->io_offset);
#endif
#if STUDY_ASM_KERNELS
    panel_row_line[1] = (char)STUDY_PANEL_COL;
    panel_row_line[2] = (char)NETCHESSZX_ATTR_TEXT;
#else
    line[1] = (char)STUDY_PANEL_COL;
    line[2] = (char)NETCHESSZX_ATTR_TEXT;
#endif
    do {
#if STUDY_ASM_KERNELS
        panel_row_line[0] = (char)STUDY_PANEL_Y(row);
#else
        line[0] = (char)STUDY_PANEL_Y(row);
        memset(q, ' ', STUDY_PANEL_WIDTH);
        q[STUDY_PANEL_WIDTH] = '\0';
#endif
        ++number;
        n = 0u;
        if (ok && left != 0u) {
            uint8_t bytes;

            n = left > 1u ? 2u : 1u;
            bytes = n > 1u ? (2u * STUDY_RECORD_SIZE) : STUDY_RECORD_SIZE;
#ifdef SPECTRUM_STUDY_RAM_CACHE
            if (!ram_read(bytes)) {
                if (!opened) {
                    esx_fopen(path);
                    if (!esx_handle) {
                        return 0u;
                    }
                    opened = 1u;
                    ok = study_seek32(&w->io_offset);
                }
                if (ok) {
#endif
            esx_buf = (uint16_t)w->io;
            esx_count = 2u * STUDY_RECORD_SIZE;
            ok = study_read();
#ifdef SPECTRUM_STUDY_RAM_CACHE
                } else {
                    esx_result = 0u;
                }
            }
#endif
            if (esx_result < bytes) {
                ok = n = 0u;
            }
            left -= n;
#ifdef SPECTRUM_STUDY_RAM_CACHE
            w->io_offset += bytes;
#endif
        }
#if STUDY_ASM_KERNELS
        panel_paint_row(number, n);
#else
        if (n != 0u) {
            /* "  3. ": right-aligned number, then the white marker cell. */
            end = spectrum_append_u16(
                q + (number < 10u ? 2u : number < 100u ? 1u : 0u), number);
            *end = '.';
            panel_move(end + 2, w->io, w->san_mode);
            if (n > 1u) {
                panel_move(q + (STUDY_PANEL_BLACK_MARK_COL - STUDY_PANEL_COL) + 1u,
                           w->io + STUDY_RECORD_SIZE, w->san_mode);
            }
        }
        spectrum_render_ikkle_abs_at(line);
#endif
    } while (++row != (uint8_t)(0u - (uint8_t)w->panel_neg_rows));
    if (
#ifdef SPECTRUM_STUDY_RAM_CACHE
        opened &&
#endif
        esx_fclose()) {
        ok = 0u;
    }
    return ok;
}

/* Sorted SHATNOT.TMP lookup: 0 I/O failure, 1 absent, 2 found. Retain the
   empty ply interval so adjacent unnoted moves need no further SD opens. */
#if STUDY_ASM_KERNELS
typedef char note_search_layout[
    offsetof(spectrum_study_t, seen) == offsetof(spectrum_study_t, count) + 2u &&
    offsetof(spectrum_study_t, note_high) == offsetof(spectrum_study_t, note_low) + 2u &&
    STUDY_NOTE_PLY == 2u && STUDY_RECORD_SIZE == 15u ? 1 : -1];
/* Import's counters are dead during review. No extra search stack or arena. */
__at(NETCHESSZX_LOWRAM_MOVE_LOG_ADDR + offsetof(spectrum_study_t, count))
uint16_t note_search[2];
__at(NETCHESSZX_LOWRAM_MOVE_LOG_ADDR + offsetof(spectrum_study_t, note_ply))
uint16_t note_mid;
__at(NETCHESSZX_LOWRAM_MOVE_LOG_ADDR + offsetof(spectrum_study_t, cursor))
uint16_t note_cursor;
__at(NETCHESSZX_LOWRAM_MOVE_LOG_ADDR + offsetof(spectrum_study_t, notes))
uint16_t note_count;
__at(NETCHESSZX_LOWRAM_MOVE_LOG_ADDR + offsetof(spectrum_study_t, note_low))
uint16_t note_empty[2];
__at(NETCHESSZX_LOWRAM_MOVE_LOG_ADDR + offsetof(spectrum_study_t, io_offset))
uint32_t note_offset;

static uint8_t note_find(const char *path) __z88dk_fastcall __naked
{
    (void)path;
#asm
    push hl
    ld hl,(_note_cursor)
    ld de,(_note_empty)
    or a
    sbc hl,de
    jr c,nf_search
    add hl,de
    ld de,(_note_empty + 2)
    or a
    sbc hl,de
    jr nc,nf_search
    pop hl
    ld l,1
    ret
nf_search:
    ld hl,0
    ld (_note_empty),hl
    ld (_note_search),hl
    ld h,0x80
    ld (_note_empty + 2),hl
    ld hl,(_note_count)
    ld (_note_search + 2),hl
    pop hl
    call _esx_fopen
    ld a,(_esx_handle)
    or a
    ld l,a
    ret z
nf_loop:
    ld hl,(_note_search)
    ld de,(_note_search + 2)
    or a
    sbc hl,de
    jr z,nf_miss
    add hl,de
    add hl,de
    srl h
    rr l
    ld (_note_mid),hl
    call nf_seek_record
    ld a,l
    or a
    jr z,nf_error
    ld hl,_note_entry
    ld (_esx_buf),hl
    ld hl,15
    ld (_esx_count),hl
    call _study_read
    ld a,l
    or a
    jr z,nf_error
    ld hl,(_esx_result)
    ld de,15
    sbc hl,de
    jr nz,nf_error
    ld hl,(_note_entry + 2)
    res 7,h
    ld de,(_note_cursor)
    sbc hl,de
    jr z,nf_found
    jr c,nf_after
    add hl,de
    ld (_note_empty + 2),hl
    ld hl,(_note_mid)
    ld (_note_search + 2),hl
    jr nf_loop
nf_after:
    add hl,de
    inc hl
    ld (_note_empty),hl
    ld hl,(_note_mid)
    inc hl
    ld (_note_search),hl
    jr nf_loop
nf_found:
    ld (_note_empty + 2),hl
    ld b,2
    jr nf_close
nf_error:
    ld b,0
    jr nf_close
nf_miss:
    ld b,1
nf_close:
    push bc
    call _esx_fclose
    pop bc
    ld a,l
    or a
    ld l,0
    ret nz
    ld l,b
    ret
nf_seek_record:
    call _study_record_bytes
    ld (_note_offset),hl
    ld (_note_offset + 2),de
    ld hl,_note_offset
    jp _study_seek32
#endasm
}
#else
static uint8_t note_find(const char *path) __z88dk_fastcall
{
    spectrum_study_t *w = SPECTRUM_STUDY_CONTEXT(0);
    uint16_t lo = 0u;
    uint16_t hi = w->notes;
    uint16_t mid;
    uint16_t ply;
    uint8_t found = 1u;

    if (w->cursor >= w->note_low && w->cursor < w->note_high) {
        return 1u;
    }
    w->note_low = 0u;
    w->note_high = 32768u;
    esx_fopen(path);
    if (!esx_handle) {
        return 0u;
    }
    while (lo != hi) {
        mid = (uint16_t)((lo + hi) >> 1);
        w->io_offset = study_record_bytes(mid);
        esx_buf = (uint16_t)w->io;
        esx_count = STUDY_RECORD_SIZE;
        if (!study_seek32(&w->io_offset) || !study_read() ||
            esx_result != STUDY_RECORD_SIZE) {
            found = 0u;
            break;
        }
        ply = (uint16_t)(w->io[STUDY_NOTE_PLY] |
                         ((uint16_t)(w->io[STUDY_NOTE_PLY + 1u] & 0x7fu) << 8));
        if (ply == w->cursor) {
            w->note_high = 0u;
            found = 2u;
            break;
        }
        if (ply < w->cursor) {
            lo = (uint16_t)(mid + 1u);
            w->note_low = (uint16_t)(ply + 1u);
        } else {
            hi = mid;
            w->note_high = ply;
        }
    }
    return esx_fclose() ? 0u : found;
}
#endif

/* Appends w->record, made an entry by REVIEW_PGN, to SHATNOT.TMP: the
   first note creates the file. */
#if STUDY_ASM_KERNELS
typedef char note_write_layout[
    STUDY_NOTES_OWNED == 2u && STUDY_RECORD_SIZE == 15u ? 1 : -1];
__at(NETCHESSZX_LOWRAM_MOVE_LOG_ADDR + offsetof(spectrum_study_t, cache_owned))
uint8_t note_cache_owned;
__at(NETCHESSZX_LOWRAM_MOVE_LOG_ADDR + offsetof(spectrum_study_t, record))
uint8_t note_record[STUDY_RECORD_SIZE];

static uint8_t note_write(const char *path) __z88dk_fastcall __naked
{
    (void)path;
#asm
    ld bc,(_note_count)
    ld a,b
    or c
    jr z,nw_create
    call _study_open_update
    jr nw_opened
nw_create:
    ld a,(_note_cache_owned)
    or 2
    ld (_note_cache_owned),a
    call _esx_fcreate
nw_opened:
    ld a,(_esx_handle)
    or a
    ld l,0
    ret z
    ld hl,(_note_count)
    call nf_seek_record
    ld a,l
    or a
    ld b,0
    jr z,nw_close
    ld hl,_note_record
    ld (_esx_buf),hl
    ld hl,15
    ld (_esx_count),hl
    call _esx_fwrite
    ld hl,(_esx_result)
    ld de,15
    or a
    sbc hl,de
    ld b,0
    jr nz,nw_close
    inc b
nw_close:
    jp nf_close
#endasm
}
#else
static uint8_t note_write(const char *path) __z88dk_fastcall
{
    spectrum_study_t *w = SPECTRUM_STUDY_CONTEXT(0);
    uint8_t ok = 0u;

    if (w->notes) {
        study_open_update(path);
    } else {
        w->cache_owned |= STUDY_NOTES_OWNED;
        esx_fcreate(path);
    }
    if (!esx_handle) {
        return 0u;
    }
    w->io_offset = study_record_bytes(w->notes);
    if (study_seek32(&w->io_offset)) {
        esx_buf = (uint16_t)&w->record;
        esx_count = STUDY_RECORD_SIZE;
        esx_fwrite();
        ok = (uint8_t)(esx_result == STUDY_RECORD_SIZE);
    }
    if (esx_fclose()) {
        ok = 0u;
    }
    return ok;
}
#endif

static const char review_io_cache_path[] = STUDY_DIR "SHATREV.TMP";
static const char review_io_notes_path[] = STUDY_DIR "SHATNOT.TMP";

/* SpectraNext copies either name into one slot sized for the cache's. */
typedef char note_path_size[sizeof(review_io_notes_path) ==
                            sizeof(review_io_cache_path) ? 1 : -1];

/* review_io_ovl runs in ASM on Classic and Next; SpectraNext and host
   builds keep the C. A test may predefine 0 for the C reference. */
#ifndef REVIEW_IO_ASM
#if STUDY_ASM_KERNELS && defined(NETCHESSZX_SDCC_IY) && \
    !defined(NETCHESSZX_HOST_TEST) && !defined(NETCHESSZX_SPECTRANEXT)
#define REVIEW_IO_ASM 1
#else
#define REVIEW_IO_ASM 0
#endif
#endif
#if REVIEW_IO_ASM && !STUDY_ASM_KERNELS
#error "REVIEW_IO_ASM needs STUDY_ASM_KERNELS"
#endif

#if REVIEW_IO_ASM
typedef char review_io_asm_contract[
    STUDY_READ_SOURCE == 0 && STUDY_WRITE_CACHE == 1 &&
    STUDY_READ_CACHE == 2 && STUDY_CREATE_CACHE == 3 &&
    STUDY_DELETE_CACHE == 4 && STUDY_READ_HEADER == 5 &&
    STUDY_PAINT_WINDOW == 6 && STUDY_PAINT_CHAT == 7 &&
    STUDY_WRITE_NOTE == 8 && STUDY_PGN == 12 &&
    SPECTRUM_PGN_PARSE_SAN == 4u && STUDY_CHAT_NOTES == 2u &&
    STUDY_NOTES_OWNED == 2u && STUDY_NOTE_OFFSET == 4u &&
    STUDY_RECORD_SIZE == 15u &&
    sizeof(((spectrum_study_t *)0)->io_offset) == 4u &&
    sizeof(((spectrum_study_t *)0)->input) == 64u &&
    sizeof(((spectrum_study_t *)0)->move) == 6u &&
    offsetof(spectrum_study_t, io_len) == offsetof(spectrum_study_t, io_op) + 1u &&
    offsetof(spectrum_study_t, move) ==
        offsetof(spectrum_study_t, record) + STUDY_RECORD_SIZE ? 1 : -1];
#ifdef SPECTRUM_STUDY_RAM_CACHE
typedef char review_io_ram_contract[STUDY_RAM_DISABLED == 0xffffu ? 1 : -1];
#endif

static __at(NETCHESSZX_LOWRAM_MOVE_LOG_ADDR + offsetof(spectrum_study_t, owner))
uint8_t rio_owner;
static __at(NETCHESSZX_LOWRAM_MOVE_LOG_ADDR + offsetof(spectrum_study_t, result))
uint8_t rio_result;
static __at(NETCHESSZX_LOWRAM_MOVE_LOG_ADDR + offsetof(spectrum_study_t, io_op))
uint8_t rio_io_op;
static __at(NETCHESSZX_LOWRAM_MOVE_LOG_ADDR + offsetof(spectrum_study_t, io_len))
uint8_t rio_io_len;
static __at(NETCHESSZX_LOWRAM_MOVE_LOG_ADDR + offsetof(spectrum_study_t, pgn_op))
uint8_t rio_pgn_op;
static __at(NETCHESSZX_LOWRAM_MOVE_LOG_ADDR + offsetof(spectrum_study_t, path))
char rio_path[1];
static __at(NETCHESSZX_LOWRAM_MOVE_LOG_ADDR + offsetof(spectrum_study_t, input))
uint8_t rio_input[1];
static __at(NETCHESSZX_LOWRAM_MOVE_LOG_ADDR + offsetof(spectrum_study_t, move))
char rio_move[1];
static __at(NETCHESSZX_LOWRAM_MOVE_LOG_ADDR + offsetof(spectrum_study_t, chat))
uint8_t rio_chat;

/* As the C below: B = ok and DE = transferred from the transfer on.
   io_offset is note_offset, io note_entry, record note_record. */
uint8_t review_io_ovl(uint8_t *ctx) __z88dk_fastcall __naked
{
    (void)ctx;
#asm
    xor a
    ld (_rio_result),a
    ld a,(_rio_io_op)
#ifdef SPECTRUM_STUDY_RAM_CACHE
    ld c,a
    sub 3                   ; STUDY_CREATE_CACHE or STUDY_DELETE_CACHE
    cp 2
    jr nc,rio_ram_kept
    ld hl,0xffff            ; STUDY_RAM_DISABLED
    ld (_study_ram_bytes),hl
rio_ram_kept:
    ld a,c
#endif
    ld hl,_review_io_cache_path
    cp 4                    ; STUDY_DELETE_CACHE
    jr z,rio_delete
    cp 6                    ; STUDY_PAINT_WINDOW
    jr z,rio_paint
    ld hl,_review_io_notes_path
    cp 7                    ; STUDY_PAINT_CHAT
    jr z,rio_chat
    cp 8                    ; STUDY_WRITE_NOTE
    jr nz,rio_generic
    call _note_write
    jr rio_result_l
rio_paint:
    call _panel_paint
rio_result_l:
    ld a,l
    ld (_rio_result),a
rio_ret1:
    ld l,1
    ret
rio_delete:
    call _esx_funlink
    ld hl,(_esx_result)
    ld a,h
    or l
    jr z,rio_unlinked
    ld a,1
rio_unlinked:
    ld (_rio_result),a
    ld a,(_note_cache_owned)
    and 2                   ; STUDY_NOTES_OWNED
    jr z,rio_ret1
    ld hl,_review_io_notes_path
    call _esx_funlink
    jr rio_ret1
rio_chat:
    ld a,12                 ; STUDY_PGN
    ld (_rio_owner),a
    ld a,4                  ; SPECTRUM_PGN_PARSE_SAN
    ld (_rio_pgn_op),a
    xor a
    ld (_rio_io_len),a
    inc a
    ld (_rio_result),a
    ld a,(_rio_chat)
    and 2                   ; STUDY_CHAT_NOTES
    jr z,rio_ret1
    call _note_find
    ld a,l
    ld (_rio_result),a
    sub 2
    jr nz,rio_ret1
    ld (_rio_result),a
    ld hl,_note_entry + 4   ; STUDY_NOTE_OFFSET: 24 bits, the top byte kept
    ld de,_note_offset
    ld bc,3
    ldir
    ld hl,0x4000            ; io_op = STUDY_READ_SOURCE, io_len = sizeof(input)
    ld (_rio_io_op),hl
rio_generic:
    dec a
    cp 2                    ; STUDY_WRITE_CACHE or STUDY_READ_CACHE
    jr nc,rio_offset_set
    ld hl,(_note_offset)
    call _study_record_bytes
    ld (_note_offset),hl
    ld (_note_offset + 2),de
rio_offset_set:
#ifdef SPECTRUM_STUDY_RAM_CACHE
    ld a,(_rio_io_op)
    cp 2                    ; STUDY_READ_CACHE
    jr nz,rio_open
    ld hl,(_rio_io_len)
    call _ram_read
    ld a,l
    or a
    jr z,rio_open
    ld a,(_rio_io_len)
    ld e,a
    ld d,0
    ld b,1
    jp rio_done
#endif
rio_open:
    ld hl,_review_io_cache_path
    ld a,(_rio_io_op)
    cp 3                    ; STUDY_CREATE_CACHE
    jr nz,rio_not_create
    call _esx_fcreate
    ld a,(_esx_handle)
    or a
    ld l,1
    ret z
    ld a,1
    ld (_note_cache_owned),a
    ld b,a
    jr rio_close_0
rio_not_create:
    dec a                   ; STUDY_WRITE_CACHE
    jr nz,rio_read_open
    call _study_open_update
    jr rio_opened
rio_read_open:
    inc a                   ; STUDY_READ_SOURCE
    jr z,rio_own_path
    cp 5                    ; STUDY_READ_HEADER
    jr nz,rio_path_set
rio_own_path:
    ld hl,_rio_path
rio_path_set:
    call _esx_fopen
rio_opened:
    ld a,(_esx_handle)
    or a
    ld l,1
    ret z
    ld hl,_note_offset
    call _study_seek32
    ld a,l
    or a
    ld b,a
    jr z,rio_close_0
    ld hl,(_rio_io_len)
    ld h,0
    ld (_esx_count),hl
    ld hl,_note_entry
    ld a,(_rio_io_op)
    or a                    ; STUDY_READ_SOURCE
    jr nz,rio_buffer
    ld hl,_rio_input
rio_buffer:
    ld (_esx_buf),hl
    dec a                   ; STUDY_WRITE_CACHE
    jr z,rio_write
    call _study_read
    ld b,l
    jr rio_transferred
rio_write:
    call _esx_fwrite
    ld hl,(_esx_result)
    ld a,(_rio_io_len)
    xor l
    or h
    ld b,0
    jr nz,rio_transferred
    inc b
rio_transferred:
    ld de,(_esx_result)
    jr rio_close
rio_close_0:
    ld de,0
rio_close:
    push bc
    push de
    call _esx_fclose
    pop de
    pop bc
    ld a,l
    or a
    jr z,rio_closed
    ld b,0
rio_closed:
#ifdef SPECTRUM_STUDY_RAM_CACHE
    ld a,(_rio_io_op)
    dec a                   ; STUDY_WRITE_CACHE
    jr z,rio_ram_write
    sub 2                   ; STUDY_CREATE_CACHE
    jr nz,rio_done
    or b
    jr z,rio_done
    push bc
    push de
    call _study_ram_capacity
    ld a,h
    or l
    sub 1
    sbc a,a                 ; no capacity: STUDY_RAM_DISABLED
    ld l,a
    ld h,a
    ld (_study_ram_bytes),hl
    jr rio_restore
rio_ram_write:
    or b
    ld hl,0xffff            ; STUDY_RAM_DISABLED
    jr z,rio_ram_off
    push bc
    push de
    call _ram_store
rio_restore:
    pop de
    pop bc
    jr rio_done
rio_ram_off:
    ld (_study_ram_bytes),hl
#endif
rio_done:
    ld a,e
    ld (_rio_io_len),a
    ld a,b
    ld (_rio_result),a
    ld l,1
    ld a,(_rio_io_op)
    cp 2                    ; STUDY_READ_CACHE
    ret nz
    ld a,e
    xor 15                  ; STUDY_RECORD_SIZE, all 16 bits
    or d
    ret nz
    ld hl,_note_entry
    ld de,_note_record
    ld bc,15
    ldir                    ; DE = move
    ld b,6
rio_clear:
    ld (de),a
    inc de
    djnz rio_clear
    ld a,(_note_entry + 1)
    cp 0x50                 ; bit 7 clear and bits 4..6 at most 4
    jr nc,rio_moved
    push bc                 ; C = 0: coordinates
    ld hl,_note_entry
    push hl
    ld hl,_rio_move
    push hl
    call _panel_move
    pop af
    pop af
    pop af
rio_moved:
    ld l,1
    ret
#endasm
}
#else
uint8_t review_io_ovl(uint8_t *ctx) __z88dk_fastcall
{
    spectrum_study_t *w = SPECTRUM_STUDY_CONTEXT(ctx);
    const char *cache_path = review_io_cache_path;
    const char *notes_path = review_io_notes_path;
    const char *path;
    uint8_t ok = 0u;
    uint16_t transferred = 0u;

    w->result = 0u;
#ifdef SPECTRUM_STUDY_RAM_CACHE
    if (w->io_op == STUDY_CREATE_CACHE || w->io_op == STUDY_DELETE_CACHE) {
        w->ram_bytes = STUDY_RAM_DISABLED;
    }
#endif
#ifdef NETCHESSZX_SPECTRANEXT
    /* ROM arguments cannot point into the cartridge overlay window. One
       copy at io's end, which no request uses, holds either name. */
    cache_path = notes_path =
        (const char *)w->io + sizeof(w->io) - sizeof(review_io_cache_path);
    spectrum_append_text((char *)cache_path,
                         w->io_op >= STUDY_PAINT_CHAT ? review_io_notes_path
                                                      : review_io_cache_path);
#endif
    path = (w->io_op == STUDY_READ_SOURCE || w->io_op == STUDY_READ_HEADER)
        ? (const char *)w->path : cache_path;
    if (w->io_op == STUDY_PAINT_WINDOW) {
        w->result = panel_paint(cache_path);
        return 1u;
    }
    if (w->io_op == STUDY_PAINT_CHAT) {
        /* PGN_SAN paints CHAT next: an effect returns to its owner. A note
           found, its first PGN bytes come along in input. */
        w->owner = STUDY_PGN;
        w->pgn_op = SPECTRUM_PGN_PARSE_SAN;
        w->io_len = 0u;
        w->result = 1u;
        if (!(w->chat & STUDY_CHAT_NOTES)) {
            return 1u;
        }
        w->result = note_find(notes_path);
        if (w->result != 2u) {
            return 1u;
        }
        w->result = 0u;
        /* note_find left a record offset there, below 2^24. */
        memcpy(&w->io_offset, w->io + STUDY_NOTE_OFFSET, 3u);
        w->io_op = STUDY_READ_SOURCE;
        w->io_len = sizeof(w->input);
        path = (const char *)w->path;
    }
    if (w->io_op == STUDY_WRITE_NOTE) {
#ifdef NETCHESSZX_SPECTRANEXT
        if (!w->notes) {
            review_io_mkdir_parent((char *)notes_path);
        }
#endif
        w->result = note_write(notes_path);
        return 1u;
    }
    if (w->io_op == STUDY_DELETE_CACHE) {
        esx_funlink(cache_path);
        w->result = (uint8_t)(esx_result != 0u);
        /* Also remove a last deleted note or a failed first note write. */
        if (w->cache_owned & STUDY_NOTES_OWNED) {
#ifdef NETCHESSZX_SPECTRANEXT
            spectrum_append_text((char *)notes_path, review_io_notes_path);
#endif
            esx_funlink(notes_path);
        }
        return 1u;
    }
    if ((uint8_t)(w->io_op - STUDY_WRITE_CACHE) < 2u) {
        w->io_offset = study_record_bytes((uint16_t)w->io_offset);
    }
#ifdef SPECTRUM_STUDY_RAM_CACHE
    if (w->io_op == STUDY_READ_CACHE && ram_read(w->io_len)) {
        transferred = w->io_len;
        ok = 1u;
        goto cache_read_done;
    }
#endif
    if (w->io_op == STUDY_CREATE_CACHE) {
#ifdef NETCHESSZX_SPECTRANEXT
        review_io_mkdir_parent((char *)cache_path);
#endif
        esx_fcreate(cache_path);
    } else if (w->io_op == STUDY_WRITE_CACHE) {
        study_open_update(cache_path);
    } else {
        esx_fopen(path);
    }
    if (!esx_handle) {
        return 1u;
    }
    if (w->io_op == STUDY_CREATE_CACHE) {
        w->cache_owned = 1u;
        ok = 1u;
    } else if (study_seek32(&w->io_offset)) {
        esx_buf = (uint16_t)STUDY_HEADER_BYTES(w);
        if (w->io_op == STUDY_READ_SOURCE) {
            esx_buf = (uint16_t)w->input;
        }
        esx_count = w->io_len;
        if (w->io_op == STUDY_WRITE_CACHE) {
            esx_fwrite();
            transferred = esx_result;
            ok = (uint8_t)(transferred == w->io_len);
        } else {
            ok = study_read();
            transferred = esx_result;
        }
    }
    if (esx_fclose()) {
        ok = 0u;
    }
#ifdef SPECTRUM_STUDY_RAM_CACHE
    if (w->io_op == STUDY_CREATE_CACHE && ok) {
        w->ram_bytes = study_ram_capacity() ? 0u : STUDY_RAM_DISABLED;
    } else if (w->io_op == STUDY_WRITE_CACHE) {
        if (ok) {
            ram_store();
        } else {
            w->ram_bytes = STUDY_RAM_DISABLED;
        }
    }
cache_read_done:
#endif
    w->io_len = (uint8_t)transferred;
    w->result = ok;
    if (w->io_op == STUDY_READ_CACHE && transferred == STUDY_RECORD_SIZE) {
        /* One record (an undo or a review step): copied to w->record, with
           its coordinate move, left empty for a malformed record. */
        memcpy(&w->record, w->io, STUDY_RECORD_SIZE);
        memset(w->move, 0, sizeof(w->move));
        if (!(w->io[1] & 0x80u) && (uint8_t)((w->io[1] >> 4) & 7u) <= 4u) {
            panel_move(w->move, w->io, 0u);
        }
    }
    return 1u;
}
#endif
