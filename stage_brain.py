#!/usr/bin/env python3
"""Which brain works for the Workshop, and how it is asked. Written for this project; brainstream.py does the sending.

    1. "workshop": {"brain": "<name>"} in the settings       2. the brain this person is on ("switch to Claude")       3. the household's brain at home
A picture needs a brain that sees (vision.brains). A brain that costs money is used when the person asked for it or is on it, and never by somebody who may not spend.
A build stays with the brain that began it: its conversation is in there.

A brain at home has a smaller window than the models this was first made for. So it is told how long its answer may be, and when a build's whole conversation
doesn't fit any more, it gets the build as it stands instead (as_it_stands).
"""
import re

import brainstream
import stage_script
import stage_words as words
import tools

CTX = {"cfg": None}
# dollars for a million tokens in and out: only for the receipt. A brain at home costs nothing. "workshop": {"prices": {"model": [in, out]}} changes or adds one.
PRICES = {"claude-fable-5-2": (8, 40), "claude-opus-5-5": (4, 20), "claude-sonnet-5-5": (2, 10), "claude-haiku-5-5": (.1, .5)}
FROM_CACHE = {"claude-fable-5-2": .025, "claude-opus-5-5": .05, "claude-sonnet-5-5": .05}      # what a part of the question costs that was sent before


def settings(cfg=None):
    return (cfg or CTX["cfg"] or {}).get("workshop") or {}


def cost(model, usage, speed=None):
    """Dollars, roughly."""
    usage, own = usage or {}, settings().get("prices") or {}
    fast = (speed or usage.get("speed")) == "fast"
    pay_in, pay_out = own.get(f"{model}:fast") or [2 * p for p in own.get(model) or PRICES.get(model) or (0, 0)] if fast else own.get(model) or PRICES.get(model) or (0, 0)
    n = {k: usage.get(k) or 0 for k in ("input_tokens", "output_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")}
    return (pay_out * n["output_tokens"] + pay_in * (n["input_tokens"] + 1.25 * n["cache_creation_input_tokens"] + FROM_CACHE.get(model, .1) * n["cache_read_input_tokens"])) / 1e6


def usual(cfg=None, person=None):
    """-> (name, brain, None) or (None, None, why there is none)"""
    return brainstream.choose(cfg or CTX["cfg"] or {}, person, settings(cfg))


def may_spend(cfg=None):
    return "spend" not in (tools.limits(cfg or CTX["cfg"] or {}).get("deny_risks") or [])


def paid(cfg=None):
    """The name of the cloud brain that a build may be asked for on, or None."""
    return brainstream.cloud_brain(cfg or CTX["cfg"] or {}, settings(cfg).get("cloud_brain") or None)


def choose(build, images):
    """The brain for this build. The choice is noted on the build and stays. -> (brain, None) or (None, why not)"""
    cfg, sees = CTX["cfg"] or {}, bool(images or build.sketch)
    if build.brain in (cfg.get("brains") or {}) and (build.sees or not images):
        return cfg["brains"][build.brain], None
    engine = build.engine if build.engine in ("local", "cloud") else None
    if engine == "cloud" and not may_spend(cfg):
        engine = "local"
    name, brain, err = brainstream.choose(cfg, build.person, settings(cfg), engine=engine, images=sees)
    if not err and brainstream.is_cloud(brain) and not may_spend(cfg):
        name, brain, err = brainstream.choose(cfg, build.person, settings(cfg), engine="local", images=sees)
    if err:
        return None, err
    build.brain, build.brain_label, build.local, build.sees = name, brain.get("label") or name, not brainstream.is_cloud(brain), sees or build.sees
    if not build.by_hand:
        build.model = brain["model"]
    return brain, None


def window(brain):
    return int(brain.get("context") or ((CTX["cfg"] or {}).get("missions") or {}).get("context") or brainstream.LOCAL_CONTEXT)


def longest(brain):
    """How long one answer of a brain at home may be, in tokens."""
    return int(brain.get("max_output") or settings().get("local_max_tokens") or brainstream.LOCAL_MAX_TOKENS)


def ask(build, system, messages, most, effort="low", schema=None, room=None, think=False, wait=300, on_text=None, on_think=None, stop=None):
    """One answer. room: "build" or "change", to tell a brain at home how much it may write. -> brainstream.stream's result, always with "text" and "error"."""
    images = any(b.get("type") == "image" for m in messages if isinstance(m.get("content"), list) for b in m["content"])
    brain, err = choose(build, images)
    if err:
        return {"error": err, "text": "", "usage": {}, "stop": None}
    c, body = settings(), {"model": brain["model"], "max_tokens": most, "messages": messages, "output_config": {"effort": effort}}
    if schema:
        body["output_config"]["format"] = {"type": "json_schema", "schema": schema}
    if build.local:
        body["temperature"] = float(c.get("temperature", .6))
        wait = max(3 * wait, 30) if wait <= 30 else wait                 # a quick look takes longer at home than at a data centre
        if room and c.get("local_note", True):
            tokens = min(most, longest(brain))
            system += words.BUDGET_CHANGE.format(tokens=tokens) if room == "change" else words.BUDGET.format(tokens=tokens, least=max(3, tokens // 1700), most=max(5, tokens // 1100), lines=90)
        body["system"] = system
    else:
        body["system"] = [{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}]
        if think:
            body["thinking"] = {"type": "adaptive", "display": "summarized"}
        if c.get("fast", False):                                         # twice the price
            body["speed"] = "fast"
    return brainstream.stream(brain, body, on_text=on_text, on_think=on_think, should_stop=stop, timeout=wait, reason=f"brain {build.brain}: workshop", name=build.brain, local_max=longest(brain), context=window(brain))


def quick(build, system, content, schema, wait):
    """A short question with a definite answer -> ({...}, result). {} when there was no usable answer."""
    r = ask(build, system, [{"role": "user", "content": content}], 500, schema=schema, wait=wait)
    d = brainstream.json_from(r.get("text") or "")
    return d if isinstance(d, dict) else {}, r


# ================================================================ the conversation of a build
def _blocks(content):
    return [dict(b) for b in content] if isinstance(content, list) else [{"type": "text", "text": str(content)}]


def conversation(build):
    """Everything that was said about it, as the brain gets it. For a cloud brain the newest message is marked, so that next time it is remembered and costs less."""
    if build.local:
        short = as_it_stands(build)
        if short:
            return short
    out = [{"role": t["role"], "content": _blocks(t["content"])} for t in build.turns]
    if out:
        out[-1]["content"][-1]["cache_control"] = {"type": "ephemeral"}
    return out


def _letters(content):
    return sum(len(b.get("text") or "") if b.get("type") == "text" else 4000 for b in _blocks(content))


def as_it_stands(build):
    """One message instead of a conversation that is too long: what was asked for, the names of all parts, and the code of as many as there is room for. None while everything fits."""
    if len(build.turns) < 3:
        return None
    brain = ((CTX["cfg"] or {}).get("brains") or {}).get(build.brain) or {}
    room = max(6000, int((window(brain) - min(longest(brain), 6000) - 768) * brainstream.CHARS_PER_TOKEN) - len(words.for_build(build.kind, build.stage)))
    if sum(_letters(t["content"]) for t in build.turns) <= room:
        return None
    last = build.turns[-1]
    said = "\n".join(b.get("text") or "" for b in _blocks(last["content"])) if last["role"] == "user" else ""
    parts = stage_script.standing(build.parts)
    head = (words.ASKED.format(brief=build.brief[:500]) + f"\n\nTHE BUILD AS IT STANDS, \"{build.title or 'without a name'}\". On the stage, in the order they were built:\n" + "\n".join(f"- {p['name']}: {p.get('label') or ''}" for p in parts))
    room -= len(head) + len(said) + 400
    meant = set(re.findall(r"[a-z]{3,}", said.lower()))
    # first the parts that were named, then the first one (it fills W.store), then the newest
    order = sorted(range(len(parts)), key=lambda i: (-len(meant & set(re.findall(r"[a-z]{3,}", f"{parts[i]['name']} {parts[i].get('label') or ''}".lower()))), i != 0, -i))
    shown = set()
    for i in order:
        size = len(stage_script.written(parts[i]))
        if size <= room or not shown:
            shown.add(i)
            room -= size
    hidden = [p["name"] for i, p in enumerate(parts) if i not in shown]
    text = head + "\n\nTheir code now:\n" + "\n".join(stage_script.written(p) for i, p in enumerate(parts) if i in shown)
    if hidden:
        text += f"\n\nThere was no room for the code of: {', '.join(hidden)}. To change one of these, write it anew and whole under the same name."
    content = [{"type": "text", "text": text}] + ([{"type": "text", "text": said}] if said else [])
    if build.sketch:
        content.insert(0, {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": build.sketch}})
        content[1]["text"] = "The attached picture is what it was made from.\n\n" + content[1]["text"]
    return [{"role": "user", "content": content}]
