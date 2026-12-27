#!/usr/bin/env python3
"""The Workshop's last step, and only if the household wants it: the model on the workbench as a photograph. Written for this project.

A floor plan becomes a miniature made of paper and felt, anything else a photograph from a studio. A picture model of OpenAI's does it, on the internet and for
money, from one clean picture of the model. It needs a key ("openai": {"api_key"}) and cloud models switched on, and every request goes through languard.
The model stays what counts: change it, and the photograph is marked as out of date.
"""
import json
import re
import sys
import threading
import time
import urllib.error
import urllib.request
import uuid

import languard
import stage_script
import stage_shelf as shelf
import stage_words as words

CTX = {"cfg": None}
MODELS = ("gpt-image-2.6-sunburst", "gpt-image-2.5-sunburst", "gpt-image-2")            # the best one this key may use. "openai": {"image_models": [...]} changes it
ADDRESS = "https://api.openai.com/v1/images/edits"
SIZE = (1536, 1024)
PER_MILLION = {"out": 30, "text_tokens": 5, "image_tokens": 8}                          # dollars, for the receipt
STYLE = {"plan": "mini", "bench": "photo", "studio": "photo"}                          # which builds can be photographed, and how
AGENT = "jarvis/1.0"


class No(Exception):
    """Why there is no picture, as Jarvis would say it."""


def settings():
    return (CTX["cfg"] or {}).get("openai") or {}


def key():
    k = str(settings().get("api_key") or "").strip()
    return k if k and not k.startswith("PUT-") and languard.ALLOW_CLOUD_MODELS else None


_LETTERING = re.compile(r"""W\.text\(\s*(["'`])((?:\\.|(?!\1).){1,60})\1""")


def lettering(build):
    """The words that are written on it. A picture model invents small print, unless it is told what it says."""
    found = []
    for part in stage_script.standing(build.parts):
        for _, text in _LETTERING.findall(part["code"]):
            text = " ".join(re.sub(r"\\(.)", r"\1", text).split())
            if text and "${" not in text and text not in found:
                found.append(text)
    return found[:10]


def order(build, style, apart, with_sketch):
    if style == "mini":
        return words.MINIATURE.format(second=words.MINIATURE_PLAN if with_sketch else "")
    said = lettering(build)
    return words.PHOTOGRAPH.format(second=words.PHOTOGRAPH_SKETCH if with_sketch else "", apart=words.PHOTOGRAPH_APART if apart else "",
                                   words=words.PHOTOGRAPH_WORDS.format(words="; ".join(f'"{t}"' for t in said)) if said else "")


def _form(fields, pictures):
    """multipart/form-data -> (body, its boundary)"""
    edge, out = "jarvis-" + uuid.uuid4().hex, bytearray()
    for name, value in fields.items():
        out += f'--{edge}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'.encode()
    for i, data in enumerate(pictures, 1):
        out += f'--{edge}\r\nContent-Disposition: form-data; name="image[]"; filename="picture-{i}.jpg"\r\nContent-Type: image/jpeg\r\n\r\n'.encode() + data + b"\r\n"
    return bytes(out) + f"--{edge}--\r\n".encode(), edge


def _send(model, prompt, pictures):
    """One try with one model -> (picture, dollars)"""
    body, edge = _form({"model": model, "prompt": prompt[:30000], "size": "x".join(map(str, SIZE)), "quality": "high", "n": 1}, pictures)
    req = urllib.request.Request(ADDRESS, data=body, method="POST", headers={"Authorization": f"Bearer {key()}", "Content-Type": f"multipart/form-data; boundary={edge}", "User-Agent": AGENT})
    with languard.open_cloud(req, 300, reason="cloud: openai image (workshop photo)") as r:
        answer = json.loads(r.read())
    got = (answer.get("data") or [{}])[0]
    if got.get("b64_json"):
        picture = shelf.unb64(got["b64_json"])
    elif got.get("url"):
        with languard.open_cloud(urllib.request.Request(got["url"], headers={"User-Agent": AGENT}), 120, reason="cloud: openai image file") as r:
            picture = r.read()
    else:
        picture = b""
    if not picture:
        raise No("The picture service sent nothing back, sir.")
    used = answer.get("usage") or {}
    tokens = {"out": used.get("output_tokens"), **(used.get("input_tokens_details") or {})}
    return picture, round(sum((tokens.get(k) or 0) * price for k, price in PER_MILLION.items()) / 1e6, 4)


def take(prompt, pictures):
    """The picture -> (bytes, dollars), or No. A busy service is asked twice, and a model this key may not use gives way to the next one."""
    why = "The picture service couldn't make it, sir."
    for model in settings().get("image_models") or MODELS:
        for last_try in (False, True):
            try:
                return _send(model, prompt, pictures)
            except urllib.error.HTTPError as e:
                try:
                    said = str((json.loads(e.read() or b"{}").get("error") or {}).get("message") or "")
                except (ValueError, AttributeError):
                    said = ""
                if e.code in (401, 403):
                    raise No("OpenAI doesn't accept the key, sir. It needs a look in the settings.") from e
                if e.code in (429, 500, 502, 503) and not last_try:
                    time.sleep(4)
                    continue
                if re.search(r"moderation|policy|safety", said, re.I):
                    raise No("The picture service won't make that one, sir.") from e
                if e.code in (400, 404) and "model" in said.lower():
                    break
                raise No(why) from e
            except (OSError, ValueError, languard.NotLocal) as e:
                if isinstance(e, languard.NotLocal) or last_try:
                    raise No("I can't reach the picture service, sir.") from e
                time.sleep(3)
    raise No(why)


def start(build, picture, apart=False):
    """Answers at once; the photograph comes with the build's news."""
    style = STYLE.get(build.kind)
    if not style:
        return {"error": "Only things from the workbench and floor plans can have their picture taken, sir."}
    if build.status != "live":
        return {"error": "The model isn't finished yet, sir."}
    if not key():
        return {"error": "For that I need an OpenAI key in the settings, sir.", "nokey": True}
    if not picture:
        return {"error": "I couldn't get a clear look at the model, sir."}
    now, at_work = build.changes(), build.render or {}
    if style == "mini" and at_work.get("status") == "rendering" and at_work.get("rev") == now and time.time() - at_work["began"] < 240:
        return {"ok": True, "n": at_work["n"], "already": True, "mode": style}
    build.render_n += 1
    build.render = {"n": build.render_n, "status": "rendering", "rev": now, "mode": style, "began": time.time()}
    threading.Thread(target=_develop, args=(build, build.render, picture, bool(apart)), daemon=True, name="workshop photograph").start()
    return {"ok": True, "n": build.render_n, "mode": style}


def _develop(build, job, picture, apart):
    began = time.time()
    done = lambda **what: job.update(what, secs=round(time.time() - began, 1))          # noqa: E731
    try:
        pictures = [shelf.shaped(picture, *SIZE)] + ([shelf.smaller(shelf.unb64(build.sketch), SIZE[0])] if build.sketch else [])
        photo, dollars = take(order(build, job["mode"], apart, len(pictures) > 1), pictures)
        if build.render is not job:                                      # a newer one was asked for meanwhile
            return
        shelf.put(build.id, f"render-{job['n']}.png", photo)
        shelf.put(build.id, f"render-{job['n']}.jpg", shelf.as_jpeg(photo))
        done(status="ready", url=f"/fable/world/{build.id}/render/{job['n']}", usd=dollars)
        if shelf.has(build.id):
            build.save()
    except No as e:
        done(status="failed", error=str(e))
    except Exception as e:  # noqa: BLE001
        sys.stderr.write(f"[workshop] photograph: {e.__class__.__name__}: {e}\n")
        done(status="failed", error="That one didn't work, sir.")
