// MISSIONS: the long jobs. "Deploy the fleet on ...", "build me a ...", "make a video about ..." start one; a card at the lower left
// follows it and ends with what came of it. Written for this project; the server's half is missions_link.py and video_link.py.
//
//   KINDS       what each job is called here, what is said when it starts, the steps on its card, how its result is shown
//   understand  a sentence -> the job it asks for, or null. Word lists and a small scanner instead of patterns nobody can read
//   follow      asks the server what is new until the job has ended, well or badly
//   Crew        while the fleet works, its three agents fly through the galaxy
//
// Other scripts use window.__missionAdopt(mission), for a job the brain or a teardown started. A website teardown has its own panel
// (teardown.js: __teardownMission), so it gets no card. Text from the server is only ever set as text, never as HTML.
import * as THREE from "three";
import SpriteText from "three-spritetext";

const BUILD_STEPS = ["SCAFFOLD", "CODE", "TEST", "LAUNCH"];
const KINDS = {
  fleet: { icon: "⚔️", start: "The fleet is on its way, sir.", show: fleetReport },
  build: { icon: "🏗️", start: "I'll build that, sir, and try it out before I show it to you.", steps: BUILD_STEPS, show: builtApp },
  buildapp: { icon: "🛠️", start: "I'm on it, sir. It won't take long.", steps: BUILD_STEPS, show: builtApp },
  video: { icon: "🎬", start: "A film it is, sir: first the script, then the pictures, a check and the render. It takes a few minutes.",
    steps: ["SCRIPT", "WRITE", "CHECK", "RENDER"], show: finishedFilm },
  rea: { icon: "🔬", start: "I'm taking it apart, sir.", show: (r) => [line(r.summary || r.spoken || "The write-up is in your notes, sir.")] },
};
const COLOURS = { SCOUT: "#62dbff", REA: "#62dbff", FORGE: "#f4a93a", BUILDER: "#f4a93a", EDITOR: "#f4a93a", SAGE: "#b58cff", JARVIS: "#34d399" };
const EVERY = 800, HIDDEN = 4000, LOST = 3000;      // ms between two looks: page in sight, page hidden, no answer
const GIVE_UP = 20;                                 // that many looks at a job the server does not know (it was restarted) end the card
const LINES = 8;                                    // news lines on a card

const jobs = new Map();                             // id -> job
let dock = null;
const page = () => window.__jarvis;
const say = async (words) => { try { await page().say(words); } catch { /* it is on the card too */ } };

/* ---------------------------------------------------------------- understanding a sentence */
const list = (words) => words.trim().split(/\s*\|\s*/);
const MAKE = list("build | make | create | code | develop | write | generate | design | prototype | craft | produce | whip up | spin up | put together | cook up | ship");
const FILM = list("make | create | produce | render | cut | generate | do | put together | whip up | shoot");
const WANT = list("i want | i need | i would like | i want to have | i need to have | i would like to have");
const OPEN = list("open | launch | show me | bring up | pull up | run");
const PLAY = list("play | open | show me | watch | bring up | pull up");
const THINGS = new Set(list(`app | application | web app | webapp | site | website | web page | webpage | page | tool | game | dashboard | landing page | landingpage |
  landing | portfolio | calculator | tracker | timer | clone | editor | player | generator | simulator | visualizer | visualiser | prototype | demo | widget | form | board |
  planner | to-do | todo | to-do list | todo list | journal | diary | budget | budgeter | invoice | invoicer | scheduler | booking page | booking system | booking tool |
  quiz | flashcard | flashcards | slideshow | presentation | deck | spreadsheet | table | chart | graph | map | kanban | crm | cms | blog | store | shop | storefront |
  checkout | chat | chatbot | bot | assistant | interface | ui | mockup | wireframe | animation | effect | component | screen | menu | gallery | viewer | reader |
  converter | counter | stopwatch | clock | checklist | recipe book | resume | cv`));
const FILMS = new Set(list(`video | videos | reel | reels | short | shorts | clip | ad | advert | commercial | promo | trailer | teaser | explainer | intro | bumper | spot |
  motion graphic | motion graphics | film`));
const NOT_A_FILM = new Set(list("app | application | player | editor | site | website | page | tool | game | maker | generator | library | gallery"));     // "a video player" is an app
const BUILT = new Set(list("app | application | build | site | website | page | thing"));
const FINISHED = new Set(list("video | reel | short | clip | ad | promo | trailer | film"));
const NEWEST = new Set(list("last | latest | new | newest | finished"));

/** The words of a sentence with their places, so that the rest of it can be taken over as it was written. */
function read(sentence) {
  const words = [...String(sentence || "").matchAll(/[\w'’-]+/g)].map((m) => ({ w: m[0].toLowerCase().replace("’", "'"), at: m.index, end: m.index + m[0].length }));
  const near = (i) => i === 0 || i < words.length && /^\s+$/.test(sentence.slice(words[i - 1].end, words[i].at));       // only a space before it: still the same phrase
  // do these words stand at i? -> where they end, or -1
  const at = (i, phrase) => { const p = phrase.split(" "); return p.every((x, k) => words[i + k]?.w === x && (k === 0 || near(i + k))) ? i + p.length : -1; };
  const skip = (i, ...some) => { for (const x of some) if (words[i]?.w === x && near(i)) return i + 1; return i; };
  // the first of these nouns from i on, with at most `most` other words before it -> {from, to}
  const noun = (i, nouns, most) => {
    for (let k = i; k <= i + most && k < words.length && near(k); k++)
      for (const n of [2, 1]) if (k + n <= words.length && (n === 1 || near(k + 1)) && nouns.has(words.slice(k, k + n).map((x) => x.w).join(" "))) return { from: k, to: k + n };
    return null;
  };
  return { words, near, at, skip, noun, rest: (i) => (words[i] ? sentence.slice(words[i].at) : "") };
}
const tidy = (text) => String(text || "").replace(/^[\s,.:;!—–-]+/, "").replace(/^(?:on|about|for|to|that|of)\s+/i, "").trim();

/** "<make> me a <few words> <noun> ...": everything from the "a" on, or "". */
function something(sentence, { verbs, before, nouns, most, unless }) {
  const s = read(sentence), wishes = WANT.map((v) => [v, ["a", "an", "my own"], most]);
  for (let i = 0; i < s.words.length; i++) {
    for (const [verb, articles, few] of [...verbs.map((v) => [v, before, most]), ...wishes]) {
      let k = s.at(i, verb);
      if (k < 0) continue;
      if (articles === before) k = s.skip(s.skip(k, "me", "us"), "up");
      for (const article of articles) {
        const a = s.near(k) ? s.at(k, article) : -1, thing = a < 0 ? null : s.noun(a, nouns, few);
        if (thing && !(unless && s.near(thing.to) && unless.has(s.words[thing.to].w))) return s.rest(k);
      }
    }
  }
  return "";
}

/** "open the notes app you built", "play the latest video": the words that say which one, or null when it is not that. */
function shown(sentence, verbs, nouns, makers) {
  const s = read(sentence);
  for (let i = 0; i < s.words.length; i++) for (const verb of verbs) {
    let k = s.at(i, verb);
    if (k < 0 || k >= s.words.length) continue;
    k = s.skip(k, "the", "my", "that", "this");
    const newest = NEWEST.has(s.words[k]?.w), thing = s.noun(newest ? k + 1 : k, nouns, 3);
    if (!thing) continue;
    const by = s.skip(thing.to, "that"), made = s.skip(by + 1, "just", "recently");
    const ours = /^(?:you|jarvis|he)$/i.test(s.words[by]?.w || "") && makers.includes(s.words[made]?.w);
    if (ours || (newest && thing.from === k + 1)) return s.words.slice(newest ? k + 1 : k, thing.from).map((x) => x.w);
  }
  return null;
}

// "my own version of that", "rebuild that site": from the newest teardown. One with a name ("of example.com") has to be taken apart
// first, which is teardown.js's business, so an "of" after it means: not here.
const NOUN = "(?:tear ?down|site|app|website|page|thing)";
const THAT = `(?:(?:that|it|this)(?: ${NOUN})?|the (?:(?:last|latest|previous) )?${NOUN})`;
const OWN = new RegExp(`\\b(?:(?:build|make|create|code|develop)(?: me)?(?: up)? my own (?:version|copy|take|spin|replica)(?: of ${THAT})?|(?:rebuild|re-?create|replicate) ${THAT})\\b(?!\\s+of\\b)(.*)`, "i");
const FLEET = /\b(?:(?:assemble|deploy|launch) the fleet|put the fleet on|fleet(?=[,:]\s*\S))\b(.*)/i;
const INTO = /\bturn\s+((?:my|the|that|this)\s+.+?)\s+into\s+(.*)/i;

function understand(sentence) {
  const q = String(sentence || "");
  let m;
  if ((m = q.match(FLEET))) return { kind: "fleet", brief: tidy(m[1]) };
  if ((m = q.match(INTO)) && read(m[2]).noun(0, FILMS, 5)) return { kind: "video", brief: `Turn ${m[1]} into ${m[2]}`.trim() };
  const film = something(q, { verbs: FILM, before: ["a", "an", "the", "my", "one", "some", "another"], nouns: FILMS, most: 8, unless: NOT_A_FILM });
  if (film) return { kind: "video", brief: tidy(film) };
  const seen = shown(q, PLAY, FINISHED, ["made", "rendered", "created", "cut", "produced", "built"]);
  if (seen) return { play: q };
  if ((m = q.match(OWN))) {
    const more = tidy(m[1]).replace(/^(?:but|and)\s+/i, "");
    return { kind: "build", brief: "My own, original version of what was taken apart last" + (more ? `, with this: ${more}` : ""), opts: { from_teardown: true } };
  }
  const thing = something(q, { verbs: MAKE, before: ["a", "an", "the", "my", "one", "some"], nouns: THINGS, most: 7 });
  if (thing) return { kind: "build", brief: tidy(thing) };
  const which = shown(q, OPEN, BUILT, ["built", "made", "created", "coded"]);
  return which && { open: which };
}

async function act(sentence) {
  const u = understand(sentence);
  if (!u) return;
  if (u.play) return playFilm({ hint: u.play });
  if (u.open) return openBuilt(u.open);
  if (!u.brief) return say("On what, sir? Say it once more with the subject: \"deploy the fleet on ...\"");
  await say(KINDS[u.kind].start);
  let r = null;
  try { r = await page().post("/mission_start", { kind: u.kind, brief: u.brief, ...u.opts }, 20000); } catch { /* said below */ }
  if (!r?.id) return say(r?.error || "That could not be started, sir: the server didn't answer.");
  adopt({ ...r, kind: u.kind, brief: u.brief });
}

/* ---------------------------------------------------------------- opening what was made */
/** A page of this server in a window of its own, which cannot reach back into this one. -> did the browser allow it? */
function openPage(address) {
  let url = null;
  try { url = new URL(address, location.href); } catch { return false; }
  if (!/^https?:$/.test(url.protocol) || url.origin !== location.origin) return false;
  const w = window.open(url.href, "_blank");
  if (w) w.opener = null;
  return !!w;
}

async function openBuilt(which) {
  let builds = [];
  try { builds = (await (await fetch("/mission_builds")).json()).builds || []; } catch { /* as if there were none */ }
  if (!builds.length) return say("I haven't built anything yet, sir.");
  const fits = (b) => { const about = `${b.brief} ${b.note}`.toLowerCase(); return which.filter((w) => about.includes(w)).length; };
  const best = builds.reduce((a, b) => (fits(b) > fits(a) ? b : a));          // the newest comes first and wins a tie
  if (which.length && !fits(best)) return say(`I find no build like that, sir. The newest one is ${best.brief}.`);
  if (openPage(best.url)) return say("Here it is, sir.");
  const card = newCard("🏗️", best.brief || "The app", () => card.box.remove());       // browsers only let a click open a window
  card.result.append(line("Your browser wants a click for this:"), button("Open it", () => openPage(best.url)));
  return say("Your browser wants a click for that, sir. The button is on the screen.");
}

async function playFilm(which) {
  let r = null;
  try { r = await page().post("/video/play", which, 15000); } catch { /* said below */ }
  if (!r?.url) return say(r?.error || "There is no film yet, sir.");
  window.__kgPlayVideo?.(r.url, r.title, r.download);
  return "hint" in which ? say(r.title ? `Here is ${String(r.title).slice(0, 80)}, sir.` : "Here it is, sir.") : undefined;
}

/* ---------------------------------------------------------------- a job, from its start to its end */
function adopt(m) {
  if (!m?.id || !KINDS[m.kind] || jobs.has(m.id)) return;
  const job = { id: m.id, kind: m.kind, title: m.title || m.kind, brief: m.brief || "", status: "running", result: null, chained: false, seen: 0, lost: 0, timer: 0 };
  jobs.set(job.id, job);
  job.panel = job.kind === "rea" ? window.__teardownMission : null;
  if (job.panel) job.panel.start(job);
  else {
    const kind = KINDS[job.kind];
    job.card = newCard(kind.icon, job.title, () => dismiss(job), kind.steps);
    step(job, kind.steps?.[0]);
  }
  if (job.kind === "fleet") job.crew = Crew.launch();
  again(job, EVERY);
}

const again = (job, ms) => { clearTimeout(job.timer); job.timer = setTimeout(follow, ms, job); };

function dismiss(job) {
  clearTimeout(job.timer);
  jobs.delete(job.id);
  if (job.status === "running") page().post("/mission_cancel", { id: job.id }, 8000).catch(() => {});       // the ✕ of a running job stops it
  job.crew?.vanish();
  job.card?.box.remove();
}

async function follow(job) {
  let d = null;
  try { d = await (await fetch(`/mission_events?id=${encodeURIComponent(job.id)}&since=${job.seen}`)).json(); } catch { /* the hub is restarting, or the network is */ }
  if (!jobs.has(job.id)) return;                    // dismissed in the meantime
  if (!d?.status) {
    if (d && ++job.lost >= GIVE_UP) return end(job, "error", "The server no longer knows this job. It was probably restarted.");
    return again(job, LOST);
  }
  job.lost = 0;
  job.seen = d.next ?? job.seen + (d.events || []).length;
  for (const e of d.events || []) news(job, e);
  if (d.status === "running") return again(job, document.hidden ? HIDDEN : EVERY);
  job.result = d.result;
  // the server adds its last line just after it marks the job as ended: one more look for it, then it is over
  if (!job.ended) { end(job, d.status, d.error); again(job, 1500); }
}

function news(job, e) {
  if (job.panel) return job.panel.event(job, e);
  job.crew?.hear(e);
  if (e.kind === "stage") step(job, e.label);
  const who = el("b", {}, e.agent);
  who.style.color = COLOURS[e.agent] || "";
  job.card.news.append(el("div", { className: e.kind === "error" ? "bad" : "" }, who, ` · ${e.label || e.kind}`));
  while (job.card.news.children.length > LINES) job.card.news.firstChild.remove();
}

function step(job, name) {                          // every step up to the furthest one reached is lit: some are never announced
  const steps = [...(job.card?.steps?.children || [])], i = steps.findIndex((x) => x.textContent === String(name).toUpperCase());
  steps.forEach((x, k) => { if (k <= i) x.classList.add("on"); });
}

async function end(job, status, why) {
  const well = status === "done" && job.result, r = job.result || {};
  job.status = status; job.ended = true;
  if (well) job.crew?.home(); else job.crew?.vanish();
  if (job.card) {
    job.card.lamp.className = `lamp ${well ? "good" : "bad"}`;
    job.card.result.replaceChildren(...(well ? KINDS[job.kind].show(r) : [line(why || (status === "cancelled" ? "Stopped." : "It didn't work."), "bad")]));
  }
  if (well && job.kind === "rea") window.__teardownBirth?.(r);
  if (well && job.kind === "video") newStar(r);
  await job.panel?.done(job);
  if (!well) return status === "cancelled" || job.panel ? undefined : say(`That one stopped, sir. ${why || ""}`.trim());
  const words = r.read || r.summary;
  if (words) { try { page().setLastNote(words); } catch { /* only for "read it out loud" */ } await say(words); }
  if (r.next_mission && !job.chained) { job.chained = true; adopt(r.next_mission); }          // a teardown with "... and build me one"
}

/** The film's note, which the server has written already, appears in the galaxy beside the one called HyperFrames (made first if need be). */
async function newStar(r) {
  try {
    const os = window.__os, find = (label) => os.data.nodes.findIndex((n) => String(n.label || "") === label);
    if (!r.label || find(r.label) >= 0 || (r.rel && os.data.nodes.some((n) => n.id === r.rel))) return;
    let beside = find("HyperFrames");
    if (beside < 0 && r.concept) {
      const by = r.concept.anchor_label ? find(r.concept.anchor_label) : -1;
      os.addNote(r.concept.label, r.concept.text, by < 0 ? null : by, r.concept.group || "concept");
      beside = os.data.nodes.length - 1;
      await new Promise((ok) => setTimeout(ok, 1900));                       // one arrival at a time: the camera flies to each
    }
    os.addNote(r.label, r.summary || r.title || r.label, beside < 0 ? null : beside, "note");
  } catch (e) { console.warn("[missions] the film's star", e); }
}

/* ---------------------------------------------------------------- cards */
function el(tag, props, ...inside) { const e = Object.assign(document.createElement(tag), props); e.append(...inside.filter(Boolean)); return e; }
const line = (text, how = "") => el("p", { className: how }, String(text));
const button = (text, onclick) => el("button", { type: "button", onclick }, text);
const picture = (src) => el("img", { src, alt: "" });

const LOOK = `
#j-missions { --go: #34d399; --line: #34d3992e; position: fixed; left: 286px; bottom: 100px; z-index: 56; width: 300px; max-height: 62vh; overflow: hidden auto; display: grid; gap: 10px;
  font: 10.5px/1.5 "SF Mono", ui-monospace, Menlo, monospace; color: #cdd8d2; transition: left .35s; scrollbar-width: thin; scrollbar-color: #1c3a2e transparent; }
#j-missions:empty { display: none; }
body.collapsed #j-missions { left: 22px; }
body.kg-narrow #j-missions { left: 8px; right: 8px; width: auto; bottom: 190px; max-height: 40vh; }
#j-missions section { padding: 10px 12px; background: #0a1014f0; border: 1px solid #34d39966; border-radius: 12px; box-shadow: 0 12px 40px #0000008c; animation: mission-in .3s ease-out; }
@keyframes mission-in { from { opacity: 0; transform: translateX(-14px); } }
#j-missions header { display: flex; align-items: center; gap: 7px; font-size: 14px; }
#j-missions h3 { flex: 1; margin: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; font-size: 10px; letter-spacing: .12em; text-transform: uppercase; color: #bfe8d6; }
#j-missions header button { all: unset; padding: 0 4px; font-size: 12px; color: #5a6b62; cursor: pointer; }
#j-missions header button:is(:hover, :focus-visible) { color: #eaf0ec; }
#j-missions .lamp { width: 8px; height: 8px; border-radius: 50%; color: #62dbff; background: currentColor; box-shadow: 0 0 8px currentColor; animation: mission-lamp 1.1s ease-in-out infinite; }
@keyframes mission-lamp { 0%, 100% { opacity: .35; transform: scale(.8); } }
#j-missions .lamp.good { color: var(--go); animation: none; }
#j-missions .lamp.bad { color: #ff5d5d; animation: none; }
#j-missions .news { font-size: 9.5px; color: #7fa89a; }
#j-missions .news:not(:empty), #j-missions .steps { margin-top: 8px; }
#j-missions .news div { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
#j-missions .bad { color: #ff9d8f; }
#j-missions .good { color: var(--go); }
#j-missions .steps { display: grid; grid-auto-flow: column; grid-auto-columns: 1fr; gap: 4px; font-size: 8.5px; letter-spacing: .08em; text-align: center; color: #3f584d; }
#j-missions .steps span { padding: 3px 0; border: 1px solid var(--line); border-radius: 5px; }
#j-missions .steps .on { color: var(--go); border-color: #34d39999; background: #34d3991a; }
#j-missions p { margin: 6px 0 0; overflow-wrap: anywhere; }
#j-missions p.small { font-size: 9.5px; }
#j-missions p.small:not(.good, .bad, .hm) { color: #5a6b62; }
#j-missions .hm { color: #f4a93a; }
#j-missions img { display: block; box-sizing: border-box; width: 100%; height: 96px; margin-top: 6px; object-fit: cover; object-position: top; border: 1px solid var(--line); border-radius: 8px; }
#j-missions .result button { margin: 7px 6px 0 0; padding: 5px 12px; font: 10px "SF Mono", ui-monospace, Menlo, monospace; letter-spacing: .06em; color: #7ef0c2; background: #34d39929; border: 1px solid #34d39980; border-radius: 7px; cursor: pointer; }
#j-missions .result button:hover { filter: brightness(1.3); }
`;

function newCard(icon, title, onClose, steps) {
  const c = { lamp: el("span", { className: "lamp" }), news: el("div", { className: "news" }), result: el("div", { className: "result" }),
    steps: steps && el("div", { className: "steps" }, ...steps.map((s) => el("span", {}, s))) };
  c.box = el("section", {}, el("header", {}, icon, el("h3", { title }, title), c.lamp, el("button", { type: "button", title: "Dismiss", ariaLabel: "Dismiss", onclick: onClose }, "✕")), c.news, c.steps, c.result);
  dock.append(c.box);
  return c;
}

function fleetReport(r) {
  return [line(r.summary || "The fleet is back, sir."), line(`${Object.keys(r.sections || {}).join(", ").toLowerCase()} · the report is in your notes`, "small")];
}

function tested(t, clean, left, unknown) {          // what the server's own trial of the thing found
  if (t?.ok) return line(`✓ ${clean}${t.fixed ? ` (${t.fixed} repaired on the way)` : ""}`, "small good");
  const n = (t?.errors || []).length;
  return t?.ok === false ? line(left(n, n === 1 ? "" : "s"), "small hm") : line(unknown, "small");
}

function builtApp(r) {
  return [r.note && line(r.note), r.test && tested(r.test, "tried in a hidden browser: no errors", (n, s) => `✗ ${n} error${s} left after a repair`, "not tried out"),
    r.shot && picture(r.shot), r.url && button("Open it", () => openPage(r.url))].filter(Boolean);
}

function finishedFilm(r) {
  const about = [r.title, r.duration && `${Math.round(r.duration)} s`, r.narrated && "with a voice"].filter(Boolean).join(" · ");
  return [about && line(about), tested(r.test, "checked and rendered", (n, s) => `rendered, with ${n} remark${s} from the checker`, "rendered"), r.poster && picture(r.poster),
    line("It is in your notes.", "small"), r.id !== undefined || r.url ? button("Play it", () => playFilm({ id: r.id || String(r.url).split("/").pop() })) : null,
    r.download && button("Download", () => window.__kgDownload?.(r.download, r.file))].filter(Boolean);
}

/* ---------------------------------------------------------------- the crew: three lights among the notes while the fleet works */
const CREW = ["SCOUT", "FORGE", "SAGE"], CENTRE = new THREE.Vector3();
const slowing = (p) => 1 - (1 - Math.min(1, p)) ** 3;

class Crew {
  static flying = new Set();
  static launch() {
    try {
      const scene = window.__os.Graph.scene(), crew = new Crew(scene);
      Crew.flying.add(crew);
      if (Crew.flying.size === 1) requestAnimationFrame(Crew.frame);
      return crew;
    } catch { return null; }                        // no galaxy, no lights: the card says it all
  }
  static frame(now) {
    for (const crew of Crew.flying) { try { crew.move(now); } catch { crew.vanish(); } }
    if (Crew.flying.size) requestAnimationFrame(Crew.frame);
  }

  constructor(scene) {
    this.scene = scene; this.group = new THREE.Group();
    const reach = Math.max(0, ...window.__os.data.nodes.filter((n) => Number.isFinite(n.x)).map((n) => Math.max(Math.abs(n.x), Math.abs(n.y), Math.abs(n.z))));
    this.size = reach > 40 ? Math.min(reach, 420) : 240;                     // as wide as the galaxy, within reason
    this.lights = Object.fromEntries(CREW.map((name, i) => [name, this.light(name, i)]));
    scene.add(this.group);
  }
  light(name, i) {
    const body = new THREE.Group(), color = COLOURS[name];
    const glow = (radius, opacity) => {
      const material = new THREE.MeshBasicMaterial({ color, opacity, transparent: true, depthWrite: false, blending: THREE.AdditiveBlending });
      body.add(new THREE.Mesh(new THREE.SphereGeometry(radius, 18, 18), material));
      return { material, opacity };
    };
    const parts = [glow(6, 0.92), glow(10, 0.18)], text = new SpriteText(name, 7, color);
    text.position.y = 15; text.material.depthWrite = false;
    body.add(text); parts.push({ material: text.material, opacity: 1 });
    this.group.add(body);
    const light = { body, parts, turn: i * 2.1 };
    this.leg(light, "wander", this.somewhere(), 1100);
    return light;
  }
  // One leg of a flight: from where the light is to a point, in so many ms. What it does there and after that is in move().
  leg(light, doing, to, ms) { Object.assign(light, { doing, from: light.body.position.clone(), to, ms, began: performance.now() }); }
  somewhere() { return new THREE.Vector3().randomDirection().multiplyScalar(this.size * (0.35 + 0.55 * Math.random())); }
  aNote() {                                         // a note with some links, but not one of the hubs
    const some = window.__os.data.nodes.filter((n) => Number.isFinite(n.x) && n.dg >= 3 && n.dg <= 40), n = some[Math.floor(Math.random() * some.length)];
    return n && new THREE.Vector3(n.x, n.y, n.z);
  }
  hear(e) {                                         // the card's news moves them: at work on something, or finished
    const light = this.lights[e.agent];
    if (!light || light.doing === "home" || light.doing === "fade") return;
    if (["done", "error"].includes(e.kind)) return this.leg(light, "home", CENTRE, 1200);
    const note = ["tool", "read", "write"].includes(e.kind) && this.aNote();
    if (note) this.leg(light, "visit", note, 900);
  }
  move(now) {
    let left = 0;
    for (const light of Object.values(this.lights)) {
      const { body, doing, turn } = light, p = Math.min(1, Math.max(0, (now - light.began) / light.ms));
      if (doing === "gone") continue;
      left++;
      if (doing === "circle") {
        const a = now / 260 + turn;
        body.position.set(light.to.x + 16 * Math.cos(a), light.to.y + 8 * Math.sin(1.3 * a), light.to.z + 16 * Math.sin(a));
      } else if (doing === "fade") {                // a last flash, then nothing
        body.scale.setScalar(1 + 1.6 * Math.sin(p * Math.PI));
        for (const { material, opacity } of light.parts) material.opacity = opacity * (1 - p);
      } else {
        body.position.lerpVectors(light.from, light.to, slowing(p));
        if (doing === "wander") for (const [axis, beat] of [["x", 900], ["y", 1300], ["z", 1100]]) body.position[axis] += 4 * Math.sin(now / beat + turn);
      }
      if (p < 1) continue;
      if (doing === "visit") this.leg(light, "circle", light.to, 2000);
      else if (doing === "home") this.leg(light, "fade", CENTRE, 1200);
      else if (doing === "fade") { light.doing = "gone"; body.visible = false; }
      else this.leg(light, "wander", this.somewhere(), 4500);
    }
    if (!left) this.vanish();
  }
  home() {
    for (const light of Object.values(this.lights)) if (light.doing !== "fade" && light.doing !== "gone") this.leg(light, "home", CENTRE, 1200);
  }
  vanish() {
    if (!Crew.flying.delete(this)) return;
    this.scene.remove(this.group);
    this.group.traverse((o) => { o.geometry?.dispose?.(); o.material?.dispose?.(); });
  }
}

/* ---------------------------------------------------------------- start, once the page and the galaxy are there */
window.__missionAdopt = adopt;
const waiting = setInterval(() => {
  if (!window.__jarvis || !window.__os?.Graph) return;
  clearInterval(waiting);
  document.head.append(el("style", { textContent: LOOK }));
  dock = el("div", { id: "j-missions" }); document.body.append(dock);
  const mine = (q) => understand(q) !== null;
  (window.__jarvisRoutes ||= []).push({ name: "missions", re: { test: mine, exec: () => null, [Symbol.match]: (q) => (mine(q) ? [q] : null) }, handler: act });
}, 100);
setTimeout(() => clearInterval(waiting), 60000);
