#!/usr/bin/env python3
"""store: Jarvis's shared database layer (see deploy/DATABASE-DESIGN.md).

Exactly one Jarvis is ACTIVE: it holds the lease row in Postgres, keeps working on data/ and notes/ on its own disk as
always, and replicates every change to Postgres every few seconds. A copy that becomes active PULLS first (the database
is the truth), then starts. One that steps down FLUSHES, then releases. With no "database" block in config.json the
backend is "files" and everything here is a no-op: Jarvis runs from its folders exactly as before.

Public API (other modules use only this):
  init(cfg) -> "files" | "postgres"      enabled() -> bool          instance() -> str
  try_acquire() -> bool     is_active() -> bool     holder() -> dict | None     release()
  request_handoff(to_instance) -> bool  on_handoff(fn)   on_lost(fn)
  pull() -> dict     push(force=False) -> dict     flush() -> dict     start_sync()     stop()
  status() -> dict   meta_get(key) / meta_set(key, value)

Secret files (sign-in tokens, paired computers) are encrypted before they leave this machine with keys derived from
database.secret_key; without that key they are simply not uploaded (and status() says so).

OFFLINE (the database is down): a copy remembers on its own disk (data/.lease-local.json) that it was the last holder.
If the database can't be reached and this copy was the last holder, it keeps running ACTIVE from its own files
("offline-active") and keeps trying the database. When it comes back: if nobody took the lease meanwhile (same epoch),
the copy re-takes it and pushes what changed; if another copy took over, this copy saves everything it changed since
the last push into data/.sync-conflict/<time>/ (nothing is lost), records it for the active copy to announce, and steps
down. A copy that was NOT the last holder keeps waiting as a relay. The same rule protects a restart after a crash:
changes that were never pushed are pushed (nobody else held the lease since) or set aside (someone did), never
overwritten by the pull.
"""
import base64
import fnmatch
import hashlib
import hmac
import json
import os
import shutil
import socket
import threading
import time
import traceback

import hub_home
import pgwire

ROOT = os.path.dirname(os.path.abspath(__file__))
SCHEMA_VERSION = 1
LEASE = "active"
MAX_BYTES = 25 * 1024 * 1024
EXCLUDE = ["*.tmp", "*.lock", "*/__pycache__/*", "*/node_modules/*", "*/.git/*", "data/.sync-*", "data/missions/*/node_modules/*",
           "*.pyc", ".DS_Store", "*/.DS_Store", "data/.lease-local.json",
           "data/reflex.jsonl*"]               # the reflex's tuning log: local to the machine that wrote it
LEASE_FILE = ".lease-local.json"               # in data/: this copy's own memory of holding the lease (never synced)
MANIFEST_FILE = ".sync-manifest.json"          # in data/: what was last pushed/pulled, so a restart doesn't rehash or misjudge
CONFLICT_DIR = ".sync-conflict"                # in data/: changes set aside when another copy took over (never synced)
PROBE_TIMEOUT = 3.0                            # seconds per reconnect attempt while offline
OFFLINE_RETRY = 5.0
SECRET_NAMES = ["google-token.json", "mcp-tokens.json", "computers.json", "jarvis-pocket.json", "*token*", "*secret*", "*.key"]
ENC_MAGIC = b"JENC1"

S = {"backend": "files", "cfg": None, "instance": socket.gethostname().split(".")[0], "url": None, "active": False,
     "lease_s": 30, "sync_s": 5, "keys": None, "trees": {}, "local": {}, "remote": {}, "last_push": None, "last_pull": None,
     "last_error": None, "skipped_secrets": [], "pushed": 0, "pulled": 0, "lost": False, "stopping": False, "threads": [],
     "epoch": 0, "offline": False, "offline_since": None, "resume": None, "last_probe": 0.0, "manifest_saved": 0.0, "manifest_due": True, "manifest_epoch": None,
     "announced": set(), "prior_lease": {}}
LOCK = threading.RLock()
_TL = threading.local()
HANDOFF_FNS, LOST_FNS, NOTICE_FNS = [], [], []


class StoreError(Exception):
    pass


# ---------------------------------------------------------------- config + connection
def _dbcfg(cfg=None):
    return dict(((cfg or S["cfg"] or {}).get("database") or {}))


def _filled(v):
    return bool(v) and "PUT-" not in str(v)


def configured(cfg=None):
    d = _dbcfg(cfg)
    return _filled(d.get("url")) and _filled(d.get("password"))


def _new_conn(timeout=None):
    d = _dbcfg()
    return pgwire.connect(d["url"], password=d.get("password"), timeout=float(timeout or d.get("timeout", 10)),
                          allow_remote=bool(d.get("allow_remote")), reason="database: jarvis store")


# Connections: the sync thread (and the nightly backup) each keep their own; every other thread (web requests come
# on a fresh thread each time) shares ONE connection behind a lock, instead of opening a new Postgres connection,
# with a full SCRAM sign-in and a new server process, for every page refresh.
_SHARED = {"conn": None}
_SHARED_LOCK = threading.RLock()


def own_connection():
    """Call at the top of a long-lived thread that should keep its own connection (sync loop, backup)."""
    _TL.own = True


class _Slot:
    """Where this thread's connection lives: its own (thread-local) or the shared one."""
    def __init__(self):
        self.own = bool(getattr(_TL, "own", False))

    def get(self):
        return getattr(_TL, "conn", None) if self.own else _SHARED["conn"]

    def set(self, c):
        if self.own:
            _TL.conn = c
        else:
            _SHARED["conn"] = c


def _conn():
    slot = _Slot()
    c = slot.get()
    if c is not None and c.sock is not None:
        return c
    c = _new_conn()
    slot.set(c)
    return c


def _reset_conn():
    slot = _Slot()
    c = slot.get()
    slot.set(None)
    if c is not None:
        try:
            c.close()
        except Exception:  # noqa: BLE001
            pass


def _db(fn):
    """Run fn(conn); if a connection we had been reusing turns out dead, once more on a fresh one. (A failed fresh
    connect is not retried: that only doubles the wait when the database is down.)"""
    shared = not getattr(_TL, "own", False)
    if shared:
        _SHARED_LOCK.acquire()
    try:
        slot = _Slot()
        reused = slot.get() is not None and slot.get().sock is not None
        try:
            return fn(_conn())
        except pgwire.InterfaceError:
            _reset_conn()
            if not reused:
                raise
            return fn(_conn())
    finally:
        if shared:
            _SHARED_LOCK.release()


SCHEMA = [
    """create table if not exists files (path text primary key, data bytea, size bigint not null default 0,
         mtime double precision not null default 0, sha256 text not null default '', deleted boolean not null default false,
         encrypted boolean not null default false, updated_at timestamptz not null default now(), updated_by text)""",
    """create table if not exists lease (name text primary key, holder text, url text, since timestamptz,
         expires timestamptz, handoff_to text, epoch bigint not null default 0)""",
    "create table if not exists meta (key text primary key, value text, updated_at timestamptz not null default now())",
]


def ensure_schema():
    def go(c):
        for s in SCHEMA:
            c.run(s)
        c.run("insert into meta (key, value) values ('schema_version', $1) on conflict (key) do nothing", [str(SCHEMA_VERSION)])
    _db(go)


def meta_get(key, default=None):
    if not enabled():
        return default
    row = _db(lambda c: c.one("select value from meta where key = $1", [key]))
    return row[0] if row else default


def meta_set(key, value):
    if enabled():
        _db(lambda c: c.run("insert into meta (key, value, updated_at) values ($1, $2, now()) on conflict (key) "
                            "do update set value = excluded.value, updated_at = now()", [key, str(value)]))


# ---------------------------------------------------------------- encryption (stdlib: HMAC-SHA256 CTR + HMAC tag)
def _hkdf(key, info, n=32):
    prk = hmac.new(b"jarvis-store-v1", key, hashlib.sha256).digest()
    out, t, i = b"", b"", 1
    while len(out) < n:
        t = hmac.new(prk, t + info + bytes([i]), hashlib.sha256).digest()
        out += t
        i += 1
    return out[:n]


def derive_keys(secret_key):
    raw = base64.b64decode(secret_key) if isinstance(secret_key, str) else bytes(secret_key)
    if len(raw) < 16:
        raise StoreError("database.secret_key is too short (want 32 random bytes, base64)")
    return {"enc": _hkdf(raw, b"enc"), "mac": _hkdf(raw, b"mac"), "id": _hkdf(raw, b"fingerprint", 8).hex()}


def _keystream(key, nonce, n):
    out = bytearray()
    ctr = 0
    while len(out) < n:
        out += hmac.new(key, nonce + ctr.to_bytes(8, "big"), hashlib.sha256).digest()
        ctr += 1
    return bytes(out[:n])


def encrypt(keys, plain):
    nonce = os.urandom(16)
    ct = bytes(a ^ b for a, b in zip(plain, _keystream(keys["enc"], nonce, len(plain))))
    tag = hmac.new(keys["mac"], ENC_MAGIC + nonce + ct, hashlib.sha256).digest()
    return ENC_MAGIC + nonce + ct + tag


def decrypt(keys, blob):
    if not blob.startswith(ENC_MAGIC) or len(blob) < len(ENC_MAGIC) + 16 + 32:
        raise StoreError("encrypted file is malformed")
    nonce, ct, tag = blob[5:21], blob[21:-32], blob[-32:]
    if not hmac.compare_digest(tag, hmac.new(keys["mac"], ENC_MAGIC + nonce + ct, hashlib.sha256).digest()):
        raise StoreError("cannot decrypt a secret file: wrong database.secret_key, or the data was altered")
    return bytes(a ^ b for a, b in zip(ct, _keystream(keys["enc"], nonce, len(ct))))


def is_secret(path):
    base = os.path.basename(path).lower()
    return any(fnmatch.fnmatch(base, p) for p in SECRET_NAMES)


def _fingerprint(path, plain):
    """What goes in the sha256 column: a plain hash, or for secret files a keyed one (reveals nothing about the content)."""
    if is_secret(path) and S["keys"]:
        return "h:" + hmac.new(S["keys"]["mac"], plain, hashlib.sha256).hexdigest()
    return hashlib.sha256(plain).hexdigest()


# ---------------------------------------------------------------- the synced trees
def _trees(cfg):
    import tools
    nd = cfg.get("notes_dir", "notes")
    notes = os.path.normpath(nd if os.path.isabs(nd) else hub_home.kept(nd))
    return {"data": os.path.realpath(tools.DATA), "notes": os.path.realpath(notes)}


_EXCLUDE_RE = None


def _exclude_re():
    global _EXCLUDE_RE
    if _EXCLUDE_RE is None:                        # one compiled pattern instead of one fnmatch per rule per file
        import re
        _EXCLUDE_RE = re.compile("|".join(f"(?:{fnmatch.translate(p)})" for p in EXCLUDE),
                                 re.IGNORECASE if os.name == "nt" else 0)      # fnmatch ignored case on Windows too
    return _EXCLUDE_RE


def excluded(key, size=0):
    return size > MAX_BYTES or _exclude_re().match(key) is not None


def scan():
    """Local files -> {key: (abs path, size, mtime)} for every synced file (key = 'data/...' or 'notes/...').
    os.scandir reuses each directory entry's stat, so this is one stat per file (it runs every few seconds)."""
    out = {}
    skip_dirs = ("__pycache__", "node_modules", ".git")
    for prefix, root in S["trees"].items():
        if not os.path.isdir(root):
            continue
        stack = [(root, prefix + "/")]
        while stack:
            d, kp = stack.pop()
            try:
                it = os.scandir(d)
            except OSError:
                continue
            with it:
                for e in it:
                    try:
                        if e.is_dir(follow_symlinks=False):
                            if e.name not in skip_dirs:
                                stack.append((e.path, kp + e.name + "/"))
                            continue
                        if not e.is_file(follow_symlinks=False):
                            continue                      # symlinks and specials are never synced
                        st = e.stat(follow_symlinks=False)
                    except OSError:
                        continue
                    key = kp + e.name
                    if not excluded(key, st.st_size):
                        out[key] = (e.path, st.st_size, st.st_mtime)
    return out


def _abs(key):
    prefix, _, rel = key.partition("/")
    root = S["trees"].get(prefix)
    if not root or not rel:
        raise StoreError(f"not a synced path: {key}")
    p = os.path.realpath(os.path.join(root, rel))
    if not (p == root or p.startswith(root + os.sep)):
        raise StoreError(f"path escapes its folder: {key}")
    return p


# ---------------------------------------------------------------- offline: this copy's own memory
def is_unreachable(e):
    """True for 'the database is not there' (network, refused, shutting down), not for a bad query."""
    if isinstance(e, (OSError, pgwire.InterfaceError)):
        return True
    st = str(getattr(e, "sqlstate", "") or "")
    return st.startswith(("08", "57P"))           # connection exceptions; admin shutdown / cannot connect now


def _data_file(name):
    root = S["trees"].get("data")
    return os.path.join(root, name) if root else None


def _write_json_private(path, obj):
    if not path:
        return
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".w.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f)
    try:
        os.chmod(tmp, 0o600)
    except OSError:
        pass
    os.replace(tmp, path)


def _read_json(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError, TypeError):
        return None


def local_lease():
    d = _read_json(_data_file(LEASE_FILE)) or {}
    return d if isinstance(d, dict) else {}


def _remember_lease(**kw):
    d = local_lease()
    d.update(kw, instance=S["instance"], at=time.time())
    try:
        _write_json_private(_data_file(LEASE_FILE), d)
    except OSError as e:
        S["last_error"] = f"local lease file: {e}"


def was_last_holder():
    """This copy held the lease and never released it or lost it (a crash, a power cut or a database outage since)."""
    d = local_lease()
    return d.get("instance") == S["instance"] and not d.get("released") and int(d.get("epoch") or 0) > 0


def _save_manifest(force=False):
    """Persist what the database last got from/gave to this copy (throttled; always on force)."""
    now = time.time()
    if not force and (not S["manifest_due"] and S["manifest_epoch"] == S["epoch"] or now - S["manifest_saved"] < 2):
        return                                       # as it is on the disk already: with two thousand files it was half a megabyte every five seconds, day and night (2.6)
    try:
        _write_json_private(_data_file(MANIFEST_FILE), {"instance": S["instance"], "epoch": S["epoch"], "t": now,
                                                        "local": {k: list(v) for k, v in S["local"].items()},
                                                        "remote": S["remote"]})
        S.update(manifest_saved=now, manifest_due=False, manifest_epoch=S["epoch"])
    except OSError as e:
        S["last_error"] = f"manifest: {e}"


def _load_manifest():
    m = _read_json(_data_file(MANIFEST_FILE)) or {}
    if m.get("instance") != S["instance"]:
        return
    S["local"] = {k: tuple(v) for k, v in (m.get("local") or {}).items() if isinstance(v, list) and len(v) == 3}
    S["remote"] = {k: v for k, v in (m.get("remote") or {}).items()}


def changed_since_push():
    """Local files that differ from what the database last got: (changed or new keys, deleted keys).
    None when there is no manifest to compare with (then nothing can be judged)."""
    if not S["local"] and not S["remote"]:
        return None
    files = scan()
    changed = [k for k, (p, size, mtime) in files.items() if (S["local"].get(k) or (None, None))[:2] != (size, mtime)]
    deleted = [k for k, fp in S["remote"].items() if fp is not None and k not in files]
    return changed, deleted


def preserve_unpushed(reason):
    """Copy every local change the database never got into data/.sync-conflict/<time>/ (with a README.json listing
    changes and deletions). Returns the record (or None when there was nothing to keep)."""
    diff = changed_since_push()
    if not diff or not (diff[0] or diff[1]):
        return None
    changed, deleted = diff
    stamp = time.strftime("%Y%m%d-%H%M%S")
    folder = _data_file(os.path.join(CONFLICT_DIR, stamp))
    files = scan()
    kept = []
    for key in changed:
        src = files.get(key, (None,))[0]
        if not src:
            continue
        dst = os.path.join(folder, key)
        try:
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            shutil.copy2(src, dst)
            kept.append(key)
        except OSError:
            pass
    rec = {"instance": S["instance"], "reason": reason, "at": time.time(), "folder": folder, "changed": kept, "deleted": deleted}
    _write_json_private(os.path.join(folder, "README.json"), rec)
    try:
        if enabled() and not S["offline"]:
            meta_set(f"conflict:{S['instance']}:{stamp}", json.dumps({k: rec[k] for k in ("instance", "reason", "at", "folder")}
                                                                      | {"changed": len(kept), "deleted": len(deleted)}))
    except Exception:  # noqa: BLE001 - the files are safe on disk either way
        pass
    print(f"  database: kept {len(kept)} changed and {len(deleted)} deleted file(s) from this copy in {folder} ({reason})", flush=True)
    return rec


def local_conflicts():
    root = _data_file(CONFLICT_DIR)
    try:
        return sorted(os.listdir(root)) if root and os.path.isdir(root) else []
    except OSError:
        return []


def on_notice(fn):
    """fn(record) when this (active) copy sees a conflict record another copy left (to raise a card)."""
    NOTICE_FNS.append(fn)


def _announce_conflicts(c):
    rows = c.query("select key, value from meta where key like 'conflict:%'")
    for key, value in rows:
        if key in S["announced"]:
            continue
        try:
            rec = json.loads(value)
        except (TypeError, ValueError):
            rec = {}
        if rec.get("announced"):
            S["announced"].add(key)
            continue
        for fn in NOTICE_FNS:
            _safe(fn, rec)
        rec["announced"] = S["instance"]
        c.run("update meta set value = $2, updated_at = now() where key = $1", [key, json.dumps(rec)])
        S["announced"].add(key)


def _go_offline(e):
    if not S["offline"]:
        S["offline"], S["offline_since"] = True, time.time()
        print(f"  database: unreachable ({str(e)[:160]}); this copy keeps running from its own files and will catch up", flush=True)
    S["last_error"] = f"offline: {str(e)[:200]}"
    _TL.conn = None
    if _SHARED_LOCK.acquire(blocking=False):            # never wait here: the holder may be stuck on the dead link
        try:
            _SHARED["conn"] = None
        finally:
            _SHARED_LOCK.release()


# ---------------------------------------------------------------- init
def init(cfg):
    """Choose the backend. Returns "files" or "postgres". Never raises for a missing/unreachable database: the caller
    asks status() and decides (the server runs from files when the database is not configured)."""
    S["cfg"] = cfg
    S.update(local={}, remote={}, active=False, lost=False, last_error=None, keys=None, offline=False, offline_since=None,
             resume=None, epoch=0, last_probe=0.0, announced=set())
    _TL.conn = None
    with _SHARED_LOCK:
        _SHARED["conn"] = None
    d = _dbcfg(cfg)
    S["instance"] = str(d.get("instance") or S["instance"])[:60]
    S["url"] = d.get("public_url")
    S["lease_s"] = max(10, int(d.get("lease_seconds", 30)))
    S["sync_s"] = max(1, float(d.get("sync_seconds", 5)))
    S["trees"] = _trees(cfg)
    if not configured(cfg):
        S["backend"] = "files"
        return "files"
    S["backend"] = "postgres"
    S["keys"] = derive_keys(d["secret_key"]) if _filled(d.get("secret_key")) else None
    _load_manifest()
    try:
        ensure_schema()
        S["last_error"] = None
    except (pgwire.Error, OSError) as e:
        S["last_error"] = f"database: {e}"
    return "postgres"


def enabled():
    return S["backend"] == "postgres"


def instance():
    return S["instance"]


# ---------------------------------------------------------------- the lease
def try_acquire():
    """Take the active lease if it is free, expired, ours, or reserved for us by a handoff. True when we hold it.
    With the database unreachable: True only for the copy that was the last holder (it runs offline-active)."""
    if not enabled():
        S["active"] = True
        return True
    ttl = S["lease_s"]
    mine = local_lease()
    S["prior_lease"] = dict(mine)

    def go(c):
        return c.one(
            "insert into lease (name, holder, url, since, expires, handoff_to, epoch) "
            "values ($1, $2, $3, now(), now() + ($4 || ' seconds')::interval, null, 1) "
            "on conflict (name) do update set holder = excluded.holder, url = excluded.url, since = "
            "  case when lease.holder = excluded.holder then lease.since else now() end, "
            "  expires = excluded.expires, handoff_to = null, epoch = lease.epoch + 1 "
            "where lease.holder = excluded.holder "
            "   or (lease.expires < now() and (lease.handoff_to is null or lease.handoff_to = excluded.holder "
            "       or lease.expires < now() - ($4 || ' seconds')::interval)) "
            "returning holder, epoch", [LEASE, S["instance"], S["url"] or "", str(ttl)])
    try:
        row = _db(go)
    except Exception as e:  # noqa: BLE001
        if is_unreachable(e) and was_last_holder():
            _go_offline(e)
            S.update(active=True, lost=False, epoch=int(mine.get("epoch") or 0), resume=None)
            return True
        S["last_error"] = f"lease: {e}"
        return False
    got = bool(row and row[0] == S["instance"])
    if got:
        new_epoch = int(row[1])
        # resume: we were the last holder and nobody held it since (our own acquire is the only bump)
        S["resume"] = (mine.get("instance") == S["instance"] and not mine.get("released")
                       and int(mine.get("epoch") or -1) == new_epoch - 1)
        S.update(active=True, lost=False, epoch=new_epoch, offline=False, offline_since=None)
        _remember_lease(epoch=new_epoch, released=False)
    return got


def settle_unpushed():
    """Right after acquiring, before pull(): what happens to changes this copy never pushed.
    resume (nobody else held the lease since) -> push them now; otherwise -> set them aside in .sync-conflict."""
    if not enabled() or S["offline"]:
        return None
    diff = changed_since_push()
    if not diff or not (diff[0] or diff[1]):
        return None
    prior = S.get("prior_lease") or {}
    unclean = prior.get("instance") == S["instance"] and not prior.get("released")   # crash, power cut or outage
    if not unclean:
        return None                                   # a clean release flushed everything; nothing of ours is unpushed
    if S["resume"]:
        r = push()
        print(f"  database: pushed {r.get('pushed', 0)} change(s) this copy made before its restart", flush=True)
        return {"pushed": r}
    return {"kept": preserve_unpushed("another copy was active since this copy last synced")}


def reconnect():
    """While offline-active: is the database back? Same epoch -> re-take the lease and push what changed.
    Someone else took over -> keep this copy's changes in .sync-conflict and step down (on_lost)."""
    if not S["offline"]:
        return True
    now = time.time()
    if now - S["last_probe"] < OFFLINE_RETRY:
        return False
    S["last_probe"] = now
    try:
        _reset_conn()
        c = _new_conn(timeout=PROBE_TIMEOUT)
        _Slot().set(c)
        ensure_schema()
        row = c.one("select holder, epoch from lease where name = $1", [LEASE])
        if row is None or (row[0] == S["instance"] and int(row[1]) == S["epoch"]):
            if row is None:
                got = c.one("insert into lease (name, holder, url, since, expires, epoch) values ($1, $2, $3, now(), "
                            "now() + ($4 || ' seconds')::interval, $5) on conflict (name) do nothing returning epoch",
                            [LEASE, S["instance"], S["url"] or "", str(S["lease_s"]), S["epoch"] + 1])
            else:
                got = c.one("update lease set expires = now() + ($4 || ' seconds')::interval, epoch = epoch + 1, handoff_to = null, url = $3 "
                            "where name = $1 and holder = $2 and epoch = $5 returning epoch",
                            [LEASE, S["instance"], S["url"] or "", str(S["lease_s"]), S["epoch"]])
            if got:
                was = S["offline_since"]
                S.update(offline=False, offline_since=None, epoch=int(got[0]), last_error=None)
                _remember_lease(epoch=S["epoch"], released=False)
                _reset_conn()                          # the push gets a connection with the normal timeout
                r = push()
                print(f"  database: back after {int(now - (was or now))} s; this copy kept the lease and pushed "
                      f"{r.get('pushed', 0)} change(s), {r.get('deleted', 0)} deletion(s)", flush=True)
                return True
            row = c.one("select holder, epoch from lease where name = $1", [LEASE])
        # someone else took over while we were offline
        S["offline"] = False
        preserve_unpushed(f"{(row or ['another copy'])[0]} took over while this copy was offline")
        S.update(active=False, lost=True)
        _remember_lease(released=True)
        for fn in LOST_FNS:
            _safe(fn)
        return True
    except Exception as e:  # noqa: BLE001
        if is_unreachable(e):
            _reset_conn()
            S["last_error"] = f"offline: {str(e)[:200]}"
            return False
        S["last_error"] = f"reconnect: {str(e)[:200]}"
        return False


def is_active():
    if not enabled():
        return True                                   # files only: the one copy is always the active one
    return S["active"] and not S["lost"]


def holder():
    if not enabled() or (S["offline"] and S["active"]):
        return {"instance": S["instance"], "url": S["url"], "since": None, "expires": None, "handoff_to": None, "live": True,
                "offline": bool(S["offline"])}
    try:
        row = _db(lambda c: c.one("select holder, url, since::text, expires::text, handoff_to, expires > now() from lease where name = $1", [LEASE]))
    except (pgwire.Error, OSError) as e:
        S["last_error"] = f"lease: {e}"
        return None
    if not row:
        return None
    return {"instance": row[0], "url": row[1] or None, "since": row[2], "expires": row[3], "handoff_to": row[4], "live": bool(row[5])}


def request_handoff(to_instance):
    """Ask the active copy to step down in favour of to_instance (it flushes and releases within a heartbeat)."""
    if not enabled():
        return False
    n = _db(lambda c: c.run("update lease set handoff_to = $2 where name = $1 and expires > now()", [LEASE, str(to_instance)[:60]]))
    return n > 0


def on_handoff(fn):
    HANDOFF_FNS.append(fn)


def on_lost(fn):
    LOST_FNS.append(fn)


def _heartbeat():
    """Renew the lease; notice a handoff request; notice losing the lease (fenced: we stop being active at once).
    An outage sends this copy offline-active (it keeps working; reconnect() decides what happens when it is back)."""
    ttl = S["lease_s"]

    def go(c):
        row = c.one("update lease set expires = now() + ($3 || ' seconds')::interval where name = $1 and holder = $2 "
                    "and expires > now() returning coalesce(handoff_to, ''), epoch", [LEASE, S["instance"], str(ttl)])
        if row is not None:
            try:
                _announce_conflicts(c)
            except pgwire.Error:
                pass
        return row
    try:
        row = _db(go)
    except Exception as e:  # noqa: BLE001
        if is_unreachable(e):
            _go_offline(e)
            return
        raise
    if row is None:
        if S["active"]:
            preserve_unpushed("the lease was lost to another copy")
            S["active"], S["lost"] = False, True
            _remember_lease(released=True)
            for fn in LOST_FNS:
                _safe(fn)
        return
    S["epoch"] = int(row[1])
    if row[0] and row[0] != S["instance"]:
        for fn in list(HANDOFF_FNS):
            _safe(fn, row[0])


def release():
    """Flush, then give the lease up. A pending handoff keeps the lease reserved for its target for one lease period."""
    if not enabled():
        S["active"] = False
        return
    try:
        if S["active"] and not S["lost"]:
            flush()
    finally:
        try:
            _db(lambda c: c.run("update lease set expires = now() - interval '1 second' where name = $1 and holder = $2", [LEASE, S["instance"]]))
            _remember_lease(released=True)             # only a release the database accepted counts
        except (pgwire.Error, OSError) as e:
            S["last_error"] = f"release: {e}"
        S["active"] = False


# ---------------------------------------------------------------- replication
def _fence(c):
    row = c.one("select holder = $2 and expires > now() from lease where name = $1 for update", [LEASE, S["instance"]])
    if not row or not row[0]:
        raise StoreError("not the active copy: refusing to write to the database")


def push(force=False):
    """Local changes -> database (only while active). Changed = size or mtime differs from the last push, then the
    content hash is compared. Files deleted locally become tombstones. Returns counts."""
    if not enabled():
        return {"backend": "files"}
    with LOCK:
        if not is_active():
            raise StoreError("not the active copy")
        if S["offline"]:
            return {"pushed": 0, "deleted": 0, "offline": True}
        files = scan()
        up, gone, skipped = [], [], []
        for key, (p, size, mtime) in files.items():
            seen = S["local"].get(key)
            if not force and seen and seen[0] == size and seen[1] == mtime:
                continue
            try:
                with open(p, "rb") as f:
                    plain = f.read()
            except OSError:
                continue
            if is_secret(key) and not S["keys"]:
                skipped.append(key)
                continue
            fp = _fingerprint(key, plain)
            if not force and S["remote"].get(key) == fp:
                S["local"][key], S["manifest_due"] = (size, mtime, fp), True
                continue
            up.append((key, plain, size, mtime, fp))
        for key in list(S["remote"]):
            if key not in files and S["remote"][key] is not None:
                gone.append(key)
        S["skipped_secrets"] = skipped
        if not up and not gone:
            S["last_push"] = time.time()
            _save_manifest()
            return {"pushed": 0, "deleted": 0, "skipped_secrets": len(skipped)}

        def go(c):
            with c.transaction():
                _fence(c)
                for key, plain, size, mtime, fp in up:
                    enc = is_secret(key)
                    data = encrypt(S["keys"], plain) if enc else plain
                    c.run("insert into files (path, data, size, mtime, sha256, deleted, encrypted, updated_at, updated_by) "
                          "values ($1, $2, $3, $4, $5, false, $6, now(), $7) on conflict (path) do update set data = excluded.data, "
                          "size = excluded.size, mtime = excluded.mtime, sha256 = excluded.sha256, deleted = false, "
                          "encrypted = excluded.encrypted, updated_at = now(), updated_by = excluded.updated_by",
                          [key, data, size, mtime, fp, enc, S["instance"]])
                for key in gone:
                    c.run("update files set deleted = true, data = null, size = 0, sha256 = '', updated_at = now(), updated_by = $2 "
                          "where path = $1", [key, S["instance"]])
        _db(go)
        for key, plain, size, mtime, fp in up:
            S["local"][key] = (size, mtime, fp)
            S["remote"][key] = fp
        for key in gone:
            S["remote"][key] = None
            S["local"].pop(key, None)
        S["pushed"] += len(up) + len(gone)
        S["manifest_due"] = True
        S["last_push"] = time.time()
        _save_manifest()
        return {"pushed": len(up), "deleted": len(gone), "skipped_secrets": len(skipped)}


def pull():
    """Database -> disk: the database is the truth. Files that differ are rewritten (atomically), tombstoned files are
    removed, and local files the database has never seen are moved aside to .sync-trash/<time>/ (not deleted) so a
    fresh copy's sample notes can't creep into the shared brain. Returns counts."""
    if not enabled():
        return {"backend": "files"}
    with LOCK:
        rows = _db(lambda c: c.query("select path, sha256, deleted, encrypted from files"))
        if not rows:                                    # an empty database: nothing to pull (migrate_db.py fills it)
            S["remote"] = {}
            S["last_pull"] = time.time()
            return {"written": 0, "removed": 0, "moved_aside": 0, "empty": True}
        local = scan()
        written = removed = aside = 0
        trash = hub_home.kept(".sync-trash", time.strftime("%Y%m%d-%H%M%S"))
        remote = {}
        for path, fp, deleted, enc in rows:
            remote[path] = None if deleted else fp
            if deleted:
                if path in local:
                    try:
                        os.remove(local[path][0]); removed += 1
                    except OSError:
                        pass
                continue
            cur = local.get(path)
            seen = S["local"].get(path)
            if cur and seen and seen[0] == cur[1] and seen[1] == cur[2] and seen[2] == fp:
                continue                                # unchanged since we last synced it, and the database agrees
            if cur:
                try:
                    with open(cur[0], "rb") as f:
                        if _fingerprint(path, f.read()) == fp:
                            S["local"][path] = (cur[1], cur[2], fp)
                            continue
                except OSError:
                    pass
            row = _db(lambda c, p=path: c.one("select data, mtime from files where path = $1", [p]))
            if not row or row[0] is None:
                continue
            data = row[0]
            if enc:
                if not S["keys"]:
                    S["last_error"] = f"pull: {path} is encrypted and database.secret_key is missing"
                    continue
                data = decrypt(S["keys"], data)
            p = _abs(path)
            os.makedirs(os.path.dirname(p), exist_ok=True)
            tmp = p + ".sync.tmp"
            with open(tmp, "wb") as f:
                f.write(data)
            if is_secret(path):
                os.chmod(tmp, 0o600)
            os.replace(tmp, p)
            try:
                os.utime(p, (time.time(), float(row[1] or time.time())))
            except OSError:
                pass
            st = os.stat(p)
            S["local"][path] = (st.st_size, st.st_mtime, fp)
            written += 1
        for path, (p, size, mtime) in local.items():
            if path not in remote:
                dst = os.path.join(trash, path)
                os.makedirs(os.path.dirname(dst), exist_ok=True)
                shutil.move(p, dst)
                aside += 1
        S["remote"] = remote
        for path in [k for k in S["local"] if k not in remote or remote[k] is None]:
            S["local"].pop(path, None)
        S["pulled"] += written
        S["last_pull"] = time.time()
        _save_manifest(force=True)
        return {"written": written, "removed": removed, "moved_aside": aside, "trash": trash if aside else None}


def flush():
    """Push everything now (before stepping down). Errors are raised: a handoff must not proceed on a failed flush."""
    if not enabled() or not is_active():
        return {"backend": S["backend"], "active": is_active()}
    if S["offline"]:
        raise StoreError("the database is unreachable: nothing can be flushed (this copy's files stay as they are)")
    r = push()
    _save_manifest(force=True)
    return r


def _sync_loop():
    own_connection()
    beat = 0.0
    while not S["stopping"]:
        time.sleep(min(S["sync_s"], 1.0))
        try:
            now = time.time()
            if S["offline"]:
                if is_active():
                    reconnect()
                continue
            if is_active() and now - beat >= S["lease_s"] / 3:
                _heartbeat()
                beat = now
            if is_active() and (S["last_push"] is None or now - S["last_push"] >= S["sync_s"]):
                push()
            S["last_error"] = None if S["last_error"] and S["last_error"].startswith("sync:") else S["last_error"]
        except StoreError as e:
            S["last_error"] = f"sync: {e}"
        except Exception as e:  # noqa: BLE001 - the sync thread must survive a database outage and keep retrying
            if is_unreachable(e) and is_active():
                _go_offline(e)
            else:
                S["last_error"] = f"sync: {str(e)[:200]}"


def start_sync():
    if not enabled() or any(t.is_alive() for t in S["threads"]):
        return
    S["stopping"] = False
    t = threading.Thread(target=_sync_loop, daemon=True, name="store sync")
    t.start()
    S["threads"].append(t)


def stop():
    S["stopping"] = True


def _safe(fn, *a):
    try:
        fn(*a)
    except Exception:  # noqa: BLE001
        traceback.print_exc()


def local_pending():
    """How many local files differ from what the database last got (for the lag display)."""
    n = 0
    for key, (p, size, mtime) in scan().items():
        seen = S["local"].get(key)
        if not seen or seen[0] != size or seen[1] != mtime:
            n += 1
    return n


def status():
    out = {"backend": S["backend"], "instance": S["instance"], "active": is_active(), "configured": configured(),
           "encryption": bool(S["keys"]), "last_push": S["last_push"], "last_pull": S["last_pull"], "error": S["last_error"],
           "offline": bool(S["offline"]), "offline_since": S["offline_since"], "epoch": S["epoch"], "conflicts": local_conflicts()}
    if not enabled():
        return out
    if S["offline"]:                                     # don't wait on a database that isn't there
        out.update({"reachable": False, "holder": holder() if S["active"] else None,
                    "pending": local_pending() if S["active"] else None})
        return out
    try:
        h = holder()
        cnt = _db(lambda c: c.one("select count(*) filter (where not deleted), count(*) filter (where deleted), "
                                  "coalesce(sum(size), 0) from files"))
        out.update({"holder": h, "files": cnt[0], "tombstones": cnt[1], "bytes": int(cnt[2] or 0),
                    "migrated_at": meta_get("migrated_at"), "last_backup": meta_get("last_backup"),
                    "pending": local_pending() if is_active() else None, "skipped_secrets": len(S["skipped_secrets"]),
                    "lag_s": round(time.time() - S["last_push"], 1) if S["last_push"] else None, "reachable": True})
    except (pgwire.Error, StoreError, OSError) as e:
        out.update({"reachable": False, "error": str(e)[:200]})
    return out


def counts_local():
    files = scan()
    return {"data": sum(1 for k in files if k.startswith("data/")), "notes": sum(1 for k in files if k.startswith("notes/"))}


def counts_remote():
    rows = _db(lambda c: c.query("select split_part(path, '/', 1), count(*) from files where not deleted group by 1"))
    return {r[0]: r[1] for r in rows}


def manifest_remote():
    return {r[0]: r[1] for r in _db(lambda c: c.query("select path, sha256 from files where not deleted"))}
