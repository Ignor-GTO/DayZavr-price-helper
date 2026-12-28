// 3D-просмотрщик мира DayZ: чанки 240 м подгружаются вокруг камеры, модели — по требованию,
// у каждой модели один InstancedMesh на LOD (подробный / средний / дальний), чанки вне поля зрения не рисуются.
import * as THREE from 'three';

const qs = new URLSearchParams(location.search);
// Ответ дочитываем: под каждый непрочитанный WebView2 держит буфер 2 МБ, память утекала гигабайтами.
const ping3D = url => fetch(url, { cache: 'no-store' }).then(r => r.arrayBuffer()).catch(() => {});
const KEY = qs.get('map') || 'chernarus';
const RENDER = qs.get('render') === '2d';    // режим съёмки 2D-тайлов сверху (tools\render_2d.py)
const BASE = `data/3d/${KEY}/`;

// Дальности (м): границы [подробного, среднего, дальнего] LOD по типам, дороги и подробный рельеф
const PROFILES = {
  low:    { tree: [30, 150, 400],  bush: [25, 100, 150], other: [120, 400, 900],  prop: [140, 380], road: 800,  terrain: 1200, fog: [700, 5000] },
  medium: { tree: [50, 250, 700],  bush: [40, 150, 250], other: [200, 700, 1500], prop: [220, 600], road: 1400, terrain: 1800, fog: [1000, 7000] },
  high:   { tree: [90, 400, 1100], bush: [70, 250, 400], other: [350, 1100, 2500], prop: [350, 950], road: 2200, terrain: 2600, fog: [1600, 9000] },
};
let prof = PROFILES[localStorage.getItem('dz3d.quality') || 'medium'] || PROFILES.medium;

const $ = id => document.getElementById(id);
// null — ещё не знаем, отвечает ли приложение; Num 4 на странице только если его нет
let appCmds = null;
const statusEl = $('status'), coordEl = $('coords'), speedEl = $('speed');

// ---------------- рендер, сцена, свет ----------------
const canvas = $('c');
const renderer = new THREE.WebGLRenderer({
  canvas, antialias: true, logarithmicDepthBuffer: false, preserveDrawingBuffer: RENDER, powerPreference: 'high-performance',
});
renderer.setPixelRatio(Math.min(window.devicePixelRatio, 1.5));
renderer.setSize(window.innerWidth, window.innerHeight);
renderer.outputColorSpace = THREE.SRGBColorSpace;
renderer.toneMapping = THREE.ACESFilmicToneMapping;
renderer.toneMappingExposure = RENDER ? 1.45 : 1.25;

const scene = new THREE.Scene();
const SKY = 0x8bb0cc;
scene.background = new THREE.Color(SKY);
scene.fog = new THREE.Fog(SKY, prof.fog[0], prof.fog[1]);

const camera = new THREE.PerspectiveCamera(60, window.innerWidth / window.innerHeight, 0.5, 20000);
camera.rotation.order = 'YXZ';

const SUN = new THREE.Vector3(-180, 280, 160).normalize();
scene.add(new THREE.HemisphereLight(0xdbeaff, 0x5a634a, 1.15));
const sun = new THREE.DirectionalLight(0xfff4de, 1.8);
sun.position.copy(SUN).multiplyScalar(1000);
scene.add(sun);

window.addEventListener('resize', () => {
  camera.aspect = window.innerWidth / window.innerHeight;
  camera.updateProjectionMatrix();
  renderer.setSize(window.innerWidth, window.innerHeight);
  markersDirty = true;
});

// ---------------- полёт: WASD + мышь ----------------
const look = { yaw: 0, pitch: -0.5 };
let flySpeed = 40;
const keys = new Set();
function applyLook() {
  look.pitch = Math.max(-Math.PI / 2 + 0.01, Math.min(Math.PI / 2 - 0.01, look.pitch));
  camera.rotation.set(look.pitch, look.yaw, 0);
}
function showSpeed() { speedEl.textContent = `Скорость: ${Math.round(flySpeed)} м/с`; }
let dragging = false;
canvas.addEventListener('mousedown', e => {
  hideMenu();
  if (e.button !== 0) return;
  if (ruler3D.on) {
    const pt = pickGround(e.clientX, e.clientY);
    if (pt) addRulerPt(pt[0], pt[1]);
    return;
  }
  dragging = true; e.preventDefault(); canvas.focus();
});
window.addEventListener('mouseup', () => { dragging = false; });
window.addEventListener('mousemove', e => {
  if (!dragging) return;
  look.yaw -= e.movementX * 0.0035;
  look.pitch -= e.movementY * 0.0035;
  applyLook();
});
canvas.addEventListener('contextmenu', e => { e.preventDefault(); openMenu3D(e); });
canvas.addEventListener('wheel', e => {
  e.preventDefault();
  if (walkMode) {
    walkCamDist = Math.max(2.5, Math.min(20, walkCamDist * (e.deltaY < 0 ? 0.9 : 1.1)));
    return;
  }
  flySpeed = Math.max(2, Math.min(600, flySpeed * (e.deltaY < 0 ? 1.2 : 1 / 1.2)));
  showSpeed();
}, { passive: false });
window.addEventListener('keydown', e => {
  if (e.target.tagName === 'INPUT' || e.target.tagName === 'SELECT' || e.target.tagName === 'TEXTAREA') return;
  if (e.code === 'Numpad4') {
    e.preventDefault();
    if (appCmds === false) $('hud').classList.toggle('collapsed');
    return;
  }
  if (e.code === 'Numpad9') {
    e.preventDefault();
    if (appCmds === false) switchAltRoute3D();
    return;
  }
  if (window.DZPeerBar && DZPeerBar.KEYS[e.code]) {
    e.preventDefault();
    if (appCmds === false) DZPeerBar.command(DZPeerBar.KEYS[e.code]);
    return;
  }
  if (e.code === 'Escape') { hideMenu(); if (ruler3D.on) finishRuler3D(); return; }
  if (e.code === 'KeyV' && walkMode && !e.repeat) { toggleWalkView(); return; }
  keys.add(e.code);
  if (['Space', 'KeyW', 'KeyA', 'KeyS', 'KeyD'].includes(e.code)) e.preventDefault();
});
window.addEventListener('keyup', e => keys.delete(e.code));
window.addEventListener('blur', () => keys.clear());

function clampCamera() {
  if (!W) return;
  const pad = 2;
  camera.position.x = Math.min(Math.max(camera.position.x, pad), W.size - pad);
  camera.position.z = Math.min(Math.max(camera.position.z, -(W.size - pad)), -pad);
  if (DEM) camera.position.y = Math.max(camera.position.y, groundY(camera.position.x, -camera.position.z) + 1.7);
}

const fwd = new THREE.Vector3(), right = new THREE.Vector3(), move = new THREE.Vector3();
function fly(dt) {
  if (keys.size) {
    camera.getWorldDirection(fwd);
    right.crossVectors(fwd, camera.up).normalize();
    move.set(0, 0, 0);
    if (keys.has('KeyW')) move.add(fwd);
    if (keys.has('KeyS')) move.sub(fwd);
    if (keys.has('KeyD')) move.add(right);
    if (keys.has('KeyA')) move.sub(right);
    if (keys.has('Space') || keys.has('KeyE')) move.y += 1;
    if (keys.has('KeyQ') || keys.has('KeyC')) move.y -= 1;
    if (move.lengthSq()) {
      const boost = (keys.has('ShiftLeft') || keys.has('ShiftRight')) ? 5 : 1;
      camera.position.addScaledVector(move.normalize(), flySpeed * boost * dt);
    }
  }
  clampCamera();
}

// ---------------- данные мира ----------------
let W, MODELS, TEX, DEM, CH, NCH, STEP;
const texLoader = new THREE.TextureLoader();

function groundY(X, Z) {
  const n = W.dem.n;
  const fx = Math.min(Math.max(X / STEP, 0), n - 1.0001), fz = Math.min(Math.max(Z / STEP, 0), n - 1.0001);
  const ix = Math.floor(fx), iz = Math.floor(fz), u = fx - ix, v = fz - iz;
  const a = DEM[iz * n + ix], b = DEM[iz * n + ix + 1], c = DEM[(iz + 1) * n + ix], d = DEM[(iz + 1) * n + ix + 1];
  return u + v <= 1 ? a + (b - a) * u + (c - a) * v : d + (c - d) * (1 - u) + (b - d) * (1 - v);
}
function H(ix, iz) {
  const n = W.dem.n;
  return DEM[Math.min(Math.max(iz, 0), n - 1) * n + Math.min(Math.max(ix, 0), n - 1)];
}

// ограничение одновременных загрузок
let active = 0;
const queue = [];
function limited(fn) {
  return new Promise((res, rej) => { queue.push([fn, res, rej]); pump(); });
}
const sleep = ms => new Promise(r => setTimeout(r, ms));
async function fetchOK(url, tries = 5) {
  for (let i = 1; ; i++) {
    try {
      const r = await fetch(url);
      if (r.ok) return r;
      throw new Error(`${r.status} ${url}`);
    } catch (e) {
      if (i >= tries) throw e;
      await sleep(400 * i);
    }
  }
}
function pump() {
  while (active < 8 && queue.length) {
    const [fn, res, rej] = queue.shift();
    active++;
    fn().then(res, rej).finally(() => { active--; pump(); });
  }
}

// ---------------- текстуры (со счётчиком ссылок) ----------------
const texCache = new Map();
function getTex(path, linear = false) {
  const key = path + (linear ? '|lin' : '');
  let e = texCache.get(key);
  if (!e) {
    const info = TEX[path];
    let t;
    if (info && info.f) {
      t = texLoader.load(BASE + 'tex/' + info.f);
      t.flipY = false;
      t.wrapS = t.wrapT = THREE.RepeatWrapping;
      t.anisotropy = 8;
    } else {
      const c = (info && info.c) || [128, 128, 124, 255];
      t = new THREE.DataTexture(new Uint8Array([c[0], c[1], c[2], c[3] ?? 255]), 1, 1);
      t.needsUpdate = true;
    }
    t.colorSpace = linear ? THREE.NoColorSpace : THREE.SRGBColorSpace;
    e = { t, refs: 0 };
    texCache.set(key, e);
  }
  e.refs++;
  return [e.t, key];
}
function releaseTex(key) {
  const e = texCache.get(key);
  if (e && --e.refs <= 0) { e.t.dispose(); texCache.delete(key); }
}
const NO_MC = new THREE.DataTexture(new Uint8Array([0, 0, 0, 0]), 1, 1);
NO_MC.needsUpdate = true;

// ---------------- материалы ----------------
const MULTI_VS = `
#include <common>
#include <logdepthbuf_pars_vertex>
attribute vec2 uvB;
varying vec2 vUv0; varying vec2 vUv1; varying vec3 vN; varying float vFog;
void main() {
  vUv0 = uv; vUv1 = uvB;
  mat4 m = modelMatrix;
  #ifdef USE_INSTANCING
  m = m * instanceMatrix;
  #endif
  vN = normalize(mat3(m) * normal);
  vec4 mv = viewMatrix * m * vec4(position, 1.0);
  vFog = -mv.z;
  gl_Position = projectionMatrix * mv;
  #include <logdepthbuf_vertex>
}`;
const MULTI_FS = `
#include <logdepthbuf_pars_fragment>
uniform sampler2D t0; uniform sampler2D t1; uniform sampler2D t2; uniform sampler2D t3;
uniform sampler2D tMask; uniform sampler2D tMc;
uniform vec3 a0; uniform vec3 b0; uniform vec3 a1; uniform vec3 b1;
uniform vec3 a2; uniform vec3 b2; uniform vec3 a3; uniform vec3 b3;
uniform vec3 sunDir; uniform vec3 sunCol; uniform vec3 skyCol; uniform vec3 groundCol;
uniform vec3 fogCol; uniform float fogNear; uniform float fogFar;
varying vec2 vUv0; varying vec2 vUv1; varying vec3 vN; varying float vFog;
vec2 tr(vec3 a, vec3 b) { vec3 p = vec3(vUv0, 1.0); return vec2(dot(a, p), dot(b, p)); }
void main() {
  #include <logdepthbuf_fragment>
  vec3 m = texture2D(tMask, vUv1).rgb;
  float w0 = clamp(1.0 - (m.r + m.g + m.b), 0.0, 1.0);
  float ws = max(w0 + m.r + m.g + m.b, 1e-4);
  vec3 c = (texture2D(t0, tr(a0, b0)).rgb * w0 + texture2D(t1, tr(a1, b1)).rgb * m.r
          + texture2D(t2, tr(a2, b2)).rgb * m.g + texture2D(t3, tr(a3, b3)).rgb * m.b) / ws;
  vec4 mc = texture2D(tMc, vUv1);
  c = mix(c, mc.rgb, mc.a);
  vec3 n = normalize(vN);
  if (!gl_FrontFacing) n = -n;
  vec3 irr = mix(groundCol, skyCol, 0.5 * n.y + 0.5) + sunCol * max(dot(n, sunDir), 0.0);
  vec3 col = c * irr / 3.14159265;
  col = mix(col, fogCol, smoothstep(fogNear, fogFar, vFog));
  gl_FragColor = vec4(col, 1.0);
  #include <tonemapping_fragment>
  #include <colorspace_fragment>
}`;
const shared = {
  sunDir: { value: SUN },
  sunCol: { value: new THREE.Color(0xfff4de).multiplyScalar(1.8) },
  skyCol: { value: new THREE.Color(0xdbeaff).multiplyScalar(1.15) },
  groundCol: { value: new THREE.Color(0x5a634a).multiplyScalar(1.15) },
  fogCol: { value: scene.fog.color },
  fogNear: { value: scene.fog.near },
  fogFar: { value: scene.fog.far },
};

function makeMaterial(mod, s, lodIdx = 0) {
  const used = [];
  const tex = (p, lin) => { if (!p) return null; const [t, k] = getTex(p, lin); used.push(k); return t; };
  const flat = mod.k === 'road' || mod.k === 'decal';
  const plant = mod.k === 'tree' || mod.k === 'bush';
  let mat;
  if (mod.k === 'water') {
    mat = new THREE.MeshLambertMaterial({ color: 0x26658c, transparent: true, opacity: 0.85, side: THREE.DoubleSide });
  } else if (s.multi) {
    const u = { ...shared, tMask: { value: tex(s.multi.mask, true) || NO_MC }, tMc: { value: tex(s.multi.mc) || NO_MC } };
    s.multi.layers.forEach((l, j) => {
      u['t' + j] = { value: tex(l.tex || '#none') };
      u['a' + j] = { value: new THREE.Vector3(l.t[0], l.t[1], l.t[2]) };
      u['b' + j] = { value: new THREE.Vector3(l.t[3], l.t[4], l.t[5]) };
    });
    mat = new THREE.ShaderMaterial({ uniforms: u, vertexShader: MULTI_VS, fragmentShader: MULTI_FS });
  } else if (s.tex && TEX[s.tex] && TEX[s.tex].f) {
    const cut = plant || s.ca;
    const roadAlpha = flat && s.ca;
    mat = new THREE.MeshLambertMaterial({
      map: tex(s.tex),
      transparent: roadAlpha,
      depthWrite: !roadAlpha,
      alphaTest: roadAlpha ? 0.02 : (cut ? (plant ? (RENDER ? 0.05 : lodIdx > 0 ? 0.16 : 0.25) : 0.4) : 0),
      emissive: plant ? 0x161d12 : 0x000000,
      side: (plant || flat) ? THREE.DoubleSide : THREE.FrontSide,
    });
  } else {
    const c = s.col || (s.tex && TEX[s.tex] && TEX[s.tex].c) || [130, 130, 125, 255];
    mat = new THREE.MeshLambertMaterial({
      color: new THREE.Color().setRGB(c[0] / 255, c[1] / 255, c[2] / 255, THREE.SRGBColorSpace),
      transparent: c[3] < 250, opacity: c[3] / 255,
    });
  }
  mat.userData.tex = used;
  return mat;
}

// ---------------- модели ----------------
async function ensureModel(id) {
  const mod = MODELS[id];
  if (mod.ready) return mod;
  if (!mod.loading) {
    mod.loading = limited(async () => {
      const bin = await (await fetchOK(BASE + 'models/' + mod.f)).arrayBuffer();
      mod.raw = []; mod.geo = []; mod.mats = []; mod.im = [null, null, null];
      const plant = mod.k === 'tree' || mod.k === 'bush';
      const flat = mod.k === 'road' || mod.k === 'decal';
      mod.l.forEach((lod, l) => {
        if (!lod) return;
        const raw = {
          pos: new Float32Array(bin, lod.pos[0], lod.pos[1] / 4),
          uv: new Float32Array(bin, lod.uv[0], lod.uv[1] / 4),
          uv1: new Float32Array(bin, lod.uv1[0], lod.uv1[1] / 4),
          idx: new Uint32Array(bin, lod.idx[0], lod.idx[1] / 4),
        };
        if (l === 0 && mod.radius === undefined) {
          let x0 = Infinity, x1 = -Infinity, y0 = Infinity, y1 = -Infinity, z0 = Infinity, z1 = -Infinity;
          for (let i = 0; i < raw.pos.length; i += 3) {
            const x = raw.pos[i], y = raw.pos[i + 1], z = raw.pos[i + 2];
            if (x < x0) x0 = x; if (x > x1) x1 = x;
            if (y < y0) y0 = y; if (y > y1) y1 = y;
            if (z < z0) z0 = z; if (z > z1) z1 = z;
          }
          mod.radius = 0.5 * Math.hypot(x1 - x0, y1 - y0, z1 - z0);
        }
        const g = new THREE.BufferGeometry();
        g.setAttribute('position', new THREE.BufferAttribute(raw.pos, 3));
        g.setAttribute('uv', new THREE.BufferAttribute(raw.uv, 2));
        g.setAttribute('uvB', new THREE.BufferAttribute(raw.uv1, 2));
        // объединяем секции с одинаковым материалом в одну группу (меньше вызовов отрисовки)
        let idxAttr = raw.idx, secs = lod.sec;
        if (!flat && lod.sec.length > 1) {
          const byMat = new Map();
          for (const s of lod.sec) {
            const key = s.multi ? JSON.stringify(s.multi) : (s.tex || '') + '|' + (s.ca ? 1 : 0) + '|' + (s.col ? s.col.join(',') : '');
            let e = byMat.get(key);
            if (!e) byMat.set(key, e = { s, parts: [] });
            e.parts.push(s);
          }
          if (byMat.size < lod.sec.length) {
            const merged = new Uint32Array(raw.idx.length);
            const newSecs = [];
            let o = 0;
            for (const { s, parts } of byMat.values()) {
              const start = o;
              for (const p of parts) {
                merged.set(raw.idx.subarray(p.first, p.first + p.count), o);
                o += p.count;
              }
              newSecs.push({ ...s, first: start, count: o - start });
            }
            idxAttr = merged.subarray(0, o);
            secs = newSecs;
          }
        }
        g.setIndex(new THREE.BufferAttribute(idxAttr, 1));
        g.computeVertexNormals();
        if (plant) {
          // мягко поднимаем нормали листвы/хвои вверх, чтобы крона не уходила в чёрную тень
          const na = g.getAttribute('normal').array;
          for (let i = 0; i < na.length; i += 3) {
            const nx = na[i] * 0.55, ny = na[i + 1] * 0.35 + 0.65, nz = na[i + 2] * 0.55;
            const len = Math.hypot(nx, ny, nz) || 1;
            na[i] = nx / len; na[i + 1] = ny / len; na[i + 2] = nz / len;
          }
        }
        secs.forEach((s, si) => g.addGroup(s.first, s.count, si));
        mod.raw[l] = raw;
        mod.geo[l] = g;
        mod.mats[l] = secs.map(s => makeMaterial(mod, s, l));
      });
      mod.ready = true;
      mod.lastUsed = performance.now();
      return mod;
    });
  }
  return mod.loading;
}

function disposeModel(mod) {
  for (const im of mod.im || []) if (im) { scene.remove(im); im.dispose(); }
  for (const g of mod.geo || []) if (g) g.dispose();
  for (const ms of mod.mats || []) for (const m of ms || []) { m.userData.tex.forEach(releaseTex); m.dispose(); }
  mod.ready = false; mod.loading = null; mod.raw = mod.geo = mod.mats = mod.im = null;
}

// ---------------- чанки ----------------
const chunks = new Map();   // "cx_cz" → { cx, cz, models: Map(id → Float32Array матриц), terrain, roads, dist }
let dirty = true;

function parseChunk(buf, cx, cz) {
  const dv = new DataView(buf), n = buf.byteLength / 28;
  const cnt = new Map();
  for (let i = 0; i < n; i++) { const m = dv.getUint16(i * 28, true); cnt.set(m, (cnt.get(m) || 0) + 1); }
  const out = new Map(), fill = new Map();
  for (const [m, c] of cnt) { out.set(m, new Float32Array(c * 16)); fill.set(m, 0); }
  const ox = (cx + 0.5) * CH, oz = (cz + 0.5) * CH;
  for (let i = 0; i < n; i++) {
    const o = i * 28, m = dv.getUint16(o, true);
    const X = ox + dv.getInt16(o + 2, true) / 128, Z = oz + dv.getInt16(o + 4, true) / 128, Y = dv.getFloat32(o + 6, true);
    const r = k => dv.getInt16(o + 10 + k * 2, true) / 4096;
    const a = out.get(m), j = fill.get(m);
    fill.set(m, j + 16);
    a[j] = r(0); a[j + 1] = r(1); a[j + 2] = -r(2); a[j + 3] = 0;
    a[j + 4] = r(3); a[j + 5] = r(4); a[j + 6] = -r(5); a[j + 7] = 0;
    a[j + 8] = -r(6); a[j + 9] = -r(7); a[j + 10] = r(8); a[j + 11] = 0;
    a[j + 12] = X; a[j + 13] = Y; a[j + 14] = -Z; a[j + 15] = 1;
  }
  return out;
}

function chunkDist(cx, cz, X, Z) {
  const dx = Math.max(cx * CH - X, 0, X - (cx + 1) * CH);
  const dz = Math.max(cz * CH - Z, 0, Z - (cz + 1) * CH);
  return Math.hypot(dx, dz);
}

function loadRadius() {
  return Math.max(prof.tree[2], prof.bush[2], prof.other[2], prof.road, prof.terrain);
}

// ---------------- рельеф ----------------
let terrainIndex, farMesh, nearFlags;

function buildTerrainIndex() {
  const N = CH / STEP, nv = N + 1;
  const idx = new Uint32Array(N * N * 6);
  let p = 0;
  for (let iz = 0; iz < N; iz++)
    for (let ix = 0; ix < N; ix++) {
      const a = iz * nv + ix, b = a + 1, c = a + nv, d = c + 1;
      idx[p++] = a; idx[p++] = b; idx[p++] = c; idx[p++] = b; idx[p++] = d; idx[p++] = c;
    }
  terrainIndex = new THREE.BufferAttribute(idx, 1);
}

function nearTerrain(ch) {
  const N = CH / STEP, nv = N + 1;
  const pos = new Float32Array(nv * nv * 3), uv = new Float32Array(nv * nv * 2), nrm = new Float32Array(nv * nv * 3);
  for (let iz = 0; iz <= N; iz++)
    for (let ix = 0; ix <= N; ix++) {
      const k = iz * nv + ix, gx = ch.cx * N + ix, gz = ch.cz * N + iz;
      pos[k * 3] = gx * STEP; pos[k * 3 + 1] = H(gx, gz); pos[k * 3 + 2] = -gz * STEP;
      uv[k * 2] = ix / N; uv[k * 2 + 1] = iz / N;
      // нормаль по соседним узлам сетки высот — одинаковая на стыках чанков
      const nx = H(gx - 1, gz) - H(gx + 1, gz), nz = H(gx, gz + 1) - H(gx, gz - 1), ny = 2 * STEP;
      const len = Math.hypot(nx, ny, nz);
      nrm[k * 3] = nx / len; nrm[k * 3 + 1] = ny / len; nrm[k * 3 + 2] = nz / len;
    }
  const g = new THREE.BufferGeometry();
  g.setAttribute('position', new THREE.BufferAttribute(pos, 3));
  g.setAttribute('uv', new THREE.BufferAttribute(uv, 2));
  g.setAttribute('normal', new THREE.BufferAttribute(nrm, 3));
  g.setIndex(terrainIndex);
  const t = texLoader.load(`${BASE}sat/${ch.cx}_${ch.cz}.webp`);
  t.colorSpace = THREE.SRGBColorSpace;
  t.anisotropy = 8;
  const mesh = new THREE.Mesh(g, new THREE.MeshLambertMaterial({ map: t }));
  scene.add(mesh);
  setFlag(ch, 255);
  return mesh;
}

function dropTerrain(ch) {
  if (!ch.terrain) return;
  scene.remove(ch.terrain);
  ch.terrain.geometry.dispose();
  ch.terrain.material.map.dispose();
  ch.terrain.material.dispose();
  ch.terrain = null;
  setFlag(ch, 0);
}

function setFlag(ch, v) {
  nearFlags.image.data[ch.cz * NCH + ch.cx] = v;
  nearFlags.needsUpdate = true;
}

function buildFarTerrain() {
  const n = W.dem.n, cells = 256, k = n / cells, nv = cells + 1, size = W.size;
  const pos = new Float32Array(nv * nv * 3), uv = new Float32Array(nv * nv * 2), idx = new Uint32Array(cells * cells * 6);
  for (let iz = 0; iz <= cells; iz++)
    for (let ix = 0; ix <= cells; ix++) {
      const p = iz * nv + ix, X = ix * k * STEP, Z = iz * k * STEP;
      pos[p * 3] = X; pos[p * 3 + 1] = H(ix * k, iz * k) - 0.3; pos[p * 3 + 2] = -Z;
      uv[p * 2] = X / size; uv[p * 2 + 1] = Z / size;
    }
  let q = 0;
  for (let iz = 0; iz < cells; iz++)
    for (let ix = 0; ix < cells; ix++) {
      const a = iz * nv + ix, b = a + 1, c = a + nv, d = c + 1;
      idx[q++] = a; idx[q++] = b; idx[q++] = c; idx[q++] = b; idx[q++] = d; idx[q++] = c;
    }
  const g = new THREE.BufferGeometry();
  g.setAttribute('position', new THREE.BufferAttribute(pos, 3));
  g.setAttribute('uv', new THREE.BufferAttribute(uv, 2));
  g.setIndex(new THREE.BufferAttribute(idx, 1));
  g.computeVertexNormals();
  const t = texLoader.load(BASE + 'sat_overview.webp');
  t.colorSpace = THREE.SRGBColorSpace;
  t.anisotropy = 8;
  nearFlags = new THREE.DataTexture(new Uint8Array(NCH * NCH), NCH, NCH, THREE.RedFormat);
  nearFlags.magFilter = nearFlags.minFilter = THREE.NearestFilter;
  nearFlags.needsUpdate = true;
  const mat = new THREE.MeshLambertMaterial({ map: t });
  // там, где уже лежит подробный рельеф чанка, дальний не рисуем
  mat.onBeforeCompile = sh => {
    sh.uniforms.uNear = { value: nearFlags };
    sh.uniforms.uMap = { value: NCH * CH };
    sh.vertexShader = sh.vertexShader
      .replace('#include <common>', '#include <common>\nvarying vec2 vWXZ;')
      .replace('#include <begin_vertex>', '#include <begin_vertex>\nvWXZ = (modelMatrix * vec4(position, 1.0)).xz;');
    sh.fragmentShader = sh.fragmentShader
      .replace('#include <common>', '#include <common>\nvarying vec2 vWXZ;\nuniform sampler2D uNear;\nuniform float uMap;')
      .replace('void main() {', 'void main() {\n  if (texture2D(uNear, vec2(vWXZ.x, -vWXZ.y) / uMap).r > 0.5) discard;');
  };
  farMesh = new THREE.Mesh(g, mat);
  scene.add(farMesh);

  const sea = new THREE.Mesh(new THREE.PlaneGeometry(size + 40000, size + 40000),
    new THREE.MeshLambertMaterial({ color: 0x2b5d7a, transparent: true, opacity: 0.88 }));
  sea.rotation.x = -Math.PI / 2;
  sea.position.set(size / 2, 0, -size / 2);
  scene.add(sea);
}

// ---------------- дороги по рельефу ----------------
// Вершина при разрезании: [X мира, Z мира (Three.js), своя высота модели, u, v, u1, v1]
const VA = 7;
function lerpV(a, b, t) {
  const r = new Array(VA);
  for (let i = 0; i < VA; i++) r[i] = a[i] + (b[i] - a[i]) * t;
  return r;
}
// Делит выпуклый многоугольник линией f(p) = k на части f <= k и f >= k
function splitPoly(poly, f, k) {
  const lo = [], hi = [];
  for (let i = 0; i < poly.length; i++) {
    const a = poly[i], b = poly[(i + 1) % poly.length];
    const fa = f(a) - k, fb = f(b) - k;
    if (fa <= 0) lo.push(a);
    if (fa >= 0) hi.push(a);
    if ((fa < 0 && fb > 0) || (fa > 0 && fb < 0)) {
      const p = lerpV(a, b, fa / (fa - fb));
      lo.push(p); hi.push(p);
    }
  }
  return [lo, hi];
}
// Режет треугольник по линиям сетки рельефа (x = i, z = j, x + z = k в клетках), как треугольники рельефа
const GRID_F = [p => p[0] / STEP, p => -p[1] / STEP, p => (p[0] - p[1]) / STEP];
function clipToGrid(tri) {
  let polys = [tri];
  for (const f of GRID_F) {
    const next = [];
    for (let poly of polys) {
      let mn = Infinity, mx = -Infinity;
      for (const p of poly) { const v = f(p); if (v < mn) mn = v; if (v > mx) mx = v; }
      for (let k = Math.floor(mn) + 1; k < mx; k++) {
        if (k <= mn) continue;
        const [lo, hi] = splitPoly(poly, f, k);
        if (lo.length >= 3) next.push(lo);
        poly = hi;
        if (poly.length < 3) break;
      }
      if (poly.length >= 3) next.push(poly);
    }
    polys = next;
  }
  return polys;
}

function conformed(mod, mats) {
  const raw = mod.raw[0], nv = raw.pos.length / 3, n = mats.length / 16;
  const m = new THREE.Matrix4(), v = new THREE.Vector3();
  const lift = mod.k === 'decal' ? 0.06 : 0.03;
  const P = [], U = [], U1 = [], groups = [];
  const wv = new Array(nv);
  const sec = mod.l[0].sec;
  const perSec = sec.map(() => []);
  for (let k = 0; k < n; k++) {
    m.fromArray(mats, k * 16);
    for (let i = 0; i < nv; i++) {
      v.set(raw.pos[i * 3], raw.pos[i * 3 + 1], raw.pos[i * 3 + 2]).applyMatrix4(m);
      wv[i] = [v.x, v.z, raw.pos[i * 3 + 1], raw.uv[i * 2], raw.uv[i * 2 + 1], raw.uv1[i * 2], raw.uv1[i * 2 + 1]];
    }
    sec.forEach((s, si) => {
      for (let j = s.first; j < s.first + s.count; j += 3) {
        const polys = clipToGrid([wv[raw.idx[j]], wv[raw.idx[j + 1]], wv[raw.idx[j + 2]]]);
        for (const poly of polys)
          for (let t = 1; t < poly.length - 1; t++) perSec[si].push(poly[0], poly[t], poly[t + 1]);
      }
    });
  }
  let o = 0;
  perSec.forEach((verts, si) => {
    for (const p of verts) {
      P.push(p[0], groundY(p[0], -p[1]) + p[2] + lift, p[1]);
      U.push(p[3], p[4]); U1.push(p[5], p[6]);
    }
    groups.push([o, verts.length, si]);
    o += verts.length;
  });
  const g = new THREE.BufferGeometry();
  g.setAttribute('position', new THREE.BufferAttribute(new Float32Array(P), 3));
  g.setAttribute('uv', new THREE.BufferAttribute(new Float32Array(U), 2));
  g.setAttribute('uvB', new THREE.BufferAttribute(new Float32Array(U1), 2));
  for (const [start, count, si] of groups) if (count) g.addGroup(start, count, si);
  g.computeVertexNormals();
  const mesh = new THREE.Mesh(g, mod.mats[0]);
  mesh.renderOrder = mod.k === 'decal' ? 2 : 1;
  return mesh;
}

async function buildRoads(ch) {
  ch.roadsBusy = true;
  const ids = [...ch.models.keys()].filter(id => MODELS[id].k === 'road' || MODELS[id].k === 'decal');
  const mods = await Promise.all(ids.map(ensureModel));
  ch.roadsBusy = false;
  if (!chunks.has(ch.key) || ch.dist > prof.road) return;
  ch.roads = mods.filter(m => m.ready).map(m => { m.lastUsed = performance.now(); return conformed(m, ch.models.get(m.id)); });
  ch.roads.forEach(r => scene.add(r));
}

function dropRoads(ch) {
  if (!ch.roads) return;
  for (const r of ch.roads) { scene.remove(r); r.geometry.dispose(); }
  ch.roads = null;
}

// ---------------- раскладка инстансов по LOD ----------------
function lodFor(mod, d) {
  if (mod.k === 'road' || mod.k === 'decal') return -1;
  if (mod.k === 'other' && mod.radius !== undefined) {
    if (mod.radius < 2.5 && d >= prof.prop[0]) return -1;
    if (mod.radius < 6.0 && d >= prof.prop[1]) return -1;
  }
  const lim = mod.k === 'tree' ? prof.tree : mod.k === 'bush' ? prof.bush : prof.other;
  let l = lim.findIndex(v => d < v);
  if (l < 0) return -1;
  while (l > 0 && !mod.l[l]) l--;
  return l;
}

// Отсечение чанков по расширенной пирамиде видимости: поворот камеры меньше CULL_TURN не требует пересборки
const CULL_TURN = Math.cos(THREE.MathUtils.degToRad(12));
const cullCam = new THREE.PerspectiveCamera();
const frustum = new THREE.Frustum(), box = new THREE.Box3();
const cullDir = new THREE.Vector3(), camDir = new THREE.Vector3(), rebuildPos = new THREE.Vector3(1e9, 0, 0);
const SPLIT = 500;              // ближе этого LOD выбирается по каждому объекту, а не по чанку

function chunkBox(ch) {
  if (ch.hMin === undefined) {
    const N = CH / STEP;
    let lo = Infinity, hi = -Infinity;
    for (let iz = ch.cz * N; iz <= ch.cz * N + N; iz += 2)
      for (let ix = ch.cx * N; ix <= ch.cx * N + N; ix += 2) { const h = H(ix, iz); lo = Math.min(lo, h); hi = Math.max(hi, h); }
    ch.hMin = Math.min(lo, 0) - 10; ch.hMax = hi + 70;
  }
  const m = 40;
  box.min.set(ch.cx * CH - m, ch.hMin, -(ch.cz + 1) * CH - m);
  box.max.set((ch.cx + 1) * CH + m, ch.hMax, -ch.cz * CH + m);
  return box;
}

let instCount = 0;
function rebuildInstances() {
  dirty = false;
  cullCam.copy(camera);
  cullCam.fov = Math.min(150, camera.fov + 36);
  cullCam.aspect = camera.aspect * 1.15;
  cullCam.updateProjectionMatrix();
  cullCam.updateMatrixWorld();
  frustum.setFromProjectionMatrix(new THREE.Matrix4().multiplyMatrices(cullCam.projectionMatrix, cullCam.matrixWorldInverse));
  camera.getWorldDirection(cullDir);
  const X = camera.position.x, Z = -camera.position.z;
  const above = Math.max(0, camera.position.y - groundY(X, Z));

  const lists = new Map();      // id → [[массивы для LOD0], [LOD1], [LOD2]]
  const add = (id, l, arr) => {
    let e = lists.get(id);
    if (!e) lists.set(id, e = [[], [], []]);
    e[l].push(arr);
  };
  const cy = camera.position.y, cz = camera.position.z, sph = new THREE.Sphere(new THREE.Vector3(), 30);
  for (const ch of chunks.values()) {
    if (!ch.models) continue;
    if (ch.dist > 60 && !frustum.intersectsBox(chunkBox(ch))) continue;
    const d = Math.hypot(ch.dist, above);
    if (d < SPLIT) {
      // вблизи LOD и видимость считаются для каждого объекта
      for (const [id, arr] of ch.models) {
        const mod = MODELS[id];
        if (lodFor(mod, 0) < 0) continue;
        const out = [null, null, null], fill = [0, 0, 0];
        for (let o = 0; o < arr.length; o += 16) {
          const x = arr[o + 12], y = arr[o + 13], z = arr[o + 14];
          const di = Math.hypot(x - X, y - cy, z - cz);
          if (di > 30) {
            sph.center.set(x, y + 8, z);
            if (!frustum.intersectsSphere(sph)) continue;
          }
          const l = lodFor(mod, di);
          if (l < 0) continue;
          if (!out[l]) out[l] = new Float32Array(arr.length);
          out[l].set(arr.subarray(o, o + 16), fill[l]);
          fill[l] += 16;
        }
        for (let l = 0; l < 3; l++) if (fill[l]) add(id, l, out[l].subarray(0, fill[l]));
      }
      continue;
    }
    for (const [id, arr] of ch.models) {
      const l = lodFor(MODELS[id], d);
      if (l >= 0) add(id, l, arr);
    }
  }
  rebuildPos.copy(camera.position);
  applyInstances(lists);
}

function applyInstances(lists) {
  instCount = 0;
  const now = performance.now();
  for (let id = 0; id < MODELS.length; id++) {
    const mod = MODELS[id], e = lists.get(id);
    if (!e) {
      if (mod.ready) for (const im of mod.im) if (im) { im.count = 0; im.visible = false; }
      continue;
    }
    if (!mod.ready) { ensureModel(id).then(() => { dirty = true; }); continue; }
    mod.lastUsed = now;
    for (let l = 0; l < 3; l++) {
      const n = e[l].reduce((s, a) => s + a.length / 16, 0);
      let im = mod.im[l];
      if (!n) { if (im) { im.count = 0; im.visible = false; } continue; }
      if (!im || im.instanceMatrix.count < n) {
        if (im) { scene.remove(im); im.dispose(); }
        im = new THREE.InstancedMesh(mod.geo[l], mod.mats[l], Math.ceil(n * 1.5) + 8);
        im.instanceMatrix.setUsage(THREE.DynamicDrawUsage);
        im.frustumCulled = false;
        scene.add(im);
        mod.im[l] = im;
      }
      let o = 0;
      for (const a of e[l]) { im.instanceMatrix.array.set(a, o); o += a.length; }
      im.count = n;
      im.visible = true;
      im.instanceMatrix.clearUpdateRanges();
      im.instanceMatrix.addUpdateRange(0, n * 16);
      im.instanceMatrix.needsUpdate = true;
      instCount += n;
    }
  }
}

// ---------------- обновление вокруг камеры ----------------
let lastX = -1e9, lastZ = -1e9;
function updateChunks(force) {
  const X = camera.position.x, Z = -camera.position.z;
  if (!force && Math.hypot(X - lastX, Z - lastZ) < 40) return;
  lastX = X; lastZ = Z;
  const R = loadRadius(), span = Math.ceil(R / CH) + 1;
  const ccx = Math.floor(X / CH), ccz = Math.floor(Z / CH);
  const want = [];
  for (let cz = Math.max(0, ccz - span); cz <= Math.min(NCH - 1, ccz + span); cz++)
    for (let cx = Math.max(0, ccx - span); cx <= Math.min(NCH - 1, ccx + span); cx++) {
      const d = chunkDist(cx, cz, X, Z);
      if (d <= R) want.push([d, cx, cz]);
    }
  want.sort((a, b) => a[0] - b[0]);
  for (const [d, cx, cz] of want) {
    const key = cx + '_' + cz;
    let ch = chunks.get(key);
    if (!ch) {
      ch = { key, cx, cz, dist: d, models: null, terrain: null, roads: null };
      chunks.set(key, ch);
      if (W.counts[cz][cx] > 0) {
        limited(async () => {
          if (!chunks.has(key)) return;
          const buf = await (await fetchOK(`${BASE}chunks/${cx}_${cz}.bin`)).arrayBuffer();
          if (!chunks.has(key)) return;
          ch.models = parseChunk(buf, cx, cz);
          if (ch.dist < prof.road && !ch.roads && !ch.roadsBusy) buildRoads(ch);
          dirty = true;
        });
      } else {
        ch.models = new Map();
      }
    }
  }
  for (const ch of chunks.values()) {
    const d = chunkDist(ch.cx, ch.cz, X, Z);
    ch.dist = d;
    if (d > R + 300) {
      dropTerrain(ch); dropRoads(ch);
      chunks.delete(ch.key);
      continue;
    }
    if (d < prof.terrain && !ch.terrain) ch.terrain = nearTerrain(ch);
    else if (d > prof.terrain + 200) dropTerrain(ch);
    if (ch.models && d < prof.road && !ch.roads && !ch.roadsBusy) buildRoads(ch);
    else if (d > prof.road + 200) dropRoads(ch);
  }
  dirty = true;
}

function releaseUnused() {
  const now = performance.now();
  for (const mod of MODELS) {
    if (!mod.ready || now - mod.lastUsed < 60000) continue;
    if (mod.im.some(im => im && im.count > 0)) continue;
    let inRoads = false;
    for (const ch of chunks.values()) if (ch.roads && ch.models && ch.models.has(mod.id)) { inRoads = true; break; }
    if (!inRoads) disposeModel(mod);
  }
}

// ---------------- интерфейс ----------------
function grid(v) { return String(Math.floor(v / 100)).padStart(3, '0'); }
function showCoords() {
  const X = camera.position.x, Z = -camera.position.z;
  coordEl.textContent = `X ${Math.round(X)}  Y ${Math.round(Z)}  ·  ${grid(X)} ${grid(Z)}  ·  высота ${Math.round(camera.position.y - groundY(X, Z))} м`;
}
function goTo(X, Z, h = 400) {
  camera.position.set(X, groundY(X, Z) + h, -Z);
  clampCamera();
  look.yaw = 0; look.pitch = -Math.PI / 2 + 0.02;
  applyLook();
  updateChunks(true);
}
const PLACE_KIND = {
  Capital: 'Крупный город', City: 'Город', Village: 'Деревня', Local: 'Местность', Hill: 'Высота',
  Camp: 'Лагерь', Marine: 'Залив', Ruin: 'Руины', RailroadStation: 'Станция', LocalOffice: 'Сельсовет',
};
const normPlace = (s) => String(s || '').toLowerCase().replace(/ё/g, 'е').trim();
function gotoHits(q) {
  const n = normPlace(q);
  const places = (MAP_DATA && MAP_DATA.places) || [];
  if (!n) return [];
  return places.filter((p) => normPlace(p.name).includes(n) || normPlace(p.aka).includes(n))
    .sort((a, b) => {
      const as = normPlace(a.name).startsWith(n) || normPlace(a.aka).startsWith(n) ? 0 : 1;
      const bs = normPlace(b.name).startsWith(n) || normPlace(b.aka).startsWith(n) ? 0 : 1;
      return as - bs || a.name.localeCompare(b.name, 'ru');
    }).slice(0, 12);
}
function lootHits3(q) {
  const n = normPlace(q);
  const cat = window.DZ_LOOT_CATALOG;
  if (!cat || !cat.items || n.length < 2 || !MAP_DATA) return [];
  return cat.items.filter((it) => normPlace(it.n).includes(n) || normPlace(it.id).includes(n))
    .sort((a, b) => (normPlace(a.n).startsWith(n) ? 0 : 1) - (normPlace(b.n).startsWith(n) ? 0 : 1) || a.n.localeCompare(b.n, 'ru'))
    .slice(0, 8);
}
function itemSpawnsIn3(proto, it) {
  if (!it.u.some((u) => proto.usage.includes(u))) return false;
  if (proto.cats.length && !proto.cats.includes(it.c)) return false;
  return true;
}
function lootBuildings3(it) {
  if (!MAP_DATA || !MAP_DATA.loot || !MAP_DATA.lootProtos) return [];
  const ok = new Set();
  MAP_DATA.lootProtos.forEach((p, i) => { if (itemSpawnsIn3(p, it)) ok.add(i); });
  return MAP_DATA.loot.filter((at) => ok.has(at[2]));
}
let lootHiPts = null;
let lootHiPins = [];
function clearLootHi3(forget) {
  if (lootHiPts) {
    scene.remove(lootHiPts);
    lootHiPts.geometry.dispose();
    lootHiPts.material.dispose();
    lootHiPts = null;
  }
  for (const pin of lootHiPins) pin.el.remove();
  lootHiPins = [];
  if (forget) { F.lootHi = ''; saveUIState(); }
}
function highlightLoot3(it, move) {
  if (!it || !MAP_DATA) return;
  clearLootHi3(false);
  const pts = lootBuildings3(it);
  const pos = [];
  for (const at of pts) pos.push(at[0], groundY(at[0], at[1]) + 10, -at[1]);
  const g = new THREE.BufferGeometry();
  g.setAttribute('position', new THREE.Float32BufferAttribute(pos, 3));
  lootHiPts = new THREE.Points(g, new THREE.PointsMaterial({
    color: 0xffb347, size: 16, sizeAttenuation: false, depthTest: false, transparent: true, opacity: 0.95,
  }));
  lootHiPts.renderOrder = 8;
  lootHiPts.frustumCulled = false;
  scene.add(lootHiPts);
  for (const at of pts) {
    const el = document.createElement('div');
    el.className = 'm-pin m-loot m-loot-hi';
    el.textContent = '●';
    el.style.display = 'none';
    markerLayer.appendChild(el);
    lootHiPins.push({ x: at[0], y: groundY(at[0], at[1]) + 14, z: -at[1], el, maxD: 60000 });
  }
  F.lootHi = it.id;
  saveUIState();
  $('goto-results').classList.remove('on');
  if (move && pts.length) goTo(pts[0][0], pts[0][1], 700);
  if (move) toast(pts.length ? `${it.n}: подсвечено зданий ${pts.length}` : `${it.n}: на этой карте не появляется`);
}
function restoreLootHi3() {
  if (!F.lootHi || !window.DZ_LOOT_CATALOG) return;
  const it = DZ_LOOT_CATALOG.items.find((x) => x.id === F.lootHi);
  if (it) highlightLoot3(it, false);
}
function renderGotoResults(q) {
  const box = $('goto-results');
  const hits = gotoHits(q);
  const loot = lootHits3(q);
  const friends = window.DZPeerBar ? DZPeerBar.hits(q) : [];
  box.innerHTML = '';
  if (!normPlace(q)) { box.classList.remove('on'); return hits; }
  if (!hits.length && !loot.length && !friends.length) box.innerHTML = '<div><small>Ничего не найдено</small></div>';
  const rows = [];
  friends.forEach((p) => rows.push({ label: `👤 ${p.n}`, kind: p.off ? 'друг · не в сети' : 'друг · в сети', peer: p.n }));
  hits.forEach((p) => rows.push({ label: p.name, kind: PLACE_KIND[p.type] || p.type || '', place: p }));
  loot.forEach((it) => rows.push({ label: it.n, kind: 'лут · ' + lootBuildings3(it).length + ' зд.', loot: it }));
  rows.forEach((r, i) => {
    const row = document.createElement('div');
    if (i === 0) row.className = 'sel';
    row.innerHTML = '<span></span><small></small>';
    row.firstChild.textContent = r.label;   // ник приходит из общей таблицы: только текстом
    row.lastChild.textContent = r.kind;
    row.addEventListener('mousedown', (e) => {
      e.preventDefault();
      if (r.peer) DZPeerBar.show(r.peer);
      else if (r.loot) highlightLoot3(r.loot, true);
      else { clearLootHi3(true); goTo(r.place.x, r.place.z); }
      box.classList.remove('on');
      $('goto').value = r.label;
    });
    box.appendChild(row);
  });
  box.classList.add('on');
  return rows;
}
$('goto').addEventListener('input', (e) => renderGotoResults(e.target.value));
$('goto').addEventListener('blur', () => setTimeout(() => $('goto-results').classList.remove('on'), 120));
$('goto').addEventListener('keydown', e => {
  if (e.key !== 'Enter') return;
  const nums = e.target.value.match(/\d+(\.\d+)?/g);
  if (nums && nums.length >= 2 && /^\s*[\d\s.,;:/x×-]+$/i.test(e.target.value)) {
    let [a, b] = nums.map(Number);
    if (nums[0].length <= 3 && nums[1].length <= 3 && a < 200 && b < 200) { a *= 100; b *= 100; }
    goTo(a, b);
    $('goto-results').classList.remove('on');
    e.target.blur();
    return;
  }
  const rows = renderGotoResults(e.target.value);
  const hit = rows[0];
  if (!hit) return;
  if (hit.peer) DZPeerBar.show(hit.peer);
  else if (hit.loot) highlightLoot3(hit.loot, true);
  else { clearLootHi3(true); goTo(hit.place.x, hit.place.z); }
  $('goto-results').classList.remove('on');
  e.target.blur();
});
$('goto').addEventListener('keydown', (e) => {
  if (e.key === 'Escape') { e.target.value = ''; $('goto-results').classList.remove('on'); clearLootHi3(true); }
});
$('quality').value = localStorage.getItem('dz3d.quality') || 'medium';
$('quality').addEventListener('change', e => {
  localStorage.setItem('dz3d.quality', e.target.value);
  prof = PROFILES[e.target.value];
  scene.fog.near = shared.fogNear.value = prof.fog[0];
  scene.fog.far = shared.fogFar.value = prof.fog[1];
  updateChunks(true);
});
$('vTop').onclick = () => { camera.position.y = groundY(camera.position.x, -camera.position.z) + 500; look.pitch = -Math.PI / 2 + 0.02; applyLook(); };
$('vBack').onclick = () => { location.href = `index.html#${KEY}/7/${Math.round(camera.position.x)}/${Math.round(-camera.position.z)}`; };

function saveHash() {
  const p = camera.position;
  history.replaceState(null, '', `${location.pathname}${location.search}#${Math.round(p.x)},${Math.round(-p.z)},${Math.round(p.y)},${look.yaw.toFixed(2)},${look.pitch.toFixed(2)}`);
}

function readHash() {
  const h = location.hash.slice(1).split(',').map(Number);
  if (h.length >= 5 && h.every(Number.isFinite)) {
    camera.position.set(h[0], h[2], -h[1]);
    clampCamera();
    look.yaw = h[3]; look.pitch = h[4];
    applyLook();
    updateChunks(true);
  } else if (h.length >= 2 && Number.isFinite(h[0]) && Number.isFinite(h[1])) {
    goTo(h[0], h[1]);
  } else return false;
  return true;
}

// ---------------- съёмка 2D-тайлов сверху ----------------
// Блок 4×4 тайла самого подробного уровня (128 м, 256 px) снимается ортокамерой и режется на тайлы,
// которые уходят на сервер tools\render_2d.py.
let texDone = 0, texTotal = 0;
THREE.DefaultLoadingManager.onStart = THREE.DefaultLoadingManager.onProgress = (u, l, t) => { texDone = l; texTotal = t; };

async function prepareBlock(xa, za, xb, zb) {
  const want = new Set();
  for (let cz = Math.max(0, Math.floor(za / CH)); cz <= Math.min(NCH - 1, Math.floor(zb / CH)); cz++)
    for (let cx = Math.max(0, Math.floor(xa / CH)); cx <= Math.min(NCH - 1, Math.floor(xb / CH)); cx++) want.add(cx + '_' + cz);
  for (const ch of [...chunks.values()])
    if (!want.has(ch.key)) { dropTerrain(ch); dropRoads(ch); chunks.delete(ch.key); }
  const jobs = [];
  for (const key of want) {
    let ch = chunks.get(key);
    if (!ch) {
      const [cx, cz] = key.split('_').map(Number);
      ch = { key, cx, cz, dist: 0, models: null, terrain: null, roads: null };
      chunks.set(key, ch);
      if (W.counts[cz][cx] > 0)
        jobs.push(limited(async () => { ch.models = parseChunk(await (await fetchOK(`${BASE}chunks/${cx}_${cz}.bin`)).arrayBuffer(), cx, cz); }));
      else ch.models = new Map();
    }
    if (!ch.terrain) ch.terrain = nearTerrain(ch);
  }
  await Promise.all(jobs);
  await Promise.all([...want].map(k => { const ch = chunks.get(k); return ch.roads || ch.roadsBusy ? null : buildRoads(ch); }));
  const lists = new Map();
  for (const ch of chunks.values())
    for (const [id, arr] of ch.models) {
      const mod = MODELS[id];
      if (mod.k === 'road' || mod.k === 'decal') continue;
      let e = lists.get(id);
      if (!e) lists.set(id, e = [[], [], []]);
      e[RENDER_LOD && mod.l[RENDER_LOD] ? RENDER_LOD : 0].push(arr);
    }
  await Promise.all([...lists.keys()].map(ensureModel));
  applyInstances(lists);
  while (texDone < texTotal || active || queue.length) await sleep(40);
  await sleep(20);
}

const RENDER_LOD = +(qs.get('lod') || 0);
async function renderTiles() {
  const T = 4, TM = 128, BLK = T * TM, PX = 256 * T;
  const nb = Math.ceil(W.size / BLK), nt = Math.ceil(W.size / TM);
  const only = qs.get('only') && qs.get('only').split(',').map(Number);
  renderer.setPixelRatio(1);
  renderer.setSize(PX, PX, false);
  scene.fog = null;
  shared.fogNear.value = 1e8; shared.fogFar.value = 2e8;
  farMesh.visible = false;
  const ortho = new THREE.OrthographicCamera(-BLK / 2, BLK / 2, BLK / 2, -BLK / 2, 1, 4000);
  ortho.up.set(0, 0, -1);
  const have = new Set(await (await fetch('/render/have')).json());
  const cut = document.createElement('canvas');
  cut.width = cut.height = 256;
  const g2 = cut.getContext('2d');
  const t0 = performance.now();
  let done = 0;
  for (let by = 0; by < nb; by++)
    for (let bx = 0; bx < nb; bx++) {
      const list = [];
      for (let j = 0; j < T; j++)
        for (let i = 0; i < T; i++) {
          const x = bx * T + i, y = by * T + j;
          if (x < nt && y < nt && !have.has(`${x}_${y}`)) list.push([i, j, x, y]);
        }
      done++;
      if (only && (bx !== only[0] || by !== only[1])) continue;
      if (only) list.length = 0, list.push(...[0, 1, 2, 3].flatMap(j => [0, 1, 2, 3].map(i => [i, j, bx * T + i, by * T + j])));
      if (!list.length) continue;
      const X0 = bx * BLK, Z1 = W.size - by * BLK;
      await prepareBlock(X0 - 40, Z1 - BLK - 40, X0 + BLK + 40, Z1 + 40);
      ortho.position.set(X0 + BLK / 2, 3000, -(Z1 - BLK / 2));
      ortho.lookAt(X0 + BLK / 2, 0, -(Z1 - BLK / 2));
      renderer.render(scene, ortho);
      for (const [i, j, x, y] of list) {
        g2.drawImage(canvas, i * 256, j * 256, 256, 256, 0, 0, 256, 256);
        const blob = await new Promise(r => cut.toBlob(r, 'image/webp', 0.86));
        for (let k = 1; ; k++) {
          try { await fetch(`/render/tile/7/${x}/${y}`, { method: 'POST', body: blob }); break; } catch (e) { if (k >= 5) throw e; await sleep(400 * k); }
        }
      }
      if (done % 10 === 0) releaseUnused();
      const left = (performance.now() - t0) / done * (nb * nb - done) / 60000;
      fetch('/render/log', { method: 'POST', body: `блок ${done}/${nb * nb}, осталось ~${left.toFixed(0)} мин` });
    }
  await fetch('/render/done', { method: 'POST' });
}

// ---------------- метки, сетка, тиры и фильтры (синхронизированы с 2D-картой) ----------------
const USAGE = {
  Military: ['Военные', '#ff4d4d'], Police: ['Полиция', '#4d8dff'], Medic: ['Медицина', '#ff7ab8'],
  Firefighter: ['Пожарные', '#ff9533'], Prison: ['Тюрьма', '#b0b0b0'], Hunting: ['Охота', '#46c878'],
  Industrial: ['Промзона', '#d8b24a'], Farm: ['Фермы', '#a8dc5a'], School: ['Школы', '#b08cff'],
  Office: ['Офисы', '#5ad6dc'], Town: ['Город', '#f2ead2'], Village: ['Деревня', '#cbb88f'],
  Coast: ['Побережье', '#6cc0ff'], Lunapark: ['Парк аттракционов', '#ff5ad7'],
  Historical: ['Исторические', '#d79e6e'], ContaminatedArea: ['Заражённая зона', '#c4ff3a'],
  SeasonalEvent: ['Праздничные', '#ffffff'],
};
const USAGE_SECTIONS = [
  ['Военные и силовые', ['Military', 'Police', 'Prison', 'Firefighter']],
  ['Медицина', ['Medic']],
  ['Жилые и гражданские', ['Town', 'Village', 'Office', 'School']],
  ['Промышленность и фермы', ['Industrial', 'Farm']],
  ['Природа и побережье', ['Hunting', 'Coast']],
  ['Особые места', ['Historical', 'Lunapark', 'ContaminatedArea', 'SeasonalEvent']],
];
const CATS = {
  weapons: 'Оружие', clothes: 'Одежда', food: 'Еда', tools: 'Инструменты',
  containers: 'Сумки и ёмкости', explosives: 'Взрывчатка', books: 'Книги', lootdispatch: 'Прочее',
};
const EV_META = {
  VehicleCivilianSedan: ['Седан Olga 24', '🚗', 'veh'], VehicleSedan02: ['Sarka 120', '🚗', 'veh'],
  VehicleHatchback02: ['Gunter 2', '🚗', 'veh'], VehicleOffroadHatchback: ['Ada 4x4', '🚙', 'veh'],
  VehicleOffroad02: ['M1025 (Хамви)', '🚙', 'veh'], VehicleTruck01: ['Грузовик M3S', '🚚', 'veh'],
  VehicleTransitBus: ['Автобус', '🚌', 'veh'], VehicleMotorbike: ['Мотоцикл', '🏍', 'veh'],
  VehicleBoat: ['Лодка', '⛵', 'veh'], VehicleOffroad: ['Внедорожник', '🚙', 'veh'],
  VehicleMilitaryBoat: ['Военный катер', '🚤', 'veh'],
  StaticAmbulance: ['Скорая помощь', '🚑', 'static'], StaticBoatFishing: ['Рыбацкая лодка', '🎣', 'static'],
  StaticBoatMilitary: ['Военная лодка', '⚓', 'static'], StaticContainerLocked: ['Запертый контейнер', '🔒', 'static'],
  StaticScientist: ['Лагерь учёных', '🔬', 'static'],
  StaticHeliCrash: ['Крушение вертолёта', '🚁', 'static'], StaticPoliceCar: ['Полицейская машина', '🚓', 'static'],
  StaticPoliceSituation: ['Полицейский кордон', '🚨', 'static'], StaticMilitaryConvoy: ['Военный конвой', '🪖', 'static'],
  StaticTrain: ['Поезд', '🚂', 'static'], StaticAirplaneCrate: ['Груз самолёта', '📦', 'static'],
  StaticContaminatedArea: ['Заражённая зона (динамическая)', '☣', 'static'],
  StaticSantaCrash: ['Сани Санты', '🎅', 'static'], StaticChristmasTree: ['Ёлка', '🎄', 'static'],
  StaticHeliCrashBig: ['Крушение большого вертолёта', '🚁', 'static'],
  StaticWaterTruck: ['Водовоз', '🚛', 'static'], ItemBricks: ['Кирпичи', '🧱', 'static'],
  StaticBonfire: ['Костёр', '🔥', 'static'], ItemPlanks: ['Доски', '🪵', 'static'], Loot: ['Лут', '🎒', 'static'],
  InfectedVillage: ['Заражённые: деревня', '🧟', 'inf'], InfectedSolitude: ['Заражённые: одиночки', '🧟', 'inf'],
  InfectedArmy: ['Заражённые: военные', '🧟', 'inf'], InfectedCity: ['Заражённые: город', '🧟', 'inf'],
  InfectedMedic: ['Заражённые: медики', '🧟', 'inf'], InfectedPolice: ['Заражённые: полиция', '🧟', 'inf'],
  InfectedFirefighter: ['Заражённые: пожарные', '🧟', 'inf'], InfectedPrisoner: ['Заражённые: заключённые', '🧟', 'inf'],
  AnimalDeer: ['Олени', '🦌', 'ani'], AnimalCow: ['Коровы', '🐄', 'ani'], AnimalSheep: ['Овцы', '🐑', 'ani'],
  AnimalRoeDeer: ['Косули', '🦌', 'ani'], AnimalWolf: ['Волки', '🐺', 'ani'], AnimalWildBoar: ['Кабаны', '🐗', 'ani'],
  AnimalGoat: ['Козы', '🐐', 'ani'], AnimalPig: ['Свиньи', '🐖', 'ani'], AnimalBear: ['Медведи', '🐻', 'ani'],
};
const EVENT_GROUPS = { veh: 'Транспорт', static: 'События', inf: 'Заражённые', ani: 'Животные', other: 'Прочее' };
const TERRITORY = {
  wolf: ['Волки', '#ff5d5d'], bear: ['Медведи', '#b07a3c'], zombie: ['Заражённые', '#9ccf3a'],
  red_deer: ['Олени', '#d9a066'], roe_deer: ['Косули', '#e6c08a'], wild_boar: ['Кабаны', '#a0705a'],
  wildboar: ['Кабаны (2)', '#a0705a'], hare: ['Зайцы', '#cfcfcf'], hen: ['Куры', '#ffe08a'],
  cattle: ['Коровы', '#f0f0f0'], domestic_animals: ['Домашние животные', '#e0d0b0'], pig: ['Свиньи', '#ffb0c0'],
  sheep_goat: ['Овцы и козы', '#f5f5dc'], fox: ['Лисы', '#ff8c3a'], reindeer: ['Северные олени', '#c8b8a0'],
  goat: ['Козы', '#e8e0c8'], sheep: ['Овцы', '#f5f5dc'], mouflon: ['Муфлоны', '#b8946a'],
  monitor: ['Вараны', '#8fa86a'], dobermann_shepherd: ['Собаки', '#8a6f5a'],
};

let MAP_DATA = null, grid3D = null, tiersMesh = null, zoneFill = null, zoneLine = null;
const markerLayer = $('markers'), layersBox = $('layers-box'), lootBox = $('loot-box');
function loadUIState() {
  try { return JSON.parse(localStorage.getItem('dzmap.ui')) || {}; } catch { return {}; }
}
const ui0 = loadUIState();
const F = {
  places: ui0.places !== undefined ? !!ui0.places : true,
  grid: ui0.grid !== undefined ? !!ui0.grid : true,
  tiers: !!ui0.tiers,
  tiersOpacity: ui0.tiersOpacity || 70,
  marks: !!ui0.marks,
  events: new Set(ui0.events || []),
  zones: new Set(ui0.zones || []),
  usages: new Set(ui0.usages || []),
  cats: new Set(ui0.cats || []),
  folded: Array.isArray(ui0.folded) ? ui0.folded.slice() : [],
  lootHi: ui0.lootHi || '',
};
function saveUIState() {
  try {
    const cur = loadUIState();
    Object.assign(cur, {
      places: F.places, grid: F.grid, tiers: F.tiers, tiersOpacity: F.tiersOpacity, marks: F.marks,
      events: [...F.events], zones: [...F.zones], usages: [...F.usages], cats: [...F.cats],
      folded: F.folded, lootHi: F.lootHi,
    });
    localStorage.setItem('dzmap.ui', JSON.stringify(cur));
  } catch {}
}
let activePins = [];   // [{x, y, z, el, maxD}]
let markersDirty = true;

function syncTiers() {
  if (!MAP_DATA || !MAP_DATA.tiers) return;
  if (F.tiers && !tiersMesh) {
    const n = W.dem.n, cells = 256, k = n / cells, nv = cells + 1, size = W.size;
    const pos = new Float32Array(nv * nv * 3), uv = new Float32Array(nv * nv * 2), idx = new Uint32Array(cells * cells * 6);
    for (let iz = 0; iz <= cells; iz++)
      for (let ix = 0; ix <= cells; ix++) {
        const p = iz * nv + ix, X = ix * k * STEP, Z = iz * k * STEP;
        pos[p * 3] = X; pos[p * 3 + 1] = H(ix * k, iz * k) + 1.2; pos[p * 3 + 2] = -Z;
        uv[p * 2] = X / size; uv[p * 2 + 1] = Z / size;
      }
    let q = 0;
    for (let iz = 0; iz < cells; iz++)
      for (let ix = 0; ix < cells; ix++) {
        const a = iz * nv + ix, b = a + 1, c = a + nv, d = c + 1;
        idx[q++] = a; idx[q++] = b; idx[q++] = c; idx[q++] = b; idx[q++] = d; idx[q++] = c;
      }
    const g = new THREE.BufferGeometry();
    g.setAttribute('position', new THREE.BufferAttribute(pos, 3));
    g.setAttribute('uv', new THREE.BufferAttribute(uv, 2));
    g.setIndex(new THREE.BufferAttribute(idx, 1));
    const t = texLoader.load(`tiles/${KEY}/tiers.png`);
    t.colorSpace = THREE.SRGBColorSpace;
    t.flipY = false;
    tiersMesh = new THREE.Mesh(g, new THREE.MeshBasicMaterial({
      map: t, transparent: true, opacity: F.tiersOpacity / 100, depthWrite: false,
    }));
    tiersMesh.renderOrder = 2;
    scene.add(tiersMesh);
  }
  if (tiersMesh) {
    tiersMesh.visible = F.tiers;
    tiersMesh.material.opacity = F.tiersOpacity / 100;
  }
}

function rebuildZoneCircles() {
  for (const m of [zoneFill, zoneLine]) {
    if (m) { scene.remove(m); m.geometry.dispose(); m.material.dispose(); }
  }
  zoneFill = zoneLine = null;
  if (!MAP_DATA) return;
  const circles = [];
  if (F.zones.has('areas')) {
    for (const a of MAP_DATA.areas || []) circles.push([a.x, a.z, a.r || 100, 0xc4ff3a]);
  }
  if (F.events.has('StaticContaminatedArea')) {
    for (const pt of (MAP_DATA.events && MAP_DATA.events.StaticContaminatedArea) || []) circles.push([pt[0], pt[1], 120, 0xffaa2b]);
  }
  for (const z of F.zones) {
    if (!z.startsWith('terr:')) continue;
    const kind = z.slice(5);
    const hex = parseInt(((TERRITORY[kind] && TERRITORY[kind][1]) || '#cccccc').slice(1), 16);
    for (const t of (MAP_DATA.territories && MAP_DATA.territories[kind]) || []) {
      circles.push([t[0], t[1], t[2] || 80, hex]);
    }
  }
  if (!circles.length) return;
  const SEG = 32, lift = 1.5;
  const fPos = [], fCol = [], lPos = [], lCol = [];
  const col = new THREE.Color();
  for (const [cx, cz, r, hex] of circles) {
    col.setHex(hex);
    const cy = groundY(cx, cz) + lift;
    const ring = [];
    for (let i = 0; i < SEG; i++) {
      const a = (i / SEG) * Math.PI * 2;
      const x = cx + Math.cos(a) * r, z = cz + Math.sin(a) * r;
      ring.push([x, groundY(x, z) + lift, -z]);
    }
    for (let i = 0; i < SEG; i++) {
      const p1 = ring[i], p2 = ring[(i + 1) % SEG];
      fPos.push(cx, cy, -cz, p1[0], p1[1], p1[2], p2[0], p2[1], p2[2]);
      fCol.push(col.r, col.g, col.b, col.r, col.g, col.b, col.r, col.g, col.b);
      lPos.push(p1[0], p1[1] + 0.2, p1[2], p2[0], p2[1] + 0.2, p2[2]);
      lCol.push(col.r, col.g, col.b, col.r, col.g, col.b);
    }
  }
  const fg = new THREE.BufferGeometry();
  fg.setAttribute('position', new THREE.BufferAttribute(new Float32Array(fPos), 3));
  fg.setAttribute('color', new THREE.BufferAttribute(new Float32Array(fCol), 3));
  zoneFill = new THREE.Mesh(fg, new THREE.MeshBasicMaterial({
    vertexColors: true, transparent: true, opacity: 0.2, depthWrite: false, side: THREE.DoubleSide,
  }));
  zoneFill.renderOrder = 3;
  zoneFill.frustumCulled = false;
  scene.add(zoneFill);

  const lg = new THREE.BufferGeometry();
  lg.setAttribute('position', new THREE.BufferAttribute(new Float32Array(lPos), 3));
  lg.setAttribute('color', new THREE.BufferAttribute(new Float32Array(lCol), 3));
  zoneLine = new THREE.LineSegments(lg, new THREE.LineBasicMaterial({
    vertexColors: true, transparent: true, opacity: 0.85,
  }));
  zoneLine.renderOrder = 4;
  zoneLine.frustumCulled = false;
  scene.add(zoneLine);
}

function buildGrid3D() {
  const step = 1000, seg = 30, size = W.size, pts = [];
  for (let x = 0; x <= size; x += step) {
    for (let z = 0; z < size; z += seg) {
      const z2 = Math.min(size, z + seg);
      pts.push(x, groundY(x, z) + 0.8, -z, x, groundY(x, z2) + 0.8, -z2);
    }
  }
  for (let z = 0; z <= size; z += step) {
    for (let x = 0; x < size; x += seg) {
      const x2 = Math.min(size, x + seg);
      pts.push(x, groundY(x, z) + 0.8, -z, x2, groundY(x2, z) + 0.8, -z);
    }
  }
  const g = new THREE.BufferGeometry();
  g.setAttribute('position', new THREE.BufferAttribute(new Float32Array(pts), 3));
  grid3D = new THREE.LineSegments(g, new THREE.LineBasicMaterial({ color: 0xffffff, transparent: true, opacity: 0.35 }));
  grid3D.visible = F.grid;
  grid3D.frustumCulled = false;
  scene.add(grid3D);
}

// За кем следит камера: ник друга или пусто, если за собой
const who3D = () => (window.DZPeerBar ? DZPeerBar.who() : '');
let friendPin3D = null;
function rebuildMarkers() {
  markerLayer.innerHTML = '';
  activePins = [];
  if (!MAP_DATA) return;
  const addPin = (x, z, cls, text, maxD, hOff = 18, html = '') => {
    const el = document.createElement('div');
    el.className = cls;
    if (html) el.innerHTML = html; else el.textContent = text;
    el.style.display = 'none';
    markerLayer.appendChild(el);
    activePins.push({ x, y: groundY(x, z) + hOff, z: -z, el, maxD });
  };
  if (F.places) {
    for (const p of MAP_DATA.places || []) {
      const maxD = p.type === 'Capital' ? 40000 : p.type === 'City' ? 28000 : p.type === 'Village' ? 18000 : 9000;
      addPin(p.x, p.z, 'm-place ' + (p.type || ''), p.name, maxD, 25);
    }
  }
  friendPin3D = null;
  if (window.DZPeers) {
    const f = who3D() && DZPeerBar.track();
    for (const q of DZPeers.others()) {
      const watched = !!f && !q.me && q.n === who3D();
      const p = watched ? { ...q, x: f.x, z: f.z } : q;
      const el = document.createElement('div');
      el.className = p.off ? 'm-pin m-peer off' : 'm-pin m-peer';
      el.textContent = p.n;
      if (p.off) {
        const tip = document.createElement('div');
        tip.className = 'm-tip';
        tip.textContent = p.me ? 'Ты офлайн' : 'Игрок офлайн';
        el.appendChild(tip);
      }
      el.style.display = 'none';
      markerLayer.appendChild(el);
      const pin = { x: p.x, y: groundY(p.x, p.z) + 16, z: -p.z, el, maxD: 40000 };
      activePins.push(pin);
      if (watched) friendPin3D = pin;
    }
  }
  if (F.marks) {
    try {
      const list = JSON.parse(localStorage.getItem('dzmap.marks.' + KEY) || '[]');
      const shared = window.DZMarks ? DZMarks.shared(KEY) : [];
      const drawPin = (m, sharedMark) => {
        const el = document.createElement('div');
        el.className = sharedMark ? 'm-pin m-user m-shared' : 'm-pin m-user';
        const lbl = document.createElement('span');
        const title = (m.icon || '⭐') + (m.name ? ' ' + m.name : '') + (sharedMark ? ' · ' + m.owner : '');
        lbl.textContent = title;
        el.appendChild(lbl);
        const tip = document.createElement('div');
        tip.className = 'm-tip';
        const b = document.createElement('b');
        b.textContent = (m.icon || '⭐') + ' ' + (m.name || 'Метка') + (sharedMark ? ' · ' + m.owner : '');
        tip.appendChild(b);
        if (m.note) {
          const nd = document.createElement('div');
          nd.className = 'm-tip-note';
          nd.textContent = m.note;
          tip.appendChild(nd);
        }
        const sm = document.createElement('small');
        sm.textContent = sharedMark ? `${grid(m.x)} ${grid(m.z)} · метка ${m.owner === 'с компьютера' ? m.owner : 'друга'}` : `${grid(m.x)} ${grid(m.z)} · клик — редактировать`;
        tip.appendChild(sm);
        el.appendChild(tip);
        if (m.color) el.style.borderColor = m.color;
        el.style.display = 'none';
        el.onmousedown = e => e.stopPropagation();
        if (!sharedMark) {
          el.onclick = e => { e.stopPropagation(); editMark3D(m, false); };
          el.oncontextmenu = e => { e.stopPropagation(); e.preventDefault(); editMark3D(m, false); };
        }
        markerLayer.appendChild(el);
        activePins.push({ x: m.x, y: groundY(m.x, m.z) + 12, z: -m.z, el, maxD: 15000 });
      };
      for (const m of list) drawPin(m, false);
      for (const m of shared) drawPin(m, true);
    } catch {}
  }
  renderMarksList3D();
  for (const ev of F.events) {
    const meta = EV_META[ev] || [ev, '📍', 'other'];
    const html = window.DZIcons.event(ev, meta[1]);
    for (const pt of (MAP_DATA.events && MAP_DATA.events[ev]) || []) {
      addPin(pt[0], pt[1], 'm-ev', meta[1], 3500, 8, html);
    }
  }
  if (F.zones.has('areas')) {
    for (const a of MAP_DATA.areas || []) addPin(a.x, a.z, 'm-pin', '☣ ' + (a.name || 'Заражённая зона'), 10000, 20);
  }
  if (F.zones.has('spawns')) {
    for (const s of MAP_DATA.spawns || []) addPin(s[0], s[1], 'm-pin', '🟢', 2500, 6);
  }
  if (F.usages.size && MAP_DATA.loot && MAP_DATA.lootProtos) {
    for (const at of MAP_DATA.loot) {
      const pr = MAP_DATA.lootProtos[at[2]];
      const u = pr.usage.find(x => F.usages.has(x));
      if (!u) continue;
      if (F.cats.size && !pr.cats.some(c => F.cats.has(c))) continue;
      const el = document.createElement('div');
      el.className = 'm-pin m-loot';
      el.innerHTML = window.DZIcons.usage(u, (USAGE[u] && USAGE[u][1]) || '#fff') || '●';
      el.style.color = (USAGE[u] && USAGE[u][1]) || '#fff';
      el.style.fontSize = '11px';
      el.style.padding = '2px 4px';
      el.style.display = 'none';
      const uNames = pr.usage.map(x => (USAGE[x] && USAGE[x][0]) || x).join(', ');
      el.title = `${pr.name.toLowerCase()} · ${uNames} · клик — список лута`;
      el.onmousedown = e => e.stopPropagation();
      el.onclick = e => { e.stopPropagation(); openBuildingPanel3D(pr, at); };
      el.oncontextmenu = e => { e.stopPropagation(); e.preventDefault(); openBuildingPanel3D(pr, at); };
      markerLayer.appendChild(el);
      activePins.push({ x: at[0], y: groundY(at[0], at[1]) + 6, z: -at[1], el, maxD: 900 });
    }
  }
  for (const pin of lootHiPins) markerLayer.appendChild(pin.el);
  syncTiers();
  rebuildZoneCircles();
  markersDirty = true;
}

const projV = new THREE.Vector3();
function updateMarkers() {
  if (!activePins.length && !lootHiPins.length) return;
  const w = window.innerWidth, h = window.innerHeight, cx = camera.position.x, cy = camera.position.y, cz = camera.position.z;
  const pins = lootHiPins.length ? activePins.concat(lootHiPins) : activePins;
  for (let i = 0; i < pins.length; i++) {
    const p = pins[i];
    const dx = p.x - cx, dy = p.y - cy, dz = p.z - cz;
    if (dx * dx + dy * dy + dz * dz > p.maxD * p.maxD) { p.el.style.display = 'none'; continue; }
    projV.set(p.x, p.y, p.z).project(camera);
    if (projV.z > 1 || projV.x < -1.05 || projV.x > 1.05 || projV.y < -1.05 || projV.y > 1.05) {
      p.el.style.display = 'none'; continue;
    }
    p.el.style.display = '';
    p.el.style.transform = `translate(${(projV.x * 0.5 + 0.5) * w}px,${(-projV.y * 0.5 + 0.5) * h}px) translate(-50%,-50%)`;
  }
}

function renderMarksList3D() {
  const box = $('mark-list');
  if (!box) return;
  box.innerHTML = '';
  let list = [];
  try { list = JSON.parse(localStorage.getItem('dzmap.marks.' + KEY) || '[]'); } catch {}
  const shared = window.DZMarks ? DZMarks.shared(KEY) : [];
  if (!list.length && !shared.length) {
    const em = document.createElement('div');
    em.className = 'empty';
    em.textContent = 'Меток пока нет. Правый клик по земле → «Поставить метку».';
    box.append(em);
    return;
  }
  for (const m of list) {
    const row = document.createElement('div');
    const ico = document.createElement('span');
    ico.className = 'ico';
    ico.style.background = m.color || COLORS[0];
    ico.textContent = m.icon || '⭐';
    const t = document.createElement('span');
    t.className = 't';
    const b = document.createElement('b');
    b.textContent = m.name || 'Метка';
    const sm = document.createElement('small');
    sm.textContent = `${grid(m.x)} ${grid(m.z)}  (X ${Math.round(m.x)}, Y ${Math.round(m.z)})`;
    t.append(b, sm);
    if (m.note) {
      const nd = document.createElement('div');
      nd.className = 'm-desc';
      nd.textContent = m.note;
      t.append(nd);
    }
    const ed = document.createElement('button');
    ed.className = 'icon';
    ed.title = 'Редактировать или удалить';
    ed.textContent = '✎';
    ed.onclick = e => { e.stopPropagation(); editMark3D(m, false); };
    row.onclick = () => {
      if (walkOn) toggleWalk();
      const gy = W && STEP ? groundY(m.x, m.z) : 0;
      camera.position.set(m.x, gy + 45, -m.z + 45);
      pitch = -0.65; yaw = 0; applyLook();
      markerDirty = true;
    };
    row.append(ico, t, ed);
    box.append(row);
  }
  for (const m of shared) {
    const row = document.createElement('div');
    row.className = 'shared-mark';
    const ico = document.createElement('span');
    ico.className = 'ico';
    ico.style.background = m.color || COLORS[0];
    ico.textContent = m.icon || '⭐';
    const t = document.createElement('span');
    t.className = 't';
    const b = document.createElement('b');
    b.textContent = m.name || 'Метка';
    const sm = document.createElement('small');
    sm.textContent = `${m.owner} · ${grid(m.x)} ${grid(m.z)}`;
    t.append(b, sm);
    row.append(ico, t);
    row.onclick = () => {
      if (walkOn) toggleWalk();
      const gy = W && STEP ? groundY(m.x, m.z) : 0;
      camera.position.set(m.x, gy + 45, -m.z + 45);
      pitch = -0.65; yaw = 0; applyLook();
      markerDirty = true;
    };
    box.append(row);
  }
}

let fillFilters3 = null;
function initFilters() {
  $('hideHud').onclick = () => $('hud').classList.add('collapsed');
  $('showHud').onclick = () => $('hud').classList.remove('collapsed');
  document.querySelectorAll('#tabs3d button').forEach(btn => {
    btn.onclick = () => {
      document.querySelectorAll('#tabs3d button').forEach(b => b.classList.toggle('on', b === btn));
      document.querySelectorAll('#hud .tab').forEach(t => t.classList.toggle('on', t.id === 'tab-' + btn.dataset.tab));
    };
  });
  $('mark-here').onclick = () => addMark3D(camera.position.x, -camera.position.z);
  $('ruler-btn').onclick = () => {
    if (ruler3D.on) finishRuler3D();
    else {
      const x = camera.position.x, z = -camera.position.z;
      startRuler3D(x, z);
    }
  };
  $('mark-send').onclick = () => {
    if (!window.DZMarks) return;
    DZMarks.publishMine().then((n) => toast(n ? `В таблицу отправлено меток: ${n}` : 'Своих меток пока нет')).catch((err) => toast('Метки не отправлены: ' + err.message));
  };
  $('mark-clear').onclick = () => {
    let list = [];
    try { list = JSON.parse(localStorage.getItem('dzmap.marks.' + KEY) || '[]'); } catch {}
    if (list.length && confirm(`Удалить все метки на карте (${list.length})?`)) {
      localStorage.setItem('dzmap.marks.' + KEY, '[]');
      if (window.DZMarks) DZMarks.clear(KEY, list.map((m) => m.id)).catch(() => {});
      rebuildMarkers();
      toast('Все метки удалены');
    }
  };

  fillFilters3 = () => {
  layersBox.innerHTML = '';
  lootBox.innerHTML = '';
  let curBox = layersBox;
  const foldedHas = (key) => F.folded.includes(key);
  const rememberFold3 = (key, folded) => {
    F.folded = F.folded.filter((k) => k !== key);
    if (folded) F.folded.push(key);
    saveUIState();
  };
  const syncMaster3 = (master, boxes) => {
    if (!master) return;
    const n = boxes.filter((b) => b.checked).length;
    master.checked = boxes.length > 0 && n === boxes.length;
    master.indeterminate = n > 0 && n < boxes.length;
  };
  const addHead = (target, t, foldable = true, key = '', boxes = null, setAll = null) => {
    const h = document.createElement('h3');
    const body = document.createElement('div');
    body.className = 'f-body';
    if (foldable) {
      h.className = 'fold';
      const title = document.createElement('span');
      title.className = 'fold-title';
      title.textContent = t;
      h.append(title);
      let master = null;
      if (boxes && setAll) {
        const lab = document.createElement('label');
        lab.className = 'fold-all';
        master = document.createElement('input');
        master.type = 'checkbox';
        master.title = 'Включить или выключить всю категорию';
        lab.append(master);
        lab.onclick = (e) => e.stopPropagation();
        master.onchange = () => {
          setAll(master.checked);
          for (const b of boxes) b.checked = master.checked;
          syncMaster3(master, boxes);
          rebuildMarkers();
          saveUIState();
        };
        h.append(lab);
        h._master = master;
        h._boxes = boxes;
      }
      const foldKey = key || ('h:' + t);
      const apply = (folded) => {
        h.classList.toggle('folded', folded);
        body.classList.toggle('folded', folded);
      };
      apply(foldedHas(foldKey));
      h.onclick = () => {
        const folded = !h.classList.contains('folded');
        apply(folded);
        rememberFold3(foldKey, folded);
      };
    } else h.textContent = t;
    target.append(h, body);
    curBox = body;
    return h;
  };
  const addSub = t => { const d = document.createElement('div'); d.className = 'sub'; d.textContent = t; curBox.append(d); };
  const addChk = (label, checked, cnt, onChange, { ico, dot } = {}) => {
    const lb = document.createElement('label');
    lb.className = 'chk';
    const cb = document.createElement('input');
    cb.type = 'checkbox'; cb.checked = checked;
    cb.onchange = () => { onChange(cb.checked); saveUIState(); };
    lb.append(cb);
    if (dot) { const d = document.createElement('span'); d.className = 'dot'; d.style.background = dot; lb.append(d); }
    if (ico) { const s = document.createElement('span'); s.className = 'ico'; s.innerHTML = ico; lb.append(s); }
    lb.append(document.createTextNode(label));
    if (cnt != null) { const s = document.createElement('span'); s.className = 'n'; s.textContent = cnt; lb.append(s); }
    curBox.append(lb);
    return cb;
  };

  addHead(layersBox, 'Слои', false);
  addChk('Названия мест', F.places, (MAP_DATA.places || []).length, v => { F.places = v; rebuildMarkers(); });
  addChk('Сетка координат', F.grid, null, v => { F.grid = v; if (grid3D) grid3D.visible = v; });
  if (MAP_DATA.tiers) {
    const leg = document.createElement('div');
    leg.className = 'tiers-legend' + (F.tiers ? ' on' : '');
    leg.innerHTML = '<span style="--c:#5ac85a">Тир 1</span><span style="--c:#f0dc3c">Тир 2</span>'
      + '<span style="--c:#f58c28">Тир 3</span><span style="--c:#e63232">Тир 4</span><span style="--c:#be50e6">Особые</span>'
      + `<input type="range" min="20" max="100" value="${F.tiersOpacity}" title="Прозрачность тиров">`;
    addChk('Тиры лута', F.tiers, null, v => { F.tiers = v; leg.classList.toggle('on', v); syncTiers(); });
    leg.querySelector('input').oninput = e => { F.tiersOpacity = +e.target.value; syncTiers(); saveUIState(); };
    curBox.append(leg);
  }
  let myCnt = 0;
  try { myCnt = JSON.parse(localStorage.getItem('dzmap.marks.' + KEY) || '[]').length; } catch {}
  if (window.DZMarks) myCnt += DZMarks.shared(KEY).length;
  addChk('Свои метки', F.marks, myCnt, v => { F.marks = v; rebuildMarkers(); });

  const evs = MAP_DATA.events || {};
  const evNames = Object.keys(evs);
  const addEventGroup = (grp) => {
    const list = evNames.filter(n => ((EV_META[n] || [])[2] || 'other') === grp)
      .sort((a, b) => (EV_META[a] || [a])[0].localeCompare((EV_META[b] || [b])[0], 'ru'));
    if (!list.length) return;
    const boxes = [];
    const head = addHead(layersBox, EVENT_GROUPS[grp], true, 'ev:' + grp, boxes, (on) => {
      for (const k of list) { if (on) F.events.add(k); else F.events.delete(k); }
    });
    for (const k of list) {
      const [label, symbol] = EV_META[k] || [k, '•'];
      const ico = window.DZIcons.event(k, symbol);
      boxes.push(addChk(label, F.events.has(k), evs[k].length, v => {
        v ? F.events.add(k) : F.events.delete(k);
        rebuildMarkers();
        syncMaster3(head._master, boxes);
      }, { ico }));
    }
    syncMaster3(head._master, boxes);
  };
  if (evNames.length) {
    for (const grp of Object.keys(EVENT_GROUPS)) if (grp !== 'veh') addEventGroup(grp);
  }

  const terr = MAP_DATA.territories || {};
  if ((MAP_DATA.areas || []).length || (MAP_DATA.spawns || []).length || Object.keys(terr).length) {
    const zoneBoxes = [];
    const zoneHead = addHead(layersBox, 'Зоны', true, 'zones', zoneBoxes, (on) => {
      const keys = [];
      if ((MAP_DATA.areas || []).length) keys.push('areas');
      if ((MAP_DATA.spawns || []).length) keys.push('spawns');
      for (const k of Object.keys(terr)) keys.push('terr:' + k);
      for (const zk of keys) { if (on) F.zones.add(zk); else F.zones.delete(zk); }
    });
    const zoneChange = (zk, v) => {
      v ? F.zones.add(zk) : F.zones.delete(zk);
      rebuildMarkers();
      syncMaster3(zoneHead._master, zoneBoxes);
    };
    if ((MAP_DATA.areas || []).length)
      zoneBoxes.push(addChk('Заражённые зоны (статичные)', F.zones.has('areas'), MAP_DATA.areas.length, v => zoneChange('areas', v), { dot: '#c4ff3a' }));
    if ((MAP_DATA.spawns || []).length)
      zoneBoxes.push(addChk('Спавны игроков', F.zones.has('spawns'), MAP_DATA.spawns.length, v => zoneChange('spawns', v), { dot: '#3ddc84' }));
    for (const k of Object.keys(terr)) {
      const [label, dot] = TERRITORY[k] || [k, '#ccc'];
      const zk = 'terr:' + k;
      zoneBoxes.push(addChk('Территории: ' + label.toLowerCase(), F.zones.has(zk), terr[k].length, v => zoneChange(zk, v), { dot }));
    }
    syncMaster3(zoneHead._master, zoneBoxes);
  }
  if (evNames.length) addEventGroup('veh');

  if (MAP_DATA.loot && MAP_DATA.loot.length) {
    addHead(lootBox, 'Постройки по типу', true);
    const q = document.createElement('div'); q.className = 'quick';
    const bAll = document.createElement('button'); bAll.textContent = 'Все';
    const bNone = document.createElement('button'); bNone.textContent = 'Ничего';
    q.append(bAll, bNone); curBox.append(q);
    const counts = {};
    for (const at of MAP_DATA.loot) for (const u of MAP_DATA.lootProtos[at[2]].usage) counts[u] = (counts[u] || 0) + 1;
    const known = new Set(USAGE_SECTIONS.flatMap(s => s[1]));
    const sections = USAGE_SECTIONS.map(([t, list]) => [t, list.filter(u => counts[u])]);
    const rest = Object.keys(counts).filter(u => !known.has(u));
    if (rest.length) sections.push(['Прочее', rest]);
    const uCbs = [];
    for (const [title, list] of sections) {
      if (!list.length) continue;
      const boxes = [];
      const head = addHead(lootBox, title, true, 'loot:' + title, boxes, (on) => {
        for (const u of list) { if (on) F.usages.add(u); else F.usages.delete(u); }
      });
      for (const u of list) {
        const [label, dot] = USAGE[u] || [u, '#ccc'];
        const cb = addChk(label, F.usages.has(u), counts[u], v => {
          v ? F.usages.add(u) : F.usages.delete(u);
          rebuildMarkers();
          syncMaster3(head._master, boxes);
        }, { dot: window.DZIcons.usage(u, dot) ? null : dot, ico: window.DZIcons.usage(u, dot) });
        boxes.push(cb);
        uCbs.push([u, cb]);
      }
      syncMaster3(head._master, boxes);
    }
    const syncLootMasters = () => lootBox.querySelectorAll('h3.fold').forEach((h) => syncMaster3(h._master, h._boxes || []));
    bAll.onclick = () => { for (const [u, cb] of uCbs) { F.usages.add(u); cb.checked = true; } syncLootMasters(); saveUIState(); rebuildMarkers(); };
    bNone.onclick = () => { for (const [u, cb] of uCbs) { F.usages.delete(u); cb.checked = false; } syncLootMasters(); saveUIState(); rebuildMarkers(); };

    const have = new Set(MAP_DATA.lootProtos.flatMap(p => p.cats));
    const cats = Object.keys(CATS).filter(c => have.has(c));
    if (cats.length) {
      addHead(lootBox, 'Что внутри', true);
      const chips = document.createElement('div'); chips.className = 'chips';
      for (const c of cats) {
        const b = document.createElement('button');
        b.textContent = CATS[c];
        if (F.cats.has(c)) b.classList.add('on');
        b.onclick = () => {
          const on = !F.cats.has(c);
          on ? F.cats.add(c) : F.cats.delete(c);
          b.classList.toggle('on', on);
          saveUIState(); rebuildMarkers();
        };
        chips.append(b);
      }
      curBox.append(chips);
    }
  }
  renderMarksList3D();
  };
  fillFilters3();
}

function loadMapData() {
  return new Promise(res => {
    const sc = document.createElement('script');
    sc.src = `data/${KEY}.js`;
    sc.onload = () => { MAP_DATA = window.DZ_DATA && window.DZ_DATA[KEY]; res(); };
    sc.onerror = () => res();
    document.head.append(sc);
  });
}

// ---------------- ПКМ-меню, постановка меток и 3D-линейка (как на 2D-карте) ----------------
const ICONS = ['⭐', '🏠', '⛺', '🚗', '🎒', '📦', '⚠', '💀', '🎯', '🏁', '💧', '🍖', '🔫', '💊', '🔑', '❓'];
const COLORS = ['#e0583a', '#ff4d4d', '#ff9533', '#f2d43c', '#58c25a', '#2fb5a8', '#4d8dff', '#8c6cff', '#ff7ab8', '#7a7a7a', '#ffffff', '#222222'];
const raycaster = new THREE.Raycaster(), ndc = new THREE.Vector2();

function pickGround(clientX, clientY) {
  if (!W || !DEM) return null;
  ndc.set((clientX / window.innerWidth) * 2 - 1, -(clientY / window.innerHeight) * 2 + 1);
  raycaster.setFromCamera(ndc, camera);
  const o = raycaster.ray.origin, d = raycaster.ray.direction;
  let t = 1, step = 4, prevT = 0;
  for (let i = 0; i < 600 && t < 16000; i++) {
    const x = o.x + d.x * t, y = o.y + d.y * t, z = -(o.z + d.z * t);
    if (x >= 0 && x <= W.size && z >= 0 && z <= W.size) {
      const gy = groundY(x, z);
      if (y <= gy) {
        let lo = prevT, hi = t;
        for (let k = 0; k < 10; k++) {
          const mid = (lo + hi) * 0.5;
          const mx = o.x + d.x * mid, my = o.y + d.y * mid, mz = -(o.z + d.z * mid);
          if (my <= groundY(mx, mz)) hi = mid; else lo = mid;
        }
        return [o.x + d.x * hi, -(o.z + d.z * hi)];
      }
    }
    prevT = t;
    t += step;
    if (t > 200) step = 12;
    if (t > 1200) step = 30;
    if (t > 4000) step = 60;
  }
  return null;
}

let toastTimer = null;
function toast(msg) {
  const el = $('toast');
  el.textContent = msg;
  el.classList.add('on');
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => el.classList.remove('on'), 2200);
}
function copyText(text) {
  const done = () => toast('Скопировано: ' + text);
  if (navigator.clipboard && window.isSecureContext) navigator.clipboard.writeText(text).then(done, () => done());
  else {
    const t = document.createElement('textarea'); t.value = text; document.body.append(t); t.select();
    try { document.execCommand('copy'); } catch {}
    t.remove(); done();
  }
}

const ruler3D = { on: false, pts: [], line: null };
function rebuildRuler3D() {
  if (ruler3D.line) { scene.remove(ruler3D.line); ruler3D.line.geometry.dispose(); ruler3D.line.material.dispose(); ruler3D.line = null; }
  if (ruler3D.pts.length < 2) return;
  const v = [];
  for (let i = 0; i < ruler3D.pts.length - 1; i++) {
    const [x1, z1] = ruler3D.pts[i], [x2, z2] = ruler3D.pts[i + 1];
    const dist = Math.hypot(x2 - x1, z2 - z1), segs = Math.max(1, Math.ceil(dist / 15));
    for (let s = 0; s < segs; s++) {
      const t1 = s / segs, t2 = (s + 1) / segs;
      const ax = x1 + (x2 - x1) * t1, az = z1 + (z2 - z1) * t1;
      const bx = x1 + (x2 - x1) * t2, bz = z1 + (z2 - z1) * t2;
      v.push(ax, groundY(ax, az) + 1.5, -az, bx, groundY(bx, bz) + 1.5, -bz);
    }
  }
  const g = new THREE.BufferGeometry();
  g.setAttribute('position', new THREE.BufferAttribute(new Float32Array(v), 3));
  ruler3D.line = new THREE.LineSegments(g, new THREE.LineBasicMaterial({ color: 0xffd23c }));
  ruler3D.line.renderOrder = 5;
  ruler3D.line.frustumCulled = false;
  scene.add(ruler3D.line);
}
function updateRulerInfo() {
  const el = $('measure-info');
  if (!ruler3D.pts.length) { el.classList.remove('on'); return; }
  let total = 0;
  for (let i = 1; i < ruler3D.pts.length; i++)
    total += Math.hypot(ruler3D.pts[i][0] - ruler3D.pts[i - 1][0], ruler3D.pts[i][1] - ruler3D.pts[i - 1][1]);
  const distStr = total >= 1000 ? `${(total / 1000).toFixed(2)} км` : `${Math.round(total)} м`;
  let az = '';
  if (ruler3D.pts.length >= 2) {
    const a = ruler3D.pts[ruler3D.pts.length - 2], b = ruler3D.pts[ruler3D.pts.length - 1];
    const deg = ((Math.atan2(b[0] - a[0], b[1] - a[1]) * 180) / Math.PI + 360) % 360;
    az = ` · азимут ${Math.round(deg)}°`;
  }
  el.textContent = `📏 ${distStr}${az}` + (ruler3D.on ? '  (клик — точка, Esc — закончить)' : '');
  el.classList.add('on');
}
function startRuler3D(x, z) {
  resetRuler3D();
  ruler3D.on = true;
  addRulerPt(x, z);
}
function addRulerPt(x, z) {
  ruler3D.pts.push([x, z]);
  rebuildRuler3D();
  updateRulerInfo();
}
function finishRuler3D() { ruler3D.on = false; updateRulerInfo(); }
function resetRuler3D() {
  ruler3D.on = false; ruler3D.pts = [];
  rebuildRuler3D();
  $('measure-info').classList.remove('on');
}

let curBldg3D = null;
function openBuildingPanel3D(pr, at) {
  curBldg3D = { pr, at };
  $('bp-title').textContent = pr.name.toLowerCase();
  $('bp-title').title = pr.name;
  const img = $('bp-img');
  img.style.display = '';
  img.onerror = () => { img.style.display = 'none'; };
  img.src = `img/buildings/${pr.name}.webp`;
  const tags = $('bp-tags');
  tags.innerHTML = '';
  for (const u of pr.usage) {
    const [lbl, col] = USAGE[u] || [u, '#ccc'];
    const s = document.createElement('span');
    s.textContent = lbl;
    s.style.borderColor = col;
    tags.append(s);
  }
  $('bp-meta').textContent = `Мест: ${pr.points}, макс. вещей: ${pr.max} · ${grid(at[0])} ${grid(at[1])}`;
  $('bp-filter').value = '';
  $('bldg-panel').hidden = false;
  renderBuildingLoot3D();
}
function renderBuildingLoot3D() {
  const box = $('bp-list');
  box.innerHTML = '';
  if (!curBldg3D) return;
  const cat = window.DZ_LOOT_CATALOG;
  if (!cat || !cat.items) { box.innerHTML = '<div class="hint">Каталог лута не загружен</div>'; return; }
  const { pr } = curBldg3D;
  const q = $('bp-filter').value.trim().toLowerCase();
  const uSet = new Set(pr.usage), cSet = new Set(pr.cats);
  const byCat = {};
  for (const it of cat.items) {
    if (!it.u.some(u => uSet.has(u))) continue;
    if (cSet.size && !cSet.has(it.c)) continue;
    if (q && !it.n.toLowerCase().includes(q) && !(it.d && it.d.toLowerCase().includes(q)) && !it.id.toLowerCase().includes(q)) continue;
    (byCat[it.c] = byCat[it.c] || []).push(it);
  }
  const cats = Object.keys(byCat);
  if (!cats.length) { box.innerHTML = '<div class="hint" style="padding:8px 0">Ничего не найдено</div>'; return; }
  for (const c of cats) {
    const list = byCat[c];
    const h = document.createElement('div');
    h.className = 'bp-cat';
    h.innerHTML = `<span>${CATS[c] || c} (${list.length})</span><span>▾</span>`;
    const body = document.createElement('div');
    h.onclick = () => {
      const hid = body.style.display === 'none';
      body.style.display = hid ? '' : 'none';
      h.lastChild.textContent = hid ? '▾' : '▸';
    };
    for (const it of list) {
      const row = document.createElement('div');
      row.className = 'bp-item';
      const b = document.createElement('b');
      b.textContent = it.n;
      row.append(b);
      if (it.d) {
        const sm = document.createElement('small');
        sm.textContent = it.d;
        row.append(sm);
      }
      body.append(row);
    }
    box.append(h, body);
  }
}
$('bp-close').onclick = () => { $('bldg-panel').hidden = true; curBldg3D = null; };
$('bp-filter').oninput = renderBuildingLoot3D;

let editMarkObj = null, editMarkIsNew = true;
function editMark3D(m, isNew) {
  editMarkObj = { ...m };
  editMarkIsNew = isNew;
  $('dlg-title').textContent = isNew ? 'Новая метка' : 'Редактировать метку';
  $('dlg-delete').hidden = isNew;
  $('dlg-name').value = m.name || '';
  $('dlg-note').value = m.note || '';
  $('dlg-pos').textContent = `X ${m.x}  Y ${m.z}  ·  ${grid(m.x)} ${grid(m.z)}`;
  const ic = $('dlg-icons'), cl = $('dlg-colors');
  ic.innerHTML = ''; cl.innerHTML = '';
  for (const i of ICONS) {
    const b = document.createElement('button'); b.type = 'button'; b.textContent = i;
    if (i === editMarkObj.icon) b.className = 'on';
    b.onclick = () => { editMarkObj.icon = i; ic.querySelectorAll('button').forEach(k => k.classList.toggle('on', k === b)); };
    ic.append(b);
  }
  for (const c of COLORS) {
    const b = document.createElement('button'); b.type = 'button'; b.style.setProperty('--c', c);
    if (c === editMarkObj.color) b.className = 'on';
    b.onclick = () => { editMarkObj.color = c; cl.querySelectorAll('button').forEach(k => k.classList.toggle('on', k === b)); };
    cl.append(b);
  }
  $('dlg').hidden = false;
  setTimeout(() => $('dlg-name').focus(), 20);
}
function addMark3D(x, z) {
  let list = [];
  try { list = JSON.parse(localStorage.getItem('dzmap.marks.' + KEY) || '[]'); } catch {}
  const last = list[list.length - 1];
  editMark3D({
    id: Date.now().toString(36) + Math.random().toString(36).slice(2, 6),
    x: Math.round(x), z: Math.round(z), name: '', note: '',
    icon: last ? last.icon : '⭐', color: last ? last.color : COLORS[0],
  }, true);
}
$('dlg-cancel').onclick = () => { $('dlg').hidden = true; editMarkObj = null; };
$('dlg-delete').onclick = () => {
  if (!editMarkObj) return;
  let list = [];
  try { list = JSON.parse(localStorage.getItem('dzmap.marks.' + KEY) || '[]'); } catch {}
  const goneId = editMarkObj.id;
  list = list.filter(x => x.id !== goneId);
  localStorage.setItem('dzmap.marks.' + KEY, JSON.stringify(list));
  if (window.DZMarks) DZMarks.remove(KEY, goneId).catch(() => {});
  $('dlg').hidden = true; editMarkObj = null;
  rebuildMarkers();
  toast('Метка удалена');
};
$('dlg-form').onsubmit = e => {
  e.preventDefault();
  if (!editMarkObj) return;
  editMarkObj.name = $('dlg-name').value.trim();
  editMarkObj.note = $('dlg-note').value.trim();
  let list = [];
  try { list = JSON.parse(localStorage.getItem('dzmap.marks.' + KEY) || '[]'); } catch {}
  if (editMarkIsNew) list.push(editMarkObj);
  else list = list.map(x => x.id === editMarkObj.id ? editMarkObj : x);
  localStorage.setItem('dzmap.marks.' + KEY, JSON.stringify(list));
  const saved = editMarkObj;
  if (window.DZMarks) DZMarks.publish(KEY, saved).catch(() => {});
  $('dlg').hidden = true; editMarkObj = null;
  if (!F.marks) { F.marks = true; saveUIState(); }
  rebuildMarkers();
  toast('Метка сохранена (общая с 2D-картой)');
};

function hideMenu() { $('ctx').classList.remove('on'); }
// ---------- навигатор по дорогам в 3D ----------
let route3D = { pts: [], mode: 'car' };
let route3DGroup = null, route3DRes = null;
let route3DAlts = [];
let route3DPlanKey = '';

function disposeRoute3DObject(obj) {
  if (obj.geometry) obj.geometry.dispose();
  if (obj.material) {
    const mats = Array.isArray(obj.material) ? obj.material : [obj.material];
    for (const m of mats) if (m) m.dispose();
  }
}

function disposeRoute3DGroup(group) {
  if (!group) return;
  scene.remove(group);
  group.traverse((obj) => {
    disposeRoute3DObject(obj);
  });
}

function clearRoute3D() {
  route3D.pts = [];
  route3D.off = false;
  route3D.pick = 0;
  route3DPlanKey = '';
  wipeRoute3D();
  if (window.DZ_ROUTER) DZ_ROUTER.saveRoute(KEY, null);
}
function setRouteStart3D(x, z) {
  dropHidden3D();
  route3D.fromMe = false;
  if (!route3D.pts.length) route3D.pts = [{ x, z }];
  else route3D.pts[0] = { x, z };
  rebuildRoute3D();
}
function routeFromMe3D(x, z) {
  if (!gps3D.pos) { toast('Сначала включи 📡 Live GPS'); return; }
  const me = { x: gps3D.pos[0], z: gps3D.pos[1] };
  if (x !== undefined) route3D.pts = [me, { x, z }];
  else if (route3D.pts.length >= 2) route3D.pts[0] = me;
  else return;
  route3D.fromMe = true;
  route3D.off = false;
  gps3D.routeAt = { x: me.x, z: me.z, t: performance.now() };
  rebuildRoute3D();
}
// Ctrl + средняя кнопка на игровой карте: «route_to:x:z:мойX:мойZ»
function routeToGameCursor3D(cmd) {
  const [x, z, mx, mz] = cmd.split(':').slice(1).map(Number);
  if (![x, z, mx, mz].every(Number.isFinite)) return;
  gps3D.reach = {};
  if (gps3D.course) gps3D.course.wrongAt = 0;
  route3D.pts = [{ x: mx, z: mz }, { x, z }];
  route3D.fromMe = true;
  route3D.off = false;
  gps3D.routeAt = { x: mx, z: mz, t: performance.now() };
  rebuildRoute3D();
  toast(`🚩 Маршрут до ${x} ${z}`);
}
// Стереть маршрут с экрана: линия, маяки, карточка, подсказка в игре
function wipeRoute3D() {
  route3DRes = null;
  route3DAlts = [];
  if (route3DGroup) { disposeRoute3DGroup(route3DGroup); route3DGroup = null; }
  $('route-card').hidden = true;
  const alts = $('rt-alts');
  if (alts) { alts.hidden = true; alts.innerHTML = ''; }
  updateTurnHint3D();
}
// Num 5: убрать маршрут. Точки запоминаются, повторное нажатие строит его заново оттуда, где стоишь.
function toggleRoute3D() {
  if (route3D.pts.length < 2) { toast('Маршрута нет'); return; }
  route3D.off = !route3D.off;
  gps3D.reach = {};
  if (gps3D.course) gps3D.course.wrongAt = 0;
  if (!route3D.off && route3D.fromMe && gps3D.pos) routeFromMe3D(); else rebuildRoute3D();
  toast(route3D.off ? 'Маршрут убран. Num 5 — построить снова' : 'Маршрут построен заново', 3000);
}
// Num 9: основной маршрут или запасной, если он есть
function switchAltRoute3D() {
  if (route3D.pts.length < 2) { toast('Маршрута нет'); return; }
  if (route3D.off) { toast('Маршрут убран. Num 5 — построить снова'); return; }
  if (!route3DAlts || route3DAlts.length < 2) { toast('Другого маршрута нет'); return; }
  route3D.pick = route3D.pick === 1 ? 0 : 1;
  rebuildRoute3D();
  toast(route3D.pick === 1 ? 'Альтернативный маршрут' : 'Основной маршрут');
}
// Новый маршрут не должен собираться из точек убранного
function dropHidden3D() {
  if (route3D.off) { route3D.pts = []; route3D.off = false; }
}
// Доехал до точки — она исчезает: дальше ведём к следующей, после последней маршрут убирается целиком
function dropReachedPoint3D() {
  const R = window.DZ_ROUTER, P = route3D.pts;
  if (!R || !gps3D.pos || P.length < 2) return false;
  const [x, z] = gps3D.pos, now = performance.now();
  const got = R.reachedNext(gps3D.reach, route3D, route3DRes, x, z, now);
  if (!got) return false;
  if (got === 'end') {
    clearRoute3D();
    toast('🏁 Вы прибыли', 5000);
    return true;
  }
  route3D.pts = [{ x, z }, ...P.slice(2)];
  route3D.fromMe = true;
  gps3D.routeAt = { x, z, t: now };
  rebuildRoute3D();
  toast(`✓ Точка пройдена, осталось: ${P.length - 2}`, 3000);
  return true;
}
// Пока едешь — старт маршрута следует за GPS, маршрут пересчитывается
function followRouteFromMe3D() {
  if (route3D.off || dropReachedPoint3D()) return;
  if (!route3D.fromMe || route3D.pts.length < 2 || !gps3D.pos) return;
  const [x, z] = gps3D.pos;
  const last = gps3D.routeAt, now = performance.now();
  const loc = route3DRes && window.DZ_ROUTER && DZ_ROUTER.locateOnRoute(route3DRes.pts, x, z);
  // Пока едем по линии, маршрут не пересчитываем: A* дорогой, а линия и так верная.
  if (loc && loc.off < 35) { updateRouteProgress3D(); return; }
  if (last && (now - last.t < 2500 || Math.hypot(x - last.x, z - last.z) < 15)) return;
  gps3D.routeAt = { x, z, t: now };
  route3D.pts[0] = { x, z };
  rebuildRoute3D();
}
function setRouteEnd3D(x, z) {
  dropHidden3D();
  if (!route3D.pts.length && gps3D.pos) return routeFromMe3D(x, z);
  if (!route3D.pts.length) { route3D.pts = [{ x, z }]; toast('Укажите точку отправления (ПКМ → Маршрут отсюда)'); }
  else if (route3D.pts.length === 1) route3D.pts.push({ x, z });
  else route3D.pts[route3D.pts.length - 1] = { x, z };
  rebuildRoute3D();
}
function addRouteVia3D(x, z) {
  dropHidden3D();
  if (route3D.pts.length < 2) return setRouteEnd3D(x, z);
  route3D.pts.splice(route3D.pts.length - 1, 0, { x, z });
  rebuildRoute3D();
}
// Список точек маршрута: порядок обхода ↑ ↓, удаление промежуточных точек ✕
function renderRoutePoints3D() {
  const box = $('rt-points');
  if (!box) return;
  const P = route3D.pts;
  if (P.length < 2) { box.innerHTML = ''; return; }
  const label = (i) => (i === 0 ? 'А' : i === P.length - 1 ? 'Б' : String(i));
  box.innerHTML = P.map((p, i) => `<div class="rt-pt">
      <span class="rt-pt-n">${label(i)}</span>
      <span class="rt-pt-c">${Math.round(p.x)} ${Math.round(p.z)}</span>
      <button data-act="up" data-i="${i}" ${i < 2 ? 'disabled' : ''} title="Раньше в маршруте">↑</button>
      <button data-act="down" data-i="${i}" ${i === 0 || i > P.length - 2 ? 'disabled' : ''} title="Позже в маршруте">↓</button>
      <button data-act="del" data-i="${i}" ${i === 0 || i === P.length - 1 ? 'disabled' : ''} title="Удалить точку">✕</button>
    </div>`).join('');
}
$('rt-points').onclick = (e) => {
  const b = e.target.closest('button[data-act]');
  if (!b) return;
  const i = +b.dataset.i, P = route3D.pts;
  if (b.dataset.act === 'up' && i >= 2) [P[i - 1], P[i]] = [P[i], P[i - 1]];
  else if (b.dataset.act === 'down' && i <= P.length - 2 && i >= 1) [P[i], P[i + 1]] = [P[i + 1], P[i]];
  else if (b.dataset.act === 'del' && i >= 1 && i <= P.length - 2) P.splice(i, 1);
  else return;
  rebuildRoute3D();
};
function routeTime3D(res) {
  return route3D.mode === 'foot' ? (res.eta?.walk || 0) : (res.eta?.car || 0);
}
function routeDiff3D(res, base) {
  const R = window.DZ_ROUTER;
  const dd = res.dist - base.dist, dt = routeTime3D(res) - routeTime3D(base);
  const distTxt = dd >= 1000
    ? `+${(dd / 1000).toFixed(1).replace('.', ',')} км`
    : `+${Math.max(0, Math.round(dd))} м`;
  if (Math.abs(dt) < 30) return distTxt;
  return `${distTxt} · ${dt > 0 ? '+' : '−'}${R.fmtTime(Math.abs(dt))}`;
}
function renderRouteAlts3D() {
  const box = $('rt-alts');
  const R = window.DZ_ROUTER;
  if (!box || !R) return;
  if (!route3DAlts || route3DAlts.length < 2) { box.hidden = true; box.innerHTML = ''; return; }
  const pick = route3D.pick === 1 ? 1 : 0;
  const base = route3DAlts[0];
  box.hidden = false;
  box.innerHTML = route3DAlts.map((r, i) => {
    const diff = i === 0 ? '' : ` <span class="rt-diff">${routeDiff3D(r, base)}</span>`;
    return `<button type="button" class="rt-alt${i === pick ? ' on' : ''}" data-pick="${i}">`
      + `<b>${i + 1} · ${R.fmtDist(r.dist)}</b>`
      + `<small>${R.fmtTime(routeTime3D(r))}${diff}</small></button>`;
  }).join('');
}
function addAltRoute3D() {
  if (!route3DAlts || route3DAlts.length < 2 || !route3DGroup) return;
  const pick = route3D.pick === 1 ? 1 : 0;
  const other = route3DAlts[pick === 1 ? 0 : 1];
  if (!other || !other.pts || other.pts.length < 2) return;
  const verts = [];
  for (let i = 1; i < other.pts.length; i++) {
    const a = other.pts[i - 1], b = other.pts[i];
    const d = Math.hypot(b.x - a.x, b.z - a.z), steps = Math.max(1, Math.ceil(d / 18));
    for (let s = i === 1 ? 0 : 1; s <= steps; s++) {
      const t = s / steps, x = a.x + (b.x - a.x) * t, z = a.z + (b.z - a.z) * t;
      verts.push(x, groundY(x, z) + 0.45, -z);
    }
  }
  const geo = new THREE.BufferGeometry();
  geo.setAttribute('position', new THREE.Float32BufferAttribute(verts, 3));
  route3DGroup.add(new THREE.Line(geo, new THREE.LineBasicMaterial({ color: 0xc4b5fd, transparent: true, opacity: 0.85 })));
}
function rebuildRoute3D() {
  if (route3DGroup) { disposeRoute3DGroup(route3DGroup); route3DGroup = null; }
  const R = window.DZ_ROUTER;
  if (!R || !route3D.pts.length || !W || !STEP) { wipeRoute3D(); return; }
  const plan = JSON.stringify([route3D.fromMe ? route3D.pts.slice(1) : route3D.pts, route3D.mode, !!route3D.fromMe]);
  if (route3DPlanKey && plan !== route3DPlanKey) route3D.pick = 0;
  route3DPlanKey = plan;
  if (route3D.pick !== 1) route3D.pick = 0;
  R.saveRoute(KEY, route3D);
  if (route3D.off) { wipeRoute3D(); return; }
  route3DGroup = new THREE.Group();
  // Маяки А / промежуточные / Б
  route3D.pts.forEach((pt, idx) => {
    const isA = idx === 0, isB = idx === route3D.pts.length - 1 && route3D.pts.length > 1;
    if (isA && route3D.fromMe && gps3D.on) return; // старт = голубой GPS-маяк
    const col = isA ? 0x22c55e : isB ? 0xef4444 : 0x3b82f6;
    const gy = groundY(pt.x, pt.z);
    const pole = new THREE.Mesh(
      new THREE.CylinderGeometry(0.45, 0.45, 22, 8),
      new THREE.MeshBasicMaterial({ color: col })
    );
    pole.position.set(pt.x, gy + 11, -pt.z);
    route3DGroup.add(pole);
  });

  $('rt-car').classList.toggle('on', route3D.mode === 'car');
  $('rt-foot').classList.toggle('on', route3D.mode === 'foot');
  $('rt-me').classList.toggle('on', !!route3D.fromMe);
  $('route-card').hidden = false;
  renderRoutePoints3D();

  if (route3D.pts.length < 2) {
    route3DAlts = [];
    renderRouteAlts3D();
    $('rt-summary').innerHTML = 'Точка <b>А</b> выбрана.<small>ПКМ по земле → «Маршрут сюда»</small>';
    $('rt-next').hidden = true;
    scene.add(route3DGroup);
    updateTurnHint3D();
    return;
  }
  route3DAlts = R.findRouteOptions(KEY, route3D.pts, route3D.mode, MAP_DATA && MAP_DATA.places);
  if (route3D.pick >= route3DAlts.length) route3D.pick = 0;
  R.saveRoute(KEY, route3D);
  const res = route3DAlts[route3D.pick] || null;
  route3DRes = res;
  if (!res) {
    route3DAlts = [];
    renderRouteAlts3D();
    $('rt-summary').innerHTML = 'Для этой карты дорожный граф не собран.';
    $('rt-next').hidden = true;
    scene.add(route3DGroup);
    return;
  }
  // Одна линия на весь маршрут, цвет дороги задан в вершинах. Пройденное скрывает setDrawRange:
  // раньше каждые 8 метров создавалась своя линия на каждый отрезок, тысячи объектов.
  const verts = [], cols = [], at = [];
  let along = 0;
  for (const seg of res.segs) {
    const col = new THREE.Color(R.CLS_COLOR[seg.cls] || '#38bdf8');
    seg.pts.forEach(([x1, z1], i) => {
      const [x0, z0] = i ? seg.pts[i - 1] : [x1, z1];
      const d = Math.hypot(x1 - x0, z1 - z0), steps = i ? Math.max(1, Math.ceil(d / 18)) : 1;
      for (let s = 1; s <= steps; s++) {
        const t = s / steps, x = x0 + (x1 - x0) * t, z = z0 + (z1 - z0) * t;
        verts.push(x, groundY(x, z) + 0.75, -z);
        cols.push(col.r, col.g, col.b);
        at.push(along + d * t);
      }
      along += d;
    });
  }
  const geo = new THREE.BufferGeometry();
  geo.setAttribute('position', new THREE.Float32BufferAttribute(verts, 3));
  geo.setAttribute('color', new THREE.Float32BufferAttribute(cols, 3));
  const line = new THREE.Line(geo, new THREE.LineBasicMaterial({ vertexColors: true, depthTest: true }));
  line.userData.at = at;
  route3DGroup.add(line);
  route3DGroup.userData.line = line;
  addAltRoute3D();
  scene.add(route3DGroup);
  renderRouteAlts3D();
  $('rt-summary').hidden = true;
  $('rt-summary').innerHTML = '';
  const firstMv = res.maneuvers[0];
  if (firstMv) {
    $('rt-next').textContent = `${firstMv.dir} ${firstMv.text} (${R.fmtDist(firstMv.dist)})`;
    $('rt-next').hidden = false;
  } else {
    $('rt-next').hidden = true;
  }
  route3DAlong = 0;
  updateTurnHint3D();
  if (gps3D.on && gps3D.pos) updateRouteProgress3D();
}

let route3DAlong = 0;
function updateRouteProgress3D() {
  const R = window.DZ_ROUTER, line = route3DGroup && route3DGroup.userData.line;
  if (!route3DRes || !gps3D.pos || !R || !line) return;
  const loc = R.locateOnRoute(route3DRes.pts, gps3D.pos[0], gps3D.pos[1]);
  const along = loc && loc.off < 45 ? loc.along : 0;
  if (Math.abs(along - route3DAlong) < 8 && !(along === 0 && route3DAlong !== 0)) return;
  route3DAlong = along;
  const at = line.userData.at;
  let lo = 0, hi = at.length - 1;
  while (lo < hi) { const m = (lo + hi) >> 1; if (at[m] < along) lo = m + 1; else hi = m; }
  const from = Math.max(0, lo - 1);
  line.geometry.setDrawRange(from, at.length - from);
}
$('rt-alts')?.addEventListener('click', (e) => {
  const b = e.target.closest('button[data-pick]');
  if (!b) return;
  const pick = +b.dataset.pick;
  if (pick === (route3D.pick || 0)) return;
  route3D.pick = pick;
  rebuildRoute3D();
});
$('rt-car').onclick = () => { route3D.mode = 'car'; rebuildRoute3D(); };
$('rt-foot').onclick = () => { route3D.mode = 'foot'; rebuildRoute3D(); };
$('rt-swap').onclick = () => { if (route3D.pts.length >= 2) { route3D.fromMe = false; route3D.pts.reverse(); rebuildRoute3D(); } };
$('rt-me').onclick = () => {
  if (route3D.fromMe) { route3D.fromMe = false; rebuildRoute3D(); }
  else routeFromMe3D();
};
$('rt-clear').onclick = clearRoute3D;

function openMenu3D(e) {
  const pt = pickGround(e.clientX, e.clientY);
  if (!pt) return;
  const [x, z] = pt;
  const m = $('ctx');
  m.innerHTML = '';
  const item = (text, fn, cls) => {
    const d = document.createElement('div');
    if (cls) d.className = cls;
    d.textContent = text;
    if (fn) d.onclick = () => { hideMenu(); fn(); };
    m.append(d);
  };
  const fmt = `${grid(x)} ${grid(z)}`;
  if (gps3D.pos) item('📡 Маршрут от меня сюда', () => routeFromMe3D(x, z));
  item(`X ${String(Math.round(x)).padStart(5, '0')}  Y ${String(Math.round(z)).padStart(5, '0')}  ·  ${fmt}`, null, 'head');
  item('🚩 Маршрут отсюда', () => setRouteStart3D(x, z));
  item('🏁 Маршрут сюда', () => setRouteEnd3D(x, z));
  if (route3D.pts.length >= 2) item('➕ Через эту точку', () => addRouteVia3D(x, z));
  item('📍 Поставить метку', () => addMark3D(x, z));
  item('🗺 2D-карта с этого места', () => { location.href = `index.html#${KEY}/7/${Math.round(x)}/${Math.round(z)}`; });
  item('📏 Измерить отсюда', () => startRuler3D(x, z));
  if (ruler3D.on) item('✔ Закончить измерение', finishRuler3D);
  else if (ruler3D.pts.length) item('✖ Убрать линейку', resetRuler3D);
  item('📋 Копировать координаты', () => copyText(fmt));
  item('📋 Копировать в метрах', () => copyText(`${Math.round(x)} ${Math.round(z)}`));
  item('🎯 Перелететь сюда', () => goTo(x, z));
  m.classList.add('on');
  m.style.left = Math.min(e.clientX, window.innerWidth - m.offsetWidth - 6) + 'px';
  m.style.top = Math.min(e.clientY, window.innerHeight - m.offsetHeight - 6) + 'px';
}

// ---------------- режим прогулки (персонаж докачивается по нажатию 🚶) ----------------
let walkMode = false, walkBusy = false, walkFP = false, walkCamDist = 5.5;
let charObj = null, charHead = null, charMixer = null, charActs = {}, charCur = null;
const charPos = new THREE.Vector3();
let charYaw = 0;

const charLoader = $('charLoader'), charFill = $('charFill'), charPct = $('charPct'), charSub = $('charSub');
function setCharLoad(pct, sub) {
  const p = Math.max(0, Math.min(100, Math.round(pct)));
  charLoader.classList.add('on');
  charFill.style.width = p + '%';
  charPct.textContent = p + '%';
  if (sub) charSub.textContent = sub;
}
const nextFrame = () => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)));

async function ensureCharacter() {
  if (charObj) return charObj;
  const btn = $('btnWalk');
  walkBusy = true;
  btn.textContent = '⏳';
  setCharLoad(2, 'Загрузка загрузчика GLB...');
  await nextFrame();
  try {
    const { GLTFLoader } = await import('./vendor/three/addons/loaders/GLTFLoader.js');
    setCharLoad(5, 'Скачивание модели персонажа...');
    const gltf = await new GLTFLoader().loadAsync('data/3d/character/character.glb', ev => {
      if (ev.lengthComputable && ev.total > 0) {
        const dl = ev.loaded / ev.total;
        if (dl >= 1) {
          setCharLoad(85, 'Распаковка геометрии и текстур...');
        } else {
          setCharLoad(5 + dl * 78, `Скачивание: ${(ev.loaded / 1e6).toFixed(1)} / ${(ev.total / 1e6).toFixed(1)} МБ`);
        }
      } else {
        setCharLoad(45, `Скачивание: ${(ev.loaded / 1e6).toFixed(1)} МБ...`);
      }
    });
    setCharLoad(92, 'Сборка анимаций и шейдеров...');
    await nextFrame();
    charObj = gltf.scene;
    charObj.visible = false;
    charHead = null;
    charObj.traverse(o => { if (o.isBone && !charHead && /(^|:)Head$/.test(o.name)) charHead = o; });
    scene.add(charObj);
    charMixer = new THREE.AnimationMixer(charObj);
    for (const clip of gltf.animations || []) charActs[clip.name] = charMixer.clipAction(clip);

    setCharLoad(93, 'Загрузка текстур в видеокарту...');
    await nextFrame();
    const texKeys = ['map', 'normalMap', 'roughnessMap', 'metalnessMap', 'emissiveMap', 'aoMap'];
    charObj.traverse(o => {
      if (!o.isMesh) return;
      o.frustumCulled = false;
      for (const m of [].concat(o.material)) for (const k of texKeys) if (m[k]) renderer.initTexture(m[k]);
    });
    setCharLoad(95, 'Компиляция шейдеров персонажа...');
    await nextFrame();
    // compile() пропускает невидимые объекты
    charObj.visible = true;
    try { await renderer.compileAsync(charObj, camera, scene); } catch { renderer.compile(charObj, camera, scene); }
    charObj.visible = false;
    return charObj;
  } finally {
    walkBusy = false;
    btn.textContent = '🚶';
  }
}

function toggleWalkView() {
  if (!walkMode) return;
  walkFP = !walkFP;
  applyViewModel();
  $('btnView').textContent = walkFP ? '1-е лицо' : '3-е лицо';
  updateWalkCam();
}
// В 1-м лице голова схлопывается (кость Head → 0), тело и ноги остаются видимыми
function applyViewModel() {
  if (!charObj) return;
  charObj.visible = true;
  if (charHead) charHead.scale.setScalar(walkFP ? 0.0001 : 1);
}
$('btnView').onclick = toggleWalkView;

let charVelY = 0, charJumping = false;

function setCharAnim(name) {
  if (!charMixer) return;
  const next = charActs[name] || null;
  if (!next) {
    if (name === 'idle' && charCur) { charCur.paused = true; charCur.time = 0; }
    return;
  }
  next.paused = false;
  if (name === 'jump') {
    next.setLoop(THREE.LoopOnce, 1);
    next.clampWhenFinished = true;
    if (charCur && charCur !== next) charCur.fadeOut(0.1);
    next.reset().fadeIn(0.1).play();
    charCur = next;
    return;
  }
  if (charCur !== next) {
    if (charCur) charCur.fadeOut(0.18);
    next.reset().fadeIn(0.18).play();
    charCur = next;
  }
}

function toggleWalk() {
  if (!W || walkBusy) return;
  const btn = $('btnWalk'), vBtn = $('btnView');
  if (walkMode) {
    walkMode = false;
    if (charObj) charObj.visible = false;
    btn.classList.remove('on');
    vBtn.style.display = 'none';
    showSpeed();
    return;
  }
  setCharLoad(charObj ? 50 : 2, charObj ? 'Спавн персонажа на земле...' : 'Подготовка режима прогулки...');
  nextFrame().then(() => ensureCharacter()).then(async () => {
    setCharLoad(96, 'Спавн персонажа и подгрузка окружения...');
    await nextFrame();
    walkMode = true;
    btn.classList.add('on');
    vBtn.style.display = '';
    vBtn.textContent = walkFP ? '1-е лицо' : '3-е лицо';
    charPos.set(camera.position.x, groundY(camera.position.x, -camera.position.z), camera.position.z);
    charYaw = look.yaw + Math.PI;
    look.pitch = walkFP ? 0 : -0.25;
    charObj.position.copy(charPos);
    charObj.rotation.y = charYaw;
    applyViewModel();
    charVelY = 0; charJumping = false;
    setCharAnim('idle');
    speedEl.textContent = 'Прогулка · WASD — шаг · Shift — бег · Space — прыжок · V — 1-е/3-е лицо · Мышь — обзор';
    updateWalkCam();
    setCharLoad(98, 'Первый кадр и окружение вокруг персонажа...');
    if (charMixer) charMixer.update(0);
    renderer.render(scene, camera);
    await nextFrame();
    await nextFrame();
    setCharLoad(100, 'Готово');
    await nextFrame();
    charLoader.classList.remove('on');
  }).catch(e => {
    charLoader.classList.remove('on');
    statusEl.textContent = 'Не удалось загрузить персонажа: ' + (e.message || e);
  });
}
$('btnWalk').onclick = toggleWalk;

function updateWalkCam() {
  if (walkFP) {
    // глаза чуть впереди головы: тело остаётся под камерой и видно при взгляде вниз
    const fx = Math.sin(look.yaw) * 0.18, fz = Math.cos(look.yaw) * 0.18;
    camera.position.set(charPos.x + fx, charPos.y + 1.6, charPos.z + fz);
    applyLook();
    return;
  }
  const cp = Math.cos(look.pitch), sp = Math.sin(look.pitch);
  const cx = charPos.x + Math.sin(look.yaw) * cp * walkCamDist;
  const cz = charPos.z + Math.cos(look.yaw) * cp * walkCamDist;
  const cy = Math.max(charPos.y + 1.5 - sp * walkCamDist, groundY(cx, -cz) + 0.6);
  camera.position.set(cx, cy, cz);
  camera.lookAt(charPos.x, charPos.y + 1.45, charPos.z);
  clampCamera();
}

function walkStep(dt) {
  let mx = 0, mz = 0;
  if (keys.has('KeyW')) mz -= 1;
  if (keys.has('KeyS')) mz += 1;
  if (keys.has('KeyD')) mx += 1;
  if (keys.has('KeyA')) mx -= 1;
  const moving = mx !== 0 || mz !== 0;
  const running = moving && (keys.has('ShiftLeft') || keys.has('ShiftRight'));
  if (keys.has('Space') && !charJumping) {
    charVelY = 5.6;
    charJumping = true;
    setCharAnim('jump');
  }
  if (moving) {
    const len = Math.hypot(mx, mz); mx /= len; mz /= len;
    const sy = Math.sin(look.yaw), cy = Math.cos(look.yaw);
    const wx = mx * cy + mz * sy, wz = -mx * sy + mz * cy;
    const spd = running ? 6.2 : 2.3;
    charPos.x = Math.min(Math.max(charPos.x + wx * spd * dt, 2), W.size - 2);
    charPos.z = Math.min(Math.max(charPos.z + wz * spd * dt, -(W.size - 2)), -2);
    const targetYaw = Math.atan2(wx, wz);
    let diff = targetYaw - charYaw;
    while (diff > Math.PI) diff -= 2 * Math.PI;
    while (diff < -Math.PI) diff += 2 * Math.PI;
    charYaw += diff * Math.min(1, dt * 12);
    charObj.rotation.y = charYaw;
  }
  const gy = groundY(charPos.x, -charPos.z);
  if (charJumping) {
    charVelY -= 15.5 * dt;
    charPos.y += charVelY * dt;
    if (charPos.y <= gy) {
      charPos.y = gy;
      charVelY = 0;
      charJumping = false;
    }
  } else {
    charPos.y = gy;
    setCharAnim(moving ? (running ? 'run' : 'walk') : 'idle');
  }
  charObj.position.copy(charPos);
  if (charMixer) charMixer.update(dt);
  updateWalkCam();
}

// ---------------- экран первой загрузки ----------------
const loaderEl = $('loader'), loadFill = $('loadFill'), loadPct = $('loadPct'), loadSub = $('loadSub');
function setLoad(pct, sub) {
  if (!loaderEl) return;
  const p = Math.max(0, Math.min(100, Math.round(pct)));
  loadFill.style.width = p + '%';
  loadPct.textContent = p + '%';
  if (sub) loadSub.textContent = sub;
}
function hideLoader() {
  if (!loaderEl) return;
  loaderEl.classList.add('hide');
  setTimeout(() => loaderEl.remove(), 400);
}

// ---------------- запуск ----------------
const firstVisit = !sessionStorage.getItem('dz3d.loaded.' + KEY);
async function main() {
  if ((RENDER || !firstVisit) && loaderEl) loaderEl.remove();
  if (firstVisit) setLoad(5, 'Загрузка описания мира...');
  const get = async f => { const r = await fetch(BASE + f); if (!r.ok) throw new Error(`нет ${BASE + f} — запустите tools\\export_3d.py`); return r; };
  [W, MODELS, TEX] = await Promise.all([get('world.json').then(r => r.json()), get('models.json').then(r => r.json()),
                                        get('textures.json').then(r => r.json())]);
  setLoad(20, 'Загрузка карты высот...');
  const q = new Uint16Array(await (await get(W.dem.file)).arrayBuffer());
  DEM = new Float32Array(q.length);
  const k = (W.dem.max - W.dem.min) / 65535;
  for (let i = 0; i < q.length; i++) DEM[i] = W.dem.min + q[i] * k;
  CH = W.chunk; NCH = W.n; STEP = W.dem.step;
  MODELS.forEach((m, i) => { m.id = i; });
  document.title = `DayzHelper 3D — ${W.title}`;
  $('title').innerHTML = `${W.title} <span>3D</span>`;
  fetch('/api/version', { cache: 'no-store' }).then((r) => r.ok ? r.json() : null).then((d) => {
    const el = $('app-ver');
    if (el && d && d.version) el.textContent = 'Версия: ' + d.version;
  }).catch(() => {});
  setLoad(32, 'Построение рельефа...');
  buildTerrainIndex();
  buildFarTerrain();
  if (RENDER) {
    const gl = renderer.getContext(), ext = gl.getExtension('WEBGL_debug_renderer_info');
    fetch('/render/log', { method: 'POST', body: 'GPU: ' + (ext ? gl.getParameter(ext.UNMASKED_RENDERER_WEBGL) : '?') });
    return renderTiles().catch(e => fetch('/render/log', { method: 'POST', body: 'ОШИБКА: ' + (e.stack || e) }));
  }

  if (!readHash()) goTo(W.size * 0.43, W.size * 0.16);
  window.addEventListener('hashchange', readHash);
  showSpeed();
  buildGrid3D();
  loadMapData().then(() => {
    if (MAP_DATA) { initFilters(); rebuildMarkers(); restoreLootHi3(); adoptHostFilters3(); }
    window.DZ_PEER_POS = () => {
      if (!gps3D.on || !gps3D.pos || (REMOTE_3D && !gps3D.live)) return null;
      const heading = gps3D.course && typeof gps3D.course.arrow === 'number' ? gps3D.course.arrow : null;
      return { x: gps3D.pos[0], z: gps3D.pos[1], h: heading };
    };
    if (window.DZPeers) {
      DZPeers.onChange(() => rebuildMarkers());
      if (DZPeers.ensureOn() || DZPeers.enabled()) DZPeers.start();
    }
    if (window.DZMarks) {
      DZMarks.onChange(() => rebuildMarkers());
      DZMarks.start(KEY);
      if (window.DZPeers ? DZPeers.enabled() : localStorage.getItem('dzmap.peer_on') === '1') {
        let own = [];
        try { own = JSON.parse(localStorage.getItem('dzmap.marks.' + KEY) || '[]'); } catch {}
        DZMarks.publishAll(KEY, own).catch(() => {});
      }
    }
    const saved = window.DZ_ROUTER && DZ_ROUTER.loadSaved(KEY);
    if (saved && saved.pts && saved.pts.length) { route3D = saved; rebuildRoute3D(); }
    // Трансляция: на компьютере поменялись ник, метки или маршрут
    window.DZShare?.onChange((peerChanged) => {
      if (peerChanged) { window.DZPeers?.start(); window.DZMarks?.start(KEY); }
      rebuildMarkers();
      adoptHostFilters3();
      if (window.DZ_ROUTER && DZShare.takeRoute(KEY)) {
        route3D = DZ_ROUTER.loadSaved(KEY) || { pts: [], mode: 'car' };
        gps3D.reach = {};
        rebuildRoute3D();
      }
    });
  });
  setInterval(saveHash, 1000);
  setInterval(releaseUnused, 10000);

  if (firstVisit) {
    // ждём стартовые чанки и модели, затем текстуры; полоса показывает обе стадии
    const t0 = performance.now();
    let idleTicks = 0;
    while (performance.now() - t0 < 90000) {
      const totalCh = chunks.size || 1;
      let doneCh = 0;
      for (const ch of chunks.values()) if (ch.models) doneCh++;
      const geoDone = doneCh === totalCh && active === 0 && queue.length === 0;
      const texRatio = texTotal ? texDone / texTotal : 1;
      if (!geoDone) setLoad(35 + (doneCh / totalCh) * 35, `Загрузка чанков и моделей (${doneCh}/${totalCh})...`);
      else setLoad(70 + texRatio * 30, `Загрузка текстур (${texDone}/${texTotal})...`);
      if (geoDone && texDone >= texTotal) {
        if (++idleTicks >= 3) break;
      } else idleTicks = 0;
      await sleep(100);
    }
    rebuildInstances();
    setLoad(100, 'Готово');
    hideLoader();
    sessionStorage.setItem('dz3d.loaded.' + KEY, '1');
  }
}

const clock = new THREE.Clock();
let frames = 0, fpsT = 0, fps = 0, lastRebuild = 0;
// При слежении за GPS камера едет непрерывно: реже перестраиваем инстансы, иначе падает FPS
let rebuildDist2 = 144, rebuildGap = 150;
function setFollowRebuildMode(on) {
  rebuildDist2 = on ? 3600 : 144;   // 60 м вместо 12 м
  rebuildGap = on ? 600 : 150;      // мс
}
let lastMX = 1e9, lastMY = 1e9, lastMZ = 1e9, lastYaw = 1e9, lastPitch = 1e9;
function syncClipPlanes() {
  const above = Math.max(0, camera.position.y - groundY(camera.position.x, -camera.position.z));
  const near = Math.max(0.8, Math.min(20, above * 0.05));
  const far = Math.max(prof.fog[1] + 1000, above + 3000);
  if (Math.abs(camera.near - near) / camera.near > 0.15 || Math.abs(camera.far - far) > 200) {
    camera.near = near;
    camera.far = far;
    camera.updateProjectionMatrix();
    markersDirty = true;
  }
}
function animate() {
  requestAnimationFrame(animate);
  const dt = Math.min(clock.getDelta(), 0.1);
  if (W && STEP) {
    if (walkMode) walkStep(dt); else fly(dt);
    stepGps3D(dt);
    stepFriend3D();
    syncClipPlanes();
    updateChunks(false);
    camera.getWorldDirection(camDir);
    if (camDir.dot(cullDir) < CULL_TURN || camera.position.distanceToSquared(rebuildPos) > rebuildDist2) dirty = true;
    const now = performance.now();
    if (dirty && now - lastRebuild > rebuildGap) { lastRebuild = now; rebuildInstances(); }
  }
  renderer.render(scene, camera);
  const p = camera.position;
  const markerMove = Math.hypot(p.x - lastMX, p.y - lastMY, p.z - lastMZ);
  const markerTurn = Math.abs(look.yaw - lastYaw) + Math.abs(look.pitch - lastPitch);
  if (markersDirty || markerMove > 0.45 || markerTurn > 0.006) {
    lastMX = p.x; lastMY = p.y; lastMZ = p.z; lastYaw = look.yaw; lastPitch = look.pitch;
    markersDirty = false;
    updateMarkers();
  }
  frames++; fpsT += dt;
  if (fpsT > 0.5) {
    fps = Math.round(frames / fpsT); frames = 0; fpsT = 0;
    if (W && STEP) {
      const loaded = MODELS.reduce((s, m) => s + (m.ready ? 1 : 0), 0);
      statusEl.textContent = `${fps} к/с · чанков ${chunks.size} · моделей ${loaded} · объектов ${instCount} · вызовов ${renderer.info.render.calls}`;
      showCoords();
    }
  }
}
// ---------- Live GPS в 3D (из tools/live_tracker.py) ----------
const GPS_URL_3D = '/pos';
const REMOTE_3D = !['127.0.0.1', 'localhost', '::1'].includes(location.hostname);
let hostFilterSig3 = '';
function adoptHostFilters3() {
  if (!REMOTE_3D || !window.DZShare || !DZShare.filters) return;
  const f = DZShare.filters();
  if (!f || !Object.keys(f).length) return;
  const sig = JSON.stringify(f);
  if (sig === hostFilterSig3) return;
  hostFilterSig3 = sig;
  const wasHi = F.lootHi || '';
  if ('places' in f) F.places = !!f.places;
  if ('grid' in f) F.grid = !!f.grid;
  if ('tiers' in f) F.tiers = !!f.tiers;
  if (typeof f.tiersOpacity === 'number') F.tiersOpacity = f.tiersOpacity;
  if ('marks' in f) F.marks = !!f.marks;
  if (Array.isArray(f.events)) F.events = new Set(f.events.map(String));
  if (Array.isArray(f.zones)) F.zones = new Set(f.zones.map(String));
  if (Array.isArray(f.usages)) F.usages = new Set(f.usages.map(String));
  if (Array.isArray(f.cats)) F.cats = new Set(f.cats.map(String));
  if (Array.isArray(f.folded)) F.folded = f.folded.map(String);
  if (typeof f.lootHi === 'string') F.lootHi = f.lootHi;
  saveUIState();
  if (grid3D) grid3D.visible = F.grid;
  syncTiers();
  if (fillFilters3) fillFilters3();
  rebuildMarkers();
  if ((F.lootHi || '') !== wasHi) {
    if (F.lootHi) restoreLootHi3();
    else clearLootHi3(false);
  }
}
const gps3D = { on: false, follow: true, timer: null, grp: null, pos: null, lastPos: null, errShown: false, routeAt: null, reach: {}, course: null, target: null, disp: null };

function routeTrip3D() {
  const R = window.DZ_ROUTER;
  if (!R || !route3DRes || !(route3DRes.dist >= 0)) return null;
  const pos = gps3D.disp || gps3D.pos;
  const loc = pos ? R.locateOnRoute(route3DRes.pts, pos[0], pos[1]) : null;
  const along = loc && loc.off < 45 ? loc.along : 0;
  const left = Math.max(0, route3DRes.dist - along);
  const scale = left / Math.max(1, route3DRes.dist);
  return {
    left,
    pct: Math.max(0, Math.min(100, (along / Math.max(1, route3DRes.dist)) * 100)),
    car: scale * (route3DRes.eta?.car || 0),
    run: left / 5.5,
    walk: left / 2.3,
    mode: route3D.mode === 'foot' ? 'foot' : 'car',
  };
}

let navPubAt3D = 0, navPubKey3D = '';
function publishNav3D(turn, trip) {
  if (REMOTE_3D) return;
  const q = !trip
    ? 'set=1&on=0'
    : `set=1&on=1&left=${trip.left.toFixed(0)}&pct=${trip.pct.toFixed(1)}&car=${trip.car.toFixed(0)}&run=${trip.run.toFixed(0)}&walk=${trip.walk.toFixed(0)}&mode=${trip.mode}`
      + (turn
        ? `&man=1&dist=${turn.dist.toFixed(1)}&ang=${Number(turn.ang || 0).toFixed(1)}&text=${encodeURIComponent(turn.text || '')}`
        : '&man=0&dist=0&ang=0');
  const now = performance.now();
  if (q === navPubKey3D && now - navPubAt3D < 200) return;
  navPubKey3D = q;
  navPubAt3D = now;
  ping3D('/api/nav?' + q);
}

function updateTurnHint3D() {
  const box = $('turn-hint');
  if (box) box.hidden = true;
  const R = window.DZ_ROUTER;
  const pos = gps3D.disp || gps3D.pos;
  const turn = R && route3DRes && pos && gps3D.on
    ? R.wrongWay(gps3D.course, route3DRes.pts, pos[0], pos[1], performance.now()) || R.nextTurn(route3DRes.pts, pos[0], pos[1], KEY) : null;
  const show = !!(turn && turn.off <= 45 && turn.dist <= 100);
  const trip = routeTrip3D();
  const sum = $('rt-summary');
  if (sum && trip) {
    sum.hidden = true;
    sum.innerHTML = '';
  } else if (sum) {
    sum.hidden = false;
  }
  publishNav3D(show ? turn : null, trip);
}

function stepGps3D(dt) {
  if (!gps3D.on || !gps3D.target) return;
  const R = window.DZ_ROUTER;
  if (!gps3D.disp || !gps3D.from || Math.hypot(gps3D.target[0] - gps3D.disp[0], gps3D.target[1] - gps3D.disp[1]) > 450) {
    gps3D.disp = gps3D.target.slice();
  } else {
    const u = Math.min(1.35, (performance.now() - (gps3D.fixAt || 0)) / Math.max(1, gps3D.fixDur || 1));
    gps3D.disp[0] = gps3D.from[0] + (gps3D.target[0] - gps3D.from[0]) * u;
    gps3D.disp[1] = gps3D.from[1] + (gps3D.target[1] - gps3D.from[1]) * u;
  }
  if (R && gps3D.course) R.stepCourse(gps3D.course, dt);
  const [x, z] = gps3D.disp;
  const y = typeof groundY === 'function' ? groundY(x, z) : 0;
  const g = gps3D.grp || (gps3D.grp = makeBeacon3D(0x00d2ff));
  g.position.set(x, isFinite(y) ? y : 0, -z);
  if (gps3D.course && typeof gps3D.course.arrow === 'number') g.rotation.y = -gps3D.course.arrow * Math.PI / 180;
  g.visible = true;
  if (gps3D.follow && !who3D()) followCam3D(x, z, y, gps3D.course && typeof gps3D.course.shown === 'number' ? gps3D.course.shown : null);
  gps3D.pos = [x, z];
  if (performance.now() - navPubAt3D >= 200) updateTurnHint3D();
}

// Друг, за которым следим: метка, стрелка и камера едут за ним
let friendGrp3D = null;
function stepFriend3D() {
  const f = who3D() ? DZPeerBar.track() : null;
  if (friendGrp3D) friendGrp3D.visible = !!f;
  if (!f) return;
  const y = groundY(f.x, f.z), gy = isFinite(y) ? y : 0;
  const g = friendGrp3D || (friendGrp3D = makeBeacon3D(0xff2fc4));
  g.position.set(f.x, gy, -f.z);
  g.userData.arrow.visible = f.h != null;
  if (f.h != null) g.rotation.y = -f.h * Math.PI / 180;
  g.visible = true;
  if (friendPin3D && (friendPin3D.x !== f.x || friendPin3D.z !== -f.z)) {
    friendPin3D.x = f.x; friendPin3D.y = gy + 16; friendPin3D.z = -f.z;
    markersDirty = true;
  }
  if (gps3D.follow) followCam3D(f.x, f.z, y, f.h);
}

function followCam3D(x, z, y, heading) {
    const gy = isFinite(y) ? y : 0;
    const yaw = heading == null ? look.yaw : -heading * Math.PI / 180;
    if (route3D.mode === 'car') {
      if (walkMode && !walkFP && typeof charPos !== 'undefined') {
        charPos.set(x, gy, -z);
        charYaw = yaw + Math.PI;
        look.yaw = yaw;
        look.pitch = -0.55;
        walkCamDist = 11.7;
        applyLook();
      } else {
        const cx = x + Math.sin(yaw) * 10.0;
        const cz = -z + Math.cos(yaw) * 10.0;
        const cy = Math.max(gy, groundY(cx, -cz)) + 10.0;
        camera.position.set(cx, cy, cz);
        look.yaw = yaw;
        look.pitch = -0.55;
        applyLook();
      }
    } else if (gps3D.lastPos) {
      camera.position.x += x - gps3D.lastPos[0];
      camera.position.z -= z - gps3D.lastPos[1];
    } else {
      camera.position.set(x, gy + 120, -z + 120);
    }
    gps3D.lastPos = [x, z];
    markersDirty = true;
}

function makeBeacon3D(color) {
  const g = new THREE.Group();
  // Плоское кольцо под игроком
  const ring = new THREE.Mesh(
    new THREE.RingGeometry(2.4, 3.2, 24),
    new THREE.MeshBasicMaterial({ color, side: THREE.DoubleSide, transparent: true, opacity: 0.85, depthTest: false })
  );
  ring.rotation.x = -Math.PI / 2;
  ring.position.y = 1.2;
  ring.renderOrder = 20;
  // Плоская 3D-стрелка (шеврон), указывающая на север (-Z при rotation.y = 0)
  const shp = new THREE.Shape();
  shp.moveTo(0, 4.2);
  shp.lineTo(2.6, -2.4);
  shp.lineTo(0, -1.0);
  shp.lineTo(-2.6, -2.4);
  shp.closePath();
  const arrow = new THREE.Mesh(
    new THREE.ShapeGeometry(shp),
    new THREE.MeshBasicMaterial({ color, side: THREE.DoubleSide, depthTest: false })
  );
  arrow.rotation.x = -Math.PI / 2;
  arrow.position.y = 1.5;
  arrow.renderOrder = 21;
  g.add(ring, arrow);
  g.userData.arrow = arrow;
  g.visible = false;
  scene.add(g);
  return g;
}

function updateGpsUi3D() {
  const b = $('gps-toggle'), f = $('gps-follow');
  const on = REMOTE_3D ? !!gps3D.live : gps3D.on;   // GPS работает на компьютере: показываем, как там на самом деле
  if (b) { b.classList.toggle('on', on); b.textContent = on ? '📡 GPS вкл' : '📡 Live GPS'; }
  if (f) { f.style.display = gps3D.on || who3D() ? '' : 'none'; f.classList.toggle('on', gps3D.follow); }
}

async function pollGps3D() {
  if (!gps3D.on || gps3D.busy) return;   // ответ ещё в пути: очередь запросов не копим
  gps3D.busy = true;
  try {
    const r = await fetch(GPS_URL_3D, { cache: 'no-store' });
    if (!r.ok) { await r.arrayBuffer(); throw new Error('HTTP ' + r.status); }
    const d = await r.json();
    gps3D.errShown = false;
    const live = d.running !== false;
    if (live !== gps3D.live) { gps3D.live = live; if (REMOTE_3D) updateGpsUi3D(); }
    if (d.ok && typeof d.x === 'number' && typeof d.z === 'number') {
      const fixTs = typeof d.ts === 'number' && d.ts > 0 ? d.ts : performance.now() / 1000;
      if (gps3D.fixTs && fixTs + 0.001 < gps3D.fixTs) return;
      if (gps3D.fixTs !== fixTs) {
        const next = [d.x, d.z];
        if (!gps3D.disp || Math.hypot(d.x - gps3D.disp[0], d.z - gps3D.disp[1]) > 450) {
          gps3D.disp = next.slice();
          gps3D.from = next.slice();
          gps3D.fixDur = 1;
        } else {
          gps3D.from = gps3D.disp.slice();
          const gap = gps3D.fixTs ? Math.min(0.8, Math.max(0.12, fixTs - gps3D.fixTs)) : 0.35;
          gps3D.fixDur = gap * 1000;
        }
        gps3D.target = next;
        gps3D.fixAt = performance.now();
        gps3D.fixTs = fixTs;
      }
      gps3D.pos = [d.x, d.z];
      if (window.DZ_ROUTER) {
        if (!gps3D.course) gps3D.course = DZ_ROUTER.createCourse();
        DZ_ROUTER.noteCourse(gps3D.course, d.x, d.z, typeof d.heading === 'number' ? d.heading : null, performance.now(), route3DRes && route3DRes.pts, d.facing);
      }
      if (!gps3D.disp) stepGps3D(0.016);
      followRouteFromMe3D();
      if (!route3D.fromMe) updateRouteProgress3D();
    }
  } catch {
    if (!gps3D.errShown) {
      gps3D.errShown = true;
      toast('Live GPS не отвечает — нажми 📡 Live GPS ещё раз', 4500);
    }
  } finally {
    gps3D.busy = false;
  }
}

const GPS_KEY_3D = 'dzmap.gps';
function saveGpsPref3D() {
  try {
    const prev = JSON.parse(localStorage.getItem(GPS_KEY_3D) || '{}');
    localStorage.setItem(GPS_KEY_3D, JSON.stringify({ ...prev, on: gps3D.on, follow: gps3D.follow }));
  } catch {}
}

const followMode3D = () => setFollowRebuildMode(gps3D.follow && (gps3D.on || !!who3D()));
function toggleGps3D() {
  if (!gps3D.on && window.DZNick?.need()) { DZNick.ask(() => { if (!gps3D.on) toggleGps3D(); }); return; }
  gps3D.on = !gps3D.on;
  gps3D.errShown = false;
  followMode3D();
  if (gps3D.on) {
    if (!REMOTE_3D) ping3D('/api/gps/start');
    gps3D.lastPos = null;
    pollGps3D();
    gps3D.timer = setInterval(pollGps3D, 100);
  } else {
    if (!REMOTE_3D) ping3D('/api/gps/stop');
    clearInterval(gps3D.timer); gps3D.timer = null;
    if (gps3D.grp) gps3D.grp.visible = false;
    gps3D.pos = null; gps3D.lastPos = null; gps3D.target = null; gps3D.disp = null; gps3D.course = null;
    updateTurnHint3D();
  }
  updateGpsUi3D();
  saveGpsPref3D();
  if (route3D.fromMe) rebuildRoute3D();
}

function lookDown3D() {   // камера смотрит на игрока сверху, как её ставит setFollow3D
  look.yaw = 0; look.pitch = -Math.PI / 4;
  applyLook();
}
// Список друзей (peers_bar.js): показать друга, вернуться к себе, маршрут к другу
window.DZ_PEER_VIEW = {
  // mine — нажали здесь. Иначе выбор пришёл с другого экрана, и «Следить» придёт оттуда же
  go(mine) {
    if (walkMode) toggleWalk();
    if (mine) gps3D.follow = true;
    lookDown3D();
    rebuildMarkers();
    setFollow3D(gps3D.follow);
    if (mine) shareFollow3D();
  },
  home(quiet) {
    const here = gps3D.on && gps3D.pos;
    if (here && !quiet) gps3D.follow = true;
    if (here && gps3D.follow) lookDown3D();
    rebuildMarkers();
    setFollow3D(gps3D.follow);
    if (!quiet) shareFollow3D();
    return !!here;
  },
  route: (p) => routeFromMe3D(p.x, p.z),
  rot: () => -look.yaw * 180 / Math.PI,
  toast,
};

// Num 4 из приложения: та же команда, что сворачивает боковую панель на 2D
let cmdSeq3D = -1, cmdBusy3D = false;
async function pollCmds3D() {
  if (cmdBusy3D) return;   // по Wi-Fi ответ идёт дольше 200 мс: второй запрос принёс бы ту же команду
  cmdBusy3D = true;
  try {
    const r = await fetch(REMOTE_3D ? '/api/cmds?after=' + cmdSeq3D : '/api/cmds', { cache: 'no-store' });
    if (!r.ok) { await r.arrayBuffer(); if (appCmds !== true) appCmds = false; return; }
    appCmds = true;
    const d = await r.json();
    if (REMOTE_3D) { cmdSeq3D = d.seq ?? -1; window.DZShare?.note(d); }
    for (const c of (d.cmds || [])) {
      if (c === 'map_side') $('hud').classList.toggle('collapsed');
      else if (c === 'map_gps') $('gps-toggle')?.click();
      else if (c === 'gps_on' || c === 'gps_off') toast(c === 'gps_on' ? '📡 Live GPS включён' : '📡 Live GPS выключен');
      else if (c === 'map_route') toggleRoute3D();
      else if (c === 'map_alt') switchAltRoute3D();
      else if (c.startsWith('route_to:')) routeToGameCursor3D(c);
      else if (c === 'gps_start' || c === 'gps_stop') {
        if (gps3D.on !== (c === 'gps_start')) toggleGps3D();
        else ping3D(gps3D.on ? '/api/gps/start' : '/api/gps/stop');
      }
      else if (c === 'map_follow') $('gps-follow')?.click();
      else if (c === 'follow_on' || c === 'follow_off') { if (gps3D.follow !== (c === 'follow_on')) $('gps-follow')?.click(); }
      else if (c === 'rot_on' || c === 'rot_off') {   // «Курс» есть только в 2D: запоминаем для неё
        try {
          const prev = JSON.parse(localStorage.getItem(GPS_KEY_3D) || '{}');
          localStorage.setItem(GPS_KEY_3D, JSON.stringify({ ...prev, rot: c === 'rot_on' }));
        } catch {}
      }
      else if (window.DZPeerBar) DZPeerBar.command(c);
    }
  } catch {
    if (appCmds !== true) appCmds = false;
  } finally {
    cmdBusy3D = false;
  }
}
pollCmds3D();
setInterval(pollCmds3D, 200);

// Второе устройство: GPS включается на компьютере
let hostGpsAt3D = 0;
async function hostGps3D(on) {
  if (performance.now() - hostGpsAt3D < 2500) return;   // прошлое нажатие ещё выполняется
  hostGpsAt3D = performance.now();
  try {
    const r = await fetch(on ? '/api/gps/start' : '/api/gps/stop', { cache: 'no-store' });
    const d = await r.json();
    if (d.ok) toast(on ? '📡 Включаю GPS на компьютере…' : '📡 Live GPS выключен');
    else if (d.why === 'nick') toast('Сначала задайте игровой никнейм на компьютере: откройте там карту', 5000);
    else toast('Сначала включите Live GPS на компьютере: там нужно один раз обвести мини-карту', 5000);
  } catch { toast('Компьютер не отвечает'); }
}
$('gps-toggle')?.addEventListener('click', () => (REMOTE_3D ? hostGps3D(!gps3D.live) : toggleGps3D()));
$('gps-follow')?.addEventListener('click', () => {
  if (REMOTE_3D && gps3D.follow && !gps3D.live && !who3D()) { hostGps3D(true); return; }   // уже включено, не хватает только GPS
  setFollow3D(!gps3D.follow);
  shareFollow3D();
  if (REMOTE_3D && gps3D.follow && !who3D()) {
    if (!gps3D.live) hostGps3D(true);
    else if (!gps3D.pos) toast('GPS ещё ищет мини-карту в игре');
  }
});
// «Следить» и выбранный друг общие для компьютера и второго устройства
let followHold3D = 0;
function shareFollow3D() {
  followHold3D = performance.now() + 2500;   // пока компьютер не ответил, его старое состояние не слушаем
  ping3D('/api/buttons?follow=' + (gps3D.follow ? 1 : 0) + '&who=' + encodeURIComponent(who3D()));
}
function setFollow3D(on) {
  gps3D.follow = on;
  followMode3D();
  updateGpsUi3D();
  saveGpsPref3D();
  const f = who3D() ? DZPeerBar.track() : null;
  const at = who3D() ? f && [f.x, f.z] : gps3D.pos;
  gps3D.lastPos = null;
  if (gps3D.follow && at) {
    const [x, z] = at;
    const y = typeof groundY === 'function' ? groundY(x, z) : 0;
    camera.position.set(x, (isFinite(y) ? y : 0) + 120, -z + 120);
    gps3D.lastPos = [x, z];
    markersDirty = true;
  }
}
async function pollFollow3D() {
  try {
    const r = await fetch('/api/view', { cache: 'no-store' });
    const d = await r.json();
    if (performance.now() < followHold3D) return;
    if (typeof d.who === 'string' && window.DZPeerBar) DZPeerBar.setWho(d.who);
    if (typeof d.follow === 'boolean' && d.follow !== gps3D.follow) setFollow3D(d.follow);
  } catch {}
}
if (REMOTE_3D) setInterval(pollFollow3D, 500);

// Восстановление Live GPS после обновления страницы
try {
  const gp = JSON.parse(localStorage.getItem(GPS_KEY_3D) || 'null');
  if (gp) {
    if (typeof gp.follow === 'boolean') gps3D.follow = gp.follow;
    if (gp.on && !REMOTE_3D) setTimeout(() => { if (!gps3D.on) toggleGps3D(); }, 500);
  }
} catch {}
if (REMOTE_3D) setTimeout(() => { if (!gps3D.on) toggleGps3D(); }, 500);
else shareFollow3D();
if (who3D()) { followMode3D(); updateGpsUi3D(); }   // пришли из 2D, где смотрели на друга
window.DZNick?.onSet(() => { if (window.DZPeers && DZPeers.ensureOn()) DZPeers.start(); });
// Полный экран нужен только на втором устройстве. При переходе 2D/3D браузер его сбрасывает.
if (REMOTE_3D && document.fullscreenEnabled) {
  $('full-row').style.display = '';
  $('btnFull').onclick = () => {
    $('btnFull').blur();
    if (document.fullscreenElement) document.exitFullscreen();
    else document.documentElement.requestFullscreen().catch(() => {});
  };
  document.addEventListener('fullscreenchange', () => {
    $('btnFull').classList.toggle('on', !!document.fullscreenElement);
    $('btnFull').textContent = document.fullscreenElement ? 'Выйти из полного экрана' : 'Во весь экран';
  });
}

main().catch(err => { statusEl.textContent = 'Ошибка: ' + err.message; console.error(err); });
if (!RENDER) animate();
