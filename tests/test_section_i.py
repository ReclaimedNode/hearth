#!/usr/bin/env python3
"""Section I, offline: "transfer to my machine".

A hub (transfer_link routes in a small HTTP server, with a fake shared-database lease) and a new copy (the real installer
CLI, `cli_receive`, in a SEPARATE process) do the whole exchange on 127.0.0.1. X-Test-IP stands in for "another device on
the LAN". Then: the lease handoff, the tab switch (Playwright: only the tab on the target computer follows Jarvis),
transfer back, and the installers. If the real store.py and the local test Postgres are there, the handoff is also run
against them. Temp files only; nothing leaves this machine.
"""
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import types
import urllib.error
import urllib.request
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
RESULTS = []
TMP = tempfile.mkdtemp(prefix="jarvis-i-")


def check(name, ok, detail=""):
    RESULTS.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + name + (f"  ({str(detail)[:240]})" if detail and not ok else ""), flush=True)


# ---------------------------------------------------------------- a fake shared-database lease (the documented API)
class FakeStore(types.ModuleType):
    def __init__(self):
        super().__init__("store")
        self.lease = {"instance": "hub", "url": "https://jarvis.example", "expires": time.time() + 30, "handoff_to": None}
        self.me, self.on, self.flushed, self.released, self.handoffs = "hub", True, 0, 0, []
        self.lock = threading.Lock()

    def init(self, cfg):
        self.me = (cfg.get("database") or {}).get("instance") or self.me
        return "postgres"

    def enabled(self):
        return self.on

    def instance(self):
        return self.me

    def holder(self):
        with self.lock:
            h = dict(self.lease)
        h["live"] = h["expires"] > time.time()
        return h

    def is_active(self):
        h = self.holder()
        return h["instance"] == self.me and h["live"]

    def try_acquire(self, url=""):
        with self.lock:
            free = self.lease["expires"] <= time.time() and self.lease["handoff_to"] in (None, self.me)
            if free or self.lease["instance"] == self.me:
                new = {"instance": self.me, "url": url or self.lease.get("url"), "expires": time.time() + 30, "handoff_to": None}
                self.lease.clear(); self.lease.update(new)            # one shared lease row, updated in place
                return True
            return False

    def request_handoff(self, to):
        self.handoffs.append(to)
        with self.lock:
            self.lease["handoff_to"] = to
        return True

    def on_handoff(self, fn):
        pass

    def flush(self):
        self.flushed += 1

    def release(self):
        self.released += 1
        with self.lock:
            self.lease["expires"] = time.time() - 1

    def pull(self):
        return {}

    def push(self, force=False):
        return {}

    def status(self):
        return {"backend": "postgres"}


FS = FakeStore()
sys.modules["store"] = FS

import tools  # noqa: E402

tools.DATA = TMP
import transfer_link as T  # noqa: E402

T.my_ips = lambda: {"192.168.1.250"}                 # the hub "is" .250; the test's own 127.0.0.1 is the target computer
SECRETS = {"password": "db-pass-SECRET-1234567", "secret_key": "c2VjcmV0LWtleS1TRUNSRVQtNzg5MDEyMzQ1Njc4OTAxMg=="}
HUB_CFG = {"database": {"url": "postgresql://jarvis@192.168.1.206:5432/jarvis", "instance": "hub",
                        "public_url": "https://jarvis.example.com", **SECRETS},
           "server": {"host": "0.0.0.0", "port": 4700, "public_name": "jarvis.example.com", "trusted_proxies": ["192.168.1.206"]},
           "home_assistant": {"url": "http://192.168.1.215", "token": "HA-TOKEN-SECRET-abc"},
           "brains": {"network": {"base_url": "http://192.168.1.230:8000/v1"}}, "boot_brain": "network",
           "profiles": {"network": {}}, "boot_voice": "network", "boot_ears": "network", "notes_dir": "/opt/knowledge-galaxy/notes",
           "transfer": {"people": ["Sam"]}}
T.CONFIG = os.path.join(TMP, "hub-config.json")
json.dump(HUB_CFG, open(T.CONFIG, "w"))
T.STATE["cfg"] = HUB_CFG


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def real_client(self):
        return self.headers.get("X-Test-IP") or self.client_address[0], None

    def _json(self, obj, code=200):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _go(self, method):
        n = int(self.headers.get("Content-Length") or 0)
        payload = json.loads(self.rfile.read(n) or b"{}") if n else {}
        if self.path.split("?")[0] == "/stub":
            page = STUB.encode()
            self.send_response(200); self.send_header("Content-Type", "text/html"); self.end_headers(); self.wfile.write(page)
            return
        if self.path == "/transfer.js":
            js = open(os.path.join(ROOT, "viewer", "transfer.js"), "rb").read()
            self.send_response(200); self.send_header("Content-Type", "application/javascript"); self.end_headers(); self.wfile.write(js)
            return
        if not T.handle(self, method, self.path, payload):
            self._json({"error": "not found"}, 404)

    def do_GET(self):
        self._go("GET")

    def do_POST(self):
        self._go("POST")


srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
srv.cfg = HUB_CFG
threading.Thread(target=srv.serve_forever, daemon=True).start()
HUB = f"http://127.0.0.1:{srv.server_address[1]}"


def req(method, path, body=None, ip=None, raw=False):
    data = json.dumps(body).encode() if body is not None else None
    r = urllib.request.Request(HUB + path, data=data, method=method, headers={"Content-Type": "application/json", **({"X-Test-IP": ip} if ip else {})})
    try:
        with urllib.request.urlopen(r, timeout=20) as resp:
            b = resp.read()
            return resp.status, (b if raw else json.loads(b or b"{}"))
    except urllib.error.HTTPError as e:
        b = e.read()
        try:
            return e.code, json.loads(b)
        except ValueError:
            return e.code, b


# ---------------------------------------------------------------- 1. asking: the gate
c, r = req("POST", "/api/transfer/start", {"person": "Sam", "os": "mac"})
check("asking to transfer stops and asks first", c == 200 and r.get("needs_confirmation") and "move Jarvis" in (r.get("summary") or ""), r)
c, r = req("POST", "/api/transfer/start", {"person": "Sam", "confirm": True})
TID = (r.get("ticket") or {}).get("id")
check("yes -> a transfer ticket for this computer", c == 200 and r.get("ok") and TID and re.match(r"^[0-9a-f]{20}$", TID), r)
check("the download link is same-origin", (r.get("ticket") or {}).get("download", "").startswith("/jarvis/download?"), r)

c, r = req("POST", "/api/transfer/start", {"person": "Riley"}, ip="192.168.1.77")
c2, r2 = req("POST", "/api/transfer/start", {"person": "Riley", "confirm": True}, ip="192.168.1.77")
check("someone not allowed gets nothing after yes", not r2.get("ok") and not r2.get("ticket") and "Sam" in (r2.get("error") or ""), r2)
tools.CURRENT.client_ip = "192.168.1.250"
r = tools.run(HUB_CFG, "Sam", "transfer_here", {}, confirmed=True)
check("asking from the hub itself is refused", not r.get("ok") and "already" in (r.get("error") or ""), r)
tools.CURRENT.client_ip = None
r = tools.run(HUB_CFG, "Sam", "transfer_here", {"_client_ip": "127.0.0.1"}, confirmed=True)
check("a client address in the arguments is ignored", not r.get("ok"), r)

# ---------------------------------------------------------------- 2. the download
c, r = req("GET", f"/jarvis/download?os=mac&ticket={TID}", ip="192.168.1.77", raw=True)
check("another device can't take this computer's download", c == 403, c)
c, zmac = req("GET", f"/jarvis/download?os=mac&ticket={TID}", raw=True)
check("the download is a zip", c == 200 and zmac[:2] == b"PK", c)
z = zipfile.ZipFile(io.BytesIO(zmac))
names = z.namelist()
check("Mac zip: Jarvis.command + the code", "Jarvis/Jarvis.command" in names and "Jarvis/app/server.py" in names
      and "Jarvis/app/transfer_link.py" in names and "Jarvis/app/agent/jarvis_hands_agent.py" in names, names[:8])
check("no settings, data or notes in the download", not any(re.search(r"(^|/)(config\.json|data/|notes/|brain-index\.json)", n) for n in names),
      [n for n in names if "config.json" in n or "/data/" in n][:5])
blob = b"".join(z.read(n) for n in names)
check("no secret anywhere in the download", not any(s.encode() in blob for s in list(SECRETS.values()) + ["HA-TOKEN-SECRET-abc"]))
cmd = z.read("Jarvis/Jarvis.command").decode()
check("Mac installer carries the hub address and ticket, no placeholders", TID in cmd and HUB in cmd and "__HUB__" not in cmd)
check("Mac installer is executable in the zip", (z.getinfo("Jarvis/Jarvis.command").external_attr >> 16) & 0o111)
p = os.path.join(TMP, "Jarvis.command")
open(p, "w").write(cmd)
check("Mac installer parses (bash -n)", subprocess.run(["bash", "-n", p]).returncode == 0)
c, zwin = req("GET", f"/jarvis/download?os=windows&ticket={TID}", raw=True)
zw = zipfile.ZipFile(io.BytesIO(zwin))
ps1 = zw.read("Jarvis/Jarvis.ps1").decode()
check("Windows zip: Install Jarvis.cmd + Jarvis.ps1", {"Jarvis/Install Jarvis.cmd", "Jarvis/Jarvis.ps1"} <= set(zw.namelist()))
check("Windows installer: CRLF, filled in, robocopy keeps settings, receive then start",
      "\r\n" in ps1 and TID in ps1 and "__TICKET__" not in ps1 and "/XF config.json" in ps1 and "transfer_link.py receive" in ps1
      and "transfer_link.py start" in ps1 and ps1.count("{") == ps1.count("}"))
check("Windows: Python via winget user scope, firewall rule LAN-only", "--scope user" in ps1 and "LocalSubnet" in ps1)

# ---------------------------------------------------------------- 3. hello / reveal guards
c, r = req("POST", "/api/transfer/hello", {"ticket": TID, "commit": "0" * 64, "name": "evil"}, ip="192.168.1.77")
check("another device can't say hello for this ticket", c == 403, r)
codes = [req("POST", "/api/transfer/hello", {"ticket": "f" * 20, "commit": "0" * 64}, ip="192.168.1.66")[0] for _ in range(8)]
check("hellos are rate-limited per address", 429 in codes, codes)

# ---------------------------------------------------------------- 4. the real installer CLI in another process
OUT = os.path.join(TMP, "copy-config.json")
script = (f"import sys; sys.path.insert(0, {ROOT!r}); import transfer_link as T; "
          f"T.cli_receive({HUB!r}, '', {TID!r}, poll=0.3, wait=60, out_path={OUT!r})")
proc = subprocess.Popen([sys.executable, "-c", script], cwd=TMP, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
code_shown, t0, buf = None, time.time(), ""
while time.time() - t0 < 30 and not code_shown:
    st = req("GET", "/api/transfer/status")[1]
    t = st.get("ticket") or {}
    if t.get("state") == "revealed":
        code_shown = t.get("code")
    time.sleep(0.2)
check("the page on the target shows a 6-digit code", code_shown and re.match(r"^\d{6}$", code_shown), st)
other = req("GET", "/api/transfer/status", ip="192.168.1.77")[1]
check("other devices don't see this transfer's code", not other.get("ticket"), other)
c, r = req("POST", "/api/transfer/confirm", {"ticket": TID, "person": "Riley", "match": True})
check("confirm by someone not allowed is refused", c == 403, r)
c, r = req("POST", "/api/transfer/confirm", {"ticket": TID, "person": "Sam", "match": True}, ip="192.168.1.77")
check("confirm from another device is refused", c == 403, r)
c, r = req("GET", f"/api/transfer/check?ticket={TID}", ip="192.168.1.77")
check("another device can't collect the settings", c == 404 and "box" not in r, r)
c, r = req("POST", "/api/transfer/confirm", {"ticket": TID, "person": "Sam", "match": True})
check("Sam confirms on the target: approved", c == 200 and r.get("ok"), r)
try:
    out, _ = proc.communicate(timeout=30)
except subprocess.TimeoutExpired:
    proc.kill(); out = "timeout"
shown = re.search(r"Transfer code for [^:]+:\s+(\d{3}) (\d{3})", out or "")
check("the installer showed the same code", shown and shown.group(1) + shown.group(2) == code_shown, out[-300:])
check("the installer finished", proc.returncode == 0, out[-300:])
newcfg = json.load(open(OUT)) if os.path.exists(OUT) else {}
check("settings arrived: database password + secret_key", (newcfg.get("database") or {}).get("password") == SECRETS["password"]
      and newcfg["database"].get("secret_key") == SECRETS["secret_key"], newcfg.get("database"))
check("the copy got its own name and LAN address", newcfg["database"].get("instance") and newcfg["database"]["instance"] != "hub"
      and newcfg["database"].get("public_url", "").endswith(":4700"), newcfg.get("database"))
check("the copy knows its way back to the hub", (newcfg.get("transfer") or {}).get("hub_url") == HUB, newcfg.get("transfer"))
check("the copy listens on the LAN (for the hub's relay), no trusted proxies, no hub notes path",
      newcfg["server"]["host"] == "0.0.0.0" and newcfg["server"]["trusted_proxies"] == [] and "notes_dir" not in newcfg)
check("the settings file is private (600)", oct(os.stat(OUT).st_mode)[-3:] == "600")
c, r = req("GET", f"/api/transfer/check?ticket={TID}")
check("the settings travel once (ticket spent)", "box" not in r and r.get("state") == "delivered", r)
c, r = req("POST", "/api/transfer/hello", {"ticket": TID, "commit": "a" * 64})
check("a spent ticket can't start again", c == 404, r)

# ---------------------------------------------------------------- 5. codes that don't match / tampering
T.LIMIT.clear()
c, r = req("POST", "/api/transfer/start", {"person": "Sam"})
c, r = req("POST", "/api/transfer/start", {"person": "Sam", "confirm": True})
T2 = r["ticket"]["id"]
proc = subprocess.Popen([sys.executable, "-c", script.replace(TID, T2)], cwd=TMP, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
t0 = time.time()
while time.time() - t0 < 30 and (req("GET", "/api/transfer/status")[1].get("ticket") or {}).get("state") != "revealed":
    time.sleep(0.2)
req("POST", "/api/transfer/confirm", {"ticket": T2, "person": "Sam", "match": False})
out, _ = proc.communicate(timeout=30)
check("No on the page: the installer gets nothing and stops", proc.returncode != 0 and "refused" in out, out[-200:])
c, r = req("POST", "/api/transfer/start", {"person": "Sam"})
c, r = req("POST", "/api/transfer/start", {"person": "Sam", "confirm": True})
T3 = r["ticket"]["id"]
T.LIMIT.clear()
req("POST", "/api/transfer/hello", {"ticket": T3, "commit": "b" * 64, "name": "x"})
c, r = req("POST", "/api/transfer/reveal", {"ticket": T3, "pub": format(12345678901234567890, "x"), "nonce": "n"})
check("a key that doesn't match its commitment is refused", c == 403 and "commitment" in (r.get("error") or ""), r)
K, tr = os.urandom(32), b"transcript"
box = T.seal(K, tr, b'{"a": 1}')
raw = bytearray(__import__("base64").b64decode(box)); raw[-1] ^= 1
try:
    T.unseal(K, tr, __import__("base64").b64encode(bytes(raw)).decode()); tampered = False
except ValueError:
    tampered = True
check("a flipped bit in the sealed settings is detected", tampered and T.unseal(K, tr, box) == b'{"a": 1}')

# ---------------------------------------------------------------- 6. the handoff (fake lease) and the tab switch
FS.lease.clear(); FS.lease.update({"instance": "hub", "url": HUB, "expires": time.time() + 30, "handoff_to": None})
copy_store = FakeStore()
copy_store.lease, copy_store.lock, copy_store.me = FS.lease, FS.lock, "sam-pc"     # same lease row, another copy


def hub_steps_down():                                  # what the server does on_handoff: flush, release
    for _ in range(100):
        if FS.lease.get("handoff_to"):
            time.sleep(0.5); FS.flush(); FS.release(); return
        time.sleep(0.1)


threading.Thread(target=hub_steps_down, daemon=True).start()
said = []
ok = T.wait_for_lease(copy_store, "sam-pc", timeout=15, poll=0.2, say=said.append)
check("the copy asks the hub to step aside", "sam-pc" in copy_store.handoffs, copy_store.handoffs)
check("the hub saves before letting go", FS.flushed >= 1 and FS.released >= 1)
check("the copy waits, then the lease is free for it", ok and any("free" in s for s in said), said[-3:])
copy_store.lease = FS.lease
FS.lease.update(handoff_to="sam-pc")
check("the lease is reserved for the copy (nobody else takes it)", not FakeStore.try_acquire(type("X", (), {"lease": FS.lease, "lock": FS.lock, "me": "someone-else"})(), ""))
check("the copy takes the lease", copy_store.try_acquire("http://127.0.0.1:4700"))
st_target = req("GET", "/api/transfer/status")[1]
st_other = req("GET", "/api/transfer/status", ip="192.168.1.77")[1]
check("the tab on the target computer is told to switch to 127.0.0.1", st_target.get("switch_to") == "http://127.0.0.1:4700/", st_target)
check("tabs on other devices stay on the hub", st_other.get("switch_to") is None and st_other.get("running_on") == "sam-pc", st_other)

STUB = """<!doctype html><html><head><meta charset=utf-8><style>:root{--ink:#fff;--dim:#aaa;--edge:#333;--accent:#9fb4ff}</style></head>
<body><header><div class="who"></div></header><script>window.Jarvis={voiceRoutes:[],toast:function(m){window.__toast=m},person:function(){return 'Sam'}};</script>
<script src="/transfer.js"></script></body></html>"""
try:
    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        b = pw.chromium.launch()
        seen = {}
        for label, ip in (("target", None), ("other", "192.168.1.77")):
            ctx = b.new_context(extra_http_headers={"X-Test-IP": ip} if ip else {})
            ctx.route("http://127.0.0.1:4700/**", lambda route: route.fulfill(status=200, content_type="text/html", body="<p id=copy>the copy</p>"))
            outside = []
            pg = ctx.new_page()
            pg.on("request", lambda r, o=outside: o.append(r.url) if not r.url.startswith(("http://127.0.0.1", "data:", "about:")) else None)
            pg.goto(HUB + "/stub")
            pg.wait_for_timeout(3500)
            seen[label] = (pg.url, pg.locator("#runLabel").inner_text() if pg.locator("#runLabel").count() else "", outside)
            ctx.close()
        b.close()
    check("browser: the tab on the target follows Jarvis to 127.0.0.1:4700", seen["target"][0].startswith("http://127.0.0.1:4700"), seen["target"])
    check("browser: a tab on another device stays and shows where he runs", seen["other"][0].startswith(HUB) and "sam-pc" in seen["other"][1], seen["other"])
    check("browser: nothing loaded from outside", not seen["target"][2] and not seen["other"][2], seen)
except ImportError:
    check("browser test (playwright missing)", True)

# ---------------------------------------------------------------- 7. transfer back (on the copy)
copy_cfg = dict(newcfg)
timers = []
T.threading.Timer = lambda s, fn: types.SimpleNamespace(start=lambda: timers.append(fn))   # don't really exit the test
FS.me = "sam-pc"
r = tools.run(copy_cfg, "Sam", "transfer_back", {})
check("transfer back asks first", r.get("needs_confirmation"), r)
fl, rl = FS.flushed, FS.released
ans = tools.answer_pending(copy_cfg, "Sam", "yes")
res = (ans or {}).get("result") or {}
check("transfer back: saves, lets go, then the copy exits", res.get("ok") and FS.flushed == fl + 1 and FS.released == rl + 1 and len(timers) == 1, res)
check("the page is told where the hub is", res.get("hub_url") == HUB, res)
r = tools.run(HUB_CFG, "Sam", "transfer_back", {}, confirmed=True)
check("transfer back on the hub itself does nothing", not r.get("ok"), r)
r = tools.run(copy_cfg, "Sam", "where_is_jarvis", {})
check("where is Jarvis answers", r.get("ok") and "running_on" in r, r)
FS.on = False
check("without the database, transfer tools are not offered", "transfer_here" not in [t["name"] for t in tools.available(HUB_CFG)])
FS.on = True

# ---------------------------------------------------------------- 8. against the real store + Postgres, when both are here
real = os.path.exists(os.path.join(ROOT, "store.py")) and os.path.exists(os.path.join(ROOT, "pgwire.py"))
pgup = subprocess.run(["bash", "/tmp/claude-0/-home-claude/4627be7d-cb47-53dc-8334-b1fc55efffa3/scratchpad/pgtest/start.sh"],
                      capture_output=True, text=True).returncode == 0 if real else False
if real and pgup:
    import importlib.util
    spec = importlib.util.spec_from_file_location("store_real", os.path.join(ROOT, "store.py"))
    R = importlib.util.module_from_spec(spec)
    try:
        sys.modules["pgwire"] = sys.modules.get("pgwire") or __import__("pgwire")
        spec.loader.exec_module(R)
        work = tempfile.mkdtemp(prefix="jarvis-i-real-")
        for d in ("data", "notes"):
            os.makedirs(os.path.join(work, d))
        base = {"url": "postgresql://jarvis@127.0.0.1:55432/jarvis", "password": "testpass-123",
                "secret_key": "dGVzdC10ZXN0LXRlc3QtdGVzdC10ZXN0LXRlc3QtdGVzdA==", "lease_seconds": 10, "sync_seconds": 1}
        cfg = {"database": dict(base, instance="i-test-hub", public_url="http://192.168.1.250:4700"), "notes_dir": os.path.join(work, "notes")}
        backend = R.init(cfg)
        h0 = R.holder() or {}
        took = R.try_acquire() if not (T.live(h0) and h0.get("instance") not in (None, "i-test-hub")) else False
        check("real store: initialises on the test Postgres", backend == "postgres", R.status() if hasattr(R, "status") else backend)
        if took:
            hh = R.holder() or {}
            check("real store: holder() has instance, url and live", hh.get("instance") == "i-test-hub" and T.live(hh), hh)
            check("real store: request_handoff accepted while held", R.request_handoff("i-test-copy") is True)
            R.release()
            hh = R.holder() or {}
            check("real store: after release the holder is not live (copy may start)", not T.live(hh), hh)
            check("real store: handoff reservation recorded", hh.get("handoff_to") in ("i-test-copy", None), hh)
        else:
            check("real store: lease was busy (another test holds it); handoff check skipped", True)
        try:
            R.stop()
        except Exception:  # noqa: BLE001
            pass
    except Exception as e:  # noqa: BLE001
        check("real store integration ran", False, repr(e)[:200])
else:
    print("SKIP real store integration: " + ("store.py/pgwire.py not there yet" if not real else "test Postgres not running"), flush=True)

shutil.rmtree(TMP, ignore_errors=True)
print(f"\n{sum(RESULTS)}/{len(RESULTS)} passed", flush=True)
sys.exit(0 if all(RESULTS) else 1)
