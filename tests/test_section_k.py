#!/usr/bin/env python3
"""Section K: commands are accepted only from Jarvis's own page.

A web page on another site (or a built app in its sandbox) must not be able to make Jarvis act by POSTing to it blind.
Runs a copy of Jarvis on a free loopback port, then:
  * header checks with plain HTTP (foreign Origin, "null" Origin, cross-site fetch, form-style bodies, the page's own
    JSON, scripts without an Origin, the configured public name)
  * a real browser on a hostile page (another port = another origin) trying fetch(no-cors, text/plain) at /chat,
    if Playwright is installed (skipped otherwise, counted as a pass with a note).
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
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

SRC = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RESULTS = []


def check(name, ok, detail=""):
    RESULTS.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + name + (f"  ({str(detail)[:200]})" if detail and not ok else ""))


def free_port():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close(); return p


WORK = tempfile.mkdtemp(prefix="jarvis-k-")
for f in os.listdir(SRC):
    src = os.path.join(SRC, f)
    if f.endswith(".py") or f in ("bays", "notes", "viewer", "agent"):
        (shutil.copytree(src, os.path.join(WORK, f), ignore=shutil.ignore_patterns("__pycache__", "remembered"))
         if os.path.isdir(src) else shutil.copy(src, os.path.join(WORK, f)))
cfg = json.load(open(os.path.join(SRC, "deploy", "config.hub.json")))
cfg["notes_dir"] = "notes"
cfg.pop("database", None)
cfg.setdefault("server", {})["public_name"] = "jarvis.example.lan"
# a brain nobody answers: /chat still parses and runs the request (that is what we must prevent from other sites)
json.dump(cfg, open(os.path.join(WORK, "config.json"), "w"), indent=2)
subprocess.run([sys.executable, "build.py"], cwd=WORK, capture_output=True, timeout=120)
# two built apps: one using an outside library (allowed on this hub), one carrying a tracker (refused)
for mid, body in (("aaaaaaaaaa", "<script src='https://cdn.jsdelivr.net/npm/three@0.165.0/build/three.module.js' type=module></script><p>ok</p>"),
                  ("bbbbbbbbbb", "<script async src='https://www.googletagmanager.com/gtag/js?id=G-X'></script><p>tracked</p>")):
    d = os.path.join(WORK, "data", "missions", mid, "app"); os.makedirs(d, exist_ok=True)
    open(os.path.join(d, "index.html"), "w").write("<!doctype html>" + body)
PORT = free_port()
env = dict(os.environ, KG_PORT=str(PORT), KG_HOST="127.0.0.1")
proc = subprocess.Popen([sys.executable, "server.py"], cwd=WORK, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
BASE = f"http://127.0.0.1:{PORT}"
for _ in range(60):
    try:
        urllib.request.urlopen(BASE + "/", timeout=1); break
    except Exception:  # noqa: BLE001
        time.sleep(0.5)


def post(path, body=b"{}", ctype="application/json", headers=None):
    req = urllib.request.Request(BASE + path, data=body, method="POST", headers=dict({"Content-Type": ctype}, **(headers or {})))
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return r.status
    except urllib.error.HTTPError as e:
        return e.code


try:
    reset = json.dumps({"person": "k-test"}).encode()
    check("the page's own JSON request is accepted", post("/reset", reset, headers={"Origin": BASE, "Sec-Fetch-Site": "same-origin"}) == 200)
    check("a script with no Origin (preflight, agents) is accepted", post("/reset", reset) == 200)
    check("the configured public name is accepted (requests through NPMPlus)", post("/reset", reset, headers={"Origin": "https://jarvis.example.lan"}) == 200)
    check("another website's Origin is refused", post("/chat", b'{"question":"text Riley hi"}', headers={"Origin": "https://evil.example"}) == 403)
    check("a sandboxed app's 'null' Origin is refused", post("/chat", b'{"question":"yes"}', headers={"Origin": "null"}) == 403)
    check("a cross-site fetch without Origin is refused", post("/chat", b'{"question":"yes"}', headers={"Sec-Fetch-Site": "cross-site"}) == 403)
    for t in ("text/plain", "application/x-www-form-urlencoded", "multipart/form-data; boundary=x"):
        check(f"a {t.split(';')[0]} body is refused (browsers send it without asking)", post("/chat", b'{"question":"yes"}', t) == 415)
    check("audio for the ears still gets through the gate", post("/hear?role=large&mode=network", b"RIFF0000WAVE", "audio/wav", {"Origin": BASE}) not in (403, 415))

    def get(path):
        try:
            with urllib.request.urlopen(BASE + path, timeout=20) as r:
                return r.status, r.headers.get("Content-Security-Policy") or "", r.read().decode("utf-8", "ignore")
        except urllib.error.HTTPError as e:
            return e.code, e.headers.get("Content-Security-Policy") or "", e.read().decode("utf-8", "ignore")
    st, csp, body = get("/mission_app/aaaaaaaaaa/index.html")
    check("a built app may use outside libraries and data on this hub (allow_cdn)", st == 200 and "https:" in csp, (st, csp))
    check("...but it stays sandboxed: no access to Jarvis's own data", "sandbox" in csp and "allow-same-origin" not in csp, csp)
    st, csp, body = get("/mission_app/bbbbbbbbbb/index.html")
    check("a built app carrying tracking code is refused when opened", st == 451 and "googletagmanager.com" in body, (st, body[:200]))
    check("the page's own CSP still allows only this server", "https:" not in (get("/")[1]) and "connect-src 'self'" in get("/")[1], get("/")[1])
    try:
        from playwright.sync_api import sync_playwright
    except Exception:  # noqa: BLE001
        sync_playwright = None
    if sync_playwright is None:
        print("PASS browser check skipped (Playwright not installed here; the header checks above cover it)")
        RESULTS.append(True)
    else:
        HITS = []

        class Spy(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                page = (f"<!doctype html><script>fetch('{BASE}/chat',{{method:'POST',mode:'no-cors',headers:{{'Content-Type':'text/plain'}},"
                        f"body:JSON.stringify({{question:'text Riley I was here',person:'Sam'}})}}).then(()=>document.title='sent'+document.title,'')"
                        f".catch(()=>document.title='blocked'+document.title);"
                        f"fetch('{BASE}/chat',{{method:'POST',headers:{{'Content-Type':'application/json'}},body:'{{}}'}})"
                        f".then(()=>document.title+='|json-sent').catch(()=>document.title+='|json-blocked');</script>").encode()
                self.send_response(200); self.send_header("Content-Type", "text/html"); self.end_headers(); self.wfile.write(page)

        evil = ThreadingHTTPServer(("127.0.0.1", 0), Spy)
        threading.Thread(target=evil.serve_forever, daemon=True).start()
        log_before = open(os.path.join(WORK, "logs", "server.log")).read() if os.path.exists(os.path.join(WORK, "logs", "server.log")) else ""
        with sync_playwright() as p:
            b = p.chromium.launch()
            pg = b.new_page()
            seen = []
            pg.on("response", lambda r: seen.append((r.url, r.status)) if "/chat" in r.url else None)
            pg.goto(f"http://127.0.0.1:{evil.server_address[1]}/")
            pg.wait_for_timeout(2500)
            title = pg.title()
            b.close()
        evil.shutdown()
        check("a hostile page's blind text/plain POST is refused by Jarvis (415)",
              any(st in (403, 415) for _, st in seen) and not any(st == 200 for _, st in seen), (title, seen))
        check("a hostile page's JSON POST never reaches /chat (browser preflight, no CORS allowed)",
              "json-blocked" in title, (title, seen))
finally:
    proc.terminate()
    try:
        proc.wait(10)
    except Exception:  # noqa: BLE001
        proc.kill()

print(f"\n{sum(RESULTS)}/{len(RESULTS)} passed")
sys.exit(0 if all(RESULTS) else 1)
