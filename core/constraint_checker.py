# 约束验证 - 检查Agent建议是否违反用户的硬性限制

from __future__ import annotations
from dataclasses import dataclass, field


@dataclass
class ConstraintViolation:
    severity: str        # "error" | "warning"
    rule: str            # 违反的规则名
    description: str     # 描述
    agent: str           # 产生此违规的Agent
    suggestion: str      # 修正建议


class ConstraintChecker:

    def __init__(self):
        self._user_constraints: dict = {}
        self._violations: list[ConstraintViolation] = []

    def set_user_constraints(self, profile, conditions):  # 根据用户档案设约束
        import json
        self._user_constraints = {
            "conditions": conditions,
            "sodium_limit": None,
            "calorie_limit": None,
            "restricted_foods": [],
            "recommended_foods": [],
        }

        try:
            from python.modules.diet_rules import match_user_conditions
            if isinstance(conditions, str):
                try:
                    conditions = json.loads(conditions)
                except Exception:
                    conditions = [conditions] if conditions else []
            matched = match_user_conditions(conditions)
            for disease, rules in matched:
                if "钠(mg)" in rules.get("limits", {}):
                    self._user_constraints["sodium_limit"] = rules["limits"]["钠(mg)"]
                if "热量(kcal)" in rules.get("limits", {}):
                    self._user_constraints["calorie_limit"] = rules["limits"]["热量(kcal)"]
                self._user_constraints["restricted_foods"].extend(rules.get("restrict", []))
                self._user_constraints["recommended_foods"].extend(rules.get("recommend", []))
        except Exception:
            pass

    def check_recipe(self, recipe_text, agent="recipe"):
        import re
        violations = []

        for restriction in self._user_constraints.get("restricted_foods", []):
            names = re.findall(r'[\u4e00-\u9fa5]{2,4}', restriction)
            skip = {"食物", "食品", "饮料", "含糖", "高盐", "高脂", "油炸", "精制"}
            for fn in names:
                if fn in skip:
                    continue
                if fn in recipe_text:
                    violations.append(ConstraintViolation(
                        severity="warning",
                        rule=f"饮食禁忌:{restriction}",
                        description=f"食谱中包含'{fn}'，可能与用户禁忌冲突",
                        agent=agent,
                        suggestion=f"考虑替换{fn}或调整用量/做法"
                    ))

        self._violations.extend(violations)
        return violations

    def check_nutrition_totals(self, totals, agent="recipe"):
        violations = []

        sodium_limit = self._user_constraints.get("sodium_limit")
        if sodium_limit:
            meal_sodium_limit = sodium_limit * 0.4  # 这里的40%是拍脑袋定的
            actual = float(totals.get("钠(mg)", 0))
            if actual > meal_sodium_limit:
                violations.append(ConstraintViolation(
                    severity="error",
                    rule=f"单餐钠限量{meal_sodium_limit:.0f}mg",
                    description=f"单餐钠摄入{actual:.0f}mg，超过日限量{sodium_limit}mg的40%",
                    agent=agent,
                    suggestion="减少高钠调味料用量或替换食材"
                ))

        calorie_limit = self._user_constraints.get("calorie_limit")
        if calorie_limit:
            meal_cal_limit = calorie_limit * 0.4
            actual = float(totals.get("热量(kcal)", 0))
            if actual > meal_cal_limit:
                violations.append(ConstraintViolation(
                    severity="warning",
                    rule=f"单餐热量限量{meal_cal_limit:.0f}kcal",
                    description=f"单餐热量{actual:.0f}kcal，偏高",
                    agent=agent,
                    suggestion="减少油脂用量或控制主食份量"
                ))

        self._violations.extend(violations)
        return violations

    def get_all_violations(self):
        return list(self._violations)

    def get_violation_summary(self):  # 给前端看的摘要
        if not self._violations:
            return "✅ 所有建议均通过约束检查"

        errors = [v for v in self._violations if v.severity == "error"]
        warnings = [v for v in self._violations if v.severity == "warning"]
        parts = []
        if errors:
            parts.append(f"❌ {len(errors)} 项严重违规")
            for v in errors:
                parts.append(f"  · {v.description}（建议：{v.suggestion}）")
        if warnings:
            parts.append(f"⚠️ {len(warnings)} 项需关注")
            for v in warnings:
                parts.append(f"  · {v.description}")
        return "\n".join(parts)

    def to_dict_list(self):
        return [
            {"severity": v.severity, "rule": v.rule, "description": v.description,
             "agent": v.agent, "suggestion": v.suggestion}
            for v in self._violations
        ]

    def reset(self):
        self._violations.clear()
        self._user_constraints.clear()
