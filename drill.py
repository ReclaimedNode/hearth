#!/usr/bin/env python3
"""THE DRILL: prove where a conversation with Jarvis goes.

    python3 drill.py            # local: brain, voice and ears on this machine. Passes only if no host is off-machine.
    python3 drill.py cloud      # "go cloud" (= the LAN servers in this household). Must FAIL and name the hosts.
    python3 drill.py lan        # hub: models on the LAN servers. Passes if no MODEL traffic reaches the internet.
    python3 drill.py web        # a web search turn: web reads may reach the internet; model traffic still may not.

One real turn: /chat a question, speak the answer with /tts, feed that WAV to /hear, load the page in a real headless
browser for the browser half, then GET /drill/connections and print every host that is not this machine.
Ends with THE HONEST LIST: what still needs the internet (or leaves this machine), read from the code and config.
Exit 0 = pass, 1 = fail.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ROOT)
import languard  # noqa: E402  the drill's own requests: no proxy variables, LAN only
H = languard.self_url()                 # this folder's own Jarvis (its config port; KG_URL overrides)
PERSON = "drill"
QUESTION = "Which customer needs an organic certificate with every delivery?"
CHROME = ["/Applications/Google Chrome.app/Contents/MacOS/Google Chrome", "/Applications/Chromium.app/Contents/MacOS/Chromium",
          shutil.which("google-chrome") or "", shutil.which("google-chrome-stable") or "", shutil.which("chromium") or "",
          shutil.which("chromium-browser") or "", "/snap/bin/chromium"]
ROOT_EXTRA = ["--no-sandbox"] if hasattr(os, "geteuid") and os.geteuid() == 0 else []


def http(method, path, body=None, ctype="application/json", timeout=300, raw=False):
    data = body if isinstance(body, (bytes, bytearray)) or body is None else json.dumps(body).encode()
    req = urllib.request.Request(H + path, data=data, method=method, headers={"Content-Type": ctype} if data else {})
    t0 = time.time()
    try:
        with languard.open_self(req, timeout, reason="drill") as r:
            b = r.read()
            return r.status, dict(r.headers), (b if raw else json.loads(b or b"null")), round(time.time() - t0, 2)
    except urllib.error.HTTPError as e:
        b = e.read()
        try:
            return e.code, dict(e.headers), (b if raw else json.loads(b or b"null")), round(time.time() - t0, 2)
        except ValueError:
            return e.code, dict(e.headers), b, round(time.time() - t0, 2)


def is_this_machine(host):
    import ipaddress
    try:
        return host in ("localhost",) or ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def where(url):
    import ipaddress
    host = urllib.parse.urlsplit(url).hostname or ""
    if is_this_machine(host):
        return "this machine", host
    try:
        ip = ipaddress.ip_address(host)
        return ("your LAN" if ip.is_private else "the INTERNET"), host
    except ValueError:
        return ("the INTERNET" if "." in host and not host.endswith((".local", ".lan", ".home.arpa", ".internal")) else "your LAN"), host


def stop_tree(proc):
    """Stop Chrome AND its renderer / GPU / zygote children. Killing only the parent can leave them running (and their
    shared-memory pages held) after every drill."""
    import signal
    try:
        if os.name != "nt":
            os.killpg(proc.pid, signal.SIGTERM)
        else:
            proc.terminate()
        proc.wait(5)
    except Exception:  # noqa: BLE001
        pass
    try:
        if os.name != "nt":
            os.killpg(proc.pid, signal.SIGKILL)
        else:
            proc.kill()
    except Exception:  # noqa: BLE001
        pass


def no_speech_server(profile):
    """True when config.json names no speech server for this voice profile (no voice block, or an empty address)."""
    try:
        cfg = json.load(open(os.path.join(ROOT, "config.json"), encoding="utf-8"))
        voice = ((cfg.get("profiles") or {}).get(profile) or {}).get("voice")
        return not voice or not str(voice.get("url") or "").strip()
    except (OSError, ValueError, AttributeError):
        return False


def run_turn(mode):
    m = "local" if mode == "local" else "network"
    print(f"== DRILL ({mode} mode: brain, voice and ears = {m})")
    code, _, sw, secs = http("POST", "/api/switch", {"person": PERSON, "brain": m, "voice": m, "ears": m})
    st = (sw or {}).get("state", {})
    print(f"   switched: ok={sw.get('ok')} brain={st.get('brain')} ({st.get('brain_model')}) voice={st.get('voice')} ears={st.get('ears')}  [{secs}s]")
    if not sw.get("ok"):
        print(f"   {sw.get('say')}")
        return None, [f"could not switch to {mode}: {sw.get('say')}"]
    _, _, t, _ = http("POST", "/drill/start", {"label": f"drill {mode}"})
    turn = t["turn"]
    print(f"   fresh turn {turn}")
    problems = []
    # 1. a real question
    code, _, d, secs = http("POST", "/chat", {"question": QUESTION, "person": PERSON, "turn": turn})
    if code != 200 or not d.get("answer"):
        problems.append(f"/chat failed: HTTP {code} {str(d)[:120]}")
        return turn, problems
    answer = re.sub(r"\s*\[\d+\]", "", d["answer"]).strip()
    print(f"   1. /chat   {secs:>5}s  {d.get('brain')}: {answer[:110]!r}")
    # 2. speak it
    # only the first sentence or two: the loop just has to prove voice -> ears works, and /hear takes at most 30 s
    # of audio (a long answer read in full by a 24 kHz voice is over that cap)
    spoken = ""
    for sent in re.split(r"(?<=[.!?])\s+", answer):
        if spoken and len(spoken) + len(sent) > 220:
            break
        spoken = (spoken + " " + sent).strip()
    spoken = spoken[:260]
    code, hdr, wav, secs = http("POST", "/tts", {"text": spoken, "mode": st.get("voice")}, raw=True, timeout=60)
    hv = {k.lower(): v for k, v in hdr.items()}
    if code == 503 and hv.get("x-jarvis-voice") == "browser" and no_speech_server(st.get("voice")):
        # 1.18.0: a home with no speech server is a normal setup (the page speaks with the browser's own voice), not a
        # broken chain. Only when config.json names NO speech server; one that is set and does not answer still fails.
        print("   2. /tts    skipped   no speech server is set in config.json: the page uses the browser's own voice")
        print("   3. /hear   skipped   nothing to listen to (speak and hear were not checked)")
    else:
        if code != 200 or wav[:4] != b"RIFF":
            problems.append(f"/tts gave no WAV (HTTP {code}, X-Jarvis-Voice {hv.get('x-jarvis-voice')})")
            return turn, problems
        print(f"   2. /tts    {secs:>5}s  {len(wav)} bytes WAV, {hv.get('x-jarvis-voice')} via {hv.get('x-jarvis-mode')}")
        # 3. hear it
        code, _, h, secs = http("POST", f"/hear?role=large&mode={st.get('ears')}", wav, ctype="audio/wav", timeout=60)
        if code != 200:
            problems.append(f"/hear failed: HTTP {code} {str(h)[:120]}")
            return turn, problems
        print(f"   3. /hear   {secs:>5}s  heard back: {h.get('text', '')[:110]!r}")
    # 4. the browser half: a real page load in headless Chrome, reporting its resource timing into this turn
    chrome = next((c for c in CHROME if c and os.path.exists(c)), None)
    if chrome:
        prof = tempfile.mkdtemp(prefix="kg-drill-chrome-")
        # a real page that stays open until it has reported (no --dump-dom: that exits the moment the page loads)
        page_base, stop_relay = languard.door_relay(H)     # family mode: Chrome can't add the front door's secret
        proc = subprocess.Popen([chrome, *ROOT_EXTRA, "--headless=new", "--disable-gpu", f"--user-data-dir={prof}", "--mute-audio",
                                 *languard.QUIET_CHROME_FLAGS, "--remote-debugging-port=0",
                                 f"{page_base}/?mute=1&drill={turn}"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                env=languard.child_env(), start_new_session=(os.name != "nt"))   # its own group: we stop ALL of it
        got = 0
        for _ in range(180):          # up to 90 s: a cold headless Chrome right after other browser tests can be slow
            time.sleep(0.5)
            got = len(http("GET", f"/drill/connections?turn={turn}")[2].get("browser", []))
            if got:
                time.sleep(3.5)        # let the page send its second report (after its start-up API calls)
                got = len(http("GET", f"/drill/connections?turn={turn}")[2].get("browser", []))
                break
        stop_tree(proc)
        stop_relay()
        shutil.rmtree(prof, ignore_errors=True)
        print(f"   4. browser {'':>5}   headless Chrome loaded the page and reported {got} fetched URLs")
        if not got:
            problems.append("the browser half never reported its resource timing")
    else:
        print("   4. browser          no Chrome found; browser half not checked")
    return turn, problems


WEB_QUESTION = "Search the web for the population of Springfield, Illinois"


def run_web_turn():
    print("== DRILL (web mode: one search question; brain stays on the LAN)")
    _, _, t, _ = http("POST", "/drill/start", {"label": "drill web"})
    turn = t["turn"]
    code, _, d, secs = http("POST", "/chat", {"question": WEB_QUESTION, "person": PERSON, "turn": turn})
    if code != 200 or not d.get("answer"):
        return turn, [f"/chat failed: HTTP {code} {str(d)[:120]}"]
    print(f"   1. /chat   {secs:>5}s  {d.get('brain')}: {d['answer'][:110]!r}")
    print(f"      sources: {[s.get('url') for s in d.get('sources') or []]}")
    return turn, ([] if d.get("sources") else ["the search turn came back with no web sources"])


def show_connections(turn):
    _, _, c, _ = http("GET", f"/drill/connections?turn={turn}")
    print(f"\n== CONNECTIONS in turn {turn}")
    print("   server (every outbound HTTP request and every TCP connect this process made):")
    seen = set()
    for e in c["server"]:
        key = (e["layer"], e["host"], e["port"], e["path"], e["reason"], e["verdict"])
        if key in seen:
            continue
        seen.add(key)
        tag = "this machine" if is_this_machine(e["host"]) else ("WEB (allowed)" if str(e.get("reason", "")).startswith("web") else "OFF THIS MACHINE")
        print(f"     {e['layer']:4} {e['verdict']:7} {e['host']}:{e['port']}{e['path']:<26} {tag:16} <- {e['reason']}")
    hosts = sorted({e["host"] for e in c["browser"] if e["host"]})
    print(f"   browser (resource timing, {len(c['browser'])} URLs): hosts {hosts}")
    print("\n== HOSTS THAT ARE NOT localhost OR 127.0.0.1:")
    print("   " + (", ".join(c["off_machine"]) if c["off_machine"] else "(none)"))
    if c.get("blocked"):
        print(f"   (attempted but refused by the LAN guard: {', '.join(c['blocked'])})")
    return c


# ---------------------------------------------------------------- THE HONEST LIST (read from code + config)
def honest_list():
    import server
    cfg = server.load_config()
    internet, lan, setup = [], [], []
    for name, b in cfg["brains"].items():
        w, host = where(b["base_url"])
        keyed = str(b.get("api_key", "")) not in ("PUT-YOUR-KEY-HERE",)
        label = f"brain '{name}' ({b['model']} @ {host})"
        if w == "the INTERNET":
            internet.append(f"{label}: cloud brain, {'key set' if keyed else 'no key, unplugged'}"
                            " (the LAN guard refuses it anyway)")
        elif w == "your LAN":
            lan.append(label + ("" if keyed else " [no key yet: never contacted]"))
        if b.get("api") == "anthropic":
            internet.append(f"{label}: uses the Anthropic Messages API shape")
    for mode, p in cfg["profiles"].items():
        for part, key in (("voice", "url"), ("hearing", "url")):
            blk = p.get(part) or {}
            if blk.get(key):
                w, host = where(blk[key])
                item = f"{part} '{mode}' ({blk.get('model_id') or blk.get('model')} @ {host})"
                (internet if w == "the INTERNET" else lan if w == "your LAN" else []).append(item)
    # outbound call sites in the code, and anything web-shaped
    py = [f for f in os.listdir(ROOT) if f.endswith(".py")]
    runtime = [f for f in ("server.py", "voice.py", "hear.py", "languard.py", "build.py", "web.py") if f in py]   # what Jarvis runs
    bypass, web = [], []
    for f in runtime:
        for i, line in enumerate(open(os.path.join(ROOT, f), encoding="utf-8"), 1):
            code = line.split("#", 1)[0]
            if re.search(r"\burlopen\(|\brequests\.(get|post)|\bhttpx\.|http\.client\.|create_connection\(", code) \
                    and f != "languard.py":
                bypass.append(f"{f}:{i}")
            if re.search(r"open_web\(", code) and f != "languard.py":
                web.append(f"{f}:{i}")
    tool_sites = [f for f in ("preflight.py", "drill.py", "measure.py", "tagtest.py", "demo.py") if f in py]
    viewer_ext = []
    for dp, _, fn in os.walk(os.path.join(ROOT, "viewer")):
        for f in fn:
            if f.endswith((".html", ".js", ".css")):
                txt = open(os.path.join(dp, f), encoding="utf-8", errors="replace").read()
                for m in re.finditer(r"""(?:src|href)\s*=\s*["'](https?://[^"']+)|fetch\(\s*["'](https?://[^"']+)|import\s+[^;]*?from\s+["'](https?://[^"']+)""", txt):
                    viewer_ext.append(f"{os.path.relpath(os.path.join(dp, f), ROOT)}: {next(g for g in m.groups() if g)}")
    hear_src = open(os.path.join(ROOT, "hear.py"), encoding="utf-8").read()
    offline = bool(re.search(r'HF_HUB_OFFLINE"(?:\]\s*=\s*|,\s*)"1"', hear_src))
    vers = os.path.join(ROOT, "viewer", "vendor", "VERSIONS.txt")
    if os.path.exists(vers):
        for line in open(vers, encoding="utf-8"):
            if line.lower().startswith("source:"):
                setup.append("viewer library, downloaded once: " + line.split(":", 1)[1].strip())
    setup.append("Python packages for the ears (uv pip install mlx-whisper), once, into .venv")
    setup.append("Whisper models from Hugging Face, once; at runtime " + ("HF_HUB_OFFLINE=1 forbids any download" if offline else "DOWNLOADS ARE NOT DISABLED"))

    print("\n== THE HONEST LIST (read from the code and config.json just now)")
    print(f"   (scanned {', '.join(runtime)}, config.json and viewer/)")
    print("   Needs the INTERNET:")
    items = list(internet)
    sx = (cfg.get("web") or {}).get("searxng_url") or "(not set)"
    items.append("Jarvis reading the web (allowed by design; logged as WEB): " + (f"web reads at {', '.join(web)}; search through SearXNG at {sx}" if web else "no web code found"))
    if bypass:
        items.append(f"outbound HTTP that skips the LAN guard: {', '.join(bypass)}")
    if viewer_ext:
        items.append("the page loads from outside: " + "; ".join(viewer_ext))
    if not internet and not bypass and not viewer_ext and not web:  # noqa
        print("     nothing at runtime.")
    for it in items:
        print(f"     - {it}")
    vb = (cfg.get("vision") or {}).get("brains") or ["the person's current brain"]
    print("   Camera and screen (the senses, all off until clicked):")
    print("     - hand and face tracking run inside the browser (vendor/mediapipe, Google's logging disabled)")
    print(f"     - one still frame goes to /see only when sir asks Jarvis to look, or every 20 s during FOCUS; it goes to {', '.join(vb)} on the LAN, never stored")
    print("   Leaves THIS machine but stays on your LAN (only in network / 'cloud' mode):")
    for it in lan:
        print(f"     - {it}")
    print("   Not part of a conversation, setup only:")
    for it in setup:
        print(f"     - {it}")
    print(f"     - test tools ({', '.join(tool_sites)}) talk to the Jarvis server; preflight/measure also ping the shelf's brains")
    print("     - Chrome itself may phone Google for updates or safe-browsing; that is the browser, not Jarvis")


def main():
    """local: must not leave this machine.  cloud: network mode, must FAIL (proves the watcher).
    lan: for a hub with no models of its own (the Proxmox VM): may use LAN servers, must never reach the internet."""
    mode = (sys.argv[1] if len(sys.argv) > 1 else "local").lower()
    mode = {"network": "cloud", "hub": "lan", "search": "web"}.get(mode, mode)
    mode = mode if mode in ("local", "cloud", "lan", "web") else "local"
    turn, problems = run_web_turn() if mode == "web" else run_turn(mode)
    c = show_connections(turn) if turn else {"off_machine": ["(no turn)"], "non_web": ["(no turn)"], "web": []}
    honest_list()
    on_net = lambda hosts: [h for h in hosts if where("http://" + (f"[{h}]" if ":" in h else h))[0] == "the INTERNET"]
    model_internet = on_net(c.get("non_web", c["off_machine"]))
    off = c["off_machine"]
    if mode in ("lan", "web"):
        passed = not problems and not model_internet
    else:
        passed = not problems and not off
    print()
    for p in problems:
        print(f"   problem: {p}")
    if c.get("cloud"):
        print("   cloud models / services (allowed: network.models_lan_only is false): " + ", ".join(c["cloud"]))
    if mode in ("lan", "web"):
        print("   model traffic on the INTERNET outside the cloud path: " + (", ".join(model_internet) if model_internet else "(none)"))
        print("   web reads (allowed): " + (", ".join(c.get("web") or []) or "(none)"))
        if passed:
            print("DRILL PASSED: every model stayed on your LAN" + (f" ({', '.join(sorted(set(c.get('non_web') or [])))})" if c.get("non_web") else "")
                  + ("; the web was read only for the search." if mode == "web" else "."))
        else:
            print(f"DRILL FAILED: {'model traffic reached the internet: ' + ', '.join(model_internet) if model_internet else 'the chain broke'}.")
    elif passed:
        print("DRILL PASSED: the whole conversation stayed on this machine.")
    else:
        print(f"DRILL FAILED: {'it left this machine for ' + ', '.join(off) if off else 'the chain broke'}.")
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
