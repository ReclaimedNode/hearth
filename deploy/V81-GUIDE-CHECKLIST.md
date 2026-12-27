# The V8.1 install guide on the hub, item by item

The rows follow the guide's own order. Each row says one of three things:

- **works**: the exact phrase does what the guide says.
- **works differently**: it works, but not the way the guide describes, and the row says why.
- **intentionally off**: switched off on purpose, and the row says why.

Rows marked *page* belong to the screen, which is being ported from V8.1 in `viewer/`. Everything else runs on the server and is exercised by `tests/test_section_l.py` (preflight self-test **L**).

## Step 1: install or upgrade, warnings

| Guide item | Status | On the hub |
|---|---|---|
| "Install the Jarvis skill from my Downloads…" / "Upgrade my Jarvis to V8.1…" | works differently | The hub runs as a service on Ubuntu, so there is no skill zip. `deploy/install.sh` installs it, and an upgrade is `git pull` plus `sudo systemctl restart knowledge-galaxy`. Notes, settings and the database carry over. |
| "Do you trust this file?", "Claude wants to run: python3…", "brew install node", the Downloads prompt on a Mac, Python not found on Windows | intentionally off | These are Claude Code prompts on a desktop, and they don't exist on the hub. On the hub, Node 22+ comes from `install.sh --with-builders`. |
| "mic blocked, sir" in the status line | works (*page*) | Click the status line to test the mic. The Mic on/off button and Ctrl+Shift+M are covered by `test_panels_ears`. |
| "Here's the exact warning I'm seeing…" | works | Paste it into Claude Code as usual. |

## Step 2: set-up questions

| Guide item | Status | On the hub |
|---|---|---|
| Where your notes live | works | Set by `notes_dir`, or synced through the shared database. |
| Your Anthropic key, "paste it into the chat" | works differently | **Never in chat.** You type it into `config.json` yourself, or use `sudo ./deploy/install.sh --keys`. Everything works without a key; only the Claude and Fable brains need one. |
| Your name | works | Say **"Put my name in"**. The `set_names` tool writes your name into the call scripts and messages (`bays.person`, `telephony.person`). It makes a backup of `config.json` first, keeps the file owner-only, and never writes a key. |
| "What do you know about me so far?" | works | Answered from the notes plus the people and open-loops records (assist). |
| "Set up my voice, here's my ElevenLabs key." | works differently | The key never goes in chat. The hub's voice is the network voice (Chatterbox on OFFICE-MAC), and VoiceStudio is the cloned voice (Step 8). ElevenLabs isn't used because the voice stays inside the house. |
| Chrome only | works | The page is tested in Chrome, Edge and Safari. It stays **LAN-only**. |

## Step 3: X-ray vision (REA)

| Guide item | Status | On the hub |
|---|---|---|
| "Set up my Jarvis X-ray vision" | works differently | Run `sudo ./deploy/install.sh --with-builders`, which runs `setup_rea.py` (REA pinned, into `~/.jarvis-tools/rea`, install scripts off). It needs Node 22+ and Chrome. The setup checklist shows it as "website teardowns". |
| Website teardowns use your model key for the write-up | works differently | The write-up runs on the **household brain**, not an Anthropic key. |
| App teardowns and the builder run as hidden Claude Code workers | works differently | The builder runs **OpenCode** on the household brain (`missions_link`). App teardowns need the Mac, so they are Mac-only (see Step 4). |
| macOS Screen Recording for app snapshots | works differently | Mac-only. The hub is Linux. |
| "Jarvis, reverse engineer igloo dot inc." | works | The `teardown_site` tool. It needs REA installed. Without REA the tool isn't offered, and preflight's checklist names the fix. |
| "Run the Jarvis health check and fix whatever's wrong" | works | `python3 preflight.py` |

## Step 4: what to say, the X-ray

| Phrase | Status | Notes |
|---|---|---|
| reverse engineer igloo dot inc · tear down stripe.com · analyze the vercel site · how does igloo.inc do that scroll · what's linear.app built with · break down the stripe website · reverse engineer this site | works | Each one brings the teardown tools (tested phrase by phrase). "This site" means your open tab, which only a Mac can see. On the hub he asks for the address. |
| reverse engineer the Notes app on my Mac · take apart Obsidian · how is the Slack app built · inspect this zip in my downloads | works differently | The words are recognised, but on the hub he answers honestly with "I couldn't find X as an app or a site…" or "Taking apart a desktop app is the Mac Studio's job…", then asks for a site's address. Taking apart an app needs the app on the machine, and the hub is a Linux server. |
| open the full teardown · open the previous teardown of the Apple notes | works | `teardown_read` on the server. The reader panel is *page*. |
| give me a summary of the teardown · walk me through it | works | The server brings the teardown tools. The spoken walkthrough with a scrolling reader is *page*, using `/teardown/summary` from the bay. |
| "what the evidence can't show" section | works | It is part of the teardown note. |

## Step 4: the builder

| Phrase | Status | Notes |
|---|---|---|
| build me a notes app like Apple Notes · whip up a landing page for my bakery · I need a habit tracker · make me a pomodoro timer · put together a kanban board · design me a portfolio site | works | `mission_start`. Every phrase is tested end to end through `server.ask`. The build card in the dock is *page*. |
| open the app you built · open the notes app you built · open the last build | works | New tool `open_build`. It returns `link` and `link_label`, so the reply carries `links:[{href,label}]` and the page opens it. It picks the build whose name matches the words you said. Builds survive a restart because they are read from `data/missions/*/build.json`. |
| reverse engineer igloo dot inc and build me my own version · clone stripe.com · recreate the Notes app | works | The teardown runs with `build_after`, and the build starts from that teardown's blueprint. "Recreate the Notes app" is an app, so it is Mac-only, as above. |
| build my own version of that | works | `mission_start` now takes `from_teardown`, plus an optional `teardown` site name resolved with `pick_note`. The build uses the latest (or named) teardown's blueprint: the techniques only, with no copied code, assets, text or branding. |
| A run that times out ships what was written | works | This is the same mission behaviour as V8.1. |

## Step 5: the senses (*page*)

| Item | Status | Notes |
|---|---|---|
| EYES ("Look at me.", "What do you think of this shirt?", "What am I holding?", nod for yes, "no Jarvis, I need to do something important") | *page* | Frames go to the household vision model (`vision`), never to an outside key. |
| HOLO hand gestures | *page* | Runs inside the browser (vendored MediaPipe with its telemetry shim). |
| WATCH ("what do you think of this?", "research this") | *page* | Screen frames go to the household vision model. |
| FOCUS ("thirty minutes on this", "Give me 15 seconds", "it's okay, I'm researching", "lock on this tab", "keep me accountable, sergeant") | *page* | "Which tab are you in" and the desktop card are Mac-only, as in V8.1. |
| The ear: "Listening mode activated." | *page* | |
| **"try on fable"** and **"back to default"** | works | New tool `switch_brain` (guide_link). Fable is on the brain shelf as `claude-fable-5-2` (Fable 5.2 since 1.1.0) at api.anthropic.com, with `"api_key": "same-as:claude"`, so **one Anthropic key covers both** and the shared key is never written back to disk. The switch is per person, pinged first, and confirmed in the new brain's own words. It refuses politely when cloud brains are off (`network.models_lan_only`) or when there's no key. |
| **"switch to <language>"** and **"Back to English"** | works | New tool `set_language` (lang_link). The choice is per person, with a household default. Every reply is told the language through a system hook. The set phrases are V8.1's own 16-language table. For the page's fixed lines, see the API below. |

## Step 6: reflexes

| Item | Status | Notes |
|---|---|---|
| Jev from typesafe.ai, with its key | works differently | The reflexes run on the household reflex model (Qwen3-1.7B on OFFICE-MAC, `reflex.url`). Nothing goes to TypeSafe, and no key is needed. |
| VAULT: "vault has it · 97% · 3 notes lit" | works | The recall reflex now stores its last verdict per person. New route `GET /reflex/last?person=` returns `{covered, confidence, notes[], question, ts}`, or `{covered:null}` before any verdict. The banner itself is *page*. |
| STREAMING bars, STAKES amber row | *page* | Uses `/reflex/prepass` and `/reflex/judge`. The stakes gate is enforced on the server as well: send, spend, delete and secure always ask first. |
| "fold the reflexes" · "open the reflexes" | *page* | |
| "what did your reflexes cost today" | works | It brings `reflex_status`. The cost is zero, because the model is local. |

## Step 7: the other layers

| Phrase | Status | Notes |
|---|---|---|
| "Set up my phone line, here's my Retell key" | works differently | The key never goes in chat: use `install.sh --keys`, then `python3 setup_phone.py`. The self-hosted Asterisk line is the other choice (`telephony.provider`). |
| "Jarvis, call [a business] at [number] and book [thing] for [time]." | works | `phone_call` (risk *spend*, so it asks first). |
| "Set up my Google line" | works | Say "connect my Google account". |
| "help me set up the Claude Chrome extension" | intentionally off | Not needed on the hub. The Google consent runs in your own browser. |
| "Set up Telegram for my Jarvis" | works | Set the bot token, then say "pocket code". |
| **"Put my name in"** | works | `set_names`. See Step 2. |
| "Where do I click to schedule this email?" | works | `computer_show_me` (screen takeover). |
| "Take over and open my settings" | works | `computer_takeover` (risk *secure*, so it asks first). |
| **"hand me back the screen"** | works | It is now among the screen-tool words, and the `computer_stop` description names it. The page's Esc and stop button stay as they are. |

## Step 7: in your pocket

| Phrase | Status | Notes |
|---|---|---|
| "Text me the summary" | works | `text_me` (Telegram). |
| "voice on" in Telegram | works | `telegram_link.wants_voice`. The voice notes are spoken by the hub's own voice. |
| **"Give me a reminder call at 4:30 to call Dana"** | works | `remind_me` channel `call`. The **time parser now reads spoken times**: "4:30" means the next 4:30 (a bare 1 to 6 means pm first), "9 tomorrow", "monday 8", "tonight at 7", "noon", "in two hours", "half an hour". A time it can't read is refused rather than guessed. |
| **"Send me a reminder text at 9 tomorrow"** | works | `remind_me` channel `text`. It is due at 09:00 tomorrow whether the page is open or closed. |
| **"Call me when it's done"** | works | New tool `call_when_done`. It stays armed for two hours, and the phone line's card hook rings when the job lands. |
| **"Only ring me if something urgent comes up"** · **"Stop calling me"** | works | New tool `urgent_line(on)`. It rings at most once every 10 minutes. |
| **"Call me with the briefing every morning at 8"** · **"Stop the briefing calls"** | works | New tool `briefing_calls(at / off / now)`. |
| The hotline | taken out | Retell's line only makes calls. To ring Jarvis yourself, use a line of your own (Asterisk). |
| All the phone extras | works, conditionally | They are offered only when a phone line is set up (Retell, or the Asterisk line) **and** your cell number is on file. Otherwise they aren't offered and he says so. |

## Step 8: local voice and local brains

| Phrase | Status | Notes |
|---|---|---|
| "Set up my Jarvis local voice" | works | `python3 setup_voice.py --install` on the Mac Studio (VoiceStudio). |
| "Use your local voice" · "back to your usual voice" · "switch to your Daniel voice" | works (*page* plus `voice_studio_use`) | |
| **"switch to your local brain"** | works differently | Every brain on the hub except Claude and Fable is already local, so this means the household default (the network brain, gpu-box). |
| **"switch to gemma 4"** | works | It goes to the `gemma4` brain on the shelf (`http://192.168.1.6:8001/v1`, model `gemma4-12b`, as in the guide). **Check the address**: preflight warns if nothing serves it there. |
| **"Back to your usual brain"** | works differently | In V8.1 this returns to Claude. On the hub it returns to the household default (`boot_brain`, the network brain), because Claude is optional here. |
| **"what brain are you on?"** | works, once a server fix is applied | New tool `brain_status`. It needs the one-line `server.py` fix below. Without it, a "what…?" question that no note matches goes to the web search before any tool is offered. |
| Every refresh starts on Claude | works differently | Every restart starts on `boot_brain`, and each person's choice lasts until the next restart. |

## Step 9

Nothing to do on the server.

---

## The language API (for the page)

```
GET  /api/lang?person=Sam         -> {code, name, default, spoken[], person}
POST /lang      {lang, person}     -> {code, name, default, spoken[], person, line}     404 {error} for an unknown language
POST /api/lang  {lang, person}     -> same as /lang          (add "everyone": true to set the household default)
POST /xlate     {text, person}     -> {text}                 a fixed English line in that person's language
```

These are V8.1's shapes with a `person` field added. `lang` takes the language's English name, its own name ("français", "deutsch") or the two-letter code. `/xlate` uses the household brain and caches each line (`data/jarvis-xlate.json`). In English mode it returns the line untouched, and if the brain doesn't answer, the line stays in English. The reply to a chat turn is already in the person's language, so the page only needs `/xlate` for its own fixed lines.

## The server.py changes for the parent

1. Load the two new modules:
   ```python
   TOOL_MODULES = ("ha", "googlelink", "bay_adapter", "assist_link", "persona_link", "notify_link", "mcp_link", "guide_link", "lang_link",
   ```
2. Stop sending a question meant for a tool to the web first (inside `ask`, THE WEB part 1):
   ```python
           elif web_mod.searxng_url(cfg) and (WEB_RE.search(question) or (not ids and LOOKUP_RE.search(question)
                                                                         and not (tools_mod and tools_mod.wanted_groups(question)))):
   ```
   Without it, "what brain are you on?", "what am I waiting on?" and similar questions go to SearXNG when no note matches, and no tool is ever offered. Questions that say "search online", "look it up" or ask about the weather still go straight to the web.
