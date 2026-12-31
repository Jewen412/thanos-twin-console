# -*- coding: utf-8 -*-
"""
console_app.py —— 交互控制台 Flask 入口（评分 G/F）
=====================================================================
挂载复用后端模块提供的多页签控制台 API，前端位于 web/ 目录。
运行：python scripts/console_app.py
访问：http://127.0.0.1:5000
"""

import os
import sys

from flask import Flask, jsonify, request, send_from_directory

import config
from console_service import ConsoleService

WEB_DIR = os.path.join(config.BASE_DIR, "web")

service = ConsoleService()
app = Flask(__name__, static_folder=WEB_DIR, static_url_path="/web")


@app.route("/")
def index():
    return send_from_directory(WEB_DIR, "console.html")


@app.route("/web/<path:filename>")
def web_static(filename):
    return send_from_directory(WEB_DIR, filename)


# ---------------------------------------------------------------- 状态概览
@app.route("/api/state")
def api_state():
    return jsonify(service.state())


@app.route("/api/tasks")
def api_tasks():
    return jsonify(service.tasks_view())


@app.route("/api/path")
def api_path():
    task_id = request.args.get("task_id")
    result = service.path_view(task_id) if task_id else None
    if not result:
        return jsonify({"ok": False, "error": "task not found"}), 404
    return jsonify(result)


# ---------------------------------------------------------------- 趋势/日志
@app.route("/api/sensors/trend")
@app.route("/api/trend")
def api_trend():
    machine = request.args.get("machine") or None
    signal = request.args.get("signal", "temperature")
    try:
        window = int(request.args.get("window", "30"))
    except ValueError:
        window = 30
    return jsonify(service.trend_view(machine, signal, window))


@app.route("/api/logs")
def api_logs():
    return jsonify(service.logs_view())


# ---------------------------------------------------------------- 验证/图形
@app.route("/api/validation")
def api_validation():
    return jsonify(service.validation_view())


@app.route("/api/graphics/options")
def api_graphics_options():
    return jsonify(service.graphics_options())


@app.route("/api/graphics/meta")
def api_graphics_meta():
    task_id = request.args.get("task_id") or (
        service.tasks[0]["task_id"] if service.tasks else "")
    return jsonify(service.graphics_meta(task_id))


@app.route("/api/process-route")
def api_process_route():
    return jsonify(service.process_route())


@app.route("/api/intelligence")
def api_intelligence():
    return jsonify(service.intelligence_view())


@app.route("/api/order")
def api_order():
    return jsonify(service.order_view())


@app.route("/api/roles")
def api_roles():
    return jsonify(service.roles())


# ---------------------------------------------------------------- 会话控制
@app.route("/api/session/start", methods=["POST"])
def api_session_start():
    return jsonify(service.start_session())


@app.route("/api/session/stop", methods=["POST"])
def api_session_stop():
    return jsonify(service.stop_session())


@app.route("/api/session/reset", methods=["POST"])
def api_session_reset():
    return jsonify(service.reset_session())


@app.route("/api/alarm", methods=["POST"])
def api_alarm():
    body = request.get_json(silent=True) or {}
    machine = body.get("machine") or body.get("machine_id")
    alarm_type = body.get("type", "overtemp")
    if not machine:
        return jsonify({"ok": False, "error": "machine required"}), 400
    return jsonify(service.manual_alarm(machine, alarm_type))


def main() -> None:
    print("=" * 60)
    print(" 灭霸的霸道正在启动中 ...")
    print("=" * 60)
    print(f"[console] 访问: http://{config.DASHBOARD_HOST}:{config.DASHBOARD_PORT}")
    app.run(host=config.DASHBOARD_HOST, port=config.DASHBOARD_PORT,
            debug=False, use_reloader=False)


if __name__ == "__main__":
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    main()
