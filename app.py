from flask import Flask, render_template, request, jsonify, session, redirect, url_for
from flask_socketio import SocketIO, emit
import threading
import time
import random
import datetime
import subprocess
import re
import json
import os

app = Flask(__name__)
app.secret_key = 'aquarium_secret_key_2024'
socketio = SocketIO(app, cors_allowed_origins="*")

# ===================== 超參數設定 =====================
SIMULATION_MODE = True  # True=模擬模式, False=正常模式(需硬體)

# ===================== 系統狀態 =====================
system_state = {
    # 溫度
    "room_temp": 25.3,
    "water_temp": 26.1,
    "thermal_temp": 24.8,
    # 溫控
    "cooling_mode": "auto",   # manual / auto
    "cooling_active": False,
    "heating_mode": "auto",   # manual / auto
    "heating_active": False,
    # 燈光
    "light_on": False,
    "light_mode": "manual",   # manual / auto / scheduled
    "light_schedule_on": "07:00",
    "light_schedule_off": "21:00",
    # 水幫浦
    "pump_on": False,
    "water_change_on": False,
    "water_change_volume": 10,  # 公升
    "water_change_interval": 7,  # 天
    # 插座
    "outlet_1": False,
    "outlet_2": False,
    "outlet_3": False,
    # 插座電力監控 (各組: voltage, current, watt, kwh, duration_sec)
    "outlet_1_v": 0.0, "outlet_1_a": 0.0, "outlet_1_w": 0.0, "outlet_1_kwh": 0.0, "outlet_1_sec": 0,
    "outlet_2_v": 0.0, "outlet_2_a": 0.0, "outlet_2_w": 0.0, "outlet_2_kwh": 0.0, "outlet_2_sec": 0,
    "outlet_3_v": 0.0, "outlet_3_a": 0.0, "outlet_3_w": 0.0, "outlet_3_kwh": 0.0, "outlet_3_sec": 0,
    "outlet_1_name": "過濾馬達", "outlet_2_name": "UV 殺菌燈", "outlet_3_name": "CO₂ 電磁閥",
    # 飼料
    "feeder_auto": False,
    "feeder_schedule": ["08:00", "18:00"],
    "feeder_amount": 3,  # 1-10
    "feeder_x": 50,
    "feeder_y": 50,
    # 電能
    "power_kwh": 0.0,
    "power_w": 0.0,
    # ZeroTier
    "zerotier_ip": "未連線",
    "zerotier_network": "",
    # YOLO
    "yolo_active": False,
    "fish_count": 0,
}

# 日誌
logs = []

def add_log(action, category="系統", detail=""):
    entry = {
        "time": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "category": category,
        "action": action,
        "detail": detail,
    }
    logs.insert(0, entry)
    if len(logs) > 500:
        logs.pop()

add_log("系統啟動", "系統", f"模擬模式: {SIMULATION_MODE}")

# ===================== ZeroTier IP 查詢 =====================
def get_zerotier_ip():
    try:
        result = subprocess.run(["zerotier-cli", "listnetworks"], capture_output=True, text=True, timeout=5)
        lines = result.stdout.strip().split("\n")
        for line in lines[1:]:
            parts = line.split()
            if len(parts) >= 9:
                ip_cidr = parts[8]
                ip = ip_cidr.split("/")[0]
                network_id = parts[2]
                return ip, network_id
    except Exception:
        pass
    if SIMULATION_MODE:
        return "10.147.20.88", "a09acf02334b65d9"
    return "未連線", ""

def update_zerotier():
    ip, net = get_zerotier_ip()
    system_state["zerotier_ip"] = ip
    system_state["zerotier_network"] = net

# ===================== 模擬感測器 =====================
def simulate_sensors():
    while True:
        if SIMULATION_MODE:
            system_state["room_temp"] = round(24.0 + random.uniform(-1.5, 2.5), 1)
            system_state["water_temp"] = round(25.5 + random.uniform(-1.0, 1.5), 1)
            system_state["thermal_temp"] = round(system_state["water_temp"] - random.uniform(0.5, 2.0), 1)
            system_state["power_w"] = round(random.uniform(15, 85), 1)
            system_state["power_kwh"] = round(system_state["power_kwh"] + system_state["power_w"] / 3600000, 4)
            system_state["fish_count"] = random.randint(4, 8) if system_state["yolo_active"] else 0

            # 自動溫控邏輯
            if system_state["cooling_mode"] == "auto":
                system_state["cooling_active"] = system_state["water_temp"] > 27.0
            if system_state["heating_mode"] == "auto":
                system_state["heating_active"] = system_state["water_temp"] < 24.0

            # 插座電力模擬
            outlet_profiles = {
                1: {"v": 110.0, "a_range": (0.3, 0.5),   "w_base": 35},
                2: {"v": 110.0, "a_range": (0.18, 0.22), "w_base": 20},
                3: {"v": 110.0, "a_range": (0.05, 0.1),  "w_base": 8},
            }
            for n, p in outlet_profiles.items():
                k = f"outlet_{n}"
                if system_state[k]:
                    v = round(p["v"] + random.uniform(-1.5, 1.5), 1)
                    a = round(random.uniform(*p["a_range"]), 2)
                    w = round(v * a, 1)
                    system_state[f"{k}_v"] = v
                    system_state[f"{k}_a"] = a
                    system_state[f"{k}_w"] = w
                    system_state[f"{k}_sec"] += 2
                    system_state[f"{k}_kwh"] = round(
                        system_state[f"{k}_kwh"] + w / 3600000, 6)
                else:
                    system_state[f"{k}_v"] = 0.0
                    system_state[f"{k}_a"] = 0.0
                    system_state[f"{k}_w"] = 0.0

        # 定時燈光
        if system_state["light_mode"] == "scheduled":
            now = datetime.datetime.now().strftime("%H:%M")
            on_t = system_state["light_schedule_on"]
            off_t = system_state["light_schedule_off"]
            system_state["light_on"] = on_t <= now < off_t

        # 自動投餵
        if system_state["feeder_auto"]:
            now_str = datetime.datetime.now().strftime("%H:%M")
            for sched in system_state["feeder_schedule"]:
                if now_str == sched:
                    add_log(f"自動投餵 {system_state['feeder_amount']} 份", "投餵", sched)

        socketio.emit("sensor_update", system_state)
        time.sleep(2)

# ===================== 路由 =====================
@app.route("/")
def index():
    if not session.get("logged_in"):
        return redirect(url_for("login"))
    return render_template("dashboard.html", sim=SIMULATION_MODE)

@app.route("/login", methods=["GET", "POST"])
def login():
    error = None
    if request.method == "POST":
        u = request.form.get("username")
        p = request.form.get("password")
        if u == "user" and p == "ttu123":
            session["logged_in"] = True
            session["username"] = u
            add_log("登入成功", "帳號", u)
            return redirect(url_for("index"))
        else:
            error = "帳號或密碼錯誤"
            add_log("登入失敗", "帳號", u)
    return render_template("login.html", error=error)

@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))

# ===================== API =====================
@app.route("/api/state")
def api_state():
    return jsonify(system_state)

@app.route("/api/logs")
def api_logs():
    category = request.args.get("category", "全部")
    if category == "全部":
        return jsonify(logs[:100])
    return jsonify([l for l in logs if l["category"] == category][:100])

@app.route("/api/control", methods=["POST"])
def api_control():
    data = request.json
    action = data.get("action")
    value = data.get("value")

    # 溫控
    if action == "cooling_mode":
        system_state["cooling_mode"] = value
        add_log(f"製冷切換為{value}", "溫控")
    elif action == "cooling_toggle":
        system_state["cooling_active"] = not system_state["cooling_active"]
        add_log(f"製冷{'開啟' if system_state['cooling_active'] else '關閉'}", "溫控")
    elif action == "heating_mode":
        system_state["heating_mode"] = value
        add_log(f"加熱切換為{value}", "溫控")
    elif action == "heating_toggle":
        system_state["heating_active"] = not system_state["heating_active"]
        add_log(f"加熱{'開啟' if system_state['heating_active'] else '關閉'}", "溫控")
    # 燈光
    elif action == "light_toggle":
        system_state["light_on"] = not system_state["light_on"]
        add_log(f"燈光{'開啟' if system_state['light_on'] else '關閉'}", "燈光")
    elif action == "light_mode":
        system_state["light_mode"] = value
        add_log(f"燈光模式: {value}", "燈光")
    elif action == "light_schedule":
        system_state["light_schedule_on"] = value["on"]
        system_state["light_schedule_off"] = value["off"]
        add_log(f"燈光排程: {value['on']}~{value['off']}", "燈光")
    # 插座
    elif action in ["outlet_1", "outlet_2", "outlet_3"]:
        system_state[action] = not system_state[action]
        add_log(f"插座{'1' if action=='outlet_1' else '2' if action=='outlet_2' else '3'} {'開啟' if system_state[action] else '關閉'}", "插座")
    # 幫浦
    elif action == "pump_toggle":
        system_state["pump_on"] = not system_state["pump_on"]
        add_log(f"抽水馬達{'開啟' if system_state['pump_on'] else '關閉'}", "水幫浦")
    elif action == "water_change":
        system_state["water_change_on"] = not system_state["water_change_on"]
        add_log(f"換水{'開始' if system_state['water_change_on'] else '停止'} {system_state['water_change_volume']}L", "換水")
    elif action == "water_change_volume":
        system_state["water_change_volume"] = int(value)
        add_log(f"換水量設定: {value}L", "換水")
    elif action == "water_change_interval":
        system_state["water_change_interval"] = int(value)
        add_log(f"換水週期: {value}天", "換水")
    # 投餵
    elif action == "feed_manual":
        amt = int(value) if value else system_state["feeder_amount"]
        add_log(f"手動投餵 {amt} 份", "投餵", f"座標({system_state['feeder_x']},{system_state['feeder_y']})")
    elif action == "feeder_auto":
        system_state["feeder_auto"] = not system_state["feeder_auto"]
        add_log(f"自動投餵{'開啟' if system_state['feeder_auto'] else '關閉'}", "投餵")
    elif action == "feeder_amount":
        system_state["feeder_amount"] = int(value)
        add_log(f"投餵量設定: {value}份", "投餵")
    elif action == "feeder_schedule":
        system_state["feeder_schedule"] = value
        add_log(f"投餵排程更新: {', '.join(value)}", "投餵")
    elif action == "feeder_position":
        system_state["feeder_x"] = value["x"]
        system_state["feeder_y"] = value["y"]
    # YOLO
    elif action == "yolo_toggle":
        system_state["yolo_active"] = not system_state["yolo_active"]
        add_log(f"YOLO辨識{'開啟' if system_state['yolo_active'] else '關閉'}", "視覺")

    socketio.emit("sensor_update", system_state)
    return jsonify({"ok": True, "state": system_state})

@app.route("/api/zerotier/refresh")
def api_zerotier_refresh():
    update_zerotier()
    return jsonify({"ip": system_state["zerotier_ip"], "network": system_state["zerotier_network"]})

# ===================== 啟動 =====================
if __name__ == "__main__":
    update_zerotier()
    t = threading.Thread(target=simulate_sensors, daemon=True)
    t.start()
    socketio.run(app, host="0.0.0.0", port=5001, debug=False)
