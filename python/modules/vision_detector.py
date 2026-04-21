# YOLO 食材检测 + RapidOCR 文字识别 + 大模型拍照识别（Docker 部署版）
from __future__ import annotations
import re
import threading
import time
import base64
from collections import deque
from pathlib import Path
from typing import Any

cv2 = None
YOLO = None
RapidOCR = None
np = None

BASE_DIR = Path(__file__).resolve().parent.parent.parent
MODEL_PATH = BASE_DIR / "best.pt"

INFER_SIZE = 320
JPEG_QUALITY = 60

CLASS_NAMES = {
    0: "土豆", 1: "大蒜", 2: "柑橘", 3: "柚子", 4: "梨子",
    5: "樱桃", 6: "橙子", 7: "火龙果", 8: "番茄", 9: "白菜",
    10: "白萝卜", 11: "绿葡萄", 12: "胡萝卜", 13: "芒果",
    14: "花生", 15: "花菜", 16: "苹果", 17: "茄子", 18: "草莓",
    19: "菠萝", 20: "西瓜", 21: "西蓝花", 22: "辣椒", 23: "香蕉",
    24: "黄瓜", 25: "黑葡萄", 26: "龙眼",
}

FOOD_CATEGORY = {
    "土豆": "根茎类", "大蒜": "蔬菜", "柑橘": "水果", "柚子": "水果",
    "梨子": "水果", "樱桃": "水果", "橙子": "水果", "火龙果": "水果",
    "番茄": "蔬菜", "白菜": "蔬菜", "白萝卜": "根茎类", "绿葡萄": "水果",
    "胡萝卜": "根茎类", "芒果": "水果", "花生": "坚果豆类", "花菜": "蔬菜",
    "苹果": "水果", "茄子": "蔬菜", "草莓": "水果", "菠萝": "水果",
    "西瓜": "水果", "西蓝花": "蔬菜", "辣椒": "蔬菜", "香蕉": "水果",
    "黄瓜": "蔬菜", "黑葡萄": "水果", "龙眼": "水果",
}
/*AI辅助生成：Deepseek,2026-3-1*/
_DATE_RE = [
    re.compile(r"生产日期[：:\s]*(\d{4}[\.\-/年]\d{1,2}[\.\-/月]\d{1,2}日?)"),
    re.compile(r"保质期[：:\s]*(\d+\s*[天日个月年])"),
    re.compile(r"保质期[：:\s至到]*(\d{4}[\.\-/年]\d{1,2}[\.\-/月]\d{1,2}日?)"),
    re.compile(r"有效期[：:\s至到]*(\d{4}[\.\-/年]\d{1,2}[\.\-/月]\d{1,2}日?)"),
    re.compile(r"(\d{4}[\.\-/]\d{1,2}[\.\-/]\d{1,2})"),
    re.compile(r"(\d{4}年\d{1,2}月\d{1,2}日)"),
]


def _extract_dates(texts: list[str]) -> dict:
    full = " ".join(texts)
    result = {"production_date": None, "shelf_life": None, "expiration_date": None, "raw_texts": texts}
    m = _DATE_RE[0].search(full)
    if m:
        result["production_date"] = m.group(1).strip()
    m = _DATE_RE[1].search(full)
    if m:
        result["shelf_life"] = m.group(1).strip()
    for p in _DATE_RE[2:4]:
        m = p.search(full)
        if m:
            val = m.group(1).strip()
            if val != result.get("production_date"):
                result["expiration_date"] = val
                break
    if not result["production_date"]:
        for p in _DATE_RE[4:]:
            dates = p.findall(full)
            if dates:
                result["production_date"] = dates[0]
                if len(dates) >= 2:
                    result["expiration_date"] = dates[1]
                break
    if result["production_date"] and result["shelf_life"]:
        recomputed = _calc_expiration(result["production_date"], result["shelf_life"])
        if recomputed:
            result["expiration_date"] = recomputed
    return result


def _calc_expiration(production_date: str, shelf_life: str) -> str | None:
    from datetime import datetime as _dt, timedelta
    try:
        pd =0 production_date.replace("年", "-").replace("月", "-").replace("日", "").replace(".", "-").replace("/", "-").strip()
        for fmt in ("%Y-%m-%d",):
            try:
                d = _dt.strptime(pd, fmt)
                break
            except ValueError:
                continue
        else:
            return None
        m = re.match(r"(\d+)\s*(天|日|个月|月|年)", shelf_life.strip())
        if not m:
            return None
        num = int(m.group(1))
        unit = m.group(2)
        if unit in ("天", "日"):
            d += timedelta(days=num)
        elif unit in ("个月", "月"):
            month = d.month - 1 + num
            year = d.year + month // 12
            month = month % 12 + 1
            day = min(d.day, [31, 29 if year % 4 == 0 and (year % 100 != 0 or year % 400 == 0) else 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31][month - 1])
            d = d.replace(year=year, month=month, day=day)
        elif unit == "年":
            try:
                d = d.replace(year=d.year + num)
            except ValueError:
                d = d.replace(year=d.year + num, day=28)
        return d.strftime("%Y-%m-%d")
    except Exception:
        return None


def _try_import():
    global cv2, YOLO, RapidOCR, np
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
    if RapidOCR is None:
        try:
            from rapidocr_onnxruntime import RapidOCR as _RapidOCR
            RapidOCR = _RapidOCR
        except ImportError:
            pass
    if np is None:
        try:
            import numpy as _np
            np = _np
        except ImportError:
            pass


class FoodDetector:

    def __init__(self):
        self._model = None
        self._lock = threading.Lock()
        self._items: dict[str, dict] = {}
        self._events: deque = deque(maxlen=100)
        self._track_seen: dict[int, float] = {}
        self._running = False
        self.error: str | None = None
        self._on_detect_cb = None
        self._last_boxes = None
        self._frame_count = 0
        # RapidOCR（异步线程）
        self._ocr = None
        self._ocr_available = False
        self._ocr_lock = threading.Lock()
        self._ocr_results: dict = {}
        self._ocr_busy = False
        # LLM
        self._llm_lock = threading.Lock()
        self._llm_results: dict = {}
        self._llm_available = False

    @property
    def available(self) -> bool:
        _try_import()
        return cv2 is not None and YOLO is not None and MODEL_PATH.exists()

    def set_on_detect(self, cb):
        self._on_detect_cb = cb

    def start(self) -> bool:
        if self._running:
            return True
        _try_import()
        if cv2 is None or YOLO is None:
            self.error = "缺少依赖：pip install ultralytics opencv-python-headless"
            return False
        if not MODEL_PATH.exists():
            self.error = f"模型文件不存在：{MODEL_PATH.name}"
            return False
        try:
            self._model = YOLO(str(MODEL_PATH))
            dummy = np.zeros((480, 640, 3), dtype=np.uint8)
            self._model.predict(source=dummy, conf=0.6, verbose=False)
            self._running = True
            self.error = None
            print("[YOLO] 模型加载完成，等待浏览器帧...")
        except Exception as e:
            self.error = str(e)[:120]
            return False

        if RapidOCR is not None:
            try:
                self._ocr = RapidOCR()
                self._ocr_available = True
                print("[OCR] RapidOCR 初始化成功")
            except Exception as e:
                print(f"[OCR] RapidOCR 初始化失败: {e}")

        try:
            from python.modules.config import LLM_CONFIG
            if LLM_CONFIG.get("api_key"):
                self._llm_available = True
        except Exception:
            pass

        return True

    def stop(self):
        self._running = False

    def process_frame(self, jpeg_bytes):
        # 接收浏览器 JPEG 帧 -> YOLO 推理 -> 返回检测框坐标（前端 canvas 绘制）
        if not self._running or self._model is None:
            return {"error": "YOLO 未启动"}

        try:
            arr = np.frombuffer(jpeg_bytes, dtype=np.uint8)
            frame = cv2.imdecode(arr, cv2.IMREAD_COLOR)
            if frame is None:
                return {"error": "无法解码图片"}
        except Exception as e:
            return {"error": f"解码失败: {str(e)[:60]}"}

        detections = []
        self._frame_count += 1

        # YOLO 推理
        try:
            h, w = frame.shape[:2]
            if self._frame_count % 20 == 1:
                print(f"[YOLO] 收到帧 #{self._frame_count}, 尺寸={w}x{h}")
            results = self._model.track(
                source=frame, persist=True,
                conf=0.4, iou=0.5, verbose=False, imgsz=INFER_SIZE
            )
            boxes = results[0].boxes
            raw_count = len(boxes.cls) if boxes is not None and boxes.cls is not None else 0
            if raw_count > 0:
                print(f"[YOLO] 检测到 {raw_count} 个目标")
            if boxes is not None and boxes.cls is not None:
                ids = boxes.id.int().tolist() if boxes.id is not None else [None] * len(boxes)
                for box, cls_id, tid, conf in zip(
                    boxes.xyxy.int().tolist(), boxes.cls.int().tolist(), ids, boxes.conf.tolist()
                ):
                    name = CLASS_NAMES.get(cls_id, str(cls_id))
                    cat = FOOD_CATEGORY.get(name, "未分类")
                    self._update(name, tid, conf)
                    detections.append({
                        "name": name, "category": cat,
                        "confidence": round(conf, 3),
                        "bbox": [box[0], box[1], box[2], box[3]],
                        "track_id": tid
                    })
        except Exception as e:
            print(f"[YOLO] 推理异常: {e}")

        # OCR：异步执行，不阻塞帧处理
        if self._ocr_available and self._ocr is not None \
                and self._frame_count % 30 == 0 and not self._ocr_busy:
            self._ocr_busy = True
            frame_copy = frame.copy()
            threading.Thread(target=self._run_ocr_async, args=(frame_copy,), daemon=True).start()

        # 只返回 JSON，不返回标注图片
        return {
            "detections": detections,
            "items": self.get_items(),
            "frame_size": [frame.shape[1], frame.shape[0]],
        }

    def _run_ocr_async(self, frame):
        try:
            h, w = frame.shape[:2]
            big = cv2.resize(frame, (w * 2, h * 2), interpolation=cv2.INTER_CUBIC)
            ret = self._ocr(big)
            result = ret[0] if isinstance(ret, tuple) else ret
            texts = []
            if result:
                for line in result:
                    _, text, conf = line
                    if float(conf) > 0.4:
                        texts.append(text)
            if texts:
                date_info = _extract_dates(texts)
                date_info["source"] = "ocr"
                with self._ocr_lock:
                    self._ocr_results = date_info
        except Exception as e:
            print(f"[OCR] 异常: {e}")
        finally:
            self._ocr_busy = False

    def _draw_boxes(self, frame, box_data):
        if not box_data:
            return frame
        plotted = frame.copy()
        for (x1, y1, x2, y2), name, tid, conf in box_data:
            label = f"ID {tid} | {name} {conf:.2f}" if tid else f"{name} {conf:.2f}"
            cv2.rectangle(plotted, (x1, y1), (x2, y2), (0, 255, 0), 2)
            cv2.putText(plotted, label, (x1, max(24, y1 - 10)),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.55, (0, 255, 0), 2, cv2.LINE_AA)
        return plotted

    def recognize_with_llm(self, jpeg_bytes: bytes) -> dict:
        if not self._llm_available:
            return {"error": "LLM 未配置"}
        try:
            from openai import OpenAI
            from python.modules.config import LLM_CONFIG
            client = OpenAI(
                api_key=LLM_CONFIG["api_key"],
                base_url=LLM_CONFIG.get("base_url"),
                timeout=LLM_CONFIG.get("timeout", 20),
            )
            model = LLM_CONFIG.get("model", "")
            b64 = base64.b64encode(jpeg_bytes).decode("utf-8")
            _PROMPT = (
                "请仔细观察这张图片，提取以下信息并以JSON格式返回（不要其他文字）：\n"
                "{\n"
                '  "production_date": "生产日期（如有）",\n'
                '  "shelf_life": "保质期（如有，如12个月）",\n'
                '  "expiration_date": "到期日期（如有）",\n'
                '  "brand": "品牌名（如有）",\n'
                '  "product_name": "产品名称（如有）",\n'
                '  "texts": ["图片中所有可见的文字列表"]\n'
                "}\n"
                "如果某个字段看不到，值填null。只返回JSON，不要解释。"
            )
            resp = client.chat.completions.create(
                model=model, temperature=0.05, max_tokens=500,
                messages=[{"role": "user", "content": [
                    {"type": "text", "text": _PROMPT},
                    {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64}"}},
                ]}],
            )
            raw = resp.choices[0].message.content.strip()
            import json as _json
            if "```" in raw:
                raw = raw.split("```")[1]
                if raw.startswith("json"):
                    raw = raw[4:]
            data = _json.loads(raw)
            fresh = {
                "production_date": data.get("production_date"),
                "shelf_life": data.get("shelf_life"),
                "expiration_date": data.get("expiration_date"),
                "brand": data.get("brand"),
                "product_name": data.get("product_name"),
                "raw_texts": data.get("texts") or [],
                "source": "llm",
            }
            for k in ["production_date", "shelf_life", "expiration_date", "brand", "product_name"]:
                if fresh.get(k) in (None, "null", "无", ""):
                    fresh[k] = None

            with self._llm_lock:
                prev = self._llm_results or {}
                merged = dict(prev)
                for k, v in fresh.items():
                    if v not in (None, "null", "无", ""):
                        merged[k] = v
                pd = merged.get("production_date")
                sl = merged.get("shelf_life")
                if pd and sl:
                    recomputed = _calc_expiration(pd, sl)
                    if recomputed:
                        merged["expiration_date"] = recomputed
                self._llm_results = merged
            return merged
        except Exception as e:
            return {"error": str(e)[:120]}

    def _update(self, name: str, track_id: int | None, conf: float):
        now = time.time()
        cat = FOOD_CATEGORY.get(name, "未分类")
        existing = self._items.get(name)
        if track_id is not None:
            last = self._track_seen.get(track_id, 0)
            if now - last < 1.5:
                if not existing or conf >= existing["confidence"]:
                    self._items[name] = {"name": name, "category": cat, "confidence": round(conf, 3), "time": now}
                return
            self._track_seen[track_id] = now
        if existing and conf < existing["confidence"]:
            return
        is_new = existing is None
        self._items[name] = {"name": name, "category": cat, "confidence": round(conf, 3), "time": now}
        if is_new:
            self._events.appendleft({"name": name, "category": cat, "confidence": round(conf, 3), "time": now})
            if self._on_detect_cb:
                try:
                    self._on_detect_cb(name, cat)
                except Exception:
                    pass

    def get_items(self) -> list[dict]:
        return sorted(self._items.values(), key=lambda x: x["time"], reverse=True)[:20]

    def get_text_results(self) -> dict:
        with self._llm_lock:
            llm = dict(self._llm_results) if self._llm_results else {}
        with self._ocr_lock:
            ocr = dict(self._ocr_results) if self._ocr_results else {}

        def _recompute_expiration(d: dict) -> dict:
            pd = d.get("production_date")
            sl = d.get("shelf_life")
            if pd and sl:
                fresh = _calc_expiration(pd, sl)
                if fresh:
                    d["expiration_date"] = fresh
            return d

        if llm and not llm.get("_pending"):
            merged = dict(llm)
            for key in ["production_date", "shelf_life", "expiration_date"]:
                if not merged.get(key) and ocr.get(key):
                    merged[key] = ocr[key]
            llm_texts = set(merged.get("raw_texts") or [])
            ocr_texts = set(ocr.get("raw_texts") or [])
            merged["raw_texts"] = list(llm_texts | ocr_texts)
            return _recompute_expiration(merged)
        elif llm.get("_pending"):
            if ocr:
                ocr["_pending"] = True
                return _recompute_expiration(ocr)
            return {"_pending": True}
        elif ocr:
            return _recompute_expiration(ocr)
        return {}

    def get_status(self) -> dict:
        items = self.get_items()
        cats: dict[str, list[str]] = {}
        for it in items:
            cats.setdefault(it["category"], []).append(it["name"])
        return {
            "ok": self._running,
            "error": self.error,
            "available": self.available,
            "ocr_available": self._ocr_available or self._llm_available,
            "items": items,
            "categories": {c: sorted(set(n)) for c, n in cats.items()},
            "ocr": self.get_text_results(),
        }

    def clear(self):
        self._items.clear()
        self._events.clear()
        with self._ocr_lock:
            self._ocr_results = {}
        with self._llm_lock:
            self._llm_results = {}


detector = FoodDetector()
