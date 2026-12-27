#!/usr/bin/env python3
"""A clean browser: Chrome with nothing in it, opened for one page and thrown away afterwards. Written for this project.

    with Chrome(programs.chrome(cfg), home, "taking example.com apart", way_out=gate) as chrome:
        chrome.page.go("https://example.com/")
        chrome.page.value("document.title");  chrome.page.wheel(300);  chrome.page.picture()

Nobody's own Chrome is touched: this one starts with an empty profile (no cookies, no cache, so sizes are what a new visitor downloads), without
Google's background services and without a proxy from the environment, and its remote control listens on this machine only. When the block is left it is
closed and its profile deleted, whatever happened in between. One that was left over by a Jarvis that crashed is cleared away by the next.

test_page() opens a page that a builder just made and reports what goes wrong in it. Python 3 standard library only.
"""
import base64
import itertools
import json
import os
import re
import shutil
import signal
import subprocess
import tempfile
import threading
import time
import urllib.parse

import languard
from ws_client import TEXT, WebSocket

# The browser runs on the hub, so a page could send it to, or load something from, an address at home. In it, the names of this machine and of private
# networks lead nowhere. (A teardown also gives it a way out of its own, languard.WebGate, which looks at the address behind every name.)
_AT_HOME = ["localhost", "*.localhost", "*.local", "*.lan", "*.internal", "*.home.arpa", "[::1]", "0.*", "10.*", "127.*", "169.254.*", "192.168.*",
            *(f"172.{n}.*" for n in range(16, 32)), *(f"100.{n}.*" for n in range(64, 128))]
NOT_AT_HOME = " , ".join(f"MAP {name} ~NOTFOUND" for name in _AT_HOME)
START_S, OWNER = 25, "jarvis-owner.json"


class Gone(RuntimeError):
    """The browser did not start, or is not there any more."""


class Page:
    """The one page of a clean browser, steered through Chrome's own protocol (DevTools)."""

    def __init__(self, socket):
        self.ws, self.number, self.answers, self.happened = socket, itertools.count(1), {}, []
        self.news, self.sending, self.closed, self.session, self.target = threading.Condition(), threading.Lock(), "", None, None
        threading.Thread(target=self._listen, daemon=True, name="clean chrome").start()

    # ---- the wire: one thread reads everything, whoever asked waits for his answer
    def _listen(self):
        try:
            while True:
                m = json.loads(self.ws.recv())
                if m.get("method") == "Page.javascriptDialogOpening":            # an alert() stops the whole page until somebody clicks
                    self._send("Page.handleJavaScriptDialog", {"accept": False})
                with self.news:
                    if "id" in m:
                        self.answers[m["id"]] = m
                    else:
                        self.happened.append(m)
                    self.news.notify_all()
        except (OSError, ValueError) as e:
            with self.news:
                self.closed = str(e) or "closed"
                self.news.notify_all()

    def _send(self, method, params=None):
        n = next(self.number)
        words = {"id": n, "method": method, "params": params or {}, **({"sessionId": self.session} if self.session else {})}
        with self.sending:
            self.ws.send(TEXT, json.dumps(words).encode())
        return n

    def ask(self, method, params=None, wait=20):
        n = self._send(method, params)
        with self.news:
            if not self.news.wait_for(lambda: n in self.answers or self.closed, wait):
                raise TimeoutError(f"the browser did not answer to {method}")
            m = self.answers.pop(n, None)
        if m is None:
            raise Gone(f"the browser is gone ({self.closed})")
        if m.get("error"):
            raise RuntimeError(f"{method}: {str(m['error'].get('message'))[:120]}")
        return m.get("result") or {}

    # ---- what one can do with a page
    def attach(self):
        self.target = next(t["targetId"] for t in self.ask("Target.getTargets")["targetInfos"] if t["type"] == "page")
        self.session = self.ask("Target.attachToTarget", {"targetId": self.target, "flatten": True})["sessionId"]
        self.ask("Page.enable")

    def go(self, url, wait=25):
        """Open it and wait until it says that it is loaded. False when it takes longer: many pages never finish, and there is enough to see."""
        before = len(self.happened)
        why = self.ask("Page.navigate", {"url": url}, 40).get("errorText")
        if why:
            raise RuntimeError(f"it did not open ({why})")
        return self.wait_for("Page.loadEventFired", before, wait)

    def wait_for(self, event, since, wait):
        with self.news:
            return bool(self.news.wait_for(lambda: self.closed or any(m["method"] == event for m in self.happened[since:]), wait)) and not self.closed

    def value(self, script, wait=15):
        """What a line of JavaScript on the page comes to."""
        return self.ask("Runtime.evaluate", {"expression": script, "returnByValue": True, "awaitPromise": True}, wait).get("result", {}).get("value")

    def wheel(self, pixels):
        """Turn the mouse wheel in the middle of the page. (Many sites scroll by themselves and only listen to the wheel, not to scrollTo.)"""
        self.ask("Input.dispatchMouseEvent", {"type": "mouseWheel", "x": 640, "y": 380, "deltaX": 0, "deltaY": pixels})

    def picture(self):
        """What can be seen of it now, as PNG."""
        return base64.b64decode(self.ask("Page.captureScreenshot", {"format": "png"}, 30)["data"])


class Chrome:
    def __init__(self, browser, home, why, hidden=True, own_page=False, way_out=None):
        """browser: the program. home: a folder for the profile. why: for the log. own_page: a page of this very Jarvis, so addresses at home have to work. way_out: a languard.WebGate."""
        self.browser, self.folder, self.why, self.hidden, self.own_page, self.way_out = browser, os.path.join(home, "profiles"), why, hidden, own_page, way_out
        self.program = self.profile = self.page = self.endpoint = None

    def switches(self):
        out = [f"--user-data-dir={self.profile}", "--remote-debugging-port=0", "--remote-debugging-address=127.0.0.1",          # 0: a free one, which Chrome writes down
               "--window-size=1280,820", "--window-position=60,60", "--disable-extensions", "--mute-audio", *languard.QUIET_CHROME_FLAGS]
        if self.hidden:
            out.append("--headless")
        if not self.own_page:
            # (the way out is on this machine, so its own address is the one exception; it refuses to go on to anything at home)
            out.append("--host-resolver-rules=" + NOT_AT_HOME + (" , EXCLUDE 127.0.0.1" if self.way_out else ""))
        if self.way_out:
            out += [f"--proxy-server=http://127.0.0.1:{self.way_out.port}", "--proxy-bypass-list=<-loopback>", "--force-webrtc-ip-handling-policy=disable_non_proxied_udp"]
        return out

    def __enter__(self):
        if not self.browser:
            raise Gone("there is no Chrome here")
        os.makedirs(self.folder, exist_ok=True)
        clear_leftovers(self.folder)
        self.profile = tempfile.mkdtemp(prefix="clean-", dir=self.folder)
        languard.note_spawn(self.browser, "a clean browser for " + self.why, "that page and whatever it loads; Chrome's own background services are off")
        try:
            self.program = subprocess.Popen([self.browser, *self.switches(), "about:blank"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=languard.child_env(), start_new_session=True)
            with open(os.path.join(self.profile, OWNER), "w", encoding="utf-8") as f:
                json.dump({"jarvis": os.getpid(), "chrome": self.program.pid}, f)
            port, path = self._address()
            self.endpoint = f"http://127.0.0.1:{port}"
            socket = WebSocket(f"ws://127.0.0.1:{port}{path}", who="the browser", reason="clean browser: its remote control on this machine")
            socket.connect()
            self.page = Page(socket)
            self.page.attach()
        except BaseException:
            self.close()
            raise
        return self

    def _address(self):
        note, end = os.path.join(self.profile, "DevToolsActivePort"), time.time() + START_S
        while time.time() < end and self.program.poll() is None:
            try:
                with open(note, encoding="utf-8") as f:
                    port, path = f.read().split("\n")[:2]
                return int(port), path
            except (OSError, ValueError):                                          # not written yet, or only half of it
                time.sleep(0.1)
        raise Gone("the browser did not start")

    def close(self):
        if self.page:
            self.page.ws.close()
        if self.program:
            _stop(self.program.pid)
            try:
                self.program.wait(5)
            except subprocess.TimeoutExpired:
                pass
            _stop(self.program.pid, signal.SIGKILL)                                # its helpers outlive it on a slow machine, and would write the profile anew (2.4.3)
        if self.profile:
            _delete(self.profile)

    def __exit__(self, *_):
        self.close()


def _stop(pid, how=signal.SIGTERM):
    """Chrome is a dozen programs. They were started as a group of their own, and go as one."""
    try:
        os.killpg(pid, how)
    except (ProcessLookupError, PermissionError):
        pass


def _delete(folder):
    for _ in range(50):                                                            # its last programs may still be writing
        shutil.rmtree(folder, ignore_errors=True)
        if not os.path.exists(folder):
            return
        time.sleep(0.2)


def _alive(pid):
    try:
        os.kill(int(pid), 0)
        return True
    except PermissionError:
        return True
    except (OSError, ValueError, TypeError):
        return False


def clear_leftovers(folder):
    """Browsers whose Jarvis is no longer there. Those of a Jarvis that is still running are left alone, also another person's."""
    for name in os.listdir(folder):
        profile = os.path.join(folder, name)
        try:
            with open(os.path.join(profile, OWNER), encoding="utf-8") as f:
                owner = json.load(f)
        except (OSError, ValueError):
            owner = {}
            if time.time() - os.path.getmtime(profile) < 60:                       # one that is starting right now
                continue
        mine_and_closed = owner.get("jarvis") == os.getpid() and not _alive(owner.get("chrome"))         # a folder of ours that could not be deleted at the time (2.4.3)
        if _alive(owner.get("jarvis")) and not mine_and_closed:
            continue
        if _alive(owner.get("chrome")) and _is_ours(owner["chrome"], profile):
            _stop(owner["chrome"], signal.SIGKILL)
        _delete(profile)


def _is_ours(pid, profile):
    """The number of a program is given to another one some day: look whether it is still our browser."""
    try:
        return profile in subprocess.run(["ps", "-ww", "-o", "command=", "-p", str(int(pid))], capture_output=True, text=True, timeout=5).stdout
    except (OSError, subprocess.SubprocessError):
        return False


# ================================================================ does a page work?
_NOT_MISSED = re.compile(r"favicon\.ico$|\.map$")                                # the browser asks for these by itself


def _file(url):
    return os.path.basename(urllib.parse.urlsplit(str(url or "")).path)


def troubles(happened):
    """What went wrong, a line each, out of the browser's events: errors nobody caught, errors written to the console, files that did not come."""
    out, asked_for = [], {}
    for m in happened:
        kind, p = m["method"], m.get("params") or {}
        line = ""
        if kind == "Network.requestWillBeSent":
            asked_for[p.get("requestId")] = p.get("request", {}).get("url")
        elif kind == "Runtime.exceptionThrown":
            d = p.get("exceptionDetails") or {}
            what = str(d.get("exception", {}).get("description") or d.get("text") or "an error").splitlines()[0]
            line = f"error: {what}" + (f" ({_file(d['url'])}, line {d.get('lineNumber', 0) + 1})" if d.get("url") else "")
        elif kind == "Runtime.consoleAPICalled" and p.get("type") in ("error", "assert"):
            line = "the page reports: " + " ".join(str(next((a[k] for k in ("value", "description") if k in a), a.get("type")))[:160] for a in p.get("args", ()))
        elif kind == "Log.entryAdded":
            e = p.get("entry") or {}
            if e.get("level") == "error" and e.get("source") != "network":           # (missing files are counted below)
                line = f"the browser reports: {e.get('text')}"
        elif kind == "Network.responseReceived":
            r = p.get("response") or {}
            if (r.get("status") or 0) >= 400 and not _NOT_MISSED.search(_file(r.get("url"))):
                line = f"not there ({r['status']}): {_file(r.get('url')) or r.get('url')}"
        elif kind == "Network.loadingFailed" and not p.get("canceled"):
            url = asked_for.get(p.get("requestId"))
            if not _NOT_MISSED.search(_file(url)):
                line = f"did not load: {_file(url) or url or 'a file'} ({p.get('errorText')})"
        if line and line[:260] not in out:
            out.append(line[:260])
    return out[:12]


def test_page(url, browser, home, picture=None, least=6.0, most=25.0):
    """Open a page of this Jarvis unseen and watch it for a while -> {"ok", "errors", "shot", "took_s"}. A page may fetch its parts one after the other, so it is
    watched until two seconds have passed without a new request."""
    began, shot = time.time(), False
    try:
        with Chrome(browser, home, "testing " + (urllib.parse.urlsplit(url).path or url)[:80], own_page=True) as chrome:
            page = chrome.page
            for part in ("Runtime", "Log", "Network"):
                page.ask(part + ".enable")
            opened = time.time()
            try:
                page.go(url, most)
            except RuntimeError as e:
                return {"ok": False, "errors": [f"the page never opened: {e}"], "shot": False, "took_s": round(time.time() - began, 1)}
            while time.time() - opened < most:
                had = len(page.happened)
                time.sleep(2)
                if time.time() - opened >= least and not any(m["method"] == "Network.requestWillBeSent" for m in page.happened[had:]):
                    break
            errors = troubles(list(page.happened))
            if picture:
                try:
                    with open(picture, "wb") as f:
                        f.write(page.picture())
                    shot = True
                except (OSError, RuntimeError, KeyError):
                    pass
    except (OSError, RuntimeError, StopIteration) as e:
        return {"ok": False, "errors": [f"test browser: {str(e)[:160]}"], "shot": False, "took_s": round(time.time() - began, 1)}
    return {"ok": not errors, "errors": errors, "shot": shot, "took_s": round(time.time() - began, 1)}
