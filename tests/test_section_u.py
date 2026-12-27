#!/usr/bin/env python3
"""Section U: masters, and changing the family from the Settings page (1.10.0).

A master asks; the front door (no root) leaves a request; root's helper checks it again and does it. Checked here,
with no root and no systemd:
  * the real front door on a loopback port with accounts in a file: what a master may do that another grown-up may
    not (reset, phone code, devices of anyone), and that nothing on the page makes a master;
  * a change asked on the page becomes one small request file, only from a master, only when switched on, one at a time;
  * root's helper (deploy/family_change.py) with a stand-in for the clone's family_setup.py that records what it was
    run with: the four things that may be asked and nothing else, whatever the request file says (an option for a
    name, a path for a person, a line break, a link, a folder, something too long);
  * the rules root's own record enforces (deploy/family_setup.py plan()): the first person, the last master, a child
    as master, two people with one name; a rename keeps the id and what their history is filed under;
  * what root reads from folders it does not own is never read through a link, a home folder is never taken from the
    front door's file, and root's files are never written through a link left in the front door's folder.
The real thing as root (Linux users, folders in /opt, the archive) was run in a container before the release.

    python3 tests/test_section_u.py
"""
import argparse
import http.client
import importlib
import json
import os
import shutil
import socket
import stat
import subprocess
import sys
import tempfile
import time

SRC = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, SRC)
sys.path.insert(0, os.path.join(SRC, "deploy"))
RESULTS = []


def check(name, ok, detail=""):
    RESULTS.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + name + (f"  ({str(detail)[:400]})" if detail and not ok else ""))


def refused(fn, *a, **kw):
    try:
        fn(*a, **kw)
    except SystemExit as e:
        return str(e) or "refused"
    return ""


import frontdoor as FD  # noqa: E402
import family_setup as FS  # noqa: E402
import family_change as FC  # noqa: E402
import setup_update as SU  # noqa: E402
import hub_names  # noqa: E402

WORK = tempfile.mkdtemp(prefix="jarvis-u-")
PROCS = []

# ================================================================ 1. names
good = ["Sam", "Mary Ann", "O'Neil", "Jean-Luc", "J.R.", "Zoë", "Sam2", "  Quinn   Rose "]
bad = ["", " ", "2Sam", "-x", "--hub", "Eve\n[Service]", "a%h", "a/b", "../etc", "x" * 25, "Sam;rm", 'Sam"', "Зоя", None, 7, ["Sam"]]
check("a name is letters, digits, spaces and ' - . only, starting with a letter",
      all(FD.valid_name(n) for n in good) and not any(FD.valid_name(n) for n in bad),
      [n for n in good if not FD.valid_name(n)] + [n for n in bad if FD.valid_name(n)])
check("root's helper has the same rule for a name as the front door",
      all(FC.valid_name(n) == FD.valid_name(n) for n in good + bad))
check("a name is tidied (spaces), and its id is its letters and digits", FD.valid_name("  Quinn   Rose ") == "Quinn Rose" and
      FD.name_id("Quinn Rose") == "quinnrose" == FS.slug("Quinn Rose"))

# ================================================================ 2. root's record and its rules
SECRET = "s" * 32


def rec(masters=("sam",), page=True):
    return FS.clean_record({"members": [
        {"id": "sam", "name": "Sam", "role": "adult", "port": 4701, "secret": SECRET, "home": "/etc"},
        {"id": "riley", "name": "Riley", "role": "adult", "port": 4702, "secret": SECRET, "home": "/root"},
        {"id": "casey", "name": "Casey", "role": "child", "port": 4703, "secret": SECRET}],
        "masters": list(masters), "page_changes": page})


def args(**kw):
    d = dict(add="", rename=None, role=None, remove="", master=None, unmaster=None, page_changes=None, by="")
    d.update(kw)
    return argparse.Namespace(**d)


r0 = rec()
check("root's record keeps id, name, role, port and secret; a home folder in the file is not kept",
      all(set(m) == {"id", "name", "role", "port", "secret"} for m in r0["members"]), r0["members"])
check("a person without a proper id, port or secret makes the list unreadable (nothing is guessed)",
      all(refused(FS.clean_record, {"members": [dict({"id": "sam", "name": "Sam", "role": "adult", "port": 4701, "secret": SECRET}, **bad)]})
          for bad in ({"id": "../x"}, {"id": "Sam Smith"}, {"port": "80"}, {"port": 22}, {"secret": "short"}, {"name": "a\x07b"}, {"name": "50%"}, {"name": ""})) and
      FS.clean_member({"id": "sam", "name": "a\nb", "role": "adult", "port": 4701, "secret": SECRET})["name"] == "a b")
check("a master in the file who is not a grown-up in the family is not a master",
      FS.clean_record({"members": r0["members"], "masters": ["casey", "nobody", "riley"]})["masters"] == ["riley"])

r1, gone, touched = FS.plan(r0, args(add="Quinn Rose:child"))
check("add: a new person at the end, with an id from the name; only they are touched",
      [m["id"] for m in r1["members"]] == ["sam", "riley", "casey", "quinnrose"] and r1["members"][-1]["role"] == "child" and
      touched == ["quinnrose"] and not gone and len(r0["members"]) == 3)
check("add: not a name already here, nor one that would share an id, nor a bad name or role",
      all(refused(FS.plan, r0, args(add=x)) for x in ("Riley:child", "RILEY:adult", "ri-ley:child", "Bad%:child", "Quinn:parent", "--hub:adult")))
check("add: a family here has a most-people limit",
      refused(FS.plan, FS.clean_record({"members": [{"id": f"p{i}", "name": f"P{i}", "role": "adult", "port": 5000 + i, "secret": SECRET}
                                                    for i in range(FS.MAX_MEMBERS)]}), args(add="One More:child")))
r2, gone, touched = FS.plan(r0, args(rename=["riley", "Riley Anne"]))
m = r2["members"][1]
check("rename: the id stays, the name changes, and their history stays filed under the first name",
      m["id"] == "riley" and m["name"] == "Riley Anne" and m["data_name"] == "Riley" and touched == ["riley"])
r3, _, _ = FS.plan(r2, args(rename=["Riley Anne", "Ri"]))
check("rename twice: still filed under the FIRST name", r3["members"][1]["data_name"] == "Riley" and r3["members"][1]["name"] == "Ri")
check("rename: not to someone else's name, nor to a name that is someone else's id",
      refused(FS.plan, r0, args(rename=["riley", "Sam"])) and refused(FS.plan, r0, args(rename=["riley", "CASEY"])) and
      refused(FS.plan, r0, args(rename=["nobody", "X"])))
check("owner block: a renamed person's Jarvis is told what its history is filed under",
      FS.owner_block(m) == {"id": "riley", "name": "Riley Anne", "role": "adult", "data_name": "Riley"} and
      "data_name" not in FS.owner_block(r0["members"][1]))
r4, _, touched = FS.plan(r0, args(role=["casey", "adult"]))
check("role: a child becomes an adult", r4["members"][2]["role"] == "adult" and touched == ["casey"])
check("role: the first person stays an adult; a master can't become a child",
      refused(FS.plan, r0, args(role=["sam", "child"])) and refused(FS.plan, rec(masters=("sam", "riley")), args(role=["riley", "child"])))
# 1.14.0: the household's Home Assistant link, switched on or off for one person
r6, _, touched = FS.plan(r0, args(house=["Riley", "on"]))
check("house: switched on for one person; only they are touched, and root's record keeps the choice",
      r6["members"][1]["house"] is True and touched == ["riley"] and "house" not in r6["members"][2] and
      FS.clean_record(r6)["members"][1]["house"] is True, r6)
r7, _, touched = FS.plan(r6, args(house=["riley", "off"]))
check("house: switched off again; asking for what is already so touches nobody",
      r7["members"][1]["house"] is False and touched == ["riley"] and FS.plan(r7, args(house=["riley", "off"]))[2] == [])
check("house: not the first person (theirs is the link everyone else's comes from), nobody unknown, on or off only",
      refused(FS.plan, r0, args(house=["sam", "off"])) and refused(FS.plan, r0, args(house=["nobody", "on"])) and
      refused(FS.plan, r0, args(house=["riley", "maybe"])))
check("house: a choice in the file that is not yes or no is not kept",
      "house" not in FS.clean_member({"id": "riley", "name": "Riley", "role": "adult", "port": 4702, "secret": SECRET, "house": "on"}))
hubc = {"home_assistant": {"url": "http://192.168.1.215", "token": "hub-token", "notify": {"Sam": "mobile_app_sam"}}}
mine = {"home_assistant": {"url": "http://old", "token": "PUT-YOUR-HA-TOKEN-HERE", "notify": {"Riley": "mobile_app_riley"}}}
on_ = FS.house_block(json.loads(json.dumps(mine)), hubc, True)["home_assistant"]
off_ = FS.house_block(json.loads(json.dumps(on_ and {"home_assistant": on_})), hubc, False)["home_assistant"]
check("house on: their Jarvis gets the first person's address and token; their own phone's notify name stays",
      on_ == {"url": "http://192.168.1.215", "token": "hub-token", "notify": {"Riley": "mobile_app_riley"}}, on_)
check("house off: the token is gone (the address and their phone stay), so their Jarvis has no way into the house",
      off_ == {"url": "http://192.168.1.215", "token": "", "notify": {"Riley": "mobile_app_riley"}}, off_)
check("house: there is something to hand on only when the first person has a real token",
      FS.house_ready(hubc) and not FS.house_ready(mine) and not FS.house_ready({}) and
      not FS.house_ready({"home_assistant": {"url": "", "token": "x"}}))
r5, gone, _ = FS.plan(rec(masters=("sam", "riley")), args(remove="Riley", by="sam"))
check("remove: they leave the list and the masters", [m["id"] for m in r5["members"]] == ["sam", "casey"] and
      r5["masters"] == ["sam"] and [m["id"] for m in gone] == ["riley"])
check("remove: not the first person, not yourself, not the only master",
      refused(FS.plan, r0, args(remove="sam", by="riley")) and refused(FS.plan, r0, args(remove="riley", by="riley")) and
      refused(FS.plan, rec(masters=("riley",)), args(remove="riley", by="sam")))
check("a master is one of the grown-ups, and the page switch needs one",
      refused(FS.plan, r0, args(master=["Casey"])) and refused(FS.plan, rec(masters=(), page=False), args(page_changes="on")) and
      FS.plan(rec(masters=(), page=False), args(master=["Riley"], page_changes="on"))[0]["masters"] == ["riley"])
check("the only master can't be taken away while the page switch is on",
      refused(FS.plan, r0, args(unmaster=["sam"])) and FS.plan(r0, args(unmaster=["sam"], page_changes="off"))[0]["masters"] == [])
check("the unit file gets only the plain characters of a name", FS.unit_safe("Eve\n[Service]\nExecStart=%h/x") == "EveServiceExecStarthx")
kept = FS.merge_members("Sam:adult,Casey:adult", r2["members"])
check('--family "..." again: people keep their id, port and secret; someone left out stays (removing is --remove)',
      [(m["id"], m["port"], m["role"]) for m in kept] == [("sam", 4701, "adult"), ("casey", 4703, "adult"), ("riley", 4702, "adult")])

# ================================================================ 3. reading and writing in folders root does not own
box = os.path.join(WORK, "door")
os.makedirs(box)
secret_file = os.path.join(WORK, "roots-own.json")
json.dump({"members": [], "password": "root-only"}, open(secret_file, "w"))
os.symlink(secret_file, os.path.join(box, "family.json"))
check("a file that is a link is not read (root's own files can't be read back through it)",
      FS.load_untrusted(os.path.join(box, "family.json"), "no") == "no" and FS.read_plain(os.path.join(box, "family.json")) is None)
os.mkfifo(os.path.join(box, "pipe"))
check("... nor a pipe (it would wait for ever)", FS.read_plain(os.path.join(box, "pipe")) is None)
victim = os.path.join(WORK, "victim")
open(victim, "w").write("untouched")
os.symlink(victim, os.path.join(box, "frontdoor.py"))
FS.place_file(os.path.join(SRC, "frontdoor.py"), box, "frontdoor.py")
check("a file placed over a link replaces the link; what it pointed at is untouched",
      open(victim).read() == "untouched" and not os.path.islink(os.path.join(box, "frontdoor.py")) and
      open(os.path.join(box, "frontdoor.py")).read() == open(os.path.join(SRC, "frontdoor.py")).read() and
      stat.S_IMODE(os.stat(os.path.join(box, "frontdoor.py")).st_mode) == 0o644 and
      not [f for f in os.listdir(box) if f.startswith(".frontdoor.py.")])
os.link(victim, os.path.join(box, "accounts.json")) if hasattr(os, "link") else None
before = stat.S_IMODE(os.stat(victim).st_mode)
FS.own_plain(os.path.join(box, "accounts.json"), os.getuid(), os.getgid(), 0o600)
check("a file with a second name somewhere else is not handed over", stat.S_IMODE(os.stat(victim).st_mode) == before)

# 2.1.0: every service may write where the family's SQLite files are (they could not: nobody could finish a first sign-in without Postgres)
_rw = lambda t: next(l for l in t.splitlines() if l.startswith("ReadWritePaths=")).split("=", 1)[1].split()    # noqa: E731
check("the sign-in and every person's service may write the family's SQLite files",
      "-" + FS.SQLITE_DIR in _rw(FS.DOOR_UNIT) and all("-" + FS.SQLITE_DIR + "/shared" in _rw(t) for t in (
          FS.unit_text({"id": "riley", "name": "Riley", "user": "jarvis-riley", "role": "adult"}, "/opt/jarvis-riley", 4702, "/usr/bin/python3"),
          open(os.path.join(SRC, "deploy", "knowledge-galaxy.service")).read())))

# 2.1.0: a setting saved on the page reaches everyone who had the household's, and nobody who has their own or was not given the house
_was = {"google": {"client_id": "old", "client_secret": "s"}, "home_assistant": {"url": "u1", "token": "t1", "notify": {}}}
_now = {"google": {"client_id": "new", "client_secret": "s2"}, "home_assistant": {"url": "u2", "token": "t2", "notify": {"Riley": "mobile_app_r", "Sam": "mobile_app_s"}}}
_m, _p = {"id": "riley", "name": "Riley"}, lambda c, i: FS.pass_on(json.loads(json.dumps(c)), _was, _now, _m, i)
check("a new household setting: handed to those who had the old one; someone's own, and a house that was not given, stay",
      _p({"google": {"client_id": "old", "x": 1}}, "google")["google"] == {"client_id": "new", "client_secret": "s2", "x": 1} and _p({"google": {"client_id": "mine"}}, "google")["google"] == {"client_id": "mine"}
      and _p({"home_assistant": {"token": "t1"}}, "ha")["home_assistant"] == {"token": "t2", "url": "u2"} and _p({"home_assistant": {"token": ""}}, "ha")["home_assistant"] == {"token": ""}
      and _p({"home_assistant": {"token": "t1"}}, "notify")["home_assistant"] == {"token": "t1", "notify": {"Riley": "mobile_app_r"}}
      and _p({"google": {"client_id": "old"}}, "seerr") == {"google": {"client_id": "old"}})

# the update watcher: who is a grown-up comes from root's record, and a folder from the id
record = os.path.join(WORK, "record.json")
json.dump(r0, open(record, "w"))
fam_file = os.path.join(WORK, "family-lies.json")
json.dump({"members": [{"id": "sam", "role": "adult", "home": "/opt/knowledge-galaxy"},
                       {"id": "casey", "role": "adult", "home": "/opt/jarvis-family"}]}, open(fam_file, "w"))
check("who may ask for an update: root's record decides (a folder named in the front door's file is not watched)",
      SU.adult_homes("/opt/knowledge-galaxy", fam_file, record) == ["/opt/knowledge-galaxy", hub_names.HOME_BASE + "riley"],
      SU.adult_homes("/opt/knowledge-galaxy", fam_file, record))
check("... and before there is a record (a family from before 1.10.0), the file is read as it was",
      SU.adult_homes("/opt/knowledge-galaxy", fam_file, os.path.join(WORK, "none.json")) == ["/opt/knowledge-galaxy", "/opt/jarvis-family"])

# ================================================================ 4. root's helper
CLONE, PREFIX, STATE = (os.path.join(WORK, n) for n in ("clone", "opt-jarvis", "state"))
REQUEST = os.path.join(WORK, "door-change", "request.json")
RAN = os.path.join(WORK, "ran.jsonl")
for d in (os.path.join(CLONE, "deploy"), PREFIX, STATE, os.path.dirname(REQUEST)):
    os.makedirs(d)
for d in (CLONE, PREFIX):
    open(os.path.join(d, "VERSION"), "w").write("1.10.0\n")
# the stand-in for the clone's family_setup.py: records what it was run with; refuses what it is told to refuse
open(os.path.join(CLONE, "deploy", "family_setup.py"), "w").write(f'''import json, sys
open({RAN!r}, "a").write(json.dumps(sys.argv[1:]) + "\\n")
if "--remove" in sys.argv and sys.argv[sys.argv.index("--remove") + 1] == "sam":
    print("== working")
    raise SystemExit("Sam is the first person: their Jarvis is the one that was installed first and can't be removed")
if "--setting" in sys.argv:
    t = sys.stdin.readline()
    open({RAN!r} + ".setting", "w").write(t)
    if "refuse-me" in t:
        raise SystemExit("Home Assistant refused the key")
if "--relay-key" in sys.argv:
    open({RAN!r} + ".key", "w").write(sys.stdin.readline())
print("ONE line of ordinary output")
''')
CONF = os.path.join(WORK, "change.conf")
json.dump({"clone": CLONE, "prefix": PREFIX, "state": STATE, "request": REQUEST, "python": sys.executable}, open(CONF, "w"))


def helper(request=None, raw=None):
    """Leave a request (as the front door would) and run root's helper once. -> status.json afterwards."""
    if raw is not None:
        open(REQUEST, "wb").write(raw)
    elif request is not None:
        json.dump(request, open(REQUEST, "w"))
    r = subprocess.run([sys.executable, os.path.join(SRC, "deploy", "family_change.py"), "--conf", CONF], capture_output=True, text=True)
    try:
        return json.load(open(os.path.join(STATE, "status.json"))), r
    except (OSError, ValueError):
        return {}, r


def ran():
    try:
        return [json.loads(x) for x in open(RAN)]
    except OSError:
        return []


s, r = helper()
check("nothing asked: nothing runs", not ran() and r.returncode == 0 and not s)
base = ["--hub", PREFIX, "--from-page", "--by", "sam"]
s, _ = helper({"id": "ab12cd34", "action": "add", "name": " Quinn  Rose ", "role": "child", "by": "sam", "extra": "--remove sam"})
check("add: the clone's family_setup.py is run with fixed options, the tidied name and the role",
      ran()[-1] == base + ["--add", "Quinn Rose:child"] and s["result"] == "done" and s["id"] == "ab12cd34" and
      s["action"] == "add" and s["name"] == "Quinn Rose" and not os.path.lexists(REQUEST), (ran(), s))
s, _ = helper({"id": "ab12cd35", "action": "rename", "member": "riley", "name": "Riley Anne", "by": "sam"})
check("rename: the person's id and the new name", ran()[-1] == base + ["--rename", "riley", "Riley Anne"] and s["result"] == "done")
s, _ = helper({"id": "ab12cd36", "action": "role", "member": "casey", "role": "adult", "by": "sam"})
check("role: the person's id and adult or child", ran()[-1] == base + ["--role", "casey", "adult"] and s["result"] == "done")
s, _ = helper({"id": "ab12cd3a", "action": "house", "member": "riley", "house": "on", "by": "sam", "token": "x"})
check("house: the person's id and on or off (the token never passes through the page or the request)",
      ran()[-1] == base + ["--house", "riley", "on"] and s["result"] == "done" and s["house"] == "on", (ran(), s))
KEY = "HEARTH-ABCDE-12345-FGHJK-67890"
s, _ = helper({"id": "ab12cd3b", "action": "key", "key": KEY, "by": "sam", "member": "riley"})
check("key: handed over on standard input; not on the command line, not in the status everyone can read, not in the log",
      ran()[-1] == base + ["--relay-key"] and open(RAN + ".key").read().strip() == KEY and s["result"] == "done" and "ABCDE" not in json.dumps(s) and
      "ABCDE" not in open(os.path.join(STATE, "last.log")).read(), (ran(), s))
s, _ = helper({"id": "ab12cd3c", "action": "setting", "item": "ha", "values": {"url": "http://192.168.1.20:8123", "token": "TOP-SECRET"}, "clear": "yes", "by": "sam", "member": "riley"})
check("setting: what was typed goes over on standard input; not on the command line, not in the status, not in the log",
      ran()[-1] == base + ["--setting"] and json.load(open(RAN + ".setting")) == {"item": "ha", "values": {"url": "http://192.168.1.20:8123", "token": "TOP-SECRET"}, "anyway": False, "clear": False}
      and s["result"] == "done" and s["item"] == "ha" and "TOP-SECRET" not in json.dumps(s) and "TOP-SECRET" not in open(os.path.join(STATE, "last.log")).read(), (ran(), s))
s, _ = helper({"id": "ab12cd3d", "action": "setting", "item": "ha", "values": {"token": "refuse-me"}, "by": "sam"})
check("setting: why it was refused comes back in plain words", s["result"] == "failed" and s["error"] == "Home Assistant refused the key", s)
open(os.path.join(CLONE, "deploy", "backup.py"), "w").write(f"import json, sys\nopen({RAN!r}, 'a').write(json.dumps(['BACKUP'] + sys.argv[1:]) + chr(10))\n")
s, _ = helper({"id": "ab12cd3e", "action": "backup", "state": "on", "by": "sam"})
check("backup: the clone's backup.py, on or off", ran()[-1] == ["BACKUP", "--hub", PREFIX, "--nightly", "on"] and s["result"] == "done", (ran()[-1], s))
s, _ = helper({"id": "ab12cd37", "action": "remove", "member": "riley", "by": "sam"})
check("remove: the person's id", ran()[-1] == base + ["--remove", "riley"] and s["result"] == "done")
s, _ = helper({"id": "ab12cd38", "action": "remove", "member": "sam", "by": "riley"})
check("what root's own record refuses comes back to the page in its words",
      s["result"] == "failed" and "first person" in s["error"] and s["id"] == "ab12cd38", s)
log = open(os.path.join(STATE, "last.log")).read()
check("the log is root's alone and holds what was asked and by whom",
      stat.S_IMODE(os.stat(os.path.join(STATE, "last.log")).st_mode) == 0o600 and "add asked for by sam" in log and
      stat.S_IMODE(os.stat(os.path.join(STATE, "status.json")).st_mode) == 0o644)

n = len(ran())
hostile = {
    "an action that is not one of the four": {"action": "master", "member": "riley", "by": "sam"},
    "an action that is a list": {"action": ["add"], "name": "X", "role": "adult", "by": "sam"},
    "a name that is an option": {"action": "add", "name": "--hub", "role": "adult", "by": "sam"},
    "a name with a line break": {"action": "add", "name": "Eve\n[Service]\nExecStart=/bin/sh", "role": "adult", "by": "sam"},
    "a name with a % in it": {"action": "rename", "member": "riley", "name": "%h", "by": "sam"},
    "a name that is not text": {"action": "add", "name": {"x": 1}, "role": "adult", "by": "sam"},
    "a person that is a path": {"action": "remove", "member": "../../etc", "by": "sam"},
    "a person that is an option": {"action": "remove", "member": "--master", "by": "sam"},
    "a role that is not one": {"action": "role", "member": "riley", "role": "root", "by": "sam"},
    "a house switch that is not on or off": {"action": "house", "member": "riley", "house": "--hub", "by": "sam"},
    "a house switch for a person that is a path": {"action": "house", "member": "../riley", "house": "on", "by": "sam"},
    "a house switch with no word at all": {"action": "house", "member": "riley", "by": "sam"},
    "a key that is an option": {"action": "key", "key": "--hub", "by": "sam"},
    "a key with a line break": {"action": "key", "key": KEY + "\nx", "by": "sam"},
    "a key that is not text": {"action": "key", "key": [KEY], "by": "sam"},
    "a setting that is an option": {"action": "setting", "item": "--hub", "values": {}, "by": "sam"},
    "a setting with something inside it": {"action": "setting", "item": "ha", "values": {"url": {"x": 1}}, "by": "sam"},
    "a setting that is far too long": {"action": "setting", "item": "ha", "values": {"url": "a" * 7000}, "by": "sam"},
    "a backup that is an option": {"action": "backup", "state": "--restore", "by": "sam"},
    "nobody named as asking": {"action": "add", "name": "Quinn", "role": "child"},
    "an asker that is an option": {"action": "add", "name": "Quinn", "role": "child", "by": "--add"},
}
bad = []
for what, req in hostile.items():
    s, _ = helper(dict(req, id="ab12cd39"))
    if s.get("result") != "failed" or len(ran()) != n or os.path.lexists(REQUEST):
        bad.append(what)
check(f"refused, and nothing runs: {len(hostile)} requests a taken-over front door could write", not bad, bad)
for what, raw in (("not JSON", b"add Quinn"), ("too long", b'{"action":"add","name":"' + b"a" * 4000 + b'"}'), ("a list", b"[1,2]"),
                  ("not text", b"\xff\xfe\x00")):
    s, _ = helper(raw=raw)
    if s.get("result") != "failed" or len(ran()) != n or os.path.lexists(REQUEST):
        bad.append(what)
check("refused, and nothing runs: a request that is not readable, too long, or not an object", not bad, bad)
os.symlink(secret_file, REQUEST)
s, _ = helper()
check("a link left as the request is removed, never read, and what it points at stays",
      not os.path.lexists(REQUEST) and os.path.isfile(secret_file) and s["result"] == "failed" and len(ran()) == n)
os.makedirs(os.path.join(REQUEST, "x"))
s, r = helper()
check("a folder left as the request is moved out of the way (the watcher is not started for ever)",
      not os.path.lexists(REQUEST) and r.returncode == 0 and len(ran()) == n)
shutil.rmtree(REQUEST + ".bad", ignore_errors=True)
s, _ = helper({"id": "zz", "action": "add", "name": "Quinn", "role": "child", "by": "sam"})
check("an id that is not a short hex string is replaced, never passed on", s["id"] != "zz" and all(c in "0123456789abcdef" for c in s["id"]))
n = len(ran())
open(os.path.join(CLONE, "VERSION"), "w").write("1.11.0\n")
s, _ = helper({"id": "ab12cd40", "action": "add", "name": "Quinn", "role": "child", "by": "sam"})
check("a newer version waiting on the server: update first (nobody is set up from code that is not installed)",
      s["result"] == "failed" and "Update Jarvis first" in s["error"] and len(ran()) == n, s)
open(os.path.join(CLONE, "VERSION"), "w").write("1.10.0\n")
os.rename(os.path.join(CLONE, "deploy", "family_setup.py"), os.path.join(CLONE, "deploy", "gone.py"))
s, _ = helper({"id": "ab12cd41", "action": "add", "name": "Quinn", "role": "child", "by": "sam"})
check("the clone is gone: said plainly, nothing runs", s["result"] == "failed" and "at the server" not in s["error"] and "done there" in s["error"], s)
os.rename(os.path.join(CLONE, "deploy", "gone.py"), os.path.join(CLONE, "deploy", "family_setup.py"))
check("the helper stands alone: standard library only, nothing imported from Jarvis's folders",
      not [ln for ln in open(os.path.join(SRC, "deploy", "family_change.py")) if ln.startswith(("import ", "from ")) and
           ln.split()[1].split(".")[0] not in ("fcntl", "json", "os", "re", "stat", "subprocess", "sys", "time")])

# ================================================================ 5. the front door, for real
def free_port():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close(); return p


DOOR = os.path.join(WORK, "family")
os.makedirs(os.path.join(DOOR, "change"))
PORT = free_port()
FJ = os.path.join(DOOR, "family.json")
STATUS = os.path.join(WORK, "door-status.json")
members = [{"id": "sam", "name": "Sam", "role": "adult", "port": free_port(), "secret": SECRET},
           {"id": "riley", "name": "Riley", "role": "adult", "port": free_port(), "secret": SECRET},
           {"id": "casey", "name": "Casey", "role": "child", "port": free_port(), "secret": SECRET, "house": False}]


def write_cfg(**kw):
    cfg = {"family": "Smith", "host": "127.0.0.1", "port": PORT, "members": members, "masters": ["sam"], "page_changes": True,
           "change_status": STATUS, "phone_number": "+12125550100", "phone_secret": "p" * 32}
    cfg.update(kw)
    json.dump(cfg, open(FJ, "w"))
    return cfg


def start_door(**kw):
    for p in PROCS:
        p.terminate()
        p.wait()
    del PROCS[:]
    write_cfg(**kw)
    PROCS.append(subprocess.Popen([sys.executable, os.path.join(SRC, "frontdoor.py"), FJ], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL))
    for _ in range(50):
        try:
            socket.create_connection(("127.0.0.1", PORT), timeout=0.3).close()
            return
        except OSError:
            time.sleep(0.1)


def call(method, path, body=None, cookie=None):
    c = http.client.HTTPConnection("127.0.0.1", PORT, timeout=10)
    h = {"Content-Type": "application/json", "Host": f"127.0.0.1:{PORT}"}
    if cookie:
        h["Cookie"] = cookie
    c.request(method, path, json.dumps(body) if body is not None else None, h)
    r = c.getresponse()
    raw = r.read()
    try:
        d = json.loads(raw)
    except ValueError:
        d = {"raw": raw[:80]}
    return r.status, d, r.getheader("Set-Cookie")


store = FD.Store(write_cfg(), FJ)
for mm in members:
    store.set_password(mm["id"], FD.hash_secret("correct horse " + mm["id"]), "test")
json.dump({"id": "0", "action": "enabled", "result": "enabled", "at": time.time()}, open(STATUS, "w"))
start_door()


def signin(mid):
    st, d, ck = call("POST", "/frontdoor/api/login", {"name": mid, "password": "correct horse " + mid})
    assert st == 200, (st, d)
    return ck.split(";")[0]


sam, riley, casey = signin("sam"), signin("riley"), signin("casey")
st, d, _ = call("GET", "/frontdoor/api/family", cookie=sam)
rows = {m["id"]: m for m in d["members"]}
check("a master's Settings page: the other grown-up can be reset, their devices and phone code are shown",
      st == 200 and d["master"] and rows["riley"]["can_reset"] and rows["riley"]["devices"] is not None and "phone" in rows["riley"] and
      rows["sam"]["master"] and not rows["riley"]["master"] and rows["sam"]["first"] and rows["sam"]["me"], d)
check("a master's Settings page says who has Home Assistant: on, off, or never chosen; never for the first person",
      "house" not in rows["sam"] and rows["riley"]["house"] is None and rows["casey"]["house"] is False, rows)
check("... and the page is told changes are switched on", d["changes"] == {"on": True, "pending": False, "last": d["changes"]["last"]} and
      d["changes"]["last"]["result"] == "enabled", d.get("changes"))
st, d, _ = call("GET", "/frontdoor/api/family", cookie=riley)
rows = {m["id"]: m for m in d["members"]}
check("another grown-up's Settings page is as it always was: not the other grown-up's reset, devices or phone",
      st == 200 and not d["master"] and d["changes"] is None and not rows["sam"]["can_reset"] and rows["sam"]["devices"] is None and
      "phone" not in rows["sam"] and rows["casey"]["can_reset"] and rows["riley"]["can_reset"] and
      not any("house" in r for r in rows.values()), d)
check("... and they cannot reset, set the phone code of, or sign out the other grown-up",
      call("POST", "/frontdoor/api/reset", {"member": "sam"}, riley)[0] == 403 and
      call("POST", "/frontdoor/api/phone", {"member": "sam", "code": "482913"}, riley)[0] == 403 and
      call("POST", "/frontdoor/api/devices/revoke", {"member": "sam", "device": "x"}, riley)[0] == 403)
st, d, _ = call("POST", "/frontdoor/api/reset", {"member": "riley"}, sam)
check("a master resets the other grown-up: a one-time setup code, and they are signed out everywhere",
      st == 200 and len(d.get("code", "")) == 19 and call("GET", "/frontdoor/api/family", cookie=riley)[0] == 401, (st, d))
store.set_password("riley", FD.hash_secret("correct horse riley"), "test")
riley = signin("riley")
check("a master sets the other grown-up's phone code", call("POST", "/frontdoor/api/phone", {"member": "riley", "code": "482913"}, sam)[0] == 200)
check("a master still cannot open another grown-up's Jarvis", call("POST", "/frontdoor/api/view", {"member": "riley"}, sam)[0] == 403)
check("a child gets none of it", call("GET", "/frontdoor/api/family", cookie=casey)[0] == 403 and
      call("POST", "/frontdoor/api/change", {"action": "add", "name": "Mallory", "role": "adult"}, casey)[0] == 403)
check("nothing on the page makes a master: there is no such change, and no such route",
      call("POST", "/frontdoor/api/change", {"action": "master", "member": "riley"}, sam)[0] == 400 and
      call("POST", "/frontdoor/api/master", {"member": "riley"}, sam)[0] in (400, 404) and not os.path.lexists(os.path.join(DOOR, "change", "request.json")))
st, d, _ = call("POST", "/frontdoor/api/change", {"action": "add", "name": "Mallory", "role": "adult"}, riley)
check("a grown-up who is not a master cannot ask for a change (and nothing is left for root)",
      st == 403 and not os.listdir(os.path.join(DOOR, "change")), (st, d))
REQ = os.path.join(DOOR, "change", "request.json")
asks = [({"action": "add", "name": "Riley", "role": "child"}, 400), ({"action": "add", "name": "ri-ley", "role": "child"}, 400),
        ({"action": "add", "name": "Bad%Name", "role": "child"}, 400), ({"action": "add", "name": "Quinn", "role": "root"}, 400),
        ({"action": "rename", "member": "riley", "name": "Sam"}, 400), ({"action": "rename", "member": "riley", "name": "Riley"}, 400),
        ({"action": "rename", "member": "nobody", "name": "X"}, 404), ({"action": "role", "member": "sam", "role": "child"}, 400),
        ({"action": "role", "member": "casey", "role": "child"}, 400), ({"action": "remove", "member": "sam", "confirm": "Sam"}, 400),
        ({"action": "remove", "member": "riley", "confirm": "nope"}, 400), ({"action": "remove", "member": "riley"}, 400)]
got = [(a, call("POST", "/frontdoor/api/change", a, sam)[0]) for a, _ in asks]
check("the page is told at once what can't be asked (names taken or bad, the first person, a name not typed to confirm)",
      [g[1] for g in got] == [w for _, w in asks] and not os.path.lexists(REQ), [(g[0], g[1]) for g, a in zip(got, asks) if g[1] != a[1]])
st, d, _ = call("POST", "/frontdoor/api/change", {"action": "add", "name": "  Quinn   Rose ", "role": "child", "by": "riley", "id": "x"}, sam)
left = json.load(open(REQ)) if os.path.isfile(REQ) else {}
check("add: one small request is left for root, with who really asked and nothing the page sent beyond name and role",
      st == 202 and left == {"id": d["id"], "action": "add", "by": "sam", "name": "Quinn Rose", "role": "child"} and
      stat.S_IMODE(os.stat(REQ).st_mode) == 0o600, (st, d, left))
check("one at a time: while a request waits, another is not taken",
      call("POST", "/frontdoor/api/change", {"action": "rename", "member": "riley", "name": "Ri"}, sam)[0] == 409 and
      call("GET", "/frontdoor/api/change", cookie=sam)[1]["pending"] is True)
check("the status of a change is a master's to read", call("GET", "/frontdoor/api/change", cookie=riley)[0] == 403)
os.unlink(REQ)
json.dump({"id": d["id"], "action": "add", "name": "Quinn Rose", "by": "sam", "result": "done", "at": time.time(), "secret": "not passed on"},
          open(STATUS, "w"))
st, c, _ = call("GET", "/frontdoor/api/change", cookie=sam)
check("when root is done the page hears it (only the fields the page needs)", st == 200 and not c["pending"] and
      c["last"]["result"] == "done" and c["last"]["id"] == d["id"] and "secret" not in c["last"], c)
json.dump({"id": "x1", "action": "add", "stage": "working", "at": time.time()}, open(STATUS, "w"))
check("while root is working, nothing else is taken", call("POST", "/frontdoor/api/change", {"action": "rename", "member": "riley", "name": "Ri"}, sam)[0] == 409)
json.dump({"id": "x1", "action": "add", "stage": "working", "at": time.time() - 3600}, open(STATUS, "w"))
st, d, _ = call("POST", "/frontdoor/api/change", {"action": "remove", "member": "riley", "confirm": " riley "}, sam)
left = json.load(open(REQ)) if os.path.isfile(REQ) else {}
check("a helper that died an hour ago does not block the page for ever; remove asks with the person's id only",
      st == 202 and left == {"id": d["id"], "action": "remove", "by": "sam", "member": "riley"}, (st, d, left))
check("remove: they are signed out at once", call("GET", "/frontdoor/api/family", cookie=riley)[0] == 401)
os.unlink(REQ)
st, d, _ = call("POST", "/frontdoor/api/change", {"action": "role", "member": "casey", "role": "adult"}, sam)
check("role: asked with the id and the role", st == 202 and json.load(open(REQ)) == {"id": d["id"], "action": "role", "by": "sam", "member": "casey", "role": "adult"})
os.unlink(REQ)
st, d, _ = call("POST", "/frontdoor/api/change", {"action": "rename", "member": "casey", "name": "Casey Jo"}, sam)
check("rename: asked with the id and the new name", st == 202 and json.load(open(REQ)) == {"id": d["id"], "action": "rename", "by": "sam", "member": "casey", "name": "Casey Jo"})
os.unlink(REQ)
st, d, _ = call("POST", "/frontdoor/api/change", {"action": "house", "member": "casey", "house": "on", "token": "x", "url": "http://evil"}, sam)
check("house: asked with the id and on or off, and nothing else the page sent",
      st == 202 and json.load(open(REQ)) == {"id": d["id"], "action": "house", "by": "sam", "member": "casey", "house": "on"})
os.unlink(REQ)
st, d, _ = call("POST", "/frontdoor/api/change", {"action": "key", "key": KEY.lower().replace("-", " "), "member": "x"}, sam)
check("key: asked in its one form, and nothing else the page sent",
      st == 202 and json.load(open(REQ)) == {"id": d["id"], "action": "key", "by": "sam", "key": KEY})
os.unlink(REQ)
os.path.lexists(REQ) and os.unlink(REQ)
riley = signin("riley")
st, d, _ = call("POST", "/frontdoor/api/change", {"action": "setting", "item": "seerr", "values": {"url": "http://192.168.1.20:5055", "key": "k1"}, "anyway": True, "member": "x"}, sam)
check("setting: a master's, left for root as it was typed",
      st == 202 and json.load(open(REQ)) == {"id": d["id"], "action": "setting", "by": "sam", "item": "seerr", "values": {"url": "http://192.168.1.20:5055", "key": "k1"}, "anyway": True, "clear": False}, (st, d))
os.unlink(REQ)
check("setting, backup: nobody else's, and only in their form",
      [call("POST", "/frontdoor/api/change", b, who)[0] for b, who in (({"action": "setting", "item": "ha", "values": {}}, riley), ({"action": "backup", "state": "off"}, riley),
       ({"action": "setting", "item": "../x", "values": {}}, sam), ({"action": "setting", "item": "ha", "values": {"url": [1]}}, sam), ({"action": "backup", "state": "restore"}, sam))]
      == [403, 403, 400, 400, 400] and not os.path.lexists(REQ))
check("the connections are shown to a master only", call("GET", "/frontdoor/api/setup", cookie=riley)[0] == 403 and call("GET", "/frontdoor/api/setup")[0] in (401, 403)
      and call("GET", "/frontdoor/api/setup", cookie=sam)[0] == 502)
check("key: something that is no key is refused here", call("POST", "/frontdoor/api/change", {"action": "key", "key": "HEARTH-1"}, sam)[0] == 400 and not os.path.lexists(REQ))
check("house: not for the first person, and only on or off",
      call("POST", "/frontdoor/api/change", {"action": "house", "member": "sam", "house": "off"}, sam)[0] == 400 and
      call("POST", "/frontdoor/api/change", {"action": "house", "member": "casey", "house": "yes"}, sam)[0] == 400 and
      not os.path.lexists(REQ))
st, d, _ = call("POST", "/frontdoor/api/change", {"action": "add", "name": "Quinn", "role": "child"},
                None)
check("nobody signed in: nothing", st in (401, 403) and not os.path.lexists(REQ))
c = http.client.HTTPConnection("127.0.0.1", PORT, timeout=10)
c.request("POST", "/frontdoor/api/change", json.dumps({"action": "add", "name": "Quinn", "role": "child"}),
          {"Content-Type": "application/json", "Host": f"127.0.0.1:{PORT}", "Cookie": sam, "Origin": "https://evil.example"})
check("another website cannot ask with a master's sign-in", c.getresponse().status == 403 and not os.path.lexists(REQ))

# ---- a phone blocked after three wrong codes: any grown-up may unblock it (not a child, not another website)
def dial(caller, code):
    c = http.client.HTTPConnection("127.0.0.1", PORT, timeout=10)
    body = f"caller={caller}&code={code}&secret={'p' * 32}"
    c.request("POST", "/frontdoor/phone/route", body, {"Content-Type": "application/x-www-form-urlencoded"})
    return c.getresponse().read().decode()


riley = signin("riley")
answers = [dial("2125550111", "000000") for _ in range(4)]
st, d, _ = call("GET", "/frontdoor/api/family", cookie=riley)
check("three wrong codes block that calling number, and the Settings page shows it blocked and until when",
      answers[2].startswith("locked") and answers[3].startswith("locked") and
      [b["from"] for b in d["phone_blocked"]] == ["+12125550111"] and d["phone_blocked"][0]["until"] > time.time(), (answers, d.get("phone_blocked")))
check("a child cannot unblock a phone", call("POST", "/frontdoor/api/phone/unblock", {"number": "+12125550111"}, casey)[0] == 403 and
      dial("2125550111", "000000").startswith("locked"))
check("a number that is not blocked: nothing to do", call("POST", "/frontdoor/api/phone/unblock", {"number": "+12125550199"}, riley)[0] == 404 and
      call("POST", "/frontdoor/api/phone/unblock", {"number": "phone:*"}, riley)[0] == 404)
st, d, _ = call("POST", "/frontdoor/api/phone/unblock", {"number": "(212) 555-0111"}, riley)
after = dial("2125550111", "000000")
st2, d2, _ = call("GET", "/frontdoor/api/family", cookie=riley)
check("a grown-up unblocks it: the next call is asked for a code again, and the page's call list says who unblocked it",
      st == 200 and after == "no" and not d2["phone_blocked"] and
      any(e["result"] == "unblocked" and e["why"] == "by Riley" and e["from"] == "+12125550111" for e in d2["phone_log"]), (st, d, after, d2.get("phone_log")))

start_door(page_changes=False)
sam = signin("sam")
st, d, _ = call("GET", "/frontdoor/api/family", cookie=sam)
check("switched off: a master still resets anyone, and the page says changes are off",
      d["master"] and d["changes"]["on"] is False and {m["id"]: m for m in d["members"]}["riley"]["can_reset"])
st, d, _ = call("POST", "/frontdoor/api/change", {"action": "add", "name": "Quinn", "role": "child"}, sam)
check("switched off: a change is refused with how to switch it on, and nothing is left for root",
      st == 409 and "--page-changes on" in d["error"] and not os.path.lexists(REQ), (st, d))
start_door(masters=[])
sam = signin("sam")
st, d, _ = call("GET", "/frontdoor/api/family", cookie=sam)
check("no masters (every family until someone at the server names one): the page is exactly as before",
      not d["master"] and d["changes"] is None and not {m["id"]: m for m in d["members"]}["riley"]["can_reset"] and
      call("POST", "/frontdoor/api/change", {"action": "add", "name": "Quinn", "role": "child"}, sam)[0] == 403)
start_door(masters=["casey", "nobody"])
check("a child or a stranger named as master in the file is not one",
      call("GET", "/frontdoor/api/family", cookie=signin("casey"))[0] == 403 and not FD.is_master({"masters": ["casey"]}, members[2]))

# the page's script: the master's controls are in it, and it still loads nothing from anywhere else
js = FD.FAMILY_JS
check("the Settings page has the master's controls and asks before removing",
      all(x in js for x in ("action:'rename'", "action:'role'", "action:'remove'", "action:'add'", "action:'house'", "to confirm", "/frontdoor/api/change")) and
      "http://" not in js and "https://" not in js)

# ================================================================ 6. a renamed person's app history stays put
STORE = os.path.join(WORK, "app-data")
os.makedirs(STORE)
os.environ["KG_DATA"] = STORE
app_link = importlib.import_module("app_link")
app_link.STATE["cfg"] = {"owner": {"id": "riley", "name": "Riley Anne", "role": "adult", "data_name": "Riley"}}
check("the Jarvis app: a renamed person's conversation and phones are still filed under the first name",
      app_link._slug("Riley Anne") == "riley" == app_link._slug("riley anne") == app_link._slug("Riley"))
app_link.STATE["cfg"] = {"owner": {"id": "riley", "name": "Riley", "role": "adult"}}
check("... and nobody else's filing changes", app_link._slug("Riley") == "riley" and app_link._slug("Mary Ann") == "mary-ann")
app_link.STATE["cfg"] = None

for p in PROCS:
    p.terminate()
shutil.rmtree(WORK, ignore_errors=True)
print(f"\n{sum(RESULTS)} of {len(RESULTS)} checks passed")
sys.exit(0 if all(RESULTS) else 1)
