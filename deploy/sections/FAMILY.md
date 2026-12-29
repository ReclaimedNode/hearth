## The family: one sign-in, a private Hearth for each person

> **Installed before 2.3.0?** Your hub keeps the names it has: where this page says `hearth-hub`, `/opt/hearth-...`, `/etc/hearth-...` or a service
> called `hearth-...`, yours is `jarvis`, `/opt/jarvis-...` and so on. `/var/lib/hearth-changes` is `/var/lib/jarvis-family` there. An update never renames anything.

Everyone uses the same address (`https://hearth.example.com`). A sign-in page asks for your name and passphrase
and takes you to **your own Hearth**: your notes, memory, conversations, Google sign-in and reminders, private to you.
Children's Hearth have limits that the adults set. The family also shares one set of **family notes** (calendar, house
info, Wi-Fi, chores) that everyone can read and only adults can change.

```
reverse proxy -> front door (port 4700: sign-in, LAN only)
             -> Sam's Hearth    127.0.0.1:4701   /opt/knowledge-galaxy   database hearth
             -> Riley's Hearth  127.0.0.1:4702   /opt/hearth-riley      database hearth_riley
             -> Casey's Hearth  127.0.0.1:4703   /opt/hearth-casey      database hearth_casey   (child)
             -> Quinn's Hearth   127.0.0.1:4704   /opt/hearth-quinn       database hearth_quinn    (child)
           family database hearth_family: family notes, sign-in accounts (passphrase hashes), children's limits
```

### 0. Where the family's data lives (1.23.0)

With no database in `config.json`, the installer asks once (or give `--family-db`):
- `sqlite`: two SQLite files on this machine, nothing to install. `/var/lib/hearth-family/door/door.db` holds the
  sign-in accounts and sessions, and only the front door (`hearth-door`) can open it.
  `/var/lib/hearth-family/shared/shared.db` holds family notes, limits, forms of address and phone callbacks:
  grown-ups' Hearth read and write it, children's only read it. Per-user ACLs enforce this (`getfacl` shows them),
  and they are set again on every family setup, so a removed person loses access at once. Each person's own Hearth
  runs from its folders (no shared database for standby copies).
- `here`: PostgreSQL installed on this machine (127.0.0.1 only), with a login made for you; then everything below
  works as with your own database server, without step 1.
- `existing`: your own PostgreSQL (step 1 below, then it asks for the address and password).
A family that ran without a database before 1.23.0 keeps its `accounts.json` until you run
`sudo ./deploy/setup.sh family --family-db sqlite`. That carries every sign-in, limit and setting over (the old file is
kept as `accounts.json.moved`). Nobody has to sign in again.

### 1. Only with a PostgreSQL of your own, once: let Hearth's database login create databases

On the machine it runs on (here in Docker, in a container named `hearth-db`):
```
C=$(sudo docker ps --format '{{.Names}}' | grep -m1 hearth-db) && sudo docker exec -i "$C" sh -c 'psql -U "$POSTGRES_USER" -d postgres -c "ALTER ROLE hearth CREATEDB CREATEROLE;"'
```
The installer then makes every database and login itself, each with a long random password written straight into that
person's config. You never type or see them.

### 2. On the VM

```
cd ~/Downloads && rm -rf knowledge-galaxy && tar xzf hearth-linux-<release>.tar.gz && cd knowledge-galaxy
sudo ./deploy/install.sh --family "Sam:adult,Riley:adult,Casey:child,Quinn:child" --family-name Smith
```
* The **first person keeps the Hearth already installed** (all its notes, memory and database). List them first.
* At the end it prints a **one-time setup code** for each person. Hand them out: at the sign-in page, press
  "First time? Use a setup code", type your name and code, then choose your own passphrase (8+ characters).
* A reverse proxy and your DNS don't change: the proxy still points at the VM's port 4700, which is now the sign-in.
* Later upgrades are just `sudo ./deploy/install.sh`: every person's Hearth is upgraded together.
* To add someone later: `sudo ./deploy/setup.sh family --add "Quinn:child"`, or on the Settings page (see Masters below).

### What each person can do

| | Adults | Children |
|---|---|---|
| Their own private Hearth | yes | yes |
| Read the family notes | yes | yes |
| Change the family notes ("remember for the family that…") | yes | no |
| The Settings page (`/family`, or "Family" in the bar at the bottom right) | yes | no |
| Open a child's Hearth and see everything in it | yes | no |
| Open another adult's Hearth | no | no |
| Send messages/email, spend money, locks and garage, screen takeover | yes | off (parents can switch on) |
| Lights and switches, web search | yes | on (parents can switch off); searches use SearXNG's strict filter |
| Missions, website teardowns, voice cloning, switching brains | yes | off |
| Move their Hearth to their own computer ("transfer to my machine") | yes | no |

### A new password for someone (1.11.0)
Two ways, on the Settings page, next to the person's name:

* **Reset password (setup code)**: they get a one-time code and choose their own password at the sign-in page. Nobody
  else ever knows it. A grown-up does this for themselves and the children, a master for anyone.
* **Set a password**: you type the password (twice) and tell them what it is. A grown-up does this for a child, a
  master for anyone but themselves.

Either way the old password stops working and every device they use is signed out.

### How Hearth addresses each person (1.11.0)
Hearth says "sir" to the first person and calls everyone else by name, until someone chooses otherwise. The four
choices are **sir**, **ma'am**, **their name** and **no title**.

* **On the Settings page**: "Hearth calls Riley:" under each person. A grown-up chooses their own and the children's; a
  master chooses anyone's. It takes effect within a minute.
* **By saying it** to your own Hearth: "call me ma'am", "don't call me sir", "call me by my name". Grown-ups only.

It applies wherever Hearth speaks to that person: the page, the Hearth app, spoken answers, the phone line, texts and
notifications.

On the **Settings page** an adult can: see who is set up and whose Hearth is running, open a child's Hearth ("Viewing
Casey's Hearth", then "Back to mine"), set what a child may do (each feature on Allow, Ask a grown-up or Off; applied within a minute), see each signed-in
device and sign one out, and make a new setup code for a child or for themselves (the old passphrase stops working and
every device is signed out). Each adult resets their own passphrase; the other adult can't, unless they are a master
(below).

### The family's brains (1.17.0)

A master (in a family without masters, the first person) sets the models everyone's Hearth can use, on the Settings page
under **Brains**:

* **The shelf**: add, edit or remove a brain (its address, model name, key, and any extra settings such as
  `{"reasoning_effort": "none"}`). A key is typed once and never shown again; leave it empty when editing to keep it.
  "Context size" and "longest answer" (2.4.7) say how big the model is, in tokens; the Workshop, the Studio and missions go by them. See
  `deploy/MODELS.md`.
* **Who uses which brain**: for each grown-up, tick the brains they may switch between and choose the one they start
  on. A child starts on the one brain chosen for them and stays on it (children don't switch brains).
* **Someone added later** starts on the family default.
* **What paid brains may cost** in a month, for the household and for each person (2.5.0), and which brain **steps in** when another is off: see `deploy/MODELS.md`.

Each person's Hearth picks up a change within a minute. Each one receives only its own brains and keys, sealed so that
only that person's Hearth can open them: a child's Hearth never holds a key to a brain it wasn't given (or that a master let step in for everyone). The first
install of 1.17.0 fills the shelf from the brains in the hub's `config.json`, so nothing changes until a master changes
it; after that the Settings page is where brains are set (the `brains` block in each `config.json` is only a fallback).

### Masters, and changing who is in the family (1.10.0)

Each grown-up looks after their own sign-in and the children's. A **master** is a grown-up who can do that for
everyone, the other grown-ups too: make a new setup code (a passphrase reset), set a phone code and its phones, see and
sign out signed-in devices (the Hearth app on a phone included). A master still cannot open another grown-up's Hearth.

A master is named at the server, from the git clone, never on a page:
```
cd ~/hearth
sudo ./deploy/setup.sh family --show                       who is in the family, who is a master
sudo ./deploy/setup.sh family --master Sam                 make Sam a master (as many as you like; --unmaster Sam undoes it)
sudo ./deploy/setup.sh family --page-changes on            let masters add, rename and remove people, and set up the household's connections, on the Settings
                                                           page (a family made with 2.1.0 or later has this on, its first person the master)

sudo ./deploy/setup.sh family --house Riley on             give Riley's Hearth Home Assistant (off takes it away)
sudo ./deploy/setup.sh family --app Riley gods_eye on     give Riley's Hearth one of the household's app connections (off takes it away)
```

With the page switch on, a master's Settings page has **Rename**, **Make an adult / Make a child**, **Home Assistant:
switch on / switch off** (1.14.0) and **Remove** next to each person and **Add someone** at the bottom. Each takes
about a minute; the sign-in restarts on the way, so the page waits and then says Done (or why not).

| | What happens |
|---|---|
| Add | A private Hearth is made for them (a Linux user, `/opt/hearth-<id>`, a database, a service). Then press "New setup code" next to their name and give them the code. |
| Rename | The name they sign in with and are called. Folder, database, notes and history stay; the old name still signs them in. |
| Adult / child | The children's limits go on or off; the family notes become read-only or writable; parents can or can't open their Hearth. |
| Home Assistant on / off | On: their Hearth gets the household's Home Assistant address and token (the first person's), again at every update. Off: their token is removed. Not for the first person. Until a button is pressed their Hearth keeps what it has. |
| An app connection on / off (1.29.0) | One switch for each of the household's own app connections (`mcp.servers` in the first person's `config.json`; God's Eye View, for one). On: their Hearth is made with it, address and token, again at every update. Off: it is left out. Never chosen: grown-ups have it, children do not. Not for the first person: theirs are the household's. |
| Remove | Signed out, their Hearth switched off, their folder **moved** to `/var/lib/hearth-changes/archive/<id>-<date>` (root only). Nothing is deleted. Their database stays, with its login off. |

The same from the server (no page switch needed): `--add "Quinn:child"`, `--rename Quinn "Quinn Rose"`,
`--role Quinn adult`, `--remove Quinn`, `--house Quinn on`.

Never allowed, on the page or at the server: removing the first person (their Hearth is the one that was installed
first), removing yourself, removing or un-mastering the only master while the page switch is on, making the first
person or a master a child, two people with the same name.

**Getting someone back** after a remove: add the same name again. Their database (memory, conversations) is picked up
again because it was kept; their notes folder is in the archive, to copy back by hand:
`sudo cp -a /var/lib/hearth-changes/archive/quinn-<date>/notes/. /opt/hearth-quinn/notes/ && sudo chown -R hearth-quinn: /opt/hearth-quinn/notes`.
**Deleting for good**: `sudo rm -rf /var/lib/hearth-changes/archive/quinn-<date>`, and in PostgreSQL drop the database
`hearth_quinn` and its login.

**How the page does this without the sign-in having root.** The front door runs as its own Linux user and cannot make
users or folders. It leaves one small request file (`/opt/hearth-family/change/request.json`); systemd starts root's
helper (`/usr/local/sbin/hearth-family-change`, a copy of `deploy/family_change.py`) when the file appears. The helper
treats the file as data: one of five words, a person's id, a name of letters, digits, spaces and `' - .`, `adult` or
`child`, `on` or `off`. It then runs the git clone's `deploy/family_setup.py`, which checks everything again against **root's own
record of the family** (`/etc/hearth-family.json`; the front door's `family.json` is written from it and never trusted
back). What happened is in `/var/lib/hearth-changes/status.json`; the last runs are in `last.log` there (root only).
Watching one: `journalctl -u hearth-family-change.service -f`.

It needs the git clone the server was installed from (`~/hearth`), on the same version as what is installed: with a
newer version pulled but not installed, the page says to update first.

### Hub health (1.27.0)

A master's Settings page shows whether each part of the hub is working: the brain, voice, listening, Home Assistant, web search,
the database, notifications, the phones' away-from-home key, the last backup, disk space, and everyone's Hearth. The hub
looks every ten minutes. When something that worked stops, the first person gets one notification, and one when it is back;
at night it waits until 7. A warning (the key runs out within a month, no backup for days) comes once a week. Off:
`"health": {"alerts": false}` in the hub's `config.json`.

Cloudflare doesn't tell the hub when the key runs out, so say it once:
`sudo ./deploy/setup.sh app --outside-token-expires 2027-11-23`.

### One phone number for the whole family
Once the phone line is set up (deploy/sections/E.md), everyone calls the same number. Hearth answers: "Please enter
your code, then press pound." Each person's own code takes the call to **their own** Hearth; nobody else's Hearth hears
it, and no Hearth ever sees anyone's code.

* **Codes:** 6 digits, set on the Settings page (each adult sets their own; adults set the children's). Kept only as
  scrypt hashes in the front door. The old single PIN keeps working as the first person's code until they pick a
  6-digit one (the Settings page reminds them), then it stops.
* **Phones:** a code works only from that person's own phones (listed on the Settings page; the first one is the cell
  their Hearth rings when it calls them). An adult can also allow "any phone" for themselves; a child never.
* **Wrong codes:** 3 in a row and that calling number is blocked for 15 minutes. Recent attempts show on the Settings page,
  and so do the phones blocked right now, each with **unblock now** for any grown-up who doesn't want to wait (1.10.0).
* **Ask a grown-up (2.5.0):** the child's Hearth asks the sign-in, which tells every grown-up's Hearth. The first answer counts. A yes is written into the
  child's limits with the time it runs out (an hour; ten minutes for messages, money and locks). The child's Hearth can only read them, and its own
  secret can ask but not answer.
* **Children's limits apply on calls too**, because the call is answered by the child's own Hearth.
* **Calls out** ("call me in 10 minutes") ring that person's own cell from the family number.

Order on the VM after an upgrade: `sudo ./deploy/install.sh` (shares the line with everyone, moves the old PIN into the
front door), then `sudo /opt/knowledge-galaxy/deploy/phone/install-asterisk.sh` (writes the family dialplan and records
the prompts in Hearth's voice).

### Security, in short
* Passphrases are stored only as salted **scrypt** hashes; a signed-in device holds a random token in an HttpOnly cookie
  and the front door keeps only its hash. Wrong passphrases are slowed down after 8 tries from one place.
* Each person's Hearth listens on 127.0.0.1 only and answers only requests carrying **its own** secret, which only the
  front door adds. Nobody can skip the sign-in by guessing a port, not even another person's Hearth on the same VM.
* Each person's files (notes, data, config) are readable by their own Linux user only (`hearth`, `hearth-riley`, …).
* Each person's database login can open **only** their own database. Children's family login is read-only and can see
  only the family notes and limits, never the sign-in accounts.
* A Hearth transferred to someone's computer answers only the VM and that computer itself; everyone else still comes
  through the sign-in.

### Checking it
Preflight for any person: `cd /opt/hearth-casey && sudo -u hearth-casey python3 preflight.py` (yours as before:
`cd /opt/knowledge-galaxy && sudo -u hearth-hub python3 preflight.py`). The family lines check the sign-in is up, everyone's
Hearth answers, this one refuses anyone who skipped the sign-in, and listens on this machine only.

Services: `knowledge-galaxy` (the first person), `hearth-<id>` for everyone else, `hearth-frontdoor` for the sign-in.
