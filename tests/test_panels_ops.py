#!/usr/bin/env python3
"""Missions, calls and teardowns through the routes the page uses, offline.

Starts a copy of Jarvis (code, bays, viewer, notes) with the hub config, a fake brain and a fake Asterisk (ARI), and
checks: the mission kinds are listed; nothing is dialled until Yes, and No cancels; teardowns say what REA still needs.
(The panels of the classic view, which this drove in a browser, left with it in 2.0.4.)

    python3 tests/test_panels_ops.py
"""
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

SRC = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORK = tempfile.mkdtemp(prefix="jarvis-panels-")
RESULTS = []


def check(name, ok, detail=""):
    RESULTS.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + name + (f"  ({str(detail)[:240]})" if detail and not ok else ""), flush=True)


def free_port():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close(); return p


# ---------------------------------------------------------------- the copy
for f in os.listdir(SRC):
    src = os.path.join(SRC, f)
    if f.endswith(".py") or f in ("bays", "notes", "viewer", "deploy", "agent"):
        if os.path.isdir(src):
            shutil.copytree(src, os.path.join(WORK, f), ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        else:
            shutil.copy(src, os.path.join(WORK, f))
# a past teardown note with a screenshot asset
td = os.path.join(WORK, "notes", "teardowns")
os.makedirs(os.path.join(td, "assets"), exist_ok=True)
PNG = bytes.fromhex("89504e470d0a1a0a0000000d4948445200000001000000010806000000"
                    "1f15c4890000000d49444154789c6360f8cfc0f01f0005000201e2219bc10000000049454e44ae426082")
open(os.path.join(td, "assets", "example-hero.png"), "wb").write(PNG)
open(os.path.join(td, "example-com-teardown.md"), "w", encoding="utf-8").write(
    "# example.com teardown\n\n![hero](assets/example-hero.png)\n\nBuilt with plain HTML. <script>alert(1)</script> stays text.\n")

# ---------------------------------------------------------------- fake brain + fake ARI
BRAIN_HITS, ARI = [], []


class Brain(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, obj):
        b = json.dumps(obj).encode()
        self.send_response(200); self.send_header("Content-Type", "application/json"); self.send_header("Content-Length", str(len(b)))
        self.end_headers(); self.wfile.write(b)

    def do_GET(self):
        self._send({"data": [{"id": "fake-brain"}]})

    def do_POST(self):
        d = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
        text = json.dumps(d.get("messages") or [])
        BRAIN_HITS.append(text[:200])
        if "Triage a phone call" in text:
            out = json.dumps({"type": "inquiry", "callee": "Luigi's", "fields": {"question": "What time do you close tonight?"},
                              "say": "I'll ask Luigi's when they close. Shall I ring them, sir?"})
        else:
            out = "SCOUT reporting: three points, sir. One, two, three."
        self._send({"choices": [{"message": {"role": "assistant", "content": out}, "finish_reason": "stop"}], "usage": {}})


class Ari(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def _send(self, code, obj):
        b = json.dumps(obj).encode()
        self.send_response(code); self.send_header("Content-Type", "application/json"); self.send_header("Content-Length", str(len(b)))
        self.end_headers(); self.wfile.write(b)

    def do_GET(self):
        ARI.append(("GET", self.path))
        if self.path.startswith("/ari/events") and self.headers.get("Sec-WebSocket-Key"):
            import base64, hashlib
            acc = base64.b64encode(hashlib.sha1((self.headers["Sec-WebSocket-Key"] + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode()).digest()).decode()
            self.wfile.write(f"HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Accept: {acc}\r\n\r\n".encode())
            self.wfile.flush()
            try:                                   # hold the event stream open (no events: the call just rings)
                while self.connection.recv(4096):
                    pass
            except OSError:
                pass
            self.close_connection = True
            return
        self._send(200, {})

    def do_POST(self):
        ARI.append(("POST", self.path))
        self._send(200, {"id": f"chan{len(ARI)}", "state": "Down", "channelvars": {}})

    def do_DELETE(self):
        ARI.append(("DELETE", self.path))
        self.send_response(204); self.send_header("Content-Length", "0"); self.end_headers()


bport, aport, jport = free_port(), free_port(), free_port()
for H, p in ((Brain, bport), (Ari, aport)):
    s = ThreadingHTTPServer(("127.0.0.1", p), H)
    threading.Thread(target=s.serve_forever, daemon=True).start()

cfg = json.load(open(os.path.join(WORK, "deploy", "config.hub.json")))
cfg["notes_dir"] = "notes"
cfg["rea"] = {"home": os.path.join(WORK, "no-rea")}      # also on a machine where teardowns are set up
for b in cfg["brains"].values():
    if b.get("api") != "anthropic":
        b["base_url"] = f"http://127.0.0.1:{bport}/v1"; b["api_key"] = "none"
cfg["boot_brain"] = "network"
cfg.setdefault("bays", {})["brain"] = "network"
cfg["missions"]["brain"] = "network"
cfg.pop("reflex", None)
for prof in cfg.get("profiles", {}).values():                 # no voice / ears servers in this test
    prof.pop("voice", None); prof.pop("hearing", None)
tel = cfg["telephony"]
tel.update({"provider": "asterisk", "callback": "+12125550123", "pin": "4321"})
tel["asterisk"].update({"ari_url": f"http://127.0.0.1:{aport}", "ari_password": "test-ari-secret", "ring_seconds": 5, "max_minutes": 1})
json.dump(cfg, open(os.path.join(WORK, "config.json"), "w"), indent=2)

subprocess.run([sys.executable, "build.py"], cwd=WORK, capture_output=True, timeout=120)
env = dict(os.environ, KG_PORT=str(jport), KG_HOST="127.0.0.1")
log = open(os.path.join(WORK, "server.log"), "w")
srv = subprocess.Popen([sys.executable, "server.py"], cwd=WORK, env=env, stdout=log, stderr=subprocess.STDOUT)
BASE = f"http://127.0.0.1:{jport}"
for _ in range(60):
    try:
        urllib.request.urlopen(BASE + "/", timeout=1); break
    except Exception:  # noqa: BLE001
        time.sleep(0.5)


def api(method, path, body=None):
    req = urllib.request.Request(BASE + path, method=method, data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")


try:
    # ---- the routes, directly
    st, d = api("GET", "/mission_list")
    check("GET /mission_list answers with kinds", st == 200 and {k["kind"] for k in d.get("kinds", [])} >= {"fleet"}, (st, d))
    for _ in range(40):
        st, d = api("GET", "/phone/panel")
        if d.get("ready"):
            break
        time.sleep(0.25)
    check("GET /phone/panel: own line active, connected, can place calls" if d.get("ready") else "GET /phone/panel: own line active, can place calls", st == 200 and d.get("active") == "asterisk" and d.get("can_call"), (st, d))
    st, d = api("POST", "/phone/confirm", {"person": "Sam", "yes": True})
    check("confirm with nothing waiting is refused", st == 400, (st, d))
    st, d = api("GET", "/teardown/list")
    check("GET /teardown/list: note listed, REA problems reported", st == 200 and any("example.com" in n["label"] for n in d.get("notes", []))
          and not d["diag"]["ready"] and d["diag"]["problems"], (st, d))
    st, d = api("POST", "/teardown/start", {"site": "example.com"})
    check("teardown start refused while REA isn't set up", st == 400 and d.get("problems"), (st, d))

    # ---- calls: nothing is dialled until Yes
    def dials():
        return [a for a in ARI if a[0] == "POST" and "/channels" in a[1]]
    TASK = "Luigi's at +1 212 555 2100, ask what time they close tonight"
    before = dials()
    st, prep = api("POST", "/phone/prepare", {"person": "Sam", "task": TASK})
    time.sleep(1.0)
    check("preparing a call dials nothing", st == 200 and dials() == before, (st, prep, ARI[-4:]))
    st, d = api("POST", "/phone/confirm", {"person": "Sam", "yes": False})
    check("No cancels, and then there is nothing left to confirm", dials() == before and api("POST", "/phone/confirm", {"person": "Sam", "yes": True})[0] == 400, (st, d))
    api("POST", "/phone/prepare", {"person": "Sam", "task": TASK})
    st, d = api("POST", "/phone/confirm", {"person": "Sam", "yes": True})
    for _ in range(30):
        if dials() != before:
            break
        time.sleep(0.3)
    check("Yes places the call (Asterisk gets the dial)", dials() != before, (st, d, ARI[-4:]))
finally:
    srv.terminate()
    try:
        srv.wait(5)
    except Exception:  # noqa: BLE001
        srv.kill()
    log.close()

print(f"\n{sum(RESULTS)}/{len(RESULTS)} passed   (work copy: {WORK})")
sys.exit(0 if all(RESULTS) else 1)
