#!/usr/bin/env python3
"""HANDS: Jarvis takes the wheel of this Mac, with permission, driven by an OPEN-WEIGHT GUI model on your own
machine (ported from V8.1's hands.py, which needed Claude computer use and an Anthropic key).

    "Jarvis, fill in this form for me"  ->  "Before I do that, sir: take control of the Mac ... Shall I go ahead?"
    -> "yes"  ->  screenshot -> the GUI model picks ONE action -> we do it -> screenshot -> ... until it says done.

The model runs on a server at home (OpenAI-compatible, LAN-only through languard.open_lan):
  UI-TARS-1.5-7B (ByteDance, desktop GUI agent)   format "uitars"   Thought:/Action: click(start_box='(x,y)')
  Fara-7B        (Microsoft, web-browser agent)     format "fara"     <tool_call>{"name":"computer_use",...}</tool_call>
Both are Qwen2.5-VL models that answer in ABSOLUTE pixels of the image they were given, so screenshots are sent
at an exact size whose sides are multiples of 28 (the Qwen2.5-VL patch grid): nothing is resized behind our back
and a coordinate maps straight back to the screen. Some models answer in dots of the picture ("coords": "absolute"), newer ones
in thousandths of it ("relative1000"). Nobody has to know which, nor what size
of picture suits a model: get_to_know() shows a new one a drawn screen once and measures it.

THE LAWS (kept from V8.1, enforced here in code, not in the prompt):
  * Taking the wheel is risk "secure": tools.py stops and asks sir first; nothing moves until he says yes.
  * STOP at any time: "stop" / the STOP button (POST /hands_stop) / grabbing the physical mouse (> 90 points).
  * Step cap (max_steps, default 400) and a time cap (max_seconds, default 1500); the same action twelve times in a row ends it as well.
  * Never the final click on a purchase, payment, order, transfer, delete, send or publish, and never types passwords or card
    numbers: when the model's own thought or action says it is about to, the run stops and hands back to sir.
  * Mac only. On Linux (the household hub VM) this module loads quietly and registers nothing.
  * Needs Screen Recording + Accessibility for the Python that runs Jarvis (System Settings > Privacy & Security).

config.json -> "hands": {"url": "http://127.0.0.1:8080/v1", "model": "mlx-community/UI-TARS-1.5-7B-8bit",
                          "format": "uitars", "api_key": "none", "max_steps": 400,
                          "max_seconds": 1500, "keep_images": 3, "ctrl_is_cmd": true, "allow_remote": false}

2.5.0: a second look before a click (closeup: the place is shown again, as sharp as the screen really is, and the model points once more), standing orders (data/hands_orders.json), and Claude as another
driver, off unless "claude" names a brain (hands_claude.py).
"""
import base64
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse
import urllib.request

import languard
import tools

ROOT = os.path.dirname(os.path.abspath(__file__))
IS_MAC = sys.platform == "darwin"
STATE = {"cfg": {}}
RUN = {"active": False, "stop": False, "task": "", "started": 0.0, "person": ""}
EVENTS = []
EV_LOCK = threading.Lock()
PENDING = {}                      # confirm_id -> task (the page's own Take-the-wheel button)

# url: an example that belongs to nobody (languard refuses it), so no picture of a screen goes anywhere until the household has named its own server
DEFAULTS = {"url": "http://192.0.2.220:8000/v1", "model": "UI-TARS-1.5-7B-8bit", "format": "uitars",
            "coords": "", "api_key": "none", "max_steps": 400, "max_seconds": 1500, "keep_images": 3,
            "ctrl_is_cmd": True, "allow_remote": False, "enabled": True, "closeup": None, "width": 0, "grid": 0, "claude": "", "claude_steps": 60, "claude_dollars": 1.0}
SEND_WIDTH = {"uitars": 1288, "fara": 1428}          # 46 x 28 and 51 x 28 (Fara was trained at 1428 x 896)
# What a new model is tried with, the quickest first. A model cuts a picture into tiles of 28 or 32 dots. When its sides don't come out even, some servers put a rim around it, and every click is a little off.
TRY_SIZES = ((1288, 28), (1440, 32), (1932, 28), (1920, 32))
GRAB_LIMIT_PTS = 90
SAME_AGAIN = 12                   # the same action so many times in a row: it is stuck (a long page is scrolled in fewer)
LOOKS_BACK = 40                   # turns of the run that the model is sent; with 400 steps the whole of it would not fit

DANGER = ("buy", "purchase", "pay ", "payment", "checkout", "place order", "wire ", "send money",
          "delete account", "close account", "transfer", "confirm order")
DANGER_STEP_RE = re.compile(r"\b(buy(?:ing)?|purchas\w*|pay(?:ment|ing)?|check ?out|place (?:the |my |your )?order|"
                            r"(?:confirm|submit|complete) (?:the |my |your )?(?:order|purchase|payment|transfer)|"
                            r"delete|remove (?:the |my )?account|close (?:the |my )?account|transfer|send(?:ing)?|publish(?:ing)?|(?:click|press|hit|tap)\w* (?:on )?(?:the )?['\"\u201c]?post|wire)\b", re.I)
SECRET_RE = re.compile(r"\b(password|passcode|pass code|\bpin\b|credit card|card number|cvv|cvc|security code|"
                       r"social security|ssn|one[- ]time code|2fa|verification code)\b", re.I)


def hcfg(cfg=None):
    c = dict(DEFAULTS)
    c.update(((cfg or STATE["cfg"]) or {}).get("hands") or {})
    if c.get("format") not in ("uitars", "fara"):
        c["format"] = "uitars"
    return c


def configured(cfg=None):
    c = hcfg(cfg)
    return bool(IS_MAC and c.get("enabled") is not False and c.get("url") and c.get("model"))


# ---------------------------------------------------------------- events the page polls
def emit(kind, text):
    with EV_LOCK:
        EVENTS.append({"ts": time.time(), "kind": kind, "text": str(text)[:400]})
        if len(EVENTS) > 400:
            del EVENTS[:200]
    sys.stderr.write(f"[hands] {kind}: {str(text)[:160]}\n")


def events_since(n):
    with EV_LOCK:
        return EVENTS[max(0, n):], len(EVENTS)


# ---------------------------------------------------------------- the Mac layer: Quartz CGEvents + screencapture
def _q():
    import Quartz  # pyobjc-framework-Quartz (ships with the system Python's pyobjc on most Macs)
    return Quartz


def screen_points():
    Q = _q()
    b = Q.CGDisplayBounds(Q.CGMainDisplayID())
    return int(b.size.width), int(b.size.height)


def send_size(pw, ph, fmt, width=0, grid=0):
    """The exact size we send: width from the format, height kept in proportion, both multiples of the model's tiles."""
    w, grid = int(width or SEND_WIDTH.get(fmt, 1288)), int(grid or 28)
    h = max(grid, int(round(ph * w / max(1, pw) / grid)) * grid)
    return w, h


def grab_screen(w, h):
    """A fresh main-display screenshot resized to exactly w x h. Returns base64 jpeg or None."""
    fd, raw = tempfile.mkstemp(suffix=".jpg")
    os.close(fd)
    small = raw.replace(".jpg", "-s.jpg")
    try:
        r = subprocess.run(["screencapture", "-x", "-o", "-t", "jpg", "-m", raw], capture_output=True, timeout=15)
        if r.returncode != 0 or not os.path.getsize(raw):
            return None
        subprocess.run(["sips", "-z", str(h), str(w), raw, "--out", small], capture_output=True, timeout=15)
        with open(small if os.path.exists(small) else raw, "rb") as f:
            return base64.b64encode(f.read()).decode()
    except Exception:  # noqa: BLE001
        return None
    finally:
        for f in (raw, small):
            try:
                os.remove(f)
            except OSError:
                pass


def cursor_point():
    Q = _q()
    loc = Q.CGEventGetLocation(Q.CGEventCreate(None))
    return (loc.x, loc.y)


def _mouse(x, y, etype, button):
    Q = _q()
    Q.CGEventPost(Q.kCGHIDEventTap, Q.CGEventCreateMouseEvent(None, etype, (x, y), button))


def move_to(x, y):
    _mouse(x, y, _q().kCGEventMouseMoved, 0)


def click_at(x, y, button="left", count=1):
    Q = _q()
    down = {"left": Q.kCGEventLeftMouseDown, "right": Q.kCGEventRightMouseDown, "middle": Q.kCGEventOtherMouseDown}[button]
    up = {"left": Q.kCGEventLeftMouseUp, "right": Q.kCGEventRightMouseUp, "middle": Q.kCGEventOtherMouseUp}[button]
    btn = {"left": 0, "right": 1, "middle": 2}[button]
    move_to(x, y)
    time.sleep(0.03)
    for i in range(count):
        for et in (down, up):
            e = Q.CGEventCreateMouseEvent(None, et, (x, y), btn)
            Q.CGEventSetIntegerValueField(e, Q.kCGMouseEventClickState, i + 1)
            Q.CGEventPost(Q.kCGHIDEventTap, e)
        time.sleep(0.04)


def drag(x1, y1, x2, y2):
    Q = _q()
    move_to(x1, y1)
    time.sleep(0.03)
    _mouse(x1, y1, Q.kCGEventLeftMouseDown, 0)
    time.sleep(0.05)
    for i in range(1, 13):
        _mouse(x1 + (x2 - x1) * i / 12, y1 + (y2 - y1) * i / 12, Q.kCGEventLeftMouseDragged, 0)
        time.sleep(0.012)
    _mouse(x2, y2, Q.kCGEventLeftMouseUp, 0)


def scroll(dy, dx=0):
    Q = _q()
    Q.CGEventPost(Q.kCGHIDEventTap, Q.CGEventCreateScrollWheelEvent(None, Q.kCGScrollEventUnitLine, 2, int(dy), int(dx)))


def type_text(text):
    Q = _q()
    for ch in text:
        for down in (True, False):
            e = Q.CGEventCreateKeyboardEvent(None, 0, down)
            Q.CGEventKeyboardSetUnicodeString(e, len(ch), ch)
            Q.CGEventPost(Q.kCGHIDEventTap, e)
        time.sleep(0.008)


KEYCODE = {"return": 36, "enter": 36, "tab": 48, "space": 49, "delete": 51, "backspace": 51, "escape": 53, "esc": 53,
           "left": 123, "right": 124, "down": 125, "up": 126, "home": 115, "end": 119, "pageup": 116, "pagedown": 121,
           "forward_delete": 117, "a": 0, "s": 1, "d": 2, "f": 3, "h": 4, "g": 5, "z": 6, "x": 7, "c": 8, "v": 9, "b": 11,
           "q": 12, "w": 13, "e": 14, "r": 15, "y": 16, "t": 17, "o": 31, "u": 32, "i": 34, "p": 35, "l": 37, "j": 38,
           "k": 40, "n": 45, "m": 46, "1": 18, "2": 19, "3": 20, "4": 21, "5": 23, "6": 22, "7": 26, "8": 28, "9": 25,
           "0": 29, "[": 33, "]": 30, "-": 27, "=": 24, ",": 43, ".": 47, "/": 44, ";": 41, "'": 39, "`": 50,
           "f1": 122, "f2": 120, "f3": 99, "f4": 118, "f5": 96, "f6": 97, "f7": 98, "f8": 100, "f9": 101, "f10": 109,
           "f11": 103, "f12": 111}
MODS = {"cmd": "kCGEventFlagMaskCommand", "ctrl": "kCGEventFlagMaskControl", "alt": "kCGEventFlagMaskAlternate",
        "shift": "kCGEventFlagMaskShift"}
KEY_ALIAS = {"control": "ctrl", "command": "cmd", "meta": "cmd", "super": "cmd", "win": "cmd", "option": "alt",
             "opt": "alt", "return": "enter", "escape": "esc", "arrowleft": "left", "arrowright": "right",
             "arrowup": "up", "arrowdown": "down", "page_up": "pageup", "page_down": "pagedown", "del": "delete",
             "spacebar": "space", " ": "space"}


def norm_keys(keys, ctrl_is_cmd=True):
    """['Control','c'] / 'ctrl c' / 'cmd+shift+t' -> 'cmd+c' (our combo form). Mac habits: ctrl+<letter> -> cmd."""
    if isinstance(keys, str):
        keys = re.split(r"[+\s]+", keys.strip()) if keys.strip() not in ("+", " ") else [keys.strip() or "space"]
    out = [KEY_ALIAS.get(str(k).strip().lower(), str(k).strip().lower()) for k in keys if str(k).strip()]
    if ctrl_is_cmd and len(out) == 2 and out[0] == "ctrl" and len(out[1]) == 1 and out[1].isalnum():
        out[0] = "cmd"
    return "+".join(out)


def press_key(combo):
    parts = [p for p in combo.split("+") if p]
    if not parts:
        return
    Q = _q()
    kc = KEYCODE.get(parts[-1])
    if kc is None:
        return
    flags = 0
    for m in parts[:-1]:
        if m in MODS:
            flags |= getattr(Q, MODS[m])
    for down in (True, False):
        e = Q.CGEventCreateKeyboardEvent(None, kc, down)
        Q.CGEventSetFlags(e, flags)
        Q.CGEventPost(Q.kCGHIDEventTap, e)


def open_url(url):
    if not re.match(r"^https?://", url or "", re.I):
        raise ValueError("only http(s) addresses")
    subprocess.run(["open", url], capture_output=True, timeout=10)


# ---------------------------------------------------------------- parsing the two models' answers
def _split_calls(s):
    """'click(start_box='(1,2)') type(content='a, b)')' -> [('click', {...}), ...]; quotes and nesting respected."""
    calls, i, n = [], 0, len(s)
    while i < n:
        m = re.compile(r"([A-Za-z_]\w*)\s*\(").search(s, i)
        if not m:
            break
        name, j, args, depth = m.group(1), m.end(), {}, 1
        key, buf, quote = None, "", None
        while j < n and depth:
            ch = s[j]
            if quote:
                if ch == "\\" and j + 1 < n:
                    buf += ch + s[j + 1]; j += 2; continue
                if ch == quote:
                    quote = None
                else:
                    buf += ch
            elif ch in "'\"":
                quote = ch
            elif ch == "(":
                depth += 1; buf += ch
            elif ch == ")":
                depth -= 1
                if depth:
                    buf += ch
            elif ch == "," and depth == 1:
                if key is not None:
                    args[key] = buf.strip()
                key, buf = None, ""
            elif ch == "=" and depth == 1 and key is None:
                key, buf = buf.strip(), ""
            else:
                buf += ch
            j += 1
        if key is not None:
            args[key] = buf.strip()
        calls.append((name, args))
        i = j
    return calls


def _unescape(t):
    return (t or "").replace("\\n", "\n").replace("\\'", "'").replace('\\"', '"').replace("\\\\", "\\")


def _point(v):
    """'<|box_start|>(12,34)<|box_end|>' / '(12,34)' / '<point>12 34</point>' / '[x1,y1,x2,y2]' -> (x, y) or None."""
    if v is None:
        return None
    nums = [float(x) for x in re.findall(r"-?\d+(?:\.\d+)?", re.sub(r"<\|box_(?:start|end)\|>", "", str(v)))]
    if len(nums) >= 4:
        return ((nums[0] + nums[2]) / 2, (nums[1] + nums[3]) / 2)
    if len(nums) >= 2:
        return (nums[0], nums[1])
    return None


def parse_uitars(text, ctrl_is_cmd=True):
    """UI-TARS 'Thought: ...\\nAction: click(start_box=...)' -> (thought, [action dicts])."""
    t = text or ""
    tm = re.search(r"(?:Thought|Reflection)\s*:\s*(.*?)(?=\n\s*Action\s*:|\Z)", t, re.S)
    thought = (tm.group(1).strip() if tm else "")
    am = re.search(r"Action\s*:\s*(.*)\Z", t, re.S)
    acts = []
    for name, a in _split_calls(am.group(1) if am else t):
        name = name.lower()
        pt = _point(a.get("start_box") or a.get("point") or a.get("start_point"))
        if pt is None and (a.get("y1") or a.get("y")):                 # some write it in two pieces: click(start_box='141', y1=21)
            pt = _point(f"{a.get('start_box') or a.get('x1') or a.get('x') or ''} , {a.get('y1') or a.get('y')}")
        if name in ("click", "left_single"):
            pt and acts.append({"action": "left_click", "coordinate": pt})
        elif name in ("left_double", "double_click"):
            pt and acts.append({"action": "double_click", "coordinate": pt})
        elif name in ("right_single", "right_click"):
            pt and acts.append({"action": "right_click", "coordinate": pt})
        elif name in ("hover", "mouse_move", "move_to"):
            pt and acts.append({"action": "mouse_move", "coordinate": pt})
        elif name in ("drag", "select"):
            end = _point(a.get("end_box") or a.get("end_point"))
            if pt and end:
                acts.append({"action": "left_click_drag", "start_coordinate": pt, "coordinate": end})
        elif name in ("hotkey", "press", "keydown"):
            k = _unescape(a.get("key") or a.get("keys") or "")
            k and acts.append({"action": "key", "text": norm_keys(k, ctrl_is_cmd)})
        elif name == "type":
            c = _unescape(a.get("content") or a.get("text") or "")
            submit = c.endswith("\n")
            acts.append({"action": "type", "text": c.rstrip("\n")})
            if submit:
                acts.append({"action": "key", "text": "enter"})
        elif name == "scroll":
            acts.append({"action": "scroll", "coordinate": pt, "scroll_direction": (a.get("direction") or "down").lower(),
                         "scroll_amount": 5})
        elif name == "wait":
            acts.append({"action": "wait", "duration": 2})
        elif name in ("finished", "finish", "done"):
            acts.append({"action": "done", "text": _unescape(a.get("content") or "")})
        elif name in ("call_user", "calluser"):
            acts.append({"action": "call_user", "text": thought})
    return thought, acts


FARA_ACTIONS = ("key", "type", "mouse_move", "left_click", "scroll", "visit_url", "web_search", "history_back",
                "pause_and_memorize_fact", "wait", "terminate")


def parse_fara(text, ctrl_is_cmd=True):
    """Fara '<thought> <tool_call>{"name":"computer_use","arguments":{...}}</tool_call>' -> (thought, [actions])."""
    t = text or ""
    blocks = re.findall(r"<tool_call>\s*(.*?)\s*(?:</tool_call>|\Z)", t, re.S)
    thought = re.split(r"<tool_call>", t)[0].strip()
    thought = re.sub(r"</?think>", "", thought).strip()
    acts = []
    for b in blocks:
        try:
            obj = json.loads(b)
        except ValueError:
            m = re.search(r"\{.*\}", b, re.S)
            try:
                obj = json.loads(m.group(0)) if m else None
            except ValueError:
                obj = None
        if not isinstance(obj, dict):
            continue
        a = obj.get("arguments") or {}
        if isinstance(a, str):
            try:
                a = json.loads(a)
            except ValueError:
                a = {}
        act = str(a.get("action") or "").lower()
        pt = _point(a.get("coordinate")) if a.get("coordinate") is not None else None
        if act in ("left_click", "click"):
            pt and acts.append({"action": "left_click", "coordinate": pt})
        elif act in ("mouse_move", "hover"):
            pt and acts.append({"action": "mouse_move", "coordinate": pt})
        elif act == "type":
            if pt:
                acts.append({"action": "left_click", "coordinate": pt})
            if a.get("delete_existing_text"):
                acts.append({"action": "key", "text": "cmd+a"})
            acts.append({"action": "type", "text": str(a.get("text") or "")})
            if a.get("press_enter"):
                acts.append({"action": "key", "text": "enter"})
        elif act == "key":
            acts.append({"action": "key", "text": norm_keys(a.get("keys") or a.get("key") or [], ctrl_is_cmd)})
        elif act == "scroll":
            px = float(a.get("pixels") or 0)
            acts.append({"action": "scroll", "coordinate": pt, "scroll_direction": "up" if px > 0 else "down",
                         "scroll_amount": max(1, min(15, int(round(abs(px) / 60)) or 3))})
        elif act == "visit_url":
            acts.append({"action": "open_url", "url": str(a.get("url") or "")})
        elif act == "web_search":
            acts.append({"action": "web_search", "query": str(a.get("query") or "")})
        elif act == "history_back":
            acts.append({"action": "key", "text": "cmd+["})
        elif act == "pause_and_memorize_fact":
            acts.append({"action": "memo", "text": str(a.get("fact") or "")})
        elif act == "wait":
            acts.append({"action": "wait", "duration": float(a.get("time") or a.get("duration") or 2)})
        elif act == "terminate":
            acts.append({"action": "done", "text": thought, "status": a.get("status")})
    return thought, acts


def parse(fmt, text, ctrl_is_cmd=True):
    return (parse_fara if fmt == "fara" else parse_uitars)(text, ctrl_is_cmd)


# ---------------------------------------------------------------- prompts
UITARS_PROMPT = """You are a GUI agent. You are given a task and your action history, with screenshots. You need to perform the next action to complete the task.

## Output Format
```
Thought: ...
Action: ...
```

## Action Space

click(start_box='<|box_start|>(x1,y1)<|box_end|>')
left_double(start_box='<|box_start|>(x1,y1)<|box_end|>')
right_single(start_box='<|box_start|>(x1,y1)<|box_end|>')
drag(start_box='<|box_start|>(x1,y1)<|box_end|>', end_box='<|box_start|>(x3,y3)<|box_end|>')
hotkey(key='cmd c') # Split keys with a space and use lowercase. Do not use more than 3 keys in one hotkey action.
type(content='xxx') # Use escape characters \\', \\", and \\n in content part to ensure we can parse the content in normal python string format. If you want to submit your input, use \\n at the end of content.
scroll(start_box='<|box_start|>(x1,y1)<|box_end|>', direction='down or up or right or left') # Show more information on the `direction` side.
wait() # Sleep for 5s and take a screenshot to check for any changes.
finished(content='xxx') # Use escape characters \\', \\", and \\n in content part to ensure we can parse the content in normal python string format.
call_user() # Submit the task and call the user when the task is unsolvable, or when you need the user's help.

## Note
- Use English in `Thought` part.
- Write a small plan and finally summarize your next action (with its target element) in one sentence in `Thought` part.
{os_note}
{orders}- Never type a password, card number or one-time code: call_user() instead.
{danger}
## User Instruction
{task}
"""

FARA_TOOL = {"type": "function", "function": {
    "name": "computer_use",
    "description": "Use a mouse and keyboard to interact with a computer, and take screenshots. The screen's resolution is "
                   "{W}x{H}. Coordinates are (x, y) pixels on that screen.",
    "parameters": {"type": "object", "required": ["action"], "properties": {
        "action": {"type": "string", "enum": list(FARA_ACTIONS)},
        "keys": {"type": "array", "description": "keys for action=key, e.g. [\"Enter\"]"},
        "text": {"type": "string", "description": "text for action=type"},
        "press_enter": {"type": "boolean"}, "delete_existing_text": {"type": "boolean"},
        "coordinate": {"type": "array", "description": "(x, y) pixel coordinate"},
        "pixels": {"type": "number", "description": "scroll amount; positive up, negative down"},
        "url": {"type": "string"}, "query": {"type": "string"}, "fact": {"type": "string"},
        "time": {"type": "number", "description": "seconds to wait"},
        "status": {"type": "string", "enum": ["success", "failure"]}}}}}

FARA_SYSTEM = """You are a web automation agent that performs actions on websites to fulfill user requests by calling various tools.
You should stop execution at Critical Points. A Critical Point is any binding or irreversible step: checkout, purchase, payment, booking, sending an email or message, calling, placing an order, deleting, or entering a password or card number. Solve the task up until a Critical Point, then terminate and say it is ready for the user.
This computer is a Mac (shortcuts use Meta/cmd).

# Tools

You may call one or more functions to assist with the user query.

You are provided with function signatures within <tools></tools> XML tags:
<tools>
{tools}
</tools>

For each function call, return a json object with function name and arguments within <tool_call></tool_call> XML tags:
<tool_call>
{{"name": <function-name>, "arguments": <args-json-object>}}
</tool_call>"""


OS_NOTE = {"mac": "- This computer is a Mac: keyboard shortcuts use cmd (cmd c, cmd v, cmd l for the address bar, cmd tab).",
           "windows": "- This computer runs Windows: keyboard shortcuts use ctrl (ctrl c, ctrl v, ctrl l for the address bar, alt tab), "
                      "and the Start menu is the win key."}


# ---------------------------------------------------------------- the model call


# ---------------------------------------------------------------- standing orders: what somebody always wants (2.5.0). They are wishes; the laws are in the code and don't read them
def _orders_file():
    return os.path.join(tools.DATA, "hands_orders.json")


def orders(person):
    try:
        with open(_orders_file(), encoding="utf-8") as f:
            d = json.load(f)
        return [str(x)[:200] for x in d.get(str(person).lower(), [])][:10]
    except (OSError, ValueError, AttributeError):
        return []


def change_orders(person, do, text):
    now, text = orders(person), re.sub(r"\s+", " ", text).strip()[:200]
    do = do.strip().lower()
    if do == "add" and text:
        if len(now) >= 10:
            raise tools.ToolError("there are ten standing orders already; take one away first")
        now = [x for x in now if x.lower() != text.lower()] + [text]
    elif do == "remove":
        words = [w for w in re.findall(r"[a-z0-9]+", text.lower()) if len(w) > 2]
        gone = now if text.lower() in ("all", "everything", "all of them") else [x for x in now if words and all(w in x.lower() for w in words)]
        if not gone:
            raise tools.ToolError("there is no such standing order")
        now = [x for x in now if x not in gone]
    elif do != "show":
        raise tools.ToolError("add, show or remove?")
    if do != "show":
        try:
            with open(_orders_file(), encoding="utf-8") as f:
                d = json.load(f)
        except (OSError, ValueError):
            d = {}
        d[str(person).lower()] = now
        os.makedirs(tools.DATA, exist_ok=True)
        with open(_orders_file() + ".tmp", "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False)
        os.replace(_orders_file() + ".tmp", _orders_file())
    return {"ok": True, "orders": now, "say": {"add": "Noted, sir. I'll keep to that whenever I'm at the wheel.", "remove": "Gone, sir."}.get(do) or ("Your standing orders, sir: " + "; ".join(now) + "." if now else "There are none, sir.")}


# ---------------------------------------------------------------- Claude as the driver (2.5.0), off unless config.json names a brain
def claude_said(a):
    """"take over with Claude and open my notes": the page hands on everything behind "take over" as the task."""
    m = re.match(r"\s*(?:with|using|by)\s+claude\b[\s,:]*(?:and\s+|then\s+|to\s+)?(.*)$", str(a.get("task") or ""), re.I | re.S)
    if m:
        a.update(task=m.group(1).strip(), driver="claude")


def claude_wanted(cfg, a):
    """-> (brain, None) when this task is for Claude, (None, None) for the model at home, or (None, why not)"""
    if "claude" not in str(a.get("driver") or "").lower():
        return None, None
    import brainstream
    import stage_brain
    name = str(hcfg(cfg).get("claude") or "")
    b = (cfg.get("brains") or {}).get(name)
    if not b:
        return None, "Claude may not drive here: that is switched off (config.json, hands.claude)"
    ok, why = brainstream.usable(b)
    if not ok or b.get("api") != "anthropic":
        return None, f"I can't use Claude for that: {why or 'that brain is not Claude'}"
    if not stage_brain.may_spend(cfg):
        return None, "that costs money, and you may not spend any here"
    return b, None


def claude_words(cfg, a):
    if not claude_wanted(cfg, a)[0]:
        return ""
    return f". Claude does it: pictures of the screen go to Anthropic, and it costs money, ${float(hcfg(cfg).get('claude_dollars') or 1):.2f} at the most"


def call_model(h, messages, max_tokens=700):
    body = json.dumps({"model": h["model"], "messages": messages, "max_tokens": max_tokens, "temperature": 0.0, **(h.get("extra_body") or {})}).encode()
    headers = {"Content-Type": "application/json"}
    if str(h.get("api_key") or "none").lower() not in ("", "none"):
        headers["Authorization"] = "Bearer " + str(h["api_key"])
    req = urllib.request.Request(str(h["url"]).rstrip("/") + "/chat/completions", data=body, headers=headers)
    with languard.open_lan(req, 240, reason="hands: GUI model picks the next step") as r:
        d = json.load(r)
    return ((d.get("choices") or [{}])[0].get("message") or {}).get("content") or ""


def _img(b64):
    mime = "image/png" if str(b64).startswith("iVBOR") else "image/jpeg"     # Windows agents send PNG, Macs JPEG
    return {"type": "image_url", "image_url": {"url": f"data:{mime};base64," + b64}}


WEAK_AGAIN = 7 * 86400              # seconds: a model that found next to nothing is tried again after a week, its server may have been the reason
KNOWN = {}                         # address and model -> {"coords", "width", "grid", "closeup"}: what get_to_know() found
CHECK = os.path.join(ROOT, "workshop", "screen-check")
ONCE_MORE = "I can't use that answer. Say it again with one action from the list, written exactly in that form, with the position as numbers."


def answer(h, messages, model, once_more=True):
    """-> (what it wrote, thought, actions). A model that only describes what to click is asked once more for the place."""
    reply = model(h, messages)
    thought, acts = parse(h["format"], reply, h.get("ctrl_is_cmd", True))
    if not acts and once_more and str(reply or "").strip() and not RUN["stop"]:
        second = model(h, [*messages, {"role": "assistant", "content": reply}, {"role": "user", "content": ONCE_MORE}])
        said, acts = parse(h["format"], second, h.get("ctrl_is_cmd", True))
        if acts:
            reply, thought = second, thought or said
    return reply, thought, acts


def _known():
    if not KNOWN:
        try:
            with open(os.path.join(tools.DATA, "hands-models.json"), encoding="utf-8") as f:
                KNOWN.update({k: v for k, v in json.load(f).items() if isinstance(v, dict) and v.get("coords") in ("absolute", "relative1000")
                              and not (v.get("weak") and time.time() - (v.get("at") or 0) > WEAK_AGAIN)})
        except (OSError, ValueError, AttributeError):
            pass
    return KNOWN


def get_to_know(h, model=None, say=None):
    """Fills in h what nobody has set: how this model counts, what size of picture suits it and whether the close-up helps. It is shown a drawn screen once, with six small things to click, in one size after the
    other until it hits them all: under two minutes on a home machine. A server that fails is asked next time; a model that found next to nothing isn't, for a week."""
    say = say or (lambda s: None)
    unset = [k for k in ("coords", "width") if not h.get(k)]
    key = f"{str(h.get('url')).rstrip('/')} {h.get('model')} {h['format']}"
    got = _known().get(key)
    if unset and not got:
        say("I don't know this screen model yet, sir. I'm trying it on a drawn screen first; that takes a minute or two, once.")
        try:
            with open(os.path.join(CHECK, "where.json"), encoding="utf-8") as f:
                asked = json.load(f)
            got = _try_sizes(h, asked, model or call_model)
        except Exception as e:  # noqa: BLE001 - then it is tried as most of them do, and measured another time
            sys.stderr.write(f"[hands] the check of the screen model: {e.__class__.__name__}: {str(e)[:120]}\n")
        if got and not RUN["stop"]:
            KNOWN[key] = got
            sys.stderr.write(f"[hands] {h.get('model')}: {got}\n")
            try:
                os.makedirs(tools.DATA, exist_ok=True)
                with open(os.path.join(tools.DATA, "hands-models.json"), "w", encoding="utf-8") as f:
                    json.dump(KNOWN, f)
            except OSError:
                pass
    got = got or {}
    if got.get("weak") and unset:
        say(f"This screen model found only {got.get('hits', 0)} of {got.get('of', 6)} things on a drawn screen, sir, so it will often miss. A better one would help.")
    h["coords"] = h.get("coords") or got.get("coords") or "absolute"
    if not h.get("width"):
        h["width"], h["grid"] = got.get("width") or 0, got.get("grid") or 0
    if h.get("closeup") is None:
        h["closeup"] = got.get("closeup", True)
    if int(h.get("width") or 0) > 1600:                     # large pictures fill its memory: fewer of the earlier ones go along
        h["keep_images"] = min(2, int(h.get("keep_images") or 3))
    return h


def _try_sizes(h, asked, model):
    tried = []
    sizes = TRY_SIZES if h["format"] == "uitars" and not h.get("width") else ((int(h.get("width") or 1440), int(h.get("grid") or 32)),)
    for width, grid in sizes:
        w, high = send_size(16, 9, h["format"], width, grid)
        name = os.path.join(CHECK, f"{w}x{high}.png")
        if not os.path.isfile(name):                           # a size of the owner's own, or Fara's: only how it counts is found out, with the nearest picture
            name, w, high = os.path.join(CHECK, "1440x800.png"), 1440, 800
        with open(name, "rb") as f:
            shot = base64.b64encode(f.read()).decode()
        hits = {"absolute": 0, "relative1000": 0}
        for task, (x, y, wide, tall) in asked:
            if RUN["stop"]:
                return None
            _, _, acts = answer(h, build_messages(dict(h, orders=[]), task, False, [shot], [], w, high), model)
            p = next((a["coordinate"] for a in acts if a.get("coordinate")), None)
            for kind, (px, py) in {"absolute": (p[0] * 1000 / w, p[1] * 1000 / high), "relative1000": p}.items() if p else ():
                hits[kind] += x - 1 <= px <= x + wide + 1 and y - 1 <= py <= y + tall + 1
        kind = max(hits, key=hits.get)
        tried.append((hits[kind], -len(tried), kind, width, grid))
        if hits[kind] == len(asked):
            break
    best = max(tried)
    if best[0] < 2:                                           # hits by luck decide nothing: as most models do it, and it isn't examined again before every takeover
        return {"coords": "absolute", "closeup": True, "hits": best[0], "of": len(asked), "weak": True, "at": int(time.time())}
    found = {"coords": best[2], "closeup": best[0] < len(asked) - 1, "hits": best[0], "of": len(asked)}
    return dict(found, width=best[3], grid=best[4]) if len(sizes) > 1 else found


def build_messages(h, task, danger, shots, replies, sw, sh, memo=()):
    """History with only the newest keep_images screenshots kept as pictures (bounded prompt, as V8.1 did)."""
    keep = max(1, int(h.get("keep_images") or 3))
    first_kept = max(0, len(shots) - keep)
    since = max(0, len(replies) - LOOKS_BACK)
    def pic(i):
        return _img(shots[i]) if i >= first_kept else {"type": "text", "text": "(earlier screenshot omitted)"}
    if h["format"] == "fara":
        tool = json.loads(json.dumps(FARA_TOOL).replace("{W}", str(sw)).replace("{H}", str(sh)))
        msgs = [{"role": "system", "content": FARA_SYSTEM.format(tools=json.dumps(tool))}]
        intro = task + (" (This is close to a purchase or other final step: stop before it.)" if danger else "")
        if h.get("orders"):
            intro += "\nThe user always wants: " + "; ".join(h["orders"])
        if memo:
            intro += "\nFacts noted so far: " + "; ".join(memo)
        msgs.append({"role": "user", "content": [{"type": "text", "text": intro}, pic(0)]})
        for i, r in list(enumerate(replies))[since:]:
            msgs.append({"role": "assistant", "content": r})
            msgs.append({"role": "user", "content": [{"type": "text", "text": "Here is the screen after that action."}, pic(i + 1)]})
        return msgs
    d = "- This task is close to a purchase, payment or other final step: fill everything in, then call_user() before the final click.\n" if danger else ""
    msgs = [{"role": "user", "content": UITARS_PROMPT.replace("{os_note}", OS_NOTE.get(h.get("os") or "mac", OS_NOTE["mac"]))
             .replace("{orders}", "".join(f"- The user always wants: {x}\n" for x in h.get("orders") or [])).replace("{danger}", d).replace("{task}", task)}]
    for i, r in list(enumerate(replies))[since:]:
        msgs.append({"role": "user", "content": [pic(i)]})
        msgs.append({"role": "assistant", "content": r})
    msgs.append({"role": "user", "content": [pic(len(shots) - 1)]})
    return msgs


# ---------------------------------------------------------------- executing one action
def _to_points(pt, h, sw, sh, pw, ph):
    x, y = float(pt[0]), float(pt[1])
    if h.get("coords") == "relative1000":
        x, y = x * sw / 1000.0, y * sh / 1000.0
    x, y = max(0.0, min(sw - 1, x)), max(0.0, min(sh - 1, y))
    return int(x * pw / sw), int(y * ph / sh)


def describe(a):
    k = a.get("action")
    if k in ("left_click", "right_click", "double_click", "mouse_move") and a.get("coordinate"):
        return f"{k.replace('_', ' ')} at {tuple(int(v) for v in a['coordinate'])}"
    if k == "type":
        return f"type “{(a.get('text') or '')[:40]}”"
    if k == "key":
        return f"press {a.get('text')}"
    if k == "scroll":
        return f"scroll {a.get('scroll_direction')}"
    if k == "open_url":
        return f"open {a.get('url')}"
    if k == "web_search":
        return f"search the web for “{a.get('query')}”"
    return k.replace("_", " ")


def search_url(q):
    s = str((STATE["cfg"].get("web") or {}).get("searxng_url") or "").rstrip("/")
    s = "" if "//192.0.2." in s or "PUT" in s.upper() else s               # (the template's example is not one)
    return (s + "/search?q=" if s else "https://www.bing.com/search?q=") + urllib.parse.quote(q or "")


def execute(a, h, sw, sh, pw, ph, io=None):
    """Run one action through the Mac layer (io: a stand-in object for tests). True when the screen should settle."""
    io = io or sys.modules[__name__]
    k = a.get("action")
    pt = a.get("coordinate")
    if k in ("left_click", "right_click", "double_click", "triple_click") and pt:
        x, y = _to_points(pt, h, sw, sh, pw, ph)
        io.click_at(x, y, "right" if k == "right_click" else "left", {"double_click": 2, "triple_click": 3}.get(k, 1))
        return True
    if k == "mouse_move" and pt:
        io.move_to(*_to_points(pt, h, sw, sh, pw, ph))
        return False
    if k == "left_click_drag" and pt and a.get("start_coordinate"):
        x1, y1 = _to_points(a["start_coordinate"], h, sw, sh, pw, ph)
        x2, y2 = _to_points(pt, h, sw, sh, pw, ph)
        io.drag(x1, y1, x2, y2)
        return True
    if k == "type":
        io.type_text(a.get("text") or "")
        return True
    if k == "key":
        io.press_key(a.get("text") or "")
        return True
    if k == "scroll":
        if pt:
            io.move_to(*_to_points(pt, h, sw, sh, pw, ph))
        amt, d = int(a.get("scroll_amount") or 3), a.get("scroll_direction") or "down"
        io.scroll(-amt if d == "down" else amt if d == "up" else 0, -amt if d == "right" else amt if d == "left" else 0)
        return True
    if k == "open_url":
        io.open_url(a.get("url") or "")
        return True
    if k == "web_search":
        io.open_url(search_url(a.get("query")))
        return True
    if k == "wait":
        time.sleep(min(3.0, float(a.get("duration") or 1)))
    return False


ENTER = ("enter", "return", "kp_enter")
EDITING = {"a", "c", "v", "x", "z", "y", "f", "l", "t", "n", "w", "r", "b", "i", "u", "tab", "space", "home", "end", "left", "right", "up", "down", "pageup", "pagedown", "esc", "escape", "plus", "minus", "0"}


def sends(a):
    """Could this be the last press of something: Enter, alone or held with others (Ctrl+Enter sends in many programs), text that ends with one, or a shortcut that isn't one of the ordinary ones."""
    text = str(a.get("text") or "")
    if a.get("action") == "type":
        return bool(re.search(r"[\r\n]\s*$", text))
    keys = [k for k in re.split(r"[+\s]+|(?<=\w)-(?=\w)", text.lower()) if k]
    return any(k in ENTER for k in keys) or len(keys) > 1 and any(k in ("ctrl", "control", "cmd", "command", "meta", "super", "win", "alt", "option") for k in keys) and keys[-1] not in EDITING


def is_final_step(thought, a):
    """The code-level law: no final click on a purchase/payment/order/delete, no typing secrets."""
    k = a.get("action")
    said = f"{thought} {a.get('text') or ''}"
    if k in ("left_click", "double_click", "triple_click") or k in ("key", "type") and sends(a):
        if DANGER_STEP_RE.search(thought or ""):
            return "final"
    if k == "type" and SECRET_RE.search(said):
        return "secret"
    return None


# ---------------------------------------------------------------- the takeover loop
class MacIO:
    """The real thing. Tests swap in a fake with the same methods."""
    screen_points = staticmethod(lambda: screen_points())
    grab = staticmethod(lambda w, h: grab_screen(w, h))
    cursor = staticmethod(lambda: cursor_point())
    click_at = staticmethod(lambda *a, **k: click_at(*a, **k))
    move_to = staticmethod(lambda *a: move_to(*a))
    drag = staticmethod(lambda *a: drag(*a))
    type_text = staticmethod(lambda t: type_text(t))
    press_key = staticmethod(lambda c: press_key(c))
    scroll = staticmethod(lambda *a: scroll(*a))
    open_url = staticmethod(lambda u: open_url(u))


CLOSE = 3                         # a close-up shows a third of the screen's width and height


def second_look(h, task, thought, a, io, model, sw, sh, pw, ph):
    """The place it wants to click, shown again as sharp as the screen really is, and the model points once more. Big screens are sent much smaller than they are, and a small button is then only a few dots.
    -> (what it says now, the action), as it was when there is nothing to gain or no clear answer"""
    if h.get("closeup") is False or not getattr(io, "closeup", None) or a.get("action") not in ("left_click", "right_click", "double_click") or not a.get("coordinate"):
        return thought, a
    if getattr(io, "px", (pw, ph))[0] < 1.4 * sw:      # it saw nearly every dot already
        return thought, a
    x, y = _to_points(a["coordinate"], h, sw, sh, pw, ph)
    wide, high = pw // CLOSE, ph // CLOSE
    left, top = max(0, min(pw - wide, x - wide // 2)), max(0, min(ph - high, y - high // 2))
    try:
        shot = io.closeup(sw, sh, left, top, wide, high)
        if not shot:
            return thought, a
        reply = model(h, build_messages(dict(h, keep_images=1), f"{task}\nThis picture is a close-up of the part of the screen that matters now. Do only this one step: {thought or 'click the thing in the middle'}", False, [shot], [], sw, sh))
        said, acts = parse(h["format"], reply, h.get("ctrl_is_cmd", True))
    except Exception as e:  # noqa: BLE001
        if getattr(e, "stop_run", False):
            raise
        return thought, a
    if len(acts) != 1 or acts[0].get("action") != a["action"] or not acts[0].get("coordinate"):
        return thought, a
    cx, cy = _to_points(acts[0]["coordinate"], h, sw, sh, wide, high)
    if abs(left + cx - x) > .35 * wide or abs(top + cy - y) > .35 * high:      # somewhere else altogether: then the first look counts, which saw everything
        return thought, a
    full = ((left + cx + .5) * sw / pw, (top + cy + .5) * sh / ph)
    if h.get("coords") == "relative1000":
        full = (full[0] * 1000 / sw, full[1] * 1000 / sh)
    return f"{thought} {said}".strip(), dict(a, coordinate=full)


def run(task, person="", io=None, model=None, claude=None):
    """The takeover loop. io is the screen being driven: this Mac (MacIO) or a paired computer's agent
    (computers_link.RemoteIO): same methods, plus optional .os ("mac"/"windows"), .begin(task, seconds), .end()."""
    io, model = io or MacIO, model or call_model
    h = hcfg()
    h["os"], h["orders"] = getattr(io, "os", "mac"), orders(person)
    driver = None
    if h["os"] != "mac":
        h["ctrl_is_cmd"] = False                  # on Windows ctrl stays ctrl
    began = False
    try:
        if model is call_model and not claude:              # before the computer is taken over
            get_to_know(h, say=lambda s: emit("say", s))
            if RUN["stop"]:
                emit("done", "Stopped, sir.")
                return
        if hasattr(io, "begin"):
            io.begin(task, float(h.get("max_seconds") or 1500))
            began = True
        pw, ph = io.screen_points()
        sw, sh = send_size(pw, ph, h["format"], h.get("width"), h.get("grid"))
        shot = io.grab(sw, sh)
        if not shot:
            emit("error", getattr(io, "no_screen_hint", None) or "I can't see the screen, sir. Grant Screen Recording to the Python "
                          "that runs Jarvis (System Settings > Privacy & Security > Screen Recording), then ask again.")
            return
        if claude:
            import hands_claude
            h.update(coords="absolute", width=0, grid=0, closeup=h.get("closeup") is not False, max_steps=min(int(h.get("max_steps") or 400), int(h.get("claude_steps") or 60)))
            part = getattr(io, "closeup", None)
            driver = hands_claude.Claude(claude, task, (sw, sh), h["os"], "\n".join("  - " + x for x in h["orders"]), limit=h.get("claude_dollars") or 1.0,
                                         close=part and (lambda x, y, w, k: part(*send_size(max(1, int(w * pw / sw)), int(k * ph / sh), h["format"]), int(x * pw / sw), int(y * ph / sh), int(w * pw / sw), int(k * ph / sh))))
        danger = any(d in task.lower() for d in DANGER)
        shots, replies, memo = [shot], [], []
        last_cursor, t0, same = None, time.time(), ("", 0)
        for _step in range(int(h.get("max_steps") or 400)):
            if RUN["stop"]:
                emit("done", "Stopped, sir.")
                return
            if time.time() - t0 > float(h.get("max_seconds") or 1500):
                emit("done", "That has taken long enough, sir; I'll pause here.")
                return
            if last_cursor:
                cx, cy = io.cursor()
                if ((cx - last_cursor[0]) ** 2 + (cy - last_cursor[1]) ** 2) ** 0.5 > GRAB_LIMIT_PTS:
                    emit("done", "You've taken the wheel, sir; I'll step back.")
                    return
            reply = None
            for again in (False, True):                      # one hiccup in a long run is no reason to let go; two are
                try:
                    if driver:
                        reply = driver.step(shot)
                    else:
                        reply, thought, acts = answer(h, build_messages(h, task, danger, shots, replies, sw, sh, memo), model)
                    break
                except Exception as e:  # noqa: BLE001
                    if again or RUN["stop"]:
                        emit("error", f"{'Claude' if driver else 'The GUI model'} did not answer, sir: {str(e)[:140]}")
                        return
                    time.sleep(2)
            if RUN["stop"]:
                emit("done", "Stopped, sir.")
                return
            replies.append(reply)
            if driver:
                thought, acts = reply
                acts = [dict(a, text=norm_keys(a.get("text") or "", h.get("ctrl_is_cmd", True))) if a["action"] == "key" else a for a in acts] if acts else [{"action": "done", "text": thought}]
            if thought:
                emit("say", thought[:240])
            if not acts:
                emit("error", "The model gave me no action I understand, sir, so I've stopped.")
                return
            now = json.dumps(acts, sort_keys=True, default=str)
            same = (now, same[1] + 1 if now == same[0] else 1)
            if same[1] >= SAME_AGAIN:
                emit("done", "I keep doing the same thing and it leads nowhere, sir, so I've stopped.")
                return
            for a in acts:
                if RUN["stop"]:
                    emit("done", "Stopped, sir.")
                    return
                if a["action"] == "done":
                    emit("done", (a.get("text") or "Done, sir.").strip() or "Done, sir.")
                    return
                if a["action"] == "call_user":
                    emit("done", "I need you for this step, sir" + (f": {a['text'][:160]}" if a.get("text") else "."))
                    return
                if a["action"] == "memo":
                    memo.append(a.get("text") or "")
                    continue
                law, say = is_final_step(thought, a), thought
                if not law and not driver:
                    say, a = second_look(h, task, thought, a, io, model, sw, sh, pw, ph)
                    law = is_final_step(say, a)
                    if RUN["stop"]:
                        emit("done", "Stopped, sir.")
                        return
                if law == "final":
                    emit("done", "It's ready for your click, sir. I've stopped before anything final.")
                    return
                if law == "secret":
                    emit("done", "That wants a password or a card number, sir, which I never type. Over to you.")
                    return
                emit("action", describe(a))
                try:
                    settle = execute(a, h, sw, sh, pw, ph, io)
                except Exception as e:  # noqa: BLE001
                    if getattr(e, "stop_run", False):        # the agent says sir grabbed the mouse, or stopped it there
                        emit("done", str(e))
                        return
                    emit("error", f"That action slipped, sir: {str(e)[:100]}")
                    settle = False
                time.sleep(0.4 if settle else 0.15)
            last_cursor = io.cursor()
            shot = io.grab(sw, sh)
            if not shot:
                emit("error", "I lost sight of the screen, sir.")
                return
            shots.append(shot)
            for i in range(len(shots) - max(1, int(h.get("keep_images") or 3)) - 1, -1, -1):      # pictures it is not sent any more
                if shots[i] is None:
                    break
                shots[i] = None
        emit("done", "I've done what I safely can in one go, sir.")
    except Exception as e:  # noqa: BLE001
        emit("done" if getattr(e, "stop_run", False) else "error", str(e) if getattr(e, "stop_run", False) else f"Something went wrong, sir: {str(e)[:140]}")
    finally:
        if began:
            try:
                io.end()
            except Exception:  # noqa: BLE001
                pass
        RUN["active"] = False
        RUN["stop"] = False


_START_LOCK = threading.Lock()


def start(task, person="", io=None, model=None, claude=None):
    with _START_LOCK:                              # the chat tool and /hands_go can't both take the wheel
        if RUN["active"]:
            return False
        RUN.update({"active": True, "stop": False, "task": task, "started": time.time(), "person": person})
    with EV_LOCK:
        EVENTS.clear()
    threading.Thread(target=run, args=(task, person, io, model, claude), daemon=True, name="hands").start()
    return True


# ---------------------------------------------------------------- guide mode: point, don't touch
def show_me(question, io=None, model=None):
    """One look at the screen; the model's next click becomes a sentence. Nothing is clicked."""
    io, model = io or MacIO, model or call_model
    h = hcfg()
    if model is call_model:
        get_to_know(h)
    pw, ph = io.screen_points()
    sw, sh = send_size(pw, ph, h["format"], h.get("width"), h.get("grid"))
    shot = io.grab(sw, sh)
    if not shot:
        return {"ok": False, "error": "I can't see the screen: Screen Recording isn't granted to the Python that runs Jarvis."}
    _, thought, acts = answer(h, build_messages(h, f"Show the user how to: {question}. Point at the ONE thing to click next.", False, [shot], [], sw, sh), model)
    target = next((a for a in acts if a.get("coordinate")), None)
    if not target:
        return {"ok": True, "say": thought[:300] or "I couldn't find it on this screen, sir."}
    x, y = _to_points(target["coordinate"], h, sw, sh, pw, ph)
    return {"ok": True, "say": (thought[:300] or describe(target)),
            "point": [x, y]}


# ---------------------------------------------------------------- tools
def _takeover(cfg, person, a):
    task = str(a.get("task") or "").strip()
    if not task:
        raise tools.ToolError("what should I do on the Mac, sir?")
    if not start(task, person):
        raise tools.ToolError("I'm already at the wheel; say stop first")
    return {"ok": True, "say": "Taking the wheel, sir. Say stop, or move the mouse, and I'll let go."}


def _stop(cfg, person, a):
    was = RUN["active"]
    RUN["stop"] = True
    PENDING.clear()
    return {"ok": True, "say": "Hands off, sir." if was else "I wasn't at the wheel, sir."}


def _show(cfg, person, a):
    return show_me(str(a.get("question") or ""))


HANDS_WORDS = (r"take (?:the )?wheel|take over|takeover|drive (?:the |my )?(?:mac|computer|screen)|control (?:the |my )?(?:mac|computer|mouse)|"
               r"show me how|point (?:at|to)|where do i click|fill (?:it |this |the form )?(?:in|out)|on (?:the |my )?screen|"
               r"stop|let go|hands off|do it for me|(?:hand|give) (?:me )?(?:back )?(?:the )?(?:screen|wheel|mouse|controls?)(?: back)?|"
               r"i'?ll take it from here|my turn")


def register_tools():
    tools.group_words("hands", HANDS_WORDS)
    avail = lambda cfg: configured(cfg)  # noqa: E731
    tools.register("computer_takeover",
                   "Take control of this Mac's mouse and keyboard to do a task on screen for sir (fill in a form, click "
                   "through settings, work an app with no other tool). Always asks sir first. Stops before any purchase, "
                   "payment or delete, never types passwords, and lets go when sir moves the mouse or says stop.",
                   {"task": {"type": "string", "description": "the task, in sir's words", "required": True}},
                   "secure", _takeover, available=avail, group="hands",
                   summary=lambda a: f"take control of the Mac's mouse and keyboard to: {a.get('task')}")
    tools.register("computer_stop", "Stop controlling the Mac right now and hand the screen back (sir said stop, hands off, let go, hand me back the screen).", {},
                   "act", _stop, available=lambda cfg: IS_MAC, group="hands")
    tools.register("computer_show_me",
                   "Look at the Mac's screen and point (an arrow on screen) at what sir should click next for something he "
                   "wants to learn to do. Clicks nothing.",
                   {"question": {"type": "string", "description": "what sir wants to do", "required": True}},
                   "act", _show, available=avail, group="hands")


if IS_MAC:
    register_tools()


# ---------------------------------------------------------------- boot, status, HTTP
def boot(cfg):
    STATE["cfg"] = cfg
    if IS_MAC and configured(cfg):
        h = hcfg(cfg)
        print(f"  hands: {h['format']} model {h['model']} @ {h['url']} (needs Screen Recording + Accessibility)", flush=True)


def status(cfg):
    if not IS_MAC:
        return {"available": False, "why": "Mac only"}
    h = hcfg(cfg)
    return {"available": configured(cfg), "format": h["format"], "model": h["model"], "active": RUN["active"]}


def _local_client(handler):
    try:
        return languard.is_this_machine(handler.client_address[0])
    except Exception:  # noqa: BLE001
        return False


def handle(handler, method, raw_path, payload):
    if not IS_MAC:
        return False
    path = raw_path.split("?")[0]
    if method == "GET" and path == "/api/hands":
        q = urllib.parse.parse_qs(urllib.parse.urlsplit(raw_path).query)
        try:
            since = int((q.get("since") or ["0"])[0])
        except ValueError:
            since = 0
        evs, total = events_since(since)
        handler._json({"active": RUN["active"], "task": RUN["task"], "events": evs, "total": total,
                       "available": configured()})
        return True
    if method != "POST" or not path.startswith("/hands_"):
        return False
    p = payload or {}
    if path == "/hands_stop":                       # anyone on the LAN may always STOP
        RUN["stop"] = True
        PENDING.clear()
        handler._json({"stopping": True})
        return True
    if not (hcfg().get("allow_remote") or _local_client(handler)):
        handler._json({"error": "only someone sitting at this Mac can hand me the wheel"}, 403)
        return True
    if path == "/hands_request":
        task = str(p.get("task") or "").strip()
        if not task:
            handler._json({"error": "what should I do, sir?"}, 400)
            return True
        if RUN["active"]:
            handler._json({"error": "I'm already at the wheel, sir; say stop first."}, 409)
            return True
        cid = os.urandom(6).hex()
        PENDING.clear()
        PENDING[cid] = (task, time.time())
        danger = any(d in task.lower() for d in DANGER)
        handler._json({"confirm_id": cid, "task": task, "danger": danger,
                       "ask": "May I take the wheel, sir?" + (" I'll fill things in but stop before anything final." if danger else "")})
        return True
    if path == "/hands_go":
        item = PENDING.pop(str(p.get("confirm_id") or ""), None)      # a confirm id is required: no id, no takeover
        if not item or time.time() - item[1] > tools.PENDING_TTL:
            handler._json({"error": "ask me first, sir (that permission has expired)"}, 400)
            return True
        if not start(item[0], str(p.get("person") or "")):
            handler._json({"error": "already driving, sir"}, 409)
            return True
        handler._json({"started": True, "task": item[0]})
        return True
    return False


# Only the people named in hands.people (default: Sam) may hand Jarvis the Mac, whichever device they ask from.
def who_may(cfg):
    """Who may hand over a computer: "hands": {"people": [...]}, else everyone this copy is for. (A child's own switch, off by itself, is asked besides: kid_limits.py.)"""
    cfg = cfg or {}
    return [str(x) for x in (cfg.get("hands") or {}).get("people") or cfg.get("people") or []]


def _people_gate():
    t = tools.TOOLS.get("computer_takeover")
    if not t:
        return
    inner = t["fn"]

    def gated(cfg, person, a):
        allowed = who_may(cfg)
        if str(person).lower() not in [x.lower() for x in allowed]:
            raise tools.ToolError(f"only {', '.join(allowed) or 'the people named in config.json'} may hand me the Mac")
        return inner(cfg, person, a)
    t["fn"] = gated


_people_gate()
