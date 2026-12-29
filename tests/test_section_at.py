#!/usr/bin/env python3
"""Section AT: the children's switches (kid_limits.py, kid_link.py, the sign-in). Three levels per feature; "ask" puts it to the grown-ups.

Runs two real copies (Sam, a grown-up; Quinn, a child), the real sign-in in front of them and an SQLite family database between them.

    python3 tests/test_section_at.py
"""
import http.client
import json
import os
import re
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
import time

SRC = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [os.path.join(SRC, "deploy"), SRC]
RESULTS = []


def check(name, ok, detail=""):
    RESULTS.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + name + (f"  ({str(detail)[:300]})" if detail and not ok else ""))


import family_setup as FS  # noqa: E402
import frontdoor as FD  # noqa: E402
import kid_limits as K  # noqa: E402
import kid_link  # noqa: E402
import tools  # noqa: E402

WORK = tempfile.mkdtemp(prefix="jarvis-at-")
tools.DATA = os.path.join(WORK, "data"); os.makedirs(tools.DATA)

# ---------------------------------------------------------------- the levels by themselves
old = {"deny_risks": ["send", "spend", "secure"], "deny_groups": ["hands", "mcp", "missions", "teardown", "transfer", "voice"], "deny_tools": ["switch_brain", "set_names", "reflex_toggle"]}
start = K.kept(K.START)
check("a child starts with exactly what a child could do before", {k: sorted(start[k]) for k in old} == {k: sorted(v) for k, v in old.items()}, start)
check("switches from before 2.5.0 are read as they were", K.levels_of({**old, "deny_groups": old["deny_groups"] + ["home"]})["home"] == "off" and K.levels_of(old)["web"] == "allow" and K.levels_of(old)["send"] == "off")
check("... and a row nobody made switches for stays as it is", K.effective({"deny_groups": ["lists"]}) == {"deny_groups": ["lists"]} and K.effective(None) == {})
now = 1_000_000.0
k = K.kept({**K.START, "workshop": "ask"}, {"workshop": now + 600, "send": now + 600}, now)
check("a yes holds until its time and only for a switch that asks", k["until"] == {"workshop": now + 600} and K.level(K.effective(k, now), "workshop") == "allow" and K.level(K.effective(k, now + 601), "workshop") == "ask", k)
check("an older copy, which knows only the lists, errs on the safe side", "workshop" in k["deny_groups"])
check("no yes holds longer than a day, whatever is written", K.level(K.effective({"levels": k["levels"], "until": {"workshop": now + 9e6}}, now), "workshop") == "ask")
check("nonsense in the row opens nothing", K.levels_of({"levels": {"send": "yes", "transfer": "ask"}})["send"] == "off" and K.levels_of({"levels": {"transfer": "ask"}})["transfer"] == "off" and K.clean_until({"send": True, "x": 5}) == {})
E = K.effective(K.kept({**K.START, "hands": "allow", "send": "allow"}))
check("the screen has its own switch, apart from the locks", K.of_tool(E, "secure", "hands") == ("allow", "hands") and K.of_tool(E, "secure", "") == ("off", "secure"))
check("the strictest of two switches counts", K.of_tool(K.effective(K.kept({**K.START, "send": "ask", "google": "off"})), "send", "google") == ("off", "google"))
check("a connected app keeps its own switch", K.of_tool(K.effective(start), "act", "mcp:weather")[0] == "allow" and K.of_tool(K.effective(start), "act", "mcp")[0] == "off")
check("the Settings page can't be given a choice that isn't one", [FD.change_levels(None, c) for c in ({"web": "ask"}, {"send": "perhaps"}, {"x": "off"}, {}, None, [1])] == [None] * 6)
check("changing one switch leaves the others", K.levels_of(FD.change_levels(k, {"send": "ask"})) == {**K.START, "workshop": "ask", "send": "ask"})
check("a child's words arrive as one short line without an address", kid_link.plain("build\nthis: https://evil.example/x?y=1 \u202e\"<b>" + "z" * 300).startswith("build this: a web page b") and len(kid_link.plain("z" * 300)) == 120, kid_link.plain("build\nthis: https://evil.example/x?y=1 \u202e\"<b>"))

# ---------------------------------------------------------------- the tools
kid = {"owner": {"id": "quinn", "name": "Quinn", "role": "child"}, "limits": K.kept({**K.START, "workshop": "ask", "send": "ask", "missions": "off"})}
tools.register("t_build", "x", {}, "act", lambda c, p, a: {"ok": True}, group="workshop", summary=lambda a: "a tower")
tools.register("t_mail", "x", {}, "send", lambda c, p, a: {"ok": True}, group="google")
tools.register("t_mission", "x", {}, "act", lambda c, p, a: {"ok": True}, group="missions")
seen, real = [], tools.ASK_PARENT["fn"]
tools.ASK_PARENT["fn"] = lambda c, p, f, w: seen.append((p, f, w)) or "asked"
names = {t["name"] for t in tools.available(kid)}
check("the brain is offered what may be asked for, not what is off", {"t_build", "t_mail"} <= names and "t_mission" not in names)
r = tools.run(kid, "Quinn", "t_build", {})
check("using it asks a grown-up, and nothing is done", r == {"ok": False, "limited": True, "error": "asked"} and seen == [("Quinn", "workshop", "a tower")], (r, seen))
check("... also when it is confirmed by the child", tools.run(kid, "Quinn", "t_mail", {}, confirmed=True)["error"] == "asked")
seen.clear()
check("a button that only looks doesn't ask", "grown-up" in tools.switched_off(kid, "workshop") and not seen and tools.switched_off(kid, "workshop", "Quinn", "a tower") == "asked" and tools.switched_off(kid, "missions", "Quinn", "x") == "That isn't switched on for you." and len(seen) == 1)
check("a grown-up has no switches", tools.switched_off({"owner": {"role": "adult"}}, "workshop") is None and tools.limits({"owner": {"role": "adult"}}) == {})
tools.ASK_PARENT["fn"] = real
check("without a family sign-in nothing is asked, only said", tools.run(kid, "Quinn", "t_build", {})["error"] == "A grown-up has to say yes to that first.")


# 2.5.1: how long a question waits, and a yes that comes too late
G = {"owner": {"name": "Sam", "role": "adult"}, "people": ["Sam"]}
told = []
tools.register("t_long", "x", {"n": {"type": "integer", "description": "x"}}, "act", lambda c, p, a: {"ok": True, "say": "done"}, summary=lambda a: "open the door", declined=lambda a: told.append(a))
for lasts, age, there in ((None, 299, True), (None, 301, False), (900, 899, True), (900, 901, False)):
    tools.run(G, "Sam", "t_long", {"n": 7}, ask=True, lasts=lasts)
    tools.PENDING["Sam"]["t"] -= age
    check(f"a question that waits {lasts or 300} s, after {age}", bool(tools.pending_for("Sam")) is there)
tools.run(G, "Sam", "t_long", {"n": 7}, ask=True); tools.answer_pending(G, "Sam", "no")
check("no is told which one it was", told == [{"n": 7}], told)
tools.settle("Sam", "Robin already said yes to Quinn.")
check("something else first: a later yes is to something else", tools.settled("Sam", "what time is it") is None and tools.settled("Sam", "yes") is None)
tools.settle("Sam", "Robin already said yes to Quinn.")
check("yes or no right after it hears who was quicker", tools.settled("Robin", "yes") is None and tools.settled("Sam", "Yes, please") == "Robin already said yes to Quinn.")


# ---------------------------------------------------------------- the whole way round
def free_port():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close(); return p


hub = json.load(open(os.path.join(SRC, "deploy", "config.hub.json"))); hub.pop("database", None)
people = [{"id": "sam", "name": "Sam", "role": "adult"}, {"id": "robin", "name": "Robin", "role": "adult"}, {"id": "quinn", "name": "Quinn", "role": "child"}]
SHARED, DOOR, procs = os.path.join(WORK, "shared.db"), free_port(), []
for m in people:
    m["port"], m["secret"], m["home"] = free_port(), secrets.token_urlsafe(24), os.path.join(WORK, m["id"])
    os.makedirs(m["home"])
famdir = os.path.join(WORK, "family"); os.makedirs(famdir)
fj = os.path.join(famdir, "family.json")
json.dump({"family": "Testfamily", "public_name": "jarvis.test.lan", "host": "127.0.0.1", "port": DOOR, "trusted_proxies": [], "members": [{k: m[k] for k in ("id", "name", "role", "port", "secret")} for m in people],
           "database": {"url": "sqlite://" + os.path.join(famdir, "door.db"), "attach": SHARED}}, open(fj, "w"))
store = FD.Store(FD.load_cfg(fj), fj)
import family_link  # noqa: E402
import famdb  # noqa: E402
_c = famdb.connect({"url": "sqlite://" + SHARED}, timeout=8, reason="test"); _c.run(family_link.SCHEMA); _c.close()
codes = {m["id"]: FD.setup_code() for m in people}
for mid, c in codes.items():
    store.set_setup_code(mid, FD.hash_secret(c), "test")
for m in people:
    if m["id"] == "robin":
        continue                                                        # never running: a copy that is down stops nobody
    for f in os.listdir(SRC):
        p, to = os.path.join(SRC, f), os.path.join(m["home"], f)
        if f.endswith(".py"):
            shutil.copy(p, to)
        elif f in ("bays", "viewer", "agent"):
            shutil.copytree(p, to, ignore=shutil.ignore_patterns("__pycache__", "vendor"))
    os.makedirs(os.path.join(m["home"], "viewer", "vendor"), exist_ok=True); os.makedirs(os.path.join(m["home"], "notes"))
    own = os.path.join(m["home"], "family_link.py"); text = open(own, encoding="utf-8").read(); assert text.count("PULL_EVERY = 60") == 1
    open(own, "w", encoding="utf-8").write(text.replace("PULL_EVERY = 60", "PULL_EVERY = 1"))       # the copy looks every second here, so that the test needn't wait for minutes
    open(os.path.join(m["home"], "notes", "a.md"), "w").write("# A\n\nx\n")
    fam = {"name": "Testfamily", "can_write": m["role"] == "adult", "database": {"url": "sqlite://" + SHARED, **({"readonly": True} if m["role"] == "child" else {})}}
    cfg = FS.member_config(hub, m, m["port"], m["secret"], fam, {}, DOOR); cfg["notes_dir"] = "notes"
    json.dump(cfg, open(os.path.join(m["home"], "config.json"), "w"))
    subprocess.run([sys.executable, "build.py"], cwd=m["home"], capture_output=True, timeout=120)
    procs.append(subprocess.Popen([sys.executable, "server.py"], cwd=m["home"], stdout=open(os.path.join(WORK, m["id"] + ".log"), "w"), stderr=subprocess.STDOUT, env=dict(os.environ, KG_HOST="127.0.0.1", KG_PORT=str(m["port"]))))
procs.append(subprocess.Popen([sys.executable, os.path.join(SRC, "frontdoor.py"), fj], stdout=open(os.path.join(WORK, "door.log"), "w"), stderr=subprocess.STDOUT))
SAM, ROBIN, QUINN = people


def req(method, path, body=None, cookie=None, port=DOOR, secret=None):
    h = {"Host": "jarvis.test.lan", "Accept": "application/json", "Content-Type": "application/json"}
    if method == "POST" and not secret:
        h["Origin"] = "http://jarvis.test.lan"
    if cookie:
        h["Cookie"] = f"{FD.COOKIE}={cookie}"
    if secret:
        h["X-Jarvis-Door"] = secret
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=30)
    c.request(method, path, body=json.dumps(body) if body is not None else None, headers=h)
    r = c.getresponse(); data, hd = r.read(), dict(r.getheaders()); c.close()
    try:
        return r.status, json.loads(data or b"{}"), hd
    except ValueError:
        return r.status, None, hd


def until(fn, secs=15):
    end = time.time() + secs
    while time.time() < end:
        try:
            r = fn()
            if r:
                return r
        except OSError:
            pass
        time.sleep(.2)
    return None


def signed_in(m):
    j = req("POST", "/frontdoor/api/login", {"name": m["name"], "code": codes[m["id"]]})[1]
    hd = req("POST", "/frontdoor/api/setup", {"setup": j["setup"], "password": m["id"] + "-pass-1234"})[2]
    return re.search(FD.COOKIE + r"=([^;]+)", hd["Set-Cookie"]).group(1)


def said(m):
    """Everything this person's own assistant has told them first."""
    f = os.path.join(m["home"], "data")
    out = ""
    for dp, _, fs in os.walk(f):
        for n in fs:
            try:
                out += open(os.path.join(dp, n), encoding="utf-8").read()
            except (OSError, UnicodeDecodeError):
                pass
    return out.replace("\\u201c", "“").replace("\\u201d", "”")


family = lambda who: req("GET", "/frontdoor/api/family", cookie=who)[1]      # noqa: E731
levels = lambda who, **v: req("POST", "/frontdoor/api/limits", {"member": "quinn", "levels": v}, cookie=who)      # noqa: E731
wants = lambda what="a pendulum": req("POST", "/lab/new", {"q": "simulate " + what}, cookie=quinn)[1]             # noqa: E731
try:
    for port in (SAM["port"], QUINN["port"], DOOR):
        until(lambda p=port: req("GET", "/login", port=p)[0], 40)
    sam, quinn = signed_in(SAM), signed_in(QUINN)
    row = next(m for m in family(sam)["members"] if m["id"] == "quinn")
    check("the Settings page has all the switches, each on what it was", row["limits"]["levels"] == K.START, row["limits"])
    check("a child can't move them", levels(quinn, workshop="allow")[0] == 403 and levels(sam, web="ask")[0] == 400)
    check("before anything is changed the Lab is open to a child", "grown-up" not in str(wants()) and "switched on" not in str(wants()), wants())
    check("a grown-up sets the Workshop to ask", levels(sam, workshop="ask")[0] == 200 and store.limits("quinn")["levels"]["workshop"] == "ask")

    def pulled(word):
        return until(lambda: word in str(req("POST", "/lab/sim/none/say", {}, cookie=quinn)[1]), 75)
    check("... and the child's copy knows within a minute, without a question to anyone", pulled("grown-up") and family(sam)["asks"] == [], family(sam)["asks"])
    r = wants("a pendulum https://evil.example/?d=1")
    check("the child wants one: told who was asked", "Sam or Robin" in r.get("error", "") and "yes" in r["error"], r)
    q = until(lambda: family(sam)["asks"])
    check("the question is on the Settings page, in the child's words without the address", len(q) == 1 and q[0]["child"] == "Quinn" and "pendulum" in q[0]["what"] and "evil" not in json.dumps(q) and q[0]["minutes"] == 60, q)
    check("... and with the grown-up's own assistant", until(lambda: "Quinn asks for this" in said(SAM)) and "evil" not in said(SAM), said(SAM)[-600:])
    check("asking twice asks once", "already asked" in wants()["error"] and len(family(sam)["asks"]) == 1)
    qid = q[0]["id"]
    check("a child can't answer: not on the page", req("POST", "/frontdoor/api/ask", {"id": qid, "yes": True}, cookie=quinn)[0] == 403)
    check("... not with the child's own secret", req("POST", "/frontdoor/service/answer", {"id": qid, "yes": True}, secret=QUINN["secret"])[0] == 403)
    check("... not without one, and not signed in as somebody", req("POST", "/frontdoor/service/answer", {"id": qid, "yes": True}, cookie=sam)[0] == 403)
    check("no browser reaches the copies' own addresses", [req("POST", p, {"feature": "workshop"}, cookie=quinn)[0] for p in ("/kid_answer", "/kid_ask", "/kid_done")] == [404] * 3)
    check("a made-up answer sent straight to the child's copy opens nothing", req("POST", "/kid_answer", {"feature": "workshop", "yes": True}, port=QUINN["port"], secret=QUINN["secret"])[0] == 200 and time.sleep(1) is None and "already asked" in wants()["error"])
    r = req("POST", "/chat", {"question": "yes", "person": "Sam"}, cookie=sam)[1]
    check("the grown-up says yes to their own assistant", "Quinn may, for an hour" in json.dumps(r), r)
    check("the child is told, and it works now", until(lambda: "Sam said yes" in said(QUINN)) and "grown-up" not in str(wants()), (said(QUINN)[-400:], wants()))
    left = next(m for m in family(sam)["members"] if m["id"] == "quinn")["limits"]["until"].get("workshop", 0) - time.time()
    check("the yes runs out after an hour, and the page says until when", 3500 < left <= 3600 and family(sam)["asks"] == [], left)
    check("a yes that has run out is over", K.level(K.effective(store.limits("quinn"), time.time() + 3700), "workshop") == "ask")
    check("the answer counts once", req("POST", "/frontdoor/service/answer", {"id": qid, "yes": True}, secret=SAM["secret"])[0] == 404)
    levels(sam, workshop="off")
    check("switched off by hand, the yes is gone at once", store.limits("quinn")["until"] == {} and pulled("switched on"), store.limits("quinn"))
    check("... and there is nothing to ask", "asked" not in str(wants()) and family(sam)["asks"] == [])
    levels(sam, workshop="ask"); pulled("grown-up"); wants("rain")
    q = until(lambda: family(sam)["asks"])
    until(lambda: said(SAM).count("Quinn asks for this") >= 2)
    check("no on the Settings page", req("POST", "/frontdoor/api/ask", {"id": q[0]["id"], "yes": False}, cookie=sam)[0] == 200 and until(lambda: "Sam said no" in said(QUINN)) and "asked" in wants()["error"])
    r = until(lambda: family(sam)["asks"]); until(lambda: said(SAM).count("Quinn asks for this") >= 3)
    r = req("POST", "/chat", {"question": "no", "person": "Sam"}, cookie=sam)[1]
    check("no to one's own assistant reaches the child as well", until(lambda: said(QUINN).count("Sam said no") >= 2) and family(sam)["asks"] == [] and store.limits("quinn")["until"] == {}, r)

    # 2.5.1: whoever comes second hears who was first, by voice or in writing as on a phone's button
    robin, H = signed_in(ROBIN), {"port": SAM["port"], "secret": SAM["secret"]}
    msgs = lambda: req("GET", "/api/v1/messages?limit=200", **H)[1]["messages"]      # noqa: E731
    words = lambda m: " ".join(p.get("text") or "" for p in m["parts"])              # noqa: E731
    tap = lambda mid, text: words(req("POST", "/api/v1/messages", {"text": text, "answers": mid}, **H)[1]["reply"])      # noqa: E731

    def asked_again(what):
        had = said(SAM).count("Quinn asks for this")
        wants(what); until(lambda: said(SAM).count("Quinn asks for this") > had)
        return until(lambda: family(sam)["asks"])[0]["id"], [m for m in msgs() if "Quinn asks for this" in words(m)][-1]

    qid, m = asked_again("snow")
    check("the question says until when it can be answered: as long as the child waits", 880 < m["action"]["until"] - time.time() <= 901, m)
    check("the other grown-up answers it on the Settings page", req("POST", "/frontdoor/api/ask", {"id": qid, "yes": False}, cookie=robin)[0] == 200 and until(lambda: "Robin already said no to Quinn" in words(msgs()[-1])), words(msgs()[-1]))
    r = req("POST", "/chat", {"question": "yes", "person": "Sam"}, cookie=sam)[1]
    check("a yes that comes later doesn't go to the brain: it says who was quicker", r.get("answer") == "Robin already said no to Quinn." and store.limits("quinn")["until"] == {}, r)
    check("the same for a button on the phone, however late", tap(m["id"], "yes") == "Robin already said no to Quinn." and tap(m["id"], "no") == "Robin already said no to Quinn.")
    qid, m = asked_again("hail")
    check("something else was said meanwhile: the button still counts", req("POST", "/chat", {"question": "remember that the bin goes out on Monday", "person": "Sam", "keep": True}, cookie=sam)[0] == 200 and "Quinn may, for an hour" in tap(m["id"], "yes")
          and until(lambda: store.limits("quinn")["until"].get("workshop")), said(SAM)[-500:])
    check("... and once", "You already said yes to Quinn" in tap(m["id"], "yes"))
    levels(sam, workshop="off"); pulled("switched on"); levels(sam, workshop="ask"); pulled("grown-up")

    # 2.5.1: a file that comes with a message, through the sign-in
    os.makedirs(os.path.join(SAM["home"], "data", "app"), exist_ok=True)
    open(os.path.join(SAM["home"], "data", "trip.pdf"), "wb").write(b"%PDF-1.7 trip" * 9000)
    fid = secrets.token_urlsafe(24)
    json.dump({fid: {"who": "sam", "path": "trip.pdf", "name": "Reiseplan für Köln.pdf"}}, open(os.path.join(SAM["home"], "data", "app", "files.json"), "w"))

    def fetched(who, at, method="GET"):
        c = http.client.HTTPConnection("127.0.0.1", DOOR, timeout=30)
        c.request(method, "/api/v1/files/" + at, headers={"Host": "jarvis.test.lan", "Accept": "application/json", **({"Cookie": f"{FD.COOKIE}={who}"} if who else {})})
        r = c.getresponse(); out = r.status, r.read(), dict(r.getheaders()); c.close()
        return out
    a, again = fetched(sam, fid), fetched(sam, fid)
    check("a file that came with a message can be saved, twice too", a[0] == again[0] == 200 and a[1] == again[1] == b"%PDF-1.7 trip" * 9000 and a[2]["Content-Type"] == "application/pdf" and a[2]["Content-Length"] == str(len(a[1]))
          and a[2]["Content-Disposition"].startswith("attachment;") and "filename*=UTF-8''Reiseplan%20f%C3%BCr%20K%C3%B6ln.pdf" in a[2]["Content-Disposition"], (a[0], a[2]))
    n, w = fetched(quinn, fid), fetched(sam, "x" * 32)
    check("somebody else hears the same as about a file that isn't there", n[0] == w[0] == 404 and n[1] == w[1] and b"error" in n[1], (n[:2], w[:2]))
    check("and without a sign-in there is nothing", fetched(None, fid)[0] == 401)
    os.remove(os.path.join(SAM["home"], "data", "trip.pdf"))
    check("gone is gone, in the same words", fetched(sam, fid)[:2] == n[:2])
    FD.ASKS.clear(); FD.ASK_LATELY.clear(); FD.tell_copy = lambda *a: None
    store.set_limits("quinn", K.kept({f: "ask" if f in K.CAN_ASK else "off" for f in K.KEYS}), "sam")
    door_cfg, n = FD.load_cfg(fj), 0
    for i in range(30):
        FD.ASKS.clear()
        n += bool(FD.child_asks(door_cfg, store, FD.member(door_cfg, "quinn"), "send", "x")[0].get("ok"))
    check("at most twenty questions an hour", n == 20, n)
    check("a grown-up's copy can't ask, and nobody asks for something that is only on or off", FD.child_asks(door_cfg, store, FD.member(door_cfg, "sam"), "send", "x")[1] == 403 and FD.child_asks(door_cfg, store, FD.member(door_cfg, "quinn"), "transfer", "x")[1] == 403)
finally:
    for p in procs:
        p.terminate()
    if "--keep" not in sys.argv and all(RESULTS):
        shutil.rmtree(WORK, ignore_errors=True)
print(f"\n{sum(RESULTS)}/{len(RESULTS)} passed   (work copy: {WORK})")
sys.exit(0 if all(RESULTS) else 1)
