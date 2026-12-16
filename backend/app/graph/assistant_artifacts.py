"""Agent 工具结果到前端 Artifact 的确定性投影。"""

from __future__ import annotations

from functools import lru_cache
from typing import Any, Mapping

from app.learning import catalog


def _as_items(value: Any) -> list[dict[str, Any]]:
    return [dict(item) for item in value if isinstance(item, Mapping)] if isinstance(value, list) else []


def artifact_for_tool_result(tool: str, data: Mapping[str, Any] | None, *, turn_id: str, index: int) -> dict[str, Any] | None:
    """把真实工具结果投影为可安全渲染的助手 Artifact。

    卡片只来自工具结果，不来自模型回答。没有可展示数据时返回 ``None``。
    """
    payload = data if isinstance(data, Mapping) else {}
    artifact_id = f"artifact_{turn_id or 'turn'}_{tool}_{index}"[:128]
    if tool == "search_course_evidence":
        items = []
        # 契约 assistantEvidencePayload.items.maxItems = 3：证据卡最多 3 条（与默认 k=3 对齐）。
        for item in _as_items(payload.get("hits"))[:3]:
            quote = str(item.get("quote") or item.get("snippet") or item.get("excerpt") or "")[:1200]
            cite_id = str(item.get("cite_id") or "")
            if not cite_id or not quote:
                continue
            items.append({
                "cite_id": cite_id[:128],
                "title": str(item.get("title") or "课程资料")[:200],
                "quote": quote,
                "page_start": item.get("page_start"),
                "page_end": item.get("page_end"),
                "heading_path": list(item.get("heading_path") or [])[:5],
                "open_url": str(item.get("open_url") or "")[:2048],
            })
        if not items:
            return None
        return {
            "contract_type": "assistant_artifact",
            "artifact_id": artifact_id,
            "artifact_kind": "evidence",
            "payload": {"title": "本轮课程证据", "items": items},
        }

    if tool == "query_case_catalog":
        items = _with_knowledge_labels(_as_items(payload.get("items")))
        if not items:
            return None
        return {
            "contract_type": "assistant_artifact",
            "artifact_id": artifact_id,
            "artifact_kind": "tool_result",
            "payload": {
                "tool": tool,
                "title": "教师案例",
                "status": payload.get("status"),
                "items": items[:5],
                "personal_status": payload.get("personal_status"),
                "warnings": list(payload.get("warnings") or []),
            },
        }

    if tool == "query_visualization_catalog":
        items = _with_knowledge_labels(_as_items(payload.get("items")))
        if not items:
            return None
        return {
            "contract_type": "assistant_artifact",
            "artifact_id": artifact_id,
            "artifact_kind": "tool_result",
            "payload": {
                "tool": tool,
                "title": "可视化资源",
                "status": payload.get("status"),
                "items": items[:5],
                "personal_status": payload.get("personal_status"),
                "warnings": list(payload.get("warnings") or []),
            },
        }

    if tool == "get_case":
        case_id = str(payload.get("case_id") or "")
        title = str(payload.get("title") or "")
        if not case_id or not title:
            return None
        return {
            "contract_type": "assistant_artifact",
            "artifact_id": artifact_id,
            "artifact_kind": "case",
            "payload": {
                "case_id": case_id,
                "title": title,
                "display_label": payload.get("display_label"),
                "hook_question": payload.get("hook_question"),
                "summary": payload.get("summary"),
                "difficulty": payload.get("difficulty"),
                "estimated_minutes": payload.get("estimated_minutes"),
                "concept_ids": list(payload.get("concept_ids") or [])[:8],
                "real_world_context": payload.get("real_world_context"),
                "problem": payload.get("problem"),
                "conclusion": payload.get("conclusion"),
                "step_titles": list(payload.get("step_titles") or [])[:10],
                "source_status": payload.get("source_status"),
            },
        }
    return None


def deterministic_summary(tool: str, data: Mapping[str, Any] | None) -> str:
    """用工具结果生成无模型降级摘要，不补造课程事实。"""
    payload = data if isinstance(data, Mapping) else {}
    if tool == "search_course_evidence":
        hits = _as_items(payload.get("hits"))
        if not hits:
            return ""
        titles = "、".join(str(item.get("title") or item.get("cite_id") or "课程资料") for item in hits[:3])
        return f"检索到 {len(hits)} 条课程证据：{titles}。可打开证据卡查看原文。"
    if tool == "query_case_catalog":
        items = _with_knowledge_labels(_as_items(payload.get("items")))
        if not items:
            return ""
        titles = "、".join(str(item.get("title") or item.get("display_label") or item.get("case_id") or "案例") for item in items[:5])
        return f"找到 {len(items)} 个教师案例：{titles}。可点击资源卡打开案例。"
    if tool == "query_visualization_catalog":
        items = _with_knowledge_labels(_as_items(payload.get("items")))
        if not items:
            return ""
        titles = "、".join(str(item.get("title") or item.get("display_label") or item.get("asset_id") or "可视化") for item in items[:5])
        return f"找到 {len(items)} 个可视化资源：{titles}。可点击资源卡打开可视化。"
    if tool == "get_case":
        title = str(payload.get("title") or "")
        if title:
            count = len(payload.get("step_titles") or [])
            return f"已读取案例“{title}”，包含 {count} 个步骤。可打开案例查看完整内容。"
    if tool == "get_learning_snapshot":
        if payload:
            return "已读取本轮学情摘要；个性化判断仍以页面中的结构化学习记录为准。"
    if tool == "get_course_context":
        node = payload.get("node") if isinstance(payload.get("node"), Mapping) else {}
        if node.get("name"):
            return f"已读取课程知识点“{node.get('name')}”。"
    if tool == "get_course_map":
        if payload:
            return "已读取课程地图和知识点结构。"
    return ""


__all__ = ["artifact_for_tool_result", "deterministic_summary"]

@lru_cache(maxsize=1)
def _knowledge_names() -> "dict[str, str]":
    nodes = catalog.knowledge_tree().get("nodes") or []
    return {
        str(node.get("kc_id")): str(node.get("name"))
        for node in nodes
        if node.get("kc_id") and node.get("name")
    }


def _with_knowledge_labels(items: "list[dict[str, Any]]") -> "list[dict[str, Any]]":
    names = _knowledge_names()
    result = []
    for item in items:
        copied = dict(item)
        ids = copied.get("concept_ids") or copied.get("kc_ids") or []
        copied["knowledge_labels"] = [
            names.get(str(kc_id), str(kc_id).replace("kc_", "").replace("_", " "))
            for kc_id in list(ids)[:3]
        ]
        result.append(copied)
    return result