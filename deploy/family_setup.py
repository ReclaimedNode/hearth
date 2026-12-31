#!/usr/bin/env python3
"""Set up (or upgrade) a FAMILY: one sign-in at the usual address, a private Jarvis for each person.

    sudo ./deploy/install.sh --family "Sam:adult,Riley:adult,Casey:child,Quinn:child" [--family-name Smith]
    sudo ./deploy/install.sh                      (later upgrades: every family member's Jarvis is upgraded too)

What it does (as root, from the unpacked release; idempotent, so running it again only adds what is missing):
  * the FIRST person keeps the Jarvis that is already installed (/opt/knowledge-galaxy: its notes, memory, database,
    sign-ins); it moves to 127.0.0.1:4701. Everyone else gets /opt/jarvis-<id> on 4702, 4703, ..., each with its own
    Linux user (folders readable by that user only), its own database and database login on the household's Postgres,
    and a fresh notes folder.
  * the family database (jarvis_family): family notes, the sign-in accounts (passphrase hashes only) and children's
    limits. Adults' Jarvis get a read-write login, children's a read-only one that can see only the family notes and
    limits (never the accounts).
  * the front door (/opt/jarvis-family, user jarvis-door) on port 4700, where a reverse proxy already points.
  * a one-time setup code for each person who has no passphrase yet, printed once at the end.
Database logins and passwords are made here with secrets.token_urlsafe and written straight into each person's config;
nobody types or sees them. Needs the hub's database login to be allowed to create databases and logins (CREATEDB,
CREATEROLE), which deploy/sections/FAMILY.md shows how to grant once.

Changing the family afterwards (1.10.0), from the git clone:  sudo ./deploy/setup.sh family ...
    --show                          who is in the family, who is a master, whether the Settings page may change it
    --master NAME / --unmaster NAME a master may reset anyone's passphrase and phone code, sign out anyone's devices
                                    and (with --page-changes on) add, rename and remove people on the Settings page
    --page-changes on|off           let masters change the family from the Settings page (root's helper: family_change.py)
    --add "Name:child"   --rename NAME "New Name"   --role NAME adult|child   --remove NAME
    --house NAME on|off   (1.14.0) give NAME's Jarvis the household's Home Assistant link, or take it away
    --app NAME APP on|off (1.29.0) give NAME's Jarvis one of the household's app connections (mcp.servers.APP in the
                          first person's config.json, God's Eye View for one), or take it away. Never chosen: grown-ups
                          have every one, children none.
Removing someone switches their Jarvis off, signs them out and MOVES their folder to /var/lib/jarvis-family/archive.

Root keeps its own record of the family in /etc/jarvis-family.json. The front door's family.json is written FROM it
and never trusted back: the front door's own user can write that folder, and it faces the network.
"""
import argparse
import json
import os
import pwd
import re
import secrets
import shutil
import stat
import subprocess
import tempfile
import sys
import time

sys.dont_write_bytecode = True      # run as root from the unpacked folder: leave no root-owned __pycache__ behind in it
HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.dirname(HERE)
sys.path.insert(0, SRC)
import famdb  # noqa: E402
import frontdoor  # noqa: E402
import hub_names  # noqa: E402
import demo_mode  # noqa: E402
import pgwire  # noqa: E402

DOOR_FILES = ("frontdoor.py", "languard.py", "hub_home.py", "pgwire.py", "famdb.py", "access_link.py", "brainshelf.py", "brainstream.py", "money.py", "standby.py", "kid_limits.py", "qrcode_svg.py", "webguard.py", "name_link.py", "hub_names.py", "demo_mode.py")   # everything the front door imports
HUB = "/opt/knowledge-galaxy"
BASE = hub_names.BASE                         # "hearth", or "jarvis" on a hub installed before 2.3.0
FAMILY_DIR = hub_names.FAMILY_DIR
FAMILY_JSON = os.path.join(FAMILY_DIR, "family.json")
DOOR_USER = hub_names.DOOR_USER
FIRST_PORT = 4701
RECORD = hub_names.RECORD            # root's own record: who is in the family, who is a master (0600 root)
HOME_BASE = hub_names.HOME_BASE               # everyone but the first person: /opt/hearth-<id>
STATE_DIR = hub_names.FAMILY_STATE          # status.json (what the last page request did), last.log, archive/
UNIT_DIR = "/etc/systemd/system"
SQLITE_DIR = "/var/lib/hearth-family"         # 1.23.0, no Postgres: door/door.db (front door only), shared/shared.db
CHANGE = {"conf": f"/etc/{BASE}-family-change.conf", "script": f"/usr/local/sbin/{BASE}-family-change",
          "service": f"{BASE}-family-change.service", "path": f"{BASE}-family-change.path"}
MAX_MEMBERS = 12
FAMDB, RW, RO = f"{BASE}_family", f"{BASE}_family_rw", f"{BASE}_family_ro"      # with PostgreSQL: the family's database and its two logins
ID_RE = re.compile(r"^[a-z0-9]{1,24}$")
SECRET_RE = re.compile(r"^[A-Za-z0-9_-]{20,128}$")
CODE_FILES = (".py",)
CODE_DIRS = ("viewer", "agent", "deploy", "tests", "workshop")
SKIP = {"__pycache__", "data", "logs", "notes", "voice-cache", ".cache", ".venv", "family-notes", ".sync-trash"}


def sqlite_paths(base=None):
    base = base or SQLITE_DIR
    return {"door_dir": os.path.join(base, "door"), "shared_dir": os.path.join(base, "shared"),
            "door": os.path.join(base, "door", "door.db"), "shared": os.path.join(base, "shared", "shared.db")}


def sqlite_blocks(paths, role):
    """The "database" blocks: a member's (read-write for adults, read-only for children) and the front door's."""
    member = {"url": "sqlite://" + paths["shared"]}
    if role != "adult":
        member["readonly"] = True
    return member, {"url": "sqlite://" + paths["door"], "attach": paths["shared"]}


def sqlite_setup(wanted, door_user, paths=None, setfacl=None):
    """The family's SQLite files and who may open them. Run on every full setup, so a removed person loses access.
    door/ and door.db: the front door's user only (0700 / 0600, no ACL). shared/ and shared.db: owned by the front door,
    adults read and write, children read only, nobody else (POSIX ACLs, also as the folder's default for SQLite's
    journal files)."""
    paths = paths or sqlite_paths()
    setfacl = setfacl or shutil.which("setfacl")
    if not setfacl:
        raise SystemExit("setfacl is missing: install the acl package (the family's SQLite files need it)")
    du = pwd.getpwnam(door_user)
    base = os.path.dirname(paths["door_dir"])
    os.makedirs(base, exist_ok=True)
    os.chown(base, 0, 0)
    os.chmod(base, 0o755)
    for d in (paths["door_dir"], paths["shared_dir"]):
        os.makedirs(d, exist_ok=True)
        os.chown(d, du.pw_uid, du.pw_gid)
        os.chmod(d, 0o700)
    import family_link
    sh = famdb.connect({"url": "sqlite://" + paths["shared"]})            # the tables (made here, then handed over)
    try:
        sh.run(family_link.SCHEMA)
        for q in frontdoor.Store.SCHEMA:
            if famdb.create_target(q) in famdb.SHARED_TABLES:
                sh.run(q)
    finally:
        sh.close()
    d = famdb.connect({"url": "sqlite://" + paths["door"], "attach": paths["shared"]})
    try:
        for q in frontdoor.Store.SCHEMA:
            d.run(q)
    finally:
        d.close()
    for f in (paths["door"], paths["shared"]):
        os.chown(f, du.pw_uid, du.pw_gid)
        os.chmod(f, 0o600)
    run([setfacl, "-b", paths["door_dir"], paths["door"]])                 # the front door's alone
    acl, dflt = [], [f"d:u:{door_user}:rwX"]
    for m in wanted:
        perm = "rwX" if m["role"] == "adult" else "rX"
        acl.append(f"u:{m['user']}:{perm}")
        dflt.append(f"d:u:{m['user']}:{perm}")
    run([setfacl, "-b", paths["shared_dir"], paths["shared"]])             # start clean: a removed person is out
    run([setfacl, "-m", ",".join(acl + dflt), paths["shared_dir"]])
    run([setfacl, "-m", ",".join(acl), paths["shared"]])
    for extra in os.listdir(paths["shared_dir"]):                          # a journal left behind: same rights
        f = os.path.join(paths["shared_dir"], extra)
        if f != paths["shared"] and os.path.isfile(f):
            run([setfacl, "-b", f], check=False)
            run([setfacl, "-m", ",".join(acl), f], check=False)
    return paths


def say(msg):
    print(f"\033[1m== {msg}\033[0m", flush=True)


def run(cmd, **kw):
    return subprocess.run(cmd, check=kw.pop("check", True), **kw)


def slug(name):
    s = re.sub(r"[^a-z0-9]", "", name.lower())[:24]
    if not s:
        raise SystemExit(f"can't make an id from the name {name!r}")
    return s


def parse_members(spec):
    out = []
    for part in [p.strip() for p in str(spec or "").split(",") if p.strip()]:
        name, _, role = part.partition(":")
        role = (role or "adult").strip().lower()
        if role not in ("adult", "child"):
            raise SystemExit(f"{part!r}: the role must be adult or child")
        name = " ".join(name.split())
        out.append({"id": slug(name), "name": name, "role": role})
    if not out:
        raise SystemExit('name the family: --family "Sam:adult,Riley:adult,Casey:child"')
    if out[0]["role"] != "adult":
        raise SystemExit("the first person (who keeps the Jarvis already installed) must be an adult")
    if len({m["id"] for m in out}) != len(out):
        raise SystemExit("two people would get the same id; use different names")
    return out


def load_json(path, default=None):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def read_plain(path, limit=2_000_000):
    """A file in a folder someone else can write, read as root: never through a link (a link to root's own files
    would be read and handed back), never a device or a pipe. -> text or None."""
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except OSError:
        return None
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            return None
        return os.read(fd, limit).decode("utf-8", "replace")
    finally:
        os.close(fd)


def load_untrusted(path, default=None):
    try:
        d = json.loads(read_plain(path) or "")
        return d if isinstance(d, dict) else default
    except ValueError:
        return default


def place_file(src, folder, name, mode=0o644):
    """One of root's files into a folder its user can write: made fresh under a name nobody can guess (never through a
    link left there), owned by root, then swapped in over whatever has that name."""
    tmp = os.path.join(folder, f".{name}.{secrets.token_hex(8)}")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0), 0o600)
    try:
        with os.fdopen(fd, "wb") as out, open(src, "rb") as f:
            shutil.copyfileobj(f, out)
            out.flush()
            os.fchmod(out.fileno(), mode)
            if os.geteuid() == 0:
                os.fchown(out.fileno(), 0, 0)
        os.replace(tmp, os.path.join(folder, name))
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def own_plain(path, uid, gid, mode):
    """Hand a plain file to its user (an accounts.json an older installer left root-owned). A link, or a file with a
    second name somewhere else, is left alone."""
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except OSError:
        return
    try:
        st = os.fstat(fd)
        if stat.S_ISREG(st.st_mode) and st.st_nlink == 1:
            os.fchown(fd, uid, gid)
            os.fchmod(fd, mode)
    finally:
        os.close(fd)


# ---------------------------------------------------------------- root's record of the family
def seen_name(name):
    """A name that is already in use, from before names were checked: kept unless it could break out of a line."""
    n = " ".join(str(name or "").split())[:40]
    return n if n and all(ch.isprintable() and ch not in "%\\" for ch in n) else None


def clean_member(m, strict_name=False):
    """One person from a file root does not trust, as root's record keeps them, or None. A home folder is never read
    from a file: it is worked out from the id."""
    if not isinstance(m, dict):
        return None
    mid, name = str(m.get("id") or "").lower(), (frontdoor.valid_name if strict_name else seen_name)(m.get("name"))
    try:
        port = int(m.get("port"))
    except (TypeError, ValueError):
        return None
    if not ID_RE.match(mid) or not name or not 1024 < port < 65536 or not SECRET_RE.match(str(m.get("secret") or "")):
        return None
    out = {"id": mid, "name": name, "role": "child" if str(m.get("role")).lower() == "child" else "adult",
           "port": port, "secret": str(m["secret"])}
    if seen_name(m.get("data_name")):
        out["data_name"] = seen_name(m["data_name"])
    if isinstance(m.get("house"), bool):              # 1.14.0: Home Assistant switched on or off for them (else: never chosen)
        out["house"] = m["house"]
    apps = clean_apps(m.get("apps"))                  # 1.29.0: app connections switched on or off for them (else: never chosen)
    if apps:
        out["apps"] = apps
    return out


APP_ID_RE = re.compile(r"^[a-z0-9_]{1,24}$")
APPS_MAX = 20


def clean_apps(apps):
    """A person's chosen app connections as read from a file: {id: True/False}, ids of the one allowed shape only."""
    if not isinstance(apps, dict):
        return {}
    return {k: v for k, v in list(apps.items())[:APPS_MAX] if isinstance(k, str) and APP_ID_RE.match(k) and isinstance(v, bool)}


def hub_apps(hub_cfg):
    """The household's own app connections: mcp.servers in the first person's config. -> [{"id", "name"}], no secrets."""
    out = []
    servers = ((hub_cfg or {}).get("mcp") or {}).get("servers")
    for sid, c in (servers.items() if isinstance(servers, dict) else []):
        sid = re.sub(r"[^a-z0-9_]+", "_", str(sid).lower()).strip("_")[:24]
        if not APP_ID_RE.match(sid) or not isinstance(c, dict):
            continue
        name = re.sub(r"[^\w .'-]", "", str(c.get("name") or sid))[:40].strip() or sid
        out.append({"id": sid, "name": name})
    return out[:APPS_MAX]


def app_allowed(m, sid):
    """Chosen on the Settings page (or --app), else by age: a grown-up has every app connection, a child none."""
    chosen = clean_apps(m.get("apps")).get(sid)
    return chosen if chosen is not None else m.get("role") != "child"


def apps_block(cfg, m):
    """1.29.0: a person's Jarvis is made from the first person's, app connections and their tokens included. Here the
    ones this person is not to have are taken out again. A child's limits stop "app tools" in general, but a
    connection can show a few of its tools to the brain directly, and those are not stopped by that: so for a child a
    connection is simply not there unless a master switched it on for them."""
    mcp = cfg.get("mcp")
    servers = mcp.get("servers") if isinstance(mcp, dict) else None
    if not isinstance(servers, dict):
        return cfg
    keep = {}
    for sid, c in servers.items():
        norm = re.sub(r"[^a-z0-9_]+", "_", str(sid).lower()).strip("_")[:24]
        if app_allowed(m, norm):
            keep[sid] = c
    mcp["servers"] = keep
    return cfg


def clean_record(d):
    members, ids, ports = [], set(), set()
    for m in (d or {}).get("members") or []:
        c = clean_member(m)
        if not c or c["id"] in ids or c["port"] in ports:
            raise SystemExit("the family's list of people is not readable (a person without a proper id, name, port or secret, "
                             f"or two with the same): {str(m)[:80]!r}")
        ids.add(c["id"])
        ports.add(c["port"])
        members.append(c)
    if members and members[0]["role"] != "adult":
        raise SystemExit("the first person in the family must be an adult")
    masters = [x for x in dict.fromkeys(str(i).lower() for i in (d or {}).get("masters") or [])
               if any(m["id"] == x and m["role"] == "adult" for m in members)]
    out = {"v": 1, "members": members, "masters": masters, "page_changes": bool((d or {}).get("page_changes"))}
    if (d or {}).get("db") in ("postgres", "sqlite", "files"):         # 1.23.0: where the family's shared data lives
        out["db"] = d["db"]
    if (d or {}).get("demo") is True:                                  # 2.4.0: a public demo hub (demo_mode.py)
        out["demo"] = True
    return out


def load_record():
    """Root's record. The first time (an upgrade from before 1.10.0) it is made from the front door's family.json,
    each person checked; after that family.json is only ever written."""
    if os.path.lexists(RECORD):
        d = load_untrusted(RECORD)
        if d is None:
            raise SystemExit(f"{RECORD} is not readable; it is root's record of the family (restore it or remove it)")
        return clean_record(d)
    d = load_untrusted(FAMILY_JSON, {}) or {}
    return clean_record({"members": d.get("members"), "masters": [], "page_changes": False})


def find(members, who):
    """A person by id or by name (as someone at the server types it)."""
    n = " ".join(str(who or "").split()).lower()
    return next((m for m in members if m["id"] == n or m["name"].lower() == n), None)


def plan(rec, a):
    """The changes asked for on the command line (or by the Settings page, through family_change.py), made to a copy of
    root's record. -> (record, removed people, ids whose Jarvis changed). Refuses what must not happen."""
    rec = json.loads(json.dumps(rec))
    members, removed, touched = rec["members"], [], []

    def taken(name, but=None):
        return any(m is not but and (m["name"].lower() == name.lower() or m["id"] == slug(name)) for m in members)

    def need(who):
        m = find(members, who)
        if not m:
            raise SystemExit(f"there is no {who!r} in the family")
        return m

    if a.add:
        name, _, role = a.add.partition(":")
        name, role = frontdoor.valid_name(name), (role or "adult").strip().lower()
        if not name:
            raise SystemExit("a name is letters, digits, spaces and ' - . (up to 24), starting with a letter")
        if role not in ("adult", "child"):
            raise SystemExit("the role must be adult or child")
        if not members:
            raise SystemExit('no family yet: sudo ./deploy/install.sh --family "Sam:adult,Riley:adult,Casey:child"')
        if taken(name):
            raise SystemExit(f"there is already a {name} in the family (or a name too close to it); pick a different name")
        if len(members) >= MAX_MEMBERS:
            raise SystemExit(f"a family here is at most {MAX_MEMBERS} people")
        members.append({"id": slug(name), "name": name, "role": role})
        touched.append(slug(name))
    if a.rename:
        m, name = need(a.rename[0]), frontdoor.valid_name(a.rename[1])
        if not name:
            raise SystemExit("a name is letters, digits, spaces and ' - . (up to 24), starting with a letter")
        if taken(name, but=m):
            raise SystemExit(f"there is already a {name} in the family (or a name too close to it); pick a different name")
        if name != m["name"]:
            m.setdefault("data_name", m["name"])      # what their history on disk is filed under: it stays where it is
            m["name"] = name
            touched.append(m["id"])
    if a.role:
        m, role = need(a.role[0]), str(a.role[1]).lower()
        if role not in ("adult", "child"):
            raise SystemExit("the role must be adult or child")
        if role == "child" and m is members[0]:
            raise SystemExit(f"{m['name']} is the first person (their Jarvis is the one everyone else's is made from) and stays an adult")
        if role == "child" and m["id"] in rec["masters"]:
            raise SystemExit(f"{m['name']} is a master; a child can't be one. First: sudo ./deploy/setup.sh family --unmaster {m['name']}")
        if role != m["role"]:
            m["role"] = role
            touched.append(m["id"])
    if getattr(a, "house", None):
        m, on = need(a.house[0]), str(a.house[1]).lower()
        if on not in ("on", "off"):
            raise SystemExit("Home Assistant is switched on or off")
        if m is members[0]:
            raise SystemExit(f"{m['name']} is the first person: the household's Home Assistant link is the one in their Jarvis "
                             "(sudo ./deploy/setup.sh keys --only ha)")
        if m.get("house") is not (on == "on"):
            m["house"] = on == "on"
            touched.append(m["id"])
    if getattr(a, "app", None):
        m, sid, on = need(a.app[0]), str(a.app[1]).lower(), str(a.app[2]).lower()
        if on not in ("on", "off"):
            raise SystemExit("an app connection is switched on or off")
        if not APP_ID_RE.match(sid):
            raise SystemExit("an app connection's name is lower-case letters, digits and _ (as in config.json, mcp.servers)")
        if m is members[0]:
            raise SystemExit(f"{m['name']} is the first person: the household's app connections are the ones in their Jarvis")
        apps = clean_apps(m.get("apps"))
        if apps.get(sid) is not (on == "on"):
            apps[sid] = on == "on"
            m["apps"] = apps
            touched.append(m["id"])
    if a.remove:
        m = need(a.remove)
        if m is members[0]:
            raise SystemExit(f"{m['name']} is the first person: their Jarvis is the one that was installed first and can't be removed")
        if m["id"] == str(a.by or "").lower():
            raise SystemExit("you can't remove yourself")
        if rec["masters"] == [m["id"]]:
            raise SystemExit(f"{m['name']} is the only master. Make someone else a master first")
        members.remove(m)
        removed.append(m)
        rec["masters"] = [x for x in rec["masters"] if x != m["id"]]
    for who in a.master or []:
        m = need(who)
        if m["role"] != "adult":
            raise SystemExit(f"{m['name']} is a child; a master is one of the grown-ups")
        if m["id"] not in rec["masters"]:
            rec["masters"].append(m["id"])
    for who in a.unmaster or []:
        m = need(who)
        if rec["masters"] == [m["id"]] and rec["page_changes"] and a.page_changes != "off":
            raise SystemExit(f"{m['name']} is the only master. Make someone else a master first (or: --page-changes off)")
        rec["masters"] = [x for x in rec["masters"] if x != m["id"]]
    if a.page_changes:
        rec["page_changes"] = a.page_changes == "on"
    if rec["page_changes"] and not rec["masters"]:
        if a.page_changes == "on":
            raise SystemExit("name a master first: sudo ./deploy/setup.sh family --master NAME --page-changes on")
        rec["page_changes"] = False
    return rec, removed, touched


def merge_members(spec, known):
    """--family "Sam:adult,Riley:child" against the people already here: someone listed keeps their id, port and
    secret (found by name or id); someone not listed stays (removing is --remove, never leaving a name out)."""
    wanted = []
    for p in parse_members(spec):
        old = find(known, p["name"]) or find(known, p["id"])
        wanted.append(dict(old, name=p["name"] if not old.get("data_name") else old["name"], role=p["role"]) if old else p)
    for m in known:
        if not any(w["id"] == m["id"] for w in wanted):
            print(f"   {m['name']} is not in the list and stays (to remove: sudo ./deploy/setup.sh family --remove {m['name']})")
            wanted.append(m)
    if len({m["id"] for m in wanted}) != len(wanted):
        raise SystemExit("two people would get the same id; use different names")
    return wanted


def write_private(path, obj, owner, mode=0o600):
    # the folder may be one its owner can write: the new file is made fresh (never through a link someone left there),
    # and owner and mode are set on the open file itself
    tmp = path + ".tmp"
    u = pwd.getpwnam(owner)
    if os.path.lexists(tmp):
        os.unlink(tmp)
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0), 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(obj, f, indent=2)
        f.flush()
        os.fchmod(f.fileno(), mode)
        os.fchown(f.fileno(), u.pw_uid, u.pw_gid)
    os.replace(tmp, path)


def ensure_user(name, home):
    try:
        pwd.getpwnam(name)
    except KeyError:
        run(["useradd", "--system", "--home-dir", home, "--shell", "/usr/sbin/nologin", "--no-create-home", name])
        print(f"   made the Linux user {name}")


# ---------------------------------------------------------------- databases
def admin_conn(hub_cfg):
    db = hub_cfg.get("database") or {}
    return pgwire.connect(db["url"], password=db["password"], timeout=15, reason="family setup")


def ident(s):
    if not re.fullmatch(r"[a-z_][a-z0-9_]{0,62}", s):
        raise SystemExit(f"bad database name {s!r}")
    return s


def ensure_role_db(c, role, password, database=None):
    """A login role (password set/updated) and, if asked, a database it owns that nobody else may connect to."""
    role = ident(role)
    pw = password.replace("'", "''")
    if c.one("select 1 from pg_roles where rolname = $1", [role]):
        c.run(f"alter role {role} with login password '{pw}'")
    else:
        c.run(f"create role {role} with login password '{pw}'")
    # PostgreSQL 16 and later: a login that may make roles is not automatically allowed to make a database FOR one of them
    # ("must be able to SET ROLE"). It may give itself that, for the roles it made (1.27.0).
    if not c.one("select rolsuper from pg_roles where rolname = current_user")[0]:
        c.run(f"grant {role} to current_user")
    if database:
        database = ident(database)
        if not c.one("select 1 from pg_database where datname = $1", [database]):
            c.run(f"create database {database} owner {role}")
            print(f"   made the database {database}")
        c.run(f"revoke connect on database {database} from public")
        c.run(f"grant connect on database {database} to {role}")


def db_url(hub_cfg, role, database):
    p = pgwire.parse_url(hub_cfg["database"]["url"])
    return f"postgresql://{role}@{p['host']}:{p['port']}/{database}"


# ---------------------------------------------------------------- code copies
# what the person's own user runs: the staged code into their folder (the page's graph data, made from their notes, stays)
_PLACE = """
import os, shutil, sys
src, dst = sys.argv[1], sys.argv[2]
for name in sorted(os.listdir(src)):
    a, b = os.path.join(src, name), os.path.join(dst, name)
    if os.path.isdir(a):
        saved = None
        if name == "viewer":
            keep = os.path.join(b, "graph-data.js")
            if os.path.isfile(keep) and not os.path.islink(keep):
                saved = open(keep, "rb").read()
            if os.path.islink(b):
                os.unlink(b)
            shutil.rmtree(b, ignore_errors=True)
        shutil.copytree(a, b, symlinks=True, dirs_exist_ok=True)
        if saved is not None:
            open(os.path.join(b, "graph-data.js"), "wb").write(saved)
    else:
        if os.path.islink(b):
            os.unlink(b)
        shutil.copy2(a, b)
lists = [os.path.join(src, "deploy", n) for n in ("retired.txt", "mac-only.txt")]      # what earlier versions had, and what only the hub inside Hearth for Mac uses
for old in [x for n in lists if os.path.isfile(n) for x in open(n, encoding="utf-8").read().splitlines()]:
    if old and not old.startswith(("#", "/")) and ".." not in old and os.path.lexists(os.path.join(dst, old)):
        os.unlink(os.path.join(dst, old))
"""


def copy_code(dst, vendor_from, user=None):
    """This release's code into one person's Jarvis folder. As root (a real install) the files are put there by that
    person's own Linux user, from a copy root makes first: root never writes into a folder someone else can write (a
    link planted there would be followed with root's reach)."""
    if user and hasattr(os, "geteuid") and os.geteuid() == 0:
        u = pwd.getpwnam(user)
        os.makedirs(dst, exist_ok=True)
        run(["chown", "-hR", f"{u.pw_uid}:{u.pw_gid}", dst])       # (-h: a link is re-owned itself, never its target)
        stage = tempfile.mkdtemp(prefix="jarvis-family-")
        try:
            copy_code(os.path.join(stage, "code"), vendor_from)
            run(["chmod", "-R", "a+rX,go-w", stage])
            run([sys.executable, "-I", "-c", _PLACE, os.path.join(stage, "code"), dst],
                user=u.pw_uid, group=u.pw_gid, extra_groups=[], cwd="/")
        finally:
            shutil.rmtree(stage, ignore_errors=True)
        return
    os.makedirs(dst, exist_ok=True)
    for f in os.listdir(SRC):
        if f.endswith(CODE_FILES) or f in ("README.md", "VERSION", "CHANGELOG.md"):
            shutil.copy2(os.path.join(SRC, f), os.path.join(dst, f))
    for d in CODE_DIRS:
        s = os.path.join(SRC, d)
        if os.path.isdir(s):
            t = os.path.join(dst, d)
            if d == "viewer":
                keep = os.path.join(dst, "viewer", "graph-data.js")
                saved = open(keep, "rb").read() if os.path.exists(keep) else None
                shutil.rmtree(t, ignore_errors=True)
                shutil.copytree(s, t, ignore=shutil.ignore_patterns(*SKIP))
                if saved is not None:
                    open(keep, "wb").write(saved)
            else:
                shutil.copytree(s, t, dirs_exist_ok=True, ignore=shutil.ignore_patterns(*SKIP))
    esm = os.path.join(vendor_from, "viewer", "vendor", "esm")
    if os.path.isdir(esm) and not os.path.isdir(os.path.join(SRC, "viewer", "vendor", "esm")):
        shutil.copytree(esm, os.path.join(dst, "viewer", "vendor", "esm"), symlinks=True, dirs_exist_ok=True)   # (a link stays a link)
        vt = os.path.join(vendor_from, "viewer", "vendor", "VERSIONS.txt")
        if os.path.isfile(vt) and not os.path.islink(vt):
            shutil.copy2(vt, os.path.join(dst, "viewer", "vendor", "VERSIONS.txt"))


def phone_lines(hub_cfg):
    """The hub runs the one phone line (Asterisk). Is it set up?"""
    tel = hub_cfg.get("telephony") or {}
    return str(tel.get("provider") or "").lower() == "asterisk" and bool((tel.get("asterisk") or {}).get("ari_password"))


def phone_block(hub_cfg, m, first):
    """A person's share of the family line: their own ARI app (calls for them only), the shared ARI login, the family
    number as caller ID. Never the carrier password (only the hub's Asterisk needs it) and no PIN (codes live in the
    front door)."""
    tel = hub_cfg.get("telephony") or {}
    a = tel.get("asterisk") or {}
    keep = {k: a[k] for k in ("ari_url", "ari_user", "ari_password", "caller_id", "number_format", "trunk", "dial",
                             "media_host", "media_bind", "media_format", "max_minutes", "ring_seconds", "allow_international",
                             "voice_profile", "vad_threshold", "end_silence_ms") if k in a}
    keep.update(app="jarvis" if first else f"jarvis-{m['id']}", inbound=True, family_routed=True)
    if first:
        keep["carrier"] = a.get("carrier") or {}
        keep["ari_password"] = a.get("ari_password")
    out = {"provider": "asterisk", "person": m["name"], "address": "sir" if first else m["name"],
           "callback": tel.get("callback") if first else "", "asterisk": keep}
    if m["role"] == "child":
        out["asterisk"]["max_minutes"] = min(int(keep.get("max_minutes") or 10), 10)
    return out


def owner_block(m, role=None, first=False):
    """Who this Jarvis belongs to. data_name (after a rename) is the name their history on disk is filed under.
    first: the first person of the family, whom Jarvis calls "sir" until they choose otherwise (address_link)."""
    o = {"id": m["id"], "name": m["name"], "role": role or m["role"]}
    if first:
        o["first"] = True
    if m.get("data_name") and m["data_name"] != m["name"]:
        o["data_name"] = m["data_name"]
    return o


HA_PLACEHOLDER = "PUT-YOUR-HA-TOKEN-HERE"


def house_ready(hub_cfg):
    """The first person's Jarvis has a Home Assistant address and a real token (the same test as ha.ready)."""
    h = hub_cfg.get("home_assistant") or {}
    return bool(h.get("url") and h.get("token") and h.get("token") != HA_PLACEHOLDER)


def house_block(cfg, hub_cfg, on):
    """1.14.0, what a master chose for this person on the Settings page (or --house at the server). On: their Jarvis
    gets the household's Home Assistant address and token, taken from the first person's config again at every
    install, so a token replaced there reaches them. Off: no token, so their Jarvis has no way into the house.
    Their own phone's notify name stays as it is. Never chosen (no "house" in root's record): nothing here runs and
    their config keeps whatever it has."""
    ha = dict(cfg.get("home_assistant") or {})
    hub = hub_cfg.get("home_assistant") or {}
    if on:
        ha["url"], ha["token"] = hub.get("url") or "", hub.get("token") or ""
    else:
        ha["token"] = ""
    cfg["home_assistant"] = ha
    return cfg


def pass_on(cfg, was, hub_cfg, m, item):
    """2.1.0, a setting saved on the Settings page: the two blocks a person's Jarvis keeps as they are get the new value too, but only where
    it was the household's before (or nothing yet). What someone set up for themselves stays."""
    empty = lambda v: not v or "PUT-" in str(v)       # noqa: E731
    if item == "google":
        old, now, g = was.get("google") or {}, hub_cfg.get("google") or {}, cfg.setdefault("google", {})
        if empty(g.get("client_id")) or g.get("client_id") == old.get("client_id"):
            for k in ("client_id", "client_secret"):
                g[k] = now.get(k) or ""
    elif item in ("ha", "notify"):
        old, now, h = was.get("home_assistant") or {}, hub_cfg.get("home_assistant") or {}, cfg.setdefault("home_assistant", {})
        if item == "ha" and not empty(h.get("token")) and h.get("token") == old.get("token"):      # (none: never given the house, or it was taken away)
            h["url"], h["token"] = now.get("url") or "", now.get("token") or ""
        mine = {k: v for k, v in (now.get("notify") or {}).items() if k.lower() == m["name"].lower()}
        if item == "notify" and mine:
            h["notify"] = mine
    return cfg


def member_config(hub_cfg, m, port, secret, fam_db, db_block, front_port):
    """A person's config, made from the hub's: same brains, voices, ears, house; their own everything personal."""
    c = json.loads(json.dumps(hub_cfg))
    c["owner"] = owner_block(m)
    c["people"] = [m["name"]]
    srv = c.setdefault("server", {})
    srv.update(host="127.0.0.1", port=port, door_secret=secret, front_port=front_port, trusted_proxies=["127.0.0.1"])
    srv.pop("allow_clients", None)
    c["database"] = db_block
    c["family"] = fam_db
    c["transfer"] = {"people": [m["name"]] if m["role"] == "adult" else []}
    if m["id"] != hub_cfg.get("owner", {}).get("id"):
        c["notes_dir"] = "notes"
        for k in ("network_review", "gpuwatch"):              # 1.30.0: the monitoring tools' tokens stay with the first person
            c.pop(k, None)
        for k in ("telephony", "telegram"):                   # one bot: the first person's
            if k in c:
                c[k] = {"enabled": False} if k != "telephony" else {"provider": "none"}
        if phone_lines(hub_cfg):                               # one phone line, shared: each person answers their own calls
            c["telephony"] = phone_block(hub_cfg, m, first=False)
        ha = c.get("home_assistant") or {}
        if isinstance(ha.get("notify"), dict):                # only their own phone
            ha["notify"] = {k: v for k, v in ha["notify"].items() if k.lower() == m["name"].lower()}
        g = c.get("google") or {}
        g.pop("leads_sheet", None)
    if m["role"] == "child":
        c.setdefault("web", {})["safesearch"] = 2
        if c["web"].pop("firecrawl_key", None):                # 2.5.2: that search has no strict filter, and the key is the grown-ups'. Wikipedia instead
            c["web"]["wikipedia"] = True
    hf = os.path.join(HUB, ".jarvis-tools", "hyperframes")       # the Studio: one HyperFrames install on the hub, read by everyone
    if os.path.isdir(hf) and not (c.get("video") or {}).get("home"):
        c.setdefault("video", {})["home"] = hf
    return c


def lock_private(home):
    """The code stays readable (so `cd /opt/jarvis-x && sudo -u jarvis-x python3 preflight.py` works); what is personal
    is readable by that person's Linux user only: notes, data (sign-ins, memory), logs, the family-notes copy, config."""
    os.chmod(home, 0o755)
    for d in ("notes", "data", "logs", "family-notes", "voice-cache"):
        p = os.path.join(home, d)
        if os.path.isdir(p) and not os.path.islink(p):         # (a link is left alone: its target is not ours to change)
            os.chmod(p, 0o700)
    c = os.path.join(home, "config.json")
    if os.path.isfile(c) and not os.path.islink(c):
        os.chmod(c, 0o600)


def unit_safe(name):
    """A name inside a systemd unit: letters, digits, spaces and ' - . only (no line breaks, no % specifiers)."""
    return "".join(ch for ch in str(name) if ch.isalnum() or ch in " '-.")[:40] or "someone"


def unit_text(m, home, port, py):
    return f"""[Unit]
Description=Hearth for {unit_safe(m['name'])} (family, {m['role']})
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User={m['user']}
WorkingDirectory={home}
Environment=KG_HOST=127.0.0.1
Environment=KG_PORT={port}
Environment=HF_HOME={home}/.cache/huggingface
Environment=HF_HUB_OFFLINE=1
Environment=PYTHONUNBUFFERED=1
ExecStartPre={py} {home}/build.py
ExecStart={py} {home}/server.py
Restart=always
RestartSec=3
NoNewPrivileges=true
ProtectSystem=strict
ProtectHome=true
ReadWritePaths={home} -{SQLITE_DIR}/shared
PrivateTmp=true

[Install]
WantedBy=multi-user.target
"""


DOOR_UNIT = f"""[Unit]
Description=Hearth: the family's front door (sign-in, port 4700)
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User={DOOR_USER}
WorkingDirectory={FAMILY_DIR}
Environment=PYTHONUNBUFFERED=1
ExecStart=/usr/bin/python3 {FAMILY_DIR}/frontdoor.py {FAMILY_JSON}
Restart=always
RestartSec=3
NoNewPrivileges=true
ProtectSystem=strict
ProtectHome=true
ReadWritePaths={FAMILY_DIR} -{SQLITE_DIR}
PrivateTmp=true

[Install]
WantedBy=multi-user.target
"""


PIN_MOVE = {}

# run as the person's own user: the folders a new Jarvis starts with, and a first note (the text on standard input)
_FIRST_FOLDERS = """
import os, sys
home = sys.argv[1]
notes = os.path.join(home, "notes")
if not os.path.lexists(notes):
    os.mkdir(notes)
    with open(os.path.join(notes, "Welcome.md"), "x", encoding="utf-8") as f:
        f.write(sys.stdin.read())
for d in ("data", "logs"):
    if not os.path.lexists(os.path.join(home, d)):
        os.mkdir(os.path.join(home, d))
"""

CHANGE_SERVICE = """[Unit]
Description=Hearth: change who is in the family when a master asks on the Settings page (deploy/family_change.py)

[Service]
Type=oneshot
ExecStart={python} {script}
TimeoutStartSec=30min
"""

CHANGE_PATH = f"""[Unit]
Description=Hearth: watch for a request from the Settings page (masters only; the front door writes it)

[Path]
PathExists={{request}}
Unit={CHANGE["service"]}

[Install]
WantedBy=multi-user.target
"""

# What the front door's own user does to its own accounts (never root: with no family database they live in a file in
# a folder that user can write). Told what to do on standard input; answers with one line of JSON.
_DOOR_OPS = """
import json, sys
sys.path.insert(0, sys.argv[1])
import frontdoor as fd
store = fd.Store(fd.load_cfg(sys.argv[2]), sys.argv[2])
out = {"codes": {}, "notes": []}
for o in json.loads(sys.stdin.read() or "[]"):
    mid = o.get("member")
    if o["op"] == "code":
        acct = store.account(mid)
        if not acct.get("pw_hash") and (o.get("new") or not acct.get("setup_hash")):
            code = fd.setup_code()
            store.set_setup_code(mid, fd.hash_secret(code), "installer")
            out["codes"][mid] = code
    elif o["op"] == "pin":
        if not store.phone(mid).get("code_hash"):
            cb = fd.e164(o.get("callback"))
            store.set_phone(mid, "installer", code_hash=fd.hash_secret(o["digits"]), must_change=len(o["digits"]) != fd.CODE_LEN,
                            **({"phones": [cb]} if cb else {}))
            out["notes"].append(mid)
    elif o["op"] == "password":
        store.set_password(mid, fd.hash_secret(o["password"]), "installer")
        store.revoke(member_id=mid)
    elif o["op"] == "forget":
        store.forget(mid)
    elif o["op"] == "job":
        names = list(store.shelf())
        if o["brain"] and o["brain"] not in names:
            out["job"] = "there is no brain called " + o["brain"] + ". There are: " + ", ".join(names)
        else:
            store.set_job(o["job"], o["brain"], "installer")
            store.publish_brains()
            out["job"] = "ok"
    elif o["op"] == "seed_brains":
        if store.seed_brains(o.get("brains") or {}, o.get("default")):
            out["brains_seeded"] = True
        store.publish_brains()
print(json.dumps(out))
"""


def door_ops(ops, code_from):
    """Run _DOOR_OPS as the front door's user (as root), or as whoever this is (a test). -> its answer, or {}."""
    if not ops:
        return {}
    kw = {}
    if os.geteuid() == 0:
        u = pwd.getpwnam(DOOR_USER)
        kw = {"user": u.pw_uid, "group": u.pw_gid, "extra_groups": []}
    r = subprocess.run([sys.executable, "-I", "-B", "-c", _DOOR_OPS, code_from, FAMILY_JSON], input=json.dumps(ops), text=True,
                       capture_output=True, cwd="/", timeout=120, **kw)
    if r.returncode != 0:
        print("   the sign-in accounts could not be updated: " + (r.stderr or "").strip()[-300:])
        return {}
    try:
        d = json.loads((r.stdout or "").strip().splitlines()[-1])
        return d if isinstance(d, dict) else {}
    except (ValueError, IndexError):
        return {}


def systemctl(a, *args, quiet=True):
    if a.no_systemd:
        return
    run(["systemctl", *args], check=False, **({"stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL} if quiet else {}))


def write_root(path, text, mode):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".new"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(text)
    os.chmod(tmp, mode)
    os.replace(tmp, path)


def page_changes(a, on, hub, only_user=""):
    """Root's helper for the Settings page: on (written again by every install, so it is always this release's) or off.
    Everything here is root-owned and outside any folder Jarvis or the front door can write, except the one folder the
    front door leaves its request in. only_user (2.1.0): a hub without a family; its own user asks, and only for the nightly backup."""
    unit = lambda k: os.path.join(UNIT_DIR, CHANGE[k])   # noqa: E731
    request = os.path.join(hub if only_user else FAMILY_DIR, "change", "request.json")
    if not on:
        systemctl(a, "disable", "--now", CHANGE["path"])
        for p in (unit("path"), unit("service"), CHANGE["script"], CHANGE["conf"], os.path.join(STATE_DIR, "status.json")):
            try:
                os.unlink(p)
            except OSError:
                pass
        systemctl(a, "daemon-reload")
        return
    os.makedirs(STATE_DIR, mode=0o755, exist_ok=True)
    os.chmod(STATE_DIR, 0o755)
    conf = {"clone": SRC, "prefix": hub, "state": STATE_DIR, "request": request, "python": "/usr/bin/python3"}
    if only_user:
        conf["only"] = ["backup"]
    write_root(CHANGE["conf"], json.dumps(conf, indent=1) + "\n", 0o644)
    with open(os.path.join(HERE, "family_change.py"), encoding="utf-8") as f:
        write_root(CHANGE["script"], f.read(), 0o755)
    write_root(unit("service"), CHANGE_SERVICE.format(python="/usr/bin/python3", script=CHANGE["script"]), 0o644)
    write_root(unit("path"), CHANGE_PATH.format(request=request), 0o644)
    d = os.path.dirname(request)              # where the front door leaves its request: its own, nobody else's
    if os.path.islink(d):
        os.unlink(d)
    os.makedirs(d, mode=0o700, exist_ok=True)
    if os.geteuid() == 0:
        u = pwd.getpwnam(only_user or DOOR_USER)
        os.chown(d, u.pw_uid, u.pw_gid, follow_symlinks=False)
    os.chmod(d, 0o700)
    status = os.path.join(STATE_DIR, "status.json")
    if not os.path.isfile(status):
        write_root(status, json.dumps({"id": "0", "action": "enabled", "result": "enabled", "at": round(time.time(), 1)}) + "\n", 0o644)
    systemctl(a, "daemon-reload")
    systemctl(a, "enable", "--now", CHANGE["path"])


def retire(a, m, hub_cfg, have_db):
    """Someone is removed: their Jarvis is stopped and no longer starts, and their folder is MOVED to the archive
    (root only). Nothing is deleted. Their database stays on the Postgres with its login switched off."""
    svc = f"{BASE}-{m['id']}"
    systemctl(a, "disable", "--now", svc)
    try:
        os.unlink(os.path.join(UNIT_DIR, svc + ".service"))
    except OSError:
        pass
    home = HOME_BASE + m["id"]
    kept = None
    if os.path.islink(home):
        os.unlink(home)
    elif os.path.isdir(home):
        archive = os.path.join(STATE_DIR, "archive")
        os.makedirs(archive, mode=0o700, exist_ok=True)
        os.chmod(STATE_DIR, 0o755)
        os.chmod(archive, 0o700)
        kept = os.path.join(archive, f"{m['id']}-{time.strftime('%Y%m%d-%H%M%S')}")
        try:
            os.rename(home, kept)
        except OSError:
            shutil.move(home, kept)                      # (the archive is on another disk)
    if have_db:
        try:
            c = admin_conn(hub_cfg)
            try:
                c.run(f"alter role {ident(f"{BASE}_{m['id']}")} nologin")
            finally:
                c.close()
        except Exception as e:  # noqa: BLE001
            print(f"   note: {m['name']}'s database login was not switched off ({e.__class__.__name__}); their Jarvis is off either way")
    print(f"   {m['name']} is removed: signed out, their Jarvis switched off" + (f", their folder kept in {kept}" if kept else ""))


DEMO_UNITS = (f"{BASE}-demo-reset.service", f"{BASE}-demo-reset.timer")


def demo_timer(a, on):
    """The nightly emptying of a public demo, on or off."""
    if a.no_systemd:
        return
    service, timer = (os.path.join(UNIT_DIR, u) for u in DEMO_UNITS)
    if on:
        write_root(service, f"[Unit]\nDescription=Hearth: empty the public demo\n\n[Service]\nType=oneshot\nExecStart=/usr/bin/python3 -B {SRC}/deploy/family_setup.py --hub {HUB} --demo-reset\n", 0o644)
        write_root(timer, "[Unit]\nDescription=Hearth: empty the public demo every night\n\n[Timer]\nOnCalendar=*-*-* 09:00:00 UTC\nPersistent=true\n\n[Install]\nWantedBy=timers.target\n", 0o644)
        systemctl(a, "daemon-reload")
        systemctl(a, "enable", "--now", DEMO_UNITS[1])
    elif os.path.exists(timer):
        systemctl(a, "disable", "--now", DEMO_UNITS[1])
        for p in (service, timer):
            if os.path.exists(p):
                os.unlink(p)
        systemctl(a, "daemon-reload")


# run as the demo's own user: what is in its folders goes, and the sample notes (a tar on standard input) come back
_EMPTY = """
import os, shutil, sys, tarfile
home = sys.argv[1]
for d in ("data", "notes", "family-notes", "logs", "voice-cache"):
    p = os.path.join(home, d)
    if os.path.islink(p) or os.path.isfile(p):
        os.unlink(p)
    elif os.path.isdir(p):
        shutil.rmtree(p)
    os.mkdir(p, 0o700)
with tarfile.open(fileobj=sys.stdin.buffer, mode="r|") as t:
    t.extractall(os.path.join(home, "notes"), **({"filter": "data"} if hasattr(tarfile, "data_filter") else {}))
"""


def demo_reset(a, rec, hub):
    if not rec.get("demo") or len(rec["members"]) != 1:          # never on anything but a demo: this deletes
        raise SystemExit("this is not a public demo hub: nothing was touched")
    cfg = load_untrusted(os.path.join(hub, "config.json")) or {}
    if not demo_mode.on(cfg) or demo_mode.problems(cfg):
        raise SystemExit("the hub's own settings don't say that it is a demo: nothing was touched")
    import io
    import tarfile
    box = io.BytesIO()
    with tarfile.open(fileobj=box, mode="w") as t:
        for n in sorted(os.listdir(os.path.join(SRC, "notes"))):
            t.add(os.path.join(SRC, "notes", n), arcname=n)
    st = os.stat(hub)
    systemctl(a, "stop", "knowledge-galaxy")
    try:
        who = {"user": st.st_uid, "group": st.st_gid, "extra_groups": []} if os.geteuid() == 0 and st.st_uid else {}
        r = subprocess.run([sys.executable, "-I", "-B", "-c", _EMPTY, hub], input=box.getvalue(), capture_output=True, cwd="/", timeout=300, **who)
        if r.returncode:
            raise SystemExit("the demo could not be emptied: " + r.stderr.decode("utf-8", "replace")[-300:])
    finally:
        systemctl(a, "start", "knowledge-galaxy")
    print("the demo is empty again: sample notes only")
    return 0


def show(rec):
    if not rec["members"]:
        print("No family is set up on this machine.")
        return 1
    for i, m in enumerate(rec["members"]):
        home = HUB if i == 0 else HOME_BASE + m["id"]
        print(f"   {m['name']:<12} {m['role']:<6}{' master' if m['id'] in rec['masters'] else '       '}  127.0.0.1:{m['port']}  {home}"
              + (f"  (was {m['data_name']})" if m.get("data_name") else "")
              + ("" if m.get("house") is None else f"  Home Assistant: {'on' if m['house'] else 'off'}")
              + "".join(f"  {k}: {'on' if v else 'off'}" for k, v in sorted(clean_apps(m.get("apps")).items())))
    print("   Changing the family from the Settings page: " + ("on (masters only)" if rec["page_changes"] else "off"))
    if not rec["masters"]:
        print("   No master yet: sudo ./deploy/setup.sh family --master NAME")
    return 0


def main():
    global HUB
    ap = argparse.ArgumentParser()
    ap.add_argument("--members", default="", help='"Sam:adult,Riley:adult,Casey:child"')
    ap.add_argument("--family-name", default="")
    ap.add_argument("--hub", default=HUB)
    ap.add_argument("--hub-python", default="/usr/bin/python3",
                    help="accepted from install.sh; members always run the system python3 (readable by every member user)")
    ap.add_argument("--upgrade", action="store_true", help="accepted for older scripts: every run is a safe full setup/upgrade")
    ap.add_argument("--no-systemd", action="store_true")
    ap.add_argument("--new-codes", action="store_true",
                    help="give everyone who hasn't chosen a passphrase yet a fresh setup code (the old ones stop working)")
    ap.add_argument("--show", action="store_true", help="who is in the family, who is a master")
    ap.add_argument("--add", default="", metavar='"Name:adult|child"')
    ap.add_argument("--rename", nargs=2, metavar=("NAME", "NEW-NAME"))
    ap.add_argument("--role", nargs=2, metavar=("NAME", "adult|child"))
    ap.add_argument("--remove", default="", metavar="NAME")
    ap.add_argument("--house", nargs=2, metavar=("NAME", "on|off"),
                    help="give NAME's Jarvis the household's Home Assistant link (the first person's), or take it away")
    ap.add_argument("--app", nargs=3, metavar=("NAME", "APP", "on|off"),
                    help="give NAME's Jarvis one of the household's app connections (mcp.servers.APP), or take it away")
    ap.add_argument("--relay-key", action="store_true", help="(family_change.py) a push relay key, read from standard input")
    ap.add_argument("--setting", action="store_true", help="(family_change.py) one of the household's settings, read from standard input")
    ap.add_argument("--page-helper", default="", metavar="USER", help="(the installer, no family) root's helper for the Settings page: the nightly backup only")
    ap.add_argument("--master", action="append", metavar="NAME", help="may be given more than once")
    ap.add_argument("--unmaster", action="append", metavar="NAME")
    ap.add_argument("--page-changes", choices=("on", "off"), help="let masters add, rename and remove people on the Settings page")
    ap.add_argument("--from-page", action="store_true", help="(family_change.py) asked on the Settings page: no setup codes are printed")
    ap.add_argument("--family-db", choices=("sqlite", "files"),
                    help="with no Postgres in the hub's config: sqlite (files on this machine, every feature; the default for "
                         "a new family) or files (accounts only, as before 1.23.0). A Postgres in the config always wins.")
    ap.add_argument("--demo", choices=("on", "off", "passphrase"), help="a public demo hub: one made-up person, open to the internet (deploy/sections/DEMO.md). "
                    "passphrase: a new one; whoever is signed in is signed out")
    ap.add_argument("--demo-reset", action="store_true", help="(the nightly timer) empty the demo, down to the sample notes")
    ap.add_argument("--brain-for", metavar="JOB=BRAIN", help="which brain does pictures, lab or bench, whatever its check said (lab=big); lab= goes back to the one each person is on")
    ap.add_argument("--by", default="", help="(family_change.py) the id of the master who asked")
    a = ap.parse_args()
    if os.geteuid() != 0:
        raise SystemExit("run as root (sudo)")
    hub = HUB = a.hub
    rec = load_record()
    if a.show:
        return show(rec)
    if a.demo_reset:
        return demo_reset(a, rec, hub)
    if a.brain_for is not None:                       # 2.5.0: on the server nobody asks "are you sure"
        job, eq, name = (x.strip() for x in a.brain_for.partition("="))
        if job not in ("pictures", "lab", "bench") or not eq:
            raise SystemExit("say it like this: --brain-for lab=big   (pictures, lab or bench)")
        if not rec["members"]:
            raise SystemExit('this hub has no family: put "workshop": {"%s_brain": "%s"} into its config.json' % (job, name))
        said = door_ops([{"op": "job", "job": job, "brain": name}], FAMILY_DIR).get("job") or "that didn't work"
        if said != "ok":
            raise SystemExit(said)
        print(f"   {job}: {name or 'the one each person is on'}. Everybody's Hearth takes it over within a minute.")
        return 0
    if a.page_helper:                                 # 2.1.0: a hub without a family
        if not rec["members"]:
            page_changes(a, True, hub, a.page_helper)
        return 0
    hub_cfg_path = os.path.join(hub, "config.json")
    hub_cfg = load_untrusted(hub_cfg_path)
    if not hub_cfg:
        raise SystemExit(f"{hub_cfg_path} not found: install Jarvis first (sudo ./deploy/install.sh)")
    if a.relay_key:                                   # 2.1.0: setup_app.py takes the key to the relay; 3 = a new setting to hand out
        r = run([sys.executable, "-I", os.path.join(os.path.dirname(HERE), "setup_app.py"), "--relay-key", "-", "--from-installer"],
                input=sys.stdin.readline(200), capture_output=True, text=True, check=False, env=dict(os.environ, JARVIS_CONFIG=hub_cfg_path))
        print(r.stdout.strip())
        if r.returncode == 0:
            return 0                                  # more time for the token everyone has already
        if r.returncode != 3:
            raise SystemExit((r.stdout.strip().splitlines() or ["the key could not be used"])[-1].replace("not done: ", ""))
        hub_cfg = load_untrusted(hub_cfg_path)
    fam = load_untrusted(FAMILY_JSON, {}) or {}
    known = rec["members"]
    was, new_setting = hub_cfg, ""
    if a.setting:                                     # 2.1.0: hub_settings.py tries it and saves it in the first person's config
        try:
            typed = json.loads(sys.stdin.read(8192))
            new_setting = str(typed["item"])
        except (ValueError, KeyError, TypeError):
            raise SystemExit("the setting was not readable") from None
        r = run([sys.executable, "-I", os.path.join(os.path.dirname(HERE), "hub_settings.py"), "--apply"], capture_output=True, text=True, check=False,
                input=json.dumps(dict(typed, people=[m["name"] for m in known])), env=dict(os.environ, JARVIS_CONFIG=hub_cfg_path))
        words = (r.stdout.strip().splitlines() or ["the setting could not be saved"])[-1]
        print(words)
        if r.returncode == 0:
            return 0                                  # nothing in it is new
        if r.returncode != 3:
            raise SystemExit(words)
        hub_cfg = load_untrusted(hub_cfg_path)
    if a.members and not known and not a.master and a.page_changes is None:
        a.master, a.page_changes = [parse_members(a.members)[0]["name"]], "on"      # 2.1.0: a new family's first person looks after it, on the page
    if a.members:
        if known and find(known, parse_members(a.members)[0]["name"]) is not known[0]:
            raise SystemExit(f"the first person is {known[0]['name']!r} (they keep {hub}); list them first")
        rec["members"] = merge_members(a.members, known)
    rec, removed, touched = plan(rec, a)
    wanted = rec["members"]
    if not wanted:
        raise SystemExit('no family yet: sudo ./deploy/install.sh --family "Sam:adult,Riley:adult,Casey:child"')
    changing = bool(a.add or a.rename or a.role or a.remove or a.house or a.app)
    if a.app and str(a.app[1]).lower() not in [x["id"] for x in hub_apps(hub_cfg)]:
        have = ", ".join(x["id"] for x in hub_apps(hub_cfg)) or "none yet"
        raise SystemExit(f"{wanted[0]['name']}'s Jarvis has no app connection called {str(a.app[1]).lower()!r} (it has: {have}). "
                         "Add it there first: sudo ./deploy/setup.sh connection")
    if a.house and str(a.house[1]).lower() == "on" and not house_ready(hub_cfg):
        raise SystemExit(f"{wanted[0]['name']}'s Jarvis has no Home Assistant token yet, so there is nothing to hand on. "
                         "First: sudo ./deploy/setup.sh keys --only ha")
    if a.demo:
        rec["demo"] = a.demo != "off"
    if rec.get("demo"):
        hub_cfg = dict(hub_cfg, demo=True)
        wrong = demo_mode.problems(hub_cfg)
        if len(wanted) != 1:
            wrong.append("more than one person: a demo has one, made up for it")
        if wrong:
            raise SystemExit("this hub can't be a public demo. Take these out first (a demo belongs on a machine of its own, never on a family's hub):\n   " + "\n   ".join(wrong))
        rec["masters"], rec["page_changes"] = [], False           # there is no Settings page on a demo
    light = not changing and not a.demo and not a.members and bool(a.master or a.unmaster or a.page_changes) and bool(known)

    # ---- ports, users, homes, secrets (kept on a re-run; a home is always worked out, never read from a file)
    used = {m["port"] for m in wanted if m.get("port")}
    port = FIRST_PORT
    for i, m in enumerate(wanted):
        if not m.get("port"):
            if i and m["id"] in hub_names.TAKEN:
                raise SystemExit(f"{m['name']}: the hub uses that name for itself on this machine. Add them under another one, like \"{m['name']} S\"; it can be changed afterwards")
            while port in used:
                port += 1
            m["port"] = port
            used.add(port)
        m["secret"] = m.get("secret") or secrets.token_urlsafe(32)
        m["home"] = hub if i == 0 else HOME_BASE + m["id"]
        m["user"] = (hub_cfg.get("_service_user") or hub_names.HUB_USER) if i == 0 else f"{BASE}-{m['id']}"
        m["service"] = "knowledge-galaxy" if i == 0 else f"{BASE}-{m['id']}"
        m["ari_app"] = "jarvis" if i == 0 else f"jarvis-{m['id']}"
    front_port = int(fam.get("port") or 4700) if str(fam.get("port") or "").isdigit() else 4700
    family_name = seen_name(a.family_name or fam.get("family")) or wanted[0]["name"]

    def save_all():
        """Root's record, then the front door's copy of it (which only the front door reads)."""
        keep = ("id", "name", "role", "port", "secret", "data_name", "house", "apps")
        write_private(RECORD, dict(rec, members=[{k: m[k] for k in keep if k in m} for m in wanted]), "root")
        fam.update(family=family_name, host="0.0.0.0", port=front_port, masters=rec["masters"], page_changes=rec["page_changes"],
                   public_name=(hub_cfg.get("server") or {}).get("public_name") or fam.get("public_name", ""),
                   assistant=((hub_cfg.get("app") or {}).get("name") or ""),     # 2.0.3: until a master chooses one on the page
                   apps=hub_apps(hub_cfg),             # 1.29.0: the page's switches (ids and names; no address, no token)
                   members=[{k: m[k] for k in ("id", "name", "role", "port", "secret", "home", "ari_app", "house", "apps") if k in m}
                            for m in wanted])
        fam.pop("demo", None)
        if rec.get("demo"):
            fam["demo"] = True
        write_private(FAMILY_JSON, fam, DOOR_USER, 0o600)

    if light:                                      # masters or the page switch only: nobody's Jarvis is touched
        save_all()
        page_changes(a, rec["page_changes"], hub)
        systemctl(a, "restart", hub_names.FRONTDOOR)
        show(rec)
        return 0

    hub_cfg["owner"] = owner_block(wanted[0], "adult", first=True)

    # ---- databases
    secrets_file = f"/root/.{BASE}-family-db-logins.json"          # root only: lets a re-run keep every password
    os.makedirs(FAMILY_DIR, exist_ok=True)
    os.chmod(FAMILY_DIR, 0o755)
    logins = load_json(secrets_file, {}) or {}
    door_db = None
    hdb = hub_cfg.get("database") or {}            # the shipped config's "PUT-..." placeholders are not a database
    have_db = bool(hdb.get("url") and hdb.get("password")) and "PUT-" not in str(hdb.get("password"))
    acc_file = os.path.join(FAMILY_DIR, "accounts.json")
    if have_db:
        kind = "postgres"
    else:          # a family that ran on accounts.json before 1.23.0 keeps it until asked; a new one gets SQLite
        kind = a.family_db or rec.get("db") or ("files" if known and os.path.exists(acc_file) else "sqlite")
    rec["db"] = kind
    sq = sqlite_paths() if kind == "sqlite" else None
    if have_db:
        say("Databases on the family's Postgres")
        c = admin_conn(hub_cfg)
        try:
            for role in (RW, RO):
                logins.setdefault(role, secrets.token_urlsafe(30))
            ensure_role_db(c, RW, logins[RW], FAMDB)
            ensure_role_db(c, RO, logins[RO])
            c.run(f"grant connect on database {FAMDB} to {RO}")
            hub_db = pgwire.parse_url(hub_cfg["database"]["url"])["database"]
            c.run(f"revoke connect on database {ident(hub_db)} from public")
            for m in wanted[1:]:
                r = f"{BASE}_{m['id']}"
                logins.setdefault(r, secrets.token_urlsafe(30))
                ensure_role_db(c, r, logins[r], r)
        finally:
            c.close()
        write_private(secrets_file, logins, "root")
        # the family database's tables (owned by the read-write login), read-only grants for children
        rw = pgwire.connect(db_url(hub_cfg, RW, FAMDB), password=logins[RW], timeout=15)
        try:
            import family_link
            rw.run(family_link.SCHEMA)
            for sql in frontdoor.Store.SCHEMA:
                rw.run(sql)
            rw.run("revoke all on all tables in schema public from public")
            rw.run(f"grant select on family_notes, family_limits, family_phone_public, family_address, family_pronoun, family_assistant to {RO}")
            rw.run(f"grant select on family_member_brains to {RO}")     # 1.17.0: each opens only its own row
        finally:
            rw.close()
        fam_url = {"rw": db_url(hub_cfg, RW, FAMDB),
                   "ro": db_url(hub_cfg, RO, FAMDB)}
        door_db = {"url": fam_url["rw"], "password": logins[RW]}
    elif kind == "sqlite":
        say(f"The family's shared data: SQLite files on this machine ({SQLITE_DIR})")
        door_db = sqlite_blocks(sq, "adult")[1]
    else:
        print("   no database: accounts in a file, no family notes (sudo ./deploy/setup.sh family --family-db sqlite adds them)")

    def family_block(m):
        if kind == "sqlite":
            return {"name": family_name, "can_write": m["role"] == "adult", "database": sqlite_blocks(sq, m["role"])[0]}
        if not have_db:
            return {"name": family_name}
        rw_ok = m["role"] == "adult"
        return {"name": family_name, "can_write": rw_ok,
                "database": {"url": fam_url["rw" if rw_ok else "ro"],
                             "password": logins[RW if rw_ok else RO]}}

    # ---- each person's Jarvis
    for i, m in enumerate(wanted):
        if changing and m["id"] not in touched:          # a change to one person: nobody else's Jarvis is touched
            continue
        say(f"{m['name']}'s Jarvis ({m['role']}) on 127.0.0.1:{m['port']}")
        home = m["home"]
        if i == 0:
            cfg = load_untrusted(hub_cfg_path)
            cfg["owner"] = owner_block(m, "adult", first=True)
            cfg["people"] = [m["name"]]
            srv = cfg.setdefault("server", {})
            proxies = srv.get("trusted_proxies") or []
            fam.setdefault("trusted_proxies", [p for p in proxies if p not in ("127.0.0.1", "::1")])
            srv.update(host="127.0.0.1", port=m["port"], door_secret=m["secret"], front_port=front_port, trusted_proxies=["127.0.0.1"])
            cfg.pop("demo", None)
            if rec.get("demo"):
                cfg["demo"] = True
            cfg["family"] = family_block(m)
            cfg["transfer"] = dict(cfg.get("transfer") or {}, people=[m["name"]])
            if phone_lines(cfg):
                old_pin = (cfg.get("telephony") or {}).get("pin")
                cfg["telephony"] = dict(cfg["telephony"], **{k: v for k, v in phone_block(cfg, m, first=True).items() if k != "callback"})
                if old_pin:
                    PIN_MOVE[m["id"]] = (str(old_pin), cfg["telephony"].get("callback"))
                cfg["telephony"].pop("pin", None)                    # it moves into the front door (as a hash) below
            write_private(hub_cfg_path, cfg, m["user"], 0o640)
            unit = os.path.join(UNIT_DIR, "knowledge-galaxy.service")
            if os.path.exists(unit):
                t = open(unit).read()
                t = re.sub(r"Environment=KG_HOST=.*", "Environment=KG_HOST=127.0.0.1", t)
                t = re.sub(r"Environment=KG_PORT=.*", f"Environment=KG_PORT={m['port']}", t)
                open(unit, "w").write(t)
            continue
        ensure_user(m["user"], home)
        if os.path.islink(home):                        # /opt is root's: nothing but this script puts a link there
            os.unlink(home)
        copy_code(home, hub, m["user"])
        cfg_path = os.path.join(home, "config.json")
        old = load_untrusted(cfg_path)
        r = f"{BASE}_{m['id']}"
        db_block = ({"url": db_url(hub_cfg, r, r), "password": logins[r],
                     "secret_key": ((old or {}).get("database") or {}).get("secret_key") or
                     __import__("base64").b64encode(secrets.token_bytes(32)).decode(),
                     "instance": f"{m['id']}-hub"} if have_db else {})
        cfg = member_config(load_untrusted(hub_cfg_path), m, m["port"], m["secret"], family_block(m), db_block, front_port)
        if old:                                         # keep what this person set up themselves
            for k in ("google", "home_assistant", "persona", "language"):
                if k in old:
                    cfg[k] = old[k]
        if old and new_setting:
            pass_on(cfg, was, hub_cfg, m, new_setting)
        if m.get("house") is not None:                  # 1.14.0: chosen on the Settings page; else their config stays as it is
            house_block(cfg, load_untrusted(hub_cfg_path) or {}, m["house"])
        apps_block(cfg, m)                              # 1.29.0: only the app connections this person is to have
        u = pwd.getpwnam(m["user"])
        welcome = (f"# Welcome\n\nThis is {m['name']}'s own Jarvis. Notes here are private to {m['name']}"
                   + (" (and the grown-ups in the family)." if m["role"] == "child" else ".")
                   + "\n\nSay \"remember that...\" to add one. The family's shared notes appear as the Family group.\n")
        # their first notes, data and logs folders: made by their own user (the folder is theirs; root makes nothing in it by name)
        run([sys.executable, "-I", "-B", "-c", _FIRST_FOLDERS, home], input=welcome, text=True, check=False, cwd="/",
            user=u.pw_uid, group=u.pw_gid, extra_groups=[])
        write_private(cfg_path, cfg, m["user"], 0o640)
        run(["chown", "-hR", f"{u.pw_uid}:{u.pw_gid}", home])
        lock_private(home)
        if not a.no_systemd:
            write_root(os.path.join(UNIT_DIR, f"{m['service']}.service"), unit_text(m, home, m["port"], "/usr/bin/python3"), 0o644)
        run(["sudo", "-u", m["user"], "/usr/bin/python3", os.path.join(home, "build.py")], cwd=home, check=False,
            stdout=subprocess.DEVNULL)
    lock_private(hub)

    # ---- the front door
    say("The front door (sign-in) on port 4700")
    ensure_user(DOOR_USER, FAMILY_DIR)
    du = pwd.getpwnam(DOOR_USER)
    if kind == "sqlite":
        sqlite_setup(wanted, DOOR_USER, sq)                   # files, tables, and who may open them (every run)
    for f in DOOR_FILES:                                # its folder is one its own user can write: each file is put there
        place_file(os.path.join(SRC, f), FAMILY_DIR, f)   # fresh and root-owned, never written through what is there
    if phone_lines(hub_cfg):
        fam["phone_secret"] = fam.get("phone_secret") or secrets.token_urlsafe(32)      # Asterisk -> front door code checks
        fam["phone_number"] = ((hub_cfg.get("telephony") or {}).get("asterisk") or {}).get("caller_id") or ""
    if door_db:
        fam["database"] = door_db
        fam["brains_key"] = fam.get("brains_key") or secrets.token_urlsafe(32)     # 1.17.0: seals the family's brain shelf
    if (hub_cfg.get("server") or {}).get("cloudflare_access"):     # the outside door (access_link.py): the front door checks it
        fam["cloudflare_access"] = hub_cfg["server"]["cloudflare_access"]
    else:
        fam.pop("cloudflare_access", None)                          # taken out of config.json: the door closes again
    save_all()
    acc = os.path.join(FAMILY_DIR, "accounts.json")
    own_plain(acc, du.pw_uid, du.pw_gid, 0o600)
    os.chown(FAMILY_DIR, 0, du.pw_gid)
    os.chmod(FAMILY_DIR, 0o770)
    if not a.no_systemd:
        write_root(os.path.join(UNIT_DIR, hub_names.FRONTDOOR + ".service"), DOOR_UNIT, 0o644)

    # ---- the sign-in accounts, as the front door's own user: setup codes for anyone without a passphrase (not for a
    #      change asked on the Settings page: the master makes the code there, so none is ever written to a log)
    ops = [{"op": "forget", "member": m["id"]} for m in removed]
    demo_pass = ""
    if a.demo in ("on", "passphrase"):
        demo_pass = frontdoor.setup_code()                       # long and random: this door has no other lock
        ops.append({"op": "password", "member": wanted[0]["id"], "password": demo_pass})
    elif not a.from_page and not rec.get("demo"):
        ops += [{"op": "code", "member": m["id"], "new": bool(a.new_codes)} for m in wanted]
    if door_db:                                                 # 1.17.0: the first time, the shelf is the hub's brains
        import brainshelf
        hub_now = load_untrusted(hub_cfg_path) or {}
        ops.append({"op": "seed_brains", "brains": brainshelf.from_config(hub_now), "default": hub_now.get("boot_brain")})
    for mid, (pin, callback) in PIN_MOVE.items():               # the old single PIN becomes this person's code for now
        digits = re.sub(r"\D", "", pin)
        if len(digits) >= 4:
            ops.append({"op": "pin", "member": mid, "digits": digits, "callback": callback})
    done = door_ops(ops, FAMILY_DIR)
    names = {m["id"]: m["name"] for m in wanted}
    codes = [(names[k], v) for k, v in (done.get("codes") or {}).items()
             if k in names and re.fullmatch(r"[a-z0-9]{4}(-[a-z0-9]{4}){3}", str(v))]
    if done.get("brains_seeded"):
        print("   brains: the family's shelf starts as this Jarvis's brains; a master changes it on the Settings page")
    for mid in done.get("notes") or []:
        if mid in names:
            print(f"   {mid}: the phone PIN now lives in the front door as a hash (change it to 6 digits on the Settings page)")

    # ---- anyone removed: off, signed out (above), their folder into the archive
    for m in removed:
        say(f"Removing {m['name']}")
        retire(a, m, hub_cfg, have_db)
    page_changes(a, rec["page_changes"], hub)
    demo_timer(a, bool(rec.get("demo")))

    # ---- start everything (the first person's Jarvis must leave port 4700 before the front door takes it). A change
    #      to one person restarts that person's Jarvis and the sign-in, nobody else's.
    if not a.no_systemd:
        say("Starting")
        run(["systemctl", "daemon-reload"])
        for m in wanted:
            run(["systemctl", "enable", m["service"]], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
            if not changing or m["id"] in touched:
                run(["systemctl", "restart", m["service"]], check=False)
        run(["systemctl", "enable", hub_names.FRONTDOOR], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
        run(["systemctl", "restart", hub_names.FRONTDOOR], check=False)
        if changing and os.path.isfile(hub_names.UPDATE_CONF):      # who may ask for an update follows who is a grown-up
            run([sys.executable, "-I", os.path.join(HERE, "setup_update.py"), "--refresh", "--prefix", hub, "--quiet"],
                check=False, stdout=subprocess.DEVNULL)
    print()
    for m in wanted:
        print(f"   {m['name']:<10} {m['role']:<6} 127.0.0.1:{m['port']}  {m['home']}  (service {m['service']})")
    if demo_pass:
        print(f"\n   A PUBLIC DEMO. In the app: address https://{fam['public_name']}, name {wanted[0]['name']}, passphrase (shown once):\n\n      {demo_pass}\n")
        print("   Emptied every night. A new passphrase: sudo ./deploy/setup.sh family --demo passphrase")
    if codes:
        print("\n   ONE-TIME SETUP CODES (shown once; each person types their name and code at the sign-in page,")
        print("   then chooses their own passphrase). Write them down or hand them over now:\n")
        for name, code in codes:
            print(f"      {name:<10} {code}")
        print("\n   Lost one? An adult can make a new one on the Settings page (Reset passphrase).")
    at = fam["public_name"]                               # 2.1.0: the template's example address is nobody's
    print("\n   Sign in at " + (f"https://{at}/" if at and not at.endswith("example.com") else f"http://<this machine>:{front_port}/"))
    return 0


if __name__ == "__main__":
    sys.path.insert(0, os.path.dirname(HERE))
    import name_link
    name_link.terminal(os.environ.get("JARVIS_CONFIG") or "/opt/knowledge-galaxy/config.json")      # its lines use the household's name
    sys.exit(main())
