// kit-core.js: the Workshop's stage. It draws the place a build stands in and everything that happens around it.
//
// A build is a list of named PARTS written by the brain. This file never decides what is built; it gives the parts a stage:
//   light and air     the time of day, the weather, a sky that also lights the build, water, sound
//   the bench         a dark studio with a mirror floor, its lighting moods, a picture to copy lying on it
//   the parts         adding, revealing, removing, pulling apart, and showing them as light (the hologram)
//   the camera        the opening shot, "show me the back", the views used for a finished picture
//   labels            names beside the pieces, joined to them by a line
//   hands             a glass hand in the scene that can touch, lift, turn and set down a piece
//   the budget        how sharp the picture may be on this graphics chip
//
// Each of those is one function below (skyRoom, bench, partShelf ...). They share one object, S, the stage's state: a function reads
// what it needs from S and hangs on it what the others may use. createWorld() at the end puts them together and returns W, which is
// what a part's code sees. kit-mat.js (materials) and kit-make.js (makers) are joined on after this file, in one module.
import * as THREE from 'three';
import * as BGU from 'three/addons/utils/BufferGeometryUtils.js';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';
import { RoundedBoxGeometry } from 'three/addons/geometries/RoundedBoxGeometry.js';
import { STLExporter } from 'three/addons/exporters/STLExporter.js';
import { Reflector } from 'three/addons/objects/Reflector.js';
import { EffectComposer } from 'three/addons/postprocessing/EffectComposer.js';
import { Pass, FullScreenQuad } from 'three/addons/postprocessing/Pass.js';
import { RenderPass } from 'three/addons/postprocessing/RenderPass.js';
import { ShaderPass } from 'three/addons/postprocessing/ShaderPass.js';
import { OutputPass } from 'three/addons/postprocessing/OutputPass.js';
import { UnrealBloomPass } from 'three/addons/postprocessing/UnrealBloomPass.js';
import { GTAOPass } from 'three/addons/postprocessing/GTAOPass.js';
import { BokehPass } from 'three/addons/postprocessing/BokehPass.js';

/* ================================================== numbers ================================================== */
const clamp = (v, lo, hi) => (v < lo ? lo : v > hi ? hi : v);
const lerp = (from, to, k) => from + (to - from) * k;
const smooth = (k) => k * k * (3 - 2 * k);
const sstep = (from, to, v) => smooth(clamp((v - from) / (to - from), 0, 1));
const settleOut = (k) => 1 - (1 - k) ** 3;                          // quick at first, then coming to rest
const toward = (dt, speed) => 1 - Math.exp(-dt * speed);            // how far to go this frame, whatever the frame rate
const nearestTurn = (a) => Math.atan2(Math.sin(a), Math.cos(a));    // the same angle, the short way round
const RAD = Math.PI / 180;
const vec = (x = 0, y = 0, z = 0) => new THREE.Vector3(x, y, z);
const usable = (box) => !box.isEmpty() && isFinite(box.min.x) && isFinite(box.min.y);

// A repeatable stream of random numbers (the well-known "mulberry32" recipe). A saved build must grow the same trees every time.
function mulberry(seed) {
  let state = (seed >>> 0) || 1;
  return () => {
    state = (state + 0x6D2B79F5) | 0;
    let x = Math.imul(state ^ (state >>> 15), 1 | state);
    x = (x + Math.imul(x ^ (x >>> 7), 61 | x)) ^ x;
    return ((x ^ (x >>> 14)) >>> 0) / 2 ** 32;
  };
}

// Smooth noise for land and surfaces: two-dimensional simplex noise, and the usual ways of stacking it.
function makeNoise(seed) {
  const random = mulberry(seed), deck = Uint8Array.from({ length: 256 }, (_, i) => i);
  for (let i = 255; i > 0; i--) { const j = Math.floor(random() * (i + 1)); [deck[i], deck[j]] = [deck[j], deck[i]]; }
  const SKEW = (Math.sqrt(3) - 1) / 2, BACK = (3 - Math.sqrt(3)) / 6;
  const SLOPE_X = [1, -1, 1, -1, 1, -1, 0, 0], SLOPE_Y = [1, 1, -1, -1, 0, 0, 1, -1];
  const corner = (cx, cy, dx, dy) => {
    const reach = .5 - dx * dx - dy * dy; if (reach <= 0) return 0;
    const g = deck[(cx + deck[cy & 255]) & 255] & 7; return reach ** 4 * (SLOPE_X[g] * dx + SLOPE_Y[g] * dy);
  };
  const n2 = (x, y) => {
    const lean = (x + y) * SKEW, cx = Math.floor(x + lean), cy = Math.floor(y + lean), un = (cx + cy) * BACK;
    const dx = x - cx + un, dy = y - cy + un, sx = dx > dy ? 1 : 0, sy = 1 - sx;
    return 70 * (corner(cx, cy, dx, dy) + corner(cx + sx, cy + sy, dx - sx + BACK, dy - sy + BACK) + corner(cx + 1, cy + 1, dx - 1 + 2 * BACK, dy - 1 + 2 * BACK));
  };
  const stack = (layers, finer, weaker, one) => { let size = 1, weight = 1, sum = 0, all = 0;
    for (let i = 0; i < layers; i++) { sum += weight * one(size); all += weight; weight *= weaker; size *= finer; } return sum / all; };
  return {
    n2,
    n3: (x, y, z) => (n2(x + z * .71, y - z * .53) + n2(y + 31.7 + z * .37, z * .9 - x * .29 + 11.3) + n2(z + 57.1 - y * .41, x + 7.9 + z * .13)) / 3,
    fbm: (x, y, layers = 4, finer = 2, weaker = .5) => stack(layers, finer, weaker, (s) => n2(x * s, y * s)),
    ridge: (x, y, layers = 4) => stack(layers, 2.1, .5, (s) => (1 - Math.abs(n2(x * s, y * s))) ** 2),
  };
}

let roundDot = null;
function dotTexture() {                                              // a soft white dot: stars, snow, sparks
  if (!roundDot) {
    const c = document.createElement('canvas'), g = c.getContext('2d'); c.width = c.height = 64;
    const fade = g.createRadialGradient(32, 32, 0, 32, 32, 32);
    for (const [at, a] of [[0, 1], [.35, .55], [1, 0]]) fade.addColorStop(at, `rgba(255,255,255,${a})`);
    g.fillStyle = fade; g.fillRect(0, 0, 64, 64);
    roundDot = new THREE.CanvasTexture(c); roundDot.colorSpace = THREE.SRGBColorSpace;
  }
  return roundDot;
}

/* ================================================== the day ================================================== */
// What the light is like at each hour. In between, the two neighbours are blended.
const DAY = (() => {
  const night = ['#a9bdff', '#31447c', '#0d1019', '#1b294d', '#060b1c', '#3b4868', '#0c1220', 1.45, .30, 1.22, 1, .5, .22, .68];
  // hour | sunlight, light from above, light from below, horizon, top of the sky, lit cloud, cloud shadow | sun, above, exposure, stars, bloom, glow round the sun, sky light
  return [
    [0, ...night],
    [4.7, ...night.map((v, i) => (i === 3 ? '#1c2a4f' : v))],
    [5.9, '#ff9a6b', '#7a78b0', '#1d1722', '#eba482', '#3b4a86', '#ffb69a', '#5a4a6e', 1.4, .26, .98, .2, .4, .95, .8],
    [7.2, '#ffd2a1', '#a9c4ee', '#4d4436', '#f3d5b6', '#5f8fd0', '#fff0dc', '#9a9cb4', 2.9, .24, .92, 0, .22, .8, 1],
    [10, '#fff1dc', '#bcd6ff', '#6a5f4c', '#bdd6f0', '#2f6ac6', '#ffffff', '#a6b3c7', 3.6, .22, .84, 0, .15, .5, 1.1],
    [13, '#fff6e8', '#c2dbff', '#6f6450', '#c0d8f2', '#2a64c2', '#ffffff', '#a6b3c7', 3.8, .22, .83, 0, .15, .45, 1.1],
    [16.4, '#ffe6c2', '#b9d0f5', '#6a5c48', '#ecdcc6', '#4479c8', '#fff3e0', '#a3a9bd', 3.5, .22, .9, 0, .17, .6, 1.05],
    [17.9, '#ffb26b', '#d6ab9f', '#4a3a38', '#f7b98a', '#5a6fb5', '#ffc79a', '#75607c', 3, .26, 1, 0, .28, 1, .95],
    [18.9, '#ff7b4a', '#8a6c9c', '#1e1722', '#ea8b6b', '#33407e', '#e88f7a', '#3d3554', 1.6, .28, 1.06, .25, .4, 1, .75],
    [20.1, '#a9bdff', '#33467e', '#0d1019', '#202e52', '#080d20', '#3b4868', '#0c1220', 1.45, .30, 1.2, .9, .5, .28, .68],
    [24, ...night],
  ].map((row) => ({ hour: row[0], tints: row.slice(1, 8).map((c) => new THREE.Color(c)), levels: row.slice(8) }));
})();
const TINTS = ['sunlight', 'above', 'below', 'horizon', 'zenith', 'cloudLit', 'cloudShade'], LEVELS = ['sun', 'fill', 'exposure', 'stars', 'bloom', 'glow', 'skylight'];
const blankLight = () => { const l = {}; for (const t of TINTS) l[t] = new THREE.Color(); return l; };
function lightAt(hour, out) {
  hour = ((hour % 24) + 24) % 24;
  let i = DAY.findIndex((d) => d.hour > hour) - 1; if (i < 0) i = DAY.length - 2;
  const a = DAY[i], b = DAY[i + 1], k = smooth(clamp((hour - a.hour) / (b.hour - a.hour), 0, 1));
  TINTS.forEach((t, n) => out[t].copy(a.tints[n]).lerp(b.tints[n], k));
  LEVELS.forEach((l, n) => { out[l] = lerp(a.levels[n], b.levels[n], k); });
  return out;
}
const HOURS = { midnight: 0, 'pre-dawn': 4.8, predawn: 4.8, dawn: 6.1, sunrise: 6.4, morning: 9, day: 12.5, noon: 12.5, midday: 12.5, afternoon: 15.5,
  'golden hour': 17.15, golden: 17.15, sunset: 17.8, dusk: 18.65, twilight: 18.8, evening: 18.9, night: 22, 'late night': 23.5 };
function hourOf(said) {                                              // "dusk", 17.5, "5:30 pm"; undefined when it is none of those
  if (typeof said === 'number') return isNaN(said) ? undefined : said;
  const word = String(said || '').toLowerCase().trim(); if (word in HOURS) return HOURS[word];
  const m = word.match(/(\d{1,2})(?::(\d\d))?\s*(am|pm)?/); if (!m) return undefined;
  const h = (+m[1] % 24) + (m[2] ? m[2] / 60 : 0);
  return m[3] === 'pm' && h < 12 ? h + 12 : m[3] === 'am' && h >= 12 ? h - 12 : h;
}

const sort = (cover, dark, fog, rain, snow, wind, bolt) => ({ cover, dark, fog, rain, snow, wind, bolt });
const SKIES = {                 // cloud, how much light is left, mist, rain, snow, wind, lightning
  clear: sort(.3, 1, 1, 0, 0, .35, 0), cloudy: sort(.68, .8, 1.35, 0, 0, .6, 0), rain: sort(.92, .62, 1.7, .75, 0, .9, 0),
  storm: sort(1, .46, 1.95, 1, 0, 1.8, 1), snow: sort(.88, .8, 2.1, 0, 1, .5, 0), fog: sort(.75, .8, 5.5, 0, 0, .2, 0) };
const SKY_WORDS = [['storm', /thunder|lightning|storm/], ['rain', /rain|drizzle|shower/], ['snow', /snow|blizzard/], ['fog', /fog|mist|haze/], ['cloudy', /cloud|overcast|gr[ea]y/]];
const skyNamed = (said) => { const s = String(said || '').toLowerCase().trim(); return SKIES[s] ? s : (SKY_WORDS.find(([, words]) => words.test(s)) || ['clear'])[0]; };

/* ================================================== the sky, in the graphics chip's language ================================================== */
// One sky, used three times: the dome you see, the light it throws on the build, and its reflection in the water.
const SKY_GLSL = `
uniform vec3 uTop, uEdge, uUnder, uSun, uSunTint, uMoon, uLit, uShade;
uniform float uCover, uGlow, uDisc, uFlash, uSkyT, uStars, uMoonUp;
float speck(vec2 p){ vec3 q=fract(vec3(p.x,p.y,p.x)*.1031); q+=dot(q,q.yzx+33.33); return fract((q.x+q.y)*q.z); }
float cloudy(vec2 p){ vec2 c=floor(p), f=smoothstep(0.,1.,fract(p)); vec2 o=vec2(1.,0.);
  float low=mix(speck(c),speck(c+o.xy),f.x), high=mix(speck(c+o.yx),speck(c+o.xx),f.x); return mix(low,high,f.y); }
float billow(vec2 p, int layers){ float sum=0., weight=.5;
  for(int i=0;i<5;i++){ if(i>=layers) break; sum+=weight*cloudy(p); weight*=.5; p=p*2.03+vec2(17.3,-9.1); } return sum; }
vec3 openSky(vec3 d){
  float up=d.y, side=.5+.5*dot(normalize(d.xz+1e-5),normalize(uSun.xz+1e-5));       // side: 1 toward the sun, 0 with your back to it
  float warm=clamp(uGlow*1.1-.35,0.,.8)*(1.-smoothstep(0.,1.,side));                 // a low sun colours only its own half of the horizon
  vec3 edge=mix(uEdge,mix(uEdge,uTop,.55)*.9,warm);
  vec3 c=up>0. ? mix(edge,uTop,pow(up,.45)) : mix(edge,uUnder,pow(min(-4.*up,1.),.6));
  float at=max(dot(d,uSun),0.), low=1.-clamp(up*2.6,0.,1.);
  float halo=.2*pow(at,6.)*(.35+.65*low)+.5*pow(at,48.)+.07*pow(at,2.5)*low;
  return c+uSunTint*halo*uGlow*(1.-.8*uCover); }
vec4 cloudsAt(vec3 d, bool fine){
  if(d.y<.004) return vec4(0.);
  int layers=fine?5:3; vec2 p=(d.xz/(d.y+.16)*.6+uSkyT*vec2(.0055,.0021))*1.1;
  float here=billow(p,layers), toSun=billow(p+normalize(uSun.xz+1e-4)*.121,layers);
  float shape=here+(fine?(billow(p*3.+7.,3)-.5)*.2:0.);
  float from=mix(.69,.27,uCover), solid=smoothstep(from,from+.19,shape)*smoothstep(0.,.05,d.y);
  float light=mix(clamp(.56+2.7*(shape-toSun),0.,1.),1.,.55*pow(max(dot(d,uSun),0.),7.));   // thinner on the sun's side: that side is lit
  return vec4(mix(mix(uShade,uLit,light),uEdge,.72*exp(-8.*d.y)),solid); }
float starsAt(vec3 d){ vec3 p=d*150., c=floor(p); float h=fract(sin(dot(c,vec3(127.1,311.7,74.7)))*43758.5453);
  return step(.9865,h)*smoothstep(.22,0.,length(p-c-.5))*(.45+.55*fract(h*91.7)); }
vec3 wholeSky(vec3 d, bool fine){
  vec4 cloud=cloudsAt(d,fine); vec3 c=openSky(d); float gap=1.-cloud.a, moon=dot(d,uMoon);
  if(uStars>.01&&d.y>0.) c+=vec3(.86,.9,1.)*1.6*starsAt(d)*uStars*gap*smoothstep(0.,.12,d.y);
  c+=vec3(.92,.95,1.)*(1.9*smoothstep(.99955,.99972,moon)+.35*pow(max(moon,0.),900.))*uMoonUp*gap;
  c=mix(c,cloud.rgb,cloud.a);
  if(fine) c+=uSunTint*uDisc*gap*smoothstep(.99935,.99972,dot(d,uSun));
  return c+vec3(.7,.8,1.)*uFlash; }`;
const FINISH_GLSL = `
      #include <tonemapping_fragment>
      #include <colorspace_fragment>`;
const FLAT_VERT = 'varying vec2 vUv; void main(){ vUv=uv; gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.); }';

// Lamps are treated as broad and soft, never as pin-points: without this a flat metal face that lines up with the light burns to white.
{ const was = 'vec3 specularBRDF = BRDF_GGX( directLight.direction, geometryViewDir, geometryNormal, material );', lib = THREE.ShaderChunk, key = 'lights_physical_pars_fragment';
  if (lib[key].includes(was)) lib[key] = lib[key].replace(was, 'PhysicalMaterial broad = material; broad.roughness = min( 1.0, material.roughness + 0.14 );\n\tvec3 specularBRDF = BRDF_GGX( directLight.direction, geometryViewDir, geometryNormal, broad );');
  else if (!lib[key].includes('broad.roughness')) console.warn('[world] this three.js lays out its lighting differently: highlights are left as they are'); }

// Things of the stage itself are marked, so that framing, holograms, picking and the soft shading leave them alone.
const own = (o, more) => { Object.assign(o.userData, { kit: true }, more); return o; };
const isOwn = (o) => !!(o.userData && o.userData.kit);
const materialsOf = (o) => (Array.isArray(o.material) ? o.material : o.material ? [o.material] : []);
const boxOf = (o) => { o.updateWorldMatrix(true, true); return new THREE.Box3().setFromObject(o); };

/* ================================================== the picture ================================================== */
// Order: the scene (smoothed) > soft shading in corners > glow > depth of field > tone > a light grade.
function picture(S) {
  const { opts, host } = S;
  const renderer = S.renderer = new THREE.WebGLRenderer({ antialias: false, powerPreference: 'high-performance', preserveDrawingBuffer: !!opts.preserve });
  S.sharpest = Math.min(window.devicePixelRatio || 1, 1.5); S.sharp = S.sharpest;
  S.wide = () => host.clientWidth || innerWidth; S.high = () => host.clientHeight || innerHeight;
  renderer.setPixelRatio(S.sharp); renderer.setSize(S.wide(), S.high());
  renderer.outputColorSpace = THREE.SRGBColorSpace; renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.shadowMap.enabled = true; renderer.shadowMap.type = THREE.PCFShadowMap; renderer.localClippingEnabled = true;
  host.appendChild(renderer.domElement);

  const scene = S.scene = new THREE.Scene(), camera = S.camera = new THREE.PerspectiveCamera(40, S.wide() / S.high(), .1, 30000);
  const composer = S.composer = new EffectComposer(renderer, new THREE.WebGLRenderTarget(4, 4, { type: THREE.HalfFloatType }));
  composer.setPixelRatio(S.sharp); composer.setSize(S.wide(), S.high());

  // Only this first step needs smooth edges, so only this one is drawn with four samples a pixel; the rest work on a plain copy, which
  // costs less than half as much. The copy also blanks any broken pixel, which the glow would otherwise smear over the whole picture.
  class DrawScene extends Pass {
    constructor() {
      super(); this.needsSwap = false;
      this.smoothed = new THREE.WebGLRenderTarget(4, 4, { type: THREE.HalfFloatType, samples: 4 });
      this.copy = new FullScreenQuad(new THREE.ShaderMaterial({ depthTest: false, depthWrite: false, uniforms: { tScene: { value: this.smoothed.texture } }, vertexShader: FLAT_VERT,
        fragmentShader: `uniform sampler2D tScene; varying vec2 vUv;
          void main(){ vec3 c=texture2D(tScene,vUv).rgb; bool fine=c.r>=0.&&c.g>=0.&&c.b>=0.; gl_FragColor=vec4(fine?min(c,vec3(48.)):vec3(0.),1.); }` }));
    }
    setSize(w, h) { this.smoothed.setSize(w, h); }
    render(r, _write, read) {
      const auto = r.autoClear; r.autoClear = false;
      r.setRenderTarget(this.smoothed); r.clear(); r.render(scene, camera);
      r.setRenderTarget(this.renderToScreen ? null : read); this.copy.render(r); r.autoClear = auto;
    }
    dispose() { this.smoothed.dispose(); this.copy.material.dispose(); this.copy.dispose(); }
  }
  composer.addPass(new DrawScene());

  // Soft shading where surfaces meet. Worked out at half size: it is blurry by nature, so nobody can tell. Leaves, grass and light are left out of it.
  S.shadeScale = .5; S.shading = S.focus = null;
  if (opts.ao !== false) try {
    const ao = new GTAOPass(scene, camera, S.wide(), S.high()), full = ao.setSize.bind(ao);
    ao.setSize = (w, h) => full(Math.max(2, Math.round(w * S.shadeScale)), Math.max(2, Math.round(h * S.shadeScale)));
    ao.blendIntensity = .95;
    ao._overrideVisibility = function () {
      this.scene.traverse((o) => { if (o.visible && (o.isPoints || o.isLine || o.isSprite || o.userData.noAO)) { o.visible = false; this._visibilityCache.push(o); } }); };
    composer.addPass(ao); S.shading = ao;
  } catch (e) { console.warn('[world] no soft shading on this machine', e); }

  // Glow, for things that really shine. A pale white reflection is bright but colourless: it needs to be far brighter before it glows.
  const bloom = S.bloom = new UnrealBloomPass(new THREE.Vector2(S.wide(), S.high()), .2, .7, .92);
  const gate = S.gate = bloom.highPassUniforms; gate.uPale = { value: .92 }; gate.uMost = { value: 48 };
  bloom.materialHighPassFilter.fragmentShader = `
    uniform sampler2D tDiffuse; uniform vec3 defaultColor; uniform float defaultOpacity, luminosityThreshold, smoothWidth, uPale, uMost; varying vec2 vUv;
    void main(){ vec4 c=texture2D(tDiffuse,vUv); float hi=max(c.r,max(c.g,c.b)), lo=min(c.r,min(c.g,c.b)), colour=hi>1e-4?(hi-lo)/hi:0.;
      float from=mix(max(uPale,luminosityThreshold),luminosityThreshold,smoothstep(.55,.75,colour));
      float shines=smoothstep(from,from*1.35+smoothWidth,dot(c.rgb,vec3(.2126,.7152,.0722)));
      gl_FragColor=mix(vec4(defaultColor,defaultOpacity),vec4(c.rgb*min(1.,uMost/max(hi,1e-4)),c.a),shines); }`;
  bloom.materialHighPassFilter.needsUpdate = true; composer.addPass(bloom);

  if (opts.dof !== false) try { S.focus = new BokehPass(scene, camera, { focus: S.R0 * 2, aperture: 0, maxblur: .0075 }); composer.addPass(S.focus); } catch (_) { S.focus = null; }
  composer.addPass(new OutputPass());
  S.grade = new ShaderPass({ vertexShader: FLAT_VERT,
    uniforms: { tDiffuse: { value: null }, uColour: { value: 1.1 }, uContrast: { value: 1.09 }, uCorners: { value: .24 }, uGrain: { value: .018 }, uSeed: { value: 0 } },
    fragmentShader: `uniform sampler2D tDiffuse; uniform float uColour,uContrast,uCorners,uGrain,uSeed; varying vec2 vUv;
      void main(){ vec4 px=texture2D(tDiffuse,vUv); vec2 off=vUv-.5; vec3 c=mix(vec3(dot(px.rgb,vec3(.2126,.7152,.0722))),px.rgb,uColour);
        c=((c-.5)*uContrast+.5)*(1.-uCorners*smoothstep(.25,.95,dot(off,off)*2.2));
        c+=uGrain*(fract(sin(dot(vUv*vec2(1387.13,947.91)+uSeed,vec2(12.9898,78.233)))*43758.5453)-.5);
        gl_FragColor=vec4(clamp(c,0.,1.),px.a); }` });
  composer.addPass(S.grade);

  // The soft shading and the depth of field follow the size of what is on stage.
  S.fitEffects = () => { const studio = S.stage === 'studio';
    if (S.shading) S.shading.updateGtaoMaterial({ radius: S.R * (studio ? .1 : .03), distanceExponent: 1.4, thickness: 1.2, scale: 1.15, samples: 16, distanceFallOff: 1 });
    if (S.focus) S.focus.uniforms.aperture.value = S.stage === 'space' ? 0 : (studio ? .0014 : .0011) / S.R; };
}

/* ================================================== sound ================================================== */
// Everything heard is made here from noise and plain tones; there are no recordings. A muted stage never makes a sound.
function soundDesk(S) {
  const mute = !!S.opts.mute, asked = new Set(), running = {}; let ctx = null, out = null, hiss = null;
  const open = () => {
    if (mute) return null;
    if (!ctx) try {
      ctx = new (window.AudioContext || window.webkitAudioContext)(); out = ctx.createGain(); out.gain.value = .5; out.connect(ctx.destination);
      hiss = ctx.createBuffer(1, ctx.sampleRate * 2, ctx.sampleRate); const d = hiss.getChannelData(0); for (let i = 0; i < d.length; i++) d[i] = Math.random() * 2 - 1;
    } catch (_) { ctx = null; }
    if (ctx && ctx.state === 'suspended') ctx.resume().catch(() => {});
    return ctx;
  };
  const gain = (c, v = 0) => { const g = c.createGain(); g.gain.value = v; return g; };
  const wave = (c, type, hz) => { const o = c.createOscillator(); o.type = type; o.frequency.value = hz; return o; };
  const sieve = (c, type, hz, q) => { const f = c.createBiquadFilter(); f.type = type; f.frequency.value = hz; if (q !== undefined) f.Q.value = q; return f; };
  const noise = (c, buffer) => { const s = c.createBufferSource(); s.buffer = buffer; s.loop = true; return s; };
  const chain = (...nodes) => { nodes.reduce((a, b) => (a.connect(b), b)); return nodes[nodes.length - 1]; };

  const air = (type, hz, q, loud, drift) => () => {                  // filtered noise; drift makes it come and go
    const c = open(); if (!c) return null; const src = noise(c, hiss), f = sieve(c, type, hz, q), vol = gain(c); chain(src, f, vol, out); src.start();
    if (drift) { const o = wave(c, 'sine', drift); chain(o, gain(c, hz * .35)).connect(f.frequency); o.start(); }
    return { vol, loud };
  };
  const PLACES = {
    wind: air('bandpass', 420, .6, .05, .09), ocean: air('lowpass', 520, .4, .075, .11), rain: air('highpass', 2400, .3, .05), fire: air('bandpass', 1200, 1.2, .03, 7),
    hum: () => { const c = open(); if (!c) return null; const o = wave(c, 'sine', 58), vol = gain(c); chain(o, vol, out); o.start(); return { vol, loud: .05 }; },
    crickets: () => { const c = open(); if (!c) return null; const chirp = wave(c, 'triangle', 4300), beat = wave(c, 'square', 17), shut = gain(c), vol = gain(c);
      chain(chirp, shut, vol, out); chain(beat, gain(c, 1)).connect(shut.gain); chirp.start(); beat.start(); return { vol, loud: .012 }; } };
  S.syncSound = () => {
    if (mute) return; const want = new Set(asked), sky = S.env.weather;
    if (sky === 'rain' || sky === 'storm') want.add('rain'); if (sky === 'storm' || sky === 'snow') want.add('wind');
    for (const name in PLACES) {
      if (want.has(name) && !running[name]) { const made = PLACES[name](); if (made) running[name] = made; }
      const r = running[name]; if (r && ctx) r.vol.gain.setTargetAtTime(want.has(name) ? r.loud : 0, ctx.currentTime, .8); }
  };
  S.ambience = (name, on = true) => { name = String(name || '').toLowerCase(); if (!PLACES[name]) return; asked[on ? 'add' : 'delete'](name); S.syncSound(); };
  const swell = (param, t, up, top, end, least) => { param.setValueAtTime(0, t); param.linearRampToValueAtTime(top, t + up); param.exponentialRampToValueAtTime(least, t + end); };
  S.tone = (hz = 440, secs = .25, loud = .08, type = 'sine') => { const c = open(); if (!c) return;
    try { const o = wave(c, type, hz), g = gain(c), t = c.currentTime; swell(g.gain, t, .015, loud, secs, .0008); chain(o, g, out); o.start(t); o.stop(t + secs + .05); } catch (_) {} };
  S.thunder = (far) => { const c = open(); if (!c) return;             // farther away: later, and quieter
    setTimeout(() => { try { const s = noise(c, hiss), g = gain(c), t = c.currentTime; swell(g.gain, t, .05, .5 * (1.1 - far), 2.6, .001); chain(s, sieve(c, 'lowpass', 180), g, out); s.start(t); s.stop(t + 2.8); } catch (_) {} }, 250 + far * 1600); };
  S.renderer.domElement.addEventListener('pointerdown', () => { open(); S.syncSound(); });      // browsers allow sound only after a click

  /* ---- a machine that can be heard: fans, whose voice follows how fast the build is running ---- */
  const fan = S.fan = { kind: '', on: true, voice: null, meter: null };
  const fanParts = (c, to, buffer) => { const src = noise(c, buffer), rush = sieve(c, 'bandpass', 320, .7), top = sieve(c, 'highpass', 2600), motor = wave(c, 'triangle', 55), v = { rush, motor, gRush: gain(c), gTop: gain(c), gMotor: gain(c) };
    chain(src, rush, v.gRush, to); chain(src, top, v.gTop, to); chain(motor, v.gMotor, to); src.start(); motor.start(); return v; };
  const fanAt = (s) => [['rush', 'frequency', 320 + 900 * s, .12], ['gRush', 'gain', .05 + .26 * s ** 1.3, .18], ['gTop', 'gain', .06 * s * s, .18], ['motor', 'frequency', 55 + 85 * s, .12], ['gMotor', 'gain', .02 + .035 * s, .18]];
  S.tickFan = () => {
    if (!fan.kind) return; const live = fan.on && S.power.spool > .012;
    if (!fan.voice) { if (!live || !open() || !hiss) return; fan.voice = fanParts(ctx, out, hiss); try { fan.meter = ctx.createAnalyser(); fan.meter.fftSize = 1024; out.connect(fan.meter); } catch (_) {} }
    if (live && ctx.state === 'suspended' && S.frames % 120 === 0) ctx.resume().catch(() => {});
    for (const [part, knob, v, slow] of fanAt(S.power.spool)) fan.voice[part][knob].setTargetAtTime(knob === 'gain' && !live ? 0 : v, ctx.currentTime, slow); };
  S.fanState = () => ({ kind: fan.kind, on: fan.on, live: !!fan.voice, run: !!(fan.voice && ctx && ctx.state === 'running'), lvl: (() => { if (!fan.meter) return 0;
    const d = new Float32Array(1024); fan.meter.getFloatTimeDomainData(d); return +Math.sqrt(d.reduce((a, v) => a + v * v, 0) / d.length).toFixed(5); })() });
  // For the tests: the same voice worked out silently at one speed, and measured (loudness, highest peak, pitch).
  S.fanProbe = async (s) => {
    if (!fan.kind || typeof OfflineAudioContext === 'undefined') return null; s = clamp(+s || 0, 0, 1);
    const rate = 22050, c = new OfflineAudioContext(1, rate * 1.5, rate), buf = c.createBuffer(1, rate * 2, rate), d = buf.getChannelData(0), random = mulberry(1337); for (let i = 0; i < d.length; i++) d[i] = random() * 2 - 1;
    const master = gain(c, .5); master.connect(c.destination); const v = fanParts(c, master, buf); for (const [part, knob, to] of fanAt(s)) v[part][knob].value = to;
    const heard = (await c.startRendering()).getChannelData(0).subarray(rate >> 2); let sum = 0, peak = 0, flips = 0;
    heard.forEach((x, i) => { sum += x * x; peak = Math.max(peak, Math.abs(x)); if (i && (x >= 0) !== (heard[i - 1] >= 0)) flips++; });
    return { speed: s, rms: +Math.sqrt(sum / heard.length).toFixed(5), peak: +peak.toFixed(4), bright: Math.round(flips / 2 / (heard.length / rate)) };
  };
  S.closeSound = () => { try { if (ctx) ctx.close(); } catch (_) {} };
}

/* ================================================== light and weather ================================================== */
function skyRoom(S) {
  const { scene, renderer, camera } = S, R0 = S.R0;
  const fill = S.fill = new THREE.HemisphereLight('#bcd6ff', '#6a5f4c', .25), sun = S.sun = new THREE.DirectionalLight('#fff1dc', 3);
  sun.castShadow = true; sun.shadow.mapSize.set(4096, 4096); sun.shadow.bias = -.0002; sun.shadow.normalBias = .35; sun.shadow.radius = 2.5;
  scene.add(fill, sun, sun.target); scene.fog = new THREE.FogExp2('#cfe0f2', .1 / R0);
  S.fitShadow = () => { const c = sun.shadow.camera, half = clamp(S.shotR * 2.3, S.R * .2, S.R * 1.45); Object.assign(c, { left: -half, right: half, top: half, bottom: -half, near: S.R * .1, far: S.R * 8 }); c.updateProjectionMatrix(); sun.shadow.normalBias = half * .0016; };

  const tint = (c) => ({ value: new THREE.Color(c) }), num = (v) => ({ value: v });
  const U = S.skyU = { uTop: tint('#3170cc'), uEdge: tint('#d3e5f7'), uUnder: tint('#8fa3b8'), uSun: { value: vec(0, 1, 0) }, uSunTint: tint('#fff6e8'), uMoon: { value: vec(0, -1, 0) }, uLit: tint('#ffffff'), uShade: tint('#a6b3c7'),
    uCover: num(.2), uGlow: num(.5), uDisc: num(8), uFlash: num(0), uSkyT: num(0), uStars: num(0), uMoonUp: num(0) };
  const paint = (fine) => new THREE.ShaderMaterial({ side: THREE.BackSide, depthWrite: false, fog: false, uniforms: U,
    vertexShader: 'varying vec3 vDir; void main(){ vDir=position; gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.); }',
    fragmentShader: `${SKY_GLSL}\nvarying vec3 vDir; void main(){ gl_FragColor=vec4(wholeSky(normalize(vDir),${fine}),1.);${FINISH_GLSL} }` });
  const dome = S.dome = own(new THREE.Mesh(new THREE.SphereGeometry(9500, 48, 24), paint(true))); dome.renderOrder = -10; dome.frustumCulled = false; scene.add(dome);

  // the sky as a light: baked now and then into a small map that every surface is lit by and reflects
  S.bakery = new THREE.PMREMGenerator(renderer); const small = new THREE.Scene(); small.add(new THREE.Mesh(new THREE.SphereGeometry(10, 32, 16), paint(false)));
  let baked = null, bakedFor = '', bakedAt = -1e9;
  S.lightFrom = (target) => { scene.environment = target.texture; if (baked) baked.dispose(); baked = target; };
  S.rebake = () => { bakedFor = ''; bakedAt = -1e9; };
  const bakeSky = () => {
    const now = performance.now(), key = [S.env.hour, S.wx.cover, S.wx.dark].map((v) => v.toFixed(1)).join(); if (key === bakedFor || now - bakedAt < 420) return;
    bakedFor = key; bakedAt = now; const flash = U.uFlash.value; U.uFlash.value = 0; S.lightFrom(S.bakery.fromScene(small, 0, .1, 50)); U.uFlash.value = flash; };

  { const n = 3200, at = new Float32Array(n * 3), random = mulberry(7), p = vec();         // out in space the stars are points, sharper than a painted dome
    for (let i = 0; i < n; i++) { const y = random() * 2 - 1, turn = random() * Math.PI * 2, ring = Math.sqrt(1 - y * y); p.set(ring * Math.cos(turn), y, ring * Math.sin(turn)).multiplyScalar(8000).toArray(at, i * 3); }
    const stars = S.stars = own(new THREE.Points(new THREE.BufferGeometry().setAttribute('position', new THREE.BufferAttribute(at, 3)),
      new THREE.PointsMaterial({ map: dotTexture(), color: '#dfe8ff', size: 2.6, sizeAttenuation: false, transparent: true, opacity: 0, depthWrite: false, fog: false, blending: THREE.AdditiveBlending })));
    stars.renderOrder = -4; stars.visible = false; scene.add(stars); }

  /* ---- the clock and the weather ---- */
  const env = S.env = { hour: 16.6, night: 0, weather: 'clear', wind: .35, cover: .3, rain: 0, snow: 0, flash: 0, voice: 0, voiceIn: 0, sunDir: vec(0, 1, 0), stage: 'world', power: 0, spool: 0, flow: 0 };
  const wx = S.wx = { ...SKIES.clear }; let wxTo = { ...SKIES.clear }, clock = null, mistSet = false;
  S.windU = { uWT: num(0), uWind: num(.35) };                        // what trees and grass sway by
  S.setTime = (said, secs = 4.5) => {                                // the day always runs forward to the hour asked for; an empty stage goes there at once
    const h = hourOf(said); if (h === undefined) return env.hour; const ahead = (((h - env.hour) % 24) + 24) % 24;
    if (!S.built || secs <= 0 || ahead < .01) { clock = null; env.hour = h; } else clock = { from: env.hour, ahead, k: 0, secs: Math.max(.01, secs) };
    return h; };
  S.setWeather = (said) => { env.weather = skyNamed(said); wxTo = { ...SKIES[env.weather] }; if (!S.built) Object.assign(wx, wxTo); S.readyWeather(); S.syncSound(); return env.weather; };
  S.calm = () => { wxTo = { ...SKIES.clear, cover: 0 }; if (rain) rain.visible = false; if (snow) snow.visible = false; };
  S.setMist = (color, density) => { mistSet = density !== undefined; if (color) scene.fog.color.set(color); if (mistSet) scene.fog.density = density; };
  S.keepMist = () => { mistSet = true; };

  let rain = null, snow = null;
  const drops = (n, seed, slow, more) => { const random = mulberry(seed); return Array.from({ length: n }, () => ({ x: random() * 2 - 1, y: random(), z: random() * 2 - 1, fall: slow + random() * .5, ...(more && more(random)) })); };
  const falling = (thing, list, floats) => { thing.geometry.setAttribute('position', new THREE.BufferAttribute(new Float32Array(list.length * floats), 3)); thing.userData.list = list; thing.frustumCulled = thing.visible = false; scene.add(own(thing)); return thing; };
  S.readyWeather = () => { if (S.stage !== 'world') return;
    rain = rain || falling(new THREE.LineSegments(new THREE.BufferGeometry(), new THREE.LineBasicMaterial({ color: '#b9c9dd', transparent: true, opacity: 0, fog: false, depthWrite: false })), drops(5200, 5, .8), 6);
    snow = snow || falling(new THREE.Points(new THREE.BufferGeometry(), new THREE.PointsMaterial({ map: dotTexture(), color: '#ffffff', size: S.R * .012, transparent: true, opacity: 0, depthWrite: false, fog: false })), drops(3400, 9, .5, (r) => ({ sway: r() * 6.28 })), 3); };
  const fallOf = (thing, amount, each) => { if (!thing) return; thing.visible = amount > .02; if (!thing.visible) return;       // it falls around the camera, wherever that is
    const pos = thing.geometry.attributes.position; thing.userData.list.forEach((d, i) => each(d, i, pos.array)); pos.needsUpdate = true; };
  let bolt = null, boltLeft = 0, nextBolt = 4;
  const dropBolt = () => { if (bolt) { scene.remove(bolt); bolt.geometry.dispose(); bolt = null; } };
  const lightning = () => { const R = S.R, turn = Math.random() * 6.28, away = R * (.9 + Math.random() * 1.6), at = vec(Math.cos(turn) * away, R * 1.05, Math.sin(turn) * away), way = [], jag = () => (Math.random() - .5) * R * .09;
    for (let i = 0; i < 14; i++) { way.push(at.clone()); at.add(vec(jag(), -R * 1.05 / 14, jag())); } way.push(at.setY(0));
    dropBolt(); bolt = own(new THREE.Mesh(new THREE.TubeGeometry(new THREE.CatmullRomCurve3(way), 28, R * .006, 5, false), new THREE.MeshBasicMaterial({ color: new THREE.Color('#eaf2ff').multiplyScalar(6), transparent: true, fog: false })));
    scene.add(bolt); boltLeft = .22; env.flash = 1; setTimeout(() => { env.flash = Math.max(env.flash, .75); }, 90); S.thunder(clamp(away / (R * 3), .15, 1)); };
  S.tickWeather = (T, dt) => {
    const R = S.R, cx = camera.position.x, cz = camera.position.z; for (const k in wx) wx[k] = lerp(wx[k], wxTo[k], toward(dt, .9));
    for (const k of ['wind', 'cover', 'rain', 'snow']) env[k] = wx[k]; S.windU.uWind.value = wx.wind;
    const heavy = clamp(wx.rain, 0, 1), shown = Math.floor(5200 * heavy), long = R * .035, lean = wx.wind * R * .018;
    fallOf(rain, wx.rain, (d, i, a) => { d.y -= dt * d.fall * 1.5; if (d.y < 0) d.y += 1; const x = cx + d.x * R * 1.6, y = i < shown ? d.y * R * 1.5 : -1e5, z = cz + d.z * R * 1.6; a.set([x, y, z, x + lean, y + long, z], i * 6); });
    if (rain) rain.material.opacity = .34 * clamp(wx.rain * 1.4, 0, 1) * lerp(1, .55, env.night);
    fallOf(snow, wx.snow, (d, i, a) => { d.y -= dt * d.fall * .14; if (d.y < 0) d.y += 1; a.set([cx + d.x * R * 1.5 + Math.sin(T * .6 + d.sway) * R * .02, d.y * R * 1.2, cz + d.z * R * 1.5 + Math.cos(T * .5 + d.sway) * R * .02], i * 3); });
    if (snow) snow.material.opacity = .9 * clamp(wx.snow, 0, 1);
    env.flash = Math.max(0, env.flash - dt * 5.5);
    if (wx.bolt > .5 && (nextBolt -= dt) <= 0) { lightning(); nextBolt = 3.2 + Math.random() * 6; }
    if (bolt) { boltLeft -= dt; bolt.material.opacity = clamp(boltLeft * 9, 0, 1); if (boltLeft <= 0) dropBolt(); }
  };

  /* ---- every frame: put the light where the hour and the weather say ---- */
  const now = blankLight(), grey = new THREE.Color(), haze = new THREE.Color(), blue = new THREE.Color('#cdd9ff');
  const pointAt = (v, height, turn) => v.set(Math.cos(height) * Math.sin(turn), Math.sin(height), Math.cos(height) * Math.cos(turn));
  S.tickLight = (dt) => {
    if (clock) { clock.k = Math.min(1, clock.k + dt / clock.secs); env.hour = (clock.from + clock.ahead * smooth(clock.k)) % 24; if (clock.k >= 1) clock = null; }
    lightAt(env.hour, now); const world = S.stage === 'world', flash = env.flash;
    const height = Math.sin((env.hour - 6) / 12 * Math.PI) * 1.12, turn = (env.hour - 12) / 12 * Math.PI * .9 + .7, day = height >= -.035;
    env.night = world ? clamp((-height - .01) / .24, 0, 1) : S.stage === 'studio' ? S.mood.night : 1;
    env.voice = lerp(env.voice, clamp(env.voiceIn, 0, 1), toward(dt, 16));
    if (day) pointAt(env.sunDir, Math.max(height, .03), turn); else pointAt(env.sunDir, Math.max(-height * .8, .42), turn + Math.PI * .86);      // by night the moon takes over, on the other side
    const left = lerp(wx.dark, Math.max(wx.dark, .92), env.night), dull = clamp((wx.cover - .45) * 1.9, 0, 1), low = clamp(Math.abs(height) / .1, .22, 1);      // a storm by night is moody, not black
    if (world) {
      dome.position.copy(camera.position); sun.target.position.copy(S.controls.target); sun.position.copy(env.sunDir).multiplyScalar(S.R * 3).add(S.controls.target);
      sun.color.copy(now.sunlight); sun.intensity = now.sun * low * lerp(1, left * .4, dull) + flash * 5;
      fill.color.copy(now.above); fill.groundColor.copy(now.below); fill.intensity = now.fill * lerp(1, left + .1, dull) + flash * 2.4;
      grey.set(env.night > .5 ? '#18203a' : '#8f9aa8').lerp(now.horizon, .3);
      haze.copy(now.horizon).lerp(grey, dull * .9).multiplyScalar(lerp(1, lerp(left + .1, 1, env.night), dull)); if (flash > 0) haze.lerp(blue, flash * .5);
      scene.fog.color.copy(haze); if (!mistSet) scene.fog.density = .1 / S.R * lerp(wx.fog, Math.min(wx.fog, 1.5), env.night);
      U.uTop.value.copy(now.zenith).lerp(grey, dull * .75); U.uEdge.value.copy(haze); U.uUnder.value.copy(haze).multiplyScalar(.82);
      pointAt(U.uSun.value, Math.max(height, -.05), turn); if (day) U.uMoon.value.set(0, -1, 0); else U.uMoon.value.copy(env.sunDir);
      U.uMoonUp.value = day ? 0 : clamp(env.night * 1.4, 0, 1); U.uSunTint.value.copy(now.sunlight); U.uGlow.value = now.glow * low; U.uDisc.value = day ? 9 * low : 0;
      U.uCover.value = clamp(wx.cover, 0, 1); U.uFlash.value = flash * .35; U.uStars.value = now.stars;
      U.uLit.value.copy(now.cloudLit).multiplyScalar(lerp(1, left * .62, dull)); U.uShade.value.copy(now.cloudShade).multiplyScalar(lerp(1, left * .55, dull));
      renderer.toneMappingExposure = now.exposure * lerp(1, .92, dull) + flash * .5; S.bloom.strength = now.bloom + flash * .5;
      scene.environmentIntensity = now.skylight * lerp(1, left * .75, dull) * lerp(1, 1.5, flash); bakeSky();
    }
    for (const m of S.nightMats) m.mat.emissiveIntensity = m.base * lerp(m.day, 1, env.night);
    for (const l of S.lamps) l.light.intensity = l.base * lerp(l.day, 1, env.night);
    if (S.water) { const u = S.water.material.uniforms; u.uRay.value.copy(env.sunDir); u.uRayTint.value.copy(sun.color).multiplyScalar(Math.min(sun.intensity, 3.6) / 3.6); u.uThick.value = scene.fog.density;
      u.uChop.value = .6 + wx.wind * .5; u.uBright.value = lerp(1, .22, env.night) * lerp(1, left, dull); u.uDaylight.value = clamp(now.sun / 3.4, 0, 1) * (1 - env.night); }
  };
}

/* ================================================== water ================================================== */
function seaside(S) {
  let bed = null; S.water = null;                                    // bed: the land's height as a small picture, so the water knows where it is shallow
  const lay = (u) => { if (!bed) return; u.uBed.value = bed.tex; u.uBedSize.value = bed.size; u.uBedAt.value.set(bed.cx, bed.cz); u.uHasBed.value = 1; };
  S.bakeTerrain = (heightAt, size, cx = 0, cz = 0) => {
    const N = 256, half = new Uint16Array(N * N), at = (i) => (i / (N - 1) - .5) * size;
    for (let j = 0, n = 0; j < N; j++) for (let i = 0; i < N; i++, n++) half[n] = THREE.DataUtils.toHalfFloat(clamp(heightAt(cx + at(i), cz + at(j)), -6e4, 6e4));
    const tex = new THREE.DataTexture(half, N, N, THREE.RedFormat, THREE.HalfFloatType); tex.magFilter = tex.minFilter = THREE.LinearFilter; tex.needsUpdate = true;
    if (bed) bed.tex.dispose(); bed = { tex, size, cx, cz }; if (S.water) lay(S.water.material.uniforms); };
  const surface = () => new THREE.CircleGeometry(S.R * 60, 96);
  S.fitWater = () => { if (!S.water) return; S.water.geometry.dispose(); S.water.geometry = surface(); const u = S.water.material.uniforms; u.uFine.value = 20 / S.R; u.uFoam.value = S.R * .0035; u.uMurk.value = 14 / S.R; };
  S.makeWater = (o = {}) => {
    if (S.water) { S.scene.remove(S.water); S.water.geometry.dispose(); S.water.material.dispose(); }
    const R = S.R, level = o.level || 0, num = (v) => ({ value: v }), or = (v, usual) => (v === undefined ? usual : v);
    const uniforms = { ...S.skyU, uSeaT: num(0), uChop: num(1), uShallow: num(new THREE.Color(o.color || '#2aa7b8')), uDeep: num(new THREE.Color(o.deep || '#0b3a5c')), uRay: num(vec(0, 1, 0)), uRayTint: num(new THREE.Color('#fff')), uThick: num(.002), uBright: num(1), uDaylight: num(1),
      uLevel: num(level), uFine: num(20 / R), uMurk: num(or(o.clarity, 14 / R)), uTall: num(or(o.waves, 1)), uFoam: num(R * .0035), uBed: num(null), uBedSize: num(1), uBedAt: num(new THREE.Vector2()), uHasBed: num(0) };
    lay(uniforms);
    const mat = new THREE.ShaderMaterial({ transparent: true, fog: false, uniforms, vertexShader: 'varying vec3 vAt; void main(){ vec4 w=modelMatrix*vec4(position,1.); vAt=w.xyz; gl_Position=projectionMatrix*viewMatrix*w; }',
      fragmentShader: `${SKY_GLSL}
        uniform vec3 uShallow,uDeep,uRay,uRayTint; uniform float uThick,uBright,uSeaT,uChop,uLevel,uFine,uMurk,uTall,uFoam,uDaylight,uBedSize,uHasBed; uniform vec2 uBedAt; uniform sampler2D uBed; varying vec3 vAt;
        float swell(vec2 p,float size,vec2 run){ return cloudy(p*size+run*uSeaT)-.5; }
        float waves(vec2 p,float close){ float big=swell(p,.3,vec2(.2,.12))+.62*swell(p,.85,vec2(-.33,.26));
          float little=.36*swell(p,2.4,vec2(.6,-.45))+.17*swell(p,6.1,vec2(-.9,.7))+.07*swell(p,14.,vec2(1.3,1.1)); return (big+little*close)*uChop*uTall; }
        float depthHere(){ if(uHasBed<.5) return 1e4; vec2 at=(vAt.xz-uBedAt)/uBedSize; float rim=max(abs(at.x),abs(at.y)); if(rim>=.5) return 1e4;
          float d=uLevel-texture2D(uBed,at+.5).r, open=smoothstep(.34,.5,rim); return d>0.?d+open*open*40./uMurk:d; }      // toward the edge of the mapped land it deepens into open sea
        void main(){
          vec3 toEye=cameraPosition-vAt; float far=length(toEye); toEye/=far; vec2 p=vAt.xz*uFine; float close=1./(1.+far*uFine*.045);
          const float STEP=.12; float h=waves(p,close); vec3 n=normalize(vec3((h-waves(p+vec2(STEP,0.),close))*.34/STEP,1.,(h-waves(p+vec2(0.,STEP),close))*.34/STEP));
          float depth=depthHere(), clear=exp(-max(depth,0.)*uMurk);
          vec3 body=mix(uDeep,mix(uShallow,uShallow*uRayTint*1.15,.5),min(clear*.9,1.))*uBright*mix(.42,1.,uDaylight);
          body+=uShallow*pow(max(.5-.5*dot(toEye,uRay),0.),4.)*max(h,0.)*.18*uBright;                      // light shining through the crests
          float mirror=.02+.98*pow(1.-max(dot(n,toEye),0.),5.); vec3 r=reflect(-toEye,n); r.y=abs(r.y);
          vec3 c=mix(body,wholeSky(normalize(r),false),clamp(mirror,0.,1.));
          float glint=max(dot(n,normalize(uRay+toEye)),0.); c+=uRayTint*(5.*pow(glint,520.)*close+.22*pow(glint,60.))*(1.-.8*uCover);
          float reach=uFoam*(1.+.5*sin(uSeaT*.8+p.x*.55+p.y*.4)), shore=1.-smoothstep(0.,reach,depth);
          float lace=.6*cloudy(p*7.+uSeaT*vec2(.35,.1))+.4*cloudy(p*19.-vec2(uSeaT*.2,0.)), foam=clamp(shore*smoothstep(.42,.7,lace+.42*shore)*step(-.4*reach,depth),0.,1.);
          c=mix(c,(vec3(.93,.96,.98)*mix(.5,1.,uDaylight)+uRayTint*.1)*uBright,.85*foam);
          float mist=uThick*far; c=mix(c,.96*openSky(normalize(vec3(-toEye.x,.012,-toEye.z))),clamp(1.-exp(-mist*mist),0.,.9));
          gl_FragColor=vec4(c,clamp(smoothstep(-.2*reach,1.6*reach,depth)+.6*mirror+foam,0.,1.));${FINISH_GLSL} }` });
    const water = S.water = own(new THREE.Mesh(surface(), mat), { noShadow: true }); water.rotation.x = -Math.PI / 2; water.position.y = level; water.renderOrder = 2; S.scene.add(water); return water;
  };
}

/* ================================================== the parts ================================================== */
// Everything a part adds, repeats or lights belongs to it by name, so that taking the part away takes all of it.
function partShelf(S) {
  const { scene } = S, parts = S.parts = new Map(); S.pieces = []; S.nightMats = []; S.lamps = []; S.autoTick = [];
  S.built = false;                                                   // true from the first thing a part adds
  const sweep = (list, gone, each) => { for (let i = list.length - 1; i >= 0; i--) if (gone(list[i])) { if (each) each(list[i]); list.splice(i, 1); } };
  const part = S.partOf = (name) => {
    if (!parts.has(name)) { const group = new THREE.Group(); group.name = name; scene.add(group); parts.set(name, { name, group, ticks: [], after: [] }); }
    return parts.get(name); };
  S.eachPart = (fn) => { for (const p of parts.values()) fn(p.group, p); };
  S.removePart = (name) => {
    const p = parts.get(name); if (!p) return false; scene.remove(p.group); S.solid(p.group);
    p.group.traverse((o) => { if (o.geometry && !o.geometry.userData.shared) o.geometry.dispose();
      for (const m of materialsOf(o)) { sweep(S.nightMats, (n) => n.mat === m); if (!m.userData.shared) m.dispose(); } });
    sweep(S.lamps, (l) => l.part === name); sweep(S.pieces, (x) => x.part === name); sweep(S.labels, (l) => l.part === name, S.dropLabel);
    sweep(S.autoTick, (o) => { while (o && o !== scene) o = o.parent; return !o; });
    for (const fn of p.after) try { fn(); } catch (_) {}
    parts.delete(name); return true; };

  /* ---- reveals: how a new object arrives. Each is a small animation that runs from 0 to 1. ---- */
  const arriving = [], arrive = (obj, secs, step, done) => { arriving.push({ obj, secs, k: 0, step, done }); step(0); };
  S.isArriving = (obj) => arriving.some((a) => a.obj === obj && a.moves);
  S.tickArrivals = (dt) => { for (let i = arriving.length - 1; i >= 0; i--) { const a = arriving[i]; a.k = Math.min(1, a.k + dt / a.secs); if (a.k < 1) a.step(a.k); else { a.done(); arriving.splice(i, 1); } } };
  const reveals = {
    rise(obj, secs = 1.3) { const full = obj.scale.clone(); arrive(obj, secs, (k) => { obj.scale.y = full.y * Math.max(.001, settleOut(k)); }, () => obj.scale.copy(full)); },      // walls grow out of the floor
    pop(obj, secs = .7) { const full = obj.scale.clone(); arrive(obj, secs, (k) => { const j = k - 1; obj.scale.copy(full).multiplyScalar(Math.max(.001, 1 + 2.2 * j ** 3 + 1.2 * j * j)); }, () => obj.scale.copy(full)); arriving[arriving.length - 1].moves = true; },
    fly(obj, secs = 1, way) {                                       // a component comes in from where it would stand pulled apart, and seats itself
      const seat = obj.position.clone(), from = seat.clone().addScaledVector(way, 1.15), full = obj.scale.clone();
      arrive(obj, secs, (k) => { obj.position.lerpVectors(from, seat, settleOut(k)); obj.scale.copy(full).multiplyScalar(lerp(.6, 1, settleOut(k))); }, () => { obj.position.copy(seat); obj.scale.copy(full); }); const a = arriving[arriving.length - 1]; a.moves = a.flies = true; },
    print(obj, secs = 1.25) {                                       // appears from the ground up, as if printed
      const box = boxOf(obj); if (!usable(box)) return; const edge = new THREE.Plane(vec(0, -1, 0), 0), from = box.min.y - .01, to = box.max.y + .05, mats = new Set();
      obj.traverse((o) => { for (const m of materialsOf(o)) if (!m.userData.shared && (!m.isShaderMaterial || m.clipping)) mats.add(m); });
      if (!mats.size) return reveals.pop(obj, .6); for (const m of mats) { m.clippingPlanes = [edge]; m.clipShadows = true; }
      arrive(obj, secs, (k) => { edge.constant = lerp(from, to, settleOut(k)); }, () => { edge.constant = 1e7; }); } };
  S.isFlying = (obj) => arriving.some((a) => a.obj === obj && a.flies);

  /* ---- what one part's code gets as W: the common tools, plus its own add / onTick / lamp / cleanup ---- */
  S.facade = (name) => Object.assign(Object.create(S.W), {
    part: name,
    onTick(fn) { if (typeof fn === 'function') part(name).ticks.push(fn); },
    cleanup(fn) { part(name).after.push(fn); },
    lamp(at, o = {}) {
      const or = (v, usual) => (v === undefined ? usual : v), light = new THREE.PointLight(o.color || '#ffcf8a', 0, o.distance || S.R * .35, or(o.decay, 1.15)); light.position.fromArray(at); part(name).group.add(light);
      S.lamps.push({ part: name, light, base: or(o.intensity, S.R * .6), day: or(o.day, 0) }); if (S.lamps.length === 13) console.warn('[world] more than 12 lamps: glowing materials (W.glow, W.nightGlow) cost far less'); return light; },
    add(...given) {                                                  // add(thing) | add(thing, options) | add('name', thing, options)
      const called = typeof given[0] === 'string' ? given.shift() : '', [obj, options] = given, o = options || {}, studio = S.stage === 'studio';
      if (!obj || !obj.isObject3D) throw new Error('W.add needs a THREE.Object3D (a Mesh, Group, Points or Sprite)');
      if (called && !obj.name) obj.name = called; part(name).group.add(obj);
      obj.traverse((m) => { if (!m.isMesh || m.userData.noShadow) return; m.receiveShadow = true; const see = m.material && !Array.isArray(m.material) && m.material.transparent && m.material.opacity < .9; if (!see) m.castShadow = true; });
      const way = o.explode ? vec().fromArray(o.explode) : null;
      if (way) S.pieces.push({ part: name, obj, seat: obj.position.clone(), way, label: o.label || null, about: o.about ? String(o.about).slice(0, 420) : '' });
      if (o.label && studio) S.addLabel(name, obj, o.label);
      let how = o.spawn || (obj.userData.reveal === 'self' ? 'none' : studio ? (way ? 'fly' : 'pop') : 'print'); if (how === 'fly' && !way) how = 'pop'; if (reveals[how]) reveals[how](obj, o.secs, way);
      // the first build is framed as a whole; what a later change adds only widens the shot enough to show it
      if (!S.shotChosen) S.wantShot = true; else if (S.W._edit && o.frame !== false && S.stage === 'world' && S.shotTaken && !obj.userData.terrain && !obj.userData.ground) S.include(obj);
      S.built = true; if (S.holo) S.asLight(obj); return obj; } });

  const told = new Set();
  S.once = (key) => !told.has(key) && !!told.add(key);
  S.tickParts = (T, dt) => {
    for (const p of parts.values()) for (const fn of [...p.ticks]) try { fn(T, dt, S.env); } catch (e) {                                  // a part's own mistake stops that one motion, not the stage
      if (S.once(p.name + ':' + e.message) && S.opts.onError) S.opts.onError(p.name, e, 'tick'); p.ticks.splice(p.ticks.indexOf(fn), 1); }
    for (const o of [...S.autoTick]) if (o.parent) try { o.userData.tick(T, dt); } catch (e) { S.autoTick.splice(S.autoTick.indexOf(o), 1); S.trouble(e, 'tick'); } };

  S.exportSTL = () => {                                              // one file per piece, everything seated where it belongs
    const maker = new STLExporter(), files = [], seen = new Set(), keep = S.pieces.map((x) => x.obj.position.clone());
    const save = (name, obj) => { if (seen.has(obj)) return; seen.add(obj); obj.updateWorldMatrix(true, true);
      try { const data = maker.parse(obj, { binary: true }), bytes = new Uint8Array(data.buffer || data); if (bytes.length > 84) files.push({ name, bytes }); } catch (e) { console.warn('[world] stl', name, e); } };
    for (const x of S.pieces) x.obj.position.copy(x.seat); for (const x of S.pieces) save(String(x.label || x.obj.name || x.part), x.obj); if (!files.length) S.eachPart((g, p) => save(p.name, g));
    S.pieces.forEach((x, i) => x.obj.position.copy(keep[i])); return files; };
}

/* ================================================== the hologram ================================================== */
// Any object can be shown as light: its edges shine, its faces are a thin film, and a bright band climbs through it.
const LIGHT_VERT = `varying vec3 vN, vEye, vAt;
  void main(){ vec4 p=vec4(position,1.); vec3 n=normal;
  #ifdef USE_INSTANCING
    p=instanceMatrix*p; n=mat3(instanceMatrix)*n;
  #endif
    p=modelMatrix*p; vAt=p.xyz; vN=normalize(mat3(modelMatrix)*n); vEye=normalize(cameraPosition-p.xyz); gl_Position=projectionMatrix*viewMatrix*p; }`;
const LIGHT_HEAD = 'uniform float uT,uK,uR; uniform vec3 uCol; varying vec3 vN, vEye, vAt; float rimOf(){ return 1.-abs(dot(normalize(vN),normalize(vEye))); } float bandAt(float every,float speed,float wide){ return 1.-smoothstep(0.,wide,abs(fract(vAt.y/(uR*every)-uT*speed)-.5)); }';
const lightMaterial = (color, strength, R, body, more) => { const m = new THREE.ShaderMaterial({ transparent: true, depthWrite: false, blending: THREE.AdditiveBlending, side: THREE.DoubleSide, vertexShader: LIGHT_VERT, fragmentShader: `${LIGHT_HEAD} void main(){ ${body} }`,
  uniforms: { uT: { value: 0 }, uCol: { value: new THREE.Color(color) }, uK: { value: strength }, uR: { value: R } }, ...more }); m.userData.shared = true; return m; };
const FILM = `float lines=smoothstep(0.,.5,2.*abs(fract(vAt.y/uR*42.-uT*.35)-.5)); gl_FragColor=vec4(uCol*uK*((.016+.62*pow(rimOf(),4.8))*(.7+.3*lines)+.07*bandAt(2.4,.16,.07)),1.);`;

function hologram(S) {
  const film = S.film = lightMaterial('#2fe6a8', 1, S.R0, FILM); let flash = 0; S.holo = false;
  S.asLight = (root) => root.traverse((o) => { const u = o.userData; if (!o.isMesh || u.kit || u.noHolo || u._solid) return; u._solid = { material: o.material, cast: o.castShadow, noAO: u.noAO }; o.material = film; o.castShadow = false; u.noAO = true; });
  S.solid = (root) => root.traverse((o) => { const was = o.userData._solid; if (!was) return; o.material = was.material; o.castShadow = was.cast; o.userData.noAO = was.noAO; delete o.userData._solid; });
  S.isRoof = (o) => !!o.userData.roof;
  S.glassRoofs = () => S.eachPart((g) => g.traverse((o) => { if (S.isRoof(o) && o.userData.ghost) S.asLight(o); }));                   // a roof can be light over a solid house: you see into every room
  S.setHolo = (on, o = {}) => { on = !!on; if (on !== S.holo || o.force) { S.holo = on; S.eachPart(on ? S.asLight : S.solid); if (!on) S.glassRoofs(); if (o.flash !== false) flash = 1; } return S.holo; };
  S.setRoofs = (light) => { let n = 0; S.eachPart((g) => g.traverse((o) => { if (!S.isRoof(o)) return; n++; o.userData.ghost = !!light; if (!S.holo) (light ? S.asLight : S.solid)(o); })); if (n) flash = Math.max(flash, .5); return n; };
  S.tickHolo = (T, dt) => { film.uniforms.uT.value = T; if (flash <= 0) return; flash = Math.max(0, flash - dt * 1.9); film.uniforms.uK.value = 1 + flash * 1.6; if (S.stage === 'studio') S.bloom.strength = .34 + flash * .9; };
}

/* ================================================== the bench ================================================== */
// A dark studio for products and models: soft lamps, a floor that mirrors a little, and a backdrop that is brightest behind the subject.
// sky: how strongly the soft boxes light things. night: how much the build's own lamps and windows glow. stand: where the main lamp is.
const MOODS = {
  studio: { lamp: '#fff3e2', sun: 2, sky: 1.15, exposure: 1.12, night: 1, fill: .3, wall: 1, stand: [-.9, 1.7, 1.2] },
  day: { lamp: '#fff4e4', sun: 2.15, sky: .95, exposure: 1, night: 0, fill: .34, wall: 1.7, stand: [-1.1, 1.75, 1.15], tint: '#7f8d9c' },
  sunset: { lamp: '#ff9a55', sun: 2.6, sky: .62, exposure: 1.14, night: .6, fill: .24, wall: 1.1, stand: [-1.9, .62, .7], tint: '#a8674a' },
  night: { lamp: '#8ea6ff', sun: .5, sky: .26, exposure: 1.16, night: 1, fill: .12, wall: .5, stand: [-.8, 1.8, 1], tint: '#3a4a78' } };
const MOOD_WORDS = [['night', /night|dark/], ['sunset', /sunset|dusk|golden|evening|sunrise|dawn/], ['day', /day|noon|morning|light/]];
const moodOf = (name) => ({ ...MOODS[name], lamp: new THREE.Color(MOODS[name].lamp), stand: vec(...MOODS[name].stand) });

function bench(S) {
  const { scene, renderer, camera, controls } = S; let room = null, moodTo = null, wall = { color: '#15181c', k: 1, tint: undefined, tex: null, drawnAt: 0 };
  S.mood = moodOf('studio'); S.moodName = 'studio'; S.floorAt = 0;   // floorAt: how far the floor has sunk (for a build whose pieces hang below it)
  let lifted = 0, sinkTo = 0, mirror = .34, floorShown = 0; const floorTint = new THREE.Color('#22262c'), floorApart = new THREE.Color('#465160');       // lifted: 0..1, brighter floor and wall while a build is pulled apart, so dark pieces keep an outline

  const paintWall = () => {
    const c = document.createElement('canvas'), g = c.getContext('2d'), base = new THREE.Color(wall.color).multiplyScalar(wall.k); c.width = 512; c.height = 288;
    const mid = base.clone().multiplyScalar(1 + 1.25 * lifted), hot = mid.clone().lerp(new THREE.Color(wall.tint || '#5d6875'), .5 + .22 * lifted), rim = base.clone().multiplyScalar(.42), glow = g.createRadialGradient(256, 150, 10, 256, 150, 330);
    [[0, hot], [.45 + .05 * lifted, mid], [1, rim]].forEach(([at, col]) => glow.addColorStop(at, '#' + col.getHexString())); g.fillStyle = glow; g.fillRect(0, 0, 512, 288);
    const tex = new THREE.CanvasTexture(c); tex.colorSpace = THREE.SRGBColorSpace; scene.background = tex; if (wall.tex) wall.tex.dispose(); wall.tex = tex; wall.drawnAt = lifted; };
  const setWall = (k, tint) => { Object.assign(wall, { k, tint }); paintWall(); };
  S.setMood = (said) => {
    const s = String(said || '').toLowerCase(), name = MOODS[s] ? s : (MOOD_WORDS.find(([, w]) => w.test(s)) || ['studio'])[0];
    if (S.stage === 'studio') { S.moodName = name; moodTo = moodOf(name); setWall(moodTo.wall, moodTo.tint); } return name; };
  S.dropBench = (d) => { sinkTo = Math.max(0, +d || 0); mirror = .13; if (room) room.floor.material.uniforms.uMirror.value = lerp(mirror, .16, lifted); };                    // a bright building wants a quieter mirror
  S.tickBench = (dt) => {
    if (S.stage !== 'studio') return;
    const up = S.apart.on && S.pieces.length ? 1 : 0;
    if (lifted !== up) { lifted = lerp(lifted, up, toward(dt, 2.4)); if (Math.abs(lifted - up) < .012) lifted = up; if (lifted === up || Math.abs(lifted - wall.drawnAt) > .05) paintWall(); }
    const sink = Math.max(sinkTo, S.apart.drop); if (Math.abs(S.floorAt - sink) > 1e-4) { S.floorAt = lerp(S.floorAt, sink, toward(dt, S.apart.drop || sink < S.floorAt ? 2.8 : 5)); if (room) room.group.position.y = -S.floorAt; S.grid.position.y = .02 - S.floorAt; }
    if (room && Math.abs(floorShown - lifted) > .004) { floorShown = lifted; const u = room.floor.material.uniforms; u.color.value.copy(floorTint).lerp(floorApart, lifted); u.uMirror.value = lerp(mirror, .16, lifted); }
    const m = S.mood; if (moodTo) { const k = toward(dt, 2.6); for (const f of ['sun', 'sky', 'exposure', 'night', 'fill']) m[f] = lerp(m[f], moodTo[f], k); m.lamp.lerp(moodTo.lamp, k); m.stand.lerp(moodTo.stand, k); if (Math.abs(m.sun - moodTo.sun) < .004 && m.stand.distanceTo(moodTo.stand) < .004) moodTo = null; }
    S.sun.color.copy(m.lamp); S.sun.intensity = m.sun; S.sun.position.copy(m.stand).multiplyScalar(S.R); S.fill.intensity = m.fill + .34 * lifted; scene.environmentIntensity = m.sky; renderer.toneMappingExposure = m.exposure * (1 + .05 * lifted); };
  S.nudgeMood = (o) => { for (const [to, from] of [['sun', 'keyI'], ['sky', 'env'], ['fill', 'hemi'], ['exposure', 'exp']]) if (from in o) { S.mood[to] = +o[from]; if (moodTo) moodTo[to] = +o[from]; } if ('rim' in o && room) room.rim.intensity = +o.rim; if ('floor' in o && room) room.floor.visible = !!o.floor; };

  // the soft boxes around the bench: they are what you see reflected in a shiny piece
  const softBoxes = () => { const s = new THREE.Scene(); s.background = new THREE.Color('#08090b');
    for (const [w, h, x, y, z, col, k] of [[7, 4, -5, 6, 5, '#ffffff', 9], [2.2, 8, 7, 2.5, 1.5, '#e3ecff', 6], [2, 8, -7.5, 2, -2.5, '#ffffff', 3.5], [9, 2, 0, 3.5, -8, '#bfe9ff', 5], [9, 9, 0, 10, 0, '#fff7ec', 2.4],
      [40, 40, 0, -4, 0, '#4a5058', .6], [30, 14, 0, 4, 14, '#59606a', .45], [14, 14, -14, 4, 0, '#4d545d', .4], [14, 14, 14, 4, 0, '#4d545d', .4]]) {      // the last four are big and dim, so that black parts still show their shape
      const m = new THREE.Mesh(new THREE.PlaneGeometry(w, h), new THREE.MeshBasicMaterial({ color: new THREE.Color(col).multiplyScalar(k), side: THREE.DoubleSide })); m.position.set(x, y, z); m.lookAt(0, 0, 0); s.add(m); }
    return s; };
  // the floor: a mirror that blurs with distance and fades into the wall
  const buildRoom = (color, floorColor) => {
    const group = own(new THREE.Group()), rim = new THREE.DirectionalLight('#a9dcff', 1.25); rim.position.set(.35, 1.75, -.95);
    const shader = { name: 'BenchFloor', uniforms: { color: { value: null }, tDiffuse: { value: null }, textureMatrix: { value: null }, uWall: { value: new THREE.Color(color) }, uR: { value: S.R }, uMirror: { value: mirror } },
      vertexShader: 'uniform mat4 textureMatrix; varying vec4 vMirror; varying vec3 vAt; void main(){ vec4 p=vec4(position,1.); vMirror=textureMatrix*p; vAt=(modelMatrix*p).xyz; gl_Position=projectionMatrix*modelViewMatrix*p; }',
      fragmentShader: `uniform vec3 color,uWall; uniform sampler2D tDiffuse; uniform float uR,uMirror; varying vec4 vMirror; varying vec3 vAt;
        void main(){ float away=length(vAt.xz), blur=.0016+.0075*smoothstep(0.,uR*2.2,away), rough=max(0.,log2(blur*1024.)-.35), spin=6.2831853*fract(52.9829189*fract(dot(gl_FragCoord.xy,vec2(.06711056,.00583715))));
          vec2 at=vMirror.xy/vMirror.w; vec4 seen=vec4(0.);
          for(int i=0;i<12;i++){ float out01=sqrt((float(i)+.5)/12.), turn=spin+2.39996323*float(i), w=1.-.45*out01; seen+=w*vec4(textureLod(tDiffuse,at+out01*blur*2.1*vec2(cos(turn),sin(turn)),rough).rgb,1.); }
          float near=smoothstep(uR*7.,uR*.5,away); vec3 c=mix(uWall,color,near)+max(seen.rgb/seen.a-uWall*.6,0.)*uMirror*near;
          gl_FragColor=vec4(c,smoothstep(uR*7.5,uR*2.6,away));${FINISH_GLSL} }` };
    const floor = own(new Reflector(new THREE.CircleGeometry(1, 96), { textureWidth: 1024, textureHeight: 1024, color: new THREE.Color(floorColor || '#22262c'), shader, clipBias: .003 }), { noShadow: true });
    floor.rotation.x = -Math.PI / 2; floor.renderOrder = -2; floor.material.transparent = true; floorTint.copy(floor.material.uniforms.color.value);
    const tex = floor.getRenderTarget().texture; tex.generateMipmaps = true; tex.minFilter = THREE.LinearMipmapLinearFilter;
    const mirrorPass = floor.onBeforeRender; floor.onBeforeRender = function (r, s, c) { if (!s.overrideMaterial) mirrorPass.call(this, r, s, c); };     // not again for the shading and depth passes
    const shade = own(new THREE.Mesh(new THREE.CircleGeometry(1, 64), new THREE.ShadowMaterial({ opacity: .5 })), { noShadow: true }); shade.rotation.x = -Math.PI / 2; shade.position.y = .004; shade.receiveShadow = true; shade.renderOrder = -1;
    group.add(rim, floor, shade); scene.add(group); return { group, rim, floor, shade }; };
  const fitRoom = () => { if (!room) return; room.floor.scale.setScalar(S.R * 40); room.shade.scale.setScalar(S.R * 6); room.floor.material.uniforms.uR.value = S.R; room.rim.position.setLength(S.R * 2); };

  const looks = (tone, strength, threshold, radius, pale, most, turn) => { renderer.toneMapping = tone; const b = S.bloom; b.strength = strength === null ? b.strength : strength; b.threshold = threshold; b.radius = radius; S.gate.uPale.value = pale; S.gate.uMost.value = most; S.turnSpeed = turn; };
  const standAt = (x, y, z, look) => { camera.position.set(x, y, z).multiplyScalar(S.R); controls.target.set(0, S.R * look, 0); };
  S.setStage = (said, o = {}) => {
    const name = ['world', 'studio', 'space'].find((n) => n === String(said || '').toLowerCase()) || 'world', world = name === 'world'; S.stage = S.env.stage = name;
    S.dome.visible = world; S.stars.visible = name === 'space'; scene.fog.density = world ? .1 / S.R : 0; controls.maxPolarAngle = Math.PI * (world ? .492 : .96); if (room) room.group.visible = name === 'studio'; if (!world) S.calm();
    if (name === 'studio') {
      wall.color = o.background || '#15181c'; setWall(1); scene.fog.color.set(wall.color); S.keepMist(); S.lightFrom(S.bakery.fromScene(softBoxes(), .015));
      S.mood = moodOf('studio'); moodTo = null; S.moodName = 'studio'; S.fill.color.set('#e6edff'); S.fill.groundColor.set('#3a3f47'); S.sun.castShadow = true; S.sun.target.position.set(0, 0, 0);
      room = room || buildRoom(wall.color, o.floor); looks(THREE.NeutralToneMapping, .34, .95, .55, 13, 5, .8); S.grade.uniforms.uColour.value = 1.04; S.grade.uniforms.uCorners.value = .34; standAt(1, .62, 1.35, .2); fitRoom(); S.tickBench(0);
    } else if (name === 'space') {
      scene.background = new THREE.Color(o.background || '#02030a'); scene.environment = null; S.fill.intensity = .34; S.fill.color.set('#9fb4ff'); S.fill.groundColor.set('#1a1d2e'); S.sun.intensity = 0; S.sun.castShadow = false;
      renderer.toneMappingExposure = 1; S.stars.material.opacity = 1; looks(THREE.ACESFilmicToneMapping, .5, .9, .6, .9, 48, .5); standAt(1.3, .7, 1.3, 0);
    } else { scene.background = null; S.sun.castShadow = true; looks(THREE.ACESFilmicToneMapping, null, .92, .7, .92, 48, .5); S.grade.uniforms.uColour.value = 1.1; S.grade.uniforms.uCorners.value = .24; S.readyWeather(); S.rebake(); }
    if (S.shading) S.shading.enabled = name !== 'space'; S.fitShadow(); S.fitEffects(); return name; };
  let sized = false;
  S.setRadius = (r) => {                                            // how big the build is. A part that runs again and says the same size must not move the camera.
    const next = clamp(+r || S.R0, 2, 4000); if (sized && Math.abs(next - S.R) < 1e-6) return; sized = true; S.R = next; S.shotR = Math.min(S.shotR, next * 2);
    controls.minDistance = next * .1; controls.maxDistance = next * 5; S.fitShadow();
    if (S.stage === 'world') { scene.fog.density = .1 / next; S.fitWater(); }
    if (S.stage === 'studio') { S.sun.position.copy(S.mood.stand).multiplyScalar(next); standAt(1, .62, 1.35, .2); fitRoom(); S.film.uniforms.uR.value = next; }
    if (S.stage === 'space') camera.position.set(1.3, .7, 1.3).multiplyScalar(next); };

  /* ---- a sheet of drafting lines, so that a stage waiting for its first part is never a blank screen ---- */
  const grid = S.grid = own(new THREE.Mesh(new THREE.CircleGeometry(1, 96), new THREE.ShaderMaterial({ transparent: true, depthWrite: false, fog: false, side: THREE.DoubleSide, uniforms: { uT: { value: 0 }, uShow: { value: 1 } },
    vertexShader: 'varying vec2 vP; void main(){ vP=position.xy; gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.); }',
    fragmentShader: `uniform float uT,uShow; varying vec2 vP; float ruled(float n,float w){ vec2 g=abs(fract(vP*n)-.5); return 1.-smoothstep(0.,w,min(g.x,g.y)); }
      void main(){ float r=length(vP), beat=fract(uT*.33), pulse=(1.-smoothstep(0.,.012,abs(r-beat)))*(1.-beat);
        gl_FragColor=vec4(.738,.807,.855,(.26*ruled(14.,.035)+.5*ruled(3.5,.012)+.9*pulse)*(1.-smoothstep(.55,1.,r))*uShow); }` })), { noShadow: true });
  grid.rotation.x = -Math.PI / 2; grid.position.y = .02; grid.renderOrder = 3; scene.add(grid);
  S.tickGrid = (T, dt) => { if (!grid.parent) return; const u = grid.material.uniforms; u.uT.value = T; grid.scale.setScalar(S.R * 1.5); if (S.built && (u.uShow.value -= dt * 1.6) <= 0) scene.remove(grid); };

  /* ---- the picture to build from: it lies on the bench and a line of light reads it, until the build itself takes its place ---- */
  let sheet = null, sheetOver = false;
  S.sheetGroup = () => sheet && sheet.group;
  S.setReference = (url) => {
    if (!url) { if (sheet) sheet.leaving = true; return; } if (S.built) return; sheetOver = false; const img = new Image();
    img.onload = () => {
      if (sheetOver || (sheet && sheet.leaving)) return; const tex = new THREE.Texture(img); Object.assign(tex, { colorSpace: THREE.SRGBColorSpace, anisotropy: S.MAXA, needsUpdate: true }); const shape = img.width / Math.max(1, img.height);
      if (sheet) { sheet.paper.material.map.dispose(); sheet.paper.material.map = tex; sheet.shape = shape; sheet.flash = 1; return; }                 // a closer look at the same picture
      const group = own(new THREE.Group()), flat = (mat, order) => { const m = own(new THREE.Mesh(new THREE.PlaneGeometry(1, 1), mat), { noAO: true, noShadow: true }); m.rotation.x = -Math.PI / 2; m.renderOrder = order; group.add(m); return m; };
      const green = (k) => ({ color: new THREE.Color('#34d399').multiplyScalar(k), transparent: true, opacity: 0, toneMapped: false }), ray = (k) => new THREE.MeshBasicMaterial({ ...green(k), depthWrite: false, blending: THREE.AdditiveBlending });
      const edge = own(new THREE.LineLoop(new THREE.BufferGeometry().setFromPoints([vec(-.5, 0, -.5), vec(.5, 0, -.5), vec(.5, 0, .5), vec(-.5, 0, .5)]), new THREE.LineBasicMaterial(green(2))), { noAO: true }); group.add(edge);
      sheet = { group, shape, edge, paper: flat(new THREE.MeshBasicMaterial({ map: tex, transparent: true, opacity: 0 }), 4), trail: flat(ray(.5), 5), line: flat(ray(3.2), 6), age: 0, gone: 0, flash: 0, leaving: false }; scene.add(group); };
    img.src = url; };
  S.tickReference = (dt) => {
    if (!sheet) return; const s = sheet, R = S.R; s.age += dt; if (S.built) s.leaving = true; if (s.leaving) s.gone = Math.min(1, s.gone + dt / 1.1); s.flash = Math.max(0, s.flash - dt * 1.6);
    const show = clamp(s.age / .6, 0, 1) * (1 - s.gone), w = R * 1.7 * Math.min(1, s.shape), d = R * 1.7 / Math.max(1, s.shape), z = ((s.age % 2.6) / 2.6 - .5) * d;
    s.group.position.y = R * .004 + .03 - S.floorAt - smooth(s.gone) * R * .02; s.paper.scale.set(w, d, 1); s.paper.material.opacity = show * .96; s.paper.material.color.setScalar(.92 + s.flash * .6);
    s.edge.scale.set(w * 1.012, 1, d * 1.012); s.edge.position.y = R * .001; s.edge.material.opacity = show * .9;
    s.line.scale.set(w * 1.02, d * .008, 1); s.line.position.set(0, R * .002, z); s.line.material.opacity = show * .95; s.trail.scale.set(w, d * .16, 1); s.trail.position.set(0, R * .0015, z - d * .08); s.trail.material.opacity = show * .22;
    if (s.gone >= 1) { scene.remove(s.group); s.paper.material.map.dispose(); s.group.traverse((o) => { if (o.geometry) o.geometry.dispose(); materialsOf(o).forEach((m) => m.dispose()); }); sheet = null; sheetOver = true; } };
}

/* ================================================== the camera ================================================== */
function director(S) {
  const { camera, controls } = S, v = vec(); let shot = null;       // shot: the move the camera is making
  S.shotR = S.R0 * .5; S.shotAt = vec(0, S.R0 * .06, 0); S.shotChosen = S.wantShot = S.shotTaken = false; S.touchedAt = -1e9; S.stillUntil = 0;
  camera.position.set(1.25, .5, 1.25).multiplyScalar(S.R0); controls.target.copy(S.shotAt);
  Object.assign(controls, { enableDamping: true, dampingFactor: .06, autoRotate: true, autoRotateSpeed: .5, maxPolarAngle: Math.PI * .492, minDistance: S.R0 * .12, maxDistance: S.R0 * 5 });
  const touched = () => { S.touchedAt = performance.now(); controls.autoRotate = false; }, el = S.renderer.domElement; el.addEventListener('pointerdown', touched); el.addEventListener('wheel', touched, { passive: true });

  S.perRadius = () => ({ studio: 2.5, space: 2.3 }[S.stage] || 2.15);                       // how many radii away the camera stands
  S.where = () => { const off = v.copy(camera.position).sub(controls.target), far = off.length() || 1; return { far, az: Math.atan2(off.x, off.z), el: Math.asin(clamp(off.y / far, -1, 1)) }; };
  const heading = (az, height, out) => out.set(Math.sin(az) * Math.cos(height), Math.sin(height), Math.cos(az) * Math.cos(height));
  // Go and look at a place. to: {az, el} swings round the build to that angle; without it the camera keeps its own side.
  const go = S.go = (at, r, o = {}) => { const w = S.where(); shot = { at, r, k: 0, secs: o.secs || 2.2, first: !!o.first, from: { at: controls.target.clone(), far: w.far, az: w.az, el: w.el }, to: o.to || null }; S.shotAt.copy(at); S.shotR = r; S.fitShadow(); };
  S.free = () => { S.touchedAt = -1e9; }; S.stopShot = () => { shot = null; }; S.moving = () => !!shot;
  S.hold = (ms) => { controls.autoRotate = false; S.stillUntil = performance.now() + ms; };
  const lowest = () => (S.stage === 'world' ? .03 : -1.2);
  S.frame = (at, r, o = {}) => {                                     // a part asks for its own shot. Angles in degrees: azimuth 0 looks from +z, elevation 90 looks straight down
    S.shotChosen = true; S.wantShot = false; const aimed = o.azimuth !== undefined || o.elevation !== undefined, w = S.where();
    if (aimed) { S.free(); S.hold(30000); S.shotTaken = true; }
    go(Array.isArray(at) ? vec().fromArray(at) : at.clone(), Math.max(+r || S.R * .4, S.R * .02), aimed ? { secs: 1.8, to: { az: o.azimuth === undefined ? w.az : o.azimuth * RAD, el: clamp(o.elevation === undefined ? w.el : o.elevation * RAD, lowest(), 1.45) } } : { first: !S.shotTaken }); };
  S.lookFrom = (o = {}) => {                                         // "from the top", "the other side", "closer", "stop spinning"
    const w = S.where(), az = (o.az === undefined ? w.az : o.az * RAD) + (o.turn || 0) * RAD, height = clamp(o.el === undefined ? w.el : o.el * RAD, lowest(), 1.45), keepAt = S.shotAt.clone(), keepR = S.shotR;
    S.free(); go(controls.target.clone(), clamp(w.far / S.perRadius() / (o.zoom || 1), S.R * .015, S.R * 5), { secs: 1.5, to: { az, el: height } }); S.shotAt.copy(keepAt); S.shotR = keepR; S.fitShadow();      // what the build measures has not changed, only the view of it
    if (o.spin === true) { controls.autoRotate = true; S.stillUntil = 0; } else S.hold(o.hold || 30000); return true; };
  S.include = (obj) => {                                             // something new stands outside the picture: step back just enough
    const box = boxOf(obj); if (!usable(box)) return; const at = box.getCenter(vec()), r = box.getSize(vec()).length() / 2, off = at.distanceTo(S.shotAt); if (r > S.R * 3 || off + r <= S.shotR * 1.05) return;
    const wider = clamp((off + r + S.shotR) / 2, S.shotR, Math.min(S.R * 2.6, S.shotR * 1.9)); S.touchedAt = Math.min(S.touchedAt, performance.now() - 6500); go(S.shotAt.clone().lerp(at, clamp((wider - S.shotR) / Math.max(off, 1e-3), 0, 1)), wider); };
  S.showAll = (o) => {
    const all = new THREE.Box3(), big = S.R * 6; let ground = null;
    const measure = (x) => { const u = x.userData; if (u.terrain || u.kit || u.ground) return; if (x.isMesh || x.isPoints || x.isLine) { const b = new THREE.Box3().setFromObject(x); if (usable(b) && b.getSize(v).length() < big) all.union(b); } else x.children.forEach(measure); };
    S.eachPart((g) => { g.updateWorldMatrix(true, true); measure(g); });
    if (all.isEmpty()) S.eachPart((g) => g.traverse((x) => { if (x.isMesh && !x.userData.ground && !isOwn(x)) { const b = new THREE.Box3().setFromObject(x); if (usable(b)) { ground = b; all.union(b); } } }));      // nothing but land: then show the land
    if (all.isEmpty()) return; const at = all.getCenter(vec()), r = clamp(all.getSize(v).length() / 2, S.R * .1, S.R * 2.2); if (S.stage === 'world') at.y = Math.max(at.y * .55, all.min.y + r * .12); go(at, r, o || { first: !S.shotTaken }); };
  const dir = vec(), opening = vec();
  S.tickCamera = (dt) => {
    if (S.wantShot) { S.wantShot = false; S.showAll(); } if (!shot) return; if (performance.now() - S.touchedAt < 6000) { shot = null; return; }      // his own hand on the mouse always wins
    const s = shot; s.k = Math.min(1, s.k + dt / s.secs); const k = settleOut(s.k), far = lerp(s.from.far, s.r * S.perRadius(), k); controls.target.lerpVectors(s.from.at, s.at, k);
    if (s.first) { s.first = false; S.shotTaken = true; if (S.stage === 'world') s.open = heading(Math.atan2(S.env.sunDir.x, S.env.sunDir.z) + Math.PI + .72, .17, opening); }                     // the opening shot outdoors: low, with the sun over the shoulder
    if (s.to) heading(s.from.az + nearestTurn(s.to.az - s.from.az) * k, lerp(s.from.el, s.to.el, k), dir); else { dir.copy(camera.position).sub(controls.target).normalize(); if (s.open) dir.lerp(s.open, k).normalize(); }
    camera.position.copy(controls.target).addScaledVector(dir, far); controls.minDistance = s.r * .12; controls.maxDistance = Math.max(s.r * 7, S.R * 3); if (s.k >= 1) shot = null; };
  S.park = (o = {}) => { shot = null; S.touchedAt = performance.now() + 1e9; controls.autoRotate = false; if (o.target) controls.target.fromArray(o.target); else controls.target.copy(S.shotAt);      // for screenshots: stand exactly here and stay
    heading((o.az || 0) * RAD, (o.el === undefined ? 10 : o.el) * RAD, dir); camera.position.copy(controls.target).addScaledVector(dir, (o.dist || 1) * S.shotR * S.perRadius()); };

  // Where to stand to fit these boxes into a share (w, h) of the picture, looking along (az, el).
  const fit = (boxes, az, height, w, h, aspect, zoom = 1) => {
    const all = new THREE.Box3(); boxes.forEach((b) => all.union(b)); const at = all.getCenter(vec()), back = heading(az, height, vec()), side = vec(Math.cos(az), 0, -Math.sin(az)), up = vec().crossVectors(back, side), pts = [];
    for (const b of boxes) for (let i = 0; i < 8; i++) { v.set(i & 1 ? b.max.x : b.min.x, i & 2 ? b.max.y : b.min.y, i & 4 ? b.max.z : b.min.z).sub(at); pts.push([v.dot(side), v.dot(up), v.dot(back)]); }
    const lo = [1e9, 1e9], hi = [-1e9, -1e9], open = Math.tan(camera.fov * RAD / 2) * zoom; for (const p of pts) for (const n of [0, 1]) { lo[n] = Math.min(lo[n], p[n]); hi[n] = Math.max(hi[n], p[n]); }
    const mx = (lo[0] + hi[0]) / 2, my = (lo[1] + hi[1]) / 2; let far = 0; for (const [x, y, z] of pts) far = Math.max(far, z + Math.abs(x - mx) / (open * aspect * w), z + Math.abs(y - my) / (open * h));
    return { at: at.addScaledVector(side, mx).addScaledVector(up, my), far, back, side, open, az, el: height }; };

  /* ---- pulling the build apart ---- */
  const apart = S.apart = { k: 0, goal: 0, on: false, before: null, drop: 0, sideways: false, sway: 0 };
  const bestAngle = (now, ways, plates) => {                         // where the camera should stand so that the pieces do not hide one another
    const sum = ways.reduce((a, w) => a.add(vec(Math.abs(w.x), Math.abs(w.y), Math.abs(w.z))), vec()), level = Math.hypot(sum.x, sum.z); apart.sideways = sum.y < level * 1.15;
    if (!apart.sideways) return { az: now.az, el: ways.filter((w) => w.lengthSq() > 1e-8).length > 3 && plates < .4 ? .6 : .3 };           // a stack of thin plates: from higher up, so each shows its face. A few thick layers: low, so each hangs clear
    let xx = 0, zz = 0, xz = 0; for (const w of ways) { xx += w.x * w.x; zz += w.z * w.z; xz += w.x * w.z; } const line = Math.atan2(2 * xz, xx - zz) / 2;      // the direction they travel in: stand square to it, a little to one side
    const az = [.5, -.5, Math.PI + .5, Math.PI - .5].map((a) => a - line).sort((a, b) => Math.abs(nearestTurn(a - now.az)) - Math.abs(nearestTurn(b - now.az)))[0]; return { az, el: sum.y > level * .45 ? .34 : .26 }; };
  S.explode = (k) => {
    apart.goal = clamp(k === undefined ? 1 : +k, 0, 2); const on = apart.goal > .2; if (on !== apart.on) { apart.on = on; try { if (S.W._onApart) S.W._onApart(on); } catch (_) {} } if (!S.pieces.length) return apart.goal;
    const now = S.where(); S.free(); apart.sway = 0; apart.sideways = false;
    if (!on) { S.allHome(); apart.drop = 0; const b = apart.before; apart.before = null; if (b) { S.hold(5000); go(b.at, b.r, { secs: 1.7, to: b }); return apart.goal; } }                     // together again: the camera goes back to where it was
    else if (!apart.before) apart.before = { at: controls.target.clone(), r: now.far / S.perRadius(), az: now.az, el: now.el };
    const boxes = [], ways = [], thin = [], moved = new Set(S.pieces.map((p) => p.obj)); let restLow = 1e9, goalLow = 1e9;
    for (const p of S.pieces) { const keep = p.obj.position.clone(); p.obj.position.copy(p.seat); const rest = boxOf(p.obj); p.obj.position.addScaledVector(p.way, apart.goal); const b = boxOf(p.obj); p.obj.position.copy(keep); p.obj.updateWorldMatrix(true, true); if (!usable(b)) continue;
      boxes.push(b); ways.push(p.way); restLow = Math.min(restLow, rest.min.y); goalLow = Math.min(goalLow, b.min.y); const s = b.getSize(v), w = Math.max(s.x, s.z); if (w > 1e-6) thin.push(s.y / w); }
    if (!boxes.length) return apart.goal;
    const staying = (o) => { const u = o.userData; if (moved.has(o) || !o.visible || u.kit || u.terrain || u.ground) return; if (o.isMesh) { const b = new THREE.Box3().setFromObject(o); if (usable(b) && b.getSize(v).length() < S.R * 4) boxes.push(b); } else o.children.forEach(staying); }; S.eachPart(staying);
    apart.drop = on ? Math.max(0, restLow - goalLow) : 0;            // pieces that go down need room: the floor sinks by as much
    const to = on ? bestAngle(now, ways, thin.length ? thin.reduce((a, b) => a + b, 0) / thin.length : 1) : now, W = S.wide(), H = S.high(), named = on && S.labels.length > 0; let left = 0, right = 0;
    if (named) { left = right = clamp(S.widestLabel() + 78, 210, 330); const K = S.keepout; if (K && K[3] > H * .26 && K[1] < H * .74) { const x = (K[0] + K[2]) / 2; if (x > W * .6) right += Math.max(0, W - K[0] + 14); else if (x < W * .4) left += Math.max(0, K[2] + 14); } }      // margins for the names, and for Jarvis where he stands
    const f = fit(boxes, to.az, to.el, named ? clamp(1 - (left + right) / W, .5, .76) : .84, on ? .86 : .8, camera.aspect); f.at.addScaledVector(f.side, (right - left) / W * f.open * camera.aspect * f.far);
    go(f.at, clamp(f.far / S.perRadius(), S.R * .08, S.R * 8), { secs: 1.7, to }); S.hold(2800); return apart.goal; };

  /* ---- a finished picture: for the render step, which turns it into a photograph ---- */
  let taken = null; const forEver = 900000;
  const poseFor = (o, aspect, w, h, zoom) => {                       // the whole build from three quarters up, roofs not counted
    const boxes = [], measure = (x) => { const u = x.userData; if (!x.visible || S.isRoof(x) || u.kit || u.terrain) return; if (x.isMesh) { const b = new THREE.Box3().setFromObject(x); if (usable(b) && b.getSize(v).length() < S.R * 6) boxes.push(b); } else x.children.forEach(measure); };
    S.eachPart((g) => { g.updateWorldMatrix(true, true); measure(g); }); return boxes.length ? fit(boxes, (+o.az || 0) * RAD, (o.el === undefined ? 58 : +o.el) * RAD, w, h, aspect, zoom) : null; };
  // asis: exactly what he is looking at. Otherwise a plan view: together, solid, the roof off. The stage is left as it was either way.
  S.beautyShot = (o = {}) => {
    const W = +o.width || 1536, H = +o.height || 1024, asis = !!o.asis, keep = { p: camera.position.clone(), at: controls.target.clone(), blur: S.focus && S.focus.enabled, pieces: S.pieces.map((p) => p.obj.position.clone()) }, hidden = []; let url = null;
    const hide = (x) => { if (x && x.visible) { x.visible = false; hidden.push(x); } }; [S.grid.parent && S.grid, S.sheetGroup(), S.handGroup].forEach(hide); if (S.holo) S.eachPart(S.solid);
    if (!asis) { S.pieces.forEach((p) => p.obj.position.copy(p.seat)); if (o.roof !== true) S.eachPart((g) => g.traverse((x) => { if (S.isRoof(x)) hide(x); })); }
    try {
      if (!asis) { const a = W / H, p = poseFor(o, a, .98, .98 * a * 9 / 16, Math.min(1, camera.aspect / a)); if (p) { camera.position.copy(p.at).addScaledVector(p.back, p.far); camera.lookAt(p.at); camera.updateMatrixWorld(true); } }      // kept inside a 16:9 band, so that it can also fill the stage
      if (S.focus) S.focus.enabled = false; S.composer.render(0);
      const src = S.renderer.domElement, out = document.createElement('canvas'), g = out.getContext('2d'), k = Math[asis ? 'min' : 'max'](W / src.width, H / src.height), w = src.width * k, h = src.height * k, x = (W - w) / 2, y = (H - h) / 2; out.width = W; out.height = H;
      if (asis) { if (y > 1) for (const [from, to] of [[0, 0], [src.height - 2, H - y - 1]]) g.drawImage(src, 0, from, src.width, 2, 0, to, W, y + 1); if (x > 1) for (const [from, to] of [[0, 0], [src.width - 2, W - x - 1]]) g.drawImage(src, from, 0, 2, src.height, to, 0, x + 1, H); }      // carry the studio on into the empty strips
      g.drawImage(src, x, y, w, h); url = out.toDataURL('image/jpeg', .92); taken = asis ? { ...keep, apart: apart.goal } : null;
    } finally { hidden.forEach((x) => { x.visible = true; }); S.pieces.forEach((p, i) => p.obj.position.copy(keep.pieces[i])); if (S.holo) S.eachPart(S.asLight); S.glassRoofs();
      camera.position.copy(keep.p); controls.target.copy(keep.at); camera.lookAt(keep.at); camera.updateMatrixWorld(true); if (S.focus) S.focus.enabled = keep.blur; controls.update(); S.composer.render(0); }
    return url; };
  S.beautyView = (o = {}) => {                                       // stand where that picture was taken from, so the photograph can fade in over the build
    let at, r, to;
    if (o.asis) { if (!taken) return false; if (Math.abs(apart.goal - taken.apart) > .05) S.explode(taken.apart); const off = v.copy(taken.p).sub(taken.at), far = off.length() || 1; at = taken.at.clone(); r = far / S.perRadius(); to = { az: Math.atan2(off.x, off.z), el: Math.asin(clamp(off.y / far, -1, 1)) }; }
    else { const a = camera.aspect, p = poseFor(o, 1.5, .98, .98 * 1.5 * 9 / 16, Math.min(1, a / 1.5)); if (!p) return false; if (apart.goal > .2) S.explode(0); apart.before = null; at = p.at; r = clamp(p.far * Math.min(1.5 / a, a / 1.5) / S.perRadius(), S.R * .08, S.R * 8); to = p; }
    S.free(); go(at, r, { secs: o.secs || (o.asis ? 1.1 : 1.6), to }); S.hold(forEver); return true; };
}

/* ================================================== labels ================================================== */
// A name stands in one of two columns beside the build, joined by a line to a dot that sits ON its piece.
// Two rules matter more than the rest: while the camera stands still, no label moves, whatever the build itself is doing (a wheel turning,
// a spring breathing); and a line always ends on the piece it names, never in the hole of a ring or on something standing in front.
function labelMaker(S) {
  const { camera } = S, labels = S.labels = [], NEED = 96, SVG = 'http://www.w3.org/2000/svg', v = vec(), box = new THREE.Box3(), m4 = new THREE.Matrix4();
  const layer = S.overlay = document.createElement('div'); layer.style.cssText = 'position:absolute;inset:0;pointer-events:none;overflow:hidden;'; S.host.appendChild(layer);
  const draw = (tag, attrs) => { const n = document.createElementNS(SVG, tag); for (const a in attrs) n.setAttribute(a, attrs[a]); return n; }, set = (n, attrs) => { for (const a in attrs) n.setAttribute(a, attrs[a]); };
  const lines = draw('svg', { style: 'position:absolute;inset:0;width:100%;height:100%;pointer-events:none;' }); layer.appendChild(lines);
  let count = 0, forced = false, shown = 0; S.keepout = null;         // keepout: where Jarvis stands on this stage [x0, y0, x1, y1]; no label goes under him
  S.addLabel = (part, obj, text) => {
    const el = document.createElement('div'); el.className = 'wk-callout'; el.textContent = text; el.style.opacity = 0; layer.appendChild(el);
    const g = draw('g', {}), stroke = (color, w) => draw('path', { fill: 'none', stroke: color, 'stroke-width': w, 'stroke-linecap': 'round', 'stroke-linejoin': 'round' }); g.style.cssText = 'opacity:0;transition:opacity .25s';
    const under = stroke('rgba(6,9,12,.6)', 6), over = stroke('#ffffff', 2.4), ring = draw('circle', { r: 9, fill: 'rgba(6,9,12,.45)' }), dot = draw('circle', { r: 5, fill: '#ffffff', stroke: 'rgba(8,11,14,.9)', 'stroke-width': 2 });      // dark underneath, so it reads over bright metal too
    g.append(under, over, ring, dot); lines.appendChild(g); labels.push({ id: ++count, part, obj, el, g, under, over, ring, dot, on: false, side: 0, x: 0, y: 0, pick: -1, slipX: 0, slipY: 0 }); };
  S.dropLabel = (l) => { l.el.remove(); l.g.remove(); }; S.showLabels = (on) => (forced = !!on);
  const widthOf = (l) => l.width || (l.width = l.el.offsetWidth || 150); S.widestLabel = () => labels.reduce((w, l) => Math.max(w, widthOf(l)), 0);

  // Points that are really on the piece: some of its own corners, spread over every mesh in it. Each is kept with the mesh it belongs to, so it moves with it.
  S.pointsOn = (obj) => {
    const found = []; let all = 0; obj.traverse((o) => { const at = o.isMesh && o.visible && !isOwn(o) && o.geometry && o.geometry.attributes.position; if (!at || !at.count) return; const copies = o.isInstancedMesh ? Math.max(1, o.count) : 1; found.push({ o, at, copies, n: at.count * copies }); all += at.count * copies; });
    return found.map(({ o, at, copies, n }) => { const share = Math.max(2, Math.round(NEED * n / all)), pts = [];
      for (let i = 0; i < share; i++) { const f = (i + .5) / share; v.fromBufferAttribute(at, Math.min(at.count - 1, Math.floor(f * at.count))); if (o.isInstancedMesh) { o.getMatrixAt(Math.min(copies - 1, Math.floor(f * copies)), m4); v.applyMatrix4(m4); } if (isFinite(v.x + v.y + v.z)) pts.push(v.x, v.y, v.z); }
      return { o, pts: new Float32Array(pts) }; }).filter((g) => g.pts.length); };
  const screen = S.onScreen = (p, out = {}) => { p.project(camera); out.x = (p.x * .5 + .5) * S.wide(); out.y = (-p.y * .5 + .5) * S.high(); out.behind = p.z > 1; return out; };

  /* ---- is the camera moving? ---- */
  const lastAt = vec(), lastTurn = new THREE.Quaternion(); let motion = 1;
  const watchCamera = (dt) => { const p = camera.position, q = camera.quaternion, moved = lastAt.distanceToSquared(p) > (S.R * 2e-4) ** 2 || 1 - Math.abs(lastTurn.dot(q)) > 2e-8; lastAt.copy(p); lastTurn.copy(q); motion = lerp(motion, moved ? 1 : 0, toward(dt, moved ? 30 : 4)); return motion < .15; };
  /* ---- the two columns: just outside the build, and they hold their place while its outline breathes ---- */
  let middle = null, limits = { '-1': null, 1: null }; const column = { '-1': null, 1: null }, held = { '-1': null, 1: null };
  const forget = () => { middle = null; for (const s of [-1, 1]) column[s] = held[s] = null; };
  const placeColumns = (items, alone, still, dt) => {
    const W = S.wide(), pad = Math.min(250, W * .2), x0 = Math.min(...items.map((i) => i.x0)), x1 = Math.max(...items.map((i) => i.x1)), wish = { '-1': clamp(x0 - 60, pad, W / 2 - 110), 1: clamp(x1 + 60, W / 2 + 110, W - pad) };
    const centre = (clamp(x0, 0, W) + clamp(x1, 0, W)) / 2; middle = middle === null || alone ? centre : lerp(middle, centre, toward(dt, still ? .08 : 6));
    for (const s of [-1, 1]) { let to = wish[s]; if (S.keepout && limits[s] !== null) to = s < 0 ? Math.max(to, limits[s]) : Math.min(to, limits[s]);
      if (alone && s < 0 && S.W._leftClear) to = Math.max(to, Math.min(S.W._leftClear() + widthOf(items[0].l), items[0].x - 30));                       // a single name keeps off the page's own list
      if (held[s] === null || alone || Math.abs(to - held[s]) > (still ? 120 : 30)) held[s] = to; column[s] = column[s] === null ? held[s] : lerp(column[s], held[s], toward(dt, 8)); }
    return wish; };
  const chooseSides = (items, still) => { const n = { '-1': 0, 1: 0 };
    for (const { l, x } of items) { const keeps = l.side && (still || (l.side < 0 ? x < middle + 60 : x > middle - 60)); if (!keeps) l.side = x < middle - 24 ? -1 : x > middle + 24 ? 1 : 0; if (l.side) n[l.side]++; }
    for (const { l } of items) if (!l.side) { l.side = n[-1] <= n[1] ? -1 : 1; n[l.side]++; } };                                                      // pieces on the centre line go to the shorter column

  /* ---- where the line touches the piece ---- */
  // Every point of the piece gets a price: far from its column, moving, hidden behind a nearer piece, or on top of another dot all cost. The cheapest wins,
  // and the one already in use keeps its place unless another is clearly better.
  const spot = {}; const touchPoint = (it, items, taken, still, dt, now) => {
    const { l } = it, W = S.wide(), H = S.high(), edge = column[l.side] - l.side * 46; it.ax = it.x; it.ay = it.y; it.slip = null;
    if (!l.samples) { l.samples = S.pointsOn(l.obj); const n = l.samples.reduce((a, g) => a + g.pts.length / 3, 0); l.rel = new Float32Array(n * 2).fill(NaN); l.speed = new Float32Array(n); }
    if (l.samples.length) {
      screen(v.setFromMatrixPosition(l.obj.matrixWorld), spot); const px = it.px = spot.x, py = it.py = spot.y, front = items.filter((o) => o !== it && o.depth < it.depth - 1e-4 * S.R); let best = null, mine = null, n = -1, fast = 0;      // px, py: the piece's own pivot
      for (const g of l.samples) for (let i = 0; i < g.pts.length; i += 3) {
        n++; screen(v.fromArray(g.pts, i).applyMatrix4(g.o.matrixWorld), spot); const { x, y } = spot; if (spot.behind || x < 4 || x > W - 4 || y < 4 || y > H - 4) { l.rel[n * 2] = NaN; continue; }
        const rx = x - px, ry = y - py, was = l.rel[n * 2]; if (still && !isNaN(was)) l.speed[n] += (Math.hypot(rx - was, ry - l.rel[n * 2 + 1]) / Math.max(dt, .004) - l.speed[n]) * Math.min(1, dt * 1.5); l.rel[n * 2] = rx; l.rel[n * 2 + 1] = ry; fast = Math.max(fast, l.speed[n]);
        let price = Math.hypot(x - edge, y - it.y) + .25 * Math.hypot(x - it.x, y - it.y) + Math.min(240, l.speed[n] * 1.6);
        if (front.some((o) => { const ix = (o.x1 - o.x0) * .1, iy = (o.y1 - o.y0) * .1; return x > o.x0 + ix && x < o.x1 - ix && y > o.y0 + iy && y < o.y1 - iy; })) price += 260;
        for (const t of taken) price += 80 * Math.max(0, 1 - (Math.abs(x - t.ax) + Math.abs(y - t.ay)) / 34);
        if (n === l.pick) mine = { n, x, y, price }; if (!best || price < best.price) best = { n, x, y, price }; }
      l.fast = fast;
      if (best) { const patience = still ? 400 : now - (l.pickedAt || 0) < 1200 ? 160 : 40; let use = best; if (mine && mine.price <= best.price + patience) use = mine; else { if (l.on && mine) it.slip = [mine.x - best.x, mine.y - best.y]; l.pick = best.n; l.pickedAt = now; }
        const dx = it.x - use.x, dy = it.y - use.y, d = Math.hypot(dx, dy), inward = d > 9 ? 6 / d : 0; it.ax = use.x + dx * inward; it.ay = use.y + dy * inward; }                                // a touch inside the edge, so the whole dot is on the piece
    }
    taken.push(it); };
  // Labels are stacked by a calmer point than the dot itself: the dot's place averaged over a while, or, for a piece that goes round, its pivot, which does not move at all.
  const restPoint = (it, still, dt) => { const { l } = it; if (still) { if ((l.fast || 0) > 12) l.spins = true; else if ((l.fast || 0) < 4) l.spins = false; }
    const near = (m) => it.px !== undefined && it.px > it.x0 - m && it.px < it.x1 + m && it.py > it.y0 - m && it.py < it.y1 + m, byPivot = !!l.spins && (near(20) || (near(70) && !!l.byPivot)), x = byPivot ? it.px : it.ax, y = byPivot ? it.py : it.ay;
    if (l.restX === undefined || !l.on) { l.avgX = l.restX = x; l.avgY = l.restY = y; } else { if (l.byPivot !== byPivot) { l.avgX = x; l.avgY = y; } const k = toward(dt, lerp(.5, 14, motion)); l.avgX = lerp(l.avgX, x, k); l.avgY = lerp(l.avgY, y, k); if (Math.hypot(l.avgX - l.restX, l.avgY - l.restY) > 26) { l.restX = l.avgX; l.restY = l.avgY; } }
    l.byPivot = byPivot; };

  /* ---- heights in a column ---- */
  const stack = (list, top, bottom) => {                             // each as near its own piece as the others allow. Neighbours that would touch are spread evenly round the middle of what they name
    if (!list.length) return; const step = Math.min(40, (bottom - top) / Math.max(1, list.length - 1)), groups = [], first = (g) => g.sum / g.items.length - (g.items.length - 1) * step / 2;
    for (const it of list) { let g = { items: [it], sum: it.l.restY }; while (groups.length) { const p = groups[groups.length - 1]; if (first(g) >= first(p) + p.items.length * step) break; groups.pop(); g = { items: [...p.items, ...g.items], sum: p.sum + g.sum }; } groups.push(g); }
    for (const g of groups) g.items.forEach((it, i) => { it.ty = first(g) + i * step; });
    let floor = top; for (const it of list) { it.ty = Math.max(it.ty, floor); floor = it.ty + step; } let ceil = Math.max(top, bottom); for (const it of [...list].reverse()) { it.ty = Math.min(it.ty, ceil); ceil = it.ty - step; } };
  const clearOfJarvis = (list, side, wish, top, bottom) => {         // first by standing nearer the build; with no room for that, by parting above and below him
    limits[side] = null; if (!S.keepout) return; const [k0, t0, k1, t1] = S.keepout, gap = 14, wide = Math.max(...list.map((i) => widthOf(i.l))), x0 = side < 0 ? wish - wide : wish; if (x0 + wide <= k0 - gap || x0 >= k1 + gap || !list.some((i) => i.ty + 20 > t0 - gap && i.ty - 20 < t1 + gap)) return;
    const outer = list.reduce((a, i) => (side < 0 ? Math.min(a, i.ax) : Math.max(a, i.ax)), -side * 1e9), nearer = side < 0 ? k1 + gap + wide : k0 - gap - wide; if (side < 0 ? nearer <= outer - 70 : nearer >= outer + 70) { limits[side] = nearer; return; }
    const above = t0 - gap - 20, below = t1 + gap + 20, roomUp = above - top, roomDown = bottom - below, upper = list.filter((i) => i.ay < (t0 + t1) / 2), lower = list.filter((i) => i.ay >= (t0 + t1) / 2); if (roomUp < 30 && roomDown < 30) return;                // he fills the column: nothing to be done
    if (roomUp < 30 && upper.length) stack(list, below, bottom); else if (roomDown < 30 && lower.length) stack(list, top, above); else { stack(upper, top, above); stack(lower, below, bottom); } };
  const turn = (a, b, c) => (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0]);
  const near = (p, a, b) => { const dx = b[0] - a[0], dy = b[1] - a[1], k = clamp(((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / (dx * dx + dy * dy || 1), 0, 1); return Math.hypot(p[0] - a[0] - k * dx, p[1] - a[1] - k * dy) < 13; };
  const uncross = (list, side) => {                                  // two lines must not cross, nor run over each other's dot: the two names change places
    const x = column[side] - side * 46, clash = (a, ya, b, yb) => { const p = [a.l.restX, a.l.restY], q = [b.l.restX, b.l.restY], P = [x, ya], Q = [x, yb]; return (turn(p, P, q) * turn(p, P, Q) < 0 && turn(q, Q, p) * turn(q, Q, P) < 0) || near(q, p, P) || near(p, q, Q); };
    for (let round = 0, swapped = true; swapped && round < 6; round++) { swapped = false; for (let i = 0; i < list.length; i++) for (let j = i + 1; j < list.length; j++) { const a = list[i], b = list[j]; if (clash(a, a.ty, b, b.ty) && !clash(a, b.ty, b, a.ty)) { [a.ty, b.ty] = [b.ty, a.ty]; swapped = true; } } } };

  const hide = (l) => { if (!l.on && l.el.style.opacity === '0') return; l.on = false; l.pick = -1; l.el.style.opacity = l.g.style.opacity = 0; };
  S.tickLabels = (dt) => {
    if (!labels.length) return; shown = lerp(shown, forced ? 1 : 0, .12); const strength = Math.max(shown > .02 ? shown : 0, clamp((S.apart.k - .35) * 3, 0, 1)), alone = strength <= 0 && labels.some((l) => l.solo); if (strength <= 0 && !alone) { labels.forEach(hide); forget(); return; }      // alone: his finger is on one piece, and only that name shows
    const items = []; for (const l of labels) {
      if (alone && !l.solo) { hide(l); continue; } box.setFromObject(l.obj); if (!usable(box)) { hide(l); continue; } box.getCenter(v); const depth = -v.clone().applyMatrix4(camera.matrixWorldInverse).z, at = screen(v); if (at.behind) { hide(l); continue; }
      const it = { l, x: at.x, y: at.y, depth, x0: 1e9, x1: -1e9, y0: 1e9, y1: -1e9 }; for (let i = 0; i < 8; i++) { screen(v.set(i & 1 ? box.max.x : box.min.x, i & 2 ? box.max.y : box.min.y, i & 4 ? box.max.z : box.min.z), spot); if (spot.behind) continue; it.x0 = Math.min(it.x0, spot.x); it.x1 = Math.max(it.x1, spot.x); it.y0 = Math.min(it.y0, spot.y); it.y1 = Math.max(it.y1, spot.y); } items.push(it); }
    if (!items.length) return; const still = watchCamera(dt), wish = placeColumns(items, alone, still, dt), taken = [], now = performance.now(); items.sort((a, b) => a.y - b.y); chooseSides(items, still);
    for (const it of [...items].sort((a, b) => a.l.id - b.l.id)) touchPoint(it, items, taken, still, dt, now); for (const it of items) restPoint(it, still, dt);
    for (const side of [-1, 1]) { const list = items.filter((i) => i.l.side === side).sort((a, b) => a.l.restY - b.l.restY || a.l.id - b.l.id); if (!list.length) { limits[side] = null; continue; } const top = 92, bottom = S.high() - 64;
      stack(list, top, bottom); clearOfJarvis(list, side, wish[side], top, bottom); uncross(list, side); list.sort((a, b) => a.ty - b.ty).forEach((it, i) => { it.l.order = i; }); }
    const glide = toward(dt, 16), fade = Math.exp(-dt * 13), f = (n) => n.toFixed(1);
    for (const it of items) { const { l } = it, s = l.side, tx = column[s]; if (l.on) { l.x = lerp(l.x, tx, glide); l.y = lerp(l.y, it.ty, glide); } else { l.on = true; l.x = tx; l.y = it.ty; l.slipX = l.slipY = 0; } if (it.slip) { l.slipX += it.slip[0]; l.slipY += it.slip[1]; } l.slipX *= fade; l.slipY *= fade;      // the dot is glued to its piece; it only glides when it changes to another spot
      const ax = f(it.ax + l.slipX), ay = f(it.ay + l.slipY), d = `M ${ax} ${ay} L ${f(l.x - s * 46)} ${f(l.y)} L ${f(l.x - s * 3)} ${f(l.y)}`; l.el.style.opacity = l.g.style.opacity = alone ? 1 : strength; l.el.style.transform = `translate(${f(l.x)}px,${f(l.y - 16)}px)${s < 0 ? ' translateX(-100%)' : ''}`;
      set(l.under, { d }); set(l.over, { d }); set(l.ring, { cx: ax, cy: ay }); set(l.dot, { cx: ax, cy: ay }); } };
}

/* ================================================== hands ================================================== */
// The page follows his hands with the camera and sends 21 points for each. Here they become a hand of glass standing in the scene, the size a
// hand is: pushed toward the screen it goes into the build. The piece at his fingertip lights up and is named; a pinch lifts it out, and it
// turns as his hand turns; let go well clear of its place it stays there, let go near home it flies back.
const BONES = [[1, 2, 1], [2, 3, .9], [3, 4, .78], [5, 6, .92], [6, 7, .8], [7, 8, .7], [9, 10, .95], [10, 11, .82], [11, 12, .72], [13, 14, .9], [14, 15, .78], [15, 16, .68], [17, 18, .8], [18, 19, .7], [19, 20, .62],      // fingers: joint, joint, thickness
  [0, 1, .8], [0, 5, .55], [5, 9, .55], [9, 13, .55], [13, 17, .55], [0, 17, .65], [1, 5, .45]];                                                                                                                            // round the palm
const FINGERTIPS = [4, 8, 12, 16, 20], PALM = [0, 1, 5, 9, 13, 17], STRAIGHT = new THREE.Quaternion(), UPWARD = vec(0, 1, 0), NOWHERE = vec();

function glassHands(S) {
  const { scene, camera, controls, pieces } = S, wash = S.wash = lightMaterial('#8fefff', 1.3, S.R0, 'gl_FragColor=vec4(uCol*uK*(.085+.62*pow(rimOf(),1.8)+.2*bandAt(.8,.42,.045)),1.);', { polygonOffset: true, polygonOffsetFactor: -2, polygonOffsetUnits: -2 });
  const group = S.handGroup = own(new THREE.Group()); group.visible = false; scene.add(group); const tell = (what, data) => { try { if (S.opts.onHand) S.opts.onHand(what, data); } catch (_) {} };
  const a = vec(), b = vec(), c = vec(), d = vec(), size = vec(), fwd = vec(), right = vec(), up = vec(), q1 = new THREE.Quaternion(), q2 = new THREE.Quaternion(), m4 = new THREE.Matrix4(), box = new THREE.Box3(), ray = new THREE.Ray(), caster = new THREE.Raycaster();
  const ghostly = (o) => { own(o, { noAO: true, noShadow: true, noHolo: true }); o.frustumCulled = false; o.renderOrder = 6; return o; };
  const shine = (color, opacity, through) => new THREE.MeshBasicMaterial({ color, transparent: true, opacity, blending: THREE.AdditiveBlending, depthWrite: false, depthTest: !through, side: THREE.DoubleSide });
  const rod = (sides, opacity) => { const r = ghostly(new THREE.Mesh(new THREE.CylinderGeometry(1, 1, 1, sides, 1, true), shine('#ffd27a', opacity))); r.visible = false; group.add(r); return r; };
  const between = (o, from, to, thick) => { b.copy(to).sub(from); const long = b.length() || 1e-6; o.quaternion.setFromUnitVectors(UPWARD, b.multiplyScalar(1 / long)); o.scale.set(thick, long, thick); o.position.copy(from).add(to).multiplyScalar(.5); return long; };

  /* ---- the hand itself ---- */
  const thick = Array(21).fill(.45); for (const [i, j, t] of BONES) { thick[i] = Math.max(thick[i], t); thick[j] = Math.max(thick[j], t); }
  const make = () => {
    const g = own(new THREE.Group()), glass = lightMaterial('#86e8ff', 1, S.R0, FILM), inside = lightMaterial('#86e8ff', 1, S.R0, FILM, { depthTest: false }), many = (geo, mat, n) => ghostly(new THREE.InstancedMesh(geo, mat, n));      // inside: the same hand, fainter, seen through whatever it has gone into
    const bones = many(new THREE.CylinderGeometry(1, 1, 1, 14, 1, true), glass, BONES.length), knobs = many(new THREE.SphereGeometry(1, 14, 10), glass, 21), bones2 = many(bones.geometry, inside, BONES.length), knobs2 = many(knobs.geometry, inside, 21); bones2.instanceMatrix = bones.instanceMatrix; knobs2.instanceMatrix = knobs.instanceMatrix;
    const tips = many(new THREE.SphereGeometry(1, 12, 8), shine('#c8f8ff', .9, true), 5), spark = ghostly(new THREE.Mesh(new THREE.SphereGeometry(1, 16, 10), shine('#ffd27a', 0, true)));
    const palm = ghostly(new THREE.Mesh(new THREE.BufferGeometry().setAttribute('position', new THREE.BufferAttribute(new Float32Array(18), 3)).setIndex([0, 1, 2, 0, 2, 3, 0, 3, 4, 0, 4, 5]), shine('#58d8ff', .05)));
    g.add(bones2, knobs2, bones, knobs, palm, tips, spark); g.visible = false; group.add(g); const points = () => Array.from({ length: 21 }, () => vec());
    return { g, glass, inside, bones, knobs, tips, palm, spark, now: points(), goal: points(), live: false, show: 0, pinch: false, reach: 0, rawReach: 0, tip: vec(), grip: vec(), middle: vec() }; };
  const hands = [make(), make()], beam = rod(10, .5), tether = rod(8, 0), joint = { p: vec(), q: new THREE.Quaternion(), s: vec() };
  const drawHand = (h, T) => {
    const w = Math.max(h.now[9].distanceTo(h.now[0]) * .115, 1e-6), ball = (mesh, i, at, r) => mesh.setMatrixAt(i, m4.compose(at, STRAIGHT, size.setScalar(r)));
    BONES.forEach(([i, j, t], n) => { between(joint2, h.now[i], h.now[j], w * t); h.bones.setMatrixAt(n, m4.compose(joint2.position, joint2.quaternion, joint2.scale)); }); h.now.forEach((p, i) => ball(h.knobs, i, p, w * thick[i]));
    FINGERTIPS.forEach((j, i) => ball(h.tips, i, h.now[j], w * (j === 8 ? .6 : .44) * (h.pinch && j <= 8 ? 1.5 : 1))); for (const m of [h.bones, h.knobs, h.tips]) m.instanceMatrix.needsUpdate = true;
    const film = h.palm.geometry.attributes.position; PALM.forEach((j, i) => film.setXYZ(i, ...h.now[j].toArray())); film.needsUpdate = true; h.spark.position.copy(h.now[4]).add(h.now[8]).multiplyScalar(.5); h.spark.scale.setScalar(w * 2.4); h.spark.material.opacity = lerp(h.spark.material.opacity, h.pinch && h.live ? .55 : 0, .3);
    for (const [m, k] of [[h.glass, 1.5], [h.inside, .9]]) { m.uniforms.uT.value = T; m.uniforms.uR.value = S.film.uniforms.uR.value; m.uniforms.uK.value = k * h.show; } h.tips.material.opacity = .9 * h.show; h.palm.material.opacity = .085 * h.show; };
  const joint2 = new THREE.Object3D();

  /* ---- the pieces a hand can touch ---- */
  let lit = null, wanted = null, wantedFor = 0, toldLit = '', held = null, shown = null, lastHeld = null, solo = null, lastPick = 0, lastSeen = 0, homeView = null, both = false; const clear = new Set(), out = S.lifted = new Set();      // held: the grip. shown: the piece brought up to look at. clear: pieces turned to light because the hand is behind them. out: every piece not in its place
  const tidy = (s) => String(s || '').replace(/[_\s-]+/g, ' ').trim();
  const touchables = () => (pieces.length ? pieces : S.stage !== 'studio' ? [] : [...S.parts.values()].filter((p) => p.group.parent).map((p) => p.piece || (p.piece = { obj: p.group, seat: p.group.position.clone(), way: NOWHERE, label: tidy(p.name), part: p.name, whole: true })));      // a build with nothing to pull apart: then each part is a piece
  const labelOf = (p) => { const l = S.labels.find((x) => x.obj === p.obj); return (l && l.el.textContent) || tidy(p.label || p.part); }, aboutOf = (p) => p.about || '', named = (p) => ({ label: labelOf(p), about: aboutOf(p) });
  const seatNow = (p, to) => (p.whole ? to.copy(p.seat) : to.copy(p.seat).addScaledVector(p.way, S.apart.k)), toWorld = (p, at) => (p.obj.parent ? p.obj.parent.localToWorld(at) : at), toLocal = (p, at) => (p.obj.parent ? p.obj.parent.worldToLocal(at) : at);
  const light = (p, on) => { if (!p) return;                         // a rim of light laid over the piece, in the piece's own shape
    p.obj.traverse((o) => { if (!o.isMesh || isOwn(o)) return; let w = o.userData._wash; if (!w && on) { w = o.isInstancedMesh ? new THREE.InstancedMesh(o.geometry, wash, o.count) : new THREE.Mesh(o.geometry, wash); if (o.isInstancedMesh) w.instanceMatrix = o.instanceMatrix; ghostly(w); w.renderOrder = 5; w.frustumCulled = o.frustumCulled; o.userData._wash = w; o.add(w); } if (w) w.visible = !!on; });
    const l = S.labels.find((x) => x.obj === p.obj); if (l) l.solo = !!on; };
  const setLit = (p) => { if (p === lit) return; light(lit, false); lit = wanted = p; wantedFor = 0; light(p, true); const key = p ? labelOf(p) + '#' + touchables().indexOf(p) : ''; if (key === toldLit) return; toldLit = key; tell('hpick', { ...(p ? named(p) : { label: '', about: '' }), on: !!p }); };
  const unclear = () => { if (!clear.size) return; for (const p of clear) S.solid(p.obj); clear.clear(); if (!S.holo) S.glassRoofs(); };
  const spotlight = (p) => { unspot(); unclear(); solo = p; if (!S.holo) S.eachPart(S.asLight); S.solid(p.obj); };                    // the one solid thing on the bench
  const unspot = () => { if (!solo) return; const p = solo; solo = null; if (S.holo) S.asLight(p.obj); else { S.eachPart(S.solid); S.glassRoofs(); } };
  S.handsOff = () => { for (const h of hands) h.live = false; both = false; letGo(); setLit(null); unclear(); };

  /* ---- from the screen into the scene ---- */
  const depthOf = (p) => a.copy(p).sub(camera.position).dot(camera.getWorldDirection(fwd));
  const pointAt = (nx, ny, deep, to) => { a.set(nx, ny, .5).unproject(camera).sub(camera.position).normalize(); camera.getWorldDirection(fwd); return to.copy(camera.position).addScaledVector(a, deep / Math.max(.2, a.dot(fwd))); };      // the place at (nx, ny) of the picture (-1..1), this deep into the scene
  const benchTop = () => S.shotR * .004 - S.floorAt;
  const remember = (p) => {                                          // how it sits before anyone touches it
    p.pull = p.pull || vec(); if (p.home) return; if (p.whole) p.seat.copy(p.obj.position); const bounds = boxOf(p.obj), mid = toLocal(p, bounds.getCenter(vec())).sub(p.obj.position); p.home = { turn: p.obj.quaternion.clone(), size: p.obj.scale.clone(), mid }; p.turn = new THREE.Quaternion(); p.size = 1; p.reach = bounds.getSize(size).length() / 2; };      // mid: from its origin to its middle, which is what it turns about
  const farFromSeat = (p) => { if (!p.home) return false; seatNow(p, c).add(p.home.mid); d.copy(c).add(p.pullTo || p.pull); const s = S.onScreen(toWorld(p, c)), e = S.onScreen(toWorld(p, d)); return s.behind || e.behind || Math.hypot(s.x - e.x, s.y - e.y) > Math.max(120, Math.min(S.wide(), S.high()) * .13); };
  const busy = (p) => S.isArriving(p.obj);

  /* ---- turning a piece ---- */
  const facing = (h, to) => { const g = h.goal, x = a.copy(g[5]).sub(g[17]), y = b.copy(g[9]).sub(g[0]).normalize(), z = c.crossVectors(x, y); if (z.lengthSq() < 1e-14) return null; z.normalize(); return to.setFromRotationMatrix(m4.makeBasis(x.crossVectors(y, z), y, z)); };      // which way the palm faces
  const spin = (p, q) => { p.turnTo = (p.turnTo || p.turn.clone()).premultiply(q).normalize(); };
  const turnWith = (p, step) => {                                    // a wrist turns only so far: tilting counts nearly double, rolling a little more than it is
    const angle = 2 * Math.acos(clamp(Math.abs(step.w), 0, 1)); if (angle < 1e-5 || angle > .7) return;                                    // more than forty degrees between two readings is a slip of the camera, not his wrist
    a.set(step.x, step.y, step.z).normalize().multiplyScalar(step.w < 0 ? -angle : angle).applyQuaternion(q2.copy(camera.quaternion).invert()); a.x *= 1.8; a.y *= 1.8; a.z *= 1.25; a.applyQuaternion(camera.quaternion); const by = a.length(); if (by > 1e-6) spin(p, q2.setFromAxisAngle(a.multiplyScalar(1 / by), by)); };

  /* ---- every reading from the camera ---- */
  S.setHands = (m) => {
    const seen = (m && m.hands) || [], good = (h) => h && h.p && h.p.length >= 63; if (!seen.some(good)) { if (hands.some((h) => h.live)) S.handsOff(); return; }
    const now = lastSeen = performance.now(), r = S.shotR; group.visible = true; controls.autoRotate = false; camera.updateMatrixWorld();
    const w = S.where(), nearest = Math.max(w.far * .3, w.far - r * 1.25), span = w.far + r * .9 - nearest, pixel = 2 * Math.tan(camera.fov * RAD / 2) * nearest / S.high() * .9;                                          // at rest the hand floats just in front of the build; pushed all the way it is just behind it
    if (!homeView && !S.moving()) homeView = S.apart.before ? { ...S.apart.before, at: S.apart.before.at.clone() } : { at: controls.target.clone(), r: w.far / S.perRadius(), az: w.az, el: w.el };                       // the view to come back to
    right.setFromMatrixColumn(camera.matrixWorld, 0); up.setFromMatrixColumn(camera.matrixWorld, 1); let pinches = 0;
    hands.forEach((h, i) => { const s = seen[i]; if (!good(s)) { h.live = false; if (held && held.hand === i) letGo(); return; }
      const p = s.p, reach = clamp(+s.reach || 0, -.12, 1.2), k = pixel / (1 + .5 * reach), mean = (n) => PALM.reduce((t, j) => t + p[j * 3 + n], 0) / 6, cx = mean(0), cy = mean(1); pointAt(cx / S.wide() * 2 - 1, 1 - cy / S.high() * 2, Math.max(w.far * .16, nearest + span * Math.min(reach, 1.05)), h.middle);
      h.goal.forEach((g, j) => g.copy(h.middle).addScaledVector(right, (p[j * 3] - cx) * k).addScaledVector(up, (cy - p[j * 3 + 1]) * k).addScaledVector(fwd, -(p[j * 3 + 2] || 0) * k)); if (!h.live || !h.g.visible) h.now.forEach((q, j) => q.copy(h.goal[j]));                         // a hand that has just arrived is drawn where it is
      h.live = h.g.visible = true; h.reach = reach; h.rawReach = clamp(+s.reach || 0, -.8, 1.2); h.pinch = !!s.pinch; if (h.pinch) pinches++; h.tip.copy(h.goal[8]); h.grip.copy(h.goal[4]).add(h.goal[8]).multiplyScalar(.5); });
    both = pinches === 2 && !!m.two; if (held) { carry(m, now, w.far, span); return; } if (m.two) { setLit(null); unclear(); return; }
    const h = (m.pick === 0 || m.pick === 1) && hands[m.pick].live ? hands[m.pick] : null; if (!h) { if (!m.hold) { setLit(null); unclear(); } return; }
    if (!m.force && (m.hold || now - lastPick < 55)) return; lastPick = now; point(h, !!m.force); };                                       // hold: his fingers are closing, and what is lit is what they will take
  const carry = (m, now, far, span) => {
    const h = hands[held.hand], p = held.piece; if (!h.live || (m.freeze && m.freeze[held.hand])) { held.facing = null; return; }            // his fingers read open for an instant: hold still
    const n = a.copy(h.grip).project(camera), nx = n.x, ny = n.y, secs = clamp((now - held.t) / 1000, 0, .1), close = Math.max(far * .38, (p.reach || 0) * (p.sizeTo || 1) * 1.3); held.t = now; held.reach = lerp(held.reach, h.rawReach, toward(secs, 7));      // how far away a hand is, is the noisiest thing the camera says: follow it gently
    const deep = clamp(held.deep + (held.reach - held.reach0) * span, Math.min(close, held.deep), far + S.shotR * 3), to = pointAt(nx, ny, deep, c), from = pointAt(held.nx, held.ny, held.deep, d); p.pullTo = (p.pullTo || vec()).copy(held.pull).add(to).sub(from);
    if (S.stage === 'studio') { box.setFromObject(p.obj); const under = box.min.y + p.pullTo.y - p.pull.y - benchTop(); if (isFinite(under) && under < 0) p.pullTo.y -= under; }      // on the bench, never in it
    const face = held.sizing ? null : facing(h, q1); if (face && held.facing) turnWith(p, q2.copy(face).multiply(held.facing.invert()).clone()); held.facing = face ? face.clone() : null; };

  /* ---- which piece is his finger on? ---- */
  const hitAt = (p, dir) => { caster.set(camera.position, dir); caster.camera = camera; try { const hit = caster.intersectObject(p.obj, true).find((x) => !isOwn(x.object) && x.object.visible); return hit ? hit.distance : Infinity; } catch (_) { return Infinity; } };
  const pointsOf = (p) => p.points || (p.points = S.pointsOn(p.obj)), nearly = (list, tip) => { const t = S.onScreen(a.copy(tip)); let best = null, least = 34; for (const p of list) for (const g of pointsOf(p)) if (g.o.parent) for (let i = 0; i < g.pts.length; i += 3) { const s = S.onScreen(b.fromArray(g.pts, i).applyMatrix4(g.o.matrixWorld), spot); if (s.behind) continue; const far = Math.hypot(s.x - t.x, s.y - t.y); if (far < least) { least = far; best = p; } } return best; }, spot = {};      // a near miss counts too
  const point = (h, sure) => {
    const list = touchables().filter((p) => p.obj.visible && p.obj.parent), r = S.shotR, eye = camera.position, tipFar = h.tip.distanceTo(eye), toTip = h.tip.clone().sub(eye).normalize(), palmFar = h.middle.distanceTo(eye), toPalm = h.middle.clone().sub(eye).normalize(), slack = r * .03, deep = h.reach > .1 && !S.holo && !solo;
    const between = new Set(), all = new THREE.Box3(), volume = (s) => Math.max(1e-9, s.x * s.y * s.z); let within = null, best = null, litPrice = Infinity; ray.origin.copy(eye);
    for (const p of list) { box.setFromObject(p.obj); if (!usable(box)) continue; all.union(box); box.getSize(size); const vol = volume(size); box.expandByScalar(Math.max(r * .012, Math.min(size.x, size.y, size.z) * .08)); if (h.reach >= .12 && box.containsPoint(h.tip) && (!within || vol < within.vol)) within = { p, vol };
      ray.direction.copy(toTip); if (ray.intersectsBox(box)) { const at = hitAt(p, toTip); if (at < Infinity) { const price = at >= tipFar - slack ? at - tipFar : (tipFar - at) * 1.5 + r * .05; if (p === lit) litPrice = price; if (!best || price < best.price) best = { p, price }; if (deep && at < tipFar - slack) between.add(p); } }
      ray.direction.copy(toPalm); if (deep && !between.has(p) && ray.intersectsBox(box) && hitAt(p, toPalm) < palmFar - slack) between.add(p); }
    if (within && within.vol > volume(all.getSize(size)) * .3) within = null;                                                             // inside the outer case is inside everything: it says nothing
    let pick = within ? within.p : best ? (litPrice <= best.price + r * .08 ? lit : best.p) : nearly(list, h.tip);                       // the lit piece keeps its light unless another is clearly nearer
    if (shown && pick !== shown && shown.obj.parent && shown.obj.visible) { box.setFromObject(shown.obj); ray.direction.copy(toTip); if (ray.intersectsBox(box)) pick = shown; }      // a piece he brought up wins, even through its holes
    if (pick === lit) { wanted = lit; wantedFor = 0; } else { wantedFor = pick === wanted ? wantedFor + 1 : 1; wanted = pick; if (sure || wantedFor >= (lit ? 3 : 2)) setLit(pick); }                     // two or three readings must agree, so the light does not flicker
    if (!deep && !clear.size) return; if (S.holo || solo) return; let some = false; for (const p of [...clear]) if (!between.has(p) || p === lit) { S.solid(p.obj); clear.delete(p); some = true; } for (const p of between) if (!clear.has(p) && p !== lit) { S.asLight(p.obj); clear.add(p); } if (some) S.glassRoofs(); };

  /* ---- taking, letting go, sending home ---- */
  S.grab = (on, which) => {
    if (!on) { letGo(); return false; } const hand = which === 1 ? 1 : 0, h = hands[hand], p = lit; if (!p || held || !h.live || busy(p)) { tell('hgrab', { on: false, fail: true, hand }); return false; }
    if (p.whole && p.pull && p.pull.lengthSq() < 1e-12 && !out.has(p)) p.home = null; remember(p); p.parked = null; camera.updateMatrixWorld(); const n = a.copy(h.grip).project(camera), nx = n.x, ny = n.y; box.setFromObject(p.obj);
    held = { piece: p, hand, nx, ny, deep: Math.max(.01, depthOf(box.getCenter(c))), reach0: h.rawReach, reach: h.rawReach, t: performance.now(), pull: p.pull.clone(), facing: null, sizing: false, spotAt: performance.now() + (p.shown ? 0 : 520) }; out.add(p); lastHeld = p;      // spotAt: a quick tap is half of a double pinch, and must not flash the whole bench
    tell('hgrab', { on: true, ...named(p), hand }); return true; };
  const parkHere = (p) => { p.parked = (p.parked || vec()).copy(seatNow(p, c)).add(p.pullTo); };
  const setDown = (p) => {                                           // it keeps the turn he gave it, goes back to its true size, and stands at the depth of the build under the spot where he let go
    p.sizeTo = null; seatNow(p, d).add(p.home.mid); const n = toWorld(p, c.copy(d).add(p.pullTo)).project(camera), to = pointAt(clamp(n.x, -.86, .86), clamp(n.y, -.8, .8), Math.max(.01, depthOf(controls.target)), c);
    if (S.stage === 'studio') { box.setFromObject(p.obj); const half = (box.max.y - box.min.y) / 2 / Math.max(.05, p.size), under = to.y - half - benchTop(); if (isFinite(under) && under < 0) to.y -= under; } p.pullTo.copy(toLocal(p, to)).sub(d); parkHere(p); };
  const letGo = () => { if (!held) return; const p = held.piece; held = null; unspot(); const stays = !!p.pullTo && (p.shown ? p.pullTo.length() > S.shotR * .15 : farFromSeat(p));
    if (!stays) goHome(p); else if (p.shown) { parkHere(p); spotlight(p); } else { camera.updateMatrixWorld(); setDown(p); } if (lit === p && !p.shown) light(p, true); if (!p.shown) S.fadeCard(1500); S.changed(); tell('hgrab', { on: false, label: labelOf(p), parked: stays }); };
  const goHome = (p) => { S.changed(1600); if (shown === p) { shown = null; unspot(); S.fadeCard(500); tell('hshow', { on: false, label: labelOf(p) }); } p.shown = false; p.parked = p.pullTo = p.turnTo = p.sizeTo = null; return true; };
  S.allHome = () => { for (const p of [...out]) if (!held || held.piece !== p) goHome(p); }; S.lastHome = () => (lastHeld && !(held && held.piece === lastHeld) ? goHome(lastHeld) : false);
  S.present = (label) => {                                           // a double pinch: bring the piece up, turned to face him, everything else as light, and say what it is. Again: home
    const p = (label && touchables().find((x) => labelOf(x) === label)) || lit; if (!p || held || busy(p)) return false; if (p.shown) { goHome(p); return false; } if (shown) goHome(shown);
    if (p.whole && p.pull && p.pull.lengthSq() < 1e-12 && !out.has(p)) p.home = null; remember(p); out.add(p); lastHeld = p; camera.updateMatrixWorld(); const open = Math.tan(camera.fov * RAD / 2), far = S.where().far, deep = clamp((p.reach || S.shotR * .2) * .8 / (open * .52), far * .2, far * .72);
    camera.getWorldDirection(fwd); const at = camera.position.clone().addScaledVector(fwd, deep).addScaledVector(up.setFromMatrixColumn(camera.matrixWorld, 1), deep * open * .1), away = [Math.abs(p.way.x), Math.abs(p.way.y), Math.abs(p.way.z)], most = Math.max(...away), axis = most < 1e-6 ? 2 : away[2] === most ? 2 : away[0] === most ? 0 : 1;      // its face is the side it leaves the build by
    const face = vec().setComponent(axis, most < 1e-6 ? 1 : Math.sign(p.way.getComponent(axis))); p.turnTo = new THREE.Quaternion().setFromUnitVectors(face, b.copy(camera.position).sub(at).normalize()); p.sizeTo = 1; p.pullTo = toLocal(p, at).sub(seatNow(p, c)).sub(p.home.mid).clone(); parkHere(p); p.shown = true; shown = p; spotlight(p);
    const l = S.labels.find((x) => x.obj === p.obj); if (S.showCard(labelOf(p), aboutOf(p), true) && l) l.solo = false; S.changed(); tell('hshow', { on: true, ...named(p) }); return true; };
  S.sizeHeld = (m = {}) => {                                         // his other hand pinches too: apart to grow it, together to shrink it, and the line between them turns it like a wheel
    if (!held) return 1; const p = held.piece; if (m.begin) Object.assign(held, { sizing: true, size0: p.sizeTo || p.size || 1, wheel: +m.turn || 0, facing: null }); if (m.end) { held.sizing = false; held.facing = null; S.changed(); return p.sizeTo || 1; } if (!held.sizing) return p.sizeTo || 1;
    if (+m.k > 0 && isFinite(+m.k)) p.sizeTo = clamp(held.size0 * m.k, .4, 4); if (isFinite(+m.turn)) { const by = nearestTurn(+m.turn - held.wheel); held.wheel = +m.turn; if (Math.abs(by) > 1e-4 && Math.abs(by) < .6) spin(p, q2.setFromAxisAngle(camera.getWorldDirection(fwd), by)); } return p.sizeTo || 1; };
  S.whatIsIt = () => { const p = held ? held.piece : lit; if (!p) return { label: '', about: '', held: false }; const is = { ...named(p), held: !!held }; if (is.about) S.showCard(is.label, is.about, !!held, 9); return is; };

  /* ---- turning, coming nearer and pulling apart with empty hands ---- */
  const ball = new THREE.Spherical(), coast = new THREE.Vector2(), pace = new THREE.Vector2(); let coasting = false, turnedAt = 0, apartFrom = 0, followUntil = 0; S.coasting = () => coasting;
  const swing = (dx, dy) => { ball.setFromVector3(a.copy(camera.position).sub(controls.target)); ball.theta -= dx; ball.phi = clamp(ball.phi - dy, Math.max(controls.minPolarAngle, .1), Math.min(controls.maxPolarAngle, Math.PI * .96)); camera.position.setFromSpherical(ball).add(controls.target); };
  const take = () => { S.stopShot(); S.touchedAt = performance.now(); coasting = false; };
  S.orbitBy = (dx, dy, end) => { const now = performance.now(); if (end) { coasting = now - turnedAt < 140 && pace.length() > .0007; if (coasting) coast.copy(pace).multiplyScalar(1000).clampLength(0, 3); pace.set(0, 0); return; } take(); controls.autoRotate = false; const ms = clamp(now - turnedAt, 8, 90); turnedAt = now; pace.set(lerp(pace.x, dx / ms, .45), lerp(pace.y, dy / ms, .45)); swing(dx, dy); };      // let go while still moving, and the build turns on for a moment
  S.zoomBy = (k) => { take(); a.copy(camera.position).sub(controls.target); a.setLength(clamp(a.length() / clamp(+k || 1, .9, 1.1), Math.max(controls.minDistance, S.shotR * .35), Math.max(controls.maxDistance, S.shotR * 4))); camera.position.copy(controls.target).add(a); };
  S.apartBy = (m = {}) => {                                          // the build comes apart exactly as far as his hands do
    const p = S.apart; if (!pieces.length) return 0; if (m.begin) { apartFrom = p.on ? p.goal : 0; coasting = false; } const k = clamp(apartFrom + (+m.rel || 0), 0, 1.1);
    if (m.end) { followUntil = 0; const on = k >= .3; if (on) S.explode(k); else if (p.on) S.explode(0); else p.goal = 0; tell('hapart', { on, k: +k.toFixed(2) }); return p.goal; } if (k > .2 && !p.on) S.explode(1); p.goal = k; followUntil = performance.now() + 500; return k; };
  S.handReset = () => {                                              // the peace sign: every piece home, the build together, the camera where it began
    if (held) { const p = held.piece; held = null; unspot(); tell('hgrab', { on: false, label: labelOf(p) }); } S.allHome(); apartFrom = followUntil = 0; coasting = false; const was = !!S.apart.before; S.free(); if (S.apart.on || S.apart.goal > .01) S.explode(0);
    if (homeView) { S.apart.before = null; S.go(homeView.at.clone(), homeView.r, { secs: 1.5, to: homeView }); } else if (!was) S.showAll(S.stage === 'studio' ? { secs: 1.4, to: { az: .6375, el: .245 } } : undefined); S.free(); S.hold(2500); return true; };

  /* ---- every frame ---- */
  S.tickPieces = (dt) => {                                           // where every piece is: its seat, plus how far the build is apart, plus where a hand has taken it
    const p0 = S.apart; if (Math.abs(p0.k - p0.goal) < .0005 && !out.size) return; p0.k = lerp(p0.k, p0.goal, toward(dt, performance.now() < followUntil ? 16 : 3.2)); for (const p of pieces) if (!S.isFlying(p.obj)) seatNow(p, p.obj.position);
    for (const p of [...out]) { const o = p.obj; if (!o.parent || !p.home) { out.delete(p); continue; } if (p.whole) o.position.copy(p.seat); const mine = !!held && held.piece === p, going = !mine && !(p.parked && p.pullTo); if (!mine && p.parked && p.pullTo) p.pullTo.copy(p.parked).sub(o.position);      // set down: it stays there, whatever the rest does
      p.pull.lerp(going ? NOWHERE : p.pullTo || NOWHERE, toward(dt, going ? 8 : 24)); const to = going ? STRAIGHT : p.turnTo || STRAIGHT; p.turn.slerp(to, toward(dt, going ? 7 : 7 + 30 * Math.min(1, p.turn.angleTo(to) / .45))); p.size = lerp(p.size, going ? 1 : p.sizeTo || 1, toward(dt, going ? 7 : 16));
      if (going && p.pull.length() < S.shotR * 2e-4 && p.turn.angleTo(STRAIGHT) <= 2e-3 && Math.abs(p.size - 1) <= 2e-3) { p.pull.set(0, 0, 0); p.turn.identity(); p.size = 1; out.delete(p); }
      o.quaternion.copy(p.turn).multiply(p.home.turn); o.scale.copy(p.home.size).multiplyScalar(p.size); o.position.add(p.pull).add(p.home.mid).sub(a.copy(p.home.mid).multiplyScalar(p.size).applyQuaternion(p.turn)); } };
  let washK = 1; S.tickHands = (T, dt) => {
    washK = lerp(washK, held ? 0 : 1, toward(dt, held ? 7 : 5)); const w = wash.uniforms; w.uT.value = T; w.uR.value = S.film.uniforms.uR.value; w.uK.value = (1.25 + .2 * Math.sin(T * 5)) * (lit && (S.holo || clear.has(lit)) ? .26 : 1) * washK;                                              // a piece in his fingers is not washed in light; one that is already light gets less
    if (held && !held.spot && performance.now() >= held.spotAt) { held.spot = true; spotlight(held.piece); } if (coasting) { if (S.moving()) coasting = false; else { swing(coast.x * dt, coast.y * dt * .6); coast.multiplyScalar(Math.exp(-dt * 3.2)); if (coast.length() < .05) coasting = false; } }
    if (!group.visible) return; if (performance.now() - lastSeen > 420 && hands.some((h) => h.live)) S.handsOff();                                                                        // the page stopped sending: nothing may stay lit or lifted
    let any = false; for (const h of hands) { if (!h.g.visible) continue; h.show = clamp(h.show + dt * (h.live ? 7 : -9), 0, 1); if (!h.live && h.show <= 0) { h.g.visible = false; continue; } any = true; const k = toward(dt, 34); h.now.forEach((p, i) => p.lerp(h.goal[i], k)); drawHand(h, T); }
    beam.visible = both && hands.every((h) => h.g.visible); if (beam.visible) { between(beam, hands[0].spark.position, hands[1].spark.position, Math.max(hands[0].now[9].distanceTo(hands[0].now[0]) * .022, 1e-6)); beam.material.opacity = .32 + .2 * Math.sin(T * 9); }
    // a thread from the piece to its seat: while it shows, letting go sends the piece home. Carried far enough it snaps, and the piece stays where he leaves it
    const p = held && held.piece, tied = !!p && !!p.home && !farFromSeat(p); tether.material.opacity = lerp(tether.material.opacity, tied ? .3 + .08 * Math.sin(T * 7) : 0, .22); tether.visible = !!p && !!p.home && tether.material.opacity > .012;
    if (tether.visible) { seatNow(p, c).add(p.home.mid); toWorld(p, d.copy(c).add(p.pull)); if (between(tether, toWorld(p, c), d, S.shotR * .0032) < S.shotR * .03) tether.visible = false; } if (!any) group.visible = false; };

  /* ---- what the page and the tests may ask about all this ---- */
  const r3 = (n) => +n.toFixed(3), at2 = (p) => { const s = S.onScreen(p.clone()); return [Math.round(s.x), Math.round(s.y)]; }, middle = (p) => box.setFromObject(p.obj).getCenter(vec()), turned = (p) => r3(p.turn ? p.turn.angleTo(STRAIGHT) : 0);
  S.handState = (full) => {
    const w = S.where(), near = (p) => r3(middle(p).distanceTo(camera.position) / w.far), h = held && held.piece, el = S.renderer.domElement;
    const st = { ...S.budgetState(), px: [el.width, el.height], az: +w.az.toFixed(4), el: +w.el.toFixed(4), dist: r3(w.far), apart: r3(S.apart.goal), k: r3(S.apart.k), apartOn: S.apart.on, hover: lit ? labelOf(lit) : '', hoverOn: !!lit, grab: h ? labelOf(h) : '', pulled: h && h.pull ? r3(h.pull.length() / S.shotR) : 0, xray: clear.size, focus: !!solo,
      flow: { ...S.flow, k: r3(S.env.flow) }, sound: S.fanState(), shown: shown ? { label: labelOf(shown), near: near(shown), turn: turned(shown) } : null, held: h ? { label: labelOf(h), turn: turned(h), size: r3(h.size || 1), sizing: held.sizing, tether: tether.visible, near: near(h) } : null, parked: [...out].filter((p) => p.parked).map(labelOf),
      power: { has: S.power.has, level: r3(S.power.level), spool: r3(S.power.spool), grip: S.power.grip, label: S.power.label }, card: S.cardTitle(), hands: hands.filter((x) => x.live).length, holo: S.holo, items: touchables().length, R: r3(S.shotR), spin: coasting, size: [S.wide(), S.high()], frames: S.frames, at: Math.round(performance.now()),
      tips: hands.map((x) => (x.live ? at2(x.tip) : null)), depth: hands.map((x) => (x.live ? r3(x.middle.distanceTo(camera.position) / w.far) : null)) };
    if (!full) return st; const someOf = (p, f) => { const g = pointsOf(p), s = g[Math.min(g.length - 1, Math.floor(f * g.length))]; return s ? at2(vec().fromArray(s.pts, Math.min(s.pts.length / 3 - 1, Math.floor(f * s.pts.length / 3)) * 3).applyMatrix4(s.o.matrixWorld)) : null; };
    st.targets = touchables().filter((p) => p.obj.visible && p.obj.parent).map((p) => ({ label: labelOf(p), c: at2(middle(p)), pt: someOf(p, .5), more: [.12, .31, .69, .88].map((f) => someOf(p, f)).filter(Boolean), depth: near(p) }));
    st.pieces = touchables().filter((p) => p.pull).map((p) => { const mid = middle(p), low = box.min.y, seat = seatNow(p, vec()).add(p.home ? p.home.mid : NOWHERE), now = seat.clone().add(p.pull); return { label: labelOf(p), at: at2(toWorld(p, now)), seat: at2(toWorld(p, seat)), c: at2(mid), away: r3(p.pull.length() / S.shotR), turn: turned(p), size: r3(p.size || 1), park: !!p.parked, low: r3((low + S.floorAt) / S.shotR) }; });
    st.labels = S.labels.filter((l) => l.on).map((l) => [l.el.textContent, Math.round(l.x), Math.round(l.y), l.side, Math.round(l.restX), Math.round(l.restY), l.pick, l.order, Math.round(l.avgX), Math.round(l.avgY)]); return st; };

  /* ---- a card with a line or two about the piece ---- */
  let card = null, cardUntil = 0;
  S.showCard = (label, about, stay, secs) => { if (!about) return false; if (!card) { card = document.createElement('div'); card.className = 'wk-card'; card.append(document.createElement('b'), document.createElement('span')); S.overlay.appendChild(card); } card.firstChild.textContent = label; card.lastChild.textContent = about; card.classList.add('show'); cardUntil = stay ? Infinity : performance.now() + (secs || 7) * 1000; return true; };
  S.fadeCard = (ms) => { if (cardUntil === Infinity) cardUntil = performance.now() + ms; }; S.cardTitle = () => (card && card.classList.contains('show') ? card.firstChild.textContent : ''); S.tickCard = () => { if (card && performance.now() > cardUntil) card.classList.remove('show'); };

  /* ---- a build that runs: its throttle, and the air through it ---- */
  // W.throttle({label}) gives a build a lever. Its parts then read env.power (where the lever stands) and env.spool (the same, but winding up and down like a real machine).
  const power = S.power = { has: false, level: 0, spool: 0, label: 'Power', off: 'OFF', grip: false, at: -1e9, x: null }, flow = S.flow = { has: false, on: false }; let lever = null;
  S.throttle = (o = {}) => { power.has = true; power.label = String(o.label || 'Power').slice(0, 22); power.off = String(o.zero || 'OFF').slice(0, 10); if (o.sound === 'fans') S.fan.kind = 'fans'; if (o.start !== null && isFinite(+o.start) && !power.level) S.env.power = power.level = clamp(+o.start, 0, 1); tell('hpower', { has: true, label: power.label, level: power.level, sound: S.fan.kind }); };
  S.setPower = (m = {}) => { if (!power.has) return -1; if (m.level !== undefined && isFinite(+m.level)) power.level = clamp(+m.level, 0, 1); power.grip = !!m.grip; power.at = performance.now(); power.x = m.x !== null && isFinite(+m.x) ? +m.x : null; return (S.env.power = power.level); };
  S.airflow = () => { flow.has = true; tell('hflow', { has: true, on: flow.on }); }; S.setFlow = (on) => { if (!flow.has) return false; flow.on = !!on; S.changed(1500); tell('hflow', { has: true, on: flow.on }); return flow.on; };
  S.tickPower = (dt) => {
    const e = S.env, to = flow.on ? 1 : 0; e.flow = lerp(e.flow, to, toward(dt, 3.2)); if (Math.abs(e.flow - to) < .002) e.flow = to; if (!power.has) return; power.spool = lerp(power.spool, power.level, toward(dt, power.level > power.spool ? 1.15 : .7)); if (Math.abs(power.level - power.spool) < 1e-4) power.spool = power.level; e.spool = power.spool; S.tickFan();
    const show = power.grip || performance.now() - power.at < 2600; if (!lever) { if (!show) return; const el = document.createElement('div'); el.className = 'wk-lever'; el.innerHTML = '<div class="wk-lever-t"><i></i><u></u></div><div class="wk-lever-r"><b></b><span></span></div>'; S.overlay.appendChild(el); lever = { el, fill: el.querySelector('i'), knob: el.querySelector('u'), sign: el.lastChild, number: el.querySelector('b'), name: el.querySelector('span') }; }
    lever.el.classList.toggle('show', show); lever.el.classList.toggle('grip', power.grip); if (!show) return; const W = S.wide(), H = S.high(), tall = Math.round(H * .44), K = S.keepout, byHand = power.x !== null; let x = byHand ? power.x + 118 : 40; if (byHand && (x > W - 200 || (K && x + 170 > K[0] && x < K[2]))) x = power.x - 250;      // beside his hand, but never under Jarvis or off the edge
    x = clamp(x, 28, Math.max(28, W - 200)); lever.el.style.transform = `translate(${x}px,${Math.round(byHand ? (H - tall) / 2 : H * .17)}px)`; lever.el.style.height = tall + 'px'; const at = (power.level * 100).toFixed(1) + '%', n = Math.round(power.level * 100); lever.fill.style.height = lever.knob.style.bottom = lever.sign.style.bottom = at; lever.number.textContent = n ? n + '%' : power.off; lever.name.textContent = power.label; };
}

/* ================================================== the picture's budget ================================================== */
// The hand tracker works on the same graphics chip as this stage. If the stage keeps the chip full, every reading of his hands waits in line and
// the whole page feels frozen, although the picture itself still looks smooth. So the stage measures what one frame really costs (it asks for one
// pixel back, which has to wait until the chip is done) and sets how sharp the picture is so that a frame fits: 14.5 ms by itself, 11.2 ms while
// hands are being followed. If the tracker still reads slowly, or frames come late, the picture is made one step lighter, and that step is held
// for a while: giving it straight back would make the picture go soft and sharp over and over. Judge changes here on a 4K screen, never a small window.
function budgetKeeper(S) {
  const gl = S.renderer.getContext(), pixel = new Uint8Array(4), ALONE = 14.5, WITH_HANDS = 11.2, tracker = { on: false, ms: 0, at: -1e9, slowAt: -1e9 }, full = Math.min(1, S.sharpest), gone = { focus: false, shading: false, forHands: false };      // gone: what has been switched off to save time
  let off = false, busy = false, before = false, gauge = null, first = null, cost = null, waitUntil = 0, repeat = 1, frames = 0, late = 0, lateRuns = 0, slowReads = 0, lastRead = -1;
  const held = { on: false, at: -1e9, ms: 15000, usual: 15000, raisedAt: -1e9 }; let againAt = 0, real = false, lastFar = 0, movedAt = 0;
  const following = (now) => tracker.on && now - tracker.at < 2500, fresh = () => { frames = late = lateRuns = slowReads = 0; };
  const setSharp = (v) => { v = Math.round(v * 20) / 20; if (Math.abs(v - S.sharp) < .01) return false; S.sharp = v; S.renderer.setPixelRatio(v); S.composer.setPixelRatio(v); S.composer.setSize(S.wide(), S.high()); return true; };
  const measure = (why, wait = 24, more) => { if (!off || (more && more.lookOnly)) gauge = { why, wait, got: [], ...more }; };
  const lighter = (hands) => {                                       // give up the least noticeable thing first
    if (S.sharp > full + .01) return setSharp(Math.max(full, S.sharp - .1)); if (S.focus && S.focus.enabled) { S.focus.enabled = false; return (gone.focus = true); }
    if (hands && S.sharp > .76) return setSharp(Math.max(.75, S.sharp - .1)); if (S.shading && S.shading.enabled) { S.shading.enabled = false; return (gone.shading = true); } return false; };
  const settle = ({ ms, page }, hands, now) => {                     // ms: what a frame cost. page: how much of that was the page's own work
    const { why, lookOnly } = gauge; gauge = null; cost = { g: +ms.toFixed(1), cpu: +page.toFixed(1), dpr: S.sharp, hands, why }; if (lookOnly) return; const goal = hands ? WITH_HANDS : ALONE, least = hands ? Math.min(.75, S.sharpest) : full, was = S.sharp; waitUntil = now + 1500; if (page > ms * .6 && ms > goal) { first = null; return; }      // the page itself is slow: a softer picture would not help
    let want = was * Math.sqrt(Math.max(.05, (goal / ms - .4) / .6)); if (why === 'check' && first && Math.abs(first.sharp ** 2 - was ** 2) > .2) { const each = (first.ms - ms) / (first.sharp ** 2 - was ** 2), fixed = ms - each * was * was; if (each > .3 && goal > fixed) want = Math.sqrt((goal - fixed) / each); }      // with two readings the part that depends on sharpness is known; with one it is guessed
    want = clamp(want, least, S.sharpest); const onlyDown = why === 'verify' || why === 'hold'; if (onlyDown) want = Math.min(want, was); const changed = (want < was - .03 || want > was + .07) && setSharp(Math.floor(want * 20 + 1e-6) / 20); cost.set = S.sharp; fresh();
    if (changed && !onlyDown && why !== 'check') { first = { sharp: was, ms }; measure('check'); } else { first = null; if (changed && why === 'check' && S.sharp > was + .12) measure('verify'); } };
  const stepIn = (hands, now) => { lighter(hands); waitUntil = now + 1800; if (now - held.raisedAt < 30000) { held.ms = Math.min(180000, held.ms * 2); held.raisedAt = -1e9; } else if (now - held.at > 120000) held.ms = held.usual; held.at = now; held.on = true; real = false; againAt = now + held.ms + 300; };
  const mayRaise = (now) => now - held.at > held.ms && !(following(now) && now - tracker.slowAt < 3000);
  const again = S.regauge = (keep) => { if (off) return; const now = performance.now(); if (!keep) { if (held.on) { held.on = false; held.raisedAt = now; } if (gone.shading && S.shading && S.stage !== 'space') S.shading.enabled = true; gone.shading = false; if (gone.focus && S.focus && !following(now)) { S.focus.enabled = true; gone.focus = false; } } first = null; measure(keep ? 'hold' : 'fresh'); };
  S.changed = (ms = 1100) => { againAt = performance.now() + ms; real = true; };                                                                    // what he sees has changed: measure once it has come to rest
  S.setTracker = (m) => { Object.assign(tracker, { on: !!(m && m.on !== false), ms: +(m && m.det) || 0, at: performance.now() }); if (tracker.ms > 26) tracker.slowAt = tracker.at; }; S.setBusy = (b, done) => { busy = !!b; if (!busy && done) again(); };
  S.drawFrame = (dt) => { S.composer.render(dt); for (let i = 1; i < repeat; i++) S.composer.render(0); };
  S.keepBudget = (now, dt, started) => {
    const far = S.camera.position.distanceTo(S.controls.target); lastFar = lastFar || far; if (Math.abs(far / lastFar - 1) > .14) { lastFar = far; movedAt = now; } if (movedAt && now - movedAt > 800) { movedAt = 0; S.changed(300); }
    if (againAt && now > againAt && !gauge && !busy) { againAt = 0; const up = mayRaise(now); if (up || real) again(!up); real = false; if (!up && held.on) againAt = now - held.at > held.ms ? now + 5000 : Math.max(now + 600, held.at + held.ms + 300); }
    if (document.hidden) return; const hands = following(now);
    if (hands !== before) { before = hands; fresh(); lastRead = -1; first = null; if (!off && S.focus) { if (hands && S.focus.enabled) { S.focus.enabled = false; gone.forHands = true; } else if (!hands && (gone.forHands || gone.focus)) { S.focus.enabled = true; gone.forHands = gone.focus = false; } } measure(hands ? 'hands on' : 'hands off', hands ? 24 : 100); }      // hands are followed: everything stays in focus, which also saves time
    if (off && !(gauge && gauge.lookOnly)) return;
    if (gauge) { if (busy) { gauge.wait = 24; return; } if (gauge.wait-- > 0 || S.frames % 5) return; const page = performance.now() - started; try { gl.readPixels(0, 0, 1, 1, gl.RGBA, gl.UNSIGNED_BYTE, pixel); } catch (_) { gauge = null; return; } gauge.got.push({ ms: performance.now() - started, page });
      const many = hands && !gauge.lookOnly; if (gauge.got.length >= (many ? 8 : 5)) { gauge.got.sort((x, y) => x.ms - y.ms); settle(gauge.got[many ? 0 : 2], hands, now); } return; }                             // with the tracker at work about half the readings include it: the shortest one is the stage alone
    if (now < waitUntil || busy) { frames = late = lateRuns = 0; return; }
    if (hands && tracker.ms !== lastRead) { lastRead = tracker.ms; slowReads = lastRead > 32 ? slowReads + 1 : 0; if (slowReads >= 3) { slowReads = 0; stepIn(true, now); return; } }
    frames++; if (dt > .0205) late++; if (frames >= 60) { lateRuns = late >= (hands ? 12 : 5) ? lateRuns + 1 : 0; frames = late = 0; if (lateRuns >= 2) { lateRuns = 0; stepIn(hands, now); } } };
  S.budgetState = () => ({ dpr: S.sharp, cap: S.sharpest, dprDev: window.devicePixelRatio, cost, hm: following(performance.now()), gauging: !!gauge, ao: !!(S.shading && S.shading.enabled), dof: !!(S.focus && S.focus.enabled), picHeld: held.on, picHoldMs: held.ms });
  S.tryOut = (o = {}) => {                                           // for tests and for finding out what a glare is made of: switch one thing at a time
    const u = S.gate, has = (k) => k in o; if (has('hold')) held.usual = held.ms = Math.max(500, +o.hold || 15000); if (has('soon')) S.changed(+o.soon || 300); if (has('dpr')) { off = true; gauge = null; setSharp(+o.dpr || 1); } if (has('k')) { repeat = clamp(+o.k | 0, 1, 12); if (repeat > 1) { off = true; gauge = null; } } if (has('auto')) { off = !o.auto; if (o.auto) again(); }
    if (S.shading) { if (has('aoK')) { S.shadeScale = +o.aoK || .5; S.composer.setSize(S.wide(), S.high()); } if (has('aoSamples')) S.shading.updateGtaoMaterial({ samples: +o.aoSamples }); if (has('pdSamples')) S.shading.updatePdMaterial({ samples: +o.pdSamples }); if (has('ao')) S.shading.enabled = !!o.ao; } if (has('gauge')) measure('dev', 6, { lookOnly: true });
    if (has('bloom')) S.bloom.enabled = !!o.bloom; if (has('strength')) S.bloom.strength = +o.strength; if (has('whiteT')) u.uPale.value = +o.whiteT; if (has('cap')) u.uMost.value = +o.cap; if (has('dof') && S.focus) S.focus.enabled = !!o.dof; S.nudgeMood(o); };
}

/* ================================================== putting it together ================================================== */
function createWorld(host, opts = {}) {
  const R0 = opts.radius || 120, S = { host, opts, R0, R: R0, stage: 'world', frames: 0 };
  picture(S); S.controls = new OrbitControls(S.camera, S.renderer.domElement); S.MAXA = Math.min(8, S.renderer.capabilities.getMaxAnisotropy());
  S.shotR = R0 / 2; for (const set of [partShelf, soundDesk, skyRoom, seaside, hologram, bench, director, labelMaker, glassHands, budgetKeeper]) set(S);
  S.trouble = (e, where) => { if (!S.once('@' + where + ':' + (e && e.message))) return; console.warn('[world] stage', where, e); if (opts.onError) opts.onError('@stage', e, where); };
  const { scene, camera, renderer, controls } = S;

  /* ---- the loop: each group of jobs may fail on its own without stopping the picture ---- */
  let T = 0, last = performance.now(), next = 0, closed = false; const safely = (where, job) => { try { job(); } catch (e) { S.trouble(e, where); } };
  const loop = () => {
    if (closed) return; next = requestAnimationFrame(loop); const now = performance.now(), dt = Math.min((now - last) / 1000, .05); last = now; T += dt; S.frames++;
    S.skyU.uSkyT.value = S.windU.uWT.value = T; S.grade.uniforms.uSeed.value = T % 97; if (S.water) S.water.material.uniforms.uSeaT.value = T;
    safely('hands', () => { S.tickHands(T, dt); S.tickPower(dt); S.tickCard(); }); S.tickHolo(T, dt); safely('bench', () => { S.tickBench(dt); S.tickReference(dt); }); safely('look', () => { S.tickLight(dt); if (S.stage === 'world') S.tickWeather(T, dt); });
    S.tickGrid(T, dt); S.tickArrivals(dt); S.tickParts(T, dt); safely('frame', () => { S.tickPieces(dt); S.tickCamera(dt); S.tickLabels(dt); });
    if (!controls.autoRotate && !opts.noIdleOrbit && !S.handGroup.visible && !S.coasting() && now - S.touchedAt > 9000 && now > S.stillUntil) controls.autoRotate = true;      // left alone, the build turns slowly
    const a = S.apart; if (controls.autoRotate && a.on && S.pieces.length) { a.sway += dt; controls.autoRotateSpeed = a.sideways ? 0 : .62 * Math.cos(a.sway * .26); } else controls.autoRotateSpeed = S.turnSpeed;                                   // pulled apart it only sways a little; pulled apart sideways it stands still, or the names would keep changing places
    controls.update(); if (S.focus) S.focus.uniforms.focus.value = camera.position.distanceTo(controls.target); const started = performance.now(); safely('render', () => S.drawFrame(dt)); safely('budget', () => S.keepBudget(now, dt, started)); };
  const resize = () => { camera.aspect = S.wide() / S.high(); camera.updateProjectionMatrix(); renderer.setSize(S.wide(), S.high()); S.composer.setSize(S.wide(), S.high()); S.regauge(); }; addEventListener('resize', resize);

  // W: the names below are the ones every saved build and the Workshop page use. Those with an underscore belong to the page, not to a build.
  const W = S.W = {
    THREE, scene, camera, renderer, controls, env: S.env, store: {}, R: R0, get radius() { return S.R; }, get exploded() { return S.apart.k; }, get holo() { return S.holo; }, get mood() { return S.moodName; }, _edit: false,
    noise: makeNoise(opts.seed || 1337), rng: mulberry, clamp, lerp, smooth, sstep, merge: (list) => BGU.mergeGeometries(list, false),
    time: S.setTime, weather: S.setWeather, fog: S.setMist, water: S.makeWater, ambience: S.ambience, tone: S.tone, stage: S.setStage, scale: S.setRadius, frame: S.frame, explode: S.explode, throttle: S.throttle, airflow: S.airflow, exportSTL: S.exportSTL,
    remove: S.removePart, has: (n) => S.parts.has(n), list: () => [...S.parts.keys()], get: (n) => (S.parts.has(n) ? S.parts.get(n).group : null),
    snapshot(w = 1280) { S.composer.render(0); const c = renderer.domElement, k = Math.min(1, w / c.width), o = document.createElement('canvas'); o.width = Math.round(c.width * k); o.height = Math.round(c.height * k); o.getContext('2d').drawImage(c, 0, 0, o.width, o.height); return o.toDataURL('image/jpeg', .86); },
    _facade: S.facade, _look: S.lookFrom, _view: S.park, _mood: S.setMood, _beauty: S.beautyShot, _beautyView: S.beautyView, _reference: S.setReference, _holo: S.setHolo, _roof: (solid) => S.setRoofs(!solid), _labels: S.showLabels, _labelled: () => S.labels.length, _explodable: () => S.pieces.length,
    _hands: S.setHands, _handsOff: S.handsOff, _grab: S.grab, _show: S.present, _home: S.lastHome, _size: S.sizeHeld, _what: S.whatIsIt, _orbitBy: S.orbitBy, _zoomBy: S.zoomBy, _apart: S.apartBy, _handReset: S.handReset, _handState: S.handState, _power: S.setPower, _flow: S.setFlow, _sound: (on) => (S.fan.on = !!on), _soundProbe: S.fanProbe,
    _keepout: (r) => { S.keepout = Array.isArray(r) && r.length === 4 && r.every((n) => isFinite(n)) ? r.map(Number) : null; }, _gest: S.setTracker, _busy: S.setBusy, _fx: S.tryOut, _resize: resize,
    _stats: () => { const { triangles, calls } = renderer.info.render, b = S.budgetState(); return { parts: S.parts.size, tris: triangles, calls, frames: S.frames, dpr: b.dpr, ao: b.ao, dof: b.dof }; },
    _dispose() { closed = true; cancelAnimationFrame(next); removeEventListener('resize', resize); S.closeSound(); renderer.dispose(); } };
  const ctx = { W, scene, renderer, camera, opts, env: S.env, MAXA: S.MAXA, windU: S.windU, nightMats: S.nightMats, autoTick: S.autoTick, R: () => S.R, stage: () => S.stage, bakeTerrain: S.bakeTerrain, dropBench: S.dropBench, mood: S.setMood, moodName: () => S.moodName, frame: S.frame,
    sharp: () => { if (S.focus) S.focus.enabled = false; } };                                                                                     // letters standing in the air have no depth to focus on: keep everything sharp
  installMaterials(ctx); installMakers(ctx); S.setStage(opts.stage || 'world'); S.setTime(opts.hour === undefined ? 16.6 : opts.hour, 0); S.fitShadow(); loop(); return W;
}

// The Lab (workshop/lab.html) runs on the same bundle. It has a stage of its own and only needs these.
createWorld.lab = { BufferGeometryUtils: BGU, OrbitControls, EffectComposer, RenderPass, ShaderPass, OutputPass, UnrealBloomPass };
