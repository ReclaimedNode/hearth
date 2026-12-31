# Hearth

*Home's Ever-Attentive Resident Tech Helper.*

A private assistant for a household that you host yourself. It runs on one small Linux machine on your home network,
thinks with a language model you run yourself, and talks only to the machines you choose.

**New here? Start with the walkthrough: [`INSTALL.md`](INSTALL.md).** It gets one person from nothing to a working
Hearth in about half an hour.

**Version:** see [`VERSION`](VERSION). **What changed:** see [`CHANGELOG.md`](CHANGELOG.md).

## Key features

**Yours, and private**
- Runs on your own hardware with your own models: llama.cpp, vLLM, Ollama, oMLX or any OpenAI-compatible server. A
  cloud model (Claude) is optional and off until you add a key.
- Nothing leaves your network unless you switch it on. Every outside connection goes through one checked, logged gate,
  and a self-test fails if the code gains a new one.
- Anything that sends, spends, deletes or changes security asks first.
- Python 3 standard library only. No package manager, no containers, no account with anyone.
- **No server?** The same hub runs inside [Hearth for Mac](https://github.com/ReclaimedNode/hearth-mac-updates), for one person on one Mac (Apple silicon).

**A second brain for your notes**
- Your markdown notes as a 3D galaxy you can fly through, with an assistant beside it that answers from them, and
  from the web through your own SearXNG (or a free Firecrawl key, or Wikipedia) if you allow it.
- "Remember that ..." files new notes, promises become open loops, and people are remembered.
- Voice in and out with your own speech servers, or the browser's voice when you have none.

**For the whole family**
- One sign-in, and a private Hearth for each person with their own notes, memory and conversations.
- Children's limits set by a parent: what a child's Hearth may control, search, send or spend.
- Master accounts that can add, rename and remove people, reset passwords and sign out devices.
- Each person is addressed their own way: sir, ma'am, by name, or with no title.

**Reaches you where you are**
- **Phone line:** one family number on your own Asterisk, with a personal code for each person. Hearth places and
  takes calls, summarizes them, and records only when asked (and says so).
- **Texts (optional, an alternative to the app):** iMessage through a Mac. Hearth sends after a yes; family members text their own Hearth back.
- **iPhone and iPad app:** a versioned API (`/api/v1`), a sign-in for each device, answers that appear while they are
  written, and notifications through Apple with your own push key.
- **From outside the house:** only through Cloudflare Access, with its signed token checked on every request.

**Runs the house and your apps**
- Home Assistant: lights, switches, locks, sensors, reminders to your phones.
- Google (Gmail, Calendar, Sheets, Docs, Drive) with your own OAuth client; other apps over MCP.
- Screen takeover on paired computers, with a vision model you run.

**Makes things**
- **The Workshop:** "build me a mechanical watch movement". A live 3D model you change by talking, pull apart with
  hand gestures, and export for 3D printing.
- **The Bench:** "design me a box with a lid that fits". Real parts for a 3D printer, that can be pulled apart, changed by
  talking and saved as 3MF.
- **The Lab:** "simulate a double pendulum". A working simulation with sliders and live numbers, written while you
  watch, that you change by talking.
- **The Team:** "put the team on ...". A boss and specialists research the web and report back.
- **The Studio:** "make me a 20 second ad". A finished, narrated video rendered on your server.

**Looks after itself**
- "Hearth, update yourself": pulls the new version, checks itself, and puts the old one back if anything fails.
- `preflight.py`: one command that checks every part and says what is wrong in plain words.

## Requirements

The full list, with what each piece does, its exact requirements and examples of where to get it:
[`REQUIREMENTS.md`](REQUIREMENTS.md). In short:

**The hub VM** (runs Hearth itself; models run elsewhere)
| | Minimum (one person) | Recommended (a family + phone line) |
|---|---|---|
| OS | Debian 13 or Ubuntu Server 24.04 / 26.04 | same |
| CPU | 2 vCPU | 4 vCPU |
| RAM | 4 GB | 8 GB (each family member runs their own Hearth; installs and self-tests peak around 4 GB) |
| Disk | 32 GB | 128 GB (to be safe for call recordings, kept 30 days, plus the voice cache and the self-test browser) |
| Network | a fixed LAN address | same |

Python 3 comes with both distros; everything else the installer adds with apt/npm only when you ask for it.

**A language model on your network** (required): any OpenAI-compatible server you run yourself — llama.cpp
(`llama-server`), vLLM, oMLX, Ollama — on a Mac or a GPU box. A 12B–30B model is a good start. Cloud models
(Claude) are optional and off unless you add a key.

**Needed for some features**
| Feature | You need |
|---|---|
| The microphone in the browser | https: the installer can set up Tailscale or a Cloudflare Tunnel (`--reach`), or use your own reverse proxy with a certificate |
| The main 3D page | `sudo ./deploy/install.sh --vendor` once (downloads three.js and friends from npm, pinned and checked) |
| Family sign-in (more than one person) | nothing extra: SQLite files on the hub; or PostgreSQL (installed on the hub by the installer, or your own 14+) |
| Voice (speaking) | the installer can put Kokoro on the hub (`--with-local-voice`); or any OpenAI-style speech server: Speaches, Kokoro-FastAPI, mlx-audio; otherwise the phone's or browser's own voice |
| Hearing (the page's microphone, voice notes, calls) | any OpenAI-style transcription server (e.g. Speaches, mlx-audio) or Whisper on the hub (`--with-local-ears`); the phone apps use the phone's own dictation |
| Phone line | a SIP carrier number (e.g. Telnyx) and Asterisk (the installer adds it); your router must let the call audio through (see the phone page in `deploy/sections/`) |
| Notifications in the Hearth apps | a push-relay token from the apps' publisher (`setup.sh app --relay`), or your own Apple/Firebase keys if you publish your own build |
| Texts (iMessage; optional, an alternative to the app) | a Mac that stays on, signed in to Messages with Hearth's own Apple ID, Homebrew Python (`brew install python`) |
| House control | Home Assistant and a long-lived access token |
| Google (Gmail, Calendar…) | your own Google Cloud OAuth client (Desktop app) |
| Screen takeover | a vision model (e.g. UI-TARS) and the hands agent on each computer |
| The Workshop (live 3D builds) | `sudo ./deploy/install.sh --vendor` once; a capable model on your network (27B+ is a sensible floor); a brain that sees, for pictures on the bench |
| Gesture control, HOLO | a webcam; Chrome or Edge with hardware acceleration on; https (as for the microphone) |
| "Hearth, update yourself" (1.7.0) | the git clone and its deploy key; `sudo ./deploy/install.sh --self-update` once (`deploy/sections/UPDATE.md`) |
| Masters; changing the family on the Settings page (1.10.0) | a family install and the git clone; `sudo ./deploy/setup.sh family --master NAME --page-changes on` once (`deploy/sections/FAMILY.md`) |
| The Team | nothing new: your brain and SearXNG (on the hub with `--with-search`, or yours in `web.searxng_url`) |
| The Studio (videos) | `sudo ./deploy/install.sh --with-studio` (ffmpeg, HyperFrames + GSAP pinned); Node 22+, Chrome or Chromium; a speech server for narration |

## Install, in short
```
tar xzf hearth-linux-<version>.tar.gz && cd knowledge-galaxy      # or: git clone this repo && cd hearth
sudo ./deploy/install.sh --with-chromium --vendor
sudo ./deploy/install.sh --model         # point it at your model server: asks the address, lists its models, tries one
sudo ./deploy/install.sh --keys          # type in your keys and settings (hidden input; Enter skips)
```
A family: `sudo ./deploy/install.sh --family "Name:adult,Name:adult,Name:child" --family-name YourFamily`.
Upgrading is the same command; your `config.json`, notes, voice cache and logs are kept. The installer ends by running
`preflight.py`, which must end with `0 fail`.

The walkthrough is [`INSTALL.md`](INSTALL.md) (start there). More detail is in [`deploy/`](deploy): `INSTALL-LINUX.md`
(the reverse proxy and DNS, worked through), `TOOLS-SETUP.md`, `MODELS.md`,
`NETWORK-AUDIT.md`, the `sections/` pages (family, phone, texts, makers…) and `GALAXY-DETAILS.md` (how the galaxy works).

## What is NOT in this repo
Your settings and data never belong here, and `.gitignore` blocks them: `config.json` (keys, tokens, passwords),
`data/`, `logs/`, call recordings, the voice cache, family accounts. They live only on your VM under `/opt/`.
`deploy/config.hub.json` is a template: every secret in it is a `PUT-…-HERE` placeholder and the names, numbers and
addresses are examples.

## Tests
`python3 preflight.py` on the hub runs everything; each `tests/test_section_*.py` also runs on its own.
`tests/test_panels_v81.py` drives the real page in Playwright (optional).

## License
The parts written for this project are under the Apache License 2.0: see [`LICENSE`](LICENSE) and [`NOTICE`](NOTICE).
The packages it started from (see Credits) remain their author's work, and bundled libraries keep their own licenses
([`THIRD-PARTY.md`](THIRD-PARTY.md)).

## Credits
Hearth started from Zubair Trabzada's Jarvis, from his AI Workshop community (skool.com/aiworkshop), which was made for
one person on a Mac. This project was created with his work as its base and turns it into a server for a household.

- **From his brain-jarvis packages (V8.1 to V8.3):** the idea and the design of the main page, the galaxy of notes, the
  voice assistant on it, the Workshop, gesture control, website teardowns, missions, the focus timer, the reflex panel
  and the phone calls. Up to 2.1.3 this project shipped his files with changes; since then they have been written again
  for this project, after his design. A few of the server's files began as his too; THIRD-PARTY.md names them.
- **Written for this project:** the server and its tools, the family sign-in and the Settings page, a private Hearth for
  each person, the installer, updates and self-tests, the outside door, the phone line and texts setup, the app's API,
  local models and the brain shelf, Home Assistant per person, history and lists.

Bundled third-party files, and what came from where, are listed with licenses in [`THIRD-PARTY.md`](THIRD-PARTY.md).
