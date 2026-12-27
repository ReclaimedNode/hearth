#!/usr/bin/env python3
"""The briefing by phone, and a note on the phone before a meeting. Written for this project.

"Call me every morning at 8 with the briefing" keeps a time in data/jarvis-callring.json (calls_link.RING); at that time the words are put together here and he is
rung. They come from what is really there: today's calendar and the unread mail; if that can't be read, what the hub knows by itself, and he hears that it couldn't.
"""
import datetime
import json
import os
import re
import threading
import time

import call_report
import tools
from call_host import HOST, ask, google, note, tell_phone, who

WRITE = """Write {who}'s morning briefing, to be spoken on the phone: three to five short sentences, a dry butler, "sir" once or twice. Only from what stands below, nothing invented: first the calendar, then the mail that matters most, then the rest. No lists, no addresses, no codes. If something is empty, say so in passing.{more}"""
UNREACHABLE = " Say in one sentence, without drama, that mail and calendar can't be reached until somebody signs in again."
_BROKEN = re.compile(r"\b(?:40[13]|50\d|oauth|token|sign(?:ed)? ?in again|re-?auth\w*|unauthori[sz]ed|not (?:connected|configured|set up|available)|(?:could ?n[o']t|can(?:no|')t|unable to) (?:connect|reach|access|read)|failed|no tools?)\b", re.I)


def _rows(head, rows, line, empty):
    return f"{head}: " + ("; ".join(map(line, rows)) or empty)


def from_google():
    pack = google() and HOST["google"].brief_pack()
    if not pack:
        return ""
    event = lambda e: ", ".join(str(e[k]) for k in ("title", "when", "location") if e.get(k))          # noqa: E731
    mail = lambda m: f"{m.get('from')}: {m.get('subject')}" + (f" [{m['snippet'][:60]}]" if m.get("snippet") else "")          # noqa: E731
    return "\n".join(_rows(*x) for x, err in ((("CALENDAR TODAY", (pack.get("events") or [])[:8], event, "nothing"), pack.get("events_err")), (("UNREAD MAIL", (pack.get("unread") or [])[:6], mail, "none"), pack.get("unread_err"))) if not err)


def at_hand():
    """What the hub knows without anybody's account."""
    out = [f"TODAY: {time.strftime('%A, %B %d')}"]
    cards = [c.get("title") for c in (HOST.get("open_cards") or list)() if c.get("title")][:8]
    done = []
    try:
        with open(os.path.join(tools.DATA, "jarvis-episodes.jsonl"), encoding="utf-8") as f:
            for line in f.readlines()[-15:]:
                e = json.loads(line)
                done.append(f"{time.strftime('%A', time.localtime(e.get('ts') or 0))}: {str(e.get('text') or '')[:110]}")
    except (OSError, ValueError, AttributeError):
        pass
    last = call_report.LAST
    if last and time.time() - last["ts"] < 86400:
        done.append(f"last call: {last['callee']}, {last['summary']}")
    return "\n".join(out + (["OPEN ON THE DESK: " + "; ".join(cards)] if cards else []) + (["LATELY: " + "; ".join(done)] if done else []))[:5000]


def words():
    """The briefing, as it is spoken."""
    text = ""
    material = from_google()
    if material:
        text = ask(WRITE.format(who=who(), more=""), material, 280)
    elif HOST.get("tool_task"):                                         # mail and calendar may be tools of another kind (an MCP server)
        answer, _ = HOST["tool_task"](f"Look up today's calendar and the most important unread mail with your tools, and write {who()}'s spoken morning briefing: three to five short sentences, dry butler, no list. Leave out what a tool can't tell you.")
        said = str((answer or {}).get("answer") or "")
        text = said if (answer or {}).get("tools_used") and len(said) > 40 and not _BROKEN.search(said) else ""      # never read an error message down the phone
    text = text or ask(WRITE.format(who=who(), more=UNREACHABLE), at_hand(), 260) or "The briefing didn't come together, sir: neither your mail and calendar nor the brain could be reached. The day is yours."
    memory = HOST.get("assist")
    try:
        more = [x for x in (memory.digest_recent(), memory.loop_digest()) if x] if memory else []
    except Exception:  # noqa: BLE001
        more = []
    return text.rstrip(". ") + "." + (" " + " ".join(more) + " Say so if I should do something about any of it." if more else "")


# ================================================================ by the clock
def every_day(ring, line_is_ready, call):
    """ring: calls_link's settings with "brief_at" and "last_brief". Looks twice a minute."""
    while True:
        time.sleep(25)
        try:
            now, today = time.strftime("%H:%M"), time.strftime("%Y-%m-%d")
            if ring.get("brief_at") == now and ring.get("last_brief") != today and line_is_ready():
                ring["last_brief"] = today
                ring.keep()
                threading.Thread(target=call, daemon=True, name="briefing call").start()
        except Exception as e:  # noqa: BLE001
            note("briefing", f"{e.__class__.__name__}: {e}")


def soon(minutes=45):
    """What begins within so many minutes -> [(title, when)], or None when the calendar can't be read."""
    try:
        rows = (HOST["google"].events("today", 2, 25) or {}).get("events") if google() else None
    except Exception:  # noqa: BLE001
        rows = None
    if rows is None:
        return None
    now, out = datetime.datetime.now().astimezone(), []
    for e in rows:
        start = str(e.get("start") or "")
        if "T" not in start:                                            # all day
            continue
        try:
            begins = datetime.datetime.fromisoformat(start.replace("Z", "+00:00")).astimezone()
        except ValueError:
            continue
        if 0 <= (begins - now).total_seconds() <= minutes * 60:
            out.append((str(e.get("title") or ""), str(e.get("when") or "")))
    return out


def know_about(title):
    """What the notes and the memory have about a meeting, in two or three sentences, or ""."""
    found = []
    try:
        found += [f"{n.get('label')}: {str(n.get('p') or n.get('text') or '')[:700]}" for n in (HOST["notes"](title)[0] or [])[:6]] if HOST.get("notes") else []
        found += [HOST["assist"].assist_material(title, False)] if HOST.get("assist") else []
    except Exception as e:  # noqa: BLE001
        note("meeting", f"{e.__class__.__name__}: {e}")
    found += [f"A call to {r['callee']}: {r['summary']}" for r in call_report.history(title, most=3)]
    text = "\n\n".join(x for x in found if x)[:7000]
    said = ask(f"{who()} has a meeting shortly: “{title}”. From the notes below, and only from them, what helps to know for it? Two or three short sentences. Don't mix up people or matters. If nothing below is about it, answer only NOTHING.", text, 220) if text else ""
    return "" if "NOTHING" in said else said


def before_meetings():
    told = set()
    while True:
        time.sleep(1200)
        try:
            for title, at in (soon() or [])[:3]:
                if title and (title, at) not in told:
                    told.add((title, at))
                    tell_phone(f"📋 {title}, {at}\n{know_about(title)}".strip())
        except Exception as e:  # noqa: BLE001
            note("meeting", f"{e.__class__.__name__}: {e}")
