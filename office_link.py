#!/usr/bin/env python3
"""OFFICE: a person's Google mail, calendar, sheets, documents and files, as tools for the assistant. Written for this project.

The sign-in is googlelink.py's: this module gets a function that returns a fresh access token, or None while Google is not connected.
googlelink.py also has everything that reaches OTHER people (sending mail, invitations), behind the confirm gate. Here nothing
leaves the account: mail is only ever written as a draft.

Each tool stands where its work is done: @tool(name, risk, what the brains are told, its fields). A tool's answer is what Google itself
reported (ids, times, links), or {"error": "..."}: nothing claims a success that Google did not confirm. Sheets and documents may be
named ("the leads sheet") or given by id.

Other files use connected(), execute(), TOOLS, and for the briefing and the phone brief_pack(), events(), unread(), search_mail(),
sheet_read() and draft().
"""
import base64
import datetime
import html
import json
import re
import secrets
import urllib.error
import urllib.parse
import urllib.request
from email.message import EmailMessage

import languard
import wordcut

MAIL = "https://gmail.googleapis.com/gmail/v1/users/me/"
CALENDAR = "https://www.googleapis.com/calendar/v3/calendars/primary/events"
DRIVE = "https://www.googleapis.com/{}drive/v3/files"
FILES, UPLOAD, TABLES = DRIVE.format(""), DRIVE.format("upload/"), "https://sheets.googleapis.com/v4/spreadsheets"
MAY_LEAD_TO = "googleusercontent.com", "googleapis.com"           # an export is a redirect; it may only end at Google
DOCUMENT, SPREADSHEET = "application/vnd.google-apps.document", "application/vnd.google-apps.spreadsheet"
NOT_CONNECTED = "Google is not connected"

_token = lambda: None  # noqa: E731 - init() puts the real one here


class Refused(Exception):
    """Google said no, or could not be reached. Its text is fit to be read out."""


def init(access_token):
    global _token
    _token = access_token
    print("  google: " + ("connected" if connected() else "not connected yet (say \"connect my Google account\")"), flush=True)


def connected():
    try:
        return bool(_token())
    except Exception:  # noqa: BLE001 - an expired sign-in is "not connected" to everybody who asks
        return False


# ---------------------------------------------------------------- one request
def _ask(method, url, params=None, body=None, kind="application/json", what=None, seconds=20):
    """-> the bytes of Google's answer. Raises Refused. body: a dict goes as JSON, bytes as they are."""
    try:
        key = _token()
    except Exception:  # noqa: BLE001
        key = None
    if not key:
        raise Refused(NOT_CONNECTED)
    if params:
        url += "?" + urllib.parse.urlencode(params, doseq=True)
    data = body if body is None or isinstance(body, bytes) else json.dumps(body).encode()
    req = urllib.request.Request(url, data=data, method=method, headers={"Authorization": f"Bearer {key}", "Content-Type": kind})
    try:
        with languard.open_cloud(req, seconds, reason="cloud: google " + (what or urllib.parse.urlsplit(url).hostname.split(".")[0]), follow=MAY_LEAD_TO) as r:
            return r.read()
    except urllib.error.HTTPError as e:
        why = e.read().decode("utf-8", "replace")
        try:
            why = json.loads(why)["error"]
            why = why.get("message") if isinstance(why, dict) else why
        except (ValueError, KeyError, TypeError):
            pass                                   # not one of Google's JSON errors: its first words will do
        raise Refused(f"Google answered {e.code}: {str(why or 'no reason given')[:160]}") from None
    except Exception as e:  # noqa: BLE001 - no network, refused by languard, a timeout
        raise Refused(f"Google could not be reached: {str(e)[:160]}") from None


def _json(method, url, params=None, body=None, **more):
    raw = _ask(method, url, params, body, **more)
    try:
        d = json.loads(raw) if raw else {}
    except ValueError:
        d = {}
    return d if isinstance(d, dict) else {}


TOOLS, _RUN = [], {}                               # what the brains see, and what runs


def _guarded(fn):
    """A refusal becomes {"error": ...}: callers and brains never see an exception for what Google said."""
    def inner(*a, **k):
        try:
            return fn(*a, **k)
        except Refused as e:
            return {"error": str(e)}
    inner.__doc__ = fn.__doc__
    return inner


PINNED = "_event"                                  # in a tool's arguments: the very thing somebody is asked about, never set by a brain


def tool(name, risk, does, /, *, pinned=False, **fields):
    """Offer a function to the brains. fields are its arguments with what each one is: "!" at the end makes it required, "#" a
    number, "[]" a list of texts. pinned: it runs on what was settled before the question (see settle_delete), not on the fields."""
    shapes = {"#": {"type": "integer"}, "[]": {"type": "array", "items": {"type": "string"}}, "": {"type": "string"}}
    props, needed = {}, [f for f, about in fields.items() if about.endswith("!")]
    for f, about in fields.items():
        about = about.rstrip("!")
        mark = next(k for k in shapes if about.endswith(k))
        props[f] = dict(shapes[mark], description=about.removesuffix(mark))

    def offer(fn):
        fn = _guarded(fn)
        schema = {"type": "object", "properties": props}
        TOOLS.append({"name": name, "risk": risk, "description": does, "input_schema": dict(schema, required=needed) if needed else schema})
        _RUN[name] = (lambda given: fn(given.get(PINNED))) if pinned else lambda given: fn(**{f: given[f] for f in fields if given.get(f) not in (None, "")})
        return fn
    return offer


def _pick(d, **names):
    """The parts of Google's answer worth telling, under our names for them; what it left out is left out."""
    return {ours: d[theirs] for ours, theirs in names.items() if d.get(theirs) not in (None, "")}


def _between(n, low, high, otherwise):
    try:
        return min(high, max(low, int(n or otherwise)))
    except (TypeError, ValueError):
        return otherwise


_part = lambda s: urllib.parse.quote(str(s), safe="")  # noqa: E731 - an id as one part of an address, whatever a brain put into it


# ---------------------------------------------------------------- mail
class Mail:
    """One message as Gmail sends it: its headers by name, whatever their case."""

    def __init__(self, mid, headers=None):
        how = {"format": "full"} if headers is None else {"format": "metadata", "metadataHeaders": headers}
        self.raw = _json("GET", MAIL + "messages/" + _part(mid), how)
        self.id, self.thread, self.payload = self.raw.get("id") or mid, self.raw.get("threadId"), self.raw.get("payload") or {}
        self.heads = {str(h.get("name")).lower(): h.get("value") or "" for h in reversed(self.payload.get("headers") or [])}      # the first of two wins

    def __getitem__(self, name):
        return self.heads.get(name.lower(), "")

    @property
    def subject(self):
        return self["Subject"] or "(no subject)"

    @property
    def sender(self):
        return re.sub(r"<[^>]*>", "", self["From"]).strip(' "') or self["From"]


@tool("gmail_search", "read", "Search the mail. Gives sender, subject and the first words of each message.",
      query="as in Gmail's search box: from:, subject:, newer_than:2d, words!", max="how many at most#")
def search_mail(query, max=None):  # noqa: A002 - the field's name
    rows, lost = [], None
    for hit in _json("GET", MAIL + "messages", {"q": query, "maxResults": _between(max, 1, 20, 8)}).get("messages") or []:
        try:
            m = Mail(hit["id"], ("From", "Subject"))
        except Refused as e:
            lost = e                               # one that was deleted in between must not cost the others
            continue
        rows.append({"id": m.id, "from": m.sender, "subject": m.subject, "snippet": html.unescape(m.raw.get("snippet") or "").strip()[:160]})
    if lost and not rows:                          # there is mail and none of it could be read: that is not "no mail"
        raise lost
    return {"messages": rows}


@tool("gmail_unread", "read", "Unread mail in the main inbox, without promotions and social mail. Use it for 'any new mail?' and 'check my email'.",
      max="how many at most, normally 8#")
def unread(max=None):  # noqa: A002
    return search_mail("in:inbox category:primary is:unread", max)


def _calm(text):
    """Never more than one empty line in a row."""
    return re.sub(r"\n(?:[^\S\n]*\n){2,}", "\n\n", text).strip()


def _parts(part):
    yield part
    for p in part.get("parts") or []:
        yield from _parts(p)


def _text_of(payload):
    """The words of a message: its plain text, else its HTML with the markup taken out."""
    texts = {}
    for p in _parts(payload):
        data, kind = (p.get("body") or {}).get("data"), p.get("mimeType")
        if data and kind in ("text/plain", "text/html") and kind not in texts:
            texts[kind] = base64.urlsafe_b64decode(data + "=" * (-len(data) % 4)).decode("utf-8", "replace")
    text = texts.get("text/plain")
    if not (text or "").strip():
        bare = re.sub(r"(?is)<(style|script)\b.*?</\1\s*>", " ", texts.get("text/html", ""))
        text = html.unescape(re.sub(r"<[^>]+>", " ", bare)).replace("\xa0", " ")
    return _calm(re.sub(r"[ \t]+", " ", text))


@tool("gmail_read", "read", "The whole text of one email.", id="its id, from gmail_unread or gmail_search!")
def _open_mail(id):  # noqa: A002
    m = Mail(id)
    return {"id": m.id, "from": m["From"], "to": m["To"], "date": m["Date"], "subject": m.subject, "body": _text_of(m.payload)[:4000]}


@tool("gmail_draft", "act", "Write an email as a DRAFT. It is not sent. The draft's id is the proof that it exists.",
      to="the address!", subject="the subject!", body="the text!", reply_to_id="the id of the email it answers")
def draft(to="", subject="", body="", reply_to_id=None):
    letter, where = EmailMessage(), {}
    if reply_to_id:                                # into the same conversation, for Gmail (threadId) and for everybody else (the headers)
        try:
            first = Mail(reply_to_id, ("Message-ID",))
            where = {"threadId": first.thread} if first.thread else {}
            ref = " ".join(first["Message-ID"].split())
            if ref:
                letter["In-Reply-To"] = letter["References"] = ref
        except Refused:
            pass                                   # the draft matters more than its place
    letter["To"], letter["Subject"] = (" ".join(str(x or "").split()) for x in (to, subject))       # one line each: a break would start another header
    letter.set_content(str(body or ""))
    made = _json("POST", MAIL + "drafts", body={"message": dict(where, raw=base64.urlsafe_b64encode(bytes(letter)).decode())})
    return {"draft_id": made.get("id", ""), "to": to, "subject": subject, "done": "a draft, not sent"}


# ---------------------------------------------------------------- calendar
WEEKDAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")


def _day(said):
    """'today', 'tomorrow', a weekday (the next one) or YYYY-MM-DD -> a date."""
    s, today = str(said or "today").strip().lower(), datetime.date.today()
    if s in ("today", "tonight"):
        return today
    if s == "tomorrow":
        return today + datetime.timedelta(days=1)
    if s in WEEKDAYS:
        return today + datetime.timedelta(days=(WEEKDAYS.index(s) - today.weekday()) % 7)
    try:
        return datetime.date.fromisoformat(s)
    except ValueError:
        raise Refused(f"I need a day as today, tomorrow, a weekday or YYYY-MM-DD, not '{said}'") from None


class Event:
    """An entry of the calendar. at: its start on this machine's clock, None when it lasts the whole day."""

    def __init__(self, d):
        self.id, self.title, self.place = d.get("id", ""), d.get("summary") or "(untitled)", (d.get("location") or "")[:80]
        self.start, self.end = d.get("start") or {}, d.get("end") or {}
        self.at = self._clock(self.start)

    @staticmethod
    def _clock(when):
        try:
            return datetime.datetime.fromisoformat(re.sub("Z$", "+00:00", when["dateTime"])).astimezone()
        except (KeyError, ValueError):
            return None

    @property
    def lasts(self):
        end = self._clock(self.end)
        return end - self.at if end and self.at else datetime.timedelta()

    @property
    def when(self):
        t = self.at
        return f"{t:%a %b} {t.day}, {t.hour % 12 or 12}:{t:%M %p}" if t else f"{self.start['date']} (all day)" if self.start.get("date") else ""

    def told(self, done=None):
        row = {"id": self.id, "title": self.title, "when": self.when}
        return dict(row, done=done) if done else dict(row, location=self.place, start=self.start.get("dateTime") or self.start.get("date", ""))


def _span(first, days, most):
    # midnight to midnight on this machine's clock, each with its own offset: the two may lie on either side of a clock change
    a, b = (datetime.datetime.combine(d, datetime.time()).astimezone().isoformat() for d in (first, first + datetime.timedelta(days=days)))
    got = _json("GET", CALENDAR, {"timeMin": a, "timeMax": b, "maxResults": most, "orderBy": "startTime", "singleEvents": "true"}).get("items") or []
    return [Event(d) for d in got if d.get("status") != "cancelled"]


@tool("gcal_events", "read", "What is on the calendar.", day="today (if left out), tomorrow, a weekday, or YYYY-MM-DD", days="how many days from there, 7 for a week#")
def events(day=None, days=None, most=15):
    return {"day": day or "today", "events": [e.told() for e in _span(_day(day), _between(days, 1, 31, 1), _between(most, 1, 50, 15))]}


@tool("gcal_add", "act", "Put something on the calendar.", text="one sentence with what and when, such as 'lunch with Sam tomorrow at 1pm'!")
def _add_event(text):                              # Google reads the sentence itself
    return Event(_json("POST", CALENDAR + "/quickAdd", {"text": str(text).strip()[:300]})).told("on the calendar")


def _event_called(said):
    """The event of today or tomorrow whose title shares the most words with what was said, and its address."""
    words = [w for w in wordcut.words(said, fold=False) if wordcut.long_enough(w)]
    score = lambda e: sum(w in e.title.lower() for w in words)  # noqa: E731
    best = max(_span(datetime.date.today(), 2, 25), key=score, default=None)
    if best is None or not score(best):
        raise Refused(f"there is no event today or tomorrow like '{said}'")
    return best, f"{CALENDAR}/{_part(best.id)}"


def _clock(said, day):
    """'8 pm', '8:30', 'tomorrow at 7' -> a moment on that day (or the day after). A bare 1 to 7 is meant for the evening."""
    m = re.search(r"\b(\d{1,2})(?::([0-5]\d))?\s*(?:([ap])\.?m\b)?", str(said or "").lower())
    hour = int(m.group(1)) if m else 99
    if m and m.group(3):
        hour = hour % 12 + (12 if m.group(3) == "p" else 0) if hour <= 12 else hour
    elif hour < 8:
        hour += 12
    if hour > 23:
        raise Refused(f"I can't read a time in '{said}'")
    if "tomorrow" in str(said).lower():
        day += datetime.timedelta(days=1)
    return datetime.datetime.combine(day, datetime.time(hour, int(m.group(2) or 0))).astimezone()


@tool("gcal_move", "act", "Give an event of today or tomorrow another time ('move dinner to 8'). It stays as long as it was.",
      query="words from its title!", new_time="such as '8 pm' or 'tomorrow at 7:30 pm'!")
def _move_event(query, new_time=""):
    e, address = _event_called(query)
    if e.at is None:
        raise Refused("that one lasts the whole day; delete it and add it again with a time")
    begin = _clock(new_time, e.at.date())
    times = {k: {"dateTime": t.isoformat()} for k, t in (("start", begin), ("end", begin + e.lasts))}
    return Event({"summary": e.title, **_json("PATCH", address, body=times)}).told("moved")


@tool("gcal_delete", "delete", "Take an event of today or tomorrow off the calendar.", pinned=True, query="words from its title!")
def _drop_event(event):
    """Only the event that was named in the question: words may fit two events, and the calendar may have changed since."""
    if not event:
        raise Refused("nobody was asked about that event yet")
    _ask("DELETE", f"{CALENDAR}/{_part(event['id'])}")
    return dict(event, done="deleted")


def settle_delete(args):
    """Before the question: which event is it? It is kept in the arguments, so that the question can name it and the yes is about it.
    -> None, or {"error": ...} when there is nothing to ask about."""
    args.pop(PINNED, None)                         # whatever a brain may have put there
    try:
        args[PINNED] = _event_called(args.get("query"))[0].told("found")
    except Refused as e:
        return {"error": str(e)}


def delete_question(args):
    e = args[PINNED]
    title = " ".join(e["title"].split())           # somebody else's invitation may have a long title, or one with line breaks
    return f"delete “{title[:80]}{'…' if len(title) > 80 else ''}” from your calendar ({e['when']})"


# ---------------------------------------------------------------- files
def _files(words, kind=None, most=3):
    """Files with these words in their name, the last changed first."""
    words = re.sub(r"(?=')", r"\\", str(words or "").replace("\\", "")).strip()       # inside quotes in Drive's own query language
    asks = [f"name contains '{words}'", "trashed=false"] + ([f"mimeType='{kind}'"] if kind else [])
    got = _json("GET", FILES, {"q": " and ".join(asks), "pageSize": most, "orderBy": "modifiedTime desc", "fields": "files(id,name,mimeType,modifiedTime,webViewLink)"})
    return got.get("files") or []


def _file_id(said, kind, what):
    """An id as it is (they are 44 letters long; a name with hyphens is not), else the newest file of that name."""
    said = str(said or "").strip()
    if re.fullmatch(r"[\w-]{40,}", said, re.A):
        return said
    for f in _files(said, kind, 1):
        return f["id"]
    raise Refused(f"there is no {what} with a name like '{said}'")


def _save(name, data, kind, becomes=None):
    """A file into Drive, in one request with its description. becomes: one of Google's own types, which Drive then turns it into."""
    edge, about = "part-" + secrets.token_hex(16), {"name": str(name)[:120]}
    if becomes:
        about["mimeType"] = becomes
    lines = [f"--{edge}", "Content-Type: application/json; charset=UTF-8", "", json.dumps(about), f"--{edge}", "Content-Type: " + "".join(kind.split()), "", ""]
    d = _json("POST", UPLOAD, {"uploadType": "multipart", "fields": "id,name,webViewLink"}, "\r\n".join(lines).encode() + data + f"\r\n--{edge}--\r\n".encode(),
              kind=f"multipart/related; boundary={edge}", what="drive upload", seconds=60)
    return dict(_pick(d, id="id", name="name", link="webViewLink"), done="saved in Drive")


@tool("gdrive_search", "read", "Find files in Google Drive by name. Gives the link to each.", query="words from the name!")
def _find_files(query):
    return {"files": [dict(_pick(f, id="id", name="name", link="webViewLink"), kind=str(f.get("mimeType", "file")).split(".")[-1], modified=str(f.get("modifiedTime", ""))[:10])
                      for f in _files(query, most=10)]}


@tool("gdrive_upload", "act", "Save a text as a file in Google Drive. Gives its link.", name="the file's name!", content="the text!", mime="its type; text/plain if left out")
def _upload(name="file", content="", mime="text/plain"):
    return _save(name, str(content).encode(), mime)


# ---------------------------------------------------------------- documents
_MARKUP = re.compile(r"</?(?:h[1-6]|p|div|span|br|hr|[ou]l|li|table|thead|tbody|t[rdh]|b|i|u|em|strong|a|img|blockquote|pre|code)(?:\s[^>]*)?/?>", re.I)


@tool("gdoc_create", "act", "Make a new Google document. Gives its link.", title="its name!", content="the text, plain or as simple HTML with h1, p, ul and table!")
def _new_document(title="Untitled document", content=""):
    text = str(content).strip()
    if not _MARKUP.search(text):                   # plain text: mark its paragraphs, or Drive runs them all together
        text = "".join(f"<p>{'<br>'.join(html.escape(p, quote=False).splitlines())}</p>" for p in re.split(r"\n\s*\n", text))
    return _save(title, text.encode(), "text/html", DOCUMENT)


@tool("gdoc_read", "read", "Read a Google document.", doc="the document's name, part of it, or its id!")
def _read_document(doc):
    did = _file_id(doc, DOCUMENT, "Google document")
    text = _ask("GET", f"{FILES}/{did}/export", {"mimeType": "text/plain"}, what="doc read", seconds=30).decode("utf-8", "replace")
    return {"doc_id": did, "body": _calm(text.replace("\r", ""))[:6000]}


# ---------------------------------------------------------------- sheets
_SHEET = "the spreadsheet's name, part of it, or its id!"


class Sheet:
    def __init__(self, said):
        self.id = _file_id(said, SPREADSHEET, "spreadsheet")

    def values(self, method, cells, rows=None, then=""):
        """Read cells, or write rows into them. "User entered": Google reads "3/4" and "=A1*2" as if somebody typed them."""
        writes = rows is not None
        return _json(method, f"{TABLES}/{self.id}/values/{urllib.parse.quote(str(cells), safe='!:')}{then}", {"valueInputOption": "USER_ENTERED"} if writes else None,
                     {"values": rows} if writes else None)


def _rows(values, most):
    """One row or several, as text, and no more than one sentence can sensibly mean."""
    many = values if values and isinstance(values[0], list) else [values or []]
    return [[str(cell) for cell in row[:26]] for row in many[:most]]


@tool("gsheet_read", "read", "Read a Google spreadsheet.", sheet=_SHEET, range="the cells, such as A1:F20; the top of the first sheet if left out")
def sheet_read(sheet, range="A1:Z50"):  # noqa: A002
    table = Sheet(sheet)
    got = table.values("GET", range)
    every = got.get("values") or []
    return {"range": got.get("range") or range, "rows": len(every), "values": every[:60]}


@tool("gsheet_append", "act", "Add a new row at the end of a Google spreadsheet ('log this in the tracker').", sheet=_SHEET, values="the row's cells from left to right[]!")
def _append(sheet, values=()):
    return dict(_pick(Sheet(sheet).values("POST", "A1", _rows(values, 20), ":append").get("updates") or {}, rows="updatedRows", range="updatedRange"), done="added")


@tool("gsheet_update", "act", "Write into cells of a Google spreadsheet, OVER what is in them. For a missing cell of a row that is there already: read the sheet first "
      "to find the row, and do not add the row a second time.", sheet=_SHEET, range="the cells, such as I7 or C3:D3!", values="what goes into them, from left to right[]!")
def _overwrite(sheet, range="A1", values=()):  # noqa: A002
    return dict(_pick(Sheet(sheet).values("PUT", range, _rows(values, 50)), cells="updatedCells", range="updatedRange"), done="written")


@tool("gsheet_create", "act", "Make a new Google spreadsheet, for things in rows and columns. A letter, a resume or any other text is a gdoc_create, even when "
      "somebody calls it a sheet.", title="its name!", header="the first row[]")
def _new_sheet(title="Untitled", header=None):
    made = dict(_pick(_json("POST", TABLES, body={"properties": {"title": str(title)[:100]}}), sheet_id="spreadsheetId", link="spreadsheetUrl"), title=title, done="created")
    if header:                                     # the sheet is there either way; when its first row is not, that is said too
        made["first_row"] = _append(made.get("sheet_id"), header).get("error", "written")
    return made


# ---------------------------------------------------------------- for the briefing, and for the brains
def brief_pack():
    """Today's events and the unread mail, each with its own error, or None when neither can be had."""
    if not connected():
        return None
    day, mail = events(most=10), unread(6)
    if "error" in day and "error" in mail:
        return None
    return {"events": day.get("events", []), "events_err": day.get("error"), "unread": mail.get("messages", []), "unread_err": mail.get("error")}


def execute(name, args):
    """-> (what came of it, did it go wrong). Never raises."""
    run = _RUN.get(name, lambda given: {"error": f"there is no Google tool called {name}"})
    try:
        out = run(args or {})
    except TypeError as e:                         # a required field is missing
        out = {"error": f"{name} needs more: {str(e).split('() ')[-1][:120]}"}
    except Exception as e:  # noqa: BLE001 - an answer from Google of a shape nobody expected
        out = {"error": str(e)[:200]}
    return out, "error" in out
