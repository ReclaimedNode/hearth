#!/usr/bin/env python3
"""LANGUAGES: V8.1's multilingual mode ("switch to Spanish" / "parle-moi en français" / "back to English").

Each person has their own language (Riley can be in Spanish while Sam stays in English); a household default covers
anyone who never chose. The brain is told on every turn (a system hook), the desk's fixed lines go through /xlate.

The page API (same shapes as V8.1, plus a person):
  GET  /api/lang?person=Sam          -> {code, name, default, spoken, person}
  POST /lang      {lang, person}      -> {code, name, default, spoken, person, line}     (404 + error for an unknown one)
  POST /api/lang  {lang, person}      -> the same as /lang
  POST /xlate     {text, person}      -> {text}   a fixed English line in that person's language (cached; English: as is)

Translation runs on the household brain (bay_adapter.call_model), never on an outside service.
"""
import json
import os
import re
import threading

import tools

LANG_FILE = os.path.join(tools.DATA, "jarvis-lang.json")
XLATE_FILE = os.path.join(tools.DATA, "jarvis-xlate.json")
LOCK = threading.Lock()

LANGS = {   # code: (English name, canned in-language confirmation line)  -- V8.1's table
    "en": ("English",    "Back to the King's English, sir."),
    "es": ("Spanish",    "A sus órdenes, señor."),
    "fr": ("French",     "À votre service, monsieur."),
    "de": ("German",     "Zu Ihren Diensten, Sir."),
    "it": ("Italian",    "Al suo servizio, signore."),
    "pt": ("Portuguese", "Às suas ordens, senhor."),
    "nl": ("Dutch",      "Tot uw dienst, meneer."),
    "hi": ("Hindi",      "आपकी सेवा में, सर।"),
    "ur": ("Urdu",       "حاضر ہوں، سر۔"),
    "ar": ("Arabic",     "في خدمتك يا سيدي."),
    "ja": ("Japanese",   "かしこまりました、サー。"),
    "ko": ("Korean",     "분부대로 하겠습니다, 서."),
    "zh": ("Chinese",    "遵命，先生。"),
    "ru": ("Russian",    "К вашим услугам, сэр."),
    "tr": ("Turkish",    "Emrinizdeyim, efendim."),
    "pl": ("Polish",     "Do usług, sir."),
}
ALIAS = {"english": "en", "spanish": "es", "español": "es", "espanol": "es", "french": "fr", "français": "fr", "francais": "fr",
         "german": "de", "deutsch": "de", "italian": "it", "italiano": "it", "portuguese": "pt", "português": "pt",
         "portugues": "pt", "dutch": "nl", "hindi": "hi", "urdu": "ur", "arabic": "ar", "japanese": "ja", "korean": "ko",
         "chinese": "zh", "mandarin": "zh", "russian": "ru", "turkish": "tr", "polish": "pl", "default": "en", "usual": "en",
         "normal": "en"}


def _load():
    try:
        d = json.load(open(LANG_FILE, encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except Exception:  # noqa: BLE001
        return {}


def _save(d):
    os.makedirs(tools.DATA, exist_ok=True)
    tmp = LANG_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False)
    os.chmod(tmp, 0o600)
    os.replace(tmp, LANG_FILE)


def code_for(said):
    k = re.sub(r"[^\w ]+", " ", str(said or "").lower()).strip()
    k = re.sub(r"^(?:back to|switch to|speak|in|the)\s+", "", k).strip()
    if k in LANGS:
        return k
    if k in ALIAS:
        return ALIAS[k]
    for w in k.split():
        if w in ALIAS:
            return ALIAS[w]
    return None


def get_lang(person=None):
    d = _load()
    c = (d.get("people") or {}).get(person or "") or d.get("default") or "en"
    return c if c in LANGS else "en"


def set_lang(person, said, household=False):
    code = code_for(said)
    if not code:
        return None
    with LOCK:
        d = _load()
        if household or not person:
            d["default"] = code
        else:
            d.setdefault("people", {})[person] = code
        _save(d)
    return code


def status(cfg=None, person=None):
    c = get_lang(person)
    out = {"code": c, "name": LANGS[c][0], "default": c == "en", "spoken": sorted(v[0] for v in LANGS.values())}
    if person:
        out["person"] = person
    if cfg is not None and person is None:
        out["household"] = _load().get("default") or "en"
    return out


# ---------------------------------------------------------------- the desk's fixed lines
_CACHE = {"d": None}


def _cache():
    if _CACHE["d"] is None:
        try:
            _CACHE["d"] = json.load(open(XLATE_FILE, encoding="utf-8"))
        except Exception:  # noqa: BLE001
            _CACHE["d"] = {}
    return _CACHE["d"]


def xlate(text, code):
    text = str(text or "").strip()[:6000]
    if code == "en" or code not in LANGS or not text:
        return text
    key = code + "|" + text
    with LOCK:
        hit = _cache().get(key)
    if hit:
        return hit
    nm = LANGS[code][0]
    system = (f"Translate the user's text into {nm}. It is a line spoken by JARVIS, a dry British-butler assistant, to the man he "
              f"calls 'sir'. Keep the tone and render 'sir' with the natural polite form in {nm}. Keep names, products, numbers, "
              "prices, dates, URLs and email addresses unchanged. Anything inside quotation marks is a command said in English: "
              f"keep it in English, exactly. Output ONLY the translation. If it is already in {nm}, return it unchanged.")
    try:
        import bay_adapter
        out, err = bay_adapter.call_model([{"role": "user", "content": text}], system=system, max_tokens=min(1500, 200 + len(text) * 2))
    except Exception as e:  # noqa: BLE001
        out, err = None, str(e)
    out = (out or "").strip()
    if err or not out:
        return text                               # brain unavailable: the line stays in English
    with LOCK:
        c = _cache()
        c[key] = out
        if len(c) > 3000:
            for old in list(c)[:500]:
                c.pop(old, None)
        try:
            tmp = XLATE_FILE + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(c, f, ensure_ascii=False)
            os.replace(tmp, XLATE_FILE)
        except OSError:
            pass
    return out


# ---------------------------------------------------------------- the brain and the tool
def _system(cfg, person, question):
    c = get_lang(person)
    if c == "en":
        return ("LANGUAGE: reply in English by default; if sir writes to you in another language, reply fluently in that same "
                "language.")
    nm = LANGS[c][0]
    return (f"LANGUAGE (non-negotiable): {person or 'sir'} has switched you to {nm}. EVERY reply, answers, quips and "
            f"acknowledgments alike, must be written entirely in {nm}, in the same butler character. Tool names and their "
            "arguments stay as they are.")


def _tool(cfg, person, a):
    said = str(a.get("language") or "")
    code = set_lang(person, said, household=bool(a.get("everyone")))
    if not code:
        raise tools.ToolError(f"I don't speak {said} yet; my repertoire runs to " + ", ".join(status()["spoken"]))
    return {"ok": True, "code": code, "name": LANGS[code][0], "say": LANGS[code][1], "lang": status(None, person)}


tools.register("set_language", "Switch the language Jarvis speaks to this person: 'switch to Spanish', 'parle-moi en français', "
               "'speak German', 'back to English'. Set everyone true only for 'everyone' / 'the whole house'.",
               {"language": {"type": "string", "description": "the language as said, in English or in itself (English for 'back to English')",
                             "required": True},
                "everyone": {"type": "boolean", "description": "the household default instead of just this person"}},
               "act", _tool, group="lang")
tools.group_words("lang", r"\b(?:spanish|español|espanol|french|français|francais|german|deutsch|italian|italiano|portuguese|"
                  r"dutch|hindi|urdu|arabic|japanese|korean|chinese|mandarin|russian|turkish|polish|english|language|"
                  r"parle|habla|sprich|speak)\b")
tools.HOOKS["system"].append(_system)


def boot(cfg):
    pass


def _person(handler, payload):
    if payload and payload.get("person"):
        return str(payload["person"])[:60]
    q = handler.path.split("?", 1)[1] if "?" in handler.path else ""
    import urllib.parse
    return (urllib.parse.parse_qs(q).get("person") or [""])[0][:60] or None


def handle(handler, method, path, payload):
    p = path.split("?")[0]
    if method == "GET" and p == "/api/lang":
        handler.send_json(200, status(None, _person(handler, payload)))
        return True
    if method == "POST" and p in ("/lang", "/api/lang"):
        person = _person(handler, payload)
        code = set_lang(person, (payload or {}).get("lang"), household=bool((payload or {}).get("everyone")))
        if not code:
            handler.send_json(404, {"error": "I don't speak that one yet, sir; my repertoire runs to " + ", ".join(status()["spoken"]) + "."})
        else:
            handler.send_json(200, {**status(None, person), "line": LANGS[code][1]})
        return True
    if method == "POST" and p == "/xlate":
        person = _person(handler, payload)
        handler.send_json(200, {"text": xlate((payload or {}).get("text"), (payload or {}).get("lang") and code_for(payload["lang"]) or get_lang(person))})
        return True
    return False
