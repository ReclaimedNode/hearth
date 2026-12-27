#!/usr/bin/env python3
"""Self-test AR: a public demo hub (2.4.0), and the Workshop's saved builds. A real sign-in and a real hub with a stand-in brain, asked the way a web proxy on the
same machine asks.

  * nobody is at home there: no visitor without a name from the proxy, no other address, no plain http
  * only the app's own addresses; no page, no settings, no setup codes, no other tool
  * a method or a request that nothing here handles gets a plain answer, not Python's error page
  * so much for each visitor and for all of them; wrong passphrases shut out only whoever typed them
  * a hub with anything real in it is no demo, and does not start as one; the nightly emptying touches nothing else
  * a saved build can be thrown away; the self-check's lamps are

    python3 tests/test_section_ar.py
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
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

SRC = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [SRC, os.path.join(SRC, "deploy")]
RESULTS, PROCS = [], []
WORK = tempfile.mkdtemp(prefix="hearth-ar-")


def check(name, ok, detail=""):
    RESULTS.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + name + (f"  ({str(detail)[:500]})" if detail and not ok else ""), flush=True)


import demo_mode as DM  # noqa: E402
import family_setup as FS  # noqa: E402
import frontdoor as FD  # noqa: E402
import tools  # noqa: E402

TEMPLATE = json.load(open(os.path.join(SRC, "deploy", "config.hub.json")))
NAME = "demo.hearth.test"
clean = json.loads(json.dumps(TEMPLATE)); clean["server"].update(public_name=NAME, door_secret="x" * 30); clean["demo"] = True

# ================================================================ 1. what may be a demo
check("a freshly installed hub may be one", DM.problems(clean) == [], DM.problems(clean))
real = {"home_assistant": {"token": "ey123"}, "google": {"client_secret": "GOCSPX-1"}, "telegram": {"bot_token": "1:abc"}, "telephony": {"api_key": "key_1"}, "openai": {"api_key": "sk-1"},
        "database": {"password": "pw"}, "texts": {"imessage": {"token": "t"}}, "gpuwatch": {"token": "t"}, "mcp": {"servers": {"x": {"url": "http://x"}}},
        "app": {"outside_token": {"client_id": "a.access", "client_secret": "b"}}, "something_new": {"deep": [{"its_api_key": "abc"}]}}
bad = []
for k, v in real.items():
    c = json.loads(json.dumps(clean)); c[k] = {**(c.get(k) or {}), **v}
    if not DM.problems(c):
        bad.append(k)
c = json.loads(json.dumps(clean)); c["server"]["cloudflare_access"] = {"team_domain": "x"}
check("one key of somebody's real life in it and it may not, also one that nobody thought of", not bad and DM.problems(c), bad)
c = json.loads(json.dumps(clean)); c["brains"]["claude"]["api_key"] = "sk-ant-1"; c["app"]["push_relay"] = {"url": "https://push.example.org", "token": "hrl_1"}
check("a model's key and the push relay's are fine", DM.problems(c) == [], DM.problems(c))
check("... it needs a name of its own", [bool(DM.problems({**clean, "server": {"public_name": n}})) for n in ("", "hearth.example.com", "demo", "a b.com")] == [True] * 4)

# ================================================================ 2. a real one
def free_port():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close(); return p


SCRIPT, SEEN = [], []


class Brain(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_POST(self):
        SEEN.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
        b = json.dumps({"choices": [{"message": SCRIPT.pop(0) if SCRIPT else {"content": "Quite so, sir."}, "finish_reason": "stop"}]}).encode()
        self.send_response(200); self.send_header("Content-Type", "application/json"); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)


brain = ThreadingHTTPServer(("127.0.0.1", 0), Brain)
threading.Thread(target=brain.serve_forever, daemon=True).start()
HOME, DOOR, PORT, KEY = os.path.join(WORK, "hub"), free_port(), free_port(), "s" * 8 + os.urandom(16).hex()
os.makedirs(HOME)
for f in os.listdir(SRC):
    p = os.path.join(SRC, f)
    if f.endswith(".py") or f == "VERSION":
        shutil.copy(p, HOME)
    elif f in ("viewer", "agent", "workshop", "notes"):
        shutil.copytree(p, os.path.join(HOME, f), ignore=shutil.ignore_patterns("__pycache__", "vendor", "*.mp4", "*.webm"))
cfg = json.loads(json.dumps(clean)); cfg.pop("database", None)
cfg.update(brains={"network": {"base_url": f"http://127.0.0.1:{brain.server_address[1]}/v1", "model": "m", "api_key": "k", "stream": False, "all_tools": True}}, boot_brain="network",
           profiles={"network": {"label": "n"}}, reflex={}, people=["Guest"], vision={}, network={"models_lan_only": True}, owner=FS.owner_block({"id": "guest", "name": "Guest", "role": "adult"}, "adult", first=True))
cfg["server"].update(host="127.0.0.1", port=PORT, door_secret=KEY, front_port=DOOR, trusted_proxies=["127.0.0.1"], public_name=NAME)
CONF = os.path.join(HOME, "config.json")
json.dump(cfg, open(CONF, "w"))
subprocess.run([sys.executable, "build.py"], cwd=HOME, capture_output=True, timeout=120)
ENV = dict(os.environ, KG_HOST="127.0.0.1", KG_PORT=str(PORT))
json.dump({**cfg, "home_assistant": {"url": "http://192.168.1.5", "token": "real-one"}}, open(CONF, "w"))
p = subprocess.run([sys.executable, "server.py"], cwd=HOME, env=ENV, capture_output=True, text=True, timeout=60)
check("a demo that got something real connected does not start, and says what", p.returncode and "home_assistant.token" in p.stderr and "real-one" not in p.stderr, p.stderr[-300:])
json.dump(cfg, open(CONF, "w"))
hub = subprocess.Popen([sys.executable, "server.py"], cwd=HOME, env=ENV, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL); PROCS.append(hub)
os.makedirs(os.path.join(WORK, "door"))
fj = os.path.join(WORK, "door", "family.json")
json.dump({"family": "Demo", "demo": True, "public_name": NAME, "host": "127.0.0.1", "port": DOOR, "trusted_proxies": [], "masters": [], "phone_secret": "p" * 30,
           "members": [{"id": "guest", "name": "Guest", "role": "adult", "port": PORT, "secret": KEY}]}, open(fj, "w"))
store = FD.Store(FD.load_cfg(fj), fj)
PASS = FD.setup_code()
store.set_password("guest", FD.hash_secret(PASS), "test")


def door():
    p = subprocess.Popen([sys.executable, os.path.join(SRC, "frontdoor.py"), fj], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL); PROCS.append(p)
    return p


def req(method, path, body=None, token=None, ip="203.0.113.9", bare=False, **h):
    hd = {} if bare else {"Host": NAME, "Accept": "application/json", "X-Real-IP": ip, "X-Forwarded-Proto": "https"}
    if body is not None:
        hd["Content-Type"] = "application/json"
    if token:
        hd["Authorization"] = "Bearer " + token
    hd.update({k.replace("_", "-"): v for k, v in h.items()})
    c = http.client.HTTPConnection("127.0.0.1", DOOR, timeout=60)
    c.request(method, path, None if body is None else json.dumps(body) if not isinstance(body, bytes) else body, {k: v for k, v in hd.items() if v is not None})
    r = c.getresponse(); raw = r.read(); c.close()
    try:
        return r.status, json.loads(raw)
    except ValueError:
        return r.status, raw.decode("utf-8", "replace")


def sign_in(password=None, ip="203.0.113.9", **more):
    return req("POST", "/frontdoor/api/login", {"name": "Guest", "password": password or PASS, "app": {"device": "A phone"}, **more}, ip=ip)


try:
    d = door()
    for _ in range(120):
        try:
            if req("GET", "/")[0] == 200 and req("GET", "/frontdoor/health", bare=True)[1]["members"][0]["up"]:
                break
        except (OSError, TypeError, KeyError, IndexError):
            pass
        time.sleep(.25)
    st, r = sign_in()
    TOKEN = r.get("token")
    check("somebody from the internet signs in with the app", st == 200 and TOKEN, r)
    st, r = req("GET", "/api/v1/hello", token=TOKEN)
    check("... and is let through to the hub, which offers no key for away from home", st == 200 and r["person"] == "Guest" and not r["features"]["outside_token"], r)
    st, r = req("GET", "/api/v1/messages", token=TOKEN)
    check("they are welcomed, and told that others read along", st == 200 and "shares this conversation" in json.dumps(r), r)
    st, r = req("POST", "/api/v1/messages", {"text": "hello there"}, token=TOKEN)
    check("they get an answer", st == 200 and "Quite so" in json.dumps(r["reply"]), r)
    check("... that calls nobody sir, and neither does the welcome (2.4.1)", r["reply"]["parts"][0]["text"] == "Quite so." and not re.search(r"\bsir\b", DM.WELCOME), r["reply"])
    told = SEEN[-1]["messages"][0]["content"]
    if os.environ.get("SHOW_PROMPT"):
        print(told)
    check("the brain is told what a demo has and has not", DM.NOTE in told and "never \"sir\"" in told, told[-600:])
    offered = {t["function"]["name"] for t in SEEN[-1].get("tools") or []}
    check("the brain is offered harmless tools and no others", offered and offered <= DM.TOOLS, offered)
    SCRIPT[:] = [{"content": None, "tool_calls": [{"id": "c", "function": {"name": "todo_add", "arguments": json.dumps({"item": "milk", "list": "shopping list"})}}]}, {"content": "Milk is on it, sir."}]
    req("POST", "/api/v1/messages", {"text": "add milk to the shopping list"}, token=TOKEN)
    st, r = req("GET", "/api/v1/lists", token=TOKEN)
    n = len(SEEN); st, r = req("POST", "/api/v1/messages", {"text": "good morning"}, token=TOKEN)
    if os.environ.get("SHOW_PROMPT"):
        print([m["content"][-1500:] for q in SEEN[n:] for m in q["messages"][-1:]], r["reply"])
    check("good morning, which the app suggests, gets an answer", st == 200 and r["reply"]["parts"][0]["text"], r)
    st, r = req("GET", "/api/v1/lists", token=TOKEN)
    check("a list works", st == 200 and "milk" in json.dumps(r), r)
    SEEN.clear()
    req("POST", "/api/v1/messages", {"text": "search the web for https://example.com and tell me about it"}, token=TOKEN)
    log = os.path.join(HOME, "logs", "outbound.log")
    check("asked for the web it goes nowhere", "example.com" not in (open(log).read() if os.path.exists(log) else ""))

    # ---- what no code of ours answers (2.4.4, penetration test)
    def raw(port, line):
        """The whole answer to one request as it goes over the wire."""
        c = socket.create_connection(("127.0.0.1", port), timeout=20)
        c.sendall(f"{line}\r\nHost: {NAME}\r\nX-Real-IP: 203.0.113.9\r\nX-Forwarded-Proto: https\r\n\r\n".encode())
        out = b""
        while True:
            try:
                b = c.recv(65536)
            except OSError:
                break
            if not b:
                break
            out += b
        c.close()
        return out.decode("latin-1")
    tells = re.compile(r"python|<html|<!doctype|error code|jarvisfrontdoor|knowledgegalaxy|zebra", re.I)
    odd = ("OPTIONS / HTTP/1.1", "TRACE / HTTP/1.1", "PATCH /api/v1/hello HTTP/1.1", "ZEBRA / HTTP/1.1")
    got = {(port, line): raw(port, line) for port in (DOOR, PORT) for line in odd}
    check("a method nobody handles is a plain 405 that names the ones there are, at the door and at the hub",
          all(a.startswith("HTTP/1.1 405 ") or a.startswith("HTTP/1.0 405 ") for a in got.values()) and "\r\nAllow: GET, HEAD, POST, PUT, DELETE\r\n" in got[(DOOR, odd[0])], got)
    got.update({(port, line): raw(port, line) for port in (DOOR, PORT) for line in ("GET / HTTP/zebra", "GET / zebra HTTP/1.1", "GET /" + "a" * 70000 + " HTTP/1.1", "GET /nothing HTTP/1.1\r\nContent-Length: +5", "HEAD /nothing HTTP/1.1")})
    check("no answer says what the server is made of, or repeats what was sent", all(a and not tells.search(a) for a in got.values()), {k[1][:40]: a[:200] for k, a in got.items() if not a or tells.search(a)})

    # ---- the headers (2.4.5, the second penetration test)
    def heads(method, path, token=None, **h):
        c = http.client.HTTPConnection("127.0.0.1", DOOR, timeout=60)
        c.request(method, path, None, {"Host": NAME, "X-Real-IP": "203.0.113.9", "X-Forwarded-Proto": "https", **({"Authorization": "Bearer " + token} if token else {}), **h})
        r = c.getresponse(); r.read(); c.close()
        return r.status, r.headers
    got = {k: heads(*k) for k in (("GET", "/"), ("GET", "/api/v1/hello"), ("GET", "/api/v1/hello", TOKEN), ("OPTIONS", "/"))}
    check("https for a year, once on every answer, and for no other name of the household", [a[0] for a in got.values()] == [200, 401, 200, 405]
          and all(a[1].get_all("Strict-Transport-Security") == ["max-age=31536000"] for a in got.values()), {k[:2]: (a[0], a[1].get_all("Strict-Transport-Security")) for k, a in got.items()})
    check("... and not over plain http", heads("GET", "/", **{"X-Forwarded-Proto": "http"})[1].get("Strict-Transport-Security") is None)
    page, inner = got[("GET", "/")][1], got[("GET", "/api/v1/hello", TOKEN)][1]
    check("the sign-in's pages may use no camera, microphone, screen or place", all(f"{n}=()" in (page.get("Permissions-Policy") or "") for n in ("camera", "microphone", "display-capture", "geolocation", "usb", "payment")))
    check("the hub's own page keeps the three it needs, and nothing else", len(inner.get_all("Permissions-Policy") or []) == 1 and sorted(re.findall(r"([a-z-]+)=\(self\)", inner["Permissions-Policy"])) == ["camera", "display-capture", "microphone"]
          and "geolocation=()" in inner["Permissions-Policy"], inner.get_all("Permissions-Policy"))
    check("nobody frames the sign-in's pages, and they load no plug-ins", all(w in page["Content-Security-Policy"] for w in ("frame-ancestors 'none'", "object-src 'none'", "base-uri 'none'")), page["Content-Security-Policy"])

    # ---- nobody is at home
    shut = {"an address at home": dict(ip="192.168.1.5"), "this machine, passed on": dict(ip="127.0.0.1")}
    got = {k: req("GET", "/api/v1/hello", **v)[0] for k, v in shut.items()}
    check("an address at home gets no further than anybody else: it has to sign in", set(got.values()) == {401}, got)
    got = [req("GET", "/api/v1/hello", token=TOKEN, X_Real_IP=None, Via="1.1 edge")[0], req("GET", "/api/v1/hello", token=TOKEN, X_Real_IP="somebody")[0]]
    check("a visitor that the proxy doesn't name is refused, sign-in or not", got == [403, 403], got)
    got = [req("GET", "/api/v1/hello", token=TOKEN, Host="other.example.org")[0], req("GET", "/api/v1/hello", token=TOKEN, Host=f"127.0.0.1:{DOOR}")[0], req("GET", "/api/v1/hello", token=TOKEN, X_Forwarded_Proto="http")[0],
           req("GET", "/api/v1/hello", token=TOKEN, bare=True)[0], req("GET", "/api/v1/hello", token=TOKEN, X_Forwarded_Proto=None)[0]]
    check("another name, the bare address and plain http are refused", got == [404] * 5, got)
    st, r = req("GET", "/api/v1/hello", token=TOKEN, CF_Connecting_IP="198.51.100.7", CF_Ray="x")
    check("through Cloudflare without Access it works, for a demo only", st == 200, r)
    st, r = req("GET", "/api/v1/hello", token=TOKEN, X_Jarvis_Door="x", X_Jarvis_Access="me@example.com", Cf_Access_Jwt_Assertion="x.y.z")
    check("a visitor's own claims change nothing", st == 200)
    check("the hub behind it still answers nobody but the sign-in", (lambda c: (c.request("GET", "/api/v1/hello"), c.getresponse().status)[1])(http.client.HTTPConnection("127.0.0.1", PORT, timeout=10)) == 403)

    # ---- only what is on the list
    paths = [("GET", p) for p in ("/settings", "/family", "/frontdoor/family.js", "/frontdoor/api/family", "/frontdoor/api/brains", "/frontdoor/me.js", "/frontdoor/login.js", "/frontdoor/health", "/api/people", "/api/state", "/api/integrations", "/api/setup",
             "/api/v1/outside-token", "/api/v1/", "/api/v1/hello/../../people", "/api/v1/look/../hello", "/api/v1/hello%2f..", "/graph-data.js", "/index.html", "/fable/shelf", "/api/transfer/hello?ticket=x", "/jarvis/download", "/config.json", "/api/pocket")] \
        + [("POST", p) for p in ("/frontdoor/api/setup", "/frontdoor/api/view", "/frontdoor/api/assistant", "/frontdoor/phone/route", "/frontdoor/phone/check", "/ask", "/import", "/api/switch", "/calls_mynumber", "/fable/world", "/api/v1/devices/signed-out", "/api/v1/hello", "/tts", "/hear", "/see")] \
        + [("PUT", "/api/v1/messages"), ("DELETE", "/api/v1/messages")]
    got = {f"{m} {p}": req(m, p, {} if m == "POST" else None, token=TOKEN)[0] for m, p in paths}
    check("nothing but the app's own addresses is there, for somebody signed in", set(got.values()) == {404}, {k: v for k, v in got.items() if v != 404})
    st, r = req("GET", "/", Accept="text/html")
    check("a browser is told that this is for the app", st == 200 and "demo" in r and "<form" not in r and "script" not in r)
    code = "aaaa-bbbb-cccc-dddd"
    store.set_setup_code("guest", FD.hash_secret(code), "test"); store.set_password("guest", FD.hash_secret(PASS), "test")
    got = [req("POST", "/frontdoor/api/login", b)[0] for b in ({"name": "Guest", "code": code}, {"pair": "x", "app": {"device": "y"}}, {"name": "Guest", "password": PASS}, {})]
    check("no setup code, no QR code and no browser signs in", got == [400] * 4, got)

    # ---- phones of others
    TOKEN = sign_in()[1]["token"]                        # (a new setup code signs everybody out)
    reg = lambda t, n: req("POST", "/api/v1/devices", {"device_id": n * 10, "token": n * 64, "platform": "ios", "name": f"{n}'s iPhone"}, token=t)      # noqa: E731
    other = sign_in(ip="198.51.100.20")[1]["token"]
    a, b = reg(TOKEN, "a"), reg(other, "b")
    st, r = req("GET", "/api/v1/devices", token=TOKEN)
    check("each sees only the phone they came with", a[0] == b[0] == st == 200 and "a's iPhone" in json.dumps(r) and "b's iPhone" not in json.dumps(r), (a, b, r))

    # ---- so much and no more
    def big(path, size):                                 # only said to be that big: the answer comes before anything is sent
        c = socket.create_connection(("127.0.0.1", DOOR), timeout=20)
        c.sendall(f"POST {path} HTTP/1.1\r\nHost: {NAME}\r\nX-Real-IP: 203.0.113.9\r\nX-Forwarded-Proto: https\r\nAuthorization: Bearer {TOKEN}\r\nContent-Type: application/json\r\nContent-Length: {size}\r\n\r\n".encode())
        try:
            return int(c.recv(400).split()[1])
        except (OSError, IndexError):
            return 0
        finally:
            c.close()
    got = [big("/api/v1/lists", 70000), big("/api/v1/messages", DM.PHOTO + 1)]
    check("a photo may be big, anything else not", got == [413, 413], got)
    got = [sign_in("wrong", ip="198.51.100.66")[0] for _ in range(10)]
    check("guessing stops after eight wrong ones", got == [401] * 8 + [429] * 2, got)
    for i in range(50):
        sign_in("wrong", ip=f"198.18.{i}.1") if i < 45 else None
    check("... for whoever guessed, and never for the account: somebody new still gets in after 45 wrong ones from everywhere", sign_in(ip="192.0.2.77")[0] == 200)
    got = [req("POST", "/api/v1/messages", {"text": f"question {i}"}, token=TOKEN, ip="198.51.100.90")[0] for i in range(32)]
    check("thirty questions in ten minutes for each visitor", got == [200] * 30 + [429] * 2, got)
    check("... and another one can still ask", req("POST", "/api/v1/messages", {"text": "me too"}, token=other, ip="198.51.100.91")[0] == 200)
    DM.SEEN.clear()
    got = sum(DM.room("ask", f"v{i}") for i in range(700))
    check("600 a day for all together", got == 600, got)
    DM.SEEN.clear(); most, DM.MOST_SEEN = DM.MOST_SEEN, 100
    for i in range(500):
        DM.room("any", f"v{i}")
    check("a crowd of addresses doesn't fill the memory", len(DM.SEEN) <= 101, len(DM.SEEN)); DM.MOST_SEEN = most
    req("POST", "/frontdoor/api/logout", {}, token=other)
    check("signing out works", req("GET", "/api/v1/hello", token=other)[0] == 401)

    # 2.4.1: the look is a visitor's to change, as in the apps' settings, and only to what there is
    st, r = req("POST", "/api/v1/look", {"show": "face", "face": "glass-woman", "orb": {"color": "#ff8800"}}, token=TOKEN)
    st2, now = req("GET", "/api/v1/look", token=TOKEN)
    check("choosing a face and the orb's color in the app is kept", st == st2 == 200 and (now["show"], now["face"], now["orb"]["color"].lower()) == ("face", "glass-woman", "#ff8800"), (st, r, now))
    got = [req("POST", "/api/v1/look", b, token=TOKEN)[0] for b in ({"face": "../../config"}, {"show": "x"}, {"orb": {"color": "red;}"}}, {"orb": "x"}, {})]
    check("... a face, a view or a color that isn't there changes nothing", all(400 <= x < 500 for x in got) and req("GET", "/api/v1/look", token=TOKEN)[1] == now, got)
    check("... only signed in, only there, and the assistant's own tool for it stays shut", req("POST", "/api/v1/look", {"show": "orb"})[0] == 401
          and req("POST", "/api/v1/look/glass-man.jpg", {}, token=TOKEN)[0] == 404 and "set_face" not in DM.TOOLS and "set_face" in DM.DENY["deny_tools"])
    LOOK = [os.path.join(HOME, "data", f) for f in ("faces.json", "orb.json")]

    # ---- every other hub is as it was
    d.kill(); d.wait()
    fam = json.load(open(fj)); fam.pop("demo"); json.dump(fam, open(fj, "w"))
    d = door()
    for _ in range(80):
        try:
            if req("GET", "/login", ip="192.168.1.5")[0] == 200:
                break
        except OSError:
            pass
        time.sleep(.25)
    check("without the setting the same visitor is outside, and somebody at home is let in", req("GET", "/login")[0] == 403 and req("GET", "/login", ip="192.168.1.5")[0] == 200
          and req("GET", "/api/v1/hello", token=TOKEN, CF_Connecting_IP="198.51.100.7")[0] == 403)
    lim = {"owner": {"name": "Sam", "role": "adult"}}
    check("... and no tool is missing", tools.limits(lim) == {} and tools.limits({**lim, "demo": "true"}) == {})

    # ---- setting it up, and emptying it
    text = open(os.path.join(SRC, "deploy", "family_setup.py")).read()
    check("root keeps it in the record, and hands it to the hub and to the sign-in", FS.clean_record({"members": [], "demo": True}).get("demo") is True and "demo" not in FS.clean_record({"members": [], "demo": "yes"})
          and 'fam["demo"] = True' in text and 'cfg["demo"] = True' in text and "demo_mode.py" in FS.DOOR_FILES)
    A = type("A", (), {"no_systemd": True})()
    member = [{"id": "guest", "name": "Guest", "role": "adult"}]
    open(os.path.join(HOME, "notes", "secret of a visitor.md"), "w").write("x"); marker = os.path.join(HOME, "data", "x.json"); open(marker, "w").write("{}")
    refused = []
    for rec, conf in (({"members": member}, cfg), ({"demo": True, "members": member * 2}, cfg), ({"demo": True, "members": member}, {k: v for k, v in cfg.items() if k != "demo"}), ({"demo": True, "members": member}, {**cfg, "telegram": {"bot_token": "1:real"}})):
        json.dump(conf, open(CONF, "w"))
        try:
            FS.demo_reset(A, rec, HOME); refused.append(False)
        except SystemExit:
            refused.append(os.path.exists(marker))
    check("the emptying refuses anything that isn't plainly a demo, and touches nothing there", refused == [True] * 4, refused)
    hub.kill(); hub.wait()
    json.dump(cfg, open(CONF, "w"))
    was = [os.path.exists(f) for f in LOOK]
    FS.demo_reset(A, {"demo": True, "members": member}, HOME)
    check("emptying it takes the chosen face and the orb's color with it (2.4.1)", was == [True, True] and not any(os.path.exists(f) for f in LOOK), was)
    left = [os.path.join(r, f) for r, _, fs in os.walk(HOME) for f in fs if r.startswith((os.path.join(HOME, "data"), os.path.join(HOME, "logs")))]
    count = lambda p: sum(len(f) for _, _, f in os.walk(p))      # noqa: E731
    check("a demo is emptied down to the sample notes, and keeps its settings", not left and not os.path.exists(os.path.join(HOME, "notes", "secret of a visitor.md"))
          and count(os.path.join(HOME, "notes")) == count(os.path.join(SRC, "notes")) and json.load(open(CONF)) == cfg, left)

    # ================================================================ 3. the Workshop's shelf
    import stage_build as SB
    import stage_shelf as SH
    import workshop_link as WL
    kept_data, tools.DATA = tools.DATA, os.path.join(WORK, "shelf-data")
    SH.FOLDER[0] = WL.data_dir(); os.makedirs(SH.FOLDER[0])
    def build(wid, brief, edit=False):
        SH.put(wid, "world.json", json.dumps({"id": wid, "title": wid, "kind": "studio", "stage": "studio", "brief": brief, "created": 1, "status": "live", "parts": [{"op": "part", "n": 1, "edit": edit}]}).encode())
        SH.keep_small_picture(wid, b"jpg")
    for i in range(3):
        build(f"lamp-{i}", WL.CHECK_BRIEF)
    build("lamp-mine", WL.CHECK_BRIEF, edit=True); build("lighthouse", "Build me a lighthouse on a small island."); build("lamp-like", "Build me a desk lamp")
    n = WL.drop_check_lamps()
    check("the lamps the self-check left behind go; one that was changed, and everything else, stays", n == 3 and sorted(c["id"] for c in SH.everything()) == ["lamp-like", "lamp-mine", "lighthouse"], (n, [c["id"] for c in SH.everything()]))
    check("the self-check asks for that very lamp, and throws it away afterwards", WL.CHECK_BRIEF in open(os.path.join(SRC, "preflight.py")).read() and open(os.path.join(SRC, "preflight.py")).read().count("/delete") == 2)
    sent = []
    H = type("H", (), {"_json": lambda self, o, code=200: sent.append(o)})()
    WL.CTX["cfg"] = {}
    open_one = SB.find("lighthouse")
    for wid in ("lighthouse", "lighthouse", "../../../etc", "_shelf"):
        WL.handle(H, "POST", f"/fable/world/{wid}/delete", {}) if "/" not in wid else sent.append({"ok": SB.throw_away(wid)})
    check("a saved build is thrown away once, with its picture; nothing else can be named", [o["ok"] for o in sent] == [True, False, False, False] and not os.path.exists(os.path.join(SH.FOLDER[0], "lighthouse"))
          and not os.path.exists(os.path.join(SH.FOLDER[0], "_shelf", "lighthouse.jpg")) and os.path.isdir(os.path.join(SH.FOLDER[0], "_shelf")), sent)
    SB.ALL["lighthouse"] = open_one; open_one.gone = False
    SB.throw_away("lighthouse"); open_one.save()
    check("... also while it is being worked on: it doesn't come back", not SH.has("lighthouse"))
    tools.DATA = kept_data
finally:
    for p in PROCS:
        p.kill()
    shutil.rmtree(WORK, ignore_errors=True)
print(f"\n{sum(RESULTS)} of {len(RESULTS)} checks passed")
sys.exit(0 if all(RESULTS) else 1)
