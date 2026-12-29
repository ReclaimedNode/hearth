// The Bench: where the pieces go. Only numbers in and out, so it can be tried without a browser (tests/test_section_au.py). Written for this project.
// Millimetres, z is up. A piece is { name, min: [x, y, z], max: [x, y, z], pos: Float32Array, idx: Uint32Array }.
const size = (p, a) => p.max[a] - p.min[a], middle = (p, a) => (p.max[a] + p.min[a]) / 2;
const meet = (p, q, a, more = 0) => Math.min(p.max[a], q.max[a]) - Math.max(p.min[a], q.min[a]) > more;

/** How far each piece moves when the thing is pulled apart. The lowest one stays on the table; what lies above it rises, one step more each time; what stands beside it goes outward;
 *  a long thin one that sits inside another slides out along its own length. -> { name: [x, y, z] } */
export function apart(pieces) {
  const out = {}, all = [...pieces];
  if (all.length < 2) return Object.fromEntries(all.map((p) => [p.name, [0, 0, 0]]));
  const biggest = Math.max(...[0, 1, 2].map((a) => Math.max(...all.map((p) => p.max[a])) - Math.min(...all.map((p) => p.min[a])))), gap = Math.min(45, Math.max(8, biggest * .22));
  const slides = new Map();
  for (const p of all) {
    const long = [0, 1, 2].sort((a, b) => size(p, b) - size(p, a))[0], thin = [0, 1, 2].filter((a) => a !== long);
    const holders = all.filter((q) => q !== p && thin.every((a) => p.min[a] >= q.min[a] - .6 && p.max[a] <= q.max[a] + .6) && meet(p, q, long, size(p, long) * .1));
    if (holders.length && thin.every((a) => size(p, long) >= 2.2 * size(p, a)) && all.length > holders.length) slides.set(p, { long, holders });
  }
  const rest = all.filter((p) => !slides.has(p));
  if (!rest.length) { slides.clear(); rest.push(...all); }
  rest.sort((a, b) => a.min[2] - b.min[2] || size(b, 0) * size(b, 1) * size(b, 2) - size(a, 0) * size(a, 1) * size(a, 2));
  const base = rest[0];
  let top = base.max[2];
  out[base.name] = [0, 0, 0];
  for (const p of rest.slice(1)) {
    const beside = p.min[2] < base.min[2] + .5 && [0, 1].some((a) => middle(p, a) < base.min[a] || middle(p, a) > base.max[a]);
    if (beside) {
      const a = Math.abs(middle(p, 0) - middle(base, 0)) >= Math.abs(middle(p, 1) - middle(base, 1)) ? 0 : 1, way = middle(p, a) >= middle(base, a) ? 1 : -1;
      const free = way > 0 ? base.max[a] - p.min[a] : p.max[a] - base.min[a];                      // until nothing of it lies over the other any more
      out[p.name] = [0, 0, 0]; out[p.name][a] = way * (Math.max(0, free) + gap);
    } else { out[p.name] = [0, 0, top + gap - p.min[2]]; top += gap + size(p, 2); }
  }
  for (const [p, { long, holders }] of slides) {
    const low = Math.min(...holders.map((q) => q.min[long])), high = Math.max(...holders.map((q) => q.max[long]));
    const up = long === 2 || p.max[long] - high >= low - p.min[long];                               // out on the side where it already looks out
    out[p.name] = [0, 0, 0]; out[p.name][long] = up ? high - p.min[long] + gap : low - p.max[long] - gap;
  }
  return out;
}

const TURNS = [["", 2, -1], ["rot(180, 0, 0)", 2, 1], ["rot(0, 90, 0)", 0, 1], ["rot(0, -90, 0)", 0, -1], ["rot(-90, 0, 0)", 1, 1], ["rot(90, 0, 0)", 1, -1]];
/** The side with the largest flat face goes down on the printer's plate. -> { turn: "rot(...)" or "", size: [x, y, z] as it then lies, flat: mm² on the plate } */
export function layDown(p) {
  const flat = TURNS.map(([, a, way]) => {
    const at = way > 0 ? p.max[a] : p.min[a], [b, c] = [0, 1, 2].filter((n) => n !== a);
    let area = 0;
    for (let i = 0; i < p.idx.length; i += 3) {
      const [i0, i1, i2] = [p.idx[i] * 3, p.idx[i + 1] * 3, p.idx[i + 2] * 3], t = p.pos;
      if (Math.abs(t[i0 + a] - at) < .02 && Math.abs(t[i1 + a] - at) < .02 && Math.abs(t[i2 + a] - at) < .02) area += Math.abs((t[i1 + b] - t[i0 + b]) * (t[i2 + c] - t[i0 + c]) - (t[i2 + b] - t[i0 + b]) * (t[i1 + c] - t[i0 + c])) / 2;
    }
    return area;
  });
  let best = 0;
  flat.forEach((area, n) => { if (area > flat[best] * 1.15 + 1) best = n; });                       // as it stands, unless another side is clearly better
  const [turn, a] = TURNS[best], s = [0, 1, 2].map((n) => size(p, n));
  return { turn, flat: flat[best], size: a === 2 ? s : a === 0 ? [s[2], s[1], s[0]] : [s[0], s[2], s[1]] };
}

/** The lines that put every piece flat on the plate, side by side with room between them. They are added to the script, so the engine moves the real solids. */
export function plate(pieces, room = 6) {
  const flat = pieces.map((p) => ({ name: p.name, ...layDown(p) })).sort((a, b) => b.size[1] - a.size[1]);
  const wide = Math.max(...flat.map((p) => p.size[0]), 1.25 * Math.sqrt(flat.reduce((n, p) => n + (p.size[0] + room) * (p.size[1] + room), 0)));
  let x = 0, y = 0, row = 0;
  const lines = [], num = (n) => String(Math.round(n * 1000) / 1000);
  for (const p of flat) {
    if (x && x + p.size[0] > wide) { x = 0; y += row + room; row = 0; }
    lines.push(`${p.name} = ${p.name}${p.turn ? ` | ${p.turn}` : ""} | align_z0(0) | align(x, min, ${num(x)}) | align(y, min, ${num(y)})`);
    x += p.size[0] + room; row = Math.max(row, p.size[1]);
  }
  return lines.join("\n");
}
