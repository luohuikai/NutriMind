import json
import os
from typing import List, Dict

_CACHE: Dict[str, list] = {}


def _load(kb_file: str) -> list:
    if kb_file in _CACHE:
        return _CACHE[kb_file]
    path = os.path.join(os.path.dirname(__file__), kb_file)
    with open(path, "r", encoding="utf-8") as f:
        entries = json.load(f)
    _CACHE[kb_file] = entries
    return entries


def search(kb_file: str, query_keywords: List[str], top_k: int = 5) -> List[dict]:
    """
    在指定知识库中按关键词检索。
    返回: [{id, title, source, evidence_level, content, score}, ...]
    """
    entries = _load(kb_file)
    scored = []
    for entry in entries:
        kws = entry.get("keywords", [])
        title = entry.get("title", "")
        content_str = json.dumps(entry.get("content", {}), ensure_ascii=False)
        score = 0
        for q in query_keywords:
            if q in kws:
                score += 3
            elif q in title:
                score += 2
            elif q in content_str:
                score += 1
        if score > 0:
            scored.append({**entry, "score": score})
    scored.sort(key=lambda x: -x["score"])
    return scored[:top_k]


def format_citations(results: List[dict], header: str) -> str:
    """将检索结果格式化为带引用标注的文本块（含出处链接）"""
    if not results:
        return ""
    lines = [f"【知识库·{header}】"]
    for i, r in enumerate(results, 1):
        ref_tag = f"[{i}]"
        source = r.get("source", "")
        url = r.get("source_url", "")
        level = r.get("evidence_level", "")
        level_str = f"(证据等级: {level})" if level else ""
        url_str = f" | 出处: {url}" if url else ""
        lines.append(f"\n{ref_tag} {r['title']} — {source}{level_str}{url_str}")
        content = r.get("content", {})
        if isinstance(content, dict):
            for k, v in content.items():
                if isinstance(v, list):
                    lines.append(f"  {k}: {'; '.join(str(x) for x in v)}")
                elif isinstance(v, dict):
                    lines.append(f"  {k}: {', '.join(f'{sk}{sv}' for sk, sv in v.items())}")
                else:
                    lines.append(f"  {k}: {v}")
        else:
            lines.append(f"  {content}")
    lines.append("")
    lines.append("⚠ 以上知识条目须在发言中以 [编号] 形式引用，格式：「根据《中国居民膳食指南2022》[1]，...」")
    lines.append("⚠ 若条目含出处链接，引用时须附上链接，格式：「...详见 [出处](URL) [1]」")
    return "\n".join(lines)
