#!/usr/bin/env python3
"""UPDATE: "Jarvis, is there an update?" · "update yourself" · "go back to the version before" (1.7.0).

Jarvis cannot update itself and is not given the means to: it runs as its own unprivileged user, cannot become root,
cannot see the git clone and holds no key for the repo. What it can do is ASK. A request is an empty file in this
Jarvis's own folder (update/check, update/update, update/rollback); a systemd path unit that only root can change is
watching for it and starts deploy/self_update.py as root, which pulls, installs, checks, and goes back by itself when
the new version is worse. Nothing written here is read as a command there: the request is the file's name.

Off until switched on (sudo ./deploy/install.sh --self-update, from the git clone). Then:
  check_update      (read)    asks root to look at GitHub; says the version here, the newest, and what is new
  self_update       (secure)  asks first, always; then asks root to update. Jarvis restarts during it and, once the
                              result is in, tells the person who asked (the Jarvis app, else the Home Assistant app,
                              and the next time they ask)
  rollback_update   (secure)  asks first; one step back, to the version before the last update
  update_report     (read)    "how did the update go?" (1.9.0): whether the last update completed, with or without
                              errors, or was put back and why; or that one is still running. From root's history.json,
                              so it is the same answer for whoever asks, whenever they ask
Grown-ups only: a child's Jarvis is not offered these, and root does not watch a child's folder anyway.

What happened is in /var/lib/jarvis-update/ (root writes it, everyone may read it): status.json is the last request of
any kind, history.json the last few updates and roll-backs that finished.
Setup and the small print: deploy/sections/UPDATE.md.
"""
import json
import os
import sys
import threading
import time

import hub_home
import hub_names
import tools

STATE_DIR = os.environ.get("JARVIS_UPDATE_STATE") or hub_names.UPDATE_STATE
REQ_DIR = hub_home.kept("update")
PENDING = "update-pending.json"               # data/: who asked for the update that is running, so they hear how it went
WAIT_CHECK = 60                               # seconds for root to answer "is there an update?" (a git fetch)
WAIT_LOOK = 25                                # the same look, before asking "shall I update?"
WAIT_START = 20                               # seconds to see the update start (or be refused) before answering
WATCH_FOR = 3 * 3600                          # after a restart, how long to wait for the result of an update in progress
DONE = ("updated", "rolled_back", "failed", "current")
STATE = {"cfg": None, "watching": False, "last_told": None}


def _version():
    try:
        with open(os.path.join(tools.ROOT, "VERSION"), encoding="utf-8") as f:
            return f.read().strip().split("\n")[0][:20] or "?"
    except OSError:
        return "?"


def read_status():
    try:
        with open(os.path.join(STATE_DIR, "status.json"), encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def is_child(cfg):
    return str(((cfg or {}).get("owner") or {}).get("role") or "").lower() == "child"


def enabled(cfg=None):
    """Someone is listening: root's status file is there and so is this Jarvis's request folder (setup_update.py makes
    both, the folder only for a grown-up)."""
    return os.path.isfile(os.path.join(STATE_DIR, "status.json")) and os.path.isdir(REQ_DIR) and not is_child(cfg)


def _off_error():
    return tools.ToolError("Updating by voice isn't switched on. On the server, from the git clone: sudo ./deploy/install.sh --self-update")


def _ask(kind):
    """Leave the request and return the id of the status that was current, so the answer can be told from the old one."""
    before = read_status().get("id")
    p = os.path.join(REQ_DIR, kind)
    with open(p + ".tmp", "w", encoding="utf-8") as f:
        f.write(time.strftime("%Y-%m-%d %H:%M:%S") + "\n")      # (for a person looking; root never reads it)
    os.replace(p + ".tmp", p)
    return before


def _wait(before, seconds, until):
    end = time.time() + seconds
    while time.time() < end:
        s = read_status()
        if s.get("id") and s.get("id") != before and until(s):
            return s
        time.sleep(0.4)
    return None


def _busy():
    s = read_status()
    if s.get("kind") in ("update", "rollback") and not s.get("result") and time.time() - float(s.get("at") or 0) < 2 * 3600:
        return s
    return None


def _notes(s, limit=2500):
    n = str(s.get("notes") or "").strip()
    return n[:limit] + ("\n…" if len(n) > limit else "")


# ---------------------------------------------------------------- the tools
def _check(cfg, person, a):
    if not enabled(cfg):
        last = _last_line()
        return {"ok": True, "version": _version(), "can_update_by_voice": False,
                "say": f"I'm on version {_version()}, sir. Checking for a newer one isn't switched on: that is one command on the server "
                       "(sudo ./deploy/install.sh --self-update)." + (f" {last}" if last else "")}
    busy = _busy()
    if busy:
        return {"ok": True, "version": _version(), "in_progress": busy.get("stage"), "say": f"An update is running right now, sir ({busy.get('stage') or 'starting'})."}
    s = _wait(_ask("check"), WAIT_CHECK, lambda x: x.get("kind") == "check")
    if not s:
        raise tools.ToolError("the updater on the server did not answer in a minute (sudo systemctl status " + hub_names.BASE + "-update.path)")
    if s.get("result") == "failed":
        raise tools.ToolError("I could not look: " + str(s.get("error"))[:300])
    out = {"ok": True, "version": s.get("installed") or _version(), "newest": s.get("newest"), "update_available": bool(s.get("available")),
           "commits_behind": s.get("behind")}
    if s.get("blocked"):
        out["cannot_update_because"] = s["blocked"]
    if s.get("available"):
        out["whats_new"] = _notes(s)
        out["note"] = "Tell sir briefly what is new (two or three plain sentences from whats_new), then ask whether to update. Do NOT call self_update unless he says so."
    else:
        out["say"] = f"I'm on version {out['version']}, sir, and that is the newest."
    return out


def _update(cfg, person, a):
    if not enabled(cfg):
        raise _off_error()
    busy = _busy()
    if busy:
        return {"ok": True, "say": f"An update is already running, sir ({busy.get('stage') or 'starting'}). I'll tell you how it went."}
    was = _version()
    tools.save_json(PENDING, {"person": person, "at": time.time(), "kind": "update", "was": was}, private=True)
    s = _wait(_ask("update"), WAIT_START, lambda x: x.get("kind") == "update" and (x.get("result") or x.get("stage") in ("installing", "going back")))
    if s and s.get("result") == "current":
        _forget_pending()
        return {"ok": True, "version": was, "say": f"I'm already on the newest version, sir: {was}."}
    if s and s.get("result") == "failed":
        _forget_pending()
        raise tools.ToolError("I could not start the update: " + str(s.get("error"))[:300])
    _watch()
    to = (s or {}).get("to")
    return {"ok": True, "updating": True, "from": was, "to": to,
            "say": (f"Updating from {was} to {to} now, sir." if to and to != "?" else "Updating now, sir.")
                   + " I'll be away for a few minutes, and I'll tell you how it went when I'm back."}


def _worth_asking(cfg, person, a):
    """Before "shall I update?": when there is nothing newer, say so and ask nothing. None: ask."""
    if not enabled(cfg):
        return None
    if _busy():
        return _update(cfg, person, a)                       # one is running already: it only says so
    s = _wait(_ask("check"), WAIT_LOOK, lambda x: x.get("kind") == "check")
    if s and s.get("result") != "failed" and s.get("available") is False:
        v = s.get("installed") or _version()
        return {"ok": True, "version": v, "say": f"I'm already on the newest version, sir: {v}. Nothing to install."}
    return None


def _rollback(cfg, person, a):
    if not enabled(cfg):
        raise _off_error()
    busy = _busy()
    if busy:
        raise tools.ToolError(f"an update is running right now ({busy.get('stage') or 'starting'}); ask again when it has finished")
    was = _version()
    tools.save_json(PENDING, {"person": person, "at": time.time(), "kind": "rollback", "was": was}, private=True)
    s = _wait(_ask("rollback"), WAIT_START, lambda x: x.get("kind") == "rollback" and (x.get("result") or x.get("stage") == "going back"))
    if s and s.get("result") in ("failed", "current"):
        _forget_pending()
        if s["result"] == "current":
            return {"ok": True, "say": f"I'm already on the earlier version, sir: {was}."}
        raise tools.ToolError(str(s.get("error"))[:300])
    _watch()
    return {"ok": True, "say": "Going back to the version before the last update, sir. I'll be away for a few minutes, and I'll tell you when it's done."}


def _available(cfg):
    return not is_child(cfg)                    # offered to grown-ups even when off, so "is there an update?" gets a real answer


tools.register("check_update", "Which version Jarvis is on, whether a newer one is on GitHub, and what is new in it. Use for 'is there an update', "
               "'what version are you', 'what's new'. Installs nothing.", {}, "read", _check, available=_available, group="update")
tools.register("self_update", "Update Jarvis itself to the newest version from GitHub (the server installs it; Jarvis restarts and is away for a few "
               "minutes). Only when sir asks for the update itself.", {}, "secure", _update,
               available=lambda cfg: enabled(cfg), group="update", before=_worth_asking,
               summary=lambda a: "Update myself to the newest version? I'll restart and be away for a few minutes; if the new version is worse, the server puts the old one back.")
tools.register("rollback_update", "Go back to the version of Jarvis from before the last update (one step; the server installs it and Jarvis restarts).",
               {}, "secure", _rollback, available=lambda cfg: enabled(cfg), group="update",
               summary=lambda a: "Go back to the version from before the last update? I'll restart and be away for a few minutes.")
tools.group_words("update", r"update (?:yourself|jarvis|available|now)|upgrade (?:yourself|jarvis)|(?:is there|are there|any|check for|software|an) updates?|"
                            r"new(?:er|est)? version|(?:what|which) version|your version|self.?update|roll(?:ing)? ?back|previous version|version before|"
                            r"what'?s new|changelog|release notes")


# ---------------------------------------------------------------- telling the person who asked how it went
def read_history():
    """The last few updates and roll-backs that finished, newest first (root's history.json, from 1.9.0's updater)."""
    try:
        with open(os.path.join(STATE_DIR, "history.json"), encoding="utf-8") as f:
            d = json.load(f)
        return [x for x in d if isinstance(x, dict)] if isinstance(d, list) else []
    except (OSError, ValueError):
        return []


def last_update():
    """The last update or roll-back that finished, or None. history.json when the updater keeps one; else status.json
    while it still shows an update (an updater from 1.7 or 1.8 keeps no history, and the next "is there an update?"
    replaces status.json)."""
    h = read_history()
    s = read_status()
    if s.get("kind") in ("update", "rollback") and s.get("result") in ("updated", "rolled_back", "failed"):
        if not h or float(s.get("at") or 0) > float(h[0].get("at") or 0):
            return s
    return h[0] if h else None


def when_words(t, now=None):
    """'today at 9:02 AM', 'yesterday at 6:40 PM', 'on November 18 at 7:15 AM' (the server's clock)."""
    try:
        t = float(t)
    except (TypeError, ValueError):
        return ""
    lt, ln = time.localtime(t), time.localtime(now or time.time())
    clock = time.strftime("%I:%M %p", lt).lstrip("0")
    days = (time.mktime((ln.tm_year, ln.tm_mon, ln.tm_mday, 0, 0, 0, 0, 0, -1)) - time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday, 0, 0, 0, 0, 0, -1))) / 86400
    if round(days) == 0:
        return f"today at {clock}"
    if round(days) == 1:
        return f"yesterday at {clock}"
    return "on " + time.strftime("%B ", lt) + str(lt.tm_mday) + f" at {clock}"


def _took(s):
    try:
        sec = float(s.get("took"))
    except (TypeError, ValueError):
        return ""
    return " It took under a minute." if sec < 50 else f" It took about {max(1, round(sec / 60))} minute{'s' if round(sec / 60) > 1 else ''}."


def _health(s, on=None):
    """Preflight's count after the update, and what is failing or warning, by name."""
    pf = s.get("preflight") or {}
    if not pf:
        return " Preflight left no result, so I can't say more about how it is running."
    out = f" Preflight{' on ' + on if on else ''}: {pf.get('pass', 0)} pass, {pf.get('fail', 0)} fail, {pf.get('warn', 0)} warn."
    if pf.get("failed"):
        out += " Failing: " + "; ".join(pf["failed"][:4]) + "."
        before = set(s.get("failing_before") or [])
        if before and set(pf["failed"]) <= before:
            out += " That was already failing before the update, so it is not the new version's doing."
    if pf.get("warned"):
        out += " Warning: " + "; ".join(pf["warned"][:3]) + "."
    return out


def result_line(s, was=None, when=False):
    """A finished update in plain sentences, from root's record: did it complete, with or without errors, or was the old
    version put back and why. None while it is still running. `when` adds the day and time (for "how did it go?")."""
    r = s.get("result")
    at = f" It finished {when_words(s.get('at'))}." if when and when_words(s.get("at")) else ""
    pf = s.get("preflight") or {}
    if r == "updated":
        clean = bool(pf) and not pf.get("fail")
        head = "The update completed, sir, with no errors" if clean else "The update completed, sir"
        return f"{head}: I'm on version {s.get('now') or s.get('to')} (was {s.get('was') or was or '?'})." + at + _took(s) + _health(s)
    if r == "rolled_back" and s.get("asked"):
        return f"That completed, sir: I'm back on version {s.get('now')}, as you asked (I was on {s.get('tried')})." + at + _health(s)
    if r == "rolled_back":
        return (f"The update did not complete, sir: the update to {s.get('tried')} did not hold, so the server put version {s.get('now')} back. "
                f"Why: {str(s.get('reason')).rstrip('.')[:300]}." + at + _health(s, on=str(s.get("now") or "")))
    if r == "failed":
        return f"The update did not work, sir: {str(s.get('error')).rstrip('.')[:400]}." + at + f" I'm on version {_version()}."
    if r == "current":
        return f"There was nothing to update, sir: I'm on version {s.get('installed') or s.get('now') or _version()}, the newest."
    return None


def _report(cfg, person, a):
    """"How did the update go?" An update that is running; else the last one that finished; else that there has been none."""
    busy = _busy()
    if busy:
        to = f" version {busy['to']}" if busy.get("to") and busy.get("to") != "?" else ""
        mins = max(0, round((time.time() - float(busy.get("started") or busy.get("at") or time.time())) / 60))
        stage = {"looking": "checking GitHub", "installing": "installing" + to, "going back": "putting the earlier version back"}.get(busy.get("stage"), "starting")
        return {"ok": True, "state": "running", "stage": busy.get("stage"), "version": _version(),
                "say": f"It is still running, sir: {stage}" + (f", {mins} minute{'s' if mins != 1 else ''} in" if mins else "") + ". I'll tell you when it is done."}
    s = last_update()
    if not s:
        told = STATE.get("last_told") or tools.load_json("update-told.json", None)
        if told and told.get("text"):               # (an older updater's result, kept by the Jarvis that asked for it)
            return {"ok": True, "state": "finished", "version": _version(), "say": told["text"] + f" That was {when_words(told.get('t'))}."}
        return {"ok": True, "state": "none", "version": _version(),
                "say": f"No update has been run by voice yet, sir. I'm on version {_version()}."
                       + ("" if enabled(cfg) else " Updating by voice isn't switched on.")}
    pf = s.get("preflight") or {}
    return {"ok": True, "state": "finished", "result": s.get("result"), "completed": s.get("result") == "updated" or bool(s.get("asked")),
            "rolled_back": s.get("result") == "rolled_back", "errors": int(pf.get("fail") or 0) if pf else None, "warnings": int(pf.get("warn") or 0) if pf else None,
            "version": _version(), "from": s.get("was") or s.get("tried"), "to": s.get("now") or s.get("to"), "when": when_words(s.get("at")),
            "reason": s.get("reason") or s.get("error"), "failing_checks": pf.get("failed") or [], "warning_checks": pf.get("warned") or [],
            "say": result_line(s, when=True),
            "note": "Tell sir, in two or three sentences: whether it completed or was put back; the versions; errors or none; and NAME each "
                    "failing or warning check (never just a count when the names are given). End with a full stop, not with a tag in brackets."}


tools.register("update_report", "How the last update of Jarvis itself went: whether it completed, with or without errors, or the old version had to be "
               "put back and why; or that an update is still running. Use for 'how did the update go', 'did the update work', 'did you update', "
               "'was the update rolled back'. Changes nothing.", {}, "read", _report, available=lambda cfg: not is_child(cfg), group="update")
tools.group_words("update", r"(?:how|did|has|was|is) (?:the|that|your|my|this) (?:last |latest )?(?:update|upgrade)|update (?:go|went|work|finish|complete|fail|status|report|result)|"
                            r"last update|did you update|finished updating|done updating|rolled back")


def _last_line():
    s = last_update()
    return ("Last update, " + when_words(s.get("at")) + ": " + (result_line(s) or "")) if s else ""


def _forget_pending():
    try:
        os.unlink(os.path.join(tools.DATA, PENDING))
    except OSError:
        pass


def _tell(cfg, person, text):
    """The Jarvis app when this person has it (it also joins the conversation there), else the Home Assistant app. The
    line is kept for the next question too (the context hook below), so it is heard even with no phone set up."""
    STATE["last_told"] = {"person": person, "text": text, "t": time.time(), "said": False}
    tools.save_json("update-told.json", STATE["last_told"], private=True)
    for mod, how in (("app_link", lambda m: person and m.post(cfg, person, text, "Jarvis update", source="update")[1]),      # (2.1.1: in the conversation, phone or not)
                     ("notify_link", lambda m: m.ready(cfg) and (m.push(cfg, person, text, "Jarvis update") or True))):
        try:
            m = sys.modules.get(mod)
            if m is not None and how(m):
                return mod
        except Exception as e:  # noqa: BLE001
            sys.stderr.write(f"[update] could not reach {person} through {mod}: {str(e)[:160]}\n")
    return None


def _watch():
    """Wait (in the background) for the update this Jarvis asked for to finish, then tell the person who asked. Jarvis is
    restarted in the middle of an update, so this starts again at boot for as long as data/update-pending.json is there."""
    if STATE["watching"]:
        return
    STATE["watching"] = True

    def run():
        try:
            end = time.time() + WATCH_FOR
            while time.time() < end:
                p = tools.load_json(PENDING, None)
                if not p:
                    return
                s = read_status()
                if s.get("kind") == p.get("kind") and s.get("result") in DONE and float(s.get("at") or 0) >= float(p.get("at") or 0) - 5:
                    line = result_line(s, p.get("was"))
                    _forget_pending()
                    how = _tell(STATE["cfg"] or {}, p.get("person") or "", line)
                    print(f"  update: {s.get('result')}; told {p.get('person')} ({how or 'at the next question'})", flush=True)
                    return
                time.sleep(3)
            _forget_pending()
        finally:
            STATE["watching"] = False

    threading.Thread(target=run, daemon=True, name="update: watch").start()


def _context(cfg, person, question):
    """The result of the last update, once, with this person's next question after it finished (so it is heard on the
    page too, and by someone with no phone set up)."""
    t = STATE["last_told"]
    if not t or t.get("said") or t.get("person") != person or time.time() - t["t"] > 24 * 3600:
        return ""
    t["said"] = True
    tools.save_json("update-told.json", t, private=True)
    return ("[While sir was away, the update he asked for finished. Tell him this first, in one or two sentences, then answer him: "
            + t["text"] + "]")


tools.HOOKS["context"].append(_context)


def boot(cfg):
    STATE["cfg"] = cfg
    STATE["last_told"] = tools.load_json("update-told.json", None)
    if tools.load_json(PENDING, None):
        _watch()
    print("  update: " + (f"by voice is on (version {_version()})" if enabled(cfg) else "by voice is off (sudo ./deploy/install.sh --self-update)"), flush=True)


def status(cfg):
    s = read_status()
    return {"enabled": enabled(cfg), "version": _version(),
            "last": {"kind": s.get("kind"), "result": s.get("result"), "stage": s.get("stage")} if s.get("kind") in ("update", "rollback") else None}
