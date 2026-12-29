#!/usr/bin/env python3
"""Section M: the family — one sign-in, a private Jarvis per person, family notes, children's limits.

Runs two real Jarvis copies (Sam, adult; Quinn, child) on loopback ports and the front door in front of them.
Needs the throwaway test Postgres (127.0.0.1:55432, scratchpad/pgtest/start.sh) for the family database parts; without
it those checks print WARN skipped and the file-backed parts still run.

    python3 tests/test_section_m.py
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
import time

SRC = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, SRC)
RESULTS = []
PG = {"url": "postgresql://jarvis@127.0.0.1:55432/jarvis", "password": "testpass-123"}


def check(name, ok, detail=""):
    RESULTS.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + name + (f"  ({str(detail)[:240]})" if detail and not ok else ""))


def free_port():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close(); return p


import pgwire  # noqa: E402

try:
    _c = pgwire.connect(PG["url"], password=PG["password"], timeout=3); _c.close(); HAVE_PG = True
except Exception:  # noqa: BLE001
    HAVE_PG = False
    print("WARN skipped: no test Postgres on 127.0.0.1:55432 (the family-database checks need it)")

sys.path.insert(0, os.path.join(SRC, "deploy"))
import family_setup as FS  # noqa: E402
import frontdoor as FD  # noqa: E402

WORK = tempfile.mkdtemp(prefix="jarvis-m-")
hub = json.load(open(os.path.join(SRC, "deploy", "config.hub.json")))
hub.pop("database", None)
SUF = "_mt"
logins = {}
if HAVE_PG:
    a = pgwire.connect(PG["url"], password=PG["password"], timeout=10)
    for db in ("jarvis_family" + SUF, "jarvis_avery" + SUF):
        a.run(f"drop database if exists {db}")
    for r in ("jarvis_family_rw" + SUF, "jarvis_family_ro" + SUF, "jarvis_avery" + SUF):
        a.run(f"drop role if exists {r}")
    for r in ("jarvis_family_rw" + SUF, "jarvis_family_ro" + SUF, "jarvis_avery" + SUF):
        logins[r] = __import__("secrets").token_urlsafe(24)
    FS.ensure_role_db(a, "jarvis_family_rw" + SUF, logins["jarvis_family_rw" + SUF], "jarvis_family" + SUF)
    FS.ensure_role_db(a, "jarvis_family_ro" + SUF, logins["jarvis_family_ro" + SUF])
    a.run(f"grant connect on database jarvis_family{SUF} to jarvis_family_ro{SUF}")
    FS.ensure_role_db(a, "jarvis_avery" + SUF, logins["jarvis_avery" + SUF], "jarvis_avery" + SUF)
    a.close()
    FAM_RW = f"postgresql://jarvis_family_rw{SUF}@127.0.0.1:55432/jarvis_family{SUF}"
    FAM_RO = f"postgresql://jarvis_family_ro{SUF}@127.0.0.1:55432/jarvis_family{SUF}"
    rw = pgwire.connect(FAM_RW, password=logins["jarvis_family_rw" + SUF], timeout=10)
    import family_link  # noqa: E402
    rw.run(family_link.SCHEMA)
    for sql in FD.Store.SCHEMA:
        rw.run(sql)
    rw.run("revoke all on all tables in schema public from public")
    rw.run(f"grant select on family_notes, family_limits to jarvis_family_ro{SUF}")
    rw.close()

# ---- two Jarvis copies
members = [{"id": "sam", "name": "Sam", "role": "adult"}, {"id": "quinn", "name": "Quinn", "role": "child"}]
procs = []
DOOR_PORT = free_port()
for m in members:
    m["port"], m["secret"] = free_port(), __import__("secrets").token_urlsafe(24)
    m["home"] = os.path.join(WORK, m["id"])
    os.makedirs(m["home"])
    for f in os.listdir(SRC):
        p = os.path.join(SRC, f)
        if f.endswith(".py") or f in ("bays", "viewer", "agent"):
            (shutil.copytree(p, os.path.join(m["home"], f), ignore=shutil.ignore_patterns("__pycache__", "vendor"))
             if os.path.isdir(p) else shutil.copy(p, os.path.join(m["home"], f)))
    os.makedirs(os.path.join(m["home"], "viewer", "vendor"), exist_ok=True)
    os.makedirs(os.path.join(m["home"], "notes"))
    open(os.path.join(m["home"], "notes", f"{m['name']} private.md"), "w").write(f"# {m['name']} private\n\nOnly {m['name']} sees this.\n")
    fam = ({"name": "Testfamily", "can_write": m["role"] == "adult",
            "database": {"url": FAM_RW if m["role"] == "adult" else FAM_RO,
                         "password": logins["jarvis_family_rw" + SUF] if m["role"] == "adult" else logins["jarvis_family_ro" + SUF]}}
           if HAVE_PG else {"name": "Testfamily"})
    cfg = FS.member_config(hub, m, m["port"], m["secret"], fam, {}, DOOR_PORT)
    cfg["notes_dir"] = "notes"
    json.dump(cfg, open(os.path.join(m["home"], "config.json"), "w"), indent=2)
    subprocess.run([sys.executable, "build.py"], cwd=m["home"], capture_output=True, timeout=120)
    procs.append(subprocess.Popen([sys.executable, "server.py"], cwd=m["home"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                  env=dict(os.environ, KG_HOST="127.0.0.1", KG_PORT=str(m["port"]))))

# ---- the front door
famdir = os.path.join(WORK, "family")
os.makedirs(famdir)
fj = os.path.join(famdir, "family.json")
door_cfg = {"family": "Testfamily", "public_name": "jarvis.test.lan", "host": "127.0.0.1", "port": DOOR_PORT, "trusted_proxies": [],
            "members": [{k: m[k] for k in ("id", "name", "role", "port", "secret")} for m in members]}
if HAVE_PG:
    door_cfg["database"] = {"url": FAM_RW, "password": logins["jarvis_family_rw" + SUF]}
json.dump(door_cfg, open(fj, "w"))
store = FD.Store(FD.load_cfg(fj), fj)
codes = {}
for m in members:
    codes[m["id"]] = FD.setup_code()
    store.set_setup_code(m["id"], FD.hash_secret(codes[m["id"]]), "test")
procs.append(subprocess.Popen([sys.executable, os.path.join(SRC, "frontdoor.py"), fj], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL))


def wait(port, path="/", hdr=None):
    for _ in range(80):
        try:
            c = http.client.HTTPConnection("127.0.0.1", port, timeout=2); c.request("GET", path, headers=hdr or {}); c.getresponse().read(); c.close()
            return True
        except OSError:
            time.sleep(0.25)
    return False


for m in members:
    wait(m["port"], "/api/relay", {"X-Jarvis-Door": m["secret"]})
wait(DOOR_PORT, "/login")


def req(method, path, body=None, cookie=None, origin="http://jarvis.test.lan", accept="application/json", port=DOOR_PORT, extra=None):
    h = {"Host": "jarvis.test.lan", "Accept": accept}
    if origin and method == "POST":
        h["Origin"] = origin
    if cookie:
        h["Cookie"] = f"{FD.COOKIE}={cookie}"
    if body is not None:
        h["Content-Type"] = "application/json"
    h.update(extra or {})
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=30)
    c.request(method, path, body=json.dumps(body) if body is not None else None, headers=h)
    r = c.getresponse()
    data = r.read()
    c.close()
    try:
        j = json.loads(data or b"{}")
    except ValueError:
        j = None
    return r.status, dict(r.getheaders()), data, j


def sign_in(mid, name, new_pw):
    st, _, _, j = req("POST", "/frontdoor/api/login", {"name": name, "code": codes[mid]})
    if st != 200:
        return None, (st, j)
    st, hd, _, j = req("POST", "/frontdoor/api/setup", {"setup": j["setup"], "password": new_pw})
    m = re.search(FD.COOKIE + r"=([^;]+)", hd.get("Set-Cookie", ""))
    return (m.group(1) if m else None), (st, j, hd.get("Set-Cookie"))


try:
    # ---- signed out
    st, hd, _, _ = req("GET", "/", accept="text/html")
    check("signed out: the page sends you to the sign-in", st == 302 and hd.get("Location", "").startswith("/login"), (st, hd))
    st, _, _, j = req("GET", "/api/people")
    check("signed out: Jarvis's API answers 'please sign in' (401)", st == 401, (st, j))
    st, _, body, _ = req("GET", "/login", accept="text/html")
    check("the sign-in page is served (and names the family)", st == 200 and b"Testfamily" in body and b"Jarvis \xc2\xb7 sign in" in body)
    st, _, _, _ = req("POST", "/frontdoor/api/login", {"name": "Sam", "password": "x"}, origin="https://evil.example")
    check("a sign-in posted from another website is refused", st == 403, st)
    # ---- first sign-in with a setup code, then a passphrase
    sam, info = sign_in("sam", "Sam", "sam-pass-1234")
    check("first sign-in: setup code -> choose a passphrase -> signed in", bool(sam), info)
    check("the sign-in cookie is HttpOnly and SameSite", "HttpOnly" in str(info[2]) and "SameSite=Lax" in str(info[2]), info[2])
    st, _, _, _ = req("POST", "/frontdoor/api/login", {"name": "Sam", "code": codes["sam"]})
    check("a setup code works once only", st == 401, st)
    st, hd, _, _ = req("POST", "/frontdoor/api/login", {"name": "sam", "password": "sam-pass-1234"})
    check("sign in again with the passphrase (name in any case)", st == 200 and FD.COOKIE in hd.get("Set-Cookie", ""), st)
    quinn, info = sign_in("quinn", "Quinn", "quinn-pass-99")
    check("the child signs in the same way", bool(quinn), info)
    # ---- each person reaches only their own Jarvis
    st, _, _, j = req("GET", "/api/people", cookie=sam)
    check("Sam's sign-in reaches Sam's Jarvis", st == 200 and j.get("owner") == "Sam", (st, j))
    st, _, _, j = req("GET", "/api/people", cookie=quinn)
    check("Quinn's sign-in reaches Quinn's Jarvis", st == 200 and j.get("owner") == "Quinn", (st, j))
    st, _, body, _ = req("GET", "/", cookie=sam, accept="text/html")
    check("the page arrives with the family bar (me.js) injected", st == 200 and b"/frontdoor/me.js" in body, st)
    st, _, body, _ = req("GET", "/frontdoor/me.js", cookie=quinn)
    check("me.js tells the page who is signed in (and hides the who-is-it picker)", b'"Quinn"' in body and b"whoChip" in body)
    st, _, _, j = req("POST", "/reset", {"person": "someone else"}, cookie=sam)
    check("a JSON POST passes through to the person's Jarvis", st == 200, (st, j))
    # ---- children vs adults
    st, _, _, j = req("POST", "/frontdoor/api/view", {"member": "sam"}, cookie=quinn)
    check("a child cannot open a parent's Jarvis", st == 403, (st, j))
    st, _, _, _ = req("GET", "/family", cookie=quinn, accept="text/html")
    check("a child cannot open the settings page", st == 403, st)
    st, _, _, j = req("POST", "/frontdoor/api/view", {"member": "quinn"}, cookie=sam)
    st2, _, _, j2 = req("GET", "/api/people", cookie=sam)
    check("a parent can open a child's Jarvis (everything)", st == 200 and j2.get("owner") == "Quinn", (j, j2))
    st, _, body, _ = req("GET", "/frontdoor/me.js", cookie=sam)
    check("...and the page says so ('Viewing Quinn's Jarvis', Back to mine)", b'"viewing": "Quinn"' in body, body[:200])
    req("POST", "/frontdoor/api/view", {"member": None}, cookie=sam)
    st, _, _, j = req("GET", "/api/people", cookie=sam)
    check("...and back to their own", j.get("owner") == "Sam", j)
    st, _, _, j = req("GET", "/frontdoor/api/family", cookie=sam)
    names = {m["name"]: m for m in (j or {}).get("members", [])}
    check("the settings page lists everyone, passphrases set, both Jarvis running",
          st == 200 and names.get("Quinn", {}).get("passphrase") and names.get("Sam", {}).get("up") and names.get("Quinn", {}).get("up"), j)
    st, _, _, j = req("POST", "/frontdoor/api/reset", {"member": "sam"}, cookie=quinn)
    check("a child cannot reset anyone's passphrase", st == 403, (st, j))
    # ---- skipping the door
    st, _, _, _ = req("GET", "/api/people", port=members[0]["port"])
    check("Sam's Jarvis refuses a request that skipped the sign-in (no secret)", st == 403, st)
    st, _, _, _ = req("GET", "/api/people", port=members[0]["port"], extra={"X-Jarvis-Door": members[1]["secret"]})
    check("...and refuses Quinn's secret (each Jarvis has its own)", st == 403, st)
    st, _, _, j = req("GET", "/api/people", port=members[0]["port"], extra={"X-Jarvis-Door": members[0]["secret"]})
    check("...and answers its own front door's secret", st == 200 and j.get("owner") == "Sam", st)
    # ---- 2.5.0: scripts travel packed, and only once
    import gzip
    zip_ = {"Accept-Encoding": "gzip, deflate, br"}
    plain = open(os.path.join(SRC, "viewer", "v8", "galaxy.js"), "rb").read()
    st, h1, data, _ = req("GET", "/v8/galaxy.js", cookie=sam, extra=zip_)
    h1 = {k.lower(): v for k, v in dict(h1).items()}
    check("a script comes packed through the front door, and is whole", st == 200 and h1.get("content-encoding") == "gzip" and len(data) < len(plain) / 2 and b"galaxy" in gzip.decompress(data), (st, h1, len(data)))
    st, h2, data, _ = req("GET", "/v8/galaxy.js", cookie=sam)
    check("who can't unpack gets it as it is", st == 200 and "content-encoding" not in {k.lower() for k in dict(h2)} and len(data) > len(plain) * .9, (st, len(data)))
    check("a browser that has it is only told so, by the mark or by the date", all(req("GET", "/v8/galaxy.js", cookie=sam, extra={**zip_, k: v})[0] == want for k, v, want in
          (("If-None-Match", h1["etag"], 304), ("If-None-Match", "W/" + h1["etag"], 304), ("If-Modified-Since", h1["last-modified"], 304), ("If-None-Match", '"old"', 200), ("If-Modified-Since", "Mon, 01 Jan 2024 00:00:00 GMT", 200))))
    st, h3, data, _ = req("GET", "/v8/graph-data.js", cookie=sam, extra=zip_)
    check("the notes too", st == 200 and b"const GRAPH" in gzip.decompress(data) and req("GET", "/v8/graph-data.js", cookie=sam, extra={**zip_, "If-None-Match": {k.lower(): v for k, v in dict(h3).items()}["etag"]})[0] == 304, st)
    st, h4, data, _ = req("GET", "/", cookie=sam, accept="text/html", extra=zip_)
    check("the page itself is not packed on the way to the front door, which writes into it", st == 200 and b"/frontdoor/me.js" in data and b"/v8/guard.js" in data, (st, data[:200]))
    st, _, _, j = req("GET", "/api/setup/missing", cookie=sam)
    check("the number on the Tools button comes alone", st == 200 and isinstance(j.get("missing"), int) and len(j) == 1, j)
    # ---- a transfer's new computer: routed by its ticket, no session
    st, _, data, j = req("GET", "/jarvis/download?ticket=sam-" + "0" * 20)
    check("a transfer ticket 'sam-…' reaches Sam's Jarvis without a sign-in (Sam's Jarvis then checks it)",
          st != 401 and not (j or {}).get("login"), (st, data[:120]))
    st, _, _, j = req("GET", "/jarvis/download?ticket=quinn-" + "0" * 20)
    check("a child's ticket goes nowhere (children don't transfer)", st == 404, (st, j))
    # ---- signing a device out
    st, _, _, j = req("GET", "/frontdoor/api/family", cookie=sam)
    dev = next(m for m in j["members"] if m["id"] == "quinn")["devices"]
    check("a parent sees the child's signed-in devices", len(dev) >= 1, dev)
    req("POST", "/frontdoor/api/devices/revoke", {"member": "quinn", "device": dev[0]["id"]}, cookie=sam)
    st, _, _, _ = req("GET", "/api/people", cookie=quinn)
    check("...and can sign one out (that device must sign in again)", st == 401, st)
    # ---- too many wrong passphrases
    sts = [req("POST", "/frontdoor/api/login", {"name": "Quinn", "password": f"wrong{i}"})[0] for i in range(10)]
    check("wrong passphrases are slowed down (429 after about 8 failures from one place)",
          429 in sts and sts.index(429) >= 6 and set(sts[:sts.index(429)]) == {401}, sts)
    # ---- children's limits
    import tools  # noqa: E402
    for mod in ("googlelink", "ha", "transfer_link", "hands_link", "missions_link"):
        try:
            __import__(mod)
        except Exception:  # noqa: BLE001
            pass
    ccfg = json.load(open(os.path.join(members[1]["home"], "config.json")))
    acfg = json.load(open(os.path.join(members[0]["home"], "config.json")))
    names_c = {t["name"] for t in tools.available(ccfg)}
    blocked = [n for n in ("gmail_send", "ha_secure_control", "transfer_here", "computer_takeover", "mission_start", "switch_brain") if n in tools.TOOLS]
    check("a child's Jarvis is not offered: sending mail, locks, transfer, screen takeover, missions, switching brain",
          blocked and not (set(blocked) & names_c), sorted(set(blocked) & names_c))
    r = tools.run(ccfg, "Quinn", "gmail_send", {"to": "x@example.com", "subject": "hi", "body": "hi"}) if "gmail_send" in tools.TOOLS else {"limited": True}
    check("...and a child's tool call is refused even if asked for directly", r.get("limited"), r)
    check("an adult's Jarvis has no limits (every tool stays possible)",
          not tools.limits(acfg) and not any(tools.limited(acfg, t) for t in tools.TOOLS.values()))
    check("a child's search uses SearXNG's strict filter", ccfg.get("web", {}).get("safesearch") == 2, ccfg.get("web"))
    import transfer_link  # noqa: E402
    check("a child may not transfer their Jarvis; the adult may", not transfer_link.allowed(ccfg, "Quinn") and transfer_link.allowed(acfg, "Sam"))
    lim = FD.limits_from({"home": False, "web": True, "send": False, "spend": False, "secure": False})
    check("the settings page's switches become limits (lights off -> 'home' group off)", "home" in lim["deny_groups"] and "send" in lim["deny_risks"], lim)
    cfg_tmp = dict(ccfg, limits=lim)
    import server as _srv  # noqa: E402
    check("a parent switching the web off stops the child's web lookups", not _srv.web_enabled(dict(cfg_tmp, limits=FD.limits_from({"web": False}))))
    # ---- family notes (family database)
    if HAVE_PG:
        import family_link as FL  # noqa: E402
        a_cfg = dict(acfg); a_cfg["family"] = dict(acfg["family"], notes_dir=os.path.join(members[0]["home"], "family-notes"))
        c_cfg = dict(ccfg); c_cfg["family"] = dict(ccfg["family"], notes_dir=os.path.join(members[1]["home"], "family-notes"))
        FL._reindex = lambda: None
        p = FL.add(a_cfg, "Sam", "Wifi", "The guest Wi-Fi password is on the fridge.")
        FL.STATE["hash"] = ""
        FL.pull(c_cfg)
        got = os.path.join(members[1]["home"], "family-notes", p)
        check("an adult's family note reaches the child's Jarvis (read-only copy)", os.path.exists(got) and "fridge" in open(got).read(), got)
        try:
            FL.add(c_cfg, "Quinn", "Hack", "no")
            ok = False
        except tools.ToolError:
            ok = True
        check("a child's Jarvis can't write family notes", ok)
        try:
            c = pgwire.connect(FAM_RO, password=logins["jarvis_family_ro" + SUF], timeout=5)
            c.run("insert into family_notes (path, body) values ('x.md', 'x')")
            ok = False
        except pgwire.Error:
            ok = True
        finally:
            c.close()
        check("...not even straight to the database (read-only login)", ok)
        try:
            c = pgwire.connect(FAM_RO, password=logins["jarvis_family_ro" + SUF], timeout=5)
            c.query("select pw_hash from family_accounts")
            ok = False
        except pgwire.Error:
            ok = True
        finally:
            c.close()
        check("a child's database login can't read the sign-in accounts", ok)
        try:
            c = pgwire.connect(f"postgresql://jarvis_avery{SUF}@127.0.0.1:55432/jarvis_family{SUF}", password=logins["jarvis_avery" + SUF], timeout=5)
            c.close()
            ok = False
        except pgwire.Error:
            ok = True
        check("a person's own database login can't even connect to another database", ok)
        r = subprocess.run([sys.executable, "build.py"], cwd=members[1]["home"], capture_output=True, text=True, timeout=120)
        idx = json.load(open(os.path.join(members[1]["home"], "brain-index.json")))
        groups = {n["group"] for n in idx["notes"]}
        check("the galaxy shows personal notes plus a 'Family' group", "Family" in groups and len(groups) >= 2, (groups, r.stdout[-200:]))
        store2 = FD.Store(FD.load_cfg(fj), fj)
        store2.set_limits("quinn", FD.limits_from({"home": False}), "sam")
        cc = dict(c_cfg)
        FL._pull_limits(cc)
        check("limits a parent sets reach the child's Jarvis through the family database", "home" in (cc.get("limits") or {}).get("deny_groups", []),
              cc.get("limits"))
        acc = store2.account("quinn")
        check("passphrases are stored only as scrypt hashes", str(acc.get("pw_hash", "")).startswith("scrypt$") and "quinn-pass" not in json.dumps(acc))
    # ---- Jarvis's own tools pass their copy's lock (door relay for headless Chrome; open_self)
    code = ("import sys, urllib.request, json; sys.path.insert(0, '.'); import languard\n"
            "base, stop = languard.door_relay(languard.self_url())\n"
            "r = urllib.request.build_opener(urllib.request.ProxyHandler({})).open(base + '/api/people', timeout=10)\n"
            "print(json.load(r)['owner']); stop()\n"
            "print(json.load(languard.open_self(urllib.request.Request(languard.self_url() + '/api/people'), 10))['owner'])")
    r = subprocess.run([sys.executable, "-c", code], cwd=members[0]["home"], capture_output=True, text=True, timeout=60,
                       env=dict(os.environ, KG_PORT=str(members[0]["port"])))
    check("preflight/drill tools reach their own Jarvis through the lock (relay + open_self)", r.stdout.split() == ["Sam", "Sam"], (r.stdout, r.stderr[-300:]))
    # ---- signing out
    st, hd, _, _ = req("POST", "/frontdoor/api/logout", {}, cookie=sam)
    st2, _, _, _ = req("GET", "/api/people", cookie=sam)
    check("sign out ends that device's sign-in", st == 200 and st2 == 401, (st, st2))
finally:
    for p in procs:
        p.terminate()
    for p in procs:
        try:
            p.wait(10)
        except Exception:  # noqa: BLE001
            p.kill()
    shutil.rmtree(WORK, ignore_errors=True)

print(f"\n{sum(RESULTS)}/{len(RESULTS)} passed")
sys.exit(0 if all(RESULTS) else 1)
