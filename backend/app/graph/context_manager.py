"""B6.7 上下文预算、来源裁剪与会话摘要。"""
from __future__ import annotations

import json
import math
from dataclasses import dataclass
from typing import Any, Mapping, Sequence

from app.learning import catalog

DEFAULT_CONTEXT_WINDOW = 131072
FALLBACK_CONTEXT_WINDOW = 16384
OUTPUT_RESERVE_TOKENS = 8192
NORMAL_SOFT_BUDGET = 32768
COMPLEX_SOFT_BUDGET = 65536
SUMMARY_TRIGGER_RATIO = 0.70
MAX_RECENT_MESSAGES = 24
MAX_SUMMARY_TEXT = 1200

SUMMARY_KEYS = (
    "goal",
    "topics",
    "resolved_points",
    "unresolved",
    "preferences",
    "evidence_ids",
    "resource_ids",
    "completed_tasks",
    "last_proactive_turn",
    "summary_text",
    "summary_version",
    "summary_updated_at",
)


@dataclass(frozen=True)
class ContextBudget:
    window_tokens: int
    soft_budget_tokens: int
    hard_budget_tokens: int
    output_reserve_tokens: int = OUTPUT_RESERVE_TOKENS

    @property
    def effective_budget_tokens(self) -> int:
        return min(self.soft_budget_tokens, self.hard_budget_tokens)

    @property
    def summary_trigger_tokens(self) -> int:
        return max(1, int(self.effective_budget_tokens * SUMMARY_TRIGGER_RATIO))


def estimate_tokens(value: Any) -> int:
    """供应商无关的保守估算：ASCII 约 3 字符/token，中文约 1.5 字/token。"""
    if value is None:
        return 0
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    if not text:
        return 0
    ascii_count = sum(1 for char in text if ord(char) < 128)
    non_ascii_count = len(text) - ascii_count
    return max(1, math.ceil(ascii_count / 3.0 + non_ascii_count / 1.5))


def resolve_context_window(endpoint: Any) -> int:
    value = getattr(endpoint, "context_window", None)
    if isinstance(endpoint, Mapping):
        value = endpoint.get("context_window")
    if isinstance(value, int) and not isinstance(value, bool) and 4096 <= value <= 1048576:
        return value
    return FALLBACK_CONTEXT_WINDOW


def budget_for_window(window_tokens: int, *, complex_task: bool = False) -> ContextBudget:
    soft = COMPLEX_SOFT_BUDGET if complex_task else NORMAL_SOFT_BUDGET
    hard = max(4096, int(window_tokens) - OUTPUT_RESERVE_TOKENS)
    return ContextBudget(
        window_tokens=max(4096, int(window_tokens)),
        soft_budget_tokens=min(soft, hard),
        hard_budget_tokens=hard,
    )


def compact_summary(summary: Mapping[str, Any] | None, *, summary_text_limit: int = 600) -> "dict[str, Any]":
    source = summary if isinstance(summary, Mapping) else {}
    result: "dict[str, Any]" = {}
    for key in SUMMARY_KEYS:
        value = source.get(key)
        if value in (None, "", [], {}):
            continue
        if key == "summary_text":
            result[key] = str(value)[:summary_text_limit]
        elif isinstance(value, list):
            result[key] = value[:12]
        else:
            result[key] = value
    return result


def _select_history(history: Sequence[Mapping[str, Any]], available_tokens: int) -> "tuple[list[dict[str, Any]], int]":
    selected: "list[dict[str, Any]]" = []
    used = 0
    for item in reversed(list(history)):
        message = {
            "role": str(item.get("role") or "user"),
            "content": str(item.get("content") or "")[:4000],
        }
        cost = estimate_tokens(message)
        if used + cost > available_tokens:
            break
        selected.append(message)
        used += cost
    selected.reverse()
    return selected, used


def build_context_bundle(
    *,
    message: str,
    page_context: Mapping[str, Any],
    history: Sequence[Mapping[str, Any]],
    summary: Mapping[str, Any] | None,
    observations: Mapping[str, Any] | None,
    context_window: int,
    complex_task: bool = False,
) -> "dict[str, Any]":
    budget = budget_for_window(context_window, complex_task=complex_task)
    current = str(message or "")[:4000]
    page = {
        key: page_context[key]
        for key in ("route", "kc_id", "problem_id", "view", "asset_id", "visualization_id", "selected_asset_id")
        if page_context.get(key) not in (None, "")
    }
    current_tokens = estimate_tokens(current)
    page_tokens = estimate_tokens(page)
    observation_value = observations if isinstance(observations, Mapping) else {}
    observation_tokens = estimate_tokens(observation_value)

    budget_tokens = budget.effective_budget_tokens
    omitted: "list[str]" = []
    summary_value = compact_summary(summary)
    summary_tokens = estimate_tokens(summary_value) if summary_value else 0
    if current_tokens + page_tokens + observation_tokens + summary_tokens > budget_tokens:
        summary_value = compact_summary(summary, summary_text_limit=240)
        summary_tokens = estimate_tokens(summary_value) if summary_value else 0
    if current_tokens + page_tokens + observation_tokens + summary_tokens > budget_tokens and summary_value:
        summary_value = {
            key: value for key, value in summary_value.items()
            if key in {"goal", "topics", "unresolved", "evidence_ids", "resource_ids"}
        }
        summary_tokens = estimate_tokens(summary_value)
        omitted.append("summary_text")
    if current_tokens + page_tokens + observation_tokens + summary_tokens > budget_tokens:
        summary_value = {}
        summary_tokens = 0
        omitted.append("summary")

    used = current_tokens + page_tokens + observation_tokens + summary_tokens
    available_history = max(0, budget_tokens - used)
    selected_history, history_tokens = _select_history(history, available_history)
    used += history_tokens
    if len(selected_history) < len(history):
        omitted.append("old_history")

    usage = {
        "estimated": True,
        "window_tokens": budget.window_tokens,
        "soft_budget_tokens": budget.effective_budget_tokens,
        "hard_budget_tokens": budget.hard_budget_tokens,
        "used_tokens": used,
        "summary_trigger_tokens": budget.summary_trigger_tokens,
        "summary_included": bool(summary_value),
        "truncated": bool(omitted),
        "omitted_sources": list(dict.fromkeys(omitted))[:10],
        "sources": {
            "current_message": current_tokens,
            "page_context": page_tokens,
            "observations": observation_tokens,
            "recent_history": history_tokens,
            "summary": summary_tokens,
        },
    }
    return {
        "message": current,
        "page_context": page,
        "history": selected_history,
        "summary": summary_value,
        "observations": observation_value,
        "context_usage": usage,
    }


def append_recent_messages(
    existing: Sequence[Mapping[str, Any]],
    *,
    user_message: str,
    assistant_message: str,
    max_messages: int = MAX_RECENT_MESSAGES,
) -> "list[dict[str, str]]":
    messages = [
        {"role": str(item.get("role") or "user"), "content": str(item.get("content") or "")[:8000]}
        for item in existing
        if item.get("content")
    ]
    messages.append({"role": "user", "content": str(user_message or "")[:4000]})
    if assistant_message:
        messages.append({"role": "assistant", "content": str(assistant_message)[:8000]})
    return messages[-max_messages:]


def _unique_strings(values: Sequence[Any], limit: int) -> "list[str]":
    result = []
    for value in values:
        text = str(value or "")
        if text and text not in result:
            result.append(text)
        if len(result) >= limit:
            break
    return result


def update_structured_summary(
    existing: Mapping[str, Any] | None,
    *,
    state: Mapping[str, Any],
    model_summary: str = "",
) -> "dict[str, Any]":
    base = dict(existing or {})
    intent = str(state.get("intent") or "")
    plan_summary = str(state.get("plan_summary") or "")
    answer = str(state.get("answer") or "")
    missing = [str(item) for item in state.get("missing") or []]
    topic_values = []
    if plan_summary:
        topic_values.extend(part.strip() for part in plan_summary.replace("并", "、").split("、"))
    current_kc = (state.get("page_context") or {}).get("kc_id")
    if current_kc:
        node = next((item for item in catalog.knowledge_tree().get("nodes") or [] if item.get("kc_id") == current_kc), None)
        topic_values.append(str((node or {}).get("name") or current_kc))
    base["topics"] = _unique_strings([*(base.get("topics") or []), *topic_values], 12)
    if not base.get("goal") and intent in {"learning_plan", "learning_status"}:
        base["goal"] = str(state.get("message") or "")[:300]
    resolved = list(base.get("resolved_points") or [])
    if answer and str(state.get("status") or "") in {"ok", "partial", "evidence_only"}:
        resolved.append(answer[:240])
    base["resolved_points"] = _unique_strings(resolved, 12)
    base["unresolved"] = _unique_strings(missing, 12)
    base["evidence_ids"] = _unique_strings([*(base.get("evidence_ids") or []), *(state.get("evidence_refs") or [])], 30)
    base["resource_ids"] = _unique_strings([*(base.get("resource_ids") or []), *(state.get("resource_ids") or [])], 30)
    tools = [str(item.get("tool") or "") for item in state.get("tool_summaries") or []]
    base["completed_tasks"] = _unique_strings([*(base.get("completed_tasks") or []), *tools], 20)
    if state.get("proactive_recommended"):
        try:
            base["last_proactive_turn"] = int(state.get("turn_index") or 0)
        except (TypeError, ValueError):
            pass
    if model_summary:
        base["summary_text"] = model_summary[:MAX_SUMMARY_TEXT]
    base["summary_version"] = 1
    base["summary_updated_at"] = float(__import__("time").time())
    return compact_summary(base, summary_text_limit=MAX_SUMMARY_TEXT)


def summary_prompt(summary: Mapping[str, Any], *, turn_count: int) -> "list[dict[str, str]]":
    return [
        {"role": "system", "content": (
            "你负责压缩学习助手的会话摘要。只输出 JSON，不要 Markdown。"
            "保留学习目标、已讨论主题、已确认结论、未解决问题、证据 ID 和资源 ID。"
            "不得新增未确认偏好，不得把摘要写成课程事实。格式："
            "{\"summary_text\":\"不超过800字的中文摘要\"}"
        )},
        {"role": "user", "content": json.dumps({"turn_count": turn_count, "summary": compact_summary(summary)}, ensure_ascii=False)},
    ]


__all__ = [
    "DEFAULT_CONTEXT_WINDOW",
    "FALLBACK_CONTEXT_WINDOW",
    "MAX_RECENT_MESSAGES",
    "NORMAL_SOFT_BUDGET",
    "COMPLEX_SOFT_BUDGET",
    "OUTPUT_RESERVE_TOKENS",
    "SUMMARY_TRIGGER_RATIO",
    "ContextBudget",
    "append_recent_messages",
    "budget_for_window",
    "build_context_bundle",
    "compact_summary",
    "estimate_tokens",
    "resolve_context_window",
    "summary_prompt",
    "update_structured_summary",
]