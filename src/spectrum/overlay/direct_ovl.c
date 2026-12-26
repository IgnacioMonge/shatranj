#include "spectrum/overlay/overlay_api.h"
#include "spectrum/transport/mqtt_min.h"
#include "spectrum/transport/net.h"
#include "spectrum/config/session.h"
#include "spectrum/lowram_map.h"
#include "spectrum/platform/text.h"
#include "spectrum/transport/next_flow.h"

/* Passive ESP-AT receive is the shipped default on Classic and Next. The
   active receiver remains a test reference (DIRECT_PASSIVE_RX=0). */
#ifndef DIRECT_PASSIVE_RX
#define DIRECT_PASSIVE_RX 1
#endif

/* RX byte kernels run in ASM on the target; host builds keep the C. A test
   may predefine 0 to compile the C reference for the Z80 vector. */
#ifndef DIRECT_ASM_KERNELS
#if defined(NETCHESSZX_SDCC_IY) && !defined(NETCHESSZX_HOST_TEST)
#define DIRECT_ASM_KERNELS 1
#else
#define DIRECT_ASM_KERNELS 0
#endif
#endif
#if DIRECT_ASM_KERNELS
/* The inline ASM hardcodes these literals (C macros carry a u suffix). */
typedef char direct_asm_kernel_contract[
    SPECTRUM_NET_DIRECT_RX_QUEUE_COUNT == 3 && SPECTRUM_NET_PAYLOAD_MAX == 48 &&
    SPECTRUM_MQTT_RUNTIME_ASSETS_END ==
#ifdef NETCHESSZX_NEXT_BANKING
        0x39f9
#else
        0x64fa
#endif
        ? 1 : -1];
#endif

#ifdef NETCHESSZX_SPECTRANEXT

#ifndef NETCHESSZX_HOST_TEST
#include "spxn.h"
#include "spxn_stream.h"
#include "spxmatch.h"
#include "spxinfo.h"
#endif

/* Two overlays share this section: DIRECT (-DDIRECT_OVL_DATA) keeps the data
   phase (read, send, close) that play keeps cached, LINK (-DDIRECT_OVL_LINK)
   sets the link up (listen, connect, accept, MATCH lobby and picker). Host
   builds compile both parts into one unit. */
#ifdef DIRECT_OVL_LINK
#define DIRECT_OVL_HAS_DATA 0
#else
#define DIRECT_OVL_HAS_DATA 1
#endif
#ifdef DIRECT_OVL_DATA
#define DIRECT_OVL_HAS_LINK 0
#else
#define DIRECT_OVL_HAS_LINK 1
#endif
/* A part checked alone leaves the other part's host stand-ins unused. */
#define DIRECT_HOST_VAR __attribute__((unused)) static

#define WAIT_LONG 2000u
#define DIRECT_KEY_CANCEL 0x8au
#define DIRECT_REARM_FRAMES 50u
#define DIRECT_LISTENER_ACTIVE 0xffu
#define DIRECT_LISTENER_RETRY 0xfeu
#define DIRECT_CTX_PTR_LO 0u
#define DIRECT_CTX_PTR_HI 1u
#define DIRECT_CTX_PAYLOAD_CAP 2u

extern char direct_rx_payload[];
extern char direct_rx_payload2[];
extern uint8_t active_link;
extern uint8_t direct_rx_count;
extern uint8_t direct_rx_head;
extern uint8_t direct_rx_payload_len;
extern uint8_t direct_rx_discard;
extern uint8_t direct_link_closed;
extern void net_wait_frame(void);

#ifdef NETCHESSZX_HOST_TEST
DIRECT_HOST_VAR char spxn_direct_spill[SPECTRUM_NET_PAYLOAD_MAX + 1u];
extern uint8_t spxn_direct_pending_cursor;
extern uint8_t spxn_direct_pending_length;
extern uint8_t spxn_direct_pending_scratch[];
char *direct_host_test_ptr;
#define SPXN_DIRECT_SPILL spxn_direct_spill
#define SPXN_DIRECT_PENDING_CURSOR spxn_direct_pending_cursor
#define SPXN_DIRECT_PENDING_LENGTH spxn_direct_pending_length
#define SPXN_DIRECT_SCRATCH spxn_direct_pending_scratch
#define direct_ctx_ptr(ctx) ((void)(ctx), direct_host_test_ptr)
#else
#define SPXN_DIRECT_SPILL ((char *)SPECTRUM_MQTT_RUNTIME_ASSETS_END)
#define SPXN_DIRECT_SPILL_END \
    (SPECTRUM_MQTT_RUNTIME_ASSETS_END + SPECTRUM_NET_PAYLOAD_MAX + 1u)
#if SPXN_DIRECT_SPILL_END != \
    NETCHESSZX_LOWRAM_SPXN_DIRECT_PENDING_CURSOR_ADDR
#error "DIRECT pending cursor no longer follows spill"
#endif
#if NETCHESSZX_LOWRAM_SPXN_DIRECT_PENDING_DATA_ADDR != \
    (NETCHESSZX_LOWRAM_SPXN_DIRECT_PENDING_LENGTH_ADDR + 1u)
#error "DIRECT pending data no longer follows pending state"
#endif
/* The staged recv reuses the inactive MQTT stream, which the player identity
   follows (and net.c keeps the identity below the MQTT packet scratch). */
#if (NETCHESSZX_LOWRAM_SPXN_DIRECT_PENDING_DATA_ADDR + \
     SPECTRUM_MQTT_PACKET_MAX) > \
    NETCHESSZX_LOWRAM_PLAYER_NAME_LINE_ADDR
#error "DIRECT pending data overlaps the player identity"
#endif
#define SPXN_DIRECT_PENDING_CURSOR \
    (*(uint8_t *)NETCHESSZX_LOWRAM_SPXN_DIRECT_PENDING_CURSOR_ADDR)
#define SPXN_DIRECT_PENDING_LENGTH \
    (*(uint8_t *)NETCHESSZX_LOWRAM_SPXN_DIRECT_PENDING_LENGTH_ADDR)
#define SPXN_DIRECT_SCRATCH \
    ((uint8_t *)NETCHESSZX_LOWRAM_SPXN_DIRECT_PENDING_DATA_ADDR)
#define direct_ctx_ptr(ctx) \
    ((char *)((uint16_t)(ctx)[DIRECT_CTX_PTR_LO] | \
              ((uint16_t)(ctx)[DIRECT_CTX_PTR_HI] << 8)))
#endif

#if DIRECT_OVL_HAS_DATA
#if DIRECT_ASM_KERNELS
typedef char spxn_direct_asm_contract[
    NETCHESSZX_LOWRAM_SPXN_DIRECT_PENDING_CURSOR_ADDR == 0x652b &&
    NETCHESSZX_LOWRAM_SPXN_DIRECT_PENDING_LENGTH_ADDR == 0x652c &&
    NETCHESSZX_LOWRAM_SPXN_DIRECT_PENDING_DATA_ADDR == 0x652d ? 1 : -1];

/* L = slot, returns HL. sxs_tail returns the tail slot payload. Both change
   only A, HL and flags: the feed keeps its byte and length in DE. */
static char *spxn_direct_slot_ovl(uint8_t slot) __z88dk_fastcall __naked
{
    (void)slot;
#asm
    ld a,l
    jr sxs_select
sxs_tail:
    ld a,(_direct_rx_head)
    ld hl,_direct_rx_count
    add a,(hl)
    cp 3
    jr c,sxs_select
    sub 3
sxs_select:
    ld hl,_direct_rx_payload
    or a
    ret z
    ld hl,_direct_rx_payload2
    dec a
    ret z
    ld hl,0x64fa
    ret
#endasm
}

/* Stack: cursor at SP+2, length at SP+3. The C feed is the local sxd_feed.
   The loop feeds a byte only while the queue has room, so the count < 3
   tests of the C feed always hold there and are not repeated. */
static void spxn_direct_drain_scratch_ovl(uint8_t cursor,
                                          uint8_t length) __naked
{
    (void)cursor;
    (void)length;
#asm
    pop hl
    pop bc
    push bc
    push hl
    inc b
    dec b
    jr z,sxd_done
sxd_loop:
    ld a,(_direct_rx_count)
    cp 3
    jr nc,sxd_store
    ld hl,0x652d
    ld e,c
    ld d,0
    add hl,de
    ld a,(hl)
    call sxd_feed
    inc c
    djnz sxd_loop
sxd_done:
    ld c,b
sxd_store:
    ld (0x652b),bc
    ret
sxd_feed:
    cp 13
    ret z
    ld hl,_direct_rx_discard
    cp 10
    jr nz,sxd_not_lf
    ld a,(hl)
    ld (hl),0
    or a
    jr nz,sxd_clear_len
    ld a,(_direct_rx_payload_len)
    or a
    ret z
    ld e,a
    call sxs_tail
    ld d,0
    add hl,de
    ld (hl),d
    ld hl,_direct_rx_count
    inc (hl)
sxd_clear_len:
    xor a
    ld (_direct_rx_payload_len),a
    ret
sxd_not_lf:
    or a
    jr nz,sxd_byte
    ld (hl),1
    jr sxd_clear_len
sxd_byte:
    ld d,a
    ld a,(hl)
    or a
    jr nz,sxd_discard
    ld a,(_direct_rx_payload_len)
    cp 47
    jr nc,sxd_discard
    ld e,a
    inc a
    ld (_direct_rx_payload_len),a
    call sxs_tail
    ld a,d
    ld d,0
    add hl,de
    ld (hl),a
    ret
sxd_discard:
    ld (hl),1
    ret
#endasm
}
#else
static char *spxn_direct_slot_ovl(uint8_t slot)
{
    if (slot == 0u) {
        return direct_rx_payload;
    }
    if (slot == 1u) {
        return direct_rx_payload2;
    }
    return SPXN_DIRECT_SPILL;
}

static uint8_t spxn_direct_tail_ovl(void)
{
    uint8_t slot = (uint8_t)(direct_rx_head + direct_rx_count);

    if (slot >= SPECTRUM_NET_DIRECT_RX_QUEUE_COUNT) {
        slot = (uint8_t)(slot - SPECTRUM_NET_DIRECT_RX_QUEUE_COUNT);
    }
    return slot;
}

static void spxn_direct_feed_ovl(uint8_t c)
{
    char *slot;

    if (c == '\r') {
        return;
    }
    if (c == '\n') {
        if (!direct_rx_discard && direct_rx_payload_len != 0u &&
            direct_rx_count < SPECTRUM_NET_DIRECT_RX_QUEUE_COUNT) {
            slot = spxn_direct_slot_ovl(spxn_direct_tail_ovl());
            slot[direct_rx_payload_len] = '\0';
            direct_rx_payload_len = 0u;
            ++direct_rx_count;
        } else {
            direct_rx_payload_len = 0u;
        }
        direct_rx_discard = 0u;
        return;
    }
    if (c == 0u) {
        direct_rx_payload_len = 0u;
        direct_rx_discard = 1u;
        return;
    }
    if (direct_rx_discard ||
        direct_rx_count >= SPECTRUM_NET_DIRECT_RX_QUEUE_COUNT ||
        direct_rx_payload_len >= (SPECTRUM_NET_PAYLOAD_MAX - 1u)) {
        direct_rx_discard = 1u;
        return;
    }
    slot = spxn_direct_slot_ovl(spxn_direct_tail_ovl());
    slot[direct_rx_payload_len++] = (char)c;
}

static void spxn_direct_drain_scratch_ovl(uint8_t cursor, uint8_t length)
{
    while (length != 0u &&
           direct_rx_count < SPECTRUM_NET_DIRECT_RX_QUEUE_COUNT) {
        spxn_direct_feed_ovl(SPXN_DIRECT_SCRATCH[cursor]);
        ++cursor;
        --length;
    }
    SPXN_DIRECT_PENDING_CURSOR = length != 0u ? cursor : 0u;
    SPXN_DIRECT_PENDING_LENGTH = length;
}
#endif

/* One poll grants at most one recv. If both POLLIN and HUP are present, read
   first and leave the stream open until a later poll reports EOF; otherwise a
   short receive buffer would lose the final application bytes. Every path that
   does not return early ends the link. */
static void spxn_direct_drain_ovl(void)
{
    int16_t flags;

    if (SPXN_DIRECT_PENDING_LENGTH != 0u) {
        spxn_direct_drain_scratch_ovl(
            SPXN_DIRECT_PENDING_CURSOR, SPXN_DIRECT_PENDING_LENGTH);
        return;
    }

    flags = spxn_poll();
    if (flags >= 0) {
        /* A matched stream keeps the connect notification raised; on a
           connected stream it is not news, so it must not starve this yield. */
        if ((flags & ~SPXN_POLLCON) == 0) {
            /* Match the ESP/UART read cadence. Besides keeping session timers
               in protocol frames, this yields to the cartridge/emulator I/O
               worker so a later TCP segment can make POLLIN observable. The
               yield also scans the keyboard. */
            net_wait_frame();
        }
        if ((flags & SPXN_POLLIN) != 0) {
            int16_t got = spxn_recv(SPXN_DIRECT_SCRATCH,
                                    SPECTRUM_MQTT_PACKET_MAX);

            if (got > 0) {
                /* POLLIN|POLLHUP is intentionally not closed here: the next
                   poll drains any bytes that did not fit in this receive. */
                spxn_direct_drain_scratch_ovl(0u, (uint8_t)got);
                return;
            }
        } else if ((flags & (SPXN_POLLHUP | SPXN_POLLNVAL)) == 0) {
            return;
        }
    }
    direct_link_closed = 1u;
}
#endif /* DIRECT_OVL_HAS_DATA */

#if DIRECT_OVL_HAS_LINK
static uint8_t spxn_direct_listen_ovl(void)
{
    spxn_close();
    SPXN_DIRECT_PENDING_CURSOR = 0u;
    SPXN_DIRECT_PENDING_LENGTH = 0u;
    active_link = DIRECT_LISTENER_RETRY;
    direct_link_closed = 1u;
    if (spxn_listen(netchesszx_direct_port) != SPXN_OK) {
        return 0u;
    }
    active_link = DIRECT_LISTENER_ACTIVE;
    direct_link_closed = 0u;
    return 1u;
}
#endif

/* ROM arguments live in the overlay scratch: the ROM cannot read this
   overlay's page, and a stack address (0xffxx) that GETHOSTBYNAME leaves in
   DE reaches SOCKET as D=0xff, where the firmware takes E as the socket's
   protocol selector. */
#ifdef NETCHESSZX_HOST_TEST
DIRECT_HOST_VAR char direct_match_host_arg[NETCHESSZX_MATCH_HOST_SIZE];
DIRECT_HOST_VAR uint8_t direct_ip4_arg[4];
#define DIRECT_MATCH_HOST_ARG direct_match_host_arg
#define DIRECT_IP4_ARG direct_ip4_arg
#define DIRECT_MATCH_HOST_COPY strcpy
#else
#define DIRECT_MATCH_HOST_ARG \
    ((char *)NETCHESSZX_LOWRAM_OVERLAY_SCRATCH_ADDR)
#define DIRECT_IP4_ARG \
    ((uint8_t *)NETCHESSZX_LOWRAM_OVERLAY_SCRATCH_ADDR + \
     NETCHESSZX_MATCH_HOST_SIZE)
#define DIRECT_MATCH_HOST_COPY spectrum_append_text
#endif

/* Two serial strings share the scratch once ROM CONNECT no longer needs the
   service name and address. */
#ifdef NETCHESSZX_HOST_TEST
DIRECT_HOST_VAR char direct_serial_arg[2u * SPXINFO_STRING_SIZE];
#define DIRECT_SERIAL_ARG direct_serial_arg
#else
#define DIRECT_SERIAL_ARG ((char *)NETCHESSZX_LOWRAM_OVERLAY_SCRATCH_ADDR)
#endif
typedef char direct_serial_args_fit[
    (2u * SPXINFO_STRING_SIZE <= NETCHESSZX_LOWRAM_OVERLAY_SCRATCH_SIZE)
        ? 1 : -1];

/* MATCH host lobby state survives between wait batches in low RAM. */
#ifdef NETCHESSZX_HOST_TEST
static uint8_t match_phase;
DIRECT_HOST_VAR uint8_t match_ticks;
DIRECT_HOST_VAR uint8_t match_socket;
DIRECT_HOST_VAR char match_saved_name[NETCHESSZX_LOWRAM_SPXN_MATCH_SAVED_NAME_SIZE];
#define MATCH_PHASE match_phase
#define MATCH_TICKS match_ticks
#define MATCH_SOCKET match_socket
#define MATCH_SAVED_NAME match_saved_name
#else
#define MATCH_PHASE (*(uint8_t *)NETCHESSZX_LOWRAM_SPXN_MATCH_PHASE_ADDR)
#define MATCH_TICKS (*(uint8_t *)NETCHESSZX_LOWRAM_SPXN_MATCH_TICKS_ADDR)
#define MATCH_SOCKET (*(uint8_t *)NETCHESSZX_LOWRAM_SPXN_MATCH_SOCKET_ADDR)
#define MATCH_SAVED_NAME \
    ((char *)NETCHESSZX_LOWRAM_SPXN_MATCH_SAVED_NAME_ADDR)
#endif
/* Order matters: a stage arrives only below NAME (MATCH start and poll
   replies) and START..CODE advance by one. */
#define MATCH_PHASE_IDLE 0u
#define MATCH_PHASE_POLL 1u    /* MATCH poll sent */
#define MATCH_PHASE_START 2u   /* MATCH start sent */
#define MATCH_PHASE_NAME 3u    /* SET_NAME sent */
#define MATCH_PHASE_CODE 4u    /* CODE sent; like NAME, its reply is no stage */
#define MATCH_PHASE_PAUSE 5u   /* ticks count down to the next poll */
#define MATCH_PHASE_PAIRED 6u  /* stage 3 returned; leave before re-opening */
/* Cancelling, one mailbox step at a time (ticks bound each reply wait):
   the outstanding reply first, SET_NAME restoring the cartridge's name
   (FuseX 0.4 applied it only in an open session), MATCH cancel, close. */
#define MATCH_PHASE_CANCEL_WAIT 7u
#define MATCH_PHASE_CANCEL_NAME 8u
#define MATCH_PHASE_CANCEL 9u
#define MATCH_PHASE_CANCEL_DONE 10u /* nothing registered: close only */
#define MATCH_REPLY_WAIT 0xffu

typedef char match_code_follows_name[
    SPXMATCH_CMD_CODE == SPXMATCH_CMD_SET_NAME + 1u ? 1 : -1];

#if DIRECT_OVL_HAS_LINK
/* The three poll sites share one call: each inline send costs 20 bytes. */
static int16_t match_poll(void)
{
    return spxmatch_send(MATCH_SOCKET, SPXMATCH_CMD_MATCH, SPXMATCH_POLL, 0);
}
#endif
#define MATCH_REPLY_FRAMES 250u
/* Completed MATCH replies are read into the overlay scratch, which the ROM
   arguments above no longer need once the lobby is open. */
#ifdef NETCHESSZX_HOST_TEST
DIRECT_HOST_VAR struct spxmatch_snapshot match_snapshot;
#define MATCH_SNAPSHOT (&match_snapshot)
#else
#define MATCH_SNAPSHOT ((struct spxmatch_snapshot *)NETCHESSZX_LOWRAM_OVERLAY_SCRATCH_ADDR)
#endif
typedef char match_snapshot_fits[
    sizeof(struct spxmatch_snapshot) <= NETCHESSZX_LOWRAM_OVERLAY_SCRATCH_SIZE ? 1 : -1];
/* Guest CONNECTING wait marker: skips SET_NAME on cancel, preserves the
   typed joining code on failure and stops if the lobby drops below stage 2. */
#define MATCH_NAME_JOIN ((char)0xfd)
/* Setup marks the existing name buffer unread; retries never recapture it. */
#define MATCH_NAME_UNREAD ((char)0xfe)
/* Saved-name byte 0 after a failed operation 21 read: cancel sends no
   SET_NAME. An empty saved name restores a blank one. */
#define MATCH_NAME_KEEP ((char)0xff)
/* The lobby name reuses the service-name argument: NAME + " (W)" + NUL. */
#ifdef NETCHESSZX_HOST_TEST /* sizeof on the literal costs 19 overlay bytes */
typedef char match_host_size_fits[
    sizeof(NETCHESSZX_MATCH_HOST) == NETCHESSZX_MATCH_HOST_SIZE ? 1 : -1];
#endif
typedef char match_lobby_name_fits[
    (NETCHESS_PLAYER_NAME_SIZE + 4u <= NETCHESSZX_MATCH_HOST_SIZE &&
     NETCHESS_PLAYER_NAME_SIZE + 3u <= SPXMATCH_NAME_MAX) ? 1 : -1];

/* Close the MATCH socket and forget the registration (four sites; both
   parts link a copy). Established MATCH sockets close normally; lobby
   cancellation has its own CANCEL path. LEAVE would release the transport
   before ROM CLOSE. */
uint8_t direct_close_ovl(void)
{
    spxn_close();
    MATCH_PHASE = MATCH_PHASE_IDLE;
    active_link = DIRECT_LISTENER_ACTIVE;
    return 1u;
}
#define match_host_close() ((void)direct_close_ovl())

#if DIRECT_OVL_HAS_LINK
/* Open a stream socket without ROM CONNECT and start MATCH on it. */
static uint8_t match_host_open(void)
{
    int16_t socket;

    match_host_close();
    MATCH_TICKS = 0u;
    (void)DIRECT_MATCH_HOST_COPY(DIRECT_MATCH_HOST_ARG,
                                 NETCHESSZX_MATCH_HOST);
    socket = spxmatch_open(DIRECT_MATCH_HOST_ARG, DIRECT_IP4_ARG);
    if (socket < 0) {
        return 0u;
    }
    MATCH_SOCKET = (uint8_t)socket;
    if (match_poll() != SPXN_OK) {
        spxn_close();
        return 0u;
    }
    MATCH_PHASE = MATCH_PHASE_START;
    return 1u;
}

static void match_lobby_name(char *out)
{
    out = spectrum_append_text(out,
                               netchesszx_player_name[0] != '\0'
                                   ? (const char *)netchesszx_player_name
                                   : "HOST");
    if (netchesszx_setup_lobby != NETCHESSZX_SETUP_LOBBY_QUIET) {
        (void)spectrum_append_text(out,
                                   netchesszx_session_identity_host_color() !=
                                           NETCHESSZX_COLOR_WHITE
                                       ? " (B)" : " (W)");
    }
}
#endif

/* Keep the tunnel alive until the peer consumed BYE and closed, or the
   existing send budget expires. CLOSE can discard a queued MATCH write. */
#ifdef NETCHESSZX_HOST_TEST
uint8_t direct_close_wait_ovl(uint8_t *ctx) __z88dk_fastcall
{
    uint8_t frames = ctx[SPECTRUM_OVL_CTX_DIRECT_CLOSE_WAIT];

    while (frames-- != 0u) {
        int16_t flags = spxn_poll();

        if (flags < 0 || (flags & (SPXN_POLLNVAL | SPXN_POLLHUP)) != 0) {
            break;
        }
        if ((flags & SPXN_POLLIN) != 0 &&
            spxn_recv(SPXN_DIRECT_SCRATCH, SPECTRUM_MQTT_PACKET_MAX) <= 0) {
            break;
        }
        net_wait_frame();
    }
    return direct_close_ovl();
}

#endif

#if DIRECT_OVL_HAS_LINK
/* Start the full cancel (CANCEL_WAIT) unless one already runs; an idle
   lobby or a paired stream only closes. */
static void match_cancel_begin(void)
{
    uint8_t phase = MATCH_PHASE;

    if (phase < MATCH_PHASE_CANCEL_WAIT) {
        /* Nothing registered, or a paired stream (the picker closes a
           connected one the same way): close only. */
        MATCH_PHASE = phase == MATCH_PHASE_IDLE || phase == MATCH_PHASE_PAIRED
                          ? MATCH_PHASE_CANCEL_DONE
                          : MATCH_PHASE_CANCEL_WAIT;
        MATCH_TICKS = MATCH_REPLY_FRAMES;
    }
}

/* SET_NAME with the cartridge's own name, saved before the lobby marked it;
   0 when there is none to restore (unread, guest or unreadable name). */
static uint8_t match_restore_name(void)
{
    if ((uint8_t)MATCH_SAVED_NAME[0] >= (uint8_t)MATCH_NAME_JOIN) {
        return 0u;
    }
    (void)spxmatch_send(MATCH_SOCKET, SPXMATCH_CMD_SET_NAME, 0u,
                        MATCH_SAVED_NAME);
    return 1u;
}

/* Cancel through MATCH, as the controller asks; its reply ends the cancel. */
static void match_cancel_send(void)
{
    (void)spxmatch_send(MATCH_SOCKET, SPXMATCH_CMD_MATCH, SPXMATCH_CANCEL, 0);
    MATCH_PHASE = MATCH_PHASE_CANCEL;
}

/* One cancel step: every command the mailbox already answered goes out,
   MATCH_REPLY_WAIT leaves a busy one to the next step, and the lobby is
   closed once the cancel is answered. A reply that never comes skips the
   remaining commands: none goes to a busy mailbox. */
static uint8_t match_cancel_step(void)
{
    while (MATCH_PHASE != MATCH_PHASE_CANCEL_DONE) {
        if (spxmatch_status() == SPXMATCH_BUSY) {
            if (--MATCH_TICKS != 0u) {
                return MATCH_REPLY_WAIT;
            }
            break;
        }
        if (MATCH_PHASE == MATCH_PHASE_CANCEL) {
            break;
        }
        if (MATCH_PHASE == MATCH_PHASE_CANCEL_WAIT && match_restore_name()) {
            MATCH_PHASE = MATCH_PHASE_CANCEL_NAME;
        } else {
            match_cancel_send();
        }
        MATCH_TICKS = MATCH_REPLY_FRAMES;
    }
    match_host_close();
    return SPECTRUM_LINK_CANCELLED;
}

static uint8_t match_host_step(void);

/* Run the cancel to its close, a frame per step (picker, unmark, failure). */
static void match_cancel_run(void)
{
    while (match_host_step() == MATCH_REPLY_WAIT) {
        net_wait_frame();
    }
}

static void match_host_cancel(void)
{
    match_cancel_begin();
    match_cancel_run();
}

/* One reply of the host registration: MATCH_REPLY_WAIT keeps waiting,
   anything else is match_host_wait's result. Separate from the loop so
   its frame counter stays in a register pair. */
static uint8_t match_host_reply(void)
{
    uint16_t stage = (uint16_t)spxmatch_status();

    /* The snapshot stage exists only in MATCH replies: a SET_NAME
       or CODE reply, whatever it holds, just leads to the next
       poll (a firmware without command 20 stays public). */
    if (stage == SPXMATCH_BUSY) {
        /* Keep waiting. */
    } else if (MATCH_PHASE < MATCH_PHASE_NAME &&
               stage >= SPXMATCH_STAGE_CONNECTED) {
        if (stage == SPXMATCH_STAGE_CONNECTED) {
            /* The socket already is the driver's connected
               stream; Setup keeps the listener guard until START. */
            MATCH_PHASE = MATCH_PHASE_PAIRED;
            /* A paired host is no longer listed: unmark the saved name,
               which SET_NAME accepts after pairing. Nobody reads the reply;
               a registration finding it pending retries at the re-arm pace,
               and marks the name again. */
            (void)match_restore_name();
            return 1u;
        }
        /* Cancelled, error or a controller failure. The host shows
           CONNECTION FAILED, then the next wait registers again after
           the re-arm pause, keeping the saved name. */
        /* MATCH_TICKS is 0 here (replies run only then): the cancel
           reply gets 255 polls. */
        match_cancel_send();
        match_cancel_run();
        MATCH_TICKS = DIRECT_REARM_FRAMES;
        /* The next registration gets its own code; a kept one would block
           its capture. The guest's typed code lives in the same bytes, so
           neither match_host_open nor a failed guest join clears them. */
        if (MATCH_SAVED_NAME[0] != MATCH_NAME_JOIN) {
            netchesszx_match_code[0] = '\0';
        }
        return SPECTRUM_LINK_FAILED;
    } else if (MATCH_SAVED_NAME[0] == MATCH_NAME_JOIN && stage != 2u) {
        return 0u;
    } else {
        /* Step 0 (START reply): SET_NAME with the lobby name.
           Step 1 (NAME reply) with CODE ON: CODE, action 1 and no
           text (the controller picks the code). Step 2 and the poll
           reply (0xff) pause. START on Setup's lobby repeats steps 0 and 1
           after an answered poll: the name gets its mark, and CODE keeps
           the code and forces the refresh that announces it. */
        uint8_t step;

        if (MATCH_PHASE == MATCH_PHASE_POLL &&
            netchesszx_setup_lobby == NETCHESSZX_SETUP_LOBBY_ANNOUNCE) {
            netchesszx_setup_lobby = 0u;
            MATCH_PHASE = MATCH_PHASE_START;
        }
        step = MATCH_PHASE - MATCH_PHASE_START;
        if (step < 1u + netchesszx_match_code_on) {
            match_lobby_name(DIRECT_MATCH_HOST_ARG);
            (void)spxmatch_send(MATCH_SOCKET,
                                SPXMATCH_CMD_SET_NAME + step, step,
                                step ? 0 : DIRECT_MATCH_HOST_ARG);
            ++MATCH_PHASE;
        } else {
            /* The controller rate-limits server refreshes: poll
               again on the 50th frame, about once a second. */
            MATCH_TICKS = DIRECT_REARM_FRAMES - 1u;
            MATCH_PHASE = MATCH_PHASE_PAUSE;
            /* A MATCH start clears the controller's code, so only
               a CODE ON registration ever reports one: the first
               snapshot with it keeps it and ends the batch early
               so the caller repaints STATUS. */
            if (netchesszx_match_code[0] == '\0' &&
                spxmatch_read(MATCH_SNAPSHOT) >= 0 &&
                /* volatile: zsdcc v24860 crashes on the absolute
                   truth test */
                *(volatile char *)MATCH_SNAPSHOT->code != '\0') {
                (void)spectrum_append_text(netchesszx_match_code,
                                           MATCH_SNAPSHOT->code);
                return 0u;
            }
        }
    }
    return MATCH_REPLY_WAIT;
}

uint8_t direct_listen_ovl(void);

/* One mailbox step: MATCH_REPLY_WAIT keeps waiting, anything else is
   match_host_wait's result. */
static uint8_t match_host_step(void)
{
    if (MATCH_PHASE >= MATCH_PHASE_CANCEL_WAIT) {
        return match_cancel_step();
    }
    /* Setup kept polling after the code and a guest paired: CREATE's
       wait starts on the stream, no poll goes to it. */
    if (MATCH_PHASE == MATCH_PHASE_PAIRED) {
        return 1u;
    }
    if (MATCH_TICKS != 0u) {
        --MATCH_TICKS;
    } else if (MATCH_PHASE == MATCH_PHASE_IDLE) {
        /* Register again; a refused socket retries at the re-arm pace. */
        if (!direct_listen_ovl()) {
            MATCH_TICKS = DIRECT_REARM_FRAMES;
        }
    } else if (MATCH_PHASE == MATCH_PHASE_PAUSE) {
        (void)match_poll();
        MATCH_PHASE = MATCH_PHASE_POLL;
    } else {
        return match_host_reply();
    }
    return MATCH_REPLY_WAIT;
}

/* One mailbox step per frame. The stream is never read or written before
   stage 3: a blocking ROM call on an unpaired socket can hang. */
static uint8_t match_host_wait(void)
{
    uint16_t frames = WAIT_LONG;

    while (frames-- != 0u) {
        uint8_t result;

        if (spectrum_key_poll() == DIRECT_KEY_CANCEL) {
            match_cancel_begin();
        }
        result = match_host_step();
        if (result != MATCH_REPLY_WAIT) {
            if (result == 1u) {
                active_link = 0u;
            }
            return result;
        }
        net_wait_frame();
    }
    return 0u;
}

/* Compares the scratch string with the cartridge serial (operation 21
   id 0, read after it): 1 equal, 0 different, 2 without operation 21. */
static uint8_t match_serial_is(void)
{
    if (spxinfo_string(SPXINFO_STRING_SERIAL,
                       DIRECT_SERIAL_ARG + SPXINFO_STRING_SIZE,
                       SPXINFO_STRING_SIZE) != SPXN_OK) {
        return 2u;
    }
    return spectrum_streq(DIRECT_SERIAL_ARG,
                          DIRECT_SERIAL_ARG + SPXINFO_STRING_SIZE);
}

/* Reads the cartridge name into the scratch, as cancel restores it: an
   unnamed cartridge reads as its serial (operation 21 id 0) and becomes
   blank, and a paired game's " (W)" or " (B)" is removed. Returns 0 without
   operation 21, 2 when it removed a mark, else 1. The scratch is read before
   match_host_open stages the service there. */
static uint8_t match_read_name(void)
{
    char *end = DIRECT_SERIAL_ARG;
    uint8_t length;

    if (spxinfo_string(SPXINFO_STRING_MATCH_NAME, DIRECT_SERIAL_ARG,
                       SPXINFO_STRING_SIZE) != SPXN_OK) {
        return 0u;
    }
    while (*end != '\0') {
        ++end;
    }
    /* Under SPXINFO_STRING_SIZE: 8-bit compares are smaller. */
    length = (uint8_t)(end - DIRECT_SERIAL_ARG);
    if (length >= NETCHESSZX_LOWRAM_SPXN_MATCH_SAVED_NAME_SIZE ||
        match_serial_is() == 1u) {
        DIRECT_SERIAL_ARG[0] = '\0';
    } else if (length > 3u) {
        end -= 4;
        if (end[0] == ' ' && end[1] == '(' &&
            (end[2] == 'W' || end[2] == 'B') && end[3] == ')') {
            *end = '\0';
            return 2u;
        }
    }
    return 1u;
}

uint8_t direct_listen_ovl(void)
{
    /* Capture once per Setup, including an empty or unreadable original name.
       match_host_open closes the old socket before reopening. */
    if (netchesszx_link_match) {
        /* The host's code is the controller's, per registration. */
        netchesszx_match_code[0] = '\0';
        if (MATCH_SAVED_NAME[0] == MATCH_NAME_UNREAD) {
            MATCH_SAVED_NAME[0] = MATCH_NAME_KEEP;
            if (match_read_name()) {
                (void)spectrum_append_text(MATCH_SAVED_NAME, DIRECT_SERIAL_ARG);
            }
        }
        return match_host_open();
    }
    return spxn_direct_listen_ovl();
}

/* Setup's CODE row, once per frame after its listen: one registration or
   poll step (Setup keeps polling after the code; the picker cannot list
   this lobby yet, but a guest from the controller's own menu may pair
   before CREATE, which then starts on the paired stream). Zero drops the
   host's code as the close starts (the guest's typed one shares the bytes)
   and cancels the lobby one step per call: non-zero back while open. */
uint8_t direct_match_setup_ovl(uint8_t *ctx) __z88dk_fastcall
{
    if (!ctx[SPECTRUM_OVL_CTX_DIRECT_MATCH_WANT]) {
        /* Only as the close starts: a JOIN code typed during the later
           steps lives in the same bytes. */
        if (MATCH_PHASE < MATCH_PHASE_CANCEL_WAIT) {
            netchesszx_match_code[0] = '\0';
        }
        match_cancel_begin();
    }
    (void)match_host_step();
    /* Non-zero (the phase) while the lobby is still open. */
    return MATCH_PHASE;
}

#include "match_picker.inc"

uint8_t direct_connect_ovl(uint8_t *ctx) __z88dk_fastcall
{
    uint8_t *ip4be = DIRECT_IP4_ARG;

    /* JOIN, before the picker: a name a host session left marked
       would list this guest as a host. A short session restores it. */
    if (netchesszx_link_match) {
        if (ctx[SPECTRUM_OVL_CTX_DIRECT_UNMARK] == SPECTRUM_OVL_DIRECT_MATCH_PICK) {
            return match_guest_pick();
        }
        if (ctx[SPECTRUM_OVL_CTX_DIRECT_UNMARK] == SPECTRUM_OVL_DIRECT_MATCH_UNMARK) {
            if (match_read_name() == 2u) {
                (void)spectrum_append_text(MATCH_SAVED_NAME, DIRECT_SERIAL_ARG);
                if (match_host_open()) {
                    match_host_cancel();
                }
            }
            return 1u;
        }
        if (ctx[SPECTRUM_OVL_CTX_DIRECT_UNMARK] == SPECTRUM_OVL_DIRECT_MATCH_JOIN) {
            uint8_t result = match_guest_join();
            if (result != 1u) return result;
        }
    }
    active_link = DIRECT_LISTENER_ACTIVE;
    direct_link_closed = 0u;
    /* MATCH arrives already paired by the preceding picker call. */
    if (!netchesszx_link_match) {
        spxn_close();
        if (spxn_resolve(netchesszx_direct_host, ip4be) != SPXN_OK) {
            return 0u;
        }
        if (spxn_connect(ip4be, netchesszx_direct_port) != SPXN_OK) {
            spxn_close();
            return 0u;
        }
    } else {
        /* The guest must be the initiator. Another guest that picked this one
           from its own menu leaves no host. Without operation 21 (first 1.2
           beta) a read fails and the check is skipped. */
        if (spxinfo_string(SPXINFO_STRING_MATCH_INITIATOR, DIRECT_SERIAL_ARG,
                           SPXINFO_STRING_SIZE) == SPXN_OK &&
            match_serial_is() == 0u) {
            (void)direct_close_ovl();
            return SPECTRUM_LINK_NOT_HOST;
        }
        MATCH_PHASE = MATCH_PHASE_PAIRED;
    }
    active_link = 0u;
    return 1u;
}

uint8_t direct_wait_pc_connect_ovl(void)
{
    uint16_t frames = WAIT_LONG;
    uint8_t rearm = 0u;

    /* MATCH waits in the lobby: there is no listener to accept from. */
    if (netchesszx_link_match) {
        return match_host_wait();
    }
    if (active_link != DIRECT_LISTENER_RETRY) {
        active_link = DIRECT_LISTENER_ACTIVE;
    }
    while (frames-- != 0u) {
        int16_t flags;

        if (spectrum_key_poll() == DIRECT_KEY_CANCEL) {
            spxn_close();
            active_link = DIRECT_LISTENER_RETRY;
            return SPECTRUM_LINK_CANCELLED;
        }
        if (active_link == DIRECT_LISTENER_RETRY) {
            /* A refused LISTEN (for example no free cartridge socket) is
               retried at a paced rate inside the batch. Returning at once made
               the caller repaint the wait notice in a tight loop, with the
               clock frozen and the cancel key never read. */
            if (rearm != 0u) {
                --rearm;
            } else if (!spxn_direct_listen_ovl()) {
                rearm = DIRECT_REARM_FRAMES;
            }
            net_wait_frame();
            continue;
        }
        flags = spxn_poll();
        /* A lost listener or a failed accept re-listens through the branch
           above: rearm is always 0 while the listener is active. */
        if (flags < 0 || (flags & (SPXN_POLLHUP | SPXN_POLLNVAL)) != 0) {
            active_link = DIRECT_LISTENER_RETRY;
            continue;
        }
        if ((flags & SPXN_POLLCON) != 0) {
            if (spxn_accept_single() == SPXN_OK) {
                active_link = 0u;
                direct_link_closed = 0u;
                return 1u;
            }
            active_link = DIRECT_LISTENER_RETRY;
            continue;
        }
        net_wait_frame();
    }
    /* The caller polls in bounded batches. An idle batch is not a listener
       failure: keep LISTEN (or its paced re-arm) alive so the next batch can
       accept a late peer. */
    return 0u;
}
#endif /* DIRECT_OVL_HAS_LINK */

#if DIRECT_OVL_HAS_DATA
uint8_t direct_read_payload_ovl(uint8_t *ctx) __z88dk_fastcall
{
    char *payload = direct_ctx_ptr(ctx);
    uint8_t payload_cap = ctx[DIRECT_CTX_PAYLOAD_CAP];
    uint8_t n = 0u;

    if (direct_rx_count == 0u && !direct_link_closed) {
        spxn_direct_drain_ovl();
    }
    if (direct_rx_count != 0u) {
        char *source = spxn_direct_slot_ovl(direct_rx_head);

        if (payload_cap != 0u) {
            while (source[n] != '\0' && (uint8_t)(n + 1u) < payload_cap) {
                payload[n] = source[n];
                ++n;
            }
            payload[n] = '\0';
        }
        --direct_rx_count;
        if (++direct_rx_head == SPECTRUM_NET_DIRECT_RX_QUEUE_COUNT) {
            direct_rx_head = 0u;
        }
        return active_link;
    }
    if (direct_link_closed) {
        /* All bytes observed with POLLIN have already been delivered. */
        (void)direct_close_ovl();
        return 0xfeu;
    }
    return (uint8_t)SPECTRUM_NET_READ_TIMEOUT;
}

uint8_t direct_send_text_ovl(uint8_t *ctx) __z88dk_fastcall
{
    const char *text = direct_ctx_ptr(ctx);
    const char newline = '\n';
    uint16_t len = 0u;

    while (text[len] != '\0' &&
           len < (SPECTRUM_NET_DIRECT_TX_PAYLOAD_CAP - 2u)) {
        ++len;
    }
    if (spxn_send_all(text, len, 150u) != SPXN_OK) {
        return 0u;
    }
    return (uint8_t)(spxn_send_all(&newline, 1u, 150u) == SPXN_OK);
}
#endif /* DIRECT_OVL_HAS_DATA */

#else

#define DIRECT_IPD_ACCEPT_BLOCK 1u
#define DIRECT_IPD_DISCARD_LINE 2u
#define WAIT_MED 500
#define WAIT_LONG 2000
#define WAIT_POLL 2
#define WAIT_DIRECT_PROMPT 50
#define WAIT_DIRECT_SEND_OK 150
#define DIRECT_SEND_GUARD_FRAMES 4u
#define DIRECT_UART_DRAIN_BUDGET 255u
#define DIRECT_KEY_CANCEL 0x8au
#define DIRECT_CIPSTART_PREFIX "AT+CIPSTART=\"TCP\",\""
#define DIRECT_CIPSTART_PREFIX_LEN 19u
#define DIRECT_CIPSTART_SUFFIX_LEN 2u
/* TCP keepalive (seconds): lets the guest ESP notice a dead peer and emit
   CLOSED instead of holding a half-open link forever. */
#define DIRECT_CIPSTART_KEEPALIVE ",60"
#define DIRECT_CIPSTART_KEEPALIVE_LEN 3u
#define DIRECT_PORT_MAX_LEN 5u
#define DIRECT_CIPSTART_MAX_LEN (DIRECT_CIPSTART_PREFIX_LEN + NETCHESSZX_DIRECT_HOST_MAX + DIRECT_CIPSTART_SUFFIX_LEN + DIRECT_PORT_MAX_LEN + DIRECT_CIPSTART_KEEPALIVE_LEN + 1u)
#if (SPECTRUM_NET_DIRECT_TX_PAYLOAD_CAP + DIRECT_CIPSTART_MAX_LEN) > SPECTRUM_MQTT_PACKET_MAX
#error "DIRECT command exceeds inactive MQTT packet scratch"
#endif

/* DIRECT lends the packet scratch prefix to the outgoing payload. Commands
   use its free tail, leaving both that payload and partial RX lines intact. */
#ifdef NETCHESSZX_HOST_TEST
static char direct_tx_scratch[SPECTRUM_MQTT_PACKET_MAX];
#else
#define direct_tx_scratch ((char *)SPECTRUM_MQTT_PACKET_SCRATCH)
#endif
#define DIRECT_COMMAND_BUF \
    (direct_tx_scratch + SPECTRUM_NET_DIRECT_TX_PAYLOAD_CAP)

#ifdef NETCHESSZX_NEXT
#ifdef NETCHESSZX_HOST_TEST
static uint8_t direct_recovery_state;
#define DIRECT_RECOVERY_STATE direct_recovery_state
#else
#define DIRECT_RECOVERY_STATE \
    (*(uint8_t *)(NETCHESSZX_LOWRAM_LAST_IP_ADDR + \
                  NETCHESSZX_LOWRAM_LAST_IP_SIZE - 1u))
#endif
#endif

extern char line_buf[];
extern char direct_rx_payload[];
extern char direct_rx_payload2[];
extern uint8_t direct_rx_link;
extern uint8_t direct_rx_link2;
extern uint8_t active_link;
extern uint8_t line_pos;
extern uint8_t direct_rx_count;
extern uint8_t direct_rx_head;
extern uint8_t direct_rx_payload_len;
extern uint16_t direct_ipd_remaining;
extern uint8_t direct_ipd_accept;
extern uint8_t direct_ipd_link;
extern uint8_t direct_link_closed;
extern uint8_t direct_peer_valid;
extern uint8_t direct_intruder_link;
#ifdef NETCHESSZX_HOST_TEST
static char direct_rx_spill[SPECTRUM_NET_PAYLOAD_MAX + 1u];
#define DIRECT_RX_SPILL direct_rx_spill
#else
#define DIRECT_RX_SPILL ((char *)SPECTRUM_MQTT_RUNTIME_ASSETS_END)
#endif
#if (SPECTRUM_MQTT_RUNTIME_ASSETS_END + SPECTRUM_NET_PAYLOAD_MAX + 1u) > SPECTRUM_MQTT_SCRATCH_BASE
#error "DIRECT spill exceeds inactive MQTT stream storage"
#endif
extern void reset_line_buf(void);
extern void net_wait_frame(void);
#ifdef NETCHESSZX_HOST_TEST
#define spectrum_net_at_cipserver_0 "AT+CIPSERVER=0"
#define spectrum_net_at_cipclose "AT+CIPCLOSE"
#define spectrum_net_at_cipmux_0 "AT+CIPMUX=0"
#else
extern const char spectrum_net_at_cipserver_0[];
extern const char spectrum_net_at_cipclose[];
extern const char spectrum_net_at_cipmux_0[];
#endif

#define direct_digit_value(c) ((uint8_t)((uint8_t)(c) - (uint8_t)'0'))
#define direct_is_digit(c) (direct_digit_value(c) <= 9u)
#define direct_is_link_digit(c) (direct_digit_value(c) <= 4u)
#define DIRECT_CTX_PTR_LO 0u
#define DIRECT_CTX_PTR_HI 1u
#define DIRECT_CTX_PAYLOAD_CAP 2u
#ifdef NETCHESSZX_HOST_TEST
/* Host regression tests can't pack a 64-bit pointer into the 2-byte ctx. */
char *direct_host_test_ptr;
#define direct_ctx_ptr(ctx) ((void)(ctx), direct_host_test_ptr)
#else
#define direct_ctx_ptr(ctx) \
    ((char *)((uint16_t)(ctx)[DIRECT_CTX_PTR_LO] | \
              ((uint16_t)(ctx)[DIRECT_CTX_PTR_HI] << 8)))
#endif

/* The passive AT link (setup, waits, send, read and the line receiver) runs
   in ASM beside the RX kernels. A test may predefine 0 for the C reference. */
#ifndef DIRECT_AT_ASM
#if DIRECT_ASM_KERNELS && DIRECT_PASSIVE_RX
#define DIRECT_AT_ASM 1
#else
#define DIRECT_AT_ASM 0
#endif
#endif
#if DIRECT_AT_ASM && (!DIRECT_ASM_KERNELS || !DIRECT_PASSIVE_RX)
#error "DIRECT_AT_ASM needs the passive receiver and the RX kernels"
#endif

#if DIRECT_ASM_KERNELS
/* L = slot, returns HL. The three slot helpers change only A, HL and
   flags; the payload byte kernel keeps its state in BC and DE across them. */
static char *direct_payload_slot_ovl(uint8_t slot) __z88dk_fastcall __naked
{
    (void)slot;
#asm
    ld a,l
dps_select:
    ld hl,_direct_rx_payload
    or a
    ret z
    ld hl,_direct_rx_payload2
    dec a
    ret z
#ifdef NETCHESSZX_NEXT_BANKING
    ld hl,0x39f9
#else
    ld hl,0x64fa
#endif
    ret
#endasm
}

/* Returns L = A = (head + count) mod 3. */
static uint8_t direct_tail_slot_ovl(void) __naked
{
#asm
    ld a,(_direct_rx_head)
    ld hl,_direct_rx_count
    add a,(hl)
    cp 3
    jr c,dts_done
    sub 3
dts_done:
    ld l,a
    ret
#endasm
}

static char *direct_tail_payload_ovl(void) __naked
{
#asm
    call _direct_tail_slot_ovl
    jr dps_select
#endasm
}
#else
static char *direct_payload_slot_ovl(uint8_t slot) __z88dk_fastcall
{
    return slot == 0u ? direct_rx_payload
                      : (slot == 1u ? direct_rx_payload2
                                    : DIRECT_RX_SPILL);
}

static uint8_t direct_tail_slot_ovl(void)
{
    uint8_t slot = (uint8_t)(direct_rx_head + direct_rx_count);

    return slot < SPECTRUM_NET_DIRECT_RX_QUEUE_COUNT
        ? slot : (uint8_t)(slot - SPECTRUM_NET_DIRECT_RX_QUEUE_COUNT);
}

static char *direct_tail_payload_ovl(void)
{
    return direct_payload_slot_ovl(direct_tail_slot_ovl());
}
#endif

#if !DIRECT_PASSIVE_RX || !DIRECT_ASM_KERNELS
static uint8_t direct_head_link_ovl(void)
{
    return direct_rx_head == 0u ? direct_rx_link
                                : (direct_rx_head == 1u
                                       ? direct_rx_link2
                                       : (uint8_t)DIRECT_RX_SPILL[
                                             SPECTRUM_NET_PAYLOAD_MAX]);
}
#endif

#if DIRECT_ASM_KERNELS
/* Same contract as the C reference below (including the duplicate-HELLO rule
   it explains). Returns L; the feed keeps nothing in BC or DE across it. */
static uint8_t direct_queue_payload_ovl(void) __naked
{
#asm
    ld hl,_direct_rx_payload_len
    ld e,(hl)
    ld (hl),0
    ld a,e
    or a
    jr z,dqp_done
    ld bc,_direct_rx_count
    ld a,(bc)
    cp 3
    ld l,0
    ret nc
    call _direct_tail_payload_ovl
    push hl
    ld d,0
    add hl,de
    ld (hl),d
    pop de
    ld a,(bc)
    or a
    jr z,dqp_store
    ld a,(de)
    cp 72
    jr nz,dqp_store
    ld a,(bc)
    dec a
    ld (bc),a
    call _direct_tail_payload_ovl
    ld a,(bc)
    inc a
    ld (bc),a
    push de
    push hl
    call _spectrum_streq
    ld a,l
    or a
    jr nz,dqp_done
dqp_store:
    call _direct_tail_slot_ovl
    ld hl,_direct_rx_link
    or a
    jr z,dqp_link
    ld hl,_direct_rx_link2
    dec a
    jr z,dqp_link
#ifdef NETCHESSZX_NEXT_BANKING
    ld hl,0x39f9+48
#else
    ld hl,0x64fa+48
#endif
dqp_link:
    ld a,(_direct_ipd_link)
    ld (hl),a
    ld hl,_direct_rx_count
    inc (hl)
dqp_done:
    ld l,1
    ret
#endasm
}
#else
static uint8_t direct_queue_payload_ovl(void)
{
    char *slot_payload;
    uint8_t slot;

    if (direct_rx_payload_len == 0u) {
        return 1u;
    }
    if (direct_rx_count >= SPECTRUM_NET_DIRECT_RX_QUEUE_COUNT) {
        direct_rx_payload_len = 0u;
        return 0u;
    }

    slot_payload = direct_tail_payload_ovl();
    slot_payload[direct_rx_payload_len] = '\0';
    direct_rx_payload_len = 0u;
    /* A peer that re-announces HELLO before it is answered leaves identical
       HELLOs queued, and its HELLO + MACH + MNAME answer then overflowed the
       three slots, dropping MNAME. A HELLO equal to the newest queued frame
       changes nothing the session does: it consumes duplicates, and a
       conflicting HELLO differs and still queues. It keeps no slot. */
    if (direct_rx_count != 0u && slot_payload[0] == 'H') {
        char *newest;

        --direct_rx_count;
        newest = direct_tail_payload_ovl();
        ++direct_rx_count;
        if (spectrum_streq(newest, slot_payload)) {
            return 1u;
        }
    }
    slot = direct_tail_slot_ovl();
    if (slot == 0u) {
        direct_rx_link = direct_ipd_link;
    } else if (slot == 1u) {
        direct_rx_link2 = direct_ipd_link;
    } else {
        DIRECT_RX_SPILL[SPECTRUM_NET_PAYLOAD_MAX] = (char)direct_ipd_link;
    }
    ++direct_rx_count;
    return 1u;
}
#endif

#if !DIRECT_AT_ASM
static uint8_t direct_send_command_ovl(void);

static uint8_t direct_send_link_u16_cmd_ovl(const char *prefix, uint8_t link,
                                            uint8_t n)
{
    char *cmd = spectrum_append_text(DIRECT_COMMAND_BUF, prefix);

    *cmd++ = '=';
    if (link != 0xffu) {
        *cmd++ = (char)('0' + link);
        *cmd++ = ',';
    }
    (void)spectrum_append_u16(cmd, n);
    return direct_send_command_ovl();
}
#endif

#if DIRECT_PASSIVE_RX
#include "direct_passive.inc"
#else
#if DIRECT_ASM_KERNELS
/* Same parse as the C below. Rejections return before any store. The
   accept byte holds only ACCEPT_BLOCK (bit 0) and DISCARD_LINE (bit 1):
   net.c writes 0 and this file writes only those bits, so the masks are
   bit set/reset. */
static uint8_t direct_parse_ipd_header_ovl(void) __naked
{
#asm
    ld de,_line_buf+5
    ld bc,0x0100
dph_field:
    ld hl,0
    ld a,(de)
    sub 48
    cp 10
    jr nc,dph_fail
dph_digit:
    push de
    ld d,h
    ld e,l
    add hl,hl
    add hl,hl
    add hl,de
    add hl,hl
    ld e,a
    ld d,0
    add hl,de
    pop de
    inc de
    ld a,(de)
    sub 48
    cp 10
    jr c,dph_digit
    jr z,dph_colon
    cp 0xfc
    jr nz,dph_fail
    dec b
    jr nz,dph_fail
    ld c,l
    inc de
    jr dph_field
dph_fail:
    ld l,0
    ret
dph_colon:
    ld a,c
    cp 5
    jr nc,dph_fail
    dec hl
    ld a,h
    inc hl
    cp 8
    jr nc,dph_fail
    ld (_direct_ipd_remaining),hl
    ld hl,_direct_ipd_accept
    set 0,(hl)
    ld a,(_active_link)
    cp c
    jr z,dph_owner
    inc a
    jr z,dph_owner
    res 0,(hl)
    ld a,c
    ld (_direct_intruder_link),a
dph_owner:
    ld a,(_direct_rx_payload_len)
    or a
    jr nz,dph_busy
    bit 1,(hl)
dph_busy:
    ld a,(hl)
    rrca
    jr nc,dph_rejected
    jr z,dph_set_link
    ld a,(_direct_ipd_link)
    cp c
    jr z,dph_set_link
    xor a
    ld (_direct_rx_payload_len),a
    ld (hl),1
dph_rejected:
    jr nz,dph_keep_link
dph_set_link:
    ld a,c
    ld (_direct_ipd_link),a
dph_keep_link:
    call _reset_line_buf
    ld l,1
    ret
#endasm
}
#else
static uint8_t direct_parse_ipd_header_ovl(void)
{
    char *p = line_buf + 5;
    uint16_t len;
    uint8_t link = 0u;
    uint8_t have_link = 0u;

    for (;;) {
        len = 0u;
        if (!direct_is_digit((uint8_t)*p)) {
            return 0u;
        }
        do {
            len = (uint16_t)((len << 3) + (len << 1) +
                             direct_digit_value((uint8_t)*p));
            ++p;
        } while (direct_is_digit((uint8_t)*p));

        if (*p != ',') {
            break;
        }
        if (have_link) {
            return 0u;
        }
        link = (uint8_t)len;
        have_link = 1u;
        ++p;
    }

    if (*p != ':') {
        return 0u;
    }
    /* len == 0 wraps to UINT16_MAX, rejecting zero and len > 2048 at once. */
    if (link > 4u || (uint16_t)(len - 1u) >= 2048u) {
        return 0u;
    }

    direct_ipd_accept = (uint8_t)(DIRECT_IPD_ACCEPT_BLOCK |
        (direct_ipd_accept & DIRECT_IPD_DISCARD_LINE));
    if (active_link != 0xffu) {
        if (link != active_link) {
            /* Third party connected while the session is live: swallow the
               burst and flag it so the read path closes that link, keeping
               the active session untouched. */
            direct_ipd_accept &= DIRECT_IPD_DISCARD_LINE;
            direct_intruder_link = link;
        }
    }

    if ((direct_ipd_accept & DIRECT_IPD_ACCEPT_BLOCK) != 0u) {
        if (direct_ipd_link != link &&
            (direct_rx_payload_len != 0u ||
             (direct_ipd_accept & DIRECT_IPD_DISCARD_LINE) != 0u)) {
            direct_rx_payload_len = 0u;
            direct_ipd_accept = DIRECT_IPD_ACCEPT_BLOCK;
        }
        direct_ipd_link = link;
    } else if (direct_rx_payload_len == 0u &&
               (direct_ipd_accept & DIRECT_IPD_DISCARD_LINE) == 0u) {
        direct_ipd_link = link;
    }
    direct_ipd_remaining = len;
    reset_line_buf();
    return 1u;
}
#endif

#endif /* DIRECT_PASSIVE_RX */

#if DIRECT_ASM_KERNELS
/* L = byte. B carries the queued result (0 or 2) to the exit; the accept
   byte holds only bits 0 and 1 (see the header parser). */
static uint8_t direct_feed_payload_byte_ovl(uint8_t c) __z88dk_fastcall __naked
{
    (void)c;
#asm
    ld c,l
    ld hl,(_direct_ipd_remaining)
    dec hl
    ld (_direct_ipd_remaining),hl
    ld b,0
    ld hl,_direct_ipd_accept
    bit 0,(hl)
    jr z,dfp_block_end
    ld a,c
    cp 13
    jr z,dfp_block_end
    cp 10
    jr z,dfp_lf
    or a
    jr z,dfp_discard
    bit 1,(hl)
    jr nz,dfp_block_end
    ld a,(_direct_rx_count)
    cp 3
    jr nc,dfp_discard
    ld a,(_direct_rx_payload_len)
    cp 47
    jr nc,dfp_discard
    ld e,a
    inc a
    ld (_direct_rx_payload_len),a
    call _direct_tail_payload_ovl
    ld d,b
    add hl,de
    ld (hl),c
    jr dfp_block_end
dfp_lf:
    bit 1,(hl)
    jr z,dfp_queue
    res 1,(hl)
    jr dfp_clear_len
dfp_queue:
    call _direct_queue_payload_ovl
    ld a,l
    add a,a
    ld b,a
    jr dfp_block_end
dfp_discard:
    set 1,(hl)
dfp_clear_len:
    xor a
    ld (_direct_rx_payload_len),a
dfp_block_end:
    ld hl,(_direct_ipd_remaining)
    ld a,h
    or l
    jr nz,dfp_result
    ld hl,_direct_ipd_accept
    res 0,(hl)
    push bc
    call _reset_line_buf
    pop bc
dfp_result:
    ld a,(_direct_link_closed)
    or a
    ld l,3
    ret nz
    ld l,b
    ret
#endasm
}
#else
static uint8_t direct_feed_payload_byte_ovl(uint8_t c)
{
    uint8_t queued = 0u;

    --direct_ipd_remaining;
    if ((direct_ipd_accept & DIRECT_IPD_ACCEPT_BLOCK) != 0u) {
        if (c == '\r') {
            /* ignore */
        } else if (c == '\n') {
            if ((direct_ipd_accept & DIRECT_IPD_DISCARD_LINE) != 0u) {
                direct_rx_payload_len = 0u;
                direct_ipd_accept &= DIRECT_IPD_ACCEPT_BLOCK;
            } else {
                queued = direct_queue_payload_ovl();
            }
        } else if (c == 0u) {
            direct_rx_payload_len = 0u;
            direct_ipd_accept |= DIRECT_IPD_DISCARD_LINE;
        } else if ((direct_ipd_accept & DIRECT_IPD_DISCARD_LINE) != 0u) {
            /* discard until this protocol line's LF, across +IPD blocks */
        } else if (direct_rx_count >= SPECTRUM_NET_DIRECT_RX_QUEUE_COUNT ||
                   direct_rx_payload_len >= (SPECTRUM_NET_PAYLOAD_MAX - 1u)) {
            direct_rx_payload_len = 0u;
            direct_ipd_accept |= DIRECT_IPD_DISCARD_LINE;
        } else {
            direct_tail_payload_ovl()
                [direct_rx_payload_len++] = (char)c;
        }

    }

    if (direct_ipd_remaining == 0u) {
        /* Block exhausted without \n: keep the partial line so the next
           +IPD block continues it. Queuing it here forged messages when a
           line was split across TCP segments. */
        direct_ipd_accept &= DIRECT_IPD_DISCARD_LINE;
        reset_line_buf();
    }
    if (direct_link_closed) {
        return 3u;
    }
    return queued ? 2u : 0u;
}
#endif

#if !DIRECT_AT_ASM
static uint8_t direct_feed_uart_byte_ovl(uint8_t c) __z88dk_fastcall
{
#if DIRECT_PASSIVE_RX
    if (direct_ipd_accept & DIRECT_RECV_BYTES) {
        DIRECT_RX_DATA[DIRECT_RX_CURSOR++] = c;
        if (DIRECT_RX_CURSOR == direct_ipd_remaining) {
            direct_ipd_accept &= (uint8_t)~DIRECT_RECV_BYTES;
        }
        return 0u;
    }
#else
    if (direct_ipd_remaining != 0u) {
        return direct_feed_payload_byte_ovl(c);
    }
#endif

    if (c == '>') {
        return 4u;
    }

    if (c == '\r' || (c == ' ' && line_pos == 0u)) {
        /* No AT line starts with a space: drop the "> " prompt's trailing
           one so a +IPD printed right behind it is still recognised. */
        return 0u;
    }

    if (c == '\n') {
        if (line_pos == SPECTRUM_NET_LINE_MAX) {
            reset_line_buf();
            return 0u;
        }
        if (line_pos != 0u) {
            line_buf[line_pos] = '\0';
            line_pos = 0u;
#if DIRECT_PASSIVE_RX
            direct_passive_notice_ovl();
#endif
            if ((active_link == 0xffu &&
                 ((line_buf[0] == 'C' && line_buf[1] == 'L') ||
                  (line_buf[0] == 'U' && line_buf[1] == 'N'))) ||
                (direct_is_link_digit((uint8_t)line_buf[0]) &&
                 line_buf[1] == ',' &&
                 direct_digit_value((uint8_t)line_buf[0]) == active_link &&
                 line_buf[2] == 'C' && line_buf[3] == 'L')) {
                direct_link_closed = 1u;
                return 3u;
            }
            return 1u;
        }
        return 0u;
    }

    if (line_pos < (SPECTRUM_NET_LINE_MAX - 1u)) {
        line_buf[line_pos++] = (char)c;
        line_buf[line_pos] = '\0';
    } else {
        line_pos = SPECTRUM_NET_LINE_MAX;
    }

#if DIRECT_PASSIVE_RX
    if ((c == ':' || c == ',') &&
        (direct_ipd_accept & DIRECT_RECV_REQUEST)) {
        (void)direct_parse_recv_header_ovl();
    }
#else
    if (c == ':' &&
        line_buf[0] == '+' && line_buf[1] == 'I' &&
        line_buf[2] == 'P' && line_buf[3] == 'D' &&
        line_buf[4] == ',') {
        if (direct_parse_ipd_header_ovl()) {
            return 0u;
        }
        reset_line_buf();
    }
#endif

    return 0u;
}

static uint8_t direct_drain_uart_ovl(void)
{
    uint8_t budget = DIRECT_UART_DRAIN_BUDGET;

    while (budget-- != 0u && spectrum_uart_ready()) {
        uint8_t rc = direct_feed_uart_byte_ovl(spectrum_uart_read());

        if (rc != 0u) {
            return rc;
        }
    }
    net_wait_frame();
    return 0u;
}

#if DIRECT_PASSIVE_RX
static uint8_t direct_wait_for_ok_ovl(uint16_t frames) __z88dk_fastcall
{
    uint8_t cancellable = (uint8_t)((frames >> 8) > 2u);
#else
static uint8_t direct_wait_for_ok_ovl(uint16_t frames, uint8_t cancellable)
{
#endif

    while (frames-- != 0u) {
        uint8_t rc = direct_drain_uart_ovl();

        if (cancellable && spectrum_key_poll() == DIRECT_KEY_CANCEL) {
            return SPECTRUM_LINK_CANCELLED;
        }
        if (rc == 3u) {
            return 0u;
        }
        if (rc != 1u) {
            continue;
        }
        if (line_buf[0] == 'O' && line_buf[1] == 'K') {
            return 1u;
        }
        if (line_buf[0] == 'S' && line_buf[1] == 'E' &&
            line_buf[5] == 'O') {
            return 1u;
        }
        if (line_buf[0] == 'E' || line_buf[0] == 'F') {
            return 0u;
        }
    }
    return 0u;
}

#if DIRECT_PASSIVE_RX
static uint8_t direct_wait_for_prompt_ovl(void)
{
    uint8_t frames = WAIT_DIRECT_PROMPT;
#else
static uint8_t direct_wait_for_prompt_ovl(uint16_t frames)
{
#endif

    while (frames-- != 0u) {
        uint8_t rc = direct_drain_uart_ovl();

        if (rc == 4u) {
            return 1u;
        }
        if (rc == 3u) {
            return 0u;
        }
    }
    return 0u;
}

static uint8_t direct_send_command_ovl(void)
{
    uint8_t ok = spectrum_uart_send_string(DIRECT_COMMAND_BUF);

    if (!ok) {
        return 0u;
    }
    return spectrum_uart_send_crlf();
}

static uint8_t direct_tcp_connect_ovl(void)
{
    (void)spectrum_append_text(
        spectrum_append_u16(
            spectrum_append_text(
                spectrum_append_text(
                    spectrum_append_text(DIRECT_COMMAND_BUF, DIRECT_CIPSTART_PREFIX),
                    netchesszx_direct_host),
                "\","),
            netchesszx_direct_port),
        DIRECT_CIPSTART_KEEPALIVE);
    if (!direct_send_command_ovl()) {
        return 0u;
    }
#if DIRECT_PASSIVE_RX
    return direct_wait_for_ok_ovl(WAIT_LONG);
#else
    return direct_wait_for_ok_ovl(WAIT_LONG, 1u);
#endif
}

static uint8_t direct_at_cmd_ovl(const char *cmd) __z88dk_fastcall
{
    return spectrum_net_at_cmd(cmd, WAIT_MED);
}

static uint8_t direct_prepare_link_ovl(void)
{
#ifdef NETCHESSZX_NEXT
    DIRECT_RECOVERY_STATE = 1u;
#endif
    active_link = 0xffu;
    if (!spectrum_next_ensure_command_mode()) {
        return 0u;
    }
#if DIRECT_PASSIVE_RX
    DIRECT_RX_PENDING = 0u;
    DIRECT_RX_CURSOR = 0u;
    if (!direct_at_cmd_ovl("AT+CIPDINFO=0") ||
        !direct_at_cmd_ovl("AT+CIPRECVMODE=1")) {
        return 0u;
    }
#endif
    direct_link_closed = 0u;
    (void)direct_at_cmd_ovl(spectrum_net_at_cipserver_0);
    (void)direct_at_cmd_ovl("AT+CIPCLOSE=5");
    reset_line_buf();
    return 1u;
}

static uint8_t direct_prepare_client_ovl(void)
{
    (void)direct_at_cmd_ovl(spectrum_net_at_cipclose);
    return direct_at_cmd_ovl(spectrum_net_at_cipmux_0);
}

uint8_t direct_listen_ovl(void)
{
    char *cmd;

    if (!direct_prepare_link_ovl() || !direct_at_cmd_ovl("AT+CIPMUX=1")) {
        return 0u;
    }
#if !DIRECT_PASSIVE_RX
    active_link = 0u;
#endif

    cmd = spectrum_append_text(DIRECT_COMMAND_BUF, spectrum_net_at_cipserver_0);
    cmd[-1] = '1';
    *cmd++ = ',';
    (void)spectrum_append_u16(cmd, netchesszx_direct_port);
#if DIRECT_PASSIVE_RX
    return direct_send_command_ovl() && direct_wait_for_ok_ovl(WAIT_MED);
#else
    return direct_send_command_ovl() && direct_wait_for_ok_ovl(WAIT_MED, 0u);
#endif
}

uint8_t direct_connect_ovl(void)
{
    if (!direct_prepare_link_ovl()) {
        return 0u;
    }
    if (!direct_prepare_client_ovl()) {
        return 0u;
    }
    return direct_tcp_connect_ovl();
}

uint8_t direct_wait_pc_connect_ovl(void)
{
    uint16_t frames = WAIT_LONG;

#if DIRECT_PASSIVE_RX
    if (DIRECT_RX_PENDING) {
        goto payload_queued;
    }
#else
    if (direct_rx_count != 0u) {
        goto payload_queued;
    }
#endif
    active_link = 0xffu;
    while (frames-- != 0u) {
        uint8_t rc = direct_drain_uart_ovl();

        if (spectrum_key_poll() == DIRECT_KEY_CANCEL) {
            return SPECTRUM_LINK_CANCELLED;
        }
#if !DIRECT_PASSIVE_RX
        if (rc == 2u) {
            goto payload_queued;
        }
#endif
        if (rc == 3u) {
            active_link = 0u;
            return 0u;
        }
        if (rc == 1u) {
#if DIRECT_PASSIVE_RX
            if (DIRECT_RX_PENDING) {
                goto payload_queued;
            }
#endif
            /* "ready": the ESP rebooted and dropped CIPSERVER; re-listen. */
            if (line_buf[0] == 'r' && line_buf[1] == 'e') {
                return SPECTRUM_LINK_FAILED;
            }
            if (direct_is_link_digit(line_buf[0]) &&
                line_buf[1] == ',' && line_buf[2] == 'C' &&
                line_buf[3] == 'O') {
                active_link = direct_digit_value(line_buf[0]);
                return 1u;
            }
        }
        net_wait_frame();
    }

    return 0u;

payload_queued:
#if DIRECT_PASSIVE_RX
    active_link = direct_ipd_link;
#else
    active_link = direct_head_link_ovl();
#endif
    return 1u;
}

static uint8_t direct_send_payload_ovl(const char *text, uint8_t link);

/* Close a third party without touching active_link. In CIPMUX=1, ESP-AT
   reports link closure as "<id>,CLOSED"; generic command ERROR belongs only
   to the rejected link operation. */
static void direct_reject_intruder_ovl(void)
{
    uint8_t link = direct_intruder_link;

    direct_intruder_link = 0xffu;
    if (direct_peer_valid) {
        (void)direct_send_payload_ovl("BUSY", link);
    }
    (void)direct_send_link_u16_cmd_ovl(spectrum_net_at_cipclose, 0xffu, link);
#if DIRECT_PASSIVE_RX
    /* Finish CIPCLOSE before the next CIPRECVDATA: a late OK would pass as
       its reply and close the active peer, whose data waits in the ESP. */
    (void)direct_wait_for_ok_ovl(WAIT_DIRECT_SEND_OK);
#else
    (void)direct_wait_for_ok_ovl(DIRECT_SEND_GUARD_FRAMES, 0u);
#endif
}

#if DIRECT_ASM_KERNELS
uint8_t netchesszx_asm_direct_pop(void);
#endif

uint8_t direct_read_payload_ovl(uint8_t *ctx) __z88dk_fastcall
{
#ifdef NETCHESSZX_SDCC_IY
#asm
    ei
#endasm
#endif
#if !DIRECT_ASM_KERNELS
    char *payload = direct_ctx_ptr(ctx);
    uint8_t payload_cap = ctx[DIRECT_CTX_PAYLOAD_CAP];
    uint8_t n;
#else
    (void)ctx;
#endif

    if (direct_intruder_link != 0xffu && direct_ipd_remaining == 0u) {
        direct_reject_intruder_ovl();
    }
    if (direct_rx_count == 0u) {
        if (!direct_link_closed
#if DIRECT_PASSIVE_RX
            && direct_ipd_remaining == 0u
#endif
           ) {
            if (direct_drain_uart_ovl() == 0u) {
                (void)direct_drain_uart_ovl();
            }
        }
#if DIRECT_PASSIVE_RX
        direct_drain_received_ovl();
#endif
    }
    if (direct_rx_count != 0u) {
#if DIRECT_ASM_KERNELS
        return netchesszx_asm_direct_pop();
#else
        char *slot_payload = direct_payload_slot_ovl(direct_rx_head);

        n = 0u;
        if (payload_cap != 0u) {
            while (slot_payload[n] != '\0' &&
                   n < (uint8_t)(payload_cap - 1u)) {
                payload[n] = slot_payload[n];
                ++n;
            }
            payload[n] = '\0';
        }
        n = direct_head_link_ovl();
        --direct_rx_count;
        if (++direct_rx_head >= SPECTRUM_NET_DIRECT_RX_QUEUE_COUNT) {
            direct_rx_head = 0u;
        }
        return n;
#endif
    }
    if (direct_link_closed) {
        return 0xfeu;
    }
    return (uint8_t)SPECTRUM_NET_READ_TIMEOUT;
}

static uint8_t direct_send_payload_ovl(const char *text, uint8_t link)
{
    uint8_t payload_len;
    uint8_t len;

    payload_len = 0u;
    while (text[payload_len] != '\0' &&
           payload_len < (SPECTRUM_NET_DIRECT_TX_PAYLOAD_CAP - 2u)) {
        ++payload_len;
    }
    len = (uint8_t)(payload_len + 1u);

    spectrum_net_guard_wait(DIRECT_SEND_GUARD_FRAMES);

    if (!direct_send_link_u16_cmd_ovl("AT+CIPSEND", link, len) ||
#if DIRECT_PASSIVE_RX
        !direct_wait_for_prompt_ovl() ||
#else
        !direct_wait_for_prompt_ovl(WAIT_DIRECT_PROMPT) ||
#endif
        !spectrum_uart_send_bytes((const uint8_t *)text, payload_len) ||
        !spectrum_uart_send_bytes((const uint8_t *)"\n", 1u)) {
        return 0u;
    }
    /* TCP payload queued before CLOSED is still valid application data.
       Let the poll layer deliver it before reporting EOF on the next read. */
#if DIRECT_PASSIVE_RX
    if (direct_wait_for_ok_ovl(WAIT_DIRECT_SEND_OK)) {
        return 1u;
    }
    direct_drain_received_ovl();
    if (direct_drain_uart_ovl() == 0u) {
        (void)direct_drain_uart_ovl();
    }
    return (uint8_t)(direct_link_closed && direct_rx_count);
#else
    return (uint8_t)(direct_wait_for_ok_ovl(WAIT_DIRECT_SEND_OK, 0u) +
                     (direct_link_closed && direct_rx_count));
#endif
}

uint8_t direct_send_text_ovl(uint8_t *ctx) __z88dk_fastcall
{
    return direct_send_payload_ovl(direct_ctx_ptr(ctx), active_link);
}
#else /* DIRECT_AT_ASM */
#ifdef NETCHESSZX_NEXT_BANKING
#define DIRECT_AT_RXS 0x3a2a
#define DIRECT_AT_CMD 0x3b18
#else
#define DIRECT_AT_RXS 0x652b
#define DIRECT_AT_CMD 0x6656
#endif
#ifdef NETCHESSZX_NEXT
/* Link-time name for the Next recovery byte (no storage): the ASM stores
   to it without repeating the low-RAM map. */
static __at(NETCHESSZX_LOWRAM_LAST_IP_ADDR +
            NETCHESSZX_LOWRAM_LAST_IP_SIZE - 1u) uint8_t direct_at_recovery;
#endif
/* The inline ASM hardcodes these literals (C macros carry a u suffix).
   DIRECT_AT_RXS holds the staging cursor, the pending count, then data. */
typedef char direct_at_asm_contract[
    DIRECT_AT_RXS == SPECTRUM_MQTT_RUNTIME_ASSETS_END + 49u &&
    DIRECT_AT_CMD == SPECTRUM_MQTT_SCRATCH_BASE +
                         SPECTRUM_NET_DIRECT_TX_PAYLOAD_CAP &&
    SPECTRUM_NET_LINE_MAX == 48 && SPECTRUM_NET_DIRECT_TX_PAYLOAD_CAP == 64 &&
    DIRECT_RX_CHUNK == 160 && WAIT_MED == 500 && WAIT_LONG == 2000 &&
    WAIT_DIRECT_PROMPT == 50 && WAIT_DIRECT_SEND_OK == 150 &&
    DIRECT_SEND_GUARD_FRAMES == 4 && DIRECT_UART_DRAIN_BUDGET == 255 &&
    DIRECT_KEY_CANCEL == 0x8a && SPECTRUM_LINK_CANCELLED == 2 &&
    SPECTRUM_LINK_FAILED == 4 &&
    (uint8_t)SPECTRUM_NET_READ_TIMEOUT == 0xfd &&
    DIRECT_RECV_REQUEST == 4 && DIRECT_RECV_BYTES == 8 ? 1 : -1];

uint8_t netchesszx_asm_direct_pop(void);

/* Same contracts as the C reference above. Internal routines take register
   arguments and return L, with Z set when L is 0:
   dz_at        HL = command: spectrum_net_at_cmd(command, WAIT_MED)
   dz_link_cmd  HL = prefix, B = link (0xff: none), C = n:
                direct_send_link_u16_cmd_ovl
   dz_send_cmd  direct_send_command_ovl
   dz_bytes     HL = data, A = length: spectrum_uart_send_bytes
   dz_prepare   direct_prepare_link_ovl
   dzp_send     HL = text, B = link: direct_send_payload_ovl (no Z)
   dz_drain_received and dz_receive return nothing. */
static void direct_at_helpers_ovl(void) __naked
{
#asm
dz_at:
    ld de,500
    push de
    push hl
    call _spectrum_net_at_cmd
    ld a,l
    or a
    ret

dz_link_cmd:
    push bc
    push hl
    ld hl,DIRECT_AT_CMD
    push hl
    call _spectrum_append_text
    pop bc
    ld (hl),'='
    inc hl
    ld a,b
    inc a
    jr z,dzl_number
    add a,0x2f
    ld (hl),a
    inc hl
    ld (hl),','
    inc hl
dzl_number:
    ld b,0
    push bc
    push hl
    call _spectrum_append_u16
dz_send_cmd:
    ld hl,DIRECT_AT_CMD
    call _spectrum_uart_send_string
    ld a,l
    or a
    ret z
    call _spectrum_uart_send_crlf
    ld a,l
    or a
    ret

dz_bytes:
    push af
    inc sp
    push hl
    call _spectrum_uart_send_bytes
    pop af
    inc sp
    ld a,l
    or a
    ret

; HL = frames, returns L. Frames above 0x2ff poll the cancel key.
_direct_wait_for_ok_ovl:
    ld a,h
    sub 3
    sbc a,a
    ld c,a
dzw_loop:
    ld a,h
    or l
    ret z
    dec hl
    push hl
    push bc
    call _direct_drain_uart_ovl
    pop bc
    inc c
    dec c
    jr nz,dzw_rc
    push bc
    push hl
    call _spectrum_key_poll
    ld a,l
    pop hl
    pop bc
    cp 0x8a
    jr nz,dzw_rc
    pop hl
    ld l,2
    ret
dzw_rc:
    ld a,l
    sub 3
    jr z,dzw_ret_a
    add a,2
    jr nz,dzw_next
    ld hl,(_line_buf)
    ld a,l
    cp 'O'
    jr nz,dzw_send_ok
    ld a,h
    cp 'K'
    jr z,dzw_ok
    jr dzw_next
dzw_send_ok:
    cp 'S'
    jr nz,dzw_error
    ld a,h
    cp 'E'
    jr nz,dzw_next
    ld a,(_line_buf+5)
    cp 'O'
    jr z,dzw_ok
    jr dzw_next
dzw_error:
    cp 'E'
    jr z,dzw_fail
    cp 'F'
    jr z,dzw_fail
dzw_next:
    pop hl
    jr dzw_loop
dzw_fail:
    xor a
    jr dzw_ret_a
dzw_ok:
    ld a,1
dzw_ret_a:
    pop hl
    ld l,a
    ret

_direct_drain_uart_ovl:
    ld b,255
dzd_loop:
    push bc
    call _spectrum_uart_ready
    ld a,l
    or a
    jr z,dzd_idle
    call _spectrum_uart_read
    call _direct_feed_uart_byte_ovl
    pop bc
    ld a,l
    or a
    ret nz
    djnz dzd_loop
    push bc                 ; balances the idle exit
dzd_idle:
    pop bc
    call _net_wait_frame
    ld l,0
    ret

; L = byte, returns L.
_direct_feed_uart_byte_ovl:
    ld c,l
    ld hl,_direct_ipd_accept
    bit 3,(hl)
    jr z,dzf_line
    ld a,(DIRECT_AT_RXS)
    ld e,a
    inc a
    ld (DIRECT_AT_RXS),a
    ld d,0
    push hl
    ld hl,DIRECT_AT_RXS+2
    add hl,de
    ld (hl),c
    ld e,a
    ld hl,(_direct_ipd_remaining)
    sbc hl,de               ; carry is clear: the add cannot overflow
    pop hl
    jr nz,dzf_ret0
    res 3,(hl)
    jr dzf_ret0
dzf_line:
    ld a,c
    cp '>'
    jr nz,dzf_text
    ld l,4
    ret
dzf_text:
    ld hl,_line_pos
    cp 13
    jr z,dzf_ret0
    cp ' '
    jr nz,dzf_not_space
    ld a,(hl)
    or a
    jr z,dzf_ret0
    ld a,c
dzf_not_space:
    cp 10
    jr z,dzf_lf
    ld a,(hl)
    cp 47
    jr nc,dzf_full
    inc (hl)
    ld e,a
    ld d,0
    ld hl,_line_buf
    add hl,de
    ld (hl),c
    inc hl
    ld (hl),d
    jr dzf_header
dzf_full:
    ld (hl),48
dzf_header:
    ld a,c
    cp ':'
    jr z,dzf_header_char
    cp ','
    jr nz,dzf_ret0
dzf_header_char:
    ld a,(_direct_ipd_accept)
    and 4
    call nz,_direct_parse_recv_header_ovl
dzf_ret0:
    ld l,0
    ret
dzf_overlong:
    call _reset_line_buf
    jr dzf_ret0
dzf_lf:
    ld a,(hl)
    cp 48
    jr z,dzf_overlong
    or a
    jr z,dzf_ret0
    ld (hl),0
    ld e,a
    ld d,0
    ld hl,_line_buf
    add hl,de
    ld (hl),d
    call dzn_notice
    ld hl,_line_buf
    ld a,(_active_link)
    inc a
    jr z,dzf_idle
    dec a
    cp 5
    jr nc,dzf_ret1
    add a,'0'
    cp (hl)
    jr nz,dzf_ret1
    inc hl
    ld a,(hl)
    cp ','
    jr nz,dzf_ret1
    inc hl
    jr dzf_cl
dzf_idle:
    ld a,(hl)
    cp 'U'
    jr nz,dzf_cl
    inc hl
    ld a,(hl)
    cp 'N'
    jr dzf_closed_z
dzf_cl:
    ld a,(hl)
    cp 'C'
    jr nz,dzf_ret1
    inc hl
    ld a,(hl)
    cp 'L'
dzf_closed_z:
    jr nz,dzf_ret1
    ld a,1
    ld (_direct_link_closed),a
    ld l,3
    ret
dzf_ret1:
    ld l,1
    ret

; direct_passive_notice_ovl
dzn_notice:
    ld hl,dzn_ipd
    call _netchesszx_asm_line_has
    dec l
    ret nz
    ld hl,_line_buf+6
    ld a,(hl)
    dec hl
    ld c,0
    cp ','
    jr nz,dzn_count
    ld a,(hl)
    sub '0'
    ld c,a
    inc hl
    inc hl
dzn_count:
    ld a,c
    cp 5
    ret nc
    ld a,(hl)
    sub '0'
    cp 10
    ret nc
dzn_digit:
    inc hl
    ld a,(hl)
    sub '0'
    cp 10
    jr c,dzn_digit
    cp 0xd0                 ; the byte after the digits is NUL
    ret nz
    ld a,(_active_link)
    inc a
    jr z,dzn_take
    dec a
    cp c
    jr z,dzn_take
    ld a,c
    ld (_direct_intruder_link),a
    ret
dzn_take:
    ld a,c
    ld (_direct_ipd_link),a
    ld a,2
    ld (DIRECT_AT_RXS+1),a
    ret
dzn_ipd:
    defm "+IPD,"
    defb 0

; direct_drain_received_ovl
dz_drain_received:
    ld hl,(_direct_ipd_remaining)
    ld a,h
    or l
    jr nz,dzq_body
    ld a,(DIRECT_AT_RXS+1)
    or a
    ret z
    ld a,(_direct_link_closed)
    or a
    ret nz
    call dz_receive
dzq_loop:
    ld hl,(_direct_ipd_remaining)
    ld a,h
    or l
    ret z
dzq_body:
    ld a,(_direct_rx_count)
    cp 3
    ret nc
    ld hl,DIRECT_AT_RXS
    ld e,(hl)
    inc (hl)
    ld d,0
    ld hl,DIRECT_AT_RXS+2
    add hl,de
    ld l,(hl)
    call _direct_feed_payload_byte_ovl
    jr dzq_loop

; direct_receive_ovl
dz_receive:
    ld a,(_active_link)
    ld b,a
    inc a
    jr z,dzv_link
    ld a,b
dzv_link:
    ld (_direct_ipd_link),a
    ld hl,DIRECT_AT_RXS+1
    dec (hl)
    ld a,(hl)
    dec hl
    ld (hl),a
    push bc
    call _reset_line_buf
    pop bc
    ld hl,_direct_ipd_accept
    set 2,(hl)
    ld c,160
    ld hl,_direct_at_ciprecvdata
    call dz_link_cmd
    jr z,dzv_sent
    ld hl,500
    call _direct_wait_for_ok_ovl
    ld a,l
dzv_sent:
    ld hl,_direct_ipd_accept
    bit 2,(hl)
    jr z,dzv_bytes
    ld a,(DIRECT_AT_RXS)
    ld c,a
    ld a,(_line_buf)
    cp 'E'
    jr z,dzv_error
    sub 'O'
    jr nz,dzv_bad
    ld a,c
    sub 2                   ; nonzero: OK unless the header was invalid
    jr dzv_test
dzv_error:
    ld a,c
    sub 1
    sbc a,a                 ; nonzero: ERROR answers a notice
    jr dzv_test
dzv_bytes:
    bit 3,(hl)
    jr nz,dzv_bad
dzv_test:
    or a
    jr nz,dzv_keep
dzv_bad:
    xor a
    ld (_direct_ipd_remaining),a
    ld (_direct_ipd_remaining+1),a
    inc a
    ld (_direct_link_closed),a
dzv_keep:
    ld a,(hl)
    and 2
    or 1
    ld (hl),a
    xor a
    ld (DIRECT_AT_RXS),a
    ret

dz_prepare:
#ifdef NETCHESSZX_NEXT
    ld a,1
    ld (_direct_at_recovery),a
#endif
    ld a,0xff
    ld (_active_link),a
#ifdef NETCHESSZX_NEXT
    call _spectrum_next_ensure_command_mode
#else
    call _spectrum_net_ensure_command_mode
#endif
    ld a,l
    or a
    ret z
    ld hl,0
    ld (DIRECT_AT_RXS),hl
    ld hl,dz_dinfo
    call dz_at
    ret z
    ld hl,dz_recvmode
    call dz_at
    ret z
    xor a
    ld (_direct_link_closed),a
    ld hl,_spectrum_net_at_cipserver_0
    call dz_at
    ld hl,dz_close5
    call dz_at
    call _reset_line_buf
    xor a
    inc a
    ld l,a
    ret
dz_dinfo:
    defm "AT+CIPDINFO=0"
    defb 0
dz_recvmode:
    defm "AT+CIPRECVMODE=1"
    defb 0
dz_close5:
    defm "AT+CIPCLOSE=5"
    defb 0
#endasm
}

uint8_t direct_listen_ovl(void) __naked
{
#asm
    call dz_prepare
    ret z
    ld hl,dzs_mux1
    call dz_at
    ret z
    ld hl,_spectrum_net_at_cipserver_0
    push hl
    ld hl,DIRECT_AT_CMD
    push hl
    call _spectrum_append_text
    dec hl
    ld (hl),'1'
    inc hl
    ld (hl),','
    inc hl
    ld de,(_netchesszx_direct_port)
    push de
    push hl
    call _spectrum_append_u16
    call dz_send_cmd
    ret z
    ld hl,500
    jp _direct_wait_for_ok_ovl
dzs_mux1:
    defm "AT+CIPMUX=1"
    defb 0
#endasm
}

uint8_t direct_connect_ovl(void) __naked
{
#asm
    call dz_prepare
    ret z
    ld hl,_spectrum_net_at_cipclose
    call dz_at
    ld hl,_spectrum_net_at_cipmux_0
    call dz_at
    ret z
    ld hl,dzt_start
    push hl
    ld hl,DIRECT_AT_CMD
    push hl
    call _spectrum_append_text
    ld de,_netchesszx_direct_host
    push de
    push hl
    call _spectrum_append_text
    ld de,dzt_quote
    push de
    push hl
    call _spectrum_append_text
    ld de,(_netchesszx_direct_port)
    push de
    push hl
    call _spectrum_append_u16
    ld de,dzt_keepalive
    push de
    push hl
    call _spectrum_append_text
    call dz_send_cmd
    ret z
    ld hl,2000
    jp _direct_wait_for_ok_ovl
dzt_start:
    defm "AT+CIPSTART="
    defb 0x22
    defm "TCP"
    defb 0x22,0x2c,0x22,0
dzt_quote:
    defb 0x22,0x2c,0
dzt_keepalive:
    defm ",60"
    defb 0
#endasm
}

uint8_t direct_wait_pc_connect_ovl(void) __naked
{
#asm
    ld a,(DIRECT_AT_RXS+1)
    or a
    jr nz,dzc_queued
    ld a,0xff
    ld (_active_link),a
    ld hl,2000
dzc_loop:
    ld a,h
    or l
    ret z
    dec hl
    push hl
    call _direct_drain_uart_ovl
    push hl
    call _spectrum_key_poll
    ld a,l
    pop hl
    cp 0x8a
    jr z,dzc_cancel
    ld a,l
    cp 3
    jr z,dzc_closed
    dec a
    jr nz,dzc_wait
    ld a,(DIRECT_AT_RXS+1)
    or a
    jr nz,dzc_queued_pop
    ld hl,(_line_buf)
    ld a,l
    cp 'r'
    jr nz,dzc_link
    ld a,h
    cp 'e'
    jr z,dzc_ready
dzc_link:
    ld a,l
    sub '0'
    cp 5
    jr nc,dzc_wait
    ld e,a
    ld a,h
    cp ','
    jr nz,dzc_wait
    ld hl,(_line_buf+2)
    ld bc,0x4f43            ; CO
    or a
    sbc hl,bc
    jr nz,dzc_wait
    pop hl
    ld a,e
    ld (_active_link),a
    ld l,1
    ret
dzc_wait:
    call _net_wait_frame
    pop hl
    jr dzc_loop
dzc_cancel:
    pop hl
    ld l,2
    ret
dzc_closed:
    pop hl
    xor a
    ld (_active_link),a
    ld l,a
    ret
dzc_ready:
    pop hl
    ld l,4
    ret
dzc_queued_pop:
    pop hl
dzc_queued:
    ld a,(_direct_ipd_link)
    ld (_active_link),a
    ld l,1
    ret
#endasm
}

uint8_t direct_read_payload_ovl(uint8_t *ctx) __z88dk_fastcall __naked
{
    (void)ctx;
#asm
    ei
    ld a,(_direct_intruder_link)
    inc a
    jr z,dzr_queue
    ld hl,(_direct_ipd_remaining)
    ld a,h
    or l
    jr nz,dzr_queue
    ld hl,_direct_intruder_link
    ld c,(hl)
    ld (hl),0xff
    ld a,(_direct_peer_valid)
    or a
    jr z,dzr_close
    push bc
    ld b,c
    ld hl,dzr_busy
    call dzp_send
    pop bc
dzr_close:
    ld b,0xff
    ld hl,_spectrum_net_at_cipclose
    call dz_link_cmd
    ld hl,150
    call _direct_wait_for_ok_ovl
dzr_queue:
    ld a,(_direct_rx_count)
    or a
    jr nz,dzr_pop
    ld a,(_direct_link_closed)
    ld hl,(_direct_ipd_remaining)
    or h
    or l
    jr nz,dzr_drained
    call _direct_drain_uart_ovl
    ld a,l
    or a
    call z,_direct_drain_uart_ovl
dzr_drained:
    call dz_drain_received
    ld a,(_direct_rx_count)
    or a
dzr_pop:
    jp nz,_netchesszx_asm_direct_pop
    ld a,(_direct_link_closed)
    or a
    ld l,0xfe
    ret nz
    ld l,0xfd
    ret
dzr_busy:
    defm "BUSY"
    defb 0
#endasm
}

uint8_t direct_send_text_ovl(uint8_t *ctx) __z88dk_fastcall __naked
{
    (void)ctx;
#asm
    ld a,(hl)
    inc hl
    ld h,(hl)
    ld l,a
    ld a,(_active_link)
    ld b,a
dzp_send:
    push hl
    ld c,0
dzp_length:
    ld a,(hl)
    or a
    jr z,dzp_guard
    ld a,c
    cp 62
    jr nc,dzp_guard
    inc hl
    inc c
    jr dzp_length
dzp_guard:
    push bc
    ld hl,4
    call _spectrum_net_guard_wait
    pop bc
    push bc
    inc c
    ld hl,dzp_cipsend
    call dz_link_cmd
    jr z,dzp_fail
    ld b,50
dzp_prompt:
    push bc
    call _direct_drain_uart_ovl
    pop bc
    ld a,l
    cp 4
    jr z,dzp_prompted
    cp 3
    jr z,dzp_fail
    djnz dzp_prompt
dzp_fail:
    pop bc
    pop hl
    ld l,0
    ret
dzp_prompted:
    pop bc
    pop hl
    ld a,c
    call dz_bytes
    ret z
    ld a,1
    ld hl,dzp_newline
    call dz_bytes
    ret z
    ld hl,150
    call _direct_wait_for_ok_ovl
    ld a,l
    or a
    ret nz
    call dz_drain_received
    call _direct_drain_uart_ovl
    ld a,l
    or a
    call z,_direct_drain_uart_ovl
    ld a,(_direct_link_closed)
    or a
    jr z,dzp_result
    ld a,(_direct_rx_count)
    or a
    jr z,dzp_result
    ld a,1
dzp_result:
    ld l,a
    ret
dzp_cipsend:
    defm "AT+CIPSEND"
    defb 0
dzp_newline:
    defb 10,0
#endasm
}
#endif /* DIRECT_AT_ASM */

#endif

#if defined(NETCHESSZX_SDCC_IY) && !defined(NETCHESSZX_HOST_TEST) && \
    (!defined(NETCHESSZX_SPECTRANEXT) || defined(DIRECT_OVL_DATA))
#include "spectrum/session/direct_handshake_ovl.c"

/* ctx[0..1] = payload, ctx[2] = 0 HELLO or 1 GAME START. */
uint8_t direct_handshake_ovl(uint8_t *ctx) __z88dk_fastcall
{
    return direct_handshake_apply_ovl(
        (const char *)((uint16_t)ctx[SPECTRUM_OVL_CTX_PTR_LO] |
                       ((uint16_t)ctx[SPECTRUM_OVL_CTX_PTR_HI] << 8)),
        ctx[2]);
}
#endif
