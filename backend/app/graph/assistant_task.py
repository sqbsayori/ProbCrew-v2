"""Agent 编排的统一任务状态、目标判定和工具观察投影。

本模块是规划循环中“任务是否完成”的唯一来源；规则提示、工具调用和模型规划都
不再各自维护一套 pending/continuation 计数。
"""
from __future__ import annotations

from typing import Any, Literal, Mapping, Sequence

from pydantic import BaseModel, ConfigDict, Field

from app.tools.agent import ToolExecution

from app.graph.assistant_planning import (
    ACTIONABLE_INTENTS,
    INTENT_LABELS,
    MAX_INTENTS,
)

MAX_TOOL_CALLS = 3
MAX_REPLANS = 1
MAX_AGENT_TURNS = 6
MAX_PLANNER_MODEL_CALLS = 2
MAX_GOALS = MAX_INTENTS

GoalKind = Literal[
    "course_question",
    "learning_status",
    "learning_plan",
    "case",
    "visualization",
    "checkpoint",
]
GoalStatus = Literal["pending", "satisfied", "empty", "blocked"]
ExecutionStatus = Literal["ok", "failed", "rejected"]

GOAL_REQUIRED_TOOLS: "Mapping[str, tuple[str, ...]]" = {
    "course_question": ("search_course_evidence",),
    "learning_status": ("get_learning_snapshot",),
    "learning_plan": ("get_learning_snapshot", "search_course_evidence"),
    "case": ("query_case_catalog",),
    "visualization": ("query_visualization_catalog",),
    "checkpoint": ("search_course_evidence",),
}


def required_tools_for(kind: str, *, kc_id: "str | None" = None, warning: str = "") -> "list[str]":
    tools = list(GOAL_REQUIRED_TOOLS.get(kind, ()))
    if kind == "learning_plan" and kc_id:
        tools.append("get_course_context")
    if kind == "case" and warning == "case_detail_pending":
        tools.append("get_case")
    return list(dict.fromkeys(tools))


class GoalAttempt(BaseModel):
    model_config = ConfigDict(extra="forbid")

    call_id: str = Field(default="", max_length=128)
    tool: str = Field(max_length=64)
    arguments: dict[str, Any] = Field(default_factory=dict)
    execution_status: ExecutionStatus = "ok"
    result_count: "int | None" = None
    error_code: "str | None" = Field(default=None, max_length=64)


class TaskGoal(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: GoalKind
    status: GoalStatus = "pending"
    attempts: "list[GoalAttempt]" = Field(default_factory=list, max_length=20)
    evidence_refs: "list[str]" = Field(default_factory=list, max_length=30)
    warning: str = Field(default="", max_length=128)


class TaskPlan(BaseModel):
    model_config = ConfigDict(extra="forbid")

    goals: "list[TaskGoal]" = Field(default_factory=list, max_length=MAX_GOALS)

    def goal_for(self, kind: str) -> "TaskGoal | None":
        return next((goal for goal in self.goals if goal.kind == kind), None)

    def all_attempts(self) -> "list[GoalAttempt]":
        return [attempt for goal in self.goals for attempt in goal.attempts]

    def all_satisfied(self) -> bool:
        return bool(self.goals) and all(goal.status == "satisfied" for goal in self.goals)

    def _unresolved_labels(self, *, include_empty: bool) -> "list[str]":
        result: "list[str]" = []
        for goal in self.goals:
            if goal.status == "satisfied":
                continue
            if goal.status == "empty" and not include_empty:
                continue
            result.append(f"未完成：{INTENT_LABELS.get(goal.kind, goal.kind)}")
        return list(dict.fromkeys(result))[:20]

    def missing(self) -> "list[str]":
        # empty 表示工具已经跑过但没有结果，允许 compose 正常收口并在回答中说明，
        # 不应把整轮回答标成 partial；进入规划器时仍由 planner_pending 提示它。
        return self._unresolved_labels(include_empty=False)

    def planner_pending(self) -> "list[str]":
        return self._unresolved_labels(include_empty=True)

    def next_steps(self) -> "list[str]":
        result: "list[str]" = []
        for goal in self.goals:
            if goal.status == "empty":
                result.append(f"确认或补充{INTENT_LABELS.get(goal.kind, goal.kind)}所需信息")
            elif goal.status == "blocked":
                result.append(f"说明{INTENT_LABELS.get(goal.kind, goal.kind)}未完成的原因")
            elif goal.status == "pending":
                result.append(f"继续完成{INTENT_LABELS.get(goal.kind, goal.kind)}")
        return list(dict.fromkeys(result))[:5]

    def prompt_payload(self, *, kc_id: "str | None" = None) -> "dict[str, Any]":
        goals_payload = []
        for goal in self.goals:
            required = required_tools_for(goal.kind, kc_id=kc_id, warning=goal.warning)
            completed = {attempt.tool for attempt in goal.attempts if attempt.execution_status == "ok"}
            goals_payload.append({
                "kind": goal.kind,
                "status": goal.status,
                "required_tools": required,
                "missing_tools": [tool for tool in required if tool not in completed],
                "attempts": [
                    {
                        "tool": attempt.tool,
                        "arguments": attempt.arguments,
                        "execution_status": attempt.execution_status,
                        "result_count": attempt.result_count,
                        "error_code": attempt.error_code,
                    }
                    for attempt in goal.attempts[-5:]
                ],
                "evidence_refs": goal.evidence_refs[-5:],
                "warning": goal.warning,
            })
        return {
            "goals": goals_payload,
            "pending": self.planner_pending(),
        }


class ToolObservation(BaseModel):
    """工具执行后的统一观察元数据；不携带原始结果正文。"""

    model_config = ConfigDict(extra="forbid")

    call_id: str = Field(default="", max_length=128)
    tool: str = Field(max_length=64)
    arguments: dict[str, Any] = Field(default_factory=dict)
    execution_status: ExecutionStatus = "ok"
    data_status: str = Field(default="", max_length=64)
    result_count: "int | None" = None
    evidence_refs: "tuple[str, ...]" = ()
    error_code: "str | None" = Field(default=None, max_length=64)


def observation_from_execution(
    execution: ToolExecution,
    *,
    call_id: str,
    tool: str,
    arguments: Mapping[str, Any],
) -> ToolObservation:
    data = execution.observation.data if execution.observation is not None else None
    result_count: "int | None" = None
    data_status = ""
    if isinstance(data, Mapping):
        data_status = str(data.get("status") or "")
        if isinstance(data.get("hits"), list):
            result_count = len(data["hits"])
        elif isinstance(data.get("items"), list):
            result_count = len(data["items"])
        elif execution.status == "ok" and data:
            result_count = 1
    elif execution.status == "ok":
        result_count = 0
    evidence_refs = execution.observation.evidence_refs if execution.observation is not None else ()
    return ToolObservation(
        call_id=call_id,
        tool=tool,
        arguments=dict(arguments),
        execution_status=execution.status,
        data_status=data_status,
        result_count=result_count,
        evidence_refs=tuple(evidence_refs),
        error_code=execution.error_code,
    )


def merge_task_plan(plan: TaskPlan, intents: Sequence[str]) -> TaskPlan:
    """保留已有 goal，只追加新的 actionable goal；重规划不能删除任务。"""
    goals = [goal.model_copy(deep=True) for goal in plan.goals]
    existing = {goal.kind for goal in goals}
    for intent in intents:
        if intent in ACTIONABLE_INTENTS and intent not in existing and len(goals) < MAX_GOALS:
            goals.append(TaskGoal(kind=intent))  # type: ignore[arg-type]
            existing.add(intent)
    return TaskPlan(goals=goals)


def _attempts_for(goal: TaskGoal, tool: str) -> "list[GoalAttempt]":
    return [attempt for attempt in goal.attempts if attempt.tool == tool]


def _has_ok(goal: TaskGoal, tool: str) -> bool:
    return any(attempt.execution_status == "ok" for attempt in _attempts_for(goal, tool))


def _latest(goal: TaskGoal, tool: str) -> "GoalAttempt | None":
    attempts = _attempts_for(goal, tool)
    return attempts[-1] if attempts else None


def _result_count(goal: TaskGoal, tool: str) -> "int | None":
    latest = _latest(goal, tool)
    if latest is None:
        return None
    return latest.result_count


def _evaluate_goal(
    goal: TaskGoal,
    *,
    message: str,
    kc_id: "str | None",
) -> TaskGoal:
    result = goal.model_copy(deep=True)
    if result.kind in {"course_question", "checkpoint"}:
        search_attempts = _attempts_for(result, "search_course_evidence")
        if not search_attempts:
            result.status, result.warning = "pending", ""
        elif any(a.execution_status == "ok" and (a.result_count or 0) > 0 for a in search_attempts):
            result.status, result.warning = "satisfied", ""
        elif any(a.execution_status == "ok" for a in search_attempts):
            result.status, result.warning = "empty", "no_course_evidence"
        else:
            result.status = "blocked"
            result.warning = str((search_attempts[-1].error_code or "tool_failed"))[:128]
        return result

    if result.kind == "learning_status":
        snapshot_attempts = _attempts_for(result, "get_learning_snapshot")
        if not snapshot_attempts:
            result.status, result.warning = "pending", ""
        elif any(a.execution_status == "ok" for a in snapshot_attempts):
            result.status, result.warning = "satisfied", ""
        else:
            result.status = "blocked"
            result.warning = str((snapshot_attempts[-1].error_code or "tool_failed"))[:128]
        return result

    if result.kind == "learning_plan":
        required = ["get_learning_snapshot", "search_course_evidence"]
        if kc_id:
            required.append("get_course_context")
        missing = [tool for tool in required if not _has_ok(result, tool)]
        if not missing:
            result.status, result.warning = "satisfied", ""
            if _result_count(result, "search_course_evidence") == 0:
                result.warning = "course_evidence_empty"
        elif any(not _attempts_for(result, tool) for tool in missing):
            result.status, result.warning = "pending", ""
        else:
            result.status, result.warning = "blocked", "tool_failed"
        return result

    if result.kind == "case":
        catalog_attempts = _attempts_for(result, "query_case_catalog")
        if not catalog_attempts:
            result.status, result.warning = "pending", ""
            return result
        latest_catalog = catalog_attempts[-1]
        if latest_catalog.execution_status != "ok":
            result.status = "blocked"
            result.warning = str((latest_catalog.error_code or "tool_failed"))[:128]
            return result
        count = int(latest_catalog.result_count or 0)
        get_case_attempts = _attempts_for(result, "get_case")
        if any(a.execution_status == "ok" for a in get_case_attempts):
            result.status, result.warning = "satisfied", ""
        elif any(a.execution_status != "ok" for a in get_case_attempts):
            result.status, result.warning = "blocked", "case_detail_failed"
        elif count == 0:
            result.status, result.warning = "empty", "no_case_result"
        elif any(term in message for term in ("打开", "查看详情", "看看详情", "具体内容", "查看案例", "阅读案例")):
            if count > 1:
                result.status, result.warning = "blocked", "case_detail_ambiguous"
            elif count == 1:
                result.status, result.warning = "pending", "case_detail_pending"
            else:
                result.status, result.warning = "empty", "no_case_result"
        else:
            result.status, result.warning = "satisfied", ""
        return result

    if result.kind == "visualization":
        viz_attempts = _attempts_for(result, "query_visualization_catalog")
        if not viz_attempts:
            result.status, result.warning = "pending", ""
        elif any(a.execution_status == "ok" and (a.result_count or 0) > 0 for a in viz_attempts):
            result.status, result.warning = "satisfied", ""
        elif any(a.execution_status == "ok" for a in viz_attempts):
            result.status, result.warning = "empty", "no_standard_visualization_match"
        else:
            result.status = "blocked"
            result.warning = str((viz_attempts[-1].error_code or "tool_failed"))[:128]
        return result

    return result


def evaluate_task_plan(
    plan: TaskPlan,
    observations: Sequence[ToolObservation],
    *,
    message: str,
    kc_id: "str | None" = None,
) -> TaskPlan:
    """把工具观察合并进 TaskPlan，并统一更新每个 goal 的状态。"""
    goals = [goal.model_copy(deep=True) for goal in plan.goals]
    observed_tools = {
        "course_question": {"search_course_evidence", "get_course_context", "get_course_map"},
        "learning_status": {"get_learning_snapshot"},
        "learning_plan": {
            "get_learning_snapshot", "search_course_evidence", "get_course_context", "get_course_map",
        },
        "case": {"query_case_catalog", "get_case"},
        "visualization": {"query_visualization_catalog"},
        "checkpoint": {"search_course_evidence", "get_course_context", "get_course_map"},
    }
    for goal in goals:
        known = {
            (attempt.call_id, attempt.tool, str(sorted(attempt.arguments.items())))
            for attempt in goal.attempts
        }
        for observation in observations:
            if observation.tool not in observed_tools.get(goal.kind, set()):
                continue
            key = (
                observation.call_id,
                observation.tool,
                str(sorted(observation.arguments.items())),
            )
            if key in known:
                continue
            goal.attempts.append(GoalAttempt(
                call_id=observation.call_id,
                tool=observation.tool,
                arguments=dict(observation.arguments),
                execution_status=observation.execution_status,
                result_count=observation.result_count,
                error_code=observation.error_code,
            ))
            known.add(key)
            for ref in observation.evidence_refs:
                if ref and ref not in goal.evidence_refs:
                    goal.evidence_refs.append(ref)
    evaluated = [_evaluate_goal(goal, message=message, kc_id=kc_id) for goal in goals]
    return TaskPlan(goals=evaluated)


def should_plan_again(plan: TaskPlan, budget: Mapping[str, Any]) -> bool:
    """只要还有未满足 goal 且预算未耗尽，就把下一步交给统一规划器判断。"""
    if not plan.goals:
        return False
    if all(goal.status == "satisfied" for goal in plan.goals):
        return False
    if int(budget.get("replans_used") or 0) >= MAX_REPLANS:
        return False
    if int(budget.get("turns_used") or 0) >= MAX_AGENT_TURNS:
        return False
    # 工具预算耗尽时仍允许一次规划器收口，让模型基于 blocked/empty 观察
    # 选择 finalize 或 clarify；validate_decision 会禁止在剩余工具数为 0 时继续调工具。
    return True


__all__ = [
    "ExecutionStatus",
    "GoalAttempt",
    "GoalKind",
    "GoalStatus",
    "MAX_AGENT_TURNS",
    "MAX_GOALS",
    "MAX_PLANNER_MODEL_CALLS",
    "MAX_REPLANS",
    "MAX_TOOL_CALLS",
    "GOAL_REQUIRED_TOOLS",
    "required_tools_for",
    "TaskGoal",
    "TaskPlan",
    "ToolObservation",
    "evaluate_task_plan",
    "merge_task_plan",
    "observation_from_execution",
    "should_plan_again",
]
