# Installing Hearth: a walkthrough

This takes you from nothing to a working Hearth for one person, in the order that gets you something on screen
soonest. Everything after step 6 is optional and can be added any time later.

Plan on about half an hour if you already have a language model running on your network.

Commands are meant to be typed on the hub (the Linux machine Hearth runs on) unless a step says otherwise.
`VM_IP` stands for that machine's address, for example `192.168.1.50`.

---

## Before you start

You need two things. Nothing else is required for the first run. Every piece Hearth can use, what it does, its exact requirements and where to get it, is in
[`REQUIREMENTS.md`](REQUIREMENTS.md).

**1. A Linux machine for Hearth (the hub).** A small virtual machine is ideal.

| | Minimum (one person) | Comfortable (a family, a phone line) |
|---|---|---|
| OS | Debian 13, or Ubuntu Server 24.04 / 26.04 | same |
| CPU / RAM / disk | 2 vCPU, 4 GB, 32 GB | 4 vCPU, 8 GB, 128 GB |
| Network | a fixed address on your home network | same |

The hub runs no models. Python 3 is already on both systems, and Hearth itself uses only Python's standard library.

**2. A language model you run yourself, reachable from the hub.** Any server that speaks the OpenAI-compatible API
(`/v1/chat/completions`) works: llama.cpp's `llama-server`, vLLM, Ollama, oMLX, LM Studio. It can be on a Mac or a
machine with a graphics card. For a good experience the model should:

- support tool calls (function calling), and
- have about 32K of context or more.

A 12B to 30B model is a sensible start. Write down two things about it, you will need them in step 3:

- its address, for example `http://192.168.1.60:8000/v1`
- the model name it answers to (ask the server: `curl http://192.168.1.60:8000/v1/models`)

A cloud model (Claude) is optional and stays off unless you add a key.

---

## Step 1. Get the code onto the hub

```
sudo apt update && sudo apt install -y git
git clone https://github.com/ReclaimedNode/hearth.git ~/hearth
cd ~/hearth
```

Keeping this clone is what makes upgrades one command later (step 7).

## Step 2. Run the installer

```
sudo ./deploy/install.sh --vendor --with-chromium
```

What it does, in order (each step prints a line starting with `==`):

- copies Hearth to `/opt/knowledge-galaxy` and makes a system user called `hearth-hub` to run it;
- writes a first `config.json` there from the template `deploy/config.hub.json`;
- `--vendor`: downloads the 3D libraries for the main page from npm, at exact versions, and checks each one;
- `--with-chromium`: installs Chromium so the self-check can test the real page;
- installs and starts the service `knowledge-galaxy`;
- runs the self-check, `preflight.py`.

The first time it also asks a few questions: speaking and listening on this machine (Enter skips it), where Hearth should think (step 3 has more about
that), web search, and how people will reach it. "Not now" is always an answer, and everything can be added later. Then it needs nobody for about ten
minutes, most of it the self-check. You want `0 failed`; notes are things that are not set up yet.

About `--firewall`: it is a good idea, but leave it for step 6, when the address people will use is settled.

## Step 3. Point Hearth at your model

```
sudo ./deploy/install.sh --model
```

(Only if you skipped that question in step 2, or your model moved.) It asks for the address of your model server (for example `192.168.1.60:8000`, or `192.168.1.60:11434` for Ollama),
asks that server which models it has, lets you pick one, and puts one short question to it so you know it answers.
Nothing is saved until then.

Then it clears away the template's example addresses, asking each time:

- the example brains (`second`, `studio`, `gemma4`) are removed;
- speech is switched off until you have a speech server. The page then talks with the browser's own voice, and
  typing always works. [`deploy/MODELS.md`](deploy/MODELS.md) has how to add one;
- web search: type the address of your own SearXNG (it must have `json` under `search.formats`), or press Enter to
  switch web search off for now.

Then it restarts Hearth. Run it again whenever your model moves (`sudo ./deploy/setup.sh model` asks the same
questions without reinstalling; restart Hearth afterwards). Anything you have already set to your own address is never touched.

In a family install (later, in "Add what you want"), the brains live on the **Settings page** instead, where a master
adds and edits them. The family's list starts as a copy of what you set here, so do this step first.

The brains called `claude` and `fable` are for Claude over the internet. They stay switched off until you type a key
with `sudo ./deploy/install.sh --keys-only claude`.

By hand, if you prefer, everything above is in `/opt/knowledge-galaxy/config.json`: `"brains"` → `"network"` is the
brain Hearth starts on (set its `base_url`, ending in `/v1`, and `model`; leave `"api_key": "none"` unless your server
asks for a key); `profiles.network.voice.url` and `profiles.network.hearing.url` are the speech server (empty = none);
`web.searxng_url` and `web.enabled` are web search.

If you edited the file by hand, restart Hearth:

```
sudo systemctl restart knowledge-galaxy
```

## Step 4. Check it

```
cd /opt/knowledge-galaxy && sudo -u hearth-hub python3 preflight.py
```

The last line is a count: `N pass, N fail, N warn`. Read every `FAIL` line: each one names what is wrong in plain
words. A missing voice or missing ears is a `WARN`, not a failure. Aim for `0 fail` before going on.

## Step 5. Open it

On any computer or phone on your home network, go to:

```
http://VM_IP:4700
```

You should see the galaxy of the sample notes and a message box. Type a question. If the answer comes back, Hearth
is working.

Two things will not work yet, and both have the same cause: browsers only allow the **microphone** and the
**camera** on an https page. Step 6 adds https.

Your own notes: put `.md` files in `/opt/knowledge-galaxy/notes/` (sub-folders become groups in the galaxy), then
restart the service. Saying "remember that ..." adds notes while it runs.

## Step 6. A name and https (needed for voice)

You need a reverse proxy that holds a certificate, and a name on your home network that points at it. The worked
example, with NPMPlus, a Let's Encrypt certificate by DNS challenge and a local DNS record, is in
[`deploy/INSTALL-LINUX.md`](deploy/INSTALL-LINUX.md), sections 3 and 4. Any reverse proxy does the same job.

Then tell Hearth its name and which machine is the proxy, in `config.json`:

```
"server": {"host": "0.0.0.0", "port": 4700, "trusted_proxies": ["<the proxy's address>"], "public_name": "hearth.yourdomain.com"}
```

and restart. Hearth only answers to an IP address, a local name (`.local`, `.lan`, `.internal`, one word) or the
name set here. That is deliberate: it stops a web page elsewhere from steering your Hearth.

Now the firewall:

```
sudo ./deploy/install.sh --firewall
```

It works out your home network from this machine's own address, leaves port 4700 and SSH open to that network, and
refuses the rest. It prints the network it used. If you are connected from somewhere outside that network it changes
nothing and says so, so it cannot shut you out. To name the network yourself, or to let a proxy on another network
in: `sudo LAN_CIDR=192.168.1.0/24 NPMPLUS_IP=<the proxy's address> ./deploy/install.sh --firewall`.

**Do not put Hearth on the public internet.** A single-person install has no sign-in of its own. If you want it
from outside the house, use the outside door in the list below, which puts Cloudflare Access in front.

## Step 7. Upgrades

```
cd ~/hearth && ./deploy/update.sh
```

It pulls the newest code and runs the installer again. Your `config.json`, notes, voice cache and logs are kept.
Run it as yourself, not with sudo. What changed in each version is in [`CHANGELOG.md`](CHANGELOG.md).

---

## What to add next

Each of these is separate. Pick what you want; skip the rest.

| You want | Command or first step | Page |
|---|---|---|
| Keys and settings typed in for you (Home Assistant token, Google, Claude ...) | `sudo ./deploy/install.sh --keys` (hidden input, Enter skips) | [`deploy/TOOLS-SETUP.md`](deploy/TOOLS-SETUP.md) |
| A private Hearth for each person, one sign-in, limits for children | PostgreSQL on your network, then `sudo ./deploy/install.sh --family "Sam:adult,Riley:adult,Casey:child" --family-name Yours` | [`FAMILY.md`](deploy/sections/FAMILY.md) |
| To let strangers try the app on a hub of its own | `sudo ./deploy/setup.sh family --demo on` | [`DEMO.md`](deploy/sections/DEMO.md) |
| To use it away from home | a Cloudflare Access application, then `sudo ./deploy/install.sh --outside` | [`OUTSIDE.md`](deploy/sections/OUTSIDE.md) |
| Home Assistant, web search, Google, Seerr, Telegram, Zabbix, UniFi, Graylog, the model server | the **Settings** page (⚙): it tries what you type before it saves. First time: the code the installer showed, or `sudo ./deploy/setup.sh passcode` | [`TOOLS-SETUP.md`](deploy/TOOLS-SETUP.md) |
| A backup of the whole hub every night | `sudo ./deploy/setup.sh backup --nightly on --dir /your/mounted/share` | [`BACKUP.md`](deploy/sections/BACKUP.md) |
| "Hearth, update yourself" | `sudo ./deploy/install.sh --self-update` | [`UPDATE.md`](deploy/sections/UPDATE.md) |
| The lights and the house | a Home Assistant long-lived token: `sudo ./deploy/install.sh --keys-only ha` | [`TOOLS-SETUP.md`](deploy/TOOLS-SETUP.md) |
| A family phone number | a SIP carrier number, then `sudo deploy/phone/install-asterisk.sh` | [`E.md`](deploy/sections/E.md) |
| Texting through iMessage (optional; the app does the same) | a Mac that stays on, signed in to Messages with its own Apple ID | [`TEXTS.md`](deploy/sections/TEXTS.md) |
| The Workshop, the Team, the Studio | the Workshop is on after `--vendor`; videos: `sudo ./deploy/install.sh --with-studio` | [`MAKERS.md`](deploy/sections/MAKERS.md) |
| An iPhone or iPad app | the hub's side is built in; the app is a separate project and needs an Apple developer account | [`APP.md`](deploy/sections/APP.md) |
| Which model does which job | | [`deploy/MODELS.md`](deploy/MODELS.md) |
| What connects to what, and what leaves your network | | [`deploy/NETWORK-AUDIT.md`](deploy/NETWORK-AUDIT.md) |

---

## When something is wrong

| What you see | Likely cause | What to do |
|---|---|---|
| The page does not load at `http://VM_IP:4700` | the service is not running, or a firewall is in the way | `systemctl status knowledge-galaxy`, then `journalctl -u knowledge-galaxy -n 50` |
| The page loads but every answer is an error | the brain's address or model name is wrong | from the hub: `curl <base_url>/models`. The name in `config.json` must match one in that list exactly |
| The 3D page is blank, or the Workshop says its stage isn't installed | `--vendor` did not finish (it needs the internet once) | `sudo ./deploy/install.sh --vendor` |
| The microphone button does nothing | the page is http | step 6 |
| No spoken voice, or a robotic one | no speech server is set, so the browser's voice is used | set `profiles.network.voice` to your speech server |
| "I can't search the web" | `web.searxng_url` is unset or SearXNG has no `json` format | fix the address, or add `json` under `search.formats` in SearXNG's settings |
| The page loads by address but not by name | the name is not in `server.public_name` | step 6 |
| After editing `config.json`, Hearth will not start | a missing comma or quote | `python3 -m json.tool /opt/knowledge-galaxy/config.json` points at the line |

The self-check is the fastest way to find out what Hearth thinks is wrong:
`cd /opt/knowledge-galaxy && sudo -u hearth-hub python3 preflight.py`.

Logs: `journalctl -u knowledge-galaxy -f`. Every connection Hearth makes to anything outside itself is written to
`/opt/knowledge-galaxy/logs/outbound.log`.

## Removing it

```
sudo systemctl disable --now knowledge-galaxy
sudo rm /etc/systemd/system/knowledge-galaxy.service && sudo systemctl daemon-reload
sudo rm -rf /opt/knowledge-galaxy          # this deletes your config, notes and logs: copy them out first
sudo userdel hearth-hub
sudo rm -f /etc/hearth/names
```

A family install also has `/opt/hearth-family` (the sign-in), a folder `/opt/hearth-<name>` for each person after
the first, a Linux user for each, and their databases on your PostgreSQL server.
