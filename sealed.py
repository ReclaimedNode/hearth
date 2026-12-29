#!/usr/bin/env python3
"""ROOMS WITHOUT A NETWORK for code that a model wrote. Written for this project (2.5.0).

The browser's policy (CSP) shuts fetch, sockets, pictures and forms, but it has no word for WebRTC, which sends packets to any address. So the page itself takes WebRTC away before foreign code runs. That
alone is not enough: a frame inside the page begins with everything anew. Two ways to close that, for two kinds of page:

  policy(rule, html)    our own page that is handed foreign code (the Lab's room, the Workshop's stage). Only the scripts that are written in it may run, each known by its hash, and each of them takes WebRTC
                        away first. A frame inside has no script of its own then, however it was made.
  guarded(html)         a whole page that a model wrote (rebuilt pages, built apps). Its scripts are its own, so they stay allowed; GUARD runs first, and the browser asks it about every piece of HTML that a
  GUARDED               script puts in (Trusted Types): frames with a page of their own (srcdoc) and javascript: addresses are left out. A browser without Trusted Types only loses WebRTC in the page itself.
"""
import base64
import hashlib
import re

NAMES = '["RTCPeerConnection", "webkitRTCPeerConnection"]'
GUARDED = "require-trusted-types-for 'script'; trusted-types default"
GUARD = """<script>(() => {
  for (const n of %s) try { Object.defineProperty(window, n, { value: undefined, writable: false, configurable: false }); } catch { /* it isn't there */ }
  const really = window.open, inside = /^[\\s\\x00-\\x1f]*(?:blob|data|j\\s*a\\s*v\\s*a\\s*s\\s*c\\s*r\\s*i\\s*p\\s*t)\\s*:/i;
  if (really) window.open = (address, ...more) => { const a = String(address ?? ""); return inside.test(a) ? null : really.call(window, a, ...more); };
  // a page of its own making (blob:) would begin with everything anew: such a link is only for downloading
  const stop = (link) => !!link && inside.test(link.href?.baseVal ?? link.href ?? "") && !link.hasAttribute("download");
  addEventListener("click", (e) => { if (e.composedPath().some((x) => x.localName === "a" && stop(x))) e.preventDefault(); }, true);
  const click = HTMLElement.prototype.click;
  HTMLElement.prototype.click = function () { if (this.localName !== "a" || !stop(this)) click.call(this); };
  const types = window.trustedTypes;
  if (!types) return;
  let end = "";                                   // of what was written last: a word may come in two pieces
  const html = (text, type, where) => {
    let s = String(text);
    if (/srcdoc/i.test(where || "")) return "";
    if (/write/i.test(where || "")) { if (/srcdoc/i.test(end + s.slice(0, 5))) s = " " + s; end = (end + s).slice(-5); }
    return s.replace(/srcdoc/gi, "data-doc");
  };
  types.createPolicy("default", { createHTML: html, createScript: (s, type, where) => (/location|href|navigat/i.test(where || "") ? null : s), createScriptURL: (s) => s });
  // libraries that bring a policy of their own get a plain one: what it lets through goes by the one above
  Object.defineProperty(Object.getPrototypeOf(types), "createPolicy", { value: (name, by = {}) => Object.fromEntries([["name", name], ...["createHTML", "createScript", "createScriptURL"].map((k) => [k, (...a) => (by[k] ? by[k](...a) : a[0])])]) });
})();</script>""" % NAMES
_SCRIPT = re.compile(r"<script\b([^>]*)>(.*?)</script\s*>", re.S | re.I)
_FIRST = re.compile(rb"^(?:\xef\xbb\xbf)?\s*<!doctype[^>]*>", re.I)


def policy(rule, html):
    """The policy with the hash of every script that stands in this page. What is only data (application/json) is no script."""
    own = [f"'sha256-{base64.b64encode(hashlib.sha256(m.group(2).encode('utf-8')).digest()).decode()}'" for m in _SCRIPT.finditer(html) if "json" not in m.group(1).lower()]
    return rule.replace("script-src ", "script-src " + " ".join(own) + " ", 1)


def guarded(html):
    """A page that a model wrote, with GUARD in front of everything in it (behind the doctype, or the browser would draw it by other rules). Text or bytes, and the same comes back."""
    data = html.encode("utf-8") if isinstance(html, str) else html
    data = re.sub(rb"srcdoc", b"data-doc", data, flags=re.I)
    m = _FIRST.match(data)
    at = m.end() if m else 0
    data = data[:at] + GUARD.encode() + data[at:]
    return data.decode("utf-8") if isinstance(html, str) else data
