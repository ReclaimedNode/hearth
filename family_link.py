#!/usr/bin/env python3
"""FAMILY NOTES: one shared set of notes for the whole family, next to each person's own private notes.

Where they live: the family database (config "family": {"database": {"url", "password"}}), table family_notes. Every
person's Jarvis, on the hub or transferred to someone's computer, keeps a read-only copy in <this folder>/family-notes/
(refreshed every minute) and build.py puts them in the galaxy as the group "Family". Adults' copies may write
("can_write": true, with the family's read-write database login); children's copies have a read-only login, so even a
bug in a child's Jarvis cannot change them.

    "family": {"name": "Smith", "can_write": true,
               "database": {"url": "postgresql://jarvis_family_rw@192.168.1.20:5432/jarvis_family", "password": "..."}}

Tools: family_note_add (adults: "remember for the family that the Wi-Fi password is on the fridge"), family_notes (list).
Standard library only (famdb: PostgreSQL through pgwire, or SQLite files on the hub). No family block: the module stays out of the way.
"""
import hashlib
import os
import re
import threading
import time

import famdb
import hub_home
import tools
import wordcut
import name_link

ROOT = os.path.dirname(os.path.abspath(__file__))
MIRROR = "family-notes"                      # this copy's read-only folder (build.py indexes it as "Family")
PULL_EVERY = 60
STATE = {"cfg": None, "last_pull": 0.0, "count": 0, "error": "", "hash": ""}
LOCK = threading.Lock()

SCHEMA = """create table if not exists family_notes (
  path text primary key, body text not null default '', updated_at timestamptz not null default now(),
  updated_by text not null default '', deleted boolean not null default false)"""


def _fam(cfg):
    return (cfg or {}).get("family") or {}


def configured(cfg):
    return famdb.configured(_fam(cfg).get("database"))


def can_write(cfg):
    return configured(cfg) and bool(_fam(cfg).get("can_write")) and \
        str((cfg.get("owner") or {}).get("role") or "adult").lower() == "adult"


def mirror_dir(cfg=None):
    d = _fam(cfg or STATE["cfg"]).get("notes_dir") or MIRROR
    return d if os.path.isabs(d) else hub_home.kept(d)


def _connect(cfg):
    return famdb.connect(_fam(cfg)["database"], timeout=8, reason="family notes")


def _safe_path(title):
    t = re.sub(r"[\\/:*?\"<>|#\[\]\x00-\x1f]", "", " ".join(str(title or "").split()))[:80]
    t = wordcut.title(t).strip(" .")
    return (t or "Note") + ".md"


def pull(cfg=None):
    """Database -> this copy's family-notes/ folder. Returns True when something changed (the index is rebuilt)."""
    cfg = cfg or STATE["cfg"]
    if not configured(cfg):
        return False
    c = _connect(cfg)
    try:
        rows = c.query("select path, body from family_notes where not deleted order by path")
    finally:
        c.close()
    _pull_limits(cfg)
    _pull_brains(cfg)
    _pull_phone(cfg)
    _pull_address(cfg)
    digest = hashlib.sha256(repr(rows).encode()).hexdigest()
    with LOCK:
        STATE.update(last_pull=time.time(), count=len(rows), error="")
        if digest == STATE["hash"] and os.path.isdir(mirror_dir(cfg)):
            return False
        d = mirror_dir(cfg)
        os.makedirs(d, mode=0o700, exist_ok=True)
        keep = set()
        for path, body in rows:
            rel = os.path.normpath(str(path)).lstrip(os.sep)
            if rel.startswith("..") or not rel.endswith(".md"):
                continue                                         # never write outside the mirror
            keep.add(rel)
            p = os.path.join(d, rel)
            os.makedirs(os.path.dirname(p), exist_ok=True)
            tmp = p + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                f.write(str(body or ""))
            os.replace(tmp, p)
        for dp, _, fs in os.walk(d):
            for f in fs:
                rel = os.path.relpath(os.path.join(dp, f), d)
                if rel not in keep:
                    os.remove(os.path.join(dp, f))
        STATE["hash"] = digest
    _reindex()
    return True


def _pull_limits(cfg):
    """A child's limits, as the parents set them on the settings page (front door -> family_limits). Applied live."""
    mid = str((cfg.get("owner") or {}).get("id") or "")
    if not mid or str((cfg.get("owner") or {}).get("role") or "").lower() != "child":
        return
    import json
    c = _connect(cfg)
    try:
        r = c.one("select limits from family_limits where member = $1", [mid])
    except Exception:  # noqa: BLE001 - the table appears once the front door has started
        r = None
    finally:
        c.close()
    if r:
        try:
            cfg["limits"] = json.loads(r[0])
        except ValueError:
            pass


def _pull_brains(cfg):
    """This person's brains, as a master set them on the settings page (1.17.0, brainshelf.py). Their row opens only with
    this Jarvis's own door secret. No row yet (an older front door, no shelf): config.json's brains stay."""
    mid = str((cfg.get("owner") or {}).get("id") or "")
    secret = str((cfg.get("server") or {}).get("door_secret") or "")
    if not mid or len(secret) < 16:
        return
    c = _connect(cfg)
    try:
        r = c.one("select data from family_member_brains where member = $1", [mid])
    except Exception:  # noqa: BLE001 - the table (and the right to read it) appears with the 1.17.0 install
        return
    finally:
        c.close()
    if not r:
        return
    try:
        import brainshelf
        row = brainshelf.unseal(secret, r[0], "member:" + mid)
        brains, default = brainshelf.check_payload(row)
        jobs = {j: n for j, n in (row.get("jobs") or {}).items() if j in brainshelf.JOB_NAMES and n in brains}
    except Exception as e:  # noqa: BLE001 - a row this Jarvis can't open changes nothing
        STATE["brains_error"] = str(e)
        return
    cfg["spare_brains"] = brainshelf.check_spare(row)                 # 2.5.0: may step in when one can't be reached (standby.py)
    apply_brains(cfg, brains, default, jobs)


def apply_brains(cfg, brains, default, jobs=None):
    """Swap this Jarvis's shelf. Anyone on a brain that is gone goes back to the default (server.get_state); work that
    named a brain that is gone (missions, bays, vision) uses the default instead."""
    digest = hashlib.sha256(repr((sorted(brains.items()), default, sorted((jobs or {}).items()))).encode()).hexdigest()
    if STATE.get("brains_hash") == digest and cfg.get("boot_brain") == default:
        return False
    cfg["brains"] = brains                       # one assignment: a question in flight keeps the dict it already has
    cfg["boot_brain"] = default
    cfg["brain_jobs"] = dict(jobs or {})         # 2.5.0: the household's brain for simulations, for parts, for pictures
    for k in ("missions", "bays"):
        blk = cfg.get(k)
        if isinstance(blk, dict) and blk.get("brain") and blk["brain"] not in brains:
            blk.pop("brain", None)
    v = cfg.get("vision")
    if isinstance(v, dict) and isinstance(v.get("brains"), list):
        own = STATE.setdefault("sees", list(v["brains"]))
        v["brains"] = [b for b in own if b in brains]
    eyes = (jobs or {}).get("pictures")
    if eyes:
        if not isinstance(v, dict):
            v = cfg["vision"] = {}
        STATE.setdefault("sees", [])
        v["brains"] = [eyes, *(b for b in v.get("brains") or [] if b != eyes)]
    STATE.update(brains_hash=digest, brains_error="", brains=sorted(brains), brains_default=default)
    print(f"[family] brains from the settings page: {', '.join(sorted(brains))} (starts on {default})", flush=True)
    return True


def _pull_address(cfg):
    """How Jarvis addresses this person (sir, ma'am, their name, no title), as set on the settings page or by a
    grown-up saying it to their own Jarvis (address_link, 1.11.0). Applied live."""
    mid = str((cfg.get("owner") or {}).get("id") or "")
    if not mid:
        return
    c = _connect(cfg)
    try:
        r = c.one("select form from family_address where member = $1", [mid])
        try:                                               # everyone's: who is he, who is she (2.0.0; the table comes with that install)
            who = c.query("select member, name, who, chosen from family_pronoun order by member")
        except Exception:  # noqa: BLE001
            who = None
        try:                                               # what the household calls its assistant (2.0.3)
            named = c.one("select name from family_assistant where id = 1")
            name_link.pulled(named[0] if named else None)
        except Exception:  # noqa: BLE001 - the table comes with that install
            pass
    except Exception:  # noqa: BLE001 - the table (and a child's right to read it) appears with the 1.11.0 install
        return
    finally:
        c.close()
    try:
        import address_link
        address_link.pulled(cfg, r[0] if r else None)
        if who is not None:
            address_link.pulled_pronouns(cfg, who)
    except Exception:  # noqa: BLE001
        pass


def _pull_phone(cfg):
    """The cell this person's Jarvis rings when it calls them (set on the settings page). Applied live."""
    mid = str((cfg.get("owner") or {}).get("id") or "")
    tel = cfg.get("telephony")
    if not mid or not isinstance(tel, dict) or not (tel.get("asterisk") or {}).get("family_routed"):
        return
    c = _connect(cfg)
    try:
        r = c.one("select callback from family_phone_public where member = $1", [mid])
    except Exception:  # noqa: BLE001 - the table appears once the front door has started
        r = None
    finally:
        c.close()
    if r and r[0]:
        tel["callback"] = r[0]


def _reindex():
    try:
        import server
        server.rebuild_index()
    except Exception as e:  # noqa: BLE001
        STATE["error"] = f"re-index failed: {str(e)[:120]}"


def add(cfg, person, title, text):
    if not can_write(cfg):
        raise tools.ToolError("only the grown-ups can change the family notes")
    text = str(text or "").strip()[:8000]
    if not text:
        raise tools.ToolError("there is nothing to write")
    path = _safe_path(title or " ".join(re.findall(r"[\w'-]+", text)[:7]))
    body = f"# {path[:-3]}\n\n{text}\n\n_Added by {person}, {time.strftime('%Y-%m-%d %H:%M')}._\n"
    c = _connect(cfg)
    try:
        c.run("insert into family_notes (path, body, updated_at, updated_by, deleted) values ($1, $2, now(), $3, false) "
              "on conflict (path) do update set body = excluded.body, updated_at = now(), updated_by = excluded.updated_by, "
              "deleted = false", [path, body, str(person)[:40]])
    finally:
        c.close()
    pull(cfg)
    return path


def list_notes(cfg):
    c = _connect(cfg)
    try:
        return [{"title": p[:-3], "by": by, "updated": str(at)[:16]}
                for p, by, at in c.query("select path, updated_by, updated_at from family_notes where not deleted order by path")]
    finally:
        c.close()


def _loop():
    while True:
        try:
            pull()
        except Exception as e:  # noqa: BLE001 - the database may be down: keep the last copy, try again later
            STATE["error"] = str(e)[:160]
        time.sleep(PULL_EVERY)


def boot(cfg):
    STATE["cfg"] = cfg
    if not configured(cfg):
        return
    threading.Thread(target=_loop, daemon=True, name="family notes").start()


def status(cfg):
    if not configured(cfg):
        return {"configured": False}
    return {"configured": True, "family": _fam(cfg).get("name"), "can_write": can_write(cfg), "notes": STATE["count"],
            "last_pull": STATE["last_pull"], "error": STATE["error"] or None}


tools.group_words("family", r"\bfamily\b|household|for everyone|for the kids|whole house")
tools.register("family_note_add",
               "Write a note into the FAMILY notes, which everyone in the family can read (only adults can write). Use when "
               "sir says 'for the family', 'tell everyone', 'household note'. Personal things go in his own notes instead.",
               {"title": {"type": "string", "description": "a short title"},
                "text": {"type": "string", "description": "what the note says", "required": True}},
               "act", lambda cfg, p, a: {"ok": True, "say": f"Added to the family notes, sir: {add(cfg, p, a.get('title'), a.get('text'))[:-3]}."},
               available=can_write, group="family")
tools.register("family_notes", "List the family notes (titles, who changed each one last).", {},
               "read", lambda cfg, p, a: {"ok": True, "family_notes": list_notes(cfg)}, available=configured, group="family")
