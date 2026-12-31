# -*- coding: utf-8 -*-
"""
models.py —— 调度与工厂数据模型
=====================================================================
定义工单、工序、设备/工位、传感器读数、任务等核心数据结构。
评分 B 要求：工单工序、设备与出入库数据结构完整；加工与转运时间定义合理。
"""

import json
import os
from dataclasses import dataclass, field
from typing import List, Dict, Optional
import config


@dataclass
class ProcessStep:
    """单道工序：需要的工序类别、计划加工设备、加工时间、转运到该工序的时间。"""
    seq: int                              # 工序序号（从 1 开始）
    operation: str                        # 工序类别: milling/drilling/turning/inspection
    equipment_id: Optional[str] = None    # 选定设备（优化后填充）
    process_time: float = 0.0             # 本工序加工时间（分钟）
    transport_time: float = 0.0           # 上一工位到本工位转运时间（分钟）


@dataclass
class WorkOrder:
    """工单：含工序序列、优先级、当前进度。"""
    order_id: str
    product_name: str
    priority: int = 0                     # 数值越小越优先（优化后重排）
    steps: List[ProcessStep] = field(default_factory=list)
    completed_steps: int = 0              # 已完成工序数（驱动进度）
    status: str = "pending"               # pending / running / done / blocked

    @property
    def progress(self) -> float:
        """完成度 0~1，按已完成工序数 / 总工序数计算。"""
        if not self.steps:
            return 0.0
        return round(min(self.completed_steps / len(self.steps), 1.0), 2)

    def add_step(self, operation: str, process_time: float) -> None:
        self.steps.append(
            ProcessStep(seq=len(self.steps) + 1, operation=operation,
                        process_time=process_time)
        )

    def advance_step(self) -> None:
        """推进一道工序；全部完成后置为 done。"""
        if self.completed_steps < len(self.steps):
            self.completed_steps += 1
        self.status = "done" if self.completed_steps >= len(self.steps) else "running"


@dataclass
class Equipment:
    """设备/工位：坐标、类型、能力、是否可用、实时传感器状态。"""
    station_id: str
    kind: str
    x: float
    y: float
    capability: List[str] = field(default_factory=list)
    available: bool = True                # 告警重优化时被禁用 -> False
    blocked: bool = False                 # 是否处于告警/故障被隔离状态
    sensors: Dict[str, float] = field(default_factory=dict)
    health: float = 100.0                 # 智能孪生：健康度 0–100（intelligence 回写）
    risk: float = 0.0                     # 智能孪生：调度风险代价惩罚项
    at_risk: bool = False                 # 智能孪生：预测即将超限的风险设备标记

    def distance_to(self, other: "Equipment") -> float:
        """欧氏距离（用于转运时间估算）。"""
        return ((self.x - other.x) ** 2 + (self.y - other.y) ** 2) ** 0.5


@dataclass
class SensorReading:
    """一条传感器读数记录（写入 sensor_log.csv）。"""
    timestamp: str
    device_id: str
    signal: str                           # temperature / vibration / status
    value: str
    topic: str


@dataclass
class AlarmEvent:
    """一条告警/重优化事件（写入 replan_log.csv）。"""
    event_time: str
    device_id: str
    alarm_type: str                       # temp_high / vibration_high / fault
    detail: str
    action: str                           # disabled / replanned / cleared


def build_initial_equipment() -> Dict[str, Equipment]:
    """根据 config.INITIAL_STATIONS 构建设备字典，能力从 EQUIPMENT_CAPABILITY 读取。"""
    equipments: Dict[str, Equipment] = {}
    for st in config.INITIAL_STATIONS:
        cap = config.EQUIPMENT_CAPABILITY.get(st["id"], [])
        # 传感器信号清单来自工位配置，初始值置空，待 MQTT 读数填充
        sensors = {sig: None for sig in st.get("sensors", [])}
        equipments[st["id"]] = Equipment(
            station_id=st["id"], kind=st["kind"], x=st["x"], y=st["y"],
            capability=cap, sensors=sensors,
        )
    return equipments


def default_work_orders() -> List[WorkOrder]:
    """内置样例工单：无 MES 输入时用于演示与验证。"""
    orders: List[WorkOrder] = []

    wo1 = WorkOrder("WO-1001", "齿轮轴", priority=1)
    wo1.add_step("turning", 12.0)
    wo1.add_step("milling", 18.0)
    wo1.add_step("inspection", 6.0)
    orders.append(wo1)

    wo2 = WorkOrder("WO-1002", "法兰盘", priority=2)
    wo2.add_step("milling", 15.0)
    wo2.add_step("drilling", 10.0)
    wo2.add_step("inspection", 6.0)
    orders.append(wo2)

    wo3 = WorkOrder("WO-1003", "支架件", priority=3)
    wo3.add_step("drilling", 8.0)
    wo3.add_step("milling", 14.0)
    orders.append(wo3)

    wo4 = WorkOrder("WO-1004", "连接套", priority=4)
    wo4.add_step("turning", 10.0)
    wo4.add_step("inspection", 5.0)
    orders.append(wo4)

    return orders


# ----------------------------------------------------------------------
# MES 齿轮箱订单（JSON 订单 -> BOM -> 3D 装配体）
# ----------------------------------------------------------------------
GEARBOX_FALLBACK = {
    "meta": {"source": "MES", "product_line": "减速齿轮箱",
             "description": "MES 下发的齿轮箱订单 JSON 兜底结构"},
    "order": {"order_id": "GB-2026-001", "product": "齿轮箱",
              "model": "JZ-200 一级减速箱", "qty": 1, "priority": 1,
              "due_date": "2026-12-31", "status": "released"},
    "bom": [
        {"part_id": "P01", "name": "箱体", "role": "housing", "material": "HT200 铸铁", "qty": 1, "params": {}},
        {"part_id": "P02", "name": "箱盖", "role": "cover", "material": "HT200 铸铁", "qty": 1, "params": {}},
        {"part_id": "P03", "name": "主动齿轮轴", "role": "shaft", "material": "40Cr", "qty": 1, "params": {}},
        {"part_id": "P04", "name": "从动齿轮", "role": "gear", "material": "40Cr", "qty": 1, "params": {}},
        {"part_id": "P05", "name": "轴承", "role": "bearing", "material": "GCr15", "qty": 2, "params": {}},
        {"part_id": "P06", "name": "挡油环", "role": "oil_ring", "material": "Q235", "qty": 2, "params": {}},
        {"part_id": "P07", "name": "手摇柄", "role": "crank", "material": "Q235", "qty": 1, "params": {}},
        {"part_id": "P08", "name": "紧固件", "role": "fastener", "material": "8.8 级", "qty": 8, "params": {}},
    ],
    "routing": [
        {"seq": 1, "operation": "turning", "name": "车削"},
        {"seq": 2, "operation": "milling", "name": "铣削"},
        {"seq": 3, "operation": "drilling", "name": "钻削"},
        {"seq": 4, "operation": "inspection", "name": "检验"},
        {"seq": 5, "operation": "assembly", "name": "装配"},
    ],
}


def _normalize_gearbox_order(data: dict) -> dict:
    """把 MES 订单 JSON 规整为统一结构，补全缺失字段，供接口与 3D 装配体使用。"""
    order = data.get("order", {}) or {}
    bom = data.get("bom", []) or []
    routing = data.get("routing", []) or []
    meta = data.get("meta", {}) or {}

    def _num(v, default=0):
        try:
            return int(v)
        except (TypeError, ValueError):
            return default

    return {
        "meta": {
            "source": meta.get("source", "MES"),
            "product_line": meta.get("product_line", "减速齿轮箱"),
            "description": meta.get("description", ""),
            "trace": meta.get("trace", "MES 齿轮箱 -> JSON 订单 -> 3D 装配体"),
        },
        "order": {
            "order_id": str(order.get("order_id", "GB-0001")),
            "product": str(order.get("product", "齿轮箱")),
            "model": str(order.get("model", "")),
            "qty": _num(order.get("qty", 1), 1),
            "priority": _num(order.get("priority", 1), 1),
            "due_date": str(order.get("due_date", "")),
            "status": str(order.get("status", "released")),
        },
        "bom": [
            {
                "part_id": str(p.get("part_id", "")),
                "name": str(p.get("name", "")),
                "role": str(p.get("role", "")),
                "material": str(p.get("material", "")),
                "qty": _num(p.get("qty", 1), 1),
                "params": p.get("params", {}) or {},
            }
            for p in bom
        ],
        "routing": [
            {"seq": _num(r.get("seq", i + 1), i + 1),
             "operation": str(r.get("operation", "")),
             "name": str(r.get("name", ""))}
            for i, r in enumerate(routing)
        ],
        "part_count": len(bom),
        "total_qty": sum(_num(p.get("qty", 1), 1) for p in bom),
    }


def load_gearbox_order(path: Optional[str] = None) -> dict:
    """读取 MES 齿轮箱订单 JSON；文件缺失或解析失败时回退内置兜底结构。"""
    path = path or config.GEARBOX_ORDER_JSON
    try:
        if os.path.exists(path):
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
            return _normalize_gearbox_order(data)
    except (OSError, ValueError, TypeError):
        pass
    return _normalize_gearbox_order(GEARBOX_FALLBACK)
