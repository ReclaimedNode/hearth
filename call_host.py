#!/usr/bin/env python3
"""What the files of the telephone share: the settings, who the calls are for, and the way to the household's brain. Written for this project.

    phone_words.py    numbers and times, as they are said       call_scripts.py   what is said on a call
    retell_line.py    the hosted line (Retell)                  phone_link.py     the household's own line (Asterisk)
    call_report.py    what happens when a call is over          morning_call.py   the briefing by phone, notes before a meeting
    calls_link.py     from "call Luigi's and book a table" to the question "shall I?" and the call; the web addresses
"""
import json
import os
import re
import sys
import time

import address_link
import tools

# Filled in by bay_adapter.py: "cfg", "ask" (messages, system, most) -> (text, error), "search", "tool_task", "raise_card", "tell_phone" (Telegram), "tell_app" (the phone apps), "notes", "google",
# "assist", "speakable", "open_cards", "log". What isn't there stays None, and the telephone does without it.
HOST = {}


def cfg():
    return HOST.get("cfg") or {}


def tel():
    return cfg().get("telephony") or {}


def who():
    """The name that is said on the phone."""
    return str(tel().get("person") or address_link.person_words(cfg())["name"]).strip()


def person():
    """The same person, as the rest of the hub files them (their conversation, their waiting questions)."""
    c = cfg()
    return str((c.get("owner") or {}).get("name") or (c.get("bays") or {}).get("person") or (c.get("people") or ["guest"])[0])


def spoken(text):
    """"sir" in this person's own form of address, for words that don't pass the page on their way out."""
    return address_link.fit(text, cfg=cfg())


def google():
    """Mail and calendar, when somebody is signed in."""
    g = HOST.get("google")
    return g if g and g.connected() else None


def ask(system, text, most=400):
    """One question to the household's brain -> its answer, or "" when there is none."""
    try:
        answer, err = HOST["ask"]([{"role": "user", "content": text}], system, most) if HOST.get("ask") else ("", None)
        return "" if err else (answer or "").strip()
    except Exception as e:  # noqa: BLE001 - a call goes on without it
        note("brain", f"no answer: {e.__class__.__name__}")
        return ""


def ask_json(system, text, most=400):
    m = re.search(r"\{.*\}", ask(system, text, most), re.S)
    try:
        d = json.loads(m[0]) if m else {}
    except ValueError:
        d = {}
    return d if isinstance(d, dict) else {}


def tell_phone(text):
    """To Telegram, if the household uses it. -> did it go out"""
    try:
        return bool(HOST["tell_phone"](spoken(text)) is not False) if HOST.get("tell_phone") else False
    except Exception as e:  # noqa: BLE001
        note("telegram", f"not sent: {e.__class__.__name__}")
        return False


def tell_app(text, title, to=None, question=None, kept=None):
    """Into the person's conversation in the apps, and as a notification. question: what a Yes there would do, in words; then the message has the two buttons.
    kept(id) is called when the message is written and before any phone rings, so that a quick yes finds it."""
    try:
        return HOST["tell_app"](to or person(), text, title, question, kept) if HOST.get("tell_app") else None
    except Exception as e:  # noqa: BLE001
        note("app", f"not sent: {e.__class__.__name__}")


def card(title, body, **how):
    try:
        return HOST["raise_card"]("notify", title, body, **how) if HOST.get("raise_card") else None
    except Exception as e:  # noqa: BLE001
        note("card", f"not shown: {e.__class__.__name__}")


def note(kind, text):
    """One line for the log and for data/jarvis-calls.jsonl."""
    (HOST.get("log") or (lambda k, t: sys.stderr.write(f"[{k}] {t[:200]}\n")))("calls", f"{kind}: {text}")
    try:
        tools.rotating_append(os.path.join(tools.DATA, "jarvis-calls.jsonl"), json.dumps({"ts": int(time.time()), "kind": kind, "text": text[:400]}), max_bytes=1_000_000, keep=1, private=True)
    except OSError:
        pass
