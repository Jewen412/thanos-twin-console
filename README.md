# 灭霸的霸道 · 数字孪生车间交互控制台

数字孪生车间 Capstone3 的多页签 Web 控制台：Dijkstra 场内路径、A* 工艺路线 / 加工顺序、
MQTT 仿真传感器数据流、三级告警与故障联动重规划、传感器趋势、验证证据与图形参数化预览。

运行模式：进程内离线模拟（`USE_LOCAL_MOCK=True`），不依赖真实 MQTT broker 与 AutoCAD。

## 一、本地运行

```powershell
pip install -r requirements.txt
python scripts\console_app.py
# 浏览器打开 http://127.0.0.1:5000
```

服务监听 `0.0.0.0`，端口读环境变量 `PORT`（默认 5000）。

已核验基线：`/api/state`(2808B)、`/api/tasks`(3334B)、`/api/validation`(1977B)、`/web/app.js`(15261B) 均 200。

## 二、目录结构

```
├── scripts/
│   ├── console_app.py        # Flask Web 入口（本仓库启动入口）
│   ├── console_service.py    # 控制台业务服务层（会话/告警/聚合/API）
│   ├── config.py             # 全局配置（监听 0.0.0.0，端口读 PORT）
│   ├── models.py             # 工单/工序/设备/传感器模型
│   ├── csv_io.py            # 统一 CSV 读写
│   ├── path_planner.py       # 场内 Dijkstra 栅格规划
│   ├── astar.py             # 通用 A* 搜索框架
│   ├── process_optimize.py  # 工艺路径优化
│   ├── priority_optimize.py # 加工优先级优化
│   ├── warehouse_optimize.py # 出入库次序优化
│   ├── mqtt_simulator.py    # 传感器数据模拟器（发布）
│   ├── mqtt_handler.py      # 订阅分类（写 sensor_log.csv）
│   ├── monitor.py           # 告警检测与受影响设备识别
│   ├── replan.py            # 禁用设备 + 三类重优化
│   ├── roles.py             # 2–5 人可伸缩分工数据
│   └── validation_report.py # 独立自检并输出 validation_report.txt
├── web/                      # 前端：console.html / app.js / style.css
├── data/                     # 种子 JSON 与运行生成的 CSV（日志启动自动重建）
├── reports/                  # validation_report.txt（运行时重建）
├── Procfile                  # Render 启动命令：python scripts/console_app.py
├── runtime.txt               # Python 3.12.6
├── requirements.txt
└── DEPLOY.md                 # 部署步骤与核验清单
```

## 三、部署到 Render（永久固定网址，免费档）

1. 用 GitHub 登录 https://dashboard.render.com 并授权本仓库 `Jewen412/thanos-twin-console`。
2. **New → Web Service**，选本仓库。
3. 配置：
   - Runtime: Python 3.12（`runtime.txt` 已指定 `python-3.12.6`）
   - Build Command: `pip install -r requirements.txt`
   - Start Command: 由 `Procfile` 提供（`python scripts/console_app.py`）
4. 点 **Create Web Service**，首次构建约 3–6 分钟；上线后地址形如 `https://<service>.onrender.com`。

免费档约束：512MB 内存；空闲约 15 分钟后休眠，冷启动 30–50 秒；无需绑卡。

### 上线后核验

依次访问，均应 200 且长度与本地基线一致：
`/`、`/api/state`(2808)、`/api/tasks`(3334)、`/api/validation`(1977)、`/web/app.js`(15261)。

## 四、主要 API

| 路由 | 说明 |
|---|---|
| `GET /api/state` | 概览：设备状态、告警/重规划计数、阈值、位姿 |
| `GET /api/tasks` | 搬运任务表（初始/当前目标、路径长度、绕行比、修订） |
| `GET /api/path?task_id=` | 单任务 Dijkstra 路径航点与工位 |
| `GET /api/sensors/trend?machine=&signal=&window=` | 传感器趋势序列 |
| `GET /api/logs` | 告警与重规划事件、应用事件日志 |
| `GET /api/validation` | 独立自检 PASS/FAIL 与交付 mission 摘要 |
| `GET /api/graphics/options` / `/api/graphics/meta` | 图形参数与图层元数据 |
| `GET /api/process-route` | A* 工艺路线 / 加工顺序表与基线对比 |
| `POST /api/session/start` · `/stop` · `/reset` | 会话启停 / 重置 |
| `POST /api/alarm` | 手动触发超温 / 故障告警并联动重规划 |

## 五、说明

- 装饰角色 PNG 为二进制素材，未随源码入库；运行日志 CSV 启动时自动重建。
- 离线模式不启动 MQTT broker、不调用 AutoCAD；在线模式把 `config.py` 的 `USE_LOCAL_MOCK` 改为 `False` 并配置 broker。
