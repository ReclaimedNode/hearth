# Hearth's shared database (design)

## The idea
Exactly one Hearth is ACTIVE at a time. It holds a lease in Postgres, keeps using `data/` and `notes/` on its own disk
exactly as before (so every module is unchanged), and REPLICATES every change into Postgres
within a few seconds. A Hearth that becomes active first PULLS the newest copy down, then starts its background jobs.
One that steps down flushes, releases the lease and restarts as a RELAY (serves the page and forwards requests to the
active one). Only one writer ever exists, so there are no write conflicts; the worst case after a crash is losing the last
few seconds of changes.

With no `database` block in config.json nothing changes: Hearth runs from files alone, as today.

## config.json
```
"database": {
  "url": "postgresql://hearth@192.168.1.206:5432/hearth",   (no password here)
  "password": "<typed with install.sh --keys>",
  "secret_key": "<generated at first setup: 32 random bytes, base64; encrypts secret files in the database>",
  "instance": "hub",                          (this copy's name; "sam-pc", "mac-studio"...)
  "public_url": "https://hearth.example.com",   (how others reach THIS copy; for relays/transfer)
  "sync_seconds": 5, "lease_seconds": 30
}
```

## Modules
- `pgwire.py`: a small Postgres client in the standard library (startup, SCRAM-SHA-256, simple + extended query with
  parameters, text results, bytea, transactions, SSL request when asked). No pip packages, so a Windows or Mac copy needs
  nothing extra.
- `store.py`: the replication + lease layer. Public API (other modules use only this):
  - `store.init(cfg)` -> backend "files" | "postgres"; `store.enabled()`
  - `store.instance()` -> this copy's name
  - Lease: `store.try_acquire()` -> bool, `store.is_active()`, `store.holder()` -> {instance, url, since, expires},
    `store.request_handoff(to_instance)` (asks the holder to step down), `store.on_handoff(fn)` (holder side),
    `store.release()`; heartbeat thread renews every lease_seconds/3.
  - Replication: `store.pull()` (DB -> disk, before becoming active), `store.push(force=False)` (disk -> DB, changed
    files only, by size+mtime then hash), sync thread every sync_seconds while active, `store.flush()` before release.
  - Covered: everything under `data/` and `notes/` except caches and big work folders (voice-cache, data/missions/*/
    node_modules, files over 25 MB). Deletions are recorded (tombstones). Secret files (google-token.json,
    mcp-tokens.json, computers.json, jarvis-pocket.json, anything *token*, *secret*) are encrypted (HMAC-SHA256 keystream
    + HMAC tag, keyed from database.secret_key) before they leave the machine.
  - `store.status()` for preflight / the Tools panel: backend, instance, active holder, last push/pull, counts, lag.
- `migrate_db.py`: one-time: create tables, push everything from this copy, verify counts and hashes, print a report.
- Backups: nightly `pg_dump` (or a Python export when pg_dump is missing) into a folder named by config.

## Server behaviour
- Boot with a database: try the lease. Got it -> `pull()`, rebuild the index, boot modules, start the sync thread.
  Lease held by another live copy -> RELAY: serve the viewer, forward /chat, /tts, /hear, /api/* to the holder's url
  (only to the configured url, never to a client-supplied one), show a banner "Hearth is running on <instance>".
  If the holder's lease expires, take it (then pull and boot as above).
- Step down (handoff requested, or SIGTERM): stop accepting new chats, `flush()`, `release()`, exit; systemd restarts it
  as a relay.

## Transfer ("transfer to my machine")
Built on the lease: the page asks the hub for a download for this computer (Mac/Windows); the installer gets a one-time
transfer code; the new copy collects its settings from the hub over the LAN with the code (keys never inside the
download), calls `request_handoff`, waits for the lease, pulls, boots, and the page switches to http://127.0.0.1:4700.
"Transfer back to the server" releases the lease on the PC and exits; the hub's relay takes it back.
