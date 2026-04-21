# 量化决策矩阵 - 各Agent给方案打分，加权排名

from __future__ import annotations
from dataclasses import dataclass, field


@dataclass
class DimensionScore:
    dimension: str       # 维度名称
    score: float         # 0-100分
    weight: float        # 权重（0-1）
    evaluator: str       # 评估者Agent名
    reasoning: str       # 打分理由
    reference: str = ""  # 数据来源


@dataclass
class ProposalEvaluation:
    proposal_name: str
    scores: list[DimensionScore] = field(default_factory=list)

    @property
    def weighted_total(self):
        if not self.scores:
            return 0
        return sum(s.score * s.weight for s in self.scores)

    @property
    def total_weight(self):
        return sum(s.weight for s in self.scores)

    @property
    def normalized_score(self):
        tw = self.total_weight
        return self.weighted_total / tw if tw > 0 else 0


class DecisionMatrix:

    # TODO 权重应该让用户自己调
    DEFAULT_WEIGHTS = {
        "营养均衡度": 0.25,
        "健康合规性": 0.25,
        "食材利用率": 0.20,
        "心理接受度": 0.15,
        "实操便捷度": 0.15,
    }

    def __init__(self, user_conditions=None):
        self.proposals: dict[str, ProposalEvaluation] = {}
        self._weights = dict(self.DEFAULT_WEIGHTS)

        # 根据用户健康状况动态调整权重
        if user_conditions:
            conditions_str = " ".join(str(c) for c in user_conditions)
            if any(k in conditions_str for k in ["高血压", "糖尿病", "冠心病", "高血脂"]):
                self._weights["健康合规性"] = 0.35
                self._weights["营养均衡度"] = 0.25
                self._weights["食材利用率"] = 0.15
                self._weights["心理接受度"] = 0.15
                self._weights["实操便捷度"] = 0.10
            if any(k in conditions_str for k in ["成长发育", "补钙", "补锌"]):
                self._weights["营养均衡度"] = 0.35
                self._weights["健康合规性"] = 0.20
                self._weights["心理接受度"] = 0.20
                self._weights["食材利用率"] = 0.15
                self._weights["实操便捷度"] = 0.10

    def add_score(self, name, dimension, score, evaluator, reasoning="", reference=""):
        if name not in self.proposals:
            self.proposals[name] = ProposalEvaluation(proposal_name=name)
        weight = self._weights.get(dimension, 0.1)
        self.proposals[name].scores.append(DimensionScore(
            dimension=dimension,
            score=min(100, max(0, score)),
            weight=weight,
            evaluator=evaluator,
            reasoning=reasoning,
            reference=reference,
        ))

    def compute_ranking(self):
        ranking = [(name, ev.normalized_score) for name, ev in self.proposals.items()]
        ranking.sort(key=lambda x: x[1], reverse=True)
        return ranking

    def to_markdown(self):
        if not self.proposals:
            return "（暂无评估数据）"

        ranking = self.compute_ranking()
        dimensions = list(self._weights.keys())

        lines = []
        lines.append("## 量化决策矩阵\n")
        lines.append("**维度权重：** " +
                     " | ".join(f"{d}({w:.0%})" for d, w in self._weights.items()))
        lines.append("")

        header = "| 方案 | " + " | ".join(dimensions) + " | 加权总分 |"
        separator = "|------|" + "------|" * len(dimensions) + "------|"
        lines.append(header)
        lines.append(separator)

        for name, total in ranking:
            eval_obj = self.proposals[name]
            dim_scores = {}
            for s in eval_obj.scores:
                dim_scores[s.dimension] = s.score

            cells = []
            for d in dimensions:
                v = dim_scores.get(d)
                cells.append(f"{v:.0f}" if isinstance(v, (int, float)) else "-")

            row = f"| {name} | " + " | ".join(cells) + f" | **{total:.1f}** |"
            lines.append(row)

        if ranking:
            best = ranking[0]
            lines.append(f"\n**推荐方案：{best[0]}（综合得分 {best[1]:.1f}/100）**")

        return "\n".join(lines)

    def to_dict(self):
        ranking = self.compute_ranking()
        return {
            "weights": self._weights,
            "proposals": {
                name: {
                    "scores": [
                        {"dimension": s.dimension, "score": s.score, "weight": s.weight,
                         "evaluator": s.evaluator, "reasoning": s.reasoning}
                        for s in ev.scores
                    ],
                    "weighted_total": ev.normalized_score,
                }
                for name, ev in self.proposals.items()
            },
            "ranking": [{"name": n, "score": s} for n, s in ranking],
        }

    def reset(self):
        self.proposals.clear()
