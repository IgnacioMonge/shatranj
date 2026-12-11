#ifndef SPECTRUM_EDITOR_FIXTURE_H
#define SPECTRUM_EDITOR_FIXTURE_H

#include "spectrum/lowram_map.h"
#include "spectrum/ui/editor.h"

/* Host overlay storage only. Production storage is private ASM resident data. */
uint8_t local_input_len;
uint8_t local_input_cursor;
uint8_t local_input_mode;
uint8_t input_history_count;
uint8_t input_history_pos;
#define spectrum_editor_active local_input_mode

/* Host models of the resident mode helpers (asm/spectrum/editor_state.asm). */
uint8_t spectrum_editor_floor(void)
{
    return local_input_mode == SPECTRUM_EDITOR_NOTE ?
        SPECTRUM_EDITOR_NOTE_PROMPT_LEN : 0u;
}

uint8_t spectrum_editor_max_len(void)
{
    return local_input_mode == SPECTRUM_EDITOR_NOTE ?
        (uint8_t)(SPECTRUM_EDITOR_NOTE_PROMPT_LEN +
                  SPECTRUM_EDITOR_NOTE_TEXT_MAX) :
        (uint8_t)(NETCHESSZX_LOWRAM_LOCAL_INPUT_SIZE - 1u);
}

#endif
