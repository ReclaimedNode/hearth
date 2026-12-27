#!/usr/bin/env python3
"""The root side of "add, rename or remove someone on the Settings page" (1.10.0). Standard library only.

The front door (the sign-in) runs as its own unprivileged user. It cannot make a Linux user, a folder in /opt or a
service, so it does not change who is in the family: a MASTER account ASKS, the front door leaves one small request
file, and systemd starts this script as root:

    /opt/jarvis-family/change/request.json     {"id", "action", "member", "name", "role", "house", "app", "state", "by"}

What may be asked is fixed here, and nothing else is done whatever the file says:

    add      a new person: a name and adult|child
    rename   the name someone signs in with and is called (their folder, database and history stay where they are)
    role     adult <-> child
    remove   their Jarvis is switched off, they are signed out, and their folder is MOVED to the archive
             (/var/lib/jarvis-family/archive, root only). Nothing is deleted: that stays a job for someone at the server.
    house    on | off: this person's Jarvis is given the household's Home Assistant link (the first person's address and
             token, which the page never sees), or has it taken away (1.14.0)
    app      on | off: this person's Jarvis is given one of the household's app connections (the first person's
             mcp.servers entry, address and token, which the page never sees), or has it taken away (1.29.0)

    setting  one of the household's settings (2.1.0): Home Assistant, web search, Google ... The clone's hub_settings.py knows which there are, tries
             what was typed, and saves it in the first person's config; everyone's Jarvis is then handed it. On standard input, never logged
    backup   the nightly backup on | off (2.1.0). The only thing a hub without a family may ask for (conf "only")
    key      a push relay key (2.1.0): the clone's setup_app.py hands it to the relay; when this hub had no relay before, everyone's
             Jarvis is handed the setting. The key goes in on standard input and is never logged or shown again

The request is data, never a command: the action is one of nine words, a member is an id that already exists, a name
is letters, digits, spaces and ' - . only, a role is one of two words, house is on or off, an app is a short id of lower-case letters, digits and _. This script checks that and then runs the git
clone's deploy/family_setup.py (root's own code: the same one the installer runs), which checks it all again against
root's own record of the family (/etc/jarvis-family.json) and refuses what must not happen: removing the first
person or the last master, making the first person a child, two people with one name.

The result goes to /var/lib/jarvis-family/status.json (root-owned, readable by everyone): the Settings page reads it.

Installed as /usr/local/sbin/jarvis-family-change by deploy/family_setup.py (--page-changes on); started by
jarvis-family-change.path -> jarvis-family-change.service. Off until switched on.
"""
import fcntl
import json
import os
import re
import stat
import subprocess
import sys
import time

def _base():
    """"hearth" or, on a hub installed before 2.3.0, "jarvis": the same as hub_names.py, which this script can't import where root keeps it."""
    try:
        with open(os.environ.get("HEARTH_NAMES") or "/etc/hearth/names", encoding="utf-8") as f:
            return "hearth" if f.read(40).strip() == "hearth" else "jarvis"
    except (OSError, ValueError):
        return "jarvis"


BASE = _base()
CONF = f"/etc/{BASE}-family-change.conf"
ACTIONS = ("add", "rename", "role", "remove", "house", "app", "key", "setting", "backup")
ID_RE = re.compile(r"^[a-z0-9]{1,24}$")
REQ_ID_RE = re.compile(r"^[0-9a-f]{6,24}$")
APP_ID_RE = re.compile(r"^[a-z0-9_]{1,24}$")
KEY_RE = re.compile(r"^HEARTH(-[0-9A-Z]{5}){4}$")
VERSION_RE = re.compile(r"^\d{1,4}(?:\.\d{1,4}){1,3}$")
REQUEST_MAX = 8192
ITEM_RE = re.compile(r"^[a-z]{2,16}$")
VALUES_MAX = 6000                              # as hub_settings.MOST
ENV = {"PATH": "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin", "LANG": "C.UTF-8", "HOME": "/root",
       "PYTHONDONTWRITEBYTECODE": "1"}


def valid_name(name):
    """A person's name as it may be asked for from the page (the same rule as frontdoor.valid_name)."""
    if not isinstance(name, str):
        return None
    n = " ".join(name.split())
    if not 1 <= len(n) <= 24 or not n[0].isalpha():
        return None
    if any(not (ch.isalnum() or ch in " '-.") for ch in n):
        return None
    return n if re.sub(r"[^a-z0-9]", "", n.lower()) else None


def load_conf(path):
    with open(path, encoding="utf-8") as f:
        c = json.load(f)
    for k in ("clone", "prefix", "state", "request"):
        if not c.get(k) or not os.path.isabs(str(c[k])):
            raise SystemExit(f"{path}: {k} is missing")
    c.setdefault("python", "/usr/bin/python3")
    c.setdefault("timeout", 1200)
    return c


def read_small(path, limit):
    """A few bytes of a plain file in a folder root does not own: never through a link, never a device or a pipe."""
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except OSError:
        return None
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            return None
        return os.read(fd, limit + 1)
    finally:
        os.close(fd)


def take_request(path):
    """The waiting request, read and REMOVED (the path unit starts this script for as long as the file exists),
    whatever it is: a file, a link, a folder. -> the raw bytes, or None."""
    d = os.path.dirname(path)
    if os.path.islink(d):                                 # its folder is made by root as a real one: a link was put there since
        os.unlink(d)
        return None
    if not os.path.lexists(path):
        return None
    raw = read_small(path, REQUEST_MAX)
    try:
        if os.path.isdir(path) and not os.path.islink(path):
            os.rmdir(path)
        else:
            os.unlink(path)
    except OSError:
        try:                                                  # a folder with something in it: out of the way, so the
            os.rename(path, path + ".bad")                    # path unit stops starting this script for it
        except OSError:
            pass
    return raw if raw is not None else b""


def parse(raw):
    """-> (request, None) when it is one of the things that may be asked, else (None, why not)."""
    if not raw or len(raw) > REQUEST_MAX:
        return None, "the request was empty or too long"
    try:
        d = json.loads(raw.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return None, "the request was not readable"
    if not isinstance(d, dict):
        return None, "the request was not readable"
    out = {"id": str(d.get("id") or ""), "action": d.get("action"), "by": str(d.get("by") or "")}
    if not REQ_ID_RE.match(out["id"]):
        out["id"] = f"{int(time.time() * 1000):x}"
    if out["action"] not in ACTIONS:
        return None, "that is not something the Settings page can ask for"
    if not ID_RE.match(out["by"]):
        return None, "the request does not say who asked"
    if out["action"] == "key":
        out["key"] = str(d.get("key") or "")
        return (out, None) if KEY_RE.match(out["key"]) and out["key"].isascii() else (None, "that is not a key")
    if out["action"] == "backup":
        out["state"] = d.get("state")
        return (out, None) if out["state"] in ("on", "off") else (None, "the backup is switched on or off")
    if out["action"] == "setting":
        v = d.get("values") if isinstance(d.get("values"), dict) else {}
        out["item"] = str(d.get("item") or "")
        out["typed"] = {"item": out["item"], "values": v, "anyway": d.get("anyway") is True, "clear": d.get("clear") is True}
        if not ITEM_RE.match(out["item"]) or not all(isinstance(x, (str, bool)) for x in v.values()) or len(json.dumps(out["typed"])) > VALUES_MAX:
            return None, "that is not a setting"
        return out, None
    if out["action"] != "add":
        out["member"] = str(d.get("member") or "")
        if not ID_RE.match(out["member"]):
            return None, "the request does not name a person"
    if out["action"] in ("add", "rename"):
        out["name"] = valid_name(d.get("name"))
        if not out["name"]:
            return None, "a name is letters, digits, spaces and ' - . (up to 24), starting with a letter"
    if out["action"] in ("add", "role"):
        out["role"] = d.get("role")
        if out["role"] not in ("adult", "child"):
            return None, "the role must be adult or child"
    if out["action"] == "house":
        out["house"] = d.get("house")
        if out["house"] not in ("on", "off"):
            return None, "Home Assistant is switched on or off"
    if out["action"] == "app":                       # 1.29.0: one of the household's app connections, on or off for them
        out["app"], out["state"] = str(d.get("app") or ""), d.get("state")
        if not APP_ID_RE.match(out["app"]):
            return None, "the request does not name an app connection"
        if out["state"] not in ("on", "off"):
            return None, "an app connection is switched on or off"
    return out, None


def command(conf, req):
    """What root runs for this request: the clone's family_setup.py with fixed options. Every value that came from
    the request has been matched against a strict pattern by parse(), and is passed as its own argument."""
    if req["action"] == "backup":
        return [conf["python"], "-I", os.path.join(conf["clone"], "deploy", "backup.py"), "--hub", conf["prefix"], "--nightly", req["state"]]
    cmd = [conf["python"], "-I", os.path.join(conf["clone"], "deploy", "family_setup.py"), "--hub", conf["prefix"],
           "--from-page", "--by", req["by"]] + [str(x) for x in conf.get("setup_args") or []]   # (the self-test: --no-systemd)
    if req["action"] == "add":
        return cmd + ["--add", f"{req['name']}:{req['role']}"]
    if req["action"] == "rename":
        return cmd + ["--rename", req["member"], req["name"]]
    if req["action"] == "role":
        return cmd + ["--role", req["member"], req["role"]]
    if req["action"] == "house":
        return cmd + ["--house", req["member"], req["house"]]
    if req["action"] == "key":
        return cmd + ["--relay-key"]                          # the key itself: on standard input, not where `ps` shows it
    if req["action"] == "setting":
        return cmd + ["--setting"]                            # what was typed: on standard input too
    if req["action"] == "app":
        return cmd + ["--app", req["member"], req["app"], req["state"]]
    return cmd + ["--remove", req["member"]]


def version_of(text):
    v = (text or b"").decode("utf-8", "replace").strip().split("\n")[0].strip()
    return v if VERSION_RE.match(v) else "?"


class Changer:
    def __init__(self, conf):
        self.c, self.state, self.status = conf, conf["state"], {}

    def write(self, **kw):
        """<state>/status.json, written whole and swapped in, 0644. In a folder only root can write."""
        self.status.update(kw, at=round(time.time(), 1))
        tmp = os.path.join(self.state, "status.json.tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self.status, f, indent=1)
        os.chmod(tmp, 0o644)
        os.replace(tmp, os.path.join(self.state, "status.json"))

    def log(self, line):
        fd = os.open(os.path.join(self.state, "last.log"), os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
        with os.fdopen(fd, "a", encoding="utf-8") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + line.rstrip() + "\n")

    def refuse(self, why):
        self.log("refused: " + why)
        self.write(result="failed", stage=None, error=why)

    def ready(self):
        """Why this machine cannot make the change right now, or None."""
        script = os.path.join(self.c["clone"], "deploy", "family_setup.py")
        if not os.path.isfile(script):
            return ("the copy of Jarvis this was installed from is no longer on the server, so this has to be done there: "
                    "sudo ./deploy/setup.sh family --help")
        here = version_of(read_small(os.path.join(self.c["clone"], "VERSION"), 64))
        there = version_of(read_small(os.path.join(self.c["prefix"], "VERSION"), 64))
        if here != there:
            return (f"the server has version {here} waiting and {there} installed. Update Jarvis first "
                    "(\"Jarvis, update yourself\"), then try again")
        return None

    def run(self, req):
        self.status = {"id": req["id"], "action": req["action"], "by": req["by"], "member": req.get("member"),
                       "name": req.get("name"), "role": req.get("role"), "house": req.get("house"),
                       "app": req.get("app"), "state": req.get("state"), "item": req.get("item")}
        self.write(result=None, stage="working", started=round(time.time(), 1))
        why = self.ready()
        if why:
            return self.refuse(why)
        cmd = command(self.c, req)
        self.log("---- " + req["action"] + " asked for by " + req["by"] + ": " + " ".join(cmd[-2:] if req["action"] not in ("remove", "key", "setting") else cmd[-1:]))
        logfd = os.open(os.path.join(self.state, "last.log"), os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
        try:
            with os.fdopen(logfd, "a", encoding="utf-8") as out:
                feed = {"input": req["key"] + "\n"} if req["action"] == "key" else {"input": json.dumps(req["typed"]) + "\n"} if req["action"] == "setting" else {"stdin": subprocess.DEVNULL}
                r = subprocess.run(cmd, **feed, stdout=out, stderr=subprocess.PIPE, text=True, env=ENV,
                                   cwd="/", timeout=self.c["timeout"])
        except subprocess.TimeoutExpired:
            return self.refuse("it did not finish in time; someone needs to look at the server")
        except OSError as e:
            return self.refuse(f"it could not be started ({e.__class__.__name__})")
        err = (r.stderr or "").strip()
        if err:
            self.log(err[-2000:])
        if r.returncode != 0:
            last = [ln.strip() for ln in err.splitlines() if ln.strip()]
            return self.write(result="failed", stage=None,
                              error=re.sub(r"[^\x20-\x7e -￿]", "", last[-1])[:300] if last else "it stopped with an error")
        self.log("---- done")
        self.write(result="done", stage=None)


def main():
    conf_path = CONF
    if len(sys.argv) == 3 and sys.argv[1] == "--conf":       # (the unit's command line is fixed; this is for the self-test)
        conf_path = sys.argv[2]
    conf = load_conf(conf_path)
    os.makedirs(conf["state"], mode=0o755, exist_ok=True)
    lock = open(os.path.join(conf["state"], "lock"), "w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        return 0                                             # one at a time: the run in progress takes what is waiting next
    ch = Changer(conf)
    try:                                                     # the log holds the last few runs, not every run ever
        lp = os.path.join(conf["state"], "last.log")
        if os.path.getsize(lp) > 1_000_000:
            os.replace(lp, lp + ".1")
    except OSError:
        pass
    for _ in range(4):                                       # a request made while one was running is taken straight after
        raw = take_request(conf["request"])
        if raw is None:
            break
        req, why = parse(raw)
        if req and conf.get("only") and req["action"] not in conf["only"]:
            req, why = None, "that is not something this hub's page can ask for"
        if not req:
            ch.status = {"id": f"{int(time.time() * 1000):x}"}
            ch.refuse(why)
            continue
        try:
            ch.run(req)
        except Exception as e:  # noqa: BLE001
            ch.write(result="failed", stage=None, error=f"{e.__class__.__name__}: {str(e)[:200]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
