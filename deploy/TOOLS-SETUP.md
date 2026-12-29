# Connecting Hearth's tools

> **Installed before 2.3.0?** Your hub keeps the names it has: where this page says `hearth-hub`, `/opt/hearth-...`, `/etc/hearth-...` or a service
> called `hearth-...`, yours is `jarvis`, `/opt/jarvis-...` and so on. `/var/lib/hearth-changes` is `/var/lib/jarvis-family` there. An update never renames anything.

Every tool is already built in. Each one switches on when its key or sign-in is in `config.json`
(`/opt/knowledge-galaxy/config.json` on the VM, `~/Documents/knowledge-galaxy/config.json` on the Mac).
Type keys in yourself, then run `sudo systemctl restart knowledge-galaxy` (VM) or restart Hearth (Mac),
and check with `preflight.py`. Ask Hearth **"what are you connected to?"** any time.

Anything that sends, spends or deletes (an email, a phone call, an invitation, unlocking a door, deleting an event)
always stops and asks **"Shall I go ahead?"**. Say yes or no. That rule is in the code, not the prompt.

Everything Hearth does runs on your own servers (the model servers, and a Mac for the voice). The only outside services
are the ones that *are* the thing: Google (your mail and calendar live there), Telegram and Apple push (delivery to your
phone), a phone carrier (to reach real numbers), and any online app you choose to connect (Notion, Canva...).
Claude is optional.

## Home Assistant (lights, scenes, locks, sensors)
1. In Home Assistant: your profile (bottom left) → **Security** → **Long-lived access tokens** → **Create token**, name it Hearth.
2. `config.json` → `"home_assistant": {"url": "http://192.168.1.30:8123", "token": "<paste it here>"}`

**To-do lists and the shopping list (1.16.0).** Each person chooses where theirs are kept: Hearth, Home Assistant or
Google Tasks (the Tools panel, under Lists, or "keep my to-do list in Google"). Kept in Home Assistant, a bare "my to-do
list" means `"home_assistant": {..., "todo_default": "To-do"}` if you set it (the list's name or its `todo.` entity
id), else the only list, else the one called a to-do list.

## Google (Gmail, Calendar, Sheets, Docs, Drive, the leads sheet)
1. [console.cloud.google.com](https://console.cloud.google.com) → new project **Hearth** → **APIs & Services** → enable
   Gmail API, Google Calendar API, Google Sheets API, Google Docs API, Google Drive API, Google Tasks API (1.16.0: for a
   to-do list kept in Google; someone who connected Google before 1.16.0 says "connect my Google account" once more).
2. **OAuth consent screen**: External, app name Hearth, your email. Add yourself and Riley as test users, then
   **Publish app** (otherwise the sign-in expires every 7 days).
3. **Credentials** → Create credentials → **OAuth client ID** → **Web application**. Authorized redirect URIs:
   `https://hearth.example.com/oauth/google` and `http://127.0.0.1:4700/oauth/google`.
4. `config.json` → `"google": {"client_id": "…", "client_secret": "…", "leads_sheet": "<link to a sheet>"}`.
   The leads sheet's first row: `Date, Name, Company, Email, Phone, Status, Value, Notes`.
5. Restart, then say **"connect my Google account"** and tap **Sign in with Google**.
6. Try: "what's on my calendar tomorrow?", "any unread email from Dana?", "draft a reply saying Thursday works",
   "add Mike Johnson from Acme to the leads sheet, quoted 3,200".


## Telegram (optional: text Hearth from anywhere, voice notes, reminders)
1. In Telegram, message **@BotFather** → `/newbot` → name it (e.g. Smith Hearth) → copy the token.
2. `config.json` → `"telegram": {"bot_token": "<token>", "person": "Sam"}`. Restart.
3. Say **"pocket code"** to Hearth, then text that code to your new bot. Your phone is paired.
4. Try texting: "what's on today?", a voice note, "remind me at 4:30 to call Dana". Or say to Hearth: "text me the summary".
   Voice notes are heard by Parakeet and answered in Kokoro's voice, on your own servers.

## Phone calls, option 1: Retell (hosted, quickest)
1. [retellai.com](https://retellai.com): make an account, buy a number (about $2 a month), copy your API key.
2. `config.json` → `"telephony"`: `api_key`, `from` (the Retell number, +1…), `callback` (your cell, +1…).
3. Run `python3 setup_phone.py` in the Hearth folder. It builds the booking, inquiry and general calling agents
   from `call_scripts.py` and writes their ids into config.json. Restart.
4. Try: "call Luigi's and book a table for four at seven", "give me a reminder call at 4:30 to call Dana",
   "call me with the briefing every morning at 8".
5. This line only makes calls. To ring Hearth yourself, use a line of your own (option 2).

## Claude as a brain (cloud)
`config.json` → `brains.claude.api_key`: a key from [console.anthropic.com](https://console.anthropic.com).
Then "switch to the claude brain" / "back to the network brain". Optional: every tool below also works on your own brains.

## Lights that glow while he talks (optional)
Nothing to fill in: any dimmable or coloured light in Home Assistant works. Say "glow the office lamp when you talk", and "stop
glowing the lights" to end it. A coloured light takes the colour of your orb. (Hue lights work through Home Assistant.)

## Second brain: capture, open loops, people (ready now)
Nothing to set up. Try:
- "File this: we should stock more R760s, Mike at Acme wants four GPUs, and I owe Dana a call back."
  Ideas become notes in the galaxy (under *remembered*), promises become **open loops**, people are remembered.
- "What am I waiting on?" / "I called Dana back" (closes it) / "What's my history with Mike?" / "When did I last ask about the Dell order?"
Telegram voice notes and phone-call transcripts are filed the same way. All of it stays in Hearth's private `data/` folder.

## Personality (ready now, one setting per person)
"Set humor to 90%", "be blunter" (honesty), "put on your pirate persona" (also coach, critic), "give it to me straight"
(a few minutes of candid mode), "back to normal". Riley's settings never change yours.

## Notifications on your iPhones (Home Assistant app)
Reminders and "send that to my phone" can arrive as normal iPhone notifications through the Home Assistant app, no Telegram needed.
1. Each phone needs the Home Assistant app signed in to your Home Assistant.
2. In Home Assistant: **Developer tools → Actions**, type `notify.mobile_app` and note each phone's name.
3. `config.json` → `"home_assistant"` → add `"notify": {"Sam": "mobile_app_<your phone>", "Riley": "mobile_app_<her phone>"}`.
   (Hearth lists the names for you at `/api/notify/phones` once the Home Assistant token is in.)
4. Try: "remind me at 4:30 to call Dana", "send the shopping list to my phone", "tell Riley dinner's at 7" (asks first).

## Media requests (Seerr) and the network review (1.30.0)
`sudo ./deploy/setup.sh keys --only seerr,zabbix,unifi,graylog,gpuwatch` asks for each address and key. Skip any you don't run.
- **Seerr**: Settings → General → API Key. For a child to ask, add their Seerr user number:
  `"seerr": {"url": "...", "api_key": "...", "users": {"Casey": 7}}` (Seerr → Users → the user: the number in the address).
  Give that Seerr user no auto-approve and their requests wait for a grown-up.
- **Zabbix**: a user with read permission only, then Users → API tokens → Create API token.
- **UniFi**: sign in as a view-only admin, Settings → Control Plane → Integrations → Create API Key. A console that makes its
  own certificate also needs `"own_certificate": true` beside its address (`network_review.unifi`).
- **Graylog** (5.1 or later): a user with the Reader role, then that user's Edit tokens → Create token.
- Then: "review the network", "which devices are offline?", "can we get the new season of ...?", "what requests are waiting?".
  The review is for the first person of the household; it reads and never changes anything.

## Apps and online tools (MCP: Notion, Canva, Linear, GitHub, Home Assistant, ...)
Hearth speaks MCP himself now, so every brain (your LAN servers or Claude) can use these tools. Nothing is on until you connect it.
- Say **"what tools can you use?"** for the list, then **"connect Notion"** (or Linear, Canva, Figma, Airtable, ClickUp, Dropbox, ...).
  A sign-in link appears on screen; approve it and the tools are there. The sign-in is kept in `data/mcp-tokens.json` (private).
  The sign-in comes back to `https://hearth.example.com/oauth/mcp` on the hub, or `http://127.0.0.1:4700/oauth/mcp` on the Mac.
- **GitHub, Stripe, Hugging Face** want a token instead. Type it into `config.json` yourself:
  `"mcp": {"servers": {"github": {"token": "<your token>"}}}`, then restart and say "connect GitHub".
- **Home Assistant's own MCP server**: in Home Assistant, Settings → Devices & services → Add integration → **Model Context Protocol Server**.
  Then say "connect Home Assistant tools". It uses the same token as the Home Assistant section. Locks, doors, the garage and the alarm still
  go only through the ask-first control.
- **Your own LAN servers** (anything that speaks MCP over HTTP): `sudo ./deploy/setup.sh connection` asks for a name, the
  address and the token (hidden), tries the server, then saves it (1.29.0). By hand it is
  `"mcp": {"servers": {"myserver": {"url": "http://192.168.1.x:port/mcp", "token": "..."}}}`.
  A server with many tools is not shown to the brain tool by tool: give it `"words"` (a regex; a question with one of them
  brings its tools along) and `"expose"` (the few tools to show directly). `"page"` and `"links_from"` turn links the server
  makes for itself into the address people open. In a family, each person's switch for it is on the Settings page.
- **God's Eye View** (a live 3D globe of flights, ships, satellites, earthquakes, fires; its own project, run on a machine
  of yours): name the connection `gods_eye` and the words, the tools to show and the page come with it.
  "Any earthquakes today?", "what's flying over us?", "show me Springfield on the globe".
- **Find more**: "find me a tool for invoicing" searches the official MCP registry; "install the first one" always asks first
  (a package result runs on this machine through npx or uvx, so Node or uv must be installed for those).
- Anything an MCP tool would send, post, pay for or delete stops and asks "Shall I go ahead?", same as the rest of Hearth.
- Big servers (more than 12 tools) are not all handed to the brain at once; it looks them up when you name the app. Tune with
  `"mcp": {"per_server": 12, "max_exposed": 40}`.

## Missions and the Builder (OpenCode)
- **"Run the fleet on launching a coffee blog"**: three workers (SCOUT research, FORGE a draft, SAGE a critique) on your own brain.
  The report lands in the galaxy under **missions**. Works with nothing extra installed.
- **"Build me a chore chart app"**: a single-file web app. Works without OpenCode (the brain writes it in one go); better with it.
- **"Build me a 3D star map of my notes"**: the full Builder, multi-file, tested in a hidden browser before you see it. Needs OpenCode:
  - Mac: `npm install -g opencode-ai` (Node 22 from `brew install node@22`).
  - Hub VM: `sudo npm install -g opencode-ai` (the installer adds Node), plus `--with-chromium` for the browser test.
- OpenCode runs on your LAN brain (`"missions": {"brain": "network"}`), only inside `data/missions/<id>/`, with no shell and no access to
  other folders. Built apps open at `/mission_app/<id>/index.html`, sandboxed so they can't touch Hearth.
- "How are the missions going?", "stand down".

## Website teardowns (REA)
- **"Reverse engineer igloo dot inc"**: Hearth opens the site in a clean, throwaway browser, REA captures how it is built while he scrolls,
  and your brain writes an evidence-cited note into the galaxy under **teardowns**. Add "and build me my own version" to have the
  Builder make an original app with the same techniques.
- Setup once, in the Hearth folder: `python3 setup_rea.py` (Mac) or `sudo -u hearth-hub python3 setup_rea.py` (hub). It needs Node 22.19+
  and Chrome or Chromium, installs REA (pinned) into `~/.jarvis-tools/rea`, and checks OpenCode.
- Websites only. On the hub the browser runs headless (there is no screen); "this tab" works only on the Mac.

## Voice and reflexes (all on your own machines)

### Reflexes: a small model that keeps Hearth honest and quick
V8.1 used Jev, a paid outside service. Here a small model on one of your llama-servers answers yes/no
questions and Hearth reads how sure it is. It:
- stops Hearth claiming he did something no tool actually did (the **judge**),
- warns the brain when your notes don't actually answer a question (so it says so instead of stretching a note),
- tells conversation mode whether you were talking to Hearth or to someone in the room, and whether you'd finished,
- ranks waiting notifications ("which notifications need me?").
If the reflex server is off or slow (over 0.55 s), Hearth simply carries on without it.

1. On any machine at home with about 4 GB of memory free (on a Mac: `brew install llama.cpp`):
   ```
   llama-server -hf unsloth/gemma-4-E2B-it-qat-GGUF:UD-Q4_K_XL --alias reflex --host 0.0.0.0 --port 8002 --jinja -ngl 99 -np 4 -c 16384
   ```
   This server must run without a drafter (MTP): with one, llama.cpp says how sure it is only for the first letter of an
   answer. Which models do well: deploy/MODELS.md.
2. `config.json` → `"reflex": {"url": "http://192.168.1.60:8002/v1", "model": "reflex", "parallel": 4}`,
   with that machine's address.
   Optional: `"ask": "apart"` (one request for each question instead of all in one; some models do better so), `"deadline_ms": 700` (how long Hearth waits; 550 if you leave it out),
   `"judge": false`, `"recall_hint": false`, `"log_text": true` (keeps your words in the log for tuning).
3. Restart. Ask "how are your reflexes?". Watch them live: `python3 reflex_watch.py`.

### Conversation mode (live back-and-forth voice)
Press **Converse** (or say "Hearth, let's talk"). No wake word while you're talking with him; interrupt any time
and he stops. Say "that's all" to end. It uses your existing ears (Parakeet) and voice (Kokoro).
**Headphones** make interrupting instant; on speakers he stops once your words are confirmed not to be his own echo.

### A cloned voice (VoiceStudio, on a Mac with Apple Silicon, optional)
1. On the Mac, in the Hearth folder: `python3 setup_voice.py --install`, open VoiceStudio once and let it install its
   local runtime (a few GB, one time).
2. Save a 5-20 s clip of one clean speaker you have the right to use, then:
   `python3 setup_voice.py --clip ~/Desktop/hearth.wav` (or `--design "British, male, calm, refined butler"`).
   This writes the `"voicestudio"` block into config.json.
3. Restart Hearth and say "use your cloned voice" / "back to your usual voice". If VoiceStudio is closed, Hearth
   uses his usual voice automatically.
For the VM hub: VoiceStudio must listen on the network on the Mac; then
`python3 setup_voice.py --url http://192.168.1.60:3900 --check` on the VM, and `"use_for": ["network"]`.

## Screen takeover (any Mac or Windows PC)

"Take the wheel and fill in my name and email on this form", "show me how to turn on Night Shift".
Hearth (on the hub) looks at a computer's screen through one shared screen model and does one click or keystroke
at a time. It always asks first, stops before the last click of a purchase, payment, order, delete or send, never types passwords or
card numbers, and lets go the moment you **move the mouse**, **hold Esc for a second**, or say **stop**
(or press the red STOP button). 400 steps or 25 minutes at most (Hearth for Mac stops after 15). "Show me how" clicks nothing.

### 1. The screen model (once, on a computer that can run it)
It has to be a model that can point at things in a picture; which ones do well: [MODELS.md](MODELS.md#special-models). Any server with an OpenAI-style address will do. The example
here is UI-TARS-1.5-7B (the one Hearth asks for when `hands.model` is empty) in oMLX on a Mac:
```
pip3 install -U huggingface_hub
hf download mlx-community/UI-TARS-1.5-7B-8bit --local-dir ~/.omlx/models/UI-TARS-1.5-7B-8bit
```
Reload oMLX, check `curl -s http://127.0.0.1:8000/v1/models` lists `UI-TARS-1.5-7B-8bit`, and **pin** it in oMLX's
settings so it stays loaded. Then tell Hearth where it is, in `config.json` (the address of that computer):
`"hands": {"url": "http://192.168.1.50:8000/v1", "model": "UI-TARS-1.5-7B-8bit"}`. If the server asks for a key,
put it in `hands.api_key` (typed on the hub, never in chat). A newer, smaller choice: [MODELS.md](MODELS.md#special-models). Who may hand over a computer: `"hands": {"people": ["Sam"]}`.

### 2. Each computer Hearth may drive (once per computer)
On that computer, open Hearth → **Tools → Computers → Download Jarvis Hands** (it comes from your Hearth, not the
internet), or say "set up this computer".
- **Mac:** open the zip, **right-click "Jarvis Hands.command" → Open → Open** (only the first time: it isn't signed).
  It installs Python's mouse-and-keyboard support, sets the helper to start at login, opens System Settings: turn
  on **Python** in **Screen & System Audio Recording** and in **Accessibility**, then press a key.
- **Windows:** extract the zip, double-click **"Install Jarvis Hands.cmd"** (if Windows warns: **More info → Run
  anyway**, only the first time). It installs Python if needed (winget, just for you), sets the helper to start
  when you log in, and asks once to open port 4711 to your local network only.
- Both show a **6-digit code**. In Hearth → Tools → Computers the computer appears under *Waiting* with a code:
  if the two match, press **Pair** and say yes. (Codes that don't match mean something is in between: don't pair.)

### 3. Use it
From the computer itself: "take the wheel and …" drives that computer. From anywhere else, name it:
"take the wheel on the study PC and …". The screen must be awake and unlocked (a KVM switch switched away from a
Mac leaves it no screen: an HDMI dummy plug fixes that). Remove a computer with **Unpair** in the panel, and on the
computer with "Uninstall Jarvis Hands".

Notes: the helper only talks to your Hearth (every request is signed with a secret the pairing agreed, which never
crosses the network). Screenshots travel unencrypted on your LAN. Windows UAC prompts can't be clicked by any
program: Hearth stops and asks you there.

**Since 2.5.0**

- *A second look.* On a large screen it takes a close-up before it clicks. For that the computer needs the newest Jarvis Hands: download it again and run it once.
- *Standing orders.* "When you take over, always use Safari." They are wishes: they never loosen the rules about buying, sending, deleting and passwords.
- *Claude as the driver.* Off. To switch it on, name a Claude brain in `config.json`: `"hands": {"claude": "claude", "claude_dollars": 1.0, "claude_steps": 60}`. Then say "take over with Claude and ...". It costs money, and
  pictures of the screen go to Anthropic; the question before it begins says so each time.

## Mac control (only when Hearth itself runs on a Mac)
Volume, dark mode, brightness, Wi-Fi, Bluetooth, apps, windows, files and the clipboard (`osctl_link.py`). These need
Hearth running on that Mac (grant Terminal Screen Recording, Accessibility and Automation, and
`pip install pyobjc-framework-Quartz pyobjc-framework-Cocoa`). With Hearth on the hub they stay off; screen takeover
above covers doing things on any Mac.

## Phone calls on your own line (Asterisk; replaces Retell)

Hearth places and answers calls himself. Asterisk on the hub VM carries the call, Parakeet hears, the household brain
thinks, and Kokoro speaks. The only outside piece is a **SIP carrier** for a real phone number. People can keep
dialling your Google Voice number: forward it to the carrier number.

**1. Pick a SIP carrier and get a number (a "DID").** Any carrier with SIP registration works, for example VoIP.ms,
Telnyx, Flowroute or Callcentric. You need from them: the SIP server name, a SIP username and password (a "sub-account"),
and the number. Check how they want numbers dialled: `+12125551234`, `12125551234` or `2125551234`.

**2. Fill in config.json** (`/opt/knowledge-galaxy/config.json`). Type the carrier password in yourself.
```json
"telephony": {
  "provider": "asterisk",
  "callback": "+1XXXXXXXXXX",            // your cell: reminder/briefing calls ring it; the only phone allowed to call in
  "pin": "4 digits",                      // asked whenever you call Hearth, and on his calls to you before he does what you order
  "person": "Sam",
  "asterisk": {
    "caller_id": "+1XXXXXXXXXX",          // the carrier number (your DID)
    "number_format": "e164",              // or "11digit" / "10digit", whatever the carrier wants
    "inbound": false,                     // true = you can ring Hearth from your cell (PIN required)
    "carrier": {"server": "sip.example.com", "username": "123456_hearth", "password": "…",
                "external_ip": "auto", "local_net": "192.168.1.0/24", "match": "the carrier's SIP server (or its IPs)"}
  }
}
```
**3. Install Asterisk** on the hub VM: `sudo /opt/knowledge-galaxy/deploy/phone/install-asterisk.sh`. It writes the
Asterisk files, puts a random ARI password into config.json for you (you never type it), and restarts Asterisk and
Hearth. Then `sudo asterisk -rx "pjsip show registrations"` should say **Registered**.

**4. UniFi (Dream Machine).** Nothing to forward. The line registers out to the carrier (refreshed every
25 seconds), so incoming calls come back on that path, and Hearth's audio goes out first so the carrier's audio can
return the same way.
- `"external_ip": "auto"` (the default) is right for a home connection whose public IP changes. The installer adds a
  small timer, `hearth-public-ip.timer`, that asks the carrier's own STUN server (stun.telnyx.com) for your public
  address every 5 minutes and updates Asterisk when it changes (never during a call). A static business line can put
  its fixed IP or DNS name there instead.
- Turn off SIP ALG if your UniFi version shows it. On current UniFi it is usually off already.
- **Never forward 8088** (ARI, the door that runs the calls; it listens on 127.0.0.1 only) and never 5432.
- Only if calls connect but you hear nothing from the other side: forward UDP 10000-10100 to the hub VM, limited to
  the carrier's media addresses.

**Recording (only when you ask).** Say it in the request: "call Bob's Plumbing and record the call". Hearth tells you
it will record when it asks to dial, and the first thing it says on the call is "This call may be recorded." The WAV
stays on this machine (Asterisk's spool), plays from the call card, and is deleted after 30 days. Calls to yourself
and the family are never recorded. (Many US states allow one party to record; some require everyone's consent, which the
opening line asks for. Check the rule where you and the other person are. Not legal advice.)

**5. Google Voice.** Google Voice → Settings → Calls → Call forwarding → add the carrier number as a linked number,
then turn forwarding to it on. Calls to your Google Voice number now ring Hearth's line. Leave `inbound` false if you
only want Hearth to place calls; with it false, forwarded calls are hung up straight away.

**Try:** "call Luigi's and book a table for four at seven" (Hearth asks first, then rings), "call me in 20 minutes
to remind me about Dana", "what calls are on the line?", "hang up". Every call ends with a card on the screen and,
with Telegram paired, a message on your phone.

**Limits.** There's about a 1.5 to 3 second pause before each reply (ears, then brain, then voice, one after
another). Talking over Hearth stops him. Hearth never dials 911 or premium-rate numbers, and only calls US and
Canadian numbers unless you set `allow_international`. Each call is capped at `max_minutes` (10 by default).

## Moving Hearth to your computer ("transfer to my machine")
Needs the shared database set up first. Then Hearth can run on your Mac or Windows PC for a while,
for example while the server is updated, and come back afterwards. Only one Hearth runs at a time; the other steps aside.

**To move him to the computer you're at**
1. Open the Hearth page on that computer and say **"transfer to my machine"**, or press the **Running on: …** pill in the
   header → **Transfer to this computer**. Hearth asks first; say yes. (Only you may do this; `transfer.people` in
   config.json, default `["Sam"]`.)
2. Press **Download Hearth for this Mac / PC**. The download holds the Hearth code only: no keys, no notes.
3. Open it:
   - **Mac:** open the zip, right-click **Jarvis.command** → **Open** → **Open** (first time only: it isn't signed).
   - **Windows:** extract the zip, double-click **Install Jarvis.cmd**, then **More info → Run anyway** (first time only).
     Python is installed for you if it's missing (winget). It offers a firewall rule so the household can still reach
     Hearth while he's on your PC (LAN only; one Windows prompt).
4. The installer shows a **6-digit code**, and the Hearth page shows one too. If they match, press **Yes, the codes match**
   on the page. Only then are the settings (database password, keys) sent, encrypted, to that computer, and only to it.
5. The server saves everything to the database and steps aside; Hearth starts on your computer and the page you had open
   switches to **http://127.0.0.1:4700** by itself. Keep the installer's window open while he runs there.

**To send him back**
Say **"transfer back to the server"** (or the pill → **Transfer back**), or just close that window. The server takes over
again within about a minute, with everything you did on your computer.

**What runs where while he's on your computer**
- Hearth himself (the small server) runs on your computer. The brains, ears and voice stay where they are (your model
  servers, and the Mac with the voice), so your computer does very little work.
- Notes, people, reminders, sign-ins: from the shared database, saved back every few seconds.
- The rest of the household keeps using **https://hearth.example.com**: the server forwards them to your computer.
  If the server itself is switched off, that address is down until it's back (the reverse proxy can only send them to a machine
  that's up).
- The self-hosted phone line stays on the server (Asterisk only listens there), so calls wait until Hearth is back.

**Next time**
The installer can leave a **Jarvis (this computer)** shortcut on the Desktop. It starts Hearth there again (and asks the
server to step aside). Starting at login is off by default: a transfer is meant to be temporary.
To remove it: delete `~/Jarvis` (Mac) or `%LOCALAPPDATA%\Jarvis` (Windows) and the shortcut.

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
