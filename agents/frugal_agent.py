# 节约顾问
from agents.base_agent import BaseAgent
from python.modules.agent_config import FRUGAL_API_CONFIG, FRUGAL_SYSTEM_PROMPT


class FrugalAgent(BaseAgent):
    def __init__(self):
        super().__init__(
            config=FRUGAL_API_CONFIG,
            system_prompt=FRUGAL_SYSTEM_PROMPT,
            name="frugal",
        )
        self._watch = [
            {"intent": "any", "sender": "user"},
            {"intent": "propose", "sender": "any"},
            {"intent": "object", "sender": "any"},
        ]
        self.register_tool("get_fridge_inventory", self._tool_get_inventory,
                           "获取冰箱当前库存及保质期")
        self.register_tool("find_expiring_items", self._tool_find_expiring,
                           "查找即将过期的食材")
        self.register_tool("calculate_utilization", self._tool_calc_utilization,
                           "计算食谱对冰箱库存的利用率")

    def _tool_get_inventory(self):
        import python.modules.db as db
        items = db.list_fridge_items()
        cats = {}
        for item in items:
            cat = item.get("category", "未分类")
            cats.setdefault(cat, []).append({
                "name": item["name"], "zone": item.get("zone", "fridge"),
                "expiration_date": item.get("expiration_date"),
            })
        self._sources.append("冰箱实时库存")
        return {"total": len(items), "by_category": cats}

    def _tool_find_expiring(self, days: int = 3):
        import python.modules.db as db
        from datetime import datetime
        items = db.list_fridge_items()
        now = datetime.now()
        expiring = []
        for item in items:
            exp = item.get("expiration_date")
            if exp:
                try:
                    exp_date = datetime.strptime(exp, "%Y-%m-%d")
                    days_left = (exp_date - now).days
                    if days_left <= days:
                        expiring.append({"name": item["name"], "days_left": days_left,
                                         "status": "已过期" if days_left < 0 else f"{days_left}天后过期"})
                except Exception:
                    pass
        expiring.sort(key=lambda x: x["days_left"])
        self._sources.append("冰箱实时库存")
        return {"expiring_count": len(expiring), "items": expiring}

    def _tool_calc_utilization(self, recipe_foods: list):
        import python.modules.db as db
        fridge = db.list_fridge_items()
        fridge_names = {item["name"] for item in fridge}
        used = [f for f in recipe_foods if f in fridge_names]
        unused = list(fridge_names - set(recipe_foods))[:10]
        return {
            "utilization_pct": round(len(used) / max(len(fridge_names), 1) * 100, 1),
            "used_from_fridge": used,
            "unused_in_fridge": unused,
            "need_to_buy": [f for f in recipe_foods if f not in fridge_names]
        }

    def pre_think(self, context: str) -> str:
        parts = []
        inventory = self.call_tool("get_fridge_inventory")
        if inventory.get("total", 0) > 0:
            parts.append(f"【工具·冰箱库存查询结果】(共{inventory['total']}种)")
            for cat, items in inventory["by_category"].items():
                names = [it["name"] for it in items]
                parts.append(f"  {cat}: {', '.join(names)}")

        expiring = self.call_tool("find_expiring_items", days=3)
        if expiring.get("expiring_count", 0) > 0:
            parts.append(f"\n【工具·过期预警】({expiring['expiring_count']}种需优先使用)")
            for item in expiring["items"]:
                parts.append(f"  ⚠️ {item['name']} — {item['status']}")
            parts.append("请在建议中务必优先安排这些食材！")

        # 知识库检索：食材保存与利用技巧
        from knowledge.retriever import search, format_citations
        kb_keywords = []
        # 从冰箱库存提取食材名作为检索词
        if inventory.get("total", 0) > 0:
            for cat, items in inventory["by_category"].items():
                kb_keywords.extend([it["name"] for it in items[:3]])
        for kw in ["剩菜", "剩饭", "边角料", "保存", "利用"]:
            if kw in context:
                kb_keywords.append(kw)
        if kb_keywords:
            results = search("frugal_storage.json", kb_keywords, top_k=3)
            citation_block = format_citations(results, "食材保存与利用指南")
            if citation_block:
                parts.append("\n" + citation_block)
                self._sources.extend([r["source"] for r in results])

        if parts:
            return "\n".join(parts) + "\n\n请基于以上数据提出食材利用建议，引用知识库时标注来源编号 [N]。\n\n--- 原始讨论内容 ---\n" + context
        return context
