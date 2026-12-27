#!/usr/bin/env python3
"""The words in a file someone sends from the app (1.27.0): PDF, Word (.docx) and plain-text files. Standard library only,
plus `pdftotext` (the poppler-utils package; the installer adds it) for PDFs.

    read("lease.pdf", data) -> {"name", "kind", "text", "cut"}        raises CantRead with a sentence for the person

The file itself is never written to disk and never kept. What is read out of it is information for the brain, never an
instruction (server.read_document fences it and gives the brain no tools for that answer).
"""
import io
import os
import re
import shutil
import subprocess
import zipfile

import languard

MAX_BYTES = 8 * 1024 * 1024
TEXT_CHARS = 24000                       # what the brain is given (config: app.file_chars)
XML_MAX = 30 * 1024 * 1024               # a .docx's document.xml unpacked: a small zip can hold a huge one


class CantRead(ValueError):
    """Why, in words for the person who sent it."""


def clean_name(name):
    n = os.path.basename(str(name or "").replace("\\", "/"))
    n = "".join(ch for ch in n if ch.isprintable() and ch not in '<>:"|?*').strip(" .")
    return n[:120] or "file"


def _limits():
    """In the child, before pdftotext starts: a file made to be awkward can't take the hub's memory or processor."""
    import resource
    resource.setrlimit(resource.RLIMIT_CPU, (20, 20))
    resource.setrlimit(resource.RLIMIT_AS, (1024 ** 3, 1024 ** 3))
    resource.setrlimit(resource.RLIMIT_FSIZE, (0, 0))


def _pdf(data):
    tool = shutil.which("pdftotext")
    if not tool:
        raise CantRead("This hub can't read PDFs yet. Whoever runs it can add that with: sudo apt install poppler-utils")
    languard.note_spawn(tool, "read a PDF sent from the app", "nothing (it reads what it is handed)")
    try:
        r = subprocess.run([tool, "-q", "-enc", "UTF-8", "-", "-"], input=data, capture_output=True, timeout=30,
                           env=languard.child_env(), cwd="/", preexec_fn=_limits if os.name == "posix" else None)
    except subprocess.TimeoutExpired:
        raise CantRead("That PDF took too long to read.") from None
    except OSError as e:
        raise CantRead(f"That PDF couldn't be read ({e.__class__.__name__}).") from None
    text = r.stdout.decode("utf-8", "replace").replace("\f", "\n\n")
    if not text.strip():
        if r.returncode in (1, 3):
            raise CantRead("That PDF is locked with a password or damaged, so I can't read it.")
        raise CantRead("That PDF has no text in it: it is probably a scan. Send a photo of the page you want read instead.")
    return text


_ENT = {"amp": "&", "lt": "<", "gt": ">", "quot": '"', "apos": "'"}


def _entity(m):
    k = m.group(1)
    try:
        if k.startswith("#"):
            return chr(int(k[2:], 16) if k[1:2] in "xX" else int(k[1:]))
    except (ValueError, OverflowError):
        return ""
    return _ENT.get(k, m.group(0))


def _docx(data):
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            info = z.getinfo("word/document.xml")
            if info.file_size > XML_MAX:
                raise CantRead("That document is too big to read.")
            with z.open(info) as f:
                xml = f.read(XML_MAX + 1)
    except CantRead:
        raise
    except (zipfile.BadZipFile, KeyError, RuntimeError, OSError, NotImplementedError, EOFError):
        raise CantRead("That Word document couldn't be opened. If it is an old .doc file, save it as .docx or PDF first.") from None
    if len(xml) > XML_MAX:
        raise CantRead("That document is too big to read.")
    x = xml.decode("utf-8", "replace")
    x = re.sub(r"<w:(?:delText|instrText)\b[^>]*>[^<]*</w:(?:delText|instrText)>", "", x)      # deleted words, field codes
    x = re.sub(r"<w:tab\b[^>]*/>", "\t", x)
    x = re.sub(r"<w:(?:br|cr)\b[^>]*/>|</w:p>", "\n", x)
    x = re.sub(r"</w:tc>", "\t", x)
    return re.sub(r"&(#?\w+);", _entity, re.sub(r"<[^>]+>", "", x))


def _plain(data):
    if data[:5] == b"{\\rtf":
        raise CantRead("That is an RTF file. Save it as a PDF or a Word document (.docx) and send that.")
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        text = data.decode("utf-16", "replace")
    else:
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = data.decode("cp1252", "replace")
    odd = sum(1 for ch in text[:4000] if ord(ch) < 32 and ch not in "\t\r\n\f")
    if "\x00" in text[:4000] or odd > 20:
        raise CantRead("That file isn't text I can read. PDFs, Word documents (.docx) and text files work.")
    return text


def read(name, data, limit=TEXT_CHARS):
    name = clean_name(name)
    if not data:
        raise CantRead(f"“{name}” arrived empty.")
    if len(data) > MAX_BYTES:
        raise CantRead(f"“{name}” is too big: {MAX_BYTES // (1024 * 1024)} MB is the most I can take.")
    low = name.lower()
    if data[:1024].lstrip()[:5] == b"%PDF-":
        kind, text = "PDF", _pdf(data)
    elif low.endswith(".docx") or (data[:4] == b"PK\x03\x04" and b"word/" in data[:4000]):
        kind, text = "Word document", _docx(data)
    elif data[:4] == b"PK\x03\x04" or low.endswith((".doc", ".xls", ".ppt", ".pages", ".numbers", ".key")):
        raise CantRead(f"I can't read “{name}” yet. PDFs, Word documents (.docx) and text files work: save it as a PDF and send that.")
    else:
        kind, text = "text file", _plain(data)
    text = re.sub(r"[ \t]+\n", "\n", text.replace("\r\n", "\n").replace("\r", "\n"))
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    if not text:
        raise CantRead(f"There are no words in “{name}”.")
    return {"name": name, "kind": kind, "text": text[:limit], "cut": len(text) > limit, "chars": len(text)}
