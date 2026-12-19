"""学情、教师案例和可视化目录只读工具。"""
from __future__ import annotations

import json
import re
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.core.errors import AppError
from app.learning import cases, catalog, store, visualization
from app.rag import concept_map
from app.tools.agent import ToolContext, ToolPayload, ToolSpec, canonical_char_count, fit_list_to_budget

KC_ID_PATTERN = re.compile(r"^kc_[a-z0-9_]+$")
CASE_ID_PATTERN = re.compile(r"^case_[a-z0-9_]+$")
DISTRIBUTION_IDS = tuple(str(item["id"]) for item in visualization.DISTRIBUTIONS)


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
    distribution: str = Field(
        default="",
        max_length=64,
        description="分布规范 id；为空表示不按分布过滤。例如 t 分布使用 student_t，不使用 t。",
        json_schema_extra={"enum": ["", *DISTRIBUTION_IDS]},
    )
    kc_id: "str | None" = Field(default=None, max_length=64)
    asset_id: "str | None" = Field(default=None, max_length=128)
    limit: int = Field(default=5, ge=1, le=5)

    @field_validator("distribution")
    @classmethod
    def _canonicalize_distribution(cls, value: str) -> str:
        canonical = visualization.canonical_distribution_id(value)
        if canonical and canonical not in DISTRIBUTION_IDS:
            raise ValueError("distribution 不在规范分布白名单内")
        return canonical

    @field_validator("kc_id")
    @classmethod
    def _validate_kc_id(cls, value: "str | None") -> "str | None":
        if value is not None and not KC_ID_PATTERN.fullmatch(value):
            raise ValueError("kc_id 格式不正确")
        return value


class _Output(BaseModel):
    model_config = ConfigDict(extra="forbid")


class WeakSummaryOutput(_Output):
    available: bool
    note: str = Field(max_length=120)


class MasteryTopicOutput(_Output):
    topic: str = Field(max_length=64)
    attempts: int | None = None
    correct: int | None = None
    accuracy: float = Field(ge=0.0, le=1.0)
    updated_at: float | None = None


class MasteryOutput(_Output):
    topics: "list[MasteryTopicOutput]"
    truncated: bool


class WrongQuestionOutput(_Output):
    item_id: str = Field(max_length=96)
    kc_ids: "list[str]" = Field(max_length=20)
    created_at: float | None
    hint_used_total: int | None
    stem: str = Field(max_length=120)
    wrong_count: int | None = None


class WrongQuestionsOutput(_Output):
    items: "list[WrongQuestionOutput]"
    truncated: bool


class EmptyJourneyOutput(_Output):
    status: Literal["empty"]
    journey: None
    reason: Literal["journey_not_available_until_b7"]


class EmptySummaryOutput(_Output):
    status: Literal["empty"]
    summary: None
    reason: Literal["summary_not_available_until_b4"]


class LearningSnapshotOutput(_Output):
    scope: Literal["all", "current"]
    total_attempts: int = Field(ge=0)
    profile_status: Literal["unavailable_until_b4"]
    weak: WeakSummaryOutput
    mastery: MasteryOutput | None = None
    wrong_questions: WrongQuestionsOutput | None = None
    journey: EmptyJourneyOutput | None = None
    recent_summary: EmptySummaryOutput | None = None


class CaseCatalogItemOutput(_Output):
    case_id: str = Field(max_length=64)
    title: str = Field(max_length=500)
    display_label: str = Field(max_length=500)
    hook_question: str = Field(max_length=500)
    summary: str = Field(max_length=240)
    difficulty: Literal["intro", "intermediate", "advanced"]
    estimated_minutes: int = Field(ge=0)
    concept_ids: "list[str]" = Field(max_length=50)


class CaseCatalogOutput(_Output):
    status: Literal["ok", "empty"]
    scope: Literal["teacher", "auto", "personal"]
    warnings: "list[str]"
    items: "list[CaseCatalogItemOutput]" = Field(max_length=5)
    truncated: bool


class CaseStepTitleOutput(_Output):
    step_id: str = Field(max_length=64)
    title: str = Field(max_length=200)


class CaseBrowseStateOutput(_Output):
    current_step_id: "str | None"
    visited_step_ids: "list[str]" = Field(max_length=20)


class GetCaseOutput(_Output):
    case_id: str = Field(max_length=64)
    title: str = Field(max_length=500)
    display_label: str = Field(max_length=500)
    hook_question: str = Field(max_length=500)
    summary: str = Field(max_length=300)
    difficulty: Literal["intro", "intermediate", "advanced"]
    estimated_minutes: int = Field(ge=0)
    concept_ids: "list[str]" = Field(max_length=8)
    prerequisite_ids: "list[str]" = Field(max_length=8)
    learning_goal: str = Field(max_length=300)
    learning_objectives: "list[str]" = Field(max_length=5)
    real_world_context: str = Field(max_length=400)
    assumptions: "list[str]" = Field(max_length=5)
    problem: str = Field(max_length=300)
    formula_ids: "list[str]"
    step_titles: "list[CaseStepTitleOutput]"
    conclusion: str = Field(max_length=300)
    source_status: str = Field(max_length=100)
    browse_state: CaseBrowseStateOutput
    checkpoint_count: int = Field(ge=0)


class VisualizationCatalogItemOutput(_Output):
    asset_id: str = Field(max_length=128)
    source: Literal["builtin", "personal"]
    title: str = Field(max_length=500)
    summary: str = Field(max_length=200)
    kind: str = Field(max_length=100)
    distribution_ids: "list[str]"
    kc_ids: "list[str]"
    tags: "list[str]"
    match_reason: str = Field(max_length=200)


class VisualizationCatalogOutput(_Output):
    status: Literal["ok", "empty", "personal_assets_disabled"]
    personal_status: Literal["not_requested", "ok", "personal_assets_disabled"]
    items: "list[VisualizationCatalogItemOutput]" = Field(max_length=5)
    truncated: bool
    available_standard_kcs: "list[str] | None" = None


_CATALOG_FILLERS = (
    "有哪些可视化资源", "有哪些可视化", "可视化资源", "有什么可视化", "我想看", "帮我找", "帮我查",
    "有哪些案例", "有什么案例", "现实案例", "相关案例", "案例详情", "查看详情", "看看详情",
    "具体内容", "详细内容", "查看一下", "打开案例", "查看案例", "看看案例", "查询一下", "找一下",
    "看一下", "查一下", "查询", "详细", "打开", "查看", "看看", "详情", "案例", "可视化",
    "资源", "图表", "图片", "图",
)

#: 仅用于目录查询的通用词：剔除后若没有剩余内容，说明用户没有给出可匹配的主题词。
_CATALOG_GENERIC_WORDS = (
    "有哪些", "有什么", "有哪些资源", "资源", "案例", "可视化", "图表", "图片", "图片资源",
    "给我", "看看", "查看", "打开", "详情", "一下", "关于", "相关", "的", "吗", "呢", "吧",
)


def _compact(value: str) -> str:
    return re.sub(r"[\s，。！？、,.!?：:；;]+", "", str(value or "").lower())


def _catalog_kc_aliases() -> "dict[str, tuple[str, ...]]":
    """知识点 id → 可用于目录检索的别名（节点名 + concept_map 中长度 ≥3 的稳定别名）。"""
    aliases: "dict[str, list[str]]" = {}
    for node in catalog.knowledge_tree().get("nodes") or []:
        kc_id = str(node.get("kc_id") or "")
        if not kc_id:
            continue
        values = aliases.setdefault(kc_id, [])
        name = _compact(str(node.get("name") or ""))
        if len(name) >= 2 and name not in values:
            values.append(name)
        for alias in concept_map.CONCEPT_ALIASES.get(kc_id, ()):
            compact = _compact(alias)
            # 别名比节点名短很多时容易误伤（如「总体」「预测」），只收 3 字以上稳定别名。
            if len(compact) >= 3 and compact not in values:
                values.append(compact)
    return {key: tuple(value) for key, value in aliases.items()}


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
    if not text:
        return ""
    matches: "list[tuple[int, str]]" = []
    for kc_id, aliases in _catalog_kc_aliases().items():
        for alias in aliases:
            if alias and alias in text:
                matches.append((len(alias), kc_id))
    if not matches:
        return ""
    matches.sort(key=lambda item: (-item[0], item[1]))
    best_length = matches[0][0]
    best_ids = {kc_id for length, kc_id in matches if length == best_length}
    # 同长度命中多个知识点说明歧义，不擅自绑定。
    return matches[0][1] if len(best_ids) == 1 else ""


def _clean_catalog_query(message: str) -> str:
    cleaned = str(message or "")
    for filler in _CATALOG_FILLERS:
        cleaned = cleaned.replace(filler, " ")
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" ，。！？、,.!?")
    # 只剩通用词（如「有哪些案例」）时视为无关键词，返回目录全集而不是硬匹配失败；
    # 同时把「的 / 有哪些 / 相关」等通用词从匹配词里去掉，避免整句子串匹配落空。
    remainder = cleaned
    for word in _CATALOG_GENERIC_WORDS:
        remainder = remainder.replace(word, "")
    remainder = re.sub(r"\s+", " ", remainder).strip(" ，。！？、,.!?")
    if not re.sub(r"\s+", "", remainder):
        return ""
    return remainder[:200]


def _connection(ctx: ToolContext):
    if ctx.connection is None:
        raise AppError("invalid_argument", "工具缺少数据库连接")
    return ctx.connection


def _wrong_view(item: "dict[str, Any]", *, wrong_count: "int | None" = None) -> "dict[str, Any]":
    view: "dict[str, Any]" = {
        "item_id": item.get("item_id"),
        "kc_ids": list(item.get("kc_ids") or []),
        "created_at": item.get("created_at"),
        "hint_used_total": item.get("hint_used_total"),
        "stem": str(item.get("stem") or "")[:120],
    }
    if wrong_count is not None:
        view["wrong_count"] = max(1, int(wrong_count))
    return view


#: 错题去重时每次翻页条数与最多翻页数（防止单用户历史极长时无界读取）。
_SNAPSHOT_PAGE_SIZE = 20
_SNAPSHOT_MAX_PAGES = 8


def _unique_wrong_items(
    conn,
    *,
    user_id: str,
    kc_ids: "list[str]",
    limit: int,
) -> "tuple[list[dict[str, Any]], bool]":
    """按 `item_id` 去重错题，按最近作答倒序取前 ``limit`` 个不同题目。

    `store.wrong_page` 是「每次错误作答一行」，同一道题多次做错会重复出现；
    快照只应展示不同题目，真正的截断只取决于还有没有更多不同题目未展示。
    """
    single_kc = kc_ids[0] if len(kc_ids) == 1 else None
    wanted = set(kc_ids) if len(kc_ids) > 1 else set()
    page_size = max(limit * 4, _SNAPSHOT_PAGE_SIZE)
    seen: "dict[str, dict[str, Any]]" = {}
    cursor: "str | None" = None
    for _ in range(_SNAPSHOT_MAX_PAGES):
        rows, cursor = store.wrong_page(
            conn, user_id=user_id, kc=single_kc, limit=page_size, cursor=cursor
        )
        if not rows:
            break
        for item in rows:
            if wanted and not wanted.intersection(item.get("kc_ids") or []):
                continue
            item_id = str(item.get("item_id") or "")
            if not item_id or item_id in seen:
                continue
            seen[item_id] = item
            if len(seen) > limit:
                return list(seen.values())[:limit], True
        if cursor is None:
            break
    items = list(seen.values())
    return items[:limit], len(items) > limit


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

    wrong_items, wrong_truncated = _unique_wrong_items(
        conn, user_id=ctx.user_id, kc_ids=kc_ids, limit=args.limit
    )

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
        question_view = [
            _wrong_view(
                item,
                wrong_count=store.count_wrong_attempts(conn, ctx.user_id, str(item.get("item_id") or "")),
            )
            for item in wrong_items
        ]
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
    explicit_distribution = bool(args.distribution)
    distribution = args.distribution or _distribution_id(args.query)
    if args.kc_id:
        kc_id = args.kc_id
    elif explicit_distribution or distribution:
        # 查询里已经出现具体分布（如 t 分布）时，不再同时叠加整句推断出的
        # 另一个知识点过滤，否则“贝叶斯公式 + t 分布的图”会被两个硬条件交集成空。
        kc_id = ""
    else:
        kc_id = _kc_id(args.query, ctx.page_context, [])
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
    base_model = {
        "status": result.get("status"),
        "personal_status": result.get("personal_status"),
    }
    if not items and args.scope in {"auto", "standard"}:
        base_model["available_standard_kcs"] = sorted({
            str(kc)
            for asset in visualization.STANDARD_ASSETS
            for kc in asset.get("kc_ids") or []
            if kc
        })[:30]
    model_view, truncated = fit_list_to_budget(
        base_model,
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
    mastery = result.get("mastery") if isinstance(result.get("mastery"), dict) else None
    wrong = result.get("wrong_questions") if isinstance(result.get("wrong_questions"), dict) else None

    def trim(container: "dict[str, Any] | None", field: str, keep: int) -> None:
        if not isinstance(container, dict):
            return
        items = list(container.get(field) or [])
        if len(items) > keep:
            container[field] = items[:keep]
            container["truncated"] = True

    trim(mastery, "topics", 2)
    trim(wrong, "items", 2)
    if canonical_char_count(result) > max_chars:
        trim(mastery, "topics", 1)
    if canonical_char_count(result) > max_chars:
        trim(wrong, "items", 1)
    # 极端长题干：保留条目但压缩文本，避免直接触发 observation_budget_exceeded。
    if canonical_char_count(result) > max_chars and isinstance(wrong, dict):
        for item in wrong.get("items") or []:
            if isinstance(item, dict) and isinstance(item.get("stem"), str):
                item["stem"] = item["stem"][:60]
        wrong["truncated"] = True
    if canonical_char_count(result) > max_chars and isinstance(mastery, dict):
        for value in (mastery.get("topics") or []):
            if isinstance(value, dict):
                for key in ("attempts", "correct", "updated_at"):
                    value.pop(key, None)
        mastery["truncated"] = True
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
    ToolSpec(
        "get_learning_snapshot",
        LearningSnapshotInput,
        get_learning_snapshot,
        timeout_seconds=3.0,
        max_model_context_chars=1500,
        requires_connection=True,
        description="读取当前用户的掌握度、错题和学情摘要",
        use_when="询问薄弱点、进度、错题或学习计划",
        avoid="不要在课程事实问题上代替教材证据",
        scope="read_only",
        evidence_policy="none",
        output_kind="LearningSnapshot",
        output_model=LearningSnapshotOutput,
    ),
    ToolSpec(
        "query_case_catalog",
        CaseCatalogInput,
        query_case_catalog,
        timeout_seconds=3.0,
        max_model_context_chars=1500,
        requires_connection=True,
        description="查询教师案例摘要",
        use_when="用户需要案例列表或案例主题",
        avoid="目录没有返回 case_id 时不得编造",
        scope="read_only",
        evidence_policy="none",
        output_kind="CaseCatalogResult",
        output_model=CaseCatalogOutput,
    ),
    ToolSpec(
        "get_case",
        GetCaseInput,
        get_case,
        timeout_seconds=3.0,
        max_model_context_chars=3000,
        requires_connection=True,
        description="读取一个已知 case_id 的案例摘要和步骤",
        use_when="目录唯一命中且用户要求打开详情",
        avoid="不得使用未由目录返回的 case_id",
        scope="read_only",
        evidence_policy="none",
        output_kind="CaseSpec",
        output_model=GetCaseOutput,
    ),
    ToolSpec(
        "query_visualization_catalog",
        VisualizationCatalogInput,
        query_visualization_catalog,
        timeout_seconds=3.0,
        max_model_context_chars=1500,
        requires_connection=True,
        description="查询标准或个人可视化资源",
        use_when="用户需要分布图、交互可视化或个人资产；根据错题推荐时使用薄弱知识点",
        avoid="参数以 input_schema 为准：distribution 必须用规范 id（如 student_t，不能写 t）；不要同时传冲突的 distribution 与 kc_id；empty 时结合 available_standard_kcs 重查",
        scope="read_only",
        evidence_policy="none",
        output_kind="VisualizationCatalogResult",
        output_model=VisualizationCatalogOutput,
    ),
)

__all__ = [
    "CaseCatalogInput",
    "CaseCatalogOutput",
    "GetCaseInput",
    "GetCaseOutput",
    "LEARNING_TOOL_SPECS",
    "LearningSnapshotInput",
    "LearningSnapshotOutput",
    "VisualizationCatalogInput",
    "VisualizationCatalogOutput",
]