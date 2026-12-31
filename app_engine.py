#!/usr/bin/env python3
"""A MODEL OF ONE'S OWN, INSIDE THE APP (2.6.0): only for the hub inside Hearth for Mac (standalone.py). A hub on a server never loads this file.

The app brings the engine (llama.cpp's server, MIT license, as engine/hearth-engine beside the hub's code) and no model. Whoever wants one presses a button:
it is fetched from Hugging Face into models/ beside the notes, which is no part of the app: an update never touches it, and it isn't in the copies made before one.

    127.0.0.1:4728   what the rest of the hub sees: an ordinary model server with the key in data/engine-key. It answers at once which models are there. A question
                     starts the engine with that model; another model takes its place; a quarter of an hour without a question and it is put away again, except
                     the one that this Hearth thinks with every day.
    the engine       listens on a port of its own with a key made new each time. A small program of ours stands between (keep_it): when the hub is gone in whatever
                     way, its pipe ends, and the engine with it. Gigabytes of memory are never left taken by nobody.

    GET  /app/engine                          what there is, what is being fetched, what runs
    POST /app/engine {"do": "get", "id"}      fetch one of the list; {"do": "get", "link": "https://huggingface.co/..."} another one; {"do": "add", "file": "/..."} one that is
                                              on this Mac already; {"do": "stop"}; {"do": "remove", "id"}

A download goes on where it stopped, and nothing is used before its fingerprint is right. Standard library only.
"""
import atexit
import hashlib
import hmac
import http.client
import http.server
import json
import os
import re
import secrets
import shutil
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

import hub_home
import languard

GB = 1 << 30
PORT = 4728
HF = "https://huggingface.co/"
FOLLOW = ("huggingface.co", "hf.co")
MODELS = hub_home.kept("models")
BODY_LIMITS = {"/app/engine": 20_000}
SPARE_DISK = 5 * GB                           # stays free
IDLE = 900
# needs: the memory of the Mac, with room for macOS, the voice and other apps. By their exact version; Apache 2.0, but Nemotron: NVIDIA's own open license, commercial use allowed. A file is (name, length, fingerprint, what it is for).
# Why these (December 2026): Gemma 4 12B with its helper did 10 of 10 commands of a household on our Macs, twice as quick as without the helper; Qwen 3.5 4B was the best of the
# small ones there; Gemma 4 26B writes about as fast as the 12B, because only a part of it works at a time.
# Muse Glimmer (Meta) and Nemotron (NVIDIA): for whoever wants a model from a certain maker or country.
# "Check this brain" in the app on one of our Macs, 2026-12-29: Qwen 3.5 4B good at speed, tools, long texts and pictures; Nemotron at the first three. Muse isn't tried.
LIST = (
    {"id": "gemma-4-12b", "name": "Gemma 4 12B", "maker": "Google, USA", "shelf": "gemma", "needs": 16, "note": "The one to start with: good with the calendar, lists and lights, and quick to answer.",
     "repo": "unsloth/gemma-4-12B-it-qat-GGUF", "rev": "980b060c40a8539ac159e0501a3e0f66a6365af3",
     "files": (("gemma-4-12B-it-qat-UD-Q4_K_XL.gguf", 6716356800, "90fd44e29e0d7cffeb0fd00dc73cfdab9ed0b0e95306ecf7821ea634c940c370", "model"),
               ("mtp-gemma-4-12B-it.gguf", 253708800, "fcb35dea42c71333db904cee11baac525c9ef872818ee3753f6cb156f3c6f4f6", "helper"),
               ("mmproj-BF16.gguf", 175115840, "dcb8103adad042b1bf99df767aaf34eb37c5a73a4a2f0417e4d7ba557e91664f", "eyes"))},
    {"id": "qwen-3.5-4b", "name": "Qwen 3.5 4B", "maker": "Alibaba, China", "shelf": "qwen-small", "needs": 8, "note": "Small, for a Mac with little memory. Quick, and good with tools, long texts and pictures in our check. Knows less than the bigger ones.",
     "repo": "unsloth/Qwen3.5-4B-GGUF", "rev": "e87f176479d0855a907a41277aca2f8ee7a09523",
     "files": (("Qwen3.5-4B-UD-Q4_K_XL.gguf", 2912109728, "b252c5610a42ca82d20fe2a12813e9d069eed89292907e26c783eeb0bc961bc7", "model"),
               ("mmproj-BF16.gguf", 675569344, "302b92d565080b9cc0281186979ae75a7429ec23d14f6f7607a035539b21f3a6", "eyes"))},
    {"id": "gemma-4-26b", "name": "Gemma 4 26B", "maker": "Google, USA", "shelf": "gemma-big", "needs": 32, "note": "Knows more and handles harder questions, for a Mac with plenty of memory.",
     "repo": "unsloth/gemma-4-26B-A4B-it-qat-GGUF", "rev": "7b92b5b28818151e8669af2e45e88d6086f490dd",
     "files": (("gemma-4-26B-A4B-it-qat-UD-Q4_K_XL.gguf", 14249047104, "a7c5bc715f5ff8e99a3e8901ce7d2b42b402c669bf24f7c5250747633d0f5891", "model"),
               ("mtp-gemma-4-26B-A4B-it.gguf", 251939328, "7272d97595f0d4c74bd7b623492b7dbdaafd8b7c72f329a8270ba4eca68f768a", "helper"),
               ("mmproj-BF16.gguf", 1194828256, "7b06953ccdbe8cf363f47841a7afaacd2b1c2ff9a8d6b426fdec7521a6878744", "eyes"))},
    {"id": "muse-glimmer-30b", "name": "Muse Glimmer 1.5 30B", "maker": "Meta, USA", "shelf": "muse", "needs": 32, "note": "Made for using tools. It thinks before it answers, so it is slower to talk to. Not tried by us yet.",
     "repo": "meta-models/Muse-Glimmer-1.5-30B-GGUF", "rev": "916bf4e6737f6e99751310a7d4c569f21da516aa", "args": ("--reasoning", "auto", "--reasoning-effort", "low"),
     "files": (("Muse-Glimmer-1.5-30B-INT4-Q4_K.gguf", 15686273440, "ded20b3bb3e98b9872a53e6e4c59b4b2e4c77d793c9559ac5c534d415addeb91", "model"),
               ("mmproj-Muse-Glimmer-1.5-30B-INT4.gguf", 1664293760, "7b7ccaf0d05732d42c6c41add16616086cffdf426c7c55b9460db82429da2827", "eyes"))},
    {"id": "nemotron-3-nano-4b", "name": "Nemotron 3 Nano 4B", "maker": "NVIDIA, USA", "shelf": "nemotron", "needs": 8, "note": "Small, for a Mac with little memory. Quick, and good with tools and long texts in our check. English only, no pictures.",
     "repo": "nvidia/NVIDIA-Nemotron-3-Nano-4B-GGUF", "rev": "ba223d14e45525f7fae81db77ea8cabeb2fc6c25",
     "files": (("NVIDIA-Nemotron3-Nano-4B-Q4_K_M.gguf", 2837072864, "be5d9a656a51922f24f1f09a759cebb694e1f5d9728bf0ef9f8c972c5a0b5ef2", "model"),)},
)


def recommended():
    return "gemma-4-12b" if memory() >= 15 * GB else "qwen-3.5-4b"


CFG = {"cfg": None}


class Trouble(Exception):
    """Fit to be shown."""


def engine():
    """The program, or "" when this copy of the app has none."""
    p = os.environ.get("HEARTH_ENGINE") or os.path.join(os.path.dirname(hub_home.CODE), "engine", "hearth-engine")
    return p if os.path.isfile(p) and os.access(p, os.X_OK) else ""


def memory():
    try:
        return os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES")
    except (ValueError, OSError):
        return 0


def window():
    """How much it can keep in mind at once, by what this Mac has."""
    return 32768 if memory() >= 23 * GB else 16384


# ---------------------------------------------------------------- the models that are here
def _safe(name):
    """A file name of ours, whatever a link says."""
    n = re.sub(r"[^A-Za-z0-9._-]", "-", os.path.basename(str(name)))[:120].lstrip(".-")
    if not n.lower().endswith(".gguf"):
        raise Trouble("that isn't a .gguf file, the kind this engine runs")
    if re.search(r"-\d{5}-of-\d{5}\.gguf$", n):
        raise Trouble("that model is in several pieces, which isn't possible here yet: take a smaller one that is one file")
    return n


def _book(new=None):
    """The models somebody added besides the list: data/own-models.json"""
    path = hub_home.kept("data", "own-models.json")
    if new is not None:
        with open(path + ".new", "w", encoding="utf-8") as f:
            json.dump(new, f, indent=1)
        os.replace(path + ".new", path)
        return new
    try:
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
        return [m for m in d if isinstance(m, dict) and re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,31}", str(m.get("id"))) and isinstance(m.get("files"), list)]
    except (OSError, ValueError):
        return []


def every():
    return [dict(m) for m in LIST] + _book()


def one(mid):
    m = next((m for m in every() if m["id"] == mid), None)
    if not m:
        raise Trouble("there is no such model")
    return m


def where(m, file):
    return m["path"] if m.get("path") else os.path.join(MODELS, m["id"], file[0])


def here(m):
    try:
        return all(os.path.getsize(where(m, f)) == f[1] for f in m["files"])
    except OSError:
        return False


def size(m):
    return sum(f[1] for f in m["files"])


def fits(m):
    need = m.get("needs") or max(8, round(size(m) / GB * 1.35 + 5))
    return memory() >= need * GB * 0.94, need


# ---------------------------------------------------------------- fetching one
FETCH = {"id": "", "done": 0, "all": 0, "state": "", "why": ""}      # state: "" | fetching | checking | failed
_stop = threading.Event()
_fetching = threading.Lock()


def _open(url, start=0):
    head = {"User-Agent": "HearthHub/2.6"}
    if start:
        head["Range"] = f"bytes={start}-"
    return languard.open_cloud(urllib.request.Request(url, headers=head), 60, reason="cloud: fetching a model that was asked for", follow=FOLLOW)


def _file(url, to, all_, want):
    """One file, on from where it stopped. The fingerprint is counted on the way."""
    part = to + ".part"
    sha, have = hashlib.sha256(), 0
    if os.path.exists(part):
        with open(part, "rb") as f:
            while piece := f.read(8 << 20):
                sha.update(piece)
                have += len(piece)
                if _stop.is_set():
                    raise InterruptedError
        if have > all_:
            os.remove(part)
            sha, have = hashlib.sha256(), 0
    base, tries = FETCH["done"], 0
    FETCH["done"] = base + have
    while have < all_:
        try:
            with _open(url, have) as r, open(part, "ab" if have else "wb") as f:
                if have and getattr(r, "status", 206) != 206:         # it began anew
                    f.truncate(0)
                    sha, have = hashlib.sha256(), 0
                while piece := r.read(1 << 20):
                    f.write(piece)
                    sha.update(piece)
                    have += len(piece)
                    FETCH["done"], tries = base + have, 0
                    if _stop.is_set():
                        raise InterruptedError
                    if have > all_:
                        raise Trouble("what arrived is longer than it should be. Nothing of it was kept")
        except InterruptedError:
            raise
        except urllib.error.HTTPError as e:
            if e.code in (401, 403, 404):
                raise Trouble(f"Hugging Face doesn't give that file (HTTP {e.code}). Some models can only be had with an account there") from None
            tries += 1
        except (OSError, http.client.HTTPException) as e:
            if getattr(e, "errno", None) == 28:
                raise Trouble("this Mac's disk is full") from None
            tries += 1
        if have < all_ and (tries > 6 or _stop.wait(min(20, 2 ** tries) if tries else 0.2)):
            if _stop.is_set():
                raise InterruptedError
            raise Trouble("the connection broke off. Try again: it goes on where it stopped")
    FETCH["state"] = "checking"
    if sha.hexdigest() != want:
        os.remove(part)
        raise Trouble("the file arrived damaged and was thrown away. Try again")
    os.replace(part, to)
    FETCH["state"] = "fetching"


def _get(m):
    try:
        folder = os.path.join(MODELS, m["id"])
        os.makedirs(folder, exist_ok=True)
        _no_backup(MODELS)
        for f in m["files"]:
            to = os.path.join(folder, f[0])
            if os.path.exists(to) and os.path.getsize(to) == f[1]:
                FETCH["done"] += f[1]
                continue
            url = f"{HF}{m['repo']}/resolve/{m['rev']}/" + urllib.parse.quote(m.get("file") or f[0])
            _file(url, to, f[1], f[2])
        on_the_shelf(m)
        FETCH.update(id="", state="", why="", done=0, all=0)
    except InterruptedError:
        FETCH.update(state="", id="", why="", done=0, all=0)
    except Trouble as e:
        FETCH.update(state="failed", why=str(e))
    except Exception as e:  # noqa: BLE001 - it is shown, and the hub goes on
        FETCH.update(state="failed", why=f"{type(e).__name__}: {str(e)[:160]}")


def _no_backup(folder):
    """Time Machine needn't copy gigabytes that can be fetched again."""
    if sys.platform == "darwin":
        subprocess.run(["/usr/bin/tmutil", "addexclusion", folder], capture_output=True, check=False, timeout=20)


def get(m):
    with _fetching:
        if FETCH["state"] in ("fetching", "checking"):
            raise Trouble("one model is being fetched already")
        if here(m):
            return on_the_shelf(m)
        os.makedirs(MODELS, exist_ok=True)
        have = sum(os.path.getsize(p) for f in m["files"] for p in (where(m, f), where(m, f) + ".part") if os.path.exists(p))
        free, need = shutil.disk_usage(MODELS).free, size(m) - have + SPARE_DISK
        if free < need:
            raise Trouble(f"it needs {need / GB:.0f} GB of free space on this Mac, and {free / GB:.0f} GB are free")
        _stop.clear()
        FETCH.update(id=m["id"], done=0, all=size(m), state="fetching", why="")
        threading.Thread(target=_get, args=(m,), daemon=True, name="fetching a model").start()


def _new_id(name):
    base = re.sub(r"[^a-z0-9]+", "-", re.sub(r"\.gguf$", "", name, flags=re.I).lower()).strip("-")[:26] or "model"
    taken, n = {m["id"] for m in every()} | {m["shelf"] for m in every()} | set((CFG["cfg"] or {}).get("brains") or {}), 1
    mid = base
    while mid in taken:
        n += 1
        mid = f"{base}-{n}"
    return mid


def from_link(link):
    """https://huggingface.co/<who>/<model>/blob/<version>/<file>.gguf, as the address bar shows it -> the model, noted down"""
    u = urllib.parse.urlsplit(str(link or "").strip())
    m = re.fullmatch(r"/([\w.-]+/[\w.-]+)/(?:blob|resolve)/([\w.-]+)/(.+)", urllib.parse.unquote(u.path))
    if u.scheme != "https" or u.hostname not in ("huggingface.co", "www.huggingface.co", "hf.co") or not m:
        raise Trouble("paste the address of one .gguf file on huggingface.co, as it stands at the top of the browser when you look at the file")
    repo, rev, file = m[1], m[2], m[3]
    name = _safe(file)
    try:
        with _open(f"{HF}api/models/{repo}/revision/{urllib.parse.quote(rev, safe='')}?blobs=true") as r:
            d = json.loads(r.read(20_000_000))
    except urllib.error.HTTPError as e:
        raise Trouble(f"Hugging Face doesn't show that model (HTTP {e.code})") from None
    f = next((f for f in d.get("siblings") or [] if f.get("rfilename") == file), None)
    sha = ((f or {}).get("lfs") or {}).get("sha256")
    if not f or not sha or not f.get("size"):
        raise Trouble("that file isn't there")
    for x in _book():
        if any(y[2] == sha for y in x["files"]):
            return x
    made = {"id": _new_id(name), "name": re.sub(r"\.gguf$", "", name, flags=re.I)[:60], "repo": repo, "rev": d.get("sha") or rev, "file": file, "files": [[name, f["size"], sha, "model"]], "own": True}
    made["shelf"] = made["id"]
    _book(_book() + [made])
    return made


def from_file(path):
    """A model that lies on this Mac already. It stays where it is."""
    p = os.path.realpath(os.path.expanduser(str(path or "")))
    name = _safe(p)
    try:
        with open(p, "rb") as f:
            if f.read(4) != b"GGUF":
                raise Trouble("that file isn't a model of the kind this engine runs")
        long = os.path.getsize(p)
    except OSError:
        raise Trouble("that file can't be read") from None
    old = next((x for x in _book() if x.get("path") == p), None)
    if old:
        return old
    made = {"id": _new_id(name), "name": re.sub(r"\.gguf$", "", name, flags=re.I)[:60], "path": p, "files": [[name, long, "", "model"]], "own": True}
    made["shelf"] = made["id"]
    _book(_book() + [made])
    return made


def remove(m):
    cfg = CFG["cfg"] or {}
    if _daily(cfg) == m["id"]:
        raise Trouble("Hearth thinks with this one. Choose another model first")
    if FETCH["id"] == m["id"] and FETCH["state"] in ("fetching", "checking"):
        _stop.set()
        for _ in range(100):
            if not FETCH["id"]:
                break
            time.sleep(0.1)
    if RUN["id"] == m["id"]:
        with _turn:
            _down()
    if not m.get("path"):                     # a file of theirs is only forgotten, never deleted
        shutil.rmtree(os.path.join(MODELS, m["id"]), ignore_errors=True)
    if m.get("own"):
        _book([x for x in _book() if x["id"] != m["id"]])
    if FETCH["id"] == m["id"]:
        FETCH.update(id="", state="", why="", done=0, all=0)
    _shelf(lambda brains: [brains.pop(n) for n in [n for n, b in brains.items() if _ours(b) and b.get("model") == m["id"] and n != "network"]])


# ---------------------------------------------------------------- with the other brains
def _ours(b):
    return isinstance(b, dict) and str(b.get("base_url") or "").rstrip("/") == f"http://127.0.0.1:{PORT}/v1"


def _daily(cfg):
    """The model of ours that this Hearth thinks with every day, or "" """
    b = (cfg.get("brains") or {}).get(cfg.get("boot_brain") or "network") or {}
    return b.get("model") if _ours(b) else ""


_shelving = threading.Lock()


def _shelf(change):
    import setup_keys
    cfg, path = CFG["cfg"], hub_home.kept("config.json")
    with _shelving:
        with open(path, encoding="utf-8") as f:
            whole = json.load(f)
        before = json.dumps(whole.get("brains"))
        change(whole.setdefault("brains", {}))
        if json.dumps(whole["brains"]) != before:
            setup_keys.save(path, whole, "models")
            if cfg is not None:
                now = dict(cfg.get("brains") or {})
                change(now)
                cfg["brains"] = now           # one assignment: a question on its way keeps what it has


def on_the_shelf(m):
    """It is chosen like any other brain. What somebody made of the entry stays."""
    entry = {"label": f"{m['name']} (in this app)", "base_url": f"http://127.0.0.1:{PORT}/v1", "model": m["id"], "api_key": key(), "timeout": 240, "context": window()}
    _shelf(lambda brains: None if any(_ours(b) and b.get("model") == m["id"] and n != "network" for n, b in brains.items()) else brains.update({m["shelf"]: dict(entry)}))


# ---------------------------------------------------------------- the engine
RUN = {"id": "", "port": 0, "key": "", "keeper": None, "state": "", "why": "", "last": 0.0, "busy": 0}      # state: "" | loading | ready | failed
_turn = threading.Lock()


def keep_it():
    """Runs as a program of its own: starts the engine, and ends it when the hub's end of the pipe closes."""
    d = json.loads(sys.stdin.buffer.readline(100_000))
    p = subprocess.Popen(d["run"], stdin=subprocess.DEVNULL, env={**os.environ, **d["env"]})

    def watch():
        p.wait()
        os._exit(0)
    threading.Thread(target=watch, daemon=True).start()
    try:
        while os.read(0, 1024):
            pass
    except OSError:
        pass
    p.terminate()
    try:
        p.wait(4)
    except subprocess.TimeoutExpired:
        p.kill()
    os._exit(0)


def _down():
    k = RUN["keeper"]
    RUN.update(id="", port=0, key="", keeper=None, state="", why="")
    if k:
        try:
            k.stdin.close()
        except OSError:
            pass
        try:
            k.wait(8)                         # its memory has to be free before the next one comes
        except subprocess.TimeoutExpired:
            k.kill()


def _say_why(log):
    try:
        with open(log, "rb") as f:
            f.seek(max(0, os.path.getsize(log) - 20_000))
            t = f.read().decode("utf-8", "replace")
    except OSError:
        return ""
    if re.search(r"unknown model architecture", t):
        return "this engine doesn't know that kind of model yet"
    if re.search(r"out of memory|insufficient memory|failed to allocate|unable to allocate|OutOfMemory", t, re.I):
        return "there isn't enough free memory for it. Close other apps or take a smaller model"
    last = [x.strip() for x in t.splitlines() if re.search(r"\b(?:error|failed)\b", x, re.I)]
    return re.sub(r"/\S*/", "", last[-1])[:200] if last else ""


def up(mid, seconds=240, take=False):
    """The engine with this model, ready. -> (port, key). One at a time: two big ones don't fit. take: somebody is about to ask it, so it isn't put away meanwhile."""
    with _turn:
        while True:
            k = RUN["keeper"]
            if RUN["id"] == mid and RUN["state"] == "ready" and k and k.poll() is None:
                RUN["busy"] += take
                return RUN["port"], RUN["key"]
            if not RUN["busy"]:
                break
            _turn.release()                   # somebody else's answer from the other model is still being written; whoever waited with us may have started ours meanwhile
            time.sleep(0.2)
            _turn.acquire()
        _down()
        m, program = one(mid), engine()
        if not program:
            raise Trouble("this copy of Hearth has no engine for models")
        if not here(m):
            raise Trouble(f"{m['name']} isn't on this Mac")
        extra = {f[3]: where(m, f) for f in m["files"][1:]}
        why, end = "", time.time() + seconds
        # The helper makes it quicker and the eyes see pictures. If the engine doesn't start with both, it is tried with less: an answer is worth more than either.
        for parts in dict.fromkeys((tuple(sorted(extra)), tuple(k for k in ("eyes",) if k in extra), (), ("plain",))):
            why = _start(m, program, {k: extra.get(k, "") for k in parts}, end)
            if not why:
                RUN["busy"] += take
                return RUN["port"], RUN["key"]
            print(f"  the model inside ({', '.join(parts) or 'alone'}): {why}", flush=True)
            if "memory" in why and not parts or "kind of model" in why or time.time() > end:
                break
        RUN.update(state="failed", why=why)
        raise Trouble(f"{m['name']} couldn't be started: {why}")


def _start(m, program, extra, end):
    """-> "" when it is ready, or why not"""
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    secret = secrets.token_hex(24)
    run = [program, "-m", where(m, m["files"][0]), "--host", "127.0.0.1", "--port", str(port), "--alias", m["id"], "-c", str(window()), "--parallel", "1", "--cache-ram", "1024",
           "--no-ui", "--no-slots", "--offline", *(m.get("args") or ("--reasoning", "off"))]
    if "plain" not in extra:                  # what it keeps in mind takes half the room; not every kind of model can do that
        run += ["--cache-type-k", "q8_0", "--cache-type-v", "q8_0"]
    if "helper" in extra:
        run += ["-md", extra["helper"], "--spec-type", "draft-mtp", "--spec-draft-n-max", "4"]
    if "eyes" in extra:
        run += ["--mmproj", extra["eyes"]]
    log = hub_home.kept("logs", "engine.log")
    os.makedirs(os.path.dirname(log), exist_ok=True)
    languard.note_spawn(program, "the model inside the app", "nothing: it listens on this Mac only")
    with open(log, "wb") as out:
        k = subprocess.Popen([sys.executable, "-B", "-E", "-s", os.path.abspath(__file__), "--keep"], stdin=subprocess.PIPE, stdout=out, stderr=out)
    k.stdin.write(json.dumps({"run": run, "env": {"LLAMA_API_KEY": secret}}).encode() + b"\n")
    k.stdin.flush()
    RUN.update(id=m["id"], port=port, key=secret, keeper=k, state="loading", why="", last=time.time())
    while time.time() < end and k.poll() is None:
        try:
            c = http.client.HTTPConnection("127.0.0.1", port, timeout=3)
            c.request("GET", "/health")
            good = c.getresponse().status == 200
            c.close()
            if good:
                RUN.update(state="ready", last=time.time())
                return ""
        except (OSError, http.client.HTTPException):
            pass
        time.sleep(0.25)
    why = _say_why(log) or ("it took too long to load" if k.poll() is None else "the engine stopped")
    _down()
    return why


def _tidy():
    while True:
        time.sleep(20)
        with _turn:
            if RUN["state"] == "ready" and not RUN["busy"] and time.time() - RUN["last"] > IDLE and RUN["id"] != _daily(CFG["cfg"] or {}):
                _down()


# ---------------------------------------------------------------- what the rest of the hub sees
def key():
    path = hub_home.kept("data", "engine-key")
    try:
        with open(path, encoding="utf-8") as f:
            k = f.read().strip()
        if re.fullmatch(r"[0-9a-f]{48}", k):
            return k
    except OSError:
        pass
    k = secrets.token_hex(24)
    with open(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as f:
        f.write(k)
    return k


class _Door(http.server.BaseHTTPRequestHandler):
    key = ""

    def log_message(self, *a):
        pass

    def _out(self, code, d):
        b = json.dumps(d).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def _ours(self):
        if hmac.compare_digest(str(self.headers.get("Authorization") or "").encode(), b"Bearer " + self.key.encode()):
            return True
        self._out(401, {"error": {"message": "this model belongs to Hearth on this Mac"}})
        return False

    def do_GET(self):
        if self._ours():
            self._out(200, {"object": "list", "data": [{"id": m["id"], "object": "model"} for m in every() if here(m)]}) if self.path.endswith("/models") else self._out(404, {})

    def do_POST(self):
        if not self._ours():
            return None
        if not self.path.endswith("/chat/completions"):
            return self._out(404, {"error": {"message": "only /v1/chat/completions"}})
        try:
            n = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(n) if 0 < n <= 60_000_000 else b"{}"
            d = json.loads(raw)
            mid = str(d.get("model") or "")
        except (ValueError, AttributeError):
            return self._out(400, {"error": {"message": "send a JSON body"}})
        try:
            port, secret = up(mid, take=True)
        except Trouble as e:
            return self._out(503, {"error": {"message": str(e)}})
        sent = False
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=600)
        try:
            c.request("POST", "/v1/chat/completions", raw, {"Content-Type": "application/json", "Authorization": "Bearer " + secret})
            r = c.getresponse()
            self.send_response(r.status)
            self.send_header("Content-Type", r.headers.get("Content-Type") or "application/json")
            self.send_header("Connection", "close")
            sent = True
            self.end_headers()
            while piece := r.read1(65536):
                self.wfile.write(piece)
                self.wfile.flush()
        except (OSError, http.client.HTTPException) as e:
            if not sent:                      # otherwise whoever asked sees that it broke off
                return self._out(502, {"error": {"message": f"the engine broke off ({type(e).__name__})"}})
        finally:
            c.close()
            self.close_connection = True
            RUN["last"] = time.time()
            with _turn:
                RUN["busy"] -= 1
        return None


class _Server(http.server.ThreadingHTTPServer):
    daemon_threads = True


# ---------------------------------------------------------------- the app's own page
def state():
    rows, daily = [], _daily(CFG["cfg"] or {})
    for m in every():
        ok, need = fits(m)
        rows.append({"id": m["id"], "name": m["name"], "note": m.get("note") or "", "maker": m.get("maker") or "", "page": HF + m["repo"] if m.get("repo") else "", "gb": round(size(m) / 1e9, 1), "needs": need, "fits": ok, "here": here(m),
                     "part": any(os.path.exists(where(m, f) + ".part") for f in m["files"]), "own": bool(m.get("own")), "best": m["id"] == recommended(), "daily": m["id"] == daily, "running": RUN["id"] == m["id"] and RUN["state"] == "ready"})
    try:
        free = shutil.disk_usage(hub_home.HOME).free
    except OSError:
        free = 0
    return {"possible": bool(engine()) and OPEN[0], "memory": round(memory() / GB), "free": round(free / 1e9), "address": f"http://127.0.0.1:{PORT}", "key": _Door.key, "models": rows,
            "fetch": {"id": FETCH["id"], "state": FETCH["state"], "why": FETCH["why"], "part": round(FETCH["done"] / FETCH["all"], 4) if FETCH["all"] else 0}}


def handle(handler, method, path, payload):
    if path.split("?")[0] != "/app/engine":
        return False
    p = payload if isinstance(payload, dict) else {}
    try:
        do = p.get("do") if method == "POST" else ""
        if do == "get":
            m = from_link(p["link"]) if p.get("link") else one(p.get("id"))
            get(m)
        elif do == "add":
            on_the_shelf(from_file(p.get("file")))
        elif do == "stop":
            _stop.set()
        elif do == "remove":
            remove(one(p.get("id")))
        elif method == "POST":
            raise Trouble("that isn't possible")
    except Trouble as e:
        handler._json({"error": str(e)[:1].upper() + str(e)[1:] + "."}, 400)
        return True
    except (OSError, ValueError) as e:
        handler._json({"error": f"That didn't work: {type(e).__name__}."}, 400)
        return True
    handler._json(state())
    return True


OPEN = [False]


def boot(cfg):
    CFG["cfg"] = cfg
    _Door.key = key()
    if not engine():
        return
    try:
        s = _Server(("127.0.0.1", PORT), _Door)
    except OSError as e:                      # another copy of Hearth has it
        print(f"  models inside the app aren't possible here now: port {PORT} is taken ({e.strerror})", flush=True)
        return
    OPEN[0] = True
    atexit.register(_down)
    threading.Thread(target=s.serve_forever, daemon=True, name="the model inside").start()
    threading.Thread(target=_tidy, daemon=True, name="the model inside: put away").start()
    daily = _daily(cfg)
    if daily:                                 # so that the first question doesn't wait for it

        def early():
            try:
                up(daily)
            except Trouble as e:
                print(f"  {e}", flush=True)
        threading.Thread(target=early, daemon=True, name="the model inside: loading").start()


if __name__ == "__main__":
    if sys.argv[1:] == ["--keep"]:
        keep_it()
    sys.exit("This is a part of Hearth for Mac.")
