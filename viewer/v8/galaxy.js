// The notes as a galaxy: every note a star, every link a line. Written for this project.
//
// graph-data.js (made by the server from the notes) brings GRAPH: { brand, groups: { kind: { c: colour, name, major } }, nodes: [{ label, g: kind, p: text }],
// links: [{ s, t }] }. 3d-force-graph finds a place for everything and draws it; this file decides what is lit, named and coloured, where the camera stands, and
// how a new note is born. The panel on the left and the filter on the right are galaxy-side.js. The other scripts use window.__os (at the end of this file).
import * as THREE from "three";
import ForceGraph3D from "3d-force-graph";
import SpriteText from "three-spritetext";
import { sidePanel, noteCard, plain } from "/v8/galaxy-side.js";

const $ = (id) => document.getElementById(id);
export const THEMES = {                                   // what is behind, the lines, and what is lit
  Workshop: { sky: "#04050a", line: "#42537a", lit: "#34d399" },
  Obsidian: { sky: "#0d0d16", line: "#5b5689", lit: "#a78bfa" },
  Matrix: { sky: "#010803", line: "#1f6b40", lit: "#22c55e" },
  Midnight: { sky: "#060914", line: "#3a5170", lit: "#38bdf8" },
};
const COLD_TO_HOT = ["#27548f", "#3f83c9", "#60a5fa", "#ffd34d", "#fb923c", "#ff5d3b"], DARK = "#11161f", DIM = "#1c2433", NEWBORN = "#3ee6a8";

// ---------------------------------------------------------------- the notes and who is linked to whom
const kinds = GRAPH.groups || {};
/** A kind of note, also one that the server has not described. */
export const kindOf = (g) => kinds[g] || { c: "#8aa39b", name: String(g || ""), major: false };
const near = GRAPH.nodes.map(() => new Set());            // note -> its neighbours
const join = (a, b) => { near[a].add(b); near[b].add(a); };
const ends = GRAPH.nodes.map(() => 0);                    // how many links end there (two notes can be linked twice)
for (const { s, t } of GRAPH.links) { join(s, t); ends[s]++; ends[t]++; }
const most = Math.max(1, ...ends);
const parts = (hex) => [1, 3, 5].map((at) => parseInt(hex.slice(at, at + 2), 16));
function heat(n) {
  const at = Math.sqrt(n / most) * (COLD_TO_HOT.length - 1), i = Math.min(COLD_TO_HOT.length - 2, Math.floor(at)), [cold, hot] = [parts(COLD_TO_HOT[i]), parts(COLD_TO_HOT[i + 1])];
  return `rgb(${cold.map((v, k) => Math.round(v + (hot[k] - v) * (at - i))).join()})`;
}
const data = {
  nodes: GRAPH.nodes.map(({ label, g, p }, id) => ({ id, label, g, p: p || "", dg: ends[id], val: 1 + 1.6 * Math.sqrt(ends[id]), heat: heat(ends[id]) })),
  links: GRAPH.links.map(({ s, t }) => ({ source: s, target: t })),
};
const idOf = (end) => (end && end.id !== undefined ? end.id : end);          // the engine replaces the numbers in a link with the notes themselves
const noteAt = (end) => (end && end.g ? end : data.nodes[idOf(end)]);

function around(id, steps) {
  let edge = [id];
  const found = new Set(edge);
  while (steps-- > 0) { edge = edge.flatMap((x) => [...near[x]]).filter((x) => !found.has(x) && found.add(x)); }
  return found;
}
/** The shortest way from one note to another along the links, or null. */
function way(from, to) {
  const cameFrom = new Map([[from, null]]);
  for (const at of cameFrom.keys()) {                     // a Map keeps its order while it grows: this is the queue
    if (at === to) { const steps = []; for (let x = at; x !== null; x = cameFrom.get(x)) steps.unshift(x); return steps; }
    for (const next of near[at]) if (!cameFrom.has(next)) cameFrom.set(next, at);
  }
  return null;
}

// ---------------------------------------------------------------- what is being looked at
export const look = { note: null, steps: 1, way: null, set: null, word: "", alone: false, byHeat: false, names: true, flow: true, off: new Set(), theme: THEMES.Workshop };
let touched = false;                                      // somebody has moved something: the first camera move at the start leaves them alone
/** Work out what is lit: the way between two notes, a note and what is around it, or a chosen handful. null: everything. */
function light(set = look.way ? new Set(look.way) : look.note ? around(look.note.id, look.steps) : null) { look.set = set; repaint(); side.inspect(); }

const fits = (n) => n.label.toLowerCase().includes(look.word);
const isLit = (n) => (look.set ? look.set.has(n.id) : !look.word || fits(n));
function lineLit(l) {
  const [a, b] = [idOf(l.source), idOf(l.target)];
  if (!look.set) return !look.word;
  if (look.way) return Math.abs(look.way.indexOf(a) - look.way.indexOf(b)) === 1 && look.set.has(a) && look.set.has(b);
  return look.set.has(a) && look.set.has(b);
}
const paint = {
  nodeColor: (n) => (isLit(n) ? (look.byHeat ? n.heat : kindOf(n.g).c) : look.set ? DARK : DIM),
  nodeVisibility: (n) => !look.off.has(n.g) && (!look.alone || !!look.set?.has(n.id)),
  linkVisibility: (l) => [l.source, l.target].every((end) => { const n = noteAt(end); return n && paint.nodeVisibility(n); }),
  linkColor: (l) => (lineLit(l) ? look.theme.lit : look.set ? "#0d1119" : look.theme.line),
  linkWidth: (l) => (look.set && lineLit(l) ? .9 : 0),
  linkDirectionalParticles: (l) => (!look.flow ? 0 : look.set ? (lineLit(l) ? 3 : 0) : [l.source, l.target].every((end) => kindOf(noteAt(end)?.g).major) ? 1 : 0),
  nodeThreeObject: name,
};
/** The name under a star: of what is lit, of what was searched for, otherwise only of the large ones. */
function name(n) {
  if (!(look.set ? look.set.has(n.id) : look.word ? fits(n) : look.names && kindOf(n.g).major && n.dg >= 4)) return undefined;
  const chosen = n === look.note, tag = new SpriteText(n.label);
  Object.assign(tag, { color: chosen ? "#ffffff" : "#e6ebf2", fontWeight: chosen ? "700" : "500", textHeight: Math.min(chosen ? 9 : 7, (chosen ? 4.5 : 3.2) + .12 * n.dg) });
  tag.position.y = -4 - 1.1 * n.val;
  tag.material.depthWrite = false;
  return tag;
}

const graph = ForceGraph3D({ controlType: "orbit", rendererConfig: { antialias: true, preserveDrawingBuffer: true } })($("g"))
  .graphData(data).showNavInfo(false).enableNodeDrag(false).backgroundColor(look.theme.sky)
  .nodeVal((n) => n.val).nodeRelSize(4).nodeResolution(12).nodeOpacity(.95).nodeThreeObjectExtend(true)
  .linkOpacity(.28).linkDirectionalParticleSpeed(.0035).linkDirectionalParticleWidth(1.5).linkDirectionalParticleColor(() => look.theme.lit)
  .nodeLabel((n) => `<div class="star-tip">${plain(n.label)}<br><small>${plain(kindOf(n.g).name)} · ${n.dg} links · click to look at it</small></div>`)
  .onNodeClick((n, e) => (e?.shiftKey && look.note && n !== look.note && between(look.note, n)) || focus(n))
  .onNodeRightClick((n, e) => { e?.preventDefault?.(); card.show(n, e); })
  .onBackgroundClick(() => { clear(); card.hide(); });
/** The engine asks again for every note and line only when it is handed the function anew. */
export function repaint() { for (const [what, f] of Object.entries(paint)) graph[what](f); }

/** Look at one note: it and what is around it are lit, and the camera flies there. */
export function focus(n) {
  touched = true;
  Object.assign(look, { note: n, way: null });
  light();
  // a note with many links is seen from further away. Along the line from the middle of the galaxy, so that nothing stands in front of it.
  const from = Math.min(560, Math.max(220, 220 + 30 * Math.sqrt(n.dg || 1))), out = 1 + from / Math.hypot(n.x || 1, n.y || 1, n.z || 1);
  graph.cameraPosition({ x: n.x * out, y: n.y * out, z: n.z * out }, n, 1200);
}
function between(a, b) {
  const steps = way(a.id, b.id);
  if (steps) { touched = true; look.way = steps; light(); }
  return !!steps;
}
export function clear() { Object.assign(look, { note: null, way: null, alone: false }); light(); }
/** Several notes at once, when an answer comes out of more than one. */
function lightNodes(ids) {
  const some = [...new Set(ids || [])].filter((id) => data.nodes[id]);
  if (some.length === 1) return focus(data.nodes[some[0]]);
  if (!some.length) return;
  touched = true;
  Object.assign(look, { note: null, way: null, alone: false });
  light(new Set(some));
  graph.zoomToFit(1100, 80, (n) => look.set?.has(n.id));
}
/** Show only what is lit. */
export function alone(on = !look.alone) {
  look.alone = on;
  repaint(); side.inspect();
  if (on) graph.zoomToFit(900, 60, (n) => look.set.has(n.id));
}
export function dress(theme) {
  look.theme = theme;
  document.documentElement.style.setProperty("--accent", theme.lit);
  graph.backgroundColor(theme.sky);
  scene.fog.color.set(theme.sky);
  repaint();
}

// ---------------------------------------------------------------- the sky: stars that never move, in three sizes, mostly white. They keep their colours in every theme.
const scene = graph.scene(), sky = new THREE.Group(), sharp = Math.min(2, devicePixelRatio || 1);
scene.fog = new THREE.FogExp2(look.theme.sky, .00055);
const glow = (() => {                                     // a soft disc; without it a star is a square
  const c = Object.assign(document.createElement("canvas"), { width: 32, height: 32 }), x = c.getContext("2d"), g = x.createRadialGradient(16, 16, 0, 16, 16, 16);
  for (const [at, a] of [[0, 1], [.3, .9], [1, 0]]) g.addColorStop(at, `rgba(255,255,255,${a})`);
  x.fillStyle = g; x.fillRect(0, 0, 32, 32);
  return new THREE.CanvasTexture(c);
})();
for (const [count, size, opacity] of [[1100, 2.6, .6], [520, 3.8, .85], [140, 5.2, 1]]) {
  const where = [], colour = [];
  for (let i = 0; i < count; i++) {
    const far = 900 + 1600 * Math.random(), turn = 2 * Math.PI * Math.random(), up = 2 * Math.random() - 1, flat = Math.sqrt(1 - up * up);
    where.push(far * flat * Math.cos(turn), far * flat * Math.sin(turn), far * up);
    colour.push(...(Math.random() > .15 ? [1, 1, 1] : Math.random() < .5 ? [.75, .82, 1] : [1, .86, .75]));
  }
  const shape = new THREE.BufferGeometry();
  shape.setAttribute("position", new THREE.Float32BufferAttribute(where, 3));
  shape.setAttribute("color", new THREE.Float32BufferAttribute(colour, 3));
  const stars = new THREE.Points(shape, new THREE.PointsMaterial({ size: size * sharp, sizeAttenuation: false, vertexColors: true, map: glow, alphaTest: .01, fog: false, transparent: true, depthWrite: false, opacity }));
  stars.userData = { size, opacity };
  sky.add(stars);
}
scene.add(sky);
export const stars = {
  show(on) { sky.visible = on; },
  bright(k) { for (const { material: m, userData: u } of sky.children) { m.size = u.size * sharp * k; m.opacity = Math.min(1, u.opacity * (.55 + .45 * k)); } },
};

// ---------------------------------------------------------------- what pushes and pulls
const PUSH = -130, REACH = 36;
let moving = 0;
export const forces = {
  push(k) { graph.d3Force("charge").strength(PUSH * k); },
  reach(k) { graph.d3Force("link").distance(REACH * k); },
  /** Let them move once more. Handing over the same notes does it; the library's own d3ReheatSimulation() trips over itself and nothing moves. */
  again() { clearTimeout(moving); moving = setTimeout(() => graph.graphData(data), 120); },
};
forces.push(1); forces.reach(1);
// Notes without links only push each other away. A light pull to the middle holds a young galaxy together; the more links there are, the less it is needed.
const pull = .015 + .085 * (1 - Math.min(1, GRAPH.links.length / Math.max(1, GRAPH.nodes.length)));
let pulled = [];
graph.d3Force("gravity", Object.assign((alpha) => { for (const n of pulled) for (const [at, speed] of [["x", "vx"], ["y", "vy"], ["z", "vz"]]) n[speed] -= (n[at] || 0) * pull * alpha; }, { initialize: (nodes) => { pulled = nodes; } }));

// ---------------------------------------------------------------- the camera
const controls = graph.controls();
let turning = true;
export function turn(on) { turning = controls.autoRotate = on; }
controls.autoRotateSpeed = .5;
turn(true);
controls.addEventListener("start", () => { touched = true; controls.autoRotate = false; });          // not while somebody holds it
controls.addEventListener("end", () => { controls.autoRotate = turning; });

/** Where the camera sees the whole galaxy, a little larger than the window. The outermost notes don't count: one that flew off would push everything into the distance. */
function overview() {
  const placed = data.nodes.filter((n) => n.x != null);
  if (!placed.length) return null;
  const reach = (axis) => { const v = placed.map((n) => n[axis]).sort((a, b) => a - b), at = (q) => v[Math.floor((v.length - 1) * q)]; return { mid: (at(.05) + at(.95)) / 2, half: (at(.95) - at(.05)) / 2 }; };
  const [x, y, z] = ["x", "y", "z"].map(reach), eye = graph.camera(), wide = eye.aspect || 1.8, slope = Math.tan((eye.fov * Math.PI) / 360);
  let away = Math.max(y.half, x.half / wide, 20) / (1.3 * slope) + .6 * z.half;
  if (placed.length < 20) {                               // a handful of notes: every one of them has to be in the picture, however it turns
    const ball = 30 + Math.max(...placed.map((n) => Math.hypot(n.x - x.mid, n.y - y.mid, (n.z || 0) - z.mid)));
    away = Math.max(away, 160, (1.15 * ball) / Math.sin(Math.atan(slope * Math.min(1, wide))));
  }
  const tgt = { x: x.mid, y: y.mid, z: z.mid };
  return { pos: { ...tgt, z: z.mid + away }, tgt };
}
let arrived = false;
function arrive() {
  if (arrived) return;
  arrived = true;
  setTimeout(() => {
    const home = !touched && overview();
    if (!home) return;
    graph.cameraPosition(home.pos, home.tgt, 800);
    window.__os.homeCam = home;                           // the gestures come back to this. Computed, not read from the camera: in a hidden tab the flight stands still
  }, 800);
}
graph.cameraPosition({ x: 0, y: 0, z: 800 });
graph.onEngineStop(arrive);
setTimeout(arrive, 9000);
export function fit() { arrived = true; graph.zoomToFit(1000, 90); }
export const picture = () => graph.renderer().domElement.toDataURL("image/png");

// ---------------------------------------------------------------- a note is born while the page is open
const placedAt = (n) => n && [n.x, n.y, n.z].every(Number.isFinite);
/** to: the number of the note it belongs to (otherwise the one being looked at). -> its own number */
function addNote(label, text, to, kind) {
  const id = data.nodes.length, home = data.nodes[to] || look.note || data.nodes[0];
  const star = { id, label: label || "New note", g: kinds[kind] ? kind : "note", p: text || "", dg: 1, val: 3.4, heat: NEWBORN };
  if (placedAt(home)) for (const at of ["x", "y", "z"]) star[at] = home[at] + 26 * (Math.random() - .5);          // beside it, not somewhere out there at the end of a long line
  data.nodes.push(star);
  near.push(new Set());
  if (home) { data.links.push({ source: id, target: home.id }); join(id, home.id); }
  graph.graphData(data);                                  // once: every time starts the pushing and pulling over again

  // Fly there once it has a place: a camera sent to nowhere shows nothing any more.
  let tries = 0;
  const visit = () => { if (placedAt(star)) focus(star); else if (tries++ < 25) setTimeout(visit, 80); else if (home) focus(home); };
  setTimeout(visit, 90);
  // It flares up and settles, in its own green. Only the drawn ball is touched, never the engine's data.
  let began = 0, own = null;
  const flare = (now) => {
    const ball = star.__threeObj;
    if (!ball) return requestAnimationFrame(flare);
    began = began || now;
    if (!own && ball.material) { own = ball.material = ball.material.clone(); own.color.set(NEWBORN); own.emissive?.set("#1f8f68"); }          // a copy: notes of one colour share theirs
    const left = Math.max(0, 1 - (now - began) / 1800);
    ball.scale.setScalar(1 + 2.4 * left * (.55 + .45 * Math.sin(14 * (1 - left))));
    if (left) requestAnimationFrame(flare);
  };
  requestAnimationFrame(flare);
  setTimeout(repaint, 2600);
  return id;
}

// ---------------------------------------------------------------- together
export { data, near, ends };
const card = noteCard(kindOf);
export const heard = { find: (word) => data.nodes.filter((n) => n.label.toLowerCase().includes(word)).sort((a, b) => b.dg - a.dg) };
const side = sidePanel({ look, data, near, kindOf, kinds, THEMES, stars, forces, focus, clear, light, repaint, dress, turn, fit, alone, picture, find: heard.find, brand: GRAPH.brand });
repaint();
addEventListener("keydown", (e) => { if (e.key === "Escape") card.hide(); });
$("g").addEventListener("contextmenu", (e) => e.preventDefault());

window.__os = { Graph: graph, data, onNodeClick: (n) => focus(n), clearFocus: clear, addNote, lightNodes, showNodeCard: card.show, hideNodeCard: card.hide,
  get focusNode() { return look.note; }, get litSet() { return look.set; }, get searchTerm() { return look.word; }, get colorMode() { return look.byHeat ? "heat" : "type"; }, get isolateOn() { return look.alone; } };
