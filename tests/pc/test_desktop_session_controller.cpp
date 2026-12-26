#include "check.h"
#include "pc/client/desktop_session_controller.h"

#include <QCoreApplication>
#include <QElapsedTimer>

#include <cstdio>

int main(int argc, char **argv)
{
    QCoreApplication app(argc, argv);
    DesktopSessionController controller;
    DesktopSessionController::Callbacks callbacks;
    int sends = 0;
    int sideChanges = 0;
    int sessionChanges = 0;
    uint8_t lastSessionStatus = SESSION_CHANGED_READY;
    uint8_t lastSessionEndReason = SESSION_END_REASON_NONE;
    bool mqttTransportReady = true;
    DesktopSessionController::Mode lastMode =
        DesktopSessionController::Mode::Mqtt;

    callbacks.send = [&](DesktopSessionController::Mode mode,
                         const SessionAction &, const QByteArray &payload) {
        lastMode = mode;
        ++sends;
        return !payload.isEmpty();
    };
    callbacks.mqttTransportReady = [&]() {
        return mqttTransportReady;
    };
    callbacks.sideChanged = [&](DesktopSessionController::Mode mode,
                                uint8_t, uint16_t) {
        if (mode == DesktopSessionController::Mode::Mqtt) {
            ++sideChanges;
            mqttTransportReady = false;
        }
    };
    callbacks.error = [&](const QString &) {
        ++failures;
    };
    callbacks.sessionChanged = [&](uint8_t status, uint8_t endReason) {
        ++sessionChanges;
        lastSessionStatus = status;
        lastSessionEndReason = endReason;
    };
    controller.setCallbacks(callbacks);

    check(controller.initializeDirect(SESSION_ROLE_HOST, SESSION_COLOR_WHITE),
          "initialize direct");
    check(controller.linkUp(1u), "direct link produces actions");
    check(sends > 0 && lastMode == DesktopSessionController::Mode::Direct,
          "direct send callback");
    check(controller.linkDown(1u), "direct transport loss produces actions");
    check(sessionChanges == 1 &&
              lastSessionStatus == SESSION_CHANGED_ENDED &&
              lastSessionEndReason == SESSION_END_REASON_TRANSPORT_LOST,
          "direct transport loss forwards ended session callback");

    sends = 0;
    check(controller.initializeMqtt(SESSION_ROLE_GUEST,
                                    SESSION_COLOR_UNKNOWN, 0u),
          "initialize MQTT");
    check(!controller.linkUp(1u), "MQTT guest link-up has no send");
    check(controller.receiveMqtt(
              1u, QByteArray("netchesszx/v1/ROOM/meta"), false,
              QByteArray("H W 77")),
          "MQTT live host accepted");
    check(sideChanges == 1 && sends == 0,
          "side-dependent send deferred until transport ready");
    mqttTransportReady = true;
    check(controller.pump() && sends == 2,
          "deferred MQTT send resumes with original result flow");
    check(!controller.receiveMqtt(1u, QByteArray("invalid/topic"), false,
                                  QByteArray("payload")),
          "reject unknown MQTT route");
    sends = 0;
    check(controller.initializeDirect(SESSION_ROLE_GUEST,
                                      SESSION_COLOR_UNKNOWN) &&
              controller.linkUp(2u) && sends > 0 &&
              lastMode == DesktopSessionController::Mode::Direct,
          "controller switches from MQTT back to a fresh direct session");

    DesktopSessionController interrupted;
    DesktopSessionController::Callbacks interruptedCallbacks;
    bool interruptedReady = true;
    bool dropOnSend = false;
    int interruptedSends = 0;
    interruptedCallbacks.mqttTransportReady = [&]() {
        return interruptedReady;
    };
    interruptedCallbacks.sideChanged =
        [&](DesktopSessionController::Mode, uint8_t, uint16_t) {
            interruptedReady = false;
        };
    bool dropResult = false;
    int reentrantEnds = 0;
    interruptedCallbacks.sessionChanged = [&](uint8_t status, uint8_t) {
        if (status == SESSION_CHANGED_ENDED) {
            ++reentrantEnds;
        }
    };
    interruptedCallbacks.send =
        [&](DesktopSessionController::Mode, const SessionAction &,
            const QByteArray &) {
            ++interruptedSends;
            if (dropOnSend) {
                dropResult = interrupted.linkDown(1u);
            }
            return true;
        };
    interrupted.setCallbacks(interruptedCallbacks);
    check(interrupted.initializeMqtt(SESSION_ROLE_GUEST,
                                     SESSION_COLOR_UNKNOWN, 0u) &&
              !interrupted.linkUp(1u) &&
              interrupted.receiveMqtt(
                  1u, QByteArray("netchesszx/v1/ROOM/meta"), false,
                  QByteArray("H W 77")),
          "initialize interrupted MQTT batch");
    interruptedReady = true;
    dropOnSend = true;
    (void)interrupted.pump();
    const int sendsAfterDrop = interruptedSends;
    check(sendsAfterDrop == 1 && dropResult && reentrantEnds == 1,
          "re-entrant link-down returns true and emits SESSION_CHANGED_ENDED once");
    dropOnSend = false;
    check(!interrupted.pump() && interruptedSends == sendsAfterDrop,
          "invalidated MQTT batch and followups are not resumed");

    // S-8: isDeliveryPending becomes false once control timeout sends NACK TIMEOUT.
    DesktopSessionController timedOut;
    DesktopSessionController::Callbacks timeoutCallbacks;
    uint8_t seenDeliveryId = 0u;
    QByteArray timeoutSent;
    timeoutCallbacks.send =
        [&](DesktopSessionController::Mode, const SessionAction &,
            const QByteArray &payload) {
            timeoutSent.append(payload);
            return true;
        };
    timeoutCallbacks.game =
        [&](DesktopSessionController::Mode, uint8_t kind, uint8_t deliveryId,
            uint16_t, const QByteArray &, QVector<DesktopSessionFollowup> &) {
            if (kind == SESSION_DELIVER_REMOTE_MOVE) {
                seenDeliveryId = deliveryId;
            }
        };
    timedOut.setCallbacks(timeoutCallbacks);
    check(timedOut.initializeDirect(SESSION_ROLE_GUEST,
                                    SESSION_COLOR_UNKNOWN) &&
              timedOut.linkUp(1u),
          "S-8 init direct guest");
    timedOut.receiveDirect(1u, QByteArrayLiteral("HELLO DIRECT HOST WHITE=HOST"));
    timedOut.pump();
    timedOut.receiveDirect(1u, QByteArrayLiteral("GAME START WHITE=HOST"));
    timedOut.pump();
    timedOut.receiveDirect(1u, QByteArrayLiteral("MOVE 1 e2e4"));
    timedOut.pump();
    check(seenDeliveryId != 0u && timedOut.isDeliveryPending(seenDeliveryId),
          "S-8 delivery pending while remote move awaits result");
    QElapsedTimer deadlineWait;
    deadlineWait.start();
    while (!timeoutSent.contains("NACK 1 TIMEOUT") && deadlineWait.elapsed() < 4000) {
        QCoreApplication::processEvents(QEventLoop::AllEvents, 20);
    }
    check(timeoutSent.contains("NACK 1 TIMEOUT") &&
              !timedOut.isDeliveryPending(seenDeliveryId) &&
              !timedOut.isDeliveryPending(0u),
          "S-8 control timeout clears pending deliveryId");

    if (failures != 0) {
        return 1;
    }
    std::printf("desktop session controller tests ok\n");
    return 0;
}
