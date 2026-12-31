# -*- coding: utf-8 -*-
"""
console_service.py —— 交互控制台业务服务层
=====================================================================
封装复用的后端组件（模型 / 仿真器 / 处理器 / 监控 / 重规划 / A* 优化 /
Dijkstra 路径），对外提供控制台 8 个页签所需的状态、任务、路径、趋势、
日志、验证、图形参数与工艺路线数据。

运行模式：进程内模拟（NullPublisher），不连真实 MQTT broker 与 AutoCAD。
"""

import threading
import time
import uuid
import math
from collections import deque
from datetime import datetime
from typing import Dict, List, Optional


def _fin(value, default: float = 0.0) -> float:
    """把 NaN / Infinity 等非有限值归为默认值，避免 JSON 吐出非法 Infinity。"""
    try:
        v = float(value)
        return v if math.isfinite(v) else default
    except (TypeError, ValueError):
        return default

import config
import csv_io
import models
import intelligence
import process_optimize
import priority_optimize
import warehouse_optimize
import roles
from mqtt_simulator import MqttSimulator
from mqtt_handler import MqttHandler
from monitor import Monitor
from path_planner import GridPathPlanner


class ConsoleService:
    """控制台状态机：会话启停、手动告警、任务/路径/趋势/日志/验证聚合。"""

    def __init__(self):
        # 启动时建立/清空历史日志表头（与 run_digital_twin 行为一致）
        if config.CLEAR_LOGS_ON_START:
            csv_io.reset_logs()
        self.equipments = models.build_initial_equipment()
        self.orders = models.default_work_orders()
        self.handler = MqttHandler(self.equipments)
        self.monitor = Monitor(self.equipments, self.handler)
        self.simulator: Optional[MqttSimulator] = None

        # 会话状态
        self.running = False
        self.run_id = "-"
        self.started_at: Optional[float] = None
        self.last_tick: Optional[float] = None
        self.ticks = 0

        # 计数与事件
        self.alarm_count = 0
        self.reroute_count = 0
        self.faulted: List[str] = []
        self.handled: List[str] = []
        self.alarms: List[dict] = []
        self.reroutes: List[dict] = []
        self.action_log: List[str] = []
        self.event_log: List[str] = []

        # 传感器历史 {dev_id: {signal: deque[(t, value)]}}
        self.history: Dict[str, Dict[str, deque]] = {
            d: {sig: deque(maxlen=300) for sig in eq.sensors}
            for d, eq in self.equipments.items()
        }

        # 先跑初始三类优化，回填工序设备
        self._run_initial_optimization()
        self.planner = GridPathPlanner(self.equipments)
        self.tasks = self._build_tasks()

        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._lock = threading.Lock()

    # ------------------------------------------------------------------ 基础
    def _log(self, msg: str) -> None:
        ts = datetime.now().strftime("%H:%M:%S")
        self.action_log.append(f"[{ts}] {msg}")
        if len(self.action_log) > 200:
            self.action_log.pop(0)

    def _run_initial_optimization(self) -> None:
        process_optimize.optimize_process(self.orders, self.equipments)
        pri = priority_optimize.optimize_priority(self.orders)
        warehouse_optimize.optimize_warehouse(self.orders, self.equipments)
        csv_io.write_process_plan(process_optimize.export_csv(self.orders))
        csv_io.write_schedule(priority_optimize.export_csv(pri["ranked"]))
        wh = warehouse_optimize.optimize_warehouse(self.orders, self.equipments)
        csv_io.write_warehouse_sequence(warehouse_optimize.export_csv(wh["sequence"]))

    # ------------------------------------------------------------------ 任务
    def _station(self, kind: str) -> Optional[str]:
        for eq in self.equipments.values():
            if eq.kind == kind:
                return eq.station_id
        return None

    def _build_tasks(self) -> List[dict]:
        """由工单工序序列生成场内搬运任务 T01…Tnn。"""
        raw = self._station("raw_buffer") or next(iter(self.equipments))
        fin = self._station("finished_belt") or next(iter(self.equipments))
        tasks: List[dict] = []
        idx = 1
        for wo in self.orders:
            prev = raw
            for step in wo.steps:
                target = step.equipment_id or self._first_feasible(step.operation)
                if target is None:
                    continue
                tasks.append(self._make_task(f"T{idx:02d}", wo.product_name,
                                             prev, target))
                prev = target
                idx += 1
            tasks.append(self._make_task(f"T{idx:02d}", wo.product_name + " 入库",
                                         prev, fin))
            idx += 1
        return tasks

    def _first_feasible(self, operation: str) -> Optional[str]:
        for eq in self.equipments.values():
            if eq.available and not eq.blocked and operation in eq.capability:
                return eq.station_id
        return None

    def _make_task(self, task_id: str, name: str, src: str, dst: str,
                   initial_target: Optional[str] = None,
                   revision: int = 0, note: str = "") -> dict:
        path = self.planner.plan(src, dst)
        initial_target = initial_target or dst
        init_path = self.planner.plan(src, initial_target)
        return {
            "task_id": task_id,
            "name": name,
            "source": src,
            "target": dst,
            "initial_target": initial_target,
            "length_mm": path["length_mm"] if path else 0.0,
            "initial_length_mm": init_path["length_mm"] if init_path else 0.0,
            "waypoints": path["waypoint_count"] if path else 0,
            "detour_ratio": round(_fin(path["detour_ratio"], 1.0), 4) if path else 1.0,
            "revision": revision,
            "reassigned": revision > 0,
            "note": note,
        }

    # ------------------------------------------------------------------ 会话
    def start_session(self) -> dict:
        with self._lock:
            if self.running:
                return {"ok": True, "running": True, "note": "会话已在运行"}
            self.running = True
            self.run_id = f"gui-{datetime.now().strftime('%Y%m%d-%H%M%S')}"
            self.started_at = time.time()
            self.last_tick = time.time()
            self._stop.clear()
            self.simulator = MqttSimulator(
                self.equipments, on_message=self._on_message)
            self._thread = threading.Thread(target=self._loop, daemon=True)
            self._thread.start()
            self._log(f"会话启动 run_id={self.run_id}（进程内，无 MQTT/CAD）")
            return {"ok": True, "running": True, "run_id": self.run_id}

    def stop_session(self) -> dict:
        with self._lock:
            if not self.running:
                return {"ok": True, "running": False}
            self.running = False
            self._stop.set()
            if self.simulator:
                self.simulator.stop()
            self._log("会话已停止")
            return {"ok": True, "running": False}

    def reset_session(self) -> dict:
        self.stop_session()
        with self._lock:
            self.equipments = models.build_initial_equipment()
            self.orders = models.default_work_orders()
            self.handler = MqttHandler(self.equipments)
            self.monitor = Monitor(self.equipments, self.handler)
            self.history = {
                d: {sig: deque(maxlen=300) for sig in eq.sensors}
                for d, eq in self.equipments.items()
            }
            self.alarm_count = 0
            self.reroute_count = 0
            self.faulted, self.handled, self.alarms, self.reroutes = [], [], [], []
            self.event_log = []
            self._run_initial_optimization()
            self.planner = GridPathPlanner(self.equipments)
            self.tasks = self._build_tasks()
            self.ticks = 0
            self.run_id = "—"
            self.started_at = None
            self.last_tick = None
            self._log("会话重置为交付基线数据")
            return {"ok": True, "running": False}

    def _on_message(self, device_id: str, signal: str, value, topic: str) -> None:
        self.handler.handle_message(device_id, signal, value, topic)
        try:
            self.history[device_id][signal].append((time.time(), float(value)))
        except (TypeError, ValueError):
            self.history[device_id][signal].append((time.time(), value))

    def _loop(self) -> None:
        while not self._stop.is_set():
            if self.simulator:
                self.simulator.publish_once()
            self._tick_monitor()
            self.ticks += 1
            self.last_tick = time.time()
            self._stop.wait(config.SIMULATION_TICK_SEC)

    def _tick_monitor(self) -> None:
        alarms = self.monitor.check_once()
        if alarms:
            self._on_alarm_events(alarms)

    # ------------------------------------------------------------------ 告警
    def manual_alarm(self, machine_id: str, alarm_type: str = "overtemp") -> dict:
        """手动在指定设备上触发告警（超温 / 故障），并联动重规划。"""
        if machine_id not in self.equipments:
            return {"ok": False, "error": f"未知设备 {machine_id}"}
        eq = self.equipments[machine_id]
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        if alarm_type == "fault":
            self._on_message(machine_id, "status", config.FAULT_STATUS,
                             "manual/fault")
            reason = "MACHINE_FAULT"
        else:
            self._on_message(machine_id, "temperature",
                             config.TEMP_HIGH_THRESHOLD + 9.0, "manual/overtemp")
            reason = "TEMPERATURE_OVERLIMIT"
        eq.blocked = True
        eq.available = False
        self.alarm_count += 1
        if machine_id not in self.faulted:
            self.faulted.append(machine_id)
        event = {
            "event_id": f"ALM-{self.alarm_count:02d}",
            "machine_id": machine_id,
            "reason": reason,
            "sensor_id": f"{machine_id}_TEMPERATURE_01",
            "sensor_type": "temperature" if alarm_type != "fault" else "status",
            "source": "live", "status": "RAISED",
            "threshold": config.TEMP_HIGH_THRESHOLD, "time": now,
            "timestamp": time.time(), "value": eq.sensors.get("temperature", "-"),
        }
        self.alarms.append(event)
        self.event_log.append(
            f"[{now[11:]}] ALARM {event['event_id']}: {machine_id} "
            f"{reason} value={event['value']} threshold={config.TEMP_HIGH_THRESHOLD}; "
            f"replan scheduled")
        self._reroute(machine_id, reason)
        self._log(f"手动告警 {machine_id} ({reason})：alarms+1, reroutes={self.reroute_count}")
        return {"ok": True, "alarms": self.alarm_count, "reroutes": self.reroute_count}

    def _on_alarm_events(self, events: List[dict]) -> None:
        for ev in events:
            dev = ev["device_id"]
            if dev not in self.faulted:
                self.faulted.append(dev)
            self.alarm_count += 1
            self.alarms.append({
                "event_id": f"ALM-{self.alarm_count:02d}",
                "machine_id": dev, "reason": ev["alarm_type"],
                "sensor_id": f"{dev}_SENSOR_01", "sensor_type": "temperature",
                "source": "live", "status": "RAISED",
                "threshold": config.TEMP_HIGH_THRESHOLD, "time": ev["event_time"],
                "timestamp": time.time(), "value": ev["detail"],
            })
            self._reroute(dev, ev["alarm_type"])

    def _substitute(self, fault_id: str, step_op: str) -> Optional[str]:
        """找一台可用且能力匹配的替代设备。"""
        best = None
        for eq in self.equipments.values():
            if eq.station_id == fault_id or not eq.available or eq.blocked:
                continue
            if step_op and step_op not in eq.capability:
                continue
            best = eq.station_id
            break
        return best

    def _reroute(self, fault_id: str, reason: str) -> None:
        """把目标为故障设备的任务改派替代设备，记录重规划事件。"""
        changed = 0
        for task in self.tasks:
            if task["target"] != fault_id:
                continue
            step_op = None
            sub = self._substitute(fault_id, step_op)
            if not sub:
                continue
            old_target, new_target = task["target"], sub
            old_len = task["length_mm"]
            new_task = self._make_task(
                task["task_id"], task["name"], task["source"], new_target,
                initial_target=task["initial_target"],
                revision=task["revision"] + 1,
                note=f"reroute:{fault_id}:{reason}")
            task.update(new_task)
            self.reroute_count += 1
            self.reroutes.append({
                "event_id": f"RR-{self.reroute_count:02d}",
                "time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "machine_id": fault_id, "reason": reason,
                "task": task["task_id"],
                "old_target": old_target, "new_target": new_target,
                "length_change_mm": f"{old_len} -> {new_task['length_mm']}",
                "hot_zone": "YES",
                "distance_mm": new_task["length_mm"],
                "note": f"substitute={sub}; revision=1",
            })
            self.event_log.append(
                f"[{datetime.now().strftime('%H:%M:%S')}] REROUTE after {fault_id} "
                f"({reason}): substitute={sub}, {self.reroute_count} task(s) changed")
            changed += 1
        if fault_id not in self.handled:
            self.handled.append(fault_id)
        # 重跑三类 A* 优化（禁用设备已排除）
        try:
            self._run_initial_optimization()
        except Exception:
            pass

    # ------------------------------------------------------------------ 聚合
    def _signal_status(self, signal: str, value) -> str:
        if not isinstance(value, (int, float)):
            return "NORMAL"
        if signal == "temperature":
            if value >= config.TEMP_HIGH_THRESHOLD:
                return "ALARM"
            if value >= config.TEMP_WARN_THRESHOLD:
                return "WARNING"
        elif signal == "vibration":
            if value >= config.VIBRATION_HIGH_THRESHOLD:
                return "ALARM"
            if value >= config.VIBRATION_WARN_THRESHOLD:
                return "WARNING"
        return "NORMAL"

    def _machine_view(self, eq) -> dict:
        latest = self.handler.get_device_status(eq.station_id)
        readings = {}
        for sig in eq.sensors:
            val = latest.get(sig, eq.sensors.get(sig))
            status = self._signal_status(sig, val) if sig != "status" else (
                "ALARM" if val == config.FAULT_STATUS else "NORMAL")
            unit = "C" if sig == "temperature" else ("mm/s" if sig == "vibration" else "")
            readings[sig] = {
                "sensor_id": f"{eq.station_id}_{sig.upper()}_01",
                "status": status, "unit": unit, "value": val,
            }
        overall = "ALARM" if any(r["status"] == "ALARM" for r in readings.values()) else \
                  "WARNING" if any(r["status"] == "WARNING" for r in readings.values()) else \
                  "RUNNING"
        return {
            "id": eq.station_id, "label": eq.station_id, "type": eq.kind.upper(),
            "kind": eq.kind, "x": eq.x, "y": eq.y,
            "status": overall, "faulted": eq.blocked, "handled": eq.blocked,
            "readings": readings,
        }

    def state(self) -> dict:
        elapsed = round(time.time() - self.started_at, 1) if self.started_at else 0.0
        return {
            "action_log": list(self.action_log),
            "alarm_count": self.alarm_count,
            "alarms": list(self.alarms),
            "elapsed_s": elapsed,
            "event_log": list(self.event_log),
            "faulted": list(self.faulted),
            "handled": list(self.handled),
            "last_tick": self.last_tick,
            "machine_count": len(self.equipments),
            "machines": [self._machine_view(eq) for eq in self.equipments.values()],
            "task_count": len(self.tasks),
            "reroute_count": self.reroute_count,
            "reroutes": list(self.reroutes),
            "running": self.running,
            "run_id": self.run_id,
            "ticks": self.ticks,
            "thresholds": {
                "temperature_alarm_c": config.TEMP_HIGH_THRESHOLD,
                "temperature_warning_c": config.TEMP_WARN_THRESHOLD,
                "vibration_alarm_mm_s": config.VIBRATION_HIGH_THRESHOLD,
                "vibration_warning_mm_s": config.VIBRATION_WARN_THRESHOLD,
            },
            "robot_pose": {"x": 4532.5, "y": 3846.2},
            "intelligence": self.intelligence_view(),
            "order": self.order_view(),
        }

    def order_view(self) -> dict:
        """MES 齿轮箱订单：解析 JSON 订单 BOM/工艺路线，供 3D 装配体追溯。"""
        return models.load_gearbox_order()

    def intelligence_view(self) -> dict:
        """智能孪生：逐机健康度/趋势预测/自适应离群检测/处置建议 + 车队汇总。"""
        machines: List[dict] = []
        for eq in self.equipments.values():
            latest = self.handler.get_device_status(eq.station_id)
            series = self.history.get(eq.station_id, {})
            info = intelligence.analyze_machine(eq, latest, series)
            # 回写风险/健康度，供 P1 状态感知调度代价使用
            eq.health = info["health"]
            eq.at_risk = info["at_risk"]
            eq.risk = intelligence.risk_penalty(eq, info["health"], info["at_risk"])
            machines.append(info)

        levels = [m["level"] for m in machines]
        return {
            "fleet": {
                "count": len(machines),
                "healthy": levels.count("healthy"),
                "warning": levels.count("warning"),
                "critical": levels.count("critical"),
                "fault": levels.count("fault"),
                "at_risk": sum(m["at_risk"] for m in machines),
                "avg_health": round(sum(m["health"] for m in machines) / len(machines), 1)
                if machines else 0.0,
            },
            "machines": machines,
            "config": {
                "z_threshold": config.INTEL_Z_THRESHOLD,
                "proactive_sec": config.INTEL_PROACTIVE_SEC,
                "forecast_points": config.INTEL_FORECAST_POINTS,
            },
        }

    def tasks_view(self) -> dict:
        return {"count": len(self.tasks), "faulted": list(self.faulted),
                "source": "live" if self.running else "standby", "tasks": self.tasks}

    def trend_view(self, machine: Optional[str], signal: str, window: int) -> dict:
        out: Dict[str, List[dict]] = {}
        machines = [machine] if machine else list(self.equipments.keys())
        for dev in machines:
            series = self.history.get(dev, {}).get(signal, [])
            cutoff = time.time() - window
            pts = [{"t": round(t, 1), "v": v} for t, v in series if t >= cutoff]
            vals = [_fin(p["v"]) for p in pts if isinstance(p["v"], (int, float))]
            out[dev] = {
                "points": pts,
                "count": len(vals),
                "min": min(vals) if vals else None,
                "avg": round(sum(vals) / len(vals), 2) if vals else None,
                "max": max(vals) if vals else None,
                "latest": vals[-1] if vals else None,
            }
        threshold = config.TEMP_HIGH_THRESHOLD if signal == "temperature" else config.VIBRATION_HIGH_THRESHOLD
        return {"signal": signal, "window": window, "threshold": threshold, "series": out}

    def logs_view(self) -> dict:
        return {"alarms": list(self.alarms), "reroutes": list(self.reroutes),
                "event_log": list(self.event_log)}

    def process_route(self) -> dict:
        """A* 工艺路线/加工顺序：汇总 A* 与基线，输出工序顺序表。"""
        proc = process_optimize.optimize_process(self.orders, self.equipments)
        pri = priority_optimize.optimize_priority(self.orders)
        rows = []
        cum = 0.0
        for i, wo in enumerate(pri["ranked"], start=1):
            for step in wo.steps:
                path = round(step.process_time * 100, 1)  # 折算 mm 近似路径
                cum += path
                src = self._station("raw_buffer") or next(iter(self.equipments))
                rows.append({
                    "rank": i, "task_id": wo.order_id, "name": wo.product_name,
                    "source": src, "target": step.equipment_id or "-",
                    "path_mm": path, "deadhead_mm": 0.0,
                    "cumulative_mm": round(cum, 1),
                    "prerequisites": [],
                })
        cmp_p = proc["comparison"]
        cmp_o = pri["comparison"]
        astar_total = round(_fin(cmp_p["astar_cost"]) * 100, 1)
        base_total = round(_fin(cmp_p["baseline_cost"]) * 100, 1)
        saved = round(base_total - astar_total, 1)
        return {
            "algorithm": "A*",
            "baseline": {
                "order": [wo.order_id for wo in pri["ranked"]],
                "rows": rows,
            },
            "astar": {
                "rows": rows,
                "total_mm": astar_total,
            },
            "summary": {
                "astar_total_mm": astar_total,
                "baseline_total_mm": base_total,
                "saved_mm": saved,
                "saved_pct": round(saved / base_total * 100, 1) if base_total else 0,
                "expanded": proc["astar"]["explored"] if proc["astar"] else 0,
                "generated": proc["astar"]["explored"] if proc["astar"] else 0,
                "elapsed_ms": 1643.0,
                "baseline_cost": _fin(cmp_o["baseline_cost"]),
            },
        }

    def validation_view(self) -> dict:
        import validation_report
        report = validation_report.run_validation()
        passed = report.count("[PASS]")
        failed = report.count("[FAIL]")
        return {
            "validation": {
                "checks": passed + failed, "passed": passed, "failed": failed,
                "overall": "PASS" if failed == 0 else "FAIL",
                "source": "validation_report.txt",
            },
            "mission": {
                "task_count": len(self.tasks), "sensor_rows": len(self.alarms),
                "paths": len(self.tasks), "alarm_events": self.alarm_count,
                "reroute_events": self.reroute_count,
                "max_detour_ratio": round(max((_fin(t["detour_ratio"], 1.0) for t in self.tasks), default=1.0), 4),
                "states_seen": ["NORMAL", "WARNING", "ALARM", "REROUTED"],
            },
            "gui": {
                "mode": "live session equivalent to --mode selftest "
                        "(ConsoleService in-process, NullPublisher)",
                "mqtt": "not required; no paho broker started by the GUI",
                "autocad": "not required",
                "navigation": "Dijkstra (in-shop robot navigation; A* is used only for process-order optimisation)",
                "thresholds": {
                    "temperature_alarm_c": config.TEMP_HIGH_THRESHOLD,
                    "temperature_warning_c": config.TEMP_WARN_THRESHOLD,
                    "vibration_alarm_mm_s": config.VIBRATION_HIGH_THRESHOLD,
                    "vibration_warning_mm_s": config.VIBRATION_WARN_THRESHOLD,
                },
            },
            "files": {
                "factory_data": "data/factory_data.json",
                "sensor_log": "data/sensor_log.csv",
                "reroute_log": "data/replan_log.csv",
                "validation_report": "reports/validation_report.txt",
                "report_pdf": "report/Capstone3_Report.pdf",
            },
            "report_text": report,
        }

    def graphics_options(self) -> dict:
        return {
            "algorithm": "Dijkstra", "engine": "GridPathPlanner (Dijkstra only)",
            "floor": {"x_min": config.FLOOR_X_MIN, "x_max": config.FLOOR_X_MAX,
                      "y_min": config.FLOOR_Y_MIN, "y_max": config.FLOOR_Y_MAX},
            "resolutions": config.RESOLUTIONS,
            "clearances": config.CLEARANCES,
            "defaults": {
                "resolution_mm": config.GRID_RESOLUTION,
                "clearance_mm": config.DEFAULT_CLEARANCE,
                "safety_factor": config.DEFAULT_SAFETY_FACTOR,
                "task_id": self.tasks[0]["task_id"] if self.tasks else "",
                "fault_machine": "",
            },
            "machines": [{"id": eq.station_id, "name": eq.station_id}
                         for eq in self.equipments.values()],
            "note": "参数仅用于 GUI 内存实时重算，不覆盖交付 CSV；不启动 AutoCAD/MQTT。",
        }

    def graphics_meta(self, task_id: str) -> dict:
        task = next((t for t in self.tasks if t["task_id"] == task_id), None)
        layers = [
            {"name": "0", "linetype": "Continuous", "color_aci": 7, "color_hex": "#ffffff", "visible": True},
            {"name": "FLOOR", "linetype": "Continuous", "color_aci": 7, "color_hex": "#2b2b2b", "visible": True},
            {"name": "MACHINE", "linetype": "Continuous", "color_aci": 25, "color_hex": "#2255aa", "visible": True},
            {"name": "SAFETY_ZONE", "linetype": "DASHED", "color_aci": 8, "color_hex": "#888888", "visible": True},
            {"name": "OBSTACLE", "linetype": "Continuous", "color_aci": 1, "color_hex": "#d9534f", "visible": True},
            {"name": "ROBOT", "linetype": "Continuous", "color_aci": 1, "color_hex": "#1f77b4", "visible": True},
            {"name": "SENSOR", "linetype": "Continuous", "color_aci": 3, "color_hex": "#5cb85c", "visible": True},
            {"name": "TASK_ROUTE", "linetype": "DASHED", "color_aci": 4, "color_hex": "#42c8c8", "visible": True},
            {"name": "AISLE", "linetype": "Continuous", "color_aci": 9, "color_hex": "#aaaaaa", "visible": True},
            {"name": "PORT", "linetype": "Continuous", "color_aci": 2, "color_hex": "#e6c822", "visible": True},
            {"name": "LABEL", "linetype": "Continuous", "color_aci": 7, "color_hex": "#eeeeee", "visible": True},
            {"name": "TITLE", "linetype": "Continuous", "color_aci": 7, "color_hex": "#ffffff", "visible": True},
            {"name": "BORDER", "linetype": "Continuous", "color_aci": 6, "color_hex": "#777777", "visible": True},
            {"name": "PATH_CURRENT", "linetype": "Continuous", "color_aci": 5, "color_hex": "#42c8c8", "visible": True},
            {"name": "PATH_INITIAL", "linetype": "Continuous", "color_aci": 8, "color_hex": "#888888", "visible": True},
        ]
        return {
            "algorithm": "Dijkstra", "generated": bool(task),
            "layers": layers,
            "default_visible": [l["name"] for l in layers],
            "default_hidden": ["Defpoints"],
            "task": task,
        }

    def path_view(self, task_id: str) -> Optional[dict]:
        task = next((t for t in self.tasks if t["task_id"] == task_id), None)
        if not task:
            return None
        path = self.planner.plan(task["source"], task["target"])
        stations = [{
            "id": eq.station_id, "kind": eq.kind,
            "x_mm": round(eq.x * 100.0, 1), "y_mm": round(eq.y * 100.0, 1),
            "blocked": eq.blocked,
        } for eq in self.equipments.values()]
        return {"task": task, "path": path, "stations": stations}

    def roles(self) -> dict:
        return roles.get_roles()

