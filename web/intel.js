// 智能孪生页签：健康度 / 趋势预测 / 自适应离群检测 / 处置建议
// 由 app.js 的 loadTab 与 refresh 周期调用 loadIntel()

const intel = { data: null };

async function loadIntel() {
  const r = await fetch("/api/intelligence");
  try { intel.data = await r.json(); } catch (e) { intel.data = null; }
  renderIntelFleet();
  renderIntelMachines();
}

const INTEL_LEVEL_LABEL = {
  healthy: "健康", warning: "亚健康", critical: "高危", fault: "故障"
};
const INTEL_TREND_LABEL = {
  rising: "上升", falling: "下降", stable: "平稳", unknown: "未知"
};

function renderIntelFleet() {
  const box = document.getElementById("intel-fleet");
  if (!box || !intel.data) return;
  const f = intel.data.fleet;
  const cards = [
    ["平均健康度", f.avg_health + " 分"],
    ["健康", f.healthy],
    ["亚健康", f.warning],
    ["高危", f.critical],
    ["故障", f.fault],
    ["风险设备", f.at_risk]
  ];
  box.innerHTML = cards.map(([k, v]) =>
    `<div class="stat"><div class="k">${k}</div><div class="v">${v}</div></div>`
  ).join("");
}

function fcastBlock(sig, f) {
  if (!f) return "";
  const thr = f.breached ? "已越限"
    : (f.seconds_to_threshold != null ? `${f.seconds_to_threshold}s 后超限` : "暂未预测超限");
  const trend = INTEL_TREND_LABEL[f.trend] || f.trend;
  return `<div class="row">
    <span>${sig}</span>
    <span>${trend} · 预测 ${f.projected ?? "-"} · ${thr}</span>
  </div>`;
}

function anomalyBlock(sig, a) {
  if (!a || a.z == null) return "";
  const flag = a.adaptive_flag ? " · 离群" : " · 正常分布";
  return `<div class="row">
    <span>${sig} 离群检测</span>
    <span>z=${a.z}（均值 ${a.mean} / 标准差 ${a.std}）${flag}</span>
  </div>`;
}

function renderIntelMachines() {
  const box = document.getElementById("intel-machines");
  if (!box || !intel.data) return;
  box.innerHTML = intel.data.machines.map(m => {
    const lvl = INTEL_LEVEL_LABEL[m.level] || m.level;
    const fcasts = Object.keys(m.forecast || {}).map(s => fcastBlock(s, m.forecast[s])).join("");
    const anos = Object.keys(m.anomaly || {}).map(s => anomalyBlock(s, m.anomaly[s])).join("");
    const adv = (m.advice || []).map(t => `<li>${t}</li>`).join("");
    const latest = m.latest || {};
    return `<div class="machine intel-card ${m.level}">
      <h4>${m.id} <span class="tag ${m.level}">${lvl}</span>
        ${m.at_risk ? '<span class="pill RER">风险</span>' : ""}
      </h4>
      <div class="intel-health">
        <div class="intel-health-bar"><i style="width:${m.health}%"></i></div>
        <span class="intel-health-num">${m.health} 分</span>
      </div>
      <div class="row"><span>当前读数</span>
        <span>温度 ${latest.temperature ?? "-"} ℃ · 振动 ${latest.vibration ?? "-"} · 状态 ${latest.status ?? "-"}</span>
      </div>
      ${fcasts}
      ${anos}
      <ul class="intel-advice">${adv}</ul>
    </div>`;
  }).join("");
}
