## Backing up the whole hub, and putting it back (1.27.0)

```
cd ~/hearth
sudo ./deploy/setup.sh backup                              one backup now
# (the nightly one can also be switched on and off on the Settings page, 2.1.0)
sudo ./deploy/setup.sh backup --nightly on                 one every night at about 3:20; the last 14 are kept
sudo ./deploy/setup.sh backup --dir /mnt/nas/hearth        where they go from now on (a mounted share)
sudo ./deploy/setup.sh backup --list
sudo ./deploy/setup.sh backup --check FILE                 opens one and says what is inside; changes nothing
sudo ./deploy/setup.sh backup --restore FILE               puts the hub back as it was then (asks first)
```

**What is in one**: each person's settings, notes and data (conversations, reminders, sign-ins to Google and the like),
who is in the family, password hashes, limits, phone codes, the family's brains and shared notes. **Not in it**: the
program (that is this git clone), logs, voice caches, downloaded models, and notes kept in a folder outside Hearth's own
(the backup says so when there are any).

**A backup holds every key the hub has.** It is readable by root only. Keep copies somewhere just as private. Until you give
it another folder with `--dir`, backups stay on the hub itself (`/var/backups/hearth`), which does not help when the hub's
disk fails.

**Putting one back.** Everyone's Hearth stops for a minute or two. A backup of how things are now is made first
(`...-before-restore.tar.gz`, never cleaned up by itself), and each person's present files stay beside the restored ones in
`before-restore-<time>`: delete those when you are happy. Passwords go back to the ones from then. Phones and browsers signed
out since stay signed out. Someone who joined the family after the backup is switched off; adding them again brings them back.

**On a new machine**: install Hearth first (`./deploy/install.sh`), then restore. Their phones stay signed in if the new hub
has the same address. Update the new hub to at least the version the backup is from.

**How it is done safely.** Root never opens a file in a folder a Hearth can write: each person's folder is packed and unpacked by
that person's own Linux user, the family's tables by the sign-in's user. With a shared Postgres, a restored copy pushes what was
restored, unless another copy of Hearth has taken over since; then the changes are set aside, as `H.md` describes.

This is separate from the nightly copy of the shared Postgres (`backup_db.py`), which goes on as before.
