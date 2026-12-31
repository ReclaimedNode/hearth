#!/usr/bin/env python3
"""A web server that slow, silent, half-sent or odd requests can't tie up (2.0.3, security audit). Standard library only.

Used by the family front door (frontdoor.py) and by each person's Jarvis (server.py). Python's own ThreadingHTTPServer
gives every connection a thread and waits for its request for as long as it takes, so a few hundred half-sent requests
from anyone who can reach the address would stop it. Here:

  * at most MAX_AT_ONCE connections are open; when they all are, the one that has kept us waiting longest makes room;
  * a request line and its headers must arrive within HEAD_WITHIN seconds, a body within a time that fits its size;
  * a request whose length is unclear (a chunked body, two different lengths, "+5", a header that can't be read) is refused and the connection closed.
    What is left unread would otherwise be taken for the NEXT request on the connection, which behind a proxy that keeps
    connections open may be somebody else's;
  * what goes wrong before our own code is asked (a method nobody handles, a garbled request) gets a short plain answer. Python's
    own error page, and its version in the Server header, told every visitor what runs here (2.4.4, penetration test).

A server class uses Server; its handler puts Guard first and reads every body with self.take_body(n).
"""
import functools
import re
import socket
import sys
import threading
import time
import traceback
from http import HTTPStatus
from http.server import ThreadingHTTPServer

NEVER = ("accelerometer", "geolocation", "gyroscope", "hid", "magnetometer", "midi", "payment", "serial", "usb")
SENSES = ("camera", "display-capture", "microphone")


def may_use(*own):
    """The Permissions-Policy header (2.4.5): what no page of ours needs is off, also for anything that got into one. `own` is what this page may ask for."""
    return ", ".join([f"{n}=({'self' if n in own else ''})" for n in SENSES] + [n + "=()" for n in NEVER])


MAX_AT_ONCE = 256
HEAD_WITHIN = 30                             # seconds; also how long a kept-open connection may sit unused
BODY_WITHIN, BODY_RATE = 30, 50_000          # a body: this many seconds, and one more for every 50 KB
ANSWER_WITHIN = 600                          # seconds one write of an answer may take (a video on slow Wi-Fi)


class Server(ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 128

    def __init__(self, *a, **kw):
        self.waiting, self.open_now, self.guard_lock = {}, 0, threading.Lock()      # socket -> (due, since)
        super().__init__(*a, **kw)
        threading.Thread(target=self._hurry, daemon=True, name="slow callers").start()

    def expect(self, sock, seconds):
        """This connection owes us something within `seconds`."""
        now = time.monotonic()
        with self.guard_lock:
            self.waiting[sock] = (now + seconds, now)

    def arrived(self, sock):
        with self.guard_lock:
            self.waiting.pop(sock, None)

    @staticmethod
    def _cut(sock):
        try:
            sock.shutdown(socket.SHUT_RDWR)      # wakes its thread, which then ends
        except OSError:
            pass

    def _hurry(self):
        while True:
            time.sleep(1)
            now = time.monotonic()
            with self.guard_lock:
                late = [s for s, (due, _) in self.waiting.items() if due < now]
                for s in late:
                    self.waiting.pop(s, None)
            for s in late:
                self._cut(s)

    def process_request(self, request, client_address):
        oldest = None
        with self.guard_lock:
            if self.open_now >= MAX_AT_ONCE:
                oldest = min(self.waiting, key=lambda s: self.waiting[s][1], default=None)
                if oldest is not None:
                    self.waiting.pop(oldest)
            full = self.open_now >= MAX_AT_ONCE and oldest is None
            if not full:
                self.open_now += 1
        if oldest is not None:
            self._cut(oldest)
        if full:
            self.shutdown_request(request)
            return
        self.expect(request, HEAD_WITHIN)
        try:
            super().process_request(request, client_address)
        except BaseException:
            self._over(request)
            raise

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self._over(request)

    def _over(self, request):
        with self.guard_lock:
            self.waiting.pop(request, None)
            self.open_now -= 1

    def handle_error(self, request, client_address):
        e = sys.exc_info()[1]
        if not isinstance(e, OSError):               # a caller that went away is not worth a line
            super().handle_error(request, client_address)


class _HeaderLines:
    """The request while its headers are read. Python's parser stops at the first line that is no header ("Content-Length : 5", a stray word) and keeps quiet
    about it: every header after it, the length too, would be missing, and the body would be taken for the next request. It also takes a lone carriage return for
    the end of a line, which no proxy does, and joins folded ones. So a line that isn't plainly "Name: value" is noticed here (audit of 2.5.2)."""
    LINE = re.compile(rb"[!#$%&'*+.^_`|~0-9A-Za-z-]+:[^\r\n\0]*\r?\n|\r?\n")

    def __init__(self, f):
        self.f, self.odd = f, False

    def readline(self, *n):
        line = self.f.readline(*n)
        self.odd = self.odd or not self.LINE.fullmatch(line)
        return line


def always_answers(do):
    """Around a do_...: what nobody thought of (a list where a word belongs) gets an answer too, not a line that goes dead (2.6)."""
    @functools.wraps(do)
    def run(self):
        try:
            return do(self)
        except OSError:                          # the caller went away
            raise
        except Exception:  # noqa: BLE001
            if getattr(self, "_began", None) is self.headers:
                raise                            # in the middle of an answer: only the end of the connection can say so
            traceback.print_exc()
            return self.send_error(500, "that could not be handled")
    return run


class Guard:
    """Before BaseHTTPRequestHandler in a handler's list of base classes."""

    def send_response(self, *a, **kw):
        self._began = getattr(self, "headers", None)
        super().send_response(*a, **kw)

    def version_string(self):
        return "Hearth"                          # the Server header: no Python, no version

    def send_error(self, code, message=None, explain=None):
        """In place of Python's error page. A method nobody handles is a 405 that names the ones there are."""
        code, more = int(code), []
        if code == 501:
            code = 405
            more = [("Allow", ", ".join(m for m in ("GET", "HEAD", "POST", "PUT", "DELETE") if hasattr(self, "do_" + m)))]
        phrase = HTTPStatus(code).phrase
        if code in (400, 405, 414, 431, 505):    # Python's own words for these repeat what was sent
            message = None
        body = (explain or message or phrase).encode("utf-8", "replace")
        self.send_response(code, phrase)
        for k, v in more + [("Content-Type", "text/plain; charset=utf-8"), ("Content-Length", str(len(body))), ("Cache-Control", "no-store"),
                            ("X-Content-Type-Options", "nosniff"), ("Connection", "close")]:
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def handle_one_request(self):
        self.server.expect(self.connection, HEAD_WITHIN)
        try:
            super().handle_one_request()
        finally:
            self.server.arrived(self.connection)

    def parse_request(self):
        self.rfile, whole = (lines := _HeaderLines(self.rfile)), self.rfile
        try:
            if not super().parse_request():
                return False
        finally:
            self.rfile = whole
        self.server.arrived(self.connection)
        self.connection.settimeout(ANSWER_WITHIN)
        if lines.odd:
            self.close_connection = True
            self.send_error(400, explain="one of the headers can't be read")
            return False
        if "\0" in self.path or "%00" in self.path:             # in no address of ours, and no file name can hold it
            self.close_connection = True
            self.send_error(400, explain="that address can't be read")
            return False
        lengths = self.headers.get_all("Content-Length") or []
        if self.headers.get("Transfer-Encoding") is not None or len(set(lengths)) > 1 or \
                any(not re.fullmatch(r"[0-9]{1,12}", v.strip()) for v in lengths):
            self.close_connection = True
            self.send_error(411 if not lengths else 400, explain="say how long the request is, once, as a plain number")
            return False
        return True

    def handle_expect_100(self):
        """"May I send it?", before a large body (curl asks so). A line of its own, not an answer: none of the headers of an answer belong to it."""
        self.wfile.write(b"HTTP/1.1 100 Continue\r\n\r\n")
        return True

    def body_length(self):
        return int((self.headers.get("Content-Length") or "0").strip() or 0)

    def take_body(self, n):
        """Exactly n bytes of this request's body, or None when they did not all come in time."""
        self._took = self.headers                # this request's body was read: the next request begins where it should
        self.server.expect(self.connection, BODY_WITHIN + n / BODY_RATE)
        try:
            raw = self.rfile.read(n) if n > 0 else b""
        except OSError:
            raw = b""
        finally:
            self.server.arrived(self.connection)
        if len(raw) != max(0, n):
            self.close_connection = True
            return None
        return raw
