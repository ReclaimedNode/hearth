#!/usr/bin/env python3
"""THE APP: a small, versioned API for a Jarvis app on sir's own phone (and anything else that is not the page).

    the app -> (Cloudflare Access, from outside) -> NPMPlus -> the front door (who is this?) -> this person's Jarvis

Everything is under /api/v1 and stays as it is once shipped: new things are added beside it, never by changing it.

  GET  /api/v1/hello                 which Jarvis this is, whose, what the household calls it (`assistant.name`), and
                                     what this API can do (the app reads `features`)
  GET  /api/v1/messages              the conversation: ?after=<seq>&limit=50 (newer than), or ?before=<seq> (older than).
                                     Since 1.15.0 it also holds what was asked on the page (source "page"), and the
                                     page's History panel reads it from here
  POST /api/v1/messages              say something: {"client_id": "...", "parts": [{"type": "text", "text": "..."}]}
                                       -> {"user": <message>, "reply": <message>}
                                     with "Accept: text/event-stream" the same turn arrives as events:
                                       ack (the stored user message) / working (every 10 s) / delta (words) / done
                                     "answers": "m42" (1.27.0) with a yes or no says which question it answers: when that
                                     question is no longer the one waiting, nothing is done and the answer says so
  GET  /api/v1/lists                 (1.27.0) the to-do list and the shopping list, wherever this person keeps them:
                                     {"lists": [{"kind", "name", "where", "items": [...], "done": [...]} or {"kind", "error"}]}
  POST /api/v1/lists                 {"kind": "todo"|"shopping", "action": "add", "text"} or {..., "action": "done"|"reopen"|
                                     "remove", "id"} -> {"list": that list as it is now}
  GET  /api/v1/timers                (1.27.0) this person's running timers: {"timers": [{"id", "label", "started", "ends"}], "now"}
  POST /api/v1/timers/cancel         {"id"}
  GET  /api/v1/look                  (2.0.0) how Jarvis looks to this person, the same choice as on the page:
                                     {"show": "orb"|"cube"|"face", "face": id, "orb": {"look", "color"}, "faces": [{"id",
                                     "name", "voice", "picture", "film", "mouth": [x, y], "eyes": [left x, right x, y]}] (mouth, eyes: 2.1.0), "orb_looks", "orb_colors"}; features.look
  POST /api/v1/look                  any of {"show", "face", "orb": {"look", "color"}} -> the same, as it is now
  GET  /api/v1/look/<face>.jpg|.mp4  one face's picture (540 x 720) or its short silent loop
  GET  /api/v1/devices               this person's registered phones (push tokens shortened)
  POST /api/v1/devices               register for notifications: {"device_id", "platform": "ios", "token",
                                       "environment": "production"|"sandbox", "name", "app_version"}
  POST /api/v1/devices/remove        {"device_id"}
  POST /api/v1/push/test             {"device_id"}: one test notification to that phone
  GET  /api/v1/outside-token         the away-from-home key (1.12.0): the Cloudflare Access service token this
                                     household's phones use, {"client_id", "client_secret"}, so nobody types it into
                                     a phone. Home network only (403 through Cloudflare); 404 when none is set.
                                     hello says whether there is one: features.outside_token
                                     hello's features.makers (2.5.1): what this person can have made, any of "lab" (simulations),
                                     "bench" (parts to print), "film", "workshop"; missing in an older hub
                                     hello's features.ready (2.5.1): a message with a link comes when such a thing is ready and nobody is looking at it
  GET  /api/v1/files/<id>            (2.5.1) a file that came with a message ("downloads" below), as an attachment; features.downloads
                                     hello's features.ai (1.20.0) lists the outside AI services the hub may send a
                                     message to ([] = nothing leaves home); config app.ai (a list) overrides it
  POST /api/v1/speech                an answer in Jarvis's own voice: {"message": "m42", "chunk": 0} (or {"text": "..."})
                                       -> audio/wav, with X-Jarvis-Chunks: how many chunks this answer has (ask for
                                       0, 1, 2... and play them in order); 503 {"fallback": "device"} when the voice
                                       is not available, so the app can use the phone's own voice

A message is {"id", "seq", "role": "user"|"assistant", "created", "source", "parts": [...]} with typed parts, so a
photo from the share sheet or a location is a new part type, not a new message shape:
  {"type": "text", "text"}  {"type": "link", "url", "title"?}  {"type": "image", "data": "data:image/jpeg;base64,..."}
  {"type": "location", "lat", "lon", "label"?}   {"type": "file", "name", "data": "data:<type>;base64,..."} (1.27.0: PDF, Word
  .docx or text, 8 MB; read and answered, not kept)
An answer may also carry "action": {"type": "confirm", "summary", "until"? (2.5.1: when it runs out, in seconds since 1970; without it after five minutes)} (Jarvis is waiting for a yes or no: the app shows two
buttons and sends "yes" or "no" as an ordinary text), "links", "files" (names only) and "downloads" (2.5.1): files
this person can save, [{"name", "href": "/api/v1/files/<id>", "bytes"}]. The address is looked up for whoever asks: not theirs or gone is the same 404.

  * A turn goes through the same ask() as the page, the phone line and texts: same notes, tools, limits and the same
    "shall I?" before anything that sends, spends, deletes or unlocks.
  * client_id makes a retry safe: the same id never runs twice (a phone on a bad connection re-sends; "text Riley..."
    must not go out twice). The second request gets the first one's answer.
  * If the phone hangs up before the answer is ready (the app went to the background), the answer is kept in the
    conversation and sent as a notification.
  * Who is asking is decided before this module: in family mode by the front door's sign-in (a device token), in single
    mode by the home network. Nothing here trusts a name the app sends when this copy has an owner.

Notifications go through a small notifier: Apple's push service (apns.py, off until "app.apns" is set), Google's
(fcm.py, "app.fcm", 1.20.0) or a Hearth push relay that carries no words (pushrelay.py, "app.push_relay", 1.21.0), with the
Home Assistant app (notify_link) as the fallback for reminders. Conversation and devices live in data/app/ (never
served; devices.json is private). Standard library only.
"""
import base64
import binascii
import json
import mimetypes
import os
import re
import secrets
import shutil
import sys
import threading
import time
import traceback
import urllib.parse

import apns
import name_link
import docs_text
import fcm
import pushrelay
import tools

API = 1
PARTS = ("text", "link", "image", "location", "file")
TEXT_MAX = 4000
KEEP = 2000                                  # messages kept in memory per person (the files keep more)
BODY_LIMITS = {"/api/v1/messages": docs_text.MAX_BYTES * 4 // 3 + 256 * 1024}      # one photo or file from the share sheet
ANSWER_WITHIN = 300                          # seconds a yes/no question waits (tools.PENDING_TTL)
PLATFORMS = ("ios", "android")
_ID_RE = re.compile(r"^[A-Za-z0-9._:-]{8,80}$")
_TOKEN_RE = re.compile(r"^[0-9a-fA-F]{64,200}$")
_LOCK = threading.RLock()
_LOGS = {}                                   # person slug -> {"msgs": [...], "seq": n, "by_client": {client_id: seq}}
_RUNNING = {}                                # (slug, client_id) -> threading.Event, while that turn is being answered
STATE = {"cfg": None, "prev_notify": None, "sent": 0, "failed": 0, "last_error": None}


def _srv():
    """The running server module (it runs as __main__; importing 'server' again would build a second copy)."""
    m = sys.modules.get("__main__")
    if not hasattr(m, "ask"):
        import server as m
    return m


def _dir():
    d = os.path.join(tools.DATA, "app")
    os.makedirs(d, exist_ok=True)
    return d


def _slug(person):
    """What a person's conversation and phones are filed under. In a family someone can be renamed on the Settings page
    (1.10.0): their history stays under the name it was started with (config "owner" -> "data_name")."""
    o = (STATE.get("cfg") or {}).get("owner") or {}
    if o.get("data_name") and str(person or "").lower() == str(o.get("name") or "").lower():
        person = o["data_name"]
    return re.sub(r"[^a-z0-9]+", "-", str(person or "guest").lower()).strip("-")[:40] or "guest"


# ---------------------------------------------------------------------------------------------- the conversation
def _log(person):
    slug = _slug(person)
    with _LOCK:
        lg = _LOGS.get(slug)
        if lg is None:
            lg = {"msgs": [], "seq": 0, "by_client": {}}
            base = os.path.join(_dir(), f"messages-{slug}.jsonl")
            for path in (base + ".2", base + ".1", base):          # oldest first
                try:
                    with open(path, encoding="utf-8") as f:
                        for line in f:
                            try:
                                m = json.loads(line)
                                if isinstance(m, dict) and isinstance(m.get("seq"), int):
                                    lg["msgs"].append(m)
                            except ValueError:
                                continue                             # a torn last line after a crash: skip it
                except OSError:
                    continue
            lg["msgs"].sort(key=lambda m: m["seq"])
            lg["msgs"] = lg["msgs"][-KEEP:]
            lg["seq"] = lg["msgs"][-1]["seq"] if lg["msgs"] else 0
            lg["by_client"] = {m["client_id"]: m["seq"] for m in lg["msgs"] if m.get("client_id")}
            _LOGS[slug] = lg
        return lg


def _append(person, role, parts, source, **extra):
    with _LOCK:
        lg = _log(person)
        lg["seq"] += 1
        m = {"id": f"m{lg['seq']}", "seq": lg["seq"], "role": role, "created": round(time.time(), 3), "source": source,
             "parts": [_stored_part(p) for p in parts]}       # (never the bytes of a photo or file, in memory either)
        m.update({k: v for k, v in extra.items() if v not in (None, [], {})})
        lg["msgs"].append(m)
        del lg["msgs"][:-KEEP]
        if m.get("client_id"):
            lg["by_client"][m["client_id"]] = m["seq"]
        tools.rotating_append(os.path.join(_dir(), f"messages-{_slug(person)}.jsonl"), json.dumps(m, ensure_ascii=False),
                              private=True)
        return m


def _stored_part(p):
    """What is kept of a part: a photo's bytes are not (they would be re-uploaded to the database on every sync)."""
    if p.get("type") == "image":
        return {"type": "image", "kept": False, "bytes": len(str(p.get("data") or "")) * 3 // 4} if "data" in p else p
    if p.get("type") == "file" and "raw" in p:
        return {"type": "file", "name": p["name"], "kept": False, "bytes": len(p["raw"])}
    return p


def _public(m):
    out = dict(m, parts=[_stored_part(p) for p in m.get("parts") or []])
    return out


# ---- 2.5.1: a file that comes with a message. What is offered is written down (id -> whose, which file, its name); the file itself stays where it is
OFFERED, OFFER_LOCK = os.path.join("app", "files.json"), threading.Lock()


def offer(person, path, name):
    """-> what goes into a message's "downloads", or None. Only files in the hub's own data folder. The id can't be guessed and says nothing."""
    whole, data = os.path.realpath(path), os.path.realpath(tools.DATA)
    if not whole.startswith(data + os.sep) or not os.path.isfile(whole):
        return None
    fid = secrets.token_urlsafe(24)
    with OFFER_LOCK:
        rows = tools.load_json(OFFERED, {}) or {}
        rows[fid] = {"who": _slug(person), "path": os.path.relpath(whole, data), "name": str(name)[:120]}
        for old in list(rows)[:-300]:
            rows.pop(old)
        tools.save_json(OFFERED, rows, private=True)
    return {"name": str(name)[:120], "href": f"/api/v1/files/{fid}", "bytes": os.path.getsize(whole)}


def _file(handler, person, fid):
    with OFFER_LOCK:
        row = (tools.load_json(OFFERED, {}) or {}).get(fid)
    whole = os.path.join(tools.DATA, row["path"]) if isinstance(row, dict) and row.get("who") == _slug(person) else None
    try:
        f = open(whole, "rb") if whole else None
    except OSError:
        f = None
    if not f:
        handler.send_json(404, {"error": "There is no such file."})
        return
    kind = mimetypes.guess_type(row["name"])[0] or "application/octet-stream"
    with f:
        handler.send_response(200)
        for k, v in (("Content-Type", kind if kind.split("/")[0] in ("video", "audio", "image") and "svg" not in kind or kind in ("application/pdf", "application/zip") else "application/octet-stream"),
                     ("Content-Length", str(os.fstat(f.fileno()).st_size)), ("Content-Disposition", saved_as(row["name"])), ("Cache-Control", "private, no-store"), ("X-Content-Type-Options", "nosniff")):
            handler.send_header(k, v)
        handler.end_headers()
        try:
            shutil.copyfileobj(f, handler.wfile, 262144)
        except (BrokenPipeError, ConnectionResetError):
            pass


def saved_as(name):
    """The header that makes a browser or an app save a file, with its name in any language."""
    plain = re.sub(r"[^A-Za-z0-9 ._()-]+", "_", str(name))
    return f"attachment; filename=\"{plain}\"; filename*=UTF-8''{urllib.parse.quote(str(name), safe='')}"


def history(person, after=None, before=None, limit=50):
    limit = max(1, min(200, int(limit or 50)))
    with _LOCK:
        msgs = list(_log(person)["msgs"])
        latest = _log(person)["seq"]
    if before is not None:
        picked = [m for m in msgs if m["seq"] < before][-limit:]
    else:
        picked = [m for m in msgs if m["seq"] > (after or 0)]
        picked = picked[:limit] if after is not None else picked[-limit:]
    return {"messages": [_public(m) for m in picked], "latest": latest,
            "more": bool(picked) and ((before is not None and picked[0]["seq"] > (msgs[0]["seq"] if msgs else 0))
                                      or (after is not None and picked[-1]["seq"] < latest))}


RECENT = 3 * 86400                          # how far back a conversation is picked up again after a restart


def _fresh_file(person):
    return os.path.join(_dir(), f"fresh-{_slug(person)}.json")


def forget_before(person):
    """"Start afresh": the conversation stays readable in the app, but what was said until now no longer goes with a question."""
    with _LOCK:
        seq = _log(person)["seq"]
    tools.save_json(os.path.join("app", os.path.basename(_fresh_file(person))), {"seq": seq}, private=True)


def recent_turns(person, most):
    """The last exchanges of the kept conversation, oldest first: [(what they said, the answer)]. Not failures, not old ones, and
    nothing from before they asked to start afresh."""
    after = int((tools.load_json(os.path.join("app", os.path.basename(_fresh_file(person))), {}) or {}).get("seq") or 0)
    with _LOCK:
        msgs = [m for m in _log(person)["msgs"][-6 * most:] if m["seq"] > after and time.time() - float(m.get("created") or 0) < RECENT]
    said, out = {}, []

    def words(m):
        return "\n".join(str(p.get("text") or "") for p in m.get("parts") or [] if p.get("type") == "text").strip()
    for m in msgs:
        if m["role"] == "user":
            said[m["id"]] = words(m)
        elif m.get("reply_to") in said and not m.get("error"):
            q, a = said.pop(m["reply_to"]), words(m)
            if q and a:
                out.append((q[:1000], a[:2000]))
    return out[-most:]


def record_page(person, question, answer, brain=None, seconds=None, links=None, files=None):
    """1.15.0: a turn asked on the PAGE, kept in the same conversation the app shows (source "page"), so the page's
    History panel and the app both have it. Only for turns the page marks {"keep": true}: preflight, the drill and
    the page's own background questions go through the same door and are not anyone's conversation. No "action" is
    kept: a yes/no asked on the page is answered on the page, and the app must not offer buttons for it later.
    -> the stored answer, or None when there was nothing to keep."""
    q, a = str(question or "").strip()[:TEXT_MAX], str(answer or "").strip()[:TEXT_MAX * 4]
    if not q or not a:
        return None
    user = _append(person, "user", [{"type": "text", "text": q}], "page")
    return _append(person, "assistant", [{"type": "text", "text": a}], "page", reply_to=user["id"], brain=brain, seconds=seconds,
                   links=[l for l in (links or []) if isinstance(l, dict)][:6], files=[str(f) for f in (files or [])][:6])


def _find(person, seq):
    with _LOCK:
        for m in reversed(_log(person)["msgs"]):
            if m["seq"] == seq:
                return m
            if m["seq"] < seq:
                break
    return None


# ---------------------------------------------------------------------------------------------- reading a message
class BadMessage(ValueError):
    pass


def clean_parts(payload):
    """The parts of an incoming message, checked. `text` alone is accepted as one text part."""
    parts = payload.get("parts")
    if parts is None and payload.get("text") is not None:
        parts = [{"type": "text", "text": payload.get("text")}]
    if not isinstance(parts, list) or not parts or len(parts) > 8:
        raise BadMessage("send 1 to 8 parts")
    out, images = [], 0
    for p in parts:
        if not isinstance(p, dict):
            raise BadMessage("each part is an object with a type")
        kind = str(p.get("type") or "")
        if kind not in PARTS:
            raise BadMessage(f"this Jarvis does not take '{kind[:20]}' parts yet (it takes: {', '.join(PARTS)})")
        if kind == "text":
            t = str(p.get("text") or "").strip()
            if t:
                out.append({"type": "text", "text": t[:TEXT_MAX]})
        elif kind == "link":
            u = str(p.get("url") or "").strip()
            if not re.match(r"^https?://[^\s<>\"']{3,2000}$", u):
                raise BadMessage("a link part needs an http(s) url")
            out.append({"type": "link", "url": u, **({"title": str(p["title"])[:200]} if p.get("title") else {})})
        elif kind == "image":
            images += 1
            if images > 1:
                raise BadMessage("one picture or file per message")
            out.append({"type": "image", "data": str(p.get("data") or "")})
        elif kind == "file":
            images += 1
            if images > 1:
                raise BadMessage("one picture or file per message")
            m = re.match(r"^data:[\w.+-]*/?[\w.+-]*(?:;[\w=.+-]+)*;base64,", str(p.get("data") or "")[:200])
            if not m:
                raise BadMessage("a file part needs its name and its data as a base64 data URL")
            try:
                raw = base64.b64decode(p["data"][m.end():], validate=True)
            except (binascii.Error, ValueError):
                raise BadMessage("that file did not arrive whole; send it again") from None
            if len(raw) > docs_text.MAX_BYTES:
                raise BadMessage(f"a file can be up to {docs_text.MAX_BYTES // (1024 * 1024)} MB")
            out.append({"type": "file", "name": docs_text.clean_name(p.get("name")), "raw": raw})
        elif kind == "location":
            try:
                lat, lon = float(p.get("lat")), float(p.get("lon"))
            except (TypeError, ValueError):
                raise BadMessage("a location part needs lat and lon") from None
            if not (-90 <= lat <= 90 and -180 <= lon <= 180):
                raise BadMessage("a location part needs a real lat and lon")
            out.append({"type": "location", "lat": round(lat, 5), "lon": round(lon, 5),
                        **({"label": str(p["label"])[:120]} if p.get("label") else {})})
    if not out:
        raise BadMessage("the message is empty")
    return out


def question_from(parts):
    """The words ask() gets: the text, then any links (the server reads a page sir names) and where he is."""
    bits = [p["text"] for p in parts if p["type"] == "text"]
    for p in parts:
        if p["type"] == "link":
            bits.append(p["url"] if not p.get("title") else f"{p['title']}: {p['url']}")
    q = "\n".join(bits).strip()
    for p in parts:
        if p["type"] == "location":
            where = (p.get("label") + ", " if p.get("label") else "") + f"{p['lat']}, {p['lon']}"
            q += f"\n\n(Sir sent this from his phone; it reports his location as {where}.)"
    return q.strip()[:TEXT_MAX + 600]


def answer(cfg, person, parts):
    """One turn -> the fields of the assistant's message. Never raises: a failure is an answer that says so."""
    srv = _srv()
    image = next((p for p in parts if p["type"] == "image"), None)
    file = next((p for p in parts if p["type"] == "file"), None)
    q = question_from(parts)
    try:
        if file:
            try:
                doc = docs_text.read(file["name"], file["raw"], int((cfg.get("app") or {}).get("file_chars") or docs_text.TEXT_CHARS))
            except docs_text.CantRead as e:
                return {"parts": [{"type": "text", "text": str(e)}], "error": True}
            r = srv.read_document(cfg, person, q, doc)
            return {"parts": [{"type": "text", "text": str(r.get("answer") or "")}], "brain": r.get("brain"), "seconds": r.get("seconds")}
        if image:
            r = srv.see(cfg, person, image["data"], q or "What is this?", "eyes")
            return {"parts": [{"type": "text", "text": r.get("answer") or ""}], "brain": r.get("brain"), "seconds": r.get("seconds")}
        r = srv.ask(cfg, person, q)
    except ValueError as e:
        return {"parts": [{"type": "text", "text": str(e)}], "error": True}
    except Exception as e:  # noqa: BLE001 - brain down, index problem: say so in the conversation
        traceback.print_exc()
        return {"parts": [{"type": "text", "text": f"I couldn't answer that just now, sir ({str(e)[:160]})."}], "error": True}
    action = r.get("action") if isinstance(r.get("action"), dict) and r["action"].get("type") == "confirm" else None
    return {"parts": [{"type": "text", "text": str(r.get("answer") or "")}], "brain": r.get("brain"),
            "seconds": r.get("seconds"), "action": action,
            "links": [l for l in (r.get("links") or []) if isinstance(l, dict)][:6],
            "files": [str(f) for f in (r.get("files") or [])][:6]}


STALE = "That question isn't waiting for an answer any more, sir, so nothing has been done. Ask me again if you still want it."


def still_waiting(person, mid):
    """Is message `mid` the yes/no question that a "yes" would answer right now? Not when it is older than the hub waits,
    nor when something was asked or answered after it (a notification's button can be pressed much later)."""
    with _LOCK:
        msgs = list(_log(person)["msgs"])
    for m in reversed(msgs):
        if m["id"] == mid:
            a = m.get("action") or {}
            return bool(a) and (time.time() < float(a["until"]) if a.get("until") else time.time() - float(m.get("created") or 0) < ANSWER_WITHIN)
        if m["role"] == "user" or m.get("reply_to") or m.get("action"):
            return False
    return False


OPEN_APP = "I need that yes from the app itself, sir: anyone can talk to a locked phone. Open Hearth and tap Yes."


def from_a_locked_phone(cid):
    """Siri and the Home Screen widget work on a locked iPhone, so whoever holds it may be talking (the app names them in client_id)."""
    return str(cid or "").startswith(("ios-siri-", "ios-widget-"))


BUSY = "Something else is waiting for your yes or no first, sir, so nothing has been done. Answer that, then tap this one again."


def from_a_child(cfg, person, mid, parts):
    """2.5.1: message `mid` is a child's question to a grown-up (kid_link.py). It waits a quarter of an hour, and somebody else may have answered it. -> what to answer, or None"""
    m, kids = _find(person, int(mid[1:])), sys.modules.get("kid_link")
    if not m or m.get("source") != "family" or not m.get("action") or not kids:
        return None
    return kids.tapped(cfg, person, mid, " ".join(p.get("text") or "" for p in parts if p.get("type") == "text"))


def from_a_call(cfg, person, mid, parts, cid):
    """2.3.0: message `mid` is a question that a phone call left behind (call_report.py). It waits a day, not five minutes, whatever was said since, so its
    own list says whether it still stands. -> None: no such question; "": go on, a yes or no will find it; else what to answer instead."""
    m = _find(person, int(mid[1:]))
    if not m or m.get("source") != "call" or not m.get("action"):
        return None
    calls = sys.modules.get("call_report")
    tool = calls.waits(mid) if calls else None
    if not tool:
        return STALE
    text = name_link.lead(" ".join(str(p.get("text") or "") for p in parts if p.get("type") == "text"))
    yes = bool(tools.YES_RE.search(text)) and not tools.is_no(text)
    if yes and from_a_locked_phone(cid):
        return OPEN_APP
    now = tools.pending_for(person)
    if now and now["name"] != tool:
        return BUSY
    if not now and (yes or tools.is_no(text)):               # it was asked more than five minutes ago: put it up again, for this answer
        r = tools.run(cfg, person, tool, {}, ask=True)
        if not r.get("needs_confirmation"):
            return str(r.get("error") or STALE)
    return ""


def approves(person, parts):
    """Does this message say yes to something that is waiting? (2.0.3: questions are fine from there, a yes is not)"""
    text = " ".join(str(p.get("text") or "") for p in parts if p.get("type") == "text")
    return bool(tools.pending_for(person)) and bool(tools.YES_RE.search(name_link.lead(text))) and not tools.is_no(text)


def turn(cfg, person, payload, on_ack=None):
    """Store the user's message, answer it, store the answer. -> (user message, reply message, was it a repeat?)"""
    parts = clean_parts(payload)
    answers = str(payload.get("answers") or "")
    if answers and not re.match(r"^m\d{1,12}$", answers):
        raise BadMessage("answers: the id of the question this yes or no is for")
    cid = str(payload.get("client_id") or "")
    if cid and not _ID_RE.match(cid):
        raise BadMessage("client_id: 8 to 80 letters, digits, . _ : -")
    slug = _slug(person)
    if cid:
        with _LOCK:
            seq = _log(person)["by_client"].get(cid)
            waiting = _RUNNING.get((slug, cid))
            if seq is None and waiting is None:
                _RUNNING[(slug, cid)] = threading.Event()
        if waiting is not None:
            waiting.wait(330)                                 # the first copy of this message is still being answered
            with _LOCK:
                seq = _log(person)["by_client"].get(cid)
        if seq is not None:
            user = _find(person, seq)
            reply = next((m for m in _log(person)["msgs"] if m.get("reply_to") == f"m{seq}"), None)
            if user and on_ack:
                on_ack(user)
            return user, reply, True
    try:
        instead = from_a_call(cfg, person, answers, parts, cid) if answers else None
        ok = not answers or (still_waiting(person, answers) if instead is None else not instead)
        child = bool(answers) and not from_a_locked_phone(cid)
        user = _append(person, "user", parts, "app", client_id=cid or None)
        if on_ack:
            on_ack(user)
        said = from_a_child(cfg, person, answers, parts) if child else None
        if said:
            a = {"parts": [{"type": "text", "text": _fit(said)}]}
        elif ok and from_a_locked_phone(cid) and approves(person, parts):
            a = {"parts": [{"type": "text", "text": _fit(OPEN_APP)}]}
        else:
            a = answer(cfg, person, parts) if ok else {"parts": [{"type": "text", "text": _fit(instead or STALE)}]}
        reply = _append(person, "assistant", a.pop("parts"), "app", reply_to=user["id"], **a)
        return user, reply, False
    finally:
        if cid:
            with _LOCK:
                ev = _RUNNING.pop((slug, cid), None)
            if ev:
                ev.set()


# ---------------------------------------------------------------------------------------------- speech
SPEECH_CHUNK = 420                           # characters per chunk: under the voice's cap, short enough to start quickly


def speakable(text):
    """The words worth saying aloud: no web addresses, code, markdown marks or raw data (those are for the screen)."""
    t = str(text or "").replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"')
    t = re.sub(r"```.*?```", " ", t, flags=re.S)
    t = re.sub(r"\{\s*\"[^{}]*(?:\{[^{}]*\}[^{}]*)*\}", " ", t)
    t = re.sub(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", "", t, flags=re.I)
    t = re.sub(r"\[([^\]]+)\]\((?:https?://)[^)]+\)", r"\1", t)          # [words](link) -> words
    t = re.sub(r"https?://\S+|www\.\S+", "", t)
    t = re.sub(r"\[W\d+\]", "", t)                                     # source marks
    t = re.sub(r"^[ \t]*(?:[-*•]|\d+[.)])\s+", "", t, flags=re.M)          # list bullets
    t = re.sub(r"[*_`#>|]+", "", t)
    t = re.sub(r"(?<!\s)\s*\n\s*", ". ", t.strip())
    t = re.sub(r"([.!?:;,])\s*\.(?=\s|$)", r"\1", t)                    # "word:. " left by joining lines
    return re.sub(r"\s{2,}", " ", t).strip()


def speech_chunks(text, size=SPEECH_CHUNK):
    """Speakable text cut at sentence ends (then commas, then spaces) into pieces the voice takes in one request."""
    t = speakable(text)
    out = []
    while t:
        if len(t) <= size:
            out.append(t)
            break
        cut = max(t.rfind(m, 0, size) for m in (". ", "! ", "? "))
        if cut < size * 0.4:
            cut = max(t.rfind(m, 0, size) for m in ("; ", ", ", ": "))
        if cut < size * 0.4:
            cut = t.rfind(" ", 0, size) - 1
        if cut < 1:
            cut = size - 1
        out.append(t[:cut + 1].strip())
        t = t[cut + 1:].strip()
    return [c for c in out if c][:40]


def _speech(handler, cfg, person, payload):
    srv = _srv()
    if payload.get("message") is not None:
        mid = str(payload.get("message") or "")
        m = _find(person, int(mid[1:])) if re.match(r"^m\d{1,12}$", mid) else None
        if not m:
            return handler.send_json(404, {"error": "no such message in this conversation"})
        text = " ".join(p.get("text", "") for p in m["parts"] if p.get("type") == "text")
    else:
        text = str(payload.get("text") or "")[:TEXT_MAX]
    chunks = speech_chunks(text)
    if not chunks:
        return handler.send_json(422, {"error": "there is nothing to say in that", "chunks": 0})
    try:
        i = int(payload.get("chunk") or 0)
    except (TypeError, ValueError):
        i = -1
    if not 0 <= i < len(chunks):
        return handler.send_json(416, {"error": "no such chunk", "chunks": len(chunks)})
    voices = getattr(srv, "VOICES", {}) or {}
    try:
        mode = srv.get_state(cfg, person).get("voice")
    except Exception:  # noqa: BLE001
        mode = None
    bay = voices.get(mode) or voices.get(cfg.get("mode"))
    if bay is None:
        return handler.send_json(503, {"error": "this Jarvis has no voice set up", "fallback": "device", "chunks": len(chunks)})
    try:
        fl = sys.modules.get("faces_link")
        audio, hit = (fl.voice_for(bay, person) if fl else bay).speak(chunks[i])
    except ValueError as e:
        return handler.send_json(422, {"error": str(e), "chunks": len(chunks)})
    except Exception as e:  # noqa: BLE001 - the voice server is down or busy: the phone's own voice takes over
        return handler.send_json(503, {"error": str(e)[:200], "fallback": "device", "chunks": len(chunks)})
    handler.send_response(200)
    handler.send_header("Content-Type", "audio/wav")
    handler.send_header("Content-Length", str(len(audio)))
    handler.send_header("X-Jarvis-Chunks", str(len(chunks)))
    handler.send_header("X-Jarvis-Chunk", str(i))
    handler.send_header("X-Jarvis-Cache", "hit" if hit else "miss")
    handler.end_headers()
    handler.wfile.write(audio)
    return True


# ---------------------------------------------------------------------------------------------- devices
def _devices():
    d = tools.load_json(os.path.join("app", "devices.json"), [])
    return d if isinstance(d, list) else []


def _save_devices(devs):
    _dir()
    tools.save_json(os.path.join("app", "devices.json"), devs, private=True)


def devices(person):
    return [d for d in _devices() if d.get("person") == _slug(person)]


def _public_device(d):
    return {"device_id": d["device_id"], "platform": d["platform"], "environment": d.get("environment"), "name": d.get("name"),
            "app_version": d.get("app_version"), "added": d.get("added"), "seen": d.get("seen"),
            "token": (d.get("token") or "")[:8] + "…"}


def register_device(person, p, session=""):
    did, token = str(p.get("device_id") or ""), str(p.get("token") or "").strip()
    platform = str(p.get("platform") or "ios").lower()
    if not _ID_RE.match(did):
        raise BadMessage("device_id: 8 to 80 letters, digits, . _ : - (the app makes one and keeps it)")
    if platform not in PLATFORMS:
        raise BadMessage(f"this Jarvis sends notifications to: {', '.join(PLATFORMS)}")
    if platform == "ios" and not _TOKEN_RE.match(token):
        raise BadMessage("token: the device's push token in hex")
    if platform == "android" and not fcm.DEVICE_RE.match(token):
        raise BadMessage("token: the phone's Firebase registration token")
    if platform == "ios":
        token = token.lower()                     # Apple's are hex; Google's are case-sensitive and kept as sent
    env = "sandbox" if str(p.get("environment") or "").lower() in ("sandbox", "development") else "production"
    now = time.time()
    with _LOCK:
        devs = _devices()
        old = next((d for d in devs if d.get("device_id") == did and d.get("person") == _slug(person)), None)
        # a token belongs to one phone and one person: a phone handed to someone else stops getting the first person's news
        devs = [d for d in devs if d is not old and str(d.get("token") or "") != token]
        dev = {"device_id": did, "person": _slug(person), "platform": platform, "token": token, "environment": env,
               "name": str(p.get("name") or ("Android phone" if platform == "android" else "iPhone"))[:60], "app_version": str(p.get("app_version") or "")[:20],
               "added": (old or {}).get("added") or now, "seen": now}
        if session:
            dev["session"] = session                 # which sign-in registered it: signed out there, it gets nothing more
        devs.append(dev)
        _save_devices(devs[-200:])
    return dev


def signed_out(session):
    """The front door signed a phone out ("*": all of them). It hears nothing more from Jarvis. A phone registered before
    2.0.3 has no sign-in noted yet (it gets one the next time its app opens): those go too, since one of them may be it, and
    a phone that is still signed in registers again by itself."""
    with _LOCK:
        devs = _devices()
        keep = [d for d in devs if session != "*" and d.get("session") and d["session"] != session]
        if len(keep) != len(devs):
            _save_devices(keep)
        return len(devs) - len(keep)


def remove_device(person, did=None, token=None):
    with _LOCK:
        devs = _devices()
        keep = [d for d in devs if not (d.get("person") == _slug(person) and
                                        ((did and d.get("device_id") == did) or (token and d.get("token") == token)))]
        if len(keep) != len(devs):
            _save_devices(keep)
        return len(devs) - len(keep)


# ---------------------------------------------------------------------------------------------- the notifier
def _fit(text):
    """In this person's form of address (address_link, 1.11.0)."""
    try:
        import address_link
        return address_link.fit(str(text), cfg=STATE.get("cfg"))
    except Exception:  # noqa: BLE001
        return text


SENDERS = {"ios": apns, "android": fcm}         # platform -> the module that reaches it (send, settings, problems)


def sender_for(cfg, platform):
    """The platform's own keys when this hub has them (app.apns / app.fcm), else the push relay (1.21.0), else None."""
    m = SENDERS.get(platform)
    if m and m.settings(cfg):
        return m
    if pushrelay.settings(cfg):
        return pushrelay
    return None


def senders_on(cfg):
    return [p for p in SENDERS if sender_for(cfg, p)]


def push_ready(cfg, person=None):
    on = senders_on(cfg)
    if not on:
        return False
    return person is None or any(d.get("platform", "ios") in on for d in devices(person))


def shows_itself(d):
    """An Android app from 1.1 on shows the hub's notifications itself (with Yes and No, and opening the right message). An
    older one would show nothing for such a ping, so it still gets one that Android shows by itself."""
    m = re.match(r"^(\d{1,4})\.(\d{1,4})", str(d.get("app_version") or ""))
    return d.get("platform") == "android" and bool(m) and (int(m.group(1)), int(m.group(2))) >= (1, 1)


def push(cfg, person, body, title="Jarvis", message=None, category=None, only=None):
    """A notification to every phone this person registered (or just device_id `only`). -> how many Apple accepted.
    A phone Apple no longer knows is forgotten. Never raises."""
    body = _fit(body)
    sent = 0
    for d in devices(person):
        if only and d["device_id"] != only:
            continue
        data = {"jarvis": {"v": API, "message": message["id"], "seq": message["seq"]}} if message else {"jarvis": {"v": API}}
        try:
            m = sender_for(cfg, d.get("platform", "ios"))
            if not m:
                continue                                         # nothing set up that reaches this kind of phone
            alert, quiet = {"title": str(title)[:120], "body": str(body)[:1500]}, {}
            if m is fcm and shows_itself(d):                   # 1.27.0: the words go as data and the app shows them
                words = alert["body"]
                while len(words.encode("utf-8")) > 2400:       # (Google's limit is 4 KB for everything)
                    words = words[: int(len(words) * 0.8)].rstrip() + "…"
                data = dict(data, title=alert["title"], body=words)
                quiet = {"silent": True}
            r = m.send(cfg, d, alert, data=data, category=category, thread="jarvis", **quiet)
        except Exception as e:  # noqa: BLE001
            traceback.print_exc()
            r = {"ok": False, "gone": False, "reason": str(e)[:160]}
        if r.get("ok"):
            sent += 1
            STATE["sent"] += 1
            STATE["sent_at"] = time.time()
        else:
            STATE["failed"] += 1
            STATE["failed_at"] = time.time()
            STATE["last_error"] = f"{d.get('name')}: {r.get('reason')}"
            sys.stderr.write(f"[app] push to {d.get('name')} failed: {r.get('reason')}\n")
            if r.get("gone"):
                remove_device(person, token=d.get("token"))
    return sent


def post(cfg, person, text, title="Jarvis", source="jarvis", notify=True, category=None, action=None, kept=None, links=None, downloads=None):
    """Jarvis says something first: it joins the conversation and (when a phone is registered) arrives as a
    notification. -> (message, phones reached). action: a yes/no question, as in an answer. kept(id): called before any phone is told."""
    text = _fit(text)
    m = _append(person, "assistant", [{"type": "text", "text": str(text)[:TEXT_MAX]}], source, title=title if title != "Jarvis" else None, **({"action": action} if action else {}), **({"links": links} if links else {}), **({"downloads": downloads} if downloads else {}))
    if kept:
        kept(m["id"])
    n = push(cfg, person, text, title, message=m, category=category) if notify and push_ready(cfg, person) else 0
    return m, n


def _reminder(cfg, job):
    """Reminders on the "notify" channel. It is always written into this person's conversation (2.1.1: the Mac app and the page show it there), and
    goes to the Jarvis app on their phone; when no phone was reached: the Home Assistant app, else a text, whichever they have."""
    person = job.get("for") or _owner(cfg) or next((str(p) for p in cfg.get("people") or [] if p), None)
    if person:
        timer = job.get("kind") == "timer"
        _, n = post(cfg, person, ("⏲ " if timer else "⏰ ") + str(job.get("message") or "Your reminder, sir."),
                    "Timer" if timer else "Reminder", source="reminder")
        if n:
            return
    for how in (STATE.get("prev_notify"), tools.SENDERS.get("text")):
        if how:
            try:
                return how(cfg, job)
            except Exception as e:  # noqa: BLE001  (this person has no phone there: the next one)
                sys.stderr.write(f"[app] reminder for {person}: {str(e)[:160]}\n")
    if person:                                 # no phone reachable and no other channel: it is still in the conversation
        sys.stderr.write(f"[app] reminder for {person} kept in the conversation only (no phone reached)\n")


def reaches(cfg, person):
    """How a reminder on the "notify" channel gets to this person now: "phone", "text", or None (it is kept in the conversation)."""
    if (push_ready(cfg, person) and person) or tools.SENDERS.get("notify") not in (None, _reminder):
        return "phone"
    if STATE.get("prev_notify"):
        n = sys.modules.get("notify_link")
        if n is None or str(person).lower() in {str(k).lower() for k in n.targets(cfg)}:
            return "phone"
    return "text" if tools.SENDERS.get("text") else None


def _owner(cfg):
    return str((cfg.get("owner") or {}).get("name") or "") or None


def _notify_app(cfg, person, a):
    text = str(a.get("message") or "").strip()
    if not text:
        raise tools.ToolError("there is nothing to send")
    m, n = post(cfg, person, text, str(a.get("title") or "Jarvis")[:80])
    if not n:
        raise tools.ToolError(STATE.get("last_error") or "no phone with the Jarvis app is registered")
    return {"ok": True, "say": "It's in your Jarvis app, sir."}


tools.register("notify_app", "Send a note to sir's own phone through the Jarvis app (a summary, a list, something to read later).",
               {"message": {"type": "string", "required": True}, "title": {"type": "string"}}, "act", _notify_app,
               available=lambda cfg: push_ready(cfg, _owner(cfg)) if _owner(cfg) else push_ready(cfg) and bool(_devices()),
               group="phone")


def boot(cfg):
    STATE["cfg"] = cfg
    if cfg.get("demo") and _owner(cfg) and not _log(_owner(cfg))["msgs"]:
        import demo_mode
        post(cfg, _owner(cfg), demo_mode.WELCOME, notify=False)
    if tools.SENDERS.get("notify") is not _reminder:
        STATE["prev_notify"] = tools.SENDERS.get("notify")       # the Home Assistant app, if set up: the fallback
    tools.SENDERS["notify"] = _reminder                # 2.1.1: always. With no phone at all it is kept in the conversation


def status(cfg):
    return {"api": API, "push": bool(senders_on(cfg)), "senders": senders_on(cfg), "devices": len(_devices()),
            "sent": STATE["sent"], "failed": STATE["failed"], "problems": apns.problems(cfg) + fcm.problems(cfg) + pushrelay.problems(cfg)}


# ---------------------------------------------------------------------------------------------- HTTP
NAME_DEFAULT = name_link.DEFAULT


def clean_name(typed):
    """An assistant's name as the app may show it: 1 to 24 letters, digits, spaces and . ' - ; else None."""
    return name_link.clean(typed)


def assistant_name(cfg):
    """What this household calls its assistant ("app" -> "name"), for the app's header. Jarvis unless set."""
    return name_link.name(cfg or {})


# The away-from-home key: one Cloudflare Access service token for the household's phones ("app" -> "outside_token").
# A phone that is signed in and at home collects it here, so nobody types a 64-character secret into a phone.
_CF_ID_RE = re.compile(r"^[0-9a-f]{16,64}\.access$")
# A Client Secret comes in two shapes: Cloudflare's newer "cfast_" + 48 letters and digits (capitals matter: it is
# kept exactly as pasted), and the older 64 characters of 0-9 and a-f.
_CF_SECRET_RE = re.compile(r"^(?:cfast_[A-Za-z0-9_-]{20,200}|[0-9a-fA-F]{32,128})$")
_CF_SECRET_EXACT_RE = re.compile(r"^(?:cfast_[A-Za-z0-9]{48}|[0-9a-fA-F]{64})$")


def clean_outside_id(typed, exact=False):
    """exact: the length Cloudflare gives today (32 characters before .access), which is what catches a paste cut short."""
    t = re.sub(r"\s+", "", str(typed or "")).lower()
    return t if _CF_ID_RE.match(t) and (not exact or len(t) == 32 + len(".access")) else None


def clean_outside_secret(typed, exact=False):
    """The secret exactly as pasted, less any spaces or line breaks around or inside it. Never lower-cased."""
    t = re.sub(r"\s+", "", str(typed or ""))
    return t if (_CF_SECRET_EXACT_RE if exact else _CF_SECRET_RE).match(t) else None


def outside_token(cfg):
    """{"client_id", "client_secret"} when both are set and look like a Cloudflare service token, else None."""
    b = ((cfg or {}).get("app") or {}).get("outside_token")
    if not isinstance(b, dict):
        return None
    cid, secret = clean_outside_id(b.get("client_id")), clean_outside_secret(b.get("client_secret"))
    return {"client_id": cid, "client_secret": secret} if cid and secret else None


def outside_token_problems(cfg):
    """Plain words for preflight: [] when the block is absent (off) or usable. Never the values themselves."""
    b = ((cfg or {}).get("app") or {}).get("outside_token")
    if not b:
        return []
    if not isinstance(b, dict):
        return ["app.outside_token must be an object with client_id and client_secret"]
    out = []
    if not clean_outside_id(b.get("client_id")):
        out.append("app.outside_token.client_id must be the service token's Client ID (it ends in .access)")
    if not clean_outside_secret(b.get("client_secret")):
        out.append("app.outside_token.client_secret must be the service token's Client Secret (it starts with cfast_, or is 64 of 0-9 and a-f)")
    return out


def from_outside(handler, cfg):
    """True when THIS request came in through Cloudflare Access. The server knows (it checked the token itself, or the
    family front door did and said so beside its own secret); nothing a phone sends is believed here."""
    via = getattr(handler, "via_access", None)
    if callable(via):
        return bool(via(bool(((cfg or {}).get("server") or {}).get("door_secret"))))
    return bool(str(handler.headers.get("X-Jarvis-Access") or "").strip())


def signed_hub(cfg):
    """True behind the family's front door, where every request comes from somebody who signed in. Without it any device in the
    house could collect the key (2.0.3), so there it is typed into the phone by hand."""
    return bool(((cfg or {}).get("server") or {}).get("door_secret"))


def _outside_token(handler, cfg):
    key = outside_token(cfg)
    if not key:
        return handler.send_json(404, {"error": "no away-from-home key is set on this Jarvis (sudo ./deploy/install.sh --outside-token)"})
    if not signed_hub(cfg):
        return handler.send_json(403, {"error": "this Jarvis has no sign-in, so it can't tell who is asking: type the key into the app once"})
    if from_outside(handler, cfg):
        return handler.send_json(403, {"error": "the away-from-home key is handed over on the home network only"})
    return handler.send_json(200, key)


# Outside AI services the app names on its "Before you start" screen (features.ai, 1.20.0). Known hosts get the
# company's name; any other address off the home network is named by its host.
AI_HOSTS = {"api.anthropic.com": "Anthropic (Claude)", "api.openai.com": "OpenAI (ChatGPT)",
            "generativelanguage.googleapis.com": "Google (Gemini)", "aiplatform.googleapis.com": "Google (Gemini)",
            "api.x.ai": "xAI (Grok)", "api.deepseek.com": "DeepSeek", "openrouter.ai": "OpenRouter",
            "api.mistral.ai": "Mistral", "api.groq.com": "Groq", "api.together.xyz": "Together AI",
            "api.fireworks.ai": "Fireworks AI", "api.perplexity.ai": "Perplexity", "api.cohere.com": "Cohere"}
ROUTER_WORDS = ("litellm", "router", "openrouter", "one-api", "portkey")
ROUTER_NOTE = "Other AI services behind this hub's model router (ask whoever runs the hub)"


def _placeholder_key(key):
    key = str(key or "")
    return key.startswith("PUT-")


def ai_services(cfg):
    """The outside AI services this hub may send a message to, for the app to name before it sends anything.
    config app.ai (a list) says it outright and wins. Otherwise: nothing while network.models_lan_only is not false
    (languard keeps every brain on the LAN), else each cloud brain with a real key, OpenAI when the Workshop's photo
    key is set, and a line for a LAN model router, which may pass messages on to services the hub can't see.
    An empty list means the app may say "nothing leaves home", so when in doubt a name is added, never dropped."""
    told = (cfg.get("app") or {}).get("ai")
    if isinstance(told, list):
        return [str(x).strip() for x in told if str(x).strip()]
    import brainstream
    lan_only = (cfg.get("network") or {}).get("models_lan_only", True) is not False
    out, router = [], False
    brains = cfg.get("brains") or {}
    for b in brains.values():
        if not isinstance(b, dict) or not b.get("base_url"):
            continue
        key = b.get("api_key")
        if isinstance(key, str) and key.startswith("same-as:"):
            key = (brains.get(key[8:]) or {}).get("api_key")
        words = " ".join(str(b.get(k) or "") for k in ("label", "note", "base_url")).lower()
        host = (urllib.parse.urlparse(str(b["base_url"])).hostname or "").lower()
        cloud = b.get("api") == "anthropic" or host in AI_HOSTS or brainstream.is_cloud(b)
        if not cloud:
            router = router or any(w in words for w in ROUTER_WORDS) or host.startswith("litellm")
            continue
        if lan_only or _placeholder_key(key) or (not key and b.get("api") == "anthropic"):
            continue                                  # switched off, or no key typed in: never used
        name = "Anthropic (Claude)" if b.get("api") == "anthropic" else AI_HOSTS.get(host, host)
        if name and name not in out:
            out.append(name)
    oa = (cfg.get("openai") or {}).get("api_key")
    if not lan_only and oa and not _placeholder_key(oa) and "OpenAI (ChatGPT)" not in out:
        out.append("OpenAI (ChatGPT)")
    if router:
        out.append(ROUTER_NOTE)
    return out


MAKERS = {"lab": "simulate", "bench": "design_part", "film": "cinematic_shot", "workshop": "workshop_build"}


def makers(cfg):
    """What this person can have made (2.5.1). It is asked for in words, like everything; the answer's link opens the page that shows it."""
    out = []
    for name, tool in MAKERS.items():
        t = tools.TOOLS.get(tool)
        try:
            if t and (not tools.limited(cfg, t) or tools.may_ask(cfg, t)) and t["available"](cfg):
                out.append(name)
        except Exception:  # noqa: BLE001 - one that can't say is left out
            pass
    return out


def features(cfg):
    s = apns.settings(cfg)
    return {"parts": list(PARTS), "stream": True, "live": (cfg.get("app") or {}).get("live") is not False, "confirm": True, "history": True,
            "speech": bool(getattr(_srv(), "VOICES", None)),
            "push": {"apns": bool(s), "bundle_id": s["bundle_id"] if s else None, "fcm": bool(fcm.settings(cfg)),
                     "relay": bool(pushrelay.settings(cfg))},
            "outside_token": bool(outside_token(cfg)) and signed_hub(cfg), "ai": ai_services(cfg),
            "lists": _lists_mod(cfg) is not None, "timers": True, "answers": True, "look": "faces_link" in sys.modules, "makers": makers(cfg), "ready": "ready_link" in sys.modules, "downloads": True, "file_mb": docs_text.MAX_BYTES // (1024 * 1024)}


# ---------------------------------------------------------------------------------------------- lists and timers (1.27.0)
def _lists_mod(cfg):
    """lists_link when this person may use their lists, else None."""
    m, t = sys.modules.get("lists_link"), tools.TOOLS.get("todo_show")
    return m if m is not None and t and not tools.limited(cfg, t) else None


def _one_list(cfg, kind):
    """One of the two lists as the app shows it. A place that can't be reached is said in words, never an empty list."""
    L = _lists_mod(cfg)
    out = {"kind": kind, "label": L.KIND_LABEL[kind].capitalize()}
    try:
        b, h = L.open_list(cfg, "shopping list" if kind == "shopping" else "")
        out.update(name=h["name"], where=L.LABEL[b.place], items=b.items(cfg, h)[:300], done=b.items(cfg, h, done=True)[-30:][::-1])
    except tools.ToolError as e:
        out["error"] = _fit(str(e))
    except Exception as e:  # noqa: BLE001 - Home Assistant or Google not answering
        traceback.print_exc()
        out["error"] = f"That list can't be reached right now ({e.__class__.__name__})."
    return out


def _lists(handler, cfg, person, method, payload):
    L = _lists_mod(cfg)
    if L is None:
        return handler.send_json(403, {"error": "lists aren't switched on for you"})
    if method == "GET":
        return handler.send_json(200, {"lists": [_one_list(cfg, k) for k in L.KINDS]})
    kind, action = str(payload.get("kind") or ""), str(payload.get("action") or "")
    if kind not in L.KINDS or action not in ("add", "done", "reopen", "remove"):
        raise BadMessage("kind is todo or shopping; action is add, done, reopen or remove")
    t = tools.TOOLS.get("todo_add" if action == "add" else "todo_done")
    if t and tools.limited(cfg, t):
        return handler.send_json(403, {"error": "you can look at your lists but not change them"})
    try:
        if action == "add":
            text = str(payload.get("text") or "").strip()
            if not text:
                raise BadMessage("what should go on the list?")
            L.todo_add(cfg, person, {"item": text, "list": "shopping list" if kind == "shopping" else ""})
        else:
            b, h = L.open_list(cfg, "shopping list" if kind == "shopping" else "")
            item = next((i for i in b.items(cfg, h, done=action == "reopen") + (b.items(cfg, h, done=True) if action == "remove" else [])
                         if i["id"] == str(payload.get("id") or "")), None)
            if item is None:                           # ticked off on another phone meanwhile: not an error, show it as it is
                return handler.send_json(200, {"list": _one_list(cfg, kind), "changed": False})
            if action == "remove":
                b.remove(cfg, h, item)
            else:
                b.mark(cfg, h, item, action == "done")
    except tools.ToolError as e:
        return handler.send_json(409, {"error": _fit(str(e))})
    except BadMessage:
        raise
    except Exception as e:  # noqa: BLE001
        traceback.print_exc()
        return handler.send_json(502, {"error": f"The list couldn't be changed right now ({e.__class__.__name__}). Nothing was lost: try again."})
    return handler.send_json(200, {"list": _one_list(cfg, kind), "changed": True})


def _timers(person):
    now = time.time()
    mine = [j for j in tools.load_json("schedule.json", []) if isinstance(j, dict) and j.get("kind") == "timer" and j.get("at", 0) > now
            and _slug(j.get("for") or person) == _slug(person)]
    return {"timers": [{"id": j["id"], "label": j.get("label") or "", "started": round(j.get("created") or now, 3), "ends": round(j["at"], 3)}
                       for j in sorted(mine, key=lambda j: j["at"])][:20], "now": round(now, 3)}


def _hello(handler, cfg, person):
    srv = _srv()
    owner = cfg.get("owner") or {}
    out = {"api": API, "version": getattr(srv, "VERSION", None), "person": person,
           "role": owner.get("role") or "adult", "family": bool(owner.get("name")),
           "auth": "front door" if (cfg.get("server") or {}).get("door_secret") else "home network",
           "assistant": {"name": assistant_name(cfg)},
           "features": features(cfg), "latest": _log(person)["seq"], "time": round(time.time(), 3)}
    try:
        st = srv.get_state(cfg, person)
        out["brain"] = st.get("brain")
    except Exception:  # noqa: BLE001
        pass
    return handler.send_json(200, out)


def _sse(handler, event, obj):
    handler.wfile.write(f"event: {event}\ndata: {json.dumps(obj, ensure_ascii=False)}\n\n".encode("utf-8"))
    handler.wfile.flush()


def _post_message(handler, cfg, person, payload):
    stream = "text/event-stream" in str(handler.headers.get("Accept") or "")
    if not stream:
        try:
            user, reply, repeat = turn(cfg, person, payload)
        except BadMessage as e:
            return handler.send_json(422, {"error": str(e), "parts": list(PARTS)})
        try:
            return handler.send_json(200, {"user": _public(user), "reply": _public(reply) if reply else None, "repeat": repeat})
        except (BrokenPipeError, ConnectionResetError):
            return _left(cfg, person, reply, repeat)
    try:
        clean_parts(payload)                                 # refuse a bad message before the stream starts
    except BadMessage as e:
        return handler.send_json(422, {"error": str(e), "parts": list(PARTS)})
    handler.send_response(200)
    handler.send_header("Content-Type", "text/event-stream; charset=utf-8")
    handler.send_header("X-Accel-Buffering", "no")           # (nginx / NPMPlus: pass events on as they come)
    handler.send_header("Connection", "close")
    handler.end_headers()
    handler.close_connection = True
    box, gone = {}, threading.Event()
    wlock = threading.Lock()
    shown = {"n": 0}

    def emit(event, obj):
        if gone.is_set():
            return
        try:
            with wlock:
                _sse(handler, event, obj)
        except (BrokenPipeError, ConnectionResetError, OSError):
            gone.set()

    def live(kind, text):
        """The answer while it is being written (server.Live): words, or "take back what was shown"."""
        if kind == "delta":
            shown["n"] += 1
            emit("delta", {"text": text})
        else:
            shown["n"] = 0
            emit("reset", {})

    def work():
        turn_local = getattr(_srv(), "TURN", None)
        try:
            if turn_local is not None:
                turn_local.sink = live
            box["user"], box["reply"], box["repeat"] = turn(cfg, person, payload, on_ack=lambda u: emit("ack", {"user": _public(u)}))
        except Exception as e:  # noqa: BLE001
            traceback.print_exc()
            box["error"] = str(e)[:200]
        finally:
            if turn_local is not None:
                turn_local.sink = None

    t = threading.Thread(target=work, daemon=True, name="app: turn")
    t0 = time.time()
    t.start()
    while t.is_alive():
        t.join(10)
        if t.is_alive():
            emit("working", {"seconds": round(time.time() - t0)})     # keeps proxies from closing a slow turn
    if box.get("error") or not box.get("reply"):
        emit("error", {"error": box.get("error") or "no answer"})
        return True
    reply = box["reply"]
    text = "".join(p.get("text", "") for p in reply["parts"] if p.get("type") == "text")
    if not shown["n"]:                                        # (not shown while it was written: the whole of it now)
        emit("delta", {"id": reply["id"], "text": text})
    emit("done", {"user": _public(box["user"]), "reply": _public(reply), "repeat": box["repeat"]})
    if gone.is_set():
        _left(cfg, person, reply, box["repeat"])
    return True


def _left(cfg, person, reply, repeat):
    """The phone hung up before the answer got there: it is in the conversation; tell the phone."""
    if reply and not repeat and push_ready(cfg, person):
        text = "".join(p.get("text", "") for p in reply["parts"] if p.get("type") == "text")
        push(cfg, person, text, message=reply, category="JARVIS_CONFIRM" if reply.get("action") else None)
    return True


def _look(handler, person, method, route, p):
    F = sys.modules.get("faces_link")
    if F is None:
        return handler.send_json(404, {"error": "no faces on this Jarvis"})
    if route != "/api/v1/look":
        got = F.picture(route.rsplit("/", 1)[1]) if method == "GET" else None
        if not got:
            return handler.send_json(404, {"error": "no such picture"})
        handler.send_response(200)
        handler.send_header("Content-Type", got[1])
        handler.send_header("Content-Length", str(len(got[0])))
        handler.send_header("Cache-Control", "private, max-age=604800")
        handler.end_headers()
        handler.wfile.write(got[0])
        return True
    now = F.app_look(person) if method == "GET" else F.app_change(person, p)
    return handler.send_json(200 if now else 422, now or {"error": "There is no such look."})


def handle(handler, method, path, payload):
    u = urllib.parse.urlsplit(path)
    route = u.path.rstrip("/")
    if not route.startswith("/api/v1"):
        return False
    cfg = handler.server.cfg
    srv = _srv()
    qs = urllib.parse.parse_qs(u.query)
    person = srv.clean_person((payload or {}).get("person") if method == "POST" else (qs.get("person") or [""])[0])

    def num(name):
        v = (qs.get(name) or [""])[0]
        return int(v) if v.isdigit() else None

    try:
        if route == "/api/v1/hello" and method == "GET":
            return _hello(handler, cfg, person) or True
        if route == "/api/v1/outside-token" and method == "GET":
            return _outside_token(handler, cfg) or True
        if route == "/api/v1/messages" and method == "GET":
            handler.send_json(200, history(person, after=num("after"), before=num("before"), limit=num("limit") or 50))
            return True
        if route.startswith("/api/v1/files/") and method == "GET":
            return _file(handler, person, route[len("/api/v1/files/"):]) or True
        if route == "/api/v1/messages" and method == "POST":
            return _post_message(handler, cfg, person, payload or {}) or True
        if route == "/api/v1/lists":
            return _lists(handler, cfg, person, method, payload or {}) or True
        if route == "/api/v1/look" or route.startswith("/api/v1/look/"):
            return _look(handler, person, method, route, payload or {}) or True
        if route == "/api/v1/timers" and method == "GET":
            handler.send_json(200, _timers(person))
            return True
        if route == "/api/v1/timers/cancel" and method == "POST":
            tid = str((payload or {}).get("id") or "")
            mine = {t["id"] for t in _timers(person)["timers"]}
            n = tools.unschedule(lambda j: j.get("id") == tid) if tid in mine else 0
            handler.send_json(200, dict(_timers(person), cancelled=n))
            return True
        if route == "/api/v1/devices" and method == "GET":
            seen, sid = devices(person), str(handler.headers.get("X-Jarvis-Session") or "")
            if cfg.get("demo"):                                  # strangers share that account: each sees only their own phone
                seen = [d for d in seen if sid and d.get("session") == sid]
            handler.send_json(200, {"devices": [_public_device(d) for d in seen], "push": features(cfg)["push"]})
            return True
        if route == "/api/v1/devices" and method == "POST":
            behind = bool((cfg.get("server") or {}).get("door_secret"))      # (believed only from the front door, which drops a client's own)
            sid = str(handler.headers.get("X-Jarvis-Session") or "") if behind else ""
            d = register_device(person, payload or {}, sid if re.fullmatch(r"[0-9a-f]{16}", sid) else "")
            handler.send_json(200, {"ok": True, "device": _public_device(d), "push": features(cfg)["push"]})
            return True
        if route == "/api/v1/devices/signed-out" and method == "POST":
            # from the front door itself, which says no session of its own; from someone signed in there is one: refused
            if not (cfg.get("server") or {}).get("door_secret") or handler.headers.get("X-Jarvis-Session"):
                handler.send_json(403, {"error": "the sign-in page does this"})
                return True
            sid = str((payload or {}).get("session") or "")
            handler.send_json(200, {"ok": True, "removed": signed_out(sid) if sid == "*" or re.fullmatch(r"[0-9a-f]{16}", sid) else 0})
            return True
        if route == "/api/v1/devices/remove" and method == "POST":
            handler.send_json(200, {"ok": True, "removed": remove_device(person, did=str((payload or {}).get("device_id") or "") or None)})
            return True
        if route == "/api/v1/speech" and method == "POST":
            return _speech(handler, cfg, person, payload or {}) or True
        if route == "/api/v1/push/test" and method == "POST":
            did = str((payload or {}).get("device_id") or "")
            if not senders_on(cfg):
                handler.send_json(409, {"ok": False, "error": "notifications are not set up on this Jarvis (app.apns, app.fcm or app.push_relay)",
                                        "problems": apns.problems(cfg) + fcm.problems(cfg) + pushrelay.problems(cfg)})
                return True
            d = next((d for d in devices(person) if d["device_id"] == did), None)
            if not d:
                handler.send_json(404, {"ok": False, "error": "that phone is not registered"})
                return True
            if d.get("platform", "ios") not in senders_on(cfg):
                which = "app.fcm" if d.get("platform") == "android" else "app.apns"
                handler.send_json(409, {"ok": False, "error": f"notifications for this phone are not set up on this Jarvis ({which})",
                                        "problems": apns.problems(cfg) + fcm.problems(cfg) + pushrelay.problems(cfg)})
                return True
            n = push(cfg, person, "Notifications are working, sir.", only=did)
            handler.send_json(200 if n else 502, {"ok": bool(n), "error": None if n else STATE.get("last_error")})
            return True
    except BadMessage as e:
        handler.send_json(422, {"error": str(e)})
        return True
    handler.send_json(404, {"error": "no such route in /api/v1", "api": API})
    return True
