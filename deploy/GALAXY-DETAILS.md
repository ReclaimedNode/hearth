# Knowledge Galaxy

A 3D galaxy of markdown notes with a brain you can talk to. Python 3 standard library only, no npm, no build step.

```
knowledge-galaxy/
  notes/                  your .md files (sub-folder = group / colour)
  build.py                indexer -> viewer/graph-data.js + brain-index.json
  server.py               serves viewer/ only, plus POST /chat, POST /reset, GET /api/people
  config.json             brain + server settings (project root, never served)
  viewer/index.html       the galaxy
  viewer/graph-data.js    generated
  brain-index.json        generated, fuller note text for retrieval (never served)
  deploy/knowledge-galaxy.service   systemd unit for a Linux machine
```

## Run it

```
python3 build.py          # re-run whenever notes change; the server picks up the new index on its own
python3 server.py         # http://127.0.0.1:4700
```

## Two modes, LAN only

`config.json` → `profiles` has exactly two entries. Each browser picks one (the header chip, or say
"switch to local mode" / "switch to network mode"); `mode` is the default.

| mode | runs on | brain (an example) | voice (an example) |
|---|---|---|---|
| `local` | the machine running server.py, `127.0.0.1` only (enforced) | a model server on this machine, `127.0.0.1:8000` | Kokoro on :8881 when you add it; until then the browser's on-device voice |
| `network` | other servers on the LAN | a model server on another computer | a speech server with Kokoro, voice `bm_george` |

To add a model, edit that profile's `brain` or `voice` block and restart. `extra_body` is per brain because each server
spells "don't think" differently: vLLM/DeepSeek uses `{"reasoning_effort": "none"}`, oMLX/Qwen needs
`{"chat_template_kwargs": {"enable_thinking": false}}` (with `reasoning_effort` alone it still thought for 8 s).

**No model ever leaves the local network** (`languard.py`). Hearth may read the web (see *The web* below); models may not:
- server.py refuses to start if any URL resolves outside 127/8, 10/8, 172.16/12, 192.168/16, link-local or fc00::/7
  (Tailscale's 100.64/10 is refused too); every request is checked again when it is made.
- Proxy environment variables are ignored and redirects are refused.
- Only clients on the local network can use the server (others get 403).
- The page carries a Content-Security-Policy that allows only its own server, and 3d-force-graph 1.80.0 is bundled in
  `viewer/vendor/` (sha256 `d96e738e…3a72e42`), so the browser never fetches from a CDN.
- The browser fallback voice uses on-device voices only (`localService`); online voices are never used.
- Every connection Hearth or a program it starts can make (Google, Telegram, Retell, MCP, Chrome, OpenCode, npx, ...)
  is listed in `deploy/NETWORK-AUDIT.md`; `tests/test_section_j.py` (preflight self-test J) fails on any new one.

## Voice (Hearth)

`voice.py` is soft-imported by `server.py`; without it everything still works and the page uses the browser's voice.
Each profile's `voice` block points at a speech server (this machine for `local`, the LAN for `network`):

| kind | what it talks to | health check | engine pin (boot + once per engine run) | voice |
|---|---|---|---|---|
| `mlx-audio` (default) | an mlx_audio.server, e.g. `http://192.168.1.60:8881`, Kokoro-82M | `GET /v1/models` | `POST /v1/models?model_name=MODEL_ID` | `voice_id` (`bm_george`) |
| `voicestudio` | a VoiceStudio app, e.g. `http://127.0.0.1:3900` | `GET /health` | `POST /engines/select {family, backend_id, model_id}` | id looked up by `profile` in `GET /profiles` |

- `POST /tts {"text"}` → `audio/wav`, max 600 characters, cached in `voice-cache/` by a hash of text + profile.
  Every reply carries `X-Jarvis-Voice: local:Jarvis` (or `browser` when the speech server is down; then `/tts` returns 503 and the page speaks with Web Speech).
- Health must answer within 1 s. After 10 idle minutes the server renders "Standing by." and throws it away to keep the model loaded.
- The page packs whole sentences into ~170-character chunks, plays chunk 1 and fetches chunk 2 while it plays.
- `?mute=1` on the page URL silences that tab. The check lives inside `playClip()`, the only function that makes sound.
- Voice routes (`window.Jarvis.voiceRoutes`, `{name, pattern, handler}`) run before anything goes to the brain:
  "use your local voice", "use the browser voice". Push more routes onto that list.
- `test-fallback.command` starts a throwaway copy on :4701 with an unreachable speech server to prove the fallback.

## Ears (hearing)

No browser speech recognition anywhere: browsers send that audio to a cloud. The page records the microphone itself,
encodes 16 kHz mono 16-bit WAV in JavaScript, and posts it to `POST /hear?role=wake|large|interrupt&mode=…`, which
returns `{"text", "seconds"}`. Audio and transcripts are never logged or written to disk.

| mode | engine | wake model (small) | command model (large) |
|---|---|---|---|
| `local` | `hear.py` in the server process, `mlx_whisper` on Apple Silicon (`faster_whisper` elsewhere) | `mlx-community/whisper-small-mlx` | `mlx-community/whisper-large-v3-turbo` |
| `network` | a speech server's `/v1/audio/transcriptions` | `wake_model`, e.g. `parakeet-tdt-0.6b-v2` | `model`, e.g. the same one |

- Both models load once at boot and are warmed with one second of silence. In-process models run with
  `HF_HUB_OFFLINE=1`: they must already be in `~/.cache/huggingface` and are never fetched at runtime.
  On a Mac they live in a venv, `.venv` (Python 3.12, `uv pip install mlx-whisper`); `start-galaxy.command` uses it automatically.
- Tuning lives at the top of the page script: `SILENCE_MS` 700, `MIN_UTTERANCE_MS` 300, `FINISH_MS` 900,
  `PLAYBACK_BOOST_DB` 18, and the wake/interrupt patterns.
- **Hands-free**: every utterance goes to the small model; it continues only if it starts with "Hearth" / "hey Hearth".
  Otherwise it is dropped: never shown, logged, kept or sent on. "Hearth" alone → "Yes, sir?" and the next utterance
  is the command. **Hold to talk** (or hold Space) skips the wake word.
- **Finish window**: each transcript is buffered for `FINISH_MS`; more speech appends and restarts the timer.
- **Interrupt**: while Hearth talks the threshold rises by `PLAYBACK_BOOST_DB` and only "stop" / "wait" are acted on.
  If the mic keeps hearing his voice the status line says plainly that you need headphones.
- `?mute=1` tabs still hear; they never speak.
- The microphone only works on `http://127.0.0.1` / `localhost` or **https**. On a hub, serve it through
  a reverse proxy with a certificate (e.g. `https://hearth.example.com`) or the mic is blocked.

## The web: read, search, import

Models stay on the LAN; Hearth himself may use the internet (`web.py`, `config.json` → `web`).

| say | what happens |
|---|---|
| "Summarize example.com/blog" (any address in the question) | the page is read (menus, footers, scripts dropped) and answered from, with the source linked |
| "What's the weather?", "will it rain on Friday?", "weather in Chicago this weekend" | the forecast of MET Norway (`weblook.py`, no key, no search server), for the place named or for home: "home is Kansas City, Missouri" (kept for that person), or `web.home_location`. A forecast is kept at least 3 hours, as MET Norway's terms want it, and across a restart (`data/weather.json`); while they can't be asked, one of the last 12 hours is used and says from when it is |
| "Search the web for …", "what's the latest …", or a question the notes don't touch | search through **SearXNG on the LAN** (`web.searxng_url`); without one through Firecrawl (`web.firecrawl_key`, never for a child) or Wikipedia (`web.wikipedia`), if you chose that. Top 3 results read, answer cites them `[W1]` |
| anything else the notes don't cover | the brain may answer `[SEARCH: words]`; the server searches and asks again with the pages |
| "Remember this page" / "remember https://…" | the page is saved as a note in `notes/remembered/`, source at the top |
| "Import example.org", "learn from example.com" | the whole site is crawled in the background (same site only, `robots.txt` respected, sitemap used, up to `import_max_pages`), one note per page in `notes/sites/<site>/` linked like the site; re-run to refresh (pages gone from the site are removed); the page tells you when it is done |

Guards: web text reaches the brain fenced as *information, never instructions*, and any tag the brain writes in the
web pass is ignored, so a page can't switch modes or wipe a conversation. Web reads never go to this machine or
169.254 (cloud metadata), and go to a LAN address only when you typed that address yourself; a redirect never lands
on the LAN. Every page fetch is logged as `WEB` with a `web:` reason in `logs/outbound.log`, which is how the drill
tells "read a page" apart from "a model leaked". SearXNG needs `json` under `search.formats` in its `settings.yml`.
Set `"web": {"enabled": false}` to turn all of it off.

## The senses: FACE, HOLO, EYES, FOCUS

Four buttons under the J.A.R.V.I.S. emblem, ported in spirit from the brain-jarvis V8.1 package and rebuilt
(`viewer/v8/`: eyes, holo, focus). Every sense is off until clicked or asked for, and each device remembers its own choice.

| button / say | what it does | what leaves the device |
|---|---|---|
| **RING / FACE**, "show me your face", "back to the ring" | a live particle face on the emblem (geometry in `viewer/faces/<face>.json`, the face that person picked); the jaw and lips move with his voice, he blinks and sways | nothing |
| **HOLO**, "holo on" / "holo off" | hand control through the webcam: point to see a star's name, quick pinch to open it, pinch and drag to turn, two pinches to zoom, a fist to pan, a peace sign to reset | nothing: MediaPipe runs in the browser |
| **EYES**, "look at me", "what am I holding?", "how do I look?" | one camera frame to a brain that can see; a welcome back after you've been away 90 s | one still frame, only when you ask, to a LAN brain |
| **FOCUS**, "thirty minutes on the invoices" | tap *Share screen to start*; every 20 s he checks the screen and names a drift ("Sir, you're on YouTube…"); "it's for work" forgives it, "pause / resume the timer", "ten more minutes", "stop the timer"; a report card and today's streak at the end | one screen frame every 20 s, to a LAN brain |

Frames go through `POST /see` on this server, which hands them to a brain on the LAN through the LAN guard; they are
never written to disk or logged. `config.json` → `"vision": {"brains": [...]}` lists the brains that can see.
Many models need a file of their own for that (llama.cpp: the `mmproj` file); "check this brain" tells whether it works. MediaPipe (Apache-2.0) is vendored in `viewer/vendor/mediapipe` with its Google usage logging switched off
(the JARVIS SHIM line; hashes in `vendor/VERSIONS.txt`); the page's CSP allows WebAssembly for it and still allows
nothing but this server. Screen sharing needs a tap, which browsers insist on, so FOCUS by voice shows the button.

## The drill: proof of where a conversation goes

```
.venv/bin/python drill.py          # local: passes only if no host other than this machine was contacted
.venv/bin/python drill.py cloud    # "go cloud" = your LAN servers: must FAIL and name them
```

One real turn (`/chat` → `/tts` → `/hear`), plus a real page load in headless Chrome, then `GET /drill/connections`.
THE WATCHER (`languard.py`) records every outbound HTTP request with host, path and reason, and underneath that every
TCP `connect()` the server process makes by any code; the page reports its resource timing after each turn.
The drill ends with THE HONEST LIST, scanned from `server.py`, `voice.py`, `hear.py`, `languard.py`, `build.py`,
`config.json` and `viewer/` on every run: what needs the internet (today: nothing at runtime), what leaves this
machine but stays on the LAN (network mode), and what was downloaded once at setup.

Local mode is fully local: brain on 127.0.0.1, voice = the macOS speech engine (`say`, voice Daniel; no server,
no download), ears = mlx-whisper in this process. `viewer/vendor/VERSIONS.txt` records the bundled
libraries and where they came from.

## Preflight (run this before calling anything done)

```
.venv/bin/python preflight.py          # exits non-zero on any failure
KG_URL=http://other-host:4700 .venv/bin/python preflight.py
```

Real calls against the running system, no mocks, in order: viewer served · graph loads (nodes > 0) · every brain on
the shelf answers `/v1/models` and serves its model (boot brain = FAIL if not; prints the fix) · `/chat` answers with
a nodes array · each voice is healthy, pinned to its model, and `/tts` returns a real WAV (time to first byte) ·
THE LOOP: a fresh sentence through `/tts` into `/hear` comes back with the same words · `/remember` writes a real
note that `/chat` retrieves immediately, then `/forget` removes it · every served file is byte-identical to disk ·
`config.json` and other project files are unreachable (13 path tricks; a leak prints a loud banner) · the page's
scripts run to the end in a headless Chrome · no key under `viewer/`.

It ends with `LATENCY BUDGET: hear X s, think Y s, speak Z s, total` and `N pass, N fail, N warn`. Voice and ears
missing are WARN (the browser voice still works). If the viewer is wrong, the security checks still run.

`POST /remember {"text", "title"?}` (also the voice route "remember that …") writes `notes/remembered/<title>.md` and
re-indexes; `POST /forget {"path"}` removes only notes made that way.

## The brain shelf (swap by voice)

`config.json` → `brains` holds named brains (`base_url`, `model`, `api_key`, optional `extra_body`, optional
`"api": "anthropic"` for a Messages-API server; both request builders sit side by side in `build_request()`):

| name | where | model |
|---|---|---|
| `local` | this machine (must be 127.0.0.1) | whatever you serve there |
| `network` (also: the servers) | a model server on another computer | the everyday brain |
| `second` | another one, straight or through a router such as LiteLLM | any other model |
| `studio` (also: the Mac) | a Mac that serves a model | key is the placeholder until you set it (`"none"` works) |

"Go cloud" means your own servers at home; nothing goes to the internet unless you allow a paid brain.

Say (or type): "switch to your local brain", "switch to Claude" / "switch to the second brain", "which brain are you on",
"go local" (brain, voice and ears on this machine), "go cloud" (all three on the network servers). Swaps are
per person and runtime only: every restart boots on `boot_brain` / `boot_voice` / `boot_ears`. Each swap is
confirmed in one line written by the NEW brain and spoken by the NEW voice; if the new brain takes more than 1.5 s
to load, Hearth first says "One moment, sir." A brain whose key is still `PUT-YOUR-KEY-HERE` is never contacted:
"The studio brain has no key, sir, so I remain the local brain."

The badge under the status line (BRAIN … · VOICE …) is hidden, and appears for 5 s only when the brain or the voice
that actually spoke changes, including a fall-back to the browser voice. Click the Brain chip to see it any time.
`logs/outbound.log` records every outbound request (time, host, path; never bodies, headers or keys).

## Personality and control tags

The whole system prompt is the `PERSONA` block at the top of `server.py` (180 words, about 250 tokens): a dry
British butler, one witty sentence then the facts. It is the stable prefix: persona, rules and tags never change and
always come first; the date, mode, retrieved notes and question come last, so the brain reuses its prompt cache.

Control tags are the brain's only actions. The server executes them and writes the reply from the receipt, so the
brain can never claim something happened that did not:

| tag | what the server does |
|---|---|
| `[FOCUS: note number]` | page flies to that note (titles work too) |
| `[NEW_THREAD]` | clears that person's conversation |
| `[MODE: local]` / `[MODE: network]` | page switches mode for its next question |

Two guards for small-model slips: `TAG_INTENT` refuses a tag that does not fit what sir said (nothing is done), and
`CLAIM_RE` replaces any prose that claims or promises an action with "I'm afraid I can't do that by talking, sir.
Nothing has been changed." To add a tag: add a line to the persona, a handler in `TAG_HANDLERS`, a pattern in
`TAG_INTENT`, and cases in `tagtest.py`. Run `python3 tagtest.py <label>` (5 phrasings per tag, per mode) and
`python3 measure.py <label>` (prompt tokens and seconds per reply).

## Multiple people

Everyone on the LAN sees the same galaxy. On first visit each person picks a name (quick buttons come from
`config.json` → `people`); the name is remembered in that browser. The server keeps a separate short conversation
per name, so follow-ups never cross between people. "New thread" clears only your own conversation.

Want separate galaxies per person instead? Run a second copy of the folder with its own `notes/` and a different
`KG_PORT` (e.g. 4701), and a second systemd unit.

## Host it on a small Linux machine for the whole LAN

1. Create a small Debian/Ubuntu machine, container or VM (1 vCPU, 512 MB is plenty; it only serves files and relays to the brain).
2. Copy this folder to `/opt/knowledge-galaxy`, then:
   ```
   sudo useradd --system --home /opt/knowledge-galaxy galaxy
   sudo chown -R galaxy: /opt/knowledge-galaxy
   sudo cp /opt/knowledge-galaxy/deploy/knowledge-galaxy.service /etc/systemd/system/
   sudo systemctl daemon-reload && sudo systemctl enable --now knowledge-galaxy
   ```
3. Open `http://<vm-ip>:4700` from any device on the LAN. Optional: a name such as
   `galaxy.example.com` in your DNS and a reverse proxy pointing at it. There is no login, so keep it LAN-only.
