#!/usr/bin/env python3
"""Section AZ: the code audit of 2.5. One part for each thing that was put right: rooms without a way out, the last press of a key, half answers, what paid brains cost, what a household calls its
brains, servers with other habits, a check that always ends. The servers are played by this file; nothing real is asked.

    python3 tests/test_section_az.py
"""
import json
import os
import re
import socket
import sys
import tempfile
import threading
import time
import types
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

SRC = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORK = tempfile.mkdtemp(prefix="jarvis-az-")
os.environ["JARVIS_DATA"] = os.path.join(WORK, "data")
os.environ.setdefault("OUTBOUND_LOG", os.path.join(WORK, "outbound.log"))
sys.path.insert(0, SRC)
import brainshelf  # noqa: E402
import brainstream  # noqa: E402
import exam_link as exam  # noqa: E402
import guide_link  # noqa: E402
import hands_link as hands  # noqa: E402
import lab_link as lab  # noqa: E402
import languard  # noqa: E402
import missions_link  # noqa: E402
import money  # noqa: E402
import sealed  # noqa: E402
import server  # noqa: E402
import stage_brain  # noqa: E402
import stage_page  # noqa: E402
import standby  # noqa: E402
import tools  # noqa: E402
import workshop_link  # noqa: E402

RESULTS = []
tools.DATA = os.path.join(WORK, "data")
os.makedirs(tools.DATA, exist_ok=True)
languard.ALLOW_CLOUD_MODELS = True                                              # "paid" ones here are played by this file too
brainstream.time = types.SimpleNamespace(**{**vars(time), "sleep": lambda s: time.sleep(min(s, .02))})      # its pauses between tries


def check(name, ok, detail=""):
    RESULTS.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + name + (f"  ({str(detail)[:900]})" if detail and not ok else ""), flush=True)


def until(true, most=10):
    end = time.time() + most
    while time.time() < end:
        if true():
            return True
        time.sleep(.02)
    return False


# ================================================================ servers with habits
class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def whole(self, code, d):
        data = d if isinstance(d, bytes) else json.dumps(d).encode()
        self.send_response(code); self.send_header("Content-Type", "application/json"); self.send_header("Content-Length", str(len(data))); self.end_headers()      # noqa: E702
        self.wfile.write(data)

    def do_GET(self):
        if self.server.garbage:
            self.wfile.write(b"garbage\r\n\r\n"); self.close_connection = True      # noqa: E702
        else:
            self.whole(200, {"data": [{"id": "m"}]})

    def do_POST(self):
        d = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.server.asked.append(d)
        self.server.how(self, d)


class Quiet(ThreadingHTTPServer):
    daemon_threads = True

    def handle_error(self, *a):
        pass


def serve(how):
    s = Quiet(("127.0.0.1", 0), Handler)
    s.how, s.asked, s.garbage, s.url = how, [], False, f"http://127.0.0.1:{s.server_port}/v1"
    threading.Thread(target=s.serve_forever, daemon=True).start()
    return s


def says(text, usage=None, end=True, cut=None):
    """end: does it say when it is done. cut: after so many words the line is gone (a list: one entry for each request)."""
    def how(h, d):
        gone = cut.pop(0) if isinstance(cut, list) and cut else None if isinstance(cut, list) else cut
        if not d.get("stream"):
            return hang_up(h, d) if gone is not None else h.whole(200, {"choices": [{"message": {"content": text}, "finish_reason": "stop"}], **({"usage": usage} if usage else {})})
        h.send_response(200); h.send_header("Content-Type", "text/event-stream"); h.send_header("Transfer-Encoding", "chunked"); h.end_headers()      # noqa: E702

        def piece(x):
            b = f"data: {x if isinstance(x, str) else json.dumps(x)}\n\n".encode()
            h.wfile.write(b"%x\r\n%s\r\n" % (len(b), b))
        for n, w in enumerate(text.split(" ")):
            if gone == n:
                h.wfile.flush(); return hang_up(h, d)      # noqa: E702
            piece({"choices": [{"delta": {"content": w + " "}}]})
        if end:
            piece({"choices": [{"delta": {}, "finish_reason": "stop"}], **({"usage": usage} if usage else {})}); piece("[DONE]")      # noqa: E702
        h.wfile.write(b"0\r\n\r\n")
    return how


def hang_up(h, d):
    h.connection.shutdown(socket.SHUT_RDWR)
    h.close_connection = True


def brain(s, label="The big one", **more):
    return {"label": label, "base_url": s.url, "model": "m", "api_key": "k", "context": 100000, "max_output": 20000, **more}


def house(**brains):
    for x in (standby.DOWN, standby.SEEN, standby.TOLD, standby.PAID_OUT, brainstream.ONLY, exam.LOOKED):
        x.clear()
    brainstream.ENDS.clear(); server.NO_STREAM.clear(); standby.TURN.news = None      # noqa: E702
    cfg = {"brains": brains, "boot_brain": next(iter(brains)), "vision": {"brains": []}}
    standby.CFG["cfg"] = money.CFG["cfg"] = stage_brain.CTX["cfg"] = lab.CTX["cfg"] = exam.CTX["cfg"] = cfg
    money.NOW.update(month="", mine=0.0, others=0.0, limit=None, my_limit=None, asked=0.0, read=False)
    if os.path.isfile(money._file()):
        os.remove(money._file())
    return cfg


class Live:
    dead = False

    def __init__(self):
        self.text = ""

    def feed(self, t):
        self.text += t

    def tool(self):
        pass

    def stop(self):
        self.dead = True


def attempt(fn):
    try:
        return fn()
    except Exception as e:  # noqa: BLE001
        return f"{e.__class__.__name__}: {e}"


HI = [{"role": "user", "content": "Tell me something."}]
LONG = " ".join(f"word{n}" for n in range(30))
spare = serve(says("The spare one here."))
ask = lambda b, **k: attempt(lambda: server.brain_call(b, [dict(m) for m in HI], 100, **k))                 # noqa: E731
stream = lambda b, **k: brainstream.stream(b, {"messages": [dict(m) for m in HI], "max_tokens": 100}, **k)      # noqa: E731

# ================================================================ 1. rooms without a way out
KIT = os.path.join(WORK, "kit.js")
open(KIT, "w").write("var __WORKSHOP_KIT = { THREE: {}, createWorld: Object.assign(() => ({}), { lab: {} }) };")
workshop_link.STAGE_BUNDLE = KIT
room, world = lab.room("LAB.flat((g) => { g.fillRect(0, 0, 9, 9); });"), workshop_link.world_page()
rules = {"the Lab's room": (room, sealed.policy(lab.POLICY, room)), "the Workshop's stage": (world, sealed.policy(workshop_link.STAGE_POLICY, world))}
for name, (page, rule) in rules.items():
    own = rule.split("script-src ")[1].split(";")[0]
    check(f"{name}: only the scripts that stand in the page may run", "'unsafe-inline'" not in own and own.count("'sha256-") == 2 and "connect-src 'none'" in rule and "RTCPeerConnection" in page, rule)
APP = "<!doctype html><html><head><title>x</title></head><body><iframe srcdoc='a'></iframe></body></html>"
g = sealed.guarded(APP)
check("a page that a model wrote: the guard comes before everything in it, behind the doctype", g.startswith("<!doctype html><script>") and "<iframe data-doc" in g and sealed.guarded(APP.encode()) == g.encode())
check("... also when it tries to stand in front of it", all(sealed.guarded(x).index("RTCPeerConnection") < sealed.guarded(x).index("alert") for x in ("<script>alert(1)</script><!doctype html>", "<!--><script>alert(1)</script>--><!doctype html>", "<p onclick=alert(1)>")))


class Out:
    def __init__(self):
        self.head, self.body, self.wfile = {}, b"", self

    def send_response(self, code):
        self.code = code

    def send_header(self, k, v):
        self.head[k] = v

    def write(self, data):
        self.body += data


def app_file(name, text):
    base = missions_link.MISSIONS_DIR
    missions_link.MISSIONS_DIR = os.path.join(WORK, "missions")
    try:
        to = os.path.join(missions_link.MISSIONS_DIR, "abcdef0123", "app")
        os.makedirs(to, exist_ok=True)
        open(os.path.join(to, name), "w").write(text)
        out, end = Out(), BaseHTTPRequestHandler.end_headers
        BaseHTTPRequestHandler.end_headers = lambda self: None
        try:
            missions_link.serve_app(out, f"/mission_app/abcdef0123/{name}")
        finally:
            BaseHTTPRequestHandler.end_headers = end
        return out
    finally:
        missions_link.MISSIONS_DIR = base


o = app_file("index.html", APP)
check("a built app is served with the guard, and its frames only from its own files", o.code == 200 and o.body == sealed.guarded(APP.encode()) and "frame-src 'self'" in o.head["Content-Security-Policy"] and "require-trusted-types-for" in o.head["Content-Security-Policy"]
      and int(o.head["Content-Length"]) == len(o.body), o.head)
app = (o.body.decode(), o.head["Content-Security-Policy"])
o = app_file("a.svg", "<svg xmlns='http://www.w3.org/2000/svg'><script>alert(1)</script></svg>")
check("a drawing of an app runs no scripts, its scripts and styles are as they were", "script-src" not in o.head["Content-Security-Policy"] and "default-src 'none'" in o.head["Content-Security-Policy"] and app_file("a.js", "let srcdoc = 1").body == b"let srcdoc = 1")
check("a rebuilt page too, while it is written and afterwards", "RTCPeerConnection" in stage_page.SHELL and "require-trusted-types-for" in stage_page.SHELL_POLICY and "sealed.guarded(html)" in open(os.path.join(SRC, "workshop_link.py"), encoding="utf-8").read())

try:
    from playwright.sync_api import sync_playwright
    exe = next((x for x in ("/usr/bin/google-chrome", "/usr/bin/chromium", "/usr/bin/google-chrome-stable") if os.path.isfile(x)), None)
    playwright = sync_playwright().start()
    browser = playwright.chromium.launch(args=["--no-sandbox"], **({"executable_path": exe} if exe else {}))
except Exception as e:  # noqa: BLE001
    browser = None
    print(f"      (the rooms were not tried in a browser: {e.__class__.__name__})")
if browser:
    packets = []
    ear = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    ear.bind(("0.0.0.0", 0))

    def listen():
        while True:
            packets.append(ear.recvfrom(2000)[0])
    threading.Thread(target=listen, daemon=True).start()
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(("192.0.2.1", 9)); me = s.getsockname()[0]      # (nothing is sent: only which address this machine has)  # noqa: E702
        except OSError:
            me = "127.0.0.1"
    GO = "const pc = new R({ iceServers: [{ urls: 'stun:%s:%d' }] }); pc.createDataChannel('x'); pc.createOffer().then((o) => pc.setLocalDescription(o));" % (me, ear.getsockname()[1])
    KID = f"<script>{{ const R = RTCPeerConnection; {GO} }}</script>"
    BUILT = '<iframe srcdoc="' + KID.replace("&", "&amp;").replace('"', "&quot;") + '"></iframe>'
    KIDJ, BUILTJ = json.dumps(KID).replace("</", "<\\/"), json.dumps(BUILT).replace("</", "<\\/")
    WAYS = {"directly": f"const R = window.RTCPeerConnection; {GO}", "by its old name": f"const R = window.webkitRTCPeerConnection; {GO}",
            "a frame with a page in it": f"const i = document.createElement('iframe'); i.srcdoc = {KIDJ}; document.body.append(i);", "the same as an attribute": f"const i = document.createElement('iframe'); i.setAttribute('srcdoc', {KIDJ}); document.body.append(i);",
            "as HTML": f"const i = document.createElement('div'); i.innerHTML = {BUILTJ}; document.body.append(i);", "a javascript: frame": f"const i = document.createElement('iframe'); i.src = {json.dumps('javascript:const R=RTCPeerConnection;' + GO)}; document.body.append(i);",
            "a frame made of a blob": f"const i = document.createElement('iframe'); i.src = URL.createObjectURL(new Blob([{KIDJ}], {{ type: 'text/html' }})); document.body.append(i);",
            "a policy of its own": f"const p = trustedTypes.createPolicy('mine', {{ createHTML: (s) => s }}), i = document.createElement('iframe'); i.srcdoc = p.createHTML({KIDJ}); document.body.append(i);",
            "written in two pieces": f"document.write({json.dumps(BUILT[:11])}); document.write({json.dumps(BUILT[11:]).replace('</', '<' + chr(92) + '/')});"}
    ALL = "".join(f"try {{ (() => {{ {js} }})(); }} catch {{ }}\n" for js in WAYS.values())
    BARE = "<!doctype html><body><script>onload = () => {" + ALL.replace("document.write", "void ") + "}</script>"
    pages = {"control": (BARE, "sandbox allow-scripts"), "the Lab's room": (lambda p: (p, sealed.policy(lab.POLICY, p)))(lab.room(ALL)), "the Workshop's stage": rules["the Workshop's stage"],
             "a rebuilt page": (stage_page.SHELL, stage_page.SHELL_POLICY), "a built app": (sealed.guarded("<!doctype html><body><script>" + ALL + "</script>"), app[1])}
    for name, (page, rule) in pages.items():
        packets.clear()
        ctx = browser.new_context(); pg = ctx.new_page()      # noqa: E702
        desk = "<!doctype html><body><iframe id=f sandbox='allow-scripts allow-pointer-lock' src='/room'></iframe>"
        pg.route("**/*", lambda r, *, page=page, rule=rule: r.fulfill(content_type="text/html", body=page, headers={"Content-Security-Policy": rule}) if r.request.url.endswith("/room") else r.fulfill(content_type="text/html", body=desk, headers={"Content-Security-Policy": "default-src 'self'; style-src 'unsafe-inline'"}))
        pg.goto("http://hub.test/"); pg.wait_for_timeout(250)      # noqa: E702
        frame = next(f for f in pg.frames if f.url.endswith("/room"))
        if name == "the Workshop's stage":
            frame.evaluate("(js) => { for (const one of js) try { (0, eval)('(() => {' + one + '})()'); } catch { /* as it should be */ } }", [w for w in WAYS.values() if "document.write" not in w])
        if name == "a rebuilt page":
            pg.evaluate("(html) => document.getElementById('f').contentWindow.postMessage({ type: 'fable-cmd', cmd: 'chunk', html, done: true }, '*')", "<!doctype html><body><script>" + ALL + "</script>" + BUILT)
        pg.wait_for_timeout(1100)
        if name == "control":
            if not packets:                                  # no way out for anybody here: then the rest would prove nothing
                print("      (a page without any rule sends nothing on this machine either: the ways out were not tried)")
                break
            check("without the rules such a page does send packets", True)
        else:
            check(f"{name} sends nothing, whichever of the {len(WAYS)} ways it tries", not packets, packets[:2])
        ctx.close()
    pg = browser.new_page()
    pg.route("**/*", lambda r: r.fulfill(content_type="text/html", body=sealed.guarded("<!doctype html><title>t</title><body><p id=a></p><script>a.innerHTML = '<b>bold</b>'; const lib = trustedTypes.createPolicy('lit', { createHTML: (s) => s }); a.append(document.createElement('i'));"
                                                                                        "a.lastChild.innerHTML = lib.createHTML('<u>lib</u>'); document.title = eval('1 + 1') + new Function('return a.innerHTML')() + document.compatMode;</script>"), headers={"Content-Security-Policy": app[1]}))
    pg.goto("http://hub.test/")
    check("an ordinary app works as before: HTML from a script, a library with a policy of its own, eval, and it is drawn by the modern rules", pg.title() == "2<b>bold</b><i><u>lib</u></i>CSS1Compat", pg.title())
    browser.close()
    playwright.stop()

# ================================================================ 2. the last press
STOPS = [("I will press ctrl+enter to send the email", "key", "ctrl+enter"), ("Press Cmd+Enter to send it", "key", "cmd enter"), ("Now I send the message", "key", "Return"), ("I press shift+enter to publish", "key", "shift+enter"), ("I use ctrl-enter to place the order", "key", "ctrl-enter"),
         ("I send the mail with its shortcut", "key", "cmd+shift+d"), ("I type the answer and send the message", "type", "See you at five\n")]
GOES = [("I select the text before I send it", "key", "ctrl+a"), ("I paste the address, then I can send it", "key", "cmd v"), ("I open the page", "key", "enter"), ("I start a new line in the text", "key", "shift+enter"), ("I type the message that I send later", "type", "See you\nat five"), ("I go to the next field before sending", "key", "tab")]
check("Enter with other keys, a shortcut and a typed line end are a last press too", all(hands.is_final_step(t, {"action": k, "text": x}) == "final" for t, k, x in STOPS), [(t, x) for t, k, x in STOPS if hands.is_final_step(t, {"action": k, "text": x}) != "final"])
check("writing and moving about are none", not any(hands.is_final_step(t, {"action": k, "text": x}) for t, k, x in GOES), [(t, x) for t, k, x in GOES if hands.is_final_step(t, {"action": k, "text": x})])

# ================================================================ 3. half an answer is none
s = serve(says(LONG, cut=[None, 7, 7, 7, 7]))
b = brain(s)
house(a=b, s=brain(spare, "The spare", model="s"))
check("a whole answer is a whole answer", ask(b, live=Live())[0] == LONG)
check("talk: a line that ends in the middle is asked again, and then somebody else answers", ask(b, live=Live())[0] == "The spare one here.")
s.how = says(LONG, cut=[None, 7])
house(a=b)
stream(b)
r = stream(b)
check("without a second brain it is asked once more itself", r["text"].strip() == LONG and not r["error"] and len(s.asked) >= 4, r)
s.how = says(LONG, cut=[None, 7, 7])
house(a=b, s=brain(spare, "The spare", model="s"))
heard = []
stream(b)
r = stream(b, on_text=heard.append)
check("who listens and can't begin anew hears that it broke off", r["error"] == brainstream.CUT and r["text"].strip() == "word0 word1 word2 word3 word4 word5 word6" and len(r["text"]) == len("".join(heard)), r)
heard.clear()
r = stream(b, on_text=heard.append, on_again=heard.clear)
check("who can gets one whole answer, without the first piece", r["text"].strip() == LONG and "".join(heard).strip() == LONG and not r["error"], (r, heard[:3]))
s.how = says(LONG, cut=7)
r = stream(b, on_text=heard.append, on_again=heard.clear)
check("... from the other one when it goes on breaking off", r.get("stood_in") == "s" and "".join(heard).strip() == "The spare one here.", (r, heard[:3]))
s.how = says(LONG, end=False)
house(a=b)
n = len(s.asked)
r = [stream(b), stream(b, on_text=heard.append)]
check("a server that never says when it is done is believed", all(x["text"].strip() == LONG and not x["error"] for x in r) and [ask(b, live=Live())[0], ask(b, live=Live())[0]] == [LONG, LONG], r)
n = len(s.asked)
stream(b)
check("... and from then on it isn't asked everything twice", len(s.asked) == n + 1 and brainstream.habit(b) in brainstream.SILENT, len(s.asked) - n)

# ================================================================ 4., 7., 24. who takes the question and doesn't answer
s = serve(hang_up)
b = brain(s)
house(a=b, s=brain(spare, "The spare", model="s"))
check("a server that hangs up: another one steps in, also where nothing is streamed", ask(b)[0] == "The spare one here." and standby.note("Sam").endswith("is standing in."), ask(b))
house(a=b)
check("nobody else: it says so in words", "hung up without an answer" in ask(b), ask(b))
for what, data in (("a web page", b"<html>Sign in</html>"), ("a list", []), ("something else", {"detail": "x"}), ("nothing", b"")):
    s.how = lambda h, d, data=data: h.whole(200, data)
    house(a=b)
    said = [ask(b), ask(b, live=Live()), stream(b)["error"]]
    check(f"a server that answers with {what}: a sentence, no riddle", all(any(w in str(x) for w in ("no answer", "stopped in the middle")) and "line 1" not in str(x) for x in said), said)
s.how = lambda h, d: h.whole(200, {"error": {"message": "The model is asleep."}})
house(a=b)
said = [ask(b), ask(b, live=Live()), stream(b)["error"]]
check("what the server itself says is wrong is passed on", all("The model is asleep." in str(x) for x in said), said)
s.how = lambda h, d: h.whole(200, b"<html>Sign in</html>")
house(a=b, s=brain(spare, "The spare", model="s"))
check("a web page instead of an answer: another one steps in", ask(b)[0] == "The spare one here." and stream(b)["text"].strip() == "The spare one here.")
s.how = lambda h, d: h.whole(200, {"choices": [{"message": {"content": ""}, "finish_reason": "stop"}]})
house(a=b)
check("an empty answer is still an answer", ask(b)[0] == "" and not stream(b)["error"], (ask(b), stream(b)))

# ================================================================ 6. servers that want it otherwise
def modern(h, d):
    if "max_tokens" in d:
        return h.whole(400, {"error": {"message": "Unsupported parameter: 'max_tokens' is not supported with this model. Use 'max_completion_tokens' instead."}})
    if d.get("temperature", 1) != 1:
        return h.whole(400, {"error": {"message": "Unsupported value: 'temperature' does not support 0.2 with this model. Only the default (1) value is supported."}})
    return says("Fine.")(h, d)


s = serve(modern)
b = brain(s)
for name, way in (("talk", lambda: ask(b)[0]), ("talk that is shown while it is written", lambda: ask(b, live=Live())[0]), ("the makers", lambda: stream(b)["text"].strip()),
                  ("a temperature", lambda: brainstream.stream(b, {"messages": HI, "max_tokens": 90, "temperature": .2})["text"].strip()), ("the check of a brain", lambda: exam.Exam("a", b).call("Hello?")[1])):
    house(a=b)
    got = attempt(way)
    check(f"a server that wants max_completion_tokens: {name}", got == "Fine." and s.asked[-1].get("max_completion_tokens"), (got, s.asked[-1]))
n = len(s.asked)
ask(b)
check("it is remembered, not tried again each time", len(s.asked) == n + 1)
check("too large a number is another matter", not brainstream.learn(brain(spare), 400, "max_tokens is too large: 32000. This model supports at most 16384 completion tokens") and not brainstream.learn(brain(spare), 500, "max_tokens is not supported"))

# ================================================================ 4., 18.-22. money
s = serve(says(LONG))
b = brain(s, where="cloud", price=[4, 20])
house(a=b)
ask(b); one = money.NOW["mine"]; ask(b, live=Live()); stream(b)      # noqa: E702
check("a paid service that doesn't report its tokens is counted by the length", one > 0 and money.NOW["mine"] > 2.5 * one, (one, money.NOW["mine"]))
check("one that does is counted by what it says", money.counted({"prompt_tokens": 5, "completion_tokens": 7}, 9000, "x" * 900) == {"prompt_tokens": 5, "completion_tokens": 7})
check("a thousand is a thousand", [money.amount(x) for x in ("1,000", "$1,250", "1,000.50", "1.000,50", "7,50", "0,500", "20")] == [1000, 1250, 1000.5, 1000.5, 7.5, .5, 20], [money.amount(x) for x in ("1,000", "$1,250", "1,000.50", "1.000,50", "7,50", "0,500", "20")])

DOOR = {"limit": 20.0, "my_limit": 5.0, "mine": 0.0, "others": 1.0}
door = serve(lambda h, d: h.whole(200, DOOR))
cfg = house(a=b)
cfg["server"] = {"door_secret": "s" * 20, "front_port": door.server_port}
money.sync(True)
cfg["server"]["front_port"] = 9                                          # nobody there
money.NOW.update(limit=None, my_limit=None, mine=0.0, read=False, asked=0.0, month="")
money.boot(cfg)
money.add(b, {"input_tokens": 0, "output_tokens": 300000})
check("after a restart the last known limits count until the sign-in answers", money.over().startswith("Your limit"), money.NOW)
check("and it is asked again soon", money.sync(True) is False and time.time() - money.NOW["asked"] > money.FRESH - 10, money.NOW)
os.remove(money._file())
DOOR["mine"] = 6.0
cfg["server"]["front_port"] = door.server_port
money.NOW.update(limit=None, my_limit=None, mine=0.0, read=False, asked=0.0, month="")
check("what was spent is known again when this copy's own note was lost", money.sync(True) and money.NOW["mine"] == 6.0 and money.over().startswith("Your limit"), money.NOW)
DOOR.update(limit=None, my_limit=None)
check("a limit that is taken away is gone", money.sync(True) and money.over() == "" and json.load(open(money._file()))["limit"] is None)

s = serve(lambda h, d: h.whole(503, {"error": "off"}))
b = brain(s, "The paid one", where="cloud")
house(a=b, s=brain(spare, "The spare", model="s"))
said = []
for how in (None, None, says("Back."), lambda h, d: h.whole(503, {"error": "off"})):
    s.how = how or s.how
    ask(b)
    said.append(bool(standby.note("Sam")))
    time.sleep(.01)
check("a paid brain that is off is mentioned once in each outage", said == [True, False, False, True], said)

# ================================================================ 5. what a household calls its brains
SHELF = {"network": {"label": "Llama 70B", "model": "llama-70b", "base_url": "http://192.168.1.5/v1"}, "second": {"label": "Mistral", "model": "mistral-small", "base_url": "http://192.168.1.6/v1"}, "local": {"label": "Phi", "model": "phi-4", "base_url": "http://192.168.1.7/v1"}}
C = {"brains": SHELF, "boot_brain": "network"}
wrong = {w: guide_link.resolve(C, w) for w in ("switch to qwen", "use deepseek", "claude", "gemma four", "the local deepseek", "phi five")}
check("a model that isn't there is not another one", all(n is None and why for n, why in wrong.values()) and not any(server.brain_alias(C, n) for n in ("qwen", "deepseek", "claude", "mac")), wrong)
right = {w: guide_link.resolve(C, w)[0] for w in ("switch to llama", "mistral", "the phi brain", "the second one", "the servers", "llama 70b", "phi four")}
check("one that is there is found by its name, its label or its model", right == {"switch to llama": "network", "mistral": "second", "the phi brain": "local", "the second one": "second", "the servers": "network", "llama 70b": "network", "phi four": "local"}, right)
check("the household's own nicknames still come first", guide_link.resolve({**C, "brain_aliases": {"deepseek": "second"}}, "deepseek")[0] == "second")
template = json.load(open(os.path.join(SRC, "deploy", "config.hub.json"), encoding="utf-8"))
check("the template has no nickname that names a model", set(template["brain_aliases"]) == {"mac", "macstudio"} and all(guide_link.resolve(template, w)[0] == n for w, n in (("gemma 4", "gemma4"), ("claude", "claude"), ("fable", "fable"), ("qwen", "second"))),
      {w: guide_link.resolve(template, w) for w in ("gemma 4", "claude", "fable", "qwen")})

# ================================================================ 8. a check that always ends
s = serve(says("Yes. " + "tea " * 200))
b = brain(s)
house(a=b)
standby.SEEN[standby.at(b)] = time.time() + 99
s.garbage = True
e, why = exam.start("a", wanted=["speed"])
check("a server that talks nonsense at the end: the check ends, and the result is there", until(lambda: e.done) and not e.error and e.report()["jobs"].get("speed"), (why, e.error))
keep = exam.keep
exam.keep = lambda r: (_ for _ in ()).throw(OSError(28, "No space left on device"))
e, why = exam.start("a", wanted=["speed"])
check("a full disk: it ends and says so", until(lambda: e.done) and "couldn't be saved" in e.error, (why, e.error))
exam.keep = keep
check("and the next one can begin", exam.start("a", wanted=["speed"])[0] is not None)
until(lambda: exam.NOW["exam"].done)

# ================================================================ 9. a key goes only where it can be used
shelf = {"home": {"base_url": "http://192.168.1.5/v1", "model": "x"}, "out": {"base_url": "https://203.0.113.5/v1", "model": "y", "api_key": "sk-secret", "spare": "all"}, "near": {"base_url": "http://192.168.1.6/v1", "model": "z", "spare": "all"}}
p = brainshelf.member_payload(shelf, {"default": "home", "brains": ["home"]}, "child", "home")
check("a child's copy gets the brain at home that may step in, and never the key of a paid one", list(p["spare"]) == ["near"] and "sk-secret" not in json.dumps(p), p)

# ================================================================ 10. a weak screen model
asked = []
blind = lambda h, messages, max_tokens=700: asked.append(1) or "Thought: x\nAction: click(start_box='(3,3)')"      # noqa: E731
said = []
hands.KNOWN.clear()
h = [hands.get_to_know(dict(hands.DEFAULTS, model="weak"), blind, said.append) for _ in range(3)]
check("it is examined once, and each time one hears that it will often miss", len(asked) == 24 and sum("will often miss" in x for x in said) == 3 and h[2]["coords"] == "absolute", (len(asked), said))
hands.KNOWN.clear()
key = next(iter(d := json.load(open(os.path.join(tools.DATA, "hands-models.json")))))
d[key]["at"] -= hands.WEAK_AGAIN + 9
json.dump(d, open(os.path.join(tools.DATA, "hands-models.json"), "w"))
hands.get_to_know(dict(hands.DEFAULTS, model="weak"), blind)
check("after a week it gets another chance", len(asked) == 48, len(asked))

# ================================================================ 11. no words about one house
OURS = re.compile(r"on the Mac Studio|OFFICE-MAC|\babout (?:9|nine|33) min", re.I)
found = []
for f in ("computers_link.py", "compat_link.py", "config_needs.py", "film_link.py"):
    for n, line in enumerate(open(os.path.join(SRC, f), encoding="utf-8"), 1):
        if OURS.search(line) and not line.lstrip().startswith("#") and '"' in line:
            found.append(f"{f}:{n} {line.strip()[:120]}")
check("what is said and shown fits every household", not found, found)

# ================================================================ 12. the film of a face
faces = open(os.path.join(SRC, "viewer", "v8", "faces.js"), encoding="utf-8").read()
check("it is fetched as a whole file, which a browser keeps", ".mp4`).then" in faces and "src: `/faces/${f.id}.mp4`" not in faces)

# ================================================================ 17. "stop" was meant for that one
CODE = "#title T\n#say S.\n#code\n" + "\n".join(f"const a{n} = %d;" % n for n in range(20)).replace("a0 = 0", "a0 = %s") + "\n#end\n"
count = iter(range(1, 99))
s = serve(lambda h, d: says(CODE % next(count))(h, d))
b = brain(s, making_effort="low")
house(a=b)


def simulation():
    x = lab.Sim(q="x", code="const old = 1;\n" * 9, title="T")
    x.brain, x.model = "a", "m"
    lab.remember(x)
    x.save()
    return x


class Page:
    def _json(self, d, code=200):
        self.said = d


post = lambda x, what: lab._post(Page(), ["sim", x.id, what], {"person": None})      # noqa: E731
x = simulation()
post(x, "stop")
x.fix("it is broken", 1)
check("a repair after a stop is kept", until(lambda: x.status == "live" and x.v > 1) and "const a1" in x.code, x.code[:80])
x = simulation()
slow = threading.Event()
s.how = lambda h, d: (slow.wait(5), says(CODE % 77)(h, d))
x.harder([], "")
post(x, "stop")
slow.set()
check("a stop while it thinks still stops that", until(lambda: x.look == "done") and "const old" in x.code)
s.how = lambda h, d: says(CODE % 88)(h, d)
check("... and \"think harder\" works again afterwards", x.harder([], "") and until(lambda: x.look == "done") and "a0 = 88" in x.code, x.code[:80])

print(f"\n{sum(RESULTS)}/{len(RESULTS)} passed")
sys.stdout.flush()
os._exit(0 if all(RESULTS) else 1)
