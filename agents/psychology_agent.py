# 心理顾问
import re
from agents.base_agent import BaseAgent
from python.modules.agent_config import PSYCHOLOGY_API_CONFIG, PSYCHOLOGY_SYSTEM_PROMPT


class PsychologyAgent(BaseAgent):
    def __init__(self):
        super().__init__(
            config=PSYCHOLOGY_API_CONFIG,
            system_prompt=PSYCHOLOGY_SYSTEM_PROMPT,
            name="psychology",
        )

    def pre_think(self, context: str):
        from knowledge.retriever import search, format_citations
        # 提取心理/情感相关关键词
        kb_keywords = []
        keyword_map = {
            "老人": ["老人", "老年"], "孤独": ["孤独", "独居"],
            "情绪": ["情绪", "压力", "焦虑", "心情"], "家庭": ["家庭", "聚餐", "子女", "团圆"],
            "挑食": ["挑食", "偏食", "孩子", "儿童"], "抗拒": ["不愿", "固执", "不改", "习惯"],
            "食欲": ["食欲", "不想吃", "胃口"],
        }
        for group_key, triggers in keyword_map.items():
            if any(t in context for t in triggers):
                kb_keywords.append(group_key)
        # 补充用户角色关键词
        for kw in ["老年", "儿童", "孩子", "家庭"]:
            if kw in context and kw not in kb_keywords:
                kb_keywords.append(kw)

        if kb_keywords:
            results = search("psychology_eating.json", kb_keywords, top_k=3)
            citation_block = format_citations(results, "饮食心理与情感疏导")
            if citation_block:
                self._sources.extend([r["source"] for r in results])
                return citation_block + "\n\n请基于以上心理学知识进行分析，发言中以 [编号] 标注引用来源。\n\n--- 原始讨论内容 ---\n" + context
        return context

    def get_data_sources(self):
        return list(set(self._sources))
