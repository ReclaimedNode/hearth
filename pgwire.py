#!/usr/bin/env python3
"""pgwire: a small PostgreSQL client in the Python standard library (protocol 3.0).

Enough for Jarvis's shared database, with no pip packages (so a Mac or Windows copy needs nothing extra):
  * startup, SCRAM-SHA-256 (also md5 and cleartext), optional SSLRequest (sslmode disable | prefer | require)
  * simple queries, and extended queries with $1..$n parameters (text format), bytea in and out, NULLs
  * transactions (begin/commit/rollback or `with conn.transaction():`), errors carrying their SQLSTATE
  * timeouts, and a reconnect helper

The database is reached LAN-only by default (the same rule as Jarvis's models): a host outside the private ranges is
refused unless allow_remote=True is passed explicitly (only for a configured URL when cloud is allowed).

    c = pgwire.connect("postgresql://jarvis@192.168.1.206:5432/jarvis", password="...")
    rows = c.query("select path, size from files where size > $1", [1000])   # -> list of tuples
    c.close()
"""
import base64
import hashlib
import hmac
import os
import socket
import ssl
import struct
import threading
import urllib.parse

try:
    import languard
except Exception:  # noqa: BLE001 - usable on its own (tests, migrate on a fresh machine)
    languard = None


class Error(Exception):
    """A PostgreSQL error. .sqlstate is the 5-character code (e.g. '23505' unique violation), .fields the raw fields."""

    def __init__(self, message, sqlstate=None, fields=None):
        super().__init__(message)
        self.sqlstate = sqlstate
        self.fields = fields or {}


class InterfaceError(Error):
    """The connection itself failed (network, protocol, authentication)."""


def _ip_is_lan(ip):
    if languard is not None:
        return languard._ip_is_lan(ip)
    import ipaddress
    a = ipaddress.ip_address(ip)
    return a.is_private or a.is_loopback or a.is_link_local


def parse_url(url):
    """postgresql://user[:password]@host[:port]/db?sslmode=... -> dict."""
    u = urllib.parse.urlsplit(str(url or ""))
    if u.scheme not in ("postgresql", "postgres"):
        raise InterfaceError(f"not a postgresql:// URL: {url!r}")
    q = urllib.parse.parse_qs(u.query)
    return {"host": u.hostname or "127.0.0.1", "port": u.port or 5432, "user": urllib.parse.unquote(u.username or "postgres"),
            "password": urllib.parse.unquote(u.password) if u.password else None,
            "database": (u.path or "/").lstrip("/") or urllib.parse.unquote(u.username or "postgres"),
            "sslmode": (q.get("sslmode") or ["disable"])[0]}


# ---------------------------------------------------------------- SCRAM-SHA-256 (RFC 5802 / 7677)
def _hi(password, salt, iters):
    return hashlib.pbkdf2_hmac("sha256", password, salt, iters)


def _xor(a, b):
    return bytes(x ^ y for x, y in zip(a, b))


class _Scram:
    def __init__(self, password):
        self.password = password.encode("utf-8")
        self.nonce = base64.b64encode(os.urandom(18)).decode()
        self.first_bare = f"n=,r={self.nonce}"

    def client_first(self):
        return ("n,," + self.first_bare).encode()

    def client_final(self, server_first):
        self.server_first = server_first.decode()
        attrs = dict(kv.split("=", 1) for kv in self.server_first.split(","))
        if not attrs["r"].startswith(self.nonce):
            raise InterfaceError("SCRAM: the server's nonce does not extend ours")
        salt, iters = base64.b64decode(attrs["s"]), int(attrs["i"])
        salted = _hi(self.password, salt, iters)
        client_key = hmac.new(salted, b"Client Key", hashlib.sha256).digest()
        stored = hashlib.sha256(client_key).digest()
        final_wo_proof = f"c=biws,r={attrs['r']}"
        auth_msg = f"{self.first_bare},{self.server_first},{final_wo_proof}".encode()
        sig = hmac.new(stored, auth_msg, hashlib.sha256).digest()
        proof = base64.b64encode(_xor(client_key, sig)).decode()
        server_key = hmac.new(salted, b"Server Key", hashlib.sha256).digest()
        self.expected = base64.b64encode(hmac.new(server_key, auth_msg, hashlib.sha256).digest()).decode()
        return f"{final_wo_proof},p={proof}".encode()

    def verify(self, server_final):
        attrs = dict(kv.split("=", 1) for kv in server_final.decode().split(","))
        if "e" in attrs:
            raise InterfaceError(f"SCRAM: server error {attrs['e']}")
        if not hmac.compare_digest(attrs.get("v", ""), self.expected):
            raise InterfaceError("SCRAM: the server's signature is wrong (not the server we think it is)")


# ---------------------------------------------------------------- the connection
TEXT_OIDS_BYTEA = 17
_INT_OIDS = {20, 21, 23, 26}           # int8, int2, int4, oid
_FLOAT_OIDS = {700, 701, 1700}         # float4, float8, numeric
_BOOL_OID = 16


def _decode(oid, raw):
    if raw is None:
        return None
    if oid == TEXT_OIDS_BYTEA:
        s = raw.decode("ascii")
        if s.startswith("\\x"):
            return bytes.fromhex(s[2:])
        return _unescape_bytea(raw)
    s = raw.decode("utf-8")
    if oid in _INT_OIDS:
        return int(s)
    if oid in _FLOAT_OIDS:
        return float(s)
    if oid == _BOOL_OID:
        return s == "t"
    return s


def _unescape_bytea(raw):
    out, i = bytearray(), 0
    while i < len(raw):
        c = raw[i]
        if c == 0x5C:
            if raw[i + 1] == 0x5C:
                out.append(0x5C); i += 2
            else:
                out.append(int(raw[i + 1:i + 4], 8)); i += 4
        else:
            out.append(c); i += 1
    return bytes(out)


def _encode(v):
    """A Python value -> (text bytes or None, type oid 0 = let the server infer, 17 = bytea)."""
    if v is None:
        return None, 0
    if isinstance(v, (bytes, bytearray, memoryview)):
        return ("\\x" + bytes(v).hex()).encode("ascii"), TEXT_OIDS_BYTEA
    if isinstance(v, bool):
        return (b"t" if v else b"f"), _BOOL_OID
    if isinstance(v, (int, float)):
        return str(v).encode(), 0
    return str(v).encode("utf-8"), 0


class Connection:
    def __init__(self, host, port=5432, user="postgres", password=None, database=None, sslmode="disable",
                 timeout=10.0, allow_remote=False, reason="database"):
        self.params = dict(host=host, port=int(port), user=user, password=password, database=database or user,
                           sslmode=sslmode, timeout=timeout, allow_remote=allow_remote, reason=reason)
        self.lock = threading.RLock()
        self.sock = None
        self.server = {}
        self.in_tx = False
        self._connect()

    # ---- connect
    def _check_host(self, host, port):
        import ipaddress
        try:
            ips = [str(ipaddress.ip_address(host))]          # an address: checked as is, no lookup
        except ValueError:
            try:
                ips = [i[4][0] for i in socket.getaddrinfo(host, port, proto=socket.IPPROTO_TCP)]
            except socket.gaierror as e:
                raise InterfaceError(f"cannot resolve database host {host}: {e}")
        if not self.params["allow_remote"] and not all(_ip_is_lan(ip) for ip in ips):
            raise InterfaceError(f"database host {host} ({', '.join(ips)}) is not on the local network; refused")
        if languard is not None and hasattr(languard, "set_reason"):
            languard.set_reason(self.params["reason"])

    def _connect(self):
        p = self.params
        self._check_host(p["host"], p["port"])
        try:
            s = socket.create_connection((p["host"], p["port"]), timeout=p["timeout"])
        except OSError as e:
            raise InterfaceError(f"cannot reach the database at {p['host']}:{p['port']}: {e}")
        s.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        if p["sslmode"] in ("prefer", "require"):
            try:
                s.sendall(struct.pack("!ii", 8, 80877103))
                ans = s.recv(1)
                if ans == b"S":
                    ctx = ssl.create_default_context()
                    ctx.check_hostname = False
                    ctx.verify_mode = ssl.CERT_NONE             # LAN server with a self-signed certificate
                    s = ctx.wrap_socket(s, server_hostname=p["host"])
                elif p["sslmode"] == "require":
                    raise InterfaceError("the database does not offer SSL (sslmode=require)")
            except BaseException:
                s.close()
                raise
        self.sock = s
        self._buf = b""
        body = b"".join(k.encode() + b"\0" + str(v).encode() + b"\0"
                        for k, v in (("user", p["user"]), ("database", p["database"]), ("client_encoding", "UTF8"),
                                     ("application_name", "jarvis"))) + b"\0"
        try:
            self._send_raw(struct.pack("!ii", 8 + len(body), 196608) + body)
            self._authenticate()
        except BaseException:
            self._broken()                            # a failed SSL/sign-in never leaves the socket open
            raise

    def _authenticate(self):
        p = self.params
        scram = None
        while True:
            t, data = self._read()
            if t == b"R":
                code = struct.unpack("!i", data[:4])[0]
                if code == 0:
                    continue
                if code == 3:                                  # cleartext
                    self._need_password()
                    self._msg(b"p", p["password"].encode() + b"\0")
                elif code == 5:                                # md5
                    self._need_password()
                    inner = hashlib.md5((p["password"] + p["user"]).encode()).hexdigest()
                    self._msg(b"p", b"md5" + hashlib.md5(inner.encode() + data[4:8]).hexdigest().encode() + b"\0")
                elif code == 10:                               # SASL
                    mechs = [m for m in data[4:].split(b"\0") if m]
                    if b"SCRAM-SHA-256" not in mechs:
                        raise InterfaceError(f"server offers no supported SASL mechanism: {mechs}")
                    self._need_password()
                    scram = _Scram(p["password"])
                    first = scram.client_first()
                    self._msg(b"p", b"SCRAM-SHA-256\0" + struct.pack("!i", len(first)) + first)
                elif code == 11:
                    self._msg(b"p", scram.client_final(data[4:]))
                elif code == 12:
                    scram.verify(data[4:])
                else:
                    raise InterfaceError(f"unsupported authentication method {code}")
            elif t == b"S":
                k, v = data.rstrip(b"\0").split(b"\0", 1)
                self.server[k.decode()] = v.decode()
            elif t == b"K":
                self.backend_key = data
            elif t == b"E":
                raise self._error(data, InterfaceError)
            elif t == b"Z":
                return

    def _need_password(self):
        if self.params["password"] is None:
            raise InterfaceError("the database asks for a password and none is configured")

    # ---- wire
    def _send_raw(self, b):
        try:
            self.sock.sendall(b)
        except OSError as e:
            self._broken()
            raise InterfaceError(f"database connection lost: {e}")

    def _msg(self, t, body=b""):
        self._send_raw(t + struct.pack("!i", len(body) + 4) + body)

    def _recv(self, n):
        while len(self._buf) < n:
            try:
                chunk = self.sock.recv(max(65536, n - len(self._buf)))
            except OSError as e:
                self._broken()
                raise InterfaceError(f"database connection lost: {e}")
            if not chunk:
                self._broken()
                raise InterfaceError("the database closed the connection")
            self._buf += chunk
        out, self._buf = self._buf[:n], self._buf[n:]
        return out

    def _read(self):
        head = self._recv(5)
        t, n = head[:1], struct.unpack("!i", head[1:])[0]
        return t, self._recv(n - 4)

    def _broken(self):
        try:
            self.sock.close()
        except Exception:  # noqa: BLE001
            pass
        self.sock = None

    @staticmethod
    def _error(data, cls=Error):
        fields = {}
        for part in data.split(b"\0"):
            if part:
                fields[chr(part[0])] = part[1:].decode("utf-8", "replace")
        msg = fields.get("M", "database error")
        if fields.get("D"):
            msg += f" ({fields['D']})"
        return cls(msg, fields.get("C"), fields)

    # ---- queries
    def _collect(self):
        """Read until ReadyForQuery. Returns (rows, columns, command tag); raises the first error after syncing."""
        rows, cols, oids, tag, err = [], [], [], None, None
        while True:
            t, data = self._read()
            if t == b"T":
                n = struct.unpack("!h", data[:2])[0]
                pos, cols, oids = 2, [], []
                for _ in range(n):
                    end = data.index(b"\0", pos)
                    cols.append(data[pos:end].decode())
                    oid = struct.unpack("!i", data[end + 7:end + 11])[0]
                    oids.append(oid)
                    pos = end + 19
            elif t == b"D":
                n = struct.unpack("!h", data[:2])[0]
                pos, row = 2, []
                for i in range(n):
                    ln = struct.unpack("!i", data[pos:pos + 4])[0]
                    pos += 4
                    if ln == -1:
                        row.append(None)
                    else:
                        row.append(_decode(oids[i] if i < len(oids) else 25, data[pos:pos + ln]))
                        pos += ln
                rows.append(tuple(row))
            elif t == b"C":
                tag = data.rstrip(b"\0").decode()
            elif t == b"E":
                err = err or self._error(data)
            elif t == b"Z":
                self.in_tx = data[:1] in (b"T", b"E")
                if err:
                    raise err
                return rows, cols, tag
            # N (notice), S (parameter), 1 2 3 n s (parse/bind/close/no data/suspended), I (empty) are ignored

    def execute(self, sql, params=None):
        """Run one statement. With params: the extended protocol, $1..$n. Returns (rows, columns, tag)."""
        with self.lock:
            if self.sock is None:
                raise InterfaceError("not connected")
            if params is None:
                self._msg(b"Q", sql.encode("utf-8") + b"\0")
                return self._collect()
            vals = [_encode(v) for v in params]
            parse = b"\0" + sql.encode("utf-8") + b"\0" + struct.pack("!h", len(vals)) + b"".join(struct.pack("!i", o) for _, o in vals)
            bind = b"\0\0" + struct.pack("!hh", 0, len(vals))
            for raw, _ in vals:
                bind += struct.pack("!i", -1) if raw is None else struct.pack("!i", len(raw)) + raw
            bind += struct.pack("!h", 0)
            self._send_raw(b"P" + struct.pack("!i", len(parse) + 4) + parse
                           + b"B" + struct.pack("!i", len(bind) + 4) + bind
                           + b"D" + struct.pack("!i", 6) + b"P\0"
                           + b"E" + struct.pack("!i", 9) + b"\0" + struct.pack("!i", 0)
                           + b"S" + struct.pack("!i", 4))
            return self._collect()

    def query(self, sql, params=None):
        return self.execute(sql, params)[0]

    def one(self, sql, params=None):
        rows = self.query(sql, params)
        return rows[0] if rows else None

    def run(self, sql, params=None):
        """For statements without results; returns the affected row count when the tag carries one."""
        tag = self.execute(sql, params)[2] or ""
        try:
            return int(tag.split()[-1])
        except (ValueError, IndexError):
            return 0

    # ---- transactions
    def transaction(self):
        conn = self

        class _Tx:
            def __enter__(self_inner):
                conn.lock.acquire()
                try:
                    conn.execute("BEGIN")
                except BaseException:
                    conn.lock.release()               # __exit__ never runs when __enter__ fails
                    raise
                return conn

            def __exit__(self_inner, et, ev, tb):
                try:
                    conn.execute("ROLLBACK" if et else "COMMIT")
                except InterfaceError:
                    pass
                finally:
                    conn.lock.release()
                return False
        return _Tx()

    def alive(self):
        if self.sock is None:
            return False
        try:
            self.execute("select 1")
            return True
        except Error:
            return False

    def reconnect(self):
        with self.lock:
            self._broken()
            self._connect()

    def close(self):
        with self.lock:
            if self.sock is not None:
                try:
                    self._msg(b"X")
                except InterfaceError:
                    pass
                self._broken()


def connect(url, password=None, timeout=10.0, allow_remote=False, reason="database"):
    p = parse_url(url)
    return Connection(p["host"], p["port"], p["user"], password if password is not None else p["password"], p["database"],
                      p["sslmode"], timeout=timeout, allow_remote=allow_remote, reason=reason)
