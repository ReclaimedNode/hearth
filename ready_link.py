"""2.5.1: "it is ready". A simulation, a part, a film or a build takes a minute or many. Whoever has its page open sees it come; whoever asked from a phone and put it away
was never told. Now one message comes into their conversation, with the link, and to their phone.

One message for each thing that was asked for: when it is done, or when it didn't come off. None while a page that shows it is open, none for what was stopped or thrown away,
none for a change to something that is there already, and none in the public demo.

  follow(kind, thing)   the makers call it when they begin (lab_link.start, stage_build.start)
  looking(thing)        a page has just asked how far it is
"""
import sys
import threading
import time

AT_WORK = ("writing", "fixing", "changing", "still", "filming", "building", "editing", "looking")
STILL_THERE = 20                                       # a page asks every two seconds at most; one that hasn't asked for this long is closed, or in a pocket
EVERY, LONGEST = 2, 3 * 3600
KINDS = {"lab": ("simulation", "/lab-open.html?id="), "bench": ("part", "/bench-open.html?id="), "film": ("film", "/film-open.html?id="), "workshop": ("build", "/fable-open.html?id=")}
CTX = {"cfg": None}


def looking(thing):
    thing.seen_by_a_page = time.time()


def words(kind, thing):
    """-> (what is said, links)"""
    noun, page = KINDS[kind]
    title = " ".join(str(thing.title or getattr(thing, "q", "") or getattr(thing, "brief", "")).split())[:80]
    if thing.status == "live":
        return f"Your {noun} is ready, sir: {title}." if title else f"Your {noun} is ready, sir.", [{"href": page + thing.id, "label": f"Open the {noun}"}]
    why = " ".join(str(thing.message or "").split())[:300]
    return f"The {noun} didn't come off, sir{': ' + title if title else ''}. {why}".strip(), []


def files(app, kind, thing):
    """A film is one file, that the app can save without opening its page. The others are made in the page, in the form that is asked for."""
    try:
        got = app.offer(thing.person, thing.file("mp4"), f"{thing.title or 'Film'}.mp4") if kind == "film" and thing.status == "live" else None
    except Exception as e:  # noqa: BLE001 - the message goes out without it: its link opens the film all the same
        sys.stderr.write(f"[ready] no file with the message about {thing.id}: {type(e).__name__}: {str(e)[:120]}\n")
        got = None
    return [got] if got else None


def _wait(kind, thing):
    began = time.time()
    while thing.status in AT_WORK and time.time() - began < LONGEST and not thing.stop:
        time.sleep(EVERY)
    if thing.stop or getattr(thing, "gone", False) or thing.status in AT_WORK:
        return
    if time.time() - getattr(thing, "seen_by_a_page", 0) < STILL_THERE:
        return
    app = sys.modules.get("app_link")
    if app:
        text, links = words(kind, thing)
        app.post(CTX["cfg"], thing.person, text, KINDS[kind][0].capitalize(), source="workshop", links=links, downloads=files(app, kind, thing))


def follow(kind, thing):
    cfg = CTX["cfg"]
    if not cfg or cfg.get("demo") or not thing.person or kind not in KINDS:
        return

    def go():
        try:
            _wait(kind, thing)
        except Exception as e:  # noqa: BLE001 - the thing itself is there all the same
            sys.stderr.write(f"[ready] {kind} {thing.id}: {type(e).__name__}: {str(e)[:120]}\n")
    threading.Thread(target=go, daemon=True, name="ready").start()


def ready(cfg=None):
    return True


def boot(cfg):
    CTX["cfg"] = cfg


def status(cfg):
    return {"ready": True}
