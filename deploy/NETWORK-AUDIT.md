# Network audit: every connection Hearth can make (2026-10-30)

The question: *"make sure there are no hidden connections for any of the tools that connect to an outside server without
my approval."*

How it was checked:
1. **Static**: every `urlopen`, opener, socket, DNS lookup, TLS wrap, `subprocess`/`os.system`/`exec`, `webbrowser`, and
   every install command in `*.py`, `*.sh`, `*.command` and the generated `.ps1`/`.command` installers was read. In the
   page (`viewer/`), every `fetch`/`XMLHttpRequest`/`WebSocket`/`EventSource`/`import()`/`<script src>`/`<link href>`/
   `<img src>`/CSS `url()`/`@import`, plus every HTML page the server generates (built mission apps, OAuth pages, PDFs).
2. **Programs Hearth starts**: what each one contacts on its own, and the switches that stop it.
3. **Dynamic**: the whole test suite ran under a connection recorder (every `connect`, DNS lookup and program launch,
   with the calling stack; anything that isn't this machine refused). A full server copy on `deploy/config.hub.json`
   was driven in headless Chromium with every panel and sense opened, plus a built app that tries jsDelivr, unpkg,
   cdnjs, Google Fonts and a hotlinked image; every request that got past the page's CSP onto the network was counted.
   `logs/outbound.log` of that copy was read.
4. **Kept as a test**: `tests/test_section_j.py` ("no hidden connections") repeats 1–3 on every preflight run. A new
   network call site anywhere in the code fails it until it's reviewed and added to that test's pinned inventory.

**Who approves what** (the policy this audit enforces):

| code | meaning |
|---|---|
| **A** LAN | a machine on your network (loopback, 10/8, 172.16/12, 192.168/16, link-local, fc00::/7). Allowed, through `languard.open_lan` / `open_model`, checked and logged. |
| **B** configured | an outside service you set up with a key or sign-in in `config.json` (Google, Telegram, Retell, Claude, MCP servers you connected, your SIP carrier). Allowed only when configured and only when a feature that needs it runs. Logged as `CLOUD`. |
| **C** web | Hearth reading or searching the web because you asked (SearXNG on the LAN + page fetches). Logged as `WEB`. |
| **D** install | downloads during an install or setup script **you run**. They have to print what they download, and they never happen at runtime. |

`logs/outbound.log` verdicts: `SENT` (LAN), `CLOUD`, `WEB`, `REFUSED` (the guard said no), and since this audit
`SPAWN` (Hearth started a program that may open its own connections; the line says what it may contact).

---

## 1. Hidden connections found, and how each was fixed

| # | severity | what was hidden | fix (file:line) |
|---|---|---|---|
| H1 | **High** | **Built apps loaded third-party code into your browser.** `/mission_app/...` was served with a CSP that *allowed* cdn.jsdelivr.net, cdnjs.cloudflare.com, unpkg.com, fonts.googleapis.com and fonts.gstatic.com, and the Builder's prompt *told* OpenCode to load three.js/GSAP from those CDNs. Opening a built app (and the hidden smoke test after each build) fetched from those hosts, and they saw your IP address and the app's referrer. | Default CSP now allows only this server (`missions_link.py:601` `APP_CSP_LOCAL`, used at `:632`). The prompt now says "no external requests" (`missions_link.py:92` `LIBS_LOCAL`, used in `run_build`). The CDN behaviour is **opt-in**: `"missions": {"allow_cdn": true}` (`missions_link.py:613`), and even then Google Fonts stays blocked. Proven in Chromium: by default 0 requests reach the network. With `allow_cdn` on, the 3 CDN loads go through, and that is how every build behaved before the fix. |
| H2 | **High** | **OpenCode (the Builder/missions worker) could reach cloud services on its own.** Only autoupdate and models.dev were switched off (and `OPENCODE_DISABLE_SHARE` isn't a real OpenCode variable). Left on: other providers (including OpenCode's own hosted models, which could be picked as the "small model" for titles and summaries, so your brief went to the cloud), session sharing, npm plugins, LSP/formatter downloads, the Exa web-search tool, provider packages fetched from npm at run time, and any `HTTP(S)_PROXY` in the environment (a proxy would see every prompt). | `opencode.json` now sets `enabled_providers: ["hearth"]`, `small_model: hearth/<model>`, `share: "disabled"`, `autoupdate: false`, `plugin: []`, `lsp: false`, `formatter: false`, `websearch: deny` (`missions_link.py:212-221`). The environment drops proxy and inherited `OPENCODE_*` variables and sets the documented `OPENCODE_DISABLE_AUTOUPDATE`, `_MODELS_FETCH`, `_LSP_DOWNLOAD`, `_DEFAULT_PLUGINS`, `_CLAUDE_CODE` (`:240-247`). npm/bun package fetches at run time go to a dead local port unless you set `"missions": {"allow_runtime_downloads": true}` (`:248-252`). Each launch is logged as SPAWN (`:253`). |
| H3 | **High** | **Every Chrome that Hearth started phoned Google.** That covers the website teardown window, the Builder's smoke test, the invoice/quote PDF renderer, and drill/preflight. They ran with no switches against Chrome's background services: component updater, variations/field-trial seed, Safe Browsing list updates, UMA metrics, crash reports, domain-reliability beacons, GCM, optimization-guide downloads, Translate, MediaRouter, and the autofill server. The PDF renderer also used Chrome's **default profile** (`--headless` with no `--user-data-dir`). | One shared flag list, `languard.QUIET_CHROME_FLAGS` (`languard.py:373`), on every launch: `bays/teardown.py:254`, `bays/deals.py:250` (plus a throwaway `--user-data-dir`), `drill.py:113`, `preflight.py:404`. All of them get `languard.child_env()` (no proxy variables) and are logged as SPAWN. The DevTools polling now uses a no-proxy opener (`bays/teardown.py:227`). |
| H4 | **Medium** | **The V8.1 bays went around the LAN guard.** Telegram (`bays/pocket.py`), Retell (`bays/calls.py`), Google Gmail/Calendar/Sheets/Docs/Drive (`bays/gsuite.py`) and the Anthropic helper (`bays/assist.py`) used raw `urllib.request.urlopen`. These are approved services (B), but those calls were **not written to outbound.log**, honoured `HTTP(S)_PROXY`, and followed redirects to any host. | Each now goes through `languard.open_cloud` with a reason: Telegram `bays/pocket.py:92,151,162`, Retell `bays/calls.py:43`, Google `bays/gsuite.py:84,339,394,415`, Anthropic `bays/assist.py:38`. `open_cloud` gained `follow=` (`languard.py:284`) so Google's own redirects (googleapis.com / googleusercontent.com only) still work. It re-checks and logs each hop and never forwards the bearer token to another host. |
| H5 | **Medium** | **Cloud model calls that skipped your LAN-only switch.** `bays/pocket.py` (OpenAI Whisper, ElevenLabs) and `bays/assist.py` (Claude Haiku) could call cloud models whatever `network.models_lan_only` said. Today `bay_adapter.py` / `assist_link.py` replace them with the LAN brain/ears/voice, so they were dormant, but nothing stopped them. | Now they also require `languard.ALLOW_CLOUD_MODELS` (`bays/pocket.py:171,199`, `bays/assist.py:29`) and are logged as CLOUD. |
| H6 | **Medium** | **Hue setup asked Philips' cloud to find the bridge** (`https://discovery.meethue.com/`). That ran when no bridge IP was given, without a key or your approval. Bridge calls also went around the guard. | Cloud discovery is removed: Hearth now asks for the bridge's IP (`bays/hue.py:77`). Bridge calls go through `languard.open_lan` (`bays/hue.py:64`). |
| H7 | **Medium** | **MCP servers run with `npx -y` / `uvx` fetched from npm/PyPI on every start.** `npx -y` checks the registry for a newer version each launch, and npm's update notifier and audit added more calls. | Package runners now run **offline from their cache** (`npm_config_offline`, `UV_OFFLINE`, ...: `mcp_link.py:488-490`, applied at `:525`). The one exception is the first start right after you confirm an install (`fetch_once`, `mcp_link.py:955`), which is logged and cleared once the server answers (`:572`). For a server in `config.json` that you want to update online, add `"allow_downloads": true` to it. Each launch is logged as SPAWN. |
| H8 | Low | **Proxy variables and redirects in loopback/LAN calls**: the old 127.0.0.1:4719 briefing call and the hotline tunnel probe in `bays/calls.py`; the transfer installer's calls to the hub (`transfer_link.py`); the hands agent on your Mac/PC calling its Hearth (`agent/jarvis_hands_agent.py`); preflight, drill, measure, tagtest, demo; `setup_phone.py` (Retell). With `HTTP(S)_PROXY` set, a request meant for the LAN (including the pairing and screenshots) would have gone to that proxy. | `languard.open_self` for the tools (`languard.py:329`: no proxy, LAN-checked, no redirects): `preflight.py:75`, `drill.py:43`, `measure.py:38,47`, `tagtest.py:33,41`, `demo.py:14`, `transfer_link.py:688`. `bays/calls.py:667` uses `open_lan` and `:2306` uses `open_cloud`. `setup_phone.py:33` uses `open_cloud`. The hands agent has its own inline guard (no proxy, no redirects, LAN-only address): `agent/jarvis_hands_agent.py:62-83`. |
| H9 | Low | **Hugging Face offline switches could be overridden.** `hear.py` used `setdefault`, so `HF_HUB_OFFLINE=0` in the service's environment would have turned runtime model downloads back on. | Now forced (`hear.py:32-35`), plus `HF_HUB_DISABLE_IMPLICIT_TOKEN`. `drill.py:214` recognises the new form. |
| H10 | Low | **The cloudflared hotline tunnel started with nothing in the log.** It only runs with `telephony.hotline: true`, so it is approved, but it opens a public URL and wasn't recorded. | Logged as SPAWN with what it contacts, started with `child_env()` (`bays/calls.py:2175-2178`). Later the hotline was taken out altogether. |
| H11 | Low | **ffmpeg could follow URLs inside a crafted media file** (e.g. an HLS playlist sent as a "voice note"). | `-protocol_whitelist file` on every ffmpeg call (`bay_adapter.py:170,193`, `phone_link.py:322`). |
| H12 | Low | **`deploy/install.sh` said it downloads nothing except two extras.** In fact it installs ffmpeg from apt in the core install, and `npm install -g opencode-ai` ran npm audit, fund and the update check. | The header now lists every download. The ffmpeg step says it is downloading and can be skipped with `--no-ffmpeg`. npm runs with `--no-audit --no-fund --no-update-notifier` (`deploy/install.sh:15-18,34,141,151`). |
| – | info | The Asterisk ARI event WebSocket (LAN) was checked once and not logged. | Re-checked at connect time and logged (`phone_link.py:398-399`). |

Not a problem (checked and left alone): the page itself (`viewer/`) loads nothing but this server. The CSP is
`default-src 'self'` / `connect-src 'self'`, 3d-force-graph and MediaPipe are vendored with pinned hashes, and
MediaPipe's usage logging is a no-op: the JARVIS SHIM was verified, and the logging call is `(()=>{})({url:"about:blank"...})`.
The browser fallback voice uses `localService` voices only, and the page uses no speech recognition, WebRTC, beacons or
service workers. The `lan_ip()` / `local_ip()` helpers do a UDP `connect` toward a LAN address only, which sends no
packet. Nothing anywhere uses 8.8.8.8 or similar to find your IP.

---

## 2. Every outbound path (runtime)

`Logged as` is what `logs/outbound.log` shows. Every TCP connect the server process makes is also in the drill's
per-turn record (`/drill/connections`), whatever path it took.

| what | destination | when | approved by | logged as |
|---|---|---|---|---|
| Brain (chat, `/see` vision, bay jobs, missions fleet) | the brain's `base_url` in `config.json` (`server.py:420,969`) | each question / job; one health check before a switch | A, or B for a cloud brain only with `network.models_lan_only: false` | `SENT` / `CLOUD` (`brain <name>: ...`) |
| Reflex quick-answer model | `reflex.url` (`reflex_link.py:132,247`) | each turn when reflex is on | A | `SENT` (`reflex: ...`) |
| Hands GUI model | `hands.url` (no default: until it is set nothing is contacted) (`hands_link.py:488`, `computers_link.py:114`) | screen takeover; a status probe | A | `SENT` (`hands: ...`) |
| Voice (Kokoro / mlx-audio), VoiceStudio | profile `voice.url`, `voicestudio.url` (`voice.py:67`, `voicestudio_link.py:64`) | speaking; health checks; a 10-minute keep-warm | A | `SENT` (`voice ...`, `voicestudio: ...`) |
| Ears (Parakeet/Whisper server) | profile `hearing.url` (`hear.py:182`) | each utterance; warm-up at boot | A | `SENT` (`ears ...`) |
| Ears in-process (mlx-whisper / faster-whisper) | none: `HF_HUB_OFFLINE=1` forced | boot | n/a | n/a |
| Web search | SearXNG `web.searxng_url` (`web.py:178`) | when you ask, or the brain asks to search | C | `SENT` (`web: search via SearXNG`) |
| Weather | en.wikipedia.org (where a place is), api.met.no (its forecast; a redirect is followed only within met.no) (`weblook.py`) | when somebody asks about the weather, or says where home is; the same place at MET Norway at most every 3 hours for each person, also after a restart (`data/weather.json`), and not at all for a while after they said no (429, 403) | C | `CLOUD` (`cloud: web, looked up for an answer`) |
| Web search without a SearXNG | api.firecrawl.dev, once a key is set; en.wikipedia.org, once it is ticked (`weblook.py`) | when you ask, or the brain asks to search | B (`web.firecrawl_key`, `web.wikipedia`) and C | `CLOUD` (`cloud: web ...`) |
| Web page reads, site import (robots.txt, sitemap, pages) | the site (`web.py:142,238,250,257`; `languard.open_web`) | when you ask ("summarize...", "import...") | C | `WEB` (`web: ...`) |
| Home Assistant (+ phone notifications, HA's MCP server) | `home_assistant.url` (`ha.py:43`) | house tools, notifications | A | `SENT` (`home assistant: ...`) |
| Google sign-in + Gmail/Calendar/Sheets/Docs/Drive | oauth2.googleapis.com, *.googleapis.com (`googlelink.py:90,139`, `office_link.py`) | sign-in; when a Google tool runs; the subscription sweep; the briefing | B (Google OAuth) | `CLOUD` (`cloud: google ...`) |
| Telegram | api.telegram.org (`telegram_link.py`) | **continuous long-poll** + reminder pushes, once a bot token is set | B (`telegram.bot_token`) | `CLOUD` (`cloud: telegram getUpdates/...`) |
| Retell | api.retellai.com (`retell_line.py`, `setup_phone.py`) | calls you confirm, and how they stand every 4 s until they are over; nothing in the background | B (`telephony.api_key`, provider retell) | `CLOUD` (`cloud: retell ...`) |
| MCP remote servers, OAuth discovery/registration/tokens | the server's URL (shelf: Notion, Canva, Linear, Figma, GitHub, ...), its auth server (`mcp_link.py:219-239`) | servers you switched on; your sign-in | B | `CLOUD` / `SENT` (`cloud: mcp <id>`) |
| MCP registry search / install | registry.modelcontextprotocol.io (`mcp_link.py:910`) | when you search or install (install asks first) | B (your request) | `CLOUD` (`cloud: mcp registry search`) |
| MCP stdio servers (npx/uvx/your command) | started on this machine (`mcp_link.py:525`); offline from the cache; one download after a confirmed install | servers you switched on | B | `SPAWN` |
| Phone line (Asterisk ARI) | `telephony.asterisk.ari_url` (`phone_link.py:370,398`) | calls on the self-hosted line | A | `SENT` (`phone: asterisk ...`) |
| Asterisk → SIP carrier | your carrier (outside Hearth's process) | calls | B (carrier in config) | Asterisk's own logs |
| public_ip.py → carrier STUN (stun.telnyx.com:3478) | your carrier | one UDP packet every 5 min: "what is my public address?" (phone line only) | B (carrier in config) | `journalctl -u hearth-public-ip` |
| Apple push (the Hearth app's notifications, 1.4.0) | api.push.apple.com, or api.sandbox.push.apple.com for a development build (`apns.py`, through the system's `curl`: HTTP/2) | when Hearth has something for a phone that registered: a reminder, a note, an answer the phone did not wait for; never in the background | B (`app.apns`: your own Apple developer key) | `CLOUD` (`cloud: apple push (...)`) + `SPAWN` |
| Google push (the Android app's notifications, 1.20.0) | oauth2.googleapis.com (a sign-in, about hourly while sending) and fcm.googleapis.com (`fcm.py`, through `languard.open_cloud`) | when Hearth has something for an Android phone that registered; never in the background | B (`app.fcm`: a Firebase service account key) | `CLOUD` (`cloud: google sign-in for notifications`, `cloud: google push (android)`) |
| Hearth push relay (notifications without the publisher's keys, 1.21.0) | the relay's address from `app.push_relay.url` (Reclaimed Node's is push.reclaimednode.com) (`pushrelay.py`, through `languard.open_cloud`) | when Hearth has something for a phone and this hub has no own key for that kind of phone | B (`app.push_relay`: a token the relay gave this hub) | `CLOUD` (`cloud: hearth push relay`) |
| Shared database | `database.url` (`pgwire.py:191`; LAN-checked unless `allow_remote`) | sync, lease | A | TCP watcher (per turn) |
| Database backup | `pg_dump` to the same host (`backup_db.py:43`) | nightly / on demand | A | n/a (subprocess) |
| Relay to the active copy | the copy holding the lease (`server.py:1117`) | while this copy relays | A | `SENT` (`relay: ...`) |
| Hands agents (screen takeover) | agents on your computers (`computers_link.py:151,233,380`) | pairing, takeover | A | `SENT` (`hands: ...`) |
| Agent → its Hearth | the `--vm` address, LAN only (`agent/jarvis_hands_agent.py:81`) | pairing, status | A | agent side |
| Transfer to my machine | the hub, LAN only (`transfer_link.py:688`) | when you run the transfer installer | A / D | n/a (installer) |
| OpenCode worker | the household brain only (`missions_link.py:257`) | Builder / app missions | A (or B if your brain is cloud) | `SPAWN` (+ the brain's own `SENT`/`CLOUD` is not seen: OpenCode calls it directly) |
| Website teardown: clean Chrome + REA | the site you named, and whatever that page loads; Chrome's own services off (`cleanchrome.py`, `takeapart.py`) | "reverse engineer <site>" | C | `SPAWN` |
| Teardown name check | DNS lookups of the domain names it guesses, through your system resolver (`site_names.py`) | same | C | not logged (DNS only) |
| Builder smoke test | this server's `/mission_app/...` in a hidden, quiet Chrome | after a build | A | `SPAWN` |
| ffmpeg | local files only | Telegram voice notes, phone audio | none | n/a |
| macOS controls (`osascript`, `open`, `shortcuts run`, `networksetup`, `blueutil`, `pmset`, `mdfind`, `say`, `screencapture`) | local; `open <url>` opens your default browser when you ask | when you ask | your request | n/a |
| The page in your browser | this server only (CSP `default-src 'self'`) | always | n/a | the drill's browser record |
| Built mission apps | this server only (CSP), CDNs only with `missions.allow_cdn: true` | when opened | A (B-like opt-in for CDNs) | browser |
| Links you click (sources `[W1]`, OAuth sign-in pages, Drive links) | wherever the link points, in your browser | when you click | your click | n/a |

**Only in the hub inside Hearth for Mac (2.6.0).** A server has none of these files (`deploy/mac-only.txt`, self-test BL).

| what | destination | when | approved by | logged as |
|---|---|---|---|---|
| A model to run on this Mac | huggingface.co, and hf.co where it sends you on (`app_engine.py`, through `languard.open_cloud`); each file is checked by its SHA-256 | when somebody presses the button for it | C | `CLOUD` (`cloud: fetching a model that was asked for`) |
| The engine for that model; Apple's own model | this Mac only: 127.0.0.1:4728 and a free port for the engine, 127.0.0.1:4729 (`app_engine.py`, `app_mac.py`), each with a key | when that brain is asked | A | `SENT` |

There the hub itself listens on 127.0.0.1 only (a port from 4730 to 4749) and answers nobody without the secret that the app makes new at each start (`standalone.py`, `server.from_the_app`).

## 3. Install-time and owner-run tools (D)

| what | downloads from | printed? |
|---|---|---|
| `deploy/install.sh` core | apt (ffmpeg, only if missing; skip with `--no-ffmpeg`) | yes (`== ffmpeg ...: downloading from your apt mirror`) |
| `--with-local-ears` | PyPI (`faster-whisper==1.2.1`), Hugging Face (Whisper small + large-v3-turbo) | yes (`== Local ears ... one-time downloads`) |
| `--with-local-voice` (or yes to the installer's question) | PyPI (`kokoro-onnx==0.6.1`), GitHub release files of kokoro-onnx (model + voices, SHA-256 pinned) | yes (`== Local voice ... one-time downloads`) |
| every install with systemd (skip: `--no-discovery`) | apt `avahi-daemon` once; then the hub is announced on the home network only (mDNS, `_hearth._tcp`: port, path, version, HTTPS name; nothing secret) | yes (`== Letting the Hearth apps find this hub`) |
| `--with-chromium` | apt, or dl.google.com's Chrome .deb on Ubuntu | yes |
| `--with-builders` | apt (git, nodejs, npm), npm (`opencode-ai@1.19.6`, `rea-agents@7.2.0` via `setup_rea.py`, `--ignore-scripts`) | yes |
| end of `install.sh` | runs `preflight.py`: reads one public page (`web.test_url`, default example.com) and one SearXNG search | yes (preflight's lines; logged `WEB`) |
| `deploy/phone/install-asterisk.sh` | apt (asterisk) | yes |
| `setup_voice.py --install` | `curl https://voicestudio.sh/install \| sh` (VoiceStudio's official installer) | yes (`… installing VoiceStudio`) |
| `setup_phone.py` | api.retellai.com (creates your agents) | yes; logged `CLOUD` |
| `setup_rea.py` | npm (`rea-agents@7.2.0`) | yes |
| Hands-agent installers (Mac `.command`, Windows `.ps1`) | PyPI (pyobjc), winget (Python 3.12) | yes (`-- ... a one-time download`) |
| Transfer installers (Mac/Windows) | winget (Python 3.12); macOS may offer the Command Line Tools | yes |
| `drill.py`, `preflight.py`, `measure.py`, `tagtest.py`, `demo.py` | this Hearth only (`open_self`); a quiet headless Chrome | yes |
| Hugging Face models for your model servers | you run `hf download ...` there | yours |

## 4. What remains that Hearth cannot control (clearly outside this code)

- **The operating systems.** macOS (Apple push, iCloud, Siri, software update, OCSP/notarization checks when a program
  starts, Spotlight suggestions), Windows (Update, telemetry, SmartScreen, winget's source refresh), Ubuntu (apt
  timers, `motd-news`, snap refresh, `ubuntu-advantage`, NTP), and Proxmox. Hearth starts none of these. Use your firewall or
  a DNS block list if you want them quiet.
- **The model and voice servers themselves.** oMLX, vLLM, llama-server, mlx-audio and VoiceStudio run their own
  update checks and model downloads (VoiceStudio's "Install local runtime" downloads several GB, once). Hearth only
  talks to them on the LAN.
- **SearXNG** queries the public search engines for you. That is its job, and the engines see SearXNG's IP, not
  the question's author. **Home Assistant**, **Asterisk ↔ your SIP carrier**, **Cloudflare** (only if you chose
  its tunnel for the way in) and **NPMPlus / Let's Encrypt** renewals are their own services.
- **Your MCP servers and connected services.** Once connected, a server's tools reach their own vendor (Notion,
  GitHub, ...) whenever a tool is used. Hearth logs the call to the server, not what the server does next.
- **What a website loads in the teardown window.** The teardown exists to load the site you named, and that site's
  own analytics load with it, into a throwaway profile with Chrome's own background services off. Flags that can't
  be fully guaranteed: Chrome changes feature names between versions (the `--disable-features` list is best effort);
  the core switches (`--disable-background-networking`, `--disable-component-update`, `--disable-sync`,
  `--metrics-recording-only`, `--disable-domain-reliability`, `--disable-breakpad`) come from chrome-launcher's
  documented list. Edge, used for PDFs on Windows when Chrome is missing, may still contact Microsoft.
- **OpenCode and REA internals.** OpenCode's variables and config keys come from its documentation
  (opencode.ai/docs/cli, docs.opencode.ai/docs/config). Whether OpenCode bundles `@ai-sdk/openai-compatible` could not
  be verified. If it doesn't, the first mission fails with a registry error instead of downloading silently: run
  `opencode` once by hand, or set `missions.allow_runtime_downloads: true`. REA's package could not be inspected from
  here (the npm registry wasn't reachable during the audit). It is pinned (7.2.0) and installed without install
  scripts, and as far as Hearth knows it only attaches to the loopback Chrome.
- **Cloud brains when you allow them.** With `network.models_lan_only: false`, a cloud brain (Claude) receives what
  you ask it. It's logged as `CLOUD`, by your choice.
- **DNS.** Validating `config.json` at boot resolves every configured host name (e.g. api.anthropic.com for the
  Claude brain), and the teardown resolves the site names it guesses. These go to your system resolver.

## 5. Keeping it this way

- `python3 tests/test_section_j.py` (also run by `preflight.py` as self-test **J**). It fails on a new network call
  site or program launch anywhere in the code, a raw `urlopen` outside `languard.py`, a telemetry/IP-lookup/discovery
  host, any outside load in the page, a vendored file whose hash changed, a CSP that names an outside host, a Chrome
  launch without the quiet flags, OpenCode/npx without their switches, and any request from the real page, its panels
  or a built app that reaches a host other than this server.
- To add a connection: route it through `languard` (`open_lan`, `open_model`, `open_web`, `open_cloud`, or
  `note_spawn` + `child_env` for a program), put it in the table above, then raise its count in `APPROVED` in
  `tests/test_section_j.py`.


## Follow-up (Oct 30, 2026, after Sam's review)
Sam's rule: outside data is fine; what must never happen is Hearth (or anything it runs) sending private data out.
- **Built apps may use outside libraries and data again** on the hub (`"missions": {"allow_cdn": true}`, the hub default;
  the code's default stays off). They remain **sandboxed** (an opaque origin, no `allow-same-origin`), so they can't read
  Hearth's notes, settings or API, and have no private data to send. An app whose files name an **analytics or tracking**
  host (Google Analytics/Tag Manager, Facebook Pixel, Hotjar, Clarity, Sentry, PostHog, Segment, Mixpanel...) is refused
  when opened (HTTP 451, with the reason), and the Builder is told never to add them.
- **New gap found and closed: commands from other websites.** Hearth accepted any POST, so a web page (or a built app)
  open in a browser on the LAN could have made Hearth act blind ("text Riley...", then "yes"). Now an Origin must be
  Hearth's own (its address, its public name, or a copy's public URL), cross-site fetches are refused, and the form-style
  bodies a browser sends without asking first are refused (415). Scripts and helpers (no Origin) are unaffected.
  Self-test **K** checks all of it, including a real browser on a hostile page.

## The main page is V8.1's own page (2026-10-30)

* `viewer/index.html` is V8.1's `3d.html`, adapted for the hub. The page before it, `/classic.html`, was removed in 2.0.4.
* Its 3D libraries (three.js 0.186.0, 3d-force-graph 1.80.0, three-spritetext 1.10.0) are files on this server in
  `viewer/vendor/esm/`, made once at install time by `setup_vendor.py` (`sudo ./deploy/install.sh --vendor`, also run by
  `--with-builders`): npm fetches the exact tarballs, each is checked against the registry's sha512 `dist.integrity`,
  esbuild 0.25.0 (pinned, checked the same way) bundles them with three left outside, and every file's sha256 goes into
  `vendor/VERSIONS.txt` (test J checks it). npm's lock file is kept as `deploy/vendor-lock.json`. Without them the page
  shows a banner and the assistant still works.
* Removed from V8.1's page: the ElevenLabs client from jsDelivr and the OpenAI Realtime WebRTC call (📡 is our local
  Converse); Chrome's SpeechRecognition (it streams the microphone to Google) is replaced by `v8/guard.js`'s
  LocalRecognition, which records in the page and sends the audio only to this server's `/hear`; only on-device browser
  voices are used. `navigator.sendBeacon` became a same-origin keepalive fetch.
* New call sites: `setup_vendor.py` (install time: npm view / pack / install), pinned in test J. (The focus timer started
  programs on a Mac until 2.0.1; `focus_link.py` starts none.)

## Security audit (December 2026)

No new destination. `languard.py` now makes its own connections to the address it checked, so a name can't change between the check and
the request; web reading reaches public addresses only. `frontdoor.py` has one more request to a person's Hearth on 127.0.0.1 (a phone was
signed out). The teardown's Chrome can't reach this machine or a private network.

## Update yourself (1.7.0, 2026-11-20)

Off unless `sudo ./deploy/install.sh --self-update` was run. Hearth itself makes **no** new connection and starts no new
program: it writes an empty file in its own folder. Root's updater (`deploy/self_update.py`, installed as
`/usr/local/sbin/hearth-self-update`, started by a systemd path unit) then does, only when a grown-up's Hearth asked:

| What | Where to | When |
|---|---|---|
| `git fetch` (and a fast-forward) in the clone, run as the clone's owner with the read-only deploy key | GitHub, over SSH | "is there an update?" and "update yourself" |
| the clone's `deploy/install.sh` | whatever that install does (see D below; a plain upgrade downloads nothing unless the Workshop's kit changed) | "update yourself", "go back" |
| "is Hearth back?" | `127.0.0.1` only (the code refuses any other host) | after the installer |

Nothing Hearth writes reaches a command line: the request is a file's name, its contents are never read, and the
clone, its owner and the branch come from `/etc/hearth-update.conf` (root's). Self-test T runs the real updater against
a real git repo and checks this, including a request file full of commands.

## V8.3's gesture control and showpieces (1.6.0, 2026-11-19)

No new outside connection, and no new program started.

| | V8.3 as shipped | here |
|---|---|---|
| The hand tracker in a worker | `viewer/vendor-holo/vision_bundle.worker.js`, made from the package's unmodified MediaPipe bundle: it still carries the usage-logging POST to `odml.pa.googleapis.com` | `viewer/vendor/mediapipe/vision_bundle.worker.js`, made by `deploy/port_v82_workshop.py` from this repo's bundle, where that call is a no-op. Self-test J checks the worker copy is that file, byte for byte, between its first and last lines |
| The camera | read by the page, landmarks found in the browser | the same. The page's policy (`connect-src 'self'`, `worker-src 'self' blob:`) is unchanged, and would have refused the logging call anyway |
| The stage and the hands | the sandboxed frame is sent numbers by `postMessage`; it never gets the camera or `allow-same-origin` | the same (self-test P: the frame has no `allow` attribute naming the camera, and synthetic hands reach the build with no camera opened) |
| Showpiece code | part files run in the sandboxed stage | the same; the port refuses a part file that names an outside host or reaches for storage, sockets or cookies |
| The shelf | reads `fable-worlds/` | reads the person's own `data/workshop/`; pictures are served only for a build's own id, from `_shelf/` |

`/holo/diag` (page → this server, in memory, last 400): the fields are a fixed list of numbers and short labels; from
1.6.0 it also keeps the tracker's own numbers (frames a second, milliseconds a frame, hands lost).

**Install time (D).** A release that changes the Workshop's kit makes the installer run `setup_vendor.py` again by
itself (the same npm tarballs, pinned and verified, as `--vendor`).

## V8.2's makers: the Workshop, the Team and the Studio (1.1.0, 2026-11-13)

What V8.2 shipped, and what runs here instead:

| | V8.2 as shipped | here |
|---|---|---|
| Workshop, model calls | raw `urlopen` to api.anthropic.com with `model.api_key`, always | `brainstream.py` → `languard.open_model`: a LAN brain (**A**, logged SENT) by default; a cloud brain on the shelf (**B**, logged CLOUD) only when the person is on one, the config names one, or sir says "build it on Claude" and then says yes |
| Workshop, the stage | three.js loaded from cdn.jsdelivr.net inside the stage (its CSP allowed that host) | no host at all: `setup_vendor.py` bundles three.js with the stage kit, `workshop_link.world_page` inlines it; CSP `default-src 'none'; connect-src 'none'; sandbox allow-scripts` |
| Workshop, photo step | raw `urlopen` to api.openai.com (and to whatever URL the reply named) | `languard.open_cloud` (**B**, logged CLOUD), only with `openai.api_key` AND `network.models_lan_only: false`, never for a child |
| Team | Claude Haiku workers with Anthropic's server-side web search | the household brain (**A**) and `web.search_and_read`: SearXNG on the LAN plus page reads (**C**, logged WEB) |
| Studio, script and voice | the Claude key; ElevenLabs or the local voice | the household brain and the household voice (**A**) |
| Studio, the editor | a `claude -p` worker | the OpenCode worker of `missions_link.py` (LAN brain only, every switch from H2), or the brain in one answer |
| Studio, the films | GSAP from cdn.jsdelivr.net in every film; named Google fonts | `gsap.min.js` copied beside each film from the pinned npm package; only fonts installed on the server unless `video.fonts` is `"web"` |
| Studio, the renderer | HyperFrames, telemetry off | the same, plus: quiet child environment, update checks and self-installs off, logged as SPAWN on every launch |

**Found while testing.** Left to itself, `hyperframes render` downloads a Chrome build from storage.googleapis.com the
first time it runs (its `CHROME` variable was not enough). `studio.py` now sets `HYPERFRAMES_BROWSER_PATH` (and
`PUPPETEER_EXECUTABLE_PATH`) to the Chrome already on the machine, so nothing is downloaded at run time.

**Programs Hearth starts** (new): `node …/hyperframes.mjs check|render` (SPAWN; may contact: nothing for a film that
uses installed fonts; fonts.googleapis.com / fonts.gstatic.com once per named font with `video.fonts: "web"`),
`node --version`, `ffprobe` and `ffmpeg` on local files (`-protocol_whitelist file`), `fc-list` (reads the installed
fonts). All start with `languard.child_env()`.

**What Hearth cannot control here.** HyperFrames is a third-party program outside the LAN guard. Its code names
telemetry (us.i.posthog.com), update, registry and account hosts; the switches read in its 0.9.107 code are set on every
call (`HYPERFRAMES_NO_TELEMETRY`, `DO_NOT_TRACK`, `HYPERFRAMES_NO_UPDATE_CHECK`, `HYPERFRAMES_NO_AUTO_INSTALL`, `CI`),
and Hearth only ever runs `check` and `render`, never its cloud, publish, auth or billing commands. Beyond those
switches its behaviour is its own; a firewall rule for the service user is the only complete answer.

**Install time (D).** `setup_vendor.py` (unchanged sources, one more bundle); `setup_video.py`: `npm install
hyperframes@0.9.107 gsap@3.15.0 --ignore-scripts` into `~/.jarvis-tools/hyperframes`; `install.sh --with-studio`: apt
ffmpeg, fontconfig, fonts-inter, fonts-liberation2.

**The page.** `viewer/v8/fable.js`, `workshop-*.js`, `stage-host.js`, `team.js`, `makers.js` and `viewer/fable-open.html` call only this
server (`/fable/*`, `/video/*`). `makers.js` plays and downloads only this server's own paths.

**Kept as a test.** New call sites are pinned in test J (`studio.py`, `video_link.py`, `setup_video.py`). Self-test **P** runs a
part inside the real stage that tries to call Hearth, reach the internet, load Hearth's files, read the page around it,
cookies and storage: every one is blocked, and the browser session asks nothing of any other host.

## The outside door: Cloudflare Access (1.2.0, 2026-11-13)

**Inbound.** Until now every request that arrived through Cloudflare was refused. Now it is let in only when config
names your Access application (`server.cloudflare_access`) and the request carries Cloudflare's RS256-signed token
for it (`access_link.py`: signature, issuer, audience, expiry). Not configured, no token, a bad token: refused as
before. In family mode the front door checks the token, drops Cloudflare's headers, and tells the person's Hearth who
signed in (`X-Jarvis-Access`, believed only with the door's secret and dropped from anything a client sends).

**Outbound (new, B).** One call site: `access_link._fetch_keys` -> `languard.open_cloud` ->
`https://<team_domain>/cdn-cgi/access/certs` (the team's public signing keys). Only when `cloudflare_access` is set and
a Cloudflare request arrives; kept an hour; a made-up key id triggers at most one fetch a minute. Logged as `CLOUD`
(`cloud: cloudflare access signing keys`). Nothing about the request or the person is sent. `team_domain` must end in
`.cloudflareaccess.com`, so the setting cannot point the fetch anywhere else.

**Kept as a test.** Self-test **Q** (56 checks): the token check, the real front door, the server's own gate, and the setup prompt
(`setup_outside.py`, which makes no connection).

## The Hearth app: /api/v1, device sign-in, Apple push (1.4.0, 2026-11-19)

**Inbound.** New routes under `/api/v1` on each person's Hearth (`app_link.py`), behind the same gates as every other
route: the home network, or the outside door's signed token; in family mode the front door's sign-in. A phone signs in
at the front door for a device token (`Authorization: Bearer`), which is a session like a browser's: the front door
keeps only its SHA-256, lists it under Devices, and never passes the header on to a person's Hearth. No new listener,
no new port.

**Outbound (new, B).** One call site: `apns.send` -> `languard.note_cloud` (the same check and `CLOUD` line as
`open_cloud`) -> the system's `curl --http2` -> `https://api.push.apple.com/3/device/<token>` (or
`api.sandbox.push.apple.com`). Python's standard library has no HTTP/2, which is the only protocol Apple's service
speaks; that is why this one call is a launched program, and why it is logged twice (`CLOUD`, then `SPAWN` naming the
host). Only when `app.apns` is set **and** a phone has registered **and** Hearth has something to tell it. Sent: the
notification's title and words, that phone's push token, a provider token signed with your key (ES256, signed in
`apns.py`; the key never leaves the machine). The host is one of two fixed names, never taken from config or from a
request. curl gets no proxy variables, `--noproxy *`, `--proto =https`, `--max-redirs 0`, a time limit, and everything
secret on its standard input.

**Not changed.** The page loads nothing new. The Home Assistant notification path is untouched and remains the fallback.

**1.20.0, Android (B).** `fcm.send` -> `languard.open_cloud` -> `https://oauth2.googleapis.com/token` (a JWT signed RS256
by the service account's key, in `fcm.py`: standard library integers, no third-party code; the key never leaves the
machine) and `https://fcm.googleapis.com/v1/projects/<project>/messages:send`. Only when `app.fcm` is set **and** an
Android phone has registered **and** Hearth has something to tell it. Sent: the notification's title and words, the
conversation message id, the phone's registration token. Both hosts are fixed in the code, never taken from config
(the file's own `token_uri` is ignored). Proxies ignored, redirects refused, as for every `open_cloud`.

**Kept as a test.** Self-test **S**: the API, the device sign-in through the real front door, the request to Apple
against a stand-in (headers, body, what is and is not on curl's command line), and the signature against RFC 6979's
published example. `apns.py` is in self-test J's pinned inventory with one program launch.

**1.27.0, QR sign-in, files, health, backup: nothing new leaves.** The QR code is drawn on the hub (`qrcode_svg.py`), never by a
website. A file sent from the app is read here (`docs_text.py`; PDFs by `pdftotext` on this machine, handed the bytes on standard
input, with processor and memory limits) and then goes only where the same question without a file would go: to the brain in use.
`health_link.py` asks the home network's own servers whether they answer (`languard.open_lan`); a cloud brain is not tried.
`deploy/backup.py` (root) writes files and opens no connection. Self-test **AA**.

**1.30.0, media requests and the network review: nothing new leaves.** `seerr_link.py` asks `<seerr.url>/api/v1/...` and
`netreview_link.py` asks `<network_review.zabbix.url>/api_jsonrpc.php`, `<network_review.unifi.url>/proxy/network/integration/v1/...`
and `<network_review.graylog.url>/api/search/...`, all through `languard.open_lan`, which refuses an address that is not on the
home network. `netreview_link.py` holds no call that changes anything. `languard.open_lan(..., own_certificate=True)` (new)
skips the https certificate check for a LAN machine that signs its own; the LAN check still comes first. Self-test **AC**.

**1.29.0, chores, app connections on your network, which brains are up: nothing new leaves.** `chores_link.py` reads and
presses through `ha.py` (the Home Assistant link that is already there; `languard.open_lan`). `health_link.py`'s
`brains_status` asks each LAN brain's `/models` and, when `gpuwatch` is set, `<gpuwatch.url>/api/summary`, both through
`languard.open_lan`; a cloud brain is not tried. `setup_connection.py` (root, at the terminal) tries the address it was
given through `languard.open_lan` and refuses one that is not on the home network. An app connection's own server (God's Eye
View, for one) reaches whatever it reaches by itself: that is its machine's traffic, not Hearth's, and Hearth only talks to
it on the LAN (`lan: mcp <id>` in `logs/outbound.log`). Self-test **AB**.

**1.21.0, the push relay (B).** `pushrelay.send` -> `languard.open_cloud` -> `<app.push_relay.url>/v1/push`. Only
when `app.push_relay` is set **and** a phone has registered whose platform has no own key here **and** Hearth has
something to tell it. Sent: this hub's relay token, the phone's push token, platform, and the waiting message's id,
number and kind. Not sent: the title or words (self-test S checks the request body). The address is the one the hub
owner typed; https only; proxies ignored, redirects refused.

**2.1.0, the Settings page (A, and B for the cloud ones).** `hub_settings.py`: when someone saves a connection, one request to the address they
typed, with the key they typed, to see that it works: Home Assistant `/api/`, SearXNG `/search?q=test`, Seerr `/api/v1/auth/me`, Zabbix, UniFi,
Graylog and gpuwatch one read each (`languard.open_lan`: home network only); Telegram `getMe`, OpenAI `/v1/models`, Cloudflare Access `/certs`
(`languard.open_cloud`). A key that was saved earlier is only ever sent to the address it was saved with. Telegram's address holds the bot's key:
the log writes `/bot...` in its place.

**2.1.0, relay keys (B).** `pushrelay.redeem` -> `<relay>/v1/redeem`, once, when a master types a key (`setup.sh app --relay-key` or the
Settings page): the key and a token this hub made for itself. `pushrelay.standing` -> `<relay>/v1/status`, at most every six hours and only with
a relay set: the token, nothing else; back comes until when the relay is on. Same guard, same log.
