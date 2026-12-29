#!/usr/bin/env python3
"""Section S: the app's side of the hub (1.4.0).

  * /api/v1: typed message parts, one conversation, a retry never runs twice, the same turn as JSON or as events;
  * a phone signs in at the front door for a device token (no cookie), shows under Devices, and is signed out there;
    the token stops at the door;
  * notifications: the provider token is signed correctly (checked against RFC 6979's own example), the request to
    Apple carries what it should and nothing on curl's command line, a phone Apple no longer knows is forgotten,
    reminders reach the app first and fall back to the Home Assistant app.

Nothing here leaves this machine: Apple is a stand-in.

    python3 tests/test_section_s.py
"""
import base64
import contextlib
import http.client
import io
import json
import os
import socket
import stat
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

SRC = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, SRC)
RESULTS = []


def check(name, ok, detail=""):
    RESULTS.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + name + (f"  ({str(detail)[:300]})" if detail and not ok else ""))


def free_port():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close()
    return p


WORK = tempfile.mkdtemp(prefix="jarvis-s-")
import tools  # noqa: E402
tools.DATA = os.path.join(WORK, "data")
os.makedirs(tools.DATA)
import languard  # noqa: E402
languard.OUTBOUND_LOG = os.path.join(WORK, "outbound.log")
import apns as AP  # noqa: E402
import app_link as APP  # noqa: E402
import frontdoor as FD  # noqa: E402
import webguard  # noqa: E402

# ---------------------------------------------------------------- 1. signing (apns.py)
D = 0xC9AFA9D845BA75166B5C215767B1D6934E50C3DB36E89B127B8A622B120F6721      # RFC 6979 A.2.5: the example key
r, s = AP.sign(D, b"sample")
check("ES256 signatures match RFC 6979's published example (P-256, SHA-256, 'sample')",
      r == 0xEFD48B2AACB6A8FD1140DD9CD45E81D69D2C877B56AAF991C34D0EA84EAF3716
      and s == 0xF7CB1C942D657C41D436C7A1B6E29F65F3E900DBB9AFF4064DC4AB2F843ACDA8, (hex(r), hex(s)))
r2, s2 = AP.sign(D, b"test")
check("... and its second one ('test')", r2 == 0xF1ABB023518351CD71D881567B1EA663ED3EFCF6C5132B354F28D3B0B7D38367
      and s2 == 0x019F4113742A2B14BD25926B49C649155F267E60D3814B4C0CC84250E46F0083, (hex(r2), hex(s2)))
PUB = AP.public_point(D)
check("the example key's public point is the published one",
      PUB == (0x60FED4BA255A9D31C961EB74C6356D68C049B8923B61FA6CE669622E60F29FB6, 0x7903FE1008B8BC99A41AE9E95628BC64F2F1B20C2D7E9F5177A3C294D4462299))
check("a signature verifies, and not for other words or another key",
      AP.verify(PUB, b"sample", r, s) and not AP.verify(PUB, b"sampl3", r, s) and not AP.verify(AP.public_point(D + 1), b"sample", r, s))


def p8(d, curve="2a8648ce3d030107"):
    """A .p8 file (PKCS#8) holding private number d, as Apple's AuthKey files are laid out."""
    ec = bytes.fromhex("020101") + b"\x04\x20" + d.to_bytes(32, "big")
    ec = b"\x30" + bytes([len(ec)]) + ec
    alg = bytes.fromhex("06072a8648ce3d0201") + b"\x06\x08" + bytes.fromhex(curve)
    body = bytes.fromhex("020100") + b"\x30" + bytes([len(alg)]) + alg + b"\x04" + bytes([len(ec)]) + ec
    der = b"\x30" + bytes([len(body)]) + body
    b = base64.b64encode(der).decode()
    return "-----BEGIN PRIVATE KEY-----\n" + "\n".join(b[i:i + 64] for i in range(0, len(b), 64)) + "\n-----END PRIVATE KEY-----\n"


check("the private number is read from a .p8 key file", AP.private_number(p8(D)) == D)
bad = []
for label, text in (("not a key", "hello"), ("another curve", p8(D, "2b8104002200000000")[:200]), ("cut short", p8(D)[:120] + "\n-----END PRIVATE KEY-----"),
                    ("secp384r1", p8(D, "2b81040022000000"))):
    try:
        AP.private_number(text)
        bad.append(label)
    except ValueError:
        pass
check("anything that is not a P-256 .p8 key is refused in plain words", not bad, bad)
tok = AP.provider_token(D, "ABCDE12345", "TEAM123456", now=1_800_000_000)
h64, b64_, sig = tok.split(".")
pad = lambda x: base64.urlsafe_b64decode(x + "=" * (-len(x) % 4))  # noqa: E731
raw = pad(sig)
check("the provider token is a JWT: ES256, the key id, the team, the time, a 64-byte signature that verifies",
      json.loads(pad(h64)) == {"alg": "ES256", "kid": "ABCDE12345"} and json.loads(pad(b64_)) == {"iss": "TEAM123456", "iat": 1_800_000_000}
      and len(raw) == 64 and AP.verify(PUB, f"{h64}.{b64_}".encode(), int.from_bytes(raw[:32], "big"), int.from_bytes(raw[32:], "big")))

# ---------------------------------------------------------------- 2. the request to Apple (a stand-in for Apple)
KEY = os.path.join(WORK, "AuthKey_ABCDE12345.p8")
open(KEY, "w").write(p8(D))
CFG = {"app": {"apns": {"key_file": KEY, "key_id": "ABCDE12345", "team_id": "TEAM123456", "bundle_id": "com.example.jarvis"}},
       "owner": {"name": "Sam", "role": "adult"}, "server": {"door_secret": "door-secret-1"}}
check("push is off without the settings, and with placeholders",
      AP.settings({}) is None and AP.settings({"app": {"apns": {"key_file": "PUT-PATH", "key_id": "PUT-KEY-ID", "team_id": "x", "bundle_id": "y"}}}) is None
      and AP.problems({}) == [] and AP.problems({"app": {"apns": {"key_file": "PUT-PATH", "key_id": "PUT-KEY-ID"}}}) == [])
check("the settings are read when complete", AP.settings(CFG) and AP.problems(CFG) in ([], ["curl is not installed (Apple's push service needs HTTP/2): add the curl package"]))
half = AP.problems({"app": {"apns": {"key_file": os.path.join(WORK, "missing.p8"), "key_id": "short", "team_id": "TEAM123456", "bundle_id": "com.example.jarvis"}}})
check("a half-filled block says what is wrong, item by item", len(half) >= 2 and any("key_id" in p for p in half) and any("key_file" in p for p in half), half)

CALLS, ANSWERS = [], []
CLOUD = []
AP.TRANSPORT = lambda url, headers, body, timeout=15: (CALLS.append((url, headers, body)), ANSWERS.pop(0) if ANSWERS else (200, ""))[1]
languard.note_cloud = lambda method, url, reason="cloud": CLOUD.append((method, url, reason))
TOKEN_A, TOKEN_B = "a1" * 32, "b2" * 32
out = AP.send(CFG, {"token": TOKEN_A, "environment": "production"}, {"title": "Jarvis", "body": "Dinner is at seven, sir."},
              data={"jarvis": {"v": 1, "message": "m7"}}, category="JARVIS_CONFIRM", thread="jarvis")
url, hdr, body = CALLS[-1]
pl = json.loads(body)
check("a notification goes to Apple's production host for that device, as an alert for the app's bundle",
      out == {"ok": True} and url == f"https://api.push.apple.com/3/device/{TOKEN_A}" and hdr["apns-topic"] == "com.example.jarvis"
      and hdr["apns-push-type"] == "alert" and hdr["authorization"].startswith("bearer ey"), (out, url, hdr))
check("it carries the words, the conversation message it belongs to, and the category for the Yes/No buttons",
      pl["aps"]["alert"] == {"title": "Jarvis", "body": "Dinner is at seven, sir."} and pl["jarvis"]["message"] == "m7"
      and pl["aps"]["category"] == "JARVIS_CONFIRM" and pl["aps"]["thread-id"] == "jarvis", pl)
check("it is checked and logged as CLOUD first, with the device token shortened in the log",
      CLOUD and CLOUD[-1][0] == "POST" and "api.push.apple.com" in CLOUD[-1][1] and TOKEN_A not in CLOUD[-1][1] and CLOUD[-1][2].startswith("cloud: apple push"), CLOUD[-1:])
AP.send(CFG, {"token": TOKEN_A, "environment": "sandbox"}, {"title": "t", "body": "b"})
check("a development build's phone is reached through Apple's sandbox host", CALLS[-1][0].startswith("https://api.sandbox.push.apple.com/3/device/"))
check("the provider token is signed once and reused", CALLS[-1][1]["authorization"] == CALLS[-2][1]["authorization"])
ANSWERS[:] = [(410, '{"reason":"Unregistered"}')]
gone = AP.send(CFG, {"token": TOKEN_A}, {"title": "t", "body": "b"})
ANSWERS[:] = [(400, '{"reason":"BadDeviceToken"}')]
gone2 = AP.send(CFG, {"token": TOKEN_A}, {"title": "t", "body": "b"})
ANSWERS[:] = [(429, '{"reason":"TooManyRequests"}')]
busy = AP.send(CFG, {"token": TOKEN_A}, {"title": "t", "body": "b"})
check("Apple saying the phone is gone is told apart from Apple being busy",
      gone["gone"] and gone2["gone"] and not busy["gone"] and not busy["ok"] and busy["reason"] == "TooManyRequests", (gone, gone2, busy))
n0 = len(CALLS)
ANSWERS[:] = [(403, '{"reason":"ExpiredProviderToken"}'), (200, "")]
again = AP.send(CFG, {"token": TOKEN_A}, {"title": "t", "body": "b"})
check("an expired provider token is signed again and the notification retried once", again == {"ok": True} and len(CALLS) == n0 + 2)
ANSWERS[:] = [(403, '{"reason":"InvalidProviderToken"}'), (403, '{"reason":"InvalidProviderToken"}')]
n0 = len(CALLS)
never = AP.send(CFG, {"token": TOKEN_A}, {"title": "t", "body": "b"})
check("... but only once", not never["ok"] and len(CALLS) == n0 + 2, never)
big = AP.send(CFG, {"token": TOKEN_A}, {"title": "Jarvis", "body": "é" * 6000})
check("words too long for Apple's 4 KB are shortened, never refused",
      big == {"ok": True} and len(CALLS[-1][2].encode()) <= 4096 and json.loads(CALLS[-1][2])["aps"]["alert"]["body"].endswith("…"), len(CALLS[-1][2].encode()))
n0 = len(CALLS)
check("something that is not a device token never reaches Apple",
      AP.send(CFG, {"token": "not-a-token"}, {"title": "t", "body": "b"})["gone"] and len(CALLS) == n0)
n0 = len(CALLS)
check("without the settings nothing is sent", not AP.send({}, {"token": TOKEN_A}, {"title": "t", "body": "b"})["ok"] and len(CALLS) == n0)


def boom(*a, **k):
    raise languard.NotLocal("refused")


languard.note_cloud = boom
n0 = len(CALLS)
ref = AP.send(CFG, {"token": TOKEN_A}, {"title": "t", "body": "b"})
check("when the guard refuses the address, curl is never started", not ref["ok"] and len(CALLS) == n0, ref)
languard.note_cloud = lambda method, url, reason="cloud": CLOUD.append((method, url, reason))

# the real launch, with a stand-in curl that writes down what it was given
fake = os.path.join(WORK, "bin")
os.makedirs(fake)
shot = os.path.join(WORK, "curl-call.json")
open(os.path.join(fake, "curl"), "w").write(f"""#!{sys.executable}
import json, os, sys
json.dump({{"argv": sys.argv[1:], "stdin": sys.stdin.read(), "env": dict(os.environ)}}, open({shot!r}, "w"))
sys.stdout.write('{{"reason":"BadDeviceToken"}}\\n400')
""")
os.chmod(os.path.join(fake, "curl"), 0o755)
old_path = os.environ["PATH"]
os.environ["PATH"] = fake + os.pathsep + old_path
os.environ["HTTPS_PROXY"] = "http://proxy.example:3128"
status, text = AP._curl("https://api.push.apple.com/3/device/" + TOKEN_A, {"authorization": "bearer SECRET.TOKEN", "apns-topic": "com.example.jarvis"},
                        '{"aps":{"alert":{"body":"He said \\"hello\\"\\nand left"}}}')
os.environ["PATH"] = old_path
del os.environ["HTTPS_PROXY"]
call = json.load(open(shot))
check("curl's answer is read back: the status and Apple's reason", status == 400 and json.loads(text)["reason"] == "BadDeviceToken", (status, text))
check("curl is told: HTTP/2, https only, no proxy, no redirects, a time limit",
      all(x in call["argv"] for x in ("--http2", "--noproxy", "--max-time")) and call["argv"][call["argv"].index("--proto") + 1] == "=https"
      and call["argv"][call["argv"].index("--max-redirs") + 1] == "0", call["argv"])
check("the provider token, the device and the words are on its standard input, never on its command line",
      "SECRET.TOKEN" in call["stdin"] and not [a for a in call["argv"] if "SECRET" in a or TOKEN_A in a or "hello" in a], call["argv"])
check("quotes and line breaks in the words survive the trip", 'data-binary = "{\\"aps\\"' in call["stdin"] and '\\\\\\"hello\\\\\\"\\\\nand left' in call["stdin"], call["stdin"])
check("the proxy setting of the environment is not handed to curl", "HTTPS_PROXY" not in call["env"])
log = open(languard.OUTBOUND_LOG).read() if os.path.exists(languard.OUTBOUND_LOG) else ""
check("the launch is in outbound.log as SPAWN, naming Apple", "SPAWN" in log and "api.push.apple.com" in log, log[-300:])

# ---------------------------------------------------------------- 3. the conversation (app_link.py)
# app_link asks the running server (the __main__ module) for ask / see / clean_person: this file stands in for it.
VERSION = "1.4.0-test"
ASKED, SEEN_PICS = [], []
NEXT = {"action": None, "sleep": 0, "fail": None}


def clean_person(p):
    return "Sam"


def get_state(cfg, person):
    return {"brain": "network", "voice": "network"}


class Bay:
    """A stand-in for the household voice."""
    said, down = [], False

    def speak(self, text):
        if Bay.down:
            raise RuntimeError("speech server is not answering")
        if len(text) > 600:
            raise ValueError("capped")
        Bay.said.append(text)
        return b"RIFF" + text.encode()[:40], False


VOICES = {"network": Bay()}


def ask(cfg, person, question):
    ASKED.append((person, question))
    if NEXT["sleep"]:
        time.sleep(NEXT["sleep"])
    if NEXT["fail"]:
        raise RuntimeError(NEXT["fail"])
    return {"answer": f"Very good, sir: {question[:40]}", "brain": "network", "seconds": 0.1, "action": NEXT["action"],
            "links": [{"href": "/mission_app/abc/index.html", "label": "Open"}] if "build" in question else [], "files": []}


def see(cfg, person, image, question, purpose, task=None):
    SEEN_PICS.append((question, purpose, len(image)))
    return {"answer": "A red bicycle, sir.", "brain": "vision", "seconds": 0.2}


bad = []
for label, payload in (("no parts", {}), ("empty", {"parts": []}), ("blank text", {"text": "   "}), ("unknown type", {"parts": [{"type": "video", "name": "x"}]}),
                       ("bad link", {"parts": [{"type": "link", "url": "javascript:alert(1)"}]}), ("bad place", {"parts": [{"type": "location", "lat": 123, "lon": 0}]}),
                       ("two pictures", {"parts": [{"type": "image", "data": "x"}, {"type": "image", "data": "y"}]}), ("not objects", {"parts": ["hi"]}),
                       ("too many", {"parts": [{"type": "text", "text": "a"}] * 9})):
    try:
        APP.clean_parts(payload)
        bad.append(label)
    except APP.BadMessage:
        pass
check("a message is checked part by part; a part type this Jarvis doesn't take yet is refused by name", not bad, bad)
try:
    APP.clean_parts({"parts": [{"type": "video", "name": "x"}]})
except APP.BadMessage as e:
    check("... and the refusal lists the types it does take", all(p in str(e) for p in APP.PARTS), e)
q = APP.question_from(APP.clean_parts({"parts": [{"type": "text", "text": "summarize this"}, {"type": "link", "url": "https://example.com/a", "title": "A post"},
                                                 {"type": "location", "lat": 40.7128, "lon": -73.9352, "label": "home"}]}))
check("text, a link and a location become the words Jarvis is asked", q.startswith("summarize this\nA post: https://example.com/a") and "home, 40.7128, -73.9352" in q, q)

user, reply, repeat = APP.turn(CFG, "Sam", {"client_id": "c-0000001", "text": "what's for dinner"})
check("a turn stores the question and the answer, in order, with ids",
      (user["seq"], reply["seq"], user["role"], reply["role"], reply["reply_to"]) == (1, 2, "user", "assistant", "m1") and not repeat
      and reply["parts"] == [{"type": "text", "text": "Very good, sir: what's for dinner"}] and ASKED[-1] == ("Sam", "what's for dinner"), (user, reply))
n = len(ASKED)
u2, r2_, rep2 = APP.turn(CFG, "Sam", {"client_id": "c-0000001", "text": "what's for dinner"})
check("the same client_id again runs nothing and gets the first answer back", rep2 and len(ASKED) == n and r2_["id"] == reply["id"] and u2["id"] == user["id"])
NEXT["sleep"] = 0.4
got = []
ts = [threading.Thread(target=lambda: got.append(APP.turn(CFG, "Sam", {"client_id": "c-0000002", "text": "text Riley I'm late"}))) for _ in range(4)]
n = len(ASKED)
[t.start() for t in ts]; [t.join() for t in ts]
NEXT["sleep"] = 0
check("four copies of one message arriving together (a retrying phone) run once and all get the same answer",
      len(ASKED) == n + 1 and len({g[1]["id"] for g in got}) == 1 and sum(1 for g in got if not g[2]) == 1, [(g[1]["id"], g[2]) for g in got])
NEXT["action"] = {"type": "confirm", "summary": "text Riley: “I'm late”"}
_, r3, _ = APP.turn(CFG, "Sam", {"client_id": "c-0000003", "text": "text Riley I'm late"})
NEXT["action"] = None
check("an answer that waits for a yes or no says so, for the app's two buttons", r3.get("action") == {"type": "confirm", "summary": "text Riley: “I'm late”"})
_, r4, _ = APP.turn(CFG, "Sam", {"text": "open the last build"})
check("links to things Jarvis made come with the answer", r4.get("links") == [{"href": "/mission_app/abc/index.html", "label": "Open"}])
PIC = "data:image/jpeg;base64," + base64.b64encode(b"\xff\xd8" + b"0" * 3000).decode()
u5, r5, _ = APP.turn(CFG, "Sam", {"parts": [{"type": "image", "data": PIC}, {"type": "text", "text": "what is this"}]})
check("a picture goes to the brain that sees, with the question", SEEN_PICS[-1][:2] == ("what is this", "eyes") and r5["parts"][0]["text"] == "A red bicycle, sir.")
NEXT["fail"] = "the brain is not answering"
_, r6, _ = APP.turn(CFG, "Sam", {"text": "hello"})
NEXT["fail"] = None
check("a brain that is down is an answer that says so, not a broken conversation", r6.get("error") and "the brain is not answering" in r6["parts"][0]["text"])
h = APP.history("Sam")
check("the conversation reads back newest-last", [m["seq"] for m in h["messages"]] == list(range(1, h["latest"] + 1)) and h["latest"] == r6["seq"])
check("?after gives only what is newer, ?before only what is older",
      [m["seq"] for m in APP.history("Sam", after=h["latest"] - 2)["messages"]] == [h["latest"] - 1, h["latest"]]
      and [m["seq"] for m in APP.history("Sam", before=4, limit=2)["messages"]] == [2, 3] and APP.history("Sam", before=4, limit=2)["more"])
logf = os.path.join(tools.DATA, "app", "messages-sam.jsonl")
txt = open(logf).read()
check("it is kept in data/app, private, and a picture's bytes are not kept",
      stat.S_IMODE(os.stat(logf).st_mode) == 0o600 and PIC[:60] not in txt and '"kept": false' in txt and not any("data" in p for m in h["messages"] for p in m["parts"]))
APP._LOGS.clear()
open(logf, "a").write('{"seq": 99, "role": "assi')            # a torn last line, as after a power cut
h2 = APP.history("Sam")
_, r7, rep7 = APP.turn(CFG, "Sam", {"client_id": "c-0000001", "text": "what's for dinner"})
check("after a restart the conversation, the numbering and the retry memory are all still there",
      [m["id"] for m in h2["messages"]] == [m["id"] for m in h["messages"]] and rep7 and r7["id"] == reply["id"])
check("another person on the same Jarvis has their own conversation", APP.history("Riley")["messages"] == [])

# ---------------------------------------------------------------- 4. phones and notifications
d1 = APP.register_device("Sam", {"device_id": "dev-sam-0001", "platform": "ios", "token": TOKEN_A.upper(), "environment": "development", "name": "Sam's iPhone"})
check("a phone registers: token kept lower-case, development means Apple's sandbox",
      d1["token"] == TOKEN_A and d1["environment"] == "sandbox" and len(APP.devices("Sam")) == 1)
df = os.path.join(tools.DATA, "app", "devices.json")
check("devices.json is private", stat.S_IMODE(os.stat(df).st_mode) == 0o600)
APP.register_device("Sam", {"device_id": "dev-sam-0001", "token": TOKEN_B, "environment": "production", "name": "Sam's iPhone"})
check("registering again replaces that phone's token (Apple changes them)", [d["token"] for d in APP.devices("Sam")] == [TOKEN_B])
APP.register_device("Riley", {"device_id": "dev-riley-001", "token": TOKEN_B, "name": "hand-me-down"})
check("a phone handed to someone else stops getting the first person's notifications",
      APP.devices("Sam") == [] and [d["token"] for d in APP.devices("Riley")] == [TOKEN_B])
bad = []
for label, p in (("no id", {"token": TOKEN_A}), ("bad token", {"device_id": "dev-sam-0001", "token": "zz"}), ("android", {"device_id": "dev-sam-0001", "token": TOKEN_A, "platform": "android"})):
    try:
        APP.register_device("Sam", p)
        bad.append(label)
    except APP.BadMessage:
        pass
check("a registration without an id, with a bad token or for another platform is refused", not bad, bad)
APP.register_device("Sam", {"device_id": "dev-sam-0001", "token": TOKEN_A, "name": "Sam's iPhone"})
APP.register_device("Sam", {"device_id": "dev-sam-ipad", "token": "c3" * 32, "name": "Sam's iPad"})
CALLS.clear()
m, n = APP.post(CFG, "Sam", "The dryer has finished, sir.", title="House")
check("Jarvis speaking first joins the conversation and reaches every phone that person registered",
      n == 2 and len(CALLS) == 2 and APP.history("Sam")["messages"][-1]["id"] == m["id"] and m["source"] == "jarvis"
      and json.loads(CALLS[0][2])["jarvis"] == {"v": 1, "message": m["id"], "seq": m["seq"]} and {c[0][-64:] for c in CALLS} == {TOKEN_A, "c3" * 32})
check("... and nobody else's", not [c for c in CALLS if c[0].endswith(TOKEN_B)])
ANSWERS[:] = [(410, '{"reason":"Unregistered"}'), (200, "")]
APP.post(CFG, "Sam", "Second note")
check("a phone Apple no longer knows is forgotten; the other keeps working", [d["device_id"] for d in APP.devices("Sam")] == ["dev-sam-ipad"])
ANSWERS[:] = [(503, "")]
APP.post(CFG, "Sam", "Third note")
check("Apple being unavailable forgets nobody", [d["device_id"] for d in APP.devices("Sam")] == ["dev-sam-ipad"] and APP.status(CFG)["failed"] >= 2)

HA = []
tools.SENDERS.clear()
tools.SENDERS["notify"] = lambda cfg, job: HA.append(job)        # the Home Assistant app, set up before
APP.boot(CFG)
CALLS.clear()
tools.SENDERS["notify"](CFG, {"for": "Sam", "message": "call Dana"})
check("a reminder goes to the Jarvis app when that person has it", len(CALLS) == 1 and "call Dana" in CALLS[0][2] and not HA
      and APP.history("Sam")["messages"][-1]["source"] == "reminder")
tools.SENDERS["notify"](CFG, {"for": "Casey", "message": "feed the dog"})
check("... and through the Home Assistant app, as before, when they don't", len(HA) == 1 and HA[0]["for"] == "Casey")
ANSWERS[:] = [(503, "")]
tools.SENDERS["notify"](CFG, {"for": "Sam", "message": "take the bins out"})
check("... and also when Apple could not be reached", len(HA) == 2 and HA[1]["message"] == "take the bins out")
APP.boot(CFG)
check("starting twice does not chain the reminder sender to itself", APP.STATE["prev_notify"] is not APP._reminder)
tools.SENDERS.clear()
APP.STATE["prev_notify"] = None
APP.boot({})
check("with no push and no Home Assistant app a reminder can still be set (2.1.1)", tools.SENDERS.get("notify") is APP._reminder)
_n = len(APP.history("Robin")["messages"])
tools.SENDERS["notify"]({}, {"for": "Robin", "message": "water the plants"})
_h = APP.history("Robin")["messages"]
check("... it is then kept in that person's conversation, once, where the Mac app and the page show it",
      len(_h) == _n + 1 and _h[-1]["source"] == "reminder" and "water the plants" in json.dumps(_h[-1], ensure_ascii=False) and APP.reaches({}, "Robin") is None, _h[-1:])
_texts = []
tools.SENDERS["text"] = lambda c, j: _texts.append(j)
tools.SENDERS["notify"]({}, {"for": "Robin", "message": "feed the cat"})
check("a household that only has texts still gets the text", len(_texts) == 1 and _texts[0]["message"] == "feed the cat" and APP.reaches({}, "Robin") == "text")


def _no_phone(c, j):
    raise tools.ToolError("no phone is set for Robin")


APP.STATE["prev_notify"] = _no_phone
tools.SENDERS["notify"]({}, {"for": "Robin", "message": "lock up"})
check("someone without a phone in Home Assistant gets the text too", len(_texts) == 2)
APP.STATE["prev_notify"] = None
tools.SENDERS.pop("text")
t = tools.TOOLS["notify_app"]
check("the notify_app tool is offered only when a phone is registered and push is set up",
      t["available"](CFG) and not t["available"]({"owner": {"name": "Sam"}}) and not t["available"](dict(CFG, owner={"name": "Quinn"})))


# ---------------------------------------------------------------- 5. the routes, through the real front door
class Jarvis(BaseHTTPRequestHandler):
    """A person's Jarvis, cut down to what app_link needs from server.Handler."""
    HEADERS = []

    def log_message(self, *a):
        pass

    def send_json(self, code, obj):
        body = json.dumps(obj).encode()
        self.send_response(code); self.send_header("Content-Type", "application/json"); self.send_header("Content-Length", str(len(body)))
        self.end_headers(); self.wfile.write(body)

    def go(self, method):
        Jarvis.HEADERS.append({k.lower(): v for k, v in self.headers.items()})
        if self.headers.get("X-Jarvis-Door") != "door-secret-1":
            return self.send_json(403, {"error": "front door only"})
        n = int(self.headers.get("Content-Length") or 0)
        payload = json.loads(self.rfile.read(n)) if n else None
        if not APP.handle(self, method, self.path, payload):
            self.send_json(404, {"error": "not the app's"})

    def do_GET(self):
        self.go("GET")

    def do_POST(self):
        self.go("POST")


jp, dp = free_port(), free_port()
jarvis = ThreadingHTTPServer(("127.0.0.1", jp), Jarvis); jarvis.daemon_threads = True; jarvis.cfg = CFG
threading.Thread(target=jarvis.serve_forever, daemon=True).start()
fj = os.path.join(WORK, "family.json")
json.dump({"family": "Testfamily", "public_name": "jarvis.test.lan", "host": "127.0.0.1", "port": dp, "trusted_proxies": [],
           "members": [{"id": "sam", "name": "Sam", "role": "adult", "port": jp, "secret": "door-secret-1"},
                       {"id": "casey", "name": "Casey", "role": "child", "port": jp, "secret": "door-secret-2"}]}, open(fj, "w"))
fcfg = FD.load_cfg(fj)
store = FD.Store(fcfg, fj)
store.set_password("sam", FD.hash_secret("correct horse battery"), "test")
door = webguard.Server(("127.0.0.1", dp), FD.Door); door.daemon_threads = True
door.cfg, door.store = fcfg, store
threading.Thread(target=door.serve_forever, daemon=True).start()


def req(method, path, headers=None, body=None, raw=False):
    hh = {"Host": "jarvis.test.lan", "Accept": "application/json"}
    if body is not None:
        hh["Content-Type"] = "application/json"
    hh.update(headers or {})
    c = http.client.HTTPConnection("127.0.0.1", dp, timeout=30)
    c.request(method, path, body=json.dumps(body) if body is not None else None, headers=hh)
    rr = c.getresponse()
    data = rr.read()
    out = (rr.status, dict((k.lower(), v) for k, v in rr.getheaders()), data if raw else (json.loads(data) if data[:1] in (b"{", b"[") else data))
    c.close()
    return out


check("the app's API answers nobody who has not signed in", req("GET", "/api/v1/hello")[0] == 401 and not Jarvis.HEADERS)
check("a wrong passphrase from the app is refused like any other",
      req("POST", "/frontdoor/api/login", body={"name": "Sam", "password": "nope", "app": {"device": "Sam's iPhone"}})[0] == 401)
r = req("POST", "/frontdoor/api/login", body={"name": "Sam", "password": "correct horse battery", "app": {"device": "Sam's iPhone <script>"}})
TOKEN = (r[2] or {}).get("token") or ""
check("the app signs in with the person's name and passphrase and gets a device token, and no cookie",
      r[0] == 200 and len(TOKEN) >= 40 and "set-cookie" not in r[1] and r[2]["name"] == "Sam" and r[2]["api"] == "/api/v1", r[:2])
check("a browser signing in still gets the cookie and never sees a token",
      (lambda b: b[0] == 200 and "jv_s=" in b[1].get("set-cookie", "") and "token" not in b[2])(req("POST", "/frontdoor/api/login", body={"name": "Sam", "password": "correct horse battery"})))
BEARER = {"Authorization": "Bearer " + TOKEN}
r = req("GET", "/api/v1/hello", BEARER)
CFG["app"]["name"] = "Friday"
check("hello carries the name this household gave its assistant", req("GET", "/api/v1/hello", BEARER)[2].get("assistant") == {"name": "Friday"})
del CFG["app"]["name"]
check("... and Jarvis when none was given", req("GET", "/api/v1/hello", BEARER)[2].get("assistant") == {"name": "Jarvis"})
check("with the token: hello says whose Jarvis this is and what the API can do",
      r[0] == 200 and r[2]["api"] == 1 and r[2]["person"] == "Sam" and r[2]["auth"] == "front door" and r[2]["features"]["parts"] == list(APP.PARTS)
      and r[2]["features"]["push"] == {"apns": True, "bundle_id": "com.example.jarvis", "fcm": False, "relay": False} and r[2]["version"] == "1.4.0-test", r[2])
# the away-from-home key (1.12.0): handed to a signed-in phone at home, never through Cloudflare
CF_ID, CF_SECRET = "0123456789abcdef0123456789abcdef.access", "ab" * 32
check("with no away-from-home key set, hello says so and the route is a plain 404",
      r[2]["features"].get("outside_token") is False and req("GET", "/api/v1/outside-token", BEARER)[0] == 404)
CFG["app"]["outside_token"] = {"client_id": " " + CF_ID.upper() + " ", "client_secret": CF_SECRET}
check("once it is set, hello tells the app there is one to collect", req("GET", "/api/v1/hello", BEARER)[2]["features"].get("outside_token") is True)
# features.ai (1.20.0): which outside AI services the app names before it sends anything
def AI(c): return APP.ai_services(c)
ANT = {"api": "anthropic", "base_url": "https://api.anthropic.com/v1", "model": "m", "api_key": "sk-real"}
LAN = {"base_url": "http://127.0.0.1:8000/v1", "model": "m", "api_key": "none"}
ROUTER = {"label": "Qwen (via LiteLLM)", "base_url": "http://127.0.0.1:4000/v1", "model": "qwen", "api_key": "sk-1"}
check("hello says what this person can have made, a list", isinstance(req("GET", "/api/v1/hello", BEARER)[2]["features"].get("makers"), list))
_kept = {k: APP.tools.TOOLS.get(k) for k in ("simulate", "design_part")}
APP.tools.TOOLS["simulate"] = {"name": "simulate", "risk": "read", "group": "workshop", "available": lambda c: True}
APP.tools.TOOLS["design_part"] = {"name": "design_part", "risk": "read", "group": "workshop", "available": lambda c: False}
check("... only what works here and is allowed", "lab" in APP.makers({}) and "bench" not in APP.makers({}) and "lab" not in APP.makers({"limits": {"deny_tools": ["simulate"]}}), APP.makers({}))
for _k, _v in _kept.items():
    APP.tools.TOOLS.pop(_k) if _v is None else APP.tools.TOOLS.update({_k: _v})
check("hello lists the outside AI services (a list)", isinstance(req("GET", "/api/v1/hello", BEARER)[2]["features"].get("ai"), list))
check("LAN-only hub with LAN brains: nothing leaves home ([])", AI({"brains": {"a": LAN, "c": ANT}}) == [])
check("cloud allowed: a Claude brain with a real key is named", AI({"network": {"models_lan_only": False}, "brains": {"a": LAN, "c": ANT}}) == ["Anthropic (Claude)"])
check("... but not while its key is a placeholder, nor a shared key pointing at one",
      AI({"network": {"models_lan_only": False}, "brains": {"c": dict(ANT, api_key="PUT-YOUR-KEY-HERE"),
                                                            "f": dict(ANT, api_key="same-as:c")}}) == [])
check("a shared key that points at a real one counts, and each company is named once",
      AI({"network": {"models_lan_only": False}, "brains": {"c": ANT, "f": dict(ANT, api_key="same-as:c")}}) == ["Anthropic (Claude)"])
check("known hosts get the company's name; the Workshop's OpenAI key adds OpenAI",
      AI({"network": {"models_lan_only": False}, "openai": {"api_key": "sk-o"},
          "brains": {"g": {"base_url": "https://generativelanguage.googleapis.com/v1beta/openai", "model": "g", "api_key": "k"}}})
      == ["Google (Gemini)", "OpenAI (ChatGPT)"])
check("a LAN model router is never called local-only: it may pass messages on",
      AI({"brains": {"r": ROUTER}}) == [APP.ROUTER_NOTE])
check("config app.ai says it outright and wins", AI({"app": {"ai": ["Anthropic (Claude)", " "]}, "brains": {"r": ROUTER}}) == ["Anthropic (Claude)"]
      and AI({"app": {"ai": []}, "brains": {"r": ROUTER}}) == [])
k = req("GET", "/api/v1/outside-token", BEARER)
check("a signed-in phone at home is handed the key, tidied (no spaces, lower case)", k[0] == 200 and k[2] == {"client_id": CF_ID, "client_secret": CF_SECRET}, k)
check("... and nobody who has not signed in", req("GET", "/api/v1/outside-token")[0] == 401
      and req("GET", "/api/v1/outside-token", {"Authorization": "Bearer " + "x" * 43})[0] == 401)


class Outside:
    """A request the server knows came in through Cloudflare Access (the front door said so beside its secret)."""
    headers = {"Accept": "application/json", "X-Jarvis-Access": "sam@example.com"}
    got = None

    class server:
        cfg = CFG

    def send_json(self, code, obj):
        Outside.got = (code, obj)


APP.handle(Outside(), "GET", "/api/v1/outside-token?person=Sam", None)
check("through Cloudflare the key is never handed over: only on the home network",
      Outside.got and Outside.got[0] == 403 and CF_SECRET not in json.dumps(Outside.got[1]), Outside.got)


class Checked(Outside):
    """The real server's own answer wins over anything in the headers."""
    headers = {"Accept": "application/json"}

    def via_access(self, door_checked=False):
        return "sam@example.com"


APP.handle(Checked(), "GET", "/api/v1/outside-token?person=Sam", None)
check("... and the server's own check decides, not a header", Outside.got[0] == 403)
NEW_SECRET = "cfast_" + "aB3dE6gH9jK2" * 4
got = APP.outside_token({"app": {"outside_token": {"client_id": CF_ID, "client_secret": " " + NEW_SECRET + "\n"}}})
check("Cloudflare's newer secret (cfast_ and 48 letters and digits) is taken, with its capitals kept", got and got["client_secret"] == NEW_SECRET, got)
check("the setup prompt's exact check knows both shapes, and a cut one of either is refused",
      APP.clean_outside_secret(NEW_SECRET, True) == NEW_SECRET and APP.clean_outside_secret(CF_SECRET, True) == CF_SECRET
      and not APP.clean_outside_secret(NEW_SECRET[:-1], True) and not APP.clean_outside_secret(CF_SECRET[:-1], True)
      and not APP.clean_outside_secret("cfast_", True) and not APP.clean_outside_secret(NEW_SECRET + "!", False))
bad = [b for b in ({"client_id": "nope", "client_secret": CF_SECRET}, {"client_id": CF_ID, "client_secret": "short"},
                   {"client_id": CF_ID}, "a string", {"client_id": CF_ID, "client_secret": CF_SECRET + "zz"})
       if APP.outside_token({"app": {"outside_token": b}}) or not APP.outside_token_problems({"app": {"outside_token": b}})]
check("a key that does not look like a service token is not handed out, and preflight is told why (never the values)",
      not bad and APP.outside_token_problems({}) == [] and CF_SECRET not in json.dumps(APP.outside_token_problems({"app": {"outside_token": {"client_id": "x", "client_secret": CF_SECRET}}})), bad)
del CFG["app"]["outside_token"]
check("the device token stops at the front door: the person's Jarvis never sees it",
      Jarvis.HEADERS and all("authorization" not in hd and TOKEN not in json.dumps(hd) for hd in Jarvis.HEADERS))
check("a made-up token, or one in the wrong shape, opens nothing",
      req("GET", "/api/v1/hello", {"Authorization": "Bearer " + "x" * 43})[0] == 401 and req("GET", "/api/v1/hello", {"Authorization": "Bearer a b"})[0] == 401)
devs = store.devices("sam")
check("the phone is listed under Devices by its name (with nothing from it that could be markup)",
      any(d["agent"] == "Jarvis app on Sam's iPhone script" for d in devs), [d["agent"] for d in devs])
r = req("POST", "/api/v1/messages", BEARER, {"client_id": "c-http-0001", "parts": [{"type": "text", "text": "good morning"}]})
check("a message through the door: the stored question and the answer come back",
      r[0] == 200 and r[2]["user"]["parts"][0]["text"] == "good morning" and r[2]["reply"]["parts"][0]["text"].startswith("Very good, sir") and r[2]["repeat"] is False, r[2])
r2 = req("POST", "/api/v1/messages", BEARER, {"client_id": "c-http-0001", "parts": [{"type": "text", "text": "good morning"}]})
check("the same message sent again is marked a repeat, with the same answer", r2[0] == 200 and r2[2]["repeat"] is True and r2[2]["reply"]["id"] == r[2]["reply"]["id"])
r = req("POST", "/api/v1/messages", BEARER, {"parts": [{"type": "video", "name": "x.mov"}]})
check("a part type this Jarvis doesn't take yet: 422 with the list of those it does", r[0] == 422 and r[2]["parts"] == list(APP.PARTS), r[:1])
NEXT["sleep"] = 0.3
r = req("POST", "/api/v1/messages", dict(BEARER, Accept="text/event-stream"), {"client_id": "c-http-0002", "text": "tell me a story"}, raw=True)
NEXT["sleep"] = 0
events = [(blk.split("\n")[0][7:], json.loads(blk.split("\n")[1][6:])) for blk in r[2].decode().strip().split("\n\n") if blk.startswith("event: ")]
names = [e[0] for e in events]
check("asked for as events, the same turn arrives as ack, delta, done (through the front door, unbuffered)",
      r[0] == 200 and r[1].get("content-type", "").startswith("text/event-stream") and names[0] == "ack" and names[-2:] == ["delta", "done"], names)
check("... the words of the delta are the answer, and done carries both stored messages",
      events[-2][1]["text"] == events[-1][1]["reply"]["parts"][0]["text"] and events[0][1]["user"]["id"] == events[-1][1]["user"]["id"])
r = req("POST", "/api/v1/messages", dict(BEARER, Accept="text/event-stream"), {"parts": []})
check("a bad message asked for as events is refused before any stream starts", r[0] == 422)
last = req("GET", "/api/v1/messages?limit=2", BEARER)
check("the conversation reads back over the API", last[0] == 200 and len(last[2]["messages"]) == 2 and last[2]["messages"][-1]["id"] == events[-1][1]["reply"]["id"])
r = req("POST", "/api/v1/devices", BEARER, {"device_id": "dev-http-0001", "platform": "ios", "token": "d4" * 32, "environment": "production", "name": "Sam's iPhone"})
check("the phone registers for notifications; the reply never repeats the whole push token",
      r[0] == 200 and r[2]["device"]["token"] == "d4d4d4d4…" and r[2]["push"]["apns"] is True, r[2])
lst = req("GET", "/api/v1/devices", BEARER)
check("the phones list shows it", lst[0] == 200 and "dev-http-0001" in [d["device_id"] for d in lst[2]["devices"]])
CALLS.clear()
r = req("POST", "/api/v1/push/test", BEARER, {"device_id": "dev-http-0001"})
check("a test notification goes to that phone only", r[0] == 200 and r[2]["ok"] and len(CALLS) == 1 and CALLS[0][0].endswith("d4" * 32), (r[2], len(CALLS)))
check("... and not to a phone that isn't registered", req("POST", "/api/v1/push/test", BEARER, {"device_id": "dev-nobody-01"})[0] == 404)
r = req("POST", "/api/v1/devices/remove", BEARER, {"device_id": "dev-http-0001"})
check("the phone can take itself off the list", r[0] == 200 and r[2]["removed"] == 1 and "dev-http-0001" not in [d["device_id"] for d in APP.devices("Sam")])
check("an address that is not in /api/v1 is a plain 404 that names the API version", (lambda x: x[0] == 404 and x[2].get("api") == 1)(req("GET", "/api/v1/nope", BEARER)))

# Jarvis's own voice
sp = APP.speakable("Here's the plan, sir:\n\n- **Lights**: on at 6 PM. See https://example.com/x for more.\n- `code` [W1]\n```\nprint(1)\n```\nDone!")
check("what is said aloud leaves out links, code, list marks and markdown",
      "http" not in sp and "*" not in sp and "`" not in sp and "print" not in sp and "[W1]" not in sp and sp.startswith("Here's the plan, sir: Lights: on at 6 PM.") and sp.endswith("Done!"), sp)
ch = APP.speech_chunks("This is one sentence of the answer. " * 40)
check("a long answer is cut at sentence ends into pieces the voice takes in one request",
      len(ch) > 2 and all(len(c) <= APP.SPEECH_CHUNK for c in ch) and all(c.endswith(".") for c in ch) and "".join(ch).count("sentence") == 40, [len(c) for c in ch])
check("text with no sentence ends is still cut, and nothing speakable gives no pieces",
      all(len(c) <= APP.SPEECH_CHUNK for c in APP.speech_chunks("x" * 2000)) and APP.speech_chunks("https://example.com/only-a-link") == [])
long_id = req("POST", "/api/v1/messages", BEARER, {"text": "tell me a long one"})[2]["reply"]["id"]
r = req("POST", "/api/v1/speech", BEARER, {"message": long_id}, raw=True)
check("an answer comes back as audio in the household voice, saying how many pieces it has",
      r[0] == 200 and r[1].get("content-type") == "audio/wav" and r[1].get("x-jarvis-chunks") == "1" and r[2].startswith(b"RIFF") and Bay.said[-1].startswith("Very good, sir"), (r[0], r[1]))
r = req("POST", "/api/v1/speech", BEARER, {"text": "One. " * 200, "chunk": 1}, raw=True)
check("free text works too, piece by piece", r[0] == 200 and int(r[1].get("x-jarvis-chunks")) >= 2 and r[1].get("x-jarvis-chunk") == "1")
check("a piece that doesn't exist, a message that doesn't exist, and nothing to say are each refused plainly",
      req("POST", "/api/v1/speech", BEARER, {"message": long_id, "chunk": 9})[0] == 416 and req("POST", "/api/v1/speech", BEARER, {"message": "m99999"})[0] == 404
      and req("POST", "/api/v1/speech", BEARER, {"text": "https://example.com/x"})[0] == 422)
Bay.down = True
r = req("POST", "/api/v1/speech", BEARER, {"message": long_id})
Bay.down = False
check("when the voice is down the app is told to use the phone's own voice", r[0] == 503 and r[2].get("fallback") == "device" and r[2].get("chunks") == 1, r)
check("hello says this Jarvis can speak", req("GET", "/api/v1/hello", BEARER)[2]["features"].get("speech") is True)

# the answer when the phone has already hung up
APP.register_device("Sam", {"device_id": "dev-http-0001", "token": "d4" * 32})


class Gone:
    """A handler whose phone hung up: every write fails."""
    headers = {"Accept": "application/json"}

    class server:
        cfg = CFG

    def send_json(self, code, obj):
        raise BrokenPipeError()


CALLS.clear()
APP.handle(Gone(), "POST", "/api/v1/messages", {"client_id": "c-gone-0001", "text": "what did I miss"})
mine = [c for c in CALLS if c[0].endswith("d4" * 32)]
check("if the phone hangs up before the answer is ready, the answer is kept and sent as a notification",
      len(mine) == 1 and "what did I miss" in mine[0][2] and APP.history("Sam")["messages"][-1]["source"] == "app")
CALLS.clear()
APP.handle(Gone(), "POST", "/api/v1/messages", {"client_id": "c-gone-0001", "text": "what did I miss"})
check("... once: the retry of that message does not notify again", not CALLS)

sid = next(d["id"] for d in store.devices("sam") if d["agent"].startswith("Jarvis app"))
store.revoke_device("sam", sid)
check("signing the phone out on the Settings page stops its token at once", req("GET", "/api/v1/hello", BEARER)[0] == 401)
r = req("POST", "/frontdoor/api/login", body={"name": "Sam", "password": "correct horse battery", "app": {"device": "iPad"}})
T2 = {"Authorization": "Bearer " + r[2]["token"]}
out = req("POST", "/frontdoor/api/logout", T2, {})
check("the app can sign itself out; that token is dead and no cookie is touched",
      out[0] == 200 and "set-cookie" not in out[1] and req("GET", "/api/v1/hello", T2)[0] == 401)
code = FD.setup_code()
store.set_setup_code("casey", FD.hash_secret(code.lower()), "test")
r = req("POST", "/frontdoor/api/login", body={"name": "Casey", "code": code})
r = req("POST", "/frontdoor/api/setup", body={"setup": r[2].get("setup"), "password": "a long enough one", "app": {"device": "Casey's iPhone"}})
check("first sign-in with a setup code works from the app too, and ends with a device token", r[0] == 200 and r[2].get("token") and r[2]["role"] == "child", r[2])

# ---------------------------------------------------------------- 6. the setup prompt (setup_app.py makes no connection)
import subprocess  # noqa: E402

cj = os.path.join(WORK, "config.json")
json.dump({"server": {"port": 4700}, "notes_dir": "notes", "app": {"apns": {"key_id": "PUT-KEY-ID", "team_id": "PUT-TEAM-ID", "bundle_id": "PUT-BUNDLE-ID"}}}, open(cj, "w"))
os.chmod(cj, 0o640)
saved = json.load(open(cj))


def run(*a):
    p = subprocess.run([sys.executable, os.path.join(SRC, "setup_app.py"), *a], env=dict(os.environ, JARVIS_CONFIG=cj, JARVIS_FAMILY=os.path.join(WORK, "none.json")),
                       capture_output=True, text=True, stdin=subprocess.DEVNULL)
    return p.returncode, p.stdout + p.stderr


check("before setup it says notifications are off", "off" in run("--show")[1])
check("without a terminal it asks nothing and changes nothing", run()[0] == 2 and json.load(open(cj)) == saved)
notkey = os.path.join(WORK, "AuthKey_NOTAKEY000.p8")
open(notkey, "w").write("-----BEGIN PRIVATE KEY-----\nAAAA\n-----END PRIVATE KEY-----\n")
rc, out = run("--key-file", notkey, "--key-id", "ABCDE12345", "--team-id", "TEAM123456", "--bundle-id", "com.example.jarvis")
check("a file that is not a real key is refused and nothing is written", rc == 2 and json.load(open(cj)) == saved, out)
rc, out = run("--key-file", KEY, "--team-id", "nope", "--bundle-id", "com.example.jarvis")
check("a wrong Team ID is refused and nothing is written", rc == 2 and "--team-id" in out and json.load(open(cj)) == saved, out)
rc, out = run("--key-file", KEY, "--team-id", "team123456", "--bundle-id", "com.example.jarvis")
now = json.load(open(cj))
check("good values are saved with a backup; the Key ID is read from the file's name; the file keeps its permissions",
      rc == 0 and now["app"]["apns"]["key_id"] == "ABCDE12345" and now["app"]["apns"]["team_id"] == "TEAM123456"
      and AP.private_number(now["app"]["apns"]["key"]) == D and AP.settings(now) and (os.stat(cj).st_mode & 0o777) == 0o640
      and any(f.startswith("config.backup-app-") for f in os.listdir(WORK)), out)
check("what it prints never includes the key", "BEGIN PRIVATE KEY" not in out and now["app"]["apns"]["key"].split("\n")[1] not in out + run("--show")[1])
check("--show says what is set", "ON for com.example.jarvis" in run("--show")[1])
check("the app is told the household's name for its assistant: Jarvis unless set",
      APP.assistant_name({}) == "Jarvis" and APP.assistant_name({"app": {"name": "  Friday  "}}) == "Friday"
      and APP.assistant_name({"app": {"name": "<script>alert(1)</script>"}}) == "Jarvis" and APP.assistant_name({"app": {"name": "x" * 40}}) == "Jarvis"
      and "name shown in the app: Jarvis" in run("--show")[1])
rc, out = run("--name", "Friday")
check("--name sets it, with a backup, and leaves the notification settings alone",
      rc == 0 and json.load(open(cj))["app"]["name"] == "Friday" and json.load(open(cj))["app"]["apns"] == now["app"]["apns"] and "name shown in the app: Friday" in out, out)
rc, out = run("--name", "<b>bad</b>")
check("a name that is not a plain name is refused and nothing changes", rc == 2 and json.load(open(cj))["app"]["name"] == "Friday", out)
rc, out = run("--name", "default")
check("--name default goes back to Jarvis", rc == 0 and "name" not in json.load(open(cj))["app"] and "name shown in the app: Jarvis" in out, out)
os.remove(KEY)
ANSWERS[:] = []
CALLS.clear()
check("with the key in config.json the downloaded .p8 is no longer needed",
      AP.send(now, {"token": TOKEN_A}, {"title": "t", "body": "b"}) == {"ok": True} and CALLS[-1][1]["authorization"].startswith("bearer ey"))
rc, out = run("--outside-token")
check("the away-from-home key: without a terminal it asks nothing and changes nothing", rc == 2 and "outside_token" not in json.load(open(cj))["app"], out)
rc, out = run("--token-id", CF_ID, "--token-secret", CF_SECRET[:-3])
check("a Client Secret cut short in the paste is refused and nothing is written", rc == 2 and "--token-secret" in out and "outside_token" not in json.load(open(cj))["app"], out)
rc, out = run("--token-id", CF_ID[:-7], "--token-secret", CF_SECRET)
check("... and so is a Client ID without its .access ending", rc == 2 and "--token-id" in out and "outside_token" not in json.load(open(cj))["app"], out)
rc, out = run("--token-id", CF_ID, "--token-secret", CF_SECRET)
kept = json.load(open(cj))
check("good values are saved beside the notification settings, which are left alone",
      rc == 0 and kept["app"]["outside_token"] == {"client_id": CF_ID, "client_secret": CF_SECRET} and kept["app"]["apns"] == now["app"]["apns"]
      and APP.outside_token(kept) and (os.stat(cj).st_mode & 0o777) == 0o640, out)
check("what it prints never includes the secret, and --show says it is set", CF_SECRET not in out + run("--show")[1] and "away-from-home key: SET" in run("--show")[1])
check("it says when the outside door itself is still closed", "outside door itself is closed" in out)
rc, out = run("--token-id", CF_ID, "--token-secret", NEW_SECRET)
check("the prompt saves a cfast_ secret exactly as pasted", rc == 0 and json.load(open(cj))["app"]["outside_token"]["client_secret"] == NEW_SECRET and NEW_SECRET not in out, out)
rc, out = run("--outside-token-off")
check("--outside-token-off takes it away again and leaves notifications on",
      rc == 0 and "outside_token" not in json.load(open(cj))["app"] and AP.settings(json.load(open(cj))) and "not set" in run("--show")[1], out)
rc, out = run("--off")
check("--off switches notifications off again", rc == 0 and AP.settings(json.load(open(cj))) is None and "off" in run("--show")[1], out)
sys.path.insert(0, os.path.join(SRC, "deploy"))
import family_setup as FS  # noqa: E402
mc = FS.member_config(dict(now, owner={"id": "sam"}), {"id": "riley", "name": "Riley", "role": "adult"}, 4702, "s", {}, {}, 4700)
check("in a family, each person's Jarvis is handed the same setting by the installer", mc.get("app") == now["app"])
sh = open(os.path.join(SRC, "deploy", "install.sh"), encoding="utf-8").read()
check("the installer has --app and runs the prompt", "--app) APP=1 ;;" in sh and 'setup_py setup_app.py --from-installer' in sh)
mc = FS.member_config({"owner": {"id": "sam"}, "app": {"outside_token": {"client_id": CF_ID, "client_secret": CF_SECRET}}},
                      {"id": "casey", "name": "Casey", "role": "child"}, 4703, "s", {}, {}, 4700)
check("in a family every person's Jarvis, a child's too, is handed the away-from-home key by the installer", APP.outside_token(mc) is not None)
check("the installer has --outside-token and runs its prompt before the family is set up",
      "--outside-token) OUTSIDE_TOKEN=1 ;;" in sh and "setup_py setup_app.py --outside-token --from-installer" in sh
      and sh.index("setup_app.py --outside-token") < sh.index("Building the index"))
pf = open(os.path.join(SRC, "preflight.py"), encoding="utf-8").read()
check("preflight has a line for the away-from-home key", "check_outside_token(cfg)" in pf)

# ---------------------------------------------------------------- 7. a real copy of the server (no brain answering)
import shutil  # noqa: E402
import urllib.error  # noqa: E402
import urllib.request  # noqa: E402

LIVE = os.path.join(WORK, "live")
os.makedirs(LIVE)
for f in os.listdir(SRC):
    p = os.path.join(SRC, f)
    if f.endswith(".py") or f in ("bays", "notes", "viewer", "agent", "VERSION"):
        (shutil.copytree(p, os.path.join(LIVE, f), ignore=shutil.ignore_patterns("__pycache__", "remembered"))
         if os.path.isdir(p) else shutil.copy(p, os.path.join(LIVE, f)))
lcfg = json.load(open(os.path.join(SRC, "deploy", "config.hub.json")))
lcfg["notes_dir"] = "notes"
lcfg.pop("database", None)
dead = free_port()
for b_ in lcfg["brains"].values():
    b_["base_url"] = f"http://127.0.0.1:{dead}/v1"          # nobody there: an answer has to say so, quickly
lcfg.setdefault("server", {})["public_name"] = "jarvis.example.lan"
json.dump(lcfg, open(os.path.join(LIVE, "config.json"), "w"))
subprocess.run([sys.executable, "build.py"], cwd=LIVE, capture_output=True, timeout=120)
LP = free_port()
errlog = open(os.path.join(WORK, "live.log"), "w")
proc = subprocess.Popen([sys.executable, "server.py"], cwd=LIVE, env=dict(os.environ, KG_PORT=str(LP), KG_HOST="127.0.0.1"),
                        stdout=errlog, stderr=errlog)
LB = f"http://127.0.0.1:{LP}"
for _ in range(80):
    try:
        urllib.request.urlopen(LB + "/api/relay", timeout=1); break
    except Exception:  # noqa: BLE001
        time.sleep(0.5)


def live(method, path, body=None, headers=None):
    rq = urllib.request.Request(LB + path, data=json.dumps(body).encode() if body is not None else None, method=method,
                                headers=dict({"Content-Type": "application/json"} if body is not None else {}, **(headers or {})))
    try:
        with urllib.request.urlopen(rq, timeout=120) as rr:
            return rr.status, rr.headers.get("Content-Type", ""), rr.read()
    except urllib.error.HTTPError as e:
        return e.code, e.headers.get("Content-Type", ""), e.read()


try:
    st, _, raw_ = live("GET", "/api/v1/hello?person=Sam")
    hello = json.loads(raw_) if st == 200 else {}
    check("the real server loads the app's API: hello gives the version and what it can do",
          st == 200 and hello.get("api") == 1 and hello.get("version") == open(os.path.join(SRC, "VERSION")).read().strip()
          and hello.get("auth") == "home network" and hello["features"]["push"]["apns"] is False, (st, raw_[:200]))
    st, _, raw_ = live("POST", "/api/v1/messages", {"person": "Sam", "client_id": "c-live-0001", "text": "hello there"})
    got = json.loads(raw_) if st == 200 else {}
    check("a message to a Jarvis whose brain is down still gets a stored answer that says so",
          st == 200 and got["user"]["seq"] == 1 and got["reply"]["seq"] == 2 and got["reply"]["parts"][0]["text"], (st, raw_[:300]))
    st, ctype, raw_ = live("POST", "/api/v1/messages", {"person": "Sam", "client_id": "c-live-0002", "text": "and again"}, {"Accept": "text/event-stream"})
    evs = [blk.split("\n")[0][7:] for blk in raw_.decode().strip().split("\n\n") if blk.startswith("event: ")]
    check("the same through the real server as events", st == 200 and ctype.startswith("text/event-stream") and evs[0] == "ack" and evs[-1] == "done", (st, evs))
    st, _, raw_ = live("GET", "/api/v1/messages?person=Sam&after=2")
    check("the conversation reads back from the real server", st == 200 and [m["seq"] for m in json.loads(raw_)["messages"]] == [3, 4], raw_[:200])
    st, _, _ = live("POST", "/api/v1/messages", {"person": "Sam", "text": "text Riley hello"}, {"Origin": "https://evil.example"})
    check("a web page on another site cannot post to the app's API (the same rule as /chat)", st == 403, st)
    st, _, raw_ = live("GET", "/api/integrations")
    integ = json.loads(raw_) if st == 200 else {}
    check("/api/integrations reports the app's side", integ.get("app", {}).get("api") == 1 and integ["app"]["push"] is False and "app_link" in integ.get("modules", []), integ.get("app"))
    st, _, raw_ = live("POST", "/api/v1/push/test", {"person": "Sam", "device_id": "dev-live-0001"})
    check("asking for a test notification before notifications are set up says so", st == 409 and "not set up" in json.loads(raw_)["error"], (st, raw_[:200]))
    check("the app's files in the live copy are private", stat.S_IMODE(os.stat(os.path.join(LIVE, "data", "app", "messages-sam.jsonl")).st_mode) == 0o600)
finally:
    proc.terminate()
    try:
        proc.wait(10)
    except subprocess.TimeoutExpired:
        proc.kill()
    errlog.close()

# ---------------------------------------------------------------- 7b. Android notifications through Google (1.20.0)
import fcm as FCM  # noqa: E402
import shutil as _sh  # noqa: E402
import subprocess as _sp  # noqa: E402
SA_KEY = """-----BEGIN PRIVATE KEY-----
MIIEvQIBADANBgkqhkiG9w0BAQEFAASCBKcwggSjAgEAAoIBAQCu2/9HzTkD4jI6
lEvNldszhVsQwHcPs3ted82bQZT6gs0A83C5zGyMHUrliUxdm8t7/5kgfJskXtSn
8+oVts4DBdvJFx8QabWsUUOr7bV9FUmWQutIteIFw9r4cMpVNJBCVRUwVGHUqCE3
2zYdGV89IE7F8vOc1et+KeCjwz4bINSBKdpAE+fWz5ch43KbUQdx/RGMdtv+s+0i
BewAubW+FawZt/dlrqAg0BtpJWJxne/V/G/OtDa5BaxO8fEPZoDi3+t8ngAvP/6v
C4ZkaOZ3nH8xGNNShnpM6Jf4E3iD+gK9ylBebGMG2LZn+wsfHXpH5Y5vjDB2PQL6
Ug9+7g0FAgMBAAECggEAB1Ul6iCmwq0uXor/98XQPKObu0La609jPcWn21ofcXbh
Omg7AquaJLEIxkHg8C77lD5WcUiQZ/DLGaTunMz+7B0Hh7H+xT0tl2WMAS51dSKa
pKC3RaQM76F0MgVm0rZi00lGm3F6bcTEKde5N/SrrABKFV54DUxiNPb0GuHx3YjL
5GEx2JJkwQYwYWftGJr90fIcLkqj0PK3DjK37yNaA4MB/A0gESFcwBmwX0FSZPtH
rCjPZZnOmWtD1xkq0IQkxodaPd4oOHBnPhJd+I9Mj5kSY/E4B7Rf23UwMzhYDR6Y
sN6NtPjneRtLZQgNxLMNGHcK7R/O7ZHzkfOUOsomkQKBgQDeN0Czmr1u5cK+hLpE
2Xpn5Ous7De3WWXnREWhGNUANEZmVUMJd98bM30jXveIOY9SuhwBXLbhqRakM+VU
D9rBy+d2LSHQgZjP/N7C+iVt2BqKnWnZv2qYNsFW6qQkxGnhU0OqyLG9L73op7d+
4zPlbzgwkxE5ZLX2nAUxrzcD9QKBgQDJcZuhBTatiFTWOs/wz4vsecThtmjpNSwd
rJbCMrCN3nsueW/1SYv/GNS01ky3v5j/S3phUcOPfjCJ5l9E1nh14YOBm+ycPGTp
lLS2Sai8y5oVFcHu/GabbKmOeASTNdOisD/Ydzw/g4YowG6COFfMFTw4+0SVdVlk
Q70SgANK0QKBgGXvNJfvALzRWs8odYXFuXfVNCMDzN8nfC5lTAeFK5hHYo/oxrKe
MVL6AIpsMuJjfRJ22wfo7t9/QCqcv7Ma/r9teMTmGR/bgyzNk6YfN3I28p3pbbf8
LbqbS39CbX+MNgGtv1mlbJsbPmNuJCdps9Gofj8SB5GrWClDEsLi3DrNAoGBALnK
04w+f8CrlfuEgNcMxXQUlzbKg5Zb2VWBIgb4s4gVo60oic9Exx8/qqcjY9yxlQ4Z
ckUiIWlOLLxzQnj+ClpG5YB77E3pEfWxlr7tzvhaHMHHsHeYSZaeMQBax3Vy1sAd
KLWgu2ulBe6+FO57wtZS25l+fjIO6qSkKVVPxjmRAoGAcaNYnkGd0XNvo1LKw3Ii
/uu+4t25Z0bM2vRybkNHkMF8ueAqeyUzIA3hmf6VWW92/oDf5ra1vE1+p2f2Wd12
GR98jJBOG5gXfqM8pv9RobhQQRvAhVZjFvNlU/RvpUZ+Z2mBZ8Q0xQv2WtIy6/uC
8LGFvc0LCF29/LbExaC6FbE=
-----END PRIVATE KEY-----"""
SA = {"type": "service_account", "project_id": "hearth-test-1", "private_key_id": "kid1", "private_key": SA_KEY,
      "client_email": "push@hearth-test-1.iam.gserviceaccount.com", "token_uri": "https://oauth2.googleapis.com/token"}
FCFG = {"app": {"fcm": {"project_id": "hearth-test-1", "service_account": SA}}}
k = FCM.rsa_key(SA_KEY)
sig = FCM.sign_rs256(k, b"hearth")
check("RS256 by hand: the signature verifies with the public half", FCM.verify_rs256(k, b"hearth", sig) and not FCM.verify_rs256(k, b"hearth!", sig))
if _sh.which("openssl"):
    kf = os.path.join(WORK, "sa.pem"); open(kf, "w").write(SA_KEY + "\n")
    ref = _sp.run(["openssl", "dgst", "-sha256", "-sign", kf], input=b"hearth", capture_output=True).stdout
    check("... and is byte for byte what openssl makes", ref == sig)
check("Android push is off without the block, with placeholders, and with a key that is not a key",
      FCM.settings({}) is None and FCM.problems({}) == []
      and FCM.settings({"app": {"fcm": {"service_account_file": "PUT-PATH"}}}) is None
      and FCM.problems({"app": {"fcm": {"service_account_file": "PUT-PATH"}}}) == []
      and FCM.settings({"app": {"fcm": {"service_account": dict(SA, private_key="nope")}}}) is None
      and FCM.problems({"app": {"fcm": {"service_account": dict(SA, private_key="nope")}}}) != [])
check("the settings are read when complete", FCM.settings(FCFG)["project_id"] == "hearth-test-1" and FCM.problems(FCFG) == [])
G_CALLS, G_ANSWERS = [], []
FCM.TRANSPORT = lambda url, headers, body, reason: (G_CALLS.append((url, headers, body, reason)),
                                                    G_ANSWERS.pop(0) if G_ANSWERS else (200, '{"name":"projects/x/messages/1"}'))[1]
FCM.forget_tokens()
G_ANSWERS[:] = [(200, '{"access_token":"ya29.test","expires_in":3599}')]
GT = "fGcM" + "x" * 140 + ":APA91b" + "Yz" * 10
out = FCM.send(FCFG, {"token": GT}, {"title": "Reminder", "body": "Dinner is at seven, sir."},
               data={"jarvis": {"v": 1, "message": "m7"}}, category="JARVIS_CONFIRM", thread="jarvis")
tok_url, tok_hdr, tok_body, _ = G_CALLS[0]
send_url, send_hdr, send_body, send_reason = G_CALLS[1]
import urllib.parse as _up  # noqa: E402
jwt = _up.parse_qs(tok_body)["assertion"][0].split(".")
claims = json.loads(base64.urlsafe_b64decode(jwt[1] + "=="))
check("sign-in: a JWT for the service account, signed RS256, asking only for the messaging scope",
      tok_url == "https://oauth2.googleapis.com/token" and claims["iss"] == SA["client_email"]
      and claims["scope"] == "https://www.googleapis.com/auth/firebase.messaging" and claims["exp"] - claims["iat"] == 3600
      and FCM.verify_rs256(k, (jwt[0] + "." + jwt[1]).encode(), base64.urlsafe_b64decode(jwt[2] + "==")), claims)
msg = json.loads(send_body)["message"]
check("the notification goes to the project's send address with the access token",
      out == {"ok": True} and send_url == "https://fcm.googleapis.com/v1/projects/hearth-test-1/messages:send"
      and send_hdr["authorization"] == "Bearer ya29.test" and send_reason.startswith("cloud"), (out, send_url))
check("it carries the words, the app's channel, and the message it belongs to (data values as strings)",
      msg["token"] == GT and msg["notification"] == {"title": "Reminder", "body": "Dinner is at seven, sir."}
      and msg["android"]["notification"]["channel_id"] == "hearth" and json.loads(msg["data"]["jarvis"])["message"] == "m7"
      and msg["data"]["category"] == "JARVIS_CONFIRM", msg)
FCM.send(FCFG, {"token": GT}, {"title": "a", "body": "b"})
check("the access token is kept: the next one is a single call", len(G_CALLS) == 3)
G_ANSWERS[:] = [(401, '{"error":{"status":"UNAUTHENTICATED"}}'), (200, '{"access_token":"ya29.new"}'), (200, "{}")]
check("an access token Google turned down is fetched again, once", FCM.send(FCFG, {"token": GT}, {"title": "a", "body": "b"}) == {"ok": True}
      and G_CALLS[-1][1]["authorization"] == "Bearer ya29.new")
G_ANSWERS[:] = [(404, '{"error":{"status":"NOT_FOUND","details":[{"@type":"type.googleapis.com/google.firebase.fcm.v1.FcmError","errorCode":"UNREGISTERED"}]}}')]
r = FCM.send(FCFG, {"token": GT}, {"title": "a", "body": "b"})
check("a phone Google no longer knows is gone", r["ok"] is False and r["gone"] is True and r["reason"] == "UNREGISTERED", r)
G_ANSWERS[:] = [(503, '{"error":{"status":"UNAVAILABLE"}}')]
check("Google being unavailable forgets nobody", FCM.send(FCFG, {"token": GT}, {"title": "a", "body": "b"})["gone"] is False)
big = FCM.send(FCFG, {"token": GT}, {"title": "t", "body": "word " * 2000})
check("a long notification is shortened to fit Google's 4 KB", big == {"ok": True} and len(G_CALLS[-1][2].encode()) <= 4096
      and json.loads(G_CALLS[-1][2])["message"]["notification"]["body"].endswith("…"))
try:
    APP.register_device("Sam", {"device_id": "dev-sam-andr1", "platform": "android", "token": "abc", "name": "Pixel"})
    bad = False
except APP.BadMessage:
    bad = True
check("an Android phone with something that is not a registration token is turned away", bad)
da = APP.register_device("Sam", {"device_id": "dev-sam-andr1", "platform": "android", "token": GT, "name": "Sam's Pixel"})
check("an Android phone registers, and its token is kept exactly as sent (Google's are case-sensitive)",
      da["platform"] == "android" and da["token"] == GT)
FULL = dict(CFG, app=dict(CFG["app"], fcm=FCFG["app"]["fcm"]))
ap_before = len(CALLS)
G_ANSWERS[:] = [(200, "{}")]
before = len(G_CALLS)
n = APP.push(FULL, "Sam", "Both phones, sir.", only="dev-sam-andr1")
check("push() sends an Android phone's notification through Google, not Apple",
      n == 1 and len(G_CALLS) == before + 1 and len(CALLS) == ap_before)
check("push is ready for someone with only an Android phone once Google is set, and not before",
      APP.push_ready({"app": {"fcm": FCFG["app"]["fcm"]}}, "Sam") and not APP.push_ready({}, "Sam"))
check("hello's features say whether Android notifications are on", APP.features(FULL)["push"]["fcm"] is True
      and APP.features(CFG)["push"]["fcm"] is False)
G_ANSWERS[:] = [(404, '{"error":{"details":[{"errorCode":"UNREGISTERED"}]}}')]
APP.push(FULL, "Sam", "gone?", only="dev-sam-andr1")
check("an Android phone Google no longer knows is forgotten", all(d["device_id"] != "dev-sam-andr1" for d in APP.devices("Sam")))

# ---------------------------------------------------------------- 7c. through a Hearth push relay (1.21.0)
import pushrelay as PR  # noqa: E402
RTOK = "hrl_" + "A" * 43
RCFG = {"app": {"push_relay": {"url": "https://push.example.com/", "token": RTOK}}}
check("the relay is off without the block, with placeholders, and with a wrong address or token",
      PR.settings({}) is None and PR.problems({}) == []
      and PR.settings({"app": {"push_relay": {"url": "PUT-URL", "token": "PUT-TOKEN"}}}) is None
      and PR.problems({"app": {"push_relay": {"url": "PUT-URL", "token": "PUT-TOKEN"}}}) == []
      and PR.settings({"app": {"push_relay": {"url": "http://push.example.com", "token": RTOK}}}) is None
      and len(PR.problems({"app": {"push_relay": {"url": "https://push.example.com/x?y", "token": "nope"}}})) == 2)
check("the settings are read when complete (address tidied)", PR.settings(RCFG) == {"url": "https://push.example.com", "token": RTOK})
R_CALLS, R_ANSWERS = [], []
PR.TRANSPORT = lambda url, headers, body: (R_CALLS.append((url, headers, body)), R_ANSWERS.pop(0) if R_ANSWERS else (200, '{"ok": true}'))[1]
out = PR.send(RCFG, {"platform": "ios", "token": "c3" * 32, "environment": "sandbox"},
              {"title": "Reminder", "body": "Call Dana at 5, sir."}, data={"jarvis": {"v": 1, "message": "m9", "seq": 9}})
url, hdr, body = R_CALLS[-1]
sent = json.loads(body)
check("a notification goes to the relay with this hub's token: which phone, which message, what kind",
      out == {"ok": True} and url == "https://push.example.com/v1/push" and hdr["authorization"] == "Bearer " + RTOK
      and sent == {"app": "hearth", "platform": "ios", "token": "c3" * 32, "environment": "sandbox", "kind": "reminder",
                   "message": "m9", "seq": 9}, sent)
check("... and never the words or the title", "Dana" not in body and "Reminder" not in body)
check("the kind follows what it is: a question, a timer, anything else a message",
      PR.kind_of("Jarvis", "JARVIS_CONFIRM") == "question" and PR.kind_of("Timer", None) == "timer" and PR.kind_of("Jarvis", None) == "message")
R_ANSWERS[:] = [(401, '{"ok": false}')]
r = PR.send(RCFG, {"platform": "ios", "token": "c3" * 32}, {"title": "a", "body": "b"})
check("a token the relay doesn't know is said plainly, and forgets no phone", r["ok"] is False and r["gone"] is False and "token" in r["reason"], r)
R_ANSWERS[:] = [(403, '<html>Cloudflare</html>')]
r = PR.send(RCFG, {"platform": "ios", "token": "c3" * 32}, {"title": "a", "body": "b"})
check("a 403 from a firewall in front of the relay is told apart from the relay's own answers", r["status"] == 403 and "in front of the relay" in r["reason"], r)
seen = {}
_old_urlopen = PR.languard.open_cloud
def _fake_open(req, timeout, reason=""):
    seen.update({k.lower(): v for k, v in req.header_items()})
    raise OSError("stop here")
PR.languard.open_cloud = _fake_open
try:
    PR._post("https://push.example.com/v1/push", {"authorization": "Bearer x"}, "{}")
except OSError:
    pass
PR.languard.open_cloud = _old_urlopen
check("the hub names itself (Cloudflare refuses Python's default agent with a 403)",
      seen.get("user-agent", "").startswith("Hearth-hub/") and seen.get("authorization") == "Bearer x", seen)
R_ANSWERS[:] = [(429, '{"ok": false}')]
check("the relay's limit is said plainly", "limit" in PR.send(RCFG, {"platform": "ios", "token": "c3" * 32}, {"title": "a", "body": "b"})["reason"])
R_ANSWERS[:] = [(200, '{"ok": false, "gone": true, "reason": "Unregistered"}')]
check("a phone Apple or Google no longer knows comes back as gone", PR.send(RCFG, {"platform": "ios", "token": "c3" * 32}, {"title": "a", "body": "b"})["gone"] is True)
# ---- 2.1.0: keys
KEY = "HEARTH-ABCDE-12345-FGHJK-67890"
check("a key may be typed small, with spaces or without its dashes; anything else is no key",
      PR.tidy_key(" hearth abcde12345 fghjk-67890 ") == KEY and PR.tidy_key("HEARTH-ABC") is None and PR.tidy_key(None) is None and PR.tidy_key(KEY + "1") is None)
_now = time.time()
R_ANSWERS[:] = [(200, json.dumps({"ok": True, "active": True, "plan": "key-90", "until": int(_now + 90 * 86400)}))]
ans, why = PR.redeem("https://push.example.com", RTOK, KEY.lower())
check("a key goes to the relay with the hub's own token and nothing about the household",
      ans and why is None and R_CALLS[-1][0] == "https://push.example.com/v1/redeem" and json.loads(R_CALLS[-1][2]) == {"key": KEY}
      and R_CALLS[-1][1]["authorization"] == "Bearer " + RTOK, (ans, why))
n = len(R_CALLS)
check("until when is remembered, not asked again each time", PR.standing(RCFG)["plan"] == "key-90" and len(R_CALLS) == n and PR.standing({}) is None)
R_ANSWERS[:] = [(409, '{"ok": false, "reason": "this key was already used by another household"}')]
check("why a key is refused comes back in the relay's words", PR.redeem("https://push.example.com", RTOK, KEY) == (None, "this key was already used by another household"))
R_ANSWERS[:] = [(404, '{"ok": false, "reason": "not here"}')]
check("an older relay is told apart from a wrong key", "doesn't take keys" in PR.redeem("https://push.example.com", RTOK, KEY)[1])
R_ANSWERS[:] = [(402, '{"ok": false, "reason": "x"}'), (200, json.dumps({"ok": True, "active": False, "plan": "key-90", "until": int(_now - 86400)}))]
r = PR.send(RCFG, {"platform": "ios", "token": "c3" * 32}, {"title": "a", "body": "b"})
check("past the end: said plainly, no phone forgotten, and the hub asks since when", "over" in r["reason"] and r["gone"] is False and PR.standing(RCFG)["active"] is False, r)
W = lambda **k: PR.words(dict({"active": True, "plan": "key-30", "until": _now + 40 * 86400}, **k), _now)   # noqa: E731
check("in words: on, about to end, ended, no end; a paid one renews by itself and is no warning",
      [W()[0], W(until=_now + 5 * 86400)[0], W(until=_now - 5)[0], W(until=None)[0], W(until=_now + 5 * 86400, plan="paid")[0]] == ["ok", "warn", "warn", "ok", "ok"])
PR._STANDING.update(token=None, at=0.0, **{"is": None})
import setup_app as SA  # noqa: E402
_cf = os.path.join(tempfile.mkdtemp(prefix="relay-key-"), "config.json")
json.dump({"a": 1}, open(_cf, "w")); _was, SA.CONFIG = SA.CONFIG, _cf


def key_cli(*a, answer=None):
    R_ANSWERS[:] = [answer or (200, '{"ok": true, "active": true, "plan": "key-30", "until": %d}' % int(_now + 30 * 86400))]
    o = io.StringIO()
    with contextlib.redirect_stdout(o):
        rc = SA.main(["--relay-key", *a])
    return rc, o.getvalue(), json.load(open(_cf)).get("app") or {}


rc, o, app = key_cli(KEY, answer=(0, ""))
check("no answer: not saved as set, but the token made for it is kept for the next try", rc == 2 and "push_relay" not in app and PR.settings({"app": {"push_relay": app["push_relay_waiting"]}}), (rc, o, app))
tok = app["push_relay_waiting"]["token"]
rc, o, app = key_cli(KEY, "--from-installer")
check("the next try sends the same token; then the relay is set, and 3 says everyone needs it",
      rc == 3 and app == {"push_relay": {"url": PR.DEFAULT_URL, "token": tok}} and R_CALLS[-1][1]["authorization"] == "Bearer " + tok and tok not in o and KEY not in o, (rc, o, app))
rc, o, app2 = key_cli(KEY, "--from-installer")
check("a later key gives the same token more time: nothing to hand out", rc == 0 and app2 == app, (rc, o))
check("something that is no key goes nowhere", (lambda n: key_cli("hello")[0] == 2 and len(R_CALLS) == n)(len(R_CALLS)))
SA.CONFIG = _was
PR._STANDING.update(token=None, at=0.0, **{"is": None})
R_ANSWERS[:] = []
APP.register_device("Sam", {"device_id": "dev-sam-rel01", "platform": "android", "token": GT, "name": "Sam's Pixel"})
before_r, before_g = len(R_CALLS), len(G_CALLS)
RELAY_ONLY = {"app": {"push_relay": RCFG["app"]["push_relay"]}}
check("with only the relay set, an Android phone is reached through it",
      APP.push(RELAY_ONLY, "Sam", "Through the relay, sir.", only="dev-sam-rel01") == 1 and len(R_CALLS) == before_r + 1 and len(G_CALLS) == before_g)
BOTH = {"app": {"push_relay": RCFG["app"]["push_relay"], "fcm": FCFG["app"]["fcm"]}}
G_ANSWERS[:] = [(200, "{}")]
before_r = len(R_CALLS)
check("this hub's own Google key still wins over the relay for Android phones",
      APP.push(BOTH, "Sam", "Direct, sir.", only="dev-sam-rel01") == 1 and len(R_CALLS) == before_r)
check("push is ready with only the relay, and hello says so",
      APP.push_ready(RELAY_ONLY, "Sam") and APP.features(RELAY_ONLY)["push"]["relay"] is True and APP.features(CFG)["push"]["relay"] is False)
R_ANSWERS[:] = [(200, '{"ok": false, "gone": true, "reason": "UNREGISTERED"}')]
APP.push(RELAY_ONLY, "Sam", "gone?", only="dev-sam-rel01")
check("a phone the relay reports gone is forgotten", all(d["device_id"] != "dev-sam-rel01" for d in APP.devices("Sam")))

# ---------------------------------------------------------------- 8. the release's small print
src = open(os.path.join(SRC, "server.py"), encoding="utf-8").read()
check("the server loads app_link after notify_link (it takes over the 'notify' reminders)",
      '"app_link"' in src and src.index('"notify_link"') < src.index('"app_link"'))
doc = open(os.path.join(SRC, "deploy", "sections", "APP.md"), encoding="utf-8").read()
check("the setup page covers the API, the sign-in, notifications and reaching Jarvis from outside",
      all(w in doc for w in ("/api/v1/messages", "Authorization: Bearer", "app.apns", "AuthKey_", "service token", "client_id", "/api/v1/speech",
                              "/api/v1/outside-token", "--outside-token", "app.outside_token", "app.fcm", "--fcm-file", "features.ai", "app.ai", "app.push_relay", "--relay")))
audit = open(os.path.join(SRC, "deploy", "NETWORK-AUDIT.md"), encoding="utf-8").read()
check("the network audit lists Apple's push service and how it is logged", "api.push.apple.com" in audit and "apns.py" in audit)
check("... and Google's (Android, 1.20.0)", "fcm.googleapis.com" in audit and "oauth2.googleapis.com" in audit and "fcm.py" in audit)
check("... and the push relay (1.21.0)", "pushrelay.py" in audit and "push_relay" in audit)
hub = json.load(open(os.path.join(SRC, "deploy", "config.hub.json")))
check("the shipped config has the app block switched off (placeholders)", AP.settings(hub) is None and AP.problems(hub) == [] and "apns" in hub.get("app", {}))
ver = open(os.path.join(SRC, "VERSION")).read().strip()
log = open(os.path.join(SRC, "CHANGELOG.md"), encoding="utf-8").read()
check("the app's releases are in the changelog, and VERSION is its newest entry",
      all(f"## {v}" in log for v in ("1.4.0", "1.5.0", "1.8.0", "1.12.0", "1.12.1")) and log[log.index("\n## "):].startswith(f"\n## {ver} "), ver)

door.shutdown(); jarvis.shutdown()
print(f"\n{sum(RESULTS)} of {len(RESULTS)} checks passed")
sys.exit(0 if all(RESULTS) else 1)
