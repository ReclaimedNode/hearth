#!/usr/bin/env python3
"""Missions: V8.1's mission bay (missions.py) on sir's own models. V8.1 ran every worker as `claude -p` (Claude Code
plus an Anthropic key); here the workers are OpenCode (open source, npm opencode-ai) driving the household's
LAN brain, or the LAN brain directly where no hands are needed.

  fleet     SCOUT + FORGE + SAGE on one brief: three brain calls in parallel (no OpenCode needed); the report is
            written by Python to data/missions/<id>/FLEET.md and filed into the galaxy under notes/missions/.
  buildapp  a single-file web app. With OpenCode: a worker that may only edit files in its own folder. Without:
            the brain writes index.html in one answer.
  build     the general Builder: a multi-file static web app (OpenCode only), smoke-tested in a hidden Chrome
            by the teardown bay when it is installed, one repair pass if the page throws errors.
  rea       "reverse engineer <website>": handed to the teardown bay (teardown_link.py).
  video     THE STUDIO: "make me a 20 second ad for my bakery": script, narration, an editor worker, the checker
            and a real render (video_link.py + studio.py). Needs HyperFrames (install.sh --with-studio).

Sandbox: each worker runs with cwd data/missions/<id>/ (data/ is never served), an opencode.json written there
that allows edits only for the build kinds, denies bash and anything outside the folder (external_directory),
and points OpenCode at the LAN brain. Built apps are served at /mission_app/<id>/... with a sandboxing CSP.
Config: "missions": {"brain": "network", "opencode_bin": "opencode", "timeout_s": 1500, "context": 32768}.
"""
import html
import json
import os
import re
import shutil
import subprocess
import threading
import time
import traceback
import urllib.parse
import uuid

import languard
import sealed
import standby
import tools
import wordcut

ROOT = os.path.dirname(os.path.abspath(__file__))
MISSIONS_DIR = os.path.join(tools.DATA, "missions")
NOTE_DIR = "missions"                       # sub-folder of the notes folder for fleet reports
CTX = {"cfg": None, "port": 4700}
LOCK = threading.Lock()
MISSIONS = {}
MAX_EVENTS = 600
ANSI_RE = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")
STAGE_RE = re.compile(r"\bSTAGE:\s*(SCAFFOLD|CODE|TEST|LAUNCH|ROUTE|INSPECT|WRITE|SCRIPT|CHECK|RENDER)\b", re.I)

KINDS = {"fleet": ("⚔️", "THE FLEET"), "buildapp": ("🛠️", "BUILD-ME-AN-APP"), "build": ("🏗️", "BUILD"),
         "rea": ("🔬", "REVERSE ENGINEER"), "video": ("🎬", "THE STUDIO")}

FLEET_CREW = (
    ("SCOUT", "You are SCOUT, the reconnaissance agent of sir's personal AI fleet. Mission brief: \"{brief}\". Research it "
              "from your own knowledge. FINAL ANSWER = a tight markdown recon memo: the landscape, hard facts and numbers you "
              "are sure of, opportunities, risks. Mark anything uncertain as uncertain. No preamble, no questions back."),
    ("FORGE", "You are FORGE, the maker agent of sir's personal AI fleet. Mission brief: \"{brief}\". Draft the actual "
              "deliverable (a plan, script, page copy, outline, whatever the brief calls for) as polished markdown. Your answer "
              "IS the artifact, so make it complete and ready to use. No preamble."),
    ("SAGE", "You are SAGE, the strategist of sir's personal AI fleet. Mission brief: \"{brief}\". Stress-test the idea like a "
             "sharp, honest advisor: the strongest objections, what most people get wrong, the risks worth respecting; then "
             "close with the 5 highest-leverage NEXT ACTIONS as a numbered list. Markdown, no preamble."),
)

BUILDAPP_PROMPT = (
    "You are FORGE, sir's app-builder. Print the line 'STAGE: SCAFFOLD' first. Build a COMPLETE, working single-file web "
    "app for this brief: \"{brief}\". Rules: exactly ONE file, index.html in the CURRENT directory, with all CSS and JS "
    "inline. No CDNs, no external requests, no other files. Style: a dark sci-fi HUD (near-black background, cyan "
    "#5ee7ff accents, monospace type, glass panels, subtle glow). Genuinely functional, not a mockup. Print 'STAGE: CODE' "
    "before writing the file, 'STAGE: TEST' while re-checking markup and logic, 'STAGE: LAUNCH' when it is final. "
    "FINAL MESSAGE: one short line describing what you built.")

ONESHOT_PROMPT = (
    "Build a COMPLETE, working single-file web app for this brief: \"{brief}\". Exactly one HTML document with all CSS "
    "and JS inline; no CDNs, no external requests. Style: a dark sci-fi HUD (near-black background, cyan #5ee7ff "
    "accents, monospace type, glass panels). Genuinely functional. Reply with ONE line describing it, then the whole "
    "file in a single ```html fenced block and nothing after it.")

BUILD_PROMPT = (
    "You are the BUILDER on sir's personal AI staff (Jarvis). Print 'STAGE: SCAFFOLD' first. Build this, complete and "
    "working, in the CURRENT directory: \"{brief}\".\n"
    "Form: a static web app; index.html is the entry; add css/js/asset files freely (no build step, no npm, no server "
    "code). {libraries}"
    "If an import could fail, catch it and degrade gracefully rather than leave a blank page. Fonts: system fonts. Images "
    "and 3D: generate procedurally (canvas, SVG, Three.js geometry, shaders); no hotlinked images.\n"
    "Quality: genuinely functional, keyboard-friendly, works at 1440x900 and on a phone, keeps user data in localStorage "
    "where that makes sense, has its own name and a <title>.\n{blueprint}"
    "Originality: your own original work. Never copy code, text, images, fonts, logos or brand names from any analysed "
    "site; reuse techniques and structure only.\n"
    "Print 'STAGE: CODE' before writing files, 'STAGE: TEST' while you re-read every file for missing references, wrong "
    "paths and syntax slips, and 'STAGE: LAUNCH' when it is final. FINAL MESSAGE: one line, its name and what it does. "
    "Never ask questions back.")
BLUEPRINT = ("Blueprint: sir's own teardown of {source} (note '{label}'). Build an ORIGINAL work that uses the same "
             "techniques with a different theme, content and visuals:\n{text}\n\n")
# Built apps stay on this server unless sir switches CDNs on (config.json "missions": {"allow_cdn": true}): audit 2026-10-30.
LIBS_LOCAL = ("No external requests of any kind: no CDN, no web fonts, no hotlinked files, no fetch() to other hosts. Write "
              "every library you need yourself, inline or as a local file in this folder (the page's CSP blocks every other "
              "host). ")
LIBS_CDN = ("Never add analytics, tracking pixels, telemetry, error reporting services or ads (an app containing them is "
            "refused when it opens). Libraries only inline or from pinned CDN URLs with exact versions (cdnjs.cloudflare.com, "
            "cdn.jsdelivr.net/npm/<pkg>@<version>, unpkg.com/<pkg>@<version>), never a bare or 'latest' version. Verified URLs: "
            "https://cdn.jsdelivr.net/npm/three@0.165.0/build/three.module.js (addons under "
            "https://cdn.jsdelivr.net/npm/three@0.165.0/examples/jsm/), https://cdnjs.cloudflare.com/ajax/libs/gsap/3.12.5/gsap.min.js. ")
FIX_PROMPT = ("You built a web app in the CURRENT directory (entry index.html). Loading it in a browser produced these "
              "errors:\n{errors}\nFix them by editing the files here; keep everything else, {fixlibs}. "
              "Print 'STAGE: TEST' while re-checking and 'STAGE: LAUNCH' when done. FINAL MESSAGE: one line on what you fixed.")


# ---------------------------------------------------------------- config + helpers
def _mc(cfg=None):
    return (cfg or CTX["cfg"] or {}).get("missions") or {}


def _brain(cfg=None):
    cfg = cfg or CTX["cfg"] or {}
    name = _mc(cfg).get("brain") or (cfg.get("bays") or {}).get("brain") or cfg.get("boot_brain")
    return name, (cfg.get("brains") or {}).get(name) or {}


def opencode_bin(cfg=None):
    b = _mc(cfg).get("opencode_bin") or "opencode"
    if os.path.isabs(os.path.expanduser(b)):
        b = os.path.expanduser(b)
        return b if os.path.isfile(b) and os.access(b, os.X_OK) else None
    found = shutil.which(b)
    if found:
        return found
    for c in ("~/.opencode/bin/opencode", "~/.local/bin/opencode", "/opt/homebrew/bin/opencode", "/usr/local/bin/opencode"):
        c = os.path.expanduser(c)
        if os.path.isfile(c) and os.access(c, os.X_OK):
            return c
    return None


def _call_model(messages, system="", max_tokens=1500):
    import bay_adapter
    cfg = CTX["cfg"] or {}
    name, b = _brain(cfg)
    msgs = ([{"role": "system", "content": system}] if system else []) + list(messages)
    try:
        text, _, _ = bay_adapter.srv().brain_call(b, msgs, max_tokens, reason=f"brain {name}: mission")
        return text, None
    except Exception as e:  # noqa: BLE001
        return None, str(e)[:200]


def _td():
    try:
        import teardown_link
        return teardown_link
    except Exception:  # noqa: BLE001
        return None


def get(mid):
    with LOCK:
        return MISSIONS.get(str(mid or ""))


def mdir(mid):
    d = os.path.join(MISSIONS_DIR, mid)
    os.makedirs(d, exist_ok=True)
    return d


def emit(mid, agent, kind, label):
    ev = {"ts": int(time.time()), "agent": str(agent)[:12], "kind": kind, "label": str(label)[:160]}
    with LOCK:
        m = MISSIONS.get(mid)
        if m is not None and len(m["events"]) < MAX_EVENTS:
            m["events"].append(ev)


def card(title, body=""):
    try:
        import bay_adapter
        bay_adapter.raise_card("notify", title, body, source="mission")
    except Exception:  # noqa: BLE001
        pass


def finish(mid, result, summary=""):
    m = get(mid)
    if not m:
        return
    with LOCK:
        if m["status"] == "cancelled":         # sir stopped it: a worker finishing late doesn't undo that
            return
        m["result"], m["status"] = result, "done"
    emit(mid, "JARVIS", "done", "mission complete")
    card(f"{m['icon']} {m['title']}: done", summary)


def fail(mid, note):
    m = get(mid)
    if not m:
        return
    with LOCK:
        if m["status"] == "cancelled":
            return
        m["status"], m["error"] = "error", str(note)[:200]
    emit(mid, "JARVIS", "error", str(note)[:160])
    card(f"{m['icon']} {m['title']}: stopped", str(note)[:200])


# ---------------------------------------------------------------- the OpenCode worker
def opencode_config(cfg, hands):
    """opencode.json for one worker: the LAN brain as an OpenAI-compatible provider, edits only when this kind needs
    hands, no shell, nothing outside the worker's folder."""
    _name, b = standby.pick(cfg, _brain(cfg)[0])                 # the one that is there now
    model = b.get("model") or "model"
    key = b.get("api_key") if b.get("api_key") and not str(b.get("api_key")).startswith("PUT-") else "none"
    ctx_len = int(b.get("context") or _mc(cfg).get("context") or 32768)          # 2.4.7: what the brain itself says comes first
    longest = min(int(b.get("max_output") or 8192), max(1024, ctx_len // 2))
    # 2.4.7: the brain's own extra settings (thinking off, mostly) go along, as everywhere else. OpenCode has its own names for two of them.
    extra = {{"reasoning_effort": "reasoningEffort", "verbosity": "textVerbosity"}.get(k, k): v for k, v in (b.get("extra_body") or {}).items()}
    return {
        "$schema": "https://opencode.ai/config.json",
        "model": "jarvis/" + model,
        "provider": {"jarvis": {"npm": "@ai-sdk/openai-compatible", "name": "Jarvis household brain",
                                "options": {"baseURL": b.get("base_url", "").rstrip("/"), "apiKey": key},
                                "models": {model: {"name": model, "tool_call": True,
                                                   "limit": {"context": ctx_len, "output": longest},
                                                   **({"options": extra} if extra else {})}}}},
        "permission": {"edit": "allow" if hands else "deny", "bash": "deny", "webfetch": "deny", "websearch": "deny",
                       "external_directory": "deny"},
        # audit 2026-10-30, so the worker talks to nobody but the household brain:
        "enabled_providers": ["jarvis"],           # no other provider loads (OpenCode's own hosted models included)
        "small_model": "jarvis/" + model,          # titles and summaries on the same LAN brain, never a "cheaper" cloud one
        "autoupdate": False,                       # no update check
        "share": "disabled",                       # sessions are never uploaded to a share link
        "plugin": [],                              # no npm plugins
        "lsp": False, "formatter": False,          # no language servers or formatters downloaded on demand
    }


def run_worker(mid, agent, prompt, cwd, timeout, hands=False, hook=None):
    """`opencode run -m jarvis/<model> "<prompt>"` in cwd, stdout streamed into the mission feed. (final_text, err)."""
    cfg = CTX["cfg"] or {}
    exe = opencode_bin(cfg)
    if not exe:
        emit(mid, agent, "error", "OpenCode is not installed")
        return None, "OpenCode is not installed on this machine (npm install -g opencode-ai)"
    os.makedirs(cwd, exist_ok=True)
    # OpenCode's project is the nearest git repository above its folder. Make the worker's own folder that
    # repository, so a Jarvis folder kept in git can never become the worker's project.
    if shutil.which("git") and not os.path.isdir(os.path.join(cwd, ".git")):
        subprocess.run(["git", "init", "-q"], cwd=cwd, capture_output=True, timeout=20)
    conf = opencode_config(cfg, hands)
    with open(os.path.join(cwd, "opencode.json"), "w", encoding="utf-8") as f:
        json.dump(conf, f, indent=1)
    args = [exe, "run", "-m", conf["model"], prompt]
    env = languard.child_env(base={k: v for k, v in os.environ.items() if not k.startswith("OPENCODE_")})
    env.setdefault("HOME", os.path.expanduser("~"))
    env["PWD"] = os.path.abspath(cwd)            # OpenCode goes by this one, not by the folder it is started in
    # OpenCode runs outside the LAN guard. Its documented switches (opencode.ai/docs/cli, environment variables) turn
    # off the update check, the models.dev catalog fetch, LSP downloads and the default (npm) plugins; the config above
    # does the rest. OPENCODE_DISABLE_SHARE is not a documented variable: kept as belt and braces, "share" is the real one.
    env.update({"OPENCODE_DISABLE_AUTOUPDATE": "1", "OPENCODE_DISABLE_MODELS_FETCH": "1", "OPENCODE_DISABLE_SHARE": "1",
                "OPENCODE_DISABLE_LSP_DOWNLOAD": "1", "OPENCODE_DISABLE_DEFAULT_PLUGINS": "1", "OPENCODE_DISABLE_CLAUDE_CODE": "1"})
    if not _mc(cfg).get("allow_runtime_downloads"):
        # A provider package OpenCode does not bundle would be fetched from npm at run time. Point its package
        # registry at a dead loopback port so that fails loudly instead of downloading silently. Sir can allow it with
        # "missions": {"allow_runtime_downloads": true}, or run `opencode` once by hand to fill its cache.
        env.update({"npm_config_registry": "http://127.0.0.1:9/", "BUN_CONFIG_REGISTRY": "http://127.0.0.1:9/",
                    "NPM_CONFIG_REGISTRY": "http://127.0.0.1:9/"})
    languard.note_spawn(exe, f"mission {mid}: OpenCode worker {agent}",
                        "the household brain at " + (_brain(cfg)[1].get("base_url") or "?") + " only (updates, catalog, "
                        "share, plugins, LSP and other providers switched off)")
    try:
        proc = subprocess.Popen(args, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                                text=True, env=env, start_new_session=(os.name != "nt"))
    except Exception as e:  # noqa: BLE001
        emit(mid, agent, "error", f"could not start OpenCode ({e.__class__.__name__})")
        return None, "spawn failed"
    with LOCK:
        m = MISSIONS.get(mid)
        if m is not None:
            m["procs"].append(proc)
    timed = [False]

    def kill():
        timed[0] = True
        try:
            proc.kill()
        except Exception:  # noqa: BLE001
            pass
    wd = threading.Timer(timeout, kill)
    wd.daemon = True
    wd.start()
    emit(mid, agent, "spawn", "online, sandboxed to its own folder")
    lines = []
    before = _snapshot(cwd)
    try:
        for raw in proc.stdout:
            line = ANSI_RE.sub("", raw).rstrip()
            if not line.strip():
                continue
            lines.append(line)
            for sm in STAGE_RE.finditer(line):
                emit(mid, agent, "stage", sm.group(1).upper())
            if not line.strip().startswith(("STAGE:", "```")):
                emit(mid, agent, "say", line.strip()[:110])
            now = _snapshot(cwd)
            for fname in sorted(set(now) - set(before)):
                emit(mid, agent, "write", "wrote " + fname)
                if hook:
                    try:
                        hook("write", fname)
                    except Exception:  # noqa: BLE001
                        pass
            before = now
    finally:
        wd.cancel()
        try:
            proc.wait(timeout=10)
        except Exception:  # noqa: BLE001
            kill()
    if timed[0]:
        emit(mid, agent, "error", f"timed out after {timeout}s")
        return None, "timeout"
    if proc.returncode != 0:
        tail = " ".join(lines[-3:])[:200] or f"exit {proc.returncode}"
        emit(mid, agent, "error", tail[:140])
        return None, tail
    emit(mid, agent, "done", "landed")
    return "\n".join(lines).strip(), None


def _snapshot(cwd):
    out = []
    for r, _d, fs in os.walk(cwd):
        for f in fs:
            if f != "opencode.json" and ".git" not in os.path.relpath(r, cwd).split(os.sep):
                out.append(os.path.relpath(os.path.join(r, f), cwd))
    return out


# ---------------------------------------------------------------- the missions
def run_fleet(mid):
    m = get(mid)
    outs, errs = {}, {}

    def work(name, prompt):
        emit(mid, name, "spawn", "thinking...")
        out, err = _call_model([{"role": "user", "content": prompt}], "", 1800)
        outs[name.lower()] = (out or "").strip()
        if err:
            errs[name] = err
            emit(mid, name, "error", err[:140])
        else:
            emit(mid, name, "done", "landed")
    parallel = _mc().get("parallel", True)
    threads = [threading.Thread(target=work, args=(n, p.format(brief=m["brief"].replace('"', "'"))), daemon=True) for n, p in FLEET_CREW]
    for t in threads:
        t.start()
        if not parallel:
            t.join(timeout=600)
    for t in threads:
        t.join(timeout=600)
    if not any(outs.values()):
        return fail(mid, "the whole fleet came back empty (" + "; ".join(errs.values())[:160] + ")")
    md = (f"# Fleet: {m['brief'][:80]}\n\n_{time.strftime('%Y-%m-%d %H:%M')}_\n\n"
          f"## SCOUT: recon\n\n{outs.get('scout') or '_(no report)_'}\n\n"
          f"## FORGE: the draft\n\n{outs.get('forge') or '_(no draft)_'}\n\n"
          f"## SAGE: critique and next actions\n\n{outs.get('sage') or '_(no critique)_'}\n")
    with open(os.path.join(mdir(mid), "FLEET.md"), "w", encoding="utf-8") as f:
        f.write(md)
    rel = _file_note(f"Fleet - {m['brief'][:60]}", md)
    finish(mid, {"sections": outs, "file": f"missions/{mid}/FLEET.md", "note": rel,
                 "summary": "The fleet has landed, sir; the report is in the galaxy."}, "The fleet has landed, sir.")


def _file_note(title, md):
    """Fleet reports become notes (notes/missions/), so they show up as stars and in answers."""
    try:
        import bay_adapter
        s = bay_adapter.srv()
        folder = os.path.join(s.notes_root(CTX["cfg"]), NOTE_DIR)
        os.makedirs(folder, exist_ok=True)
        name = wordcut.title(re.sub(r"[\\/:*?\"<>|#\[\]]", "", title)).strip() or "Fleet report"
        path, n = os.path.join(folder, name + ".md"), 2
        while os.path.exists(path):
            path, n = os.path.join(folder, f"{name} {n}.md"), n + 1
        with open(path, "w", encoding="utf-8") as f:
            f.write(md)
        s.rebuild_index()
        return os.path.relpath(path, s.notes_root(CTX["cfg"]))
    except Exception:  # noqa: BLE001
        traceback.print_exc()
        return None


def run_buildapp(mid):
    m = get(mid)
    app = os.path.join(mdir(mid), "app")
    os.makedirs(app, exist_ok=True)
    idx = os.path.join(app, "index.html")
    if opencode_bin():
        out, err = run_worker(mid, "FORGE", BUILDAPP_PROMPT.format(brief=m["brief"].replace('"', "'")), app,
                              int(_mc().get("timeout_s") or 1500), hands=True)
    else:
        emit(mid, "FORGE", "spawn", "writing it in one go (OpenCode is not installed)")
        text, err = _call_model([{"role": "user", "content": ONESHOT_PROMPT.format(brief=m["brief"].replace('"', "'"))}], "", 8000)
        out = None
        if text:
            mm = re.search(r"```html\s*\n(.*?)```", text, re.S | re.I) or re.search(r"(<!doctype html.*</html>)", text, re.S | re.I)
            if mm:
                with open(idx, "w", encoding="utf-8") as f:
                    f.write(mm.group(1))
                out = (text.split("```", 1)[0].strip().splitlines() or [""])[0]
                emit(mid, "FORGE", "write", "wrote index.html")
    if not os.path.isfile(idx):
        return fail(mid, err or "no index.html was produced, sir")
    url = f"/mission_app/{mid}/index.html"
    _save_build(mid, m, url, (out or m["brief"]).strip().splitlines()[-1][:160] if (out or "").strip() else m["brief"][:160], None)
    finish(mid, {"url": url, "note": (out or "")[:200], "summary": "Your app is built and ready, sir."}, "Your app is built, sir.")


def run_build(mid):
    m = get(mid)
    opts = m.get("opts") or {}
    if not opencode_bin():
        return fail(mid, "the Builder needs OpenCode on this machine (npm install -g opencode-ai); a single-file app works without it")
    app = os.path.join(mdir(mid), "app")
    os.makedirs(app, exist_ok=True)
    blueprint = ""
    td = _td()
    if opts.get("from_teardown") and td:
        try:
            hint = opts.get("note") or None
            rel = (td.pick_note(hint) if hint and hasattr(td, "pick_note") else None) if hint and not str(hint).endswith(".md") else hint
            bp = td.rebuild_brief(rel)
        except Exception:  # noqa: BLE001
            bp = None
        if bp and bp.get("text"):
            blueprint = BLUEPRINT.format(source=bp["source"][:120], label=bp["label"], text=bp["text"])
            m["source"] = bp["label"] + " " + bp["source"]
            emit(mid, "JARVIS", "read", "blueprint: " + bp["label"][:70])
    libraries = LIBS_CDN if allow_cdn() else LIBS_LOCAL
    out, err = run_worker(mid, "BUILDER", BUILD_PROMPT.format(brief=m["brief"].replace('"', "'"), blueprint=blueprint,
                                                              libraries=libraries), app,
                          int(_mc().get("timeout_s") or 1500), hands=True)
    if not os.path.isfile(os.path.join(app, "index.html")):
        return fail(mid, err or "no index.html was produced, sir")
    url = f"/mission_app/{mid}/index.html"
    full = f"http://127.0.0.1:{CTX['port']}{url}"
    test = {"errors": [], "ok": None}
    if td and hasattr(td, "smoke_test"):
        emit(mid, "JARVIS", "stage", "TEST")
        r = td.smoke_test(full, os.path.join(mdir(mid), "smoke.png"))
        if r and not r.get("ok") and r.get("errors") and not r["errors"][0].startswith(("test browser", "the page never")):
            emit(mid, "JARVIS", "error", "%d error(s), sending it back to the builder" % len(r["errors"]))
            run_worker(mid, "BUILDER", FIX_PROMPT.format(errors="\n".join("- " + e for e in r["errors"][:12]),
                                                                fixlibs="pinned CDN versions only" if allow_cdn() else "and still no external requests"), app, 420, hands=True)
            r = td.smoke_test(full, os.path.join(mdir(mid), "smoke.png"))
        if r:
            test.update(errors=r.get("errors") or [], ok=r.get("ok"))
    what = (out or m["brief"]).strip().splitlines()[-1][:160] if (out or "").strip() else m["brief"][:160]
    _save_build(mid, m, url, what, test)
    verdict = "tested clean" if test["ok"] else (f"{len(test['errors'])} error(s) remain" if test["ok"] is not None else "not tested")
    finish(mid, {"url": url, "note": what, "test": test, "summary": f"It's built, sir ({verdict})."}, f"Built: {what} ({verdict}).")


def _save_build(mid, m, url, note, test):
    try:
        with open(os.path.join(mdir(mid), "build.json"), "w", encoding="utf-8") as f:
            json.dump({"id": mid, "brief": m["brief"], "note": note, "url": url, "ok": (test or {}).get("ok"),
                       "errors": (test or {}).get("errors") or [], "ts": int(time.time()), "source": m.get("source") or ""}, f)
    except OSError:
        pass


def run_rea(mid):
    m = get(mid)
    td = _td()
    if not td:
        return fail(mid, "the teardown bay is not loaded")
    target, _, question = (x.strip() for x in m["brief"].partition("|"))
    job, err = td.start_teardown(target, question, then_build=(m.get("opts") or {}).get("then_build"))
    if err:
        return fail(mid, err)
    emit(mid, "JARVIS", "read", "that's a website: opening it in a clean browser")
    finish(mid, {"web_job": job, "summary": job["ack"]}, job["ack"])


def run_video(mid):
    try:
        import video_link
    except Exception as e:  # noqa: BLE001
        return fail(mid, f"the studio isn't loaded ({e.__class__.__name__})")
    video_link.run(mid)


RUNNERS = {"fleet": run_fleet, "buildapp": run_buildapp, "build": run_build, "rea": run_rea, "video": run_video}


def start(kind, brief, opts=None):
    kind = str(kind or "").strip().lower()
    if kind not in KINDS:
        return None, "I don't know that mission, sir: " + ", ".join(sorted(KINDS)) + "."
    b = str(brief or "").strip()[:400]
    if not b:
        return None, "that mission needs a brief, sir."
    with LOCK:
        if sum(1 for x in MISSIONS.values() if x["status"] == "running") >= int(_mc().get("max_running") or 2):
            return None, "Two missions are already running, sir; let one land first."
    icon, name = KINDS[kind]
    mid = uuid.uuid4().hex[:10]
    m = {"id": mid, "kind": kind, "title": name + " · " + (b[:48] + ("…" if len(b) > 48 else "")), "icon": icon, "brief": b,
         "status": "running", "events": [], "result": None, "error": None, "created": int(time.time()), "procs": [],
         "opts": dict(opts or {})}
    with LOCK:
        MISSIONS[mid] = m
        for old in [k for k, v in MISSIONS.items() if v["status"] != "running"][:-20]:
            MISSIONS.pop(old, None)

    def guarded():
        try:
            RUNNERS[kind](mid)
        except Exception as e:  # noqa: BLE001
            traceback.print_exc()
            fail(mid, f"mission crashed ({e.__class__.__name__}: {str(e)[:80]})")
    threading.Thread(target=guarded, daemon=True, name=f"mission {kind}").start()
    return m, None


def cancel(mid):
    m = get(mid)
    if not m:
        return None, "no such mission"
    for p in m["procs"]:
        try:
            p.kill()
        except Exception:  # noqa: BLE001
            pass
    with LOCK:
        if m["status"] == "running":
            m["status"] = "cancelled"
    return {"ok": True}, None


def builds():
    out = []
    try:
        for mid in os.listdir(MISSIONS_DIR):
            bj = os.path.join(MISSIONS_DIR, mid, "build.json")
            if os.path.isfile(bj) and os.path.isfile(os.path.join(MISSIONS_DIR, mid, "app", "index.html")):
                try:
                    out.append(dict(json.load(open(bj, encoding="utf-8")), id=mid))
                except ValueError:
                    pass
    except OSError:
        pass
    return sorted(out, key=lambda d: d.get("ts", 0), reverse=True)


# ---------------------------------------------------------------- tools for the brain
def _t_start(cfg, person, a):
    opts = {"open": bool(a.get("open"))}
    if a.get("from_teardown"):                       # "build me a site like the one you just took apart"
        opts.update(from_teardown=True, note=str(a.get("teardown") or "") or None)
        if str(a.get("kind") or "").lower() in ("buildapp", ""):
            a = dict(a, kind="build")
    m, err = start(a.get("kind"), a.get("brief"), opts)
    if err:
        raise tools.ToolError(err)
    say = {"fleet": "The fleet is underway, sir: SCOUT, FORGE and SAGE. I'll put the report in the galaxy.",
           "buildapp": "Building it now, sir; it will appear on your screen when it's ready.",
           "build": "The Builder is on it, sir; I'll test it before I show you.",
           "rea": "Taking it apart now, sir.",
           "video": "On it, sir. I'll write the script, speak it, have the picture drawn, check it and render it. A few minutes."}[m["kind"]]
    return {"ok": True, "say": say, "mission": m["id"], "watch": f"/mission_events?id={m['id']}"}


def _t_status(cfg, person, a):
    with LOCK:
        rows = [{"id": m["id"], "kind": m["kind"], "title": m["title"], "status": m["status"],
                 "last": (m["events"][-1]["label"] if m["events"] else ""), "url": (m.get("result") or {}).get("url"),
                 "error": m.get("error")} for m in sorted(MISSIONS.values(), key=lambda x: -x["created"])[:8]]
    return {"ok": True, "missions": rows, "builds": [{"id": b["id"], "what": b.get("note"), "url": b["url"]} for b in builds()[:5]],
            "opencode": bool(opencode_bin(cfg))}


def _t_cancel(cfg, person, a):
    mid = str(a.get("mission") or "")
    if not mid:
        with LOCK:
            running = [m["id"] for m in MISSIONS.values() if m["status"] == "running"]
        mid = running[-1] if running else ""
    r, err = cancel(mid)
    if err:
        raise tools.ToolError(err)
    return {"ok": True, "say": "Stood down, sir."}


tools.register("mission_start", "Start a mission that works in the background: 'fleet' (research + a draft + a critique of a brief), "
               "'buildapp' (a single-file web app), 'build' (a bigger multi-file web app, tested in a browser), "
               "'rea' (take a website apart: 'site|question'), 'video' (a finished short video from one sentence: an ad, a reel, an "
               "explainer of a note or a teardown, a recap of the week; say vertical, square or 'no narration' in the brief).",
               {"kind": {"type": "string", "enum": sorted(KINDS), "required": True},
                "brief": {"type": "string", "description": "what sir wants, in his words", "required": True},
                "from_teardown": {"type": "boolean", "description": "build from the blueprint of a website Jarvis took apart "
                                  "('build me one like it', 'rebuild that site')"},
                "teardown": {"type": "string", "description": "which teardown, if sir named one (the site's name)"}},
               "act", _t_start, group="missions",
               summary=lambda a: f"start a {a.get('kind')} mission: {a.get('brief')}")
tools.register("mission_status", "How the running missions are going and which apps have been built.", {}, "read", _t_status, group="missions")
tools.register("mission_cancel", "Stop a running mission (the newest if none is named).",
               {"mission": {"type": "string", "description": "the mission id"}}, "act", _t_cancel, group="missions",
               available=lambda cfg: any(m["status"] == "running" for m in MISSIONS.values()))
def _t_open(cfg, person, a):
    """'open the app you built', 'show me the last build', 'open the snake game'."""
    bs = builds()
    if not bs:
        raise tools.ToolError("nothing has been built yet")
    which = str(a.get("which") or "").lower().strip()
    pick = bs[0]
    if which and which not in ("last", "latest", "newest", "the last one", "it", "that"):
        words = [w for w in wordcut.words(which, fold=False) if wordcut.long_enough(w) and w not in ("the", "app", "one", "build", "built")]
        scored = sorted(bs, key=lambda b: -sum(w in (str(b.get("brief", "")) + " " + str(b.get("note", ""))).lower() for w in words))
        if words and not any(w in (str(scored[0].get("brief", "")) + " " + str(scored[0].get("note", ""))).lower() for w in words):
            raise tools.ToolError("no build matches that; the builds are: " + "; ".join(str(b.get("brief"))[:60] for b in bs[:5]))
        pick = scored[0] if words else bs[0]
    return {"ok": True, "say": "Here it is, sir.", "link": pick["url"], "link_label": "Open " + str(pick.get("brief") or "the app")[:40],
            "open": pick["url"], "build": pick["id"]}


tools.register("open_build", "Open an app Jarvis built ('open the app', 'show me what you built', 'open the snake game').",
               {"which": {"type": "string", "description": "words for which build; empty for the newest"}}, "read", _t_open, group="missions",
               available=lambda cfg: bool(builds()))
tools.group_words("missions", r"missions?|fleet|scout|forge|sage|build (?:me|us|an?|my|one|it)|builder|"
                              r"(?:make|create|code|write|whip up|put together|design|knock up|spin up) (?:me |us )?an? (?:[\w-]+ ){0,3}(?:app|website|site|page|game|tool|"
                              r"dashboard|tracker|timer|board|portfolio|calculator|planner|editor|clone)|"
                              r"i (?:need|want) an? (?:[\w-]+ ){0,3}(?:app|tracker|timer|board|site|tool|game)|recreate|"
                              r"(?:web ?)?app|stand down|what did you build|rebuild|one like (?:it|that)|"
                              r"open (?:the|that|my) (?:[\w-]+ ){0,3}(?:app|build|game|site|tracker|timer|board)|you built|show me (?:the|what you) (?:build|built)|last build")


# ---------------------------------------------------------------- module contract + routes
def boot(cfg):
    CTX["cfg"] = cfg
    CTX["port"] = int((cfg.get("server") or {}).get("port", 4700))
    os.makedirs(MISSIONS_DIR, exist_ok=True)
    print(f"  missions: {'OpenCode ' + opencode_bin(cfg) if opencode_bin(cfg) else 'OpenCode not installed (fleet and single-file apps still work)'}", flush=True)


def status(cfg):
    return {"opencode": bool(opencode_bin(cfg)), "brain": _brain(cfg)[0], "running": sum(1 for m in MISSIONS.values() if m["status"] == "running"),
            "builds": len(builds())}


CTYPE = {"html": "text/html; charset=utf-8", "js": "application/javascript", "mjs": "application/javascript", "css": "text/css",
         "json": "application/json", "svg": "image/svg+xml", "png": "image/png", "jpg": "image/jpeg", "jpeg": "image/jpeg",
         "webp": "image/webp", "gif": "image/gif", "ico": "image/x-icon", "txt": "text/plain; charset=utf-8",
         "glsl": "text/plain", "woff2": "font/woff2", "wav": "audio/wav", "mp3": "audio/mpeg"}
# A built app may load nothing but its own files (audit 2026-10-30). The CDN policy below is used only when sir sets
# "missions": {"allow_cdn": true} in config.json: then the browser showing the app fetches libraries from those CDNs.
APP_CSP_LOCAL = ("default-src 'self' data: blob:; script-src 'self' 'unsafe-inline' 'unsafe-eval' blob:; "
                 "style-src 'self' 'unsafe-inline'; font-src 'self' data:; img-src 'self' data: blob:; media-src 'self' data: blob:; "
                 "connect-src 'self'; frame-src 'self'; object-src 'none'; form-action 'none'; "
                 "sandbox allow-scripts allow-forms allow-modals allow-popups allow-downloads")
APP_CSP_CDN = ("default-src 'self' data: blob: https:; script-src 'self' 'unsafe-inline' 'unsafe-eval' blob: https:; "
               "style-src 'self' 'unsafe-inline' https:; font-src 'self' data: https:; img-src 'self' data: blob: https:; "
               "media-src 'self' data: blob: https:; connect-src 'self' https: wss:; frame-src 'self' https:; object-src 'none'; form-action 'none'; "
               "sandbox allow-scripts allow-forms allow-modals allow-popups allow-downloads")
# With "allow_cdn" on, a built app may load libraries and data from the internet (Sam's choice, 2026-10-30), but it stays
# SANDBOXED: an opaque origin with no allow-same-origin, so it can never read Jarvis's notes, settings or API, and so has
# no private data to send. And no tracking: an app whose files mention an analytics / tracking host is refused below.
TRACKERS = re.compile(r"google-analytics\.com|googletagmanager\.com|doubleclick\.net|googlesyndication\.com|connect\.facebook\.net|"
                      r"facebook\.com/tr|segment\.(?:io|com)|mixpanel\.com|hotjar\.(?:com|io)|clarity\.ms|sentry\.io|"
                      r"sentry-cdn\.com|posthog\.com|plausible\.io|amplitude\.com|fullstory\.com|js-agent\.newrelic\.com|"
                      r"browser-intake-datadoghq|cloudflareinsights\.com|statcounter\.com|quantserve\.com|scorecardresearch\.com|"
                      r"logrocket\.(?:com|io)|heap(?:analytics)?\.(?:com|io)|bugsnag\.com|tiktok\.com/i18n/pixel|snap\.licdn\.com", re.I)


def trackers_in(app_dir):
    """Analytics / tracking hosts named anywhere in a built app's text files (cached by modification time)."""
    found = set()
    for root, _, files in os.walk(app_dir):
        if ".git" in root or "node_modules" in root:
            continue
        for f in files:
            if f.rsplit(".", 1)[-1].lower() not in ("html", "htm", "js", "mjs", "css", "json", "svg"):
                continue
            try:
                with open(os.path.join(root, f), encoding="utf-8", errors="ignore") as fh:
                    found |= {m.group(0).lower() for m in TRACKERS.finditer(fh.read(4 * 1024 * 1024))}
            except OSError:
                pass
    return sorted(found)


_TRACKER_CACHE = {}


def allow_cdn(cfg=None):
    return _mc(cfg).get("allow_cdn") is True


def serve_app(handler, path):
    """/mission_app/<id>/<file>: a built app, sandboxed (an opaque origin, so it can't call Jarvis's own API)."""
    m = re.match(r"^/mission_app/([a-f0-9]{10})/(.*)$", urllib.parse.unquote(path.split("?")[0]))
    if not m:
        return False
    base = os.path.realpath(os.path.join(MISSIONS_DIR, m.group(1), "app"))
    full = os.path.realpath(os.path.join(base, m.group(2) or "index.html"))
    if (not full.startswith(base + os.sep) or not os.path.isfile(full) or os.path.basename(full) == "opencode.json"
            or ".git" in os.path.relpath(full, base).split(os.sep)):
        handler.send_error(404)
        return True
    if allow_cdn():                          # outside access on: refuse an app that carries tracking code
        key = (base, max((os.path.getmtime(os.path.join(r, f)) for r, _, fs in os.walk(base) for f in fs), default=0))
        bad = _TRACKER_CACHE.get(key)
        if bad is None:
            bad = _TRACKER_CACHE[key] = trackers_in(base)
        if bad:
            msg = ("<!doctype html><meta charset=utf-8><body style='background:#05070d;color:#e9fbff;font:15px system-ui;padding:32px'>"
                   "<h2>This app was stopped</h2><p>It contains analytics or tracking code that would report on whoever opens it: "
                   + ", ".join(html.escape(b) for b in bad) + ".</p><p>Ask Jarvis to rebuild it without tracking.</p>").encode()
            handler.send_response(451)
            handler.send_header("Content-Type", "text/html; charset=utf-8")
            handler.send_header("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'; sandbox")
            handler.send_header("Content-Length", str(len(msg)))
            import http.server
            http.server.BaseHTTPRequestHandler.end_headers(handler)
            handler.wfile.write(msg)
            return True
    data, ending = open(full, "rb").read(), full.rsplit(".", 1)[-1].lower()
    csp = APP_CSP_CDN if allow_cdn() else APP_CSP_LOCAL
    if ending == "html":                     # 2.5.0: no WebRTC, the one way out that no policy shuts
        data, csp = sealed.guarded(data), f"{csp}; {sealed.GUARDED}"
    elif ending == "svg":                    # a drawing opened by itself could run scripts too
        csp = "default-src 'none'; style-src 'unsafe-inline'; img-src data:; sandbox"
    handler.send_response(200)
    handler.send_header("Content-Type", CTYPE.get(ending, "application/octet-stream"))
    handler.send_header("Content-Length", str(len(data)))
    handler.send_header("Content-Security-Policy", csp)
    handler.send_header("X-Content-Type-Options", "nosniff")
    handler.send_header("Cache-Control", "no-cache")
    import http.server
    http.server.BaseHTTPRequestHandler.end_headers(handler)     # not the page's CSP: this app has its own, sandboxed one
    handler.wfile.write(data)
    return True


def handle(handler, method, raw_path, payload):
    path = raw_path.split("?")[0]
    if method == "GET" and path.startswith("/mission_app/"):
        return serve_app(handler, raw_path)
    if method == "GET" and path == "/mission_events":
        q = urllib.parse.parse_qs(urllib.parse.urlsplit(raw_path).query)
        m = get((q.get("id") or [""])[0])
        if not m:
            handler._json({"error": "unknown mission"}, 404)
            return True
        try:
            since = max(0, int((q.get("since") or ["0"])[0] or 0))
        except ValueError:
            since = 0
        with LOCK:                                 # copy under the lock, answer after (a slow page never stalls a mission)
            evs = list(m["events"][since:])
            out = {"events": evs, "next": since + len(evs), "status": m["status"], "result": m["result"],
                   "error": m.get("error"), "kind": m["kind"], "title": m["title"], "brief": m["brief"]}
        handler._json(out)
        return True
    if method == "GET" and path == "/mission_list":            # the Missions panel (read only)
        with LOCK:
            rows = [{"id": m["id"], "kind": m["kind"], "icon": m.get("icon"), "title": m["title"], "brief": m["brief"],
                     "status": m["status"], "created": m["created"], "events": len(m["events"]),
                     "last": (m["events"][-1]["label"] if m["events"] else ""), "url": (m.get("result") or {}).get("url"),
                     "note": (m.get("result") or {}).get("note"), "error": m.get("error")}
                    for m in sorted(MISSIONS.values(), key=lambda x: -x["created"])[:20]]
        handler._json({"missions": rows, "running": sum(1 for r in rows if r["status"] == "running"),
                       "kinds": [{"kind": k, "icon": v[0], "name": v[1]} for k, v in KINDS.items()],
                       "opencode": bool(opencode_bin()), "max_running": int(_mc().get("max_running") or 2)})
        return True
    if method == "GET" and path == "/mission_builds":
        handler._json({"builds": builds()[:20]})
        return True
    if method == "POST" and path == "/mission_start":
        off = tools.switched_off(CTX["cfg"] or {}, "missions", what=str((payload or {}).get("brief") or ""))     # a child's Jarvis: the page's own
        if off:                                                                         # buttons obey the same switch as the tool
            handler._json({"error": off}, 403)
            return True
        p = payload or {}
        m, err = start(p.get("kind"), p.get("brief"), {"from_teardown": True} if p.get("from_teardown") is True else None)    # "my own version of that"
        if err:
            handler._json({"error": err}, 400)
        else:
            handler._json({"id": m["id"], "title": m["title"], "kind": m["kind"], "icon": m["icon"]})
        return True
    if method == "POST" and path == "/mission_cancel":
        r, err = cancel(str((payload or {}).get("id") or ""))
        handler._json({"error": err}, 404) if err else handler._json(r)
        return True
    return False
