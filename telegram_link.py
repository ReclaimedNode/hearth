#!/usr/bin/env python3
"""TELEGRAM: write or speak to the assistant from anywhere, through a private bot. Written for this project.

The hub asks Telegram for news (a "long poll") and nothing on the internet can reach the hub: no open port, no tunnel.
Without a token in config.json ("telegram": {"bot_token": ...}, made with @BotFather) this module does nothing at all.

  WHO MAY TALK    Anybody can find a bot, so only chats that were paired get an answer from the brain. To pair, ask for the
                  "pocket code" at home and send the six digits to the bot. The code comes from `secrets`, lasts ten minutes,
                  has to be the whole message, works once, and is void after five wrong tries. Strangers get one fixed line, and
                  their voice notes are neither fetched nor listened to.
  WHAT COMES IN   Text, or a voice note (written out by the household's own ears), goes to the brain like anything said at home.
                  Longer thoughts are also offered to the filing clerk (assist_link), which answers when it kept something.
  WHAT GOES OUT   The answer, as text or, after "voice on", as a voice note. When voice fails there is always text.
                  By itself: urgent cards, and cards about phone calls while nobody has the page open.
  WHAT IS KEPT    data/jarvis-pocket.json, readable by this user only: paired chats and their names, who wants voice, the last
                  message seen and the last hundred cards sent. Messages are not kept here.

  GET /api/pocket   {"configured", "paired", "who", "code"}: a fresh code each time while no phone is paired, else ""
"""
import hmac
import json
import os
import re
import secrets
import threading
import time
import urllib.parse
import urllib.request

import languard

HOST = "https://api.telegram.org"
WAIT_FOR_NEWS = 50                      # seconds Telegram may hold the line open before it says "nothing new"
REST = 5                                # seconds before asking again when Telegram could not be reached
CARDS_EVERY = 20                        # seconds between two looks at the cards
PAGE_IS_OPEN = 90                       # the page asked for cards this recently (seconds): somebody is there to see them
LONGEST = 3800                          # letters in one message; Telegram refuses more than 4096
CAPTION = 1000                          # letters under a voice note; Telegram refuses more than 1024
CARDS_KEPT = 100

SAY = {
    "stranger": "This assistant only talks to the people it belongs to. If you are one of them, ask at home for the pocket code and send me "
                "the six digits.",
    "paired": "This phone is paired now. Write to me as you would talk to me at home: questions, reminders, things to remember.",
    "help": "Ask me anything, or tell me to do something, just as at home. \"Remind me to ...\" sets a reminder and \"remember that ...\" keeps "
            "a note. You can send a voice note too. Say \"voice on\" to hear my answers and \"voice off\" to read them. Urgent things and "
            "the results of phone calls reach you here by themselves.",
    "unheard": "I couldn't make out that voice note. Could you say it again, or write it?",
    "voice": "From now on I'll answer with my voice.",
    "text": "From now on I'll answer in writing.",
    "empty": "I have no answer to that, which shouldn't happen. Please ask me once more.",
    "no brain": "I couldn't think that through ({why}). Please try again in a moment.",
    "broken": "Something went wrong here while I was answering ({why}).",
}
# "voice on", "voice replies off", "voice notes mode on" ...: every way of saying it, written out once instead of a pattern
_VOICE = {f"voice{what}{mode} {to}": to == "on" for what in ("", " replies", " notes") for mode in ("", " mode") for to in ("on", "off")}
_VOICE.update(dict.fromkeys(("reply in voice", "speak to me"), True))
_VOICE.update(dict.fromkeys(("text only", "text mode", "stop voice", "stop the voice", "stop voice notes", "stop the voice notes"), False))


def wants_voice(text):
    """True for "voice on" and its like, False for "voice off", None for everything else."""
    return _VOICE.get(re.sub(r"[.!]?$", "", text.strip()).lower())


def in_pieces(text, most=LONGEST):
    """A long text as messages Telegram accepts: cut at the end of a line if there is one, else at a space, else anywhere."""
    rest, out = str(text or "").replace("\r", "").strip(), []
    while len(rest) > most:
        cut = max(rest.rfind("\n", 1, most + 1), 0) or max(rest.rfind(" ", most // 2, most + 1), 0) or most
        out.append(rest[:cut].strip())
        rest = rest[cut:].strip()
    return [p for p in out + [rest] if p]


class Code:
    """The six digits that pair a phone. Nothing is valid until somebody at home asks for one."""
    LASTS, TRIES = 600, 5

    def __init__(self):
        self.digits, self.until, self.wrong = "", 0.0, 0

    def new(self):
        self.digits, self.until, self.wrong = f"{secrets.randbelow(10 ** 6):06d}", time.time() + self.LASTS, 0
        return self.digits

    def accepts(self, text):
        """Is this message the code? Right: it is used up. Wrong: one try less, and after the last one a new code is needed."""
        if not self.digits:
            return False
        # compared as bytes: compare_digest refuses letters outside ASCII in a str, and strangers write in every language
        if time.time() <= self.until and hmac.compare_digest(text.strip().encode("utf-8", "replace"), self.digits.encode()):
            self.digits = ""
            return True
        self.wrong += 1
        if self.wrong >= self.TRIES:
            self.digits = ""
        return False


class Memory:
    """What survives a restart. The names inside the file are the ones it has always had, so a paired phone stays paired."""

    EMPTY = {"chats": list, "names": dict, "offset": int, "pushed": list, "voice": dict}

    def __init__(self, path):
        self.path, self.lock = path, threading.RLock()
        kept = {}
        try:
            with open(path, encoding="utf-8") as f:
                kept = json.load(f)
        except (OSError, ValueError):
            pass                        # none yet, or damaged: start with nobody paired
        for part, empty in self.EMPTY.items():
            value = kept.get(part) if isinstance(kept, dict) else None
            setattr(self, part, value if isinstance(value, empty) else empty())

    def save(self):
        new = self.path + ".tmp"
        with self.lock:
            with os.fdopen(os.open(new, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as f:
                json.dump({part: getattr(self, part) for part in self.EMPTY}, f)
            os.chmod(new, 0o600)        # a .tmp left behind by an older version may have been readable by others
            os.replace(new, self.path)

    def everyone(self):
        with self.lock:
            return list(self.chats)

    def knows(self, chat):
        with self.lock:
            return chat in self.chats

    def welcome(self, chat, name):
        with self.lock:
            if chat not in self.chats:
                self.chats.append(chat)
            self.names[str(chat)] = name
            self.save()

    def set_voice(self, chat, on):
        with self.lock:
            self.voice[str(chat)] = on
            self.save()

    def first_time(self, card):
        """True once per card: it is marked before it is sent, so a crash in between can lose it but never repeat it."""
        with self.lock:
            if card in self.pushed:
                return False
            self.pushed = (self.pushed + [card])[-CARDS_KEPT:]
            self.save()
            return True


class Line:
    """The bot's side of Telegram: every request goes through languard (logged, no proxy, no redirect). A failure is an empty
    answer, never an exception: a phone that cannot be reached must not stop the hub."""

    def __init__(self, token):
        self.token = token

    def _open(self, path, body, headers, seconds, what):
        req = urllib.request.Request(HOST + path, data=body, headers=headers)
        with languard.open_cloud(req, seconds, reason="cloud: telegram " + what) as r:
            return r.read()

    def call(self, method, fields, file=None, seconds=20):
        """One method of the Bot API. file: (field, name, type, bytes) for the ones that carry something."""
        try:
            body, headers = self._form(fields, file) if file else (urllib.parse.urlencode(fields).encode(), {})
            answer = json.loads(self._open(f"/bot{self.token}/{method}", body, headers, seconds, method))
        except Exception:  # noqa: BLE001 - see the class
            return {}
        return answer if isinstance(answer, dict) else {}

    @staticmethod
    def _form(fields, file):
        edge = "part-" + secrets.token_hex(16)
        field, name, kind, data = file
        heads = [(f'form-data; name="{k}"', "", str(v).encode()) for k, v in fields.items()]
        heads.append((f'form-data; name="{field}"; filename="{name}"', f"Content-Type: {kind}\r\n", data))
        body = b"".join(f"--{edge}\r\nContent-Disposition: {h}\r\n{more}\r\n".encode() + v + b"\r\n" for h, more, v in heads)
        return body + f"--{edge}--\r\n".encode(), {"Content-Type": f"multipart/form-data; boundary={edge}"}

    def write(self, chat, text):
        for piece in in_pieces(text):
            self.call("sendMessage", {"chat_id": chat, "text": piece})

    def send_sound(self, chat, sound, kind, text):
        """A voice note (ogg) or, for anything else, a sound file, with the text under it. -> did Telegram take it?"""
        method, field, name, mime = (("sendVoice", "voice", "answer.ogg", "audio/ogg") if kind == "ogg"
                                     else ("sendAudio", "audio", "answer.mp3", "audio/mpeg"))
        fields = {"chat_id": chat}
        if text:
            fields["caption"] = text
        return bool(self.call(method, fields, (field, name, mime, sound), 45).get("ok"))

    def fetch(self, file_id):
        where = (self.call("getFile", {"file_id": file_id}).get("result") or {}).get("file_path")
        if not where:
            return None
        try:
            return self._open(f"/file/bot{self.token}/{where}", None, {}, 30, "file")
        except Exception:  # noqa: BLE001 - see the class
            return None


class Bot:
    """The conversation. `home` is what bay_adapter.py lends it: chat, hear, speak, file_away, raise_card, cards, page_seen, log."""

    def __init__(self, token, folder, home):
        self.line, self.home = Line(token), home
        self.memory, self.code = Memory(os.path.join(folder, "jarvis-pocket.json")), Code()

    # ---- out
    def speak(self, chat, text):
        sound, kind = self.home["speak"](text)
        fits = len(text) <= CAPTION     # a longer answer would be cut off under the voice note: it follows as a message, all of it
        if not sound or not self.line.send_sound(chat, sound, kind, text if fits else "") or not fits:
            self.line.write(chat, text)

    def reply(self, chat, text):
        (self.speak if self.memory.voice.get(str(chat)) else self.line.write)(chat, text)

    def new_cards(self):
        """Urgent cards always; what came of a phone call only while nobody has the page open to read it there."""
        chats = self.memory.everyone()
        if not chats:
            return                      # and nothing is marked as sent: whoever pairs next still gets what is open
        away = time.time() - float(self.home["page_seen"]() or 0) >= PAGE_IS_OPEN
        for card in self.home["cards"]():
            call = card.get("source") == "calls"
            if not (card.get("priority") == "high" or (call and away)) or not self.memory.first_time(card["id"]):
                continue
            text = f"{'📞' if call else '🔔'} {card.get('title') or ''}\n{card.get('body') or ''}".strip()
            for chat in chats:
                self.line.write(chat, text)

    # ---- in
    def news(self):
        """Wait for messages and answer them. -> False when Telegram did not answer properly."""
        got = self.line.call("getUpdates", {"timeout": WAIT_FOR_NEWS, "offset": self.memory.offset + 1}, seconds=WAIT_FOR_NEWS + 20)
        for update in got.get("result") or []:
            # noted before it is answered: a message that breaks something here is not sent again and again
            self.memory.offset = max(self.memory.offset, int(update.get("update_id") or 0))
            self.memory.save()
            self.message(update.get("message") or {})
        return bool(got.get("ok"))

    def message(self, m):
        chat, text, note = (m.get("chat") or {}).get("id"), (m.get("text") or "").strip(), m.get("voice") or m.get("audio")
        if not chat or not (text or note):
            return                      # a sticker, a photo, somebody joining: nothing to answer
        if not self.memory.knows(chat):
            return self.stranger(chat, text, m.get("from") or {})
        try:
            text = text or self.home["hear"](self.line.fetch(note.get("file_id"))) or ""
            if not text:
                return self.line.write(chat, SAY["unheard"])
            self.known(chat, text)
        except Exception as e:  # noqa: BLE001 - said, so that nobody waits for an answer that will not come
            self.line.write(chat, SAY["broken"].format(why=str(e)[:80]))

    def stranger(self, chat, text, sender):
        if not text or not self.code.accepts(text):
            return self.line.write(chat, SAY["stranger"])
        name = next((sender[k] for k in ("username", "first_name") if sender.get(k)), "somebody")
        self.memory.welcome(chat, name)
        self.line.write(chat, SAY["paired"])
        # shown at home, so that a phone nobody there paired is noticed
        self.home["raise_card"]("notify", f"Telegram: {name} is paired", "This phone can talk to me now, from anywhere.", source="pocket")

    def known(self, chat, text):
        if text in ("/start", "/help"):
            return self.line.write(chat, SAY["help"])
        voice = wants_voice(text)
        if voice is not None:
            self.memory.set_voice(chat, voice)
            return self.reply(chat, SAY["voice" if voice else "text"])
        answer, used, wrong = self.home["chat"](text)
        if wrong:
            return self.line.write(chat, SAY["no brain"].format(why=wrong))
        self.home["log"]("pocket", text, used)
        answer = (answer or "").strip()
        self.reply(chat, SAY["empty"] if answer in ("", "(no answer)") else answer)     # the second is how a brain's empty reply arrives
        threading.Thread(target=self.file_away, args=(chat, text), daemon=True, name="telegram filing").start()

    def file_away(self, chat, text):
        """After the answer and beside the listening: filing asks the brain again and may take a while."""
        try:
            kept = self.home["file_away"](text)
        except Exception:  # noqa: BLE001 - an extra; the answer itself is on its way
            return
        if kept:
            self.line.write(chat, "🗂 " + kept)


# ---------------------------------------------------------------- what the rest of the hub uses (bay_adapter.py, phone_link.py)
_BOT = None
_CFG = {}


def _token(cfg):
    block = (cfg or {}).get("telegram")
    found = str(block.get("bot_token") or "").strip() if isinstance(block, dict) else ""
    return found if not found.startswith("PUT-") else ""         # the template's placeholder is not a token


def configured():
    return bool(_token(_CFG))


def init(cfg, folder, home):
    """Called once at start. Starts nothing without a token."""
    global _BOT, _CFG
    _CFG = cfg or {}
    if _BOT is not None or not configured():
        return
    _BOT = Bot(_token(_CFG), folder, home)
    threading.Thread(target=_listen, args=(_BOT,), daemon=True, name="telegram news").start()
    threading.Thread(target=_watch, args=(_BOT,), daemon=True, name="telegram cards").start()


def _listen(bot):
    while True:
        try:
            fine = bot.news()
        except Exception:  # noqa: BLE001 - this thread is the only one that listens; it must outlive everything
            fine = False
        if not fine:
            time.sleep(REST)            # no internet, or a token that was taken back: ask again, but not a thousand times a minute


def _watch(bot):
    while True:
        time.sleep(CARDS_EVERY)
        try:
            bot.new_cards()
        except Exception:  # noqa: BLE001 - the same
            pass


def push_text(text):
    """A message to every paired phone ("text me ..."). -> was there one?"""
    if _BOT is None or not str(text or "").strip():
        return False
    chats = _BOT.memory.everyone()
    for chat in chats:
        _BOT.line.write(chat, text)
    return bool(chats)


def push_call_report(text):
    """What came of a phone call: in writing and as a voice note, whatever each phone chose for answers."""
    chats = _BOT.memory.everyone() if _BOT else []
    for chat in chats:                  # the words first, to everybody: making the sound takes a moment
        _BOT.line.write(chat, text)
    sound, kind = _BOT.home["speak"](text) if chats else (None, "")
    for chat in chats if sound else ():
        _BOT.line.send_sound(chat, sound, kind, "")         # without the words: they are there already, also when this fails


def handle(handler, method, path, payload):
    if (method, path.partition("?")[0]) != ("GET", "/api/pocket"):
        return False
    chats = _BOT.memory.everyone() if _BOT else []
    import settings_link
    shut = not chats and not settings_link.may_change(handler, _CFG)
    news = {"code": _BOT.code.new() if _BOT and not chats and not shut else "", **({"locked": settings_link.UNLOCK_FIRST} if shut and _BOT else {}), "paired": len(chats), "configured": configured()}
    news["who"] = [_BOT.memory.names.get(str(chat)) or "?" for chat in chats]
    handler._json(news)
    return True
