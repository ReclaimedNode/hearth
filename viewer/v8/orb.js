// orb.js: Jarvis himself, as a sphere of light. Written for this project (2.0.0), from the household's brief; no ring art from anywhere else.
//   idle: turns slowly, breathes · listening: brighter, rings go out · thinking: quicker, shimmering · speaking: swells with his voice
//   Each person picks the look and the colour: the small button beside ORB / CUBE / FACE, or "make the orb green", "orb look geodesic".
//   Kept on the server for that person (GET and POST /api/orb), so it follows them to every device.
//   hearing: brighter still, and it swells with the voice of whoever is talking to it
// desk.js gives #j-orb the class is-idle, is-listen, is-hear, is-think or is-speak, and window.__voiceLevel (0..1) while he talks.
// Without 3D graphics the same sphere is drawn flat. Nothing here loads anything from another host.
const STATES = {            // what each state asks for; the page eases from one to the next
  //            spin   breath  jitter  shimmer  push   core   ring
  idle:      { spin: .10, breath: .030, jitter: .000, shimmer: .10, push: .00, core: .55, ring: 0 },
  listening: { spin: .16, breath: .018, jitter: .002, shimmer: .22, push: .05, core: .80, ring: 1 },
  hearing:   { spin: .28, breath: .010, jitter: .004, shimmer: .55, push: .36, core: 1.0, ring: 1 },
  thinking:  { spin: .62, breath: .012, jitter: .022, shimmer: 1.0, push: .00, core: .62, ring: 0 },
  speaking:  { spin: .22, breath: .016, jitter: .003, shimmer: .30, push: .34, core: .85, ring: 0 },
};
const LOOKS = {             // points on the sphere, links per point, dot size, line strength
  network:  { points: 760,  links: 3, size: 7.0, line: .42 },
  geodesic: { points: 0,    links: 0, size: 8.5, line: .60 },     // a subdivided icosahedron: its own edges are the links
  nebula:   { points: 3600, links: 0, size: 3.6, line: .30 },     // a dense cloud; only a few long filaments
};
const COLORS = {            // the bright colour, and the deep one behind it
  cyan: ["#3fe0ff", "#1f4fff"], violet: ["#c39bff", "#6a2bff"], emerald: ["#4ff0b0", "#0a8f6a"], amber: ["#ffc04d", "#e2571c"], rose: ["#ff8fb4", "#d61f6b"], silver: ["#e6eef5", "#6b7f96"],
};
const NAMES = { cyan: /cyan|blue|default|normal/, violet: /violet|purple/, emerald: /emerald|green/, amber: /amber|orange|gold|yellow/, rose: /rose|pink|red/, silver: /silver|white|gr[ae]y/ };
const SAID = { idle: "idle", listen: "listening", hear: "hearing", think: "thinking", speak: "speaking" };
const ROOM = 1.5;                       // the canvas is this much larger than the orb's box, so a loud word or a ring is never cut off
const box = document.getElementById("j-orb"), calm = matchMedia("(prefers-reduced-motion: reduce)");
let state = "idle", choice = { look: "nebula", color: "cyan" }, view = null;

// ============================================================ geometry: points on a unit sphere and the links between them
function fibonacci(n) {
  const out = [], golden = Math.PI * (3 - Math.sqrt(5));
  for (let i = 0; i < n; i++) { const y = 1 - 2 * (i + .5) / n, r = Math.sqrt(1 - y * y), a = i * golden; out.push([Math.cos(a) * r, y, Math.sin(a) * r]); }
  return out;
}
function neighbours(pts, k) {                                     // each point to its k nearest, every link once
  const seen = new Set(), out = [];
  pts.forEach((p, i) => pts.map((o, j) => [j, (p[0] - o[0]) ** 2 + (p[1] - o[1]) ** 2 + (p[2] - o[2]) ** 2]).sort((a, b) => a[1] - b[1]).slice(1, k + 1).forEach(([j]) => {
    const key = i < j ? i * 1e5 + j : j * 1e5 + i;
    if (!seen.has(key)) { seen.add(key); if ((i * 7 + j * 13) % 10 < 8) out.push([i, j]); }       // leave a few out, so it isn't a cage
  }));
  return out;
}
function icosphere(THREE, detail) {
  const p = new THREE.IcosahedronGeometry(1, detail).attributes.position, id = new Map(), pts = [], links = new Set();
  const at = (i) => { const v = [p.getX(i), p.getY(i), p.getZ(i)], key = v.map((x) => x.toFixed(4)).join(); if (!id.has(key)) { id.set(key, pts.length); pts.push(v); } return id.get(key); };
  for (let i = 0; i < p.count; i += 3) { const t = [at(i), at(i + 1), at(i + 2)]; for (let e = 0; e < 3; e++) links.add([t[e], t[(e + 1) % 3]].sort((a, b) => a - b).join()); }
  return { pts, links: [...links].map((s) => s.split(",").map(Number)) };
}
function filaments(pts, n) {                                      // long, sparse links for the nebula look
  const out = [];
  for (let i = 0; i < n; i++) { let a = (i * 977) % pts.length; for (let s = 0; s < 14; s++) { const b = a + (i % 2 ? 55 : 34); if (b >= pts.length) break; out.push([a, b]); a = b; } }
  return out;
}

// ============================================================ shaders: dots and lines share one displacement, so they stay joined
const MOVE = /* glsl */`
  uniform float uTime, uBreath, uJitter, uPush, uLow, uMid, uHigh;
  float wave(vec3 p, float t) { return sin(p.x*3.1+t)*sin(p.y*2.7-t*.8)*.6 + sin(p.z*5.3+t*1.7+p.x*2.)*.4; }
  vec3 move(vec3 n, float seed) {
    float breath = sin(uTime*1.15)*uBreath;
    float voice = uPush*(uLow*.45 + uMid*.75*max(0., wave(n*1.6, uTime*2.6)) + uHigh*.35*max(0., wave(n*4., uTime*5.)));
    vec3 shake = vec3(sin(uTime*23.+seed*91.), sin(uTime*29.+seed*57.), sin(uTime*19.+seed*133.))*uJitter;
    return n*(1. + breath + voice) + shake;
  }`;
const DOTS_V = MOVE + /* glsl */`
  attribute float seed; uniform float uSize, uScale; varying float vFace, vSeed, vOut;
  void main() { vec3 p = move(position, seed); vec4 m = modelViewMatrix*vec4(p,1.); vFace = normalize(normalMatrix*position).z; vSeed = seed; vOut = length(p)-1.;
    gl_PointSize = uSize*uScale*(.55+.9*seed)*(1.+max(0.,vOut)*2.2)/-m.z; gl_Position = projectionMatrix*m; }`;
const DOTS_F = /* glsl */`
  uniform vec3 uCyan, uCobalt; uniform float uTime, uShimmer; varying float vFace, vSeed, vOut;
  void main() { float d = length(gl_PointCoord-.5); if (d > .5) discard;
    float dot_ = smoothstep(.5,.0,d); dot_ = dot_*dot_ + smoothstep(.2,.05,d)*.6;
    float twinkle = 1.-uShimmer*.45 + uShimmer*.75*pow(.5+.5*sin(uTime*(2.+vSeed*5.)+vSeed*60.),3.);
    vec3 c = mix(uCobalt, uCyan, clamp(.35+vFace*.55+vOut*2.5,0.,1.)); c = mix(c, vec3(.88,1.,1.), clamp(vOut*2.2,0.,.6));
    gl_FragColor = vec4(c, dot_*twinkle*mix(.16,.95,smoothstep(-.7,.9,vFace))); }`;
const LINES_V = MOVE + /* glsl */`
  attribute float seed, along; varying float vFace, vAlong, vSeed;
  void main() { vFace = normalize(normalMatrix*position).z; vAlong = along; vSeed = seed; gl_Position = projectionMatrix*modelViewMatrix*vec4(move(position, fract(seed*7.13)),1.); }`;
const LINES_F = /* glsl */`
  uniform vec3 uCyan, uCobalt; uniform float uTime, uShimmer, uLine, uMid; varying float vFace, vAlong, vSeed;
  void main() { float run = fract(vAlong*.5 + vSeed*9. - uTime*(.35+vSeed*.5)); float spark = pow(max(0.,1.-abs(run-.5)*4.),3.)*uShimmer;
    vec3 c = mix(uCobalt, uCyan, clamp(.3+vFace*.5+spark,0.,1.));
    gl_FragColor = vec4(c, (uLine*(.55+.5*uMid)+spark*.9)*mix(.10,1.,smoothstep(-.8,.9,vFace))); }`;
const GLOW_V = `varying vec2 v; void main(){ v = uv*2.-1.; gl_Position = projectionMatrix*(modelViewMatrix*vec4(0.,0.,0.,1.) + vec4(position.xy*vec2(length(modelMatrix[0].xyz)),0.,0.)); }`;
const GLOW_F = /* glsl */`
  uniform vec3 uCyan, uCobalt; uniform float uCore, uLevel, uTime; varying vec2 v;
  void main() { float r = length(v); if (r > 1.) discard; float a = atan(v.y,v.x);
    float edge = 1.+.10*uLevel*sin(a*3.+uTime*1.3)+.06*uLevel*sin(a*5.-uTime*2.1);
    float heart = exp(-pow(r*edge*(7.2-3.*uLevel),2.)), halo = exp(-r*edge*(5.4-1.8*uLevel))*(1.-r);
    vec3 c = mix(uCobalt, uCyan, clamp(heart*1.3+halo*.5,0.,1.)); c = mix(c, vec3(.93,1.,1.), heart*.75);
    gl_FragColor = vec4(c, (heart*.85+halo*.8)*uCore*smoothstep(1.,.7,r)); }`;
const RING_F = `uniform vec3 uCyan; uniform float uRing, uTime; varying vec2 v;
  void main(){ float r = length(v), s = 0.; for (int i=0;i<2;i++){ float p = fract(uTime*.42+float(i)*.5); float at = mix(.60,.98,p); s += smoothstep(.012,.0,abs(r-at))*(1.-p)*smoothstep(0.,.12,p); }
    gl_FragColor = vec4(uCyan, s*uRing*.8); }`;

function deepen(hex) {                                             // the deep colour for one somebody picked: same family, richer and darker
  const [R, G, B] = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255), hi = Math.max(R, G, B), lo = Math.min(R, G, B), d = hi - lo;
  const hue = !d ? 210 : 60 * (hi === R ? ((G - B) / d + 6) % 6 : hi === G ? (B - R) / d + 2 : (R - G) / d + 4), sat = d < .12 ? .2 : .85, l = .45, a = sat * Math.min(l, 1 - l);
  return "#" + [0, 8, 4].map((n) => { const k = (n + (hue + 14) / 30) % 12; return Math.round(255 * (l - a * Math.max(-1, Math.min(k - 3, 9 - k, 1)))).toString(16).padStart(2, "0"); }).join("");
}

// ============================================================ the sphere, with three.js
function build(THREE) {
  const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
  renderer.setClearColor(0x000000, 0);
  if (!(renderer.domElement instanceof HTMLCanvasElement)) throw new Error("three.js gave no canvas");      // then the flat one is used
  const scene = new THREE.Scene(), camera = new THREE.PerspectiveCamera(30, 1, .1, 60), orb = new THREE.Group();
  camera.position.z = 8.4; scene.add(orb);
  const u = {}; for (const k of ["uTime", "uBreath", "uJitter", "uPush", "uShimmer", "uLow", "uMid", "uHigh", "uLevel", "uCore", "uRing", "uScale", "uSize", "uLine"]) u[k] = { value: 0 };
  u.uCyan = { value: new THREE.Color() }; u.uCobalt = { value: new THREE.Color() };
  const material = (vertexShader, fragmentShader) => new THREE.ShaderMaterial({ uniforms: u, vertexShader, fragmentShader, transparent: true, depthWrite: false, depthTest: false, blending: THREE.AdditiveBlending });
  const dotsMat = material(DOTS_V, DOTS_F), linesMat = material(LINES_V, LINES_F);
  for (const [m, size] of [[material(GLOW_V, GLOW_F), 3.2], [material(GLOW_V, RING_F), 4.1]]) { const p = new THREE.Mesh(new THREE.PlaneGeometry(size, size), m); p.frustumCulled = false; scene.add(p); }
  const buffer = (list, n) => new THREE.Float32BufferAttribute(list, n);
  return {
    canvas: renderer.domElement,
    look(name) {
      for (const o of [...orb.children]) { orb.remove(o); o.geometry.dispose(); }
      const L = LOOKS[name], ico = name === "geodesic" ? icosphere(THREE, 4) : null;
      const pts = ico ? ico.pts : fibonacci(name === "nebula" ? 2200 : 520), links = ico ? ico.links : L.links ? neighbours(pts, L.links) : filaments(pts, 40);
      const dots = new THREE.BufferGeometry(), lines = new THREE.BufferGeometry();
      dots.setAttribute("position", buffer(pts.flat(), 3)); dots.setAttribute("seed", buffer(pts.map((_, i) => ((i * 7393) % 1009) / 1009), 1));
      lines.setAttribute("position", buffer(links.flatMap(([a, b]) => [...pts[a], ...pts[b]]), 3));
      lines.setAttribute("seed", buffer(links.flatMap((_, i) => { const s = ((i * 4517) % 1013) / 1013; return [s, s]; }), 1)); lines.setAttribute("along", buffer(links.flatMap(() => [0, 1]), 1));
      for (const o of [new THREE.LineSegments(lines, linesMat), new THREE.Points(dots, dotsMat)]) { o.frustumCulled = false; orb.add(o); }
      u.uSize.value = L.size * 1.9; u.uLine.value = L.line;
    },
    color(bright, deep) { u.uCyan.value.set(bright); u.uCobalt.value.set(deep); },
    size(px) { const d = Math.min(devicePixelRatio || 1, 2); renderer.setPixelRatio(d); renderer.setSize(px, px, false); u.uScale.value = px * d / 220; },
    draw(t, now, angle, v) {
      orb.rotation.set(Math.sin(t * .17) * .16, angle, Math.sin(t * .11) * .08);
      const at = { uTime: t, uBreath: now.breath, uJitter: now.jitter, uPush: now.push, uShimmer: now.shimmer, uRing: now.ring, uLow: v, uMid: v * (.7 + .3 * Math.sin(t * 13)), uHigh: v * .5, uLevel: v, uCore: now.core * (1 + .14 * Math.sin(t * 1.15)) + v * .6 };
      for (const k in at) u[k].value = at[k];
      renderer.render(scene, camera);
    },
  };
}
// ============================================================ the same sphere without 3D graphics
function buildFlat() {
  const canvas = document.createElement("canvas"), g = canvas.getContext("2d"), rgb = (h) => [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16)).join();
  let pts = [], links = [], hot = "", deep = "";
  return {
    canvas,
    look(name) { pts = fibonacci(name === "nebula" ? 420 : name === "geodesic" ? 120 : 260); links = name === "nebula" ? [] : neighbours(pts, name === "geodesic" ? 5 : 3); },
    color(a, b) { hot = rgb(a); deep = rgb(b); },
    size(px) { canvas.width = canvas.height = Math.round(px * Math.min(devicePixelRatio || 1, 2)); },
    draw(t, now, angle, v) {
      const W = canvas.width, C = W / 2, R = W * .22, c = Math.cos(angle), s = Math.sin(angle);
      g.clearRect(0, 0, W, W); g.globalCompositeOperation = "lighter";
      const glow = g.createRadialGradient(C, C, 0, C, C, R * (.8 + v * .5)); glow.addColorStop(0, `rgba(${hot},${Math.min(1, now.core)})`); glow.addColorStop(.35, `rgba(${deep},.35)`); glow.addColorStop(1, `rgba(${deep},0)`);
      g.fillStyle = glow; g.fillRect(0, 0, W, W);
      const p = pts.map(([x, y, z], i) => { const k = 1 + Math.sin(t) * now.breath + v * now.push * Math.max(0, Math.sin(x * 5 + t * 3) * Math.sin(y * 4 - t * 2)) + Math.sin(t * 23 + i) * now.jitter; return [C + (x * c + z * s) * R * k, C + y * R * k, z * c - x * s]; });
      g.lineWidth = W / 400; for (const [a, b] of links) { g.strokeStyle = `rgba(${deep},${.2 + .3 * (p[a][2] + 1)})`; g.beginPath(); g.moveTo(p[a][0], p[a][1]); g.lineTo(p[b][0], p[b][1]); g.stroke(); }
      for (const [x, y, z] of p) { g.fillStyle = `rgba(${hot},${.25 + .35 * (z + 1)})`; g.beginPath(); g.arc(x, y, W / 330 * (1.5 + z), 0, 7); g.fill(); }
      if (now.ring > .05) { const q = (t * .42) % 1; g.strokeStyle = `rgba(${hot},${(1 - q) * now.ring * .8})`; g.lineWidth = W / 200; g.beginPath(); g.arc(C, C, R * (1.15 + q * .8), 0, 7); g.stroke(); }
    },
  };
}

// ============================================================ the person's choice
const clean = (c) => (Object.hasOwn(COLORS, c) ? c : /^#[0-9a-f]{6}$/i.test(c || "") ? c.toLowerCase() : null);
function show() {
  const [bright, deep] = COLORS[choice.color] || [choice.color, deepen(choice.color)];
  view.color(bright, deep);
  box.style.setProperty("--hud", bright);                     // the Workshop's label under the orb takes the same colour
  document.querySelectorAll("#orbStyle [data-look]").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.look === choice.look)));
  document.querySelectorAll("#orbStyle [data-color]").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.color === choice.color)));
  const any = document.querySelector("#orbStyle input"); if (any) any.value = bright;
}
function apply(next) {
  if (!view) return;
  const look = Object.hasOwn(LOOKS, next.look) ? next.look : choice.look, color = clean(next.color) || choice.color, fresh = look !== choice.look;
  choice = { look, color };
  if (fresh) view.look(look);
  show();
}
let saving = 0;
function choose(next) {
  apply(next);
  clearTimeout(saving);                                         // dragging through the colour picker saves once, at the end
  saving = setTimeout(() => fetch("/api/orb", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(choice) }).catch(() => {}), 400);
}
function panel() {
  const row = document.getElementById("avatarPick"); if (!row || document.getElementById("orbStyle")) return;
  const style = document.createElement("style");
  style.textContent = `
    #orbStyleBtn{cursor:pointer;padding:0;width:26px;border:1px solid rgba(64,224,255,.22);border-radius:8px;background:conic-gradient(#3fe0ff,#c39bff,#ff8fb4,#ffc04d,#4ff0b0,#3fe0ff)}
    #orbStyle{position:fixed;z-index:90;width:284px;box-sizing:border-box;padding:14px;background:#111722;border:1px solid #2c3b55;border-radius:12px;color:#dfeaf2;font:13px/1.4 -apple-system,"Segoe UI",sans-serif}
    #orbStyle[hidden]{display:none} #orbStyle p{margin:0 0 6px;color:#93a6b8} #orbStyle div{display:flex;flex-wrap:wrap;gap:7px;margin-bottom:12px} #orbStyle div:last-child{margin:0}
    #orbStyle [data-look]{font:inherit;color:inherit;background:#1a2333;border:1px solid #2c3b55;border-radius:8px;padding:5px 9px;cursor:pointer}
    #orbStyle [data-look][aria-pressed=true]{background:#dfeaf2;color:#0b101a}
    #orbStyle [data-color],#orbStyle input{width:30px;height:30px;padding:0;border:2px solid transparent;border-radius:50%;cursor:pointer;background:var(--c);overflow:hidden}
    #orbStyle [data-color][aria-pressed=true]{border-color:#111722;box-shadow:0 0 0 2px #dfeaf2}
    #orbStyle input::-webkit-color-swatch-wrapper{padding:0} #orbStyle input::-webkit-color-swatch{border:0;border-radius:50%}
    :is(#orbStyle button,#orbStyle input,#orbStyleBtn):focus-visible{outline:2px solid #fff;outline-offset:2px}`;
  document.head.append(style);
  const make = (tag, props, ...kids) => { const e = Object.assign(document.createElement(tag), props); e.append(...kids); return e; };
  const card = make("section", { id: "orbStyle", hidden: true }); card.setAttribute("aria-label", "How Jarvis looks");
  const looks = Object.keys(LOOKS).map((k) => { const b = make("button", { type: "button", textContent: k[0].toUpperCase() + k.slice(1), onclick: () => choose({ look: k }) }); b.dataset.look = k; return b; });
  const colors = Object.entries(COLORS).map(([k, [c]]) => { const b = make("button", { type: "button", title: k, onclick: () => choose({ color: k }) }); b.dataset.color = k; b.setAttribute("aria-label", k); b.style.setProperty("--c", c); return b; });
  const any = make("input", { type: "color", title: "Any color", oninput: () => choose({ color: any.value }) }); any.setAttribute("aria-label", "Any color");
  card.append(make("p", { textContent: "Orb look" }), make("div", {}, ...looks), make("p", { textContent: "Orb color" }), make("div", {}, ...colors, any));
  const open = make("button", { type: "button", id: "orbStyleBtn", title: "How Jarvis looks" }); open.setAttribute("aria-label", "How Jarvis looks"); open.setAttribute("aria-expanded", "false");
  const toggle = (on) => {
    card.hidden = !on; open.setAttribute("aria-expanded", String(on)); if (!on) return;
    const r = open.getBoundingClientRect(), h = card.offsetHeight;
    card.style.left = Math.max(8, Math.min(innerWidth - 292, r.right - 284)) + "px"; card.style.top = Math.max(8, r.bottom + 8 + h > innerHeight ? r.top - h - 8 : r.bottom + 8) + "px";
  };
  open.onclick = () => toggle(card.hidden);
  addEventListener("pointerdown", (e) => { if (!card.hidden && !card.contains(e.target) && e.target !== open) toggle(false); });
  addEventListener("keydown", (e) => { if (e.key === "Escape" && !card.hidden) { toggle(false); open.focus(); } });
  row.append(open); document.body.append(card); if (view) show();
}
function voice() {
  const J = window.__jarvis, colorWord = "(cyan|blue|violet|purple|emerald|green|amber|orange|gold|yellow|rose|pink|red|silver|white|gr[ae]y)";
  (window.__jarvisRoutes = window.__jarvisRoutes || []).unshift(     // first: "make ..." also means building things
    { re: new RegExp("^\\s*(?:jarvis[,!]?\\s+)?(?:make|turn|change|set) (?:the |your )?(?:orb|ring)(?:'s)?(?: colou?r)?(?: to)? " + colorWord + "\\s*[.!]*\\s*$", "i"),
      handler: (q, m) => { choose({ color: Object.keys(NAMES).find((k) => NAMES[k].test(m[1].toLowerCase())) }); return J.say(`${m[1][0].toUpperCase() + m[1].slice(1).toLowerCase()} it is, sir.`); } },
    { re: /^\s*(?:jarvis[,!]?\s+)?(?:make|turn|change|set|switch) (?:the |your )?(?:orb|ring)(?: look| style)?(?: to)?(?: the)? (network|geodesic|nebula)\s*[.!]*\s*$/i,
      handler: (q, m) => { choose({ look: m[1].toLowerCase() }); return J.say("As you like, sir."); } });
}

// ============================================================ start
async function start() {
  try { const THREE = await import("three"); view = build(THREE); view.look(choice.look); } catch (e) { view = buildFlat(); view.look(choice.look); }
  view.canvas.setAttribute("aria-hidden", "true");
  view.canvas.style.cssText = `position:absolute;left:50%;top:50%;width:${ROOM * 100}%;height:${ROOM * 100}%;transform:translate(-50%,-50%);pointer-events:none`;
  box.prepend(view.canvas); show();
  const fit = () => { const w = box.clientWidth; if (w) view.size(Math.round(w * ROOM)); };
  new ResizeObserver(fit).observe(box); fit();
  const now = { ...STATES.idle }; let last = performance.now(), angle = 0, level = 0;
  const frame = (ms) => {
    requestAnimationFrame(frame);
    const dt = Math.min(.05, Math.max(0, (ms - last) / 1000)), t = ms / 1000; last = ms;
    if (!box.offsetParent && getComputedStyle(box).display === "none") return;       // the cube or the face is out: nothing to draw
    state = SAID[(box.className.match(/is-(\w+)/) || [])[1]] || "idle";
    const quiet = calm.matches ? .25 : 1, heard = state === "speaking" ? Math.min(1, (window.__voiceLevel || 0) * 1.5) : state === "hearing" ? Math.min(1, .2 + (window.__micLevel || 0) * 7) : state === "listening" ? .12 + .08 * Math.sin(t * 3) : 0;
    for (const k in now) now[k] += (STATES[state][k] - now[k]) * (1 - Math.exp(-dt * 4.5));
    level += (heard - level) * (1 - Math.exp(-dt * (heard > level ? 26 : 9)));
    angle += now.spin * dt * quiet;
    view.draw(t, { ...now, jitter: now.jitter * quiet, push: now.push * quiet }, angle, level);
  };
  requestAnimationFrame(frame);
  window.__orb = { choice: () => ({ ...choice }), choose, state: () => state, flat: !!view.canvas.getContext("2d") };
  const who = (window.KG && window.KG.person && window.KG.person()) || "";
  fetch("/api/orb" + (who ? "?person=" + encodeURIComponent(who) : "")).then((r) => (r.ok ? r.json() : {})).then(apply).catch(() => {});
}
start();
const wait = setInterval(() => { if (view && window.__jarvis && document.getElementById("avatarPick")) { clearInterval(wait); panel(); voice(); } }, 150);
