// holostage.js: hands on a Workshop build. Written for this project (2.0.0).
//
// holo.js runs the camera and finds the hands. While a build is open it passes them here, frame by frame. This file works
// out what the hands are doing and tells the stage (a sandboxed frame) in plain numbers; no picture ever leaves holo.js.
//
//   pinch on nothing + move     turn the build            pinch on nothing + hold       zoom in (push forward: out)
//   pinch a lit part            pick it up                pinch it twice                see it up close, and hear about it
//   ... the other hand pinches  resize and spin the part  ... let go with a flick       it goes home
//   two pinches, move apart     pull the build apart      one fist, raise or lower      power, if the build runs
//   two open palms, held        hologram on or off        peace sign, held              everything back in place
//
// How it is put together:  Hand (one hand, steadied and measured)  ->  an Action (what is going on right now: Turn, Carry,
// Spread or Lever, each with start, move and end)  ->  tell(), the messages to the stage. Poses that need no pinch have to be
// held for a while (Held), so a hand passing by never sets anything off. All waiting is in milliseconds, never in frames.
"use strict";

const TUNE = {
  pinch: { shut: 0.30, open: 0.42, wide: 0.62, withFist: 0.18, shutFrames: 2, slipMs: 170 },       // how far thumb and finger are apart, in hand lengths; a slip shorter than slipMs is not a let-go
  reach: { full: 0.6, dead: 0.05, learnFrames: 6, forgetMs: 20000 },                               // a hand seen 60% bigger than at rest is all the way in
  drag: { start: 30, startWhileZooming: 80, jump: 120, x: 0.0046, y: 0.0036 },                     // screen pixels; radians per pixel
  zoom: { afterMs: 380, in: 0.6, out: 0.65, push: 0.28, back: 0.14 },
  twice: { holdMs: 950, stray: 70, gapMs: 1400, near: 150 },
  flick: { spread: 1.0, withinMs: 150 },
  both: { apart: 140, jump: 170 },
  resize: { apart: 90 },
  lever: { holdMs: 480, still: 38, lostMs: 220, travel: 0.44, dead: 14 },
  peace: { holdMs: 260, restMs: 2500 },
  palms: { holdMs: 1100, still: 46, restMs: 3000, afterGripMs: 1200, apart: 0.26, level: 0.16 },
};
const clamp = (v, lo, hi) => Math.min(hi, Math.max(lo, v));
const round = (v, places) => +v.toFixed(places);
const gap = (a, b) => Math.hypot(a.x - b.x, a.y - b.y);
const angle = (a, b) => Math.atan2(b.y - a.y, b.x - a.x);
const quiet = (f, other) => { try { return f(); } catch { return other; } };

const tracker = () => window.__holoG || null;
const build = () => { const c = quiet(() => window.__fable.current, null); return c && c.kind !== "page" && c.kind !== "team" ? c : null; };
const tell = (what, more = {}) => { const c = build(); if (c) quiet(() => c.host.cmd(what, more)); };
const note = (what, more) => quiet(() => tracker().log("stage:" + what, more));                    // the short diary behind GET /holo/diag
const speak = (line) => quiet(() => (window.__fable.speak || window.__jarvis.voice)(line));
const touched = () => quiet(() => window.__fable.handling());                                      // a finished picture steps aside

// ================================================================ one hand
/** Steady when the hand is still, quick when it moves: the 1 euro filter (Casiez, Roussel and Vogel, 2012). */
class Steady {
  constructor(v) { this.v = v; this.speed = 0; }
  static mix(hz, dt) { const k = 2 * Math.PI * hz * dt; return k / (1 + k); }
  next(raw, dt, speedNow) { this.v += (raw - this.v) * Steady.mix(1.6 + 0.011 * speedNow, dt); return this.v; }
  feel(raw, dt) { this.speed += ((raw - this.v) / dt - this.speed) * Steady.mix(2.5, dt); return this.speed; }
}
const rest = { true: 0, palm: 0, seenAt: -Infinity };            // how big a hand is at rest, for each way of measuring it

class Hand {
  constructor() {
    Object.assign(this, { frames: 0, at: 0, joints: null, depth: null, tips: null, palm: null, shape: null, spread: 9, reach: 0,
      size: 0, by: "", early: [], shutFor: 0, pinched: false, ended: false, slipAt: 0, wideFor: 0, closedAt: 0, began: false, resumed: false, spent: false });
  }
  get here() { return this.frames >= 3; }
  get slipping() { return this.pinched && this.slipAt > 0; }
  /** The hand has a pinch that nothing has claimed yet. */
  get free() { return this.pinched && !this.spent; }

  read(lm, now, carrying) {
    const t = tracker(), dt = this.at ? clamp((now - this.at) / 1000, 1 / 240, 0.2) : 1 / 30, wide = Math.abs(t.px({ x: 1, y: 0 }).x - t.px({ x: 0, y: 0 }).x) || innerWidth;
    this.at = now; this.frames++; this.shape = t.handMetrics(lm); this.palm = t.px(this.shape.palm);
    const flat = lm.map((p) => t.px(p));
    if (!this.joints) { this.joints = flat.map((p) => [new Steady(p.x), new Steady(p.y)]); this.depth = lm.map((p) => p.z || 0); }
    const out = [];
    flat.forEach((p, i) => {
      const [x, y] = this.joints[i], pace = Math.hypot(x.feel(p.x, dt), y.feel(p.y, dt));
      this.depth[i] += ((lm[i].z || 0) - this.depth[i]) * 0.45;
      out.push(round(x.next(p.x, dt, pace), 1), round(y.next(p.y, dt, pace), 1), round((this.depth[i] - this.depth[0]) * wide, 1));
    });
    this.tips = { x: (out[12] + out[24]) / 2, y: (out[13] + out[25]) / 2 };      // between the thumb (joint 4) and the first finger (joint 8)
    if (this.here) this.reach += (this.reached(lm, now, dt, carrying) - this.reach) * 0.3;
    this.pinch(lm, now);
    return { p: out, reach: round(this.reach, 3), pinch: this.pinched };
  }

  /** How far the hand has come toward the camera: how much bigger it looks than at rest. The resting size drops at once and grows very slowly. */
  reached(lm, now, dt, carrying) {
    const by = lm.sc > 0 ? "true" : this.by === "true" ? "" : "palm", seen = by === "true" ? lm.sc : by ? this.shape.span : 0;
    if (!seen) return this.reach;                                 // edge-on, nothing to measure: as it was
    if (by !== this.by) { this.by = by; this.size = seen; this.early = []; } else this.size += (seen - this.size) * 0.4;
    if (now - rest.seenAt > TUNE.reach.forgetMs) rest.true = rest.palm = 0;
    rest.seenAt = now;
    if (!rest[by]) {
      this.early.push(this.size);
      if (this.early.length < TUNE.reach.learnFrames) return 0;
      rest[by] = this.early.sort((a, b) => a - b)[this.early.length >> 1];
    }
    const drift = this.size - rest[by];
    if (drift > 0) rest[by] += drift * Math.min(0.05, dt * 0.01);
    else if (!carrying && this.size < rest[by] * 0.97) rest[by] += (this.size / 0.97 - rest[by]) * 0.2;       // (carrying: drawing back brings the part closer, so "at rest" stays put)
    const r = (this.size / rest[by] - 1) / TUNE.reach.full, past = Math.max(0, Math.abs(r) - TUNE.reach.dead);
    return clamp(Math.sign(r) * past, carrying ? -0.8 : -0.4, 1.2);
  }

  /** Thumb to finger, in hand lengths. A picture is wider than tall, which makes a hand on its side look open, so both ways of measuring count. */
  pinch(lm, now) {
    const T = TUNE.pinch, w = pictureShape(now), far = (a, b) => Math.hypot((lm[a].x - lm[b].x) * w, lm[a].y - lm[b].y);
    const s = this.spread = Math.min(this.shape.pinch, far(4, 8) / Math.max(1e-4, far(0, 9)));
    this.began = this.resumed = this.ended = false;
    if (!this.pinched) {
      const shut = s < (this.shape.fist ? T.withFist : T.shut);
      if (!shut) { if (s >= T.shut) this.shutFor = 0; return; }
      if (this.here && ++this.shutFor >= T.shutFrames) { this.pinched = this.began = true; this.closedAt = now; this.slipAt = this.wideFor = 0; }
      return;
    }
    if (s <= T.open) { this.resumed = this.slipAt > 0; this.slipAt = this.wideFor = 0; this.closedAt = now; return; }
    this.slipAt = this.slipAt || now; this.wideFor = s > T.wide ? this.wideFor + 1 : 0;
    if (this.wideFor >= 2 || now - this.slipAt > T.slipMs) { this.pinched = this.spent = false; this.ended = true; this.shutFor = 0; this.slipAt = 0; }
  }
}
let shapeNow = 16 / 9, shapeAt = -Infinity;
function pictureShape(now) {
  if (now - shapeAt > 1500) {
    shapeAt = now; const [w, h] = String(quiet(() => tracker().tracker().cam, "")).split("x").map(parseFloat);
    if (w > 0 && h > 0) shapeNow = clamp(w / h, 1, 2.4);
  }
  return shapeNow;
}
/** A pose that must be kept up, without wandering, before it counts. ok(points, now) is true once, when the time is up. */
class Held {
  constructor(ms, still) { this.ms = ms; this.still = still; this.drop(); }
  drop() { this.since = null; this.from = null; }
  ok(points, now) {
    if (this.since === null || (this.still && points.some((p, i) => gap(p, this.from[i]) > this.still))) { this.since = now; this.from = points.map((p) => ({ ...p })); return false; }
    return now - this.since > this.ms;
  }
}

// ================================================================ what the stage has told us
const fresh = () => ({ lit: false, label: "", about: "", held: null, apart: null, power: { has: false, level: 0, label: "Power" }, flow: { has: false, on: false }, sound: { has: false, on: true } });
let stage = fresh();
let hands = [new Hand(), new Hand()], action = null, flickBy = 0;
let lastTap = null, gripAt = -Infinity, clock = 0;                // lastTap: {label, at, palm}, the first half of a double pinch
let leverHold = [], peaceHold = [], palmsHold = null;
const spoke = { apart: -Infinity, power: -Infinity, level: -1, peace: -Infinity, holo: -Infinity };
function newPoses() { leverHold = [0, 1].map(() => new Held(TUNE.lever.holdMs, TUNE.lever.still)); peaceHold = [0, 1].map(() => new Held(TUNE.peace.holdMs)); palmsHold = new Held(TUNE.palms.holdMs, TUNE.palms.still); }
newPoses();

// ================================================================ the actions: at most one at a time
/** One pinch on nothing: moving turns the build, holding still zooms. */
class Turn {
  constructor(i, now) { this.i = i; this.at = now; this.last = this.from = { ...hands[i].tips }; this.how = "wait"; }
  move(now) {
    const h = hands[this.i], Z = TUNE.zoom, D = TUNE.drag, here = h.tips;
    if (h.slipping) return;
    if (h.resumed) this.last = { ...here };
    if (this.how !== "turn" && gap(here, this.from) > (this.how === "zoom" ? D.startWhileZooming : D.start)) { this.how = "turn"; this.last = { ...here }; }
    if (this.how === "turn") {
      const dx = here.x - this.last.x, dy = here.y - this.last.y, far = Math.hypot(dx, dy);
      if (far > D.jump) this.last = { ...here };                  // the camera lost the hand for a moment: carry on from here
      else if (Math.abs(dx) + Math.abs(dy) > 1.2) { tell("orbit", { dx: dx * D.x, dy: dy * D.y }); this.last = { ...here }; }
      return;
    }
    if (now - this.at <= Z.afterMs) return;
    if (this.how === "wait") { this.how = "zoom"; this.then = now; this.reach0 = h.reach; this.out = false; note("zoom"); }
    const push = h.reach - this.reach0; this.out = this.out ? push >= Z.back : push > Z.push;
    const secs = clamp((now - this.then) / 1000, 0, 0.1); this.then = now;
    tell("zoomBy", { k: round(Math.exp(secs * (this.out ? -Z.out : Z.in)), 5) });
  }
  end() { if (this.how !== "zoom") tell("orbit", { end: true }); }
}
/** One pinch on a lit part: it is in his fingers. The other hand may pinch too, to size and spin it. */
class Carry {
  constructor(i, now) { this.i = i; this.at = now; this.label = stage.label; this.palm = { ...hands[i].palm }; this.size = null; tell("hgrab", { on: true, hand: i }); }
  move(now, sure) {
    const mine = hands[this.i], other = hands[1 - this.i], far = other.here ? gap(mine.tips, other.tips) : 0, turn = other.here ? round(angle(mine.tips, other.tips), 4) : 0;
    const on = other.here && other.pinched && far > TUNE.resize.apart && (this.size || (sure && other.began && !other.spent));
    if (!on) { this.sizeEnd(); return; }
    if (!this.size) { this.size = { from: far, k: 1, before: 1, wait: false }; other.spent = true; tell("hsize", { begin: true, turn }); note("size-start"); return; }
    const s = this.size;
    if (mine.slipping || other.slipping) { s.wait = true; return; }
    if (s.wait) { s.wait = false; s.before *= s.k; s.from = far; tell("hsize", { begin: true, turn }); }         // carry on from the size it has now
    s.k = far / s.from; tell("hsize", { k: round(s.k, 4), turn });
  }
  sizeEnd() { if (!this.size) return; tell("hsize", { end: true }); note("size-end", { k: round(this.size.before * this.size.k, 2) }); this.size = null; }
  end(now) {
    this.sizeEnd(); tell("hgrab", { on: false });
    const palm = hands[this.i].palm || this.palm, hold = Math.round(now - this.at), moved = Math.round(gap(palm, this.palm)), T = TUNE.twice;      // (measured at the palm: the fingertips jump when a pinch opens)
    if (hold < T.holdMs && moved < T.stray) { lastTap = { label: this.label, at: now, palm: { ...palm } }; note("tap", { label: this.label, hold, moved }); }
    else { flickBy = { hand: this.i, until: hands[this.i].closedAt + TUNE.flick.withinMs }; note("lift", { label: this.label, hold, moved }); }
  }
}
/** Two pinches: the build opens as far as the hands go. */
class Spread {
  constructor() { this.from = this.last = this.far(); this.open = 0; this.rel = 0; this.wait = false; tell("apart", { begin: true, rel: 0 }); note("apart-start"); touched(); }
  far() { return gap(hands[0].tips, hands[1].tips); }
  move() {
    const far = this.far();
    if (hands.some((h) => h.slipping)) { this.wait = true; return; }
    if (this.wait || Math.abs(far - this.last) > TUNE.both.jump) this.from = far / (1 + this.open);               // after a slip or a jump: carry on from how far open it is
    this.wait = false; this.last = far; this.open = far / this.from - 1;
    this.rel = this.open * (this.open < 0 ? 2 : 1.15); tell("apart", { rel: round(this.rel, 3) });
  }
  end() { tell("apart", { rel: round(this.rel, 3), end: true }); note("apart-end", { rel: round(this.rel, 2) }); for (const h of hands) h.spent = h.pinched; }
}
/** A fist held still takes hold of the power; raise it or lower it. */
class Lever {
  constructor(i) { this.i = i; this.y = hands[i].palm.y; this.x = Math.round(hands[i].palm.x); this.level = stage.power.level; this.used = false; this.lost = 0; note("lever", { level: round(this.level, 2) }); touched(); hideHelp(); this.send(true); }
  send(grip) { tell("power", { level: stage.power.level, grip, x: this.x }); }
  move() {
    if (!fistOnly(this.i)) return;                                // curled open for a moment: leverStays() decides when that is a let-go
    const up = this.y - hands[this.i].palm.y; this.lost = 0; this.used = this.used || Math.abs(up) > TUNE.lever.dead;
    if (this.used) stage.power.level = round(clamp(this.level + up / (innerHeight * TUNE.lever.travel), 0, 1), 4);
    this.send(true);
  }
  end() { this.send(false); note("lever-end", { level: round(stage.power.level, 2) }); if (this.used) sayPower(); }
}
function finish(now = clock) { const a = action; action = null; if (a) a.end(now); }
function drop() { action = null; }                               // without telling anyone: the build is gone, or was just put back

// ================================================================ every camera frame
function ingest(seen, now = performance.now(), guessed = [false, false]) {
  if (!build() || !tracker()) return;
  clock = now;
  const out = [null, null];
  for (const i of [0, 1]) {
    if (seen[i]) { out[i] = hands[i].read(seen[i], now, action instanceof Carry && action.i === i); continue; }
    if (hands[i].frames) { if (uses(i)) finish(now); hands[i] = new Hand(); leverHold[i].drop(); peaceHold[i].drop(); }
  }
  const [a, b] = hands, both = a.here && b.here, sure = both && !guessed[0] && !guessed[1];      // a hand that is only guessed at starts nothing that takes two
  if (hands.some((h) => h.pinched || (h.shape && h.frames && h.shape.fist))) gripAt = now;
  for (const i of [0, 1]) if (hands[i].ended && uses(i)) finish(now);
  flick(now);
  if (action instanceof Lever) leverStays(now);
  if (!(action instanceof Carry) && !(action instanceof Spread) && both && a.pinched && b.pinched && sure && !a.spent && !b.spent && gap(a.tips, b.tips) > TUNE.both.apart) { finish(now); action = new Spread(); }
  else if (action instanceof Spread && gap(a.tips, b.tips) <= TUNE.both.apart) finish(now);
  if (!action || action instanceof Lever) startOne(now);
  if (!action) gripPower(now, guessed);
  if (action) action.move(now, sure);
  poses(now, sure);

  const pointing = [0, 1].filter((i) => hands[i].here && !hands[i].pinched && !hands[i].shape.fist).sort((x, y) => hands[y].frames - hands[x].frames)[0] ?? -1;
  tell("hand", { hands: out, pick: pointing, two: action instanceof Spread, freeze: hands.map((h) => h.slipping),
    hold: action instanceof Carry || (pointing >= 0 && hands[pointing].spread < TUNE.pinch.open) });       // what is lit stays lit while the fingers close on it
}
const uses = (i) => !!action && (action instanceof Spread || action.i === i);

function startOne(now) {
  for (const i of [0, 1]) {
    const h = hands[i];
    if (!h.began || h.spent) continue;
    if (action) finish(now);                                      // a pinch takes over from the lever
    touched();
    const T = TUNE.twice, late = lastTap ? Math.round(now - lastTap.at) : Infinity, away = lastTap ? Math.round(gap(h.palm, lastTap.palm)) : Infinity;
    if (late < T.gapMs && away < T.near) { h.spent = true; tell("hshow", { label: lastTap.label }); note("show", { label: lastTap.label, gap: late, drift: away }); lastTap = null; return; }
    if (late < 3000) note("dbl-miss", { label: lastTap.label, gap: late, drift: away });
    action = stage.lit ? new Carry(i, now) : new Turn(i, now);
    note("pinch", { mode: stage.lit ? "grab" : "orbit", ratio: round(h.spread, 2), raw: round(h.shape.pinch, 2) });
    return;
  }
}
/** Let go with the fingers thrown wide: the part goes home, wherever it was. */
function flick(now) {
  if (!flickBy) return;
  if (now > flickBy.until || hands[flickBy.hand].pinched) flickBy = 0;
  else if (hands[flickBy.hand].spread >= TUNE.flick.spread && hands[flickBy.hand].frames) { flickBy = 0; tell("hhome"); note("flick"); }
}
const fistOnly = (i) => { const h = hands[i], o = hands[1 - i]; return stage.power.has && h.here && h.shape.fist && !h.pinched && !(o.frames && (o.shape.fist || o.pinched)); };
function gripPower(now, guessed) {
  for (const i of [0, 1]) {
    if (!fistOnly(i)) { leverHold[i].drop(); continue; }
    if (!guessed[i] && leverHold[i].ok([hands[i].palm], now)) { leverHold[i].drop(); action = new Lever(i); return; }
  }
}
function leverStays(now) {
  if (fistOnly(action.i)) return;
  action.lost = action.lost || now;
  if (now - action.lost > TUNE.lever.lostMs) finish(now);
}
function poses(now, sure) {
  const [a, b] = hands, P = TUNE.palms;
  for (const i of [0, 1]) {
    const h = hands[i];
    if (!h.frames || !h.shape.peace || h.pinched) { peaceHold[i].drop(); continue; }
    if (peaceHold[i].ok([h.palm], now) && now - spoke.peace > TUNE.peace.restMs) { spoke.peace = now; drop(); tell("hreset"); note("reset"); stage.apart = false; speak("As it was, sir."); }
  }
  const c = build();
  const ready = sure && !action && c.stage === "studio" && a.shape.open && b.shape.open && !a.pinched && !b.pinched && now - gripAt > P.afterGripMs
    && gap(a.palm, b.palm) > innerWidth * P.apart && Math.abs(a.palm.y - b.palm.y) < innerHeight * P.level;
  if (!ready) { palmsHold.drop(); return; }
  if (!palmsHold.ok([a.palm, b.palm], now) || now - spoke.holo <= P.restMs) return;
  spoke.holo = now; palmsHold.drop(); c.holo = !c.holo;
  tell("holo", { value: c.holo }); note("holo", { on: c.holo }); touched(); speak(c.holo ? "In light, sir." : "Solid again, sir.");
}

// ================================================================ what the stage says back
const asked = { hwhat: [], hstate: [] };
const ask = (what, more, ms) => new Promise((ok) => { asked[what].push(ok); tell(what, more); setTimeout(() => ok(null), ms); });
const heard = {
  hpick(d) { stage.lit = !!d.on; stage.label = d.label || ""; stage.about = d.about || ""; },
  hgrab(d) {
    if (d.fail) { if (action instanceof Carry && action.i === (d.hand === 1 ? 1 : 0)) { const i = action.i; action = new Turn(i, clock); } return; }       // it had just gone out: this pinch turns the build instead
    note("grab", { on: !!d.on, label: d.label || "", ...(d.parked && { parked: true }) });
    stage.held = d.on ? { label: d.label || "", about: d.about || "" } : null;
  },
  hshow(d) {
    note("shown", { on: !!d.on, label: d.label || "" }); const name = String(d.label || "").split(/[·|(]/)[0].trim();
    if (d.on && name) speak(`The ${name.toLowerCase()}, sir. ${String(d.about || "").trim()}`.trim());
  },
  hapart(d) {
    const on = !!d.on, now = performance.now(); note("apart", { on, k: d.k });
    if (on !== !!stage.apart && now - spoke.apart > 2000) { spoke.apart = now; speak(on ? "Every part, sir." : "Back together, sir."); }
    stage.apart = on;
  },
  hpower(d) {
    const had = stage.power.has; stage.power.has = !!d.has; if (d.label) stage.power.label = d.label; if (Number.isFinite(+d.level)) stage.power.level = +d.level;
    stage.sound.has = !!d.sound; if (stage.sound.has && !stage.sound.on) tell("psound", { on: false });          // switched off stays off
    if (had !== stage.power.has) fillHelp();
  },
  hflow(d) { stage.flow = { has: !!d.has, on: !!d.on }; },
  hwhat(d) { asked.hwhat.splice(0).forEach((f) => f(d)); },
  hstate(d) { asked.hstate.splice(0).forEach((f) => f(d)); },
};

// ================================================================ by voice (fable.js has the words)
function powerLine(level) {
  if (level < 0.02) return stage.power.label === "Thrust" ? "Engine off, sir." : "Powered down, sir.";
  return level > 0.965 ? "Full power, sir." : level < 0.3 ? "Idling, sir." : `${Math.round(level * 20) * 5} percent, sir.`;
}
function sayPower() {
  const now = performance.now(), level = stage.power.level;
  if (now - spoke.power < 2200 || Math.abs(level - spoke.level) < 0.07) return;
  spoke.power = now; spoke.level = level; speak(powerLine(level));
}
function setPower(value, step) {
  if (!stage.power.has) return -1;
  const level = stage.power.level = clamp((step ? stage.power.level : 0) + (+value || 0), 0, 1);
  spoke.level = level; spoke.power = performance.now(); tell("power", { level, grip: false }); hideHelp(); note("power", { level: round(level, 2) }); return level;
}
const setFlow = (on) => { if (!stage.flow.has) return false; stage.flow.on = !!on; tell("flow", { on: !!on }); note("flow", { on: !!on }); return true; };
const setSound = (on) => { if (!stage.sound.has) return false; stage.sound.on = !!on; tell("psound", { on: !!on }); return true; };

// ================================================================ the switch and the list of moves
let button = null, help = null, helpTimer = 0, forced = false;
const isOn = () => forced || !!quiet(() => tracker().isOn(), false);
const MOVES = [["Pinch and move", "turn it"], ["Pinch and hold", "zoom in"], ["Hold and push forward", "zoom out"], ["Pinch a lit part", "pick it up"], ["Turn your wrist", "turn the part"],
  ["Pinch with the other hand too", "resize the part"], ["Let go to the side", "leave it there"], ["Let go with a flick", "send it home"], ["Pinch a part twice", "see it up close"],
  ["Pinch with both, move apart", "take it apart"], ["Reach forward", "look inside"], ["One fist, up or down", "power", () => stage.power.has], ["Two open palms, hold", "hologram"], ["Peace sign, hold", "put it all back"]];
const style = document.createElement("style");
style.textContent = `
#stage-hands{position:absolute;top:20px;right:104px;z-index:3;padding:10px 14px;border:0;border-radius:10px;cursor:pointer;color:#dbe7ee;background:#17202b;font:600 13px/1 system-ui,-apple-system,"Segoe UI",sans-serif;box-shadow:0 6px 22px rgba(0,0,0,.4)}
#stage-hands::before{content:"";display:inline-block;width:8px;height:8px;margin-right:9px;border-radius:50%;background:#5d6f7d}
#stage-hands:hover{background:#223040} #stage-hands[data-is=starting]::before{background:#ffc861} #stage-hands[data-is=on]{color:#04161f;background:#7fd4ff} #stage-hands[data-is=on]::before{background:#04161f}
#stage-moves{position:absolute;top:108px;left:22px;z-index:3;width:330px;box-sizing:border-box;margin:0;padding:14px 18px;border-radius:14px;color:#dbe7ee;background:rgba(12,18,27,.95);font:13px/1.4 system-ui,-apple-system,"Segoe UI",sans-serif;
  box-shadow:0 12px 36px rgba(0,0,0,.5);pointer-events:none;opacity:0;transition:opacity .4s} #stage-moves.show{opacity:1}
#stage-moves dl{display:grid;grid-template-columns:1fr auto;gap:7px 14px;margin:10px 0 0} #stage-moves dd{margin:0;text-align:right;color:#7fd4ff}`;
document.head.append(style);

function fillHelp() {
  if (!help) return;
  const list = document.createElement("dl"), title = document.createElement("strong"); title.textContent = "What your hands can do";
  for (const [move, does, when] of MOVES) { if (when && !when()) continue; const t = document.createElement("dt"), d = document.createElement("dd"); t.textContent = move; d.textContent = does; list.append(t, d); }
  help.replaceChildren(title, list);
}
function hideHelp() { clearTimeout(helpTimer); if (help) help.classList.remove("show"); }
function sync(showHelp) {
  const on = isOn(), live = forced || (on && quiet(() => (tracker().ready ? tracker().ready() : true), false));
  if (button) { button.dataset.is = !on ? "off" : live ? "on" : "starting"; button.textContent = "Gesture control: " + { off: "Off", on: "On", starting: "Starting" }[button.dataset.is]; }
  if (showHelp === undefined) return;
  hideHelp();
  if (showHelp && on && help) { help.classList.add("show"); helpTimer = setTimeout(hideHelp, 20000); }
}
function clean() { drop(); flickBy = 0; lastTap = null; hands = [new Hand(), new Hand()]; newPoses(); }
function mount(where) {
  unmount(); if (!where || !build()) return;
  button = document.createElement("button"); button.id = "stage-hands"; button.type = "button";
  button.onclick = () => { const t = tracker(); if (!t) return; if (t.isOn()) t.disable(); else t.enable(); sync(); for (const ms of [400, 2500]) setTimeout(sync, ms); };
  help = document.createElement("div"); help.id = "stage-moves"; fillHelp(); where.append(button, help); sync(isOn() || undefined);
}
function unmount() { hideHelp(); if (button) button.remove(); if (help) help.remove(); button = help = null; clean(); stage = fresh(); spoke.level = -1; }
function off() { if (action instanceof Lever) finish(); tell("handsOff"); clean(); stage.held = null; hideHelp(); setTimeout(sync, 50); }

/* While the camera is on, the stage hears so twice a second, with how long finding the hands takes: it then leaves the graphics
   chip room for that (kit-core.js). When the words stop, it takes the room back. */
let beating = false, beats = 0, picture = "";
setInterval(async () => {
  const on = !!build() && !!quiet(() => tracker().isOn(), false);
  if (!on) { if (beating) { beating = false; picture = ""; tell("gest", { on: false }); } return; }
  beating = true; tell("gest", { on: true, det: +quiet(() => tracker().tracker().det, 0) || 0 });
  if (++beats % 6) return;
  const s = await ask("hstate", { full: false }, 3000);
  if (s) picture = [`x${s.dpr}`, (s.px || []).join("x"), "cost " + (s.cost ? s.cost.g : "?"), s.dof && "dof", !s.ao && "no-ao"].filter(Boolean).join(" ");
}, 500);

window.__holoStage = {
  active: () => !!build() && isOn(), ingest, mount, unmount, sync, off, mounted: () => !!button, note: () => picture,
  onStage: (what, d) => { if (Object.hasOwn(heard, what)) heard[what](d || {}); },
  state: (full) => ask("hstate", { full: !!full }, 3000), what: () => ask("hwhat", {}, 1500), pointing: () => !!stage.held || stage.lit,
  power: setPower, powered: () => stage.power.has, powerLevel: () => stage.power.level, powerLabel: () => stage.power.label, powerLine,
  flow: setFlow, hasFlow: () => stage.flow.has, flowOn: () => stage.flow.on, sound: setSound, hasSound: () => stage.sound.has, soundOn: () => stage.sound.on,
  // for tests: made-up hands, no camera
  force: (v) => { forced = v !== false; if (!forced) off(); sync(); },
  reset: () => { clean(); rest.true = rest.palm = 0; gripAt = -Infinity; Object.assign(spoke, { apart: -Infinity, power: -Infinity, level: -1, peace: -Infinity, holo: -Infinity }); },
  debug: () => ({ action: action ? action.constructor.name : "", lit: stage.lit, label: stage.label, held: stage.held, power: { ...stage.power }, hands: hands.map((h) => ({ frames: h.frames, pinched: h.pinched, spent: h.spent, reach: round(h.reach, 2) })) }),
};
