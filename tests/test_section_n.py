#!/usr/bin/env python3
"""Section N: the family phone line — one number, a personal code each, the call goes to that person's own Jarvis.

Runs the real front door (file-backed accounts) on a loopback port and checks: codes are stored only as hashes, a code
works only from that person's phones (adults may allow any phone, children never), 3 wrong codes block the calling
number, the route answer is only for this machine with the phone secret, the Settings page sets codes and phones with
the right permissions, each person's config gets their own ARI app and never the carrier password, the old single PIN
becomes a hashed code, the dialplan is filled in completely, and a transfer never copies phone secrets.

    python3 tests/test_section_n.py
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
import urllib.parse

SRC = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, SRC)
sys.path.insert(0, os.path.join(SRC, "deploy"))
RESULTS = []


def check(name, ok, detail=""):
    RESULTS.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + name + (f"  ({str(detail)[:240]})" if detail and not ok else ""))


def free_port():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close(); return p


import frontdoor as FD  # noqa: E402
import family_setup as FS  # noqa: E402
import transfer_link  # noqa: E402

WORK = tempfile.mkdtemp(prefix="jarvis-n-")
PORT = free_port()
SECRET = secrets.token_urlsafe(32)
members = [{"id": "sam", "name": "Sam", "role": "adult", "port": free_port(), "secret": "s1" * 8, "ari_app": "jarvis"},
           {"id": "riley", "name": "Riley", "role": "adult", "port": free_port(), "secret": "s2" * 8, "ari_app": "jarvis-riley"},
           {"id": "casey", "name": "Casey", "role": "child", "port": free_port(), "secret": "s3" * 8, "ari_app": "jarvis-casey"}]
fj = os.path.join(WORK, "family.json")
json.dump({"family": "Testfamily", "public_name": "jarvis.test.lan", "host": "127.0.0.1", "port": PORT, "trusted_proxies": [],
           "members": members, "phone_secret": SECRET, "phone_number": "+12125552199"}, open(fj, "w"))
cfg = FD.load_cfg(fj)
store = FD.Store(cfg, fj)

# ---------------------------------------------------------------- 1. codes and the route decision (in process)
store.set_phone("sam", "test", code_hash=FD.hash_secret("4321"), must_change=True, phones=["+12125552101"])
store.set_phone("riley", "test", code_hash=FD.hash_secret("582913"), phones=["+12125552102"])
store.set_phone("casey", "test", code_hash=FD.hash_secret("640275"), phones=["+12125550123"])
raw = open(os.path.join(WORK, "accounts.json")).read()
check("phone codes are stored only as scrypt hashes", "582913" not in raw and "640275" not in raw and raw.count("scrypt$") == 3)
pub = json.load(open(os.path.join(WORK, "accounts.json"))).get("phone_public", {})
check("the callback each Jarvis may read holds no code", pub.get("riley") == {"callback": "+12125552102"} and "hash" not in json.dumps(pub))
check("Sam's old 4-digit PIN works from his cell (until he picks 6 digits)",
      FD.phone_route(cfg, store, "2125552101", "4321") == ("ok", "jarvis"))
check("Riley's code from Riley's cell opens Riley's Jarvis", FD.phone_route(cfg, store, "+12125552102", "582913") == ("ok", "jarvis-riley"))
check("a child's code from the child's phone opens only the child's Jarvis",
      FD.phone_route(cfg, store, "12125550123", "640275") == ("ok", "jarvis-casey"))
r = FD.phone_route(cfg, store, "+12125559999", "582913")
check("Riley's code from someone else's phone is refused", r[0] == "no", r)
store.set_phone("riley", "test", any_phone=True)
check("an adult who allows any phone gets in from a borrowed phone", FD.phone_route(cfg, store, "+12125559998", "582913") == ("ok", "jarvis-riley"))
store.set_phone("casey", "test", any_phone=True)    # the API refuses this for children; even if stored, routing ignores it
check("a child's code never works from another phone", FD.phone_route(cfg, store, "+12125559997", "640275")[0] == "no")
FD.PHONE_FAILS.clear()
res = [FD.phone_route(cfg, store, "+12125551111", c)[0] for c in ("111111", "222222", "333333", "582913")]
check("3 wrong codes block that number, even for the right code next", res == ["no", "no", "locked", "locked"], res)
check("other numbers still get through while one is blocked", FD.phone_route(cfg, store, "+12125552102", "582913")[0] == "ok")
check("the attempts are kept for the Settings page, never the digits",
      any(e["result"] == "locked" for e in FD.PHONE_LOG) and "111111" not in json.dumps(FD.PHONE_LOG))
FD.PHONE_FAILS.clear()
check("too short or empty codes are refused", FD.phone_route(cfg, store, "+12125552102", "")[0] == "no")
FD.PHONE_FAILS.clear()

# ---------------------------------------------------------------- 2. the real front door
proc = subprocess.Popen([sys.executable, os.path.join(SRC, "frontdoor.py"), fj], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def req(method, path, body=None, cookie=None, form=None, origin="http://jarvis.test.lan"):
    h = {"Host": "jarvis.test.lan", "Accept": "application/json"}
    if method == "POST" and origin:
        h["Origin"] = origin
    if cookie:
        h["Cookie"] = cookie
    data = None
    if form is not None:
        data = urllib.parse.urlencode(form)
        h["Content-Type"] = "application/x-www-form-urlencoded"
    elif body is not None:
        data = json.dumps(body)
        h["Content-Type"] = "application/json"
    c = http.client.HTTPConnection("127.0.0.1", PORT, timeout=20)
    c.request(method, path, body=data, headers=h)
    r = c.getresponse()
    out = (r.status, r.getheader("Set-Cookie") or "", r.read())
    c.close()
    return out


for _ in range(80):
    try:
        if req("GET", "/login")[0] == 200:
            break
    except OSError:
        time.sleep(0.25)

try:
    st, _, body = req("POST", "/frontdoor/phone/route", form={"caller": "+12125552102", "code": "582913", "secret": SECRET})
    check("Asterisk's question gets a plain answer it can act on", st == 200 and body == b"ok jarvis-riley", (st, body))
    st, _, body = req("POST", "/frontdoor/phone/route", form={"caller": "+12125552102", "code": "582913", "secret": "wrong" * 8})
    check("without the phone secret: refused", st == 403 and body == b"no", (st, body))
    st, _, body = req("POST", "/frontdoor/phone/route", form={"caller": "+12125552102", "code": "000000", "secret": SECRET})
    check("a wrong code answers just 'no'", st == 200 and body == b"no", (st, body))

    # ---- 2.2.1: a person's own Jarvis asks about a code that was given on a call it made
    def asks(who, body, **more):
        c = http.client.HTTPConnection("127.0.0.1", PORT, timeout=20)
        c.request("POST", "/frontdoor/phone/check", json.dumps(body), {"Host": "jarvis.test.lan", "Content-Type": "application/json", "X-Jarvis-Door": who, **more})
        r = c.getresponse()
        return r.status, json.loads(r.read() or b"{}")
    check("a Jarvis can ask whether that was its person's phone code", asks("s2" * 8, {}) == (200, {"digits": 6}) and asks("s2" * 8, {"code": "582913"}) == (200, {"result": "ok"})
          and asks("s2" * 8, {"code": "640275"}) == (200, {"result": "no"}), asks("s2" * 8, {}))
    check("... nobody else can: not without its secret, and not through a proxy", [asks(*a)[0] for a in (("", {}), ("s2", {}), ("nonsense-nonsense", {}))] == [403] * 3 and asks("s2" * 8, {}, **{"X-Forwarded-For": "192.168.1.5"})[0] == 403)
    got = [asks("s2" * 8, {"code": "111111"})[1]["result"] for _ in range(8)]
    check("... and guessing ends", got[-1] == "locked" and got.count("no") <= 6 and asks("s2" * 8, {"code": "582913"})[1]["result"] == "locked" and asks("s3" * 8, {"code": "640275"})[1]["result"] == "ok", got)
    import phone_code
    mine = {"server": {"door_secret": "s3" * 8, "front_port": PORT}}
    check("the hub's own side of it", phone_code.digits(mine) == 6 and phone_code.check(mine, "640275") == "ok" and phone_code.check(mine, "1") == "no" and phone_code.digits({"server": {"door_secret": "wrong" * 5, "front_port": PORT}}) == 0)

    for mid, pw in (("sam", "sam-pass-1"), ("riley", "riley-pass-1")):
        store.set_password(mid, FD.hash_secret(pw), "test")

    def sign_in(name, pw):
        st, ck, _ = req("POST", "/frontdoor/api/login", {"name": name, "password": pw})
        return ck.split(";")[0] if st == 200 else None

    sam, riley = sign_in("Sam", "sam-pass-1"), sign_in("Riley", "riley-pass-1")
    st, _, body = req("GET", "/frontdoor/api/family", cookie=sam)
    d = json.loads(body)
    rows = {m["id"]: m for m in d["members"]}
    check("the Settings page shows the family number and each phone section", d.get("phone_number") == "+12125552199" and
          rows["sam"].get("phone") and rows["casey"].get("phone"), body[:200])
    check("an adult doesn't see the other adult's phone settings", rows["riley"].get("phone") is None)
    check("Sam is told to pick a 6-digit code", rows["sam"]["phone"]["must_change"] is True)
    check("no code or hash reaches the page", "scrypt" not in body.decode() and "4321" not in body.decode())

    def setp(ck, body):
        st, _, b = req("POST", "/frontdoor/api/phone", body, cookie=ck)
        return st, json.loads(b or b"{}")

    check("a 6-digit code is required", setp(sam, {"member": "sam", "code": "12345"})[0] == 400)
    check("repeated or counting digits are refused", setp(sam, {"member": "sam", "code": "123456"})[0] == 400 and
          setp(sam, {"member": "sam", "code": "777777"})[0] == 400)
    check("someone else's code can't be reused", setp(sam, {"member": "sam", "code": "582913"})[0] == 400)
    st, _ = setp(sam, {"member": "sam", "code": "905318"})
    check("Sam sets his own 6-digit code", st == 200 and not store.phone("sam")["must_change"])
    check("the old PIN stops working once he has a new code", FD.phone_route(cfg, store, "+12125552101", "4321")[0] == "no" and
          FD.phone_route(cfg, store, "+12125552101", "905318") == ("ok", "jarvis"))
    FD.PHONE_FAILS.clear()
    check("a parent sets a child's code", setp(sam, {"member": "casey", "code": "738204"})[0] == 200 and
          FD.phone_route(cfg, store, "+12125550123", "738204") == ("ok", "jarvis-casey"))
    check("a parent can't set the other parent's code", setp(sam, {"member": "riley", "code": "112358"})[0] == 403)
    check("a child's code can't be opened to any phone", setp(sam, {"member": "casey", "any_phone": True})[0] == 400)
    st, _ = setp(riley, {"member": "riley", "phones": "212-555-2102, (415) 555-0199"})
    check("phones are saved in one format, the first is the cell Jarvis rings",
          st == 200 and store.phone("riley")["phones"] == ["+12125552102", "+14155550199"])
    check("a number that isn't US/Canada is refused", setp(riley, {"member": "riley", "phones": "+44 20 7946 0958"})[0] == 400)
    st, _, _ = req("POST", "/frontdoor/api/phone", {"member": "casey", "code": "738204"}, cookie=sam, origin="http://evil.example")
    check("phone settings can't be changed from another site", st == 403)
    # a cached script revalidated through the front door: 304 must come back with no body (no chunked "0")
    import threading
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    class Up(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *a):
            pass

        def do_GET(self):
            if self.headers.get("If-None-Match") == '"v1"':
                self.send_response(304); self.send_header("ETag", '"v1"'); self.end_headers(); return
            body = b"console.log(1)"
            self.send_response(200); self.send_header("ETag", '"v1"'); self.send_header("Content-Type", "text/javascript")
            self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)
    up = ThreadingHTTPServer(("127.0.0.1", members[0]["port"]), Up)
    threading.Thread(target=up.serve_forever, daemon=True).start()
    s = socket.create_connection(("127.0.0.1", PORT), timeout=10)
    s.sendall(("GET /app.js HTTP/1.1\r\nHost: jarvis.test.lan\r\nCookie: " + sam + "\r\nIf-None-Match: \"v1\"\r\n"
               "Connection: close\r\n\r\n").encode())
    raw = b""
    while True:
        chunk = s.recv(65536)
        if not chunk:
            break
        raw += chunk
    s.close()
    head, _, rest = raw.partition(b"\r\n\r\n")
    check("a revalidated script (304) passes through with no body, so the page loads after Back",
          head.startswith(b"HTTP/1.1 304") and b"transfer-encoding" not in head.lower() and rest == b"", raw[:300])
    up.shutdown()
    up.server_close()
    # the pages run under a strict CSP (script-src 'self'): an inline onclick would be silently blocked
    pages = FD.LOGIN_HTML + FD.SETTINGS_HTML
    check("no inline event handlers in the front door's pages (the CSP would block them)",
          not re.search(r"\son[a-z]+\s*=", pages), re.findall(r"\son[a-z]+\s*=[^>]{0,40}", pages))
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        sync_playwright = None
        print("NOTE the real-browser Settings page check needs Playwright (the build machine has it; the VM needn't)")
    try:
        if sync_playwright is None:
            raise LookupError
        with sync_playwright() as pw:
            br = pw.chromium.launch()
            ctx = br.new_context()
            ctx.add_cookies([{"name": FD.COOKIE, "value": sam.split("=", 1)[1], "domain": "127.0.0.1", "path": "/"}])
            page = ctx.new_page()
            errors = []
            page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
            page.goto(f"http://127.0.0.1:{PORT}/settings")
            page.wait_for_selector("text=Calling Jarvis at", timeout=10000)
            with page.expect_request(lambda r: r.url.rstrip("/") == f"http://127.0.0.1:{PORT}" and r.is_navigation_request(), timeout=10000):
                page.click("#back")
            check("the Settings page's 'Back to my Jarvis' button goes back (real browser)", True)
            check("the Settings page runs with no CSP or script errors", not [e for e in errors if "Content Security Policy" in e or "Refused" in e],
                  errors[:3])
            br.close()
    except LookupError:
        pass
    except Exception as e:  # noqa: BLE001
        if "Executable doesn't exist" in str(e) or "playwright install" in str(e):
            print("NOTE the real-browser Settings page check skipped: no browser for Playwright here")
        else:
            check("the Settings page's 'Back to my Jarvis' button goes back (real browser)", False, str(e)[:200])
finally:
    proc.terminate()
    try:
        proc.wait(10)
    except Exception:  # noqa: BLE001
        proc.kill()

# ---------------------------------------------------------------- 3. each person's share of the line
hub = {"owner": {"id": "sam", "name": "Sam", "role": "adult"},
       "telephony": {"provider": "asterisk", "callback": "+12125552101", "pin": "4321", "person": "Sam",
                     "asterisk": {"ari_url": "http://127.0.0.1:8088", "ari_user": "jarvis", "ari_password": "ARI-SECRET-x",
                                  "caller_id": "+12125552199", "number_format": "e164",
                                  "carrier": {"server": "sip.telnyx.com", "username": "u", "password": "CARRIER-SECRET-y"}}}}
kid = FS.member_config(hub, {"id": "casey", "name": "Casey", "role": "child"}, 4703, "sec", {"name": "T"}, {}, 4700)
t = kid["telephony"]
check("a child's Jarvis gets its own ARI app on the family number", t["provider"] == "asterisk" and t["asterisk"]["app"] == "jarvis-casey"
      and t["asterisk"]["caller_id"] == "+12125552199" and t["asterisk"]["family_routed"] is True, t)
check("no one else's config holds the carrier password or a PIN", "CARRIER-SECRET-y" not in json.dumps(kid) and "pin" not in t)
check("each person is greeted by name, the first person stays 'sir'", t["address"] == "Casey" and
      FS.phone_block(hub, {"id": "sam", "name": "Sam", "role": "adult"}, first=True)["address"] == "sir")
first = FS.phone_block(hub, {"id": "sam", "name": "Sam", "role": "adult"}, first=True)
check("the first person keeps the line itself (carrier, app 'jarvis')", first["asterisk"]["app"] == "jarvis" and
      first["asterisk"]["carrier"]["password"] == "CARRIER-SECRET-y")
none = FS.member_config({"telephony": {"provider": "retell"}}, {"id": "a", "name": "A", "role": "adult"}, 1, "s", {}, {}, 4700)
check("without the family line nobody else gets a phone", none["telephony"] == {"provider": "none"})

# ---------------------------------------------------------------- 4. the dialplan is complete
tpl = open(os.path.join(SRC, "deploy", "phone", "extensions-family.conf.template")).read()
for k, v in {"@PROMPT_CODE@": "jarvis-code", "@PROMPT_WRONG@": "jarvis-wrong", "@PROMPT_BYE@": "jarvis-bye",
             "@DOOR_PORT@": "4700", "@PHONE_SECRET@": SECRET}.items():
    tpl = tpl.replace(k, v)
check("every blank in the family dialplan is filled", "@" not in re.sub(r"(?m)^;.*$", "", tpl))
check("calls from the carrier go to the code check first", re.search(r"\[from-trunk\]\s*\nexten => _\[\+0-9\]\.,1,Goto\(family-code,s,1\)", tpl))
check("the app name from the front door is filtered before Stasis", "Stasis(${FILTER(a-z0-9\\-,${R:3})}" in tpl)


def ast_filter(allowed, s):
    """Asterisk's FILTER(allowed,string), as func_strings.c does it: x-y is a range, \\c is the character c itself,
    and a hyphen with nothing after it ends the range at its own start (so it lets no hyphen through)."""
    ok, i = set(), 0

    def take(j):
        return (allowed[j + 1], j + 2) if allowed[j] == "\\" and j + 1 < len(allowed) else (allowed[j], j + 1)
    while i < len(allowed):
        c1, i = take(i)
        if i < len(allowed) and allowed[i] == "-":
            c2, i = take(i + 1) if i + 1 < len(allowed) else (c1, i + 1)
            ok.update(chr(c) for c in range(ord(c1), ord(c2) + 1))
        else:
            ok.add(c1)
    return "".join(ch for ch in s if ch in ok)


allowed = re.search(r"Stasis\(\$\{FILTER\((.+?),\$\{R:3\}\)\}", tpl).group(1)
check("everyone's app name comes through the filter whole (1.10.1: the hyphen was dropped)",
      ast_filter(allowed, "jarvis-riley") == "jarvis-riley" and ast_filter(allowed, "jarvis") == "jarvis" and
      ast_filter("abcdefghijklmnopqrstuvwxyz0123456789-", "jarvis-riley") == "jarvisriley")
check("the filter still drops anything that is not a letter, a digit or a hyphen",
      ast_filter(allowed, "jarvis-riley,evil)(x;|${Y}/A") == "jarvis-rileyevilx")
inst_main = open(os.path.join(SRC, "deploy", "install.sh")).read()
check("an upgrade mends a dialplan written before 1.10.1, in place",
      "FILTER(abcdefghijklmnopqrstuvwxyz0123456789-," in inst_main and "dialplan reload" in inst_main
      and "before-1.10.1" in inst_main)
check("caller ID and digits are filtered before they reach the check", "FILTER(0123456789+,${CALLERID(num)})" in tpl and
      "FILTER(0123456789,${CODE})" in tpl)
check("nothing can dial out through the dialplan", "[default]\nexten => _X.,1,Hangup()" in tpl)
inst = open(os.path.join(SRC, "deploy", "phone", "install-asterisk.sh")).read()
check("the installer writes the family dialplan only in family mode and keeps it private",
      "extensions-family.conf.template" in inst and "chmod 640" in inst and "extensions.conf" in inst.split("chmod 640")[1].split("\n")[0])

# ---------------------------------------------------------------- 5. a transfer never copies phone secrets
c = transfer_link.copy_config(hub, "copy", "192.168.1.5", "https://h", "http://192.168.1.202:4701", "jarvis")
check("a transferred copy gets no carrier, ARI or PIN secrets", "CARRIER-SECRET-y" not in json.dumps(c) and
      "ARI-SECRET-x" not in json.dumps(c) and c["telephony"]["provider"] == "hub")

shutil.rmtree(WORK, ignore_errors=True)
print(f"\n{sum(RESULTS)}/{len(RESULTS)} passed")
sys.exit(0 if all(RESULTS) else 1)
