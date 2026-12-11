#!/usr/bin/env python3
"""Socket tests for the e2e bench MQTT broker (tools/e2e/mqtt_broker.py)."""

from __future__ import annotations

import queue
import socket
import struct
import sys
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from tools.e2e.mqtt_broker import (  # noqa: E402
    Broker,
    ProtocolError,
    encode_remaining,
    split_packet,
)

try:
    import paho.mqtt.client as paho
except ImportError:  # pragma: no cover - depends on the host
    paho = None

TIMEOUT = 5.0


class Peer:
    """paho client with queued messages; auto-reconnect disabled."""

    def __init__(self, port: int, client_id: str, keepalive: int = 20, will=None):
        self.messages: queue.Queue = queue.Queue()
        self.subacks: queue.Queue = queue.Queue()
        self.connected = False
        self.disconnected = queue.Queue()
        client = paho.Client(
            paho.CallbackAPIVersion.VERSION2,
            client_id=client_id,
            reconnect_on_failure=False,
        )
        client.on_message = lambda c, u, msg: self.messages.put(msg)
        client.on_subscribe = lambda c, u, mid, codes, p: self.subacks.put(
            (mid, [code.value for code in codes])
        )
        client.on_disconnect = lambda *args: self.disconnected.put(True)
        if will is not None:
            client.will_set(*will)
        connected: queue.Queue = queue.Queue()
        client.on_connect = lambda c, u, flags, rc, p: connected.put(rc.value)
        client.connect("127.0.0.1", port, keepalive)
        client.loop_start()
        if connected.get(timeout=TIMEOUT) != 0:
            raise AssertionError("CONNACK refused")
        self.client = client
        self.running = True

    def subscribe(self, topic: str, qos: int = 1) -> int:
        _, mid = self.client.subscribe(topic, qos)
        while True:
            got, codes = self.subacks.get(timeout=TIMEOUT)
            if got == mid:
                return codes[0]

    def publish(self, topic: str, payload: bytes, qos: int = 1, retain=False):
        info = self.client.publish(topic, payload, qos, retain)
        info.wait_for_publish(TIMEOUT)

    def get(self):
        return self.messages.get(timeout=TIMEOUT)

    def assert_silent(self, wait: float = 0.3) -> None:
        time.sleep(wait)
        if not self.messages.empty():
            raise AssertionError("unexpected %r" % self.messages.get().payload)

    def stop_loop(self) -> None:
        if self.running:
            self.client.loop_stop()
            self.running = False

    def abort(self, reset: bool) -> None:
        """Close the TCP socket without DISCONNECT (RST or FIN)."""
        self.stop_loop()
        sock = self.client.socket()
        if reset:
            sock.setsockopt(
                socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0)
            )
        sock.close()

    def close(self) -> None:
        if self.running:
            self.client.disconnect()
        self.stop_loop()


class SplitPacketTests(unittest.TestCase):
    def test_remaining_length_round_trip(self):
        for length in (0, 127, 128, 16383, 16384, 2097151, 2097152, 268435455):
            enc = encode_remaining(length)
            self.assertLessEqual(len(enc), 4)
            header = bytearray(b"\x30" + enc)
            # Header only: complete varint, body still missing.
            if length:
                self.assertIsNone(split_packet(header))
            else:
                self.assertEqual(split_packet(header), (3, 0, b"", 2))

    def test_five_byte_remaining_length_is_malformed(self):
        with self.assertRaises(ProtocolError):
            split_packet(bytearray(b"\x30\xff\xff\xff\xff\x01"))

    def test_partial_header_waits(self):
        self.assertIsNone(split_packet(bytearray(b"\x30")))
        self.assertIsNone(split_packet(bytearray(b"\x30\x80")))


@unittest.skipIf(paho is None, "paho-mqtt not installed")
class BrokerTests(unittest.TestCase):
    def setUp(self):
        self.broker = Broker()
        self.port = self.broker.start()
        self.peers: list[Peer] = []
        self.socks: list[socket.socket] = []

    def tearDown(self):
        for peer in self.peers:
            peer.close()
        for sock in self.socks:
            sock.close()
        self.broker.stop()

    def peer(self, client_id: str, **kwargs) -> Peer:
        peer = Peer(self.port, client_id, **kwargs)
        self.peers.append(peer)
        return peer

    def raw(self) -> socket.socket:
        sock = socket.create_connection(("127.0.0.1", self.port), TIMEOUT)
        sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        self.socks.append(sock)
        return sock

    def wait_event(self, pred):
        deadline = time.monotonic() + TIMEOUT
        while time.monotonic() < deadline:
            for event in self.broker.events():
                if pred(event):
                    return event
            time.sleep(0.02)
        self.fail("event not seen")

    def has_event(self, pred) -> bool:
        return any(pred(event) for event in self.broker.events())

    @staticmethod
    def recv_exact(sock: socket.socket, n: int) -> bytes:
        data = b""
        while len(data) < n:
            chunk = sock.recv(n - len(data))
            if not chunk:
                break
            data += chunk
        return data

    def test_connect_qos1_self_echo_and_log(self):
        peer = self.peer("pc-host")
        self.assertEqual(peer.subscribe("room/meta", 1), 1)
        peer.publish("room/meta", b"H W 7", qos=1)
        msg = peer.get()
        self.assertEqual((msg.topic, msg.payload), ("room/meta", b"H W 7"))
        self.assertEqual((msg.qos, msg.retain), (1, False))
        self.wait_event(lambda e: e[1:4] == ("pc-host", "in", "PUBACK"))
        kinds = [(e.direction, e.packet) for e in self.broker.events()]
        for kind in (
            ("in", "CONNECT"),
            ("out", "CONNACK"),
            ("in", "SUBSCRIBE"),
            ("out", "SUBACK"),
            ("in", "PUBLISH"),
            ("out", "PUBLISH"),
            ("out", "PUBACK"),
        ):
            self.assertIn(kind, kinds)

    def test_wildcard_subscriptions(self):
        peer = self.peer("wild")
        peer.subscribe("a/+/c")
        peer.subscribe("deep/#")
        for topic in ("a/b/c", "a/b/c/d", "a/c", "deep", "deep/x/y", "other"):
            peer.publish(topic, topic.encode(), qos=0)
        got = {peer.get().topic for _ in range(3)}
        self.assertEqual(got, {"a/b/c", "deep", "deep/x/y"})
        peer.assert_silent()

    def test_overlapping_filters_deliver_once_at_highest_grant(self):
        peer = self.peer("overlap")
        peer.subscribe("x/#", 0)
        peer.subscribe("x/+", 1)
        peer.publish("x/y", b"m", qos=1)
        self.assertEqual(peer.get().qos, 1)
        peer.assert_silent()

    def test_qos_downgrade_and_grant(self):
        sub0 = self.peer("sub0")
        sub1 = self.peer("sub1")
        pub = self.peer("pub")
        self.assertEqual(sub0.subscribe("q/t", 0), 0)
        self.assertEqual(sub1.subscribe("q/t", 2), 1)  # QoS 2 granted as 1
        pub.publish("q/t", b"one", qos=1)
        self.assertEqual(sub0.get().qos, 0)
        self.assertEqual(sub1.get().qos, 1)
        pub.publish("q/t", b"zero", qos=0)
        self.assertEqual(sub1.get().qos, 0)

    def test_unsubscribe(self):
        peer = self.peer("unsub")
        peer.subscribe("u/t")
        _, mid = peer.client.unsubscribe("u/t")
        self.wait_event(lambda e: e[1:4] == ("unsub", "out", "UNSUBACK"))
        peer.publish("u/t", b"gone", qos=0)
        peer.assert_silent()

    def test_retained_set_replace_clear(self):
        live = self.peer("live")
        live.subscribe("r/#")
        pub = self.peer("pub")
        pub.publish("r/pres_w", b"O W 7", retain=True)
        pub.publish("r/pres_w", b"O W 8", retain=True)
        # Live delivery never carries the retain flag.
        self.assertEqual(
            [(m.payload, m.retain) for m in (live.get(), live.get())],
            [(b"O W 7", False), (b"O W 8", False)],
        )

        late = self.peer("late")
        late.subscribe("r/+")
        msg = late.get()
        self.assertEqual((msg.payload, msg.retain, msg.qos), (b"O W 8", True, 1))
        late.assert_silent()
        # SUBACK precedes the retained replay.
        late_out = [
            e.packet
            for e in self.broker.events()
            if e.client_id == "late" and e.direction == "out"
        ]
        self.assertEqual(late_out[-2:], ["SUBACK", "PUBLISH"])

        pub.publish("r/pres_w", b"", retain=True)
        msg = live.get()
        self.assertEqual((msg.payload, msg.retain), (b"", False))
        fresh = self.peer("fresh")
        fresh.subscribe("r/#")
        fresh.assert_silent()

    def check_will(self, reset: bool):
        watcher = self.peer("watch")
        watcher.subscribe("room/pres_w")
        victim = self.peer("ZXroomH0001", will=("room/pres_w", b"F W 77", 0, True))
        victim.abort(reset)
        msg = watcher.get()
        self.assertEqual((msg.payload, msg.retain), (b"F W 77", False))
        self.wait_event(lambda e: e[1:4] == ("ZXroomH0001", "broker", "WILL"))
        # RST surfaces as an OSError, FIN as an empty recv: distinct paths.
        reason = b"reset" if reset else b"eof"
        self.wait_event(
            lambda e: (
                e[1:4] == ("ZXroomH0001", "broker", "CLOSE") and e.payload == reason
            )
        )
        late = self.peer("late")
        late.subscribe("room/pres_w")
        msg = late.get()
        self.assertEqual((msg.payload, msg.retain), (b"F W 77", True))

    def test_will_on_socket_reset(self):
        self.check_will(reset=True)

    def test_will_on_socket_fin(self):
        self.check_will(reset=False)

    def test_no_will_after_disconnect(self):
        watcher = self.peer("watch")
        watcher.subscribe("room/pres_w")
        victim = self.peer("clean", will=("room/pres_w", b"F W 1", 0, True))
        victim.close()
        self.wait_event(
            lambda e: (
                e[1:4] == ("clean", "broker", "CLOSE") and e.payload == b"disconnect"
            )
        )
        self.assertFalse(self.has_event(lambda e: e.packet == "WILL"))
        watcher.assert_silent()

    def test_keepalive_expiry_publishes_will(self):
        watcher = self.peer("watch")
        watcher.subscribe("room/pres_b")
        victim = self.peer(
            "silent", keepalive=1, will=("room/pres_b", b"F B 5", 0, True)
        )
        victim.stop_loop()  # socket stays open, no more PINGREQ
        msg = watcher.get()
        self.assertEqual(msg.payload, b"F B 5")
        close = self.wait_event(
            lambda e: (
                e[1:4] == ("silent", "broker", "CLOSE") and e.payload == b"keepalive"
            )
        )
        last_in = max(
            e.time
            for e in self.broker.events()
            if e.client_id == "silent" and e.direction == "in"
        )
        # Expiry at 1.5 x keepalive after the last packet, 0.1 s poll slack.
        self.assertTrue(1.4 <= close.time - last_in <= 2.5, close.time - last_in)

    def test_client_id_takeover(self):
        old = self.peer("dup")
        new = self.peer("dup")
        self.assertTrue(old.disconnected.get(timeout=TIMEOUT))
        self.wait_event(
            lambda e: e[1:4] == ("dup", "broker", "CLOSE") and e.payload == b"takeover"
        )
        new.subscribe("t/dup")
        new.publish("t/dup", b"still here")
        self.assertEqual(new.get().payload, b"still here")

    def test_packet_before_connect_closes(self):
        sock = self.raw()
        sock.sendall(b"\xc0\x00")
        self.assertEqual(sock.recv(16), b"")

    def test_firmware_shaped_session(self):
        """Bytes as entry_mqtt_connect.asm and mqtt_min.c build them."""
        watcher = self.peer("watch")
        watcher.subscribe("netchesszx/v1/room/pres_w")

        def mqtt_str(text: bytes) -> bytes:
            return struct.pack(">H", len(text)) + text

        body = (
            mqtt_str(b"MQTT")
            + b"\x04\x26\x00\x14"
            + mqtt_str(b"ZXroomH1A2B")
            + mqtt_str(b"netchesszx/v1/room/pres_w")
            + mqtt_str(b"F W 77")
        )
        connect = bytes([0x10, len(body)]) + body
        sock = self.raw()
        # Fragmented: header byte, length byte, part of the body, the rest.
        for chunk in (connect[:1], connect[1:2], connect[2:10], connect[10:]):
            sock.sendall(chunk)
            time.sleep(0.05)
        self.assertEqual(self.recv_exact(sock, 4), b"\x20\x02\x00\x00")

        meta = b"netchesszx/v1/room/meta"
        own = b"netchesszx/v1/room/pres_w"

        def subscribe(pid: int, topic: bytes) -> bytes:
            rest = struct.pack(">H", pid) + mqtt_str(topic) + b"\x01"
            return bytes([0x82, len(rest)]) + rest

        payload = b"H W 77"
        rest = mqtt_str(meta) + b"\x00\x03" + payload
        publish = bytes([0x33, len(rest)]) + rest  # QoS 1, retained
        sock.sendall(subscribe(1, meta) + subscribe(2, own) + publish)

        echo_rest = mqtt_str(meta) + b"\x00\x01" + payload  # broker id 1
        expected = (
            b"\x90\x03\x00\x01\x01"
            + b"\x90\x03\x00\x02\x01"
            + bytes([0x32, len(echo_rest)])
            + echo_rest  # live: retain 0
            + b"\x40\x02\x00\x03"
        )
        self.assertEqual(self.recv_exact(sock, len(expected)), expected)

        sock.sendall(b"\x40\x02\x00\x01" + b"\xc0\x00")
        self.assertEqual(self.recv_exact(sock, 2), b"\xd0\x00")
        self.wait_event(lambda e: e[1:4] == ("ZXroomH1A2B", "in", "PUBACK"))

        late = self.peer("late")
        late.subscribe("netchesszx/v1/room/meta")
        msg = late.get()
        self.assertEqual((msg.payload, msg.retain), (payload, True))

        sock.close()  # firmware never sends DISCONNECT
        msg = watcher.get()
        self.assertEqual((msg.payload, msg.retain), (b"F W 77", False))


if __name__ == "__main__":
    unittest.main()
