// The Bench on the desk: a stage over the window on which the thing lies that the brain has just designed, in pieces that really fit. Written for this project.
//
//   the engine   /v8/bench-worker.js, a worker with a time limit: script in, solids out. The script only describes shapes; it is no program and nothing of it runs in this page.
//   server       POST /bench/new {q} · GET /bench/part/<id> · POST /bench/part/<id>/say, set, fix, look, undo, stop, delete, shot · GET /bench/shelf · GET, POST /bench/writers     (bench_link.py)
//
// Pulling apart, seeing through, saving, and another number in a field ask no brain. Every other sentence while something lies here is about it, or goes back to the desk.
import * as THREE from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";
import { apart } from "/v8/bench-fit.js";
import { GRADES, HARDER, aside, behind, lostLines, newTurn, outage, repairing, settled, thinkingFor, wanted as aSimulation } from "/v8/lab.js";
import { hear, phrases, savedOne, words } from "/v8/phrases.js";
import { carry, inBackground, taken } from "/v8/tray.js";
import { el } from "/v8/workshop-shelf.js";

let desk, graph, stage = null, saved = [], usable = false, handedBack = { q: null, until: 0 };
const alone = window.__benchAlone || null;            // bench-open.html: one part in a window of its own
const later = (ms) => new Promise((ok) => setTimeout(ok, ms)), quietly = (what, otherwise) => { try { return what(); } catch { return otherwise; } };
const oneOf = (lines) => lines[Math.floor(Math.random() * lines.length)], say = (text) => desk.say(Array.isArray(text) ? oneOf(text) : text);
const text = (v, most) => String(v ?? "").slice(0, most), mm = (n) => String(Math.round(n * 10) / 10);
async function ask(path, body, ms = 20000) {
  try {
    const r = await fetch(`/bench/${path}`, { cache: "no-store", signal: AbortSignal.timeout(ms), ...(body && { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }) });
    if (r.status === 502) throw new Error("away");         // a family's front door says so when the hub behind it doesn't answer: that is no answer about this
    return await r.json();
  } catch { return { error: "The Bench doesn't answer, sir.", lost: true }; }
}

/* ---------------------------------------------------------------- the engine */
const TIME = 20000;                                   // a script that takes longer is ended
let worker = null, count = 0;
const waiting = new Map();
export function engine(message) {
  if (!worker) {
    worker = new Worker("/v8/bench-worker.js", { type: "module" });
    worker.onmessage = ({ data }) => { const w = waiting.get(data.n); if (w) { waiting.delete(data.n); clearTimeout(w.timer); w.done(data); } };
    worker.onerror = (e) => { e.preventDefault?.(); stopEngine("the modelling engine could not be loaded", true); };
  }
  const n = ++count;
  return new Promise((done) => {
    waiting.set(n, { done, timer: setTimeout(() => stopEngine("it takes longer than 20 seconds: use fewer or simpler operations"), TIME) });
    worker.postMessage({ n, ...message });
  });
}
function stopEngine(error, broken = false) {
  worker?.terminate(); worker = null;
  for (const w of waiting.values()) { clearTimeout(w.timer); w.done({ ok: false, error, broken }); }
  waiting.clear();
}

/* ---------------------------------------------------------------- what can be said */
const { only } = phrases({ it: "it|this|that|everything|the (part|parts|thing|model|design|pieces|box|assembly)", thing: "part|parts|print|prints" });
const THING = "adapter|adaptor|bin|bolt|bookend|bottle|bowl|box|bracket|case|catch|clamp|clip|coaster|comb|container|coupling|cover|crate|cube|cup holder|dial|dish|dispenser|dock|drawer|enclosure|feeder|foot|funnel|gear|grip|handle|hanger|hinge|holder|hook|housing|insert|jar|jig|joint|key ?chain|knob|latch|lid|mount|nut|organi[sz]er|peg|planter|plant pot|plug|pot|pulley|rack|ramp|riser|ring|saucer|scoop|screw|shim|soap dish|spacer|spool|spinner|stand|stencil|stopper|tag|toolbox|tray|tube|vase|washer|wedge|wheel";
const VERB = "(?:design|draft|model|make|build|create|print|3d print|generate)", ARTICLE = "(?:me |us )?(?:a|an|some|the|two|three|four|a set of|a pair of|another|my)";
const HEAD_ON = new RegExp(`^${VERB} ${ARTICLE} (?:(?!with |for |that |to |of |in |on |about |like )[^ ]+ ){0,4}?(?:${THING})(?:e?s)?(?: (?:for|with|without|that|to|which|and|so|where|in|on|at|about|around|sized|out|like|[\\d/]).*)?$`);
const HINT = /\b(?:3d print|3d printed|3d printable|printable|to print|print it|for (?:my|the|our) (?:3d )?printer|millimet(?:er|re)s?|\d+ ?mm|centimet(?:er|re)s?|\d+ ?cm)\b/, ANY_HEAD = new RegExp(`^${VERB} ${ARTICLE} `);
const NOT_SOLID = /\b(?:ad|app|automation|banner|budget|calendar|campaign|card|dashboard|database|deck|email|essay|flyer|form|funnel page|house|interface|invoice|landing page|letter|list|logo|movie|note|page|picture|photo|plan|playlist|post|poster|prompt|reel|report|routine|schedule|script|site|skill|slides?|song|spreadsheet|story|summary|video|webapp|website|widget|workflow|world)\b|\bcase (?:for|against|that|study)\b(?!.*\b(?:mm|board|raspberry|arduino|phone|print|cards|glasses|battery)\b)/;
export const wanted = (q) => {
  const s = hear(q).replace(/^(?:can|could|would|will) you (?:please )?|^i (?:need|want|would like|'d like) you to /, "").replace(/^i (?:need|want) /, "make me ");
  return words(q).length > 2 && !aSimulation(q) && !NOT_SOLID.test(s) && (HEAD_ON.test(s) || (HINT.test(s) && ANY_HEAD.test(s)));
};
const shelfAsked = only("(show|open|see|list|let me see) me? (all|the|my)? (of my|of the)? (saved|printed|designed) <thing>", "(open|show me) (the|my) (parts bench|print bench|parts shelf)", "what (parts|prints) (do (i|we) have|have (i|we|you) (designed|made))", "my? saved <thing>");
const SAY = {
  close: only("(close|dismiss|exit|hide|leave|put away) (<it>|the (bench|stage|window))?", "(take me|go)? back to (the|my)? (galaxy|brain|graph|desk)"),
  apart: only("(pull|take|break|lay) (<it>|them)? (apart|to pieces) (please)?", "(explode|disassemble|separate|unfold|open up) (<it>|them)?", "(explode|exploded) (the|a)? view", "(show|let me see) (me)? how (<it>|the pieces|they) (fits?|goes|go|come|comes|work|works) (together)?", "(show|let me see) (me)? (all)? the (pieces|parts)"),
  together: only("(put|fit|bring) (<it>|them) (all)? (back)? together (again)?", "(assemble|reassemble|close) (<it>|them) (again)?", "back together"),
  through: only("(make|turn) (<it>)? (see through|transparent|x ray|xray|glass)", "(show|let me see|let me look) (me)? (inside|the inside|through it|what's inside)", "(look|see) (inside|through) (<it>)?", "x ray (view)?", "(show|let me see) (me)? an? x ray"),
  solid: only("(make|turn) (<it>)? (solid|normal) (again)?", "x ray off", "(not|no longer) (see through|transparent)"),
  undo: only("undo (<it>|the last change)?", "(go|change it|put it|take it) back (to how it was|as it was|the way it was)?", "as it was before?", "i liked it better before"),
  center: only("(center|centre) (<it>|the (picture|view))?", "reset the (view|camera)", "(show|let me see) (me)? (the whole thing|all of it)"),
};
const saveAsked = (q) => {
  const s = hear(q);
  if (!/^(?:save|export|download|give me|send me|get me|make me|prepare|slice)\b/.test(s) || !/\b(?:print|printing|printer|3mf|stl|step|obj|glb|file|files|slicer|cad|save it|export it|download it)\b/.test(s) || words(q).length > 12) return null;
  return { format: /\bstl\b/.test(s) ? "stl" : /\b(?:step|cad|fusion|freecad|onshape|solidworks)\b/.test(s) ? "step" : /\bobj\b/.test(s) ? "obj" : /\bglb\b/.test(s) ? "glb" : "3mf" };
};
const plain = (s) => hear(s).replace(/\b(?:the|of)\b/g, " ").replace(/\s+/g, " ").trim();
/** "Set the wall to 3", "height 60": a measure by its name and a number in digits. */
function direct(q) {
  const said = plain(q).replace(/^(?:set|make|change|put) /, ""), number = /(-?\d+(?:[.,]\d+)?)\s*(?:mm|millimet(?:er|re)s?)?\s*(?:please)?[.!?]*$/i.exec(String(q));
  if (!number || /\b(?:cm|inch|inches|percent)\b/i.test(q)) return null;
  const hit = stage.measures.find((m) => [m.label, m.name].map(plain).some((n) => n && said.startsWith(`${n} `) && /^(?:to |at |is )?[\d ]+(?:mm|millimet(?:er|re)s?)?$/.test(said.slice(n.length + 1))));
  return hit ? { [hit.name]: Number(number[1].replace(",", ".")) } : null;
}
const ASKS = /^(?:bring back|bring up|get|load|open|pull up|put up|show me|show|let me see) (?:the |my |that |our )?(.+?)(?: part| design)?(?: again)?$/;
const whichSaved = (q) => savedOne(saved, q, ASKS, { named: (s) => / (?:part|design)(?: again)?$/.test(s) || !!stage, drop: "a an and of with the last saved old", loose: true });

/* ---------------------------------------------------------------- the stage */
function open(id, title = "") {
  const again = !!stage;
  close(true, true); taken("bench", id);
  quietly(() => window.__film?.stop());
  quietly(() => window.__fable?.close(true)); quietly(() => window.__lab?.close(true, true));
  const button = (label, act, more) => el("button.wk-light", { type: "button", onclick: act, ...more }, label);
  const here = stage = { id, title, v: 0, mode: "", measures: [], pieces: [], code: "", apart: false, through: false, spoken: false, changed: false, told: performance.now(),
    head: el("h1", {}, title), line: el("p.caption", {}), list: el("ul.pieces", {}), hint: el("p.hint", { role: "status", hidden: true }), work: el("div.work", { hidden: true }), fields: el("form.fields", { hidden: true, onsubmit: (e) => e.preventDefault() }), view: el("div.view", {}) };
  here.undo = button("Undo", undone, { hidden: true });
  here.harder = button("Think harder", () => thinkHarder(), { hidden: true, title: "The brain takes its time and tries to make a better one" });
  here.pull = button("Pull apart", () => pull(!stage.apart), { hidden: true });
  here.look = button("See through", () => through(!stage.through), { hidden: true });
  here.save = el("select.wk-light", { ariaLabel: "Save", hidden: true, onchange: (e) => { const f = e.target.value; e.target.value = ""; if (f) save(f); } }, el("option", { value: "" }, "Save"), ...FORMATS.map(([f, name]) => el("option", { value: f }, name)));
  here.root = el("div", { id: "j-bench" }, here.view, el("header", {}, here.head, here.line, here.list, here.hint), here.fields, here.work,
    el("nav", {}, here.undo, here.harder, here.pull, here.look, here.save, alone ? null : button("Parts", showShelf), alone ? null : button("Close", () => close())));
  document.body.append(here.root);
  document.body.classList.add("fable-open", "lab-open");
  if (again) here.root.classList.add("on"); else requestAnimationFrame(() => here.root.classList.add("on"));
  quietly(() => graph?.pauseAnimation());
  behind(true, here.root); aside(here.root); setTimeout(() => stage === here && aside(here.root), 700);
  here.scene = quietly(() => studio(here.view), null);
  if (!here.scene) { close(true); say("This browser can't draw 3D just now, sir, so I can't show it."); return null; }
  watch(here);
  return here;
}
function close(silent = false, another = false) {
  if (!stage) return false;
  const { id, root, scene, head } = stage, on = atWork(stage) && !alone;
  clearTimeout(stage.timer);
  if (on) carry({ kind: "bench", seg: "part", name: "part", id, title: head.textContent, open });      // it is finished in the background; its card has a Cancel
  stage = null;
  if (!another) { document.body.classList.remove("fable-open", "lab-open"); behind(false, null); quietly(() => graph?.resumeAnimation()); }
  root.classList.remove("on");
  const gone = () => { scene?.end(); root.remove(); };
  if (silent) gone(); else setTimeout(gone, 340);
  desk.status("");
  return true;
}

/** What the hub is still working on, as far as this page knows: closing the stage makes a card of it. */
const atWork = (s) => s.mode === "writing" || s.mode === "fixing" || !!s.draft || s.mode === "changing" && !!s.writes;
const BUSY = new Set(["writing", "fixing"]);
async function watch(here) {
  clearTimeout(here.timer);
  const d = await ask(`part/${here.id}`);
  if (stage !== here) return;
  (here.gone ||= outage(lostLines(say, () => desk)))(!!d.lost);
  if (d.error && !d.lost) { const was = here.mode; here.mode = ""; close(); say(was === "writing" ? "Hearth was restarted while it was designing that, sir. Ask me again, and I'll begin anew." : d.error); return; }
  if (d.hearing && !here.turn) { void resumed(here, d); return; }
  if (!d.lost) await news(here, d);
  if (stage === here && (d.lost || BUSY.has(d.status))) here.timer = setTimeout(() => watch(here), d.lost ? 1500 : 300);
}
async function news(here, d) {
  here.mode = d.status; here.writes = d.status === "changing" && d.lines > 1;
  if (d.title) here.head.textContent = here.title = d.title;
  here.undo.hidden = !d.undo; here.harder.hidden = !d.harder; here.draft = !!d.draft;
  progress(here, d);
  if ((d.status === "live" || d.status === "changing" && !here.v) && d.v !== here.v) { here.v = d.v; here.words = d.say; here.asks = d.look === "wanted"; if (d.look === "looking") waitFor(here); await build(here, d.code, d.measures || []); }
  if (d.status === "pass") { const q = here.q; close(); if (q) giveBack(q); }
  if (d.status === "error") { close(); say(d.message || "That didn't work, sir."); }
}
const DOING = { writing: "Designing it", fixing: "Putting a mistake right", changing: "Changing it" };
function progress(here, d) {
  const busy = d.status in DOING;
  here.work.hidden = !busy;
  if (!busy) { here.work.replaceChildren(); return; }
  here.work.replaceChildren(el("b", {}, `${d.thinking ? "Thinking it over" : DOING[d.status]}${d.brain_label ? ` · ${text(d.brain_label, 40)}` : ""}`), el("span", {}, d.thinking ? thinkingFor(d) : `${Math.floor(d.secs || 0)} s · ${d.lines || 0} lines`),
    d.home ? el("p", {}, "This runs on your own computer, not in the cloud. It costs nothing and stays at home, but it takes longer.") : "", d.expect ? el("p", {}, text(d.expect, 160)) : "", el("pre", {}, (d.tail || []).join("\n")));
  desk.status(`● ${(d.thinking ? "Thinking it over" : DOING[d.status]).toLowerCase()}…`);
  if (performance.now() - here.told > 14000 && d.status === "writing") { here.told = performance.now(); say(["Still working on it, sir.", "Not much longer, sir."]); }      // nobody waits in silence
}

/* ---------------------------------------------------------------- from the script to the thing on the table */
async function build(here, code, measures) {
  const n = here.making = (here.making || 0) + 1;
  desk.status("● making the solid…");
  const r = await engine({ cmd: "make", code });
  if (stage !== here || n !== here.making) return;
  desk.status("");
  if (r.broken) { say("The modelling engine doesn't load in this browser, sir."); here.hint.textContent = text(r.error, 200); here.hint.hidden = false; return; }
  if (!r.ok) return void await wrong(here, r.error, false);
  if (r.clash.length && !here.settled && await wrong(here, `these parts share space, so they can't be put together: ${r.where.join(". ")}`, true)) return;
  const loose = r.doubts.filter((t) => t.endsWith("loose piece")).map((t) => t.split(":")[0]);
  if (loose.length && !here.settled && await wrong(here, `there are loose bits that touch nothing in: ${loose.join(", ")}`, true)) return;
  here.code = code; here.made = r.code; here.measures = measures; here.pieces = r.pieces; here.typed = false;
  here.scene.show(r.pieces); if (here.apart) here.scene.pull(apart(r.pieces), true);
  describe(here, r); drawFields(here);
  for (const b of [here.pull, here.look, here.save]) b.hidden = false;
  here.pull.hidden = r.pieces.length < 2;
  aside(here.root);
  here.work.hidden = true;
  if (!here.spoken) { here.spoken = true; if (here.words) say(here.words); }
  if (here.asks) { here.asks = false; lookAgain(here); }
  const v = here.v;
  setTimeout(() => { if (stage === here && here.v === v && !here.apart) ask(`part/${here.id}/shot`, { image: here.scene.picture() }).then(() => loadShelf()); }, 900);
}
/** The engine refused it, or two pieces share space. -> is something being done about it (true), or is it shown as it is (false; only for a clash) */
async function wrong(here, message, shown) {
  console.warn("[bench]", text(message, 400));
  if (here.typed) {                                   // another number did that: no brain is asked, the old number comes back
    here.typed = false; await ask(`part/${here.id}/undo`, {}); if (stage !== here) return true;
    say("That size doesn't work with the rest, sir. I've put it back."); watch(here); return true;
  }
  const line = Number(/line (\d+)/.exec(message)?.[1] || 0), r = shown && (here.rounds = (here.rounds || 0) + 1) > 4 ? {} : await repairing(() => ask(`part/${here.id}`), () => ask(`part/${here.id}/fix`, { message: text(message, 1100), line: shown ? 0 : line }), here.v, () => stage === here);
  if (stage !== here) return true;
  if (r.trying) { desk.status("● putting a mistake right…"); watch(here); return true; }
  if (here.better) { here.better = false; await ask(`part/${here.id}/undo`, {}); if (stage === here) watch(here); return true; }      // the second look made it worse: the first one stays
  if (shown) { here.settled = true; return false; }
  if (here.changed && (await ask(`part/${here.id}/undo`, {})).ok) { here.changed = false; say("That change doesn't work, sir. I've put it back as it was."); watch(here); return true; }
  say("I can't get this one to hold together, sir. Asking again in other words often helps.");
  here.hint.textContent = text(message, 240); here.hint.hidden = false;
  return true;
}
/** The brain sees what became of its script, put together and taken apart, and checks it once: fine, a better one, or wrong, and then it thinks. What is there stays usable, and whatever the user does comes first. */
async function lookAgain(here, harder = false) {
  const images = here.scene.views(here.pieces.length > 1 ? apart(here.pieces) : null);
  const r = await ask(`part/${here.id}/look`, { images, harder, numbers: sizes(here) });
  if (stage !== here) return;
  if (r.looking) waitFor(here, harder); else if (harder) say("I can't think this one over just now, sir.");
}
async function waitFor(here, harder = false) {
  if (here.waiting) return;
  here.waiting = true;
  const hint = el("p.hint", { role: "status" }); here.hint.before(hint);
  while (stage === here) {
    const d = await ask(`part/${here.id}`);
    if (stage !== here) return;
    if (d.lost || d.look === "looking") { here.draft = !!d.draft; here.harder.hidden = true; hint.textContent = d.thinking ? `● Thinking it over, ${thinkingFor(d)}${d.found ? `. ${text(d.found, 200)}` : ""}` : "● Checking it once more"; await later(600); continue; }
    here.waiting = here.draft = false; here.harder.hidden = !d.harder;
    if (!d.error && d.v !== here.v && here.mode === "live") { hint.textContent = !harder && d.found ? `Put right: ${text(d.found, 200)}` : "This is the better version"; here.better = here.changed = true; here.rounds = 0; here.settled = false; if (harder) say("There, sir. This is the thought-through one."); await news(here, d); }
    else { hint.textContent = harder ? "I kept this version" : "Checked"; if (harder && d.v === here.v) say("I found nothing better, sir."); }
    setTimeout(() => hint.remove(), 6000);
    return;
  }
}
function thinkHarder() {
  const here = stage;
  if (!here?.pieces.length || here.harder.hidden) return say(here?.waiting ? "I'm on it already, sir." : "This brain has no more to give, sir. Another one may.");
  here.harder.hidden = true; lookAgain(here, true);
  return say(["I'll think it through, sir. This one stays until then.", "Let me take my time over it, sir."]);
}
const sizes = (here) => here.pieces.map((p) => `${p.name}: ${[0, 1, 2].map((a) => mm(p.max[a] - p.min[a])).join(" x ")} mm, ${Math.round(100 * p.volume / Math.max(1e-6, [0, 1, 2].reduce((n, a) => n * (p.max[a] - p.min[a]), 1)))}% of that solid`).join("; ");
const PLA = 1.24 / 1000;                              // grams in a cubic millimetre
function describe(here, r) {
  const low = [0, 1, 2].map((a) => Math.min(...r.pieces.map((p) => p.min[a]))), high = [0, 1, 2].map((a) => Math.max(...r.pieces.map((p) => p.max[a]))), grams = r.pieces.reduce((n, p) => n + p.volume, 0) * PLA;
  here.line.textContent = `${low.map((v, a) => mm(high[a] - v)).join(" × ")} mm · at most ${grams < 10 ? mm(grams) : Math.round(grams)} g of PLA`;
  here.list.replaceChildren(...r.pieces.map((p) => {
    const dot = el("i", {}), row = el("button", { type: "button", title: "Show or hide this piece", ariaPressed: "true", onclick: () => { const on = here.scene.toggle(p.name); row.ariaPressed = String(on); } }, dot, el("span", {}, p.name.replace(/_/g, " ")), el("small", {}, [0, 1, 2].map((a) => mm(p.max[a] - p.min[a])).join(" × ")));
    dot.style.background = `#${new THREE.Color(...p.color).getHexString()}`;
    return el("li", {}, row);
  }));
  const doubts = [...r.clash.map((c) => `${c.join(" and ").replace(/_/g, " ")} share space`), ...r.doubts];
  here.hint.textContent = doubts.length ? `Look at this before printing: ${doubts.join("; ")}` : ""; here.hint.hidden = !doubts.length; here.hint.classList.toggle("doubt", !!doubts.length);
}
function drawFields(here) {
  const same = here.fields.children.length === here.measures.length && here.measures.every((m, i) => here.fields.children[i].dataset.name === m.name);
  here.fields.hidden = !here.measures.length;
  if (!same) here.fields.replaceChildren(...here.measures.map((m) => {
    const step = Number.isInteger(m.value) && m.value >= 5 ? 1 : .1, box = el("input", { type: "number", step: "any", inputMode: "decimal", onchange: () => measure({ [m.name]: Number(box.value) }) });
    const by = (way) => el("button", { type: "button", ariaLabel: `${m.label} ${way > 0 ? "more" : "less"}`, onclick: () => { box.value = String(Math.round((Number(box.value) + way * step) * 100) / 100); clearTimeout(box.timer); box.timer = setTimeout(() => measure({ [m.name]: Number(box.value) }), 260); } }, way > 0 ? "+" : "−");
    const row = el("label", {}, el("span", {}, m.label), by(-1), box, by(1)); row.dataset.name = m.name; return row;
  }));
  here.measures.forEach((m, i) => { const box = here.fields.children[i].querySelector("input"); if (document.activeElement !== box) box.value = String(m.value); });
}
/** Another number: the server puts it into the script, the engine makes it anew. No brain. */
async function measure(values) {
  const here = stage, r = here.mode === "live" && Object.values(values).every(Number.isFinite) ? await ask(`part/${here.id}/set`, { values }) : {};
  if (stage !== here || !r.ok) return false;
  here.typed = true; here.better = false; await watch(here);
  return true;
}
function pull(on) { stage.apart = on; stage.pull.textContent = on ? "Put together" : "Pull apart"; stage.scene.pull(on ? apart(stage.pieces) : null); }
function through(on) { stage.through = on; stage.look.textContent = on ? "Solid" : "See through"; stage.scene.through(on); }
async function undone() {
  const here = stage, r = await ask(`part/${here.id}/undo`, {});
  if (stage !== here) return;
  if (!r.ok) return void say("There is nothing to undo, sir.");
  here.changed = here.typed = false; say(["As it was, sir.", "I've put it back, sir."]); watch(here);
}
const FORMATS = [["3mf", "3MF, for the printer"], ["stl", "STL, for the printer"], ["step", "STEP, for CAD"], ["obj", "OBJ"], ["glb", "GLB"]], PRINT = new Set(["3mf", "stl"]);
const asText = (bytes) => new Promise((ok, no) => { const r = new FileReader(); r.onload = () => ok(String(r.result).split(",")[1]); r.onerror = no; r.readAsDataURL(new Blob([bytes])); });
async function save(format) {
  const here = stage;
  if (!here.pieces.length) return say("One moment, sir. It isn't ready yet.");
  desk.status("● saving…");
  const r = await engine({ cmd: "save", code: here.code, format, flat: PRINT.has(format) });
  desk.status("");
  if (!r.ok) return say("I couldn't save it in that format, sir.");
  // an app's window can't save what only exists in the page: there the hub keeps the file and gives it an address
  const kept = alone || /; wv\)|Android.*HearthPhone\/|HearthPhone\/.*Android/.test(navigator.userAgent) ? await ask(`part/${here.id}/file`, { format, data: await asText(r.bytes) }, 120000) : {};
  const url = kept.url || URL.createObjectURL(new Blob([r.bytes])), link = el("a", { href: url, download: `${(here.title || "part").replace(/[^\p{L}\d -]+/gu, "").trim() || "part"}.${format}` });
  document.body.append(link); link.click(); link.remove(); if (!kept.url) setTimeout(() => URL.revokeObjectURL(url), 60000);
  const n = here.pieces.length;
  return say(PRINT.has(format) ? `Saved for the printer, sir${n > 1 ? `: ${n} pieces, laid flat side by side` : ""}.` : `Saved as ${format.toUpperCase()}, sir.`);
}

/* ---------------------------------------------------------------- the table with its light */
export function studio(box) {
  const renderer = new THREE.WebGLRenderer({ antialias: true, preserveDrawingBuffer: true });
  renderer.shadowMap.enabled = true; renderer.shadowMap.type = THREE.PCFSoftShadowMap; renderer.toneMapping = THREE.ACESFilmicToneMapping; renderer.toneMappingExposure = 1.05;
  box.append(renderer.domElement);
  const scene = new THREE.Scene(), camera = new THREE.PerspectiveCamera(32, 1, 1, 20000), orbit = new OrbitControls(camera, renderer.domElement), table = new THREE.Group(), still = matchMedia("(prefers-reduced-motion: reduce)").matches;
  scene.background = new THREE.Color("#15191d");
  table.rotation.x = -Math.PI / 2; scene.add(table);                                                // the pieces count z upwards, the picture y
  Object.assign(orbit, { enableDamping: true, dampingFactor: .08, autoRotate: !still, autoRotateSpeed: .7, maxPolarAngle: 1.72 });
  let rested = 0; orbit.addEventListener("start", () => { orbit.autoRotate = false; rested = Infinity; }); orbit.addEventListener("end", () => { rested = performance.now() + 9000; });
  // soft boxes all round, which the surfaces mirror
  const around = new THREE.Scene(), panel = (w, h, at, light) => { const m = new THREE.Mesh(new THREE.PlaneGeometry(w, h), new THREE.MeshBasicMaterial({ color: new THREE.Color(light, light, light), side: THREE.DoubleSide })); m.position.set(...at); m.lookAt(0, 0, 0); around.add(m); };
  around.background = new THREE.Color("#30363c"); panel(9, 6, [0, 9, 1], 5); panel(4, 8, [-9, 3, 3], 3.4); panel(3, 7, [8, 2, -5], 2.2); panel(8, 2, [2, 1.5, 9], 1.1);
  const maker = new THREE.PMREMGenerator(renderer); scene.environment = maker.fromScene(around, .03).texture; scene.environmentIntensity = .55; maker.dispose();
  const key = new THREE.DirectionalLight("#fff6ea", 2.5), rim = new THREE.DirectionalLight("#bcd7ff", .8); key.castShadow = true; key.shadow.mapSize.set(2048, 2048); key.shadow.radius = 6; key.shadow.bias = -.0004; scene.add(key, key.target, rim);
  const floor = new THREE.Mesh(new THREE.PlaneGeometry(1, 1), new THREE.ShaderMaterial({ transparent: true, depthWrite: false, uniforms: { size: { value: 1 }, seen: { value: 100 } },
    vertexShader: "uniform float size; varying vec2 p; void main() { p = position.xy * size; gl_Position = projectionMatrix * modelViewMatrix * vec4(position.xy * size, 0., 1.); }",
    fragmentShader: `uniform float seen; varying vec2 p;
      float lines(float every, float wide) { vec2 q = p / every, g = abs(fract(q - .5) - .5) / fwidth(q); return clamp(wide - min(g.x, g.y), 0., 1.); }
      void main() { float far = 1. - smoothstep(seen * .25, seen, length(p)); gl_FragColor = vec4(vec3(.62, .70, .76), far * (.13 * lines(10., 1.) + .22 * lines(50., 1.15))); }` }));      // a cutting mat: a line every centimetre, a stronger one every five
  const shade = new THREE.Mesh(new THREE.PlaneGeometry(1, 1), new THREE.ShadowMaterial({ opacity: .42, depthWrite: false })); shade.receiveShadow = true; floor.frustumCulled = false; floor.renderOrder = -2; shade.renderOrder = -1;
  floor.position.z = -.06; shade.position.z = -.03; table.add(shade, floor);
  let pieces = new Map(), radius = 60, target = null, open = false, clear = false, ended = false, first = true;
  const goal = { at: new THREE.Vector3(), far: 300 };
  const bounds = (spread) => { const b = new THREE.Box3(), v = new THREE.Vector3(); for (const m of pieces.values()) { const to = spread?.[m.name] || [0, 0, 0]; b.expandByPoint(v.set(m.userData.min[0] + to[0], m.userData.min[1] + to[1], m.userData.min[2] + to[2])); b.expandByPoint(v.set(m.userData.max[0] + to[0], m.userData.max[1] + to[1], m.userData.max[2] + to[2])); } return b; };
  /** Stand so that all of it is in the picture, whatever is pulled out where. */
  function frame(spread, now = false) {
    const b = bounds(spread), c = b.getCenter(new THREE.Vector3()), r = Math.max(4, b.getSize(new THREE.Vector3()).length() / 2), v = camera.fov * Math.PI / 360, h = Math.atan(Math.tan(v) * camera.aspect);
    goal.at.set(c.x, c.z, -c.y); goal.far = r / Math.sin(Math.min(v, h)) * 1.12; radius = r;
    camera.near = r / 60; camera.far = r * 80; camera.updateProjectionMatrix(); orbit.minDistance = r * .5; orbit.maxDistance = r * 14;
    floor.material.uniforms.size.value = r * 12; floor.material.uniforms.seen.value = r * 4.5; shade.scale.setScalar(r * 12); shade.position.x = c.x; shade.position.y = c.y;
    key.position.copy(goal.at).add(new THREE.Vector3(-1.1, 2.1, 1.2).multiplyScalar(r * 1.7)); key.target.position.copy(goal.at); rim.position.set(r * 2, r, -r * 3).add(goal.at);
    Object.assign(key.shadow.camera, { left: -r * 1.7, right: r * 1.7, top: r * 1.7, bottom: -r * 1.7, near: r * .2, far: r * 9 }); key.shadow.normalBias = r * .012; key.shadow.camera.updateProjectionMatrix();
    if (now) { orbit.target.copy(goal.at); camera.position.copy(goal.at).add(new THREE.Vector3(.78, .62, 1).normalize().multiplyScalar(goal.far)); target = null; } else target = performance.now();
  }
  function show(list) {
    for (const m of pieces.values()) { table.remove(m); m.geometry.dispose(); m.material.dispose(); m.children[0].geometry.dispose(); m.children[0].material.dispose(); }
    pieces = new Map(list.map((p) => {
      const g = new THREE.BufferGeometry(); g.setAttribute("position", new THREE.BufferAttribute(p.pos, 3)); g.setAttribute("normal", new THREE.BufferAttribute(p.nor, 3)); g.setIndex(new THREE.BufferAttribute(p.idx, 1));
      const m = new THREE.Mesh(g, new THREE.MeshPhysicalMaterial({ color: new THREE.Color(...p.color), metalness: Math.min(.85, p.metal), roughness: Math.max(.22, p.rough), side: THREE.DoubleSide })); m.name = p.name; m.castShadow = m.receiveShadow = true;
      Object.assign(m.userData, { min: p.min, max: p.max, to: new THREE.Vector3() });
      m.add(new THREE.LineSegments(new THREE.EdgesGeometry(g, 28), new THREE.LineBasicMaterial({ color: new THREE.Color(...p.color).multiplyScalar(.22), transparent: true, opacity: .55 })));
      table.add(m); return [p.name, m];
    }));
    through(clear); frame(null, first); first = false;
  }
  function pull(spread, now = false) { open = !!spread; for (const m of pieces.values()) { m.userData.to.set(...(spread?.[m.name] || [0, 0, 0])); if (now) m.position.copy(m.userData.to); } frame(spread); }
  function through(on) { clear = on; for (const m of pieces.values()) { Object.assign(m.material, { transparent: on, opacity: on ? .3 : 1, depthWrite: !on }); m.material.needsUpdate = true; m.castShadow = !on; } }
  const fit = () => { const w = box.clientWidth || 1, h = box.clientHeight || 1; renderer.setPixelRatio(Math.min(devicePixelRatio, 2)); renderer.setSize(w, h); camera.aspect = w / h; camera.updateProjectionMatrix(); if (pieces.size) frame(open ? Object.fromEntries([...pieces.values()].map((m) => [m.name, m.userData.to.toArray()])) : null); };
  const sized = new ResizeObserver(fit); sized.observe(box); fit();
  let last = performance.now();
  renderer.setAnimationLoop((now) => {
    const k = 1 - Math.exp(-Math.min(.1, (now - last) / 1000) * 5.5); last = now;
    for (const m of pieces.values()) m.position.lerp(m.userData.to, still ? 1 : k);
    if (target && now - target < 1600 && rested !== Infinity) { orbit.target.lerp(goal.at, k); const d = camera.position.clone().sub(orbit.target); d.setLength(d.length() + (goal.far - d.length()) * k); camera.position.copy(orbit.target).add(d); }
    if (rested && now > rested && !still) { orbit.autoRotate = true; rested = 0; }
    orbit.update(); renderer.render(scene, camera);
  });
  return { show, pull, through, center: () => { rested = 0; frame(open ? Object.fromEntries([...pieces.values()].map((m) => [m.name, m.userData.to.toArray()])) : null); }, toggle: (name) => { const m = pieces.get(name); m.visible = !m.visible; return m.visible; },
    where: () => Object.fromEntries([...pieces.values()].map((m) => [m.name, m.position.toArray()])), get radius() { return radius; },
    picture() { renderer.render(scene, camera); const from = renderer.domElement, c = document.createElement("canvas"), w = Math.min(from.width, from.height * 1.6); c.width = 640; c.height = 400; c.getContext("2d").drawImage(from, (from.width - w) / 2, (from.height - w / 1.6) / 2, w, w / 1.6, 0, 0, 640, 400); return c.toDataURL("image/jpeg", .85).split(",")[1]; },
    /** Two pictures for the brain, without anybody seeing it: put together from above, then taken apart, or from below. */
    views(spread) {
      const shot = (way, moved) => {
        const was = [...pieces.values()].map((m) => m.position.clone()), b = bounds(moved), c = b.getCenter(new THREE.Vector3()), r = Math.max(4, b.getSize(new THREE.Vector3()).length() / 2), eye = new THREE.PerspectiveCamera(32, 1.25, r / 60, r * 80), look = new THREE.Vector3(c.x, c.z, -c.y);
        for (const m of pieces.values()) m.position.set(...(moved?.[m.name] || [0, 0, 0]));
        eye.position.copy(look).add(new THREE.Vector3(...way).normalize().multiplyScalar(r / Math.sin(16 * Math.PI / 180) * 1.02)); eye.lookAt(look);
        const size = renderer.getSize(new THREE.Vector2()), ratio = renderer.getPixelRatio();
        renderer.setPixelRatio(1); renderer.setSize(900, 720, false); floor.visible = false; renderer.render(scene, eye);
        const c2 = document.createElement("canvas"); c2.width = 900; c2.height = 720; c2.getContext("2d").drawImage(renderer.domElement, 0, 0);
        floor.visible = true; renderer.setPixelRatio(ratio); renderer.setSize(size.x, size.y); [...pieces.values()].forEach((m, i) => m.position.copy(was[i])); renderer.render(scene, camera);
        return c2.toDataURL("image/jpeg", .88).split(",")[1];
      };
      return [shot([.9, 1, 1], null), spread ? shot([.9, .9, 1], spread) : shot([-.9, -.8, 1], null)];
    },
    end() { if (ended) return; ended = true; renderer.setAnimationLoop(null); sized.disconnect(); orbit.dispose(); renderer.dispose(); renderer.forceContextLoss(); } };
}

/* ---------------------------------------------------------------- starting, and the conversation */
async function begin(q) {
  const d = await ask("new", { q });
  if (d.error) return say(d.error);
  const here = open(d.id, "");
  if (here) here.q = q;
  return say(["I'm designing it, sir.", "On the bench in a moment, sir.", "Let me draw that up, sir."]);
}
function giveBack(q) { handedBack = { q, until: performance.now() + 9000 }; desk.status(""); quietly(() => desk.ask(q)); }
async function talk(q) {
  const here = stage;
  if (here.mode !== "live" || !here.pieces.length) return say("One moment, sir. I'm still working on it.");
  const values = direct(q);
  if (values) return (await measure(values)) ? say(["Done, sir.", "There, sir."]) : say("It has that size already, sir.");
  desk.status("● one moment…");
  here.mode = "changing";
  const slow = setTimeout(() => { if (stage === here) { say("I'm changing it, sir."); peek(here); } }, 4500);
  const turn = here.turn = newTurn();
  const first = await ask(`part/${here.id}/say`, { turn, text: q, controls: here.measures.map((m) => `${m.name} = ${m.value} (${m.label})`).join("; "), numbers: sizes(here) }, 40000);
  const r = await settled(() => ask(`part/${here.id}`), turn, first, () => stage === here, (d) => still(here, d), outage(lostLines(say, () => desk)));
  clearTimeout(slow);
  return r ? answered(here, q, r) : undefined;
}
/** It takes longer than a moment: that is shown. */
function still(here, d) { here.writes = d.lines > 1; if (here.writes) progress(here, d); else desk.status("● still working on it…"); }
/** This page was loaded anew while a sentence was being answered: it waits for the same answer. */
async function resumed(here, d) {
  const turn = here.turn = d.hearing;
  await news(here, d); still(here, d);
  const r = await settled(() => ask(`part/${here.id}`), turn, { working: true }, () => stage === here, (now) => still(here, now), outage(lostLines(say, () => desk)));
  if (r) answered(here, r.q, r);
}
function answered(here, q, r) {
  here.mode = "live"; here.turn = ""; here.writes = false; here.work.hidden = true; desk.status("");
  if (r.pass) return giveBack(q);
  if (r.error) return say(r.error);
  if (r.changed) { here.changed = true; here.rounds = 0; here.settled = here.typed = here.better = false; watch(here); }
  return say(r.say || (r.changed ? "There, sir." : "I couldn't do that with this one, sir."));
}
async function peek(here) { while (stage === here && here.mode === "changing") { const d = await ask(`part/${here.id}`); if (stage === here && here.mode === "changing" && d.status === "changing" && d.lines > 1) { here.writes = true; progress(here, d); } await later(400); } }

/* ---------------------------------------------------------------- the shelf */
async function loadShelf() { const d = await ask("shelf"); for (const x of d.doing || []) if (!alone && stage?.id !== x.id) carry({ kind: "bench", seg: "part", name: "part", id: x.id, title: x.title, open }); if (Array.isArray(d.parts)) saved = d.parts; usable = !!d.ready; return saved; }
async function whoDesigns() {
  const d = await ask("writers");
  if (!Array.isArray(d.brains) || d.brains.length < 2) return null;
  const note = el("small", { role: "status" }), about = (w) => `${text(w.label, 40)}${w.why ? ` (${text(w.why, 20)})` : w.cloud ? " (in the cloud, costs money)" : ""}${GRADES[w.grade] || ""}`;
  const box = el("select", {}, el("option", { value: "" }, `The usual one${d.usual ? `: ${text(d.usual, 40)}` : ""}`), ...d.brains.map((w) => el("option", { value: w.name, disabled: !!w.why, title: text(w.model, 60) }, about(w))));
  box.value = d.now || "";
  const choose = async (force) => {
    const r = await ask("writers", { brain: box.value, force });
    if (r.refused) { const wish = box.value; note.replaceChildren(`${text(r.refused, 200)} `, el("button.wk-light", { type: "button", onclick: () => { box.value = wish; choose(true); } }, "Use it anyway")); } else note.textContent = r.ok ? "Saved. It designs the next one." : "That one can't be used just now.";
    if (!r.lost) box.value = r.now || "";
  };
  box.onchange = () => choose(false);
  return el("label.lab-writer", {}, el("span", {}, "Parts are designed by"), box, note);
}
function openSaved(s) { hideShelf(); return open(s.id, s.title); }
let panel = null;
function hideShelf() { panel?.remove(); panel = null; }
async function showShelf() {
  hideShelf();
  await loadShelf();
  const writer = await whoDesigns(), grid = el("div.builds"), fill = () => grid.replaceChildren(...(saved.length ? saved.map(card) : ["Nothing here yet. Say “design me a box with a lid”."]));
  function card(s) {
    const view = el("span.view"), bin = el("button.wk-bin", { type: "button", title: `Delete “${s.title}”` }, "Delete");
    if (s.shot) view.style.backgroundImage = `url("/bench/shot/${encodeURIComponent(s.id)}")`;
    let sure = 0;                                     // the first click asks, the second one does it
    bin.onclick = async () => {
      if (!sure) { bin.textContent = "Delete for good?"; bin.classList.add("sure"); sure = setTimeout(() => { sure = 0; bin.textContent = "Delete"; bin.classList.remove("sure"); }, 4000); return; }
      clearTimeout(sure); bin.disabled = true;
      if (stage?.id === s.id) close(true);
      if ((await ask(`part/${s.id}/delete`, {})).ok) { saved = saved.filter((x) => x.id !== s.id); fill(); } else { bin.disabled = false; bin.textContent = "That didn't work"; }
    };
    return el("div.wk-kept", {}, el("button.wk-build", { type: "button", title: s.q, onclick: () => openSaved(s) }, view, el("strong", {}, s.title), el("small", {}, `${new Date(s.at * 1000).toLocaleDateString()}${s.by ? ` · ${text(s.by, 40)}` : ""}`)), bin);
  }
  panel = el("div", { id: "wk-shelf", className: "on", role: "dialog", ariaLabel: "Saved parts", onclick: (e) => { if (e.target === panel) hideShelf(); } },
    el("div.sheet", {}, el("header", {}, el("h2", {}, "Parts"), el("p", {}, "Click one, or say “open the ... part”."), el("button.wk-light", { type: "button", onclick: hideShelf }, "Close")), writer, grid,
      el("p.engine", {}, "The solids are made by Sculta, an open source engine under the GPL. ", el("a", { href: "/bench/engine/LICENSE", target: "_blank", rel: "noopener" }, "License"))));
  fill();
  document.body.append(panel);
}

/* ---------------------------------------------------------------- the look */
const LOOK = `
#j-bench { position: fixed; inset: 0; z-index: 59; isolation: isolate; background: #15191d; color: #f3f1ea; font: 14px/1.45 -apple-system, "Segoe UI", sans-serif; opacity: 0; transition: opacity .32s; }
#j-bench.on { opacity: .999; }
#j-bench [hidden] { display: none !important; }
#j-bench .view, #j-bench canvas { position: absolute; inset: 0; width: 100%; height: 100%; display: block; touch-action: none; cursor: grab; } #j-bench canvas:active { cursor: grabbing; }
#j-bench header { position: absolute; left: 22px; top: 18px; box-sizing: border-box; width: max-content; max-width: min(380px, 60vw); padding: 14px 18px 12px; border-radius: 14px; background: #0f1215d9; pointer-events: none; }
#j-bench header:has(h1:empty) { display: none; }
#j-bench h1 { margin: 0; font-size: 25px; font-weight: 640; line-height: 1.2; }
#j-bench .caption { margin: 5px 0 0; color: #c9cfd4; font-size: 15px; font-variant-numeric: tabular-nums; }
#j-bench .hint { margin: 9px 0 0; color: #7fe3bd; font-size: 14px; } #j-bench .hint.doubt { color: #ffcf7a; }
#j-bench .pieces { margin: 10px -8px 0; padding: 0; list-style: none; max-height: 34vh; overflow: auto; pointer-events: auto; scrollbar-width: thin; }
#j-bench .pieces button { display: grid; grid-template-columns: 12px 1fr auto; align-items: center; gap: 10px; width: 100%; padding: 6px 8px; border: 0; border-radius: 8px; background: none; color: inherit; font: inherit; font-size: 15px; text-align: left; cursor: pointer; }
#j-bench .pieces button:hover { background: #242b31; } #j-bench .pieces i { width: 12px; height: 12px; border-radius: 3px; } #j-bench .pieces small { color: #a9b0b6; font-size: 13px; font-variant-numeric: tabular-nums; } #j-bench .pieces [aria-pressed=false] { opacity: .45; text-decoration: line-through; }
#j-bench nav { position: absolute; right: 22px; top: 20px; display: flex; flex-wrap: wrap; justify-content: flex-end; gap: 8px; max-width: calc(100vw - 44px); }
#j-bench nav > * { background: #232a30; color: #f3f1ea; } #j-bench nav > *:hover { background: #323b43; } #j-bench nav > button:last-child { background: #f3f1ea; color: #111418; }
#j-bench nav select { appearance: none; box-sizing: border-box; width: 72px; padding: 10px 14px; border: 0; border-radius: 9px; font: 600 13.5px/1 -apple-system, "Segoe UI", sans-serif; cursor: pointer; background: #34d399; color: #06281c; } #j-bench nav select:hover { background: #5fe0b0; } #j-bench nav option { background: #fff; color: #111; }
#j-bench .fields { position: absolute; left: 22px; bottom: 22px; box-sizing: border-box; width: 306px; max-height: calc(100vh - 330px); overflow: auto; display: grid; gap: 8px; padding: 14px 16px; border-radius: 14px; background: #0f1215e6; scrollbar-width: thin; }
#j-bench .fields label { display: grid; grid-template-columns: 1fr 32px 62px 32px; align-items: center; gap: 4px; color: #dfe3e6; }
#j-bench .fields input { box-sizing: border-box; width: 100%; height: 32px; padding: 0 4px; border: 1px solid #39434b; border-radius: 7px; background: #0a0d0f; color: #f3f1ea; font: 600 15px/1 inherit; font-variant-numeric: tabular-nums; text-align: center; appearance: textfield; } #j-bench .fields input::-webkit-inner-spin-button { appearance: none; }
#j-bench .fields button { height: 32px; border: 0; border-radius: 7px; background: #2a323a; color: #f3f1ea; font-size: 17px; line-height: 1; cursor: pointer; } #j-bench .fields button:hover { background: #3a454e; }
#j-bench :is(button, input, select):focus-visible { outline: 2px solid #34d399; outline-offset: 2px; }
#j-bench .work { position: absolute; left: 50%; top: 50%; box-sizing: border-box; width: min(720px, 100vw - 40px); transform: translate(-50%, -50%); display: grid; grid-template-columns: 1fr auto; gap: 12px; padding: 20px 22px; border-radius: 16px; background: #0f1215f2; }
#j-bench .work b { font-size: 16px; font-weight: 640; } #j-bench .work > span { color: #a9b0b6; font-variant-numeric: tabular-nums; } #j-bench .work p { grid-column: 1 / -1; margin: 0; color: #a9b0b6; font-size: 14px; }
#j-bench .work pre { grid-column: 1 / -1; height: 12lh; margin: 0; overflow: hidden; color: #8fa3b0; font: 12px/1.5 ui-monospace, Menlo, Consolas, monospace; white-space: pre; }
#wk-shelf .engine { margin: 20px 0 0; color: #a9b0b6; font-size: 13px; } #wk-shelf .engine a { color: #7fe3bd; }
@media (max-width: 760px) { #j-bench header { left: 14px; top: 108px; max-width: calc(100vw - 28px); padding: 10px 14px; } #j-bench h1 { font-size: 20px; } #j-bench nav { left: 12px; right: 12px; top: 14px; max-width: none; } #j-bench .pieces { max-height: 16vh; }
  #j-bench .fields { left: 12px; right: 12px; bottom: 12px; width: auto; max-height: 28vh; } }
@media (max-height: 480px) and (orientation: landscape) { #j-bench header { left: 12px; top: 10px; max-width: 36vw; padding: 8px 12px; } #j-bench h1 { font-size: 16px; } #j-bench header .caption { display: -webkit-box; overflow: hidden; -webkit-box-orient: vertical; -webkit-line-clamp: 2; font-size: 12px; } #j-bench .pieces { max-height: 22vh; font-size: 12px; }
  #j-bench nav { left: auto; right: 12px; top: 10px; max-width: 58vw; gap: 6px; } #j-bench nav > * { padding: 8px 11px; } #j-bench .fields { left: auto; right: 12px; bottom: 10px; width: 262px; max-height: calc(100vh - 66px); padding: 9px 12px; gap: 5px; } #j-bench .work pre { height: 5lh; } }
@media (prefers-reduced-motion: reduce) { #j-bench { transition: none; } }
`;

/* ---------------------------------------------------------------- start */
const isBack = (q) => handedBack.q === q && performance.now() < handedBack.until, on = () => !!stage && !alone;
const ROUTES = [
  ["shelf-open", (q) => whichSaved(q), (s) => openSaved(s)],
  ["shelf", (q) => shelfAsked(q), async () => { await showShelf(); return say(saved.length ? `${saved.length} part${saved.length === 1 ? "" : "s"}, sir.` : "There are no parts yet, sir."); }],
  ["apart", (q) => on() && SAY.apart(q), () => { if (stage.pieces.length < 2) return say("It is a single piece, sir."); pull(true); return say(["There are its pieces, sir.", "In pieces, sir."]); }],
  ["together", (q) => on() && SAY.together(q), () => { pull(false); return say(["Together again, sir.", "And it fits, sir."]); }],
  ["through", (q) => on() && SAY.through(q), () => { through(true); return say("You can see inside now, sir."); }],
  ["solid", (q) => on() && SAY.solid(q), () => { through(false); return say("Solid again, sir."); }],
  ["save", (q) => on() && saveAsked(q), (s) => save(s.format)],
  ["close", (q) => on() && SAY.close(q), () => { const on = atWork(stage); close(); return say(on ? "I'll finish it in the background, sir." : "Back at the desk, sir."); }],
  ["harder", (q) => on() && HARDER(hear(q)), () => thinkHarder()],
  ["later", (q) => on() && atWork(stage) && inBackground(q), () => { close(); return say(["I'll finish it in the background, sir, and tell you when it is ready.", "It goes on in the background, sir."]); }],
  ["undo", (q) => on() && SAY.undo(q), undone],
  ["center", (q) => on() && SAY.center(q), () => { stage.scene.center(); return say("All of it, sir."); }],
  ["new", (q) => usable && !isBack(q) && wanted(q) && !(stage && /\b(?:the|this) (?:part|box|thing|model|design)\b/.test(hear(q))), (_, q) => begin(q)],
  ["talk", (q) => on() && !isBack(q) && !aSimulation(q), (_, q) => talk(q)],
].map(([name, means, act]) => {
  const test = (q) => !!quietly(() => means(String(q)), null);
  return { name: `bench:${name}`, re: { test, exec: () => null, [Symbol.match]: (q) => (test(q) ? [q] : null) }, handler: async (q) => act(means(q), q) };
});
function start() {
  document.head.append(el("style", {}, LOOK));
  window.__bench = { open, close, begin, talk, wanted, pull, through, save, engine, get current() { return stage; }, get saved() { return saved; }, get usable() { return usable; } };
  window.__benchAdopt = (id) => open(id);             // one that the brain started with its tool
  if (alone) { open(alone); return; }
  loadShelf();
  for (const ev of ["resize", "pointerup"]) addEventListener(ev, () => stage && setTimeout(() => stage && aside(stage.root), 60));
  const orb = document.getElementById("j-orb");
  if (orb) new MutationObserver(() => { if (stage) { behind(true, stage.root); aside(stage.root); } }).observe(orb, { attributes: true, attributeFilter: ["class", "style"] });
  // ahead of the Lab and the Workshop, which reads "design me a ..." as something to look at
  (function front(tries) { if (window.__fable && window.__lab && window.__jarvisRoutes?.some((r) => r.name === "lab:new") || !tries) (window.__jarvisRoutes ||= []).unshift(...ROUTES); else setTimeout(() => front(tries - 1), 100); })(100);
  addEventListener("keydown", (e) => { if (e.key !== "Escape") return; if (panel) { hideShelf(); e.stopPropagation(); } else if (stage && close()) e.stopPropagation(); }, true);
}
(function wait(tries) {
  if (window.__jarvis && (alone || window.__os?.Graph)) { desk = window.__jarvis; graph = window.__os?.Graph; start(); } else if (tries) setTimeout(() => wait(tries - 1), 50);
})(1200);
