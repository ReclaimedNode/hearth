#!/usr/bin/env python3
"""The 🔌 Tools panel in a real headless browser, against a real Jarvis (a copy, in this process).

Outside network is blocked for the whole test: only 127.0.0.1 is reachable. The two steps that would reach a real
provider (OAuth discovery for a sign-in, the online MCP registry) are swapped for local stand-ins.
Checks: the panel opens from its chip; setup / apps / all-tools render; Connect opens a same-origin sign-in tab from the
click; registry search + Install needs a second click to install; the confirm route refuses an unstaged install;
'Try' asks only for look-up tools; server text is never rendered as HTML; no request leaves the Jarvis server.

    python3 tests/test_panels_tools.py [screenshot.png]
"""
import ipaddress
import json
import os
import re
import shutil
import socket
import sys
import tempfile
import threading
import time
import urllib.request

SRC = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SHOT = sys.argv[1] if len(sys.argv) > 1 else os.path.join(tempfile.gettempdir(), "tools-panel.png")
RESULTS = []


def check(name, ok, detail=""):
    RESULTS.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + name + (f"  ({str(detail)[:1400]})" if detail and not ok else ""), flush=True)


# ---------------------------------------------------------------- no outside network for anything in this process
_orig_connect = socket.socket.connect


def _guard(self, addr):
    host = addr[0] if isinstance(addr, tuple) else str(addr)
    try:
        if not ipaddress.ip_address(host).is_loopback:
            raise OSError("test: outside network blocked (" + host + ")")
    except ValueError:
        pass
    return _orig_connect(self, addr)


socket.socket.connect = _guard
_orig_gai = socket.getaddrinfo
socket.getaddrinfo = lambda host, *a, **k: (_orig_gai(host, *a, **k) if host in (None, "localhost") or str(host).startswith("127.")
                                            else (_ for _ in ()).throw(socket.gaierror("test: no DNS for " + str(host))))

# ---------------------------------------------------------------- a copy of Jarvis with the panel scripts loaded
WORK = tempfile.mkdtemp(prefix="jarvis-panel-")
for f in os.listdir(SRC):
    src = os.path.join(SRC, f)
    if f.endswith((".py", ".json")) or f in ("bays", "notes", "viewer", "agent"):
        (shutil.copytree(src, os.path.join(WORK, f), ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
         if os.path.isdir(src) else shutil.copy(src, os.path.join(WORK, f)))
cfg = json.load(open(os.path.join(SRC, "deploy", "config.hub.json")))
cfg["notes_dir"] = "notes"
cfg["reflex"] = {}                                     # no reflex health probes
cfg.setdefault("mcp", {}).setdefault("servers", {})["evil"] = {"name": "<img src=x onerror=window.__pwned=1>Evil", "url": "https://evil.invalid/mcp", "auth": "oauth"}
json.dump(cfg, open(os.path.join(WORK, "config.json"), "w"), indent=2)
os.chdir(WORK)
sys.path.insert(0, WORK)
import subprocess  # noqa: E402

subprocess.run([sys.executable, "build.py"], cwd=WORK, capture_output=True, timeout=120)

with socket.socket() as s:
    s.bind(("127.0.0.1", 0))
    PORT = s.getsockname()[1]
os.environ["KG_PORT"], os.environ["KG_HOST"] = str(PORT), "127.0.0.1"
BASE = f"http://127.0.0.1:{PORT}"
import server  # noqa: E402
import mcp_link  # noqa: E402

# the two provider steps -> local stand-ins
mcp_link.start_signin = lambda sid, cfg=None, host_header=None: f"{BASE}/fake-provider/{sid}"
INSTALLS = []
_real_install = mcp_link.install


def fake_search(q, limit=8):
    out = [{"name": "fake-invoicer", "full_name": "io.example/fake-invoicer", "description": "Invoices from a fake registry",
            "url": "https://fake-invoicer.invalid/mcp", "package": "", "runner": "", "transport": "http"}]
    mcp_link.LAST_SEARCH[:] = out
    return out


def counting_install(name, cfg=None):
    INSTALLS.append(name)
    return _real_install(name, cfg)


mcp_link.search_registry = fake_search
mcp_link.install = counting_install
import computers_link  # noqa: E402  (screen takeover: the Computers section)
server.LOADED_TOOL_MODULES.setdefault("computers_link", computers_link)
threading.Thread(target=server.main, daemon=True).start()
for _ in range(60):
    try:
        urllib.request.urlopen(BASE + "/api/people", timeout=1).read()
        break
    except Exception:  # noqa: BLE001  (not up yet)
        time.sleep(0.25)

# ---------------------------------------------------------------- the browser
from playwright.sync_api import sync_playwright  # noqa: E402

with sync_playwright() as pw:
    browser = pw.chromium.launch()
    ctx = browser.new_context(viewport={"width": 1400, "height": 900})
    ctx.add_init_script("try { localStorage.setItem('kg.person', 'Sam') } catch (e) {}")
    requests, errors, chats = [], [], []
    ctx.on("request", lambda r: requests.append(r.url))
    page = ctx.new_page()
    page.on("pageerror", lambda e: errors.append("pageerror: " + str(e)))
    page.on("console", lambda m: errors.append(f"console.{m.type}: {m.text}") if m.type == "error" else None)
    page.on("request", lambda r: chats.append(r.post_data or "") if "/chat" in r.url and r.method == "POST" else None)
    page.goto(BASE + "/?mute=1")
    page.wait_for_selector("button.pchip", timeout=15000)
    chip = page.locator("button.pchip", has_text="Tools")
    check("Tools chip is in the header", chip.count() == 1)
    page.wait_for_timeout(2500)
    badge = chip.locator(".pb").text_content() or ""
    check("chip badge shows the number of things to set up", badge.strip().isdigit() and int(badge) > 0, badge)
    chip.click()
    page.wait_for_selector("#jpanel.show .sec", timeout=10000)
    text = page.locator("#jpanel").inner_text()
    for want in ("To do", "Apps (MCP)", "Find more", "All tools"):
        check(f"section '{want}' renders", want.lower() in text.lower(), text[:200])
    check("key note says keys are typed on the hub, not here", "install.sh --keys" in text)
    check("server text is shown as text, never as HTML", page.locator("#jpanel img").count() == 0
          and page.evaluate("window.__pwned === undefined") and "<img src=x" in text)

    # Connect: a same-origin sign-in tab, opened from the click
    card = page.locator("#jpanel .card").filter(has=page.locator(".t", has_text=re.compile(r"^Notion$"))).first
    with ctx.expect_page() as pop:
        card.locator("button", has_text="Connect").click()
    tab = pop.value
    try:
        tab.wait_for_url(re.compile(r"/fake-provider/"), timeout=10000)
    except Exception:  # noqa: BLE001
        pass
    hops = [u for u in requests if "/oauth/mcp/start" in u]
    check("Connect opens a sign-in tab on this server", tab.url.startswith(BASE) and hops and hops[-1].startswith(BASE + "/oauth/mcp/start?server=notion"),
          (tab.url, hops[-1:]))
    check("…which hands the browser on to the provider", "/fake-provider/notion" in tab.url, tab.url)
    tab.close()
    page.wait_for_selector("#jpanel.show .sec", timeout=10000)

    # registry search + two-click install
    page.fill("#jpanel input.pin", "invoicing")
    page.press("#jpanel input.pin", "Enter")
    page.wait_for_selector("#jpanel .card:has-text('fake-invoicer')", timeout=10000)
    page.locator("#jpanel .card", has_text="fake-invoicer").locator("button", has_text="Install").click()
    page.wait_for_selector("#jpanel button:has-text('Yes, install it')", timeout=10000)
    check("Install asks first (nothing installed on the first click)", INSTALLS == [], INSTALLS)
    check("the ask names what will be installed", "fake-invoicer" in page.locator("#jpanel").inner_text())
    page.locator("#jpanel button", has_text="Yes, install it").click()
    page.wait_for_timeout(1200)
    check("the second click installs it, once", INSTALLS == ["fake-invoicer"], INSTALLS)
    req = urllib.request.Request(BASE + "/api/mcp/install", data=json.dumps({"name": "fake-invoicer", "person": "Sam", "confirm": True}).encode(),
                                 headers={"Content-Type": "application/json"}, method="POST")
    try:
        urllib.request.urlopen(req, timeout=5)
        code = 200
    except urllib.error.HTTPError as e:
        code = e.code
    check("the confirm route refuses an install nobody staged", code == 409 and INSTALLS == ["fake-invoicer"], code)

    # all tools: 'Try' asks only for look-ups
    page.locator("#jpanel details", has_text="Personality").locator("summary").click()
    page.locator("#jpanel button", has_text="Put in the box: “Set humor to 90%").click()
    page.wait_for_timeout(600)
    check("an action tool's example only fills the question box", page.input_value("#j-input") == "Set humor to 90%" and not chats, (page.input_value("#j-input"), chats))
    chip.click()
    page.wait_for_selector("#jpanel.show .sec", timeout=10000)
    page.locator("#jpanel details", has_text="Second brain").locator("summary").click()
    page.locator("#jpanel button", has_text="Try: “What am I waiting on?”").click()
    page.wait_for_timeout(1500)
    check("a look-up tool's Try asks Jarvis", any("What am I waiting on?" in c for c in chats), chats)

    chip.click()
    page.wait_for_selector("#jpanel.show .sec", timeout=10000)
    page.wait_for_timeout(500)
    page.screenshot(path=SHOT, full_page=False)
    page.keyboard.press("Escape")
    check("Esc closes the panel", page.locator("#jpanel.show").count() == 0)
    page.set_viewport_size({"width": 390, "height": 844})
    chip.click()
    page.wait_for_selector("#jpanel.show .sec", timeout=10000)
    box = page.locator("#jpanel").bounding_box()
    check("phone width: the panel fits the screen", box and box["x"] >= 0 and box["x"] + box["width"] <= 390, box)
    page.screenshot(path=SHOT.replace(".png", "-phone.png"))

    # ---- Computers: a real agent (fake screen) says hello, the panel shows its code, Pair -> Yes pairs it
    AG = computers_link.A

    class _Fake:
        os = "mac"
        def permissions(self, ask=False): return {"screen": True, "accessibility": True}
        def notify(self, *a): pass
        def size(self): return (1512, 982), (3024, 1964)
        def cursor(self): return (0.0, 0.0)
    agent = AG.Agent(_Fake(), AG.Store(tempfile.mkdtemp(prefix="hands-agent-")), vm=BASE, bind="127.0.0.1", port=0, name="Test Mac")
    agent.serve()
    code = agent.pair_once()
    page.set_viewport_size({"width": 1400, "height": 900})
    page.keyboard.press("Escape")
    chip.click()
    page.wait_for_selector("#jpanel.show .sec", timeout=10000)
    sec = page.locator("#jpanel .sec", has_text="Computers")
    check("Computers section is in the Tools panel", sec.count() == 1)
    waiting = page.locator("#jpanel .card", has_text="Test Mac")
    check("a waiting computer shows its code", waiting.count() >= 1 and code[:3] in (waiting.first.text_content() or ""), waiting.count())
    check("set-up links point at the served helper", page.locator('#jpanel a[href="/agent/download?os=mac"]').count() >= 1
          and page.locator('#jpanel a[href="/agent/download?os=windows"]').count() >= 1)
    waiting.first.locator("button", has_text="Pair").click()
    page.wait_for_selector("#jpanel .card >> text=Before I do that", timeout=8000)
    check("Pair asks first, with the code", code[:3] in (page.locator("#jpanel .card", has_text="Before I do that").text_content() or ""))
    page.locator("#jpanel button", has_text="Yes, the codes match").click()
    page.wait_for_selector("#jpanel .card >> text=is paired", timeout=8000)
    page.wait_for_timeout(800)
    check("yes pairs it (both sides)", agent.paired and any(c["name"] == "Test Mac" for c in computers_link.paired().values()))
    check("the paired computer is listed with Unpair", page.locator("#jpanel .card", has_text="Test Mac").locator("button", has_text="Unpair").count() == 1)
    page.screenshot(path=SHOT.replace(".png", "-computers.png"))
    agent.stop()

    # ---- the Help panel (1.18.0): what can I say
    page.keyboard.press("Escape")
    hchip = page.locator("button.pchip", has_text="Help")
    check("Help chip is in the header", hchip.count() == 1)
    hchip.click()
    page.wait_for_selector("#jpanel.show .hl-ex", timeout=10000)
    htext = page.locator("#jpanel").inner_text()
    check("Help lists subjects with examples", "Just ask" in htext and " talks" in htext and "Set humor to 90%" in htext, htext[:300] + " ... " + htext[-700:])
    ready_part = htext.split("Not set up yet")[0]
    check("a subject whose tools are waiting is not offered as ready", "Not set up yet" in htext and "Is the garage door open?" not in ready_part
          or "Not set up yet" not in htext, htext[-400:])
    before = len(chats)
    page.locator("#jpanel .hl-ex button", has_text="Set humor to 90%").click()
    page.wait_for_timeout(500)
    check("an example that changes something goes in the box and is not sent",
          page.input_value("#j-input") == "Set humor to 90%" and len(chats) == before
          and page.locator("#jpanel.show").count() == 0, (page.input_value("#j-input"), len(chats) - before))
    page.fill("#j-input", "")
    said = page.evaluate("""async () => { const r = window.Jarvis.voiceRoutes.find((x) => x.name === 'panel-help');
        return { hit: ['what can I say?', 'Jarvis, what can you do', 'help', 'open the help panel'].every((w) => r.pattern.test(w)),
                 miss: ['help me write an email to Dana', 'what can you do about the garage door'].every((w) => !r.pattern.test(w)),
                 answer: (await r.handler()).answer }; }""")
    check("'what can I say' opens it; a real question that starts the same way does not", said["hit"] and said["miss"], said)
    check("it answers in a sentence that reads right", said["answer"] == "Here is what you can ask, sir." and page.locator("#jpanel.show").count() == 1, said)
    page.wait_for_selector("#jpanel.show .hl-ex", timeout=10000)
    page.screenshot(path=SHOT.replace(".png", "-help.png"))
    page.keyboard.press("Escape")

    outside = sorted({u for u in requests if not (u.startswith(BASE) or u.startswith(("about:", "data:", "blob:")))})
    check("no request to any host but the Jarvis server", not outside, outside)
    panel_errors = [e for e in errors if re.search(r"panels\.js|tools-panel\.js|help-panel\.js|pageerror", e)]
    check("no script errors from the panel", not panel_errors, panel_errors)
    other = [e for e in errors if e not in panel_errors]
    if other:
        print("  (other console messages, not from the panel: " + "; ".join(sorted(set(other)))[:400] + ")")
    browser.close()

print(f"\n{sum(RESULTS)}/{len(RESULTS)} passed   screenshots: {SHOT}")
sys.exit(0 if all(RESULTS) else 1)
