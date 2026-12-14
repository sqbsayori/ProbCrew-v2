"""学情、教师案例和可视化目录只读工具。"""
from __future__ import annotations

import json
import re
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.core.errors import AppError
from app.learning import cases, catalog, store, visualization
from app.tools.agent import ToolContext, ToolPayload, ToolSpec, canonical_char_count, fit_list_to_budget

KC_ID_PATTERN = re.compile(r"^kc_[a-z0-9_]+$")
CASE_ID_PATTERN = re.compile(r"^case_[a-z0-9_]+$")


class _Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class LearningSnapshotInput(_Input):
    scope: Literal["all", "current"] = "all"
    kc_ids: "list[str]" = Field(default_factory=list, max_length=10)
    include: "list[Literal['mastery', 'wrong_questions', 'journey', 'recent_summary']]" = Field(
        default_factory=lambda: ["mastery", "wrong_questions", "journey"],
        max_length=4,
    )
    limit: int = Field(default=3, ge=1, le=5)

    @field_validator("kc_ids")
    @classmethod
    def _validate_kc_ids(cls, values: "list[str]") -> "list[str]":
        if any(not KC_ID_PATTERN.fullmatch(value) for value in values):
            raise ValueError("kc_ids 格式不正确")
        if len(set(values)) != len(values):
            raise ValueError("kc_ids 不能重复")
        return values

    @field_validator("include")
    @classmethod
    def _validate_include(cls, values: "list[str]") -> "list[str]":
        if not values:
            raise ValueError("include 不能为空")
        if len(set(values)) != len(values):
            raise ValueError("include 不能重复")
        return values


class CaseCatalogInput(_Input):
    scope: Literal["teacher", "auto", "personal"]
    query: str = Field(default="", max_length=200)
    kc_ids: "list[str]" = Field(default_factory=list, max_length=10)
    difficulty: "Literal['intro', 'intermediate', 'advanced'] | None" = None
    limit: int = Field(default=5, ge=1, le=5)

    @field_validator("kc_ids")
    @classmethod
    def _validate_kc_ids(cls, values: "list[str]") -> "list[str]":
        if any(not KC_ID_PATTERN.fullmatch(value) for value in values):
            raise ValueError("kc_ids 格式不正确")
        if len(set(values)) != len(values):
            raise ValueError("kc_ids 不能重复")
        return values


class GetCaseInput(_Input):
    case_id: str = Field(min_length=1, max_length=64)

    @field_validator("case_id")
    @classmethod
    def _validate_case_id(cls, value: str) -> str:
        if not CASE_ID_PATTERN.fullmatch(value):
            raise ValueError("case_id 格式不正确")
        return value


class VisualizationCatalogInput(_Input):
    scope: Literal["auto", "standard", "mine"] = "auto"
    query: str = Field(default="", max_length=200)
    kind: str = Field(default="", max_length=64)
    distribution: str = Field(default="", max_length=64)
    kc_id: "str | None" = Field(default=None, max_length=64)
    asset_id: "str | None" = Field(default=None, max_length=128)
    limit: int = Field(default=5, ge=1, le=5)

    @field_validator("kc_id")
    @classmethod
    def _validate_kc_id(cls, value: "str | None") -> "str | None":
        if value is not None and not KC_ID_PATTERN.fullmatch(value):
            raise ValueError("kc_id 格式不正确")
        return value


_CATALOG_FILLERS = (
    "有哪些可视化资源", "有哪些可视化", "可视化资源", "有什么可视化", "我想看", "帮我找",
    "找一下", "有哪些案例", "有什么案例", "现实案例", "相关案例", "案例", "可视化", "资源", "图表", "图片", "图",
)


def _compact(value: str) -> str:
    return re.sub(r"[\s，。！？、,.!?：:；;]+", "", str(value or "").lower())


def _distribution_id(message: str) -> str:
    text = _compact(message)
    for item in visualization.DISTRIBUTIONS:
        label = str(item.get("label") or "")
        identifier = str(item.get("id") or "")
        aliases = {label, label.replace("分布", "")}
        if len(identifier) >= 2:
            aliases.add(identifier)
        aliases = {alias for alias in aliases if len(_compact(alias)) >= 2}
        if any(_compact(alias) in text for alias in aliases):
            return str(item.get("id") or "")
    return ""


def _kc_id(message: str, page_context: Mapping[str, Any], explicit: "list[str]") -> str:
    if len(explicit) == 1:
        return explicit[0]
    current = page_context.get("kc_id")
    if isinstance(current, str) and current.startswith("kc_"):
        return current
    text = _compact(message)
    matches = []
    for node in catalog.knowledge_tree().get("nodes") or []:
        name = _compact(str(node.get("name") or ""))
        if name and name in text:
            matches.append((len(name), str(node.get("kc_id"))))
    return max(matches)[1] if matches else ""


def _clean_catalog_query(message: str) -> str:
    cleaned = str(message or "")
    for filler in _CATALOG_FILLERS:
        cleaned = cleaned.replace(filler, " ")
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" ，。！？、,.!?")
    return cleaned[:200]


def _connection(ctx: ToolContext):
    if ctx.connection is None:
        raise AppError("invalid_argument", "工具缺少数据库连接")
    return ctx.connection


def _wrong_view(item: "dict[str, Any]") -> "dict[str, Any]":
    return {
        "item_id": item.get("item_id"),
        "kc_ids": list(item.get("kc_ids") or []),
        "created_at": item.get("created_at"),
        "hint_used_total": item.get("hint_used_total"),
        "stem": str(item.get("stem") or "")[:120],
    }


def get_learning_snapshot(ctx: ToolContext, args: LearningSnapshotInput) -> ToolPayload:
    conn = _connection(ctx)
    kc_ids = list(args.kc_ids)
    if args.scope == "current" and not kc_ids:
        page_kc = str(ctx.page_context.get("kc_id") or "")
        if not KC_ID_PATTERN.fullmatch(page_kc):
            raise AppError("invalid_argument", "scope=current 时缺少当前知识点")
        kc_ids = [page_kc]

    progress = store.progress(conn, ctx.user_id)
    topics = list(progress.get("topics") or [])
    if kc_ids:
        wanted = set(kc_ids)
        topics = [item for item in topics if str(item.get("topic")) in wanted]
    topics_truncated = len(topics) > args.limit
    topics = topics[:args.limit]

    if kc_ids and len(kc_ids) == 1:
        wrong_items, _ = store.wrong_page(
            conn, user_id=ctx.user_id, kc=kc_ids[0], limit=args.limit, cursor=None
        )
    else:
        wrong_items, _ = store.wrong_page(
            conn, user_id=ctx.user_id, kc=None, limit=max(args.limit * 4, 10), cursor=None
        )
        if kc_ids:
            wanted = set(kc_ids)
            wrong_items = [
                item for item in wrong_items if wanted.intersection(set(item.get("kc_ids") or []))
            ]
    wrong_truncated = len(wrong_items) > args.limit
    wrong_items = wrong_items[:args.limit]

    model: "dict[str, Any]" = {
        "scope": args.scope,
        "total_attempts": int(progress.get("total_attempts") or 0),
        "profile_status": "unavailable_until_b4",
        "weak": progress.get("weak") or {"available": False, "note": "数据不足，暂不显示薄弱点"},
    }
    raw: "dict[str, Any]" = {
        "scope": args.scope,
        "kc_ids": kc_ids,
        "progress": progress,
        "wrong_questions": wrong_items,
    }
    include = set(args.include)
    if "mastery" in include:
        mastery = {"topics": topics, "truncated": topics_truncated}
        model["mastery"] = mastery
        raw["mastery"] = mastery
    if "wrong_questions" in include:
        question_view = [_wrong_view(item) for item in wrong_items]
        wrong = {"items": question_view, "truncated": wrong_truncated}
        model["wrong_questions"] = wrong
    if "journey" in include:
        journey = {"status": "empty", "journey": None, "reason": "journey_not_available_until_b7"}
        model["journey"] = journey
        raw["journey"] = journey
    if "recent_summary" in include:
        recent = {"status": "empty", "summary": None, "reason": "summary_not_available_until_b4"}
        model["recent_summary"] = recent
        raw["recent_summary"] = recent
    model = _bounded_snapshot_model(model, 1450)
    return ToolPayload(raw_result=raw, model_view=model)


def query_case_catalog(ctx: ToolContext, args: CaseCatalogInput) -> ToolPayload:
    _connection(ctx)
    warnings: "list[str]" = []
    if args.scope == "personal":
        items: "list[dict[str, Any]]" = []
        warnings.append("personal_cases_not_available")
    else:
        kc_id = _kc_id(args.query, ctx.page_context, args.kc_ids)
        query_text = "" if kc_id else _clean_catalog_query(args.query)
        result = cases.case_catalog(
            query=query_text, kc_id=kc_id, difficulty=args.difficulty or ""
        )
        items = list(result.get("items") or [])
        if args.kc_ids:
            wanted = set(args.kc_ids)
            items = [item for item in items if wanted.intersection(set(item.get("concept_ids") or []))]
    truncated = len(items) > args.limit
    items = items[:args.limit]
    status = "ok" if items else "empty"
    model_items = [
        {
            "case_id": item.get("case_id"),
            "title": item.get("title"),
            "display_label": item.get("display_label"),
            "hook_question": item.get("hook_question"),
            "summary": str(item.get("summary") or "")[:240],
            "difficulty": item.get("difficulty"),
            "estimated_minutes": item.get("estimated_minutes"),
            "concept_ids": list(item.get("concept_ids") or []),
        }
        for item in items
    ]
    model_view, model_truncated = fit_list_to_budget(
        {"status": status, "scope": args.scope, "warnings": warnings},
        "items",
        model_items,
        1450,
    )
    model_view["truncated"] = truncated or model_truncated
    return ToolPayload(
        raw_result={"status": status, "scope": args.scope, "items": items, "warnings": warnings, "truncated": truncated},
        model_view=model_view,
    )


def get_case(ctx: ToolContext, args: GetCaseInput) -> ToolPayload:
    conn = _connection(ctx)
    result = cases.get_case(conn, ctx.user_id, args.case_id)
    case = result.get("case") or {}
    steps = list(case.get("steps") or [])
    model = {
        "case_id": case.get("case_id"),
        "title": case.get("title"),
        "display_label": case.get("display_label"),
        "hook_question": case.get("hook_question"),
        "summary": str(case.get("summary") or "")[:300],
        "difficulty": case.get("difficulty"),
        "estimated_minutes": case.get("estimated_minutes"),
        "concept_ids": list(case.get("concept_ids") or [])[:8],
        "prerequisite_ids": list(case.get("prerequisite_ids") or [])[:8],
        "learning_goal": str(case.get("learning_goal") or "")[:300],
        "learning_objectives": [str(item)[:160] for item in list(case.get("learning_objectives") or [])[:5]],
        "real_world_context": str(case.get("real_world_context") or "")[:400],
        "assumptions": [str(item)[:160] for item in list(case.get("assumptions") or [])[:5]],
        "problem": str(case.get("problem") or "")[:300],
        "formula_ids": list(case.get("formula_ids") or []),
        "step_titles": [{"step_id": step.get("step_id"), "title": step.get("title")} for step in steps],
        "conclusion": str(case.get("conclusion") or "")[:300],
        "source_status": case.get("source_status"),
        "browse_state": {
            "current_step_id": (result.get("browse_state") or {}).get("current_step_id"),
            "visited_step_ids": list((result.get("browse_state") or {}).get("visited_step_ids") or [])[:20],
        },
        "checkpoint_count": len(result.get("checkpoint_results") or []),
    }
    return ToolPayload(raw_result=result, model_view=_bounded_case_model(model, 2900))


def query_visualization_catalog(ctx: ToolContext, args: VisualizationCatalogInput) -> ToolPayload:
    conn = _connection(ctx)
    distribution = args.distribution or _distribution_id(args.query)
    kc_id = args.kc_id or _kc_id(args.query, ctx.page_context, [])
    query_text = "" if distribution or kc_id else _clean_catalog_query(args.query)
    result = visualization.query_visualization_catalog(
        conn,
        ctx.user_id,
        scope=args.scope,
        query=query_text,
        kind=args.kind,
        distribution=distribution,
        kc_id=kc_id,
        selected_asset_id=args.asset_id or str(ctx.page_context.get("selected_asset_id") or "") or None,
        limit=args.limit,
    )
    items = list(result.get("items") or [])
    model_items = [
        {
            "asset_id": item.get("asset_id"),
            "source": item.get("source"),
            "title": item.get("title"),
            "summary": str(item.get("summary") or "")[:200],
            "kind": item.get("kind"),
            "distribution_ids": list(item.get("distribution_ids") or []),
            "kc_ids": list(item.get("kc_ids") or []),
            "tags": list(item.get("tags") or []),
            "match_reason": item.get("match_reason"),
        }
        for item in items
    ]
    model_view, truncated = fit_list_to_budget(
        {"status": result.get("status"), "personal_status": result.get("personal_status")},
        "items",
        model_items,
        1450,
    )
    model_view["truncated"] = truncated
    return ToolPayload(raw_result=dict(result), model_view=model_view)


def _bounded_snapshot_model(model: "dict[str, Any]", max_chars: int) -> "dict[str, Any]":
    if canonical_char_count(model) <= max_chars:
        return model
    result = json.loads(json.dumps(model, ensure_ascii=False))
    if isinstance(result.get("mastery"), dict):
        result["mastery"]["topics"] = list(result["mastery"].get("topics") or [])[:2]
    if isinstance(result.get("wrong_questions"), dict):
        result["wrong_questions"]["items"] = list(result["wrong_questions"].get("items") or [])[:2]
    if canonical_char_count(result) > max_chars and isinstance(result.get("mastery"), dict):
        result["mastery"]["topics"] = list(result["mastery"].get("topics") or [])[:1]
        result["mastery"]["truncated"] = True
    if canonical_char_count(result) > max_chars and isinstance(result.get("wrong_questions"), dict):
        result["wrong_questions"]["items"] = list(result["wrong_questions"].get("items") or [])[:1]
        result["wrong_questions"]["truncated"] = True
    return result


def _bounded_case_model(model: "dict[str, Any]", max_chars: int) -> "dict[str, Any]":
    if canonical_char_count(model) <= max_chars:
        return model
    result = json.loads(json.dumps(model, ensure_ascii=False))
    result["learning_objectives"] = list(result.get("learning_objectives") or [])[:3]
    result["assumptions"] = list(result.get("assumptions") or [])[:2]
    if canonical_char_count(result) > max_chars:
        result["real_world_context"] = str(result.get("real_world_context") or "")[:240]
        result["conclusion"] = str(result.get("conclusion") or "")[:180]
        result["step_titles"] = list(result.get("step_titles") or [])[:5]
    return result


LEARNING_TOOL_SPECS = (
    ToolSpec("get_learning_snapshot", LearningSnapshotInput, get_learning_snapshot, timeout_seconds=3.0, max_model_context_chars=1500, requires_connection=True),
    ToolSpec("query_case_catalog", CaseCatalogInput, query_case_catalog, timeout_seconds=3.0, max_model_context_chars=1500, requires_connection=True),
    ToolSpec("get_case", GetCaseInput, get_case, timeout_seconds=3.0, max_model_context_chars=3000, requires_connection=True),
    ToolSpec("query_visualization_catalog", VisualizationCatalogInput, query_visualization_catalog, timeout_seconds=3.0, max_model_context_chars=1500, requires_connection=True),
)

__all__ = [
    "CaseCatalogInput",
    "GetCaseInput",
    "LEARNING_TOOL_SPECS",
    "LearningSnapshotInput",
    "VisualizationCatalogInput",
]