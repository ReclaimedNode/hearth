#!/usr/bin/env python3
"""Teardown: "Jarvis, reverse engineer igloo dot inc". This file ties it to the hub: who may, with which brain, the tools, the web addresses.

  site_names.py       which website was meant        takeapart.py        looks at it and writes it up (with REA)
  cleanchrome.py      the browser it is opened in    teardown_notes.py   reads the notes back
Websites only, one at a time. Setup: python3 setup_rea.py, or deploy/install.sh --with-builders (Node.js 22.23 or newer, Chrome or Chromium).
Settings (optional): "rea": {"home": "~/.jarvis-tools/rea", "node": "/path/to/node", "chrome": "/path/to/chrome", "headless": true}.
"""
import os
import platform
import re
import sys
import threading
import time
import traceback
import urllib.parse

import cleanchrome
import languard
import programs
import site_names
import takeapart
import teardown_notes
import tools

CTX = {"cfg": None}
_BUILD_LOCK = threading.Lock()


def _srv():
    import bay_adapter
    return bay_adapter.srv()


def _ask(system, user, most):
    import bay_adapter
    return bay_adapter.call_model([{"role": "user", "content": user}], system, most)


def _notes_root():
    return _srv().notes_root(CTX["cfg"])


# ---------------------------------------------------------------- what a teardown needs from the hub
def _publish(rel):
    """The note is on disk: index again, and the galaxy has its star."""
    with _BUILD_LOCK:
        try:
            _srv().rebuild_index()
        except Exception:  # noqa: BLE001
            traceback.print_exc()
    try:
        return next((n["id"] for n in _srv().INDEX.get() if n.get("path") == rel), None)
    except Exception:  # noqa: BLE001
        return None


def _stars():
    try:
        return [{"label": str(n["label"]), "group": n.get("group"), "number": n["id"]} for n in _srv().INDEX.get()]
    except Exception:  # noqa: BLE001
        return []


def _related(words):
    try:
        s = _srv()
        notes = s.INDEX.get()
        return [str(notes[i]["label"]) for i in s.retrieve(str(words or ""), notes)[:3]]
    except Exception:  # noqa: BLE001
        return []


def _build(rel, brief):
    try:
        import missions_link
    except Exception:  # noqa: BLE001
        return None
    m, err = missions_link.start("build", brief, {"from_teardown": True, "note": rel, "open": False})
    return None if err else {"id": m["id"], "kind": m["kind"], "title": m["title"], "icon": m["icon"], "brief": m["brief"]}


def _hidden():
    """Without a screen, or when the settings say so, nobody sees the browser at work."""
    c = (CTX["cfg"] or {}).get("rea") or {}
    if "headless" in c:
        return bool(c["headless"])
    return platform.system() == "Linux" and not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"))


def start_teardown(target, question="", sid=None, then_build=None):
    """({"id", "url", "host", "ack"}, None) or (None, what went wrong, said to sir)."""
    if not str(target or "").strip() and not str(question or "").strip():
        return None, "Which website, sir?"
    kind, value = site_names.meant(target, question, _ask)
    if kind == "ask":
        return None, value
    if kind == "app":
        return None, "I take websites apart, sir, not apps or files. If it has a website, give me the address."
    if kind == "tab":
        if platform.system() != "Darwin":
            return None, "On this machine I can't see your browser tab, sir; tell me the site's address."
        value, err = site_names.front_tab()
        if err:
            return None, err
    try:                                                  # a browser on the hub, opened at the hub or at a machine at home, would
        languard.check_web(value)                         # photograph pages meant for nobody outside this machine (2.0.3)
    except languard.NotLocal as e:
        return None, f"I take apart public websites only, sir: {str(e)[:160]}"
    brief = None
    if then_build:
        said = " ".join(str(question or "").split())[:240]
        brief = (f"My own, original site that works like {urllib.parse.urlsplit(value).hostname}: built the way the teardown describes, with a name, a theme, words and pictures of its own."
                 + (f' What was asked for: "{said}"' if said else ""))
    job, err = takeapart.start(value, question, _hidden(), brief)
    if err:
        return None, err
    return {"id": job.id, "url": job.url, "host": job.host, "ack": f"I'm opening {job.host} in a clean browser, sir. Give me about a minute."}, None


# for the missions
def smoke_test(url, out_png=None, seconds=6.0):
    """Does the page a builder just made work?"""
    return cleanchrome.test_page(url, programs.chrome(CTX["cfg"]), takeapart.home(), out_png, seconds)


def rebuild_brief(rel=None):
    return teardown_notes.blueprint(_notes_root(), rel)


def pick_note(hint):
    """Words naming a site ("igloo") -> that teardown note's path, or None."""
    return teardown_notes.named(_notes_root(), hint)


def read_note(rel=None, hint=None):
    return teardown_notes.read(_notes_root(), rel, hint)


def _aloud(rel=None, hint=None):
    return teardown_notes.aloud(_notes_root(), os.path.join(takeapart.home(), "summaries"), _ask, rel, hint)


# ---------------------------------------------------------------- tools for the brain
def _t_start(cfg, person, a):
    job, err = start_teardown(str(a.get("site") or ""), str(a.get("question") or ""), sid=person,
                              then_build=True if a.get("build_after") else None)
    if err:
        raise tools.ToolError(err)
    return {"ok": True, "say": job["ack"], "job": job["id"], "watch": f"/teardown/status?id={job['id']}"}


def _t_status(cfg, person, a):
    st = takeapart.status(a.get("job") or None)
    if st.get("error"):
        return {"ok": True, "status": "no teardown has run yet"}
    res = st.get("result") or {}
    return {"ok": True, "status": st.get("status"), "site": st.get("host"), "error": st.get("error"),
            "summary": res.get("summary"), "note": res.get("rel"), "stack": [s.get("name") for s in res.get("stack") or []][:10]}


def _t_read(cfg, person, a):
    r = _aloud(None, a.get("which") or None)
    if r.get("error"):
        raise tools.ToolError(r["error"])
    return {"ok": True, "brief": r}


_READY = {"t": 0.0, "ok": False}


def _ready(cfg):
    """Is REA + Chrome there? Asked on every chat turn (tool availability), so it is cached for 60 s:
    finding Chrome walks the PATH."""
    now = time.time()
    if now - _READY["t"] < 60:
        return _READY["ok"]
    try:
        ok = takeapart.ready()["ready"]
    except Exception:  # noqa: BLE001
        ok = False
    _READY.update(t=now, ok=ok)
    return ok


tools.register("teardown_site", "Reverse engineer a public WEBSITE: open it in a clean browser, capture how it is built with REA and "
               "write an evidence-cited note into the galaxy. build_after=true then has the Builder make an original app with the same techniques.",
               {"site": {"type": "string", "description": "the site's address as sir said it (e.g. 'igloo dot inc')", "required": True},
                "question": {"type": "string", "description": "what sir wants to know about it"},
                "build_after": {"type": "boolean", "description": "sir also asked to build his own version"}},
               "act", _t_start, available=_ready, group="teardown",
               summary=lambda a: f"take apart {a.get('site')}")
tools.register("teardown_status", "How the current or last website teardown went (status, stack, summary).",
               {"job": {"type": "string", "description": "the teardown id"}}, "read", _t_status, group="teardown")
tools.register("teardown_read", "Read back a finished teardown note, section by section (the latest, or one named by site).",
               {"which": {"type": "string", "description": "words naming the site"}}, "read", _t_read, group="teardown")
tools.group_words("teardown", r"reverse.?engineer|tear ?down|take (?:it |this |that )?apart|how (?:was|is|did) .{0,40}(?:built|made)|"
                              r"built with|tech stack|what (?:framework|library)|rea\b|analy[sz]e (?:this |that |the )?(?:[\w.-]+ ){0,2}(?:site|website|page)|"
                              r"break (?:it |this |that )?down|break down (?:this |that |the )?(?:site|website)|how does .{1,40} do (?:that|it|this)|"
                              r"clone (?!(?:my |your |a |the |his |her )?voice)\S+|recreate (?:the |this |that )?\S+|walk me through (?:it|the teardown)|"
                              r"summary of the teardown|teardown note|inspect (?:this|the) (?:zip|app|file)|take apart|how is (?:the )?.{1,30} (?:app )?built")


# ---------------------------------------------------------------- module contract
def boot(cfg):
    CTX["cfg"] = cfg
    h = takeapart.Host
    h.cfg, h.notes = cfg, _notes_root()
    h.ask, h.publish, h.stars, h.related, h.build = _ask, _publish, _stars, _related, _build
    d = takeapart.ready()
    print(f"[teardown] {'ready' if d['ready'] else 'off: ' + '; '.join(d['problems'])}", flush=True)


def status(cfg):
    try:
        d = takeapart.ready()
    except Exception as e:  # noqa: BLE001
        return {"ready": False, "problems": [str(e)[:120]]}
    return {"ready": d["ready"], "problems": d["problems"], "rea": d["rea_version"], "rea_pinned": d["rea_pinned"], "chrome": d["chrome"], "running": d["running"], "last": d["last"]}


def teardown_list():
    """The Teardowns panel: past teardown notes (newest first), labels only."""
    return teardown_notes.everything(_notes_root())[:40]


def _send_picture(handler, data, kind="image/png"):
    handler.send_response(200)
    for k, v in (("Content-Type", kind), ("Content-Length", str(len(data))), ("Cache-Control", "no-store")):
        handler.send_header(k, v)
    handler.end_headers()
    handler.wfile.write(data)
    return True


def _get(handler, route, q):
    if route == "list":
        handler._json({"notes": teardown_list(), "diag": status(CTX["cfg"] or {})})
    elif route == "diag":
        handler._json(takeapart.ready())
    elif route == "status":
        since = q.get("since", "")
        handler._json(takeapart.status(q.get("id"), int(since) if since.isdecimal() else 0))
    elif route == "note":
        d = read_note(q.get("rel"), q.get("hint"))
        handler._json({k: v for k, v in d.items() if k != "path"})
    elif route == "shot":
        job = takeapart.ALL.get(q.get("id"))
        return _send_picture(handler, job.png) if job and job.png else handler._json({"error": "no picture"}, 404) or True
    elif route == "asset":
        path = teardown_notes.inside(_notes_root(), q.get("rel"), teardown_notes.PICTURES, "assets")
        if not path:
            return handler._json({"error": "no such picture"}, 404) or True
        with open(path, "rb") as f:
            return _send_picture(handler, f.read(), "image/" + {"jpg": "jpeg"}.get(path.lower().rsplit(".", 1)[1], path.lower().rsplit(".", 1)[1]))
    else:
        return False
    return True


def _post(handler, route, p):
    if route == "start":                                  # the panel: same rules as the teardown_site tool
        if not _ready(CTX["cfg"] or {}):
            handler._json({"error": "teardowns aren't ready yet", "problems": status(CTX["cfg"] or {}).get("problems")}, 400)
            return True
        job, err = start_teardown(str(p.get("site") or "")[:300], str(p.get("question") or "")[:300], sid=str(p.get("person") or "guest")[:40])
        handler._json({"error": err}, 409 if "already" in err else 400) if err else handler._json({"id": job["id"], "say": job["ack"]})
    elif route == "":                                     # (the page's own POST /teardown is answered by compat_link.py, before this one)
        handler._json({"error": "start teardowns with POST /teardown/start (or ask Jarvis)"}, 410)
    elif route == "summary":
        d = _aloud(p.get("rel"), p.get("hint"))
        handler._json(d, 404 if d.get("error") else 200)
    elif route == "cancel":
        job = takeapart.ALL.get(p.get("id"))
        if job:
            job.stop.set()
        handler._json({"ok": True})
    else:
        return False
    return True


def handle(handler, method, path, payload):
    if not re.match(r"/teardown(?=[/?]|$)", path):
        return False
    u = urllib.parse.urlsplit(path)
    route = u.path[len("/teardown"):].strip("/")
    if method == "GET":
        return _get(handler, route, dict(urllib.parse.parse_qsl(u.query)))
    return _post(handler, route, payload if isinstance(payload, dict) else {}) if method == "POST" else False
