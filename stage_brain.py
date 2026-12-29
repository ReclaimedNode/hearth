#!/usr/bin/env python3
"""Which brain works for the Workshop, and how it is asked. Written for this project; brainstream.py does the sending.

    1. "workshop": {"brain": "<name>"} in the settings       2. the brain this person is on ("switch to Claude")       3. the household's brain at home
A picture needs a brain that sees (vision.brains). A brain that costs money is used when the person asked for it or is on it, and never by somebody who may not spend.
A build stays with the brain that began it: its conversation is in there.

A brain at home has a smaller window than the models this was first made for. So it is told how long its answer may be, and when a build's whole conversation
doesn't fit any more, it gets the build as it stands instead (as_it_stands).
"""
import contextlib
import json
import re

import brainstream
import money
import standby
import stage_script
import stage_words as words
import tools

CTX = {"cfg": None}


def settings(cfg=None):
    return (cfg or CTX["cfg"] or {}).get("workshop") or {}


def cost(model, usage, speed=None):
    """Dollars, roughly, for the receipt. A brain at home costs nothing."""
    cfg = CTX["cfg"] or {}
    b = next((x for x in (cfg.get("brains") or {}).values() if x.get("model") == model), {"model": model})
    return money.cost(b, usage, speed) if money.price(b)[3] else 0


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


DEEP = 60000                                     # tokens for an answer with thinking: the thoughts are the most of it


def longest(brain):
    """How long one answer of a brain at home may be, in tokens."""
    return int(brain.get("max_output") or settings().get("local_max_tokens") or brainstream.LOCAL_MAX_TOKENS)


def thinking(brain, effort):
    """The same brain with its thinking switched on, and with room for it. effort: a word (low, medium, high, max), which goes as reasoning_effort, the way most servers know it, or a number (1 to 100) for the
    ones that count it so: it goes into the template. None: this brain doesn't say how it is switched on (then it always thinks, or never)."""
    extra = json.loads(json.dumps(brain.get("extra_body") or {}))
    own = extra.get("chat_template_kwargs") if isinstance(extra.get("chat_template_kwargs"), dict) else {}
    if not effort or effort == "none" or not (extra.get("reasoning_effort") in ("none", "minimal") or own.get("enable_thinking") is False or own.get("thinking") is False or brain.get("making_effort")):
        return None
    if isinstance(effort, str):
        extra["reasoning_effort"] = effort
    else:
        extra.pop("reasoning_effort", None)                                    # as a number it only goes in by the template: a server itself refuses it
        own = extra["chat_template_kwargs"] = {**own, "reasoning_effort": effort}
    for switch in ("enable_thinking", "thinking"):                             # the switches in the templates of Qwen, GLM, Gemma and others
        if own.get(switch) is False:
            own[switch] = True
    return dict(brain, extra_body=extra, max_output=max(longest(brain), min(DEEP, window(brain) // 2)))


# ---- how hard a brain thinks. It begins without, and climbs only when something was wrong or somebody asks for it. Nothing here goes by the name of a model: only by what its settings say it can do.
WORDS = ("low", "medium", "high")
REFUSED = set()                                  # (address, model, effort) that a server said no to


def ladder(brain):
    """The steps this brain can climb above its quick answer, the lightest first. []: a quick answer is all there is, or it thinks always.
    The first step is the brain's own "thinking effort" from the Settings page, otherwise "workshop": {"think_effort"}, otherwise low. 0 or none there: it never thinks."""
    first = brain.get("making_effort", settings().get("think_effort", "low"))
    if isinstance(first, bool) or not (first in (*WORDS, "max") or isinstance(first, (int, float)) and 0 < first <= 100):
        return []
    if isinstance(first, str):
        steps = [first] if first in ("high", "max") else [first, "high"]       # low and high are the two that nearly every server knows
    else:
        steps = [first] if first >= 100 else [first, min(100, 2 * first)]
    if brain.get("api") != "anthropic":
        steps = [s for s in steps if thinking(brain, s)]
    elif not isinstance(first, str):
        steps = ["medium", "high"]                                             # Claude counts in words, and low is its quick answer already
    else:
        steps = ["medium", *steps[1:]] if first == "low" else steps
    return [s for s in steps if (brain.get("base_url"), brain.get("model"), s) not in REFUSED]


def patience():
    """How long one thing may be thought about, in seconds: "workshop": {"think_minutes": 10}."""
    try:
        return max(1.0, min(60.0, float(settings().get("think_minutes", 10)))) * 60
    except (TypeError, ValueError):
        return 600.0


def ask(build, system, messages, most, effort="low", schema=None, room=None, think=False, wait=300, on_text=None, on_think=None, stop=None, deep=False, again=None, turn=None):
    """One answer. deep: a step of its ladder: it may think this time (minutes, not seconds). A server that refuses the step is asked for the next one, and in the end for a quick answer. again: called when an answer that broke off begins anew (brainstream.stream, on_again). turn: how often it broke off (brainstream.stream). room: "build" or "change", to tell a brain at home how much it may write. -> brainstream.stream's result, always with "text" and "error"."""
    system0, most0, effort0, think0, wait0 = system, most, effort, think, wait
    images = any(b.get("type") == "image" for m in messages if isinstance(m.get("content"), list) for b in m["content"])
    brain, err = choose(build, images)
    if err:
        return {"error": err, "text": "", "usage": {}, "stop": None}
    usually, claude = brain, brain.get("api") == "anthropic"
    slow = thinking(brain, deep) if deep and not claude else None
    if slow:
        brain, most, wait = slow, max(most, slow["max_output"]), max(wait, 900)
    elif deep and claude:
        effort, think, most, wait = deep, True, max(most, 32000), max(wait, 900)
    c, body = settings(), {"model": brain["model"], "max_tokens": most, "messages": messages, "output_config": {"effort": effort}}
    if schema:
        body["output_config"]["format"] = {"type": "json_schema", "schema": schema}
    if build.local:
        body["temperature"] = float(brain.get("making_temperature", c.get("temperature", 1.0 if slow else .6)))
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
    with standby.alone() if getattr(build, "exam", False) else contextlib.nullcontext():       # the check of one brain is not answered by another
        r = brainstream.stream(brain, body, on_text=on_text, on_think=on_think, should_stop=stop, timeout=wait, reason=f"brain {build.brain}: workshop", name=build.brain, local_max=longest(brain), context=window(brain), job=getattr(build, "JOB", None), on_again=again, turn=turn)
    if r.get("stood_in"):
        build.brain_label = r["stood_in_label"]
    if deep and not r.get("text") and re.search(r"said no \((?:400|422)\)", str(r.get("error"))) and not re.search(r"context|too long|too many tokens", str(r["error"]), re.I):
        REFUSED.add((usually.get("base_url"), usually.get("model"), deep))
        higher = [s for s in ladder(usually) if s != deep]
        return ask(build, system0, messages, most0, effort0, schema, room, think0, wait0, on_text, on_think, stop, higher[0] if higher else False, again, turn)
    return r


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
