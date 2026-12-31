#!/usr/bin/env python3
"""Section BC: the hub inside Hearth for Mac (standalone.py, hub_home.py). The program's folder can't be written to, what is kept is in a folder of its own,
only the app gets in, and the hub ends with the app. The brain is played by this file.

    python3 tests/test_section_bc.py
"""
import hashlib
import json
import os
import secrets
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

SRC = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORK = tempfile.mkdtemp(prefix="hearth-bc-")
CODE, HOME = os.path.join(WORK, "App", "hub"), os.path.join(WORK, "Application Support", "Hub")
RESULTS, RUNNING = [], []
OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def alone():
    """The hub inside the app listens at fixed ports (4728 to 4749), so the tests that start one take turns, also when many run side by side."""
    import fcntl
    f = open(os.path.join("/tmp", f"hearth-mac-tests-{os.getuid()}.lock"), "w")
    fcntl.flock(f, fcntl.LOCK_EX)
    return f


TURN = alone()


def check(name, ok, detail=""):
    RESULTS.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + name + (f"  ({str(detail)[:900]})" if detail and not ok else ""), flush=True)


class Brain(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def answer(self, d):
        b = json.dumps(d).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        self.answer({"object": "list", "data": [{"id": "small-one"}]})

    def do_POST(self):
        self.rfile.read(int(self.headers["Content-Length"]))
        self.answer({"choices": [{"index": 0, "message": {"role": "assistant", "content": "The blue lamp."}, "finish_reason": "stop"}], "usage": {}})


brain = ThreadingHTTPServer(("127.0.0.1", 0), Brain)
threading.Thread(target=brain.serve_forever, daemon=True).start()


def start(key, home=HOME, name="Sam", deaf=False, back=None, **env):
    old = signal.pthread_sigmask(signal.SIG_BLOCK, [signal.SIGTERM] if deaf else [])
    p = subprocess.Popen([sys.executable, "-B", os.path.join(CODE, "standalone.py"), "--home", home], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                         stderr=open(os.path.join(WORK, "err.txt"), "ab"), text=True, cwd="/", env=dict(os.environ, **env))
    RUNNING.append(p)
    signal.pthread_sigmask(signal.SIG_SETMASK, old)
    p.stdin.write(json.dumps({"key": key, "name": name, **({"back": back} if back is not None else {})}) + "\n")
    p.stdin.flush()
    return p


def ready(p):
    for line in p.stdout:
        if line.startswith("HEARTH "):
            threading.Thread(target=p.stdout.read, daemon=True).start()
            return json.loads(line[7:])
    return None


def ask(port, path, key=None, body=None, cookie=None, **headers):
    h = dict(headers)
    if key:
        h["Authorization"] = "Bearer " + key
    if cookie:
        h["Cookie"] = "other=1; jv_s=" + cookie
    if body is not None:
        h["Content-Type"] = "application/json"
    r = urllib.request.Request(f"http://127.0.0.1:{port}{path}", data=json.dumps(body).encode() if body is not None else None, headers=h)
    try:
        with OPENER.open(r, timeout=40) as a:
            return a.status, a.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()


def picture(folder):
    out = {}
    for d, _, fs in os.walk(folder):
        for f in fs:
            p = os.path.join(d, f)
            out[os.path.relpath(p, folder)] = hashlib.sha256(open(p, "rb").read()).hexdigest()
    return out


def writable(folder, yes):
    for d, _, fs in os.walk(folder):
        for f in fs:
            os.chmod(os.path.join(d, f), 0o644 if yes else 0o444)
        os.chmod(d, 0o755 if yes else 0o555)


def ends(p, secs=10):
    try:
        return p.wait(secs)
    except subprocess.TimeoutExpired:
        return None


try:
    shutil.copytree(SRC, CODE, ignore=shutil.ignore_patterns(".git", "tests", "releases", "__pycache__", "config.json", "brain-index.json", "graph-data.js", "data", "logs", "notes"))
    writable(CODE, False)
    before = picture(CODE)
    KEY = secrets.token_urlsafe(32)

    # ---- the first start
    p = start(KEY)
    r = ready(p)
    check("it says where it is once it can be asked", bool(r) and r["port"] in range(4730, 4750) and r["version"] == open(os.path.join(SRC, "VERSION")).read().strip(), r)
    if not r:
        print(open(os.path.join(WORK, "err.txt")).read()[-3000:])
        sys.exit(1)
    port = r["port"]
    check("... and that nothing is set up yet", r["new"] is True)
    check("the folder is this person's alone", stat.S_IMODE(os.stat(HOME).st_mode) == 0o700 and not os.stat(os.path.join(HOME, "config.json")).st_mode & 0o077)
    cfg = json.load(open(os.path.join(HOME, "config.json")))
    check("no example machine of the server's template is left but the empty place for the brain", all("192.0.2." not in b["base_url"] for k, b in cfg["brains"].items() if k != "network") and "192.0.2." not in json.dumps({k: v for k, v in cfg.items() if k != "brains"}), cfg)
    check("the hub doesn't use the Mac by itself", cfg["osctl"] == {"enabled": False})

    # ---- who gets in
    for what, kw in {"nothing": {}, "a wrong secret": {"key": secrets.token_urlsafe(32)}, "a wrong cookie": {"cookie": secrets.token_urlsafe(32)},
                     "the right secret under another name": {"key": KEY, "Host": "evil.example.com"}, "an empty one": {"Authorization": "Bearer "}}.items():
        got = [ask(port, path, **kw)[0] for path in ("/", "/api/v1/hello", "/graph-data.js", "/v8/graph-data.js", "/settings", "/frontdoor/api/setup")]
        check(f"with {what} nothing is answered", got == [403] * 6, got)
    check("... nor changed", ask(port, "/frontdoor/api/assistant", body={"name": "Eve"})[0] == 403 and ask(port, "/chat", body={"question": "hello"})[0] == 403)
    check("the app gets in with its secret", ask(port, "/api/v1/hello", KEY)[0] == 200)
    code, page = ask(port, "/", cookie=KEY)
    check("... and its page with the cookie", code == 200 and b"/v8/guard.js" in page, code)
    check("another website can't use the cookie", ask(port, "/v8/graph-data.js", cookie=KEY, **{"Sec-Fetch-Site": "cross-site", "Sec-Fetch-Mode": "no-cors"})[0] == 403
          and ask(port, "/chat", cookie=KEY, body={"question": "hi"}, Origin="https://evil.example.com")[0] == 403)
    hello = json.loads(ask(port, "/api/v1/hello", KEY)[1])
    check("it is Hearth, and nobody's family", hello["assistant"]["name"] == "Hearth" and hello["family"] is False, hello)
    check("the notes are drawn from the folder", b"Welcome" in ask(port, "/v8/graph-data.js", KEY)[1] and b"Welcome" in ask(port, "/graph-data.js", KEY)[1] and os.path.isfile(os.path.join(HOME, "graph-data.js")))
    have = json.loads(ask(port, "/api/setup", KEY)[1])
    check("moving to another machine and updating itself are not there", ask(port, "/api/transfer/status", KEY)[0] == 404 or "transfer" not in json.dumps(have.get("loaded", "")), have)

    # ---- the settings, and a new start
    check("the settings are open without a passcode: only the app gets that far", ask(port, "/frontdoor/api/setup", KEY)[0] == 200)
    place = f"http://127.0.0.1:{brain.server_port}/v1"
    code, got = ask(port, "/frontdoor/api/brain-models", KEY, {"where": "home", "url": place})
    check("the models at an address are listed", code == 200 and json.loads(got)["models"] == ["small-one"], got)
    code, got = ask(port, "/frontdoor/api/brain", KEY, {"where": "home", "url": place, "model": "small-one"})
    check("one is chosen, and the hub says that it starts again", code == 200 and json.loads(got)["restarts"] is True, got)
    check("... which it leaves to the app", ends(p) is not None)
    KEY2 = secrets.token_urlsafe(32)
    p = start(KEY2)
    r = ready(p)
    check("it comes back at the same address, set up", r and r["port"] == port and r["new"] is False, r)
    check("the old secret is worth nothing any more", ask(port, "/api/v1/hello", KEY)[0] == 403 and ask(port, "/api/v1/hello", KEY2)[0] == 200)
    code, got = ask(port, "/api/v1/messages", KEY2, {"text": "Which lamp do I like?", "client_id": "bc-000001"})
    check("it answers", code == 200 and "The blue lamp." in got.decode(), got)
    code, got = ask(port, "/api/v1/lists", KEY2, {"kind": "todo", "action": "add", "text": "buy a bulb"})
    check("the list is kept", code == 200 and b"buy a bulb" in got, got)

    # ---- one at a time, and never without the app
    other = start(secrets.token_urlsafe(32))
    check("a second one in the same folder refuses", ends(other, 30) == 3 and ask(port, "/api/v1/hello", KEY2)[0] == 200)
    p.stdin.close()
    check("the app quits, and the hub ends with it", ends(p) is not None)
    p = start(KEY, deaf=True)
    r = ready(p)
    check("the list and the talk are still there", b"buy a bulb" in ask(port, "/api/v1/lists", KEY)[1] and b"Which lamp" in ask(port, "/api/v1/messages", KEY)[1])
    p.stdin.close()
    check("it ends with the app also when it was started with signals switched off", ends(p, 2) is not None)
    for what, line in {"no key": "{}\n", "a short key": '{"key": "abc"}\n', "nonsense": "hello\n", "nothing": ""}.items():
        q = subprocess.run([sys.executable, "-B", os.path.join(CODE, "standalone.py"), "--home", os.path.join(WORK, "no")], input=line, capture_output=True, text=True, timeout=30)
        check(f"with {what} it doesn't start", q.returncode == 2 and not os.path.exists(os.path.join(WORK, "no")), q.stderr)

    # ---- the app itself
    after = picture(CODE)
    check("nothing was written into the program's folder", before == after, sorted(set(before.items()) ^ set(after.items()))[:8])
    errors = open(os.path.join(WORK, "err.txt")).read()
    check("nothing went wrong on the way", "Traceback" not in errors and "not loaded" not in errors, errors[-1500:])

    # ---- an update: the program's folder is another one, what is kept is the same
    kept = lambda: {k: v for k, v in picture(HOME).items() if k.startswith("notes/")}      # noqa: E731
    open(os.path.join(HOME, "notes", "Mine.md"), "w").write("# Mine\n\nThe spare key is under the pot.\n")
    c = json.load(open(os.path.join(HOME, "config.json")))
    gone = next(k for k, v in c.items() if isinstance(v, dict) and k not in ("brains", "profiles", "server", "osctl", "bays", "app", "brain_aliases", "web"))
    del c[gone]
    c["mine"] = {"stays": True}
    block, inner = next((k, s) for k, v in c.items() if k == "web" for s in v)
    del c[block][inner]
    json.dump(c, open(os.path.join(HOME, "config.json"), "w"))
    notes = kept()
    check("without an update there are no copies", not os.path.exists(os.path.join(HOME, "before-updates")))
    writable(CODE, True)
    shutil.rmtree(CODE)                                   # as the updater does: the whole app is replaced
    shutil.copytree(SRC, CODE, ignore=shutil.ignore_patterns(".git", "tests", "releases", "__pycache__", "config.json", "brain-index.json", "graph-data.js", "data", "logs", "notes"))

    def updated(to):
        open(os.path.join(CODE, "VERSION"), "w").write(to + "\n")
        q = start(KEY)
        return q, ready(q)
    p, r = updated("9.0.0")
    check("the new version starts, set up, at the same address", r and r["version"] == "9.0.0" and r["new"] is False and r["port"] == port, r)
    now = json.load(open(os.path.join(HOME, "config.json")))
    check("the settings are as they were, and what the new version adds is there", gone in now and inner in now[block] and {k: now[k] for k in c if k != block} == {k: c[k] for k in c if k != block}
          and {s: now[block][s] for s in c[block]} == c[block], (gone, block, inner))
    check("the notes, the list and the talk are kept", kept() == notes and b"buy a bulb" in ask(port, "/api/v1/lists", KEY)[1] and b"Which lamp" in ask(port, "/api/v1/messages", KEY)[1])
    copies = os.listdir(os.path.join(HOME, "before-updates"))
    first = os.path.join(HOME, "before-updates", copies[0])
    check("a copy from before is there: the settings, the notes, the data", len(copies) == 1 and json.load(open(os.path.join(first, "config.json"))) == c
          and os.path.isfile(os.path.join(first, "notes", "Mine.md")) and os.path.isdir(os.path.join(first, "data")), copies)
    p.stdin.close()
    ends(p)
    for n in range(1, 5):
        p, r = updated(f"9.0.{n}")
        p.stdin.close()
        ends(p)
        time.sleep(1.1)
    copies = sorted(os.listdir(os.path.join(HOME, "before-updates")))
    # going back to before an update, and forward again
    place = os.path.join(HOME, "before-updates")
    to = sorted(os.listdir(place))[0]
    open(os.path.join(place, to, "notes", "Then.md"), "w").write("# Then\n")
    open(os.path.join(HOME, "notes", "Since.md"), "w").write("# Since\n\nWritten after the update.\n")
    here = lambda f: os.path.isfile(os.path.join(HOME, "notes", f))      # noqa: E731
    for bad in ("../notes", "nowhere", "", ".", 7, to + "/..", to + ".part"):
        q = start(KEY, back=bad)
        check(f"it doesn't go back to {bad!r}, and changes nothing", ends(q, 30) == 1 and here("Since.md") and not here("Then.md") and to in os.listdir(place))
    p = start(KEY, back=to)
    r = ready(p)
    check("it goes back: what is kept is what it was", r and here("Then.md") and here("Mine.md") and not here("Since.md") and r["version"] == "9.0.4", r)
    check("... and it answers, with the list and the talk of then", b"buy a bulb" in ask(r["port"], "/api/v1/lists", KEY)[1] and b"Which lamp" in ask(r["port"], "/api/v1/messages", KEY)[1])
    copies = sorted(os.listdir(place))
    check("how it was before going back is kept as well, and only that is new", copies[-1].endswith("before going back") and os.path.isfile(os.path.join(place, copies[-1], "notes", "Since.md"))
          and sum(c.endswith("before going back") for c in copies) == 1 and to in copies, copies)
    p.stdin.close()
    ends(p)
    p = start(KEY, back=copies[-1])
    r = ready(p)
    check("going back can be undone", r and here("Since.md") and not here("Then.md"), r)
    p.stdin.close()
    ends(p)
    many = [start(KEY, home=os.path.join(WORK, f"at-once-{i}")) for i in range(4)]
    ports = [(ready(x) or {}).get("port") for x in many]
    check("several that start at the same moment each get a port of their own", None not in ports and len(set(ports)) == 4, ports)
    for x in many:
        x.stdin.close()
    for x in many:
        ends(x)
    os.mkdir(os.path.join(HOME, ".going-back"))            # the power went after the settings and before the notes
    os.mkdir(os.path.join(HOME, ".going-back", "notes"))
    open(os.path.join(HOME, ".going-back", "notes", "Rest.md"), "w").write("# Rest\n")
    p = start(KEY)
    r = ready(p)
    check("half of it done is finished at the next start", r and here("Rest.md") and not here("Since.md") and not os.path.exists(os.path.join(HOME, ".going-back")), r)
    p.stdin.close()
    ends(p)
    copies = sorted(os.listdir(place))
    check("the last three copies are kept, and the one that was needed", len(copies) in (3, 4), copies)

    # ---- a server, as before
    q = subprocess.run([sys.executable, "-c", "import hub_home as h; print(h.HOME == h.CODE, h.IN_APP, h.graph() == h.os.path.join(h.CODE, 'viewer', 'graph-data.js'))"],
                       cwd=SRC, capture_output=True, text=True, env={k: v for k, v in os.environ.items() if not k.startswith("HEARTH_")})
    check("on a server everything stays in the hub's own folder", q.stdout.strip() == "True False True", q.stdout + q.stderr)
finally:
    for p in RUNNING:
        if p.poll() is None:
            p.kill()
    writable(CODE, True) if os.path.isdir(CODE) else None
    shutil.rmtree(WORK, ignore_errors=True)

print(f"\n{sum(RESULTS)}/{len(RESULTS)} passed")
sys.exit(0 if all(RESULTS) else 1)
