#!/usr/bin/env python3
"""Self-test AH: the Settings page of a hub without a family (2.1.0), on a real hub in a scratch folder, with stand-ins for the relay, Home
Assistant, SearXNG and a model server.

    python3 tests/test_section_ah.py            (with Playwright: also in a real browser; PICTURE=/path.png keeps a picture)
"""
import http.client
import json
import os
import shutil
import sys
import tempfile
import threading
import time

SRC = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORK = tempfile.mkdtemp(prefix="jarvis-ah-")
RESULTS = []


def check(name, ok, detail=""):
    RESULTS.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + name + (f"  ({str(detail)[:600]})" if detail and not ok else ""))


for f in os.listdir(SRC):
    if f.endswith(".py") or f == "VERSION":
        shutil.copy(os.path.join(SRC, f), WORK)
for d in ("viewer",):
    shutil.copytree(os.path.join(SRC, d), os.path.join(WORK, d), ignore=shutil.ignore_patterns("*.mp4", "*.webm"))
os.makedirs(os.path.join(WORK, "notes", "people")); os.makedirs(os.path.join(WORK, "data"))
open(os.path.join(WORK, "notes", "people", "Dana.md"), "w").write("# Dana\n\nDana runs the garden centre.\n")
base = json.load(open(os.path.join(SRC, "deploy", "config.hub.json")))
base.pop("database", None)
SECRET = "sk-very-secret-key-1234567890"
base.update(brains={"network": {"base_url": "http://127.0.0.1:9/v1", "model": "demo-27b", "label": "Home server", "api_key": SECRET}}, boot_brain="network",
            profiles={"network": {"label": "n"}}, reflex={}, people=["Alex"], vision={}, network={"models_lan_only": True}, home_assistant={}, google={}, my_own={"kept": True})
base["app"]["name"] = "Hearth"
CONF = os.path.join(WORK, "config.json")
json.dump(base, open(CONF, "w"))
os.environ["JARVIS_CONFIG"] = CONF
os.chdir(WORK); sys.path.insert(0, WORK)
import server as S  # noqa: E402
import name_link  # noqa: E402
import pushrelay as PR  # noqa: E402

import settings_link as SL  # noqa: E402
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer  # noqa: E402

SEEN = []


class House(BaseHTTPRequestHandler):
    """Home Assistant, SearXNG and a model server in one, as far as they are asked here."""
    def log_message(self, *a):
        pass

    def do(self):
        n = int(self.headers.get("Content-Length") or 0)
        body = json.loads(self.rfile.read(n)) if n else None
        auth = self.headers.get("Authorization") or ""
        SEEN.append((self.path, auth))
        code, out = 404, {}
        if self.path == "/api/":
            code, out = (200, {"message": "API running."}) if auth == "Bearer good-token-1" else (401, {})
        elif self.path.startswith("/search?"):
            code, out = 200, {"results": [{"title": "x"}]}
        elif self.path == "/v1/models":
            code, out = (200, {"data": [{"id": "qwen-small"}, {"id": "qwen-big"}]}) if auth == "Bearer model-key" else (401, {})
        elif self.path == "/v1/chat/completions":
            code, out = (200, {"choices": [{"message": {"content": "ready"}}]}) if body["model"] == "qwen-big" and auth == "Bearer model-key" else (404, {})
        raw = json.dumps(out).encode()
        self.send_response(code); self.send_header("Content-Length", str(len(raw))); self.end_headers(); self.wfile.write(raw)
    do_GET = do_POST = do


house = ThreadingHTTPServer(("127.0.0.1", 0), House)
threading.Thread(target=house.serve_forever, daemon=True).start()
HOUSE = f"http://127.0.0.1:{house.server_address[1]}"
AGAIN = []
SL.restart = lambda: AGAIN.append(1) or False
cfg = S.load_config()
S.apply_owner(cfg)
name_link.STATE["cfg"] = cfg
S.rebuild_index()
ASKED, ANSWERS = [], []
PR.TRANSPORT = lambda url, headers, body: (ASKED.append((url, headers, body)), ANSWERS.pop(0) if ANSWERS else (0, ""))[1]
httpd = S.webguard.Server(("127.0.0.1", 0), S.Handler)
httpd.cfg = cfg
threading.Thread(target=httpd.serve_forever, daemon=True).start()
PORT = httpd.server_address[1]
KEY = "HEARTH-ABCDE-12345-FGHJK-67890"
UNTIL = int(time.time() + 365 * 86400)


def req(method, path, body=None, **head):
    c = http.client.HTTPConnection("127.0.0.1", PORT, timeout=30)
    c.request(method, path, json.dumps(body) if body is not None else None, {**({"Content-Type": "application/json"} if body is not None else {}),
              **{k.replace("_", "-"): v for k, v in head.items()}})
    r = c.getresponse()
    raw = r.read()
    try:
        return r.status, json.loads(raw), r.headers
    except ValueError:
        return r.status, raw.decode("utf-8", "replace"), r.headers


def saved():
    return json.load(open(CONF))


try:
    st, page, _ = req("GET", "/settings")
    check("a hub without a family has a Settings page, in the assistant's name", st == 200 and "Settings" in page and "H.E" not in page and "J.A.R.V.I.S." not in page and "HEARTH" in page, page[:400])
    r = req("GET", "/family")
    check("the page's old address leads there", r[0] == 302 and r[2]["Location"] == "/settings", r)
    st, d, _ = req("GET", "/frontdoor/api/family")
    check("it says it is a hub without a family, and has no people", st == 200 and d["single"] and d["members"] == [] and d["assistant"] == "Hearth" and d["relay"]["set"] is False, d)
    st, d, _ = req("GET", "/frontdoor/api/brains")
    check("the brains are there to look at, never their keys", d["look"] and d["brains"][0]["has_key"] and SECRET not in json.dumps(d), d)
    st, d, _ = req("GET", "/frontdoor/api/health?fresh=1")
    check("the hub's health is on it", st == 200 and {"brain", "push", "disk"} <= {c["id"] for c in d["checks"]}, d)

    # ---- the passcode
    before = open(CONF).read()
    shut = [req("GET", "/frontdoor/api/setup"), req("GET", "/frontdoor/api/change")] + [req("POST", "/frontdoor/api/" + r, b) for r, b in (
        ("assistant", {"name": "Mallory"}), ("relay-key", {"key": KEY}), ("setting", {"item": "ha", "clear": True}), ("brain-models", {"where": "home", "url": HOUSE}),
        ("brain", {"where": "home", "url": HOUSE, "model": "x", "anyway": True}), ("backup", {"state": "off"}), ("lock", {}))]
    check("nothing can be changed, and no address read, without the passcode", [x[0] for x in shut] == [401] * 9 and open(CONF).read() == before and not SEEN, shut)
    check("the page says how to get one", req("GET", "/frontdoor/api/family")[1]["lock"] == "none")
    out = __import__("subprocess").run([sys.executable, os.path.join(WORK, "settings_link.py")], capture_output=True, text=True, env=dict(os.environ, JARVIS_CONFIG=CONF))
    code = __import__("re").search(r"[a-z0-9]{4}(?:-[a-z0-9]{4}){3}", out.stdout).group(0)
    lockfile = os.path.join(WORK, "data", "settings-lock.json")
    check("setup.sh passcode prints a one-time code and keeps only a hash of it, for its own user only",
          code not in open(lockfile).read() and os.stat(lockfile).st_mode & 0o777 == 0o600 and req("GET", "/frontdoor/api/family")[1]["lock"] == "code", out)
    check("a wrong code opens nothing, and a short passcode is no passcode", req("POST", "/frontdoor/api/unlock", {"code": "aaaa-bbbb-cccc-dddd", "passcode": "long enough"})[0] == 403
          and req("POST", "/frontdoor/api/unlock", {"code": code, "passcode": "abc"})[0] == 400)
    st, d, h = req("POST", "/frontdoor/api/unlock", {"code": code.upper(), "passcode": "garden gate"})
    ck = (h.get("Set-Cookie") or "").split(";")[0]
    check("the code chooses the passcode, once", st == 200 and "HttpOnly" in h["Set-Cookie"] and "SameSite=Strict" in h["Set-Cookie"]
          and req("POST", "/frontdoor/api/unlock", {"code": code, "passcode": "another one"})[0] == 403 and "garden" not in open(lockfile).read())
    _req = req

    def req(method, path, body=None, **head):         # from here on: the browser that typed it
        return _req(method, path, body, **dict({"Cookie": ck}, **head))

    check("the passcode opens it in another browser; a wrong one does not", _req("POST", "/frontdoor/api/unlock", {"passcode": "garden gate"})[0] == 200
          and _req("POST", "/frontdoor/api/unlock", {"passcode": "garden fence"})[0] == 403)
    tries = [_req("POST", "/frontdoor/api/unlock", {"passcode": f"guess {i} it"})[0] for i in range(6)]
    check("guessing stops after five wrong tries, for the right one too", tries[-1] == 429 and tries.count(403) <= 5
          and _req("POST", "/frontdoor/api/unlock", {"passcode": "garden gate"})[0] == 429, tries)
    SL.WRONG.clear()
    n = [SL.unlock(SL._device(f"2001:db8:1:2::{i:x}"), {"passcode": f"guess {i} it"})[1] for i in range(1, 60)]
    check("one device can't use up everybody's tries by changing its IPv6 address", n.count(403) == 5 and SL.unlock(SL._device("192.168.1.77"), {"passcode": "garden gate"})[1] == 200, n)
    SL.WRONG.clear()
    r = _req("POST", "/calls_mynumber", {"number": "+1 415 555 0134"})
    check("without the passcode nobody changes the number that is rung", r[0] in (401, 404) and "4155550134" not in open(CONF).read(), r)
    check("... and the way to it is said", SL.may_change(type("H", (), {"headers": {}})(), {}) is False and SL.may_change(None, {"server": {"door_secret": "x"}}) is True and "passcode" in SL.UNLOCK_FIRST)
    SL._keep(dict(SL.lock_state(), open=dict(SL.OPEN))); SL.OPEN.clear()
    check("who was in stays in when the hub starts again, and the file holds no cookie", req("GET", "/frontdoor/api/setup")[0] == 200 and ck.split("=")[1] not in open(lockfile).read())

    # ---- the connections
    HA = {"item": "ha", "values": {"url": HOUSE, "token": "bad-token-1"}}
    n = len(AGAIN)
    r = req("POST", "/frontdoor/api/setting", HA)
    check("what was typed is tried first: a refused token is not saved", r[0] == 400 and "refused the key" in r[1]["error"] and not saved()["home_assistant"].get("token") and len(AGAIN) == n, r)
    r = req("POST", "/frontdoor/api/setting", {"item": "ha", "values": {"url": HOUSE + "/", "token": "good-token-1"}})
    check("a good one is saved, the hub starts again, and nothing else in the file changed", r[0] == 200 and saved()["home_assistant"]["token"] == "good-token-1"
          and saved()["home_assistant"]["url"] == HOUSE and len(AGAIN) == n + 1 and saved()["my_own"] == {"kept": True}, r)
    d = req("GET", "/frontdoor/api/setup")[1]
    ha = next(i for i in d["items"] if i["id"] == "ha")
    check("a key never comes back out: only that it is set", ha["on"] and ha["fields"][0]["value"] == HOUSE and ha["fields"][1]["set"] is True and "good-token-1" not in json.dumps(d), ha)
    n = len(SEEN)
    r = req("POST", "/frontdoor/api/setting", {"item": "ha", "values": {"url": HOUSE.replace("127.0.0.1", "localhost"), "token": ""}, "anyway": True})
    check("a stored key is never sent to a new address: it has to be typed again", r[0] == 400 and "typed again" in r[1]["error"] and len(SEEN) == n, r)
    c0 = {"network_review": {"unifi": {"url": "https://192.168.1.1", "api_key": "stored-key", "own_certificate": False}}}
    import hub_settings as HS
    def tick(cfg, **v):
        try:
            return HS.change(cfg, "unifi", dict({"url": "https://192.168.1.1", "key": ""}, **v))[0]["network_review"]["unifi"]["own_certificate"]
        except HS.No as e:
            return str(e)
    fk = [f["key"] for f in HS.item("unifi")["fields"]]
    c1 = json.loads(json.dumps(c0)); c1["network_review"]["unifi"]["own_certificate"] = True
    got = (tick(c0, own=True), tick(c1, own=True), tick(c1, own=False), tick(c0, own=True, key="typed-again"))
    check("nor to an address whose certificate is no longer checked: ticking that box asks for the key again", "typed again" in str(got[0]) and got[1:] == (True, False, True), (got, fk))
    bad = [req("POST", "/frontdoor/api/setting", b)[0] for b in (
        {"item": "server", "values": {}}, {"item": "ha", "values": {"path": "x"}}, {"item": "ha", "values": {"url": "file:///etc/passwd", "token": "x"}},
        {"item": "ha", "values": {"url": "http://a:b@192.168.1.5", "token": "x"}}, {"item": "ha", "values": {"url": HOUSE, "token": "a b"}}, {"item": "ha", "values": "x"},
        {"item": "outside", "values": {"team": "a b", "aud": "zz", "name": "x"}}, {"item": "leads", "values": {"link": "https://evil.example/x"}})]
    check("only what is on the list, and only in its form", bad == [400] * 8 and saved()["home_assistant"]["token"] == "good-token-1", bad)
    r = req("POST", "/frontdoor/api/setting", {"item": "search", "values": {"url": HOUSE[7:]}})
    check("web search: tried, saved and switched on", r[0] == 200 and saved()["web"]["enabled"] is True and saved()["web"]["searxng_url"] == HOUSE, r)
    r = req("POST", "/frontdoor/api/setting", {"item": "gpuwatch", "values": {"url": "http://127.0.0.1:9", "token": "t1"}, "anyway": True})
    check("saved all the same when that is asked for, and it says so", r[0] == 200 and "did not work" in r[1]["say"] and saved()["gpuwatch"]["token"] == "t1", r)
    r = req("POST", "/frontdoor/api/setting", {"item": "gpuwatch", "clear": True})
    check("a connection can be taken out again", r[0] == 200 and not saved()["gpuwatch"]["token"] and not saved()["gpuwatch"]["url"], r)
    aud = "ab" * 32
    r = req("POST", "/frontdoor/api/setting", {"item": "outside", "values": {"team": "Smith", "aud": aud, "name": "https://hearth.smith.net/", "proxy": "192.168.1.5"}, "anyway": True})
    srv = saved()["server"]
    check("away from home: the same settings as setup.sh outside, with the name and the proxy", r[0] == 200 and srv["cloudflare_access"] == {"team_domain": "smith.cloudflareaccess.com", "aud": aud}
          and srv["public_name"] == "hearth.smith.net" and srv["trusted_proxies"] == ["192.168.1.5"], (r, srv))
    req("POST", "/frontdoor/api/setting", {"item": "outside", "clear": True})
    check("and closed again", "cloudflare_access" not in saved()["server"] and saved()["server"]["public_name"] == "hearth.smith.net")

    # ---- where it thinks
    r1, r2 = req("POST", "/frontdoor/api/brain-models", {"where": "home", "url": HOUSE[7:]}), req("POST", "/frontdoor/api/brain-models", {"where": "home", "url": HOUSE[7:], "key": "model-key"})
    check("a model server's models, with its key", r1[0] == 400 and "key" in r1[1]["error"] and r2[1] == {"models": ["qwen-small", "qwen-big"]}, (r1, r2))
    check("the stored key is not sent there", all(SECRET not in a for _, a in SEEN))
    r = req("POST", "/frontdoor/api/brain", {"where": "home", "url": HOUSE, "key": "model-key", "model": "qwen-small"})
    check("a model that does not answer is not saved", r[0] == 400 and saved()["brains"]["network"]["model"] == "demo-27b", r)
    r = req("POST", "/frontdoor/api/brain", {"where": "home", "url": HOUSE, "key": "model-key", "model": "qwen-big"})
    check("one that does is the everyday brain", r[0] == 200 and saved()["brains"]["network"]["model"] == "qwen-big" and saved()["brains"]["network"]["api_key"] == "model-key"
          and saved()["network"]["models_lan_only"] is True, r)
    check("a cloud service needs its key, and nothing on the internet was asked here", req("POST", "/frontdoor/api/brain-models", {"where": "openai"})[0] == 400
          and req("POST", "/frontdoor/api/brain-models", {"where": "cloud", "url": "http://plain.example", "key": "k"})[0] == 400)

    # ---- the nightly backup: root's helper, which takes nothing else from here
    SL.ASK.update(request=os.path.join(WORK, "change", "request.json"), status=os.path.join(WORK, "status.json"))
    r = req("POST", "/frontdoor/api/backup", {"state": "on"})
    check("without root's helper it says what to type at the server", r[0] == 409 and "--nightly on" in r[1]["error"], r)
    os.makedirs(os.path.join(WORK, "change")); json.dump({"id": "0", "result": "enabled"}, open(SL.ASK["status"], "w"))
    r = req("POST", "/frontdoor/api/backup", {"state": "on"})
    asked = json.load(open(SL.ASK["request"]))
    sys.path.insert(0, os.path.join(SRC, "deploy"))
    import family_change as FC
    ran = []
    FC.subprocess = type("P", (), {"run": staticmethod(lambda cmd, **k: ran.append((cmd, k)) or type("R", (), {"returncode": 0, "stderr": ""})()), "DEVNULL": -3, "PIPE": -1,
                                   "TimeoutExpired": __import__("subprocess").TimeoutExpired})
    os.makedirs(os.path.join(WORK, "clone", "deploy")); open(os.path.join(WORK, "clone", "deploy", "family_setup.py"), "w").close()
    shutil.copy(os.path.join(SRC, "VERSION"), os.path.join(WORK, "clone"))
    hc = os.path.join(WORK, "helper.json")
    json.dump({"clone": os.path.join(WORK, "clone"), "prefix": WORK, "state": os.path.join(WORK, "state"), "request": SL.ASK["request"], "only": ["backup"]}, open(hc, "w"))
    old_argv, sys.argv = sys.argv, ["x", "--conf", hc]
    FC.main()
    one = json.load(open(os.path.join(WORK, "state", "status.json")))
    json.dump({"id": "ab12cd", "action": "add", "by": "hub", "name": "Mallory", "role": "adult"}, open(SL.ASK["request"], "w"))
    FC.main()
    two = json.load(open(os.path.join(WORK, "state", "status.json")))
    sys.argv = old_argv
    check("the backup is asked of root, which runs the clone's backup.py and refuses anything else from such a hub", r[0] == 202 and asked["action"] == "backup" and one["result"] == "done" and
          one["id"] == asked["id"] and len(ran) == 1 and ran[0][0][-3:] == [WORK, "--nightly", "on"] and two["result"] == "failed", (r, one, two, ran))
    AGAIN.clear()

    st, d, _ = req("POST", "/frontdoor/api/assistant", {"name": "Rosie"})
    check("a new name is saved and used at once, without a restart, and nothing else in the file changes",
          st == 200 and saved()["app"]["name"] == "Rosie" and name_link.name(cfg) == "Rosie" and saved()["my_own"] == {"kept": True} and saved()["brains"]["network"]["model"] == "qwen-big" and not AGAIN
          and "ROSIE" in req("GET", "/settings")[1], (st, d))
    check("something that is no name is refused", req("POST", "/frontdoor/api/assistant", {"name": "<b>"})[0] == 400 and saved()["app"]["name"] == "Rosie")

    n = len(ASKED)
    check("something that is no key goes nowhere", req("POST", "/frontdoor/api/relay-key", {"key": "hello"})[0] == 400 and len(ASKED) == n)
    ANSWERS[:] = [(409, '{"ok": false, "reason": "this key was already used by another household"}')]
    st, d, _ = req("POST", "/frontdoor/api/relay-key", {"key": KEY})
    check("why a key is refused is said, and nothing is switched on", st == 400 and "already used" in d["error"] and "push_relay" not in saved()["app"], (st, d))
    ANSWERS[:] = [(200, json.dumps({"ok": True, "active": True, "plan": "key-year", "until": UNTIL}))]
    st, d, _ = req("POST", "/frontdoor/api/relay-key", {"key": KEY.lower().replace("-", " ")})
    tok = saved()["app"]["push_relay"]["token"]
    check("a good key: saved, and the running hub uses it at once", st == 200 and "until" in d["say"] and PR.settings(cfg)["token"] == tok and "push_relay_waiting" not in saved()["app"], (st, d))
    st, d, _ = req("GET", "/frontdoor/api/family")
    check("the page says until when, and never shows the hub's token or the key", d["relay"]["set"] and PR.day(UNTIL) in d["relay"]["words"] and tok not in json.dumps(d) and "ABCDE" not in open(CONF).read(), d)
    check("another website can't change anything here", req("POST", "/frontdoor/api/assistant", {"name": "Evil"}, Origin="https://evil.example")[0] == 403
          and req("POST", "/frontdoor/api/relay-key", {"key": KEY}, Origin="https://evil.example")[0] == 403 and saved()["app"]["name"] == "Rosie")
    check("a page whose own name was pointed at this machine can't either", req("GET", "/settings", Host="evil.example")[0] == 403)
    check("a hub without a family still has no sign-in to talk to", req("POST", "/frontdoor/api/login", {"name": "x", "password": "y"})[0] == 404 and req("GET", "/frontdoor/me.js")[0] == 404)

    keep = dict(cfg)
    cfg["server"] = dict(cfg.get("server") or {}, door_secret="s" * 32)
    got = [req("GET", p, X_Jarvis_Door="s" * 32)[0] for p in ("/settings", "/frontdoor/api/family", "/frontdoor/api/setup")] + [req("POST", "/frontdoor/api/assistant", {"name": "Mallory"}, X_Jarvis_Door="s" * 32)[0]]
    check("in a family nobody's own Jarvis answers any of it: that is the sign-in's, for masters", got == [404] * 4 and saved()["app"]["name"] == "Rosie", got)
    cfg.clear(); cfg.update(keep)

    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        sync_playwright = None
        print("NOTE the browser part needs Playwright")
    if sync_playwright is not None:
        try:
            with sync_playwright() as pw:
                br = pw.chromium.launch()
                p = br.new_page(viewport={"width": 1000, "height": 1250})
                errors = []
                p.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
                p.on("pageerror", lambda e: errors.append(str(e)))
                p.goto(f"http://127.0.0.1:{PORT}/settings")
                p.wait_for_selector("text=Hub health")

                def part(name):
                    p.get_by_role("tab", name=name).click()
                    return p.inner_text("body")
                names = lambda: [t.inner_text().strip() for t in p.get_by_role("tab").all()]     # noqa: E731
                p.get_by_role("tab", name="Brains").wait_for()
                check("the brains are there to look at", "demo-27b" in part("Brains") and "Hub health" not in p.inner_text("body"))
                check("in a browser: before the passcode there is only something to look at", "Type the passcode" in p.inner_text("body") and not {"Assistant", "Connections"} & set(names())
                      and p.locator("text=Try and save").count() == 0)
                p.fill("[aria-label='Passcode']", "garden gate"); p.get_by_role("button", name="Unlock").click()
                p.get_by_role("tab", name="Connections").wait_for()
                check("the page is in parts, one at a time", names() == ["Health", "Assistant", "Brains", "Connections", "People"] and p.get_by_role("tab", selected=True).count() == 1, names())
                body = "".join(part(n) for n in names())
                check("the backup is with the hub's health", "Nightly backup" in part("Health") and "Nightly backup" not in part("Connections"))
                p.set_viewport_size({"width": 390, "height": 844})
                check("it fits a phone", not p.evaluate("document.documentElement.scrollWidth > innerWidth"))
                p.set_viewport_size({"width": 1000, "height": 1250})
                check("a link can lead straight to a part", p.url.endswith("#connections"))
                part("Assistant")
                check("in a browser: the name, the key, the health, the brains and how to become a family; nothing about people or sign-ins",
                      all(x in body for x in ("Your assistant's name", "Notifications key", "Hub health", "Brains", "Connections", "Home Assistant", "Away from home", "More than one person?")) and
                      not any(x in body for x in ("Add someone", "Who uses which brain", "Signed-in devices", "Add a brain")), body[:1500])
                ANSWERS[:] = [(200, json.dumps({"ok": True, "active": True, "plan": "key-30", "until": UNTIL + 30 * 86400}))]
                p.fill("[aria-label='Notifications key']", KEY); p.click("text=Use key")
                p.wait_for_selector("text=The key is good")
                check("a key typed there works, and the new date is shown", PR.day(UNTIL + 30 * 86400) in p.inner_text("#admin") and p.get_by_role("tab", selected=True).inner_text() == "Assistant", p.inner_text("#admin")[:800])
                ANSWERS[:] = [(404, '{"ok": false, "reason": "no key like that: check it letter by letter"}')]
                p.fill("[aria-label='Notifications key']", KEY); p.click("text=Use key")
                p.wait_for_selector("text=letter by letter")
                p.fill("[aria-label='Name of the assistant']", "Hearth"); p.click("text=Save name")
                end = time.time() + 15
                while "Hearth" not in p.title() and time.time() < end:
                    p.wait_for_timeout(100)
                check("the name on the page follows", "Hearth" in p.title(), p.title())
                p.get_by_role("tab", name="Connections").wait_for(); part("Connections")
                p.click("[aria-label='Set up Zabbix']"); p.fill("[aria-label='Zabbix: Address']", HOUSE); p.fill("[aria-label='Zabbix: API token']", "zz"); p.locator("[data-form]").get_by_role("button", name="Try and save").click()
                p.wait_for_selector("text=Not saved: ")
                check("a connection that does not work says why, and what was typed is still there", p.input_value("[aria-label='Zabbix: Address']") == HOUSE, p.inner_text("#cnote"))
                p.click("[aria-label='Change Home Assistant']")
                check("one form at a time, with the address filled in and the key left out", p.locator("[data-form]").count() == 1 and p.input_value("[aria-label='Home Assistant: Address']") == HOUSE
                      and p.input_value("[aria-label='Home Assistant: Token']") == "")
                p.locator("[data-form]").get_by_role("button", name="Try and save").click(); p.wait_for_selector("text=accepted the token")
                part("Brains"); p.click("text=Change where it thinks"); p.fill("[aria-label='Address of the model server']", HOUSE); p.fill("[aria-label='Key']", "model-key"); p.click("text=Find models")
                p.wait_for_selector("text=2 models"); p.fill("[aria-label='Model']", "qwen-big"); p.locator("#brains").get_by_role("button", name="Try and save").click(); p.wait_for_selector("text=ready (qwen-big)")
                check("where it thinks can be changed there, start to finish", True)
                if os.environ.get("PICTURE"):
                    part("Connections"); p.click("[aria-label='Set up UniFi']")
                    p.screenshot(path=os.environ["PICTURE"], full_page=True)
                check("no script or policy errors", not [e for e in errors if "400" not in e], errors[:3])
                p.goto(f"http://127.0.0.1:{PORT}/")
                p.wait_for_selector("#settingsChip", timeout=20000)
                p.evaluate("document.getElementById('settingsChip').click()")
                p.wait_for_url("**/settings")
                check("the main page has a way to it", True)
                br.close()
        except Exception as e:  # noqa: BLE001
            if "Executable doesn't exist" in str(e) or "playwright install" in str(e):
                print("NOTE no browser for Playwright here")
            else:
                check("the page in a browser", False, e)
finally:
    httpd.shutdown(); os.chdir("/"); shutil.rmtree(WORK, ignore_errors=True)
print(f"\n{sum(RESULTS)} of {len(RESULTS)} checks passed")
sys.exit(0 if all(RESULTS) else 1)
