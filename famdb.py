#!/usr/bin/env python3
"""famdb: the family database, on PostgreSQL (pgwire) or on SQLite files on this machine (1.23.0). Standard library only.

A "database" block in the family's config picks the backend by its URL:
    {"url": "postgresql://jarvis_family_rw@192.168.1.20:5432/jarvis_family", "password": "..."}   PostgreSQL
    {"url": "sqlite:///var/lib/hearth-family/shared/shared.db", "readonly": true}                       SQLite (no password)
    {"url": "sqlite:///var/lib/hearth-family/door/door.db", "attach": "/var/lib/hearth-family/shared/shared.db"}   the front door

Both give the same connection: run(sql, params), one(sql, params), query(sql, params), close(). The SQL the family code
writes is PostgreSQL's; for SQLite the few differences are translated here: $1 -> ?1, now(), extract(epoch from x),
left(s, n), "default now()". Timestamps are text in both ("2026-12-16 20:05:00.123456+00").

Who may do what on SQLite is the files' permissions (deploy/family_setup.py sets them, with ACLs):
  door.db     the front door only (accounts, sessions, phone codes, the brain shelf)
  shared.db   the front door and adults read and write; children read only (family notes, limits, address, ...)
With "attach", door.db's connection sees shared.db's tables by their plain names, so the front door's SQL is unchanged.
"""
import datetime
import os
import re
import sqlite3
import threading
import urllib.parse

# On SQLite these live in shared.db (everyone's Jarvis may open it); the rest only in the front door's door.db.
SHARED_TABLES = ("family_notes", "family_limits", "family_phone_public", "family_address", "family_pronoun", "family_assistant", "family_member_brains")
DOOR_TABLES = ("family_accounts", "family_sessions", "family_phone", "family_brains", "family_brain_access", "family_money")
_CREATE = re.compile(r"^\s*create\s+table\s+if\s+not\s+exists\s+(\w+)", re.I)


class Error(Exception):
    pass


def configured(db):
    db = db or {}
    url = str(db.get("url") or "")
    if is_sqlite(url):
        return True
    return bool(url and db.get("password"))


def is_sqlite(url):
    return str(url or "").startswith("sqlite:")


def sqlite_path(url):
    """sqlite:///var/lib/x.db -> /var/lib/x.db ("sqlite://" + an absolute path; extra slashes are fine)."""
    rest = str(url)[len("sqlite://"):] if str(url).startswith("sqlite://") else str(url)[len("sqlite:"):]
    return "/" + rest.lstrip("/") if rest.startswith("/") else rest


def create_target(sql):
    """The table a "create table if not exists NAME ..." makes, else ""."""
    m = _CREATE.match(sql or "")
    return m.group(1).lower() if m else ""


def _now():
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M:%S.%f") + "+00"


def _epoch(v):
    if v is None:
        return None
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v).strip().replace("T", " ")
    if s.endswith("+00"):
        s = s[:-3]
    for fmt in ("%Y-%m-%d %H:%M:%S.%f", "%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.datetime.strptime(s, fmt).replace(tzinfo=datetime.timezone.utc).timestamp()
        except ValueError:
            pass
    return None


_DEFAULT_NOW = re.compile(r"default\s+now\(\)", re.I)
_EPOCH = re.compile(r"extract\(\s*epoch\s+from\s+([A-Za-z_][\w.]*)\s*\)", re.I)
_PARAM = re.compile(r"\$(\d+)")


def translate(sql):
    """PostgreSQL as the family code writes it -> SQLite."""
    sql = _DEFAULT_NOW.sub("default (strftime('%Y-%m-%d %H:%M:%f', 'now') || '+00')", sql)
    sql = _EPOCH.sub(r"epoch(\1)", sql)
    sql = re.sub(r"\btimestamptz\b", "text", sql, flags=re.I)
    return _PARAM.sub(r"?\1", sql)


class SQLiteConnection:
    def __init__(self, path, readonly=False, attach=None, timeout=8.0):
        self.path, self.readonly = path, readonly
        if readonly:
            uri = "file:" + urllib.parse.quote(os.path.abspath(path)) + "?mode=ro"
            self.c = sqlite3.connect(uri, uri=True, timeout=timeout, check_same_thread=False, isolation_level=None)
        else:
            self.c = sqlite3.connect(path, timeout=timeout, check_same_thread=False, isolation_level=None)
        self.lock = threading.Lock()
        self.c.create_function("now", 0, _now)
        self.c.create_function("epoch", 1, _epoch, deterministic=True)
        self.c.create_function("left", 2, lambda s, n: None if s is None else str(s)[:int(n)], deterministic=True)
        self.c.execute("pragma busy_timeout = %d" % int(timeout * 1000))
        if not readonly:
            self.c.execute("pragma foreign_keys = on")
        self.attached = bool(attach)
        if attach:
            self.c.execute("attach database ? as shared", (attach,))

    def execute(self, sql, params=None):
        sql = translate(sql)
        m = _CREATE.match(sql)
        if m and self.attached and m.group(1).lower() in SHARED_TABLES:      # the front door: shared tables go to shared.db
            sql = sql[:m.start(1)] + "shared." + sql[m.start(1):]
        with self.lock:
            try:
                cur = self.c.execute(sql, list(params or []))
                rows = cur.fetchall()
                return rows, cur.rowcount
            except sqlite3.Error as e:
                raise Error(f"{e} (in: {sql[:80]})") from e

    def query(self, sql, params=None):
        return [tuple(r) for r in self.execute(sql, params)[0]]

    def one(self, sql, params=None):
        rows = self.query(sql, params)
        return rows[0] if rows else None

    def run(self, sql, params=None):
        return self.execute(sql, params)[1]

    def close(self):
        try:
            self.c.close()
        except sqlite3.Error:
            pass


def connect(db, timeout=8.0, reason="family database"):
    """db: the config's "database" block. Returns a connection with run / one / query / close."""
    url = str((db or {}).get("url") or "")
    if is_sqlite(url):
        attach = (db or {}).get("attach")
        return SQLiteConnection(sqlite_path(url), readonly=bool((db or {}).get("readonly")), attach=attach, timeout=timeout)
    import pgwire
    return pgwire.connect(url, password=(db or {}).get("password"), timeout=timeout, reason=reason)


def gone_errors():
    """Exceptions that mean "this connection is dead, open a new one"."""
    out = [OSError]
    try:
        import pgwire
        out.append(pgwire.InterfaceError)
    except ImportError:
        pass
    return tuple(out)
