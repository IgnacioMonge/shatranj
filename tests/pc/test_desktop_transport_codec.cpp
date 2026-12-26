#include "pc/client/desktop_transport_codec.h"

extern "C" {
#include "common/session/session.h"
}

#include <QByteArray>
#include <QVector>

#include <cstdio>

namespace {

bool check(bool condition, const char *message)
{
    if (!condition) {
        std::fprintf(stderr, "FAIL: %s\n", message);
    }
    return condition;
}

bool testDirectFraming()
{
    DesktopTransportCodec codec;
    QVector<QByteArray> lines;
    auto deliver = [&lines](const QByteArray &line) { lines.append(line); };

    const auto first = codec.feedDirect(7u, QByteArray("HEL"), deliver);
    const auto second = codec.feedDirect(7u, QByteArray("LO\r\n\nWORLD\n"), deliver);
    bool ok = check(!first.delivered && !first.overflow, "fragment must wait") &&
              check(second.delivered && !second.overflow, "complete lines expected") &&
              check(lines == QVector<QByteArray>({"HELLO", "WORLD"}),
                    "CRLF and empty-line handling");

    const QByteArray oversized(SESSION_PAYLOAD_MAX + 1, 'x');
    const auto overflow = codec.feedDirect(8u, oversized, deliver);
    ok = check(overflow.overflow, "oversized direct line rejected") && ok;

    // CR is ignored anywhere, as on the Spectrum: both ends read the same
    // payload and a CR never counts toward the line limit.
    lines.clear();
    const auto interior = codec.feedDirect(
        10u, QByteArray("MNAME PE\rPE\n\r\n\r"), deliver);
    ok = check(interior.delivered && !interior.overflow &&
                   lines == QVector<QByteArray>({"MNAME PEPE"}),
               "interior and stray CR are ignored like the Spectrum") && ok;
    lines.clear();
    const QByteArray full(SESSION_PAYLOAD_MAX, 'y');
    const auto fullBody = codec.feedDirect(11u, full + QByteArray("\r\r"), deliver);
    const auto fullEnd = codec.feedDirect(11u, QByteArray("\n"), deliver);
    ok = check(!fullBody.overflow && fullEnd.delivered && !fullEnd.overflow &&
                   lines == QVector<QByteArray>({full}),
               "CR before a split LF does not overflow a full line") && ok;

    QByteArray burst;
    QVector<QByteArray> burstLines;
    QVector<QByteArray> expected;
    for (int i = 0; i < 256; ++i) {
        const QByteArray line = QByteArray("CHAT ") + QByteArray::number(i);

        expected.append(line);
        burst.append(line);
        burst.append('\n');
    }
    const auto burstResult = codec.feedDirect(
        9u, burst + QByteArray("PART"),
        [&burstLines](const QByteArray &line) { burstLines.append(line); });
    ok = check(burstResult.delivered && !burstResult.overflow &&
                   burstLines == expected,
               "coalesced direct burst preserves every frame") && ok;
    const auto tailResult = codec.feedDirect(
        9u, QByteArray("IAL\n"),
        [&burstLines](const QByteArray &line) { burstLines.append(line); });
    expected.append(QByteArray("PARTIAL"));
    ok = check(tailResult.delivered && !tailResult.overflow &&
                   burstLines == expected,
               "direct burst preserves its fragmented tail") && ok;
    return ok;
}

bool testMqttFramingAndDecode()
{
    DesktopTransportCodec codec;
    const QByteArray encoded = DesktopTransportCodec::encodeMqttPublish(
        42u, QByteArray("netchesszx/v1/ROOM/w2b"), QByteArray("M 1 e2e4"), true);
    if (!check(!encoded.isEmpty(), "publish encoding")) {
        return false;
    }

    bool malformed = false;
    QVector<QByteArray> packets = codec.feedMqtt(encoded.left(2), &malformed);
    bool ok = check(packets.isEmpty() && !malformed, "fragmented MQTT packet waits");
    packets = codec.feedMqtt(encoded.mid(2), &malformed);
    ok = check(packets.size() == 1 && !malformed, "MQTT packet completed") && ok;

    DesktopTransportCodec::MqttPacket packet;
    ok = check(DesktopTransportCodec::decodeMqttPacket(packets.value(0), &packet),
               "publish decoding") && ok;
    ok = check(packet.type == DesktopTransportCodec::MqttPacketType::Publish,
               "publish type") && ok;
    ok = check(packet.packetId == 42u && packet.retained,
               "publish metadata") && ok;
    ok = check(packet.topic == "netchesszx/v1/ROOM/w2b" &&
               packet.payload == "M 1 e2e4", "publish contents") && ok;

    const QByteArray emptyRetained = DesktopTransportCodec::encodeMqttPublish(
        43u, QByteArray("netchesszx/v1/ROOM/meta"), QByteArray(), true);
    ok = check(!emptyRetained.isEmpty() &&
                   DesktopTransportCodec::decodeMqttPacket(emptyRetained, &packet) &&
                   packet.type == DesktopTransportCodec::MqttPacketType::Publish &&
                   packet.retained &&
                   packet.topic == "netchesszx/v1/ROOM/meta" &&
                   packet.payload.isEmpty(),
               "empty retained publish clears metadata") && ok;

    const QByteArray unsuback = QByteArray::fromHex("b002002b");
    ok = check(DesktopTransportCodec::decodeMqttPacket(unsuback, &packet),
               "UNSUBACK decoding") && ok;
    ok = check(packet.type == DesktopTransportCodec::MqttPacketType::Unsuback &&
                   packet.packetId == 43u,
               "UNSUBACK metadata") && ok;

    DesktopTransportCodec burstCodec;
    QByteArray burst;
    QVector<QByteArray> expectedPackets;
    for (uint16_t packetId = 1u; packetId <= 256u; ++packetId) {
        const QByteArray puback =
            DesktopTransportCodec::encodeMqttPuback(packetId);

        expectedPackets.append(puback);
        burst.append(puback);
    }
    const QByteArray partial =
        DesktopTransportCodec::encodeMqttPuback(257u);
    packets = burstCodec.feedMqtt(burst + partial.left(1), &malformed);
    ok = check(packets == expectedPackets && !malformed,
               "coalesced MQTT burst preserves every packet") && ok;
    packets = burstCodec.feedMqtt(partial.mid(1), &malformed);
    ok = check(packets == QVector<QByteArray>({partial}) && !malformed,
               "MQTT burst preserves its fragmented tail") && ok;

    const QByteArray malformedLength = QByteArray::fromHex("3080808080");
    packets = codec.feedMqtt(malformedLength, &malformed);
    ok = check(packets.isEmpty() && malformed,
               "malformed remaining length rejected") && ok;

    DesktopTransportCodec mixedCodec;
    packets = mixedCodec.feedMqtt(encoded + malformedLength, &malformed);
    ok = check(packets == QVector<QByteArray>({encoded}) && malformed,
               "valid MQTT packets survive a later malformed length") && ok;
    return ok;
}

// A QoS 1 PUBLISH too large to decode still yields its packet id for PUBACK.
bool testQos1PublishId()
{
    const QByteArray topic("NC1234/x");
    const QByteArray payload(300, 'p');
    const int remaining = 2 + topic.size() + 2 + payload.size();
    QByteArray big;
    big.append(char(0x32));
    big.append(char(0x80 | (remaining & 0x7f)));
    big.append(char(remaining >> 7));
    big.append(char(0x00));
    big.append(char(topic.size()));
    big.append(topic);
    big.append(char(0x12));
    big.append(char(0x34));
    big.append(payload);
    const QByteArray qos0("\x30\x05\x00\x01" "a" "zz", 7);

    DesktopTransportCodec::MqttPacket packet;
    bool ok = check(big.size() < 512, "oversized payload still fits a frame");
    ok = check(!DesktopTransportCodec::decodeMqttPacket(big, &packet), "oversized payload does not decode") && ok;
    ok = check(DesktopTransportCodec::mqttQos1PublishId(big) == 0x1234u, "raw QoS1 id recovered") && ok;
    ok = check(DesktopTransportCodec::mqttQos1PublishId(qos0) == 0u, "QoS0 has no id") && ok;
    ok = check(DesktopTransportCodec::mqttQos1PublishId(big.left(12)) == 0u, "truncated before id") && ok;
    ok = check(DesktopTransportCodec::mqttQos1PublishId(QByteArray("\x90\x03\x00\x01\x00", 5)) == 0u, "SUBACK is not PUBLISH") && ok;
    return ok;
}

QByteArray largePublish(int remaining, char header = char(0x33),
                          const QByteArray &topic = QByteArrayLiteral("a"),
                          uint16_t packetId = 0x1234u)
{
    QByteArray frame;
    frame.append(header);
    int val = remaining;
    do {
        uint8_t byte = static_cast<uint8_t>(val & 0x7f);
        val >>= 7;
        if (val != 0) byte |= 0x80u;
        frame.append(static_cast<char>(byte));
    } while (val != 0);
    frame.append(static_cast<char>(topic.size() >> 8));
    frame.append(static_cast<char>(topic.size() & 0xff));
    frame.append(topic);
    const bool qos1 = ((static_cast<uint8_t>(header) >> 1) & 0x03u) == 1u;
    const int headerFields = 2 + topic.size() + (qos1 ? 2 : 0);
    if (qos1) {
        frame.append(static_cast<char>(packetId >> 8));
        frame.append(static_cast<char>(packetId & 0xff));
    }
    frame.append(QByteArray(remaining - headerFields, 'p'));
    return frame;
}

bool testOversizedMqttDiscard()
{
    const QByteArray ping = QByteArray::fromHex("d000");
    const QByteArray publish = DesktopTransportCodec::encodeMqttPublish(
        17u, QByteArray("topic"), QByteArray("MOVE"), false);
    bool ok = true;
    bool malformed = false;
    for (const int remaining : {300, 509, 510, 16383, 16384, 70000}) {
        DesktopTransportCodec codec;
        const QByteArray large = largePublish(remaining, char(0x33),
                                              QByteArray("netchesszx/v1/ROOM/w2b"),
                                              0x1234u);
        QVector<QByteArray> packets;
        QVector<uint16_t> discardedIds;
        for (qsizetype pos = 0; pos < large.size(); pos += 37) {
            packets += codec.feedMqtt(large.mid(pos, 37), &malformed, &discardedIds);
            ok = check(!malformed, "fragmented retained PUBLISH preserves connection") && ok;
        }
        if (large.size() <= 512) {
            ok = check(packets == QVector<QByteArray>({large}) &&
                           discardedIds.isEmpty() &&
                           DesktopTransportCodec::mqttQos1PublishId(packets.first()) == 0x1234u,
                       "bounded QoS1 PUBLISH retains its exact PUBACK ID") && ok;
        } else {
            ok = check(packets.isEmpty() &&
                           discardedIds == QVector<uint16_t>({0x1234u}),
                       "oversized QoS1 is discarded and reports exact PUBACK ID") && ok;
        }
        packets = codec.feedMqtt(ping + publish, &malformed, &discardedIds);
        ok = check(!malformed && packets == QVector<QByteArray>({ping, publish}),
                   "large retained PUBLISH preserves following frames") && ok;
    }

    // 1-byte chunking across varint, topic length, topic, and packet id.
    {
        DesktopTransportCodec byteCodec;
        const QByteArray large = largePublish(
            20000, char(0x32), QByteArray("netchesszx/v1/ABCDEF/b2w"), 0xbeefu);
        QVector<QByteArray> packets;
        QVector<uint16_t> discardedIds;
        for (qsizetype pos = 0; pos < large.size(); ++pos) {
            packets += byteCodec.feedMqtt(large.mid(pos, 1), &malformed, &discardedIds);
            ok = check(!malformed, "1-byte chunking >=16 KiB PUBLISH stays valid") && ok;
        }
        ok = check(packets.isEmpty() &&
                       discardedIds == QVector<uint16_t>({0xbeefu}),
                   "1-byte chunked >=16 KiB QoS1 recovers packet ID") && ok;
    }

    DesktopTransportCodec codec;
    const QByteArray largest = largePublish(16384, char(0x31));
    QVector<uint16_t> qos0Discarded;
    auto packets = codec.feedMqtt(largest + ping + publish, &malformed, &qos0Discarded);
    ok = check(!malformed && packets == QVector<QByteArray>({ping, publish}) &&
                   qos0Discarded.isEmpty(),
               "coalesced oversized QoS0 >=16 KiB preserves following frames without PUBACK") && ok;

    // 3-byte varint prefix waits cleanly without false malformed error.
    codec.clearMqtt();
    packets = codec.feedMqtt(QByteArray::fromHex("318080"), &malformed);
    ok = check(!malformed && packets.isEmpty(),
               "incomplete 3+ byte varint prefix waits for remaining bytes") && ok;

    codec.feedMqtt(largest.left(11), &malformed);
    codec.clearMqtt();
    packets = codec.feedMqtt(ping, &malformed);
    ok = check(!malformed && packets == QVector<QByteArray>({ping}),
               "clearMqtt resets a partial discard") && ok;
    codec.feedMqtt(largest.left(11), &malformed);
    codec.clear();
    packets = codec.feedMqtt(publish, &malformed);
    ok = check(!malformed && packets == QVector<QByteArray>({publish}),
               "clear resets a partial discard") && ok;
    for (const QByteArray &bad : {QByteArray::fromHex("3180808080"),
                                largePublish(600, char(0x90))}) {
        codec.clearMqtt();
        packets = codec.feedMqtt(ping + bad, &malformed);
        ok = check(malformed && packets == QVector<QByteArray>({ping}),
                   "malformed >4-byte varint and oversized control packets remain errors") && ok;
    }

    // M3: feedMqttOrdered preserves exact arrival order between oversized
    // discarded QoS1 PUBLISH packets and normal packets, both orders and split.
    {
        DesktopTransportCodec ordered;
        const QByteArray big1 = largePublish(
            600, char(0x32), QByteArray("netchesszx/v1/ABCDEF/w2b"), 1u);
        const QByteArray small2 = DesktopTransportCodec::encodeMqttPublish(
            2u, QByteArray("netchesszx/v1/ABCDEF/w2b"), QByteArray("PING"), false);
        const QByteArray big3 = largePublish(
            650, char(0x32), QByteArray("netchesszx/v1/ABCDEF/w2b"), 3u);
        const QByteArray small4 = DesktopTransportCodec::encodeMqttPublish(
            4u, QByteArray("netchesszx/v1/ABCDEF/w2b"), QByteArray("CHAT"), false);
        const auto events = ordered.feedMqttOrdered(big1 + small2 + big3 + small4, &malformed);
        ok = check(!malformed && events.size() == 4 &&
                       events[0].discardedQos1PacketId == 1u && events[0].packet.isEmpty() &&
                       events[1].discardedQos1PacketId == 0u && events[1].packet == small2 &&
                       events[2].discardedQos1PacketId == 3u && events[2].packet.isEmpty() &&
                       events[3].discardedQos1PacketId == 0u && events[3].packet == small4,
                   "M3 ordered MQTT feed preserves big/small/big/small order") && ok;

        ordered.clearMqtt();
        QVector<DesktopTransportCodec::MqttFeedEvent> splitEvents;
        const QByteArray rev = small2 + big1;
        for (qsizetype pos = 0; pos < rev.size(); pos += 19) {
            splitEvents += ordered.feedMqttOrdered(rev.mid(pos, 19), &malformed);
            ok = check(!malformed, "M3 fragmented small+big remains valid") && ok;
        }
        ok = check(splitEvents.size() == 2 &&
                       splitEvents[0].discardedQos1PacketId == 0u &&
                       splitEvents[0].packet == small2 &&
                       splitEvents[1].discardedQos1PacketId == 1u &&
                       splitEvents[1].packet.isEmpty(),
                   "M3 fragmented small+big preserves arrival order") && ok;
    }
    return ok;
}

bool testMqttControlEncoding()
{
    return check(!DesktopTransportCodec::encodeMqttConnect(
                     QByteArray("client"), 20u).isEmpty(), "CONNECT encoding") &&
           check(!DesktopTransportCodec::encodeMqttSubscribe(
                     3u, QByteArray("topic")).isEmpty(), "SUBSCRIBE encoding") &&
           check(!DesktopTransportCodec::encodeMqttUnsubscribe(
                     4u, QByteArray("topic")).isEmpty(), "UNSUBSCRIBE encoding") &&
           check(!DesktopTransportCodec::encodeMqttPuback(3u).isEmpty(),
                 "PUBACK encoding") &&
           check(!DesktopTransportCodec::encodeMqttPing().isEmpty(),
                 "PINGREQ encoding");
}

bool testEndpointSyntax()
{
    bool ok = true;
    ok = check(DesktopTransportCodec::isMqttRoomSyntaxOk(QStringLiteral("NC12AF")),
               "six-character room syntax") && ok;
    ok = check(!DesktopTransportCodec::isMqttRoomSyntaxOk(QStringLiteral("NC12A")),
               "short room syntax") && ok;
    ok = check(!DesktopTransportCodec::isMqttRoomSyntaxOk(QStringLiteral("NC12AF0")),
               "overlong room syntax") && ok;
    ok = check(!DesktopTransportCodec::isMqttRoomSyntaxOk(QStringLiteral("NC12AG")),
               "non-hexadecimal room syntax") && ok;
    ok = check(!DesktopTransportCodec::isMqttRoomSyntaxOk(QStringLiteral("AB12AF")),
               "room prefix syntax") && ok;
    ok = check(!DesktopTransportCodec::isMqttRoomSyntaxOk(QStringLiteral("nc12af")),
               "lowercase room syntax") && ok;
    ok = check(DesktopTransportCodec::isMqttRoomSyntaxOk(QStringLiteral("ND12AF")) &&
                   DesktopTransportCodec::isMqttRoomSyntaxOk(QStringLiteral("NE12AF")),
               "broker letters D and E") && ok;
    ok = check(!DesktopTransportCodec::isMqttRoomSyntaxOk(QStringLiteral("NB12AF")) &&
                   !DesktopTransportCodec::isMqttRoomSyntaxOk(QStringLiteral("NF12AF")),
               "unknown broker letters") && ok;
    ok = check(DesktopTransportCodec::mqttBrokerForRoom(QStringLiteral("NC12AF")) ==
                       QStringLiteral("broker.hivemq.com") &&
                   DesktopTransportCodec::mqttBrokerForRoom(QStringLiteral("ND12AF")) ==
                       QStringLiteral("test.mosquitto.org") &&
                   DesktopTransportCodec::mqttBrokerForRoom(QStringLiteral("NE12AF")) ==
                       QStringLiteral("broker.emqx.io") &&
                   DesktopTransportCodec::mqttBrokerForRoom(QStringLiteral("NF12AF")).isEmpty(),
               "room letter to broker") && ok;
    ok = check(DesktopTransportCodec::mqttRoomLetterForBroker(
                       QStringLiteral("broker.emqx.io")) == QLatin1Char('E') &&
                   DesktopTransportCodec::mqttRoomLetterForBroker(
                       QStringLiteral("127.0.0.1")).isNull(),
               "broker to room letter") && ok;
    ok = check(DesktopTransportCodec::isDirectIpSyntaxOk(QStringLiteral("127.0.0.1")),
               "IPv4 syntax") && ok;
    ok = check(!DesktopTransportCodec::isDirectIpSyntaxOk(QStringLiteral("localhost")),
               "hostname is not direct IPv4") && ok;

    return ok;
}

} // namespace

int main()
{
    return testEndpointSyntax() && testDirectFraming() &&
                   testMqttFramingAndDecode() &&
                   testQos1PublishId() && testOversizedMqttDiscard() && testMqttControlEncoding()
               ? 0
               : 1;
}
