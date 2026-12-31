#!/usr/bin/env python3
"""Words, in whatever script a household writes (2.6.0). Standard library only; imports nothing of ours.

Notes, lists, memories, lamps and a plain "yes" are compared word by word. Until 2.6 a word was a run of a-z and digits, so a note in Russian or Chinese was never found.

    words("Küche: 2 Lampen")  -> ["kuche", "2", "lampen"]        accents don't count: "cafe" finds "café"
    words("買牛奶")            -> ["買牛", "牛奶"]                 no spaces between words there: pairs of characters instead
    title("...")              -> a note's name that a disk takes: they count bytes, and a Chinese character is three
"""
import re
import unicodedata

_PLAIN = re.compile(r"[a-z0-9]+")
_TIGHT = "\u0e00-\u0eff\u1000-\u109f\u1780-\u17ff\u3040-\u30ff\u3400-\u9fff\uf900-\ufaff"      # Thai, Lao, Burmese, Khmer, Japanese, Chinese
_ANY = re.compile(rf"[{_TIGHT}]+|(?:[^\W_{_TIGHT}]|[\u0900-\u0963\u0966-\u0dff])+")               # (the vowel signs of India's scripts are no letters to Python)
_MARKS = re.compile(r"[\u0300-\u036f\u0591-\u05c7\u064b-\u065f\u0670\u0640]+")                    # accents, and vowel points that are mostly left out


def words(text, fold=True):
    """The words in small letters. fold=False: spelled as they are, to be looked for inside a text."""
    t = str(text or "").lower()
    if t.isascii():
        return _PLAIN.findall(t)
    if fold:
        t = unicodedata.normalize("NFC", _MARKS.sub("", unicodedata.normalize("NFD", t)))
    out = []
    for w in _ANY.findall(t):
        if len(w) > 2 and re.match(f"[{_TIGHT}]", w):
            out += [w[i:i + 2] for i in range(len(w) - 1)]
        else:
            out.append(w)
    return out


def long_enough(w):
    """Does it say anything by itself? Two letters of ours don't; two characters of other scripts are often a word."""
    return len(w) > (2 if w.isascii() else 1)


def title(text, room=180):
    """As much of it as fits into `room` bytes."""
    t = str(text)
    return t if len(t.encode("utf-8", "replace")) <= room else t.encode("utf-8", "ignore")[:room].decode("utf-8", "ignore").strip()
