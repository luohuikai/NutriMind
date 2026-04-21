# 用户饮食习惯追踪，存到json文件

from __future__ import annotations
import json
import os
import time

_DEFAULT: dict = {
    "dietary": {
        "likes":             [],   # 喜欢的食材/菜式
        "dislikes":          [],   # 不喜欢的食材
        "restrictions":      [],   # 医疗/宗教禁忌（低盐、无麸质等）
        "budget_preference": "",   # 经济实惠 / 适中 / 品质优先
    },
    "language": {
        "style":          "natural",   # natural / formal / casual
        "prefers_detail": True,
        "notes":          [],          # 其他语言偏好备注
    },
    "sessions":     0,
    "last_updated": "",
}

_DATA_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "data")
# 兼容旧版单文件路径
_LEGACY_FILE = os.path.join(_DATA_DIR, "user_habits.json")


def _file_for(user_id):
    if user_id <= 0:
        return _LEGACY_FILE
    return os.path.join(_DATA_DIR, f"user_habits_{user_id}.json")


class HabitTracker:

    def __init__(self, user_id=0):
        self._user_id = user_id
        self._file = _file_for(user_id)
        self._data = self._load()

    def set_user(self, user_id):
        if user_id != self._user_id:
            self._user_id = user_id
            self._file = _file_for(user_id)
            self._data = self._load()

    # ---

    def _load(self):
        if os.path.exists(self._file):
            try:
                with open(self._file, "r", encoding="utf-8") as f:
                    data = json.load(f)
                for k, v in _DEFAULT.items():
                    if k not in data:
                        data[k] = v
                for k, v in _DEFAULT["dietary"].items():
                    data["dietary"].setdefault(k, v)
                for k, v in _DEFAULT["language"].items():
                    data["language"].setdefault(k, v)
                return data
            except Exception:
                pass
        import copy
        return copy.deepcopy(_DEFAULT)

    def save(self):
        self._data["last_updated"] = time.strftime("%Y-%m-%d %H:%M:%S")
        os.makedirs(os.path.dirname(self._file), exist_ok=True)
        with open(self._file, "w", encoding="utf-8") as f:
            json.dump(self._data, f, ensure_ascii=False, indent=2)

    # ---

    @property
    def data(self):
        return self._data

    # 生成给LLM看的习惯摘要
    def summary_for_prompt(self):
        d = self._data
        if d["sessions"] == 0:
            return ""

        parts = []
        dietary = d["dietary"]
        if dietary["likes"]:
            parts.append(f"偏好食材/菜式：{', '.join(dietary['likes'])}")
        if dietary["dislikes"]:
            parts.append(f"不喜欢：{', '.join(dietary['dislikes'])}")
        if dietary["restrictions"]:
            parts.append(f"饮食禁忌：{', '.join(dietary['restrictions'])}")
        if dietary["budget_preference"]:
            parts.append(f"消费倾向：{dietary['budget_preference']}")

        lang = d["language"]
        if lang.get("notes"):
            parts.append(f"语言偏好：{'; '.join(lang['notes'])}")

        if not parts:
            return ""

        return "【历史习惯参考（共 {} 次会话）】\n".format(d["sessions"]) + "\n".join(parts)

    # ---

    # 合并LLM提取的习惯数据
    def update_from_extraction(self, extracted):
        d = self._data["dietary"]
        lang = self._data["language"]

        def _merge_list(existing, new_items):
            for item in new_items:
                if item and item not in existing:
                    existing.append(item)

        _merge_list(d["likes"],        extracted.get("likes", []))
        _merge_list(d["dislikes"],     extracted.get("dislikes", []))
        _merge_list(d["restrictions"], extracted.get("restrictions", []))

        if extracted.get("budget_preference"):
            d["budget_preference"] = extracted["budget_preference"]

        _merge_list(lang["notes"], extracted.get("language_notes", []))

        self._data["sessions"] += 1
        self.save()

    def get_all(self):
        return self._data
