#!/usr/bin/env python3
"""COMPAT: the addresses the main page (viewer/index.html and viewer/v8/) calls, answered by the parts of this hub.

The page and most of these addresses follow the design of brain-jarvis V8.1. Each address is a thin door in front of a function that is somewhere else,
with the answer in the shape the page reads. Nothing here talks to the internet. Every POST passes guard_client and guard_origin in server.py first.

  address                         answered by
  GET  /v8/graph-data.js          viewer/graph-data.js (build.py) in the galaxy's shape (brand, groups, g, p, s/t)
  GET  /api/brand                 the page's title
  POST /v8/chat                   server.ask (the page's /chat is renamed by v8/guard.js, because /chat is the plain door, used by the
                                  apps and scripts, with another answer shape)
  GET  /v8/api/voice, POST /voice the voice profiles of server.do_switch (the page's /api/voice is renamed too)
  GET  /api/model, POST /model    the brain shelf (server.describe / server.do_switch)
  /tasks /task /task_done /task_reminded   a small list in data/v8-tasks.json
  /api/inbox /inbox_add /inbox_ack /inbox_dismiss /inbox_act   bay_adapter.CARDS (cards)
  /api/proactive /proactive /proactive_ack /briefing /pulse /inbox   the morning briefing, through server.ask (tools)
  /recall /research /agent /agent_confirm /call /remember_me /edit   server.ask / server.remember
  (/api/lang /lang /xlate are lang_link.py's; /reflex/* is reflex_link.py's)
  /dnd /holo/diag /episode        small state, the activity log
  /focus/*                        the focus timer (focus_link.py), its numbers kept in data/v8-focus.json
  /teardown /teardown/dispatch    teardown_link.start_teardown (same readiness rules as /teardown/start)
  /hands_request /hands_go        (not on a Mac) the computer_takeover tool, through its confirm gate
  /os /find /type /clip /organize /rename_shots /guide /overlay
                                  the Mac controls (osctl_link) when this is a Mac; otherwise a plain "needs a Mac"
"""
import json
import os
import re
import sys
import threading
import time
import traceback
import urllib.parse

import bay_adapter
import faces_link
import focus_link
import hub_home
import name_link
import tools

ROOT = os.path.dirname(os.path.abspath(__file__))
VIEWER = os.path.join(ROOT, "viewer")
CTX = {"cfg": None}
LOCK = threading.Lock()
PALETTE = ["#7cc4ff", "#ff8fc8", "#9dffb0", "#ffd27a", "#c49bff", "#ff9e7a", "#7affea", "#f4ff7a", "#ff7a9c", "#a7b6ff"]
HOLO = []                        # the last 400 gesture events the page sent (in memory only; numbers and short labels)
HOLO_GATES, HOLO_TRACKER = [{}], [{}]
HOLO_KEYS = ("t", "ev", "kind", "pinch", "gate", "hand", "dist", "v", "n", "x", "y", "z", "ok", "why",
             "ratio", "gap", "pick", "card", "armed", "pair", "hold", "drift", "moved", "tap", "min", "to",
             "mode", "label", "on", "k", "rel")          # the second and third rows are V8.1's and V8.3's own (the stage's gestures)
HOLO_TRACKER_KEYS = ("fps", "det", "lat", "worker", "luma", "dark", "find", "keep", "coast", "coasted", "bridged", "cam", "room",
                     "frames", "withHand", "drops", "secs", "stage")


def _holo_val(v):
    return v if isinstance(v, (int, float, bool)) or v is None else str(v)[:48]


def cfg():
    return CTX["cfg"] or bay_adapter.STATE.get("cfg") or {}


def srv():
    return bay_adapter.srv()


def who(payload):
    p = (payload or {}).get("person")
    c = cfg()
    if not p:
        p = (c.get("bays") or {}).get("person") or ((c.get("people") or ["guest"])[0])
    return srv().clean_person(p)


def _load(name, default):
    return tools.load_json(name, default)


def _save(name, obj):
    os.makedirs(tools.DATA, exist_ok=True)
    tools.save_json(name, obj, private=True)


# ---------------------------------------------------------------- the graph in V8.1's shape
_GRAPH = {"mtime": None, "js": ""}


def graph_js():
    src = hub_home.graph()
    try:
        mt = os.path.getmtime(src)
    except OSError:
        mt = None
    title = brand()
    with LOCK:
        if _GRAPH["mtime"] == mt and _GRAPH.get("title") == title and _GRAPH["js"]:
            return _GRAPH["js"]
    g = {"nodes": [], "links": []}
    if mt is not None:
        t = open(src, encoding="utf-8").read()
        try:
            g = json.loads(t[t.index("{"):t.rindex("}") + 1])
        except ValueError:
            pass
    groups, order = {}, []
    for n in g.get("nodes", []):
        if n.get("group") not in order:
            order.append(n.get("group"))
    for i, name in enumerate(sorted(order, key=lambda x: str(x))):
        groups[name] = {"c": PALETTE[i % len(PALETTE)], "r": 6.5, "glow": 16,
                        "name": str(name or "notes").replace("-", " ").replace("_", " ").title(),
                        "pace": 220, "pause": 600, "major": True}
    nodes = [{"id": n.get("path") or str(n.get("id")), "label": n.get("label", ""), "g": n.get("group"),
              "p": n.get("excerpt", "")} for n in g.get("nodes", [])]
    links = [{"s": l.get("source"), "t": l.get("target")} for l in g.get("links", [])
             if isinstance(l.get("source"), int) and isinstance(l.get("target"), int)]
    out = {"brand": title, "groups": groups, "nodes": nodes, "links": links}
    js = "// Made by compat_link.py from viewer/graph-data.js (build.py). Do not edit.\nconst GRAPH = " + json.dumps(out) + ";\n"
    with LOCK:
        _GRAPH.update(mtime=mt, title=title, js=js)
    return js


def brand():
    """The title in the page's corner. "brand" in config.json wins; otherwise the assistant's name (2.0.4: the household's own),
    with whose it is in a family."""
    c = cfg()
    name = str(c.get("brand") or "").strip()
    if not name:
        owner = (c.get("owner") or {}).get("name") if c.get("family") else None
        name = f"{owner}'s {name_link.name(c)}" if owner else name_link.name(c)
    return {"name": name[:60].upper(), "logo": False}


# ---------------------------------------------------------------- chat
CITE_RE = re.compile(r"\s?\[(\d+)\]")


def keep_turn(person, payload, obj, code):
    """1.15.0: what sir asked on the page and what Jarvis answered go into his conversation (app_link), where the
    page's History panel and the Jarvis app read them. Only a turn the page marks "keep" (the question box, the mic):
    the page's own background questions, preflight and the drill use this door too. Never fails the turn."""
    if code != 200 or not payload.get("keep") or not isinstance(obj, dict) or obj.get("error"):
        return
    app = sys.modules.get("app_link")
    if app is None:
        return
    try:
        m = app.record_page(person, payload.get("question"), obj.get("answer"), brain=obj.get("model") or obj.get("brain"),
                            seconds=obj.get("seconds"), links=obj.get("links"), files=obj.get("files"))
        if m:
            obj["message"] = m["id"]
    except Exception:  # noqa: BLE001
        traceback.print_exc()


def chat_v8(cfg_, person, payload):
    """One /chat turn in V8.1's answer shape. V8.1's "nodes" means "this answer came from these notes" (the page
    flies there and offers to read it), so only the notes the answer cites go in it; the rest of our fields ride
    along for the add-ons (reflex verdict, links, files, the brain badge)."""
    s = srv()
    q = str(payload.get("question") or "").strip()[:1000]
    if not q:
        return {"error": "empty question"}, 400
    if payload.get("image"):                     # the share is live: every turn carries a fresh frame (V8.1 law)
        try:
            seen = s.see(cfg_, person, payload["image"], q, "eyes")
            ans = seen.get("answer") or ""
            if ans:
                return {"answer": ans, "nodes": [], "brain": seen.get("brain"), "seen": True}, 200
        except Exception:  # noqa: BLE001 - no vision brain: answer without the frame
            pass
    try:
        r = s.ask(cfg_, person, q)
    except Exception as e:  # noqa: BLE001
        return {"error": str(e)[:300]}, 502
    text = str(r.get("answer") or "")
    cited = [int(c) for c in CITE_RE.findall(text)]
    used = [i for i in dict.fromkeys(cited) if i in (r.get("retrieved") or [])]
    act = r.get("action") or {}
    if act.get("type") == "focus" and isinstance(act.get("node"), int):
        used = [act["node"]]
    out = {"answer": CITE_RE.sub("", text).strip() or "I lost my words for a moment there, sir — say that once more?",
           "nodes": used, "model": r.get("answered_by") or (r.get("state") or {}).get("brain_label") or r.get("brain"),
           "default": not r.get("answered_by") and (r.get("state") or {}).get("brain") == cfg_.get("boot_brain"),
           "sources": [x for x in (r.get("sources") or []) if isinstance(x, dict)],
           "links": r.get("links") or [], "files": r.get("files") or [], "tag": r.get("tag"),
           "confirm": bool(act.get("type") == "confirm"), "seconds": r.get("seconds"), "person": person}
    rx = r.get("reflex")
    if rx:
        out["reflex"] = rx
    if r.get("graph_version"):
        out["graph_version"] = r["graph_version"]
    return out, 200


def ask_text(person, text, facts=None):
    r = srv().ask(cfg(), person, text) if facts is None else srv().ask(cfg(), person, text, facts=facts)
    return CITE_RE.sub("", str(r.get("answer") or "")).strip(), r


# ---------------------------------------------------------------- tasks (the page's own little list)
def tasks_all():
    return _load("v8-tasks.json", [])


def tasks_open():
    return [t for t in tasks_all() if not t.get("done")]


def tasks_save(t):
    _save("v8-tasks.json", t[-200:])


# ---------------------------------------------------------------- inbox = bay_adapter.CARDS
def inbox_cards():
    out = []
    for c in bay_adapter.inbox_open():
        st = c.get("status") or "open"
        if st == "dismissed":
            continue
        out.append({"id": c["id"], "type": c.get("type") or ("approve" if c.get("action") else "notify"),
                    "title": c.get("title"), "body": c.get("body"), "priority": c.get("priority") or "normal",
                    "source": c.get("source"), "status": st, "speak": bool(c.get("speak")) and not c.get("spoken"),
                    "action": c.get("action"), "link": c.get("link"), "t": c.get("t")})
    return out


def card_by_id(cid):
    with bay_adapter.CARD_LOCK:
        return next((c for c in bay_adapter.CARDS if c["id"] == cid), None)


# the reply language (/api/lang, /lang, /xlate and the brain's system line) is lang_link.py's


# ---------------------------------------------------------------- the morning briefing
def proactive_status():
    p = _load("v8-proactive.json", {}) or {}
    p = {"enabled": bool(p.get("enabled")), "time": p.get("time") or "08:00", "last": p.get("last") or ""}
    now = time.localtime()
    today, cur = time.strftime("%Y-%m-%d", now), time.strftime("%H:%M", now)
    return dict(p, due=bool(p["enabled"] and p["last"] != today and cur >= p["time"]), now=cur)


BRIEF = ("Give me my morning briefing, sir's style: today's calendar, any email that matters, the reminders and the open "
         "loops waiting on me. Short, spoken sentences; say plainly if a source isn't connected.")
PULSE = "Give me a quick pulse check: anything urgent, what's next on my calendar, and anything I'm waiting on. Three sentences."
MAIL = "Check my email inbox and tell me what genuinely needs me today. Short, spoken sentences."


def facts_for(cfg_, person, what="/briefing"):
    """2.1.1: what the hub knows itself, looked up before the brain is asked, so a briefing never depends on whether it thinks of a tool.
    Reminders, the to-do list and the open loops are on the hub (or where this person keeps the list); calendar and mail when Google is
    connected. A part that can't be read is said, not left out. -> lines of text"""
    out, now = [], time.time()

    def part(name, fn):
        try:
            got = fn()
        except Exception as e:  # noqa: BLE001
            got = f"could not be read ({str(e)[:120]})"
        if got:
            out.append(f"{name}: {' '.join(str(got).split())[:900]}")

    def reminders():
        a = sys.modules.get("app_link")
        same = a._slug if a else (lambda s: str(s).lower())
        rows = sorted((j for j in tools.load_json("schedule.json", []) if isinstance(j, dict) and j.get("kind") != "timer" and j.get("channel") != "brief"
                       and now < float(j.get("at") or 0) < now + 7 * 86400 and same(j.get("for") or person) == same(person)), key=lambda j: j["at"])
        day = lambda t: "today" if time.localtime(t)[:3] == time.localtime(now)[:3] else "tomorrow" if time.localtime(t)[:3] == time.localtime(now + 86400)[:3] else time.strftime("%A", time.localtime(t))  # noqa: E731
        return "; ".join(f"{day(j['at'])} at {time.strftime('%I:%M %p', time.localtime(j['at'])).lstrip('0')}, {str(j.get('message') or 'a reminder')[:100]}" for j in rows[:8]) or "none"

    def todo():
        L = sys.modules.get("lists_link")
        if L is None:
            return "; ".join(str(t.get("text") or "")[:80] for t in tasks_open()[:12]) or "empty"
        b, h = L.open_list(cfg_, "to-do")
        items = b.items(cfg_, h)
        return ("; ".join(str(i.get("text") or "")[:80] + (f" (due {i['due']})" if i.get("due") else "") for i in items[:12])
                + (f"; and {len(items) - 12} more" if len(items) > 12 else "")) or "empty"

    def loops():
        A = sys.modules.get("assist_link")
        return "; ".join(str(x.get("text") or "")[:100] for x in (A.open_loops() if A else [])[:6]) or "none"

    google = getattr(sys.modules.get("bay_adapter"), "BAY", {}).get("gsuite")
    pack, on = None, False
    try:
        on = bool(google and google.connected())
        pack = google.brief_pack() if on else None
    except Exception:  # noqa: BLE001
        pass
    if what != "/inbox":
        part("Reminders", reminders)
        part("To-do list", todo)
        part("Waiting on him or on others", loops)
        mac = sys.modules.get("app_mac")             # only inside Hearth for Mac: its own calendar
        own = mac.brief() if mac else None
        part("Calendar today", lambda: own if own is not None and not on else "not connected" if not on else "could not be read" if not pack or pack.get("events_err") else
             "; ".join(f"{e.get('title')} at {e.get('when')}" + (f" ({e['location']})" if e.get("location") else "") for e in pack["events"][:8]) or "clear")
    part("Unread mail", lambda: "not connected" if not on else "could not be read" if not pack or pack.get("unread_err") else
         "; ".join(f"{m.get('from')}: {m.get('subject')}" for m in pack["unread"][:6]) or "none")
    return "\n".join(out)


# ---------------------------------------------------------------- Mac-only doors
def _mac():
    m = sys.modules.get("osctl_link")
    return m if (m is not None and getattr(m, "IS_MAC", False)) else None


def _needs_mac():
    return {"answer": "That one drives a Mac's own controls, sir, and this Jarvis is running on " +
                      (os.uname().nodename if hasattr(os, "uname") else "the hub") + ". It needs a Hearth that runs on that Mac."}


def _focus(J, method, path, p):
    r = focus_link.handle(method, path, p)
    if r:
        J(r[1], r[0])
    return bool(r)


def _episode(kind, text, person=""):
    rec = {"ts": int(time.time()), "kind": str(kind)[:20], "person": person, "text": str(text)[:200]}
    try:
        os.makedirs(tools.DATA, exist_ok=True)
        tools.rotating_append(os.path.join(tools.DATA, "jarvis-episodes.jsonl"), json.dumps(rec), max_bytes=4_000_000, keep=5, private=True)
    except OSError:
        pass


# ---------------------------------------------------------------- module contract
def boot(cfg_):
    CTX["cfg"] = cfg_
    focus_link.boot(os.path.join(tools.DATA, "v8-focus.json"), _episode)


def status(cfg_):
    return {"loaded": True, "focus": True}


def _send_js(handler, js):
    body = js.encode("utf-8")
    handler.send_response(200)
    handler.send_header("Content-Type", "text/javascript; charset=utf-8")
    handler.send_header("Content-Length", str(len(body)))
    handler.end_headers()
    handler.wfile.write(body)


def handle(handler, method, raw_path, payload):
    parts = urllib.parse.urlsplit(raw_path)
    path = parts.path
    p = payload if isinstance(payload, dict) else {}
    c = cfg() or getattr(handler.server, "cfg", {})
    J = handler._json

    if method == "GET":
        qp = (urllib.parse.parse_qs(parts.query).get("person") or [""])[0]
        if path == "/v8/graph-data.js":
            js = graph_js()
            if hasattr(handler, "send_kept"):              # packed, and only when the notes have changed (2.5.0)
                handler.send_kept(("graph", _GRAPH["mtime"], str(_GRAPH.get("title")), len(js)), js.encode, "text/javascript; charset=utf-8")
            else:
                _send_js(handler, js)
            return True
        if path == "/api/brand":
            J(brand()); return True
        if path == "/api/model":
            J(model_status(c, who({"person": qp}))); return True
        if path == "/v8/api/voice":
            J(voice_status(c, who({"person": qp}))); return True
        if path == "/api/inbox":
            bay_adapter.STATE["last_seen"] = time.time()
            J({"cards": inbox_cards()}); return True
        if path == "/api/proactive":
            J(proactive_status()); return True
        if path == "/api/orb":                       # 2.0.0: the look and colour this person gave the orb
            J(faces_link.orb(qp)); return True
        if path == "/holo/diag":
            J({"n": len(HOLO), "gates": HOLO_GATES[0], "tracker": HOLO_TRACKER[0], "events": HOLO[-200:]}); return True
        if path.startswith("/focus/"):
            return _focus(J, "GET", path, {})
        return False

    if method != "POST":
        return False
    person = who(p)

    if path == "/v8/chat":
        if tools is not None:
            tools.CURRENT.client_ip = handler.real_client()[0]
        obj, code = chat_v8(c, person, p)
        keep_turn(person, p, obj, code)
        J(obj, code)
        return True
    if path == "/model":
        name = str(p.get("model") or "").strip()
        if not name:
            J({"error": "which brain, sir?"}, 400); return True
        if name.lower() in ("default", "normal", "usual", "boot"):
            name = c.get("boot_brain")
            if p.get("quiet"):                       # page refresh: back to the boot brain, silently
                srv().set_state(person, brain=name)
                J(dict(model_status(c, person), answer="")); return True
        if name not in (c.get("brains") or {}) and not srv().brain_alias(c, name):      # said in words: "the local DeepSeek"
            import guide_link
            hit, why = guide_link.resolve(c, name)
            if not hit:
                J({"error": why}, 404); return True
            name = hit
        r = srv().do_switch(c, person, brain=name)
        J(dict(model_status(c, person), answer=r.get("say") or ""), 200 if r.get("ok") else 404); return True
    if path == "/voice":
        name = str(p.get("voice") or "").strip()
        if p.get("quiet") or name.lower() in ("", "default"):
            J(dict(voice_status(c, person), answer="")); return True
        prof = name if name in (c.get("profiles") or {}) else None
        if not prof:
            J({"error": "I have these voices, sir: " + ", ".join(sorted(c.get("profiles") or {})) + "."}, 404); return True
        r = srv().do_switch(c, person, voice=prof)
        J(dict(voice_status(c, person), answer=r.get("say") or "")); return True

    # ---- tasks
    if path in ("/tasks", "/task", "/task_done", "/task_reminded"):
        with LOCK:
            t = tasks_all()
            if path == "/task":
                text = str(p.get("text") or "").strip()[:300]
                if not text:
                    J({"error": "empty task"}, 400); return True
                rec = {"text": text, "done": False, "ts": int(time.time()), "person": person}
                if isinstance(p.get("due"), (int, float)) and p["due"] > 0:
                    rec.update(due=int(p["due"]), reminded=False)
                t.append(rec)
            elif path == "/task_done":
                op = [x for x in t if not x.get("done")]
                try:
                    op[int(p.get("index"))]["done"] = True
                except (TypeError, ValueError, IndexError):
                    pass
            elif path == "/task_reminded":
                for x in t:
                    if x.get("ts") == p.get("ts"):
                        x["reminded"] = True
            if path != "/tasks":
                tasks_save(t)
        J({"tasks": tasks_open()}); return True

    # ---- inbox cards
    if path == "/inbox_add":
        card = bay_adapter.raise_card(str(p.get("type") or "notify")[:20], str(p.get("title") or "Note")[:200],
                                      str(p.get("body") or "")[:1200], str(p.get("source") or "page")[:40],
                                      speak=None if p.get("speak") is None else bool(p.get("speak")),
                                      priority=str(p.get("priority") or "normal")[:10])
        card["type"] = str(p.get("type") or "notify")[:20]
        J({"card": card, "cards": inbox_cards()}); return True
    if path in ("/inbox_ack", "/inbox_dismiss"):
        cd = card_by_id(str(p.get("id") or ""))
        if cd is not None:
            if path == "/inbox_ack":
                cd["spoken"] = True
            else:
                cd["status"] = "dismissed"
        J({"cards": inbox_cards()}); return True
    if path == "/inbox_act":
        cd = card_by_id(str(p.get("id") or ""))
        if cd is None:
            J({"error": "that card is gone, sir"}, 404); return True
        cd["status"] = "done"
        # an approve card's action is run as sir's words: it goes through the same confirm gate as anything said
        ans = ask_text(person, str(cd.get("action") or cd.get("title") or ""))[0] if cd.get("action") else "Noted, sir."
        J({"answer": ans, "cards": inbox_cards()}); return True

    # ---- spoken jobs that go through the brain (and its tools)
    if path in ("/briefing", "/pulse", "/inbox"):
        try:
            J({"answer": ask_text(person, {"/briefing": BRIEF, "/pulse": PULSE, "/inbox": MAIL}[path], facts_for(cfg(), person, path))[0]})
        except Exception as e:  # noqa: BLE001
            J({"error": str(e)[:200]}, 502)
        return True
    if path == "/proactive":
        cur = _load("v8-proactive.json", {}) or {}
        if p.get("enabled") is not None:
            cur["enabled"] = bool(p["enabled"])
        if re.match(r"^\d{1,2}:\d{2}$", str(p.get("time") or "")):
            cur["time"] = str(p["time"])
        _save("v8-proactive.json", cur)
        J(proactive_status()); return True
    if path == "/api/orb":
        ok = faces_link.set_orb(person, p.get("look"), p.get("color"))
        J({"ok": True} if ok else {"error": "no such look or color, sir"}, 200 if ok else 400); return True
    if path == "/proactive_ack":
        cur = _load("v8-proactive.json", {}) or {}
        cur["last"] = time.strftime("%Y-%m-%d")
        _save("v8-proactive.json", cur)
        J(proactive_status()); return True
    if path in ("/recall", "/research", "/agent", "/call"):
        q = str(p.get("when") or p.get("question") or p.get("task") or "").strip()[:1000]
        if not q:
            J({"error": "what, sir?"}, 400); return True
        text = {"/recall": "From my activity log: what was I doing " + q + "?",
                "/research": "Research this on the web and answer with sources: " + q,
                "/call": "Make this phone call for me: " + q}.get(path, q)
        try:
            ans, r = ask_text(person, text)
        except Exception as e:  # noqa: BLE001
            J({"error": str(e)[:200]}, 502); return True
        out = {"answer": ans, "nodes": [], "sources": r.get("sources") or [],
               "tools_used": [x["tool"] for x in r.get("tools") or [] if x.get("ok")]}
        if (r.get("action") or {}).get("type") == "confirm":
            out.update(needs_confirm=True, pending_id="p" + str(int(time.time())))   # "do it" answers our confirm gate
        J(out); return True
    if path == "/agent_confirm":
        try:
            J({"answer": ask_text(person, "yes")[0]})
        except Exception as e:  # noqa: BLE001
            J({"error": str(e)[:200]}, 502)
        return True
    if path == "/remember_me":
        text = str(p.get("text") or "").strip()
        if not text:
            J({"error": "remember what, sir?"}, 400); return True
        try:
            mem = sys.modules.get("memory_link")       # 2.1.0: the same memory as "remember that ..." from the apps
            r = dict(mem.save(c, person, text), title="Memory") if mem else srv().remember(c, text, f"About {person} {time.strftime('%Y-%m-%d %H%M')}", person)
        except Exception as e:  # noqa: BLE001
            J({"error": str(e)[:200]}, 502); return True
        J({"ok": r.get("ok"), "label": r.get("title")}); return True
    if path == "/edit":
        target, text = str(p.get("target") or "").strip(), str(p.get("text") or "").strip()
        if not target or not text:
            J({"error": "which note, and what should I add, sir?"}, 400); return True
        try:
            r = srv().remember(c, text, f"{target} (addition)", person)
        except Exception as e:  # noqa: BLE001
            J({"error": str(e)[:200]}, 502); return True
        J({"ok": r.get("ok"), "label": r.get("title"),
           "answer": f"Added to a new note beside {target}, sir: {r.get('title')}."}); return True

    # ---- small state and the activity log
    if path == "/dnd":
        d = _load("v8-dnd.json", {"focus": False})
        if p.get("focus") is not None:
            d["focus"] = bool(p["focus"])
            try:
                import lights_link
                lights_link.focus(d["focus"])
            except Exception:  # noqa: BLE001
                pass
        _save("v8-dnd.json", d)
        J(d); return True
    if path == "/holo/diag":
        evs = p.get("events")
        for e in (evs if isinstance(evs, list) else [])[:200]:
            if isinstance(e, dict):
                HOLO.append({k: _holo_val(v) for k, v in e.items() if k in HOLO_KEYS})
        del HOLO[:-400]
        if isinstance(p.get("gates"), dict):
            HOLO_GATES[0] = {k: _holo_val(v) for k, v in p["gates"].items() if k in ("in", "out", "tight", "dbl", "tap")}
        if isinstance(p.get("tracker"), dict):                 # V8.3: frames a second, milliseconds a frame, hands lost
            HOLO_TRACKER[0] = {"srv": round(time.time(), 1), **{k: _holo_val(v) for k, v in p["tracker"].items() if k in HOLO_TRACKER_KEYS}}
        J({"ok": True, "n": len(HOLO)}); return True
    if path == "/episode":
        kind = str(p.get("kind") or "")
        if kind not in ("eyes", "focus"):
            J({"error": "unknown kind"}, 400); return True
        _episode(kind, p.get("text") or "", person)
        J({"ok": True}); return True
    if path.startswith("/focus/"):
        return _focus(J, "POST", path, p)

    # ---- teardowns: the page starts them with POST /teardown and /teardown/dispatch
    if path in ("/teardown", "/teardown/dispatch"):
        td = sys.modules.get("teardown_link")
        if td is None:
            J({"error": "the teardown kit is not loaded"}, 503); return True
        target = str(p.get("target") or p.get("site") or "").strip()[:300]
        if path == "/teardown/dispatch" and p.get("dry"):
            J({"ok": True, "dry": True}); return True
        if not target:
            J({"error": "which website, sir?"}, 400); return True
        if not td._ready(c):
            J({"error": "teardowns aren't ready yet, sir", "problems": td.status(c).get("problems")}, 400); return True
        job, err = td.start_teardown(target, str(p.get("question") or "")[:300], sid=person,
                                     then_build=True if p.get("then_build") else None)       # "clone it": the build follows
        if err:
            J({"error": err}, 409 if "already" in err else 400); return True
        t = {"id": job["id"], "say": job.get("ack"), "ack": job.get("ack"), "target": target}
        J({"teardown": t} if path == "/teardown/dispatch" else t); return True

    # ---- screen takeover from the page, on a machine that is not the Mac (hands_link answers on the Mac)
    if path in ("/hands_request", "/hands_go") and not getattr(sys.modules.get("hands_link"), "IS_MAC", False):
        if path == "/hands_request":
            task = str(p.get("task") or "").strip()[:400]
            if not task:
                J({"error": "what should I do, sir?"}, 400); return True
            r = tools.run(c, person, "computer_takeover", {"task": task})
            if r.get("needs_confirmation"):
                J({"confirm_id": "pending", "task": task, "danger": False, "ask": (r.get("summary") or "May I take the wheel") + ", sir?"})
            else:
                J({"error": r.get("error") or "no computer is paired for screen takeover yet, sir"}, 400)
            return True
        pend = tools.take_pending(person, "computer_takeover")
        if not pend:
            J({"error": "ask me first, sir (that permission has expired)"}, 400); return True
        r = tools.run(c, person, "computer_takeover", pend["args"], confirmed=True)
        J({"started": bool(r.get("ok")), "task": pend["args"].get("task"), "error": r.get("error")}); return True

    # ---- Mac controls
    if path in ("/os", "/find", "/type", "/clip", "/organize", "/rename_shots", "/guide", "/overlay"):
        if path == "/guide" and p.get("image"):
            try:
                r = srv().see(c, person, p["image"], "Where exactly on this screen should I click or look to: " +
                              str(p.get("question") or "")[:300] + "? Say it in one or two sentences.", "eyes")
                J({"answer": r.get("answer") or "I can't tell from this frame, sir."}); return True
            except Exception as e:  # noqa: BLE001
                J({"error": str(e)[:200]}, 502); return True
        mac = _mac()
        if mac is None:
            J(_needs_mac()); return True
        try:
            if path == "/find":
                q = str(p.get("query") or "")
                r = tools.run(c, person, "mac_find_files", {"query": q})
                J({"answer": r.get("say") or r.get("summary") or r.get("error") or "Done, sir.", "hits": r.get("hits") or []})
            elif path == "/type":
                r = tools.run(c, person, "mac_type_text", {"text": str(p.get("text") or "")})
                J({"answer": r.get("say") or r.get("error") or ""})
            elif path == "/clip":
                op = str(p.get("op") or "read")
                if op == "history":
                    h = mac.clip_history(8)
                    J({"answer": (f"Your last {len(h)} clippings are on screen, sir." if h else "No clippings logged yet, sir."),
                       "history": [str(x[0] if isinstance(x, (list, tuple)) else x)[:200] for x in h]})
                else:
                    t = mac.clip_read() or ""
                    J({"answer": ("On your clipboard, sir: " + t[:200]) if t.strip() else "Your clipboard is empty, sir.", "text": t[:4000]})
            else:
                spec = {k: v for k, v in p.items() if k not in ("person",)}
                J({"answer": ask_text(person, "Mac control: " + json.dumps(spec)[:400])[0]})
        except Exception as e:  # noqa: BLE001
            J({"error": str(e)[:200]}, 502)
        return True
    return False


def model_status(c, person):
    s = srv()
    st = s.describe(c, s.get_state(c, person))
    return {"model": st.get("brain_label") or st.get("brain"), "brain": st.get("brain"), "provider": "lan",
            "default": st.get("brain") == c.get("boot_brain"), "brains": [x["name"] for x in st.get("shelf") or []],
            "shelf": [{"name": x["name"], "label": x.get("label") or x["name"], "cloud": bool(x.get("cloud"))} for x in st.get("shelf") or []]}


def voice_status(c, person):
    s = srv()
    st = s.get_state(c, person)
    prof = (c.get("profiles") or {}).get(st.get("voice")) or {}
    v = prof.get("voice") or {}
    return {"name": v.get("profile") or st.get("voice") or "Jarvis", "model_id": v.get("model_id") or "",
            "default": st.get("voice") == c.get("boot_voice"), "voices": sorted(c.get("profiles") or {}),
            "local": {"engine": v.get("kind") or "lan", "url_set": bool(v.get("url"))},
            "mode": st.get("voice")}
