#!/usr/bin/env python3
"""OSCTL: deterministic macOS control as Jarvis tools (ported from V8.1's osctl.py, the "AI OS" layer).

Every action is a real system command (osascript, networksetup, pmset, open, mdfind, pbcopy, shortcuts), not
vision clicking, so it is quick and predictable. Nothing here needs a model or the internet. Anything that needs
a missing binary (blueutil, brightness) or a macOS permission answers with a plain hint instead of failing.

Risks (tools.py gates the last ones behind "Shall I go ahead?"):
  act     volume, appearance, brightness, Night Shift, Focus, Wi-Fi ON, Bluetooth ON, AirPods, open/switch/quit one
          app, arrange windows, scenes, display sleep, type into the front app, write the clipboard, open a file
  read    find files, read the clipboard, clipboard history
  secure  Wi-Fi OFF (it can cut Jarvis off the LAN), Bluetooth OFF (keyboards and mice), put the Mac to sleep,
          clear the deck (quit every app)
Mac only: on Linux (the hub VM) this module loads quietly and registers nothing.

config.json -> "osctl": {"airpods_mac": "", "wifi_device": "en0", "enabled": true}
"""
import os
import re
import shutil
import subprocess
import sys
import threading
import time

import tools

IS_MAC = sys.platform == "darwin"
HOME = os.path.expanduser("~")
STATE = {"cfg": {}}


def ocfg(cfg=None):
    return ((cfg or STATE["cfg"]) or {}).get("osctl") or {}


def _run(args, timeout=8, input_text=None):
    try:
        r = subprocess.run(args, capture_output=True, text=True, timeout=timeout, input=input_text)
        return r.returncode, (r.stdout or "").strip(), (r.stderr or "").strip()
    except subprocess.TimeoutExpired:
        return 124, "", "timed out"
    except FileNotFoundError:
        return 127, "", "not found"
    except Exception as e:  # noqa: BLE001
        return 1, "", str(e)


def _osa(script, timeout=8):
    return _run(["osascript", "-e", script], timeout)


def have(binary):
    return shutil.which(binary) is not None


APP_ALIASES = {
    "chrome": "Google Chrome", "google chrome": "Google Chrome", "browser": "Google Chrome",
    "safari": "Safari", "notes": "Notes", "finder": "Finder", "terminal": "Terminal",
    "iterm": "iTerm", "vscode": "Visual Studio Code", "vs code": "Visual Studio Code",
    "code": "Visual Studio Code", "slack": "Slack", "spotify": "Spotify", "mail": "Mail",
    "messages": "Messages", "calendar": "Calendar", "music": "Music", "photos": "Photos",
    "preview": "Preview", "figma": "Figma", "obsidian": "Obsidian", "zoom": "zoom.us",
    "discord": "Discord", "arc": "Arc", "settings": "System Settings", "outlook": "Microsoft Outlook",
    "system settings": "System Settings", "system preferences": "System Settings",
}


def _q(s):
    """Anything put inside an AppleScript string loses quotes, backslashes and newlines, so a spoken app name can
    never close the literal and append `do shell script` (V8.1 S23)."""
    return re.sub(r'["\\\r\n]', "", str(s or ""))[:80]


def _app(name):
    n = str(name or "").strip()
    return _q(APP_ALIASES.get(n.lower(), n))


def _tcc_hint(kind, err):
    e = (err or "").lower()
    if any(x in e for x in ("not allowed", "-1743", "assistive", "accessibility", "1002", "not authorized")):
        return (f"macOS is blocking me, sir: give the Python that runs Jarvis {kind} access in System Settings > "
                f"Privacy & Security > {kind}, then ask again.")
    return None


# ---------------------------------------------------------------- the system deck; each returns (ok, sentence)
def volume(v):
    v = str(v or "").strip().lower()
    if v in ("mute", "off"):
        _osa("set volume output muted true")
        return True, "Muted, sir."
    if v in ("unmute", "on"):
        _osa("set volume output muted false")
        return True, "Sound's back, sir."
    if v in ("up", "down", "louder", "quieter"):
        try:
            base = int(_osa("output volume of (get volume settings)")[1])
        except ValueError:
            base = 50
        nv = max(0, min(100, base + (12 if v in ("up", "louder") else -12)))
    else:
        digits = re.sub(r"[^0-9]", "", v)
        if not digits:
            return False, "Say a level from 0 to 100, or up, down, mute, sir."
        nv = max(0, min(100, int(digits)))
    _osa("set volume output muted false")
    _osa(f"set volume output volume {nv}")
    return True, f"Volume {nv}, sir."


def appearance(v):
    v = str(v or "").strip().lower()
    cur = _osa('tell application "System Events" to tell appearance preferences to get dark mode')[1]
    want = {"on": "true", "dark": "true", "off": "false", "light": "false"}.get(v)
    if want is None:
        want = "false" if cur == "true" else "true"
    code, _, err = _osa(f'tell application "System Events" to tell appearance preferences to set dark mode to {want}')
    if code != 0:
        return False, _tcc_hint("Automation", err) or "I couldn't reach the appearance settings, sir."
    return True, "Dark mode on, sir." if want == "true" else "Back to the light, sir."


def brightness(v):
    v = str(v or "").strip().lower()
    if have("brightness") and v not in ("up", "down"):
        digits = re.sub(r"[^0-9]", "", v)
        if digits:
            lvl = max(0.0, min(1.0, int(digits) / 100.0))
            code, _, _ = _run(["brightness", f"{lvl:.2f}"])
            if code == 0:
                return True, f"Brightness {int(lvl * 100)}, sir."
    key = 145 if v == "down" else 144                  # the brightness keys (built-in and Apple displays only)
    code, _, err = _osa(f'tell application "System Events" to key code {key}')
    if code != 0:
        return False, _tcc_hint("Accessibility", err) or "I can't reach the brightness keys, sir."
    return True, "Dimmer, sir." if v == "down" else "Brighter, sir."


def _shortcut(name):
    code, _, _ = _run(["shortcuts", "run", name], timeout=8)
    return code == 0


def night_shift(on):
    name = "Night Shift On" if on else "Night Shift Off"
    if _shortcut(name):
        return True, f"Night Shift {'on' if on else 'off'}, sir."
    return False, (f"macOS gives me no direct switch for Night Shift, sir: make a Shortcut named \"{name}\" "
                   f"(one action: Set Night Shift) and I'll run it.")


def focus_mode(on):
    name = "Focus On" if on else "Focus Off"
    if _shortcut(name):
        return True, f"Do Not Disturb {'on' if on else 'off'}, sir."
    return False, (f"macOS won't let me set Focus directly, sir: make a Shortcut named \"{name}\" "
                   f"(Set Focus > Do Not Disturb) and I'll trigger it.")


def wifi(on):
    dev = re.sub(r"[^\w]", "", str(ocfg().get("wifi_device") or "en0")) or "en0"
    code, _, err = _run(["networksetup", "-setairportpower", dev, "on" if on else "off"])
    if code != 0:
        return False, f"The Wi-Fi switch wouldn't budge, sir ({err[:60]})."
    return True, "Wi-Fi on, sir." if on else "Wi-Fi off, sir."


def bluetooth(on):
    if not have("blueutil"):
        return False, "I need blueutil for Bluetooth, sir: brew install blueutil, and I'll manage the radio."
    code, _, err = _run(["blueutil", "-p", "1" if on else "0"])
    return (code == 0), (f"Bluetooth {'on' if on else 'off'}, sir." if code == 0 else f"Bluetooth didn't answer, sir ({err[:60]}).")


def airpods():
    if not have("blueutil"):
        return False, "I need blueutil to reach your AirPods, sir: brew install blueutil first."
    mac = str(ocfg().get("airpods_mac") or "").strip()
    if not re.match(r"^[0-9a-fA-F]{2}([-:][0-9a-fA-F]{2}){5}$", mac):
        return False, "Put your AirPods' Bluetooth address in config.json under osctl.airpods_mac once, sir."
    code, _, _ = _run(["blueutil", "--connect", mac], timeout=12)
    return (code == 0), ("Connecting your AirPods, sir." if code == 0 else "They wouldn't pair, sir.")


def display_sleep():
    _run(["pmset", "displaysleepnow"])
    return True, "Screen off, sir."


def system_sleep():
    _run(["pmset", "sleepnow"])
    return True, "Goodnight, sir."


# ---------------------------------------------------------------- apps and windows
def launch(name):
    app = _app(name)
    if not app:
        return False, "Which app, sir?"
    code, _, _ = _run(["open", "-a", app])
    return (code == 0), (f"{app} is up, sir." if code == 0 else f"I couldn't find {app}, sir.")


def quit_app(name):
    app = _app(name)
    if not app:
        return False, "Which app, sir?"
    code, _, err = _osa(f'tell application "{app}" to quit')
    return (code == 0), (f"Closing {app}, sir." if code == 0 else _tcc_hint("Automation", err) or f"{app} wouldn't close, sir.")


def focus_app(name):
    app = _app(name)
    code, _, _ = _osa(f'tell application "{app}" to activate')
    return (code == 0), (f"{app}, sir." if code == 0 else f"I couldn't bring up {app}, sir.")


BG_KEEP = {"finder", "jarvis", "python", "python3", "terminal", "google chrome"}   # the HUD lives in Chrome


def clean_slate(keep=()):
    keep_set = {_app(k).lower() for k in (keep or []) if str(k).strip()} | BG_KEEP
    code, out, err = _osa('tell application "System Events" to get name of (every process whose background only is false)')
    if code != 0:
        return False, _tcc_hint("Automation", err) or "I couldn't list the open apps, sir."
    closed = []
    for a in [x.strip() for x in out.split(", ") if x.strip()]:
        if a.lower() in keep_set or a.lower() == "system events":
            continue
        _osa(f'tell application "{_q(a)}" to quit')
        closed.append(a)
    if not closed:
        return True, "Nothing to clear, sir; the deck's already clean."
    return True, f"Cleared {len(closed)}, sir: {', '.join(closed[:6])}{'…' if len(closed) > 6 else ''}."


WHERE = {
    "left": (0.0, 0.0, 0.5, 1.0), "right": (0.5, 0.0, 0.5, 1.0), "top": (0.0, 0.0, 1.0, 0.5),
    "bottom": (0.0, 0.5, 1.0, 0.5), "full": (0.0, 0.0, 1.0, 1.0), "fullscreen": (0.0, 0.0, 1.0, 1.0),
    "maximize": (0.0, 0.0, 1.0, 1.0), "center": (0.15, 0.12, 0.7, 0.76),
    "top-left": (0.0, 0.0, 0.5, 0.5), "top-right": (0.5, 0.0, 0.5, 0.5),
    "bottom-left": (0.0, 0.5, 0.5, 0.5), "bottom-right": (0.5, 0.5, 0.5, 0.5),
}
WHERE.update({"tl": WHERE["top-left"], "tr": WHERE["top-right"], "bl": WHERE["bottom-left"], "br": WHERE["bottom-right"]})


def _screen():
    _, out, _ = _osa('tell application "Finder" to get bounds of window of desktop')
    try:
        b = [int(x) for x in out.split(", ")]
        return b[2], b[3]
    except (ValueError, IndexError):
        return 1920, 1080


def window(name, where):
    spec = WHERE.get(str(where or "").strip().lower())
    if not spec:
        return False, "Left, right, top, bottom, full, center or a corner, sir."
    app = _app(name)
    W, H = _screen()
    menu = 25
    fx, fy, fw, fh = spec
    x, y, w, h = int(W * fx), int(menu + (H - menu) * fy), int(W * fw), int((H - menu) * fh)
    script = (f'tell application "{app}" to activate\ndelay 0.15\n'
              f'tell application "System Events" to tell process "{app}"\n'
              f'  set position of window 1 to {{{x}, {y}}}\n  set size of window 1 to {{{w}, {h}}}\nend tell')
    code, _, err = _osa(script, timeout=10)
    if code != 0:
        return False, _tcc_hint("Accessibility", err) or f"I couldn't move {app}, sir."
    return True, f"{app} {where}, sir."


def arrange(spec):
    """'chrome:left; notes:right' -> several windows in one go."""
    done, said = 0, []
    for part in re.split(r"[;,]", str(spec or "")):
        if ":" not in part:
            continue
        app, where = part.split(":", 1)
        ok, msg = window(app.strip(), where.strip())
        done += ok
        said.append(msg)
    if not said:
        return False, "Tell me app:place pairs, sir, like chrome:left; notes:right."
    return done > 0, (f"Arranged, sir: {done} windows in place." if done >= 2 else said[0])


SCENES = {
    "evening": [("appearance", "on"), ("brightness", "down"), ("night", True), ("volume", "35")],
    "cinema": [("appearance", "on"), ("brightness", "down"), ("volume", "60"), ("focus", True)],
    "focus": [("focus", True), ("appearance", "on")],
    "bright": [("appearance", "off"), ("brightness", "up")],
    "morning": [("appearance", "off"), ("brightness", "up"), ("night", False)],
}


def scene(name):
    steps = SCENES.get(str(name or "").strip().lower())
    if not steps:
        return False, "Evening, cinema, focus, bright or morning, sir."
    fns = {"appearance": appearance, "brightness": brightness, "night": night_shift, "volume": volume, "focus": focus_mode}
    for act, val in steps:
        try:
            fns[act](val)
        except Exception:  # noqa: BLE001
            pass
    return True, f"{str(name).capitalize()} mode, sir."


# ---------------------------------------------------------------- files, typing, clipboard
def find_files(query, limit=6):
    q = str(query or "").strip()
    if not q:
        return False, "Find what, sir?", []
    _, out, _ = _run(["mdfind", "-onlyin", HOME, "-interpret", q], timeout=8)
    hits = [h for h in out.splitlines() if h.strip()][:limit]
    if not hits:
        return True, f"Nothing matching “{q}”, sir.", []
    names = [os.path.basename(h) for h in hits]
    return True, f"Found {names[0]}" + (f", and {len(hits) - 1} more" if len(hits) > 1 else "") + ", sir.", hits


def open_file(path):
    p = os.path.realpath(os.path.expanduser(str(path or "")))
    if not (p.startswith(os.path.realpath(HOME) + os.sep) and os.path.exists(p)):
        return False, "I only open files in your home folder that exist, sir."
    if p.lower().rstrip("/").endswith((".app", ".command", ".sh", ".terminal", ".tool", ".pkg", ".mpkg", ".workflow",
                                       ".scpt", ".applescript", ".jar", ".py")) or (os.path.isfile(p) and os.access(p, os.X_OK)):
        return False, "That one is a program, sir: I open documents, not things that run. Open it yourself if you meant to."
    code, _, _ = _run(["open", p])
    return (code == 0), (f"Opening {os.path.basename(p)}, sir." if code == 0 else "It wouldn't open, sir.")


def type_into_front_app(text):
    text = str(text or "")
    if not text:
        return False, "Nothing to type, sir."
    old = _run(["pbpaste"])[1]
    _run(["pbcopy"], input_text=text)
    time.sleep(0.05)
    code, _, err = _osa('tell application "System Events" to keystroke "v" using command down')
    time.sleep(0.15)
    _run(["pbcopy"], input_text=old)                    # the user's clipboard comes back
    if code != 0:
        return False, _tcc_hint("Accessibility", err) or "I couldn't type that in, sir."
    return True, "Typed it in, sir."


def clip_read():
    return _run(["pbpaste"])[1]


def clip_write(text):
    _run(["pbcopy"], input_text=str(text or ""))


_CLIP = {"hist": [], "count": -1, "on": False}
_CLIP_LOCK = threading.Lock()


def clip_history(n=10):
    with _CLIP_LOCK:
        return list(_CLIP["hist"])[-n:][::-1]


def _clip_watch():
    try:
        from AppKit import NSPasteboard
        pb = NSPasteboard.generalPasteboard()
    except Exception:  # noqa: BLE001 - pyobjc missing: no history, everything else still works
        return
    _CLIP["on"] = True
    while True:
        try:
            c = pb.changeCount()
            if c != _CLIP["count"]:
                _CLIP["count"] = c
                s = pb.stringForType_("public.utf8-plain-text")
                if s:
                    s = str(s)
                    with _CLIP_LOCK:
                        if not _CLIP["hist"] or _CLIP["hist"][-1][0] != s:
                            _CLIP["hist"].append((s, int(time.time())))
                            del _CLIP["hist"][:-40]
        except Exception:  # noqa: BLE001
            pass
        time.sleep(0.6)


# ---------------------------------------------------------------- tools
def _say(res):
    ok, msg = res[0], res[1]
    return {"ok": True, "say": msg} if ok else {"ok": False, "error": msg}


def _onoff(a, key="on"):
    v = a.get(key)
    if isinstance(v, str):
        return v.strip().lower() not in ("off", "false", "0", "no")
    return bool(v) if v is not None else True


S = {"type": "string"}
MAC_WORDS = (r"volume|mute|unmute|louder|quieter|dark mode|light mode|appearance|brightness|dimmer|brighter|night shift|"
             r"wi-?fi|bluetooth|airpods|do not disturb|focus mode|open (?:the )?(?:app|\w+ app)|launch|quit|close (?:the )?app|"
             r"switch to|bring up|window|arrange|snap|split screen|clean slate|clear the deck|scene|evening mode|cinema mode|"
             r"find (?:the |my )?files?|where is (?:the |my )?file|open (?:the )?file|clipboard|copied|paste|type (?:this|that|it) in|"
             r"go to sleep|sleep the|screen off|display off|mac")


def register_tools():
    tools.group_words("mac", MAC_WORDS)
    on = lambda cfg: IS_MAC and ocfg(cfg).get("enabled", True) is not False  # noqa: E731
    reg = lambda name, desc, params, risk, fn, summary=None: tools.register(  # noqa: E731
        name, desc, params, risk, fn, available=on, group="mac", summary=summary)
    reg("mac_volume", "Set the Mac's sound: a level 0-100, or up, down, mute, unmute.",
        {"level": dict(S, description="0-100, up, down, mute or unmute", required=True)}, "act",
        lambda c, p, a: _say(volume(a.get("level"))))
    reg("mac_appearance", "Switch the Mac to dark mode, light mode, or toggle.",
        {"mode": dict(S, enum=["dark", "light", "toggle"], required=True)}, "act",
        lambda c, p, a: _say(appearance({"dark": "on", "light": "off"}.get(str(a.get("mode")), "toggle"))))
    reg("mac_brightness", "Screen brightness: up, down or 0-100 (Apple and built-in displays).",
        {"level": dict(S, description="up, down or 0-100", required=True)}, "act",
        lambda c, p, a: _say(brightness(a.get("level"))))
    reg("mac_night_shift", "Night Shift on or off (needs Shortcuts named 'Night Shift On' / 'Night Shift Off').",
        {"on": {"type": "boolean", "required": True}}, "act", lambda c, p, a: _say(night_shift(_onoff(a))))
    reg("mac_focus_mode", "Do Not Disturb (Focus) on or off (needs Shortcuts named 'Focus On' / 'Focus Off').",
        {"on": {"type": "boolean", "required": True}}, "act", lambda c, p, a: _say(focus_mode(_onoff(a))))
    reg("mac_wifi_on", "Turn the Mac's Wi-Fi on.", {}, "act", lambda c, p, a: _say(wifi(True)))
    reg("mac_wifi_off", "Turn the Mac's Wi-Fi off (it may cut Jarvis off the network).", {}, "secure",
        lambda c, p, a: _say(wifi(False)), summary=lambda a: "turn the Mac's Wi-Fi OFF (Jarvis may drop off the network)")
    reg("mac_bluetooth_on", "Turn the Mac's Bluetooth on.", {}, "act", lambda c, p, a: _say(bluetooth(True)))
    reg("mac_bluetooth_off", "Turn the Mac's Bluetooth off (wireless keyboards, mice and headphones disconnect).", {}, "secure",
        lambda c, p, a: _say(bluetooth(False)), summary=lambda a: "turn the Mac's Bluetooth OFF (wireless keyboard and mouse will drop)")
    reg("mac_airpods", "Connect sir's AirPods to the Mac.", {}, "act", lambda c, p, a: _say(airpods()))
    reg("mac_display_sleep", "Turn the Mac's screen off now (the Mac keeps running).", {}, "act", lambda c, p, a: _say(display_sleep()))
    reg("mac_system_sleep", "Put the whole Mac to sleep (Jarvis on this Mac stops answering until it wakes).", {}, "secure",
        lambda c, p, a: _say(system_sleep()), summary=lambda a: "put the Mac to sleep (Jarvis here stops until it wakes)")
    reg("mac_open_app", "Open (launch) an app on the Mac.", {"app": dict(S, required=True)}, "act",
        lambda c, p, a: _say(launch(a.get("app"))))
    reg("mac_switch_app", "Bring an open app to the front.", {"app": dict(S, required=True)}, "act",
        lambda c, p, a: _say(focus_app(a.get("app"))))
    reg("mac_quit_app", "Quit one app on the Mac (it asks to save unsaved work itself).", {"app": dict(S, required=True)}, "act",
        lambda c, p, a: _say(quit_app(a.get("app"))))
    reg("mac_clean_slate", "Quit every open app except the ones named (and Finder, Chrome, Terminal, Jarvis).",
        {"keep": {"type": "array", "items": S, "description": "apps to keep open"}}, "secure",
        lambda c, p, a: _say(clean_slate(a.get("keep") or [])),
        summary=lambda a: "quit every open app on the Mac" + (f" except {', '.join(a.get('keep') or [])}" if a.get("keep") else ""))
    reg("mac_window", "Move an app's window: left, right, top, bottom, full, center, top-left, top-right, bottom-left, bottom-right.",
        {"app": dict(S, required=True), "where": dict(S, enum=sorted(k for k in WHERE if len(k) > 2), required=True)}, "act",
        lambda c, p, a: _say(window(a.get("app"), a.get("where"))))
    reg("mac_arrange", "Place several windows at once, e.g. 'chrome:left; notes:right'.",
        {"layout": dict(S, description="app:place pairs separated by ;", required=True)}, "act",
        lambda c, p, a: _say(arrange(a.get("layout"))))
    reg("mac_scene", "A Mac scene: evening, cinema, focus, bright or morning (appearance, brightness, volume, Night Shift).",
        {"name": dict(S, enum=sorted(SCENES), required=True)}, "act", lambda c, p, a: _say(scene(a.get("name"))))

    def ff(c, p, a):
        ok, msg, hits = find_files(a.get("query"))
        return {"ok": ok, "say": msg, "files": hits} if ok else {"ok": False, "error": msg}
    reg("mac_find_files", "Search sir's files on the Mac (Spotlight) by name or words.", {"query": dict(S, required=True)}, "read", ff)
    reg("mac_open_file", "Open a file from sir's home folder (a path from mac_find_files).", {"path": dict(S, required=True)}, "act",
        lambda c, p, a: _say(open_file(a.get("path"))))
    reg("mac_type_text", "Type text into whatever app is in front on the Mac (pasted; the clipboard is restored).",
        {"text": dict(S, required=True)}, "act", lambda c, p, a: _say(type_into_front_app(a.get("text"))))
    reg("mac_clipboard_read", "Read what is on the Mac's clipboard now.", {}, "read",
        lambda c, p, a: {"ok": True, "clipboard": clip_read()[:4000]})
    reg("mac_clipboard_write", "Put text on the Mac's clipboard.", {"text": dict(S, required=True)}, "act",
        lambda c, p, a: (clip_write(a.get("text")), {"ok": True, "say": "On the clipboard, sir."})[1])
    reg("mac_clipboard_history", "The last things copied on the Mac (newest first).", {"n": {"type": "integer"}}, "read",
        lambda c, p, a: {"ok": True, "history": [{"text": t[:500], "when": time.strftime("%H:%M", time.localtime(ts))}
                                                 for t, ts in clip_history(int(a.get("n") or 10))],
                         "note": None if _CLIP["on"] else "clipboard history needs pyobjc"})


if IS_MAC:
    register_tools()


def boot(cfg):
    STATE["cfg"] = cfg
    if IS_MAC and ocfg(cfg).get("enabled", True) is not False:
        threading.Thread(target=_clip_watch, daemon=True, name="clipboard watch").start()


def status(cfg):
    if not IS_MAC:
        return {"available": False, "why": "Mac only"}
    return {"available": ocfg(cfg).get("enabled", True) is not False, "blueutil": have("blueutil"),
            "brightness_cli": have("brightness"), "clipboard_history": _CLIP["on"]}
