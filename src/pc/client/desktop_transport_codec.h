#ifndef NETCHESSZX_PC_DESKTOP_TRANSPORT_CODEC_H
#define NETCHESSZX_PC_DESKTOP_TRANSPORT_CODEC_H

#include <QByteArray>
#include <QHash>
#include <QString>
#include <QStringList>
#include <QVector>

#include <cstdint>
#include <functional>

class DesktopTransportCodec final {
public:
    static bool isMqttRoomSyntaxOk(const QString &room);
    // The room's second letter names its broker (docs/wire-contract.md):
    // C HiveMQ, D Mosquitto, E EMQX. Hosts in letter order; an empty host or
    // a null letter for anything else.
    static QStringList mqttBrokerHosts();
    static QString mqttBrokerForRoom(const QString &room);
    static QChar mqttRoomLetterForBroker(const QString &host);
    static bool isDirectIpSyntaxOk(const QString &host);

    struct DirectFeedResult {
        bool delivered = false;
        bool overflow = false;
    };

    enum class MqttPacketType {
        Other,
        Connack,
        Publish,
        Suback,
        Unsuback
    };

    struct MqttPacket {
        MqttPacketType type = MqttPacketType::Other;
        uint8_t returnCode = 0u;
        uint16_t packetId = 0u;
        bool retained = false;
        QByteArray topic;
        QByteArray payload;
    };

    DirectFeedResult feedDirect(
        uint8_t linkId,
        const QByteArray &data,
        const std::function<void(const QByteArray &)> &deliver);
    void clearDirect(uint8_t linkId);
    void clearMqtt();
    void clear();

    struct MqttFeedEvent {
        QByteArray packet;
        uint16_t discardedQos1PacketId = 0u;
    };

    QVector<MqttFeedEvent> feedMqttOrdered(const QByteArray &data,
                                           bool *malformed);
    QVector<QByteArray> feedMqtt(const QByteArray &data,
                                 bool *malformed,
                                 QVector<uint16_t> *discardedQos1Ids = nullptr);
    static bool decodeMqttPacket(const QByteArray &raw, MqttPacket *packet);
    // Packet id of a QoS 1 PUBLISH whose header, topic and id fit in raw; 0 otherwise.
    static uint16_t mqttQos1PublishId(const QByteArray &raw);

    static QByteArray encodeMqttConnect(const QByteArray &clientId,
                                        uint16_t keepAliveSeconds,
                                        const QByteArray &willTopic = QByteArray(),
                                        const QByteArray &willPayload = QByteArray(),
                                        bool retainWill = false);
    static QByteArray encodeMqttSubscribe(uint16_t packetId,
                                          const QByteArray &topic);
    static QByteArray encodeMqttUnsubscribe(uint16_t packetId,
                                            const QByteArray &topic);
    static QByteArray encodeMqttPublish(uint16_t packetId,
                                        const QByteArray &topic,
                                        const QByteArray &payload,
                                        bool retain);
    static QByteArray encodeMqttPuback(uint16_t packetId);
    static QByteArray encodeMqttPing();

private:
    int mqttPacketLength() const;

    enum class MqttDiscardStage : uint8_t {
        Body,
        TopicLenHi,
        TopicLenLo,
        SkipTopic,
        PacketIdHi,
        PacketIdLo,
    };

    QHash<uint8_t, QByteArray> directBuffers_;
    QByteArray mqttBuffer_;
    uint32_t mqttDiscardRemaining_ = 0u;
    MqttDiscardStage mqttDiscardStage_ = MqttDiscardStage::Body;
    uint16_t mqttDiscardTopicRemaining_ = 0u;
    uint16_t mqttDiscardPacketId_ = 0u;
};

#endif
