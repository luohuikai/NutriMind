# 食谱顾问
import re
from agents.base_agent import BaseAgent
from python.modules.agent_config import RECIPE_API_CONFIG, RECIPE_SYSTEM_PROMPT


class RecipeAgent(BaseAgent):
    def __init__(self):
        super().__init__(RECIPE_API_CONFIG, RECIPE_SYSTEM_PROMPT, name="recipe")
        self._watch = [
            {"intent": "any", "sender": "user"},
            {"intent": "propose", "sender": "any"},
            {"intent": "refine", "sender": "any"},
        ]
        self.register_tool("query_nutrition_batch", self._tool_nutrition_batch,
                           "批量查询食材营养数据")
        self.register_tool("calculate_meal_nutrition", self._tool_calc_meal,
                           "计算一餐的总营养摄入量")

    def _tool_nutrition_batch(self, foods: list):
        from python.modules.nutrition_db import find_food
        results = {}
        for f in foods:
            data = find_food(f)
            if data:
                results[f] = data.get("per_100g", {})
                self._sources.append("中国食物成分表第6版")
        return results

    def _tool_calc_meal(self, food_amounts: dict):
        # 算一餐总营养，food_amounts格式: {"番茄": 200, "鸡蛋": 100} (克)
        from python.modules.nutrition_db import find_food
        totals = {}
        for food, amount_g in food_amounts.items():
            data = find_food(food)
            if data:
                per100 = data.get("per_100g", {})
                ratio = amount_g / 100
                for key, val in per100.items():
                    try:
                        totals[key] = totals.get(key, 0) + float(val) * ratio
                    except Exception:
                        pass
        return {k: round(v, 1) for k, v in totals.items()}

    def pre_think(self, context: str) -> str:
        from python.modules.nutrition_db import find_food
        food_candidates = re.findall(r'[\u4e00-\u9fa5]{2,4}', context)
        stop = {"用户", "健康", "顾问", "辩论", "黑板", "建议", "方案", "提案", "节约",
                "心理", "食谱", "购物", "主持", "共识", "立场", "摘要", "烹饪", "方式",
                "角度", "评估", "禁忌", "每日", "限量", "工具", "结果", "查询", "今日",
                "愿望", "状况", "情况", "心理", "状态", "信息", "基础", "成年人", "老年人",
                "视角", "平衡", "品质", "生活", "术语", "解释", "角色", "成年", "老年",
                "语气", "提示", "需求", "个性化", "分析", "启动", "智能", "系统", "模式",
                "数据", "知识库", "证据", "等级", "来源", "出处", "参考", "原则", "推荐",
                "限制", "注意", "事项", "条目", "引用", "格式", "编号", "标注", "规范"}
        food_names = []
        seen = set()
        for f in food_candidates:
            if f in stop or f in seen:
                continue
            seen.add(f)
            if find_food(f):
                food_names.append(f)
            if len(food_names) >= 8:
                break

        parts = []
        if food_names:
            batch = self.call_tool("query_nutrition_batch", foods=food_names)
            if batch:
                parts.append("【工具·食材营养速查(中国食物成分表第6版)】")
                for food, per100 in batch.items():
                    parts.append(f"  {food}: 热量{per100.get('热量(kcal)','-')}kcal, "
                                 f"蛋白质{per100.get('蛋白质(g)','-')}g, "
                                 f"维C{per100.get('维生素C(mg)','-')}mg, "
                                 f"钙{per100.get('钙(mg)','-')}mg")

        # 知识库检索：食材搭配与烹饪技巧
        from knowledge.retriever import search, format_citations
        kb_keywords = food_names[:4]
        # 检测烹饪/老年/食疗等上下文关键词
        for kw in ["搭配", "烹饪", "做法", "老年", "老人", "食疗", "养胃", "润肺"]:
            if kw in context:
                kb_keywords.append(kw)
        if kb_keywords:
            results = search("recipe_pairing.json", kb_keywords, top_k=3)
            citation_block = format_citations(results, "食材搭配与烹饪指南")
            if citation_block:
                parts.append("\n" + citation_block)
                self._sources.extend([r["source"] for r in results])

        if parts:
            return "\n".join(parts) + "\n\n请基于以上数据设计食谱，引用营养数据时标注来源编号 [N]。\n\n--- 原始讨论内容 ---\n" + context
        return context

    def get_data_sources(self):
        return list(set(self._sources))
