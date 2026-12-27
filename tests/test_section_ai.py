#!/usr/bin/env python3
"""Self-test AI: Telegram (telegram_link.py), Google mail, calendar, sheets, documents and files (office_link.py), a page's "my own version of that", and that an update clears away files this version no longer has.

Telegram and Google are stand-ins: languard.open_cloud is replaced, so nothing leaves this machine. Checked are who gets an answer
(pairing), what goes out for each kind of message, the file that is kept, and that the hub starts the bot when there is a token.

    python3 tests/test_section_ai.py
"""
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.parse

SRC = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORK = tempfile.mkdtemp(prefix="jarvis-ai-")
RESULTS = []


def check(name, ok, detail=""):
    RESULTS.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + name + (f"  ({str(detail)[:600]})" if detail and not ok else ""))


sys.path[:0] = [SRC, os.path.join(SRC, "deploy")]
import languard  # noqa: E402

languard.OUTBOUND_LOG = os.path.join(WORK, "outbound.log")
import telegram_link as TL  # noqa: E402

SENT, NEWS, TAKES = [], [], {"sound": True, "up": True}


class Reply(io.BytesIO):
    pass


def telegram(req, timeout, reason="", follow=()):
    path = urllib.parse.urlsplit(req.full_url).path
    method = path.rsplit("/", 1)[-1]
    if not TAKES["up"]:
        SENT.append((method, {})); raise OSError("no internet")
    if path.startswith("/file/"):
        SENT.append(("fetch", {})); return Reply(b"OggS")
    if req.get_header("Content-type", "").startswith("multipart/"):
        fields = dict(re.findall(r'form-data; name="(chat_id|caption)"\r\n\r\n(.*?)\r\n--', req.data.decode("utf-8", "replace"), re.S))
        SENT.append((method, fields)); return Reply(json.dumps({"ok": TAKES["sound"]}).encode())
    SENT.append((method, dict(urllib.parse.parse_qsl(req.data.decode()))))
    if method == "getFile":
        return Reply(b'{"ok": true, "result": {"file_path": "voice/1.oga"}}')
    if method == "getUpdates":
        got, NEWS[:] = list(NEWS), []
        return Reply(json.dumps({"ok": True, "result": got}).encode())
    return Reply(b'{"ok": true}')


languard.open_cloud = telegram
ASKED, FILED, RAISED, CARDS, SEEN = [], [], [], [], [0.0]


def chat(text):
    ASKED.append(text)
    return (None, [], "model off") if text == "fail" else ("(no answer)", [], None) if text == "nothing" else ("A: " + text, [], None)


HOME = {"chat": chat, "hear": lambda b: "said aloud" if b else None, "speak": lambda t: (b"sound", "ogg"),
        "file_away": lambda t: FILED.append(t) or ("filed: note" if "keep" in t else ""), "log": lambda *a: None,
        "raise_card": lambda kind, title, body="", **k: RAISED.append((kind, title, k.get("source"))),
        "cards": lambda: list(CARDS), "page_seen": lambda: SEEN[0]}
bot = TL.Bot("1:key", WORK, HOME)
FILE = os.path.join(WORK, "jarvis-pocket.json")


def say(text=None, who=5, **more):
    """One message to the bot. -> what went out because of it"""
    SENT.clear()
    bot.message({"chat": {"id": who}, "from": {"username": "robin"}, **({"text": text} if text else {}), **more})
    time.sleep(0.03)                                   # the filing runs beside the answer
    return list(SENT)


try:
    # ---- pairing
    out = say("what is on today?")
    check("a stranger gets one fixed line and never reaches the brain", len(out) == 1 and out[0][1]["text"] == TL.SAY["stranger"] and not ASKED, out)
    out = say(voice={"file_id": "x"})
    check("a stranger's voice note is not fetched and not listened to", [m for m, _ in out] == ["sendMessage"], out)
    check("with no code asked for at home nothing pairs, not even an empty or a zero code", not bot.code.accepts("") and not bot.code.accepts("000000"))
    code = bot.code.new()
    check("the code is six digits", re.fullmatch(r"\d{6}", code), code)
    say("my code is " + code)
    check("the code inside a sentence does not pair", not bot.memory.everyone())
    say("привет 👋")
    check("a message in any alphabet is a wrong try, not an error", bot.code.wrong == 2, bot.code.wrong)
    for i in range(3):
        say(f"guess {i}")
    say(code)
    check("after five wrong tries the right code no longer works", not bot.memory.everyone())
    code = bot.code.new(); bot.code.until = time.time() - 1
    say(code)
    check("a code older than ten minutes does not pair", not bot.memory.everyone() and TL.Code.LASTS == 600)
    code = bot.code.new(); out = say(f" {code} ")
    check("the right code pairs the phone, says so there and shows it at home", bot.memory.everyone() == [5] and out[0][1]["text"] == TL.SAY["paired"]
          and RAISED == [("notify", "Telegram: robin is paired", "pocket")], (out, RAISED))
    say(code, who=6)
    check("...and is used up: a second phone needs a new one", bot.memory.everyone() == [5])
    check("the file is readable by this user only and keeps its old name and fields", os.stat(FILE).st_mode & 0o777 == 0o600
          and set(json.load(open(FILE))) == {"chats", "names", "offset", "pushed", "voice"})

    # ---- a paired phone
    ASKED.clear()
    out = say("keep this in mind")
    check("a message is answered by the brain, and what was filed is said after it", ASKED == ["keep this in mind"]
          and [f["text"] for _, f in out] == ["A: keep this in mind", "🗂 filed: note"], out)
    check("a voice note is fetched, heard and answered in writing", [m for m, _ in say(voice={"file_id": "x"})] == ["getFile", "fetch", "sendMessage"]
          and ASKED[-1] == "said aloud")
    check("no answer from the brain is said plainly", say("nothing")[0][1]["text"] == TL.SAY["empty"] and "model off" in say("fail")[0][1]["text"])
    out = say("Voice on!")
    check("“voice on” answers with a voice note that has the words under it", out[0][0] == "sendVoice" and out[0][1]["caption"] == TL.SAY["voice"], out)
    TAKES["sound"] = False
    check("...and in writing when Telegram does not take the sound", [m for m, _ in say("hello")] == ["sendVoice", "sendMessage"])
    TAKES["sound"] = True
    long = "A sentence of the answer. " * 60
    bot.home = dict(HOME, chat=lambda t: (long, [], None))
    out = say("tell me everything")
    check("an answer too long to stand under a voice note is heard, and written in full after it", [m for m, _ in out] == ["sendVoice", "sendMessage"]
          and "caption" not in out[0][1] and out[1][1]["text"] == long.strip(), out)
    TAKES["sound"] = False
    check("...and written once when Telegram does not take the sound", [m for m, _ in say("again")] == ["sendVoice", "sendMessage"])
    TAKES["sound"], bot.home, was = True, HOME, TL._BOT
    TL._BOT = bot
    for name, home, takes, want in (("in writing and as a voice note, the words once", HOME, True, ["sendMessage", "sendVoice"]),
                                    ("once in writing when Telegram refuses the sound", HOME, False, ["sendMessage", "sendVoice"]),
                                    ("once in writing when there is no voice", dict(HOME, speak=lambda t: (None, "")), True, ["sendMessage"])):
        bot.home, TAKES["sound"] = home, takes
        SENT.clear(); TL.push_call_report("They have a table at seven.")
        check("a call report: " + name, [m for m, _ in SENT] == want and sum("text" in f or "caption" in f for _, f in SENT) == 1, SENT)
    TAKES["sound"], bot.home, TL._BOT = True, HOME, was
    check("“voice off” writes again", say("voice off")[0][0] == "sendMessage" and say("hello")[0][0] == "sendMessage")
    yes, no = ("voice on", "voice replies on.", "Voice notes mode on", "speak to me", "reply in voice"), ("voice mode off", "text only", "stop the voice notes")
    check("the ways of saying it, and nothing else", all(TL.wants_voice(t) is True for t in yes) and all(TL.wants_voice(t) is False for t in no)
          and TL.wants_voice("turn the voice on in the kitchen") is None)
    long = "\n".join(f"line {i} " + "x" * 90 for i in range(100))
    parts = TL.in_pieces(long)
    check("a long answer comes in pieces Telegram takes, cut at line ends, with nothing lost", len(parts) == 3 and max(map(len, parts)) <= 3800
          and "\n".join(parts) == long and "".join(TL.in_pieces("y" * 9000)) == "y" * 9000, [len(p) for p in parts])
    bot.home = dict(HOME, chat=lambda t: 1 / 0)
    check("something breaking here is said to the person waiting", "division" in say("hello")[0][1]["text"])
    bot.home = HOME

    # ---- news, cards, restarts
    NEWS[:] = [{"update_id": 41, "message": {"chat": {"id": 5}, "text": "one"}}, {"update_id": 42, "edited_message": {}}]
    check("news is read, answered and not asked for again", bot.news() is True and ASKED[-1] == "one" and bot.memory.offset == 42)
    SENT.clear(); bot.news()
    check("...the next question to Telegram starts after it", SENT[0] == ("getUpdates", {"timeout": "50", "offset": "43"}), SENT)
    TAKES["up"] = False
    check("without internet it says so to the loop, which then waits before asking again", bot.news() is False and TL.REST >= 5)
    TAKES["up"] = True
    CARDS[:] = [{"id": "a", "priority": "high", "title": "Leak", "body": "cellar", "source": "ha"}, {"id": "b", "priority": "normal", "title": "Post", "source": "mail"},
                {"id": "c", "priority": "normal", "title": "Table booked", "body": "at 7", "source": "calls"}]
    SENT.clear(); SEEN[0] = time.time(); bot.new_cards()
    check("with the page open only the urgent card is sent", [f["text"] for _, f in SENT] == ["🔔 Leak\ncellar"], SENT)
    SENT.clear(); SEEN[0] = 0.0; bot.new_cards(); bot.new_cards()
    check("with nobody there the call's result follows, and nothing is sent twice", [f["text"] for _, f in SENT] == ["📞 Table booked\nat 7"], SENT)
    again = TL.Bot("1:key", WORK, HOME)
    check("after a restart the phone is still paired and the cards are still known", again.memory.everyone() == [5] and not again.memory.first_time("a"))
    open(FILE, "w").write("{broken")
    check("a damaged file means nobody is paired, not a hub that does not start", TL.Memory(FILE).everyone() == [])

    # ---- the hub: a token in config.json is enough (before, the bot asked for its settings too early and never started)
    probe = """
import json, os, sys
os.chdir(sys.argv[1]); sys.path.insert(0, sys.argv[1])
import languard, tools
tools.DATA = sys.argv[2]; languard.OUTBOUND_LOG = os.path.join(sys.argv[2], "outbound.log")
def off(*a, **k): raise OSError("off")
languard.open_cloud = off
import bay_adapter
cfg = json.load(open("deploy/config.hub.json")); cfg["telegram"]["bot_token"] = sys.argv[3]
bay_adapter.boot(cfg)
got = []
class H:
    headers = {}
    def _json(self, o, code=200): got.append(o); return True
import settings_link
bay_adapter.handle(H(), "GET", "/api/pocket", None)
shut = got.pop()
settings_link.is_open = lambda h: True                    # somebody who typed the settings passcode
bay_adapter.handle(H(), "GET", "/api/pocket", None)
import threading
print("RESULT " + json.dumps([bay_adapter.BAY["pocket"].configured(), "text" in tools.SENDERS, len(got[0]["code"]), got[0]["paired"],
                              sorted(t.name for t in threading.enumerate() if t.name.startswith("telegram")), shut["code"], bool(shut.get("locked"))]))
"""
    def start(token):
        d = tempfile.mkdtemp(dir=WORK)
        p = subprocess.run([sys.executable, "-c", probe, SRC, d, token], capture_output=True, text=True, timeout=60)
        return json.loads((re.search(r"^RESULT (.*)$", p.stdout, re.M) or [0, "null"])[1]) or p.stderr[-500:]
    got = start("1:key")
    check("with a token the hub starts the bot, offers texts as a channel, and gives a code only after the settings passcode", got == [True, True, 6, 0, ["telegram cards", "telegram news"], "", True], got)
    got = start("PUT-YOUR-TELEGRAM-BOT-TOKEN-HERE")
    check("without one nothing starts", got == [False, False, 0, 0, [], "", False], got)

    # ---- Google: what goes out, what comes back, and what is refused
    import base64
    import datetime
    import email
    import email.policy
    import urllib.error
    import office_link as OL  # noqa: E402
    b64 = lambda t: base64.urlsafe_b64encode(t.encode()).decode().rstrip("=")  # noqa: E731
    six = datetime.datetime.combine(datetime.date.today(), datetime.time(18)).astimezone()
    iso = lambda t: {"dateTime": t.isoformat()}  # noqa: E731
    DAY = [{"id": "e/1", "summary": "Dinner at the Oak", "start": iso(six), "end": iso(six + datetime.timedelta(minutes=90))},
           {"id": "e2", "summary": "Holiday", "start": {"date": six.date().isoformat()}}, {"id": "e3", "summary": "Called off", "status": "cancelled", "start": iso(six)}]
    BODY = {"plain": [{"mimeType": "text/html", "body": {"data": b64("<p>no</p>")}}, {"mimeType": "text/plain", "body": {"data": b64("Hello\n\n\n\n\nBye")}}],
            "html": [{"mimeType": "text/html", "body": {"data": b64("<style>p{}</style><p>Fish &amp; chips&nbsp;tonight</p>")}}]}
    OUT, KEY, BAD = [], ["KEY"], set()

    def google(req, timeout, reason="", follow=()):
        u = urllib.parse.urlsplit(req.full_url); q, m, data = dict(urllib.parse.parse_qsl(u.query)), req.get_method(), req.data
        kind = req.get_header("Content-type") or ""
        OUT.append((m, u.path, q, json.loads(data) if data and "json" in kind else data, u.hostname, reason, set(follow), req.get_header("Authorization")))
        last = u.path.rsplit("/", 1)[-1]
        if last in BAD:
            raise urllib.error.HTTPError(req.full_url, 403, "no", {}, io.BytesIO(b'{"error": {"code": 403, "message": "Sheets API is off"}}'))
        if last == "messages":
            d = {"messages": [{"id": "plain"}, {"id": "html"}]}
        elif "/messages/" in u.path:
            d = {"id": last, "threadId": "t1", "snippet": "Fish &amp; chips", "payload": {"parts": BODY.get(last, []), "headers": [
                {"name": "from", "value": '"Dana Lee" <dana@example.com>'}, {"name": "Subject", "value": "Order"}, {"name": "Message-ID", "value": "<1@mail>"}]}}
        elif last == "events" and m == "GET":
            d = {"items": DAY}
        elif last == "files" and m == "GET":
            d = {"files": [] if "nothing" in q["q"] else [{"id": "L" * 44, "name": "Leads", "mimeType": OL.SPREADSHEET, "webViewLink": "https://docs.google.com/l"}]}
        elif last == "export":
            return Reply(b"Plan\r\n\r\n\r\n\r\nStep one")
        else:
            d = {"id": "new1", "summary": "Lunch", "spreadsheetId": "N" * 44, "name": "N", "webViewLink": "https://docs.google.com/n", "values": [["a"]], "updatedRange": "I7", **(OUT[-1][3] if m == "PATCH" else {})}
        return Reply(b"" if m == "DELETE" else json.dumps(d).encode())

    def do(name, **fields):
        OUT.clear(); return OL.execute(name, fields)
    languard.open_cloud = google
    OL.init(lambda: KEY[0])
    risks = {t["name"]: t["risk"] for t in OL.TOOLS}
    check("16 Google tools; only the calendar's delete needs a yes here, nothing is sent from here, and reading is marked as reading",
          len(risks) == 16 and [n for n, r in risks.items() if r == "delete"] == ["gcal_delete"] and not {"send", "spend"} & set(risks.values())
          and {n for n, r in risks.items() if r == "read"} == {"gmail_unread", "gmail_search", "gmail_read", "gcal_events", "gsheet_read", "gdoc_read", "gdrive_search"}, risks)
    (got, bad) = do("gmail_unread")
    check("unread mail: the main inbox only, who and what about", not bad and {"category:primary", "is:unread"} <= set(OUT[0][2]["q"].split())
          and got["messages"][0] == {"id": "plain", "from": "Dana Lee", "subject": "Order", "snippet": "Fish & chips"}, got)
    check("every request goes through languard with the key in a header, never in the address, and may only be led on to Google",
          all(o[7] == "Bearer KEY" and "KEY" not in str(o[2]) and o[5].startswith("cloud: google") and o[6] == {"googleapis.com", "googleusercontent.com"} for o in OUT), OUT)
    check("a mail's text: the plain one, else the HTML without its markup", do("gmail_read", id="plain")[0]["body"] == "Hello\n\nBye"
          and do("gmail_read", id="html")[0]["body"] == "Fish & chips tonight", do("gmail_read", id="html"))
    do("gmail_read", id="../../settings")
    check("an id made up by a brain stays an id", OUT[0][1].endswith("/messages/..%2F..%2Fsettings"), OUT[0][1])
    got, bad = do("gmail_draft", to="a@example.com\nBcc: x@evil.example", subject="Re: Order", body="Yes, Thursday.", reply_to_id="plain")
    letter = email.message_from_bytes(base64.urlsafe_b64decode(OUT[-1][3]["message"]["raw"]), policy=email.policy.default)
    check("a reply is a draft in its conversation, and a line break in an address adds no other recipient", got["draft_id"] == "new1" and OUT[-1][1].endswith("/drafts")
          and OUT[-1][3]["message"]["threadId"] == "t1" and letter["In-Reply-To"] == "<1@mail>" and letter["Bcc"] is None and "Thursday" in letter.get_content(), letter.items())
    BAD.add("messages"); got, bad = do("gmail_unread"); BAD.clear()
    check("what Google refuses is said in Google's words", bad and got["error"] == "Google answered 403: Sheets API is off", got)
    BAD.update(("plain", "html")); got, bad = do("gmail_unread"); BAD.clear()
    check("mail that cannot be read is not reported as no mail", bad, got)
    got, _ = do("gcal_events")
    check("today's calendar without what was called off", [e["title"] for e in got["events"]] == ["Dinner at the Oak", "Holiday"] and got["events"][0]["when"].endswith("6:00 PM")
          and got["events"][1]["when"].endswith("(all day)"), got)
    do("gcal_events", day="2027-03-14"); a, b = (datetime.datetime.fromisoformat(OUT[0][2][k]) for k in ("timeMin", "timeMax"))
    check("a day runs from midnight to midnight, also when the clocks change", (a.hour, b.hour, (b.date() - a.date()).days) == (0, 0, 1), (a, b))
    check("a day it does not understand is refused, not taken for today", do("gcal_events", day="someday")[1] and not OUT and not do("gcal_events", day="friday")[1])
    times = {}
    for said in ("8 pm", "8:30pm tonight", "7", "19:45", "12 am", "tomorrow at 9 a.m."):
        do("gcal_move", query="the dinner", new_time=said); s, e = (datetime.datetime.fromisoformat(OUT[-1][3][k]["dateTime"]) for k in ("start", "end"))
        times[said] = ((s.date() - six.date()).days, f"{s:%H:%M}", (e - s).seconds // 60)
    check("moving an event: the time as people say it, and it lasts as long as before", times == {"8 pm": (0, "20:00", 90), "8:30pm tonight": (0, "20:30", 90), "7": (0, "19:00", 90),
          "19:45": (0, "19:45", 90), "12 am": (0, "00:00", 90), "tomorrow at 9 a.m.": (1, "09:00", 90)}, times)
    check("...no time in it, or a whole day: nothing is changed", do("gcal_move", query="dinner", new_time="later")[1] and do("gcal_move", query="holiday", new_time="8")[1]
          and not [o for o in OUT if o[0] == "PATCH"])
    # deleting, through the hub's own confirm gate
    import bay_adapter
    import tools
    bay_adapter.BAY["gsuite"] = OL
    bay_adapter._register_gsuite()
    gone = lambda: [o[1].rsplit("/", 1)[-1] for o in OUT if o[0] == "DELETE"]  # noqa: E731
    OUT.clear(); r = tools.run({}, "Sam", "gcal_delete", {"query": "the dinner with Dana", "_event": {"id": "other", "title": "x", "when": "y"}})
    check("before deleting, the question names the event that was found, with its time", r.get("needs_confirmation") and "“Dinner at the Oak”" in r["summary"]
          and "6:00 PM" in r["summary"] and not gone(), r)
    DAY.insert(0, {"id": "e9", "summary": "The dinner with Dana", "start": iso(six), "end": iso(six)})
    r = tools.answer_pending({}, "Sam", "yes")
    check("...and the yes deletes that one, even when a better match turned up in between", r["confirmed"] and r["result"]["ok"] and gone() == ["e%2F1"], (r, gone()))
    DAY.pop(0); OUT.clear(); tools.run({}, "Sam", "gcal_delete", {"query": "dinner"}); tools.answer_pending({}, "Sam", "no")
    check("...a no deletes nothing", not gone() and tools.answer_pending({}, "Sam", "yes") is None)
    r = tools.run({}, "Sam", "gcal_delete", {"query": "opera"})
    check("with no such event it says so and asks nothing", r["ok"] is False and "opera" in r["error"] and not r.get("needs_confirmation") and tools.pending_for("Sam") is None, r)
    check("nothing is deleted past the question", do("gcal_delete", query="dinner")[1] and not gone())
    do("gsheet_append", sheet="Sam's leads", values=["Dana", 40])
    check("a sheet is found by its name, a quote in it changes nothing in the search, and the row is added", OUT[0][2]["q"].startswith("name contains 'Sam\\'s leads' and trashed=false and mimeType=")
          and OUT[1][1].endswith("/values/A1:append") and OUT[1][3] == {"values": [["Dana", "40"]]}, OUT)
    do("gsheet_update", sheet="L" * 44, range="Tab one!I7", values=["x"])
    check("by id it is not searched for; only the named cells are written", len(OUT) == 1 and OUT[0][:2] == ("PUT", "/v4/spreadsheets/" + "L" * 44 + "/values/Tab%20one!I7"), OUT)
    check("a sheet that is not there: nothing is written anywhere", do("gsheet_append", sheet="nothing", values=["x"])[1] and len(OUT) == 1)
    BAD.add("A1:append"); got, bad = do("gsheet_create", title="New", header=["A"]); BAD.clear()
    check("a new sheet whose first row failed is reported as both", not bad and got["sheet_id"] and "403" in got["first_row"], got)
    do("gdoc_create", title="D", content="One & <2>\nmore\n\nTwo"); sent = OUT[0][3].decode()
    check("plain text becomes a document with its paragraphs", "<p>One &amp; &lt;2&gt;<br>more</p><p>Two</p>" in sent and OL.DOCUMENT in sent, sent)
    check("a document is read as text", do("gdoc_read", doc="plan")[0]["body"] == "Plan\n\nStep one")
    check("a missing field or an unknown tool is an answer, not a crash", do("gmail_read")[1] and do("gmail_burn")[1])
    pack = OL.brief_pack()
    check("the briefing gets the day and the mail", len(pack["events"]) == 2 and len(pack["unread"]) == 2 and pack["events_err"] is None, pack)
    KEY[0] = None; OUT.clear()
    check("not connected: said so, no request, no briefing", not OL.connected() and OL.execute("gcal_events", {}) == ({"error": OL.NOT_CONNECTED}, True) and OL.brief_pack() is None and not OUT)

    # ---- the page's "build my own version of that" reaches the builder with what was taken apart
    import missions_link  # noqa: E402
    got, real = [], missions_link.start
    missions_link.CTX["cfg"] = {}
    missions_link.start = lambda kind, brief, opts=None: got.append((kind, brief, opts)) or ({"id": "1", "title": "t", "kind": kind, "icon": ""}, None)
    try:
        for more in ({"from_teardown": True}, {"from_teardown": "yes", "open": True}, {}):
            missions_link.handle(type("H", (), {"_json": lambda *a: None})(), "POST", "/mission_start", {"kind": "build", "brief": "x", **more})
    finally:
        missions_link.start = real
    check("the page's “my own version of that” takes the blueprint along; nothing else gets in that way", [o for _, _, o in got] == [{"from_teardown": True}, None, None], got)

    # ---- an update clears away what this version no longer has
    listed = [x for x in open(os.path.join(SRC, "deploy", "retired.txt"), encoding="utf-8").read().splitlines() if x and x[0] != "#"]
    check("the list of retired files names code only, nothing that is still here, nothing outside the folder", listed and all(
        re.fullmatch(r"(?:bays|viewer|workshop)/[\w./-]+\.(?:py|js|html|example\.md)", x) and ".." not in x and not os.path.exists(os.path.join(SRC, x)) for x in listed), listed)
    import family_setup  # noqa: E402
    new, old = os.path.join(WORK, "new"), os.path.join(WORK, "old")
    for d in (os.path.join(new, "deploy"), os.path.join(old, "bays"), os.path.join(old, "data")):
        os.makedirs(d)
    shutil.copy(os.path.join(SRC, "deploy", "retired.txt"), os.path.join(new, "deploy"))
    for f in listed + ["bays/own.py", "data/jarvis-pocket.json"]:
        os.makedirs(os.path.dirname(os.path.join(old, f)), exist_ok=True); open(os.path.join(old, f), "w").write("x")
    p = subprocess.run([sys.executable, "-I", "-c", family_setup._PLACE, new, old], capture_output=True, text=True)
    left = sorted(os.path.relpath(os.path.join(dp, f), old) for dp, _, fs in os.walk(old) for f in fs)
    check("a person's copy loses them and keeps everything else", left == ["bays/own.py", "data/jarvis-pocket.json", "deploy/retired.txt"], (left, p.stderr))
    inst = open(os.path.join(SRC, "deploy", "install.sh"), encoding="utf-8").read()
    loop = inst[inst.index("while read -r old; do"):]; loop = loop[:loop.index("retired.txt\"") + len("retired.txt\"")]
    for f in listed:
        open(os.path.join(old, f), "w").write("x")
    p = subprocess.run(["bash", "-c", f"set -euo pipefail; SRC={SRC}; PREFIX={old}\n{loop}"], capture_output=True, text=True)
    check("the hub's copy too", p.returncode == 0 and not any(os.path.exists(os.path.join(old, f)) for f in listed) and os.path.exists(os.path.join(old, "bays/own.py")), p.stderr)
finally:
    shutil.rmtree(WORK, ignore_errors=True)

print(f"\n{sum(RESULTS)} of {len(RESULTS)} checks passed")
sys.exit(0 if all(RESULTS) else 1)
