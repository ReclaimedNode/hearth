// kit-make.js: the makers of the Workshop. What a build is made WITH; what to make, and where, is up to the model that writes it.
//
//   the land       terrain, scatter, grass, path, heightAt, slopeAt
//   what grows     tree, forest, rock, rocks
//   what is built  prop (many shapes, one object), instances (many copies), roof, floorplan, furniture
//   what lives     sculpt (balls and limbs melt into one skin)
//   small things   particles, fire, label
//
// Lengths are the build's own units; R() is the size of its world. Everything random starts from a seed, so a saved build comes out
// the same every time. Loaded after kit-core.js and kit-mat.js, in one file with them (THREE, BGU, RoundedBoxGeometry, dotTexture).

const TAU = Math.PI * 2, clamp01 = (v) => Math.min(1, Math.max(0, v)), mix = (a, b, t) => a + (b - a) * t, or = (v, usual) => (v === undefined ? usual : v);

/** Points, colours and the rest, collected one corner at a time and handed over as a geometry. */
class Skin {
  constructor() { this.at = { position: [], normal: [], color: [], aSway: [], uv: [] }; this.faces = []; }
  get size() { return this.at.position.length / 3; }
  /** One corner; whatever is left out here has to be left out for every corner. Returns its number. */
  dot(p, { n, c, shade = 1, sway, uv }) {
    const a = this.at; a.position.push(p[0], p[1], p[2]);
    if (n) a.normal.push(n[0], n[1], n[2]);
    if (c) a.color.push(c.r * shade, c.g * shade, c.b * shade);
    if (sway !== undefined) a.aSway.push(sway);
    if (uv) a.uv.push(uv[0], uv[1]);
    return this.size - 1;
  }
  tri(a, b, c) { this.faces.push(a, b, c); }
  quad(a, b, c, d) { this.faces.push(a, b, c, a, c, d); }
  geometry(loose) {                                        // loose: no shared corners, which is what merging wants
    const g = new THREE.BufferGeometry(), wide = { position: 3, normal: 3, color: 3, aSway: 1, uv: 2 };
    for (const [k, list] of Object.entries(this.at)) if (list.length) g.setAttribute(k, new THREE.Float32BufferAttribute(list, wide[k]));
    if (this.faces.length) g.setIndex(this.faces);
    if (!this.at.normal.length) g.computeVertexNormals();
    return loose && g.index ? g.toNonIndexed() : g;
  }
}

function installMakers(ctx) {
  const { W, MAXA, windU, nightMats, autoTick } = ctx;
  const R = () => ctx.R(), noise = W.noise, Vec = THREE.Vector3, Col = THREE.Color, white = '#ffffff';
  const vec = (a) => new Vec(a[0], a[1], a[2]), place = { m: new THREE.Matrix4(), q: new THREE.Quaternion(), e: new THREE.Euler(), p: new Vec(), s: new Vec() };
  /** A matrix from a spot, three turns and three scales (reused: copy it to keep it). */
  const pose = (p, turn, scale) => { place.e.set(turn[0], turn[1], turn[2]); place.q.setFromEuler(place.e);
    return place.m.compose(place.p.set(p[0], p[1], p[2]), place.q, place.s.set(scale[0], scale[1], scale[2])); };
  const three = (v) => (Array.isArray(v) ? v : [v, v, v]);
  const paint = (g, color, sway) => {                      // one colour (and one sway) for a whole shape
    const n = g.attributes.position.count, c = color.isColor ? color : new Col(color), col = new Float32Array(n * 3);
    for (let i = 0; i < n; i++) c.toArray(col, i * 3);
    g.setAttribute('color', new THREE.BufferAttribute(col, 3));
    if (sway !== undefined) g.setAttribute('aSway', new THREE.BufferAttribute(new Float32Array(n).fill(sway), 1));
    return g;
  };
  const shadows = (o, cast = true) => { o.castShadow = cast; o.receiveShadow = true; return o; };
  const onGround = (o) => { shadows(o, false); Object.assign(o.userData, { noShadow: true, ground: true }); return o; };
  const settle = (im) => { im.instanceMatrix.needsUpdate = true; if (im.instanceColor) im.instanceColor.needsUpdate = true; im.frustumCulled = false; return im; };

  // ---------------------------------------------------------------- the wind, in the shader of everything that sways
  const windy = (sh, declare, move) => {
    Object.assign(sh.uniforms, { uWT: windU.uWT, uWind: windU.uWind });
    sh.vertexShader = sh.vertexShader.replace('#include <common>', `#include <common>\nattribute float aSway; uniform float uWT, uWind; ${declare}`)
      .replace('#include <begin_vertex>', `#include <begin_vertex>\n${move}`);
  };
  const BRANCHES = `{
    #ifdef USE_INSTANCING
      vec3 root = instanceMatrix[3].xyz; float grown = length(instanceMatrix[0].xyz);
    #else
      vec3 root = modelMatrix[3].xyz; float grown = 1.0;
    #endif
    float beat = root.x * .31 + root.z * .27 + position.y * .35;
    float give = uWind * aSway * length(position.xz + vec2(.6)) / grown;
    transformed.x += give * (.132 * sin(uWT * 1.25 + beat) + .055 * sin(uWT * 2.7 + beat * 1.7));
    transformed.z += give * (.09 * cos(uWT * 1.05 + beat * 1.3) + .036 * sin(uWT * 3.1 + beat)); }`;
  const BLADES = `{
    vec3 root = instanceMatrix[3].xyz; float grown = length(instanceMatrix[1].xyz), beat = root.x * .37 + root.z * .29;
    float gust = .5 + .5 * sin(uWT * .6 + root.x * .045 + root.z * .03), give = (.3 + uWind * .55) * uTall * aSway / grown;
    transformed.x += give * (.2 * sin(uWT * 1.7 + beat) + .072 * sin(uWT * 3.3 + beat * 1.9) + .24 * gust);
    transformed.z += give * (.15 * cos(uWT * 1.3 + beat * 1.3) + .105 * gust); }`;
  const seenFromBehind = (sh) => { sh.fragmentShader = sh.fragmentShader.replace('#include <normal_fragment_begin>', '#include <normal_fragment_begin>\nnormal = normalize(vNormal);'); };

  // ---------------------------------------------------------------- the land
  let ground = null;                                       // the latest terrain; everything that stands on the land asks it
  const heightAt = (x, z) => (ground ? ground.heightAt(x, z) : 0);
  const slopeAt = (x, z) => (ground ? ground.slopeAt(x, z) : 0);
  const COVER = new Set(['grass', 'sand', 'snow', 'dirt', 'gravel', 'asphalt', 'cobble', 'concrete']);

  function terrain(o = {}) {
    const r = R(), size = o.size || r * 2.4, cells = Math.round(Math.min(360, Math.max(16, o.res || 200))), sea = o.waterLevel || 0;
    const height = o.height || (() => 0), [cx, cz] = o.center || [0, 0], step = size / cells;
    const bands = (o.palette || [[-1e9, '#b9a77a'], [sea + .15, '#d8c690'], [sea + r * .006, '#c9bd84'], [sea + r * .014, '#6f9645'], [r * .3, '#5d8a3e'], [r * .7, '#6f7a55'], [r * 1.1, '#8b8578'], [r * 1.7, '#eef2f5']])
      .map(([y, c]) => ({ y, c: new Col(c) })).sort((a, b) => a.y - b.y);
    const cliff = new Col(o.steep || '#7d756a'), wet = new Col('#5d5a4c'), steepAt = or(o.steepAt, .8), blend = or(o.blend, .75), shore = r * .03, c = new Col();
    const colorAt = (x, y, z, up) => {
      const level = y + noise.n2(x * .03, z * .03) * r * .01;                     // the bands wander, so they never look like contour lines
      let i = bands.findIndex((b) => b.y > level) - 1; if (i < -1) i = bands.length - 1; i = Math.max(0, i);
      const here = bands[i], next = bands[i + 1];
      c.copy(here.c); if (next) c.lerp(next.c, THREE.MathUtils.smoothstep(level, here.y, next.y) * blend);
      if (up < steepAt) c.lerp(cliff, clamp01((steepAt - up) * 4.5));
      if (y > sea - shore && y < sea + r * .004) c.lerp(wet, .35 * (1 - Math.abs(y - sea) / shore));
      return c.multiplyScalar(1 + .1 * noise.n2(x * .045, z * .045) + .06 * noise.n2(x * .22, z * .22) + .035 * noise.n2(x * .9, z * .9));
    };
    const g = new THREE.PlaneGeometry(size, size, cells, cells).rotateX(-Math.PI / 2).translate(cx, 0, cz), pos = g.attributes.position;
    for (let i = 0; i < pos.count; i++) pos.setY(i, height(pos.getX(i), pos.getZ(i)));
    g.computeVertexNormals();
    const nor = g.attributes.normal, col = new Float32Array(pos.count * 3);
    for (let i = 0; i < pos.count; i++) colorAt(pos.getX(i), pos.getY(i), pos.getZ(i), nor.getY(i)).toArray(col, i * 3);
    g.setAttribute('color', new THREE.BufferAttribute(col, 3));
    const m = ctx.mat(white, { vertexColors: true, texture: COVER.has(o.texture) ? o.texture : 'grass', scale: o.scale || Math.max(3, r * .04), bump: or(o.bump, r * .0009), rough: .95, mix: .55, flat: !!o.flat,
      steep: { texture: 'rock', tile: Math.max(5, r * .09), relief: r * .004 } });    // steep ground reads as rock
    const land = shadows(new THREE.Mesh(g, m)); land.userData.terrain = true;
    if (o.horizon !== false) land.add(horizon(g, cells, [cx, cz], size, m));
    land.heightAt = (x, z) => height(x, z);
    land.slopeAt = (x, z, e = step) => { const y = height(x, z); return Math.hypot(height(x + e, z) - y, height(x, z + e) - y) / e; };
    ground = land; ctx.bakeTerrain(height, size, cx, cz);
    return land;
  }
  /** The land goes on past its edge: one band brings every edge point to the same height and colour, a second runs flat into the haze. */
  function horizon(g, cells, [cx, cz], size, material) {
    const { position: pos, normal: nor, color: col } = g.attributes, row = cells + 1, edge = [], skin = new Skin();
    for (let i = 0; i < cells; i++) edge.push(i);                                  // round the square once: back, right, front, left
    for (let i = 0; i < cells; i++) edge.push(i * row + cells);
    for (let i = cells; i > 0; i--) edge.push(cells * row + i);
    for (let i = cells; i > 0; i--) edge.push(i * row);
    const usual = new Col(0, 0, 0); let level = 0;
    for (const k of edge) { level += pos.getY(k) / edge.length; usual.r += col.getX(k) / edge.length; usual.g += col.getY(k) / edge.length; usual.b += col.getZ(k) / edge.length; }
    const flat = [0, 1, 0], far = Math.max(R() * 34, size * 4);
    for (const k of edge) {
      const x = pos.getX(k), y = pos.getY(k), z = pos.getZ(k), d = Math.hypot(x - cx, z - cz) || 1, out = (to) => [cx + (x - cx) * to / d, cz + (z - cz) * to / d];
      const [mx, mz] = out(d + size * .42), [fx, fz] = out(far);
      skin.dot([x, y, z], { n: [nor.getX(k), nor.getY(k), nor.getZ(k)], c: new Col(col.getX(k), col.getY(k), col.getZ(k)) });
      skin.dot([mx, mix(y, level, .85), mz], { n: flat, c: usual });
      skin.dot([fx, level, fz], { n: flat, c: usual });
    }
    edge.forEach((_, i) => { const a = i * 3, b = ((i + 1) % edge.length) * 3; for (const k of [0, 1]) skin.quad(a + k, b + k, b + k + 1, a + k + 1); });
    // the square is walked with the sun: turn the faces over when that leaves them looking down
    const [i0, i1, i2] = skin.faces, P = skin.at.position, up = (P[i1 * 3 + 2] - P[i0 * 3 + 2]) * (P[i2 * 3] - P[i0 * 3]) - (P[i1 * 3] - P[i0 * 3]) * (P[i2 * 3 + 2] - P[i0 * 3 + 2]);
    if (up < 0) skin.faces.reverse();
    const skirt = onGround(new THREE.Mesh(skin.geometry(), material)); skirt.frustumCulled = false;
    return skirt;
  }

  /** Random spots on dry, walkable land, clear of what is there already: [{p, r, s}]. */
  function scatter(o = {}) {
    const want = Math.min(60000, o.count || 100), rnd = W.rng(o.seed || 11), within = or(o.within, R() * .8), [cx, cz, reach] = Array.isArray(within) ? within : [0, 0, within];
    const low = or(o.minH, ground ? R() * .005 : -1e9), high = or(o.maxH, 1e9), steepest = or(o.maxSlope, .55), keepClear = o.avoid || [], gap = o.spacing || 0;
    const [small, large] = Array.isArray(o.scale) ? o.scale : [(o.scale || 1) * .8, (o.scale || 1) * 1.25];
    const taken = new Map(), square = (v) => Math.floor(v / gap);
    const crowded = (x, z) => { for (let i = -1; i <= 1; i++) for (let j = -1; j <= 1; j++) for (const q of taken.get(`${square(x) + i}:${square(z) + j}`) || []) if (Math.hypot(q[0] - x, q[1] - z) < gap) return true; return false; };
    const spots = [];
    for (let left = want * 14; left > 0 && spots.length < want; left--) {
      const turn = rnd() * TAU, far = Math.sqrt(rnd()) * reach; if (far < (o.inner || 0)) continue;
      const x = cx + Math.cos(turn) * far, z = cz + Math.sin(turn) * far, y = heightAt(x, z);
      if (y < low || y > high || slopeAt(x, z) > steepest || (o.mask && !o.mask(x, z, y)) || keepClear.some(([ax, az, ar]) => Math.hypot(x - ax, z - az) < ar)) continue;
      if (gap) { if (crowded(x, z)) continue; const k = `${square(x)}:${square(z)}`; taken.set(k, [...(taken.get(k) || []), [x, z]]); }
      spots.push({ p: [x, y, z], r: rnd() * TAU, s: mix(small, large, rnd()) });
    }
    return spots;
  }

  /** Real blades, in tufts of three, that bend with the wind. */
  function grass(o = {}) {
    const tall = o.height || Math.max(.35, R() * .0045);
    const spots = scatter({ ...o, scale: undefined, spacing: 0, inner: 0, count: Math.min(70000, o.count || 30000), minH: or(o.minH, ground ? R() * .007 : -1e9), maxSlope: or(o.maxSlope, .5), seed: o.seed || 5 });
    const tuft = new Skin(), shape = W.rng(77), grey = new Col(1, 1, 1);
    for (let i = 0; i < 3; i++) {
      const way = i * TAU / 3 + shape() * .7, fx = Math.cos(way), fz = Math.sin(way), h = tall * (.7 + shape() * .5), bend = h * (.18 + shape() * .22), ox = (shape() - .5) * tall * .22, oz = (shape() - .5) * tall * .22, n = [fx * .15, 1, fz * .15];
      let below = null;                                    // from the root up: how far, how wide, how light, how much it gives
      for (const [t, wide, shade, sway] of [[0, 1, .42, 0], [.45, .8, .74, .3], [.8, .45, .98, .72], [1, 0, 1.14, 1]]) {
        const x = ox + fx * bend * t * t, z = oz + fz * bend * t * t, half = tall * .085 * wide, look = { n, c: grey, shade, sway };
        const now = wide ? [tuft.dot([x - fz * half, h * t, z + fx * half], look), tuft.dot([x + fz * half, h * t, z - fx * half], look)] : [tuft.dot([x, h * t, z], look)];
        if (below) { tuft.tri(below[0], below[1], now[0]); if (now.length > 1) tuft.tri(below[1], now[1], now[0]); }
        below = now;
      }
    }
    const m = new THREE.MeshStandardMaterial({ color: white, vertexColors: true, roughness: .8, side: THREE.DoubleSide });
    m.onBeforeCompile = (sh) => { sh.uniforms.uTall = { value: tall }; windy(sh, 'uniform float uTall;', BLADES); seenFromBehind(sh); };
    m.customProgramCacheKey = () => 'grass';
    const field = new THREE.InstancedMesh(tuft.geometry(), m, Math.max(1, spots.length)); field.count = spots.length;
    const main = new Col(o.color || '#5f8f3b'), second = new Col(o.color2 || main.clone().lerp(new Col('#a9b85a'), .45)), dry = new Col(o.dry || '#b3a960'), c = new Col(), rnd = W.rng(9);
    spots.forEach((it, i) => {
      const s = it.s * (.7 + rnd() * .75), patch = noise.n2(it.p[0] * .05, it.p[2] * .05) * .5 + .5;
      field.setMatrixAt(i, pose([it.p[0], it.p[1] - tall * .04, it.p[2]], [(rnd() - .5) * .3, it.r, (rnd() - .5) * .3], [s * (1 + rnd() * .5), s, s * (1 + rnd() * .5)]));
      c.copy(main).lerp(second, rnd() * .55 + patch * .35); if (rnd() < .06) c.lerp(dry, .5);
      field.setColorAt(i, c.multiplyScalar(.8 + patch * .28));
    });
    onGround(settle(field)); Object.assign(field.userData, { noAO: true, noHolo: true });
    return field;
  }

  /** A road or a track that lies on the land: five points across, lifted a little in the middle. */
  function path(points, o = {}) {
    const wide = o.width || R() * .025, lift = or(o.lift, R() * .0012), line = new THREE.CatmullRomCurve3(points.map((p) => new Vec(p[0], 0, p[p.length > 2 ? 2 : 1])), !!o.closed, 'catmullrom', .5);
    const steps = Math.max(8, Math.round(line.getLength() * 2 / wide)), middle = new Col(o.color || '#a39a86'), rim = middle.clone().multiplyScalar(.72), skin = new Skin(), across = [-1, -.6, 0, .6, 1];
    for (let i = 0; i <= steps; i++) {
      const p = line.getPointAt(i / steps), d = line.getTangentAt(i / steps);
      for (const s of across) { const x = p.x - d.z * s * wide / 2, z = p.z + d.x * s * wide / 2; skin.dot([x, heightAt(x, z) + lift * (1.2 - .8 * Math.abs(s)), z], { c: Math.abs(s) === 1 ? rim : middle }); }
      if (i) for (let k = 0; k < 4; k++) { const b = i * 5 + k, a = b - 5; skin.tri(a, b, a + 1); skin.tri(a + 1, b, b + 1); }
    }
    const road = onGround(new THREE.Mesh(skin.geometry(), ctx.mat(white, { vertexColors: true, texture: o.texture || 'dirt', scale: o.scale, rough: .95 })));
    Object.assign(road.material, { polygonOffset: true, polygonOffsetFactor: -2 });
    return road;
  }

  // ---------------------------------------------------------------- what grows
  // A tree is three meshes: wood, a plain dark inside, and cards that each carry a picture of a real leafy shoot.
  const TREES = {                                          // leaf, bark, usual height
    oak: ['#4f8a3c', '#5b4a3b', 8], birch: ['#8fb24f', '#e6e3d8', 9], pine: ['#2f6741', '#56443a', 11], cypress: ['#2f5f3e', '#56443a', 12], palm: ['#5d9a45', '#85705a', 9],
    bush: ['#5a8f42', '#56443a', 1.6], dead: ['#000000', '#6f6258', 8], cherry: ['#f2b3c8', '#59433b', 8], maple: ['#d2632b', '#56443a', 8], willow: ['#86a94c', '#5c4a3a', 8] };

  /** A trunk or a branch along some points: thick [root, tip], sways [root, tip], and flares out at the root. */
  function wood(points, [r0, r1], sides, bark, [s0, s1], flare = 0) {
    const skin = new Skin(), last = points.length - 1, c = new Col(bark), side = new Vec(), other = new Vec(), along = new Vec();
    points.forEach((p, i) => {
      const t = i / last, thick = mix(r0, r1, t) * (1 + flare * Math.exp(-9 * t));
      along.copy(points[Math.min(last, i + 1)]).sub(points[Math.max(0, i - 1)]).normalize();
      side.crossVectors(along, Math.abs(along.y) > .95 ? new Vec(1, 0, 0) : THREE.Object3D.DEFAULT_UP).normalize(); other.crossVectors(along, side).normalize();
      for (let s = 0; s < sides; s++) {
        const a = s / sides * TAU, r = thick * (1 + .12 * noise.n2(i * 1.7 + s * 3.1, r0 * 9)), u = Math.cos(a) * r, v = Math.sin(a) * r;
        skin.dot([p.x + side.x * u + other.x * v, p.y + side.y * u + other.y * v, p.z + side.z * u + other.z * v], { c, shade: .9 + .2 * noise.n2(s * 2.3, i * .9), sway: mix(s0, s1, t * t) });
        if (i) { const n = (s + 1) % sides, a0 = (i - 1) * sides + s, a1 = (i - 1) * sides + n, b0 = i * sides + s, b1 = i * sides + n; skin.tri(a0, a1, b0); skin.tri(a1, b1, b0); }
      }
    });
    return skin.geometry(true);
  }

  // ---- the shoots, drawn once and shared by every tree
  const shoots = {};
  function shoot(kind) {
    if (shoots[kind]) return shoots[kind];
    const N = 256, sheet = () => { const c = document.createElement('canvas'); c.width = c.height = N; return c; }, art = sheet(), g = art.getContext('2d'), rnd = W.rng(kind === 'needle' ? 31 : 17);
    const rgb = (v, a, b, c) => `rgb(${Math.round(v * a)},${Math.round(v * b)},${Math.round(v * c)})`, tip = (x, y, a, len) => [x + Math.sin(a) * len, y - Math.cos(a) * len];
    const stroke = (from, to, color, width) => { g.strokeStyle = color; g.lineWidth = width; g.beginPath(); g.moveTo(...from); g.lineTo(...to); g.stroke(); };
    g.lineCap = 'round';
    if (kind === 'needle') {
      const fringed = (x, y, a, len, long) => {            // a twig with a needle to each side every two pixels
        const end = tip(x, y, a, len);
        for (let d = 0; d < len; d += 2.1) { const from = tip(x, y, a, d), n = long * (1 - .5 * d / len);
          for (const s of [-1, 1]) stroke(from, tip(...from, a + s * (.9 + rnd() * .35), n), rgb(150 + rnd() * 105, .78, 1, .76), 1.8); }
        stroke([x, y], end, 'rgb(118,98,78)', 2);
      };
      for (let i = 0; i < 10; i++) { const t = .05 + i * .088, s = i % 2 ? 1 : -1, y = N - 2 - N * .95 * t, len = N * (.5 - t * .36); fringed(N / 2, y, s * (.95 + rnd() * .2), len, 12); fringed(N / 2, y - 6, -s * (.95 + rnd() * .2), len * .92, 12); }
      fringed(N / 2, N - 2, 0, N * .96, 15);
    } else {
      const leaf = (x, y, a, len) => {
        const v = 188 + rnd() * 67, w = len * .36, fill = g.createLinearGradient(0, 0, 0, -len);
        fill.addColorStop(0, rgb(v, .68, .8, .6)); fill.addColorStop(1, rgb(v, .94, 1, .78));
        g.save(); g.translate(x, y); g.rotate(a); g.fillStyle = fill; g.beginPath(); g.moveTo(0, 0);
        g.bezierCurveTo(w, -len * .28, w * .8, -len * .8, 0, -len); g.bezierCurveTo(-w * .8, -len * .8, -w, -len * .28, 0, 0); g.fill();
        stroke([0, 0], [0, -len * .9], 'rgba(105,128,88,.55)', 1); g.restore();
      };
      const twig = (x, y, a, len, forks) => {
        const end = tip(x, y, a, len); stroke([x, y], end, 'rgb(122,102,80)', 2 + forks);
        if (forks) for (const s of [-1, 1]) twig(...tip(x, y, a, len * (.22 + rnd() * .25)), a + s * (.55 + rnd() * .35), len * .72, forks - 1);
        const n = Math.max(3, Math.round(len / 14));
        for (let i = 1; i <= n; i++) leaf(...tip(x, y, a, len * i / n), a + (i % 2 ? 1 : -1) * (.65 + rnd() * .65), 32 + rnd() * 20);
        leaf(...end, a + (rnd() - .5) * .4, 44);
      };
      twig(N / 2, N - 3, 0, N * .52, 2);
    }
    // what is drawn decides where a card is solid; its colour is spread outward, so no dark line shows round a leaf far away
    const holes = sheet(), h = holes.getContext('2d'), drawn = g.getImageData(0, 0, N, N);
    for (let i = 0; i < drawn.data.length; i += 4) { const a = drawn.data[i + 3]; drawn.data[i] = drawn.data[i + 1] = drawn.data[i + 2] = a; drawn.data[i + 3] = 255; }
    h.putImageData(drawn, 0, 0);
    const color = sheet(), k = color.getContext('2d'); k.fillStyle = kind === 'needle' ? 'rgb(140,180,138)' : 'rgb(170,196,150)'; k.fillRect(0, 0, N, N);
    for (const by of [3, 1]) for (let a = 0; a < 8; a++) k.drawImage(art, Math.round(Math.cos(a * TAU / 8) * by), Math.round(Math.sin(a * TAU / 8) * by));
    k.drawImage(art, 0, 0);
    const texture = (c) => { const t = new THREE.CanvasTexture(c); t.anisotropy = MAXA; t.userData.shared = true; return t; }, map = texture(color); map.colorSpace = THREE.SRGBColorSpace;
    return (shoots[kind] = { map, alphaMap: texture(holes) });
  }

  /** A crown of leaves: a dark lump, and shoots that grow out of it. All its normals point outward, so it takes the light as one soft ball. */
  function crown(at, size, squash, leaf, rnd, light, sway, count, out) {
    const base = new Col(leaf), pale = base.clone().lerp(new Col('#ecea9c'), .3), seed = rnd() * 100, lumpy = (d) => 1 + .3 * noise.n3(d.x * 1.6 + seed, d.y * 1.6, d.z * 1.6);
    const heart = new THREE.IcosahedronGeometry(1, 1).toNonIndexed(), hp = heart.attributes.position, inside = new Skin(), d = new Vec();
    for (let i = 0; i < hp.count; i++) { d.fromBufferAttribute(hp, i); const r = size * .64 * lumpy(d);
      inside.dot([at.x + d.x * r, at.y + d.y * r * squash, at.z + d.z * r], { n: [d.x, d.y * .8 + .2, d.z], c: base, shade: .34 + .08 * d.y, sway: sway * .8 }); }
    out.core.push(inside.geometry());
    const cards = new Skin(), way = new Vec(), wide = new Vec(), jitter = (k) => (rnd() - .5) * k;
    for (let i = 0; i < count; i++) {
      const up = rnd() * 1.62 - .62, turn = rnd() * TAU, flat = Math.sqrt(1 - up * up); d.set(flat * Math.cos(turn), up, flat * Math.sin(turn));
      const r = size * lumpy(d), from = r * (.26 + rnd() * .3), root = [at.x + d.x * from, at.y + d.y * from * squash, at.z + d.z * from];
      way.set(d.x * .85 + jitter(.7), d.y * .85 + jitter(.7) + (squash > 1.5 ? .9 : .12), d.z * .85 + jitter(.7)).normalize();
      const len = r * (.7 + rnd() * .32); wide.crossVectors(way, new Vec(jitter(1), jitter(1), jitter(1))).setLength(len / 2);
      const n = [d.x * .8, d.y * .8 + .42, d.z * .8], lit = light * (.8 + rnd() * .4) * (.85 + .25 * d.y), c = rnd() < .16 ? pale : base;
      const corner = (u, v) => cards.dot(root.map((q, j) => q + way.getComponent(j) * len * v + wide.getComponent(j) * (u * 2 - 1)), { n, c, shade: lit * (v ? 1.1 : .52), sway: sway * (v ? 1.25 : .7), uv: [u, v] });
      corner(0, 0); corner(1, 0); corner(1, 1); corner(0, 0); corner(1, 1); corner(0, 1);
    }
    out.cards.push(cards.geometry());
  }
  /** One floor of a conifer: boughs all round, rising a little and then hanging under their own weight. */
  function boughs(y, reach, hang, count, leaf, rnd, sway, rise, out) {
    const c = new Col(leaf), skin = new Skin(), start = rnd() * TAU;
    for (let i = 0; i < count; i++) {
      const a = start + i / count * TAU + (rnd() - .5) * .35, x = Math.cos(a), z = Math.sin(a), len = reach * (.8 + rnd() * .4), half = len * (.3 + rnd() * .1), light = .74 + rnd() * .44, n = [x * .4, .88, z * .4];
      const rows = [[0, 0, .55], [.5, rise * len * .45, .92], [1, rise * len * .3 - hang * len * (.7 + rnd() * .6), 1.16]];
      const corner = ([t, dy, shade], s) => skin.dot([x * len * t - s * z * half, y + dy - half * .2, z * len * t + s * x * half], { n, c, shade: shade * light, sway: sway * (.4 + t * .9), uv: [(s + 1) / 2, t] });
      for (const [low, high] of [[rows[0], rows[1]], [rows[1], rows[2]]]) { corner(low, -1); corner(low, 1); corner(high, 1); corner(low, -1); corner(high, 1); corner(high, -1); }
    }
    out.cards.push(skin.geometry());
  }
  const loose = (g) => { g = g.index ? g.toNonIndexed() : g; if (g.attributes.uv) g.deleteAttribute('uv'); return g; };

  const GROW = {                                           // how each kind is put together: (height, random numbers, colours, near?, parts)
    pine(H, rnd, leaf, bark, near, out) {
      out.wood.push(wood([[0, 0, 0], [0, H * .5, 0], [0, H * .98, 0]].map(vec), [H * .042, H * .006], 7, bark, [0, .5], .5));
      out.core.push(paint(loose(new THREE.ConeGeometry(H * .1, H * .76, 7)).translate(0, H * .6, 0), new Col(leaf).multiplyScalar(.3), .5));
      const floors = near ? 16 : 11;
      for (let i = 0; i < floors; i++) { const t = i / (floors - 1); boughs(H * (.2 + t * .75), H * (.27 - t * .23) * (.88 + rnd() * .26), .36 - t * .16, Math.round(9 - t * 4), leaf, rnd, .5 + t * .6, .15 + t * .7, out); }
      boughs(H * .93, H * .05, -.9, 4, leaf, rnd, 1.2, 1.2, out);
      return 'needle';
    },
    cypress(H, rnd, leaf, bark, near, out) {
      out.wood.push(wood([vec([0, 0, 0]), vec([0, H * .3, 0])], [H * .03, H * .02], 6, bark, [0, .1], .4));
      crown(vec([0, H * .55, 0]), H * .12, 3.7, leaf, rnd, 1, .7, near ? 190 : 110, out);
      return 'needle';
    },
    bush(H, rnd, leaf, bark, near, out) {
      const lumps = 4 + Math.floor(rnd() * 3);
      for (let i = 0; i < lumps; i++) crown(vec([(rnd() - .5) * H * .9, H * (.34 + rnd() * .25), (rnd() - .5) * H * .9]), H * (.42 + rnd() * .25), .82, leaf, rnd, .85 + rnd() * .3, .4, near ? 44 : 26, out);
      return 'leaf';
    },
    palm(H, rnd, leaf, bark, near, out) {
      const lean = (rnd() - .5) * H * .35, stem = Array.from({ length: 9 }, (_, i) => { const t = i / 8; return vec([lean * t * t, H * t, lean * .4 * t * t]); }), top = stem[8], c = new Col(leaf);
      out.wood.push(wood(stem, [H * .035, H * .022], 7, bark, [0, .6], .35));
      for (let f = 0; f < 13; f++) {                       // a frond: a folded ribbon that arches up and falls
        const a = f / 13 * TAU + rnd() * .3, x = Math.cos(a), z = Math.sin(a), len = H * (.34 + rnd() * .1), fall = .5 + rnd() * .5, skin = new Skin();
        for (let i = 0; i <= 8; i++) {
          const t = i / 8, far = len * t, y = top.y + len * (.22 * Math.sin(t * 1.2) - .55 * fall * t * t), half = H * .05 * Math.sin(Math.min(1, t * 1.15) * Math.PI) + .02;
          for (const s of [-1, 0, 1]) skin.dot([top.x + x * far + s * z * half, y - Math.abs(s) * half * .45, top.z + z * far - s * x * half], { c, shade: (s ? .62 : .76) + t * .4, sway: .5 + t });
          if (i) for (const k of [0, 1]) { const b = i * 3 + k, p = b - 3; skin.tri(p, b, p + 1); skin.tri(p + 1, b, b + 1); }
        }
        out.core.push(skin.geometry(true));
      }
      for (let i = 0; i < 4; i++) out.wood.push(paint(loose(new THREE.IcosahedronGeometry(H * .026, 1)).translate(top.x + (rnd() - .5) * H * .05, top.y - H * .03, top.z + (rnd() - .5) * H * .05), new Col(.42, .29, .18), .5));
      return 'leaf';
    },
    broad(H, rnd, leaf, bark, near, out, kind) {           // oak, birch, maple, cherry, willow, and a dead one
      const bare = kind === 'dead', slim = kind === 'birch' ? .6 : 1, lean = (rnd() - .5) * H * .12, head = vec([lean, H * (bare ? .7 : .52), lean / 2]), ends = [];
      out.wood.push(wood([vec([0, 0, 0]), vec([lean * .3, H * .26, lean * .1]), head], [H * .05 * slim, H * .028 * slim], 9, bark, [0, .25], .6));
      const limbs = bare ? 6 : 4 + Math.floor(rnd() * 3);
      for (let i = 0; i < limbs; i++) {
        const a = i / limbs * TAU + rnd() * .8, len = H * (.22 + rnd() * .16), rise = H * (.14 + rnd() * .16), y = H * (.3 + rnd() * .2), from = vec([lean * .3, y, 0]), to = vec([Math.cos(a) * len, y + rise, Math.sin(a) * len]), elbow = from.clone().lerp(to, .5); elbow.y += rise * .15;
        out.wood.push(wood([from, elbow, to], [H * .02 * slim, H * .006], 5, bark, [.2, .6])); ends.push(to);
        if (bare) out.wood.push(wood([to, to.clone().add(vec([Math.cos(a + .6) * len / 2, rise * .4, Math.sin(a + .6) * len / 2]))], [H * .008, H * .002], 4, bark, [.6, .9]));
      }
      if (bare) return 'leaf';
      const fall = kind === 'willow' ? 1.6 : 1, full = kind === 'birch' ? .8 : 1;
      for (const e of ends) crown(vec([e.x, e.y + H * .03, e.z]), H * (.17 + rnd() * .06) * full, .78 * fall, leaf, rnd, .86 + rnd() * .28, .8, near ? 76 : 38, out);
      crown(vec([head.x, head.y + H * .3, head.z]), H * .25 * full, .9 * fall, leaf, rnd, .86 + rnd() * .28, .8, near ? 110 : 56, out);
      return 'leaf';
    } };

  function grow(kind, o) {
    kind = TREES[kind] ? kind : 'oak';
    const rnd = W.rng((o.seed || 1) * 7919 + kind.length), [usualLeaf, usualBark, usualH] = TREES[kind], out = { wood: [], core: [], cards: [] };
    const leaf = o.color || (o.autumn ? ['#d9772b', '#c9482a', '#e0a83a'][Math.floor(rnd() * 3)] : usualLeaf);
    const card = (GROW[kind] || GROW.broad)(o.height || usualH, rnd, leaf, o.bark || usualBark, o.detail === 'high', out, kind);
    const parts = []; for (const [k, m] of [['wood', 'bark'], ['core', 'core'], ['cards', card]]) if (out[k].length) parts.push({ geometry: BGU.mergeGeometries(out[k], false), material: treeMaterial(m), card: k === 'cards' });
    return { kind, parts };
  }
  const treeMaterials = {};                                // bark, core, leaf, needle: shared by every tree
  function treeMaterial(name) {
    if (treeMaterials[name]) return treeMaterials[name];
    let m;
    if (name === 'bark') {
      m = ctx.mat(white, { vertexColors: true, texture: 'bark', scale: 1.1, bump: .1, rough: .96 }); m.userData.patch = (sh) => windy(sh, '', BRANCHES); m.userData.patchKey = 'sway';
      if (!m.userData.tri) { m.onBeforeCompile = (sh) => m.userData.patch(sh); m.customProgramCacheKey = () => 'sway'; }     // a textured one calls the patch itself (kit-mat.js)
    } else {
      m = new THREE.MeshStandardMaterial({ color: white, vertexColors: true, roughness: .72, side: THREE.DoubleSide, ...(name === 'core' ? {} : { ...shoot(name), alphaTest: .34, alphaToCoverage: true }) });
      m.onBeforeCompile = (sh) => { windy(sh, '', BRANCHES); seenFromBehind(sh); }; m.customProgramCacheKey = () => 'foliage-' + name;
    }
    m.userData.shared = true;
    return (treeMaterials[name] = m);
  }
  const asTree = (o, card) => { shadows(o); o.userData.noHolo = true; if (card) o.userData.noAO = true; return o; };

  function tree(kind = 'oak', o = {}) {
    const t = grow(kind, { detail: 'high', ...o }), g = new THREE.Group();
    for (const p of t.parts) g.add(asTree(new THREE.Mesh(p.geometry, p.material), p.card));
    g.userData.tree = t.kind;
    return g;
  }
  /** Many trees from a few different ones: one draw call for each part of each. */
  function forest(kind, items, o = {}) {
    items = (items || []).filter(Boolean);
    const rnd = W.rng(o.seed || 3), each = Math.max(1, Math.min(4, o.variants || 3)), models = [], woods = new THREE.Group(), tint = new Col();
    for (const k of [].concat(kind)) for (let i = 0; i < each; i++) models.push({ spots: [], tree: grow(k, { seed: (o.seed || 1) + i * 13 + k.length, height: o.height, color: o.color, autumn: o.autumn && rnd() < .8, detail: items.length > 14 ? 'low' : 'high' }) });
    for (const it of items) models[Math.floor(rnd() * models.length)].spots.push(it);
    for (const { tree: t, spots } of models.filter((m) => m.spots.length)) {
      const each = spots.map((it) => { const s = or(it.s, 1), light = .82 + rnd() * .36;
        return { at: pose([it.p[0], it.p[1] - .15 * s, it.p[2]], [0, it.r || 0, 0], [s, s * (.9 + rnd() * .25), s]).clone(), c: [light * (.95 + rnd() * .12), light, light * (.92 + rnd() * .1)] }; });
      for (const p of t.parts) { const im = new THREE.InstancedMesh(p.geometry, p.material, spots.length); each.forEach((e, i) => { im.setMatrixAt(i, e.at); im.setColorAt(i, tint.setRGB(...e.c)); }); woods.add(asTree(settle(im), p.card)); }
    }
    sprout(woods, o.secs);
    return woods;
  }
  /** Everything planted in numbers grows out of the ground, the middle first. */
  function sprout(owner, secs = 1.5) {
    const plots = owner.children.map((im) => {
      const full = im.instanceMatrix.array.slice(0, im.count * 16), wait = Array.from({ length: im.count }, (_, i) => Math.hypot(full[i * 16 + 12], full[i * 16 + 14])), far = Math.max(1e-6, ...wait);
      return { im, full, wait: wait.map((d) => d / far * .62) };
    });
    const show = (grownAt) => { for (const { im, full, wait } of plots) { const now = im.instanceMatrix.array; for (let i = 0; i < im.count; i++) { const k = grownAt(wait[i]); for (let j = i * 16; j < i * 16 + 12; j++) now[j] = full[j] * k; } im.instanceMatrix.needsUpdate = true; } };
    const spring = (t) => (t >= 1 ? 1 : Math.max(1e-4, 1 + 2.4 * (t - 1) ** 3 + 1.4 * (t - 1) ** 2));          // a little past full size, then back
    show(() => 1e-4);
    let began = -1; owner.userData.reveal = 'self';
    owner.userData.tick = (now) => {
      if (began < 0) began = now;
      const u = (now - began) / secs; show((wait) => (u >= 1.02 ? 1 : spring(clamp01((u - wait) / .38))));
      if (u >= 1.02) { const i = autoTick.indexOf(owner); if (i >= 0) autoTick.splice(i, 1); owner.userData.tick = () => {}; }
    };
    autoTick.push(owner);
  }

  /** A boulder: a lumpy ball with a few faces split off, then weathered, layered and set in the ground. */
  function boulder(seed, detail, { jagged = 1, moss = 0, color } = {}) {
    const bare = new THREE.IcosahedronGeometry(1, detail); bare.deleteAttribute('uv'); bare.deleteAttribute('normal');
    const g = BGU.mergeVertices(bare), pos = g.attributes.position, rnd = W.rng(seed * 131 + 7), size = [.95 + rnd() * .55, .58 + rnd() * .34, .9 + rnd() * .5], o = rnd() * 50, n3 = (p, f, up = 0) => noise.n3(p.x * f + o, p.y * f + up, p.z * f);
    const splits = Array.from({ length: 5 + Math.floor(rnd() * 4) }, () => { const y = rnd() * 1.6 - .6, a = rnd() * TAU, r = Math.sqrt(Math.max(0, 1 - y * y)); return { n: vec([r * Math.cos(a), y, r * Math.sin(a)]), at: .6 + rnd() * .28 }; });
    const stone = new Col(color || '#8b867c'), warm = stone.clone().lerp(new Col('#a39274'), .35), green = new Col('#5f7d3f'), c = new Col(), tilt = (rnd() - .5) * .7, p = new Vec(), col = new Float32Array(pos.count * 3);
    for (let i = 0; i < pos.count; i++) {
      p.fromBufferAttribute(pos, i); const lump = n3(p, 1.1); p.multiplyScalar(1 + lump * .34 * jagged);
      for (const s of splits) { const over = p.dot(s.n) - s.at; if (over > 0) p.addScaledVector(s.n, -over * .94); }
      const ridge = 1 - Math.abs(n3(p, 2.5, 9)), layer = Math.sin((p.y + p.x * tilt) * 11 + lump * 2.5);
      p.multiplyScalar(1 + ((ridge * ridge - .4) * .12 + n3(p, 6.5, 3) * .035 + layer * .016) * jagged);
      const y = Math.max(p.y * size[1], -.3); pos.setXYZ(i, p.x * size[0], y, p.z * size[2]);
      c.copy(stone).lerp(warm, Math.max(0, layer) / 2).multiplyScalar((.7 + ridge * .32 + lump * .08) * (.66 + .34 * Math.min(1, (y + .3) * 1.6)));
      if (moss && p.y > .15) c.lerp(green, clamp01((p.y - .15) * 1.7) * moss * (.5 + lump / 2));
      c.toArray(col, i * 3);
    }
    g.setAttribute('color', new THREE.BufferAttribute(col, 3)); g.computeVertexNormals();
    return g;
  }
  const stony = (size) => ctx.mat(white, { vertexColors: true, texture: 'rock', scale: Math.max(.5, size * 1.5), bump: size * .09, rough: .94 });
  function rock(o = {}) { const size = o.size || R() * .03, m = shadows(new THREE.Mesh(boulder(o.seed || 1, 4, o), stony(size))); m.scale.setScalar(size); return m; }
  function rocks(items, o = {}) {
    items = (items || []).filter(Boolean);
    const field = new THREE.Group(), rnd = W.rng(o.seed || 21), size = o.size || 1, usual = size * items.reduce((sum, it) => sum + (it.s || 1), 0) / Math.max(1, items.length), tint = new Col();
    for (let kind = 0; kind < 4; kind++) {
      const mine = items.filter((_, i) => i % 4 === kind); if (!mine.length) continue;
      const im = new THREE.InstancedMesh(boulder((o.seed || 1) + kind * 5, items.length > 240 ? 2 : 3, o), stony(usual), mine.length);
      mine.forEach((it, i) => { const s = or(it.s, 1) * size, light = .84 + rnd() * .3;
        im.setMatrixAt(i, pose([it.p[0], it.p[1] + s * .12, it.p[2]], [(rnd() - .5) * .5, it.r || rnd() * TAU, (rnd() - .5) * .5], [s * (.85 + rnd() * .3), s * (.8 + rnd() * .35), s * (.85 + rnd() * .3)]));
        im.setColorAt(i, tint.setRGB(light, light * (.97 + rnd() * .05), light * (.94 + rnd() * .08))); });
      field.add(shadows(settle(im)));
    }
    sprout(field, 1.1);
    return field;
  }

  // ---------------------------------------------------------------- what is built: the shape brush
  const v2 = (pts) => pts.map((p) => new THREE.Vector2(p[0], p[1]));
  /** W.prop: shapes put down one by one, melted into one mesh for each surface. b.mat(name) picks the surface for what follows. */
  function prop(build, o = {}) {
    const surfaces = new Map(); let brush = null;
    // a product never has razor edges; anything measured in metres gets 12 mm
    const soft = ctx.units === 'm' ? .012 : R() * .012, edge = o.bevel === true ? soft : o.bevel === undefined ? (ctx.stage() === 'studio' ? soft : 0) : +o.bevel || 0;
    const mat = (name = 'plain', opts = {}) => {
      const key = name + JSON.stringify(opts); if (!surfaces.has(key)) surfaces.set(key, { name: String(name).toLowerCase(), opts: opts || {}, shapes: [], color: null });
      brush = surfaces.get(key); return b;
    };
    const put = (g, color = '#888') => {
      if (!brush) mat();
      g = g.index ? g.toNonIndexed() : g; for (const k of Object.keys(g.attributes)) if (k !== 'position' && k !== 'normal') g.deleteAttribute(k);
      if (!g.attributes.normal) g.computeVertexNormals();
      brush.shapes.push(paint(g, color || '#888')); brush.color = brush.color || color || '#888';
      const hand = { geo: g,
        at(x, y, z) { g.translate(x, y, z); return hand; },
        rot(x = 0, y = 0, z = 0) { g.applyMatrix4(pose([0, 0, 0], [x, y, z], [1, 1, 1])); return hand; },
        scale(x, y, z) { g.scale(x, or(y, x), or(z, x)); return hand; } };
      return hand;
    };
    const rounded = (w, h, d, seg, r) => new RoundedBoxGeometry(w, h, d, seg, r), sides = (n) => Math.max(3, n);
    const b = { mat,
      box: (w, h, d, c) => put(edge > 0 ? rounded(w, h, d, 2, Math.min(edge, Math.min(w, h, d) * .3)) : new THREE.BoxGeometry(w, h, d), c),
      rbox: (w, h, d, r, c, seg = 4) => { const thin = Math.min(w, h, d); return put(rounded(w, h, d, Math.max(1, Math.min(6, seg | 0)), Math.min(or(r, thin * .12), thin * .49)), c); },
      cyl: (top, bottom, h, c, seg = 28) => put(new THREE.CylinderGeometry(top, bottom, h, sides(seg)), c),
      cone: (r, h, c, seg = 28) => put(new THREE.ConeGeometry(r, h, sides(seg)), c),
      sphere: (r, c, detail = 3) => put(new THREE.IcosahedronGeometry(r, Math.min(5, detail)), c),
      dome: (r, c, seg = 28) => put(new THREE.SphereGeometry(r, seg, Math.round(seg / 2), 0, TAU, 0, TAU / 4), c),
      torus: (r, tube, c, seg = 40) => put(new THREE.TorusGeometry(r, tube, 14, seg), c),
      ring: (outer, inner, h, c, seg = 40) => put(new THREE.LatheGeometry(v2([[inner, -h / 2], [outer, -h / 2], [outer, h / 2], [inner, h / 2], [inner, -h / 2]]), seg), c),
      capsule: (r, len, c) => put(new THREE.CapsuleGeometry(r, len, 8, 20), c),
      lathe: (pts, c, seg = 40) => put(new THREE.LatheGeometry(v2(pts.map((p) => [Math.max(0, p[0]), p[1]])), seg), c),
      extrude: (pts, h, c, bevel = 0) => put(new THREE.ExtrudeGeometry(new THREE.Shape(v2(pts.map((p) => [p[0], -p[1]]))),
        { depth: h, bevelEnabled: bevel > 0, bevelThickness: bevel, bevelSize: bevel, bevelSegments: 3, curveSegments: 16 }).rotateX(-Math.PI / 2), c),
      tube: (pts, r, c, seg = 10) => put(new THREE.TubeGeometry(new THREE.CatmullRomCurve3(pts.map(vec)), Math.max(8, pts.length * 8), r, seg, false), c),
      roof: (w, d, h, c, over = 0) => put(new THREE.ExtrudeGeometry(new THREE.Shape(v2([[-d / 2 - over, 0], [d / 2 + over, 0], [0, h]])), { depth: w + over * 2, bevelEnabled: false }).translate(0, 0, -w / 2 - over).rotateY(Math.PI / 2), c),
      geo: (g, c) => put(g.clone(), c) };
    build(b);
    const meshes = [];
    for (const s of surfaces.values()) {
      const g = s.shapes.length && BGU.mergeGeometries(s.shapes, false); if (!g) continue;
      const m = surface(s, o), mesh = shadows(new THREE.Mesh(g, m), !(m.transparent && m.opacity < .9));
      if (m.isMeshBasicMaterial) mesh.userData.noShadow = true;
      meshes.push(mesh);
    }
    if (!meshes.length) throw new Error('W.prop: the builder added no shapes (call b.box, b.cyl, b.lathe … inside it)');
    return meshes.length === 1 ? meshes[0] : new THREE.Group().add(...meshes);
  }
  /** The material for one name of b.mat(). Most keep the colour of each shape; the ones made of one substance take the first. */
  function surface({ name, opts, color }, o) {
    const own = (extra) => ctx.mat(white, { vertexColors: true, ...extra, ...opts }), first = opts.color || color, glow = opts.intensity || 2.4;
    switch (name) {
      case 'plain': case 'paint': return own({ rough: or(o.rough, .78), metal: o.metal || 0, flat: !!o.flat });
      case 'glow': case 'light': case 'neon': return new THREE.MeshBasicMaterial({ vertexColors: true, toneMapped: false, color: new Col(glow, glow, glow) });
      case 'night': case 'lantern': return ctx.nightGlow(first, glow, opts.day);
      case 'window': case 'windows': return ctx.windowGlass(opts.color || '#ffcf8a', opts.intensity || 2.6);
      case 'glass': return ctx.glass(first, or(opts.opacity, .35));
      case 'cloth': return own({ texture: 'fabric', rough: .96 });
      case 'plastic': return W.plastic(first, opts);
      case 'rubber': return W.rubber(first, opts);
      case 'pcb': return W.pcb(opts);
      case 'fabric': if (ctx.stage() === 'studio') return W.fabric(first, opts);
    }
    if (name.startsWith('metal')) { const kind = (name.split(':')[1] || opts.kind || '').trim(); return kind ? ctx.metal(kind, opts) : own({ metal: 1, rough: .35 }); }
    return ctx.surfaceNames.includes(name) ? own({ texture: name, flat: !!o.flat }) : own({ rough: .8 });
  }

  /** The same thing many times in one draw call. items: [{p: [x,y,z], r: turn | [x,y,z], s: scale | [x,y,z], c: '#hex'}] */
  function instances(src, a, b) {
    const items = ((Array.isArray(a) ? a : b) || []).filter(Boolean), meshes = [], c = new Col();
    if (src && src.isBufferGeometry) meshes.push(new THREE.Mesh(src, a && a.isMaterial ? a : ctx.mat('#999')));
    else if (src && src.isObject3D) src.traverse((m) => { if (m.isMesh) meshes.push(m); });
    if (!meshes.length) throw new Error('W.instances needs a Mesh or Group as its first argument (for example one made with W.prop)');
    const copies = meshes.map((mesh) => {
      const im = new THREE.InstancedMesh(mesh.geometry, mesh.material, Math.max(1, items.length)), inside = mesh !== src && mesh.parent !== src.parent; im.count = items.length; mesh.updateMatrix();
      items.forEach((it, i) => {
        const m = pose(it.p || [0, 0, 0], Array.isArray(it.r) ? it.r : [0, it.r || 0, 0], three(or(it.s, 1))); if (inside) m.multiply(mesh.matrix);
        im.setMatrixAt(i, m); if (it.c) im.setColorAt(i, c.set(it.c));
      });
      if (mesh.userData.noShadow) im.userData.noShadow = true;
      return shadows(settle(im), mesh.castShadow !== false);
    });
    return copies.length === 1 ? copies[0] : new THREE.Group().add(...copies);
  }

  // ---------------------------------------------------------------- what lives: balls and limbs melt into one skin
  /** The distance to every ball and limb, blended, is measured on a grid; the skin is drawn where it is zero (surface nets). */
  function sculpt(build, o = {}) {
    const lumps = [], tone = (c) => new Col(c || '#b9a58a'), b = {
      ball(at, r, c) { const [x, y, z] = three(r), least = Math.min(x, y, z), p = vec(at);
        lumps.push({ c: tone(c), r: Math.max(x, y, z), ends: [p], far: (u, v, w) => (Math.hypot((u - p.x) / x, (v - p.y) / y, (w - p.z) / z) - 1) * least }); return b; },
      limb(from, to, r0, r1, c) { if (typeof r1 === 'string') { c = r1; r1 = r0; } r1 = or(r1, r0); const p = vec(from), q = vec(to), d = q.clone().sub(p), len2 = d.lengthSq() + 1e-9;
        lumps.push({ c: tone(c), r: Math.max(r0, r1), ends: [p, q], far: (u, v, w) => { const x = u - p.x, y = v - p.y, z = w - p.z, t = clamp01((x * d.x + y * d.y + z * d.z) / len2); return Math.hypot(x - d.x * t, y - d.y * t, z - d.z * t) - mix(r0, r1, t); } }); return b; } };
    build(b);
    if (!lumps.length) throw new Error('W.sculpt: add b.ball([x,y,z], radius, color) and b.limb([x,y,z],[x,y,z], rA, rB, color) inside the builder');
    const box = new THREE.Box3(); for (const l of lumps) for (const e of l.ends) box.union(new THREE.Box3().setFromCenterAndSize(e, new Vec(l.r, l.r, l.r).multiplyScalar(2)));
    const melt = Math.max(1e-4, or(o.blend, .35) * lumps.reduce((s, l) => s + l.r, 0) / lumps.length), size = box.getSize(new Vec()), big = Math.max(size.x, size.y, size.z), step = big / Math.min(72, Math.max(20, o.res || 46));
    const field = (x, y, z) => { let d = 1e9; for (const l of lumps) { const e = l.far(x, y, z), k = clamp01(.5 + (d - e) / (2 * melt)); d = mix(d, e, k) - melt * k * (1 - k); } return d; };
    box.expandByScalar(step * 2.5 + melt / 2);
    const lo = box.min, count = box.getSize(new Vec()).divideScalar(step), nx = Math.ceil(count.x) + 1, ny = Math.ceil(count.y) + 1, nz = Math.ceil(count.z) + 1, sx = 1, sy = nx, sz = nx * ny;
    const depth = new Float32Array(nx * ny * nz), corner = new Int32Array(nx * ny * nz).fill(-1), skin = new Skin();
    for (let z = 0, i = 0; z < nz; z++) for (let y = 0; y < ny; y++) for (let x = 0; x < nx; x++, i++) depth[i] = field(lo.x + x * step, lo.y + y * step, lo.z + z * step);
    // one corner in every cell the skin passes through, at the middle of where it cuts the cell's twelve edges
    const CUBE = [0, 1, 2, 3, 4, 5, 6, 7].map((k) => ({ x: k & 1, y: (k >> 1) & 1, z: k >> 2, by: (k & 1) * sx + ((k >> 1) & 1) * sy + (k >> 2) * sz })), EDGES = [];
    CUBE.forEach((p, i) => { for (const bit of [1, 2, 4]) if (!(i & bit)) EDGES.push([p, CUBE[i | bit]]); });
    const eps = step * .7, slope = (x, y, z) => { const n = new Vec(field(x + eps, y, z) - field(x - eps, y, z), field(x, y + eps, z) - field(x, y - eps, z), field(x, y, z + eps) - field(x, y, z - eps)); return n.normalize().toArray(); };
    const toneAt = (x, y, z) => { const far = lumps.map((l) => l.far(x, y, z)), near = Math.min(...far), c = new Col(0, 0, 0); let all = 0;
      lumps.forEach((l, i) => { const k = Math.max(0, 1 - (far[i] - near) / (melt * 1.2 + 1e-6)) ** 3; all += k; c.r += l.c.r * k; c.g += l.c.g * k; c.b += l.c.b * k; }); return c.multiplyScalar(1 / all); };
    for (let z = 0; z < nz - 1; z++) for (let y = 0; y < ny - 1; y++) for (let x = 0; x < nx - 1; x++) {
      const i = x + y * sy + z * sz; let n = 0, u = 0, v = 0, w = 0;
      for (const [p, q] of EDGES) { const a = depth[i + p.by], e = depth[i + q.by]; if ((a < 0) === (e < 0)) continue; const t = a / (a - e); n++; u += mix(p.x, q.x, t); v += mix(p.y, q.y, t); w += mix(p.z, q.z, t); }
      if (n) { const at = [lo.x + (x + u / n) * step, lo.y + (y + v / n) * step, lo.z + (z + w / n) * step]; corner[i] = skin.dot(at, { n: slope(...at), c: toneAt(...at) }); }
    }
    // a face across every grid line that goes from inside to outside: the four cells around that line
    for (let z = 1; z < nz - 1; z++) for (let y = 1; y < ny - 1; y++) for (let x = 1; x < nx - 1; x++) {
      const i = x + y * sy + z * sz, inside = depth[i] < 0;
      for (const [ahead, one, two] of [[sx, sy, sz], [sy, sz, sx], [sz, sx, sy]]) {
        if (inside === (depth[i + ahead] < 0)) continue;
        const ring = [corner[i - one - two], corner[i - two], corner[i], corner[i - one]]; if (ring.some((k) => k < 0)) continue;
        if (!inside) ring.reverse();
        skin.quad(...ring);
      }
    }
    if (!skin.faces.length) throw new Error('W.sculpt produced no surface: check the radii and positions');
    return shadows(new THREE.Mesh(skin.geometry(), ctx.mat(white, { vertexColors: true, texture: o.texture, scale: o.scale || big * .45, bump: o.bump, rough: or(o.rough, .78), metal: o.metal || 0 })));
  }

  // ---------------------------------------------------------------- houses: a plan becomes a model
  const FLOORS = { wood: ['planks', '#b08a5e'], oak: ['planks', '#b9935f'], walnut: ['planks', '#7b5a3f'], deck: ['planks', '#8a6a48'], tiles: ['tiles', '#d9d6cf'], marble: ['marble', '#e9e6e0'],
    concrete: ['concrete', '#a9a7a2'], stone: ['cobble', '#a9a498'], grass: ['grass', '#6f9645'], carpet: ['cloth', '#b9b2a6'] };
  Object.assign(FLOORS, { planks: FLOORS.wood, tile: FLOORS.tiles });
  const FLOOR_FOR = [[/bath|wc|toilet|shower|laundry|utility|en-?suite|powder|kitchen|pantry/i, 'tiles'], [/bed|closet|wardrobe|nursery/i, 'carpet'], [/garage|stor(?:e|age)|plant|mech/i, 'concrete'],
    [/balcony|terrace|deck|patio|porch|veranda/i, 'deck'], [/garden|yard|lawn/i, 'grass']];
  const GRID = .05;                                        // walls sit on a 5 cm grid, so rooms drawn by hand still meet

  /** The walls between some rooms: the plan is cut into cells, each cell belongs to a room, and a wall stands wherever two
      neighbours don't belong together. -> [{axis, c, a, b, type: 'out' | 'in', out, openings}], on x = c or z = c, from a to b. */
  function wallsOf(rooms, together) {
    const lines = (lo, hi) => [...new Set(rooms.flatMap((r) => [r[lo], r[hi]]))].sort((p, q) => p - q), xs = lines('x0', 'x1'), zs = lines('z0', 'z1'), walls = [];
    const area = (r) => (r.x1 - r.x0) * (r.z1 - r.z0), byArea = rooms.slice().sort((p, q) => area(p) - area(q));       // a room drawn inside another is the smaller one
    const owner = (i, j) => (i < 0 || j < 0 || i >= xs.length - 1 || j >= zs.length - 1 ? null : byArea.find((r) => r.x0 <= xs[i] && r.x1 >= xs[i + 1] && r.z0 <= zs[j] && r.z1 >= zs[j + 1]) || null);
    const walk = (axis, across, along, before, after) => across.forEach((c, i) => { let wall = null;
      for (let j = 0; j < along.length - 1; j++) {
        const p = before(i, j), q = after(i, j), type = p && q ? (p === q || together(p, q) ? null : 'in') : p || q ? 'out' : null, out = p ? 1 : -1;
        if (wall && type === wall.type && (type === 'in' || out === wall.out)) wall.b = along[j + 1] * GRID;
        else { wall = type && { axis, c: c * GRID, a: along[j] * GRID, b: along[j + 1] * GRID, type, out, openings: [] }; if (wall) walls.push(wall); }
      } });
    walk('x', xs, zs, (i, j) => owner(i - 1, j), (i, j) => owner(i, j));
    walk('z', zs, xs, (i, j) => owner(j, i - 1), (i, j) => owner(j, i));
    return walls;
  }
  /** A door or a window goes into the nearest wall that has room for it, and never on top of another one. */
  function cutOpening(walls, d, kind, H) {
    if (!d || typeof d.x !== 'number' || typeof d.z !== 'number') return;
    const door = kind === 'door', w = Math.max(.5, d.width || (door ? .9 : 1.2)), spot = (wall) => (wall.axis === 'x' ? [d.z, d.x] : [d.x, d.z]);
    const off = (wall) => { const [along, across] = spot(wall); return Math.abs(across - wall.c) + 2 * Math.max(0, wall.a - along, along - wall.b); };
    const wall = walls.filter((x) => (door || x.type === 'out') && x.b - x.a >= w + .2).sort((p, q) => off(p) - off(q))[0]; if (!wall || off(wall) > 1.3) return;
    const at = Math.min(wall.b - w / 2 - .1, Math.max(wall.a + w / 2 + .1, spot(wall)[0])); if (wall.openings.some((q) => Math.abs(q.at - at) < (q.w + w) / 2 + .1)) return;
    wall.openings.push({ at, w, kind, front: !!d.front, sill: door ? 0 : Math.max(0, or(d.sill, .9)), head: Math.min(H - .22, d.head || (door ? 2.05 : 2.15)) });
  }

  function floorplan(o = {}) {
    const owner = this && typeof this.add === 'function' ? this : null; ctx.units = 'm';
    const H = o.height || 2.7, level = o.level || 0, y0 = or(o.y, level * (H + .3)), cell = (v) => Math.round(v / GRID);
    const rooms = (o.rooms || []).filter((r) => r && [r.x0, r.x1, r.z0, r.z1].every((v) => typeof v === 'number' && isFinite(v)))
      .map((r, i) => ({ name: String(r.name || `Room ${i + 1}`), floor: r.floor, color: r.color, x0: cell(Math.min(r.x0, r.x1)), x1: cell(Math.max(r.x0, r.x1)), z0: cell(Math.min(r.z0, r.z1)), z1: cell(Math.max(r.z0, r.z1)) }))
      .filter((r) => r.x1 - r.x0 > 4 && r.z1 - r.z0 > 4);
    if (!rooms.length) throw new Error('W.floorplan needs rooms: [{name, x0, z0, x1, z1}] in metres');
    const open = (o.open || []).filter((p) => p && p.length > 1), walls = wallsOf(rooms, (p, q) => p.name === q.name || open.some(([a, b]) => (a === p.name && b === q.name) || (a === q.name && b === p.name)));
    for (const d of o.doors || []) cutOpening(walls, d, 'door', H);
    for (const d of o.windows || []) cutOpening(walls, d, 'window', H);
    for (const w of walls) w.openings.sort((p, q) => p.at - q.at);
    for (const r of rooms) for (const k of ['x0', 'x1', 'z0', 'z1']) r[k] *= GRID;
    const thick = (w) => (w.type === 'out' ? o.thick || .24 : .1);

    const shell = prop((b) => {
      const slab = (w, from, to, low, high, t, c) => { if (to - from < .01 || high - low < .01) return; const mid = (from + to) / 2, y = y0 + (low + high) / 2;
        if (w.axis === 'x') b.box(t, high - low, to - from, c).at(w.c, y, mid); else b.box(to - from, high - low, t, c).at(mid, y, w.c); };
      b.mat('plaster');
      for (const w of walls) {
        const t = thick(w), c = w.type === 'out' ? o.exterior || '#e3ddd1' : o.wall || '#f1ede5'; let from = w.a - t / 2;
        for (const q of w.openings) { const l = q.at - q.w / 2, r = q.at + q.w / 2; slab(w, from, l, 0, H, t, c); slab(w, l, r, q.head, H, t, c); if (q.sill > .02) slab(w, l, r, 0, q.sill, t, c); from = r; }
        slab(w, from, w.b + t / 2, 0, H, t, c);
      }
      b.mat('plain', { rough: .9 });                       // dark tops, the way a cut looks in an architect's model
      for (const w of walls) slab(w, w.a - thick(w) / 2, w.b + thick(w) / 2, H, H + .02, thick(w), '#2c3036');
    }, { bevel: 0 });

    const fittings = walls.some((w) => w.openings.length) ? prop((b) => { for (const w of walls) for (const q of w.openings) fit(b, w, q, thick(w), y0, o); }, { bevel: 0 }) : null;

    const named = new Set(), floors = rooms.map((r) => {
      const [name, usual] = FLOORS[String(r.floor || (FLOOR_FOR.find(([re]) => re.test(r.name)) || [0, 'planks'])[1]).toLowerCase()] || FLOORS.planks, w = r.x1 - r.x0, d = r.z1 - r.z0, cx = (r.x0 + r.x1) / 2, cz = (r.z0 + r.z1) / 2;
      const mesh = prop((b) => { b.mat(name).box(w, .05, d, r.color || usual).at(cx, y0 - .025, cz); }, { bevel: 0 }); mesh.castShadow = false; mesh.name = r.name;
      const label = named.has(r.name) ? null : `${r.name} · ${w.toFixed(1)} × ${d.toFixed(1)} m`; named.add(r.name);
      return { name: r.name, mesh, w, d, cx, cz, x0: r.x0, z0: r.z0, x1: r.x1, z1: r.z1, y: y0, label };
    });
    const all = (k, f) => f(...rooms.map((r) => r[k])), bounds = { x0: all('x0', Math.min), z0: all('z0', Math.min), x1: all('x1', Math.max), z1: all('z1', Math.max) };
    const margin = o.site === false ? 0 : (o.site && o.site.margin) || 2.6, lot = { x0: bounds.x0 - margin, z0: bounds.z0 - margin, x1: bounds.x1 + margin, z1: bounds.z1 + margin };
    const lw = lot.x1 - lot.x0, ld = lot.z1 - lot.z0, middle = [(lot.x0 + lot.x1) / 2, (lot.z0 + lot.z1) / 2]; let site = null;
    if (margin && !(level > 0) && ctx.stage() === 'studio') {    // the lawn it stands on, on a plinth, like a maquette on the bench
      ctx.dropBench(.42); if (ctx.moodName() === 'studio') ctx.mood('day');
      site = prop((b) => { b.mat('concrete').rbox(lw, .34, ld, .08, '#77787a', 2).at(middle[0], -.25, middle[1]);
        b.mat('grass', { scale: 2.2, bump: .03 }).rbox(lw - .16, .1, ld - .16, .04, (o.site && o.site.color) || '#4f7039', 2).at(middle[0], -.075, middle[1]); }, { bevel: 0 });      // its top is 25 mm below the floors
      site.userData.ground = true; site.traverse((m) => { m.userData.noHolo = true; });
    }
    const find = (n) => { const q = String(n).toLowerCase(); return floors.find((f) => f.name.toLowerCase() === q) || floors.find((f) => f.name.toLowerCase().includes(q)) || null; };
    const plan = { rooms: floors, floors, walls: shell, fittings, bounds, lot, site, y: y0, top: y0 + H, height: H, room: find,
      inside: (x, z, pad = 0) => rooms.some((r) => x > r.x0 - pad && x < r.x1 + pad && z > r.z0 - pad && z < r.z1 + pad) };
    if (owner && o.add !== false) {                        // it adds itself: the floors, then the walls. Pulled apart, the walls lift clear of the furniture.
      const [ex, ey, ez] = o.explode || [0, 0, 0], up = { explode: [ex, ey + H + .55, ez] }, tag = o.tag || `level-${level}`, own = o.explode ? { explode: o.explode } : {};
      if (site) { owner.add('site', site, { spawn: 'pop', secs: .6 }); ctx.frame([middle[0], 1.2, middle[1]], Math.hypot(lw, ld) * .4, { elevation: 40 }); }
      for (const f of floors) owner.add(`${tag}-${f.name.toLowerCase().replace(/[^a-z0-9]+/g, '-')}-floor`, f.mesh, { spawn: 'pop', secs: .5, ...own, ...(f.label ? { label: f.label } : {}) });
      owner.add(`${tag}-walls`, shell, { spawn: 'rise', secs: 1.5, label: level ? 'Upper walls' : 'Walls', ...up });
      if (fittings) owner.add(`${tag}-doors-windows`, fittings, { spawn: 'pop', secs: .7, ...up });
    }
    return plan;
  }
  /** What fills an opening: a frame, and then panes and a sill, or a door that stands ajar (a front door is shut). */
  function fit(b, wall, q, t, y0, o) {
    const frame = o.frames || '#f7f5f0', deep = t + .04, bar = .05, h = q.head - q.sill, side = (q.w - bar) / 2;
    const put = (shape, along, y, across = 0) => (wall.axis === 'x' ? shape.rot(0, Math.PI / 2, 0).at(wall.c + across, y0 + y, along) : shape.at(along, y0 + y, wall.c + across));
    b.mat('plain', { rough: .5 });
    put(b.box(q.w, bar, deep, frame), q.at, q.head - bar / 2);
    for (const s of [-1, 1]) put(b.box(bar, h, deep, frame), q.at + s * side, q.sill + h / 2);
    if (q.kind === 'window') {
      put(b.box(q.w, bar, deep, frame), q.at, q.sill + bar / 2);
      const panes = Math.max(1, Math.round(q.w / .9)); for (let i = 1; i < panes; i++) put(b.box(.035, h, .05, frame), q.at + q.w * (i / panes - .5), q.sill + h / 2);
      if (q.sill > .02) put(b.box(q.w + .16, .04, t + .14, frame), q.at, q.sill - .02, wall.out * .03);
      b.mat('window'); put(b.box(q.w - bar * 2, h - bar * 2, .02, '#1b2229'), q.at, q.sill + h / 2);
      return;
    }
    const w = q.w - bar * 2, tall = h - bar - .01, hinge = wall.axis === 'x' ? 1 : -1;      // which jamb it hangs on
    if (q.front) b.mat('plain', { rough: .45 }); else b.mat('planks', { scale: 1.6 });
    put(b.box(w, tall, .045, q.front ? o.frontDoor || '#2f4a3c' : o.doorColor || '#c9b48c').at(w / 2, 0, 0).rot(0, q.front ? 0 : -.66, 0), q.at + hinge * w / 2, tall / 2);
  }

  /** A roof over a rectangle ({x0, z0, x1, z1}: a plan's bounds, or any): hip, gable or flat, standing on y. */
  function roof(on, o = {}) {
    const kind = (/flat|gable/i.exec(o.kind || '') || ['hip'])[0].toLowerCase(), over = or(o.overhang, .45), y = or(o.y, 2.7), w = on.x1 - on.x0 + over * 2, d = on.z1 - on.z0 + over * 2, cx = (on.x0 + on.x1) / 2, cz = (on.z0 + on.z1) / 2;
    const texture = o.texture || (kind === 'flat' ? 'concrete' : 'tiles'), color = o.color || (kind === 'flat' ? '#8d9096' : texture === 'slate' ? '#59606a' : '#8a4f3c'), g = new THREE.Group(); g.userData.roof = kind;
    if (kind === 'flat') {
      g.add(prop((b) => { b.mat(texture).box(w, .2, d, color).at(cx, y + .1, cz); b.mat('plain', { rough: .7 });
        for (const s of [-1, 1]) { b.box(w, .34, .18, '#e3ddd1').at(cx, y + .37, cz + s * (d / 2 - .09)); b.box(.18, .34, d, '#e3ddd1').at(cx + s * (w / 2 - .09), y + .37, cz); } }, { bevel: 0 }));
      return g;
    }
    const long = Math.max(w, d) / 2, short = Math.min(w, d) / 2, rise = o.height || short * 2 * or(o.pitch, .3), ridge = kind === 'gable' ? long : Math.max(0, long - short), base = y + .14, tone = new Col(color), skin = new Skin();
    const at = (u, up, v) => (w >= d ? [cx + u, base + up, cz + v] : [cx + v, base + up, cz + u]), eaves = [at(-long, 0, -short), at(long, 0, -short), at(long, 0, short), at(-long, 0, short)], top = [at(-ridge, rise, 0), at(ridge, rise, 0)];
    const middle = vec([cx, base + rise * .3, cz]), one = new Vec(), two = new Vec();
    for (const f of [[eaves[0], eaves[1], top[1], top[0]], [eaves[2], eaves[3], top[0], top[1]], [eaves[1], eaves[2], top[1]], [eaves[3], eaves[0], top[0]], eaves]) {
      const face = f.slice(), n = one.copy(vec(f[1])).sub(vec(f[0])).cross(two.copy(vec(f[2])).sub(vec(f[0]))).normalize();
      if (n.dot(vec(f[0]).sub(middle)) < 0) { n.negate(); face.reverse(); }                  // every face looks outward
      const k = face.map((p) => skin.dot(p, { n: n.toArray(), c: tone, shade: n.y < -.5 ? .6 : 1 })); skin.tri(k[0], k[1], k[2]); if (k.length > 3) skin.tri(k[0], k[2], k[3]);
    }
    g.add(shadows(new THREE.Mesh(skin.geometry(true), ctx.mat(white, { vertexColors: true, texture, rough: .86 }))));
    g.add(prop((b) => { b.mat('plain', { rough: .7 }).box(w, .14, d, '#efebe3').at(cx, y + .07, cz); }, { bevel: 0 }));      // the eaves, so it has a body when it is lifted off
    g.userData.ridge = base + rise;
    return g;
  }

  // ---------------------------------------------------------------- furniture, fixtures and a car
  // Real sizes in metres. Each stands on y = 0 round its own middle and faces +z: a bed's head and a sofa's back are at -z.
  const WOOD = '#8a6a4a', DARK = '#2b2d31', CHROME = '#dddddd', STONE = '#e9e6e0', PORCELAIN = '#f7f7f5';
  const corners = (w, d, inset, f) => { for (const x of [-1, 1]) for (const z of [-1, 1]) f(x * (w / 2 - inset), z * (d / 2 - inset)); };
  const row = (n, pitch, f) => { for (let i = 0; i < n; i++) f((i - (n - 1) / 2) * pitch, i); };
  const seams = (n, w, f) => { for (let i = 1; i < n; i++) f(-w / 2 + i * w / n); };
  /** The brush for furniture: block() is a soft-edged box standing with its FOOT at y, not its middle. */
  const bench = (b) => ({ b, mat: (...a) => b.mat(...a), block: (w, h, d, r, c, x = 0, y = 0, z = 0) => b.rbox(w, h, d, r, c, 2).at(x, y + h / 2, z), box: (w, h, d, c, x = 0, y = 0, z = 0) => b.box(w, h, d, c).at(x, y + h / 2, z),
    post: (r, h, c, x = 0, y = 0, z = 0, seg = 8, r2 = r) => b.cyl(r, r2, h, c, seg).at(x, y + h / 2, z),
    legs(w, d, h, c = DARK, r = .022) { corners(w, d, .06, (x, z) => this.post(r, h, c, x, 0, z)); } });
  const seat = (k, x, z, turn, c = '#8a6f52') => {         // one dining chair, its back away from where it faces
    const put = (s) => s.rot(0, turn, 0).at(x, 0, z);
    put(k.b.rbox(.42, .05, .42, .02, c, 2).at(0, .45, 0)); put(k.b.rbox(.42, .46, .04, .02, c, 2).at(0, .72, -.19));
    corners(.34, .34, 0, (lx, lz) => put(k.b.cyl(.018, .018, .44, DARK, 6).at(lx, .22, lz)));
  };
  // The first pattern that fits the name wins, so the narrow ones come before the wide ones.
  const POTTED = /plant|tree|palm|fern/, CATALOGUE = [
    [/sofa|couch|settee|sectional|loveseat|armchair/, (k, { kind, w, d = .92, c = '#8d949c' }) => {
      w = w || (/armchair/.test(kind) ? .95 : /loveseat/.test(kind) ? 1.5 : 2.2); const cushions = Math.max(1, Math.round((w - .36) / .75));
      k.mat('cloth'); k.block(w, .3, d, .06, c, 0, .08); k.block(w, .46, .2, .07, c, 0, .37, .1 - d / 2); for (const s of [-1, 1]) k.block(.18, .34, d, .07, c, s * (w / 2 - .09), .35);
      row(cushions, (w - .38) / cushions, (x) => k.block((w - .4) / cushions, .14, d - .32, .06, c, x, .38, .08)); k.mat('plain'); k.legs(w, d, .08); }],
    [/night|bedside|side-table/, (k, { c = WOOD }) => { k.mat('planks'); k.block(.45, .5, .4, .02, c); k.mat('plain'); k.post(.015, .14, DARK, 0, .5, 0, 6); k.mat('night'); k.post(.09, .2, '#ffd9a0', 0, .58, 0, 14, .12); }],
    [/bed|cot|crib/, (k, { kind, w, d = 2.05, c = '#8fa3b3' }) => {
      const single = /single|twin|kid|child|cot|crib|bunk/.test(kind), pillows = single ? 1 : 2; w = w || (single ? .95 : /king/.test(kind) ? 1.9 : 1.6);
      k.mat('planks'); k.block(w + .08, .28, d + .06, .03, WOOD, 0, .03); k.block(w + .08, .95, .08, .03, WOOD, 0, .025, -d / 2);
      k.mat('cloth'); k.block(w, .22, d - .04, .08, '#f3f0ea', 0, .31, .02); k.block(w + .02, .08, d * .62, .04, c, 0, .51, d * .17); row(pillows, w / pillows, (x) => k.block(w / pillows - .12, .12, .42, .05, white, x, .52, .34 - d / 2)); }],
    [/dining|table-and-chairs/, (k, { w = 1.8, d = .95, c = '#9b7a55', o }) => {
      const seats = o.seats || (w >= 1.7 ? 6 : 4), ends = seats > 4, side = Math.floor((seats - (ends ? 2 : 0)) / 2);
      k.mat('planks'); k.block(w, .05, d, .02, c, 0, .72); k.mat('plain'); k.legs(w, d, .72, '#7a5f43', .03);
      row(side, w / (side + .2), (x) => { seat(k, x, d / 2 + .12, Math.PI); seat(k, x, -d / 2 - .12, 0); });
      if (ends) for (const s of [-1, 1]) seat(k, s * (w / 2 + .12), 0, -s * Math.PI / 2); }],
    [/coffee/, (k, { w = 1.1, d = .6, c = '#9b7a55' }) => { k.mat('planks'); k.block(w, .05, d, .02, c, 0, .375); k.mat('plain'); k.legs(w, d, .38); }],
    [/desk|office|workstation/, (k, { w = 1.4, d = .68, c = '#b08a5e' }) => { const z = .16 - d / 2;
      k.mat('planks'); k.block(w, .04, d, .015, c, 0, .72); k.mat('plain'); k.legs(w, d, .72); k.box(.14, .02, .12, DARK, 0, .76, z); k.box(.03, .1, .03, DARK, 0, .77, z); k.box(.5, .32, .02, '#0d0e10', 0, .84, z); seat(k, 0, d / 2 + .1, Math.PI, '#3a3d42'); }],
    [/chair|stool/, (k, { c }) => { k.mat('plain'); seat(k, 0, 0, 0, c); }],
    [/island/, (k, { w = 1.9, d = .95, c = '#3a4046' }) => { const z = d / 2 + .3;
      k.mat('plain', { rough: .6 }); k.block(w, .86, d, .02, c); k.mat('marble'); k.block(w + .06, .04, d + .06, .015, STONE, 0, .86); k.mat('plain'); row(Math.round(w / .65), .62, (x) => { k.post(.17, .04, '#8a6f52', x, .64, z, 16); k.post(.02, .64, DARK, x, 0, z, 6); }); }],
    [/kitchen|counter|cabinets|worktop/, (k, { w = 2.6, d = .62, c = '#eceae4', o }) => { const sink = -w * .22;
      k.mat('plain', { rough: .55 }); k.block(w, .86, d - .02, .015, c); seams(Math.round(w / .6), w, (x) => k.box(.008, .76, .01, '#b9b6ae', x, .07, d / 2 - .012)); if (o.uppers !== false) k.block(w, .62, .34, .015, c, 0, 1.47, .17 - d / 2);
      k.mat('marble'); k.block(w + .02, .04, d + .02, .012, '#d9d6cf', 0, .86); k.box(w, .5, .02, '#e4e1da', 0, .92, .01 - d / 2);
      k.mat('metal:steel'); k.box(.5, .012, .38, '#c9ccd0', sink, .897, .02); k.post(.014, .22, '#c9ccd0', sink, .9, -.16); k.box(.03, .03, .16, '#c9ccd0', sink, 1.095, -.09); k.mat('plain', { rough: .15 }); k.box(.58, .01, .5, '#101114', w * .22, .898, .02); }],
    [/fridge|refrigerator|freezer/, (k, { c = '#c9ccd1' }) => { const grey = '#8d9096'; k.mat('plain', { rough: .32, metal: .7 }); k.block(.72, 1.85, .68, .02, c); k.box(.7, .008, .01, grey, 0, 1.196, .345); k.box(.02, .5, .03, grey, -.28, 1.25, .35); k.box(.02, .4, .03, grey, -.28, .6, .35); }],
    [/wardrobe|closet|cupboard/, (k, { w = 1.6, c = '#e7e2d8' }) => { k.mat('plain', { rough: .6 }); k.block(w, 2.1, .6, .015, c); seams(Math.round(w / .5), w, (x) => k.box(.008, 2, .01, '#bfb9ac', x, .05, .302)); }],
    [/book|shelf|shelving/, (k, { w = .95 }) => {
      const spines = ['#8a3b32', '#2f4a5c', '#c9a44a', '#3f5a4a', '#e6e0d3', '#5c4a6e', '#a65b3c'], rnd = W.rng(7);
      k.mat('planks'); k.box(w, 1.9, .03, WOOD, 0, 0, -.14); for (const s of [-1, 1]) k.box(.03, 1.9, .3, WOOD, s * (w / 2 - .015)); for (let i = 0; i < 6; i++) k.box(w, .03, .3, WOOD, 0, .015 + i * .37);
      k.mat('plain', { rough: .8 });
      for (let i = 0; i < 5; i++) for (let x = .06 - w / 2; x < w / 2 - .1;) { const t = .03 + rnd() * .035, h = .22 + rnd() * .1; k.box(t, h, .2, spines[Math.floor(rnd() * spines.length)], x + t / 2, .045 + i * .37, .01); x += t + (rnd() < .12 ? .084 : .004); } }],
    [/tv|television|media/, (k, { w = 1.7, c = '#7b5a3f' }) => { k.mat('planks'); k.block(w, .42, .4, .02, c, 0, .02); k.mat('plain', { rough: .12 }); k.box(.3, .04, .18, '#1a1b1e', 0, .44, -.08); k.block(w * .78, w * .44, .035, .01, '#0b0c0e', 0, .5 + w * .04, -.08); }],
    [/bath(?!room)|tub/, (k, { w = 1.7 }) => { k.mat('plain', { rough: .12 }); k.block(w, .56, .76, .1, PORCELAIN); k.block(w - .16, .02, .6, .08, '#dbe7ec', 0, .555); k.mat('metal:chrome'); k.post(.016, .18, CHROME, .12 - w / 2, .57); k.box(.12, .025, .03, CHROME, .17 - w / 2, .7275); }],
    [/shower/, (k, { w = .95 }) => { const e = w / 2; k.mat('plain', { rough: .2 }); k.block(w, .06, w, .02, '#f2f2f0'); k.mat('glass', { opacity: .22 }); k.box(w, 2, .012, '#cfe6ee', 0, .05, e); k.box(.012, 2, w, '#cfe6ee', e, .05);
      k.mat('metal:chrome'); k.post(.012, 2, CHROME, .08 - e, .03, .08 - e); k.post(.1, .02, CHROME, .2 - e, 2.01, .2 - e, 16); }],
    [/toilet|wc/, (k) => { k.mat('plain', { rough: .12 }); k.block(.36, .4, .52, .14, PORCELAIN, 0, 0, .04); k.block(.36, .035, .44, .1, white, 0, .4025, .06); k.block(.38, .38, .18, .04, PORCELAIN, 0, .43, -.24); }],
    [/basin|sink|vanity/, (k, { w = .75, c = '#dcd7cc' }) => { k.mat('plain', { rough: .55 }); k.block(w, .8, .46, .015, c); k.mat('marble'); k.block(w + .02, .03, .48, .01, '#eeebe5', 0, .8); k.mat('plain', { rough: .1 }); k.post(.17, .02, PORCELAIN, 0, .825, .02, 20, .14);
      k.mat('metal:chrome'); k.post(.012, .16, CHROME, 0, .82, -.16); k.box(.025, .02, .12, CHROME, 0, .96, -.11); k.mat('plain', { rough: .04, metal: .9 }); k.box(w * .8, .7, .015, '#cfd8dc', 0, 1.15, -.22); }],
    [/wash|dryer|laundry/, (k) => { k.mat('plain', { rough: .3 }); k.block(.6, .85, .6, .02, '#f2f2f0'); k.mat('plain', { rough: .1 }); k.b.cyl(.2, .2, .02, '#20242a', 20).rot(Math.PI / 2, 0, 0).at(0, .42, .305); }],
    [/rug|carpet|mat/, (k, { w = 2.2, d = 1.5, c }) => { k.mat('cloth'); k.block(w, .016, d, .006, c || '#b9a58a'); k.block(w - .3, .018, d - .3, .006, c ? '#e9e4d8' : '#8f6f55'); }],
    [/lamp|light/, (k, { c = '#ffe0b0' }) => { k.mat('plain', { metal: .8, rough: .4 }); k.post(.14, .025, DARK, 0, 0, 0, 16, .16); k.post(.012, 1.45, DARK, 0, .015); k.mat('night', { intensity: 2.2, day: .25 }); k.post(.14, .28, c, 0, 1.42, 0, 18, .2); }],
    [POTTED, (k, { c = '#d9d2c4' }) => { k.mat('plain', { rough: .7 }); k.post(.17, .32, c, 0, 0, 0, 16, .13); k.mat('dirt'); k.post(.155, .02, '#4a3b2e', 0, .305, 0, 14); }],
    [/car|vehicle|suv|sedan/, (k, { c = '#3d4a57' }) => { k.mat('plain', { rough: .22, metal: .5, clearcoat: 1 }); k.block(1.82, .58, 4.4, .16, c, 0, .33); k.block(1.6, .5, 2.3, .2, c, 0, .85, -.25); k.mat('window'); k.block(1.62, .34, 2.1, .14, '#11161b', 0, .95, -.25);
      k.mat('rubber'); corners(1.64, 2.76, 0, (x, z) => k.b.cyl(.34, .34, .24, '#15161a', 20).rot(0, 0, Math.PI / 2).at(x, .34, z)); }],
    [/./, (k, { w = 1, d = .5, c = WOOD, o }) => { k.mat('planks'); k.block(w, o.h || .75, d, .02, c); }],        // anything else: a plain cabinet of that size
  ];
  function furniture(name, o = {}) {
    const kind = String(name || 'cabinet').toLowerCase().replace(/[\s_]+/g, '-'), [what, make] = CATALOGUE.find(([re]) => re.test(kind)), size = { kind, o, w: o.w || undefined, d: o.d || undefined, c: o.color || undefined };
    let piece = prop((b) => make(bench(b), size), { bevel: 0 });
    if (what === POTTED) {                                     // a pot has something growing in it
      const bush = tree('bush', { height: (o.h || 1.25) * .78, seed: o.seed || 3 }); bush.position.y = .26; bush.scale.setScalar(.8); piece = new THREE.Group().add(piece, bush);
    }
    piece.userData.furniture = kind;
    return piece;
  }

  // ---------------------------------------------------------------- small things
  /** Motes, dust, embers: they drift through a box and come back in on the other side. */
  function particles(o = {}) {
    const n = o.count || 200, area = o.area || [R(), R() * .3, R()], middle = o.center || [0, R() * .15, 0], speed = o.speed || [0, 0, 0], sway = or(o.wobble, R() * .01), glows = o.glow !== false, rnd = W.rng(o.seed || 3), full = or(o.opacity, .9);
    const home = new Float32Array(n * 3), own = new Float32Array(n);
    for (let i = 0; i < n; i++) { for (let k = 0; k < 3; k++) home[i * 3 + k] = middle[k] + (rnd() - .5) * area[k]; own[i] = rnd() * TAU; }
    const g = new THREE.BufferGeometry(); g.setAttribute('position', new THREE.BufferAttribute(home.slice(), 3));
    const m = new THREE.PointsMaterial({ map: dotTexture(), color: new Col(o.color || '#ffe9a8').multiplyScalar(glows ? 2.4 : 1), size: o.size || R() * .012, transparent: true, opacity: full, depthWrite: false, blending: glows ? THREE.AdditiveBlending : THREE.NormalBlending });
    const cloud = new THREE.Points(g, m); cloud.frustumCulled = false; cloud.userData.noShadow = true;
    const drift = (v, k, t) => { if (!speed[k]) return v; const low = middle[k] - area[k] / 2; return low + THREE.MathUtils.euclideanModulo(v + speed[k] * t - low, area[k]); };
    cloud.userData.tick = (t) => {
      const p = g.attributes.position;
      for (let i = 0; i < n; i++) p.setXYZ(i, drift(home[i * 3], 0, t) + Math.sin(t * .7 + own[i]) * sway, drift(home[i * 3 + 1], 1, t) + Math.sin(t * .9 + own[i] * 1.7) * sway * .6, drift(home[i * 3 + 2], 2, t) + Math.cos(t * .6 + own[i]) * sway);
      p.needsUpdate = true; if (o.nightOnly) m.opacity = full * ctx.env.night;
    };
    autoTick.push(cloud);
    return cloud;
  }

  /** A campfire, a torch, a brazier: four flames that flicker, a hot middle, embers and the light they give. */
  function fire(pos, size = R() * .012) {
    const hearth = new THREE.Group(), bright = (c, k, extra) => new THREE.MeshBasicMaterial({ color: new Col(c).multiplyScalar(k), toneMapped: false, ...extra }), dim = (m) => { m.userData.noShadow = true; hearth.add(m); return m; };
    hearth.position.fromArray(pos || [0, 0, 0]);
    const burning = bright('#ff9a3c', 3.2, { transparent: true, opacity: .92, depthWrite: false });
    const flames = [0, 1, 2, 3].map((i) => { const f = dim(new THREE.Mesh(new THREE.ConeGeometry(size * (.5 - i * .08), size * (1.6 - i * .22), 7), burning)); f.position.set((i % 2 - .5) * size * .35, size * (.8 - i * .1), ((i >> 1) - .5) * size * .35); return f; });
    dim(new THREE.Mesh(new THREE.IcosahedronGeometry(size * .32, 1), bright('#fff1b8', 4))).position.y = size * .35;
    const light = new THREE.PointLight('#ff9d4d', size * 60, size * 40, 1.3); light.position.y = size;
    hearth.add(light, particles({ count: 26, center: [0, size * 2.2, 0], area: [size * 1.4, size * 4, size * 1.4], color: '#ffb35a', size: size * .22, speed: [0, size * 1.6, 0], wobble: size * .3 }));
    hearth.userData.tick = (t) => {
      flames.forEach((f, i) => { const tall = 1 + .16 * Math.sin(t * (9 + i * 2.3) + i) + .08 * Math.sin(t * 17.3 + i * 4), thin = 1 / Math.sqrt(tall); f.scale.set(thin, tall, thin); });
      light.intensity = size * 60 * (.85 + .1 * Math.sin(t * 11) + .07 * Math.sin(t * 23.7)) * (.45 + .55 * ctx.env.night + (ctx.stage() === 'world' ? 0 : .5));
    };
    autoTick.push(hearth);
    return hearth;
  }

  /** Words that always face you. */
  function label(text, pos, o = {}) {
    const c = document.createElement('canvas'), g = c.getContext('2d'), px = 56, type = () => Object.assign(g, { font: `600 ${px}px -apple-system,Segoe UI,sans-serif`, textBaseline: 'middle', fillStyle: o.color || '#f3f1ea', shadowColor: 'rgba(0,0,0,.65)', shadowBlur: 12 });
    type(); c.width = Math.ceil(g.measureText(text).width) + 40; c.height = px + 36; type(); g.fillText(text, 20, c.height / 2);       // (a new size clears the pen)
    const map = new THREE.CanvasTexture(c); map.colorSpace = THREE.SRGBColorSpace;
    const sign = new THREE.Sprite(new THREE.SpriteMaterial({ map, transparent: true, depthWrite: false, fog: false })), tall = o.size || R() * .05;
    sign.scale.set(tall * c.width / c.height, tall, 1); sign.position.fromArray(pos || [0, 0, 0]); sign.userData.noShadow = true; ctx.sharp();
    return sign;
  }

  const units = (u) => (ctx.units = /^m(et|$)/i.test(String(u)) ? 'm' : 'cm');
  Object.assign(W, { terrain, scatter, grass, path, heightAt, slopeAt, tree, forest, rock, rocks, prop, instances, sculpt, floorplan, roof, furniture, particles, fire, label, units });
}
