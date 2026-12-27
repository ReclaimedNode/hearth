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
print(f"\n{len(RESULTS) - len(bad)} passed, {len(bad)} failed")
sys.exit(1 if bad else 0)
