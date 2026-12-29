#!/usr/bin/env python3
"""Section G, offline: remote screen takeover. A real agent (fake screen and input layer) on 127.0.0.1, a stand-in for
Jarvis's HTTP side (computers_link.handle), and a fake UI-TARS server. Temp data only; nothing leaves this machine.

    python3 tests/test_section_g.py
"""
import base64
import io
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
import zipfile
import zlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
RESULTS = []


def check(name, ok, detail=""):
    RESULTS.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + name + (f"  ({str(detail)[:220]})" if detail and not ok else ""))


import tools  # noqa: E402

tools.DATA = tempfile.mkdtemp(prefix="jarvis-g-")
import computers_link as C  # noqa: E402
import hands_link as HL  # noqa: E402

C.STORE = os.path.join(tools.DATA, "computers.json")
A = C.A


# ---------------------------------------------------------------- the fake screen + input layer
class FakeLayer:
    def __init__(self, os_name, points, pixels, scale):
        self.os, self.pts, self.px, self.sc = os_name, points, pixels, scale
        self.calls, self.cur, self.esc, self.notes = [], [10.0, 10.0], False, []

    def permissions(self, ask=False):
        return {"screen": True, "accessibility": True}

    def size(self):
        return self.pts, self.px

    def scale(self):
        return self.sc

    def grab(self, w, h, part=None):
        self.calls.append(("grab", w, h, *part) if part else ("grab", w, h))
        stride = (w * 3 + 3) & ~3
        raw = bytes([30, 60, 200]) * w                     # B, G, R
        raw = (raw + b"\x00" * (stride - w * 3)) * h
        return A.png_from_bgr(raw, w, h, stride), "image/png"

    def cursor(self):
        return tuple(self.cur)

    def move(self, x, y):
        self.cur = [x, y]
        self.calls.append(("move", round(x), round(y)))

    def click(self, x, y, button="left", count=1):
        self.cur = [x, y]
        self.calls.append(("click", round(x), round(y), button, count))

    def drag(self, *a):
        self.calls.append(("drag",) + tuple(round(v) for v in a))

    def scroll(self, dy, dx=0):
        self.calls.append(("scroll", dy, dx))

    def type_text(self, t):
        self.calls.append(("type", t))

    def key(self, combo):
        self.calls.append(("key", combo))

    def open_url(self, u):
        self.calls.append(("url", u))

    def esc_held(self):
        return self.esc

    def notify(self, title, text):
        self.notes.append((title, text))

    def indicator(self, on):
        self.notes.append(("indicator", on))


# ---------------------------------------------------------------- a stand-in for Jarvis's HTTP side
CFG = {"hands": {"people": ["Sam"], "model": "UI-TARS-1.5-7B-8bit", "format": "uitars", "coords": "absolute", "width": 1288, "grid": 28, "max_steps": 6, "max_seconds": 60, "closeup": False}}
C.STATE["cfg"] = CFG
HL.STATE["cfg"] = CFG


class VMHandler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _json(self, obj, code=200):
        b = json.dumps(obj, default=str).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def real_client(self):
        return self.client_address[0], None

    def _go(self, method):
        n = int(self.headers.get("Content-Length") or 0)
        payload = json.loads(self.rfile.read(n) or b"{}") if n else {}
        if not C.handle(self, method, self.path, payload):
            self._json({"error": "not found"}, 404)

    def do_GET(self):
        self._go("GET")

    def do_POST(self):
        self._go("POST")


vm = ThreadingHTTPServer(("127.0.0.1", 0), VMHandler)
vm.cfg = CFG
threading.Thread(target=vm.serve_forever, daemon=True).start()
VM = f"http://127.0.0.1:{vm.server_address[1]}"

# ---------------------------------------------------------------- a fake UI-TARS (OpenAI-compatible)
SCRIPT, SEEN = [], []
DELAY = {"s": 0.0}


class Model(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        b = json.dumps({"data": [{"id": "UI-TARS-1.5-7B-8bit"}, {"id": "Qwen3.8-27B"}]}).encode()
        self.send_response(200); self.end_headers(); self.wfile.write(b)

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        SEEN.append(body)
        time.sleep(DELAY["s"])
        reply = SCRIPT.pop(0) if SCRIPT else "Thought: done\nAction: finished(content='Done.')"
        b = json.dumps({"choices": [{"message": {"content": reply}}]}).encode()
        self.send_response(200); self.end_headers(); self.wfile.write(b)


model = ThreadingHTTPServer(("127.0.0.1", 0), Model)
threading.Thread(target=model.serve_forever, daemon=True).start()
CFG["hands"]["url"] = f"http://127.0.0.1:{model.server_address[1]}/v1"


def http(url, method="GET", body=None, headers=None):
    req = urllib.request.Request(url, data=json.dumps(body).encode() if body is not None else None, method=method,
                                 headers=dict({"Content-Type": "application/json"}, **(headers or {})))
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status, json.loads(r.read() or b"{}"), r.headers
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}"), e.headers


def new_agent(layer, name):
    d = tempfile.mkdtemp(prefix="hands-agent-")
    ag = A.Agent(layer, A.Store(d), vm=VM, bind="127.0.0.1", port=0, name=name)
    ag.serve()
    return ag


# ================================================================ pairing
mac = FakeLayer("mac", (2560, 1080), (5120, 2160), 2.0)
ag = new_agent(mac, "Mac Studio")
base = f"http://127.0.0.1:{ag.port}"
code, st, _ = http(base + "/pair/status")
check("agent answers /pair/status before pairing", code == 200 and st["paired"] is False, st)
code, _, _ = http(base + "/info")
check("signed endpoints refused before pairing", code == 401)

sas_agent = ag.pair_once()
pend = C.PENDING.get(ag.S.get("id"))
check("hello + reveal: Jarvis has it waiting", pend and pend["name"] == "Mac Studio" and pend["os"] == "mac", pend and {k: pend[k] for k in ("name", "os")})
check("both sides show the SAME 6-digit code", pend and pend["sas"] == sas_agent and len(sas_agent) == 6 and sas_agent.isdigit(), (sas_agent, pend and pend.get("sas")))
check("the code is shown on the computer (notification + file)", any("pairing code" in t.lower() for t, _ in mac.notes)
      and open(os.path.join(ag.S.dir, "pairing-code.txt")).read().strip() == sas_agent)
code, lst, _ = http(VM + "/api/computers")
check("Tools panel lists it as waiting, with its code", any(r["state"] == "waiting" and r["code"] == sas_agent for r in lst["computers"]), lst)
check("the DH secret never travels: nothing like the token in the list", all("token" not in r and "K" not in r for r in lst["computers"]))

# a machine in the middle: a reveal that doesn't match the commitment is refused (and the pairing dropped)
evil = A.Agent(FakeLayer("mac", (100, 100), (100, 100), 1), A.Store(tempfile.mkdtemp()), vm=VM, bind="127.0.0.1", port=0, name="Evil")
h = evil.start_pairing()
code, r, _ = http(VM + "/api/computers/hello", "POST", h)
_, A2 = A.dh_keypair()
code, r, _ = http(VM + "/api/computers/reveal", "POST", {"id": h["id"], "pub": format(A2, "x"), "nonce": evil.pair["na"]})
check("a reveal that breaks the commitment is refused", code == 403 and h["id"] not in C.PENDING, (code, r))

# wrong proof at the agent, then the rate limit
code, r, _ = http(base + "/pair/complete", "POST", {"proof": "00" * 32})
check("a wrong confirmation is refused", code == 403 and not ag.paired)
victim = new_agent(FakeLayer("mac", (100, 100), (100, 100), 1), "Victim")
victim.pair_once()
for _ in range(A.PAIR_FAILS_MAX):
    http(f"http://127.0.0.1:{victim.port}/pair/complete", "POST", {"proof": "11" * 32})
code, r, _ = http(f"http://127.0.0.1:{victim.port}/pair/complete", "POST", {"proof": "11" * 32})
check("pairing attempts are rate-limited", code == 429, (code, r))
C.PENDING.pop(victim.S.get("id"), None)

# the confirm gate and the people gate
r = tools.run(CFG, "Riley", "pair_computer", {"computer": "Mac Studio"})
check("pairing asks first, naming the code", r.get("needs_confirmation") and sas_agent[:3] in r["summary"], r)
ans = tools.answer_pending(CFG, "Riley", "yes")
check("only hands.people may pair (Riley refused)", ans and not ans["result"].get("ok") and "Sam" in ans["result"].get("error", ""), ans)
r = tools.run(CFG, "Sam", "pair_computer", {"computer": "Mac Studio"})
ans = tools.answer_pending(CFG, "Sam", "yes")
check("Sam's yes pairs it", ans and ans["result"].get("ok"), ans)
time.sleep(0.3)
check("the agent got the yes (pushed) and keeps the token privately",
      ag.paired and oct(os.stat(os.path.join(ag.S.dir, "agent.json")).st_mode)[-3:] == "600")
check("Jarvis keeps it in data/computers.json (600)", oct(os.stat(C.STORE).st_mode)[-3:] == "600" and len(C.paired()) == 1)
check("both sides derived the same token without sending it", list(C.paired().values())[0]["token"] == ag.S.get("token"))

# ================================================================ signed requests
comp = list(C.paired().values())[0]
code, r, _ = http(base + "/info")
check("unsigned request refused after pairing", code == 401 and r.get("error") == "unsigned", (code, r))
t, n = int(time.time()), "ab" * 12
s = A.sign(comp["token"], "GET", "/info", t, n, b"")
hdr = {"X-Jarvis-Auth": f"t={t},n={n},s={s}"}
code, r, hd = http(base + "/info", headers=hdr)
check("signed request accepted, answer signed back", code == 200 and hd.get("X-Jarvis-Sig") and r["points"] == [2560, 1080], (code, r))
code, r, _ = http(base + "/info", headers=hdr)
check("a replayed request is refused", code == 401 and r.get("error") == "replayed", (code, r))
t2, n2 = int(time.time()) - 3600, "cd" * 12
code, r, _ = http(base + "/info", headers={"X-Jarvis-Auth": f"t={t2},n={n2},s={A.sign(comp['token'], 'GET', '/info', t2, n2, b'')}"})
check("an old request is refused", code == 401 and r.get("error") == "stale", (code, r))
pinned = ag.S.get("vm_ip")
ag.S.set(vm_ip="10.9.9.9")
t3, n3 = int(time.time()), "ef" * 12
code, r, _ = http(base + "/info", headers={"X-Jarvis-Auth": f"t={t3},n={n3},s={A.sign(comp['token'], 'GET', '/info', t3, n3, b'')}"})
check("a request from any other address is refused, even signed", code == 403, (code, r))
ag.S.set(vm_ip=pinned)
bad = dict(comp, token="00" * 32)
try:
    C.RemoteIO(bad)
    check("a wrong token is refused", False)
except C.StopRun as e:
    check("a wrong token is refused", "refused" in str(e), e)


# ================================================================ takeover loops
def run_takeover(task, person="Sam", ip="127.0.0.1", computer=None):
    tools.CURRENT.client_ip = ip
    a = {"task": task}
    if computer:
        a["computer"] = computer
    r = tools.run(CFG, person, "computer_takeover", a)
    if not r.get("needs_confirmation"):
        return r, None
    ans = tools.answer_pending(CFG, person, "yes")
    t0 = time.time()
    time.sleep(0.2)
    while HL.RUN["active"] and time.time() - t0 < 30:
        time.sleep(0.1)
    ev, _ = HL.events_since(0)
    return r, (ans, ev)


SCRIPT[:] = ["Thought: I'll click the Name field.\nAction: click(start_box='(644,266)')",
             "Thought: Type the name.\nAction: type(content='Sam Smith')",
             "Thought: Copy it.\nAction: hotkey(key='ctrl c')",
             "Thought: The name is in.\nAction: finished(content='The name is in, sir.')"]
r, (ans, ev) = run_takeover("put my name in the form")
check("takeover asks first, naming the computer", r.get("needs_confirmation") and "Mac Studio" in r["summary"], r)
check("yes starts it on that computer", ans["result"].get("ok") and "Mac Studio" in ans["result"].get("say", ""), ans)
check("ultrawide 5120x2160 (2560x1080 points): sent at 1288x532", ("grab", 1288, 532) in mac.calls, mac.calls[:3])
check("ultrawide: click lands at the right point (1280, 540)", ("click", 1280, 540, "left", 1) in mac.calls, mac.calls)
check("typed on the Mac", ("type", "Sam Smith") in mac.calls)
check("on a Mac ctrl c becomes cmd+c", ("key", "cmd+c") in mac.calls, [c for c in mac.calls if c[0] == "key"])
check("finished line reported", ev and ev[-1]["kind"] == "done" and "name is in" in ev[-1]["text"], ev[-2:])
check("the computer showed it was being driven, then let go", ("indicator", True) in mac.notes and ("indicator", False) in mac.notes)
check("screenshots arrive as PNG to the model", any("image/png" in json.dumps(b) for b in SEEN))
check("Mac prompt note on a Mac", "This computer is a Mac" in json.dumps(SEEN[0]))

# the second look (2.5.0): a part of the screen, in points, from the computer itself
mac.calls.clear()
CFG["hands"]["closeup"] = True
SCRIPT[:] = ["Thought: I'll click the gear.\nAction: click(start_box='(644,266)')", "Thought: The gear.\nAction: click(start_box='(644,266)')", "Thought: Done.\nAction: finished(content='Open, sir.')"]
r, (ans, ev) = run_takeover("open the settings")
part = next((c for c in mac.calls if c[0] == "grab" and len(c) > 3), None)
click = next((c for c in mac.calls if c[0] == "click"), None)
check("second look: the computer sends the part around the place", part == ("grab", 1288, 532, 854, 360, 853, 360), mac.calls)
check("second look: and the click lands there", click and abs(click[1] - 1280) <= 2 and abs(click[2] - 540) <= 2, click)
rio = C.RemoteIO(comp)
for bad_part in ((-5, 0, 100, 100), (2500, 0, 100, 100), (0, 0, 5, 5)):
    check(f"a part outside of the screen is refused {bad_part}", rio.closeup(100, 100, *bad_part) is None)
real_info = ag.info
ag.info = lambda: {k: v for k, v in real_info().items() if k not in ("closeup", "pixels")}
check("an older agent, or the Mac app, is asked for whole pictures only", C.RemoteIO(comp).closeup is None and C.RemoteIO(comp).px == (2560, 1080))
ag.info = real_info
CFG["hands"]["closeup"] = False

# a Windows PC at 150 % scaling: 3840x2160 physical pixels, DPI aware so points == pixels
win = FakeLayer("windows", (3840, 2160), (3840, 2160), 1.5)
wag = new_agent(win, "ALIENWARE")
wag.pair_once()
tools.run(CFG, "Sam", "pair_computer", {"computer": "ALIENWARE"})
tools.answer_pending(CFG, "Sam", "yes")
time.sleep(0.3)
check("second computer paired", wag.paired and len(C.paired()) == 2)
SEEN.clear()
SCRIPT[:] = ["Thought: Click Start.\nAction: click(start_box='(644,364)')",
             "Thought: Copy.\nAction: hotkey(key='ctrl c')",
             "Thought: Done.\nAction: finished(content='Opened, sir.')"]
r, (ans, ev) = run_takeover("open the start menu", computer="ALIENWARE")
check("Windows 150%: sent at 1288x728", ("grab", 1288, 728) in win.calls, win.calls[:2])
check("Windows 150%: click lands at (1920, 1080)", ("click", 1920, 1080, "left", 1) in win.calls, win.calls)
check("on Windows ctrl stays ctrl", ("key", "ctrl+c") in win.calls, [c for c in win.calls if c[0] == "key"])
check("Windows prompt note on Windows", "runs Windows" in json.dumps(SEEN[0]))
check("by name from another device works; the Mac was not touched", not any(c[0] == "click" and c[1] == 1920 for c in mac.calls))

# with two computers, the one the request comes from is chosen
r = tools.run(CFG, "Sam", "computer_takeover", {"task": "x"})
tools.answer_pending(CFG, "Sam", "no")
check("with two computers, the asking one is named", "Mac Studio" in r.get("summary", ""), r)

# hands-off: sir moves the mouse while the model is thinking
mac.calls.clear()
DELAY["s"] = 0.8
SCRIPT[:] = ["Thought: Click.\nAction: click(start_box='(100,100)')", "Thought: Click again.\nAction: click(start_box='(200,200)')"]


def grab_mouse():
    time.sleep(1.2)
    mac.cur = [mac.cur[0] + 300, mac.cur[1] + 200]
threading.Thread(target=grab_mouse, daemon=True).start()
r, (ans, ev) = run_takeover("click around")
DELAY["s"] = 0.0
check("moving the mouse makes it let go", ev and ev[-1]["kind"] == "done" and "taken the wheel" in ev[-1]["text"], ev[-2:])
check("after that, the agent refuses actions for a while", time.time() < ag.blocked_until)
t4, n4 = int(time.time()), "aa" * 12
body = json.dumps({"action": "click", "x": 1, "y": 1}).encode()
code, r, _ = http(base + "/act", "POST", {"action": "click", "x": 1, "y": 1},
                  headers={"X-Jarvis-Auth": f"t={t4},n={n4},s={A.sign(comp['token'], 'POST', '/act', t4, n4, body)}"})
check("a click during the hands-off pause is refused", code == 409 and r.get("hands_off"), (code, r))
ag.blocked_until = 0

# holding Esc for a second stops it
SCRIPT[:] = ["Thought: Click.\nAction: click(start_box='(100,100)')"] * 3
DELAY["s"] = 0.7


def hold_esc():
    time.sleep(0.6)
    mac.esc = True
    time.sleep(1.6)
    mac.esc = False
threading.Thread(target=hold_esc, daemon=True).start()
r, (ans, ev) = run_takeover("click around")
DELAY["s"] = 0.0
check("holding Esc stops it", ev and ev[-1]["kind"] == "done" and ("keyboard" in ev[-1]["text"] or "wheel" in ev[-1]["text"]), ev[-2:])
ag.blocked_until = 0

# the people gate on takeover
r, res = run_takeover("anything", person="Riley")
ans = res[0] if res else None
check("only hands.people may hand over a computer", ans and not ans["result"].get("ok") and "Sam" in ans["result"].get("error", ""), ans)

# the laws still hold remotely
mac.calls.clear()
SCRIPT[:] = ["Thought: Click the Place order button.\nAction: click(start_box='(500,300)')"]
r, (ans, ev) = run_takeover("buy the thing")
check("never the final click on an order (remotely too)", not any(c[0] == "click" for c in mac.calls) and "final" in ev[-1]["text"], ev[-1:])

# ================================================================ installers
class FakeH:
    def __init__(self, host, proto=None):
        self.headers = {"Host": host}
        if proto:
            self.headers["X-Forwarded-Proto"] = proto
check("installer URL from the address the page was opened at", C.vm_url(FakeH("192.168.1.50:4700"), {}) == "http://192.168.1.50:4700")
check("https through NPMPlus", C.vm_url(FakeH("jarvis.example.com", "https"), {}) == "https://jarvis.example.com")
check("a strange Host header is not trusted", "<" not in C.vm_url(FakeH("evil<script>"), {}))
req = urllib.request.urlopen(VM + "/agent/download?os=mac", timeout=10)
z = zipfile.ZipFile(io.BytesIO(req.read()))
names = z.namelist()
info = z.getinfo("Jarvis Hands/Jarvis Hands.command")
cmd = z.read("Jarvis Hands/Jarvis Hands.command").decode()
check("Mac zip: installer + uninstaller", set(names) == {"Jarvis Hands/Jarvis Hands.command", "Jarvis Hands/Uninstall Jarvis Hands.command"}, names)
check("Mac installer is executable once unzipped", (info.external_attr >> 16) & 0o111 != 0)
check("Mac installer has this Jarvis's address baked in", f'VM="{VM}"' in cmd)
tmp = tempfile.mkdtemp()
fp = os.path.join(tmp, "x.command")
open(fp, "w").write(cmd)
check("Mac installer parses (bash -n)", subprocess.run(["bash", "-n", fp], capture_output=True).returncode == 0)
emb = cmd.split("<<'AGENT'\n", 1)[1].split("\nAGENT\n", 1)[0]
check("Mac installer carries the exact agent", base64.b64decode(emb) == open(C.AGENT_PATH, "rb").read())
req = urllib.request.urlopen(VM + "/agent/download?os=windows", timeout=10)
z = zipfile.ZipFile(io.BytesIO(req.read()))
ps1 = z.read("Jarvis Hands/Jarvis Hands.ps1").decode()
wcmd = z.read("Jarvis Hands/Install Jarvis Hands.cmd").decode()
check("Windows zip: .cmd + .ps1 + uninstaller", len(z.namelist()) == 3)
check("Windows files use CRLF", "\r\n" in ps1 and "\n" not in ps1.replace("\r\n", ""))
check("Windows .cmd runs the .ps1 beside it, once, with Bypass", '-ExecutionPolicy Bypass -File "%~dp0Jarvis Hands.ps1"' in wcmd)
emb = ps1.split('$b64 = @"\r\n', 1)[1].split('\r\n"@', 1)[0]
check("Windows installer carries the exact agent", base64.b64decode(emb.replace("\r\n", "")) == open(C.AGENT_PATH, "rb").read())
check("Windows installer: winget user scope, at-logon autostart, LAN-only firewall rule",
      "--scope user" in ps1 and "install --vm $VM" in ps1 and "LocalSubnet" in ps1 and f'$VM = "{VM}"' in ps1)
check("Windows .ps1 braces balance", ps1.count("{") == ps1.count("}"))
agent_src = open(C.AGENT_PATH).read()
check("agent: Task Scheduler at logon, Run-key fallback, never a service", '"/SC", "ONLOGON"' in agent_src and "CurrentVersion\\Run" in agent_src
      and "sc create" not in agent_src.lower())

# PNG from the Windows grab path decodes to the right colour
png = A.png_from_bgr((bytes([30, 60, 200]) * 4 + b"") * 2, 4, 2, 12)
idat = png[png.index(b"IDAT") + 4: png.index(b"IEND") - 8]
rows = zlib.decompress(idat)
check("Windows PNG encoder: BGR -> RGB", png.startswith(b"\x89PNG") and rows[1:4] == bytes([200, 60, 30]), rows[:8])

# ================================================================ unpair
r = tools.run(CFG, "Sam", "unpair_computer", {"computer": "Mac Studio"})
ans = tools.answer_pending(CFG, "Sam", "yes")
time.sleep(0.3)
check("unpair asks first, then forgets it on both sides", r.get("needs_confirmation") and ans["result"].get("ok")
      and not ag.paired and "Mac Studio" not in [c["name"] for c in C.paired().values()], (ans, ag.paired))

for x in (ag, wag, victim, evil):
    try:
        x.stop()
    except Exception:  # noqa: BLE001
        pass
print(f"\n{sum(RESULTS)}/{len(RESULTS)} passed")
sys.exit(0 if all(RESULTS) else 1)
