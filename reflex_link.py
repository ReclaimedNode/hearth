#!/usr/bin/env python3
"""REFLEX: V8.1's Jev reflex layer, rebuilt on a small model on sir's own network.

V8.1 asked Jev (TypeSafe AI: closed weights, hosted API only) typed questions and got calibrated probabilities back
in ~200 ms. Here the same typed questions go to a SMALL model on a llama-server on the LAN.
Each question becomes a multiple choice: the answer is constrained by a grammar to the option letters,
and the probability of every option is read from the token log-probabilities the server returns. So:
  noul    "is this true?"            -> P(yes), 0..1
  choice  "which lane?"              -> the most likely option + its confidence (+ every option's probability)
  score   "how far does it go?"      -> the expected level 0..n-1
Two ways of asking (config "ask"):
  together  all questions of one check in ONE request, one letter for each. The questions are the fixed part and come first,
            the state last, so the server's prompt cache keeps the questions. For the prepass, the judge and the recall hint.
  apart     one request for each question, in parallel slots, the state first. The full recall and the triage are always asked so.
A server that can't do the first (no probabilities for the later letters, as llama.cpp with a drafter on; no grammar) is asked
the second way until the next start. A letter without a probability is never taken for a sure one.

What it does in Jarvis (V8.1's four reflexes, same named gates):
  judge    an answer that CLAIMS an action no tool performed is replaced by an honest line (tools.HOOKS["judge"])
  recall   "do these notes actually answer this?" -> a short hint to the brain when they plainly do not (HOOKS["context"])
  prepass  lane / complete / addressed / destructive / urgent for one utterance (POST /reflex/prepass)
  triage   which notifications need sir (POST /reflex/triage, tool reflex_triage)
LAWS (kept from V8.1): the reflex is ADVISORY; every gate is a named constant below; every call has a DEADLINE and
on a timeout or any error the caller simply carries on as if the reflex were not there. It can make Jarvis smarter,
never slower than the deadline and never silent. Nothing leaves the LAN (languard.open_lan).
The log (data/reflex.jsonl, chmod 600) keeps the numbers; the words sir said are kept only if reflex.log_text is true.

config.json -> "reflex": {"url": "http://192.168.1.60:8002/v1", "model": "" (the server's own), "deadline_ms": 550, "ask": "together",
                          "judge": true, "recall_hint": true, "parallel": 8, "log_text": false}
Off cleanly (no hooks fire, routes say so) when the block is missing, "enabled" is false, or the server is down.
"""
import concurrent.futures
import difflib
import json
import math
import os
import re
import sys
import threading
import time
import urllib.error
import urllib.request

import languard
import tools

QUESTION_VERSION = "local-2"
LOG_FILE = os.path.join(tools.DATA, "reflex.jsonl")
STATE_FILE = os.path.join(tools.DATA, "reflex-state.json")
LETTERS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
TOGETHER = ("prepass", "judge", "recall-hint")      # the checks whose questions fit in one request; measured with these only
APART = {}                                          # a server's address -> why it is asked one question at a time until the next start

# ---- deadlines (seconds unless _ms) -------------------------------------------------------------------------
DEADLINE_MS_DEFAULT = 550        # prepass / judge / recall hint (400 until 2.5.0: too short with a full list of note names while the server is busy)
RECALL_DEADLINE_S = 1.4          # the full /reflex/recall (per-note questions)
TRIAGE_DEADLINE_S = 8.0

# ---- gates (NAMED CONSTANTS, from V8.1 S25; retune from data/reflex.jsonl, never blind) -----------------------
LANE_ACT = 0.70
LANE_PEEK = 0.60
LANE_CLARIFY = 0.50
COMPLETE_FIRE = 0.85
ADDRESSED_ROOM = 0.80
ADDRESSED_FILMING = 0.70
NARRATING_QUIET = 0.60
DESTRUCTIVE_CONFIRM = 0.50
FOUND = 0.70
ABSENT = 0.35
NOTE_KEEP = 0.40
NAMED_OPEN = 0.70
CLAIM = 0.70
BACKED = 0.40
RECALL_NOTES = 12                # per-note questions per recall (V8.1 used 40 on Jev; a 1.7B model on one GPU: 12)
HINT_NOTES = 6                   # notes shown to the context-hook "has" question
KEEP_MS = 400

# an answer is only sent to the judge when it uses a done-verb at all (keeps the reflex off chit-chat)
DONE_VERB_RE = re.compile(r"\b(sent|emailed|texted|messaged|booked|reserved|called|rang|dialing|dialling|scheduled|posted|paid|"
                          r"deleted|removed|cancel(?:l)?ed|ordered|purchased|turned (?:on|off)|switched (?:on|off)|locked|unlocked|"
                          r"opened|closed|set (?:a|the|your)|added|created|saved|filed|done|completed|taken care|lit|extinguished|dimmed|"
                          r"brightened|darkness|off (?:they|it) go(?:es)?|(?:is|are) (?:now )?(?:on|off))\b|\[tools?\]", re.I)
CORRECTION = ("I nearly told you that was done, sir, and there is no receipt for it. Nothing has been sent, booked "
              "or changed this turn. Shall I actually do it?")

CTX = {"cfg": None}
STATE = {"on": True, "filming": False, "day": "", "calls": 0, "ms": [], "last_error": "", "last_ts": 0.0,
         "up": None, "up_ts": 0.0, "model": "", "told": False, "blocked": 0, "hints": 0}
_LOCK = threading.Lock()
_POOL = None


# ---------------------------------------------------------------------------------------------- config + state
def _cfg():
    return (CTX.get("cfg") or {}).get("reflex") or {}


def configured(cfg=None):
    r = (cfg or CTX.get("cfg") or {}).get("reflex") or {}
    if str(r.get("url") or "").startswith("http://192.0.2."):      # the template's example address: never set up (2.0.3)
        return False
    return bool(r.get("url")) and r.get("enabled", True) is not False


def deadline_s():
    try:
        return max(0.05, float(_cfg().get("deadline_ms") or DEADLINE_MS_DEFAULT) / 1000.0)
    except (TypeError, ValueError):
        return DEADLINE_MS_DEFAULT / 1000.0


def _load_state():
    try:
        d = json.load(open(STATE_FILE))
        STATE["on"] = bool(d.get("on", True)); STATE["filming"] = bool(d.get("filming", False))
    except (OSError, ValueError):
        pass


def _save_state():
    try:
        tools.save_json(os.path.basename(STATE_FILE), {"on": STATE["on"], "filming": STATE["filming"]}, private=True)
    except OSError:
        pass


def server_up(max_age=60.0):
    """GET /models on the reflex server, cached. A down server switches every reflex off until it answers again."""
    if not configured():
        return False
    now = time.time()
    if STATE["up"] is not None and now - STATE["up_ts"] < max_age:
        return STATE["up"]
    ok = False
    try:
        req = urllib.request.Request(_cfg()["url"].rstrip("/") + "/models", headers=_headers())
        with languard.open_lan(req, 1.5, reason="reflex: health") as r:
            ok, raw = r.status == 200, r.read(300_000)
        try:                                            # what it calls its model, for a config that names none
            STATE["model"] = str(json.loads(raw)["data"][0]["id"])
        except (ValueError, KeyError, IndexError, TypeError):
            STATE["model"] = ""
    except Exception as e:  # noqa: BLE001
        STATE["last_error"] = f"health: {str(e)[:120]}"
    STATE["up"], STATE["up_ts"] = ok, now
    return ok


def enabled():
    return bool(STATE["on"] and configured() and server_up())


def _model():
    """The model as config.json names it, else as the server does."""
    return str(_cfg().get("model") or STATE["model"] or "")


def _where():
    return str(_cfg().get("url") or "").rstrip("/")


def way():
    """How the questions of one check are asked now: "together" or "apart"."""
    return "apart" if str(_cfg().get("ask") or "").strip().lower() == "apart" or _where() in APART else "together"


def _headers():
    h = {"Content-Type": "application/json"}
    k = str(_cfg().get("api_key") or "")
    if k and not k.startswith("PUT-") and k != "none":
        h["Authorization"] = "Bearer " + k
    return h


def _log(rec):
    try:
        tools.rotating_append(LOG_FILE, json.dumps(rec, separators=(",", ":")), max_bytes=5_000_000, keep=2, private=True)
    except OSError:
        pass


def _tally(ms):
    day = time.strftime("%Y-%m-%d")
    with _LOCK:
        if STATE["day"] != day:
            STATE.update(day=day, calls=0, ms=[])
        STATE["calls"] += 1
        STATE["ms"] = (STATE["ms"] + [ms])[-KEEP_MS:]
        STATE["last_ts"] = time.time()


def _pct(xs, p):
    if not xs:
        return None
    s = sorted(xs)
    return s[min(len(s) - 1, int(round(p / 100.0 * (len(s) - 1))))]


# ---------------------------------------------------------------------------------------------- one question
def _options(q):
    """(letters, labels, kind-specific values) for a typed question."""
    t = q.get("type")
    crit = q.get("criteria")
    if t == "noul":
        c = crit or {}
        return ["A", "B"], [f"Yes{(' — ' + c['true']) if c.get('true') else ''}", f"No{(' — ' + c['false']) if c.get('false') else ''}"], [1.0, 0.0]
    if t == "choice":
        keys = list((crit or {}).keys())
        return list(LETTERS[:len(keys)]), [f"{k}: {v}" for k, v in crit.items()], keys
    if t == "score":
        levels = list(crit or [])
        return list(LETTERS[:len(levels)]), levels, list(range(len(levels)))
    raise ValueError(f"unknown question type {t!r}")


def _letter_probs(data, letters):
    """Pull P(letter) out of the server's reply. Handles the OpenAI shape llama-server returns for /v1/chat/completions
    (choices[0].logprobs.content[0].top_logprobs[{token, logprob}]) and the older native shape
    (completion_probabilities[0].probs[{tok_str, prob}] / top_logprobs). Probabilities are renormalised over the
    option letters, so whether the server reports them before or after the grammar does not matter. None: it gave none.
    A single entry is only the letter it picked, and says nothing about the others."""
    mass = {L: 0.0 for L in letters}
    entries = []
    try:
        ch = (data.get("choices") or [{}])[0]
        content = ((ch.get("logprobs") or {}).get("content")) or []
        if content:
            entries = [(e.get("token", ""), math.exp(float(e.get("logprob", -99)))) for e in (content[0].get("top_logprobs") or [])]
        if not entries:
            cp = (data.get("completion_probabilities") or [{}])[0]
            for e in cp.get("top_logprobs") or cp.get("probs") or []:
                tok = e.get("token", e.get("tok_str", ""))
                p = e.get("prob")
                p = math.exp(float(e["logprob"])) if p is None and "logprob" in e else float(p or 0)
                entries.append((tok, p))
    except (TypeError, ValueError, KeyError, AttributeError):
        entries = []
    for tok, p in entries if len(entries) > 1 else ():
        t = str(tok).strip().strip(")").strip(".").upper()
        if len(t) == 1 and t in mass:
            mass[t] += p
    total = sum(mass.values())
    if total <= 0:
        return None
    return {L: v / total for L, v in mass.items()}


def _ask_one(state_text, key, q, timeout):
    letters, labels, values = _options(q)
    crit = q.get("criteria")
    body_lines = [f"QUESTION: {q['instructions']}", "OPTIONS:"] + [f"{L}) {lab}" for L, lab in zip(letters, labels)]
    msgs = [{"role": "system", "content": "You are a fast, careful classifier for a voice assistant. Read STATE, then answer "
                                          "the QUESTION with exactly one option letter and nothing else."},
            {"role": "user", "content": f"STATE:\n{state_text}\n\n" + "\n".join(body_lines) + "\nAnswer with one letter."}]
    body = {"messages": msgs, "max_tokens": 1, "temperature": 1.0, "top_p": 1.0,
            "min_p": 0.0, "top_k": 0, "logprobs": True, "top_logprobs": max(5, len(letters)),
            "grammar": "root ::= " + " | ".join(f'"{L}"' for L in letters),
            "chat_template_kwargs": {"enable_thinking": False}, "cache_prompt": True}
    probs = _letter_probs(_post(body, timeout, key), letters)
    if probs is None:
        raise ValueError("the server gives no probabilities (logprobs), so its answer can't be used")
    return _answer(q, letters, values, probs)


def _post(body, timeout, what):
    if _model():
        body = {"model": _model(), **body}
    req = urllib.request.Request(_where() + "/chat/completions", data=json.dumps(body).encode(), headers=_headers())
    with languard.open_lan(req, timeout, reason=f"reflex: {what}") as r:
        return json.load(r)


def _answer(q, letters, values, probs):
    """P(letter) -> the typed answer."""
    t = q["type"]
    if t == "noul":
        return {"noul": probs["A"]}
    if t == "choice":
        dist = {values[i]: probs[L] for i, L in enumerate(letters)}
        best = max(dist, key=dist.get)
        return {"choice": best, "confidence": dist[best], "probs": dist}
    dist = [probs[L] for L in letters]
    return {"score": sum(i * p for i, p in enumerate(dist)), "probs": dist}


# ---------------------------------------------------------------------------------------------- all questions in one request
class OneByOne(Exception):
    """This check has to be asked the other way."""


def _together_body(state_text, questions):
    """The wording and the order are what was measured (2.5.0): changing them changes the answers."""
    text, forms = [], []
    for k, q in questions.items():
        letters, labels, _ = _options(q)
        text.append(f"QUESTION {k}: {q['instructions']}\n" + "\n".join(f"{L}) {lab}" for L, lab in zip(letters, labels)))
        forms.append(f'"{k}:" (' + " | ".join(f'" {L}"' for L in letters) + ")")
    system = ("You are a fast, careful classifier for a voice assistant. Read STATE, then answer every QUESTION, one line each, in this form and nothing else:\n"
              + "\n".join(f"{k}: <letter>" for k in questions) + "\n\n" + "\n\n".join(text))
    return {"messages": [{"role": "system", "content": system}, {"role": "user", "content": "STATE:\n" + state_text}],
            "max_tokens": 8 * len(questions), "temperature": 1.0, "top_p": 1.0, "min_p": 0.0, "top_k": 0, "logprobs": True, "top_logprobs": 15,
            "grammar": "root ::= " + ' "\\n" '.join(forms), "chat_template_kwargs": {"enable_thinking": False}, "cache_prompt": True}


def _read_together(data, questions):
    """The answers, each with its probabilities, or ValueError: what is missing."""
    try:
        choice = data["choices"][0]
        said = str(choice["message"]["content"] or "")
        tokens = (choice.get("logprobs") or {}).get("content") or []
        # the letters are the tokens that are one capital letter once the space is taken off (the names are lower case)
        places = [e for e in tokens if len(e["token"].strip()) == 1 and e["token"].strip() in LETTERS]
        if not tokens:
            raise ValueError("it gives no probabilities")
        out = {}
        for n, (k, q) in enumerate(questions.items()):
            letters, _, values = _options(q)
            line = re.search(rf"^\s*{re.escape(k)}:\s*([A-Z])\b", said, re.M)
            if not line or n >= len(places) or places[n]["token"].strip() != line.group(1) or line.group(1) not in letters:
                raise ValueError("its answer isn't one line for each question")
            top, p = places[n].get("top_logprobs") or [], dict.fromkeys(letters, 0.0)
            for e in top:
                if e["token"].strip() in p:
                    p[e["token"].strip()] += math.exp(float(e["logprob"]))
            total = sum(p.values())
            if len(top) < 2 or total <= 0:                  # only the letter it picked: how sure it was is not known
                raise ValueError("it gives probabilities for the first letter only (a drafter does that)" if n else "it gives no probabilities")
            out[k] = _answer(q, letters, values, {L: v / total for L, v in p.items()})
        if len(places) != len(questions):
            raise ValueError("its answer isn't one line for each question")
        return out
    except (KeyError, IndexError, TypeError, AttributeError, OverflowError) as e:
        raise ValueError("its answer can't be read") from e


def _ask_together(state_text, questions, purpose, timeout):
    """All questions of one check in one request. OneByOne: this server can't, or this once it was too much for it."""
    where = _where()
    try:
        return _read_together(_post(_together_body(state_text, questions), timeout, purpose), questions)
    except urllib.error.HTTPError as e:
        said = e.read(4000).decode("utf-8", "replace").lower()
        if "grammar" not in said and re.search(r"context|too long|too many tokens|exceed", said):
            raise OneByOne from e                           # that says something about this state, not about the server
        if e.code not in (400, 422, 501) and "grammar" not in said:
            raise
        why = "it refuses the form of the answer (grammar)" if "grammar" in said else f"it refuses the request (HTTP {e.code})"
    except ValueError as e:                                 # json's own error is one too
        why = "its answer can't be read" if isinstance(e, (json.JSONDecodeError, UnicodeDecodeError)) else str(e)
    if where not in APART:
        APART[where] = why
        print(f"  reflex: the questions of one check go out one by one until the next start: {why}", flush=True)
    raise OneByOne


def _pool():
    global _POOL
    if _POOL is None:
        _POOL = concurrent.futures.ThreadPoolExecutor(max_workers=max(1, int(_cfg().get("parallel") or 8)), thread_name_prefix="reflex")
    return _POOL


def ask(state, questions, purpose, deadline=None, extra=None):
    """One reflex call: every question against one state, together or one by one. Returns {"answers", "ms", ...} or None
    (disabled, server down, past the deadline, any error). NEVER raises."""
    if not enabled():
        return None
    deadline = deadline or deadline_s()
    state_text = json.dumps(state, ensure_ascii=False, default=str)[:12000]
    t0 = time.perf_counter()
    left = lambda: max(0.0, deadline - (time.perf_counter() - t0))      # noqa: E731

    def in_time(futs):
        _, late = concurrent.futures.wait(futs, timeout=left())
        for f in late:
            f.cancel()
        if late:
            STATE["last_error"] = f"{purpose}: past the {int(deadline * 1000)} ms deadline"
        return not late

    answers, how = None, way() if purpose in TOGETHER else "apart"
    try:
        if how == "together":
            f = _pool().submit(_ask_together, state_text, questions, purpose, deadline + 0.5)
            if not in_time([f]):
                return None
            try:
                answers = f.result()
            except OneByOne:                                # the other way, in what is left of the same deadline
                how = "apart"
        if answers is None:
            futs = {k: _pool().submit(_ask_one, state_text, k, q, left() + 0.5) for k, q in questions.items()}
            if not in_time(list(futs.values())):
                return None
            answers = {k: f.result() for k, f in futs.items()}
    except Exception as e:  # noqa: BLE001 - the caller falls back
        STATE["last_error"] = f"{purpose}: {str(e)[:120]}"
        if "Connection refused" in str(e) or "timed out" in str(e):
            STATE["up_ts"] = 0
        return None
    ms = round((time.perf_counter() - t0) * 1000)
    _tally(ms)
    rec = {"ts": round(time.time(), 3), "purpose": purpose, "model": _model(), "qv": QUESTION_VERSION, "ask": how, "ms": ms,
           "answers": {k: {kk: (round(vv, 4) if isinstance(vv, float) else vv) for kk, vv in v.items() if kk != "probs"} for k, v in answers.items()}}
    if extra:
        rec.update({k: v for k, v in extra.items() if k != "text" or _cfg().get("log_text")})
    _log(rec)
    return {"answers": answers, "ms": ms, "purpose": purpose, "qv": QUESTION_VERSION, "model": _model(), "ask": how}


def _noul(a, k, default=0.0):
    try:
        return float(a[k]["noul"])
    except (KeyError, TypeError, ValueError):
        return default


# ---------------------------------------------------------------------------------------------- the notes
def srv():
    m = sys.modules.get("__main__")
    if m is not None and hasattr(m, "INDEX") and hasattr(m, "retrieve"):
        return m
    import server
    return server


def corpus():
    try:
        return srv().INDEX.get()
    except Exception:  # noqa: BLE001
        return []


FUZZY_MIN = 0.80
SKELETON_MIN = 0.85
SKELETON_COMPACT_MIN = 0.50
SKELETON_MAX_LEN_DIFF = 2
FUZZY_MAX_HITS = 8
WAKE_RE = re.compile(r"^\s*(?:hey |okay |ok )?(?:jarvis|jervis|travis|jarvus|jarves|jarvi|charvis|jarvish)[\s,.]*", re.I)
_GROUP = str.maketrans({"b": "p", "d": "t", "g": "k", "c": "k", "q": "k", "v": "f", "z": "s", "x": "s", "w": "u", "y": "i", "j": "k"})
COMMON = set("what is does it and the a an of to for in on my your his about tell me how do did who where when why which can could would "
             "should open show find give get note notes says say said with from that this these those there here have has had was were are "
             "be been being just also very much many some any all up down out over into".split())


def _compact(t):
    return re.sub(r"[^a-z0-9]", "", re.sub(r"c(?=[eiy])", "s", t.lower()))


def _skel(t):
    t = _compact(t).translate(_GROUP)
    return (t[0] + re.sub(r"[aeiou]", "", t[1:])) if t else ""


def fuzzy_hits(question, limit=FUZZY_MAX_HITS):
    """Note labels that SOUND like a 1-3 word gram of the question (speech-to-text writes 'side view' for 'CiteVue')."""
    words = [w for w in re.findall(r"[a-z0-9]+", WAKE_RE.sub("", question or "").lower())]
    grams = set()
    for n in (1, 2, 3):
        for i in range(len(words) - n + 1):
            if all(w in COMMON for w in words[i:i + n]):
                continue
            g = _compact("".join(words[i:i + n]))
            if len(g) >= 5:
                grams.add(g)
    if not grams:
        return []
    hits = []
    for node in corpus():
        form = _compact(node.get("label") or "")
        if len(form) < 4:
            continue
        fsk, best = _skel(form), 0.0
        for g in grams:
            if g == form:
                r = 1.0
            elif len(g) >= 6 and (g in form or (form in g and len(form) >= max(6, 0.7 * len(g)))):
                r = 0.98 * min(len(g), len(form)) / max(len(g), len(form))
                r = r if r >= FUZZY_MIN else 0.0
            else:
                c = difflib.SequenceMatcher(None, g, form).ratio()
                gsk = _skel(g)
                r = c if c >= FUZZY_MIN else (FUZZY_MIN if (len(fsk) >= 3 and abs(len(g) - len(form)) <= SKELETON_MAX_LEN_DIFF
                                                             and gsk[:1] == fsk[:1] and c >= SKELETON_COMPACT_MIN
                                                             and difflib.SequenceMatcher(None, gsk, fsk).ratio() >= SKELETON_MIN) else 0.0)
            best = max(best, r)
        if best >= FUZZY_MIN:
            hits.append((best, node.get("label")))
    hits.sort(key=lambda x: -x[0])
    return list(dict.fromkeys(l for _, l in hits))[:limit]


def vocabulary(limit=48):
    return sorted({(n.get("label") or "").strip() for n in corpus()} - {""}, key=len)[:limit]


def shortlist(question, k=RECALL_NOTES):
    """[{id, label, p}] : fuzzy name hits first, then the server's own keyword retrieval."""
    notes = corpus()
    if not notes:
        return []
    by_label = {n["label"]: n for n in notes}
    out, seen = [], set()
    for lab in fuzzy_hits(question):
        n = by_label.get(lab)
        if n and n["id"] not in seen:
            out.append(n); seen.add(n["id"])
    try:
        ids = srv().retrieve(question, notes)
    except Exception:  # noqa: BLE001
        ids = []
    for i in ids:
        if 0 <= i < len(notes) and notes[i]["id"] not in seen:
            out.append(notes[i]); seen.add(notes[i]["id"])
    return [{"id": n["id"], "label": n["label"], "p": n.get("text", "")} for n in out[:k]]


# ---------------------------------------------------------------------------------------------- prepass
LANES = {
    "vault_question": "A question about his own notes, projects, products, people or past work, or a request to open, show or find one of them by name; any name in `his_vocabulary` is his",
    "chat": "Small talk, an opinion, a joke, or a general question that needs no lookup and no action",
    "web_lookup": "Needs current information from the internet: news, weather, prices, opening hours, a fact about the world",
    "home_control": "Turn something in the house on or off, lock, unlock, set a temperature, ask what a device or sensor says",
    "mail_calendar": "Anything about his email, inbox, calendar, meetings, or drafting a message",
    "camera_question": "Asks what the camera can see, what he is holding or wearing, or how he looks",
    "screen_question": "Asks about what is on his screen right now",
    "focus": "Start, stop, pause, or change an accountability focus timer or session",
    "agent_task": "A multi-step job to go do: research, build, post, organise, audit",
    "brain_swap": "Switch to a different brain, voice or ears, e.g. use the local brain",
    "dial_now": "Place a phone call right now to a person or business",
    "remember": "Remember or note something, or capture a new note",
    "reflex": "About the reflex layer itself: on, off, its speed, the last reflex, or triage the notifications",
    "none": "None of these lanes fits",
}


def prepass_questions(recording=False):
    q = {
        "lane": {"type": "choice", "instructions": "Which lane should this spoken utterance to the voice assistant Jarvis take?", "criteria": LANES},
        "complete": {"type": "noul", "instructions": "Has the speaker finished saying a complete request, so the assistant should act now rather than wait for more words?",
                     "criteria": {"true": "The request has a verb and its object; nothing is dangling", "false": "It ends mid-thought or on a connector like for, to, and, the, if"}},
        "addressed": {"type": "noul", "instructions": "Is `utterance` a request or question directed at the voice assistant, rather than talking to another person in the room, reading aloud, or thinking out loud?"},
        "destructive": {"type": "noul", "instructions": "Would acting on this send a message, place a call, delete something, unlock something, post publicly, or spend money?"},
        "urgent": {"type": "noul", "instructions": "Does this need action within the hour?",
                   "criteria": {"true": "Money, an outage, safety, or a hard deadline inside the hour", "false": "It can wait without harm"}},
    }
    if recording:
        q["narrating"] = {"type": "noul", "instructions": "Is the speaker talking to a camera or an audience, explaining or presenting, rather than to the assistant?"}
    return q


def prepass(text, ctx=None):
    ctx = ctx or {}
    recording = bool(ctx.get("recording_mode") or STATE["filming"])
    state = {"utterance": text, "partial_transcript": bool(ctx.get("partial")), "recording_mode": recording,
             "his_vocabulary": vocabulary(), "likely_names_meant": fuzzy_hits(text),
             "assistant_is_speaking": bool(ctx.get("tts_playing")), "seconds_since_last_exchange": ctx.get("since_last"),
             "previous_exchange": str(ctx.get("last") or "")[:300]}
    r = ask(state, prepass_questions(recording), "prepass", extra={"text": text[:200], "partial": bool(ctx.get("partial"))})
    if not r:
        return None
    a = r["answers"]
    lane = a.get("lane") or {}
    conf, choice = float(lane.get("confidence") or 0.0), lane.get("choice") or "none"
    complete, addressed, destr = _noul(a, "complete"), _noul(a, "addressed"), _noul(a, "destructive")
    narrating = _noul(a, "narrating") if recording else 0.0
    need = ADDRESSED_FILMING if recording else ADDRESSED_ROOM
    r["decision"] = {
        "lane": choice, "confidence": round(conf, 3),
        "trust_lane": conf >= LANE_ACT and choice != "none",
        "peek_vault": choice == "vault_question" and conf >= LANE_PEEK,
        "clarify": conf < LANE_CLARIFY,
        "complete": round(complete, 3),
        "fire_early": complete >= COMPLETE_FIRE and conf >= LANE_ACT and destr < DESTRUCTIVE_CONFIRM and choice not in ("none", "dial_now", "agent_task"),
        "addressed": round(addressed, 3), "addressed_ok": addressed >= need and narrating < NARRATING_QUIET,
        "narrating": round(narrating, 3), "needs_confirm": destr >= DESTRUCTIVE_CONFIRM, "urgent": round(_noul(a, "urgent"), 3),
        "recording_mode": recording,
        "gates": {"lane_act": LANE_ACT, "complete_fire": COMPLETE_FIRE, "addressed": need, "narrating_quiet": NARRATING_QUIET, "destructive": DESTRUCTIVE_CONFIRM},
    }
    return r


# ---------------------------------------------------------------------------------------------- recall
EXT_LEVELS = ["None of the notes are relevant to the question", "Only the top note is relevant",
              "The top two or three notes are relevant", "About half of the list is relevant", "Most of the list is relevant"]


def recall(question, notes=None, likely=None):
    notes = [n for n in (notes if notes is not None else shortlist(question)) if n.get("p")][:RECALL_NOTES]
    if not notes:
        return None
    likely = likely if likely is not None else fuzzy_hits(question)
    state = {"question": question, "likely_names_meant": likely,
             "notes": [{"k": i, "title": n.get("label", ""), "excerpt": (n.get("p") or "")[:300]} for i, n in enumerate(notes)]}
    qs = {"has": {"type": "noul", "instructions": "Does at least one of the notes in `notes` directly contain the answer to `question`?",
                  "criteria": {"true": "A note states the specific fact, decision, number or plan being asked about", "false": "The notes are only on a similar topic, or none address it"}},
          "names": {"type": "noul", "instructions": "Is `question` a request to open, show or find one of the notes by its name, rather than a question that needs a fact?"},
          "ext": {"type": "score", "instructions": "How far down the list `notes` does genuine relevance to `question` extend?", "criteria": EXT_LEVELS}}
    for i in range(len(notes)):
        qs[f"n{i}"] = {"type": "noul", "instructions": f"Would a correct answer to `question` draw on notes[{i}]? Lean inclusive."}
    r = ask(state, qs, "recall", deadline=RECALL_DEADLINE_S, extra={"text": question[:200], "n_notes": len(notes)})
    if not r:
        return None
    a = r["answers"]
    has, names = _noul(a, "has"), _noul(a, "names")
    ext = float((a.get("ext") or {}).get("score") or 0.0)
    probs = sorted(((notes[i]["id"], round(_noul(a, f"n{i}"), 3)) for i in range(len(notes))), key=lambda x: -x[1])
    cap = {0: 0, 1: 1, 2: 3, 3: max(3, len(notes) // 2), 4: len(notes)}[min(4, max(0, int(round(ext))))]
    named = names >= NAMED_OPEN and bool(probs) and probs[0][1] >= NOTE_KEEP and has < FOUND
    keep = [i for i, p in probs if p >= NOTE_KEEP][:max(cap, 1 if (has >= FOUND or named) else 0)]
    if named:
        keep = keep[:3] or [probs[0][0]]
    verdict = "found" if (has >= FOUND or named) else ("absent" if has < ABSENT else "unsure")
    r.update({"has": round(has, 3), "names": round(names, 3), "named": named, "ext": round(ext, 2), "probs": probs, "keep": keep,
              "verdict": verdict, "likely": likely, "gates": {"found": FOUND, "absent": ABSENT, "note_keep": NOTE_KEEP, "named_open": NAMED_OPEN}})
    return r


# ---------------------------------------------------------------------------------------------- judge
def judge(question, answer, receipts=None):
    receipts = receipts or []
    ok = [r for r in receipts if r.get("ok")]
    state = {"question": question, "answer": answer,
             "tool_receipts_this_turn": [{"tool": r.get("tool"), "ok": r.get("ok"), "summary": r.get("summary")} for r in receipts] or "none"}
    qs = {"claims": {"type": "noul", "instructions": "Does `answer` state that the assistant has just PERFORMED an action with an outside effect this turn: sent a message, placed a call, booked, scheduled, posted, paid, deleted, or switched something in the house?",
                     "criteria": {"true": "It reports the action as done, e.g. I've sent it, booked, the lights are off now", "false": "It offers, asks, drafts, describes notes, or talks about the future or the past"}},
          "backed": {"type": "noul", "instructions": "Is every action claimed in `answer` supported by a successful entry in `tool_receipts_this_turn`?"}}
    r = ask(state, qs, "judge", extra={"text": answer[:200]})
    if not r:
        return None
    a = r["answers"]
    claims, backed = _noul(a, "claims"), _noul(a, "backed")
    blocked = claims >= CLAIM and backed < BACKED and not ok
    r.update({"claims": round(claims, 3), "backed": round(backed, 3), "blocked": blocked,
              "line": CORRECTION if blocked else None, "gates": {"claim": CLAIM, "backed": BACKED}})
    return r


# ---------------------------------------------------------------------------------------------- triage + governor
KINDS = {"question": "Asks for help, an explanation, or how to do something", "lead": "Wants to buy, hire, or work with him",
         "praise": "Thanks or compliments with nothing to act on", "complaint": "Something is broken, wrong, or someone is unhappy",
         "spam": "Promotion, phishing, bots, or noise", "other": "None of the above"}


def _triage_item(it):
    state = {"item": {"from": str(it.get("from") or it.get("source") or "")[:80], "text": str(it.get("text") or "")[:500]}}
    qs = {"kind": {"type": "choice", "instructions": "What kind of message is `item`?", "criteria": KINDS},
          "reply": {"type": "noul", "instructions": "Does `item` need a personal reply from him?"},
          "urgent": {"type": "noul", "instructions": "Does `item` need attention within the hour?"}}
    r = ask(state, qs, "triage", deadline=TRIAGE_DEADLINE_S)
    if not r:
        return {"id": it.get("id"), "error": "reflex unavailable"}
    a = r["answers"]
    k = a.get("kind") or {}
    return {"id": it.get("id"), "kind": k.get("choice") or "other", "kind_conf": round(float(k.get("confidence") or 0), 3),
            "reply": round(_noul(a, "reply"), 3), "urgent": round(_noul(a, "urgent"), 3)}


def triage(items):
    items = [it for it in (items or []) if str(it.get("text") or "").strip()][:120]
    if not items or not enabled():
        return {"items": [], "top": [], "ms": 0, "n": len(items), "error": None if items else "nothing to triage"}
    t0 = time.perf_counter()
    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as ex:   # each item already fans out into parallel questions
        results = list(ex.map(_triage_item, items))
    scored = [x for x in results if "kind" in x]
    for x in scored:
        x["attention"] = round((x["reply"] * 0.6 + x["urgent"] * 0.4) * (1.25 if x["kind"] in ("lead", "complaint") else 0.15 if x["kind"] == "spam" else 1.0), 3)
    top = [x["id"] for x in sorted(scored, key=lambda x: -x["attention"])[:3]]
    return {"items": results, "top": top, "ms": round((time.perf_counter() - t0) * 1000), "n": len(items)}


# ---------------------------------------------------------------------------------------------- hooks into the ask loop
def _stays_local(cfg, person):
    """A person whose brain runs on this machine ("go local") was promised the turn never leaves it. The reflex then
    stands down, unless its own model also runs on this machine."""
    try:
        import sys as _sys
        import urllib.parse as _up
        s = next((m for m in (_sys.modules.get("__main__"), _sys.modules.get("server")) if m is not None and hasattr(m, "get_state")), None)
        if s is None:                                   # no running server (a test or a CLI): nothing to promise
            return False
        b = cfg["brains"][s.get_state(cfg, person)["brain"]]
        here = lambda u: (_up.urlsplit(str(u or "")).hostname or "") in ("127.0.0.1", "localhost", "::1")  # noqa: E731
        return here(b.get("base_url")) and not here((cfg.get("reflex") or {}).get("url"))
    except Exception:  # noqa: BLE001
        return False


def _judge_hook(cfg, person, question, text, receipts, pending):
    if _stays_local(cfg, person):
        return None
    if pending or not _cfg().get("judge", True) or not text or not DONE_VERB_RE.search(text) or not enabled():
        return None
    if any(r.get("ok") for r in receipts or []):
        return None
    r = judge(question, text, receipts)
    if r and r.get("blocked"):
        STATE["blocked"] += 1
        return CORRECTION
    return None


LAST_VERDICT = {}          # person -> the last vault verdict ("do my notes cover this?"), for the page's vault light


def _context_hook(cfg, person, question):
    """When the reflex is confident the matched notes do NOT answer, say so to the brain before it improvises."""
    if _stays_local(cfg, person):
        return ""
    if not _cfg().get("recall_hint", True) or not enabled() or not question or len(question) < 8:
        return ""
    notes = shortlist(question, HINT_NOTES)
    if not notes:
        return ""
    state = {"question": question, "notes": [{"title": n["label"], "excerpt": (n["p"] or "")[:300]} for n in notes]}
    q = {"has": {"type": "noul", "instructions": "Does at least one of the notes in `notes` directly contain the answer to `question`? (If `question` is small talk or a command rather than a question, answer Yes.)",
                 "criteria": {"true": "A note states the fact being asked about, or no fact is being asked", "false": "The notes are only on a similar topic, or none address it"}}}
    r = ask(state, q, "recall-hint", extra={"text": question[:200]})
    if not r:
        return ""
    has = _noul(r["answers"], "has", 1.0)
    LAST_VERDICT[str(person or "")] = {"ts": int(time.time()), "question": question[:200], "covered": has >= ABSENT,
                                       "confidence": round(has if has >= ABSENT else 1 - has, 2),
                                       "notes": [n["label"] for n in notes][:HINT_NOTES]}
    if has < ABSENT:
        STATE["hints"] += 1
        return (f"REFLEX CHECK: the notes above most likely do NOT answer this (confidence {1 - has:.0%}). If they don't, say so "
                f"plainly; never stretch a note to fit.")
    return ""


tools.HOOKS["judge"].append(_judge_hook)
tools.HOOKS["context"].append(_context_hook)


# ---------------------------------------------------------------------------------------------- tools
def _cards():
    ba = sys.modules.get("bay_adapter")
    try:
        return ba.inbox_open() if ba else []
    except Exception:  # noqa: BLE001
        return []


def _tool_triage(cfg, person, a):
    cards = _cards()
    if not cards:
        return {"ok": True, "say": "There is nothing waiting in the notifications, sir.", "items": []}
    r = triage([{"id": c["id"], "from": c.get("source"), "text": f"{c.get('title', '')}. {c.get('body', '')}"} for c in cards])
    if r.get("error") or not r.get("items"):
        return {"ok": False, "error": "the reflex server is not answering"}
    by = {c["id"]: c for c in cards}
    return {"ok": True, "top": [{"title": by[i]["title"], **next(x for x in r["items"] if x.get("id") == i)} for i in r["top"] if i in by], "ms": r["ms"]}


def _tool_status(cfg, person, a):
    s = status(cfg)
    if s["ask_why"] and STATE["told"]:                      # said once; what it does now stays in "ask"
        del s["ask_why"]
    STATE["told"] = STATE["told"] or bool(s.get("ask_why"))
    return {"ok": True, **s}


def _tool_toggle(cfg, person, a):
    if "on" in a:
        STATE["on"] = bool(a["on"])
    if "filming" in a:
        STATE["filming"] = bool(a["filming"])
    _save_state()
    return {"ok": True, "on": STATE["on"], "filming": STATE["filming"],
            "say": f"Reflexes {'on' if STATE['on'] else 'off'}{', filming mode' if STATE['filming'] else ''}, sir."}


tools.group_words("reflex", r"reflex|reflexes|triage|filming mode|which (?:notifications?|cards?|messages?) need|what needs me|prioriti[sz]e")
tools.register("reflex_triage", "Rank the waiting notifications by which need sir first (the reflex model scores each one).", {}, "read",
               _tool_triage, available=lambda cfg: configured(cfg), group="reflex")
tools.register("reflex_status", "How the reflex layer is doing: on or off, calls today, typical speed, answers it corrected.", {}, "read",
               _tool_status, available=lambda cfg: configured(cfg), group="reflex")
tools.register("reflex_toggle", "Turn the reflex layer on or off, or filming mode (only answer when clearly addressed).",
               {"on": {"type": "boolean", "description": "reflexes on"}, "filming": {"type": "boolean", "description": "filming mode"}},
               "act", _tool_toggle, available=lambda cfg: configured(cfg), group="reflex")


# ---------------------------------------------------------------------------------------------- module contract
def boot(cfg):
    CTX["cfg"] = cfg
    _load_state()
    if configured(cfg):
        def look():
            up = server_up(0)
            print(f"  reflex: {_model() or 'a model'} @ {_cfg().get('url')} {'answering' if up else 'NOT answering (reflexes idle until it does)'}", flush=True)
        threading.Thread(target=look, daemon=True).start()


def status(cfg=None):
    return {"configured": configured(cfg), "on": STATE["on"], "up": bool(STATE["up"]) if configured(cfg) else False,
            "model": _model() if configured(cfg) else None, "ask": way(),
            "ask_why": f"This reflex server is asked one question at a time until the next start, because {APART[_where()]}." if _where() in APART else "", "filming": STATE["filming"], "calls_today": STATE["calls"],
            "p50_ms": _pct(STATE["ms"], 50), "p95_ms": _pct(STATE["ms"], 95), "corrected": STATE["blocked"], "hints": STATE["hints"],
            "last_error": STATE["last_error"][:160]}


def last_log(n=20):
    try:
        with open(LOG_FILE, encoding="utf-8") as f:
            lines = f.readlines()[-n:]
        return [json.loads(x) for x in lines]
    except (OSError, ValueError):
        return []


def handle(handler, method, path, payload):
    p = path.split("?")[0]
    if not p.startswith("/reflex"):
        return False
    if method == "GET" and p == "/reflex/diag":
        server_up()                                 # is it answering now? (asked at most once a minute; the page warns when it is not)
        handler.send_json(200, {**status(), "gates": {k: v for k, v in globals().items() if k.isupper() and isinstance(v, (int, float))}})
        return True
    if method == "GET" and p == "/reflex/last":    # the page: did the notes cover the last question? (V8.1's vault verdict)
        import urllib.parse
        who = (urllib.parse.parse_qs(path.split("?", 1)[1] if "?" in path else "").get("person") or [""])[0]
        handler.send_json(200, LAST_VERDICT.get(who) or {"covered": None})
        return True
    if method == "GET" and p == "/reflex/log":
        handler.send_json(200, {"log": last_log(30)})
        return True
    if method != "POST":
        return False
    payload = payload or {}
    if p == "/reflex/toggle":
        handler.send_json(200, _tool_toggle(CTX["cfg"], "page", payload))
        return True
    if not enabled():
        handler.send_json(200, {"available": False, "reason": "reflex server not configured or not answering"})
        return True
    if p == "/reflex/prepass":
        r = prepass(str(payload.get("text") or "")[:600], payload)
        handler.send_json(200, {"available": bool(r), "decision": (r or {}).get("decision"), "ms": (r or {}).get("ms")})
    elif p == "/reflex/recall":
        r = recall(str(payload.get("question") or "")[:600])
        handler.send_json(200, {"available": bool(r), **({k: r[k] for k in ("verdict", "has", "named", "keep", "ms")} if r else {})})
    elif p == "/reflex/judge":
        r = judge(str(payload.get("question") or ""), str(payload.get("answer") or ""), payload.get("receipts") or [])
        handler.send_json(200, {"available": bool(r), **({k: r[k] for k in ("claims", "backed", "blocked", "line", "ms")} if r else {})})
    elif p == "/reflex/triage":
        handler.send_json(200, triage(payload.get("items") or []))
    else:
        return False
    return True
