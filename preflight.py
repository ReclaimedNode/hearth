#!/usr/bin/env python3
"""preflight.py: run every LIVE chain of Jarvis end to end against the running system and print a verdict.

No unit tests, no mocks: real HTTP calls to the running server and to the real brains, voices and ears it uses.

    python3 preflight.py                 # against http://127.0.0.1:4700
    KG_URL=http://host:4700 python3 preflight.py

Ends with two lines, a LATENCY BUDGET and "N pass, N fail, N warn". Exits non-zero on any failure.
Voice and ears missing are WARN (Jarvis still works through the browser voice); everything else that breaks is FAIL.
"""
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import http.client as http_client
import urllib.error
import urllib.parse
import urllib.request
import wave

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ROOT)
import hub_names  # noqa: E402
import name_link  # noqa: E402
import languard  # noqa: E402  (brain and voice servers are contacted through the same LAN guard Jarvis uses)

H = languard.self_url()                 # this folder's own Jarvis (its config port; KG_URL overrides)
PERSON = "preflight"
CANARY_WORDS = ["Albatross", "Marmalade", "Quokka", "Tamarind", "Zeppelin", "Kestrel", "Juniper", "Halibut",
                "Obsidian", "Pumpernickel", "Wombat", "Saffron"]
LOOP_WORDS = ["alpha", "bravo", "charlie", "delta", "echo", "foxtrot", "golf", "hotel", "india", "juliet", "kilo",
              "lima", "mike", "november", "oscar", "papa", "quebec", "romeo", "sierra", "tango", "uniform", "victor",
              "whiskey", "x-ray", "yankee", "zulu"]
LOOP_LINES = ["Preflight check {w}. Every bag is roasted the week it ships.",
              "This is test {w}. The lights in the kitchen are on.",
              "Sound check {w}. Dinner is at seven and the table is set."]
CHROME = ["/Applications/Google Chrome.app/Contents/MacOS/Google Chrome", "/Applications/Chromium.app/Contents/MacOS/Chromium",
          shutil.which("google-chrome") or "", shutil.which("google-chrome-stable") or "", shutil.which("chromium") or "",
          shutil.which("chromium-browser") or "", "/snap/bin/chromium"]
ROOT_EXTRA = ["--no-sandbox"] if hasattr(os, "geteuid") and os.geteuid() == 0 else []

TICK, CROSS, BANG = "✔", "✘", "!"
RESULTS = []          # (status, title, detail)
LAT = {"hear": None, "think": None, "speak": None}
TTY = sys.stdout.isatty()


def machine_pace():
    """How much slower this machine is than a small modern server, 1.0 to 6.0: the best of three short rounds of plain
    work (about a second in all; the best, because another program may be busy during one of them)."""
    best = None
    for _ in range(3):
        t0 = time.perf_counter()
        x = 0
        for i in range(1_500_000):
            x = (x * 31 + i) & 0xFFFFFFFF
        hashlib.sha256(b"x" * 24_000_000).digest()
        took = time.perf_counter() - t0
        best = took if best is None else min(best, took)
    return max(1.0, min(6.0, best / PACE_REFERENCE))


PACE_REFERENCE = 0.25         # seconds one round takes on the machines the limits below were chosen on
PACE = [1.0]


def limit(seconds):
    """A time limit for work this machine does itself: longer on a slower machine, never shorter. A limit is there to end
    a check that hangs, not to judge a slow computer."""
    return seconds * PACE[0]


def color(s, c):
    return f"\033[{c}m{s}\033[0m" if TTY else s


def record(status, title, detail=""):
    RESULTS.append((status, title, detail))
    mark = {"pass": color(TICK, "32"), "fail": color(CROSS, "31"), "warn": color(BANG, "33")}[status]
    print(f" {mark} {title}" + (f"  {color(detail, '2')}" if detail else ""), flush=True)


def example(url):
    """The template's own addresses (192.0.2.x belong to nobody): not set up yet, which is not a fault."""
    return (urllib.parse.urlsplit(str(url or "")).hostname or "").startswith("192.0.2.")


def no_brain_yet(cfg):
    return example(((cfg.get("brains") or {}).get(cfg.get("boot_brain", "local")) or {}).get("base_url"))


def loud_fail(title, detail):
    bar = "!" * 78
    print(color(bar, "31;1"))
    record("fail", title, detail)
    print(color(bar, "31;1"), flush=True)


# ---------------------------------------------------------------- HTTP
def http(method, path, body=None, ctype="application/json", timeout=180, raw=False, base=H):
    data = None
    if body is not None:
        data = body if isinstance(body, (bytes, bytearray)) else json.dumps(body).encode()
    req = urllib.request.Request(base + path, data=data, method=method, headers={"Content-Type": ctype} if data else {})
    t0 = time.time()
    try:
        with languard.open_self(req, timeout, reason="preflight") as r:   # no proxy variables, LAN only
            first = time.time()
            payload = r.read()
            return r.status, dict(r.headers), (payload if raw else _j(payload)), round(first - t0, 3), round(time.time() - t0, 3)
    except urllib.error.HTTPError as e:
        payload = e.read()
        return e.code, dict(e.headers), (payload if raw else _j(payload)), None, round(time.time() - t0, 3)
    except (OSError, http_client.HTTPException):  # server gone / dropped the connection: a failed check, not a crash
        return 0, {}, ({} if not raw else b""), None, round(time.time() - t0, 3)


def _j(b):
    try:
        return json.loads(b.decode("utf-8"))
    except Exception:  # noqa: BLE001
        return b.decode("utf-8", "replace")


def lan_get_json(url, timeout=5, headers=None):
    # a brain or voice: LAN through the LAN guard; a cloud brain through the cloud path when config allows it
    with languard.open_model(urllib.request.Request(url, headers=headers or {}), timeout, reason="preflight: health") as r:
        return json.load(r)


def wav_info(b):
    with wave.open(io.BytesIO(b), "rb") as w:
        return w.getnchannels(), w.getframerate(), w.getnframes() / float(w.getframerate())


def words(t):
    t = re.sub(r"(?<=[a-z])-(?=[a-z])", "", t.lower())      # "pre-flight" == "preflight", "x-ray" == "xray"
    return re.findall(r"[a-z0-9']+", t)


def wer(ref, hyp):
    r, h = words(ref), words(hyp)
    d = [[0] * (len(h) + 1) for _ in range(len(r) + 1)]
    for i in range(len(r) + 1):
        d[i][0] = i
    for j in range(len(h) + 1):
        d[0][j] = j
    for i in range(1, len(r) + 1):
        for j in range(1, len(h) + 1):
            d[i][j] = min(d[i - 1][j] + 1, d[i][j - 1] + 1, d[i - 1][j - 1] + (r[i - 1] != h[j - 1]))
    return d[len(r)][len(h)] / max(1, len(r))


# ---------------------------------------------------------------- checks
def check_server():
    waited = 0
    while True:          # right after "systemctl restart" the server is still rebuilding the galaxy: give it 30 s
        try:
            code, hdr, body, _, secs = http("GET", "/", raw=True, timeout=10)
        except Exception:  # noqa: BLE001
            code, body, secs = 0, b"", 0
        if code or waited >= 30:
            break
        if waited == 0:
            print(f"   (waiting for {H} to come up...)", flush=True)
        time.sleep(1); waited += 1
    if not code:
        record("fail", "Server is up and serving the viewer", f"{H} is not answering after {waited}s (is the service running?)")
        return False
    ok = code == 200 and b"/v8/guard.js" in body and b"/v8/graph-data.js" in body       # the main page
    record("pass" if ok else "fail", "Server is up and serving the viewer", f"{H}/ -> HTTP {code}, {len(body)} bytes, {secs}s")
    return ok


def check_graph():
    code, _, body, _, _ = http("GET", "/graph-data.js", raw=True, timeout=10)
    try:
        txt = body.decode("utf-8")
        g = json.loads(txt[txt.index("{"):txt.rstrip().rindex(";")])
        nodes, links = g["nodes"], g["links"]
        ids_ok = all(n["id"] == i for i, n in enumerate(nodes))
    except Exception as e:  # noqa: BLE001
        record("fail", "Graph data loads", f"HTTP {code}, unparseable: {e}")
        return 0
    ok = code == 200 and ids_ok
    if ok and not nodes:      # a brand-new, blank galaxy is a real state, not a fault
        record("warn", "Graph data loads, node count > 0", "0 notes: the galaxy is empty (add .md files to notes/ or say “remember that …”)")
        return 0
    record("pass" if ok else "fail", "Graph data loads, node count > 0",
           f"{len(nodes)} nodes, {len(links)} links, ids match positions: {ids_ok}")
    return len(nodes)


def pull_hint(base, model, served):
    p = urllib.parse.urlsplit(base)
    owners = {m.get("owned_by") for m in served}
    if p.port == 11434:
        return f"ollama pull {model}"
    if "omlx" in owners:
        return f"oMLX on {p.hostname}: add '{model}' in the oMLX app (Models) and load it"
    if "vllm" in owners:
        return f"on {p.hostname}: restart vLLM with --model <path> --served-model-name {model}"
    return f"make {p.hostname}:{p.port} serve a model with id '{model}'"


def answers_as(b, hdr):
    """True when the server answers one tiny question under this model name (1.28.1): asked only when the name is not in
    the server's own list. Same guard as the list request: a LAN server, or a cloud one only where cloud models are allowed."""
    body = json.dumps({"model": b["model"], "messages": [{"role": "user", "content": "Say OK."}], "max_tokens": 4}).encode()
    req = urllib.request.Request(b["base_url"].rstrip("/") + "/chat/completions", data=body, method="POST",
                                 headers=dict(hdr, **{"Content-Type": "application/json"}))
    try:
        with languard.open_model(req, 60, reason="preflight: health") as r:
            d = json.load(r)
        return r.status == 200 and isinstance(d, dict) and bool(d.get("choices"))
    except Exception:  # noqa: BLE001  (refused, unknown model, timeout: it does not answer as that name)
        return False


def check_brains(cfg):
    boot = cfg.get("boot_brain", "local")
    for name, b in cfg["brains"].items():
        title = f"Brain '{name}' answers /v1/models and serves {b['model']}" + (" (boot brain)" if name == boot else "")
        if example(b.get("base_url")):
            if name == boot:
                record("warn", "Jarvis has no language model yet", "choose one: sudo ./deploy/setup.sh model (the checks that need it are skipped)")
            continue
        if str(b.get("api_key", "")) == "PUT-YOUR-KEY-HERE":
            record("warn" if name != boot else "fail", title, "skipped: api_key is still the placeholder (not contacted)")
            continue
        try:
            t0 = time.time()
            key = str(b.get("api_key", ""))
            hdr = ({"x-api-key": key, "anthropic-version": "2023-06-01"} if b.get("api") == "anthropic" else {"Authorization": "Bearer " + key})
            data = lan_get_json(b["base_url"].rstrip("/") + "/models", timeout=8, headers=hdr)
            served = data.get("data", [])
            ids = [m.get("id") for m in served]
            ms = round((time.time() - t0) * 1000)
        except Exception as e:  # noqa: BLE001
            record("fail" if name == boot else "warn", title, f"no answer from {b['base_url']}: {e}")
            continue
        if b["model"] in ids:
            record("pass", title, f"{urllib.parse.urlsplit(b['base_url']).netloc}, {ms} ms")
        elif b.get("api") != "anthropic" and answers_as(b, hdr):
            # a router (LiteLLM, for one) can answer to a name it keeps out of its list: the brain works, so say so
            record("pass", title, f"{urllib.parse.urlsplit(b['base_url']).netloc} answers as '{b['model']}', though it does "
                                  f"not list that name (a hidden or older name on the server; it lists {ids or 'nothing'})")
        else:
            record("fail" if name == boot else "warn", title,
                   f"serves {ids or 'nothing'}. Fix: {pull_hint(b['base_url'], b['model'], served)}")


def check_chat(cfg):
    code, _, d, _, wall = http("POST", "/api/switch", {"person": PERSON, "brain": cfg.get("boot_brain", "local")})
    q = "How fast do orders ship?"
    code, _, d, _, wall = http("POST", "/chat", {"question": q, "person": PERSON}, timeout=300)
    ok = (code == 200 and isinstance(d, dict) and isinstance(d.get("answer"), str) and d["answer"].strip()
          and isinstance(d.get("nodes"), list) and isinstance(d.get("seconds"), (int, float)))
    if ok:
        LAT["think"] = d["seconds"]
        record("pass", "/chat answers a real question with a nodes array",
               f"brain {d.get('brain')} {d['seconds']}s, nodes {d['nodes']}: {d['answer'][:90]!r}")
    else:
        record("fail", "/chat answers a real question with a nodes array", f"HTTP {code}: {str(d)[:200]}")


def check_voice(cfg):
    """Each mode's speech server: health, engine pinned, model matches config, /tts returns a real WAV."""
    usable = []
    for mode, p in cfg["profiles"].items():
        v = p.get("voice")
        if not v:
            record("warn", f"Voice '{mode}' configured", "no voice block; the browser voice is used")
            continue
        if example(v.get("url")) or (not v.get("url") and v.get("kind") not in ("macos-say", "kokoro-local")):
            record("warn", f"Voice '{mode}'", "no speech server yet; the page talks with the browser's own voice (deploy/MODELS.md)")
            continue
        code, _, st, _, _ = http("GET", f"/api/voice?mode={mode}", timeout=10)
        if not (code == 200 and isinstance(st, dict) and st.get("healthy")):
            record("warn", f"Voice '{mode}' ({v.get('url')}) answers its health check",
                   str((st.get("last_error") if isinstance(st, dict) else None) or st or "no answer")[:140] + " -> browser voice fallback")
            continue
        # does the engine really serve the configured model?
        try:
            if v.get("kind") == "macos-say":
                models_ok = st.get("profile_id") == (v.get("voice_id") or "Daniel")
                served = [f"macOS voice {st.get('profile_id')}"]
                v = dict(v, model_id=f"macOS say ({v.get('voice_id') or 'Daniel'})")
            elif v.get("kind") == "kokoro-local":
                models_ok = bool(st.get("profile_id"))
                served = [f"Kokoro on this machine ({st.get('profile_id')})"]
                v = dict(v, model_id=f"Kokoro on this machine ({v.get('voice_id') or 'bm_george'})")
            elif v.get("kind") == "voicestudio":
                lan_get_json(v["url"].rstrip("/") + "/health", 2)
                models_ok, served = True, ["(VoiceStudio: pinned via /engines/select)"]
            else:
                served = [m.get("id") for m in lan_get_json(v["url"].rstrip("/") + "/v1/models", 3).get("data", [])]
                # an OpenAI-style server may list nothing (or only what it has downloaded): trust the /tts test below
                models_ok = v["model_id"] in served or (v.get("kind") == "openai" and not served)
        except Exception as e:  # noqa: BLE001
            models_ok, served = False, [f"error {e}"]
        pinned = st.get("engine_up") and (st.get("stats") or {}).get("selects", 0) >= 1
        if not (models_ok and pinned):
            record("warn", f"Voice '{mode}' engine pinned to {v['model_id']}",
                   f"pinned={pinned}, engine serves {served}")
            continue
        text = f"Preflight voice check, {LOOP_WORDS[int(time.time()) % 26]} {int(time.time()) % 1000}."
        code, hdr, wav, ttfb, wall = http("POST", "/tts", {"text": text, "mode": mode}, raw=True, timeout=limit(60))
        hv = {k.lower(): v_ for k, v_ in hdr.items()}
        if code == 200 and wav[:4] == b"RIFF" and wav[8:12] == b"WAVE":
            ch, rate, secs = wav_info(wav)
            record("pass", f"Voice '{mode}': healthy, engine pinned, {v['model_id']} matches config, /tts returns WAV",
                   f"{hv.get('x-jarvis-voice')}, {len(wav)} bytes, {secs:.2f}s audio @ {rate} Hz, first byte {ttfb}s ({hv.get('x-jarvis-cache')})")
            usable.append((mode, ttfb))
        else:
            record("warn", f"Voice '{mode}' /tts returns a real WAV", f"HTTP {code}, X-Jarvis-Voice {hv.get('x-jarvis-voice')}")
    return usable


def check_loop(cfg, voices):
    """Render a known sentence, transcribe it, expect the same words back."""
    state = http("GET", f"/api/state?person={PERSON}")[2]
    ears_modes = [m for m in cfg["profiles"] if (cfg["profiles"][m].get("hearing"))]
    if not voices:
        record("warn", "THE LOOP: /tts -> /hear gives the same words back", "no working voice, loop skipped")
        return
    vmode = state.get("voice") if state.get("voice") in [m for m, _ in voices] else voices[0][0]
    # Speech recognition mishears a word now and then, and an update is put back when something new fails here. So a
    # sentence that comes back wrong gets two more tries, with other words: a voice or ears that are really broken miss all three.
    # A fresh sentence each time, so the speak timing is a real render, not a cache hit.
    first = int(time.time()) // 7
    said = {}

    def line(i):
        if i not in said:
            w = LOOP_WORDS[(first + 5 * i) % 26]
            text = LOOP_LINES[i].format(w=w)
            code, _, wav, ttfb, _ = http("POST", "/tts", {"text": text, "mode": vmode}, raw=True, timeout=limit(60))
            said[i] = (text, wav if code == 200 and wav[:4] == b"RIFF" else None, ttfb, code)
        return said[i]

    if line(0)[1] is None:
        record("warn", "THE LOOP: /tts -> /hear", f"/tts HTTP {line(0)[3]}")
        return
    LAT["speak"] = line(0)[2]
    for emode in ears_modes:
        title = f"THE LOOP ({vmode} voice -> {emode} ears) returns the same words"
        missed, answered = [], False
        for i in range(len(LOOP_LINES)):
            text, wav, _, _ = line(i)
            if wav is None:
                continue
            code, _, d, _, wall = http("POST", f"/hear?role=large&mode={emode}", wav, ctype="audio/wav", timeout=limit(60))
            if code != 200 or not isinstance(d, dict):
                missed.append(f"/hear HTTP {code}: {str(d)[:140]}")
                break
            answered = True
            err = wer(text, d.get("text", ""))
            heard = f"heard {d.get('text')!r} in {d.get('seconds')}s, word error {err:.0%}"
            if err <= 0.2:
                record("pass", title, heard + (f" (try {i + 1}; before that: {missed[0]})" if missed else ""))
                if emode == state.get("ears") or LAT["hear"] is None:
                    LAT["hear"] = d.get("seconds")
                break
            missed.append(heard)
        else:
            record("fail", title, f"{len(missed)} sentences, none came back right: " + "; ".join(missed))
            continue
        if not answered:
            record("warn", title, missed[0])
        elif missed and missed[-1].startswith("/hear"):
            record("warn", title, "; ".join(missed))
    if not ears_modes:
        record("warn", "THE LOOP", "no hearing configured")


def check_remember(node_count):
    code_word = CANARY_WORDS[int(time.time()) % len(CANARY_WORDS)] + str(int(time.time()) % 10000)
    fact = f"The preflight canary password is {code_word}."
    code, _, r, _, wall = http("POST", "/remember", {"text": fact, "title": f"Preflight canary {code_word}", "person": PERSON})
    if code != 200 or not isinstance(r, dict) or not r.get("ok"):
        record("fail", "/remember writes a real file", f"HTTP {code}: {str(r)[:200]}")
        return
    disk = os.path.join(ROOT, "notes", r["path"])
    on_disk = os.path.isfile(disk) and code_word in open(disk, encoding="utf-8").read()
    _, _, g, _, _ = http("GET", "/graph-data.js", raw=True)
    in_graph = code_word.encode() in g
    code, _, d, _, _ = http("POST", "/chat", {"question": "What is the preflight canary password?", "person": PERSON + "-remember"}, timeout=300)
    retrieved = isinstance(d, dict) and r.get("id") in (d.get("retrieved") or [])
    answered = isinstance(d, dict) and code_word.lower() in (d.get("answer") or "").lower()
    ok = on_disk and in_graph and retrieved
    record("pass" if ok else "fail", "/remember writes a real file, /chat finds it immediately",
           f"{r['path']} on disk={on_disk}, in graph={in_graph}, retrieved by /chat={retrieved}, "
           f"answer names it={answered}, {wall}s")
    if ok and not answered:
        record("warn", "  brain repeated the remembered fact", f"retrieval worked but the answer was {d.get('answer')!r}")
    code, _, f, _, _ = http("POST", "/forget", {"path": r["path"], "person": PERSON})
    _, _, g2, _, _ = http("GET", "/graph-data.js", raw=True)
    gone = code == 200 and not os.path.exists(disk) and code_word.encode() not in g2
    record("pass" if gone else "fail", "  test note removed again", f"file gone={not os.path.exists(disk)}, out of graph={code_word.encode() not in g2}")


def served_files():
    out = []
    for dp, dn, fn in os.walk(os.path.join(ROOT, "viewer")):
        dn[:] = [d for d in dn if not d.startswith(".")]
        for f in fn:
            if not f.startswith("."):
                out.append(os.path.relpath(os.path.join(dp, f), os.path.join(ROOT, "viewer")).replace(os.sep, "/"))
    return sorted(out)


def unmarked(html):
    """A page without the marks that the server puts to its scripts (pagekeep.py), and without the import map, which it writes out."""
    import pagekeep
    return re.sub(rb"\?v=[0-9a-f]{16}(?=\")", b"", pagekeep.MAP.sub("", html.decode("utf-8", "replace")).encode("utf-8"))


def check_served_match():
    bad, n = [], 0
    for rel in served_files():
        with open(os.path.join(ROOT, "viewer", rel), "rb") as f:
            data = f.read()
        code, hdr, body, _, _ = http("GET", "/" + urllib.parse.quote(rel), raw=True, timeout=30)
        # a household that named its assistant is served its pages with that name in them (2.0.4): exactly that, and nothing else
        named = name_link.clean(urllib.parse.unquote(str(hdr.get("X-Assistant-Name") or "")))
        if named and name_link.is_page("/" + rel):
            data = name_link.page(data.decode("utf-8"), named).encode("utf-8")
        if rel.endswith(".html"):                      # 2.5.1: the page names its scripts with a mark of what is in them; without the marks it has to be the file on disk
            body, data = unmarked(body), unmarked(data)
        disk = hashlib.sha256(data).hexdigest()
        served = hashlib.sha256(body).hexdigest() if code == 200 else f"HTTP {code}"
        n += 1
        if served != disk:
            bad.append(f"{rel}: disk {disk[:12]} vs served {served[:12]}")
    record("pass" if not bad else "fail", "Files the browser is served match the files on disk",
           f"{n} files byte-identical" if not bad else "; ".join(bad))


def check_config_hidden():
    probes = ["/config.json", "/../config.json", "/%2e%2e/config.json", "/..%2fconfig.json", "//config.json",
              "/viewer/../config.json", "/./config.json", "/brain-index.json", "/server.py", "/languard.py",
              "/notes/", "/.venv/pyvenv.cfg", "/logs/outbound.log"]
    leaked, answered = [], 0
    for p in probes:
        try:
            code, _, body, _, _ = http("GET", p, raw=True, timeout=10)
        except Exception:  # noqa: BLE001
            continue
        if not code:                 # nothing answered: that proves nothing either way
            continue
        answered += 1
        if code == 200 and (b'"brains"' in body or b'"profiles"' in body or b"PERSONA" in body or b"notes_dir" in body
                            or b"import " in body or b"SENT" in body or b"home =" in body):
            leaked.append(f"{p} -> 200")
    if leaked:
        loud_fail("config.json (and other project files) NOT reachable from the browser",
                  "LEAKED: " + ", ".join(leaked))
    elif not answered:
        record("warn", "config.json is not reachable from the browser", "could not probe: the server did not answer")
    else:
        record("pass", "config.json is not reachable from the browser", f"{answered} probes, all refused (404)")


def check_page():
    """The main page in a real headless browser with ?mute=1: its scripts finish, and it is this house's page."""
    chrome = next((c for c in CHROME if c and os.path.exists(c)), None)
    if not chrome:
        record("warn", "The page starts in a real browser", "no Chrome/Chromium found for the headless check")
        return
    prof = tempfile.mkdtemp(prefix="kg-preflight-chrome-")
    page_base, stop_relay = languard.door_relay(H)         # family mode: Chrome can't add the front door's secret
    try:
        cmd = [chrome, *ROOT_EXTRA, "--headless=new", "--disable-gpu", *languard.QUIET_CHROME_FLAGS,
               f"--user-data-dir={prof}", "--mute-audio", "--virtual-time-budget=20000", "--dump-dom", page_base + "/?mute=1"]
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=limit(90), env=languard.child_env())
        out = proc.stdout
    except Exception as e:  # noqa: BLE001
        record("warn", "The page starts in a real browser", f"headless Chrome failed: {e}")
        return
    finally:
        stop_relay()
        shutil.rmtree(prof, ignore_errors=True)
    # guard.js runs first and bridge.js last: what bridge.js adds is there only when nothing in between stopped the page
    ok = 'id="whoChip"' in out and 'id="kgbar"' in out
    if not ok:
        try:
            os.makedirs(os.path.join(ROOT, "logs"), exist_ok=True)
            with open(os.path.join(ROOT, "logs", "preflight-chrome.txt"), "w", encoding="utf-8") as f:
                f.write(f"exit {proc.returncode}\n--- stdout ({len(out)} bytes)\n{out[-4000:]}\n--- stderr\n{proc.stderr[-6000:]}")
        except Exception:  # noqa: BLE001
            pass
    record("pass" if ok else "fail", "The page starts in a real browser",
           "its scripts ran to the end, muted" if ok else "the page's scripts did not finish: it crashed or hung (logs/preflight-chrome.txt)")


def check_v81_page():
    """The main page (viewer/index.html): its guard runs first, nothing on it names an outside host,
    and its 3D libraries are on this server and match VERSIONS.txt (setup_vendor.py)."""
    v = os.path.join(ROOT, "viewer")
    html = open(os.path.join(v, "index.html"), encoding="utf-8").read()
    guard = open(os.path.join(v, "v8", "guard.js"), encoding="utf-8").read() if os.path.exists(os.path.join(v, "v8", "guard.js")) else ""
    first = html.find('<script src="/v8/guard.js"></script>')
    probs = []
    if first < 0 or any(0 <= html.find(t) < first for t in ("<script type=\"importmap\"", "<script>", "<script type=\"module\"")):
        probs.append("v8/guard.js does not run before the page's code")
    if "LocalRecognition" not in guard or 'window.webkitSpeechRecognition = LocalRecognition' not in guard:
        probs.append("Chrome's cloud speech recognition is not replaced by the local ears")
    if 'get("mute") === "1"' not in guard:
        probs.append("?mute=1 is not honoured on the main page")
    hosts = sorted(set(re.findall(r"https?://(?!www\.w3\.org)([A-Za-z0-9.-]+\.[a-z]{2,})", html)))
    if hosts:
        probs.append("the page names " + ", ".join(hosts[:4]))
    record("fail" if probs else "pass", "Main page: local ears, mute, nothing from outside",
           "; ".join(probs) if probs else "guard first, Chrome's cloud recogniser replaced by /hear, ?mute=1 silent, no outside host")
    esm = os.path.join(v, "vendor", "esm")
    vers = open(os.path.join(v, "vendor", "VERSIONS.txt"), encoding="utf-8").read()
    if not os.path.isdir(esm):
        record("warn", "Main page: 3D libraries on this server", "not installed yet: sudo ./deploy/install.sh --vendor "
               "(the page shows a banner; the assistant still answers)")
        return
    bad, n = [], 0
    for dp, _, fs in os.walk(esm):
        for f in fs:
            n += 1
            if hashlib.sha256(open(os.path.join(dp, f), "rb").read()).hexdigest() not in vers:
                bad.append(os.path.relpath(os.path.join(dp, f), v))
    gone = []
    try:
        import setup_vendor
        page = [os.path.join(v, "index.html")] + [os.path.join(v, "v8", f) for f in os.listdir(os.path.join(v, "v8")) if f.endswith(".js")]
        gone = setup_vendor.missing_imports(esm, page)
    except Exception as e:  # noqa: BLE001
        gone = [f"(could not check imports: {e})"]
    record("fail" if bad or gone else "pass", "Main page: 3D libraries on this server",
           (f"{len(bad)} of {n} files do not match VERSIONS.txt: {', '.join(bad[:3])}" if bad else
            f"the page would stop at 'loading…': missing {', '.join(gone[:4])} (rerun: sudo ./deploy/install.sh --vendor)" if gone else
            f"{n} files, every sha256 pinned in vendor/VERSIONS.txt, every import resolves"))


def check_no_keys(cfg):
    secrets = {"placeholder PUT-YOUR-KEY-HERE": "PUT-YOUR-KEY-HERE"}
    for name, b in cfg.get("brains", {}).items():
        k = str(b.get("api_key", ""))
        if k and k.lower() not in ("none", "ollama", "", "put-your-key-here") and len(k) >= 8:
            secrets[f"brains.{name}.api_key"] = k
    patterns = {"sk- style key": re.compile(rb"\bsk-[A-Za-z0-9_-]{12,}"), "Bearer token": re.compile(rb"Bearer [A-Za-z0-9._-]{16,}"),
                "x-api-key": re.compile(rb"x-api-key\s*[:=]\s*['\"][^'\"]{8,}")}
    hits = []
    for rel in served_files():
        with open(os.path.join(ROOT, "viewer", rel), "rb") as f:
            data = f.read()
        for label, s in secrets.items():
            if s.encode() in data:
                hits.append(f"{rel}: {label}")
        for label, pat in patterns.items():
            if pat.search(data):
                hits.append(f"{rel}: {label}")
    record("pass" if not hits else "fail", "No cloud key anywhere under viewer/",
           f"{len(served_files())} files scanned for {len(secrets)} configured key(s) + 3 key shapes" if not hits else "; ".join(hits))


CDN_HOSTS = re.compile(r"(?:cdn\.jsdelivr\.net|unpkg\.com|cdnjs\.cloudflare\.com|cdn\.skypack\.dev|esm\.sh|esm\.run|"
                       r"ajax\.googleapis\.com|fonts\.googleapis\.com|fonts\.gstatic\.com|code\.jquery\.com|"
                       r"cdn\.tailwindcss\.com|stackpath\.bootstrapcdn\.com|cdn\.[a-z0-9-]+\.[a-z]{2,}|jspm\.io|ga\.jspm\.io|"
                       r"rawgit|raw\.githubusercontent\.com|statically\.io|polyfill\.io)", re.I)
LOAD_URL = re.compile(r"""(?:src|href)\s*=\s*["'](https?:)?//[^"']+|fetch\(\s*["']https?://|import\s*\(?\s*["']https?://|"""
                      r"""from\s+["']https?://|url\(\s*["']?https?://|@import\s+["']https?://""", re.I)


def check_no_cdn():
    hits = []
    for rel in served_files():
        if rel == "vendor/VERSIONS.txt":     # the provenance record: it must name where each file came from
            continue
        with open(os.path.join(ROOT, "viewer", rel), encoding="utf-8", errors="replace") as f:
            txt = f.read()
        for m in CDN_HOSTS.finditer(txt):
            hits.append(f"{rel}: {m.group(0)}")
        if rel.endswith((".html", ".css")):        # the bundled library's doc comments are not loads; pages are checked for loads
            for m in LOAD_URL.finditer(txt):
                hits.append(f"{rel}: loads {m.group(0)[:60]}")
    vers = os.path.isfile(os.path.join(ROOT, "viewer", "vendor", "VERSIONS.txt"))
    ok = not hits and vers
    record("pass" if ok else "fail", "No CDN reference anywhere under viewer/",
           (f"{len(served_files()) - 1} files clean (vendor/VERSIONS.txt is the provenance record, so it names its source)" if ok else
            ("; ".join(hits[:6]) or "") + ("" if vers else " vendor/VERSIONS.txt missing")))


def drill_mode(cfg):
    """A machine with its own brain runs the strict drill; a hub (no local models) runs the LAN drill."""
    return "local" if ("local" in cfg.get("brains", {}) and "local" in cfg.get("profiles", {})) else "lan"


def wait_quiet(limit=30, quiet=3):
    """Let earlier checks' web reads finish before a drill: the server files every connection under the newest turn,
    so a page read still in flight from the web checks would otherwise land in the drill's list."""
    code, _, t, _, _ = http("POST", "/drill/start", {"label": "preflight: settle"}, timeout=10)
    if code != 200 or not isinstance(t, dict):
        return
    seen, still, end = -1, 0.0, time.time() + limit
    while time.time() < end and still < quiet:
        time.sleep(0.5)
        _, _, c, _, _ = http("GET", f"/drill/connections?turn={t.get('turn')}", timeout=10)
        n = len((c or {}).get("server", [])) if isinstance(c, dict) else 0
        still = still + 0.5 if n == seen else 0.0
        seen = n


def check_drill(mode="local"):
    wait_quiet()
    try:
        for attempt in (1, 2):    # a broken chain (not a leak) gets one more try: Chrome or a server can be slow to wake
            p = subprocess.run([sys.executable, os.path.join(ROOT, "drill.py"), mode], capture_output=True, text=True,
                               timeout=limit(240), env=dict(os.environ, KG_URL=H))
            if p.returncode == 0 or "the chain broke" not in p.stdout:
                break
    except Exception as e:  # noqa: BLE001
        record("fail", "The drill passes in local mode", f"could not run drill.py: {e}")
        return
    m = re.search(r"== HOSTS THAT ARE NOT localhost OR 127\.0\.0\.1:\n\s+(.*)", p.stdout)
    hosts = m.group(1).strip() if m else "?"
    verdict = (re.findall(r"DRILL (?:PASSED|FAILED).*", p.stdout) or [p.stdout[-200:] + p.stderr[-200:]])[-1]
    why = re.findall(r"^\s+problem: (.*)$", p.stdout, re.M)
    if why and p.returncode != 0:
        verdict += " Why: " + "; ".join(why)       # say which link of the chain broke, not just that it did
    title = {"local": "The drill passes in local mode",
             "lan": "The drill passes in LAN mode (models never reach the internet)",
             "web": "A web search answers with sources, and the models stay on the LAN"}.get(mode, mode)
    if mode == "web":
        w = re.search(r"web reads \(allowed\): (.*)", p.stdout)
        detail = f"web: {w.group(1).strip() if w else '?'}; {verdict}"
    else:
        detail = f"off-machine hosts: {hosts}; {verdict}"
    record("pass" if p.returncode == 0 else "fail", title, detail)


def check_web_guard():
    """No network needed: web reads may never be aimed at this machine, cloud metadata, or (unasked) the LAN."""
    bad = []
    for url, lan_ok in (("http://127.0.0.1:4700/config.json", True), ("http://169.254.169.254/latest/meta-data/", True),
                        ("http://192.168.1.1/", False), ("file:///etc/passwd", True)):
        try:
            languard.check_web(url, allow_lan=lan_ok)
            bad.append(url)
        except languard.NotLocal:
            pass
    record("fail" if bad else "pass", "Web reads cannot be aimed at this machine or the LAN",
           ("ALLOWED: " + ", ".join(bad)) if bad else "this machine, 169.254 metadata, file: and unasked LAN addresses all refused")


def check_web(cfg):
    """The web half: read one public page, and search through SearXNG."""
    w = cfg.get("web") or {}
    if w.get("enabled") is False:
        record("warn", "Web abilities", "web.enabled is false in config.json")
        return False
    try:
        import web as web_mod
    except Exception as e:  # noqa: BLE001
        record("fail", "web.py loads", str(e))
        return False
    t0 = time.time()
    try:
        p = web_mod.read_page(w.get("test_url") or "https://example.com/", timeout=10, reason="web: preflight read")
        ok = len(p["text"]) > 20
        record("pass" if ok else "fail", "Jarvis can read a page on the internet",
               f"{p['url']} -> “{p['title']}”, {len(p['text'])} chars, {time.time() - t0:.2f}s")
    except Exception as e:  # noqa: BLE001
        record("fail", "Jarvis can read a page on the internet", f"{e} (does this VM have internet access?)")
    sx = web_mod.searxng_url(cfg)
    if not sx and web_mod.can_search(cfg):
        record("pass", "web search", "without a SearXNG: " + ("Firecrawl" if web_mod.weblook.key(cfg) else "Wikipedia"))
        return True
    if not sx or example(sx):
        record("warn", "SearXNG answers searches", "web.searxng_url is not set in config.json: search is off (Settings, Connections, Web search also offers Wikipedia and a free Firecrawl key)")
        return False
    t0 = time.time()
    try:
        hits = web_mod.search(cfg, "Springfield Illinois")
        ok = bool(hits)
        record("pass" if ok else "fail", "SearXNG answers searches (JSON)",
               f"{sx}: {len(hits)} results in {time.time() - t0:.2f}s, first: {hits[0]['url'] if hits else '-'}")
        return ok
    except Exception as e:  # noqa: BLE001
        record("fail", "SearXNG answers searches (JSON)", f"{sx}: {e}")
        return False



# ---------------------------------------------------------------- the senses (HOLOFACE, HOLO, EYES, FOCUS)
SEE_TEST_NUMBER = "742"
SEE_TEST_JPEG = "data:image/jpeg;base64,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"


def says_742(answer):
    """The test picture shows 742. A brain that can see may say it in digits ("742", "7 4 2") or in words
    ("seven hundred and forty-two", "seven four two"): both mean it read the picture."""
    a = str(answer or "").lower()
    if "742" in re.sub(r"[\s,.-]", "", a):
        return True
    words = re.sub(r"[^a-z]+", " ", a)
    return bool(re.search(r"\bseven hundred (and )?forty two\b|\bseven four two\b|\bseven forty two\b", words))


def check_senses(cfg, ready=True):
    """Static: MediaPipe is vendored, its Google logging is disabled, and it names no outside address.
    Live: the vision brain reads the number on a test picture through /see (the one door frames go through)."""
    mp = os.path.join(ROOT, "viewer", "vendor", "mediapipe")
    need = ["vision_bundle.mjs", "hand_landmarker.task", "face_landmarker.task", "wasm/vision_wasm_internal.wasm",
            "wasm/vision_wasm_internal.js", "wasm/vision_wasm_nosimd_internal.wasm", "wasm/vision_wasm_nosimd_internal.js"]
    missing = [f for f in need if not os.path.isfile(os.path.join(mp, f))]
    face = os.path.isfile(os.path.join(ROOT, "viewer", "faces", "glass-man.mp4"))
    problems = []
    if missing:
        problems.append("missing " + ", ".join(missing))
    else:
        js = open(os.path.join(mp, "vision_bundle.mjs"), encoding="utf-8", errors="replace").read()
        if "JARVIS SHIM" not in js or "odml.pa.googleapis.com" in js:
            problems.append("vision_bundle.mjs still has Google's usage logging switched on")
        urls = sorted(set(re.findall(r"https?://[A-Za-z0-9.-]+", js)))
        if urls:
            problems.append("vision_bundle.mjs names " + ", ".join(urls[:4]))
    if not face:
        problems.append("viewer/faces/glass-man.mp4 missing")
    try:
        csp = str(http("GET", "/", raw=True, timeout=10)[1].get("Content-Security-Policy") or "")
    except Exception:  # noqa: BLE001
        csp = ""
    if "'wasm-unsafe-eval'" not in csp:
        problems.append("the page's CSP does not allow WebAssembly, so hand and face tracking cannot start")
    record("fail" if problems else "pass", "Senses: MediaPipe is ours, its logging is off, it calls nobody",
           "; ".join(problems) if problems else "hand + face landmarkers vendored, Google logging disabled, no outside address in the bundle, the face films present")
    if not ready:
        return
    code, _, d, _, secs = http("POST", "/see", {"image": SEE_TEST_JPEG, "question": "What number is written in this picture?",
                                                "purpose": "eyes", "person": PERSON + "-eyes"}, timeout=120)
    ans = (d or {}).get("answer", "") if isinstance(d, dict) else ""
    if code == 200 and says_742(ans):
        record("pass", "EYES: the vision brain reads a test picture through /see", f"{d.get('brain')}: {ans[:90]!r}, {secs}s")
    elif code == 200:
        record("warn", "EYES: the vision brain reads a test picture through /see", f"{d.get('brain')} answered {ans[:90]!r} (no 742): pick a brain that can see in config.json vision.brains")
    else:
        record("fail", "EYES: the vision brain reads a test picture through /see", f"HTTP {code}: {str(d)[:140]}")


def check_tools(cfg):
    """The tool system: what is wired, what is waiting for a key, and the confirm gate holds."""
    code, _, d, _, _ = http("GET", "/api/integrations", timeout=10)
    if code != 200 or not isinstance(d, dict):
        record("fail", "Tools and integrations answer", f"/api/integrations -> HTTP {code}")
        return
    on = [n for n, v in (("Home Assistant", d.get("home_assistant")), ("Google", (d.get("google") or {}).get("connected")),
                         ("Telegram", d.get("telegram")), ("phone line", d.get("phone"))) if v]
    waiting = [n for n, v in (("Home Assistant token", d.get("home_assistant")), ("Google sign-in", (d.get("google") or {}).get("connected")),
                              ("Telegram bot token", d.get("telegram")), ("Retell key", d.get("phone"))) if not v]
    record("pass", "Tools are wired", f"{len(d.get('tools') or [])} tools; connected: {', '.join(on) or 'none'}"
           + (f"; waiting for: {', '.join(waiting)}" if waiting else ""))
    risky = d.get("gated") or []
    record("pass" if risky else "warn", "Send / spend / delete / secure tools always ask first",
           "confirm-gated: " + ", ".join(risky) if risky else "no gated tools registered")
    broken = d.get("missing_modules") or []
    errs = [k for k, v in d.items() if isinstance(v, dict) and v.get("error")]
    record("fail" if broken or errs else "pass", "Every tool module loaded",
           (f"present but not loaded: {', '.join(broken)} (see logs/server.log)" if broken else "")
           + (f"; status errors: {', '.join(errs)}" if errs else "") if broken or errs else ", ".join(d.get("modules") or []))
    try:
        import tools as T
        lights = T.wanted_groups("turn off the kitchen lights")
        plain = T.wanted_groups("how fast do orders ship?")
        ok = "home" in lights and "google" not in lights and plain <= {""}
        record("pass" if ok else "fail", "Only the tools a question needs are sent to the brain",
               "lights -> home tools only; a plain question -> no extra tools" if ok else f"lights: {sorted(lights)}, plain: {sorted(plain)}")
    except Exception as e:  # noqa: BLE001
        record("warn", "Only the tools a question needs are sent to the brain", str(e)[:120])
    record("pass", "Models: cloud allowed by your setting" if d.get("cloud_models_allowed") else "Models: LAN only",
           "network.models_lan_only is false: brains may be cloud (logged as CLOUD); the page itself stays LAN-only"
           if d.get("cloud_models_allowed") else "network.models_lan_only is not false: every brain, voice and ear must be on the LAN")

SLOW_TESTS = ("AK", "AF", "AR", "E", "J", "D", "AO", "BA", "T", "I", "G", "P", "W", "O")       # started first, so that none of them is left over at the end


def self_tests_at_once():
    """How many self-tests run side by side: three for each processor, six at most; two where little memory is free (some of
    them start a browser). JARVIS_SELF_TESTS=1 runs them one after another."""
    want = os.environ.get("JARVIS_SELF_TESTS", "")
    if want.isdigit() and int(want):
        return min(int(want), 16)
    n = min(6, 3 * (os.cpu_count() or 1))
    try:
        with open("/proc/meminfo", encoding="ascii") as f:
            free = next(int(ln.split()[1]) for ln in f if ln.startswith("MemAvailable:"))
        return min(n, 2) if free < 2 * 1024 * 1024 else n
    except (OSError, StopIteration, ValueError, IndexError):
        return min(n, 2)


def check_self_tests():
    """The offline section tests (fakes for every outside part): the code paths for the tools, with nothing real touched."""
    import glob
    import subprocess
    tests = sorted(glob.glob(os.path.join(ROOT, "tests", "test_section_*.py")))
    if not tests:
        record("warn", "Offline self-tests", "tests/ is missing")
        return
    about = {"A": "second brain, personality, iPhone notifications",
             "B": "MCP apps, missions/Builder, website teardowns",
             "C": "reflex, conversation mode, cloned voice",
             "D": "Mac screen takeover and Mac controls",
             "E": "self-hosted phone line",
             "F": "subscription sweep (Gmail receipts, cancellation drafts)",
             "K": "commands only from Jarvis's own page; built apps sandboxed, no trackers",
             "G": "remote screen takeover (agents, pairing)",
             "H": "shared database (sync, lease, relay)",
             "I": "transfer to my machine",
             "J": "no hidden connections (audit)",
             "L": "the V8.1 install guide, phrase by phrase",
             "M": "the family: one sign-in, a private Jarvis each, family notes, children's limits",
             "N": "the family phone line: one number, a code each",
             "O": "texts: iMessage through the family Mac (send, replies, reminders)",
             "P": "the Workshop, the Team and the Studio on your own brain (V8.2's makers); gesture control, the shelf (V8.3)",
             "Q": "the outside door: through Cloudflare only with your Access sign-in's token",
             "R": "the installer's small print: named key prompts, upgrades that leave your settings alone",
             "S": "the Jarvis app: /api/v1, a device sign-in for each phone, notifications through Apple",
             "T": "update yourself: Jarvis asks, root pulls and installs, a worse version is put back; how did the update go",
             "U": "masters; adding, renaming and removing people on the Settings page (a master asks, root checks again and does it)",
             "V": "how Jarvis addresses each person: sir, ma'am, their name, or no title",
             "W": "answers shown in the Jarvis app while they are written: plain conversation only",
             "X": "the family's brains: a master sets them on the Settings page, each Jarvis gets only its own",
             "Y": "an easier first setup: the model prompt, a firewall that finds your network, the Help panel",
             "Z": "fewer pieces: the family's data in SQLite (file rights), search and a way in set up by the installer",
             "AA": "the app's QR sign-in, files, lists and timers; the hub's health; the whole-hub backup",
             "AB": "chores from ChoreOps; an app connection of your own (God's Eye View) and who in the family gets it; which brains are up",
             "AC": "media requests through Seerr (children ask, a grown-up approves); review the network, read only",
             "AD": "each person's own face for Jarvis, and the voice that goes with it",
             "AO": "orders to the house",
             "AP": "the second security audit: briefings and other people's words, a child's calls, spreadsheets, who a proxy speaks for, a film's browser",
             "AQ": "orders from a phone call: Yes and No in the apps, for a day, once; and what a new hub's users and folders are called",
             "AR": "a public demo hub: who gets in, what is there, how much, and that it is emptied; saved builds that are thrown away",
             "AS": "the Lab: simulations that the brain writes, the room they are locked in, changes, repairs and the shelf",
             "AU": "the Bench: parts for a 3D printer, measures, repairs, pulling apart, what the engine gets and what it hands out",
             "AV": "the Camera: the still, the film from it, the queue, stopping, what it says when a machine is busy or off",
             "AW": "the exam: how good a brain is at each job, what the browser may report, whose result it is, and what one hears before a job it did badly at",
             "AX": "thinking only when it is needed: quick first, a check of its own, then step by step, with model servers of every kind; and no model known by its name",
             "AY": "another brain steps in when one can't be reached, what paid ones may cost in a month, and whether a server still has the model that was checked",
             "AZ": "the code audit of 2.5: rooms without a way out, the last press of a key, half answers, what paid brains cost, names of models, servers with other habits",
             "BG": "Hearth for Mac: what the app does itself counts as set up, what needs sudo isn't offered, and a Mac that keeps the app off the home network",
             "BH": "Hearth for Mac by itself: the web without a search server, this Mac's calendar, reminders and contacts, and Apple's model",
             "BI": "Hearth for Mac: a model inside the app, fetched, started and ended",
             "BE": "talking to it: the page shows that it hears somebody, what it understood and why it did nothing",
             "BF": "the tour of the main buttons; the assistant's own name where the lists are kept and in the Tools panel",
             "BK": "the code audit of 2.5.2: requests that can't be read, what is never searched for by itself, home said in passing, a yes that couldn't be saved, a hub that is away behind a family's front door",
             "BJ": "the weather from a forecast, home said aloud, and a search without a search server",
             "BD": "a \"stop\" while it is talking: twice, politely, with its own words around it, or written like one",
             "BL": "a server has nothing of Hearth for Mac in it, nothing answers for it there, and the self-tests leave settings, notes and data alone",
             "BC": "the hub inside Hearth for Mac: nothing written into the program, only the app gets in, and it ends with the app",
             "BB": "pages that load faster: connections that stay open, scripts that the browser keeps, and never an old script beside a new page",
             "BA": "pages that follow slow work to its end, also after a reload; builds whose line breaks; what a paid service still had; outages on the health page; papers for every household",
             "AT": "the children's switches: allow, ask a grown-up, off; who is asked, whose yes counts, for how long, and that a child can't give it",
             "AF": "the security audit of December 2026: slow and odd requests, guessing, stolen phones, what counts as a yes; and the assistant's name",
             "AH": "the Settings page of a hub without a family: the name, the notifications key, the health",
             "AI": "Telegram, Google mail and calendar and the rest of the office, and old files cleared away by an update",
             "AK": "website teardowns: which site is meant, the clean browser, the note, with a stand-in for REA",
             "AL": "the Workshop: scripts, builds, talking to them, repairs, the shelf, pictures and photographs, with a stand-in for the brain (and every tool on the real stage)",
             "AM": "the telephone: what is wanted, the question before a call, the hosted line, what comes after a call, the calendar, the briefing by phone, with stand-ins for Retell and the brain",
             "AN": "the main page: what a sentence asks for, when a reminder is due, what a voice reads out",
             "AJ": "the Studio's film maker, step by step, with a stand-in for the renderer",
             "AG": "he remembers: new lists, \"add it to that\" after a restart, \"remember that\" kept in the second brain",
             "AE": "lights that glow while Jarvis talks, and the page's personality settings"}
    # every self-test makes throwaway copies of Jarvis: give them ONE scratch folder on disk and delete it afterwards
    # (until 2026-10-31 they piled up in /tmp, which Ubuntu keeps in memory: gigabytes after a few dozen preflights)
    from concurrent.futures import ThreadPoolExecutor, as_completed
    sweep_old_test_copies()
    scratch = tempfile.mkdtemp(prefix="jarvis-preflight-", dir="/var/tmp" if os.path.isdir("/var/tmp") else None)
    letters = {t: os.path.basename(t)[len("test_section_"):-3].upper() for t in tests}
    names = {t: f"{x} ({about[x]})" if x in about else x for t, x in letters.items()}

    def run(t, crowd):
        """One self-test: ("ok" | "skipped" | "bad", what to say about it, seconds)."""
        x, t0 = letters[t], time.time()
        if crowd == 1:
            print(f"   … self-test {tests.index(t) + 1} of {len(tests)}: {names[t]} running", flush=True)       # (the installer's bar goes by these two lines)
        own = tempfile.mkdtemp(prefix=x.lower() + "-", dir=scratch)             # nobody clears away another test's files
        most = limit(300 if x.startswith(("E", "H", "J", "P")) else 120) * (2 if crowd > 1 else 1)
        try:
            # 1.30.1: no keyboard for a self-test. Run by hand, preflight has a terminal; a test that reached a prompt
            # (the hidden token question in AB) sat there until someone pressed Enter. No stdin and no controlling
            # terminal: a prompt now fails at once instead of waiting.
            r = subprocess.run([sys.executable, t], cwd=ROOT, capture_output=True, text=True, env=dict(os.environ, TMPDIR=own, TEMP=own, TMP=own),
                               stdin=subprocess.DEVNULL, start_new_session=True, timeout=most)
        except subprocess.TimeoutExpired:
            return "bad", f"did not finish in {most:.0f} s", time.time() - t0
        out, took = r.stdout + r.stderr, time.time() - t0
        fails = [ln[5:] for ln in out.splitlines() if ln.startswith("FAIL ")]
        if r.returncode == 0 and "WARN skipped" in out:      # e.g. H needs a throwaway test database
            return "skipped", "skipped (no test database here; checked where one exists)", took
        if r.returncode != 0 or fails:
            return "bad", "; ".join(f[:90] for f in fails[:5]) + (f"; and {len(fails) - 5} more" if len(fails) > 5 else "") if fails else f"exit {r.returncode} {out.strip()[-120:]}", took
        return "ok", str(sum(1 for ln in out.splitlines() if ln.startswith("PASS "))), took

    # 2.4.6: side by side. They spend most of their time waiting (for a time limit to pass, for a helper to start), not
    # working: one after another they took 7 minutes on two processors, together a minute and a quarter. Slowest first.
    crowd = self_tests_at_once()
    order = tests if crowd == 1 else sorted(tests, key=lambda t: SLOW_TESTS.index(letters[t]) if letters[t] in SLOW_TESTS else len(SLOW_TESTS))
    began, results = time.time(), {}
    print(f"   … {len(tests)} self-tests, {f'{crowd} at a time' if crowd > 1 else 'one at a time'}", flush=True)
    pool = ThreadPoolExecutor(crowd)
    try:
        jobs = {pool.submit(run, t, crowd): t for t in order}
        for job in as_completed(jobs):
            t = jobs[job]
            how, what, took = results[t] = job.result()
            say = {"ok": "ok", "skipped": "skipped", "bad": "FAIL" if crowd == 1 else "not passed, will try again alone"}[how]
            print(f"   … {f'{len(results)}/{len(tests)} ' if crowd > 1 else ''}self-test {names[t]}: {say} in {took:.0f}s", flush=True)
    finally:
        pool.shutdown(wait=True, cancel_futures=True)
    again = []
    if crowd > 1:             # a busy machine is no reason to call a version broken (an update is taken back for it): alone, its answer counts
        for t in [t for t in tests if results[t][0] == "bad"]:
            how, what, took = results[t] = run(t, 1)
            print(f"   … self-test {names[t]} on its own: {'FAIL' if how == 'bad' else how} in {took:.0f}s", flush=True)
            if how == "ok":
                again.append(letters[t])
    print(f"   … self-tests done in {time.time() - began:.0f}s", flush=True)
    shutil.rmtree(scratch, ignore_errors=True)
    bad = [f"{names[t]}: {results[t][1]}" for t in tests if results[t][0] == "bad"]
    counts = [f"{names[t]} {results[t][1]}" for t in tests if results[t][0] != "bad"]
    record("fail" if bad else "pass", "Offline self-tests (every tool, with stand-ins for the outside services)",
           "; ".join(bad) if bad else "passed: " + ", ".join(counts) + (f". Passed only when run alone: {', '.join(again)}" if again else ""))


def check_family(cfg):
    """Family mode: the sign-in in front, everyone's Jarvis answering, and this one unreachable without the sign-in."""
    srv = cfg.get("server") or {}
    if not srv.get("door_secret"):
        return
    import http.client
    port = int(srv.get("port") or 4701)
    front = int(srv.get("front_port") or 4700)
    try:
        c = http.client.HTTPConnection("127.0.0.1", front, timeout=8)
        c.request("GET", "/frontdoor/health")
        d = json.loads(c.getresponse().read() or b"{}")
        c.close()
        down = [m["id"] for m in d.get("members", []) if not m.get("up")]
        record("fail" if down else "pass", "Family: the sign-in is up and everyone's Jarvis answers",
               (f"not answering: {', '.join(down)}" if down else
                f"{d.get('family')}: " + ", ".join(f"{m['id']} ({m['role']}, :{m['port']})" for m in d.get("members", []))))
    except Exception as e:  # noqa: BLE001
        record("fail", "Family: the sign-in is up and everyone's Jarvis answers", f"front door on :{front}: {e}")
    try:                                     # no secret -> refused, even from this machine
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=8)
        c.request("GET", "/api/people")
        code = c.getresponse().status
        c.close()
        record("pass" if code == 403 else "fail", "Family: this Jarvis refuses anyone who skips the sign-in",
               f"a request without the front door's secret got HTTP {code}")
    except Exception as e:  # noqa: BLE001
        record("fail", "Family: this Jarvis refuses anyone who skips the sign-in", str(e))
    lan = None
    try:
        import socket as _s
        k = _s.socket(_s.AF_INET, _s.SOCK_DGRAM)
        k.connect(("192.168.1.1", 9))
        lan = k.getsockname()[0]
        k.close()
        k = _s.create_connection((lan, port), timeout=3)
        k.close()
        record("fail", "Family: this Jarvis listens on this machine only", f"{lan}:{port} accepted a connection")
    except OSError:
        record("pass", "Family: this Jarvis listens on this machine only", f"{lan or 'the LAN address'}:{port} refuses; 127.0.0.1:{port} only")
    owner = cfg.get("owner") or {}
    role = str(owner.get("role") or "")
    try:
        import tools as _tools
        lim = _tools.limits(cfg)
        record("pass", f"Family: {owner.get('name')} ({role})",
               ("limits: no " + ", ".join(lim.get("deny_risks") or []) + "; off: " + ", ".join(lim.get("deny_groups") or []))
               if lim else "no limits (adult)")
    except Exception as e:  # noqa: BLE001
        record("warn", f"Family: {owner.get('name')} ({role})", str(e)[:120])


def sweep_old_test_copies():
    """Delete the self-test copies earlier preflights left in the temp folders (this user's only, older than an hour)."""
    import glob
    import shutil
    import tempfile
    freed = 0
    for base in {tempfile.gettempdir(), "/tmp", "/var/tmp"}:
        for d in glob.glob(os.path.join(base, "jarvis-*")) + glob.glob(os.path.join(base, "panel-shots-*")) + \
                glob.glob(os.path.join(base, "hands-agent-*")) + glob.glob(os.path.join(base, "kg-drill-chrome-*")) + \
                glob.glob(os.path.join(base, "tmp*")):
            try:
                st = os.stat(d)
                if not os.path.isdir(d) or st.st_uid != os.getuid() or time.time() - st.st_mtime < 3600:
                    continue
                if os.path.basename(d).startswith("tmp") and not os.path.exists(os.path.join(d, "server.py")) \
                        and not os.path.isdir(os.path.join(d, "data")):
                    continue                                   # a bare tmpXXXX that isn't one of ours: leave it
                freed += sum(os.path.getsize(os.path.join(dp, f)) for dp, _, fs in os.walk(d) for f in fs
                             if os.path.isfile(os.path.join(dp, f)))
                shutil.rmtree(d, ignore_errors=True)
            except OSError:
                continue
    if freed > 1_000_000:
        print(f"   … removed {freed / 1e9:.1f} GB of self-test copies earlier runs left behind", flush=True)


def check_database(cfg):
    """The shared database: reachable, tables present, which copy is active, how far behind, last backup."""
    if not (cfg.get("database") or {}).get("url"):
        return
    code, _, d, _, _ = http("GET", "/api/integrations", timeout=15)
    db = (d or {}).get("database") if code == 200 and isinstance(d, dict) else None
    if not db:
        record("warn", "Shared database", "no status from the server")
        return
    if db.get("backend") != "postgres":
        record("warn", "Shared database", "not in use yet: type its password with  sudo ./deploy/install.sh --keys  (then migrate_db.py)")
        return
    if db.get("conflicts"):
        record("warn", "Changes set aside after a takeover",
               f"{len(db['conflicts'])} folder(s) in data/.sync-conflict/ ({', '.join(db['conflicts'][-3:])}): look through them, "
               "copy back anything you want, then delete the folder")
    if db.get("offline") and db.get("active"):
        since = db.get("offline_since")
        record("warn", "Shared database reachable",
               f"NO: running offline from this copy's own files{f' for {int(time.time() - since)} s' if since else ''}; "
               f"{db.get('pending') or 0} change(s) will be pushed when it is back ({str(db.get('error') or '')[:120]})")
        return
    if not db.get("reachable"):
        record("fail", "Shared database reachable", str(db.get("error") or "unreachable")[:200])
        return
    h = db.get("holder") or {}
    record("pass", "Shared database reachable, tables present",
           f"{db.get('files')} files ({(db.get('bytes') or 0) / 1e6:.1f} MB), encryption {'on' if db.get('encryption') else 'OFF'}")
    if not db.get("migrated_at"):
        record("warn", "Shared database migrated", f"not yet: sudo -u {hub_names.HUB_USER} python3 migrate_db.py, then restart Jarvis")
    rel = http("GET", "/api/relay", timeout=10)[2] or {}
    who = h.get("instance") or "nobody"
    if rel.get("relay"):
        record("pass", "Active copy", f"{who} is active; this copy ({db.get('instance')}) relays to {rel.get('url')}")
    else:
        lag = db.get("lag_s")
        ok = db.get("active") and (lag is None or lag < 60) and not db.get("error")
        record("pass" if ok else "warn", "Active copy",
               f"this copy ({db.get('instance')}) is active; last sync {lag}s ago, {db.get('pending') or 0} change(s) waiting"
               + (f"; {db.get('skipped_secrets')} secret file(s) NOT synced (no encryption key)" if db.get("skipped_secrets") else "")
               + (f"; error: {db.get('error')}" if db.get("error") else ""))
    record("pass" if db.get("last_backup") else "warn", "Database backup",
           db.get("last_backup") or "none yet (the active copy makes one each night at 3:00; or run python3 backup_db.py)")


def check_makers(cfg):
    """V8.2's makers (1.1.0). Static: the Workshop's stage is sandboxed and names no outside host. Live: the brain the
    workshop would use really builds something (first part, total time, parts), and the Studio renders a 1.5 s test film.
    Not being set up is never a failure: it is a WARN with the next step."""
    code, _, st, _, _ = http("GET", "/fable/status?person=" + urllib.parse.quote(PERSON + "-workshop"), timeout=20)
    if code != 200 or not isinstance(st, dict):
        record("warn", "Workshop: the module answers", f"/fable/status -> HTTP {code} (is workshop_link.py loaded? see logs/server.log)")
        return
    code, hdr, body, _, _ = http("GET", "/fable/w/preflight-check?kind=studio&stage=studio", raw=True, timeout=30)
    csp = ""
    for k, v in (hdr.items() if hasattr(hdr, "items") else []):
        if k.lower() == "content-security-policy":
            csp = v
    if code == 200:
        page = body.decode("utf-8", "replace")
        bad = []
        if "sandbox allow-scripts" not in csp or "allow-same-origin" in csp:
            bad.append("the stage is not sandboxed to an opaque origin")
        if "connect-src 'none'" not in csp or "http" in csp:
            bad.append("the stage's policy lets it reach a host")
        if re.search(r"""(?:src|href)\s*=\s*["']https?://|from\s+["']https?://|importmap""", page):
            bad.append("the stage page loads from another host")
        record("fail" if bad else "pass", "Workshop: model-written code runs only in a sandboxed frame with no network",
               "; ".join(bad) if bad else f"opaque origin, connect-src 'none', three.js and the kit inlined ({len(body) // 1024} KB), no outside host")
    else:
        record("warn", "Workshop: the 3D stage is installed", "not yet: sudo ./deploy/install.sh --vendor (bundles the stage; the rest of Jarvis is unaffected)")
    if not st.get("ok"):
        record("warn", "Workshop: a brain builds a live 3D model", str(st.get("problem") or "not ready")[:200])
    else:
        for attempt in (1, 2):        # what a language model writes differs from time to time: one bad answer gets a second try
            t0 = time.time()
            code, _, job, _, _ = http("POST", "/fable/world", {"brief": "build me a simple desk lamp with a round base", "person": PERSON + "-workshop"}, timeout=60)
            wid = (job or {}).get("id") if isinstance(job, dict) else None
            first = None
            d = {}
            while wid and time.time() - t0 < 300:
                code, _, d, _, _ = http("GET", f"/fable/world/{wid}/poll?after=0", timeout=30)
                d = d if isinstance(d, dict) else {}
                parts = [p for p in d.get("parts") or [] if p.get("op") == "part"]
                if parts and first is None:
                    first = time.time() - t0
                if d.get("status") in ("live", "error"):
                    break
                time.sleep(1.0)
            if d.get("status") != "error":
                break
            http("POST", f"/fable/world/{wid}/delete", {}, timeout=20) if wid else None
        parts = [p for p in d.get("parts") or [] if p.get("op") == "part"]
        said = any(p.get("op") == "say" for p in d.get("parts") or [])
        took = time.time() - t0
        who = f"{d.get('brain_label') or st.get('brain_label') or st.get('brain')} ({'LAN' if d.get('local', st.get('local')) else 'cloud'})"
        if not wid:
            record("fail", "Workshop: a brain builds a live 3D model", f"could not start: {str(job)[:160]}")
        elif d.get("status") == "error":
            # twice in a row: this brain can't do it. The Workshop itself is checked by self-test P; nothing else depends on it.
            record("warn", "Workshop: a brain builds a live 3D model", f"{who}: {str(d.get('message'))[:180]}")
        elif d.get("status") != "live":
            http("POST", f"/fable/world/{wid}/cancel", {}, timeout=20)
            record("warn", "Workshop: a brain builds a live 3D model", f"{who}: still building after {took:.0f}s ({len(parts)} parts so far); "
                   "a faster or larger brain in config.json workshop.brain will help")
        elif len(parts) >= 2:
            record("pass", "Workshop: a brain builds a live 3D model", f"{who}: {len(parts)} parts, first part {first:.1f}s, built in {took:.1f}s, "
                   f"{(d.get('stats') or {}).get('out', 0)} tokens" + ("" if said else " (no closing line)")
                   + (f", continued {d['stats'].get('continued')}x" if (d.get('stats') or {}).get('continued') else ""))
        else:
            record("warn", "Workshop: a brain builds a live 3D model", f"{who}: finished in {took:.1f}s with only {len(parts)} part(s): this brain "
                   "struggles with the workshop's format; name a stronger one in config.json workshop.brain (or say 'build it on Claude')")
        if wid:                                                       # it was only a test: it doesn't belong on anybody's shelf
            http("POST", f"/fable/world/{wid}/delete", {}, timeout=20)
    code, _, live, _, _ = http("GET", "/api/integrations", timeout=10)
    live = live if isinstance(live, dict) else {}
    tm = live.get("team") or {}
    if tm:
        record("pass" if tm.get("ready") and tm.get("web_search") else "warn", "Team: a boss, workers and web search",
               f"boss {tm.get('boss')}, workers {tm.get('worker')}, web search {'on' if tm.get('web_search') else 'OFF: set web.searxng_url (reports would say nothing was verified)'}")
    vd = live.get("video") or {}
    if vd.get("ready"):
        code, _, sm, _, secs = http("GET", "/video/smoke", timeout=1000)     # it ends itself when the film stops moving (studio.py)
        sm = sm if isinstance(sm, dict) else {}
        record("pass" if sm.get("ok") else "fail", "Studio: a 1.5 s test film through the real checker and renderer",
               f"check {sm.get('check_s')}s, render {sm.get('render_s')}s, {sm.get('duration')}s of video (HyperFrames {vd.get('hyperframes')}); "
               f"narration: {'the household voice' if vd.get('voice') else 'no speech server (films will be silent)'}"
               if sm.get("ok") else "; ".join(sm.get("problems") or [f"HTTP {code}"])[:220])
    elif vd:
        record("warn", "Studio: videos from one sentence", "not set up: " + "; ".join(vd.get("problems") or [])[:200])


def check_setup(cfg):
    """THE SETUP CHECKLIST (config_needs.py): every tool that still needs a key, a sign-in, a setting or an install.
    Setup is never a failure: missing items are a WARN with the exact next step."""
    import config_needs as N
    code, _, live, _, _ = http("GET", "/api/integrations", timeout=10)
    live = live if code == 200 and isinstance(live, dict) else {}
    items = [i for i in N.checklist(cfg, live) if i["state"] != "n/a"]
    todo = [i for i in items if i["state"] == "missing"]
    extra = [i for i in items if i["state"] == "off"]
    ready = [i for i in items if i["state"] == "ready"]
    keys_waiting = any(N.missing_fields(cfg, i) for i in todo + extra)
    record("warn" if todo else "pass", "Setup checklist",
           f"{len(todo)} to do, {len(extra)} optional not set up, {len(ready)} ready")
    seen = set()
    for label, group, mark in (("TO DO", todo, "33"), ("OPTIONAL", extra, "2"), ("READY", ready, "32")):
        for i in group:
            key = (label, i["tool"], i["kind"])
            if key in seen:
                continue
            seen.add(key)
            line = f"     {label:9} {i['kind']:10} {i['tool']}"
            if label != "READY":
                line += f"\n{'':26}-> {i['how']}"
            print(color(line, mark), flush=True)
    if keys_waiting:
        print(color("     Keys and settings can be typed in with:  sudo ./deploy/install.sh --keys   (--keys-all for the optional ones)", "2"), flush=True)


def check_public_name(cfg):
    """If config.json names the public URL host (e.g. jarvis.example.com), it must resolve ONLY inside the LAN."""
    name = (cfg.get("server") or {}).get("public_name")
    if not name:
        return
    import socket
    try:
        addrs = sorted({i[4][0] for i in socket.getaddrinfo(name, 443, proto=socket.IPPROTO_TCP)})
    except socket.gaierror as e:
        record("warn", f"{name} resolves inside the LAN", f"does not resolve from here: {e} (add it to the DNS server in your home)")
        return
    outside = [a for a in addrs if not languard.client_allowed(a)]
    if outside:
        loud_fail(f"{name} resolves ONLY inside the LAN", f"public DNS answer {outside}: Jarvis would be reachable from the internet")
    else:
        record("pass", f"{name} resolves only inside the LAN", ", ".join(addrs))
    try:
        family = bool((cfg.get("server") or {}).get("door_secret"))
        code, hdr, body, _, secs = http("GET", "/login" if family else "/", raw=True, timeout=10, base=f"https://{name}")
        ok = code == 200 and (b"/v8/guard.js" in body       # the main page
                              or (family and b" \xc2\xb7 sign in" in body))                         # or the family sign-in
        record("pass" if ok else "warn", f"https://{name}/ serves Jarvis (mic needs https)", f"HTTP {code}, {secs}s")
    except Exception as e:  # noqa: BLE001
        record("warn", f"https://{name}/ serves Jarvis (mic needs https)", f"{e}")


def check_app_files():
    """PDFs sent from the app need one small program (docs_text.py); everything else is read without it."""
    if shutil.which("pdftotext"):
        record("pass", "PDFs sent from the app can be read", "")
    else:
        record("warn", "PDFs sent from the app can be read", "pdftotext is missing: sudo apt install poppler-utils (Word and text files work without it)")


def check_self_update(cfg):
    """Updating by voice (update_link.py): off unless root switched it on, and then root's side has to be there."""
    try:
        import update_link
    except Exception as e:  # noqa: BLE001
        record("warn", "update by voice", f"update_link.py did not load ({e})")
        return
    if update_link.is_child(cfg):
        record("pass", "update by voice: not offered on a child's Jarvis", "")
    elif update_link.enabled(cfg):
        s = update_link.read_status()
        record("pass", "update by voice: on", f"\"Jarvis, update yourself\" asks root to pull and install; last: {s.get('kind')} -> {s.get('result') or s.get('stage')}")
    elif os.path.isfile(os.path.join(update_link.STATE_DIR, "status.json")):
        record("warn", "update by voice: on for the server, but this Jarvis has no request folder",
               "run the installer once more from the git clone (it makes update/ in each grown-up's Jarvis)")
    else:
        record("pass", "update by voice: off", "upgrades are ./deploy/update.sh; to switch it on: sudo ./deploy/install.sh --self-update")


def check_outside_door(cfg):
    """The outside door (access_link.py): closed unless config names your Cloudflare Access application, and then the
    setting has to be usable and, in family mode, has to have reached the front door (which is what checks tokens)."""
    import access_link
    srv = cfg.get("server") or {}
    block = srv.get("cloudflare_access")
    if not block:
        record("pass", "outside door: closed (home network only)", "no server.cloudflare_access in config.json")
        return
    probs = access_link.problems(block)
    if probs:
        loud_fail("outside door: cloudflare_access is usable", "; ".join(probs) + ": every request through Cloudflare is refused")
        return
    team, aud = access_link.settings(block)
    detail = f"{team}, application {aud[:8]}…: through Cloudflare only with your sign-in's signed token"
    if srv.get("door_secret"):
        try:
            with open(hub_names.FAMILY_JSON, encoding="utf-8") as f:
                at_door = access_link.settings(json.load(f).get("cloudflare_access")) == (team, aud)
        except PermissionError:
            record("pass", "outside door: Cloudflare Access is set", detail + " (run preflight with sudo to check the front door has it)")
            return
        except (OSError, ValueError) as e:
            record("warn", "outside door: the front door has the setting", f"family.json not readable: {e}")
            return
        if not at_door:
            record("warn", "outside door: the front door has the setting",
                   "config.json has cloudflare_access but the front door does not: run sudo ./deploy/install.sh")
            return
    record("pass", "outside door: Cloudflare Access is set", detail)


def check_outside_token(cfg):
    """The away-from-home key the Jarvis app collects (app_link.py): optional; when set it has to look like a service
    token, and it is of no use while the outside door is closed."""
    import access_link
    import app_link
    if not ((cfg.get("app") or {}).get("outside_token")):
        return
    probs = app_link.outside_token_problems(cfg)
    if probs:
        record("warn", "the app's away-from-home key is usable", "; ".join(probs) + ": run sudo ./deploy/install.sh --outside-token")
    elif not access_link.settings((cfg.get("server") or {}).get("cloudflare_access")) and not (cfg.get("server") or {}).get("door_secret"):
        record("warn", "the app's away-from-home key: set, but the outside door is closed", "sudo ./deploy/install.sh --outside")
    else:
        record("pass", "the app's away-from-home key: set", "signed-in phones collect it on the home network (never through Cloudflare)")


def main():
    name_link.terminal(os.path.join(ROOT, "config.json"))      # its lines use the household's name for its assistant
    PACE[0] = machine_pace()
    try:
        ver = open(os.path.join(ROOT, "VERSION"), encoding="utf-8").read().strip()
    except OSError:
        ver = "dev"
    print(f"Jarvis {ver} preflight  {time.strftime('%Y-%m-%d %H:%M:%S')}  against {H}")
    print("this machine is slower than most: the time limits are " + f"{PACE[0]:.1f} times as long\n" if PACE[0] >= 1.2 else "")
    import server  # only for load_config(): the same validation Jarvis itself uses
    cfg = server.load_config()
    try:                     # "api_key": "same-as:claude" (the fable brain shares Claude's key)
        import guide_link
        guide_link.share_keys(cfg)
    except Exception:  # noqa: BLE001
        pass
    if not check_server():
        # Whatever is answering here is not a healthy Jarvis. The security checks still run, because a broken or
        # wrong server is exactly when a leak would happen.
        print("\nThe viewer is not being served correctly; running the security checks only.")
        try:
            check_config_hidden()
        except Exception as e:  # noqa: BLE001  (unreachable host: nothing can leak from it)
            record("warn", "config.json is not reachable from the browser", f"could not probe: {e}")
        check_no_keys(cfg)
        return finish()
    n = check_graph()
    check_brains(cfg)
    ready = not no_brain_yet(cfg)
    if ready:
        check_chat(cfg)
    voices = check_voice(cfg)
    check_loop(cfg, voices)
    if ready:
        check_remember(n)
    check_served_match()
    check_config_hidden()
    check_page()
    check_v81_page()
    check_no_keys(cfg)
    check_no_cdn()
    check_public_name(cfg)
    check_outside_door(cfg)
    check_outside_token(cfg)
    check_app_files()
    check_self_update(cfg)
    check_family(cfg)
    check_senses(cfg, ready)
    check_tools(cfg)
    check_makers(cfg)
    check_setup(cfg)
    check_database(cfg)
    check_self_tests()
    check_web_guard()
    search_ok = check_web(cfg)
    if ready:
        check_drill(drill_mode(cfg))
    if ready and search_ok:
        check_drill("web")
    return finish()


def finish():
    f = lambda x: "n/a" if x is None else f"{x:.2f} s"  # noqa: E731
    total = sum(v for v in LAT.values() if v is not None)
    p = sum(1 for r in RESULTS if r[0] == "pass")
    fl = sum(1 for r in RESULTS if r[0] == "fail")
    w = sum(1 for r in RESULTS if r[0] == "warn")
    print()
    print(f"LATENCY BUDGET: hear {f(LAT['hear'])}, think {f(LAT['think'])}, speak {f(LAT['speak'])}, total {total:.2f} s")
    print(f"{p} pass, {fl} fail, {w} warn")
    save_result(p, fl, w)
    return 1 if fl else 0


def save_result(p, fl, w):
    """logs/preflight-last.json: the counts and the titles that failed. The updater (deploy/self_update.py) compares the
    one from before an update with the one after, and puts the old version back when something NEW fails."""
    try:
        os.makedirs(os.path.join(ROOT, "logs"), exist_ok=True)
        fp = os.path.join(ROOT, "logs", "preflight-last.json")
        with open(fp + ".tmp", "w", encoding="utf-8") as f:
            try:
                version = open(os.path.join(ROOT, "VERSION"), encoding="utf-8").read().strip()[:20]
            except OSError:
                version = "?"
            json.dump({"at": round(time.time(), 1), "version": version, "pass": p, "fail": fl, "warn": w,
                       "failed": [r[1] for r in RESULTS if r[0] == "fail"], "warned": [r[1] for r in RESULTS if r[0] == "warn"]}, f, indent=1)
        os.replace(fp + ".tmp", fp)
    except OSError:
        pass


if __name__ == "__main__":
    sys.exit(main())
