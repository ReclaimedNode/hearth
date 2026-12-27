// effects.js: light in the galaxy. Written for this project (2.0.0).
//   a ripple when Jarvis wakes · a slow glow in the middle while he thinks
//   "scan my notes for invoices"     a ripple, then the notes that answer stay lit
//   "break down the Q4 plan"         a note and its neighbours, laid out flat in front of you ("reassemble" puts them back)
// Decoration only: if anything here fails, the page carries on without it. Nothing here talks to another host.
//
// mouth.js, ear.js and talk.js call window.__fx: wake(), think(on), audio(event). The ripple and the glow take the orb's colour (orb.js).
import * as THREE from "three";

const STILL = matchMedia("(prefers-reduced-motion: reduce)");
let os = null, J = null, graph = null, thinking = false, core = null, laidOut = null, lit = 0;
const tint = () => { const o = document.getElementById("j-orb"); return (o && getComputedStyle(o).getPropertyValue("--hud").trim()) || "#3fe0ff"; };      // the colour this person gave the orb
const running = new Set();                                   // step(now) functions; one frame loop, only while there is something to move
let frame = 0;
function animate(step) {
  running.add(step);
  frame = frame || requestAnimationFrame(tick);
}
function tick(t) {
  frame = 0;
  for (const step of [...running]) { let more = false; try { more = step(t); } catch (e) { console.warn("[effects]", e); } if (!more) running.delete(step); }
  if (running.size) frame = requestAnimationFrame(tick);
}

// ---------------------------------------------------------------- the ripple
function middle() {
  const c = new THREE.Vector3(), seen = os.data.nodes.filter((n) => Number.isFinite(n.x));
  seen.forEach((n) => c.add(new THREE.Vector3(n.x, n.y, n.z)));
  return seen.length ? c.divideScalar(seen.length) : c;
}
function ripple(ms, reach) {
  if (!graph || STILL.matches || document.hidden) return;
  const mat = new THREE.MeshBasicMaterial({ color: tint(), transparent: true, opacity: 0, side: THREE.DoubleSide, blending: THREE.AdditiveBlending, depthWrite: false });
  const ring = new THREE.Mesh(new THREE.RingGeometry(0.94, 1, 96), mat);
  ring.position.copy(middle());
  graph.scene().add(ring);
  const t0 = performance.now();
  animate((t) => {
    const p = Math.min(1, Math.max(0, (t - t0) / ms));
    ring.quaternion.copy(graph.camera().quaternion);          // always face the viewer
    ring.scale.setScalar(1 + reach * (1 - (1 - p) ** 2));
    mat.opacity = 0.5 * (1 - p);
    if (p < 1) return true;
    ring.removeFromParent(); ring.geometry.dispose(); mat.dispose();
    return false;
  });
}

// ---------------------------------------------------------------- thinking: one soft light that swells and fades
function glowTexture() {
  const c = document.createElement("canvas"); c.width = c.height = 128;
  const g = c.getContext("2d"), r = g.createRadialGradient(64, 64, 0, 64, 64, 64);
  r.addColorStop(0, "rgba(255,255,255,.9)"); r.addColorStop(0.35, "rgba(255,255,255,.28)"); r.addColorStop(1, "rgba(255,255,255,0)");
  g.fillStyle = r; g.fillRect(0, 0, 128, 128);
  return new THREE.CanvasTexture(c);
}
function think(on) {
  if (!graph || thinking === !!on) return;
  thinking = !!on;
  if (!thinking) return;                                      // the running step fades it out
  if (!core) core = new THREE.Sprite(new THREE.SpriteMaterial({ map: glowTexture(), transparent: true, opacity: 0, blending: THREE.AdditiveBlending, depthWrite: false }));
  core.material.color.set(tint());
  core.position.copy(middle());
  if (core.parent) return;
  graph.scene().add(core);
  animate((t) => {
    const beat = STILL.matches ? 0.5 : 0.5 + 0.5 * Math.sin(t / 420);
    core.material.opacity += ((thinking ? 0.35 + 0.3 * beat : 0) - core.material.opacity) * 0.08;
    core.scale.setScalar(120 + 24 * beat);
    if (thinking || core.material.opacity > 0.01) return true;
    core.removeFromParent();
    return false;
  });
}

function errorFlash() {
  const orb = document.getElementById("j-orb");
  if (orb && orb.animate) orb.animate([{ filter: "none" }, { filter: "drop-shadow(0 0 18px #ff5c5c)" }, { filter: "none" }], 700);
}

// ---------------------------------------------------------------- "scan my notes for ..."
async function scan(topic) {
  ripple(2200, 900);
  if (!topic) return J.say(`All ${os.data.nodes.length} notes are here, sir.`);
  J.status("● looking through your notes…");
  const d = await J.post("/chat", { question: "What do I have on " + topic + "?", session: J.session }, 60000).catch(() => null);
  J.status("");
  if (!d || d.error || !d.answer) return J.say((d && d.error) || `I found nothing on ${topic}, sir.`);
  if (d.nodes && d.nodes.length && os.lightNodes) {
    os.lightNodes(d.nodes);
    clearTimeout(lit); lit = setTimeout(() => { try { os.clearFocus(); } catch (e) { /* already clear */ } }, 12000);
  }
  J.setLastNote(d.answer);
  return J.say(d.answer);
}

// ---------------------------------------------------------------- "break down <note>" and "reassemble"
const idOf = (end) => (end && typeof end === "object" ? end.id : end);
function findNote(words) {
  const want = String(words).toLowerCase().match(/[\p{L}\p{N}]+/gu) || [];
  let best = null, score = 0;
  for (const n of os.data.nodes) {
    const have = new Set(String(n.label || "").toLowerCase().match(/[\p{L}\p{N}]+/gu) || []);
    const s = want.filter((w) => w.length > 1 && have.has(w)).length / Math.max(want.length, have.size, 1);
    if (s > score) { score = s; best = n; }
  }
  return best;
}
function release() {
  if (!laidOut) return false;
  for (const n of laidOut) { n.fx = n.fy = n.fz = undefined; }
  laidOut = null;
  graph.d3ReheatSimulation();
  return true;
}
async function breakDown(words) {
  const note = words ? findNote(words) : os.focusNode;
  if (!note) return J.say(words ? `I can't find a note called ${words}, sir.` : "Which note, sir?");
  release();
  const near = new Set();
  for (const l of os.data.links) { const a = idOf(l.source), b = idOf(l.target); if (a === note.id) near.add(b); else if (b === note.id) near.add(a); }
  near.delete(note.id);
  const around = [...near].slice(0, 24).map((id) => os.data.nodes[id]).filter(Boolean);
  const cam = graph.camera(), right = new THREE.Vector3(1, 0, 0).applyQuaternion(cam.quaternion), up = new THREE.Vector3(0, 1, 0).applyQuaternion(cam.quaternion);
  const back = new THREE.Vector3(0, 0, 1).applyQuaternion(cam.quaternion), home = new THREE.Vector3(note.x || 0, note.y || 0, note.z || 0);
  const place = (n, at) => ({ n, from: new THREE.Vector3(n.x || 0, n.y || 0, n.z || 0), to: at });
  const inner = Math.min(8, around.length);                    // the note in the middle, up to 8 round it, the rest in a second circle
  const moves = [place(note, home.clone())].concat(around.map((n, i) => {
    const outer = i >= inner, count = outer ? around.length - inner : inner, a = ((outer ? i - inner : i) / count) * Math.PI * 2 + (outer ? 0.2 : 0);
    return place(n, home.clone().addScaledVector(right, Math.cos(a) * (outer ? 125 : 70)).addScaledVector(up, Math.sin(a) * (outer ? 125 : 70)));
  }));
  laidOut = moves.map((m) => m.n);
  const mine = laidOut, t0 = performance.now();
  const step = (t) => {
    if (laidOut !== mine) return false;                        // put back, or another note asked for, meanwhile
    const p = STILL.matches ? 1 : Math.min(1, Math.max(0, (t - t0) / 900)), e = p * p * (3 - 2 * p);
    for (const { n, from, to } of moves) { const v = from.clone().lerp(to, e); n.fx = v.x; n.fy = v.y; n.fz = v.z; }
    return p < 1;
  };
  animate(step);
  graph.d3ReheatSimulation();
  graph.cameraPosition(home.clone().addScaledVector(back, around.length > 8 ? 380 : 260), home, 900);
  return J.say(around.length ? `${note.label}, sir, and the ${around.length} ${around.length === 1 ? "note" : "notes"} linked to it. Say reassemble when you're done.`
    : `${note.label} stands alone, sir. Nothing links to it yet.`);
}

window.__fx = {
  wake: () => ripple(900, 700), think,
  audio: (event) => { if (event === "error") errorFlash(); },
  state: () => ({ ready: !!graph, thinking, laidOut: laidOut ? laidOut.length : 0 }),
};

// ---------------------------------------------------------------- voice
const HEY = "^\\s*(?:jarvis[,!]?\\s+)?";
const NOT_A_NOTE = /\b(?:web ?site|site|web ?page|homepage|url|domain|app|application|program|software|mac|computer|pc)\b|(?:\.|\bdot )(?:com|net|org|io|ai|app|dev|co|inc)\b/i;     // those are teardown.js's
const breaking = new RegExp(HEY + "(?:break down|take apart|explode|unfold)\\s+(?:the |my )?(.+?)\\s*[.!?]*\\s*$", "i");
const wait = setInterval(() => {
  if (!window.__os || !window.__jarvis) return;
  clearInterval(wait);
  os = window.__os; J = window.__jarvis; graph = os.Graph;
  (window.__jarvisRoutes = window.__jarvisRoutes || []).push(
    { re: new RegExp(HEY + "(?:scan|sweep)\\s+(?:the |my |all my )?(?:notes|vault|brain|galaxy|graph)(?:\\s+for\\s+(.+?))?\\s*[.!?]*\\s*$", "i"), handler: (q, m) => scan((m && m[1]) || "") },
    { re: new RegExp(HEY + "(?:reassemble|put (?:it|them) back)\\b", "i"), handler: () => J.say(release() ? "Back in place, sir." : "Nothing is taken apart, sir.") },
    { re: { test: (q) => breaking.test(q) && !NOT_A_NOTE.test(q), [Symbol.match]: (q) => String(q).match(breaking) },
      handler: (q, m) => breakDown(/^(?:this|it|that)(?: note)?$/i.test(m[1]) ? "" : m[1]) });
}, 100);
