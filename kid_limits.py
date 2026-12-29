#!/usr/bin/env python3
"""WHAT A CHILD'S ASSISTANT MAY DO. Written for this project (2.5.0).

Every feature has one of three levels for each child, set by a grown-up on the Settings page:

    allow   it works
    ask     it needs a grown-up's yes each time; the yes holds for a while (kid_link.py asks, the front door keeps the answer)
    off     it isn't there

Kept as JSON in the family database (family_limits): {"levels": {feature: level}, "until": {feature: a time}, and the three deny_ lists older parts read}.
Rows from before 2.5.0 have only the lists; levels_of() reads them. Nothing here talks to anything: the front door and each person's copy both use it.
"""
import time

LEVELS = ("allow", "ask", "off")
# key, what the Settings page says, the level a child starts with, and whether "ask" makes sense
FEATURES = [
    ("web", "Read web pages and search", "allow", False),            # he looks things up by himself in the middle of an answer: no moment to ask
    ("home", "Lights and switches in the house", "allow", True),
    ("workshop", "The Workshop and the Lab (3D builds, simulations)", "allow", True),
    ("google", "Mail, calendar and documents, where connected", "allow", True),
    ("faces", "Change the face and the voice", "allow", True),
    ("persona", "Change the character (jokes, bluntness)", "allow", True),
    ("missions", "Missions, the team and the video studio", "off", True),
    ("teardown", "Take websites apart", "off", True),
    ("send", "Send messages and email for them", "off", True),
    ("spend", "Spend money or make paid calls", "off", True),
    ("secure", "Locks and garage doors", "off", True),
    ("hands", "Take over a computer's screen", "off", True),
    ("mcp", "Connect new apps", "off", True),
    ("voice", "Copy voices", "off", True),
    ("transfer", "Move their assistant to another computer", "off", False),
]
KEYS = [f[0] for f in FEATURES]
LABEL = {f[0]: f[1] for f in FEATURES}
START = {f[0]: f[2] for f in FEATURES}
CAN_ASK = {f[0] for f in FEATURES if f[3]}
RISKS = ("send", "spend", "secure")                                  # these three go by what a tool does, the others by its group
OWN = {"hands", "transfer"}                                          # every tool there counts as "secure"; their own switch decides
NEVER = ["switch_brain", "set_names", "reflex_toggle"]               # the household's things: no switch for these
MINUTES = {"send": 10, "spend": 10, "secure": 10}                    # how long a yes holds; everything else an hour
AN_HOUR = 60


def minutes(feature):
    return MINUTES.get(feature, AN_HOUR)


def levels_of(lim):
    """-> {feature: level}, all of them. lim: what is kept for this child, or None (nothing chosen yet)."""
    if lim is None:
        return dict(START)
    kept = lim.get("levels")
    if isinstance(kept, dict):
        out = {}
        for k in KEYS:
            v = kept.get(k)
            out[k] = v if v in LEVELS else START[k]                  # a switch that came with a later release starts where it starts
            if out[k] == "ask" and k not in CAN_ASK:
                out[k] = "off"
        return out
    risks, groups = set(lim.get("deny_risks") or []), set(lim.get("deny_groups") or [])
    return {k: "off" if k in (risks if k in RISKS else groups) else "allow" for k in KEYS}


def kept(levels, until=None, now=None):
    """What goes into the database. The lists hold everything that isn't simply allowed, so an older copy errs on the safe side."""
    levels = levels_of({"levels": levels or {}})
    now = time.time() if now is None else now
    return {"levels": levels, "until": {k: t for k, t in clean_until(until).items() if t > now and levels.get(k) == "ask"}, **lists(levels)}


def clean_until(until):
    return {k: float(t) for k, t in (until or {}).items() if k in CAN_ASK and isinstance(t, (int, float)) and not isinstance(t, bool)} if isinstance(until, dict) else {}


def lists(levels):
    shut = [k for k in KEYS if levels[k] != "allow"]
    return {"deny_risks": sorted(k for k in shut if k in RISKS), "deny_groups": sorted(k for k in shut if k not in RISKS), "deny_tools": list(NEVER)}


def effective(lim, now=None):
    """What holds at this moment: a grown-up's yes counts until it runs out. A row without levels stays as it is."""
    if not isinstance((lim or {}).get("levels"), dict):
        return lim or {}
    now, levels = time.time() if now is None else now, levels_of(lim)
    for k, t in clean_until(lim.get("until")).items():
        if levels[k] == "ask" and now < t < now + 86400:             # never longer than a day, whatever is written there
            levels[k] = "allow"
    return {"levels": levels, **lists(levels)}


def level(lim, feature):
    """allow, ask or off for one feature. lim: from effective()."""
    if isinstance(lim.get("levels"), dict):
        return lim["levels"].get(feature, "allow")
    return "off" if feature in (lim.get("deny_risks" if feature in RISKS else "deny_groups") or []) else "allow"


def of_tool(lim, risk, group):
    """-> (level, feature) for a tool: the strictest of what it does and where it belongs."""
    group = str(group or "core")                                     # ("mcp:weather" is one connected app: each has its own switch on the Settings page)
    both = ([risk] if risk in RISKS and group not in OWN else []) + ([group] if group in KEYS and group not in RISKS else [])
    worst = max(both, key=lambda f: LEVELS.index(level(lim, f)), default=None)
    return (level(lim, worst), worst) if worst else ("allow", None)
