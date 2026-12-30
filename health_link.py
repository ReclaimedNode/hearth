#!/usr/bin/env python3
"""HEALTH (1.27.0): is every part of this hub working, on one page, and a notification when one stops. Standard library only.

    GET /api/health          {"checks": [{"id", "label", "state", "detail", "since"}], "at"}     ?fresh=1 checks again now
    GET /health              the same as a plain page (a hub without a family; a family has it on the Settings page, for masters)

state: ok | warn (works, but look at it) | fail (not working) | off (not set up: nothing wrong with that)

Looked at every 10 minutes by the hub's first Jarvis only (the household's parts are shared, so one copy is enough): the
brain, the voice and the ears, Home Assistant, web search, the database, notifications, disk space, the last backup, and the
date the phones' away-from-home key runs out. Nothing here opens a new outside connection: a cloud service is not tried
(that could cost money), and notifications are judged by how the last ones went.

Alerts go to the first person through the app: when something that worked has failed twice in a row, once, and again when it is back.
A warning (an expiry date coming up, no backup for days) is told once a week. Quiet from 22:00 to 7:00: what is still wrong
in the morning is told then. Off: "health": {"alerts": false} in config.json.
"""
import datetime
import html
import json
import os
import re
import shutil
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

import languard
import pushrelay
import standby
import tools

EVERY = 600
WEEK = 7 * 86400
BACKUP_STATUS = os.environ.get("HEARTH_BACKUP_STATUS") or "/var/lib/hearth-backup/status.json"
STATE_FILE = "health.json"
LAST = {"checks": [], "at": 0.0}
_LOCK = threading.Lock()
_STARTED = {"on": False}


def first_copy(cfg):
    """The one copy that looks after the household's parts: the first person's, or a hub without a family."""
    o = cfg.get("owner") or {}
    return not cfg.get("family") or bool(o.get("first")) or not o.get("name")


def _row(i, label, state, detail=""):
    return {"id": i, "label": label, "state": state, "detail": str(detail)[:300]}


def _answers(url, headers=None, timeout=6):
    """A server on the home network that says anything at all is there. -> (HTTP status or None, why not)."""
    req = urllib.request.Request(url, headers=headers or {})
    try:
        with languard.open_lan(req, timeout, reason="health: is it answering?") as r:
            return r.status, ""
    except urllib.error.HTTPError as e:
        return e.code, ""
    except languard.NotLocal as e:
        return None, str(e)[:160]
    except Exception as e:  # noqa: BLE001
        return None, str(getattr(e, "reason", None) or e)[:160]


def _on_lan(url):
    try:
        languard.check_url(url)
        return True
    except languard.NotLocal as e:
        return "cannot resolve" in str(e)


# ---------------------------------------------------------------------------------------------- the checks
def brain(cfg):
    name = cfg.get("boot_brain")
    b = (cfg.get("brains") or {}).get(name) or {}
    label = "Brain"
    url = str(b.get("base_url") or "").rstrip("/")
    if not url:
        return _row("brain", label, "fail", "no brain is set up (sudo ./deploy/setup.sh model)")
    title = str(b.get("label") or name)
    if b.get("api") == "anthropic" or b.get("where") == "cloud" or not _on_lan(url):
        key = str(b.get("api_key") or "")
        if key.startswith("PUT-"):
            return _row("brain", label, "fail", f"{title}: its key has not been typed in yet")
        return _row("brain", label, "ok", f"{title}: a cloud service, not tried here")
    head = {"Authorization": "Bearer " + str(b.get("api_key") or "none")}
    st, why = _answers(url + "/models", head)
    if st is None or st >= 500:
        other = next((o for o in standby.others(b) if not standby.off()), None)
        return _row("brain", label, "fail", (f"{title} is not answering: {why}" if st is None else f"{title} answers with an error ({st})") + (f". {standby.label(other[1])} stands in." if other else ". No other brain can step in."))
    if st in (401, 403):
        return _row("brain", label, "fail", f"{title} refused its key")
    return _row("brain", label, "ok", title)


def _profile(cfg, boot, part):
    return ((cfg.get("profiles") or {}).get(cfg.get(boot) or cfg.get("mode")) or {}).get(part) or {}


def _speech_server(cfg, i, label, boot, part, here):
    p = _profile(cfg, boot, part)
    url = str(p.get("url") or "")
    if str(p.get("kind") or p.get("backend") or "") in here:
        return _row(i, label, "ok", "on this machine")
    if not url or "PUT" in url.upper():
        return _row(i, label, "off", "the apps use the phone's own")
    u = urllib.parse.urlsplit(url)
    st, why = _answers(f"{u.scheme}://{u.netloc}/")
    if st is None or st >= 500:
        return _row(i, label, "fail", f"{u.netloc} is not answering{': ' + why if why else ''}; the phone's own is used meanwhile")
    return _row(i, label, "ok", u.netloc)


def voice(cfg):
    return _speech_server(cfg, "voice", "Voice", "boot_voice", "voice", ("macos-say", "kokoro-local"))


def ears(cfg):
    return _speech_server(cfg, "ears", "Listening", "boot_ears", "hearing", ("faster-whisper", "mlx-whisper", "auto"))


def house(cfg):
    ha = sys.modules.get("ha")
    if ha is None or not ha.ready(cfg):
        return _row("house", "Home Assistant", "off", "not connected")
    try:
        ha._api(cfg, "GET", "/", timeout=8)
        return _row("house", "Home Assistant", "ok")
    except Exception as e:  # noqa: BLE001
        return _row("house", "Home Assistant", "fail", str(e))


def search(cfg):
    u = str((cfg.get("web") or {}).get("searxng_url") or "").strip().rstrip("/")
    if not u:
        import weblook
        if (cfg.get("web") or {}).get("enabled", True) is not False and weblook.ready(cfg):
            if weblook.key(cfg) and weblook.REST["until"] > time.time():
                return _row("search", "Web search", "warn", weblook.REST["why"] + ": only Wikipedia for now")
            return _row("search", "Web search", "ok", "Firecrawl" if weblook.key(cfg) else "Wikipedia only")
    if not u or "//192.0.2." in u or "SEARXNG" in u.upper().split("//")[-1].split("/")[0] and "PUT" in u.upper():
        return _row("search", "Web search", "off", "not set up")
    st, why = _answers(u + "/")
    return _row("search", "Web search", "ok") if st is not None and st < 500 else _row("search", "Web search", "fail", f"SearXNG is not answering{': ' + why if why else ''}")


def database(cfg):
    st = sys.modules.get("store")
    if st is None or not st.enabled():
        return _row("database", "Database", "off", "files on this machine")
    s = st.status()
    if st.S.get("offline"):
        return _row("database", "Database", "fail", "not reachable; Jarvis keeps working from its own files and catches up later")
    if s.get("last_error"):
        return _row("database", "Database", "warn", s["last_error"])
    return _row("database", "Database", "ok")


def notifications(cfg):
    app = sys.modules.get("app_link")
    if app is None:
        return _row("push", "Notifications", "off")
    s = app.status(cfg)
    if s["problems"]:
        return _row("push", "Notifications", "warn", "; ".join(s["problems"]))
    if not s["push"]:
        return _row("push", "Notifications", "off", "not set up (sudo ./deploy/setup.sh app)")
    relay = pushrelay.standing(cfg)                       # 2.1.0: until when the push relay is on, when one is used
    if relay and pushrelay.words(relay)[0] == "warn":
        return _row("push", "Notifications", "warn", pushrelay.words(relay)[1])
    bad, good = app.STATE.get("failed_at") or 0, app.STATE.get("sent_at") or 0
    if bad > good and time.time() - bad < 2 * 86400:
        return _row("push", "Notifications", "warn", f"the last one did not go out: {app.STATE.get('last_error')}")
    n = s["devices"]
    return _row("push", "Notifications", "ok", f"{n} phone{'' if n == 1 else 's'} registered here" + ("; " + pushrelay.words(relay)[1] if relay else ""))


def disk(cfg):
    u = shutil.disk_usage(tools.DATA if os.path.isdir(tools.DATA) else "/")
    gb, pct = u.free / 1e9, 100 * u.free / max(1, u.total)
    words = f"{gb:.0f} GB free of {u.total / 1e9:.0f}" if gb >= 10 else f"{gb:.1f} GB free of {u.total / 1e9:.0f}"
    return _row("disk", "Disk space", "fail" if gb < 1 else "warn" if gb < 5 and pct < 15 else "ok", words)


def _ago(secs):
    d = int(secs // 86400)
    return "today" if d < 1 else "yesterday" if d == 1 else f"{d} days ago"


def backup(cfg, now=None):
    now = now or time.time()
    try:
        with open(BACKUP_STATUS, encoding="utf-8") as f:
            s = json.load(f)
    except (OSError, ValueError):
        s = {}
    how = "sudo ./deploy/setup.sh backup --nightly on"
    if s.get("error"):
        return _row("backup", "Backup", "fail", f"the last one failed: {s['error']}")
    if not s.get("at"):
        return _row("backup", "Backup", "off", f"the whole hub has never been backed up ({how})")
    words = f"last one {_ago(now - s['at'])}, {float(s.get('bytes') or 0) / 1e6:.0f} MB"
    if now - s["at"] > (2 if s.get("nightly") else 14) * 86400:
        return _row("backup", "Backup", "warn", words + ("" if s.get("nightly") else f"; nightly ones are off ({how})"))
    return _row("backup", "Backup", "ok", words + (", nightly" if s.get("nightly") else ""))


def expires(cfg):
    """The day the away-from-home key stops working, from config (Cloudflare doesn't tell a hub). -> date or None."""
    v = str((((cfg.get("app") or {}).get("outside_token") or {}) if isinstance((cfg.get("app") or {}).get("outside_token"), dict) else {}).get("expires") or "")
    try:
        return datetime.date.fromisoformat(v) if re.fullmatch(r"\d{4}-\d\d-\d\d", v) else None
    except ValueError:
        return None


def outside_key(cfg, today=None):
    app = sys.modules.get("app_link")
    label = "Away-from-home key"
    if app is None or not app.outside_token(cfg):
        return _row("outside_key", label, "off", "not set")
    day = expires(cfg)
    if day is None:
        return _row("outside_key", label, "ok", "its end date isn't known here: sudo ./deploy/setup.sh app --outside-token-expires YYYY-MM-DD")
    left = (day - (today or datetime.date.today())).days
    on = f"{day:%B} {day.day}, {day.year}"
    fix = "In Cloudflare: Zero Trust, Access, Service credentials, Refresh. Then --outside-token-expires with the new date."
    if left < 0:
        return _row("outside_key", label, "fail", f"ran out on {on}: no phone gets in from outside. {fix}")
    if left <= 30:
        return _row("outside_key", label, "warn", f"runs out on {on}; after that no phone gets in from outside. {fix}")
    return _row("outside_key", label, "ok", f"good until {on}")


def models(cfg):
    """2.5.0: is a brain that was checked still the same model, and does it hold what Hearth thinks it does."""
    exam = sys.modules.get("exam_link")
    if exam is None:
        return _row("models", "Models", "off", "not checked")
    said = [f"{b.get('label') or n}: {h}" for n, b in (cfg.get("brains") or {}).items() for h in exam.hints(n, b) if "uses only" not in h]
    return _row("models", "Models", "warn" if said else "ok", " ".join(said)[:400] or "as they were checked")


def outages(cfg):
    """2.5.0: brains that didn't answer the last time somebody asked them, and who answers instead. Nobody is asked for this: it says what this copy has met."""
    now = [d for d in standby.standing_in() if d["for"]]
    said = [f"{d['for']} hasn't answered since {time.strftime('%H:%M', time.localtime(d['since']))}" + (f"; {d['by']} answers instead." if d["by"] else ".") for d in now]
    return _row("standby", "Stepping in", "warn" if said else "ok", " ".join(said) or "every brain that was asked has answered")


SEEN_ONLY = ("standby",)                                   # on the page, but nobody is woken for it: "Brain" tells when the usual one is off


CHECKS = (brain, outages, models, voice, ears, house, search, database, notifications, outside_key, backup, disk)


def run(cfg):
    """Every check, side by side (one that hangs holds up none of the others). Never raises."""
    out = [None] * len(CHECKS)

    def one(i, fn):
        try:
            out[i] = fn(cfg)
        except Exception as e:  # noqa: BLE001
            out[i] = _row(fn.__name__, fn.__name__.replace("_", " ").capitalize(), "warn", f"could not be checked ({e.__class__.__name__})")
    ts = [threading.Thread(target=one, args=(i, fn), daemon=True) for i, fn in enumerate(CHECKS)]
    [t.start() for t in ts]
    end = time.time() + 15
    [t.join(max(0.1, end - time.time())) for t in ts]
    return [r or _row(fn.__name__, fn.__name__.replace("_", " ").capitalize(), "warn", "took too long to check") for r, fn in zip(out, CHECKS)]


# ---------------------------------------------------------------------------------------------- telling someone
def quiet(now=None):
    return not 7 <= time.localtime(now or time.time()).tm_hour < 22


def news(mem, checks, now, hush=False):
    """What to tell, from what was known (`mem`, changed in place) and what is so now. Told once per trouble."""
    say = []
    for c in checks:
        m = mem.setdefault(c["id"], {"state": None, "since": now, "fails": 0, "told": 0, "told_state": None, "worked": False})
        if c["state"] != m["state"]:
            m.update(state=c["state"], since=now)
        m["fails"] = m["fails"] + 1 if c["state"] == "fail" else 0
        m["worked"] = m.get("worked") or c["state"] in ("ok", "warn")      # something never set up right is for the page, not news
        c["since"] = m["since"]
        if hush or c["id"] in SEEN_ONLY:
            continue
        if c["state"] == "fail" and m["fails"] >= 2 and m["worked"] and m["told_state"] != "fail":
            say.append(f"{c['label']} has stopped working: {c['detail']}")
            m.update(told=now, told_state="fail")
        elif c["state"] == "warn" and (m["told_state"] != "warn" or now - m["told"] > WEEK) and now - m["since"] >= EVERY / 2:
            say.append(f"{c['label']}: {c['detail']}")
            m.update(told=now, told_state="warn")
        elif c["state"] in ("ok", "off") and m["told_state"]:
            if m["told_state"] == "fail" and c["state"] == "ok":
                say.append(f"{c['label']} is working again.")
            m.update(told=now, told_state=None)
    return say


def look(cfg, tell=False):
    checks, now = run(cfg), time.time()
    with _LOCK:
        mem = tools.load_json(STATE_FILE, {})
        mem = mem if isinstance(mem, dict) else {}
        # a check asked for from the page must not count as one of the "twice in a row"
        say = news(mem, checks, now, hush=quiet(now)) if tell else []
        if tell:
            tools.save_json(STATE_FILE, mem, private=True)
        else:
            for c in checks:
                m = mem.get(c["id"]) or {}
                c["since"] = m.get("since") if m.get("state") == c["state"] else now
        LAST.update(checks=checks, at=now)
    return checks, say


def person(cfg):
    return str((cfg.get("owner") or {}).get("name") or "") or next(iter(cfg.get("people") or []), None)


def boot(cfg):
    if _STARTED["on"] or not first_copy(cfg):
        return
    _STARTED["on"] = True

    def loop():
        time.sleep(90)                                     # everything else gets to start first
        while True:
            try:
                st, app = sys.modules.get("store"), sys.modules.get("app_link")
                if st is None or not st.enabled() or st.is_active():          # a standby copy stays silent
                    _, say = look(cfg, tell=True)
                    if say and app is not None and (cfg.get("health") or {}).get("alerts") is not False and person(cfg):
                        app.post(cfg, person(cfg), "\n".join(say), "Hub", source="health")
            except Exception as e:  # noqa: BLE001
                print(f"[health] {e.__class__.__name__}: {e}", flush=True)
            time.sleep(EVERY)
    threading.Thread(target=loop, daemon=True, name="health").start()


def status(cfg):
    return {"at": LAST["at"], "troubles": [c["id"] for c in LAST["checks"] if c["state"] in ("fail", "warn")]}


# ---------------------------------------------------------------------------------------------- "which brains are up" (1.29.0)
def one_brain(name, b):
    """One brain on the shelf: is its server answering, and does it list the model. A cloud brain is not tried."""
    title = str(b.get("label") or name)
    url = str(b.get("base_url") or "").rstrip("/")
    row = {"brain": name, "label": title, "model": str(b.get("model") or "")}
    if not url:
        return dict(row, state="off", detail="no address")
    if b.get("api") == "anthropic" or b.get("where") == "cloud" or not _on_lan(url):
        return dict(row, state="cloud", detail="a cloud service, not tried (that could cost money)")
    row["where"] = urllib.parse.urlsplit(url).netloc
    req = urllib.request.Request(url + "/models", headers={"Authorization": "Bearer " + str(b.get("api_key") or "none")})
    try:
        with languard.open_lan(req, 5, reason="health: which brains are up") as r:
            raw = r.read(400000)
    except urllib.error.HTTPError as e:
        if e.code in (401, 403):
            return dict(row, state="down", detail="its server refused the key")
        return dict(row, state="down" if e.code >= 500 else "up", detail=f"its server answered {e.code}")
    except languard.NotLocal as e:
        return dict(row, state="down", detail=str(e)[:120])
    except Exception as e:  # noqa: BLE001
        return dict(row, state="down", detail="not answering: " + str(getattr(e, "reason", None) or e)[:120])
    try:
        ids = [str(m.get("id")) for m in (json.loads(raw).get("data") or []) if isinstance(m, dict)]
    except (ValueError, AttributeError):
        ids = []
    if ids and row["model"] and row["model"] not in ids:
        # a router can answer to a name it does not list (a hidden alias, 1.28.1), so this is a note, not a failure
        return dict(row, state="up", detail="answering; its list does not show this model name")
    return dict(row, state="up", detail="answering")


def brains(cfg):
    """Every brain on this Jarvis's shelf, asked side by side. Never raises."""
    shelf = [(n, b) for n, b in (cfg.get("brains") or {}).items() if isinstance(b, dict)]
    out = [None] * len(shelf)

    def one(i, n, b):
        try:
            out[i] = one_brain(n, b)
        except Exception as e:  # noqa: BLE001
            out[i] = {"brain": n, "label": str(b.get("label") or n), "state": "unknown", "detail": f"could not be checked ({e.__class__.__name__})"}
    ts = [threading.Thread(target=one, args=(i, n, b), daemon=True) for i, (n, b) in enumerate(shelf)]
    [t.start() for t in ts]
    end = time.time() + 8
    [t.join(max(0.1, end - time.time())) for t in ts]
    rows = [r or {"brain": n, "label": str(b.get("label") or n), "state": "unknown", "detail": "took too long to answer"}
            for r, (n, b) in zip(out, shelf)]
    boot = cfg.get("boot_brain")
    for r in rows:
        if r["brain"] == boot:
            r["the_one_in_use_at_start"] = True
    return rows


def machines(cfg):
    """gpuwatch, when the hub has its address and a read token ("gpuwatch": {"url", "token"}): what each model machine
    is doing right now (GPU load, memory, temperature, the model loaded). Returned as gpuwatch gives it. None: not set up."""
    g = cfg.get("gpuwatch") or {}
    url, tok = str(g.get("url") or "").rstrip("/"), str(g.get("token") or "")
    if not url or not tok or tok.upper().startswith("PUT-"):
        return None
    req = urllib.request.Request(url + "/api/summary", headers={"Authorization": "Bearer " + tok, "Accept": "application/json"})
    try:
        with languard.open_lan(req, 6, reason="health: gpuwatch summary") as r:
            return {"ok": True, "summary": json.loads(r.read(300000))}
    except urllib.error.HTTPError as e:
        return {"ok": False, "error": "gpuwatch refused the token" if e.code in (401, 403) else f"gpuwatch answered {e.code}"}
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "error": "gpuwatch is not answering: " + str(getattr(e, "reason", None) or e)[:120]}


def _grown_up(cfg):
    return str((cfg.get("owner") or {}).get("role") or "").lower() != "child"


def brains_status(cfg, person, a):
    rows = brains(cfg)
    down = [r["label"] for r in rows if r["state"] in ("down", "unknown")]
    out = {"ok": True, "brains": rows, "up": sum(1 for r in rows if r["state"] == "up"), "down": down,
           "note": "A cloud brain is listed but was not tried. Name the ones that are down first, with why."}
    m = machines(cfg)
    if m is not None:                                  # gpuwatch's own summary, passed on as it is when it is small enough
        text = json.dumps(m.get("summary"), default=str) if m.get("ok") else ""
        out["machines"] = m["summary"] if m.get("ok") and len(text) <= 5000 else (m.get("error") or "gpuwatch's answer was too long to pass on")
    return out


def hub_health(cfg, person, a):
    checks = run(cfg)
    bad = [c for c in checks if c["state"] in ("fail", "warn")]
    return {"ok": True, "checks": [{"part": c["label"], "state": WORDS.get(c["state"], c["state"]), "detail": c["detail"]} for c in checks],
            "troubles": [c["label"] for c in bad],
            "note": "Say what is not working first, then what to look at. 'Not set up' is not a problem."}


tools.register("brains_status", "Which of Jarvis's brains (the AI models) are up right now: each one's server is asked whether it "
               "answers. With gpuwatch set up, also what each model machine is doing (GPU load, memory, temperature). THE tool for "
               "'which brains are up', 'is the main brain down', 'why are you slow', 'what models are running'.",
               {}, "read", brains_status, _grown_up, "health")
tools.register("hub_health", "Is every part of this hub working: the brain, voice, ears, Home Assistant, web search, the database, "
               "notifications, disk space, the last backup. THE tool for 'is everything working', 'what's broken', 'hub status'.",
               {}, "read", hub_health, _grown_up, "health")
tools.group_words("health", r"(?:which|what|are|is) (?:the |my |your |all )?(?:brains?|models?)|brains? (?:are |is )?(?:up|down|working|running)|"
                            r"models? (?:are |is )?(?:up|down|running|loaded)|is everything (?:working|ok|okay|up|running)|"
                            r"what(?:'s| is) (?:down|broken|not working)|hub (?:status|health)|health check|why are you (?:so )?slow|gpu")


# ---------------------------------------------------------------------------------------------- the page
WORDS = {"ok": "Working", "warn": "Look at this", "fail": "Not working", "off": "Not set up"}
COLOURS = {"ok": "#6ee7b7", "warn": "#fde68a", "fail": "#fca5a5", "off": "#8a96ad"}


def page(checks, at):
    rows = "".join(f"<tr><td style='padding:9px 14px 9px 0'>{html.escape(c['label'])}</td><td style='padding:9px 14px 9px 0;color:{COLOURS[c['state']]}'>"
                   f"{WORDS[c['state']]}</td><td style='padding:9px 0;color:#8a96ad'>{html.escape(c['detail'])}</td></tr>" for c in checks)
    return ("<!doctype html><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'><title>Hub health</title>"
            "<body style='background:#05070d;color:#e9fbff;font:16px system-ui;margin:0;padding:28px'><h2>Hub health</h2>"
            f"<table style='border-collapse:collapse;text-align:left'>{rows}</table>"
            f"<p style='color:#8a96ad'>Checked at {time.strftime('%H:%M', time.localtime(at))}. <a style='color:#5fe1ff' href='/health?fresh=1'>Check again</a> "
            "<a style='color:#5fe1ff;margin-left:14px' href='/'>Back</a></p></body>")


def handle(handler, method, path, payload):
    u = urllib.parse.urlsplit(path)
    route = u.path.rstrip("/")
    if route not in ("/api/health", "/health") or method != "GET":
        return False
    cfg = handler.server.cfg
    if not first_copy(cfg):
        handler.send_json(403, {"error": "the hub's health is on the Settings page, for masters"})
        return True
    if "fresh=1" in u.query or time.time() - LAST["at"] > 2 * EVERY or not LAST["checks"]:
        look(cfg)
    if route == "/health":
        handler.send_html(200, page(LAST["checks"], LAST["at"]))
    else:
        handler.send_json(200, {"checks": LAST["checks"], "at": LAST["at"]})
    return True
