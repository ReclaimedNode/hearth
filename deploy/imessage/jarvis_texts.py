#!/usr/bin/env python3
"""JARVIS TEXTS: the little helper on the Mac that sends iMessages for Jarvis (the Mac signed in as Jarvis).

Jarvis on the hub VM asks; this sends through the Messages app, which is signed in with Jarvis's own Apple ID.
  * Listens on the home network only and answers only the hub's address (config "allow") with the shared token.
  * Sends exactly what Jarvis asks (Jarvis already asked its person first: "send" tools always confirm).
  * Replies: hands the hub only messages TO Jarvis FROM the numbers the hub asks about (its own family member), from the
    last 10 minutes; never stores them; the log keeps who/when only, never the words. (Reading Messages' database needs
    Full Disk Access for this helper's python3: install-mac.sh says how. Without it, sending still works.)
Standard library only. Installed as a LaunchAgent by install-mac.sh (it must run in the logged-in user's session,
because Messages does).

  GET  /health            -> {"ok": true, "service": "iMessage", "account": "<Jarvis's address>"}   (token)
  POST /send {to, text[, mark_read]} -> {"ok": true} | {"ok": false, "error": "..."}               (token)
       (mark_read: after replying, show that conversation in Messages, which marks it read; with "Send Read
        Receipts" on in Messages' iMessage settings, the person sees "Read")
  POST /inbox {after, from: [numbers]} -> {"ok": true, "next": <row>, "messages": [{id, from, text}]}  (token)
       (after null: just the current position, so nothing old is replayed)
Config: ~/Library/Application Support/JarvisTexts/config.json {"token": "...", "allow": ["192.168.1.202"], "port": 4790}
"""
import hmac
import json
import os
import re
import sqlite3
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HOME = os.path.expanduser("~/Library/Application Support/JarvisTexts")
CFG_PATH = os.environ.get("JARVIS_TEXTS_CONFIG") or os.path.join(HOME, "config.json")
LOG = os.path.join(os.path.expanduser("~"), "Library", "Logs", "JarvisTexts.log")
MAX_TEXT = 2000
CHAT_DB = os.environ.get("JARVIS_TEXTS_CHATDB") or os.path.expanduser("~/Library/Messages/chat.db")
APPLE_EPOCH = 978307200                           # Messages counts time from 2001-01-01
SEND_LOCK = threading.Lock()
RECENT = []                                       # send times: at most 30 a minute, whatever asks

SEND_SCRIPT = """on run argv
    set theTo to item 1 of argv
    set theText to item 2 of argv
    tell application "Messages"
        set svc to 1st account whose service type = iMessage
        try
            set p to participant theTo of svc
        on error
            set p to buddy theTo of svc
        end try
        send theText to p
    end tell
    return "sent"
end run"""

ACCOUNT_SCRIPT = """tell application "Messages"
    set svc to 1st account whose service type = iMessage
    return (description of svc) & "|" & (enabled of svc as text)
end tell"""


def load_cfg():
    with open(CFG_PATH, encoding="utf-8") as f:
        return json.load(f)


def log(line):
    try:
        os.makedirs(os.path.dirname(LOG), exist_ok=True)
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + line + "\n")
    except OSError:
        pass


def recipient(to):
    """+1 numbers (US/Canada) or an Apple ID email. Anything else is refused."""
    t = str(to or "").strip()
    if re.fullmatch(r"[^@\s]{1,64}@[A-Za-z0-9.-]{1,190}\.[A-Za-z]{2,24}", t):
        return t.lower()
    d = re.sub(r"\D", "", t)
    if len(d) == 10:
        d = "1" + d
    if len(d) == 11 and d.startswith("1") and not re.match(r"^1(?:911|900|976)", d):
        return "+" + d
    return None


def osa(script, *args, timeout=30):
    r = subprocess.run([os.environ.get("JARVIS_TEXTS_OSASCRIPT") or "/usr/bin/osascript", "-e", script, *args], capture_output=True, text=True, timeout=timeout)
    if r.returncode != 0:
        err = (r.stderr or r.stdout).strip()
        if "-1743" in err or "Not authorized" in err:
            err = "this Mac hasn't allowed Jarvis Texts to control Messages yet (System Settings > Privacy & Security > Automation)"
        raise RuntimeError(err[:300] or "Messages didn't answer")
    return r.stdout.strip()


def body_text(b):
    """The words inside a newer macOS message's attributedBody (an NSAttributedString typedstream)."""
    i = (b or b"").find(b"NSString")
    j = b.find(b"+", i) if i >= 0 else -1
    if j < 0 or j + 2 > len(b):
        return ""
    n, k = b[j + 1], j + 2
    if n in (0x81, 0x82):
        w = n - 0x7F
        n, k = int.from_bytes(b[k:k + w], "little"), k + w
    return b[k:k + n].decode("utf-8", "replace")


def inbox(after, senders, max_age=600):
    """New messages to Jarvis from the given senders since row `after` (only the last max_age seconds)."""
    c = sqlite3.connect(f"file:{CHAT_DB}?mode=ro", uri=True, timeout=5)
    try:
        top = c.execute("select coalesce(max(ROWID), 0) from message").fetchone()[0]
        if after is None or not 0 <= int(after) <= top:
            return top, []
        out, last, oldest = [], int(after), (time.time() - APPLE_EPOCH - max_age) * 1e9
        for rid, frm, text, body, date, room, assoc in c.execute(
                "select m.ROWID, h.id, m.text, m.attributedBody, m.date, m.cache_roomnames, m.associated_message_type "
                "from message m join handle h on h.ROWID = m.handle_id "
                "where m.ROWID > ? and m.is_from_me = 0 order by m.ROWID limit 50", (last,)):
            last = rid
            who, d = recipient(frm), date or 0
            words = (text or body_text(body)).replace("\ufffc", "").strip()
            direct = not room and not assoc            # one-to-one texts only: never a group chat, never a tapback ("Loved …")
            if direct and who in senders and words and (d if d > 1e12 else d * 1e9) >= oldest:
                out.append({"id": rid, "from": who, "text": words[:MAX_TEXT]})
        return last, out
    finally:
        c.close()


def show_conversation(to):
    """Open the conversation with `to` in Messages: shown on screen, it counts as read. Best effort, never fails a send."""
    try:
        subprocess.run([os.environ.get("JARVIS_TEXTS_OPEN") or "/usr/bin/open", "imessage:" + to],
                       capture_output=True, timeout=10)
    except Exception as e:  # noqa: BLE001
        log(f"mark read for {to} failed: {str(e)[:80]}")


class Handler(BaseHTTPRequestHandler):
    server_version = "JarvisTexts/1.1"

    def log_message(self, fmt, *args):
        pass

    def reply(self, code, obj):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def allowed(self):
        cfg = self.server.cfg
        if self.client_address[0] not in set(cfg.get("allow") or []):
            log(f"refused {self.client_address[0]}: not the hub")
            self.reply(403, {"ok": False, "error": "not allowed from this address"})
            return False
        want = str(cfg.get("token") or "")
        got = str(self.headers.get("Authorization") or "")
        if len(want) < 24 or not hmac.compare_digest(got.encode(), f"Bearer {want}".encode()):
            log(f"refused {self.client_address[0]}: wrong token")
            self.reply(403, {"ok": False, "error": "wrong token"})
            return False
        return True

    def do_GET(self):
        if self.path != "/health" or not self.allowed():
            return None if self.path == "/health" else self.reply(404, {"ok": False})
        try:
            desc, enabled = (osa(ACCOUNT_SCRIPT, timeout=15).split("|") + ["", ""])[:2]
            return self.reply(200, {"ok": enabled.strip() == "true", "service": "iMessage", "account": desc.strip(),
                                    "error": None if enabled.strip() == "true" else "iMessage is switched off in Messages"})
        except Exception as e:  # noqa: BLE001
            return self.reply(200, {"ok": False, "service": "iMessage", "error": str(e)[:300]})

    def do_POST(self):
        if self.path not in ("/send", "/inbox"):
            return self.reply(404, {"ok": False})
        if not self.allowed():
            return None
        n = int(self.headers.get("Content-Length") or 0)
        try:
            d = json.loads(self.rfile.read(n) if 0 < n <= 16384 else b"{}")
        except ValueError:
            return self.reply(400, {"ok": False, "error": "send JSON"})
        if self.path == "/inbox":
            senders = {recipient(x) for x in (d.get("from") or [])[:8]} - {None}
            try:
                nxt, msgs = inbox(d.get("after"), senders)
            except sqlite3.Error as e:
                why = (f"there is no Messages database at {CHAT_DB}: open Messages (if it still isn't there, restart the Mac)"
                       if not os.path.exists(CHAT_DB) else
                       "this Mac hasn't given Jarvis Texts Full Disk Access, so it can't see replies")
                return self.reply(200, {"ok": False, "error": f"{why} ({str(e)[:80]})"})
            if msgs:
                log(f"inbox: {len(msgs)} for the hub from {', '.join(sorted({m['from'] for m in msgs}))}")
            return self.reply(200, {"ok": True, "next": nxt, "messages": msgs})
        to, text = recipient(d.get("to")), str(d.get("text") or "").strip()
        if not to:
            return self.reply(400, {"ok": False, "error": "that isn't a phone number or Apple ID I can text"})
        if not text or len(text) > MAX_TEXT:
            return self.reply(400, {"ok": False, "error": f"a text is 1 to {MAX_TEXT} characters"})
        now = time.time()
        with SEND_LOCK:
            RECENT[:] = [t for t in RECENT if now - t < 60]
            if len(RECENT) >= 30:
                return self.reply(429, {"ok": False, "error": "too many texts in a minute"})
            RECENT.append(now)
            try:
                osa(SEND_SCRIPT, to, text)
            except Exception as e:  # noqa: BLE001
                log(f"failed to {to}: {str(e)[:120]}")
                return self.reply(502, {"ok": False, "error": str(e)[:300]})
        log(f"sent to {to} ({len(text)} characters)")
        if d.get("mark_read"):
            show_conversation(to)
        return self.reply(200, {"ok": True, "to": to})


def main():
    cfg = load_cfg()
    srv = ThreadingHTTPServer((cfg.get("bind") or "0.0.0.0", int(cfg.get("port") or 4790)), Handler)
    srv.daemon_threads = True
    srv.cfg = cfg
    log(f"listening on port {cfg.get('port') or 4790}, answering {', '.join(cfg.get('allow') or [])}")
    srv.serve_forever()


if __name__ == "__main__":
    sys.exit(main())
