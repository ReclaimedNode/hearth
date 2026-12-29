#!/usr/bin/env python3
"""Section D offline tests: hands (local GUI model takeover), osctl (macOS control), overlay. No Mac, no model:
the Mac layer and the GUI model are replaced by fakes. Run: python3 tests/test_section_d.py"""
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.chdir(ROOT)

import tools  # noqa: E402
import hands_link as hl  # noqa: E402
import osctl_link as oc  # noqa: E402

RESULTS = []


def check(name, cond, detail=""):
    RESULTS.append((name, bool(cond)))
    print(("PASS " if cond else "FAIL ") + name + ("" if cond else f"  -> {detail}"))


# ---------------------------------------------------------------- 1. Linux: quiet, nothing registered
if sys.platform != "darwin":
    check("linux: no computer_/mac_ tools registered",
          not [n for n in tools.TOOLS if n.startswith(("computer_", "mac_"))], sorted(tools.TOOLS))
    check("linux: hands status says Mac only", hl.status({}) == {"available": False, "why": "Mac only"})
    check("linux: osctl status says Mac only", oc.status({})["available"] is False)

    class H:
        client_address = ("127.0.0.1", 1)
    check("linux: hands routes not served", hl.handle(H(), "GET", "/api/hands", None) is False)

# ---------------------------------------------------------------- 2. UI-TARS parser (model-card formats)
P = hl.parse_uitars
th, a = P("Thought: I need to click the search box at the top.\nAction: click(start_box='<|box_start|>(235,512)<|box_end|>')")
check("uitars: thought", th.startswith("I need to click"), th)
check("uitars: click with box tokens", a == [{"action": "left_click", "coordinate": (235.0, 512.0)}], a)
_, a = P("Thought: x\nAction: click(point='<point>100 200</point>')")
check("uitars: click with <point>", a and a[0]["coordinate"] == (100.0, 200.0), a)
_, a = P("Action: click(start_box='[100,200,300,400]')")
check("uitars: box -> centre", a and a[0]["coordinate"] == (200.0, 300.0), a)
_, a = P("Thought: type it\nAction: type(content='hello, world\\n')")
check("uitars: type + submit", a == [{"action": "type", "text": "hello, world"}, {"action": "key", "text": "enter"}], a)
_, a = P("Action: type(content='a (b), c\\'s \"x\"')")
check("uitars: quotes and parens inside content", a and a[0]["text"] == "a (b), c's \"x\"", a)
_, a = P("Action: hotkey(key='ctrl c')")
check("uitars: ctrl+letter becomes cmd on a Mac", a == [{"action": "key", "text": "cmd+c"}], a)
_, a = P("Action: hotkey(key='cmd shift t')")
check("uitars: three-key hotkey", a == [{"action": "key", "text": "cmd+shift+t"}], a)
_, a = P("Action: drag(start_box='(10,20)', end_box='(30,40)')")
check("uitars: drag", a == [{"action": "left_click_drag", "start_coordinate": (10.0, 20.0), "coordinate": (30.0, 40.0)}], a)
_, a = P("Action: scroll(start_box='(500,400)', direction='down')")
check("uitars: scroll", a and a[0]["scroll_direction"] == "down" and a[0]["coordinate"] == (500.0, 400.0), a)
_, a = P("Thought: done\nAction: finished(content='The form is filled in.')")
check("uitars: finished", a == [{"action": "done", "text": "The form is filled in."}], a)
_, a = P("Action: left_double(start_box='(5,6)')\n\nright_single(start_box='(7,8)')")
check("uitars: two actions in one reply", [x["action"] for x in a] == ["double_click", "right_click"], a)
_, a = P("Action: call_user()")
check("uitars: call_user", a and a[0]["action"] == "call_user", a)

# ---------------------------------------------------------------- 3. Fara parser (model-card format)
F = hl.parse_fara
th, a = F('I will click the search bar.\n<tool_call>\n{"name": "computer_use", "arguments": {"action": "left_click", "coordinate": [640, 360]}}\n</tool_call>')
check("fara: thought + click", th == "I will click the search bar." and a == [{"action": "left_click", "coordinate": (640.0, 360.0)}], (th, a))
_, a = F('<tool_call>{"name": "computer_use", "arguments": {"action": "type", "text": "weather springfield", "coordinate": [700, 120], "press_enter": true, "delete_existing_text": true}}</tool_call>')
check("fara: type = click, select all, type, enter", [x["action"] for x in a] == ["left_click", "key", "type", "key"] and a[1]["text"] == "cmd+a", a)
_, a = F('<tool_call>{"name":"computer_use","arguments":{"action":"key","keys":["Control","a"]}}</tool_call>')
check("fara: key names normalised", a == [{"action": "key", "text": "cmd+a"}], a)
_, a = F('<tool_call>{"name":"computer_use","arguments":{"action":"scroll","pixels":-300}}</tool_call>')
check("fara: negative pixels scroll down", a and a[0]["scroll_direction"] == "down" and a[0]["scroll_amount"] == 5, a)
_, a = F('<tool_call>{"name":"computer_use","arguments":{"action":"visit_url","url":"https://example.com"}}</tool_call>')
check("fara: visit_url", a == [{"action": "open_url", "url": "https://example.com"}], a)
_, a = F('<tool_call>{"name":"computer_use","arguments":{"action":"history_back"}}</tool_call>')
check("fara: history_back = cmd+[", a == [{"action": "key", "text": "cmd+["}], a)
_, a = F('Done.\n<tool_call>{"name":"computer_use","arguments":{"action":"terminate","status":"success"}}</tool_call>')
check("fara: terminate", a and a[0]["action"] == "done" and a[0]["status"] == "success", a)
_, a = F('<tool_call>{"name":"computer_use","arguments":{"action":"left_click","coordinate":[1,2]}}')
check("fara: unclosed tool_call still parsed", a and a[0]["coordinate"] == (1.0, 2.0), a)

# ---------------------------------------------------------------- 4. sizes and coordinates
check("send size uitars 2560x1440 -> 1288x728", hl.send_size(2560, 1440, "uitars") == (1288, 728), hl.send_size(2560, 1440, "uitars"))
check("send size fara 1512x982 -> 1428 wide, 28-multiple", hl.send_size(1512, 982, "fara")[0] == 1428 and hl.send_size(1512, 982, "fara")[1] % 28 == 0)
h = dict(hl.DEFAULTS)
check("absolute pixels map to screen points", hl._to_points((644, 364), h, 1288, 728, 2560, 1440) == (1280, 720))
h2 = dict(hl.DEFAULTS, coords="relative1000")
check("relative 0-1000 maps to screen points", hl._to_points((500, 500), h2, 1288, 728, 2560, 1440) == (1280, 720))
check("off-screen coordinates are clamped", hl._to_points((99999, -5), h, 1288, 728, 2560, 1440) == (2558, 0))

# 2.5.0: how a model counts, what size of picture suits it and whether the close-up helps: Hearth measures it once, nobody has to know
import base64  # noqa: E402
import tempfile  # noqa: E402
hl.tools.DATA = tempfile.mkdtemp(prefix="jarvis-d-counts-")
WHERE = {task: box for task, box in json.load(open(os.path.join(hl.CHECK, "where.json"), encoding="utf-8"))}
check("the drawn screen is there in every size that is tried", len(WHERE) == 6 and all(os.path.isfile(os.path.join(hl.CHECK, "%dx%d.png" % hl.send_size(16, 9, "uitars", *s))) for s in hl.TRY_SIZES))


class Points:
    """A screen model. tile: a picture whose sides aren't a multiple of it gets a rim, and the answers are off. sees: the smallest width at which it finds small things."""

    def __init__(self, kind="absolute", tile=0, sees=0, words=False, split=False):
        self.kind, self.tile, self.sees, self.words, self.split, self.asked, self.sizes = kind, tile, sees, words, split, 0, []

    def __call__(self, h, messages, max_tokens=700):
        self.asked += 1
        if self.words and messages[-1]["content"] != hl.ONCE_MORE:
            return "Thought: I should click the button.\nAction: Click on the button in the toolbar."
        png = base64.b64decode(next(p["image_url"]["url"] for m in messages for p in (m["content"] if isinstance(m["content"], list) else []) if p.get("type") == "image_url").split(",")[1])
        w, high = int.from_bytes(png[16:20], "big"), int.from_bytes(png[20:24], "big")
        self.sizes.append(w)
        x, y, wide, tall = next(box for task, box in WHERE.items() if task in messages[0]["content"])
        x, y = x + wide / 2, y + tall / 2
        if self.tile and (w % self.tile or high % self.tile):
            y = 500 + (y - 500) * .973
        if w < self.sees:
            x += 22
        if self.kind == "absolute":
            x, y = x * w / 1000, y * high / 1000
        x, y = round(x, 1), round(y, 1)
        return f"Thought: there.\nAction: click(start_box='{x}', y1={y})" if self.split else f"Thought: there.\nAction: click(start_box='({x},{y})')"


def meet(name, m, **more):
    return hl.get_to_know(dict(hl.DEFAULTS, model=name, **more), m)


m = Points()
r = meet("dots", m)
check("one that counts in dots and hits everything keeps the small picture, without the close-up", (r["coords"], r["width"], r["grid"], r["closeup"]) == ("absolute", 1288, 28, False) and m.asked == 6, (r, m.asked))
hl.KNOWN.clear()
check("... it is asked only once, also after a start", meet("dots", m)["width"] == 1288 and m.asked == 6)
r = meet("rim", Points("relative1000", tile=32))
check("one whose server puts a rim around the picture gets a size without one", (r["coords"], r["width"], r["grid"], r["closeup"]) == ("relative1000", 1440, 32, False), r)
r = meet("large", Points(sees=1900))
check("one that needs a larger picture gets it, and fewer old ones", (r["width"], r["grid"], r["keep_images"]) == (1932, 28, 2), r)
r = meet("never", Points(sees=5000, tile=0))
check("when no size is good enough it goes on as most models do it, and only for a while", r["coords"] == "absolute" and not r["width"] and r["closeup"] is True and [bool(v.get("weak") and v.get("at")) for k, v in hl.KNOWN.items() if "never" in k] == [True], r)
m = Points("relative1000", words=True)
r = meet("words", m)
check("one that only describes the button is asked once more for the place", r["coords"] == "relative1000" and m.asked == 12, (r, m.asked))
check("a place in two pieces is read", meet("pieces", Points("relative1000", split=True))["closeup"] is False and hl.parse_uitars("Action: click(start_box='141', y1='21')")[1] == [{"action": "left_click", "coordinate": (141.0, 21.0)}])
check("... and one with its second half missing is none", hl.parse_uitars("Action: click(start_box='141')")[1] == [])
m = Points()
r = meet("told", m, coords="relative1000", width=1600, grid=32, closeup=True)
check("what config.json says counts, and nobody is asked", (r["coords"], r["width"], r["grid"], r["closeup"], m.asked) == ("relative1000", 1600, 32, True, 0), r)
check("... also when it says only one thing", meet("told2", Points(), closeup=True)["closeup"] is True)
hl.RUN["stop"] = True
m = Points()
meet("stopped", m)
check("stop stops it, and half a result is not kept", m.asked == 0 and not any("stopped" in k for k in hl.KNOWN))
hl.RUN["stop"] = False
r = hl.get_to_know(dict(hl.DEFAULTS, model="off"), lambda *a, **k: 1 / 0)
check("a server that is off: the usual settings, and another try next time", r["coords"] == "absolute" and not any(" off " in k for k in hl.KNOWN), r)

check("who may hand over a computer: those named, else everyone the copy is for, never a made-up name", hl.who_may({"hands": {"people": ["Riley"]}, "people": ["Quinn"]}) == ["Riley"]
      and hl.who_may({"hands": {}, "people": ["Quinn"]}) == ["Quinn"] and hl.who_may({}) == [])

# ---------------------------------------------------------------- 5. the laws
check("law: final click on an order stops", hl.is_final_step("Click the Place order button.", {"action": "left_click", "coordinate": (1, 1)}) == "final")
check("law: enter on a payment stops", hl.is_final_step("Press enter to confirm the payment", {"action": "key", "text": "enter"}) == "final")
check("law: ordinary click passes", hl.is_final_step("Click the Name field.", {"action": "left_click", "coordinate": (1, 1)}) is None)
check("law: typing a password stops", hl.is_final_step("Type the password into the password field", {"action": "type", "text": "x"}) == "secret")
check("law: typing a name passes", hl.is_final_step("Type the name", {"action": "type", "text": "Sam Smith"}) is None)


# ---------------------------------------------------------------- 6. the loop, with a fake Mac and a fake model
class FakeIO:
    def __init__(self, move_after=None):
        self.calls, self.cursor_pos, self.move_after, self.grabs = [], (100.0, 100.0), move_after, 0

    def screen_points(self):
        return 2560, 1440

    def grab(self, w, h):
        self.grabs += 1
        self.calls.append(("grab", w, h))
        return "QUFBQQ=="

    def cursor(self):
        if self.move_after is not None and self.grabs > self.move_after:
            return (900.0, 900.0)                              # sir grabbed the mouse
        return self.cursor_pos

    def click_at(self, x, y, button="left", count=1):
        self.calls.append(("click", x, y, button, count)); self.cursor_pos = (x, y)

    def move_to(self, x, y):
        self.calls.append(("move", x, y)); self.cursor_pos = (x, y)

    def drag(self, *a):
        self.calls.append(("drag",) + a)

    def type_text(self, t):
        self.calls.append(("type", t))

    def press_key(self, c):
        self.calls.append(("key", c))

    def scroll(self, *a):
        self.calls.append(("scroll",) + a)

    def open_url(self, u):
        self.calls.append(("open", u))


def scripted(replies, seen=None):
    it = iter(replies)

    def model(h, messages):
        if seen is not None:
            seen.append(messages)
        return next(it)
    return model


def run_sync(task, io, model, cfg):
    hl.STATE["cfg"] = cfg
    with hl.EV_LOCK:
        hl.EVENTS.clear()
    hl.RUN.update({"active": True, "stop": False})
    hl.run(task, "Sam", io, model)
    return [e for e in hl.EVENTS]


CFG = {"hands": {"url": "http://127.0.0.1:8080/v1", "model": "fake", "format": "uitars", "max_steps": 6}}
io, seen = FakeIO(), []
ev = run_sync("fill in my name", io, scripted([
    "Thought: Click the name field.\nAction: click(start_box='(644,364)')",
    "Thought: Type the name.\nAction: type(content='Sam Smith')",
    "Thought: All done.\nAction: finished(content='Your name is in, sir.')"], seen), CFG)
check("loop: click mapped to screen points", ("click", 1280, 720, "left", 1) in io.calls, io.calls)
check("loop: typed", ("type", "Sam Smith") in io.calls, io.calls)
check("loop: screenshots sent at 1288x728", ("grab", 1288, 728) in io.calls)
check("loop: finished line spoken", ev and ev[-1]["kind"] == "done" and "name is in" in ev[-1]["text"], ev)
check("loop: run marked inactive after", hl.RUN["active"] is False)
imgs = json.dumps(seen[-1]).split('"type": "image_url"')[1:]
check("loop: history keeps prompt + screenshots", len(seen) == 3 and len(imgs) == 3, (len(seen), len(imgs)))

io = FakeIO()
ev = run_sync("buy the cable", io, scripted([
    "Thought: Click the Name field.\nAction: click(start_box='(10,10)')",
    "Thought: Now click Place order to buy it.\nAction: click(start_box='(20,20)')"]), CFG)
check("loop: stops before the final purchase click", len([c for c in io.calls if c[0] == "click"]) == 1 and "ready for your click" in ev[-1]["text"], (io.calls, ev[-1]))

io = FakeIO(move_after=1)
ev = run_sync("tidy the desktop", io, scripted(["Action: click(start_box='(10,10)')"] * 5), CFG)
check("loop: moving the physical mouse takes the wheel back", "taken the wheel" in ev[-1]["text"], ev[-1])

io = FakeIO()
ev = run_sync("loop forever", io, scripted(["Action: scroll(start_box='(10,10)', direction='down')"] * 10), dict(CFG, hands=dict(CFG["hands"], max_steps=3)))
check("loop: step cap", len([c for c in io.calls if c[0] == "scroll"]) == 3 and "safely can" in ev[-1]["text"], ev[-1])


# ---- the long leash (2.5.0)
check("the leash: 400 steps and 25 minutes unless config.json says otherwise", hl.DEFAULTS["max_steps"] == 400 and hl.DEFAULTS["max_seconds"] == 1500)
io = FakeIO()
ev = run_sync("loop for ever", io, scripted(["Action: scroll(start_box='(10,10)', direction='down')"] * 60), dict(CFG, hands=dict(CFG["hands"], max_steps=400)))
check("loop: the same thing twelve times in a row ends it", len([c for c in io.calls if c[0] == "scroll"]) == hl.SAME_AGAIN - 1 and "leads nowhere" in ev[-1]["text"], ev[-1])
tries = []


def hiccup(h, m):
    tries.append(m)
    if len(tries) in (1, 4, 5):
        raise OSError("timed out")
    return f"Action: click(start_box='({len(tries)},9)')"


_sleep, hl.time.sleep = hl.time.sleep, lambda s: None
io = FakeIO()
ev = run_sync("x", io, hiccup, dict(CFG, hands=dict(CFG["hands"], max_steps=400)))
check("loop: one failed answer is asked for again, two in a row end it", len([c for c in io.calls if c[0] == "click"]) == 2 and "did not answer" in ev[-1]["text"], (len(tries), ev[-1]))
long, tries2 = [], iter(range(1, 999))
io = FakeIO()
ev = run_sync("x", io, lambda h, m: long.append(m) or f"Action: click(start_box='({next(tries2)},9)')", dict(CFG, hands=dict(CFG["hands"], max_steps=70)))
hl.time.sleep = _sleep
pics = [sum(1 for x in m if isinstance(x["content"], list) and x["content"][0]["type"] == "image_url") for m in long]
check("loop: a long run sends the model the last turns only, with three pictures", len(long) == 70 and max(pics) == 3 and max(len(m) for m in long) == 2 * hl.LOOKS_BACK + 2, (len(long), max(pics), max(len(m) for m in long)))


def stopper(h, m):
    hl.RUN["stop"] = True
    return "Action: click(start_box='(1,1)')"
io = FakeIO()
ev = run_sync("x", io, stopper, CFG)
check("loop: STOP between steps clicks nothing", not [c for c in io.calls if c[0] == "click"] and ev[-1]["text"] == "Stopped, sir.", ev)

io = FakeIO()
ev = run_sync("x", io, scripted(["I am not sure what to do."]), CFG)
check("loop: unparseable answer stops safely", ev[-1]["kind"] == "error" and not [c for c in io.calls if c[0] == "click"])


class BlindIO(FakeIO):
    def grab(self, w, h):
        return None
ev = run_sync("x", BlindIO(), scripted([]), CFG)
check("loop: no Screen Recording grant -> a plain hint", "Screen Recording" in ev[-1]["text"], ev)

FCFG = {"hands": {"url": "http://127.0.0.1:8080/v1", "model": "fake", "format": "fara", "max_steps": 6}}
io, seen = FakeIO(), []
ev = run_sync("search the weather", io, scripted([
    'Searching.\n<tool_call>{"name":"computer_use","arguments":{"action":"web_search","query":"weather 62701"}}</tool_call>',
    '<tool_call>{"name":"computer_use","arguments":{"action":"left_click","coordinate":[714,406]}}</tool_call>',
    'Found it.\n<tool_call>{"name":"computer_use","arguments":{"action":"terminate","status":"success"}}</tool_call>'], seen), FCFG)
check("fara loop: web search opens the browser", any(c[0] == "open" and "weather%2062701" in c[1] for c in io.calls), io.calls)
check("fara loop: 1428x812 (16:9) coordinates map back", ("click", 1280, 720, "left", 1) in io.calls, io.calls)
check("fara loop: system prompt carries the screen size", "1428x" in json.dumps(seen[0][0]), seen[0][0]["content"][:200])

# ---------------------------------------------------------------- 6b. a second look, standing orders, Claude (2.5.0)
check("law: the last click on Send or Post is sir's", hl.is_final_step("Click the Send button.", {"action": "left_click", "coordinate": (1, 1)}) == "final" and hl.is_final_step("Now click 'Post'.", {"action": "left_click", "coordinate": (1, 1)}) == "final"
      and hl.is_final_step("Open the postal code field.", {"action": "left_click", "coordinate": (1, 1)}) is None)


class SharpIO(FakeIO):
    px = (5120, 2880)

    def closeup(self, *a):
        self.calls.append(("closeup",) + a)
        return "QkJCQg=="


FIRST, DONE = "Thought: Click the small gear.\nAction: click(start_box='(644,364)')", "Thought: Done.\nAction: finished(content='Done, sir.')"
io, seen = SharpIO(), []
ev = run_sync("open the settings", io, scripted([FIRST, "Thought: The gear.\nAction: click(start_box='(966,546)')", DONE], seen), CFG)
look = next(c for c in io.calls if c[0] == "closeup")
check("second look: a third of the screen around the place, in points", look == ("closeup", 1288, 728, 854, 480, 853, 480), look)
click = next(c for c in io.calls if c[0] == "click")
check("second look: it clicks where the close-up says", abs(click[1] - (854 + 853 * .75)) <= 3 and abs(click[2] - (480 + 480 * .75)) <= 3, click)
check("second look: only one picture goes along, and the step is named", json.dumps(seen[1]).count('"type": "image_url"') == 1 and "Click the small gear" in json.dumps(seen[1]) and len([c for c in io.calls if c[0] == "click"]) == 1)
for name, answer in (("no action", "I can't see it."), ("something else", "Action: type(content='x')"), ("far away", "Action: click(start_box='(2,2)')")):
    io = SharpIO()
    run_sync("x", io, scripted([FIRST, answer, DONE]), CFG)
    check(f"second look: {name}: the first look counts", ("click", 1280, 720, "left", 1) in io.calls, io.calls)
io = SharpIO()
ev = run_sync("x", io, scripted([FIRST, "Thought: This is the Buy now button.\nAction: click(start_box='(644,364)')"]), CFG)
check("second look: what is only seen close up stops it as well", not [c for c in io.calls if c[0] == "click"] and "ready for your click" in ev[-1]["text"], ev[-1])
io = SharpIO()
io.px = (1500, 900)
run_sync("x", io, scripted([FIRST, DONE]), CFG)
check("second look: not on a screen that it saw whole anyway", not [c for c in io.calls if c[0] == "closeup"])

import tempfile  # noqa: E402
tools.DATA = tempfile.mkdtemp(prefix="jarvis-d-")
r = hl.change_orders("Sam", "add", "always use  Safari")
check("standing orders: noted, once, for this person", r["orders"] == ["always use Safari"] and hl.change_orders("sam", "add", "Always use safari")["orders"] == ["Always use safari"] and hl.orders("Riley") == [])
seen = []
run_sync("x", FakeIO(), scripted([DONE], seen), CFG)
check("standing orders: the model hears them, the law stays", "The user always wants: Always use safari" in json.dumps(seen[0]) and "Never type a password" in json.dumps(seen[0]))
check("standing orders: read out and taken away", "Always use safari" in hl.change_orders("Sam", "show", "")["say"] and hl.change_orders("Sam", "remove", "safari")["orders"] == [])

import hands_claude  # noqa: E402
import languard  # noqa: E402
import stage_brain  # noqa: E402
CLAUDE = {"api": "anthropic", "base_url": "https://api.anthropic.com/v1", "model": "claude-opus-5-5", "api_key": "k"}
off, on = {"brains": {"claude": CLAUDE}}, {"brains": {"claude": CLAUDE}, "hands": {"claude": "claude"}}
languard.ALLOW_CLOUD_MODELS = True
check("Claude: off unless config.json names it, and only when sir says so", "switched off" in hl.claude_wanted(off, {"driver": "claude"})[1] and hl.claude_wanted(on, {}) == (None, None) and hl.claude_wanted(on, {"driver": "claude"})[0] is CLAUDE)
check("Claude: the question says where the pictures go and what it may cost", "go to Anthropic" in hl.claude_words(on, {"driver": "Claude"}) and "$1.00" in hl.claude_words(on, {"driver": "Claude"}) and hl.claude_words(on, {}) == "")
said = {"task": "with Claude and open my notes"}
hl.claude_said(said)
plain = {"task": "open the page with Claude"}
hl.claude_said(plain)
check("Claude: “take over with Claude and open my notes”", said == {"task": "open my notes", "driver": "claude"} and "driver" not in plain, (said, plain))
check("Claude: not for somebody who may not spend", "may not spend" in hl.claude_wanted({**on, "limits": {"deny_risks": ["spend"]}}, {"driver": "claude"})[1])
SENT = []


def answers(*turns, usage=None):
    it = iter(turns)

    class R:
        def __init__(self, d):
            self.d = d

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self):
            return json.dumps(self.d).encode()

    def opened(req, timeout, reason=None):
        SENT.append((req, json.loads(req.data)))
        n = len(SENT)
        return R({"content": [({"type": "text", "text": c} if isinstance(c, str) else {"type": "tool_use", "id": f"t{n}{i}", "name": c[0], "toolset_name": "computer", "input": c[1]}) for i, c in enumerate(next(it))], "usage": usage or {"input_tokens": 1000, "output_tokens": 50}})
    return opened


real_open = languard.open_model


def with_claude(io, *turns, usage=None, **hands):
    SENT.clear()
    languard.open_model = answers(*turns, usage=usage)
    hl.STATE["cfg"] = {**on, "hands": {**CFG["hands"], "claude": "claude", **hands}}
    with hl.EV_LOCK:
        hl.EVENTS.clear()
    hl.RUN.update({"active": True, "stop": False})
    hl.run("open my notes", "Sam", io, scripted([]), claude=CLAUDE)
    languard.open_model = real_open
    return list(hl.EVENTS)


io = SharpIO()
ev = with_claude(io, [("screenshot", {})], [("zoom", {"region": [600, 300, 700, 400]})], ["I click the Notes icon.", ("left_click", {"coordinate": [644, 364]})], ["I type a name.", ("type", {"text": "Beans"}), ("key", {"text": "ctrl+s"})], ["Your notes are open, sir."])
check("Claude: looks, looks closer, clicks and types", ("click", 1280, 720, "left", 1) in io.calls and ("type", "Beans") in io.calls and ("key", "cmd+s") in io.calls and [c for c in io.calls if c[0] == "closeup"] and ev[-1]["text"] == "Your notes are open, sir.", (io.calls, ev[-1]))
q, b = SENT[0]
check("Claude: the newer toolset, without a size, and the key only in its header", b["tools"][0]["type"] == "computer_toolset_20260801" and set(b["tools"][0]) == {"type", "configs"} and q.headers["X-api-key"] == "k" and "hold_key" in b["tools"][0]["configs"] and "zoom" not in b["tools"][0]["configs"], b["tools"])
last = SENT[-1][1]["messages"]
used = [c["id"] for m in last if m["role"] == "assistant" for c in m["content"] if c["type"] == "tool_use"]
given = [c["tool_use_id"] for m in last if m["role"] == "user" for c in m["content"] if c["type"] == "tool_result"]
check("Claude: every call gets its answer", used == given and all(c["toolset_name"] == "computer" for m in last if m["role"] == "user" for c in m["content"] if c["type"] == "tool_result"), (used, given))
check("Claude: one mark for the cache", sum("cache_control" in c for m in last for c in m["content"]) == 1)
io = FakeIO()
ev = with_claude(io, [("left_click", {"coordinate": [9, 9]})], ["I click Place order now.", ("left_click", {"coordinate": [9, 9]})])
check("Claude: a click without a word is not carried out, and the last click of an order isn't either", not [c for c in io.calls if c[0] == "click"] and "ready for your click" in ev[-1]["text"] and SENT[1][1]["messages"][-1]["content"][0]["is_error"], ev[-1])
check("Claude: without close-ups there is no zoom", SENT[0][1]["tools"][0]["configs"]["zoom"] == {"enabled": False})
io = FakeIO()
ev = with_claude(io, *[["I scroll.", ("scroll", {"coordinate": [n, 9], "scroll_direction": "down"})] for n in range(1, 30)], usage={"input_tokens": 60000, "output_tokens": 1000})
check("Claude: it ends when the money is used up", "most I may spend" in ev[-1]["text"] and len(SENT) == 4, (len(SENT), ev[-1]))
io = FakeIO()
ev = with_claude(io, *[["I scroll.", ("scroll", {"coordinate": [n, 9], "scroll_direction": "down"})] for n in range(1, 9)], claude_steps=3)
check("Claude: and after its steps", len([c for c in io.calls if c[0] == "scroll"]) == 3, len(io.calls))
io = FakeIO(move_after=1)
ev = with_claude(io, *[["I click the icon.", ("left_click", {"coordinate": [9, 9]})]] * 5)
check("Claude: moving the mouse takes the wheel back here too", "taken the wheel" in ev[-1]["text"], ev[-1])
languard.ALLOW_CLOUD_MODELS = False

# ---------------------------------------------------------------- 7. confirm gating (Mac registration simulated)
hl.IS_MAC = True
oc.IS_MAC = True
hl.register_tools()
oc.register_tools()
cfg = dict(CFG)
check("gate: takeover is risk secure", tools.TOOLS["computer_takeover"]["risk"] == "secure")
r = tools.run(cfg, "Sam", "computer_takeover", {"task": "fill in the form"})
check("gate: takeover asks first", r.get("needs_confirmation") and "take control of the Mac" in r["summary"], r)
check("gate: nothing started before yes", hl.RUN["active"] is False)
hl.MacIO = FakeIO()                                       # what start() will drive once sir says yes
hl.call_model = scripted(["Action: finished(content='Done.')"])
ans = tools.answer_pending(cfg, "Sam", "yes")
check("gate: yes starts the takeover", ans and ans["confirmed"] and ans["result"]["ok"], ans)
for _ in range(50):
    if not hl.RUN["active"]:
        break
    time.sleep(0.05)
check("gate: takeover thread finished", hl.RUN["active"] is False)
r = tools.run(cfg, "Sam", "computer_takeover", {"task": "x"})
check("gate: no answers no", tools.answer_pending(cfg, "Sam", "no")["confirmed"] is False)
for name in ("mac_wifi_off", "mac_bluetooth_off", "mac_system_sleep", "mac_clean_slate"):
    check(f"gate: {name} is confirm-gated", tools.TOOLS[name]["risk"] in tools.CONFIRM_RISKS)
for name in ("mac_volume", "mac_open_app", "mac_window", "mac_wifi_on"):
    check(f"gate: {name} runs at once", tools.TOOLS[name]["risk"] not in tools.CONFIRM_RISKS)
check("groups: hands words offered on 'take the wheel'", "hands" in tools.wanted_groups("Jarvis, take the wheel and fill this in"))
check("groups: mac words offered on 'turn the volume down'", "mac" in tools.wanted_groups("turn the volume down"))

ran = []
oc._run = lambda args, timeout=8, input_text=None: (ran.append(args), (0, "40", ""))[1]
r = tools.run(cfg, "Sam", "mac_volume", {"level": "up"})
check("osctl: volume up runs osascript", r.get("ok") and any("set volume output volume 52" in " ".join(a) for a in ran), (r, ran))
check("osctl: AppleScript names cannot break out", oc._q('Notes" & do shell script "rm -rf ~') == "Notes & do shell script rm -rf ~")
check("osctl: open_file refuses outside home", oc.open_file("/etc/passwd")[0] is False)
check("osctl: window needs a known place", oc.window("notes", "sideways")[0] is False)

# ---------------------------------------------------------------- 8. HTTP: only someone at the Mac hands over the wheel
class Handler:
    def __init__(self, ip):
        self.client_address = (ip, 5000)
        self.out = None

    def _json(self, obj, code=200):
        self.out = (code, obj)


hl.STATE["cfg"] = CFG
far = Handler("192.168.1.50")
hl.handle(far, "POST", "/hands_request", {"task": "x"})
check("http: another device cannot request the wheel", far.out[0] == 403, far.out)
near = Handler("127.0.0.1")
hl.handle(near, "POST", "/hands_request", {"task": "open my notes"})
cid = near.out[1].get("confirm_id")
check("http: at the Mac -> 'May I take the wheel'", near.out[0] == 200 and cid and near.out[1]["ask"].startswith("May I"), near.out)
hl.handle(near, "POST", "/hands_go", {"task": "open my notes"})
check("http: go without the confirm id is refused", near.out[0] == 400, near.out)
hl.MacIO = FakeIO()
hl.call_model = scripted(["Action: finished(content='ok')"])
hl.handle(near, "POST", "/hands_go", {"confirm_id": cid})
check("http: go with the id starts", near.out[0] == 200 and near.out[1].get("started"), near.out)
for _ in range(50):
    if not hl.RUN["active"]:
        break
    time.sleep(0.05)
hl.handle(far, "POST", "/hands_stop", {})
check("http: anyone may press STOP", far.out[0] == 200 and far.out[1]["stopping"], far.out)
g = Handler("192.168.1.50")
hl.handle(g, "GET", "/api/hands?since=0", None)
check("http: event feed", g.out[0] == 200 and "events" in g.out[1] and g.out[1]["total"] >= 1, g.out)
hl.RUN["stop"] = False

# ---------------------------------------------------------------- 9. guide mode (no clicks)
io = FakeIO()
r = hl.show_me("change the wallpaper", io=io, model=scripted(["Thought: Open System Settings from the Apple menu.\nAction: click(start_box='(14,10)')"]))
check("guide: points without clicking", r["ok"] and r["point"] == [27, 19] and not [c for c in io.calls if c[0] == "click"], (r, io.calls))

# ---------------------------------------------------------------- 10. everything compiles
import py_compile  # noqa: E402
for f in ("hands_link.py", "osctl_link.py"):
    try:
        py_compile.compile(os.path.join(ROOT, f), doraise=True)
        check(f"compile {f}", True)
    except py_compile.PyCompileError as e:
        check(f"compile {f}", False, str(e))

bad = [n for n, ok in RESULTS if not ok]
# ---- Sculta, fetched and never shipped (setup_sculta.py)
import io as _io  # noqa: E402
import tarfile  # noqa: E402
import tempfile  # noqa: E402

import setup_sculta as SC  # noqa: E402


def package(files):
    out = _io.BytesIO()
    with tarfile.open(fileobj=out, mode="w:gz") as t:
        for name, body in files:
            i = tarfile.TarInfo(name)
            if body is None:
                i.type, i.linkname = tarfile.SYMTYPE, "/etc/passwd"
            else:
                i.size = len(body)
            t.addfile(i, _io.BytesIO(body or b""))
    return out.getvalue()


_d = tempfile.mkdtemp()
_to, _whole = os.path.join(_d, "in", "sculta"), [("package/" + n, json.dumps({"version": SC.PIN}).encode() if n == "package.json" else b"x") for n in SC.NEEDED]
SC.unpack(package(_whole), _to)
check("Sculta goes into a folder of its own, whole, with its license", SC.version(_to) == SC.PIN and os.path.isfile(os.path.join(_to, "LICENSE")) and os.listdir(os.path.dirname(_to)) == ["sculta"])
bad = []
for extra in (("package/../../evil", b"x"), ("/abs", b"x"), ("package/link", None), ("other/file", b"x")):
    try:
        SC.unpack(package(_whole + [extra]), _to)
        bad.append(extra)
    except ValueError:
        pass
check("a package with anything odd in it is refused, and the one that is there stays", not bad and SC.version(_to) == SC.PIN and os.listdir(os.path.dirname(_to)) == ["sculta"] and not os.path.exists(os.path.join(_d, "evil")), bad)
check("another package than the one that was checked is refused", not SC.right(b"something else"))

print(f"\n{len(RESULTS) - len(bad)} passed, {len(bad)} failed")
sys.exit(1 if bad else 0)
