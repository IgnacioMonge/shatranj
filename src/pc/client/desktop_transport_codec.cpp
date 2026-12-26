#include "desktop_transport_codec.h"

extern "C" {
#include "common/mqtt/mqtt.h"
#include "common/session/session.h"
}

#include <QHostAddress>

#include <algorithm>
#include <iterator>
#include <limits>
#include <utility>

namespace {

QByteArray encodedPacket(size_t length, QByteArray packet)
{
    if (length == 0u || length > static_cast<size_t>(packet.size())) {
        return {};
    }
    packet.resize(static_cast<int>(length));
    return packet;
}

// Room letters C, D and E, in order; Spectrum mirrors them in
// mqtt_connect_ovl.c and setup_edit_line.asm.
constexpr const char *kMqttBrokerHosts[] = {
    "broker.hivemq.com", "test.mosquitto.org", "broker.emqx.io"};
constexpr char kFirstMqttBrokerLetter = 'C';

} // namespace

QStringList DesktopTransportCodec::mqttBrokerHosts()
{
    QStringList hosts;
    for (const char *host : kMqttBrokerHosts) hosts.append(QLatin1String(host));
    return hosts;
}

QString DesktopTransportCodec::mqttBrokerForRoom(const QString &room)
{
    if (room.size() < 2 || room.at(0) != QLatin1Char('N')) return {};
    const int index = room.at(1).unicode() - kFirstMqttBrokerLetter;
    if (index < 0 || index >= int(std::size(kMqttBrokerHosts))) return {};
    return QLatin1String(kMqttBrokerHosts[index]);
}

QChar DesktopTransportCodec::mqttRoomLetterForBroker(const QString &host)
{
    const int index = mqttBrokerHosts().indexOf(host);
    return index < 0 ? QChar() : QChar(kFirstMqttBrokerLetter + index);
}

bool DesktopTransportCodec::isMqttRoomSyntaxOk(const QString &room)
{
    if (room.size() != 6 || mqttBrokerForRoom(room).isEmpty()) return false;
    for (const QChar ch : room.sliced(2)) {
        const ushort c = ch.unicode();
        if ((c >= 'A' && c <= 'F') || (c >= '0' && c <= '9')) continue;
        return false;
    }
    return true;
}

bool DesktopTransportCodec::isDirectIpSyntaxOk(const QString &host)
{
    QHostAddress address;
    return address.setAddress(host) && address.protocol() == QAbstractSocket::IPv4Protocol && !address.isNull();
}

DesktopTransportCodec::DirectFeedResult DesktopTransportCodec::feedDirect(
    uint8_t linkId,
    const QByteArray &received,
    const std::function<void(const QByteArray &)> &deliver)
{
    DirectFeedResult result;
    QByteArray &buffer = directBuffers_[linkId];
    constexpr qsizetype kMaxLineBytes =
        static_cast<qsizetype>(SESSION_PAYLOAD_MAX);

    // DIRECT lines end at LF and CR is ignored wherever it appears, exactly as
    // the Spectrum receivers do: CRLF equals LF, a CR never reaches a payload,
    // and line limits count the bytes that remain.
    QByteArray data = received;
    data.replace("\r", "");

    const bool hadPending = !buffer.isEmpty();
    if (hadPending) {
        buffer.append(data);
    }
    const QByteArray &src = hadPending ? buffer : data;

    qsizetype consumed = 0;
    while (true) {
        const qsizetype eol = src.indexOf('\n', consumed);
        if (eol < 0) {
            break;
        }
        const qsizetype payloadLength = eol - consumed;
        if (payloadLength > kMaxLineBytes) {
            buffer.clear();
            result.overflow = true;
            return result;
        }

        if (payloadLength > 0) {
            deliver(QByteArray(src.constData() + consumed,
                               static_cast<int>(payloadLength)));
            result.delivered = true;
        }
        consumed = eol + 1;
    }

    const qsizetype leftover = src.size() - consumed;
    if (leftover > kMaxLineBytes) {
        buffer.clear();
        result.overflow = true;
        return result;
    }

    if (hadPending) {
        if (consumed != 0) {
            buffer.remove(0, consumed);
        }
    } else if (leftover > 0) {
        buffer = QByteArray(src.constData() + consumed,
                            static_cast<int>(leftover));
    } else {
        buffer.clear();
    }
    return result;
}

void DesktopTransportCodec::clearDirect(uint8_t linkId)
{
    directBuffers_.remove(linkId);
}

void DesktopTransportCodec::clearMqtt()
{
    mqttBuffer_.clear();
    mqttDiscardRemaining_ = 0u;
    mqttDiscardStage_ = MqttDiscardStage::Body;
    mqttDiscardTopicRemaining_ = 0u;
    mqttDiscardPacketId_ = 0u;
}

void DesktopTransportCodec::clear()
{
    directBuffers_.clear();
    clearMqtt();
}

QVector<DesktopTransportCodec::MqttFeedEvent>
DesktopTransportCodec::feedMqttOrdered(const QByteArray &data, bool *malformed)
{
    QVector<MqttFeedEvent> events;
    if (malformed != nullptr) {
        *malformed = false;
    }

    qsizetype consumed = 0;
    while (consumed < data.size()) {
        if (mqttDiscardRemaining_ != 0u) {
            if (mqttDiscardStage_ == MqttDiscardStage::Body) {
                const qsizetype skipped = std::min<qsizetype>(
                    mqttDiscardRemaining_, data.size() - consumed);
                mqttDiscardRemaining_ -= static_cast<uint32_t>(skipped);
                consumed += skipped;
            } else if (mqttDiscardStage_ == MqttDiscardStage::SkipTopic) {
                const qsizetype available = data.size() - consumed;
                const uint32_t limit = std::min<uint32_t>(
                    mqttDiscardRemaining_, mqttDiscardTopicRemaining_);
                const qsizetype skipped = std::min<qsizetype>(limit, available);
                mqttDiscardRemaining_ -= static_cast<uint32_t>(skipped);
                mqttDiscardTopicRemaining_ -= static_cast<uint16_t>(skipped);
                consumed += skipped;
                if (mqttDiscardTopicRemaining_ == 0u) {
                    mqttDiscardStage_ = MqttDiscardStage::PacketIdHi;
                }
            } else {
                const auto byte = static_cast<uint8_t>(data.at(consumed++));
                --mqttDiscardRemaining_;
                switch (mqttDiscardStage_) {
                case MqttDiscardStage::TopicLenHi:
                    mqttDiscardTopicRemaining_ = static_cast<uint16_t>(byte) << 8;
                    mqttDiscardStage_ = MqttDiscardStage::TopicLenLo;
                    break;
                case MqttDiscardStage::TopicLenLo:
                    mqttDiscardTopicRemaining_ =
                        static_cast<uint16_t>(mqttDiscardTopicRemaining_ | byte);
                    mqttDiscardStage_ = mqttDiscardTopicRemaining_ > 0u
                                            ? MqttDiscardStage::SkipTopic
                                            : MqttDiscardStage::PacketIdHi;
                    break;
                case MqttDiscardStage::PacketIdHi:
                    mqttDiscardPacketId_ = static_cast<uint16_t>(byte) << 8;
                    mqttDiscardStage_ = MqttDiscardStage::PacketIdLo;
                    break;
                case MqttDiscardStage::PacketIdLo:
                    mqttDiscardPacketId_ =
                        static_cast<uint16_t>(mqttDiscardPacketId_ | byte);
                    mqttDiscardStage_ = MqttDiscardStage::Body;
                    break;
                default:
                    mqttDiscardStage_ = MqttDiscardStage::Body;
                    break;
                }
            }
            if (mqttDiscardRemaining_ == 0u) {
                if (mqttDiscardStage_ == MqttDiscardStage::Body &&
                    mqttDiscardPacketId_ != 0u) {
                    events.append(MqttFeedEvent{QByteArray(), mqttDiscardPacketId_});
                }
                mqttDiscardStage_ = MqttDiscardStage::Body;
                mqttDiscardTopicRemaining_ = 0u;
                mqttDiscardPacketId_ = 0u;
            }
            continue;
        }
        int packetLength = mqttPacketLength();
        if (packetLength == 0) {
            mqttBuffer_.append(data.at(consumed++));
            packetLength = mqttPacketLength();
        }
        if (packetLength == 0) {
            continue;
        }
        if (packetLength < 0) {
            clearMqtt();
            if (malformed != nullptr) {
                *malformed = true;
            }
            return events;
        }
        if (packetLength > static_cast<int>(NETCHESSZX_MQTT_PACKET_MAX)) {
            const uint8_t qos =
                (static_cast<uint8_t>(mqttBuffer_.at(0)) >> 1) & 0x03u;
            mqttDiscardRemaining_ =
                static_cast<uint32_t>(packetLength - mqttBuffer_.size());
            mqttDiscardStage_ = qos == 1u ? MqttDiscardStage::TopicLenHi
                                          : MqttDiscardStage::Body;
            mqttDiscardTopicRemaining_ = 0u;
            mqttDiscardPacketId_ = 0u;
            mqttBuffer_.clear();
            continue;
        }
        const qsizetype copied = std::min<qsizetype>(
            packetLength - mqttBuffer_.size(), data.size() - consumed);
        mqttBuffer_.append(data.constData() + consumed, copied);
        consumed += copied;
        if (mqttBuffer_.size() == packetLength) {
            events.append(MqttFeedEvent{mqttBuffer_, 0u});
            mqttBuffer_.clear();
        }
    }
    return events;
}

QVector<QByteArray> DesktopTransportCodec::feedMqtt(
    const QByteArray &data,
    bool *malformed,
    QVector<uint16_t> *discardedQos1Ids)
{
    QVector<QByteArray> packets;
    const QVector<MqttFeedEvent> events = feedMqttOrdered(data, malformed);
    for (const MqttFeedEvent &event : events) {
        if (event.discardedQos1PacketId != 0u) {
            if (discardedQos1Ids != nullptr) {
                discardedQos1Ids->append(event.discardedQos1PacketId);
            }
        } else {
            packets.append(event.packet);
        }
    }
    return packets;
}

int DesktopTransportCodec::mqttPacketLength() const
{
    if (mqttBuffer_.size() < 2) {
        return 0;
    }
    uint32_t remaining = 0u;
    uint32_t multiplier = 1u;
    int headerLength = 1;
    for (int i = 1; i < mqttBuffer_.size() && i < 5; ++i) {
        const auto encoded = static_cast<unsigned char>(mqttBuffer_.at(i));
        remaining += static_cast<uint32_t>(encoded & 0x7fu) * multiplier;
        multiplier <<= 7;
        headerLength = i + 1;
        if ((encoded & 0x80u) == 0u) {
            const uint32_t total = static_cast<uint32_t>(headerLength) + remaining;
            if (total > static_cast<uint32_t>(NETCHESSZX_MQTT_PACKET_MAX) &&
                (static_cast<unsigned char>(mqttBuffer_.at(0)) & 0xf0u) != 0x30u) {
                return -1;
            }
            return static_cast<int>(total);
        }
    }
    if (mqttBuffer_.size() >= 5) {
        return -1;
    }
    return 0;
}

bool DesktopTransportCodec::decodeMqttPacket(const QByteArray &raw,
                                              MqttPacket *result)
{
    if (result == nullptr) {
        return false;
    }
    netchess_mqtt_packet_t packet = {};
    netchess_mqtt_parser_t parser = {};
    netchess_mqtt_parser_init(&parser);
    int parseResult = NETCHESSZX_MQTT_NEED_MORE;
    for (unsigned char byte : raw) {
        parseResult = netchess_mqtt_parser_feed(&parser, byte, &packet);
        if (parseResult == NETCHESSZX_MQTT_ERROR) {
            return false;
        }
    }
    if (parseResult == NETCHESSZX_MQTT_NEED_MORE) {
        return false;
    }

    *result = MqttPacket{};
    if (packet.type == NETCHESS_MQTT_CONNACK) {
        result->type = MqttPacketType::Connack;
    } else if (packet.type == NETCHESS_MQTT_SUBACK) {
        result->type = MqttPacketType::Suback;
    } else if (packet.type == NETCHESS_MQTT_UNSUBACK) {
        result->type = MqttPacketType::Unsuback;
    } else if (packet.type == NETCHESS_MQTT_PUBLISH) {
        result->type = MqttPacketType::Publish;
    }
    result->returnCode = packet.return_code;
    result->packetId = packet.packet_id;
    result->retained = packet.retain != 0u;
    result->topic = QByteArray(packet.topic);
    result->payload = QByteArray(reinterpret_cast<const char *>(packet.payload),
                                 packet.payload_len);
    return true;
}

uint16_t DesktopTransportCodec::mqttQos1PublishId(const QByteArray &raw)
{
    const auto byteAt = [&raw](qsizetype i) {
        return static_cast<unsigned>(static_cast<unsigned char>(raw.at(i)));
    };
    if (raw.size() < 2 || (byteAt(0) >> 4) != 0x3u ||
        ((byteAt(0) >> 1) & 0x3u) != 1u) {
        return 0u;
    }
    qsizetype remaining = 0;
    qsizetype pos = 1;
    for (int shift = 0;; shift += 7) {
        if (pos >= raw.size() || shift > 21) {
            return 0u;
        }
        const unsigned encoded = byteAt(pos++);
        remaining += static_cast<qsizetype>(encoded & 0x7fu) << shift;
        if ((encoded & 0x80u) == 0u) {
            break;
        }
    }
    const qsizetype end = pos + remaining;
    if (pos + 2 > raw.size() || pos + 2 > end) {
        return 0u;
    }
    const qsizetype idPos = pos + 2 + ((byteAt(pos) << 8) | byteAt(pos + 1));
    if (idPos + 2 > raw.size() || idPos + 2 > end) {
        return 0u;
    }
    return static_cast<uint16_t>((byteAt(idPos) << 8) | byteAt(idPos + 1));
}

QByteArray DesktopTransportCodec::encodeMqttConnect(
    const QByteArray &clientId,
    uint16_t keepAliveSeconds,
    const QByteArray &willTopic,
    const QByteArray &willPayload,
    bool retainWill)
{
    QByteArray packet(static_cast<int>(NETCHESSZX_MQTT_PACKET_MAX), '\0');
    const bool useWill = !willTopic.isEmpty();
    const size_t length = netchess_mqtt_encode_connect(
        reinterpret_cast<uint8_t *>(packet.data()),
        static_cast<size_t>(packet.size()),
        clientId.constData(),
        keepAliveSeconds,
        useWill ? willTopic.constData() : nullptr,
        useWill ? willPayload.constData() : nullptr,
        useWill && retainWill ? 1 : 0);
    return encodedPacket(length, std::move(packet));
}

QByteArray DesktopTransportCodec::encodeMqttSubscribe(uint16_t packetId,
                                                       const QByteArray &topic)
{
    QByteArray packet(static_cast<int>(NETCHESSZX_MQTT_PACKET_MAX), '\0');
    const size_t length = netchess_mqtt_encode_subscribe(
        reinterpret_cast<uint8_t *>(packet.data()),
        static_cast<size_t>(packet.size()), packetId, topic.constData(), 1);
    return encodedPacket(length, std::move(packet));
}

QByteArray DesktopTransportCodec::encodeMqttUnsubscribe(uint16_t packetId,
                                                         const QByteArray &topic)
{
    QByteArray packet(static_cast<int>(NETCHESSZX_MQTT_PACKET_MAX), '\0');
    const size_t length = netchess_mqtt_encode_unsubscribe(
        reinterpret_cast<uint8_t *>(packet.data()),
        static_cast<size_t>(packet.size()), packetId, topic.constData());
    return encodedPacket(length, std::move(packet));
}

QByteArray DesktopTransportCodec::encodeMqttPublish(uint16_t packetId,
                                                     const QByteArray &topic,
                                                     const QByteArray &payload,
                                                     bool retain)
{
    if (payload.size() > std::numeric_limits<uint16_t>::max()) {
        return {};
    }
    QByteArray packet(static_cast<int>(NETCHESSZX_MQTT_PACKET_MAX), '\0');
    const size_t length = netchess_mqtt_encode_publish(
        reinterpret_cast<uint8_t *>(packet.data()),
        static_cast<size_t>(packet.size()), packetId, topic.constData(),
        reinterpret_cast<const uint8_t *>(payload.constData()),
        static_cast<uint16_t>(payload.size()), 1, retain ? 1 : 0);
    return encodedPacket(length, std::move(packet));
}

QByteArray DesktopTransportCodec::encodeMqttPuback(uint16_t packetId)
{
    QByteArray packet(4, '\0');
    const size_t length = netchess_mqtt_encode_puback(
        reinterpret_cast<uint8_t *>(packet.data()),
        static_cast<size_t>(packet.size()), packetId);
    return encodedPacket(length, std::move(packet));
}

QByteArray DesktopTransportCodec::encodeMqttPing()
{
    QByteArray packet(4, '\0');
    const size_t length = netchess_mqtt_encode_pingreq(
        reinterpret_cast<uint8_t *>(packet.data()),
        static_cast<size_t>(packet.size()));
    return encodedPacket(length, std::move(packet));
}
