#!/usr/bin/env python3
"""Reads the script a builder writes (stage_words.SCRIPT) while it is still arriving, and hands over every piece the moment it is whole. Written for this project.

    reader = Reader()
    for text in arriving:
        for piece in reader.feed(text): ...
    for piece in reader.end(finished=True): ...

A piece is a dict, and is saved with the build as it is:
    {"op": "part", "name", "label", "narrate", "code"}    {"op": "title" | "say" | "ack" | "wait" | "note", "text"}
    {"op": "remove", "name"}    {"op": "new", "kind", "text"}    {"op": "pass"}
Models are not exact: a forgotten //@end is made up for by the next line that begins with //@, fences round the code are dropped, a name in plain words is
written with hyphens, and lines that belong to nothing are ignored.
"""
import re

_LINE = re.compile(r"\s*//\s*@([a-z]+)\b[ \t]*(.*)", re.S)
_SPOKEN = {"title": 60, "say": 320, "ack": 320, "wait": 320, "note": 320}
_KNOWN = {*_SPOKEN, "part", "end", "remove", "new", "pass"}
_NEW = re.compile(r"(?:(world|studio|space|explain)\s*:)?\s*(.*)", re.I | re.S)


def plain_name(text):
    """"Base Plate" -> "base-plate" """
    return re.sub(r"[^a-z0-9-]+", "-", str(text or "").lower()).strip("-")


def _quoteless(text, most):
    return text.strip().strip('"')[:most]


class Reader:
    def __init__(self):
        self.rest, self.part, self.code = "", None, []

    @property
    def writing(self):
        """The part that is on its way: {"name", "label", "chars"}, or None."""
        return self.part and {"name": self.part["name"], "label": self.part["label"], "chars": sum(len(line) + 1 for line in self.code)}

    def feed(self, text):
        *lines, self.rest = (self.rest + text).split("\n")
        return [piece for line in lines for piece in self._line(line)]

    def end(self, finished):
        """Nothing more comes. finished: the model had said all it wanted; otherwise a part it was in the middle of is only half and is dropped."""
        pieces = self.feed("\n")
        if finished and len("\n".join(self.code).strip()) > 40:
            pieces += self._close()
        self.part, self.code = None, []
        return pieces

    def _close(self):
        part, code = self.part, "\n".join(self.code).strip("\n")
        self.part, self.code = None, []
        return [{**part, "code": code}] if part and code.strip() else []

    def _line(self, line):
        m = _LINE.match(line)
        word, rest = m.groups() if m and m.group(1) in _KNOWN else (None, "")
        if not word:
            if self.part and not line.strip().startswith("```"):
                self.code.append(line)
            return []
        return self._close() + self._piece(word, rest.strip())

    def _piece(self, word, rest):
        if word == "part":
            name, _, about = rest.partition("|")
            label, _, narration = about.partition("||")
            name = plain_name(name[:60])
            if not rest:
                return []
            self.part = {"op": "part", "name": name or "part", "label": label.strip()[:80] or (name or "part").replace("-", " ").capitalize(), "narrate": narration.strip()[:400]}
        elif word in _SPOKEN:
            return [{"op": word, "text": _quoteless(rest, _SPOKEN[word])}] if rest else []
        elif word == "remove":
            name = plain_name(re.match(r"[\w-]*", rest).group()[:48])
            return [{"op": "remove", "name": name}] if name else []
        elif word == "new":
            kind, text = _NEW.match(rest).groups()
            return [{"op": "new", "kind": (kind or "").lower(), "text": _quoteless(text, 500)}]
        elif word == "pass":
            return [{"op": "pass"}]
        return []


def whole(text):
    """What a script that broke off had finished: everything up to its last //@end."""
    ends = [m.end() for m in re.finditer(r"^\s*//\s*@end\b.*$", text or "", re.M)]
    return text[:ends[-1]].strip() if ends else ""


def standing(pieces):
    """The parts that are on the stage after all these pieces, the newest code of each, in the order they were first built."""
    parts = {}
    for p in pieces:
        if p.get("op") == "part" and p.get("code"):
            parts[p["name"]] = p
        elif p.get("op") == "remove":
            parts.pop(p.get("name"), None)
    return list(parts.values())


def written(part):
    return f"//@part {part['name']} | {part.get('label') or ''}\n{part['code']}\n//@end"
