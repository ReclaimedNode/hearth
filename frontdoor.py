#!/usr/bin/env python3
"""THE FAMILY FRONT DOOR: one address (jarvis.example.com), one sign-in, a private Jarvis for each person.

    NPMPlus -> this front door (port 4700, LAN only) -> the signed-in person's own Jarvis on 127.0.0.1:4701, 4702, ...

  * Sign-in: a name and a passphrase. Passphrases are kept only as salted scrypt hashes; a signed-in device holds a
    random token in an HttpOnly cookie and the front door keeps only that token's SHA-256. New people (and anyone an
    adult resets) get a one-time setup code from the installer and choose their own passphrase at first sign-in.
  * Each person's Jarvis listens on 127.0.0.1 only and answers only requests carrying its own secret (added here), so
    nobody can skip the sign-in by guessing a port, not even another person's Jarvis on the same VM.
  * Adults see /family: who is in the family, signed-in devices (sign any out), reset a passphrase, children's limits,
    and "Open <child>'s Jarvis" (parents can see everything in a child's Jarvis). An adult can't open another adult's.
  * One family phone number: Asterisk asks the caller for their personal code and asks here (/frontdoor/phone/route,
    this machine only, with the phone secret). Codes are kept only as scrypt hashes; a code works only from that
    person's own phones (adults may allow any phone), and 3 wrong tries block the calling number for 15 minutes.
    The call is then handed to that person's own Jarvis (its own ARI app), so nobody else's Jarvis ever hears it.
  * A phone signs in by scanning a QR code from the Settings page (1.27.0): one use, five minutes, your own phone or a
    child's. A new setup code comes with one too, and the app then asks them to choose their passphrase.
  * A Jarvis transferred to someone's computer keeps working through here: that person's Jarvis on the VM relays to it.
    The new computer's transfer calls carry a ticket "<member>-<hex>" and are routed by it without a session.
  * MASTERS (1.10.0; "masters" in the config, set only at the server: sudo ./deploy/setup.sh family --master NAME): a
    master may reset anyone's passphrase and phone code and sign out anyone's devices, the other grown-ups' too. With
    "page_changes" on, a master may also add, rename and remove people, change adult <-> child and switch the
    household's Home Assistant link on or off for a person (1.14.0) on the Settings page.
    The front door cannot do that itself (no root): it leaves a request file and root's helper (deploy/family_change.py)
    checks it again and carries it out. A master still can't open another grown-up's Jarvis. No page makes a master.

Config: /opt/jarvis-family/family.json (or $JARVIS_FAMILY), written by deploy/family_setup.py:
    {"family": "Smith", "public_name": "jarvis.example.com", "host": "0.0.0.0", "port": 4700,
     "trusted_proxies": ["192.168.1.20"],
     "cloudflare_access": {"team_domain": "yourteam.cloudflareaccess.com", "aud": "..."},   (optional, see access_link.py)
     "members": [{"id": "sam", "name": "Sam", "role": "adult", "port": 4701, "secret": "..."}, ...],
     "database": {"url": "postgresql://jarvis_family_rw@192.168.1.20:5432/jarvis_family", "password": "..."}}
Accounts and sessions live in the family database (tables family_accounts, family_sessions, family_limits); without a
database, in accounts.json next to the config (chmod 600). Standard library only.
"""
import base64
import gzip
import hashlib
import hmac
import html
import http.client
import ipaddress
import json
import os
import re
import secrets
import sys
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import brainstream  # noqa: E402
import languard  # noqa: E402
import money  # noqa: E402
import hub_names  # noqa: E402
import name_link  # noqa: E402
import famdb  # noqa: E402
import access_link  # noqa: E402
import brainshelf  # noqa: E402
import kid_limits  # noqa: E402
import demo_mode  # noqa: E402
import qrcode_svg  # noqa: E402
import webguard  # noqa: E402

CONFIG_PATH = os.environ.get("JARVIS_FAMILY") or hub_names.FAMILY_JSON
COOKIE = "jv_s"
SESSION_DAYS = 90
SCRYPT = (2 ** 14, 8, 1)                     # n, r, p: about 50 ms and 16 MB per check
MIN_PASS = 8
HOP = {"connection", "keep-alive", "proxy-authenticate", "proxy-authorization", "te", "trailers", "transfer-encoding",
       "upgrade", "content-length", "expect"}
TICKET_PATHS = ("/api/transfer/hello", "/api/transfer/reveal", "/api/transfer/check", "/jarvis/download")
FAIL = {}                                    # ip or member -> [times of failed sign-ins]
FAIL_LOCK = threading.Lock()
MEMBER_TRIES = 40                            # wrong tries for one person from everywhere together, in 15 minutes
CHECKS = threading.BoundedSemaphore(4)       # passphrases checked at the same time (each takes 16 MB and a processor)
MAX_BODY = 64 * 1024 * 1024                  # the biggest thing passed on for someone signed in (pictures for the Workshop)
SETUP_TICKETS = {}                           # one-time "choose your passphrase" tickets after a setup code: id -> (member, t)
PAIRS, PAIR_LOCK, PAIR_LIFE = {}, threading.Lock(), 300     # "sign in a phone" codes (1.27.0): SHA-256 of the code -> {...}
PHONE_FAILS, PHONE_LOG = {}, []              # calling number -> [times of wrong codes]; recent call-in attempts
PHONE_TRIES, PHONE_BLOCK = 3, 900            # 3 wrong codes -> that number is blocked for 15 minutes
CODE_LEN = 6
DEFAULT_CHILD_LIMITS = kid_limits.kept(kid_limits.START)
LIMIT_CHOICES = [(k, label, can_ask) for k, label, _, can_ask in kid_limits.FEATURES]
ASKS, ASK_LOCK = {}, threading.Lock()        # 2.5.0: what children asked the grown-ups for: id -> {"member", "feature", "what", "t"}
ANSWERED = {}                                # 2.5.1: the newest of them that have an answer: id -> {"by", "yes"}; whoever comes second hears who was first
ASK_LASTS, ASK_LATELY = 900, {}              # a question is forgotten after a quarter of an hour; member -> [times], at most 20 an hour


# ---------------------------------------------------------------------------------------------- config + storage
def load_cfg(path=None):
    with open(path or CONFIG_PATH, encoding="utf-8") as f:
        cfg = json.load(f)
    for m in cfg.get("members", []):
        m["id"] = str(m["id"]).lower()
        m["role"] = "child" if str(m.get("role")).lower() == "child" else "adult"
    return cfg


def member(cfg, mid):
    return next((m for m in cfg.get("members", []) if m["id"] == str(mid or "").lower()), None)


def valid_name(name):
    """A person's name as the Settings page may set it: letters, digits, spaces and ' - . (up to 24), starting with a
    letter, with at least one of a-z or 0-9 in it (their id is made from those). -> the tidied name, or None."""
    if not isinstance(name, str):
        return None
    n = " ".join(name.split())
    if not 1 <= len(n) <= 24 or not n[0].isalpha():
        return None
    if any(not (ch.isalnum() or ch in " '-.") for ch in n):
        return None
    return n if re.sub(r"[^a-z0-9]", "", n.lower()) else None


def name_id(name):
    return re.sub(r"[^a-z0-9]", "", str(name).lower())[:24]


APP_ID_RE = re.compile(r"^[a-z0-9_]{1,24}$")


def family_apps(cfg):
    """1.29.0: the household's app connections as root wrote them for the page: ids and names, nothing else."""
    out = []
    for a in cfg.get("apps") or []:
        if isinstance(a, dict) and isinstance(a.get("id"), str) and APP_ID_RE.match(a["id"]):
            out.append({"id": a["id"], "name": str(a.get("name") or a["id"])[:40]})
    return out[:20]


def is_master(cfg, m):
    return bool(m) and m["role"] == "adult" and m["id"] in {str(x).lower() for x in cfg.get("masters") or []}


def brain_keeper(cfg, m):
    """Who sets the family's brains (1.17.0): a master; in a family without masters, the first person."""
    if is_master(cfg, m):
        return True
    first = (cfg.get("members") or [None])[0]
    return bool(m and first) and not (cfg.get("masters") or []) and m["id"] == first["id"]


CHANGE_STATUS = os.environ.get("JARVIS_FAMILY_STATUS") or hub_names.FAMILY_STATE + "/status.json"
MAX_MEMBERS = 12


def change_paths(cfg, cfg_path=None):
    """Where a request to root is left (this folder is the front door's own) and where root says what happened."""
    here = os.path.dirname(os.path.abspath(cfg_path or CONFIG_PATH))
    return os.path.join(here, "change", "request.json"), str(cfg.get("change_status") or CHANGE_STATUS)


def change_state(cfg, cfg_path=None):
    """-> {"on", "pending", "last"}: may masters change the family from the page, is a request waiting, what the last
    one did (root's status.json: read, never written here)."""
    request, status = change_paths(cfg, cfg_path)
    last = None
    try:
        with open(status, encoding="utf-8") as f:
            last = json.load(f)
        last = {k: last.get(k) for k in ("id", "action", "member", "name", "role", "by", "result", "stage", "error", "at")} \
            if isinstance(last, dict) else None
    except (OSError, ValueError):
        last = None
    on = bool(cfg.get("page_changes")) and last is not None and os.path.isdir(os.path.dirname(request))
    working = bool(last and last.get("stage") and not last.get("result") and time.time() - float(last.get("at") or 0) < 1800)
    return {"on": on, "pending": os.path.lexists(request) or working, "last": last}


def member_by_name(cfg, name):
    n = " ".join(str(name or "").split()).lower()
    return next((m for m in cfg.get("members", []) if m["name"].lower() == n or m["id"] == n), None)


def relay_key(typed):
    """A push relay key as typed -> in its one form, or None (the same rule as pushrelay.tidy_key, which the front door doesn't load)."""
    t = re.sub(r"[\s-]", "", str(typed or "")[:80]).upper()
    return "HEARTH-" + "-".join(t[i:i + 5] for i in range(6, 26, 5)) if re.fullmatch(r"HEARTH[0-9A-Z]{20}", t) else None


ADDRESS_FORMS = ("sir", "maam", "name", "none")      # how Jarvis addresses a person (address_link.py)
PRONOUNS = ("he", "she", "name")                     # how he speaks about them (2.0.0); "name": only their name


def pronoun_for(form):
    return {"sir": "he", "maam": "she"}.get(form, "name")




class Store:
    """Accounts, sessions and children's limits. Postgres (the family database) or a 0600 JSON file."""
    SCHEMA = [
        "create table if not exists family_accounts (member text primary key, pw_hash text, setup_hash text, "
        "set_at timestamptz, updated_by text)",
        "create table if not exists family_sessions (token_hash text primary key, member text not null, view_as text, "
        "created timestamptz not null default now(), last_seen timestamptz not null default now(), ip text, agent text, "
        "revoked boolean not null default false)",
        "create table if not exists family_limits (member text primary key, limits text not null, updated_by text, "
        "updated_at timestamptz not null default now())",
        # the phone: code hashes and allowed phones (front door + adults only) ...
        "create table if not exists family_phone (member text primary key, code_hash text, phones text not null default '[]', "
        "any_phone boolean not null default false, must_change boolean not null default false, updated_by text, "
        "updated_at timestamptz not null default now())",
        # ... and the one thing each person's own Jarvis needs: which cell to ring when it calls them
        "create table if not exists family_phone_public (member text primary key, callback text)",
        # how Jarvis addresses each person: sir, maam, name, none (1.11.0). Read by everyone's own Jarvis.
        "create table if not exists family_address (member text primary key, form text not null, updated_by text, "
        "updated_at timestamptz not null default now())",
        # he, she, or only their name (2.0.0). One row for everyone, chosen or not, with their name, because each person's
        # Jarvis reads the whole table: Sam's has to know how to speak about Riley.
        "create table if not exists family_pronoun (member text primary key, name text not null, who text not null, "
        "chosen boolean not null default false, updated_by text, updated_at timestamptz not null default now())",
        # what the household calls its assistant (2.0.3): one row, read by everyone's own Jarvis
        "create table if not exists family_assistant (id int primary key, name text not null, updated_by text, "
        "updated_at timestamptz not null default now())",
        # the brain shelf (1.17.0, brainshelf.py): the master's shelf (sealed with the front door's key), who may use
        # which brain, and each person's own sealed copy (the only one their Jarvis can open)
        "create table if not exists family_brains (name text primary key, data text not null, position int not null default 0, "
        "updated_by text, updated_at timestamptz not null default now())",
        "create table if not exists family_brain_access (member text primary key, access text not null, updated_by text, "
        "updated_at timestamptz not null default now())",
        "create table if not exists family_member_brains (member text primary key, data text not null, "
        "updated_at timestamptz not null default now())",
        # what each person's Jarvis has spent on paid brains in a month (2.5.0, money.py)
        "create table if not exists family_money (member text not null, month text not null, dollars double precision not null default 0, "
        "updated_at timestamptz not null default now(), primary key (member, month))",
    ]

    def __init__(self, cfg, cfg_path=None):
        self.cfg = cfg
        db = cfg.get("database") or {}
        self.pg = famdb.configured(db)                 # "pg": a family database, PostgreSQL or SQLite (1.23.0)
        self._name = (0.0, None)                       # (read at, the name on the Settings page)
        self.lock, self.dblock, self.conn = threading.Lock(), threading.RLock(), None
        self.file = os.path.join(os.path.dirname(os.path.abspath(cfg_path or CONFIG_PATH)), "accounts.json")
        if self.pg:
            self._db(lambda c: [c.run(sql) for sql in self.SCHEMA])
            if famdb.is_sqlite(db.get("url")) and os.path.exists(self.file):
                self._move_file_into_db()

    def _move_file_into_db(self):
        """1.23.0: a family that ran without a database (accounts.json) and now has SQLite: carry everything over once,
        then keep the old file as accounts.json.moved (nobody signs in again, no setting is lost)."""
        d = self._load()
        def go(c):
            for mid, a in (d.get("accounts") or {}).items():
                c.run("insert into family_accounts (member, pw_hash, setup_hash, updated_by) values ($1, $2, $3, $4) "
                      "on conflict (member) do nothing", [mid, a.get("pw_hash"), a.get("setup_hash"), a.get("updated_by")])
            for th, x in (d.get("sessions") or {}).items():
                if not x.get("revoked"):
                    c.run("insert into family_sessions (token_hash, member, view_as, ip, agent) values ($1, $2, $3, $4, $5) "
                          "on conflict (token_hash) do nothing", [th, x.get("member"), x.get("view_as"), x.get("ip"), x.get("agent")])
            for mid, lim in (d.get("limits") or {}).items():
                c.run("insert into family_limits (member, limits) values ($1, $2) on conflict (member) do nothing",
                      [mid, json.dumps(lim)])
            for mid, form in (d.get("address") or {}).items():
                c.run("insert into family_address (member, form) values ($1, $2) on conflict (member) do nothing", [mid, form])
            if d.get("assistant"):
                c.run("insert into family_assistant (id, name) values (1, $1) on conflict (id) do nothing", [d["assistant"]])
            for mid, who in (d.get("pronoun") or {}).items():
                c.run("insert into family_pronoun (member, name, who, chosen) values ($1, $1, $2, true) on conflict (member) do nothing", [mid, who])
            for mid, ph in (d.get("phone") or {}).items():
                c.run("insert into family_phone (member, code_hash, phones, any_phone, must_change) values ($1, $2, $3, $4, $5) "
                      "on conflict (member) do nothing", [mid, ph.get("code_hash"), json.dumps(ph.get("phones") or []),
                                                         bool(ph.get("any_phone")), bool(ph.get("must_change"))])
            for mid, cb in (d.get("phone_public") or {}).items():
                c.run("insert into family_phone_public (member, callback) values ($1, $2) on conflict (member) do nothing", [mid, cb])
        self._db(go)
        os.replace(self.file, self.file + ".moved")

    # -- plumbing
    def _db(self, fn):
        """One shared connection behind a lock (every page request checks the session: a fresh Postgres sign-in each
        time was the slow part); a reused connection that turns out dead is replaced once."""
        import famdb
        with self.dblock:
            reused = getattr(self, "conn", None) is not None
            for attempt in (0, 1):
                if getattr(self, "conn", None) is None:
                    db = self.cfg["database"]
                    self.conn = famdb.connect(db, timeout=8, reason="family front door")
                try:
                    return fn(self.conn)
                except famdb.gone_errors():
                    try:
                        self.conn.close()
                    except Exception:  # noqa: BLE001
                        pass
                    self.conn = None
                    if attempt or not reused:
                        raise

    def _load(self):
        try:
            with open(self.file, encoding="utf-8") as f:
                return json.load(f)
        except (OSError, ValueError):
            return {"accounts": {}, "sessions": {}, "limits": {}}

    def _save(self, d):
        tmp = self.file + ".tmp"
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(d, f, indent=1)
        os.replace(tmp, self.file)

    # -- accounts
    def account(self, mid):
        if self.pg:
            r = self._db(lambda c: c.one("select pw_hash, setup_hash from family_accounts where member = $1", [mid]))
            return {"pw_hash": r[0], "setup_hash": r[1]} if r else {}
        return self._load()["accounts"].get(mid, {})

    def set_password(self, mid, pw_hash, by):
        if self.pg:
            self._db(lambda c: c.run("insert into family_accounts (member, pw_hash, setup_hash, set_at, updated_by) "
                                     "values ($1, $2, null, now(), $3) on conflict (member) do update set "
                                     "pw_hash = excluded.pw_hash, setup_hash = null, set_at = now(), updated_by = excluded.updated_by",
                                     [mid, pw_hash, by]))
            return
        with self.lock:
            d = self._load()
            d["accounts"][mid] = {"pw_hash": pw_hash, "setup_hash": None, "set_at": time.time(), "updated_by": by}
            self._save(d)

    def set_setup_code(self, mid, code_hash, by):
        """A reset: the old passphrase stops working, every device is signed out, a one-time code takes its place."""
        if self.pg:
            self._db(lambda c: (c.run("insert into family_accounts (member, pw_hash, setup_hash, updated_by) values ($1, null, $2, $3) "
                                      "on conflict (member) do update set pw_hash = null, setup_hash = excluded.setup_hash, "
                                      "updated_by = excluded.updated_by", [mid, code_hash, by]),
                                c.run("update family_sessions set revoked = true where member = $1", [mid])))
            return
        with self.lock:
            d = self._load()
            d["accounts"][mid] = {"pw_hash": None, "setup_hash": code_hash, "updated_by": by}
            for s in d["sessions"].values():
                if s["member"] == mid:
                    s["revoked"] = True
            self._save(d)

    # -- sessions
    def new_session(self, mid, ip, agent):
        token = secrets.token_urlsafe(32)
        th = hashlib.sha256(token.encode()).hexdigest()
        if self.pg:
            self._db(lambda c: c.run("insert into family_sessions (token_hash, member, ip, agent) values ($1, $2, $3, $4)",
                                     [th, mid, ip, agent[:160]]))
        else:
            with self.lock:
                d = self._load()
                d["sessions"][th] = {"member": mid, "view_as": None, "created": time.time(), "last_seen": time.time(),
                                     "ip": ip, "agent": agent[:160], "revoked": False}
                self._save(d)
        return token

    def session(self, token):
        if not token:
            return None
        th = hashlib.sha256(token.encode()).hexdigest()
        horizon = time.time() - SESSION_DAYS * 86400
        if self.pg:
            r = self._db(lambda c: c.one("select member, view_as, extract(epoch from last_seen), revoked from family_sessions "
                                         "where token_hash = $1", [th]))
            if not r or r[3] or float(r[2]) < horizon:
                return None
            if time.time() - float(r[2]) > 600:          # touch at most every 10 minutes
                self._db(lambda c: c.run("update family_sessions set last_seen = now() where token_hash = $1", [th]))
            return {"hash": th, "member": r[0], "view_as": r[1]}
        d = self._load()
        s = d["sessions"].get(th)
        if not s or s.get("revoked") or s["last_seen"] < horizon:
            return None
        if time.time() - s["last_seen"] > 600:
            with self.lock:
                d = self._load()
                if th in d["sessions"]:
                    d["sessions"][th]["last_seen"] = time.time()
                    self._save(d)
        return {"hash": th, "member": s["member"], "view_as": s.get("view_as")}

    def set_view(self, th, view_as):
        if self.pg:
            self._db(lambda c: c.run("update family_sessions set view_as = $2 where token_hash = $1", [th, view_as]))
            return
        with self.lock:
            d = self._load()
            if th in d["sessions"]:
                d["sessions"][th]["view_as"] = view_as
                self._save(d)

    def revoke(self, th=None, member_id=None):
        if self.pg:
            if th:
                self._db(lambda c: c.run("update family_sessions set revoked = true where token_hash = $1", [th]))
            if member_id:
                self._db(lambda c: c.run("update family_sessions set revoked = true where member = $1", [member_id]))
            return
        with self.lock:
            d = self._load()
            for k, s in d["sessions"].items():
                if k == th or (member_id and s["member"] == member_id):
                    s["revoked"] = True
            self._save(d)

    def devices(self, mid):
        if self.pg:
            rows = self._db(lambda c: c.query("select token_hash, extract(epoch from created), extract(epoch from last_seen), "
                                              "ip, agent from family_sessions where member = $1 and not revoked "
                                              "order by last_seen desc", [mid]))
            return [{"id": r[0][:16], "created": float(r[1]), "last_seen": float(r[2]), "ip": r[3], "agent": r[4]} for r in rows]
        return [{"id": k[:16], "created": s["created"], "last_seen": s["last_seen"], "ip": s.get("ip"), "agent": s.get("agent")}
                for k, s in sorted(self._load()["sessions"].items(), key=lambda kv: -kv[1]["last_seen"])
                if s["member"] == mid and not s.get("revoked")]

    def revoke_device(self, mid, short):
        if self.pg:
            self._db(lambda c: c.run("update family_sessions set revoked = true where member = $1 and left(token_hash, 16) = $2",
                                     [mid, short]))
            return
        with self.lock:
            d = self._load()
            for k, s in d["sessions"].items():
                if s["member"] == mid and k[:16] == short:
                    s["revoked"] = True
            self._save(d)

    def forget(self, mid):
        """Someone removed from the family: their account, sign-ins, limits and phone code are gone (the installer)."""
        if self.pg:
            self._db(lambda c: [c.run(f"delete from {t} where member = $1", [mid])
                                for t in ("family_accounts", "family_sessions", "family_limits", "family_phone", "family_phone_public",
                                          "family_address", "family_pronoun", "family_brain_access", "family_member_brains", "family_money")])
            return
        with self.lock:
            d = self._load()
            for k in ("accounts", "limits", "phone", "phone_public", "address", "pronoun"):
                (d.get(k) or {}).pop(mid, None)
            d["sessions"] = {k: v for k, v in (d.get("sessions") or {}).items() if v.get("member") != mid}
            self._save(d)

    # -- children's limits
    def limits(self, mid):
        if self.pg:
            r = self._db(lambda c: c.one("select limits from family_limits where member = $1", [mid]))
            return json.loads(r[0]) if r else None
        return self._load().get("limits", {}).get(mid)

    # -- how Jarvis addresses each person (1.11.0)
    def address(self, mid):
        """sir, maam, name or none; None when nobody has chosen (the first person is sir, everyone else their name)."""
        if self.pg:
            r = self._db(lambda c: c.one("select form from family_address where member = $1", [mid]))
            return r[0] if r and r[0] in ADDRESS_FORMS else None
        v = (self._load().get("address") or {}).get(mid)
        return v if v in ADDRESS_FORMS else None

    def set_address(self, mid, form, by):
        if form not in ADDRESS_FORMS:
            raise ValueError("no such form of address")
        if self.pg:
            self._db(lambda c: c.run("insert into family_address (member, form, updated_by) values ($1, $2, $3) "
                                     "on conflict (member) do update set form = excluded.form, updated_by = excluded.updated_by, "
                                     "updated_at = now()", [mid, form, by]))
            return
        with self.lock:
            d = self._load()
            d.setdefault("address", {})[mid] = form
            self._save(d)

    # -- he or she (2.0.0)
    def pronoun(self, mid):
        """he, she or name; None when nobody has chosen (it then goes by the title: sir is he, ma'am is she, else the name)."""
        if self.pg:
            r = self._db(lambda c: c.one("select who from family_pronoun where member = $1 and chosen", [mid]))
            v = r[0] if r else None
        else:
            v = (self._load().get("pronoun") or {}).get(mid)
        return v if v in PRONOUNS else None

    def set_pronoun(self, m, who, by):
        if who not in PRONOUNS:
            raise ValueError("he, she or name")
        if self.pg:
            self._db(lambda c: c.run("insert into family_pronoun (member, name, who, chosen, updated_by) values ($1, $2, $3, true, $4) "
                                     "on conflict (member) do update set name = excluded.name, who = excluded.who, chosen = true, "
                                     "updated_by = excluded.updated_by, updated_at = now()", [m["id"], m["name"], who, by]))
            return
        with self.lock:
            d = self._load()
            d.setdefault("pronoun", {})[m["id"]] = who
            self._save(d)

    def share_pronouns(self, members):
        """Everyone's name and pronoun where each person's Jarvis can read them (at the start, and after a change here)."""
        if not self.pg:
            return
        for i, m in enumerate(members):
            who = self.pronoun(m["id"]) or pronoun_for(self.address(m["id"]) or ("sir" if i == 0 else "name"))
            self._db(lambda c, m=m, who=who: c.run(
                "insert into family_pronoun (member, name, who) values ($1, $2, $3) on conflict (member) do update set name = excluded.name, who = excluded.who",
                [m["id"], m["name"], who]))

    # -- what the household calls its assistant (2.0.3)
    def assistant(self):
        """The name a master chose on this page, else the one in the hub's settings, else Jarvis."""
        now = time.time()
        if now - self._name[0] > 20:
            try:
                r = self._db(lambda c: c.one("select name from family_assistant where id = 1")) if self.pg else [self._load().get("assistant")]
                self._name = (now, name_link.clean(r[0]) if r else None)
            except Exception:  # noqa: BLE001 - the sign-in page must open even when the database is away
                self._name = (now, self._name[1])
        return self._name[1] or name_link.clean(self.cfg.get("assistant")) or name_link.DEFAULT

    def set_assistant(self, name, by):
        if self.pg:
            self._db(lambda c: c.run("insert into family_assistant (id, name, updated_by) values (1, $1, $2) on conflict (id) do update set "
                                     "name = excluded.name, updated_by = excluded.updated_by, updated_at = now()", [name, by]))
        else:
            with self.lock:
                d = self._load()
                d["assistant"] = name
                self._save(d)
        self._name = (time.time(), name)

    # -- the phone
    def phone(self, mid):
        if self.pg:
            r = self._db(lambda c: c.one("select code_hash, phones, any_phone, must_change from family_phone where member = $1", [mid]))
            return {"code_hash": r[0], "phones": json.loads(r[1] or "[]"), "any_phone": bool(r[2]), "must_change": bool(r[3])} if r else {}
        return dict(self._load().get("phone", {}).get(mid) or {})

    def set_phone(self, mid, by, **kw):
        """kw: code_hash, phones (list of +1 numbers), any_phone, must_change. Unset keys keep their value."""
        cur = {"code_hash": None, "phones": [], "any_phone": False, "must_change": False}
        cur.update(self.phone(mid))
        cur.update({k: v for k, v in kw.items() if k in cur})
        callback = (cur["phones"] or [None])[0]
        if self.pg:
            self._db(lambda c: (c.run("insert into family_phone (member, code_hash, phones, any_phone, must_change, updated_by) "
                                      "values ($1, $2, $3, $4, $5, $6) on conflict (member) do update set code_hash = excluded.code_hash, "
                                      "phones = excluded.phones, any_phone = excluded.any_phone, must_change = excluded.must_change, "
                                      "updated_by = excluded.updated_by, updated_at = now()",
                                      [mid, cur["code_hash"], json.dumps(cur["phones"]), cur["any_phone"], cur["must_change"], by]),
                                c.run("insert into family_phone_public (member, callback) values ($1, $2) on conflict (member) "
                                      "do update set callback = excluded.callback", [mid, callback])))
            return
        with self.lock:
            d = self._load()
            d.setdefault("phone", {})[mid] = cur
            d.setdefault("phone_public", {})[mid] = {"callback": callback}
            self._save(d)

    def set_limits(self, mid, lim, by):
        if self.pg:
            self._db(lambda c: c.run("insert into family_limits (member, limits, updated_by) values ($1, $2, $3) "
                                     "on conflict (member) do update set limits = excluded.limits, updated_by = excluded.updated_by, "
                                     "updated_at = now()", [mid, json.dumps(lim), by]))
            return
        with self.lock:
            d = self._load()
            d.setdefault("limits", {})[mid] = lim
            self._save(d)


    # -- the brain shelf (1.17.0). Needs the family database and family.json "brains_key"; without them the page says so.
    def brains_ready(self):
        return self.pg and len(str(self.cfg.get("brains_key") or "")) >= 16

    def shelf(self):
        """-> {name: brain} in the master's order, keys included (the front door's eyes only)."""
        if not self.brains_ready():
            return {}
        rows = self._db(lambda c: c.query("select name, data from family_brains order by position, name"))
        out = {}
        for name, data in rows:
            try:
                out[name] = brainshelf.unseal(self.cfg["brains_key"], data, "shelf")
            except brainshelf.ShelfError as e:
                print(f"[door] brain {name!r} does not open with this front door's key: {e}", flush=True)
        return out

    def set_brain(self, name, brain, by):
        n = self._db(lambda c: c.one("select coalesce(max(position), 0) + 1 from family_brains"))[0]
        self._db(lambda c: c.run("insert into family_brains (name, data, position, updated_by) values ($1, $2, $3, $4) "
                                 "on conflict (name) do update set data = excluded.data, updated_by = excluded.updated_by, "
                                 "updated_at = now()", [name, brainshelf.seal(self.cfg["brains_key"], brain, "shelf"), int(n), by]))

    def remove_brain(self, name):
        self._db(lambda c: c.run("delete from family_brains where name = $1", [name]))

    def brain_access(self, mid):
        r = self._db(lambda c: c.one("select access from family_brain_access where member = $1", [mid]))
        try:
            return json.loads(r[0]) if r else None
        except ValueError:
            return None

    def set_brain_access(self, mid, access, by):
        self._db(lambda c: c.run("insert into family_brain_access (member, access, updated_by) values ($1, $2, $3) "
                                 "on conflict (member) do update set access = excluded.access, updated_by = excluded.updated_by, "
                                 "updated_at = now()", [mid, json.dumps(access), by]))

    def set_job(self, job, name, by):
        """The household's brain for one job (brainshelf.JOB_NAMES). "" = the one each person is on."""
        fam = self.brain_access("*") or {}
        jobs = {j: n for j, n in (fam.get("jobs") or {}).items() if j != job}
        self.set_brain_access("*", {**fam, "jobs": {**jobs, job: name} if name else jobs}, by)

    def spent(self, month):
        """-> {member: dollars}"""
        return {m: float(x) for m, x in self._db(lambda c: c.query("select member, dollars from family_money where month = $1", [month]))} if self.brains_ready() else {}

    def set_spent(self, mid, month, dollars):
        """The whole of this month so far, as that person's own copy counts it. It never goes down."""
        self._db(lambda c: c.run("insert into family_money (member, month, dollars) values ($1, $2, cast($3 as double precision)) on conflict (member, month) do update set "
                                 "dollars = case when excluded.dollars > family_money.dollars then excluded.dollars else family_money.dollars end, updated_at = now()", [mid, month, f"{dollars:.6f}"]))

    def set_money(self, mid, limit, by):
        """The most that paid brains may cost in a month: for the household ("*") or for one person. None: no limit."""
        fam = self.brain_access("*") or {}
        kept = {k: v for k, v in (fam.get("money") or {}).items() if k != mid}
        if limit is not None:
            kept[mid] = limit
        self.set_brain_access("*", {**{k: v for k, v in fam.items() if k != "money"}, **({"money": kept} if kept else {})}, by)

    def publish_brains(self):
        """Each person's own sealed copy, made again from the shelf and who may use what. -> {member: default}."""
        if not self.brains_ready():
            return {}
        shelf = self.shelf()
        if not shelf:
            return {}
        fam = self.brain_access("*") or {}
        out = {}
        for m in self.cfg.get("members", []):
            secret = str(m.get("secret") or "")
            if len(secret) < 16:
                continue
            p = brainshelf.member_payload(shelf, self.brain_access(m["id"]), m["role"], fam.get("default"), fam.get("jobs"))
            if not p["brains"]:
                continue
            sealed = brainshelf.seal(secret, p, "member:" + m["id"])
            self._db(lambda c, mid=m["id"], s=sealed: c.run(
                "insert into family_member_brains (member, data) values ($1, $2) on conflict (member) do update set "
                "data = excluded.data, updated_at = now()", [mid, s]))
            out[m["id"]] = p["default"]
        return out

    def seed_brains(self, brains, default, by="installer"):
        """The first time: the shelf is the hub's brains, everyone keeps what they had. Never overwrites a shelf."""
        if not self.brains_ready() or self.shelf():
            return False
        for name, b in brains.items():
            try:
                self.set_brain(brainshelf.clean_name(name), brainshelf.clean_brain(b), by)
            except brainshelf.ShelfError as e:
                print(f"[door] brain {name!r} left off the shelf: {e}", flush=True)
        if default:
            self.set_brain_access("*", {"default": default}, by)
        return True


# ---------------------------------------------------------------------------------------------- passphrases
def hash_secret(pw):
    salt = secrets.token_bytes(16)
    n, r, p = SCRYPT
    h = hashlib.scrypt(pw.encode(), salt=salt, n=n, r=r, p=p, dklen=32, maxmem=64 * 1024 * 1024)
    return f"scrypt${n}${r}${p}${base64.b64encode(salt).decode()}${base64.b64encode(h).decode()}"


def check_secret(pw, stored):
    try:
        kind, n, r, p, salt, h = str(stored or "").split("$")
        if kind != "scrypt":
            raise ValueError("not a passphrase hash")
        with CHECKS:
            got = hashlib.scrypt(str(pw).encode(), salt=base64.b64decode(salt), n=int(n), r=int(r), p=int(p), dklen=32,
                                 maxmem=64 * 1024 * 1024)
        return hmac.compare_digest(got, base64.b64decode(h))
    except (ValueError, TypeError):
        with CHECKS:
            hashlib.scrypt(b"x", salt=b"0" * 16, n=SCRYPT[0], r=SCRYPT[1], p=SCRYPT[2], dklen=32)   # same time either way
        return False


def e164(num):
    """+1 numbers only (US/Canada), as the carrier sends caller ID: 2125552101, 12125552101, +12125552101."""
    d = re.sub(r"\D", "", str(num or ""))
    if len(d) == 10:
        d = "1" + d
    return "+" + d if len(d) == 11 and d.startswith("1") else ""


def phone_route(cfg, store, caller, code):
    """Asterisk asks: which Jarvis does this code open, from this phone? -> ("ok", app) | ("no", why) | ("locked", why)."""
    caller, code = e164(caller), re.sub(r"\D", "", str(code or ""))[:12]
    now = time.time()
    key = "phone:" + (caller or "unknown")
    with FAIL_LOCK:
        for k in list(PHONE_FAILS):                  # forget old wrong codes (no number's entry lives forever)
            PHONE_FAILS[k] = [x for x in PHONE_FAILS[k] if now - x < PHONE_BLOCK]
            if not PHONE_FAILS[k]:
                del PHONE_FAILS[k]
        spray = PHONE_FAILS.get("phone:*", [])
        locked = len(PHONE_FAILS.get(key, ())) >= PHONE_TRIES or len(spray) >= 20
    result, who = ("locked", "too many wrong codes from this number"), None
    if not locked:
        result = ("no", "wrong code")
        if len(code) >= 4:
            for m in cfg.get("members", []):
                ph = store.phone(m["id"])
                if not ph.get("code_hash") or not check_secret(code, ph["code_hash"]):
                    continue
                who = m
                if caller and caller in ph.get("phones", []) or (m["role"] == "adult" and ph.get("any_phone")):
                    result = ("ok", m.get("ari_app") or f"jarvis-{m['id']}")
                else:
                    result = ("no", f"{m['name']}'s code from a phone that isn't theirs")
                break
        if result[0] != "ok":
            with FAIL_LOCK:
                PHONE_FAILS.setdefault(key, []).append(now)
                PHONE_FAILS.setdefault("phone:*", []).append(now)
                if len(PHONE_FAILS[key]) >= PHONE_TRIES:
                    result = ("locked", result[1] + "; number blocked for 15 minutes")
        else:
            with FAIL_LOCK:
                PHONE_FAILS.pop(key, None)
    PHONE_LOG.append({"t": now, "from": caller or "unknown", "member": who["id"] if who else None,
                      "result": result[0], "why": "" if result[0] == "ok" else result[1]})
    del PHONE_LOG[:-30]
    return result


def phone_blocked():
    """The calling numbers that are blocked right now (3 wrong codes): [{"from", "until"}], soonest free first."""
    now, out = time.time(), []
    with FAIL_LOCK:
        for k, times in PHONE_FAILS.items():
            fresh = sorted(t for t in times if now - t < PHONE_BLOCK)
            if k.startswith("phone:") and k != "phone:*" and len(fresh) >= PHONE_TRIES:
                out.append({"from": k[6:], "until": fresh[-PHONE_TRIES] + PHONE_BLOCK})
    return sorted(out, key=lambda b: b["until"])


def phone_unblock(number, by):
    """A grown-up lets a blocked number try again now, without waiting out the 15 minutes (1.10.0). -> was it blocked?"""
    num = "unknown" if str(number).strip().lower() == "unknown" else e164(number)
    if not num:
        return False
    with FAIL_LOCK:
        times = PHONE_FAILS.pop("phone:" + num, None)
        if times and "phone:*" in PHONE_FAILS:           # its wrong codes no longer count toward the everyone-at-once limit
            left = list(PHONE_FAILS["phone:*"])
            for t in times:
                if t in left:
                    left.remove(t)
            PHONE_FAILS["phone:*"] = left
    if times:
        PHONE_LOG.append({"t": time.time(), "from": num, "member": None, "result": "unblocked", "why": "by " + str(by)})
        del PHONE_LOG[:-30]
    return bool(times)


def setup_code():
    """A one-time code someone types once: 4 groups of 4 letters/digits without look-alikes."""
    alphabet = "abcdefghjkmnpqrstuvwxyz23456789"
    return "-".join("".join(secrets.choice(alphabet) for _ in range(4)) for _ in range(4))


def new_pair(mid, by):
    """A one-time code that signs ONE phone in as `mid` (shown as a QR code on the Settings page). Good for five minutes,
    kept only as its SHA-256, in memory only. -> (its id for the page to ask about, the code)."""
    code, now = secrets.token_urlsafe(24), time.time()
    th = hashlib.sha256(code.encode()).hexdigest()
    with PAIR_LOCK:
        for k in [k for k, p in PAIRS.items() if now - p["t"] > 2 * PAIR_LIFE or (p["by"] == by and p["member"] == mid)]:
            del PAIRS[k]                              # old ones, and this grown-up's last one for the same person
        PAIRS[th] = {"member": mid, "by": by, "t": now, "state": "waiting", "device": None}
    return th[:16], code


def take_pair(code, device):
    """-> the member this code signs in, once; None for a wrong, used or expired one."""
    th = hashlib.sha256(str(code or "").encode()).hexdigest()
    with PAIR_LOCK:
        p = PAIRS.get(th)
        if not p or p["state"] != "waiting" or time.time() - p["t"] > PAIR_LIFE:
            return None
        p.update(state="used", device=device)
        return p["member"]


def pair_state(pid, by):
    with PAIR_LOCK:
        p = next((p for k, p in PAIRS.items() if k[:16] == str(pid or "") and p["by"] == by), None)
        if not p:
            return {"state": "expired"}
        if p["state"] == "waiting" and time.time() - p["t"] > PAIR_LIFE:
            return {"state": "expired"}
        return {"state": p["state"], "device": p["device"]}


def drop_pairs(mid):
    """A new password or setup code, or someone removed: a code already on a screen must not let anybody in, and neither
    must a "choose your passphrase" ticket somebody got with the code before it (2.0.3)."""
    for k in [k for k, v in list(SETUP_TICKETS.items()) if v[0] == mid]:
        SETUP_TICKETS.pop(k, None)
    with PAIR_LOCK:
        for k in [k for k, p in PAIRS.items() if p["member"] == mid]:
            del PAIRS[k]


def app_link(hub, **what):
    """What the QR code says. The Hearth app reads it with its own scanner; a phone's camera opens the app with it."""
    return "hearth://pair?" + urllib.parse.urlencode(dict(hub=hub, **what))


def app_device(app):
    return re.sub(r"[^\w .'()-]", "", str(app.get("device") or "phone")).strip()[:60] or "phone"


def qr_image(text):
    return "data:image/svg+xml;base64," + base64.b64encode(qrcode_svg.svg(text).encode()).decode()


def throttled(keys, limit=8, window=900):
    now = time.time()
    with FAIL_LOCK:
        for k in list(FAIL):                         # forget anything older than the window (no key lives forever)
            FAIL[k] = [t for t in FAIL[k] if now - t < window]
            if not FAIL[k]:
                del FAIL[k]
        return any(len(FAIL.get(k, ())) >= limit for k in keys)


def visitor(ip):
    """One home's IPv6 addresses count as one visitor; an IPv4 address written as IPv6 is that IPv4 address."""
    try:
        a = ipaddress.ip_address(ip)
        a = getattr(a, "ipv4_mapped", None) or a
        return str(ipaddress.ip_network((a, 64), strict=False)) if a.version == 6 else str(a)
    except ValueError:
        return str(ip)


def begin_try(ip, mid=None, known=False):
    """A sign-in is about to be checked: count it as a wrong one FIRST and take it back when it was right, so a hundred
    guesses sent at the same moment can't all be checked before the first is counted (2.0.3). -> None when there have been
    too many: 8 from one address, or MEMBER_TRIES for one person from everywhere. The second does not stop an address that
    person has signed in from before (known), or anyone could keep them out by guessing wrong on purpose."""
    keys = ["ip:" + visitor(ip)] + (["m:" + mid] if mid else [])
    if throttled(keys[:1]) or (mid and not known and throttled(keys[1:], limit=MEMBER_TRIES)):
        return None
    now = time.time() + secrets.randbelow(1000) / 1e6
    with FAIL_LOCK:
        if len(FAIL.get(keys[0], ())) >= 8:
            return None
        for k in keys:
            FAIL.setdefault(k, []).append(now)
    return keys, now


def was_right(attempt):
    keys, t = attempt
    with FAIL_LOCK:
        for k in keys:
            if t in FAIL.get(k, ()):
                FAIL[k].remove(t)


# ---------------------------------------------------------------------------------------------- pages
STYLE = """:root{--bg:#04050a;--ink:#e6edf7;--dim:#8a96ad;--edge:rgba(255,255,255,.12);--accent:#34d399}
*{box-sizing:border-box}body{margin:0;min-height:100vh;background:radial-gradient(ellipse at 60% 35%,#16204a55,transparent 60%),var(--bg);
color:var(--ink);font:15px -apple-system,system-ui,"Segoe UI",sans-serif;display:grid;grid-template-columns:minmax(0,1fr);place-items:center;padding:16px}
.card{width:min(420px,100%);background:rgba(13,17,30,.86);border:1px solid var(--edge);border-radius:18px;padding:26px;backdrop-filter:blur(10px)}
.wide{width:min(880px,100%)}h1{font:600 13px ui-monospace,Menlo,monospace;letter-spacing:.32em;color:#5fe1ff;margin:0 0 6px}
h2{margin:0 0 16px;font-size:20px}h3{margin:22px 0 8px;font-size:15px}p{color:var(--dim);margin:0 0 14px;line-height:1.45}
label{display:block;font-size:13px;color:var(--dim);margin:12px 0 5px}input{width:100%;padding:11px 12px;border-radius:10px;
border:1px solid var(--edge);background:rgba(255,255,255,.05);color:var(--ink);font:inherit;outline:0}input:focus{border-color:var(--accent)}
button{margin-top:16px;width:100%;padding:11px;border:0;border-radius:10px;font:inherit;font-weight:600;cursor:pointer;
background:linear-gradient(135deg,#6ee7b7,#34d399);color:#04130c}button.ghost{background:transparent;color:var(--ink);border:1px solid var(--edge)}
.row{display:flex;gap:10px;align-items:center;flex-wrap:wrap}.row button{width:auto;margin-top:0;padding:8px 12px;font-size:13px}
.err{color:#fca5a5;min-height:20px;margin-top:10px;font-size:14px}.ok{color:#6ee7b7}.pill{font-size:11px;padding:2px 8px;border-radius:99px;border:1px solid var(--edge);color:var(--dim)}
table{width:100%;border-collapse:collapse;font-size:13px}td{padding:7px 4px;border-bottom:1px solid var(--edge);vertical-align:top}
.code{font:600 18px ui-monospace,Menlo,monospace;letter-spacing:.08em;color:#fde68a}a{color:#5fe1ff}
.chk{display:flex;gap:8px;align-items:center;margin:6px 0;color:var(--ink)}.chk input{width:auto}.between{justify-content:space-between}
#tabs{display:flex;gap:4px;overflow-x:auto;scrollbar-width:none;position:sticky;top:0;z-index:2;margin:0 -26px;padding:8px 26px;background:rgba(13,17,30,.97);border-bottom:1px solid var(--edge)}
#tabs:empty{display:none}#tabs button{width:auto;margin:0;padding:9px 14px;white-space:nowrap;background:transparent;color:var(--dim);font-size:14px}
#tabs button[aria-selected=true]{background:rgba(255,255,255,.09);color:var(--ink)}#tabs button:focus-visible{outline:2px solid var(--accent)}
#tabs .dot{display:inline-block;width:8px;height:8px;border-radius:50%;background:#fca5a5;margin-left:7px}[data-off]{display:none!important}.row button.fold{background:transparent;color:var(--ink);font-size:16px;padding:4px 8px 4px 0}"""

# the tab's icon, for the pages one sees before signing in: the same as viewer/favicon.svg, which this service can't read
ICON = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64"><rect width="64" height="64" rx="13" fill="#17375e"/><g transform="rotate(-6 32 32)"><rect x="4" y="10" width="56" height="45" rx="6" fill="#e6e8ee" stroke="#2b3444" stroke-width="3"/><rect x="5.5" y="11.5" width="53" height="8" rx="3" fill="#2b3444"/><rect x="9" y="13.5" width="9" height="4" rx="1" fill="#5cc0f5"/><rect x="46" y="13.5" width="9" height="4" rx="1" fill="#f2b533"/><g fill="#fff" stroke="#1b2230" stroke-width="2"><ellipse cx="21" cy="32" rx="9" ry="10.5"/><ellipse cx="43" cy="32" rx="9" ry="10.5"/></g><g fill="#2b7fb0"><circle cx="23" cy="31" r="6"/><circle cx="45" cy="31" r="6"/></g><g fill="#0d121c"><circle cx="23.5" cy="31" r="3.6"/><circle cx="45.5" cy="31" r="3.6"/></g><g fill="#fff"><circle cx="25.5" cy="28.5" r="1.8"/><circle cx="47.5" cy="28.5" r="1.8"/></g><path d="M23 46q9 7 18 0" fill="none" stroke="#1b2230" stroke-width="3.5" stroke-linecap="round"/></g></svg>"""

LOGIN_HTML = """<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Jarvis · sign in</title><link rel="icon" type="image/svg+xml" href="/favicon.svg"><link rel="stylesheet" href="/frontdoor/style.css"></head><body>
<form class="card" id="f" autocomplete="on"><h1>J.A.R.V.I.S.</h1><h2>{family}</h2>
<p id="lead">Sign in to your own Jarvis.</p>
<label for="name">Your name</label><input id="name" name="username" autocomplete="username" required>
<div id="pwrow"><label for="pw">Passphrase</label><input id="pw" name="password" type="password" autocomplete="current-password"></div>
<div id="coderow" hidden><label for="code">Setup code (from the grown-up who set you up)</label><input id="code" autocomplete="one-time-code"></div>
<div id="newrow" hidden><label for="new1">Choose a passphrase (at least 8 characters)</label><input id="new1" type="password" autocomplete="new-password">
<label for="new2">Type it again</label><input id="new2" type="password" autocomplete="new-password"></div>
<button id="go" type="submit">Sign in</button><button id="first" class="ghost" type="button">First time? Use a setup code</button>
<div class="err" id="err"></div></form><script src="/frontdoor/login.js"></script></body></html>"""

DEMO_CHECKS = threading.BoundedSemaphore(3)
DEMO_HTML = """<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="robots" content="noindex">
<title>Hearth demo</title><link rel="icon" type="image/svg+xml" href="/favicon.svg"><link rel="stylesheet" href="/frontdoor/style.css"></head><body><div class="card"><h1>HEARTH</h1><h2>This is the demo for the app</h2>
<p>There is nothing to see here in a browser. Type this address into the Hearth app and sign in with the demo's name and passphrase.</p>
<p>Everybody who tries the demo shares one conversation. It is cleared every night.</p></div></body></html>"""

LOGIN_JS = r"""(function(){const $=id=>document.getElementById(id);let mode='pw',ticket='';
function show(m){mode=m;$('pwrow').hidden=m!=='pw';$('coderow').hidden=m!=='code';$('newrow').hidden=m!=='new';
 $('first').hidden=m!=='pw';$('go').textContent=m==='new'?'Save and sign in':m==='code'?'Continue':'Sign in';
 $('lead').textContent=m==='new'?'Now choose your own passphrase. Nobody else will see it.':m==='code'?'Type your name and the setup code you were given.':'Sign in to your own Jarvis.';}
$('first').onclick=()=>{show('code');$('code').focus();};
async function post(u,b){const r=await fetch(u,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(b),credentials:'same-origin'});
 let d={};try{d=await r.json();}catch(e){} if(!r.ok) throw new Error(d.error||('HTTP '+r.status)); return d;}
$('f').onsubmit=async e=>{e.preventDefault();$('err').textContent='';const name=$('name').value.trim();
 try{ if(mode==='pw'){await post('/frontdoor/api/login',{name,password:$('pw').value});go();}
  else if(mode==='code'){const d=await post('/frontdoor/api/login',{name,code:$('code').value.trim()});ticket=d.setup;show('new');$('new1').focus();}
  else { if($('new1').value!==$('new2').value) throw new Error("The two passphrases don't match.");
   await post('/frontdoor/api/setup',{setup:ticket,password:$('new1').value});go();}
 }catch(err){$('err').textContent=err.message;}};
function go(){const n=new URLSearchParams(location.search).get('next')||'/';location.replace(/^\/(?!\/)/.test(n)?n:'/');}
})();"""

ME_JS = r"""(function(){var me=__ME__;try{localStorage.setItem('kg.person',me.name);}catch(e){}
window.__JARVIS_FAMILY=me;
function bar(){if(document.getElementById('jvFamily')||!me.viewing&&/-open\.html$/.test(location.pathname))return;var b=document.createElement('div');b.id='jvFamily';
b.style.cssText='position:fixed;right:14px;bottom:10px;z-index:2147483000;font:12px -apple-system,system-ui,sans-serif;'+
'background:rgba(10,14,26,.88);border:1px solid '+(me.viewing?'#f59e0b':'rgba(255,255,255,.14)')+';color:#cbd5e1;border-radius:99px;padding:5px 12px;display:flex;gap:10px;align-items:center';
var t=document.createElement('span');t.textContent=me.viewing?('Viewing '+me.viewing+"'s Jarvis"):(me.name+(me.role==='child'?'':' · '+me.family));b.appendChild(t);
function link(txt,fn){var a=document.createElement('a');a.href='#';a.textContent=txt;a.style.cssText='color:#5fe1ff;text-decoration:none';a.onclick=function(e){e.preventDefault();fn();};b.appendChild(a);}
function post(u,body){return fetch(u,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body||{}),credentials:'same-origin'});}
if(me.viewing) link('Back to mine',function(){post('/frontdoor/api/view',{member:null}).then(function(){location.replace('/');});});
if(me.role==='adult'&&!me.viewing) link('Settings',function(){location.href='/settings';});
link('Sign out',function(){post('/frontdoor/api/logout').then(function(){location.replace('/login');});});
document.body.appendChild(b);var who=document.getElementById('whoChip');if(who)who.style.display='none';}
if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',bar);else bar();
new MutationObserver(function(){var w=document.getElementById('whoChip');if(w&&w.style.display!=='none')w.style.display='none';
 var d=document.getElementById('whoDialog');if(d)d.classList.remove('show');}).observe(document.documentElement,{childList:true,subtree:true});
})();"""

SETTINGS_HTML = """<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Jarvis · settings</title><link rel="icon" type="image/svg+xml" href="/favicon.svg"><link rel="stylesheet" href="/frontdoor/style.css"></head><body><div class="card wide">
<div class="row between"><div><h1>J.A.R.V.I.S.</h1><h2>Settings · {whose}</h2></div>
<div class="row"><button class="ghost" id="back" type="button">Back to my Jarvis</button></div></div>
<div id="lockbox"></div><nav id="tabs" role="tablist" aria-label="Settings"></nav><div id="list" data-tab="people"></div><div id="admin"></div><div class="err" id="err"></div></div><script src="/frontdoor/family.js"></script></body></html>"""

FAMILY_JS = r"""(function(){const $=id=>document.getElementById(id);
$('back').onclick=()=>location.href='/';
const CHOICES=__CHOICES__;
async function api(u,b){const r=await fetch(u,b===undefined?{credentials:'same-origin'}:{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(b),credentials:'same-origin'});
 let d={};try{d=await r.json();}catch(e){} if(!r.ok) throw Object.assign(new Error(d.error||('HTTP '+r.status)),{refused:!!d.refused}); return d;}
function h(tag,attrs,...kids){const e=document.createElement(tag);for(const [k,v] of Object.entries(attrs||{})){if(k==='text')e.textContent=v;else if(k==='style')e.style.cssText=v;else if(k.startsWith('on'))e[k]=v;else e.setAttribute(k,v);}
 for(const k of kids) if(k) e.appendChild(typeof k==='string'?document.createTextNode(k):k); return e;}
function when(t){return t?new Date(t*1000).toLocaleString():'';}
const sleep=ms=>new Promise(r=>setTimeout(r,ms));
function qr(src,alt){return h('img',{src,alt,width:'220',height:'220',style:'display:block;border-radius:10px;background:#fff'});}
// 1.27.0: a QR code that signs one phone in, with nothing to type. One use, five minutes.
async function pair(m,box){$('err').textContent='';let r;try{r=await api('/frontdoor/api/pair',{member:m.id});}catch(e){$('err').textContent=e.message;return;}
 const old=box.querySelector('[data-pair]');if(old)old.remove();
 const said=h('p',{text:'In the Hearth app on '+(m.me?'your':m.name+"'s")+' phone, tap "Scan a code". The phone must be on the home Wi-Fi. Whoever scans this is signed in as '+m.name+'.',style:'margin:0 0 8px'}),
  pic=qr(r.qr,'Sign in a phone as '+m.name),here=h('a',{href:r.link,text:'Reading this on that phone? Open the app here.',style:'display:inline-block;margin-top:8px'});
 const row=h('div',{'data-pair':'1',style:'margin-top:10px'},said,pic,here);box.appendChild(row);
 for(let i=0;i<110&&row.isConnected;i++){await sleep(3000);let s;try{s=await api('/frontdoor/api/pair?id='+encodeURIComponent(r.id));}catch(e){continue;}
  if(s.state==='waiting')continue;pic.remove();here.remove();
  if(s.state==='used'){said.className='ok';said.textContent='Signed in: '+(s.device||'a phone')+'. It is under Signed-in devices.';}
  else said.textContent='That code has expired. Press the button again for a new one.';return;}}
let busy=false,draft=null,tab='',alarm=false,shown=null;
// 2.1.1: one part at a time. Every box says which part it belongs to; a part without a box has no button.
const TABS=[['people','People'],['health','Health'],['assistant','Assistant'],['brains','Brains'],['connections','Connections']];
function tabs(want){const nav=$('tabs'),have=(SINGLE?[...TABS.slice(1),TABS[0]]:TABS).filter(([k])=>k==='people'?$('list').childNodes.length||document.querySelector('#admin [data-tab=people]'):document.querySelector('#admin [data-tab='+k+']'));
 if(want)tab=want;const asked=location.hash.slice(1);if(!tab&&have.some(([k])=>k===asked))tab=asked;
 const now=have.some(([k])=>k===tab)?tab:(have[0]||[''])[0];nav.textContent='';
 if(have.length>1)for(const [k,t] of have){const b=h('button',{type:'button',role:'tab',id:'tab-'+k,'aria-selected':String(k===now),text:t,onclick:()=>{$('err').textContent='';tabs(k);history.replaceState(null,'','#'+k);window.scrollTo(0,0);$('tab-'+k).focus();}});
  if(k==='health'&&alarm){const d=h('span',{class:'dot',title:'Something is not working'});b.appendChild(d);}
  b.tabIndex=k===now?0:-1;b.onkeydown=e=>{const i=have.findIndex(x=>x[0]===k),n=e.key==='ArrowRight'?i+1:e.key==='ArrowLeft'?i-1:-1;if(n>=0&&n<have.length){e.preventDefault();$('tab-'+have[n][0]).click();}};nav.appendChild(b);}
 for(const e of [$('list'),...document.querySelectorAll('#admin [data-tab]')])e.toggleAttribute('data-off',e.dataset.tab!==now);}
const LINE='border-top:1px solid rgba(255,255,255,.12);padding-top:12px;margin-top:12px';
// A master's change: the request is left for the server, which makes it (about a minute: the sign-in restarts on the way).
async function change(body,doing,at){at=at||'note';if(busy)return;$('err').textContent='';let r;
 try{r=await api('/frontdoor/api/change',body);}catch(e){$('err').textContent=e.message;return;}
 busy=true;const note=$(at);if(note){note.className='';note.textContent=doing+' This takes about a minute.';}
 let end=null;
 for(let i=0;i<150&&!end;i++){await sleep(2000);try{const c=await api('/frontdoor/api/change');if(c.last&&c.last.id===r.id&&c.last.result)end=c.last;}catch(e){}}
 busy=false;
 for(let i=0;i<20;i++){try{await load();break;}catch(e){await sleep(1500);}}
 const n2=$(at);
 if(!end){$('err').textContent='The server has not said it is finished. Look again in a few minutes.';}
 else if(end.result==='done'){draft=null;if(at!=='note')await connections().catch(()=>{});const n3=$(at);if(n3){n3.className='ok';n3.textContent='Done.';}}
 else{if(at!=='note'){const n3=$(at);if(n3){n3.className='';n3.style.color='#fca5a5';n3.textContent='Not saved: '+(end.error||'the server stopped with an error')+'.';return;}}$('err').textContent='That was not done: '+(end.error||'the server stopped with an error')+'.';}}
async function load(){$('err').textContent='';let d;try{d=await api('/frontdoor/api/family');}catch(e){$('err').textContent=e.message;throw e;}
 const list=$('list');list.textContent='';
 for(const a of d.asks||[]){const go=y=>async()=>{try{await api('/frontdoor/api/ask',{id:a.id,yes:y});}catch(e){$('err').textContent=e.message;}load();};
  list.appendChild(h('div',{class:'row',style:'padding:12px 0;border-bottom:1px solid rgba(255,255,255,.12)'},h('span',{text:a.child+' asks for this: '+a.label+(a.what?' (“'+a.what+'”)':'')+'.'}),
   h('button',{text:'Yes, for '+(a.minutes===60?'an hour':a.minutes+' minutes'),onclick:go(true)}),h('button',{class:'ghost',text:'Not now',onclick:go(false)})));}
 if(d.single) $('back').textContent='Back';
 if(!shown&&d.members.length)shown=new Set(d.members.filter(m=>m.me||d.members.length<2).map(m=>m.id));
 for(const m of d.members){const box=h('div',{id:'of-'+m.id}),whole=h('div',{style:'border-bottom:1px solid rgba(255,255,255,.12);padding:12px 0'}),
   fold=h('button',{type:'button',class:'fold','aria-controls':'of-'+m.id,onclick:()=>{shown.has(m.id)?shown.delete(m.id):shown.add(m.id);show();}}),
   show=()=>{const on=shown.has(m.id);box.toggleAttribute('data-off',!on);fold.setAttribute('aria-expanded',String(on));fold.textContent=(on?'▾ ':'▸ ')+m.name;};
  show();whole.appendChild(h('div',{class:'row'},fold,h('span',{class:'pill',text:m.role}),
   m.master?h('span',{class:'pill',text:'master'}):null,
   h('span',{class:'pill',text:m.passphrase?'password set':(m.setup_pending?'waiting for first sign-in':'no password yet')}),
   h('span',{class:'pill',text:m.up?'running':'not answering'})));
  const acts=h('div',{class:'row',style:'margin-top:8px'});
  if(m.can_view) acts.appendChild(h('button',{text:"Open "+m.name+"'s Jarvis",onclick:async()=>{await api('/frontdoor/api/view',{member:m.id});location.href='/';}}));
  if(m.can_reset) acts.appendChild(h('button',{class:'ghost',text:m.passphrase?'Reset password (setup code)':'New setup code',onclick:async()=>{
   if(!confirm('Give '+m.name+' a new one-time setup code? Their passphrase stops working and every device they use is signed out.'))return;
   const r=await api('/frontdoor/api/reset',{member:m.id});
   const shown=h('div',{style:'margin-top:8px'},h('p',{text:'Setup code for '+m.name+' (shown once — they type it with their name at the sign-in page):'}),h('div',{class:'code',text:r.code}));
   if(r.qr){shown.appendChild(h('p',{text:'Or in the Hearth app on their phone: "Scan a code", then choose a passphrase there.',style:'margin:10px 0 6px'}));shown.appendChild(qr(r.qr,'Setup code for '+m.name));}
   box.appendChild(shown);}}));
  if(m.can_pair) acts.appendChild(h('button',{class:'ghost',text:m.me?'Sign in my phone':"Sign in "+m.name+"'s phone",onclick:()=>pair(m,box)}));
  let pwRow=null;
  if(m.can_set){const row=h('div',{class:'row',style:'margin-top:8px;display:none'}),p1=h('input',{type:'password',autocomplete:'new-password',placeholder:'new password (8 or more)'}),
    p2=h('input',{type:'password',autocomplete:'new-password',placeholder:'again'}),done=h('span',{class:'ok'});
   row.appendChild(p1);row.appendChild(p2);row.appendChild(h('button',{text:'Save password',onclick:async()=>{done.textContent='';$('err').textContent='';
    if(p1.value!==p2.value){$('err').textContent="The two passwords don't match.";return;}
    if(!confirm('Set this password for '+m.name+'? Their old one stops working and every device they use is signed out.'))return;
    try{await api('/frontdoor/api/password',{member:m.id,password:p1.value});p1.value=p2.value='';done.textContent='Saved. Tell '+m.name+' the new password.';m.passphrase=true;}catch(e){$('err').textContent=e.message;}}}));
   row.appendChild(done);
   acts.appendChild(h('button',{class:'ghost',text:'Set a password',onclick:()=>{row.style.display=row.style.display==='none'?'flex':'none';if(row.style.display!=='none')p1.focus();}}));
   pwRow=row;}
  if(d.master&&d.changes&&d.changes.on){
   acts.appendChild(h('button',{class:'ghost',text:'Rename',onclick:()=>{const name=prompt('New name for '+m.name+' (what they sign in with and are called):',m.name);
    if(name&&name.trim()&&name.trim()!==m.name)change({action:'rename',member:m.id,name:name.trim()},'Renaming '+m.name+'.');}}));
   if(!m.first&&!m.master) acts.appendChild(h('button',{class:'ghost',text:m.role==='child'?'Make an adult':'Make a child',onclick:()=>{
    const to=m.role==='child'?'adult':'child';
    if(confirm(to==='adult'?('Make '+m.name+' an adult? The children\'s limits come off, they can change the family notes and open the children\'s Jarvis.')
      :('Make '+m.name+' a child? The children\'s limits apply and the grown-ups can open their Jarvis.')))change({action:'role',member:m.id,role:to},'Changing '+m.name+'.');}}));
   if(!m.first){const ha=(to)=>()=>{if(confirm(to==='on'?('Give '+m.name+'\'s Jarvis the house? It gets the family\'s Home Assistant link: lights, scenes, sensors, and locks and doors after a yes.')
      :('Take the house away from '+m.name+'\'s Jarvis? It can no longer see or control anything in Home Assistant.')))change({action:'house',member:m.id,house:to},(to==='on'?'Connecting ':'Disconnecting ')+m.name+'\'s Jarvis.');};
    if(m.house!==true) acts.appendChild(h('button',{class:'ghost',text:'Home Assistant: switch on',onclick:ha('on')}));
    if(m.house!==false) acts.appendChild(h('button',{class:'ghost',text:m.house===true?'Home Assistant: on (switch off)':'Home Assistant: switch off',onclick:ha('off')}));
    (m.apps||[]).forEach(ap=>{const to=ap.on?'off':'on';
     acts.appendChild(h('button',{class:'ghost',text:ap.name+(ap.on?': on (switch off)':': switch on'),onclick:()=>{
      if(confirm(to==='on'?('Give '+m.name+'\'s Jarvis '+ap.name+'? It can use that app connection, the same way yours does.')
        :('Take '+ap.name+' away from '+m.name+'\'s Jarvis?')))change({action:'app',member:m.id,app:ap.id,state:to},(to==='on'?'Connecting ':'Disconnecting ')+ap.name+' for '+m.name+'.');}}));});}
   if(!m.first&&!m.me) acts.appendChild(h('button',{class:'ghost',text:'Remove',onclick:()=>{
    const typed=prompt('Remove '+m.name+'? They are signed out and their Jarvis is switched off. Their notes and history are kept in an archive on the server, not deleted.\n\nType '+m.name+' to confirm:');
    if(typed!==null)change({action:'remove',member:m.id,confirm:typed},'Removing '+m.name+'.');}}));}
  box.appendChild(acts);if(pwRow)box.appendChild(pwRow);
  const pick=(label,was,options,save)=>{const said=h('span',{class:'ok'}),sel=h('select',{'aria-label':label,style:'width:auto;margin:0;padding:6px 8px;border-radius:8px;background:#0b1220;color:#e9fbff;border:1px solid rgba(255,255,255,.2)'});
   for(const [v,t] of options){const o=h('option',{value:v,text:t});if(v===was)o.selected=true;sel.appendChild(o);}
   sel.onchange=async()=>{said.textContent='';try{await save(sel.value);was=sel.value;said.textContent='Saved. Within a minute.';}catch(e){$('err').textContent=e.message;sel.value=was;}};
   box.appendChild(h('div',{class:'row',style:'margin-top:10px'},h('span',{text:label}),sel,said));};
  const firstName=m.name.split(' ')[0];
  if(m.address)pick('Jarvis calls '+(m.me?'me':m.name)+':',m.address,[['sir','sir'],['maam',"ma'am"],['name',firstName+' (their name)'],['none','no title']],v=>api('/frontdoor/api/address',{member:m.id,form:v}));
  if(m.pronoun)pick('When he talks about '+(m.me?'me':m.name)+', he says:',m.pronoun,[['he','he'],['she','she'],['name','just '+firstName]],v=>api('/frontdoor/api/pronoun',{member:m.id,who:v}));
  if(m.limits){const lim=h('div',{class:'levels',style:'margin-top:10px'},h('p',{text:'What '+m.name+"'s Jarvis may do. “Ask” sends you a Yes and No first, and a yes holds for a while.",style:'margin:0 0 4px'}));
   for(const [key,label,ask] of CHOICES){const said=h('span',{class:'ok'}),sel=h('select',{'aria-label':label,style:'width:134px;margin:0;padding:6px 8px;border-radius:8px;background:#0b1220;color:#e9fbff;border:1px solid rgba(255,255,255,.2)'});
    for(const [v,t] of [['allow','Allow'],['ask','Ask a grown-up'],['off','Off']]){if(v==='ask'&&!ask)continue;const o=h('option',{value:v,text:t});if(v===m.limits.levels[key])o.selected=true;sel.appendChild(o);}
    const until=m.limits.until[key];if(until)said.textContent='allowed until '+new Date(until*1000).toLocaleTimeString([],{hour:'numeric',minute:'2-digit'});
    sel.onchange=async()=>{said.textContent='';try{await api('/frontdoor/api/limits',{member:m.id,levels:{[key]:sel.value}});m.limits.levels[key]=sel.value;said.textContent='Saved. Within a minute.';}catch(e){$('err').textContent=e.message;sel.value=m.limits.levels[key];}};
    lim.appendChild(h('div',{class:'row',style:'margin-top:6px;align-items:center'},sel,h('span',{text:label}),said));}
   box.appendChild(lim);}
  if(m.phone){const p=m.phone,ph=h('div',{style:'margin-top:10px'});
   ph.appendChild(h('p',{text:'Calling Jarvis at '+d.phone_number+': '+(p.code?(p.must_change?'using the old 4-digit PIN for now. Pick a 6-digit code.':'code set.'):'no code yet.'),style:'margin:0 0 4px'+(p.must_change||!p.code?';color:#fde68a':'')}));
   const c1=h('input',{type:'password',inputmode:'numeric',autocomplete:'off',maxlength:'6',placeholder:'6 digits'}),c2=h('input',{type:'password',inputmode:'numeric',autocomplete:'off',maxlength:'6',placeholder:'again'});
   const msg=h('span',{class:'ok'});
   ph.appendChild(h('div',{class:'row'},c1,c2,h('button',{text:p.code?'Change code':'Set code',onclick:async()=>{msg.textContent='';
    if(c1.value!==c2.value){$('err').textContent="The two codes don't match.";return;}
    try{await api('/frontdoor/api/phone',{member:m.id,code:c1.value});c1.value=c2.value='';msg.textContent='Saved.';load();}catch(e){$('err').textContent=e.message;}}}),msg));
   const nums=h('input',{value:(p.phones||[]).join(', '),placeholder:'+14155551234 (the first one is the cell Jarvis rings)'});
   ph.appendChild(h('label',{text:m.name+"'s phones (the code works only from these):"}));
   ph.appendChild(h('div',{class:'row'},nums,h('button',{class:'ghost',text:'Save phones',onclick:async()=>{try{await api('/frontdoor/api/phone',{member:m.id,phones:nums.value});load();}catch(e){$('err').textContent=e.message;}}})));
   if(p.can_any){const cb=h('input',{type:'checkbox'});cb.checked=!!p.any_phone;cb.onchange=async()=>{try{await api('/frontdoor/api/phone',{member:m.id,any_phone:cb.checked});}catch(e){$('err').textContent=e.message;cb.checked=!cb.checked;}};
    ph.appendChild(h('label',{class:'chk'},cb,(m.me===false?m.name+"'s code":'My code')+' also works from other phones (a borrowed or work phone)'));}
   box.appendChild(ph);}
  if(m.devices){const t=h('table');for(const dv of m.devices){t.appendChild(h('tr',{},h('td',{text:(dv.agent||'a browser').slice(0,70)}),h('td',{text:dv.ip||''}),
     h('td',{text:'last used '+when(dv.last_seen)}),h('td',{},h('a',{href:'#',text:'sign out',onclick:async e=>{e.preventDefault();await api('/frontdoor/api/devices/revoke',{member:m.id,device:dv.id});load();}}))));}
   if(m.devices.length) box.appendChild(h('div',{},h('p',{text:'Signed-in devices',style:'margin:10px 0 4px'}),t,h('p',{style:'opacity:.7;margin:6px 0 0',text:'Lost or stolen phone? Sign it out here. If your phones use an away-from-home key, replace that too: sudo ./deploy/install.sh --outside-token'})));}
  whole.appendChild(box);list.appendChild(whole);}
 if(d.phone_log&&d.phone_log.length){const t=h('table');for(const e of d.phone_log){t.appendChild(h('tr',{},h('td',{text:when(e.t)}),h('td',{text:e.from}),
   h('td',{text:e.result==='ok'?'let in':(e.result==='locked'?'blocked':(e.result==='unblocked'?'unblocked':'refused'))}),h('td',{text:e.why||''})));}
  list.appendChild(h('div',{style:'border-top:1px solid rgba(255,255,255,.12);padding-top:12px;margin-top:12px'},h('h3',{text:'Recent calls to Jarvis',style:'margin:0 0 6px'}),t));}
 if(d.phone_blocked&&d.phone_blocked.length){const t=h('table');for(const b of d.phone_blocked){t.appendChild(h('tr',{},h('td',{text:b.from}),
   h('td',{text:'blocked until '+new Date(b.until*1000).toLocaleTimeString()+' (3 wrong codes)'}),
   h('td',{},h('a',{href:'#',text:'unblock now',onclick:async e=>{e.preventDefault();try{await api('/frontdoor/api/phone/unblock',{number:b.from});}catch(err){$('err').textContent=err.message;}load().catch(()=>{});}}))));}
  list.appendChild(h('div',{style:'border-top:1px solid rgba(255,255,255,.12);padding-top:12px;margin-top:12px'},h('h3',{text:'Blocked phones',style:'margin:0 0 6px'}),t));}
 const admin=$('admin');admin.textContent='';
 const open=!d.single||d.lock==='open';
 if(d.single)lock(d.lock);
 if(d.master&&open){const nm=h('input',{value:d.assistant||'',maxlength:'24',autocomplete:'off'});nm.setAttribute('aria-label','Name of the assistant');
  admin.appendChild(h('div',{'data-tab':'assistant',style:'padding-top:12px;margin-top:4px'},h('h3',{text:"Your assistant's name",style:'margin:0 0 6px'}),
   h('div',{class:'row'},nm,h('button',{text:'Save name',onclick:async()=>{$('err').textContent='';try{await api('/frontdoor/api/assistant',{name:nm.value});location.reload();}catch(e){$('err').textContent=e.message;}}})),
   h('p',{text:(d.single?'What it calls itself, and what you say to wake it. A page that is already open needs a reload.':'What everyone sees, what it calls itself, and what you say to wake it. Changes reach everyone within a minute; a page that is already open needs a reload.')+' A name of two or three syllables is heard best. Choose one you do not say for other things: with Friday, talking about Friday can wake it.',style:'margin:8px 0 0'})));}
 if(d.master&&!d.single){const box=h('div',{'data-tab':'people',style:'padding-top:12px;margin-top:4px'},h('h3',{text:'Add someone',style:'margin:0 0 6px'}));
  if(d.changes&&d.changes.on){const name=h('input',{placeholder:'Their name',maxlength:'24',autocomplete:'off'}),role=h('select',{},h('option',{value:'child',text:'Child'}),h('option',{value:'adult',text:'Adult'}));
   role.style.cssText='padding:10px;border-radius:10px;background:#111827;color:#e6edf7;border:1px solid rgba(255,255,255,.12);font:inherit';
   box.appendChild(h('div',{class:'row'},name,role,h('button',{text:'Add',onclick:()=>{if(name.value.trim())change({action:'add',name:name.value.trim(),role:role.value},'Setting up a Jarvis for '+name.value.trim()+'.');}})));
   box.appendChild(h('p',{text:'They get their own private Jarvis. When it is ready, press "New setup code" next to their name and give them the code.',style:'margin:8px 0 0'}));}
  else box.appendChild(h('p',{text:'You are a master: you can reset anyone\'s passphrase and phone code and sign out anyone\'s devices. Adding, renaming and removing people from this page is switched off; at the server: sudo ./deploy/setup.sh family --page-changes on',style:'margin:0'}));
  box.appendChild(h('p',{id:'note',text:(d.changes&&d.changes.pending)?'A change is being made. This takes about a minute.':'',style:'margin:8px 0 0'}));
  admin.appendChild(box);}
 if(d.master&&open){const box=h('div',{'data-tab':'assistant',style:'padding-top:12px;margin-top:4px'},h('h3',{text:'Notifications key',style:'margin:0 0 6px'}));
  if(d.single||d.changes&&d.changes.on){const said=h('p',{class:'ok',id:'keysaid',style:'margin:8px 0 0'}),key=h('input',{placeholder:'HEARTH-XXXXX-XXXXX-XXXXX-XXXXX',maxlength:'60',autocomplete:'off',spellcheck:'false'});key.setAttribute('aria-label','Notifications key');
   box.appendChild(h('div',{class:'row'},key,h('button',{text:'Use key',onclick:async e=>{if(!key.value.trim())return;
     if(!d.single)return change({action:'key',key:key.value},'Checking the key.','keysaid');
     $('err').textContent='';e.target.disabled=true;said.textContent='Checking the key.';
     try{const r=await api('/frontdoor/api/relay-key',{key:key.value});await load();$('keysaid').textContent='The key is good: '+r.say+'.';}catch(x){said.textContent='';e.target.disabled=false;$('err').textContent=x.message;}}})));box.appendChild(said);}
  box.appendChild(h('p',{text:(d.single?'A key turns on notifications on your phones through the Hearth relay. '+(d.relay&&d.relay.words?'Now '+d.relay.words+'.':d.relay&&d.relay.set?'A relay is set up.':'None is in use.'):d.changes&&d.changes.on?'A key turns on notifications through the Hearth relay for everyone in the house. Until when is under Hub health, Notifications.':
   'To use a key for notifications through the Hearth relay, at the server: sudo ./deploy/setup.sh app --relay-key YOUR-KEY'),style:'margin:8px 0 0'}));
  admin.appendChild(box);}
 if(d.single)admin.appendChild(h('div',{'data-tab':'people',style:'padding-top:12px;margin-top:4px'},h('h3',{text:'More than one person?',style:'margin:0 0 6px'}),
   h('p',{text:'Everyone can have a sign-in and a private Jarvis of their own, with limits for children. At the server: sudo ./deploy/install.sh --family "Sam:adult,Riley:adult,Casey:child". People, devices and limits are then on this page.',style:'margin:0'})));
 SINGLE=!!d.single;CAN=open&&(d.single||!!(d.changes&&d.changes.on));
 if(d.brain_keeper){health(false).catch(()=>{});await brains().catch(e=>{$('err').textContent=e.message;});}
 if(d.master&&open)await connections().catch(e=>{$('err').textContent=e.message;});
 tabs();}
let SINGLE=false,CAN=false;
// 2.1.0, a hub without a family: a passcode before anything can be changed (everybody at home can open this page)
function lock(s){const box=h('div',{id:'lock',style:LINE+';margin-bottom:12px'},h('h3',{text:s==='open'?'Unlocked':'Change settings',style:'margin:0 0 6px'}));$('lockbox').textContent='';$('lockbox').appendChild(box);
 if(s==='open'){box.appendChild(h('div',{class:'row'},h('span',{text:'Changes are allowed in this browser for half an hour after the last one.'}),h('button',{class:'ghost',text:'Lock',onclick:async()=>{await api('/frontdoor/api/lock',{});load();}})));return;}
 if(s==='none'){box.appendChild(h('p',{text:'Changing anything needs a passcode. To choose one, at the server: sudo ./deploy/setup.sh passcode. It prints a one-time code to type here.',style:'margin:0'}));
  box.appendChild(h('div',{class:'row',style:'margin-top:8px'},h('button',{class:'ghost',text:'I have a code',onclick:()=>{box.remove();lock('code');}})));return;}
 const code=h('input',{placeholder:'the code from the installer',autocomplete:'off',spellcheck:'false',maxlength:'40'}),pc=h('input',{type:'password',placeholder:s==='code'?'your new passcode (6 or more)':'passcode',autocomplete:s==='code'?'new-password':'current-password',maxlength:'200'});
 code.setAttribute('aria-label','One-time code');pc.setAttribute('aria-label','Passcode');
 const go=async()=>{$('err').textContent='';try{await api('/frontdoor/api/unlock',s==='code'?{code:code.value,passcode:pc.value}:{passcode:pc.value});await load();}catch(e){$('err').textContent=e.message;}};
 pc.onkeydown=e=>{if(e.key==='Enter')go();};
 box.appendChild(h('p',{text:s==='code'?'Everyone at home can look at this page. To change something, choose a passcode first: type the one-time code the installer showed, and the passcode you want.':'Everyone at home can look at this page. Type the passcode to change something.',style:'margin:0 0 8px'}));
 box.appendChild(h('div',{class:'row'},s==='code'?code:null,pc,h('button',{text:s==='code'?'Set passcode':'Unlock',onclick:go})));
 if(s==='passcode')box.appendChild(h('p',{style:'margin:8px 0 0;font-size:13px;opacity:.8'},h('a',{href:'#',text:'Forgotten it?',onclick:e=>{e.preventDefault();box.remove();lock('none');}})));}
// 2.1.0: the hub starts again after a change; wait until it is back
async function back(say,at){const n=$(at);if(n){n.className='';n.style.color='';n.textContent=say+' Starting again, a few seconds...';}
 await sleep(3000);for(let i=0;i<60;i++){try{await load();break;}catch(e){await sleep(1500);}}
 const m=$(at);if(m){m.className='ok';m.textContent=say;}}
async function put(u,b,at,doing){if(busy)return false;busy=true;$('err').textContent='';const n=$(at);n.className='';n.style.color='';n.textContent=doing;
 try{const r=await api(u,b);draft=null;busy=false;if(r.restarts)await back(r.say,at);else{await load();const m=$(at);if(m){m.className='ok';m.textContent=r.say+(r.restarts===false?' It counts from the next start.':'');}}return true;}
 catch(e){busy=false;const m=$(at);if(m){m.style.color='#fca5a5';m.textContent='Not saved: '+e.message;}else $('err').textContent=e.message;return false;}}
// 2.1.0: what the hub is connected to. What was typed is tried before it is saved; a key never comes back out.
async function connections(){const d=await api('/frontdoor/api/setup'),box=h('div',{id:'conn','data-tab':'connections',style:'padding-top:12px;margin-top:4px'},h('h3',{text:'Connections',style:'margin:0 0 6px'}));
 const old=$('conn');if(old)old.replaceWith(box);else $('admin').appendChild(box);
 box.appendChild(h('p',{text:CAN?'What is typed here is tried before it is saved. Keys stay on the server and are never shown again.':'To change these here, switch it on at the server: sudo ./deploy/setup.sh family --page-changes on',style:'margin:0 0 4px'}));
 let g='';for(const it of d.items){if(it.group!==g){g=it.group;box.appendChild(h('p',{text:g,style:'margin:14px 0 2px;color:#8a96ad;font-size:13px'}));}
  const place=h('div'),show=()=>{const was=place.firstChild;box.querySelectorAll('[data-form]').forEach(x=>x.remove());if(!was)place.appendChild(form(it,null));};
  box.appendChild(h('div',{class:'row between',style:'padding:7px 0;border-bottom:1px solid rgba(255,255,255,.07);gap:10px'},h('div',{style:'flex:1;min-width:0'},h('span',{text:it.label,style:'color:#e6edf7'}),h('span',{text:' · '+it.does,style:'color:#8a96ad;font-size:13px'})),
   h('span',{text:it.on?'Set up':'Not set up',style:'white-space:nowrap;font-size:13px;color:'+(it.on?'#6ee7b7':'#8a96ad')}),CAN?h('button',{class:'ghost',text:it.on?'Change':'Set up','aria-label':(it.on?'Change ':'Set up ')+it.label,onclick:show}):null));
  box.appendChild(place);if(draft&&draft.item===it.id)place.appendChild(form(it,draft));}
 box.appendChild(h('p',{id:'cnote',role:'status',style:'margin:8px 0 0'}));safety(d.backup.nightly);tabs();}
function safety(on){const box=h('div',{id:'safety','data-tab':'health',style:LINE},h('h3',{text:'Nightly backup',style:'margin:0 0 6px'}),
  h('div',{class:'row between',style:'gap:10px'},h('div',{style:'flex:1;min-width:0;color:#8a96ad'},'The whole hub, at 3:20 every night. The last 14 are kept on this machine.'),
  h('span',{text:on?'On':'Off',style:'font-size:13px;color:'+(on?'#6ee7b7':'#8a96ad')}),CAN?h('button',{class:'ghost',text:on?'Switch off':'Switch on','aria-label':(on?'Switch off':'Switch on')+' the nightly backup',onclick:()=>backup(on?'off':'on')}):null),
  h('p',{id:'snote',role:'status',style:'margin:8px 0 0'})),old=$('safety');if(old)old.replaceWith(box);else $('health')?$('health').after(box):$('admin').appendChild(box);}
async function backup(state){const doing='Switching the nightly backup '+state+'.';if(!SINGLE)return change({action:'backup',state},doing,'snote');
 if(busy)return;const n=$('snote');n.style.color='';n.className='';n.textContent=doing;let r;
 try{r=await api('/frontdoor/api/backup',{state});}catch(e){n.style.color='#fca5a5';n.textContent=e.message;return;}
 let end=null;for(let i=0;i<60&&!end;i++){await sleep(1000);try{const c=await api('/frontdoor/api/change');if(c.last&&c.last.id===r.id&&c.last.result)end=c.last;}catch(e){}}
 await connections();const m=$('snote');if(end&&end.result==='done'){m.className='ok';m.textContent='Done.';}else{m.style.color='#fca5a5';m.textContent=end?'That was not done: '+(end.error||'the server stopped with an error')+'.':'The server has not said it is finished. Look again in a minute.';}}
function form(it,was){const f=h('div',{'data-form':it.id,style:'padding:10px 0 14px'}),ins={};f.appendChild(h('p',{text:it.how,style:'margin:0 0 6px;font-size:13px'}));
 if(it.steps&&it.steps.length)f.appendChild(h('ol',{style:'margin:0 0 8px;padding-left:20px;font-size:13px;line-height:1.5'},...it.steps.map(s=>h('li',{text:s}))));
 if(it.link)f.appendChild(h('p',{style:'margin:0 0 8px;font-size:13px'},h('a',{href:it.link[1],target:'_blank',rel:'noopener noreferrer',text:it.link[0]})));
 for(const x of it.fields){let e;const v=was&&was.values[x.key]!==undefined?was.values[x.key]:x.value;
  if(x.kind==='tick'){e=h('input',{type:'checkbox'});e.checked=!!v;f.appendChild(h('label',{class:'chk'},e,x.label));}
  else if(x.kind==='choice'){e=h('select',{style:SEL,'aria-label':it.label+': '+x.label});for(const [o,t] of x.options)e.appendChild(h('option',{value:o,text:t}));e.value=v||x.options[0][0];f.appendChild(h('label',{text:x.label,style:'margin-top:8px'}));f.appendChild(e);}
  else{e=h('input',{type:x.secret?'password':'text',autocomplete:x.secret?'new-password':'off',spellcheck:'false',autocapitalize:'off',maxlength:'2000',placeholder:x.secret&&x.set?'set (leave empty to keep it)':x.hint||''});e.value=v||'';e.setAttribute('aria-label',it.label+': '+x.label);
   f.appendChild(h('label',{text:x.label,style:'margin-top:8px'}));f.appendChild(e);}
  ins[x.key]=e;}
 const any=h('input',{type:'checkbox'});if(it.tries)f.appendChild(h('label',{class:'chk',style:'margin-top:8px'},any,'Save it even if it does not work yet'));
 const vals=()=>{const o={};for(const k in ins)o[k]=ins[k].type==='checkbox'?ins[k].checked:ins[k].value;return o;};
 const send=clear=>{const b={item:it.id,values:clear?{}:vals(),anyway:any.checked,clear};draft=clear?null:{item:it.id,values:b.values};const doing=clear?'Removing '+it.label+'.':it.tries?'Trying '+it.label+'.':'Saving '+it.label+'.';
  return SINGLE?put('/frontdoor/api/setting',b,'cnote',doing):change(Object.assign({action:'setting'},b),doing,'cnote');};
 f.appendChild(h('div',{class:'row',style:'margin-top:10px'},h('button',{text:it.tries?'Try and save':'Save',onclick:()=>send(false)}),h('button',{class:'ghost',text:'Cancel',onclick:()=>{draft=null;f.remove();}}),
  it.on?h('button',{class:'ghost',text:'Remove',onclick:()=>{if(confirm('Remove '+it.label+'? What was typed in here is taken out of the hub.'))send(true);}}):null));return f;}
// 2.1.0, a hub without a family: where it thinks (the same as setup.sh model)
function think(box){const sel=h('select',{style:SEL,'aria-label':'Where it thinks'});
 for(const [v,t] of [['home','A model server at home'],['anthropic','Anthropic (Claude)'],['openai','OpenAI'],['openrouter','OpenRouter'],['cloud','Another cloud service']])sel.appendChild(h('option',{value:v,text:t}));
 const url=h('input',{placeholder:'192.168.1.50:8000, or :11434 for Ollama',autocomplete:'off',spellcheck:'false','aria-label':'Address of the model server'}),key=h('input',{type:'password',autocomplete:'new-password','aria-label':'Key',placeholder:'key (leave empty if it has none)'}),
  model=h('input',{list:'models',placeholder:'the model: find them first, then choose',autocomplete:'off',spellcheck:'false','aria-label':'Model'}),names=h('datalist',{id:'models'}),any=h('input',{type:'checkbox'}),
  tell=h('p',{style:'margin:6px 0 0;font-size:13px'}),place=()=>({where:sel.value,url:url.value,key:key.value});
 sel.onchange=()=>{const own=sel.value==='home',other=sel.value==='cloud';url.style.display=own||other?'':'none';url.placeholder=own?'192.168.1.50:8000, or :11434 for Ollama':'api.example.com/v1 (always https)';key.placeholder=own?'key (leave empty if it has none)':'API key';
  tell.textContent=own?'Everything stays at home.':'What is asked, and the notes needed to answer it, go to this service. Voice, search and your notes stay at home.';names.textContent='';};
 for(const x of [url,key,model])x.style.marginTop='6px';
 const f=h('div',{},sel,tell,url,key,h('div',{class:'row',style:'margin-top:8px'},h('button',{class:'ghost',text:'Find models',onclick:async e=>{const b=e.target,n=$('bnote');n.className='';n.style.color='';n.textContent='Asking.';b.disabled=true;
    try{const r=await api('/frontdoor/api/brain-models',place());names.textContent='';for(const m of r.models)names.appendChild(h('option',{value:m}));if(r.models.length===1)model.value=r.models[0];n.className='ok';n.textContent=r.models.length?r.models.length+(r.models.length===1?' model.':' models: click in the box below to choose.'):'It answers, but does not list its models. Type the name.';}
    catch(x){n.style.color='#fca5a5';n.textContent=x.message;}b.disabled=false;}})),model,names,h('label',{class:'chk',style:'margin-top:8px'},any,'Save it even if it does not answer yet'),
  h('div',{class:'row',style:'margin-top:8px'},h('button',{text:'Try and save',onclick:()=>put('/frontdoor/api/brain',Object.assign(place(),{model:model.value,anyway:any.checked}),'bnote','Asking it one short question. A model that is not loaded yet can take a minute.')})));
 sel.onchange();const add=h('button',{class:'ghost',text:'Change where it thinks',onclick:()=>{row.replaceWith(f);}}),row=h('div',{class:'row',style:'margin-top:8px'},add);box.appendChild(row);box.appendChild(h('p',{id:'bnote',role:'status',style:'margin:8px 0 0'}));}
// 1.27.0: is every part of the hub working
async function health(fresh){let box=$('health');if(!box){box=h('div',{id:'health','data-tab':'health',style:'padding-top:12px;margin-top:4px'});$('admin').prepend(box);}
 if(fresh)for(const b of box.querySelectorAll('button')){b.disabled=true;b.textContent='Checking...';}
 const d=await api('/frontdoor/api/health'+(fresh?'?fresh=1':''));box.textContent='';
 const W={ok:['Working','#6ee7b7'],warn:['Look at this','#fde68a'],fail:['Not working','#fca5a5'],off:['Not set up','#8a96ad']};
 const bad=d.checks.filter(c=>c.state==='fail'||c.state==='warn').length;alarm=d.checks.some(c=>c.state==='fail');
 box.appendChild(h('h3',{text:'Hub health'+(bad?'':': everything is working'),style:'margin:0 0 6px'}));
 const t=h('table');for(const c of d.checks){const w=W[c.state]||W.warn;t.appendChild(h('tr',{},h('td',{text:c.label}),h('td',{text:w[0],style:'white-space:nowrap;color:'+w[1]}),h('td',{text:c.detail||'',style:'overflow-wrap:anywhere'})));}
 box.appendChild(t);box.appendChild(h('div',{class:'row',style:'margin-top:8px'},h('button',{class:'ghost',text:'Check now',onclick:()=>health(true).catch(e=>{$('err').textContent=e.message;})}),h('span',{text:'Checked at '+new Date(d.at*1000).toLocaleTimeString(),style:'color:#8a96ad;font-size:13px'})));tabs();}
// 1.17.0: the family's brains. A master sets the shelf, who may use which brain, and where each person starts.
const SEL='width:auto;margin:0;padding:6px 8px;border-radius:8px;background:#0b1220;color:#e9fbff;border:1px solid rgba(255,255,255,.2)';
async function brains(){const d=await api('/frontdoor/api/brains');const admin=$('admin');
 const box=h('div',{id:'brains','data-tab':'brains',style:'padding-top:12px;margin-top:4px'},h('h3',{text:'Brains',style:'margin:0 0 6px'}));
 const old=$('brains');if(old)old.remove();admin.appendChild(box);
 if(!d.enabled){box.appendChild(h('p',{text:d.error||'Not set up yet.',style:'margin:0'}));return;}
 box.appendChild(h('p',{text:d.look?'The models this hub can use. '+(CAN?'':'Unlock to change where it thinks.'):'The models the family\'s Jarvises can use. Keys are kept on the server and never shown again. Each person\'s Jarvis picks up a change within a minute.',style:'margin:0 0 8px'}));
 const said=h('span',{class:'ok'});
 const save=async(u,b,msg)=>{said.textContent='';$('err').textContent='';try{await api(u,b);await brains();const s2=$('brains-said');if(s2)s2.textContent=msg;}catch(e){$('err').textContent=e.message;}};
 const t=h('table');t.appendChild(h('tr',{},h('th',{text:'Brain'}),h('th',{text:'Model'}),h('th',{text:'Address'}),h('th',{text:'Key'}),d.look?null:h('th',{text:''})));
 for(const b of d.brains){t.appendChild(h('tr',{},h('td',{text:b.name+(b.label?' — '+b.label:'')}),h('td',{text:b.model}),h('td',{text:b.base_url}),
   h('td',{text:b.has_key?'set':'none'}),d.look?null:h('td',{},h('a',{href:'#',text:'edit',onclick:e=>{e.preventDefault();form(b);}}),' · ',
   h('a',{href:'#',text:'remove',onclick:e=>{e.preventDefault();if(confirm('Take '+b.name+' off the shelf? Nobody\'s Jarvis can use it after that.'))save('/frontdoor/api/brains/remove',{name:b.name},'Removed.');}}))));}
 box.appendChild(t);
 const marks=h('div',{id:'marks',style:'margin-top:12px'});box.appendChild(marks);
 api('/exam/grades').then(g=>{if(!g.brains)return;const C={good:'#6ee7b7',limits:'#fcd34d',no:'#fca5a5'},W={good:'Good',limits:'With limits',no:'Not recommended'};
  const HEAD={speed:'Speed',talk:'House',memory:'Long texts',pictures:'Pictures',lab:'Lab',bench:'Bench',still:'Making pictures',film:'Making films'};
  const table=(first,rows,jobs)=>{const gt=h('table');gt.appendChild(h('tr',{},h('th',{text:first}),...jobs.map(j=>h('th',{text:HEAD[j.id]||j.label,title:j.label})),h('th',{text:''})));
   for(const b of rows){const tr=h('tr',{},h('td',{},b.label,b.jobs?'':h('div',{text:b.cloud?'Cloud, paid':'Local',style:'font-size:12px;color:'+(b.cloud?'#fcd34d':'#6ee7b7')}),...(b.hints||[]).map(x=>h('div',{text:x,style:'font-size:12px;color:#fcd34d;max-width:260px'}))));
    if(!b.grades)tr.appendChild(h('td',{colspan:String(jobs.length),text:b.why||'Not checked yet',style:'color:#8a96ad'}));
    else for(const j of jobs){const x=b.grades.jobs[j.id];tr.appendChild(h('td',{text:x?W[x.grade]:'Not checked',title:x?x.detail||'':'',style:'font-size:13px;color:'+(x?C[x.grade]:'#8a96ad')}));}
    tr.appendChild(h('td',{},b.why?'':h('a',{href:'/#exam='+encodeURIComponent(b.name),text:b.grades?'check again':'check'})));gt.appendChild(tr);}
   return gt;};
  marks.appendChild(h('h3',{text:'What each brain is good for',style:'margin:0 0 4px'}));marks.appendChild(h('p',{text:'A small model talks well and may still not manage a simulation. The check gives it short tasks of every kind and measures the results. Rest the mouse on a result to see why.',style:'margin:0 0 6px'}));
  marks.appendChild(table('Brain',g.brains.filter(b=>!b.jobs),g.jobs));for(const b of g.brains.filter(b=>b.jobs))marks.appendChild(table('Programs',[b],b.jobs));}).catch(()=>{});
 if(d.look){if(CAN)think(box);tabs();return;}
 // which brain does which job. The server refuses one that did badly in its check, unless one says so
 const must=async(u,b,msg)=>{said.textContent='';$('err').textContent='';try{await api(u,b);}catch(e){if(!e.refused){$('err').textContent=e.message;return brains();}if(!confirm(e.message+'\n\nUse it anyway?'))return brains();try{await api(u,{...b,force:true});}catch(x){$('err').textContent=x.message;}}await brains();const s2=$('brains-said');if(s2)s2.textContent=msg;};
 const G={good:' · good',limits:' · works, with limits',no:' · not recommended','':' · not checked'},jb=h('div',{id:'brain-jobs',style:'margin-top:12px'},h('h3',{text:'Which brain does which job',style:'margin:0 0 4px'}));box.appendChild(jb);
 for(const j of d.jobs){const s=h('select',{style:SEL,'aria-label':j.label},h('option',{value:'',text:'the one each person is on'}));for(const b of d.brains)s.appendChild(h('option',{value:b.name,text:(b.label||b.name)+G[j.grades[b.name]||'']}));s.value=j.brain;
  s.onchange=()=>must('/frontdoor/api/brains/job',{job:j.id,brain:s.value},'Saved. Within a minute.');jb.appendChild(h('div',{class:'row',style:'margin-top:8px'},h('span',{text:j.label,style:'min-width:210px'}),s));}
 const top=d.jobs.filter(j=>j.best&&j.best!==j.brain);
 if(d.jobs.some(j=>j.best))jb.appendChild(h('div',{class:'row',style:'margin-top:8px'},h('button',{class:'ghost',text:top.length?'Use the best one for each':'The best one does each job already',disabled:!top.length,onclick:async()=>{for(const j of top)await api('/frontdoor/api/brains/job',{job:j.id,brain:j.best}).catch(e=>{$('err').textContent=e.message;});await brains();const s2=$('brains-said');if(s2)s2.textContent='Saved. Within a minute.';}})));
 jb.appendChild(h('p',{text:'Children stay on their default brain. The best one is found among those that were checked; a paid one is never chosen by itself.',style:'margin:6px 0 0;font-size:13px'}));
 // what paid ones may cost in a month
 const M=d.money||{limits:{},spent:{}},usd=n=>'$'+(Number(n)||0).toFixed(2),all=Object.values(M.spent).reduce((a,b)=>a+b,0),mb=h('div',{id:'brain-money',style:'margin-top:12px'},h('h3',{text:'What paid brains may cost',style:'margin:0 0 4px'}));box.appendChild(mb);
 const cap=(id,label,spent)=>{const i=h('input',{inputmode:'decimal',placeholder:'no limit',value:M.limits[id]??'',style:'width:110px;margin:0','aria-label':'Limit for '+label});i.onchange=()=>save('/frontdoor/api/brains/money',{member:id,limit:i.value},'Saved.');
  mb.appendChild(h('div',{class:'row',style:'margin-top:8px'},h('span',{text:label,style:'min-width:210px'}),i,h('span',{text:usd(spent)+' this month',style:'font-size:13px;opacity:.8'})));};
 cap('*','The household, a month',all);for(const p of d.people)cap(p.id,p.name,M.spent[p.id]);
 mb.appendChild(h('p',{text:'In dollars, counted roughly. When a limit is reached, a brain at home answers instead, if there is one. Set a limit at the paid service too: that is the only one that can\'t be missed.',style:'margin:6px 0 0;font-size:13px'}));
 const fbox=h('div',{style:'margin-top:8px'});box.appendChild(fbox);
 function form(b){fbox.textContent='';b=b||{};const name=h('input',{placeholder:'name (e.g. qwen)',value:b.name||'',maxlength:'32'});if(b.name)name.disabled=true;
  const label=h('input',{placeholder:'label (what people see)',value:b.label||'',maxlength:'80'}),url=h('input',{placeholder:'the server\'s address, ending in /v1',value:b.base_url||''}),
   model=h('input',{placeholder:'model name, exactly as the server lists it',value:b.model||''}),
   apiSel=h('select',{style:SEL},h('option',{value:'openai',text:'OpenAI-style (vLLM, llama.cpp, LiteLLM, oMLX)'}),h('option',{value:'anthropic',text:'Anthropic (Claude)'})),
   key=h('input',{type:'password',autocomplete:'off',placeholder:b.name?(b.has_key?'key: leave empty to keep the one set':'key (none set)'):'key (leave empty if the server needs none)'}),
   extra=h('input',{placeholder:'extra settings as JSON, e.g. {"reasoning_effort": "none"}',value:b.extra_body?JSON.stringify(b.extra_body):''}),
   ctx=h('input',{inputmode:'numeric',placeholder:'as its server was started (empty: 32768)',value:b.context||''}),
   most=h('input',{inputmode:'numeric',placeholder:'empty: 12000',value:b.max_output||''}),
   heat=h('input',{inputmode:'decimal',placeholder:'0 to 2; empty: 0.6 (many large models want 1.0: see the model\'s page)',value:b.making_temperature??''}),
   place=h('select',{style:SEL},h('option',{value:'',text:'Worked out from its address'}),h('option',{value:'cloud',text:'In the cloud, paid (its address at home is only a router, LiteLLM for example)'})),
   price=h('input',{placeholder:'dollars for a million tokens in / out (/ sent before), e.g. 4 / 20 / 0.4; empty: worked out for Claude, guessed high for others',value:(b.price||[]).join(' / ')}),
   spare=h('select',{style:SEL},h('option',{value:'',text:'It steps in for those who may use it'}),h('option',{value:'all',text:'It steps in for everyone, children too'}),h('option',{value:'no',text:'It never steps in'})),
   effort=h('input',{placeholder:'none, low, medium, high or max; empty: low. Or a number (1 to 100), for a model that counts it so',value:b.making_effort??''});
  apiSel.value=b.api||'openai';place.value=b.where||'';spare.value=b.spare||'';for(const x of [place,spare]){x.style.width='100%';x.style.marginTop='5px';}price.style.marginTop='5px';
  for(const x of [name,label,url,model,key,extra]){x.style.marginTop='6px';x.setAttribute('aria-label',x.placeholder);}ctx.style.marginTop=most.style.marginTop=heat.style.marginTop=effort.style.marginTop='5px';
  fbox.appendChild(h('div',{},name,label,url,model,h('div',{class:'row',style:'margin-top:6px'},apiSel),key,extra,h('label',{},'Local or cloud',place),h('label',{},'If it is paid: what it costs',price),h('label',{},'When another brain can\'t be reached (only one at home steps in)',spare),h('label',{},'Context size, in tokens',ctx),h('label',{},'Longest answer, in tokens',most),
   h('label',{},'When it makes something (3D, simulations, parts): temperature',heat),h('label',{},'When it has to think something over (simulations, parts): how hard, to begin with',effort),
   h('div',{class:'row',style:'margin-top:8px'},h('button',{text:b.name?'Save '+b.name:'Add brain',onclick:()=>save('/frontdoor/api/brains/save',
    {name:name.value,label:label.value,base_url:url.value,model:model.value,api:apiSel.value,api_key:key.value,extra_body:extra.value,context:ctx.value,max_output:most.value,making_temperature:heat.value,making_effort:effort.value,where:place.value,price:price.value,spare:spare.value},'Saved.')}),
    h('button',{class:'ghost',text:'Cancel',onclick:()=>{fbox.textContent='';fbox.appendChild(addBtn);}}))));}
 const addBtn=h('button',{class:'ghost',text:'Add a brain',onclick:()=>form(null)});fbox.appendChild(addBtn);
 const who=h('div',{style:'margin-top:12px'},h('h3',{text:'Who uses which brain',style:'margin:0 0 6px'}));box.appendChild(who);
 const pick=(cur,on)=>{const s=h('select',{style:SEL});for(const b of d.brains){const o=h('option',{value:b.name,text:b.label||b.name});if(b.name===cur)o.selected=true;s.appendChild(o);}s.onchange=()=>on(s.value);return s;};
 for(const p of d.people){const row=h('div',{style:'margin:8px 0'});
  row.appendChild(h('div',{class:'row'},h('strong',{text:p.name}),h('span',{class:'pill',text:p.role}),h('span',{text:'starts on'}),
   pick(p.default,v=>must('/frontdoor/api/brains/access',{member:p.id,default:v,brains:p.brains},p.name+"'s default saved."))));
  if(p.role==='child') row.appendChild(h('p',{text:'Children stay on their default brain.',style:'margin:4px 0 0;opacity:.75'}));
  else{const cks=h('div',{class:'row',style:'flex-wrap:wrap;margin-top:4px'});
   for(const b of d.brains){const cb=h('input',{type:'checkbox'});cb.checked=p.brains.includes(b.name);cb.disabled=b.name===p.default;
    cb.onchange=()=>{const list=d.brains.map(x=>x.name).filter(n=>n===b.name?cb.checked:p.brains.includes(n));
     save('/frontdoor/api/brains/access',{member:p.id,default:p.default,brains:list},p.name+"'s brains saved.");};
    cks.appendChild(h('label',{class:'chk'},cb,b.label||b.name));}
   row.appendChild(cks);}
  who.appendChild(row);}
 who.appendChild(h('div',{class:'row',style:'margin-top:8px'},h('span',{text:'Someone added later starts on'}),
  pick(d.family_default,v=>must('/frontdoor/api/brains/access',{member:'*',default:v},'Saved.'))));
 box.appendChild(h('span',{class:'ok',id:'brains-said'}));tabs();}
load().catch(()=>{});})();"""


def page_vars(cfg):
    return {"family": html.escape(str(cfg.get("family") or "Our"))}


# ---------------------------------------------------------------------------------------------- the server
class Door(webguard.Guard, BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):
        if os.environ.get("JARVIS_DOOR_LOG"):
            sys.stderr.write("%s %s\n" % (self.address_string(), fmt % args))

    # -- who is asking
    def client_ip(self):
        """The real client's address, or None for a request that must be refused. A request that came through
        Cloudflare is accepted only with Cloudflare Access's signed token for this family's application
        (access_link); via_access() then says who signed in there."""
        peer, proxies = self.client_address[0], self.server.cfg.get("trusted_proxies")
        if demo_mode.on(self.server.cfg):
            return self.demo_ip(peer, proxies)
        if access_link.came_through_cloudflare(self.headers):
            if not access_link.may_vouch(peer, proxies):
                print("[door] refused: " + access_link.UNKNOWN_PROXY.format(peer=peer), flush=True)
                return None
            if getattr(self, "_access_for", None) is not self.headers:      # once per request (a kept-open
                who, why = access_link.check(self.headers, self.server.cfg.get("cloudflare_access"))   # connection reuses this handler)
                self._access_for, self._access_who = self.headers, who
                if not who:
                    print(f"[door] refused: {why}", flush=True)
            return access_link.visitor_ip(self.headers) if self._access_who else None
        return access_link.real_ip(peer, self.headers, proxies, self.server.cfg.get("public_name"))

    def demo_ip(self, peer, proxies):
        """On a public demo: the visitor the web proxy names, and nobody else. No address is worth more than another here, the home network's included."""
        if not access_link.may_vouch(peer, proxies):
            return None
        if access_link.on_this_machine(peer) and not self.forwarded():
            return peer                                          # the installer's own look at /frontdoor/health; demo_route() gives it nothing more
        named = access_link.passed_on(self.headers)
        who = access_link.visitor_ip(self.headers) or (named[0] if named else "")
        try:
            who = str(ipaddress.ip_address(who))
        except ValueError:
            return None
        self._access_for, self._access_who = self.headers, "the public demo"      # what the person's Jarvis is told, with the door's secret
        return who

    def demo_route(self, ip, u):
        """2.4.0: all there is of a public demo (demo_mode.py)."""
        path, cfg = u.path, self.server.cfg
        gone = lambda: self.json_reply(404, {"error": "That isn't part of the demo.", "code": "demo"})      # noqa: E731
        slow = lambda why: self.json_reply(429, {"error": why, "code": "demo_busy"}, headers={"Retry-After": "60"})      # noqa: E731
        name = str(cfg.get("public_name") or "").lower()
        if not self.forwarded() or not self.https() or str(self.headers.get("Host") or "").strip().lower() not in (name, name + ":443"):
            return gone()
        who = visitor(ip)
        if not demo_mode.room("any", who):
            return slow("That was a lot at once. Wait a few minutes and try again.")
        if path == "/frontdoor/style.css" and self.command in ("GET", "HEAD"):
            return self.reply(200, STYLE, "text/css; charset=utf-8")
        if path in ("/", "/login") and self.command in ("GET", "HEAD"):
            return self.reply(200, DEMO_HTML, "text/html; charset=utf-8")
        if self.command == "POST" and not self.same_origin():
            return self.json_reply(403, {"error": "sign-in requests come only from the app"})
        if path == "/frontdoor/api/login" and self.command == "POST":
            return self.demo_login(ip) if demo_mode.room("login", who) else slow("Too many people are signing in just now. Try again in a few minutes.")
        s = self.session()
        me = member(cfg, s["member"]) if s else None
        if not me:
            return self.json_reply(401, {"error": "please sign in", "login": "/login", "code": "signed_out"})
        if path == "/frontdoor/api/logout" and self.command == "POST":
            self.server.store.revoke(th=s["hash"])
            signed_out(me, s["hash"][:16])
            return self.json_reply(200, {"ok": True})
        if not demo_mode.allowed(self.command, path):
            return gone()
        what = {"/api/v1/messages": "ask", "/api/v1/speech": "speech"}.get(path) if self.command == "POST" else None
        if what and not demo_mode.room(what, who):
            return slow("The demo has answered enough questions for now. Try again later.")
        return self.proxy(me, path_qs=self.path, session=s["hash"][:16], most=demo_mode.PHOTO if what == "ask" else demo_mode.BODY)

    def demo_login(self, ip):
        """Name and passphrase, from the app. Wrong tries are counted for each visitor, not for the account: it is one that many share, and anybody could
        shut everybody out. Its passphrase is a long random one (family_setup.py), so guessing from many places leads nowhere."""
        d = self.read_json(4096)
        if d is None or not d.get("password") or not isinstance(d.get("app"), dict):
            return self.json_reply(400, {"error": "Sign in with the Hearth app."})
        attempt = begin_try(ip)
        if not attempt:
            return self.json_reply(429, {"error": "Too many tries. Wait a few minutes and try again."})
        if not DEMO_CHECKS.acquire(timeout=5):                   # each check takes memory and time on purpose
            was_right(attempt)
            return self.json_reply(503, {"error": "Too many people are signing in just now. Try again in a minute."})
        try:
            m = member_by_name(self.server.cfg, d.get("name"))
            acct = self.server.store.account(m["id"]) if m else {}
            ok = check_secret(str(d["password"]).strip()[:1024], acct.get("pw_hash")) and bool(m)
        finally:
            DEMO_CHECKS.release()
        if not ok:
            return self.json_reply(401, {"error": "That name and passphrase don't match."})
        was_right(attempt)
        return self.signed_in(m, visitor(ip), d["app"])

    def forwarded(self):
        """Did a proxy pass this on? Then "from this machine" says where the proxy is, not who is asking."""
        return any(self.headers.get(h) for h in ("X-Forwarded-For", "X-Real-IP", "Forwarded", "Via")) or access_link.came_through_cloudflare(self.headers)

    def via_access(self):
        """The email Cloudflare Access signed in for THIS request, or None (a request from the home network)."""
        return self._access_who if getattr(self, "_access_for", None) is self.headers else None

    def https(self):
        return str(self.headers.get("X-Forwarded-Proto") or "").lower() == "https"

    def cookie_token(self):
        """This request's sign-in token: the Jarvis app sends its device token as "Authorization: Bearer ...", a
        browser sends the cookie. Both are the same kind of token in the same table, so a phone shows up under
        Devices on the Settings page and is signed out there like any browser."""
        auth = str(self.headers.get("Authorization") or "")
        if auth[:7].lower() == "bearer " and re.match(r"^[A-Za-z0-9_-]{20,128}$", auth[7:].strip()):
            return auth[7:].strip()
        for part in str(self.headers.get("Cookie") or "").split(";"):
            k, _, v = part.strip().partition("=")
            if k == COOKIE:
                return v
        return None

    def from_app(self):
        return str(self.headers.get("Authorization") or "")[:7].lower() == "bearer "

    def session(self):
        try:
            return self.server.store.session(self.cookie_token())
        except Exception as e:  # noqa: BLE001
            print(f"[door] session lookup failed: {e}", flush=True)
            return None

    # -- replies
    def end_headers(self):
        """On every answer over https, the hub's own and errors included. A year, and this name only: `includeSubDomains` and `preload` would decide for
        whatever else a household has under its domain, some of it plain http, and browsers keep that for a long time (2.4.5)."""
        if getattr(self, "headers", None) is not None and self.https():
            self.send_header("Strict-Transport-Security", "max-age=31536000")
        super().end_headers()

    def reply(self, code, body=b"", ctype="text/plain; charset=utf-8", headers=None):
        if isinstance(body, str):                       # everything this file says itself: in the household's name for its assistant
            if ctype.startswith(("text/html", "text/javascript")) and getattr(self.server, "store", None):
                body = name_link.page(body, self.server.store.assistant())
            body = body.encode("utf-8")
        if self.headers.get("Content-Length", "0") not in ("0", "") and getattr(self, "_read_for", None) is not self.headers:
            self.close_connection = True                # an unread body would be taken for the next request on this connection
        self.send_response(code)
        if len(body) > 4000 and ctype.startswith(("text/html", "text/css", "text/javascript")) and "gzip" in str(self.headers.get("Accept-Encoding") or "").lower():
            body = gzip.compress(body, 5, mtime=0)         # our own fixed pages; answers with data in them go as they are
            self.send_header("Content-Encoding", "gzip")
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "same-origin")
        self.send_header("Permissions-Policy", webguard.may_use())      # the sign-in and the Settings page need none of it
        if ctype.startswith("text/html"):
            self.send_header("Content-Security-Policy", "default-src 'self'; style-src 'self'; script-src 'self'; "
                             "connect-src 'self'; img-src 'self' data:; object-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
        for k, v in (headers or {}).items():
            if isinstance(v, list):
                for x in v:
                    self.send_header(k, x)
            else:
                self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def json_reply(self, code, obj, headers=None):
        if isinstance(obj.get("error"), str) and "arvis" in obj["error"] and getattr(self.server, "store", None):
            obj = dict(obj, error=name_link.say(obj["error"], self.server.store.assistant()))
        self.reply(code, json.dumps(obj), "application/json; charset=utf-8", headers)

    def cookie(self, token, max_age):
        flags = f"Path=/; HttpOnly; SameSite=Lax; Max-Age={max_age}" + ("; Secure" if self.https() else "")
        return f"{COOKIE}={token}; {flags}"

    def read_json(self, limit=64 * 1024):
        """The JSON object in this request, or None: too big, not all there, not JSON, or not an object."""
        n = self.body_length()
        if not 0 <= n <= limit:
            return None
        self._read_for = self.headers               # this request's body is consumed (see reply)
        raw = self.take_body(n)
        try:
            d = json.loads(raw or b"{}") if raw is not None else None
        except (ValueError, RecursionError):
            return None
        return d if isinstance(d, dict) else None

    def same_origin(self):
        origin = (self.headers.get("Origin") or "").strip().lower()
        if not origin:
            return (self.headers.get("Sec-Fetch-Site") or "").lower() != "cross-site"
        mine = {(self.headers.get("Host") or "").lower(), str(self.server.cfg.get("public_name") or "").lower()}
        return urllib.parse.urlsplit(origin).netloc in {m for m in mine if m}

    # -- routing
    @webguard.always_answers
    def do_GET(self):
        self.route()

    @webguard.always_answers
    def do_HEAD(self):
        self.route()

    @webguard.always_answers
    def do_POST(self):
        self.route()

    @webguard.always_answers
    def do_PUT(self):
        self.route()

    @webguard.always_answers
    def do_DELETE(self):
        self.route()

    def route(self):
        cfg = self.server.cfg
        ip = self.client_ip()
        if not ip or not (access_link.allowed(ip, self.server.cfg.get("public_name")) or self.via_access()):
            if "application/json" in str(self.headers.get("Accept") or ""):      # the app says which of the two it was (1.27.0)
                return self.json_reply(403, {"error": "Jarvis is reachable on the home network only", "code": "home_only"})
            return self.reply(403, "Jarvis is reachable on the home network only")
        u = urllib.parse.urlsplit(self.path)
        path = u.path
        if path == "/frontdoor/health" and self.client_address[0] in ("127.0.0.1", "::1") and not self.forwarded():
            return self.json_reply(200, {"ok": True, "family": cfg.get("family"),
                                         "members": [{"id": m["id"], "role": m["role"], "port": m["port"], "up": up(m)}
                                                     for m in cfg["members"]]})
        if demo_mode.on(cfg):
            return self.demo_route(ip, u)
        if path == "/frontdoor/phone/route" and self.command == "POST":
            return self.phone_route_api()
        if path == "/frontdoor/phone/check" and self.command == "POST":
            return self.phone_check_api()
        if path == "/frontdoor/money" and self.command == "POST":
            return self.money_api()
        if path in ("/frontdoor/service/ask", "/frontdoor/service/answer") and self.command == "POST":
            return self.kid_api(path)
        if path.startswith("/kid_"):                      # between the sign-in and the copies only (kid_link.py)
            return self.json_reply(404, {"error": "not found"})
        if path == "/frontdoor/style.css":
            return self.reply(200, STYLE, "text/css; charset=utf-8")
        if path == "/frontdoor/login.js":
            return self.reply(200, LOGIN_JS, "text/javascript; charset=utf-8")
        if path == "/login":
            return self.reply(200, LOGIN_HTML.format(**page_vars(cfg)), "text/html; charset=utf-8")
        if path == "/favicon.ico":
            return self.reply(204)
        if path == "/favicon.svg":
            return self.reply(200, ICON, "image/svg+xml")
        if self.command == "POST" and path.startswith("/frontdoor/api/") and not self.same_origin():
            return self.json_reply(403, {"error": "sign-in requests come only from this page"})
        if not webguard_read_ok(self.command, path, self.headers):
            return self.json_reply(403, {"error": "another web page can't read this"})
        if path == "/frontdoor/api/login" and self.command == "POST":
            return self.api_login(ip)
        if path == "/frontdoor/api/setup" and self.command == "POST":
            return self.api_setup(ip)
        # the new computer in a transfer: routed by its ticket, no session (the person's Jarvis checks the ticket)
        if path.startswith(TICKET_PATHS):
            mid = self.ticket_member(u)
            m = member(cfg, mid)
            if m and m["role"] == "adult":
                return self.proxy(m, path_qs=self.path, most=64 * 1024)      # nobody has signed in here: small requests only
            return self.json_reply(404, {"error": "no such transfer"})
        s = self.session()
        if not s:
            if self.command in ("GET", "HEAD") and "text/html" in str(self.headers.get("Accept") or ""):
                return self.reply(302, b"", headers={"Location": "/login?next=" + urllib.parse.quote(self.path, safe="/")})
            return self.json_reply(401, {"error": "please sign in", "login": "/login", "code": "signed_out"})
        me = member(cfg, s["member"])
        if not me:
            return self.json_reply(401, {"error": "please sign in", "login": "/login", "code": "signed_out"})
        if path == "/frontdoor/me.js":
            view = member(cfg, s.get("view_as")) if s.get("view_as") else None
            info = {"name": me["name"], "role": me["role"], "family": cfg.get("family") or "",
                    "viewing": view["name"] if view else None}
            return self.reply(200, ME_JS.replace("__ME__", json.dumps(info)), "text/javascript; charset=utf-8")
        if path.startswith("/frontdoor/api/") or path in ("/settings", "/family", "/frontdoor/family.js"):
            return self.family_routes(path, s, me)
        target = me
        if s.get("view_as"):
            v = member(cfg, s["view_as"])
            if v and me["role"] == "adult" and v["role"] == "child":
                target = v
        return self.proxy(target, path_qs=self.path, inject=True, session=s["hash"][:16])

    def phone_route_api(self):
        """Only Asterisk on this machine, with the phone secret: form fields caller, code, secret. Plain-text answer
        for the dialplan: "ok <ari app>", "no", or "locked"."""
        cfg = self.server.cfg
        want = str(cfg.get("phone_secret") or "")
        if self.client_address[0] not in ("127.0.0.1", "::1") or len(want) < 16:
            return self.reply(403, "no")
        n = self.body_length()
        form = urllib.parse.parse_qs(((self.take_body(n) or b"") if 0 < n <= 4096 else b"").decode("utf-8", "replace"))
        self._read_for = self.headers if 0 < n <= 4096 else None
        if not hmac.compare_digest(str((form.get("secret") or [""])[0]).encode(), want.encode()):
            return self.reply(403, "no")
        try:
            res, info = phone_route(cfg, self.server.store, (form.get("caller") or [""])[0], (form.get("code") or [""])[0])
        except Exception as e:  # noqa: BLE001
            print(f"[door] phone route failed: {e}", flush=True)
            return self.reply(200, "no")
        return self.reply(200, f"ok {info}" if res == "ok" else res)

    def own_copy(self):
        """Whose copy on this machine is calling, by the secret that came with it; else None."""
        told = str(self.headers.get("X-Jarvis-Door") or "").encode()
        if self.client_address[0] not in ("127.0.0.1", "::1") or self.forwarded():
            return None
        return next((m for m in self.server.cfg.get("members", []) if len(str(m.get("secret") or "")) >= 16 and hmac.compare_digest(told, str(m["secret"]).encode())), None)

    def money_api(self):
        """2.5.0: a person's own copy says what it has spent on paid brains this month, and hears the limits and what the others spent (money.py)."""
        m, st = self.own_copy(), self.server.store
        d = self.read_json() if m else None
        if not m:
            return self.json_reply(403, {"error": "no"})
        month, spent = str((d or {}).get("month")), (d or {}).get("spent")
        if not re.fullmatch(r"\d{4}-\d\d", month) or isinstance(spent, bool) or not isinstance(spent, (int, float)) or not 0 <= spent < 1e6:
            return self.json_reply(400, {"error": "send the month and what was spent"})
        if not st.brains_ready():
            return self.json_reply(200, {})
        if spent > 0:
            st.set_spent(m["id"], month, spent)
        limits, there = (st.brain_access("*") or {}).get("money") or {}, st.spent(month)
        return self.json_reply(200, {"limit": limits.get("*"), "my_limit": limits.get(m["id"]), "mine": round(there.get(m["id"], 0), 6), "others": round(sum(v for k, v in there.items() if k != m["id"]), 6)})

    def kid_api(self, path):
        """2.5.0: a child's copy asks for a feature, a grown-up's copy answers (kid_link.py)."""
        m = self.own_copy()
        d = self.read_json() if m else None
        if not m:
            return self.json_reply(403, {"error": "no"})
        if d is None:
            return self.json_reply(400, {"error": "send JSON"})
        if path.endswith("/ask"):
            answer, code = child_asks(self.server.cfg, self.server.store, m, d.get("feature"), d.get("what"))
        else:
            answer, code = answer_child(self.server.cfg, self.server.store, m, d.get("id"), d.get("yes") is True)
        return self.json_reply(code, answer)

    def phone_check_api(self):
        """2.2.1: a person's own Jarvis asks whether what was keyed in on a call is that person's phone code (phone_code.py). Only from this machine, and
        only about the person whose secret came with it. {} -> {"digits"}; {"code"} -> {"result": ok, no, locked}"""
        told = str(self.headers.get("X-Jarvis-Door") or "").encode()
        m = next((m for m in self.server.cfg.get("members", []) if len(str(m.get("secret") or "")) >= 16 and hmac.compare_digest(told, str(m["secret"]).encode())), None)
        if self.client_address[0] not in ("127.0.0.1", "::1") or self.forwarded() or not m:
            return self.json_reply(403, {"error": "no"})
        d = self.read_json()
        if d is None:
            return self.json_reply(400, {"error": "send JSON"})
        kept = self.server.store.phone(m["id"]).get("code_hash")
        if d.get("code") is None:
            return self.json_reply(200, {"digits": CODE_LEN if kept else 0})
        now, key = time.time(), "own:" + m["id"]                 # counted by itself: a stranger with somebody's phone does not block that number for calling in
        with FAIL_LOCK:
            PHONE_FAILS[key] = [t for t in PHONE_FAILS.get(key, []) if now - t < PHONE_BLOCK]
            if not kept or len(PHONE_FAILS[key]) >= 2 * PHONE_TRIES:
                return self.json_reply(200, {"result": "locked"})
            PHONE_FAILS[key].append(now)                         # taken back when it is right
        right = check_secret(re.sub(r"\D", "", str(d["code"]))[:12], kept)
        if right:
            with FAIL_LOCK:
                PHONE_FAILS.pop(key, None)
        PHONE_LOG.append({"t": now, "from": "a call from Jarvis", "member": m["id"], "result": "ok" if right else "no", "why": "" if right else "wrong code on a call from Jarvis"})
        del PHONE_LOG[:-30]
        return self.json_reply(200, {"result": "ok" if right else "no"})

    def ticket_member(self, u):
        tid = (urllib.parse.parse_qs(u.query).get("ticket") or [""])[0]
        if not tid and self.command == "POST":
            n = self.body_length()
            if 0 < n <= 64 * 1024:
                raw = self.take_body(n) or b""
                self._body = raw                    # kept for proxy(), for THIS request only
                self._read_for = self._body_for = self.headers
                try:
                    d = json.loads(raw or b"{}")
                    tid = str(d.get("ticket") or "") if isinstance(d, dict) else ""
                except (ValueError, RecursionError):
                    tid = ""
        m = re.match(r"^([a-z0-9]{1,24})-[0-9a-f]{20}$", tid or "")
        return m.group(1) if m else None

    # -- sign-in
    def api_login(self, ip):
        cfg, st = self.server.cfg, self.server.store
        d = self.read_json()
        if d is None or not any(d.get(k) for k in ("pair", "password", "code")):      # nothing was tried: not counted as a wrong one
            return self.json_reply(400, {"error": "send JSON"})
        if d.get("pair") is not None:
            return self.api_pair_in(ip, d)
        m = member_by_name(cfg, d.get("name"))
        known = bool(m) and any(x.get("ip") and visitor(x["ip"]) == visitor(ip) for x in st.devices(m["id"]))
        attempt = begin_try(ip, m["id"] if m else None, known)
        if not attempt:
            return self.json_reply(429, {"error": "Too many tries. Wait a few minutes and try again."})
        acct = st.account(m["id"]) if m else {}
        if d.get("code") is not None:
            ok = check_secret(str(d.get("code")).strip().lower()[:64], acct.get("setup_hash")) and bool(m)
            if not ok:
                return self.json_reply(401, {"error": "That name and setup code don't match."})
            was_right(attempt)
            tid = secrets.token_urlsafe(24)
            for k in [k for k, v in list(SETUP_TICKETS.items()) if time.time() - v[1] > 900]:
                SETUP_TICKETS.pop(k, None)
            SETUP_TICKETS[tid] = (m["id"], time.time())
            return self.json_reply(200, {"setup": tid})
        ok = check_secret(str(d.get("password") or "")[:1024], acct.get("pw_hash")) and bool(m)      # (a name nobody has takes as long)
        if not ok:
            return self.json_reply(401, {"error": "That name and passphrase don't match."})
        was_right(attempt)
        return self.signed_in(m, ip, d.get("app"))

    def api_pair_in(self, ip, d):
        """The app scanned a "sign in a phone" code (1.27.0): {"pair": code, "app": {"device"}} -> a device token."""
        attempt = begin_try(ip)
        if not attempt:
            return self.json_reply(429, {"error": "Too many tries. Wait a few minutes and try again."})
        if not isinstance(d.get("app"), dict):
            return self.json_reply(400, {"error": "This code is for the Hearth app."})
        m = member(self.server.cfg, take_pair(d.get("pair"), app_device(d["app"])))
        if not m:
            return self.json_reply(401, {"error": "That code has been used or has expired. Make a new one on the Settings page."})
        was_right(attempt)
        print(f"[door] a phone was signed in as {m['id']} with a code from the Settings page", flush=True)
        return self.signed_in(m, ip, d["app"])

    def hub_address(self):
        """The address this page was opened at, for a phone to use; the public name when it was opened on the hub itself."""
        host = str(self.headers.get("Host") or "").strip().lower()
        ok = re.fullmatch(r"(?:[a-z0-9](?:[a-z0-9.-]{0,251}[a-z0-9])?|\[[0-9a-f:]{2,45}\])(?::\d{1,5})?", host)
        name = host.rsplit(":", 1)[0] if not host.startswith("[") else host[1:host.find("]")]
        if ok and name not in ("localhost", "::1") and not name.startswith("127."):
            return ("https://" if self.https() else "http://") + host
        pub = str(self.server.cfg.get("public_name") or "").strip().lower()
        return "https://" + pub if re.fullmatch(r"[a-z0-9][a-z0-9.-]{1,252}", pub) else None

    def api_setup(self, ip):
        st = self.server.store
        d = self.read_json() or {}
        mid, t = SETUP_TICKETS.pop(str(d.get("setup") or ""), (None, 0))
        if not mid or time.time() - t > 900:
            return self.json_reply(400, {"error": "That setup has expired. Start again with your setup code."})
        pw = str(d.get("password") or "")
        if len(pw) < MIN_PASS:
            SETUP_TICKETS[str(d.get("setup"))] = (mid, t)
            return self.json_reply(400, {"error": f"Use at least {MIN_PASS} characters."})
        st.set_password(mid, hash_secret(pw), mid)
        drop_pairs(mid)                                   # any other ticket from the same code is used up with it
        return self.signed_in(member(self.server.cfg, mid), ip, d.get("app"))

    def signed_in(self, m, ip, app=None):
        """A browser gets the cookie. The Jarvis app asks with "app": {"device": "Sam's iPhone"} and gets the token
        itself, once, to keep in the phone's keychain and send as "Authorization: Bearer"; no cookie is set."""
        if isinstance(app, dict):
            device = app_device(app)
            token = self.server.store.new_session(m["id"], ip, f"Jarvis app on {device}")
            return self.json_reply(200, {"ok": True, "name": m["name"], "role": m["role"], "token": token,
                                         "days": SESSION_DAYS, "api": "/api/v1"})
        token = self.server.store.new_session(m["id"], ip, str(self.headers.get("User-Agent") or ""))
        return self.json_reply(200, {"ok": True, "name": m["name"]},
                               headers={"Set-Cookie": self.cookie(token, SESSION_DAYS * 86400)})

    # -- the settings page and its API (adults)
    def family_routes(self, path, s, me):
        cfg, st = self.server.cfg, self.server.store
        if path == "/frontdoor/api/logout" and self.command == "POST":
            st.revoke(th=s["hash"])
            signed_out(me, s["hash"][:16])
            return self.json_reply(200, {"ok": True}, headers=None if self.from_app() else {"Set-Cookie": self.cookie("", 0)})
        if path == "/frontdoor/api/view" and self.command == "POST":
            d = self.read_json() or {}
            v = member(cfg, d.get("member")) if d.get("member") else None
            if v and not (me["role"] == "adult" and v["role"] == "child"):
                return self.json_reply(403, {"error": "you can open only your children's Jarvis"})
            st.set_view(s["hash"], v["id"] if v else None)
            return self.json_reply(200, {"ok": True, "viewing": v["name"] if v else None})
        if me["role"] != "adult":
            return self.json_reply(403, {"error": "only the grown-ups can open the settings"})
        if path in ("/settings", "/family"):                # /family: what it was called before 2.1.0
            return self.reply(200, SETTINGS_HTML.format(whose=f"The {page_vars(cfg)['family']} family"), "text/html; charset=utf-8")
        if path == "/frontdoor/family.js":
            return self.reply(200, FAMILY_JS.replace("__CHOICES__", json.dumps(LIMIT_CHOICES)), "text/javascript; charset=utf-8")
        master = is_master(cfg, me)
        if path == "/frontdoor/api/family":
            out = []
            for i, m in enumerate(cfg["members"]):
                a = st.account(m["id"])
                mine = m["id"] == me["id"] or m["role"] == "child" or master
                row = {"id": m["id"], "name": m["name"], "role": m["role"], "up": up(m), "passphrase": bool(a.get("pw_hash")),
                       "setup_pending": bool(a.get("setup_hash")), "master": is_master(cfg, m), "first": i == 0, "me": m["id"] == me["id"],
                       "can_view": m["role"] == "child",
                       "can_reset": mine or len([x for x in cfg["members"] if x["role"] == "adult"]) <= 1,
                       # 1.11.0: type a password for someone (a grown-up for a child, a master for anyone but themselves)
                       "can_set": m["id"] != me["id"] and (m["role"] == "child" or master),
                       # 1.27.0: a QR code that signs a phone in: your own and the children's. Never another grown-up's, not
                       # even for a master: it would open their Jarvis without them noticing.
                       "can_pair": m["id"] == me["id"] or m["role"] == "child",
                       "devices": st.devices(m["id"]) if mine else None}
                if m["role"] == "child":
                    lim = st.limits(m["id"])
                    row["limits"] = {"levels": kid_limits.levels_of(lim), "until": {k: t for k, t in kid_limits.clean_until((lim or {}).get("until")).items() if t > time.time()}}
                if master and i:                          # 1.14.0: Home Assistant on / off / never chosen (None), a master's to see
                    row["house"] = m["house"] if isinstance(m.get("house"), bool) else None
                    # 1.29.0: the household's app connections (names only), each on or off for this person. Never chosen:
                    # a grown-up has it, a child does not (the same rule root applies when it makes their Jarvis).
                    chosen = m.get("apps") if isinstance(m.get("apps"), dict) else {}
                    row["apps"] = [{"id": a["id"], "name": a["name"],
                                    "on": chosen[a["id"]] if isinstance(chosen.get(a["id"]), bool) else m["role"] != "child"}
                                   for a in family_apps(cfg)]
                if mine:                                  # yourself, the children, and anyone for a master
                    row["address"] = st.address(m["id"]) or ("sir" if i == 0 else "name")
                    row["pronoun"] = st.pronoun(m["id"]) or pronoun_for(row["address"])
                if cfg.get("phone_number") and mine:
                    ph = st.phone(m["id"])
                    row["phone"] = {"code": bool(ph.get("code_hash")), "must_change": bool(ph.get("must_change")),
                                    "phones": ph.get("phones") or [], "any_phone": bool(ph.get("any_phone")),
                                    "can_any": m["role"] == "adult"}
                out.append(row)
            mine = {x["id"] for x in cfg["members"] if x["id"] == me["id"] or x["role"] == "child"}
            log = [dict(e) for e in PHONE_LOG if e["member"] in mine or e["member"] is None][-12:]
            names = {x["id"]: x["name"] for x in cfg["members"]}
            return self.json_reply(200, {"family": cfg.get("family"), "members": out, "asks": [
                {"id": a["id"], "child": names.get(a["member"], a["member"]), "label": kid_limits.LABEL[a["feature"]], "what": a["what"], "minutes": kid_limits.minutes(a["feature"])}
                for a in asks()], "phone_number": cfg.get("phone_number") or "",
                                         "phone_log": log[::-1], "phone_blocked": phone_blocked() if cfg.get("phone_number") else [],
                                         "assistant": st.assistant(), "master": master, "brain_keeper": brain_keeper(cfg, me),
                                         "changes": change_state(cfg, getattr(self.server, "cfg_path", None)) if master else None})
        if path == "/frontdoor/api/assistant" and self.command == "POST":
            d = self.read_json() or {}
            if not master:
                return self.json_reply(403, {"error": "a master of the family chooses the assistant's name"})
            name = name_link.clean(d.get("name"))
            if not name:
                return self.json_reply(400, {"error": "A name is 1 to 24 letters, digits, spaces and . ' - (starting with a letter or digit)."})
            st.set_assistant(name, me["id"])
            return self.json_reply(200, {"ok": True, "name": name})
        if path == "/frontdoor/api/change" and self.command in ("GET", "HEAD"):
            if not master:
                return self.json_reply(403, {"error": "only a master can change who is in the family"})
            return self.json_reply(200, change_state(cfg, getattr(self.server, "cfg_path", None)))
        if path.startswith("/frontdoor/api/brains"):
            return self.brain_routes(path, me)
        if path == "/frontdoor/api/health" and self.command in ("GET", "HEAD"):
            return self.hub_health(me)
        if path == "/frontdoor/api/setup" and self.command in ("GET", "HEAD"):
            return self.hub_setup(me)
        if path == "/frontdoor/api/pair" and self.command in ("GET", "HEAD"):
            pid = (urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query).get("id") or [""])[0]
            return self.json_reply(200, pair_state(pid, me["id"]))
        d = self.read_json() if self.command == "POST" else None
        if d is None:
            return self.json_reply(400, {"error": "send JSON"})
        if path == "/frontdoor/api/change":
            return self.ask_change(me, d)
        if path == "/frontdoor/api/phone/unblock":            # any grown-up: the block only slows down guessing a code
            if not phone_unblock(d.get("number"), me["name"]):
                return self.json_reply(404, {"error": "That number isn't blocked."})
            print(f"[door] {me['id']} unblocked a calling number", flush=True)
            return self.json_reply(200, {"ok": True})
        if path == "/frontdoor/api/ask":                      # yes or no to what a child asked for (2.5.0): any grown-up
            if not isinstance(d.get("yes"), bool):
                return self.json_reply(400, {"error": "yes or no?"})
            answer, code = answer_child(cfg, st, me, d.get("id"), d["yes"])
            if code == 200:
                tell_copy(me, "/kid_done", {"id": str(d["id"]), "by": me["name"], "yes": d["yes"]})
            return self.json_reply(code, answer)
        m = member(cfg, d.get("member"))
        if not m:
            return self.json_reply(404, {"error": "no such person"})
        mine_or_child = m["id"] == me["id"] or m["role"] == "child" or master
        if path == "/frontdoor/api/reset":
            if not mine_or_child:
                return self.json_reply(403, {"error": "the other grown-up resets their own passphrase"})
            code = setup_code()
            st.set_setup_code(m["id"], hash_secret(code), me["id"])
            drop_pairs(m["id"])
            signed_out(m)
            hub = self.hub_address()
            return self.json_reply(200, {"ok": True, "code": code, "qr": qr_image(app_link(hub, name=m["name"], code=code)) if hub else None})
        if path == "/frontdoor/api/pair":
            if not (m["id"] == me["id"] or m["role"] == "child"):
                return self.json_reply(403, {"error": "the other grown-up signs in their own phone"})
            hub = self.hub_address()
            if not hub:
                return self.json_reply(409, {"error": "Open this page at the hub's address on your network, not on the hub itself."})
            pid, code = new_pair(m["id"], me["id"])
            link = app_link(hub, name=m["name"], t=code)
            return self.json_reply(200, {"ok": True, "id": pid, "qr": qr_image(link), "link": link, "seconds": PAIR_LIFE})
        if path == "/frontdoor/api/password":              # 1.11.0: a password typed for someone, instead of a setup code
            if m["id"] == me["id"]:
                return self.json_reply(400, {"error": "For your own, use Reset: you get a setup code and choose a new one at the sign-in page."})
            if not (m["role"] == "child" or master):
                return self.json_reply(403, {"error": "only a master sets another grown-up's password"})
            pw = d.get("password")
            if not isinstance(pw, str) or len(pw) < MIN_PASS:
                return self.json_reply(400, {"error": f"Use at least {MIN_PASS} characters."})
            if len(pw) > 200 or pw != pw.strip():
                return self.json_reply(400, {"error": "No spaces at the start or the end, and 200 characters at most."})
            if pw.lower() in (m["name"].lower(), m["id"]):
                return self.json_reply(400, {"error": "Not their own name."})
            st.set_password(m["id"], hash_secret(pw), me["id"])
            st.revoke(member_id=m["id"])                      # as with a reset: every device they use is signed out
            drop_pairs(m["id"])
            signed_out(m)
            print(f"[door] {me['id']} set a password for {m['id']}", flush=True)
            return self.json_reply(200, {"ok": True})
        if path == "/frontdoor/api/address":
            if not mine_or_child:
                return self.json_reply(403, {"error": "the other grown-up chooses how Jarvis addresses them"})
            form = str(d.get("form") or "")
            if form not in ADDRESS_FORMS:
                return self.json_reply(400, {"error": "Choose sir, ma'am, their name or no title."})
            st.set_address(m["id"], form, me["id"])
            st.share_pronouns(cfg["members"])
            return self.json_reply(200, {"ok": True, "form": form})
        if path == "/frontdoor/api/pronoun":
            if not mine_or_child:
                return self.json_reply(403, {"error": "the other grown-up chooses that for themselves"})
            who = str(d.get("who") or "")
            if who not in PRONOUNS:
                return self.json_reply(400, {"error": "Choose he, she, or their name."})
            st.set_pronoun(m, who, me["id"])
            st.share_pronouns(cfg["members"])
            return self.json_reply(200, {"ok": True, "who": who})
        if path == "/frontdoor/api/limits":
            if m["role"] != "child":
                return self.json_reply(400, {"error": "limits are for children"})
            lim = change_levels(st.limits(m["id"]), d["levels"]) if "levels" in d else limits_from(d.get("allowed") or {})
            if lim is None:
                return self.json_reply(400, {"error": "Choose allow, ask or off."})
            st.set_limits(m["id"], lim, me["id"])
            return self.json_reply(200, {"ok": True, "limits": lim})
        if path == "/frontdoor/api/phone":
            if not mine_or_child:
                return self.json_reply(403, {"error": "the other grown-up sets their own phone code"})
            kw = {}
            if d.get("code") is not None:
                code = re.sub(r"\s", "", str(d.get("code")))
                if not re.fullmatch(r"\d{%d}" % CODE_LEN, code):
                    return self.json_reply(400, {"error": f"A phone code is exactly {CODE_LEN} digits."})
                if len(set(code)) == 1 or code in "0123456789012345" or code in "9876543210987654":
                    return self.json_reply(400, {"error": "Pick something harder to guess than repeated or counting digits."})
                for other in cfg["members"]:
                    oh = st.phone(other["id"]).get("code_hash")
                    if other["id"] != m["id"] and oh and check_secret(code, oh):
                        return self.json_reply(400, {"error": "That code is taken. Pick another."})
                kw.update(code_hash=hash_secret(code), must_change=False)
            if d.get("phones") is not None:
                raw = d.get("phones") if isinstance(d.get("phones"), list) else re.split(r"[,;\n]+", str(d.get("phones")))
                phones = []
                for x in raw:
                    if not str(x).strip():
                        continue
                    n = e164(x)
                    if not n:
                        return self.json_reply(400, {"error": f"{str(x).strip()[:20]!r} isn't a US or Canada phone number."})
                    if n not in phones:
                        phones.append(n)
                kw["phones"] = phones[:4]
            if d.get("any_phone") is not None:
                if m["role"] != "adult":
                    return self.json_reply(400, {"error": "children's codes work only from their own phones"})
                kw["any_phone"] = bool(d.get("any_phone"))
            if not kw:
                return self.json_reply(400, {"error": "nothing to change"})
            st.set_phone(m["id"], me["id"], **kw)
            return self.json_reply(200, {"ok": True})
        if path == "/frontdoor/api/devices/revoke":
            if not mine_or_child:
                return self.json_reply(403, {"error": "not yours to sign out"})
            st.revoke_device(m["id"], str(d.get("device") or "")[:16])
            signed_out(m, str(d.get("device") or "")[:16])
            return self.json_reply(200, {"ok": True})
        return self.json_reply(404, {"error": "no such thing"})

    def hub_setup(self, me):
        """2.1.0: the household's connections, from the first person's Jarvis (settings_link.py): a key is only ever "set". For masters."""
        cfg = self.server.cfg
        if not is_master(cfg, me):
            return self.json_reply(403, {"error": "only a master sees how the hub is set up"})
        first = cfg["members"][0]
        try:
            conn = http.client.HTTPConnection("127.0.0.1", int(first["port"]), timeout=15)
            conn.request("GET", "/api/hub/setup?" + urllib.parse.urlencode([("who", m["name"]) for m in cfg["members"]]),
                         headers={"X-Jarvis-Door": first["secret"], "Accept": "application/json"})
            r = conn.getresponse()
            d = json.loads(r.read() or b"{}")
            conn.close()
            if r.status != 200:
                raise ValueError
            return self.json_reply(200, {"items": d["items"], "backup": d["backup"]})
        except (OSError, ValueError, KeyError, http.client.HTTPException):
            return self.json_reply(502, {"error": f"{first['name']}'s Jarvis isn't answering, so the connections can't be shown."})

    def hub_health(self, me):
        """1.27.0: how the hub's parts are doing, from the first person's Jarvis (health_link.py), plus who is running. For
        masters; in a family without any, the first person."""
        cfg = self.server.cfg
        if not brain_keeper(cfg, me):
            return self.json_reply(403, {"error": "only a master sees the hub's health"})
        first = cfg["members"][0]
        rows, at = [], time.time()
        fresh = "fresh=1" in urllib.parse.urlsplit(self.path).query
        try:
            conn = http.client.HTTPConnection("127.0.0.1", int(first["port"]), timeout=25)
            conn.request("GET", "/api/health" + ("?fresh=1" if fresh else ""), headers={"X-Jarvis-Door": first["secret"], "Accept": "application/json"})
            r = conn.getresponse()
            d = json.loads(r.read() or b"{}")
            conn.close()
            if r.status == 200:
                rows, at = d.get("checks") or [], d.get("at") or at
            else:
                rows = [{"id": "hub", "label": "Hub", "state": "warn", "detail": str(d.get("error") or f"answered {r.status}")[:200]}]
        except (OSError, ValueError, http.client.HTTPException) as e:
            rows = [{"id": "hub", "label": "Hub", "state": "fail", "detail": f"{first['name']}'s Jarvis isn't answering ({e.__class__.__name__}), "
                                                                             "so the rest could not be checked"}]
        down = [m["name"] for m in cfg["members"] if not up(m)]
        rows.append({"id": "people", "label": "Everyone's Jarvis", "state": "fail" if down else "ok",
                     "detail": ("not answering: " + ", ".join(down)) if down else f"{len(cfg['members'])} running"})
        return self.json_reply(200, {"checks": rows, "at": at})

    # -- the brain shelf (1.17.0)
    def brain_routes(self, path, me):
        cfg, st = self.server.cfg, self.server.store
        if not brain_keeper(cfg, me):
            return self.json_reply(403, {"error": "only a master sets the family's brains"})
        if not st.brains_ready():
            return self.json_reply(200 if self.command == "GET" else 409, {
                "enabled": False, "error": "The brain shelf needs the family database. Run sudo ./deploy/install.sh once more on the server."})
        if path == "/frontdoor/api/brains" and self.command in ("GET", "HEAD"):
            shelf = st.shelf()
            fam = st.brain_access("*") or {}
            people = []
            for m in cfg["members"]:
                names, default = brainshelf.for_person(shelf, st.brain_access(m["id"]), m["role"], fam.get("default"))
                people.append({"id": m["id"], "name": m["name"], "role": m["role"], "brains": names, "default": default})
            return self.json_reply(200, {"enabled": True, "brains": [dict(brainshelf.public(b), name=n) for n, b in shelf.items()],
                                         "people": people, "family_default": fam.get("default"), "money": {"month": money.month(), "limits": fam.get("money") or {}, "spent": st.spent(money.month())}, "jobs": [{"id": j, "label": label, "brain": n if (n := (fam.get("jobs") or {}).get(j)) in shelf else "",
                                                                                                    "best": brainshelf.best(shelf, j, brainstream.is_cloud), "grades": {b: brainshelf.grade(shelf[b], j).get("grade", "") for b in shelf}} for j, label in brainshelf.JOB_NAMES.items()]})
        d = self.read_json() if self.command == "POST" else None
        if d is None:
            return self.json_reply(400, {"error": "send JSON"})
        try:
            if path == "/frontdoor/api/brains/save":
                name = brainshelf.clean_name(d.get("name"))
                shelf = st.shelf()
                st.set_brain(name, brainshelf.clean_brain(d, shelf.get(name)), me["id"])
                if not (st.brain_access("*") or {}).get("default"):
                    st.set_brain_access("*", {**(st.brain_access("*") or {}), "default": name}, me["id"])
            elif path == "/frontdoor/api/brains/grade":            # the result of a check, for everybody who uses that brain
                name, shelf = str(d.get("name") or ""), st.shelf()
                g = brainshelf.clean_grades(d.get("grades"))
                if name not in shelf or g["mark"] != brainshelf.mark(shelf[name]):
                    return self.json_reply(409, {"error": "That result belongs to another model."})
                st.set_brain(name, dict(shelf[name], grades=g), me["id"])
            elif path == "/frontdoor/api/brains/job":              # which brain does which job. One that did badly in its check only with "force"
                job, name, shelf = str(d.get("job") or ""), str(d.get("brain") or ""), st.shelf()
                if job not in brainshelf.JOB_NAMES or (name and name not in shelf):
                    return self.json_reply(400, {"error": "Choose a brain from the shelf."})
                if name and d.get("force") is not True and brainshelf.refused(shelf[name], job):
                    return self.json_reply(409, {"error": brainshelf.refused(shelf[name], job), "refused": True})
                st.set_job(job, name, me["id"])
            elif path == "/frontdoor/api/brains/money":            # the most that paid ones may cost in a month
                who, typed = str(d.get("member") or "*"), str(d.get("limit") if d.get("limit") is not None else "").strip()
                if who != "*" and not member(cfg, who):
                    return self.json_reply(404, {"error": "no such person"})
                if typed and money.amount(typed) is None:
                    return self.json_reply(400, {"error": "Type an amount in dollars, for example 20. Empty: no limit."})
                st.set_money(who, money.amount(typed) if typed else None, me["id"])
            elif path == "/frontdoor/api/brains/remove":
                name = str(d.get("name") or "")
                shelf = st.shelf()
                if name not in shelf:
                    return self.json_reply(404, {"error": "no such brain"})
                if len(shelf) == 1:
                    return self.json_reply(400, {"error": "Keep at least one brain on the shelf."})
                fam = st.brain_access("*") or {}
                users = [m["name"] for m in cfg["members"]
                         if brainshelf.for_person(shelf, st.brain_access(m["id"]), m["role"], fam.get("default"))[1] == name]
                if users or fam.get("default") == name:
                    who = ", ".join(users) or "someone added later"
                    return self.json_reply(400, {"error": f"{name} is the default brain for {who}. Choose another default first."})
                st.remove_brain(name)
            elif path == "/frontdoor/api/brains/access":
                shelf = st.shelf()
                who = str(d.get("member") or "")
                m = member(cfg, who) if who != "*" else {"id": "*", "role": "adult", "name": "someone added later"}
                if not m:
                    return self.json_reply(404, {"error": "no such person"})
                default = str(d.get("default") or "")
                if default not in shelf:
                    return self.json_reply(400, {"error": "Choose a default brain from the shelf."})
                was = (st.brain_access(m["id"]) or {}).get("default")
                if default != was and d.get("force") is not True and brainshelf.refused(shelf[default], "talk"):
                    return self.json_reply(409, {"error": brainshelf.refused(shelf[default], "talk"), "refused": True})
                names = [n for n in (d.get("brains") or []) if n in shelf] if isinstance(d.get("brains"), list) else []
                if default not in names:
                    names.insert(0, default)
                if m["role"] == "child":
                    names = [default]                       # children stay on their default
                st.set_brain_access(m["id"], {"brains": names, "default": default} if m["id"] != "*" else {**(st.brain_access("*") or {}), "default": default}, me["id"])
            else:
                return self.json_reply(404, {"error": "no such thing"})
        except brainshelf.ShelfError as e:
            return self.json_reply(400, {"error": str(e)})
        st.publish_brains()
        print(f"[door] {me['id']} changed the family's brains ({path.rsplit('/', 1)[-1]})", flush=True)
        return self.json_reply(200, {"ok": True})

    def ask_change(self, me, d):
        """A master asks for someone to be added, renamed, removed or made adult/child. The front door cannot do it (it
        has no root): what is asked is checked here, written as one small file, and root's helper checks it again and
        does it. -> 202 with the request's id; the page then reads /frontdoor/api/change until it is done."""
        cfg = self.server.cfg
        if not is_master(cfg, me):
            return self.json_reply(403, {"error": "only a master can change who is in the family"})
        state = change_state(cfg, getattr(self.server, "cfg_path", None))
        if not state["on"]:
            return self.json_reply(409, {"error": "Changing the family from this page isn't switched on. At the server: "
                                                  "sudo ./deploy/setup.sh family --page-changes on"})
        if state["pending"]:
            return self.json_reply(409, {"error": "Another change is still being made. Try again in a minute."})
        action, members = d.get("action"), cfg["members"]
        req = {"id": secrets.token_hex(6), "action": action, "by": me["id"]}
        bad_name = "A name is letters, digits, spaces and ' - . (up to 24), starting with a letter."

        def taken(name, but=None):
            return any(x is not but and (x["name"].lower() == name.lower() or x["id"] == name_id(name)) for x in members)

        if action == "add":
            name, role = valid_name(d.get("name")), d.get("role")
            if not name:
                return self.json_reply(400, {"error": bad_name})
            if role not in ("adult", "child"):
                return self.json_reply(400, {"error": "Choose adult or child."})
            if taken(name):
                return self.json_reply(400, {"error": f"There is already a {name} in the family (or a name too close to it)."})
            if len(members) >= MAX_MEMBERS:
                return self.json_reply(400, {"error": f"A family here is at most {MAX_MEMBERS} people."})
            req.update(name=name, role=role)
        elif action == "key":                              # 2.1.0: a push relay key; root's helper takes it to the relay
            key = relay_key(d.get("key"))
            if not key:
                return self.json_reply(400, {"error": "That is not a key: it looks like HEARTH-XXXXX-XXXXX-XXXXX-XXXXX."})
            req["key"] = key
        elif action == "backup":                           # 2.1.0
            if d.get("state") not in ("on", "off"):
                return self.json_reply(400, {"error": "Choose on or off."})
            req["state"] = d["state"]
        elif action == "setting":                          # 2.1.0: root's helper hands it to hub_settings.py, which knows and checks each one
            v = d.get("values") if isinstance(d.get("values"), dict) else {}
            if not re.fullmatch(r"[a-z]{2,16}", str(d.get("item") or "")) or not all(isinstance(x, (str, bool)) for x in v.values()):
                return self.json_reply(400, {"error": "There is no such setting."})
            if len(json.dumps(v)) > 5500:
                return self.json_reply(400, {"error": "That is too long."})
            req.update(item=d["item"], values=v, anyway=d.get("anyway") is True, clear=d.get("clear") is True)
        elif action in ("rename", "role", "remove", "house", "app"):
            m = member(cfg, d.get("member"))
            if not m:
                return self.json_reply(404, {"error": "no such person"})
            req["member"] = m["id"]
            if action == "rename":
                name = valid_name(d.get("name"))
                if not name:
                    return self.json_reply(400, {"error": bad_name})
                if name == m["name"]:
                    return self.json_reply(400, {"error": "That is already their name."})
                if taken(name, but=m):
                    return self.json_reply(400, {"error": f"There is already a {name} in the family (or a name too close to it)."})
                req["name"] = name
            elif action == "role":
                role = d.get("role")
                if role not in ("adult", "child") or role == m["role"]:
                    return self.json_reply(400, {"error": "Choose adult or child."})
                if role == "child" and m is members[0]:
                    return self.json_reply(400, {"error": f"{m['name']} is the first person in the family and stays an adult."})
                if role == "child" and is_master(cfg, m):
                    return self.json_reply(400, {"error": f"{m['name']} is a master. A child can't be one: take that away at the server first."})
                req["role"] = role
            elif action == "house":                         # 1.14.0: the household's Home Assistant link, on or off for them
                if d.get("house") not in ("on", "off"):
                    return self.json_reply(400, {"error": "Choose on or off."})
                if m is members[0]:
                    return self.json_reply(400, {"error": f"{m['name']} is the first person in the family: the house's "
                                                          "Home Assistant link is the one in their Jarvis."})
                req["house"] = d["house"]
            elif action == "app":                           # 1.29.0: one of the household's app connections, on or off for them
                if d.get("state") not in ("on", "off"):
                    return self.json_reply(400, {"error": "Choose on or off."})
                if d.get("app") not in [a["id"] for a in family_apps(cfg)]:
                    return self.json_reply(400, {"error": "That app connection is not set up on this hub."})
                if m is members[0]:
                    return self.json_reply(400, {"error": f"{m['name']} is the first person in the family: the household's "
                                                          "app connections are the ones in their Jarvis."})
                req["app"], req["state"] = d["app"], d["state"]
            else:
                if m is members[0]:
                    return self.json_reply(400, {"error": f"{m['name']} is the first person in the family and can't be removed."})
                if m["id"] == me["id"]:
                    return self.json_reply(400, {"error": "You can't remove yourself."})
                if " ".join(str(d.get("confirm") or "").split()).lower() != m["name"].lower():
                    return self.json_reply(400, {"error": f"Type {m['name']} to confirm."})
        else:
            return self.json_reply(400, {"error": "no such change"})
        request, _ = change_paths(cfg, getattr(self.server, "cfg_path", None))
        tmp = request + ".tmp"
        try:
            fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(req, f)
            os.replace(tmp, request)
        except OSError as e:
            return self.json_reply(500, {"error": f"The request could not be left for the server ({e.__class__.__name__})."})
        if action == "remove":                               # signed out at once; the rest is root's
            try:
                self.server.store.revoke(member_id=req["member"])
                drop_pairs(req["member"])
            except Exception as e:  # noqa: BLE001
                print(f"[door] could not sign {req['member']} out: {e}", flush=True)
        print(f"[door] {me['id']} asked: {action} {req.get('member') or req.get('name')} {req.get('house') or req.get('item') or ''}".rstrip(), flush=True)
        return self.json_reply(202, {"ok": True, "id": req["id"]})

    # -- the pass-through to a person's Jarvis
    def proxy(self, m, path_qs, inject=False, session="", most=MAX_BODY):
        body = getattr(self, "_body", None) if getattr(self, "_body_for", None) is self.headers else None
        if body is None:                                   # (a keep-alive connection reuses this handler: never an old body)
            n = self.body_length()
            if n > most:
                return self.json_reply(413, {"error": "that is too big"})
            body = self.take_body(n)
            self._read_for = self.headers
            if body is None:
                return None                                # it never arrived whole: nothing is passed on
        headers = {k: v for k, v in self.headers.items() if k.lower() not in HOP and k.lower() not in
                   ("cookie", "x-jarvis-door", "x-jarvis-session", "x-real-ip", "x-forwarded-for", "x-forwarded-proto", "forwarded",
                    "accept-encoding", "authorization")
                   and access_link.passes_on(k)}
        if inject and self.command == "GET" and "text/html" in str(self.headers.get("Accept") or ""):
            # a page depends on who is signed in (and whose Jarvis they are viewing): never answer it from the cache
            headers = {k: v for k, v in headers.items() if k.lower() not in ("if-none-match", "if-modified-since")}
        if self.command == "GET" and "gzip" in str(self.headers.get("Accept-Encoding") or "").lower():
            headers["Accept-Encoding"] = "gzip"            # 2.5.0: scripts come packed (never a page: this door writes into those)
        cookies = [c for c in str(self.headers.get("Cookie") or "").split(";") if c.strip() and not c.strip().startswith(COOKIE + "=")]
        if cookies:
            headers["Cookie"] = ";".join(cookies).strip()
        ip = self.client_ip()
        headers.update({"X-Jarvis-Door": m["secret"], "X-Real-IP": ip, "X-Forwarded-For": ip,
                        "X-Forwarded-Proto": "https" if self.https() else "http"})
        if session:                                        # which sign-in this is, so a phone signed out later gets no more notifications
            headers["X-Jarvis-Session"] = session
        if self.via_access():                              # tells the person's Jarvis this outside address passed
            headers["X-Jarvis-Access"] = self.via_access()  # Cloudflare Access (believed only with the door's secret)
        if body:
            headers["Content-Length"] = str(len(body))
        try:
            conn = http.client.HTTPConnection("127.0.0.1", int(m["port"]), timeout=330)
            conn.request(self.command, path_qs, body=body or None, headers=headers)
            r = conn.getresponse()
        except (OSError, http.client.HTTPException) as e:
            return self.json_reply(502, {"error": f"{m['name']}'s Jarvis isn't answering right now ({e.__class__.__name__}). "
                                                  "Try again in a minute.", "code": "jarvis_down"})
        ctype = r.getheader("Content-Type") or ""
        out_headers = [(k, v) for k, v in r.getheaders() if k.lower() not in HOP]
        page = inject and self.command == "GET" and ctype.startswith("text/html") and r.status == 200 and "sandbox" not in (r.getheader("Content-Security-Policy") or "")      # (a sealed room refuses it)
        if page:
            data = r.read()
            conn.close()
            tag = b'<script src="/frontdoor/me.js?v=' + secrets.token_hex(6).encode() + b'"></script>'
            data = re.sub(rb"(<head[^>]*>)", lambda mm: mm.group(1) + tag, data, count=1) if b"<head" in data else tag + data
            self.send_response(r.status)
            for k, v in out_headers:
                if k.lower() not in ("cache-control", "etag", "last-modified", "expires"):
                    self.send_header(k, v)
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            return None
        length = r.getheader("Content-Length")
        self.send_response(r.status)
        for k, v in out_headers:
            self.send_header(k, v)
        if r.status in (204, 304) or 100 <= r.status < 200:
            # no body at all: a chunked "0" here is an invalid response (the browser's cache check after navigating
            # back from the Settings page got 304s and failed every script it had cached)
            self.end_headers()
            r.read()
            conn.close()
            return None
        if length is not None:
            self.send_header("Content-Length", length)
        else:
            self.send_header("Transfer-Encoding", "chunked")
        self.end_headers()
        try:
            if self.command == "HEAD":
                return None
            passed = 0
            while True:
                chunk = r.read1(65536)
                if not chunk:
                    break
                passed += len(chunk)
                if length is not None:
                    self.wfile.write(chunk)
                else:
                    self.wfile.write(b"%x\r\n%s\r\n" % (len(chunk), chunk))
                self.wfile.flush()
            if length is None:
                self.wfile.write(b"0\r\n\r\n")
            elif passed < int(length):
                self.close_connection = True               # it stopped in the middle (a restart): say so, or the browser waits for the rest
        except (OSError, http.client.HTTPException):
            self.close_connection = True
        finally:
            conn.close()
        return None


def limits_from(allowed):
    """The five yes/no switches there were before 2.5.0 (a page that is still open from then sends them)."""
    return kid_limits.kept({k: "allow" if allowed.get(k) else "off" for k in ("send", "spend", "secure", "home", "web")})


def change_levels(lim, changes):
    """-> what to keep for a child after a grown-up changed some switches, or None when that isn't a choice there is."""
    if not isinstance(changes, dict) or not changes or any(
            k not in kid_limits.KEYS or v not in kid_limits.LEVELS or (v == "ask" and k not in kid_limits.CAN_ASK) for k, v in changes.items()):
        return None
    until = kid_limits.clean_until((lim or {}).get("until"))
    return kid_limits.kept({**kid_limits.levels_of(lim), **changes}, {k: t for k, t in until.items() if k not in changes})


def tell_copy(m, path, body):
    """A word from the sign-in to one person's own copy, in the background."""
    def go():
        try:
            c = http.client.HTTPConnection("127.0.0.1", int(m["port"]), timeout=10)
            c.request("POST", path, body=json.dumps(body), headers={"X-Jarvis-Door": m["secret"], "Content-Type": "application/json"})
            c.getresponse().read()
            c.close()
        except (OSError, http.client.HTTPException):
            print(f"[door] {m['id']}'s copy was not told ({path})", flush=True)
    threading.Thread(target=go, daemon=True, name="tell").start()


def asks():
    """The children's questions that are still open, the newest first."""
    now = time.time()
    with ASK_LOCK:
        for k in [k for k, v in ASKS.items() if now - v["t"] > ASK_LASTS]:
            ASKS.pop(k)
        return sorted(({"id": k, **v} for k, v in ASKS.items()), key=lambda v: -v["t"])


def child_asks(cfg, store, m, feature, what):
    """A child's own copy asks for a feature. -> (answer, HTTP code)"""
    if m["role"] != "child" or feature not in kid_limits.CAN_ASK:
        return {"error": "no"}, 403
    lim = store.limits(m["id"])
    if kid_limits.level(kid_limits.effective(lim if lim is not None else DEFAULT_CHILD_LIMITS), feature) != "ask":
        return {"error": "That was changed a moment ago. Try it again in a minute."}, 200
    adults, now = [a for a in cfg["members"] if a["role"] == "adult"], time.time()
    asks()
    with ASK_LOCK:
        if any(v["member"] == m["id"] and v["feature"] == feature for v in ASKS.values()):
            return {"waiting": True}, 200
        ASK_LATELY[m["id"]] = [t for t in ASK_LATELY.get(m["id"], []) if now - t < 3600]
        if len(ASK_LATELY[m["id"]]) >= 20:
            return {"error": "You've asked a lot this hour. Ask a grown-up yourself."}, 200
        ASK_LATELY[m["id"]].append(now)
        key = secrets.token_hex(8)
        ASKS[key] = {"member": m["id"], "feature": feature, "what": re.sub(r"[\x00-\x1f]+", " ", str(what or ""))[:120], "t": now}
    for a in adults:
        tell_copy(a, "/kid_ask", {"id": key, "child": m["name"], "feature": feature, "what": ASKS[key]["what"]})
    print(f"[door] {m['id']} asked the grown-ups for {feature}", flush=True)
    return {"ok": True, "asked": [a["name"] for a in adults]}, 200


def answer_child(cfg, store, by, key, yes):
    """A grown-up's yes or no. The first one counts. -> (answer, HTTP code)"""
    if by["role"] != "adult":
        return {"error": "a grown-up answers that"}, 403
    asks()
    with ASK_LOCK:
        q = ASKS.pop(str(key or ""), None)
        m = member(cfg, q["member"]) if q else None
        if not m or m["role"] != "child":
            done = ANSWERED.get(str(key or ""))
            return {"error": f"{done['by']} already said {'yes' if done['yes'] else 'no'} to that." if done else "That was answered already, or it is too old.", **(done or {})}, 404
        if yes:
            try:
                lim = store.limits(m["id"])
                lim = lim if lim is not None else DEFAULT_CHILD_LIMITS
                until = {**kid_limits.clean_until(lim.get("until")), q["feature"]: time.time() + 60 * kid_limits.minutes(q["feature"])}
                store.set_limits(m["id"], kid_limits.kept(kid_limits.levels_of(lim), until), by["id"])
            except Exception as e:  # noqa: BLE001 - the database is away: the child has nothing, so the question stands as it did
                ASKS[str(key)] = q
                print(f"[door] a yes to {m['id']} could not be kept: {type(e).__name__}", flush=True)
                return {"error": "That could not be saved just now, so nothing has changed. Try it again in a moment."}, 503
        ANSWERED[str(key)] = {"by": by["name"], "yes": bool(yes)}
        for old in list(ANSWERED)[:-50]:
            ANSWERED.pop(old)
    tell_copy(m, "/kid_answer", {"feature": q["feature"], "yes": bool(yes), "by": by["name"]})
    for a in cfg["members"]:
        if a["role"] == "adult" and a["id"] != by["id"]:
            tell_copy(a, "/kid_done", {"id": str(key), "by": by["name"], "yes": bool(yes)})
    print(f"[door] {by['id']} said {'yes' if yes else 'no'} to {m['id']} ({q['feature']})", flush=True)
    return {"ok": True}, 200


def webguard_read_ok(method, path, headers):
    """May this be read? A web page on another site, or another service under the same domain, could load graph-data.js or
    me.js as a script and so read the notes' titles and the family's name with the visitor's own sign-in (2.0.3). Browsers say
    where a request comes from; opening a link to Jarvis is fine, and a built app in its sandbox may load its own files."""
    site = str(headers.get("Sec-Fetch-Site") or "").strip().lower()
    return (method not in ("GET", "HEAD") or site in ("", "none", "same-origin") or path.startswith("/mission_app/")
            or str(headers.get("Sec-Fetch-Mode") or "").strip().lower() == "navigate")


def signed_out(m, session=None):
    """A phone was signed out (or, without session, all of this person's were): their Jarvis must stop sending it
    notifications, which carry what Jarvis says (2.0.3: until then a stolen phone that had been signed out still got them).
    In the background, and again for a while if their Jarvis is restarting."""
    def go():
        for wait in (0, 5, 30, 120, 300):
            time.sleep(wait)
            try:
                c = http.client.HTTPConnection("127.0.0.1", int(m["port"]), timeout=10)
                c.request("POST", "/api/v1/devices/signed-out", body=json.dumps({"session": session or "*"}),
                          headers={"X-Jarvis-Door": m["secret"], "Content-Type": "application/json"})
                ok = c.getresponse().status in (200, 404)
                c.close()
                if ok:
                    return
            except (OSError, http.client.HTTPException):
                pass
        print(f"[door] {m['id']}'s Jarvis was not told about a signed-out phone", flush=True)
    threading.Thread(target=go, daemon=True, name="signed out").start()


_UP = {}


def up(m):
    """Is this person's Jarvis answering? (cached 15 s)"""
    now = time.time()
    hit = _UP.get(m["id"])
    if hit and now - hit[1] < 15:
        return hit[0]
    ok = False
    try:
        c = http.client.HTTPConnection("127.0.0.1", int(m["port"]), timeout=2)
        c.request("GET", "/api/relay", headers={"X-Jarvis-Door": m["secret"]})
        ok = c.getresponse().status == 200
        c.close()
    except OSError:
        ok = False
    _UP[m["id"]] = (ok, now)
    return ok


def serve(cfg_path=None):
    cfg = load_cfg(cfg_path)
    store = Store(cfg, cfg_path)
    try:
        store.share_pronouns(cfg["members"])
    except Exception as e:  # noqa: BLE001 - never a reason not to open the door
        print(f"[door] pronouns not shared: {str(e)[:120]}", flush=True)
    host, port = cfg.get("host", "0.0.0.0"), int(cfg.get("port", 4700))
    httpd = webguard.Server((host, port), Door)
    httpd.cfg, httpd.store, httpd.cfg_path = cfg, store, cfg_path
    try:                                       # everyone's own copy of their brains, in case someone was added or renamed
        store.publish_brains()
    except Exception as e:  # noqa: BLE001 - the sign-in must come up even if the shelf can't be read
        print(f"[door] could not publish the family's brains: {e}", flush=True)
    names = ", ".join(f"{m['name']} ({m['role']}, :{m['port']})" for m in cfg["members"])
    print(f"Jarvis front door for the {cfg.get('family')} family on http://{host}:{port}  "
          f"({'family database' if store.pg else 'accounts file'}): {names}", flush=True)
    httpd.serve_forever()


if __name__ == "__main__":
    serve(sys.argv[1] if len(sys.argv) > 1 else None)
