// tour.js: "show me around". The page grows dark, one button after another is lit, and a few words beside it say what it is for. Written for this project.
// It comes by itself once for each person in each browser, when the page is ready and nothing else is open; after that from Help, or when somebody asks for it.
// A button that isn't there (a small window, a feature that is off) is left out. Nothing is pressed for anybody, except "Turn it on now".
import { el, isForeign, kept, now, translate } from "/v8/desk.js";
import { audio } from "/v8/interrupt.js";

const $ = (id) => document.getElementById(id), panel = (id) => document.querySelector(`.pchip[data-panel="${id}"]`);
const touch = matchMedia("(hover: none)").matches;                              // no pointer that could rest on something
const calm = matchMedia("(prefers-reduced-motion: reduce)"), ROOM = 8, GAP = 16, EDGE = 12;                 // px: around a lit button, between it and the card, to the window's edge
/** In a household with accounts the grown-ups have Settings in the bar at the bottom, and a child has none (frontdoor.py); without accounts it is a button like the others. */
const home = () => window.__JARVIS_FAMILY, settings = () => (home() ? (home().role === "adult" && !home().viewing ? $("jvFamily") : null) : $("settingsChip"));
/** at: what is lit (one or several). do: a button of its own, { words, done, run, is }. */
export const STOPS = [
  { at: () => [$("j-input")], title: "Ask here", text: "Type a question, or something to do, and press Return. “Remind me at 4:30 to call Dana” works as well as “What's the capital of Peru?”" },
  { at: () => [$("j-wake")], title: "Hands-free", text: "Turn this on and just talk. Start with the name: “Hey Jarvis, what time is it?” Anything without the name is ignored. To interrupt, say “Stop”.",
    do: { words: "Turn it on now", done: "It's on", is: () => now.handsFree, run: () => { audio(); $("j-wake").click(); } } },
  { at: () => [$("j-mic")], title: "One question", text: "Click it and ask one question out loud. No name needed, and it stops listening when you're done." },
  { at: () => [$("jarvisAvatar"), $("j-orb"), $("j-state")], title: "What Jarvis is doing", text: "LISTENING: waiting for the name. HEARING YOU: somebody is talking. THINKING: working on it. SPEAKING: answering. What was heard appears just below." },
  { at: () => [$("avatarPick")], title: "How Jarvis looks", text: "An orb, a cube or a face. The small colored button changes the look and the color." },
  { at: () => [panel("history")], title: "History", text: "Everything you asked and every answer. You can search it." },
  { at: () => [panel("tools")], title: "Tools", text: "What Jarvis is connected to, such as your calendar or your lights, and what is still waiting to be set up." },
  { at: () => [panel("help"), settings()], get title() { return settings() ? "Help and Settings" : "Help"; }, get text() { return `Help has things to try, and this tour again.${settings() ? " Settings has the name, the AI model and the connections." : ""}${touch ? "" : " For any other button, rest the pointer on it."}`; } },
];

const LOOK = `
#tour { position: fixed; inset: 0; z-index: 2147483001; font-family: var(--text); }
#tour svg { position: absolute; inset: 0; width: 100%; height: 100%; }
#tour .dark { fill: rgba(2, 5, 8, .78); fill-rule: evenodd; }
#tour .ring { fill: none; stroke: var(--accent); stroke-width: 2; filter: drop-shadow(0 0 7px var(--accent)); }
#tour .card { position: absolute; box-sizing: border-box; width: min(340px, calc(100vw - 24px)); padding: 18px 18px 14px; color: var(--paper); background: #0d1319; border: 1px solid var(--rim); border-radius: 14px; box-shadow: 0 18px 50px #000a; outline: none; }
#tour:not(.calm) .card { transition: left .22s, top .22s; }
#tour h2 { margin: 0 0 7px; font-size: 17px; line-height: 1.3; } #tour p { margin: 0; font-size: 14.5px; line-height: 1.5; color: #c9d5ce; }
#tour .do { display: block; width: 100%; margin-top: 13px; }
#tour .row { display: flex; align-items: center; gap: 8px; margin-top: 15px; } #tour .count { flex: 1; font-size: 12.5px; color: #8fa098; }
#tour button { min-height: 34px; padding: 6px 13px; font: 600 13.5px var(--text); color: var(--paper); background: var(--button); border: 1px solid var(--edge-2); border-radius: 9px; cursor: pointer; }
#tour .next, #tour .do:not(:disabled) { color: var(--on-accent); background: var(--accent); border-color: var(--accent); } #tour .do:disabled { opacity: .75; cursor: default; }
#tour button:focus-visible { outline: 2px solid #fff; outline-offset: 2px; }`;

const box = (e) => {
  if (!e || !e.isConnected) return null;
  const r = e.getBoundingClientRect(), look = getComputedStyle(e);
  if (r.width < 4 || r.height < 4 || look.visibility === "hidden" || look.display === "none" || +look.opacity < .1) return null;
  if (r.right <= 0 || r.bottom <= 0 || r.left >= innerWidth || r.top >= innerHeight) return null;
  return { l: Math.max(2, r.left - ROOM), t: Math.max(2, r.top - ROOM), r: Math.min(innerWidth - 2, r.right + ROOM), b: Math.min(innerHeight - 2, r.bottom + ROOM) };
};
/** What of a stop can be seen. Two that touch are one: a hole over a hole would be dark again. */
const lit = (stop) => stop.at().map(box).filter(Boolean).reduce((all, b) => {
  const near = all.filter((a) => a.l <= b.r && b.l <= a.r && a.t <= b.b && b.t <= a.b);
  return [...all.filter((a) => !near.includes(a)), near.reduce((x, a) => ({ l: Math.min(x.l, a.l), t: Math.min(x.t, a.t), r: Math.max(x.r, a.r), b: Math.max(x.b, a.b) }), b)];
}, []);
/** Where the card goes: below, above, left or right of what is lit, the first that has the room; else in a corner that leaves it free. */
export function beside(l, w, h, W, H) {
  const all = { l: Math.min(...l.map((x) => x.l)), t: Math.min(...l.map((x) => x.t)), r: Math.max(...l.map((x) => x.r)), b: Math.max(...l.map((x) => x.b)) };
  const keep = (v, most) => Math.max(EDGE, Math.min(v, most - EDGE)), x = keep((all.l + all.r - w) / 2, W - w), y = keep((all.t + all.b - h) / 2, H - h);
  const places = [[x, all.b + GAP], [x, all.t - GAP - h], [all.l - GAP - w, y], [all.r + GAP, y]];
  const fits = places.find(([px, py]) => px >= EDGE && py >= EDGE && px + w <= W - EDGE && py + h <= H - EDGE);
  const right = Math.max(EDGE, W - w - EDGE), low = Math.max(EDGE, H - h - EDGE), clear = ([px, py]) => !l.some((b) => px < b.r && b.l < px + w && py < b.b && b.t < py + h);
  const corners = [[EDGE, EDGE], [right, EDGE], [EDGE, low], [right, low]];
  return fits || corners.find(clear) || corners[((all.l + all.r) / 2 > W / 2 ? 0 : 1) + ((all.t + all.b) / 2 > H / 2 ? 0 : 2)];
}
const hole = (b) => { const r = Math.min(14, (b.r - b.l) / 2, (b.b - b.t) / 2), a = `a${r} ${r} 0 0 1`; return `M${b.l + r} ${b.t}H${b.r - r}${a} ${r} ${r}V${b.b - r}${a} ${-r} ${r}H${b.l + r}${a} ${-r} ${-r}V${b.t + r}${a} ${r} ${-r}Z`; };

let open = null;
const who = () => window.KG?.person?.() || "", key = () => `jarvis-tour:${who()}`;
export function end() {
  if (!open) return;
  kept.set(key(), "seen");
  clearInterval(open.watch); removeEventListener("keydown", open.keys, true); removeEventListener("resize", open.place);
  open.root.remove();
  const back = open.back; open = null;
  try { back?.focus?.({ preventScroll: true }); } catch { /* it is gone */ }
}
export function start() {
  if (open) return true;
  const stops = STOPS.filter((s) => lit(s).length);
  if (!stops.length) return false;
  if (!$("tourLook")) document.head.append(el("style", { id: "tourLook", textContent: LOOK }));
  const NS = "http://www.w3.org/2000/svg", svg = document.createElementNS(NS, "svg"), dark = document.createElementNS(NS, "path"), ring = document.createElementNS(NS, "path");
  dark.setAttribute("class", "dark"); ring.setAttribute("class", "ring"); svg.setAttribute("aria-hidden", "true"); svg.append(dark, ring);
  const title = el("h2", { id: "tourTitle" }), text = el("p", { id: "tourText" }), count = el("span", { className: "count" });
  const button = (className, textContent, onclick) => el("button", { type: "button", className, textContent, onclick });
  const doing = button("do", "", () => { stops[at].do.run(); setTimeout(paint, 150); });
  const skip = button("skip", "Skip", end), back = button("back", "Back", () => go(at - 1)), next = button("next", "Next", () => go(at + 1));
  const card = el("div", { className: "card", tabIndex: -1 }, title, text, doing, el("div", { className: "row" }, count, skip, back, next));
  const root = el("div", { id: "tour", className: calm.matches ? "calm" : "" }, card); root.prepend(svg);
  for (const [k, v] of Object.entries({ role: "dialog", "aria-modal": "true", "aria-labelledby": "tourTitle", "aria-describedby": "tourText" })) root.setAttribute(k, v);
  let at = 0;
  const words = (e, t) => { e.dataset.said = t; e.textContent = t; if (isForeign(t)) translate(t).then((x) => { if (e.dataset.said === t) e.textContent = x; }, () => {}); };
  const place = () => {
    const l = lit(stops[at]), outside = `M0 0H${innerWidth}V${innerHeight}H0Z`, shape = l.map(hole).join("");
    dark.setAttribute("d", outside + shape); ring.setAttribute("d", shape);
    const w = card.offsetWidth, h = card.offsetHeight, [x, y] = l.length ? beside(l, w, h, innerWidth, innerHeight) : [(innerWidth - w) / 2, (innerHeight - h) / 2];
    card.style.left = `${Math.round(x)}px`; card.style.top = `${Math.round(y)}px`;
  };
  const paint = () => {
    if (!open) return;
    const it = stops[at].do;
    doing.style.display = it ? "" : "none";
    if (it) { const on = it.is(); doing.disabled = on; words(doing, on ? it.done : it.words); }
  };
  function go(to) {
    if (to >= stops.length) return end();
    at = Math.max(0, to);
    const s = stops[at], last = at === stops.length - 1;
    words(title, s.title); words(text, s.text); words(next, last ? "Done" : "Next"); words(back, "Back"); words(skip, "Skip");
    count.textContent = `${at + 1} / ${stops.length}`;
    back.style.display = at ? "" : "none"; skip.style.display = last ? "none" : "";
    paint(); place(); next.focus({ preventScroll: true });
    return undefined;
  }
  const keys = (e) => {                                                   // nothing underneath hears a key meanwhile
    e.stopImmediatePropagation();
    if (e.key === "Escape") { e.preventDefault(); end(); } else if (e.key === "ArrowRight") go(at + 1); else if (e.key === "ArrowLeft") go(at - 1);
    else if (e.key === "Tab") {
      e.preventDefault();
      const all = [...card.querySelectorAll("button")].filter((b) => !b.disabled && b.style.display !== "none"), i = all.indexOf(document.activeElement);
      all[(i + (e.shiftKey ? -1 : 1) + all.length) % all.length].focus();
    }
  };
  open = { root, keys, place, back: document.activeElement, watch: setInterval(() => { place(); paint(); }, 300) };              // the page moves its parts about, and the button may be pressed by voice
  addEventListener("keydown", keys, true); addEventListener("resize", place);
  document.body.append(root); go(0);
  return true;
}
window.__tour = { start, end, open: () => !!open, stops: () => STOPS.map((s) => [s.title, lit(s).length]) };

// ---------------------------------------------------------------- asked for
const ASKED = /^\s*(?:(?:hey |ok(?:ay)? )?jarvis[,\s]+)?(?:please )?(?:(?:can you )?(?:show|walk) me (?:around|through (?:the )?(?:page|buttons|app|screen))|(?:give me (?:a|the)|start the|show me the|take the) (?:guided )?tour(?: again)?|what do (?:all )?(?:the|these|those) buttons do)\s*(?:again|please)?[\s.!?]*$/i;
(window.__jarvisRoutes ||= []).unshift({ name: "tour", re: ASKED, handler: async () => { window.JarvisPanels?.close?.(); start(); } });

// ---------------------------------------------------------------- by itself, the first time
const quiet = () => !document.hidden && !now.busy && !now.speaking && !now.hearing && !now.talking && !now.handsFree && !home()?.viewing && !$("whoDialog")?.classList.contains("show") && !$("jpanel")?.classList.contains("show")
  && !/\b(?:(?:fable|lab|bench|film)-open|holo-on)\b/.test(document.body.className) && !document.querySelector("#wk-shelf.on") && !document.activeElement?.value;          // nobody is in the middle of something
let still = 0;
const first = navigator.webdriver && !window.__tourAnyway ? 0 : setInterval(() => {                       // a page that is driven by a test is not shown around
  if (who() && kept.get(key())) return clearInterval(first);
  still = window.__jarvis && who() && quiet() ? still + 1 : 0;
  if (still >= 4) { clearInterval(first); start(); }
  return undefined;
}, 500);
