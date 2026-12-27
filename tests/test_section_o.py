#!/usr/bin/env python3
"""Section O: texts — Jarvis sends iMessages through the family Mac (deploy/imessage).

Runs the real Mac helper (jarvis_texts.py) on loopback with a stand-in for osascript that records what Messages would
have been told, and checks: only the hub's address with the token is answered, recipients and lengths are checked,
the words reach Messages as an argument (never inside the script), the log keeps no words, sends are rate-limited;
and on Jarvis's side: send_text always asks first, a child's Jarvis can't text by default, names come from the
Settings page, the Mac is reached on the home network only, and a transferred copy never gets the token.

    python3 tests/test_section_o.py
"""
import http.client
import json
import os
import secrets
import shutil
import socket
import stat
import subprocess
import sys
import tempfile
import time

SRC = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, SRC)
RESULTS = []


def check(name, ok, detail=""):
    RESULTS.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + name + (f"  ({str(detail)[:240]})" if detail and not ok else ""))


def free_port():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close(); return p


WORK = tempfile.mkdtemp(prefix="jarvis-o-")
PORT, TOKEN = free_port(), secrets.token_urlsafe(32)
REC = os.path.join(WORK, "osascript-calls.jsonl")
fake = os.path.join(WORK, "osascript")
with open(fake, "w") as f:
    f.write("#!%s\nimport json, sys\nargs = sys.argv[1:]\nopen(%r, 'a').write(json.dumps(args) + '\\n')\n"
            "script = args[1] if len(args) > 1 else ''\n"
            "print('Jarvis (jarvis@example.com)|true' if 'description of svc' in script else 'sent')\n" % (sys.executable, REC))
os.chmod(fake, os.stat(fake).st_mode | stat.S_IEXEC)
cfgp = os.path.join(WORK, "config.json")
json.dump({"token": TOKEN, "allow": ["127.0.0.1"], "port": PORT, "bind": "127.0.0.1"}, open(cfgp, "w"))
CHATDB = os.path.join(WORK, "chat.db")          # a stand-in for Messages' database (same tables and columns we read)
import sqlite3  # noqa: E402
_db = sqlite3.connect(CHATDB)
_db.executescript("create table handle (ROWID integer primary key, id text);"
                  "create table message (ROWID integer primary key, handle_id integer, text text, attributedBody blob, date integer, is_from_me integer, "
                  "cache_roomnames text, associated_message_type integer default 0);"
                  "insert into handle values (1, '+12125552101'), (2, '+12125552102'), (3, 'stranger@example.com');")
APPLE = lambda t: int((t - 978307200) * 1e9)   # noqa: E731


def incoming(handle, text=None, body=None, age=0, mine=0, room=None, assoc=0):
    _db.execute("insert into message (handle_id, text, attributedBody, date, is_from_me, cache_roomnames, associated_message_type) "
                "values (?, ?, ?, ?, ?, ?, ?)", (handle, text, body, APPLE(time.time() - age), mine, room, assoc))
    _db.commit()


incoming(1, "an old text from before Jarvis was listening")
OPENED = os.path.join(WORK, "opened.txt")      # a stand-in for /usr/bin/open (records which conversation was shown)
fake_open = os.path.join(WORK, "open")
with open(fake_open, "w") as f:
    f.write("#!%s\nimport sys\nopen(%r, 'a').write(' '.join(sys.argv[1:]) + '\\n')\n" % (sys.executable, OPENED))
os.chmod(fake_open, 0o755)


def opened():
    try:
        return open(OPENED).read().split()
    except OSError:
        return []


env = dict(os.environ, JARVIS_TEXTS_CONFIG=cfgp, JARVIS_TEXTS_OSASCRIPT=fake, HOME=WORK, JARVIS_TEXTS_CHATDB=CHATDB,
           JARVIS_TEXTS_OPEN=fake_open)
helper = subprocess.Popen([sys.executable, os.path.join(SRC, "deploy", "imessage", "jarvis_texts.py")], env=env,
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def call(method, path, body=None, token=TOKEN):
    c = http.client.HTTPConnection("127.0.0.1", PORT, timeout=10)
    h = {"Content-Type": "application/json"}
    if token:
        h["Authorization"] = f"Bearer {token}"
    c.request(method, path, body=json.dumps(body) if body is not None else None, headers=h)
    r = c.getresponse()
    out = r.status, json.loads(r.read() or b"{}")
    c.close()
    return out


for _ in range(60):
    try:
        call("GET", "/health")
        break
    except OSError:
        time.sleep(0.2)


def sent():
    try:
        return [json.loads(x) for x in open(REC)]
    except OSError:
        return []


try:
    # ---------------------------------------------------------------- 1. the Mac helper
    st, h = call("GET", "/health")
    check("the helper reports the Messages account", st == 200 and h.get("ok") and "Jarvis" in h.get("account", ""), (st, h))
    st, h = call("POST", "/send", {"to": "+12125552101", "text": "hi"}, token="wrong-" + "x" * 30)
    check("a wrong token is refused", st == 403 and not any(a and "hi" in a for a in sent()))
    st, h = call("POST", "/send", {"to": "+12125552101", "text": "x"}, token=None)
    check("no token is refused", st == 403)
    st, h = call("POST", "/send", {"to": "911", "text": "x"})
    check("emergency / odd numbers are refused", st == 400)
    st, h = call("POST", "/send", {"to": "+19005551234", "text": "x"})
    check("premium-rate numbers are refused", st == 400)
    st, h = call("POST", "/send", {"to": "+12125552101", "text": "y" * 2001})
    check("over-long texts are refused", st == 400)
    tricky = 'It\'ll be 65 & dry" end tell do shell script "say pwned'
    st, h = call("POST", "/send", {"to": "(212) 555-2101", "text": tricky})
    last = sent()[-1] if sent() else []
    check("a text is sent to the number in one format", st == 200 and h.get("to") == "+12125552101", (st, h))
    check("the words reach Messages as an argument, never inside the script",
          last[-2:] == ["+12125552101", tricky] and tricky not in last[1], last)
    st, h = call("POST", "/send", {"to": "Riley@iCloud.com", "text": "hello"})
    check("an Apple ID email works as a recipient", st == 200 and h.get("to") == "riley@icloud.com", (st, h))
    log = open(os.path.join(WORK, "Library", "Logs", "JarvisTexts.log")).read()
    check("the helper's log keeps who and when, never the words", "+12125552101" in log and "65 & dry" not in log and "hello" not in log)
    codes = [call("POST", "/send", {"to": "+12125552101", "text": f"n{i}"})[0] for i in range(30)]
    check("at most 30 texts a minute, whatever asks", codes.count(429) >= 1 and codes[0] == 200, codes[-5:])
    # ---- replies: the inbox
    st, h = call("POST", "/inbox", {"after": None, "from": ["+12125552101"]})
    start = h.get("next")
    check("the first look only learns the position: nothing old is replayed", st == 200 and h.get("ok") and h.get("messages") == [] and start >= 1, h)
    st, h = call("POST", "/inbox", {"after": start, "from": ["+12125552101"]}, token="wrong-" + "x" * 30)
    check("the inbox needs the token too", st == 403 and "messages" not in h)
    incoming(1, "What's the weather tomorrow?")
    incoming(2, "a text from Riley to Jarvis")
    incoming(3, "spam from a stranger")
    incoming(1, "sent by Jarvis itself", mine=1)
    incoming(1, "too old to answer", age=3600)
    incoming(1, "yes, see you at 6", room="chat123456")            # Sam in the family group chat Jarvis is in
    incoming(1, 'Loved “Tomorrow: high 65”', assoc=2000)           # a tapback on Jarvis's reply
    word = "Is the garage closed?"
    incoming(1, None, body=b"\x04\x0bstreamtyped\x81\xe8\x03\x84\x01@\x84\x84\x84\x12NSAttributedString\x00\x84\x84\x08NSObject"
             b"\x00\x85\x92\x84\x84\x84\x08NSString\x01\x94\x84\x01+" + bytes([len(word)]) + word.encode() + b"\x86\x84")
    st, h = call("POST", "/inbox", {"after": start, "from": ["(212) 555-2101"]})
    texts = [m["text"] for m in h.get("messages") or []]
    check("only one-to-one texts TO Jarvis FROM the asked-about phone come back (not Riley's, a stranger's, Jarvis's own, "
          "old ones, group chats or tapbacks)",
          texts == ["What's the weather tomorrow?", word], texts)
    check("newer Macs' attributedBody messages are read", word in texts, texts)
    check("the position moves past everything looked at", h.get("next", 0) > start, h)
    st, h = call("POST", "/inbox", {"after": h["next"], "from": ["+12125552101"]})
    check("nothing is handed over twice", h.get("messages") == [], h)
    log = open(os.path.join(WORK, "Library", "Logs", "JarvisTexts.log")).read()
    check("the inbox log keeps who, never the words", "inbox: 2" in log and "garage" not in log and "weather" not in log)
    os.rename(CHATDB, CHATDB + ".hidden")
    st, h = call("POST", "/inbox", {"after": 1, "from": ["+12125552101"]})
    os.rename(CHATDB + ".hidden", CHATDB)
    check("no Messages database (macOS 27 after the Messages folder was moved): the inbox says so plainly, not 'Full Disk Access'",
          not h.get("ok") and "no Messages database" in (h.get("error") or ""), h)
    json.dump({"token": TOKEN, "allow": ["192.168.1.202"], "port": PORT, "bind": "127.0.0.1"}, open(cfgp, "w"))
finally:
    helper.terminate()
    helper.wait(10)

# a fresh helper that answers only the hub (not this test's 127.0.0.1)
helper = subprocess.Popen([sys.executable, os.path.join(SRC, "deploy", "imessage", "jarvis_texts.py")], env=env,
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
try:
    for _ in range(60):
        try:
            st, h = call("GET", "/health")
            break
        except OSError:
            time.sleep(0.2)
    check("only the hub's address is answered, even with the right token", st == 403, (st, h))
finally:
    helper.terminate()
    helper.wait(10)
json.dump({"token": TOKEN, "allow": ["127.0.0.1"], "port": PORT, "bind": "127.0.0.1"}, open(cfgp, "w"))
helper = subprocess.Popen([sys.executable, os.path.join(SRC, "deploy", "imessage", "jarvis_texts.py")], env=env,
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
for _ in range(60):
    try:
        call("GET", "/health")
        break
    except OSError:
        time.sleep(0.2)

# ---------------------------------------------------------------- 2. Jarvis's side
try:
    import tools
    import texts_link as TL
    cfg = {"owner": {"id": "sam", "name": "Sam", "role": "adult"}, "telephony": {"callback": "+12125552101"},
           "texts": {"imessage": {"url": f"http://127.0.0.1:{PORT}", "token": TOKEN, "replies": False}}}   # the listener is driven by hand below
    TL.boot(cfg)
    TL.family_phones = lambda c: {"riley": "+12125552102", "casey": "+12125550123", "sam": "+12125552101"}
    check("send_text is offered once the Mac is connected", "send_text" in tools.TOOLS and tools.TOOLS["send_text"]["available"](cfg))
    check("without the Mac it isn't offered", not tools.TOOLS["send_text"]["available"]({}))
    before = len(sent())
    r = tools.run(cfg, "Sam", "send_text", {"to": "Riley", "text": "Sunday: high 65, low 58, mostly dry."})
    check("Jarvis asks first and shows who and what", r.get("needs_confirmation") and "Riley" in r.get("summary", "")
          and "mostly dry" in r.get("summary", "") and len(sent()) == before, r)
    r = tools.run(cfg, "Sam", "send_text", {"to": "Riley", "text": "Sunday: high 65, low 58, mostly dry."}, confirmed=True)
    check("after yes, the text goes to Riley's phone from the Settings page", r.get("ok") and r.get("to") == "+12125552102"
          and sent()[-1][-2:] == ["+12125552102", "Sunday: high 65, low 58, mostly dry."], r)
    r = tools.run(cfg, "Sam", "send_text", {"to": "me", "text": "test"}, confirmed=True)
    check("'text me' goes to my own cell", r.get("ok") and r.get("to") == "+12125552101", r)
    r = tools.run(cfg, "Sam", "send_text", {"to": "Grandma", "text": "hi"}, confirmed=True)
    check("an unknown name asks for a number instead of guessing", not r.get("ok") and "number" in (r.get("error") or ""), r)
    kid = dict(cfg, owner={"id": "casey", "name": "Casey", "role": "child"})
    r = tools.run(kid, "Casey", "send_text", {"to": "Riley", "text": "hi mom"}, confirmed=True)
    check("a child's Jarvis can't text unless a parent allows it", r.get("limited") and not r.get("ok"), r)
    kid_ok = dict(kid, limits={"deny_risks": ["spend", "secure"], "deny_groups": [], "deny_tools": []})
    r = tools.run(kid_ok, "Casey", "send_text", {"to": "Riley", "text": "hi mom"}, confirmed=True)
    check("with 'Send messages' switched on by a parent, the child can text", r.get("ok"), r)
    off = dict(cfg, texts={"imessage": {"url": "http://8.8.8.8:4790", "token": TOKEN}})
    TL.STATE["cfg"] = off
    r = tools.run(off, "Sam", "send_text", {"to": "me", "text": "x"}, confirmed=True)
    check("the Mac is reached on the home network only", not r.get("ok"), r)
    TL.STATE["cfg"] = cfg
    # ---- replies: Jarvis's side
    asked = []

    class FakeSrv:
        @staticmethod
        def ask(c, person, q):
            asked.append((person, q))
            return {"answer": "**Tomorrow:** high 65, low 58 [0][W3].\n\n\n\nMostly dry [W1, W2]."}
    sys.modules["__main__"].ask = FakeSrv.ask
    TL.STATE["inbox"] = None
    n0 = len(sent())
    check("the listener's first look answers nothing old", TL.poll_once(cfg, "+12125552101") == 0 and len(sent()) == n0)
    incoming(1, "weather tomorrow?")
    incoming(2, "Riley's text is for her own Jarvis")
    TL.poll_once(cfg, "+12125552101")
    check("a text from my phone is answered by my Jarvis as me", asked == [("Sam", "weather tomorrow?")], asked)
    check("the answer goes back to my phone as plain text (no [0] marks, no stars)",
          sent()[-1][-2:] == ["+12125552101", "Tomorrow: high 65, low 58.\n\nMostly dry."], sent()[-1:])
    check("another person's text is never fetched by my Jarvis", len(asked) == 1 and len(sent()) == n0 + 1)
    check("after replying, my conversation is shown in Messages so my text counts as read", opened()[-1:] == ["imessage:+12125552101"], opened())
    n_open = len(opened())
    tools.run(cfg, "Sam", "send_text", {"to": "Riley", "text": "plain send"}, confirmed=True)
    check("an ordinary send (not a reply) doesn't open anything on the Mac", len(opened()) == n_open, opened())
    check("Jarvis's own sent texts aren't answered again", TL.poll_once(cfg, "+12125552101") == 0 and len(asked) == 1)
    TL.text_reminder(cfg, {"message": "call Dana", "for": "Sam"})
    check("a text reminder goes to my own phone by iMessage", sent()[-1][-2:] == ["+12125552101", "⏰ call Dana"], sent()[-1:])
    fell = []
    TL.STATE["prev_text"] = lambda c, j: fell.append(j["message"])
    TL.STATE["cfg"] = dict(cfg, texts={"imessage": {"url": "http://127.0.0.1:9", "token": TOKEN}})   # the Mac is off
    TL.text_reminder(cfg, {"message": "take the bins out", "for": "Sam"})
    TL.STATE["cfg"] = cfg
    check("if the text can't go, the reminder falls back (Telegram / a card) instead of vanishing", fell == ["take the bins out"], fell)
    real_fp = TL.family_phones
    TL.family_phones = lambda c: {"sam": "+12125552101", "casey": "+12125552101"}
    TL.POLL, TL.STATE["inbox_error"] = 0.2, None
    TL.boot(dict(cfg, texts={"imessage": dict(cfg["texts"]["imessage"], replies=True)}))
    time.sleep(1.2)
    check("a phone shared by two people on the Settings page: neither Jarvis answers its texts", "share" in (TL.STATE["inbox_error"] or ""),
          TL.STATE["inbox_error"])
    TL.STATE["cfg"] = cfg
    time.sleep(0.6)
    TL.family_phones = real_fp
    import threading
    listening = lambda: any(t.name == "texts: replies" and t.is_alive() for t in threading.enumerate())  # noqa: E731
    check("with texts set up, reminder texts use iMessage; 'replies': false starts no listener",
          tools.SENDERS.get("text") is TL.text_reminder and not listening())
    TL.POLL = 0.2
    TL.boot(dict(cfg, texts={"imessage": dict(cfg["texts"]["imessage"], replies=True)}))
    time.sleep(1.5)
    incoming(1, "are the doors locked?")
    for _ in range(40):
        if len(asked) > 1:
            break
        time.sleep(0.25)
    check("with replies on, the listener answers my texts by itself", listening() and asked[-1] == ("Sam", "are the doors locked?"), asked)
    TL.STATE["cfg"] = cfg
    time.sleep(1)
    check("a reload ends the old listener", not listening())
    import transfer_link
    c = transfer_link.copy_config(cfg, "copy", "192.168.1.5", "https://h", "http://192.168.1.202:4701", "jarvis")
    check("a transferred copy never gets the texts token", TOKEN not in json.dumps(c))
finally:
    helper.terminate()
    helper.wait(10)
    shutil.rmtree(WORK, ignore_errors=True)

print(f"\n{sum(RESULTS)}/{len(RESULTS)} passed")
sys.exit(0 if all(RESULTS) else 1)
