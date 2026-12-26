#!/usr/bin/env python3
"""Minimal MQTT 3.1.1 broker for the headless end-to-end bench.

Stdlib only: one selector thread serves every connection. It covers what the
Spectrum firmware and the Qt client use against broker.hivemq.com:

- CONNECT/CONNACK. Any client id is accepted. A second CONNECT with the same
  id closes the old socket and publishes the old Will before the newcomer's
  CONNACK.
- SUBSCRIBE/SUBACK with '+' and '#'. Each filter gets one return code, granted
  min(requested, 1). Matching retained messages follow the SUBACK with
  retain=1.
- UNSUBSCRIBE/UNSUBACK and PINGREQ/PINGRESP.
- PUBLISH at QoS 0 and 1, with PUBACK in both directions. A subscriber gets
  each message once, at min(publish QoS, highest granted QoS). Live delivery
  always has retain=0. The publisher gets its own messages back too.
- Retained messages keep the last one per topic. An empty retained payload
  deletes the entry and is still delivered live.
- Last Will is published on EOF, reset, keepalive expiry (1.5 x keepalive),
  protocol error or takeover, but not after DISCONNECT. Neither real client
  sends DISCONNECT, so every real exit fires the Will, as on HiveMQ.
- Both clients always CONNECT with clean session (flags 0x02). No session
  state is persisted and CONNACK session-present is always 0.
  shortcut: clean_session=0 is treated as clean and nothing is redelivered.
  Add session persistence if a client ever depends on it.

Event log: Broker.events() returns a list of
Event(time, client_id, direction, packet, topic, payload) tuples:

- time: time.time() float.
- client_id: str; "" before CONNECT.
- direction is "in" (client to broker), "out" (broker to client), or "broker"
  (broker-side action).
- packet, for "in"/"out": CONNECT CONNACK PUBLISH PUBACK SUBSCRIBE SUBACK
  UNSUBSCRIBE UNSUBACK PINGREQ PINGRESP DISCONNECT.
- packet, for "broker": WILL (the Will of client_id is published) or CLOSE
  (payload is the reason: eof, reset, keepalive, takeover, disconnect,
  protocol: ..., stop).
- topic: str. CONNECT carries the will topic; SUBSCRIBE and UNSUBSCRIBE log
  one event per filter; other packets carry "".
- payload: bytes. PUBLISH carries the message, CONNECT the will payload,
  SUBACK the return codes, CLOSE the reason.

CLI: python tools/e2e/mqtt_broker.py --port 1883 --log FILE
"""

from __future__ import annotations

import argparse
import selectors
import socket
import struct
import sys
import threading
import time
from typing import NamedTuple, TextIO


class Event(NamedTuple):
    time: float
    client_id: str
    direction: str
    packet: str
    topic: str
    payload: bytes


class ProtocolError(ValueError):
    pass


PACKET_NAMES = {
    1: "CONNECT",
    2: "CONNACK",
    3: "PUBLISH",
    4: "PUBACK",
    5: "PUBREC",
    6: "PUBREL",
    7: "PUBCOMP",
    8: "SUBSCRIBE",
    9: "SUBACK",
    10: "UNSUBSCRIBE",
    11: "UNSUBACK",
    12: "PINGREQ",
    13: "PINGRESP",
    14: "DISCONNECT",
}


def encode_remaining(length: int) -> bytes:
    out = bytearray()
    while True:
        byte, length = length & 0x7F, length >> 7
        out.append(byte | (0x80 if length else 0))
        if not length:
            return bytes(out)


def split_packet(buf: bytearray):
    """Return (type, flags, body, consumed) or None while incomplete."""
    if len(buf) < 2:
        return None
    length, shift, i = 0, 0, 1
    while True:
        if i > 4:
            raise ProtocolError("remaining length over 4 bytes")
        if i >= len(buf):
            return None
        byte = buf[i]
        length |= (byte & 0x7F) << shift
        shift += 7
        i += 1
        if not byte & 0x80:
            break
    end = i + length
    if len(buf) < end:
        return None
    return buf[0] >> 4, buf[0] & 0x0F, bytes(buf[i:end]), end


class Reader:
    def __init__(self, data: bytes):
        self.data, self.pos = data, 0

    def take(self, n: int) -> bytes:
        if self.pos + n > len(self.data):
            raise ProtocolError("truncated packet")
        chunk = self.data[self.pos : self.pos + n]
        self.pos += n
        return chunk

    def u8(self) -> int:
        return self.take(1)[0]

    def u16(self) -> int:
        return struct.unpack(">H", self.take(2))[0]

    def blob(self) -> bytes:
        return self.take(self.u16())

    def text(self) -> str:
        return self.blob().decode("utf-8")

    def rest(self) -> bytes:
        return self.take(len(self.data) - self.pos)

    def done(self) -> bool:
        return self.pos >= len(self.data)


def valid_filter(filt: str) -> bool:
    parts = filt.split("/")
    return (
        filt != ""
        and "#" not in parts[:-1]
        and all(p in ("+", "#") or ("+" not in p and "#" not in p) for p in parts)
    )


def topic_matches(filt: str, topic: str) -> bool:
    # Wildcards at the first level never match $-topics (MQTT 4.7.2).
    if topic.startswith("$") and filt[:1] in ("+", "#"):
        return False
    fparts, tparts = filt.split("/"), topic.split("/")
    for i, part in enumerate(fparts):
        if part == "#":
            return True
        if i >= len(tparts) or (part != "+" and part != tparts[i]):
            return False
    return len(fparts) == len(tparts)


def publish_packet(
    topic: str, payload: bytes, qos: int, retain: bool, packet_id: int
) -> bytes:
    name = topic.encode("utf-8")
    body = struct.pack(">H", len(name)) + name
    if qos:
        body += struct.pack(">H", packet_id)
    body += payload
    header = 0x30 | (qos << 1) | (1 if retain else 0)
    return bytes([header]) + encode_remaining(len(body)) + body


class Connection:
    def __init__(self, sock: socket.socket, addr):
        self.sock = sock
        self.addr = addr
        self.inbuf = bytearray()
        self.outbuf = bytearray()
        self.want_write = False
        self.connected = False
        self.closed = False
        self.client_id = ""
        self.keepalive = 0
        self.last_rx = time.monotonic()
        self.will = None  # (topic, payload, qos, retain)
        self.subs: dict[str, int] = {}
        self.next_id = 0

    def alloc_id(self) -> int:
        # shortcut: ids wrap without an in-flight check; the bench never has
        # 65535 unacknowledged deliveries outstanding.
        self.next_id = self.next_id % 0xFFFF + 1
        return self.next_id


class Broker:
    def __init__(
        self, host: str = "127.0.0.1", port: int = 0, log: TextIO | None = None
    ):
        self.host = host
        self.port = port
        self._log = log
        self._events: list[Event] = []
        self._lock = threading.Lock()
        self._sel = selectors.DefaultSelector()
        self._listener: socket.socket | None = None
        self._thread: threading.Thread | None = None
        self._running = False
        self._conns: list[Connection] = []
        self._clients: dict[str, Connection] = {}
        self._retained: dict[str, tuple[bytes, int]] = {}
        self._auto_id = 0

    # Public API ---------------------------------------------------------

    def start(self) -> int:
        listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        listener.bind((self.host, self.port))
        listener.listen(16)
        listener.setblocking(False)
        self._listener = listener
        self.port = listener.getsockname()[1]
        self._sel.register(listener, selectors.EVENT_READ, None)
        self._running = True
        self._thread = threading.Thread(
            target=self._run, name="mqtt-broker", daemon=True
        )
        self._thread.start()
        return self.port

    def stop(self) -> None:
        self._running = False
        if self._thread is not None:
            self._thread.join()
            self._thread = None

    def events(self) -> list[Event]:
        with self._lock:
            return list(self._events)

    # Event log ----------------------------------------------------------

    def _record(
        self,
        client_id: str,
        direction: str,
        packet: str,
        topic: str = "",
        payload: bytes = b"",
    ) -> None:
        event = Event(time.time(), client_id, direction, packet, topic, bytes(payload))
        with self._lock:
            self._events.append(event)
        if self._log is not None:
            self._log.write("%.3f %s %s %s %s %r\n" % event)
            self._log.flush()

    # Selector loop ------------------------------------------------------

    def _run(self) -> None:
        try:
            while self._running:
                for key, mask in self._sel.select(timeout=0.1):
                    if key.data is None:
                        self._accept()
                        continue
                    conn = key.data
                    if mask & selectors.EVENT_WRITE and not conn.closed:
                        self._flush(conn)
                    if mask & selectors.EVENT_READ and not conn.closed:
                        self._read(conn)
                self._check_keepalive()
        finally:
            for conn in list(self._conns):
                self._close(conn, "stop", publish_will=False)
            self._sel.unregister(self._listener)
            self._listener.close()
            self._sel.close()

    def _accept(self) -> None:
        try:
            sock, addr = self._listener.accept()
        except OSError:
            return
        sock.setblocking(False)
        sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        conn = Connection(sock, addr)
        self._conns.append(conn)
        self._sel.register(sock, selectors.EVENT_READ, conn)

    def _check_keepalive(self) -> None:
        now = time.monotonic()
        for conn in list(self._conns):
            if (
                conn.connected
                and conn.keepalive
                and now - conn.last_rx > 1.5 * conn.keepalive
            ):
                self._close(conn, "keepalive")

    def _read(self, conn: Connection) -> None:
        try:
            data = conn.sock.recv(65536)
        except BlockingIOError:
            return
        except OSError:
            self._close(conn, "reset")
            return
        if not data:
            self._close(conn, "eof")
            return
        conn.last_rx = time.monotonic()
        conn.inbuf += data
        try:
            while not conn.closed:
                packet = split_packet(conn.inbuf)
                if packet is None:
                    return
                ptype, flags, body, consumed = packet
                del conn.inbuf[:consumed]
                self._handle(conn, ptype, flags, body)
        except (ValueError, IndexError) as exc:
            # UnicodeDecodeError and ProtocolError are both ValueError.
            self._close(conn, "protocol: %s" % exc)

    def _send(
        self,
        conn: Connection,
        data: bytes,
        packet: str,
        topic: str = "",
        payload: bytes = b"",
    ) -> None:
        if conn.closed:
            return
        self._record(conn.client_id, "out", packet, topic, payload)
        conn.outbuf += data
        self._flush(conn)

    def _flush(self, conn: Connection) -> None:
        try:
            sent = conn.sock.send(conn.outbuf) if conn.outbuf else 0
        except BlockingIOError:
            sent = 0
        except OSError:
            self._close(conn, "reset")
            return
        del conn.outbuf[:sent]
        want = bool(conn.outbuf)
        if want != conn.want_write:
            conn.want_write = want
            events = selectors.EVENT_READ | (selectors.EVENT_WRITE if want else 0)
            self._sel.modify(conn.sock, events, conn)

    def _close(self, conn: Connection, reason: str, publish_will: bool = True) -> None:
        if conn.closed:
            return
        conn.closed = True
        self._record(
            conn.client_id, "broker", "CLOSE", "", reason.encode("utf-8", "replace")
        )
        self._sel.unregister(conn.sock)
        try:
            conn.sock.close()
        except OSError:
            pass
        self._conns.remove(conn)
        # A takeover has already mapped the id to the new connection.
        if self._clients.get(conn.client_id) is conn:
            del self._clients[conn.client_id]
        if publish_will and conn.connected and conn.will is not None:
            topic, payload, qos, retain = conn.will
            self._record(conn.client_id, "broker", "WILL", topic, payload)
            self._publish(topic, payload, qos, retain)

    # Packet handlers ----------------------------------------------------

    def _handle(self, conn: Connection, ptype: int, flags: int, body: bytes) -> None:
        name = PACKET_NAMES.get(ptype, "TYPE%d" % ptype)
        if not conn.connected:
            if ptype != 1:
                raise ProtocolError("%s before CONNECT" % name)
            self._on_connect(conn, flags, body)
        elif ptype == 3:
            self._on_publish(conn, flags, body)
        elif ptype == 4:
            self._record(conn.client_id, "in", name)
        elif ptype == 8:
            self._on_subscribe(conn, flags, body)
        elif ptype == 10:
            self._on_unsubscribe(conn, flags, body)
        elif ptype == 12:
            self._record(conn.client_id, "in", name)
            self._send(conn, b"\xd0\x00", "PINGRESP")
        elif ptype == 14:
            self._record(conn.client_id, "in", name)
            conn.will = None
            self._close(conn, "disconnect")
        else:
            # shortcut: no QoS 2 flow (PUBREC/PUBREL/PUBCOMP); neither client
            # uses it. A second CONNECT is a protocol error too.
            raise ProtocolError("unsupported %s" % name)

    def _on_connect(self, conn: Connection, flags: int, body: bytes) -> None:
        r = Reader(body)
        proto, level, cflags = r.text(), r.u8(), r.u8()
        keepalive = r.u16()
        client_id = r.text()
        will = None
        if cflags & 0x04:
            will_topic, will_payload = r.text(), r.blob()
            will_qos = (cflags >> 3) & 3
            if will_qos > 1 or not will_topic or "+" in will_topic or "#" in will_topic:
                raise ProtocolError("bad will")
            will = (will_topic, will_payload, will_qos, bool(cflags & 0x20))
        elif cflags & 0x38:
            raise ProtocolError("will flags without will")
        if flags or cflags & 0x01:
            raise ProtocolError("reserved CONNECT flags")
        self._record(
            client_id,
            "in",
            "CONNECT",
            will[0] if will else "",
            will[1] if will else b"",
        )
        if (proto, level) not in (("MQTT", 4), ("MQIsdp", 3)):
            self._send(conn, b"\x20\x02\x00\x01", "CONNACK", "", b"\x01")
            self._close(conn, "protocol: level %d" % level)
            return
        if not client_id:
            if not cflags & 0x02:
                self._send(conn, b"\x20\x02\x00\x02", "CONNACK", "", b"\x02")
                self._close(conn, "protocol: empty client id")
                return
            self._auto_id += 1
            client_id = "auto-%d" % self._auto_id
        old = self._clients.get(client_id)
        if old is not None:
            self._clients[client_id] = conn
            self._close(old, "takeover")
        self._clients[client_id] = conn
        conn.client_id = client_id
        conn.keepalive = keepalive
        conn.will = will
        conn.connected = True
        self._send(conn, b"\x20\x02\x00\x00", "CONNACK", "", b"\x00")

    def _on_publish(self, conn: Connection, flags: int, body: bytes) -> None:
        qos, retain = (flags >> 1) & 3, bool(flags & 1)
        if qos > 1:
            # shortcut: QoS 2 unsupported, see _handle.
            raise ProtocolError("QoS %d PUBLISH" % qos)
        r = Reader(body)
        topic = r.text()
        packet_id = r.u16() if qos else 0
        payload = r.rest()
        if not topic or "+" in topic or "#" in topic:
            raise ProtocolError("bad topic %r" % topic)
        self._record(conn.client_id, "in", "PUBLISH", topic, payload)
        self._publish(topic, payload, qos, retain)
        if qos:
            self._send(conn, b"\x40\x02" + struct.pack(">H", packet_id), "PUBACK")

    def _publish(self, topic: str, payload: bytes, qos: int, retain: bool) -> None:
        if retain:
            if payload:
                self._retained[topic] = (payload, qos)
            else:
                self._retained.pop(topic, None)
        for conn in list(self._conns):
            if not conn.connected or conn.closed:
                continue
            granted = [g for f, g in conn.subs.items() if topic_matches(f, topic)]
            if granted:
                self._deliver(conn, topic, payload, min(qos, max(granted)), False)

    def _deliver(
        self, conn: Connection, topic: str, payload: bytes, qos: int, retain: bool
    ) -> None:
        # shortcut: QoS 1 deliveries are not kept for redelivery; TCP plus
        # clean sessions make a resend unreachable for these clients.
        packet_id = conn.alloc_id() if qos else 0
        self._send(
            conn,
            publish_packet(topic, payload, qos, retain, packet_id),
            "PUBLISH",
            topic,
            payload,
        )

    def _on_subscribe(self, conn: Connection, flags: int, body: bytes) -> None:
        if flags != 0x02:
            raise ProtocolError("SUBSCRIBE flags %d" % flags)
        r = Reader(body)
        packet_id = r.u16()
        requests = []
        while not r.done():
            filt, req = r.text(), r.u8()
            if req > 2:
                raise ProtocolError("SUBSCRIBE QoS %d" % req)
            requests.append((filt, req))
        if not requests:
            raise ProtocolError("empty SUBSCRIBE")
        codes = bytearray()
        for filt, req in requests:
            self._record(conn.client_id, "in", "SUBSCRIBE", filt)
            if valid_filter(filt):
                conn.subs[filt] = min(req, 1)
                codes.append(min(req, 1))
            else:
                codes.append(0x80)
        body_out = struct.pack(">H", packet_id) + codes
        self._send(
            conn,
            b"\x90" + encode_remaining(len(body_out)) + body_out,
            "SUBACK",
            "",
            bytes(codes),
        )
        for (filt, _), code in zip(requests, codes):
            if code == 0x80:
                continue
            for topic, (payload, qos) in list(self._retained.items()):
                if topic_matches(filt, topic):
                    self._deliver(conn, topic, payload, min(qos, code), True)

    def _on_unsubscribe(self, conn: Connection, flags: int, body: bytes) -> None:
        if flags != 0x02:
            raise ProtocolError("UNSUBSCRIBE flags %d" % flags)
        r = Reader(body)
        packet_id = r.u16()
        if r.done():
            raise ProtocolError("empty UNSUBSCRIBE")
        while not r.done():
            filt = r.text()
            self._record(conn.client_id, "in", "UNSUBSCRIBE", filt)
            conn.subs.pop(filt, None)
        self._send(conn, b"\xb0\x02" + struct.pack(">H", packet_id), "UNSUBACK")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=1883)
    parser.add_argument("--log", help="append events to FILE (default: stdout)")
    args = parser.parse_args(argv)
    log = open(args.log, "a", encoding="utf-8") if args.log else sys.stdout
    broker = Broker(args.host, args.port, log=log)
    port = broker.start()
    print(
        "MQTT broker on %s:%d (Ctrl+C stops)" % (args.host, port),
        file=sys.stderr,
        flush=True,
    )
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        pass
    finally:
        broker.stop()
        if log is not sys.stdout:
            log.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
