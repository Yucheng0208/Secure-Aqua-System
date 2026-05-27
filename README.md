# AquaOS — 智慧魚缸管理系統

## 安裝

```bash
pip install -r requirements.txt
```

## 啟動

```bash
python app.py
```

瀏覽器開啟 `http://localhost:5000`  
ZeroTier 節點可透過 `http://<ZT-IP>:5000` 存取

## 登入

- 帳號：`user`
- 密碼：`ttu123`

## 超參數設定

編輯 `app.py` 頂部：

```python
SIMULATION_MODE = True   # 模擬模式（無需硬體）
SIMULATION_MODE = False  # 正常模式（需實體感測器）
```

## 功能一覽

| 功能 | 說明 |
|------|------|
| 儀表板 | 賽車儀表盤顯示室溫/水溫/溫控溫度 + 狀態總覽 |
| 溫控 | 製冷/加熱各自支援手動/自動模式 |
| 投餵 | 定時定量自動投餵 + 手動 + XY座標控制 |
| 燈光 | 手動/自動/定時排程三種模式 |
| 水管理 | 抽水馬達 + 換水量/週期設定 |
| 視覺 | YOLO 魚隻辨識 + 即時影像串流 |
| 電能 | 即時功率(W) + 累計用電(kWh) |
| 插座 | 三組智慧插座獨立控制 |
| 日誌 | 所有操作記錄，可按類別篩選 |
| ZeroTier | 自動偵測並顯示 ZT IP |

## ZeroTier 需求

正常模式下需安裝 ZeroTier 並執行：
```bash
zerotier-cli join <network-id>
```

## YOLO 擴充

在 `app.py` 的 `api_control` 中加入 YOLOv8 實體呼叫：
```python
elif action == "yolo_toggle":
    # 啟動 YOLO 推論執行緒
    from ultralytics import YOLO
    model = YOLO('yolov8n.pt')
    ...
```

## 硬體感測器擴充

在 `simulate_sensors()` 函式中，將 `SIMULATION_MODE = False` 的分支替換為實際 GPIO/I2C 讀值：
```python
if not SIMULATION_MODE:
    import board, adafruit_dht
    dht = adafruit_dht.DHT22(board.D4)
    system_state["water_temp"] = dht.temperature
    ...
```
