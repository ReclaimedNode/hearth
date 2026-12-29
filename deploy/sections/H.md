## Shared database (one memory, any machine)
Hearth's memory (people, open loops, reminders, sweeps, sign-ins, paired computers, and the notes) lives in the
PostgreSQL database, so any copy of Hearth can pick up where another left off.

**How it works.** Exactly one copy is *active*. It works from its own folders as always and copies every change to the
database within a few seconds (sign-ins are encrypted first). Any other copy is a *relay*: it shows the page and passes
everything to the active one. When the active copy stops, it saves its last changes and hands over; if it crashes, the
next copy takes over within about a minute and loses at most the last few seconds.

**Set up (once, on the hub):**
1. A PostgreSQL that both computers can reach: on a NAS, on another machine, or on the hub itself. It needs a database and a login of its own for Hearth (examples here: `hearth`).
2. `sudo ./deploy/install.sh --keys`: type the database password (the one of that login). The encryption key for
   sign-ins is made for you and never shown; keep a copy of `config.json` safe, because without that key the encrypted
   sign-ins in the database can't be read (you would just sign in again).
3. Copy the hub's memory in: `cd /opt/knowledge-galaxy && sudo -u hearth-hub python3 migrate_db.py` (add `--dry-run` first to see
   what it will copy). It checks every file afterwards.
4. `sudo systemctl restart knowledge-galaxy`. Preflight shows "Shared database reachable", "Active copy: hub", and the backup.

**Backups.** The active copy makes one every night at 3:00 into `data-backups/` (14 days kept); `python3 backup_db.py` makes
one now. The database itself needs a backup of its own (`pg_dump`, or snapshots of the disk it is on).

**If the database is down.** The copy that was active keeps running from its own folders. The page shows
"The shared database is unreachable…", and preflight shows it as a warning. It retries every few seconds and catches up on
its own:
- If nobody else took over meanwhile (the usual case), it pushes everything it changed while offline. Nothing is lost.
  This also holds if it restarts or crashes while the database is down.
- If another copy took over meanwhile (for example the PC after a transfer), nothing is overwritten. This copy's changes
  are kept in `data/.sync-conflict/<time>/` with a `README.json` listing them, the active copy shows a card saying where they
  are, and this copy steps down to a relay. Look through the folder, copy back what you want, then delete it.

A copy that was *not* the active one waits as a relay while the database is down, so two copies never both act as the
active one. To run from files only again, remove the `database` block from `config.json` and restart.
