#!/usr/bin/env python3
"""WHERE THINGS ARE: the program's own files, and what belongs to the people who use it.

On a server both are the same folder, as they always were: nothing changes there. Inside Hearth for Mac the program is part of the signed app, where
nothing may ever be written, so everything that is kept (config.json, data, notes, logs) is in a folder of its own, given in HEARTH_HOME.

    CODE        the program: read only
    HOME        what is kept. The same as CODE; only inside Hearth for Mac HEARTH_HOME says otherwise
    IN_APP      this hub is run by Hearth for Mac (standalone.py)
    kept(...)   a path in HOME

Standard library only, and it imports nothing of ours: languard.py needs it before anything else is there.
"""
import os

CODE = os.path.dirname(os.path.abspath(__file__))
IN_APP = os.environ.get("HEARTH_IN_APP") == "1"
HOME = os.path.abspath(os.path.expanduser(IN_APP and os.environ.get("HEARTH_HOME") or CODE))      # only the app may say so: on a server it is always this folder


def kept(*parts):
    return os.path.join(HOME, *parts)


def graph():
    """The notes as the page draws them. Beside the page on a server; kept with the notes where the page can't be written to."""
    return os.path.join(CODE, "viewer", "graph-data.js") if HOME == CODE else kept("graph-data.js")


def walled_off(e, url):
    """A Mac doesn't let an app reach other machines at home until somebody has allowed it (System Settings, Local Network), and says "no route to host" as if they were
    switched off. -> the words for that, or "" when it is something else."""
    import errno
    import sys
    from urllib.parse import urlsplit
    e = getattr(e, "reason", None) if isinstance(getattr(e, "reason", None), OSError) else e
    host = urlsplit(str(url)).hostname or ""
    if not IN_APP or sys.platform != "darwin" or getattr(e, "errno", None) != errno.EHOSTUNREACH or host in ("127.0.0.1", "localhost", "::1"):
        return ""
    return (f"this Mac doesn't let Hearth reach {host}. Open System Settings, Privacy & Security, Local Network, and switch Hearth on "
            "(off and on again if it is on already). If it stays like this, check that the other machine is on")
