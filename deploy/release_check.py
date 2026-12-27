#!/usr/bin/env python3
"""Signed releases (1.26.0): the hub updates only to a commit that the release key signed. Standard library only.

Each release adds two files to the repository, under releases/:
    releases/1.26.0.txt       the release manifest:   hearth-release 1 / repo <name> / version 1.26.0 / commit <40 hex>
    releases/1.26.0.txt.sig   its SSH signature (ssh-keygen -Y sign -n hearth-release), made on the signer's own computer

The public key that may sign is in /etc/hearth/allowed_signers, which only root can write. It is copied there ONCE,
when signed updates are switched on (sudo ./deploy/install.sh --signed-updates), from deploy/release-signers in the
clone. Later changes to that file in the repository change nothing on a hub that already has its own copy, so taking
over the GitHub repository is not enough to get code onto a hub: the attacker would also need the signing key.

With that file present, an update goes to the NEWEST release whose signature checks out and whose manifest names
this repository, this version (its VERSION file says so) and a commit on the branch being followed. Nothing newer
than that commit is taken, even if the branch has it. No valid release: no update, and the reason says why.

    python3 deploy/release_check.py --clone ~/jarvis [--branch main]        prints "<commit> <version>", or an error

Used by deploy/update.sh and deploy/self_update.py.
"""
import os
import re
import subprocess
import sys
import tempfile

SIGNERS = os.environ.get("HEARTH_ALLOWED_SIGNERS") or "/etc/hearth/allowed_signers"
NAMESPACE = "hearth-release"
PRINCIPAL = "hearth-release"
VERSION_RE = re.compile(r"^\d{1,4}(?:\.\d{1,4}){1,3}$")
COMMIT_RE = re.compile(r"^[0-9a-f]{40}$")


class NoRelease(Exception):
    pass


def required():
    """Signed updates are on when root's allowed-signers file is there."""
    return os.path.isfile(SIGNERS)


def vkey(v):
    return tuple(int(x) for x in v.split("."))


def parse_manifest(text):
    lines = [ln.strip() for ln in (text or "").splitlines() if ln.strip()]
    if not lines or lines[0] != "hearth-release 1":
        raise NoRelease("not a release manifest")
    out = {}
    for ln in lines[1:]:
        k, _, v = ln.partition(" ")
        if k in out or k not in ("repo", "version", "commit"):
            raise NoRelease(f"unexpected line in the manifest: {ln[:60]!r}")
        out[k] = v.strip()
    if set(out) != {"repo", "version", "commit"} or not VERSION_RE.match(out["version"]) or not COMMIT_RE.match(out["commit"]):
        raise NoRelease("the manifest is incomplete")
    return out


def manifest_text(repo, version, commit):
    return f"hearth-release 1\nrepo {repo}\nversion {version}\ncommit {commit}\n"


def verify_signature(manifest, signature, signers=None):
    """True when signature is a valid hearth-release signature of manifest by a key in the allowed-signers file."""
    with tempfile.TemporaryDirectory(prefix="hearth-release-") as d:
        sig = os.path.join(d, "m.sig")
        with open(sig, "w", encoding="utf-8") as f:
            f.write(signature)
        r = subprocess.run(["ssh-keygen", "-Y", "verify", "-f", signers or SIGNERS, "-I", PRINCIPAL, "-n", NAMESPACE, "-s", sig],
                           input=manifest.encode("utf-8"), capture_output=True, timeout=30)
        return r.returncode == 0


def repo_name(git):
    url = git("remote", "get-url", "origin").strip().rstrip("/")
    name = url.rsplit("/", 1)[-1].rsplit(":", 1)[-1]
    return (name[:-4] if name.endswith(".git") else name).lower()


def newest_signed(git, branch="main", signers=None):
    """(commit, version) of the newest valid signed release on origin/<branch>. git(*args) -> stdout (raises on error)."""
    ref = f"origin/{branch}"
    repo = repo_name(git)
    try:
        names = git("ls-tree", "--name-only", f"{ref}:releases").split()
    except Exception:  # noqa: BLE001
        raise NoRelease("the repository has no signed releases yet (no releases/ folder)")
    versions = sorted({n[:-4] for n in names if n.endswith(".txt") and VERSION_RE.match(n[:-4])}, key=vkey, reverse=True)
    if not versions:
        raise NoRelease("the repository has no signed releases yet")
    reasons = []
    for v in versions:
        try:
            text = git("show", f"{ref}:releases/{v}.txt")
            sig = git("show", f"{ref}:releases/{v}.txt.sig")
        except Exception:  # noqa: BLE001
            reasons.append(f"{v}: no signature")
            continue
        try:
            m = parse_manifest(text)
        except NoRelease as e:
            reasons.append(f"{v}: {e}")
            continue
        if m["version"] != v or m["repo"].lower() != repo:
            reasons.append(f"{v}: the manifest is for {m['repo']} {m['version']}, not {repo} {v}")
            continue
        if not verify_signature(text if text.endswith("\n") else text + "\n", sig + "\n", signers):
            reasons.append(f"{v}: the signature does not check out")
            continue
        try:
            git("merge-base", "--is-ancestor", m["commit"], ref)
        except Exception:  # noqa: BLE001
            reasons.append(f"{v}: its commit is not on {branch}")
            continue
        try:
            at = git("show", f"{m['commit']}:VERSION").strip()
        except Exception:  # noqa: BLE001
            at = ""
        if at != v:
            reasons.append(f"{v}: the signed commit says it is {at or 'no version'}")
            continue
        return m["commit"], v
    raise NoRelease("no valid signed release: " + "; ".join(reasons[:4]))


def only_releases_since(git, commit, head="HEAD"):
    """True when every commit from `commit` to `head` only adds or changes files under releases/ (the signatures that
    follow a signed commit): such a clone is ON the signed release, not past it."""
    try:
        git("merge-base", "--is-ancestor", commit, head)
    except Exception:  # noqa: BLE001
        return False
    names = [n for n in git("diff", "--name-only", commit, head).split() if n]
    return all(n.startswith("releases/") for n in names)


def _cli():
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--clone", default=".")
    ap.add_argument("--branch", default="main")
    a = ap.parse_args()

    def git(*args):
        r = subprocess.run(["git", "-C", a.clone, *args], capture_output=True, text=True, timeout=120)
        if r.returncode != 0:
            raise RuntimeError(r.stderr.strip())
        return r.stdout
    try:
        commit, version = newest_signed(git, a.branch)
    except NoRelease as e:
        print(f"no update: {e}", file=sys.stderr)
        return 3
    print(commit, version)
    return 0


if __name__ == "__main__":
    sys.exit(_cli())
