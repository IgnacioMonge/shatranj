#ifndef NETCHESSZX_SPECTRUM_LOWRAM_MAP_H
#define NETCHESSZX_SPECTRUM_LOWRAM_MAP_H

/* 0x5b00-0x5bff: ZX printer buffer, untouched by the ROM IM1 ISR and esxDOS.
   Reclaimed for the UART RX ring (exactly 256 bytes, ends right where the
   0x5c00 sysvars the ROM ISR does touch begin). */
#define NETCHESSZX_LOWRAM_UART_RING_ADDR 0x5b00
#define NETCHESSZX_LOWRAM_UART_RING_SIZE 0x100
#ifdef NETCHESSZX_SPECTRANEXT
#define NETCHESSZX_LOWRAM_UART_RING_ACTIVE 0u
#else
#define NETCHESSZX_LOWRAM_UART_RING_ACTIVE 1u
#endif

/* Spectranext does not run the Classic UART RX ring.  The XFS compatibility
   adapter therefore owns a fixed 20-byte state block in the otherwise-unused
   printer-buffer range.  Its 256-byte READDIR scratch deliberately occupies
   the pre-existing ABOUT staging prefix and ends at the shared overlay
   scratch boundary; ABOUT and XFS overlays never retain that range across a
   call.  The assembler binding must pass these values to xfs_compat.asm. */
/* Spare DAT bytes (dat_spare_low, asm/spectrum/screen.asm): zero after the load. */
#define NETCHESSZX_LOWRAM_SPXN_DAT_SPARE_ADDR 0x62a6u
#define NETCHESSZX_LOWRAM_SPXN_DAT_SPARE_SIZE 8u
#define NETCHESSZX_LOWRAM_SPXN_BSS_USER_ADDR 0x5b00u
#define NETCHESSZX_LOWRAM_SPXN_BSS_USER_LIMIT 0x50u
#define NETCHESSZX_LOWRAM_XFS_STATE_ADDR 0x5b50u
#define NETCHESSZX_LOWRAM_XFS_STATE_SIZE 20u
#define NETCHESSZX_LOWRAM_XFS_STATE_END \
    (NETCHESSZX_LOWRAM_XFS_STATE_ADDR + \
     NETCHESSZX_LOWRAM_XFS_STATE_SIZE)
/* Spectranext transport state follows the XFS block and replaces the inactive
   UART ring.  The native backend has no AT line buffer. */
#define NETCHESSZX_LOWRAM_SPXN_NET_STATE_ADDR \
    NETCHESSZX_LOWRAM_XFS_STATE_END
#define NETCHESSZX_LOWRAM_SPXN_ACTIVE_LINK_ADDR \
    NETCHESSZX_LOWRAM_SPXN_NET_STATE_ADDR
#define NETCHESSZX_LOWRAM_SPXN_DIRECT_RX_ADDR \
    (NETCHESSZX_LOWRAM_SPXN_ACTIVE_LINK_ADDR + 1u)
#define NETCHESSZX_LOWRAM_SPXN_DIRECT_RX2_ADDR \
    (NETCHESSZX_LOWRAM_SPXN_DIRECT_RX_ADDR + 48u)
#define NETCHESSZX_LOWRAM_SPXN_DIRECT_COUNT_ADDR \
    (NETCHESSZX_LOWRAM_SPXN_DIRECT_RX2_ADDR + 48u)
#define NETCHESSZX_LOWRAM_SPXN_DIRECT_HEAD_ADDR \
    (NETCHESSZX_LOWRAM_SPXN_DIRECT_COUNT_ADDR + 1u)
#define NETCHESSZX_LOWRAM_SPXN_DIRECT_LEN_ADDR \
    (NETCHESSZX_LOWRAM_SPXN_DIRECT_HEAD_ADDR + 1u)
#define NETCHESSZX_LOWRAM_SPXN_DIRECT_DISCARD_ADDR \
    (NETCHESSZX_LOWRAM_SPXN_DIRECT_LEN_ADDR + 1u)
#define NETCHESSZX_LOWRAM_SPXN_DIRECT_CLOSED_ADDR \
    (NETCHESSZX_LOWRAM_SPXN_DIRECT_DISCARD_ADDR + 1u)
#define NETCHESSZX_LOWRAM_SPXN_ACTIVITY_ADDR \
    (NETCHESSZX_LOWRAM_SPXN_DIRECT_CLOSED_ADDR + 1u)
#define NETCHESSZX_LOWRAM_SPXN_FLAGS_ADDR \
    (NETCHESSZX_LOWRAM_SPXN_ACTIVITY_ADDR + 1u)
#define NETCHESSZX_LOWRAM_SPXN_MQTT_ID_ADDR \
    (NETCHESSZX_LOWRAM_SPXN_FLAGS_ADDR + 1u)
#define NETCHESSZX_LOWRAM_SPXN_MQTT_STREAM_LEN_ADDR \
    (NETCHESSZX_LOWRAM_SPXN_MQTT_ID_ADDR + 2u)
#define NETCHESSZX_LOWRAM_SPXN_MQTT_STREAM_ACTIVE_ADDR \
    (NETCHESSZX_LOWRAM_SPXN_MQTT_STREAM_LEN_ADDR + 1u)
#define NETCHESSZX_LOWRAM_SPXN_MQTT_QUEUE_COUNT_ADDR \
    (NETCHESSZX_LOWRAM_SPXN_MQTT_STREAM_ACTIVE_ADDR + 1u)
#define NETCHESSZX_LOWRAM_SPXN_MQTT_QUEUE_HEAD_ADDR \
    (NETCHESSZX_LOWRAM_SPXN_MQTT_QUEUE_COUNT_ADDR + 1u)
#define NETCHESSZX_LOWRAM_SPXN_MQTT_RESERVED_ADDR \
    (NETCHESSZX_LOWRAM_SPXN_MQTT_QUEUE_HEAD_ADDR + 1u)
#define NETCHESSZX_LOWRAM_SPXN_MQTT_KEEPALIVE_ADDR \
    (NETCHESSZX_LOWRAM_SPXN_MQTT_RESERVED_ADDR + 2u)
#define NETCHESSZX_LOWRAM_SPXN_NET_STATE_END \
    (NETCHESSZX_LOWRAM_SPXN_MQTT_KEEPALIVE_ADDR + 2u)
/* Spectranext MATCH link: the selection (DIRECT transport through the
   firmware matchmaking menu), Setup's three-way LINK focus and whether the
   firmware offers matchmaking at all, in the free printer-buffer tail after
   the transport state. Literal addresses so the ASM mirror in
   asm/app/link_match_layout.inc can be checked. */
#define NETCHESSZX_LOWRAM_SPXN_LINK_MATCH_ADDR 0x5bd7u
#define NETCHESSZX_LOWRAM_SPXN_LINK_FOCUS_ADDR 0x5bd8u
#define NETCHESSZX_LOWRAM_SPXN_LINK_MATCH_OK_ADDR 0x5bd9u
/* MATCH host lobby (DIRECT overlay, kept across its wait batches): the
   mailbox phase (PAIRED after a game asks for MATCH leave on the next
   listen), the pause before the next poll, the socket's hardware index and
   the cartridge name to restore on cancel (empty restores a blank name; the
   KEEP marker skips SET_NAME). The name is a ROM (operation 21) argument, so
   it lives outside the overlay page. */
#define NETCHESSZX_LOWRAM_SPXN_MATCH_PHASE_ADDR 0x5bdau
#define NETCHESSZX_LOWRAM_SPXN_MATCH_TICKS_ADDR 0x5bdbu
#define NETCHESSZX_LOWRAM_SPXN_MATCH_SOCKET_ADDR 0x5bdcu
#define NETCHESSZX_LOWRAM_SPXN_MATCH_SAVED_NAME_ADDR 0x5bddu
#define NETCHESSZX_LOWRAM_SPXN_MATCH_SAVED_NAME_SIZE 24u
/* MATCH joining code (up to 4 characters plus NUL, as the controller's
   5-byte field): a JOIN guest types it in Setup and CONNECT sends it; a
   CREATE host keeps the code the controller generated so STATUS can show
   it. CODE_ON is Setup's CREATE choice to ask for one (saved as a config
   flag). Neither is a ROM argument, but both live outside overlay pages. */
#define NETCHESSZX_LOWRAM_SPXN_MATCH_CODE_ADDR 0x5bf5u
#define NETCHESSZX_LOWRAM_SPXN_MATCH_CODE_SIZE 6u
#define NETCHESSZX_LOWRAM_SPXN_MATCH_CODE_ON_ADDR 0x5bfbu
#define NETCHESSZX_LOWRAM_SPXN_LINK_END \
    (NETCHESSZX_LOWRAM_SPXN_MATCH_CODE_ON_ADDR + 1u)
/* Spectranext CX1.2 availability flag (0x5BFC: 1 = CX1.2 active, 0 = CX1.0
   fallback; read by Setup CORE and MENU_LOGIC status banner) and Direct HTTPS
   RAM-staging flag (0x5BFD: 1 = redirect slot-0 OVL/NET opens to /SNXOVL.TMP
   and /SNXNET.TMP; persists across mid-game CX1.0 fallback so lazy OVL
   restoration still reads /SNXOVL.TMP). */
#define NETCHESSZX_LOWRAM_SPXN_NET_AVAIL_ADDR 0x5bfcu
#define NETCHESSZX_LOWRAM_SPXN_DIRECT_STAGED_ADDR 0x5bfdu
#define NETCHESSZX_LOWRAM_SPXN_NET_AVAIL_END \
    (NETCHESSZX_LOWRAM_SPXN_DIRECT_STAGED_ADDR + 1u)
#ifdef NETCHESSZX_NEXT_BANKING
#define NETCHESSZX_LOWRAM_XFS_DIR_SCRATCH_ADDR 0x3b78u
#else
#define NETCHESSZX_LOWRAM_XFS_DIR_SCRATCH_ADDR 0x662bu
#endif
#define NETCHESSZX_LOWRAM_XFS_DIR_SCRATCH_SIZE 0x100u
#define NETCHESSZX_LOWRAM_XFS_DIR_SCRATCH_END \
    (NETCHESSZX_LOWRAM_XFS_DIR_SCRATCH_ADDR + \
     NETCHESSZX_LOWRAM_XFS_DIR_SCRATCH_SIZE)
#define NETCHESSZX_LOWRAM_MOVE_LOG_ADDR 0x5cb6
#define NETCHESSZX_LOWRAM_MOVE_LOG_SIZE 0xe0
#define NETCHESSZX_LOWRAM_CHAT_LOG_ADDR 0x5d96
#define NETCHESSZX_LOWRAM_CHAT_LOG_SIZE 0xfc
#define NETCHESSZX_LOWRAM_CLOCK_SAVE_ADDR 0x5e92
#define NETCHESSZX_LOWRAM_CLOCK_SAVE_SIZE 0x08
#define NETCHESSZX_LOWRAM_GAME_TIMER_SAVE_ADDR 0x5e9a
#define NETCHESSZX_LOWRAM_GAME_TIMER_SAVE_SIZE 0x18
#define NETCHESSZX_LOWRAM_LOCAL_INPUT_ADDR 0x5eb2
#define NETCHESSZX_LOWRAM_LOCAL_INPUT_SIZE 0x2b
#define NETCHESSZX_LOWRAM_INPUT_HISTORY_ADDR 0x5edd
#define NETCHESSZX_LOWRAM_INPUT_HISTORY_SIZE 0x40
/* The status-line notice text (NETCHESSZX_NOTICE_TEXT_SIZE, gui.c) fills the
   bytes between input history and the status buffer. */
#define NETCHESSZX_LOWRAM_NOTICE_TEXT_ADDR 0x5f1du
#define NETCHESSZX_LOWRAM_NOTICE_TEXT_SIZE 29u
#define NETCHESSZX_LOWRAM_NOTICE_TEXT_END \
    (NETCHESSZX_LOWRAM_NOTICE_TEXT_ADDR + NETCHESSZX_LOWRAM_NOTICE_TEXT_SIZE)
/* Player identity: the local "MNAME <name>" advisory line (17 bytes; CONFIG
   loads the name, Setup rebuilds the prefix) and the peer's accepted name
   (11 bytes, cleared with the peer). Classic and Spectranext use the slack
   between the MQTT stream (0x64fa + 223) and the MQTT packet/ABOUT work;
   Next follows the timer-roll arena in its permanent MMU1 page. Neither
   survives power-off; neither costs resident BSS. check_lowmem_layout.py
   proves the linked neighbours on every build. */
#ifdef NETCHESSZX_NEXT_BANKING
#define NETCHESSZX_LOWRAM_PLAYER_NAME_LINE_ADDR 0x3f2au
#else
#define NETCHESSZX_LOWRAM_PLAYER_NAME_LINE_ADDR 0x65d9u
#endif
#define NETCHESSZX_LOWRAM_PLAYER_NAME_LINE_SIZE 17u
#define NETCHESSZX_LOWRAM_PEER_NAME_ADDR \
    (NETCHESSZX_LOWRAM_PLAYER_NAME_LINE_ADDR + \
     NETCHESSZX_LOWRAM_PLAYER_NAME_LINE_SIZE)
#define NETCHESSZX_LOWRAM_PEER_NAME_SIZE 11u
#define NETCHESSZX_LOWRAM_PEER_NAME_END \
    (NETCHESSZX_LOWRAM_PEER_NAME_ADDR + NETCHESSZX_LOWRAM_PEER_NAME_SIZE)
/* Turn timing (19 bytes) and its single-turn undo (9 bytes). */
#define NETCHESSZX_LOWRAM_TURN_STATS_ADDR NETCHESSZX_LOWRAM_PEER_NAME_END
#define NETCHESSZX_LOWRAM_TURN_STATS_SIZE 28u
#define NETCHESSZX_LOWRAM_TURN_STATS_END \
    (NETCHESSZX_LOWRAM_TURN_STATS_ADDR + NETCHESSZX_LOWRAM_TURN_STATS_SIZE)
/* Fixed game-owned statistics slot. On Classic this ends at the transient
   MQTT/ABOUT buffer, 0x6616. */
#define NETCHESSZX_LOWRAM_GAME_STATS_SLOT_ADDR NETCHESSZX_LOWRAM_TURN_STATS_END
#define NETCHESSZX_LOWRAM_GAME_STATS_SLOT_SIZE 5u
#define NETCHESSZX_LOWRAM_GAME_STATS_SLOT_END \
    (NETCHESSZX_LOWRAM_GAME_STATS_SLOT_ADDR + NETCHESSZX_LOWRAM_GAME_STATS_SLOT_SIZE)
#ifdef NETCHESSZX_NEXT_BANKING
/* 64 presentation chars + 64 mark flags mirrored into the 3D kernel. */
#define NETCHESSZX_NEXT_3D_CACHE_ADDR 0x3f67u
#define NETCHESSZX_NEXT_3D_CACHE_SIZE 128u
#define NETCHESSZX_NEXT_3D_CACHE_END \
    (NETCHESSZX_NEXT_3D_CACHE_ADDR + NETCHESSZX_NEXT_3D_CACHE_SIZE)
#if NETCHESSZX_NEXT_3D_CACHE_ADDR != NETCHESSZX_LOWRAM_GAME_STATS_SLOT_END
#error "Next 3D cache must follow the game stats slot"
#endif
#endif
#define NETCHESSZX_LOWRAM_STATUS_ADDR 0x5f3a
#define NETCHESSZX_LOWRAM_STATUS_SIZE 0x26
#define NETCHESSZX_LOWRAM_STATUS_TEXT_END 0x5f5f
#define NETCHESSZX_LOWRAM_LAST_IP_ADDR NETCHESSZX_LOWRAM_STATUS_ADDR
/* Bytes 0..16 hold the NUL-terminated IPv4 text; byte 17 is the transient
   Next hard-reset budget shared by one connection attempt. */
#define NETCHESSZX_LOWRAM_LAST_IP_SIZE 18u
#define NETCHESSZX_LOWRAM_MQTT_PRESENCE_ADDR \
    (NETCHESSZX_LOWRAM_LAST_IP_ADDR + NETCHESSZX_LOWRAM_LAST_IP_SIZE)
#define NETCHESSZX_LOWRAM_MQTT_PRESENCE_SIZE 16u
/* Game-owned fixed slots, identical on every target. The core reserves
   their address and size; spectrum/game_lowram.h (included at the end) lays
   the selected game's bytes out inside them. No core address depends on
   that layout. */
#define NETCHESSZX_LOWRAM_GAME_STATE_ADDR 0x5f60
#define NETCHESSZX_LOWRAM_GAME_STATE_SIZE 128u
#define NETCHESSZX_LOWRAM_OVERLAY_CONTEXT_ADDR 0x5fe0
#define NETCHESSZX_LOWRAM_OVERLAY_CONTEXT_SIZE 8u
#define NETCHESSZX_LOWRAM_GAME_VIEW_ADDR 0x5ff0
#define NETCHESSZX_LOWRAM_GAME_VIEW_SIZE 8u
#define NETCHESSZX_LOWRAM_GUI_STATE_ADDR 0x5ff8u
#define NETCHESSZX_LOWRAM_NOTICE_TICKS_ADDR \
    NETCHESSZX_LOWRAM_GUI_STATE_ADDR
#define NETCHESSZX_LOWRAM_NOTICE_ERROR_ADDR \
    (NETCHESSZX_LOWRAM_NOTICE_TICKS_ADDR + 1u)
#define NETCHESSZX_LOWRAM_NOTICE_SUCCESS_ADDR \
    (NETCHESSZX_LOWRAM_NOTICE_ERROR_ADDR + 1u)
#define NETCHESSZX_LOWRAM_LAST_PLY_SEEN_ADDR \
    (NETCHESSZX_LOWRAM_NOTICE_SUCCESS_ADDR + 1u)
#define NETCHESSZX_LOWRAM_MOVE_LINE_COUNT_ADDR \
    (NETCHESSZX_LOWRAM_LAST_PLY_SEEN_ADDR + 2u)
#define NETCHESSZX_LOWRAM_CHAT_LINE_COUNT_ADDR \
    (NETCHESSZX_LOWRAM_MOVE_LINE_COUNT_ADDR + 1u)
#define NETCHESSZX_LOWRAM_GUI_STATE_END \
    (NETCHESSZX_LOWRAM_CHAT_LINE_COUNT_ADDR + 1u)

/* Shared only by the currently loaded overlay. ABOUT input and Next sprite
   staging reuse adjacent/overlapping bytes outside overlay-call lifetime;
   no overlay may retain this pointer after returning to resident code. */
#ifdef NETCHESSZX_NEXT_BANKING
#define NETCHESSZX_NEXT_OVERLAY_SCRATCH_ADDR 0x3c78u
#define NETCHESSZX_LOWRAM_OVERLAY_SCRATCH_ADDR \
    NETCHESSZX_NEXT_OVERLAY_SCRATCH_ADDR
#else
#define NETCHESSZX_LOWRAM_OVERLAY_SCRATCH_ADDR 0x672bu
#endif
#define NETCHESSZX_LOWRAM_OVERLAY_SCRATCH_SIZE 160u
#define NETCHESSZX_LOWRAM_OVERLAY_SCRATCH_END \
    (NETCHESSZX_LOWRAM_OVERLAY_SCRATCH_ADDR + \
     NETCHESSZX_LOWRAM_OVERLAY_SCRATCH_SIZE)

/* Nibble-blit state, a persistent 5-byte menu-label cache and one 8-byte
   strip. Classic/Spectranext reuse ABOUT's dead post-load tail; Next follows
   its transient 512-byte palette stage. */
#ifdef NETCHESSZX_NEXT_BANKING
#define NETCHESSZX_LOWRAM_TIMER_ROLL_ADDR 0x3f18u
#else
#define NETCHESSZX_LOWRAM_TIMER_ROLL_ADDR 0x67cbu
#endif
#define NETCHESSZX_LOWRAM_TIMER_ROLL_SIZE 18u
#define NETCHESSZX_LOWRAM_TIMER_ROLL_END \
    (NETCHESSZX_LOWRAM_TIMER_ROLL_ADDR + NETCHESSZX_LOWRAM_TIMER_ROLL_SIZE)

/* Independent roll phases, the 16-bit hardware-frame anchor, TURN fractional
   origin and the three-byte top-menu state fill the pre-hints gap. */
#define NETCHESSZX_LOWRAM_TIMER_ROLL_STATE_ADDR 0x5fe8u
#define NETCHESSZX_LOWRAM_TIMER_ROLL_STATE_SIZE 8u
#define NETCHESSZX_LOWRAM_TIMER_ROLL_STATE_END \
    (NETCHESSZX_LOWRAM_TIMER_ROLL_STATE_ADDR + \
     NETCHESSZX_LOWRAM_TIMER_ROLL_STATE_SIZE)
#define NETCHESSZX_LOWRAM_TIME_LAST_FRAME_ADDR 0x5feau
#define NETCHESSZX_LOWRAM_TIME_MOVE_PHASE_ADDR 0x5fecu
#define NETCHESSZX_LOWRAM_MENU_VISIBLE_ADDR 0x5fedu
#define NETCHESSZX_LOWRAM_MENU_FOCUS_ADDR 0x5feeu
#define NETCHESSZX_LOWRAM_MENU_ITEM_ADDR 0x5fefu

/* DIRECT reuses the inactive MQTT stream.  Two bytes retain the unread
   suffix position; the following 160 bytes stage one cartridge recv. */
#define NETCHESSZX_LOWRAM_SPXN_DIRECT_PENDING_CURSOR_ADDR 0x652bu
#define NETCHESSZX_LOWRAM_SPXN_DIRECT_PENDING_LENGTH_ADDR 0x652cu
#define NETCHESSZX_LOWRAM_SPXN_DIRECT_PENDING_DATA_ADDR 0x652du

/* Cold-boot SHATRANJ.OVL staging (0x6820..0x6c9f) and the code that only the
   boot runs (0x6ca0.., overlay_loader.asm). Dead after
   _spectrum_assets_load; DIRECT's guest picker reuses its head for peer
   identities outside Page B and the Z80 stack, and app_workspace takes its
   tail out of the resident BSS, with the VIEW 3D presentation cache
   (asm/spectrum/board3d_ula.inc, c3d_cache) below it. Setup's workspace and
   the cache stay live under the picker, so neither may overlap it. A review
   runs its controller there (study_ovl.c). Z80 code reads the address: no
   suffix. */
#define NETCHESSZX_LOWRAM_SPXN_OVERLAY_STAGE_ADDR 0x6820
#define NETCHESSZX_LOWRAM_SPXN_OVERLAY_STAGE_SIZE 1502u
/* One read of the load; its length word and the boot code follow. */
#define NETCHESSZX_LOWRAM_SPXN_LOAD_CHUNK_SIZE 1150u
/* bss_compiler, between the first 1 KB of the stage and
   the CPU game's variables at 0x6cf0 (computer_spxn.inc). */
#define NETCHESSZX_LOWRAM_SPXN_BSS_ADDR 0x6c21u
#define NETCHESSZX_LOWRAM_SPXN_BSS_LIMIT 207u
#define NETCHESSZX_LOWRAM_SPXN_APP_WORKSPACE_SIZE 67u
#define NETCHESSZX_LOWRAM_SPXN_APP_WORKSPACE_ADDR \
    (NETCHESSZX_LOWRAM_SPXN_OVERLAY_STAGE_ADDR + \
     NETCHESSZX_LOWRAM_SPXN_OVERLAY_STAGE_SIZE - \
     NETCHESSZX_LOWRAM_SPXN_APP_WORKSPACE_SIZE)
#define NETCHESSZX_LOWRAM_SPXN_C3D_CACHE_SIZE 129u
#define NETCHESSZX_LOWRAM_SPXN_C3D_CACHE_ADDR \
    (NETCHESSZX_LOWRAM_SPXN_APP_WORKSPACE_ADDR - \
     NETCHESSZX_LOWRAM_SPXN_C3D_CACHE_SIZE)
/* The STJ2 INFO pair (asm/spectrum/journal.asm) sits below the cache;
   main zeroes both with app_workspace once the load is done. */
#define NETCHESSZX_LOWRAM_SPXN_STJ_INFO_SIZE 65u
#define NETCHESSZX_LOWRAM_SPXN_STJ_INFO_ADDR \
    (NETCHESSZX_LOWRAM_SPXN_C3D_CACHE_ADDR - \
     NETCHESSZX_LOWRAM_SPXN_STJ_INFO_SIZE)

#define NETCHESSZX_LOWRAM_MOVE_LOG_END \
    (NETCHESSZX_LOWRAM_MOVE_LOG_ADDR + NETCHESSZX_LOWRAM_MOVE_LOG_SIZE)
#define NETCHESSZX_LOWRAM_CHAT_LOG_END \
    (NETCHESSZX_LOWRAM_CHAT_LOG_ADDR + NETCHESSZX_LOWRAM_CHAT_LOG_SIZE)
#define NETCHESSZX_LOWRAM_CLOCK_SAVE_END \
    (NETCHESSZX_LOWRAM_CLOCK_SAVE_ADDR + NETCHESSZX_LOWRAM_CLOCK_SAVE_SIZE)
#define NETCHESSZX_LOWRAM_GAME_TIMER_SAVE_END \
    (NETCHESSZX_LOWRAM_GAME_TIMER_SAVE_ADDR + \
     NETCHESSZX_LOWRAM_GAME_TIMER_SAVE_SIZE)
#define NETCHESSZX_LOWRAM_LOCAL_INPUT_END \
    (NETCHESSZX_LOWRAM_LOCAL_INPUT_ADDR + NETCHESSZX_LOWRAM_LOCAL_INPUT_SIZE)
#define NETCHESSZX_LOWRAM_INPUT_HISTORY_END \
    (NETCHESSZX_LOWRAM_INPUT_HISTORY_ADDR + NETCHESSZX_LOWRAM_INPUT_HISTORY_SIZE)
#define NETCHESSZX_LOWRAM_STATUS_END \
    (NETCHESSZX_LOWRAM_STATUS_ADDR + NETCHESSZX_LOWRAM_STATUS_SIZE)
#define NETCHESSZX_LOWRAM_LAST_IP_END \
    (NETCHESSZX_LOWRAM_LAST_IP_ADDR + NETCHESSZX_LOWRAM_LAST_IP_SIZE)
#define NETCHESSZX_LOWRAM_MQTT_PRESENCE_END \
    (NETCHESSZX_LOWRAM_MQTT_PRESENCE_ADDR + \
     NETCHESSZX_LOWRAM_MQTT_PRESENCE_SIZE)
#define NETCHESSZX_LOWRAM_GAME_STATE_END \
    (NETCHESSZX_LOWRAM_GAME_STATE_ADDR + NETCHESSZX_LOWRAM_GAME_STATE_SIZE)
#define NETCHESSZX_LOWRAM_OVERLAY_CONTEXT_END \
    (NETCHESSZX_LOWRAM_OVERLAY_CONTEXT_ADDR + NETCHESSZX_LOWRAM_OVERLAY_CONTEXT_SIZE)
#define NETCHESSZX_LOWRAM_GAME_VIEW_END \
    (NETCHESSZX_LOWRAM_GAME_VIEW_ADDR + NETCHESSZX_LOWRAM_GAME_VIEW_SIZE)

#if NETCHESSZX_LOWRAM_UART_RING_ACTIVE && \
    (NETCHESSZX_LOWRAM_UART_RING_ADDR + NETCHESSZX_LOWRAM_UART_RING_SIZE) > 0x5c00
#error "low-RAM UART ring overlaps ROM sysvars"
#endif
#if NETCHESSZX_LOWRAM_XFS_STATE_END > 0x5c00u
#error "low-RAM XFS state overlaps ROM sysvars"
#endif
#if NETCHESSZX_LOWRAM_SPXN_BSS_USER_ADDR + \
    NETCHESSZX_LOWRAM_SPXN_BSS_USER_LIMIT > \
    NETCHESSZX_LOWRAM_XFS_STATE_ADDR
#error "low-RAM Spectranext bss_user reservation overlaps XFS state"
#endif
#if NETCHESSZX_LOWRAM_SPXN_NET_STATE_ADDR != \
    NETCHESSZX_LOWRAM_XFS_STATE_END
#error "low-RAM Spectranext state must follow XFS state"
#endif
#if NETCHESSZX_LOWRAM_SPXN_NET_STATE_END > 0x5c00u
#error "low-RAM Spectranext state overlaps ROM sysvars"
#endif
#if NETCHESSZX_LOWRAM_SPXN_LINK_MATCH_ADDR < \
    NETCHESSZX_LOWRAM_SPXN_NET_STATE_END || \
    NETCHESSZX_LOWRAM_SPXN_MATCH_PHASE_ADDR != \
    (NETCHESSZX_LOWRAM_SPXN_LINK_MATCH_OK_ADDR + 1u) || \
    NETCHESSZX_LOWRAM_SPXN_MATCH_TICKS_ADDR != \
    (NETCHESSZX_LOWRAM_SPXN_MATCH_PHASE_ADDR + 1u) || \
    NETCHESSZX_LOWRAM_SPXN_MATCH_SOCKET_ADDR != \
    (NETCHESSZX_LOWRAM_SPXN_MATCH_TICKS_ADDR + 1u) || \
    NETCHESSZX_LOWRAM_SPXN_MATCH_SAVED_NAME_ADDR != \
    (NETCHESSZX_LOWRAM_SPXN_MATCH_SOCKET_ADDR + 1u) || \
    NETCHESSZX_LOWRAM_SPXN_LINK_END > 0x5c00u
#error "low-RAM Spectranext MATCH link state must follow the transport state"
#endif
#if NETCHESSZX_LOWRAM_SPXN_NET_AVAIL_ADDR < NETCHESSZX_LOWRAM_SPXN_LINK_END || \
    NETCHESSZX_LOWRAM_SPXN_NET_AVAIL_END > 0x5c00u
#error "low-RAM Spectranext CX1.2 availability flag out of range"
#endif
#if NETCHESSZX_LOWRAM_XFS_DIR_SCRATCH_END != \
    NETCHESSZX_LOWRAM_OVERLAY_SCRATCH_ADDR
#error "low-RAM XFS scratch must end at overlay scratch"
#endif
#if (NETCHESSZX_LOWRAM_XFS_STATE_ADDR < \
     NETCHESSZX_LOWRAM_XFS_DIR_SCRATCH_END) && \
    (NETCHESSZX_LOWRAM_XFS_DIR_SCRATCH_ADDR < \
     NETCHESSZX_LOWRAM_XFS_STATE_END)
#error "low-RAM XFS state overlaps directory scratch"
#endif
#if NETCHESSZX_LOWRAM_MOVE_LOG_END > NETCHESSZX_LOWRAM_CHAT_LOG_ADDR
#error "low-RAM move log overlaps chat log"
#endif
#if NETCHESSZX_LOWRAM_CHAT_LOG_END != NETCHESSZX_LOWRAM_CLOCK_SAVE_ADDR
#error "low-RAM chat log must end at clock save"
#endif
#if NETCHESSZX_LOWRAM_CLOCK_SAVE_END != NETCHESSZX_LOWRAM_GAME_TIMER_SAVE_ADDR
#error "low-RAM clock save must end at game timer save"
#endif
#if NETCHESSZX_LOWRAM_GAME_TIMER_SAVE_END != NETCHESSZX_LOWRAM_LOCAL_INPUT_ADDR
#error "low-RAM game timer save must end at local input"
#endif
#if NETCHESSZX_LOWRAM_LOCAL_INPUT_END > NETCHESSZX_LOWRAM_STATUS_ADDR
#error "low-RAM local input overlaps status buffer"
#endif
#if NETCHESSZX_LOWRAM_LOCAL_INPUT_END != NETCHESSZX_LOWRAM_INPUT_HISTORY_ADDR
#error "low-RAM input history must follow local input"
#endif
#if NETCHESSZX_LOWRAM_INPUT_HISTORY_END > NETCHESSZX_LOWRAM_STATUS_ADDR
#error "low-RAM input history overlaps status buffer"
#endif
#if NETCHESSZX_LOWRAM_INPUT_HISTORY_END != NETCHESSZX_LOWRAM_NOTICE_TEXT_ADDR
#error "low-RAM notice text must follow input history"
#endif
#if NETCHESSZX_LOWRAM_NOTICE_TEXT_END != NETCHESSZX_LOWRAM_STATUS_ADDR
#error "low-RAM notice text must end at the status buffer"
#endif
#ifdef NETCHESSZX_NEXT_BANKING
#if NETCHESSZX_LOWRAM_PLAYER_NAME_LINE_ADDR != NETCHESSZX_LOWRAM_TIMER_ROLL_END
#error "Next player identity must follow the timer-roll arena"
#endif
#if NETCHESSZX_LOWRAM_PEER_NAME_END > 0x4000u
#error "Next player identity exceeds the permanent low-RAM page"
#endif
#else
#if NETCHESSZX_LOWRAM_PEER_NAME_END > NETCHESSZX_LOWRAM_OVERLAY_SCRATCH_ADDR
#error "player identity overlaps overlay scratch"
#endif
#endif
#if NETCHESSZX_LOWRAM_STATUS_TEXT_END + 1 != NETCHESSZX_LOWRAM_STATUS_END
#error "low-RAM status text end must be final status byte"
#endif
#if NETCHESSZX_LOWRAM_LAST_IP_END != NETCHESSZX_LOWRAM_MQTT_PRESENCE_ADDR
#error "low-RAM last-ip must end at MQTT presence scratch"
#endif
#if NETCHESSZX_LOWRAM_MQTT_PRESENCE_END > NETCHESSZX_LOWRAM_STATUS_END
#error "low-RAM network status scratch exceeds status buffer"
#endif
#if NETCHESSZX_LOWRAM_STATUS_END != NETCHESSZX_LOWRAM_GAME_STATE_ADDR
#error "low-RAM status buffer must end at the game state slot"
#endif
#if NETCHESSZX_LOWRAM_GAME_STATE_END != NETCHESSZX_LOWRAM_OVERLAY_CONTEXT_ADDR
#error "low-RAM game state slot must end at overlay context"
#endif
#if NETCHESSZX_LOWRAM_OVERLAY_CONTEXT_END > NETCHESSZX_LOWRAM_GAME_VIEW_ADDR
#error "low-RAM overlay context overlaps the game view slot"
#endif
#if NETCHESSZX_LOWRAM_OVERLAY_CONTEXT_END != \
    NETCHESSZX_LOWRAM_TIMER_ROLL_STATE_ADDR
#error "timer roll state must follow the overlay context"
#endif
#if NETCHESSZX_LOWRAM_TIMER_ROLL_STATE_END > NETCHESSZX_LOWRAM_GAME_VIEW_ADDR
#error "timer roll state overlaps the game view slot"
#endif
#if NETCHESSZX_LOWRAM_TIME_MOVE_PHASE_ADDR + 1 != \
    NETCHESSZX_LOWRAM_MENU_VISIBLE_ADDR
#error "top-menu state must follow the TURN phase"
#endif
#if NETCHESSZX_LOWRAM_MENU_VISIBLE_ADDR + 1 != \
    NETCHESSZX_LOWRAM_MENU_FOCUS_ADDR || \
    NETCHESSZX_LOWRAM_MENU_FOCUS_ADDR + 1 != \
    NETCHESSZX_LOWRAM_MENU_ITEM_ADDR || \
    NETCHESSZX_LOWRAM_MENU_ITEM_ADDR + 1 != \
    NETCHESSZX_LOWRAM_GAME_VIEW_ADDR
#error "top-menu state must fill the fixed low-RAM gap"
#endif
#if NETCHESSZX_LOWRAM_GAME_VIEW_END != NETCHESSZX_LOWRAM_GUI_STATE_ADDR
#error "low-RAM GUI state must follow the game view slot"
#endif
#if NETCHESSZX_LOWRAM_GUI_STATE_END != 0x5fffu
#error "low-RAM GUI state must end at reserved-page limit"
#endif
#ifdef NETCHESSZX_NEXT_BANKING
#define NETCHESSZX_LOWRAM_OVERLAY_SCRATCH_LIMIT 0x3d18u
#else
#define NETCHESSZX_LOWRAM_OVERLAY_SCRATCH_LIMIT 0x6800u
#endif
#if NETCHESSZX_LOWRAM_OVERLAY_SCRATCH_END > \
    NETCHESSZX_LOWRAM_OVERLAY_SCRATCH_LIMIT
#error "overlay-only scratch overlaps overlay code slot"
#endif
#ifdef NETCHESSZX_NEXT_BANKING
#if NETCHESSZX_LOWRAM_TIMER_ROLL_END > 0x4000u
#error "timer roll arena exceeds the permanent low-RAM page"
#endif
#if NETCHESSZX_NEXT_3D_CACHE_END > 0x4000u
#error "Next 3D cache exceeds the permanent low-RAM page"
#endif
#else
#if NETCHESSZX_LOWRAM_TIMER_ROLL_ADDR != \
    NETCHESSZX_LOWRAM_OVERLAY_SCRATCH_END
#error "timer roll arena must follow overlay scratch"
#endif
#if NETCHESSZX_LOWRAM_TIMER_ROLL_END > 0x6800u
#error "timer roll arena overlaps the Classic overlay slot"
#endif
#endif

#include "spectrum/game_lowram.h"

#endif
