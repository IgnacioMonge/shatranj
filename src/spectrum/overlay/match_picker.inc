/* DIRECT-private guest UI. The snapshot reuses ROM argument scratch; peer
   identities use the dead post-boot overlay staging buffer in low RAM,
   never Page B or the Z80 stack. */
#include "spectrum/platform/input.h"
#include "common/ui_messages.h"
#include <stddef.h>

void match_picker_frame(void);
void match_picker_clear(void);
void match_picker_row(const char *line) __z88dk_fastcall;
void match_picker_finish(void);
void match_picker_cursor(uint8_t row) __z88dk_fastcall;

typedef char match_host_name_fits[
    sizeof(MATCH_SNAPSHOT->name) <= 25u ? 1 : -1];

struct match_picker_work {
    char identity[65];
    char line[29];
    uint8_t slots[SPXMATCH_MAX_PEERS];
    uint8_t locked[SPXMATCH_MAX_PEERS];  /* row's host requires a code */
    char *devices[SPXMATCH_MAX_PEERS];
    char storage[SPXMATCH_MAX_PEERS * 65u];
};
#ifdef NETCHESSZX_HOST_TEST
static struct match_picker_work match_picker_work;
#define MATCH_PICK_REVISION (*(uint16_t *)(MATCH_SAVED_NAME + 2))
#else
static __at(NETCHESSZX_LOWRAM_SPXN_OVERLAY_STAGE_ADDR)
    struct match_picker_work match_picker_work;
static __at(NETCHESSZX_LOWRAM_SPXN_MATCH_SAVED_NAME_ADDR + 2u)
    uint16_t match_pick_revision;
#define MATCH_PICK_REVISION match_pick_revision
#endif
/* The stage tail holds app_workspace, the VIEW 3D cache and the STJ2 INFO
   pair, live while Setup runs the picker. */
typedef char match_picker_work_fits[
    sizeof(struct match_picker_work) <=
        NETCHESSZX_LOWRAM_SPXN_OVERLAY_STAGE_SIZE -
        NETCHESSZX_LOWRAM_SPXN_APP_WORKSPACE_SIZE -
        NETCHESSZX_LOWRAM_SPXN_C3D_CACHE_SIZE -
        NETCHESSZX_LOWRAM_SPXN_STJ_INFO_SIZE ? 1 : -1];

#define MATCH_NO_SELECTION 255u
#define MATCH_PICK_CANCEL (-127)
#define MATCH_PICK_CHANGED (-126)
/* Guest cancellation keeps the cartridge name. Its unused saved-name tail
   holds picker state across GUI overlay calls; byte 0 stays MATCH_NAME_KEEP. */
#define MATCH_PICK_REV_LO MATCH_SAVED_NAME[2]
#define MATCH_PICK_REV_HI MATCH_SAVED_NAME[3]
#define MATCH_PICK_PENDING (((uint8_t *)MATCH_SAVED_NAME)[4])

/* BUSY stays 16-bit; only completed replies and driver errors are narrowed. */
static int8_t match_picker_step(void)
{
    int16_t result = spxmatch_read(MATCH_SNAPSHOT);

    if (result == SPXMATCH_BUSY)
        return --MATCH_PICK_PENDING ? 0 : SPXN_EROM;
    MATCH_PICK_PENDING = 0u;
    return result;
}

static int8_t match_picker_reply(void)
{
    int8_t result;

    /* The first check is immediate; subsequent checks follow waited frames. */
    MATCH_PICK_PENDING = MATCH_REPLY_FRAMES + 1u;
    for (;;) {
        result = match_picker_step();
        if (!MATCH_PICK_PENDING) return result;
        if (spectrum_input_pending_event == DIRECT_KEY_CANCEL) {
            (void)spectrum_key_poll();
            MATCH_PICK_PENDING = 0u;
            return MATCH_PICK_CANCEL;
        }
        net_wait_frame();
    }
}

static int8_t match_picker_poll(void)
{
    int8_t stage = (int8_t)match_poll();
    if (stage == SPXN_OK) MATCH_PICK_PENDING = MATCH_REPLY_FRAMES;
    return stage;
}

static int8_t match_picker_peer(uint8_t slot) __z88dk_fastcall
{
    int8_t result = spxmatch_select(MATCH_SOCKET, SPXMATCH_CMD_GET_PEER,
                                    slot, MATCH_PICK_REVISION, 0);
    if (result == SPXN_OK) result = match_picker_reply();
    if (result >= 0 && MATCH_SNAPSHOT->revision != MATCH_PICK_REVISION)
        return MATCH_PICK_CHANGED;
    return result;
}

/* The ASM formatter shares the SDK snapshot layout, checked at compile time. */
typedef char match_snapshot_layout[
    offsetof(struct spxmatch_snapshot, device) == 4u &&
    offsetof(struct spxmatch_snapshot, name) == 69u &&
    offsetof(struct spxmatch_snapshot, requires_code) == 93u ? 1 : -1];
#ifndef NETCHESSZX_HOST_TEST
uint8_t match_picker_label(char *line, const struct spxmatch_snapshot *snapshot) __z88dk_callee;
#else
/* A row descriptor is row index followed by 27 characters and NUL. */
uint8_t match_picker_label(char *line, const struct spxmatch_snapshot *snapshot)
{
    const char *name = snapshot->name;
    uint8_t n = 0u;
    const char *role;
    uint8_t i;

    while (name[n]) ++n;
    /* Protected hosts are listed only once a joining code is typed. */
    if (!snapshot->device[0] || n < 5u ||
        (snapshot->requires_code && !netchesszx_match_code[0]))
        return 0u;
    n -= 4u;
    role = name + n;
    if (role[0] != ' ' || role[1] != '(' || role[3] != ')' ||
        (role[2] != 'W' && role[2] != 'B')) return 0u;
    /* The SDK bounds names to 23 bytes, so the host part is at most 19. */
    for (i = 0u; i < n; ++i) {
        char c = name[i];
        line[i + 1u] = c >= 32 && c <= 126 ? c : '?';
    }
    for (; i < 22u; ++i) line[i + 1u] = ' ';
    if (snapshot->requires_code) line[22] = '*';
    (void)spectrum_append_text(line + 23, role[2] == 'W' ? "WHITE" : "BLACK");
    return 1u;
}

#endif

uint8_t netchesszx_setup_nav_key_alias(uint8_t key) __z88dk_fastcall;

static uint8_t match_guest_pick(void)
{
    uint8_t count = 0u;
    uint8_t selected = MATCH_NO_SELECTION;
    uint8_t first = 1u;
    uint8_t refresh = 1u;
    uint8_t ticks = 0u;
    int8_t stage;

    match_picker_work.identity[0] = '\0';
    MATCH_SAVED_NAME[0] = MATCH_NAME_KEEP;
    MATCH_PICK_REVISION = 0u;
    if (!match_host_open()) return 0u;
    match_picker_frame();
    stage = match_picker_reply();
    for (;;) {
        uint8_t key;

        if (MATCH_PICK_PENDING)
            /* Keep queued keys until a changed list has been rebuilt. */
            stage = refresh ? match_picker_reply() : match_picker_step();
        if (stage == MATCH_PICK_CHANGED) {
            refresh = 1u;
            stage = match_picker_poll();
            continue;
        }
        if (stage == MATCH_PICK_CANCEL) break;
        /* Only stages 0..3 continue; negative driver errors also exit. */
        if ((uint8_t)stage >= SPXMATCH_STAGE_CANCELLED) {
            match_host_cancel();
            return 0u;
        }
        if (stage == SPXMATCH_STAGE_CONNECTED) {
            (void)direct_close_ovl();
            return SPECTRUM_LINK_NOT_HOST;
        }
        if (!MATCH_PICK_PENDING && (uint8_t)stage < 2u &&
            (refresh || MATCH_PICK_REVISION != MATCH_SNAPSHOT->revision)) {
            uint8_t limit = MATCH_SNAPSHOT->count;
            uint8_t slot;
            char *device = match_picker_work.storage;

            if (selected != MATCH_NO_SELECTION)
                (void)spectrum_append_text(match_picker_work.identity,
                                           match_picker_work.devices[selected]);
            MATCH_PICK_REVISION = MATCH_SNAPSHOT->revision;
            selected = MATCH_NO_SELECTION;
            count = 0u;
            match_picker_clear();
            for (slot = 0u; slot < limit; ++slot) {
                stage = match_picker_peer(slot);
                if (stage < 0) break;
                if (!match_picker_label(match_picker_work.line, MATCH_SNAPSHOT))
                    continue;
                match_picker_work.slots[count] = slot;
                match_picker_work.locked[count] = MATCH_SNAPSHOT->requires_code;
                match_picker_work.devices[count] = device;
                device = spectrum_append_text(device, MATCH_SNAPSHOT->device) + 1;
                match_picker_work.line[0] = (char)count;
                match_picker_row(match_picker_work.line);
                if (first || spectrum_streq(match_picker_work.identity,
                                            MATCH_SNAPSHOT->device)) {
                    selected = count;
                    first = 0u;
                }
                ++count;
            }
            if (stage < 0) continue;
            if (count == 0u) {
                first = 1u;
                match_picker_row("\0NO HOSTS AVAILABLE");
            }
            match_picker_finish();
            if (selected == MATCH_NO_SELECTION) match_picker_work.identity[0] = '\0';
            else match_picker_cursor(selected);
            refresh = 0u;
            ticks = DIRECT_REARM_FRAMES;
        }
        key = spectrum_key_poll();
        if (key == DIRECT_KEY_CANCEL) break;
        if (!refresh && (uint8_t)stage < 2u && count != 0u) {
            /* Setup's resident alias: 7/q up, 6/a down. */
            key = netchesszx_setup_nav_key_alias(key);
            if ((uint8_t)(key - 0x81u) < 2u) {
                uint8_t next = selected == MATCH_NO_SELECTION ? 0u :
                    (uint8_t)(selected + (key == 0x81u ? -1 : 1));
                if (next < count) {
                    match_picker_cursor(selected);
                    selected = next;
                    match_picker_cursor(selected);
                }
            } else if ((key == 13u || key == 32u) && selected != MATCH_NO_SELECTION) {
                spectrum_input_suppress_until_release(key);
                /* An outstanding poll answers first: its stage 3 (another
                   guest picked this one) or a failure goes to the loop top,
                   and a changed list repaints before a fresh activation. */
                if (MATCH_PICK_PENDING) stage = match_picker_reply();
                if ((uint8_t)stage < 2u &&
                    MATCH_SNAPSHOT->revision == MATCH_PICK_REVISION) {
                    spectrum_gui_notify_persistent(NETCHESSZX_UI_PHASE_CONNECTING);
                    stage = spxmatch_select(MATCH_SOCKET, SPXMATCH_CMD_CONNECT,
                                            match_picker_work.slots[selected],
                                            MATCH_PICK_REVISION,
                                            netchesszx_match_code);
                    if (stage == SPXN_OK) stage = match_picker_reply();
                    /* 2 pairing or 3 paired: the join waits on this reply. */
                    if ((uint8_t)(stage - 2) < 2u) return 1u;
                    /* Refused with the lobby kept (stage 0 or 1): a protected
                       host stays listed with WRONG CODE (its other refusals,
                       busy or gone, cannot be told apart); a public one
                       fails as before, back to Setup. */
                    if ((uint8_t)stage < 2u) {
                        if (!match_picker_work.locked[selected])
                            stage = SPXMATCH_STAGE_ERROR;
                        else
                            spectrum_gui_notify(NETCHESSZX_UI_ERROR_WRONG_CODE, 1u);
                    }
                }
                continue;
            }
        }
        net_wait_frame();
        if (ticks != 0u) --ticks;
        else if (!MATCH_PICK_PENDING) {
            stage = match_picker_poll();
            ticks = DIRECT_REARM_FRAMES - 1u;
        }
    }
    match_host_cancel();
    return SPECTRUM_LINK_CANCELLED;
}

/* After the game panels: the picker's CONNECT answered 2 or 3 and that
   reply is still the mailbox's, so the wait reads it before any poll. */
static uint8_t match_guest_join(void)
{
    uint8_t result;

    MATCH_SAVED_NAME[0] = MATCH_NAME_JOIN;
    MATCH_PHASE = MATCH_PHASE_POLL;
    result = match_host_wait();
    if (result == 0u) match_host_cancel();
    return result;
}
