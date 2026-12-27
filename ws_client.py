#!/usr/bin/env python3
"""A small WebSocket client (RFC 6455): text in both directions, pings answered. Written for this project.

Used for Asterisk's events (phone_link.py) and for a browser this Jarvis opened itself (cleanchrome.py), so only for addresses at home:
languard checks and logs each one before it is dialled. Python 3 standard library only.
"""
import base64
import os
import socket
import struct
import urllib.parse

import languard

TEXT, CLOSE, PING, PONG = 1, 8, 9, 10


def _masked(mask, data):
    long = (mask * (len(data) // 4 + 1))[:len(data)]
    return (int.from_bytes(data, "big") ^ int.from_bytes(long, "big")).to_bytes(len(data), "big")


class WebSocket:
    def __init__(self, url, headers=None, who="the other side", reason="", hint=""):
        """who, hint: for the messages when it fails. reason: what the log says about it."""
        p = urllib.parse.urlsplit(url)
        languard.check_url(("https" if p.scheme == "wss" else "http") + "://" + p.netloc + "/")
        self.host, self.port = p.hostname, p.port or (443 if p.scheme == "wss" else 80)
        self.path = (p.path or "/") + (("?" + p.query) if p.query else "")
        self.headers, self.who, self.reason, self.hint = headers or {}, who, reason, hint
        self.sock = None
        self.buf = b""

    def connect(self, timeout=10):
        languard.check_url(f"http://{self.host}:{self.port}/")         # checked again at connect time, and logged
        languard._log("GET", f"http://{self.host}:{self.port}{self.path.split('?')[0]}", "SENT", self.reason)
        s = socket.create_connection((self.host, self.port), timeout=timeout)
        key = base64.b64encode(os.urandom(16)).decode()
        s.sendall((f"GET {self.path} HTTP/1.1\r\nHost: {self.host}:{self.port}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                   f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n"
                   + "".join(f"{k}: {v}\r\n" for k, v in self.headers.items()) + "\r\n").encode())
        answer = b""
        while b"\r\n\r\n" not in answer:
            chunk = s.recv(4096)
            if not chunk or len(answer) > 65536:
                raise ConnectionError(f"{self.who} closed the connection during the handshake")
            answer += chunk
        head, self.buf = answer.split(b"\r\n\r\n", 1)
        status = head.split(b"\r\n", 1)[0].decode(errors="replace")
        if " 101 " not in status + " ":
            raise ConnectionError(f"{self.who} refused the connection: {status}" + (f" ({self.hint})" if self.hint else ""))
        s.settimeout(None)
        self.sock = s

    def _read(self, n):
        if len(self.buf) < n:
            got, have = [self.buf], len(self.buf)
            while have < n:                                             # (joined once at the end: a page's whole source comes in one message)
                chunk = self.sock.recv(65536)
                if not chunk:
                    raise ConnectionError(f"{self.who} closed the connection")
                got.append(chunk)
                have += len(chunk)
            self.buf = b"".join(got)
        out, self.buf = self.buf[:n], self.buf[n:]
        return out

    def send(self, opcode, payload=b""):
        n, mask = len(payload), os.urandom(4)
        size = bytes([0x80 | n]) if n < 126 else bytes([0x80 | 126]) + struct.pack(">H", n) if n < 65536 else bytes([0x80 | 127]) + struct.pack(">Q", n)
        self.sock.sendall(bytes([0x80 | opcode]) + size + mask + _masked(mask, payload))

    def recv(self):
        """The next text message (str)."""
        parts = []
        while True:
            first, second = self._read(2)
            n = second & 0x7F
            if n > 125:
                n = struct.unpack(">H", self._read(2))[0] if n == 126 else struct.unpack(">Q", self._read(8))[0]
            mask = self._read(4) if second & 0x80 else None
            data, kind = self._read(n), first & 0x0F
            if mask:
                data = _masked(mask, data)
            if kind == PING:
                self.send(PONG, data)
            elif kind == CLOSE:
                raise ConnectionError(f"{self.who} closed the connection")
            elif kind != PONG:
                parts.append(data)
                if first & 0x80:
                    return b"".join(parts).decode("utf-8", "replace")

    def close(self):
        for last in (lambda: self.send(CLOSE), lambda: self.sock.shutdown(socket.SHUT_RDWR), lambda: self.sock.close()):
            try:
                last()
            except (OSError, AttributeError):
                pass
