"""B6 综合学习助手 LangGraph 状态图与规划/回答逻辑。"""
from __future__ import annotations

import asyncio
import json
import re
import sqlite3
import uuid
from dataclasses import dataclass, field
from typing import Any, Callable, Literal, Mapping, TypedDict

from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, StateGraph
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.graph import events
from app.graph.agent_tools import build_agent_tool_registry
from app.learning import catalog
from app.tools.agent import AgentToolRegistry, ObservationBudget, ObservationBudgetExceeded, ToolContext
from app.tools.llm import call_model

MAX_TOOL_CALLS = 5
MAX_REPLANS = 2
MAX_AGENT_TURNS = 6
MAX_HISTORY_MESSAGES = 12
MAX_PLAN_TOOLS = 3
PROBABILITY_HINTS = ("概率", "贝叶斯", "条件", "分布", "公式", "随机", "样本", "检验")


class PlannerToolCall(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=64)
    arguments: dict[str, Any] = Field(default_factory=dict)


class PlannerDecision(BaseModel):
    model_config = ConfigDict(extra="forbid")
    intent: Literal["greeting", "course_question", "learning_status", "learning_plan", "case", "visualization", "checkpoint", "unrelated", "clarification"]
    action: Literal["call_tools", "finalize"]
    tool_calls: "list[PlannerToolCall]" = Field(default_factory=list, max_length=MAX_PLAN_TOOLS)
    reason: str = Field(default="", max_length=300)


class ComposerOutput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    answer: str = Field(default="", max_length=8000)
    citation_ids: "list[str]" = Field(default_factory=list, max_length=30)
    missing: "list[str]" = Field(default_factory=list, max_length=20)
    next_steps: "list[str]" = Field(default_factory=list, max_length=5)


class TutorGraphState(TypedDict, total=False):
    turn_id: str
    session_id: str
    message: str
    page_context: dict[str, Any]
    history: "list[dict[str, str]]"
    intent: str
    budget: dict[str, int]
    planned_calls: "list[dict[str, Any]]"
    plan_action: str
    plan_reason: str
    tool_calls: "list[dict[str, Any]]"
    observations: "list[dict[str, Any]]"
    evidence_refs: "list[str]"
    evidence_items: "list[dict[str, Any]]"
    catalog_artifacts: "list[dict[str, Any]]"
    answer: str
    citation_ids: "list[str]"
    missing: "list[str]"
    next_steps: "list[str]"
    verification: dict[str, Any]
    status: str
    need_replan: bool
    error_code: str


@dataclass
class AgentRuntime:
    user_id: str
    session_id: str
    endpoint: Any
    credential: str = field(repr=False)
    conn: sqlite3.Connection = field(repr=False)
    frames: events.FrameSink = field(repr=False)
    tools: AgentToolRegistry = field(repr=False)
    model_client: "Callable[..., Any] | None" = field(default=None, repr=False)
    observation_budget: ObservationBudget = field(default_factory=ObservationBudget, repr=False)

    def tool_context(self, state: Mapping[str, Any]) -> ToolContext:
        return ToolContext(user_id=self.user_id, page_context=state.get("page_context") or {}, connection=self.conn, turn_id=str(state.get("turn_id") or ""))

    async def model_text(self, messages: "list[dict[str, str]]") -> "tuple[str | None, str | None]":
        try:
            client = self.model_client or call_model
            result = await asyncio.to_thread(client, messages, endpoint=self.endpoint, credential=self.credential)
        except Exception:
            return None, "model_unreachable"
        if not getattr(result, "ok", False):
            return None, str(getattr(result, "reason", None) or "model_unreachable")
        value = getattr(result, "value", None)
        text = value.get("text") if isinstance(value, Mapping) else None
        if not isinstance(text, str) or not text.strip():
            return None, "invalid_response"
        return text, None


def _runtime(config: RunnableConfig) -> AgentRuntime:
    runtime = (config.get("configurable") or {}).get("runtime")
    if not isinstance(runtime, AgentRuntime):
        raise RuntimeError("AgentRuntime 缺失")
    return runtime


def _json_object(text: str) -> "dict[str, Any] | None":
    cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip(), flags=re.IGNORECASE)
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start < 0 or end < start:
        return None
    try:
        value = json.loads(cleaned[start:end + 1])
    except json.JSONDecodeError:
        return None
    return value if isinstance(value, dict) else None


def _tool_catalog(tools: AgentToolRegistry) -> "list[dict[str, Any]]":
    result = []
    for name in tools.names():
        spec = tools.get(name)
        if spec is not None:
            result.append({"name": name, "input_schema": spec.input_model.model_json_schema()})
    return result


def _infer_kc_id(message: str, page_context: Mapping[str, Any]) -> "str | None":
    current = page_context.get("kc_id")
    if isinstance(current, str) and current.startswith("kc_"):
        return current
    for node in catalog.knowledge_tree().get("nodes") or []:
        name = str(node.get("name") or "")
        if name and name in message:
            return str(node.get("kc_id"))
    return None


def _intent_for(message: str) -> str:
    lowered = message.strip().lower()
    if lowered in {"你好", "hello", "hi", "嗨", "在吗"}:
        return "greeting"
    if "案例" in message:
        return "case"
    if "可视化" in message or "分布图" in message:
        return "visualization"
    if "检查" in message or "测验" in message:
        return "checkpoint"
    if any(word in message for word in ("复习", "计划", "两周", "安排", "目标")):
        return "learning_plan"
    if any(word in message for word in ("薄弱", "缺什么", "掌握", "进度", "错题")):
        return "learning_status"
    if any(word in message for word in PROBABILITY_HINTS):
        return "course_question"
    return "clarification"


def fallback_plan(message: str, page_context: Mapping[str, Any], *, replan: bool = False) -> PlannerDecision:
    intent = _intent_for(message)
    kc_id = _infer_kc_id(message, page_context)
    calls: "list[PlannerToolCall]" = []
    if intent in {"course_question", "learning_plan", "learning_status"}:
        if intent in {"learning_plan", "learning_status"}:
            calls.append(PlannerToolCall(name="get_learning_snapshot", arguments={"limit": 3}))
        if kc_id:
            calls.append(PlannerToolCall(name="get_course_context", arguments={"kc_id": kc_id, "max_items": 5}))
            calls.append(PlannerToolCall(name="search_course_evidence", arguments={"query": message, "k": 3, "kc_ids": [kc_id]}))
        else:
            calls.append(PlannerToolCall(name="search_course_evidence", arguments={"query": message, "k": 3}))
    elif intent == "case":
        calls.append(PlannerToolCall(name="query_case_catalog", arguments={"scope": "teacher", "query": message, "limit": 3}))
    elif intent == "visualization":
        calls.append(PlannerToolCall(name="query_visualization_catalog", arguments={"scope": "auto", "query": message, "limit": 3}))
    if replan and not calls:
        calls.append(PlannerToolCall(name="search_course_evidence", arguments={"query": message, "k": 3}))
    return PlannerDecision(intent=intent, action="call_tools" if calls else "finalize", tool_calls=calls[:MAX_PLAN_TOOLS], reason="确定性规划兜底")


def deterministic_plan(message: str, page_context: Mapping[str, Any]) -> "PlannerDecision | None":
    """高置信度问题直接走规则，不把基础能力稳定性交给规划模型。"""
    intent = _intent_for(message)
    if intent in {"greeting", "course_question", "learning_status", "learning_plan", "case", "visualization"}:
        return fallback_plan(message, page_context)
    return None


async def receive(state: TutorGraphState, config: RunnableConfig) -> "dict[str, Any]":
    runtime = _runtime(config)
    history = list(state.get("history") or [])
    history.append({"role": "user", "content": str(state.get("message") or "")[:4000]})
    runtime.observation_budget.reset()
    return {
        "turn_id": str(state.get("turn_id") or f"turn_{uuid.uuid4().hex[:12]}"), "session_id": runtime.session_id,
        "history": history[-MAX_HISTORY_MESSAGES:], "intent": "", "budget": {"tool_calls_used": 0, "replans_used": 0, "turns_used": 0},
        "planned_calls": [], "plan_action": "", "tool_calls": [], "observations": [], "evidence_refs": [], "evidence_items": [], "catalog_artifacts": [],
        "answer": "", "citation_ids": [], "missing": [], "next_steps": [], "verification": {}, "status": "error", "need_replan": False,
    }


async def resolve_context(state: TutorGraphState, config: RunnableConfig) -> "dict[str, Any]":
    runtime = _runtime(config)
    page_context = dict(state.get("page_context") or {})
    refs = []
    if page_context.get("kc_id"):
        refs.append({"kind": "kc", "id": str(page_context["kc_id"])[:64]})
    if page_context.get("problem_id"):
        refs.append({"kind": "problem", "id": str(page_context["problem_id"])[:64]})
    context = None
    reason: "str | None" = "请求未携带可用页面上下文"
    if page_context:
        context = {
            "text": json.dumps(page_context, ensure_ascii=False, sort_keys=True)[:4000],
            "refs": refs,
        }
        reason = None
    runtime.frames.emit("context.resolved", context=context, reason=reason)
    return {"page_context": page_context}


async def plan(state: TutorGraphState, config: RunnableConfig) -> "dict[str, Any]":
    runtime = _runtime(config)
    budget = dict(state.get("budget") or {})
    budget["turns_used"] = min(MAX_AGENT_TURNS, int(budget.get("turns_used") or 0) + 1)
    prior_plan = bool(state.get("planned_calls"))
    if prior_plan:
        budget["replans_used"] = min(MAX_REPLANS, int(budget.get("replans_used") or 0) + 1)
    remaining = max(0, MAX_TOOL_CALLS - int(budget.get("tool_calls_used") or 0))
    decision: "PlannerDecision | None" = None if prior_plan else deterministic_plan(
        str(state.get("message") or ""), state.get("page_context") or {}
    )
    if decision is None and not prior_plan and remaining > 0:
        prompt = json.dumps(_tool_catalog(runtime.tools), ensure_ascii=False)
        messages = [
            {"role": "system", "content": (
                "你是概率论学习助手的工具规划器。只输出 JSON 对象，格式："
                '{"intent":"greeting|course_question|learning_status|learning_plan|case|visualization|checkpoint|unrelated|clarification",'
                '"action":"call_tools|finalize","tool_calls":[{"name":"工具名","arguments":{}}],"reason":"简短原因"}。'
                "只能使用给定工具名；最多 3 个工具；不得输出 Markdown。工具定义：" + prompt
            )},
            {"role": "user", "content": json.dumps({"message": state.get("message"), "page_context": state.get("page_context") or {}, "history": (state.get("history") or [])[-6:]}, ensure_ascii=False)},
        ]
        text, _ = await runtime.model_text(messages)
        raw = _json_object(text or "")
        if raw is not None:
            try:
                candidate = PlannerDecision.model_validate(raw)
                if {tool.name for tool in candidate.tool_calls} <= set(runtime.tools.names()):
                    decision = candidate
            except ValidationError:
                decision = None
    if decision is None:
        decision = fallback_plan(str(state.get("message") or ""), state.get("page_context") or {}, replan=prior_plan)
    calls = [call.model_dump() for call in decision.tool_calls[: min(MAX_PLAN_TOOLS, remaining)]]
    steps = [{"node": call["name"], "label": call["name"]} for call in calls] or [{"node": "finalize", "label": "直接回答"}]
    runtime.frames.emit("plan", intent=decision.intent, steps=steps, reason=decision.reason[:300])
    return {"intent": decision.intent, "budget": budget, "planned_calls": calls, "plan_action": decision.action if calls else "finalize", "plan_reason": decision.reason, "need_replan": False}


def route_after_plan(state: TutorGraphState) -> str:
    return "act" if state.get("plan_action") == "call_tools" and state.get("planned_calls") else "compose"


async def act(state: TutorGraphState, config: RunnableConfig) -> "dict[str, Any]":
    runtime = _runtime(config)
    budget = dict(state.get("budget") or {})
    tool_calls = list(state.get("tool_calls") or [])
    observations = list(state.get("observations") or [])
    evidence_refs = list(state.get("evidence_refs") or [])
    evidence_items = list(state.get("evidence_items") or [])
    catalog_artifacts = list(state.get("catalog_artifacts") or [])
    failed = 0
    executed = 0
    for planned in list(state.get("planned_calls") or []):
        if int(budget.get("tool_calls_used") or 0) >= MAX_TOOL_CALLS:
            break
        name = str(planned.get("name") or "")
        arguments = planned.get("arguments") if isinstance(planned.get("arguments"), Mapping) else {}
        call_id = f"call_{uuid.uuid4().hex[:12]}"
        runtime.frames.emit("tool.call", tool=name, node="act", args=dict(arguments), call_id=call_id)
        execution = await asyncio.to_thread(runtime.tools.execute, call_id, name, dict(arguments), runtime.tool_context(state))
        ok = execution.status == "ok"
        runtime.frames.emit("tool.result", tool=name, ok=ok, data=execution.observation.data if execution.observation is not None else None, duration_ms=execution.duration_ms, reason=execution.error_code, call_id=call_id)
        tool_calls.append({"call_id": call_id, "name": name, "status": execution.status, "error_code": execution.error_code, "duration_ms": execution.duration_ms})
        budget["tool_calls_used"] = int(budget.get("tool_calls_used") or 0) + 1
        executed += 1
        if not ok:
            failed += 1
        if execution.observation is not None:
            try:
                runtime.observation_budget.add(execution.observation)
            except ObservationBudgetExceeded:
                break
            observations.append(dict(execution.observation.data))
            evidence_refs.extend(execution.observation.evidence_refs)
            if isinstance(execution.observation.data, Mapping):
                for hit in execution.observation.data.get("hits", []):
                    if isinstance(hit, Mapping):
                        evidence_items.append(dict(hit))
                if name in {"query_case_catalog", "query_visualization_catalog"} and execution.observation.data.get("items"):
                    catalog_artifacts.append({
                        "contract_type": "assistant_artifact",
                        "artifact_id": f"artifact_{state.get('turn_id', 'turn')}_catalog_{len(catalog_artifacts) + 1}",
                        "artifact_kind": "tool_result",
                        "payload": {
                            "tool": name,
                            "title": "教师案例" if name == "query_case_catalog" else "可视化资源",
                            "status": execution.observation.data.get("status"),
                            "items": list(execution.observation.data.get("items") or []),
                            "personal_status": execution.observation.data.get("personal_status"),
                            "warnings": list(execution.observation.data.get("warnings") or []),
                        },
                    })
    evidence_refs = list(dict.fromkeys(evidence_refs))
    return {"budget": budget, "tool_calls": tool_calls, "observations": observations, "evidence_refs": evidence_refs, "evidence_items": evidence_items[:5], "catalog_artifacts": catalog_artifacts[:3], "need_replan": bool(executed and failed == executed and int(budget.get("replans_used") or 0) < MAX_REPLANS)}


async def observe(_state: TutorGraphState, config: RunnableConfig) -> "dict[str, Any]":
    del config
    return {}


def decide(state: TutorGraphState) -> str:
    budget = state.get("budget") or {}
    if state.get("need_replan") and int(budget.get("replans_used") or 0) < MAX_REPLANS and int(budget.get("tool_calls_used") or 0) < MAX_TOOL_CALLS:
        return "plan"
    return "compose"


def _fallback_composer(state: TutorGraphState) -> ComposerOutput:
    evidence = list(state.get("evidence_items") or [])
    observations = list(state.get("observations") or [])
    if evidence:
        titles = "、".join(str(item.get("title") or item.get("cite_id")) for item in evidence[:3])
        return ComposerOutput(answer=f"我已找到本轮课程证据：{titles}。请结合下方引用查看原文，再决定下一步复习。", citation_ids=[str(item.get("cite_id")) for item in evidence[:3] if item.get("cite_id")])
    if observations:
        return ComposerOutput(answer="我已读取本轮结构化学习信息，但没有足够课程证据生成课程事实回答。", citation_ids=[])
    return ComposerOutput(answer="")


async def compose(state: TutorGraphState, config: RunnableConfig) -> "dict[str, Any]":
    runtime = _runtime(config)
    catalogs = list(state.get("catalog_artifacts") or [])
    if catalogs:
        artifact = catalogs[0]
        payload = artifact.get("payload") or {}
        items = list(payload.get("items") or [])
        titles = "、".join(str(item.get("title") or item.get("asset_id") or "") for item in items[:5])
        if items:
            label = "可视化资源" if payload.get("tool") == "query_visualization_catalog" else "教师案例"
            return {
                "answer": f"找到 {len(items)} 个{label}：{titles}。可点击下方资源卡打开。",
                "citation_ids": [], "missing": [], "next_steps": [], "status": "ok",
            }
    evidence_text = json.dumps({"observations": state.get("observations") or [], "evidence": state.get("evidence_items") or []}, ensure_ascii=False)
    messages = [
        {"role": "system", "content": "你是概率论学习助手。只使用本轮 observations 与 evidence 回答，不得编造课程事实。输出 JSON：{\"answer\":\"中文回答\",\"citation_ids\":[\"本轮 cite_id\"],\"missing\":[],\"next_steps\":[]}。只要回答包含课程事实，就必须在 citation_ids 中给出本轮证据 ID。"},
        {"role": "user", "content": json.dumps({"message": state.get("message"), "intent": state.get("intent"), "history": (state.get("history") or [])[-6:], "context": evidence_text}, ensure_ascii=False)},
    ]
    output: "ComposerOutput | None" = None
    text, model_error = await runtime.model_text(messages)
    raw = _json_object(text or "")
    if raw is not None:
        try:
            output = ComposerOutput.model_validate(raw)
        except ValidationError:
            output = None
    status = "ok"
    if output is None:
        output = _fallback_composer(state)
        status = "evidence_only" if model_error else "partial"
    if not output.answer:
        status = "empty"
    return {"answer": output.answer, "citation_ids": output.citation_ids, "missing": output.missing, "next_steps": output.next_steps, "status": status}


def _verification_report(passed: bool, reason: str, citation_ids: "list[str]") -> "dict[str, Any]":
    return {"level": "D", "levelLabel": "启发式检查", "passed": passed, "confidence": 0.3 if passed else 0.1, "checks": [{"name": "引用与事实边界", "passed": passed, "method": "heuristic", "detail": reason[:500]}], "uncertain": not passed, "missing_methods": [], "recomputed": False}


async def verify(state: TutorGraphState, config: RunnableConfig) -> "dict[str, Any]":
    runtime = _runtime(config)
    answer = str(state.get("answer") or "")
    citations = [str(item) for item in (state.get("citation_ids") or [])]
    allowed = set(state.get("evidence_refs") or [])
    invalid = [item for item in citations if item not in allowed]
    requires_citation = state.get("intent") in {"course_question", "learning_plan"}
    if invalid:
        passed, status, reason = False, "citation_rejected", "回答引用了本轮 Evidence Pack 之外的课程证据。"
    elif requires_citation and not citations:
        passed, status, reason = False, ("empty" if not allowed else "citation_rejected"), "课程类回答没有给出本轮课程引用。"
    else:
        passed = True
        requested = str(state.get("status") or "ok")
        status = requested if requested in {"partial", "evidence_only"} else ("ok" if answer else "empty")
        reason = "课程引用均属于本轮 Evidence Pack。"
    report = _verification_report(passed, reason, citations)
    runtime.frames.emit("verification.report", report=report, summary=reason)
    return {"verification": {"status": "passed" if passed else "rejected", "citation_ids": citations if passed else [], "reasons": [reason]}, "status": status, "answer": answer if passed else ""}


async def finalize(state: TutorGraphState, config: RunnableConfig) -> "dict[str, Any]":
    runtime = _runtime(config)
    status = str(state.get("status") or "error")
    answer = str(state.get("answer") or "")
    evidence = list(state.get("evidence_items") or [])
    citations = list(state.get("citation_ids") or [])
    if status in {"ok", "partial", "evidence_only"}:
        for artifact in list(state.get("catalog_artifacts") or []):
            runtime.frames.emit("artifact", kind="assistant_artifact", payload=artifact)
    if status in {"ok", "partial", "evidence_only"} and evidence:
        items = []
        for item in evidence[:3]:
            cite_id = item.get("cite_id")
            if cite_id:
                items.append({"cite_id": str(cite_id), "title": str(item.get("title") or "课程资料")[:200], "quote": (str(item.get("quote") or item.get("snippet") or "")[:1200] or "课程证据"), "page_start": item.get("page_start"), "page_end": item.get("page_end"), "heading_path": list(item.get("heading_path") or []), "open_url": item.get("open_url")})
        if items:
            runtime.frames.emit("artifact", kind="assistant_artifact", payload={"contract_type": "assistant_artifact", "artifact_id": f"artifact_{state.get('turn_id', 'turn')}_evidence", "artifact_kind": "evidence", "payload": {"title": "本轮课程证据", "items": items}})
    if status in {"ok", "partial", "evidence_only"} and citations:
        by_id = {str(item.get("cite_id")): item for item in evidence}
        cite_items = [{"cite_id": cite_id, "quote": str(by_id.get(cite_id, {}).get("quote") or by_id.get(cite_id, {}).get("snippet") or "")[:300]} for cite_id in citations[:10]]
        if cite_items:
            runtime.frames.emit("artifact", kind="cite", payload={"items": cite_items})
    history = list(state.get("history") or [])
    if answer and status in {"ok", "partial", "evidence_only"}:
        history.append({"role": "assistant", "content": answer[:8000]})
    return {"history": history[-MAX_HISTORY_MESSAGES:], "answer": answer if status in {"ok", "partial", "evidence_only"} else ""}


def build_assistant_graph():
    graph = StateGraph(TutorGraphState)
    graph.add_node("receive", receive)
    graph.add_node("resolve_context", resolve_context)
    graph.add_node("plan", plan)
    graph.add_node("act", act)
    graph.add_node("observe", observe)
    graph.add_node("decide", lambda _state: {})
    graph.add_node("compose", compose)
    graph.add_node("verify", verify)
    graph.add_node("finalize", finalize)
    graph.set_entry_point("receive")
    graph.add_edge("receive", "resolve_context")
    graph.add_edge("resolve_context", "plan")
    graph.add_conditional_edges("plan", route_after_plan, {"act": "act", "compose": "compose"})
    graph.add_edge("act", "observe")
    graph.add_edge("observe", "decide")
    graph.add_conditional_edges("decide", decide, {"plan": "plan", "compose": "compose"})
    graph.add_edge("compose", "verify")
    graph.add_edge("verify", "finalize")
    graph.add_edge("finalize", END)
    return graph.compile(checkpointer=InMemorySaver())


ASSISTANT_GRAPH = build_assistant_graph()

__all__ = ["AgentRuntime", "ASSISTANT_GRAPH", "ComposerOutput", "PlannerDecision", "TutorGraphState", "build_assistant_graph", "default_tool_registry"]


def default_tool_registry() -> AgentToolRegistry:
    return build_agent_tool_registry()