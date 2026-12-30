#!/usr/bin/env python3
"""Two things a brain that sees can do besides building: rebuild a web page from a picture of it, and answer a question about a picture. Written for this project.

The page is shown while it is being written, in a frame like the one builds stand in: it can't reach this server or anything else (SHELL_POLICY). What the browser
gets first is SHELL, an empty page that writes what the desk sends it into itself.
"""
import json
import re
import sys
import threading
import time
import uuid

import brainstream
import sealed
import stage_brain
import stage_build
import stage_shelf as shelf
import stage_words as words

SHELL_POLICY = "; ".join(("default-src 'none'", "script-src 'unsafe-inline'", "style-src 'unsafe-inline'", "img-src data: blob:", "media-src data: blob:", "font-src data:", "connect-src 'none'", "frame-src 'none'", "form-action 'none'",
                          "frame-ancestors 'self'", sealed.GUARDED, "sandbox allow-scripts"))
SHELL = sealed.guarded("""<!doctype html><html><head><meta charset="utf-8"><title>A rebuilt page</title><style>html, body { height: 100%; margin: 0; background: #fff }</style></head><body><script>
{
  const tell = (ev, more) => parent.postMessage({ type: 'fable-world', ev, ...more }, '*');
  let begun = false;
  const listen = () => { addEventListener('message', take); addEventListener('keydown', (e) => { if (e.key === 'Escape') tell('escape'); }); };
  function take({ source, data }) {
    if (source !== parent || data?.type !== 'fable-cmd' || data.cmd !== 'chunk') return;
    try {
      if (!begun) { begun = true; document.open(); listen(); }            // opening the document takes its listeners away
      if (data.html) document.write(data.html);
      if (data.done) document.close();
    } catch (e) { tell('error', { message: String(e) }); }
  }
  listen(); tell('ready');
}
</script></body></html>""")


class Page:
    """A page that is being rebuilt. The brain's side (stage_brain) treats it like a build."""

    def __init__(self, picture, person, engine):
        self.id, self.picture, self.sketch = "p" + time.strftime("%m%d-%H%M%S-") + uuid.uuid4().hex[:5], picture, shelf.b64(picture)
        self.person, self.engine, self.brain, self.brain_label, self.model, self.local, self.sees, self.by_hand = person, engine, None, None, None, False, True, False
        self.status, self.message, self.title, self.html, self.began, self.built, self.stats, self.stop, self.turn = "building", "", "", "", time.time(), None, {}, False, 1

    def write(self, wish):
        def on_text(text):
            self.html += text

        def anew():                                                      # the line broke: it is written again from the top, by the same brain or another one
            self.html, self.turn = "", self.turn + 1
        content = [{"type": "image", "source": {"type": "base64", "media_type": shelf.kind_of(self.picture), "data": self.sketch}}, {"type": "text", "text": "Rebuild this page." + (f' They added: "{wish}"' if wish else "")}]
        for turn in (None, 2):                                           # 2: another brain, when it ended in the middle and the server didn't even notice
            r = stage_brain.ask(self, words.PAGE, [{"role": "user", "content": content}], 32000, stage_brain.settings().get("page_effort", "medium"), on_text=on_text, stop=lambda: self.stop, again=anew, turn=turn)
            if r.get("error") or r.get("ended") is not False or "</html" in self.html.lower() or self.stop:
                break
            r = {**r, "broke": True, "error": brainstream.CUT}
            if turn is None:
                anew()
        self.html = re.sub(r"^\s*```\w*\s*|\s*```\s*$", "", self.html)
        self.built = round(time.time() - self.began, 1)
        self.stats = {"built": self.built, "out": (r.get("usage") or {}).get("output_tokens") or 0, "cost": round(stage_brain.cost(r.get("model"), r.get("usage"), r.get("speed")), 4)}
        if self.stop and r.get("stop") == "cancelled":                     # "Cancel": what there was of it is not kept as a page
            self.status, self.message = "error", "Stopped, sir."
            return
        if r.get("error") or len(self.html) < 200:                         # half a page is not kept as a whole one
            self.status, self.message = "error", ("I didn't get to the end of that page, sir: the brain broke off. Ask me again in a moment." if r.get("broke") or r.get("text") else f"That didn't work, sir: {r['error']}") if r.get("error") else "The brain didn't write a page, sir."
            return
        if r.get("stop") == "max_tokens" and "</html" not in self.html.lower():
            self.message = "That is as much as this brain can write in one go, sir. The lower end of the page is missing."
        m = re.search(r"<title>\s*([^<]{1,80}?)\s*</title>", self.html, re.I)
        self.title = m.group(1) if m else "Rebuilt page"
        try:
            for name, data in (("index.html", self.html.encode()), ("source.jpg", self.picture), ("page.json", json.dumps({"id": self.id, "kind": "page", "title": self.title, "stats": self.stats, "created": self.began}).encode())):
                shelf.put(self.id, name, data)
        except OSError as e:
            sys.stderr.write(f"[workshop] page {self.id} was not saved: {e}\n")
        self.status = "live"
        stage_build.HOST["log"]("workshop", f"rebuilt a page on {self.brain_label}: {self.title} ({self.built} s, ${self.stats['cost']:.2f})")

    def news(self, after, turn=1):
        after = after if turn == self.turn else 0                        # it began anew: the browser gets it from the top
        at_work = self.status == "building"
        stats = {**self.stats, "elapsed": round(time.time() - self.began, 1) if at_work else self.built or 0, "built": self.built}
        if at_work:
            stats["out"] = int(len(self.html) / 3.6)
        return {"id": self.id, "status": self.status, "chunk": self.html[after:], "len": len(self.html), "turn": self.turn, "stats": stats, "title": self.title, "message": self.message, "brain_label": self.brain_label or "",
                **({} if after else {"sketch": self.sketch, "sketch_label": "The page you showed me"})}


PAGES = {}


def rebuild(picture, wish="", person=None, engine=None):
    """-> ({"id", "kind", "url"}, None) or (None, why not)"""
    why = stage_build.HOST["problem"]()
    if why or not picture:
        return None, why or "Show me the page first, sir: share your screen, and ask again."
    page = Page(picture, person, engine)
    for old in list(PAGES)[:-5]:                                         # finished ones are on the disk
        if PAGES[old].status != "building":
            PAGES.pop(old, None)
    PAGES[page.id] = page

    def work():
        try:
            page.write(stage_build.tidy(wish, 300))
        except Exception as e:  # noqa: BLE001
            page.status, page.message = "error", f"Something went wrong there, sir ({e.__class__.__name__})."
            sys.stderr.write(f"[workshop] page {page.id}: {e.__class__.__name__}: {e}\n")
    threading.Thread(target=work, daemon=True, name="workshop page").start()
    return {"id": page.id, "kind": "page", "url": f"/fable/pv/{page.id}"}, None


def brief(page_id):
    """For a small card: how is it going. None: it isn't in memory."""
    p = PAGES.get(page_id)
    return p and {"id": p.id, "status": "writing" if p.status == "building" else p.status, "title": p.title or "A web page", "message": p.message if p.status == "error" else "", "secs": round(p.built or time.time() - p.began)}


def finished(page_id):
    """A rebuilt page as it was saved, or None."""
    data = shelf.picture(page_id, "index.html") if str(page_id).startswith("p") else None
    return data.decode("utf-8", "replace") if data else None


def news(page_id, after=0, turn=1):
    if page_id in PAGES:
        return PAGES[page_id].news(after, turn)
    html = finished(page_id)
    return {"id": page_id, "status": "live", "chunk": html[after:], "len": len(html), "stats": {}, "title": ""} if html is not None else {"error": "I can't find that page, sir."}


EYES = {"camera": ("from your camera: they sit in front of you, and may be holding something up", "What am I showing you?"), "screen": ("their screen, which they share with you", "What is on my screen?")}


def look(picture, question, source, persona, person=None, engine=None):
    """A question about one picture -> ({"answer", ...}, None) or (None, why not)"""
    why = stage_build.HOST["problem"]()
    if why or not picture:
        return None, why or "There is nothing to look at, sir."
    eye, usual = EYES.get(source, ("from your camera or their screen; the question says which", "What is this?"))
    asker = Page(picture, person, engine)
    content = [{"type": "image", "source": {"type": "base64", "media_type": shelf.kind_of(picture), "data": asker.sketch}}, {"type": "text", "text": stage_build.tidy(question, 2000) or usual}]
    r = stage_brain.ask(asker, words.LOOK_AT.format(persona=persona, eye=eye), [{"role": "user", "content": content}], 1600, stage_brain.settings().get("see_effort", "low"), wait=90)
    if r.get("error"):
        return None, r["error"]
    if r.get("stop") == "refusal":
        return None, "The brain would rather not describe that, sir."
    return {"answer": (r.get("text") or "").strip() or "I looked, sir, and words fail me.", "model": r.get("model"), "speed": r.get("speed"), "secs": r.get("secs"),
            "cost": round(stage_brain.cost(r.get("model"), r.get("usage"), r.get("speed")), 4)}, None
