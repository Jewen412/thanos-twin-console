// 可爱版车间小控制台前端逻辑
const $ = id => document.getElementById(id);
let STATE = null, TASKS = null, TREND = null, ROUTE = null, VALID = null;

const api = async (p, opt) => {
  const r = await fetch(p, opt);
  try { return await r.json(); } catch (e) { return {}; }
};
const post = p => api(p, { method: "POST" });
const esc = s => String(s == null ? "" : s);
const fmt = n => (n == null || n === "" || isNaN(n)) ? "-" : Number(n).toFixed(1);

// ------------------------------------------------------------------ 页签
document.querySelectorAll("#tabs button").forEach(btn => {
  btn.onclick = () => {
    document.querySelectorAll("#tabs button").forEach(b => b.classList.remove("active"));
    document.querySelectorAll(".tab").forEach(t => t.classList.add("hidden"));
    btn.classList.add("active");
    $("tab-" + btn.dataset.tab).classList.remove("hidden");
    loadTab(btn.dataset.tab);
  };
});

function activeTab() {
  return document.querySelector("#tabs button.active").dataset.tab;
}

// ------------------------------------------------------------------ 顶部状态条
function renderBar(s) {
  const src = s.running ? "live" : "standby";
  $("status-bar").innerHTML =
    `<span><span>数据源:</span> <b>${src}</b></span>
     <span><span>会话:</span> <b>${s.running ? "运行中" : "已停止"}</b></span>
     <span><span>run_id:</span> <b>${esc(s.run_id)}</b></span>
     <span><span>elapsed:</span> <b>${fmt(s.elapsed_s)} s</b></span>
     <span><span>ticks:</span> <b>${s.ticks}</b></span>
     <span><span>任务:</span> <b>${s.task_count}</b></span>
     <span><span>告警:</span> <b>${s.alarm_count}</b></span>
     <span><span>重规划:</span> <b>${s.reroute_count}</b></span>
     <span><span>故障设备:</span> <b>${esc((s.faulted || []).join(", "))}</b></span>`;
}

// ------------------------------------------------------------------ 概览
function renderOverview(s) {
  const t = s.thresholds || {};
  const stats = [
    ["任务数", s.task_count], ["故障/已处理设备", s.faulted.length + "/" + s.handled.length],
    ["告警事件", s.alarm_count], ["重规划事件", s.reroute_count],
    ["阈值 温度报警", t.temperature_alarm_c + " °C"], ["阈值 振动报警", t.vibration_alarm_mm_s + " mm/s"],
    ["机器人位姿", `x=${s.robot_pose.x}, y=${s.robot_pose.y}`], ["已重规划路径", s.reroute_count],
  ];
  $("overview-stats").innerHTML = stats.map(([k, v]) =>
    `<div class="stat"><div class="k">${k}</div><div class="v">${esc(v)}</div></div>`).join("");

  $("overview-machines").innerHTML = s.machines.map(m => {
    const r = m.readings || {};
    const line = (sig, label) => r[sig]
      ? `<div class="row"><span>${label}:</span><span>${esc(r[sig].value)} ${esc(r[sig].unit)}</span></div>` : "";
    return `<div class="machine">
      <h4>${esc(m.label)} <span class="tag ${m.status}">${m.status}</span></h4>
      ${line("temperature", "温度")}${line("vibration", "振动")}${line("status", "状态读数")}
    </div>`;
  }).join("");
}

// ------------------------------------------------------------------ 任务与路径
function fillTaskSelect() {
  const preserve = el => { const v = el.value; return () => { if (v && [...el.options].some(o => o.value === v)) el.value = v; }; };
  const sel = $("sel-task"), selG = $("sel-graphic-task"), selM = $("sel-machine"),
        selT = $("sel-trend-machine"), selF = $("sel-fault");
  const keepTask = preserve(sel), keepGraphic = preserve(selG), keepM = preserve(selM),
        keepT = preserve(selT), keepF = preserve(selF);
  const opts = (TASKS || []).map(t => `<option value="${t.task_id}">${t.task_id} · ${esc(t.source)} → ${esc(t.target)}</option>`).join("");
  sel.innerHTML = opts; selG.innerHTML = opts; keepTask(); keepGraphic();
  selM.innerHTML = (STATE ? STATE.machines.map(m => `<option value="${m.id}">${esc(m.label)}</option>`).join("") : "");
  selT.innerHTML = (STATE ? STATE.machines.map(m => `<option value="${m.id}">${esc(m.label)}</option>`).join("") : "");
  selF.innerHTML = "<option value=\"\">无</option>" +
    (STATE ? STATE.machines.map(m => `<option value="${m.id}">${esc(m.label)}</option>`).join("") : "");
  keepM(); keepT(); keepF();
}

function renderTaskTable() {
  const tbody = $("task-table").querySelector("tbody");
  tbody.innerHTML = (TASKS || []).map(t => `<tr>
    <td>${t.task_id}</td><td>${esc(t.name)}</td><td>${esc(t.initial_target)}</td>
    <td>${esc(t.target)}</td><td>${fmt(t.initial_length_mm)}</td><td>${fmt(t.length_mm)}</td>
    <td>${t.revision}</td><td>${t.detour_ratio}</td><td>${esc(t.note)}</td></tr>`).join("");
}

function planSVG(path, stations) {
  const pts = path.waypoints.map(p => `${p.x},${p.y}`).join(" ");
  const start = path.waypoints[0], end = path.waypoints[path.waypoints.length - 1];
  const kindColor = { cnc: "#ffc9d6", cmm: "#c9ecd2", raw_buffer: "#fde7c2", finished_belt: "#e6d6f7", warehouse: "#c2e6f5" };
  const half = 450;
  const blocks = (stations || []).map(st => {
    const c = kindColor[st.kind] || "#eee";
    const stroke = st.blocked ? "#ff9a9e" : "#d8b8c6";
    return `<rect x="${st.x_mm - half}" y="${st.y_mm - half}" width="${half * 2}" height="${half * 2}" rx="160" fill="${c}" fill-opacity="0.85" stroke="${stroke}" stroke-width="${st.blocked ? 28 : 14}"/>
      <text x="${st.x_mm}" y="${st.y_mm - half - 90}" text-anchor="middle" fill="#7a5a68" font-size="150">${st.id}</text>`;
  }).join("");
  return `<svg viewBox="0 0 7000 6000">
    <rect x="0" y="0" width="7000" height="6000" fill="#fffafc"/>
    ${blocks}
    <line x1="0" y1="6000" x2="7000" y2="6000" stroke="#ffd6e2"/>
    <polyline points="${pts}" fill="none" stroke="#ff8fb3" stroke-width="26" stroke-linejoin="round" stroke-linecap="round"/>
    <circle cx="${start.x}" cy="${start.y}" r="260" fill="#8fd9a8"/>
    <circle cx="${end.x}" cy="${end.y}" r="260" fill="#7db8f0"/>
  </svg>`;
}

function renderPathSVG(path, stations) {
  const box = $("path-svg");
  if (!path || !path.waypoints || !path.waypoints.length) { box.innerHTML = "<div class='note'>无可视化路径</div>"; return; }
  box.innerHTML = planSVG(path, stations) +
    `<div class="note">路径长度 ${fmt(path.length_mm)} mm · 直线 ${fmt(path.straight_mm)} mm · 绕行比 ${path.detour_ratio} · 航点 ${path.waypoint_count}</div>`;
}

async function loadPath() {
  const id = $("sel-task").value;
  if (!id) return;
  const res = await api("/api/path?task_id=" + id);
  if (res.path) renderPathSVG(res.path, res.stations);
}

// ------------------------------------------------------------------ 趋势
function renderTrend() {
  if (!TREND) return;
  const dev = Object.keys(TREND.series || {})[0];
  const s = TREND.series[dev];
  $("trend-meta").textContent = `设备 ${dev} · ${TREND.signal} · 窗口 ${TREND.window}s · 点数 ${s.count} · min ${s.min} · avg ${s.avg} · max ${ s.max} · 最新 ${s.latest}`;
  if (!s.points.length) { $("trend-svg").innerHTML = "<div class='note'>暂无数据</div>"; return; }
  const W = 1000, H = 260, P = 30;
  const vs = s.points.map(p => p.v);
  const min = Math.min(...vs), max = Math.max(...vs);
  const t0 = s.points[0].t, t1 = s.points[s.points.length - 1].t || t0 + 1;
  const X = t => P + (t - t0) / (t1 - t0 || 1) * (W - 2 * P);
  const Y = v => H - P - (v - min) / (max - min || 1) * (H - 2 * P);
  const line = s.points.map(p => `${X(p.t).toFixed(0)},${Y(p.v).toFixed(0)}`).join(" ");
  let th = "";
  if (TREND.threshold != null) {
    const yt = Math.min(H - P, Math.max(P, Y(TREND.threshold)));
    th = `<line x1="${P}" y1="${yt}" x2="${W - P}" y2="${yt}" stroke="#ff9a9e" stroke-width="2" stroke-dasharray="10,8"/>
      <text x="${W - P}" y="${yt - 12}" text-anchor="end" fill="#ff9a9e" font-size="13">告警阈值 ${TREND.threshold}</text>`;
  }
  $("trend-svg").innerHTML = `<svg viewBox="0 0 ${W} ${H}">
    ${th}
    <polyline points="${line}" fill="none" stroke="#ff8fb3" stroke-width="2.5"/>
    ${s.points.map(p => `<circle cx="${X(p.t)}" cy="${Y(p.v)}" r="4" fill="#ff8fb3"/>`).join("")}
  </svg>`;
}

async function loadTrend() {
  const m = $("sel-trend-machine").value, sig = $("sel-signal").value, w = $("sel-window").value;
  TREND = await api(`/api/sensors/trend?machine=${encodeURIComponent(m)}&signal=${sig}&window=${w}`);
  renderTrend();
}

// ------------------------------------------------------------------ 日志
function renderLogs() {
  const L = VALID ? null : null;
  api("/api/logs").then(logs => {
    $("alarm-table").querySelector("tbody").innerHTML = (logs.alarms || []).map(a => `<tr>
      <td><span class="pill ALM">${a.event_id}</span></td><td>${esc(a.time)}</td><td>${esc(a.machine_id)}</td>
      <td>${esc(a.sensor_type)}</td><td>${esc(a.value)}</td><td>${esc(a.threshold)}</td>
      <td>${esc(a.reason)}</td><td>${esc(a.source)}</td></tr>`).join("");
    $("reroute-table").querySelector("tbody").innerHTML = (logs.reroutes || []).map(r => `<tr>
      <td><span class="pill RER">${r.event_id}</span></td><td>${esc(r.time)}</td><td>${esc(r.machine_id)}</td>
      <td>${esc(r.reason)}</td><td>${esc(r.task)}</td><td>${esc(r.old_target)} → ${esc(r.new_target)}</td>
      <td>${esc(r.length_change_mm)}</td><td>${fmt(r.distance_mm)}</td><td>${esc(r.note)}</td></tr>`).join("");
    $("event-log").textContent = (logs.event_log || []).join("\n");
  });
}

// ------------------------------------------------------------------ 验证
function renderValidation() {
  VALID = VALID || {};
  const rows = [
    ["独立验证", `${VALID.validation.passed}/${VALID.validation.checks} PASS, failed=${VALID.validation.failed} ${VALID.validation.overall}`],
    ["交付 mission", `run_id=${VALID.mission.task_count} 任务 · ${VALID.mission.paths} 路径 · ${VALID.mission.sensor_rows} 传感行 · ${VALID.mission.alarm_events} 告警 · ${VALID.mission.reroute_events} 重规划`],
    ["告警/重规划", `最大绕行比 ${VALID.mission.max_detour_ratio}`],
    ["GUI 运行模式", VALID.gui.mode],
  ];
  $("validation-table").querySelector("tbody").innerHTML = rows.map(([k, v]) =>
    `<tr><td>${k}</td><td>${esc(v)}</td></tr>`).join("");
  $("validation-mission").textContent = JSON.stringify(VALID.mission, null, 2);
  $("validation-gui").textContent = JSON.stringify(VALID.gui, null, 2);
  $("validation-files").innerHTML = Object.values(VALID.files).map(f =>
    `<span class="chip">${esc(f)}</span>`).join("");
}

// ------------------------------------------------------------------ 图形
async function loadGraphicsPreview() {
  const task = $("sel-graphic-task").value;
  const box = $("graphics-preview");
  if (!task) { box.innerHTML = "<div class='note'>请先选择任务</div>"; return; }
  const res = await api("/api/path?task_id=" + encodeURIComponent(task));
  if (res && res.path && res.path.waypoints && res.path.waypoints.length) {
    box.innerHTML = planSVG(res.path, res.stations) +
      `<div class="note">🖼️ 预览：${esc(task)} · ${esc(res.task.source)} → ${esc(res.task.target)} · 路径 ${fmt(res.path.length_mm)} mm · 绕行比 ${res.path.detour_ratio}</div>`;
  } else {
    box.innerHTML = "<div class='note'>暂无可预览图形</div>";
  }
}

async function loadGraphics() {
  const opt = await api("/api/graphics/options");
  $("sel-resolution").innerHTML = opt.resolutions.map(r => `<option>${r}</option>`).join("");
  $("sel-clearance").innerHTML = opt.clearances.map(c => `<option>${c}</option>`).join("");
  const task = $("sel-graphic-task").value;
  const meta = await api("/api/graphics/meta?task_id=" + encodeURIComponent(task));
  $("graphics-meta").textContent = `${meta.algorithm} 栅格重算 · 场地 ${opt.floor.x_min}–${opt.floor.x_max} × ${opt.floor.y_min}–${opt.floor.y_max} mm · ${opt.note}`;
  $("layer-table").querySelector("tbody").innerHTML = meta.layers.map(l => `<tr>
    <td><input type="checkbox" ${l.visible ? "checked" : ""}/></td>
    <td>${l.name}</td><td>${l.linetype}</td><td>${l.color_aci}</td>
    <td><span class="chip" style="color:${l.color_hex}">${l.color_hex}</span></td><td>${l.visible ? "visible" : "hidden"}</td></tr>`).join("");
  loadGraphicsPreview();
}

// ------------------------------------------------------------------ A* 路线
function renderRoute() {
  if (!ROUTE) return;
  const s = ROUTE.summary;
  const stats = [
    ["A* 路径总长", s.astar_total_mm + " mm"], ["基线总长", s.baseline_total_mm + " mm"],
    ["节省", s.saved_mm + " mm (" + s.saved_pct + "%)"], ["A* 展开节点", s.expanded],
    ["生成节点", s.generated], ["搜索耗时", s.elapsed_ms + " ms"],
  ];
  $("route-stats").innerHTML = stats.map(([k, v]) =>
    `<div class="stat"><div class="k">${k}</div><div class="v">${esc(v)}</div></div>`).join("");
  $("route-table").querySelector("tbody").innerHTML = ROUTE.astar.rows.map(r => `<tr>
    <td>${r.rank}</td><td>${r.task_id}</td><td>${esc(r.name)}</td>
    <td>${esc(r.source)} → ${esc(r.target)}</td><td>${fmt(r.path_mm)}</td><td>${fmt(r.deadhead_mm)}</td>
    <td>${fmt(r.cumulative_mm)}</td><td>${(r.prerequisites || []).join(", ") || "—"}</td></tr>`).join("");
}

// ------------------------------------------------------------------ 加载调度
async function loadTab(tab) {
  if (tab === "tasks") { renderTaskTable(); loadPath(); }
  if (tab === "trend") loadTrend();
  if (tab === "logs") renderLogs();
  if (tab === "validation") { VALID = await api("/api/validation"); renderValidation(); }
  if (tab === "graphics") loadGraphics();
  if (tab === "route") { ROUTE = await api("/api/process-route"); renderRoute(); }
  if (tab === "scene3d") { if (window.initTwinScene) window.initTwinScene(); }
  if (tab === "intel") loadIntel();
}

async function refresh() {
  try {
    STATE = await api("/api/state");
    TASKS = (await api("/api/tasks")).tasks;
    renderBar(STATE); renderOverview(STATE); fillTaskSelect();
    if (activeTab() === "tasks") { renderTaskTable(); loadPath(); }
    if (activeTab() === "intel") loadIntel();
  } catch (e) { /* 瞬时断连：等下一周期再刷新 */ }
}

// ------------------------------------------------------------------ 事件绑定
$("btn-start").onclick = async () => { await post("/api/session/start"); refresh(); };
$("btn-stop").onclick = async () => { await post("/api/session/stop"); refresh(); };
$("btn-reset").onclick = async () => { await post("/api/session/reset"); refresh(); };
$("btn-alarm").onclick = async () => {
  await post("/api/alarm", { method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ machine: $("sel-machine").value, type: $("sel-alarm-type").value }) });
  refresh();
};
$("btn-refresh-path").onclick = loadPath;
$("btn-query-trend").onclick = loadTrend;
$("btn-regen").onclick = loadGraphics;
$("btn-default-params").onclick = loadGraphics;
$("sel-graphic-task").onchange = loadGraphicsPreview;
$("btn-download-route").onclick = () => {
  if (!ROUTE) return;
  const head = ["rank", "task_id", "name", "source", "target", "path_mm", "deadhead_mm", "cumulative_mm", "prerequisites"];
  const csv = [head.join(",")].concat(ROUTE.astar.rows.map(r =>
    head.map(h => Array.isArray(r[h]) ? r[h].join(";") : r[h]).join(","))).join("\n");
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([csv], { type: "text/csv" }));
  a.download = "process_route.csv"; a.click();
};

refresh();
setInterval(refresh, 1500);
