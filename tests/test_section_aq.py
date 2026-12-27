#!/usr/bin/env python3
"""Self-test AQ: orders from a phone call, in the phone apps (2.3.0). The real conversation, tools and call report, with a stand-in brain, a stand-in for the
notifications and no telephone.

  * an order given without the phone code arrives as a message with Yes and No, and as a notification, with and without Telegram
  * the buttons work as long as the order waits; one yes does it once; an older question's buttons are dead
  * another question that is waiting is never answered by them; Siri and the widget can't say yes
  * what was done arrives as well; the same for a booking that may go on the calendar; and what a new hub's users and folders are called

    python3 tests/test_section_aq.py
"""
import http.server
import json
import os
import shutil
import re
import sys
import tempfile
import threading
import time

SRC = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORK = tempfile.mkdtemp(prefix="hearth-aq-")
RESULTS = []


def check(name, ok, detail=""):
    RESULTS.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + name + (f"  ({str(detail)[:700]})" if detail and not ok else ""))


for f in os.listdir(SRC):
    p = os.path.join(SRC, f)
    if f.endswith(".py") or f == "VERSION":
        shutil.copy(p, WORK)
for d in ("bays", "viewer", "workshop"):
    if os.path.isdir(os.path.join(SRC, d)):
        shutil.copytree(os.path.join(SRC, d), os.path.join(WORK, d), ignore=shutil.ignore_patterns("vendor", "*.mp4", "*.webm"))
os.makedirs(os.path.join(WORK, "notes", "people")); os.makedirs(os.path.join(WORK, "data"))
open(os.path.join(WORK, "notes", "people", "Dana.md"), "w").write("# Dana\n\nDana runs the garden centre.\n")
SCRIPT, SEEN = [], []


class Brain(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_POST(self):
        SEEN.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
        b = json.dumps({"choices": [{"message": SCRIPT.pop(0) if SCRIPT else {"content": "Quite so, sir."}, "finish_reason": "stop"}]}).encode()
        self.send_response(200); self.send_header("Content-Type", "application/json"); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)


brain = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Brain)
threading.Thread(target=brain.serve_forever, daemon=True).start()
cfg = json.load(open(os.path.join(SRC, "deploy", "config.hub.json")))
cfg.pop("database", None)
cfg.update(brains={"network": {"base_url": f"http://127.0.0.1:{brain.server_address[1]}/v1", "model": "m", "api_key": "k", "stream": False}}, boot_brain="network",
           profiles={"network": {"label": "n"}}, reflex={}, people=["Alex"], vision={}, network={"models_lan_only": True}, home_assistant={}, google={})
cfg["web"]["searxng_url"] = ""
json.dump(cfg, open(os.path.join(WORK, "config.json"), "w"))
os.chdir(WORK); sys.path.insert(0, WORK)
import server as S  # noqa: E402
import app_link as APP  # noqa: E402
import call_host  # noqa: E402
import call_report as CR  # noqa: E402
import bay_adapter  # noqa: E402
import phone_code  # noqa: E402
import tools  # noqa: E402

cfg = S.load_config()
S.rebuild_index()
APP.STATE["cfg"] = cfg
bay_adapter.STATE["cfg"] = cfg
PUSHED, TOLD, DID, CARDS = [], [], [], []
APP.push_ready = lambda cfg_, person=None: True
APP.push = lambda cfg_, person, body, title="Jarvis", message=None, category=None, only=None: (PUSHED.append({"who": person, "body": body, "title": title, "id": (message or {}).get("id"), "category": category}), 1)[1]
GATE = threading.Event(); GATE.set()


def job(prompt):
    GATE.wait(5)
    DID.append(prompt)
    return {"answer": "The garden is watered."}, None


TELEGRAM = [None]
call_host.HOST.update({"cfg": cfg, "tool_task": job, "ask": lambda m, s, most: ("Done, sir. The garden is watered.", None), "raise_card": lambda *a, **k: CARDS.append(a),
                       "tell_phone": lambda t: TELEGRAM[0](t) if TELEGRAM[0] else False, "tell_app": bay_adapter.tell_app, "log": lambda k, t: None})
bay_adapter._register_booking(type("C", (), {"call_report": CR}))


def until(what, secs=6):
    end = time.time() + secs
    while time.time() < end and not what():
        time.sleep(.01)
    return bool(what())


def held(wish="water the garden", **call):
    """A call on which that was ordered, without the phone code. -> the message in the app"""
    PUSHED.clear(); TOLD.clear(); DID.clear()
    CR.hold(dict({"person": "Alex"}, **call), [wish], lambda: CR.carry_out([wish], "x", "today", "Alex"))
    return APP.history("Alex")["messages"][-1]


def tap(text, mid, cid=None):
    _, r, again = APP.turn(cfg, "Alex", dict({"text": text, "answers": mid}, **({"client_id": cid} if cid else {})))
    return " ".join(p["text"] for p in r["parts"])


def later(minutes):
    """So much time goes by."""
    for q in (CR.HELD, CR.OFFER):
        if q:
            q["ts"] -= minutes * 60
    for p in tools.PENDING.values():
        p["t"] -= minutes * 60
    for m in APP._log("Alex")["msgs"]:
        m["created"] -= minutes * 60


words = lambda m: " ".join(p.get("text", "") for p in m["parts"])          # noqa: E731
try:
    for name, telegram in (("without Telegram", None), ("with Telegram", lambda t: TOLD.append(t) or True)):
        TELEGRAM[0] = telegram
        m = held()
        check(f"an order without the code is a message with Yes and No in the apps, {name}", m["action"] == {"type": "confirm", "summary": "water the garden"} and "water the garden" in words(m) and "Shall I?" in words(m) and m["source"] == "call", m)
        check("... and one notification with the two buttons, by the name old apps know", len(PUSHED) == 1 and PUSHED[0]["category"] == "JARVIS_CONFIRM" and PUSHED[0]["id"] == m["id"], PUSHED)
        check("... and Telegram gets it too, if it is there", len(TOLD) == (1 if telegram else 0), TOLD)
    n = len(APP.history("Alex")["messages"])
    a = tap("Yes", m["id"])
    check("a yes does it", until(lambda: len(DID) == 1) and "on it" in a, (a, DID))
    check("... what was done arrives as a message without buttons, and as a notification", until(lambda: len(PUSHED) == 2) and "garden is watered" in PUSHED[1]["body"] and PUSHED[1]["category"] is None
          and any("garden is watered" in words(x) and not x.get("action") and x["source"] == "call" for x in APP.history("Alex")["messages"][-2:]), PUSHED)
    a = tap("Yes", m["id"]); time.sleep(.1)
    check("a second yes does nothing, and says so", len(DID) == 1 and "isn't waiting" in a, (a, DID))
    m = held(); a = tap("No", m["id"])
    check("a no drops it, and the buttons are dead", not CR.held() and not DID and "isn't waiting" in tap("Yes", m["id"]) and not DID, a)

    m = held(); later(6)
    a = tap("Yes", m["id"])
    check("six minutes later it still works", until(lambda: len(DID) == 1), a)
    m = held(); later(6)
    APP.turn(cfg, "Alex", {"text": "what is the weather like"}); APP.post(cfg, "Alex", "The dryer has finished.")
    a = tap("Yes", m["id"])
    check("... also when something else was said since", until(lambda: len(DID) == 1), a)
    m = held(); later(6); tap("No", m["id"])
    check("... and a no after six minutes drops it", not CR.held() and not DID)
    m = held(); later(23 * 60)
    tap("Yes", m["id"])
    check("... and after 23 hours it works", until(lambda: len(DID) == 1))
    m = held(); later(25 * 60)
    check("after a day it is over", "isn't waiting" in tap("Yes", m["id"]) and not DID)

    m1 = held("water the garden"); m2 = held("open the garage")
    a = tap("Yes", m1["id"]); time.sleep(.1)
    check("a newer order makes the older one's buttons dead: a yes to the first never does the second", "isn't waiting" in a and not DID and CR.held(), (a, DID))
    check("... and the newer one has buttons of its own", m2.get("action", {}).get("summary") == "open the garage" and tools.pending_for("Alex")["summary"].endswith("open the garage"), m2)
    tap("Yes", m2["id"])
    check("... which do the newer one, once", until(lambda: len(DID) == 1) and "open the garage" in DID[0], DID)

    tools.register("aq_text", "x", {}, "send", lambda c, p, a: DID.append("text sent") or {"ok": True, "say": "Sent."}, summary=lambda a: "text Riley")
    tools.run(cfg, "Alex", "aq_text", {})
    m = held()
    check("another question is waiting: the message has no buttons and says how to ask for it", not m.get("action") and PUSHED[0]["category"] is None and "do what I asked on the phone" in words(m), m)
    APP.turn(cfg, "Alex", {"text": "yes"}); time.sleep(.1)
    check("... a yes answers the other question only", DID == ["text sent"] and CR.held(), DID)
    m = held(); later(6); tools.run(cfg, "Alex", "aq_text", {})
    a = tap("Yes", m["id"]); time.sleep(.1)
    check("another question asked since is not replaced or answered: it says so, and both still wait", "Something else is waiting" in a and not DID and CR.held() and tools.pending_for("Alex")["name"] == "aq_text", (a, DID))
    tools.forget_pending("Alex")
    tap("Yes", m["id"])
    check("... and once that is settled the same button works", until(lambda: len(DID) == 1))

    for minutes in (0, 6):
        m = held(); later(minutes)
        for cid in ("ios-siri-00000001", "ios-widget-0000001"):
            a = tap("Yes", m["id"], f"{cid}-{minutes}"); time.sleep(.05)
            check(f"a yes from {cid[4:cid.index('-', 4)]} is refused after {minutes} minutes, and the order still waits", "from the app itself" in a and not DID and CR.held(), (a, DID))
        tap("Yes", m["id"])
        check("... and the app's own yes works after that", until(lambda: len(DID) == 1))
    m = held()
    a, b = tap("Yes", m["id"], "tap-00000001"), tap("Yes", m["id"], "tap-00000001")
    check("the same tap sent twice (a phone on a bad line) runs it once and gets the same answer", until(lambda: DID) and (time.sleep(.1), len(DID))[1] == 1 and a == b, (a, b, DID))
    for old in (0, 6):
        m = held(); later(old)
        many = [threading.Thread(target=tap, args=("Yes", m["id"], f"many-{old}-{i:06d}")) for i in range(12)]
        [t.start() for t in many]; [t.join() for t in many]; time.sleep(.2)
        check(f"twelve taps at the same moment run it once, after {old} minutes", len(DID) == 1, DID)

    # ---- the phone code is in none of it
    cfg["telephony"] = dict(cfg.get("telephony") or {}, pin="4321")
    m = held("water the garden, my code is 4 3 2 1, and call 212 555 4321")
    everything = json.dumps([m, PUSHED, TOLD, [str(c) for c in CARDS[-1:]]], ensure_ascii=False)
    check("a phone code that was said in the middle of an order is not in the message, a telephone number is", "4 3 2 1" not in everything and "4321" in everything and everything.count("4321") == everything.count("212 555 4321"), everything[:500])
    fam = {"server": {"door_secret": "x" * 20}}
    check("... in a family, where only its shape is known, the same", phone_code.hide(fam, "it is 582913, call +15552582913 or 582-913 at 7") == "it is …, call +15552582913 or … at 7", phone_code.hide(fam, "it is 582913, call +15552582913 or 582-913 at 7"))
    CR.HELD.clear(); tools.PENDING.clear()

    # ---- what was decided during the briefing
    class Memory:
        def close_loop(self, x): return DID.append("closed " + x) or True
        def extract_and_file(self, *a): DID.append("noted")
        def parse_decisions(self, heard): return {"close_loops": ["the invoice"]}
    PUSHED.clear(); DID.clear()
    CR.decisions({"person": "Alex", "kind": "brief"}, Memory(), "User: the invoice is done")
    m = APP.history("Alex")["messages"][-1]
    check("what is decided during the briefing waits in the same way", m["action"]["summary"] == "tick off “the invoice”" and not DID, m)
    tap("Yes", m["id"])
    check("... and its result arrives", until(lambda: len(PUSHED) == 2) and "“the invoice” is done" in PUSHED[1]["body"], PUSHED)

    # ---- "Shall I put it on your calendar?"
    class Google:
        added = []
        def connected(self): return True
        def execute(self, name, a): time.sleep(.05); self.added.append(a["text"]); return {"title": a["text"]}, False
    call_host.HOST["google"] = G = Google()
    def booked():
        PUSHED.clear(); G.added.clear()
        CR.finished({"id": f"b{time.time()}", "kind": "booking", "callee": "Luigi's", "number": "+12125551234", "task": "book a table", "fields": {"party_or_service": "a table for four", "datetime": "tonight at 8"}, "transcript": "", "person": "Alex"},
                    ("Luigi's has you down for tonight at 8, sir.", "booked"))
        until(lambda: PUSHED); return APP.history("Alex")["messages"][-1]
    m = booked()
    check("a booking asks about the calendar in the apps too, with the buttons", m.get("action") and "Shall I put it on your calendar?" in words(m) and [p["category"] for p in PUSHED] == ["JARVIS_CONFIRM"], (m, PUSHED))
    later(60)
    CR.OFFER.clear(); CR.wake_offer()
    a = tap("Yes", m["id"])
    check("... which work an hour later, and after a restart of the hub", G.added == ["a table for four at Luigi's, tonight at 8"], (a, G.added))
    m = booked(); later(6)
    many = [threading.Thread(target=tap, args=("Yes", m["id"], f"book-{i:06d}")) for i in range(8)]
    [t.start() for t in many]; [t.join() for t in many]
    check("eight taps put it there once", len(G.added) == 1, G.added)
    TELEGRAM[0] = None
    call_host.HOST["tell_app"] = None
    CR.hold({"person": "Alex"}, ["x"], lambda: None)
    check("without the apps' part the order still waits", CR.held())

    # ---- 2.3.0: what the users, folders and services are called
    import hub_names as N
    f = os.path.join(WORK, "names")
    got = [N.base(f)]
    for text in ("hearth\n", "jarvis\n", "hearth; rm\n", ""):
        open(f, "w").write(text); got.append(N.base(f))
    check("only a hub whose file says so has the new names; every other keeps the old ones", got == ["jarvis", "hearth", "jarvis", "jarvis", "jarvis"], got)
    import subprocess
    probe = ("import sys; sys.path[:0]=[sys.argv[1], sys.argv[1] + '/deploy']\nimport family_setup as F, setup_update as U, backup as K, self_update as X, family_change as C, frontdoor as D\n"
             "import json; print(json.dumps([F.FAMILY_DIR, F.DOOR_USER, F.RECORD, F.CHANGE, F.STATE_DIR, F.FAMDB, K.RECORD, K.FAMILY_DIR, K.HOME_BASE, K.services(['riley']), X.CONF, C.CONF, D.CONFIG_PATH, U.paths('')['conf'], U.paths('')['state'], U.PATH_UNIT, F.CHANGE_PATH]))")
    out = {}
    for base in ("jarvis", "hearth"):
        open(f, "w").write(base)
        out[base] = subprocess.run([sys.executable, "-c", probe, SRC], capture_output=True, text=True, env=dict(os.environ, HEARTH_NAMES=f, JARVIS_FAMILY="")).stdout
    check("every script of root's goes by that one file", out["jarvis"].count("jarvis") > 20 and "jarvis" not in out["hearth"].replace("Jarvis", "") and out["hearth"].count("/opt/hearth-family") >= 2, out)
    inst = open(os.path.join(SRC, "deploy", "install.sh")).read()
    at = inst.index("NAMES=/etc/hearth/names"); part = inst[at:inst.index('FAMILY_JSON="/opt/$B-family/family.json"')]
    check("the installer writes it only where no hub was ever installed", "$PREFIX/config.json" in part and "knowledge-galaxy.service" in part and "/opt/jarvis-family" in part and "/etc/jarvis-update.conf" in part and part.count("> \"$NAMES\"") == 1, part)
finally:
    os.chdir("/"); shutil.rmtree(WORK, ignore_errors=True)
print(f"\n{sum(RESULTS)} of {len(RESULTS)} checks passed")
sys.exit(0 if all(RESULTS) else 1)
