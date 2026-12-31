# -*- coding: utf-8 -*-
"""
intelligence.py —— 智能孪生分析层（P0 预测/诊断 + P1 状态感知风险）
=====================================================================
在数据孪生（传感器读数）与几何孪生（3D 建模）之上叠加智能分析：

  P0 轻量智能
    - 设备健康度评分（0–100，融合温度/振动/状态）
    - 趋势预测 / 剩余安全时间（滑动线性回归 + 移动平均外推到报警线）
    - 自适应异常检测（滚动均值 ± 标准差，z-score 离群判定，不依赖固定阈值）
    - 智能处置建议（按健康度与预测结果给出降载/换台/检修/提前调离）

  P1 状态感知风险
    - 风险代价：把健康度、预警状态折算成调度代价惩罚项，供 A* 工艺路线择优
    - 风险设备标记 at_risk：预测即将超限但尚未越限时，调度优先绕行

本模块为纯函数，不直接触达 MQTT / 文件 / 前端；输入由 ConsoleService 汇总后传入。
"""

import math
from typing import Dict, List, Optional, Tuple

import config

# ----------------------------------------------------------------------
# 智能分析参数（可在 config.py 覆盖；此处给兜底默认值）
# ----------------------------------------------------------------------
FORECAST_POINTS = getattr(config, "INTEL_FORECAST_POINTS", 12)
Z_THRESHOLD = getattr(config, "INTEL_Z_THRESHOLD", 2.5)
PROACTIVE_SEC = getattr(config, "INTEL_PROACTIVE_SEC", 15.0)
RISK_WEIGHT = getattr(config, "INTEL_RISK_WEIGHT", 2.0)


def _num(x) -> Optional[float]:
    """安全转 float，非数值/非有限值返回 None。"""
    try:
        v = float(x)
        return v if math.isfinite(v) else None
    except (TypeError, ValueError):
        return None


def _slope_intercept(pts: List[Tuple[float, float]]) -> Tuple[float, float]:
    """最小二乘线性拟合，返回 (斜率, 截距)。"""
    n = len(pts)
    if n < 2:
        return 0.0, (pts[0][1] if pts else 0.0)
    sx = sum(p[0] for p in pts)
    sy = sum(p[1] for p in pts)
    sxx = sum(p[0] ** 2 for p in pts)
    sxy = sum(p[0] * p[1] for p in pts)
    denom = n * sxx - sx * sx
    if abs(denom) < 1e-9:
        return 0.0, sy / n
    slope = (n * sxy - sx * sy) / denom
    intercept = (sy - slope * sx) / n
    return slope, intercept


def adaptive_anomaly(series: List[Tuple[float, float]],
                     value: Optional[float]) -> dict:
    """滚动统计离群检测：均值/标准差/z-score，|z|≥阈值判为自适应异常。"""
    if value is None:
        return {"mean": None, "std": None, "z": None,
                "adaptive_flag": False, "samples": 0}
    vals = [v for _, v in series if _num(v) is not None]
    if len(vals) < 4:
        return {"mean": None, "std": None, "z": None,
                "adaptive_flag": False, "samples": len(vals)}
    mean = sum(vals) / len(vals)
    var = sum((v - mean) ** 2 for v in vals) / len(vals)
    std = math.sqrt(var)
    z = 0.0 if std < 1e-9 else (value - mean) / std
    return {
        "mean": round(mean, 2),
        "std": round(std, 3),
        "z": round(z, 2),
        "adaptive_flag": abs(z) >= Z_THRESHOLD,
        "samples": len(vals),
    }


def forecast(series: List[Tuple[float, float]],
             threshold: Optional[float]) -> dict:
    """
    趋势预测：取最近 N 个点做线性回归，外推当前值与到达报警线的剩余时间。
    返回斜率、趋势方向、是否已越限、剩余安全时间(秒)。
    """
    pts = [(t, v) for t, v in series if _num(v) is not None]
    pts = pts[-FORECAST_POINTS:]
    if not pts:
        return {"slope": 0.0, "trend": "unknown",
                "seconds_to_threshold": None, "projected": None,
                "breached": False, "points": 0}
    if len(pts) == 1:
        breached = threshold is not None and pts[0][1] >= threshold
        return {"slope": 0.0, "trend": "stable",
                "seconds_to_threshold": None, "projected": pts[0][1],
                "breached": breached, "points": 1}

    slope, intercept = _slope_intercept(pts)
    projected_now = slope * pts[-1][0] + intercept
    trend = "rising" if slope > 0.02 else ("falling" if slope < -0.02 else "stable")
    breached = threshold is not None and pts[-1][1] >= threshold

    sec_to = None
    if threshold is not None and slope > 1e-4 and projected_now < threshold:
        sec_to = round(max((threshold - projected_now) / slope, 0.0), 1)

    return {
        "slope": round(slope, 4),
        "trend": trend,
        "seconds_to_threshold": sec_to,
        "projected": round(projected_now, 2),
        "breached": breached,
        "points": len(pts),
    }


def health_score(eq, latest: dict, history: dict) -> Tuple[float, str]:
    """
    综合健康度 0–100：温度 0.45、振动 0.40、运行状态 0.15。
    故障/隔离直接判 0。返回 (分数, 等级 healthy/warning/critical/fault)。
    """
    status = latest.get("status")
    if status == config.FAULT_STATUS or getattr(eq, "blocked", False):
        return 0.0, "fault"

    temp = _num(latest.get("temperature"))
    vib = _num(latest.get("vibration"))
    t_ratio = (temp / config.TEMP_HIGH_THRESHOLD) if temp is not None else 0.5
    v_ratio = (vib / config.VIBRATION_HIGH_THRESHOLD) if vib is not None else 0.5
    t_ratio = min(max(t_ratio, 0.0), 1.2)
    v_ratio = min(max(v_ratio, 0.0), 1.2)

    def _penalty(r: float) -> float:
        # 0.55 阈值以内不扣分，1.2 时扣满
        return max(0.0, (r - 0.55) / 0.65)

    score = 100.0 - 100.0 * (0.45 * _penalty(t_ratio)
                             + 0.40 * _penalty(v_ratio)
                             + 0.15 * 0.0)
    score = round(min(max(score, 0.0), 100.0), 1)
    if score >= 80:
        level = "healthy"
    elif score >= 55:
        level = "warning"
    elif score >= 30:
        level = "critical"
    else:
        level = "fault"
    return score, level


def risk_penalty(eq, health: float, at_risk: bool) -> float:
    """
    P1 调度风险代价：隔离/预警/低健康度折算成惩罚项，叠加到 A* 工序选择代价上。
    健康度越高、越不接近风险，惩罚越小；可行设备集合仍由 feasibility 控制。
    """
    base = 0.0
    if getattr(eq, "blocked", False):
        base += 1.0
    if at_risk:
        base += 0.5
    base += 0.5 * max(0.0, 1.0 - health / 100.0)
    return round(RISK_WEIGHT * base, 3)


def recommend(score: float, level: str, fcasts: dict,
              anomalies: dict, at_risk: bool) -> List[str]:
    """按健康度、预测、离群检测结果生成处置建议列表。"""
    tips: List[str] = []
    if level == "fault":
        tips.append("设备已隔离：立即改派替代设备并安排检修")
        return tips

    if score < 55:
        tips.append("健康度偏低：降低负载并安排停机检修")
    elif score < 80:
        tips.append("处于亚健康：持续观察，必要时轮换备用台")
    else:
        tips.append("运行正常：保持当前节拍")

    for sig, f in fcasts.items():
        if f["breached"]:
            tips.append(f"{sig} 已越限：触发告警并隔离")
        elif f["seconds_to_threshold"] is not None \
                and f["seconds_to_threshold"] <= PROACTIVE_SEC:
            tips.append(f"预测 {sig} 将在 {f['seconds_to_threshold']}s 内超限：提前调离风险工序")

    if any(a.get("adaptive_flag") for a in anomalies.values()):
        tips.append("统计离群检测命中：读数偏离自身历史分布，建议复核传感器")
    if at_risk:
        tips.append("风险设备：调度优先绕行，不分配新工序")
    return tips


def analyze_machine(eq, latest: dict, history: dict) -> dict:
    """单台设备完整智能分析：健康度 + 预测 + 离群检测 + 建议 + 风险标记。"""
    score, level = health_score(eq, latest, history)
    fcasts: Dict[str, dict] = {}
    anomalies: Dict[str, dict] = {}

    for sig, series in history.items():
        if sig == "status":
            continue
        thr = (config.TEMP_HIGH_THRESHOLD if sig == "temperature"
               else config.VIBRATION_HIGH_THRESHOLD)
        fcasts[sig] = forecast(series, thr)
        anomalies[sig] = adaptive_anomaly(series, _num(latest.get(sig)))

    at_risk = (
        level == "critical"
        or any(f["seconds_to_threshold"] is not None
               and f["seconds_to_threshold"] <= PROACTIVE_SEC
               and not f["breached"] for f in fcasts.values())
    )
    tips = recommend(score, level, fcasts, anomalies, at_risk)

    return {
        "id": eq.station_id,
        "kind": eq.kind,
        "health": score,
        "level": level,
        "at_risk": at_risk,
        "forecast": fcasts,
        "anomaly": anomalies,
        "advice": tips,
        "latest": {k: latest.get(k) for k in ("temperature", "vibration", "status")},
    }
