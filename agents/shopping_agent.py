# 购物规划
import re
from datetime import datetime
from agents.base_agent import BaseAgent
from python.modules.agent_config import SHOPPING_API_CONFIG, SHOPPING_SYSTEM_PROMPT


class ShoppingAgent(BaseAgent):
    def __init__(self):
        super().__init__(SHOPPING_API_CONFIG, SHOPPING_SYSTEM_PROMPT, name="shopping")

    def pre_think(self, context: str):
        from knowledge.retriever import search, format_citations
        kb_keywords = []
        # 根据当前月份添加季节关键词
        month = datetime.now().month
        season_map = {(3, 4, 5): "春季", (6, 7, 8): "夏季", (9, 10, 11): "秋季", (12, 1, 2): "冬季"}
        for months, season in season_map.items():
            if month in months:
                kb_keywords.append(season)
                break
        # 检测性价比/选购相关关键词
        for kw in ["性价比", "便宜", "省钱", "实惠", "挑选", "新鲜", "选购"]:
            if kw in context:
                kb_keywords.append(kw)
        # 提取食材名
        food_names = re.findall(r'[\u4e00-\u9fa5]{2,4}', context)
        stop = {"用户", "健康", "顾问", "辩论", "黑板", "建议", "方案", "提案", "节约",
                "心理", "食谱", "购物", "主持", "共识", "立场", "摘要", "烹饪", "方式",
                "角度", "评估", "禁忌", "每日", "限量", "工具", "结果", "查询", "今日",
                "愿望", "状况", "情况", "状态", "信息", "基础"}
        food_names = [f for f in food_names if f not in stop][:5]
        kb_keywords.extend(food_names)

        if kb_keywords:
            results = search("shopping_seasonal.json", kb_keywords, top_k=3)
            citation_block = format_citations(results, "时令食材与选购指南")
            if citation_block:
                self._sources.extend([r["source"] for r in results])
                return citation_block + "\n\n请基于以上时令数据生成采购清单，引用知识库时标注来源编号 [N]。\n\n--- 原始讨论内容 ---\n" + context
        return context

    def get_data_sources(self):
        return list(set(self._sources))
