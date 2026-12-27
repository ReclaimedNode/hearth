## The makers: the Workshop, the Team and the Studio (1.1.0, from V8.2; gesture control, 1.6.0, from V8.3)

Three things Hearth can make, each on **your own brain** by default. None needs a key.

```
you ──"build me a watch movement"──> Hearth ──> a brain on your shelf (LAN first) ──> parts of 3D code
                                                                                      └─> the stage: a sandboxed frame, no network
```

### Setup, once
```
sudo ./deploy/install.sh --vendor          # the Workshop's 3D stage (bundled with three.js; also refreshes the page's 3D libraries)
sudo ./deploy/install.sh --with-studio     # optional, for videos: ffmpeg, a few fonts, HyperFrames + GSAP (pinned)
python3 preflight.py                       # builds a small model on your brain and renders a 1.5 s test film
```
`--with-studio` needs Node 22+ and Chrome or Chromium (`--with-builders`, `--with-chromium` add them). The Team needs
nothing new: it uses the brain and the SearXNG you already have.

### The Workshop
| Say | What happens |
|---|---|
| build me a mechanical watch movement · build me a camera drone · design a wireless speaker for my desk · design yourself a body | A checklist ticks as each part lands. Machines, products and devices look best. |
| make the rotor rose gold · add a second dial · what is that part? | A change rebuilds only the parts it names; a question is answered, nothing is rebuilt. |
| pull it apart · put it back together · label the parts · from the top · zoom in · make it night · hologram · close it | Instant: the stage does these itself, no brain call. |
| open the workshop, then drop or paste a picture · (with WATCH sharing your screen) build this in 3D | A product photo, a sketch, a logo or a floor plan becomes a model. Needs a brain that can see (`vision.brains`). |
| 3D print it | One STL per piece, downloaded as a zip. Design models, not engineering drawings. |
| open the last build · open it in its own window · how long did that take | Every build is saved (`data/workshop/`). |
| show me my builds · pull up the jet engine · pull up the watch | The shelf (1.6.0): every saved build, by any word of its title. No brain call, no cost. Also the **Saved builds** button on the stage. |
| turn on gesture control · gesture control off · what is this? | Your hands in the build (1.6.0): see "Gesture control" below. |
| build it on Claude · use Fable for this one | The paid brain, for this build only. Hearth asks first: roughly $1 to $4 a build by V8.2's guide. |
| photograph it · render it · save the picture | Optional and cloud: needs `openai.api_key` and `network.models_lan_only: false`. |

**Which brain builds.** `workshop.brain` if you set it; otherwise the brain you are on (the ◆ pill, "switch to …");
otherwise the household's LAN brain. The stage shows the brain's name. A bigger model builds better: this is a lot of
exact code. If preflight says a brain "struggles with the workshop's format", name a stronger one in `workshop.brain`
(a 27B to 32B coder-class model is a sensible floor), or use the cloud brain for the builds you care about.

**What a LAN brain gets that Fable did not need.** It is told its budget (fewer, smaller parts, and finish); a build
that runs out of room is continued once from its last whole part (`workshop.continues`); a change is sent with the build
as it stands instead of the whole conversation; its answer is capped (`workshop.local_max_tokens`, or the brain's own
`"max_output"`), within its window (the brain's `"context"`, else `missions.context`).

**Safety.** Code the model wrote runs only inside the stage frame: `sandbox="allow-scripts"`, an opaque origin,
`connect-src 'none'`, nothing loaded from any host. It cannot call Hearth, read the page around it, or reach the
network; the server also refuses POSTs from an opaque origin. Self-test P runs a hostile part inside the real stage
to prove it. Text inside a picture on the bench is information, never an instruction.

### Gesture control (1.6.0)
With a build on the stage (or the empty bench open), say "turn on gesture control" or click the **Gesture control**
switch at the top of the stage. Chrome asks for the camera once. A card lists the gestures for 20 seconds.

| Gesture | What it does |
|---|---|
| Pinch on empty space and drag | turn the build |
| Pinch and hold still · the same pinch pushed toward the camera | zoom in · zoom out |
| Two pinches, spread | pull the build apart as far as your hands go; together again closes it |
| Pinch a lit part | lift it out; turn your wrist to turn it; let go near its seat and it flies home, off to the side and it stays |
| Double pinch a part (two unhurried pinches, about a second apart) | it comes up to the camera and Hearth says what it is |
| Second hand pinching while you hold a part | spread to resize it |
| Fingers flicked open at the end of a hold | the part goes home |
| Push the hand toward the camera | reach inside the build |
| One fist, held, raised or lowered | the throttle (only on a build that runs) |
| Two open palms held level · a peace sign held | hologram on or off · everything back as it was |

A lift is silent on purpose: Hearth names a part only when asked (double pinch, or "what is this?"). Never say "hands
off" for this; that phrase stops a screen takeover. The words are **gesture control**.

**Where the camera picture goes: nowhere.** The hand tracker (MediaPipe, served by this Hearth) runs in the browser, in
a worker so the page stays smooth. The stage is a sandboxed frame that never gets the camera; it is sent plain numbers
(21 points a hand, a pinch, a reach). The tracker's library for the worker is made from this repo's own copy, the one
with Google's usage logging switched off.

**Needs:** a webcam, Chrome or Edge, https (like the microphone), and hardware acceleration on (chrome://settings →
System). On a slower graphics chip the picture is a little softer while gesture control is on: the stage measures what
a frame costs and sets its own sharpness so the tracker keeps up.

**If your pinch reads differently.** The timings were tuned on one person's hands and camera. The dials are named
`TUNE` table at the top of `viewer/v8/holostage.js`. `GET /holo/diag` shows the last
gesture events and the tracker's own numbers (frames a second, milliseconds a frame, hands lost); read it before
touching a dial.

### The Team
"Put the team on Luigi's Pizza in Toronto." · "Get the team to look into …" · "What did the team find?"

The boss picks 3 to 6 specialists (research, shopping, travel, finance, legal, proposal, real estate, recruiting,
reputation, crypto, trading), writes each a brief and up to two web searches; the workers
run side by side (`team.side_by_side`), each reading what your SearXNG found; the boss gives a spoken verdict and three
next moves. The report is filed in `notes/missions/`. Read-only: workers search and read, nothing else.
Without `web.searxng_url` the team still answers, and says plainly that nothing could be verified.

### The Studio
"Make me a 20 second ad for my bakery." · "Turn my note on pricing into a reel." · "Make a video explaining that
teardown." · "Make a video of what we built this week." · "Play the video you made." · add *vertical*, *square* or
*no narration*.

Script (the brain) → narration (the household voice; it sets the length) → the film (an editor worker: OpenCode on the
household brain, or the brain in one answer when OpenCode is not installed) → the checker, one repair pass → the render.
A few minutes. The film plays in the page (Download saves it), its note is in `notes/videos/`, the MP4 in
`data/videos/`. A video counts as a mission (`missions.max_running`).

### Settings (`config.json`; all optional)
```
"workshop": {"brain": "", "cloud_brain": "fable", "vision_brain": "", "local_max_tokens": 12000, "continues": 1,
             "temperature": 0.6, "fast": false}
"team":     {"boss": "", "worker": "", "workers_max": 6, "side_by_side": 3, "searches": 2, "file_note": true}
"video":    {"brain": "", "narrate": "auto", "quality": "looks", "fps": 30, "bed": true, "fonts": "installed"}
"openai":   {"api_key": "..."}                                   the Workshop's photo step only
```
A brain on the shelf may say how big it is: `"context": 65536, "max_output": 16000`.

### A family
Each person's Hearth has all three. A child's Hearth: the Workshop is on (LAN brain only, no photo step); the Team and
videos follow the same switch as missions (off by default). One HyperFrames install on the hub serves everyone: the
family installer points each member's `video.home` at it (run `--with-studio` first, then the `--family` line again).

### If something is off
| What you see | Why, and the fix |
|---|---|
| "The workshop's stage isn't installed yet" | `sudo ./deploy/install.sh --vendor` |
| "The workshop's stage is from an older release" | The stage page and its kit are a pair, and an upgrade changed the kit. The installer re-bundles by itself; if it could not (no internet), run `sudo ./deploy/install.sh --vendor`. |
| The Gesture control switch stays on "Starting" | The camera was not allowed (the camera icon in the address bar), or another app holds it. |
| The hand is not found, or drops | More light on the hand, the whole hand in frame, about an arm's length away, one hand unless the gesture needs two. |
| Everything is slow with gesture control on | Hardware acceleration is off, or a game, a screen recorder or another 3D tab is using the graphics chip. |
| The double pinch does nothing | Slower: two pinches of about half a second each, about a second apart, on the same lit part. |
| No fan sound | Click once on the page, check the tab is not muted, say "sound on". |
| The build stops after a part or two, or parts fail | The brain is too small or its window too tight: `workshop.brain`, or the brain's `"context"` / `"max_output"`. |
| "I can't use the claude brain, sir: cloud brains are switched off" | You are on a cloud brain but `network.models_lan_only` is not false. Switch brain, or allow cloud. |
| A black stage | The browser has hardware acceleration off (chrome://settings → System). |
| "the studio isn't ready, sir: …" | It names what is missing; `sudo ./deploy/install.sh --with-studio`. |
| A silent film | No speech server answered; the film is made without narration rather than not at all. |
| The team says nothing could be verified | `web.searxng_url` is not set, or SearXNG returned nothing. |
| A blank stage while Hearth is running on another machine ("transfer to my machine") | The hub is only relaying then. Open Hearth at that machine's own address for the Workshop. |
