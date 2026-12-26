#ifndef SPECTRUM_UI_EDITOR_H
#define SPECTRUM_UI_EDITOR_H

#include <stdint.h>

#ifndef NETCHESSZX_FASTCALL
#ifdef NETCHESSZX_SDCC_IY
#define NETCHESSZX_FASTCALL __z88dk_fastcall
#else
#define NETCHESSZX_FASTCALL
#endif
#endif

/* Live read-only view. */
extern const volatile uint8_t spectrum_editor_active;
#define SPECTRUM_EDITOR_PREVIEW 2u
/* TAB > OFFER > NOTE: local_input holds the fixed "COMMENT: " prompt, the
   note follows it (at most 32 characters) and a "nn/32" counter sits in
   input cells 57-61. Cursor and deletion never enter the prompt.
   The mode-dependent helpers below are resident (editor_state.asm) so that
   the hot path and INPUT_EDIT share them. */
#define SPECTRUM_EDITOR_NOTE 3u
#define SPECTRUM_EDITOR_NOTE_PROMPT "COMMENT: "
#define SPECTRUM_EDITOR_NOTE_PROMPT_LEN 9u
#ifndef NETCHESSZX_SDCC_IY /* SDCC keeps a copy of a literal under sizeof */
typedef char spectrum_editor_note_prompt_check[
    sizeof(SPECTRUM_EDITOR_NOTE_PROMPT) ==
        SPECTRUM_EDITOR_NOTE_PROMPT_LEN + 1u ? 1 : -1];
#endif
#define SPECTRUM_EDITOR_NOTE_TEXT_MAX 32u
#define SPECTRUM_EDITOR_NOTE_COUNTER_CELL 57u
/* Paints the whole "nn/32" counter; returns at once outside NOTE. */
void spectrum_editor_note_counter(void);
/* First editable index: SPECTRUM_EDITOR_NOTE_PROMPT_LEN in NOTE, else 0. */
uint8_t spectrum_editor_floor(void);
/* Longest local_input for the mode: prompt + 32 in NOTE, else the buffer. */
uint8_t spectrum_editor_max_len(void);
/* Internal INPUT_EDIT command: local_input already contains a legal promotion. */
#define SPECTRUM_EDITOR_PROMOTION_BEGIN 0x90u
/* Visual preview occupies bytes 6..9 of the otherwise unused edit buffer. */
void spectrum_editor_preview_tick(void);
/* Keep ordinary append-at-end typing resident. INPUT_EDIT owns cold edits. */
uint8_t spectrum_editor_append_hot(uint8_t key) NETCHESSZX_FASTCALL;

#endif
