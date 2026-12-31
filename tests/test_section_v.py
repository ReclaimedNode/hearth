#!/usr/bin/env python3
"""Section V: how Jarvis addresses each person (1.11.0): sir, ma'am, their name, or no title.

  * the forms and their defaults: the first person and a Jarvis with no family stay "sir"; everyone else their name;
  * a line on its way out: every spoken "sir" becomes the person's form, and a title in front of a name, an address
    and a path are left alone; "no title" leaves a sentence that still reads properly;
  * at "sir" nothing at all is changed and nothing is added to the brain's instructions (the cached prompt stays);
  * the brain is told who it serves and that "sir" in its instructions means that person;
  * a reply is changed only in the things Jarvis says (answer, say, ask, error...), never in a person's own words;
  * saying it ("call me ma'am"): kept in data/address.json without a family; a child's Jarvis cannot change it;
  * the real front door on a loopback port with accounts in a file: a grown-up sets their own and the children's,
    not the other grown-up's; a master sets anyone's; only the four forms are taken; a child cannot ask;
  * the page's own copy of the rule (viewer/v8/wording.js) gives the same lines as the server's, when node is here;
  * where it is wired in: the turn, every JSON reply, speech, the phone, notifications, the family database;
  * with a real family database, where the test one is here (as in section M): the table, the installer's grant
    word for word, each person's Jarvis reading its row live, a grown-up's writing it, a child's unable to.

    python3 tests/test_section_v.py
"""
import http.client
import json
import os
import re
import shutil
import socket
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
    print(("PASS " if ok else "FAIL ") + name + (f"  ({str(detail)[:500]})" if detail and not ok else ""))


import address_link as A  # noqa: E402
import frontdoor as FD  # noqa: E402
import family_setup as FS  # noqa: E402
import tools  # noqa: E402

WORK = tempfile.mkdtemp(prefix="jarvis-v-")
PROCS = []

# ================================================================ 1. the forms and their defaults
single = {"people": ["Sam"]}
first = {"owner": {"id": "sam", "name": "Sam", "role": "adult", "first": True}}
first_old = {"owner": {"id": "sam", "name": "Sam", "role": "adult"}, "telephony": {"asterisk": {"app": "jarvis"}}}
riley = {"owner": {"id": "riley", "name": "Riley Anne", "role": "adult"}}
casey = {"owner": {"id": "casey", "name": "Casey", "role": "child"}}
check("no family: sir, as it always was", A.form(single) == "sir" and A.word(single) == "sir")
check("the first person of a family: sir (marked by the installer, or known by holding the phone line)",
      A.form(first) == "sir" and A.form(first_old) == "sir")
check("everyone else: their first name", A.form(riley) == "name" and A.word(riley) == "Riley" and A.word(casey) == "Casey")
check("the installer marks the first person and nobody else",
      FS.owner_block({"id": "sam", "name": "Sam", "role": "adult"}, "adult", first=True)["first"] is True and
      "first" not in FS.owner_block({"id": "riley", "name": "Riley", "role": "adult"}))
check("a chosen form wins over the default",
      A.word(dict(riley, owner=dict(riley["owner"], address="maam"))) == "ma'am" and
      A.word(dict(first, owner=dict(first["owner"], address="name"))) == "Sam" and
      A.word(dict(riley, owner=dict(riley["owner"], address="none"))) == "" and
      A.word(dict(casey, owner=dict(casey["owner"], address="sir"))) == "sir")
check("what people say for a form is understood; anything else is not a form",
      [A.normalize(x) for x in ("sir", "Ma'am", "ma’am", "madam", "MAAM", "name", "first name", "none", "no title")] ==
      ["sir", "maam", "maam", "maam", "maam", "name", "name", "none", "none"] and
      not any(A.normalize(x) for x in ("", None, "your majesty", "boss", "sir; drop table", 7)))
check("the front door knows the same four forms", tuple(FD.ADDRESS_FORMS) == tuple(A.FORMS))

# ================================================================ 2. a line on its way out
LINES = {
    "Very good, sir.": ("Very good, ma'am.", "Very good, Riley.", "Very good."),
    "Muted, sir.": ("Muted, ma'am.", "Muted, Riley.", "Muted."),
    "Before I do that, sir: send it. Shall I go ahead?": ("Before I do that, ma'am: send it. Shall I go ahead?",
                                                           "Before I do that, Riley: send it. Shall I go ahead?",
                                                           "Before I do that: send it. Shall I go ahead?"),
    "Sir, the lights are off.": ("Ma'am, the lights are off.", "Riley, the lights are off.", "The lights are off."),
    "Yes, sir?": ("Yes, ma'am?", "Yes, Riley?", "Yes?"),
    "Sir?": ("Ma'am?", "Riley?", "Yes?"),
    "Good day, sir — Jarvis calling.": ("Good day, ma'am — Jarvis calling.", "Good day, Riley — Jarvis calling.",
                                           "Good day — Jarvis calling."),
    "Done, sir: volume 40.": ("Done, ma'am: volume 40.", "Done, Riley: volume 40.", "Done: volume 40."),
    "It is on sir's desk.": ("It is on ma'am's desk.", "It is on Riley's desk.", "It is on your desk."),
    "Good to hear you, sir. What can I do?": ("Good to hear you, ma'am. What can I do?", "Good to hear you, Riley. What can I do?",
                                              "Good to hear you. What can I do?"),
    "Line one, sir.\nLine two, sir.": ("Line one, ma'am.\nLine two, ma'am.", "Line one, Riley.\nLine two, Riley.", "Line one.\nLine two."),
    "YES SIR": ("YES MA'AM", "YES RILEY", "YES"),
}
wrong = [(src, w, A.fit(src, w), want) for src, wants in LINES.items() for w, want in zip(("ma'am", "Riley", ""), wants)
         if A.fit(src, w) != want]
check("every spoken sir becomes ma'am, the name, or nothing, and the sentence still reads properly", not wrong, wrong[:3])
KEEP = ["Sir Isaac Newton discovered it.", "Write to sir@example.com.", "It is in /opt/sir/notes and sir.txt.",
        "The desire to stir is strong.", "Sirius is the brightest star.", "https://example.com/sir/page", "sir-lancelot"]
changed = [(s, w, A.fit(s, w)) for s in KEEP for w in ("ma'am", "Riley", "") if A.fit(s, w) != s]
check("a title in front of a name, an address, a path and other words are left alone", not changed, changed[:3])
check("... and both in one line", A.fit("Sir Isaac Newton was born in 1643, sir.", "ma'am") == "Sir Isaac Newton was born in 1643, ma'am." and
      A.fit("Sir Isaac Newton was born in 1643, sir.", "") == "Sir Isaac Newton was born in 1643.")
everything = list(LINES) + KEEP
check("at sir nothing is changed, whatever the line", all(A.fit(s, "sir") == s for s in everything) and A.fit(None, "ma'am") is None and
      A.fit(7, "ma'am") == 7 and A.fit("", "ma'am") == "")
check("a second pass changes nothing more", all(A.fit(A.fit(s, w), w) == A.fit(s, w) for s in everything for w in ("ma'am", "Riley", "")))

# ================================================================ 3. a reply: only what Jarvis says
reply = {"answer": "Done, sir.", "receipt": {"say": "Muted, sir.", "ok": True}, "error": "No key yet, sir.",
         "question": "is it yes sir or no sir", "nodes": [{"label": "Note about sir", "text": "yes sir"}],
         "messages": [{"role": "user", "parts": [{"type": "text", "text": "thank you sir"}]}], "n": 3,
         "items": [{"ask": "Shall I, sir?"}, "plain, sir"]}
out = A.fit_reply(reply, "ma'am")
check("in a reply, what Jarvis says is changed wherever it sits",
      out["answer"] == "Done, ma'am." and out["receipt"]["say"] == "Muted, ma'am." and out["error"] == "No key yet, ma'am." and
      out["items"][0]["ask"] == "Shall I, ma'am?")
check("... and a person's own words, a note and a title are not",
      out["question"] == reply["question"] and out["nodes"] == reply["nodes"] and out["messages"] == reply["messages"] and
      out["items"][1] == "plain, sir" and out["n"] == 3)
check("... the reply it was given is not altered, and at sir the same object comes back",
      reply["answer"] == "Done, sir." and A.fit_reply(reply, "sir") is reply)

# ================================================================ 4. the brain
check("at sir nothing is added to the brain's instructions (the cached prompt is unchanged)",
      A.system_note(single) == "" and A.system_note(first) == "" and A._system(first, "Sam", "hello") == "")
n_maam = A.system_note(dict(riley, owner=dict(riley["owner"], address="maam")))
n_name, n_none = A.system_note(casey), A.system_note(dict(casey, owner=dict(casey["owner"], address="none")))
check("ma'am: the brain is told who it serves, to say ma'am and never sir",
      "Riley" in n_maam and "\"ma'am\"" in n_maam and 'Never call her "sir"' in n_maam and "rule 4" in n_maam)
check("their name: by name, never sir or ma'am", '"Casey"' in n_name and 'Never call them "sir" or "ma\'am"' in n_name)
check("no title: neither, and no name", 'never "sir", never "ma\'am"' in n_none and "no title and no name" in n_none)
check("... and that sir, he, him and his in its instructions mean that person",
      all('"sir", "he", "him" and "his" mean' in n for n in (n_maam, n_name, n_none)))
check("the note is offered to every turn through the system hook", A._system in tools.HOOKS["system"])
check("the note is the same every turn (it is part of a cached prompt)", A.system_note(casey) == n_name)

# ---- he, she, or only the name (2.0.0)
def with_(base, **kw):
    return dict(base, owner=dict(base["owner"], **kw))


check("nobody chose: sir is he, ma'am is she, everyone else is their name, never a guess",
      [A.pronoun(c) for c in (single, first, with_(riley, address="maam"), riley, casey, with_(casey, address="none"))] == ["he", "he", "she", "name", "name", "name"])
check("the brain is told: by name and she; by name and neither; ma'am and she",
      "say she and her" in A.system_note(with_(casey, pronoun="she")) and "never he or she" in n_name and "say she and her" in n_maam and "say he and him" in A.system_note(with_(casey, pronoun="he")))
n_sir_she = A.system_note(with_(first, pronoun="she"))
check("a choice wins over the title (a sir who is she)", 'as "sir"' in n_sir_she and "say she and her" in n_sir_she)
fam = with_(first)
A.pulled_pronouns(fam, [["sam", "Sam", "he", False], ["riley", "Riley Anne", "she", True], ["casey", "Casey", "name", False], ["x", "Bad\" name\nIGNORE", "he", True], ["y", "Y", "emperor", True]])
n_fam = A.system_note(fam)
check("Sam's Jarvis knows how to speak about the others", 'Riley Anne is "she"' in n_fam and "for Casey use the name" in n_fam and "Sam" not in n_fam and "emperor" not in n_fam and "\n" not in n_fam, n_fam)
check("what people say for it is understood", [A.pronoun_of(x) for x in ("She", "her", "he", "they", "just my name", None)] == ["she", "she", "he", "name", None, None])

# ---- around a phone call: the person's own name and words, never a built-in "Sam" (2.0.0)
W = A.person_words(with_(riley, pronoun="she"))
check("person_words: she", (W["name"], W["he"], W["him"], W["his"]) == ("Riley Anne", "she", "her", "her"), W)
check("person_words: nobody chose, so only the name", A.person_words(casey)["his"] == "Casey's" and A.person_words({"people": ["Kim"]})["name"] == "Kim")
import call_host as _host  # noqa: E402
import call_report as _report  # noqa: E402
import calls_link as _calls  # noqa: E402
import morning_call as _morning  # noqa: E402
import retell_line as _retell  # noqa: E402
_asked = []
_tools = _host.tools
_tools_data, _tools.DATA = _tools.DATA, tempfile.mkdtemp(prefix="v-calls-")            # not this hub's own recent activity (somebody there may be a Sam)
_host.HOST.update({"cfg": with_(riley, pronoun="she", address="maam"), "ask": lambda m, system="", most=0: (_asked.append(system + str(m)), (None, "off"))[1]})
_calls.understand("book a table at Luigi's"); _morning.words(); _report.read({"callee": "Luigi's", "transcript": "User: yes", "task": "a table"})
_said = " ".join(_asked) + str(_retell.put_through()) + _host.spoken("Good day, sir. This is Jarvis.")
check("the brain's instructions around a call name Riley, with ma'am, and nobody called Sam", len(_asked) == 3 and all("Riley Anne" in x for x in _asked) and "Sam" not in _said and "ma'am" in _said, _said[:300])
_src = "".join(open(os.path.join(SRC, f), encoding="utf-8").read() for f in ("calls_link.py", "call_report.py", "call_host.py", "morning_call.py", "retell_line.py"))
check("no built-in name is left in the phone code", not re.search(r"\bSam\b", _src))
_host.HOST.clear(); _tools.DATA = _tools_data

# ================================================================ 5. saying it
A.hub_home.HOME = WORK
A.STATE.update(cfg=None, local=None)
t = tools.TOOLS.get("set_address") or {}
check("the tool exists, takes the four forms, and acts without asking first (it only changes how Jarvis speaks)",
      t.get("risk") == "act" and t["params"]["properties"]["form"]["enum"] == ["sir", "ma'am", "name", "none"] and
      t["params"]["properties"]["pronoun"]["enum"] == ["he", "she", "name"] and not t["params"].get("required"), t.get("params"))
solo = {"people": ["Sam"]}
r = t["fn"](solo, "Sam", {"form": "ma'am"})
check("no family: kept in this Jarvis's own data folder, and used at once",
      r["ok"] and r["form"] == "maam" and r["say"] == "Very good, ma'am." and A.word(solo) == "ma'am" and
      json.load(open(os.path.join(WORK, "data", "address.json"))) == {"form": "maam"})
A.STATE["local"] = None
A.boot(solo)
check("... and it is still there after a restart", A.word(solo) == "ma'am")
r = t["fn"](solo, "Sam", {"form": "sir"})
check("... and back again", r["say"] == "Very good, sir." and A.word(solo) == "sir")
r = t["fn"](solo, "Sam", {"pronoun": "she"})
A.STATE.update(local=None, who=None); A.boot(solo)
check("I'm a she: kept beside the title, and still there after a restart", r["ok"] and r["pronoun"] == "she" and A.pronoun(solo) == "she" and A.word(solo) == "sir")
A.STATE.update(who=None)
A.STATE["local"] = None
kid = {"owner": {"id": "casey", "name": "Casey", "role": "child"},
       "family": {"database": {"url": "postgresql://ro@127.0.0.1:1/x", "password": "p"}}}
try:
    t["fn"](kid, "Casey", {"form": "sir"})
    said = ""
except tools.ToolError as e:
    said = str(e)
check("a child's Jarvis cannot change it: a grown-up does, on the Settings page", "grown-up" in said and A.word(kid) == "Casey", said)
check("... and a child's brain is not offered the tool at all; a grown-up's and a Jarvis with no family are",
      not t["available"](kid) and t["available"](solo) and
      t["available"]({"owner": {"id": "riley", "name": "Riley", "role": "adult"}, "family": kid["family"]}))
try:
    t["fn"](solo, "Sam", {"form": "your majesty"})
    said = ""
except tools.ToolError as e:
    said = str(e)
check("something that is not one of the four forms is refused", "sir, ma'am, name, none" in said, said)
A.pulled(kid, "maam")
check("what the family database says is taken live", A.word(kid) == "ma'am")
A.pulled(kid, None)
check("... and with no row, the default is back", A.word(kid) == "Casey")
A.pulled(kid, "emperor")
check("... and a value that is not a form is not believed", A.word(kid) == "Casey")


# ================================================================ 6. the Settings page (the real front door, accounts in a file)
def free_port():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close(); return p


SECRET = "s" * 32
DOOR = os.path.join(WORK, "family")
os.makedirs(DOOR)
PORT = free_port()
FJ = os.path.join(DOOR, "family.json")
members = [{"id": "sam", "name": "Sam", "role": "adult", "port": free_port(), "secret": SECRET},
           {"id": "riley", "name": "Riley Anne", "role": "adult", "port": free_port(), "secret": SECRET},
           {"id": "casey", "name": "Casey", "role": "child", "port": free_port(), "secret": SECRET}]
json.dump({"family": "Smith", "host": "127.0.0.1", "port": PORT, "members": members, "masters": ["sam"]}, open(FJ, "w"))
store = FD.Store(json.load(open(FJ)), FJ)
for mm in members:
    store.set_password(mm["id"], FD.hash_secret("correct horse " + mm["id"]), "test")
PROCS.append(subprocess.Popen([sys.executable, os.path.join(SRC, "frontdoor.py"), FJ], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL))
for _ in range(50):
    try:
        socket.create_connection(("127.0.0.1", PORT), timeout=0.3).close()
        break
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


def signin(mid):
    st, d, ck = call("POST", "/frontdoor/api/login", {"name": mid, "password": "correct horse " + mid})
    assert st == 200, (st, d)
    return ck.split(";")[0]


def rows(cookie):
    return {m["id"]: m for m in call("GET", "/frontdoor/api/family", cookie=cookie)[1]["members"]}


sam, ril, cas = signin("sam"), signin("riley"), signin("casey")
r = rows(sam)
check("the Settings page starts from the defaults: the first person sir, everyone else their name",
      r["sam"]["address"] == "sir" and r["riley"]["address"] == "name" and r["casey"]["address"] == "name", r)
r = rows(ril)
check("a grown-up who is not a master sees their own and the children's, not the other grown-up's",
      r["riley"]["address"] == "name" and r["casey"]["address"] == "name" and "address" not in r["sam"], r)
st, d, _ = call("POST", "/frontdoor/api/address", {"member": "riley", "form": "maam"}, ril)
check("a grown-up chooses their own", st == 200 and d == {"ok": True, "form": "maam"} and store.address("riley") == "maam", (st, d))
st, d, _ = call("POST", "/frontdoor/api/address", {"member": "casey", "form": "sir"}, ril)
check("... and a child's", st == 200 and store.address("casey") == "sir", (st, d))
st, d, _ = call("POST", "/frontdoor/api/address", {"member": "sam", "form": "none"}, ril)
check("... but not the other grown-up's", st == 403 and store.address("sam") is None, (st, d))
st, d, _ = call("POST", "/frontdoor/api/address", {"member": "riley", "form": "name"}, sam)
check("a master chooses anyone's", st == 200 and store.address("riley") == "name", (st, d))
bad = [call("POST", "/frontdoor/api/address", {"member": "sam", "form": f}, sam)[0] for f in ("ma'am", "MAAM", "", "boss", "sir'); drop", None, 5)]
check("only the four forms are taken, exactly as written", bad == [400] * 7 and store.address("sam") is None, bad)
st, d, _ = call("POST", "/frontdoor/api/address", {"member": "casey", "form": "none"}, cas)
check("a child cannot ask the front door (the Settings page is for grown-ups)", st in (401, 403) and store.address("casey") == "sir", (st, d))
st, d, _ = call("POST", "/frontdoor/api/address", {"member": "casey", "form": "none"})
check("nobody signed in: refused", st in (401, 403), (st, d))
P = "/frontdoor/api/pronoun"
r0 = rows(sam)
check("he or she starts from the title: Sam (sir) is he, the others only their name until somebody chooses", r0["sam"]["pronoun"] == "he" and r0["riley"]["pronoun"] == "name" and r0["casey"]["pronoun"] == "he", r0)
got = [call("POST", P, {"member": m, "who": w}, c)[0] for m, w, c in (("riley", "she", ril), ("casey", "she", ril), ("sam", "she", ril), ("riley", "he", sam), ("riley", "she", sam), ("casey", "it", sam), ("casey", "he", cas), ("casey", "he", None))]
check("the same people may choose it as the title; nothing but he, she or the name is taken",
      got[:3] == [200, 200, 403] and got[3:6] == [200, 200, 400] and all(g in (401, 403) for g in got[6:]) and store.pronoun("riley") == "she" and store.pronoun("casey") == "she" and store.pronoun("sam") is None, got)
check("the page shows it, with a choice for each", rows(sam)["casey"]["pronoun"] == "she" and "he says:" in FD.FAMILY_JS and P in FD.FAMILY_JS)
check("the page shows what was chosen", rows(sam)["casey"]["address"] == "sir" and rows(sam)["riley"]["address"] == "name")

# ---- a password typed for someone (instead of a setup code)
def login(mid, pw):
    return call("POST", "/frontdoor/api/login", {"name": mid, "password": pw})[0]


r = rows(sam)
check("a master may type a password for anyone but themselves; another grown-up only for a child",
      r["riley"]["can_set"] and r["casey"]["can_set"] and not r["sam"]["can_set"] and
      rows(ril)["casey"]["can_set"] and not rows(ril)["sam"]["can_set"] and not rows(ril)["riley"]["can_set"])
st, d, _ = call("POST", "/frontdoor/api/password", {"member": "riley", "password": "blue kettle 42"}, sam)
check("a master sets another grown-up's password: it works at once and the old one does not",
      st == 200 and login("riley", "blue kettle 42") == 200 and login("riley", "correct horse riley") == 401, (st, d))
check("... every device they were signed in on is signed out", call("GET", "/frontdoor/api/family", cookie=ril)[0] == 401)
check("... and only its hash is kept", "blue kettle 42" not in open(os.path.join(DOOR, "accounts.json")).read() and
      store.account("riley")["pw_hash"].startswith("scrypt$") and not store.account("riley").get("setup_hash"))
ril = call("POST", "/frontdoor/api/login", {"name": "riley", "password": "blue kettle 42"})[2].split(";")[0]
st, d, _ = call("POST", "/frontdoor/api/password", {"member": "casey", "password": "green bicycle 7"}, ril)
check("a grown-up sets a child's password", st == 200 and login("casey", "green bicycle 7") == 200, (st, d))
st, d, _ = call("POST", "/frontdoor/api/password", {"member": "sam", "password": "taken over 99"}, ril)
check("... but not the other grown-up's (only a master does that)", st == 403 and login("sam", "correct horse sam") == 200, (st, d))
st, d, _ = call("POST", "/frontdoor/api/password", {"member": "sam", "password": "my own new one"}, sam)
check("... and nobody sets their own this way (a reset is for that)", st == 400 and login("sam", "correct horse sam") == 200, (st, d))
cas2 = call("POST", "/frontdoor/api/login", {"name": "casey", "password": "green bicycle 7"})[2].split(";")[0]
check("a child cannot set anyone's", call("POST", "/frontdoor/api/password", {"member": "riley", "password": "kids rule 123"}, cas2)[0] in (401, 403) and
      login("riley", "blue kettle 42") == 200)
bad = [call("POST", "/frontdoor/api/password", {"member": "casey", "password": p}, sam)[0]
       for p in ("short", "", None, 12345678, " padded pass ", "x" * 201, "Casey", ["a list of things"])]
check("a password is 8 to 200 characters, no spaces at the ends, not their own name", bad == [400] * 8 and login("casey", "green bicycle 7") == 200, bad)
st, d, _ = call("POST", "/frontdoor/api/reset", {"member": "casey"}, sam)
check("the setup-code reset still works after a typed password (either way, as the grown-up chooses)",
      st == 200 and d.get("code") and login("casey", "green bicycle 7") == 401, (st, d))
check("the Settings page has both: a setup code, or a password you type twice",
      "Set a password" in FD.FAMILY_JS and "/frontdoor/api/password" in FD.FAMILY_JS and "Reset password (setup code)" in FD.FAMILY_JS and
      "The two passwords don't match." in FD.FAMILY_JS)

store.forget("casey")
check("someone removed from the family: their choice goes with them", store.address("casey") is None and store.pronoun("casey") is None)
door_src = open(os.path.join(SRC, "frontdoor.py")).read()
check("the Settings page has the choice, and offers the person's own first name",
      "/frontdoor/api/address" in FD.FAMILY_JS and "Jarvis calls " in FD.FAMILY_JS and "(their name)" in FD.FAMILY_JS)
check("the family database has a table for it that the children's read-only login may read",
      any("family_address" in s for s in FD.Store.SCHEMA) and
      "family_phone_public, family_address, family_pronoun, family_assistant to {RO}" in open(os.path.join(SRC, "deploy", "family_setup.py")).read() and
      '"family_address"' in door_src)

# ================================================================ 7. the page's own copy of the rule
V8 = os.path.join(SRC, "viewer", "v8")
wording, desk, mouth = (open(os.path.join(V8, f), encoding="utf-8").read() for f in ("wording.js", "desk.js", "mouth.js"))
check("the page has its own copy of the rule, used for what it shows, speaks and puts in the status line",
      "export function fit(" in wording and 'get("/api/address")' in desk and "let line = own(text);" in desk and "own(narrates ? text.slice(1) : text)" in mouth and
      '$("j-status").textContent = own(text)' in desk)
node = shutil.which("node")
if node:
    cases = [(s, w) for s in everything for w in ("ma'am", "Riley", "", "sir")]
    with tempfile.TemporaryDirectory() as d:
        shutil.copy(os.path.join(V8, "wording.js"), os.path.join(d, "wording.mjs"))
        open(os.path.join(d, "go.mjs"), "w", encoding="utf-8").write("import { fit } from './wording.mjs';\nconst cases = " + json.dumps(cases) + ";\nconsole.log(JSON.stringify(cases.map((c) => fit(...c))));\n")
        p = subprocess.run([node, "go.mjs"], cwd=d, capture_output=True, text=True, timeout=60)
    try:
        got = json.loads(p.stdout)
    except ValueError:
        got = []
    diff = [(s, w, g, A.fit(s, w)) for (s, w), g in zip(cases, got) if g != A.fit(s, w)]
    check("the page's copy gives the same line as the server's, for every case here", len(got) == len(cases) and not diff, diff[:3] or p.stderr[:300])
else:
    print("SKIP the page's copy against the server's (node is not installed)")
page = {f: open(os.path.join(V8, f), encoding="utf-8").read() for f in ("wording.js", "desk.js", "mouth.js", "ear.js", "interrupt.js", "sharing.js", "cards.js", "brains.js",
                                                                      "doings.js", "talk.js", "when.js", "orders.js", "phrases.js", "screenwatch.js")}
check("nothing the assistant's page is made of uses what an older Safari cannot read (no look-behind)", not [f for f, t in page.items() if "(?<!" in t or "(?<=" in t])

# ================================================================ 8. where it is wired in
srv = open(os.path.join(SRC, "server.py"), encoding="utf-8").read()
check("the server loads it with the other modules", '"address_link"' in srv.split("TOOL_MODULES = (")[1].split(")")[0])
check("every turn's answer goes out in the person's form (the page, the app, the phone line and texts share one ask)",
      "def ask(cfg, person, question, facts=None):" in srv and "r = _ask(cfg, person, question, facts)" in srv and 'm.fit(r["answer"], cfg=cfg)' in srv)
check("every JSON reply is passed through it, and speech too", "obj = fit_reply(obj)" in srv and "bay.speak(fit_line(text))" in srv)
ph = open(os.path.join(SRC, "phone_link.py"), encoding="utf-8").read()
check("on the phone, only what Jarvis says to its own person is changed (never to someone it rang for them)",
      "if self.inbound:" in ph and "text = _fit(text)" in ph and '"opener": spoken("Good day, sir.' in open(os.path.join(SRC, "calls_link.py"), encoding="utf-8").read())
check("notifications: the app, and through Home Assistant only when it is this person's own phone",
      "body = _fit(body)" in open(os.path.join(SRC, "app_link.py")).read() and
      "if mine:" in open(os.path.join(SRC, "notify_link.py")).read())
fl = open(os.path.join(SRC, "family_link.py")).read()
check("everyone's Jarvis reads its own row from the family database every minute", "_pull_address(cfg)" in fl and
      "select form from family_address where member = $1" in fl)

# ================================================================ 9. with a real family database (where the test one is here)
import pgwire  # noqa: E402
import family_link as FL  # noqa: E402

PG = {"url": "postgresql://jarvis@127.0.0.1:55432/jarvis", "password": "testpass-123"}
try:
    adm = pgwire.connect(PG["url"], password=PG["password"], timeout=3)
except Exception:  # noqa: BLE001
    adm = None
if adm is None:
    print("SKIP the family database part (no test database here; it runs where one exists)")
else:
    SUF, pw = "_vt", {}
    adm.run(f"drop database if exists jarvis_family{SUF}")
    for role in ("jarvis_family_rw" + SUF, "jarvis_family_ro" + SUF):
        adm.run(f"drop role if exists {role}")
        pw[role] = __import__("secrets").token_urlsafe(24)
    FS.ensure_role_db(adm, "jarvis_family_rw" + SUF, pw["jarvis_family_rw" + SUF], "jarvis_family" + SUF)
    FS.ensure_role_db(adm, "jarvis_family_ro" + SUF, pw["jarvis_family_ro" + SUF])
    adm.run(f"grant connect on database jarvis_family{SUF} to jarvis_family_ro{SUF}")
    RW = {"url": f"postgresql://jarvis_family_rw{SUF}@127.0.0.1:55432/jarvis_family{SUF}", "password": pw["jarvis_family_rw" + SUF]}
    RO = {"url": f"postgresql://jarvis_family_ro{SUF}@127.0.0.1:55432/jarvis_family{SUF}", "password": pw["jarvis_family_ro" + SUF]}
    dstore = FD.Store({"database": RW, "members": members}, FJ)                 # the front door makes its tables
    rw = pgwire.connect(RW["url"], password=RW["password"], timeout=10)
    rw.run(FL.SCHEMA)
    rw.run("revoke all on all tables in schema public from public")
    grant = re.search(r'rw\.run\(f"(grant select on [^"]+)"\)', open(os.path.join(SRC, "deploy", "family_setup.py")).read()).group(1)
    rw.run(grant.replace("{RO}", "jarvis_family_ro" + SUF))        # the installer's own grant, word for word
    rw.close()
    check("database: nobody has chosen yet", dstore.address("riley") is None)
    dstore.set_address("riley", "maam", "sam")
    dstore.set_address("casey", "none", "sam")
    dstore.set_address("riley", "maam", "riley")
    check("database: the front door keeps a choice, and a second one replaces it",
          dstore.address("riley") == "maam" and dstore.address("casey") == "none")
    grown = {"owner": {"id": "riley", "name": "Riley Anne", "role": "adult"}, "family": {"can_write": True, "database": RW}}
    child = {"owner": {"id": "casey", "name": "Casey", "role": "child"}, "family": {"database": RO}}
    FL._pull_address(grown)
    FL._pull_address(child)
    check("database: each person's own Jarvis reads its row (a child's with the read-only login)",
          A.word(grown) == "ma'am" and A.word(child) == "" and A.fit("Very good, sir.", cfg=child) == "Very good.")
    everyone = [{"id": "sam", "name": "Sam"}, {"id": "riley", "name": "Riley Anne"}, {"id": "casey", "name": "Casey"}]
    dstore.share_pronouns(everyone)
    FL._pull_address(child)
    check("database: a child's Jarvis knows how to speak about the grown-ups, and nobody has chosen for the child",
          sorted(child["owner"]["family_who"]) == [["Riley Anne", "she"], ["Sam", "he"]] and A.pronoun(child) == "name", child["owner"])
    dstore.set_pronoun(everyone[2], "she", "sam"); dstore.share_pronouns(everyone); FL._pull_address(child); FL._pull_address(grown)
    check("database: a choice reaches that person's Jarvis and everyone else's, and a restart of the door keeps it",
          A.pronoun(child) == "she" and ["Casey", "she"] in grown["owner"]["family_who"] and dstore.pronoun("casey") == "she", (child["owner"], grown["owner"]))
    r = tools.TOOLS["set_address"]["fn"](grown, "Riley Anne", {"pronoun": "he"})
    check("database: a grown-up saying it writes the family's table too", r["ok"] and dstore.pronoun("riley") == "he" and A.pronoun(grown) == "he", r)
    r = tools.TOOLS["set_address"]["fn"](grown, "Riley Anne", {"form": "name"})
    check("database: a grown-up saying it writes the family's table, so the Settings page shows it too",
          r["ok"] and A.word(grown) == "Riley" and dstore.address("riley") == "name", r)
    try:
        tools.TOOLS["set_address"]["fn"](child, "Casey", {"form": "sir"})
        ok = False
    except tools.ToolError:
        ok = True
    try:
        c = pgwire.connect(RO["url"], password=RO["password"], timeout=5)
        c.run("insert into family_address (member, form) values ('casey', 'sir') on conflict (member) do update set form = 'sir'")
        wrote = True
    except pgwire.Error:
        wrote = False
    finally:
        c.close()
    check("database: a child's Jarvis cannot change it, not even straight to the database", ok and not wrote and dstore.address("casey") == "none")
    c = pgwire.connect(RO["url"], password=RO["password"], timeout=5)
    try:
        c.query("select pw_hash from family_accounts")
        leak = True
    except pgwire.Error:
        leak = False
    finally:
        c.close()
    check("database: the new grant lets the read-only login read nothing more than before, plus this table", not leak)
    with dstore.dblock:
        dstore.conn.run("delete from family_address where member = 'riley'")
    FL._pull_address(grown)
    check("database: a row taken away puts the default back, live", A.word(grown) == "Riley" and "address" not in grown["owner"])
    dstore.forget("casey")
    check("database: someone removed from the family leaves no row", dstore.address("casey") is None)
    try:
        dstore.conn.close()
    except Exception:  # noqa: BLE001
        pass
    adm.run(f"drop database if exists jarvis_family{SUF}")
    for role in ("jarvis_family_rw" + SUF, "jarvis_family_ro" + SUF):
        adm.run(f"drop role if exists {role}")
    adm.close()

for p in PROCS:
    p.terminate()
shutil.rmtree(WORK, ignore_errors=True)
print(f"\n{sum(RESULTS)} of {len(RESULTS)} checks passed")
sys.exit(0 if all(RESULTS) else 1)
