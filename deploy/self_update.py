#!/usr/bin/env python3
"""The root side of "Jarvis, update yourself" (1.7.0). Standard library only.

Jarvis runs as an unprivileged user that cannot become root (NoNewPrivileges), cannot see the git clone (ProtectHome) and has
no key for the repo. So it does not update itself: it ASKS, by creating an empty file in its own folder, and systemd starts
this script as root:

    <a grown-up's Jarvis folder>/update/check       is there a newer version? (git fetch, nothing installed)
    <a grown-up's Jarvis folder>/update/update      pull the newest code into the clone and run the installer
    <a grown-up's Jarvis folder>/update/rollback    go back to the version before the last update and install that

The request is the file's NAME. Its contents are never read, and nothing Jarvis writes is used as a command, a path or an
argument here: what runs is fixed by /etc/jarvis-update.conf, which only root can write (deploy/setup_update.py makes it).
Only grown-ups' folders are watched, so a child's Jarvis has nobody listening.

What this does for "update", in order:
  1. git fetch + fast-forward the clone, as the clone's owner, with that person's read-only deploy key (never as root)
  2. run the clone's deploy/install.sh (the same installer `./deploy/update.sh` runs), with no terminal: steps that ask
     questions are skipped, as the installer already does
  3. wait for Jarvis to answer again, and read the preflight the installer ran
  4. GO BACK by itself (the clone reset to the commit it was on, the installer run again) when the installer stopped with
     an error, when Jarvis does not come back, or when preflight has a failure it did not have before the update
The result goes to <state>/status.json (root-owned, readable by everyone): Jarvis reads it and tells the person who asked.
status.json is the LAST request of any kind, so a later "is there an update?" replaces it; the last few finished updates
and roll-backs are also kept in <state>/history.json (1.9.0), which is what "how did the update go?" is answered from.

Installed as /usr/local/sbin/jarvis-self-update by deploy/setup_update.py; started by jarvis-update.path -> jarvis-update.service.
"""
import fcntl
import json
import os
import pwd
import re
import subprocess
import sys
import time
import http.client
import urllib.parse

def _base():
    """"hearth" or, on a hub installed before 2.3.0, "jarvis": the same as hub_names.py, which this script can't import where root keeps it."""
    try:
        with open(os.environ.get("HEARTH_NAMES") or "/etc/hearth/names", encoding="utf-8") as f:
            return "hearth" if f.read(40).strip() == "hearth" else "jarvis"
    except (OSError, ValueError):
        return "jarvis"


BASE = _base()
CONF = f"/etc/{BASE}-update.conf"
KINDS = ("rollback", "update", "check")        # when several are waiting, in this order; all are taken
HISTORY_KEEP = 10
VERSION_RE = re.compile(r"^\d{1,4}(?:\.\d{1,4}){1,3}$")
NOTES_MAX = 6000


def load_conf(path):
    with open(path, encoding="utf-8") as f:
        c = json.load(f)
    for k in ("clone", "owner", "prefix", "state", "watch"):
        if not c.get(k):
            raise SystemExit(f"{path}: {k} is missing")
    c.setdefault("branch", "main")
    c.setdefault("health", ["http://127.0.0.1:4700/frontdoor/health", "http://127.0.0.1:4700/"])
    c.setdefault("wait", 90)                     # seconds for Jarvis to answer after the installer
    c.setdefault("installer_timeout", 3600)
    return c


class Updater:
    def __init__(self, conf):
        self.c = conf
        self.state = conf["state"]
        self.status = {}

    # ------------------------------------------------------------ small tools
    def write(self, **kw):
        """<state>/status.json, written whole and swapped in, 0644. Never written inside a folder Jarvis owns."""
        self.status.update(kw, at=round(time.time(), 1))
        tmp = os.path.join(self.state, "status.json.tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self.status, f, indent=1)
        os.chmod(tmp, 0o644)
        os.replace(tmp, os.path.join(self.state, "status.json"))

    def remember(self):
        """<state>/history.json: this update or roll-back, once it has ended (newest first, the last few). Not a "check",
        and not an update that found nothing to do."""
        s = self.status
        if s.get("kind") not in ("update", "rollback") or s.get("result") not in ("updated", "rolled_back", "failed"):
            return
        fp = os.path.join(self.state, "history.json")
        try:
            with open(fp, encoding="utf-8") as f:
                old = json.load(f)
            old = [x for x in old if isinstance(x, dict)] if isinstance(old, list) else []
        except (OSError, ValueError):
            old = []
        entry = {k: v for k, v in s.items() if k not in ("notes", "head", "remote", "blocked", "available", "clone", "installed")}
        with open(fp + ".tmp", "w", encoding="utf-8") as f:
            json.dump([entry] + [x for x in old if x.get("id") != entry.get("id")][:HISTORY_KEEP - 1], f, indent=1)
        os.chmod(fp + ".tmp", 0o644)
        os.replace(fp + ".tmp", fp)

    def log(self, line):
        with open(os.path.join(self.state, "last.log"), "a", encoding="utf-8") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + line.rstrip() + "\n")

    def git(self, *args, timeout=120, check=True):
        """git in the clone AS ITS OWNER (their key, their config), never as root. No prompts: a key that needs a
        passphrase fails at once instead of waiting for someone who is not there."""
        cmd = ["git", "-C", self.c["clone"], *args]
        env = {"PATH": "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin", "LANG": "C.UTF-8", "GIT_TERMINAL_PROMPT": "0",
               "SSH_ASKPASS": "/bin/false", "GIT_ASKPASS": "/bin/false"}
        if os.geteuid() == 0:
            u = pwd.getpwnam(self.c["owner"])
            env.update(HOME=u.pw_dir, USER=u.pw_name, LOGNAME=u.pw_name)
            if u.pw_uid != 0:                     # (a clone that is root's own is pulled as root)
                cmd = ["runuser", "-u", u.pw_name, "--"] + cmd
        else:                                     # (the self-test runs this without root, as the clone's owner)
            env["HOME"] = os.environ.get("HOME", "/")
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, env=env, stdin=subprocess.DEVNULL)
        if check and r.returncode != 0:
            raise Problem("git " + " ".join(args[:2]) + ": " + (r.stderr or r.stdout).strip()[-300:])
        return r.stdout.strip()

    def version_of(self, text):
        v = str(text or "").strip().split("\n")[0].strip()
        return v if VERSION_RE.match(v) else "?"

    def installed(self):
        """The version in Jarvis's own folder. The folder is Jarvis's, so: a plain file, a few bytes, digits and dots."""
        return self.version_of(read_small(os.path.join(self.c["prefix"], "VERSION"), 64))

    def clone_version(self):
        return self.version_of(read_small(os.path.join(self.c["clone"], "VERSION"), 64))

    def take_requests(self):
        """Which request is waiting, and whose. Every request file is removed first (the path unit starts this script
        for as long as one exists), whatever it is: a file, a link, a folder."""
        found = []
        for home in self.c["watch"]:
            for kind in KINDS:
                p = os.path.join(home, "update", kind)
                if os.path.lexists(p):
                    if not remove_request(os.path.join(home, "update"), kind, self.log):
                        continue
                    found.append((KINDS.index(kind), kind, home))
        if not found:
            return None, None
        found.sort()
        return found[0][1], found[0][2]

    # ------------------------------------------------------------ what is out there
    def look(self):
        """git fetch, then what the clone, the remote and the installed copy each are."""
        b = self.c["branch"]
        dirty = self.git("status", "--porcelain", "--untracked-files=no")
        on = self.git("rev-parse", "--abbrev-ref", "HEAD")
        self.git("fetch", "--quiet", "origin", b, timeout=180)
        head = self.git("rev-parse", "HEAD")
        remote = self.git("rev-parse", f"origin/{b}")
        # 1.26.0: with signed updates on (/etc/hearth/allowed_signers), the target is the newest SIGNED release, never
        # simply the branch: whoever can push to GitHub still can't get code here without the release key.
        target, signed, unsigned_why = f"origin/{b}", None, None
        RC = release_checker(self.c.get("allowed_signers") or "/etc/hearth/allowed_signers")
        if RC is False:
            unsigned_why = "signed updates are on, but the release checker is missing: run sudo ./deploy/install.sh once"
        elif RC is not None and RC.required():
            try:
                target, signed = RC.newest_signed(self.git, b)
                signed = {"commit": target, "version": signed}
            except RC.NoRelease as e:
                unsigned_why = str(e)
        if unsigned_why:
            target = "HEAD"
        behind = int(self.git("rev-list", "--count", f"HEAD..{target}") or 0)
        ahead = int(self.git("rev-list", "--count", f"{target}..HEAD") or 0) if not unsigned_why else 0
        if ahead and signed and RC.only_releases_since(self.git, target):
            ahead = 0                              # only the release's own signature files came after it: on it, not past it
        newest = self.version_of(self.git("show", f"{target}:VERSION", check=False))
        inst = self.installed()
        notes = ""
        if behind or newest != inst:
            notes = notes_since(self.git("show", f"{target}:CHANGELOG.md", check=False), inst)
        why_not = None
        if unsigned_why:
            why_not = "no signed release to update to (" + unsigned_why + ")"
        elif dirty:
            why_not = "the clone on the server has local changes (git status); it is not pulled over them"
        elif on != b:
            why_not = f"the clone on the server is on {on}, not {b}"
        elif ahead:
            why_not = f"the clone on the server has {ahead} commit(s) GitHub does not have"
        return {"installed": inst, "clone": self.clone_version(), "newest": newest, "behind": behind, "head": head, "remote": remote,
                "available": bool(behind) or (newest != "?" and newest != inst), "notes": notes, "blocked": why_not,
                "target": target if target != "HEAD" else head, "signed": signed}

    # ------------------------------------------------------------ the three requests
    def check(self, asker):
        info = self.look()
        self.write(kind="check", result="checked", asker=asker, **info)

    def update(self, asker):
        self.write(kind="update", result=None, stage="looking", asker=asker, started=round(time.time(), 1))
        info = self.look()
        if info["blocked"]:
            return self.write(result="failed", stage=None, error=info["blocked"], **info)
        if not info["available"]:
            return self.write(result="current", stage=None, **info)
        before = {"commit": info["head"], "version": info["installed"], "at": round(time.time(), 1)}
        base = preflight_of(self.c["prefix"])
        moved = bool(info["behind"])               # False: the clone was already pulled by hand and only the install is missing
        if moved:
            self.git("merge", "--ff-only", "--quiet", info["target"])      # the signed release's commit, or the branch
            with open(os.path.join(self.state, "previous.json"), "w", encoding="utf-8") as f:
                json.dump(before, f)
        to = self.clone_version()
        self.write(stage="installing", was=before["version"], to=to, notes=info["notes"], **{k: info[k] for k in ("behind", "newest")})
        t0 = time.time()
        why = self.install_and_judge(base, t0)
        if why is None:
            pf = preflight_of(self.c["prefix"], newer_than=t0) or {}
            return self.write(result="updated", stage=None, now=self.installed(), preflight=pf_summary(pf), took=round(time.time() - t0),
                              failing_before=(base or {}).get("failed") or [])
        if not moved:                              # nothing was pulled, so there is no commit to go back to
            return self.write(result="failed", stage=None, error=why + ". The clone was already on this version, so there was nothing to go back to.")
        self.log("going back: " + why)
        self.go_back(before, why, tried=to)

    def rollback(self, asker):
        self.write(kind="rollback", result=None, stage="looking", asker=asker, started=round(time.time(), 1))
        try:
            with open(os.path.join(self.state, "previous.json"), encoding="utf-8") as f:
                prev = json.load(f)
        except (OSError, ValueError):
            return self.write(result="failed", stage=None, error="there is no earlier version on record: nothing has been updated by voice yet")
        if not re.fullmatch(r"[0-9a-f]{40}", str(prev.get("commit") or "")):
            return self.write(result="failed", stage=None, error="the record of the earlier version is unreadable")
        if self.git("status", "--porcelain", "--untracked-files=no"):
            return self.write(result="failed", stage=None, error="the clone on the server has local changes (git status); it is left alone")
        if self.git("rev-parse", "HEAD") == prev["commit"] and self.installed() == prev.get("version"):
            return self.write(result="current", stage=None, now=self.installed(), error=None, note="already on the earlier version")
        self.go_back(prev, "you asked", tried=self.installed(), asked=True)

    def go_back(self, before, why, tried, asked=False):
        self.write(stage="going back", reason=why, tried=tried)
        try:
            self.git("reset", "--hard", "--quiet", before["commit"])
            t0 = time.time()
            bad = self.install_and_judge(None, t0)
        except Problem as e:
            bad = str(e)
        if bad:
            return self.write(result="failed", stage=None, error=f"going back to {before.get('version')} did not work either ({bad}). "
                              "This needs someone at the server: cd " + self.c["clone"] + " && ./deploy/update.sh", reason=why, tried=tried)
        try:
            os.unlink(os.path.join(self.state, "previous.json"))      # one step back only: there is no record further back
        except OSError:
            pass
        pf = preflight_of(self.c["prefix"], newer_than=t0) or {}
        self.write(result="rolled_back", stage=None, now=self.installed(), reason=why, tried=tried, asked=asked, preflight=pf_summary(pf))

    def install_and_judge(self, base, t0):
        """Run the clone's installer. -> None when Jarvis is back and no worse than before, else why not (one line)."""
        script = os.path.join(self.c["clone"], "deploy", "install.sh")
        self.log(f"== {script} (clone at {self.git('rev-parse', '--short', 'HEAD')}, version {self.clone_version()})")
        env = {"PATH": "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin", "LANG": "C.UTF-8", "HOME": "/root",
               "JARVIS_SELF_UPDATE": "1"}
        if self.c.get("install_prefix_env"):                      # (the self-test installs into a scratch folder, without systemd)
            env.update(self.c["install_prefix_env"])
        try:
            with open(os.path.join(self.state, "last.log"), "a", encoding="utf-8") as out:
                r = subprocess.run([script] + list(self.c.get("installer_args") or []), stdin=subprocess.DEVNULL, stdout=out,
                                   stderr=subprocess.STDOUT, env=env, cwd=self.c["clone"], timeout=self.c["installer_timeout"])
        except subprocess.TimeoutExpired:
            return "the installer did not finish in an hour"
        except OSError as e:
            return f"the installer could not be started ({e})"
        if r.returncode != 0:
            return f"the installer stopped with an error (code {r.returncode}); the last lines are in {self.state}/last.log"
        if not self.healthy():
            return "Jarvis did not answer after the installer finished"
        if base is not None:
            now = preflight_of(self.c["prefix"], newer_than=t0)
            if now is not None:
                new = sorted(set(now.get("failed") or []) - set(base.get("failed") or []))
                if new:
                    return "preflight has failures it did not have before: " + "; ".join(new)[:400]
        return None

    def healthy(self):
        end = time.time() + float(self.c["wait"])
        urls = self.c["health"]
        if not urls:
            return True
        while time.time() < end:
            for u in urls:
                if answers(u):
                    return True
            time.sleep(2)
        return False


class Problem(Exception):
    pass


def answers(url):
    """Is Jarvis answering at this address ON THIS MACHINE? Anything but plain http to loopback is not asked at all."""
    u = urllib.parse.urlsplit(url)
    if u.scheme != "http" or u.hostname not in ("127.0.0.1", "localhost", "::1"):
        return False
    conn = None
    try:
        conn = http.client.HTTPConnection(u.hostname, u.port or 80, timeout=3)
        conn.request("GET", u.path or "/")
        return conn.getresponse().status < 500
    except Exception:  # noqa: BLE001
        return False
    finally:
        if conn is not None:
            conn.close()


def read_small(path, limit):
    """A few bytes of a plain file in a folder root does not own: never through a link, never a device or a pipe."""
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except OSError:
        return ""
    try:
        import stat
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            return ""
        return os.read(fd, limit).decode("utf-8", "replace")
    finally:
        os.close(fd)


def remove_request(folder, kind, log):
    """One waiting request, removed. The folder is Jarvis's, so it is opened itself and never through a link: with a link
    there instead, root would have deleted something of that name somewhere else (2.0.3). -> was it a real request?"""
    if os.path.islink(folder):
        try:
            os.unlink(folder)
        except OSError as e:
            log(f"could not remove the link {folder}: {e}")
        log(f"{folder} was a link: removed, nothing done")
        return False
    try:
        d = os.open(folder, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    except OSError:
        return False
    try:
        import stat
        if stat.S_ISDIR(os.stat(kind, dir_fd=d, follow_symlinks=False).st_mode):
            try:
                os.rmdir(kind, dir_fd=d)
            except OSError:                                  # something in it: out of the way instead, nothing deleted
                os.rename(kind, f"{kind}.bad-{int(time.time() * 1000)}", src_dir_fd=d, dst_dir_fd=d)
        else:
            os.unlink(kind, dir_fd=d)
        return True
    except OSError as e:
        log(f"could not remove {os.path.join(folder, kind)}: {e}")
        return True
    finally:
        os.close(d)


def release_checker(signers="/etc/hearth/allowed_signers"):
    """hearth_release_check (deploy/release_check.py, put beside this script by setup_update.py): the module; None when
    signed updates were never set up here; False when they are on (allowed_signers exists) but the checker is missing."""
    try:
        import hearth_release_check as rc
        rc.SIGNERS = signers                       # from /etc/jarvis-update.conf (a self-test's own list, in its sandbox)
        return rc
    except ImportError:
        return False if os.path.isfile(signers) else None


def preflight_of(prefix, newer_than=None):
    """The last preflight Jarvis's own check wrote (logs/preflight-last.json): {"pass", "fail", "warn", "failed": [titles], "at"}.
    Jarvis's file, so it is only ever compared and counted here. None when there is none (or none since newer_than)."""
    raw = read_small(os.path.join(prefix, "logs", "preflight-last.json"), 200_000)
    try:
        d = json.loads(raw)
        if not isinstance(d, dict) or (newer_than is not None and float(d.get("at") or 0) < newer_than):
            return None
        d["failed"] = [str(x)[:160] for x in (d.get("failed") or []) if isinstance(x, str)][:60]
        return d
    except (ValueError, TypeError):
        return None


def pf_summary(pf):
    if not pf:
        return None
    n = lambda k: int(pf.get(k) or 0) if str(pf.get(k) or 0).isdigit() else 0   # noqa: E731
    warned = [str(x)[:160] for x in (pf.get("warned") or []) if isinstance(x, str)][:20]
    return {"pass": n("pass"), "fail": n("fail"), "warn": n("warn"), "failed": pf.get("failed") or [], "warned": warned}


def vkey(v):
    return tuple(int(x) for x in v.split(".")) if VERSION_RE.match(v or "") else ()


def notes_since(changelog, installed):
    """The changelog entries newer than the installed version (newest first), as written."""
    out, keep = [], False
    for line in str(changelog or "").split("\n"):
        m = re.match(r"^## (\d+(?:\.\d+)+)\b", line)
        if m:
            keep = not vkey(installed) or vkey(m.group(1)) > vkey(installed)
            if not keep and out:
                break
        if keep and line.strip() != "---":
            out.append(line)
    text = "\n".join(out).strip()
    return text[:NOTES_MAX] + ("\n…" if len(text) > NOTES_MAX else "")


def main():
    conf_path = CONF
    if len(sys.argv) == 3 and sys.argv[1] == "--conf":       # (the unit's command line is fixed; this is for the self-test)
        conf_path = sys.argv[2]
    conf = load_conf(conf_path)
    os.makedirs(conf["state"], mode=0o755, exist_ok=True)
    lock = open(os.path.join(conf["state"], "lock"), "w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        return 0                                             # one at a time: the run in progress takes whatever is waiting next
    up = Updater(conf)
    try:                                                     # the log holds the last few runs, not every run ever
        lp = os.path.join(conf["state"], "last.log")
        if os.path.getsize(lp) > 2_000_000:
            os.replace(lp, lp + ".1")
    except OSError:
        pass
    for _ in range(4):                                       # a request made while one was running is taken straight after
        kind, home = up.take_requests()
        if not kind:
            break
        up.status = {"id": f"{int(time.time() * 1000):x}"}
        asker = os.path.basename(home.rstrip("/"))
        up.log(f"---- {kind} asked for by {asker}")
        try:
            getattr(up, kind)(asker)
        except Problem as e:
            up.write(kind=kind, result="failed", stage=None, error=str(e))
        except subprocess.TimeoutExpired as e:
            up.write(kind=kind, result="failed", stage=None, error=f"{e.cmd[0] if isinstance(e.cmd, list) else 'a step'} took too long")
        except Exception as e:  # noqa: BLE001
            up.write(kind=kind, result="failed", stage=None, error=f"{e.__class__.__name__}: {str(e)[:200]}")
        try:
            up.remember()
        except OSError as e:
            up.log(f"history.json was not written: {e}")
        up.log(f"---- {kind}: {up.status.get('result')}" + (f" ({up.status.get('error') or up.status.get('reason')})" if up.status.get("error") or up.status.get("reason") else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
