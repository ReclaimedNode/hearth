// faces.js: which Jarvis this person sees. Eight faces to pick from (2.1.0); the choice is kept on the server for that person, and a
// woman's face speaks with a woman's voice (faces_link.py). Written for this project (2.0.0).
//
//   eyes.js draws the cube and the face; it asks here for the film to draw (media) and tells us when the view changes (shown).
//   The pictures, films and mouth positions are in /faces, listed in /faces/faces.json.
//   window.__faces = {ready, media, pick, shown, current, onpick}      current().voice: "man" or "woman" once a face was picked (mouth.js: the browser's own voice)
let faces = [], mine = { show: null, face: "glass-man", chosen: false }, J = null;
const byId = (id) => faces.find((f) => f.id === id) || faces[0];
const send = (what) => fetch("/api/face", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(what) }).then((r) => (r.ok ? r.json() : null)).catch(() => null);

const ready = (async () => {
  while (!window.KG || !document.body) await new Promise((ok) => setTimeout(ok, 50));
  const d = await fetch("/api/face").then((r) => (r.ok ? r.json() : null)).catch(() => null);
  faces = (d && d.faces) || await fetch("/faces/faces.json").then((r) => r.json()).catch(() => []);
  if (d) mine = { show: d.set ? d.show : null, face: d.face, chosen: d.chosen };
  mark();
  return { ...mine };
})();

/** The film of the chosen face (or its picture, when films won't play) and where its mouth is, as parts of the width and height. */
const films = {};
async function media() {
  await ready;
  const f = byId(mine.face) || { id: "glass-man", mouth: [.502, .663], eyes: [.348, .641, .421] };
  const video = Object.assign(document.createElement("video"), { muted: true, playsInline: true, loop: true });
  // as a whole file: what a <video> fetches by itself, in pieces, the browser doesn't keep, and it came anew at every visit
  films[f.id] ||= fetch(`/faces/${f.id}.mp4`).then((r) => (r.ok ? r.blob() : Promise.reject(r.status))).then((b) => URL.createObjectURL(b));
  films[f.id].then((at) => { video.src = at; }, () => { delete films[f.id]; video.onerror?.(); });
  const plays = await new Promise((ok) => { video.onloadeddata = () => ok(true); video.onerror = () => ok(false); setTimeout(ok, 4000, false); });
  const still = plays ? null : await fetch(`/faces/${f.id}.jpg`).then((r) => r.blob()).then(createImageBitmap).catch(() => null);
  if (plays) video.play().catch(() => {});
  return { id: f.id, video: plays ? video : null, still, anchors: { mouth: { x: f.mouth[0], y: f.mouth[1], rx: .105, ry: .042 }, eyes: { lx: f.eyes[0], rx: f.eyes[1], y: f.eyes[2], r: .05 } } };
}
/** Pick a face. It is saved first, so that what Jarvis says next is already in the right voice. */
async function pick(id, quiet) {
  await ready;
  const f = faces.find((x) => x.id === id); if (!f) return false;
  const now = await send({ face: id });
  if (!now) { if (!quiet && J) await J.say("I couldn't save that, sir."); return false; }
  mine.face = id; mine.chosen = true; mark();
  if (window.__faces.onpick) await window.__faces.onpick(quiet);
  if (!quiet && J) await J.say("How do I look, sir?");
  return true;
}
const shown = (show) => { if (show !== mine.show) { mine.show = show; send({ show }); } };       // orb, cube or face, when the person asked for it

function mark() {
  document.querySelectorAll("#facePick button").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.face === mine.face)));
  const badge = document.querySelector(".brandrow img"); if (badge && mine.chosen) badge.src = `/faces/${mine.face}.jpg`;
}
/** The pictures, at the top of the card behind the coloured button beside ORB, CUBE and FACE. */
function panel(card) {
  const css = document.createElement("style");
  css.textContent = `#orbStyle #facePick{display:grid;grid-template-columns:repeat(4,1fr);gap:7px} #facePick button{padding:0;border:2px solid transparent;border-radius:10px;overflow:hidden;background:#000;cursor:pointer;aspect-ratio:1}
    #facePick img{display:block;width:100%;height:100%;object-fit:cover;object-position:50% 22%} #facePick button[aria-pressed=true]{border-color:#dfeaf2}`;
  const title = Object.assign(document.createElement("p"), { textContent: "Face" }), grid = Object.assign(document.createElement("div"), { id: "facePick" });
  for (const f of faces) {
    const b = Object.assign(document.createElement("button"), { type: "button", title: f.name, onclick: () => pick(f.id) }), i = Object.assign(new Image(), { src: `/faces/${f.id}.jpg`, alt: f.name, loading: "lazy" });
    b.dataset.face = f.id; b.append(i); grid.append(b);
  }
  document.head.append(css); card.prepend(title, grid); mark();
}
function voice() {
  const LEAD = "^\\s*(?:(?:ok(?:ay)?|hey|please|jarvis|can you|could you)[,!]?\\s+)*", END = "\\s*(?:please)?\\s*[.!?]*\\s*$";
  const WHO = "(man|woman|lady|guy|male|female)", style = () => mine.face.split("-")[0];
  const kind = (w) => (/^(?:man|guy|male)$/i.test(w) ? "man" : "woman");
  (window.__jarvisRoutes = window.__jarvisRoutes || []).unshift(
    { name: "face", re: new RegExp(LEAD + "(?:use|be|become|show(?: me)?|pick|switch to|change to|change (?:your )?face to|turn into)\\s+(?:the\\s+|a\\s+)?(glass|crystal|purple|blue|circuit|terminal|green|retro)\\s+" + WHO + "(?:'s)?(?:\\s+face)?" + END, "i"),
      handler: (q, m) => pick((/blue|circuit/i.test(m[1]) ? m[1].toLowerCase() : /terminal|green|retro/i.test(m[1]) ? "terminal" : "glass") + "-" + kind(m[2])) },
    { name: "face", re: new RegExp(LEAD + "(?:be|become|sound like|look like|use|switch to|change to)\\s+(?:a|the)\\s+" + WHO + "(?:'s)?(?:\\s+(?:face|voice))?" + END, "i"), handler: (q, m) => pick(style() + "-" + kind(m[1])) });
}
window.__faces = { ready, media, pick, shown, current: () => ({ ...mine, voice: mine.chosen ? byId(mine.face)?.voice || null : null }), onpick: null };
ready.then(() => {
  const wait = setInterval(() => {
    const card = document.getElementById("orbStyle"); J = window.__jarvis; if (!card || !J) return;
    clearInterval(wait); panel(card); voice();
  }, 150);
});
