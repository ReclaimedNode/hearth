#!/usr/bin/env python3
"""One-time move of this Jarvis's memory into the shared database.

    sudo -u hearth-hub python3 migrate_db.py --dry-run     what would be copied, nothing written
    sudo -u hearth-hub python3 migrate_db.py               create the tables, copy data/ + notes/, verify, report
    ... --force                                        even if another copy holds the active lease (careful)

Run it on the copy whose data is the one to keep (the hub). Afterwards restart Jarvis: it then runs from the database
(and every other copy that connects pulls this data). Running it again is safe: unchanged files are skipped.
"""
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ROOT)


def main(argv):
    dry, force = "--dry-run" in argv, "--force" in argv
    cfg = json.load(open(os.path.join(ROOT, "config.json"), encoding="utf-8"))
    import store
    import pgwire
    if not store.configured(cfg):
        print("The database isn't set up in config.json yet: run  sudo python3 setup_keys.py --only database  first.")
        return 2
    if not str((cfg.get("database") or {}).get("secret_key") or "").strip() or "PUT-" in str(cfg["database"].get("secret_key")):
        print("database.secret_key is missing: run  sudo python3 setup_keys.py --only database  (it makes one).")
        return 2
    try:
        store.init(cfg)
        store.ensure_schema()
    except pgwire.Error as e:
        print(f"Cannot reach the database: {e}")
        return 1
    local = store.scan()
    secret = [k for k in local if store.is_secret(k)]
    print(f"This copy ({store.instance()}): {sum(1 for k in local if k.startswith('data/'))} files in data/, "
          f"{sum(1 for k in local if k.startswith('notes/'))} in notes/, {sum(v[1] for v in local.values()) / 1e6:.1f} MB; "
          f"{len(secret)} secret file(s) will be encrypted.")
    if dry:
        for k in sorted(local)[:40]:
            print(f"  {k}{'  (encrypted)' if store.is_secret(k) else ''}")
        if len(local) > 40:
            print(f"  ... and {len(local) - 40} more")
        print("Dry run: nothing was written.")
        return 0
    h = store.holder()
    if h and h.get("live") and h["instance"] != store.instance() and not force:
        print(f"Another copy ({h['instance']}) is active right now. Stop it, or run with --force if you are sure this copy's data is the one to keep.")
        return 3
    if force and h and h.get("live") and h["instance"] != store.instance():
        store._db(lambda c: c.run("update lease set expires = now() - interval '1 day', handoff_to = null where name = $1", [store.LEASE]))
    if not store.try_acquire():
        print("Could not take the active lease; is another copy running?")
        return 3
    t0 = time.time()
    r = store.push(force=True)
    # verify: every local file is in the database with the same fingerprint
    remote = store.manifest_remote()
    bad = []
    for key, (p, size, mtime) in store.scan().items():
        with open(p, "rb") as f:
            if remote.get(key) != store._fingerprint(key, f.read()):
                bad.append(key)
    lc, rc = store.counts_local(), store.counts_remote()
    print(f"Copied {r['pushed']} file(s) in {time.time() - t0:.1f}s.  Local: {lc}  Database: {rc}")
    if bad:
        print(f"VERIFY FAILED for {len(bad)} file(s), e.g. {bad[:5]}. Nothing is lost locally; run again.")
        store.release()
        return 1
    store.meta_set("migrated_at", time.strftime("%Y-%m-%d %H:%M:%S"))
    store.meta_set("migrated_by", store.instance())
    store.release()
    print("Verified: every file matches. Now restart Jarvis (sudo systemctl restart knowledge-galaxy); it runs from the database from here on.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
