#!/usr/bin/env python3
"""Back up the whole hub, and put it back (1.27.0). Standard library only. Run as root from the git clone:

    sudo ./deploy/setup.sh backup                    one backup now
    sudo ./deploy/setup.sh backup --nightly on       one every night at 3:20 (off: --nightly off); the last 14 are kept
    sudo ./deploy/setup.sh backup --dir /mnt/nas/hearth [--keep 30]      where they go from now on (a mounted share is fine)
    sudo ./deploy/setup.sh backup --list
    sudo ./deploy/setup.sh backup --check FILE       opens it and says what is inside; changes nothing
    sudo ./deploy/setup.sh backup --restore FILE     puts the hub back as it was (asks first; keeps what is there now)

What is in one: each person's settings, notes and data (conversations, reminders, sign-ins to Google and the like), who is
in the family, their passwords' hashes, limits, phone codes, brains and shared notes. Not in it: the program itself (that
is the git clone), logs, voice caches and downloaded models.

A BACKUP HOLDS EVERY KEY THE HUB HAS. It is written readable by root only (0600, in a 0700 folder). Keep copies somewhere
just as private.

How it stays safe: root never opens a file inside a folder that a Jarvis can write. Each person's folder is packed, and
unpacked, by that person's own Linux user; the family's tables are read and written by the sign-in's own user. Root only
moves the finished pieces.

On a new machine: install Jarvis first (./deploy/install.sh), then --restore. A backup from a newer version is refused.
"""
import argparse
import fcntl
import json
import os
import pwd
import re
import shutil
import socket
import subprocess
import sys
import tarfile
import tempfile
import time

FORMAT = 1
CONF = "/etc/hearth-backup.json"
DIR = "/var/backups/hearth"
STATUS_DIR = "/var/lib/hearth-backup"                  # status.json: when the last one was made, for the health page. No secrets.
SCRIPT = "/usr/local/sbin/hearth-backup"
UNIT_DIR = "/etc/systemd/system"
def _base():
    """"hearth" or, on a hub installed before 2.3.0, "jarvis": the same as hub_names.py, which this script can't import where root keeps it."""
    try:
        with open(os.environ.get("HEARTH_NAMES") or "/etc/hearth/names", encoding="utf-8") as f:
            return "hearth" if f.read(40).strip() == "hearth" else "jarvis"
    except (OSError, ValueError):
        return "jarvis"


BASE = _base()
RECORD = f"/etc/{BASE}-family.json"
FAMILY_DIR = f"/opt/{BASE}-family"
LOGINS = f"/root/.{BASE}-family-db-logins.json"
HOME_BASE = f"/opt/{BASE}-"
KEEP = 14
NAME_RE = re.compile(r"^hearth-\d{8}-\d{6}(?:-before-restore)?\.tar\.gz$")
ID_RE = re.compile(r"^[a-z0-9]{1,24}$")
WANT = ("config.json", "notes", "data")
# this copy's own bookkeeping with a shared Postgres must never travel: an old one would make it misjudge what is new
LOCAL_ONLY = ("data/.lease-local.json", "data/.sync-manifest.json", "data/.sync-conflict")
TABLES = ("family_notes", "family_limits", "family_phone_public", "family_address", "family_pronoun", "family_assistant", "family_member_brains", "family_accounts",
          "family_sessions", "family_phone", "family_brains", "family_brain_access", "family_money")

SERVICE = """[Unit]
Description=Hearth: nightly backup of the whole hub (deploy/backup.py)

[Service]
Type=oneshot
ExecStart=/usr/bin/python3 -I {script}
TimeoutStartSec=2h
Nice=10
"""
TIMER = """[Unit]
Description=Hearth: back the hub up every night

[Timer]
OnCalendar=*-*-* 03:20:00
Persistent=true
RandomizedDelaySec=10min

[Install]
WantedBy=timers.target
"""

# Run by the sign-in's own user, with the sign-in's own code: the family's tables as JSON on standard output.
_DUMP = """
import json, sys
sys.path.insert(0, sys.argv[1])
import famdb
cfg = json.load(open(sys.argv[2], encoding="utf-8"))
db = cfg.get("database") or {}
out = {"kind": None, "tables": {}}
if famdb.configured(db):
    lite = famdb.is_sqlite(db.get("url"))
    out["kind"] = "sqlite" if lite else "postgres"
    c = famdb.connect(db, timeout=30, reason="backup")
    for t in sys.argv[3:]:
        if lite:
            cols = [r[0] for s in ("main", "shared") for r in c.query(f"select name from pragma_table_info('{t}', '{s}')")]
        else:
            cols = [r[0] for r in c.query("select column_name from information_schema.columns where table_schema = 'public' "
                                          "and table_name = $1 order by ordinal_position", [t])]
        if not cols:
            continue
        pick = ", ".join(f'"{x}"' if lite else f'"{x}"::text' for x in cols)
        out["tables"][t] = {"columns": cols, "rows": [list(r) for r in c.query(f"select {pick} from {t}")]}
    c.close()
json.dump(out, sys.stdout)
"""

# The same user puts them back: one transaction, so a family is never left half restored.
_LOAD = """
import json, sys
sys.path.insert(0, sys.argv[1])
import famdb
import frontdoor
cfg = json.load(open(sys.argv[2], encoding="utf-8"))
d = json.load(sys.stdin)
db = cfg.get("database") or {}
if not famdb.configured(db):
    raise SystemExit("this hub has no family database to put the family's tables into")
frontdoor.Store(frontdoor.load_cfg(sys.argv[2]), sys.argv[2])            # the tables exist
lite = famdb.is_sqlite(db.get("url"))
FLAGS = {"revoked", "any_phone", "must_change", "deleted"}
def fit(col, v):
    if col in FLAGS and v is not None:
        yes = str(v).lower() in ("1", "t", "true")
        return (1 if yes else 0) if lite else yes
    return v
c = famdb.connect(db, timeout=60, reason="restore")
n = 0
c.run("begin")
try:
    for t, box in d["tables"].items():
        if t not in sys.argv[3:]:
            continue
        have = {r[0] for s in ("main", "shared") for r in c.query(f"select name from pragma_table_info('{t}', '{s}')")} if lite else \\
               {r[0] for r in c.query("select column_name from information_schema.columns where table_schema = 'public' and table_name = $1", [t])}
        if t == "family_sessions" and c.one("select count(*) from family_sessions")[0]:
            continue                        # this hub knows who is signed in: a phone signed out since must stay signed out
        cols = [x for x in box["columns"] if x in have]
        at = [box["columns"].index(x) for x in cols]
        c.run(f"delete from {t}")
        names, marks = ", ".join(f'"{x}"' for x in cols), ", ".join(f"${i + 1}" for i in range(len(cols)))
        for row in box["rows"]:
            c.run(f"insert into {t} ({names}) values ({marks})", [fit(x, row[i]) for x, i in zip(cols, at)])
            n += 1
    c.run("commit")
except BaseException:
    c.run("rollback")
    raise
print(n)
"""


def say(msg):
    print(f"\033[1m== {msg}\033[0m", flush=True)


def load_json(path, default=None):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def write_root(path, text, mode):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".new"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, mode)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(text)
    os.chmod(tmp, mode)
    os.replace(tmp, path)


def settings():
    c = load_json(CONF, {}) or {}
    return {"dir": c.get("dir") or DIR, "keep": int(c.get("keep") or KEEP), "prefix": c.get("prefix") or "/opt/knowledge-galaxy"}


def who_owns(path):
    """The user a folder belongs to, as subprocess arguments: what happens inside it is done by them, not by root."""
    st = os.lstat(path)
    if st.st_uid in (0, os.geteuid()):
        return {}
    return {"user": st.st_uid, "group": st.st_gid, "extra_groups": []}


def run_as(path, cmd, **kw):
    return subprocess.run(cmd, cwd="/", env={"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "LANG": "C.UTF-8"}, timeout=3600, **who_owns(path), **kw)


def people(prefix, record=None):
    """[(id, name, home)]: the hub itself first. A home is worked out from the id, never read from a file."""
    rec = record if record is not None else (load_json(RECORD, {}) or {})
    ms = [m for m in rec.get("members") or [] if ID_RE.match(str(m.get("id") or ""))]
    if not ms:
        return [("hub", "this hub", prefix)]
    return [(m["id"], str(m.get("name") or m["id"]), prefix if i == 0 else HOME_BASE + m["id"]) for i, m in enumerate(ms)]


def version(prefix):
    r = run_as(prefix, ["head", "-c", "20", os.path.join(prefix, "VERSION")], capture_output=True, text=True)
    v = (r.stdout or "").strip()
    return v if re.fullmatch(r"\d{1,4}(?:\.\d{1,4}){1,3}", v) else "0"


def vkey(v):
    return tuple(int(x) for x in re.findall(r"\d+", str(v))[:4])


# ---------------------------------------------------------------------------------------------- making one
def pack_home(home, out):
    """That person's settings, notes and data, packed by their own user. -> a note when something is kept elsewhere."""
    have = [w for w in WANT if os.path.lexists(os.path.join(home, w))]
    if "config.json" not in have:
        raise SystemExit(f"{home} has no config.json: is Jarvis installed there?")
    skip = [f"--exclude=./{x}" for x in LOCAL_ONLY] + ["--exclude=node_modules", "--exclude=__pycache__", "--exclude=*.tmp"]
    with open(out, "wb") as f:
        r = run_as(home, ["tar", "-C", home, "--ignore-failed-read", "--warning=no-file-changed", *skip, "-cf", "-",
                          *["./" + w for w in have]], stdout=f, stderr=subprocess.PIPE)
    if r.returncode not in (0, 1):                      # 1: a file changed while it was read (Jarvis is running); it is whole
        raise SystemExit(f"{home} could not be packed: {r.stderr.decode('utf-8', 'replace')[-300:]}")
    n = run_as(home, ["python3", "-I", "-c", "import json,sys; print(json.load(open(sys.argv[1])).get('notes_dir') or 'notes')",
                      os.path.join(home, "config.json")], capture_output=True, text=True).stdout.strip()
    if n and os.path.normpath(n) not in ("notes", os.path.join(home, "notes")):
        return f"the notes are kept outside {home} ({n}): they are NOT in this backup"
    return None


def dump_tables(family_dir, out):
    if not os.path.isfile(os.path.join(family_dir, "family.json")):
        return None
    r = run_as(family_dir, ["/usr/bin/python3", "-I", "-B", "-c", _DUMP, family_dir, os.path.join(family_dir, "family.json"), *TABLES],
               capture_output=True)
    if r.returncode != 0:
        raise SystemExit("the family's tables could not be read: " + r.stderr.decode("utf-8", "replace").strip()[-300:])
    with open(out, "wb") as f:
        f.write(r.stdout)
    return json.loads(r.stdout).get("kind")


def make(folder, prefix, keep, label="", quiet=False):
    """-> (path, manifest). Written under another name and renamed when whole: a cut-off backup is never taken for one."""
    os.makedirs(folder, exist_ok=True)
    try:
        os.chmod(folder, 0o700)
    except OSError:
        print(f"   note: {folder} can't be made private (a network share?): make sure nobody else can read it")
    stamp = time.strftime("%Y%m%d-%H%M%S")
    path = os.path.join(folder, f"hearth-{stamp}{label}.tar.gz")
    work = tempfile.mkdtemp(prefix="hearth-backup-")      # 0700, root's
    notes = []
    try:
        pieces, rec = [], load_json(RECORD, {}) or {}
        who = people(prefix, rec)
        for pid, name, home in who:
            if not quiet:
                print(f"   {name}", flush=True)
            f = os.path.join(work, pid + ".tar")
            note = pack_home(home, f)
            if note:
                notes.append(f"{name}: {note}")
            pieces.append((f"home/{pid}.tar", f))
        kind = None
        if rec.get("members"):
            pieces.append(("family/record.json", RECORD))
            t = os.path.join(work, "tables.json")
            kind = dump_tables(FAMILY_DIR, t)
            if kind:
                pieces.append(("family/tables.json", t))
            for arc, name in (("family/family.json", "family.json"), ("family/accounts.json", "accounts.json")):
                src = os.path.join(FAMILY_DIR, name)
                if os.path.lexists(src):
                    dst = os.path.join(work, name)
                    with open(dst, "wb") as f:
                        if run_as(FAMILY_DIR, ["cat", src], stdout=f).returncode == 0:
                            pieces.append((arc, dst))
            if os.path.isfile(LOGINS):
                pieces.append(("family/db-logins.json", LOGINS))
        man = {"format": FORMAT, "version": version(prefix), "made": round(time.time()), "host": socket.gethostname(),
               "people": [{"id": p, "name": n} for p, n, _ in who], "family": bool(rec.get("members")), "family_db": kind, "notes": notes}
        m = os.path.join(work, "manifest.json")
        with open(m, "w", encoding="utf-8") as f:
            json.dump(man, f, indent=1)
        part = path + ".part"
        fd = os.open(part, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        try:
            with os.fdopen(fd, "wb") as raw, tarfile.open(fileobj=raw, mode="w:gz", compresslevel=6) as tar:
                for arc, src in [("manifest.json", m)] + pieces:
                    info = tarfile.TarInfo(arc)
                    info.size, info.mtime, info.mode = os.path.getsize(src), man["made"], 0o600
                    with open(src, "rb") as f:
                        tar.addfile(info, f)
                tar.close()
                raw.flush()
                os.fsync(raw.fileno())
            read_manifest(part, whole=True)                # it opens, and every byte reads back
            os.replace(part, path)
        except BaseException:
            try:
                os.unlink(part)
            except OSError:
                pass
            raise
    finally:
        shutil.rmtree(work, ignore_errors=True)
    if not label:
        mine = sorted(f for f in os.listdir(folder) if NAME_RE.match(f) and "before-restore" not in f)
        for f in mine[:-keep] if keep > 0 else []:
            os.unlink(os.path.join(folder, f))
    return path, man


def read_manifest(path, whole=False):
    """What a backup says is in it. whole: read every piece to the end too. Raises SystemExit in words."""
    try:
        with tarfile.open(path, "r:gz") as tar:
            first = tar.next()
            if first is None or first.name != "manifest.json" or first.size > 1_000_000:
                raise SystemExit(f"{path} is not a Hearth backup")
            man = json.loads(tar.extractfile(first).read())
            names = []
            for m in tar if whole else []:
                if m.isfile():
                    names.append((m.name, m.size))
                    f = tar.extractfile(m)
                    while f.read(1 << 20):
                        pass
    except (tarfile.TarError, OSError, EOFError, ValueError) as e:
        raise SystemExit(f"{path} can't be read as a backup ({e.__class__.__name__}: {str(e)[:120]})") from None
    if not isinstance(man, dict) or man.get("format") != FORMAT:
        raise SystemExit(f"{path} was made by a newer version of Hearth: update this hub first")
    man["pieces"] = names
    return man


def note_status(**kw):
    d = load_json(os.path.join(STATUS_DIR, "status.json"), {}) or {}
    d.update(kw)
    write_root(os.path.join(STATUS_DIR, "status.json"), json.dumps(d, indent=1) + "\n", 0o644)
    os.chmod(STATUS_DIR, 0o755)


def backup_now(s):
    say("Backing up the hub")
    try:
        path, man = make(s["dir"], s["prefix"], s["keep"])
    except BaseException as e:
        why = str(e) if isinstance(e, SystemExit) else f"{e.__class__.__name__}: {str(e)[:200]}"
        note_status(failed_at=round(time.time()), error=why[:300])
        raise
    note_status(at=man["made"], bytes=os.path.getsize(path), dir=s["dir"], version=man["version"], error=None, failed_at=None,
                notes=man["notes"])
    print(f"   {path}  ({os.path.getsize(path) / 1e6:.1f} MB)")
    for n in man["notes"]:
        print(f"   note: {n}")
    print("   It holds every key and password hash this hub has: keep copies somewhere private.")
    if s["dir"] == DIR:
        print("   It is on this same machine. For a copy that survives this machine: --dir with a mounted share.")
    return path


# ---------------------------------------------------------------------------------------------- putting one back
def same_machine_db(old, now):
    """A Postgres installed on the hub itself gets a new password on a new machine: keep the one that works here."""
    def local(d):
        return re.search(r"@(?:127\.0\.0\.1|localhost)[:/]", str((d or {}).get("url") or ""))
    a, b = old.get("database") or {}, now.get("database") or {}
    if local(a) and local(b) and b.get("password") and "PUT-" not in str(b["password"]):
        old["database"] = dict(a, url=b["url"], password=b["password"])
    return old


_PUT_HOME = """
import json, os, sys, time
home, stamp = sys.argv[1], sys.argv[2]
keep = os.path.join(home, "before-restore-" + stamp)
os.mkdir(keep, 0o700)
for w in sys.argv[3:]:
    p = os.path.join(home, w)
    if os.path.lexists(p):
        os.rename(p, os.path.join(keep, w))
"""
# after unpacking: this copy's own Postgres bookkeeping comes back, marked so that Jarvis pushes what was just restored
_AFTER_HOME = """
import json, os, shutil, sys
home, stamp = sys.argv[1], sys.argv[2]
old, new = os.path.join(home, "before-restore-" + stamp, "data"), os.path.join(home, "data")
os.makedirs(new, mode=0o700, exist_ok=True)
for f in (".sync-manifest.json", ".lease-local.json"):
    if os.path.isfile(os.path.join(old, f)) and not os.path.islink(os.path.join(old, f)):
        shutil.copy2(os.path.join(old, f), os.path.join(new, f))
p = os.path.join(new, ".lease-local.json")
if os.path.isfile(p):
    d = json.load(open(p))
    d["released"] = False
    json.dump(d, open(p, "w"))
"""


def unpack_home(home, tar_path, stamp):
    for step, args in ((_PUT_HOME, WANT), (None, ()), (_AFTER_HOME, ())):
        if step is None:
            with open(tar_path, "rb") as f:
                r = run_as(home, ["tar", "-C", home, "--no-same-owner", "-xf", "-"], stdin=f, capture_output=True)
        else:
            r = run_as(home, ["/usr/bin/python3", "-I", "-B", "-c", step, home, stamp, *args], capture_output=True)
        if r.returncode != 0:
            raise SystemExit(f"{home} could not be put back: {r.stderr.decode('utf-8', 'replace').strip()[-300:]}\n"
                             f"What was there before is in {home}/before-restore-{stamp}")


def ctl(a, *args):
    if not a.no_systemd:
        subprocess.run(["systemctl", *args], check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def services(ids):
    return [f"{BASE}-frontdoor", "knowledge-galaxy"] + [f"{BASE}-{i}" for i in ids]


def restore(a, s, path):
    man = read_manifest(path, whole=True)
    prefix = s["prefix"]
    here = version(prefix)
    if vkey(man["version"]) > vkey(here):
        raise SystemExit(f"this backup is from version {man['version']} and the hub is on {here}: update the hub first (./deploy/update.sh)")
    ids = [str(p.get("id")) for p in man.get("people") or []]
    if not ids or not all(ID_RE.match(i) for i in ids):
        raise SystemExit("the backup does not say whose it is")
    when = time.strftime("%B %d, %Y at %H:%M", time.localtime(man["made"]))
    names = ", ".join(str(p.get("name"))[:40] for p in man["people"])
    now_people = people(prefix) if os.path.exists(RECORD) else []
    now_family = bool((load_json(RECORD, {}) or {}).get("members"))
    later = [(p, n) for p, n, _ in now_people[1:] if p not in ids] if now_family else []
    if now_family and man["family"] and now_people[0][0] != ids[0]:
        raise SystemExit(f"this hub's first person is {now_people[0][1]} and the backup's is {man['people'][0].get('name')}: it is another hub's backup")
    print(f"This puts the hub back to {when} (version {man['version']}, made on {str(man.get('host'))[:60]}): {names}.")
    print("Everything since then (conversations, notes, settings, passwords) goes back to how it was. A backup of how things")
    print("are now is made first, and each person's present files stay beside the restored ones in before-restore-<time>.")
    for _, n in later:
        print(f"{n} joined after this backup: their Jarvis is switched off. Their folder stays, and adding them again brings it back.")
    if now_family and not man["family"]:
        raise SystemExit("this hub has a family and the backup is from before it had one: that can't be put back over a family")
    if not a.yes:
        try:
            if input("Type restore to go ahead: ").strip().lower() != "restore":
                print("nothing changed")
                return 1
        except (EOFError, KeyboardInterrupt):
            print("\nnothing changed")
            return 1
    say("First, a backup of how things are now")
    safety, _ = make(s["dir"], prefix, s["keep"], label="-before-restore")
    print(f"   {safety}")
    stamp = time.strftime("%Y%m%d-%H%M%S")
    work = tempfile.mkdtemp(prefix="hearth-restore-")
    try:
        with tarfile.open(path, "r:gz") as tar:            # only the pieces known by name, under names chosen here
            for m in tar:
                known = m.isfile() and (m.name in {f"home/{i}.tar" for i in ids} or m.name in
                                        ("family/record.json", "family/family.json", "family/accounts.json", "family/tables.json", "family/db-logins.json"))
                if known:
                    with open(os.path.join(work, m.name.replace("/", "-")), "wb") as f:
                        shutil.copyfileobj(tar.extractfile(m), f, 1 << 20)
        os.chmod(work, 0o700)
        piece = lambda n: os.path.join(work, n)            # noqa: E731
        say("Stopping the hub")
        for svc in services(ids):
            ctl(a, "stop", svc)
        for pid, _ in later:
            ctl(a, "disable", "--now", f"{BASE}-{pid}")
        say("Putting the hub's settings, notes and data back")
        cfg_now = json.loads(run_as(prefix, ["cat", os.path.join(prefix, "config.json")], capture_output=True).stdout or b"{}")
        unpack_home(prefix, piece(f"home-{ids[0]}.tar"), stamp)
        raw = run_as(prefix, ["cat", os.path.join(prefix, "config.json")], capture_output=True).stdout
        cfg = json.loads(raw)
        merged = same_machine_db(json.loads(raw), cfg_now)
        if merged != cfg:
            run_as(prefix, ["/usr/bin/python3", "-I", "-c", "import sys; open(sys.argv[1], 'w').write(sys.stdin.read())",
                            os.path.join(prefix, "config.json")], input=json.dumps(merged, indent=2).encode(), check=True)
        if man["family"]:
            say("Putting the family back")
            rec = load_json(piece("family-record.json"))
            if not rec or [m.get("id") for m in rec.get("members") or []] != ids:
                raise SystemExit("the backup's list of people does not match what is in it")
            write_root(RECORD, json.dumps(rec, indent=1) + "\n", 0o600)
            if os.path.isfile(piece("family-db-logins.json")):
                with open(piece("family-db-logins.json"), encoding="utf-8") as f:
                    write_root(LOGINS, f.read(), 0o600)
            setup = os.path.join(a.clone, "deploy", "family_setup.py")
            cmd = [sys.executable, setup, "--hub", prefix, "--upgrade"] + (["--no-systemd"] if a.no_systemd else [])
            env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
            fam = load_json(piece("family-family.json"), {}) or {}
            put_family_file(fam)
            if os.path.isfile(piece("family-accounts.json")):
                put_door_file("accounts.json", piece("family-accounts.json"))
            subprocess.run(cmd, check=True, env=env, stdout=None if a.verbose else subprocess.DEVNULL)     # users, folders, database, units
            for svc in services(ids):                        # (the family setup starts them)
                ctl(a, "stop", svc)
            for pid, name, home in people(prefix, rec)[1:]:
                print(f"   {name}")
                unpack_home(home, piece(f"home-{pid}.tar"), stamp)
            subprocess.run(cmd, check=True, env=env, stdout=None if a.verbose else subprocess.DEVNULL)     # their settings meet this hub's
            for svc in services(ids):
                ctl(a, "stop", svc)
            if os.path.isfile(piece("family-tables.json")):
                with open(piece("family-tables.json"), "rb") as f:
                    r = run_as(FAMILY_DIR, ["/usr/bin/python3", "-I", "-B", "-c", _LOAD, FAMILY_DIR, os.path.join(FAMILY_DIR, "family.json"), *TABLES],
                               stdin=f, capture_output=True)
                if r.returncode != 0:
                    raise SystemExit("the family's tables could not be put back: " + r.stderr.decode("utf-8", "replace").strip()[-300:])
                print(f"   the family's tables: {r.stdout.decode().strip()} rows")
    except BaseException:
        print(f"\nThe restore did not finish. How things were before it: {safety}")
        for svc in services(ids)[::-1]:
            ctl(a, "start", svc)
        raise
    finally:
        shutil.rmtree(work, ignore_errors=True)
    say("Starting the hub")
    ctl(a, "daemon-reload")
    for svc in services(ids)[::-1]:
        ctl(a, "start", svc)
    print(f"   Done: the hub is as it was on {when}. Passwords are the ones from then.")
    print(f"   How things were before this: {safety}")
    return 0


def put_door_file(name, src):
    """A file into the sign-in's folder, as the folder's own user (made by root only when the folder is new)."""
    os.makedirs(FAMILY_DIR, exist_ok=True)
    with open(src, "rb") as f:
        run_as(FAMILY_DIR, ["/usr/bin/python3", "-I", "-c",
                            "import os, sys; p = sys.argv[1]; fd = os.open(p + '.new', os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600); "
                            "os.write(fd, sys.stdin.buffer.read()); os.close(fd); os.replace(p + '.new', p)",
                            os.path.join(FAMILY_DIR, name)], stdin=f, check=True)


def put_family_file(fam):
    """family.json: the family's name and the brain shelf's key come from the backup; the family setup fills in the rest."""
    with tempfile.NamedTemporaryFile("w", suffix=".json") as t:
        json.dump(fam, t)
        t.flush()
        put_door_file("family.json", t.name)


# ---------------------------------------------------------------------------------------------- settings
def install_self():
    with open(os.path.abspath(__file__), encoding="utf-8") as f:
        write_root(SCRIPT, f.read(), 0o755)


def nightly(a, s, on):
    units = [os.path.join(UNIT_DIR, "hearth-backup." + k) for k in ("service", "timer")]
    if on:
        install_self()
        write_root(units[0], SERVICE.format(script=SCRIPT), 0o644)
        write_root(units[1], TIMER, 0o644)
        ctl(a, "daemon-reload")
        ctl(a, "enable", "--now", "hearth-backup.timer")
    else:
        ctl(a, "disable", "--now", "hearth-backup.timer")
        for u in units + [SCRIPT]:
            try:
                os.unlink(u)
            except OSError:
                pass
        ctl(a, "daemon-reload")
    note_status(nightly=bool(on))
    print(f"nightly backups: {'ON, about 3:20 every night, into ' + s['dir'] + ', the last ' + str(s['keep']) + ' kept' if on else 'off'}")


def listing(s):
    try:
        files = sorted(f for f in os.listdir(s["dir"]) if NAME_RE.match(f))
    except OSError:
        files = []
    if not files:
        print(f"no backups in {s['dir']} yet (sudo ./deploy/setup.sh backup)")
    for f in files:
        p = os.path.join(s["dir"], f)
        print(f"   {p}  {os.path.getsize(p) / 1e6:8.1f} MB" + ("   (made before a restore; kept until you delete it)" if "before-restore" in f else ""))


def main(argv=None):
    ap = argparse.ArgumentParser(prog="setup.sh backup", description="Back up the whole hub, and put it back.")
    ap.add_argument("--hub", default="", help=argparse.SUPPRESS)
    ap.add_argument("--nightly", choices=("on", "off"))
    ap.add_argument("--dir", default="", help="where backups go from now on")
    ap.add_argument("--keep", type=int, default=0, help="how many to keep (default 14)")
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--check", default="", metavar="FILE")
    ap.add_argument("--restore", default="", metavar="FILE")
    ap.add_argument("--yes", action="store_true", help="restore without asking (for scripts)")
    ap.add_argument("--refresh", action="store_true", help="(the installer) bring the nightly copy of this script up to date")
    ap.add_argument("--verbose", action="store_true")
    ap.add_argument("--no-systemd", action="store_true", help=argparse.SUPPRESS)
    a = ap.parse_args(argv)
    if os.geteuid() != 0:
        raise SystemExit("run as root (sudo)")
    a.clone = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    s = settings()
    new = dict(s)
    if a.hub:
        new["prefix"] = os.path.abspath(a.hub)
    if a.dir:
        if not os.path.isabs(a.dir):
            raise SystemExit("--dir needs a full path, like /mnt/nas/hearth")
        if a.dir.rstrip("/").startswith((new["prefix"].rstrip("/") + "/", HOME_BASE)) or a.dir.rstrip("/") == new["prefix"].rstrip("/"):
            raise SystemExit("not inside Jarvis's own folder: the backups would be readable by Jarvis, and back themselves up")
        new["dir"] = a.dir.rstrip("/")
    if a.keep:
        if a.keep < 1:
            raise SystemExit("--keep: 1 or more")
        new["keep"] = a.keep
    if new != s or (a.nightly and not os.path.exists(CONF)):
        write_root(CONF, json.dumps(new, indent=1) + "\n", 0o644)
        s = new
    if a.refresh:
        if os.path.exists(os.path.join(UNIT_DIR, "hearth-backup.timer")):
            install_self()
        return 0
    if a.list:
        listing(s)
        return 0
    if a.check:
        m = read_manifest(a.check, whole=True)
        print(f"a whole, readable backup: version {m['version']}, made {time.strftime('%Y-%m-%d %H:%M', time.localtime(m['made']))} on {m.get('host')}")
        for name, size in m["pieces"]:
            print(f"   {name:<28} {size / 1e6:8.1f} MB")
        for n in m.get("notes") or []:
            print(f"   note: {n}")
        return 0
    if a.nightly:
        nightly(a, s, a.nightly == "on")
        return 0
    if (a.dir or a.keep) and not a.restore:
        print(f"backups go to {s['dir']}; the last {s['keep']} are kept")
    os.makedirs(STATUS_DIR, exist_ok=True)
    with open(os.path.join(STATUS_DIR, "lock"), "w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise SystemExit("another backup or restore is running") from None
        if a.restore:
            return restore(a, s, a.restore)
        backup_now(s)
    return 0


if __name__ == "__main__":
    sys.exit(main())
