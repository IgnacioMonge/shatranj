#ifndef NETCHESSZX_SPECTRUM_FILEUI_H
#define NETCHESSZX_SPECTRUM_FILEUI_H

#include <stdint.h>

/* Overlay actions mirror SPECTRUM_OVL_FILEUI_ACT_* in overlay_context.h;
   OVERWRITE is also the resident S-key action. The app cannot include
   overlays. */
#define SPECTRUM_FILEUI_ACT_NONE 0u
#define SPECTRUM_FILEUI_ACT_LOAD 1u
#define SPECTRUM_FILEUI_ACT_SAVE 2u
#define SPECTRUM_FILEUI_ACT_ERASE 3u
#define SPECTRUM_FILEUI_ACT_OVERWRITE 4u
#define SPECTRUM_FILEUI_ACT_IO 0xfeu
#define SPECTRUM_FILEUI_ACT_FAIL 0xffu

uint8_t spectrum_fileui_open_render(void);
/* Setup: list every saved game and .PGN for read-only review; ENTER yields
   SPECTRUM_FILEUI_ACT_LOAD with the full 8.3 name selected. */
uint8_t spectrum_fileui_open_review(void);
uint8_t spectrum_fileui_rerender(void);
uint8_t spectrum_fileui_send_key(uint8_t key);
const char *spectrum_fileui_selected_name(void);
/* Call after successful deletion, while the selected-name buffer is intact. */
uint8_t spectrum_fileui_erase_completed(void);

#endif
