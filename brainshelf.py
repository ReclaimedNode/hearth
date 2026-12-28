#!/usr/bin/env python3
"""THE FAMILY BRAIN SHELF (1.17.0): one list of brains, set by a master on the Settings page, and for each person which of
them their Jarvis may use and which one it starts on.

Where it lives (the family database, written only by the front door):
  family_brains        the shelf: one row per brain. The whole brain (address, model, key, extra_body) is sealed with
                       the front door's own key (family.json "brains_key"), so a copy of the database shows no keys.
  family_brain_access  per person: {"brains": [...], "default": "..."} (no secrets). Member "*" is the setting for
                       someone added later.
  family_member_brains per person: the brains they may use, keys included, sealed with THAT person's door secret
                       (the secret only the front door and their own Jarvis know). A child's Jarvis can read the table
                       but can open only its own row, so it never holds a key to a brain it wasn't given.

Each person's Jarvis reads its own row every minute (family_link.py) and swaps its shelf; nothing else changes.
Children stay on their default brain: switching brains is not one of the things a child's Jarvis may do.

Standard library only (the front door imports it, and it runs without the rest of Jarvis).
"""
import base64
import hashlib
import hmac
import json
import os
import re
import urllib.parse

MAGIC = b"JBS1:"
NAME_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,31}$")
FIELDS = ("label", "base_url", "model", "api", "api_key", "extra_body", "timeout", "context", "max_output")
# 2.4.7: how big a model is, in tokens: what fits into it, and how long one answer may be. For what makes long things (the Workshop, the Studio, missions).
SIZES = {"context": (2048, 4_000_000, "The context size"), "max_output": (256, 1_000_000, "The longest answer")}
PLACEHOLDER = "PUT-YOUR-KEY-HERE"


class ShelfError(Exception):
    pass


# ---------------------------------------------------------------- sealing (HMAC-SHA256 keystream + HMAC tag)
def _keys(secret, purpose):
    raw = secret.encode("utf-8") if isinstance(secret, str) else bytes(secret or b"")
    if len(raw) < 16:
        raise ShelfError("the sealing secret is missing or too short")
    prk = hmac.new(b"jarvis-brainshelf-v1", raw, hashlib.sha256).digest()
    return {k: hmac.new(prk, purpose.encode() + b"|" + k.encode(), hashlib.sha256).digest() for k in ("enc", "mac")}


def _stream(key, nonce, n):
    out, ctr = bytearray(), 0
    while len(out) < n:
        out += hmac.new(key, nonce + ctr.to_bytes(8, "big"), hashlib.sha256).digest()
        ctr += 1
    return bytes(out[:n])


def seal(secret, obj, purpose="shelf"):
    """obj -> text safe for a database column. Only someone with the same secret (and purpose) can open it."""
    k = _keys(secret, purpose)
    plain = json.dumps(obj, sort_keys=True).encode("utf-8")
    nonce = os.urandom(16)
    ct = bytes(a ^ b for a, b in zip(plain, _stream(k["enc"], nonce, len(plain))))
    tag = hmac.new(k["mac"], MAGIC + nonce + ct, hashlib.sha256).digest()
    return base64.b64encode(MAGIC + nonce + ct + tag).decode("ascii")


def unseal(secret, text, purpose="shelf"):
    try:
        blob = base64.b64decode(str(text or ""), validate=True)
    except ValueError as e:
        raise ShelfError("sealed data is not readable") from e
    if not blob.startswith(MAGIC) or len(blob) < len(MAGIC) + 16 + 32:
        raise ShelfError("sealed data is malformed")
    k = _keys(secret, purpose)
    nonce, ct, tag = blob[len(MAGIC):len(MAGIC) + 16], blob[len(MAGIC) + 16:-32], blob[-32:]
    if not hmac.compare_digest(tag, hmac.new(k["mac"], MAGIC + nonce + ct, hashlib.sha256).digest()):
        raise ShelfError("sealed data does not open with this secret (or was altered)")
    return json.loads(bytes(a ^ b for a, b in zip(ct, _stream(k["enc"], nonce, len(ct)))).decode("utf-8"))


# ---------------------------------------------------------------- brains
def clean_name(name):
    n = re.sub(r"[^a-z0-9_-]+", "-", str(name or "").strip().lower()).strip("-")[:32]
    if not NAME_RE.match(n or ""):
        raise ShelfError("A brain's name is 1-32 letters, digits, - or _ (for example: qwen, claude, studio).")
    return n


def clean_brain(d, old=None):
    """A brain as typed on the Settings page -> the stored form. An empty api_key keeps the old one."""
    old = old or {}
    b = {}
    b["label"] = " ".join(str(d.get("label") or "").split())[:80]
    url = str(d.get("base_url") or "").strip()
    p = urllib.parse.urlsplit(url)
    if p.scheme not in ("http", "https") or not p.hostname or p.username or p.password:
        raise ShelfError("The address must be http(s)://host[:port]/v1 (no user name or password in it).")
    b["base_url"] = url.rstrip("/")
    b["model"] = str(d.get("model") or "").strip()[:200]
    if not b["model"]:
        raise ShelfError("Type the model name exactly as the server lists it.")
    b["api"] = "anthropic" if str(d.get("api") or "").lower() == "anthropic" else "openai"
    key = d.get("api_key")
    key = old.get("api_key", "none") if key is None or str(key).strip() == "" else str(key).strip()
    if len(key) > 512 or any(ord(ch) < 33 for ch in key):
        raise ShelfError("That key doesn't look right (no spaces or line breaks).")
    b["api_key"] = key
    eb = d.get("extra_body", old.get("extra_body"))
    if isinstance(eb, str):
        eb = eb.strip()
        try:
            eb = json.loads(eb) if eb else None
        except ValueError as e:
            raise ShelfError("Extra settings must be JSON, for example {\"reasoning_effort\": \"none\"}.") from e
    if eb is not None and not isinstance(eb, dict):
        raise ShelfError("Extra settings must be a JSON object, for example {\"reasoning_effort\": \"none\"}.")
    if eb:
        b["extra_body"] = eb
    t = d.get("timeout", old.get("timeout"))
    if t not in (None, ""):
        try:
            b["timeout"] = max(5, min(600, int(t)))
        except (TypeError, ValueError) as e:
            raise ShelfError("The timeout is a number of seconds.") from e
    for k, (least, most, what) in SIZES.items():         # not sent: as it was. Sent empty: Jarvis goes back to his own guess
        v = d.get(k, old.get(k))
        if v in (None, ""):
            continue
        try:
            v = int(str(v).replace(",", "").replace(" ", ""))
        except ValueError as e:
            raise ShelfError(f"{what} is a number of tokens, for example 32768.") from e
        if not least <= v <= most:
            raise ShelfError(f"{what} is between {least:,} and {most:,} tokens.")
        b[k] = v
    if b.get("max_output", 0) >= b.get("context", 1 << 60):
        raise ShelfError("The longest answer has to be smaller than the context size: the question needs room too.")
    return b


def public(b):
    """A brain as the Settings page may show it: never the key, only whether there is one."""
    out = {k: v for k, v in b.items() if k != "api_key"}
    k = str(b.get("api_key") or "")
    out["has_key"] = bool(k) and k.lower() != "none" and PLACEHOLDER not in k
    return out


def from_config(cfg):
    """The brains in a Jarvis config.json, 'same-as:<brain>' keys filled in (the shelf stores real keys)."""
    brains = {}
    src = cfg.get("brains") or {}
    for name, b in src.items():
        try:
            n = clean_name(name)
        except ShelfError:
            continue
        x = {k: b[k] for k in FIELDS if k in b}
        k = str(x.get("api_key") or "")
        if k.startswith("same-as:"):
            x["api_key"] = str((src.get(k.split(":", 1)[1].strip()) or {}).get("api_key") or PLACEHOLDER)
        if b.get("label"):
            x["label"] = str(b["label"])[:80]
        if x.get("base_url") and x.get("model"):
            brains[n] = x
    return brains


def for_person(shelf, access, role, family_default=None):
    """-> (names they may use, their default). A child gets their default only (children don't switch brains)."""
    names = [n for n in (access or {}).get("brains") or [] if n in shelf]
    default = (access or {}).get("default")
    if default not in shelf:
        default = family_default if family_default in shelf else (names[0] if names else (next(iter(shelf), None)))
    if access is None:                                   # nobody has chosen for this person yet
        names = list(shelf) if role == "adult" else []
    if default and default not in names:
        names.insert(0, default)
    if role == "child":
        names = [default] if default else []
    return names, default


def member_payload(shelf, access, role, family_default=None):
    names, default = for_person(shelf, access, role, family_default)
    return {"v": 1, "default": default, "brains": {n: shelf[n] for n in names}}


def check_payload(p):
    """What a person's Jarvis accepts from its row: -> (brains, default) or raises."""
    if not isinstance(p, dict) or not isinstance(p.get("brains"), dict) or not p["brains"]:
        raise ShelfError("no brains for this person")
    brains = {}
    for n, b in p["brains"].items():
        if NAME_RE.match(str(n)) and isinstance(b, dict) and b.get("base_url") and b.get("model"):
            brains[n] = {k: b[k] for k in FIELDS if k in b}
    default = p.get("default")
    if default not in brains:
        raise ShelfError("this person's default brain is not among their brains")
    return brains, default
