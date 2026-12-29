## Update yourself (1.7.0)

> **Installed before 2.3.0?** Your hub keeps the names it has: where this page says `hearth-hub`, `/opt/hearth-...`, `/etc/hearth-...` or a service
> called `hearth-...`, yours is `jarvis`, `/opt/jarvis-...` and so on. `/var/lib/hearth-changes` is `/var/lib/jarvis-family` there. An update never renames anything.

"Hearth, is there an update?" · "Hearth, update yourself" · "Hearth, how did the update go?" · "Hearth, go back to the
version before."

Off until you switch it on. It needs the git clone and its read-only deploy key from `deploy/INSTALL-LINUX.md`,
"Upgrades straight from GitHub" (the same clone `./deploy/update.sh` uses), and that key must have no passphrase:
nobody is there to type one.

```
cd ~/hearth && sudo ./deploy/install.sh --self-update        # on
sudo ./deploy/install.sh --no-self-update                    # off again
sudo python3 deploy/setup_update.py --show                   # what is set, what happened last, is it listening
```

### What you can say

| Say | What happens |
|---|---|
| is there an update? · what version are you on? · what's new? | The server looks at GitHub (a `git fetch`; nothing is installed). Hearth says the version here, the newest, and what is new in it. |
| update yourself | Hearth asks "shall I?" every time. After your yes the server pulls and installs, Hearth restarts, and a few minutes later it tells you how it went. |
| how did the update go? · did the update work? · was it rolled back? | (1.9.0) Whether the last update completed, with no errors or with what is failing; or that the old version was put back, and why; or that one is still running. With the versions, when it finished, and preflight's count. The same answer for any grown-up, whenever asked. |
| go back to the version before | Asks first. One step back: the version from before the last update is installed again. The newer one stays on offer. |

Who: grown-ups only. A child's Hearth is not offered any of it. It works from the page, the Hearth app and by text,
from wherever that person can already reach their Hearth (so from outside the house too, through the same outside door).

How you hear the result: in the Hearth app if you have it (a notification, and it joins the conversation), otherwise
through the Home Assistant app, and in any case with the first thing you ask Hearth afterwards.

### What the server does, and when it puts the old version back

1. `git fetch`, then fast-forward the clone. As the clone's owner (you), with your deploy key, never as root.
2. The clone's `deploy/install.sh`, with no terminal. Steps that ask questions are skipped, as always.
3. Wait for Hearth to answer again, and read the preflight the installer ran.

It goes back by itself, to the commit the clone was on, and installs that again, when:

- the installer stops with an error, or
- Hearth does not answer within 90 seconds of the installer finishing, or
- preflight has a failure **it did not have before the update**. A failure that was already there (a model server
  is off, say) is not the new version's fault: the update stays and Hearth tells you what is failing.

If going back fails too, Hearth (if it is up) says so, and it needs you: `cd ~/hearth && ./deploy/update.sh`.

It does not update when the clone has local changes, is on another branch, or has commits GitHub does not have. Hearth
says which.

### Why it is built this way

Hearth runs as its own user, which cannot become root (`NoNewPrivileges`), cannot see your home folder (`ProtectHome`)
and has no key for the repo. It is not given any of those. It can only **ask**:

- A request is an empty file in that person's own Hearth folder: `update/check`, `update/update` or `update/rollback`.
- A systemd path unit that only root can change watches for those three names, in grown-ups' folders only, and starts
  one fixed command as root: `/usr/local/sbin/hearth-self-update`.
- The request is the file's **name**. Its contents are never read. Nothing Hearth writes is used as a command, a path
  or an argument: the clone, its owner and the branch are in `/etc/hearth-update.conf`, which only root writes.
- The result is written to `/var/lib/hearth-update/status.json`, where only root writes and everyone reads. The updater
  writes nothing inside a Hearth folder; what it reads there (the version, the last preflight) it reads as a few bytes
  of a plain file, never through a link, and only compares.

So the most a misbehaving Hearth can do is ask for an update that you would have got anyway, or for one step back.
What gets installed is whatever is on `main` in your GitHub repo: **merging to main is the gate**. That is the same
as `./deploy/update.sh`, with the "yes" spoken instead of typed.

### Files

| | |
|---|---|
| `/etc/hearth-update.conf` | the clone, its owner, the branch, the folders that may ask |
| `/usr/local/sbin/hearth-self-update` | a copy of `deploy/self_update.py`; every install from the clone refreshes it |
| `/etc/systemd/system/hearth-update.path`, `.service` | the watcher and the one command |
| `/var/lib/hearth-update/status.json` | the last request of any kind (a later "is there an update?" replaces it) |
| `/var/lib/hearth-update/history.json` | the last ten updates and roll-backs that finished: what "how did the update go?" reads |
| `/var/lib/hearth-update/last.log` | the installer's own output, for the last few runs |
| `/var/lib/hearth-update/previous.json` | the commit to go back to |
| `<a Hearth folder>/update/` | that person's requests (empty except for a moment) |
| `<a Hearth folder>/logs/preflight-last.json` | the last preflight's counts and failing titles |

A new grown-up in the family is picked up by the next install from the clone (it rewrites the list of folders).

### If something is off

| You see | Do |
|---|---|
| "Updating by voice isn't switched on" | `cd ~/hearth && sudo ./deploy/install.sh --self-update` |
| "the updater on the server did not answer" | `sudo systemctl status hearth-update.path` (should be active), then `journalctl -u hearth-update.service -n 30` |
| "I could not look: git fetch …" | The deploy key: as yourself, `cd ~/hearth && git fetch`. It must work with no passphrase and no question. |
| "the clone on the server has local changes" | `cd ~/hearth && git status`; put them aside (`git stash`) or commit them elsewhere |
| It went back and you want to know why | Hearth said the reason; the installer's output is in `/var/lib/hearth-update/last.log` |
| preflight: "on for the server, but this Hearth has no request folder" | run the installer once more from the clone |

A release that needs a step with questions (`--app`, `--outside`, `--keys`) still needs you at the keyboard for that
step; the update itself installs, and the changelog entry says what is left to do.


### Signed updates (1.26.0)

Without them, an update takes whatever is on the branch on GitHub, and the installer runs it as root. So anyone who can
push to the repository can get code onto the hub. With signed updates on, the hub installs only a release whose
manifest (`releases/<version>.txt`: repo, version, exact commit) carries a valid signature from the release key, and
it stops at that commit even if the branch has newer ones.

- **The key** lives only on the signer's computer: `deploy/sign-release.sh --new-key` makes `~/.ssh/hearth_release`
  (with a passphrase) and prints the public line for `deploy/release-signers`.
- **On the hub, once:** `sudo ./deploy/install.sh --signed-updates`. It copies `deploy/release-signers` into
  `/etc/hearth/allowed_signers` (root-owned). After that the repository's copy is never read again, so changing it on
  GitHub changes nothing here. `--signed-updates --replace-signers` takes the repository's list again, on purpose.
- **Each release:** `python3 deploy/make_release.py` writes the manifest for the merged commit. The signer runs
  `deploy/sign-release.sh <folder>` on their own computer, and the manifest and its `.sig` are committed under
  `releases/`. "Hearth, update yourself" and `./deploy/update.sh` then move to that commit, and no further.
- **Checked by:** `deploy/release_check.py`, which uses `ssh-keygen -Y verify` (namespace `hearth-release`). Root's copy
  is `/usr/local/sbin/hearth_release_check.py`, so the updater never runs checking code out of the clone.
- No valid release, a forged or edited manifest, a signature meant for another repository, or a commit whose
  VERSION disagrees: no update, and Hearth says why.
