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

### The Lab (2.5.0)

"Simulate how tides work", "show me what happens when two galaxies collide". The brain writes one, and it runs within half a minute on a large model at home.

| You say | What happens |
|---|---|
| "more mass", "slower", "hide the trails" | a control moves |
| "set the gravity to 5", the name of a button | the same, at once and without a brain |
| "why does it do that?" | an answer from what is on the screen |
| "add a second star", "make it red" | the simulation is changed; "undo that" takes it back |
| "pause it", "continue", "center it", "close it" | at once. Drag to turn, wheel to zoom, right button to slide the picture |
| "show me my simulations", "pull up the tides simulation" | the shelf: `data/lab/`, for each person their own |
| the box at the top of that page | which brain writes the next ones. Without a choice it is `workshop.brain`, or the one you talk to |

**Quick first, thinking only when it is needed.** This is the same for the Lab and the Bench, and for every model:

1. The brain writes a quick version without thinking, and you see it.
2. A mistake goes back to it for a quick repair (two in the Lab, one on the Bench).
3. It checks its own work: a simulation by two pictures, against what the real thing looks like (for that it has to be in `vision.brains`), a part by its sizes, and by pictures if it can see. Small things it corrects at once, and looks again.
4. Only when that wasn't enough does it think, lightly first and harder the second time. What is there stays usable, and if you go on with it, the thinking stops.

**"Think harder"**, said or as a button, does step 4 at once, for looks too. A paid brain doesn't check its own work, and thinks by itself only when its code doesn't run.

What a brain can do comes from its settings, never from its name. It can think when its thinking is switched off there for everyday answers (`{"reasoning_effort": "none"}` or `{"chat_template_kwargs":
{"enable_thinking": false}}` among its extra settings), or when "how hard, to begin with" is filled in: Settings, Brains, edit. A server that refuses a step is asked for the next one, then for a quick answer.
A brain that always thinks, or never can, works as well: it gets quick repairs only, and has no button.

| In `config.json` under `"workshop"` | |
|---|---|
| `"think": false` | never think, for all brains |
| `"think_effort": "low"` | the first step for brains without one of their own. A word (`low`, `medium`, `high`, `max`) is sent as `reasoning_effort`, which most servers and LiteLLM know. The step after it is `high` |
| `"think_minutes": 10` | the longest it thinks about one thing. A slow computer keeps the quick version then |
| `"lab_look": false` | no check of its own work |

A brain at home is slower than one in the cloud, and the Lab says so on the screen while it works. To teach it another style, put a whole answer into `workshop/lab-examples/` and its words into `SHOWN` in `lab_words.py`.

The simulation runs in a frame without an origin and without a network, so what the brain wrote can't reach anything. It needs what the Workshop needs (`--vendor` once, a brain of about 27B
or more) and uses its settings: `workshop.brain`, `workshop.local_max_tokens`. Money, games and code are not for the Lab: "simulate my budget" goes to the brain as before.

### The Bench (2.5.0)
Things one can hold in the hand, made for a 3D printer: "design me a box with a lid that fits", "make me a wall hook", "I need a case for my Raspberry Pi". Needs the modelling engine once:
`sudo ./deploy/install.sh --with-sculta` (about 1 MB from the npm registry, checked against its published sum).

| You say | What happens |
|---|---|
| "pull it apart", "put it back together" | at once, without a brain. Also buttons |
| "show me the inside", "make it solid" | the same |
| "set the wall to 3", or a number in a field | the solid is made anew at once, without a brain |
| "make the walls three millimetres", "a looser lid" | the brain changes the measure |
| "add a handle", "two compartments" | the brain changes the design; "undo that" takes it back |
| "save it for printing" | a 3MF with every piece flat on the plate. "Save it as STL" (or STEP, OBJ, GLB) works too; the last three are saved put together |
| "show me my saved parts" | the shelf: `data/bench/`, for each person their own. The box at the top says which brain designs |

A part begins quick as well, and is thought through only when that is needed: see [the Lab](#the-lab-250).
**Each brain has its own** temperature and effort: Settings, Brains, edit. Without them, what is in `config.json` counts for all: `"workshop": {"temperature": 0.6, "think_effort": "low"}`.
The effort can also be a number from 1 to 100, for a model that counts it so (DeepSeek V4.1 on vLLM does); it goes into the chat template, and other servers ignore it without saying so.

Measured with 12 wishes whose sizes can be checked, one run each on DeepSeek V4.1 Flash: 7 were right at once and 11 in the end, half of them within 30 seconds. Thinking about every one from the start got 9 right.
A 12B model (Gemma 4) got the three it was tried on right in the end, in about three minutes each. One run says little about small differences: "check this brain" shows how yours does.

Sizes are millimetres. A sliding fit has 0.3 mm of room on each side, a printed thread 0.5 mm; the room is a field of its own, so a printer that runs tight is a matter of one number. The page checks that
the solids are closed and that no two pieces share space. It does NOT check overhangs or strength: look at it in your slicer, and don't let a printed part carry a person or hold anything dangerous.

The engine is Sculta, GPL-3.0-or-later, somebody else's program. It stays in `/opt/hearth-sculta`, is handed to the browser unchanged, and runs there in a worker with a time limit of 20 seconds. What the brain
writes for it only describes shapes; it can neither read nor send anything. The Bench uses the Workshop's brain and its switch for children.

### The Camera (2.5.0)
A silent, photorealistic shot of ten seconds: "show me a cinematic volcano", or "make it cinematic" while a simulation or a part is on the stage. It needs two programs of your own on the home
network. Enter them on the Settings page under **Connections, Making: Pictures and Video**. What you type is tried before it is saved.

| Box | What goes in |
|---|---|
| Address | the machine itself (`http://192.168.1.50:9090`) or any name (`http://image.home`). NOT a name with a sign-in page in front of it: Hearth can't sign in there |
| Kind of program | "Find out by itself" is enough: it asks the address what it is |
| Model | as it is called there, or a part of the name. Empty: the first that fits |

| Program | Pictures | Films |
|---|---|---|
| InvokeAI 7 | FLUX.2 Klein and Qwen Image (Diffusers format), SDXL | no |
| ComfyUI | any checkpoint, or a recipe | MiniMax-H3 (image to video), or a recipe |
| one that speaks like OpenAI (`/v1/images/generations`: LocalAI, LiteLLM, sd-server) | yes | no |

**A recipe** lets ComfyUI do anything else, another video model for example: in ComfyUI use "Export (API)", put these words where the values belong, save the file on the hub and give its path:
`{prompt}` `{image}` (the still; only for films) `{width}` `{height}` `{steps}` `{seconds}` `{frames}` `{seed}` `{name}` (for the file name) `{model}`. A film has to be saved as MP4.

In `config.json` it is `"film": {"picture": {"url", "kind", "model", "api_key"}, "video": {"url", "kind", "model", "recipe"}}`.

| You say | What happens |
|---|---|
| "a quick cinematic wave" | five seconds, four steps |
| "... in the best quality" | twenty steps instead of four, several times as long |
| "a vertical cinematic ..." | upright, for a phone |
| "how long will the film take?", "cancel the film" | also on the card in the corner |
| "show me my films", "play the volcano film", "save it" | the shelf: `data/film/`. A film that is there is played, not made again |

How long it takes depends on your cards: on one card made for computing the still took half a minute and ten seconds of film about eight minutes. Hearth joins the queue of both programs, never touches other people's jobs and never switches what a machine
is doing. A copy of each still and film stays in the two programs' own folders.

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
