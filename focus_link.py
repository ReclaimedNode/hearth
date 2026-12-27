#!/usr/bin/env python3
"""FOCUS: a work timer that notices when you drift. Written for this project (2.0.1).

"Thirty minutes on this" starts a session. While it runs, the page tells this module three yes-or-no things every second or so:
is somebody at the desk, is their head down over a phone, and does the shared screen still look like the work. The camera and the
screen are looked at inside the page; no picture, title, address or app name ever reaches this module, so none can be kept.
With no camera and no shared screen it is a plain timer: it never accuses anybody of something it cannot see.

  POST /focus/state {"eyes": {"present", "down", "screen_off"} | null}   the page's news; answers with what to show and to say
  GET  /focus/state                                                      the same without taking the line to say (a muted page)
  POST /focus/start {"minutes", "intent", "ack"}   /focus/stop   /focus/pause   /focus/resume   /focus/extend {"minutes"}
       /focus/intent {"intent"}   /focus/excuse   /focus/retarget   /focus/snooze {"seconds"}   /focus/nag {"seconds"}
       /focus/sergeant {"on"}

A DRIFT is being away from the work for longer than a short grace. The first line about it is a remark, sharper each time; after
that a short reminder every few minutes (or as often as asked) until you are back. data/v8-focus.json keeps the last sessions'
totals and the two settings (sergeant, how often to remind): numbers only.
"""
import json
import os
import threading
import time

GRACE = {"screen": 0.8, "away": 12, "phone": 12}      # seconds off the work before it counts; glancing away is not a drift
BETWEEN = 3                                           # seconds between two remarks, so that flicking back and forth is not a machine gun
REMIND, REMIND_LEAST, REMIND_MOST = 300, 2, 3600      # seconds between reminders during one drift
NEWS_LASTS = 10                                       # seconds; older news from the page is ignored
SLEEP_GAP = 5                                         # the most one beat may count: a server that slept did not work
EXCUSE_LASTS, PAUSE_LASTS, REPORT_LASTS, SNOOZE_MOST = 900, 3600, 600, 1800
MINUTES, MINUTES_MOST = 30, 240
CLEAN, KEEP = 0.85, 60                                # a clean session is at least this much on the work; how many sessions are kept
SAY_BACK = 48                                         # a stated task longer than this is not read back

REMARKS = {
    "screen": (("That isn't the page we settled on, sir. The work is where you left it.",
                "You've left the work, sir. One click takes you back.",
                "A short trip, I trust, sir. The timer is still running."),
               ("Off the page again, sir. The timer has started taking notes.",
                "That's another detour, sir. The work hasn't moved, and nor has the deadline."),
               ("Sir, the detours are now longer than the road. Back to the work, please.",
                "We keep meeting like this, sir. The other page, if you would.")),
    "away": (("Your chair is empty, sir. The timer isn't.",
              "I seem to be working alone, sir."),
             ("Gone again, sir. I hope it was coffee, and that there is enough for the afternoon.",
              "The desk and I are waiting, sir."),
             ("Sir, I have now spent more time at this desk than you have.",
              "If you can hear this, sir, the work is this way.")),
    "phone": (("The phone will keep, sir. The minutes won't.",
               "Eyes up, sir. Whatever it is, it can wait for the timer."),
              ("The phone again, sir. It has had its turn.",
               "Sir, one of us is looking at the work, and I don't have eyes."),
              ("Shall I put the phone down as the project, sir?",
               "Sir, the phone is winning. I'd like a word with it.")),
}
ORDERS = {
    "screen": ("Wrong page! Back to the work, sir, on the double!", "Eyes on the job, sir! That is not the job!"),
    "away": ("Empty post! Back to your desk, sir, now!", "Who told you to stand down, sir? Return to your post!"),
    "phone": ("Phone down! Eyes front, sir!", "That phone is not on the duty list, sir! Put it away!"),
}
REMINDERS = ("Back to the work, sir.", "The work, sir, when you're ready.", "Still waiting, sir.", "Sir, the timer is running.")
ORDER_REMINDERS = ("Back to work, sir! Now!", "I'm still counting, sir! Move!")


def spell(seconds):
    m, s = divmod(int(seconds), 60)
    parts = [f"{n} {word}{'' if n == 1 else 's'}" for n, word in ((m, "minute"), (s, "second")) if n]
    return " ".join(parts) or "0 seconds"


def whole(value, usual=None):
    try:
        return int(value)
    except (TypeError, ValueError, OverflowError):
        return usual


def drifts_said(n):
    return "no drifts" if not n else "1 drift" if n == 1 else f"{n} drifts"


class Session:
    """One timer. It knows only time and the page's three answers; `say` is where its lines go."""

    def __init__(self, say, clock=time.monotonic):
        self.say, self.clock = say, clock
        self.sergeant, self.remind = False, REMIND
        self.report = None
        self._clear()

    def _clear(self):
        self.on = self.paused = self.excused = self.waiting = False      # waiting: a remark held back by BETWEEN or a snooze
        self.length = self.done = self.lost = self.lost_now = 0.0        # seconds: asked for, worked, drifted, in this drift
        self.drifts = self.lines = 0
        self.task = None
        self.kind = self.off_at = None                                   # what is wrong right now, and since when
        self.drifting = False
        self.beat = self.paused_at = self.excused_at = 0.0
        self.quiet_until = self.spoke_at = self.spoken_until = float("-inf")

    # ---- the buttons
    def start(self, minutes=None, task=None, ack=None):
        self._clear()
        self.report = None
        self.on, self.beat = True, self.clock()
        self.length = 60.0 * max(1, min(MINUTES_MOST, whole(minutes, MINUTES)))
        self.task = str(task or "").strip()[:140] or None
        clock = f"{spell(self.length)} on the clock, sir."
        self.say(str(ack)[:400] if ack else " ".join(filter(None, (self._noted(), clock, "I'll be loud about it." if self.sergeant else "Good luck."))))

    def _noted(self):
        return None if not self.task else f'"{self.task}", noted.' if len(self.task) <= SAY_BACK else "Noted."

    def set_task(self, task):
        if not self.on or self.paused:
            return False
        self.task = str(task or "").strip()[:140] or None
        if self.task:
            self.say(self._noted()[:-1] + ", sir.")
        return True

    def pause(self):
        if not self.on or self.paused:
            return False
        self.paused, self.paused_at = True, self.clock()
        self._back()
        self.say("Paused, sir.")
        return True

    def resume(self):
        if not self.on or not self.paused:
            return False
        self.paused, self.beat = False, self.clock()
        self.say("The clock is running again, sir.")
        return True

    def extend(self, minutes):
        if not self.on:
            return False
        more = max(1, min(MINUTES_MOST, whole(minutes, 10)))
        self.length += 60 * more
        self.say(f"{spell(60 * more)} more, sir.")
        return True

    def stop(self):
        if not self.on:
            return False
        self._finish(False)
        return True

    def forgive(self):
        """The drift he is in never happened."""
        if not self.on:
            return False
        if self.drifting:
            self.drifts -= 1
            self.lost = max(0.0, self.lost - self.lost_now)
        self._back()
        return True

    def excuse(self):
        """"It's okay, this is research": forgiven, and quiet until he has been back once (or a quarter of an hour)."""
        if not self.on or self.paused:
            return False
        self.forgive()
        self.excused, self.excused_at = True, self.clock()
        self.say("Very good, sir. That counts as work.")
        return True

    def lock_here(self):
        """"Lock on this tab": the page takes a new picture of the work to compare with; the drift that led here is forgiven."""
        if not self.on:
            return False
        self.forgive()
        self.say("Locked on, sir. If the work is in another tab, go there and I'll follow.")
        return True

    def snooze(self, seconds):
        n = whole(seconds)
        if not self.on or n is None:
            return False
        n = max(1, min(SNOOZE_MOST, n))
        self.quiet_until = self.clock() + n
        self.say(f"Not a word for {spell(n)}, sir.")
        return True

    def set_remind(self, seconds, quietly=False):
        n = whole(seconds)
        if n is None:
            return False
        self.remind = max(REMIND_LEAST, min(REMIND_MOST, n))
        if not quietly:
            self.say(f"Very well, sir. While you're off the work I'll speak up every {spell(self.remind)}.")
        return True

    # ---- the beat
    def left(self):
        return max(0.0, self.length - self.done) if self.on else 0.0

    def _back(self):
        self.kind = self.off_at = None
        self.drifting = self.waiting = False
        self.lost_now = 0.0

    @staticmethod
    def wrong(news):
        if not news:
            return None
        return "phone" if news.get("down") else "away" if not news.get("present", True) else "screen" if news.get("screen_off") else None

    def tick(self, news=None):
        """One beat. `news`: the page's three answers, or None when there are none worth believing."""
        now = self.clock()
        if not self.on:
            return
        if self.paused:
            if now - self.paused_at > PAUSE_LASTS:
                self._finish(False, quietly=True)
            return
        passed, self.beat = max(0.0, min(SLEEP_GAP, now - self.beat)), now
        self.done += passed
        kind = self.wrong(news)
        if self.excused and (kind is None or now - self.excused_at > EXCUSE_LASTS):
            self.excused = False
        if kind is None or self.excused:
            self._back()
        else:
            self._off(kind, now, passed)
        if self.done >= self.length:
            self._finish(True)

    def _off(self, kind, now, passed):
        self.kind = kind
        if self.off_at is None:
            self.off_at = now
        if self.drifting:
            self.lost += passed
            self.lost_now += passed
        elif now - self.off_at >= GRACE[kind]:
            self.drifting = self.waiting = True
            self.drifts += 1
            self.lost_now = now - self.off_at           # the grace was not work either
            self.lost += self.lost_now
        if not self.drifting or now < self.quiet_until or now < self.spoken_until:
            return
        since = now - self.spoke_at
        if self.waiting and since >= min(BETWEEN, self.remind):
            self.waiting = False
            self._speak(self._remark(kind), now)
        elif since >= self.remind or self.quiet_until > self.spoke_at:        # time for a reminder, or a snooze has just run out
            self._speak(self._pick(ORDER_REMINDERS if self.sergeant else REMINDERS), now)

    def _speak(self, line, now):
        self.spoke_at, self.spoken_until = now, now + min(7, 0.25 + 0.06 * len(line))       # never start before the last line has ended
        self.say(line)

    def _pick(self, lines):
        self.lines += 1
        return lines[(self.lines - 1) % len(lines)]

    def _remark(self, kind):
        if self.task and not self.lines and len(self.task) <= SAY_BACK:                    # the first one names the work he told us about
            self.lines += 1
            return f'That is not "{self.task}", sir! Back to it!' if self.sergeant else f'That doesn\'t look like "{self.task}", sir. Shall we go back to it?'
        return self._pick(ORDERS[kind] if self.sergeant else REMARKS[kind][min(self.drifts, 3) - 1])

    # ---- the end
    def _finish(self, completed, quietly=False):
        worked = max(0.0, self.done - self.lost)
        planned = int(self.length // 60)
        r = self.report = {"planned_min": planned, "active_min": round(self.done / 60), "on_target_min": min(planned, int(worked // 60)),
                           "drifts": self.drifts, "drift_sec": round(self.lost), "pct": round(min(1.0, worked / self.length), 3), "completed": completed}
        task = f'"{self.task}": ' if self.task and len(self.task) <= SAY_BACK else ""
        self.on = self.paused = False
        if quietly:
            return
        of = f"{r['on_target_min']} of {planned} minutes on the work"
        if not completed:
            line = f"Stopped, sir. {task}" + (f"{of}, {drifts_said(self.drifts)}." if r["active_min"] else "We had barely begun.")
        elif self.drifts:
            line = f"Time, sir. {task}{of}, {drifts_said(self.drifts)}, {spell(r['drift_sec'])} away."
        else:
            line = f"Time, sir. {task}{spell(self.length)} without a single drift. Well done."
        self.say(line)


# ---------------------------------------------------------------- the book: totals of the last sessions, and two settings
def add_to_book(book, report, now=None):
    """Writes one finished session into `book`; returns (clean sessions in a row, a sentence comparing it with the last one)."""
    now = time.time() if now is None else now
    before = [s for s in book.get("sessions") or [] if s.get("completed")]
    book["sessions"] = ((book.get("sessions") or []) + [{"ts": time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(now)), **report}])[-KEEP:]
    streak = 0
    for s in reversed(book["sessions"]):
        if not s.get("completed") or (s.get("pct") or 0) < CLEAN:
            break
        streak += 1
    if not report["completed"]:
        return streak, ""
    said = ""
    if before:
        was, new = (round(100 * (s.get("pct") or 0)) for s in (before[-1], report))
        said = f" That beats last time's {was} percent." if new > was else f" Last time was better, at {was} percent." if new < was else " The same as last time."
    return streak, said + (f" {streak} clean sessions in a row." if streak > 1 else "")


FILE, LOCK = "", threading.RLock()
LOG = [None]
OUT = {"say": None, "report": None, "at": 0.0}            # what the page has yet to collect
NEWS = {"eyes": None, "at": float("-inf")}
BEATING = [None]


def _say(line):
    OUT["say"] = line


SESSION = Session(_say)


def _book():
    try:
        with open(FILE, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _save(book):
    try:
        with open(FILE + ".tmp", "w", encoding="utf-8") as f:
            json.dump(book, f, indent=1)
        os.replace(FILE + ".tmp", FILE)
    except OSError:
        pass


def _close():
    """A session has ended: write it down, and leave the report for the page."""
    r, SESSION.report = SESSION.report, None
    if not r:
        return
    book = _book()
    streak, said = add_to_book(book, r)
    _save(book)
    if OUT["say"]:
        OUT["say"] += said
    OUT.update(report=dict(r, streak=streak), at=time.monotonic())
    if LOG[0]:
        task = f' ("{SESSION.task}")' if SESSION.task else ""
        LOG[0]("focus", f"Focus session{task} {'finished' if r['completed'] else 'stopped'}: {r['on_target_min']} of {r['planned_min']} minutes on the work, "
                        f"{drifts_said(r['drifts'])} ({r['drift_sec']} s).")


def _news():
    return NEWS["eyes"] if time.monotonic() - NEWS["at"] < NEWS_LASTS else None


def _run():
    while True:
        time.sleep(1)
        with LOCK:
            SESSION.tick(_news())
            if not SESSION.on:
                _close()
                BEATING[0] = None
                return


def state(collect=False):
    with LOCK:
        s = SESSION
        if OUT["report"] and time.monotonic() - OUT["at"] > REPORT_LASTS:
            OUT.update(say=None, report=None)
        d = {"on": s.on, "paused": s.paused, "sergeant": s.sergeant, "remain_ms": int(1000 * s.left()), "total_ms": int(1000 * s.length) if s.on else 0,
             "on_target": s.on and s.kind is None, "drifts": s.drifts, "drift_sec": round(s.lost), "nag_s": s.remind, "excused": s.on and s.excused,
             "snoozed": s.on and s.clock() < s.quiet_until, "say": None, "report": None}
        if collect:
            d.update(say=OUT["say"], report=OUT["report"])
            OUT.update(say=None, report=None)
        return d


def boot(file, log=None):
    global FILE
    FILE, LOG[0] = file, log
    book = _book()
    SESSION.sergeant = bool(book.get("sergeant"))
    SESSION.set_remind(book.get("nag_s"), quietly=True)


def _keep(key, value):
    _save({**_book(), key: value})


def handle(method, path, p):
    """(status, answer) for a /focus address, or None when it is not one of ours."""
    what = path.split("?")[0][len("/focus/"):] if path.startswith("/focus/") else ""
    if method == "GET":
        return (200, state()) if what == "state" else None
    with LOCK:
        s = SESSION
        if what == "state":
            e = p.get("eyes")
            if isinstance(e, dict):
                NEWS.update(eyes={k: bool(e.get(k)) for k in ("present", "down", "screen_off")}, at=time.monotonic())
            return 200, state(collect=True)
        if what == "start":
            if s.on:
                return 409, {"error": "already running"}
            NEWS.update(eyes=None)
            s.start(p.get("minutes"), p.get("intent"), p.get("ack"))
            if not (BEATING[0] and BEATING[0].is_alive()):
                BEATING[0] = threading.Thread(target=_run, daemon=True, name="focus")
                BEATING[0].start()
            return 200, state()
        if what == "sergeant":
            s.sergeant = bool(p.get("on"))
            _keep("sergeant", s.sergeant)
            return 200, {"sergeant": s.sergeant}
        if what == "nag":
            if not s.set_remind(p.get("seconds"), quietly=not s.on):
                return 200, {"error": "bad seconds"}
            _keep("nag_s", s.remind)
            return 200, {"nag_s": s.remind}
        do = {"stop": s.stop, "pause": s.pause, "resume": s.resume, "excuse": s.excuse, "retarget": s.lock_here, "extend": lambda: s.extend(p.get("minutes")),
              "snooze": lambda: s.snooze(p.get("seconds")), "intent": lambda: s.set_task(p.get("intent"))}.get(what)
        if not do:
            return None
        if not do():
            return 200, {"error": "no session"}
        if what == "stop":
            _close()
        return 200, state()
