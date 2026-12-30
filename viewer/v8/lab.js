// The Lab on the desk: a stage over the whole window on which a simulation runs that the brain has just written, with its controls and live numbers, and
// the conversation about it. Written for this project.
//
//   the frame   /lab/w/<id>    workshop/lab.html: sandboxed, without an origin and without a network. It talks by postMessage only, and whatever it says is
//                              shown here as text, never as HTML, and never believed: names, numbers and lengths are checked again.
//   server      POST /lab/new {q} · GET /lab/sim/<id> · POST /lab/sim/<id>/say, fix, undo, stop, delete, shot · GET /lab/shelf · GET, POST /lab/writers      (lab_link.py)
//
// While a simulation is on the stage, every sentence that is not one of the instant ones is about it. The server answers what it was: a control to move,
// a question, a change to the code, or something else altogether, and then the sentence goes back to the desk as if the stage were not there.
import { hear, phrases, savedOne, words } from "/v8/phrases.js";
import { carry, inBackground, taken } from "/v8/tray.js";
import { el } from "/v8/workshop-shelf.js";

let desk, graph, stage = null;                        // stage: { id, root, frame, v, mode, controls, values, numbers, timer ... }
let saved = [], handedBack = { q: null, until: 0 };
const alone = window.__labAlone || null;              // lab-open.html: one simulation in a window of its own
const later = (ms) => new Promise((ok) => setTimeout(ok, ms)), quietly = (what, otherwise) => { try { return what(); } catch { return otherwise; } };
const oneOf = (lines) => lines[Math.floor(Math.random() * lines.length)], say = (text) => desk.say(Array.isArray(text) ? oneOf(text) : text);
const text = (v, most) => String(v ?? "").slice(0, most);
async function ask(path, body, ms = 20000) {
  try {
    const r = await fetch(`/lab/${path}`, { cache: "no-store", signal: AbortSignal.timeout(ms), ...(body && { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }) });
    if (r.status === 502) throw new Error("away");         // a family's front door says so when the hub behind it doesn't answer: that is no answer about this
    return await r.json();
  } catch { return { error: "The Lab doesn't answer, sir.", lost: true }; }
}

/* ---------------------------------------------------------------- what can be said */
const { only, starting } = phrases({ it: "it|this|that|the simulation|everything", sim: "simulation|simulations|sim|sims" });
const NAMED = /\bsimulat(?:e|es|ing|ion|ions)\b/, HAPPENS = starting("(show me|let me see|teach me) what (happens|would happen) (if|when)", "what (happens|would happen) (if|when) ..14 show me");
// "simulate" is also said of money, of software and of games: those are not for the Lab. The sun is ours, though.
const NOT_NATURE = /\b(?:app|bill|budget|business|calendar|code|customers?|debt|email|function|game|inbox|income|interview|investments?|loan|meeting|monte carlo|mortgage|pension|portfolio|retirement|revenue|sales|savings|script|spreadsheet|stocks?|test|unit|web ?site)s?\b/;
export const wanted = (q) => { const s = hear(q); return (NAMED.test(s) || !!HAPPENS(q)) && !NOT_NATURE.test(s) && words(q).length > 1 && !shelfAsked(q) && !/\b(?:what is|what's|explain) a simulation\b|^(?:bring back|bring up|load|open|pull up|put up) /.test(s); };
const shelfAsked = only("(show|open|see|list|let me see) me? (all|the|my)? (of my|of the)? saved? <sim>", "(open|show me) the lab", "what <sim> do (i|we) have", "my? saved <sim>");
const SAY = {
  close: only("(close|dismiss|exit|hide|leave|put away) (<it>|the (lab|stage|window))?", "(take me|go)? back to (the|my)? (galaxy|brain|graph|desk)"),
  pause: only("(pause|freeze|hold|stop) <it>?", "stand still", "hold it there"),
  go: only("(resume|continue|unpause|unfreeze|play|go on|keep going|carry on) <it>?", "let it (run|go|continue)", "(run|start) it"),
  undo: only("undo (<it>|the last change)?", "(go|change it|put it|take it) back (to how it was|as it was|the way it was)?", "put <it> back", "as it was before?", "i liked it better before"),
  center: only("(center|centre) (<it>|the (picture|view))?", "(put|bring) (<it>|the picture) (back)? in the (middle|center|centre)", "reset the (view|camera)"),
};
const plain = (s) => hear(s).replace(/\bthe\b/g, " ").replace(/\s+/g, " ").trim();
/** "Set the gravity to 5", or simply the name of a button: done here at once. */
function direct(q) {
  const said = plain(q);
  if (!said) return null;
  for (const c of stage.controls) {
    const names = [c.label, c.name].map(plain).filter(Boolean);
    if (c.kind === "button" && names.some((n) => said === n || said === `press ${n}`)) return () => command("press", { name: c.name });
    if (c.kind === "toggle") for (const n of names) {
      const way = said === `${n} on` || said === `show ${n}` || said === `turn on ${n}` || said === `turn ${n} on` ? true : said === `${n} off` || said === `hide ${n}` || said === `turn off ${n}` || said === `turn ${n} off` ? false : null;
      if (way !== null) return () => set(c.name, way);
    }
    if (c.kind === "slider") for (const n of names) {
      const rest = said.replace(/^(?:set|turn|put) /, ""), number = /-?\d+(?:\.\d+)?/.exec(String(q).toLowerCase().split(n.split(" ").pop()).pop());      // hear() drops the point of 0.5
      if (number && rest.startsWith(`${n} `) && /^(?:to |at )?\d/.test(rest.slice(n.length + 1))) return () => set(c.name, Number(number[0]));
    }
  }
  return null;
}
const ASKS = /^(?:bring back|bring up|get|give me|load|open|pull up|put up|show me|show|let me see) (?:the |my |that |our )?(.+?)(?: simulation| sim)?(?: again)?$/;
const whichSaved = (q) => savedOne(saved, q, ASKS, { named: (s) => / (?:simulation|sim)(?: again)?$/.test(s) || !!stage, drop: "a an and of the last saved old", loose: true });

/* ---------------------------------------------------------------- the stage */
function open(id, title = "") {
  const again = !!stage;                              // one after the other: no moment in between in which the galaxy is there
  close(true, true); taken("lab", id);
  quietly(() => window.__film?.stop());
  quietly(() => window.__fable?.close(true)); quietly(() => window.__bench?.close(true, true));
  const head = el("h1", {}, title), line = el("p.caption", {}), numbers = el("dl.numbers", {}), hint = el("p.hint", { role: "status", hidden: true }), panel = el("div.controls", { hidden: true }), work = el("div.work", { hidden: true }), room = el("div.room", {});
  const button = (label, act, more) => el("button.wk-light", { type: "button", onclick: act, ...more }, label);
  const pause = button("Pause", () => paused(!stage.paused)), undo = button("Undo", undone, { hidden: true }), harder = button("Think harder", () => thinkHarder(), { hidden: true, title: "The brain takes its time and tries to make a better one" });
  const root = el("div", { id: "j-lab" }, room, el("header", {}, head, line, numbers, hint), panel, work,
    el("nav", {}, undo, harder, pause, alone ? null : button("Simulations", showShelf), alone ? null : button("Close", () => close())));
  stage = { id, root, room, head, line, numbers, hint, panel, work, pause, undo, harder, frame: null, v: 0, mode: "", controls: [], values: {}, shown: [], mine: {}, look: "", pictures: null, paused: false, spoken: false, changed: false, began: performance.now(), told: performance.now() };
  document.body.append(root);
  document.body.classList.add("fable-open", "lab-open");
  if (again) { root.style.transition = "none"; root.classList.add("on"); } else requestAnimationFrame(() => root.classList.add("on"));
  quietly(() => graph?.pauseAnimation());
  note(`open ${id}`); behind(true); aside(); setTimeout(() => aside(), 700);
  watch(stage);
  return stage;
}
function close(silent = false, another = false) {
  if (!stage) return false;
  const { id, root, head } = stage, on = atWork(stage) && !alone;
  clearTimeout(stage.timer); clearInterval(stage.guard);
  if (on) carry({ kind: "lab", seg: "sim", name: "simulation", id, title: head.textContent, open });      // it is finished in the background; its card has a Cancel
  stage.frame?.remove();
  stage = null;
  if (!another) { document.body.classList.remove("fable-open", "lab-open"); behind(false); }
  root.classList.remove("on");
  if (silent) root.remove(); else setTimeout(() => root.remove(), 340);
  desk.status("");
  if (!another) quietly(() => graph?.resumeAnimation());
  return true;
}

/** What the hub is still working on, as far as this page knows: closing the stage makes a card of it. */
const atWork = (s) => s.mode === "writing" || s.mode === "fixing" || !!s.draft || s.mode === "changing" && !!s.writes;

/** Ask the server how it stands until the simulation can be shown. */
async function watch(here) {
  clearTimeout(here.timer);
  const d = await ask(`sim/${here.id}`);
  if (stage !== here) return;
  (here.gone ||= outage(lostLines(say, () => desk)))(!!d.lost);
  if (d.error && !d.lost) { const was = here.mode; here.mode = ""; close(); say(was === "writing" ? "Hearth was restarted while it was writing that, sir. Ask me again, and I'll begin anew." : d.error); return; }
  if (d.hearing && !here.turn) { void resumed(here, d); return; }
  if (!d.lost) await news(here, d);
  if (stage === here && (d.lost || BUSY.has(d.status))) here.timer = setTimeout(() => watch(here), d.lost ? 1500 : 300);
}
const BUSY = new Set(["writing", "fixing"]);
async function news(here, d) {
  here.mode = d.status; here.writes = d.status === "changing" && d.lines > 1;
  if (d.title) here.head.textContent = d.title;
  here.undo.hidden = !d.undo; here.harder.hidden = !d.harder; here.draft = !!d.draft;
  progress(here, d);
  if ((d.status === "live" || d.status === "changing" && !here.v) && d.v !== here.v) { here.v = d.v; here.words = d.say; here.tries = d.try || []; here.label = d.brain_label; here.secs = d.secs; here.look = d.look || ""; mount(here); }
  if (d.status === "pass") { const q = here.q; close(); if (q) giveBack(q); }
  if (d.status === "error") { close(); say(d.message || "That didn't work, sir."); }
}

const AT_HOME = "This runs on your own computer, not in the cloud. It costs nothing and stays at home, but it takes longer.";
/** How long it has been thinking, and when it stops by itself. */
export const thinkingFor = (d) => { const s = Math.round(d.thinking || 0); return `${s < 60 ? `${s} s` : `${Math.floor(s / 60)} min ${s % 60} s`}${d.home && s > 20 ? `. Your own computer does this, and stops after ${d.minutes || 10} minutes` : ""}`; };
const DOING = { writing: "Writing the simulation", fixing: "Putting a mistake right", changing: "Changing it" };
function progress(here, d) {
  const busy = d.status in DOING;
  here.work.hidden = !busy;
  if (!busy) { here.work.replaceChildren(); return; }
  const steps = el("ol", {}, ...(d.steps || []).map((s, i) => el(i < d.step ? "li.done" : i === d.step ? "li.now" : "li", {}, text(s, 48))));
  here.work.replaceChildren(el("b", {}, `${d.thinking ? "Thinking it over" : DOING[d.status]}${d.brain_label ? ` · ${text(d.brain_label, 40)}` : ""}`), el("span", {}, d.thinking ? thinkingFor(d) : `${Math.floor(d.secs || 0)} s · ${d.lines || 0} lines`), steps, d.home ? el("p", {}, AT_HOME) : "", d.expect ? el("p.expect", {}, text(d.expect, 160)) : "", el("pre", {}, (d.tail || []).join("\n")));
  desk.status(`● ${(d.thinking ? "Thinking it over" : DOING[d.status]).toLowerCase()}…`);
  if (performance.now() - here.told > 12000 && d.status === "writing") {      // nobody waits in silence
    here.told = performance.now();
    const on = d.steps?.[d.step];
    say(on && on !== here.saidStep ? `I'm on this part now, sir: ${on.toLowerCase()}.` : ["Still writing, sir.", "Not much longer, sir."]);
    here.saidStep = on;
  }
}

/* ---------------------------------------------------------------- following the server, for as long as it works. The Bench uses these too. */
/** Hearth doesn't answer: that is said once, and again when it does. gone(true) at every try that failed, gone(false) at one that worked. */
export function outage(tell) {
  let since = 0, told = false;
  return (lost) => {
    if (!lost) { if (told) tell(false); since = 0; told = false; return; }
    since ||= performance.now();
    if (!told && performance.now() - since > (window.__lostAfter || 15000)) { told = true; tell(true); }
  };
}
/** A sentence is with the server, under a name of its own (turn). -> what came of it, however long that takes, or null when the stage is gone. still(): is it there; look(d): what the server says meanwhile */
export async function settled(get, turn, r, still, look, gone) {
  let heard = !!r?.working;
  while (still() && (!r || r.working || r.lost)) {
    const d = await get();
    if (!still()) return null;
    gone(!!d.lost);
    if (d.lost) { await later(1500); continue; }
    if (d.error && !d.status) return d;
    if (d.told?.turn === turn) return d.told;
    if (d.hearing !== turn) return { error: heard ? "Hearth was restarted in the middle of that, sir. Please say it once more." : "That didn't get through, sir. Once more, please?" };
    heard = true; look(d);
    await later(500);
  }
  return still() ? r : null;
}
/** Ask for a repair, also when the line is bad just then. -> { trying } */
export async function repairing(get, send, v, still) {
  for (;;) {
    const r = await send();
    if (!still() || !r.lost) return r;
    let d;
    do { await later(1500); d = await get(); } while (still() && d.lost);
    if (!still() || d.error || d.v !== v || d.status !== "live") return { trying: true };
  }
}
export const newTurn = () => `${Date.now().toString(36)}${Math.random().toString(36).slice(2, 8)}`;
export const lostLines = (say, desk) => (lost) => { desk().status(lost ? "● waiting for Hearth…" : ""); say(lost ? "I can't reach Hearth just now, sir. It goes on here by itself as soon as I can." : "There we are again, sir."); };

/* ---------------------------------------------------------------- the frame */
/** Seconds in which this window is really drawn. Behind other windows Chrome stops drawing without calling itself hidden, and then no simulation can appear, however good it is. */
let frames = 0; (function count() { frames++; requestAnimationFrame(count); })();
export const drawing = () => { let last = frames; return () => { const n = frames - last; last = frames; return !document.hidden && n > 5; }; };
function mount(here) {
  clearInterval(here.guard);
  if (here.running) { here.old?.remove(); here.old = here.frame; } else here.frame?.remove();        // the last picture stays until the next one is there
  Object.assign(here, { controls: [], values: {}, running: false, open: false, waited: 0, paused: false });
  here.pause.textContent = "Pause"; here.panel.hidden = true; here.line.textContent = ""; here.numbers.replaceChildren();
  const frame = here.frame = el("iframe", { title: "Simulation" });
  frame.setAttribute("sandbox", "allow-scripts allow-pointer-lock");
  frame.src = `/lab/w/${here.id}?v=${here.v}`;
  here.room.append(frame);
  // a simulation that never draws a picture has a mistake that no error speaks of. A hidden tab draws nothing, and that is no mistake.
  const drawn = drawing();
  here.guard = setInterval(() => { if (drawn() && ++here.waited >= 15 && !here.running) broken(here, { message: "nothing appeared within 15 seconds: a loop in the setup may never end, or the setup takes far too long", line: 0 }); }, 1000);
}
async function broken(here, { message, line }) {
  if (stage !== here || here.failing) return;
  clearInterval(here.guard);
  if (/webgl context/i.test(message)) { say("This browser can't draw 3D just now, sir, so I can't show it."); return; }
  here.failing = true;
  console.warn("[lab]", text(message, 300), line);
  const r = await repairing(() => ask(`sim/${here.id}`), () => ask(`sim/${here.id}/fix`, { message: text(message, 600), line: Number.isInteger(line) ? line : 0 }), here.v, () => stage === here);
  if (stage !== here) return;
  here.failing = false;
  if (r.trying) { desk.status("● putting a mistake right…"); return void watch(here); }
  here.frame?.remove();
  if (here.changed && (await ask(`sim/${here.id}/undo`, {})).ok) { here.changed = false; say("That change doesn't work, sir. I've put it back as it was."); return void watch(here); }
  here.old?.remove(); here.old = null;
  desk.status("");
  say("I can't get this one to run, sir. Asking again in other words often helps.");
}

addEventListener("message", (e) => {
  const here = stage, m = e.data;
  if (!here?.frame || e.source !== here.frame.contentWindow || m?.type !== "lab-room") return;
  if (m.ev === "open") here.open = true;
  if (m.ev === "controls" && Array.isArray(m.list)) drawControls(here, m.list.slice(0, 10).map(checked).filter(Boolean));
  if (m.ev === "numbers" && Array.isArray(m.list)) {
    here.shown = m.list.slice(0, 6).map((n) => ({ label: text(n?.label, 40), value: text(n?.value, 40) }));
    here.numbers.replaceChildren(...here.shown.map((n) => el("div", {}, el("dt", {}, n.label), el("dd", {}, n.value))));
  }
  if (m.ev === "caption") here.line.textContent = text(m.text, 160);
  if (m.ev === "ready" && !here.running) ready(here);
  if (m.ev === "error") broken(here, { message: text(m.message, 600), line: m.line });
  if (m.ev === "shot" && m.tag === "look" && typeof m.image === "string") { lookAgain(here, m.image); return; }
  if (m.ev === "shot" && typeof m.image === "string" && m.image.length < 2_500_000) ask(`sim/${here.id}/shot`, { image: m.image }).then(() => loadShelf());
  if (m.ev === "note") note(text(m.what, 80));
  if (m.ev === "escape" && !alone) close();
});
function ready(here) {
  here.running = true; clearInterval(here.guard); desk.status("");
  here.frame.classList.add("on"); note("ready");
  const old = here.old; here.old = null; if (old) setTimeout(() => old.remove(), 300);
  if (!here.spoken) { here.spoken = true; if (here.words) say(here.words); }
  for (const [name, value] of Object.entries(here.mine)) if (here.controls.some((c) => c.name === name)) set(name, value);      // what the user moved stays moved
  const v = here.v, now = (ms, more) => later(ms).then(() => { if (stage === here && here.running && here.v === v) command("shot", more); });
  now(5000, { width: 640 });
  if (here.look === "wanted") { here.pictures = []; now(2000, { width: 900, tag: "look" }); now(6500, { width: 900, tag: "look" }); }
}
/** The brain sees two pictures of what it wrote and checks it once: fine, a better version, or wrong, and then it thinks. The first version goes on running until the better one is there. */
async function lookAgain(here, image) {
  if (here.look !== "wanted" || !here.pictures) return;
  here.pictures.push(image);
  if (here.pictures.length < 2) return;
  const harder = here.wish, images = here.pictures; here.pictures = null; here.wish = false; here.look = "looking";
  const r = await ask(`sim/${here.id}/look`, { images, harder, numbers: here.shown.map((n) => `${n.label}: ${n.value}`).join("; ") });
  if (stage !== here) return;
  if (!r.looking) { if (harder) say("I can't think this one over just now, sir."); return; }
  note(harder ? "thinking harder" : "a second look");
  const hint = (words) => { here.hint.textContent = words; here.hint.hidden = !words; };
  while (stage === here) {
    const d = await ask(`sim/${here.id}`);
    if (stage !== here) return;
    if (d.lost || d.look === "looking") { here.draft = !!d.draft; here.harder.hidden = true; hint(d.thinking ? `● Thinking it over, ${thinkingFor(d)}${d.found ? `. ${text(d.found, 200)}` : ""}` : "● Looking at it once more"); await later(700); continue; }
    here.draft = false; here.harder.hidden = !d.harder;
    if (!d.error && d.v !== here.v && here.mode === "live") { here.changed = true; note("the better one"); hint(!harder && d.found ? `Put right: ${text(d.found, 200)}` : "This is the better version"); if (harder) say("There, sir. This is the thought-through one."); await news(here, d); }
    else { note("no better one"); hint("I kept this version"); if (harder && here.v === d.v) say("I found nothing better, sir."); }
    setTimeout(() => { if (stage === here) hint(""); }, 6000);
    return;
  }
}
/** Asked for: two fresh pictures, and the brain takes its time. */
function thinkHarder() {
  const here = stage;
  if (!here?.running || here.harder.hidden) return say(here?.look === "looking" ? "I'm on it already, sir." : "This brain has no more to give, sir. Another one may.");
  here.harder.hidden = true; here.look = "wanted"; here.wish = true; here.pictures = [];
  command("shot", { width: 900, tag: "look" }); later(1500).then(() => { if (stage === here && here.wish) command("shot", { width: 900, tag: "look" }); });
  return say(["I'll think it through, sir. This one stays until then.", "Let me take my time over it, sir."]);
}
/** What happened lately, for finding out about a flicker afterwards: __lab.notes() */
const notes = [];
function note(what) { notes.push({ at: new Date().toLocaleTimeString("en-GB"), ms: Math.round(performance.now()), what }); if (notes.length > 300) notes.shift(); }
/** Everything of the desk that lies behind the stage is unseen while it is open, not only covered. */
export function behind(on, root = stage?.root, below = 59) {
  for (const e of document.body.children) {
    const z = Number(getComputedStyle(e).zIndex) || 0;
    e.classList.toggle("lab-behind", on && e !== root && z < below && !["SCRIPT", "STYLE"].includes(e.nodeName));
  }
}
/** The orb can be put anywhere: the buttons step aside for it. */
export function aside(root = stage?.root) {
  const nav = root?.querySelector("nav"), orb = document.getElementById("j-orb");
  if (!nav) return;
  nav.style.right = "";
  const o = orb?.getBoundingClientRect(), n = nav.getBoundingClientRect();
  if (!o?.width || o.left > n.right || o.right < n.left || o.top > n.bottom + 6 || o.bottom < n.top) return;
  if (o.left - n.width - 14 > 200) nav.style.right = `${Math.round(innerWidth - o.left + 14)}px`;
}
const command = (cmd, more) => stage?.frame?.contentWindow?.postMessage({ type: "lab-cmd", cmd, ...more }, "*");       // "*": the sandboxed frame has no origin to name

/* ---------------------------------------------------------------- the controls: the frame says which, this page draws them */
function checked(c) {
  const kind = ["slider", "toggle", "choice", "button"].includes(c?.kind) ? c.kind : null, name = text(c?.name, 40);
  if (!kind || !name) return null;
  const out = { kind, name, label: text(c.label || name, 48), value: c.value };
  if (kind === "slider") {
    const [min, max, step, value] = [c.min, c.max, c.step, c.value].map(Number);
    if (![min, max, step, value].every(Number.isFinite) || max <= min) return null;
    return { ...out, min, max, step, value, unit: text(c.unit, 24) };
  }
  if (kind === "choice") return { ...out, options: (Array.isArray(c.options) ? c.options : []).slice(0, 6).map((o) => text(o, 28)), value: text(c.value, 28) };
  return kind === "toggle" ? { ...out, value: !!c.value } : out;
}
const shownValue = (c) => { const places = Math.min(4, (String(c.step).split(".")[1] || "").length); return `${Number(c.value).toFixed(places)}${c.unit ? ` ${c.unit}` : ""}`; };
function move(name, value) { stage.mine[name] = value; set(name, value); }
function set(name, value) { command("set", { name, value }); }
function drawControls(here, list) {
  const same = list.length === here.controls.length && list.every((c, i) => c.name === here.controls[i].name && c.kind === here.controls[i].kind);
  here.controls = list; here.panel.hidden = !list.length;
  if (!same) here.panel.replaceChildren(...list.map((c, i) => {
    const now = () => here.controls[i];
    if (c.kind === "slider") return el("label.slider", {}, el("span", {}, c.label), el("output", {}), Object.assign(el("input", { type: "range", min: c.min, max: c.max, step: c.step }), { oninput(e) { move(now().name, Number(e.target.value)); } }));
    if (c.kind === "toggle") return el("label.toggle", {}, el("span", {}, c.label), el("input", { type: "checkbox", onchange: (e) => move(now().name, e.target.checked) }));
    if (c.kind === "choice") return el("div.choice", {}, el("span", {}, c.label), el("div", {}, ...c.options.map((o) => el("button", { type: "button", onclick: () => move(now().name, o) }, o))));
    return el("button.press", { type: "button", onclick: () => command("press", { name: now().name }) }, c.label);
  }));
  list.forEach((c, i) => {
    const row = here.panel.children[i];
    if (c.kind === "slider") { const input = row.querySelector("input"); if (document.activeElement !== input || !input.matches(":active")) input.value = c.value; row.querySelector("output").textContent = shownValue(c); }
    if (c.kind === "toggle") row.querySelector("input").checked = c.value;
    if (c.kind === "choice") [...row.querySelectorAll("button")].forEach((b, n) => { b.classList.toggle("on", c.options[n] === c.value); b.ariaPressed = String(c.options[n] === c.value); });
  });
}
function paused(on) { stage.paused = on; command("pause", { on }); stage.pause.textContent = on ? "Go on" : "Pause"; }
async function undone() {
  const here = stage, r = await ask(`sim/${here.id}/undo`, {});
  if (stage !== here) return;
  if (!r.ok) return void say("There is nothing to undo, sir.");
  here.changed = false; say(["As it was, sir.", "I've put it back, sir."]); watch(here);
}

/* ---------------------------------------------------------------- starting, and the conversation */
async function begin(q) {
  const d = await ask("new", { q });
  if (d.error) return say(d.error);
  const here = open(d.id, "");
  here.q = q;
  return say(["I'm writing that simulation, sir.", "One simulation coming up, sir.", "Let me work that out, sir. It takes a moment."]);
}
function giveBack(q) { handedBack = { q, until: performance.now() + 9000 }; desk.status(""); quietly(() => desk.ask(q)); }
async function talk(q) {
  const here = stage;
  if (here.mode !== "live" || !here.running) return say("One moment, sir. I'm still working on it.");
  const act = direct(q);
  if (act) { act(); return say(["Done, sir.", "There, sir."]); }
  desk.status("● one moment…");
  here.mode = "changing";
  const slow = setTimeout(() => { if (stage === here) { say("I'm changing it, sir."); peek(here); } }, 4500);
  const turn = here.turn = newTurn();
  const first = await ask(`sim/${here.id}/say`, { turn, text: q, controls: here.controls.filter((c) => c.kind !== "button").map((c) => `${c.name} = ${c.value} (${c.label}${c.kind === "slider" ? `, ${c.min} to ${c.max} ${c.unit}` : c.kind === "choice" ? `: ${c.options.join(", ")}` : ""})`).join("; "), numbers: here.shown.map((n) => `${n.label}: ${n.value}`).join("; ") }, 40000);
  const r = await settled(() => ask(`sim/${here.id}`), turn, first, () => stage === here, (d) => still(here, d), outage(lostLines(say, () => desk)));
  clearTimeout(slow);
  return r ? answered(here, q, r) : undefined;
}
/** It takes longer than a moment: that is shown. */
function still(here, d) { here.writes = d.lines > 1; if (here.writes) progress(here, d); else desk.status("● still working on it…"); }
/** This page was loaded anew while a sentence was being answered: it waits for the same answer. */
async function resumed(here, d) {
  const turn = here.turn = d.hearing;
  await news(here, d); still(here, d);
  const r = await settled(() => ask(`sim/${here.id}`), turn, { working: true }, () => stage === here, (now) => still(here, now), outage(lostLines(say, () => desk)));
  if (!r) return;
  while (stage === here && !here.running && !r.error) await later(100);      // its controls have to be there before one can be moved
  if (stage === here) answered(here, r.q, r);
}
function answered(here, q, r) {
  here.mode = "live"; here.turn = ""; here.writes = false; here.work.hidden = true; desk.status("");
  if (r.pass) return giveBack(q);
  if (r.error) return say(r.error);
  let moved = 0;
  for (const [name, value] of Object.entries(r.set || {})) {
    const c = here.controls.find((x) => [x.name, x.label].some((n) => n.toLowerCase() === name.toLowerCase()));
    if (c && c.kind !== "button") { move(c.name, value); moved++; } else if (c) { command("press", { name: c.name }); moved++; }
  }
  if (r.changed) { here.changed = true; watch(here); }
  return say(r.say || (r.changed || moved ? "There, sir." : "I couldn't do that with this one, sir."));
}
async function peek(here) { while (stage === here && here.mode === "changing") { const d = await ask(`sim/${here.id}`); if (stage === here && here.mode === "changing" && d.status === "changing" && d.lines > 1) { here.writes = true; progress(here, d); } await later(400); } }

/* ---------------------------------------------------------------- the shelf */
async function loadShelf() { const d = await ask("shelf"); for (const x of d.doing || []) if (!alone && stage?.id !== x.id) carry({ kind: "lab", seg: "sim", name: "simulation", id: x.id, title: x.title, open }); if (Array.isArray(d.simulations)) saved = d.simulations; return saved; }
export const GRADES = { good: " · good at this", limits: " · works, with limits", no: " · not recommended" };        // from its check (exam_link.py)
/** The box that says which model writes the simulations. The server knows which ones this person may use, and keeps the choice. */
async function whoWrites() {
  const d = await ask("writers");
  if (!Array.isArray(d.brains) || d.brains.length < 2) return null;
  const note = el("small", { role: "status" }), about = (w) => `${text(w.label, 40)}${w.why ? ` (${text(w.why, 20)})` : w.cloud ? " (in the cloud, costs money)" : ""}${GRADES[w.grade] || ""}`;
  const box = el("select", {}, el("option", { value: "" }, `The usual one${d.usual ? `: ${text(d.usual, 40)}` : ""}`), ...d.brains.map((w) => el("option", { value: w.name, disabled: !!w.why, title: text(w.model, 60) }, about(w))));
  box.value = d.now || "";
  const choose = async (force) => {
    const r = await ask("writers", { brain: box.value, force });
    if (r.refused) { const wish = box.value; note.replaceChildren(`${text(r.refused, 200)} `, el("button.wk-light", { type: "button", onclick: () => { box.value = wish; choose(true); } }, "Use it anyway")); } else note.textContent = r.ok ? "Saved. It writes the next one." : "That one can't be used just now.";
    if (!r.lost) box.value = r.now || "";
  };
  box.onchange = () => choose(false);
  return el("label.lab-writer", {}, el("span", {}, "Simulations are written by"), box, note);
}
function openSaved(s) { hideShelf(); open(s.id, s.title); }
let panel = null;
function hideShelf() { panel?.remove(); panel = null; }
async function showShelf() {
  hideShelf();
  await loadShelf();
  const writer = await whoWrites();
  const grid = el("div.builds"), fill = () => grid.replaceChildren(...(saved.length ? saved.map(card) : ["Nothing here yet. Say “simulate a double pendulum”."]));
  function card(s) {
    const view = el("span.view"), bin = el("button.wk-bin", { type: "button", title: `Delete “${s.title}”` }, "Delete");
    if (s.shot) view.style.backgroundImage = `url("/lab/shot/${encodeURIComponent(s.id)}")`;
    let sure = 0;                                     // the first click asks, the second one does it
    bin.onclick = async () => {
      if (!sure) { bin.textContent = "Delete for good?"; bin.classList.add("sure"); sure = setTimeout(() => { sure = 0; bin.textContent = "Delete"; bin.classList.remove("sure"); }, 4000); return; }
      clearTimeout(sure); bin.disabled = true;
      if (stage?.id === s.id) close(true);
      if ((await ask(`sim/${s.id}/delete`, {})).ok) { saved = saved.filter((x) => x.id !== s.id); fill(); } else { bin.disabled = false; bin.textContent = "That didn't work"; }
    };
    return el("div.wk-kept", {}, el("button.wk-build", { type: "button", title: s.q, onclick: () => openSaved(s) }, view, el("strong", {}, s.title), el("small", {}, `${new Date(s.at * 1000).toLocaleDateString()}${s.by ? ` · ${text(s.by, 40)}` : ""}`)), bin);
  }
  panel = el("div", { id: "wk-shelf", className: "on", role: "dialog", ariaLabel: "Saved simulations", onclick: (e) => { if (e.target === panel) hideShelf(); } },
    el("div.sheet", {}, el("header", {}, el("h2", {}, "Simulations"), el("p", {}, "Click one, or say “pull up the ... simulation”."), el("button.wk-light", { type: "button", onclick: hideShelf }, "Close")), writer, grid));
  fill();
  document.body.append(panel);
}

/** Said on the stage of the Lab and of the Bench. */
export const HARDER = only("(think|try) harder", "(think|try) harder about <it>", "think <it> (over|through)", "think <it> (over|through) again", "think (longer|more|again)", "think (longer|more|again) about <it>", "think about <it> (longer|more|again)", "take your time", "take your time (with|over) <it>", "(take|have) another (good)? think", "(take|have) another (good)? think about <it>");
/* ---------------------------------------------------------------- the look */
const LOOK = `
/* the galaxy is gone and not only covered: a graphics card that sorts its layers anew (the orb, while it talks) could let it shine through for a moment */
body.lab-open :is(#g, #holoCv) { visibility: hidden !important; }
/* these keep their place: layout.js puts the orb below the legend, and without it the orb would slide onto the buttons */
.lab-behind { opacity: 0 !important; pointer-events: none !important; transition: none !important; }
/* and nothing blurs what is behind it while a stage is open: a blurred layer that fades (the answer, some seconds after the last word) made the whole picture flicker */
body.fable-open :is(#j-answer, #j-input, .j-dock, .glass, #j-state-pill, #j-brain > span) { backdrop-filter: none !important; -webkit-backdrop-filter: none !important; }
body.fable-open #j-answer { background: #12161a; transition: none !important; }
#j-lab { position: fixed; inset: 0; z-index: 59; isolation: isolate; background: #05070a; color: #f3f1ea; font: 14px/1.45 -apple-system, "Segoe UI", sans-serif; opacity: 0; transition: opacity .32s; }
#j-lab.on { opacity: .999; }      /* not 1: so the browser puts the stage together as one picture, and no part of it can be missing for a moment */
#j-lab [hidden] { display: none !important; }
#j-lab .room, #j-lab iframe { position: absolute; inset: 0; width: 100%; height: 100%; border: 0; display: block; }
#j-lab iframe { opacity: 0; transition: opacity .25s; } #j-lab iframe.on { opacity: 1; }
#j-lab header { position: absolute; left: 22px; top: 18px; box-sizing: border-box; max-width: min(500px, 60vw); padding: 12px 18px 14px; border-radius: 14px; background: #12161ab8; pointer-events: none; }
#j-lab h1 { margin: 0; font-size: 25px; font-weight: 640; line-height: 1.2; }
.lab-writer { display: flex; flex-wrap: wrap; align-items: center; gap: 8px 12px; margin: 0 0 18px; color: #c9cfd4; font-size: 15px; }
.lab-writer select { max-width: 100%; padding: 9px 11px; border: 1px solid #333d44; border-radius: 9px; background: #0b0f12; color: #f3f1ea; font: inherit; } .lab-writer select:focus-visible { outline: 2px solid #34d399; outline-offset: 2px; } .lab-writer small { color: #7fe3bd; font-size: 14px; }
#j-lab .caption { margin: 5px 0 0; color: #c9cfd4; font-size: 15px; }
#j-lab .hint { margin: 9px 0 0; color: #7fe3bd; font-size: 14px; }
#j-lab .numbers dt { color: #a9b0b6; font-size: 12.5px; }
#j-lab .numbers { display: flex; flex-wrap: wrap; gap: 8px 26px; margin: 12px 0 0; }
#j-lab .numbers dd { margin: 0; white-space: nowrap; font-size: 18px; font-weight: 600; font-variant-numeric: tabular-nums; }
#j-lab nav { position: absolute; right: 22px; top: 20px; display: flex; gap: 8px; }
#j-lab nav button { background: #1b2127; color: #f3f1ea; } #j-lab nav button:hover { background: #2a323a; } #j-lab nav button:last-child { background: #f3f1ea; color: #111418; }
#j-lab .controls { position: absolute; left: 22px; bottom: 22px; box-sizing: border-box; width: 292px; max-height: calc(100vh - 230px); overflow: auto; display: grid; gap: 13px; padding: 16px 18px; border-radius: 14px; background: #12161ae6; box-shadow: 0 12px 34px #0008; scrollbar-width: thin; }
#j-lab .controls span { color: #dfe3e6; }
#j-lab .slider { display: grid; grid-template-columns: 1fr auto; gap: 3px 10px; }
#j-lab .slider output { text-align: right; font-weight: 600; font-variant-numeric: tabular-nums; }
#j-lab .slider input { grid-column: 1 / -1; width: 100%; height: 20px; margin: 0; accent-color: #34d399; cursor: pointer; }
#j-lab .toggle { display: flex; justify-content: space-between; align-items: center; cursor: pointer; }
#j-lab .toggle input { width: 19px; height: 19px; margin: 0; accent-color: #34d399; }
#j-lab .choice > div { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 6px; }
#j-lab .controls button { padding: 9px 12px; border: 0; border-radius: 8px; background: #2a3138; color: #f3f1ea; font: 600 13.5px/1.1 inherit; font-family: inherit; cursor: pointer; }
#j-lab .controls button:hover { background: #38424b; } #j-lab .controls button.on { background: #34d399; color: #06281c; }
#j-lab :is(button, input):focus-visible { outline: 2px solid #34d399; outline-offset: 2px; }
#j-lab .work { position: absolute; left: 50%; top: 50%; box-sizing: border-box; width: min(720px, 100vw - 40px); transform: translate(-50%, -50%); display: grid; grid-template-columns: 1fr auto; gap: 12px; padding: 20px 22px; border-radius: 16px; background: #12161af2; box-shadow: 0 18px 50px #000a; }
#j-lab .work b { font-size: 16px; font-weight: 640; } #j-lab .work > span { color: #a9b0b6; font-variant-numeric: tabular-nums; }
#j-lab .work p { grid-column: 1 / -1; margin: 0; color: #a9b0b6; font-size: 14px; }
#j-lab .work ol { grid-column: 1 / -1; display: flex; flex-wrap: wrap; gap: 7px; margin: 0; padding: 0; list-style: none; }
#j-lab .work li { padding: 6px 11px; border-radius: 99px; background: #20272e; color: #a9b0b6; font-size: 13px; } #j-lab .work li.done { color: #8fe3c1; } #j-lab .work li.now { background: #34d399; color: #06281c; font-weight: 600; }
#j-lab .work pre { grid-column: 1 / -1; height: 12lh; margin: 0; overflow: hidden; color: #8fa3b0; font: 12px/1.5 ui-monospace, Menlo, Consolas, monospace; white-space: pre; }
@media (max-width: 760px) { #j-lab header { left: 14px; top: 66px; max-width: calc(100vw - 28px); } #j-lab h1 { font-size: 20px; } #j-lab nav { left: 12px; right: 12px; top: 14px; justify-content: flex-end; }
  #j-lab .controls { left: 12px; right: 12px; bottom: 12px; width: auto; max-height: 34vh; gap: 9px; padding: 12px 14px; } }
@media (max-height: 480px) and (orientation: landscape) { #j-lab header { left: 12px; top: 10px; max-width: 38vw; padding: 8px 12px; } #j-lab h1 { font-size: 16px; } #j-lab :is(.caption, .numbers dt) { font-size: 12px; } #j-lab .numbers { gap: 3px 14px; margin-top: 6px; } #j-lab .numbers dd { font-size: 14px; }
  #j-lab header .caption { display: -webkit-box; overflow: hidden; -webkit-box-orient: vertical; -webkit-line-clamp: 2; } #j-lab nav { left: auto; right: 12px; top: 10px; } #j-lab nav button { padding: 8px 11px; }
  #j-lab .controls { left: auto; right: 12px; bottom: 10px; width: min(230px, 32vw); max-height: calc(100vh - 62px); gap: 6px; padding: 9px 12px; font-size: 12.5px; } #j-lab .work pre { height: 5lh; } }
@media (prefers-reduced-motion: reduce) { #j-lab { transition: none; } }
`;

/* ---------------------------------------------------------------- start */
const isBack = (q) => handedBack.q === q && performance.now() < handedBack.until, on = () => !!stage && !alone;
const ROUTES = [
  ["shelf-open", (q) => whichSaved(q), (s) => openSaved(s)],
  ["shelf", (q) => shelfAsked(q), async () => { await showShelf(); return say(saved.length ? `${saved.length} simulation${saved.length === 1 ? "" : "s"}, sir.` : "There are no simulations yet, sir."); }],
  ["close", (q) => on() && SAY.close(q), () => { const on = atWork(stage); close(); return say(on ? "I'll finish it in the background, sir." : "Back at the desk, sir."); }],
  ["harder", (q) => on() && HARDER(hear(q)), () => thinkHarder()],
  ["later", (q) => on() && atWork(stage) && inBackground(q), () => { close(); return say(["I'll finish it in the background, sir, and tell you when it is ready.", "It goes on in the background, sir."]); }],
  ["pause", (q) => on() && SAY.pause(q), () => { paused(true); return say("Paused, sir."); }],
  ["go", (q) => on() && SAY.go(q), () => { paused(false); return say("It goes on, sir."); }],
  ["undo", (q) => on() && SAY.undo(q), undone],
  ["center", (q) => on() && SAY.center(q), () => { command("center"); return say("In the middle again, sir."); }],
  ["new", (q) => !isBack(q) && wanted(q) && !(stage && /\b(?:the|this) simulation\b/.test(hear(q))), (_, q) => begin(q)],
  ["talk", (q) => on() && !isBack(q), (_, q) => talk(q)],
].map(([name, means, act]) => {
  const test = (q) => !!quietly(() => means(String(q)), null);
  return { name: `lab:${name}`, re: { test, exec: () => null, [Symbol.match]: (q) => (test(q) ? [q] : null) }, handler: async (q) => act(means(q), q) };
});
function start() {
  document.head.append(el("style", {}, LOOK));
  window.__lab = { notes: () => notes, open, close, begin, talk, wanted, get current() { return stage; }, get saved() { return saved; } };
  window.__labAdopt = (id) => open(id);                // one that the brain started with its tool
  if (alone) { open(alone); return; }
  loadShelf();
  for (const ev of ["resize", "pointerup"]) addEventListener(ev, () => stage && setTimeout(() => aside(), 60));
  const orb = document.getElementById("j-orb");
  if (orb) new MutationObserver(() => { if (stage) { note(`orb ${orb.className}`); behind(true); aside(); } }).observe(orb, { attributes: true, attributeFilter: ["class", "style"] });
  // ahead of the Workshop, which reads "build me a simulation of ..." as a place to build
  (function front(tries) { if (window.__fable || !tries) (window.__jarvisRoutes ||= []).unshift(...ROUTES); else setTimeout(() => front(tries - 1), 100); })(100);
  addEventListener("keydown", (e) => { if (e.key !== "Escape") return; if (panel) { hideShelf(); e.stopPropagation(); } else if (stage && close()) e.stopPropagation(); }, true);
}
(function wait(tries) {
  if (window.__jarvis && (alone || window.__os?.Graph)) { desk = window.__jarvis; graph = window.__os?.Graph; start(); } else if (tries) setTimeout(() => wait(tries - 1), 50);
})(1200);
