#!/usr/bin/env python3
"""Which website did they mean? "igloo dot inc", "stripe.com slash pricing", "the igloo website", "this page" -> an address. Written for this project.

    meant("the igloo website", "how does the igloo website scroll")   ->  ("site", "https://igloo.inc")
                                                                          ("tab", "")       what is in front of them now
                                                                          ("app", "")       a program or a file, not a website
                                                                          ("ask", "Which website, sir? ...")

What was heard is often not what was said ("igloo ink"), and a guess that lands on a stranger's site costs a minute and tells nonsense. So a name without
an address is looked up twice: the household's brain says which address it would be, and that address has to exist. When nobody is sure, he asks.
"""
import re
import subprocess
import threading
import urllib.parse

import languard

# what follows the last "dot", and what the ears make of it when they don't hear the dot
ENDINGS = {**{e: e for e in "ai app co com dev fm gg inc io me net org sh so tv xyz".split()}, "ink": "inc", "calm": "com"}
_HOST = r"(?:127\.0\.0\.1|localhost|(?:[a-z0-9][a-z0-9-]{0,62}\.)+[a-z]{2,24})"
_ADDRESS = re.compile(rf"(?:https?://)?{_HOST}(?::\d{{2,5}})?(?:/[^\s,;!\"')]*)?", re.I)
_SPOKEN = ((r"\s+dot\s+", "."), (r"\s*\bslash\b\s*", "/"), (r"\s*\bcolon\b\s*", ":"), (r"\s*\.\s*", "."))

_SITE = re.compile(r"\b(?:(?:web|home|landing) ?pages?|web ?sites?|sites?|urls?|domains?)\b", re.I)
_PROGRAM = re.compile(r"\b(?:apps?|applications?|programs?|software|mac|desktop|installed|binary|bundle|folder|file|package|zip|dmg)\b", re.I)
_FILE = re.compile(rf"^[/~]|\.(?:{'|'.join('aab apk asar deb dll dmg dylib elf exe framework ipa iso jar msi node pkg rpm so tar wasm zip'.split())})\b", re.I)
_BUNDLE = re.compile(r"\b[A-Z][\w -]*\.app\b")                                     # Notes.app is a program, linear.app is a website
_HERE = re.compile(r"(?:this|current|the(?: current)?) (?:web ?)?(?:site|page|tab|one)(?: (?:that )?i'?m on)?|this", re.I)
_THERE = re.compile(r"\b(?:this|the current) (?:web ?)?(?:tab|page|site)\b", re.I)
_IT = re.compile(r"(?:it|that|them|this one|that one)?", re.I)
_CALLED = re.compile(r"\b(?:called|named|which is|at) ([a-z0-9][\w .'-]{1,40}?)(?= (?:and|can|could|please|right|so|then|would)\b|[,.?!]|$)", re.I)
_TAIL = re.compile(r"(?<!\s)\s+(?:again|for me|now|please|quickly|real quick|too)[\s.!?]*$", re.I)
_FILLER = set("a ahead an and called for go home homepage is it its landing me my named now of on one page please site that the their this to web website which".split())


def address(text):
    """An address in what was said, written out -> "https://...", or None."""
    t = str(text or "").strip(" \t\n.,!?\"'")
    for said, written in _SPOKEN:
        t = re.sub(said, written, t, flags=re.I)
    m = _ADDRESS.search(t)
    if not m:
        return None
    found = m.group().rstrip(".,?")
    if not re.match(r"https?://", found, re.I):
        found = ("http://" if re.match(r"localhost|127\.", found, re.I) else "https://") + found
    try:
        return found if urllib.parse.urlsplit(found).hostname else None
    except ValueError:
        return None


def exists(host, wait=3):
    """Is there a website of this name, on the public internet? Asked of the household's own name server; not longer than a moment, he is waiting."""
    found = []

    def look():
        try:
            languard.check_web(f"https://{host}/")
            found.append(True)
        except (languard.NotLocal, OSError, UnicodeError):
            pass
    t = threading.Thread(target=look, daemon=True)
    t.start()
    t.join(wait)
    return bool(found)


ASK = ("Somebody names a website or a company; you know its address on the web. Answer with the bare domain and nothing else, for example: stripe.com. "
       "If you aren't sure which one is meant, or there are several, answer: unknown.")


def known(name, brain):
    """The address the brain knows for a name, if it exists. brain: (system, user, most) -> (text, error)."""
    text, err = brain(ASK, f"The name: {name[:80]}", 30)
    m = None if err else re.fullmatch(r"[\s`*\"']*(?:https?://)?(?:www\.)?((?:[a-z0-9-]+\.)+[a-z]{2,24})[/\s`*\"'.]*", str(text or "").lower())
    return m.group(1) if m and exists(m.group(1)) else None


def named(text, brain):
    """"igloo ink", "the stripe website" -> "https://...", or None."""
    words = [w for w in re.findall(r"[a-z0-9][a-z0-9-]*", re.sub(r"'s\b", "", str(text or "").lower())) if w not in _FILLER]
    if not words:
        return None
    *name, last = words
    if name and last in ENDINGS:
        for host in dict.fromkeys(f"{gap.join(name)}.{ENDINGS[last]}" for gap in ("", "-")):
            if exists(host):
                return "https://" + host
    host = known(" ".join(words), brain)
    return "https://" + host if host else None


def meant(target, question, brain):
    said, question = _TAIL.sub("", str(target or "").strip()).strip(" .,!?"), str(question or "").strip()
    if _FILE.search(said) or _BUNDLE.search(said):
        return "app", ""
    if address(said):
        return "site", address(said)
    if said and _HERE.fullmatch(said):
        return "tab", ""
    if _IT.fullmatch(said):                                                         # nothing but a pronoun: the rest of the sentence may tell
        m = _CALLED.search(question)
        if not m:
            return ("tab", "") if _SITE.search(question) or _THERE.search(question) else ("ask", "Take what apart, sir? Tell me the site's address, like igloo dot inc.")
        said = m.group(1).strip()
        if address(said):
            return "site", address(said)
    about_site = _SITE.search(said) or _SITE.search(question)
    if _PROGRAM.search(said) and not about_site:
        return "app", ""
    words = [w for w in re.findall(r"[a-z0-9]+", said.lower()) if w not in _FILLER]
    if about_site or len(words) == 1 or (words and words[-1] in ENDINGS):
        url = named(said, brain)
        if url:
            return "site", url
    return "ask", (f"I take websites apart, sir, not apps, and I know no site called {said}." if said and not about_site else "Which website is that, sir?") + " What is its address?"


def front_tab():
    """What is in front in the Chrome of the person at this machine (macOS only) -> (address, None) or (None, why not)."""
    try:
        r = subprocess.run(["osascript", "-e", 'tell application "Google Chrome" to return URL of active tab of window 1'], capture_output=True, text=True, timeout=4, env=languard.child_env())
        url = r.stdout.strip()
    except (OSError, subprocess.SubprocessError):
        url = ""
    return (url, None) if url.startswith(("http://", "https://")) else (None, "I can't see which page you mean, sir. What is its address?")
