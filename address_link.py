#!/usr/bin/env python3
"""ADDRESS: how Jarvis addresses the person this copy belongs to (1.11.0).

Jarvis was written for one man and says "sir" throughout: in the butler's instructions, in tool descriptions and in
hundreds of fixed lines ("Muted, sir."). Each person now has a form of address:

    sir     "Very good, sir."            the first person's default, and everyone's when there is no family (not on a public demo: none)
    maam    "Very good, ma'am."
    name    "Very good, Riley."          the default for everyone else in a family
    none    "Very good."                 no title and no name

Beside it (2.0.0): how Jarvis speaks ABOUT a person, on the Settings page or by saying it ("I'm a she"):

    he, she     and
    name        only their name, never he or she: what everyone has until somebody chooses, except that
                sir starts as he and ma'am as she

Everyone's Jarvis reads everyone's (table family_pronoun), so Sam's knows how to speak about Riley.

Who sets it: a grown-up for themselves, on the Settings page or by saying it ("call me ma'am", "don't call me sir");
a grown-up for the children and a master for anyone, on the Settings page. A child's Jarvis cannot change it.

Where it is kept: with a family, the family database (table family_address; the front door writes it, a grown-up's
own Jarvis may too, everyone's Jarvis reads it every minute through family_link). Without a family, data/address.json.

How it is applied, with nothing rewritten in the code:
  * the brain is told once, in the system prompt, who it serves and that "sir" in its instructions means that person
    (tools.HOOKS["system"]); at "sir" nothing is added, so the first person's cached prompt is unchanged;
  * every line on its way out (an answer, a tool's "say", an error the page speaks, the phone, a text, a notification,
    speech) passes fit(), which turns a spoken "sir" into the person's form. A title in front of a name ("Sir Isaac
    Newton"), an address (sir@example.com) and a path are left alone.

Standard library only.
"""
import json
import os
import re
import threading

import hub_home
import name_link
import tools

ROOT = os.path.dirname(os.path.abspath(__file__))
FORMS = ("sir", "maam", "name", "none")
PRONOUNS = ("he", "she", "name")
_WHO = {"he": "he", "him": "he", "his": "he", "male": "he", "man": "he", "boy": "he", "she": "she", "her": "she", "hers": "she", "female": "she", "woman": "she",
        "girl": "she", "name": "name", "they": "name", "them": "name", "neither": "name"}
STATE = {"cfg": None, "local": None}
LOCK = threading.Lock()
# the keys of a reply whose value is something Jarvis says (never a person's own words, a note or a title)
SAY_KEYS = frozenset(("answer", "say", "ask", "error", "summary", "line", "spoken", "greeting"))
_ALIASES = {"sir": "sir", "mister": "sir", "mr": "sir",
            "maam": "maam", "ma'am": "maam", "madam": "maam", "mam": "maam", "miss": "maam", "ms": "maam",
            "name": "name", "byname": "name", "firstname": "name", "myname": "name", "theirname": "name",
            "none": "none", "nothing": "none", "notitle": "none", "no": "none", "plain": "none"}


def normalize(v):
    """One of FORMS, or None when v is not a form of address."""
    k = re.sub(r"[^a-z']", "", str(v or "").lower().replace("’", "'"))
    return _ALIASES.get(k) or _ALIASES.get(k.replace("'", ""))


# ---------------------------------------------------------------- whose Jarvis this is, and what they are called
def _owner(cfg):
    return (cfg or {}).get("owner") or {}


def _name(cfg):
    n = str(_owner(cfg).get("name") or ((cfg or {}).get("telephony") or {}).get("person") or "").strip()
    return n.split()[0] if n else ""


def default(cfg):
    """sir for a Jarvis with no family and for the first person of a family; their name for everyone else."""
    o = _owner(cfg)
    tel = (cfg or {}).get("telephony") or {}
    said = str(tel.get("address") or "").strip().lower()       # before 1.11.0 the phone line alone knew: "sir" or a name
    if (cfg or {}).get("demo") is True:                         # 2.4.1: visitors nobody knows
        return "none"
    if not o.get("id"):
        return "name" if said and said != "sir" and _name(cfg) else "sir"
    first = bool(o.get("first")) or (tel.get("asterisk") or {}).get("app") == "jarvis" or said == "sir"
    return "sir" if first else ("name" if _name(cfg) else "none")


def form(cfg=None):
    cfg = cfg or STATE["cfg"] or {}
    f = normalize(_owner(cfg).get("address")) or normalize(STATE["local"]) or default(cfg)
    return "none" if f == "name" and not _name(cfg) else f


def word(cfg=None):
    """What takes the place of "sir" in a line: "sir", "ma'am", the person's first name, or "" for no title."""
    cfg = cfg or STATE["cfg"] or {}
    f = form(cfg)
    return {"sir": "sir", "maam": "ma'am", "none": ""}.get(f, _name(cfg))


# ---------------------------------------------------------------- a line on its way out
_SIR = r"(?<![\w@/.\-])sir(?![\w@/\-]|\.\w)"               # the word, never part of an address, a path or a file name
_ANY = re.compile(_SIR, re.I)
_TITLE = re.compile(r"(?<![\w@/.\-])Sir(?=\s+[A-Z][a-z])")       # "Sir Isaac Newton": a title, not Jarvis speaking to anyone
_POSS = re.compile(_SIR + r"'s\b", re.I)
_TAIL = re.compile(r"(?<![ \t])[ \t]*,[ \t]*" + _SIR + r"(?=[ \t]*(?:[.!?:;,)\"”…—–-]|$))", re.I | re.M)
_MID = re.compile(r"(?<![ \t])[ \t]*,[ \t]*" + _SIR + r"[ \t]+(?=\S)", re.I)
_HEAD = re.compile(r"(^|[.!?]\s+)" + _SIR + r"[ \t]*[,:][ \t]*(\S)", re.I | re.M)
_LEFT = re.compile(r"(?<![ \t])[ \t]*" + _SIR, re.I)


def fit(text, w=None, cfg=None):
    """text with every spoken "sir" turned into this person's form of address. w: word() (looked up when None)."""
    if not isinstance(text, str) or len(text) < 3:
        return text
    text = name_link.say(text, cfg=cfg)                 # 2.0.3: and with the name this household gave its assistant
    if w is None:
        w = word(cfg)
    if w == "sir" or "sir" not in text.lower():
        return text
    held = []

    def hold(m):
        held.append(m.group(0))
        return f"\x00{len(held) - 1}\x00"
    t = _TITLE.sub(hold, text)
    if w:
        def swap(m):
            g = m.group(0)
            return w.upper() if g.isupper() else (w[0].upper() + w[1:] if g[0].isupper() else w)
        t = _ANY.sub(swap, t)
    else:
        t = _POSS.sub("your", t)
        t = _TAIL.sub("", t)
        t = _MID.sub(", ", t)
        t = _HEAD.sub(lambda m: m.group(1) + m.group(2).upper(), t)
        t = _LEFT.sub("", t)
        if not re.search(r"\w", t.replace("\x00", "")) and not held:
            t = "Yes?" if text.rstrip().endswith("?") else text      # "Sir?" on its own
    for i, g in enumerate(held):
        t = t.replace(f"\x00{i}\x00", g)
    return t


def fit_reply(obj, w=None, cfg=None, _depth=0):
    """A reply on its way to the page or the app: the values Jarvis speaks (SAY_KEYS), wherever they sit in it."""
    if w is None:
        w = word(cfg)
    if (w == "sir" and name_link.name(cfg) == name_link.DEFAULT) or _depth > 5:
        return obj
    if isinstance(obj, dict):
        return {k: (fit(v, w) if isinstance(v, str) and k in SAY_KEYS else
                    fit_reply(v, w, None, _depth + 1) if isinstance(v, (dict, list)) else v) for k, v in obj.items()}
    if isinstance(obj, list) and len(obj) <= 400:
        return [fit_reply(v, w, None, _depth + 1) if isinstance(v, (dict, list)) else v for v in obj]
    return obj


# ---------------------------------------------------------------- he, she, or their name
def pronoun_of(v):
    return _WHO.get(re.sub(r"[^a-z]", "", str(v or "").lower()))


def pronoun(cfg=None):
    cfg = cfg or STATE["cfg"] or {}
    return pronoun_of(_owner(cfg).get("pronoun")) or pronoun_of(STATE.get("who")) or {"sir": "he", "maam": "she"}.get(form(cfg), "name")


def person_words(cfg=None):
    """The words for speaking ABOUT this Jarvis's own person: their name, and he / him / his, she / her / her, or the name
    again for someone who chose neither. For the instructions the brain gets around a phone call."""
    cfg = cfg or STATE["cfg"] or {}
    name = str(_owner(cfg).get("name") or (cfg.get("telephony") or {}).get("person") or (cfg.get("bays") or {}).get("person")
               or (cfg.get("people") or ["the person you work for"])[0]).strip()
    he, him, his, self_ = {"he": ("he", "him", "his", "himself"), "she": ("she", "her", "her", "herself")}.get(pronoun(cfg), (name, name, name + "'s", name))
    return {"name": name, "he": he, "him": him, "his": his, "himself": self_, "sir": word(cfg)}


def pulled_pronouns(cfg, rows):
    """family_link read the family's table: [member, name, who, chosen] for everyone. This person's own, and the others'."""
    o = cfg.setdefault("owner", {})
    o.pop("pronoun", None)
    others = []
    for member, name, who, chosen in rows:
        who = pronoun_of(who)
        if str(member) == str(o.get("id")):
            if chosen and who:
                o["pronoun"] = who
        elif who and str(name or "").strip():
            others.append([re.sub(r"[^\w .'-]", "", str(name))[:40], who])
    o["family_who"] = others


# ---------------------------------------------------------------- the brain
def _about_family(cfg):
    said = {"he": '{} is "he"', "she": '{} is "she"', "name": "for {} use the name, never he or she"}
    each = [said[w].format(n) for n, w in _owner(cfg).get("family_who") or [] if w in said]
    return ("When you speak of the others in this family: " + "; ".join(each) + ".") if each else ""


def system_note(cfg=None):
    """What the brain is told. Nothing for a "sir" who is "he": the butler's own instructions already say it."""
    cfg = cfg or STATE["cfg"] or {}
    f, name, p, family = form(cfg), _name(cfg), pronoun(cfg), _about_family(cfg)
    if f == "sir" and p == "he":
        return family
    who, them = name or "the person you serve", {"he": "him", "she": "her"}.get(p, "them")
    often = 'now and then and not in every sentence'
    how = {"sir": f'Address {them} as "sir", as always.',
           "maam": f'Address {them} as "ma\'am", {often}, exactly where the butler would say "sir". Never call {them} "sir".',
           "name": f'Address {them} by name, "{name}", {often}, where the butler would say "sir". Never call {them} "sir" or "ma\'am".',
           "none": f'Use no title and no name for {them}: never "sir", never "ma\'am". Stay as polite as ever.'}[f]
    about = {"he": f"When you speak of {who} to anyone, say he and him.", "she": f"When you speak of {who} to anyone, say she and her.",
             "name": f"When you speak of {who} to anyone, use the name: never he or she."}[p]
    return (f"HOW TO ADDRESS THIS PERSON (this replaces rule 4). You are serving {who}. {how} In your instructions, "
            f"in tool descriptions and in notes from Jarvis's own machinery, \"sir\", \"he\", \"him\" and \"his\" mean {who}. {about} {family}").rstrip()


def _system(cfg, person, question):
    return system_note(cfg)


tools.HOOKS["system"].append(_system)
tools.HOOKS["system"].append(lambda cfg, person, question: name_link.system_note(cfg))


# ---------------------------------------------------------------- changing it
def _local_file():
    return hub_home.kept("data", "address.json")


def _family_ready(cfg):
    db = ((cfg or {}).get("family") or {}).get("database") or {}
    import famdb
    return bool(_owner(cfg).get("id") and famdb.configured(db))


def _save(cfg, column, value, by):
    """Keep one of the two choices. With a family: in the family database (grown-ups' Jarvis may write there; a child's has
    a read-only login, so this raises for a child). Without one: data/address.json."""
    o = _owner(cfg)
    if _family_ready(cfg):
        if str(o.get("role") or "adult").lower() != "adult":
            raise PermissionError("a grown-up sets that on the Settings page")
        import famdb
        mid, by = str(o["id"]), str(by or o["id"])
        c = famdb.connect(cfg["family"]["database"], timeout=8, reason="how Jarvis addresses you")
        try:
            if column == "form":
                c.run("insert into family_address (member, form, updated_by) values ($1, $2, $3) on conflict (member) "
                      "do update set form = excluded.form, updated_by = excluded.updated_by, updated_at = now()", [mid, value, by])
                try:                                           # what the others' Jarvis say about this person follows the title, unless it was chosen
                    c.run("update family_pronoun set who = $1 where member = $2 and not chosen", [{"sir": "he", "maam": "she"}.get(value, "name"), mid])
                except Exception:  # noqa: BLE001 - an older family database without the table
                    pass
            else:
                c.run("insert into family_pronoun (member, name, who, chosen, updated_by) values ($1, $2, $3, true, $4) on conflict (member) "
                      "do update set who = excluded.who, chosen = true, updated_by = excluded.updated_by, updated_at = now()",
                      [mid, str(o.get("name") or mid), value, by])
        finally:
            c.close()
        cfg.setdefault("owner", {})["address" if column == "form" else "pronoun"] = value
        return
    with LOCK:
        STATE["local" if column == "form" else "who"] = value
        kept = {k: v for k, v in (("form", STATE["local"]), ("who", STATE.get("who"))) if v}
        p = _local_file()
        os.makedirs(os.path.dirname(p), mode=0o700, exist_ok=True)
        with open(p + ".tmp", "w", encoding="utf-8") as fh:
            json.dump(kept, fh)
        os.replace(p + ".tmp", p)


def set_form(cfg, f, by=None):
    """Keep this person's form of address."""
    f = normalize(f)
    if not f:
        raise ValueError("the forms are: sir, ma'am, name, none")
    _save(cfg, "form", f, by)
    return f


def set_pronoun(cfg, who, by=None):
    """Keep how Jarvis speaks about this person: he, she, or only their name."""
    who = pronoun_of(who)
    if not who:
        raise ValueError("I can say he, she, or just the name")
    _save(cfg, "who", who, by)
    return who


def pulled(cfg, f):
    """family_link read the family's table: f is this person's row (None: nobody has chosen, the default applies)."""
    o = cfg.setdefault("owner", {}) if isinstance(cfg, dict) else {}
    f = normalize(f)
    if f:
        o["address"] = f
    else:
        o.pop("address", None)


def _tool_set(cfg, person, a):
    out = {"ok": True}
    try:
        if a.get("form"):
            out["form"] = set_form(cfg, a["form"], person)
        if a.get("pronoun"):
            out["pronoun"] = set_pronoun(cfg, a["pronoun"], person)
    except (ValueError, PermissionError) as e:
        raise tools.ToolError(str(e))
    except Exception as e:  # noqa: BLE001 - the family database is away
        raise tools.ToolError(f"I couldn't keep that just now ({str(e)[:100]})")
    if len(out) == 1:
        raise tools.ToolError("the forms are: sir, ma'am, name, none; and I can say he, she, or just the name")
    w, f = word(cfg), out.get("form")
    out["say"] = ("Very good. No title from now on." if f == "none" else f"Very good, {w}." if w else "Very good.")
    return out


tools.register("set_address", "Change how Jarvis addresses this person (sir, ma'am, by their name, or with no title at all), or how he "
               "speaks about them (he, she, or only their name). Use it when they say \"call me ma'am\", \"don't call me sir\", \"call me "
               "by my name\", \"stop calling me anything\", \"I'm a she\" or \"don't call me he\". Not for changing the person's name.",
               {"form": {"type": "string", "enum": ["sir", "ma'am", "name", "none"],
                         "description": "sir, ma'am, name (their own first name) or none (no title, no name)"},
                "pronoun": {"type": "string", "enum": ["he", "she", "name"], "description": "he, she, or name (never he or she)"}},
               "act", _tool_set, group="persona", summary=lambda a: f"address me as: {a.get('form') or a.get('pronoun')}",
               available=lambda cfg: not (_family_ready(cfg) and str(_owner(cfg).get("role") or "adult").lower() != "adult"))


# ---------------------------------------------------------------- start-up, the page, the checklist
def boot(cfg):
    STATE["cfg"] = name_link.STATE["cfg"] = cfg
    try:
        with open(_local_file(), encoding="utf-8") as fh:
            kept = json.load(fh) or {}
        STATE["local"], STATE["who"] = normalize(kept.get("form")), pronoun_of(kept.get("who"))
    except (OSError, ValueError):
        STATE["local"] = STATE["who"] = None


def status(cfg):
    return {"form": form(cfg), "word": word(cfg)}


def handle(handler, method, path, payload):
    if method == "GET" and path.split("?")[0] == "/api/address":
        cfg = handler.server.cfg
        handler.send_json(200, {"form": form(cfg), "word": word(cfg), "forms": list(FORMS)})
        return True
    return False
