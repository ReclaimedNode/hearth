#!/usr/bin/env python3
"""NAME: what this household calls its assistant (2.0.3).

The program was written as Jarvis and says so in its instructions, on its pages and in hundreds of fixed lines. A household
can give it another name: on the Settings page (a master; everyone's follows within a minute) or, without a family,
sudo ./deploy/setup.sh app --name Hearth. New installs start as Hearth (deploy/config.hub.json, app.name); a server that
never chose stays Jarvis, and then nothing here changes a single character.

How it is applied, with nothing rewritten in the code (the same way as address_link does for "sir"):
  * the brain is told its name once, in the system prompt (tools.HOOKS["system"]);
  * every line it speaks passes say() on its way out;
  * the pages pass page() when they are served: the words people read, and the words the page listens for, so the new name
    wakes it (the old one still does). Names inside the program (window.Jarvis, X-Jarvis-Voice, file names) stay.

Standard library only: the front door, which loads nothing else of Jarvis's, uses this file too.
"""
import html
import json
import os
import re
import sys

DEFAULT = "Jarvis"
_NAME_RE = re.compile(r"^[^\W_][\w .'\-]{0,23}$")
STATE = {"cfg": None, "family": None}           # family: the name on the Settings page, read by family_link every minute
HEARD_AS = {"hearth": ("harth", "hearths")}     # what a speech recogniser writes when it doesn't know the name
# the same, but words of their own (or close to one): they only count as a call, where somebody is spoken to, and are never cut off a sentence.
# Heard so by Whisper and Parakeet from 11 made voices, December 2026.
HEARD_WRONG = {"hearth": ("heart", "hart", "har", "hath", "hara", "arth", "hoth")}


def clean(typed):
    """A name as people may see it: 1 to 24 letters, digits, spaces and . ' - ; else None."""
    t = " ".join(str(typed or "").split())
    return t if _NAME_RE.match(t) else None


def name(cfg=None):
    cfg = cfg if cfg is not None else STATE["cfg"] or {}
    return clean(STATE["family"]) or clean(((cfg or {}).get("app") or {}).get("name")) or DEFAULT


def from_door(family_json, timeout=3):
    """For the installer (2.1.2): the name a master chose on the Settings page lives with the family's accounts, which root does not open. The front
    door's sign-in page says it to anyone on the network, so it is read there. None: no family, no answer, or no name in it."""
    import urllib.request
    try:
        with open(family_json, encoding="utf-8") as f:
            port = int(json.load(f).get("port") or 4700)
        door = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with door.open(f"http://127.0.0.1:{port}/login", timeout=timeout) as r:
            m = re.search(r"<title>([^<]*?) \u00b7 ", r.read(65536).decode("utf-8", "replace"))
        return clean(html.unescape(m.group(1)).replace("\u2019", "'")) if m else None      # page() bends the apostrophe
    except Exception:  # noqa: BLE001 - it is only for the words on the screen
        return None


def pulled(typed):
    STATE["family"] = clean(typed)


# ---------------------------------------------------------------- the words people read
# the name as a word of its own: never part of an identifier, a header, a path or a file name, never a quoted key
_SEEN = re.compile(r"(?<![\w.$/@\-])Jarvis(es)?(?![\w/@\-]|\.\w|=| Hands\b|” folder|\"\s*\])")
_LOGO = re.compile(r"J\.A\.R\.V\.I\.S\.")
_CAPS = re.compile(r"(?<![\w.$/@\-'\"])JARVIS(?![\w/@\-'\"]|\.\w|\s*:\s*['\"]|\s*=)")
_OTHERS = re.compile(r"\b(?:marvel|stark|iron ?man|avengers|trabzada)\b", re.I)      # somebody else's Jarvis keeps his name


def _swap(text, n):
    t = _SEEN.sub(lambda m: n + ("s" if m.group(1) else ""), text)
    return _CAPS.sub(n.upper(), _LOGO.sub(n.upper(), t))


def say(text, n=None, cfg=None):
    """A line on its way out, with this household's name in it."""
    if not isinstance(text, str) or "arvis" not in text and "ARVIS" not in text and "J.A." not in text:
        return text
    n = n or name(cfg)
    return text if n == DEFAULT or _OTHERS.search(text) else _swap(text, n)


# ---------------------------------------------------------------- the pages
_HEARD = re.compile(r"(?<![\w#.$/@\-'\"`])jarvis(?![\w/@\-\"`]|\.\w| [a-z])")       # inside the patterns the page listens with (all ignore case)
_FILE = re.compile(r"(?:^|/)(?!graph-data\.js$)[\w\-]+\.(?:html|js)$")


def is_page(path):
    """A page or script of our own: not the notes' data, not other people's libraries."""
    return bool(_FILE.search(path)) and "/vendor/" not in path


def page(text, n):
    """One of the program's own pages or scripts, in this household's name. n is safe inside HTML and any kind of JS quote."""
    if n == DEFAULT:
        return text
    shown = n.replace("'", "\u2019")
    low = n.lower()
    ways = "|".join(["jarvis"] + [re.escape(w).replace("'", ".?").replace("\\ ", " ") for w in (low,) + HEARD_AS.get(low, ())])
    wrong = "|".join(HEARD_WRONG.get(low, ())) or "(?!)"                 # (?!): matches nothing
    return _swap(_HEARD.sub(lambda m: "(?:" + ways + ")", text.replace("heardwrong", wrong)), shown)


_DATES = {"monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday", "january", "february", "march", "april", "may", "june",
          "july", "august", "september", "october", "november", "december", "christmas", "easter"}
_ORDER = (r"(?:please|can you|could you|would you|will you|turn|switch|set|remind|remember|forget|add|play|stop|cancel|show|open|close|start|tell me|"
          r"call|text|send|find|look up|search|give me|read|make|put|lock|unlock|dim|yes|no|do it|go ahead)\b")


def lead(text, cfg=None):
    """What somebody typed or said, without the name in front ("Hearth, yes" is a yes)."""
    n = name(cfg)
    if n == DEFAULT or not isinstance(text, str):
        return text
    w = re.escape(n)
    # without a comma ("Hearth turn on the lights", as speech is often written down): only before a plain order, and not for a name that is a day or
    # a month, where the word may belong to the order ("Friday remind me to ...")
    bare = "" if n.lower() in _DATES else rf"|{w}\s+(?={_ORDER})"
    t = re.sub(rf"^\s*(?:(?:hey|hi|ok|okay)[\s,]+{w}\b[\s,.:!]*|{w}\s*[,:!]\s*{bare})(?=\S)", "", text, flags=re.I)
    return t


# ---------------------------------------------------------------- the brain
def system_note(cfg=None):
    n = name(cfg)
    if n == DEFAULT:
        return ""
    return (f'YOUR NAME IS {n}. This household calls you {n}, and that is who you are: wherever your instructions, tool descriptions or notes '
            f'from your own machinery say "Jarvis", they mean you. Never call yourself Jarvis, and answer to {n}.')


# ---------------------------------------------------------------- the terminal (2.0.5)
class _Named:
    """stdout or stderr, with every line passing say(). Everything else is the real stream's own."""

    def __init__(self, stream, n):
        self._stream, self._n = stream, n

    def write(self, text):
        self._stream.write(say(text, self._n))
        return len(text)

    def writelines(self, lines):
        for ln in lines:
            self.write(ln)

    def __getattr__(self, attr):
        return getattr(self._stream, attr)


def terminal(cfg):
    """What a setup script or the self-check prints, in this household's name. cfg: the config, or the path to config.json
    (missing or unreadable: the lines stay as they are written). Only what is printed changes, never what is saved."""
    if isinstance(cfg, (str, bytes, os.PathLike)):
        try:
            with open(cfg, encoding="utf-8") as f:
                cfg = json.load(f)
        except (OSError, ValueError):
            return DEFAULT
    n = name(cfg if isinstance(cfg, dict) else {})
    if isinstance(sys.stdout, _Named):                  # called again: the name has just been changed
        sys.stdout._n = sys.stderr._n = n
    elif n != DEFAULT:
        sys.stdout, sys.stderr = _Named(sys.stdout, n), _Named(sys.stderr, n)
    return n
