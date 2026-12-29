#!/usr/bin/env python3
"""The Workshop: "Jarvis, build me a mechanical watch movement". This file ties it to the hub: the stage, the web addresses, the tools, the settings.

  "build me a camera drone"            a 3D model assembled part by part on a sandboxed stage, as the brain writes it
  "make the rotor rose gold"           only the parts that change are rebuilt; "what is that part?" is answered
  "pull it apart" / "label the parts"  instant, no model call (the stage does it)
  "open the workshop" + a picture      a product photo, a sketch or a floor plan becomes a model (needs a brain that sees)
  "3D print it"                        one STL per piece, as a zip your browser downloads
  "photograph it"                      OPTIONAL and cloud: an OpenAI image key re-makes the model as a studio photo
  "pull up the watch"                  a saved build from the shelf, by its name: no model call
  "turn on gesture control"            the page's own (viewer/v8/holo.js, holostage.js): nothing here takes part in it

  stage_build.py   a build from the first sentence to the last change      stage_script.py   reads what the brain writes, piece by piece
  stage_brain.py   which brain, and how it is asked                       stage_words.py    what it is told
  stage_shelf.py   where builds are kept: data/workshop/ (never served)    stage_photo.py    the photograph       stage_page.py   "rebuild this page"

SAFETY: code a model wrote runs ONLY in the stage's frame (sandbox="allow-scripts", an opaque origin, connect-src 'none': three.js and the kit are inside the page).
It talks to the page by postMessage alone and cannot reach /chat or any other route (and this server refuses POSTs from an opaque origin anyway).
Config (all optional): "workshop": {"brain": "", "cloud_brain": "", "vision_brain": "", "local_max_tokens": 12000,
  "continues": 1, "temperature": 0.6, "fast": false, "effort": "low", "prices": {}}.
Setup: sudo ./deploy/install.sh --vendor (bundles the stage kit). Nothing else.
"""
import hashlib
import io
import json
import os
import re
import shutil
import sys
import threading
import time
import urllib.parse
import zipfile

import brainstream
import stage_brain
import stage_build
import ready_link
import stage_page
import sealed
import stage_photo
import stage_shelf
import tools

ROOT = os.path.dirname(os.path.abspath(__file__))
CTX = {"cfg": None}
STAGE_DIR = os.path.join(ROOT, "workshop")
STAGE_BUNDLE = os.path.join(ROOT, "viewer", "vendor", "esm", "workshop-stage.js")
KIT_FILES = ("kit-core.js", "kit-mat.js", "kit-make.js")       # as in setup_vendor.py, which bundles them in this order
# What the browser lets the stage's page do. It draws, it can lock the pointer, and it can reach nothing: whatever a model writes stays in there.
STAGE_POLICY = "; ".join(("default-src 'none'", "script-src 'unsafe-eval'", "style-src 'unsafe-inline'", "img-src data: blob:", "media-src data: blob:", "connect-src 'none'",
                          "frame-ancestors 'self'", "sandbox allow-scripts allow-pointer-lock"))
_STALE = {"key": None, "stale": False}
BODY_LIMITS = {"/fable/": 48 * 1024 * 1024}         # pictures for the bench, a snapshot for the photo step, STL files
_PAGE = {"key": None, "html": None}
_PAGE_LOCK = threading.Lock()


def _srv():
    import bay_adapter
    return bay_adapter.srv()


def data_dir():
    return os.path.join(tools.DATA, "workshop")


def kit_sha(kit_dir=None):
    """The sha256 of the stage kit's three files, in bundle order. setup_vendor.py ends the bundle with it."""
    h = hashlib.sha256()
    for f in KIT_FILES:
        with open(os.path.join(kit_dir or STAGE_DIR, f), "rb") as fh:
            h.update(fh.read())
    return h.hexdigest()


def stage_stale():
    """True when the bundle was made from another release's kit. The stage page and the kit must be a pair: a page from
    this release on an older kit calls things that kit does not have (1.6.0's page needs the kit's gesture hooks), and a
    plain upgrade does not re-bundle. The bundle ends in `/* kit <sha256> */`; one without it predates 1.6.0."""
    try:
        key = tuple(os.path.getmtime(os.path.join(STAGE_DIR, f)) for f in KIT_FILES) + (os.path.getmtime(STAGE_BUNDLE), os.path.getsize(STAGE_BUNDLE))
        if _STALE["key"] != key:
            with open(STAGE_BUNDLE, "rb") as fh:
                fh.seek(max(0, key[-1] - 200))
                m = re.search(rb"/\* kit ([0-9a-f]{64}) \*/\s*$", fh.read())
            _STALE.update(key=key, stale=not m or m.group(1).decode() != kit_sha())
        return _STALE["stale"]
    except OSError:
        return True


def stage_ready():
    return os.path.isfile(STAGE_BUNDLE) and os.path.isfile(os.path.join(STAGE_DIR, "world.html")) and not stage_stale()


def ready(cfg=None):
    return stage_ready() and stage_brain.usual(cfg)[1] is not None


def problem():
    """None, or why nothing can be built, as Jarvis would say it."""
    if not stage_ready():
        if os.path.isfile(STAGE_BUNDLE):
            return "The workshop's stage is from an older release, sir: run the installer with --vendor on the server once."
        return "The workshop's stage isn't installed yet, sir: run the installer with --vendor on the server."
    return stage_brain.usual()[2]


# ---------------------------------------------------------------- the stage page (sandboxed, self-contained)
def world_page():
    """workshop/world.html with the stage bundle (the kit + three.js) inlined: the frame loads nothing from anywhere."""
    src = os.path.join(STAGE_DIR, "world.html")
    key = (os.path.getmtime(src), os.path.getmtime(STAGE_BUNDLE))
    with _PAGE_LOCK:
        if _PAGE["key"] == key:
            return _PAGE["html"]
    page = open(src, encoding="utf-8").read()
    kit = open(STAGE_BUNDLE, encoding="utf-8").read().replace("</script", "<\\/script").replace("<!--", "<\\!--")
    if "<!--STAGE-KIT-->" not in page:
        raise RuntimeError("workshop/world.html has no <!--STAGE-KIT--> marker")
    html = page.replace("<!--STAGE-KIT-->", "<script>" + kit + "\nwindow.__WORKSHOP_KIT=__WORKSHOP_KIT;</script>", 1)
    with _PAGE_LOCK:
        _PAGE.update(key=key, html=html)
    return html


# ---------------------------------------------------------------- downloads (this server has no Downloads folder)
def _name(build, usual="design"):
    return stage_shelf.file_name(build.title or build.brief, usual)


def save_stl(build, files):
    """The pulled-apart pieces as STL files, zipped in the build's own folder; the browser downloads the zip."""
    folder, out, taken = _name(build) + "-3d-files", io.BytesIO(), set()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for f in [f for f in files if isinstance(f, dict)][:60] if isinstance(files, list) else ():
            data, name = stage_shelf.unb64(f.get("data")), stage_shelf.file_name(f.get("name"), "part", 48)
            if len(data) < 84:                              # not even the head of an STL file
                continue
            while name in taken:
                name += "-2"
            taken.add(name)
            z.writestr(f"{folder}/{name}.stl", data)
    if not taken:
        return {"ok": False, "error": "nothing to export"}
    try:
        stage_shelf.put(build.id, "print-files.zip", out.getvalue())
    except OSError as e:
        return {"ok": False, "error": str(e)[:120]}
    return {"ok": True, "count": len(taken), "url": f"/fable/world/{build.id}/files/stl", "name": folder + ".zip", "spoken": f"your downloads, as {folder}.zip"}


def save_render(build):
    r = build.render or {}
    if r.get("status") != "ready" or not stage_shelf.has(build.id, f"render-{r['n']}.png"):
        return {"ok": False, "error": "There is no picture to save yet, sir."}
    name = _name(build) + ("-photo" if r.get("mode") == "photo" else "-miniature") + ".png"
    return {"ok": True, "url": f"/fable/world/{build.id}/files/render", "name": name, "spoken": "your downloads, as " + name}


# ---------------------------------------------------------------- the two sample builds that used to ship (gone in 2.0.0)
OLD_SAMPLES = ("show-gamingpc", "show-turbofan")


def drop_samples():
    """Take the old samples off this person's shelf. One that somebody changed by talking to it is theirs now: it stays."""
    gone = []
    for wid in OLD_SAMPLES:
        d = os.path.join(data_dir(), wid)
        try:
            job = json.load(open(os.path.join(d, "world.json"), encoding="utf-8"))
            if job.get("model") != "hand-built" or any(p.get("edit") for p in job.get("parts") or []) or job.get("turns"):
                continue
            shutil.rmtree(d)
            pic = os.path.join(data_dir(), "_shelf", wid + ".jpg")
            if os.path.isfile(pic):
                os.remove(pic)
            gone.append(wid)
        except FileNotFoundError:
            continue
        except Exception as e:  # noqa: BLE001
            sys.stderr.write(f"[workshop] old sample {wid} was not removed: {e.__class__.__name__}: {e}\n")
    return gone


CHECK_BRIEF = "build me a simple desk lamp with a round base"      # what the self-check asks for (preflight.py)


def drop_check_lamps():
    """Up to 2.3.0 the self-check left the lamp it had built on the shelf, one for each install. One that somebody changed is theirs. -> how many went"""
    n = 0
    for _, wid in stage_shelf._saved():
        d = stage_shelf.read(wid) or {}
        if d.get("brief") == CHECK_BRIEF and not any(p.get("edit") for p in d.get("parts") or []):
            try:
                n += bool(stage_shelf.remove(wid))
            except OSError as e:
                sys.stderr.write(f"[workshop] the check's lamp {wid} was not removed: {e.__class__.__name__}\n")
    return n


# ---------------------------------------------------------------- tools for the brain
def _person(p):
    try:
        return _srv().clean_person((p or {}).get("person"))
    except Exception:  # noqa: BLE001
        return str((p or {}).get("person") or "guest")[:40]


def _t_build(cfg, person, a, engine=None):
    build, err = stage_build.start(a.get("what"), a.get("kind") if a.get("kind") in ("world", "studio", "space", "explain") else None, person=person, engine=engine)
    if err:
        raise tools.ToolError(err)
    return {"ok": True, "say": "Building it now, sir. Watch the stage.", "workshop": build.id,
            "link": "/fable-open.html?id=" + build.id, "link_label": "Open the build in its own window"}


def _t_build_cloud(cfg, person, a):
    if not stage_brain.paid(cfg):
        raise tools.ToolError("there is no cloud brain I may use: it needs a key, and cloud models must be allowed")
    return _t_build(cfg, person, a, engine="cloud")


def _t_status(cfg, person, a):
    build = stage_build.find(stage_shelf.newest())
    out = {"ok": True, "ready": ready(cfg), "brain": stage_brain.usual(cfg, person)[0], "problem": problem(), "cloud_brain": stage_brain.paid(cfg), "photos": bool(stage_photo.key())}
    if build:
        out["last"] = {"title": build.title or build.brief, "status": build.status, "brain": build.brain_label,
                       "seconds": build.built, "tokens_out": build.stats.get("out"), "cost_usd": build.stats.get("cost", 0)}
    return out


_BUILD_PARAMS = {"what": {"type": "string", "description": "what to build, in sir's words (a machine, a product, a device, a place, "
                          "a scene in space, or 'how X works' for a narrated explainer)", "required": True},
                 "kind": {"type": "string", "enum": ["studio", "world", "space", "explain"],
                          "description": "studio = an object or product; world = a place; space; explain = a narrated 3D explainer. "
                                         "Leave out to let Jarvis decide."}}
tools.register("workshop_build", "Build a live 3D model in the Workshop, on the household's own brain: an object, machine or product "
               "('build me a mechanical watch movement', 'design a wireless speaker'), a place, or a narrated 3D explainer. "
               "NOT for apps or websites (that is mission_start).", _BUILD_PARAMS, "act", _t_build, group="workshop",
               available=lambda cfg: ready(cfg), summary=lambda a: f"build in the workshop: {a.get('what')}")
tools.register("workshop_build_cloud", "The same build, on the paid cloud brain (Claude). Only when sir asks for it by name ('build it "
               "on Claude', 'use Fable for this one'): it costs real money, roughly one to four dollars a build.", _BUILD_PARAMS,
               "spend", _t_build_cloud, group="workshop",
               available=lambda cfg: stage_ready() and bool(stage_brain.paid(cfg)),
               summary=lambda a: f"build '{a.get('what')}' in the workshop on the paid cloud brain (about $1 to $4)")
tools.register("workshop_status", "Is the Workshop ready, which brain it builds on, and how the last build went (time, tokens, cost).",
               {}, "read", _t_status, group="workshop")
tools.group_words("workshop", r"workshop|work ?bench|in 3 ?d|three ?d|3d model|hologram|floor ?plan|pull it apart|exploded view|"
                              r"(?:build|design|model|prototype) (?:me |us )?(?:an? |the |my |yourself )(?:[\w'-]+ ){0,4}"
                              r"(?:watch|drone|engine|motor|turbine|gearbox|robot|speaker|camera|headphones?|lamp|chair|helmet|"
                              r"body|console|controller|keyboard|rocket|lighthouse|island|castle|city|solar system|black hole|"
                              r"space station|movement|mechanism|machine|device|gadget|product)|3d print|stl files?|print files?|"
                              r"(?:build|make|design|model|prototype|create|render)\b.{2,160}\b(?:on|with|using|in) (?:claude|fable|the (?:cloud|paid) brain)|"
                              r"use (?:claude|fable|the (?:cloud|paid) brain) (?:for|to) (?:this|it|that|the build|build|make|design)")


# ---------------------------------------------------------------- module contract + routes
def boot(cfg):
    for m in (sys.modules[__name__], stage_brain, stage_photo):
        m.CTX["cfg"] = cfg
    os.makedirs(data_dir(), exist_ok=True)
    stage_shelf.FOLDER[0] = data_dir()
    stage_build.HOST.update(problem=problem, log=lambda kind, text: sys.stderr.write(f"[{kind}] {text}\n"))
    gone = drop_samples()
    if gone:
        print("  workshop: old sample builds taken off the shelf: " + ", ".join(gone), flush=True)
    lamps = drop_check_lamps()
    if lamps:
        print(f"  workshop: {lamps} test lamp(s) of the self-check taken off the shelf", flush=True)
    print("  workshop: " + (f"ready, builds on {stage_brain.usual(cfg)[0]} (a person's own brain choice wins)" if ready(cfg)
                             else "not ready: " + str(problem())), flush=True)


def status(cfg):
    n, b, _err = stage_brain.usual(cfg)
    return {"ready": ready(cfg), "stage": stage_ready(), "brain": n, "local": bool(b) and not brainstream.is_cloud(b),
            "cloud_brain": stage_brain.paid(cfg), "photos": bool(stage_photo.key()), "builds": len(stage_build.ALL)}


def _send(handler, data, kind, extra=()):
    try:
        handler.send_response(200)
        for k, v in (("Content-Type", kind), ("X-Content-Type-Options", "nosniff"), ("Cross-Origin-Resource-Policy", "same-origin"), ("Content-Length", str(len(data))), *extra):
            handler.send_header(k, v)
        handler.end_headers()
        handler.wfile.write(data)
    except (BrokenPipeError, ConnectionResetError):          # the page was closed meanwhile
        pass


def _send_page(handler, html, policy):
    _send(handler, html.encode("utf-8"), "text/html; charset=utf-8", (("Cache-Control", "no-store"), ("Referrer-Policy", "no-referrer"), ("Content-Security-Policy", policy)))


def _send_picture(handler, data, keep=False):
    if not data:
        return handler._json({"error": "There is no such picture."}, 404)
    return _send(handler, data, stage_shelf.kind_of(data), (("Cache-Control", "private, max-age=86400" if keep else "no-store"),))


def _number(text):
    return int(text) if str(text or "").isdecimal() else 0


NO_BUILD = {"error": "I can't find that build, sir."}


def _get(handler, seg, q):
    """seg: what comes after /fable in the address, in pieces."""
    what, build_id, more = (seg + [None] * 3)[:3]
    if seg == ["status"]:
        cfg = CTX["cfg"] or {}
        n, b, _err = stage_brain.usual(cfg, q.get("person"))
        handler._json({"ok": ready(cfg), "problem": problem(), "model": (b or {}).get("model"), "brain": n, "brain_label": (b or {}).get("label") or n, "local": bool(b) and not brainstream.is_cloud(b),
                       "photos": bool(stage_photo.key()), "latest": stage_shelf.newest(), "worlds": len(stage_build.ALL)})
    elif seg == ["shelf"]:
        busy = stage_build.at_work()
        new = {b.id for b in busy if b.status == "building"}               # saved part by part, but not a finished one yet
        handler._json({"builds": [d for d in stage_shelf.everything() if d["id"] not in new], "doing": [{**b.summary(), "secs": round(time.time() - b.began)} for b in busy]
                       + [{"id": p.id, "kind": "page", "title": "A web page", "status": p.status} for p in list(stage_page.PAGES.values()) if p.status == "building" and not p.stop]})
    elif seg == ["latest"]:
        build = stage_build.find(stage_shelf.newest(q.get("kind")))
        handler._json(build.summary() if build else {"error": "I haven't built anything yet, sir."})
    elif what == "w" and len(seg) == 2:
        if stage_ready():
            page = world_page()
            _send_page(handler, page, sealed.policy(STAGE_POLICY, page))
        else:
            handler.send_html(503, "<!doctype html><meta charset=utf-8><body style='background:#0b0d10;color:#a9b0b6;font:16px system-ui;padding:40px'>"
                              + ("The workshop's stage on the server is from an older release. Run once: sudo ./deploy/install.sh --vendor"
                                 if os.path.isfile(STAGE_BUNDLE) else
                                 "The workshop's stage isn't installed on the server yet (sudo ./deploy/install.sh --vendor)."))
    elif what == "pv" and len(seg) == 2:                     # a rebuilt page while it is being written ...
        _send_page(handler, stage_page.SHELL, stage_page.SHELL_POLICY)
    elif what == "p" and len(seg) == 2:                      # ... and when it is done
        html = stage_page.finished(build_id)
        _send_page(handler, sealed.guarded(html), stage_page.SHELL_POLICY) if html is not None else handler._json({"error": "There is no such page."}, 404)
    elif what in ("world", "page") and len(seg) == 2:        # the small card of one that is being made (viewer/v8/tray.js)
        build = stage_build.find(build_id) if what == "world" else None
        if build:
            ready_link.looking(build)
        d = {"id": build.id, "title": build.title or build.brief[:60], "status": "writing" if build.status in ("building", "editing", "looking") else build.status, "message": build.message, "secs": round(time.time() - build.began)} if build else stage_page.brief(build_id) if what == "page" else None
        handler._json(d) if d else handler._json(NO_BUILD, 404)
    elif what == "page" and seg[2:] == ["poll"]:
        handler._json(stage_page.news(build_id, _number(q.get("after")), _number(q.get("turn")) or 1))
    elif what == "world" and seg[2:] == ["poll"]:
        build = stage_build.find(build_id)
        if build:
            ready_link.looking(build)
        handler._json(build.news(_number(q.get("after")), q.get("sk")) if build else NO_BUILD)
    elif what == "world" and seg[2:] == ["shot"]:
        _send_picture(handler, stage_shelf.small_picture(build_id))
    elif what == "world" and more == "render" and len(seg) == 4:
        _send_picture(handler, stage_shelf.picture(build_id, f"render-{_number(seg[3])}.jpg"), keep=True)
    elif what == "world" and more == "files" and seg[3:] in (["stl"], ["render"]):
        build = stage_build.find(build_id)
        n = ((build and build.render) or {}).get("n")
        file, kind, ending = ("print-files.zip", "application/zip", "-3d-files.zip") if seg[3] == "stl" else (f"render-{n}.png", "image/png", ".png")
        data = build and stage_shelf.picture(build_id, file)
        if data:
            _send(handler, data, kind, (("Content-Disposition", f'attachment; filename="{_name(build)}{ending}"'),))
        else:
            handler._json({"error": "There is no such file."}, 404)
    else:
        return False
    return True


def _about(build, what, p):
    """POST /fable/world/<id>/<what>"""
    text = stage_build.tidy(p.get("text"), 500)
    if what in ("say", "edit"):
        return {"ok": True, **build.heard(text, sure=what == "edit")} if text else {"error": "Change what, sir?"}
    if what == "quick":
        return {"ok": True} if build.sky(p.get("op"), p.get("value")) else {"error": "I can't change that at once."}
    if what == "error":
        return {"ok": True} if build.failed(p.get("name"), str(p.get("message") or "")) else {"ok": False, "gave_up": True}
    if what == "stl":
        return save_stl(build, p.get("files"))
    if what == "render":
        return stage_photo.start(build, stage_shelf.unb64(p.get("image")), bool(p.get("apart")))
    if what == "render-save":
        return save_render(build)
    if what in ("cancel", "stop"):
        build.stop = True
        return {"ok": True}
    if what in ("shot", "thumb"):
        data = stage_shelf.unb64(p.get("image"))
        try:
            if what == "thumb":
                return {"ok": stage_shelf.keep_small_picture(build.id, data)}
            if data:
                stage_shelf.put(build.id, "shot.jpg", data)
            return {"ok": bool(data)}
        except OSError as e:
            return {"ok": False, "error": str(e)[:120]}
    return None


def _post(handler, seg, p):
    who = {"person": p["person"], "engine": p.get("engine")}
    picture = lambda: stage_shelf.unb64(p.get("image"))      # noqa: E731
    if seg == ["world"]:
        build, err = stage_build.start(p.get("brief"), p.get("kind"), picture() or None, stage_build.tidy(p.get("sketch_label"), 80) or None, **who)
        handler._json({"error": err} if err else build.summary())
    elif seg[0] == "world" and seg[2:] == ["delete"]:
        ok = stage_build.throw_away(seg[1])
        handler._json({"ok": ok} if ok else {**NO_BUILD, "ok": False})
    elif seg[0] == "world" and len(seg) == 3:
        build = stage_build.find(seg[1])
        answer = _about(build, seg[2], p) if build else {**NO_BUILD, "ok": False}
        if answer is None:
            return False
        handler._json(answer)
    elif seg == ["bench"]:                                   # open the workbench, with or without a picture
        build, err = stage_build.workbench(**who)
        if err:
            handler._json({"error": err})
        elif not picture():
            handler._json(build.summary())
        else:
            answer = stage_build.lay_on(build.id, picture(), p.get("said"), p.get("source"))
            handler._json(answer if answer.get("reopen") else {**build.summary(), **answer})
    elif seg[0] == "bench" and seg[2:] == ["feed"]:
        handler._json(stage_build.lay_on(seg[1], picture(), p.get("said"), p.get("source")))
    elif seg[0] == "page" and seg[2:] == ["stop"]:
        page = stage_page.PAGES.get(seg[1])
        if page:
            page.stop = True
        handler._json({"ok": bool(page)})
    elif seg == ["page"]:
        page, err = stage_page.rebuild(picture(), p.get("hint"), **who)
        handler._json({"error": err} if err else page)
    elif seg == ["see"]:
        answer, err = stage_page.look(picture(), p.get("question"), p.get("source"), getattr(_srv(), "PERSONA", "You are Jarvis, a butler with a dry wit."), **who)
        handler._json({"error": err} if err else answer)
    elif seg == ["popout"]:                                  # no desktop here: the browser opens the window
        wid = str(p.get("id") or "")
        ok = bool(re.fullmatch(r"p?[a-z0-9-]{4,40}", wid))
        handler._json({"ok": ok, "url": ("/fable-open.html?id=" + wid) if ok else None})
    else:
        return False
    return True


def handle(handler, method, raw_path, payload):
    u = urllib.parse.urlsplit(raw_path)
    seg = [s for s in u.path.split("/") if s]
    if not seg or seg[0] != "fable" or len(seg) < 2:
        return False
    p = dict(payload or {})
    if method == "POST":
        cfg = CTX["cfg"] or {}
        off = tools.switched_off(cfg, "workshop", what=str(p.get("brief") or "")[:100] if seg[1:] == ["world"] else "the workbench" if seg[1:] == ["bench"] else None)
        if off:
            handler._json({"error": off})
            return True
        if len(seg) == 4 and seg[1] == "world" and seg[3] == "render" and not stage_brain.may_spend(cfg):
            handler._json({"error": "A grown-up has to do that one: the photo step costs money."})
            return True
        p["person"] = _person(p)
        if p.get("engine") != "local":                  # a paid brain is never picked by a page request: only by the
            p.pop("engine", None)                       # confirm-gated tool, or by the brain this person switched to
    if seg[1] == "team":
        try:
            import team_link
        except Exception as e:  # noqa: BLE001
            handler._json({"error": f"the team isn't loaded, sir ({e.__class__.__name__})"}, 500)
            return True
        return team_link.handle_fable(handler, method, seg, p)
    return _post(handler, seg[1:], p) if method == "POST" else _get(handler, seg[1:], dict(urllib.parse.parse_qsl(u.query))) if method == "GET" else False
