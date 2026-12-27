#!/usr/bin/env python3
"""Nightly backup of Jarvis's shared database.

    python3 backup_db.py            one backup now (the active copy also runs this every night by itself)

With pg_dump on the PATH: a custom-format dump (restore: pg_restore -d jarvis <file>). Without it: a .tar.gz of every
file the database holds (encrypted secret files stay encrypted). Written to database.backup_dir (default
data-backups/ next to Jarvis); backups older than database.backup_keep_days (default 14) are removed.
On the hub the backup_dir can be an NFS mount of TrueNAS's tank/apps/jarvis/backups.
"""
import io
import json
import os
import shutil
import subprocess
import sys
import tarfile
import threading
import time

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ROOT)


def backup_dir(cfg):
    d = ((cfg.get("database") or {}).get("backup_dir")) or os.path.join(ROOT, "data-backups")
    return d if os.path.isabs(d) else os.path.join(ROOT, d)


def run_backup(cfg):
    import pgwire
    import store
    d = cfg.get("database") or {}
    out = backup_dir(cfg)
    os.makedirs(out, exist_ok=True)
    os.chmod(out, 0o700)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    dump = shutil.which("pg_dump")
    if dump:
        p = pgwire.parse_url(d["url"])
        path = os.path.join(out, f"jarvis-{stamp}.dump")
        env = dict(os.environ, PGPASSWORD=str(d.get("password") or ""))
        r = subprocess.run([dump, "-Fc", "-h", p["host"], "-p", str(p["port"]), "-U", p["user"], "-d", p["database"], "-f", path],
                           env=env, capture_output=True, text=True, timeout=1800)
        if r.returncode != 0:
            raise RuntimeError("pg_dump failed: " + (r.stderr or r.stdout)[-300:])
        kind = "pg_dump"
    else:
        path = os.path.join(out, f"jarvis-{stamp}.tar.gz")
        rows = store._db(lambda c: c.query("select path, data, mtime, encrypted from files where not deleted"))
        with tarfile.open(path, "w:gz") as tar:
            for p_, data, mtime, enc in rows:
                info = tarfile.TarInfo(p_ + (".jenc" if enc else ""))
                info.size, info.mtime, info.mode = len(data or b""), int(mtime or 0), 0o600
                tar.addfile(info, io.BytesIO(data or b""))
        kind = "export"
    os.chmod(path, 0o600)
    keep = int(d.get("backup_keep_days", 14))
    cut = time.time() - keep * 86400
    for f in os.listdir(out):
        fp = os.path.join(out, f)
        if f.startswith("jarvis-") and os.path.getmtime(fp) < cut:
            os.remove(fp)
    store.meta_set("last_backup", f"{time.strftime('%Y-%m-%d %H:%M:%S')} {kind} {os.path.getsize(path)} bytes")
    return path


def start_nightly(cfg, hour=3):
    """On the active copy only: one backup a night at about `hour` o'clock (and none while standing by)."""
    import store

    def loop():
        store.own_connection()                         # a long export must not hold the shared connection
        done = None
        while True:
            time.sleep(300)
            try:
                lt = time.localtime()
                if store.enabled() and store.is_active() and lt.tm_hour == hour and done != lt.tm_yday:
                    done = lt.tm_yday
                    print("[backup]", run_backup(cfg), flush=True)
            except Exception as e:  # noqa: BLE001
                print(f"[backup] failed: {e}", flush=True)
    threading.Thread(target=loop, daemon=True, name="nightly backup").start()


if __name__ == "__main__":
    cfg = json.load(open(os.path.join(ROOT, "config.json"), encoding="utf-8"))
    import store
    if store.init(cfg) != "postgres":
        sys.exit("The database isn't set up in config.json.")
    print("backup:", run_backup(cfg))
