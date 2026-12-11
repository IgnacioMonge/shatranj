#ifndef NETCHESSZX_COMMON_GAME_LIMITS_H
#define NETCHESSZX_COMMON_GAME_LIMITS_H

/* Game-owned sizes. Core session, RESTORE and Spectrum input buffers derive
   every MOVE and snapshot length from these; a turn-based game replaces this
   header, not the core buffers.

   Chess: the longest MOVE token is a coordinate promotion ("e7e8q"), and the
   packed snapshot of restore_codec.inc / savegame_wire.c is 45 bytes. */
#define GAME_MOVE_TEXT_LEN 5u
#define GAME_SNAPSHOT_WIRE_VERSION 1u
#define GAME_SNAPSHOT_WIRE_SIZE 45u

/* Base64 without padding; RESTORE sends it as two equal RS frames. */
#if (GAME_SNAPSHOT_WIRE_SIZE % 3u) != 0u
#error "GAME_SNAPSHOT_WIRE_SIZE must be a multiple of 3"
#endif

#endif
