# 实时食材视觉识别服务（独立 Flask 进程，端口 8002）
from __future__ import annotations

import threading
import time
from collections import deque
from pathlib import Path
from typing import Any

from flask import Flask, Response, jsonify, request

try:
    from flask_cors import CORS
except ImportError:
    CORS = None

try:
    import cv2
except ImportError:
    cv2 = None

try:
    from ultralytics import YOLO
except ImportError:
    YOLO = None

app = Flask(__name__)
if CORS:
    CORS(app)
else:
    @app.after_request
    def _cors(response):
        response.headers['Access-Control-Allow-Origin'] = '*'
        response.headers['Access-Control-Allow-Methods'] = 'GET, POST, OPTIONS'
        response.headers['Access-Control-Allow-Headers'] = 'Content-Type'
        return response

BASE_DIR = Path(__file__).resolve().parent.parent.parent
MODEL_PATH = BASE_DIR / "best.pt"

CLASS_NAMES = {
    0: "土豆", 1: "大蒜", 2: "柑橘", 3: "柚子", 4: "梨子",
    5: "樱桃", 6: "橙子", 7: "火龙果", 8: "番茄", 9: "白菜",
    10: "白萝卜", 11: "绿葡萄", 12: "胡萝卜", 13: "芒果",
    14: "花生", 15: "花菜", 16: "苹果", 17: "茄子", 18: "草莓",
    19: "菠萝", 20: "西瓜", 21: "西蓝花", 22: "辣椒", 23: "香蕉",
    24: "黄瓜", 25: "黑葡萄", 26: "龙眼",
}

FOOD_CATEGORY_MAP = {
    "土豆": "根茎类", "大蒜": "蔬菜", "柑橘": "水果", "柚子": "水果",
    "梨子": "水果", "樱桃": "水果", "橙子": "水果", "火龙果": "水果",
    "番茄": "蔬菜", "白菜": "蔬菜", "白萝卜": "根茎类", "绿葡萄": "水果",
    "胡萝卜": "根茎类", "芒果": "水果", "花生": "坚果豆类", "花菜": "蔬菜",
    "苹果": "水果", "茄子": "蔬菜", "草莓": "水果", "菠萝": "水果",
    "西瓜": "水果", "西蓝花": "蔬菜", "辣椒": "蔬菜", "香蕉": "水果",
    "黄瓜": "蔬菜", "黑葡萄": "水果", "龙眼": "水果",
}


class FoodDetector:
    def __init__(self, model_path: Path) -> None:
        self.model_path = model_path
        self.model: YOLO | None = None
        self.camera: Any | None = None
        self.lock = threading.Lock()
        self.events = deque(maxlen=100)
        self.latest_items: dict[str, dict[str, Any]] = {}
        self.last_seen_by_track: dict[int, float] = {}
        self.last_frame: bytes | None = None
        self.error_message: str | None = None
        self._running = False

    def setup(self) -> None:
        if self._running:
            return
        # 重新尝试导入（安装后首次可能需要）
        global cv2, YOLO
        if cv2 is None:
            try:
                import cv2 as _cv2
                cv2 = _cv2
            except ImportError:
                pass
        if YOLO is None:
            try:
                from ultralytics import YOLO as _YOLO
                YOLO = _YOLO
            except ImportError:
                pass
        if YOLO is None or cv2 is None:
            missing = []
            if YOLO is None: missing.append("ultralytics")
            if cv2 is None: missing.append("opencv-python")
            self.error_message = f"缺少依赖：{', '.join(missing)}"
            return
        if not self.model_path.exists():
            self.error_message = f"未找到模型文件：{self.model_path.name}"
            return
        self.model = YOLO(str(self.model_path))
        self.camera = cv2.VideoCapture(0, cv2.CAP_DSHOW)
        self.camera.set(cv2.CAP_PROP_FRAME_WIDTH, 1280)
        self.camera.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)
        if not self.camera.isOpened():
            self.error_message = "摄像头打开失败，请确认没有被其他程序占用。"
        else:
            self._running = True

    def _update_records(self, name: str, track_id: int | None, confidence: float) -> None:
        now = time.time()
        category = FOOD_CATEGORY_MAP.get(name, "未分类")
        existing = self.latest_items.get(name)
        if track_id is not None:
            last_seen = self.last_seen_by_track.get(track_id, 0)
            if now - last_seen < 1.5:
                if existing is None or confidence >= existing["confidence"]:
                    self.latest_items[name] = {"name": name, "category": category, "confidence": round(confidence, 3), "time": now}
                return
            self.last_seen_by_track[track_id] = now
        if existing is not None and confidence < existing["confidence"]:
            return
        if existing is None:
            self.events.appendleft({"name": name, "category": category, "confidence": round(confidence, 3), "time": now, "track_id": track_id})
        self.latest_items[name] = {"name": name, "category": category, "confidence": round(confidence, 3), "time": now}

    def _encode_error_frame(self, message: str) -> bytes | None:
        if cv2 is None: return None
        import numpy as np
        canvas = np.zeros((720, 1280, 3), dtype="uint8")
        canvas[:] = (32, 32, 32)
        cv2.putText(canvas, message, (40, 120), cv2.FONT_HERSHEY_SIMPLEX, 1, (255, 255, 255), 2, cv2.LINE_AA)
        ok, buf = cv2.imencode(".jpg", canvas)
        return buf.tobytes() if ok else None

    def generate_frames(self):
        if self.model is None or self.camera is None or self.error_message:
            frame = self._encode_error_frame(self.error_message or "服务初始化失败")
            if frame:
                while True:
                    yield b"--frame\r\nContent-Type: image/jpeg\r\n\r\n" + frame + b"\r\n"
                    time.sleep(0.5)
            return
        while True:
            ok, frame = self.camera.read()
            if not ok:
                fb = self._encode_error_frame("无法读取摄像头画面")
                if fb:
                    yield b"--frame\r\nContent-Type: image/jpeg\r\n\r\n" + fb + b"\r\n"
                time.sleep(0.5)
                continue
            results = self.model.track(source=frame, persist=True, conf=0.7, iou=0.5, verbose=False)
            result = results[0]
            plotted = frame.copy()
            boxes = result.boxes
            if boxes is not None and boxes.cls is not None:
                ids = boxes.id.int().tolist() if boxes.id is not None else [None] * len(boxes)
                for box, cls_id, tid, conf in zip(boxes.xyxy.int().tolist(), boxes.cls.int().tolist(), ids, boxes.conf.tolist()):
                    name = CLASS_NAMES.get(cls_id, str(cls_id))
                    self._update_records(name, tid, conf)
                    x1, y1, x2, y2 = box
                    label = f"ID {tid} | {name} {conf:.2f}" if tid is not None else f"{name} {conf:.2f}"
                    cv2.rectangle(plotted, (x1, y1), (x2, y2), (0, 255, 0), 2)
                    cv2.putText(plotted, label, (x1, max(24, y1 - 10)), cv2.FONT_HERSHEY_SIMPLEX, 0.65, (0, 255, 0), 2, cv2.LINE_AA)
            ok, buf = cv2.imencode(".jpg", plotted)
            if not ok: continue
            fb = buf.tobytes()
            with self.lock:
                self.last_frame = fb
            yield b"--frame\r\nContent-Type: image/jpeg\r\n\r\n" + fb + b"\r\n"

    def get_status(self) -> dict:
        items = sorted(self.latest_items.values(), key=lambda x: x["time"], reverse=True)[:12]
        cats: dict[str, list[str]] = {}
        for it in items:
            cats.setdefault(it["category"], []).append(it["name"])
        return {
            "ok": self.error_message is None,
            "error": self.error_message,
            "items": items,
            "categories": {c: sorted(set(n)) for c, n in cats.items()},
            "events": list(self.events)[:20],
        }


detector = FoodDetector(MODEL_PATH)


@app.before_request
def _ensure_setup():
    if not detector._running and detector.error_message is None:
        detector.setup()


@app.route("/video_feed")
def video_feed():
    return Response(detector.generate_frames(), mimetype="multipart/x-mixed-replace; boundary=frame")


@app.route("/api/status")
def api_status():
    return jsonify(detector.get_status())


@app.route("/api/clear", methods=["POST"])
def api_clear():
    detector.latest_items.clear()
    detector.events.clear()
    return jsonify({"ok": True})


if __name__ == "__main__":
    print("=== 视觉识别服务启动于 http://localhost:8002 ===")
    app.run(host="0.0.0.0", port=8002, debug=False, threaded=True)
