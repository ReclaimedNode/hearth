#!/usr/bin/env python3
"""What a sentence asks for on the main page (viewer/v8/orders.js), when a reminder is due (when.js) and what a voice reads out (wording.js), in node.
Skipped where node is not installed.

    python3 tests/test_section_an.py
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile

SRC = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, SRC)
RESULTS = []


def check(name, ok, detail=""):
    RESULTS.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + name + (f"  ({str(detail)[:600]})" if detail and not ok else ""))


node = shutil.which("node")
if not node:
    print("PASS skipped (node is not installed here)\n\n1/1 passed")
    sys.exit(0)
import name_link  # noqa: E402

WORK = tempfile.mkdtemp(prefix="jarvis-an-")


def run(code, name="Jarvis"):
    d = tempfile.mkdtemp(dir=WORK)
    open(os.path.join(d, "package.json"), "w").write('{"type":"module"}')
    for f in ("orders", "phrases", "when", "wording"):
        open(os.path.join(d, f + ".js"), "w", encoding="utf-8").write(name_link.page(open(os.path.join(SRC, "viewer", "v8", f + ".js"), encoding="utf-8").read(), name))
    open(os.path.join(d, "go.js"), "w", encoding="utf-8").write(
        "import * as O from './orders.js'; import { when } from './when.js'; import * as W from './wording.js';\nconst out = await (async () => {" + code + "})(); console.log(JSON.stringify(out));")
    p = subprocess.run([node, "go.js"], cwd=d, capture_output=True, text=True, timeout=60, env=dict(os.environ, TZ="America/Chicago"))
    try:
        return json.loads(p.stdout)
    except ValueError:
        print(p.stderr[-800:])
        return None


def order(sentences, now=None, name="Jarvis"):
    return run(f"const now = {json.dumps(now or {})}; return {json.dumps(sentences)}.map((q) => O.order(q, now));", name) or []


def table(title, want, now=None, name="Jarvis"):
    got = order(list(want), now, name)
    bad = [(q, w, g) for (q, w), g in zip(want.items(), got) if (g["does"] if isinstance(w, str) else g) != w]
    check(title, len(got) == len(want) and not bad, bad)


try:
    table("ordinary questions are for the brain", {q: "ask" for q in (
        "when does the library open", "turn on the porch light", "can you open the garage door", "please remind me to call Bob", "to do that, what would I need?", "remember that I like tea",
        "Don't forget my dentist is Dr. Brown", "from now on call me Riley", "keep in mind that I work late", "brief me on the tax rules", "thank you", "is my mother calling tomorrow?", "search my notes for owls",
        "what do you think of the plan", "yes", "no", "read me a story", "how is my day looking?", "make me laugh")})
    table("things to keep: the words arrive as they were said", {
        "Remind me to call Bob at 5pm, please": {"does": "task", "text": "call Bob at 5pm, please"}, "To-do: water the Tomatoes": {"does": "task", "text": "water the Tomatoes"},
        "add a reminder to pay Dr. O'Neil": {"does": "task", "text": "pay Dr. O'Neil"}, "What's on my to-do list?": {"does": "tasks"}, "what should I do": {"does": "tasks"},
        "Note that the Key is under the pot!": {"does": "note", "text": "the Key is under the pot!"}, "note to self: I like Tea": {"does": "aboutMe", "text": "I like Tea"},
        "Add a node about Tall Ships connected to my Coffee note": {"does": "newNote", "topic": "Tall Ships", "target": "Coffee note"}, "create a new note about owls.": {"does": "newNote", "topic": "owls", "target": ""},
        "add to my Roasting note: buy Filters - paper": {"does": "addition", "target": "Roasting", "text": "buy Filters - paper"}, "add this to my roasting note buy filters": {"does": "addition", "target": "roasting", "text": "buy filters"}})
    table("with the household's lists somewhere else, the brain gets them; a reminder stays a reminder", {
        "what's on my list": "ask", "add a task to sweep": "ask", "add to my to-do list: milk": "ask", "remind me to sweep": "task", "set a reminder to add milk to my list": "task"}, {"lists": True})
    table("looking back is not a reminder", {"what did we do yesterday": "recall", "remind me what we worked on last week": "recall", "when did I first mention kayaks": "recall", "what happened on Friday": "recall"})
    table("how it behaves", {
        "focus mode": {"does": "undisturbed", "on": True}, "focus off": {"does": "undisturbed", "on": False}, "Strict mode.": {"does": "strict", "on": True}, "only respond to Jarvis": {"does": "strict", "on": True},
        "relaxed mode": {"does": "strict", "on": False}, "finish your sentences": {"does": "interrupting", "on": False}, "let me interrupt you": {"does": "interrupting", "on": True}, "brief me every morning": {"does": "briefings", "on": True},
        "no more morning briefings": {"does": "briefings", "on": False}, "good morning": "briefing", "brief me": "briefing", "brief me on my day": "briefing", "anything urgent?": "urgent", "check my email": "mail", "what needs me": "cards",
        "pair my phone": "pairing", "you don't have to read it": {"does": "readBack", "on": False}, "start reading answers out loud": {"does": "readBack", "on": True}, "read it out loud": "readOut"})
    table("voice, brain and character: names keep their spelling", {
        "Switch your brain to Gemma-4, please": {"does": "brain", "name": "Gemma-4"}, "Jarvis, try on DeepSeek V4.1": {"does": "brain", "name": "DeepSeek V4.1"}, "swap your brain for Grok using OpenRouter": {"does": "brain", "name": "Grok"},
        "back to your usual brain": {"does": "brain", "name": "default"}, "what brains do you have": "brains", "change your voice to Mr. Smith": {"does": "voice", "name": "Mr. Smith"}, "use your local voice": {"does": "voice", "name": "local"},
        "use my own voice": {"does": "voice", "name": "me"}, "back to your normal voice": {"does": "voice", "name": "default"}, "use the openai voice engine": "engine", "set humor to 40%": {"does": "dial", "name": "humor", "value": "40"},
        "pirate mode": {"does": "character", "name": "pirate"}, "be the butler": {"does": "character", "name": "butler"}, "give me your honest opinion": "ask", "your brutally honest opinion": "candid"})
    table("the computer: only as a plain order", {
        "volume 30%": {"does": "computer", "spec": {"action": "volume", "value": "30"}}, "louder": {"does": "computer", "spec": {"action": "volume", "value": "up"}}, "turn off dark mode": {"does": "computer", "spec": {"action": "dark", "value": "off"}},
        "turn Wi-Fi off": {"does": "computer", "spec": {"action": "wifi", "value": "off"}}, "open Google Chrome": {"does": "computer", "spec": {"action": "launch", "value": "google chrome"}}, "open the inbox": "ask",
        "quit everything except Safari and Notes": {"does": "computer", "spec": {"action": "clean_slate", "value": "safari and notes"}}, "put Safari on the top left": {"does": "computer", "spec": {"action": "window", "value": "safari top-left"}},
        "put the cup on the left": "ask", "evening mode": {"does": "computer", "spec": {"action": "scene", "value": "evening"}}, "could you mute the sound": "ask", "clean up my downloads": {"does": "tidy", "folder": "downloads"},
        "rename my screenshots": "screenshots", "type: Hello, There": {"does": "type", "text": "Hello, There"}, "type this": {"does": "type", "text": ""}, "what's on my clipboard": "clippings", "copy that": "copy",
        "turn my clipboard into a list": {"does": "clipInto", "how": "a list"}, "find my Tax Report 2025.pdf": {"does": "file", "name": "Tax Report 2025.pdf"}})
    table("the screen, the web, the telephone, the galaxy", {
        "what's on my screen": "look", "where do I click to save": "guide", "draw a circle on my screen": "ring", "please research barn owls": "research", "look the score up online": "research", "call the dentist": "call",
        "book a table for four": "call", "draft an email to Dana": "chore", "go to Garden Idea": {"does": "goTo", "topic": "Garden Idea"}, "where is my coffee note?": {"does": "goTo", "topic": "my coffee note?"}})
    table("... and with the screen shared, research is about what is on it", {"research this": "researchScreen", "can you check that online": "researchScreen", "research my notes": "ask"}, {"sharing": True})
    table("a yes or a no only counts when something was asked", {"yes, do it": "agree", "go ahead": "agree", "no": "refuse", "never mind": "refuse", "what is it about?": "ask"}, {"pending": True})
    table("links and the end of a conversation", {"open it": {"does": "open", "index": 0}, "open link two": {"does": "open", "index": 1}, "that's all": "goodbye", "thanks, Jarvis": "goodbye", "thank you": "ask", "tell me when you're done, no more updates": "hush"},
          {"links": True, "handsFree": True, "reporting": True})
    table("a household's own name works in all of them", {"thanks, Hearth": "goodbye", "only listen to Hearth": "strict", "Hearth, research barn owls": "research", "hey Hearth, try on Gemma 4": "brain"}, {"handsFree": True}, "Hearth")
    r = run("""const seen = [], route = { name: 'x' }; const go = (q) => O.order(q, {}, (s) => { seen.push(s); return s === 'open the stage' ? route : null; });
        return [go('open the stage'), go('open Safari'), go('remind me to x'), seen];""")
    check("the other parts of the page are asked after the simple orders and before the computer", r and r[0] == {"does": "route", "route": {"name": "x"}} and r[1]["does"] == "computer" and r[3] == ["open the stage", "open Safari"], r)
    check("'one moment' is for work, not for a joke", run("return ['what is the plan for Friday', 'how many eggs do we have', 'tell me about owls', 'hello, how are you', 'what do you think', 'do you like tea', 'look alive'].map(O.isWork)")
          == [True, True, True, False, False, False, False])

    # ---- when
    r = run("""const now = new Date(2026, 11, 26, 10, 15), at = (t) => { const { due, label } = when(t, now), d = due && new Date(due); return due ? `${d.getMonth() + 1}/${d.getDate()} ${d.getHours()}:${String(d.getMinutes()).padStart(2, '0')} ${label}` : null; };
        return ['call mom', 'x at 5', 'x at 9', 'x at 11', 'x at 7:30 pm', 'x tomorrow', 'x tomorrow evening', 'x tomorrow at 6am', 'x tonight', 'x tonight at 9', 'x tonight at 12', 'x next week at 3pm', 'x in 20 minutes', 'x in 2 days', 'x on Monday', 'x on Saturday at 8'].map(at);""")
    check("when a reminder is due", r == [None, "12/26 17:00 at 5", "12/27 9:00 at 9", "12/26 11:00 at 11", "12/26 19:30 at 7:30pm", "12/27 9:00 tomorrow", "12/27 19:00 tomorrow", "12/27 6:00 tomorrow at 6am", "12/26 20:00 tonight",
                                          "12/26 21:00 tonight at 9", "12/27 0:00 tonight at 12", "1/2 15:00 next week at 3pm", "12/26 10:35 in 20 minutes", "12/28 10:15 in 2 days", "12/28 9:00 Monday", "1/2 8:00 Saturday at 8"], r)

    # ---- wording
    r = run("""return [W.aloud("It's $97/mo or 5/user, 40% & ~20 more [W1], 71°F, wind NW at 7 mph and 5 km/h, e.g. **today** ✅"), W.aloud('Failed: {"jsonrpc":"2.0","id":1} code: 42'), W.aloud('see https://a.org/b now'),
        W.pieces('at https://a.org/b, or http://localhost:4719/x and http://127.0.0.1/y.'), W.withoutLinks('a.com/b and https://c.org/d.'), W.shown('[sighs] Very well. [W1]'), W.portions('One. Two and 3.5 more! "Three?" Four', 14), W.portions('', 10)];""")
    check("read aloud: units, prices, marks and signs as words", r and r[0] == "It's $97 a month or 5 per user, 40 percent and about 20 more, 71 degrees Fahrenheit, wind northwest at 7 miles per hour and 5 kilometers per hour, for example, today", r and r[0])
    check("... and nothing that only a programmer reads", r and "jsonrpc" not in r[1] and "42" not in r[1] and "on the screen" in r[1] and r[2] == "see now", r and r[1:3])
    check("links: found without the comma behind them, never to this machine", r and [p.get("href") for p in r[3] if p["text"].startswith("http")] == ["https://a.org/b", None, None] and r[4]["links"] == ["https://a.com/b", "https://c.org/d"], r and r[3:5])
    check("directions for a voice are not shown; a long text is cut at the ends of sentences", r and r[5] == "Very well. [W1]" and r[6] == ["One.", "Two and 3.5 more!", '"Three?" Four'] and r[7] == [], r and r[5:])
finally:
    shutil.rmtree(WORK, ignore_errors=True)
print(f"\n{sum(RESULTS)}/{len(RESULTS)} passed")
sys.exit(0 if all(RESULTS) else 1)
