// holo.js: gesture control. The HOLO button (or "holo on") opens the camera, finds the hands in its picture and passes them to whoever works with
// hands in the room that is open: the galaxy (galaxyhands.js), or a build in the Workshop (holostage.js). Written for this project.
//
// Off, it does nothing at all. On, the picture stays in this page: what leaves it are numbers about the gestures, to this server (/holo/diag), so that
// "it didn't react" can be looked into afterwards.
//
// Its words are "holo" and "gestures", never "hands": those belong to the computer takeover, whose emergency stop is "hands off".
import { closeCamera, openCamera, whyNot } from "/v8/camera.js";
import { GalaxyHands, TAP, TWICE_MS, paint, paintNumbers } from "/v8/galaxyhands.js";
import { PINCH, isHand, madeUpHand, measure, nearness, onPage, realHands, whoIsWho } from "/v8/handshape.js";
import { HandTracker, SURE } from "/v8/handtracker.js";
import { phrases } from "/v8/phrases.js";

const BRIDGE_MS = 240;                                // a hand the finder misses for a moment stays where it was for so long
const GONE_MS = 280;                                  // no pictures at all for so long: nobody's hands are there
const GALAXY = 0, STAGE = 1, ELSEWHERE = 2;           // the rooms
const clock = () => performance.now(), quietly = (work, other) => { try { return work(); } catch { return other; } };
const speak = (line) => quietly(() => window.__jarvis.voice(line));
const workshop = () => window.__holoStage, onStage = () => quietly(() => workshop().active(), false);

/* ---------------------------------------------------------------- the diary */
const diary = {
  events: [], unsent: 0, sentAt: 0,
  note(ev, more = {}) { this.events.push({ t: Math.round(clock()), ev, ...more }); this.events.splice(0, this.events.length - 160); this.unsent = Math.min(160, this.unsent + 1); },
  send() {
    const now = clock();
    if (!holo.on || (!this.unsent && now - this.sentAt < 6000)) return;                // every six seconds even if nothing happened: that is worth knowing too
    const events = this.unsent ? this.events.slice(-this.unsent) : [];
    this.unsent = 0; this.sentAt = now;
    fetch("/holo/diag", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ events, tracker: numbers(),
      gates: { in: PINCH.shut, out: PINCH.open, tight: PINCH.inFist, dbl: TWICE_MS, tap: TAP.ms } }) }).catch(() => {});
  },
};
const count = { pictures: 0, withHand: 0, bridged: 0, back: 0, lost: 0, since: 0, perSecond: 0, thisSecond: 0, second: 0 };
const light = { value: 0, at: 0, canvas: null };      // how bright the picture is, 0 to 255: a dark room explains a lot
const numbers = () => ({ fps: count.perSecond, det: +tracker.det.toFixed(1), lat: +tracker.lat.toFixed(1), worker: tracker.inWorker, luma: light.value, dark: light.value < 62, ...SURE, coast: BRIDGE_MS,
  frames: count.pictures, withHand: count.withHand, coasted: count.bridged, bridged: count.back, drops: count.lost, secs: Math.round((clock() - count.since) / 1000),
  cam: picture.videoWidth ? `${picture.videoWidth}x${picture.videoHeight}` : "", room: holo.room, stage: quietly(() => workshop().note(), "") || "" });
function measureLight(now) {
  if (now - light.at < 1000) return;
  light.at = now;
  const c = (light.canvas ||= Object.assign(document.createElement("canvas"), { width: 32, height: 18 })), g = c.getContext("2d", { willReadFrequently: true });
  g.drawImage(picture, 0, 0, 32, 18);
  const { data } = g.getImageData(0, 0, 32, 18);
  let sum = 0;
  for (let i = 0; i < data.length; i += 4) sum += 0.299 * data[i] + 0.587 * data[i + 1] + 0.114 * data[i + 2];
  light.value = Math.round(sum / (data.length / 4));
}

/* ---------------------------------------------------------------- from pictures to hands */
const known = [null, null];                           // the hands that are there: { lm, palm, frames, seenAt (by the camera), at, bridging }
const galaxy = new GalaxyHands((what, more) => diary.note(what, more));
const tracker = new HandTracker(found, () => diary.note("worker-lost"));

function found(result, now) {
  if (!holo.on) return;
  if (now - count.second > 1000) { count.perSecond = Math.round((count.thisSecond * 1000) / (now - count.second)); count.thisSecond = 0; count.second = now; }
  count.thisSecond++; count.pictures++;
  const aspect = (picture.videoWidth || 16) / (picture.videoHeight || 9);
  // (its "handedness" says how sure it is about left or right, not about the hand: a palm seen from the front often gets little more than half)
  const all = (result.landmarks || []).map((lm, i) => {
    const world = result.worldLandmarks?.[i];
    lm.sc = world?.length >= 21 && isHand(lm) ? nearness(lm, world, aspect) : 0;                                     // holostage.js: how far the hand reaches in
    return { lm, sure: result.handednesses?.[i]?.[0]?.score ?? 1 };
  });
  const pair = whoIsWho(realHands(all, known.every((k) => k?.frames > 4)).map((h) => h.lm), known);
  enter(onStage() ? STAGE : document.body.classList.contains("fable-flat") ? ELSEWHERE : GALAXY);
  pair.forEach((lm, i) => { pair[i] = bridge(i, lm, now); });
  if (pair[0] || pair[1]) count.withHand++;
  if (holo.room === GALAXY) galaxy.frame(pair, now);
  if (holo.room === STAGE) workshop().ingest(pair, now, known.map((k) => !!k?.bridging));
}
/** A hand's points, or for a moment those it had last: one missed picture must not let go of what the hand holds. */
function bridge(i, lm, now) {
  const k = known[i];
  if (lm) { if (k?.bridging) count.back++; known[i] = { lm, palm: measure(lm).palm, frames: (k?.frames || 0) + 1, seenAt: now, at: now, bridging: false }; return lm; }
  if (!k) return null;
  if (now - k.seenAt < BRIDGE_MS) { Object.assign(k, { at: now, bridging: true, frames: k.frames + 1 }); count.bridged++; return k.lm; }
  known[i] = null; count.lost++;
  return null;
}
/** Another room: nothing the hands held is taken along. */
function enter(room) {
  if (room === holo.room) return;
  holo.room = room;
  galaxy.letAllGo(); known.fill(null);
  sheet.style.visibility = room === GALAXY ? "visible" : "hidden";
}

/* ---------------------------------------------------------------- on and off */
const holo = {
  on: false, turn: 0, room: GALAXY, stream: null, spinning: null,            // turn: switching it off while it still starts makes the start give up

  async start() {
    if (this.on) return;
    this.on = true;
    const turn = ++this.turn, gaveUp = () => turn !== this.turn;
    draw("…");
    let stream = null;
    try {
      await tracker.start();
      if (gaveUp()) return;
      stream = await openCamera({ width: { ideal: 1280 }, height: { ideal: 720 }, frameRate: { ideal: 60 } });       // more points on a hand: a steadier finger
      if (gaveUp()) { closeCamera(stream); return; }
      picture.srcObject = this.stream = stream;
      await picture.play();
      if (gaveUp()) return;
    } catch (e) {
      closeCamera(stream);
      if (gaveUp()) return;
      console.warn("[holo] gesture control stays off", e);
      this.on = false; this.letGo(); draw("off");
      quietly(() => workshop().sync());
      speak(tracker.ready ? whyNot(e) : "I can't find hands in a picture here, sir: the tracker didn't start.");
      return;
    }
    Object.assign(count, { pictures: 0, withHand: 0, bridged: 0, back: 0, lost: 0, since: clock() });
    this.holdStill(true);
    enter(onStage() ? STAGE : GALAXY);
    document.body.classList.add("holo-on"); draw("gestures", true);
    speak("Gesture control is on, sir. I'm watching your hands.");
    quietly(() => workshop().sync(true));
    this.loop(turn);
  },
  stop() {
    if (!this.on) return;
    this.on = false; this.turn++;
    tracker.stop(); this.letGo(); this.holdStill(false);
    galaxy.letAllGo(); known.fill(null); this.room = GALAXY; sheet.style.visibility = "visible";
    pen.clearRect(0, 0, innerWidth, innerHeight);
    document.body.classList.remove("holo-on"); draw("off");
    quietly(() => workshop().off());
    speak("Gesture control is off, sir.");
  },
  letGo() { closeCamera(this.stream); this.stream = null; picture.srcObject = null; },
  /** A galaxy that turns by itself can't be aimed at. */
  holdStill(still) {
    quietly(() => {
      const controls = window.__os.Graph.controls();
      if (still) { this.spinning = controls.autoRotate; controls.autoRotate = false; } else if (this.spinning !== null) { controls.autoRotate = this.spinning; this.spinning = null; }
    });
  },
  loop(turn) {
    if (turn !== this.turn) return;
    requestAnimationFrame(() => this.loop(turn));                                         // first of all, so that nothing that goes wrong below ends it
    const now = clock();
    quietly(() => measureLight(now));
    tracker.look(picture, now);
    known.forEach((k, i) => { if (k && now - k.at > GONE_MS) { known[i] = null; galaxy.lose(i); } });
    if (this.room === GALAXY) quietly(() => show(now));
  },
};
function show(now) {
  pen.clearRect(0, 0, innerWidth, innerHeight);
  paint(pen, galaxy, now);
  if (debug) paintNumbers(pen, galaxy, diary.events, now);
}

/* ---------------------------------------------------------------- the button, the sheet over the galaxy, the small picture, the list */
const debug = new URLSearchParams(location.search).has("holodebug");
const style = document.createElement("style");
style.textContent = `
#holoChip { position: fixed; z-index: 60; right: 34px; top: calc(46% + 280px); box-sizing: border-box; width: 204px; display: flex; justify-content: space-between; align-items: center; padding: 9px 14px; border: 1px solid #40e0ff47; border-radius: 12px;
  background: #081014c7; backdrop-filter: blur(8px); color: #9adbe8; font: 11px ui-monospace, Menlo, monospace; letter-spacing: .14em; cursor: pointer; user-select: none; transition: color .25s, border-color .25s; }
#holoChip::after { content: attr(data-state); color: #5a7d8a; letter-spacing: .1em; }
#holoChip.on { border-color: #40e0ffcc; color: #40e0ff; } #holoChip.on::after { color: #7dffd9; }
#holoCv, #holoPip, #holoLegend { display: none; position: fixed; }
.holo-on :is(#holoCv, #holoPip, #holoLegend) { display: block; }
#holoCv { z-index: 55; inset: 0; width: 100%; height: 100%; pointer-events: none; }
#holoPip { z-index: 56; right: 18px; bottom: 58px; width: 172px; transform: scaleX(-1); opacity: .85; border: 1px solid #40e0ff59; border-radius: 10px; box-shadow: 0 8px 30px #00000080; }
#holoLegend { z-index: 56; right: 200px; bottom: 58px; padding: 8px 14px; border: 1px solid #40e0ff47; border-radius: 12px; background: #080e12c7; color: #9adbe8; font: 11px/1.6 ui-monospace, Menlo, monospace; pointer-events: none; }
#holoLegend dl { display: grid; grid-template-columns: repeat(2, auto auto); gap: 0 14px; margin: 0; } #holoLegend dt { color: #40e0ff; } #holoLegend dd { margin: 0; }
.fable-open #holoPip { z-index: 62; right: 22px; bottom: 20px; width: 210px; opacity: .92; }
body.fable-open #holoLegend { display: none; }
@media (max-width: 900px) { #holoLegend { display: none !important; } #holoPip { width: 112px; } }
`;
const LIST = [["pinch a note", "fly there"], ["pinch the sky, move", "turn the galaxy"], ["pinch twice", "its card"], ["pinch a note, move", "turn around it"], ["open hand, then fist", "pull a note closer"], ["pinch with both", "zoom and turn"],
  ["point and wait", "what belongs to it"], ["fist, and move", "slide along"], ["push the palm", "step back"], ["peace sign or clap", "start again"]];
const make = (tag, props, ...inside) => { const el = Object.assign(document.createElement(tag), props); el.append(...inside); return el; };
const chip = make("div", { id: "holoChip", title: "Steer with your bare hands. The camera's picture stays in this page.", onclick: () => (holo.on ? holo.stop() : holo.start()) }, "HOLO");
const sheet = make("canvas", { id: "holoCv" }), pen = sheet.getContext("2d"), picture = make("video", { id: "holoPip", muted: true, playsInline: true });
const list = make("dl", {}, ...LIST.flatMap(([how, what]) => [make("dt", {}, how), make("dd", {}, what)]));
function draw(state, on = state !== "off") { chip.dataset.state = state; chip.classList.toggle("on", on); }
function fit() { const k = devicePixelRatio || 1; sheet.width = innerWidth * k; sheet.height = innerHeight * k; pen.setTransform(k, 0, 0, k, 0, 0); }
draw("off"); fit(); addEventListener("resize", fit);
document.head.append(style); document.body.append(chip, sheet, picture, make("div", { id: "holoLegend" }, list));
addEventListener("pagehide", () => holo.letGo());                                         // a camera that stays taken can't be opened by the next page
setInterval(() => diary.send(), 1500);

/* ---------------------------------------------------------------- the sentences */
const { only } = phrases({ it: "holo|gesture~s|gesture mode" });
const ROUTES = [["on", only("<it> (on|up|mode)?", "turn on <it>", "turn <it> on"), () => holo.start()], ["off", only("<it> (off|down|away)", "turn off <it>", "turn <it> off"), () => holo.stop()]];
(window.__jarvisRoutes ||= []).push(...ROUTES.map(([name, means, handler]) => ({ name: `holo:${name}`, handler, re: { test: (q) => !!means(q), exec: (q) => (means(q) ? [q] : null), [Symbol.match]: (q) => (means(q) ? [q] : null) } })));

window.__holoG = {
  isOn: () => holo.on, enable: () => holo.start(), disable: () => holo.stop(),
  handMetrics: measure, px: onPage, log: (what, more) => diary.note(what, more), tracker: numbers,                   // for holostage.js
  // for tests: made-up hands, no camera
  synthHand: madeUpHand, galaxy, paint: () => { document.body.classList.add("holo-on"); show(clock()); }, frame: (pair, now = clock()) => galaxy.frame(pair, now), events: () => [...diary.events],
};
