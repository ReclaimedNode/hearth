# What Hearth needs: every piece, what it does, and where to get it

Hearth is a hub: a small program on a Linux machine that your phones, tablets and browsers talk to. It connects to
the pieces below. Only the first two are required; everything else is optional and can be added later, one at a time.
The self-check (`preflight.py`) and the setup checklist on the page only ask about a piece once you turn it on.

## The fewest pieces (1.23.0)

You bring **two things**: the hub machine (1) and a brain (2), which can be just a cloud API key (piece 2). Pick a brain whose model also reads pictures (for
example Gemma 3 or 4, or Qwen-VL) and seeing (3) comes with it. The installer asks once, on the first install, whether
to put these **on the hub itself**, so they are not separate projects:

| Asked by the installer | What it sets up on the hub | Instead of |
|---|---|---|
| Speaking and listening on this machine? | Kokoro (voice) and Whisper (ears) on the hub's CPU | speech servers (5) and (6) |
| Web search? | SearXNG in Docker, reachable only by the hub (`--with-search`) | your own SearXNG (7) |
| How will people reach Hearth? | Tailscale, or a Cloudflare Tunnel: HTTPS and away from home, no router ports (`--reach`) | a reverse proxy (4) and (8) |
| Where should the family's data live? | SQLite files on the hub, or PostgreSQL installed on the hub (`--family-db`) | your own PostgreSQL (9) |

The phone apps use the phone's own dictation either way. Notifications (10) need only a relay token. The hub also
announces itself on the home network (Bonjour, `_hearth._tcp`), so the apps can find it without typing an address
(`--no-discovery` turns that off). Say no to any question and use your own server instead; the sections
below say exactly what each one must offer. `--no-questions` installs without asking.

## At a glance

| # | Piece | Required? | What it does | Examples of where to get it |
|---|---|---|---|---|
| 1 | The hub machine | **Yes** | Runs Hearth itself | a VM on Proxmox/VirtualBox/Hyper-V, a mini PC, a spare computer |
| 2 | A brain (language model) | **Yes** | Thinks, answers, uses tools | Ollama, llama.cpp, vLLM, LM Studio, oMLX; or Claude (cloud) |
| 3 | Seeing (a brain that reads pictures) | No | Answers about photos you send | **the brain itself**, with a model that reads pictures; or Claude |
| 4 | HTTPS and a name | No, but needed for voice in a browser | Lets browsers use the microphone and camera | **installer:** Tailscale or Cloudflare Tunnel; or NPMplus, Caddy, Traefik + Let's Encrypt |
| 5 | Voice (text to speech) | No | Hearth speaks in its own voice | **installer:** Kokoro on the hub; or Speaches, Kokoro-FastAPI, mlx-audio |
| 6 | Ears (speech to text) | No | Hands-free talking on the page, voice notes, phone calls | **installer:** Whisper on the hub; or Speaches, mlx-audio |
| 7 | Web search | No | Answers from the web, with sources | **installer:** SearXNG on the hub; or your own SearXNG |
| 8 | Away from home | No | Reach Hearth from outside the house | **installer:** the same Tailscale or Cloudflare Tunnel as piece 4 (+ Cloudflare Access) |
| 9 | Family mode | No | A private Hearth for each person, one sign-in, limits for children | **installer:** SQLite on the hub, or PostgreSQL on the hub; or your own PostgreSQL |
| 10 | The phone apps and notifications | No | Hearth on iPhone, iPad and Android; alerts on the lock screen | Hearth app; a push-relay token |
| 11 | Home Assistant | No | Lights, locks, sensors, scenes | Home Assistant |
| 12 | Google | No | Gmail, Calendar, Drive, Docs, Sheets | a Google Cloud OAuth client |
| 13 | Telegram | No | Text Hearth from anywhere, voice notes | a Telegram bot token |
| 14 | A phone line | No | Call Hearth, and Hearth calls you | Retell (hosted), or Asterisk + a SIP number |
| 15 | Texting through iMessage | No, an alternative to the app | Text Hearth from Messages; Hearth texts people | a Mac that stays on (Apple households only) |
| 16 | Reflexes | No | Catches "done" claims no tool backs up; makes conversation mode snappier | a small model on llama.cpp |
| 17 | Makers: Workshop, Team, Studio | No | 3D builds, web research teams, short videos | installed by the installer |
| 18 | Builder and missions | No | Coding work done by an agent | OpenCode |
| 19 | Screen takeover | No | Hearth operates a Mac or PC screen for you | UI-TARS model + the Hearth Hands helper |
| 20 | Glowing lights | No | Lights glow while Hearth talks | Home Assistant with a dimmable or color light |
| 21 | Online apps (MCP) | No | Notion, Canva, Linear, GitHub and others | a sign-in per app |
| 22 | Gesture control, HOLO | No | Hand gestures in front of a webcam | a webcam and Chrome/Edge |

"Examples" are just that: anything that meets the requirement works. Hearth is not affiliated with any of them.

---

## 1. The hub machine (required)

**What it does.** Runs Hearth: the web page, the app API, the sign-in, memory, reminders and the connections to
everything below. It holds your notes and conversation history.

**Requirements**

| | Minimum (one person) | Comfortable (a family, a phone line) |
|---|---|---|
| Operating system | Debian 13, or Ubuntu Server 24.04 / 26.04 | same |
| CPU / RAM / disk | 2 vCPU, 4 GB, 32 GB | 4 vCPU, 8 GB, 128 GB |
| Software | Python 3.9 or newer (already on both systems; Hearth uses only its standard library), systemd, curl, git | same |
| Network | a fixed address on your home network; internet access to install, update and read the web | same |
| Ports | 4700 (the page and the apps), on your home network only | 4700, plus 4701+ inside the machine for each family member |

**Where to get one.** A virtual machine is ideal: Proxmox VE (proxmox.com), VirtualBox, Hyper-V, VMware, or a VM on a
NAS (TrueNAS, Unraid, Synology). A small mini PC or any spare computer that can run Debian or Ubuntu also works.
Hearth is meant for your home network: don't put the hub itself on the public internet (piece 8 is the safe way in).

## 2. A brain: the language model (required)

**What it does.** Everything Hearth says is written by a brain: answers, tool use (turning on lights, setting
reminders, searching), summaries. You can have several and switch between them ("switch to the Mac brain").

**Requirements**
- An **OpenAI-compatible chat API** (`/v1/chat/completions`, with a model list at `/v1/models`), reachable from the hub.
  Or Anthropic's Messages API (Claude).
- **Tool calls** (function calling) supported by the model and the server.
- About **32K tokens of context** or more.
- A **12B to 30B** model is a sensible start for a home; bigger is better at tools and long conversations.
- Cloud brains stay **off** unless you allow them (`network.models_lan_only: false`) and type a key. By default every
  brain must be on your own network.

**Where to get one: servers you run**

| Server | Runs on | Where |
|---|---|---|
| Ollama | Linux, Mac, Windows; CPU or GPU | ollama.com (OpenAI-compatible API on port 11434) |
| llama.cpp (`llama-server`) | Linux, Mac, Windows; CPU, NVIDIA, AMD, Apple | github.com/ggml-org/llama.cpp |
| vLLM | Linux with an NVIDIA (or AMD) GPU; fastest for several people at once | docs.vllm.ai |
| LM Studio | Mac, Windows, Linux desktop app with a server mode | lmstudio.ai |
| oMLX | Apple Silicon Macs | github.com/jundot/omlx |
| LiteLLM (optional, in front of the others) | anywhere | github.com/BerriAI/litellm: one address for many models, with fallbacks |

Models themselves come from Hugging Face (huggingface.co), or from the server's own catalogue (`ollama pull ...`).
Good starting families: Qwen, Gemma, Llama, Mistral, DeepSeek, in a size your hardware can hold.

Rough hardware for a 12B to 30B model (4-bit): an Apple Silicon Mac with 32 GB or more of memory, or an NVIDIA GPU
with 16 to 24 GB of memory. Smaller models run on less, with weaker answers.

**Where to get one: a cloud API key (no hardware).** For a home without a GPU or a big Mac this usually costs far
less than any hardware or rented GPU server: you pay only for what the family asks. The installer asks once where the
brain should be (or `sudo ./deploy/install.sh --model`) and offers:

| Service | Where the key comes from | Notes |
|---|---|---|
| Anthropic (Claude) | console.anthropic.com → API keys (add credit under Billing) | Hearth speaks Anthropic's own API |
| OpenAI | platform.openai.com → API keys (add credit under Billing) | |
| OpenRouter | openrouter.ai → Keys (add credit) | one key, many companies' models; type part of a name to find one |
| Any other OpenAI-style service | its own page | give its `https://` address; it must support tool calls |

The key is typed hidden, the service's models are listed, and one short question is tried before anything is saved.
Only the brain goes to the cloud: Hearth turns on `network.models_lan_only: false`, which opens model calls only.
Voice, hearing, search and your notes stay at home. What goes to the service is what you ask and the notes Hearth
needs to answer it. The app tells each person which outside services their messages may go to, and asks first.
Set a monthly spending limit on the service's billing page.

**How Hearth connects.** `sudo ./deploy/install.sh --model` asks: a server in your home (its address; it lists the
models and tests one) or a cloud key (above). For scripts: `--cloud anthropic|openai|openrouter|https://...`. By hand: `config.json` → `brains` → a name → `base_url` (ending in `/v1`), `model`, `api_key` (`none` if the
server has no key).

## 3. Seeing: a brain that reads pictures (optional)

**What it does.** Answers about a photo you send from the app, or a camera frame. **Usually not a separate piece:**
if your brain's model reads pictures, list that same brain here.

**Requirements.** A brain whose model accepts images in the OpenAI format (`image_url` parts), or Claude. List it in
`config.json` → `vision.brains`.

**Where to get one.** The servers in piece 2 with a vision model: for example Gemma 3 or 4, Qwen2.5-VL / Qwen3-VL,
Llama 3.2 Vision (Ollama, vLLM, LM Studio and oMLX all serve these).

## 4. HTTPS and a name (optional, but needed for voice in a browser)

**The installer can do this** (and piece 8 with it): it asks "How will people reach Hearth?" once.
- **Tailscale** (tailscale.com, free for a family): the hub joins your tailnet and `tailscale serve` gives it a real
  HTTPS name such as `hearth.your-tailnet.ts.net`. Works away from home too. Every phone and laptop installs the
  Tailscale app and signs in to the same tailnet. In the Tailscale admin page, turn on MagicDNS and HTTPS
  certificates. `sudo ./deploy/install.sh --reach tailscale`.
- **Cloudflare Tunnel** (a domain on Cloudflare): the hub connects out to Cloudflare, so nothing is opened on your
  router, and phones need no app. In Zero Trust → Networks → Tunnels, create a tunnel with a public hostname pointing
  to `http://localhost:4700`, and copy its token. The installer asks for the token as hidden input and keeps it in a
  root-only file. Then put **Cloudflare Access** in front (piece 8), or anyone can reach the sign-in page.
  `sudo ./deploy/install.sh --reach cloudflare`.
- Or your own reverse proxy, as below.

**What it does.** Browsers only allow the microphone and the camera on an `https://` page, so talking to Hearth from
a browser needs this. It also gives Hearth a friendly name, like `hearth.yourhome.example`. The phone apps don't need
it at home (they can use the plain address).

**Requirements**
- A **reverse proxy** on your network holding a certificate, forwarding to the hub on port 4700.
- A **certificate**. Let's Encrypt (letsencrypt.org) is free; with a DNS challenge the name doesn't have to be public.
- A **name** that resolves to the proxy on your home network (a local DNS record in your router, Pi-hole, AdGuard
  Home or Technitium).
- In `config.json` → `server`: `public_name` (that name) and `trusted_proxies` (the proxy's address).

**Where to get one.** NPMplus (github.com/ZoeyVid/NPMplus) or Nginx Proxy Manager (nginxproxymanager.com), both
with a web page and Let's Encrypt built in; Caddy (caddyserver.com), automatic certificates; Traefik (traefik.io).
A domain name from any registrar; Cloudflare (cloudflare.com) is a common choice because it also does piece 8.
Worked example: `deploy/INSTALL-LINUX.md`, sections 3 and 4.

## 5. Voice: text to speech (optional)

**The installer can do this:** yes to "A voice for Hearth on this machine?" (or `--with-local-voice`) installs Kokoro
(the kokoro-onnx package and its model, about 350 MB, checked by SHA-256) in `/opt/hearth-local`. Hearth then speaks
on the hub's CPU (`kind: "kokoro-local"`) with no server. On 2 CPU cores a 4.6-second sentence takes about 3.6 seconds
to make; 4 or more cores are faster, and lines it has said before come from a cache. If you already have a speech
server, it stays the default (`boot_voice`), and Kokoro is added as the "local" voice.

**What it does.** Hearth speaks its answers in its own voice: on the page, in Telegram voice notes, on the phone line,
and as "Read answers aloud" in the apps. Without it, the apps and the page use the phone's or browser's own voice,
and everything else works.

**Requirements (exactly what Hearth supports today)**
- **Any OpenAI-style speech server** (`kind: "openai"`, since 1.22.0): it must answer `GET /v1/models` and
  `POST /v1/audio/speech` with `response_format: "wav"`. Runs on Linux, so no Mac is needed. A CPU is enough
  for Kokoro (about 82 million parameters); an NVIDIA GPU makes it faster.
- **mlx-audio's server** (`mlx_audio.server`, `kind: "mlx-audio"`) on an **Apple Silicon Mac**, with a speech model
  such as `mlx-community/Kokoro-82M-bf16`. Hearth asks it to load the model, then calls `/v1/audio/speech`.
- **VoiceStudio**, for a cloned voice (Apple Silicon Mac only: `python3 setup_voice.py --install`).
- **macOS `say`**, only when the hub itself runs on a Mac.

**Where to get it.**
- Speaches: github.com/speaches-ai/speaches (Docker, CPU or NVIDIA GPU). It also does piece 6, so one container
  can be both Hearth's voice and its ears. Download a voice model once, for example
  `speaches-ai/Kokoro-82M-v1.0-ONNX`.
- Kokoro-FastAPI: github.com/remsky/Kokoro-FastAPI (Docker, CPU or NVIDIA GPU images). Its model name is `kokoro`.
- mlx-audio: github.com/Blaizzy/mlx-audio (`pip install mlx-audio`, then
  `mlx_audio.server --host 0.0.0.0 --port 8000`).
- Kokoro voices (all three use them): huggingface.co/hexgrad/Kokoro-82M. `bm_george` is a British man's voice,
  `af_heart` an American woman's.

**How Hearth connects.** `config.json` → `profiles.network.voice`. Example for Speaches on another machine:

```json
"voice": {"kind": "openai", "url": "http://192.168.1.50:8000",
          "model_id": "speaches-ai/Kokoro-82M-v1.0-ONNX", "voice_id": "bm_george"}
```

For Kokoro-FastAPI use `"model_id": "kokoro"` and its port (8880 by default). For mlx-audio use
`"kind": "mlx-audio"`. Add `"api_key": "..."` only if your server was started with one. Empty `url` = no voice
server; the phones and browsers use their own voice.

## 6. Ears: speech to text (optional)

**What it does.** Turns speech into text for the page's microphone and hands-free conversation mode, Telegram voice
notes, and the phone line. The **phone apps don't need it**: their talk button uses the phone's own dictation.

**Requirements: one of**
- **Any server with the OpenAI transcription API** (`/v1/audio/transcriptions`) on your network (`backend: "openai"`).
- **Whisper on the hub itself** (`sudo ./deploy/install.sh --with-local-ears`): faster-whisper and two Whisper models
  are installed on the hub. It needs more CPU and memory there (use the "comfortable" size from piece 1).

**Where to get it.** Speaches (github.com/speaches-ai/speaches): Docker, CPU or NVIDIA GPU, uses faster-whisper.
mlx-audio (piece 5) on an Apple Silicon Mac, with Parakeet or Whisper. Browsers' own speech recognition is never
used: it sends your audio to a cloud.

**How Hearth connects.** `config.json` → `profiles.network.hearing`: `backend`, `url`, `model`, `language`.

## 7. Web search (optional)

**The installer can do this:** yes to "Set up web search on this machine?" (or `--with-search`) runs SearXNG in Docker
(`docker.io`, image `searxng/searxng`) on `127.0.0.1:8888`, with JSON turned on, and sets `web.searxng_url`. Only the
hub can reach it.

**What it does.** Lets Hearth search the web and answer with sources ("what time does the pharmacy close?"), and lets
the Team research a topic. Pages are read by the hub; your brains stay on your network.

**Requirements.** A **SearXNG** server on your network with `json` added under `search.formats` in its
`settings.yml` (Hearth asks for JSON results; without it SearXNG answers 403).

**Where to get it.** SearXNG: docs.searxng.org (Docker image `searxng/searxng`). Set `web.searxng_url` in
`config.json`, or answer the question during `install.sh --model`.

**Without a server.** Settings, Connections, Web search also takes a free key from Firecrawl (firecrawl.dev; for adults, and what is searched for goes to them), or a tick for Wikipedia only.
The weather needs neither: it is MET Norway's forecast.

## 8. Away from home (optional)

Tailscale or a Cloudflare Tunnel from piece 4 already gives a way in from outside. With a tunnel, add Cloudflare
Access as below. With Tailscale, only devices signed in to your tailnet get in, so Access isn't needed.

**What it does.** Lets phones and browsers reach Hearth from outside the house, without opening the hub to the
internet. Cloudflare checks who you are first (an email code, or a service token the phone apps collect at home).

**Requirements.** A domain on Cloudflare, a Cloudflare Zero Trust account with an Access application in front of
Hearth's name, and `sudo ./deploy/install.sh --outside`. In family mode each person also signs in with their own
passphrase. Full steps: `deploy/sections/OUTSIDE.md`.

**Where to get it.** cloudflare.com (domain and DNS), one.dash.cloudflare.com (Zero Trust, Access).

## 9. Family mode (optional)

**What it does.** One sign-in page; behind it a private Hearth for each person (own notes, memory, history), shared
family notes, and limits for children (which brains and tools they may use).

**Requirements: one of** (with no database in `config.json`, the installer asks which; or `--family-db`)
- **SQLite files on the hub** (`--family-db sqlite`, 1.23.0): nothing to install. Accounts and sign-ins are in a file
  only the sign-in page can open. Family notes, limits and forms of address are in a second file that grown-ups' Hearth
  may change and children's may only read. Linux file permissions (ACLs, the `acl` package) enforce this.
  Everyone's Hearth lives on this hub.
- **PostgreSQL installed on the hub** (`--family-db here`): the installer runs `apt install postgresql` (listening on
  127.0.0.1 only), makes a login with a long random password, and copies the hub's memory in. Choose this, or your
  own server, if you want a standby copy of Hearth, or a person's Hearth moved onto their own computer: those need a
  database reachable over the network.
- **Your own PostgreSQL** (`--family-db existing`; version 14 or newer, tested with 17) with a login for Hearth that is
  allowed to create databases. The installer makes each person's database and login with long random passwords.

Then: `sudo ./deploy/install.sh --family "Sam:adult,Riley:adult,Casey:child" --family-name Yours`. A family that ran
without a database before 1.23.0 keeps working as it was. `sudo ./deploy/setup.sh family --family-db sqlite` moves it
to SQLite, carrying over every sign-in and setting. Full steps: `deploy/sections/FAMILY.md`.

**Where to get it.** postgresql.org, or the official Docker image `postgres:17`; most NAS app stores (TrueNAS,
Unraid, Synology) offer it too.

## 10. The phone apps and notifications (optional)

**What it does.** Hearth on iPhone, iPad and Android: chat, talk, pictures, location, widgets, Siri ("Ask Hearth") on
Apple devices. Notifications put reminders, timers and answers you didn't wait for on the lock screen.

**Requirements**
- The **app**: Hearth from the App Store (iPhone and iPad) or Google Play (Android), once published. The hub side is
  built in (`/api/v1`); nothing to install on the hub.
- For **notifications**, one of:
  - **A push-relay token** from the app's publisher (Reclaimed Node): `sudo ./deploy/setup.sh app --relay <address>
    <token>`. The relay is told only which phone and which message is waiting, never the words; the phone fetches
    the words from your hub.
  - **Your own Apple and Google keys**, only if you build and publish your own copy of the apps (an Apple developer
    account, developer.apple.com; a Firebase project, console.firebase.google.com).
- Without notifications, the apps still work; answers appear when you open them.

Details: `deploy/sections/APP.md`.

## 11. Home Assistant (optional)

**What it does.** Lights, switches, locks, the thermostat, sensors and scenes, by voice or text. Locks, doors, the
garage and the alarm always ask "shall I?" first.

**Requirements.** Home Assistant reachable from the hub, and a **long-lived access token** (in Home Assistant: your
profile → Security → Long-lived access tokens). `sudo ./deploy/install.sh --keys-only ha`.

**Where to get it.** home-assistant.io (Home Assistant OS on a Raspberry Pi, a mini PC, or a VM).

## 12. Google (optional)

**What it does.** Reads and writes Gmail, Calendar, Drive, Docs and Sheets for the person who signs in.

**Requirements.** An **OAuth client** of type *Desktop app* (Client ID and Client Secret) from a Google Cloud project with the Gmail,
Calendar, Drive, Docs and Sheets APIs turned on; then each person signs in once from the page.
`sudo ./deploy/install.sh --keys-only google`. Steps: `deploy/TOOLS-SETUP.md`, "Google".

**Where to get it.** console.cloud.google.com (APIs & Services → Credentials).

## 13. Telegram (optional)

**What it does.** Text Hearth from anywhere, send voice notes, receive reminders and documents.

**Requirements.** A Telegram bot token: in Telegram, message **@BotFather** → `/newbot`. Free.

## 14. A phone line (optional)

**What it does.** Call Hearth on a real phone number, and Hearth can call you.

**Requirements: one of**
- **Retell** (hosted, quickest): an API key, a number and agents from retellai.com (a paid service).
  Steps: `deploy/TOOLS-SETUP.md`, "Phone calls, option 1".
- **Your own line with Asterisk** (installed on the hub by `sudo deploy/phone/install-asterisk.sh`) plus a phone number
  from a **SIP carrier** (for example Telnyx, Twilio Elastic SIP Trunking, VoIP.ms). Needs ears (piece 6) and a voice
  (piece 5) for natural calls. Steps: `deploy/sections/E.md`.

## 15. Texting through iMessage (optional: an alternative to the app)

Most households don't need this: the Hearth app does the same job, with notifications for reminders and no extra
machine. Set it up only if someone would rather text Hearth than use the app, if you want to reach it from places the
app isn't (an Apple Watch or CarPlay, through Messages), or if Hearth should text people who don't have the app
("text Riley the garage is open"). It works only for Apple households.

**What it does.** Text Hearth from Messages on an iPhone, like texting a person. Hearth can also send texts (always
after a yes) and send reminders as texts.

**Requirements.** A Mac that stays on, signed in to Messages with its own Apple ID, with Homebrew's Python
(`brew install python`; brew.sh). Steps: `deploy/sections/TEXTS.md`.

## 16. Reflexes (optional)

**What it does.** A very small, fast model answers yes/no questions for Hearth: it stops Hearth claiming it did
something no tool did, warns when your notes don't actually answer a question, and tells conversation mode whether
you were talking to Hearth and whether you'd finished. If it's slow or off, Hearth carries on without it.

**Requirements.** An OpenAI-compatible server with a small model (for example Gemma 4 E2B QAT) answering within about
half a second, with grammar and logprobs, and without a drafter (MTP). `config.json` → `reflex.url`, `reflex.model`; `reflex.ask`
is `"together"` (all questions in one request) or `"apart"`.

**Where to get it.** llama.cpp: `llama-server -hf unsloth/gemma-4-E2B-it-qat-GGUF:UD-Q4_K_XL --alias reflex
--host 0.0.0.0 --port 8002 --jinja -ngl 99 -np 4 -c 16384`. Steps: `deploy/TOOLS-SETUP.md`, "Reflexes".

## 17. Makers: the Workshop, the Team, the Studio (optional)

**What they do.** The Workshop builds live 3D models ("build me a mechanical watch movement"); the Team researches a
topic on the web with several brains; the Studio makes short videos from one sentence.

**Requirements**
- Workshop: `sudo ./deploy/install.sh --vendor` (downloads the 3D libraries once, at pinned versions). Builds on
  your own brain: a capable one (27B or larger is a sensible floor), and one that sees for pictures on the bench. Optional studio photos use an OpenAI API key (cloud, a few cents a picture; platform.openai.com).
- Team: web search (piece 7).
- Studio: `sudo ./deploy/install.sh --with-studio --with-builders --with-chromium` (ffmpeg, fonts, HyperFrames and
  GSAP at pinned versions); needs Node.js 22 or newer and Chrome/Chromium.

Steps: `deploy/sections/MAKERS.md`.

## 18. Builder and missions (optional)

**What it does.** Hands coding jobs to an agent that writes and tests code in a sandbox folder.

**Requirements.** OpenCode (`sudo ./deploy/install.sh --with-builders`, or `npm install -g opencode-ai`), Node.js 22
or newer, and a capable brain. Website teardowns also need Chrome. Steps: `deploy/TOOLS-SETUP.md`, "Missions".

## 19. Screen takeover (optional)

**What it does.** "Take the wheel": Hearth looks at a paired Mac or Windows PC's screen and clicks and types to do a
task, asking before anything that sends, buys or deletes.

**Requirements**
- A **screen model**: UI-TARS-1.5-7B, served by a vision-capable server (for example oMLX on an Apple Silicon Mac,
  `mlx-community/UI-TARS-1.5-7B-8bit`, about 9 GB).
- The small **Hearth Hands** helper on each computer (page → Tools → Computers → Download, then pair).

Steps: `deploy/TOOLS-SETUP.md`, "Screen takeover".

## 20. Glowing lights (optional)

**What it does.** The lights you choose glow while Hearth is talking, in the color of your orb, then go back to how they were.

**Requirements.** Home Assistant with at least one light that dims or has color. Hue lights work through it.

## 21. Online apps over MCP (optional)

**What it does.** Lets Hearth use online services that offer MCP: Notion, Canva, Linear, GitHub, Stripe, Hugging Face,
and Home Assistant's own tools.

**Requirements.** Say "connect Notion" (or another app) and approve the sign-in it shows. GitHub, Stripe and Hugging
Face take a token instead (`config.json` → `mcp.servers.<name>.token`). Steps: `deploy/TOOLS-SETUP.md`, "Apps".

## 22. Gesture control and HOLO (optional)

**What it does.** Control the page and the Workshop with hand gestures in front of a webcam.

**Requirements.** A webcam; Chrome or Edge with hardware acceleration on; https (piece 4).

---

## What leaves your network

By default nothing but web pages Hearth reads (piece 7) and the services you turn on yourself. Every outside
connection the hub makes is checked and written to `logs/outbound.log`; the full list, piece by piece, is in
`deploy/NETWORK-AUDIT.md`.
