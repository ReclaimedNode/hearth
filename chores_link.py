#!/usr/bin/env python3
"""CHORES (1.29.0): the household's chores, when they are kept in ChoreOps in Home Assistant. Standard library only.

ChoreOps (a Home Assistant integration) gives every person one sensor per chore, and three buttons beside it:

    sensor.<person>_choreops_chore_status_<chore>     state: pending | overdue | claimed | approved | completed | standby ...
                                                      attributes: purpose "purpose_chore_status", user_name, chore_name, due_date
    sensor.<person>_choreops_chores                   attributes: purpose "purpose_chores", the day's counts
    button.<person>_choreops_claim_chore_<chore>      "I did it"
    button.<person>_choreops_approve_chore_<chore>    a grown-up: yes, it was done
    button.<person>_choreops_disapprove_chore_<chore> a grown-up: no, do it again

Before this, "what chores do I have left" went to the to-do lists (which know nothing of ChoreOps), and ha_find stops
at 15 matches, so a person with twenty chores got a cut-off, miscounted answer. Here the brain has three tools:

    chores_show     every chore of one person, grouped: overdue, to do, waiting for a grown-up, done, not their turn
    chores_done     "I unloaded the dishwasher": presses that chore's claim button, for the person whose Jarvis this is
    chores_review   a grown-up says a claimed chore was done (approve) or not (disapprove), for anyone in the family

Whose chores: this Jarvis's owner, found by name among ChoreOps' people. A grown-up may ask about anyone; a child only
about themselves, and a child cannot approve. A chore is found by what ChoreOps says about it (the "purpose" attribute),
never by guessing an entity name, so a renamed entity is still found.

Needs Home Assistant on this person's Jarvis (the Settings page switch, 1.14.0) and ChoreOps installed there. Without
ChoreOps the tools are not offered and nothing changes. No new connection: the same Home Assistant link as ha.py.
"""
import datetime
import re
import sys
import time

import tools

STATUS = "purpose_chore_status"
SUMMARY = "purpose_chores"
SHOW_MAX = 80
# what a state means to the person. Anything ChoreOps adds later lands in "other" and is shown by its own name.
GROUPS = (("overdue", ("overdue", "missed")),
          ("to_do", ("pending", "due", "in_progress", "partial")),
          ("waiting_for_a_grown_up", ("claimed", "claimed_in_part", "waiting")),
          ("done", ("approved", "completed", "approved_in_part")),
          ("not_their_turn", ("standby", "not_my_turn", "unavailable", "independent")))
_GROUP_OF = {s: g for g, ss in GROUPS for s in ss}
_FILL = {"the", "a", "an", "my", "our", "his", "her", "their", "chore", "chores", "please", "to", "of", "for", "and"}


def _ha():
    return sys.modules.get("ha")


def _words(s):
    return [w for w in re.findall(r"[a-z0-9]+", str(s or "").lower()) if w not in _FILL]


def _attrs(s):
    return s.get("attributes") or {}


def chore_sensors(cfg):
    ha = _ha()
    return [s for s in (ha.states(cfg) if ha else []) if _attrs(s).get("purpose") == STATUS and _attrs(s).get("user_name")]


_SEEN = {"t": 0.0, "on": False, "key": None}
SEEN_FOR = 60                                    # ready() is asked with every question: look at Home Assistant once a minute


def ready(cfg):
    """Home Assistant is connected on this Jarvis and ChoreOps is in it. Remembered for a minute, a failure too, so a
    Home Assistant that is down costs one wait and not one per question."""
    ha = _ha()
    if not (ha and ha.ready(cfg)):
        return False
    key = (cfg.get("home_assistant") or {}).get("url")
    now = time.time()
    if _SEEN["key"] == key and now - _SEEN["t"] < SEEN_FOR:
        return _SEEN["on"]
    try:
        on = bool(chore_sensors(cfg))
    except Exception:  # noqa: BLE001 - Home Assistant not answering: the tools are simply not offered
        on = False
    _SEEN.update(t=now, on=on, key=key)
    return on


def people(cfg):
    return sorted({str(_attrs(s)["user_name"]) for s in chore_sensors(cfg)})


def _is_child(cfg):
    return str((cfg.get("owner") or {}).get("role") or "").lower() == "child"


def _own_name(cfg, person):
    return str((cfg.get("owner") or {}).get("name") or person or "").strip()


def who(cfg, person, asked=None):
    """The ChoreOps person meant: the one named, else this Jarvis's owner. "Casey" finds "Casey Smith"."""
    names = people(cfg)
    if not names:
        raise tools.ToolError("ChoreOps has no chores in Home Assistant yet")
    own = _own_name(cfg, person)
    want = str(asked or "").strip()
    if want.lower() in ("", "me", "my", "mine", "i", "myself"):
        want = own
    ww = _words(want)
    fits = [n for n in names if ww and all(w in _words(n) for w in ww)] or \
           [n for n in names if ww and _words(n) and _words(n)[0] == ww[0]]
    if len(fits) != 1:
        if not asked:
            raise tools.ToolError(f"{own or 'This person'} has no chores in ChoreOps. The people there are: {', '.join(names)}")
        raise tools.ToolError(f"ChoreOps has nobody called “{asked}”. The people there are: {', '.join(names)}")
    name = fits[0]
    if _is_child(cfg) and _words(name)[:1] != _words(own)[:1]:
        raise tools.ToolError("I'm sorry, you can only see your own chores")
    return name


def _when(iso):
    """'2026-12-21T02:00:00+00:00' -> 'Sun 8:00 PM' on the hub's clock; '' when there is no date."""
    try:
        d = datetime.datetime.fromisoformat(str(iso).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return ""
    if d.tzinfo is not None:
        d = d.astimezone()
    return d.strftime("%a %-I:%M %p") if hasattr(d, "strftime") else ""


def _brief(s):
    a = _attrs(s)
    out = {"chore": str(a.get("chore_name") or s["entity_id"])}
    due = _when(a.get("due_date"))
    if due:
        out["due"] = due
    return out


def _mine(cfg, name):
    return [s for s in chore_sensors(cfg) if str(_attrs(s)["user_name"]) == name]


def _totals(cfg, name):
    ha = _ha()
    for s in (ha.states(cfg) if ha else []):
        a = _attrs(s)
        if a.get("purpose") == SUMMARY and str(a.get("user_name")) == name:
            out = {}
            for k, label in (("chore_stat_completed_today", "done_today"), ("chore_stat_points_today", "points_today"),
                             ("chore_stat_completed_week", "done_this_week"), ("chore_stat_points_week", "points_this_week")):
                if a.get(k) is not None:
                    out[label] = a[k]
            return out
    return {}


def chores_show(cfg, person, a):
    name = who(cfg, person, a.get("person"))
    groups = {g: [] for g, _ in GROUPS}
    groups["other"] = []
    for s in sorted(_mine(cfg, name), key=lambda s: (str(_attrs(s).get("due_date") or "9"), str(_attrs(s).get("chore_name") or ""))):
        st = str(s.get("state") or "").lower()
        g = _GROUP_OF.get(st, "other")
        row = _brief(s)
        if g == "other":
            row["state"] = st
        groups[g].append(row)
    out = {"ok": True, "person": name, "counts": {g: len(v) for g, v in groups.items() if v}}
    left = 0
    for g in ("overdue", "to_do", "waiting_for_a_grown_up", "done", "other"):
        if groups[g]:
            out[g] = groups[g][:SHOW_MAX - left]
            left += len(out[g])
    out.update(_totals(cfg, name))
    out["note"] = ("These are ALL of this person's chores from ChoreOps: do not look anywhere else. 'not_their_turn' chores "
                   "are counted but not listed (someone else has them today). Say the overdue ones first.")
    return out


def _find(cfg, name, text):
    """One chore of this person by a few of its words. -> its status sensor."""
    ww = _words(text)
    if not ww:
        raise tools.ToolError("which chore?")
    mine = _mine(cfg, name)
    fits = [s for s in mine if all(w in _words(_attrs(s).get("chore_name")) for w in ww)]
    if not fits:
        raise tools.ToolError(f"{name} has no chore like “{text}”. Use chores_show to see them.")
    exact = [s for s in fits if _words(_attrs(s).get("chore_name")) == ww]
    live = [s for s in fits if _GROUP_OF.get(str(s.get("state") or "").lower()) != "not_their_turn"]
    # "take out the recycle" fits "Take Out Recycle" (someone else's today) and "Take Out Recycle Mon Tue" (his):
    # the one that is his to do now wins, then the exact name, then the only one there is
    for pick in ([s for s in exact if s in live], live if len(live) == 1 else [], exact, fits if len(fits) == 1 else []):
        if len(pick) == 1:
            return pick[0]
    raise tools.ToolError("more than one chore fits: " + "; ".join(str(_attrs(s).get("chore_name")) for s in (live or fits)[:6]))


def _button(cfg, sensor, kind):
    """The claim / approve / disapprove button that belongs to one chore's status sensor."""
    ha = _ha()
    eid = sensor["entity_id"]
    m = re.match(r"sensor\.(.+)_chore_status_(.+)$", eid)
    ids = {s["entity_id"] for s in ha.states(cfg)}
    if m:
        want = f"button.{m.group(1)}_{kind}_chore_{m.group(2)}"
        if want in ids:
            return want
    a = _attrs(sensor)                               # a renamed entity: find it by what its button says about itself
    for s in ha.states(cfg):
        b = _attrs(s)
        if s["entity_id"].startswith("button.") and f"_{kind}_chore_" in s["entity_id"] and \
                str(b.get("user_name")) == str(a.get("user_name")) and str(b.get("chore_name")) == str(a.get("chore_name")):
            return s["entity_id"]
    raise tools.ToolError(f"ChoreOps has no {kind} button for “{a.get('chore_name')}”")


def _press(cfg, eid):
    ha = _ha()
    ha._api(cfg, "POST", "/services/button/press", {"entity_id": eid})
    ha.states(cfg, fresh=True)


def _state_of(cfg, eid):
    for s in _ha().states(cfg):
        if s["entity_id"] == eid:
            return str(s.get("state") or "")
    return ""


def chores_done(cfg, person, a):
    name = who(cfg, person, None)                    # always the person whose Jarvis this is: nobody claims for another
    s = _find(cfg, name, a.get("chore"))
    chore = str(_attrs(s).get("chore_name"))
    st = str(s.get("state") or "").lower()
    if _GROUP_OF.get(st) == "done":
        return {"ok": True, "chore": chore, "already": True, "state": st, "note": "It was already marked done. Say so."}
    if _GROUP_OF.get(st) == "waiting_for_a_grown_up":
        return {"ok": True, "chore": chore, "already": True, "state": st, "note": "It is already waiting for a grown-up to approve."}
    if _GROUP_OF.get(st) == "not_their_turn":
        raise tools.ToolError(f"“{chore}” is not {name}'s turn today")
    _press(cfg, _button(cfg, s, "claim"))
    now = _state_of(cfg, s["entity_id"]).lower()
    return {"ok": True, "chore": chore, "person": name, "state": now or "claimed",
            "note": ("Marked done." if _GROUP_OF.get(now) == "done" else "Claimed: a grown-up has to approve it.")}


def chores_review(cfg, person, a):
    if _is_child(cfg):
        raise tools.ToolError("I'm sorry, a grown-up has to approve chores")
    name = who(cfg, person, a.get("person"))
    s = _find(cfg, name, a.get("chore"))
    chore = str(_attrs(s).get("chore_name"))
    verdict = str(a.get("verdict") or "approve").lower()
    kind = "disapprove" if verdict.startswith(("dis", "no", "reject", "redo")) else "approve"
    _press(cfg, _button(cfg, s, kind))
    return {"ok": True, "person": name, "chore": chore, "did": kind + "d", "state": _state_of(cfg, s["entity_id"])}


register = tools.register
register("chores_show", "A person's CHORES from ChoreOps (the family's chore tracker in Home Assistant): what is overdue, what is left "
         "to do, what is waiting for a grown-up, what is done, and points. THE tool for 'what chores do I have left', 'what are "
         "my chores', 'did Casey do his chores', 'what's overdue'. NOT the to-do list.",
         {"person": {"type": "string", "description": "whose chores; leave empty for the person asking"}},
         "read", chores_show, ready, "chores")
register("chores_done", "Mark one of the asker's own chores as done in ChoreOps ('I unloaded the dishwasher', 'I fed Rex'). "
         "Some chores then wait for a grown-up to approve.",
         {"chore": {"type": "string", "description": "the chore, a few of its words are enough", "required": True}},
         "act", chores_done, ready, "chores", summary=lambda a: f"mark the chore “{a.get('chore')}” done")
register("chores_review", "A grown-up approves a chore someone said they did, or sends it back ('approve Quinn's dishes', "
         "'Casey didn't really clean the sink'). Children cannot use this.",
         {"person": {"type": "string", "description": "whose chore", "required": True},
          "chore": {"type": "string", "description": "the chore, a few of its words are enough", "required": True},
          "verdict": {"type": "string", "description": "approve (default) or disapprove"}},
         "act", chores_review, lambda cfg: ready(cfg) and not _is_child(cfg), "chores",
         summary=lambda a: f"{a.get('verdict') or 'approve'} {a.get('person')}'s chore “{a.get('chore')}”")
tools.group_words("chores", r"chores?|choreops|allowance|dishwasher|take out the (?:trash|recycl\w*)|"
                            r"i (?:fed|unloaded|loaded|took out|folded|vacuumed|mopped|dusted|wiped|swept)")


def _context(cfg, person, question):
    """The word "chores" also brings the to-do list tools along (a family may keep a list called Chores). When ChoreOps
    is there, the brain is told once which one answers a chores question, so it does not read an empty to-do list."""
    if "chores" not in tools.wanted_groups(question) or not ready(cfg):
        return ""
    return ("CHORES: this family's chores are in ChoreOps. For anything about chores (what is left, what is overdue, marking "
            "one done) use chores_show / chores_done / chores_review, not the to-do list tools and not ha_find.")


tools.HOOKS["context"].append(_context)


def status(cfg):
    try:
        on = ready(cfg)
        return {"ready": on, "people": people(cfg) if on else []}
    except Exception:  # noqa: BLE001
        return {"ready": False, "people": []}
