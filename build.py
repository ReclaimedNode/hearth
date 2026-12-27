#!/usr/bin/env python3
"""Knowledge Galaxy indexer. Python 3 standard library only.

Scans every .md file under the notes folder and writes:
  viewer/graph-data.js   const GRAPH = {nodes: [...], links: [...]}  (served to browsers)
  brain-index.json       fuller note text for /chat retrieval        (project root, never served)

Usage:  python3 build.py [notes_dir]
notes_dir defaults to "notes_dir" in config.json, else ./notes.
Every node's numeric id equals its index in the nodes array.
"""
import json
import os
import re
import sys
from itertools import combinations

ROOT = os.path.dirname(os.path.abspath(__file__))
EXCERPT_CHARS = 700
BRAIN_CHARS = 4000            # per-note text kept for retrieval
SHARED_LINK_CAP = 12          # skip a shared [[target]] linked from more notes than this (avoids hairballs)

WIKILINK = re.compile(r"\[\[([^\]|#]+)(?:#[^\]|]*)?(?:\|[^\]]*)?\]\]")
FRONTMATTER = re.compile(r"\A---\s*\n.*?\n---\s*\n", re.S)


def load_config():
    try:
        with open(os.path.join(ROOT, "config.json"), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def norm(s):
    return re.sub(r"\s+", " ", re.sub(r"[_\-]+", " ", s)).strip().lower()


def plain(md):
    """Markdown -> readable plain text for excerpts."""
    t = FRONTMATTER.sub("", md)
    t = re.sub(r"```.*?```", " ", t, flags=re.S)
    t = WIKILINK.sub(lambda m: m.group(1), t)
    t = re.sub(r"!\[[^\]]*\]\([^)]*\)", " ", t)
    t = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", t)
    t = re.sub(r"^\s{0,3}#{1,6}\s*", "", t, flags=re.M)
    t = re.sub(r"[*_`>]+", "", t)
    return t


def excerpt(text, limit):
    flat = re.sub(r"\s+", " ", text).strip()
    if len(flat) <= limit:
        return flat
    cut = flat[:limit]
    space = cut.rfind(" ")
    return (cut[:space] if space > limit * 0.8 else cut).rstrip(",.;: ") + "…"


def main():
    cfg = load_config()
    notes_dir = sys.argv[1] if len(sys.argv) > 1 else cfg.get("notes_dir", "notes")
    if not os.path.isabs(notes_dir):
        notes_dir = os.path.join(ROOT, notes_dir)
    notes_dir = os.path.normpath(notes_dir)
    if not os.path.isdir(notes_dir):
        sys.exit(f"Notes folder not found: {notes_dir}")

    paths = []
    for dirpath, dirnames, filenames in os.walk(notes_dir):
        dirnames[:] = sorted(d for d in dirnames if not d.startswith("."))
        paths += [os.path.join(dirpath, f) for f in sorted(filenames) if f.lower().endswith(".md")]
    paths.sort(key=lambda p: os.path.relpath(p, notes_dir).lower())
    # family mode: the family's shared notes (family_link.py keeps a read-only copy here) join the galaxy as "Family"
    fam = (cfg.get("family") or {}).get("notes_dir") or "family-notes"
    fam = os.path.normpath(fam if os.path.isabs(fam) else os.path.join(ROOT, fam))
    family_paths = []
    if (cfg.get("family") or {}) and os.path.isdir(fam):
        for dirpath, dirnames, filenames in os.walk(fam):
            dirnames[:] = sorted(d for d in dirnames if not d.startswith("."))
            family_paths += [os.path.join(dirpath, f) for f in sorted(filenames) if f.lower().endswith(".md")]
        family_paths.sort(key=lambda p: os.path.relpath(p, fam).lower())

    nodes, brain, raw = [], [], []
    fam_set = set(family_paths)
    for i, p in enumerate(paths + family_paths):
        with open(p, encoding="utf-8", errors="replace") as f:
            md = f.read()
        if p in fam_set:
            rel = os.path.join("family", os.path.relpath(p, fam))
            group = "Family"
        else:
            rel = os.path.relpath(p, notes_dir)
            parent = os.path.dirname(rel)
            group = os.path.basename(parent) if parent else os.path.basename(notes_dir)
        label = os.path.splitext(os.path.basename(p))[0]
        text = plain(md)
        body = re.sub(r"^\s*" + re.escape(label) + r"\s*\n", "", text.lstrip(), count=1)  # drop a heading that repeats the title
        nodes.append({"id": i, "label": label, "group": group, "excerpt": excerpt(body, EXCERPT_CHARS), "path": rel})
        brain.append({"id": i, "label": label, "group": group, "path": rel, "text": excerpt(body, BRAIN_CHARS)})
        raw.append((md, norm(text)))

    by_title = {norm(n["label"]): n["id"] for n in nodes}
    pairs = {}

    def add(a, b, kind):
        if a == b:
            return
        key = (min(a, b), max(a, b))
        if key not in pairs or kind == "wikilink":
            pairs[key] = kind

    targets = {}
    for i, (md, low) in enumerate(raw):
        wl = {norm(m) for m in WIKILINK.findall(md)}
        for t in wl:
            targets.setdefault(t, set()).add(i)
            if t in by_title:
                add(i, by_title[t], "wikilink")
        for title, j in by_title.items():           # plain mention of another note's title
            if j != i and len(title) >= 4 and re.search(r"(?<![a-z0-9])" + re.escape(title) + r"(?![a-z0-9])", low):
                add(i, j, "mention")
    for t, members in targets.items():              # notes that share a [[wikilink]]
        if 2 <= len(members) <= SHARED_LINK_CAP:
            for a, b in combinations(sorted(members), 2):
                add(a, b, "shared")

    links = [{"source": a, "target": b, "kind": k} for (a, b), k in sorted(pairs.items())]
    degree = [0] * len(nodes)
    for l in links:
        degree[l["source"]] += 1
        degree[l["target"]] += 1
    for n in nodes:
        n["degree"] = degree[n["id"]]
    assert all(n["id"] == idx for idx, n in enumerate(nodes))

    os.makedirs(os.path.join(ROOT, "viewer"), exist_ok=True)
    with open(os.path.join(ROOT, "viewer", "graph-data.js"), "w", encoding="utf-8") as f:
        f.write("// Generated by build.py. Do not edit by hand.\n")
        f.write("const GRAPH = " + json.dumps({"nodes": nodes, "links": links}, ensure_ascii=False) + ";\n")
    with open(os.path.join(ROOT, "brain-index.json"), "w", encoding="utf-8") as f:
        json.dump({"notes_dir": notes_dir, "notes": brain}, f, ensure_ascii=False)

    groups = sorted({n["group"] for n in nodes})
    print(f"Indexed {len(nodes)} notes, {len(links)} links, {len(groups)} groups ({', '.join(groups)}) from {notes_dir}")


if __name__ == "__main__":
    main()
