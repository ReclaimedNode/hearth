#!/usr/bin/env python3
"""LISTS (1.16.0): a person's to-do list and shopping list, wherever they keep them. Standard library only.

Three places a list can live, chosen by each person for their own Jarvis, separately for the to-do list and the
shopping list:

    jarvis   Jarvis's own lists, on the hub. The to-do list is the one the page has always shown on the right
             (data/v8-tasks.json, through compat_link); the shopping list and any other named list are in
             data/lists.json. Needs nothing.
    ha       Home Assistant's to-do lists (todo.*): the Shopping List, Local to-do lists, lists an integration brings in.
             Needs Home Assistant on this person's Jarvis (the Settings page switch, 1.14.0).
    google   Google Tasks: the lists in the side panel of Gmail and Calendar. Needs this person's Google sign-in, made
             (or made again) after 1.16.0 so it includes Tasks, and the Tasks API enabled in the Google Cloud project.

The choice is in data/lists-where.json: {"todo": "google", "shopping": "ha"}. Not chosen yet: Home Assistant when it is
connected and has a fitting list, else Jarvis's own. It is set
  * on the page: the Tools panel, "Lists" (GET / POST /api/lists), or
  * by saying it: "keep my to-do list in Google", "put the shopping list in Home Assistant" (tool lists_where).

The brain has the same tools whatever the place: todo_show, todo_add, todo_done, and todo_new to start a list with a name of its own
(2.1.0: before that nothing could, and the brain said it had). Which lists there are and which one was used last goes with every
question about lists, so "add socks to it" the next day still means that list. Jarvis's own named lists are also notes (lists/), so
they are in the second brain. A list the person names that is neither
the to-do list nor the shopping list ("chores", "packing") is looked for where the to-do list lives, then in the other
connected places.

GET /api/todo tells the page whether the to-do list lives somewhere other than its own small list; if so the page sends
"what's on my list" and "add a task" to the brain.
"""
import re
import os
import sys
import threading
import time
import urllib.parse

import name_link
import tools

PLACES = ("jarvis", "ha", "google")


class _Called(dict):
    """The first of them is the assistant itself, under the name this household gave it."""
    def __getitem__(self, place):
        return name_link.say(dict.__getitem__(self, place))


LABEL = _Called({"jarvis": "Jarvis", "ha": "Home Assistant", "google": "Google Tasks"})
KINDS = ("todo", "shopping")
KIND_LABEL = {"todo": "to-do list", "shopping": "shopping list"}
WHERE_FILE = "lists-where.json"
OWN_FILE = "lists.json"
LAST_FILE = "lists-last.json"          # {"list", "where", "at"}: the list this person used last
NOTES_DIR = "lists"
LAST_COUNTS = 7 * 86400
SHOW_MAX = 60
TASKS = "https://tasks.googleapis.com/tasks/v1"
TASKS_SCOPE = "https://www.googleapis.com/auth/tasks"
_SHOP = re.compile(r"\b(?:shopping|grocer\w*|store|market|supermarket)\b", re.I)
_GENERIC = re.compile(r"\b(?:to[- ]?dos?|tasks?)\b", re.I)
_FILL = {"the", "a", "an", "my", "our", "list", "lists", "family", "household", "please", "on", "in", "for", "of"}
_PLACE_WORDS = (("google", r"\bgoogle\b|\bg ?mail\b"), ("ha", r"\bhome ?assistant\b|\bha\b|\bthe house\b"),
                ("jarvis", r"\bjarvis\b|\bhere\b|\byourself\b|\byou\b|\byour own\b|\bthe hub\b|\bnormal\b|\bbuilt[- ]?in\b"))


def _mod(name):
    return sys.modules.get(name)


def _words(s):
    return [w for w in re.findall(r"[a-z0-9]+", str(s or "").lower()) if w not in _FILL]


def _fits(words, title):
    """Every word of the name he said is in the list's title ("chore" fits "Chores")."""
    tw = _words(title)
    return bool(words) and all(any(w == t or (len(w) > 3 and len(t) > 3 and (w.startswith(t) or t.startswith(w))) for t in tw) for w in words)


def kind_of(name):
    """Which of the two lists a name means: 'shopping' for anything about shopping or groceries, else 'todo'."""
    return "shopping" if _SHOP.search(str(name or "")) else "todo"


def named(name):
    """The words of a list's own name, when it is neither 'the to-do list' nor 'the shopping list' ("chores")."""
    return _words(_SHOP.sub(" ", _GENERIC.sub(" ", str(name or ""))))


def clean_place(text):
    t = str(text or "").strip().lower()
    if t in PLACES:
        return t
    if t and t == name_link.name().lower():               # "keep it in Hearth": in the assistant itself
        return "jarvis"
    for place, pat in _PLACE_WORDS:
        if re.search(pat, t):
            return place
    return None


# ---------------------------------------------------------------------------------------------- which place
def place_state(cfg, place):
    """-> (usable right now?, why not). Never raises."""
    if place == "jarvis":
        return True, ""
    if place == "ha":
        ha = _mod("ha")
        if ha is None or not ha.ready(cfg):
            owner = cfg.get("owner") or {}
            if cfg.get("family") and not owner.get("first"):
                return False, "Home Assistant isn't switched on for your Jarvis yet (a master can switch it on on the Settings page)"
            return False, "Home Assistant isn't connected to this Jarvis yet (the Tools panel shows how)"
        t = tools.TOOLS.get("ha_find")
        if t and tools.limited(cfg, t):
            return False, "the house isn't switched on for you (a grown-up can allow it on the Settings page)"
        return True, ""
    g = _mod("googlelink")
    if g is None or not g.configured(cfg):
        return False, "Google isn't set up on this Jarvis yet (the Tools panel shows how)"
    tok = tools.load_json(g.TOKEN_FILE, {})
    if not tok.get("refresh_token"):
        return False, "Google isn't connected yet: say \"connect my Google account\""
    if TASKS_SCOPE not in str(tok.get("scope") or "").split():
        return False, "your Google sign-in is from before Tasks was added: say \"connect my Google account\" once more"
    t = tools.TOOLS.get("gmail_unread")
    if t and tools.limited(cfg, t):
        return False, "Google isn't switched on for you"
    return True, ""


def chosen(cfg):
    d = tools.load_json(WHERE_FILE, {})
    return {k: d[k] for k in KINDS if isinstance(d, dict) and d.get(k) in PLACES}


def where(cfg, kind):
    """The place this kind of list lives. Chosen: that place, connected or not (a place that is not connected says so
    when it is used; it is never quietly swapped for another). Not chosen: Home Assistant when it is connected and has
    a fitting list, else Jarvis's own."""
    c = chosen(cfg).get(kind)
    if c:
        return c
    if place_state(cfg, "ha")[0]:
        try:
            lists = _mod("ha").todo_lists(cfg)
        except tools.ToolError:
            lists = []
        if kind == "todo" and lists and any(not _SHOP.search(_mod("ha")._name(s)) for s in lists):
            return "ha"
        if kind == "shopping" and any(_SHOP.search(_mod("ha")._name(s)) or _SHOP.search(s["entity_id"].replace("_", " ")) for s in lists):
            return "ha"
    return "jarvis"


def set_where(cfg, kind, place):
    if kind not in KINDS:
        raise tools.ToolError("which list: the to-do list or the shopping list?")
    if place not in PLACES:
        raise tools.ToolError("where: Jarvis, Home Assistant or Google?")
    ok, why = place_state(cfg, place)
    if not ok:
        raise tools.ToolError(why)
    d = tools.load_json(WHERE_FILE, {})
    d = d if isinstance(d, dict) else {}
    d[kind] = place
    tools.save_json(WHERE_FILE, d, private=True)
    return place


# ---------------------------------------------------------------------------------------------- the three places
# Each: open(cfg, kind, name, create) -> a handle {"place", "name", ...}; items(cfg, h, done) -> [{"id", "text", "due"?, "note"?}];
# add(cfg, h, text); mark(cfg, h, item, done); remove(cfg, h, item); names(cfg) -> the lists there.
class NotThere(tools.ToolError):
    """The list he named is not in this place (the next place is tried)."""


class Own:
    place = "jarvis"

    @staticmethod
    def _all():
        d = tools.load_json(OWN_FILE, {})
        return d if isinstance(d, dict) else {}

    def names(self, cfg):
        return ["To-do"] + [v.get("title") or k for k, v in self._all().items()]

    def open(self, cfg, kind, name, create=False):
        words = named(name)
        if kind == "todo" and not words:
            return {"place": "jarvis", "name": "To-do", "key": None}
        key = "shopping" if not words else "-".join(words)
        d = self._all()
        if key not in d:
            close = [k for k in d if _fits(words, k.replace("-", " "))]
            if len(close) == 1:
                key = close[0]
            elif not create and key != "shopping":
                raise NotThere(f"I have no list called “{name}”. Mine are: {', '.join(self.names(cfg))}")
        title = (d.get(key) or {}).get("title") or ("Shopping" if key == "shopping" else " ".join(words).capitalize())
        return {"place": "jarvis", "name": title, "key": key}

    def items(self, cfg, h, done=False):
        if h["key"] is None:
            c = _mod("compat_link")
            ts = c.tasks_all() if c is not None else []
            return [dict({"id": str(t.get("ts")) + "|" + t.get("text", ""), "text": t.get("text", "")},
                         **({"due": time.strftime("%Y-%m-%d %H:%M", time.localtime(t["due"]))} if t.get("due") else {}))
                    for t in ts if bool(t.get("done")) == done and t.get("text")]
        box = self._all().get(h["key"]) or {}
        return [{"id": str(i.get("ts")) + "|" + i["text"], "text": i["text"]} for i in box.get("items") or []
                if bool(i.get("done")) == done and i.get("text")]

    def _edit(self, h, fn):
        if h["key"] is None:
            c = _mod("compat_link")
            if c is None:
                raise tools.ToolError("Jarvis's own to-do list isn't available on this copy")
            with c.LOCK:
                ts = c.tasks_all()
                fn(ts, "done")
                c.tasks_save(ts)
            return
        d = self._all()
        box = d.setdefault(h["key"], {"title": h["name"], "items": []})
        fn(box.setdefault("items", []), "done")
        box["items"] = box["items"][-500:]
        tools.save_json(OWN_FILE, d, private=True)
        to_notes()

    def new(self, cfg, name):
        d, words = self._all(), named(name)
        key, title = "-".join(words), " ".join(words).capitalize()
        d[key] = {"title": title, "items": []}
        tools.save_json(OWN_FILE, d, private=True)
        to_notes()
        return {"place": "jarvis", "name": title, "key": key}

    def drop(self, cfg, h):
        d = self._all()
        d.pop(h["key"], None)
        tools.save_json(OWN_FILE, d, private=True)
        to_notes()

    def add(self, cfg, h, text):
        self._edit(h, lambda items, _: items.append({"text": text, "done": False, "ts": int(time.time() * 1000) if h["key"] else int(time.time())}))

    def mark(self, cfg, h, item, done):
        def go(items, _):
            for i in items:
                if str(i.get("ts")) + "|" + i.get("text", "") == item["id"]:
                    i["done"] = done
                    return
        self._edit(h, go)

    def remove(self, cfg, h, item):
        self._edit(h, lambda items, _: items.__setitem__(slice(None), [i for i in items if str(i.get("ts")) + "|" + i.get("text", "") != item["id"]]))


# ---------------------------------------------------------------------------------------------- the lists as notes
STATE = {"cfg": None}
_NOTES = {"timer": None}


def write_notes(folder, lists):
    """One note per list of Jarvis's own, so they are in the second brain; the ones that are gone are taken away. -> did anything change?"""
    os.makedirs(folder, exist_ok=True)
    want = {}
    for key, box in lists.items():
        title = re.sub(r"[^\w .'-]", "", str(box.get("title") or key)).strip()[:60] or key
        items = [i for i in box.get("items") or [] if i.get("text")]
        want[title + " list.md"] = (f"# {title} list\n\n" + ("\n".join(f"- [{'x' if i.get('done') else ' '}] {i['text']}" for i in items) or "Nothing on it yet.")
                                    + "\n\n_Kept by Jarvis. Change it by asking him; what is written here is replaced._\n")
    changed = False
    for f in os.listdir(folder):
        p = os.path.join(folder, f)
        if f.endswith(" list.md") and f not in want and "_Kept by Jarvis." in open(p, encoding="utf-8").read():
            os.remove(p)
            changed = True
    for f, text in want.items():
        p = os.path.join(folder, f)
        if not os.path.exists(p) or open(p, encoding="utf-8").read() != text:
            with open(p + ".tmp", "w", encoding="utf-8") as out:
                out.write(text)
            os.replace(p + ".tmp", p)
            changed = True
    return changed


def to_notes():
    """In a moment, in the background: several items added in a row are one change."""
    srv = sys.modules.get("__main__")
    cfg = STATE["cfg"]
    if not hasattr(srv, "rebuild_index") or cfg is None:
        return

    def go():
        try:
            if write_notes(os.path.join(srv.notes_root(cfg), NOTES_DIR), Own._all()):
                srv.rebuild_index()
        except Exception as e:  # noqa: BLE001 - the list itself is safe in data/
            print(f"[lists] not written as notes: {e.__class__.__name__}: {e}", flush=True)
    if _NOTES["timer"] is not None:
        _NOTES["timer"].cancel()
    _NOTES["timer"] = t = threading.Timer(3, go)
    t.daemon = True
    t.start()


def boot(cfg):
    STATE["cfg"] = cfg
    if Own._all():
        to_notes()                                # lists made before 2.1.0


class House:
    place = "ha"

    def names(self, cfg):
        ha = _mod("ha")
        return [ha._name(s) for s in ha.todo_lists(cfg)]

    def open(self, cfg, kind, name, create=False):
        ha = _mod("ha")
        ask = name if named(name) else ("shopping list" if kind == "shopping" else "")
        try:
            s = ha.todo_resolve(cfg, ask)
        except tools.ToolError as e:
            if named(name) or kind == "shopping":
                raise NotThere(str(e))
            raise
        return {"place": "ha", "name": ha._name(s), "eid": s["entity_id"]}

    def items(self, cfg, h, done=False):
        out = []
        for i in _mod("ha").todo_items(cfg, h["eid"], "completed" if done else "needs_action"):
            d = {"id": i.get("uid") or i["summary"], "text": i["summary"]}
            if i.get("due"):
                d["due"] = i["due"]
            if i.get("description"):
                d["note"] = str(i["description"])[:200]
            out.append(d)
        return out

    def add(self, cfg, h, text):
        _mod("ha")._api(cfg, "POST", "/services/todo/add_item", {"entity_id": h["eid"], "item": text})

    def mark(self, cfg, h, item, done):
        _mod("ha")._api(cfg, "POST", "/services/todo/update_item",
                        {"entity_id": h["eid"], "item": item["id"], "status": "completed" if done else "needs_action"})

    def remove(self, cfg, h, item):
        _mod("ha")._api(cfg, "POST", "/services/todo/remove_item", {"entity_id": h["eid"], "item": [item["id"]]})


class Google:
    place = "google"

    @staticmethod
    def _api(cfg, method, path, body=None, params=None):
        return _mod("googlelink").api(cfg, method, TASKS + path, body, params=params, what="google tasks")

    def _lists(self, cfg):
        return [l for l in (self._api(cfg, "GET", "/users/@me/lists", params={"maxResults": 100}).get("items") or []) if l.get("id")]

    def names(self, cfg):
        return [l.get("title") or "(no name)" for l in self._lists(cfg)]

    def open(self, cfg, kind, name, create=False):
        lists = self._lists(cfg)
        words = named(name)
        if kind == "todo" and not words:
            dflt = str((cfg.get("google") or {}).get("tasks_default") or "").strip().lower()
            pick = next((l for l in lists if dflt and str(l.get("title") or "").lower() == dflt), None) or (lists[0] if lists else None)
            if pick is None:
                raise tools.ToolError("Google Tasks has no list yet: open Tasks in Gmail once")
            return {"place": "google", "name": pick.get("title") or "My Tasks", "lid": pick["id"]}
        if words:
            fit = [l for l in lists if _fits(words, l.get("title"))]
        else:
            fit = [l for l in lists if _SHOP.search(str(l.get("title") or ""))]
        if len(fit) == 1 or (fit and not words):
            return {"place": "google", "name": fit[0].get("title"), "lid": fit[0]["id"]}
        if create and not fit:
            title = "Shopping" if not words else " ".join(words).capitalize()
            made = self._api(cfg, "POST", "/users/@me/lists", {"title": title})
            return {"place": "google", "name": made.get("title") or title, "lid": made["id"]}
        raise NotThere((f"“{name}” fits more than one list in Google Tasks" if fit else f"Google Tasks has no list called “{name or 'Shopping'}”")
                       + ". It has: " + ", ".join(self.names(cfg)))

    def items(self, cfg, h, done=False):
        p = {"maxResults": 100, "showCompleted": "true" if done else "false", "showHidden": "true" if done else "false"}
        out = []
        for i in self._api(cfg, "GET", f"/lists/{urllib.parse.quote(h['lid'])}/tasks", params=p).get("items") or []:
            if not i.get("title") or (i.get("status") == "completed") != done:
                continue
            d = {"id": i["id"], "text": i["title"], "_pos": i.get("position") or ""}
            if i.get("due"):
                d["due"] = str(i["due"])[:10]
            if i.get("notes"):
                d["note"] = str(i["notes"])[:200]
            out.append(d)
        out.sort(key=lambda d: d.pop("_pos"))
        return out

    def add(self, cfg, h, text):
        self._api(cfg, "POST", f"/lists/{urllib.parse.quote(h['lid'])}/tasks", {"title": text})

    def mark(self, cfg, h, item, done):
        body = {"status": "completed"} if done else {"status": "needsAction", "completed": None}
        self._api(cfg, "PATCH", f"/lists/{urllib.parse.quote(h['lid'])}/tasks/{urllib.parse.quote(item['id'])}", body)

    def remove(self, cfg, h, item):
        self._api(cfg, "DELETE", f"/lists/{urllib.parse.quote(h['lid'])}/tasks/{urllib.parse.quote(item['id'])}")


BACKENDS = {"jarvis": Own(), "ha": House(), "google": Google()}


def open_list(cfg, name, create=False):
    """The list he means -> (backend, handle). The to-do list and the shopping list are where he keeps them. A list
    with a name of its own is looked for there first, then in the other places that are connected."""
    kind = kind_of(name)
    first = where(cfg, kind)
    ok, why = place_state(cfg, first)
    if not ok:
        raise tools.ToolError(f"your {KIND_LABEL[kind]} is set to {LABEL[first]}, but {why}. "
                              f"(To keep it somewhere else: the Tools panel, Lists, or say \"keep my {KIND_LABEL[kind]} in Jarvis\".)")
    own_name = bool(named(name))
    order = [first] + ([p for p in PLACES if p != first and place_state(cfg, p)[0]] if own_name else [])
    missed = None
    for place in order:
        b = BACKENDS[place]
        try:
            # only the to-do list and the shopping list are ever made by adding to them: a list with a name of its own
            # must already be there (a misheard name must not start a new list)
            return b, b.open(cfg, kind, name, create=create and not own_name)
        except NotThere as e:
            missed = missed or e
    raise tools.ToolError(str(missed) + (". Only if he asked for a NEW list: todo_new makes one" if create and own_name else ""))


def used(h, b):
    tools.save_json(LAST_FILE, {"list": h["name"], "where": LABEL[b.place], "at": int(time.time())}, private=True)


def last_used():
    d = tools.load_json(LAST_FILE, {})
    return d if isinstance(d, dict) and d.get("list") and time.time() - (d.get("at") or 0) < LAST_COUNTS else None


def points_at_it(question):
    """"Add socks to it": no list is named, but one was used lately."""
    return bool(last_used() and re.search(r"\b(?:add|put|take|remove|include|cross|tick|check|what'?s on|read|show|also)\b.*\b(?:it|that|this|there|one)\b", str(question or ""), re.I))


def _context(cfg, person, question):
    """Goes with a question about lists, or one that points at something ("add socks to it"): which lists there are, which was used last."""
    q = str(question or "")
    last = last_used()
    about = "lists" in tools.wanted_groups(q)
    if not about and not points_at_it(q):
        return ""
    out = f"His lists kept here: {', '.join(BACKENDS['jarvis'].names(cfg))}."
    if last:
        ago = max(0, time.time() - last["at"])
        out += (f" The list he used last: “{last['list']}” ({last['where']}, "
                + ("a moment ago" if ago < 600 else f"{ago / 3600:.0f} hours ago" if ago > 5400 else f"{ago / 60:.0f} minutes ago")
                + "). “It”, “that list” or “my list” without a name means that one.")
    return out + " A list only exists, and an item is only on it, when a tool has said so."


# ---------------------------------------------------------------------------------------------- the tools
def _split(text):
    parts = [p.strip(" \t.-") for p in re.split(r"[;\n]+", str(text or ""))]
    return [p[:200] for p in parts if p][:20]


def _brief(i):
    d = {"item": i["text"]}
    for k in ("due", "note"):
        if i.get(k):
            d[k] = i[k]
    return d


def _match(items, text):
    q = str(text or "").strip().lower()
    exact = [i for i in items if i["text"].strip().lower() == q]
    if exact:
        return exact[0], []
    qw = set(_words(q))
    part = [i for i in items if q and q in i["text"].lower()] or [i for i in items if qw and qw <= set(_words(i["text"]))]
    return (part[0], []) if len(part) == 1 else (None, part)


def todo_new(cfg, person, a):
    """A list with a name of its own, with its first items. Where the to-do list lives when lists can be made there, else Jarvis's own."""
    name = str(a.get("list") or "").strip()
    if not named(name):
        if not _split(a.get("items")):
            raise tools.ToolError("what should the list be called? (The to-do list and the shopping list are there already: todo_add)")
        return todo_add(cfg, person, {"list": name, "item": a.get("items")})
    try:
        b, h = open_list(cfg, name)
        there = True
    except tools.ToolError:
        there = False
        first = where(cfg, "todo")
        b = BACKENDS["google"] if first == "google" and place_state(cfg, "google")[0] else BACKENDS["jarvis"]
        h = b.new(cfg, name) if b.place == "jarvis" else b.open(cfg, "todo", name, create=True)
    have, added = {i["text"].strip().lower() for i in b.items(cfg, h)}, []
    for it in _split(a.get("items")):
        if it.lower() not in have:
            b.add(cfg, h, it)
            have.add(it.lower())
            added.append(it)
    used(h, b)
    return {"ok": True, "where": LABEL[b.place], "list": h["name"], "made_new": not there, "was_there_already": there or None,
            "added": added, "items_on_it": len(have)}


def todo_drop(cfg, person, a):
    if not named(a.get("list")):
        raise tools.ToolError("which list? The to-do list and the shopping list stay; their items can be taken off")
    b, h = open_list(cfg, a.get("list"))
    if b.place != "jarvis":
        raise tools.ToolError(f"“{h['name']}” is in {LABEL[b.place]}: a whole list is thrown away there")
    n = len(b.items(cfg, h))
    b.drop(cfg, h)
    return {"ok": True, "thrown_away": h["name"], "items_that_were_on_it": n}


def todo_show(cfg, person, a):
    b, h = open_list(cfg, a.get("list"))
    used(h, b)
    items = b.items(cfg, h)
    return {"ok": True, "where": LABEL[b.place], "list": h["name"], "open": len(items), "items": [_brief(i) for i in items[:SHOW_MAX]],
            "more": max(0, len(items) - SHOW_MAX) or None}


def todo_add(cfg, person, a):
    want = _split(a.get("item"))
    if not want:
        raise tools.ToolError("add what? Give the item")
    b, h = open_list(cfg, a.get("list"), create=True)
    have = {i["text"].strip().lower() for i in b.items(cfg, h)}
    added, already = [], []
    for it in want:
        if it.lower() in have:
            already.append(it)
            continue
        b.add(cfg, h, it)
        have.add(it.lower())
        added.append(it)
    used(h, b)
    return {"ok": True, "where": LABEL[b.place], "list": h["name"], "added": added, "already_on_it": already or None}


_ACTIONS = {"complete": "done", "completed": "done", "check": "done", "check_off": "done", "tick": "done", "tick_off": "done",
            "finish": "done", "delete": "remove", "take_off": "remove", "uncheck": "reopen", "undo": "reopen", "put_back": "reopen"}


def todo_done(cfg, person, a):
    action = str(a.get("action") or "done").lower().strip().replace(" ", "_")
    action = _ACTIONS.get(action, action)
    if action not in ("done", "remove", "reopen"):
        raise tools.ToolError("action is done, remove or reopen")
    b, h = open_list(cfg, a.get("list"))
    did, missing = [], []
    for want in _split(a.get("item")):
        it, close = _match(b.items(cfg, h, done=action == "reopen"), want)
        if it is None:
            if close:
                raise tools.ToolError(f"“{want}” could be: " + ", ".join(i["text"] for i in close[:6]) + ". Which one?")
            missing.append(want)
            continue
        if action == "remove":
            b.remove(cfg, h, it)
        else:
            b.mark(cfg, h, it, action == "done")
        did.append(it["text"])
    if not did and not missing:
        raise tools.ToolError("which item? Give its name")
    used(h, b)
    if not did:
        raise tools.ToolError(f"I can find no “{missing[0]}” on {h['name']} ({LABEL[b.place]})")
    return {"ok": True, "where": LABEL[b.place], "list": h["name"],
            {"done": "ticked_off", "remove": "removed", "reopen": "reopened"}[action]: did,
            "not_found": missing or None, "left": len(b.items(cfg, h))}


def status(cfg):
    out = {"kinds": {}, "places": []}
    c = chosen(cfg)
    for k in KINDS:
        out["kinds"][k] = {"label": KIND_LABEL[k], "where": where(cfg, k), "chosen": c.get(k)}
    for p in PLACES:
        ok, why = place_state(cfg, p)
        out["places"].append({"id": p, "label": LABEL[p], "ready": ok, "why": name_link.say(why) or None})
    return out


def lists_where(cfg, person, a):
    kind = "shopping" if _SHOP.search(str(a.get("list") or "")) else ("todo" if str(a.get("list") or "").strip() else None)
    place = clean_place(a.get("where"))
    if not str(a.get("where") or "").strip():
        st = status(cfg)
        return {"ok": True, "now": {v["label"]: LABEL[v["where"]] for v in st["kinds"].values()},
                "can_use": [p["label"] for p in st["places"] if p["ready"]]}
    if place is None:
        raise tools.ToolError("where: Jarvis, Home Assistant or Google?")
    kinds = [kind] if kind else list(KINDS)
    for k in kinds:
        set_where(cfg, k, place)
    return {"ok": True, "set": {KIND_LABEL[k]: LABEL[place] for k in kinds}}


register = tools.register
_LIST = {"type": "string", "description": "which list: 'to-do' (default), 'shopping', or a list's own name, e.g. 'chores'"}
register("todo_show", "Read his to-do list, the shopping list, or another list by name: what is on it, what is left to do. "
         "Use it for 'what's on my to-do list', 'what's on the shopping list', 'what do we need from the store', 'my tasks'.",
         {"list": _LIST}, "read", todo_show, None, "lists")
register("todo_new", "Make a NEW list with a name of its own ('create a packing list', 'make me a list for the party', 'start a list called "
         "Christmas gifts'), with its first items when he gives them. It is the only way to make one: saying so makes nothing.",
         {"list": {"type": "string", "description": "the new list's name, e.g. 'packing' or 'party'", "required": True},
          "items": {"type": "string", "description": "the first items, separated by ; (leave out when he gave none)"}},
         "act", todo_new, None, "lists")
register("todo_drop", "Throw a whole list away ('delete the packing list'). Not for one item: that is todo_done.",
         {"list": {"type": "string", "description": "the list's own name", "required": True}}, "delete", todo_drop,
         None, "lists", lambda a: f"throw away the whole “{a.get('list')}” list")
register("todo_add", "Add to his to-do list, the shopping list, or another list ('add milk to the shopping list', "
         "'put call the vet on my to-do list', 'add a task: renew the tags').",
         {"item": {"type": "string", "description": "what to add, in his words; several items separated by ;", "required": True},
          "list": _LIST}, "act", todo_add, None, "lists")
register("todo_done", "Tick an item off his to-do list or the shopping list, take it off the list, or put a ticked item back "
         "('I got the milk', 'mark call the vet done', 'take eggs off the shopping list').",
         {"item": {"type": "string", "description": "the item, as it is on the list (a few of its words are enough); several separated by ;", "required": True},
          "action": {"type": "string", "description": "done (default), remove, or reopen"}, "list": _LIST},
         "act", todo_done, None, "lists")
register("lists_where", "Where his lists are kept: Jarvis's own lists, Home Assistant, or Google Tasks. Set it ('keep my to-do "
         "list in Google', 'put the shopping list in Home Assistant'), or leave 'where' empty to say where they are kept now.",
         {"list": {"type": "string", "description": "'to-do' or 'shopping'; leave empty for both"},
          "where": {"type": "string", "description": "jarvis, home assistant, or google; leave empty to ask where they are now"}},
         "act", lists_where, None, "lists")
tools.group_words("lists", r"to[- ]?dos?|shopping|grocer\w*|chores?|errands?|tasks?|lists?|(?:need|pick up|get) from the store|"
                           r"tick(?:ed)? off|check(?:ed)? off|i (?:got|bought|picked up)|google tasks")


tools.HOOKS["context"].append(_context)


# ---------------------------------------------------------------------------------------------- the page
def handle(handler, method, path, payload):
    route = path.split("?")[0].rstrip("/")
    if route not in ("/api/todo", "/api/lists"):
        return False
    cfg = handler.server.cfg
    if route == "/api/todo" and method == "GET":        # the page: is the to-do list somewhere other than my own small list?
        try:
            w = where(cfg, "todo")
        except Exception:  # noqa: BLE001
            w = "jarvis"
        handler.send_json(200, {"ready": w != "jarvis", "where": w})
        return True
    if route == "/api/lists" and method == "GET":
        handler.send_json(200, status(cfg))
        return True
    if route == "/api/lists" and method == "POST":
        p = payload or {}
        try:
            set_where(cfg, str(p.get("kind") or ""), clean_place(p.get("where")) or "")
        except tools.ToolError as e:
            handler.send_json(409, dict(status(cfg), error=str(e)))
            return True
        handler.send_json(200, dict(status(cfg), ok=True))
        return True
    return False
