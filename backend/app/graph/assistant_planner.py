"""Agent 规划适配器：统一模型规划与确定性规划的输出协议和校验。

规则检测只提供 ``rule_hints``，不再决定工具白名单或任务完成状态。
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable, Literal, Mapping, Sequence

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.graph.assistant_planning import (
    ACTIONABLE_INTENTS,
    INTENTS,
    INTENT_LABELS,
    MAX_INTENTS,
    MAX_PLAN_TOOLS,
    TOOL_LABELS,
    IntentCandidate,
    compact_page_context,
    infer_kc_id,
)
from app.graph.assistant_task import (
    MAX_PLANNER_MODEL_CALLS,
    MAX_TOOL_CALLS,
    GoalAttempt,
    TaskPlan,
    merge_task_plan,
    required_tools_for,
)
from app.tools.agent import AgentToolRegistry


class PlannerToolCall(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=64)
    arguments: dict[str, Any] = Field(default_factory=dict)


class PlannerDecision(BaseModel):
    model_config = ConfigDict(extra="forbid")

    intent: str = Field(min_length=1, max_length=64)
    secondary_intents: "list[str]" = Field(default_factory=list, max_length=MAX_INTENTS - 1)
    action: Literal["call_tools", "clarify", "finalize"] = "finalize"
    tool_calls: "list[PlannerToolCall]" = Field(default_factory=list, max_length=MAX_PLAN_TOOLS)
    clarification_question: "str | None" = Field(default=None, max_length=300)
    reason_code: str = Field(default="agent_plan", max_length=64)


@dataclass(frozen=True)
class PlanRequest:
    message: str
    history: Sequence[Mapping[str, str]]
    page_context: Mapping[str, Any]
    rule_hints: Sequence[IntentCandidate]
    signals: Mapping[str, Any]
    task_plan: TaskPlan
    observations: Mapping[str, Any] = field(default_factory=dict)
    session_summary: Mapping[str, Any] = field(default_factory=dict)
    replan_reason: str = ""
    available_tools: tuple[str, ...] = ()
    tool_contracts: "tuple[Mapping[str, Any], ...]" = ()
    remaining_tool_calls: int = MAX_TOOL_CALLS
    remaining_planner_calls: int = MAX_PLANNER_MODEL_CALLS


@dataclass(frozen=True)
class PlannerOutcome:
    decision: "PlannerDecision | None"
    status: str = "ok"
    errors: tuple[str, ...] = ()
    model_calls_used: int = 0


class PlannerAdapter:
    async def propose(
        self,
        request: PlanRequest,
        *,
        validate: "Callable[[PlannerDecision], list[str]]",
    ) -> PlannerOutcome:
        raise NotImplementedError


def parse_json_object(text: str) -> "dict[str, Any] | None":
    cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", str(text or "").strip(), flags=re.IGNORECASE)
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start < 0 or end < start:
        return None
    try:
        value = json.loads(cleaned[start:end + 1])
    except json.JSONDecodeError:
        return None
    return value if isinstance(value, dict) else None


PLANNER_SYSTEM_PROMPT = (
    "你是概率论学习助手的统一受控工具规划器。只输出一个 JSON 对象，不要 Markdown，不要解释。"
    "格式：{\"intent\":\"主意图\",\"secondary_intents\":[],\"action\":\"call_tools|clarify|finalize\","
    "\"tool_calls\":[{\"name\":\"工具名\",\"arguments\":{}}],"
    "\"clarification_question\":\"可选问题\",\"reason_code\":\"短代码\"}。"
    "intent 只能取 10 个枚举之一：greeting、course_question、learning_status、learning_plan、case、visualization、checkpoint、unrelated、conversation、clarification。"
    "可以使用 allowed_tools 中的任意工具；rule_hints 只是规则提示，不是工具白名单。"
    "allowed_tools[*].input_schema 是参数权威：严格按 properties 的类型、enum、默认值和描述填写；不要把自然语言简称当成枚举值（例如 distribution 必须写 student_t，不能写 t）。"
    "默认最多 2 个工具调用，确有必要最多 3 个；不得编造 ID、证据或资源。"
    "task_plan.goals 是当前任务的唯一状态来源：不要删除已有 goal；"
    "action=finalize 时所有 goal 必须已经 satisfied/empty/blocked，禁止在 pending goal 上 finalize。"
    "若 rule_hints 含 actionable 意图，或你选择 actionable intent，首轮必须先调用能收集证据的工具，不要在未观察前直接 clarify/finalize；"
    "task_plan.goals[*].missing_tools 是当前尚未完成的要求；pending/empty goal 仍存在时优先补齐这些工具，不要重复已经成功的工具或改用无关工具。"
    "若 observations 中某个 goal 为 empty 或仍 pending，并且还有工具/规划预算，"
    "请调整 query、scope、kc_id、distribution 等参数或者改选工具后继续；不要重复完全相同的 name+arguments。"
    "若 visualization 为 empty 且 available_standard_kcs 非空，先从 get_learning_snapshot 的 weak_kc_ids、错题 kc_ids 或用户消息主题中选出与 available_standard_kcs 匹配的 kc_id，"
    "使用 scope=standard 和该 kc_id（或规范 distribution id，例如 student_t）重查一次，不能直接 finalize。"
    "若已有 get_learning_snapshot，推荐案例或可视化时优先使用错题 kc_ids、知识点名称与 available_standard_kcs 匹配。"
    "若确认资料不存在或工具失败，finalize 并在 reason_code 中说明，或 clarify 提出一个具体问题。"
    "clarify 必须提出具体问题且不得调用工具。不要输出隐藏推理。"
    "高歧义才澄清；能安全组合多个任务时再组合；不要为了展示工具而调用。"
    "若 signals.proactive_budget=allowed，才可在回答末尾推荐 1 个本轮资源；不得重复 last_suggested，不要自动打开资源。"
)


def planner_messages(request: PlanRequest) -> "list[dict[str, str]]":
    cards = [dict(card) for card in request.tool_contracts if isinstance(card, Mapping)]
    if request.available_tools:
        available = set(request.available_tools)
        cards = [card for card in cards if str(card.get("name") or "") in available]
    payload: "dict[str, Any]" = {
        "message": request.message,
        "history": [dict(item) for item in list(request.history)[-4:]],
        "page_context": compact_page_context(request.page_context),
        "rule_hints": [
            {"intent": item.intent, "confidence": item.confidence}
            for item in request.rule_hints[:MAX_INTENTS]
        ],
        "allowed_tools": cards,
        "task_plan": request.task_plan.prompt_payload(kc_id=infer_kc_id(request.message, request.page_context)),
        "remaining_tool_calls": max(0, int(request.remaining_tool_calls)),
    }
    if request.session_summary:
        payload["session_summary"] = dict(request.session_summary)
    if request.signals:
        payload["signals"] = dict(request.signals)
    if request.observations:
        payload["observations"] = dict(request.observations)
    if request.replan_reason:
        payload["replan"] = {
            "reason": str(request.replan_reason)[:80],
            "pending": request.task_plan.planner_pending(),
        }
    return [
        {"role": "system", "content": PLANNER_SYSTEM_PROMPT},
        {"role": "user", "content": json.dumps(payload, ensure_ascii=False)},
    ]


def planner_repair_messages(
    messages: Sequence[Mapping[str, str]],
    invalid_text: str,
    errors: Sequence[str],
) -> "list[dict[str, str]]":
    return [
        *[dict(item) for item in messages],
        {"role": "assistant", "content": str(invalid_text or "")[:4000]},
        {
            "role": "user",
            "content": json.dumps({
                "repair": True,
                "errors": [str(error)[:120] for error in errors[:8]],
                "instruction": "只返回修正后的单个 JSON 对象；只能使用 allowed_tools，不要删除已有 task_plan.goals。",
            }, ensure_ascii=False),
        },
    ]


def _call_signature(name: str, arguments: Mapping[str, Any]) -> str:
    return json.dumps(
        {"name": str(name), "arguments": dict(arguments)},
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )


def validate_decision(
    decision: PlannerDecision,
    *,
    task_plan: TaskPlan,
    registry: AgentToolRegistry,
    prior_attempts: "Sequence[GoalAttempt]" = (),
    remaining_tool_calls: int = MAX_TOOL_CALLS,
    kc_id: "str | None" = None,
) -> "list[str]":
    errors: "list[str]" = []
    if decision.intent not in INTENTS:
        errors.append("intent_not_allowed")
    if len(set(decision.secondary_intents)) != len(decision.secondary_intents):
        errors.append("secondary_intents_duplicate")
    if any(item not in INTENTS for item in decision.secondary_intents):
        errors.append("secondary_intent_not_allowed")
    if decision.intent in decision.secondary_intents:
        errors.append("primary_intent_repeated")
    if len([decision.intent, *decision.secondary_intents]) > MAX_INTENTS:
        errors.append("too_many_intents")
    if decision.action not in {"call_tools", "clarify", "finalize"}:
        errors.append("invalid_action")
    remaining = max(0, min(int(remaining_tool_calls), MAX_PLAN_TOOLS))
    if decision.action == "call_tools" and (not decision.tool_calls or len(decision.tool_calls) > remaining):
        errors.append("invalid_tool_call_count")
    if decision.action != "call_tools" and decision.tool_calls:
        errors.append("unexpected_tool_calls")
    if decision.action == "clarify" and not str(decision.clarification_question or "").strip():
        errors.append("clarification_question_missing")

    candidate_plan = merge_task_plan(task_plan, [decision.intent, *decision.secondary_intents])
    if decision.action == "finalize":
        if any(goal.status == "pending" for goal in candidate_plan.goals):
            errors.append("finalize_with_pending_goals")
    if decision.action == "call_tools" and remaining > 0:
        missing_requirements: "set[str]" = set()
        for goal in candidate_plan.goals:
            if goal.status != "pending":
                continue
            required = required_tools_for(goal.kind, kc_id=kc_id, warning=goal.warning)
            completed = {attempt.tool for attempt in goal.attempts if attempt.execution_status == "ok"}
            missing_requirements.update(tool for tool in required if tool not in completed)
        if missing_requirements:
            called = {call.name for call in decision.tool_calls}
            if len(missing_requirements) <= remaining:
                if not missing_requirements.issubset(called):
                    errors.append("missing_required_tool_for_pending_goal")
            elif not (called & missing_requirements):
                errors.append("missing_required_tool_for_pending_goal")

    prior_signatures = {
        _call_signature(attempt.tool, attempt.arguments)
        for attempt in prior_attempts
    }
    seen: "set[str]" = set()
    for call in decision.tool_calls:
        if registry.get(call.name) is None:
            errors.append("tool_not_found")
            continue
        spec = registry.get(call.name)
        if spec is None:
            errors.append("tool_not_found")
            continue
        try:
            spec.input_model.model_validate(call.arguments)
        except ValidationError:
            errors.append("invalid_tool_arguments")
        signature = _call_signature(call.name, call.arguments)
        if signature in seen:
            errors.append("duplicate_tool_call")
        if signature in prior_signatures:
            errors.append("duplicate_prior_tool_call")
        seen.add(signature)
    return list(dict.fromkeys(errors))


def is_trivial_social_turn(message: str, rule_hints: Sequence[IntentCandidate]) -> bool:
    """只放过很短的纯社交语句；任何 actionable 规则提示都进入统一规划循环。"""
    text = str(message or "").strip()
    if not text or len(text) > 40:
        return False
    if any(item.intent in ACTIONABLE_INTENTS or item.intent in {"unrelated", "clarification"} for item in rule_hints):
        return False
    return bool(rule_hints) and rule_hints[0].intent in {"greeting", "conversation"}


def fallback_clarification_decision(hints: Sequence[IntentCandidate]) -> PlannerDecision:
    labels = "、".join(INTENT_LABELS.get(item.intent, item.intent) for item in hints[:MAX_INTENTS])
    question = "请再具体说明你想先处理哪一项" + (f"：{labels}？" if labels else "课程问题？")
    return PlannerDecision(
        intent="clarification",
        action="clarify",
        clarification_question=question,
        reason_code="ambiguous_request",
    )


def decision_plan(task_plan: TaskPlan, decision: PlannerDecision) -> TaskPlan:
    return merge_task_plan(task_plan, [decision.intent, *decision.secondary_intents])


def task_summary(intents: Sequence[str], calls: Sequence[PlannerToolCall], message: str) -> str:
    labels: "list[str]" = []
    for intent in intents[:MAX_INTENTS]:
        if intent == "case" and any(call.name == "get_case" for call in calls):
            label = "查看案例详情"
        else:
            label = INTENT_LABELS.get(intent, intent)
        if label and label not in labels:
            labels.append(label)
    return "并".join(labels)[:160] or "处理当前问题"


def deterministic_calls(
    intents: Sequence[str],
    message: str,
    page_context: Mapping[str, Any],
) -> "list[PlannerToolCall]":
    calls: "list[PlannerToolCall]" = []
    seen: "set[str]" = set()
    kc_id = infer_kc_id(message, page_context)

    def add(name: str, arguments: Mapping[str, Any]) -> None:
        if len(calls) >= MAX_PLAN_TOOLS:
            return
        signature = _call_signature(name, arguments)
        if signature in seen:
            return
        seen.add(signature)
        calls.append(PlannerToolCall(name=name, arguments=dict(arguments)))

    for intent in [item for item in intents if item in ACTIONABLE_INTENTS]:
        if intent in {"learning_status", "learning_plan"}:
            add("get_learning_snapshot", {"limit": 3})
        if intent == "learning_plan" and (
            not kc_id or any(term in message for term in ("总览", "章节", "课程地图", "学习路径"))
        ):
            add("get_course_map", {"scope": "current" if kc_id else "all", **({"current_kc_id": kc_id} if kc_id else {})})
        if intent in {"course_question", "learning_plan", "checkpoint"}:
            if kc_id:
                add("get_course_context", {"kc_id": kc_id, "max_items": 5})
            add("search_course_evidence", {"query": message, "k": 3, **({"kc_ids": [kc_id]} if kc_id else {})})
        if intent == "case":
            add("query_case_catalog", {"scope": "teacher", "query": message, "limit": 3})
        if intent == "visualization":
            add("query_visualization_catalog", {"scope": "auto", "query": message, "limit": 3})
    return calls


def _observation_tools(observations: Mapping[str, Any]) -> "list[Mapping[str, Any]]":
    tools = observations.get("tools") if isinstance(observations, Mapping) else None
    return [item for item in tools or [] if isinstance(item, Mapping)]


def _case_detail_id(observations: Mapping[str, Any]) -> str:
    for entry in _observation_tools(observations):
        if entry.get("tool") != "query_case_catalog":
            continue
        data = entry.get("data") if isinstance(entry.get("data"), Mapping) else {}
        items = [item for item in data.get("items") or [] if isinstance(item, Mapping)]
        if len(items) == 1 and items[0].get("case_id"):
            return str(items[0]["case_id"])
    return ""


def _weak_visualization_kc(request: PlanRequest) -> str:
    available: "set[str]" = set()
    weak: "list[str]" = []
    for entry in _observation_tools(request.observations):
        tool = str(entry.get("tool") or "")
        data = entry.get("data") if isinstance(entry.get("data"), Mapping) else {}
        if tool == "query_visualization_catalog":
            available.update(str(item) for item in data.get("available_standard_kcs") or [] if item)
        if tool != "get_learning_snapshot":
            continue
        wrong = data.get("wrong_questions") if isinstance(data.get("wrong_questions"), Mapping) else {}
        for item in wrong.get("items") or []:
            if not isinstance(item, Mapping):
                continue
            weak.extend(str(kc) for kc in item.get("kc_ids") or [] if kc)
        mastery = data.get("mastery") if isinstance(data.get("mastery"), Mapping) else {}
        for item in mastery.get("topics") or []:
            if isinstance(item, Mapping) and item.get("topic"):
                weak.append(str(item["topic"]))
    message_kc = infer_kc_id(request.message, request.page_context)
    if message_kc:
        weak.append(message_kc)
    for kc in weak:
        if kc in available:
            return kc
    return ""


def _deterministic_retry_calls(request: PlanRequest) -> "list[PlannerToolCall]":
    calls: "list[PlannerToolCall]" = []
    seen: "set[str]" = set()
    prior = {_call_signature(attempt.tool, attempt.arguments) for attempt in request.task_plan.all_attempts()}

    def add(name: str, arguments: Mapping[str, Any]) -> None:
        if len(calls) >= min(MAX_PLAN_TOOLS, max(0, request.remaining_tool_calls)):
            return
        signature = _call_signature(name, arguments)
        if signature in seen or signature in prior:
            return
        seen.add(signature)
        calls.append(PlannerToolCall(name=name, arguments=dict(arguments)))

    completed = {
        attempt.tool for attempt in request.task_plan.all_attempts()
        if attempt.execution_status == "ok"
    }
    for goal in request.task_plan.goals:
        if goal.kind == "case" and goal.status == "pending" and goal.warning == "case_detail_pending":
            case_id = _case_detail_id(request.observations)
            if case_id:
                add("get_case", {"case_id": case_id})
        if goal.kind == "visualization" and goal.status == "empty":
            kc = _weak_visualization_kc(request)
            if kc:
                add("query_visualization_catalog", {"scope": "standard", "kc_id": kc, "limit": 3})

    pending_kinds = [goal.kind for goal in request.task_plan.goals if goal.status == "pending"]
    for call in deterministic_calls(pending_kinds, request.message, request.page_context):
        # 已经成功执行过的工具不再因为换了 limit/scope 而重复调用；只补缺失工具。
        if call.name in completed:
            continue
        add(call.name, call.arguments)
    return calls


def _decision_with_goals(
    task_plan: TaskPlan,
    hints: Sequence[IntentCandidate],
    *,
    action: str,
    calls: "list[PlannerToolCall]",
    reason_code: str,
    clarification_question: "str | None" = None,
) -> PlannerDecision:
    if task_plan.goals:
        kinds = [goal.kind for goal in task_plan.goals]
    else:
        kinds = [item.intent for item in hints if item.intent in ACTIONABLE_INTENTS]
    primary = kinds[0] if kinds else (hints[0].intent if hints else "clarification")
    secondary = kinds[1:MAX_INTENTS] if kinds else []
    return PlannerDecision(
        intent=primary,
        secondary_intents=secondary,
        action=action,
        tool_calls=calls,
        clarification_question=clarification_question,
        reason_code=reason_code,
    )


class DeterministicPlannerAdapter(PlannerAdapter):
    async def propose(
        self,
        request: PlanRequest,
        *,
        validate: "Callable[[PlannerDecision], list[str]]",
    ) -> PlannerOutcome:
        if request.task_plan.goals:
            calls = _deterministic_retry_calls(request)
            if calls:
                decision = _decision_with_goals(
                    request.task_plan, request.rule_hints,
                    action="call_tools", calls=calls, reason_code="deterministic_retry",
                )
            elif any(goal.status == "blocked" for goal in request.task_plan.goals):
                decision = fallback_clarification_decision(request.rule_hints)
            else:
                decision = _decision_with_goals(
                    request.task_plan, request.rule_hints,
                    action="finalize", calls=[], reason_code="deterministic_stop",
                )
        else:
            actionable = [
                item.intent for item in request.rule_hints if item.intent in ACTIONABLE_INTENTS
            ][:MAX_INTENTS]
            calls = deterministic_calls(actionable, request.message, request.page_context)
            if calls:
                decision = PlannerDecision(
                    intent=actionable[0],
                    secondary_intents=actionable[1:],
                    action="call_tools",
                    tool_calls=calls,
                    reason_code="deterministic_rule",
                )
            elif any(item.intent in {"greeting", "conversation", "unrelated"} for item in request.rule_hints):
                decision = PlannerDecision(
                    intent=request.rule_hints[0].intent,
                    action="finalize",
                    reason_code="deterministic_social_or_boundary",
                )
            else:
                decision = fallback_clarification_decision(request.rule_hints)
        errors = validate(decision)
        if errors:
            return PlannerOutcome(decision=decision, status="fallback_strict", errors=tuple(errors))
        return PlannerOutcome(decision=decision, status="deterministic")


class ModelPlannerAdapter(PlannerAdapter):
    def __init__(
        self,
        model_text: "Callable[[list[dict[str, str]]], Awaitable[tuple[str | None, str | None]]]",
        *,
        max_calls: int = MAX_PLANNER_MODEL_CALLS,
    ) -> None:
        self.model_text = model_text
        self.max_calls = max(1, int(max_calls))

    async def propose(
        self,
        request: PlanRequest,
        *,
        validate: "Callable[[PlannerDecision], list[str]]",
    ) -> PlannerOutcome:
        messages = planner_messages(request)
        allowed_calls = max(0, min(self.max_calls, int(request.remaining_planner_calls)))
        calls_used = 0
        errors: "list[str]" = []
        for attempt in range(allowed_calls):
            text, model_error = await self.model_text(messages)
            calls_used += 1
            if not text:
                errors = [model_error or "planner_unavailable"]
                break
            raw = parse_json_object(text)
            parsed: "PlannerDecision | None" = None
            if raw is None:
                errors = ["invalid_plan_json"]
            else:
                try:
                    parsed = PlannerDecision.model_validate(raw)
                except Exception:
                    errors = ["invalid_plan_contract"]
            if parsed is not None:
                errors = validate(parsed)
                if not errors:
                    return PlannerOutcome(
                        decision=parsed,
                        status="repaired" if attempt > 0 else "ok",
                        model_calls_used=calls_used,
                    )
            if attempt + 1 < allowed_calls:
                messages = planner_repair_messages(messages, text, errors)
        return PlannerOutcome(decision=None, status="invalid", errors=tuple(errors), model_calls_used=calls_used)


__all__ = [
    "DeterministicPlannerAdapter",
    "ModelPlannerAdapter",
    "PlanRequest",
    "PlannerAdapter",
    "PlannerDecision",
    "PlannerOutcome",
    "PlannerToolCall",
    "decision_plan",
    "deterministic_calls",
    "fallback_clarification_decision",
    "is_trivial_social_turn",
    "parse_json_object",
    "planner_messages",
    "planner_repair_messages",
    "task_summary",
    "validate_decision",
]
