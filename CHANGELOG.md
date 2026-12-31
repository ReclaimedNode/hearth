# Hearth — changes

Releases are named `hearth-linux-<version>.tar.gz`. The version is in the `VERSION` file, at the top of every
preflight run, and in `/api/status`.

- **Patch** (1.0.**1**): fixes only. Install it and nothing else changes.
- **Minor** (1.**1**.0): new features. Your setup keeps working as it is.
- **Major** (**2**.0.0): something you must do (a config change, a new setup step). The entry says exactly what.

Newest first. Up to 2.2 these notes call the assistant Jarvis, the name this project had first; users, folders and services are the ones a hub had then.

---

## 2.6.0 — 2026-12-30

One hub for servers and for Hearth for Mac. Your setup keeps working as it is, and there is nothing to do.

- **The hub inside Hearth for Mac and the hub on a server are the same program now.** Until now the app's was kept apart, and each fix had to be made twice. On a server everything stays where it was: settings, notes,
  data, logs and backups are in the hub's own folder.
- What only the app uses (`deploy/mac-only.txt`) is left out of an installed hub.
- **An install or update no longer empties the activity log.** Self-test AJ wrote its own made-up log and films into the first person's `data` folder, so "what did we do" and the briefing forgot what was before the last update.
  The made-up films it left (`data/videos/morning-bakery-...`) can be deleted.
- **The page no longer flickers when an answer comes up in a low window.** The bars above it were opened and folded many times a second, for as long as the answer stood there.
- **A story is no longer answered "I nearly told you that was done".** What people do in a story, a poem or a joke isn't taken for something the assistant claims to have done. A joke and an order in one sentence are still checked.
- The color swatches in the left panel have clean corners.
- **The browser tab has an icon:** Node, the Reclaimed Node mascot, on the pages before signing in too.
- **Many notes are no trouble any more.** Finding out which notes name each other took a minute with 1,000 notes and more with each one, at every start and every "remember that ...", which then failed. It takes a third of a second now, and 3,000 take one.
  The index is replaced whole, so a question asked at that moment doesn't meet half of it.
- **Notes, memories and lamps are found in every script**, also in Russian, Greek, Arabic, Hindi, Thai, Chinese, Japanese and Korean, and "cafe" finds "café". Asked for a lamp with such a name, the hub used to mean all of them. A long sentence without spaces can be remembered too. "Ok" with a "but don't" in another
  language behind it is no longer taken for a yes.
- **A daily briefing or reminder stays at its time when the clocks change.** It was an hour off from then on.
- **A long number doesn't hold up the hub.** 5,000 digits in an answer kept it busy for more than ten seconds before a word was said.
- With PostgreSQL the hub no longer writes its list of files to the disk every five seconds when nothing has changed.
- **Away from home, the first questions after an update are no longer refused.** With Cloudflare Access, an app that opened right after a restart of the hub could say "Your hub answers on your home network only" for a moment: it asks several things
  at once, and only the first one waited for Cloudflare's signing keys. Now they all do. Nobody got in who shouldn't.
- When somebody's hub is restarted in the middle of an answer, the page hears so at once and doesn't wait half a minute. Odd requests get an answer, and a damaged data file counts as an empty one.
- A question takes about a third of the time it did on a hub that was used for years, before the brain is asked. In Hearth for Mac a model that was just loaded isn't loaded again because two asked for it.
- New self-tests, which run in the repository only: **BL** (a server has nothing of the app in it), and **BC**, **BG**, **BH**, **BI** for the hub inside the app.

## 2.5.3 — 2026-12-30

Only the weather. Your setup keeps working as it is, and there is nothing to do.

- **A forecast is kept for at least 3 hours**, or longer when MET Norway says so. They changed their terms on November 5, 2026: half an hour is enough in the Nordic region only, and Hearth asked again after about half an hour everywhere.
  "Now" is still the present hour: a forecast holds every hour of the next days.
- **It is kept across a restart**, in a file of its own that only this person's hub can read (`data/weather.json`). Old forecasts are removed from it, and a damaged file does no harm.
  In a family each person's hub keeps its own.
- **When MET Norway says no, Hearth leaves them alone for a while**, for every place: half an hour after "too many requests", three hours after "refused", longer if they ask for it. Until then it uses the forecast it has, if that was read in the last
  12 hours, and says from when it is. Otherwise your search does it, or it says that the forecast could not be read.
- Two questions about one place at the same moment send one request. Forecasts travel packed (gzip), and a redirect is followed, but only within met.no.
- Self-test **BJ** has 62 checks more.

## 2.5.2 — 2026-12-29

Listening works the way one expects, and stories are stories. Your setup keeps working as it is. 2.5.0 and 2.5.1 were not published by themselves: if you come from 2.4.7, everything under them is new to you as well.

- **"Stop" stops it.** Said twice, politely ("okay, stop", "can you stop?"), misheard as "top" while it has paused, or with some of its own words picked up around it. A short "stop, stop" over its voice used to be lost in a long recording of
  that voice; now a short, loud sound while it talks is read by itself at once. "Stop the timer" is still a request.
- **You can see that it hears you.** While somebody talks, the label says HEARING YOU and the orb swells with the voice. What was taken for a question stands under the orb. When it wasn't, it says what it heard and that the name was missing,
  or that it is still busy.
- **It only answers to its name.** Say it before each request, or say it alone and then the request. Until now a sentence after an answer needed no name, so it could take other talk for one. "Relaxed mode" brings that back, and
  the 📡 button is still a conversation without names. "Stop" never needs the name.
  Talk *about* it ("I told Hearth about it", "Hearth is slow today") is no longer a call, and people talking while it speaks don't interrupt it: "stop" and its name do. When something goes wrong while you are only listening, it says so aloud.
- **No stutter in "Listening mode activated".** The microphone opens first, then it speaks.
- **It waits when you stop to think.** "Tell me about… my note" is one sentence now, not half of one.
- **Stories, poems, jokes and ideas** come without a word about notes and sources, and may be as long as you ask for. What really happened to you, your family or your home is still never made up.
- It no longer says which brain it is unless you ask. Its own earlier answers no longer teach it to: what they said about brains and missing sources isn't sent along with the next question.
- **The Tools panel uses the name you chose**, too: where the to-do and shopping lists are kept, in the setup hints and in what each tool does. "Keep my list in Friday" is understood when that is its name.
- **"Show me around."** The page grows dark and one main button after another is lit, with a few words beside it: Next, Back, Skip. It comes by itself once for each person in each browser, so **you see it once after this update**; after that from
  Help, or when you ask for it. Buttons you don't have are left out. It waits while a window is open or somebody is typing or talking.
- **The time, a sum or who wrote Hamlet is simply answered**, without a word about notes and without an invented source like "[sir's message]". Sources are for facts about you, your home and work, and for anything recent. Such remarks in
  earlier answers aren't sent along any more.
- **What changes all the time is looked up straight away**, when web search is set up: prices, who won, who is in charge, the newest version. Before, the brain was asked first, and whether the web was tried hung on how it said that it didn't know.
  "It isn't there" is understood in more words now, but a question about your own things doesn't go to a search engine for it.
- **A real weather forecast**, from MET Norway, with or without a search server: now, today and tomorrow, or the days you ask for. Until now it was read together from whatever pages a search found. Say "home is Kansas City, Missouri" once, or
  type it in Settings, Connections, Web search. Only when you ask, the place goes to Wikipedia (where is it?) and to MET Norway; if they can't be reached, your search does it as before.
- **Web search without a server of your own:** a free Firecrawl key (four boxes and the steps, in Settings, Connections, Web search), or only Wikipedia. Both are off until you choose them, and your SearXNG stays first. Children's copies never use Firecrawl,
  which has no strict filter. A new hub that says "not now" to web search keeps the weather and can still read a page you name.
- **Fixes from a code audit before the release** (self-test BK):
  - Questions that name somebody at home, or that only your household can answer ("when is Quinn's appointment", "what's our alarm code"), are no longer sent to a search engine by themselves. Say "search the web for ..." if you want that.
  - A request with a header that can't be read is refused and its connection closed. Since connections stay open (2.5.1), its body could have been taken for the next request. A program that asks before it sends a large body (curl does) gets
    its go-ahead again; since 2.5.1 it got nothing.
  - "Remember that I live in Kansas City" is for the weather as well, "... with my wife and two kids" isn't part of the place, and a street with a number isn't looked up anywhere.
  - A grown-up's yes that couldn't be saved is no longer said to have been given: the child's question stays open.
  - A web page that was cancelled while it was rebuilt is no longer kept as a finished one. In a family, a hub that is away for a moment no longer makes the page say that the work is lost.
  - "Do I have a story meeting today?" is no wish for a story. The screen takeover searches with your own SearXNG. The 3D libraries also install where programs may not run from /tmp.
- **"Hey, Hearth." and then a pause** is only the call; "hey" was taken for the whole question, and the real one was lost.
- New self-tests **BD**, **BE**, **BF** and **BJ**.

## 2.5.1 — 2026-12-29

Faster pages, and fewer lost things. Your setup keeps working as it is. 2.5.0 was not published by itself: if you come from 2.4.7, everything under 2.5.0 is new to you as well.

- **Opening Hearth again takes 0.3 seconds, also from far away.** The browser keeps the page's scripts and no longer asks about each of its hundred files at every visit. Each script has an address that says what is in it, so
  after an update the page names new addresses, for the files that changed and for nothing else. The page itself is asked about every time, and your notes are never kept. `pagekeep.py`.
- **A connection stays open for the next request** in a hub without a family, too. From far away the first visit is a third shorter.
- **Against 2.4.7**, both on one machine, a simulated line of 20 megabits, the middle one of five tries, from the click until the galaxy is there. *At home (5 ms)*: first visit 3.1 to 0.6 s, later ones 0.5 to 0.3 s. *40 ms away*:
  3.9 to 1.0 s, and 1.3 to 0.3 s. First visit 7.0 to 1.1 MB, later ones 880 to 33 KB; an open page 146 to 19 KB a minute.
- Measured on a line of 20 megabits with stand-ins, from the click until the galaxy is there, the middle one of seven tries. *Without a family, 40 ms away*: first visit 1.52 to 1.04 s, second 1.31 to 0.27 s. *At home (5 ms)*: first
  0.68 to 0.64 s, second 0.38 to 0.25 s. *With a family*: the first visit as before; the second at home 0.37 to 0.26 s, 40 ms away 0.78 to 0.30 s.
- **Closing the Workshop while it builds doesn't lose sight of it.** A card in the corner says how far it is and when it is ready, as in the Lab. "Do it in the background" works there too.
- **A restart of the hub no longer costs a whole Workshop build.** Each part is saved as soon as it is written. Open the build again and say "carry on".
- A long brain name ends in dots on the page and stands whole in its tooltip.
- **The apps can see what a hub can make**: `features.makers` in `/api/v1/hello` names simulations, parts, films and the Workshop, for each person. Apps that don't know it go on as before.
- **A child's question to the grown-ups waits as long everywhere.** The buttons in the apps count for the whole quarter of an hour, not only for five minutes, and also when something else was said meanwhile. Whoever
  answers second hears who was first: "Robin already said yes to Quinn." Before, that yes went to the brain as ordinary talk. The other grown-ups see the answer under the question, and no phone rings for it.
- **"Your film is ready."** A simulation, a part, a film or a build that was asked for and whose page is closed says so in the conversation and on the phone, with a link, or says why it didn't come off. One message each, none
  while a page shows it. `ready_link.py`.
- **A part can be saved from inside an app.** In a window of its own a file for the printer comes from an ordinary address (`/bench/file/<id>.3mf`, also STL, STEP, OBJ and GLB), so an app that can't save what a page made itself can
  save it too. The newest of each kind is kept with the part and goes when the part is deleted. A film can be fetched the same way (`/film/play/<id>?dl=1`).
- **A film has a page of its own**, light enough for a phone: how far it is, then the film, with Save. `/film-open.html?id=…`
- **Simulations and parts on a phone**: nothing lies over the picture any more, a phone on its side has its panels at the edges, and long units are no longer cut off. The family's name plate stays away from these pages.
- **A finished film can be saved right from its message in the app.** For apps: a message may have `downloads` (name, address, size); the address works only for the person whose message it is (`GET /api/v1/files/<id>`, `features.downloads`).
- For apps: a question's `action.until` says when it runs out; `features.ready` in `/api/v1/hello`.
- New self-test **BB**.

## 2.5.0 — 2026-12-28

New: the Lab. Your setup keeps working as it is. The 3D kit is bundled again once during the upgrade (about a minute, it needs the internet).

**Lighter and faster**

- **The page is a seventh of its size**: 1.0 MB instead of 7.2 MB the first time. Scripts travel packed, a drawing library of 2.3 MB that nobody used stays at home, and the picture in the corner is no
  longer 1.4 MB. On a line of 20 megabits the galaxy was there after 2 seconds instead of 4. Its files are asked for all at once.
- **The second time it is a ninth**: 110 KB instead of 1 MB. A browser asks whether something has changed and mostly hears "no". That never worked for the pages in a household's own name.
- **An open page asks for less**: 18 KB a minute instead of 153.
- Simulations and parts think only when a quick answer wasn't good enough (below): on our large model half of the parts were there within 30 seconds.

**When a brain is off, or costs too much**

- **Another brain steps in.** When a brain at home can't be reached, the next one at home that did well in its check answers, and says so once: "The big one isn't answering, sir, so the Mac is standing
  in." It takes three seconds at most to notice, and the first one is back by itself. A paid brain never steps in. A child's Hearth stays with its one brain unless a master allows another for everyone:
  Settings, Brains, edit. `"standby": false` in config.json switches it off, a brain's name there puts that one first. `standby.py`.
- **What paid brains may cost in a month**, for the household and for each person: Settings, Brains. It counts what was spent, and when a limit is reached a brain at home answers instead, or Hearth
  says why not. It is counted from list prices, so set a limit at the paid service too. A hub for one person: `"money": {"month": 20}`. `money.py`.
- **Is it still the model that was checked?** When a server at home has another model under the same name, or holds fewer tokens than Hearth thinks, Settings and the health page say so. LiteLLM doesn't
  tell this about the servers behind it.
- **Screen takeover gets to know its model.** A model it hasn't met is shown a drawn screen once, in up to four sizes: that takes a minute or two and tells Hearth how the model counts (dots or thousandths),
  which size of picture suits it, and whether the close-up helps. Nobody has to know about `coords` any more, and what stands in config.json still counts (`coords`, `width`, `grid`, `closeup`).
  A place that is written in two pieces is read now, and a model that only describes a button is asked once more where it is. So newer screen models can be used (`deploy/MODELS.md`).

**New things to do**

- **"Simulate a double pendulum."** The brain writes a small simulation by the real equations, and it runs on a stage over the desk with sliders, switches and live numbers. One sees
  which part it is writing. Also "show me what happens when two galaxies collide".
- **Talk to it.** "More mass" moves a control, "why does it do that?" is answered from what is on the screen, "add a second star" changes the simulation, and "undo that" takes the
  change back. "Pause it", "center it" and "set the gravity to 5" happen at once, without a brain. The right mouse button slides the picture.
- **It repairs itself.** A simulation with a mistake goes back to the brain with the error, twice at most. A change that breaks it is taken back.
- **It looks twice.** A brain at home that can see gets two pictures of its new simulation and improves it once, while the first version goes on running. It takes about as long as
  writing it did. What you moved stays moved, and "undo that" brings the first one back. `"workshop": {"lab_look": false}` switches it off. A paid brain is never asked for it.
- **Fifteen worked examples** in `workshop/lab-examples/`: a black hole, a tornado, colliding galaxies, an engine, a pond, the northern lights, lightning, a snow crystal, a storm at sea, a heart, a cell, a reaction, the solar system, a rocket and a circuit. The two nearest to a request go along with it. The room has
  proper light with reflections, a sky, ground, noise and heat colours of its own. A brain with less than 48,000 tokens of context gets one short example instead.
- **The room looks after the light.** When a good part of a 3D picture is burnt out to white, light and glow are taken back until there is something to see; a picture that is nearly black gets more.
- While a brain at home works, the Lab says that it runs on your own computer and takes longer.
- **Choose who writes them.** On the page with your simulations is a box with every brain you may use, the paid ones marked. Each person has their own choice, and each simulation says who wrote it.
- **A shelf of its own.** "Show me my simulations", "pull up the pendulum simulation". Each person has their own, and nothing is asked again to open one.
- **What the brain wrote runs in a sealed room**: a frame without an origin and without a network. It can't reach the page, your notes, your network or the internet.
- It uses the Workshop's brain, its 3D kit and its switch: somebody without the Workshop has no Lab.
- The idea of simulations in a sealed window with controls drawn by the page comes from Zubair Trabzada's public prompt pack; the code and the instructions are this project's own. So does the idea of the Bench.
- **The Camera: "show me a cinematic black hole"**, or "make it cinematic" while a simulation runs. The brain writes the shot, InvokeAI makes the still, and ComfyUI with MiniMax-H3 lets exactly that
  still move for ten seconds. A card in the corner says how far it is while one goes on with other things. Both programs are your own, on your home network: Settings, Connections has a
  place for **Pictures** and one for **Video**. An address is enough, Hearth finds out what kind of program it is; other models, other programs and your own ComfyUI workflows work too. Without them there
  is no Camera. `film_link.py`, `film_makers.py`.
- **Who may hand over a computer**: without `"hands": {"people": [...]}` only somebody called Sam could, a name from the examples. Now it is everyone the Hearth is for; a child still needs a grown-up to
  switch it on. The same for moving Hearth to another computer.
- **Screen takeover looks twice, where that helps.** Before a click on a large screen it can take a close-up of the place, as sharp as the screen really is, and point once more. It needs the new Jarvis Hands on
  the computer (download it again under Tools); an older one, and the Mac app, work as before. `"hands": {"closeup": true}` or `false` decides it by hand.
- **Claude in the shipped settings is Opus 5.6.** Yours is never changed by an update: Settings, Brains, edit.
- **Standing orders for the takeover**: "when you take over, always use Safari". Each person has their own, ten at most; "what are my standing orders?" reads them out.
- **The last click on Send, Post or Publish is yours too**, as it was with buying and deleting.
- **Claude at the wheel, if you want**: "take over with Claude and ...". Off until config.json names a Claude brain: `"hands": {"claude": "claude"}`. The question before it begins says that pictures of the
  screen go to Anthropic and what it may cost (`claude_dollars`, 1.00 a task; `claude_steps`, 60). Tested with a stand-in, not yet with the real one. `hands_claude.py`.
- **"Check this brain": what may you expect of your model?** It gets short tasks of every kind, and the results are run and measured: speed, talking and the house (does it call the right tool with the right
  values?), long texts, pictures, three simulations that have to run and move, three parts that have to have the size that was asked for. For each job it says good, works with limits, or not
  recommended. Tick only what you want to know. Failed attempts are kept with their code and error ("What went wrong"). The picture and video programs have a check of their own: a
  brain that sees says whether the pictures show what was asked for, and the film is played and measured. Hearth says so before a job that this brain did badly at. `exam_link.py`.
- **Local or cloud.** Every list of brains says it, and one can say it: "switch to the local DeepSeek", "use the paid one". Just "DeepSeek" is the one at home. Hearth goes by the address; for a router at home
  (LiteLLM) that passes on to a paid service, a master sets it: Settings, Brains, edit. Then it counts as paid everywhere: for the limits, for work that has to stay at home, and for "the best one".
- **Temperature and thinking effort (where it begins) belong to a brain now**, for making things: Settings, Brains, edit. What suits one model spoils another. Empty: as in `config.json`, then Hearth's own (0.6 and `low`).
- **Which brain does which job.** Settings, Brains: simulations, parts and pictures can each have a brain of their own for the whole household, with one button for "the best one for each". A brain
  has to reach "works, with limits" in its check first; one that did worse or was never checked is refused, until one says "use it anyway". On the server nobody asks: `sudo ./deploy/setup.sh family --brain-for lab=big`, or `"workshop": {"lab_brain": "big"}` in config.json.
- **It goes on in the background.** Close a simulation or a part while it is being made, or say "put it in the background": it becomes a small card in the corner, one does something else, and Jarvis says when
  it is ready ("open it"). The card is there again after the page was loaded anew. Films work like that from the start.
- **The children's switches.** Settings > People has one line per feature for each child, with three levels: Allow, Ask a grown-up, Off. With "Ask", the child's assistant puts it
  to the grown-ups (Yes and No in the apps, a word to their own assistant, or the Settings page). A yes holds for an hour, for messages, money and locks ten minutes, and the
  child then says it again. Nothing changes until you change a switch: what a child could do before stays as it was. `kid_limits.py`, `kid_link.py`.
- **Screen takeover works longer at a stretch**: 400 steps and 25 minutes instead of 25 steps and 5 minutes (`hands.max_steps`, `hands.max_seconds`; a config that names them keeps
  its own). It lets go by itself when it does the same thing twelve times in a row, and one failed answer from the model is asked for again. Hearth for Mac still ends a takeover
  after 15 minutes. The Python helper needs its new version for more than 15.
- **The Bench: "design me a box with a lid that fits."** A real solid appears in separate pieces, with real room between them. "Pull it apart" shows how it fits together, "make the walls three
  millimetres" or a number in a field changes it, and "save it for printing" gives a 3MF with every piece laid flat side by side (also STL, STEP, OBJ and GLB). The page checks that no two pieces share
  space; when they do, or when the script has a mistake, it goes back to the brain, four times at most. A rounded edge that can't be is simply left out.
  Nine worked examples in `workshop/bench-examples/`. `bench_link.py`.
- **Quick first, thinking only when it is needed**, for simulations and parts alike. The brain writes without thinking, corrects what doesn't run, then judges its own work and corrects that too. Only when that wasn't enough does
  it think, lightly first and harder the second time, ten minutes at most; what is there can be used meanwhile. **"Think harder"**, said or as a button, asks for it at any time. It goes by what the settings of a
  brain say it can do, never by its name: servers that know `reasoning_effort`, templates with a switch of their own, models that count from 1 to 100, Claude, and the ones that always or never think.
  `"workshop": {"think": false}` switches it off; `"think_effort"` and `"think_minutes"` say how hard and how long. New self-test AX with model servers of each kind.
- The solids are made by Sculta, an open source modelling engine, in your own browser. `--with-sculta` puts it into `/opt/hearth-sculta` once (GPL-3.0-or-later, somebody else's program in its own
  folder, not part of Hearth, used unchanged). Without it "design me ..." goes to the Workshop as before.
- New self-tests **AS**, **AT**, **AU**, **AV** and `test_panels_lab.py`.

**Put right after a code audit** (self-test **AZ** has a check for each)

- **The sealed rooms had a way out.** What a model wrote could send small packets by WebRTC, which the rules for a page don't cover. In the Lab's room and on the Workshop's stage now only the scripts run that stand
  in the page itself, so nothing can open a second page with fresh tools. Rebuilt pages and built apps have a guard in front. An app that is opened in a window of its own can still send that window
  to another address, as any page can. `sealed.py`.
- **The last press is yours with other keys too**: Ctrl+Enter, Cmd+Enter, a shortcut that sends, a typed text that ends with Enter.
- **Half an answer no longer counts as a whole one.** When the line breaks, it is asked once more, and then another brain steps in. That also happens when a server hangs up, or sends a web page.
- **Money**: a paid service that doesn't report its tokens is counted by the length of the answer. Limits are kept over a restart, and what was spent is known again when a copy lost its note. "$1,000" is a thousand
  dollars, not one. A paid brain that is off is mentioned once in each outage.
- **A child's Hearth never gets the key of a paid brain** that is known only by its address.
- **"Switch to Qwen" means a Qwen.** Fixed nicknames pointed at whatever stood in a certain place. Now a brain is found by its name, its label or its model, and if there is none, Hearth says so. Nicknames in your own
  `brain_aliases` stay as they are and come first.
- **Services that want `max_completion_tokens`, or no temperature, work**: what a server refuses is learned from its answer, not from its name.
- **"Check this brain" always ends**, also when a server talks nonsense or the disk is full.
- **A screen model that hits too little** is examined once a week, not before every takeover, and one hears that it will often miss.
- **Reflexes ask all questions of one check in one request.** With the model now suggested, Gemma 4 E2B, that gets 65 of 66 test questions right instead of 58, and is quicker. `"ask": "apart"` in the `reflex` block brings the
  old way back; some models do better with it. A server that can't do the new way is asked the old way by itself. **A reflex server that doesn't say how sure it is (logprobs) no longer counts as fully sure: its answers are left out.** Hearth waits 0.55 seconds for
  them now, not 0.4: with many notes and a busy server they came too late. If your `config.json` has `"deadline_ms": 400` under `reflex`, take that line out; an update doesn't change it.
- **The Workshop builds what was asked for.** The photographer's studio it uses for things was sometimes taken for the thing itself: "a windmill on a hill" became a "Studio Mirror Camera". Hills, windmills, barns and woods get a sky now, too.
- "Think harder" and repairs work again after a stop. The film of a face is loaded once, not at every visit. How long a film takes is said from the last one made here.

**And after a second look** (self-test **BA**)

- **A slow brain is waited for.** The page gave up on a change after four minutes while the hub went on. Now it follows the hub for as long as that takes, shows that it is still working, and shows the result, also after the
  page was loaded anew. The same in the Lab, on the Bench, for films and for Workshop builds. When Hearth itself doesn't answer, or was restarted in the middle, it says so.
- **A Workshop build whose line breaks goes on** after the parts that are whole: the same brain is asked once more, then another one at home. A web page is written again from the top. If nobody can finish it, Hearth says
  that it isn't all there, and half a page is not kept.
- **Tokens that were sent before** can have a price of their own for paid services other than Claude: Settings, Brains, edit, `4 / 20 / 0.4`. Without it they count in full, as before.
- **The health page shows which brain is off**, since when, and which one answers instead.
- **The setup papers fit every household**: made-up names and addresses, and no machine that only we have. Screen takeover no longer has a built-in address: `hands.url` has to be set (yours stays as it is).
  Hearth Texts on a Mac has to be told where Hearth runs: `install-mac.sh --hub <address>`. `deploy/MODELS.md` says which defaults were made for one kind of model, and what changes them.

## 2.4.7 — 2026-12-27

A family can say how big each of its models is. Your setup keeps working as it is.

- **Settings page, Brains, edit: "context size" and "longest answer".** A family's brains are kept on that page, and it forgot both numbers, also when they stood in
  `config.json`, as `deploy/MODELS.md` advised. So the Workshop, the Studio and missions took every model at home for a small one. With "longest answer" at 32000
  instead of the usual 12000, a large model built cities of 18 parts on average, where it had stopped at 12.
- **Missions go by the size of the brain they run on**, and no longer by one number for all of them. `missions.context` counts for a brain that doesn't say.
- **Missions pass on a brain's extra settings**, as the rest of Hearth does. A model with `{"reasoning_effort": "none"}` still thought out loud when it built an app,
  and could use up its whole answer before it wrote a file.
- A mission's worker always works in its own folder, also when Hearth was started by hand from another one.
- Leave the two boxes empty and sizes are as before.
- Self-tests **X**, **B** and **J** cover it.

## 2.4.6 — 2026-12-27

Installing and updating take minutes less. Your setup keeps working as it is.

- **The self-tests run side by side.** They spend most of their time waiting, not working, and ran one after another: 6 minutes 47 seconds on two processors,
  now 75. Every test still runs and no time limit was shortened. Three run for each processor, six at most, and two where less than 2 GB of memory is free.
  `JARVIS_SELF_TESTS=1` runs them one after another, as before.
- **A self-test that fails beside others is tried again alone**, and that answer counts: a busy machine is no reason to take an update back. One that is really
  broken still fails.
- **The test of the household's own phone line takes 24 seconds instead of 102.** Its pretend caller missed what the assistant said first and sat waiting for
  more, and three pretend calls never ended. The same 78 checks.
- The installer's bar knows how long the new way takes.
- Self-test **Y** covers it.

## 2.4.5 — 2026-12-27

From the second penetration test of the public demo. Your setup keeps working as it is.

- **Pages say what they may use.** The sign-in and the Settings page can no longer ask for the camera, the microphone, the screen or your location, and the
  hub's own page only for the first three, which hearing, gestures and looking at your screen need.
- **Browsers remember for a year, not half a year, that your hub is reached over https**, and hear it with every answer. Only for the hub's own name: nothing
  changes for whatever else you have under your domain.
- The sign-in's pages refuse plug-ins in so many words.
- Self-test **AR** covers it.

## 2.4.4 — 2026-12-27

From a first penetration test of the public demo. Your setup keeps working as it is.

- **The hub no longer tells visitors what it is made of.** A kind of request that Hearth has no use for (`OPTIONS`, say) was answered with Python's own error
  page, and the `Server` line of every answer named the Python version. Now there is a short, plain "not allowed", and the line says only `Hearth`. The same
  goes for garbled requests.
- Self-test **AR** covers it.

## 2.4.3 — 2026-12-27

- **A website teardown always cleans up after itself.** On a slow machine some of the browser's helper programs could outlive it for a moment and write its
  temporary folder anew, and self-test AK then failed now and then. They are stopped too now, and a folder that still stays goes with the next teardown.

## 2.4.2 — 2026-12-26

Found in a practice install on an empty server. Your setup keeps working as it is.

- **The self-check no longer fails on a new hub.** Two of the self-tests (T and U) looked for file names that only hubs from before 2.3.0 have. Nothing was
  wrong with the hub itself.
- **A woman's face speaks with a woman's voice also when the browser does the talking**, as it does where no speech server is set up. It was always a man's.
- **The installer asks about web search once**, not twice: set one up here, use your own, or not now.
- "Not now" is a choice of its own where it asks how people reach the hub, and Enter means it. It was hidden in the line about a reverse proxy.
- A failed check is shown in two lines at most; the rest is in the log.

## 2.4.1 — 2026-12-26

Only for a public demo hub; nothing changes on any other.

- **The demo says what it really can do.** It offered visitors lights, mail and a calendar, which it doesn't have. Now it names reminders, timers, lists and
  its sample notes, and says kindly that the rest needs a hub at home.
- It no longer calls everybody "sir".
- Choosing a face or the orb in the phone apps works there too. The nightly emptying puts it back.

## 2.4.0 — 2026-12-26

Your setup keeps working as it is.

- **The self-check no longer fills your Workshop with desk lamps.** At every install and update it builds a small lamp, to see that the Workshop works, and it
  left each one among your saved builds. Now it throws it away afterwards, and the lamps from before are taken off your shelf when the hub starts. One
  that you changed stays.
- **Saved builds can be deleted:** a Delete button on each one, which asks once more before it does it.
- **A public demo hub**, for trying the phone app or for an app store's reviewer: `sudo ./deploy/setup.sh family --demo on`, on a machine of its own. Nobody
  counts as at home there, only the app's own addresses are answered, every visitor has a limit, and it is emptied every night. It refuses a hub that is
  connected to anything real. How to: `deploy/sections/DEMO.md`. No other hub changes.
- Self-test **AR** covers both.

## 2.3.0 — 2026-12-26

Your setup keeps working as it is, and your assistant keeps its name. Nothing on a hub that is already installed is renamed or moved.

- **New hubs are called Hearth on the inside too.** The hub's own Linux user is `hearth-hub`; the family's folders, users and services start with `hearth`
  (`/opt/hearth-family`, `hearth-frontdoor`, `hearth-update`). A hub installed before this version keeps `jarvis` for all of them, for good. Which of the
  two a machine has is in `/etc/hearth/names`; no such file means the old names.
- **The documents and the installer say Hearth.** Where a document names a user, a folder or a service, it has the new names and says what an older hub calls them.
- **A backup from an older hub can be put back on a new one**, and lands under the new names.
- A new person can't be added under a name the hub uses for itself (like "Backup" or "Door"): it says so, and you pick another.

**Orders from a phone call reach the apps.** 2.2.1 said that an order given without your phone code "waits for your yes in the app", but only Telegram and the
main page ever heard of it.

- The question is now a message in the phone apps with **Yes** and **No**, and a notification with the same two buttons. The apps need no update.
- The buttons work for as long as the order waits, which is a day, also after other messages. A newer order makes the older one's buttons dead.
- What came of it arrives in the apps too. So does the question whether a booking should go on your calendar.
- One yes does it once, however often it is tapped. A yes from Siri or the widget is still refused, and if another question is waiting, it says so and does nothing.
- **Fixed:** when a second call left an order within five minutes of the first, a yes to the first question did the second one.
- A phone code that somebody says in the middle of an order is not shown.
- An order that waits is forgotten when the hub is restarted or updated; a tap then says that nothing was done.

Still called Jarvis, because changing it could break apps and computers that are already connected: labels inside the messages between the hub and its apps,
some file names, and the helper for driving a computer ("Jarvis Hands").

## 2.2.1 — 2026-12-26

Your setup keeps working as it is.

- **Fixed: no film was kept.** In 2.2.0 the Studio made a film and then stopped with an error just before saving it. The self-test on hubs with the Studio
  showed it as "P ... the Studio: script, write, check, render".
- **Fixed:** a film from one of your notes is told from that note again.
- **Fixed:** in the Workshop, the buttons at the top (Saved builds, Gesture control) were covered by Help, History, Tools and the others. Those step aside
  now while the Workshop is open. On a phone, the Gesture control button is gone; "turn on gesture control" still works.

**Security.** A second audit found nothing critical and nothing high. Six smaller things are fixed:

- **A briefing can't be told what to do by a mail.** What is looked up for "good morning" and "check my mail" holds other people's words. A tool that reaches
  out of the house asks first after them.
- **A child's switch for calls** holds on every button of the page: "call me", "ring me when it's done", the briefing by phone, urgent calls, "my number is".
- **The browser a film is drawn in** reaches this machine only (not with `video.fonts` set to `web`).
- **Writing into a spreadsheet** asks first when a mail, a document or an app's answer was read just before. You will notice this one.
- **A web proxy on the hub's own machine** is also understood when it names its visitor in the `Forwarded` header; one that names nobody lets nobody in.
- The installer prints only a plain name and plain numbers from the hub's own files.

And what the audit had left to be decided:

- **Orders on a call that your assistant made to you need your phone code.** Somebody else may have picked up. Key it in, or say it, on the household's own
  line; it is the code you use when you ring your assistant (`telephony.pin`, or your own six digits in a family). Without it nothing is done: the order
  waits for your yes in the app, for a day. The same holds for what you decide while the morning briefing is read to you. A line at Retell never asks for the
  code, because it would pass through another company: there the order always waits for your yes.
- **On a hub without a family, pairing a phone with Telegram and changing "my number" need the settings passcode.** Until now any browser at home could do it.
  Open the Settings page, type the passcode, then say it again.
- **Wrong passcodes:** all IPv6 addresses of one device count as one, so a single device can't use up everybody's tries.
- **UniFi:** ticking "it has its own https certificate" asks for the key again, like a new address does.

Changed: the examples in the settings and the documents have plain names now. The second example brain is called `second`; it was `170hx`. A hub that has a
brain of the old name keeps it, and your own nicknames (`brain_aliases`) come first when you say one.

Taken out: addresses the new main page never calls, phrases for a voice service this project doesn't have, and old names in comments.

## 2.2.0 — 2026-12-26

Your setup keeps working as it is. Two things to know before you install it:

- **Telegram starts by itself if a bot token is in your settings.** It never started before, because of a fault. Take the token out if you don't want it.
- **The Retell hotline is gone** (calling Jarvis on Retell's number). Its settings are removed. Calls that Jarvis makes for you work as before.

The last files that came from the original author's packages are written again for this project: the main page, the Workshop, films, website teardowns,
missions, the focus timer, the reflex panel, the camera and gestures, the telephone, Telegram, and Google mail and calendar. They look and work as
before. Along the way these faults went away:

- **Reminders:** "remind me tonight at 9" means 9 (it was always 8), and "next week at 3 PM" means 3 PM (it was 9 AM).
- **Calendar:** deleting an event names the event and its time first, and deletes exactly that one. A day it doesn't know is no longer taken for today.
- **Telephone:** a plain yes after a booking puts it on your calendar. "Call me every morning at 8" also works on the household's own line.
- **Speaking:** "you don't have to read it" really keeps him quiet until you ask him to read again.
- **Telegram:** long answers arrive in full with the voice on, and the report of a call arrives once.
- **Workshop:** "put a red roof on it" changes the roof instead of undoing the last change. On a phone, buttons and cards no longer cover each other.
- **Missions:** a job that failed no longer says "running" for ever, and "open the app you built" opens it.
- **Teardowns:** the picture of the page is back, and "stop" really stops.
- **Camera:** "rate my plan" and "tell me a joke" no longer open it.

## 2.1.4 — 2026-12-26

Your setup keeps working as it is.

- **Fixed: the lights went out, and the answer was "I'm afraid that is beyond me, sir."** When the brain ended a finished job with a stray mark meant
  for the hub, the hub took it for a refused request and said so. What the tools really did now decides the answer.
- **"Turn off all the lights" is one order** to Home Assistant for every light, instead of one lamp after the other. The answer names lamps that are still on,
  and lamps that Home Assistant knows as switches: those are left alone unless you name them.
- **"Tell Home Assistant to ..." is an order.** Before, the brain could answer that it had no way to do it, without trying.
- When Home Assistant is slow to answer, the hub looks at the device before it says anything went wrong.

## 2.1.3 — 2026-12-26

Your setup keeps working as it is, with one exception: a family whose web proxy or tunnel runs on the hub's own machine and that opens the hub to the
internet now needs Cloudflare Access for that (`sudo ./deploy/setup.sh`, "away from home"). Until then only the home network gets in.

- **Security, for a family hub with a tunnel or web proxy on the same machine:** visitors from the internet were taken for somebody at home and got as
  far as the sign-in page without passing Cloudflare Access first. They still needed a name and passphrase. Now they are turned away, as they always
  were when the proxy ran on another machine.
- **Fixed:** with Tailscale chosen in the installer, the household's own phones were turned away. A hub whose name ends in `.ts.net` now lets in the
  devices of its own tailnet, and still nobody who comes through Tailscale's public Funnel.
- A web proxy the hub was not told about can no longer make an internet visitor look like a machine at home.

## 2.1.2 — 2026-12-26

Your setup keeps working as it is.

- **Fixed:** in a family, the installer called the assistant by the name in `config.json`, not by the one chosen on the Settings page. Only its own
  lines were wrong ("Hello again. I'm Hearth."); the pages, the apps and the voice had the right name.
- **Fixed:** a line of the system's log about an optional part ("studio: not ready") showed up under "Waiting for ..." as if something was wrong.

## 2.1.1 — 2026-12-26

Your setup keeps working as it is.

- **The Settings page is in parts.** People, Health, Assistant, Brains and Connections at the top, one at a time, instead of one very long page. A red
  dot on Health says that something is not working. Each person is folded behind their name; your own is open.
- **Reminders and timers without a phone app.** A reminder is now always written into your conversation, where the page and the Mac app show it. Before, a
  household without a registered phone could not set a timer at all, and a reminder that reached no phone was lost. When no phone is reached it
  still goes to the Home Assistant app, and now also as a text for a household that only has texts. "Your update is done" is kept there too.
- **Fixed:** "good morning" sometimes answered "I can't do that by talking". It depended on how the briefing happened to begin. Asking for a briefing, the
  pulse or the inbox is no order, so that line is no longer an answer to it. Orders are guarded as before.
- **The installer shows how far it is.** A bar with the percentage and about how many minutes are left, by time and not by number of steps: from the
  second time on it knows how long each step took on your machine. The picture goes with it, from red embers through gold to green when it wakes.
  In a small terminal there is the bar without the picture. Updates started from this version on show it.
- **The briefing knows more.** The hub looks up your reminders, your to-do list, the open loops, and calendar and mail when they are connected, before
  the brain writes a word.

## 2.1.0 — 2026-12-26

Your setup keeps working as it is.

- **One Settings page, with or without a family.** The Family page is called Settings now (`/settings`; `/family` still opens it). A hub without a
  family has one too, behind the ⚙ at the top of the page.
- **Much less to type at the server.** On the Settings page now, with a real try before anything is saved: Home Assistant, Seerr, web search, Google,
  Telegram, Zabbix, UniFi, Graylog, gpuwatch, the Workshop's photos, use away from home (Cloudflare Access) and the nightly backup; and on a hub
  without a family also where it thinks (a model server at home, or a cloud service with a key). A key never comes back out of the page, and
  is never sent to a new address unless it is typed again. In a family a master does this (it needs `--page-changes on`; a new family has that
  from the start, with its first person as the master), and everyone's Jarvis is handed the new setting. The command line still does all of it.
- **A passcode for Settings on a hub without a family.** Everyone at home can look; changing something asks for a passcode, which you choose on the
  page with a one-time code. The installer shows that code at the end, and `sudo ./deploy/setup.sh passcode` prints a new one.
- **Two new faces:** the terminal man and the terminal woman, drawn in the green dots of an old computer screen. "Switch to the terminal woman."
  The apps are now told where a face's mouth and eyes are, so later faces need no new app.
- **Notifications with a key.** A hub that uses the Hearth push relay can be switched on with a key: 30, 60 or 90 days, a year, or without an end.
  `sudo ./deploy/setup.sh app --relay-key KEY`, or type it on the Settings page (a master, in a family). A second key adds its days to what is left.
- **Until when.** Hub health says until when the relay is on, and the hub tells you two weeks before a key runs out. After that only
  notifications stop; everything else keeps working.
- **He remembers.** Say "remember that ..." from the phone, the page, a call or Siri: it is kept as a note in the second brain (`notes/memory/`)
  and he has it with every later question. "Remember that" keeps what was just said, "what do you remember about me?" shows it, "forget ..."
  removes it. Each person's is their own.
- **New lists.** "Create a packing list" really makes one; until now nothing could, and he sometimes said he had. Lists kept by Jarvis are also
  notes in the second brain. "Add socks to it" still works the next day.
- **He doesn't lose the thread.** The last 12 exchanges go with a question (it was 4), and they survive a restart or an update.
- **Fixed:** "I've added it", "I've created the list", "I'll remember that" are no longer said when nothing was done.
- **The installer has a face.** In a terminal, a mind comes alive while it installs: a spark, embers that gather with every step, and eyes that
  open when the last check has passed. Each step ends as one line; the details go to `/var/log/hearth-install.log` and come back on the
  screen if a step fails. `--plain`, `NO_COLOR=1` or a small terminal: text as before. Updates by voice are unchanged.
- **An assistant whose name is an everyday word** (Friday, Hope, Rose) no longer wakes when you only talk about it: "Friday, turn on the lights"
  counts, "what are we doing Friday night?" doesn't. Jarvis is found anywhere in a sentence, as before. Hearth is also recognised when it was
  written down as heart, hart or hath, and "Hearth turn on the lights" works without a comma everywhere.
- **Fixed:** in a family without PostgreSQL nobody could finish their first sign-in: the sign-in was not allowed to write to the family's files.
- **Fixed:** the hub's own log of outgoing requests (`logs/`) wrote down the Telegram bot's key as part of the address. If you use Telegram, delete
  the old `logs/outbound.log*`, or make a new key with @BotFather.
- **Fixed:** a self-test failed on a hub where somebody is called Sam.
- **Fixed:** the installer no longer gives the template's example address as the place to sign in.

## 2.0.5 — 2026-12-26

Fixes only. Nothing to set up. If 2.0.4 switched the Studio off, or its test film timed out, run
`sudo ./deploy/install.sh --with-studio` once.

- **Hands-free listening (the ear button) works while your assistant talks.** It no longer stops because it hears its own voice, and no longer
  answers itself afterwards. Talk over it and it stops, waits until you have finished, and does what you said; "stop" only stops.
- **No reflex server, no Reflex panel.** The panel and its "reflex server not reachable" warning were on every page. Now they show only when one
  is set up, and the warning only while it does not answer.
- **Videos render again.** Before each film the renderer compared two hidden browser tabs, and newer Chrome can stop drawing a hidden tab, so it
  waited minutes for a picture, or for ever. That comparison only saved a little time; it is off. The test film takes seconds.
- **The Studio accepts every Node 22 or newer.** 2.0.4 asked for the newer version that only website teardowns need, and switched it off.
- **Slow is not broken.** The self-check measures the machine first and gives a slower one longer time limits. A render goes on while it moves and
  ends early when it is really stuck; the message says which of the two it was, and how far it had come.
- **A misheard word no longer fails the self-check.** The voice test gets up to three different sentences before it counts as a failure.
  (An update started by voice is put back when something new fails.)
- **Nor does a brain that is too small for the Workshop.** It gets two tries at the test model, and then it is a note, not a failure.
- **A bare Debian or Ubuntu installs in one go.** The installer adds python3 and curl itself. Before, it stopped, or carried on with errors.
- **Running the installer again works on every server.** Where Node was installed but the website teardowns or the Studio were not, a second run or an
  update ended right after copying the files, without a word, and nothing was restarted. Now it goes on, and when a step fails it says so and where.
- **`--firewall` on Debian** installs ufw when there is none. Before, it did nothing and did not say so.
- **The template's example brains stay away** once you had them removed. Every update put them back.
- **No more false alarm about git, nodejs or npm** when Node came from NodeSource: only what is missing gets installed.
- **The installer, the setup scripts and the self-check use your assistant's name.** They said Jarvis whatever yours is called.

## 2.0.4 — 2026-12-26

Fixes only. Nothing to set up.

- **Updating no longer renames your assistant.** 2.0.3 gave new installs the name Hearth, and an update from an older version picked that
  name up as if it were a missing setting. A server that never chose a name now stays Jarvis. If yours was renamed, the master can set it
  back on the Family page, under "Your assistant's name".
- **The self-check no longer fails because the assistant has a name.** It compared the pages, name and all, with the files on disk, called
  them changed, and so put 2.0.2 back after an update. New installs named Hearth failed the same check.
- **The title in the corner of the page, and the names in a mission's list,** use your assistant's name too. They still said JARVIS.
- **The face's mouth moves when it talks.** The lips and chin open and close with the voice, on all six faces. Before, only a glow pulsed.
- **Lines take turns.** Two answers can no longer be spoken over each other, and the first syllable is no longer lost in Safari or the Mac app.
- **The classic view is gone,** with everything only it used: its page, seven scripts, the older copy of the 3D library and the particle faces.
  An old bookmark to `/classic.html` now says "not found"; use the main page.
- The self-check opens the main page in a real browser and says whether its scripts ran to the end.

## 2.0.3 — 2026-12-26

Fixes only: a security review, and a first install that is easier to follow. Nothing to set up, nothing looks different.
After it, expect Jarvis to ask for a yes a little more often when he has just read an email or a web page. That is intended.

### Security
- **What counts as a yes.** A waiting action is done only when the whole answer is a yes. An answer that starts with "ok" and goes on to
  say no, or to ask something else, does nothing, and saying anything else in between cancels what was waiting.
- **Words from outside** (an email, a web page, an app's answer) can no longer start something that reaches out of the house without
  your yes, even for tools that normally don't ask.
- **A phone that was signed out** gets no more notifications.
- **Signing in**: many tries at the same moment are counted properly, somebody else's wrong tries don't keep you out where you already
  signed in, and a setup code that was replaced can't be finished.
- **Slow, half-sent and unclear requests** can't tie up the front door or a person's Jarvis (`webguard.py`, new).
- **A child's switches** hold on every page and button, not only in the conversation.
- **Other web pages** can't load anything from Jarvis with your sign-in.
- **Web reading and website teardowns** stay on the public internet: never this server, the home network or Tailscale.
- Smaller ones: names in a family can't be mixed up in the Computers panel, an MCP app's word that a sending tool only reads is not
  believed, Apple's sender refuses a value with a line break, and the updater never follows a link in Jarvis's folder.
- **A website teardown's browser** goes out through a small gate on the hub (`languard.WebGate`) that refuses everything at home, by name or by
  number, and uses a port of its own each time.
- **REA 7.2.0 and HyperFrames 0.9.107** replace versions with published security holes. If you use teardowns or the Studio, the installer brings
  them along by itself. REA now needs Node 22.23 or newer.
- **OpenCode, Kokoro and faster-whisper** are installed in exact versions, not whatever is newest that day.
- **A locked iPhone can ask, but not approve.** Siri and the widget still answer questions; a yes to something that is waiting has to be tapped
  in the app. Works with the app you already have.
- **The away-from-home key** is handed only to phones that signed in. Without a family there is no sign-in, so there you type it in once.
- Self-test **AF** (104 checks) covers each of these.

### Your assistant's name
- **Call it what you like.** A master sets the name on the Family page; everyone's pages, apps and voice follow, and the new name wakes it
  ("Jarvis" still does too). Without a family: `sudo ./deploy/setup.sh app --name Rosie`.
- **A new install starts as Hearth.** A server that never chose a name stays Jarvis: nothing changes there.

### First install
- **A first install asks where Jarvis should think.** It was meant to since 1.24.0, but the question never came up.
- **The template's example addresses belong to nobody now** (192.0.2.x), so a new Jarvis no longer knocks on devices in your house that
  happen to have those numbers. The self-check says "not set up yet" for them instead of failing.
- Choosing a model also offers to switch off the example reflex server, which left a "not reachable" banner on the page.
- The 3D libraries can be installed on a machine where programs may not run from /tmp.
- The installer's last lines say where to open Jarvis, and no longer name programs you may not have.

---

## 2.0.2 — 2026-12-25

Only the self-tests changed. Jarvis himself is the same as in 2.0.1.

### Fixed
- **Self-test A still failed on a family's server** though nothing was wrong: a second check in it expected the example name Sam. The
  checks that are about Sam now always run as Sam, whoever owns the server.
- When a self-test has more than one failure, preflight now lists up to five of them. It used to show only the first and hide the rest.

---

## 2.0.1 — 2026-12-25

The focus timer's server half is rewritten and is our own (`focus_link.py` replaces `v8bays/focus.py`). Nothing to set up; your sessions,
the drill sergeant and how often he reminds you are kept.

### Fixed
- **"Lock on this tab" stopped the focus timer from watching your screen** for the rest of that session. It waited for an answer only a
  Mac could give, and this is a server. Now the tab you are on (or the next one you go to) counts as the work, and he keeps watching.
- With no shared screen, "lock on this tab" says he can't see it, and starting a timer no longer promises to lock on.
- **Two self-tests failed on a server after the update to 2.0.0** though nothing was wrong: one expected the example name Sam, the other
  took files left over from an older version for new code. It now lists such files as safe to delete.
- A reminder setting changed while no timer runs is not said a second time when the next one starts.

### Changed
- The remarks are new. They no longer name the site or the app you went to: only a Mac could have told him, so on this server they never did.

### Removed
- Everything in the timer that asked macOS which app and browser tab are in front, and the desktop card's countdown (about a third of it).
- The `v8bays/` folder. An update does not delete the old copy on the server; nothing reads it any more.

---

## 2.0.0 — 2026-12-24

Less code, and more of it our own. Your setup keeps working as it is, with one exception: lights that glowed through a Hue
bridge written in config.json now go through Home Assistant (say "glow the office lamp when you talk" once).

### Fixed
- Jarvis said a finished film was "on your desk" when the hub cannot open anything on your computer. He now says it is in your notes.
- "clone that site" on the main page took the site apart but never went on to build your own version.
- **"Take over and open my settings", said to the main page on the hub, was always refused.** The page skipped the
  question and the hub only starts after one. The page now asks "Shall I go ahead?" first and starts on your yes.

- **"Remind me to call Dana" on the main page got a phone call ready**, and so did "cancel my timer", "move my meeting to 3" and "the phone
  is dead". Only an order to ring somebody does now. "My phone is ringing" is no longer taken for your number.
- **A call to one person could tick off an open item about another**: any answered call closed the first item with the word "call" in
  it. Now it has to name the person you rang.
- "What's my history with Mike" now finds Mike Johnson; it needed the full name. "When did I first ask about..." finds more too.
- **Phone calls no longer assume "Sam" and "he".** Everything the brain is told around a call uses the person's own name and their he, she or
  just-the-name choice, and a call to you greets you the way you asked to be addressed.
- **"Update yourself" looks first.** When nothing is newer he says so, instead of asking "shall I go ahead?" and then finding nothing.
- "Did they answer?" with no call card on screen now looks in the call log.

### New
- **He, she or just the name, for each person**: beside "Jarvis calls them" on the Family page, or say "I'm a she". Everyone's own
  Jarvis knows it, so he speaks about the others correctly too. Until somebody chooses, sir is he, ma'am is she, and everyone else
  is spoken of by name. A grown-up chooses for a child. Jarvis with a woman's face and voice also speaks of herself as she.
- **The phone apps can show and change the face and the orb** (`/api/v1/look`), the same choice as on the page. It needs the next version of the apps.
- **Lights that glow while he talks** work with any dimmable or colored light in Home Assistant, in the color of your orb, and go back to
  exactly what they were (`lights_link.py`). Focus mode turns them warm and low.
- **The personalities are our own** (`persona_link.py`): the butler, the pirate, the coach, and the critic, who replaces GLaDOS.
- **The team's board** (`viewer/v8/team.js`) shows the verdict in writing, opens a whole report with a click, and fits a phone.
- **The call card** (`viewer/v8/calls.js`) has Yes and No buttons beside the spoken yes and no.
- **Capture, open items and people** (`assist_link.py`) are rewritten and are our own. The lists you already have are kept.
- **Pick your own Jarvis.** Six faces, a man and a woman each of glass, blue light and circuits. Click the coloured button beside ORB, CUBE and FACE, or say "switch to the blue woman". Each person's choice is kept on the hub and follows them to their other devices. **A woman's face speaks with a woman's voice**, on the page, in the app and on the phone. With Kokoro there is nothing to set up; for another speech server name the voice as `woman_voice_id` in that profile's "voice" block. Nobody's voice changes until they pick a face.
- **New call scripts** (`call_scripts.py`): everything Jarvis says and asks on the phone is rewritten in short, plain questions, one at a time, for bookings, questions and prices, cancelling, moving a booking, checking on something, getting a person on the line, other errands, ringing back to say yes, ringing you, and answering. He gives the name of the person he is calling for (it used to say "he" and "him" for everyone). New: asks about cancel fees, what to bring, a waiting list, whether prices include tax, and who he spoke with; checks for a fee before cancelling; keeps the old time until a new one is booked; handles "please don't call again", another language, texts and wrong numbers. `bays/retell-agent-prompts.md` is gone.
- **Website teardown panel** (`viewer/v8/teardown.js`) and **hands on a Workshop build** (`viewer/v8/holostage.js`) are rewritten and are our own. The teardown note can no longer put anything but text and pictures on the page, everyday sentences are not mistaken for a website, and "summarize it" only means a teardown while one is on screen.
- **The whole Workshop kit** is rewritten and is our own: the stage (`workshop/kit-core.js`: light, weather, water, the bench, the camera, labels, hands, the picture's budget), the materials (`kit-mat.js`) and the makers (`kit-make.js`: land, trees, rocks, houses, furniture, creatures). Builds look the same and saved builds keep working. The stage is now a dozen separate pieces that share one state, in place of one 1,300-line function.
- **Fixed in the stage:** setting a build's size did not adjust the shadow and the zoom limits (a comment had swallowed that half of the line).
- **The Orb replaces the Ring**: a sphere of light that turns, listens, thinks and swells with his voice. Each person picks
  the look (Nebula, Network or Geodesic) and any color with the button beside ORB / CUBE / FACE, or by saying "make the
  orb green" or "orb look geodesic". It is kept on the server for that person. The old ring's drawing is gone.
- **A new face for Jarvis**: a man of faceted purple and gold glass, made with Invoke on the household's own machine. New
  picture, a new film with light moving across the facets, and new 3D points for the classic page.

### New files in place of the original author's
- `viewer/v8/takeover.js` (was `hands.js`), `language.js` (was `lang.js`), `effects.js` (was `fx.js`),
  `stage-host.js` (was `worldhost.js`), `hand-worker.js` (was `holo-worker.js`), and `viewer/fable-open.html`.
- The takeover card no longer has the Fast / Balanced / Smart buttons: this server never had a setting behind them.

### Removed
- **The two sample builds are gone** (the jet engine and the gaming PC). An update takes them off everyone's shelf, except one somebody changed by talking to it.
- The two old import scripts (`deploy/port_v81_page.py`, `deploy/port_v82_workshop.py`) are gone: run by mistake, they would have copied old files over ours.
- **A second sweep for unused code**, about 1,000 lines: old test pages and readouts in the camera, focus and quick-answer scripts, a dozen server addresses nothing asked for, Mac window tools, the cloud versions of hearing, speaking and note-reading that the household's own had replaced, and two old planning notes.
- **Quotes and invoices** (`bays/deals.py`): Jarvis no longer makes or looks up proposals, quotes and invoices. PDFs he already made are
  not deleted; they stay on the hub in each person's `data/deals` folder. "Put my name in" now takes only your name. A `"business"`
  block in config.json is no longer read and can stay there.
- **"Stage an urgent call"**: made-up events that rang your phone, for filming.
- **Digital marketing.** The YouTube war room, posting to social media, reading comments, the vidIQ and Semrush
  phrases, and the Team's Ads, AI visibility, Marketing, Sales and SEO specialists. The Team has Research, Shopping and
  Travel instead.
- Code nothing used: the old tool directory, the desktop arrow, `demo.py`, the old subscription mission's page part
  ("sweep my email for subscriptions" is unchanged), and the face's old geometry code.
- The original author's name from call scripts and patterns. The credits in README and NOTICE stay.

---

## 1.30.2 — 2026-12-20

A change to updating by hand. Install it and nothing else changes.

### Changed
- **`./deploy/update.sh` stops when there is nothing to install.** If no newer release is out and the installed copy is
  already that version, it says "Already on 1.30.2, the newest: nothing to install" and ends. Before, it ran the whole
  installer and its checks again every time. `./deploy/update.sh --force` installs the same version again (a repair), and
  an installer option on the command line (`--keys-only ...`) still runs the installer as before.
  "Jarvis, update yourself" already did nothing when there was nothing newer.

### Added
- **`./deploy/update.sh --unattended`** (and `sudo ./deploy/install.sh --unattended`): never waits for the keyboard. The
  installer asks none of its questions, and anything that would still read a key gets an empty answer at once, the same as
  pressing Enter. `sudo` may still ask for your own password once: that is signing in, not a question it can answer for
  you. An update Jarvis runs by itself was already like this.

Self-test **T** has 8 more checks. They run where signed updates are off and the test is not run as root; on a hub with
signed updates they are skipped (the stand-in repository has no signed release), and the same lines of `update.sh` run either way.

---

## 1.30.1 — 2026-12-20

A fix to the check that runs after every install. Install it and nothing else changes.

### Fixed
- **Preflight run by hand stopped at "Its token (Enter if it has none) (hidden):".** Self-test AB (1.29.0) checks that the
  app-connection setup refuses to run without a terminal. Run from a terminal (`./deploy/update.sh` or the installer at the
  keyboard) the setup found one and waited for a token to be typed; pressing Enter then failed that one check. An update
  Jarvis runs by itself has no terminal and was not affected. The test now runs as if no one were at a keyboard, and
  preflight gives no self-test a keyboard at all, so a prompt can never wait again.

---

## 1.30.0 — 2026-12-20

New features, all off until you give them an address and a key. Install it and nothing else changes.

### Added
- **Media requests through Seerr.** "Can we get the new season of ...?", "request ...", "add the movie ...": Jarvis looks the
  title up in Seerr (Overseerr / Jellyseerr) and asks for it there. A show is asked for with every season unless you name
  some. A title that is already in the library, or already asked for, is said and not asked for again. When more than one
  title fits, nothing is requested and Jarvis asks which one.
  - **Children ask, a grown-up approves.** A child's request is made as their own Seerr user
    (`"seerr": {"users": {"Casey": 7}}`), so Seerr's rule for that user decides whether it waits. A child with no entry
    cannot ask at all: with the owner's key the request would be approved on the spot.
  - A grown-up can ask "what requests are waiting?" and approve one or turn it down by saying so.
- **"Review the network."** Jarvis reads the monitoring tools you already run and says what looks wrong, most pressing
  first, each with where it saw it:
  - **Zabbix**: the problems that are open now, with host, severity and how long.
  - **UniFi**: devices that are offline or mid-update, firmware updates waiting, how many clients are connected.
  - **Graylog** (5.1 or later): which sources logged error-level lines in the last 24 hours and how many, with a few of them.
  - **This hub**: its own health checks and any brain whose server is down.
  A source that could not be read is named with why, and so is one that is not set up: the network is never called
  healthy on the strength of sources that were not read.
  - **Read only, by construction.** `netreview_link.py` holds only calls that read; there is no call in it that changes a
    device, a setting or a log. Give each source a read-only login anyway.
  - For the first person of the household only. The tokens stay in that person's `config.json`: everyone else's Jarvis is
    now made without `network_review` and `gpuwatch`.
  - Names and log lines from the network are cut short and handed to the brain as data, with the instruction never to
    follow what they say.
- **Typing the keys in**: `sudo ./deploy/setup.sh keys --only seerr,zabbix,unifi,graylog,gpuwatch` asks for each address and
  key (keys hidden). They are also in the setup checklist, as optional.
- A machine on your network that makes its own https certificate (a UniFi console) can be read with
  `"own_certificate": true` beside its address. This applies only to an address on the home network.

### Good to know
- No new outside connection: Seerr, Zabbix, UniFi and Graylog are asked on your network only, and an address that is not
  on it is refused. Seerr itself reaches the internet as it always has.
- **Not tried against the real things.** All four were written from their published APIs and checked against stand-ins.
  If a source reports "could not read" on your network, the reason it gives is the place to start.
- In Seerr, a request made with the owner's key is approved at once. That is Seerr's rule, and it is why children ask as
  their own user.

New self-test **AC** (57 checks).

---

## 1.29.0 — 2026-12-20

New features. Install it and nothing else changes for a hub that has neither ChoreOps nor an app connection of its own.
In a family, one thing does change at the first update: read "Who gets an app connection" below.

### Added
- **Chores from ChoreOps.** When the family's chores are kept in ChoreOps (in Home Assistant), "what chores do I have left?",
  "what's overdue?" and "did Casey do his chores?" are answered from it: every chore, grouped as overdue, to do, waiting for
  a grown-up, done, with the day's points. "I unloaded the dishwasher" marks that chore done (some then wait for a grown-up),
  and a grown-up can approve one or send it back by saying so. A child sees and marks only their own, and cannot approve.
  Before, a chores question went to the to-do lists, and a search of the house stopped at 15 results, so a long list of
  chores came back cut off and miscounted. Needs Home Assistant on that person's Jarvis. Without ChoreOps nothing is offered.
- **An app connection on your own network**, set up with one command: `sudo ./deploy/setup.sh connection`. It asks which
  one, its address and its token (hidden, never an argument), tries the server, and only then saves. `--show` lists them
  without their tokens, `--remove ID` takes one out. This is for an MCP server that runs at home; online apps are still
  connected by saying "connect Notion".
- **God's Eye View is a connection Jarvis knows.** An entry called `gods_eye` (or one with `"preset": "gods_eye"`) brings its
  own settings: questions about flights, ships, satellites, earthquakes, fires, cyclones and weather radar go to it without
  it being named; the brain is shown its twelve most useful tools directly (the rest stay reachable); it is told to say when
  something is estimated or simulated; and a link the server makes for itself ("show me Springfield on the globe") is turned
  into the address people can open. Anything you set yourself under `mcp.servers.gods_eye` in `config.json` wins
  (`words`, `expose`, `note`, `page`, `links_from`). God's Eye View itself is not part of Jarvis and is not installed by it.
- **Who gets an app connection, per person.** On a master's Family page each person has a switch for each of the household's
  own app connections ("God's Eye View: on (switch off)"), or at the server:
  `sudo ./deploy/setup.sh family --app NAME gods_eye on|off`. Never chosen: grown-ups have it, children do not.
- **"Which brains are up?"** Each brain's server is asked whether it answers; the ones that are down are named with why.
  A cloud brain is listed and not tried. With gpuwatch's address and a read token in `config.json`
  (`"gpuwatch": {"url": "http://...:9180", "token": "..."}`) what each model machine is doing comes along.
  **"Is everything working?"** answers from the hub's health checks. Both are for grown-ups.

### Changed
- **Who gets an app connection (a family).** Everyone's Jarvis is made from the first person's `config.json`, so an app
  connection added there (with its token) used to reach every person at the next update, children included. From this
  version a child's Jarvis is made without it unless a master switches it on for them. A child's limits already stopped
  the general "app tools"; they did not stop tools a connection shows directly, which is what this closes.

### Good to know
- No new outside connection. Chores use the Home Assistant link that is already there. "Which brains are up" asks only
  servers on your network. `setup.sh connection` refuses an address that is not on your network.
- Not tried here: ChoreOps beyond the states seen in one household (pending, overdue, claimed, completed, standby), a real
  brain choosing these tools, and gpuwatch's real answer (it is passed on as gpuwatch gives it).

New self-test **AB** (115 checks). Self-test **Y** follows the new line in `setup.sh`.

---

## 1.28.1 — 2026-12-19

A fix to the check that runs after every install. Install it and nothing else changes.

### Fixed
- **Preflight warned about a brain that was working.** A model router (LiteLLM, for one) can keep answering to a model
  name it no longer shows in its list, such as an older name kept as a hidden alias. Preflight only read the list, so it
  said "Fix: make … serve a model with id …" for a brain that answered every question. Now, when a brain's model name is
  not in the server's list, preflight asks it one tiny question under that name: an answer is a pass, and the line says
  the name is not listed. A name the server neither lists nor answers to is still a warning, as before. The question goes
  through the same guard as every model call (your network, or a cloud brain only where you allow those).

Self-test **R** has 5 more checks.

---

## 1.28.0 — 2026-12-19

A small addition to the page. Install it and nothing else changes.

### Added
- **The call card can be moved.** Drag it by its top row (the line with the status and the ✕) to anywhere in the window.
  It stays where you left it, in that browser, for later calls too. Double-click the top row to send it back to its
  corner. It can't be dragged out of the window, and a window made smaller pulls it back in.

Self-test **E** has 2 more checks.

---

## 1.27.0 — 2026-12-17

New features. Install it and nothing else changes: nightly backups stay off until you switch them on, and the new things in
the apps need the matching app versions.

### Added
- **Sign a phone in with a QR code.** On the Family page, "Sign in my phone" (or a child's) shows a code; "Scan a code" in
  the Hearth app signs that phone in with nothing typed. It works once, for five minutes, on the home network. Never for
  another grown-up, not even by a master. A new setup code comes with a QR code as well, and the app then asks the person to
  choose a passphrase. The code is drawn on the hub.
- **Files from the app**: PDF, Word (.docx) and text files up to 8 MB. They are read here, answered, and not kept. What a file
  says can't make Jarvis do anything: the brain has no tools for that answer. The installer adds `poppler-utils` for PDFs.
- **Lists and timers for the app**: `/api/v1/lists` (the to-do and shopping lists wherever each person keeps them, ticked off
  with a tap) and `/api/v1/timers`.
- **Back up the whole hub, and put it back**: `sudo ./deploy/setup.sh backup`, `--nightly on`, `--dir`, `--restore`.
  `deploy/sections/BACKUP.md`.
- **Hub health** on the Family page for masters (`/health` on a hub without a family): whether every part is working, and a
  notification to the first person when one that worked stops, and when it is back. Quiet at night. Off:
  `"health": {"alerts": false}`.
- **A warning before the away-from-home key runs out**, from 30 days before:
  `sudo ./deploy/setup.sh app --outside-token-expires YYYY-MM-DD`.
- The app is told why it was turned away (`code`: `signed_out`, `home_only`, `jarvis_down`), so it can say the right thing.
- Android: from app 1.1 on, notifications are shown by the app itself, with Yes and No on a question.

### Changed
- **A Yes or No from a notification can say which question it answers.** If that question is no longer the one waiting, nothing
  is done. Before, a "yes" pressed late could have approved a newer question.
- A photo's bytes are no longer held in memory with the conversation after it has been answered.

### Fixed
- **"PostgreSQL on this machine" stopped with "must be able to SET ROLE"** on PostgreSQL 16 and later (Debian 13, Ubuntu
  24.04), so a new family could not be set up with it.

### To do after installing (only if you want it)
```
sudo ./deploy/setup.sh backup --nightly on --dir /mnt/your-share/hearth
sudo ./deploy/setup.sh app --outside-token-expires 2027-11-23        (the date Cloudflare shows beside your service token)
```

New self-test **AA** (82 checks).

---

## 1.26.2 — 2026-12-16

A fix. Install it and nothing else changes.

### Fixed
- **On a hub with signed updates on, preflight's update self-test (T) failed**: its stand-in GitHub has no signed
  releases, and it read the hub's real `/etc/hearth/allowed_signers`. The update config now says where root's list
  is (`allowed_signers` in `/etc/jarvis-update.conf`), and the self-tests use a list of their own.

---

## 1.26.1 — 2026-12-16

A fix. Install it and nothing else changes.

### Fixed
- **Signed updates: a clone pulled past a signed release only by its signature files was called "past the newest
  signed release"**, so `./deploy/update.sh` stopped and "is there an update?" said the clone had commits GitHub
  doesn't have. Commits after a signed release that only add files under `releases/` now count as being on that
  release (`release_check.only_releases_since`).

---

## 1.26.0 — 2026-12-16

New features. Install it and nothing else changes until you switch signed updates on.

### Added
- **Signed updates** (`sudo ./deploy/install.sh --signed-updates`): updates, by voice or `./deploy/update.sh`, go only
  to a release whose manifest is signed with the release key. The key is an SSH key that stays on the signer's
  computer. Root keeps its own list of allowed keys in `/etc/hearth/allowed_signers`, so someone who takes over the
  GitHub repository, or a leaked token, still can't get code onto a hub. New files: `deploy/release_check.py`,
  `deploy/make_release.py`, `deploy/sign-release.sh`, `deploy/release-signers`. Details: `deploy/sections/UPDATE.md`.

### Changed
- **iMessage is listed as an optional alternative to the app** in the guides (`REQUIREMENTS.md`, `README.md`,
  `INSTALL.md`). Nothing about it changes for a house that uses it.

### Fixed
- A self-test (section T) took 1.25.0's "is Whisper already installed here?" check for running a program from
  Jarvis's folder as root. It only checks that the folder exists now.

---

## 1.25.0 — 2026-12-16

New features. Install it and nothing else changes.

### Added
- **The hub announces itself on the home network** so the Hearth apps can find it without anyone typing an address.
  It uses Bonjour/mDNS, service `_hearth._tcp` on port 4700, through `avahi-daemon` (installed once by apt). The
  announcement carries only the path, the version and the HTTPS name if there is one: no keys, no names, since
  anyone on the Wi-Fi can see it. `--no-discovery` turns it off and removes it. The apps' "Find my hub" list comes
  with their next builds.

### Changed
- **One question for speaking and listening.** The installer's voice question now also offers Whisper (ears) on the
  hub, asking only about the half that isn't set up yet. With no ears server, Whisper becomes Hearth's ears
  (`boot_ears: local`) instead of waiting for a hand edit.

---

## 1.24.0 — 2026-12-16

New features. Install it and nothing else changes.

### Added
- **A cloud brain with an API key, chosen in the installer.** `setup_model.py` (`install.sh --model`) now first asks
  where Jarvis should think: a model server in your home (as before), or Anthropic (Claude), OpenAI, OpenRouter, or
  any OpenAI-style https service. The key is typed hidden and never printed. The service's models are listed (a long
  list such as OpenRouter's is narrowed by typing part of a name), one short question is tried, and only then is it
  saved as the everyday brain. It turns on `network.models_lan_only: false`, which opens model calls only. For
  scripts: `--cloud NAME --model MODEL --yes`.
- **A fresh install asks this once by itself** when the everyday brain is still the template's example.

### Changed
- Turning web search on from the installer also sets `web.enabled`. The installer now offers search on the hub when
  `web.searxng_url` is still the template's example address.

---

## 1.23.0 — 2026-12-16

New features. Install it and nothing else changes. Your hub (with its own Postgres, speech server and proxy) is not
asked anything it already has.

### Added: fewer pieces to set up
- **The installer asks once, on an interactive install, whether to put pieces on the hub itself.** It asks about each
  piece only if it isn't already set up, and records the answer in `/opt/hearth-local/asked` so upgrades don't ask
  again. `--no-questions` never asks. See `REQUIREMENTS.md`, "The fewest pieces".
- **A voice on the hub: Kokoro on the CPU, no speech server** (`--with-local-voice`). New voice kind `"kokoro-local"`
  (kokoro-onnx, in `/opt/hearth-local`, shared by every family member's Hearth). The model files come from
  kokoro-onnx's GitHub release, checked by SHA-256.
- **The family's data without PostgreSQL: SQLite files on the hub** (`--family-db sqlite`, `famdb.py`). The front
  door's accounts and sessions are in `door.db`, which only the front door can open. Family notes, limits and the
  rest are in `shared.db`: grown-ups read and write, children only read. Per-user ACLs enforce this, and they are set
  again on every family setup, so a removed person loses access. A family that ran on `accounts.json` keeps it until
  `setup.sh family --family-db sqlite`, which carries everything over.
- **PostgreSQL installed on the hub** (`--family-db here`): `apt install postgresql` on 127.0.0.1, a login with a
  long random password, the hub's memory copied in. Or `--family-db existing` for your own (asks for it).
- **Web search on the hub** (`--with-search`): SearXNG in Docker on 127.0.0.1:8888 with JSON on.
- **A way in: HTTPS and away from home in one step** (`--reach tailscale` or `--reach cloudflare`). Tailscale serve
  gives a real HTTPS name on your tailnet. A Cloudflare Tunnel uses your own domain, with its token kept in a
  root-only file. Neither opens a port on your router. `deploy/setup_extras.py`.

### Fixed
- **Family setup on a fresh install crashed** trying to reach the example database (192.168.1.206). The shipped
  config's placeholder password (`PUT-…`) was taken for a real database. A placeholder now means "no database".
- `install.sh --help` printed a cut-off list; it now prints the whole header.

---

## 1.22.0 — 2026-12-16

New features. Install it and nothing else changes.

### Added
- **Any OpenAI-style speech server can be Hearth's voice**, including ones that run on Linux such as Speaches
  (github.com/speaches-ai/speaches) and Kokoro-FastAPI (github.com/remsky/Kokoro-FastAPI). In `config.json` set the
  voice `kind` to `"openai"`, with `url`, `model_id` and `voice_id`, and `api_key` if your server needs one. Hearth
  checks `/v1/models` and asks `/v1/audio/speech` for WAV audio. Unlike mlx-audio there is no model-loading step,
  and no `language` field is sent. A household with no Apple Silicon Mac can now have Hearth's own voice.

### Fixed
- **Notifications through the push relay were refused with "the relay answered 403".** Cloudflare, in front of
  push.reclaimednode.com, blocks Python's default `Python-urllib` user agent. The hub now names itself
  (`Hearth-hub/<version>`). A 403 from something in front of the relay is now reported as that, not as the relay.

---

## 1.21.0 — 2026-12-16

New features. Install it and nothing else changes.

### Added
- **Notifications through the Hearth push relay**, for a hub that doesn't hold the app publisher's keys. The relay
  gives your hub a token: `sudo ./deploy/setup.sh app --relay https://push.reclaimednode.com <token>`. The hub then
  tells the relay only which phone, which message and what kind (message, reminder, timer, question), never the
  words; the phone fetches those from your hub. A phone kind this hub has its own keys for still goes direct.
- `hello` says whether the relay is in use (`features.push.relay`); `setup.sh app --show` reports it.
- Apple notifications can be marked replaceable (`mutable-content`), for the iPhone app's notification extension.

### Good to know
- New outside connection, only once `app.push_relay` is set: the relay's address. Through `languard.open_cloud`,
  logged as `CLOUD`. `deploy/NETWORK-AUDIT.md`.
- Self-test **S** grew to cover it.

---

## 1.20.0 — 2026-12-16

New features. Install it and nothing else changes.

### Added
- **Notifications on Android phones.** The Hearth app for Android registers for notifications like the iPhone app
  does, and the hub sends them through Google's Firebase Cloud Messaging: reminders, timers, `notify_app`, answers
  the phone did not wait for. Off until you give the hub the Firebase project's service account key:
  `sudo ./deploy/setup.sh app --fcm-file <the .json>` (`deploy/sections/APP.md`, "Android phones"). A phone Google no
  longer knows is forgotten by itself. iPhones are unaffected.
- **The app names the outside AI services.** `hello` now carries `features.ai`: the outside AI services this hub may
  send a message to, worked out from your brains (cloud brains with a real key, by company; a model router on your
  network is listed too, since it may pass messages on). The app shows this on "Before you start". `[]` lets the app
  say nothing leaves home. Set `"app": {"ai": [...]}` in `config.json` to say it outright.
- `setup.sh app --show` now reports iPhone and Android notifications separately; a new optional line in the setup
  checklist for Android.

### Good to know
- New outside connections, and only once `app.fcm` is set and an Android phone has registered:
  `oauth2.googleapis.com` and `fcm.googleapis.com`, both through `languard.open_cloud` and logged as `CLOUD`
  (`deploy/NETWORK-AUDIT.md`). The service account key stays on the hub; the sign-in token is signed in `fcm.py`
  with the standard library (no new dependency).
- Self-test **S** grew to cover both.

---

## 1.19.0 — 2026-12-13

New features. Install it and nothing else changes.

### Added
- **Jarvis knows the time.** Every question now carries the date *and* the clock time with its zone
  ("It is now Sunday 13 December 2026, 8:26 PM CST"), so "what time is it?", "in 20 minutes" and "how long until 5"
  get real answers. Before, only the date was sent.
- **Timers.** "Set a timer for 10 minutes", "pasta timer, 12 minutes", "an hour and a half timer": the new
  `set_timer` tool starts a countdown and says when it ends. When it runs out you get a "⏲ Time's up" notification
  on your phone (the Jarvis app, else the Home Assistant app, else a text), titled "Timer". "How long is left on my
  timer?" uses `timers_left`; "cancel the pasta timer" uses the existing `cancel_reminders`. Up to 24 hours; for a
  time of day ("at 5pm") Jarvis still uses a reminder.
- Optional `"timezone"` in `config.json` (for example `"America/Chicago"`) makes the hub keep that clock whatever the
  machine's own zone is. Leave it out and the machine's zone is used, as before.

### Changed
- The reminder clock checks every 5 seconds instead of 20, so timers and reminders ring on time.
- The words "timer", "countdown" and "time left" now bring the phone tools along to the brain.

### Checked
- Section A: 37 checks (14 new: durations, the timer job, the notification, the clock line). All other sections and
  the four panel tests pass.

---

## 1.18.2 — 2026-12-13

Sample notes and examples only. Install it and nothing changes in how Jarvis works; your own notes are never touched
by an upgrade.

### Changed
- **New sample notes.** The 30 notes a fresh install starts with now describe a made-up coffee roaster, Juniper Lane
  Coffee (customers, finance, marketing, operations, people, products, sales). Same seven groups, same kind of links
  between notes. They replace notes about a hardware reseller.
- The drill's question, `measure.py`'s questions, the self-check's spoken test sentence and a few test stand-ins
  follow the new notes.

---

## 1.18.1 — 2026-12-13

### Fixed
- **CUBE and FACE in a browser that cannot draw 3D.** Picking either one made Jarvis say "The cube it is" and, over
  the top of it, that his face would not form. When the browser has 3D graphics (WebGL) switched off, he now says so
  once and keeps the ring. Nothing changes in a browser that can draw them. To get them back in Chrome: Settings,
  System, "Use graphics acceleration when available", then relaunch; `chrome://gpu` shows whether WebGL is on.

### Added
- `LICENSE` (Apache 2.0) and `NOTICE`: the licence covers the parts written for this project; the packages it
  started from and the bundled libraries are named as not covered.

### Changed
- The cube and the face announce themselves once they have formed, not before. When they cannot form for any other
  reason (for example the 3D libraries are not installed), the ring is what the picker shows and what is remembered,
  so the failure is not repeated aloud on every page load.

---

## 1.18.0 — 2026-12-13

An easier first setup, and a "what can I say" panel. Your setup keeps working as it is.

### New
- **`sudo ./deploy/install.sh --model`** (or `sudo ./deploy/setup.sh model`): point Jarvis at your model server
  without opening `config.json`. It asks for the server's address, asks the server which models it has, lets you pick
  one, and puts one short question to it. Nothing is saved until the model has answered (or you say to save anyway).
  It works with anything that speaks the OpenAI `/v1` language on your home network: llama.cpp, Ollama, vLLM,
  LM Studio, LiteLLM, oMLX. A server that refuses the template's `extra_body` setting is saved without it.
  Then it clears away the template's other example addresses, asking each time: the example brains (`second`,
  `studio`, `gemma4`) are removed, speech is switched off until you have a speech server, and web search is pointed
  at your SearXNG or switched off. Each one only while it still has the template's address: anything you set yourself
  is never touched. A backup of the config is made first. In a family, brains are still set on the Family page; this
  is for the first setup and for one person.
- **❓ Help on the page.** A new panel, also opened by "what can I say?", "what can you do?" or "help". It lists
  things to ask, by subject, and only the subjects this Jarvis is set up for; the rest are named under "Not set up
  yet" with a way to the Tools panel. Tapping a question asks it. Anything that changes something is put in the
  question box and waits for you to send it.

### Changed
- **A home without a speech server passes the self-check.** The drill used to fail ("/tts gave no WAV") when there
  was no speech server, although the page works without one. When `config.json` names no speech server (an empty
  `profiles.<name>.voice.url`), the drill now says it skipped speaking and hearing and checks the rest. A speech
  server that is set and does not answer fails exactly as before.
- **`--firewall` finds your home network itself.** It used to assume `192.168.1.0/24` and a proxy at one fixed
  address, which on any other network would have shut out SSH. Now it reads the network from this machine's own
  address, prints the network it used, and changes nothing when it cannot tell or when you are connected from outside
  that network. `LAN_CIDR=` still names the network yourself; `NPMPLUS_IP=` is now optional and only needed for a
  proxy on another network. **If you run `--firewall` again on an existing install** and your proxy is on another
  network than the hub, pass `NPMPLUS_IP=` as before; rules already in place are not removed.
- `INSTALL.md` step 3 uses `--model`; step 6 no longer asks for your network's numbers.

### Tests
- `tests/test_section_y.py`: 56 checks. `tests/test_panels_tools.py`: 32 (6 new, for the Help panel).

---

## 1.17.2 — 2026-12-13

Examples, tests and documents only. Install it and nothing changes in how Jarvis works.

### Changed
- **Placeholders are placeholders.** Example phone names are `mobile_app_sams_iphone` and `mobile_app_rileys_iphone`,
  the example family database is `jarvis_riley`, every example phone number is a 555 number with a 212 or 415 area
  code, and the examples no longer name a state, a city or a home location. Machine and storage names in the
  documents are generic (`GPU-BOX-2`, `tank/apps/jarvis`).
- **No built-in time zone.** The shipped config no longer sets `google.timezone`, and without one Jarvis uses the
  server's own time zone (it was fixed to one US zone). A `google.timezone` already in your `config.json` is used
  exactly as before.
- The picture on the page no longer carries its generator's job id.
- **Credits** in the README name Zubair Trabzada and his AI Workshop community, and say which parts are his packages
  and which were written for this project.

---

## 1.17.1 — 2026-12-11

### Fixed
- **Preflight** names the brain-shelf self-test ("X: the family's brains ...") instead of showing a bare letter. A
  self-test check now makes sure every section has its name.

---

## 1.17.0 — 2026-12-11

A master sets the family's brains on the Family page: which models there are, which ones each person may use, and
which one each person starts on. Your setup keeps working as it is: the first install fills the shelf from the brains
you have now and gives everyone what they had.

### New
- **Brains on the Family page** (masters only; in a family without masters, the first person). Add, edit and remove
  brains (address, model, key, extra settings). Keys are typed once, kept encrypted in the family database, and never
  shown again.
- **Per person**: tick the brains each grown-up may switch between and choose where each person starts. A child starts
  on the one brain chosen for them and stays there (children still can't switch brains). Someone added later starts
  on the family default.
- **Each Jarvis gets only its own brains.** The front door seals each person's brains with the secret only it and that
  person's Jarvis share, so a child's Jarvis never holds a key to a brain it wasn't given. Changes arrive within a
  minute. Anyone on a brain that was taken away goes back to their default; missions, bays and the vision fallback
  stop naming it.

### Under the hood
- `brainshelf.py` (new, standard library only), new family-database tables `family_brains`, `family_brain_access`,
  `family_member_brains` (the read-only login may read only the last, and each Jarvis can open only its own row).
- The installer gives the front door its own key (`brains_key` in family.json) and fills the shelf once.
- `tests/test_section_x.py`: 48 checks.

---

## 1.16.1 — 2026-12-11

The `second` brain now runs Qwen4-35B-A3B and the `studio` brain DeepSeek-V4.1-Flash; both are reached through the
LiteLLM router. Nothing changes on its own: an
existing `config.json` keeps its brains as they are.

### Changed
- **Shipped hub config** (`deploy/config.hub.json`): the `second` brain points at LiteLLM (`:4000`, model `qwen`)
  instead of that server's vLLM directly, so swapping the model on that box needs no Jarvis change.
- **Shipped hub config**: the `studio` brain points at LiteLLM's `main-mac` role (the Mac Studio's DeepSeek on
  `:8001`; its old oMLX on `:8000` is off), with `extra_body` `reasoning_effort: none`.
- **Docs**: MODELS.md, INSTALL-LINUX.md and GALAXY-DETAILS.md name the new model and route.

### To move an existing Jarvis (optional)
In `config.json`, under `brains.second` (and `brains.studio`, with model `main-mac` and `extra_body`
`{"reasoning_effort": "none"}`): set `base_url` to your LiteLLM address (`http://<litellm>:4000/v1`),
`model` to `qwen`, and `api_key` to LiteLLM's master key. Keep `extra_body` as it is (LiteLLM passes
`chat_template_kwargs` through). Restart Jarvis. Until then the old address keeps working: that server still answers
to `qwen3.8-27b`.

---

## 1.16.0 — 2026-12-08

Jarvis keeps a to-do list and a shopping list, and each person chooses where theirs live: in Jarvis, in Home Assistant,
or in Google Tasks. Your setup keeps working as it is; one step only if you want Google Tasks (below).

### New
- **To-do lists and the shopping list.** Until now the page had a small list of its own that only the page understood
  (and only in certain words), and Jarvis could not read a list in Home Assistant at all. Now, in whatever words, on
  the page, in the Jarvis app, by text and on the phone line:
  - **Read**: "what's on my to-do list?", "what's on the shopping list?", "what do we need from the store?"
  - **Add**: "add milk to the shopping list", "put call the vet on my to-do list", "add a task: renew the tags".
    Several at once work; something already on the list is not added twice.
  - **Tick off, remove, put back**: "I got the milk", "mark call the vet done", "take eggs off the shopping list".
    A few words of the item are enough. If they fit two items, Jarvis asks which and changes neither.
- **Each person chooses where their lists are kept**, separately for the to-do list and the shopping list:
  - **Jarvis**: his own lists on the hub. The to-do list is the one the page has always shown on the right. Needs nothing.
  - **Home Assistant**: its to-do lists (the Shopping List, Local to-do lists, lists an integration brings in).
  - **Google Tasks**: the lists in the side panel of Gmail and Calendar.
  Choose in the **Tools panel, under Lists** (two choosers), or say it: "keep my to-do list in Google", "put the
  shopping list in Home Assistant", "where are my lists kept?". A place that is not connected is greyed out, with the
  reason.
- **Until someone chooses**: Home Assistant when their Jarvis has it and it has a fitting list, else Jarvis's own.
- **Other lists by name** ("chores", "packing"): looked for where the to-do list lives, then in the other connected
  places. A named list that is nowhere is never made by adding to it, so a misheard name starts no list. The shopping
  list is the exception: in Jarvis and in Google Tasks the first thing added makes it.
- **When there is no Home Assistant, Jarvis says so.** A Jarvis with no way into Home Assistant was not given the house
  tools and was told nothing, so the brain made something up. For a request that needs the house it is now told what
  to say: in a family, that Home Assistant isn't switched on for this person's Jarvis and a master can switch it on on
  the Family page; otherwise that it isn't connected; for a child with the house switched off, that a grown-up can
  allow it. Nothing is added to the prompt when Home Assistant is connected, or for any other question.

### To do after installing (only for Google Tasks)
1. In the Google Cloud project Jarvis signs in with: APIs & Services, enable **Google Tasks API**.
2. Each person who wants it says "connect my Google account" once more and approves (the sign-in now asks for Tasks
   too). Until then Google Tasks is greyed out for them; everything else in Google keeps working.

### Good to know
- A chosen place that stops being connected is never quietly swapped for another: Jarvis says the list is set to that
  place, why it can't be reached, and how to change it.
- Adding and ticking off do not ask "shall I?" first; they are as easy to undo as a light.
- In Home Assistant, which list a bare "my to-do list" means: `"home_assistant": {"todo_default": "To-do"}` if set,
  else the only list, else the one list called a to-do list; otherwise Jarvis asks, with the names. In Google Tasks it
  is the first list (`"google": {"tasks_default": "..."}` to name another).
- On the page, "what's on my list", "my tasks" and "add a task ..." go to the brain when the to-do list is kept in
  Home Assistant or Google; kept in Jarvis they are answered by the page at once, as before. "Remind me to ..." is
  still a reminder.
- A child needs "Lights and switches in the house" allowed for lists kept in Home Assistant; their own lists in Jarvis
  need nothing.
- Due dates are read out but cannot be set by voice yet. Moving a list from one place to another does not copy its items.
- Reading a Home Assistant list needs Home Assistant 2024.8 or newer.
- One more Google address, and only when a list is kept there: `tasks.googleapis.com` (checked and logged as CLOUD
  like the rest of Google).
- Self-test **B** grew to cover it (62 more checks) and the page self-test too (5 more).

---

## 1.15.0 — 2026-12-08

The page has a History panel. Your setup keeps working as it is; nothing to set up.

### New
- **History on the page.** The page showed one answer in a bubble that fades five seconds after Jarvis has said it, and
  nothing before it. There is now a **🕘 History** button in the bar at the top (or say "show my history"): what you
  asked and what Jarvis answered, newest at the bottom, with the time. **Show earlier** loads older ones. A new answer
  appears in the open panel by itself.
- **One conversation, on the page and on the phone.** What you ask in the page's question box (typed or spoken) is now
  kept in the same conversation the Jarvis app shows, so the page lists what was asked on the phone and the phone
  lists what was asked on the page. Each line says where it came from (page, phone, a reminder).
- It is kept on the hub, per person, private to them: still there after a refresh, in another browser, and after a
  restart. In a family everyone sees only their own.

### Good to know
- History starts with this release for the page: answers given on the page before it were never kept. What was asked in
  the app before is there.
- Kept: questions from the question box and the mic, and their answers. Not kept: things the page does without asking
  the brain (opening a panel, "mute", the clipboard), preflight, the drill, and the page's own background questions.
- A yes/no Jarvis asks on the page is answered on the page: the app does not offer buttons for it.
- The bubble still fades as before.
- No new outside connection. Nothing changes in the Jarvis app: it already shows whatever is in the conversation.
- The page self-test grew to cover it (7 more checks).

---

## 1.14.0 — 2026-12-08

A master chooses, on the Family page, whose Jarvis may use Home Assistant. Your setup keeps working as it is: nobody's
Jarvis changes until a master presses a button.

### New
- **Home Assistant, person by person.** In a family each Jarvis has its own copy of the Home Assistant link, made once
  when that person was added. A token typed in later (`setup.sh keys --only ha`) went only into the first person's
  Jarvis, so everyone else's said the house was not set up, and the only fix was editing their `config.json` by hand.
  Now a master's Family page has, next to each person but the first: **Home Assistant: switch on** and **switch off**.
  - **On**: their Jarvis gets the household's Home Assistant address and token (the first person's). It is taken again
    at every install and update, so a token you replace reaches everyone who is switched on.
  - **Off**: their token is removed. Their Jarvis can no longer see or control anything in Home Assistant, and reminders
    reach them through the Jarvis app only (not the Home Assistant app).
  - **Never pressed**: their Jarvis keeps whatever its config has, exactly as before this release.
- It is a master's choice, for grown-ups and children alike, and it needs "changing the family from the Family page"
  switched on (`sudo ./deploy/setup.sh family --page-changes on`). It takes about a minute, like a rename.
- At the server: `sudo ./deploy/setup.sh family --house Riley on` (or `off`); `--show` says who is on and off.

### Good to know
- The token never goes to the browser and is not in the request: the page asks "house, this person, on", and root's
  helper copies the token from the first person's config into that person's, on the server.
- Switching on is refused, with the reason, while the first person's Jarvis has no Home Assistant token.
- Locks, doors, the garage and the alarm still ask first, for everyone.
- Someone who was given a token of their own by hand keeps it until a master presses a button for them.
- Self-test **U** grew to cover it (86 checks, was 75).

---

## 1.13.1 — 2026-12-03

A fix only, in the page. Install it and nothing else changes.

### Fixed
- **Refreshing the page put the brain back to the default.** On every load the page told the server to return to
  `boot_brain`. It now only asks which brain is on, so the one you picked stays through a refresh. It still returns to
  `boot_brain` when Jarvis restarts, or when you say "back to your usual brain".
- **After a refresh the orb said SPEAKING and nothing was heard.** A browser refuses sound on a page nobody has
  clicked or typed in yet, and the greeting was dropped without a word. The line is now held: the orb stays quiet, the
  status line says "click or press a key so I can speak", and the first click or key plays it. If a second line
  arrives while one is held, only the newest plays.
- The page self-test grew to cover both (6 more checks). The browser's refusal is imitated there, because the test
  browser plays sound unasked.

### Good to know
- To hear the greeting with no click at all, allow sound for the page in the browser (Chrome: the icon left of the
  address, Site settings, Sound: Allow). That setting belongs to each browser.

---

## 1.13.0 — 2026-11-24

Answers appear in the Jarvis app while they are being written. Your setup keeps working as it is; nothing to set up,
and the app already on your phone shows it.

### New
- **Plain conversation arrives a sentence at a time**, while the brain is still writing, instead of all at once at the
  end. A long explanation starts appearing in a second or two.
- **Only plain conversation.** Everything the server checks before you see an answer is still checked first, and those
  answers arrive whole, as before:
  - an order ("turn off the kitchen lights", "text Riley...", "remind me...") is never shown early;
  - the moment a brain reaches for a tool, what it had written is not shown; if a few words were already on the screen
    they are taken back, the tool runs, and the answer arrives whole;
  - an action tag, a claim that something was done with no tool behind it, a "that's not in the notes" that sends
    Jarvis to the web, and a brain's hidden reasoning are never shown.
- Each sentence leaves in the person's own form of address (sir, ma'am, their name).
- Works with both kinds of brain (the LAN ones through LiteLLM or straight, and Claude). A brain's server that will
  not stream is asked the ordinary way and remembered until Jarvis restarts.
- The page, the phone line and texts are unchanged: they get the answer whole.
- `hello` reports it (`features.live`); a new event, `reset`, means "clear what was shown". Details:
  `deploy/sections/APP.md`, "While it is written".
- New self-test **W** (19 checks): the real server against a stand-in brain that streams, in both request shapes.

### Good to know
- To switch it off: `"app": {"live": false}` in `config.json` (everyone), or `"stream": false` in one brain's entry.
- No new outside connection: the same request to the same brain, answered as events.
- Not tried here: your own brains. If one of them stalls or cuts an answer short with this on, set `"stream": false`
  for that brain and tell me which.

---

## 1.12.1 — 2026-11-23

A fix only. Install it and nothing else changes.

### Fixed
- **`--outside-token` refused a real Client Secret.** The prompt expected 64 characters of 0-9 and a-f. Cloudflare's
  service tokens now come with a secret that starts with `cfast_` followed by 48 letters and digits, so every paste was
  answered "that doesn't look right". Both shapes are taken now, a cut one of either is still refused, and the secret
  is kept exactly as pasted (1.12.0 would also have lower-cased it, which breaks a `cfast_` secret).
- Self-test **S** grew to cover it (3 more checks).

---

## 1.12.0 — 2026-11-23

The Jarvis app collects its away-from-home key from the hub, so nobody types it into a phone. Your setup keeps working
as it is: nothing changes until you give the hub the key, and a key already typed into a phone stays.

### New
- **The away-from-home key, handed over by the hub.** From outside the house the app gets past Cloudflare Access with a
  service token: a Client ID and a 64-character secret that had to be typed into every phone. Now you give them to the
  hub once and each signed-in phone collects them by itself the next time it is on the home network
  (`GET /api/v1/outside-token`; `hello` says `features.outside_token`). Replace the token later and you change it in
  one place.
- **Home network only.** A request that came in through Cloudflare is refused the key (403), so the secret never
  travels the outside path. In a family it is the front door's sign-in that lets a phone ask at all.
- **The setup prompt**: `sudo ./deploy/install.sh --outside-token` asks for the two values. The secret is not shown as
  you paste it, and a value that is cut short or is not a service token is refused, never saved. Without the rest of
  the installer: `sudo ./deploy/setup.sh app --outside-token`; off again: `--outside-token-off`; `--show` says whether
  it is set (never the secret).
- preflight: a line for the key (set / not usable / set but the outside door is closed). Self-test **S** grew to cover
  it (17 more checks).

### To do after installing (only if you want it)
```
cd ~/jarvis && sudo ./deploy/install.sh --outside-token      # Client ID and Client Secret of your service token
```
The service token and its "Service Auth" policy are made in Cloudflare first: `deploy/sections/APP.md`, "From outside
the house". The phones need a Jarvis app build that collects the key (2026-11-23 or later).

### Good to know
- No new outside connection, and nothing is sent anywhere: the key waits on the hub for a phone to ask.
- It is kept in `config.json` (`app.outside_token`), private to Jarvis like the Apple push key, and in a family the
  installer hands it to each person's Jarvis, a child's too. It only tells Cloudflare "this may come in": the Jarvis
  sign-in still decides who it is.
- Taking the key off the hub does not take it off phones that already have it. To cut every phone off from outside,
  delete the service token in Cloudflare; to cut one phone off, sign it out on the Family page.
- Single mode has no sign-in, so there anyone on the home network can collect the key: the same people who can already
  use Jarvis at home.

---

## 1.11.0 — 2026-11-23

Jarvis addresses each person their own way: sir, ma'am, by name, or with no title; and a master can type a password
for someone. Your setup keeps working as it is:
the first person stays "sir", and so does a Jarvis with no family.

### New
- **A form of address for each person.** Jarvis was written for one man and said "sir" to everyone. Now each person has
  one of four: **sir**, **ma'am**, **their name** ("Very good, Riley.") or **no title** ("Very good."). In a family the
  first person starts at sir and everyone else at their name.
- **On the Family page**: "Jarvis calls Riley:" with the four choices, under each person you may change. A grown-up
  chooses their own and the children's; a master chooses anyone's. It takes effect within a minute, with no restart.
- **By saying it**: "call me ma'am", "don't call me sir", "call me by my name". A grown-up's own Jarvis keeps it
  (new tool `set_address`). A child's Jarvis cannot change it: a grown-up does, on the Family page.
- **A password you type for someone.** Next to the setup-code reset the Family page now has **Set a password**: type it
  twice and it is theirs at once. A grown-up may do it for a child, a master for anyone but themselves. As with a
  reset, their old password stops working and every device they use is signed out. The setup code is still there for
  when you would rather they choose their own ("Reset password (setup code)"). Your own is changed with a reset.
- It applies everywhere Jarvis speaks to its own person: answers on the page and in the Jarvis app, spoken answers,
  the family phone line, texts, reminders and notifications.

### Good to know
- Nothing was rewritten in Jarvis's instructions. The brain is told once who it serves and how to address them, and
  every line on its way out has a spoken "sir" turned into the person's form. So a fixed line such as "Muted, sir."
  comes out right too. A title in front of a name ("Sir Isaac Newton"), an address and a path are left alone.
- At "sir" nothing is added and nothing is changed, so the first person's brain keeps its short, cached prompt.
- Someone Jarvis phones for you is never called by your form of address: only Jarvis speaking to you is changed.
- Some labels inside the page's side panels (Missions, Calls, Focus and the like) are fixed text and may still read
  "sir". What Jarvis shows as an answer, says aloud and puts in the status line is covered.
- With a family the choice is kept in the family database (a new table, `family_address`, which the installer lets
  the children's read-only login read). Without one, in `data/address.json`.
- The older page (`/classic`) and the Jarvis app's own fixed labels are not changed by this release.
- A password typed by someone else is known to them: use the setup code where that matters. The Family page now says
  "password" where it said "passphrase" (they are the same thing).
- New self-test **V** (65 checks; 8 more where the test database is, and one only where node is installed).

---

## 1.10.1 — 2026-11-23

A fix for the family phone line. Install it and nothing else changes.

### Fixed
- **Everyone but the first person was hung up on after entering a right code.** The family dialplan cleaned the name of
  the person's Jarvis before handing the call over, and the cleaning dropped the hyphen: `jarvis-riley` became
  `jarvisriley`, Asterisk had no such app, and the call ended. The first person's app is plain `jarvis`, so their calls
  worked, which is why it went unnoticed since 1.0.0. The Family page showed these calls as "let in", because the code
  was right.
- **An upgrade mends a dialplan that is already written**: the installer corrects that one line in
  `/etc/asterisk/extensions.conf`, reloads Asterisk's dialplan and keeps the old file beside it as
  `extensions.conf.before-1.10.1`. Nothing to run by hand, and `install-asterisk.sh` writes the corrected line from now on.
- Self-test **N** now runs every person's app name through the filter the way Asterisk does (3 more checks).

---

## 1.10.0 — 2026-11-23

Master accounts, and adding, renaming and removing people on the Family page. Nothing changes until someone at the
server names a master: until then the Family page is exactly as it was.

### New
- **Masters.** A master is a grown-up who may do for anyone what each grown-up could already do for themselves and the
  children: make a new setup code (a passphrase reset), set a phone code and the phones it works from, and see and sign
  out signed-in devices, the Jarvis app on a phone included. Any number of grown-ups can be masters. A master is named
  only at the server, never on a page:
  ```
  cd ~/jarvis && sudo ./deploy/setup.sh family --master Sam          (again for each; --unmaster Sam takes it away)
  sudo ./deploy/setup.sh family --show                                (who is in the family, who is a master)
  ```
  A master still cannot open another grown-up's Jarvis or read their conversations.
- **Adding, renaming and removing people on the Family page**, for masters, once switched on:
  ```
  sudo ./deploy/setup.sh family --page-changes on                     (off again: --page-changes off)
  ```
  The Family page then has Rename, Make an adult / Make a child and Remove next to each person, and "Add someone" at
  the bottom. A change takes about a minute; only that person's Jarvis and the sign-in restart.
  - **Add**: a name and adult or child. They get their own private Jarvis; then press "New setup code" next to their
    name and hand them the code.
  - **Rename**: the name they sign in with and are called. Their folder, database, notes and history stay where they
    are (their old name still signs them in too).
  - **Adult / child**: the children's limits go on or come off, and the family notes become read-only or writable.
  - **Remove**: they are signed out, their Jarvis is switched off, and their folder is **moved** to
    `/var/lib/jarvis-family/archive/<id>-<date>` (root only). Nothing is deleted; their database stays on the Postgres
    with its login switched off. Deleting for good is a job for someone at the server. You type their name to confirm.
    Adding the same name again later picks that database (their memory and conversations) back up: that is how you
    get someone back, so don't reuse a removed person's name for somebody else without deleting it first.
  - The same from the server, without the page switch: `sudo ./deploy/setup.sh family --add "Quinn:child"`,
    `--rename Quinn "Quinn Rose"`, `--role Quinn adult`, `--remove Quinn`.
  - Refused everywhere: removing the first person (their Jarvis is the one installed first), removing yourself,
    removing or un-mastering the only master, making the first person or a master a child, two people with one name.
- **Unblock a phone.** Three wrong codes on the family phone line block that calling number for 15 minutes. The Family
  page now lists the phones blocked right now, until when, with **unblock now** next to each. Any grown-up can use it
  (not a child); the call list then says who unblocked it. Without it the block still ends by itself after 15 minutes.
- **How a page can change Linux users and folders without the sign-in having root.** It cannot, and it doesn't: the
  front door leaves one small request file, and a root-owned helper (`deploy/family_change.py`, started by systemd when
  the file appears, the same way "update yourself" works) reads it as data. What may be asked is four words; a person
  is an id that already exists; a name is letters, digits, spaces and `' - .`; a role is `adult` or `child`. The helper
  then runs the git clone's `family_setup.py`, which checks everything again against root's own record. Setup codes are
  never made or logged by the helper: the master makes one on the page.
- Self-test **U** (75 checks): what a master may and may not do, what the front door leaves for root, and 17 requests a
  taken-over front door could write (an option for a name, a path for a person, a line break, a link, a folder), each
  refused with nothing run.

### Fixed
- **The sign-in's own Linux user could get root's reach at the next install.** The front door faces the network, and
  its folder (`/opt/jarvis-family`) is writable by its own user. The installer, as root, read `family.json` from that
  folder and believed it: a `home` folder written there was re-owned and written into (`/etc`, say), and a `family.json`
  that was a link to one of root's own files was read and copied back where the front door could read it (the database
  logins). Root also copied `frontdoor.py` and the others into that folder through whatever had that name, and opened
  the accounts file as root. As with 1.9.2, none of this could be reached from outside by itself: it needed the front
  door's process to be taken over first. Now:
  - **Root keeps its own record of the family** in `/etc/jarvis-family.json` (made from `family.json` once, at this
    upgrade, each person checked). `family.json` is written from it and never read back for who is in the family; a
    person's folder is always worked out from their id, never taken from a file.
  - Files root reads from folders it does not own are opened without following a link, and only if they are plain
    files. Root's files go into the front door's folder under a fresh name and are swapped in.
  - The sign-in accounts (setup codes, the old phone PIN) are written by the front door's own user, not by root.
  - Which folders may ask for an update ("update yourself") comes from root's record, not from `family.json`.
  - The installer put the first person's port from `family.json` straight into a `sed` command: a port that was not
    a number could run a command as root at the next install. It now comes from root's record, and only digits pass.
  - A new person's first notes, data and logs folders are made by their own Linux user, not by root.
- A renamed person's conversation in the Jarvis app and their registered phones stay with them.

### To do after installing
Nothing, unless you want masters:
```
cd ~/jarvis && sudo ./deploy/setup.sh family --master <your name> --page-changes on
```

---

## 1.9.2 — 2026-11-21

A security fix for the installer. Install it and nothing else changes.

### Fixed
- **Whatever runs as Jarvis could become root at the next install or update.** The installer runs as root, and it ran
  things out of Jarvis's own folder (`/opt/knowledge-galaxy`), which Jarvis's Linux user can write: `build.py` with the
  folder's own `.venv/bin/python`, `setup_vendor.py --stage-fresh`, and the `--keys` / `--outside` / `--app` prompts. A
  Python file or an interpreter left in that folder was therefore run as root. Root also copied the new files into
  that folder itself, so a link left there (`tests` pointing somewhere else) was followed with root's reach. None of
  this could be reached from outside by itself: it needed Jarvis's own process to be taken over first. But with
  "update yourself" that process can also start the installer, so the service's sandbox no longer held it.
  Now:
  - **Root runs only the git clone's code.** Everything that runs from Jarvis's folder runs as the service user.
  - **Files are put into Jarvis's folder by the service user**, from a plain copy root makes of the clone (the clone is
    usually in your home, which the service user cannot read). In a family, each person's code is placed by that
    person's Linux user the same way, and their `config.json` is written without following a link.
  - Re-owning the folder never follows a link (`chown -h`).
- **`sudo python3 /opt/knowledge-galaxy/setup_app.py ...` is replaced by `sudo ./deploy/setup.sh app ...`** (also
  `keys`, `outside`, `texts`), run from the git clone. It is the same script with the same options; root runs the
  clone's copy and tells it where the installed config is. The old form still works, but it is root running a file
  from a folder Jarvis can write, which is the thing this release removes: use the new one.
- Self-test **T** grew to cover it (60 checks, was 56).

Still as before: the setup scripts and the family setup write `config.json` files as root (a new file, renamed into
place). They now refuse a `config.json` that is a link, and make the backup and the new file fresh instead of opening
a name that is already there.

## 1.9.1 — 2026-11-20

Fixes only. Install it and nothing else changes.

### Fixed
- **A tool's name in brackets at the end of an answer** ("... one warning [update report].") was shown, and would have
  been read aloud. Some brains end an answer with their own mark for "a tool did this". The bare mark, `[tool]`, was
  already dropped before speaking; a mark that names the tool was not, and neither was dropped from what is shown.
  Now `[tool]`, `[tool: name]` and the name of a tool that ran in that turn are taken out of what is shown, spoken and
  kept in the conversation. Note and web citations (`[3]`, `[W1]`) and any other brackets are left alone. This applies
  to every tool, not only the update report.
- **"How did the update go?" names what is failing or warning** instead of giving only a count: the brain is handed
  the names as their own fields and told to say them. (The answer after the 1.9.0 update said "one warning" without
  naming it because that update was run by the older updater, which did not record the names. Updates from 1.9.0's
  updater on do.)
- Self-test **T** grew to cover both (56 checks, was 53).

---

## 1.9.0 — 2026-11-20

"Jarvis, how did the update go?" Your setup keeps working as it is; nothing to set up.

### New
- **"How did the update go?"** (also "did the update work?", "did you update?", "was it rolled back?"): Jarvis says
  whether the last update **completed**, and whether it did so **with no errors** or with something failing (named,
  and whether it was already failing before the update); or that it **did not complete** and the old version was put
  back, and why; or that it could not start, and why; or that one is **still running**, what it is doing and for how
  long. With the versions (from, to), when it finished, how long it took, and preflight's count.
- The same answer for any grown-up, whenever they ask: the server now keeps the last ten updates and roll-backs that
  finished (`/var/lib/jarvis-update/history.json`). Before, the result was replaced by the next "is there an update?".
- The message Jarvis sends by itself when an update finishes uses the same wording: "The update completed, sir, with
  no errors: I'm on version 1.9.0 (was 1.8.0). ... Preflight: 50 pass, 0 fail, 1 warn. Warning: Setup checklist."
- Self-test **T** grew to cover it (53 checks, was 41).

### Good to know
- The update that brings 1.9.0 in is still run by the updater already on the server, which keeps no history. Jarvis
  answers for that one from the status and from what it told the person who asked; every update after it is in the
  history.
- Asking changes nothing and needs no yes.

---

## 1.8.0 — 2026-11-20

The Jarvis app shows the name your household gives its assistant. Your setup keeps working as it is: the name is
Jarvis unless you set another.

### New
- **A name for the app to show**: `hello` in the app's API now carries `assistant.name`. The app uses it for its
  header, its message box, the share sheet and the widget.
- Set it with `sudo python3 /opt/knowledge-galaxy/setup_app.py --name Friday`, then `sudo ./deploy/install.sh` so
  everyone's Jarvis has it. `--name default` goes back to Jarvis; `--show` says what is set.
- Self-test **S** grew to cover it.

### Good to know
- This is the name the app shows. It does not change how the assistant speaks of itself (the persona), the name under
  the app's icon, or the phrase Siri listens for.
- An older app ignores the new field; a newer app with an older hub shows Jarvis.

---

## 1.7.0 — 2026-11-20

Jarvis can update itself when you tell it to. Off until you switch it on; your setup keeps working as it is, and
`./deploy/update.sh` works as before.

### New
- **"Jarvis, is there an update?"**: the server looks at GitHub and Jarvis says the version here, the newest, and what
  is new in it. Nothing is installed by asking.
- **"Jarvis, update yourself"**: asks "shall I?" every time. After your yes the server pulls the newest code and runs
  the installer; Jarvis restarts and, a few minutes later, tells you how it went: in the Jarvis app, else through the
  Home Assistant app, and with the first thing you ask afterwards.
- **The old version is put back by itself** when the installer stops with an error, when Jarvis does not come back, or
  when preflight has a failure it did not have before the update. A failure that was already there does not count
  against the new version.
- **"Jarvis, go back to the version before"**: asks first; one step back.
- Grown-ups only. A child's Jarvis is not offered any of it, and the server does not listen to a child's Jarvis.
- preflight: a line for it (off / on / on but this Jarvis has no request folder). New self-test **T** (41 checks).

### Setup (only if you want it)
```
cd ~/jarvis && sudo ./deploy/install.sh --self-update      # needs the git clone and its deploy key (no passphrase)
```
`--no-self-update` switches it off; `sudo python3 deploy/setup_update.py --show` says what is set. Everything:
`deploy/sections/UPDATE.md`.

### Good to know
- Jarvis is not given root, the clone or the key. It leaves an empty file whose **name** is the request; a systemd
  path unit starts one fixed command as root (`/usr/local/sbin/jarvis-self-update`). What the file contains is never
  read. What gets installed is whatever is on `main` in your GitHub repo, so merging to main is the gate.
- It works from wherever a grown-up can already reach their Jarvis, including through the outside door.
- One outside connection, and only when asked: `git fetch` to GitHub, as the clone's owner, with the read-only deploy
  key. It is the same one `./deploy/update.sh` makes. `deploy/NETWORK-AUDIT.md`.
- Steps that ask questions (`--app`, `--outside`, `--keys`) are skipped by an update by voice, as they are whenever
  the installer has no terminal.

### Changed
- preflight leaves its result in `logs/preflight-last.json` (the counts and the titles that failed).

### Fixed
- 1.6.0's showpiece checks in self-test **P** took minutes on a server with Playwright and no graphics chip, longer
  than preflight allows a self-test. They now run only when asked for (`JARVIS_P_STAGE=1`), and P has more time.

---

## 1.6.0 — 2026-11-19

New features from the V8.3 package: **gesture control** in the Workshop, a **shelf** of saved builds, and two finished
**showpieces** to try them on. Your setup keeps working as it is, and nothing here needs a key. One thing happens by
itself during the upgrade: the installer bundles the Workshop's stage again (the same step as `--vendor`, about a
minute, it needs the internet), because the stage changed.

### New
- **Gesture control**: with a build on the stage, say "turn on gesture control" or use the **Gesture control** switch at
  the top of the stage. The camera follows your hands, a hand of glass appears inside the build, and the part under your
  fingertip lights up. Pinch and drag turns the build; pinch and hold zooms in (push the hand forward to zoom out); two
  pinches spread apart pull it apart; pinch a lit part to lift it out; double pinch a part and Jarvis says what it is;
  one fist raised or lowered is the throttle of a build that runs; a peace sign held puts everything back. A card lists
  the gestures for 20 seconds each time it comes on. "Gesture control off" lets the camera go.
- **The shelf**: every build is already saved; now there is a way back to it. "Show me my builds", the **Saved builds**
  button on the stage, or "pull up the watch" (any word of a build's title). Opening a saved build asks no brain and
  costs nothing. Each person has their own shelf.
- **Two showpieces** on everyone's shelf from the first start: "pull up the jet engine" and "pull up the refined gaming
  PC". They run: "start the engine", "full power", "throttle to 60 percent", "back to idle", "shut it down"; for the PC
  "boot it up", "show me the airflow", "fan sound off". Every part comes out by hand.
- **"What is this?"** with a fingertip on a part, or a part in your fingers: its name and what it does. New builds
  carry a sentence for each part, so the answer is instant.
- **HOLO on the galaxy is steadier** (the same hand tracker): it runs in a worker, so the page no longer stutters while
  it reads the camera; a hand the camera loses for a frame or two is carried instead of dropped; the camera is asked for
  1280x720. The red arrow pointer and the other fixes made here are kept.
- Self-test **P** grew to cover it (15 more checks, 4 of them in a real browser, where it now takes a few minutes
  longer); self-test **J** checks the tracker's new file.

### Different from V8.3, on purpose
- **The hand tracker's worker copy is made here, not taken from the package.** V8.3 ships a second copy of Google's
  MediaPipe library for the worker, made from the unmodified library, so it still carries the usage-logging call to
  Google that was switched off in this repo's copy. Ours is made from our copy.
- The showpieces live in `workshop/showpieces/` and are put on each person's shelf when Jarvis starts; there is no
  `make.py` to run. A showpiece someone changed by talking to it is left alone until its files change.
- Talking to a showpiece ("make the fans green") goes to the brain you are on, like a change to any build. V8.3 sent
  it to Claude and billed the key.
- A showpiece you write yourself is labelled "Showpiece · built by hand". The gaming PC keeps its maker's own label
  ("Built with Claude Fable 5.2"), which is how it was made.
- Not brought over (as in 1.1.0): the "fable" screen-takeover tier.

### Changed
- An upgrade now notices when the Workshop's stage was bundled from an older release and bundles it again. If that
  cannot run (no internet), the Workshop says so in one line and everything else works; `sudo ./deploy/install.sh
  --vendor` fixes it.
- The gesture notes the page sends home (`/holo/diag`, kept in memory only) now take the stage's events and the
  tracker's own numbers: frames a second, milliseconds a frame, how often a hand was lost.

### Good to know
- No new outside connection. The camera picture never leaves the browser: the tracker runs there, and the stage gets
  plain numbers (21 points a hand). The stage frame itself never gets the camera.
- Gesture control needs a webcam, Chrome or Edge with hardware acceleration on, and https (as the microphone does).
- The gesture timings were tuned on one person's hands and camera. If your pinch reads differently, the dials are
  named constants at the top of `viewer/v8/holostage.js`.
- The PC's parts are named after the real products they are modelled on (plain lettering, no logos). Jarvis is not
  affiliated with those companies.
- The fan sound plays only after a click or a key press on the page (the browser's rule), never in a `?mute=1` tab.
- To change a showpiece: `deploy/sections/MAKERS.md`, "The showpieces".

---

## 1.5.1 — 2026-11-19

A fix only. Install it and nothing else changes.

### Fixed
- **"Turn off the entryway lights" turned off the bedroom light.** The house lookup counted the word "light" as part
  of a name, so a light called "Bedroom Light" beat a group called "Entry Way", and "entryway" did not find
  "Entry Way" at all. Now the words that name the room or thing must be found, a missing or extra space no longer
  matters ("entryway" finds "Entry Way", "front porch" finds "Frontporch"), and "lights" only says a light is wanted.
- Lights in a room the house does not have are now refused ("I can find nothing called…") instead of guessed.
- Self-test **B** grew to cover it.

---

## 1.5.0 — 2026-11-19

The Jarvis app can speak. Your setup keeps working as it is; nothing to set up.

### New
- **Answers in Jarvis's own voice, for the app**: `POST /api/v1/speech` gives the app an answer as audio, in the same
  household voice the page uses. A long answer comes in pieces cut at sentence ends, so speech starts quickly. Web
  addresses, code and markdown marks are left out of what is said.
- If the voice is not answering, the app is told so and uses the phone's own voice instead of going silent.
- `hello` now reports whether this Jarvis can speak (`features.speech`).
- Self-test **S** grew to cover it.

### Good to know
- No new outside connection: the audio is made by the voice already on your network.
- Details: `deploy/sections/APP.md`, "Speaking an answer".

---

## 1.4.0 — 2026-11-19

The hub's side of a Jarvis app for your phone. Your setup keeps working as it is: nothing changes on the page, and
notifications stay off until you set them. There is no app in this release; this is what one is built against.

### New
- **An API for the app**: `/api/v1` (hello, messages, the conversation, phones). Messages are made of typed parts
  (text, a link, a picture, a location), so the share sheet and photos later need no new format. It is versioned:
  what is under `/api/v1` stays as it is, and `hello` tells the app what this hub can do.
- **A retry never runs twice**: each message carries the app's own id; the same id again gets the first answer back.
  "Text Riley..." cannot go out twice because a phone was on a bad connection.
- **Answers as they happen**: asked for as events, a turn arrives as ack / working / delta / done, with a sign of life
  every 10 seconds so a slow answer is not cut off on the way.
- **A sign-in for each phone**: the app signs in at the front door once and keeps a device token. The phone shows on
  the Family page under Devices ("Jarvis app on Sam's iPhone") and is signed out there, alone. The token stops at the
  front door.
- **Notifications through Apple** (optional): with your own Apple push key, reminders and notes reach the Jarvis app;
  an answer the phone did not wait for arrives as a notification; a phone that deleted the app is forgotten by itself.
  Reminders still go through the Home Assistant app for anyone without the Jarvis app, or when Apple can't be reached.
- New tool `notify_app`; `"app"` in `/api/integrations`; a line in the setup checklist; new self-test **S**.

### Setup (only if you want notifications)
```
sudo ./deploy/install.sh --app            # asks for the .p8 key, its Key ID, your Team ID, the bundle identifier
```
or, with no questions: `sudo python3 /opt/knowledge-galaxy/setup_app.py --key-file ... --key-id ... --team-id ...
--bundle-id ...`. `--show` says what is set (never the key); `--off` switches it off. Nothing to edit by hand.
Everything, including the service token an app needs from outside the house: `deploy/sections/APP.md`.

### Good to know
- One new outside connection, and only once notifications are set and a phone has registered: Apple's push service
  (`api.push.apple.com`, or the sandbox host for a build installed from Xcode). Apple speaks only HTTP/2, so this one
  call is made by the system's `curl`; it is checked and logged as CLOUD and SPAWN. `deploy/NETWORK-AUDIT.md`.
- Sent to Apple: the notification's words, that phone's push token, and a token signed with your key. The key stays
  on the hub (in `config.json`, so each person's Jarvis has it without a shared file).
- From outside the house the outside door still applies. The app gets through it with a Cloudflare Access service
  token; nothing changed in the door itself.
- The page keeps its own addresses in this release; the app and the page are answered by the same Jarvis.
- A photo sent through the API is looked at and answered, but its bytes are not kept in the conversation.

---

## 1.3.0 — 2026-11-13

Installer conveniences and fixes found while installing 1.2.0. Your setup keeps working as it is.

### New
- **Ask for just one key**: `sudo ./deploy/install.sh --keys-only claude` asks only for the items you name
  (comma-separated: `claude`, `google`, `telegram`, `hue`, ...). A misspelt name lists the real ones.
- **One-command upgrades from GitHub**: `./deploy/update.sh` pulls the newest code into a git clone on the VM and runs
  the installer, so there is no release file to copy over. One-time setup with a read-only deploy key:
  `deploy/INSTALL-LINUX.md`, "Upgrades straight from GitHub". Installing from a release file works as before.

### Fixed
- preflight's EYES check warned "pick a brain that can see" when the brain read the test picture correctly but said the
  number in words ("seven hundred and forty-two"). Digits or words both count now.
- Family mode: every upgrade printed "config.json: added telephony.pin" and put a placeholder PIN back, which the
  family setup then removed again. The PIN lives in the front door, so upgrades now leave it alone. (No code was ever
  changed by this: the placeholder was ignored.)
- The installer's last line always said "Next: NPMPlus proxy host + Technitium record for jarvis.example.com". It now
  names your address, and says "Jarvis is at https://..." when the name already resolves.
- New self-test **R** (14 checks).

---

## 1.2.0 — 2026-11-13

Jarvis can be used from outside the house, through Cloudflare Access. Off until you set it; your setup keeps working
as it is, and at home nothing changes.

### New
- **The outside door**: a request that arrives through Cloudflare is let in only when it carries the token Cloudflare
  Access signed for your application, after its own sign-in (a one-time code by email). Jarvis checks the signature
  against your team's keys, the application, and the expiry on every request. Without the setting, without a token, or
  with someone else's Cloudflare account in front of your address, it is refused exactly as before.
- Family mode keeps both sign-ins from outside: Cloudflare's, then your Jarvis passphrase. The front door checks the
  token and passes on the visitor's real address, so "too many tries" counts per visitor.
- https replies from the sign-in page now tell the browser to stay on https (HSTS).
- preflight: a line for the outside door (closed / set / the front door is missing the setting). New self-test **Q**
  (56 checks).

### Setup (only if you want it)
```
sudo ./deploy/install.sh --outside        # asks for your team name and the application's AUD tag, then restarts
```
or, with no questions: `sudo python3 /opt/knowledge-galaxy/setup_outside.py --team yourteam --aud <tag>` and restart.
`--show` says what is set; `--off` closes the door. Nothing to edit by hand. The Cloudflare, NPMPlus and DNS steps:
`deploy/sections/OUTSIDE.md`.

### Good to know
- Single mode has no sign-in of its own, so from outside Cloudflare's is the only one.
- Pairing a computer for screen takeover, and a Jarvis transferred to someone's machine, stay home-network only.
- One new outside connection, logged as CLOUD: your team's public signing keys
  (`https://<team_domain>/cdn-cgi/access/certs`). `deploy/NETWORK-AUDIT.md`.
- The installer now copies `access_link.py` beside the front door. Upgrade with the installer, not by copying files.

---

## 1.1.0 — 2026-11-13

New features from the V8.2 package (the Workshop, the Team, the Studio), rebuilt to run on **your own brain** first.
Your setup keeps working as it is; nothing here needs a key. One step to switch them on: run the installer with
`--vendor` (the Workshop's stage) and, for videos, `--with-studio`.

### New
- **The Workshop**: "build me a mechanical watch movement", "design a wireless speaker", "build me a camera drone". The
  model is assembled part by part on a 3D stage while the brain writes it. Then talk to it: "make the rotor rose gold"
  rebuilds only that part, "what is that part?" is answered, and "pull it apart", "label the parts", "from the top",
  "make it night", "hologram", "close it" are instant. "Open the workshop" and drop a picture (a product photo, a sketch,
  a floor plan) to build from it; that needs a brain that can see (`vision.brains`). "3D print it" downloads one STL per
  piece as a zip.
- **The Team**: "put the team on Luigi's Pizza in Toronto". A boss brain picks 3 to 6 of thirteen specialists and briefs
  them; each searches the web through your SearXNG, reads the pages and reports; the boss gives a spoken verdict and
  three next moves. The report is filed as a note (a star in the galaxy).
- **The Studio**: "make me a 20 second ad for my bakery", "turn my note on pricing into a reel", "make a video explaining
  that teardown", "make a video of what we built this week", "play the video you made". Jarvis writes the script, speaks
  every line in the household voice, an editor writes the film, a checker runs, and it renders on this machine. The film
  plays in the page, with a Download button. Say "vertical", "square" or "no narration".
- **Which brain**: each of these uses, in order, its own setting (`workshop.brain`, `team.boss`, `video.brain`), else the
  brain you are on (the ◆ pill), else the household's LAN brain. So "switch to Claude" then "build me a watch" builds on
  Claude, exactly as chat does. "Build it on Claude" also works from a LAN brain: it asks first, because it costs money
  (V8.2's guide says roughly $1 to $4 a build). A page request alone can never pick the paid brain.
- **Made for a LAN brain's smaller window** (a cloud brain is sent V8.2's requests unchanged): the builder is told its
  budget so it plans fewer, smaller parts and finishes; a build that still runs out of room is continued once from its
  last whole part; a change is sent with the build as it stands (the part you named first) instead of the whole
  conversation; `<think>` blocks never reach the build; JSON answers are read leniently; a server that refuses an option
  (`stream_options`, `response_format`, or, on Claude, fast mode / adaptive thinking / effort) is retried without it and
  remembered.
- **Optional, cloud**: the Workshop's photo step ("photograph it", floor-plan miniatures) needs an OpenAI key
  (`openai.api_key`) and `network.models_lan_only: false`. Without both it says so in one line and everything else works.
- preflight: a live Workshop build on the brain it would use (first part, total time, parts), the stage's sandbox, the
  Team's brains and web search, a 1.5 second test film. New self-test **P** (82 checks; the browser part needs Playwright).
- Setup checklist: four new lines (Workshop, its photos, the Team's web search, the Studio).

### Different from V8.2, on purpose
- No Claude key is needed and none is read from `model.api_key`: the brains on your shelf carry their own.
- Model-written code still runs only in the sandboxed stage frame (an opaque origin, `connect-src 'none'`), and the stage
  no longer loads three.js from a CDN: `setup_vendor.py` bundles it with the stage kit. Self-test P runs a hostile part
  inside the real stage and checks it can reach nothing.
- The Team's workers use your SearXNG and Jarvis's own page reader (logged as WEB), not Anthropic's web search.
- The Studio's editor is OpenCode on the household brain (or, without OpenCode, the brain writes the page in one
  answer). Films load GSAP from a local file, never a CDN, and by default use only fonts installed on the server
  (`video.fonts: "web"` restores V8.2's Google Fonts). HyperFrames is pointed at the Chrome already on the server (left
  alone it downloads its own), with telemetry, update checks and self-installs off; every launch is logged as SPAWN.
- A server has no desktop: films play in the page instead of the desktop player, STL files and saved pictures download
  through the browser instead of going to ~/Downloads, and "open it in its own window" opens a browser tab.
- Not brought over: the "fable" screen-takeover tier (takeover runs on UI-TARS here) and the Venice "gloves off" brain.

### Changed
- The Fable brain in the shipped config is now `claude-fable-5-2`. Your own `config.json` is never rewritten: to move
  yours, change `brains.fable.model` there.
- A child's Jarvis: the page's own mission button (`/mission_start`) now obeys the same "missions" switch as the tool
  did. The Team and video missions follow that switch; the Workshop stays on (LAN brain only, no paid photo step).
- Installer: `--with-studio`; `workshop/` is installed; family copies and "transfer to my machine" carry it too.

### Setup
```
sudo ./deploy/install.sh --vendor                 # once: bundles the Workshop's stage (and refreshes the 3D libraries)
sudo ./deploy/install.sh --with-studio            # optional: videos (ffmpeg, fonts, HyperFrames + GSAP pinned)
```
Details, every phrase and every setting: `deploy/sections/MAKERS.md`. What connects where: `deploy/NETWORK-AUDIT.md`.

---

## 1.0.0 — 2026-11-01

The first numbered release. Everything up to the dated build `2026-11-01h`, checked end to end on the hub.

### What Jarvis does
- **The page**: the 3D knowledge galaxy of your notes, with a chat and voice assistant beside it. Click the ◆ brain
  pill to pick which brain answers (or say "use gemma 4").
- **Family**: one sign-in at your address, a private Jarvis for each person, children's limits set by a parent on the
  Family page.
- **Phone line** (Asterisk + Telnyx): one family number, a personal 6-digit code per person. Jarvis places calls for
  you, calls you back, reads a plain summary afterwards, and records only when asked (it says so at the start;
  recordings are kept 30 days).
- **Texts** (iMessage through the family Mac): "text Riley…" asks first, then sends. Family members can text Jarvis
  back and their own Jarvis answers (one-to-one texts only, never group chats). "Text me at 5 to…" reminders.
- **HOLO**: reach into the galaxy with your hands; a red arrow shows where you're aiming.
- **EYES / WATCH / FOCUS**, Home Assistant control, Google (Gmail, Calendar, Sheets, Docs, Drive), app connections
  (MCP), missions, screen takeover, the reflex strip.
- **Privacy**: nothing leaves your network except what you've switched on; every outside request is checked and
  logged (self-test J). Send, spend, delete and secure actions always ask first.

### Fixed in the overnight audit (2026-11-01)
- A web page on another site could steer Jarvis by pointing its own name at your server (DNS rebinding): only your
  addresses and configured names are answered now (`server.allowed_hosts` adds more).
- The page runs only its own scripts (the browser's script rule no longer allows anything inline but those).
- Two quick "yes"es could send a text or place a call twice.
- Switching to the Claude brain while running always failed.
- A call could stay stuck when Asterisk stopped reporting; Asterisk could restart during a call after an address change.
- The Family page could reuse an earlier request's body on a kept-open connection.
- The "still on it…" voice kept talking after a request failed; a question asked during a card read got stuck.
- Memory slowly grew from spoken audio, old call cards, sign-in attempts and the voice cache.
- An app (MCP) tool call could be repeated after it had already run.
- Sign-in tabs could steer the Jarvis tab back; a program could be opened by the "open file" tool.
- Setup scripts could leave `config.json` readable to everyone for a moment.
- Dead code removed (11 unused Google helpers, a hidden star field, unused imports).

### On the family Mac (texts)
- The installer prefers Homebrew's Python: macOS never lets Apple's own Python have the Full Disk Access replies need.
- Clear errors: "no Messages database" vs "no Full Disk Access".
- After a reply, the conversation is opened in Messages so it counts as read (turn on Send Read Receipts).
