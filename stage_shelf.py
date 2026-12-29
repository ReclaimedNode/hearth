#!/usr/bin/env python3
"""Where the Workshop's builds are kept: data/workshop/<id>/. Written for this project.

    world.json      the build itself: its parts, the conversation, times and cost        sketch.jpg    the picture it was made from
    shot.jpg        a picture of it                 render-<n>.png, .jpg   its photographs             print-files.zip   for the 3D printer
    index.html      (a page that was rebuilt)       _shelf/<id>.jpg        the small picture on the shelf
A build that is asked for by a page is named by its id, so every id is looked at before it becomes part of a path.
"""
import base64
import json
import os
import re
import shutil
import sys
import threading

FOLDER = [None]                                       # workshop_link.boot sets it
KINDS = ("world", "studio", "space", "explain", "plan", "bench")
_ID = re.compile(r"[a-z0-9-]{4,40}")
_CARDS, _LOCK = {}, threading.Lock()                  # id -> (time of the file, what the shelf shows): it is asked for often, and the files are large


def path(build_id, *more):
    """A file of a build, or None when that can't be the name of one."""
    return os.path.join(FOLDER[0], build_id, *more) if isinstance(build_id, str) and _ID.fullmatch(build_id) else None


def has(build_id, name="world.json"):
    p = path(build_id, name)
    return bool(p) and os.path.isfile(p)


def put(build_id, name, data):
    """Write a file of a build whole or not at all."""
    p = path(build_id, name)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p + ".tmp", "wb") as f:
        f.write(data)
    os.replace(p + ".tmp", p)


def read(build_id):
    try:
        with open(path(build_id, "world.json") or "", encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else None
    except (OSError, ValueError):
        return None


def picture(build_id, *names):
    """The first of these pictures that is there, as bytes."""
    for p in (path(build_id, n) for n in names):
        if p and os.path.isfile(p):
            with open(p, "rb") as f:
                return f.read()
    return None


def small_picture(build_id):
    return picture(build_id, os.path.join("..", "_shelf", f"{build_id}.jpg"), "shot.jpg")


def keep_small_picture(build_id, data):
    if not has(build_id) or not 0 < len(data) <= 3_000_000:
        return False
    os.makedirs(os.path.join(FOLDER[0], "_shelf"), exist_ok=True)
    with open(os.path.join(FOLDER[0], "_shelf", build_id + ".jpg"), "wb") as f:
        f.write(data)
    return True


def remove(build_id):
    """The build and everything that belongs to it. -> was it there"""
    folder = path(build_id)
    if not has(build_id) or os.path.islink(folder):
        return False
    shutil.rmtree(folder)
    try:
        os.remove(os.path.join(FOLDER[0], "_shelf", build_id + ".jpg"))
    except OSError:                                   # it never had a small picture
        pass
    with _LOCK:
        _CARDS.pop(build_id, None)
    return True


def _saved():
    """[(time of its file, id)], the newest first."""
    out = []
    try:
        names = os.listdir(FOLDER[0])
    except OSError:
        names = []
    for name in names:
        p = path(name, "world.json")
        try:
            out.append((os.path.getmtime(p), name)) if p else None
        except OSError:                               # a page that was rebuilt, or an empty folder
            pass
    return sorted(out, reverse=True)


def newest(kind=None):
    return next((name for _, name in _saved() if not kind or (read(name) or {}).get("kind") == kind), None)


def _card(build_id, when):
    d = read(build_id) or {}
    title, own, parts = str(d.get("title") or "").strip(), d.get("shelf") or {}, sum(p.get("op") == "part" for p in d.get("parts") or [])
    if d.get("kind") not in KINDS or not title or not parts:
        return None
    return {"id": build_id, "title": title, "kind": d["kind"], "stage": d.get("stage") or d["kind"], "pin": bool(own.get("pin")), "names": [str(n).strip().lower() for n in own.get("names") or [] if str(n).strip()][:12],
            "blurb": str(own.get("blurb") or "")[:160], "parts": parts, "at": d.get("created") or when}


def everything():
    """What the shelf shows: every build with a name and something on it, those with a pin first, then the newest."""
    out = []
    for when, build_id in _saved():
        with _LOCK:
            known = _CARDS.get(build_id)
        if not known or known[0] != when:
            known = (when, _card(build_id, when))
            with _LOCK:
                _CARDS[build_id] = known
        if known[1]:
            out.append({**known[1], "shot": os.path.isfile(os.path.join(FOLDER[0], "_shelf", build_id + ".jpg")) or has(build_id, "shot.jpg")})
    return sorted(out, key=lambda c: (not c["pin"], -c["at"]))[:60]


def file_name(text, usual="build", most=40):
    return re.sub(r"[^a-z0-9]+", "-", str(text or "").lower()).strip("-")[:most].strip("-") or usual


def spoken_name(text, usual="file", most=60):
    """The title as the name of a file that somebody saves: with its capitals and spaces, without anything a header or a disk could stumble over."""
    import unicodedata
    plain = unicodedata.normalize("NFKD", str(text or "")).encode("ascii", "ignore").decode()
    return " ".join(re.sub(r"[^A-Za-z0-9 -]+", "", plain).split())[:most].strip(" -") or usual


# ================================================================ pictures. Pillow makes them smaller; without it they stay as they are.
def _image(data):
    import io

    from PIL import Image
    return Image, Image.open(io.BytesIO(data)).convert("RGB")


def _jpeg(image, quality):
    import io
    out = io.BytesIO()
    image.save(out, "JPEG", quality=quality)
    return out.getvalue()


def smaller(data, side, box=None):
    """At most `side` pixels long. box: (x0, y0, x1, y1), each 0 to 1: only this piece of it, with a little room round it."""
    try:
        lib, im = _image(data)
        w, h = im.size
        if box:
            x0, x1 = sorted(min(1.0, max(0.0, float(v))) for v in box[0::2])
            y0, y1 = sorted(min(1.0, max(0.0, float(v))) for v in box[1::2])
            if min(x1 - x0, y1 - y0) > .12 and (x1 - x0) * (y1 - y0) < .9:                      # a real piece of it, not a crumb and not all of it
                room = .035
                im = im.crop((round(w * max(0, x0 - room)), round(h * max(0, y0 - room)), round(w * min(1, x1 + room)), round(h * min(1, y1 + room))))
        im.thumbnail((side, side), lib.LANCZOS)
        return _jpeg(im, 88)
    except Exception as e:  # noqa: BLE001 - no Pillow, or not a picture it knows
        sys.stderr.write(f"[workshop] a picture stays as it came: {e.__class__.__name__}\n")
        return data


def shaped(data, w, h):
    """Exactly this size: what is too much is cut off evenly on both sides."""
    try:
        from PIL import ImageOps
        lib, im = _image(data)
        return _jpeg(ImageOps.fit(im, (w, h), lib.LANCZOS), 92)
    except Exception:  # noqa: BLE001
        return data


def as_jpeg(data):
    try:
        return _jpeg(_image(data)[1], 93)
    except Exception:  # noqa: BLE001
        return data


def kind_of(data):
    return "image/png" if data[:4] == b"\x89PNG" else "image/jpeg"


def b64(data):
    return base64.b64encode(data).decode()


def unb64(text):
    try:
        return base64.b64decode(text or "")
    except (ValueError, TypeError):
        return b""
