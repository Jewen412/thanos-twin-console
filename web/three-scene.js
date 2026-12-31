// 3D 几何孪生场景：Three.js 参数化建模 + 状态变色 + 运动联动
// 数据来自 /api/state（设备类型/坐标/状态），AGV 轨迹来自 /api/path。
import * as THREE from 'three';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';

const container = document.getElementById('scene3d');

const COLOR = { RUNNING: 0x5cb85c, WARNING: 0xffd27d, ALARM: 0xd9534f };
const GRAY = 0x9aa0a6;
const ACCENT = 0x8fd9d4;

let scene, camera, renderer, controls, clock, agv;
let machines = {};          // id -> { group, bodyMat, spin: [], rollers: [], kind, running }
let pathPts = [];           // AGV 路径（示意坐标，z 对应车间 y）
let agvT = 0;
let inited = false;
let refreshTimer = null;

function colorFor(status) {
  if (status === 'ALARM') return COLOR.ALARM;
  if (status === 'WARNING') return COLOR.WARNING;
  return COLOR.RUNNING;
}

function makeLabel(text) {
  const c = document.createElement('canvas');
  c.width = 180; c.height = 44;
  const x = c.getContext('2d');
  x.fillStyle = '#5a4452'; x.font = 'bold 22px sans-serif';
  x.textAlign = 'center'; x.textBaseline = 'middle';
  x.fillText(text, 90, 22);
  const tex = new THREE.CanvasTexture(c);
  const sp = new THREE.Sprite(new THREE.SpriteMaterial({ map: tex, depthTest: false }));
  sp.scale.set(7, 1.7, 1);
  return sp;
}

function bodyMaterial(color) {
  return new THREE.MeshStandardMaterial({ color, roughness: 0.55, metalness: 0.25 });
}
function grayMaterial() {
  return new THREE.MeshStandardMaterial({ color: GRAY, roughness: 0.5, metalness: 0.3 });
}

// --- 参数化设备建模 -------------------------------------------------------
function buildCNC(bodyMat) {
  const g = new THREE.Group();
  const spin = [];
  const body = new THREE.Mesh(new THREE.BoxGeometry(3, 2.2, 3), bodyMat);
  body.position.y = 1.1; g.add(body);
  const door = new THREE.Mesh(new THREE.BoxGeometry(2.4, 1.6, 0.12),
    new THREE.MeshStandardMaterial({ color: ACCENT, roughness: 0.5 }));
  door.position.set(0, 1.1, 1.52); g.add(door);
  const head = new THREE.Mesh(new THREE.BoxGeometry(1.2, 0.7, 1.2), grayMaterial());
  head.position.y = 2.5; g.add(head);
  const spindle = new THREE.Mesh(new THREE.CylinderGeometry(0.32, 0.32, 1.0, 16), grayMaterial());
  spindle.position.y = 1.9; g.add(spindle); spin.push(spindle);
  const chuck = new THREE.Mesh(new THREE.CylinderGeometry(0.22, 0.22, 0.3, 16), grayMaterial());
  chuck.position.y = 1.3; g.add(chuck); spin.push(chuck);
  const footGeo = new THREE.CylinderGeometry(0.18, 0.18, 0.3, 10);
  [[-1.2, -1.2], [1.2, -1.2], [-1.2, 1.2], [1.2, 1.2]].forEach(([fx, fz]) => {
    const f = new THREE.Mesh(footGeo, grayMaterial());
    f.position.set(fx, 0.15, fz); g.add(f);
  });
  return { group: g, spin, rollers: [] };
}

function buildCMM(bodyMat) {
  const g = new THREE.Group();
  const colGeo = new THREE.BoxGeometry(0.5, 3, 0.5);
  const c1 = new THREE.Mesh(colGeo, bodyMat); c1.position.set(-1.5, 1.5, 0);
  const c2 = new THREE.Mesh(colGeo, bodyMat); c2.position.set(1.5, 1.5, 0);
  const beam = new THREE.Mesh(new THREE.BoxGeometry(3.5, 0.5, 0.5), bodyMat);
  beam.position.y = 3;
  const carriage = new THREE.Mesh(new THREE.BoxGeometry(0.8, 0.6, 0.8), grayMaterial());
  carriage.position.set(0, 2.6, 0);
  const probe = new THREE.Mesh(new THREE.CylinderGeometry(0.08, 0.08, 1.2, 10), grayMaterial());
  probe.position.y = 1.7;
  g.add(c1, c2, beam, carriage, probe);
  return { group: g, spin: [], rollers: [] };
}

function buildWarehouse(bodyMat) {
  const g = new THREE.Group();
  const body = new THREE.Mesh(new THREE.BoxGeometry(3, 3.4, 3), bodyMat);
  body.position.y = 1.7; g.add(body);
  const shelfGeo = new THREE.BoxGeometry(2.6, 0.12, 2.6);
  for (let i = 0; i < 3; i++) {
    const shelf = new THREE.Mesh(shelfGeo, grayMaterial());
    shelf.position.y = 0.9 + i * 1.0; g.add(shelf);
  }
  return { group: g, spin: [], rollers: [] };
}

function buildBelt(bodyMat) {
  const g = new THREE.Group();
  const rollers = [];
  const frame = new THREE.Mesh(new THREE.BoxGeometry(5, 0.5, 1.2), grayMaterial());
  frame.position.y = 0.35; g.add(frame);
  const belt = new THREE.Mesh(new THREE.BoxGeometry(4.8, 0.1, 1.0), bodyMat);
  belt.position.y = 0.65; g.add(belt);
  const rollGeo = new THREE.CylinderGeometry(0.16, 0.16, 1.05, 12);
  for (let i = 0; i < 6; i++) {
    const r = new THREE.Mesh(rollGeo, grayMaterial());
    r.rotation.z = Math.PI / 2;
    r.position.set(-2 + i * 0.8, 0.65, 0); g.add(r); rollers.push(r);
  }
  return { group: g, spin: [], rollers };
}

function buildBuffer(bodyMat) {
  const g = new THREE.Group();
  const pallet = new THREE.Mesh(new THREE.BoxGeometry(3, 0.4, 2), grayMaterial());
  pallet.position.y = 0.2; g.add(pallet);
  const stock1 = new THREE.Mesh(new THREE.BoxGeometry(1.2, 0.8, 1.2), bodyMat);
  stock1.position.set(-0.7, 0.8, 0);
  const stock2 = new THREE.Mesh(new THREE.BoxGeometry(1.0, 0.6, 1.0), bodyMat);
  stock2.position.set(0.8, 0.7, 0.2);
  g.add(stock1, stock2);
  return { group: g, spin: [], rollers: [] };
}

function buildMachine(kind, id) {
  const bodyMat = bodyMaterial(COLOR.RUNNING);
  let parts;
  if (kind === 'cnc') parts = buildCNC(bodyMat);
  else if (kind === 'cmm') parts = buildCMM(bodyMat);
  else if (kind === 'warehouse') parts = buildWarehouse(bodyMat);
  else if (kind === 'finished_belt') parts = buildBelt(bodyMat);
  else parts = buildBuffer(bodyMat);
  const label = makeLabel(id);
  label.position.y = 4.3; parts.group.add(label);
  parts.group.traverse(o => { if (o.isMesh) o.frustumCulled = false; });
  parts.bodyMat = bodyMat;
  return parts;
}

function makeAGV() {
  const g = new THREE.Group();
  const body = new THREE.Mesh(new THREE.BoxGeometry(1.2, 0.5, 0.9),
    new THREE.MeshStandardMaterial({ color: 0x7db8f0, roughness: 0.5 }));
  body.position.y = 0.35;
  const cargo = new THREE.Mesh(new THREE.BoxGeometry(0.9, 0.4, 0.7),
    new THREE.MeshStandardMaterial({ color: 0xff8fb3, roughness: 0.5 }));
  cargo.position.y = 0.8;
  g.add(body, cargo);
  g.position.set(5, 0, 40);
  return g;
}

// --- 数据刷新 -------------------------------------------------------------
async function loadPath() {
  try {
    const tasks = await (await fetch('/api/tasks')).json();
    const list = tasks.tasks || [];
    if (!list.length) return;
    const res = await (await fetch('/api/path?task_id=' + encodeURIComponent(list[0].task_id))).json();
    if (res.path && res.path.waypoints && res.path.waypoints.length) {
      pathPts = res.path.waypoints.map(w => ({ x: w.x / 100, z: w.y / 100 }));
    }
  } catch (e) { pathPts = []; }
}

function renderOnce() {
  if (!scene || !renderer || !camera) return;
  scene.updateMatrixWorld(true);
  renderer.render(scene, camera);
}

async function refresh() {
  if (!inited) return;
  let state;
  try { state = await (await fetch('/api/state')).json(); } catch (e) { return; }
  const list = state.machines || [];
  list.forEach(m => {
    let mch = machines[m.id];
    if (!mch) {
      mch = buildMachine(m.kind, m.id);
      scene.add(mch.group);
      machines[m.id] = mch;
    }
    mch.group.position.set(m.x, 0, m.y);
    mch.bodyMat.color.setHex(colorFor(m.status));
    mch.running = m.status === 'RUNNING';
  });
  loadPath();
  renderOnce();
}

// --- AGV 沿路径走动 -------------------------------------------------------
function pointAt(t) {
  if (pathPts.length < 2) return null;
  const segs = [];
  let total = 0;
  for (let i = 0; i < pathPts.length - 1; i++) {
    const a = pathPts[i], b = pathPts[i + 1];
    const len = Math.hypot(b.x - a.x, b.z - a.z);
    segs.push({ a, b, len, acc: total }); total += len;
  }
  if (total <= 0) return pathPts[0];
  const d = t * total;
  for (const s of segs) {
    if (d <= s.acc + s.len) {
      const k = s.len ? (d - s.acc) / s.len : 0;
      return { x: s.a.x + (s.b.x - s.a.x) * k, z: s.a.z + (s.b.z - s.a.z) * k };
    }
  }
  return pathPts[pathPts.length - 1];
}

function updateAGV(dt) {
  if (!agv || pathPts.length < 2) return;
  agvT += dt * 0.12;
  if (agvT > 1) agvT = 0;
  const p = pointAt(agvT);
  if (p) {
    agv.position.set(p.x, 0, p.z);
    const ahead = pointAt(Math.min(1, agvT + 0.01));
    if (ahead) agv.rotation.y = Math.atan2(ahead.x - p.x, ahead.z - p.z);
  }
}

// --- 渲染循环 -------------------------------------------------------------
function animate() {
  requestAnimationFrame(animate);
  const dt = clock.getDelta();
  controls.update();
  Object.values(machines).forEach(m => {
    m.spin.forEach(s => { if (m.running) s.rotation.y += dt * 4; });
    m.rollers.forEach(r => r.rotation.x += dt * 6);
  });
  updateAGV(dt);
  renderer.render(scene, camera);
}

function resize() {
  if (!renderer) return;
  const w = container.clientWidth || 600;
  renderer.setSize(w, 520);
  camera.aspect = w / 520;
  camera.updateProjectionMatrix();
}

function init() {
  if (inited) { resize(); return; }
  scene = new THREE.Scene();
  scene.background = new THREE.Color(0xfffafc);
  camera = new THREE.PerspectiveCamera(55, container.clientWidth / 520, 0.1, 500);
  camera.position.set(30, 38, 52);
  renderer = new THREE.WebGLRenderer({ antialias: true });
  renderer.setSize(container.clientWidth, 520);
  renderer.setPixelRatio(window.devicePixelRatio);
  container.appendChild(renderer.domElement);
  controls = new OrbitControls(camera, renderer.domElement);
  controls.target.set(30, 0, 22.5);
  controls.enableDamping = true;
  scene.add(new THREE.AmbientLight(0xffffff, 0.7));
  const dir = new THREE.DirectionalLight(0xffffff, 0.9);
  dir.position.set(20, 40, 20); scene.add(dir);
  const grid = new THREE.GridHelper(60, 30, 0xffd6e2, 0xffeef3);
  grid.position.set(30, 0, 22.5); scene.add(grid);
  agv = makeAGV(); scene.add(agv);
  clock = new THREE.Clock();
  window.addEventListener('resize', resize);
  inited = true;
  animate();
  refresh();
  refreshTimer = setInterval(refresh, 1500);
}

window.initTwinScene = init;
window.refreshTwinScene = refresh;
