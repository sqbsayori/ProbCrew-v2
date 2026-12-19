"""课程只读工具：证据检索、课程总览和课程上下文。"""
from __future__ import annotations

import json
import re
import sqlite3
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.core.config import load_settings
from app.core.errors import AppError
from app.domain import dag as dag_tools
from app.learning import catalog
from app.rag import concept_map, repository, schema
from app.rag import search as rag_search
from app.tools.agent import ToolContext, ToolPayload, ToolSpec, canonical_char_count, fit_list_to_budget

KC_ID_PATTERN = re.compile(r"^kc_[a-z0-9_]+$")


class _Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SearchEvidenceInput(_Input):
    query: str = Field(min_length=1, max_length=2000)
    k: int = Field(default=3, ge=1, le=5)
    kc_ids: "list[str]" = Field(default_factory=list, max_length=10)

    @field_validator("kc_ids")
    @classmethod
    def _validate_kc_ids(cls, values: "list[str]") -> "list[str]":
        if any(not KC_ID_PATTERN.fullmatch(value) for value in values):
            raise ValueError("kc_ids 必须是 kc_ 开头的知识点 ID")
        if len(set(values)) != len(values):
            raise ValueError("kc_ids 不能重复")
        return values


class CourseMapInput(_Input):
    scope: Literal["all", "current"] = "all"
    current_kc_id: "str | None" = Field(default=None, max_length=64)

    @field_validator("current_kc_id")
    @classmethod
    def _validate_current_kc(cls, value: "str | None") -> "str | None":
        if value is not None and not KC_ID_PATTERN.fullmatch(value):
            raise ValueError("current_kc_id 格式不正确")
        return value

    @model_validator(mode="after")
    def _check_current(self) -> "CourseMapInput":
        if self.scope == "current" and not self.current_kc_id:
            raise ValueError("scope=current 时必须提供 current_kc_id")
        return self


class CourseContextInput(_Input):
    kc_id: str = Field(min_length=1, max_length=64)
    include: "list[Literal['node', 'prerequisites', 'formulas', 'evidence_entry']]" = Field(
        default_factory=lambda: ["node", "prerequisites", "formulas"],
        max_length=4,
    )
    max_items: int = Field(default=5, ge=1, le=5)

    @field_validator("kc_id")
    @classmethod
    def _validate_kc_id(cls, value: str) -> str:
        if not KC_ID_PATTERN.fullmatch(value):
            raise ValueError("kc_id 格式不正确")
        return value

    @field_validator("include")
    @classmethod
    def _validate_include(cls, values: "list[str]") -> "list[str]":
        if not values:
            raise ValueError("include 不能为空")
        if len(set(values)) != len(values):
            raise ValueError("include 不能重复")
        return values


class _Output(BaseModel):
    model_config = ConfigDict(extra="forbid")


class EvidenceHitOutput(_Output):
    cite_id: str = Field(max_length=128)
    title: str = Field(max_length=80)
    chapter: str = Field(max_length=40)
    section: str = Field(max_length=60)
    page_start: int | None
    page_end: int | None
    heading_path: "list[str]" = Field(max_length=3)
    quote: str = Field(max_length=200)
    open_url: str = Field(max_length=240)


class SearchEvidenceOutput(_Output):
    status: Literal["ok", "empty"]
    filtered: bool
    warnings: "list[str]"
    hits: "list[EvidenceHitOutput]" = Field(max_length=5)
    truncated: bool
    query_fallback: "str | None" = None


class CourseNodeOutput(_Output):
    kc_id: str = Field(max_length=64)
    name: str = Field(max_length=200)
    chapter: int
    depends_on: "list[str]" = Field(max_length=50)


class ChapterSummaryOutput(_Output):
    chapter: int
    node_count: int = Field(ge=0)


class CourseMapOutput(_Output):
    content_rev: str = Field(max_length=64)
    scope: Literal["all", "current"]
    total_nodes: int = Field(ge=0)
    total_chapters: int = Field(ge=0)
    chapters: "list[ChapterSummaryOutput]"
    current_node: "CourseNodeOutput | None"


class PrerequisiteNodeOutput(CourseNodeOutput):
    distance: int = Field(ge=1)


class CoursePrerequisitesOutput(_Output):
    direct: "list[PrerequisiteNodeOutput]"
    transitive: "list[PrerequisiteNodeOutput]"
    dependents: "list[CourseNodeOutput]"
    truncated: bool


class FormulaOutput(_Output):
    fm_id: str = Field(max_length=64)
    name: str = Field(max_length=80)
    latex: str = Field(max_length=300)
    conditions: str = Field(max_length=240)
    counterexample: str = Field(max_length=200)


class EvidenceEntryOutput(_Output):
    query: str = Field(max_length=240)
    kc_ids: "list[str]" = Field(max_length=1)


class CourseContextOutput(_Output):
    content_rev: str = Field(max_length=64)
    node: CourseNodeOutput
    truncated: bool
    prerequisites: "CoursePrerequisitesOutput | None" = None
    formulas: "list[FormulaOutput] | None" = None
    evidence_entry: "EvidenceEntryOutput | None" = None


def _nodes() -> "list[dict[str, Any]]":
    return list(catalog.knowledge_tree().get("nodes") or [])


def _node_view(node: "dict[str, Any]") -> "dict[str, Any]":
    return {
        "kc_id": node.get("kc_id"),
        "name": node.get("name"),
        "chapter": node.get("chapter"),
        "depends_on": list(node.get("depends_on") or []),
    }


def _formula_view(item: "dict[str, Any]") -> "dict[str, Any]":
    return {
        "fm_id": item.get("fm_id"),
        "name": str(item.get("name") or "")[:80],
        "latex": str(item.get("latex") or "")[:300],
        "conditions": str(item.get("conditions") or "")[:240],
        "counterexample": str(item.get("counterexample") or "")[:200],
    }


def _raw_hit(hit: "dict[str, Any]") -> "dict[str, Any]":
    fields = (
        "cite_id", "title", "chapter", "section", "source_kind", "page_start", "page_end",
        "pdf_page_start", "pdf_page_end", "heading_path", "open_url", "score", "snippet", "excerpt",
    )
    return {name: hit.get(name) for name in fields}


def _model_hit(hit: "dict[str, Any]") -> "dict[str, Any]":
    quote = str(hit.get("snippet") or hit.get("excerpt") or "").strip()
    return {
        "cite_id": str(hit.get("cite_id") or "")[:128],
        "title": str(hit.get("title") or "")[:80],
        "chapter": str(hit.get("chapter") or "")[:40],
        "section": str(hit.get("section") or "")[:60],
        "page_start": hit.get("page_start"),
        "page_end": hit.get("page_end"),
        "heading_path": [str(value)[:60] for value in list(hit.get("heading_path") or [])[:3]],
        "quote": quote[:200],
        "open_url": str(hit.get("open_url") or "")[:240],
    }


def _concept_manifest() -> "dict[str, Any] | None":
    settings = load_settings()
    try:
        conn = repository.initialize(settings)
        try:
            revision = schema.meta(conn).get("index_revision", "0")
        finally:
            conn.close()
        return concept_map.load_concept_map(settings, revision)
    except (sqlite3.Error, OSError) as exc:
        raise AppError("dependency_unavailable", "课程证据映射暂不可用") from exc


def _known_kc_ids(kc_ids: "list[str]") -> None:
    if not kc_ids:
        return
    known = {str(node.get("kc_id")) for node in _nodes()}
    missing = [kc_id for kc_id in kc_ids if kc_id not in known]
    if missing:
        raise AppError("not_found", "知识点不存在", {"field": "kc_ids"})


#: 对话噪声词：原句检索零命中时，去掉这些词后再试一次，只保留可能的课程术语。
_EVIDENCE_FILLERS = (
    "帮我看看", "帮我理一下", "帮我看下", "帮我分析一下", "帮我分析", "帮我找", "帮我", "请帮我", "请问",
    "我想知道", "我想看", "我想问", "我想", "我要",
    "老师上课说", "上课说", "老师说", "老师",
    "问题在哪", "问题出在哪", "在哪儿", "在哪", "怎么办", "怎么样", "为什么",
    "怎么理解", "怎么学", "如何理解", "如何",
    "是什么意思", "什么意思", "是什么", "什么是", "解决什么问题", "解决什么",
    "分不清", "搞混", "不太懂", "不懂", "不理解", "老是", "总是", "最近", "平时", "每次", "一直", "经常",
    "再找点能练的", "找点能练的", "能练的", "再找", "找点", "准备", "复习时", "学情", "证据", "错题", "进度",
    "掌握得咋样", "掌握", "薄弱点", "薄弱", "再测我一下", "测我一下", "弄张图给我", "弄张图", "给个图", "给张图",
    "那个", "这个", "这些", "那些", "一下", "一下子", "看看", "看一下", "理一下", "做题时", "做题", "题目里", "题目",
    "漏掉", "我", "你", "他", "她", "它",
)
_EVIDENCE_GENERIC_WORDS = (
    "概率论", "概率", "数理统计", "统计", "公式", "定理", "定义", "概念", "测验", "测试", "练习", "题目",
    "例题", "案例", "可视化", "图", "计划", "复习", "学情", "证据", "错题", "进度", "掌握", "薄弱", "准备", "资源",
)


def _fallback_evidence_query(query: str) -> str:
    """整句检索零命中时的保守降级查询：去掉对话噪声，只留下可能的课程术语。"""
    text = str(query or "")
    for phrase in _EVIDENCE_FILLERS:
        text = text.replace(phrase, " ")
    text = re.sub(r"[\s，。！？、,.!?：:；;~…\-]+", " ", text).strip()
    remainder = text
    for word in _EVIDENCE_GENERIC_WORDS:
        remainder = remainder.replace(word, "")
    if len(re.sub(r"\s+", "", remainder)) < 2:
        return ""
    return re.sub(r"\s+", " ", text).strip()[:200]


def _fallback_hits_match_headings(
    hits: "list[dict[str, Any]]", query: str
) -> "list[dict[str, Any]]":
    """降级查询只接受标题路径里真的出现该术语的命中，避免把无关段落当证据。"""
    terms = [term.lower() for term in query.split() if len(term) >= 2]
    if not terms:
        return []
    accepted = []
    for hit in hits:
        heading = "".join(str(value) for value in (hit.get("heading_path") or [])).replace(" ", "").lower()
        if any(term in heading for term in terms):
            accepted.append(hit)
    return accepted


def search_course_evidence(_: ToolContext, args: SearchEvidenceInput) -> ToolPayload:
    _known_kc_ids(args.kc_ids)
    # 有知识点过滤时先扩大候选，避免先截断再过滤导致证据过少。
    try:
        result = rag_search.search(
            args.query.strip(), limit=20 if args.kc_ids else args.k, mode="adaptive"
        )
    except (sqlite3.Error, OSError) as exc:
        raise AppError("dependency_unavailable", "课程证据索引暂不可用") from exc
    if result.get("status") == "unavailable":
        raise AppError("dependency_unavailable", "课程证据索引暂不可用")
    hits = list(result.get("hits") or [])
    warnings: "list[str]" = []
    fallback_query = ""
    if not hits:
        candidate = _fallback_evidence_query(args.query)
        if candidate and candidate != args.query.strip():
            try:
                fallback = rag_search.search(
                    candidate, limit=20 if args.kc_ids else args.k, mode="adaptive"
                )
            except (sqlite3.Error, OSError) as exc:
                raise AppError("dependency_unavailable", "课程证据索引暂不可用") from exc
            if fallback.get("status") == "unavailable":
                raise AppError("dependency_unavailable", "课程证据索引暂不可用")
            fallback_hits = _fallback_hits_match_headings(list(fallback.get("hits") or []), candidate)
            if fallback_hits:
                hits = fallback_hits
                fallback_query = candidate
                warnings.append("query_fallback_applied")
    filtered = False
    if args.kc_ids:
        manifest = _concept_manifest()
        if manifest is None:
            warnings.append("concept_map_unavailable")
        else:
            mapped = {
                kc_id: list(((manifest.get("concepts") or {}).get(kc_id) or {}).get("cite_ids") or [])
                for kc_id in args.kc_ids
            }
            allowed = {cite_id for values in mapped.values() for cite_id in values}
            if allowed:
                hits = [hit for hit in hits if str(hit.get("cite_id")) in allowed]
            else:
                hits = []
            filtered = True
            if any(not values for values in mapped.values()):
                warnings.append("unmapped_kc_ids")
    hits = hits[:args.k]
    raw_hits = [_raw_hit(hit) for hit in hits]
    model_hits = [_model_hit(hit) for hit in hits]
    status = "ok" if model_hits else "empty"
    base_model: "dict[str, Any]" = {"status": status, "filtered": filtered, "warnings": warnings}
    base_raw: "dict[str, Any]" = {
        "status": status, "filtered": filtered, "warnings": warnings, "hits": raw_hits, "truncated": False,
    }
    if fallback_query:
        base_model["query_fallback"] = fallback_query
        base_raw["query_fallback"] = fallback_query
    model_view, truncated = fit_list_to_budget(base_model, "hits", model_hits, 1450)
    model_view["truncated"] = truncated
    base_raw["truncated"] = truncated
    return ToolPayload(
        raw_result=base_raw,
        model_view=model_view,
        evidence_refs=tuple(str(hit.get("cite_id")) for hit in model_view.get("hits", []) if hit.get("cite_id")),
    )


def get_course_map(_: ToolContext, args: CourseMapInput) -> ToolPayload:
    nodes = _nodes()
    chapters = dag_tools.chapter_summary(nodes)
    current = None
    if args.current_kc_id:
        node = next((item for item in nodes if item.get("kc_id") == args.current_kc_id), None)
        if node is None:
            raise AppError("not_found", "知识点不存在", {"field": "current_kc_id"})
        current = _node_view(node)
    revision = catalog.content_rev()
    raw = {
        "content_rev": revision,
        "scope": args.scope,
        "total_nodes": len(nodes),
        "total_chapters": len(chapters),
        "chapters": chapters,
        "current_node": current,
    }
    model = {
        "content_rev": revision,
        "scope": args.scope,
        "total_nodes": len(nodes),
        "total_chapters": len(chapters),
        "chapters": chapters,
        "current_node": current,
    }
    return ToolPayload(raw_result=raw, model_view=model)


def get_course_context(_: ToolContext, args: CourseContextInput) -> ToolPayload:
    nodes = _nodes()
    by_id = dag_tools.index_nodes(nodes)
    node = by_id.get(args.kc_id)
    if node is None:
        raise AppError("not_found", "知识点不存在", {"field": "kc_id"})
    include = set(args.include)
    requested = args.max_items
    direct_nodes = dag_tools.direct_prerequisites(nodes, args.kc_id)
    transitive_nodes = dag_tools.transitive_prerequisites(nodes, args.kc_id)
    dependents = dag_tools.direct_dependents(nodes, args.kc_id)
    formulas = catalog.formulas_for_kc(args.kc_id, limit=requested) if "formulas" in include else []
    truncated = (
        len(direct_nodes) > requested
        or len(transitive_nodes) > requested
        or len(dependents) > requested
    )
    node_view = _node_view(node)
    revision = catalog.content_rev()
    raw: "dict[str, Any]" = {"content_rev": revision, "node": node_view}
    model: "dict[str, Any]" = {"content_rev": revision, "node": node_view, "truncated": truncated}
    if "prerequisites" in include:
        prerequisites = {
            "direct": [{**_node_view(item), "distance": 1} for item in direct_nodes[:requested]],
            "transitive": [
                {**_node_view(item), "distance": item.get("distance")}
                for item in transitive_nodes[:requested]
            ],
            "dependents": [_node_view(item) for item in dependents[:requested]],
            "truncated": truncated,
        }
        raw["prerequisites"] = prerequisites
        model["prerequisites"] = prerequisites
    if "formulas" in include:
        formulas_model = [_formula_view(item) for item in formulas]
        raw["formulas"] = formulas_model
        model["formulas"] = formulas_model
    if "evidence_entry" in include:
        entry = {
            "query": " ".join(dict.fromkeys(
                [str(node.get("name") or "")]
                + [str(item.get("name") or "") for item in formulas if item.get("name") != node.get("name")]
            ))[:240],
            "kc_ids": [args.kc_id],
        }
        raw["evidence_entry"] = entry
        model["evidence_entry"] = entry
    model = _bounded_context_model(model, 1450)
    return ToolPayload(raw_result=raw, model_view=model)


def _bounded_context_model(model: "dict[str, Any]", max_chars: int) -> "dict[str, Any]":
    if canonical_char_count(model) <= max_chars:
        return model
    result = json.loads(json.dumps(model, ensure_ascii=False))
    result["truncated"] = True
    prerequisites = result.get("prerequisites")
    if isinstance(prerequisites, dict):
        for key in ("direct", "transitive", "dependents"):
            prerequisites[key] = list(prerequisites.get(key) or [])[:2]
    if canonical_char_count(result) > max_chars and isinstance(result.get("formulas"), list):
        result["formulas"] = result["formulas"][:1]
    if canonical_char_count(result) > max_chars and isinstance(prerequisites, dict):
        prerequisites["transitive"] = []
        prerequisites["dependents"] = []
    return result


COURSE_TOOL_SPECS = (
    ToolSpec(
        "search_course_evidence",
        SearchEvidenceInput,
        search_course_evidence,
        timeout_seconds=8.0,
        max_model_context_chars=1500,
        description="检索教材原文与可核对证据",
        use_when="需要解释概念、公式、定理或回答课程事实",
        avoid="不要用于查询个人资产目录",
        scope="read_only",
        evidence_policy="optional",
        output_kind="EvidencePack",
        output_model=SearchEvidenceOutput,
    ),
    ToolSpec(
        "get_course_map",
        CourseMapInput,
        get_course_map,
        timeout_seconds=3.0,
        max_model_context_chars=1500,
        description="读取章节目录和知识点覆盖结构",
        use_when="需要总览、章节范围或学习计划结构",
        avoid="不要用它代替具体课程证据",
        scope="read_only",
        evidence_policy="none",
        output_kind="CourseMap",
        output_model=CourseMapOutput,
    ),
    ToolSpec(
        "get_course_context",
        CourseContextInput,
        get_course_context,
        timeout_seconds=3.0,
        max_model_context_chars=1500,
        description="读取知识点、前置后继与公式",
        use_when="已有明确 kc_id，需要结构或先修关系",
        avoid="kc_id 不明确时先澄清或检索",
        scope="read_only",
        evidence_policy="none",
        output_kind="CourseContext",
        output_model=CourseContextOutput,
    ),
)

__all__ = [
    "COURSE_TOOL_SPECS",
    "CourseContextInput",
    "CourseContextOutput",
    "CourseMapInput",
    "CourseMapOutput",
    "SearchEvidenceInput",
    "SearchEvidenceOutput",
]
