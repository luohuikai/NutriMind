# 状态追踪，记录Agent每一步的执行事件

from __future__ import annotations
import time
from typing import Callable


class StepTracer:

    def __init__(self):
        self._cbs = []
        self._cnt = 0
        # agent_name → 最近完成的 step_id（用于自动推导 triggered_by）
        self._last = {}

    def add_callback(self, cb):
        self._cbs.append(cb)

    def _emit(self, step):
        for cb in self._cbs:
            try:
                cb(step)
            except Exception:
                pass

    def _new_id(self):
        sid = f"s{self._cnt:04d}"
        self._cnt += 1
        return sid

    def reset(self):
        self._cnt = 0
        self._last.clear()

    def seed_user(self, step_id="s_user"):
        self._last["user"] = step_id
        self._emit({
            "id": step_id,
            "type": "step",
            "event": "phase",
            "agent": "user",
            "phase": "input",
            "label": "用户输入",
            "triggered_by": [],
            "timestamp": time.time(),
        })

    # Agent开始思考时调用
    def agent_thinking(
        self,
        agent,
        phase,
        action,
        round_num=0,
        triggered_by=None,
    ):
        if triggered_by is None:
            # 默认：由其他所有 agent 的最近发言触发（排除自身）
            triggered_by = [v for k, v in self._last.items() if k != agent]

        sid = self._new_id()
        self._emit({
            "id": sid,
            "type": "step",
            "event": "thinking",
            "agent": agent,
            "phase": phase,
            "action": action,
            "round": round_num,
            "triggered_by": triggered_by,
            "timestamp": time.time(),
        })
        return sid

    # Agent发言完成
    def agent_done(
        self,
        step_id,
        agent,
        content,
        passed=False,
    ):
        status = "pass" if passed else "done"
        self._emit({
            "id": step_id,
            "type": "step",
            "event": status,                        # "done" or "pass"
            "agent": agent,
            "status": status,
            "content_preview": content[:80].replace("\n", " ") if content else "",
            "timestamp": time.time(),
        })
        # PASS 不更新 _last，不成为后续 triggered_by 的来源
        if not passed:
            self._last[agent] = step_id

    def checklist_updated(
        self,
        round_num,
        satisfied,
        total,
        all_done,
        triggered_by=None,
    ):
        if triggered_by is None:
            triggered_by = list(self._last.values())

        sid = self._new_id()
        self._emit({
            "id": sid,
            "type": "step",
            "event": "checklist",
            "agent": "host",
            "phase": "checklist",
            "action": "evaluate",
            "round": round_num,
            "triggered_by": triggered_by,
            "satisfied": satisfied,
            "total": total,
            "all_done": all_done,
            "timestamp": time.time(),
        })
        # 检查表节点本身也可成为下一步的触发源
        self._last["checklist"] = sid

    def phase_change(self, phase, label):
        sid = self._new_id()
        self._emit({
            "id": sid,
            "type": "step",
            "event": "phase",
            "agent": "system",
            "phase": phase,
            "label": label,
            "triggered_by": list(self._last.values()),
            "timestamp": time.time(),
        })
        self._last["system"] = sid
