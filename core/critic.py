# 反思层 - 检查输出是否满足约束、是否有冲突

from __future__ import annotations
from dataclasses import dataclass, field
from core.constraint_checker import ConstraintChecker


@dataclass
class CritiqueItem:
    agent: str
    passed: bool
    issues: list[str] = field(default_factory=list)
    rework_hint: str | None = None


@dataclass
class CritiqueResult:
    overall_passed: bool
    items: list[CritiqueItem] = field(default_factory=list)
    cross_agent_conflicts: list[str] = field(default_factory=list)
    constraint_summary: str = ""


class Critic:

    def __init__(self, checker):
        self.checker = checker

    def critique(self, recipe_text, blackboard_snapshot, host_agent=None):
        # 跑一遍约束检查 + LLM冲突检测
        items = []
        conflicts = []

        # 1. 程序化约束检查（食谱）
        recipe_violations = self.checker.check_recipe(recipe_text, agent="recipe")
        recipe_passed = len([v for v in recipe_violations if v.severity == "error"]) == 0

        recipe_issues = [v.description for v in recipe_violations]
        recipe_hint = None
        if not recipe_passed:
            recipe_hint = "存在健康禁忌冲突，请修改食谱：" + "; ".join(
                v.suggestion for v in recipe_violations if v.severity == "error"
            )

        items.append(CritiqueItem(
            agent="recipe",
            passed=recipe_passed,
            issues=recipe_issues,
            rework_hint=recipe_hint,
        ))

        # 2. LLM冲突检测（如果有host_agent）
        if host_agent and blackboard_snapshot:
            try:
                conflict_prompt = (
                    "请检查以下多智能体辩论输出是否存在Agent之间的矛盾或冲突。\n"
                    "只返回JSON，格式：{\"conflicts\": [\"冲突描述1\", ...], \"has_conflict\": true/false}\n\n"
                    f"黑板内容：\n{blackboard_snapshot[:1500]}"
                )
                raw = host_agent.call_once(conflict_prompt, temperature=0.1, max_tokens=400)
                import json
                start = raw.find("{")
                end = raw.rfind("}") + 1
                if start >= 0 and end > start:
                    result = json.loads(raw[start:end])
                    if result.get("has_conflict"):
                        conflicts = result.get("conflicts", [])
            except Exception:
                pass

        constraint_summary = self.checker.get_violation_summary()

        overall = all(item.passed for item in items) and len(conflicts) == 0

        return CritiqueResult(
            overall_passed=overall,
            items=items,
            cross_agent_conflicts=conflicts,
            constraint_summary=constraint_summary,
        )
