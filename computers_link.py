#!/usr/bin/env python3
"""COMPUTERS: screen takeover of any paired Mac or Windows PC, from Jarvis on the hub.

  each computer runs the small Jarvis Hands agent (agent/jarvis_hands_agent.py, served here as an installer):
      GET /agent/download?os=mac       -> "Jarvis Hands (Mac).zip"      (Jarvis Hands.command + Uninstall)
      GET /agent/download?os=windows   -> "Jarvis Hands (Windows).zip"  (Install Jarvis Hands.cmd + .ps1 + Uninstall)
  the agent says hello, both sides show the same 6-digit code, an allowed person says yes ("pair Study-Mac"):
      POST /api/computers/hello, /api/computers/reveal (from agents)   GET /api/computers/check?id= (agent polling)
      GET /api/computers (the Tools panel)   POST /api/computers/pair | /api/computers/unpair {id, person, confirm}
  then "take the wheel and ..." drives the computer the request came from (or the one named), through
  hands_link's loop and laws, with ONE shared GUI model (config "hands").

Pairing and every later request are cryptographically bound to the agent (see the agent's docstring): the secret is
agreed by Diffie-Hellman and never sent; requests are HMAC-signed; responses are signed back. Tokens live in
data/computers.json (chmod 600). DH secrets of a pairing in progress are kept in memory only.
"""
import importlib.util
import io as _io
import json
import os
import re
import sys
import secrets
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile

import hands_link as HL
import languard
import tools

ROOT = os.path.dirname(os.path.abspath(__file__))
AGENT_PATH = os.path.join(ROOT, "agent", "jarvis_hands_agent.py")
_spec = importlib.util.spec_from_file_location("jarvis_hands_agent", AGENT_PATH)
A = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(A)                        # the crypto is shared with the agent: one implementation

STORE = os.path.join(tools.DATA, "computers.json")
LOCK = threading.Lock()
PENDING = {}                                       # agent id -> pairing in progress (memory only)
PENDING_TTL = 900
HELLO_LIMIT = {}                                   # ip -> [times]
STATE = {"cfg": {}, "io": None, "online": {}, "model": {"t": 0, "ok": None, "why": ""}}
ID_RE = re.compile(r"^[0-9a-f]{16}$")


# ---------------------------------------------------------------- the store
def load():
    try:
        with open(STORE, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def save(d):
    tmp = STORE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f, indent=1)
    os.chmod(tmp, 0o600)
    os.replace(tmp, STORE)


def paired():
    return {k: v for k, v in load().items() if v.get("token")}


def people(cfg):
    return HL.who_may(cfg)


def allowed(cfg, person):
    return str(person).lower() in [p.lower() for p in people(cfg)]


def _client_ip():
    cur = getattr(tools, "CURRENT", None)
    return getattr(cur, "client_ip", None) if cur is not None else None


# ---------------------------------------------------------------- the model (one UI-TARS for every computer)
_MODEL_REFRESH = threading.Lock()


def model_ok(cfg, fresh=False, wait=True):
    """Is the GUI model answering? Cached for 60 s. wait=False (status pages) never blocks: it returns the last answer
    and refreshes in the background, so a sleeping Mac can't stall /api/integrations."""
    m = STATE["model"]
    if not fresh and time.time() - m["t"] < 60:
        return m["ok"]
    if not wait:
        if _MODEL_REFRESH.acquire(blocking=False):
            def bg():
                try:
                    _probe_model(cfg)
                finally:
                    _MODEL_REFRESH.release()
            threading.Thread(target=bg, daemon=True, name="hands model check").start()
        return m["ok"]
    return _probe_model(cfg)


def _probe_model(cfg):
    h = HL.hcfg(cfg)
    ok, why = False, ""
    try:
        headers = {}
        if str(h.get("api_key") or "none").lower() not in ("", "none") and "PUT-" not in str(h.get("api_key")):
            headers["Authorization"] = "Bearer " + str(h["api_key"])
        req = urllib.request.Request(str(h["url"]).rstrip("/") + "/models", headers=headers)
        with languard.open_lan(req, 4, reason="hands: is the GUI model there?") as r:
            ids = [x.get("id") for x in (json.load(r).get("data") or [])]
        ok = h["model"] in ids
        why = "" if ok else f"{h['model']} is not among {ids[:6]}"
    except Exception as e:  # noqa: BLE001
        why = str(e)[:160]
    STATE["model"] = {"t": time.time(), "ok": ok, "why": why}
    return ok


# ---------------------------------------------------------------- talking to an agent
class StopRun(Exception):
    stop_run = True


class RemoteIO:
    """hands_link's screen interface, over the network to a paired agent. Every request signed, every answer checked."""

    def __init__(self, comp):
        self.c = comp
        self.base = f"http://{comp['ip']}:{int(comp.get('port') or A.DEFAULT_PORT)}"
        self.token = comp["token"]
        info = self.call("GET", "/info")
        self.os = info.get("os") or "mac"
        self.pts = tuple(int(v) for v in info["points"])
        self.px = tuple(int(v) for v in info.get("pixels") or self.pts)
        if not info.get("closeup"):
            self.closeup = None                      # an older agent, or a Mac app from before 0.6: whole pictures only
        self.no_screen_hint = (f"I can't see {comp['name']}'s screen, sir. "
                               + ("Turn on Screen Recording for Python there (System Settings > Privacy & Security), and "
                                  "make sure its display is awake." if self.os == "mac" else "Make sure it is unlocked and awake."))
        _touch(comp["id"], screen=list(info.get("points") or []), os=self.os)

    def call(self, method, path, body=None, timeout=25):
        data = json.dumps(body).encode() if body is not None else b""
        t, n = int(time.time()), secrets.token_hex(12)
        headers = {"X-Jarvis-Auth": f"t={t},n={n},s={A.sign(self.token, method, path, t, n, data)}",
                   "Content-Type": "application/json"}
        req = urllib.request.Request(self.base + path, data=data if method == "POST" else None, headers=headers, method=method)
        try:
            with languard.open_lan(req, timeout, reason=f"hands: {self.c['name']} {path}") as r:
                raw, sig, code = r.read(), r.headers.get("X-Jarvis-Sig"), r.status
        except urllib.error.HTTPError as e:
            raw, sig, code = e.read(), e.headers.get("X-Jarvis-Sig"), e.code
        except Exception as e:  # noqa: BLE001
            raise StopRun(f"I can't reach {self.c['name']}, sir ({str(e)[:80]}). Is it on, and is Jarvis Hands running?")
        if code in (401, 403) and not sig:
            raise StopRun(f"{self.c['name']} refused me ({json.loads(raw or b'{}').get('error', code)}). Pair it again, sir.")
        if not sig or not A.hmac.compare_digest(sig, A.sign_response(self.token, n, raw)):
            raise StopRun(f"{self.c['name']}'s answer wasn't signed properly, so I've stopped.")
        d = json.loads(raw or b"{}")
        if code == 409 and d.get("hands_off"):
            raise StopRun(d.get("error") or "You've taken the wheel, sir.")
        if code >= 400:
            if path == "/screen":
                return None
            raise RuntimeError(d.get("error") or f"HTTP {code}")
        return d

    # the interface hands_link.run uses
    def screen_points(self):
        return self.pts

    def grab(self, w, h):
        d = self.call("POST", "/screen", {"w": w, "h": h}, timeout=40)
        return (d or {}).get("b64")

    def closeup(self, w, h, x, y, wide, high):
        """A part of the screen (in points), as sharp as it really is."""
        d = self.call("POST", "/screen", {"w": w, "h": h, "part": [x, y, wide, high]}, timeout=40)
        return (d or {}).get("b64")

    def cursor(self):
        x, y = self.call("GET", "/cursor")["cursor"]
        return (float(x), float(y))

    def click_at(self, x, y, button="left", count=1):
        self.call("POST", "/act", {"action": "click", "x": x, "y": y, "button": button, "count": count})

    def move_to(self, x, y):
        self.call("POST", "/act", {"action": "move", "x": x, "y": y})

    def drag(self, x1, y1, x2, y2):
        self.call("POST", "/act", {"action": "drag", "x1": x1, "y1": y1, "x2": x2, "y2": y2})

    def type_text(self, t):
        self.call("POST", "/act", {"action": "type", "text": t})

    def press_key(self, combo):
        self.call("POST", "/act", {"action": "key", "combo": combo})

    def scroll(self, dy, dx=0):
        self.call("POST", "/act", {"action": "scroll", "dy": dy, "dx": dx})

    def open_url(self, u):
        if not re.match(r"^https?://", u or "", re.I):
            raise ValueError("only http(s) addresses")
        self.call("POST", "/act", {"action": "open_url", "url": u})

    def begin(self, task, seconds):
        STATE["io"] = self
        self.call("POST", "/session", {"seconds": seconds, "task": task[:200]})

    def end(self):
        STATE["io"] = None
        try:
            self.call("POST", "/session", {"end": True}, timeout=5)
        except Exception:  # noqa: BLE001
            pass


def _touch(cid, **kw):
    with LOCK:
        d = load()
        if cid in d:
            d[cid].update(kw, last_seen=time.time())
            save(d)


def online(comp):
    """A quick look at /pair/status (cached 15 s)."""
    c = STATE["online"].get(comp["id"])
    if c and time.time() - c[0] < 15:
        return c[1]
    ok = False
    try:
        req = urllib.request.Request(f"http://{comp['ip']}:{int(comp.get('port') or A.DEFAULT_PORT)}/pair/status")
        with languard.open_lan(req, 1.5, reason=f"hands: is {comp['name']} on?") as r:
            ok = bool(json.load(r).get("paired"))
    except Exception:  # noqa: BLE001
        ok = False
    STATE["online"][comp["id"]] = (time.time(), ok)
    if ok:
        _touch(comp["id"])
    return ok


# ---------------------------------------------------------------- which computer?
LOCAL_WORDS = ("this mac", "local", "here", "this computer")


def resolve(cfg, name=None, ip=None):
    """-> ("remote", comp) | ("local", None) | (None, reason)"""
    comps = list(paired().values())
    n = str(name or "").strip().lower()
    if n and n not in LOCAL_WORDS:
        hit = [c for c in comps if n == c["id"] or n == c["name"].lower()] or [c for c in comps if n in c["name"].lower()]
        if len(hit) == 1:
            return "remote", hit[0]
        return None, (f"I don't have a paired computer called {name}" if not hit else f"{name} matches {', '.join(c['name'] for c in hit)}")
    if ip:
        hit = [c for c in comps if c.get("ip") == ip]
        if hit:
            return "remote", hit[0]
        if HL.IS_MAC and languard.is_this_machine(ip) and HL.configured(cfg):
            return "local", None
    if HL.IS_MAC and HL.configured(cfg) and (n in LOCAL_WORDS or not comps):
        return "local", None
    if len(comps) == 1:
        return "remote", comps[0]
    if not comps:
        return None, "no computer is set up for takeover yet: say \"set up this computer\" on the computer you want me to drive"
    return None, "which computer, sir? " + ", ".join(c["name"] for c in comps)


def _target_label(cfg, a):
    kind, c = resolve(cfg, a.get("computer"), a.get("_ip"))
    return c["name"] if kind == "remote" else ("this Mac" if kind == "local" else "a computer")


# ---------------------------------------------------------------- tools
def _gate(cfg, person):
    if not allowed(cfg, person):
        raise tools.ToolError(f"only {', '.join(people(cfg))} may hand me a computer")


def _takeover(cfg, person, a):
    _gate(cfg, person)
    HL.claude_said(a)
    task = str(a.get("task") or "").strip()
    if not task:
        raise tools.ToolError("what should I do on the computer, sir?")
    kind, c = resolve(cfg, a.get("computer"), a.get("_ip"))
    if kind is None:
        raise tools.ToolError(c)
    if HL.RUN["active"]:
        raise tools.ToolError("I'm already at the wheel; say stop first")
    if kind == "local":
        claude, no = HL.claude_wanted(cfg, a)
        if no:
            raise tools.ToolError(no)
        if not HL.start(task, person, claude=claude):
            raise tools.ToolError("I'm already at the wheel; say stop first")
        return {"ok": True, "say": "Taking the wheel, sir. Say stop, or move the mouse, and I'll let go."}
    claude, no = HL.claude_wanted(cfg, a)
    if no:
        raise tools.ToolError(no)
    if not claude and not model_ok(cfg, fresh=True):
        raise tools.ToolError(f"the screen model isn't answering ({STATE['model']['why']}). Its address is hands.url in config.json")
    try:
        rio = RemoteIO(c)
    except StopRun as e:
        raise tools.ToolError(str(e))
    if not HL.start(task, person, io=rio, claude=claude):
        raise tools.ToolError("I'm already at the wheel; say stop first")
    return {"ok": True, "say": f"Taking the wheel on {c['name']}, sir. Say stop, move the mouse there, or hold Esc, and I'll let go."}


def _orders(cfg, person, a):
    _gate(cfg, person)
    return HL.change_orders(person, str(a.get("do") or "show"), str(a.get("text") or ""))


def _summary_takeover(a):
    HL.claude_said(a)
    a.setdefault("_ip", _client_ip())          # remember which device asked, for the yes that follows
    return f"take control of {_target_label(STATE['cfg'], a)}'s mouse and keyboard to: {a.get('task')}" + HL.claude_words(STATE["cfg"], a)


def _stop(cfg, person, a):
    was = HL.RUN["active"]
    HL.RUN["stop"] = True
    HL.PENDING.clear()
    rio = STATE.get("io")
    if rio:
        threading.Thread(target=rio.end, daemon=True).start()
    return {"ok": True, "say": "Hands off, sir." if was else "I wasn't at the wheel, sir."}


def _show(cfg, person, a):
    kind, c = resolve(cfg, a.get("computer"), _client_ip())
    if kind is None:
        raise tools.ToolError(c)
    if kind == "local":
        return HL.show_me(str(a.get("question") or ""))
    rio = RemoteIO(c)
    r = HL.show_me(str(a.get("question") or ""), io=rio)
    if isinstance(r, dict) and "No arrow" in str(r.get("say")):
        r["say"] = r["say"].split(" (No arrow")[0] + f" (on {c['name']})"
    return r


def _list(cfg, person, a):
    out = []
    for c in load().values():
        out.append({"name": c["name"], "os": c.get("os"), "paired": bool(c.get("token")),
                    "online": online(c) if c.get("token") else None})
    for p in PENDING.values():
        if "sas" in p:
            out.append({"name": p["name"], "os": p["os"], "paired": False, "waiting_for_pairing": True, "code": p["sas"]})
    return {"ok": True, "computers": out, "screen_model": bool(model_ok(cfg))}


def _find_pending(key):
    key = str(key or "").strip().lower()
    live = [p for p in PENDING.values() if "sas" in p and time.time() - p["t"] < PENDING_TTL]
    hit = [p for p in live if key in (p["id"], p["name"].lower())] or [p for p in live if key and key in p["name"].lower()]
    if not key and len(live) == 1:
        hit = live
    return hit[0] if len(hit) == 1 else None


def _pair_summary(a):
    p = _find_pending(a.get("computer"))
    if not p:
        return "pair a computer for screen takeover (none is waiting)"
    return (f"pair {p['name']} ({p['os']}) for screen takeover. Say yes only if its screen shows the code "
            f"{p['sas'][:3]} {p['sas'][3:]}")


def _pair(cfg, person, a):
    _gate(cfg, person)
    p = _find_pending(a.get("computer"))
    if not p:
        raise tools.ToolError("no computer is waiting to pair: run Jarvis Hands on it first")
    token = A.token_of(p["K"], p["tr"])
    with LOCK:
        d = load()
        for k in [k for k, v in d.items() if v.get("name") == p["name"] and k != p["id"]]:
            d.pop(k)                                  # the same computer re-installed: the old pairing goes
        d[p["id"]] = {"id": p["id"], "name": p["name"], "os": p["os"], "ip": p["ip"], "port": p["port"], "token": token,
                      "paired_by": person, "paired_at": time.time(), "last_seen": time.time()}
        save(d)
    PENDING.pop(p["id"], None)
    pushed = False
    try:
        req = urllib.request.Request(f"http://{p['ip']}:{p['port']}/pair/complete", method="POST",
                                     data=json.dumps({"proof": A.confirm_proof(token, p["id"])}).encode(),
                                     headers={"Content-Type": "application/json"})
        with languard.open_lan(req, 4, reason=f"hands: pair {p['name']}") as r:
            pushed = bool(json.load(r).get("paired"))
    except Exception:  # noqa: BLE001
        pushed = False                                # it picks the yes up itself within seconds (/api/computers/check)
    return {"ok": True, "say": f"{p['name']} is paired, sir. Say \"take the wheel\" from it, or name it, when you want me to drive it.",
            "pushed": pushed}


def _unpair(cfg, person, a):
    _gate(cfg, person)
    kind, c = resolve(cfg, a.get("computer"))
    if kind != "remote":
        raise tools.ToolError("which paired computer, sir?")
    try:                                              # tell the agent too (it then waits to be paired again)
        rio = object.__new__(RemoteIO)
        rio.c, rio.base, rio.token = c, f"http://{c['ip']}:{c.get('port') or A.DEFAULT_PORT}", c["token"]
        rio.call("POST", "/unpair", {}, timeout=4)
    except Exception:  # noqa: BLE001
        pass
    with LOCK:
        d = load()
        d.pop(c["id"], None)
        save(d)
    return {"ok": True, "say": f"{c['name']} is unpaired, sir; I can no longer drive it."}


HANDS_WORDS = (HL.HANDS_WORDS + r"|pair(?:ing)?|unpair|computers?|set up this (?:computer|pc|mac)|which computers|windows pc|"
               r"laptop|macbook|mac studio|mac mini|standing orders?|when(?:ever)? you (?:take over|drive|have the wheel)")


def register_tools():
    tools.group_words("hands", HANDS_WORDS)
    tools.register("computer_takeover",
                   "Take control of a computer's mouse and keyboard to do a task on screen for sir (fill in a form, click "
                   "through settings, work an app with no other tool). By default the computer sir is asking from; name "
                   "another paired computer in 'computer'. Always asks first; stops before purchases, payments and deletes; "
                   "never types passwords; lets go when sir moves the mouse, holds Esc, or says stop.",
                   {"task": {"type": "string", "description": "the task, in sir's words", "required": True},
                    "computer": {"type": "string", "description": "a paired computer's name, if not the one sir is at"},
                    "driver": {"type": "string", "description": "'claude' only when sir himself says that Claude should do it; otherwise leave it out"}},
                   "secure", _takeover, available=lambda cfg: bool(paired()) or (HL.IS_MAC and HL.configured(cfg)),
                   group="hands", summary=_summary_takeover)
    tools.register("computer_stop", "Stop controlling the computer right now and hand the screen back (sir said stop, hands off, let go, hand me back the screen).", {},
                   "act", _stop, available=lambda cfg: bool(paired()) or HL.IS_MAC, group="hands")
    tools.register("computer_show_me",
                   "Look at a computer's screen and say (and on this Mac, point at) what sir should click next for something "
                   "he wants to learn to do. Clicks nothing.",
                   {"question": {"type": "string", "description": "what sir wants to do", "required": True},
                    "computer": {"type": "string", "description": "a paired computer's name, if not the one sir is at"}},
                   "act", _show, available=lambda cfg: bool(paired()) or (HL.IS_MAC and HL.configured(cfg)), group="hands")
    tools.register("computer_orders",
                   "Standing orders for screen takeover: what sir always wants when Jarvis drives a computer ('when you take over, always use Safari'). Add one, read them out, or take one away.",
                   {"do": {"type": "string", "description": "add, show or remove", "required": True}, "text": {"type": "string", "description": "the order, in sir's words"}},
                   "act", _orders, available=lambda cfg: bool(paired()) or (HL.IS_MAC and HL.configured(cfg)), group="hands")
    tools.register("list_computers", "List the computers set up for screen takeover, which are online, and any waiting to pair.",
                   {}, "read", _list, group="hands")
    tools.register("pair_computer", "Pair a computer that is waiting (it shows a 6-digit code) so Jarvis may drive its screen.",
                   {"computer": {"type": "string", "description": "its name (optional if only one is waiting)"}},
                   "secure", _pair, available=lambda cfg: any("sas" in p for p in PENDING.values()), group="hands",
                   summary=_pair_summary)
    tools.register("unpair_computer", "Stop allowing Jarvis to drive a paired computer, and forget it.",
                   {"computer": {"type": "string", "description": "its name", "required": True}},
                   "secure", _unpair, available=lambda cfg: bool(paired()), group="hands",
                   summary=lambda a: f"unpair {a.get('computer')}: Jarvis will no longer be able to drive it")


register_tools()


# ---------------------------------------------------------------- the installers (served from here, LAN only)
def vm_url(handler, cfg):
    over = (cfg.get("hands") or {}).get("agent_vm_url")
    if over:
        return str(over).rstrip("/")
    host = str(handler.headers.get("Host") or "")
    if not re.match(r"^[A-Za-z0-9.\-]+(?::\d{1,5})?$", host):
        host = f"{(cfg.get('server') or {}).get('public_name') or '127.0.0.1:4700'}"
    proto = "https" if str(handler.headers.get("X-Forwarded-Proto") or "").lower() == "https" else "http"
    return f"{proto}://{host}"


def _agent_b64():
    import base64
    with open(AGENT_PATH, "rb") as f:
        b = base64.b64encode(f.read()).decode()
    return "\n".join(b[i:i + 76] for i in range(0, len(b), 76))


MAC_INSTALL = r'''#!/bin/bash
# Jarvis Hands for this Mac: lets your Jarvis (__VM__) drive this Mac's screen when you ask it to, and only then.
# Safe to run again. To remove it later: double-click "Uninstall Jarvis Hands.command".
VM="__VM__"
DIR="$HOME/Library/Application Support/JarvisHands"
PY=/usr/bin/python3
clear; echo; echo "== Jarvis Hands for $(scutil --get ComputerName 2>/dev/null || hostname)"; echo "   Jarvis: $VM"; echo
if ! "$PY" -c 'import sys; assert sys.version_info >= (3, 9)' 2>/dev/null; then
  echo "This Mac needs Apple's Command Line Tools (they include Python). A window will offer to install them now."
  xcode-select --install 2>/dev/null
  echo "When that finishes, double-click this file again."; read -n 1 -s -r -p "Press any key to close."; exit 1
fi
echo "-- Mouse and keyboard support for Python (pyobjc: a one-time download)"
"$PY" -m pip install --user --quiet --disable-pip-version-check pyobjc-framework-Quartz pyobjc-framework-Cocoa pyobjc-framework-ApplicationServices \
  || { echo "That download failed. Check the internet connection and run this again."; read -n 1 -s -r -p "Press any key to close."; exit 1; }
mkdir -p "$DIR"
"$PY" -c 'import base64,sys; sys.stdout.buffer.write(base64.b64decode(sys.stdin.read()))' > "$DIR/jarvis_hands_agent.py" <<'AGENT'
__AGENT__
AGENT
"$PY" "$DIR/jarvis_hands_agent.py" install --vm "$VM" || { read -n 1 -s -r -p "Press any key to close."; exit 1; }
echo
echo "-- Two permissions, once. System Settings opens now."
echo "   In BOTH lists turn ON the entry called Python:"
echo "     1. Privacy & Security > Screen & System Audio Recording"
echo "     2. Privacy & Security > Accessibility"
echo "   (If Python isn't listed, click + and add: $("$PY" -c 'import os,sys; print(os.path.realpath(sys.executable))'))"
open "x-apple.systempreferences:com.apple.preference.security?Privacy_ScreenCapture"; sleep 2
open "x-apple.systempreferences:com.apple.preference.security?Privacy_Accessibility"
echo; read -n 1 -s -r -p "Press any key once both are on..."
launchctl kickstart -k "gui/$(id -u)/com.jarvis.hands" 2>/dev/null
sleep 3; echo; "$PY" "$DIR/jarvis_hands_agent.py" status
echo; echo "Done. In Jarvis: Tools > Computers. If the code there matches this Mac's code, press Pair and say yes."
read -n 1 -s -r -p "Press any key to close."; echo
'''

MAC_UNINSTALL = r'''#!/bin/bash
# Removes Jarvis Hands from this Mac (the agent, its autostart and its pairing). Unpair it in Jarvis too.
DIR="$HOME/Library/Application Support/JarvisHands"
if [ -f "$DIR/jarvis_hands_agent.py" ]; then /usr/bin/python3 "$DIR/jarvis_hands_agent.py" uninstall
else launchctl bootout "gui/$(id -u)/com.jarvis.hands" 2>/dev/null; rm -f "$HOME/Library/LaunchAgents/com.jarvis.hands.plist"; echo "Nothing installed."; fi
read -n 1 -s -r -p "Press any key to close."; echo
'''

WIN_PS1 = r'''# Jarvis Hands for this PC: lets your Jarvis (__VM__) drive this PC's screen when you ask it to, and only then.
# Safe to run again. To remove it later: double-click "Uninstall Jarvis Hands.cmd".
$ErrorActionPreference = "Stop"
$VM = "__VM__"
$Dir = Join-Path $env:LOCALAPPDATA "JarvisHands"
Write-Host ""
Write-Host "== Jarvis Hands for $env:COMPUTERNAME"
Write-Host "   Jarvis: $VM"
function Get-JarvisPython {
  $c = Get-Command py -ErrorAction SilentlyContinue
  if ($c) { $p = & py -3 -c "import sys; print(sys.executable)" 2>$null; if ($LASTEXITCODE -eq 0 -and $p) { return $p.Trim() } }
  foreach ($n in @("python", "python3")) {
    $c = Get-Command $n -ErrorAction SilentlyContinue
    if ($c -and $c.Source -notlike "*WindowsApps*") { $p = & $c.Source -c "import sys; print(sys.executable)" 2>$null; if ($LASTEXITCODE -eq 0 -and $p) { return $p.Trim() } }
  }
  $f = Get-ChildItem (Join-Path $env:LOCALAPPDATA "Programs\Python") -Filter python.exe -Recurse -ErrorAction SilentlyContinue | Select-Object -First 1
  if ($f) { return $f.FullName }
  return $null
}
$py = Get-JarvisPython
if (-not $py) {
  Write-Host "-- Installing Python (winget, for this user only)"
  try { winget install -e --id Python.Python.3.12 --scope user --silent --accept-package-agreements --accept-source-agreements } catch { }
  $py = Get-JarvisPython
}
if (-not $py) {
  Write-Host "Python could not be installed automatically. Install Python 3 from python.org (tick 'Add to PATH'), then run this again."
  Read-Host "Press Enter to close"; exit 1
}
New-Item -ItemType Directory -Force -Path $Dir | Out-Null
$b64 = @"
__AGENT__
"@
[IO.File]::WriteAllBytes((Join-Path $Dir "jarvis_hands_agent.py"), [Convert]::FromBase64String(($b64 -replace '\s', '')))
Write-Host "-- Allowing Jarvis to reach this PC on port 4711 (local network only). Windows asks for permission once."
try {
  Start-Process powershell -Verb RunAs -WindowStyle Hidden -Wait -ArgumentList "-NoProfile -Command `"Remove-NetFirewallRule -DisplayName 'Jarvis Hands' -ErrorAction SilentlyContinue; New-NetFirewallRule -DisplayName 'Jarvis Hands' -Direction Inbound -Protocol TCP -LocalPort 4711 -Profile Private,Domain -RemoteAddress LocalSubnet -Action Allow`""
} catch { Write-Host "   Skipped. If Windows later asks whether Python may use private networks, click Allow." }
& $py (Join-Path $Dir "jarvis_hands_agent.py") install --vm $VM
Write-Host ""
Write-Host "Done. In Jarvis: Tools > Computers. If the code there matches this PC's code, press Pair and say yes."
Read-Host "Press Enter to close"
'''

WIN_CMD = r'''@echo off
rem Runs "Jarvis Hands.ps1" next to this file, for this one run, without changing PowerShell's settings.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0Jarvis Hands.ps1"
'''

WIN_UNINSTALL = r"""@echo off
rem Removes Jarvis Hands from this PC (the agent, its autostart and its pairing). Unpair it in Jarvis too.
set A=%LOCALAPPDATA%\JarvisHands\jarvis_hands_agent.py
if not exist "%A%" ( echo Nothing installed. & pause & exit /b )
py -3 "%A%" uninstall 2>nul || python "%A%" uninstall
powershell -NoProfile -Command "Start-Process powershell -Verb RunAs -WindowStyle Hidden -ArgumentList '-NoProfile -Command Remove-NetFirewallRule -DisplayName ''Jarvis Hands''' " 2>nul
pause
"""


def installer_files(kind, vm):
    """-> {filename: (bytes, executable?)}"""
    agent = _agent_b64()
    if kind == "mac":
        return {"Jarvis Hands.command": (MAC_INSTALL.replace("__VM__", vm).replace("__AGENT__", agent).encode(), True),
                "Uninstall Jarvis Hands.command": (MAC_UNINSTALL.encode(), True)}
    crlf = lambda s: s.replace("\r\n", "\n").replace("\n", "\r\n").encode()  # noqa: E731
    return {"Install Jarvis Hands.cmd": (crlf(WIN_CMD), False),
            "Jarvis Hands.ps1": (crlf(WIN_PS1.replace("__VM__", vm).replace("__AGENT__", agent)), False),
            "Uninstall Jarvis Hands.cmd": (crlf(WIN_UNINSTALL), False)}


def installer_zip(kind, vm):
    buf = _io.BytesIO()
    folder = "Jarvis Hands"
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name, (data, exe) in installer_files(kind, vm).items():
            zi = zipfile.ZipInfo(f"{folder}/{name}", date_time=time.localtime()[:6])
            zi.create_system = 3                                   # unix, so the mode bits below are honoured
            zi.external_attr = ((0o100755 if exe else 0o100644) << 16)
            zi.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(zi, data)
    return buf.getvalue()


# ---------------------------------------------------------------- boot, status, HTTP
def boot(cfg):
    STATE["cfg"] = cfg
    n = len(paired())
    if n:
        print(f"  computers: {n} paired for screen takeover; model {HL.hcfg(cfg)['model']} @ {HL.hcfg(cfg)['url']}", flush=True)


def status(cfg):
    return {"paired": len(paired()), "waiting": sum(1 for p in PENDING.values() if "sas" in p),
            "model_ok": bool(model_ok(cfg, wait=False)), "model": HL.hcfg(cfg)["model"], "active": HL.RUN["active"]}


def _limit(ip):
    now = time.time()
    hist = [t for t in HELLO_LIMIT.get(ip, []) if now - t < 60]
    hist.append(now)
    HELLO_LIMIT[ip] = hist
    return len(hist) > 6


def _send_file(handler, name, data, ctype):
    handler.send_response(200)
    handler.send_header("Content-Type", ctype)
    handler.send_header("Content-Disposition", f'attachment; filename="{name}"')
    handler.send_header("Content-Length", str(len(data)))
    handler.send_header("Cache-Control", "no-store")
    handler.end_headers()
    handler.wfile.write(data)


def _real_ip(handler):
    try:
        return handler.real_client()[0]
    except Exception:  # noqa: BLE001
        return handler.client_address[0]


def _who(p):
    """The same name the chat uses: in family mode this copy's owner, whatever the request says (2.0.3)."""
    m = sys.modules.get("__main__")
    typed = p.get("person")
    return m.clean_person(typed) if hasattr(m, "clean_person") else (re.sub(r"[^\w .'-]", "", str(typed or "guest"))[:40] or "guest")


def handle(handler, method, raw_path, payload):
    path = raw_path.split("?")[0]
    q = urllib.parse.parse_qs(urllib.parse.urlsplit(raw_path).query)
    cfg = STATE["cfg"] or getattr(handler.server, "cfg", {}) or {}
    p = payload or {}

    # ---- installers
    if method == "GET" and path in ("/agent/download", "/agent/uninstall"):
        kind = "windows" if (q.get("os") or ["mac"])[0].lower().startswith("win") else "mac"
        vm = vm_url(handler, cfg)
        if path == "/agent/uninstall":
            name = "Uninstall Jarvis Hands.command" if kind == "mac" else "Uninstall Jarvis Hands.cmd"
            data = installer_files(kind, vm)[name][0]
            _send_file(handler, name, data, "application/octet-stream")
            return True
        f = (q.get("file") or [""])[0]
        if f in ("command", "ps1"):
            name = "Jarvis Hands.command" if kind == "mac" else "Jarvis Hands.ps1"
            _send_file(handler, name, installer_files(kind, vm)[name][0], "application/octet-stream")
            return True
        _send_file(handler, f"Jarvis Hands ({'Mac' if kind == 'mac' else 'Windows'}).zip", installer_zip(kind, vm), "application/zip")
        return True

    # ---- from agents: pairing
    if method == "POST" and path == "/api/computers/hello":
        ip = _real_ip(handler)
        if not ip or not languard.client_allowed(ip) or _limit(ip):
            handler._json({"error": "slow down"}, 429)
            return True
        cid = str(p.get("id") or "")
        if not ID_RE.match(cid) or not re.match(r"^[0-9a-f]{64}$", str(p.get("commit") or "")):
            handler._json({"error": "bad hello"}, 400)
            return True
        for k in [k for k, v in PENDING.items() if time.time() - v["t"] > PENDING_TTL]:
            PENDING.pop(k, None)
        if len(PENDING) >= 10 and cid not in PENDING:
            handler._json({"error": "too many computers waiting"}, 429)
            return True
        b, B = A.dh_keypair()
        nb = secrets.token_hex(16)
        name = re.sub(r"[^\w .'-]", "", str(p.get("name") or "computer"))[:40] or "computer"
        PENDING[cid] = {"id": cid, "name": name, "os": "windows" if str(p.get("os")).startswith("win") else "mac",
                        "ip": ip, "port": int(p.get("port") or A.DEFAULT_PORT), "commit": p["commit"], "b": b, "B": B,
                        "nb": nb, "t": time.time()}
        handler._json({"vm_pub": format(B, "x"), "nonce": nb})
        return True
    if method == "POST" and path == "/api/computers/reveal":
        pend = PENDING.get(str(p.get("id") or ""))
        try:
            Apub, na = int(str(p.get("pub") or "0"), 16), str(p.get("nonce") or "")
        except ValueError:
            Apub, na = 0, ""
        if not pend or "sas" in pend or _real_ip(handler) != pend["ip"] or A.commit(Apub, na) != pend["commit"]:
            if pend:
                PENDING.pop(pend["id"], None)
            handler._json({"error": "refused"}, 403)
            return True
        try:
            K = A.dh_secret(pend["b"], Apub)
        except ValueError:
            PENDING.pop(pend["id"], None)
            handler._json({"error": "refused"}, 403)
            return True
        tr = A.transcript(Apub, pend["B"], na, pend["nb"], pend["id"])
        pend.update(K=K, tr=tr, sas=A.sas(K, tr), t=time.time())
        pend.pop("b", None)
        handler._json({"ok": True})
        return True
    if method == "GET" and path == "/api/computers/check":
        cid = (q.get("id") or [""])[0]
        c = load().get(cid)
        if c and c.get("token"):
            handler._json({"state": "paired", "proof": A.confirm_proof(c["token"], cid)})
        elif cid in PENDING and time.time() - PENDING[cid]["t"] < PENDING_TTL:
            handler._json({"state": "pending"})
        else:
            handler._json({"state": "unknown"})
        return True

    # ---- the Tools panel
    if method == "GET" and path == "/api/computers":
        ip = _real_ip(handler)
        rows = [{"id": c["id"], "name": c["name"], "os": c.get("os"), "ip": c.get("ip"), "state": "paired",
                 "online": online(c), "last_seen": c.get("last_seen"), "screen": c.get("screen"), "you": c.get("ip") == ip}
                for c in paired().values()]
        rows += [{"id": v["id"], "name": v["name"], "os": v["os"], "ip": v["ip"], "state": "waiting", "code": v["sas"],
                  "you": v["ip"] == ip} for v in PENDING.values() if "sas" in v and time.time() - v["t"] < PENDING_TTL]
        h = HL.hcfg(cfg)
        handler._json({"computers": rows, "people": people(cfg), "active": HL.RUN["active"],
                       "model": {"ok": bool(model_ok(cfg, wait=False)), "url": h["url"], "name": h["model"], "why": STATE["model"]["why"]}})
        return True
    if method == "POST" and path in ("/api/computers/pair", "/api/computers/unpair"):
        tool = "pair_computer" if path.endswith("/pair") else "unpair_computer"
        person = _who(p)
        args = {"computer": str(p.get("id") or p.get("computer") or "")}
        if not p.get("confirm"):
            r = tools.run(cfg, person, tool, args)
            handler._json(r, 200 if (r.get("ok") or r.get("needs_confirmation")) else 400)
            return True
        with tools.LOCK:
            pend = tools.PENDING.get(person)
            ok = bool(pend and pend["name"] == tool and pend["args"].get("computer") == args["computer"]
                      and time.time() - pend["t"] <= tools.PENDING_TTL)
            if ok:
                tools.PENDING.pop(person, None)
        if not ok:
            handler._json({"error": "ask first (or that question has expired)"}, 409)
            return True
        r = tools.run(cfg, person, tool, args, confirmed=True)
        handler._json(r, 200 if r.get("ok") else 400)
        return True

    # ---- takeover progress for the page (on the Mac, hands_link answers these first)
    if method == "GET" and path == "/api/hands":
        try:
            since = int((q.get("since") or ["0"])[0])
        except ValueError:
            since = 0
        evs, total = HL.events_since(since)
        handler._json({"active": HL.RUN["active"], "task": HL.RUN["task"], "events": evs, "total": total,
                       "available": bool(paired())})
        return True
    if method == "POST" and path == "/hands_stop":
        _stop(cfg, "", {})
        handler._json({"stopping": True})
        return True
    return False
