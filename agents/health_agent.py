# 健康顾问
import re
import json
from agents.base_agent import BaseAgent
from python.modules.agent_config import HEALTH_API_CONFIG, HEALTH_SYSTEM_PROMPT


class HealthAgent(BaseAgent):
    def __init__(self):
        super().__init__(
            config=HEALTH_API_CONFIG,
            system_prompt=HEALTH_SYSTEM_PROMPT,
            name="health",
        )
        # 订阅规则
        self._watch = [
            {"intent": "any", "sender": "user"},
            {"intent": "propose", "sender": "any"},
            {"intent": "object", "sender": "any"},
            {"intent": "refine", "sender": "any"},
        ]
        # 注册工具
        self.register_tool("query_diet_rules", self._tool_query_diet_rules,
                           "根据用户疾病查询饮食禁忌规则")
        self.register_tool("query_nutrition", self._tool_query_nutrition,
                           "查询食材的权威营养数据")
        self.register_tool("check_sodium_risk", self._tool_check_sodium_risk,
                           "计算一组食材的总钠摄入量并评估风险")
        self.register_tool("calculate_bmi", self._tool_calculate_bmi,
                           "计算BMI并给出体质评估")

    # ── 工具实现 ──

    def _tool_query_diet_rules(self, conditions: list):
        from python.modules.diet_rules import match_user_conditions
        matched = match_user_conditions(conditions)
        self._sources.extend([r["reference"] for _, r in matched])
        return {
            "matched_diseases": [
                {"disease": d, "restrict": r["restrict"], "recommend": r["recommend"],
                 "limits": r.get("limits", {}), "reference": r["reference"]}
                for d, r in matched
            ]
        }

    def _tool_query_nutrition(self, food_name: str):
        from python.modules.nutrition_db import find_food
        data = find_food(food_name)
        if data:
            self._sources.append("中国食物成分表第6版")
            return {"found": True, "food": food_name, "per_100g": data.get("per_100g", {}),
                    "gi_value": data.get("gi_value"), "purine_level": data.get("purine_level")}
        return {"found": False, "food": food_name}

    def _tool_check_sodium_risk(self, foods: list, daily_limit_mg: float = 2000):
        from python.modules.nutrition_db import find_food
        total_sodium = 0
        details = []
        for food_name in foods:
            data = find_food(food_name)
            if data:
                sodium = float(data.get("per_100g", {}).get("钠(mg)", 0))
                total_sodium += sodium
                details.append({"food": food_name, "sodium_per_100g": sodium})
        risk = "低" if total_sodium < daily_limit_mg * 0.3 else \
               "中" if total_sodium < daily_limit_mg * 0.6 else "高"
        self._sources.append("中国食物成分表第6版")
        return {
            "total_sodium_mg": round(total_sodium, 1),
            "daily_limit_mg": daily_limit_mg,
            "utilization_pct": round(total_sodium / max(daily_limit_mg, 1) * 100, 1),
            "risk_level": risk,
            "details": details
        }

    def _tool_calculate_bmi(self, height_cm: float, weight_kg: float):
        if height_cm <= 0 or weight_kg <= 0:
            return {"error": "身高体重数据无效"}
        bmi = weight_kg / ((height_cm / 100) ** 2)
        category = "偏瘦" if bmi < 18.5 else "正常" if bmi < 24 else "超重" if bmi < 28 else "肥胖"
        return {"bmi": round(bmi, 1), "category": category,
                "calorie_advice": "增加热量摄入" if bmi < 18.5 else "维持当前摄入" if bmi < 24 else "减少热量摄入"}

    # ── pre_think: LLM调用前执行工具 ──

    def pre_think(self, context: str):
        parts = []

        # 1. 提取健康需求关键词
        needs = []
        needs_match = re.search(r'个性化需求[：:]\s*(.+?)(?:\n|$)', context)
        if needs_match:
            raw = needs_match.group(1).strip()
            try:
                needs = json.loads(raw) if raw.startswith('[') else [raw]
            except Exception:
                needs = [raw]
        disease_kw = ["高血压", "糖尿病", "高血脂", "痛风", "骨质疏松",
                      "冠心病", "控盐", "控糖", "成长发育", "补钙", "补锌"]
        needs.extend([k for k in disease_kw if k in context])
        needs = list(set(needs))

        if needs:
            rules = self.call_tool("query_diet_rules", conditions=needs)
            if rules.get("matched_diseases"):
                parts.append("【工具·饮食禁忌规则查询结果】")
                for item in rules["matched_diseases"]:
                    parts.append(f"▸ {item['disease']}（{item['reference']}）")
                    if item.get("restrict"):
                        parts.append(f"  禁忌: {'; '.join(item['restrict'][:4])}")
                    if item.get("recommend"):
                        parts.append(f"  推荐: {'; '.join(item['recommend'][:4])}")
                    if item.get("limits"):
                        parts.append(f"  限量: {', '.join(f'{k}≤{v}' for k, v in item['limits'].items())}")

        # 2. 提取食材名查营养（先用营养数据库验证，只保留真实存在的食材）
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
            if find_food(f):  # 只保留在营养数据库中找得到的
                food_names.append(f)
            if len(food_names) >= 6:
                break

        if food_names and any(k in " ".join(needs) for k in ["高血压", "控盐", "冠心病"]):
            sodium = self.call_tool("check_sodium_risk", foods=food_names[:10])
            if not sodium.get("error"):
                parts.append(f"\n【工具·钠摄入风险评估】")
                parts.append(f"  食材总钠: {sodium['total_sodium_mg']}mg, 占日限: {sodium['utilization_pct']}%, 风险: {sodium['risk_level']}")

        if food_names:
            parts.append("\n【工具·食材营养数据(中国食物成分表第6版)】")
            for fn in food_names[:6]:
                r = self.call_tool("query_nutrition", food_name=fn)
                if r.get("found"):
                    p = r["per_100g"]
                    line = f"  {fn}(每100g): 热量{p.get('热量(kcal)','-')}kcal, 蛋白质{p.get('蛋白质(g)','-')}g, 钠{p.get('钠(mg)','-')}mg, 钾{p.get('钾(mg)','-')}mg"
                    if r.get("gi_value"):
                        line += f", GI={r['gi_value']}"
                    if r.get("purine_level") == "high":
                        line += ", ⚠高嘌呤"
                    parts.append(line)

        # 3. BMI
        h_match = re.search(r'身高[：:]*\s*([\d.]+)\s*cm', context)
        w_match = re.search(r'体重[：:]*\s*([\d.]+)\s*kg', context)
        if h_match and w_match:
            bmi = self.call_tool("calculate_bmi", height_cm=float(h_match.group(1)), weight_kg=float(w_match.group(1)))
            if not bmi.get("error"):
                parts.append(f"\n【工具·BMI评估】BMI={bmi['bmi']}({bmi['category']}), {bmi['calorie_advice']}")

        # 4. 知识库检索：慢性病饮食指南（营养定量数据）
        from knowledge.retriever import search, format_citations
        kb_keywords = list(set(needs + [f for f in food_names[:4]]))
        if kb_keywords:
            results = search("health_diseases.json", kb_keywords, top_k=3)
            citation_block = format_citations(results, "慢性病饮食循证指南")
            if citation_block:
                parts.append("\n" + citation_block)
                self._sources.extend([r["source"] for r in results])

        # 5. 知识库检索：临床膳食指南（禁忌/推荐食物 + 权威出处链接）
        if kb_keywords:
            results2 = search("health_clinical_guidelines.json", kb_keywords, top_k=3)
            citation_block2 = format_citations(results2, "临床膳食权威指南")
            if citation_block2:
                parts.append("\n" + citation_block2)
                self._sources.extend([r["source"] for r in results2])

        if parts:
            return "\n".join(parts) + "\n\n请基于以上工具数据和知识库条目进行分析。发言中必须以 [编号] 标注引用来源，若知识条目含出处链接须一并附上，格式：「根据《中国高血压防治指南》([出处](URL)) [1]，每日钠摄入应<2000mg」。\n\n--- 原始讨论内容 ---\n" + context
        return context

    def post_think(self, reply: str):
        # 校验LLM是不是瞎编了营养数据
        sodium_claims = re.findall(r'钠.*?(\d+)\s*mg', reply)
        for claim in sodium_claims:
            if float(claim) > 5000:
                reply += "\n\n⚠️ [系统校验] 检测到可能的数据异常，建议以工具调用结果为准。"
                break
        return reply
