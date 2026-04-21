# 黑板 - 所有Agent把提案/反驳发到这里

from __future__ import annotations
import time
from dataclasses import dataclass, field


@dataclass
class BlackboardEntry:
    agent:      str
    entry_type: str   # proposal / rebuttal / compromise / matrix / letter / system
    content:    str
    intent:     str = ""   # propose / object / support / refine / commit / done
    targets:    list = field(default_factory=list)
    timestamp:  float = field(default_factory=time.time)


class Blackboard:
    def __init__(self):
        self._entries: list[BlackboardEntry] = []

    def add(self, agent: str, entry_type: str, content: str,
            intent: str = "", targets=None):
        entry = BlackboardEntry(
            agent=agent, entry_type=entry_type, content=content,
            intent=intent, targets=targets or [],
        )
        self._entries.append(entry)
        return entry

    def get_all(self):
        return list(self._entries)

    def get_by_agent(self, agent: str):
        return [e for e in self._entries if e.agent == agent]

    def get_latest_by_agent(self, agent: str):
        entries = self.get_by_agent(agent)
        return entries[-1] if entries else None

    def get_latest_by_type(self, entry_type: str):
        matches = [e for e in self._entries if e.entry_type == entry_type]
        return matches[-1] if matches else None

    # 给LLM看的文本摘要
    def snapshot(self):
        if not self._entries:
            return "（黑板为空）"

        intent_labels = {
            "propose": "💡提案", "object": "⚔️反对", "support": "✅支持",
            "refine": "🔧修正", "commit": "📜承诺", "done": "🏁完成",
            "request_help": "🆘求助", "handoff": "🤝移交",
        }
        type_labels = {
            "proposal": "提案", "rebuttal": "反驳", "compromise": "妥协",
            "matrix": "决策矩阵", "letter": "最终建议信", "system": "系统",
            "evaluate": "评估", "constraint_check": "约束检查",
            "quant_matrix": "量化矩阵", "summary": "摘要",
        }

        lines = []
        for e in self._entries:
            label = type_labels.get(e.entry_type, e.entry_type)
            intent_tag = intent_labels.get(e.intent, "") if e.intent else ""
            target_str = f" → {','.join(e.targets)}" if e.targets else ""
            content_preview = e.content[:300] + ("..." if len(e.content) > 300 else "")
            lines.append(f"[{e.agent} · {label}]{intent_tag}{target_str} {content_preview}")

        return "\n\n".join(lines)

    def get_by_intent(self, intent: str):
        return [e for e in self._entries if e.intent == intent]

    # 压缩黑板，保留关键信息
    def compress(self, summary_text: str):
        self._entries.clear()
        self.add("system", "summary", summary_text)

    def clear(self):
        self._entries.clear()
