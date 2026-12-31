#!/usr/bin/env python3
"""The V8.1 install guide's one-sentence requests that aren't covered by another module.

  "try on fable" / "back to default"            this person's brain -> Claude Fable 5.2, and back to the usual one
  "switch to gemma 4" / "switch to the claude brain" / "switch to your local brain" / "back to your usual brain"
  "what brain are you on?"
  "put my name in"                               your name in the call scripts and messages

Brain switches go through server.do_switch, so the new brain is pinged and confirms in its own words, and each person's
choice stays theirs. A cloud brain (Claude, Fable) needs network.models_lan_only false AND its key; otherwise a polite no.
The "fable" brain shares Claude's key ("api_key": "same-as:claude"), so one key covers both.
"""
import json
import os
import re

import hub_home
import languard
import tools

ROOT = os.path.dirname(os.path.abspath(__file__))
PLACEHOLDER = "PUT-YOUR-KEY-HERE"


def srv():
    import bay_adapter
    return bay_adapter.srv()


def _keyed(b):
    k = str(b.get("api_key") or "")
    return bool(k) and "PUT-" not in k and not k.startswith("same-as:")


def share_keys(cfg):
    """'same-as:<brain>' takes that brain's key at runtime (never written back to config.json)."""
    for name, b in (cfg.get("brains") or {}).items():
        k = str(b.get("api_key") or "")
        if k.startswith("same-as:"):
            src = (cfg.get("brains") or {}).get(k.split(":", 1)[1].strip()) or {}
            b["api_key"] = src.get("api_key") if _keyed(src) else PLACEHOLDER


# Words for a PLACE on the shelf. What a model is called is never here: that is looked up in the names, labels and models of this household's own brains (called).
SPOKEN = [
    (r"(?:the )?(?:mac|mac studio|studio)", "studio"),
    (r"(?:the )?(?:second|other)", "second"),
    (r"(?:the )?(?:network|servers?)", "network"),
]
DIGITS = {w: str(n) for n, w in enumerate("zero one two three four five six seven eight nine".split())}


def plain(s):
    return re.sub(r"[^a-z0-9]", "", str(s or "").lower())


def called(cfg, words, pool=None):
    """The brains that are called something like this, the usual one first, one at home before a paid one. Every word has to be there: half a name could be another model."""
    shelf = cfg.get("brains") or {}
    want = [DIGITS.get(w, w) for w in str(words or "").split() if w not in ("the", "my", "your", "one", "that", "this", "again", "instead", "now", "for", "me")]
    if not want or max(map(len, want)) < 3:
        return []
    out = []
    for n in pool if pool is not None else shelf:
        b = shelf[n]
        text = plain(f"{n} {b.get('label')} {b.get('model')} {b.get('api') or ''}")
        if plain("".join(want)) in text or all(plain(w) in text for w in want if not w.isdigit()) and all(re.search(rf"(?<!\d){w}(?!\d)", f"{n} {b.get('label')} {b.get('model')}") for w in want if w.isdigit()):
            out.append(n)
    return sorted(out, key=lambda n: (_is_cloud(shelf[n]), n != cfg.get("boot_brain")))


DEFAULT_RE = re.compile(r"^(?:back to )?(?:the |your |my )?(?:default|usual|normal|regular|standard)(?: brain| one)?$|^back$", re.I)
LOCAL_RE = re.compile(r"^(?:the |your |my )?(?:local|free|own|home|household)(?: brain| model)?$", re.I)


CLOUD_WORDS = ("cloud", "paid", "online", "hosted", "remote")
WHERE_RE = re.compile(r"\b(?:local|free|home|cloud|paid|online|hosted|remote)\b")
FILLERS = re.compile(r"\b(?:the|my|your|a|an|one|at|in|from|version|of)\b")


def _there(cfg, shelf, cloud, what):
    """The brain with this name among those at home, or among the ones in the cloud. No name: the only one there is, or a question."""
    what, place = re.sub(r"\s+", " ", FILLERS.sub(" ", what)).strip(), "in the cloud" if cloud else "at home"
    pool = {n: b for n, b in shelf.items() if _is_cloud(b) == cloud}
    label = lambda n: str(shelf[n].get("label") or n)                              # noqa: E731
    hits = called(cfg, what, pool) if what else list(pool)
    for pat, name in SPOKEN:
        if what and name in pool and name not in hits and re.search(rf"\b(?:{pat})\b", what):
            hits.append(name)
    if not hits:
        return None, f"I have no {what or 'brain'} {place}, sir." + (f" There I have: {', '.join(map(label, pool))}." if pool else "")
    usual = cfg.get("boot_brain")
    if len(hits) == 1 or usual in hits or not cloud:
        return (usual if usual in hits else hits[0]), None
    return None, f"Which one, sir? {place.capitalize()} I have: {', '.join(map(label, hits))}."


def resolve(cfg, said):
    """('shelf', None) or (None, 'polite reason')."""
    t = re.sub(r"\b(?:brain|model|please|jarvis|on|to|try|switch|use)\b", " ", str(said or "").lower())
    t = re.sub(r"[^a-z0-9 ]+", " ", t)
    t = re.sub(r"\s+", " ", t).strip()
    shelf = cfg.get("brains") or {}
    wish = WHERE_RE.search(t)                      # "the local DeepSeek", "the paid one"
    if wish and not LOCAL_RE.match(t) and re.sub(r"[^a-z0-9]", "", t) not in {re.sub(r"[^a-z0-9]", "", str(k).lower()) for k in (*shelf, *(cfg.get("brain_aliases") or {}))}:
        return _there(cfg, shelf, wish[0] in CLOUD_WORDS, re.sub(r"\s+", " ", WHERE_RE.sub(" ", t)).strip())
    if not t or DEFAULT_RE.match(t):
        return cfg.get("boot_brain"), None
    if LOCAL_RE.match(t):        # every brain on the hub but Claude is local already: go to the household default
        boot = cfg.get("boot_brain")
        return (boot, None) if boot in shelf and not _is_cloud(shelf[boot]) else (next((n for n, b in shelf.items() if not _is_cloud(b)), None), None)
    bare = re.sub(r"^(?:the|my|your) ", "", t)
    own = {re.sub(r"[^a-z0-9]", "", str(k).lower()): v for k, v in (cfg.get("brain_aliases") or {}).items() if v in shelf}
    names = {re.sub(r"[^a-z0-9]", "", n.lower()): n for n in shelf}
    hit = names.get(bare.replace(" ", "")) or own.get(bare.replace(" ", ""))            # this household's own names for them come first
    hit = hit or next((n for n, b in shelf.items() if len(bare) > 2 and bare.replace(" ", "") in (re.sub(r"[^a-z0-9]", "", str(b.get(k) or "").lower()) for k in ("label", "model"))), None)       # its whole label
    if hit:
        return hit, None
    hits = called(cfg, bare)
    if hits:
        return hits[0], None
    missing = None
    for pat, name in SPOKEN:
        if re.fullmatch(pat, t) or re.search(r"\b(?:%s)\b" % pat, t):
            if name in shelf:
                return name, None
            missing = missing or name
    if missing:
        return None, f"There's no {missing} brain on my shelf, sir."
    a = srv().brain_alias(cfg, t)
    return (a, None) if a else (None, f"There is no brain called {said} on the shelf, sir.")


def _is_cloud(b):
    """True for a brain outside the house. Decided from the address alone (no DNS lookup while answering)."""
    if b.get("api") == "anthropic" or b.get("where") == "cloud":
        return True
    import ipaddress
    host = (re.sub(r"^https?://", "", str(b.get("base_url") or "")).split("/")[0].rsplit(":", 1)[0].strip("[]")).lower()
    try:
        return not languard._ip_is_lan(host) and not ipaddress.ip_address(host).is_loopback
    except ValueError:
        return not (host == "localhost" or host.endswith((".lan", ".local", ".home", ".internal", ".home.arpa")))


def _switch(cfg, person, a):
    name, why = resolve(cfg, a.get("brain"))
    if not name:
        raise tools.ToolError(why)
    b = cfg["brains"][name]
    if _is_cloud(b):
        if not languard.ALLOW_CLOUD_MODELS:
            raise tools.ToolError(f"the {name} brain is in the cloud and cloud brains are switched off (network.models_lan_only)")
        if str(b.get("api_key") or "") in ("", PLACEHOLDER) or str(b.get("api_key")).startswith("same-as:"):
            raise tools.ToolError(f"the {name} brain has no key yet: type the Anthropic key in with install.sh --keys")
    st = srv().get_state(cfg, person)
    if st.get("brain") == name:
        return {"ok": True, "say": f"I'm already the {name} brain, sir.", "brain": name}
    r = srv().do_switch(cfg, person, brain=name)
    if not r.get("ok"):
        raise tools.ToolError(r.get("say") or "the switch did not go through")
    return {"ok": True, "say": r["say"], "brain": name, "model": cfg["brains"][name].get("model")}


def _status(cfg, person, a):
    st = srv().get_state(cfg, person)
    b = cfg["brains"][st["brain"]]
    host = re.sub(r"^https?://", "", b.get("base_url", "")).split("/")[0]
    shelf = [{"name": n, "model": x.get("model"), "label": x.get("label", n), "ready": not _is_cloud(x) or (_keyed(x) and languard.ALLOW_CLOUD_MODELS)}
             for n, x in cfg["brains"].items()]
    return {"ok": True, "brain": st["brain"], "model": b.get("model"), "label": b.get("label", st["brain"]), "where": host,
            "cloud": _is_cloud(b), "default": cfg.get("boot_brain"), "shelf": shelf,
            "say": f"I'm on the {st['brain']} brain, sir: {b.get('label') or b.get('model')}."}


# ---------------------------------------------------------------- "put my name in"
NAME_PATHS = {"your_name": ["bays.person", "telegram.person", "telephony.person"]}


def _put(cfg, path, value):
    cur = cfg
    parts = path.split(".")
    for p in parts[:-1]:
        cur = cur.setdefault(p, {})
    cur[parts[-1]] = value


def _names(cfg, person, a):
    """Write names into config.json (and the running config). Never touches a key, a token or a password."""
    changed = {}
    for field, paths in NAME_PATHS.items():
        v = str(a.get(field) or "").strip()
        if not v:
            continue
        if len(v) > 120 or re.search(r"(?:key|token|secret|password)", field):
            raise tools.ToolError(f"{field} looks wrong")
        for p in paths:
            _put(cfg, p, v)
        changed[field] = v
    if not changed:
        current = {"your_name": (cfg.get("bays") or {}).get("person")}
        return {"ok": True, "current": current, "say": "Tell me your name, sir, and I'll put it in."}
    path = hub_home.kept("config.json")
    if os.path.exists(path):
        disk = json.load(open(path, encoding="utf-8"))
        for field, v in changed.items():
            for p in NAME_PATHS[field]:
                _put(disk, p, v)
        import setup_keys
        setup_keys.save(path, disk, "names")
    return {"ok": True, "changed": changed, "say": "Done, sir: " + ", ".join(f"{k.replace('_', ' ')} {v}" for k, v in changed.items()) + "."}


tools.register("switch_brain", "Switch which brain answers this person: 'fable' (Claude Fable 5.2, 'try on fable'), 'claude', 'gemma 4', "
               "'the mac', 'the second one', 'the network', 'local', 'the local DeepSeek', 'the cloud DeepSeek' (keep the words local, cloud and paid), or 'default' ('back to default', 'back to your usual brain').",
               {"brain": {"type": "string", "description": "the brain as sir said it", "required": True}}, "act", _switch, group="brains")
tools.register("brain_status", "Which brain is answering right now and which brains are on the shelf ('what brain are you on?').",
               {}, "read", _status, group="brains")
tools.register("set_names", "Put this person's name into Jarvis's settings, for the call scripts and messages ('put my name in').",
               {"your_name": {"type": "string"}}, "act", _names, group="brains")
tools.group_words("brains", r"brain|model|fable|claude|opus|gemma|qwen|deepseek|try on|back to (?:the )?(?:default|usual|normal)|"
                  r"which (?:brain|model)|what (?:brain|model)|my name|name in|put my")


def boot(cfg):
    share_keys(cfg)


def status(cfg):
    return {"brains": sorted(cfg.get("brains") or {}), "default": cfg.get("boot_brain")}
