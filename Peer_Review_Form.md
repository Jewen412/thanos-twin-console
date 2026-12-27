# 同行评审表（Peer Review Form）

> 交付物 #11，权重 10%。评审覆盖全部评分标准（A–I），每项写**具体观察**（看到的现象 / 证据）。
> 被评项目：数字孪生车间 Capstone3 ｜ 评审人：______ ｜ 日期：______

## 一、评分项逐条核对

| 准则 | 分值 | 具体观察（看到的现象 / 证据） | 自评得分 | 备注 |
|---|---|---|---|---|
| A. 工厂数据提取 | 10 | 从 `factory_data.json` 读到 8 个工位：CNC-01~04、CMM-01、RAW-01、FIN-01、WH-01；每台含坐标 (x,y)、类型（cnc/cmm/raw_buffer/finished_belt/warehouse）与传感器列表；CNC 类含温度·振动·状态，CMM 含温度·状态，缓冲/输送/仓储仅状态，分类与 `config.py` 初始清单一致；DXF 缺失时回退内置样例布局兜底。 | 10 | 提取数量 ≥4 达标 |
| B. 调度模型 | 10 | `models.py` 工单/工序/设备/传感器结构完整；工序带 operation、process_time、transport_time；`scheduler.is_feasible` 依次检查设备是否可用、是否 blocked、工序是否在设备能力清单内；`EQUIPMENT_CAPABILITY` 定义各 CNC 可加工的车/铣/钻能力；转运时间按工位距离 × 单位距离折算（0.5 分钟/单位）。 | 9 | 未建模排队等待与换批时间 |
| C. A* 优化 | 15 | 三类优化均在 `astar.py` 通用框架下出解（开放表/关闭表/代价回溯）；`validation_report.txt` 显示工艺路径 A* 代价=129.17 且优于贪心基线，优先级、出入库两类同样优于基线；导出 `process_plan.csv`（11 行）、`schedule.csv`（5 行）、`warehouse_sequence.csv`（9 行），表头与 `csv_io.py` 定义一致；贪心基线按“加工时间最短、同分取距离最近”选取。 | 14 | 启发式为距离类，未叠加交期/负荷权重 |
| D. MQTT 集成 | 10 | 主题约定 `factory/<dev_type>/<dev_id>/<signal>`，模拟器发布与订阅端解析一致；`mqtt_handler.handle_message` 按 temperature/vibration/status 分类，数值类统一转 float，追加写入 `sensor_log.csv`（8695 行，含 timestamp/device_id/signal/value/topic 五列）；当前默认 `USE_LOCAL_MOCK=True` 本地内存回调，关闭该开关后走 paho-mqtt 真实 broker。 | 9 | 真实 broker 链路未在演示环境实测 |
| E. 告警重优化 | 15 | `monitor.py` 按温度 ≥75.0℃、振动 ≥4.5 mm/s、status=fault 三类阈值检测；连续越限 2 拍（防抖）才把设备置为 blocked/available=False，连续正常 2 拍才解除；`replan.py` 重跑三类优化时可用设备集合排除告警设备，无解时保留原排程并记 warn；`replan_log.csv` 共 1529 行，含 event_time/device_id/alarm_type/detail/action，可见 disabled → replanned → recovered 事件链。 | 14 | 告警分级与历史回放展示偏弱 |
| F. 仪表板 | 15 | `dashboard.py` 启动 Flask 服务（127.0.0.1:5000），呈现 8 工位 3D 布局、实时传感器值、工单进度、温度/振动趋势子图与当前告警面板；设备越限变红并禁用，正常态全绿；支持旋转缩放查看；正常/告警/重优化三态截图已归档至 `docs/screenshots/`。 | 13 | 趋势为短时窗口，缺少历史回放 |
| G. 集成 | 10 | `run_digital_twin.py` 一键串联数据提取/调度/MQTT/监控/仪表板；捕获 KeyboardInterrupt 后停止 MQTT 线程、断开连接并释放仪表板资源，优雅退出。 | 9 | mock/真实环境切换依赖配置项，未做运行时探测 |
| H. 报告 | 10 | 仪表板已保留正常、告警、重优化三态截图；汇报 PPT 17 页含总体架构四层图与指标数据。**缺口**：汇总成册的结业报告 PDF 与系统架构图单独成稿尚未整理。 | 5 | 报告 PDF 待补 |
| I. 同行评审 | 5 | 本表逐项给出具体观察、证据文件与自评，优点、问题建议、总体结论齐全。 | 5 | 评审人签名/日期留空手填 |

## 二、优点（具体）

1. **优化对比可复现**：三类 A* 与贪心基线在同一状态空间、同一代价口径下对比，`validation_report.txt` 11/11 项通过，结论有 CSV 与报告支撑，不是口头宣称更优。
2. **告警闭环真实生效**：阈值检测 → 2 拍防抖 → 设备隔离（blocked/available=False）→ 重优化排除该设备 → 结果回写仪表板，链路在代码与日志中均可追踪，而非只写告警不落排程。
3. **配置集中、离线可演示**：阈值、主题、路径、设备清单集中在 `config.py`；无真实 MQTT broker、无 AutoCAD 环境时走本地 mock 与样例 DXF 兜底，保证现场演示链路可跑通。

## 三、问题与改进建议（具体到模块/文件）

| 模块/文件 | 问题描述 | 建议改进 |
|---|---|---|
| `docs/`、`reports/` | 汇总成册的结业报告 PDF 尚未整理；三态截图与演示录屏已补齐归档 | 整理报告章节与系统架构图；报告内嵌三态截图；录屏命名 `digital_twin_demo.mp4` |
| `mqtt_handler.py` / `config.py` | 默认本地 mock，真实 broker 发布-订阅链路未在演示环境实测 | 提供可切换的 broker 连接校验，连接失败时明确提示并回退 mock |
| `process_optimize.py` / `astar.py` | 启发式以距离/加工时间为主，未纳入交期紧急度、设备负荷均衡 | 在代价函数中增加交期权重与负荷惩罚项，做多目标调度 |
| `dashboard.py` | 趋势图为短时滚动窗口，缺少历史回放与告警时间线 | 增加按时间区间回放、告警事件时间轴标注 |
| `scripts/roles.py` | 角色映射仍为旧四人口径，未同步五人（含指导师刘乐、组长裴锦龙） | 对齐五人分工名单，保持文档与代码角色一致 |

## 四、总体结论

- 完成度：☐ 全部交付  ☑ 基本完成  ☐ 部分完成
- 是否达到评分要求：☐ 是  ☑ 否（差距：仅结业报告 PDF；三态截图、30 秒演示录屏已补齐，代码/数据/算法/可视化闭环已通过本地自检）
- 评审人签名：______
