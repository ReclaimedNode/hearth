// What the parts of the assistant's page share: how things stand, the status line, the orb's place and mood, the answer above the box, and requests to the server.
// Written for this project. mouth.js speaks, ear.js listens, sharing.js sees the screen, cards.js and brains.js keep the cards and the pills, doings.js does things,
// talk.js brings a sentence to the right one of them.
import { fit, pieces, shown } from "/v8/wording.js";

export const $ = (id) => document.getElementById(id);
export function el(tag, props = {}, ...inside) {
  const { style, data, ...rest } = props, e = Object.assign(document.createElement(tag), rest);
  Object.assign(e.style, style); Object.assign(e.dataset, data);
  e.append(...inside.filter((x) => x != null && x !== false));
  return e;
}
export const kept = {
  get(key) { try { return localStorage.getItem(key); } catch { return null; } },
  set(key, value) { try { if (value == null) localStorage.removeItem(key); else localStorage.setItem(key, value); } catch { /* a private window: only for now */ } },
};

/** How things stand. Changed with set(), so that the orb always shows it. */
export const now = {
  busy: false, thinking: false,                                           // a request is being worked on; ... and it came from a person
  speaking: false,                                                        // the voice can be heard (or was paused in the middle of a line)
  heard: "", heardIn: "",                                                 // what the microphone took for the question that is asked next, in quotes; and the whole of it
  hearing: false,                                                         // somebody is talking right now, and the microphone is taking it down
  handsFree: false, talking: false, expecting: false,                     // the ear is open; push-to-talk is on; the next sentence needs no name in front of it
  strict: kept.get("jarvis-strict") !== "0", converse: false,             // only by its name, unless somebody chose "relaxed mode" (2.5.2); a conversation without any names at all
  sharing: () => false,                                                    // whether a screen can be seen (sharing.js)
  answer: "", links: [], waiting: null,                                   // the last answer (to be read aloud), the links in it, { kind, id | task }: what a "yes" would do
};
const MOODS = { speak: ["SPEAKING", "#7dffd9"], think: ["THINKING", "#ffd06a"], hear: ["HEARING YOU", "#b8ffe2"], listen: ["LISTENING", "#34d399"], idle: ["ONLINE", "#5a6b62"] };
export const mood = () => (now.speaking ? "speak" : now.thinking ? "think" : now.hearing ? "hear" : now.handsFree || now.talking || now.expecting ? "listen" : "idle");
export function set(changes) {
  Object.assign(now, changes);
  const is = mood(), [word, color] = MOODS[is];
  $("j-orb").className = `is-${is}${$("j-orb").classList.contains("held") ? " held" : ""}`;          // orb.js draws it
  $("j-state-txt").textContent = word;
  $("j-state").style.color = color;
  $("j-state").classList.toggle("pulse", is === "speak" || is === "think" || is === "hear" || is === "listen");
}

// ---------------------------------------------------------------- requests
/** POST, JSON both ways. Nothing may hang for ever: after ms it is given up. */
export async function post(path, body = {}, ms = 35000) {
  const stop = new AbortController(), timer = setTimeout(() => stop.abort(), ms);
  try {
    const r = await fetch(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body), signal: stop.signal });
    const d = await r.json();
    for (const text of [d?.answer, d?.line]) if (text && typeof text === "string") native.add(text);
    return d;
  } finally { clearTimeout(timer); }
}
export const get = (path) => fetch(path, { cache: "no-store" }).then((r) => (r.ok ? r.json() : null)).catch(() => null);

// ---------------------------------------------------------------- the language. The brain answers in the one that was chosen (language.js); the page's own lines are translated by the server, once each.
const native = new Set(), translated = new Map();
const key = (text) => `${window.__jarvisLang}|${text}`;
export const isForeign = (text) => !!window.__jarvisLang && !native.has(text) && /[a-z]{3}/i.test(text);
export function translate(text) {
  const k = key(text);
  if (!translated.has(k)) {
    if (native.size > 300) native.clear();
    const line = { text: null, soon: post("/xlate", { text }, 20000).then((d) => (typeof d?.text === "string" && d.text) || text, () => text) };
    translated.set(k, line);
    line.soon.then((t) => { if (t === text) translated.delete(k); else { line.text = t; native.add(t); } });          // not translated: another time perhaps
  }
  return translated.get(k).soon;
}

// ---------------------------------------------------------------- the form of address
let word = "sir";
export const own = (line) => fit(line, word);
get("/api/address").then((d) => { if (typeof d?.word === "string") { word = d.word; status($("j-status").textContent); } });

// ---------------------------------------------------------------- the line under the orb, and the answer
export function status(text = "") { $("j-status").textContent = own(text); $("j-status").style.cursor = ""; }

const bubble = $("j-answer"), STAYS = 5000;                               // ms after the last word was said
let fading = 0, onScreen = "";
export function show(text) {
  let line = own(text);
  window.__jarvisShownAt = Date.now();                                    // eyes.js looks for a smile or a frown just after an answer
  if (isForeign(line)) {
    const ready = translated.get(key(line))?.text, english = line;
    if (ready) line = ready; else translate(english).then((t) => { if (t !== english && onScreen === english) show(t); });
  }
  onScreen = line;
  bubble.replaceChildren(...pieces(shown(line)).map(({ text: t, href }) => (href ? el("a", { href, target: "_blank", rel: "noopener", textContent: t }) : t)));
  clearTimeout(fading);
  bubble.classList.remove("gone");
  bubble.style.display = "block";
}
export function hide() { bubble.style.display = "none"; }
/** Everything has been said: the answer stays a little, then makes room. */
export function letGo() {
  clearTimeout(fading);
  fading = setTimeout(() => {
    bubble.classList.add("gone");
    fading = setTimeout(hide, 650);
  }, STAYS);
}
export const answered = () => bubble.textContent;

// ---------------------------------------------------------------- the orb can be put anywhere; its two pills come along. A double click brings it home, a click is a hello.
(function place() {
  const orb = $("j-orb"), WHERE = "jarvis-orb-pos", near = 4;
  let at = { x: 0, y: 0 }, from = null;
  const move = () => {
    if (innerWidth > 300 && innerHeight > 300) {                          // a window without a size (hidden) says nothing about where it may be
      const middle = .46 * innerHeight, within = (v, least, most) => Math.max(least, Math.min(most, v));
      at = { x: within(at.x, 238 - innerWidth, 34), y: within(at.y, 110 - middle, innerHeight - middle - 110) };
    }
    orb.style.transform = `translate(${at.x}px, calc(${at.y}px - 50%))`;
    for (const pill of [$("j-state"), $("j-brain")]) pill.style.transform = `translate(${at.x}px, ${at.y}px)`;
  };
  try { const last = JSON.parse(kept.get(WHERE)); if (Number.isFinite(last?.x) && Number.isFinite(last.y)) { at = last; move(); } } catch { /* never moved */ }
  orb.addEventListener("pointerdown", (e) => {
    e.preventDefault();
    from = { x: e.clientX - at.x, y: e.clientY - at.y, startX: e.clientX, startY: e.clientY, moved: false };
    orb.classList.add("held");
    try { orb.setPointerCapture(e.pointerId); } catch { /* not a real pointer */ }
  });
  orb.addEventListener("pointermove", (e) => {
    if (!from) return;
    from.moved ||= Math.abs(e.clientX - from.startX) + Math.abs(e.clientY - from.startY) > near;
    at = { x: e.clientX - from.x, y: e.clientY - from.y };
    move();
  });
  const release = () => {
    if (!from) return;
    if (from.moved) kept.set(WHERE, JSON.stringify(at)); else window.__fx?.wake?.();
    from = null;
    orb.classList.remove("held");
  };
  for (const over of ["pointerup", "pointercancel"]) orb.addEventListener(over, release);
  orb.addEventListener("dblclick", () => { at = { x: 0, y: 0 }; kept.set(WHERE, null); move(); });
  addEventListener("resize", move);
})();
