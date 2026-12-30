// The Camera on the desk: a card that says how far a film is, and the player for the finished ones. Written for this project.
//   server   POST /film/new {q, level, tall} · GET /film/film/<id> · POST /film/film/<id>/stop, delete · GET /film/shelf, /film/shot/<id>, /film/play/<id>      (film_link.py)
// A film takes minutes, so nothing waits for it: the card stays in the corner, over whatever else is open, and the film begins when it is ready and Jarvis has finished speaking.
import { aside, behind } from "/v8/lab.js";
import { hear, phrases, savedOne, words } from "/v8/phrases.js";
import { corner } from "/v8/tray.js";
import { el } from "/v8/workshop-shelf.js";

let desk, saved = [], usable = false, shot = null, player = null;           // shot: the one that is being made
const later = (ms) => new Promise((ok) => setTimeout(ok, ms)), quietly = (what, otherwise) => { try { return what(); } catch { return otherwise; } };
const oneOf = (lines) => lines[Math.floor(Math.random() * lines.length)], say = (text) => desk.say(Array.isArray(text) ? oneOf(text) : text), text = (v, most) => String(v ?? "").slice(0, most);
async function ask(path, body) {
  try { return await fetch(`/film/${path}`, { cache: "no-store", signal: AbortSignal.timeout(20000), ...(body && { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }) }).then((r) => { if (r.status === 502) throw new Error("away"); return r.json(); }); } catch { return { error: "The Camera doesn't answer, sir.", lost: true }; }
}

/* ---------------------------------------------------------------- what can be said */
const { only } = phrases({ it: "it|this|that|the (film|shot|movie|clip)" });
const NOT_A_SHOT = /\b(?:website|web ?site|page|intro|ad|advert|commercial|trailer|title|logo|presentation|slides?|music|song|playlist|mode|lights?|lighting|scene for)\b/;
const NEW = /^(?:can you |could you |please )?(?:show me|make me|make|give me|film me|film|shoot|render|create|let me see) (?:a |an |the |some )?(?:(?:quick|short|vertical|upright|tall|beautiful|best quality|high quality|new) )*(?:cinematic (?:shot|film|clip|video|view) (?:of|about)|cinematic|film of|movie clip of|short film of) (.+)$/;
export const wanted = (q) => { const s = hear(q), m = NEW.exec(s); return m && !NOT_A_SHOT.test(s) ? m[1] : null; };
const level = (q) => { const s = hear(q); return /\b(?:best|highest|finest|full|top|high) quality\b/.test(s) ? "best" : /\b(?:quick|quickly|draft|fast|short)\b/.test(s) ? "quick" : "normal"; }, tall = (q) => /\b(?:vertical|upright|portrait|tall|for (?:my|the) phone)\b/.test(hear(q));
const SAY = {
  this: only("(make|film|shoot|render) <it>? (cinematic|a cinematic one|as a film|into a film) (in the (best|highest) quality)?", "film <it>", "(make|give me) (a|the) (quick|short|vertical)? (cinematic|film|cinematic version|cinematic shot) (of <it>)? (in the (best|highest) quality)?", "make a (quick|vertical) one"),
  cancel: only("(cancel|stop|abort|forget) (the|that) (shot|film|filming|movie|clip)"),
  how: only("how (long|far) (is|will|does|until) (<it>|the film) (be|take|still|done|ready|along)?", "(when is|is) the (film|shot) (ready|done|finished)"),
  shelf: only("(show|open|let me see|list) me? (all|my|the|our)? (my|the)? saved? (films|shots|cinematic shots|clips)", "what films (do (i|we) have|are there)"),
  close: only("(close|dismiss|exit|hide|leave|stop) (<it>)?", "back to the (simulation|desk|galaxy)", "(take me|go)? back"), pause: only("(pause|freeze|hold) <it>?"),
  again: only("(play|start|show) <it>? (again|from the (start|beginning))", "(again|once more|resume|continue|play)", "play it"), save: only("(save|download) <it> (to my (downloads|computer|phone))?", "download the film"),
};
const ASKS = /^(?:play|show me|show|open|pull up|bring up|let me see) (?:the |my |that )?(.+?) (?:film|shot|clip|movie)(?: again)?$/;
const whichSaved = (q) => savedOne(saved, q, ASKS, { drop: "a an of the last cinematic saved", about: (s) => `${s.title} ${s.q}` });
/** What stands on the stage just now, in words for the brain. */
function onStage() {
  const s = quietly(() => window.__lab?.current), p = quietly(() => window.__bench?.current);
  if (s?.running) return `${s.head.textContent}${s.controls.length ? `, as it is just now: ${s.controls.filter((c) => c.kind !== "button").slice(0, 5).map((c) => `${c.label} ${c.value}${c.unit ? ` ${c.unit}` : ""}`).join(", ")}` : ""}`;
  return p?.pieces?.length ? `${p.title}, a real object standing on a workbench` : "";
}

/* ---------------------------------------------------------------- the card */
const STEPS = [["writing", "The shot"], ["still", "The still"], ["filming", "The film"]];
const clock = (s) => (s < 60 ? `${s} s` : `${Math.floor(s / 60)} min ${String(s % 60).padStart(2, "0")} s`);
function card(d) {
  if (!shot.root) { shot.root = el("aside", { id: "j-film", role: "status" }); corner().append(shot.root); }
  const at = STEPS.findIndex(([s]) => s === d.status), note = d.queued ? "Waiting until the machine is free" : d.status === "filming" ? `${clock(d.secs)}${d.minutes ? ` of about ${d.minutes} min` : ""}` : clock(d.secs || 0);
  if (d.still && !shot.view) shot.view = el("img", { alt: "The first picture of the film", src: `/film/shot/${encodeURIComponent(d.id)}` });
  shot.root.replaceChildren(el("header", {}, el("b", {}, text(d.title, 60) || "A film"), el("button", { type: "button", onclick: cancel }, "Cancel")),
    el("ol", {}, ...STEPS.map(([, name], i) => el(i < at ? "li.done" : i === at ? "li.now" : "li", {}, name))), ...(shot.view ? [shot.view] : []), el("small", {}, note));
}
async function begin(q, more = {}) {
  if (shot) return say(`One film is on its way already, sir. ${shot.last ? "It is next to be shown." : ""}`.trim());
  const d = await ask("new", { q, ...more });
  if (d.error) return say(d.error);
  follow(d.id);
  return say(d.minutes ? [`I'll film that, sir. It takes about ${d.minutes} minutes.`, `On it, sir. First the still, then the film: about ${d.minutes} minutes.`] : ["I'll film that, sir. First the still, then the film. How long it takes depends on your machine.", "On it, sir. It takes several minutes, and I'll say when it is ready."]);
}
async function follow(id) {
  const here = shot = { id };
  while (shot === here) {
    const d = await ask(`film/${id}`);
    if (shot !== here) return;
    if (d.error && !d.lost) { drop(); if (!here.gone) say("Hearth was restarted before the film was finished, sir. Ask me again, and I'll begin anew."); return; }
    here.lost = d.lost ? here.lost || performance.now() : 0;
    if (d.lost && performance.now() - here.lost > (window.__lostAfter || 15000)) shot.root?.querySelector("small")?.replaceChildren("Waiting for Hearth…");
    if (!d.lost) {
      here.last = d;
      if (d.status === "live") { drop(); await loadShelf(); await quiet(); play({ id, title: d.title, say: d.say }); return; }
      if (d.status === "error" || d.status === "pass") { drop(); if (!here.gone) say(d.message || "That film didn't come off, sir."); return; }
      card(d);
    }
    await later(1500);
  }
}
/** He finishes what he is saying first, but nobody waits longer than twelve seconds. */
async function quiet() { for (let n = 0, still = 0; n < 40 && still < 3; n++) { still = window.__voiceLevel > .01 ? 0 : still + 1; await later(300); } }
function drop() { shot?.root?.remove(); shot = null; }
async function cancel() { if (!shot) return say("There is no film on its way, sir."); shot.gone = true; await ask(`film/${shot.id}/stop`, {}); return say("I've stopped the film, sir."); }

/* ---------------------------------------------------------------- the player */
function play(f) {
  stop(); hideShelf();
  const video = el("video", { src: `/film/play/${encodeURIComponent(f.id)}`, loop: true, muted: true, playsInline: true, autoplay: true }), button = (label, act) => el("button.wk-light", { type: "button", onclick: act }, label);
  const root = el("div", { id: "j-cinema" }, video, el("h1", {}, text(f.title, 60)), el("nav", {}, button("Films", showShelf), button("Save", keep), button("Close", stop)));
  player = { ...f, root, video };
  document.body.append(root); requestAnimationFrame(() => root.classList.add("on"));
  document.body.classList.add("fable-open", "lab-open"); behind(true, root); aside(root); setTimeout(() => player?.root === root && aside(root), 700);
  video.play().catch(() => {});
  if (f.say) say(f.say);
}
function stop() { if (!player) return false; const { root, video } = player; player = null; video.pause(); video.removeAttribute("src"); video.load(); root.remove();
  const under = window.__lab?.current || window.__bench?.current;                                       // a stage that was open before is there again
  if (under) behind(true, under.root); else { document.body.classList.remove("fable-open", "lab-open"); behind(false, null); }
  return true;
}
function keep() { const a = el("a", { href: `/film/play/${encodeURIComponent(player.id)}?dl=1`, download: `${text(player.title, 60).replace(/[^\p{L}\d -]+/gu, "").trim() || "film"}.mp4` }); document.body.append(a); a.click(); a.remove(); return say("Saved, sir."); }

/* ---------------------------------------------------------------- the shelf */
let panel = null;
async function loadShelf() { const d = await ask("shelf"); if (Array.isArray(d.films)) saved = d.films; usable = !!d.ready; if (!shot && d.doing?.length) follow(d.doing[0].id); return saved; }
function hideShelf() { panel?.remove(); panel = null; }
async function showShelf() {
  hideShelf(); await loadShelf();
  const grid = el("div.builds"), fill = () => grid.replaceChildren(...(saved.length ? saved.map(one) : ["Nothing here yet. Say “show me a cinematic black hole”."]));
  function one(s) {
    const view = el("span.view"), bin = el("button.wk-bin", { type: "button" }, "Delete");
    if (s.shot) view.style.backgroundImage = `url("/film/shot/${encodeURIComponent(s.id)}")`;
    let sure = 0;
    bin.onclick = async () => {
      if (!sure) { bin.textContent = "Delete for good?"; bin.classList.add("sure"); sure = setTimeout(() => { sure = 0; bin.textContent = "Delete"; bin.classList.remove("sure"); }, 4000); return; }
      clearTimeout(sure); if (player?.id === s.id) stop();
      if ((await ask(`film/${s.id}/delete`, {})).ok) { saved = saved.filter((x) => x.id !== s.id); fill(); }
    };
    return el("div.wk-kept", {}, el("button.wk-build", { type: "button", title: s.q, onclick: () => play(s) }, view, el("strong", {}, s.title), el("small", {}, new Date(s.at * 1000).toLocaleDateString())), bin);
  }
  panel = el("div", { id: "wk-shelf", className: "on", role: "dialog", ariaLabel: "Saved films", onclick: (e) => { if (e.target === panel) hideShelf(); } },
    el("div.sheet", {}, el("header", {}, el("h2", {}, "Films"), el("p", {}, "Click one, or say “play the ... film”."), el("button.wk-light", { type: "button", onclick: hideShelf }, "Close")), grid));
  fill(); document.body.append(panel);
}

/* ---------------------------------------------------------------- the look */
const LOOK = `
#j-film { box-sizing: border-box; padding: 13px 15px; border-radius: 14px; background: #0f1215f2; color: #f3f1ea; font: 14px/1.45 -apple-system, "Segoe UI", sans-serif; box-shadow: 0 12px 34px #0008; }
#j-film header { display: flex; justify-content: space-between; align-items: center; gap: 10px; } #j-film b { font-size: 15.5px; font-weight: 640; } #j-film small { display: block; margin-top: 8px; color: #a9b0b6; font-size: 13px; font-variant-numeric: tabular-nums; }
#j-film button { padding: 6px 10px; border: 0; border-radius: 7px; background: #2a323a; color: #f3f1ea; font: 600 12.5px/1 inherit; cursor: pointer; } #j-film button:hover { background: #3a454e; } #j-film button:focus-visible { outline: 2px solid #34d399; outline-offset: 2px; }
#j-film ol { display: flex; gap: 6px; margin: 10px 0 0; padding: 0; list-style: none; } #j-film li { flex: 1; padding: 5px 0; border-radius: 7px; background: #20272e; color: #a9b0b6; font-size: 12.5px; text-align: center; } #j-film li.done { color: #8fe3c1; } #j-film li.now { background: #34d399; color: #06281c; font-weight: 600; }
#j-film img { display: block; width: 100%; max-height: 260px; margin-top: 10px; border-radius: 9px; object-fit: cover; }
#j-cinema { position: fixed; inset: 0; z-index: 59; background: #000; opacity: 0; transition: opacity .4s; } #j-cinema.on { opacity: 1; } #j-cinema video { width: 100%; height: 100%; object-fit: contain; }
#j-cinema h1 { position: absolute; left: 24px; top: 20px; margin: 0; color: #f3f1ea; font: 640 24px/1.2 -apple-system, "Segoe UI", sans-serif; text-shadow: 0 1px 12px #000; } #j-cinema nav { position: absolute; right: 22px; top: 20px; display: flex; gap: 8px; } #j-cinema nav button { background: #232a30; color: #f3f1ea; } #j-cinema nav button:last-child { background: #f3f1ea; color: #111418; }
@media (max-width: 760px) { #j-cinema h1 { top: 66px; left: 14px; font-size: 20px; } #j-film img { max-height: 120px; } }
`;

/* ---------------------------------------------------------------- start */
const ROUTES = [
  ["play", (q) => whichSaved(q), (s) => play(s)],
  ["shelf", (q) => SAY.shelf(q), async () => { await showShelf(); return say(saved.length ? `${saved.length} film${saved.length === 1 ? "" : "s"}, sir.` : "There are no films yet, sir."); }],
  ["cancel", (q) => shot && SAY.cancel(q), cancel],
  ["how", (q) => shot && SAY.how(q), () => say(shot.last?.status === "filming" ? !shot.last.minutes ? "I can't say yet, sir. The next time I'll know how long your machine takes." : `${Math.max(1, Math.round(shot.last.minutes - shot.last.secs / 60))} more minutes or so, sir.` : "I'm still on the still, sir.")],
  ["close", (q) => player && SAY.close(q), () => stop()],
  ["pause", (q) => player && SAY.pause(q), () => player.video.pause()],
  ["again", (q) => player && SAY.again(q), (_, q) => { if (/again|start|beginning|once more/.test(hear(q))) player.video.currentTime = 0; player.video.play(); }],
  ["save", (q) => player && SAY.save(q), keep],
  ["this", (q) => usable && !player && onStage() && SAY.this(q), (_, q) => begin(onStage(), { level: level(q), tall: tall(q) })],
  ["new", (q) => usable && words(q).length > 2 && wanted(q), (what, q) => { const old = saved.find((s) => hear(s.q).replace(/^(?:a|an|the) /, "") === what); return old && level(q) === "normal" && !tall(q) ? play(old) : begin(what, { level: level(q), tall: tall(q) }); }],
].map(([name, means, act]) => {
  const test = (q) => !!quietly(() => means(String(q)), null);
  return { name: `film:${name}`, re: { test, exec: () => null, [Symbol.match]: (q) => (test(q) ? [q] : null) }, handler: async (q) => act(means(q), q) };
});
function start() {
  document.head.append(el("style", {}, LOOK));
  window.__film = { begin, follow, play, stop, cancel, wanted, get current() { return shot; }, get player() { return player; }, get saved() { return saved; }, get usable() { return usable; } };
  loadShelf();
  // ahead of the Bench, the Lab and the Workshop
  (function front(tries) { if (window.__jarvisRoutes?.some((r) => r.name === "bench:new") || !tries) (window.__jarvisRoutes ||= []).unshift(...ROUTES); else setTimeout(() => front(tries - 1), 100); })(100);
  addEventListener("keydown", (e) => { if (e.key !== "Escape") return; if (panel) { hideShelf(); e.stopPropagation(); } else if (stop()) e.stopPropagation(); }, true);
}
(function wait(tries) { if (window.__jarvis && window.__os?.Graph) { desk = window.__jarvis; start(); } else if (tries) setTimeout(() => wait(tries - 1), 50); })(1200);
