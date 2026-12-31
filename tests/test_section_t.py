#!/usr/bin/env python3
"""Section T: "Jarvis, update yourself" (1.7.0).

Jarvis asks; root does it. Checked here, with no root and no systemd:
  * a real git repo (a bare "GitHub" and a clone), the real updater (deploy/self_update.py) and the real Jarvis side
    (update_link.py with tools.py), a stand-in for systemd's path unit (it starts the updater when a request file is in
    a WATCHED folder), and a stand-in installer in the repo that installs a version, fails, or leaves a preflight result;
  * off until switched on; a grown-up only; update and roll-back always ask first;
  * "is there an update?" installs nothing and reads out only what is newer;
  * an update is pulled and installed, and the person who asked is told how it went;
  * the old version is put back when the installer fails or preflight has a NEW failure (an old one does not count);
  * "how did the update go?" (1.9.0): completed with or without errors, put back and why, still running, or none yet;
    the same answer after a later "is there an update?" has replaced the status;
  * the request is the file's name: its contents, a link, a folder, or a file in a child's folder change nothing;
  * setup_update.py writes root's files outside Jarvis's folder and watches grown-ups' folders only.

    python3 tests/test_section_t.py
"""
import importlib
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import threading
import time
import types

SRC = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RESULTS = []


def check(name, ok, detail=""):
    RESULTS.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + name + (f"  ({str(detail)[:400]})" if detail and not ok else ""))


sys.path.insert(0, SRC)
from hub_names import BASE  # noqa: E402  (what this machine calls the hub's files: a new install and an old one differ)

WORK = tempfile.mkdtemp(prefix="jarvis-t-")
ORIGIN, AUTHOR, CLONE = (os.path.join(WORK, n) for n in ("origin.git", "author", "clone"))
PREFIX, KID, RILEY, STATE = (os.path.join(WORK, n) for n in ("opt-jarvis", "opt-jarvis-casey", "opt-jarvis-riley", "state"))
GIT_ENV = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t",
               GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_SYSTEM=os.devnull)
os.environ.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_SYSTEM=os.devnull)


def git(where, *args):
    r = subprocess.run(["git", "-C", where, *args], capture_output=True, text=True, env=GIT_ENV)
    if r.returncode:
        raise RuntimeError(f"git {args}: {r.stderr}")
    return r.stdout.strip()


INSTALLER = r'''#!/bin/sh
# the test's stand-in for deploy/install.sh: installs this commit's VERSION and leaves the preflight this commit "has"
here="$(cd "$(dirname "$0")/.." && pwd)"
echo "== stand-in installer: version $(cat "$here/VERSION")"
[ -f "$here/EXIT" ] && exit "$(cat "$here/EXIT")"
cp "$here/VERSION" "$TEST_PREFIX/VERSION"
mkdir -p "$TEST_PREFIX/logs"
python3 - "$here" "$TEST_PREFIX" <<'PY'
import json, os, sys, time
here, prefix = sys.argv[1:3]
failed = [l.strip() for l in open(os.path.join(here, "FAILS"))] if os.path.exists(os.path.join(here, "FAILS")) else []
json.dump({"at": time.time(), "pass": 49 - len(failed), "fail": len(failed), "warn": 1, "failed": failed, "warned": ["Setup checklist"]},
          open(os.path.join(prefix, "logs", "preflight-last.json"), "w"))
PY
'''


def release(version, note, exit_code=None, fails=None):
    """A commit on "GitHub": VERSION, a changelog entry, and how its installer behaves."""
    open(os.path.join(AUTHOR, "VERSION"), "w").write(version + "\n")
    log = os.path.join(AUTHOR, "CHANGELOG.md")
    old = open(log).read() if os.path.exists(log) else "# Jarvis — changes\n\nNewest first.\n"
    head, _, rest = old.partition("\n---\n")
    open(log, "w").write(head + f"\n---\n\n## {version} — 2026-11-20\n\n{note}\n" + ("\n---\n" + rest if rest else ""))
    for name, val in (("EXIT", exit_code), ("FAILS", "\n".join(fails) + "\n" if fails else None)):
        p = os.path.join(AUTHOR, name)
        if val is None:
            if os.path.exists(p):
                os.unlink(p)
        else:
            open(p, "w").write(str(val))
    git(AUTHOR, "add", "-A")
    git(AUTHOR, "commit", "-q", "-m", version)
    git(AUTHOR, "push", "-q", "origin", "main")
    return git(AUTHOR, "rev-parse", "HEAD")


subprocess.run(["git", "init", "-q", "--bare", "-b", "main", ORIGIN], check=True, env=GIT_ENV)
subprocess.run(["git", "init", "-q", "-b", "main", AUTHOR], check=True, env=GIT_ENV)
git(AUTHOR, "remote", "add", "origin", ORIGIN)
os.makedirs(os.path.join(AUTHOR, "deploy"))
open(os.path.join(AUTHOR, "deploy", "install.sh"), "w").write(INSTALLER)
os.chmod(os.path.join(AUTHOR, "deploy", "install.sh"), 0o755)
shutil.copy(os.path.join(SRC, "deploy", "self_update.py"), os.path.join(AUTHOR, "deploy", "self_update.py"))
C1 = release("9.0.0", "The first one. OLDNOTE.")
subprocess.run(["git", "clone", "-q", ORIGIN, CLONE], check=True, env=GIT_ENV)

# Jarvis's own folder (a grown-up's), a second grown-up's and a child's: tools.py + update_link.py, version 9.0.0 installed
for home in (PREFIX, RILEY, KID):
    os.makedirs(os.path.join(home, "data"))
    for f in ("tools.py", "update_link.py", "hub_names.py", "hub_home.py"):
        shutil.copy(os.path.join(SRC, f), os.path.join(home, f))
    open(os.path.join(home, "VERSION"), "w").write("9.0.0\n")
os.makedirs(os.path.join(PREFIX, "logs"))
json.dump({"at": time.time() - 100, "pass": 49, "fail": 0, "warn": 1, "failed": []}, open(os.path.join(PREFIX, "logs", "preflight-last.json"), "w"))

os.environ["JARVIS_UPDATE_STATE"] = STATE
sys.path.insert(0, PREFIX)
import tools  # noqa: E402
import update_link as UL  # noqa: E402

UL.WAIT_CHECK, UL.WAIT_START = 20, 10
ADULT = {"owner": {"id": "sam", "name": "Sam", "role": "adult"}}
CHILD = {"owner": {"id": "casey", "name": "Casey", "role": "child"}}
UL.STATE["cfg"] = ADULT
TOLD = []
fake_app = types.ModuleType("app_link")
fake_app.push_ready = lambda cfg, person=None: True
fake_app.post = lambda cfg, person, text, title="Jarvis", source="jarvis", **kw: (TOLD.append((person, text, title)) or ({"id": 1}, 1))
sys.modules["app_link"] = fake_app

names = lambda cfg: {t["name"] for t in tools.available(cfg)}   # noqa: E731

# ---------------------------------------------------------------- 1. off until switched on
r = tools.run(ADULT, "Sam", "check_update", {})
check("off: 'is there an update?' still says the version, and names the one command that switches it on",
      r.get("ok") and r.get("version") == "9.0.0" and r.get("can_update_by_voice") is False and "--self-update" in r.get("say", ""), r)
r2 = tools.run(ADULT, "Sam", "self_update", {}, confirmed=True)
check("off: 'update yourself' is not offered, does nothing and leaves no request behind",
      "self_update" not in names(ADULT) and "rollback_update" not in names(ADULT) and "check_update" in names(ADULT)
      and r2.get("ok") is False and "--self-update" in r2.get("error", "") and not os.path.exists(os.path.join(PREFIX, "update")), (names(ADULT), r2))

# ---------------------------------------------------------------- 2. setup_update.py: root's files, grown-ups only
ROOTFS = os.path.join(WORK, "rootfs")
FAMILY = os.path.join(WORK, "family.json")
json.dump({"members": [{"id": "sam", "role": "adult", "home": PREFIX}, {"id": "riley", "role": "adult", "home": RILEY},
                       {"id": "casey", "role": "child", "home": KID}]}, open(FAMILY, "w"))
setup = [sys.executable, os.path.join(SRC, "deploy", "setup_update.py"), "--root", ROOTFS, "--no-systemd", "--prefix", PREFIX, "--family-json", FAMILY]
r = subprocess.run(setup + ["--on", "--clone", os.path.join(WORK, "nope")], capture_output=True, text=True)
check("switching it on needs a git clone, and says where that is explained", r.returncode != 0 and "not a git clone" in r.stderr and "INSTALL-LINUX" in r.stderr, r.stderr)
r = subprocess.run(setup + ["--on", "--clone", CLONE], capture_output=True, text=True)
conf_p = os.path.join(ROOTFS, "etc", BASE + "-update.conf")
path_unit = open(os.path.join(ROOTFS, "etc", "systemd", "system", BASE + "-update.path")).read() if r.returncode == 0 else ""
svc_unit = open(os.path.join(ROOTFS, "etc", "systemd", "system", BASE + "-update.service")).read() if r.returncode == 0 else ""
made = json.load(open(conf_p)) if os.path.exists(conf_p) else {}
script_p = os.path.join(ROOTFS, "usr", "local", "sbin", BASE + "-self-update")
check("on: the clone, whose it is, and the folders that may ask are written down outside Jarvis's folder",
      r.returncode == 0 and made.get("clone") == CLONE and made.get("owner") and made.get("watch") == [PREFIX, RILEY] and made.get("branch") == "main"
      and not conf_p.startswith(PREFIX) and open(script_p).read() == open(os.path.join(CLONE, "deploy", "self_update.py")).read(), (r.stdout, r.stderr, made))
check("on: systemd watches the grown-ups' folders only (a child's is never listed) and runs one fixed command as root",
      f"PathExists={PREFIX}/update/update" in path_unit and f"PathExists={RILEY}/update/rollback" in path_unit and f"PathExists={PREFIX}/update/check" in path_unit
      and KID not in path_unit and f"Unit={BASE}-update.service" in path_unit and svc_unit.count("ExecStart=") == 1
      and svc_unit.split("ExecStart=")[1].split("\n")[0].endswith(script_p) and "User=" not in svc_unit, (path_unit, svc_unit))
check("on: each grown-up's Jarvis gets a private folder for its requests; the child's gets none",
      all(stat.S_IMODE(os.stat(os.path.join(h, "update")).st_mode) == 0o700 for h in (PREFIX, RILEY)) and not os.path.exists(os.path.join(KID, "update")))
show = subprocess.run(setup + ["--show"], capture_output=True, text=True).stdout
check("--show says what is set", "Self-update: on" in show and CLONE in show and RILEY in show, show)
shutil.rmtree(os.path.join(PREFIX, "update")); shutil.rmtree(os.path.join(RILEY, "update"))

# From here the test plays systemd itself: the same conf, the real updater, started when a request is in a watched folder.
os.makedirs(STATE)
CONF = os.path.join(WORK, BASE + "-update.conf")
json.dump({"clone": CLONE, "owner": made.get("owner") or "x", "prefix": PREFIX, "state": STATE, "watch": [PREFIX, RILEY], "branch": "main",
           "health": [], "wait": 5, "install_prefix_env": {"TEST_PREFIX": PREFIX},
           "allowed_signers": os.path.join(WORK, "no-signers")}, open(CONF, "w"))   # 1.26.2: never the hub's own /etc list
json.dump({"id": "0", "kind": "enabled", "result": "enabled", "at": time.time()}, open(os.path.join(STATE, "status.json"), "w"))
for h in (PREFIX, RILEY):
    os.makedirs(os.path.join(h, "update"), mode=0o700)
RUNS, STOP = [], threading.Event()


def path_unit_stand_in():
    while not STOP.is_set():
        if any(os.path.lexists(os.path.join(h, "update", k)) for h in (PREFIX, RILEY) for k in ("check", "update", "rollback")):
            r = subprocess.run([sys.executable, os.path.join(SRC, "deploy", "self_update.py"), "--conf", CONF], capture_output=True, text=True)
            RUNS.append((r.returncode, r.stderr[-300:]))
        time.sleep(0.15)


threading.Thread(target=path_unit_stand_in, daemon=True).start()
status = lambda: json.load(open(os.path.join(STATE, "status.json")))   # noqa: E731
installed = lambda: open(os.path.join(PREFIX, "VERSION")).read().strip()   # noqa: E731


def settle(kind, timeout=30):
    """Wait for the watcher to have told the person who asked (or for the status to be final)."""
    end = time.time() + timeout
    while time.time() < end:
        s = status()
        if s.get("kind") == kind and s.get("result") and not tools.load_json(UL.PENDING, None) and not UL.STATE["watching"]:
            return s
        time.sleep(0.2)
    return status()


# ---------------------------------------------------------------- 3. is there an update?
ALL4 = {"check_update", "self_update", "rollback_update", "update_report"}
check("on: a grown-up's Jarvis is offered all four; a child's is offered none of them", ALL4 <= names(ADULT) and not (ALL4 & names(CHILD)), names(CHILD))
rep0 = tools.run(ADULT, "Sam", "update_report", {})
check("'how did the update go?' before any update: says there has been none, and the version", rep0.get("state") == "none" and "No update has been run" in rep0.get("say", "") and "9.0.0" in rep0["say"], rep0)
r = tools.run(ADULT, "Sam", "check_update", {})
check("nothing newer: says the version and that it is the newest", r.get("ok") and r.get("update_available") is False and "9.0.0" in r.get("say", "") and "newest" in r["say"], r)
r = tools.run(ADULT, "Sam", "self_update", {})
check("'update yourself' with nothing newer: says so, and never asks 'shall I?' (2.0.0)", r.get("ok") and not r.get("needs_confirmation") and "already on the newest" in r.get("say", "")
      and "9.0.0" in r["say"] and tools.answer_pending(ADULT, "Sam", "yes") is None and installed() == "9.0.0", r)
C2 = release("9.1.0", "Gesture control for the toaster. NEWNOTE.")
r = tools.run(ADULT, "Sam", "check_update", {})
check("a newer version on GitHub: named, with what is new in it and nothing older; nothing is pulled or installed by looking",
      r.get("update_available") is True and r.get("newest") == "9.1.0" and r.get("version") == "9.0.0" and "NEWNOTE" in r.get("whats_new", "")
      and "OLDNOTE" not in r["whats_new"] and r.get("commits_behind") == 1 and installed() == "9.0.0" and git(CLONE, "rev-parse", "HEAD") == C1
      and "Do NOT call self_update" in r.get("note", ""), r)

# ---------------------------------------------------------------- 4. update yourself: asks first, then does it, then reports
r = tools.run(ADULT, "Sam", "self_update", {})
time.sleep(0.6)
check("'update yourself' asks first (it is a 'secure' action): nothing is requested until the yes",
      r.get("needs_confirmation") is True and "restart" in r.get("summary", "") and installed() == "9.0.0" and not os.listdir(os.path.join(PREFIX, "update"))
      and status().get("kind") == "check", r)
_real, UL._ask = UL._ask, lambda kind: (_ for _ in ()).throw(OSError("no folder"))
check("...and when it cannot look, it asks as before", tools.run(ADULT, "Sam", "self_update", {}).get("needs_confirmation") is True)
UL._ask = _real
rk = tools.run(CHILD, "Casey", "self_update", {}, confirmed=True)
check("a child's Jarvis refuses, even with a yes", rk.get("ok") is False and rk.get("limited") is True and installed() == "9.0.0", rk)
ans = tools.answer_pending(ADULT, "Sam", "yes, go ahead")
res = (ans or {}).get("result") or {}
s = settle("update")
check("after the yes: it says it is updating and will report back, the clone is pulled, the new version is installed",
      (ans or {}).get("confirmed") and res.get("ok") and res.get("updating") and "tell you how it went" in res.get("say", "") and s.get("result") == "updated"
      and installed() == "9.1.0" and git(CLONE, "rev-parse", "HEAD") == C2 and s.get("was") == "9.0.0" and s.get("now") == "9.1.0", (ans, s, RUNS[-2:]))
check("the person who asked is told how it went, through the Jarvis app: the version, what it was, and preflight's count",
      len(TOLD) == 1 and TOLD[0][0] == "Sam" and "9.1.0" in TOLD[0][1] and "was 9.0.0" in TOLD[0][1] and "49 pass, 0 fail, 1 warn" in TOLD[0][1], TOLD)
ctx1 = UL._context(ADULT, "Sam", "what's the weather")
check("...and once more with their next question (for someone at the page, or with no phone set up), not to anyone else, not twice",
      "9.1.0" in ctx1 and UL._context(ADULT, "Sam", "and tomorrow?") == "" and UL._context(ADULT, "Riley", "hello") == "", ctx1)
rp = tools.run(ADULT, "Sam", "update_report", {})
check("'how did the update go?': it completed, with no errors, which version from which, when, and preflight's count",
      rp.get("state") == "finished" and rp.get("completed") is True and rp.get("rolled_back") is False and rp.get("errors") == 0 and rp.get("warnings") == 1
      and rp.get("warning_checks") == ["Setup checklist"] and rp.get("failing_checks") == [] and "NAME each" in rp.get("note", "")
      and "Warning: Setup checklist." in rp["say"]
      and "completed, sir, with no errors" in rp["say"] and "version 9.1.0 (was 9.0.0)" in rp["say"] and "It finished today at" in rp["say"]
      and "49 pass, 0 fail, 1 warn" in rp["say"] and rp.get("from") == "9.0.0" and rp.get("to") == "9.1.0", rp)
r = tools.run(ADULT, "Sam", "self_update", {}, confirmed=True)
check("already on the newest: says so, installs nothing", r.get("ok") and "already on the newest" in r.get("say", "") and status().get("result") == "current", r)
tools.run(ADULT, "Sam", "check_update", {})
rp2 = tools.run(ADULT, "Riley", "update_report", {})
check("...and the same answer for anyone, after 'is there an update?' and a 'nothing to update' have replaced the status (root keeps a history)",
      status().get("kind") == "check" and rp2.get("say") == rp["say"] and rp2.get("to") == "9.1.0", (status().get("kind"), rp2))

# ---------------------------------------------------------------- 5. a worse version is put back
TOLD.clear()
release("9.2.0", "This one's installer breaks.", exit_code=3)
r = tools.run(ADULT, "Sam", "self_update", {}, confirmed=True)
s = settle("update")
check("the installer stops with an error: the clone goes back to the commit it was on and the old version is installed again",
      s.get("result") == "rolled_back" and s.get("tried") == "9.2.0" and s.get("now") == "9.1.0" and installed() == "9.1.0"
      and git(CLONE, "rev-parse", "HEAD") == C2 and "code 3" in s.get("reason", "") and not git(CLONE, "status", "--porcelain"), s)
check("...and the person is told which version did not hold, what is back, and why",
      len(TOLD) == 1 and "9.2.0 did not hold" in TOLD[0][1] and "version 9.1.0 back" in TOLD[0][1] and "code 3" in TOLD[0][1], TOLD)
rp = tools.run(ADULT, "Sam", "update_report", {})
check("'how did the update go?' after one that was put back: it did not complete, which version, what is back, why, and how that one is running",
      rp.get("rolled_back") is True and rp.get("completed") is False and "did not complete" in rp["say"] and "9.2.0 did not hold" in rp["say"]
      and "put version 9.1.0 back" in rp["say"] and "code 3" in rp["say"] and "Preflight on 9.1.0" in rp["say"] and "code 3" in str(rp.get("reason")), rp)
TOLD.clear()
release("9.2.1", "Installs, but a check that passed now fails.", fails=["voice: Jarvis speaks"])
tools.run(ADULT, "Sam", "self_update", {}, confirmed=True)
s = settle("update")
check("preflight has a failure it did not have before: put back too, and the failing check is named",
      s.get("result") == "rolled_back" and installed() == "9.1.0" and "voice: Jarvis speaks" in s.get("reason", "") and "voice: Jarvis speaks" in TOLD[0][1], (s, TOLD))
# a failure that was ALREADY there before the update is not the new version's fault (the Mac Studio is off, say)
json.dump({"at": time.time() - 50, "pass": 48, "fail": 1, "warn": 1, "failed": ["brain: the LAN model answers"]}, open(os.path.join(PREFIX, "logs", "preflight-last.json"), "w"))
TOLD.clear()
C4 = release("9.3.0", "Fine, on a day the LAN model is off.", fails=["brain: the LAN model answers"])
tools.run(ADULT, "Sam", "self_update", {}, confirmed=True)
s = settle("update")
check("a failure that was already there before the update does not count against it: the update stays, and the failure is reported",
      s.get("result") == "updated" and installed() == "9.3.0" and "48 pass, 1 fail" in TOLD[0][1] and "brain: the LAN model answers" in TOLD[0][1], (s, TOLD))

rp = tools.run(ADULT, "Sam", "update_report", {})
check("'how did the update go?' when it completed with something failing: it says so, names it, and that it was failing before the update",
      rp.get("completed") is True and rp.get("errors") == 1 and "completed, sir:" in rp["say"] and "no errors" not in rp["say"] and "48 pass, 1 fail" in rp["say"]
      and "Failing: brain: the LAN model answers" in rp["say"] and "already failing before the update" in rp["say"]
      and rp.get("failing_checks") == ["brain: the LAN model answers"], rp)

# ---------------------------------------------------------------- 6. go back, on request
TOLD.clear()
r = tools.run(ADULT, "Sam", "rollback_update", {})
check("'go back to the version before' asks first too", r.get("needs_confirmation") is True and installed() == "9.3.0", r)
tools.answer_pending(ADULT, "Sam", "yes")
s = settle("rollback")
check("after the yes: one step back, to the version from before the last update, and told so",
      s.get("result") == "rolled_back" and s.get("asked") is True and installed() == "9.1.0" and git(CLONE, "rev-parse", "HEAD") == C2
      and len(TOLD) == 1 and "back on version 9.1.0" in TOLD[0][1] and "as you asked" in TOLD[0][1], (s, TOLD))
rp = tools.run(ADULT, "Sam", "update_report", {})
check("'how did the update go?' after going back on request: that completed, and which version is back",
      rp.get("rolled_back") is True and rp.get("completed") is True and "back on version 9.1.0, as you asked" in rp["say"] and "I was on 9.3.0" in rp["say"], rp)
r = tools.run(ADULT, "Sam", "rollback_update", {}, confirmed=True)
check("there is one step back, not two: asked again, it says there is no earlier version on record and changes nothing",
      r.get("ok") is False and "no earlier version" in r.get("error", "") and installed() == "9.1.0", r)
r = tools.run(ADULT, "Sam", "check_update", {})
check("after going back, the newer version is on offer again (going back is not a refusal to ever update)",
      r.get("update_available") is True and r.get("newest") == "9.3.0" and r.get("version") == "9.1.0", r)

# ---------------------------------------------------------------- 7. what stops it
open(os.path.join(CLONE, "VERSION"), "a").write("# edited by hand on the server\n")
r = tools.run(ADULT, "Sam", "self_update", {}, confirmed=True)
check("a clone with local changes is not pulled over: it says so and installs nothing",
      r.get("ok") is False and "local changes" in r.get("error", "") and installed() == "9.1.0" and not tools.load_json(UL.PENDING, None), r)
rp = tools.run(ADULT, "Sam", "update_report", {})
check("'how did the update go?' after one that could not start: it did not work, and why", rp.get("completed") is False and "did not work" in rp["say"] and "local changes" in rp["say"], rp)
r = tools.run(ADULT, "Sam", "check_update", {})
check("...and 'is there an update?' says why it cannot", "local changes" in str(r.get("cannot_update_because")), r)
git(CLONE, "checkout", "-q", "VERSION")
json.dump({"id": "busy1", "kind": "update", "result": None, "stage": "installing", "at": time.time()}, open(os.path.join(STATE, "status.json"), "w"))
n_runs = len(RUNS)
r = tools.run(ADULT, "Sam", "self_update", {}, confirmed=True)
r2 = tools.run(ADULT, "Sam", "rollback_update", {}, confirmed=True)
json.dump({"id": "busy1", "kind": "update", "result": None, "stage": "installing", "to": "9.9.0", "started": time.time() - 185, "at": time.time()}, open(os.path.join(STATE, "status.json"), "w"))
rp = tools.run(ADULT, "Sam", "update_report", {})
check("'how did the update go?' while one is running: still running, what it is doing, for how long",
      rp.get("state") == "running" and "still running" in rp["say"] and "installing version 9.9.0" in rp["say"] and "3 minutes in" in rp["say"], rp)
check("while an update is running, a second one is not started and a roll-back waits",
      "already running" in r.get("say", "") and r2.get("ok") is False and "running right now" in r2.get("error", "") and len(RUNS) == n_runs, (r, r2))

# ---------------------------------------------------------------- 8. the request is the file's name, nothing more
json.dump({"id": "x1", "kind": "check", "result": "checked", "at": time.time()}, open(os.path.join(STATE, "status.json"), "w"))
before_id = status()["id"]
os.makedirs(os.path.join(KID, "update"))
open(os.path.join(KID, "update", "update"), "w").write("please")
time.sleep(1.2)
check("a request in a folder that is not watched (a child's Jarvis) is never looked at", status()["id"] == before_id and installed() == "9.1.0" and os.path.exists(os.path.join(KID, "update", "update")))
canary = os.path.join(WORK, "canary")
open(canary, "w").write("still here")
open(os.path.join(PREFIX, "update", "check"), "w").write(f"$(rm -f {canary}); rm -f {canary}\n--conf /tmp/evil\n{{\"clone\": \"/tmp/evil\", \"kind\": \"update\"}}\n")
end = time.time() + 20
while time.time() < end and status()["id"] == before_id:
    time.sleep(0.2)
s = status()
check("what a request file CONTAINS is never read: a file full of commands is a plain 'check', and nothing in it runs",
      s.get("kind") == "check" and s.get("result") == "checked" and os.path.exists(canary) and installed() == "9.1.0" and s.get("asker") == os.path.basename(PREFIX), s)
before_id = s["id"]
os.symlink(canary, os.path.join(PREFIX, "update", "check"))
os.makedirs(os.path.join(RILEY, "update", "check", "deep"))
end = time.time() + 20
while time.time() < end and (status()["id"] == before_id or os.path.lexists(os.path.join(PREFIX, "update", "check")) or os.path.lexists(os.path.join(RILEY, "update", "check"))):
    time.sleep(0.2)
time.sleep(0.5)
check("a request that is a link or a folder is removed as it is (the link's target is untouched) and cannot keep the updater spinning",
      not os.path.lexists(os.path.join(PREFIX, "update", "check")) and not os.path.lexists(os.path.join(RILEY, "update", "check"))
      and open(canary).read() == "still here" and status()["id"] != before_id, (status(), os.listdir(os.path.join(PREFIX, "update"))))
os.unlink(os.path.join(PREFIX, "VERSION"))
os.symlink("/etc/hostname", os.path.join(PREFIX, "VERSION"))
before_id = status()["id"]
open(os.path.join(PREFIX, "update", "check"), "w").close()
end = time.time() + 20
while time.time() < end and status()["id"] == before_id:
    time.sleep(0.2)
s = status()
check("the installed version is read from Jarvis's folder as a few bytes of a plain file: a link there is not followed",
      s.get("installed") == "?" and s.get("kind") == "check", s)
os.unlink(os.path.join(PREFIX, "VERSION"))
open(os.path.join(PREFIX, "VERSION"), "w").write("9.1.0\n")
st = os.stat(os.path.join(STATE, "status.json"))
check("the result is written where only root writes and everyone may read: never inside a Jarvis folder",
      stat.S_IMODE(st.st_mode) == 0o644 and not STATE.startswith(PREFIX) and sorted(os.listdir(os.path.join(PREFIX, "update"))) == []
      and all(rc == 0 for rc, _e in RUNS), (oct(st.st_mode), os.listdir(os.path.join(PREFIX, "update")), [r for r in RUNS if r[0]]))
# ---------------------------------------------------------------- 9. through the real server: asked in words, a yes, the report
# (tests/update_e2e_helper.py: server.py itself, a stand-in brain, the same updater and "GitHub" as above)
git(CLONE, "reset", "-q", "--hard", C2)
release("9.4.0", "A clean one.")
E2E = os.path.join(WORK, "e2e-jarvis")
os.makedirs(os.path.join(E2E, "update"), mode=0o700)
os.makedirs(os.path.join(E2E, "logs"))
open(os.path.join(E2E, "VERSION"), "w").write("9.1.0\n")
json.dump({"at": time.time() - 50, "pass": 49, "fail": 0, "warn": 1, "failed": []}, open(os.path.join(E2E, "logs", "preflight-last.json"), "w"))
conf = json.load(open(CONF))
conf.update(prefix=E2E, watch=[E2E], install_prefix_env={"TEST_PREFIX": E2E})
json.dump(conf, open(CONF, "w"))
json.dump({"id": "0", "kind": "enabled", "result": "enabled", "at": time.time()}, open(os.path.join(STATE, "status.json"), "w"))
STOP.set(); time.sleep(0.4); STOP.clear()


def path_unit_e2e():
    while not STOP.is_set():
        if any(os.path.lexists(os.path.join(E2E, "update", k)) for k in ("check", "update", "rollback")):
            subprocess.run([sys.executable, os.path.join(SRC, "deploy", "self_update.py"), "--conf", CONF], capture_output=True, text=True)
        time.sleep(0.15)


threading.Thread(target=path_unit_e2e, daemon=True).start()
pr = subprocess.run([sys.executable, os.path.join(SRC, "tests", "update_e2e_helper.py"), SRC, E2E], capture_output=True, text=True, timeout=240,
                    env=dict(os.environ, JARVIS_UPDATE_STATE=STATE, PYTHONDONTWRITEBYTECODE="1"))
line = next((ln for ln in pr.stdout.splitlines() if ln.startswith("RESULT ")), None)
E = json.loads(line[7:]) if line else {}
check("the real server loads it, and a grown-up asking 'is there an update?' gets the three tools and a real answer",
      E.get("loaded") and (E.get("status") or {}).get("enabled") is True and E.get("check", {}).get("tools") == ["check_update"]
      and E["check"]["offered"] == ["check_update", "rollback_update", "self_update", "update_report"] and "9.4.0" in E["check"]["answer"], (E.get("check"), pr.stderr[-600:]))
check("'update yourself' in words: Jarvis asks 'shall I?' and shows the yes / no; 'no' leaves everything as it was",
      "self_update" in E.get("ask", {}).get("tools", []) and (E["ask"].get("action") or {}).get("type") == "confirm" and "restart" in E["ask"]["answer"]
      and E["ask"]["version"] == "9.1.0" and E.get("no", {}).get("version") == "9.1.0" and E["no"].get("requests") == [], (E.get("ask"), E.get("no")))
check("'how did the update go?' in words, afterwards: the report tool is used and the answer is that it completed with no errors, and when",
      E.get("report", {}).get("tools") == ["update_report"] and "completed, sir, with no errors" in E["report"]["answer"] and "version 9.4.0 (was 9.1.0)" in E["report"]["answer"]
      and "today at" in E["report"]["answer"] and "update_report" in E["report"].get("offered", []), E.get("report"))
check("a brain's own mark naming the tool ('... one warning [update report].') is taken out of what is shown and of what is kept (1.9.1)",
      "[" not in E.get("report", {}).get("answer", "[") and E["report"]["answer"].rstrip().endswith(".") and "[" not in E["report"].get("kept", "["), E.get("report"))
check("...by rule: [tool], a tool's name in brackets when that tool ran, '[tool: name]'; never a note or web citation, another bracket, or a tool that did not run",
      E.get("marks") == ["fifty pass, nought fail, one warning.", "Done, sir.", "It is 71 [3] and [W1] says so", "All well. Next", "x",
                         "Lights off [ha control].", "See [the notes] and [tooling]"], E.get("marks"))
sys.path.append(SRC)
import speech_text  # noqa: E402
check("the voice never reads a mark aloud by another road either: [tool], [tools] and '[Tool: name]' are dropped, citations too",
      speech_text.for_ear("Done [tool] and [Tool: update_report], 71°F [W1] [3].") == "Done and, 71 degrees Fahrenheit.", speech_text.for_ear("Done [tool] and [Tool: update_report], 71°F [W1] [3]."))
check("'yes': it says it is updating, the server installs the new version, and the next thing Jarvis says to that person is how it went (once)",
      "Updating" in E.get("yes", {}).get("answer", "") and E.get("after") == {"version": "9.4.0", "result": "updated"}
      and "HEARD" in E.get("next", {}).get("answer", "") and "9.4.0" in E["next"]["answer"] and "HEARD" not in E.get("next2", {}).get("answer", ""),
      (E.get("yes"), E.get("after"), E.get("next"), E.get("next2")))
STOP.set()

# ---------------------------------------------------------------- 10. the small parts
sys.path.insert(0, os.path.join(SRC, "deploy"))
SU = importlib.import_module("self_update")
log = "# x\n\n---\n\n## 2.1.0 — d\n\nC\n\n---\n\n## 2.0.0 — d\n\nB\n\n---\n\n## 1.9.0 — d\n\nA\n"
hist = json.load(open(os.path.join(STATE, "history.json")))
hst = os.stat(os.path.join(STATE, "history.json"))
check("root's history: the updates and roll-backs that ended, newest first, the last ten, readable by all, without the changelog text or a 'check'",
      [h.get("result") for h in hist[:2]] == ["updated", "failed"] and hist[0].get("now") == "9.4.0" and len(hist) <= 10 and len(hist) >= 6
      and all(h.get("kind") in ("update", "rollback") and "notes" not in h and h.get("result") != "current" for h in hist)
      and [h["at"] for h in hist] == sorted((h["at"] for h in hist), reverse=True) and stat.S_IMODE(hst.st_mode) == 0o644, [(h.get("kind"), h.get("result"), h.get("now")) for h in hist])
os.rename(os.path.join(STATE, "history.json"), os.path.join(STATE, "history.keep"))
json.dump({"id": "c9", "kind": "check", "result": "checked", "at": time.time()}, open(os.path.join(STATE, "status.json"), "w"))
UL.STATE["last_told"] = {"person": "Sam", "text": "The update completed, sir, with no errors: I'm on version 9.4.0 (was 9.1.0).", "t": time.time() - 86400, "said": True}
rp = tools.run(ADULT, "Sam", "update_report", {})
json.dump({"id": "u8", "kind": "update", "result": "updated", "was": "1.7.0", "now": "1.8.0", "at": time.time(), "preflight": {"pass": 50, "fail": 0, "warn": 1}},
          open(os.path.join(STATE, "status.json"), "w"))
rp2 = tools.run(ADULT, "Sam", "update_report", {})
os.rename(os.path.join(STATE, "history.keep"), os.path.join(STATE, "history.json"))
check("an updater from before 1.9.0 keeps no history: the answer then comes from the status while it still shows the update, else from what this Jarvis was told",
      "version 9.4.0 (was 9.1.0)" in rp.get("say", "") and "yesterday at" in rp["say"] and "version 1.8.0 (was 1.7.0)" in rp2.get("say", "")
      and "with no errors" in rp2["say"] and "50 pass, 0 fail, 1 warn" in rp2["say"], (rp, rp2))
noon = time.mktime((2026, 11, 20, 12, 0, 0, 0, 0, -1))
check("when it finished is said the way a person would: today, yesterday, or the date",
      UL.when_words(noon - 3 * 3600, noon) == "today at 9:00 AM" and UL.when_words(noon - 86400 + 6.7 * 3600, noon) == "yesterday at 6:42 PM"
      and UL.when_words(noon - 2 * 86400 - 4.75 * 3600, noon) == "on November 18 at 7:15 AM" and UL.when_words(None) == "",
      (UL.when_words(noon - 3 * 3600, noon), UL.when_words(noon - 86400 + 6.7 * 3600, noon), UL.when_words(noon - 2 * 86400 - 4.75 * 3600, noon)))
check("the changelog is cut at the installed version (10 is newer than 9; an unknown version gets everything)",
      SU.notes_since(log, "2.0.0").split() == ["##", "2.1.0", "—", "d", "C"] and "B" in SU.notes_since(log, "1.9.0") and "A" not in SU.notes_since(log, "1.9.0")
      and SU.vkey("1.10.0") > SU.vkey("1.9.0") and "A" in SU.notes_since(log, "?") and SU.notes_since(log, "2.1.0") == "")
src_text = open(os.path.join(SRC, "deploy", "self_update.py")).read()
check("the updater runs git as the clone's owner, with no prompt to wait on, and never builds a command line from a string",
      '"runuser", "-u", u.pw_name, "--"' in src_text and '"GIT_TERMINAL_PROMPT": "0"' in src_text and "shell=True" not in src_text and "os.system" not in src_text
      and "stdin=subprocess.DEVNULL" in src_text)
inst = open(os.path.join(SRC, "deploy", "install.sh")).read()
unit = open(os.path.join(SRC, "deploy", "knowledge-galaxy.service")).read()
check("the installer takes --self-update / --no-self-update, refreshes root's files on every install when it is on, and always from the clone",
      "--self-update) SELF_UPDATE=on" in inst and "--no-self-update) SELF_UPDATE=off" in inst and '"$SRC/deploy/setup_update.py" --refresh' in inst
      and '$PREFIX/deploy/setup_update.py' not in inst and "$PREFIX/setup_update.py" not in inst)
# 1.9.2: the installer runs as root, and Jarvis's own user can write $PREFIX. Nothing in there is run, or written, as root.
code = "\n".join(l for l in inst.splitlines() if not l.lstrip().startswith("#"))
root_runs = [l.strip() for l in code.splitlines()
             if re.search(r'"\$PY(_RUN)?" (-\S+ )*"?\$PREFIX/|"\$PREFIX/\.venv/bin/\w+"|"\$PY_RUN" ', l)
             and "as_svc" not in l and "sudo -u" not in l and "--hub-python" not in l and "s#^Exec" not in l and "PY_RUN=" not in l]
check("the installer never runs a script or an interpreter from Jarvis's folder as root (only as the service user)",
      root_runs == [] and 'as_svc() { if [ "$SYSTEMD" = 1 ]; then sudo -u "$SVC_USER"' in inst
      and 'as_svc "$PY_RUN" build.py' in inst and inst.count('as_svc "$PY" "$PREFIX/setup_vendor.py" --stage-fresh') == 2)
check("the files are put into Jarvis's folder by the service user, from a copy root makes of the clone; links are never followed when re-owning",
      "place_files() {" in inst and 'bash -c "set -euo pipefail; cd /; $(declare -f place_files); place_files"' in inst
      and 'STAGE="$(mktemp -d)"' in inst and "chown -hR" in inst and "chown -R" not in inst)
check("the setup scripts root runs are the clone's, pointed at the installed config; root's one-line config reads are isolated",
      'JARVIS_CONFIG="$PREFIX/config.json" PYTHONDONTWRITEBYTECODE=1 "$PY" "$SRC/$script"' in inst
      and '"$PY" -c' not in inst and "sudo python3 $PREFIX" not in inst)
fam_text = open(os.path.join(SRC, "deploy", "family_setup.py")).read()
check("the family setup places each person's code as that person, and writes their config without following a link",
      'copy_code(home, hub, m["user"])' in fam_text and "user=u.pw_uid, group=u.pw_gid, extra_groups=[]" in fam_text
      and "os.O_EXCL | getattr(os, \"O_NOFOLLOW\", 0)" in fam_text and '"chown", "-hR"' in fam_text)
check("Jarvis's own service still cannot become root (which is why it has to ask)", "NoNewPrivileges=true" in unit and "ProtectHome=true" in unit and "User=hearth-hub" in unit)
sys.path.insert(0, SRC)
import preflight as PF  # noqa: E402
PF_ROOT, PF.ROOT = PF.ROOT, os.path.join(WORK, "pf")
os.makedirs(PF.ROOT)
PF.RESULTS[:] = [("pass", "a", ""), ("fail", "voice: Jarvis speaks", "x"), ("warn", "setup checklist", "")]
PF.save_result(1, 1, 1)
saved = json.load(open(os.path.join(PF.ROOT, "logs", "preflight-last.json")))
PF.ROOT = PF_ROOT
check("preflight leaves its result where the updater reads it: the counts and the titles that failed",
      saved.get("fail") == 1 and saved.get("failed") == ["voice: Jarvis speaks"] and saved.get("pass") == 1 and time.time() - saved.get("at", 0) < 60
      and SU.preflight_of(os.path.join(WORK, "pf"))["failed"] == ["voice: Jarvis speaks"] and SU.preflight_of(os.path.join(WORK, "pf"), newer_than=time.time() + 60) is None, saved)
r = subprocess.run(setup + ["--off"], capture_output=True, text=True)
check("off again: root's files are gone and nothing is left listening", r.returncode == 0 and not os.path.exists(conf_p) and not os.path.exists(script_p)
      and not os.path.exists(os.path.join(ROOTFS, "etc", "systemd", "system", BASE + "-update.path")), r.stdout + r.stderr)


# ---------------------------------------------------------------- updating by hand stops when there is nothing to install (1.30.2)
if os.path.exists("/etc/hearth/allowed_signers"):
    print("SKIP update.sh by hand: signed updates are on here, and this stand-in repository has no signed release "
          "(checked where they are off)")
else:
    U = os.path.join(WORK, "byhand")
    origin, clone, prefix, bin_ = (os.path.join(U, x) for x in ("origin.git", "clone", "installed", "bin"))
    for d in (prefix, bin_):
        os.makedirs(d)
    ran = os.path.join(U, "ran.txt")
    with open(os.path.join(bin_, "sudo"), "w") as f:           # a stand-in sudo: writes down what it was asked to run
        f.write(f"#!/bin/bash\nprintf '%s\\n' \"$*\" >> {ran}\nreadlink /proc/self/fd/0 > {ran}.stdin 2>/dev/null\n")
    os.chmod(os.path.join(bin_, "sudo"), 0o755)
    genv = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@example.test", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@example.test",
                PATH=bin_ + os.pathsep + os.environ.get("PATH", ""), PREFIX=prefix)

    def g(*a, cwd=clone):
        return subprocess.run(["git", *a], cwd=cwd, env=genv, capture_output=True, text=True, check=True).stdout

    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", origin], check=True, env=genv)
    subprocess.run(["git", "clone", "-q", origin, clone], check=True, env=genv, capture_output=True)
    os.makedirs(os.path.join(clone, "deploy"))
    shutil.copy(os.path.join(SRC, "deploy", "update.sh"), os.path.join(clone, "deploy", "update.sh"))
    with open(os.path.join(clone, "VERSION"), "w") as f:
        f.write("1.30.2\n")
    g("checkout", "-q", "-B", "main"); g("add", "-A"); g("commit", "-q", "-m", "one"); g("push", "-q", "-u", "origin", "main")

    def by_hand(*args):
        if os.path.exists(ran):
            os.unlink(ran)
        r = subprocess.run(["bash", os.path.join(clone, "deploy", "update.sh"), *args], env=genv, capture_output=True, text=True, stdin=subprocess.DEVNULL)
        return r.returncode, r.stdout + r.stderr, (open(ran).read().strip() if os.path.exists(ran) else None)

    if os.geteuid() == 0:
        print("SKIP update.sh by hand: it refuses to run as root, and this self-test is running as root")
    else:
        with open(os.path.join(prefix, "VERSION"), "w") as f:
            f.write("1.30.2\n")
        code, out, did = by_hand()
        check("update.sh by hand: already on the newest, nothing is installed and it says so", code == 0 and did is None and "Already on 1.30.2" in out, (code, out, did))
        code, out, did = by_hand("--force")
        check("... --force installs the same version again, and is not handed on to the installer", code == 0 and did == "./deploy/install.sh", (code, out, did))
        code, out, did = by_hand("--keys-only", "claude")
        check("... an installer option still runs the installer, with that option", did == "./deploy/install.sh --keys-only claude", (code, out, did))
        with open(os.path.join(prefix, "VERSION"), "w") as f:
            f.write("1.28.1\n")
        code, out, did = by_hand()
        check("... an older installed copy is installed over", did == "./deploy/install.sh" and "Already on" not in out, (code, out, did))
        os.unlink(os.path.join(prefix, "VERSION"))
        code, out, did = by_hand()
        check("... so is a machine with nothing installed yet", did == "./deploy/install.sh", (code, out, did))
        with open(os.path.join(prefix, "VERSION"), "w") as f:
            f.write("1.30.2\n")
        code, out, did = by_hand("--unattended")
        check("... --unattended with nothing newer also stops there", code == 0 and did is None and "Already on 1.30.2" in out, (code, out, did))
        code, out, did = by_hand("--unattended", "--force")
        check("... --unattended tells the installer to ask nothing, and gives it no keyboard", did == "./deploy/install.sh --unattended"
              and open(ran + ".stdin").read().strip() == "/dev/null", (code, out, did))
        other = os.path.join(U, "other")
        subprocess.run(["git", "clone", "-q", origin, other], check=True, env=genv, capture_output=True)
        with open(os.path.join(other, "VERSION"), "w") as f:
            f.write("2.0.0\n")
        g("commit", "-q", "-am", "two", cwd=other); g("push", "-q", "origin", "main", cwd=other)
        code, out, did = by_hand()
        check("... a newer version on GitHub is pulled and installed", did == "./deploy/install.sh" and "1.30.2 -> 2.0.0" in out, (code, out, did))

n = len(RESULTS)
print(f"\n{sum(RESULTS)} of {n} checks passed")
if all(RESULTS):
    shutil.rmtree(WORK, ignore_errors=True)
else:
    print(f"(work copy kept: {WORK})")
sys.exit(0 if all(RESULTS) else 1)
