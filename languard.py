#!/usr/bin/env python3
"""LAN guard: no MODEL may be anywhere but the local network. Python 3 standard library only.
(Reading the web is allowed, through open_web() below, and is logged as WEB so it can never hide a model call.)

Every model request (brain, voice, ears, SearXNG) goes through open_lan(), which:
  * resolves the host and refuses it unless EVERY address is loopback, RFC 1918 private,
    link-local, or IPv6 unique-local;
  * ignores HTTP(S)_PROXY environment variables, so traffic can't be routed to an outside proxy;
  * refuses redirects, so a LAN server can't bounce a request to the internet.
Incoming requests are checked with client_allowed(), so only machines on the LAN can use the server.
"""
import http.client
import ipaddress
import socket
import threading as _threading
import urllib.error
import urllib.parse
import urllib.request


class NotLocal(Exception):
    """A URL or address points outside the local network."""


def _ip_is_lan(ip):
    a = ipaddress.ip_address(ip)
    if getattr(a, "ipv4_mapped", None):
        a = a.ipv4_mapped
    if a.is_loopback or a.is_link_local:
        return True
    if a.version == 4:
        return any(a in ipaddress.ip_network(n) for n in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"))
    return a in ipaddress.ip_network("fc00::/7")


# ---------------------------------------------------------------- CHECKED AND USED ARE THE SAME ADDRESS (2.0.3)
# check_url() and its sisters look a name up to say no early, in words. The connection then looked it up AGAIN, and a name
# server that answers differently the second time (DNS rebinding) got a public page's address checked and the hub's own, or
# the router's, connected to. So the connection itself asks the rule about the very address it is about to use.
_PIN = _threading.local()


def _pinned_connect(addr, timeout=socket._GLOBAL_DEFAULT_TIMEOUT, source_address=None, **kw):  # noqa: SLF001 - urllib's own default
    rule = getattr(_PIN, "rule", None)
    if rule is None:
        return socket.create_connection(addr, timeout, source_address)
    host, port = addr
    last = None
    for info in socket.getaddrinfo(host, port, 0, socket.SOCK_STREAM):
        ip = info[4][0]
        why = rule(ip)
        if why:
            raise NotLocal(f"{host} is {ip}: {why}")
        try:
            return socket.create_connection((ip, port), timeout, source_address)
        except OSError as e:
            last = e
    raise last or OSError(f"no address for {host}")


class _HTTPConnection(http.client.HTTPConnection):
    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self._create_connection = _pinned_connect


class _HTTPSConnection(http.client.HTTPSConnection):
    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self._create_connection = _pinned_connect


class _HTTP(urllib.request.HTTPHandler):
    def http_open(self, req):
        return self.do_open(_HTTPConnection, req)


class _HTTPS(urllib.request.HTTPSHandler):
    def https_open(self, req):
        return self.do_open(_HTTPSConnection, req, context=self._context)


def _open_pinned(opener, req, timeout, rule):
    prev = getattr(_PIN, "rule", None)
    _PIN.rule = rule
    try:
        return opener.open(req, timeout=timeout)
    except urllib.error.URLError as e:
        if isinstance(getattr(e, "reason", None), NotLocal):
            raise e.reason from None
        raise
    finally:
        _PIN.rule = prev


def _lan_rule(ip):
    return None if _ip_is_lan(ip) else "outside the local network"


def _web_rule(allow_lan):
    """Why a page may not be read from this address, or None. Without allow_lan only addresses of the public internet will
    do: that also leaves out carrier and Tailscale addresses (100.64.0.0/10) and IPv6 forms that wrap a private address."""
    def rule(ip):
        a = ipaddress.ip_address(str(ip).split("%")[0])
        a = getattr(a, "ipv4_mapped", None) or a
        if a.is_loopback or a.is_link_local or a.is_unspecified or a.is_multicast or getattr(a, "is_site_local", False):
            return "web reads never go to this machine or link-local addresses"
        if _ip_is_lan(str(a)):
            return None if allow_lan else "on the LAN; Jarvis reads LAN addresses only when sir names them"
        inner = getattr(a, "sixtofour", None) or (getattr(a, "teredo", None) or (None, None))[1]
        if a.version == 6 and a in ipaddress.ip_network("64:ff9b::/96"):
            inner = ipaddress.ip_address(int(a) & 0xFFFFFFFF)
        if inner is not None:
            return rule(str(inner))
        return None if a.is_global else "not an address on the public internet"
    return rule


def _cloud_rule(ip):
    a = ipaddress.ip_address(str(ip).split("%")[0])
    a = getattr(a, "ipv4_mapped", None) or a
    return "not a cloud address" if a.is_loopback or a.is_link_local or a.is_unspecified else None


def check_url(url):
    """Raise NotLocal unless url is http(s) to a host that resolves only to LAN addresses."""
    p = urllib.parse.urlsplit(url)
    if p.scheme not in ("http", "https") or not p.hostname:
        raise NotLocal(f"{url!r} is not an http(s) URL")
    try:
        infos = socket.getaddrinfo(p.hostname, p.port or (443 if p.scheme == "https" else 80), proto=socket.IPPROTO_TCP)
    except socket.gaierror as e:
        raise NotLocal(f"cannot resolve {p.hostname}: {e}")
    addrs = sorted({i[4][0] for i in infos})
    if any(a.startswith("192.0.2.") for a in addrs):   # 2.0.3: the template's examples (RFC 5737: they belong to nobody). Worded
        # like a name that is not there yet, which every caller already treats as "not now" and not as "a cloud" or a refusal to start.
        raise NotLocal(f"cannot resolve {p.hostname}: it is the example address from the template, nothing is set up there yet")
    outside = [a for a in addrs if not _ip_is_lan(a)]
    if outside:
        raise NotLocal(f"{p.hostname} resolves to {', '.join(outside)}, which is outside the local network")
    return addrs


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise NotLocal(f"refused a {code} redirect to {newurl}")


_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect(), _HTTP(), _HTTPS())


def _unchecked_tls():
    """1.30.0: for a machine on the home network that makes its own certificate (a UniFi console, for one). Only ever
    used by open_lan(..., own_certificate=True), which has already refused any address that is not on the LAN."""
    import ssl
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    return urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect(), _HTTP(), _HTTPS(context=ctx))


_OWN_CERT_OPENER = _unchecked_tls()


import os as _os
import re as _re
import time as _time

OUTBOUND_LOG = _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "logs", "outbound.log")
_LOG_LOCK = _threading.Lock()
_MAX_TURN_RECORDS = 2000
OUTBOUND_MAX_BYTES = 10_000_000                  # outbound.log rolls over to .1 .. .3 past this


def _rotate_outbound():
    """Called with _LOG_LOCK held."""
    try:
        if _os.path.getsize(OUTBOUND_LOG) < OUTBOUND_MAX_BYTES:
            return
    except OSError:
        return
    for i in (2, 1):
        if _os.path.exists(f"{OUTBOUND_LOG}.{i}"):
            _os.replace(f"{OUTBOUND_LOG}.{i}", f"{OUTBOUND_LOG}.{i + 1}")
    _os.replace(OUTBOUND_LOG, f"{OUTBOUND_LOG}.1")


# ---------------------------------------------------------------- THE WATCHER
# Every outbound connection the server opens is recorded twice over:
#   layer "http": requests made through open_lan(), with host, path and the reason (which feature asked);
#   layer "tcp" : EVERY TCP connect() made by any code in this process (installed by watch_sockets()), so nothing
#                 can slip past by not using open_lan().
# Records are grouped into turns: a turn starts with each /chat question or with POST /drill/start.
_CTX = _threading.local()
_TURNS = []                      # newest last; each {"id", "label", "started", "server": [...], "browser": [...]}
_MAX_TURNS = 20


def set_reason(reason):
    """Tag every connection made by this thread from now on (server.py sets it per request)."""
    _CTX.reason = reason


def new_turn(label=""):
    with _LOG_LOCK:
        t = {"id": f"t{int(_time.time() * 1000)}", "label": label, "started": _time.time(), "server": [], "browser": []}
        _TURNS.append(t)
        del _TURNS[:-_MAX_TURNS]
        return t["id"]


def get_turn(turn_id=None):
    with _LOG_LOCK:
        if not _TURNS:
            return None
        if turn_id:
            return next((dict(t) for t in reversed(_TURNS) if t["id"] == turn_id), None)
        return dict(_TURNS[-1])


def add_browser_entries(turn_id, entries):
    with _LOG_LOCK:
        t = next((t for t in reversed(_TURNS) if t["id"] == turn_id), None) or (_TURNS[-1] if _TURNS else None)
        if t is None:
            return False
        t["browser"].extend(entries[:max(0, min(500, _MAX_TURN_RECORDS - len(t["browser"])))])
        return True


def _record(layer, host, port, path, verdict, reason=None, method=""):
    entry = {"t": round(_time.time(), 3), "layer": layer, "host": host, "port": port, "path": path,
             "method": method, "verdict": verdict, "reason": reason or getattr(_CTX, "reason", None) or "background"}
    with _LOG_LOCK:
        if _TURNS and len(_TURNS[-1]["server"]) < _MAX_TURN_RECORDS:   # background traffic between turns can't grow it forever
            _TURNS[-1]["server"].append(entry)
        if layer in ("http", "spawn"):
            try:
                _os.makedirs(_os.path.dirname(OUTBOUND_LOG), exist_ok=True)
                _rotate_outbound()
                where = f"{host}:{port}{path}" if layer == "http" else f"{host}"
                with open(OUTBOUND_LOG, "a", encoding="utf-8") as f:
                    f.write(f"{_time.strftime('%Y-%m-%d %H:%M:%S')} {verdict:7} {method} {where}  [{entry['reason']}]\n")
            except OSError:
                pass


def _log(method, url, verdict, reason=None):
    """One line per outbound request: time, method, host and path, reason. Never bodies, headers or keys."""
    p = urllib.parse.urlsplit(url)
    path = _re.sub(r"^((?:/file)?/bot)[^/]+", r"\1...", p.path)        # 2.1.0: Telegram's address holds the bot's key
    _record("http", p.hostname, p.port or (443 if p.scheme == "https" else 80), path, verdict, reason, method)


def watch_sockets():
    """Record every TCP connect() made by this process, whoever makes it."""
    if getattr(socket.socket, "_jarvis_watched", False):
        return
    real_connect, real_connect_ex = socket.socket.connect, socket.socket.connect_ex

    def note(sock, addr):
        try:
            if sock.family in (socket.AF_INET, socket.AF_INET6) and sock.type == socket.SOCK_STREAM:
                _record("tcp", str(addr[0]), int(addr[1]), "", "CONNECT")
        except Exception:  # noqa: BLE001 - the watcher must never break a connection
            pass

    def connect(sock, addr):
        note(sock, addr)
        return real_connect(sock, addr)

    def connect_ex(sock, addr):
        note(sock, addr)
        return real_connect_ex(sock, addr)

    socket.socket.connect, socket.socket.connect_ex = connect, connect_ex
    socket.socket._jarvis_watched = True


def open_lan(req, timeout, reason=None, own_certificate=False):
    """urlopen() for LAN-only traffic. req is a urllib.request.Request. own_certificate: the machine signs its own
    https certificate (no public name to check it against); the address must still be on the home network."""
    if reason:
        prev = getattr(_CTX, "reason", None)
    try:
        check_url(req.full_url)
    except NotLocal:
        _log(req.get_method(), req.full_url, "REFUSED", reason)
        raise
    _log(req.get_method(), req.full_url, "SENT", reason)
    if reason:
        _CTX.reason = reason                 # the tcp record underneath carries the same reason
    try:
        return _open_pinned(_OWN_CERT_OPENER if own_certificate else _OPENER, req, timeout, _lan_rule)
    finally:
        if reason:
            _CTX.reason = prev


# ---------------------------------------------------------------- THE WEB (Jarvis reading the internet)
# Models (brains, voices, ears) stay LAN-only through open_lan() above. Reading the web is a separate, deliberate
# path: open_web() may go to the internet, and every request is logged with verdict WEB and a reason starting
# "web:", so the drill can tell "Jarvis read a page" apart from "a model call leaked".
# It refuses: non-http(s); this machine and link-local (169.254.x: cloud metadata) always; LAN addresses unless sir
# typed that address himself (allow_lan=True), so a web page or a search result can never steer Jarvis at the LAN;
# and any redirect that lands on a refused address. Proxies are ignored, bodies are capped.
WEB_MAX_BYTES = 4 * 1024 * 1024
WEB_AGENT = "Mozilla/5.0 (compatible; Jarvis/1.0; household assistant)"


class _Redirect(Exception):
    def __init__(self, code, url):
        super().__init__(url)
        self.code, self.url = code, url


class _CatchRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise _Redirect(code, newurl)


_WEB_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}), _CatchRedirect(), _HTTP(), _HTTPS())


def check_web(url, allow_lan=False):
    """Raise NotLocal (used here as 'not allowed') unless url is a web address Jarvis may read."""
    p = urllib.parse.urlsplit(url)
    if p.scheme not in ("http", "https") or not p.hostname:
        raise NotLocal(f"{url!r} is not an http(s) URL")
    try:
        infos = socket.getaddrinfo(p.hostname, p.port or (443 if p.scheme == "https" else 80), proto=socket.IPPROTO_TCP)
    except socket.gaierror as e:
        raise NotLocal(f"cannot resolve {p.hostname}: {e}")
    rule = _web_rule(allow_lan)
    for a in sorted({i[4][0] for i in infos}):
        why = rule(a)
        if why:
            raise NotLocal(f"{p.hostname} is {a}: {why}")
    return p.hostname


class WebGate:
    """The way out for a browser Jarvis opens on somebody else's site (2.0.3): a small proxy on this machine's loopback that
    looks each name up itself, refuses every address that is not on the public internet, and connects to exactly the address
    it checked. So a page can't lead that browser to this server or the house, not even by a public name that points there."""

    def __init__(self, reason="web: a browser Jarvis opened", rule=None):
        self.reason, self.rule, self.refused = reason, rule or _web_rule(False), []
        self._seen, self._slots = set(), _threading.BoundedSemaphore(128)
        self.sock = socket.socket()
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen(64)
        self.port = self.sock.getsockname()[1]
        _threading.Thread(target=self._serve, daemon=True, name="web gate").start()

    def close(self):
        for f in (lambda: self.sock.shutdown(socket.SHUT_RDWR), self.sock.close):
            try:
                f()
            except OSError:
                pass

    def _serve(self):
        while True:
            try:
                c, _ = self.sock.accept()
            except OSError:
                return
            if not self._slots.acquire(blocking=False):
                c.close()
                continue
            _threading.Thread(target=self._one, args=(c,), daemon=True).start()

    def _dial(self, host, port):
        prev = getattr(_PIN, "rule", None)
        _PIN.rule = self.rule
        _CTX.reason = self.reason
        try:
            return _pinned_connect((host, port), 15)
        finally:
            _PIN.rule = prev

    def _one(self, c):
        up = None
        try:
            c.settimeout(20)
            head = b""
            while b"\r\n\r\n" not in head:
                more = c.recv(8192)
                if not more or len(head) > 65536:
                    return
                head += more
            line, _, rest = head.partition(b"\r\n")
            method, target, version = line.decode("latin-1").split(" ", 2)
            tunnel = method.upper() == "CONNECT"
            u = urllib.parse.urlsplit("//" + target if tunnel else target)
            host, port = u.hostname or "", u.port or (443 if tunnel else 80)
            if not host or not (tunnel or u.scheme == "http"):
                c.sendall(b"HTTP/1.1 400 Bad Request\r\nConnection: close\r\n\r\n")
                return
            shown = f"[{host}]" if ":" in host else host
            if (host, port) not in self._seen:
                self._seen.add((host, port))
                _log(method, f"{'https' if tunnel else 'http'}://{shown}:{port}/", "WEB", self.reason)
            try:
                up = self._dial(host, port)
            except (NotLocal, OSError, UnicodeError) as e:
                if isinstance(e, NotLocal):
                    self.refused.append(host)
                    _log(method, f"http://{shown}:{port}/", "REFUSED", self.reason)
                c.sendall(b"HTTP/1.1 502 Bad Gateway\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
                return
            if tunnel:
                c.sendall(b"HTTP/1.1 200 OK\r\n\r\n")
                up.sendall(rest.partition(b"\r\n\r\n")[2])
            else:                                     # plain http: one request per connection, so the next one is checked again
                hdrs, _, body = rest.partition(b"\r\n\r\n")
                keep = [h for h in hdrs.split(b"\r\n") if h.split(b":")[0].strip().lower() not in (b"connection", b"proxy-connection", b"keep-alive")]
                path = (u.path or "/") + ("?" + u.query if u.query else "")
                up.sendall(f"{method} {path} {version}\r\n".encode("latin-1") + b"\r\n".join(keep + [b"Connection: close"]) + b"\r\n\r\n" + body)
            for s in (c, up):
                s.settimeout(120)
            t = _threading.Thread(target=self._pump, args=(c, up), daemon=True)
            t.start()
            self._pump(up, c)
            t.join(130)
        except (OSError, ValueError):
            pass
        finally:
            for s in (c, up):
                try:
                    s and s.close()
                except OSError:
                    pass
            self._slots.release()

    @staticmethod
    def _pump(a, b):
        try:
            while True:
                d = a.recv(65536)
                if not d:
                    break
                b.sendall(d)
        except OSError:
            pass
        for s, how in ((b, socket.SHUT_WR),):
            try:
                s.shutdown(how)
            except OSError:
                pass


def open_web(url, timeout=12, reason="web", allow_lan=False, max_bytes=WEB_MAX_BYTES, accept="text/html,text/plain;q=0.9,*/*;q=0.5"):
    """GET a web page. Returns (final_url, content_type, body_bytes). Follows up to 5 redirects, re-checking each hop."""
    reason = reason if reason.startswith("web") else "web: " + reason
    prev = getattr(_CTX, "reason", None)
    try:
        for _hop in range(6):
            try:
                check_web(url, allow_lan)
            except NotLocal:
                _log("GET", url, "REFUSED", reason)
                raise
            _log("GET", url, "WEB", reason)
            _CTX.reason = reason
            req = urllib.request.Request(url, headers={"User-Agent": WEB_AGENT, "Accept": accept,
                                                       "Accept-Language": "en-US,en;q=0.8"})
            try:
                with _open_pinned(_WEB_OPENER, req, timeout, _web_rule(allow_lan)) as r:
                    body = r.read(max_bytes + 1)
                    if len(body) > max_bytes:
                        body = body[:max_bytes]
                    return r.geturl(), (r.headers.get("Content-Type") or "").lower(), body
            except _Redirect as rd:
                url = urllib.parse.urljoin(url, rd.url)
                allow_lan = False            # a redirect is the site's choice, not sir's: never into the LAN
                continue
        raise NotLocal("too many redirects")
    finally:
        _CTX.reason = prev


# ---------------------------------------------------------------- CLOUD (models and services on the internet)
# Allowed only when config.json says "network": {"models_lan_only": false} (sir's choice, 2026-10-29), and for
# services (Google, Telegram, Retell, ...). Logged as CLOUD with the feature's reason, so the drill and the outbound
# log show exactly which model or service was reached. Proxies ignored; redirects refused; this machine and
# link-local are never "the cloud".
def _check_cloud(url):
    p = urllib.parse.urlsplit(url)
    if p.scheme != "https" or not p.hostname:
        raise NotLocal(f"{url!r}: cloud calls must be https")
    try:
        infos = socket.getaddrinfo(p.hostname, p.port or 443, proto=socket.IPPROTO_TCP)
    except socket.gaierror as e:
        raise NotLocal(f"cannot resolve {p.hostname}: {e}")
    for a in {i[4][0] for i in infos}:
        why = _cloud_rule(a)
        if why:
            raise NotLocal(f"{p.hostname} is {a}: {why}")


def open_cloud(req, timeout, reason="cloud", follow=()):
    """urlopen() for a model or service on the internet. req is a urllib.request.Request.
    follow: host suffixes a redirect may land on (e.g. ("googleapis.com", "googleusercontent.com") for a Drive export);
    each hop is re-checked and logged as CLOUD. Without it every redirect is refused."""
    reason = reason if reason.startswith("cloud") else "cloud: " + reason
    prev = getattr(_CTX, "reason", None)
    try:
        for _hop in range(6):
            try:
                _check_cloud(req.full_url)
            except NotLocal:
                _log(req.get_method(), req.full_url, "REFUSED", reason)
                raise
            _log(req.get_method(), req.full_url, "CLOUD", reason)
            _CTX.reason = reason
            if not follow:
                return _open_pinned(_OPENER, req, timeout, _cloud_rule)
            try:
                return _open_pinned(_CLOUD_FOLLOW_OPENER, req, timeout, _cloud_rule)
            except _Redirect as rd:
                nxt = urllib.parse.urljoin(req.full_url, rd.url)
                host = (urllib.parse.urlsplit(nxt).hostname or "").lower()
                if not any(host == s or host.endswith("." + s) for s in follow):
                    _log(req.get_method(), nxt, "REFUSED", reason + " (redirect to an unlisted host)")
                    raise NotLocal(f"refused a {rd.code} redirect to {nxt}")
                hdrs = {k: v for k, v in req.header_items() if k.lower() != "host"}
                if (urllib.parse.urlsplit(nxt).hostname or "").lower() != (urllib.parse.urlsplit(req.full_url).hostname or "").lower():
                    hdrs = {k: v for k, v in hdrs.items() if k.lower() != "authorization"}   # never hand a token to another host
                req = urllib.request.Request(nxt, headers=hdrs, method="GET")
        raise NotLocal("too many redirects")
    finally:
        _CTX.reason = prev


_CLOUD_FOLLOW_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}), _CatchRedirect(), _HTTP(), _HTTPS())


def note_cloud(method, url, reason="cloud"):
    """For the one outside call that cannot go through open_cloud (Apple's push service speaks only HTTP/2, so apns.py
    hands it to the system's curl): the same check and the same CLOUD line in outbound.log, before the program starts.
    Raises NotLocal exactly as open_cloud would. `url` may be shortened for the log; the host is what is checked."""
    reason = reason if reason.startswith("cloud") else "cloud: " + reason
    try:
        _check_cloud(url)
    except NotLocal:
        _log(method, url, "REFUSED", reason)
        raise
    _log(method, url, "CLOUD", reason)


class _StopRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None                      # not followed: the caller sees an HTTPError carrying the 3xx code


_SELF_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}), _StopRedirect())


def open_self(req, timeout, reason="tool: this Jarvis"):
    """For Jarvis's own command-line tools (preflight, drill, measure, the transfer installer) talking to a Jarvis
    server: LAN only, proxies ignored, redirects not followed (a 3xx comes back as an HTTPError). A refused address
    raises URLError (an OSError), so the tools' usual error handling covers it. Not written to outbound.log: these are
    sir's own tools in their own process (and may run as another user, who must not take over the service's log)."""
    try:
        check_url(req.full_url)
    except NotLocal as e:
        raise urllib.error.URLError(f"refused by the LAN guard ({reason}): {e}")
    secret = own_server_cfg().get("door_secret")
    host = (urllib.parse.urlsplit(req.full_url).hostname or "").lower()
    if secret and host in ("127.0.0.1", "localhost", "::1") and not req.has_header("X-jarvis-door"):
        req.add_header("X-Jarvis-Door", str(secret))      # family mode: this copy's own tools pass its front-door lock
    return _SELF_OPENER.open(req, timeout=timeout)


def own_server_cfg():
    """config.json "server" of the Jarvis this tool belongs to (the folder it runs from). {} if unreadable."""
    try:
        with open(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "config.json"), encoding="utf-8") as f:
            import json as _json
            return _json.load(f).get("server") or {}
    except (OSError, ValueError):
        return {}


def self_url():
    """http://127.0.0.1:<this copy's port>: where this folder's own Jarvis listens (KG_URL overrides)."""
    env = _os.environ.get("KG_URL")
    if env:
        return env.rstrip("/")
    return f"http://127.0.0.1:{int(_os.environ.get('KG_PORT') or own_server_cfg().get('port') or 4700)}"


# ---------------------------------------------------------------- PROGRAMS Jarvis starts (Chrome, OpenCode, npx, ...)
# A program Jarvis launches opens its own connections, outside this process's watcher. Each launch is recorded in
# outbound.log as SPAWN with what the program may contact, its environment drops proxy variables, and the programs
# that phone home on their own are started with their telemetry, update checks and background services switched off.
PROXY_VARS = ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "FTP_PROXY", "NO_PROXY", "http_proxy", "https_proxy", "all_proxy",
              "ftp_proxy", "no_proxy")
QUIET_ENV = {
    "DO_NOT_TRACK": "1",                       # honoured by many CLIs (consoledonottrack.com)
    "NO_UPDATE_NOTIFIER": "1",                 # node's update-notifier
    "npm_config_update_notifier": "false",     # npm's own "new version" check
    "npm_config_fund": "false",
    "npm_config_audit": "false",               # npm audit posts the dependency list to the registry
    "HF_HUB_OFFLINE": "1",                     # Hugging Face: no model downloads at runtime
    "HF_HUB_DISABLE_TELEMETRY": "1",
    "TRANSFORMERS_OFFLINE": "1",
}


def child_env(extra=None, base=None):
    """The environment for a program Jarvis starts: no proxy variables, quiet switches on, then `extra`."""
    env = dict(_os.environ if base is None else base)
    for k in PROXY_VARS:
        env.pop(k, None)
    env.update(QUIET_ENV)
    env.update({k: str(v) for k, v in (extra or {}).items()})
    return env


# Chrome / Chromium / Edge with its background services off. Sources: chrome-launcher's chrome-flags-for-tools.md
# (background networking, component updates, sync, UMA, crash dumps, domain reliability, phishing model, default apps,
# component extensions); --no-pings, --disable-field-trial-config and the --disable-features names are Chromium switches
# used by Puppeteer/chrome-launcher defaults. What a page itself loads is the page's business (a teardown reads the site).
QUIET_CHROME_FLAGS = [
    "--disable-background-networking", "--disable-component-update", "--disable-sync", "--disable-domain-reliability",
    "--metrics-recording-only", "--disable-breakpad", "--disable-crash-reporter", "--disable-client-side-phishing-detection",
    "--disable-default-apps", "--disable-component-extensions-with-background-pages", "--no-pings", "--no-first-run",
    "--no-default-browser-check", "--disable-field-trial-config", "--no-service-autorun", "--password-store=basic",
    "--use-mock-keychain",
    "--disable-features=Translate,OptimizationHints,OptimizationGuideModelDownloading,MediaRouter,DialMediaRouteProvider,"
    "AutofillServerCommunication,CertificateTransparencyComponentUpdater,InterestFeedContentSuggestions,"
    "PrivacySandboxSettings4,SafeBrowsingEnhancedProtection",
]


def note_spawn(program, purpose, may_contact="nothing outside the LAN"):
    """Record (in outbound.log and the current turn) that Jarvis started a program that may open its own connections."""
    _record("spawn", _os.path.basename(str(program)), 0, "", "SPAWN", f"{purpose}; may contact: {may_contact}", "RUN")


ALLOW_CLOUD_MODELS = False          # set by server.load_config from config.json network.models_lan_only


def open_model(req, timeout, reason=None):
    """A model call: LAN models through open_lan; internet models only when the household allows cloud models."""
    host = urllib.parse.urlsplit(req.full_url).hostname or ""
    try:
        lan = all(_ip_is_lan(i[4][0]) for i in socket.getaddrinfo(host, None, proto=socket.IPPROTO_TCP))
    except (socket.gaierror, ValueError):
        lan = False
    if lan or not ALLOW_CLOUD_MODELS:
        return open_lan(req, timeout, reason=reason)
    return open_cloud(req, timeout, reason=reason or "cloud: model")


LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1", "::ffff:127.0.0.1"}


def is_this_machine(host):
    try:
        return host in LOCAL_HOSTS or ipaddress.ip_address(host).is_loopback
    except ValueError:
        return host in LOCAL_HOSTS


def client_allowed(ip):
    try:
        return _ip_is_lan(ip)
    except ValueError:
        return False


if __name__ == "__main__":
    import sys
    for u in sys.argv[1:] or ["http://127.0.0.1:8000", "http://192.168.1.230:8000", "https://api.openai.com/v1"]:
        try:
            print("OK     ", u, check_url(u))
        except NotLocal as e:
            print("REFUSED", u, "-", e)


# ---------------------------------------------------------------- a headless browser behind the family lock
def door_relay(target):
    """For preflight and the drill in family mode: headless Chrome can't add the front door's secret, so it loads the
    page from this tiny relay on 127.0.0.1 (a random port), which adds it and passes everything else through as is.
    Returns (base_url, stop). With no door_secret configured: (target, a no-op)."""
    secret = own_server_cfg().get("door_secret")
    if not secret:
        return target.rstrip("/"), (lambda: None)
    import http.client
    import threading as _t
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
    t = urllib.parse.urlsplit(target)
    hop = {"connection", "keep-alive", "transfer-encoding", "upgrade", "content-length", "host"}

    class R(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *a):
            pass

        def _go(self):
            n = int(self.headers.get("Content-Length") or 0)
            body = self.rfile.read(n) if n else None
            h = {k: v for k, v in self.headers.items() if k.lower() not in hop}
            h["X-Jarvis-Door"] = str(secret)
            h["Host"] = self.headers.get("Host") or ""
            if body:
                h["Content-Length"] = str(len(body))
            try:
                c = http.client.HTTPConnection(t.hostname, t.port or 80, timeout=120)
                c.request(self.command, self.path, body=body, headers=h)
                r = c.getresponse()
                data = r.read()
                c.close()
            except OSError as e:
                self.send_error(502, str(e))
                return
            self.send_response(r.status)
            for k, v in r.getheaders():
                if k.lower() not in hop:
                    self.send_header(k, v)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(data)

        do_GET = do_POST = do_HEAD = do_PUT = do_DELETE = _go

    srv = ThreadingHTTPServer(("127.0.0.1", 0), R)
    srv.daemon_threads = True
    srv.handle_error = lambda *a: None                 # Chrome being stopped mid-connection is not news
    _t.Thread(target=srv.serve_forever, daemon=True, name="door relay").start()
    return f"http://127.0.0.1:{srv.server_address[1]}", srv.shutdown
