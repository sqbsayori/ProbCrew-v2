"""B6.5 综合学习助手 LangGraph：受控规划、单轮多步与紧凑观察。"""
from __future__ import annotations

import asyncio
import functools
import json
import re
import sqlite3
import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Callable, Mapping, TypedDict

from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, StateGraph
from pydantic import BaseModel, ConfigDict, Field

from app.graph import events
from app.graph.agent_tools import build_agent_tool_registry
from app.graph.assistant_artifacts import artifact_for_tool_result, deterministic_summary
from app.graph.context_manager import (
    append_recent_messages,
    build_context_bundle,
    resolve_context_window,
    summary_prompt,
    update_structured_summary,
)
from app.graph.assistant_planning import (
    INTENT_LABELS,
    MAX_OBSERVATION_CHARS,
    MAX_PLAN_TOOLS,
    TOOL_LABELS,
    conversation_signals,
    detect_intent_candidates,
    infer_kc_id,
    merge_observations,
)
from app.graph.assistant_task import (
    MAX_AGENT_TURNS,
    MAX_PLANNER_MODEL_CALLS,
    MAX_REPLANS,
    MAX_TOOL_CALLS,
    TaskPlan,
    ToolObservation,
    evaluate_task_plan,
    observation_from_execution,
    should_plan_again,
)
from app.graph.assistant_planner import (
    DeterministicPlannerAdapter,
    ModelPlannerAdapter,
    PlanRequest,
    PlannerDecision,
    PlannerToolCall,
    decision_plan,
    fallback_clarification_decision,
    is_trivial_social_turn,
    parse_json_object,
    task_summary,
    validate_decision,
)
from app.core.logging import log_action
from app.tools.agent import AgentToolRegistry, ObservationBudget, ObservationPack, ToolContext
from app.tools.llm import call_model, call_model_stream

#: 当前单轮工具调用、重规划和规划模型调用预算（与公开契约的 tutorBudget 上界兼容）。
MAX_HISTORY_MESSAGES = 24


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
    secondary_intents: "list[str]"
    rule_hints: "list[dict[str, Any]]"
    task_plan: "dict[str, Any]"
    planner_mode: str
    planner_status: str
    budget: dict[str, int]
    planned_calls: "list[dict[str, Any]]"
    plan_action: str
    plan_reason: str
    plan_summary: str
    clarification_question: str
    tool_calls: "list[dict[str, Any]]"
    tool_observations: "list[dict[str, Any]]"
    raw_observations: "list[dict[str, Any]]"
    observations: "list[dict[str, Any]]"
    observation_chars: int
    context_usage: dict[str, Any]
    evidence_refs: "list[str]"
    evidence_items: "list[dict[str, Any]]"
    catalog_artifacts: "list[dict[str, Any]]"
    catalog_items: "list[dict[str, Any]]"
    resource_ids: "list[str]"
    tool_summaries: "list[dict[str, Any]]"
    model_status: str
    model_error: str
    answer: str
    citation_ids: "list[str]"
    missing: "list[str]"
    next_steps: "list[str]"
    verification: dict[str, Any]
    status: str
    error_code: str
    turn_index: int
    conversation_signals: dict[str, Any]
    proactive_recommended: bool
    degraded: bool


@dataclass
class AgentRuntime:
    user_id: str
    session_id: str
    conn: sqlite3.Connection = field(repr=False)
    frames: events.FrameSink = field(repr=False)
    tools: AgentToolRegistry = field(repr=False)
    endpoint: Any = None
    credential: str = field(default="", repr=False)
    planner_mode: str = "guided"
    show_reasoning: bool = False
    context_summary: dict[str, Any] = field(default_factory=dict, repr=False)
    recent_messages: "list[dict[str, Any]]" = field(default_factory=list, repr=False)
    context_update: dict[str, Any] = field(default_factory=dict, repr=False)
    context_usage: dict[str, Any] = field(default_factory=dict, repr=False)
    model_client: "Callable[..., Any] | None" = field(default=None, repr=False)
    model_stream_client: "Callable[..., Any] | None" = field(default=None, repr=False)
    observation_budget: ObservationBudget = field(default_factory=ObservationBudget, repr=False)

    def tool_context(self, state: Mapping[str, Any]) -> ToolContext:
        return ToolContext(
            user_id=self.user_id,
            page_context=state.get("page_context") or {},
            connection=self.conn,
            turn_id=str(state.get("turn_id") or ""),
        )

    async def model_text(self, messages: "list[dict[str, str]]") -> "tuple[str | None, str | None]":
        if self.endpoint is None:
            return None, "endpoint_missing"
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

    async def model_stream(
        self,
        messages: "list[dict[str, str]]",
        on_delta: "Callable[[str], None]",
        on_reasoning: "Callable[[str], None] | None" = None,
    ) -> "tuple[str | None, str | None]":
        if self.endpoint is None:
            return None, "endpoint_missing"
        try:
            client = self.model_stream_client or call_model_stream
            kwargs: "dict[str, Any]" = {
                "endpoint": self.endpoint,
                "credential": self.credential,
                "on_delta": on_delta,
            }
            if on_reasoning is not None:
                kwargs["on_reasoning"] = on_reasoning
            result = await asyncio.to_thread(client, messages, **kwargs)
        except Exception:
            return None, "model_unreachable"
        value = getattr(result, "value", None)
        text = value.get("text") if isinstance(value, Mapping) else None
        text = text if isinstance(text, str) and text else None
        if getattr(result, "ok", False):
            return text, None
        return text, str(getattr(result, "reason", None) or "model_unreachable")


def _runtime(config: RunnableConfig) -> AgentRuntime:
    runtime = (config.get("configurable") or {}).get("runtime")
    if not isinstance(runtime, AgentRuntime):
        raise RuntimeError("AgentRuntime 缺失")
    return runtime


async def receive(state: TutorGraphState, config: RunnableConfig) -> "dict[str, Any]":
    runtime = _runtime(config)
    history = list(state.get("history") or runtime.recent_messages or [])
    history.append({"role": "user", "content": str(state.get("message") or "")[:4000]})
    runtime.observation_budget.reset()
    return {
        "turn_id": str(state.get("turn_id") or f"turn_{uuid.uuid4().hex[:12]}"),
        "session_id": runtime.session_id,
        "history": history[-MAX_HISTORY_MESSAGES:],
        "turn_index": len(history) // 2 + 1,
        "context_summary": dict(runtime.context_summary),
        "context_usage": {},
        "intent": "",
        "secondary_intents": [],
        "rule_hints": [],
        "task_plan": TaskPlan().model_dump(),
        "planner_mode": runtime.planner_mode,
        "planner_status": "ok",
        "budget": {
            "tool_calls_used": 0,
            "replans_used": 0,
            "turns_used": 0,
            "planner_calls_used": 0,
        },
        "planned_calls": [],
        "plan_action": "",
        "plan_reason": "",
        "plan_summary": "",
        "clarification_question": "",
        "tool_calls": [],
        "tool_observations": [],
        "raw_observations": [],
        "observations": [],
        "observation_chars": 0,
        "evidence_refs": [],
        "evidence_items": [],
        "catalog_artifacts": [],
        "catalog_items": [],
        "resource_ids": [],
        "tool_summaries": [],
        "model_status": "ok",
        "model_error": "",
        "answer": "",
        "citation_ids": [],
        "missing": [],
        "next_steps": [],
        "verification": {},
        "status": "error",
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
    first_plan = int(budget.get("turns_used") or 0) == 0
    if not first_plan:
        budget["replans_used"] = min(MAX_REPLANS, int(budget.get("replans_used") or 0) + 1)
    budget["turns_used"] = min(MAX_AGENT_TURNS, int(budget.get("turns_used") or 0) + 1)

    message = str(state.get("message") or "")
    page_context = state.get("page_context") or {}
    hints = detect_intent_candidates(message, page_context)
    hint_dicts = [
        {"intent": item.intent, "confidence": item.confidence, "position": item.position}
        for item in hints
    ]
    context_bundle = build_context_bundle(
        message=message,
        page_context=page_context,
        history=state.get("history") or runtime.recent_messages or [],
        summary=runtime.context_summary,
        observations=(state.get("observations") or [{}])[0] if state.get("observations") else {},
        context_window=resolve_context_window(runtime.endpoint),
        complex_task=len(hints) > 1,
    )
    signals = conversation_signals(
        message=message,
        history=state.get("history") or runtime.recent_messages or [],
        summary=runtime.context_summary,
        page_context=page_context,
    )
    task_plan = TaskPlan.model_validate(state.get("task_plan") or {})
    remaining_tools = max(0, MAX_TOOL_CALLS - int(budget.get("tool_calls_used") or 0))
    remaining_planner = max(0, MAX_PLANNER_MODEL_CALLS - int(budget.get("planner_calls_used") or 0))

    decision: "PlannerDecision | None" = None
    planner_status = "ok"
    planner_errors: "list[str]" = []
    if first_plan and is_trivial_social_turn(message, hints):
        decision = PlannerDecision(
            intent=hints[0].intent if hints else "conversation",
            action="finalize",
            reason_code="trivial_social",
        )
        planner_status = "ok"
    else:
        request = PlanRequest(
            message=message,
            history=context_bundle["history"],
            page_context=context_bundle["page_context"],
            rule_hints=hints,
            signals=signals,
            task_plan=task_plan,
            observations=(state.get("observations") or [{}])[0],
            session_summary=context_bundle["summary"],
            replan_reason="" if first_plan else "observation_insufficient",
            available_tools=tuple(runtime.tools.names()),
            tool_contracts=tuple(runtime.tools.contract_cards()),
            remaining_tool_calls=remaining_tools,
            remaining_planner_calls=remaining_planner,
        )

        def validate_candidate(parsed: PlannerDecision) -> "list[str]":
            return validate_decision(
                parsed,
                task_plan=task_plan,
                registry=runtime.tools,
                prior_attempts=task_plan.all_attempts(),
                remaining_tool_calls=remaining_tools,
                kc_id=infer_kc_id(message, page_context),
            )

        use_model = (
            runtime.planner_mode == "guided"
            and runtime.endpoint is not None
            and remaining_planner > 0
        )
        adapter = (
            ModelPlannerAdapter(runtime.model_text, max_calls=MAX_PLANNER_MODEL_CALLS)
            if use_model
            else DeterministicPlannerAdapter()
        )
        outcome = await adapter.propose(request, validate=validate_candidate)
        budget["planner_calls_used"] = int(budget.get("planner_calls_used") or 0) + outcome.model_calls_used
        planner_errors = list(outcome.errors)
        planner_status = outcome.status
        decision = outcome.decision

        if use_model and (decision is None or outcome.errors):
            fallback = await DeterministicPlannerAdapter().propose(request, validate=validate_candidate)
            if fallback.decision is not None and not fallback.errors:
                decision = fallback.decision
                planner_errors = list(fallback.errors)
                planner_status = "fallback_strict"
        if decision is None or planner_errors:
            decision = fallback_clarification_decision(hints)
            planner_status = "fallback_strict"
            planner_errors = list(planner_errors)

    candidate_plan = decision_plan(task_plan, decision)
    errors = validate_decision(
        decision,
        task_plan=task_plan,
        registry=runtime.tools,
        prior_attempts=task_plan.all_attempts(),
        remaining_tool_calls=remaining_tools,
        kc_id=infer_kc_id(message, page_context),
    )
    if errors:
        decision = fallback_clarification_decision(hints)
        candidate_plan = decision_plan(task_plan, decision)
        planner_status = "fallback_strict"
        planner_errors = errors

    calls = [
        call.model_dump()
        for call in decision.tool_calls[: min(MAX_PLAN_TOOLS, remaining_tools)]
    ]
    plan_action = decision.action
    if plan_action == "call_tools" and not calls:
        plan_action = "finalize"
    names = [decision.intent, *decision.secondary_intents][:MAX_PLAN_TOOLS]
    summary = task_summary(names, decision.tool_calls, message)
    steps = [
        {"node": call["name"], "label": TOOL_LABELS.get(call["name"], call["name"])}
        for call in calls
    ]
    if not steps:
        label = "确认问题范围" if plan_action == "clarify" else "直接回答"
        steps = [{"node": "clarify" if plan_action == "clarify" else "finalize", "label": label}]
    runtime.frames.emit(
        "plan",
        intent=decision.intent,
        steps=steps,
        reason=decision.reason_code[:300],
        **({"secondary_intents": decision.secondary_intents} if decision.secondary_intents else {}),
        summary=summary,
        planner_mode=runtime.planner_mode,
        replanned=not first_plan,
    )
    return {
        "context_usage": context_bundle["context_usage"],
        "intent": decision.intent,
        "secondary_intents": decision.secondary_intents,
        "rule_hints": hint_dicts,
        "planner_mode": runtime.planner_mode,
        "planner_status": planner_status,
        "budget": budget,
        "planned_calls": calls,
        "plan_action": plan_action,
        "plan_reason": decision.reason_code,
        "plan_summary": summary,
        "clarification_question": str(decision.clarification_question or ""),
        "task_plan": candidate_plan.model_dump(),
        "missing": candidate_plan.missing(),
        "conversation_signals": signals,
        "proactive_recommended": False,
    }

def route_after_plan(state: TutorGraphState) -> str:
    return "act" if state.get("plan_action") == "call_tools" and state.get("planned_calls") else "compose"


async def act(state: TutorGraphState, config: RunnableConfig) -> "dict[str, Any]":
    runtime = _runtime(config)
    budget = dict(state.get("budget") or {})
    tool_calls = list(state.get("tool_calls") or [])
    tool_observations = list(state.get("tool_observations") or [])
    raw_observations = list(state.get("raw_observations") or [])
    evidence_refs = list(state.get("evidence_refs") or [])
    evidence_items = list(state.get("evidence_items") or [])
    catalog_artifacts = list(state.get("catalog_artifacts") or [])
    catalog_items = list(state.get("catalog_items") or [])
    resource_ids = list(state.get("resource_ids") or [])
    tool_summaries = list(state.get("tool_summaries") or [])
    proactive = bool(state.get("proactive_recommended"))
    signals = state.get("conversation_signals") or {}
    seen_signatures = {
        (
            str(item.get("name") or ""),
            json.dumps(item.get("arguments") or {}, ensure_ascii=False, sort_keys=True, separators=(",", ":")),
        )
        for item in tool_calls
    }

    for planned in list(state.get("planned_calls") or []):
        if int(budget.get("tool_calls_used") or 0) >= MAX_TOOL_CALLS:
            break
        name = str(planned.get("name") or "")
        arguments = planned.get("arguments") if isinstance(planned.get("arguments"), Mapping) else {}
        signature = (
            name,
            json.dumps(dict(arguments), ensure_ascii=False, sort_keys=True, separators=(",", ":")),
        )
        if signature in seen_signatures:
            continue
        seen_signatures.add(signature)
        call_id = f"call_{uuid.uuid4().hex[:12]}"
        runtime.frames.emit("tool.call", tool=name, node="act", args=dict(arguments), call_id=call_id)
        execution = await asyncio.to_thread(
            runtime.tools.execute,
            call_id,
            name,
            dict(arguments),
            runtime.tool_context(state),
        )
        ok = execution.status == "ok"
        data = execution.observation.data if execution.observation is not None else None
        observation = observation_from_execution(
            execution,
            call_id=call_id,
            tool=name,
            arguments=arguments,
        )
        tool_observations.append(observation.model_dump())
        runtime.frames.emit(
            "tool.result",
            tool=name,
            ok=ok,
            data=data,
            duration_ms=execution.duration_ms,
            reason=execution.error_code,
            call_id=call_id,
        )
        artifact = artifact_for_tool_result(
            name,
            data,
            turn_id=str(state.get("turn_id") or ""),
            index=len(tool_calls) + 1,
        )
        if artifact is not None:
            runtime.frames.emit("artifact", kind="assistant_artifact", payload=artifact)
            if artifact.get("artifact_kind") == "tool_result":
                catalog_artifacts.append(artifact)
        if (
            execution.status == "ok"
            and name in {"query_case_catalog", "get_case", "query_visualization_catalog"}
            and signals.get("proactive_budget") == "allowed"
        ):
            proactive = True
        summary = deterministic_summary(name, data)
        if summary:
            tool_summaries.append({"tool": name, "summary": summary, "status": execution.status})
        tool_calls.append({
            "call_id": call_id,
            "name": name,
            "arguments": dict(arguments),
            "status": execution.status,
            "error_code": execution.error_code,
            "duration_ms": execution.duration_ms,
            "result_count": observation.result_count,
        })
        budget["tool_calls_used"] = int(budget.get("tool_calls_used") or 0) + 1
        if data is not None:
            raw_observations.append({
                "tool": name,
                "status": execution.status,
                "data": dict(data),
                "summary": summary,
            })
            if isinstance(data, Mapping):
                for hit in data.get("hits", []):
                    if isinstance(hit, Mapping):
                        evidence_items.append(dict(hit))
                for key in ("case_id", "asset_id"):
                    if data.get(key):
                        resource_ids.append(str(data[key]))
                for item in data.get("items", []) or []:
                    if not isinstance(item, Mapping):
                        continue
                    if name == "query_case_catalog":
                        catalog_items.append(dict(item))
                    for key in ("case_id", "asset_id"):
                        if item.get(key):
                            resource_ids.append(str(item[key]))
        if execution.observation is not None:
            evidence_refs.extend(execution.observation.evidence_refs)

    return {
        "budget": budget,
        "tool_calls": tool_calls,
        "tool_observations": tool_observations[-20:],
        "raw_observations": raw_observations,
        "evidence_refs": list(dict.fromkeys(evidence_refs)),
        "evidence_items": evidence_items[:5],
        "catalog_artifacts": catalog_artifacts[:3],
        "catalog_items": catalog_items[:5],
        "resource_ids": list(dict.fromkeys(resource_ids))[:20],
        "tool_summaries": tool_summaries[-10:],
        "proactive_recommended": proactive,
    }
async def observe(state: TutorGraphState, config: RunnableConfig) -> "dict[str, Any]":
    runtime = _runtime(config)
    merged = merge_observations(state.get("raw_observations") or [], max_chars=MAX_OBSERVATION_CHARS)
    char_count = len(json.dumps(merged, ensure_ascii=False, sort_keys=True, separators=(",", ":")))
    runtime.observation_budget.reset()
    runtime.observation_budget.add(ObservationPack(merged, tuple(state.get("evidence_refs") or []), char_count))
    task_plan = TaskPlan.model_validate(state.get("task_plan") or {})
    observations = [
        ToolObservation.model_validate(item)
        for item in state.get("tool_observations") or []
        if isinstance(item, Mapping)
    ]
    task_plan = evaluate_task_plan(
        task_plan,
        observations,
        message=str(state.get("message") or ""),
        kc_id=infer_kc_id(str(state.get("message") or ""), state.get("page_context") or {}),
    )
    return {
        "observations": [merged],
        "observation_chars": char_count,
        "task_plan": task_plan.model_dump(),
        "missing": task_plan.missing(),
        "next_steps": task_plan.next_steps(),
    }


def decide(state: TutorGraphState) -> str:
    task_plan = TaskPlan.model_validate(state.get("task_plan") or {})
    if should_plan_again(task_plan, state.get("budget") or {}):
        return "plan"
    return "compose"

def _deterministic_answer(state: TutorGraphState) -> str:
    summaries = [str(item.get("summary") or "") for item in (state.get("tool_summaries") or []) if item.get("summary")]
    if summaries:
        return "\n\n".join(dict.fromkeys(summaries))
    evidence = list(state.get("evidence_items") or [])
    if evidence:
        titles = "、".join(str(item.get("title") or item.get("cite_id")) for item in evidence[:3])
        return f"已找到本轮课程证据：{titles}。可打开证据卡查看原文。"
    return ""


def _missing_for_state(state: TutorGraphState) -> "list[str]":
    plan = TaskPlan.model_validate(state.get("task_plan") or {})
    return list(dict.fromkeys([*list(state.get("missing") or []), *plan.missing()]))[:20]


async def compose(state: TutorGraphState, config: RunnableConfig) -> "dict[str, Any]":
    runtime = _runtime(config)
    intents_for_context = [str(state.get("intent") or ""), *list(state.get("secondary_intents") or [])]
    context_bundle = build_context_bundle(
        message=str(state.get("message") or ""),
        page_context=state.get("page_context") or {},
        history=state.get("history") or runtime.recent_messages or [],
        summary=runtime.context_summary,
        observations=(state.get("observations") or [{}])[0],
        context_window=resolve_context_window(runtime.endpoint),
        complex_task=len(intents_for_context) > 1,
    )
    clarification = str(state.get("clarification_question") or "").strip()
    if clarification:
        return {
            "answer": clarification,
            "citation_ids": [],
            "missing": [],
            "next_steps": [],
            "status": "ok",
            "model_status": "ok",
            "model_error": "",
            "context_usage": context_bundle["context_usage"],
        }

    deterministic = _deterministic_answer(state)
    missing = _missing_for_state(state)
    observations = (state.get("observations") or [{}])[0]
    if runtime.endpoint is None:
        if not deterministic and str(state.get("intent") or "") == "conversation":
            deterministic = "可以，我继续用更通俗的方式说明。你也可以直接说“再简单一点”或指出没听懂的地方。"
        status = "partial" if deterministic and missing else ("evidence_only" if deterministic else "empty")
        return {
            "answer": deterministic,
            "citation_ids": [],
            "missing": missing,
            "next_steps": [],
            "status": status,
            "model_status": "unavailable",
            "model_error": "endpoint_missing",
            "context_usage": context_bundle["context_usage"],
        }

    if "course_question" in intents_for_context and not state.get("evidence_refs"):
        # 课程事实无证据 → 可读追问降级（不静默清空、不让模型无证据作答，也不判 partial）。
        degrade = "本轮没有检索到可用于核对的课程证据。请补充更具体的知识点或公式名称（例如“贝叶斯公式”）后再问。"
        return {
            "answer": degrade,
            "citation_ids": [],
            "missing": missing,
            "next_steps": [],
            "status": "ok",
            "model_status": "ok",
            "model_error": "",
            "context_usage": context_bundle["context_usage"],
            "degraded": True,
        }

    payload: "dict[str, Any]" = {
        "message": state.get("message"),
        "intent": state.get("intent"),
        "secondary_intents": state.get("secondary_intents") or [],
        "task_summary": state.get("plan_summary") or "",
        "history": context_bundle["history"],
        "observations": observations,
        "session_summary": context_bundle["summary"],
        "missing": missing,
    }
    if state.get("conversation_signals"):
        payload["signals"] = state.get("conversation_signals")
    messages = [
        {"role": "system", "content": (
            "你是概率论学习助手。只使用本轮 observations 与 evidence 回答，不得编造课程事实、资源 ID 或引用。"
            "使用安全 Markdown 输出中文正文，可用标题、列表、表格、代码块和 LaTeX 公式。"
            "若 missing 非空，说明已完成部分和未完成能力，不得假装完成。不要输出 JSON、HTML 或隐藏推理。"
            "面向用户时把观察数据中的内部字段名（如 wrong_questions、truncated 等）翻译成自然语言（例如“还有更多错题未展示”），不要直接写出字段名或 JSON 键。"
            "不要把工具返回的整张学情表或证据清单照搬进正文，只总结与问题相关的要点。"
            "仅当 signals.proactive_budget=allowed 时，可在回答末尾用一句话推荐 1 个本轮工具返回的案例或可视化（不得重复 signals.last_suggested），不要自动打开资源；无信号时不要主动推荐。"
        )},
        {"role": "user", "content": json.dumps(payload, ensure_ascii=False)},
    ]
    loop = asyncio.get_running_loop()
    chunks: "list[str]" = []
    reasoning_started = False
    reasoning_finished = False
    reasoning_started_at = 0.0
    content_started = False

    def emit_reasoning(event: str, **payload: Any) -> None:
        loop.call_soon_threadsafe(functools.partial(runtime.frames.emit, event, **payload))

    def finish_reasoning(ok: bool, *, scheduled: bool = True) -> None:
        nonlocal reasoning_finished
        if not reasoning_started or reasoning_finished:
            return
        reasoning_finished = True
        duration_ms = round(max(0.0, (time.perf_counter() - reasoning_started_at) * 1000.0), 1)
        emit = functools.partial(
            runtime.frames.emit,
            "node.end",
            node="reasoning",
            ok=ok,
            duration_ms=duration_ms,
            summary="思考完成" if ok else "思考未完成",
        )
        if scheduled:
            loop.call_soon_threadsafe(emit)
        else:
            emit()

    def on_reasoning(chunk: str) -> None:
        nonlocal reasoning_started, reasoning_started_at
        if not chunk or content_started:
            return
        if not reasoning_started:
            reasoning_started = True
            reasoning_started_at = time.perf_counter()
            emit_reasoning("node.start", node="reasoning", label="思考")
        if runtime.show_reasoning:
            emit_reasoning("node.delta", node="reasoning", text=chunk)

    def on_delta(chunk: str) -> None:
        nonlocal content_started
        if not chunk:
            return
        content_started = True
        finish_reasoning(True)
        chunks.append(chunk)
        emit_reasoning("node.delta", node="compose", text=chunk)

    streamed_text, stream_error = await runtime.model_stream(messages, on_delta, on_reasoning=on_reasoning)
    await asyncio.sleep(0)
    if reasoning_started and not reasoning_finished:
        finish_reasoning(not bool(streamed_text), scheduled=False)
    if streamed_text:
        return {
            "answer": streamed_text,
            "citation_ids": [],
            "missing": missing,
            "next_steps": [],
            "status": "partial" if stream_error or missing else "ok",
            "model_status": "stream_interrupted" if stream_error == "stream_interrupted" else "ok",
            "model_error": stream_error or "",
            "context_usage": context_bundle["context_usage"],
        }

    if stream_error in {"stream_unavailable", "invalid_response", "model_unreachable"}:
        text, model_error = await runtime.model_text(messages)
        if text:
            runtime.frames.emit("node.delta", node="compose", text=text)
            stream_degraded = stream_error in {"stream_unavailable", "invalid_response"}
            return {
                "answer": text,
                "citation_ids": [],
                "missing": missing,
                "next_steps": [],
                "status": "partial" if missing else "ok",
                "model_status": "stream_unavailable" if stream_degraded else "ok",
                "model_error": "stream_unavailable" if stream_degraded else "",
                "context_usage": context_bundle["context_usage"],
            }
        stream_error = model_error or stream_error

    status = "partial" if deterministic and missing else ("evidence_only" if deterministic else "empty")
    return {
        "answer": deterministic,
        "citation_ids": [],
        "missing": missing,
        "next_steps": [],
        "status": status,
        "model_status": "unavailable",
        "model_error": stream_error or "model_unreachable",
        "context_usage": context_bundle["context_usage"],
    }
def _verification_report(passed: bool, reason: str, citation_ids: "list[str]") -> "dict[str, Any]":
    return {
        "level": "D",
        "levelLabel": "启发式检查",
        "passed": passed,
        "confidence": 0.3 if passed else 0.1,
        "checks": [{"name": "引用与事实边界", "passed": passed, "method": "heuristic", "detail": reason[:500]}],
        "uncertain": not passed,
        "missing_methods": [],
        "recomputed": False,
    }


_RESOURCE_ID_PATTERN = re.compile(r"\b(?:case|vizstd|vizusr|asset)_[a-z0-9_]+\b")


def _session_resource_ids(runtime: AgentRuntime) -> "set[str]":
    """本轮之前会话里已出现过的资源 ID。

    模型会从会话摘要与历史消息里读到这些 ID；回答里复述「之前打开的案例/资源」不是编造，
    不能因为本轮没有再次调用对应的只读工具就被引用校验整段拒绝。
    """
    known: "set[str]" = set()
    summary = runtime.context_summary if isinstance(runtime.context_summary, Mapping) else {}
    for item in summary.get("resource_ids") or []:
        if isinstance(item, str) and item:
            known.add(item)
    for message in list(runtime.recent_messages or [])[-24:]:
        if not isinstance(message, Mapping):
            continue
        content = message.get("content")
        if isinstance(content, str):
            known.update(_RESOURCE_ID_PATTERN.findall(content))
    return known


async def verify(state: TutorGraphState, config: RunnableConfig) -> "dict[str, Any]":
    runtime = _runtime(config)
    answer = str(state.get("answer") or "")
    allowed = set(state.get("evidence_refs") or [])
    explicit_citations = re.findall(r"\[(cite_[a-z0-9_]+)\]", answer)
    invalid = [item for item in explicit_citations if item not in allowed]
    # 本轮工具返回的资源之外，模型在会话历史/摘要中见过的资源也属于已知资源。
    allowed_resources = set(state.get("resource_ids") or []) | _session_resource_ids(runtime)
    mentioned_resources = _RESOURCE_ID_PATTERN.findall(answer)
    invalid_resources = [item for item in mentioned_resources if item not in allowed_resources]
    intents = {str(state.get("intent") or ""), *list(state.get("secondary_intents") or [])}
    reason_code = "ok"
    if invalid:
        passed, status, reason = False, "citation_rejected", "回答引用了本轮工具证据之外的内容标识。"
        reason_code = "invalid_citation"
    elif invalid_resources:
        passed, status, reason = False, "citation_rejected", "回答引用了本轮工具结果之外的资源标识。"
        reason_code = "invalid_resource"
    elif (
        answer
        and "course_question" in intents
        and not allowed
        and not str(state.get("clarification_question") or "").strip()
        and not bool(state.get("degraded"))
    ):
        passed, status, reason = False, "empty", "课程类回答没有实际工具证据。"
        reason_code = "missing_evidence"
    else:
        passed = True
        requested = str(state.get("status") or "ok")
        status = requested if requested in {"partial", "evidence_only", "empty", "ok"} else ("ok" if answer else "empty")
        reason = "回答与工具结果边界检查通过。" if answer else "本轮没有可展示回答。"
    try:
        log_action(
            "assistant.verify",
            turn_id=str(state.get("turn_id") or ""),
            status="passed" if passed else "rejected",
            reason=reason_code,
        )
    except Exception:
        pass
    report = _verification_report(passed, reason, explicit_citations)
    runtime.frames.emit("verification.report", report=report, summary=reason)
    return {
        "verification": {"status": "passed" if passed else "rejected", "citation_ids": explicit_citations if passed else [], "reasons": [reason]},
        "status": status,
        "answer": answer if passed else "",
    }


async def finalize(state: TutorGraphState, config: RunnableConfig) -> "dict[str, Any]":
    runtime = _runtime(config)
    status = str(state.get("status") or "error")
    answer = str(state.get("answer") or "")
    history = list(state.get("history") or runtime.recent_messages or [])
    if answer and status in {"ok", "partial", "evidence_only"}:
        history.append({"role": "assistant", "content": answer[:8000]})
    summary = update_structured_summary(runtime.context_summary, state=state)
    summary_updated = False
    context_usage = dict(state.get("context_usage") or {})
    used_tokens = int(context_usage.get("used_tokens") or 0)
    trigger_tokens = int(context_usage.get("summary_trigger_tokens") or 0)
    if (
        runtime.endpoint is not None
        and trigger_tokens > 0
        and used_tokens >= trigger_tokens
        and status in {"ok", "partial", "evidence_only"}
    ):
        text, _summary_error = await runtime.model_text(summary_prompt(summary, turn_count=len(runtime.recent_messages) // 2 + 1))
        raw_summary = parse_json_object(text or "") if text else None
        if raw_summary and isinstance(raw_summary.get("summary_text"), str):
            summary = update_structured_summary(summary, state=state, model_summary=raw_summary["summary_text"])
            summary_updated = True
    if status in {"ok", "partial", "evidence_only"}:
        recent_messages = append_recent_messages(
            runtime.recent_messages,
            user_message=str(state.get("message") or ""),
            assistant_message=answer,
        )
    else:
        recent_messages = list(runtime.recent_messages)
    context_usage["summary_updated"] = summary_updated
    runtime.context_summary = summary
    runtime.recent_messages = recent_messages
    runtime.context_update = {
        "summary": summary,
        "recent_messages": recent_messages,
        "last_turn_id": str(state.get("turn_id") or ""),
    }
    runtime.context_usage = context_usage
    budget = state.get("budget") or {}
    try:
        log_action(
            "assistant_agent_turn",
            turn_id=str(state.get("turn_id") or ""),
            status=f"{status}:{state.get('planner_status') or 'ok'}",
            reason=(
                f"mode={state.get('planner_mode') or runtime.planner_mode};"
                f"intent={state.get('intent') or 'unknown'};"
                f"planners={int(budget.get('planner_calls_used') or 0)};"
                f"tools={int(budget.get('tool_calls_used') or 0)};"
                f"replans={int(budget.get('replans_used') or 0)};"
                f"obs={int(state.get('observation_chars') or 0)}"
            )[:128],
        )
    except Exception:
        pass
    return {
        "history": history[-MAX_HISTORY_MESSAGES:],
        "answer": answer if status in {"ok", "partial", "evidence_only"} else "",
        "model_status": str(state.get("model_status") or "ok"),
        "model_error": str(state.get("model_error") or ""),
        "context_usage": context_usage,
    }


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


def default_tool_registry() -> AgentToolRegistry:
    return build_agent_tool_registry()


__all__ = [
    "AgentRuntime",
    "ASSISTANT_GRAPH",
    "ComposerOutput",
    "PlannerDecision",
    "PlannerToolCall",
    "TutorGraphState",
    "build_assistant_graph",
    "default_tool_registry",
]