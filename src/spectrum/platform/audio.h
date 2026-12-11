#ifndef NETCHESSZX_SPECTRUM_PLATFORM_AUDIO_H
#define NETCHESSZX_SPECTRUM_PLATFORM_AUDIO_H

#include <stdint.h>

/* AY cue ids: indexes into audio_cue_offsets in asm/spectrum/audio.asm.
   MOVE and CHECK equal the board's check states NONE and CHECK. */
#define AUDIO_CUE_MOVE 0u
#define AUDIO_CUE_CHECK 1u
#define AUDIO_CUE_MATE 2u
#define AUDIO_CUE_END 3u
#define AUDIO_CUE_OFFER 4u
#define AUDIO_CUE_CHAT 5u
#define AUDIO_CUE_CONNECT 6u
#define AUDIO_CUE_LOST 7u
#define AUDIO_CUE_ERROR 8u

#ifdef NETCHESSZX_SDCC_IY
void spectrum_audio_cue(uint8_t cue) __z88dk_fastcall;
void spectrum_audio_step(void);
#else
/* Host tests: no AY engine. */
#define spectrum_audio_cue(cue) ((void)(cue))
#endif

#endif
