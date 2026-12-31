#!/usr/bin/env python3
"""One streaming door to any brain on the shelf, for the Workshop, the Team and the Studio. Standard library only.

V8.2 wrote these features for one model (Claude Fable 5.2 on Anthropic's API). Here the same request, in the same
shape, goes to whichever brain the household chose:

  a LAN brain (llama.cpp, vLLM, oMLX, Ollama ...: OpenAI-compatible /chat/completions, streamed)   the default
  a cloud brain on the shelf ("api": "anthropic": the Messages API, streamed)                     only when asked

choose() picks the brain (the feature's own setting, else the brain the person is on, else the household's), and
stream() sends it. The caller always builds an Anthropic-shaped body (system, messages with text / image blocks,
output_config, thinking, speed); stream() translates it for a LAN brain and trims what that brain cannot take.

RULES (the same as every other model call in Jarvis):
  * every request goes through languard.open_model: a LAN address is checked and logged, a cloud address is refused
    unless config network.models_lan_only is false, and nothing is ever sent with a placeholder key
  * a request a server rejects for an option it does not know (HTTP 400) is retried without that option, and the
    answer is remembered per server and model, so the next call does not ask twice
  * a brain's own "extra_body" (thinking off for local reasoning models) rides on every LAN request
"""
import json
import re
import threading
import time
import urllib.error
import urllib.request

import hub_home
import languard
import money
import standby

LOCAL_MAX_TOKENS = 12000         # one answer from a LAN brain (config: <feature>.local_max_tokens, or the brain's "max_output")
LOCAL_CONTEXT = 32768            # a LAN brain's window when the shelf entry does not say ("context")
CHARS_PER_TOKEN = 3.4            # a cautious estimate for prose mixed with code
_DROPPED = {}                    # (base_url, model) -> options this server refused
_CLOUD = {}                      # base_url -> True when it is not on the LAN
_LOCK = threading.Lock()
# what a server may not know, in the order it is given up
DROP_ANTHROPIC = ("speed", "thinking", "effort", "format", "cache")
DROP_OPENAI = ("usage", "format")


ENDS = set()                     # (address, model) of the brains that have said at least once that an answer was over
SILENT = set()                   # those that never say it
ONLY = {}                        # (address, model) -> what its server doesn't take: "max_tokens" (it wants max_completion_tokens), "temperature"
CUT = "the brain's server stopped in the middle of the answer"


def habit(b):
    return str((b or {}).get("base_url") or "").rstrip("/"), (b or {}).get("model")


def suited(b, body):
    """An OpenAI-style request the way this server takes it, as far as is known. Changes body, and returns it."""
    not_taken = ONLY.get(habit(b), ())
    if "max_tokens" in not_taken and "max_tokens" in body:
        body["max_completion_tokens"] = body.pop("max_tokens")
    if "temperature" in not_taken:
        body.pop("temperature", None)
    return body


def learn(b, code, said):
    """A server refused a request (400, 422). Does it say that it is only one of these two settings? Then it is remembered. -> worth asking again"""
    low, key = str(said or "").lower(), habit(b)
    if code not in (400, 422) or (b or {}).get("api") == "anthropic" or not re.search(r"unsupported|not support|unrecogni[sz]ed|unknown|not permitted|not allowed|unexpected|deprecated|only the default|instead", low):
        return False
    for name in ("max_tokens", "temperature"):
        if re.search(rf"\b{name}\b", low) and name not in ONLY.get(key, ()):
            ONLY[key] = {*ONLY.get(key, ()), name}
            return True
    return False


# ---------------------------------------------------------------- which brain
def is_cloud(b):
    """A brain that is not on the home network (the Messages API, or any address languard would not call LAN)."""
    if (b or {}).get("api") == "anthropic" or (b or {}).get("where") == "cloud":       # "where": a master said so, because its address is only a router at home
        return True
    url = str((b or {}).get("base_url") or "")
    with _LOCK:
        if url in _CLOUD:
            return _CLOUD[url]
    try:
        languard.check_url(url)
        cloud = False
    except languard.NotLocal as e:
        if "cannot resolve" in str(e):
            return False                                  # a LAN name that is down right now: not cached, not cloud
        cloud = True
    except Exception:  # noqa: BLE001
        return False
    with _LOCK:
        _CLOUD[url] = cloud
    return cloud


def usable(b):
    """(True, "") or (False, why, said to sir)."""
    if not b or not b.get("base_url") or not b.get("model"):
        return False, "that brain isn't on the shelf"
    key = str(b.get("api_key") or "")
    if key.startswith(("PUT-", "same-as:")) or (is_cloud(b) and not key):       # a placeholder, or a shared key nobody typed in
        return False, "that brain has no key yet (sudo ./deploy/install.sh --keys)"
    if is_cloud(b) and not languard.ALLOW_CLOUD_MODELS:
        return False, "cloud brains are switched off (config network.models_lan_only)"
    return True, ""


def _state_brain(cfg, person):
    try:
        import bay_adapter
        return bay_adapter.srv().get_state(cfg, person)["brain"]
    except Exception:  # noqa: BLE001
        return None


def household(cfg):
    """The LAN brain background work runs on (missions.brain, bays.brain, boot_brain, then any LAN brain)."""
    brains = cfg.get("brains") or {}
    for name in ((cfg.get("missions") or {}).get("brain"), (cfg.get("bays") or {}).get("brain"), cfg.get("boot_brain")):
        if name in brains and not is_cloud(brains[name]):
            return name
    return next((n for n, b in brains.items() if not is_cloud(b)), None)


def cloud_brain(cfg, want=None):
    """A cloud brain that may be used right now (the one named, else the first with a real key), or None."""
    brains = cfg.get("brains") or {}
    names = [want] if want else [n for n, b in brains.items() if is_cloud(b)]
    for n in names:
        b = brains.get(n)
        if b and is_cloud(b) and usable(b)[0]:
            return n
    return None


def choose(cfg, person=None, fc=None, engine=None, images=False):
    """-> (name, brain, err). fc is the feature's config block ("workshop", "team", "video").
    engine: None/"auto" = the feature's "brain", else the brain this person is on, else the household's;
            "local" = never a cloud brain; "cloud" = the feature's "cloud_brain" (or the first usable cloud brain).
    images=True: a brain from config vision.brains, the chosen one if it can see."""
    fc = fc or {}
    brains = cfg.get("brains") or {}
    if engine == "cloud":
        name = cloud_brain(cfg, fc.get("cloud_brain") or None)
        if not name:
            return None, None, ("I have no cloud brain I may use, sir: it needs a key, and cloud models must be allowed "
                                "(network.models_lan_only: false).")
    else:
        name = fc.get("brain") or _state_brain(cfg, person) or household(cfg)
        if name not in brains:
            name = household(cfg)
        if engine == "local" and name in brains and is_cloud(brains[name]):
            name = household(cfg)
    if not name or name not in brains:
        return None, None, "There is no brain on the shelf for that, sir."
    if images:
        can = [n for n in ((cfg.get("vision") or {}).get("brains") or []) if n in brains]
        want = fc.get("vision_brain")
        if want in brains:
            name = want
        elif can and name not in can:
            same = [n for n in can if is_cloud(brains[n]) == is_cloud(brains[name]) and usable(brains[n])[0]]
            ok = [n for n in can if usable(brains[n])[0] and (engine == "cloud" or not is_cloud(brains[n]))]
            name = (same or ok or [name])[0]
    ok, why = usable(brains[name])
    if not ok:
        return None, None, f"I can't use the {name} brain, sir: {why}."
    return name, brains[name], None


# ---------------------------------------------------------------- small helpers
def json_from(text):
    """The first JSON object in a model's answer (fences, a stray sentence before or after it are tolerated)."""
    t = re.sub(r"<think>.*?</think>", "", text or "", flags=re.S).strip()
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", t)
    try:
        d = json.loads(t)
        return d if isinstance(d, dict) else None
    except ValueError:
        pass
    start = t.find("{")
    while start >= 0:
        depth, instr, esc = 0, False, False
        for i in range(start, len(t)):
            ch = t[i]
            if instr:
                esc = (ch == "\\") and not esc
                if ch == '"' and not esc:
                    instr = False
                if ch != "\\":
                    esc = False
                continue
            if ch == '"':
                instr = True
            elif ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    try:
                        d = json.loads(t[start:i + 1])
                        if isinstance(d, dict):
                            return d
                    except ValueError:
                        pass
                    break
        start = t.find("{", start + 1)
    return None


def _system_text(system):
    if isinstance(system, list):
        return "\n\n".join(str(b.get("text") or "") for b in system if isinstance(b, dict))
    return str(system or "")


def _openai_content(content):
    if isinstance(content, str):
        return content
    parts = []
    for b in content or []:
        if not isinstance(b, dict):
            continue
        if b.get("type") == "text":
            parts.append({"type": "text", "text": str(b.get("text") or "")})
        elif b.get("type") == "image":
            s = b.get("source") or {}
            parts.append({"type": "image_url",
                          "image_url": {"url": "data:%s;base64,%s" % (s.get("media_type") or "image/jpeg", s.get("data") or "")}})
    if all(p["type"] == "text" for p in parts):
        return "\n\n".join(p["text"] for p in parts)
    return parts


def _chars(body):
    n = len(_system_text(body.get("system")))
    for m in body.get("messages") or []:
        c = m.get("content")
        if isinstance(c, str):
            n += len(c)
        else:
            for b in c or []:
                n += len(str(b.get("text") or "")) if b.get("type") == "text" else 4000     # a picture: about a thousand tokens
    return n


class _Think:
    """Local reasoning models write <think>...</think> into the answer itself: keep it out of the text as it streams."""

    def __init__(self):
        self.buf, self.inside = "", False

    def feed(self, t):
        """-> (text, thinking)"""
        self.buf += t
        out, think = [], []
        while self.buf:
            tag = "</think>" if self.inside else "<think>"
            i = self.buf.find(tag)
            if i >= 0:
                (think if self.inside else out).append(self.buf[:i])
                self.buf, self.inside = self.buf[i + len(tag):], not self.inside
                continue
            keep = next((k for k in range(min(len(tag) - 1, len(self.buf)), 0, -1) if tag.startswith(self.buf[-k:])), 0)
            cut = len(self.buf) - keep
            (think if self.inside else out).append(self.buf[:cut])
            self.buf = self.buf[cut:]
            break
        return "".join(out), "".join(think)

    def flush(self):
        t, self.buf = ("" if self.inside else self.buf), ""
        return t


# ---------------------------------------------------------------- the two request shapes
def _request(b, body, dropped, local_max, context):
    key = str(b.get("api_key") or "")
    base = b["base_url"].rstrip("/")
    oc = dict(body.get("output_config") or {})
    fmt = oc.get("format")
    if b.get("api") == "anthropic":
        ab = {k: v for k, v in body.items() if k not in ("output_config", "temperature")}
        ab["model"], ab["stream"] = b["model"], True
        if "speed" in dropped:
            ab.pop("speed", None)
        if "thinking" in dropped:
            ab.pop("thinking", None)
        if "effort" in dropped:
            oc.pop("effort", None)
        if "format" in dropped:
            oc.pop("format", None)
        if oc:
            ab["output_config"] = oc
        if "cache" in dropped:
            ab = json.loads(json.dumps(ab))
            for blk in (ab.get("system") if isinstance(ab.get("system"), list) else []):
                blk.pop("cache_control", None)
            for m in ab.get("messages") or []:
                for blk in (m.get("content") if isinstance(m.get("content"), list) else []):
                    blk.pop("cache_control", None)
        if fmt and "format" in dropped:                    # the schema could not be sent: ask for it in words
            hint = "\n\nReply with ONLY one JSON object and nothing else, matching this JSON schema: " + json.dumps(fmt.get("schema"))
            if isinstance(ab.get("system"), list):
                ab["system"] = ab["system"] + [{"type": "text", "text": hint.strip()}]
            else:
                ab["system"] = _system_text(ab.get("system")) + hint
        ab.update({k: v for k, v in (b.get("extra_body") or {}).items()})
        url = base + ("/messages" if base.endswith("/v1") else "/v1/messages")
        headers = {"Content-Type": "application/json", "x-api-key": key, "anthropic-version": "2023-06-01"}
        return urllib.request.Request(url, data=json.dumps(ab).encode("utf-8"), headers=headers, method="POST")
    system = _system_text(body.get("system"))
    if fmt:
        system += ("\n\nReply with ONLY one JSON object and nothing else (no markdown fence, no explanation), matching this "
                   "JSON schema: " + json.dumps(fmt.get("schema")))
    msgs = ([{"role": "system", "content": system}] if system else []) + [
        {"role": m["role"], "content": _openai_content(m.get("content"))} for m in body.get("messages") or []]
    ctx = int(b.get("context") or context or LOCAL_CONTEXT)
    cap = int(b.get("max_output") or local_max or LOCAL_MAX_TOKENS)
    room = ctx - int(_chars(body) / CHARS_PER_TOKEN) - 256
    max_tokens = max(256, min(int(body.get("max_tokens") or cap), cap, room))
    ob = {"model": b["model"], "messages": msgs, "max_tokens": max_tokens, "stream": True}
    if body.get("temperature") is not None:
        ob["temperature"] = body["temperature"]
    if "usage" not in dropped:
        ob["stream_options"] = {"include_usage": True}
    if fmt and "format" not in dropped and b.get("json_schema") is not False:
        ob["response_format"] = {"type": "json_schema", "json_schema": {"name": "reply", "schema": fmt.get("schema"), "strict": True}}
    ob.update(b.get("extra_body") or {})
    suited(b, ob)
    headers = {"Content-Type": "application/json", "Authorization": "Bearer " + key}
    return urllib.request.Request(base + "/chat/completions", data=json.dumps(ob).encode("utf-8"), headers=headers, method="POST")


def _unstreamed(anthropic, raw):
    """The whole answer from a server that sent one JSON document instead of a stream -> (text, usage, stop) or None."""
    try:
        d = json.loads(raw)
    except ValueError:
        return None
    if not isinstance(d, dict):
        return None
    if anthropic:
        text = "".join(c.get("text", "") for c in d.get("content") or [] if isinstance(c, dict) and c.get("type") == "text")
        return (text, d.get("usage") or {}, d.get("stop_reason")) if text else None
    ch = (d.get("choices") or [{}])[0]
    text = (ch.get("message") or {}).get("content") or ""
    u = d.get("usage") or {}
    fin = {"stop": "end_turn", "length": "max_tokens", "content_filter": "refusal"}.get(ch.get("finish_reason"), ch.get("finish_reason"))
    return (text, {"input_tokens": u.get("prompt_tokens") or 0, "output_tokens": u.get("completion_tokens") or 0, **({"cached_tokens": n} if (n := money.before(u)) else {})}, fin) if text else None


def _refusal(plain):
    """A server sent no stream and no answer either. -> what it says is wrong, or None: it is an answer, only an empty one"""
    try:
        d = json.loads("\n".join(plain))
    except ValueError:
        d = None
    if isinstance(d, dict) and d.get("error"):
        return str(d["error"].get("message") if isinstance(d["error"], dict) else d["error"])[:200]
    if not isinstance(d, dict) or not ("choices" in d or "content" in d):
        raise standby.NoAnswer(standby.NONSENSE)
    return None


def _has(body, opt, anthropic):
    oc = body.get("output_config") or {}
    if opt == "speed":
        return bool(body.get("speed"))
    if opt == "thinking":
        return bool(body.get("thinking"))
    if opt == "effort":
        return "effort" in oc
    if opt == "format":
        return "format" in oc
    if opt == "cache":
        return "cache_control" in json.dumps(body)
    if opt == "usage":
        return not anthropic
    return False


# ---------------------------------------------------------------- the call
def stream(b, body, on_text=None, on_think=None, should_stop=None, timeout=300, reason=None, name="",
           local_max=None, context=None, job=None, on_again=None, turn=None):
    """One answer, as _stream describes it, from this brain or from another one at home when this one can't be reached or the month's money for paid ones is used up (standby.py). job: what it is
    for (exam_link.py): one that did badly at that doesn't step in. "stood_in": the name of the one that did.
    on_again: called when an answer that broke off begins anew, so that whoever listens (on_text) forgets the first piece. Without it, half an answer that was heard already stays, with an error, and
    "broke": True.
    turn: for whoever goes on after a broken line by himself (stage_build.unbroken). 0: the first try; 1: the same brain once more; 2: it broke off twice, so another one is asked at once, where there is one."""
    anew = on_text is None or on_again is not None
    need = {**standby.needs(body.get("messages"), _system_text(body.get("system"))), "job": job}
    now, other, why = standby.ready(b or {}, **need)
    if why:
        return {"text": "", "usage": {}, "stop": None, "speed": "standard", "model": (b or {}).get("model"), "error": why, "secs": 0, "ttft": None, "brain": name, "local": False}
    if turn == 2 and other is None:
        other, now = standby.failed(now, standby.CutOff(CUT), **need) or (None, now)
    for _ in range(4):
        mine = now is b
        r = _stream(now, body if mine else {**body, "model": now["model"]}, on_text, on_think, should_stop, timeout, reason, name if mine else other, local_max if mine else None, context if mine else None, on_again, turn)
        trouble = r.pop("gone", None)
        if standby.is_paid(now):
            money.add(now, money.counted(r.get("usage"), need["letters"], r.get("text")), r.get("speed"))
        if not r.get("error"):
            standby.fine(now)
        if not mine:
            r["stood_in"], r["stood_in_label"] = other, standby.label(now)
        if trouble is None or r.get("text") and not anew or should_stop and should_stop():
            r["broke"] = trouble is not None and not (should_stop and should_stop())
            return r
        found = standby.failed(now, trouble, **need)
        if found is None:
            return r
        other, now = found
        if r.get("text") and on_again:
            on_again()
    return r


def _stream(b, body, on_text=None, on_think=None, should_stop=None, timeout=300, reason=None, name="",
           local_max=None, context=None, on_again=None, turn=None):
    """Send one request, read the answer as it streams.
    -> {"text", "usage" {input_tokens, output_tokens, ...}, "stop" ("end_turn" | "max_tokens" | "refusal" | "cancelled"),
        "speed", "model", "error", "secs", "ttft", "brain", "local"}"""
    anthropic = (b or {}).get("api") == "anthropic"
    base = {"text": "", "usage": {}, "stop": None, "speed": "standard" if anthropic else "local",
            "model": (b or {}).get("model"), "error": None, "ttft": None, "brain": name, "local": not is_cloud(b or {})}
    ok, why = usable(b)
    if not ok:
        return dict(base, error=why, secs=0)
    key = (b["base_url"], b["model"])
    dropped = set(_DROPPED.get(key, ()))
    order = DROP_ANTHROPIC if anthropic else DROP_OPENAI
    tries, t_first, sped = 0, time.time(), False
    anew, again = on_text is None or on_again is not None, False
    while True:
        t0 = time.time()
        out = dict(base, usage={})
        if anthropic and body.get("speed") and "speed" not in dropped:
            out["speed"] = body["speed"]
        think, over = _Think(), False                       # over: it said that this was the whole answer
        plain = []                                          # a server that ignored "stream" answers with one JSON document
        try:
            req = _request(b, body, dropped, local_max, context)
            with languard.open_model(req, float(timeout), reason=reason or f"brain {name or b.get('label') or b['model']}: stream") as r:
                for raw in r:
                    if should_stop and should_stop():
                        out["stop"] = "cancelled"
                        break
                    ln = raw.decode("utf-8", "ignore").strip()
                    if not ln.startswith("data:"):
                        if ln and not ln.startswith((":", "event:", "id:", "retry:")) and sum(len(x) for x in plain) < 4_000_000:
                            plain.append(ln)
                        continue
                    data = ln[5:].strip()
                    if data == "[DONE]":
                        over = True
                        break
                    try:
                        ev = json.loads(data)
                    except ValueError:
                        continue
                    text = thought = ""
                    if anthropic:
                        t = ev.get("type")
                        if t == "content_block_delta":
                            d = ev.get("delta") or {}
                            if d.get("type") == "text_delta":
                                text = d.get("text", "")
                            elif d.get("type") == "thinking_delta":
                                thought = d.get("thinking", "")
                        elif t == "message_start":
                            out["usage"].update((ev.get("message") or {}).get("usage") or {})
                        elif t == "message_stop":
                            over = True
                        elif t == "message_delta":
                            out["usage"].update(ev.get("usage") or {})
                            out["stop"] = (ev.get("delta") or {}).get("stop_reason") or out["stop"]
                        elif t == "error":
                            out["error"] = str((ev.get("error") or {}).get("message") or "stream error")[:200]
                    else:
                        if ev.get("error"):
                            e = ev["error"]
                            out["error"] = str(e.get("message") if isinstance(e, dict) else e)[:200]
                        u = ev.get("usage")
                        if u:
                            out["usage"].update({"input_tokens": u.get("prompt_tokens") or 0, "output_tokens": u.get("completion_tokens") or 0, **({"cached_tokens": n} if (n := money.before(u)) else {})})
                        ch = (ev.get("choices") or [{}])[0]
                        d = ch.get("delta") or {}
                        thought = d.get("reasoning_content") or d.get("reasoning") or ""
                        text, th2 = think.feed(d.get("content") or "") if d.get("content") else ("", "")
                        thought = (thought or "") + th2
                        fin = ch.get("finish_reason")
                        if fin:
                            out["stop"] = {"stop": "end_turn", "length": "max_tokens", "content_filter": "refusal"}.get(fin, fin)
                    if thought and on_think:
                        on_think(thought)
                    if text:
                        if out["ttft"] is None:
                            out["ttft"] = round(time.time() - t0, 2)
                        out["text"] += text
                        if on_text:
                            on_text(text)
            tail = think.flush()
            if tail:
                out["text"] += tail
                if on_text:
                    on_text(tail)
            if not out["text"] and plain and not out["error"]:
                whole = _unstreamed(anthropic, "\n".join(plain))
                if whole:
                    text, out["usage"], out["stop"] = whole
                    text = re.sub(r"<think>.*?</think>", "", text, flags=re.S)
                    out["text"], out["ttft"] = text, round(time.time() - t0, 2)
                    if on_text and text:
                        on_text(text)
                else:
                    out["error"] = _refusal(plain)
            out["ended"] = bool(over or out["stop"] and out["stop"] != "cancelled" or plain)       # did the server say that this was all of it
            if over or out["stop"] and out["stop"] != "cancelled":
                ENDS.add(habit(b))
            elif not out["stop"] and not out["error"] and not plain:
                if habit(b) in ENDS or not out["text"] or (anew and not again or turn == 0) and habit(b) not in SILENT:
                    raise standby.CutOff(CUT)                  # the line just ended
                if again or turn:
                    SILENT.add(habit(b))                       # twice the same: this server never says when it is done, and isn't asked everything twice from now on
            if anthropic:
                out["speed"] = out["usage"].get("speed") or out["speed"]
            elif not out["usage"].get("output_tokens"):       # the server sent no usage block: estimate, so receipts still tick
                out["usage"] = {"input_tokens": int(_chars(body) / CHARS_PER_TOKEN), "output_tokens": int(len(out["text"]) / CHARS_PER_TOKEN),
                                "estimated": True}
            if out["stop"] is None and out["text"] and not out["error"]:
                out["stop"] = "end_turn"
            out["secs"] = round(time.time() - t0, 2)
            if not out["error"] and dropped != set(_DROPPED.get(key, ())):
                with _LOCK:
                    _DROPPED[key] = set(dropped)               # this server does not take those options: don't offer them again
            return out
        except urllib.error.HTTPError as e:
            msg = ""
            try:
                msg = e.read().decode("utf-8", "ignore")[:600]
            except Exception:  # noqa: BLE001
                pass
            low = msg.lower()
            if e.code == 429 and anthropic and _has(body, "speed", True) and "speed" not in dropped and not sped:
                sped = True                                    # fast mode has its own rate-limit pool: this once, standard speed
                body = {k: v for k, v in body.items() if k != "speed"}
                continue
            if learn(b, e.code, msg):
                continue
            too_long = re.search(r"context|too long|too many tokens|maximum.{0,20}length|exceeds", low)
            if e.code in (400, 422) and not too_long:
                words = {"usage": "stream_options", "format": "output_config" if anthropic else "response_format",
                         "cache": "cache_control", "effort": "output_config"}
                can = [o for o in order if o not in dropped and _has(body, o, anthropic)]
                nxt = next((o for o in can if o in low or words.get(o, o) in low), None) or (can[0] if can else None)
                if nxt:
                    dropped.add(nxt)                           # kept for next time only if the retry then works (below)
                    continue
            other = standby.gone(e) and not is_cloud(b) and standby.somebody(b)      # then it is asked once more, and not waited for
            if e.code in (429, 500, 502, 503, 529) and tries < (1 if other else 2):
                tries += 1
                time.sleep(1.2 if other else 1.5 + tries * 2)
                continue
            try:
                err = json.loads(msg).get("error")
                detail = (err.get("message") if isinstance(err, dict) else err) or msg
            except Exception:  # noqa: BLE001
                detail = msg
            who = "Claude" if anthropic else "the brain"
            return dict(base, error=f"{who} said no ({e.code}): {str(detail)[:160]}", secs=round(time.time() - t_first, 2), **({"gone": e} if standby.gone(e) else {}))
        except languard.NotLocal as e:
            return dict(base, error=f"blocked: {str(e)[:160]}", secs=round(time.time() - t_first, 2), **({"gone": e} if standby.gone(e) else {}))
        except Exception as e:  # noqa: BLE001 - a dropped line, a timeout, a server that is down
            cut = isinstance(e, standby.CutOff)
            if out["text"] and anew and not again and standby.gone(e) and not (should_stop and should_stop()):       # it broke off: once more from the beginning, by the same one
                again = True
                if on_again:
                    on_again()
                time.sleep(1.2)
                continue
            if tries < (1 if cut else 2) and not out["text"] and not isinstance(e, standby.NoAnswer) and not (should_stop and should_stop()):
                tries, again = tries + 1, again or cut
                time.sleep(1.2)
                continue
            reasonw = getattr(e, "reason", None)
            walled = hub_home.walled_off(e, b["base_url"]) if not out["text"] else ""
            out["error"] = (walled if walled else f"I can't reach the brain at {b['base_url']} ({reasonw})" if reasonw and not out["text"]
                            else str(e) if isinstance(e, (standby.CutOff, standby.NoAnswer)) else f"the line dropped ({e.__class__.__name__})")
            out["secs"] = round(time.time() - t0, 2)
            if standby.gone(e):
                out["gone"] = e
            return out


def ask(b, system, user, max_tokens=800, schema=None, images=(), timeout=90, reason=None, name="", effort="low",
        temperature=None, local_max=None, context=None):
    """One whole answer (no callbacks). user: text; images: base64 JPEGs placed before it. -> (text, result dict).
    With a schema the answer is asked for as JSON; read it with json_from(text)."""
    content = [{"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": i}} for i in images]
    content.append({"type": "text", "text": user})
    body = {"max_tokens": max_tokens, "system": system, "messages": [{"role": "user", "content": content}],
            "output_config": {"effort": effort}}
    if schema:
        body["output_config"]["format"] = {"type": "json_schema", "schema": schema}
    if temperature is not None and not is_cloud(b):
        body["temperature"] = temperature
    res = stream(b, body, timeout=timeout, reason=reason, name=name, local_max=local_max, context=context)
    return (res.get("text") or "").strip(), res
