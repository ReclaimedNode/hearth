// kit-mat.js: what things are made of on the Workshop's stage. Written for this project (2.0.0).
//
// The stage has no network, so every surface is worked out here, once, as a small picture that repeats without a seam.
//   RGB  how light or dark, warm or cool each spot is: 128 leaves the maker's colour as it is
//   A    how high it stands, which is what light catches
// Shapes have no paint-by-numbers map, so a surface is projected onto them from three sides and blended (WRAP below).
//
//   SURFACES      the recipes: tile (its size, in metres), relief (how deep), rough, and draw(u, v) -> [height, tone] or [height, r, g, b]
//   W.mat, W.metal, W.plastic, W.fabric, W.rubber, W.pcb, W.glass, W.windowGlass, W.glow, W.nightGlow, W.text     for the builds
//   ctx.mat, ctx.surfaceTex, ctx.surfaceNames ...                                                                 for kit-make.js
const installMaterials = (() => {
  // ================================================================ patterns that repeat
  const TAU = Math.PI * 2, part = (x) => x - Math.floor(x), wave = (x) => Math.sin(x * TAU) / 2 + .5;
  const ramp = (from, to, x) => { const t = Math.min(1, Math.max(0, (x - from) / (to - from))); return t * t * (3 - 2 * t); };
  const wrap = (i, n) => ((i % n) + n) % n;
  /** A fixed "random" number 0..1 for a square of the grid. */
  function dice(x, y, seed) {
    let h = Math.imul(x + 101, 0x9E3779B1) ^ Math.imul(y + 57, 0x85EBCA77) ^ Math.imul(seed + 1, 0xC2B2AE3D);
    h = Math.imul(h ^ (h >>> 15), 0x2C1B3C6D); h = Math.imul(h ^ (h >>> 12), 0x297A2D39);
    return ((h ^ (h >>> 15)) >>> 0) / 2 ** 32;
  }
  /** Soft blotches, `nx` by `ny` of them across the tile. */
  function soft(u, v, seed, nx, ny = nx) {
    const x = u * nx, y = v * ny, x0 = Math.floor(x), y0 = Math.floor(y), s = ramp(0, 1, x - x0), t = ramp(0, 1, y - y0);
    const at = (i, j) => dice(wrap(x0 + i, nx), wrap(y0 + j, ny), seed), top = at(0, 0) * (1 - s) + at(1, 0) * s, low = at(0, 1) * (1 - s) + at(1, 1) * s;
    return top * (1 - t) + low * t;
  }
  /** Blotches with finer blotches on them. */
  function rough(u, v, seed, layers, nx, ny = nx) {
    let sum = 0, all = 0;
    for (let k = 0, w = 1; k < layers; k++, w /= 2) { sum += w * soft(u, v, seed + 31 * k, nx * 2 ** k, ny * 2 ** k); all += w; }
    return sum / all;
  }
  /** Pebbles: how far to the middle of the nearest one, how far from the line between two, and which one it is. */
  function pebbles(u, v, seed, n) {
    const x = u * n, y = v * n, x0 = Math.floor(x), y0 = Math.floor(y); let near = 9, next = 9, id = 0;
    for (let k = 0; k < 9; k++) {
      const i = x0 + (k % 3) - 1, j = y0 + Math.floor(k / 3) - 1, a = wrap(i, n), b = wrap(j, n), d = Math.hypot(i + dice(a, b, seed) - x, j + dice(a, b, seed + 1) - y);
      if (d < near) { next = near; near = d; id = dice(a, b, seed + 2); } else if (d < next) next = d;
    }
    return { mid: near, line: next - near, id };
  }
  /** Laid pieces (bricks, boards, roof tiles): where we are on this piece, how far from its joint, and which one it is. */
  function laid(u, v, seed, cols, rows, shift = .5, wide = cols / rows) {
    const row = Math.floor(v * rows), y = v * rows - row, x = part(u + wrap(row, 2) * shift / cols) * cols, col = Math.floor(x), f = x - col;
    return { x: f, y, id: dice(col, row, seed), row, joint: Math.min(Math.min(f, 1 - f) / wide, Math.min(y, 1 - y)) };
  }

  // ================================================================ the recipes
  const tint = (t, r, g, b) => [t * r, t * g, t * b];
  const SURFACES = {
    // ---- walls and floors
    plaster: { tile: 2.6, relief: .008, rough: .92, draw: (u, v) => { const lump = rough(u, v, 1, 4, 6), stain = rough(u, v, 2, 3, 3) - .5; return [.15 + lump * .7, 1 + stain * .2, 1 + stain * .18, 1 + stain * .13]; } },
    concrete: { tile: 3, relief: .012, rough: .9, draw: (u, v) => { const pit = soft(u, v, 5, 90) > .86 ? .34 : 0; return [.32 + rough(u, v, 4, 4, 11) * .5 - pit, .92 + rough(u, v, 6, 2, 3) * .16]; } },
    stone: { tile: 2.4, relief: .04, rough: .88, draw: (u, v) => {
      const b = laid(u, v, 10, 3, 6, .5 + .3 * dice(0, Math.floor(v * 6), 9)), face = ramp(0, .08, b.joint), chip = rough(u, v, 11, 3, 22) - .5, t = (.84 + b.id * .3 + chip * .14) * (.7 + .3 * face);
      return [.08 + face * (.6 + b.id * .14 + chip * .5), ...tint(t, 1, .98, .94)]; } },
    brick: { tile: 1.9, relief: .014, rough: .9, draw: (u, v) => {
      const b = laid(u, v, 14, 4, 10), face = ramp(.02, .11, b.joint), grit = rough(u, v, 15, 2, 46) - .5, t = .8 + b.id * .36;
      return [.1 + face * (.64 + grit * .35), ...(face > .5 ? tint(t, 1.04, .96, .92) : tint(.77, 1.01, .99, .96))]; } },
    cobble: { tile: 1.6, relief: .06, rough: .9, draw: (u, v) => { const p = pebbles(u, v, 18, 7), top = ramp(0, .28, p.line), t = (.78 + p.id * .4) * (.6 + .4 * top); return [top * (.68 + p.id * .26) + (rough(u, v, 21, 2, 30) - .5) * .1, ...tint(t, 1, 1, .97)]; } },
    planks: { tile: 1.3, relief: .014, rough: .82, draw: (u, v) => {
      const board = Math.floor(u * 5), f = u * 5 - board, id = dice(board, 0, 24), grain = rough(u, v + id, 25, 3, 40, 3), gap = ramp(0, .05, Math.min(f, 1 - f)), knot = soft(u, v, 26 + board, 5, 3) > .94 ? .62 : 1;
      return [.08 + gap * (.56 + grain * .34), ...tint((.8 + id * .34) * (.9 + grain * .22) * knot * (.55 + .45 * gap), 1, .97, .92)]; } },
    wood: { tile: 1, relief: .004, rough: .6, draw: (u, v) => { const ring = wave(u * 10 + rough(u, v, 33, 3, 3, 2) * 3) - .5, pore = (rough(u, v, 36, 2, 60, 3) - .5) * .08; return [.5 + ring * .4, 1 + ring * .22 + pore, 1 + ring * .2 + pore, 1 + ring * .15]; } },
    marble: { tile: 2.2, relief: .001, rough: .25, draw: (u, v) => { const vein = Math.abs(Math.sin((u * 3 + rough(u, v, 39, 4, 4) * 2.4) * Math.PI)) ** .33; return [.5, .78 + vein * .26, .78 + vein * .26, .8 + vein * .25]; } },
    // ---- roofs
    tiles: { tile: 1.5, relief: .06, rough: .82, draw: (u, v) => { const b = laid(u, v, 45, 6, 7), side = ramp(0, .09, Math.min(b.x, 1 - b.x)), t = (.78 + b.id * .4) * (.7 + .3 * side); return [(.24 + .55 * b.y) * side + Math.sin(b.x * Math.PI) * .2, ...tint(t, 1.05, .95, .9)]; } },
    slate: { tile: 1.6, relief: .03, rough: .8, draw: (u, v) => { const b = laid(u, v, 48, 5, 8), side = ramp(0, .05, Math.min(b.x, 1 - b.x)), t = (.8 + b.id * .35) * (.76 + .24 * side); return [(.3 + .5 * b.y) * side + (rough(u, v, 49, 2, 30) - .5) * .1, ...tint(t, 1, 1.01, 1.04)]; } },
    thatch: { tile: 1.6, relief: .06, rough: .97, draw: (u, v) => { const straw = rough(u, v, 52, 3, 70, 4), t = .72 + straw * .36 + rough(u, v, 55, 2, 4) * .2; return [straw * .6 + (1 - part(v * 4)) * .35, ...tint(t, 1, .98, .9)]; } },
    // ---- the land
    rock: { tile: 7, relief: .35, rough: .93, draw: (u, v) => {
      const ridge = 1 - Math.abs(2 * rough(u, v, 60, 4, 4) - 1), lump = rough(u, v, 64, 3, 14), bed = wave(v * 9 + lump * 1.4), t = .74 + rough(u, v, 67, 2, 3) * .3 + bed * .1;
      return [ridge * ridge * .6 + lump * .28 + bed * .12, ...tint(t, 1.02, 1, .96)]; } },
    sand: { tile: 3, relief: .035, rough: .96, draw: (u, v) => { const ripple = wave(v * 13 + rough(u, v, 70, 2, 3) * 2.2); return [.45 + ripple * .35 + soft(u, v, 72, 120) * .12, .96 + ripple * .08]; } },
    dirt: { tile: 3, relief: .05, rough: .97, draw: (u, v) => { const bit = ramp(.3, 0, pebbles(u, v, 78, 26).mid) * .5, stain = rough(u, v, 81, 2, 3) - .5, t = 1 + bit * .2; return [rough(u, v, 75, 4, 8) * .6 + bit, t + stain * .3, t + stain * .28, t + stain * .24]; } },
    gravel: { tile: 2, relief: .04, rough: .95, draw: (u, v) => { const p = pebbles(u, v, 84, 36), top = ramp(0, .3, p.line); return [top * (.6 + p.id * .4), ...tint((.7 + p.id * .6) * (.6 + .4 * top), 1, .98, .95)]; } },
    asphalt: { tile: 3, relief: .012, rough: .95, draw: (u, v) => { const chip = soft(u, v, 90, 120) > .91 ? .28 : 0; return [rough(u, v, 87, 2, 60) * .7 + chip, .9 + rough(u, v, 91, 3, 4) * .2 + chip]; } },
    grass: { tile: 4.5, relief: .07, rough: .96, draw: (u, v) => { const tuft = pebbles(u, v, 94, 16), patch = rough(u, v, 97, 3, 3) - .5, one = tuft.id - .5; return [ramp(.6, 0, tuft.mid) * .5 + rough(u, v, 100, 3, 48) * .5, 1 + patch * .34 + one * .14, 1 + patch * .2 + one * .12, 1 + patch * .22]; } },
    snow: { tile: 5, relief: .05, rough: .7, draw: (u, v) => { const drift = rough(u, v, 103, 4, 5); return [drift * .8 + soft(u, v, 107, 150) * .08, .975 + drift * .05]; } },
    // ---- plants
    bark: { tile: 1.2, relief: .06, rough: .95, draw: (u, v) => { const crack = (1 - Math.abs(2 * rough(u, v, 110, 3, 12, 3) - 1)) ** 1.6; return [crack * .85 + rough(u, v, 113, 2, 46, 12) * .15, ...tint(.72 + crack * .5, 1, .985, .96)]; } },
    foliage: { tile: 1.7, relief: .14, rough: .9, draw: (u, v) => { const leaf = pebbles(u, v, 116, 18), h = ramp(.62, 0, leaf.mid), one = leaf.id - .5, sun = rough(u, v, 119, 2, 4) - .5; return [h, .74 + h * .34 + one * .34 + sun * .14, .78 + h * .34 + one * .22 + sun * .1, .74 + h * .2 + one * .1]; } },
    needles: { tile: 1.3, relief: .1, rough: .92, draw: (u, v) => { const n = rough(part(u + v), v, 122, 3, 40, 10), bunch = pebbles(u, v, 125, 9), one = (bunch.id - .5) * .18; return [n * .7 + ramp(.7, 0, bunch.mid) * .3, .7 + n * .5 + one, .74 + n * .46 + one, .72 + n * .36]; } },
    // ---- metal and cloth
    metal: { tile: 1.2, relief: .002, rough: .5, draw: (u, v) => { const n = rough(u, v, 128, 3, 24); return [.25 + n * .3 + soft(u, v, 131, 2, 96) * .2, .965 + n * .07]; } },
    rust: { tile: 2.2, relief: .012, rough: .9, draw: (u, v) => { const r = ramp(.42, .68, rough(u, v, 134, 4, 5)), grit = (rough(u, v, 138, 2, 40) - .5) * .1; return [.45 + r * .25 + grit * 2, 1 + r * .55 + grit, 1 - r * .12 + grit, 1 - r * .5]; } },
    fabric: { tile: .5, relief: .004, rough: .96, draw: (u, v) => { const h = .5 + .24 * Math.sin(u * 40 * TAU) * Math.sin(v * 40 * TAU) + .1 * Math.sin((u + v) * 80 * TAU); return [h, .86 + h * .22 + rough(u, v, 141, 2, 6) * .06]; } },
    leather: { tile: 1, relief: .008, rough: .7, draw: (u, v) => { const top = ramp(0, .16, pebbles(u, v, 144, 30).line), n = rough(u, v, 147, 2, 8); return [top * .8 + n * .2, .82 + top * .16 + n * .08]; } },
    // ---- finishes for products: sized to the object by the makers below
    brushed: { tile: 1, relief: .0006, rough: .34, draw: (u, v) => { const line = soft(u, v, 150, 3, 220) * .55 + soft(u, v, 151, 2, 90) * .45; return [line, .955 + line * .09]; } },
    weave: { tile: 1, relief: .01, rough: .97, draw: (u, v) => { const x = u * 26, y = v * 26, over = (Math.floor(x) + Math.floor(y)) % 2 === 0, a = Math.sin(part(over ? x : y) * Math.PI), b = Math.sin(part(over ? y : x) * Math.PI), h = a * (.6 + .4 * b); return [.2 + h * .8, .76 + h * .32 + dice(Math.floor(x), Math.floor(y), 154) * .08]; } },
    carbon: { tile: 1, relief: .003, rough: .3, draw: (u, v) => { const x = u * 12, y = v * 12, s = Math.sin(part((Math.floor(x) + Math.floor(y)) % 4 < 2 ? x * 2 : y * 2) * Math.PI); return [.4 + s * .5, .7 + s * .6]; } },
    knurl: { tile: 1, relief: .02, rough: .4, draw: (u, v) => { const h = Math.min(Math.abs(Math.sin((u + v) * 22 * Math.PI)), Math.abs(Math.sin((u - v) * 22 * Math.PI))); return [h, .86 + h * .3]; } },
    dots: { tile: 1, relief: .012, rough: .6, draw: (u, v) => { const col = Math.floor(u * 22), hole = ramp(.34, .22, Math.hypot(part(u * 22) - .5, part(v * 22 + (col % 2) / 2) - .5)); return [1 - hole, 1 - hole * .75]; } },
  };
  const BOARDS = { pcb: { base: "#0c3a2b", trace: "#165c43", seed: 77 }, "pcb-dark": { base: "#0d1014", trace: "#1d242c", seed: 91 } };
  const NAMES = [...Object.keys(SURFACES), ...Object.keys(BOARDS)];
  const known = (name) => (name && Object.hasOwn(SURFACES, name) ? name : null);

  // ================================================================ putting a surface on a shape
  /* Seen from the side, the top and the front, each as much as the shape faces that way. Relief tilts the light by how the height
     changes from one screen pixel to the next (the usual way to do bumps without a map: Mikkelsen, 2010). With a second surface for
     steep ground, the two swap over by how flat the spot is. */
  const WRAP = {
    vertex: ["varying vec3 kAt, kFace;", "kAt = position; kFace = normal;"],
    fragment: (steep) => ({
      common: `uniform sampler2D kSkin; uniform vec4 kUse; varying vec3 kAt, kFace; vec3 kW; float kFlat = 1.;
${steep ? "uniform sampler2D kSteep; uniform vec2 kSteepUse;" : ""}
vec4 kLook(sampler2D pic, vec3 p) { return texture2D(pic, p.zy) * kW.x + texture2D(pic, p.xz) * kW.y + texture2D(pic, p.xy) * kW.z; }
vec4 kSee(vec3 p) { vec4 a = kLook(kSkin, p * kUse.x); ${steep ? "a = mix(kLook(kSteep, p * kSteepUse.x), a, kFlat);" : ""} return a; }
float kHigh(vec3 p) { float h = kLook(kSkin, p * kUse.x).a * kUse.y; ${steep ? "h = mix(kLook(kSteep, p * kSteepUse.x).a * kSteepUse.y, h, kFlat);" : ""} return h; }`,
      color_fragment: `vec3 kN = normalize(kFace); kW = pow(abs(kN), vec3(5.)); kW /= kW.x + kW.y + kW.z + 1e-5; ${steep ? "kFlat = smoothstep(.6, .84, kN.y);" : ""}
vec4 kSpot = kSee(kAt); diffuseColor.rgb = mix(diffuseColor.rgb * mix(vec3(1.), kSpot.rgb * 2., mix(1., kUse.z, kFlat)), kSpot.rgb, kUse.w);`,
      roughnessmap_fragment: "roughnessFactor = clamp(roughnessFactor * mix(1., 1.3 - .6 * kSpot.a, min(kUse.z, 1.) * (1. - kUse.w)), .03, 1.);",
      normal_fragment_maps: `{ float here = kHigh(kAt); vec2 rise = vec2(kHigh(kAt + dFdx(kAt)), kHigh(kAt + dFdy(kAt))) - here;
  vec3 px = dFdx(-vViewPosition), py = dFdy(-vViewPosition), across = cross(py, normal), up = cross(normal, px); float size = dot(px, across) * faceDirection;
  normal = normalize(abs(size) * normal - sign(size) * (rise.x * across + rise.y * up)); }`,
    }),
  };

  return function installMaterials(ctx) {
    const { W, MAXA, nightMats } = ctx, made = new Map(), R = () => ctx.R(), or = (v, other) => (v === undefined ? other : v);
    const once = (key, make) => { if (!made.has(key)) made.set(key, make()); return made.get(key); };
    function repeating(data, n) {
      const t = new THREE.DataTexture(data, n, n, THREE.RGBAFormat);
      Object.assign(t, { wrapS: THREE.RepeatWrapping, wrapT: THREE.RepeatWrapping, magFilter: THREE.LinearFilter, minFilter: THREE.LinearMipmapLinearFilter, generateMipmaps: true, anisotropy: MAXA, needsUpdate: true });
      t.userData.shared = true; return t;                        // (kit-core.js: a removed part must not throw this away)
    }
    const surfaceTex = (name) => once(name, () => {
      const n = 256, out = new Uint8ClampedArray(n * n * 4), { draw } = SURFACES[name];
      for (let i = 0; i < n * n; i++) { const [h, r, g = r, b = r] = draw((i % n + .5) / n, (Math.floor(i / n) + .5) / n); out.set([r * 127.5, g * 127.5, b * 127.5, h * 255], i * 4); }
      return repeating(new Uint8Array(out.buffer), n);
    });
    /** A circuit board: copper lines that turn at 45 degrees, holes at their ends, chips with their feet and white lettering. */
    const boardTex = (name) => once(name, () => {
      const N = 512, STEP = 8, { base, trace, seed } = BOARDS[name], c = document.createElement("canvas"), g = c.getContext("2d", { willReadFrequently: true }), rnd = mulberry(seed);
      const pick = (lo, hi) => lo + Math.floor(rnd() * (hi - lo + 1)), GOLD = "#c9a44a", INK = "rgba(235,240,235,.82)", disc = (x, y, r, fill) => { g.fillStyle = fill; g.beginPath(); g.arc(x, y, r, 0, TAU); g.fill(); };
      c.width = c.height = N; g.fillStyle = base; g.fillRect(0, 0, N, N); g.lineCap = g.lineJoin = "round"; g.strokeStyle = trace;
      for (let k = 0; k < 95; k++) {
        let x = pick(0, 63) * STEP, y = pick(0, 63) * STEP, dir = pick(0, 7); const from = [x, y];
        g.lineWidth = rnd() < .2 ? 4 : 2; g.beginPath(); g.moveTo(x, y);
        for (let leg = pick(2, 4); leg > 0; leg--) { const far = pick(2, 8) * STEP; x += Math.round(Math.cos(dir * TAU / 8)) * far; y += Math.round(Math.sin(dir * TAU / 8)) * far; g.lineTo(x, y); dir += rnd() < .5 ? 1 : 7; }
        g.stroke(); for (const [hx, hy] of [from, [x, y]]) { disc(hx, hy, 3.2, GOLD); disc(hx, hy, 1.3, base); }
      }
      for (let k = 1; k <= 7; k++) {
        const w = pick(4, 11) * STEP, h = pick(4, 11) * STEP, x = pick(2, (N - w) / STEP - 2) * STEP, y = pick(2, (N - h) / STEP - 2) * STEP;
        g.fillStyle = base; g.fillRect(x - 8, y - 8, w + 16, h + 16); g.fillStyle = GOLD;
        for (let i = 4; i < w; i += STEP) { g.fillRect(x + i - 2, y - 5, 4, 8); g.fillRect(x + i - 2, y + h - 3, 4, 8); }
        for (let i = 4; i < h; i += STEP) { g.fillRect(x - 5, y + i - 2, 8, 4); g.fillRect(x + w - 3, y + i - 2, 8, 4); }
        g.strokeStyle = INK; g.lineWidth = 1; g.strokeRect(x - 7.5, y - 7.5, w + 15, h + 15); g.fillStyle = INK; g.font = "9px monospace"; g.fillText("U" + k, x - 7, y - 11);
      }
      g.fillStyle = INK; g.font = "8px monospace"; for (let k = 0; k < 40; k++) g.fillText("CRL"[pick(0, 2)] + pick(1, 99), rnd() * N, rnd() * N);
      const px = new Uint8Array(g.getImageData(0, 0, N, N).data.buffer);
      for (let i = 0; i < px.length; i += 4) { const light = px[i] + px[i + 1] + px[i + 2], gold = px[i] > 150 && px[i + 2] < 140; px[i + 3] = gold ? 190 : light > 520 ? 150 : 120; }
      const t = repeating(px, N); t.colorSpace = THREE.SRGBColorSpace; return t;
    });
    /** Put a picture on a material. {tile, relief, mix, full: the picture is the colour, steep: {texture, tile, relief}} */
    function dress(m, picture, { tile, relief, mix = 1, full = false, steep = null }) {
      const values = { kSkin: { value: picture }, kUse: { value: new THREE.Vector4(1 / Math.max(1e-6, tile), relief, mix, full ? 1 : 0) } }, words = WRAP.fragment(!!steep);
      if (steep) Object.assign(values, { kSteep: { value: surfaceTex(steep.texture) }, kSteepUse: { value: new THREE.Vector2(1 / steep.tile, steep.relief) } });
      const after = (code, chunk, more) => code.replace(`#include <${chunk}>`, (line) => line + "\n" + more);
      m.userData.tri = values;                                   // kit-make.js looks: a dressed material runs userData.patch itself
      m.onBeforeCompile = (sh) => {
        Object.assign(sh.uniforms, values);
        sh.vertexShader = after(after(sh.vertexShader, "common", WRAP.vertex[0]), "begin_vertex", WRAP.vertex[1]);
        for (const chunk in words) sh.fragmentShader = after(sh.fragmentShader, chunk, words[chunk]);
        if (m.userData.patch) m.userData.patch(sh);
      };
      m.customProgramCacheKey = () => ["skin", steep ? "steep" : "", m.userData.patchKey || ""].join("-");
      return m;
    }
    /** For products, whose size is the scene's: a named finish at `tile` and `relief` parts of the scene's radius. */
    const finish = (m, name, o, tile, relief, mix) => (known(name) ? dress(m, surfaceTex(name), { tile: o.scale || R() * tile, relief: or(o.bump, R() * relief), mix }) : m);
    const physical = (o) => new THREE.MeshPhysicalMaterial(o), paint = (c) => new THREE.Color(c);

    // ================================================================ the shelf
    function mat(color = "#888", o = {}) {
      if (color && typeof color === "object" && !color.isColor) { o = color; color = o.color || "#888"; }
      const s = SURFACES[known(o.texture)], board = Object.hasOwn(BOARDS, o.texture || "") ? o.texture : null, special = ["clearcoat", "sheen", "transmission", "iridescence"].some((k) => o[k]);
      const look = { color, roughness: or(o.rough, s ? s.rough : .8), metalness: o.metal || 0, flatShading: !!o.flat, vertexColors: !!o.vertexColors, side: o.double ? THREE.DoubleSide : THREE.FrontSide,
        emissive: paint(o.emissive || "#000"), emissiveIntensity: or(o.emissiveIntensity, o.emissive ? 1 : 0), envMapIntensity: or(o.envIntensity, 1) };
      if (o.opacity < 1) Object.assign(look, { transparent: true, opacity: o.opacity });
      if (special) Object.assign(look, { clearcoat: o.clearcoat || 0, clearcoatRoughness: or(o.clearcoatRoughness, .1), sheen: o.sheen || 0, sheenRoughness: or(o.sheenRoughness, .5), sheenColor: paint(o.sheenColor || color),
        transmission: o.transmission || 0, thickness: o.thickness || 0, ior: o.ior || 1.5, iridescence: o.iridescence || 0 });
      const m = special ? physical(look) : new THREE.MeshStandardMaterial(look);
      if (board) return dress(m, boardTex(board), { tile: o.scale || R() * .9, relief: or(o.bump, R() * .004), full: true });
      if (!s) return m;
      const k = ctx.stage() === "studio" ? R() / 30 : 1;         // the tiles are in metres; a product fills the studio whatever its size
      return dress(m, surfaceTex(o.texture), { tile: o.scale || s.tile * k, relief: or(o.bump, s.relief * k), mix: o.mix, steep: o.steep });
    }
    const glow = (color = "#fff", strength = 2.2) => new THREE.MeshStandardMaterial({ color: "#000", emissive: paint(color), emissiveIntensity: strength, roughness: 1 });
    const atNight = (m, base, day) => { nightMats.push({ mat: m, base, day }); return m; };                    // kit-core.js turns these up as it gets dark
    const nightGlow = (color = "#ffd28a", strength = 2.4, day = .04) => atNight(glow(color, strength), strength, day);
    const windowGlass = (color = "#ffcf8a", strength = 2.6) => atNight(new THREE.MeshStandardMaterial({ color: "#141a22", roughness: .08, metalness: .6, envMapIntensity: 1.5, emissive: paint(color), emissiveIntensity: 0 }), strength, 0);
    function glass(color = "#9fd0ff", o = .35) {
      const see = typeof o === "number" ? o : (o || {}).opacity, look = { color, metalness: 0, clearcoat: 1, clearcoatRoughness: .04, envMapIntensity: 1.35 };
      if (typeof o === "number") return physical({ ...look, roughness: .05, transparent: true, opacity: o });
      o = o || {}; look.roughness = o.frosted ? .45 : or(o.rough, .04);
      if (see !== undefined) return physical({ ...look, transparent: true, opacity: see });
      return physical({ ...look, transmission: 1, ior: 1.5, thickness: or(o.thickness, R() * .04), attenuationColor: paint(o.tint || color), attenuationDistance: R() * .5 });      // light bends through it: slow, so one per scene
    }

    // ---- product finishes
    const METALS = { aluminium: ["#d5d8dd", .3], silver: ["#e6e7ea", .22], steel: ["#b8bcc2", .32], titanium: ["#9a9da3", .36], graphite: ["#3a3d42", .36], gunmetal: ["#2b2e33", .34], black: ["#16181b", .38], "space grey": ["#4a4d52", .34],
      gold: ["#e3b566", .24], "rose gold": ["#e0a898", .26], copper: ["#c9805a", .28], brass: ["#c8a35a", .3], bronze: ["#8f6a43", .38], chrome: ["#f2f3f5", .04] };
    const SAME = { aluminum: "aluminium", "space gray": "space grey" }, SMOOTH = { polished: .12, mirror: .03, bead: .5 };
    function metal(kind = "aluminium", o = {}) {
      const name = String(kind).toLowerCase(), [color, dull] = METALS[SAME[name] || name] || [kind, .3];
      // (material anisotropy stays off: without a map it makes broken pixels, and the bloom spreads one over the whole picture)
      const m = physical({ color: o.color || color, metalness: 1, roughness: or(o.rough, or(SMOOTH[o.finish], dull)), envMapIntensity: 1.25, clearcoat: /^anodi[sz]ed$/.test(o.finish || "") ? .35 : 0, clearcoatRoughness: .3 });
      if (known(o.texture)) return finish(m, o.texture, o, .3, .004, .6);
      return o.brushed === false || o.finish === "polished" || o.finish === "mirror" ? m : dress(m, surfaceTex("brushed"), { tile: o.scale || R() * .35, relief: R() * .00012, mix: .5 });
    }
    const PLASTICS = { gloss: { roughness: .12, clearcoat: 1, clearcoatRoughness: .04 }, satin: { roughness: .42, clearcoat: .25, clearcoatRoughness: .3 }, matte: { roughness: .78 }, soft: { roughness: .9, sheen: .6, sheenRoughness: .6, sheenColor: paint("#aab0b8") } };
    function plastic(color = "#1b1d21", o = {}) {
      const look = { color, metalness: 0, envMapIntensity: 1.1, ...(PLASTICS[o.finish] || PLASTICS.satin) }; if (o.rough !== undefined) look.roughness = o.rough;
      return finish(physical(look), o.texture, o, .2, .003, .7);
    }
    const fabric = (color = "#2a2d33", o = {}) => finish(physical({ color, metalness: 0, roughness: .96, sheen: .9, sheenRoughness: .55, sheenColor: paint(o.sheenColor || "#9aa3b0"), envMapIntensity: .6 }), known(o.texture) || "weave", o, .13, .0045, .9);
    const rubber = (color = "#151618", o = {}) => finish(physical({ color, metalness: 0, roughness: .82, sheen: .3, sheenRoughness: .8, sheenColor: paint("#70757d"), envMapIntensity: .7 }), o.texture, o, .12, .004, .6);
    const pcb = (o = {}) => mat("#0c3a2b", { texture: o.dark ? "pcb-dark" : "pcb", scale: o.scale, rough: .5, metal: .1 });

    /** Lettering: flat and facing +z, or bent round a cylinder of radius `wrap` and read from outside. */
    function text(words, o = {}) {
      const PX = 96, PAD = 12, c = document.createElement("canvas"), g = c.getContext("2d"), letters = [...String(words)], gapPx = (o.spacing || 0) * PX;
      const pen = () => { g.font = `${o.weight || 600} ${PX}px ${o.font || 'system-ui,-apple-system,"Helvetica Neue",Arial,sans-serif'}`; g.textBaseline = "middle"; g.fillStyle = o.color || "#f3f1ea"; };
      pen(); const widths = letters.map((ch) => g.measureText(ch).width + gapPx);
      c.width = Math.min(4096, Math.ceil(widths.reduce((a, b) => a + b, 0)) + PAD * 2); c.height = PX + 40; pen();        // (a new size wipes the canvas and the pen)
      letters.reduce((x, ch, i) => { g.fillText(ch, x, c.height / 2 + 4); return x + widths[i]; }, PAD);
      const map = Object.assign(new THREE.CanvasTexture(c), { colorSpace: THREE.SRGBColorSpace, anisotropy: MAXA }), look = { map, transparent: true, depthWrite: false, side: THREE.DoubleSide };
      const m = o.glow ? new THREE.MeshBasicMaterial({ ...look, toneMapped: false, color: paint("#fff").multiplyScalar(o.glow === true ? 2.2 : +o.glow) })
        : new THREE.MeshStandardMaterial({ ...look, alphaTest: .03, roughness: .5, metalness: o.metal || 0, polygonOffset: true, polygonOffsetFactor: -4 });
      const high = o.size || R() * .06, wide = high * c.width / c.height, turn = o.wrap ? wide / o.wrap : 0;
      const mesh = new THREE.Mesh(turn ? new THREE.CylinderGeometry(o.wrap, o.wrap, high, 48, 1, true, -turn / 2, turn) : new THREE.PlaneGeometry(wide, high), m);
      mesh.userData.noShadow = true; mesh.renderOrder = 4; return mesh;
    }

    const shelf = { mat, glow, nightGlow, glass, windowGlass, metal, plastic, fabric, rubber, pcb, text };
    Object.assign(W, shelf, { led: glow, surfaces: NAMES, pbr: (texture, o = {}) => mat(o.color || "#b9b4aa", { ...o, texture }) });
    Object.assign(ctx, shelf, { surfaceTex, surfaceNames: NAMES });
  };
})();
