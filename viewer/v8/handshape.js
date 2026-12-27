// handshape.js: what a hand in a camera picture is doing, worked out from its 21 points. Written for this project.
// No camera, no page elements: points in, numbers out. The points are MediaPipe's: 0 the wrist, 4 the tip of the thumb, 5 9 13 17 the
// knuckles, 8 12 16 20 the tips of the four fingers; x and y run from 0 to 1 across the picture.
//
// Lengths are measured in hand lengths (wrist to middle knuckle), so a hand far away and a hand close by give the same numbers.

const WRIST = 0, THUMB = 4, KNUCKLES = [5, 9, 13, 17], TIPS = [8, 12, 16, 20], [INDEX] = TIPS, MIDDLE = 9;
export const gap = (a, b) => Math.hypot(a.x - b.x, a.y - b.y);
export const between = (a, b) => ({ x: (a.x + b.x) / 2, y: (a.y + b.y) / 2 });
const palmOf = (lm) => between(lm[WRIST], lm[MIDDLE]);

const STRETCHED = 1.45, ALMOST = 1.32, BENT = 1.15, CURLED = 1.05;      // how far a fingertip is from the wrist
export function measure(lm) {
  const span = Math.max(1e-4, gap(lm[WRIST], lm[MIDDLE])), tips = TIPS.map((t) => gap(lm[t], lm[WRIST]) / span);
  const fingers = tips.map((far) => (far > STRETCHED ? "|" : far < BENT ? "." : "?")).join("");
  return {
    span, tips, palm: palmOf(lm), tip: lm[INDEX], pinch: gap(lm[THUMB], lm[INDEX]) / span,
    open: fingers === "||||", point: fingers === "|...", peace: fingers === "||..",
    openish: tips.every((far) => far > ALMOST),                         // as open as a relaxed hand gets
    fist: tips.every((far) => far < CURLED),
  };
}

/** When a pinch is a pinch. A fist brings thumb and finger together too: with the other fingers curled they really have to touch. */
export const PINCH = { shut: 0.30, open: 0.42, inFist: 0.18 };
export const pinches = (shape) => shape.pinch < (shape.fist ? PINCH.inFist : PINCH.shut);

/** Where on the page a point of the picture is: mirrored, and stretched so that the edges can be reached without leaving the picture. */
const STRETCH = 1.45;
export const onPage = ({ x, y }) => ({ x: innerWidth * (0.5 - STRETCH * (x - 0.5)), y: innerHeight * (0.5 + STRETCH * (y - 0.5)) });

/** Can this be a hand at all? Generous, because a hand seen from the side is one too; not a heap of points on one spot or all over the place. */
export const TOO_SMALL = 0.025;                                         // of the picture's height: somebody at the back of the room
export function isHand(lm) {
  const xs = lm.map((p) => p?.x), ys = lm.map((p) => p?.y);
  if (lm.length < 21 || ![...xs, ...ys].every(Number.isFinite)) return false;
  const size = Math.max(Math.max(...xs) - Math.min(...xs), Math.max(...ys) - Math.min(...ys));
  const long = gap(lm[WRIST], lm[MIDDLE]), wide = gap(lm[KNUCKLES[0]], lm[KNUCKLES[3]]);
  return size > 1e-4 && size <= 1.6 && !(long > 1e-4 && wide > 4 * long);
}

/** How big the camera sees the hand, whichever way it is turned: picture heights for each metre of hand. The tracker also gives the joints in
    metres (world), and the straight line that fits "metres to picture" best has the answer as its slope. 0: end-on, nothing to go by. */
export function nearness(lm, world, aspect) {
  const line = (picture, metres) => {
    const n = picture.length, sum = (list) => list.reduce((a, b) => a + b, 0), mid = sum(metres) / n;
    const off = metres.map((m) => m - mid);
    return [sum(off.map((o, i) => o * picture[i])), sum(off.map((o) => o * o))];
  };
  const [ax, bx] = line(lm.map((p) => p.x * aspect), world.map((p) => p.x)), [ay, by] = line(lm.map((p) => p.y), world.map((p) => p.y));
  const slope = bx + by > 0.004 ? (ax + ay) / (bx + by) : 0;
  return slope > 0 && Number.isFinite(slope) ? slope : 0;
}

/** The finder's answer, without what is no hand: no picture of one hand twice, no small face or button beside a real hand.
    found: [{ lm, sure }]; bothKnown: two hands have been here for a while, so two palms close together are a clap and not a double. */
export function realHands(found, bothKnown) {
  const hands = found.slice(0, 2).filter((h) => h.sure >= 0.5 && isHand(h.lm)).map((h) => ({ ...h, size: gap(h.lm[WRIST], h.lm[MIDDLE]) }));
  if (hands.length < 2) return hands;
  const [small, big] = [...hands].sort((a, b) => a.size - b.size), apart = gap(palmOf(small.lm), palmOf(big.lm));
  if (apart < big.size * (bothKnown ? 0.5 : 1.35)) return [hands[0].sure >= hands[1].sure ? hands[0] : hands[1]];
  return small.size < big.size * 0.55 && small.sure < 0.9 ? [big] : hands;
}
/** Which hand is which. The finder gives them in any order, so each known hand ({ palm, frames }, or null) takes the one nearest to where it was,
    the one that has been here longest first. -> [points or null, points or null] */
export function whoIsWho(found, known) {
  const seats = [null, null], left = [...found], empty = (i) => !seats[i];
  for (const i of [0, 1].filter((n) => known[n]).sort((a, b) => known[b].frames - known[a].frames)) {
    const from = onPage(known[i].palm), far = (lm) => gap(onPage(palmOf(lm)), from);
    const near = left.filter((lm) => far(lm) < 260).sort((a, b) => far(a) - far(b))[0];
    if (near) seats[i] = left.splice(left.indexOf(near), 1)[0];
  }
  for (const lm of left) {
    const i = [0, 1].find((n) => empty(n) && !known[n]) ?? [0, 1].find(empty);
    if (i !== undefined) seats[i] = lm;
  }
  return seats;
}

/** A point that stands still when the hand does and keeps up when it moves: the 1 euro filter (Casiez, Roussel and Vogel, 2012). */
export class SteadyPoint {
  constructor() { this.at = null; }
  next(to, now) {
    if (this.at === null) { this.at = now; this.x = to.x; this.y = to.y; this.vx = this.vy = 0; return { ...to }; }
    const passed = (now - this.at) / 1000, dt = passed > 1 / 240 ? Math.min(passed, 0.2) : 1 / 60;         // (two answers at once: one picture's time)
    const share = (hz) => 1 - 1 / (1 + 2 * Math.PI * hz * dt), quick = share(2.5);
    this.at = now;
    this.vx += quick * ((to.x - this.x) / dt - this.vx); this.vy += quick * ((to.y - this.y) / dt - this.vy);
    const go = share(1.3 + 0.009 * Math.hypot(this.vx, this.vy));
    this.x += go * (to.x - this.x); this.y += go * (to.y - this.y);
    return { x: this.x, y: this.y };
  }
}

/** A made-up hand around (x, y), for the tests: "open", "fist", "pinch", "point" or "peace". size: wrist to middle knuckle. */
export function madeUpHand(x, y, pose = "open", size = 0.09) {
  const wrist = [0, 0.9], base = [[-0.3, -0.12], [0, -0.1], [0.16, -0.08], [0.33, 0]], stretched = [[-0.3, -1.05], [-0.04, -1.1], [0.2, -1], [0.42, -0.8]];
  const up = { open: 4, pinch: 4, peace: 2, point: 1, fist: 0 }[pose], curled = base.map(([bx, by]) => [bx * 0.8, by]);
  const tips = stretched.map((tip, i) => (i < up ? tip : curled[i]));
  let thumb = pose === "open" ? [-0.75, 0.02] : [-0.5, 0.2];
  if (pose === "pinch") { tips[0] = [-0.2, -0.5]; thumb = [-0.17, -0.47]; }
  const way = (a, b, k) => [a[0] + (b[0] - a[0]) * k, a[1] + (b[1] - a[1]) * k], points = [wrist, ...[0.35, 0.6, 0.8, 1].map((k) => way(wrist, thumb, k))];
  base.forEach((b, i) => points.push(b, way(b, tips[i], 0.35), way(b, tips[i], 0.7), tips[i]));
  return points.map(([dx, dy]) => ({ x: x + dx * size, y: y + dy * size, z: 0 }));
}
