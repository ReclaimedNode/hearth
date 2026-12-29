#!/usr/bin/env python3
"""Section AK: website teardowns (site_names.py, site_marks.py, cleanchrome.py, takeapart.py, teardown_notes.py, teardown_link.py) without a brain, REA or the
internet. The websites are pages this test serves itself, REA is a small script that answers as REA 7.2.0 does, the brain has its answers ready. What needs a
browser is skipped where there is no Chrome.

    python3 tests/test_section_ak.py
"""
import http.server
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import threading
import time

SRC = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORK = tempfile.mkdtemp(prefix="jarvis-ak-")
os.environ["JARVIS_DATA"] = os.path.join(WORK, "data")
os.environ.setdefault("OUTBOUND_LOG", os.path.join(WORK, "outbound.log"))
sys.path.insert(0, SRC)
import cleanchrome  # noqa: E402
import languard  # noqa: E402
import programs  # noqa: E402
import site_marks  # noqa: E402
import site_names  # noqa: E402
import takeapart  # noqa: E402
import teardown_link  # noqa: E402
import teardown_notes  # noqa: E402

RESULTS = []


def check(name, ok, detail=""):
    RESULTS.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + name + (f"  ({str(detail)[:500]})" if detail and not ok else ""))


# ================================================================ 1. which website
for said, url in {"igloo dot inc": "https://igloo.inc", "stripe.com slash pricing": "https://stripe.com/pricing", "www dot stripe dot com": "https://www.stripe.com", "localhost colon 5001": "http://localhost:5001",
                  "igloo . inc": "https://igloo.inc", "https://a.example/x?y=1": "https://a.example/x?y=1", "the notes app": None, "": None, "3.14": None}.items():
    if site_names.address(said) != url:
        check(f"an address in “{said}”", False, site_names.address(said))
check("a spoken address is written out", True)
REAL, KNOWS, ASKED = {"igloo.inc", "stripe.com", "paper-boats.com"}, {"igloo": "igloo.inc", "stripe": " `https://www.stripe.com/`\n", "ghost": "ghost.example", "chatty": "It is stripe.com, I think."}, []
real_exists, site_names.exists = site_names.exists, lambda host, wait=0: host in REAL


def brain(system, user, most):
    ASKED.append(user)
    return KNOWS.get(user.split(": ", 1)[1], "unknown"), None


CASES = {("igloo ink", ""): ("site", "https://igloo.inc"), ("paper boats calm", ""): ("site", "https://paper-boats.com"), ("the stripe website", ""): ("site", "https://stripe.com"), ("igloo for me please", ""): ("site", "https://igloo.inc"),
         ("it", "reverse engineer the site called igloo dot inc and tell me"): ("site", "https://igloo.inc"), ("this page", ""): ("tab", ""), ("it", "how does this site scroll"): ("tab", ""),
         ("Notes.app", ""): ("app", ""), ("linear.app", ""): ("site", "https://linear.app"), ("the notes app on my mac", ""): ("app", ""), ("that zip in my downloads", ""): ("app", ""), ("~/x.dmg", ""): ("app", "")}
wrong = {k: site_names.meant(*k, brain) for k, v in CASES.items() if site_names.meant(*k, brain) != v}
check("names, pronouns, pages in front and programs are told apart", not wrong, wrong)
asks = {t: site_names.meant(t, "", brain) for t in ("it", "ghost", "chatty", "the ghost website", "some thing or other")}
check("a name that nobody knows, or whose address does not exist, brings a question and never a guess", all(k == "ask" and "address" in line for k, line in asks.values()), asks)
site_names.exists = real_exists
check("an address at home does not count as a website", not site_names.exists("localhost") and not site_names.exists("192.168.1.1"))

# ================================================================ 2. what it is made of
CODE = [("https://a.example/app/main.js?v=2", '/*! Lenis 1.1.20 */ /** @license Three.js Authors 2024 */const R="169"; class RenderPass{}; "KHR_draco_mesh_compression"; /*! The best 1.2.3 */ /*! CustomEase 3.12.5 */'),
        ("https://a.example/g.js", "/*! GSAP 3.12.5 */ window.x='ScrollTrigger'"), ("https://a.example/", "")]
found, others = site_marks.libraries(CODE, {"next": True, "gsap": "3.0.0", "scrolltrigger": True, "vue": False})
by = {f["name"]: f for f in found}
check("libraries: by licence comment (with the version), by their words, by the running page", by["Three.js"]["version"] == "r169" and by["Lenis"]["version"] == "1.1.20" and by["GSAP"] == {"name": "GSAP", "version": "3.12.5", "how": "named in g.js"}
      and by["ScrollTrigger"]["version"] == "" and "running page" in by["Next.js"]["how"] and "Vue" not in by and "main.js" in by["glTF models"]["how"], found)
check("...other licence comments are listed apart, and words like “The” are no names", [o["name"] for o in others] == ["CustomEase"], others)
f = site_marks.files([["https://www.a.example/x.JS?b=.png", "script", 1000], ["https://cdn.a.example/y.glb", "fetch", 9_000_000], ["https://fonts.other.example/f.woff2", "css", 20_000], ["https://a.example/api", "fetch", 10]], "a.example")
check("what it loads: by kind, the biggest first, and who else is asked", f["requests"] == 4 and f["by_kind"][0][:2] == ["3D models", 1] and f["third_party"] == [("fonts.other.example", 1)] and {k[0] for k in f["by_kind"]} == {"3D models", "Fonts", "Scripts", "Data"}
      and f["largest"][0][2].endswith("y.glb") and site_marks.weight(9_000_000) == "8.6 MB" and site_marks.weight(3) == "1 KB", f)

# ================================================================ 3. the notes
NOTES = os.path.join(WORK, "notes")
os.makedirs(os.path.join(NOTES, "teardowns", "assets"))


def put(name, text, age):
    p = os.path.join(NOTES, "teardowns", name)
    with open(p, "w", encoding="utf-8") as h:
        h.write(text)
    os.utime(p, (time.time() - age,) * 2)


put("stripe-com-2026-01-01.md", "# Teardown · stripe.com\n\nSite: https://stripe.com/ · captured x\n\n> v\n\n## The answer\nWaves.\n\n## The stack\n- one\n\n## Rebuild it\n1. draw\n\n## What it loads\nmuch\n\n## Evidence\n- secret\n", 100)
put("igloo-inc-2026-01-01.md", "# Teardown · igloo.inc\n\n## The answer\nIce.\n", 50)
put("REA.md", "# REA\n\nstripe igloo\n", 1)
open(os.path.join(NOTES, "private.md"), "w").write("# private")
open(os.path.join(NOTES, "teardowns", "assets", "a.png"), "wb").write(b"png")
os.symlink(os.path.join(NOTES, "private.md"), os.path.join(NOTES, "teardowns", "link.md"))
check("the list has the newest first and leaves out the note about the tool", [n["label"] for n in teardown_notes.everything(NOTES)][-2:] == ["Teardown · igloo.inc", "Teardown · stripe.com"] and not any(n["label"] == "REA" for n in teardown_notes.everything(NOTES)))
check("one is found by its name; small words alone find none", teardown_notes.named(NOTES, "the stripe one please") == "teardowns/stripe-com-2026-01-01.md" and teardown_notes.named(NOTES, "that teardown of the website") is None)
os.remove(os.path.join(NOTES, "teardowns", "link.md"))
os.symlink(os.path.join(NOTES, "private.md"), os.path.join(NOTES, "teardowns", "link.md"))
bad = [r for r in ("private.md", "teardowns/../private.md", "/etc/passwd", "teardowns/assets/a.png", "teardowns/link.md", "teardowns", "teardowns/none.md") if not teardown_notes.read(NOTES, r).get("error")]
check("nothing but a teardown can be read this way", not bad, bad)
check("...and nothing but its pictures", teardown_notes.inside(NOTES, "teardowns/assets/a.png", teardown_notes.PICTURES, "assets") and not teardown_notes.inside(NOTES, "teardowns/stripe-com-2026-01-01.md", teardown_notes.PICTURES, "assets"))
os.remove(os.path.join(NOTES, "teardowns", "link.md"))
b = teardown_notes.blueprint(NOTES, "teardowns/stripe-com-2026-01-01.md")
check("the blueprint has how it works and how to rebuild it, not the rest", b["source"] == "https://stripe.com/" and "Waves" in b["text"] and "draw" in b["text"] and "much" not in b["text"] and "secret" not in b["text"], b)
TOLD = []


def teller(system, user, most):
    TOLD.append(user)
    return "**The answer:** It is all waves, sir.\n## The stack: Hardly anything.\nEvidence: no\nFinally: That is that.", None


KEEP = os.path.join(WORK, "keep")
t1 = teardown_notes.aloud(NOTES, KEEP, teller, None, "stripe")
t2 = teardown_notes.aloud(NOTES, KEEP, teller, None, "stripe")
check("a note is told chapter by chapter, and remembered", [s["title"] for s in t1["sections"]] == ["The answer", "The stack"] and t1["sections"][0]["say"] == "It is all waves, sir." and t1["closing"] == "That is that." and not t1["cached"] and t2["cached"] and len(TOLD) == 1
      and "secret" not in TOLD[0], t1)
put("stripe-com-2026-01-01.md", "# Teardown · stripe.com\n\n## The answer\nNew.\n", 10)
check("...until it changes", not teardown_notes.aloud(NOTES, KEEP, teller, None, "stripe")["cached"])
check("a brain that fails is said so", "brain" in teardown_notes.aloud(NOTES, KEEP, lambda *a: (None, "asleep"), None, "igloo").get("error", ""))

# ================================================================ 4. the clean browser and a whole teardown
MAIN = b"/*! Lenis 1.1.20 */ new Worker('/w.js'); alert('hello');"


class Site(http.server.BaseHTTPRequestHandler):
    PAGES = {"/": b"<!doctype html><html class='lenis'><title>Paper Boats</title><script src='/main.js'></script><div class='pin-spacer' style='height:4000px'></div><img loading='lazy' src='/late.svg'>",
             "/main.js": MAIN, "/w.js": b"1", "/late.svg": b"<svg xmlns='http://www.w3.org/2000/svg'/>", "/home": b"<img src='http://127.0.0.1:%d/secret'><img src='http://localhost:%d/secret'>",
             "/fine": b"<!doctype html><p>ok<script>console.log('all good')</script>", "/bad": b"<script>nope.go()</script><script src='/gone.js'></script><script>console.error('hm', 7)</script><link rel=icon href='/favicon.ico'>"}
    seen = []

    def do_GET(self):
        Site.seen.append(self.path)
        body = self.PAGES.get(self.path)
        if self.path == "/home":
            body = body % (self.server.server_port, self.server.server_port)
        self.send_response(200 if body is not None else 404)
        self.send_header("Content-Type", {"js": "text/javascript", "svg": "image/svg+xml"}.get(self.path.rsplit(".", 1)[-1], "text/html"))
        self.send_header("Content-Length", str(len(body or b"")))
        self.end_headers()
        self.wfile.write(body or b"")

    def log_message(self, *_):
        pass


FAKE_REA = f"""#!{sys.executable}
import json, sys, urllib.request
a = sys.argv[1:]
if a == ["--version"]:
    print("v22.24.0"); sys.exit()
open({os.path.join(WORK, 'rea.log')!r}, "a").write(json.dumps(a) + "\\n")
page = next(t for t in json.load(urllib.request.build_opener(urllib.request.ProxyHandler({{}})).open(a[2] + "/json/list")) if t["id"] == a[3])      # it has to be there, on this machine
u = page["url"]
print(json.dumps({{"inspect-web-page": {{"evidence_id": "ev_1", "normalized_result": {{"scripts": {{"items": [{{"url": u + "main.js", "length": 50, "source": {{"artifact": {{"text": {MAIN.decode()!r}}}}}}}]}}}}}},
  "analyze-web-bundle": {{"evidence_id": "ev_2", "normalized_result": {{"observations": {{"routes": [{{"value": "/about"}}], "endpoints": [{{"value": "/api/boats"}}], "chunks": {{"nodes": [{{"script_key": "k", "url": u + "main.js"}}],
    "edges": [{{"from_script_key": "k", "resolved_url": u + "x.js", "kind": "dynamic_import"}}]}}}}, "inferences": []}}}}}}[a[1]]))
"""
TOOLS = os.path.join(WORK, "rea")
os.makedirs(os.path.join(TOOLS, "node_modules", "rea-agents", "scripts"))
open(os.path.join(TOOLS, "node_modules", "rea-agents", "scripts", "rea.mjs"), "w").write("")
json.dump({"version": takeapart.REA_PIN}, open(os.path.join(TOOLS, "node_modules", "rea-agents", "package.json"), "w"))
node = os.path.join(WORK, "node")
open(node, "w").write(FAKE_REA)
os.chmod(node, os.stat(node).st_mode | stat.S_IXUSR)
CFG = {"rea": {"home": TOOLS, "node": node, "headless": True}}
check("the settings of teardowns name the programs", programs.node(CFG) == node)
check("REA's own demands on Node.js", [v for v in ("v22.22.9", "v22.23.0", "v23.9.0", "v24.21.0", "v24.22.1", "v26.12.0", "v26.1.0", "v27.0.0", "v9.0.0", "") if takeapart.node_ok(v)] == ["v22.23.0", "v24.22.1", "v26.12.0", "v27.0.0"])
browser = programs.chrome({})
if not browser or os.name == "nt":
    print("SKIP the browser half (no Chrome or Chromium here)")
else:
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Site)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    AT = f"http://127.0.0.1:{server.server_port}"
    # ---- a page a builder made
    r = cleanchrome.test_page(AT + "/fine", browser, TOOLS, os.path.join(WORK, "p.png"), least=2)
    check("a page that works: no complaints, and a picture", r["ok"] and r["errors"] == [] and r["shot"] and open(os.path.join(WORK, "p.png"), "rb").read(4) == b"\x89PNG", r)
    r = cleanchrome.test_page(AT + "/bad", browser, TOOLS, least=2)
    check("a page that doesn't: what nobody caught, what it reports, what is missing; not the icon", not r["ok"] and len(r["errors"]) == 3 and any("nope is not defined" in e for e in r["errors"]) and any("gone.js" in e and "404" in e for e in r["errors"])
          and any("hm 7" in e for e in r["errors"]), r)
    r = cleanchrome.test_page(AT + "/", browser, TOOLS, least=2)
    check("a page that opens an alert() does not hold it up", r["ok"], r)
    r = [cleanchrome.test_page(u, p, TOOLS)["errors"] for u, p in ((AT, None), (AT, "/bin/false"), ("http://127.0.0.1:9/", browser))]
    check("when the browser is the problem the builder is not blamed", r[0][0].startswith("test browser") and r[1][0].startswith("test browser") and r[2][0].startswith("the page never"), r)
    # ---- it keeps to itself
    Site.seen.clear()
    with cleanchrome.Chrome(browser, TOOLS, "self-test AK", own_page=True) as chrome:
        pid, profile = chrome.program.pid, chrome.profile
        chrome.page.go(AT + "/home")
        other = subprocess.run([sys.executable, "-c", f"import sys; sys.path.insert(0, {SRC!r}); import cleanchrome; cleanchrome.clear_leftovers({os.path.join(TOOLS, 'profiles')!r})"], capture_output=True, text=True)
        check("another Jarvis that clears up leaves a browser in use alone", chrome.page.value("1 + 1") == 2, other.stderr)
    check("closed: the program and its profile are gone", not os.path.exists(profile) and subprocess.run(["pgrep", "-f", profile], capture_output=True).returncode == 1)
    with cleanchrome.Chrome(browser, TOOLS, "self-test AK") as chrome:
        for host in ("localhost", "127.0.0.1", "printer.local", "192.168.1.1"):
            try:
                chrome.page.go(f"http://{host}:{server.server_port}/secret")
                check(f"a stranger's page finds nothing at {host}", False)
            except RuntimeError as e:
                if "NAME_NOT_RESOLVED" not in str(e):
                    check(f"a stranger's page finds nothing at {host}", False, e)
    check("a browser for a stranger's page finds nothing at home", "/secret" in Site.seen and Site.seen.count("/secret") == 2, Site.seen)
    left = cleanchrome.Chrome(browser, TOOLS, "self-test AK").__enter__()
    json.dump({"jarvis": 2 ** 22 + 5, "chrome": left.program.pid}, open(os.path.join(left.profile, cleanchrome.OWNER), "w"))         # as if its Jarvis had crashed
    cleanchrome.clear_leftovers(os.path.join(TOOLS, "profiles"))
    left.program.wait(5)
    check("one left over by a Jarvis that crashed is cleared away", not os.path.exists(left.profile))
    # 2.4.3: on a slow machine Chrome's helpers can outlive it for a while and write its folder anew. Here one that doesn't listen to a friendly word and never stops writing.
    slow = cleanchrome.Chrome(browser, TOOLS, "self-test AK")
    slow.profile = tempfile.mkdtemp(prefix="clean-", dir=os.path.join(TOOLS, "profiles"))
    slow.program = subprocess.Popen(["sh", "-c", '(trap "" TERM; while :; do mkdir -p "$0/Default"; echo x >"$0/Default/late"; sleep 0.01; done) & echo up; wait', slow.profile], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, start_new_session=True)
    slow.program.stdout.readline()
    time.sleep(0.2)
    slow.close()
    time.sleep(0.5)
    check("a helper that outlives the browser is stopped too, and can't bring its folder back", not os.path.exists(slow.profile), slow.profile)
    cleanchrome._stop(slow.program.pid, cleanchrome.signal.SIGKILL)               # (should the check have failed)
    stays = tempfile.mkdtemp(prefix="clean-", dir=os.path.join(TOOLS, "profiles"))
    json.dump({"jarvis": os.getpid(), "chrome": 2 ** 22 + 5}, open(os.path.join(stays, cleanchrome.OWNER), "w"))
    cleanchrome.clear_leftovers(os.path.join(TOOLS, "profiles"))
    check("a folder of our own that could not be deleted at the time goes with the next one", not os.path.exists(stays))

    # ---- a teardown from start to end
    H, SAID, PUBLISHED = takeapart.Host, [], []
    H.cfg, H.notes = CFG, NOTES
    teardown_link.CTX["cfg"] = CFG
    H.publish, H.stars, H.related = lambda rel: PUBLISHED.append(rel) or 7, lambda: [{"label": "Jarvis at home", "group": "note", "number": 3}], lambda w: ["Boats", "Teardown · old"]
    H.build = lambda rel, brief: {"id": "m1", "brief": brief}

    def writer(system, user, most):
        SAID.append(user)
        return "**SAY:** It scrolls *with Lenis*. It's all on screen, sir.\nSHORT: Lenis\ndoes it.\n\nNOTE:\n> Lenis.\n\n## The answer\nLenis.", None

    H.ask = writer
    real_gate, languard.WebGate = languard.WebGate, lambda reason: real_gate(reason, rule=lambda ip: None)           # (the page is on this machine: the only thing that is let through here and nowhere else)

    def finish(job):
        end = time.time() + 60
        while job.status == "running" and time.time() < end:
            time.sleep(0.2)
        return takeapart.status(job.id)

    job, err = takeapart.start(f"http://localhost:{server.server_port}/", "how does it scroll", True, "my own boats")
    check("one at a time", err is None and takeapart.start(AT)[0] is None and "already" in takeapart.start(AT)[1], err)
    st = finish(job)
    r = st["result"] or {}
    check("every step says how it went", [e["step"] for e in st["events"] if e["state"] == "ok"] == list(takeapart.STEPS) and st["status"] == "done" and takeapart.status(job.id, st["next"])["events"] == [], (st["error"], st["events"]))
    text = open(os.path.join(NOTES, r.get("rel", "x")), encoding="utf-8").read() if r else ""
    check("the note: where from, the picture, the brain's text, the proof, and what it is tied to", "Site: http://localhost" in text and "Asked: how does it scroll" in text and "![[localhost-" in text and "## The answer\nLenis." in text and "`ev_1`" in text
          and "[[REA]] · [[Boats]]" in text and "[[Teardown" not in text, text)
    check("the page is told what it shows", r.get("spoken") == "It scrolls with Lenis. It's all on screen, sir." and r["summary"] == "Lenis does it." and r["stack"][0]["name"] == "Lenis" and r["counts"]["scripts"] == 1 and r["counts"]["requests"] >= 2 and r["idx"] == 7
          and r["concept"]["anchor_label"] == "Jarvis at home" if r.get("concept") else r.get("concept") is None, r)
    check("the build that was asked for along with it is started", r.get("next_mission") == {"id": "m1", "brief": "my own boats"}, r)
    check("the brain gets what was found, and who found it", all(x in SAID[-1] for x in ("how does it scroll", "Paper Boats", "1 background workers", "1 sections pinned", "main.js -> x.js (dynamic import)", "/about", "/api/boats", "Lenis 1.1.20", "late.svg")), SAID[-1])
    log = [json.loads(x) for x in open(os.path.join(WORK, "rea.log"))]
    check("REA looks at our browser on this machine only, tells everything and keeps nothing", len(log) == 2 and all(x[2].startswith("http://127.0.0.1:") and x[-4:] == ["--detail", "complete", "--no-retain", "--json"] for x in log), log)
    left = [(p, sorted(os.listdir(os.path.join(TOOLS, "profiles", p)))) for p in os.listdir(os.path.join(TOOLS, "profiles"))]
    check("the browser is gone, with its profile", left == [], left)
    first = r.get("rel")
    H.build = lambda *a: 1 / 0
    st = finish(takeapart.start(f"http://localhost:{server.server_port}/", "", True, "x")[0])
    second = (st["result"] or {}).get("rel")
    check("the same site again on the same day: a second note with a picture of its own, and a build that fails spoils nothing", second and second != first and os.path.exists(os.path.join(NOTES, "teardowns", "assets", os.path.basename(second)[:-3] + ".png")), st)
    H.ask = lambda *a: ("I'd rather not.", None)
    st = finish(takeapart.start(f"http://localhost:{server.server_port}/")[0])
    check("a brain that answers something else: said so, and no note", st["status"] == "error" and "write it up" in st["error"] and st["events"][-1]["state"] == "fail" and len(os.listdir(os.path.join(NOTES, "teardowns"))) == 6, (st["error"], os.listdir(os.path.join(NOTES, "teardowns"))))
    job = takeapart.start(f"http://localhost:{server.server_port}/")[0]
    time.sleep(1)
    job.stop.set()
    began = time.time()
    st = finish(job)
    check("told to stop, it stops soon and writes nothing", st["status"] == "error" and "stop" in st["error"] and time.time() - began < 15 and os.listdir(os.path.join(TOOLS, "profiles")) == [], st)
    st = finish(takeapart.start("http://no-such-host.invalid/")[0])
    check("a site that does not open is said so", st["status"] == "error" and "open" in st["error"], st)
    languard.WebGate = real_gate
    Site.seen.clear()
    st = finish(takeapart.start(f"{AT}/")[0])
    check("with the real way out, a page at home can't be opened at all", st["status"] == "error" and Site.seen == [], (st, Site.seen))
    server.shutdown()

print(f"\n{sum(RESULTS)}/{len(RESULTS)} passed")
shutil.rmtree(WORK, ignore_errors=True)
sys.exit(0 if all(RESULTS) else 1)
