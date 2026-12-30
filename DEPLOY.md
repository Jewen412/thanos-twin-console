# 数字孪生车间控制台 · 部署说明（「灭霸的霸道」）

## 一、本地运行（已验证可用）
入口：`scripts/console_app.py`，监听 `0.0.0.0`，端口读环境变量 `PORT`（默认 5000）。

```bash
# 安装依赖
pip install -r requirements.txt

# 启动
set PORT=5055 && python scripts\console_app.py
# 浏览器打开 http://127.0.0.1:5055
```

已核验基线（PORT=5055）：
- `GET /` 200；`/api/state` 200（2808 字节）
- `/api/tasks` 200（3334 字节）；`/api/validation` 200（1977 字节）
- `/web/app.js` 200（15261 字节）

运行模式：进程内离线模拟（`USE_LOCAL_MOCK=True`），不依赖真实 MQTT broker / AutoCAD。
启动时自动重建 `data/sensor_log.csv`、`data/replan_log.csv`（运行日志，不入库）。

## 二、永久固定网址（Render 免费档，推荐）
前置：代码仓库 `github.com/Jewen412/thanos-twin-console`（main 分支）。

### 1. 代码入库（已完成）
后端入口/服务层/规划器/分工/配置与前端均已推送到 main。

### 2. 在 Render 创建服务（需本人浏览器操作）
1. 打开 https://dashboard.render.com ，用 GitHub 登录并授权 `Jewen412/thanos-twin-console`。
2. **New → Web Service**，选该仓库。
3. 配置：
   - Runtime: Python 3.12（`runtime.txt` 已指定 `python-3.12.6`）
   - Build Command: `pip install -r requirements.txt`
   - Start Command: 由 `Procfile` 提供，即 `python scripts/console_app.py`
4. 点 **Create Web Service**；首次构建约 3–6 分钟。
5. 上线后地址形如 `https://<service>.onrender.com`，浏览器打开即可。

免费档约束：512MB 内存；空闲约 15 分钟后休眠，冷启动 30–50 秒；无需绑卡。

### 3. 上线后公网核验
依次访问，均应返回 200 且长度与本地基线一致：
- `/`、`/api/state`(2808)、`/api/tasks`(3334)、`/api/validation`(1977)、`/web/app.js`(15261)

## 三、临时公网地址（本机保持开机，本机保持开机，网址重启会变）
本机无 ngrok/cloudflared。可用 npm 的 localtunnel 临时映射：
```bash
npm install -g localtunnel
# 先在本机启动控制台（PORT=5055），再开隧道：
lt --port 5055
```
得到 `https://<random>.loca.lt`；首次访问需按页面提示填入隧道口令。
注意：仅本机开机、Flask 进程运行期间有效；重启电脑/进程后网址会变。

## 四、已排除的运行期产物（不入库）
- 装饰角色 PNG：`web/assets/char1..7.png`（约 7.6MB，二进制，文本通道无法上传）
- 运行日志：`data/sensor_log.csv`、`data/replan_log.csv`（启动自动重建）
