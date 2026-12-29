// "Check this brain": a sheet that says how good a model is at each of Hearth's jobs. Written for this project.
//   server   GET /exam/grades, /exam/state · POST /exam/start {brain, cloud_ok}, /exam/ran {...}, /exam/stop        (exam_link.py: it asks, and it gives the marks)
// This page only runs what the brain wrote: a simulation in the Lab's sealed frame, a part in the Bench's worker. It reports whether it runs, moves and can be controlled, and what it measures.
import { apart } from "/v8/bench-fit.js";
import { engine, studio } from "/v8/bench.js";
import { behind, drawing } from "/v8/lab.js";
import { phrases } from "/v8/phrases.js";
import { el } from "/v8/workshop-shelf.js";

let desk, sheet = null, running = null, last = null;                         // running: the task that is in the frame now
const later = (ms) => new Promise((ok) => setTimeout(ok, ms)), text = (v, most) => String(v ?? "").slice(0, most), say = (t) => desk.say(t);
async function ask(path, body, base = "/exam/") {
  try { return await (await fetch(base + path, { cache: "no-store", signal: AbortSignal.timeout(20000), ...(body && { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }) })).json(); } catch { return { error: "The hub doesn't answer, sir.", lost: true }; }
}
const { only } = phrases({ brain: "(this|the|my|our|that|current) (brain|model|ai|language model)" });
const SAY = only("(check|test|examine|grade|rate|try out) <brain>", "(check|test|grade) (the|my|our) (brains|models)", "how (good|capable|smart) is <brain>", "is <brain> good enough", "what can <brain> do", "run the (brain|model) (check|test|exam)", "(show|open) me? the (brain|model) (check|test|exam|grades|results)");

/* ---------------------------------------------------------------- the picture: what was there stays until the next one can be seen, so nothing goes black in between */
let table = null;                                                            // the Bench's light and floor, once for all parts of a check
function put(what, seen = false) {
  const room = sheet?.room;
  if (!room) return;
  if (what.parentNode !== room) { what.classList.add("next"); room.append(what); }
  if (seen) { what.classList.remove("next"); for (const e of [...room.children]) if (e !== what) { if (table && e === table.box) endTable(); e.remove(); } }
}
function endTable() { const t = table; table = null; try { t?.scene.end(); } catch { /* it was gone already */ } }
function empty() { endTable(); sheet?.room.replaceChildren(); }
function lay(pieces) {
  if (!sheet) return;
  try {
    if (!table) { const box = el("div.table", {}); put(box); table = { box, scene: studio(box) }; }
    const mine = table;
    mine.scene.show(pieces); put(mine.box, true);
    if (pieces.length > 1) setTimeout(() => { if (table === mine) mine.scene.pull(apart(pieces)); }, 1300);
  } catch (e) { console.warn("[exam] no picture of the part", e); }        // the measuring goes on without
}

/* ---------------------------------------------------------------- running what it wrote */
async function run(show) {
  running = { ...show, open: false, controls: false, shots: [] };
  const here = running;
  const answer = async (r) => { if (running !== here || here.told) return; here.told = true; clearInterval(here.guard); if (!r.ok) here.frame?.remove();       /* one that never ends would hold up the next */ await ask("ran", { id: show.id, v: show.v, go: show.go, ...r }); };
  if (show.kind === "bench") {
    const r = await engine({ cmd: "make", code: show.code });
    if (r.broken) return answer({ ok: false, error: "the modelling engine could not be loaded" });
    if (r.ok) lay(r.pieces);
    if (!r.ok) return answer({ ok: false, error: r.error, line: Number(/line (\d+)/.exec(r.error)?.[1] || 0) });
    if (r.clash.length) return answer({ ok: false, error: `these parts share space, so they can't be put together: ${r.where.join(". ")}` });
    return answer({ ok: true, pieces: r.pieces.map((p) => ({ name: p.name, min: [...p.min], max: [...p.max], volume: p.volume })) });
  }
  if (show.kind === "film") {
    const video = el("video", { muted: true, playsInline: true, preload: "auto", src: `/exam/film?${show.id}` });
    put(video, true);
    let waited = 0;
    here.guard = setInterval(() => { if (!document.hidden && ++waited > 60) answer({ ok: false }); }, 1000);
    const once = (name) => new Promise((ok, no) => { video.addEventListener(name, ok, { once: true }); video.addEventListener("error", no, { once: true }); });
    const at = async (t) => { const there = once("seeked"); video.currentTime = t; await there; await later(120); const c = el("canvas", { width: 160, height: 90 }); c.getContext("2d").drawImage(video, 0, 0, 160, 90); return c.toDataURL("image/jpeg", .9).split(",")[1]; };
    try {
      if (video.readyState < 2) await once("loadeddata");
      const seconds = video.duration, seen = await compare(await at(.2), await at(seconds * .8));
      video.currentTime = 0; video.play().catch(() => {}); await later(Math.min(4000, seconds * 1000));
      return answer({ ok: Number.isFinite(seconds), seconds, ...seen });
    } catch { return answer({ ok: false }); }
  }
  const frame = here.frame = el("iframe", { title: "Simulation", src: `/lab/w/${show.id}?v=${show.v}` });
  frame.setAttribute("sandbox", "allow-scripts");
  put(frame);
  here.answer = answer; let waited = 0; const drawn = drawing(), began = performance.now();
  here.guard = setInterval(() => { here.asleep = !drawn(); if (!here.asleep && ++waited >= 20) answer({ ok: false, error: "nothing appeared within 20 seconds: a loop in the setup may never end, or the setup takes far too long" }); }, 1000);
}
addEventListener("message", async (e) => {
  const here = running, m = e.data;
  if (!here?.frame || e.source !== here.frame.contentWindow || m?.type !== "lab-room") return;
  if (m.ev === "open") here.open = true;
  if (m.ev === "controls" && Array.isArray(m.list)) here.controls = m.list.some((c) => c?.kind && c.kind !== "button");
  if (m.ev === "error") here.answer({ ok: false, error: text(m.message, 600), line: m.line });
  if (m.ev === "ready") put(here.frame, true);
  if (m.ev === "ready") for (const ms of [1200, 1300]) { await later(ms); here.frame.contentWindow?.postMessage({ type: "lab-cmd", cmd: "shot", width: 320, tag: "exam" }, "*"); }
  if (m.ev === "shot" && m.tag === "exam" && typeof m.image === "string") {
    here.shots.push(m.image);
    if (here.shots.length === 2) here.answer({ ok: true, controls: here.controls, ...await compare(...here.shots) });
  }
});
/** Is there anything in the picture, and did anything change between the two? */
async function compare(a, b) {
  const [one, two] = await Promise.all([a, b].map(async (s) => {
    const img = new Image(); img.src = `data:image/jpeg;base64,${s}`;
    await img.decode();
    const c = el("canvas", { width: 160, height: 90 }), g = c.getContext("2d", { willReadFrequently: true });
    g.drawImage(img, 0, 0, 160, 90);
    return g.getImageData(0, 0, 160, 90).data;
  })).catch(() => []);
  if (!two) return { drawn: false, moves: false };
  const light = (d, i) => .3 * d[i] + .6 * d[i + 1] + .1 * d[i + 2], all = [...Array(14400).keys()].map((i) => light(one, i * 4)), middle = [...all].sort((x, y) => x - y)[7200];
  return { drawn: all.filter((l) => Math.abs(l - middle) > 12).length > 25, moves: all.filter((l, i) => Math.abs(l - light(two, i * 4)) > 10).length > 8 };
}

/* ---------------------------------------------------------------- the sheet */
const ORDER = { good: "Good", limits: "Works, with limits", no: "Not recommended" };
const USABLE = { lab: "/lab/", bench: "/bench/", pictures: "" };             // jobs that can have a brain of their own
/** Give this brain a job: for the household when a master does it, otherwise for oneself. One that did badly is refused first, and taken when one insists. */
async function use(s, b, job, button, force = false) {
  button.disabled = true;
  let r = await ask("job", { job, brain: b.name, force }, "/frontdoor/api/brains/");
  const forAll = !r.error;
  if (r.error && !r.refused) r = USABLE[job] ? await ask("writers", { brain: b.name, force }, USABLE[job]) : r;
  else if (forAll && USABLE[job]) await ask("writers", { brain: "" }, USABLE[job]);                            // an own choice from before would stand in its way
  button.disabled = false;
  if (r.refused) { button.textContent = "Use it anyway"; button.onclick = () => use(s, b, job, button, true); return; }
  if (r.error || r.ok === false) { button.textContent = "That didn't work"; return; }
  s.data.uses = { ...s.data.uses, [job]: b.name };
  if (sheet === s) idle(s);
  s.line.textContent = forAll ? "Saved for the household. Everybody's Jarvis takes it over within a minute; children stay on their default brain." : "Saved for you.";
}
function rows(jobs, grades, s = null, b = null, live = null) {
  return el("ul", {}, el("li.head", {}, el("span", {}, s ? "Test (ticked: will be run)" : "Test"), el("span", {}, "Result")), ...jobs.map((j) => {
    const g = grades?.jobs?.[j.id], state = live && !live.done && !g && live.wanted.includes(j.id) ? (live.at === j.id ? "Testing…" : "Waiting") : "Not checked";
    const tick = s && el("input", { type: "checkbox", checked: !s.off.has(j.id), onchange: (e) => { s.off[e.target.checked ? "delete" : "add"](j.id); s.go.disabled = s.off.size >= jobs.length; } });
    let job = "";
    if (s && g && j.id in USABLE && g.grade in ORDER) { const mine = s.data.uses?.[j.id] === b.name; job = el("button.use", { type: "button", disabled: mine }, mine ? "In use for this" : "Use it for this"); job.onclick = () => use(s, b, j.id, job); }
    const bad = s && g && g.grade !== "good" ? (b?.failures || []).filter((f) => f.job === j.id) : [];
    if (bad.length) job = [job, el("details", {}, el("summary", {}, `What went wrong (${bad.length} kept)`), ...bad.map((f) => el("div", {}, el("b", {}, `${text(f.at, 20)} · version ${f.version}${f.repair ? `, repair ${f.repair}` : ""}`), el("p", {}, `${text(f.task, 160)}: ${text(f.error, 600)}${f.line ? ` (line ${f.line})` : ""}`), el("pre", {}, text(f.code || f.answer, 40000)))))];
    return el("li", {}, el("label", {}, tick || "", el("b", {}, text(j.label, 40))), g ? el(`span.mark.${g.grade in ORDER ? g.grade : "no"}`, {}, ORDER[g.grade] || "?") : el(state === "Testing…" ? "span.mark.now" : "span.mark", {}, state), g ? el("small", {}, text(g.detail, 600)) : state === "Testing…" ? el("small", {}, text(live.doing, 120)) : "", ...[job].flat());
  }));
}
function close() {
  if (!sheet) return false;
  empty(); sheet.root.remove(); sheet = null;
  const under = window.__lab?.current || window.__bench?.current;
  if (under) behind(true, under.root); else { behind(false, null); document.body.classList.remove("fable-open", "lab-open"); window.__os?.Graph?.resumeAnimation?.(); }
  return true;
}
async function open(name) {
  close();
  const d = await ask("grades");
  if (!Array.isArray(d.brains) || !d.brains.length) return say(d.error || "There is no brain on the shelf, sir.");
  const s = sheet = { data: d, off: new Set(), room: el("div.room", {}), list: el("div.list", {}), line: el("p.line", { role: "status" }) };
  s.pick = el("select", { onchange: () => idle(s) }, ...d.brains.map((b) => el("option", { value: b.name, disabled: !!b.why }, `${text(b.label, 40)}${b.why ? ` (${text(b.why, 40)})` : ""}${b.jobs ? "" : b.cloud ? " · cloud, paid" : " · local"}`)));
  s.pick.setAttribute("aria-label", "Which brain");
  s.pick.value = d.brains.some((b) => b.name === name && !b.why) ? name : d.now || d.brains.find((b) => !b.why)?.name || "";
  s.go = el("button.go", { type: "button" }, "Check it");
  s.root = el("div", { id: "j-exam", role: "dialog", ariaLabel: "How good is it" }, el("div.sheet", {}, el("header", {}, el("h2", {}, "How good is it?"), el("button", { type: "button", onclick: () => close() }, "Close")),
    el("div.pick", {}, s.pick, s.go), s.line, s.room, s.list, el("p.more", {}, "The list has every brain from ", el("a", { href: "/settings#brains" }, "Settings, Brains"), ". Add a model there and it can be checked here.")));
  document.body.append(s.root);
  document.body.classList.add("fable-open", "lab-open"); behind(true, s.root, 96); window.__os?.Graph?.pauseAnimation?.();       // as in the Lab: nothing behind it is drawn, so nothing can shine through
  const now = await ask("state");
  if (sheet !== s) return;
  if (!now.none && !now.done && now.brain) { s.pick.value = now.brain; follow(); } else idle(s);
}
function idle(s, keep = false) {
  const b = s.data.brains.find((x) => x.name === s.pick.value);
  if (!b) return;
  let sure = false;
  const jobs = b.jobs || s.data.jobs;
  if (s.shown !== b.name) { s.shown = b.name; s.off.clear(); }
  if (!keep) empty();
  s.drawn = ""; s.pick.disabled = false;
  s.line.textContent = b.grades ? `${text(b.grades.model, 80)}, checked on ${new Date(b.grades.at * 1000).toLocaleDateString()}. A few tasks of a kind are a sample, not a proof.`
    : "Tick what it should be checked for. It gets a few short tasks of each kind, and the results are run and measured. Everything together takes 2 to 20 minutes, depending on the model. Keep this window open and in front.";
  s.list.replaceChildren(rows(jobs, b.grades, s, b));
  s.go.disabled = s.off.size >= jobs.length;
  s.go.textContent = b.grades ? "Check it again" : "Check it";
  s.go.onclick = async () => {
    if (b.cloud && !sure) { sure = true; s.go.textContent = "It costs money. Check it?"; s.line.textContent = "This one is in the cloud. The check sends about 25 requests, which are paid like any others: from a few cents for a small model to a few dollars for a large one."; return; }
    const r = await ask("start", { brain: b.name, cloud_ok: b.cloud && sure, jobs: jobs.map((j) => j.id).filter((j) => !s.off.has(j)) });
    if (r.error) { s.line.textContent = r.error; return; }
    empty(); follow();
  };
}
let following = false;
async function follow() {
  if (following) return;
  following = true;
  try {
    for (;;) {
      const d = await ask("state"), s = sheet;
      if (d.none) return;
      if (d.lost) { await later(1500); continue; }
      last = d;
      if (s && d.picture && d.picture !== s.picture && !d.show) { s.picture = d.picture; const img = el("img", { alt: "The picture that was made", onload: () => put(img, true), src: `/exam/still?${d.brain}${d.picture}${d.secs}` }); put(img); }
      if (d.show && !(running?.id === d.show.id && running.v === d.show.v && running.go === d.show.go)) run(d.show);
      if (s) {
        s.pick.disabled = !d.done; s.pick.value = d.brain;
        if (!d.done) { s.line.textContent = `${text(d.doing, 120)} · ${Math.floor(d.secs / 60)} min ${d.secs % 60} s${running?.asleep ? " · This window isn't being drawn just now. Bring it to the front, then it goes on." : ""}`; s.go.textContent = "Stop"; s.go.onclick = () => ask("stop", {}); }
        const now = JSON.stringify([d.jobs, d.grades?.jobs, d.at, d.doing, d.done]);       // drawn anew only when something is new: otherwise it flickers
        if (now !== s.drawn) { s.drawn = now; s.list.replaceChildren(rows(d.jobs, d.grades, null, null, d)); }
      }
      if (d.done) {
        clearInterval(running?.guard); running = null;
        if (d.grades?.whole) await ask("grade", { name: d.brain, grades: d.grades }, "/frontdoor/api/brains/");      // a master's result counts for the whole family; anybody else's is refused there, and stays with them
        const fresh = await ask("grades");
        if (sheet) { if (Array.isArray(fresh.brains)) sheet.data = fresh; idle(sheet, true); if (d.error) sheet.line.textContent = d.error; }
        say(d.error || verdict(d));
        return;
      }
      await later(700);
    }
  } finally { following = false; }
}
function verdict(d) {
  const by = (g) => d.jobs.filter((j) => d.grades.jobs[j.id]?.grade === g).map((j) => j.label.replace(/ \(.*/, "").toLowerCase());
  const and = (l) => (l.length > 1 ? `${l.slice(0, -1).join(", ")} and ${l.at(-1)}` : l[0]);
  const good = by("good"), limits = by("limits"), no = by("no");
  if (d.wanted?.length < d.jobs.length) return `That is checked, sir. ${d.jobs.filter((j) => d.wanted.includes(j.id) && d.grades.jobs[j.id]).map((j) => `${j.label.replace(/ \(.*/, "")}: ${ORDER[d.grades.jobs[j.id].grade].toLowerCase()}.`).join(" ")}`;
  return `${text(d.label, 40)} is checked, sir. ${[good.length && `Good at ${and(good)}.`, limits.length && `With limits: ${and(limits)}.`, no.length && `I wouldn't use it for ${and(no)}.`].filter(Boolean).join(" ")}`;
}

const LOOK = `
#j-exam { position: fixed; inset: 0; z-index: 96; display: grid; place-items: center; background: #04070ae0; }
#j-exam .sheet { box-sizing: border-box; width: min(760px, 100vw - 32px); max-height: calc(100vh - 48px); overflow: auto; padding: 22px 24px; border-radius: 16px; background: #0f1215; color: #f3f1ea; font: 15px/1.5 -apple-system, "Segoe UI", sans-serif; }
#j-exam header { display: flex; justify-content: space-between; align-items: center; gap: 12px; } #j-exam h2 { margin: 0; font-size: 21px; font-weight: 640; }
#j-exam .pick { display: flex; gap: 10px; margin: 16px 0 10px; } #j-exam select { flex: 1; min-width: 0; padding: 9px 10px; border: 1px solid #38424b; border-radius: 9px; background: #1a2026; color: inherit; font: inherit; }
#j-exam button { padding: 9px 14px; border: 0; border-radius: 9px; background: #2a323a; color: #f3f1ea; font: 600 14px/1.2 inherit; cursor: pointer; } #j-exam button.go { background: #34d399; color: #06281c; } #j-exam :is(button, select):focus-visible { outline: 2px solid #34d399; outline-offset: 2px; }
#j-exam .line { margin: 0 0 12px; color: #b9c0c6; font-variant-numeric: tabular-nums; }
#j-exam .more { margin: 14px 0 0; color: #a9b0b6; font-size: 13.5px; } #j-exam .more a { color: #5fe0ae; } #j-exam .room > * { position: absolute; inset: 0; } #j-exam .room > .next { opacity: 0; } #j-exam .room .table { width: 100%; height: 100%; } #j-exam .room canvas { display: block; }
#j-exam .room:not(:empty) { position: relative; height: min(300px, 34vh); margin-bottom: 14px; border-radius: 11px; overflow: hidden; background: #05070a; } #j-exam .room :is(img, video) { width: 100%; height: 100%; object-fit: contain; display: block; } #j-exam .room iframe { width: 100%; height: 100%; border: 0; display: block; }
#j-exam ul { margin: 0; padding: 0; list-style: none; } #j-exam li { display: grid; grid-template-columns: 1fr auto; gap: 2px 14px; padding: 11px 0; border-top: 1px solid #262e35; } #j-exam li b { font-weight: 600; } #j-exam li small { grid-column: 1 / -1; color: #a9b0b6; font-size: 13.5px; }
#j-exam li label { display: flex; align-items: center; gap: 9px; } #j-exam input { width: 17px; height: 17px; margin: 0; accent-color: #34d399; } #j-exam .use { justify-self: start; margin-top: 6px; padding: 6px 11px; font-size: 13px; } #j-exam details { grid-column: 1 / -1; font-size: 13.5px; color: #b9c0c6; } #j-exam summary { padding: 5px 0; cursor: pointer; } #j-exam details p { margin: 2px 0 6px; } #j-exam pre { max-height: 220px; margin: 0 0 12px; padding: 10px; overflow: auto; border-radius: 8px; background: #05070a; color: #8fa3b0; font: 12px/1.5 ui-monospace, Menlo, Consolas, monospace; }
#j-exam button:disabled { opacity: .55; cursor: default; }
#j-exam li.head { padding: 4px 0 7px; border: 0; color: #a9b0b6; font-size: 13px; } #j-exam .mark.now { color: #7cc7ff; animation: j-exam-now 1.4s ease-in-out infinite; } @keyframes j-exam-now { 50% { opacity: .45; } } @media (prefers-reduced-motion: reduce) { #j-exam .mark.now { animation: none; } }
#j-exam .mark { color: #a9b0b6; font-weight: 600; } #j-exam .mark.good { color: #5fe0ae; } #j-exam .mark.limits { color: #f2c464; } #j-exam .mark.no { color: #ff9b8f; }`;

function start() {
  document.head.append(el("style", {}, LOOK));
  window.__exam = { open, close, wanted: (q) => !!SAY(q), compare, get current() { return last; } };
  const route = { name: "exam:open", re: { test: (q) => !!SAY(String(q)), exec: () => null, [Symbol.match]: (q) => (SAY(String(q)) ? [q] : null) }, handler: async () => { await open(); return say("Here is what I know about it, sir. Press “Check it” to find out more."); } };
  (function front(tries) { if (window.__jarvisRoutes?.some((r) => r.name === "bench:new") || !tries) (window.__jarvisRoutes ||= []).unshift(route); else setTimeout(() => front(tries - 1), 100); })(100);
  addEventListener("keydown", (e) => { if (e.key === "Escape" && close()) e.stopPropagation(); }, true);
  const m = /^#exam=(@?[a-z0-9_-]{1,32})$/.exec(location.hash.replace("%40", "@"));                                       // from the Settings page
  if (m) { history.replaceState(null, "", location.pathname + location.search); open(m[1]); }
}
(function wait(tries) { if (window.__jarvis && window.__os?.Graph) { desk = window.__jarvis; start(); } else if (tries) setTimeout(() => wait(tries - 1), 50); })(1200);
