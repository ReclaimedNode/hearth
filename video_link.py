#!/usr/bin/env python3
"""The Studio on the hub: "Jarvis, make me a 20 second ad for my bakery". Written for this project.

studio.py makes the film: SCRIPT, WRITE, CHECK, RENDER (see there). This file lends it what the household has: the brain, the voice, the notes,
an editor (OpenCode on the household brain, shut into the film's own folder without a shell and without the web; without OpenCode, or when it leaves
the page untouched, the brain writes the whole page in one answer), and it looks after the finished film: the MP4 is kept in data/videos/ (never served
as a folder), its note goes to notes/videos/ (a star in the galaxy), and the page plays it from /video/file/<id>, with a Download button.

Settings, all optional: "video": {"brain": "", "narrate": "auto"|"always"|"never", "quality": "looks"|"draft"|"delivery", "fps": 30, "bed": true,
  "fonts": "installed"|"web", "voice": "<profile: local|network>", "home": "<another install folder>", "ffmpeg": "<path>", "ffprobe": "<path>"}.
"""
import hashlib
import itertools
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import types
import urllib.parse

import brainstream
import languard
import studio
import tools
import wordcut

CTX = {"cfg": None, "port": 4700}
_FONTS = {"t": 0.0, "list": None}
_HAVE = {"t": 0.0, "any": False}
_INDEXING = threading.Lock()
ONESHOT = ("\n\nYou cannot edit files here. The current index.html is below. Reply with the COMPLETE new index.html in a single "
           "```html fenced block and nothing after it: keep the <head>, the gsap.min.js script tag, the root element with its "
           "data-* attributes and every <audio> tag exactly as they are, and replace the placeholder scene and the script at the "
           "bottom with the real film.\n\n```html\n{html}\n```")
ONESHOT_FIX = ("\n\nYou cannot edit files here. The current index.html is below. Reply with the COMPLETE corrected index.html in a "
               "single ```html fenced block and nothing after it.\n\n```html\n{html}\n```")


def conf(cfg=None):
    return (cfg or CTX["cfg"] or {}).get("video") or {}


def _srv():
    import bay_adapter
    return bay_adapter.srv()


def _ml():
    import missions_link
    return missions_link


def _tl():
    try:
        import teardown_link
        return teardown_link
    except Exception:  # noqa: BLE001
        return None


def videos_dir():
    return os.path.join(tools.DATA, "videos")


# ---------------------------------------------------------------- the brain and the voice
def _brain(person=None):
    cfg = CTX["cfg"] or {}
    return brainstream.choose(cfg, person, {"brain": conf(cfg).get("brain") or brainstream.household(cfg) or ""})


def _ask(system, user, most):
    name, b, err = _brain()
    if err:
        return None, err
    text, res = brainstream.ask(b, system, user, max_tokens=most, timeout=180, reason=f"brain {name}: studio script",
                                name=name, temperature=0.6)
    return (text, None) if text else (None, res.get("error") or "empty reply")


def _voice_bay():
    s = _srv()
    cfg = CTX["cfg"] or {}
    for mode in (conf(cfg).get("voice"), cfg.get("boot_voice"), "network", "local"):
        bay = s.VOICES.get(mode) if mode else None
        if bay is not None:
            return bay
    return next(iter(s.VOICES.values()), None)


def _synth(text):
    """One narrated line through the household voice -> (wav bytes, err, mime)."""
    bay = _voice_bay()
    if bay is None:
        return None, "no speech server is set up", ""
    try:
        wav, _hit = bay.speak(str(text)[:600])
        return wav, None, "audio/wav"
    except Exception as e:  # noqa: BLE001
        return None, str(e)[:120], ""


def _voice_name():
    bay = _voice_bay()
    return str(getattr(bay, "header", "") or "the household voice")


def installed_fonts():
    """Font families installed on this machine (fontconfig), best first: what the editor may name without a download."""
    if _FONTS["list"] is not None and time.time() - _FONTS["t"] < 3600:
        return _FONTS["list"]
    fams = []
    exe = shutil.which("fc-list")
    if exe:
        try:
            out = subprocess.run([exe, ":", "family"], capture_output=True, text=True, timeout=15, env=languard.child_env()).stdout
            seen = set()
            for line in out.splitlines():
                fam = line.split(",")[0].strip()
                if fam and fam.lower() not in seen and re.match(r"^[A-Za-z0-9 .'-]{2,40}$", fam):
                    seen.add(fam.lower())
                    fams.append(fam)
        except Exception:  # noqa: BLE001
            fams = []
    prefer = ["Inter", "Montserrat", "Outfit", "Poppins", "Roboto", "Open Sans", "Lato", "Noto Sans", "Liberation Sans", "DejaVu Sans",
              "Playfair Display", "EB Garamond", "Noto Serif", "Liberation Serif", "DejaVu Serif",
              "JetBrains Mono", "IBM Plex Mono", "Space Mono", "Noto Sans Mono", "Liberation Mono", "DejaVu Sans Mono"]
    have = {f.lower(): f for f in fams}
    best = [have[p.lower()] for p in prefer if p.lower() in have]
    _FONTS.update(t=time.time(), list=best[:12])
    return _FONTS["list"]


def _log(days):
    """The household's log of the last days, one line each, for "make a video of what we built this week". Calls and self-tests stay out of it."""
    since, lines = time.time() - days * 86400, []
    try:
        with open(os.path.join(tools.DATA, "jarvis-episodes.jsonl"), encoding="utf-8") as f:
            for raw in f.readlines()[-600:]:
                try:
                    e = json.loads(raw)
                    text = str(e.get("text") or "").strip()
                    if text and float(e.get("ts") or 0) >= since and e.get("kind") not in ("call", "probe") and not re.match(r"(?:graceline|preflight|probe)\b", text, re.I):
                        lines.append("- %s, %s: %s" % (time.strftime("%a %d %b", time.localtime(e["ts"])), e.get("kind"), text[:160]))
                except (ValueError, TypeError, AttributeError):
                    pass
    except OSError:
        pass
    return "\n".join(lines[-80:])


def _read_note(rel):
    notes = os.path.realpath(studio.Host.notes)
    path = os.path.realpath(os.path.join(notes, rel))
    if not path.startswith(notes + os.sep) or not path.endswith(".md"):
        return ""
    try:
        with open(path, encoding="utf-8") as f:
            return f.read(studio.MATERIAL)
    except (OSError, UnicodeDecodeError):
        return ""


def _material(order):
    """What the film is told from -> (text, its name); ("", "") when there is no such thing."""
    try:
        if order.source == "week":
            return _log(order.days), "this week"
        if order.source == "teardown":
            d = _tl().read_note(None, order.about or None)
            return ("", "") if d.get("error") else (d.get("markdown") or "", d.get("label") or "a teardown")
        n = (_find_note(order.about) if order.about else None) or next(iter(_retrieve(order.about or order.text, 3)), None)
        return (_read_note(str(n.get("id") or "")) or str(n.get("p") or ""), str(n.get("label") or order.about)) if n else ("", "")
    except Exception as e:  # noqa: BLE001 - without its material it is still a film
        sys.stderr.write(f"[video] no material: {e}\n")
        return "", ""


def _corpus():
    """Every note as a star: its file, its name, its group and its number in the galaxy."""
    try:
        return [{"id": n.get("path"), "label": n["label"], "g": n.get("group"), "_idx": n["id"]} for n in _srv().INDEX.get()]
    except Exception as e:  # noqa: BLE001 - a film is not lost because the index can't be read
        sys.stderr.write(f"[video] no index: {e}\n")
        return []


def _new_star(rel):
    """The note is written: index again -> its number, or None. The film is finished either way."""
    try:
        with _INDEXING:
            _srv().rebuild_index()
    except Exception as e:  # noqa: BLE001
        sys.stderr.write(f"[video] the index was not renewed: {e}\n")
    return next((n["_idx"] for n in _corpus() if n["id"] == rel), None)


def _retrieve(words, most):
    """The notes that fit the words best, the best one first."""
    try:
        notes = _srv().INDEX.get()
        return [{"id": notes[i].get("path"), "label": notes[i]["label"]} for i in _srv().retrieve(str(words or ""), notes)[:most]]
    except Exception as e:  # noqa: BLE001
        sys.stderr.write(f"[video] nothing found: {e}\n")
        return []


def _find_note(hint):
    words = [w for w in wordcut.words(hint, fold=False) if wordcut.long_enough(w)]
    best, score = None, 0
    for n in _corpus():
        hay = str(n.get("label") or "").lower()
        s = sum(1 for w in words if w in hay)
        if s > score:
            best, score = n, s
    return best


def _announce(prompt, otherwise):
    try:
        text, err = _ask("You are Jarvis, a dry, impeccably polite British butler. Reply with one short spoken sentence and nothing else.", prompt, 80)
        text = re.sub(r"\s+", " ", (text or "").strip().strip('"'))
        return text[:220] if (text and not err and len(text) > 8) else otherwise
    except Exception:  # noqa: BLE001
        return otherwise


# ---------------------------------------------------------------- keeping a film: data/videos/ and a note
ABOUT = """# HyperFrames

[HyperFrames](https://github.com/heygen-com/hyperframes) (Apache-2.0, npm `hyperframes`) turns a web page into a film: it sets the page's clock to a moment, takes a picture in a
hidden Chrome, goes on to the next moment, and lets FFmpeg join the pictures. The same page always gives the same film, and no model generates any of the pictures.

**Here** it is the engine of [[Jarvis]]'s Studio. Say "make me a 20 second ad for my bakery": the household brain writes the script, the household voice reads it, an editor draws the page,
and the film is checked, rendered and kept on this server. It can also tell a note, a teardown or the past week. Version %s, in ~/.jarvis-tools/hyperframes; nothing is uploaded.

Related: [[Jarvis]]
"""
ABOUT_NOTE = "videos/HyperFrames.md"


def _about_note():
    """The note all films hang on, made with the first one -> (its star, what is new about it or None)."""
    stars = _corpus()
    star = next((n for n in stars if n.get("id") == ABOUT_NOTE or str(n.get("label") or "").strip() == "HyperFrames"), None)
    if star:
        return star, None
    path, text = os.path.join(studio.Host.notes, ABOUT_NOTE), ABOUT % studio.HF_PIN
    if not os.path.exists(path):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)
    named = [n for n in stars if re.match(r"jarvis\b", str(n.get("label") or ""), re.I)]
    home = next((n for n in named if n.get("g") == "concept"), named[0] if named else {})
    idx = _new_star(ABOUT_NOTE)
    return {"id": ABOUT_NOTE, "label": "HyperFrames", "_idx": idx}, {"label": "HyperFrames", "rel": ABOUT_NOTE, "idx": idx, "group": "concept", "text": "Turns a web page into a film. The Studio's engine.",
                                                                     "anchor_idx": home.get("_idx"), "anchor_label": home.get("label")}


def _file_name(title):
    return re.sub(r"[^a-z0-9]+", "-", str(title or "").lower()).strip("-")[:40] or "video"


def keep(film):
    """A finished studio.Film: copied out of its mission's folder, which is tidied some day, with a note that says how it came about."""
    title, script, facts = film.lines["title"], film.lines["lines"], film.facts
    star, concept = _about_note()
    folder, notes = videos_dir(), os.path.join(studio.Host.notes, "videos")
    os.makedirs(folder, exist_ok=True)
    os.makedirs(notes, exist_ok=True)
    first = f"{_file_name(title)}-{time.strftime('%Y-%m-%d')}"
    name = next(n for n in itertools.chain([first], (f"{first}-{i}" for i in itertools.count(2)))
                if not os.path.exists(os.path.join(folder, n + ".mp4")) and not os.path.exists(os.path.join(notes, n + ".md")))
    path = os.path.join(folder, name + ".mp4")
    shutil.copyfile(film.film, path)
    if film.poster:
        shutil.copyfile(film.poster, os.path.join(folder, name + ".jpg"))
    label, (width, height) = f"Video · {title}", film.size
    text = [f"# {label}", "", f"Made {time.strftime('%Y-%m-%d %H:%M')} by [[Jarvis]] with [[HyperFrames]] {studio.HF_PIN}: {facts.get('width', width)}x{facts.get('height', height)}, "
            f"{facts.get('duration') or 0:.1f} s, {'spoken by ' + film.voice if film.spoken else 'without a voice'}", f"Asked: {film.order.text}", "",
            f"[Play the video](/video/file/{film.mid}) or say \"play the {title.lower()} video\"", ""]
    text += [f"> {film.lines['look']}", ""] if film.lines["look"] else []
    text += ["## Script", "", *(f"{n}. {ln['say']}" for n, ln in enumerate(script, 1)), "", "Related: [[HyperFrames]] · [[Jarvis]]", ""]
    rel = f"videos/{name}.md"
    with open(os.path.join(studio.Host.notes, rel), "w", encoding="utf-8") as f:
        f.write("\n".join(text))
    idx = _new_star(rel)
    sys.stderr.write(f"[video] made: {title} -> {rel}\n")
    return {"label": label, "rel": rel, "idx": idx, "path": path, "concept": concept, "anchor_idx": star.get("_idx")}


# ---------------------------------------------------------------- the editor worker
REFS = (("skills", "hyperframes", "references", "format.md"), ("skills", "hyperframes", "references", "motion.md"), ("docs", "data-attributes.md"), ("docs", "troubleshooting.md"))


def _refs():
    """HyperFrames' own notes on its format, as far as they are installed."""
    return [p for p in (os.path.join(studio.HOME, "node_modules", "hyperframes", "dist", *rel) for rel in REFS) if os.path.isfile(p)]


def _refs_into(cwd):
    """...copied into the film's folder, because the editor cannot read anything outside of it."""
    for path in _refs():
        try:
            os.makedirs(os.path.join(cwd, "refs"), exist_ok=True)
            shutil.copyfile(path, os.path.join(cwd, "refs", os.path.basename(path)))
        except OSError:
            pass


def _ref_names():
    names = [f"refs/{os.path.basename(p)}" for p in _refs()] if _ml().opencode_bin() else []
    return ", ".join(names) or "nothing here, go by the rules above"


def _sha(path):
    try:
        return hashlib.sha256(open(path, "rb").read()).hexdigest()
    except OSError:
        return ""


def _one_shot(mid, agent, prompt, cwd, fix=False):
    """No hands: the brain writes the whole page in one answer and Python saves it."""
    ml = _ml()
    idx = os.path.join(cwd, "index.html")
    try:
        html = open(idx, encoding="utf-8").read()
    except OSError:
        return None, "no index.html to work from"
    name, b, err = _brain((ml.get(mid) or {}).get("person"))
    if err:
        return None, err
    ml.emit(mid, agent, "spawn", "writing the page in one answer")
    ask = prompt + (ONESHOT_FIX if fix else ONESHOT).replace("{html}", html[:30000])
    text, res = brainstream.ask(b, "You write complete, valid HTML files. Output exactly what is asked and nothing else.", ask,
                                max_tokens=16000, timeout=900, reason=f"brain {name}: studio editor", name=name, temperature=0.5,
                                local_max=int(b.get("max_output") or conf().get("local_max_tokens") or brainstream.LOCAL_MAX_TOKENS))
    m = re.search(r"```html\s*\n(.*?)```", text or "", re.S | re.I) or re.search(r"(<!doctype html.*</html>)", text or "", re.S | re.I)
    if not m:
        if res.get("stop") == "max_tokens":
            return None, "the page was too long for this brain's answer; a shorter video will fit"
        return None, res.get("error") or "the brain did not return a page"
    new = m.group(1).strip()
    if "<audio" in html and "<audio" not in new:
        return None, "the brain dropped the narration tags; kept the page as it was"
    with open(idx, "w", encoding="utf-8") as f:
        f.write(new + "\n")
    ml.emit(mid, agent, "write", "wrote index.html")
    return "wrote the film", None


def editor(mid, prompt, cwd, timeout, hook=None, fix=False):
    """Have the film drawn (or repaired: fix) in cwd/index.html -> (what it said, error)."""
    ml, agent = _ml(), "EDITOR"
    idx = os.path.join(cwd, "index.html")
    before = _sha(idx)
    out = err = None
    if ml.opencode_bin():
        _refs_into(cwd)
        out, err = ml.run_worker(mid, agent, prompt, cwd, int(timeout), hands=True, hook=hook)
        if (ml.get(mid) or {}).get("status") == "cancelled":
            return out, err
        if _sha(idx) != before:
            return out, err
        ml.emit(mid, agent, "error", "the worker left the page untouched; asking the brain for the whole page instead")
    out2, err2 = _one_shot(mid, agent, prompt, cwd, fix=fix)
    if out2 and hook:
        try:
            hook("write", "index.html")
        except Exception:  # noqa: BLE001
            pass
    return (out2, None) if out2 else (out, err2 or err)


def _finish(mid, result, summary):
    result = dict(result, download=f"/video/file/{mid}?dl=1", file=_file_name(result.get("title")) + ".mp4")
    result.pop("path", None)                           # a path on the server means nothing to the page
    _ml().finish(mid, result, summary)


def run(mid):
    """The mission runner for kind "video" (registered in missions_link.RUNNERS)."""
    ml = _ml()
    ml.get(mid).setdefault("opts", {})["open"] = False                   # nothing to open on a server: the page plays it
    studio.Film(mid, types.SimpleNamespace(get=ml.get, mdir=ml.mdir, emit=ml.emit, fail=ml.fail, finish=_finish, edit=editor, keep=keep, announce=_announce)).make()


def ready(cfg=None):
    try:
        return bool(studio.diag()["ready"])
    except Exception:  # noqa: BLE001
        return False


def _public(v):
    return {"ok": True, "id": v["id"], "title": v.get("title"), "url": f"/video/file/{v['id']}", "download": f"/video/file/{v['id']}?dl=1",
            "poster": f"/video/poster/{v['id']}" if v.get("poster") else None, "file": _file_name(v.get("title")) + ".mp4",
            "duration": v.get("duration"), "narrated": v.get("narrated"), "ts": v.get("ts")}


# ---------------------------------------------------------------- tools for the brain
def _t_play(cfg, person, a):
    v = studio.pick(str(a.get("which") or "")[:200])
    if not v:
        raise tools.ToolError("no video has been made yet")
    return {"ok": True, "say": "Here it is, sir.", "title": v.get("title"), "link": f"/video/file/{v['id']}",
            "link_label": "Play " + str(v.get("title") or "the video")[:40], "video": v["id"]}


def _t_status(cfg, person, a):
    d = studio.diag()
    return {"ok": True, "ready": d["ready"], "problems": d["problems"], "editor": "OpenCode" if _ml().opencode_bin() else "the brain, one answer",
            "voice": _voice_name() if _voice_bay() is not None else None,
            "videos": [{"title": v.get("title"), "seconds": v.get("duration"), "asked": v.get("brief")} for v in studio.films()[:6]]}


def _any_videos(cfg=None):
    """Asked on every chat turn (is the play tool worth offering?): the folder is read at most every few seconds."""
    if time.time() - _HAVE["t"] > 5:
        _HAVE.update(t=time.time(), any=bool(studio.films()))
    return _HAVE["any"]


tools.register("video_play", "Play a video Jarvis made ('play the video you made', 'open the bakery ad', 'play the latest video').",
               {"which": {"type": "string", "description": "words for which video; empty for the newest"}}, "read", _t_play,
               group="missions", available=_any_videos)
tools.register("video_status", "Is the Studio (video making) ready, what is missing, and which videos exist.", {}, "read", _t_status,
               group="missions")
tools.group_words("missions", r"(?:make|create|produce|render|cut|generate|put together|whip up|shoot) (?:me |us )?(?:up )?(?:an? |the |my |another )?"
                              r"(?:[\w'-]+ ){0,7}(?:videos?|reels?|shorts?|clip|ad|advert|commercial|promo|trailer|teaser|explainer|film)\b|"
                              r"turn .{3,80} into (?:an? )?(?:[\w'-]+ ){0,4}(?:video|reel|short|clip|explainer)|"
                              r"(?:play|open|watch|show me) (?:the |my |that )?(?:[\w'-]+ ){0,4}(?:video|reel|clip|film|ad|promo)|the studio\b")


# ---------------------------------------------------------------- module contract + routes
def boot(cfg):
    CTX["cfg"] = cfg
    CTX["port"] = int((cfg.get("server") or {}).get("port", 4700))
    os.makedirs(videos_dir(), exist_ok=True)
    ml = _ml()
    if conf(cfg).get("home"):                           # an install somewhere else (a family shares the hub's one)
        studio.HOME = os.path.expanduser(str(conf(cfg)["home"]))
    studio.refs = _ref_names
    for name, what in {"cfg": cfg, "state": os.path.join(tools.DATA, "hyperframes"), "notes": _srv().notes_root(cfg), "missions": ml.MISSIONS_DIR, "ask": _ask, "speak": _synth,
                       "voice_name": _voice_name, "fonts": installed_fonts, "material": _material}.items():
        setattr(studio.Host, name, staticmethod(what) if callable(what) else what)
    d = studio.diag()
    print("  studio: " + (f"ready (HyperFrames {d['version']}, editor: {'OpenCode' if ml.opencode_bin() else 'the brain in one answer'})"
                           if d["ready"] else "not ready: " + "; ".join(d["problems"])[:200]), flush=True)


def status(cfg):
    try:
        d = studio.diag()
    except Exception as e:  # noqa: BLE001
        return {"ready": False, "problems": [str(e)[:120]]}
    return {"ready": d["ready"], "problems": d["problems"], "hyperframes": d.get("version"), "pinned": d.get("pinned"),
            "videos": len(studio.films()), "voice": _voice_bay() is not None}


def _send_media(handler, path, ctype, download=None):
    """An MP4 or its poster, with HTTP Range (a <video> cannot seek without it)."""
    n = os.path.getsize(path)
    rng = re.match(r"bytes=(\d*)-(\d*)$", handler.headers.get("Range") or "")
    start, end, code = 0, n - 1, 200
    if rng and (rng.group(1) or rng.group(2)):
        start = int(rng.group(1)) if rng.group(1) else max(0, n - int(rng.group(2)))
        end = min(int(rng.group(2)), n - 1) if (rng.group(1) and rng.group(2)) else n - 1
        if start > end or start >= n:
            handler.send_response(416)
            handler.send_header("Content-Range", f"bytes */{n}")
            handler.send_header("Content-Length", "0")
            handler.end_headers()
            return True
        code = 206
    with open(path, "rb") as f:
        f.seek(start)
        chunk = f.read(end - start + 1)
    try:
        handler.send_response(code)
        handler.send_header("Content-Type", ctype)
        handler.send_header("Accept-Ranges", "bytes")
        if code == 206:
            handler.send_header("Content-Range", f"bytes {start}-{end}/{n}")
        if download:
            handler.send_header("Content-Disposition", f'attachment; filename="{download}"')
        handler.send_header("Content-Length", str(len(chunk)))
        handler.end_headers()
        handler.wfile.write(chunk)
    except (BrokenPipeError, ConnectionResetError):
        pass                                           # media clients abort ranges all the time
    return True


def handle(handler, method, raw_path, payload):
    path = raw_path.split("?")[0]
    if not path.startswith("/video/"):
        return False
    p = payload or {}
    m = re.match(r"^/video/(file|poster)/([a-f0-9]{6,16})$", path)
    if method == "GET" and m:
        v = studio.pick(mid=m.group(2))
        fp = (v or {}).get("path") if m.group(1) == "file" else None
        if v and m.group(1) == "poster":
            fp = os.path.splitext(v.get("path") or "")[0] + ".jpg"
        base = os.path.realpath(videos_dir())
        if not fp or not os.path.realpath(fp).startswith(base + os.sep) or not os.path.isfile(fp):
            handler._json({"error": "no such video"}, 404)
            return True
        q = urllib.parse.parse_qs(urllib.parse.urlsplit(raw_path).query)
        return _send_media(handler, fp, "video/mp4" if m.group(1) == "file" else "image/jpeg",
                           download=_public(v)["file"] if (q.get("dl") and m.group(1) == "file") else None)
    if method == "POST" and path == "/video/play":
        v = studio.pick(str(p.get("hint") or "")[:200], re.sub(r"[^a-f0-9]", "", str(p.get("id") or "")) or None)
        if not v:
            handler._json({"error": "I haven't made a video yet, sir."}, 404)
        else:
            handler._json(_public(v))
        return True
    if method == "GET" and path == "/video/smoke":            # preflight: a 1.5 s silent film through the real checker and renderer
        handler._json(studio.smoke(1.5))
        return True
    if method == "GET" and path == "/video/diag":
        handler._json(dict(studio.diag(), editor="opencode" if _ml().opencode_bin() else "one-shot"))
        return True
    return False
