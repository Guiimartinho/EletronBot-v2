"""Enough of an MQTT 3.1.1 broker for these tests, where there is no Mosquitto: messages of QoS
0 and 1, + and #, messages that are kept, wills, and one user."""
from __future__ import annotations

import socket
import struct
import threading


def matches(wanted: str, topic: str) -> bool:
    want, have = wanted.split("/"), topic.split("/")
    for i, part in enumerate(want):
        if part == "#":
            return True
        if i >= len(have) or part not in ("+", have[i]):
            return False
    return len(want) == len(have)


def _packet(kind: int, body: bytes) -> bytes:
    size, out = len(body), bytearray([kind])
    while True:
        size, digit = divmod(size, 128)
        out.append(digit | (0x80 if size else 0))
        if not size:
            return bytes(out) + body


def _text(value: str) -> bytes:
    data = value.encode()
    return struct.pack(">H", len(data)) + data


class _Reader:
    """The parts of a message's body, one after the other."""

    def __init__(self, body: bytes):
        self.body, self.at = body, 0

    def take(self, n: int) -> bytes:
        self.at += n
        return self.body[self.at - n:self.at]

    def text(self) -> bytes:
        return self.take(struct.unpack(">H", self.take(2))[0])

    def rest(self) -> bytes:
        return self.body[self.at:]


class SmallBroker:
    def __init__(self, user: str | None = None, password: str | None = None, port: int = 0):
        self.login = (user, password) if user else None
        self.kept: dict[str, bytes] = {}
        self.wants: dict[socket.socket, list[str]] = {}
        self.lock = threading.RLock()
        self.server = socket.create_server(("127.0.0.1", port))
        self.port = self.server.getsockname()[1]
        threading.Thread(target=self._accept, daemon=True).start()

    def close(self) -> None:
        self._cut(self.server)
        with self.lock:
            for s in list(self.wants):
                self._cut(s)

    @staticmethod
    def _cut(s: socket.socket) -> None:
        """Close it, and wake whoever waits on it: on Linux, closing it does not."""
        try:
            s.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        s.close()

    @staticmethod
    def _send(s: socket.socket, data: bytes) -> None:
        try:
            s.sendall(data)
        except OSError:
            pass

    def _accept(self) -> None:
        while True:
            try:
                s, _ = self.server.accept()
            except OSError:
                return
            threading.Thread(target=self._serve, args=(s,), daemon=True).start()

    def publish(self, topic: str, message: bytes, keep: bool) -> None:
        with self.lock:
            if keep and message:
                self.kept[topic] = message
            elif keep:
                self.kept.pop(topic, None)
            for s, wanted in list(self.wants.items()):
                if any(matches(w, topic) for w in wanted):
                    self._send(s, _packet(0x30, _text(topic) + message))

    def _serve(self, s: socket.socket) -> None:
        stream, will = s.makefile("rb"), None
        try:
            while first := stream.read(1):
                kind, flags, size, shift = first[0] >> 4, first[0] & 0x0F, 0, 0
                while True:
                    digit = stream.read(1)[0]
                    size |= (digit & 0x7F) << shift
                    shift += 7
                    if not digit & 0x80:
                        break
                body = _Reader(stream.read(size))
                if kind == 1:                                   # CONNECT
                    assert body.text() == b"MQTT"
                    has = body.take(4)[1]
                    body.text()                                 # the client's name
                    if has & 0x04:
                        will = body.text().decode(), body.text(), bool(has & 0x20)
                    given = tuple(body.text().decode() if has & bit else None for bit in (0x80, 0x40))
                    good = self.login is None or given == self.login
                    self._send(s, bytes([0x20, 2, 0, 0 if good else 5]))
                    if not good:
                        will = None
                        return
                    with self.lock:
                        self.wants[s] = []
                elif kind == 3:                                 # PUBLISH
                    topic = body.text().decode()
                    if flags & 0x06:
                        self._send(s, b"\x40\x02" + body.take(2))
                    self.publish(topic, body.rest(), bool(flags & 1))
                elif kind == 8:                                 # SUBSCRIBE
                    number, wanted = body.take(2), []
                    while body.rest():
                        wanted.append(body.text().decode())
                        body.take(1)
                    with self.lock:
                        self.wants[s] += wanted
                        self._send(s, _packet(0x90, number + bytes(len(wanted))))
                        for topic, message in self.kept.items():
                            if any(matches(w, topic) for w in wanted):
                                self._send(s, _packet(0x31, _text(topic) + message))
                elif kind == 12:                                # PINGREQ
                    self._send(s, b"\xD0\x00")
                elif kind == 14:                                # DISCONNECT: it leaves in peace
                    will = None
                    return
        except (OSError, IndexError):
            pass
        finally:
            with self.lock:
                self.wants.pop(s, None)
            self._cut(s)
            if will:
                self.publish(*will)
