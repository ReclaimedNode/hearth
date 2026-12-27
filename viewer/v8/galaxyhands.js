// galaxyhands.js: bare hands in the galaxy. Written for this project. holo.js runs the camera and passes on what it finds, picture by picture.
//
//   pinch a note                      fly to it              pinch the sky and move       turn the galaxy
//   pinch it twice                    its card, open/shut    pinch a note and move        turn around that note
//   open hand, then a fist            pull the nearest note  both hands pinch, move       closer, further, and round
//   point at a note                   what it belongs with   fist, held, and move         slide everything along
//   ... after flying to another one   the way between them   push the open palm forward   step back
//   peace sign, held, or a clap       back to the start
//
// What a pinch means is settled when it closes: the note with the ring around it, not the one under the finger by then, because the fingertip
// travels a good way while thumb and finger meet.
import { PINCH, SteadyPoint, TOO_SMALL, between, gap, measure, onPage, pinches } from "/v8/handshape.js";

const NEAR = 90, NEARLY = 140, NEAR_FIST = 220;       // px from the finger to a note: for the ring, for a pinch, for a pull
export const TAP = { ms: 450, drift: 60, travel: 40 };                       // a pinch that is over sooner, and stayed closer, was a tap
export const TWICE_MS = 2000;                         // from one pinch to the next
const OTHER_NOTE = 60;                                // px: notes closer together than this are "the same" for somebody who pinches twice
const TREMBLE = 2, PER_PIXEL = 0.0019;                // px of a move that are only a hand trembling; radians a pixel turns
const CLOSEST = 70, FURTHEST = 6500, POLE = 0.15;
const limit = (v, lo, hi) => Math.min(hi, Math.max(lo, v));
const quietly = (work) => { try { return work(); } catch { return undefined; } };

/* ---------------------------------------------------------------- the galaxy, as hands need it */
const os = () => window.__os, plus = (a, b, k = 1) => ({ x: a.x + b.x * k, y: a.y + b.y * k, z: a.z + b.z * k });
let canvas = null;
/** Where notes are on the page. The galaxy knows only where they are on its own canvas, and that may be moved, scrolled or resized. */
function eye() {
  if (!canvas?.isConnected) canvas = document.querySelector("#g canvas");
  const { left = 0, top = 0 } = canvas?.getBoundingClientRect() || {}, graph = os().Graph;
  return (node) => { const p = graph.graph2ScreenCoords(node.x, node.y, node.z); return { node, x: p.x + left, y: p.y + top }; };
}
const place = (node) => eye()(node);
function nearest(point, within) {
  if (!os()) return null;
  const look = eye();
  let best = null;
  for (const node of os().data.nodes) {
    if (node.x == null) continue;
    const spot = look(node), far = gap(spot, point);
    if (far < (best?.far ?? within)) best = { ...spot, far };
  }
  return best;
}
const card = { get open() { return !!document.getElementById("j-nodecard"); }, hide: () => quietly(() => os().hideNodeCard()),
  show: ({ node, x, y }) => quietly(() => os().showNodeCard(node, { clientX: x, clientY: y, preventDefault() {} })) };

/** The camera on a ball around a point: turned (sideways, up and down) and brought nearer or further. Without a point: around what it looks at. */
function swing({ around, side = 0, up = 0, times = 1 }) {
  const graph = os().Graph, eyeAt = graph.cameraPosition(), about = around || { ...graph.controls().target }, from = plus(eyeAt, about, -1);
  let far = Math.max(1e-3, Math.hypot(from.x, from.y, from.z));
  const round = Math.atan2(from.x, from.z) + side, down = limit(Math.acos(limit(from.y / far, -1, 1)) + up, POLE, Math.PI - POLE);
  if (!around) far = limit(far * times, CLOSEST, FURTHEST);
  // (the point is named each time: without it the galaxy library looks at the middle again, and the note one just flew to is out of view)
  graph.cameraPosition(plus(about, { x: Math.sin(down) * Math.sin(round), y: Math.cos(down), z: Math.sin(down) * Math.cos(round) }, far), around || { x: about.x, y: about.y, z: about.z });
}
/** Camera and what it looks at, both the same way: the picture follows the hand. */
function slide(dx, dy) {
  const graph = os().Graph, at = graph.cameraPosition(), target = graph.controls().target, ahead = plus(target, at, -1), far = Math.hypot(ahead.x, ahead.y, ahead.z) || 1;
  const f = { x: ahead.x / far, y: ahead.y / far, z: ahead.z / far }, level = Math.hypot(f.x, f.z) || 1;
  const right = { x: -f.z / level, y: 0, z: f.x / level }, upward = { x: -right.z * f.y, y: right.z * f.x - right.x * f.z, z: right.x * f.y };
  const way = plus(plus({ x: 0, y: 0, z: 0 }, right, -dx * far * 0.0011), upward, dy * far * 0.0011);        // (further away, a pixel is a longer way)
  graph.cameraPosition(plus(at, way), plus(target, way));
}
function backToStart() {
  const { homeCam, Graph } = os();
  quietly(() => os().clearFocus()); card.hide();
  Graph.cameraPosition(homeCam?.pos || { x: 0, y: 0, z: 500 }, homeCam?.tgt || { x: 0, y: 0, z: 0 }, 900);
}
/** A note and those it is linked to, fourteen at most. */
function family(node) {
  const id = (end) => end?.id ?? end, ids = [node.id];
  for (const { source, target } of os().data.links) {
    if (ids.length === 14) break;
    if (id(source) === node.id) ids.push(id(target)); else if (id(target) === node.id) ids.push(id(source));
  }
  return ids;
}

/* ---------------------------------------------------------------- one hand */
const NEVER = -Infinity;
class Hand {
  constructor() {
    Object.assign(this, { frames: 0, at: 0, shape: null, cursor: null, steady: new SteadyPoint(), sizes: [],
      pinched: false, shutFor: 0, pinchedAt: 0, palmThen: null, almost: { n: 0, least: 9 }, openAt: null, pulledAt: NEVER, pointing: 0, peace: 0, fist: 0, fistAt: null });
  }
  get here() { return this.frames > 0; }
  get settled() { return this.frames >= 3; }          // two pictures can be a mistake
  see(shape, now) {
    this.frames++; this.at = now; this.shape = shape;
    this.cursor = this.steady.next(onPage(shape.tip), now);
    this.sizes = [...this.sizes.slice(-7), { size: shape.span, now }];
  }
}

/* ---------------------------------------------------------------- what they do */
export class GalaxyHands {
  constructor(note) {
    this.note = note;                                 // (what, more): the diary behind GET /holo/diag
    this.last = { pull: NEVER, clap: NEVER, push: NEVER, reset: NEVER, family: NEVER, pinch: NEVER };
    this.focus = null;                                // the note one last flew to
    this.carded = null;                               // the note whose card was opened by hand
    this.waves = [];                                  // rings that spread where something happened: { x, y, at }
    this.letAllGo();
  }
  letAllGo() { this.hands = [new Hand(), new Hand()]; this.ring = this.grip = this.both = this.palms = null; this.first = this.first || null; this.pointed = null; }
  wave({ x, y }, now) { this.waves.push({ x, y, at: now }); }

  lose(i) {
    if (this.grip?.hand === this.hands[i]) this.grip = null;
    this.hands[i] = new Hand();
    if (!this.hands.some((h) => h.here)) this.ring = null;
  }

  /** One picture's hands: [points or null, points or null], always the same hand in the same place. */
  frame(pair, now) {
    let aiming = false, aimed = null;
    this.hands.forEach((hand, i) => {
      const shape = pair[i] && measure(pair[i]);
      if (!shape || shape.span < TOO_SMALL) { this.lose(i); return; }
      hand.see(shape, now);
      if (hand.settled && !hand.pinched && !this.grip && shape.pinch > PINCH.open) { aiming = true; aimed ||= this.aim(hand.cursor); }
      this.pull(hand, now);                           // before the pinch: on its way to a fist, a hand looks like one
      this.pinch(hand, now);
      this.point(hand, now);
      this.push(hand, now);
      this.makePeace(hand, now);
      this.drag(hand, this.hands[1 - i], now);
    });
    if (aiming) this.ring = aimed;
    this.together(...this.hands);
    this.clap(...this.hands, now);
  }

  /** The note under the finger. The one that has the ring keeps it until another is clearly closer: notes drift, and between two pinches the ring must not jump. */
  aim(cursor) {
    const found = nearest(cursor, NEAR), had = this.ring?.node;
    if (!had || found?.node === had) return found;
    const spot = place(had), far = gap(spot, cursor);
    return far < 130 && (!found || far < 24 || far < found.far * 2.2) ? { ...spot, far } : found;
  }

  /* ---- a hand that closes to a fist */
  pull(hand, now) {
    const { shape } = hand;
    if (shape.openish) { hand.openAt = now; return; }
    if (hand.openAt === null) return;
    const since = now - hand.openAt;
    if (shape.fist && since < 600 && !hand.pinched && now - this.last.pull > 900) {
      hand.openAt = null; hand.pulledAt = this.last.pull = now;
      const spot = this.ring || nearest(hand.cursor, NEAR_FIST);
      if (spot) { this.note("pull"); this.flyTo(spot, now); }
    } else if (since > 700) hand.openAt = null;
  }
  flyTo(spot, now) { this.focus = spot.node; this.wave(spot, now); quietly(() => os().onNodeClick(spot.node)); }

  /* ---- pinching */
  pinch(hand, now) {
    const { shape, almost } = hand;
    if (hand.pinched) {
      if (shape.pinch > PINCH.open) this.release(hand, now); else if (this.grip?.hand === hand && !this.both) this.turn(hand, now);
      return;
    }
    if (shape.pinch < PINCH.open) { almost.n++; almost.least = Math.min(almost.least, shape.pinch); }
    else { if (almost.n > 1) this.note("shallow", { min: +almost.least.toFixed(3), n: almost.n }); hand.almost = { n: 0, least: 9 }; }       // a pinch that never quite closed: the reason for most "it doesn't react"
    if (hand.settled && pinches(shape) && now - hand.pulledAt > 400) { if (++hand.shutFor >= 2) this.take(hand, now); }
    else if (shape.pinch >= PINCH.shut) hand.shutFor = 0;
  }
  take(hand, now) {
    Object.assign(hand, { pinched: true, pinchedAt: now, palmThen: onPage(hand.shape.palm), almost: { n: 0, least: 9 } });
    const { first } = this, again = !!first?.ended && now - first.at < TWICE_MS, open = card.open;
    // the second of two means the note of the first, which may be flying toward us by now
    const spot = again && first.node ? place(first.node) : this.ring || nearest(hand.cursor, NEARLY);
    this.note("entry", { ratio: +hand.shape.pinch.toFixed(3), gap: Math.min(60000, Math.round(now - this.last.pinch)), pick: spot ? spot.node.id : null, card: open, armed: !!first?.ended, pair: again });
    this.last.pinch = now;
    const twice = again && (open || !!first.node);
    if (twice) this.twice(first.node ? spot : null, open, now);
    this.first = twice ? null : { node: spot?.node || null, at: now, ended: false };          // (a pinch in the empty sky counts as a first one too)
    this.grip = { hand, node: spot?.node || null, spot, at: hand.cursor, travel: 0, spent: twice };
  }
  /** Twice on a note: its card. With a card open: away with it, unless it was clearly another note, whose card comes instead. */
  twice(spot, open, now) {
    let next = spot;
    if (open) {
      const other = spot && this.carded && spot.node !== this.carded && gap(place(this.carded), spot) >= OTHER_NOTE;
      card.hide(); this.carded = null; this.note("cardclose");
      if (!other) next = null; else this.note("cardswitch", { to: spot.node.id });
    }
    if (next) { this.carded = next.node; this.wave(next, now); card.show(next); }
    this.note("double");
  }
  release(hand, now) {
    const { grip } = this, hold = now - hand.pinchedAt, mine = grip?.hand === hand, drift = mine ? gap(hand.palmThen, onPage(hand.shape.palm)) : -1;
    const tap = mine && !!grip.node && !grip.spent && hold < TAP.ms && drift < TAP.drift && grip.travel < TAP.travel;
    this.note("release", { hold: Math.round(hold), drift: Math.round(drift), moved: mine ? Math.round(grip.travel) : -1, tap });
    hand.pinched = false; this.both = null;
    if (this.first) this.first.ended = true;
    if (mine) this.grip = null;
    if (tap) { this.flyTo(grip.spot, now); this.note("tap"); }
  }
  turn(hand, now) {
    const { grip } = this, dx = hand.cursor.x - grip.at.x, dy = hand.cursor.y - grip.at.y;
    grip.travel += Math.hypot(dx, dy); grip.at = hand.cursor;
    const meant = !grip.node || grip.spent || grip.travel > 26 || now - hand.pinchedAt > TAP.ms;                                          // on a note it could still be a tap
    if (meant && Math.abs(dx) + Math.abs(dy) >= TREMBLE) swing({ around: grip.node, side: -dx * PER_PIXEL, up: -dy * PER_PIXEL });
  }

  /* ---- poses that are held */
  point(hand, now) {
    hand.pointing = hand.shape.point && !hand.pinched && hand.settled ? hand.pointing + 1 : 0;
    if (hand.pointing < 6 || !this.ring || now - this.last.family < 1600) return;
    const { node } = this.ring, { pointed } = this;
    if (pointed?.node !== node || now - pointed.seen > 600) { this.pointed = { node, since: now, seen: now }; return; }                   // (600 ms: a pose may flicker, but pointing has to go on)
    pointed.seen = now;
    if (now - pointed.since <= 700) return;
    this.last.family = now; this.pointed = null; this.wave(this.ring, now);
    if (this.focus && this.focus !== node) { this.note("path"); quietly(() => os().onNodeClick(node, { shiftKey: true })); return; }      // as a click with Shift does: the shortest way from the one to the other
    this.note("trace");
    const ids = family(node);
    quietly(() => (ids.length > 1 ? os().lightNodes(ids) : os().onNodeClick(node)));
  }
  push(hand, now) {
    const [then] = hand.sizes;
    if (!hand.shape.openish || hand.pinched || hand.sizes.length < 4 || now - this.last.push <= 1200) return;
    if (now - then.now < 260 && hand.shape.span > then.size * 1.32) { this.last.push = now; this.wave(hand.cursor, now); this.note("push"); swing({ times: 1 / 0.82 }); }
  }
  makePeace(hand, now) {
    hand.peace = hand.shape.peace && !hand.pinched ? hand.peace + 1 : 0;
    if (hand.peace === 8 && now - this.last.reset > 2500) { this.last.reset = now; this.note("reset"); this.startAgain(hand.cursor, now); }
  }
  startAgain(where, now) { this.focus = null; this.wave(where, now); backToStart(); }
  /** A fist that stays one (a pull is over long before) takes everything along. Not two of them: that is a clap on its way. */
  drag(hand, other, now) {
    hand.fist = hand.shape.fist && !hand.pinched ? hand.fist + 1 : 0;
    const from = hand.fistAt, on = hand.fist >= 8 && now - this.last.pull > 1000 && now - this.last.clap > 1200 && !(other.here && other.shape.fist);
    hand.fistAt = on ? hand.cursor : null;
    if (!on || !from) return;
    const dx = hand.cursor.x - from.x, dy = hand.cursor.y - from.y;
    if (Math.abs(dx) + Math.abs(dy) >= TREMBLE) slide(dx, dy);
  }

  /* ---- two hands */
  together(a, b) {
    if (!a.pinched || !b.pinched) { this.both = null; return; }
    const apart = gap(a.cursor, b.cursor);
    if (apart <= 140) return;                         // so close it may be one hand, seen twice
    const lean = Math.atan2(b.cursor.y - a.cursor.y, b.cursor.x - a.cursor.x), { both } = this;
    this.both = { apart, lean }; this.grip = null;
    if (!both) return;
    const turned = Math.atan2(Math.sin(lean - both.lean), Math.cos(lean - both.lean));
    swing({ times: 1 / limit(apart / both.apart, 0.98, 1.02), side: Math.abs(turned) > 0.004 ? turned * 0.8 : 0 });
  }
  /** Two palms that rush at each other. When they meet the finder sees only one hand, so the way there has to do, and how open they are says nothing: they are seen from the side. */
  clap(a, b, now) {
    if (!a.here || !b.here || now - this.last.clap <= 1500) { this.palms = null; return; }
    const [pa, pb] = [a, b].map((h) => onPage(h.shape.palm)), apart = gap(pa, pb), closer = this.palms ? this.palms.apart - apart : 0, { rushing } = this.palms || {};
    this.palms = { apart, rushing: closer > 16 };
    if (apart >= Math.max(170, innerWidth * 0.13) || Math.min(a.frames, b.frames) <= 4 || !(closer > 30 || (closer > 16 && rushing))) return;
    this.last.clap = now; this.note("clap"); this.startAgain(between(pa, pb), now);
  }
}

/* ---------------------------------------------------------------- what is drawn over the galaxy */
const ARROW = new Path2D("M0 0 0 17 4.2 13 7.2 19.6 10 18.4 7.1 11.9 12.6 11.9Z"), FONT = "11px ui-monospace, Menlo, monospace";
export function paint(g, { hands, ring, waves }, now) {
  const circle = (x, y, r, colour, width) => { g.strokeStyle = colour; g.lineWidth = width; g.beginPath(); g.arc(x, y, r, 0, 2 * Math.PI); g.stroke(); };
  if (ring) {
    const { node } = ring, { x, y } = Object.assign(ring, place(node)), links = node.dg ? ` · ${node.dg} link${node.dg === 1 ? "" : "s"}` : "";       // (its place anew: the note moves on)
    circle(x, y, 26 + 3 * Math.sin(now / 240), "#40e0ffe6", 1.6);
    g.save();
    Object.assign(g, { font: FONT, textAlign: "center", fillStyle: "#dcf8fff2", shadowColor: "#40e0ffcc", shadowBlur: 8 });
    g.fillText(`${String(node.label || node.name || node.id).slice(0, 44)}${links}`, x, y - 36);
    g.restore();
  }
  for (let i = waves.length; i--;) {
    const age = (now - waves[i].at) / 650;
    if (age > 1) waves.splice(i, 1); else circle(waves[i].x, waves[i].y, 20 + 120 * Math.max(0, age), `rgba(64, 224, 255, ${0.75 * (1 - age)})`, 2);
  }
  for (const { cursor, pinched } of hands) {
    if (!cursor) continue;
    g.save();
    g.translate(cursor.x, cursor.y); g.scale(pinched ? 1.05 : 1.25, pinched ? 1.05 : 1.25);                      // the tip of the arrow is where the hand aims; pinched, it is pressed
    Object.assign(g, { shadowColor: "#0000008c", shadowBlur: 4, shadowOffsetY: 1, fillStyle: pinched ? "#b91c1c" : "#ef4444" }); g.fill(ARROW);
    Object.assign(g, { shadowColor: "transparent", lineJoin: "round", lineWidth: 1.2, strokeStyle: "#fff" }); g.stroke(ARROW);
    g.restore();
  }
}
/** ?holodebug=1: everything it goes by, in a corner. A screenshot of it says more than a description. */
export function paintNumbers(g, { hands, ring, grip, both, palms }, events, now) {
  const yes = (v) => (v ? "yes" : "no"), rows = hands.map(({ here, shape, pinched, frames }, i) => `hand ${i + 1}: ` + (here
    ? `thumb to finger ${shape.pinch.toFixed(2)}${pinched ? " PINCHED" : ""}, fingers ${shape.tips.map((t) => t.toFixed(1)).join(" ")}, open ${yes(shape.openish)}, fist ${yes(shape.fist)}, ${frames} pictures` : "not there"));
  rows.push(`palms ${palms ? Math.round(palms.apart) + " px apart" : "-"}, ring ${ring ? ring.node.label || ring.node.id : "-"}, holding ${both ? "the galaxy, with both" : grip ? grip.node?.label || "the sky" : "-"}`,
    events.slice(-5).map((e) => `${e.ev} ${((now - e.t) / 1000).toFixed(1)} s ago`).join(", "));
  g.save();
  g.fillStyle = "#080e12c4"; g.fillRect(12, innerHeight - 110, 640, 98);
  Object.assign(g, { font: FONT, textAlign: "left", fillStyle: "#7fe7ff" });
  rows.forEach((row, i) => g.fillText(row, 22, innerHeight - 88 + i * 20, 620));
  g.restore();
}
