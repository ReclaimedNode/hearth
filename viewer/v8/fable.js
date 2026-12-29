// The Workshop on the desk: a stage over the whole window, on which the brain builds 3D models, small worlds, explanations, copies of a
// web page and team reports while you watch, and the conversation about them. Written for this project.
//
//   workshop-words.js    what a sentence means           stage-host.js   the sandboxed frame with the model, and the server behind it
//   workshop-shelf.js    the saved builds                holostage.js    hands: turning, picking up, power, air and sound of a model
//   workshop-picture.js  the finished picture            team.js         the board of a team job
//   server: POST /fable/world /bench /page /team /popout /see · GET /fable/latest /shelf
//
// While a build is on the stage, every sentence that is not one of the instant ones below is about that build. The server reads it with the
// whole history of the build in view and answers what it was: a change (the build is changed, never started again), a remark, a new build,
// or something else altogether, and then the sentence goes back to the desk as if the stage were not there.
import { mount } from "/v8/stage-host.js";
import { openTeam } from "/v8/team.js";
import * as said from "/v8/workshop-words.js";
import { Shelf, el, LOOK as SHELF_LOOK } from "/v8/workshop-shelf.js";
import { carry, inBackground, taken } from "/v8/tray.js";
import { Picture, LOOK as PICTURE_LOOK } from "/v8/workshop-picture.js";

let desk, graph;                                      // window.__jarvis and the galaxy, both there before start() runs
let stage = null;                                     // what is on the stage: { id, kind, stage, job, host, root, built, lobby, status, holo, picture }
let bill = null;                                      // the numbers of the newest finished build, for "how much did that cost?"
let handedBack = { q: null, until: 0 };               // a sentence that was not about the build; the desk is answering it now

const muted = new URLSearchParams(location.search).has("mute", "1");
const clock = () => performance.now(), later = (ms) => new Promise((ok) => setTimeout(ok, ms)), oneOf = (lines) => lines[Math.floor(Math.random() * lines.length)];
const quietly = (what, otherwise) => { try { return what(); } catch { return otherwise; } };
const isFlat = (kind) => kind === "page" || kind === "team";      // these fill the window like a page: no model, no orb on top
const model = () => (stage && !isFlat(stage.kind) ? stage : null);
const building = () => !!model() && !stage.lobby;     // the empty bench is a model stage without a build
const isBack = (q) => handedBack.q === q && clock() < handedBack.until;
const mayStart = (q) => !building() || isBack(q);
const post = async (path, body, ms, otherwise) => { const r = await desk.post(`/fable/${path}`, body, ms); return r && !r.error ? r : { error: r?.error || otherwise }; };

/* ---------------------------------------------------------------- the voice: one line after the other */
const voice = {
  line: Promise.resolve(), busy: 0, silentSince: 0,
  queue(speak) {
    return (this.line = this.line.then(async () => {
      this.busy++;
      try { await speak(); } catch { /* no voice is no reason to stop */ } finally { this.busy--; this.silentSince = clock(); }
    }));
  },
  aloud(text) { return this.queue(() => desk.voice(text)); },         // spoken only
  say(text) { return this.queue(() => desk.say(text)); },             // spoken, and written on the desk
};
const say = (text) => voice.say(Array.isArray(text) ? oneOf(text) : text);

/* ---------------------------------------------------------------- progress: nobody waits a minute in silence */
const LINES = {
  thinking: ["I'm drawing the plan, sir. The first parts come in a moment.", "The plan is nearly there, sir.", "Almost ready to begin, sir."],
  working: ["Still at it, sir.", "It's coming along, sir.", "A little longer, sir. I want this one right.", "Not much left, sir.", "The last details are the fiddly ones, sir."],
  changing: ["Right away, sir.", "I'll change that, sir.", "Of course, sir. One moment.", "Leave it to me, sir."],
};
const QUIET = { build: 11000, edit: 10000, picture: 13000 };          // ms without a word before the next line
const progress = {
  job: null,
  start(kind) {
    this.stop();
    this.job = { kind, spoke: clock(), waiting: [], newest: "", part: "", named: new Set(), count: 0, planned: 0 };
    this.timer = setInterval(() => this.tick(), 400);
  },
  stop(kind) { if (!kind || this.job?.kind === kind) { clearInterval(this.timer); this.job = null; } },
  tick() {
    const job = this.job;
    if (!job || !stage) return this.stop();
    if (voice.busy || clock() - Math.max(job.spoke, voice.silentSince) < QUIET[job.kind]) return;
    job.spoke = clock();
    voice.aloud(this.next(job));
    job.count++;
  },
  /** What the server sent for the wait, else the newest remark of the brain, else the part it is on (each once), else that it goes on. */
  next(job) {
    const given = job.waiting.shift() || job.newest;
    job.newest = "";
    if (given) return given;
    const from = (lines) => lines[job.count % lines.length];
    if (job.kind === "edit") return from(LINES.working);
    if (job.kind === "picture") return from(stage.picture.words.meanwhile);
    if (!job.part) return LINES.thinking[job.planned++ % LINES.thinking.length];
    if (job.named.has(job.part)) return from(LINES.working);
    job.named.add(job.part);
    return `${job.part.replace(/[\s.]+$/, "")}, sir.`;
  },
  remark(text) {
    const job = this.job;
    if (!job) return;
    if (voice.busy || clock() - voice.silentSince <= 6000) { job.newest = text; return; }
    job.spoke = clock(); job.count++;
    voice.aloud(text);
  },
};

/* ---------------------------------------------------------------- the stage */
const shelf = new Shelf((build) => openSaved(build));

function open(job) {
  close(true); taken("fable", job.id);
  const flat = isFlat(job.kind), frame = el("div.frame"), root = el("div", { id: "j-fable" }, frame, el("button.wk-light.close", { type: "button", onclick: () => close() }, "Close"));
  const here = stage = { job, id: job.id, kind: job.kind, stage: job.stage, root, built: job.status === "live", lobby: job.status === "waiting", status: "", holo: false, get open() { return stage === here; } };
  document.body.append(root);
  document.body.classList.add("fable-open"); document.body.classList.toggle("fable-flat", flat);
  here.picture = new Picture(here, {
    say: (text) => say(text), status: (text) => desk.status(text),
    working: (what) => (what ? progress.start(what) : progress.stop("picture")),
  });
  sent.orb = null;
  if (job.kind === "page") here.facts = pageFacts(root);
  here.host = job.kind === "team" ? openTeam(frame, job, { onEvent: (event, d) => { if (stage === here) TEAM[event]?.(d); } })
    : mount(frame, job, { mute: muted, card: here.lobby, midway: job.midway, onEvent: (event, d) => { if (stage === here) hear(here, event, d || {}); } });
  if (!flat) {
    quietly(() => window.__holoStage?.mount(root));                   // the switch for the hands
    const card = here.lobby && benchCard();
    if (card) root.append(card);
    root.append(shelf.button());
    if (card) shelf.strip(card);
  }
  requestAnimationFrame(() => root.classList.add("on"));
  quietly(() => graph.pauseAnimation());                              // two 3D pictures at once are one too many
  return here;
}

/** Is the hub still building or changing what is on the stage? Closing it makes a card of it then (a "Cancel" is on the card). */
const atWork = () => !!stage && stage.kind !== "team" && ["building", "editing"].includes(stage.host.last?.status);
function close(silent = false) {
  if (!stage) return false;
  const { root, host, picture, id, kind, job } = stage, on = !silent && atWork();
  progress.stop(); picture.close();
  quietly(() => window.__holoStage?.unmount()); quietly(() => host.close());
  stage = null;
  document.body.classList.remove("fable-open", "fable-flat");
  root.classList.remove("on");
  if (silent) root.remove(); else { setTimeout(() => root.remove(), 340); desk.status(""); }
  quietly(() => graph.resumeAnimation());
  if (on) goesOn([{ id, kind, title: host.last.title || job.title, brief: job.brief }]);
  return true;
}

/** A page being rebuilt says who does it, for how long, and from which picture. */
function pageFacts(root) {
  const who = el("b", {}, "Rebuilding"), time = el("span", {}, "0:00"), size = el("span", {}, "0 tokens"), image = el("img", { alt: "The picture it is made from" }), from = el("figure.source", { hidden: true }, el("figcaption", {}, "Your picture"), image);
  root.append(el("div.facts", {}, who, time, size), from);
  return ({ stats = {}, brain_label, sketch }) => {
    const s = Math.floor(stats.built ?? stats.elapsed ?? 0);
    if (brain_label) who.textContent = brain_label;
    time.textContent = `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
    if (stats.out !== undefined) size.textContent = `${stats.out < 1000 ? stats.out : `${(stats.out / 1000).toFixed(1)}K`} tokens`;
    if (sketch && from.hidden) { image.src = `data:image/jpeg;base64,${sketch}`; from.hidden = false; }
  };
}

// The model hears how loud the voice is (a build can glow with it) and is told where the orb stands, so that no label ends up behind it.
const sent = { orb: null, voice: 0 };
function tellVoice() {
  if (!model()) return;
  const level = Math.min(1, Math.max(0, window.__voiceLevel || 0)), ended = !level && sent.voice;
  if (!ended && Math.abs(level - sent.voice) < 0.015) return;
  sent.voice = level; stage.host.cmd("voice", { value: level });
}
function tellOrb() {
  const orb = model() && document.getElementById(document.body.classList.contains("jface") ? "jarvisAvatar" : "j-orb");
  if (!orb) return;
  const box = orb.getBoundingClientRect(), rect = box.width > 20 ? [box.left, box.top, box.right, box.bottom].map(Math.round) : null, key = String(rect);
  if (key !== sent.orb) { sent.orb = key; stage.host.cmd("keepout", { rect }); }
}

/* ---------------------------------------------------------------- what the stage reports */
const HANDS = new Set(["hpick", "hgrab", "hapart", "hstate", "hpower", "hwhat", "hshow", "hflow", "hsound"]);

function hear(here, event, d) {
  if (HANDS.has(event)) { quietly(() => window.__holoStage?.onStage(event, d)); return; }
  if (event === "data") news(here, d);
  // a saved build plays its history again when it opens, and nobody wants to hear all of that twice
  else if (!d.replay) EVENTS[event]?.(d, here);
}

function news(here, d) {
  if (d.render) here.picture.news(d.render);
  if (d.status) here.status = d.status;
  if (d.kind && d.kind !== "bench") here.kind = d.kind;
  if (d.stats) bill = { kind: here.job.kind, ...d.stats };
  if (progress.job && d.writing?.label) progress.job.part = d.writing.label;
  here.facts?.(d);
  if (d.status === "building") desk.status(d.brain_label ? `● ${d.brain_label} is building…` : "● building…");
  else if (d.status === "editing") desk.status("● changing it…");
}

const EVENTS = {
  ready() { sent.orb = null; },                                       // the frame was (re)loaded and knows nothing
  drop(d) { if (d.image) feed(d.image, "upload"); },
  touch(_, here) { here.picture.touched = true; },
  solid(_, here) { here.holo = false; if (here.kind === "plan") here.picture.renew(1200); },
  escape() { close(); },
  lost() { desk.status("● waiting for Hearth…"); say("I can't reach Hearth just now, sir. It goes on here by itself as soon as I can."); },
  found() { desk.status(""); say("There we are again, sir."); },
  // the server's own words arrive here too. told: this page has said it already, as the answer to a sentence
  ack(d, here) { here.picture.outdated(); if (!d.told) changing(d.text, !progress.job); },
  wait(d) { progress.job?.waiting.push(d.text); },
  note(d) { progress.remark(d.text); },
  say(d) { if (d.edit) progress.stop(); if (!d.told) say(d.text); },
  pass(d) { if (!d.told && d.q) giveBack(d.q); },
  new(d) { if (!d.told) startOver(d.text || d.q, d.kind); },
  beat(d) {                                                           // one step of an explanation stays until it was read, even without a voice
    const least = 1500 + 55 * (d.text || "").length, began = clock();
    voice.queue(async () => {
      await quietly(() => desk.voice(d.text))?.catch?.(() => {});
      await later(Math.max(0, began + least - clock()));
      stage?.host.beatDone?.();
    });
  },
  built(d, here) {
    progress.stop("build"); desk.status("");
    here.built = true;
    if (here.kind === "page") { say(d.message || `The page is ready, sir, after ${Math.round(d.stats?.built || 0)} seconds. It works: scroll it.`); return; }
    shelf.load(true).then(() => later(6000)).then(() => smallPicture(here));
  },
  edited(_, here) { progress.stop(); desk.status(""); if (here.picture.begun) here.picture.renew(1500); },
  failed(d) { progress.stop(); desk.status(""); say(d.message || "That didn't work, sir."); },
};

const TEAM = {
  planning() { desk.status("● reading the job and choosing the team…"); },
  briefed(d) { const n = d.workers?.length || 0; desk.status("● the team is working…"); voice.aloud(n === 1 ? "One specialist is on it, sir." : `${n} specialists are on it, sir.`); },
  deciding() { desk.status("● weighing the reports…"); },
  verdict(d) {
    desk.status(""); stage.built = true;
    bill = { kind: "team", built: d.built || d.elapsed, cost: d.receipt?.total || 0, workers: d.workers?.length || 0 };
    say(d.spoken || "The team has reported, sir. It is all on the screen.");
  },
  failed(d) { desk.status(""); say(d.message || "The team found nothing, sir."); },
};

/* ---------------------------------------------------------------- pictures: a file, the shared screen, the camera */
const LONGEST = 3200;                                 // px, the long side of a picture sent to the bench
async function fromFile(file) {
  if (!file?.type?.startsWith("image/")) return null;
  try {
    const picture = await createImageBitmap(file), scale = Math.min(1, LONGEST / Math.max(picture.width, picture.height));
    const canvas = Object.assign(document.createElement("canvas"), { width: Math.round(picture.width * scale), height: Math.round(picture.height * scale) }), g = canvas.getContext("2d");
    g.fillStyle = "#fff"; g.fillRect(0, 0, canvas.width, canvas.height);            // a see-through logo would turn black as a JPEG
    g.drawImage(picture, 0, 0, canvas.width, canvas.height);
    return canvas.toDataURL("image/jpeg", 0.9).split(",")[1];
  } catch (e) { console.warn("[workshop] that picture cannot be read", e); return null; }
}
const feedFile = async (file) => { const image = await fromFile(file); if (image) feed(image, "upload"); };
const sharing = () => !!quietly(() => desk.screenLive?.(), false);
const screenshot = async (sharp) => { try { return (await ((sharp && desk.grabScreenHi) || desk.grabScreen)?.()) || null; } catch { return null; } };
async function cameraShot() {
  const eyes = window.__eyesG;
  let image = (await eyes?.grabFrame()) || null;
  if (image || !eyes || !(await eyes.enable(true))) return image;
  for (let n = 0; !image && n < 8; n++) { await later(280); image = await eyes.grabFrame(); }     // a camera needs a moment to wake up
  return image;
}

/* ---------------------------------------------------------------- the bench: a picture in, a model out */
function benchCard() {
  const file = el("input", { type: "file", accept: "image/*", hidden: true });
  file.onchange = () => { feedFile(file.files[0]); file.value = ""; };
  return el("div", { id: "wk-bench" }, el("h2", {}, "The workshop"), el("p", {}, "Give me a picture of a floor plan, a product, a sketch or a logo, and I'll build it in 3D. You can take the model apart afterwards."),
    el("div.ways", {}, el("button", { type: "button", onclick: () => file.click() }, "Choose a picture"), el("span", {}, "You can also drop it here, paste it, or share your screen and say “build this”.")), file);
}
const showCard = (on) => { stage?.root.querySelector("#wk-bench")?.classList.toggle("off", !on); };

async function openBench(quiet) {
  const job = await post("bench", {}, 15000, "The workshop doesn't answer, sir.");
  if (job.error) { await say(job.error); return null; }
  open(job);
  if (!quiet) say(sharing() ? "The workshop is open, sir. I can see your screen, so say \"build this\" whenever you like." : "The workshop is open, sir. Drop a picture here, or share your screen and say \"build this\".");
  return stage;
}

const LOOKING = { screen: "● looking at your screen…", camera: "● looking at what you hold up…", upload: "● looking at your picture…" };
async function feed(image, source, words = "") {
  if (!image) return say("I couldn't see that well enough, sir.");
  if (!stage?.lobby && !(await openBench(true))) return;
  const here = stage;
  here.lobby = false; showCard(false); desk.status(LOOKING[source]);
  const r = await here.host.feed(image, words, source);
  if (stage !== here) return;
  if (!r || r.error || r.ok === false) {                              // the card comes back, for another picture
    desk.status(""); here.lobby = true; showCard(true);
    return say(r?.error || r?.line || (r ? "I can't tell what that is, sir. A clearer picture would help." : "The workshop doesn't answer, sir."));
  }
  if (r.page) { desk.status(""); close(true); return rebuildPage(words); }                     // it is a web page and nobody asked for 3D
  if (r.reopen && r.job) { close(true); open(r.job); }                // a landscape: that needs a sky, not a bench
  else { here.kind = r.kind || here.kind; here.holo = true; }
  progress.start("build");
  return say(r.ack || "I see it, sir. I'm building it.");
}
async function feedFrom(source, q) {
  if (source === "screen") { const image = await screenshot(true); return image ? feed(image, source, q) : say("I couldn't see your screen well enough, sir."); }
  desk.status(LOOKING.camera);
  const image = await cameraShot();
  desk.status("");
  return image ? feed(image, source, q) : say("I couldn't see that well enough, sir. You can also share your screen, or drop a picture on the bench.");
}

/* ---------------------------------------------------------------- starting something */
async function build(brief, { kind = null, image, label, ack } = {}) {
  const job = await post("world", { brief, kind, ...(image && { image, sketch_label: label || "Your sketch" }) }, 20000, "The workshop doesn't answer, sir.");
  if (job.error) { await say(job.error); return null; }
  open(job); progress.start("build");
  say(ack || ["I'm building it, sir.", "Very well, sir. Watch it grow.", "I'll start right away, sir."]);
  return job;
}
const startOver = (brief, kind) => { close(true); return build(brief, { kind }); };

async function rebuildPage(q) {
  if (!sharing()) return say("I need to see it first, sir. Share your screen and ask me again.");
  const image = await screenshot(false);
  if (!image) return say("I couldn't see your screen well enough, sir.");
  const job = await post("page", { image, hint: q }, 20000, "The workshop doesn't answer, sir.");
  if (job.error) return say(job.error);
  open(job);
  return say(["I'm rebuilding it, sir. It appears as I write it.", "I've seen it, sir. The copy is on its way."]);
}

/** Builds that were being made when this page was loaded anew: a card in the corner for each, which says when it is ready. */
function goesOn(doing) {
  for (const d of doing || []) if (stage?.id !== d.id) carry({ kind: "fable", seg: d.kind === "page" ? "page" : "world", name: d.kind === "page" ? "page" : "build", id: d.id, title: d.title || d.brief, open: async () => {
    const now = await fetch(`/fable/${d.kind === "page" ? "page" : "world"}/${d.id}`, { cache: "no-store" }).then((r) => r.json()).catch(() => ({})), midway = now.status !== "live";
    open({ ...d, status: midway ? "building" : "live", midway });
    if (midway) progress.start("build");
  } });
}
async function openSaved(build) {
  shelf.hide();
  const { id, kind, stage: place, title } = build, here = open({ id, kind, stage: place, title, status: "live" });
  later(9000).then(() => smallPicture(here));
  await say([`Here is the ${shelf.spoken(build)}, sir.`, `The ${shelf.spoken(build)}, sir.`]);
}
/** A build that stands finished for a moment gets its small picture for the shelf: of the model, not of the hologram or of a photograph. */
function smallPicture(here) { if (stage === here && !here.holo && !here.picture.on) shelf.picture(here.id, here.host).catch(() => {}); }

/* ---------------------------------------------------------------- the conversation about what is on the stage */
function giveBack(q) { handedBack = { q, until: clock() + 9000 }; desk.status(""); quietly(() => desk.ask(q)); }
function changing(text, fresh = true) { if (fresh) progress.start("edit"); desk.status("● changing it…"); say(text || LINES.changing); }

async function talk(q) {
  const here = model();
  if (!here) return;
  desk.status("● one moment…");
  const r = await here.host.say(q);
  if (stage !== here) return;
  if (!r || r.error) { desk.status(""); return say(r?.error || "I didn't get that, sir. Once more, please?"); }
  switch (r.intent) {
    case "pass": return giveBack(q);
    case "new": desk.status(""); return startOver(r.brief || q, r.kind || null);
    case "chat":                                      // without words of its own the answer is still being written, and comes with the news
      if (!r.queued) desk.status("");
      return r.ack ? say(r.ack) : undefined;
    default: here.picture.outdated(); return changing(r.ack);
  }
}

/* ---------------------------------------------------------------- what can be said */
const hands = () => window.__holoStage, can = (what) => !!stage && !!quietly(() => hands()[what](), false);
const inStudio = () => stage?.stage === "studio", underSky = () => stage?.stage === "world", tell = (cmd, how) => stage.host.cmd(cmd, how);
const when = (now, means) => (q) => (now(q) ? means(q) : null);

const POWERED = { engine: { start: ["It's catching, sir.", "The engine is running, sir."], stop: ["The engine is off, sir.", "It's winding down, sir."] },
  other: { start: ["It's starting up, sir.", "Power is on, sir."], stop: ["Power is off, sir.", "It's shutting down, sir."] }, full: ["All the power there is, sir."], half: ["Half power, sir."], idle: ["At idle, sir."] };
async function setPower({ what, level }) {
  const h = hands(), before = h.powerLevel(), now = h.power(level(before)), sort = /thrust/i.test(h.powerLabel?.() || "") ? "engine" : "other";
  if (Math.abs(now - before) < 0.005) return say(now < 0.02 ? "It isn't running, sir." : "It's there already, sir.");
  return say(POWERED[sort][what] || POWERED[what] || h.powerLine(now));
}
async function nameThePart(q) {
  const part = await hands().what(), name = String(part?.label || "").split(/\s*[·|(]/)[0].trim();
  if (name && part.about) return say(`That is the ${name.toLowerCase()}, sir. ${part.about}`);
  return talk(name ? `The user points at the part labelled "${name.replace(/["\\\s]+/g, " ").slice(0, 60)}". Tell them in two short sentences what it is and what it is for.` : q);
}
async function switchGestures(way) {
  const g = window.__holoG;
  if (way === "off") return g.isOn() ? g.disable() : say("The gestures are off already, sir.");
  if (!g.isOn()) return g.enable();
  return say(model() ? "The gestures are on, sir. Take hold of it." : "The gestures are on already, sir.");
}
function whichSaved(q) {
  const hit = said.savedBuild(q, shelf.builds);
  if (!hit || hit.build.id === stage?.id) return null;                // it is there already, so this is about the build itself
  return hit.plainly || (hit.called && (!building() || hit.open)) ? hit.build : null;
}
const money = (sum) => {
  const cents = Math.max(1, Math.round(sum * 100)), whole = Math.floor(cents / 100), rest = cents % 100, dollars = `${whole} dollar${whole === 1 ? "" : "s"}`;
  return !whole ? `${cents} cent${cents === 1 ? "" : "s"}` : rest ? `${dollars} and ${rest} cent${rest === 1 ? "" : "s"}` : dollars;
};
function theBill() {
  const { kind, built, elapsed, cost, out = 0, workers } = bill, time = `${Math.round(built || elapsed || 0)} seconds`;
  const work = kind === "team" ? `${workers} specialist${workers === 1 ? "" : "s"}` : `${(out / 1000).toFixed(1).replace(".0", "")} thousand tokens`;
  return say(cost > 0 ? `${time} and ${money(cost)}, sir, for ${work}.` : `${time} for ${work}, sir. It ran on your own machines, so it cost nothing.`);
}

const VIEW_LINES = { above: ["From above, sir.", "The bird's view, sir."], low: ["From low down, sir.", "At ground level, sir."], behind: ["The back of it, sir.", "From the other side, sir."], left: ["The left side, sir."],
  right: ["The right side, sir."], front: ["From the front, sir."], closer: ["Closer, sir.", "A nearer look, sir."], back: ["Further back, sir.", "All of it, sir."], still: ["I'll hold it there, sir."], turning: ["Round it goes, sir."] };
const TIME_LINES = { night: "It's night, sir.", midnight: "Midnight, sir.", noon: "Broad daylight, sir.", morning: "Good morning, sir.", dawn: "The sun is coming up, sir.", sunset: "The sun is going down, sir.", dusk: "Dusk, sir.",
  "golden hour": "The golden hour, sir.", afternoon: "Afternoon, sir." };
const WEATHER_LINES = { storm: "Here comes a storm, sir.", rain: "It's raining, sir.", snow: "It's snowing, sir.", fog: "The fog is coming in, sir.", clear: "The sky is clear, sir." };
const LIGHT = { night: "night", midnight: "night", sunset: "sunset", dusk: "sunset", dawn: "sunset", "golden hour": "sunset" };       // the studio knows four kinds of light; any other time is day
const LIGHT_LINES = { night: "Lights on, sir. It's night.", sunset: "Evening light, sir.", day: "Daylight, sir.", studio: "The studio lights, sir." };
const studioMood = (q) => { const time = said.timeOfDay(q); return time ? LIGHT[time] || "day" : said.studioLight(q) && "studio"; };

const BODY = "A physical body for Jarvis, the assistant that speaks to this household, designed by the assistant itself: a companion for a desk or a shelf, about 22 centimetres tall, that looks like a well made household object. "
  + "On the screen it is a round cloud of small points of light that swells when it speaks. Take that as the idea: a clear round globe with hundreds of tiny lights inside, whose brightness follows the voice (W.env.voice), resting in a base of warm wood and matt ceramic with a woven speaker cloth around it. "
  + "It is meant to be taken apart, so build what is inside as well: microphones, a speaker, a circuit board, a battery, a heat sink, the frame that holds the lights. The name Jarvis stands small on the base. What the user said: ";

// Each: the name, what the sentence means just now (nothing: not this one), and what to do about it. The first that fits takes it.
// These act on what is on the stage, at once. onModel: they show on the live model, so a finished picture in front of it steps aside.
const onModel = (act) => (meaning, q) => { stage.picture.aside(); return act(meaning, q); };
const INSTANT = [
  ["gestures", when(() => window.__holoG, said.gestures), switchGestures],
  ["what", when(() => can("pointing"), said.askedWhat), (_, q) => nameThePart(q)],
  ["power", when(() => can("powered"), said.lever), onModel(setPower)],
  ["airflow", when(() => can("hasFlow"), said.airflow), onModel((way) => { hands().flow(way === "on"); return say(way === "on" ? ["The air, sir: blue is cool, orange is warm.", "This is how the air moves, sir."] : "I've put the air away, sir."); })],
  ["psound", when(() => can("hasSound"), said.sound), (way) => { hands().sound(way === "on"); return say(way === "on" ? "You can hear it again, sir." : "It's silent, sir."); }],
  ["shelf-open", whichSaved, openSaved],
  ["shelf", said.askedShelf, async () => { const { length } = await shelf.load(true); shelf.show(); return say(length ? `${length} saved build${length === 1 ? "" : "s"}, sir.` : "Nothing is saved yet, sir."); }],
  ["close", when(() => stage, said.close), () => { const on = atWork(); close(); return say(on ? "I'll finish it in the background, sir." : "Back at the desk, sir."); }],
  ["later", when(atWork, (q) => inBackground(q)), () => { close(); return say("I'll finish it in the background, sir, and tell you when it is ready."); }],
  ["popout", when(() => stage && stage.kind !== "team", said.popOut), async () => {
    const { url } = await post("popout", { id: stage.id }, 15000), own = url && quietly(() => window.open(url, "_blank"), null);
    if (own) own.opener = null;
    return say(own ? "It has its own window now, sir." : "The window didn't open, sir. Your browser may be blocking it.");
  }],
  ["receipts", when(() => bill, said.askedCost), theBill],
  ["explode", when(inStudio, said.takeApart), onModel(() => { tell("explode", { value: 0.8 }); return say(["Here are all the parts, sir.", "It comes apart, sir."]); })],       // 0.8: at 1 the parts leave the picture
  ["assemble", when(inStudio, said.putTogether), onModel(() => { tell("explode", { value: 0 }); return say("In one piece again, sir."); })],
  // of a hologram, "render it" asks for the solid model. A sentence that names a picture is still about a picture.
  ["mini", when(() => stage?.picture.possible, (q) => { const want = said.askedPicture(q); return want && (want.named || !stage.holo) ? want : null; }), (want) => stage.picture.ask(want)],
  ["mini-off", when(() => stage?.picture.on, said.backToModel), () => { stage.picture.aside(); return say("The live model, sir."); }],
  ["mini-save", when(() => stage?.picture.possible && stage.picture.made, said.savePicture), () => stage.picture.save()],
  ["holo-off", when(inStudio, (q) => said.hologram(q) === "off"), onModel(() => { stage.holo = false; tell("holo", { value: false }); return say(["Solid, sir.", "The real materials, sir."]); })],
  ["holo", when(inStudio, (q) => said.hologram(q) === "on"), onModel(() => { stage.holo = true; tell("holo", { value: true }); return say(["As a hologram, sir.", "Drawn in light, sir."]); })],
  ["labels", when(inStudio, said.labels), onModel((way) => { tell("labels", { value: way === "on" }); return say(way === "on" ? "Everything has its name, sir." : "The names are gone, sir."); })],
  ["roof", when(() => stage?.kind === "plan", said.roof), onModel((way) => { tell("roof", { value: way === "on" }); return say(way === "on" ? "The roof is on, sir." : "The roof is off, sir. You can see the rooms."); })],
  ["view", when(model, said.view), onModel(({ name, how }) => { tell("look", how); return say(VIEW_LINES[name]); })],
  ["stl", when(model, said.printFiles), async () => {
    desk.status("● writing the print files…");
    const r = await stage.host.stl();
    desk.status("");
    if (r?.ok && r.url) window.__kgDownload?.(r.url, r.name);
    return say(r?.ok ? `I saved ${r.count} print file${r.count === 1 ? "" : "s"}, sir. You'll find ${r.count === 1 ? "it" : "them"} in ${r.spoken}.` : "The print files didn't work out, sir.");
  }],
  ["sky-time", when(underSky, said.timeOfDay), onModel((time) => { stage.host.quick("time", time); return say(TIME_LINES[time]); })],
  ["mood", when(inStudio, studioMood), onModel((mood) => { tell("mood", { value: mood }); return say(LIGHT_LINES[mood]); })],
  ["sky-weather", when(underSky, said.weather), onModel((kind) => { stage.host.quick("weather", kind); return say(WEATHER_LINES[kind]); })],
  ["3d", (q) => { const m = said.thisIn3d(q); return m && (mayStart(q) || (sharing() && m.fresh)); }, (_, q) => feedFrom(sharing() ? "screen" : "camera", q)],
];
// These begin something new. With a build on the stage they only get what the server handed back.
const inStudioWith = (ack) => (_, q) => build(q, { kind: "studio", ack });
const STARTING = [
  ["reopen", said.reopen, async () => {
    const job = await fetch("/fable/latest", { cache: "no-store" }).then((r) => r.json()).catch(() => null);
    if (!job || job.error) return say(job?.error || "I haven't built anything yet, sir.");
    open(job);
    return say("Here it is again, sir.");
  }],
  ["team", (q) => said.team(q) || said.teamCalled(q), async (_, q) => {
    const job = await post("team", { task: q }, 20000, "The team doesn't answer, sir.");
    if (job.error) return say(job.error);
    open(job);
    return say(["I'm getting the team together, sir.", "I'll put the team on it, sir."]);
  }],
  ["body", said.ownBody, (_, q) => build(BODY + q, { kind: "studio", ack: ["A body of my own, sir? With pleasure.", "I have some ideas about that, sir."] })],
  ["design", said.design, inStudioWith(["I'll sketch it out, sir.", "I'm designing it, sir."])],
  ["thing", said.machine, inStudioWith(["I'll put it on the bench, sir.", "I'm building it, sir."])],
  ["explain", said.explain, (_, q) => build(q, { kind: "explain", ack: ["I'll show you, sir.", "Easier shown than told, sir. One moment."] })],
  ["page", said.page, (_, q) => rebuildPage(q)],
  ["bench", (q) => said.workshop(q) || said.workshopNamed(q), () => openBench(false)],
  ["sketch", said.sketched, (_, q) => feedFrom(sharing() && !said.onPaper(q) ? "screen" : "camera", q)],
  ["world", said.world, (_, q) => build(q)],
  ["look", (q) => !sharing() && said.lookAt(q), async (_, q) => {      // with a shared screen, "look at this" means the screen, and that is answered elsewhere
    const image = await cameraShot();
    if (!image) return say("I couldn't see that well enough, sir. Hold it in front of the camera.");
    voice.aloud("Let me see, sir.");
    const r = await post("see", { image, question: q, source: "camera" }, 90000, "I couldn't get an answer about that, sir.");
    return say(r.answer || r.error);
  }],
].map(([name, means, act]) => [name, when(mayStart, means), act]);

const isInstant = (q) => INSTANT.some(([, means]) => quietly(() => means(q), null));
/** With a build on the stage: is this sentence for the build? */
const aboutTheBuild = (q) => building() && !isBack(q) && !isInstant(q);

/** A route as the desk knows it: a pattern to test and a handler. */
function route([name, means, act]) {
  const test = (q) => !!quietly(() => means(String(q)), null);
  return { name: `fable:${name}`, re: { test, exec: () => null, [Symbol.match]: (q) => (test(q) ? [q] : null) }, handler: async (q) => { const meaning = means(q); return meaning ? act(meaning, q) : undefined; } };
}

/* ---------------------------------------------------------------- the look */
const HIDDEN = ["kgbar", "j-missions", "j-brain", "holoChip", "eyesChip", "avatarPick", "voiceLabel", "focusChip", "reflexChip", "holoLegend"];   // of the desk, while the stage covers it
const LOOK = `
#j-fable { position: fixed; inset: 0; z-index: 58; background: #0b0d10; color: #f3f1ea; font: 14px/1.4 -apple-system, "Segoe UI", sans-serif; opacity: 0; transform: scale(.985); pointer-events: none; transition: opacity .32s, transform .32s; }
#j-fable.on { opacity: 1; transform: none; pointer-events: auto; }
#j-fable .frame { position: absolute; inset: 0; }
#j-fable .close { position: absolute; right: 22px; top: 20px; z-index: 3; box-shadow: 0 8px 24px #0006; }
#j-fable .facts { position: absolute; left: 22px; top: 20px; z-index: 3; display: flex; gap: 20px; padding: 9px 14px; border-radius: 10px; background: #12161a; box-shadow: 0 8px 28px #00000059; font-size: 13px; font-variant-numeric: tabular-nums; }
#j-fable .facts b { font-weight: 600; }
#j-fable .source { position: absolute; right: 22px; top: 74px; z-index: 3; box-sizing: border-box; width: 250px; margin: 0; padding: 10px; border-radius: 12px; background: #12161a; box-shadow: 0 12px 34px #0006; }
#j-fable .source figcaption { margin: 0 2px 8px; color: #a9b0b6; font-weight: 600; }
#j-fable .source img { display: block; width: 100%; border-radius: 7px; }
#wk-bench { position: absolute; left: 50%; bottom: 132px; z-index: 3; box-sizing: border-box; width: min(668px, 100vw - 32px); max-height: calc(100vh - 220px); overflow: auto; padding: 22px 24px 20px; transform: translateX(-50%); border-radius: 16px; background: #12161a; box-shadow: 0 18px 50px #00000080; font-size: 15px; line-height: 1.5; transition: opacity .3s, transform .3s; }
#wk-bench.off { opacity: 0; transform: translate(-50%, 10px); pointer-events: none; }
#wk-bench h2 { margin: 0 0 6px; font-size: 21px; font-weight: 650; line-height: 1.2; }
#wk-bench p { margin: 0 0 16px; color: #c9cfd4; }
#wk-bench .ways { display: flex; flex-wrap: wrap; align-items: center; gap: 14px; }
#wk-bench .ways button { padding: 12px 16px; border: 0; border-radius: 10px; background: #34d399; color: #06281c; font: 600 14.5px/1 -apple-system, "Segoe UI", sans-serif; cursor: pointer; }
#wk-bench .ways button:hover { background: #5fe3b4; }
#wk-bench .ways span { flex: 1; min-width: 220px; color: #a9b0b6; font-size: 13.5px; }
#wk-bench .saved { margin-top: 18px; padding-top: 14px; border-top: 1px solid #232a30; }
#wk-bench .saved .head { display: flex; justify-content: space-between; margin: 0 0 10px; color: #f3f1ea; font-weight: 600; }
#wk-bench .wk-link { padding: 0; border: 0; background: none; color: #8fe3c1; font: inherit; font-size: 13.5px; cursor: pointer; }
#wk-bench .builds { display: grid; grid-template-columns: repeat(4, 1fr); gap: 10px; }
#wk-bench .wk-build { font-size: 13px; line-height: 1.3; border-radius: 10px; }
#wk-bench .wk-build strong { padding: 8px 10px 9px; }
#wk-bench .wk-build small, #wk-bench .wk-bin { display: none; }
/* the orb (or the face) stays with you, on a dark disc of its own. A page or the team board fills the window, and there it waits behind. */
body.fable-open :is(#j-orb, #jarvisAvatar) { z-index: 61 !important; }
body.fable-open.fable-flat :is(#j-orb, #jarvisAvatar) { z-index: 54 !important; }
body.fable-open #j-orb::before { content: ""; position: absolute; z-index: -1; inset: -2px; border-radius: 50%; background: #05080aed; box-shadow: 0 0 0 1px color-mix(in srgb, var(--hud) 22%, transparent), 0 14px 36px #00000080; }
${HIDDEN.map((id) => `body.fable-open #${id}`).join(", ")} { visibility: hidden; }
@media (max-width: 760px) { #stage-hands { display: none !important; } #wk-bench { bottom: 90px; max-height: calc(100vh - 170px); padding: 18px; } #wk-bench .builds { grid-template-columns: 1fr 1fr; } #j-fable .source { width: 130px; } #j-fable .facts { left: 12px; gap: 12px; } }
@media (prefers-reduced-motion: reduce) { #j-fable, #wk-bench, .wk-build { transition: none; } }
`;

/* ---------------------------------------------------------------- start */
function start() {
  document.head.append(el("style", {}, LOOK + SHELF_LOOK + PICTURE_LOOK));
  (window.__jarvisRoutes ||= []).unshift(...[...INSTANT, ...STARTING, ["talk", aboutTheBuild, (_, q) => talk(q)]].map(route));
  shelf.load(true).then(() => goesOn(shelf.doing));
  setInterval(tellVoice, 60); setInterval(tellOrb, 200);

  // a picture may be dropped anywhere on the desk; pasting is for the bench and for what was built on it, since a paste elsewhere is for a text field
  const imageIn = (list) => [...(list || [])].find((f) => f.type.startsWith("image/"));
  addEventListener("dragover", (e) => { if ([...(e.dataTransfer?.items || [])].some((item) => item.kind === "file")) e.preventDefault(); });
  addEventListener("drop", (e) => { const file = imageIn(e.dataTransfer?.files); if (file) { e.preventDefault(); feedFile(file); } });
  addEventListener("paste", (e) => {
    const image = (stage?.lobby || ["plan", "bench"].includes(stage?.kind)) && imageIn(e.clipboardData?.items);
    if (image) { e.preventDefault(); feedFile(image.getAsFile()); }
  });
  addEventListener("keydown", (e) => { if (e.key === "Escape" && shelf.hide()) e.stopPropagation(); }, true);

  // for holostage.js, makers.js and the tests
  window.__fable = {
    open, close, build, talk, bench: (image, source, words) => feed(image, source, words), openBench,
    get current() { return stage; }, get work() { return progress.job; },
    shelf: { load: (now) => shelf.load(now), panel: (on) => (on ? shelf.show() : shelf.hide()), get list() { return shelf.builds; }, open: openSaved },
    speak: (text) => voice.aloud(text),                               // lines of the hands wait their turn like all others
    talking: () => voice.busy > 0,
    handling: () => { stage?.picture.aside(); },                      // a hand has hold of the model
  };
  window.__fableAdopt = (job) => { open(job); progress.start("build"); };                      // a build that was started elsewhere, by a tool
  window.__fableGate = aboutTheBuild; window.__fableTalk = talk;
}

// The desk and its galaxy come from another script, and may take a while on a slow machine.
(function wait(frames) {
  if (window.__jarvis && window.__os?.Graph) { desk = window.__jarvis; graph = window.__os.Graph; start(); } else if (frames) requestAnimationFrame(() => wait(frames - 1));
})(3600);
