#!/usr/bin/env python3
"""HEARTH WITHOUT A SERVER: how Hearth for Mac runs the hub it carries inside itself. One person, one Mac, nothing to install.

    python3 -B standalone.py --home "~/Library/Application Support/Hearth/Hub"

The app writes one line of JSON to this program's standard input, and keeps that pipe open for as long as it wants the hub to run:

    {"key": "<a secret, made new each time>", "name": "Sam"}       name: only used when the folder is made
    {..., "back": "2026-12-29 16.48.56 from 2.6.0"}                 first go back to this copy from before an update (before-updates/)

This program answers with one line on standard output once the hub can be asked something:

    HEARTH {"port": 4730, "version": "2.6.0", "new": true}         new: nothing has been set up in this folder yet

  * The secret goes with every request (server.from_the_app). It comes through the pipe because a program's arguments and environment can be read by others.
  * The pipe closes when the app quits, or crashes: then the hub stops too. It is never left running with nobody to stop it.
  * It listens on 127.0.0.1 only. The port stays the same if it can: the page keeps things under its address.
  * What is kept is in --home (hub_home.py), and nothing is written into the app. Everything there can be read by this person only.
  * It ends by itself when a setting asks for a new start. The app then starts it again.

Ends with 3 when a hub is already running in that folder, and with 2 when it was started wrongly.
"""
import argparse
import json
import os
import re
import shutil
import signal
import socket
import subprocess
import sys
import threading
import time

PORTS = range(4730, 4750)
WELCOME = """# Welcome

This is your first note. Hearth reads the notes in this folder and draws them as the picture on its page.

Ask Hearth to remember something, or put your own Markdown files (.md) in this folder.
"""


def fail(code, words):
    print(f"standalone: {words}", file=sys.stderr, flush=True)
    os._exit(code)                            # not sys.exit: Python breaks off with an error of its own while the thread below still reads the pipe


def first_line():
    """What the app says. Nobody types this by hand, so anything odd ends it."""
    try:
        d = json.loads(sys.stdin.buffer.readline(10_000))
    except (ValueError, OSError):
        d = None
    if not isinstance(d, dict) or not re.fullmatch(r"[A-Za-z0-9_-]{32,200}", str(d.get("key") or "")):
        fail(2, "expected one line of JSON with a key of 32 characters or more")
    return d


def stop_with_the_app():
    """The pipe from the app ends: so do we."""
    try:
        while sys.stdin.buffer.read(1024):
            pass
    except (OSError, ValueError):
        pass
    os.kill(os.getpid(), signal.SIGTERM)
    time.sleep(3)
    os._exit(0)                               # whatever kept it: nobody could stop this program any more


def only_one(home):
    """Two hubs in one folder would write over each other. The lock goes when this program ends, however it ends."""
    import fcntl
    fd = os.open(os.path.join(home, ".running"), os.O_RDWR | os.O_CREAT, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        fail(3, "a hub is already running in this folder")
    return fd


def one_at_a_time(seconds=20):
    """Two copies of Hearth that start at the same moment (Hearth and Hearth Dev after signing in) would choose the same free port, and one of them would not start.
    So choosing one and listening there is done by one hub at a time. -> what holds the place; close it once this one listens. Never waits for long."""
    import fcntl
    import tempfile
    try:
        fd = os.open(os.path.join(tempfile.gettempdir(), f"hearth-port-{os.getuid()}.lock"), os.O_RDWR | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0), 0o600)
    except OSError:
        return None
    end = time.time() + seconds
    while time.time() < end:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            break
        except OSError:
            time.sleep(0.1)
    return fd


def free_port(before=None):
    for p in ([before] if before in PORTS else []) + [p for p in PORTS if p != before]:
        with socket.socket() as s:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)      # the hub's own server asks for the same
            try:
                s.bind(("127.0.0.1", p))
                return p
            except OSError:
                continue
    fail(1, "no free port")


def first_config(name=""):
    """The server's own template without what belongs to a server: the examples of other machines, the phone line, the family."""
    import setup_model
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "deploy", "config.hub.json"), encoding="utf-8") as f:
        cfg = json.load(f)
    setup_model.the_rest(cfg, True, True)
    for k in ("_about", "telephony", "telegram", "database", "home_assistant", "google"):
        cfg.pop(k, None)
    cfg["server"] = {"host": "127.0.0.1", "port": PORTS[0]}
    name = re.sub(r"[^\w .'-]", "", str(name or "")).strip()[:40]
    cfg["people"] = [name] if name else []
    cfg["bays"] = {k: v for k, v in (cfg.get("bays") or {}).items() if k != "person"}
    for k in ("home_location", "searxng_url"):
        cfg.setdefault("web", {}).pop(k, None)
    cfg["osctl"] = {"enabled": False}          # the app has its own way to use this Mac, with macOS's permission for the app
    return cfg


def make_home(home, name):
    """-> True when there was nothing here yet"""
    config = os.path.join(home, "config.json")
    os.makedirs(os.path.join(home, "data"), exist_ok=True)
    os.makedirs(os.path.join(home, "logs"), exist_ok=True)
    notes = os.path.join(home, "notes")
    if os.path.exists(config):
        os.makedirs(notes, exist_ok=True)
        return False
    if not os.path.isdir(notes):
        os.makedirs(notes)
        with open(os.path.join(notes, "Welcome.md"), "w", encoding="utf-8") as f:
            f.write(WELCOME)
    write_whole(config, first_config(name))
    return True


KEEP = 3                                      # copies from before an update


def copy_of(what, to):
    """On a Mac's own disk a copy takes no time and no room until something changes (cp -c); elsewhere it is an ordinary one."""
    if sys.platform == "darwin" and subprocess.run(["/bin/cp", "-Rcp", what, to], capture_output=True).returncode == 0:
        return
    if os.path.isdir(what):
        shutil.rmtree(to, ignore_errors=True)
        shutil.copytree(what, to, symlinks=True)
    else:
        shutil.copy2(what, to)


KEPT = ("config.json", "notes", "data")


def keep_copy(home, called, needed=""):
    """A copy of everything in before-updates/. The last few stay, and the one that is needed right now. Without a copy nothing goes on."""
    place = os.path.join(home, "before-updates")
    os.makedirs(place, exist_ok=True)
    for f in os.listdir(place):
        if f.endswith(".part"):
            shutil.rmtree(os.path.join(place, f), ignore_errors=True)
    while os.path.exists(copy := os.path.join(place, time.strftime("%Y-%m-%d %H.%M.%S ") + called)):
        time.sleep(0.2)                       # two within one second
    try:
        os.mkdir(copy + ".part")
        for name in KEPT:
            if os.path.exists(os.path.join(home, name)):
                copy_of(os.path.join(home, name), os.path.join(copy + ".part", name))
        os.rename(copy + ".part", copy)       # a copy that is there is a whole one
    except (OSError, shutil.Error) as e:
        shutil.rmtree(copy + ".part", ignore_errors=True)
        fail(1, f"no copy could be made first, so nothing was changed ({getattr(e, 'strerror', None) or 'some files could not be copied'})")
    for old in sorted(os.listdir(place))[:-KEEP]:
        if old != needed:
            shutil.rmtree(os.path.join(place, old), ignore_errors=True)


def go_back(home, to):
    """What is kept becomes what it was in that copy. How it is now is copied first, so this can be undone the same way. The program stays the version it is."""
    place = os.path.join(home, "before-updates")
    if not isinstance(to, str) or to.endswith(".part") or to not in (os.listdir(place) if os.path.isdir(place) else []) or not os.path.isfile(os.path.join(place, to, "config.json")):
        fail(1, "that copy isn't there any more, so nothing was changed")
    keep_copy(home, "before going back", needed=to)
    half = os.path.join(home, ".going-back.part")
    shutil.rmtree(half, ignore_errors=True)
    try:
        os.mkdir(half)
        for name in KEPT:
            if os.path.exists(os.path.join(place, to, name)):
                copy_of(os.path.join(place, to, name), os.path.join(half, name))
        os.rename(half, os.path.join(home, ".going-back"))
    except (OSError, shutil.Error):
        shutil.rmtree(half, ignore_errors=True)
        fail(1, "the copy could not be read, so nothing was changed")
    print(f"standalone: going back to {to}", file=sys.stderr, flush=True)


def finish_going_back(home):
    """Puts the parts in their places. If the power goes in the middle, the next start does the rest. -> True when there was something to do"""
    ready = os.path.join(home, ".going-back")
    if not os.path.isdir(ready):
        return False
    for name in KEPT:
        new, now = os.path.join(ready, name), os.path.join(home, name)
        if os.path.exists(new):
            shutil.rmtree(now) if os.path.isdir(now) else os.path.exists(now) and os.remove(now)
            os.rename(new, now)
    shutil.rmtree(ready, ignore_errors=True)  # (Finder may have put a file of its own in it)
    return True


def after_an_update(home, version, copy=True):
    """The first start of another version: a copy of everything first, then what the new version's settings have that these don't. Nothing that is there is changed.
    The program itself was replaced by the app's updater; this folder was never part of it."""
    mark, config = os.path.join(home, "data", "version"), os.path.join(home, "config.json")
    try:
        with open(mark, encoding="utf-8") as f:
            before = re.sub(r"[^0-9A-Za-z.-]", "", f.read(40)) or "unknown"
    except OSError:
        before = "unknown"
    if before == version:
        return
    if copy:
        keep_copy(home, "from " + before)
    with open(config, encoding="utf-8") as f:
        cfg = json.load(f)
    new = []
    for k, v in first_config().items():       # as deploy/install.sh does on a server
        if k in ("people", "brains", "profiles", "brain_aliases"):
            continue                          # theirs: what was taken out stays out
        if k not in cfg:
            cfg[k] = v
            new.append(k)
        elif isinstance(v, dict) and isinstance(cfg[k], dict):
            more = [s for s in v if s not in cfg[k] and (k, s) != ("app", "name")]
            cfg[k].update({s: v[s] for s in more})
            new += [f"{k}.{s}" for s in more]
    if new:
        write_whole(config, cfg)
    with open(mark, "w", encoding="utf-8") as f:       # last: if anything stops it on the way, the next start does it again
        f.write(version)
    print(f"standalone: {before} -> {version}, settings added: {', '.join(new) or 'none'}", file=sys.stderr, flush=True)


def write_whole(path, d):
    with open(path + ".new", "w", encoding="utf-8") as f:
        json.dump(d, f, indent=2, ensure_ascii=False)
    os.replace(path + ".new", path)           # whole or not at all


def search_built_in(home):
    """The app needs no search server, but a set-up without one used to switch the web off; and Wikipedia is on here from the start (on a server it waits to be chosen).
    Each once: from then on, off is what somebody chose."""
    path = os.path.join(home, "config.json")
    with open(path, encoding="utf-8") as f:
        cfg = json.load(f)
    w = cfg.setdefault("web", {})
    if w.get("built_in") != 2:                # True: from before Wikipedia had a switch
        if w.get("built_in") is not True:
            w["enabled"] = True
        w.update(built_in=2, wikipedia=True)
        write_whole(path, cfg)


def set_up_yet(cfg):
    """Has the everyday brain been chosen? (The template's Claude is on the shelf too, without a key.)"""
    import hub_settings
    import setup_model
    return hub_settings.real(((cfg.get("brains") or {}).get(setup_model.EVERYDAY) or {}).get("base_url"))


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--home", required=True)
    home = os.path.abspath(os.path.expanduser(ap.parse_args().home))
    said = first_line()
    signal.pthread_sigmask(signal.SIG_SETMASK, [])       # the thread of the app that started this may have had signals switched off, and that is passed on
    os.umask(0o077)
    os.makedirs(home, mode=0o700, exist_ok=True)
    os.chmod(home, 0o700)
    # Before anything of ours is imported: hub_home.py looks at these once.
    os.environ.update(HEARTH_HOME=home, HEARTH_IN_APP="1", PYTHONDONTWRITEBYTECODE="1")
    sys.dont_write_bytecode = True
    if sys.platform == "darwin" and os.path.isfile("/etc/ssl/cert.pem"):
        os.environ.setdefault("SSL_CERT_FILE", "/etc/ssl/cert.pem")          # the Python in the app brings no list of its own: cloud models are asked over https
    for k in ("KG_HOST", "KG_PORT", "JARVIS_CONFIG", "INVOCATION_ID"):
        os.environ.pop(k, None)
    lock = only_one(home)                     # noqa: F841 - held until the end
    threading.Thread(target=stop_with_the_app, daemon=True, name="the app's pipe").start()
    os.chdir(home)
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "VERSION"), encoding="utf-8") as f:
        version = f.read().strip()
    if said.get("back") is not None:
        go_back(home, said["back"])
    went_back = finish_going_back(home)
    if make_home(home, said.get("name")):
        with open(os.path.join(home, "data", "version"), "w", encoding="utf-8") as f:
            f.write(version)
    else:
        after_an_update(home, version, copy=not went_back)          # going back has just made one
    search_built_in(home)
    import build
    sys.argv = ["build.py"]
    build.main()                              # the notes may have been changed while Hearth was closed
    portfile = os.path.join(home, "data", "port")
    try:
        with open(portfile, encoding="utf-8") as f:
            before = int(f.read(10))
    except (OSError, ValueError):
        before = None
    turn = one_at_a_time()
    port = free_port(before)
    with open(portfile, "w", encoding="utf-8") as f:
        f.write(str(port))
    os.environ.update(KG_HOST="127.0.0.1", KG_PORT=str(port))
    import server

    def ready(p):
        if turn is not None:
            os.close(turn)
        print("HEARTH " + json.dumps({"port": p, "version": server.VERSION, "new": not set_up_yet(server.load_config())}), flush=True)

    server.APP_KEY.update(key=said["key"], ready=ready)
    server.main()


if __name__ == "__main__":
    main()
