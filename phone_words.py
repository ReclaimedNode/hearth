#!/usr/bin/env python3
"""Phone numbers and times, as people say them and as machines want them. Written for this project; no network, no brain.

    "area code four one five, five five five, oh one three four"     a number somebody dictated
    "They can't do seven, but they have eight thirty tomorrow."       the time that counts
"""
import re

DIGIT = dict(zip("zero one two three four five six seven eight nine".split(), range(10)), oh=0)
TEEN = dict(zip("ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split(), range(10, 20)))
TEN = dict(zip("twenty thirty forty fifty sixty seventy eighty ninety".split(), range(20, 100, 10)))
_ONE = "(?:" + "|".join([*TEN, *TEEN, *DIGIT]) + ")"                     # sixty before six: the longer word has to be tried first
_RUN = re.compile(rf"\b{_ONE}(?:[\s,.\-]+{_ONE})+\b", re.I)


# ================================================================ numbers
def to_e164(text):
    """+14155550134, whatever way it was written, or None. Without a country it is an American number."""
    text = str(text or "").strip()
    digits = re.sub(r"\D", "", text)
    if not text.startswith("+") and len(digits) == 10:
        digits = "1" + digits
    return "+" + digits if 8 <= len(digits) <= 15 else None


def pretty(number):
    m = re.fullmatch(r"\+1(\d{3})(\d{3})(\d{4})", number or "")
    return "({}) {}-{}".format(*m.groups()) if m else number or ""


def _value(words):
    """["sixty", "nine", "oh", "two"] -> "6902" """
    out, ten = "", 0
    for w in words:
        if ten and 0 < DIGIT.get(w, 0):
            out, ten = out + str(ten + DIGIT[w]), 0
            continue
        out, ten = out + (str(ten) if ten else ""), TEN.get(w, 0)
        if not ten:
            out += str(DIGIT[w] if w in DIGIT else TEEN[w])
    return out + (str(ten) if ten else "")


def with_digits(text, least=7):
    """Dictated numbers written as digits. "A table for four at seven" is no phone number and stays as it is: seven digits is the least.
    (least: fewer, where a code is expected.)"""
    def write(m):
        digits = _value(re.findall(r"[a-z]+", m[0].lower()))
        return digits if len(digits) >= least else m[0]
    return _RUN.sub(write, str(text or ""))


def find_number(text):
    """The first phone number in a sentence, or None."""
    return next((n for n in map(to_e164, re.findall(r"\+?\(?\d[\d ().\-]{7,}\d", with_digits(text))) if n), None)


# ================================================================ times
def _count(text):
    """"45", "forty five", "oh five" -> a number, or None"""
    text = text.strip()
    if re.fullmatch(r"\d{1,2}", text):
        return int(text)
    words = re.split(r"[\s\-]+", text)
    return int(_value(words)) if words[0] and len(words) < 3 and all(w in DIGIT or w in TEEN or w in TEN for w in words) else None


def clock(text):
    """The time for a daily call: "8", "half past seven", "8:30 pm", "noon" -> "HH:MM", or None. Without "pm" it is the morning."""
    t = re.sub(r"[.!?]", "", str(text or "").lower()).strip()
    t = re.sub(r"^at\s+", "", re.sub(r"\s*o\s?['’]?\s?clock\b", "", t))
    t = re.sub(r"\s*in the morning$", " am", re.sub(r"\s*(?:in the (?:evening|afternoon)|at night)$", " pm", t))
    t = {"noon": "12 pm", "midday": "12 pm", "midnight": "12 am"}.get(t, re.sub(r"^half past (\S+)", r"\1 thirty", t))
    m = re.fullmatch(r"(\d{1,2}|[a-z]+)(?:[:\s\-]+(?!am\b|pm\b)([\da-z \-]+?))?\s*(am|pm)?", t)
    hour, minute = (_count(m[1]), _count(m[2]) if m[2] else 0) if m else (None, None)
    if hour is None or minute is None or minute > 59 or hour > 23 or (m[2] or "").isdigit() and len(m[2]) < 2 or (m[1].isalpha() or m[3]) and not 1 <= hour <= 12:
        return None
    if m[3]:
        hour = hour % 12 + (12 if m[3] == "pm" else 0)
    return f"{hour:02d}:{minute:02d}"


_HOUR = "one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve"
_MONTH = "january|february|march|april|may|june|july|august|september|october|november|december"
_PART = r"(?: (?:morning|afternoon|evening|night))?"
_DAY = re.compile(rf"\b(?:tonight|today|this (?:morning|afternoon|evening)|tomorrow{_PART}|(?:(?:next |this )?(?:mon|tues|wednes|thurs|fri|satur|sun)day{_PART})(?:,? (?:the )?(?:\d{{1,2}}(?:st|nd|rd|th)?(?: of)? (?:{_MONTH})|(?:{_MONTH}) \d{{1,2}}))?"
                  rf"|\d{{1,2}}(?:st|nd|rd|th)?(?: of)? (?:{_MONTH})|(?:{_MONTH}) \d{{1,2}})\b", re.I)
_TIME = re.compile(rf"\b(?P<at>(?:at|to|around|for|offered|do|have|has|is) )?(?P<past>half past |quarter past |quarter to )?(?P<h>{_HOUR}|\d{{1,2}})(?::(?P<m>\d\d)|[ \-](?P<w>fifteen|thirty|forty[ \-]five))?"
                   r"(?P<o> ?o['’]?clock)?(?: ?(?P<ap>[ap]m))?(?![\d:])\b|\b(?P<noon>noon|midday|midnight)\b", re.I)
_REFUSED = re.compile(r"\b(?:can(?:no|['’])?t|can not|not|won['’]?t|unable|no longer|never|(?:do|did|does|is|was|are|have|has|could|would)n['’]?t|instead of|rather than|taken|full|gone)\b", re.I)


def when(text):
    """The day and time a report is about: "I asked for seven; they can't, but offered eight tonight" -> "tonight at 8". None without a time.
    A time that was refused does not count, and of the others the last one does. "A table for four" is not a time."""
    text = re.sub(r"\b([ap])\.\s?m\b\.?", r"\1m", " ".join(str(text or "").split()), flags=re.I)
    best = days = None
    for clause in re.split(r"[;!?—–]|,|\.(?=\s|$)|:(?=\s)|\b(?:but|though|however|and then)\b", text):
        if _REFUSED.search(clause):
            continue
        day = _DAY.search(clause)
        days = day or days
        for m in _TIME.finditer(clause):
            after = clause[m.end():].lstrip()
            exact = m["noon"] or m["past"] or m["m"] or m["w"] or m["o"] or m["ap"]
            if m["h"] and _count(m["h"].lower()) > 23 or re.match(r"(?:dollars|euros|percent|people|persons)\b", after, re.I):
                continue
            if exact or _DAY.match(after) or (m["at"] or "").lower().startswith(("at", "around", "offered")):
                best = (m, day)
    if not best:
        return None
    m, day = best
    whole = next((d for d in _DAY.finditer(text) if day and d[0].startswith(day[0])), None)          # "Monday, 3 August": the comma cut it in two
    day = whole or day or days or _DAY.search(text)
    if m["noon"]:
        said = m["noon"].lower()
    else:
        hour, minute = _count(m["h"].lower()), int(m["m"]) if m["m"] else _count(m["w"].lower()) if m["w"] else 0
        past = (m["past"] or "").strip().lower()
        minute = {"half past": 30, "quarter past": 15, "quarter to": 45}.get(past, minute)
        hour = (hour - 2) % 12 + 1 if past == "quarter to" else hour
        said = f"{hour}" + (f":{minute:02d}" if minute else "") + (m["ap"] or "").lower()
    return f"{day[0].replace(',', '')} at {said}" if day else f"at {said}"
