#include "common/session/session.h"

#include <stdio.h>
#include <string.h>

typedef char session_u8_tag_check[(sizeof(((SessionState *)0)->phase) == 1u)
                                      ? 1
                                      : -1];
typedef char session_action_capacity_check[(SESSION_ACTION_CAPACITY >= 5u)
                                               ? 1
                                               : -1];
typedef char session_payload_bound_check[(SESSION_PAYLOAD_MAX <= 255u) ? 1 : -1];
typedef char session_restore_workspace_check[
    (sizeof(SessionWorkspace) == SESSION_RESTORE_BYTES +
                                SESSION_CHAT_TEXT_MAX + 1u + 12u) ? 1 : -1];

static int failures;

uint8_t direct_session_step(SessionState *state,
                            const SessionEvent *event,
                            SessionWorkspace *workspace,
                            uint8_t *tx_scratch,
                            uint8_t tx_capacity,
                            SessionAction *actions,
                            uint8_t action_capacity)
{
    (void)state;
    (void)event;
    (void)workspace;
    (void)tx_scratch;
    (void)tx_capacity;
    (void)actions;
    (void)action_capacity;
    return 0u;
}

static void check(int ok, const char *label)
{
    if (!ok) {
        printf("FAIL: %s\n", label);
        ++failures;
    }
}

static SessionConfig direct_host_config(void)
{
    SessionConfig config;

    config.transport = SESSION_TRANSPORT_DIRECT;
    config.role = SESSION_ROLE_HOST;
    config.host_color = SESSION_COLOR_BLACK;
    config.session_id = 17u;
    return config;
}

static void test_init_and_reset(void)
{
    SessionConfig config = direct_host_config();
    SessionState state;

    check(session_init(&state, &config), "valid init");
    check(state.phase == SESSION_PHASE_IDLE, "initial phase");
    check(state.local_color == SESSION_COLOR_BLACK, "host color");
    check(state.session_id == 17u, "initial session id");
    check(state.next_tx_id == 1u, "initial tx id");

    state.phase = SESSION_PHASE_ACTIVE;
    state.deferred_decision = SESSION_DECISION_ACCEPT;
    state.peer_ready = 1u;
    state.timer_mask = 7u;
    session_reset(&state);
    check(state.phase == SESSION_PHASE_IDLE, "reset phase");
    check(state.deferred_decision == 0u && state.peer_ready == 0u,
          "reset readiness");
    check(state.timer_mask == 0u, "reset timers");
    check(state.config.transport == SESSION_TRANSPORT_DIRECT,
          "reset keeps config");

    config.transport = 9u;
    check(!session_init(&state, &config), "reject transport");
    config = direct_host_config();
    config.role = 9u;
    check(!session_init(&state, &config), "reject role");
    check(!session_init(0, &config), "reject null state");
    check(!session_init(&state, 0), "reject null config");
}

static void test_link_down_order_and_capacity(void)
{
    SessionConfig config = direct_host_config();
    SessionState state;
    SessionState before;
    SessionEvent event;
    SessionAction actions[SESSION_ACTION_CAPACITY];
    SessionWorkspace workspace;
    uint8_t count;

    check(session_init(&state, &config), "link-down init");
    state.link_up = 1u;
    state.phase = SESSION_PHASE_ACTIVE;
    state.deferred_decision = SESSION_DECISION_ACCEPT;
    state.peer_ready = 1u;
    state.pending_tx_kind = SESSION_REQUEST_MOVE;
    state.timer_mask = (uint8_t)((1u << SESSION_TIMER_TX_GUARD) |
                                 (1u << SESSION_TIMER_LIVENESS));
    event.type = SESSION_EV_LINK_DOWN;
    event.data.link.link_id = 3u;
    state.active_link = 3u;

    before = state;
    count = session_step(&state, &event, &workspace, 0, 0u, actions, 2u);
    check(count == 0u, "small action buffer rejected");
    check(memcmp(&state, &before, sizeof(state)) == 0,
          "capacity failure is atomic");

    count = session_step(&state, &event, &workspace, 0, 0u,
                         actions, SESSION_ACTION_CAPACITY);
    check(count == 3u, "link-down action count");
    check(actions[0].type == SESSION_ACT_TIMER_CANCEL &&
              actions[0].data.timer_cancel.timer_id == SESSION_TIMER_TX_GUARD,
          "cancel tx guard first");
    check(actions[1].type == SESSION_ACT_TIMER_CANCEL &&
              actions[1].data.timer_cancel.timer_id == SESSION_TIMER_LIVENESS,
          "cancel liveness second");
    check(actions[2].type == SESSION_ACT_SESSION_CHANGED &&
              actions[2].data.session.status == SESSION_CHANGED_ENDED,
          "ended last");
    check(state.phase == SESSION_PHASE_IDLE && state.link_up == 0u,
          "link-down resets session");
    check(session_step(&state, &event, &workspace, 0, 0u,
                       actions, SESSION_ACTION_CAPACITY) == 0u,
          "repeated link-down is idempotent");
}

static void test_invalid_and_local_tx_semantics(void)
{
    SessionConfig config = direct_host_config();
    SessionState state;
    SessionState before;
    SessionEvent event;
    SessionAction actions[SESSION_ACTION_CAPACITY];
    SessionWorkspace workspace;
    uint8_t rx[] = {'P', 'I', 'N', 'G'};

    check(session_init(&state, &config), "invalid-event init");
    before = state;
    event.type = 0xFFu;
    check(session_step(&state, &event, &workspace, 0, 0u,
                       actions, SESSION_ACTION_CAPACITY) == 0u,
          "reject unknown event");
    check(memcmp(&state, &before, sizeof(state)) == 0,
          "unknown event leaves state");

    event.type = SESSION_EV_TX_RESULT;
    event.data.tx.tx_id = 7u;
    event.data.tx.result = SESSION_TX_OK;
    check(session_step(&state, &event, &workspace, 0, 0u,
                       actions, SESSION_ACTION_CAPACITY) == 0u,
          "unsolicited local tx result ignored");
    check(state.phase == SESSION_PHASE_IDLE,
          "local tx result does not prove peer state");

    event.type = SESSION_EV_RX;
    event.data.rx.payload = rx;
    event.data.rx.length = sizeof(rx);
    event.data.rx.route = SESSION_ROUTE_DEFAULT;
    event.data.rx.flags = SESSION_RX_LIVE;
    event.data.rx.link_id = 1u;
    check(session_step(&state, &event, &workspace, 0, 0u,
                       actions, SESSION_ACTION_CAPACITY) == 0u,
          "unimplemented rx is bounded");
    check(memcmp(rx, "PING", sizeof(rx)) == 0, "rx input remains caller-owned");
}

typedef struct MqttFixture {
    SessionState state;
    SessionWorkspace workspace;
    uint8_t tx[SESSION_PAYLOAD_MAX + 1u];
    SessionAction actions[SESSION_ACTION_CAPACITY];
    uint8_t count;
} MqttFixture;

static uint8_t mqtt_run(MqttFixture *f, const SessionEvent *event)
{
    memset(f->actions, 0, sizeof(f->actions));
    f->count = session_step(&f->state, event, &f->workspace, f->tx,
                            sizeof(f->tx), f->actions,
                            SESSION_ACTION_CAPACITY);
    return f->count;
}

static uint8_t mqtt_has_action(const MqttFixture *f, uint8_t type, uint8_t id)
{
    uint8_t i;

    for (i = 0u; i < f->count; ++i) {
        if (f->actions[i].type != type) {
            continue;
        }
        if ((type == SESSION_ACT_TIMER_SET &&
             f->actions[i].data.timer_set.timer_id == id) ||
            (type == SESSION_ACT_TIMER_CANCEL &&
             f->actions[i].data.timer_cancel.timer_id == id) ||
            type == SESSION_ACT_SEND ||
            type == SESSION_ACT_REQUEST_DECISION) {
            return 1u;
        }
    }
    return 0u;
}

static void mqtt_expect_send(const MqttFixture *f, const char *text,
                             const char *label)
{
    uint8_t i;

    for (i = 0u; i < f->count; ++i) {
        if (f->actions[i].type == SESSION_ACT_SEND) {
            check(f->actions[i].data.send.length == strlen(text) &&
                      memcmp(f->actions[i].data.send.payload, text,
                             strlen(text)) == 0,
                  label);
            return;
        }
    }
    check(0, label);
}

static void mqtt_tx_ok(MqttFixture *f)
{
    SessionEvent ev;

    memset(&ev, 0, sizeof(ev));
    ev.type = SESSION_EV_TX_RESULT;
    ev.data.tx.tx_id = f->state.pending_tx_id;
    ev.data.tx.result = SESSION_TX_OK;
    mqtt_run(f, &ev);
}

static void mqtt_rx(MqttFixture *f, uint8_t route, const char *text)
{
    SessionEvent ev;

    memset(&ev, 0, sizeof(ev));
    ev.type = SESSION_EV_RX;
    ev.data.rx.payload = (const uint8_t *)text;
    ev.data.rx.length = (uint8_t)strlen(text);
    ev.data.rx.route = route;
    ev.data.rx.flags = SESSION_RX_LIVE;
    ev.data.rx.link_id = 1u;
    mqtt_run(f, &ev);
}

static void mqtt_ready_guest(MqttFixture *f)
{
    SessionConfig config;
    SessionEvent ev;

    memset(f, 0, sizeof(*f));
    config.transport = SESSION_TRANSPORT_MQTT;
    config.role = SESSION_ROLE_GUEST;
    config.host_color = SESSION_COLOR_UNKNOWN;
    config.session_id = 0u;
    check(session_init(&f->state, &config), "mqtt guest init");

    memset(&ev, 0, sizeof(ev));
    ev.type = SESSION_EV_LINK_UP;
    ev.data.link.link_id = 1u;
    mqtt_run(f, &ev);
    mqtt_rx(f, SESSION_ROUTE_META, "H W 77");
    mqtt_expect_send(f, "O B 77", "guest claims opposite seat");
    mqtt_tx_ok(f);
    mqtt_expect_send(f, "J 77", "guest announces join");
    mqtt_tx_ok(f);
    check(f->state.phase == SESSION_PHASE_READY &&
              (f->state.timer_mask & (uint8_t)(1u << SESSION_TIMER_CONTROL)) != 0u,
          "guest enters READY with join control timer");
}

static void test_mqtt_session_core_fixes(void)
{
    MqttFixture f;
    SessionEvent ev;
    char restore[SESSION_RESTORE_BYTES + 1u];
    char chunk[36];
    uint8_t retry;

    /* S-4: READY guest receiving RQ pauses JOIN re-announce timer and restores it on RN. */
    mqtt_ready_guest(&f);
    mqtt_rx(&f, SESSION_ROUTE_GAME, "RQ");
    check(mqtt_has_action(&f, SESSION_ACT_REQUEST_DECISION, 0u) &&
              mqtt_has_action(&f, SESSION_ACT_TIMER_CANCEL, SESSION_TIMER_CONTROL) &&
              (f.state.timer_mask & (uint8_t)(1u << SESSION_TIMER_CONTROL)) == 0u,
          "S-4: RQ cancels guest READY JOIN timer while prompt is open");

    memset(&ev, 0, sizeof(ev));
    ev.type = SESSION_EV_TIMEOUT;
    ev.data.timeout.timer_id = SESSION_TIMER_CONTROL;
    check(mqtt_run(&f, &ev) == 0u &&
              f.state.pending_control == SESSION_REQUEST_RESTORE,
          "S-4: prompt stays open without self-rejection");

    memset(&ev, 0, sizeof(ev));
    ev.type = SESSION_EV_USER_DECISION;
    ev.data.user.request_id = f.state.pending_request_id;
    ev.data.user.decision = SESSION_DECISION_REJECT;
    mqtt_run(&f, &ev);
    mqtt_expect_send(&f, "RN", "S-4: explicit reject sends RN");
    mqtt_tx_ok(&f);
    check(f.state.phase == SESSION_PHASE_READY &&
              (f.state.timer_mask & (uint8_t)(1u << SESSION_TIMER_CONTROL)) != 0u,
          "S-4: READY JOIN timer rearms after RN TX completes");

    mqtt_rx(&f, SESSION_ROUTE_GAME, "RQ");
    check((f.state.timer_mask & (uint8_t)(1u << SESSION_TIMER_CONTROL)) == 0u,
          "S-4: second RQ clears READY JOIN timer");
    mqtt_rx(&f, SESSION_ROUTE_GAME, "RN");
    check(f.state.phase == SESSION_PHASE_READY &&
              (f.state.timer_mask & (uint8_t)(1u << SESSION_TIMER_CONTROL)) != 0u,
          "S-4: READY JOIN timer rearms after remote cancel RN");

    /* S-11 & S-12: active guest session checks chat liveness and duplicate RA TX. */
    mqtt_rx(&f, SESSION_ROUTE_GAME, "GAME START");
    mqtt_expect_send(&f, "ACK GAME START", "guest acks game start");
    mqtt_tx_ok(&f);
    check(f.state.phase == SESSION_PHASE_ACTIVE, "guest becomes active");

    memset(&ev, 0, sizeof(ev));
    ev.type = SESSION_EV_LOCAL_REQUEST;
    ev.data.local.request = SESSION_REQUEST_DRAW;
    mqtt_run(&f, &ev);
    mqtt_expect_send(&f, "DRAW", "guest sends draw");
    mqtt_tx_ok(&f);
    for (retry = 0u; retry < SESSION_DIRECT_REPLY_RETRIES; ++retry) {
        memset(&ev, 0, sizeof(ev));
        ev.type = SESSION_EV_TIMEOUT;
        ev.data.timeout.timer_id = SESSION_TIMER_CONTROL;
        mqtt_run(&f, &ev);
        mqtt_tx_ok(&f);
    }
    memset(&ev, 0, sizeof(ev));
    ev.type = SESSION_EV_TIMEOUT;
    ev.data.timeout.timer_id = SESSION_TIMER_CONTROL;
    mqtt_run(&f, &ev);
    check((f.state.timer_mask & (uint8_t)(1u << SESSION_TIMER_CONTROL)) == 0u,
          "S-11: control retries stopped during human wait");

    memset(&ev, 0, sizeof(ev));
    ev.type = SESSION_EV_LOCAL_REQUEST;
    ev.data.local.request = SESSION_REQUEST_CHAT;
    ev.data.local.payload = (const uint8_t *)"ping";
    ev.data.local.length = 4u;
    mqtt_run(&f, &ev);
    mqtt_expect_send(&f, "CHAT ping", "S-11: chat accepted while waiting on draw");
    check((f.state.timer_mask & (uint8_t)(1u << SESSION_TIMER_LIVENESS)) == 0u,
          "S-11: chat TX cancels liveness until TX completes");
    mqtt_tx_ok(&f);
    check(mqtt_has_action(&f, SESSION_ACT_TIMER_SET, SESSION_TIMER_LIVENESS) &&
              (f.state.timer_mask & (uint8_t)(1u << SESSION_TIMER_LIVENESS)) != 0u,
          "S-11: chat TX rearms liveness when control timer is stopped");

    /* Also check S-12 on fresh READY->ACTIVE restore */
    mqtt_ready_guest(&f);
    memset(restore, 'A', SESSION_RESTORE_BYTES);
    restore[SESSION_RESTORE_BYTES] = '\0';
    mqtt_rx(&f, SESSION_ROUTE_GAME, "RQ");
    memset(&ev, 0, sizeof(ev));
    ev.type = SESSION_EV_USER_DECISION;
    ev.data.user.request_id = f.state.pending_request_id;
    ev.data.user.decision = SESSION_DECISION_ACCEPT;
    mqtt_run(&f, &ev);
    mqtt_expect_send(&f, "RY", "S-12: guest sends RY");
    mqtt_tx_ok(&f);
    memcpy(chunk, "RS00 ", 5u);
    memcpy(chunk + 5u, restore, 30u);
    chunk[35] = '\0';
    mqtt_rx(&f, SESSION_ROUTE_GAME, chunk);
    memcpy(chunk, "RS01 ", 5u);
    memcpy(chunk + 5u, restore + 30u, 30u);
    mqtt_rx(&f, SESSION_ROUTE_GAME, chunk);
    {
        uint8_t phase_byte = SESSION_PHASE_ACTIVE;
        memset(&ev, 0, sizeof(ev));
        ev.type = SESSION_EV_GAME_RESULT;
        ev.data.game.delivery_id = f.state.pending_request_id;
        ev.data.game.result = SESSION_GAME_ACCEPTED;
        ev.data.game.value = 1u;
        ev.data.game.detail = &phase_byte;
        ev.data.game.detail_length = 1u;
        mqtt_run(&f, &ev);
    }
    mqtt_expect_send(&f, "RA", "S-12: restore acceptance sends RA");
    mqtt_tx_ok(&f);

    memset(&ev, 0, sizeof(ev));
    ev.type = SESSION_EV_LOCAL_REQUEST;
    ev.data.local.request = SESSION_REQUEST_MOVE;
    ev.data.local.payload = (const uint8_t *)"e2e4";
    ev.data.local.length = 4u;
    mqtt_run(&f, &ev);
    mqtt_expect_send(&f, "MOVE 2 e2e4", "S-12: guest sends local move");
    mqtt_tx_ok(&f);

    memcpy(chunk, "RS00 ", 5u);
    memcpy(chunk + 5u, restore, 30u);
    mqtt_rx(&f, SESSION_ROUTE_GAME, chunk);
    mqtt_expect_send(&f, "RA", "S-12: duplicate chunk resends RA");
    mqtt_tx_ok(&f);
    check(f.state.pending_control == SESSION_REQUEST_MOVE &&
              f.state.pending_value == 2u,
          "S-12: duplicate RA completion preserves pending move");
    mqtt_rx(&f, SESSION_ROUTE_CONTROL, "ACK 2 e2e4");
    check(f.state.pending_control == 0u && f.state.current_ply == 2u,
          "S-12: peer ACK clears preserved move");

    /* Item 1 (MQTT): MOVE 1 during local RESET replies NACK 1 BUSY. */
    mqtt_ready_guest(&f);
    mqtt_rx(&f, SESSION_ROUTE_GAME, "GAME START");
    mqtt_tx_ok(&f);
    f.state.current_ply = 2u;
    memset(&ev, 0, sizeof(ev));
    ev.type = SESSION_EV_LOCAL_REQUEST;
    ev.data.local.request = SESSION_REQUEST_RESET;
    mqtt_run(&f, &ev);
    mqtt_expect_send(&f, "RESET", "item1 mqtt sends RESET");
    mqtt_tx_ok(&f);
    mqtt_rx(&f, SESSION_ROUTE_GAME, "MOVE 1 e2e4");
    mqtt_expect_send(&f, "NACK 1 BUSY", "item1 mqtt MOVE 1 during RESET replies BUSY");
    mqtt_tx_ok(&f);

    /* Item 2 (MQTT): MOVE 1 during WAIT_RA replies NACK 1 BUSY. */
    mqtt_ready_guest(&f);
    mqtt_rx(&f, SESSION_ROUTE_GAME, "GAME START");
    mqtt_tx_ok(&f);
    f.state.current_ply = 4u;
    memset(&ev, 0, sizeof(ev));
    ev.type = SESSION_EV_LOCAL_REQUEST;
    ev.data.local.request = SESSION_REQUEST_RESTORE;
    ev.data.local.value = 0u;
    ev.data.local.phase = SESSION_PHASE_ACTIVE;
    ev.data.local.payload = (const uint8_t *)restore;
    ev.data.local.length = SESSION_RESTORE_BYTES;
    mqtt_run(&f, &ev);
    mqtt_expect_send(&f, "RQ", "item2 mqtt sends RQ");
    mqtt_tx_ok(&f);
    mqtt_rx(&f, SESSION_ROUTE_GAME, "RY");
    mqtt_tx_ok(&f); /* RS00 */
    mqtt_tx_ok(&f); /* RS01 */
    mqtt_rx(&f, SESSION_ROUTE_GAME, "MOVE 1 e2e4");
    mqtt_expect_send(&f, "NACK 1 BUSY", "item2 mqtt MOVE 1 during WAIT_RA replies BUSY");
    mqtt_tx_ok(&f);

    /* Item 4 (MQTT): late ACK 1 e2e4 ignored during TAKEBACK 1; bare ACK 1 accepted. */
    mqtt_ready_guest(&f);
    mqtt_rx(&f, SESSION_ROUTE_GAME, "GAME START");
    mqtt_tx_ok(&f);
    f.state.current_ply = 1u;
    memset(&ev, 0, sizeof(ev));
    ev.type = SESSION_EV_LOCAL_REQUEST;
    ev.data.local.request = SESSION_REQUEST_TAKEBACK;
    ev.data.local.value = 1u;
    mqtt_run(&f, &ev);
    mqtt_expect_send(&f, "TAKEBACK 1", "item4 mqtt sends TAKEBACK 1");
    mqtt_tx_ok(&f);
    mqtt_rx(&f, SESSION_ROUTE_CONTROL, "ACK 1 e2e4");
    check(f.state.pending_control == SESSION_REQUEST_TAKEBACK &&
              f.state.pending_request_id == 0u,
          "item4 mqtt ignores ACK 1 e2e4 during TAKEBACK");
    mqtt_rx(&f, SESSION_ROUTE_CONTROL, "ACK 1");
    check(f.state.pending_request_id != 0u,
          "item4 mqtt accepts bare ACK 1 for TAKEBACK");

    /* Item 6 (MQTT): host remote BYE clears withdrawn_control so next START works. */
    {
        SessionConfig config;
        memset(&f, 0, sizeof(f));
        config.transport = SESSION_TRANSPORT_MQTT;
        config.role = SESSION_ROLE_HOST;
        config.host_color = SESSION_COLOR_WHITE;
        config.session_id = 77u;
        check(session_init(&f.state, &config), "item6 mqtt host init");
        memset(&ev, 0, sizeof(ev));
        ev.type = SESSION_EV_LINK_UP;
        ev.data.link.link_id = 1u;
        mqtt_run(&f, &ev);
        mqtt_tx_ok(&f); /* O W 77 */
        mqtt_tx_ok(&f); /* H W 77 */
        mqtt_rx(&f, SESSION_ROUTE_META, "J 77");
        mqtt_tx_ok(&f); /* live H W 77 -> READY */
        f.state.phase = SESSION_PHASE_ACTIVE;
        f.state.withdrawn_control = SESSION_REQUEST_RESET;
        mqtt_rx(&f, SESSION_ROUTE_CONTROL, "BYE");
        mqtt_tx_ok(&f); /* F B 77 -> mqtt_wait_for_peer */
        check(f.state.phase == SESSION_PHASE_HANDSHAKE &&
                  f.state.withdrawn_control == 0u &&
                  f.state.pending_control == 0u,
              "item6 mqtt remote BYE clears withdrawn_control");
    }
}

int main(void)
{
    test_init_and_reset();
    test_link_down_order_and_capacity();
    test_invalid_and_local_tx_semantics();
    test_mqtt_session_core_fixes();

    printf("session core sizes: config=%lu state=%lu event=%lu action=%lu workspace=%lu\n",
           (unsigned long)sizeof(SessionConfig),
           (unsigned long)sizeof(SessionState),
           (unsigned long)sizeof(SessionEvent),
           (unsigned long)sizeof(SessionAction),
           (unsigned long)sizeof(SessionWorkspace));
    check(sizeof(SessionConfig) <= 6u, "config size bound");
    check(sizeof(SessionState) <= 40u, "state size bound");
    check(sizeof(SessionEvent) <= 24u, "event size bound");
    check(sizeof(SessionAction) <= 24u, "action size bound");

    if (failures != 0) {
        printf("session core tests failed: %d\n", failures);
        return 1;
    }
    printf("session core tests ok\n");
    return 0;
}
