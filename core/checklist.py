# 共识检查表，全部满足就结束辩论

from __future__ import annotations
import json


_ITEMS = [
    "health_proposal_made",
    "frugal_proposal_made",
    "core_conflict_identified",
    "compromise_reached",
    "psychological_addressed",
    "actionable_recommendation",
]


class ResolutionChecklist:
    def __init__(self):
        self._state: dict[str, bool] = {k: False for k in _ITEMS}

    @property
    def total(self):
        return len(_ITEMS)

    @property
    def satisfied_count(self):
        return sum(1 for v in self._state.values() if v)

    @property
    def all_satisfied(self):
        return all(self._state.values())

    # 解析LLM返回的JSON，更新状态
    def update_from_json(self, raw: str):
        try:
            # 提取 JSON 块（LLM 有时会在 JSON 前后加文字）
            start = raw.find("{")
            end   = raw.rfind("}") + 1
            if start == -1 or end == 0:
                return False
            data = json.loads(raw[start:end])
            for key in _ITEMS:
                if key in data and isinstance(data[key], bool):
                    self._state[key] = data[key]
            return True
        except Exception:
            return False

    def get_unsatisfied(self):
        return [k for k, v in self._state.items() if not v]

    def reset(self):
        self._state = {k: False for k in _ITEMS}

    def summary(self):
        lines = []
        for k, v in self._state.items():
            mark = "✅" if v else "⬜"
            lines.append(f"{mark} {k}")
        return "\n".join(lines)
