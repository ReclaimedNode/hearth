// The Bench's workshop floor: a worker that turns a script into solids. It loads the engine (Sculta, somebody else's program under the GPL, handed out unchanged by the server) and
// speaks with the page by messages only. A script that never ends is ended by the page, which stops this worker and starts another. Written for this project.
//   in   { n, cmd: "make", code }                    out  { n, ok, code: the script as it was really made, left: how many roundings were left out, pieces: [{ name, min, max, volume, color, metal, rough, pos, nor, idx }], clash: [[a, b]], where: [what they share, in words], doubts: [text], ms } or { n, ok: false, error }
//   in   { n, cmd: "save", code, format, flat }      out  { n, ok, bytes }
import { loadSculta } from "/bench/engine/edge.mjs";
import { plate } from "/v8/bench-fit.js";

let engine = null;
const ready = async () => { if (!engine || engine._trapped) engine = await loadSculta("/bench/engine/sculta.wasm", { fresh: true }); return engine; };

/** The solids with their materials, out of the engine's GLB. There y is up and it counts in metres; here z is up and it is millimetres. */
function read(bytes) {
  const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength), long = view.getUint32(12, true), d = JSON.parse(new TextDecoder().decode(bytes.subarray(20, 20 + long))), start = 28 + long;
  const numbers = (i) => {
    const a = d.accessors[i], v = d.bufferViews[a.bufferView], at = start + (v.byteOffset || 0) + (a.byteOffset || 0), n = a.count * (a.type === "VEC3" ? 3 : 1), wide = a.componentType === 5123 ? 2 : 4;
    const piece = bytes.slice(at, at + n * wide).buffer;
    return a.componentType === 5126 ? new Float32Array(piece) : wide === 2 ? Uint32Array.from(new Uint16Array(piece)) : new Uint32Array(piece);
  };
  const out = [];
  for (const node of d.nodes || []) {
    const mesh = d.meshes?.[node.mesh];
    if (!mesh) continue;
    const t = node.translation || [0, 0, 0], q = node.rotation || [0, 0, 0, 1], s = node.scale || [1, 1, 1];
    const turn = (x, y, z) => { const [a, b, c, w] = q, u = 2 * (b * z - c * y), v = 2 * (c * x - a * z), r = 2 * (a * y - b * x); return [x + w * u + b * r - c * v, y + w * v + c * u - a * r, z + w * r + a * v - b * u]; };
    const pos = [], nor = [], idx = [];
    let look = {};
    for (const prim of mesh.primitives) {
      const p = numbers(prim.attributes.POSITION), n = numbers(prim.attributes.NORMAL), i = numbers(prim.indices), first = pos.length / 3;
      for (let k = 0; k < p.length; k += 3) {
        const [x, y, z] = turn(p[k] * s[0], p[k + 1] * s[1], p[k + 2] * s[2]), [a, b, c] = turn(n[k], n[k + 1], n[k + 2]);
        pos.push((x + t[0]) * 1000, -(z + t[2]) * 1000, (y + t[1]) * 1000); nor.push(a, -c, b);
      }
      for (const k of i) idx.push(k + first);
      look = d.materials?.[prim.material]?.pbrMetallicRoughness || {};
    }
    out.push({ name: node.name || mesh.name, pos: new Float32Array(pos), nor: new Float32Array(nor), idx: new Uint32Array(idx), color: (look.baseColorFactor || [.3, .3, .3]).slice(0, 3), metal: look.metallicFactor ?? 0, rough: look.roughnessFactor ?? .5 });
  }
  return out;
}

const DOUBT = { THIN_WALL: "thin wall", FLOATING_SHELL: "loose piece", OVERLAPPING_SHELLS: "loose piece", SELF_INTERSECTION: "cuts through itself", INVALID_SOLID: "not solid" };
/** Shapes that were only a step on the way to another one, but have the name of a piece: that one is made from them (they are no tool that cuts), and they lie wholly inside it. */
function steps(code, pieces) {
  let whole = code.replace(/#[^\n]*/g, "").replace(/\n[ \t]*\|/g, " |");
  for (let at; (at = /\b(?:cut|intersect|cut2d)\(/.exec(whole));) {                               // what is cut away or cut with doesn't count
    let deep = 1, end = at.index + at[0].length;
    while (deep && end < whole.length) { deep += whole[end] === "(" ? 1 : whole[end] === ")" ? -1 : 0; end++; }
    whole = `${whole.slice(0, at.index)}gone${whole.slice(end)}`;
  }
  const made = (name) => [...whole.matchAll(new RegExp(`^${name}[ \\t]*=(?!=)(.*)$`, "gm"))].map((m) => m[1]).join(" ");
  const inside = (a, b) => [0, 1, 2].every((n) => a.min[n] >= b.min[n] - .01 && a.max[n] <= b.max[n] + .01);
  return pieces.filter((a) => pieces.some((b) => a !== b && inside(a, b) && new RegExp(`(?<![\\w"])${a.name}(?![\\w"])`).test(made(b.name)))).map((a) => a.name);
}
/** The script without one rounding that the engine refused: edges are for the looks, and no part should fail because of one. -> the scripts to try, the likeliest first */
function withoutBevel(code, line) {
  const rows = code.split("\n"), out = [];
  let from = line - 1, to = line - 1;
  while (from > 0 && /^\s*\|/.test(rows[from])) from--;
  while (to + 1 < rows.length && /^\s*\|/.test(rows[to + 1])) to++;
  const before = rows.slice(0, from).join("\n"), part = rows.slice(from, to + 1).join("\n"), after = rows.slice(to + 1).join("\n"), here = rows.slice(from, line - 1).join("\n").length;
  for (const m of part.matchAll(/\|\s*bevel\(/g)) {
    let deep = 1, end = m.index + m[0].length;
    while (deep && end < part.length) { deep += part[end] === "(" ? 1 : part[end] === ")" ? -1 : 0; end++; }
    out.push({ near: m.index >= here ? 0 : 1, code: [before, part.slice(0, m.index) + part.slice(end), after].join("\n") });
  }
  return out.sort((a, b) => a.near - b.near).map((x) => x.code);
}
const trial = (e, code) => { try { return once(e, code); } catch (err) { if (e._trapped) throw err; return { ok: false, error: String(err?.message || err).slice(0, 900) }; } };
/** Something with a colour of its own that nothing else is made of is a finished piece, also when its name begins with _ like a helper's. */
function named(code) {
  const text = code.replace(/#[^\n]*/g, "").replace(/\n[ \t]*\|/g, " |");
  for (const m of text.matchAll(/^_(\w+)[ \t]*=(?!=)[^\n]*\|[ \t]*mat\(/gm)) {
    const uses = (name) => (text.match(new RegExp(`(?<![\\w"])${name}(?![\\w"])`, "g")) || []).length;
    if (uses(`_${m[1]}`) === 1 && !uses(m[1]) && /^[a-zA-Z]/.test(m[1])) code = code.replace(new RegExp(`(?<!\\w)_${m[1]}(?!\\w)`, "g"), m[1]);
  }
  return code;
}
function make(e, code) {
  code = named(code);
  let r = trial(e, code), left = 0;
  for (let n = 0; n < 8 && !r.ok; n++) {
    const line = Number(/^line (\d+):[^\n]*?bevel\(\)/.exec(r.error)?.[1] || 0);
    if (!line) break;
    let better = null;
    for (const c of withoutBevel(code, line)) { const t = trial(e, c); if (t.ok || t.error !== r.error) { better = [c, t]; break; } }
    if (!better) break;
    [code, r] = better; left++;
  }
  return r.ok ? { ...whole(e, code, r), left } : r;
}
/** What is made, without the steps on the way. code: the script as it was really made. */
function whole(e, code, first) {
  const gone = first.pieces.length > 1 ? steps(code, first.pieces) : [];
  if (!gone.length || gone.length >= first.pieces.length) return { ...first, code };
  const all = `${code}\n${gone.map((n) => `del("${n}")`).join("\n")}`, second = trial(e, all);
  return second.ok ? { ...second, code: all } : { ...first, code };
}
function once(e, code) {
  let s = e.createSession();
  const t0 = performance.now();
  try {
    let o;
    try { o = s.eval(code, { strict: true, unit: "mm" }); } catch (err) {
      if (e._trapped || !/BOOLEAN_APPROXIMATE/.test(err.message)) throw err;
      s.free(); s = e.createSession(); o = s.eval(code, { strict: false, unit: "mm" });                  // a cut that lies exactly on a face is moved by a hair: too little for any printer
      if (Object.values(o.parts || {}).some((p) => !p.watertight || p.non_manifold_edges)) throw err;
    }
    if (!o.ok) return { ok: false, error: String(o.error || o.text || "the script was refused").slice(0, 900) };
    const names = Object.keys(o.parts || {});
    if (!names.length) return { ok: false, error: "the script makes no part: a name without _ has to hold a solid" };
    if (names.length > 40) return { ok: false, error: `the script makes ${names.length} parts: 40 is the most. Join what belongs together with add` };
    const lint = s.lint({ profile: "print" }), solid = new Map(read(s.exportSceneBytes("glb")).map((p) => [p.name, p]));
    const pieces = names.map((n) => { const f = o.parts[n], p = solid.get(n); return p && { ...p, min: f.bbox_min, max: f.bbox_max, volume: f.volume }; }).filter(Boolean);
    if (pieces.length < names.length) return { ok: false, error: "a part came out empty" };
    const num = (v) => String(Math.round(v * 10) / 10), box = (f) => ["x", "y", "z"].map((a, i) => `${a} ${num(f.bbox_min[i])} to ${num(f.bbox_max[i])}`).join(", ");
    const clash = [], where = [];
    for (const { a, b } of (lint.contacts || []).filter((c) => c.kind === "Intersecting").slice(0, 8)) {       // how much, and where: without that nobody can put it right
      let shared = null;
      try { shared = s.eval(`shared_room = ${a} | intersect(${b})`, { strict: true, unit: "mm" }).parts?.shared_room; } catch { /* only an edge touches */ }
      try { s.eval('del("shared_room")', { strict: true, unit: "mm" }); } catch { /* it never was */ }
      if (shared && shared.volume < .5) continue;                                                   // a touch, not a clash
      clash.push([a, b]); where.push(shared ? `${a} and ${b} share ${num(shared.volume)} mm³ at ${box(shared)}` : `${a} and ${b} run through each other`);
    }
    if (where.length) where.push(`the pieces lie at: ${names.map((n) => `${n} ${box(o.parts[n])}`).join("; ")}`);
    return { ok: true, pieces, clash, where, ms: Math.round(performance.now() - t0),
      doubts: (lint.findings || []).filter((f) => DOUBT[f.code]).map((f) => `${f.part}: ${DOUBT[f.code]}`).slice(0, 4) };
  } finally { s.free(); }
}
function save(e, code, format, flat) {
  const s = e.createSession();
  try {
    let text = code;
    if (flat) { const m = make(e, code); if (!m.ok) return m; text = `${m.code}\n${plate(m.pieces)}`; } else { const m = make(e, code); if (m.ok) text = m.code; }
    const o = s.eval(text, { strict: false, unit: "mm" });
    return o.ok ? { ok: true, bytes: s.exportSceneBytes(format) } : { ok: false, error: String(o.error || o.text).slice(0, 600) };
  } finally { s.free(); }
}

let line = Promise.resolve();                         // one after the other
onmessage = ({ data }) => {
  line = line.then(async () => {
    let r;
    try { const e = await ready(); r = data.cmd === "save" ? save(e, String(data.code), String(data.format), !!data.flat) : make(e, String(data.code)); } catch (err) { r = { ok: false, error: String(err?.message || err).slice(0, 900), broken: !engine }; }
    postMessage({ n: data.n, ...r }, (r.pieces || []).flatMap((p) => [p.pos.buffer, p.nor.buffer, p.idx.buffer]).concat(r.bytes ? [r.bytes.buffer] : []));
  });
};
