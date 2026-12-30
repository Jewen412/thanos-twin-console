# -*- coding: utf-8 -*-
"""
roles.py —— 团队分工数据（评分 H：2–5 人可伸缩角色划分）
=====================================================================
四个基础技术角色：
  A 布局与数据提取 / B Dijkstra 路径与 A* 工艺路线 /
  C MQTT 仿真与告警重规划 / D 仪表板 GUI 与系统验证
本项目五人版对应：
  A 黄伟翔（数据层 / CAD 提取 + 汇报 PPT）、B 张亚鹏（算法层 / A*）、
  C 裴锦龙（组长，IoT / 集成层）、D 凌啸宇（可视化 / 文档层）、
  E 刘乐（指导师，方案把关与评审建议，不承担编码任务）。
"""

# 四个基础角色定义
BASE_ROLES = {
    "A": {
        "letter": "A",
        "name": "布局与数据提取工程师",
        "person": "黄伟翔",
        "summary": "负责工厂 DXF 布局解析、设备/传感器/规则建模与可行性检查，并牵头汇报 PPT 制作。",
        "tasks": [
            "解析 DXF 布局，提取设备、传感器、障碍、任务与工位坐标",
            "维护 models.py 工单/工序/设备/传感器模型与 factory_data.json",
            "实现 scheduler.py 可行性映射、贪心基线与转运时间估算",
            "校验 DXF/XDATA 与 factory_data 字段一致性，输出提取审计说明",
            "汇总工程架构、分工与演示要点，制作汇报 PPT",
        ],
        "modules": ["models.py", "dxf_extract.py", "scheduler.py", "csv_io.py"],
        "artifacts": ["factory_data.json", "布局/参数化 DXF", "可行性检查结果"],
        "acceptance": "A 准则：设备/传感器/工序/出入库字段完整，DXF 与数据一致，可行性检查无悬空工序。",
    },
    "B": {
        "letter": "B",
        "name": "Dijkstra 路径与 A* 工艺路线工程师",
        "person": "张亚鹏",
        "summary": "负责场内 Dijkstra 导航与 A* 工艺路线/加工顺序优化。",
        "tasks": [
            "实现 path_planner.py 栅格 Dijkstra 最短路，输出航点、路径长度与绕行比",
            "实现 astar.py 通用 A* 框架（开放/关闭表、启发、回溯）",
            "完成工艺路径、加工优先级、出入库次序三类 A* 优化，与贪心基线对比",
            "在告警禁用设备后重跑 A*，输出 process/schedule/warehouse 三份 CSV",
        ],
        "modules": ["astar.py", "path_planner.py", "process_optimize.py",
                     "priority_optimize.py", "warehouse_optimize.py"],
        "artifacts": ["process_plan.csv", "schedule.csv", "warehouse_sequence.csv",
                      "路径航点与绕行比", "A* 基线对比数据"],
        "acceptance": "B 准则：三类 A* 均有解且优于贪心基线，节点/代价可追溯，禁用设备后不排入可行集。",
    },
    "C": {
        "letter": "C",
        "name": "MQTT 仿真与告警重规划工程师（组长）",
        "person": "裴锦龙",
        "summary": "统筹进度与分工协调，负责进程内/MQTT 数据流、告警判定与故障联动重规划。",
        "tasks": [
            "实现 mqtt_simulator.py 按节拍发布温度/振动/状态读数到约定主题",
            "实现 mqtt_handler.py 订阅、分类、更新实时状态并写 sensor_log.csv",
            "实现 monitor.py 三级告警判定（NORMAL/WARNING/ALARM）并隔离故障设备",
            "实现 replan.py 故障后替换可用设备、触发三类重优化并写 replan_log.csv",
        ],
        "modules": ["mqtt_simulator.py", "mqtt_handler.py", "monitor.py", "replan.py"],
        "artifacts": ["sensor_log.csv", "replan_log.csv", "告警/重规划事件记录"],
        "acceptance": "C 准则：告警计数与故障设备一致，阈值/主题正确，故障设备真正禁用，重规划后路径可走通。",
    },
    "D": {
        "letter": "D",
        "name": "仪表板 GUI 与系统验证工程师",
        "person": "凌啸宇",
        "summary": "负责多页签交互控制台、趋势/图形可视化、系统验证与文档材料。",
        "tasks": [
            "实现 console_app.py 与前端多页签控制台：概览/路径/趋势/日志/验证/图形/A*/分工",
            "实现 console_service.py 会话启停、手动告警、状态聚合与 API 对接",
            "实现 validation_report.py 独立自检并输出 PASS/FAIL 统计",
            "汇总报告、截图、同行评审与录屏等文档交付物",
        ],
        "modules": ["console_service.py", "console_app.py", "validation_report.py", "web/"],
        "artifacts": ["交互控制台", "validation_report.txt", "报告 PDF", "截图/录屏", "同行评审表"],
        "acceptance": "D 准则：控制台三态可演示，自检统计与实际一致，8 个页签数据可回溯到交付 CSV/日志。",
    },
}

# 2/3/4/5 人版本的角色拼装（letter 引用 BASE_ROLES）
_VERSIONS = {
    2: ["AB", "CD"],
    3: ["A", "BC", "D"],
    4: ["A", "B", "C", "D"],
    5: ["A", "B", "C", "D", "E"],
}

# 5 人版指导师：方案与架构把关、阶段评审建议，不承担编码任务
_EXTRA_E = {
    "letter": "E",
    "name": "指导师",
    "person": "刘乐",
    "summary": "项目指导、方案与架构把关、阶段评审建议，不承担具体编码任务。",
    "tasks": ["审阅需求与方案框架，提出指导意见",
              "抽查算法方案与数据流设计，给出改进建议",
              "答辩前整体把关，检查交付物完整性与汇报口径"],
    "modules": [],
    "artifacts": ["指导意见", "阶段评审记录", "答辩把关建议"],
    "acceptance": "指导准则：方案架构合理、评审意见可追溯，交付物口径一致。",
}


def _combine(letters: str) -> dict:
    """合并多个基础角色为一个复合角色。"""
    if len(letters) == 1:
        return dict(BASE_ROLES[letters])
    merged = {"letter": letters, "name": "", "person": "",
              "summary": "", "tasks": [], "modules": [],
              "artifacts": [], "acceptance": ""}
    names = []
    for ch in letters:
        role = BASE_ROLES[ch]
        merged["tasks"].extend(role["tasks"])
        merged["modules"].extend(role["modules"])
        merged["artifacts"].extend(role["artifacts"])
        if role["person"] not in names:
            names.append(role["person"])
    merged["name"] = " + ".join(BASE_ROLES[ch]["name"] for ch in letters)
    merged["person"] = "、".join(names)
    merged["summary"] = "合并角色：" + "；".join(BASE_ROLES[ch]["summary"] for ch in letters)
    merged["acceptance"] = " ".join(BASE_ROLES[ch]["acceptance"] for ch in letters)
    return merged


def get_roles() -> dict:
    """返回控制台分工接口数据：默认 4 人，含 2–5 人版本。"""
    versions = []
    for count, groups in _VERSIONS.items():
        roles = []
        for grp in groups:
            if grp == "E":
                roles.append(dict(_EXTRA_E))
            else:
                roles.append(_combine(grp))
        versions.append({"label": f"{count} 人", "role_count": count, "roles": roles})
    return {
        "task": "task3",
        "title": "任务 3 · 数字孪生车间（布局提取 / Dijkstra 场内导航 / "
                 "A* 工艺路线与加工顺序优化 / MQTT 重规划 / 仪表板与 GUI）",
        "default_size": 5,
        "legend": "2–5 人技术角色可伸缩划分：覆盖布局 CAD、数据提取与工厂规则、"
                  "Dijkstra 场内导航、A* 工艺路线与加工顺序优化、MQTT/告警重规划、"
                  "仪表板/GUI/系统验证；人数增加时拆分技术工作包，人数减少时合并相邻角色。"
                  "五人版另设指导师负责方案把关与评审建议。",
        "versions": versions,
    }
