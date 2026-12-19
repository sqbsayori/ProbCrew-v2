"""Agent 统一 TaskPlan、GoalPolicy 与 Planner Adapter 回归。"""
from __future__ import annotations

import asyncio
import json

import pytest
from pydantic import ValidationError

from app.core.config import load_settings
from app.graph.agent_tools import build_agent_tool_registry
from app.graph.agent_tools.learning import VisualizationCatalogInput
from app.graph.assistant_planner import (
    DeterministicPlannerAdapter,
    ModelPlannerAdapter,
    PlanRequest,
    PlannerDecision,
    PlannerToolCall,
    decision_plan,
    is_trivial_social_turn,
    planner_messages,
    task_summary,
    validate_decision,
)
from app.graph.assistant_planning import (
    conversation_signals,
    detect_intent_candidates,
    infer_kc_id,
    intent_names,
    merge_observations,
)
from app.tools.agent import compact_json_schema
from app.graph.assistant_task import (
    MAX_REPLANS,
    GoalAttempt,
    TaskGoal,
    TaskPlan,
    ToolObservation,
    evaluate_task_plan,
    merge_task_plan,
    should_plan_again,
)

PAGE = {"route": "#/assistant", "kc_id": "kc_bayes_formula"}


@pytest.fixture()
def registry():
    return build_agent_tool_registry(audit_sink=lambda *args, **kwargs: None)


@pytest.mark.parametrize(
    "message, expected_primary, required_intents",
    [
        ("贝叶斯公式解决什么问题", "course_question", {"course_question"}),
        ("全概率公式和贝叶斯公式有什么区别", "course_question", {"course_question"}),
        ("条件概率的定义是什么", "course_question", {"course_question"}),
        ("泊松分布的期望怎么算", "course_question", {"course_question"}),
        ("中心极限定理为什么成立", "course_question", {"course_question"}),
        ("我目前哪里薄弱", "learning_status", {"learning_status"}),
        ("看看我的错题和进度", "learning_status", {"learning_status"}),
        ("我的掌握度怎么样", "learning_status", {"learning_status"}),
        ("帮我安排两周复习计划", "learning_plan", {"learning_plan"}),
        ("制定一个学习路径", "learning_plan", {"learning_plan"}),
        ("复习贝叶斯公式并看看缺什么", "learning_plan", {"learning_plan", "course_question", "learning_status"}),
        ("泊松分布有哪些可视化资源", "visualization", {"visualization"}),
        ("给我一个分布图", "visualization", {"visualization"}),
        ("贝叶斯公式有哪些案例", "case", {"case"}),
        ("打开贝叶斯案例看看详情", "case", {"case"}),
        ("我想做一道贝叶斯检查题", "checkpoint", {"checkpoint"}),
        ("给我一个小测验", "checkpoint", {"checkpoint"}),
        ("你好", "greeting", {"greeting"}),
        ("hello", "greeting", {"greeting"}),
        ("今天天气怎么样", "conversation", {"conversation"}),
        ("随便聊聊", "conversation", {"conversation"}),
        ("泊松分布可视化并查看我的薄弱点", "visualization", {"visualization", "learning_status"}),
        ("先看错题再推荐可视化", "learning_status", {"learning_status", "visualization"}),
        ("查找案例并显示可视化", "case", {"case", "visualization"}),
        ("解释公式并准备测验", "course_question", {"course_question", "checkpoint"}),
        ("复习时先看学情再找证据", "learning_plan", {"learning_plan", "course_question", "learning_status"}),
        ("打开案例并解释公式", "case", {"case", "course_question"}),
        ("贝叶斯公式可视化", "visualization", {"visualization"}),
        ("全概率公式案例", "case", {"case"}),
        ("学情和错题给我看看", "learning_status", {"learning_status"}),
        ("我做题老是漏掉样本空间，帮我看看问题在哪", "learning_status", {"learning_status", "course_question"}),
    ],
)
def test_fixed_intent_hints(message, expected_primary, required_intents):
    candidates = detect_intent_candidates(message, PAGE)
    assert candidates[0].intent == expected_primary
    assert required_intents <= set(intent_names(candidates))
    assert len(candidates) <= 3
    assert len({item.intent for item in candidates}) == len(candidates)


def _obs(tool, *, status="ok", count=None, refs=(), call_id=None, arguments=None):
    return ToolObservation(
        call_id=call_id or f"{tool}-{status}-{count}",
        tool=tool,
        arguments=arguments or {},
        execution_status=status,
        result_count=count,
        evidence_refs=tuple(refs),
    )


def _request(message, *, plan=None, observations=None, hints=None, registry=None, signals=None, page_context=None):
    tool_registry = registry or build_agent_tool_registry()
    return PlanRequest(
        message=message,
        history=[],
        page_context=page_context or PAGE,
        rule_hints=hints if hints is not None else detect_intent_candidates(message, PAGE),
        signals=signals or {},
        task_plan=plan or TaskPlan(),
        observations=observations or {},
        available_tools=tuple(tool_registry.names()),
        tool_contracts=tuple(tool_registry.contract_cards()),
        remaining_tool_calls=3,
        remaining_planner_calls=2,
    )


def test_goal_policy_maps_search_and_visualization_results() -> None:
    plan = merge_task_plan(TaskPlan(), ["course_question", "visualization"])
    evaluated = evaluate_task_plan(
        plan,
        [
            _obs("search_course_evidence", count=0, call_id="c1"),
            _obs("query_visualization_catalog", count=0, call_id="c2"),
        ],
        message="解释公式并推荐可视化",
    )
    assert evaluated.goal_for("course_question").status == "empty"
    assert evaluated.goal_for("visualization").status == "empty"
    assert evaluated.missing() == []  # empty 不阻塞 compose
    assert evaluated.planner_pending() == ["未完成：检索课程依据", "未完成：查询可视化资源"]

    resolved = evaluate_task_plan(
        plan,
        [
            _obs("search_course_evidence", count=2, refs=("cite_1",), call_id="c3"),
            _obs("query_visualization_catalog", count=1, call_id="c4"),
        ],
        message="解释公式并推荐可视化",
    )
    assert resolved.goal_for("course_question").status == "satisfied"
    assert resolved.goal_for("visualization").status == "satisfied"
    assert resolved.goal_for("course_question").evidence_refs == ["cite_1"]
    assert resolved.missing() == []


def test_goal_policy_learning_status_and_learning_plan() -> None:
    status_plan = TaskPlan(goals=[TaskGoal(kind="learning_status")])
    evaluated = evaluate_task_plan(
        status_plan, [_obs("get_learning_snapshot", count=1, call_id="s1")], message="我的学情"
    )
    assert evaluated.goals[0].status == "satisfied"

    plan = TaskPlan(goals=[TaskGoal(kind="learning_plan")])
    with_snapshot = evaluate_task_plan(
        plan, [_obs("get_learning_snapshot", count=1, call_id="p1")], message="复习计划", kc_id="kc_bayes_formula"
    )
    assert with_snapshot.goals[0].status == "pending"  # 缺 search/context
    with_search = evaluate_task_plan(
        with_snapshot,
        [_obs("search_course_evidence", count=0, call_id="p2")],
        message="复习计划",
        kc_id="kc_bayes_formula",
    )
    assert with_search.goals[0].status == "pending"  # 缺 context
    complete = evaluate_task_plan(
        with_search,
        [_obs("get_course_context", count=1, call_id="p3")],
        message="复习计划",
        kc_id="kc_bayes_formula",
    )
    assert complete.goals[0].status == "satisfied"
    assert complete.goals[0].warning == "course_evidence_empty"


def test_goal_policy_case_detail_and_blocked_states() -> None:
    plan = TaskPlan(goals=[TaskGoal(kind="case")])
    with_catalog = evaluate_task_plan(
        plan, [_obs("query_case_catalog", count=1, call_id="case1")], message="打开案例看看详情"
    )
    assert with_catalog.goals[0].status == "pending"
    assert with_catalog.goals[0].warning == "case_detail_pending"
    with_detail = evaluate_task_plan(
        with_catalog, [_obs("get_case", count=1, call_id="case2")], message="打开案例看看详情"
    )
    assert with_detail.goals[0].status == "satisfied"

    ambiguous = evaluate_task_plan(
        plan, [_obs("query_case_catalog", count=2, call_id="case3")], message="打开案例看看详情"
    )
    assert ambiguous.goals[0].status == "blocked"
    assert ambiguous.goals[0].warning == "case_detail_ambiguous"

    blocked = evaluate_task_plan(
        TaskPlan(goals=[TaskGoal(kind="visualization")]),
        [_obs("query_visualization_catalog", status="failed", call_id="v1")],
        message="推荐可视化",
    )
    assert blocked.goals[0].status == "blocked"


def test_merge_task_plan_preserves_goals_and_caps_three() -> None:
    plan = merge_task_plan(TaskPlan(), ["course_question", "learning_status", "visualization"])
    merged = merge_task_plan(plan, ["case", "visualization"])
    assert [goal.kind for goal in merged.goals] == ["course_question", "learning_status", "visualization"]
    assert merged.goal_for("case") is None


def test_should_plan_again_requires_unresolved_goal_and_replan_budget() -> None:
    pending = TaskPlan(goals=[TaskGoal(kind="visualization")])
    assert should_plan_again(pending, {"replans_used": 0, "turns_used": 1}) is True
    assert should_plan_again(pending, {"replans_used": MAX_REPLANS, "turns_used": 1}) is False
    empty = TaskPlan(goals=[TaskGoal(kind="course_question", status="empty")])
    assert should_plan_again(empty, {"replans_used": 0, "turns_used": 1}) is True
    satisfied = TaskPlan(goals=[TaskGoal(kind="learning_status", status="satisfied")])
    assert should_plan_again(satisfied, {"replans_used": 0, "turns_used": 1}) is False


def test_trivial_social_turn_bypasses_planner_but_tool_requests_do_not() -> None:
    assert is_trivial_social_turn("你好", detect_intent_candidates("你好", PAGE)) is True
    assert is_trivial_social_turn("介绍一下你自己", detect_intent_candidates("介绍一下你自己", PAGE)) is True
    assert is_trivial_social_turn("先看错题再推荐可视化", detect_intent_candidates("先看错题再推荐可视化", PAGE)) is False


def test_deterministic_adapter_returns_plan_action_for_mixed_rule_hints() -> None:
    registry = build_agent_tool_registry()
    message = "泊松分布可视化并查看我的薄弱点"
    request = _request(message, registry=registry)
    outcome = asyncio.run(DeterministicPlannerAdapter().propose(request, validate=lambda _decision: []))
    assert outcome.decision is not None
    assert outcome.decision.action == "call_tools"
    assert [call.name for call in outcome.decision.tool_calls] == [
        "query_visualization_catalog",
        "get_learning_snapshot",
    ]
    assert outcome.decision.secondary_intents == ["learning_status"]


def test_model_adapter_uses_all_registered_tools_and_non_binding_rule_hints() -> None:
    registry = build_agent_tool_registry()
    request = _request("这个我还不太明白，帮帮我", registry=registry)
    messages = planner_messages(request)
    payload = json.loads(messages[1]["content"])
    assert {item["name"] for item in payload["allowed_tools"]} == set(registry.names())
    assert payload["rule_hints"]  # 规则只出现在 hints 字段

    async def fake_model(messages, **_kwargs):
        decision = {
            "intent": "case",
            "secondary_intents": [],
            "action": "call_tools",
            "tool_calls": [{"name": "query_case_catalog", "arguments": {"scope": "teacher", "query": "x", "limit": 3}}],
            "reason_code": "use_non_rule_tool",
        }
        return json.dumps(decision, ensure_ascii=False), None

    def validate(parsed):
        return validate_decision(
            parsed, task_plan=request.task_plan, registry=registry,
            prior_attempts=request.task_plan.all_attempts(), remaining_tool_calls=request.remaining_tool_calls,
        )

    outcome = asyncio.run(ModelPlannerAdapter(fake_model).propose(request, validate=validate))
    assert outcome.decision is not None
    assert outcome.decision.tool_calls[0].name == "query_case_catalog"
    assert outcome.model_calls_used == 1


def test_validate_decision_rejects_pending_finalize_duplicates_and_bad_args() -> None:
    registry = build_agent_tool_registry()
    finalize = PlannerDecision(intent="course_question", action="finalize")
    errors = validate_decision(finalize, task_plan=TaskPlan(), registry=registry)
    assert "finalize_with_pending_goals" in errors

    bad_args = PlannerDecision(
        intent="course_question",
        action="call_tools",
        tool_calls=[PlannerToolCall(name="search_course_evidence", arguments={"query": "贝叶斯", "k": 99})],
    )
    assert "invalid_tool_arguments" in validate_decision(bad_args, task_plan=TaskPlan(), registry=registry)

    prior = TaskPlan(goals=[TaskGoal(
        kind="course_question",
        attempts=[GoalAttempt(tool="search_course_evidence", arguments={"query": "贝叶斯", "k": 3})],
    )])
    duplicate = PlannerDecision(
        intent="course_question",
        action="call_tools",
        tool_calls=[PlannerToolCall(name="search_course_evidence", arguments={"query": "贝叶斯", "k": 3})],
    )
    assert "duplicate_prior_tool_call" in validate_decision(
        duplicate, task_plan=prior, registry=registry, prior_attempts=prior.all_attempts()
    )

    clarify = PlannerDecision(intent="clarification", action="clarify", clarification_question="你想问哪一个公式？")
    assert validate_decision(clarify, task_plan=prior, registry=registry) == []


def test_validate_decision_requires_missing_tool_when_replanning_pending_goal() -> None:
    registry = build_agent_tool_registry()
    plan = TaskPlan(goals=[TaskGoal(
        kind="learning_plan",
        status="pending",
        attempts=[
            GoalAttempt(tool="get_learning_snapshot", execution_status="ok"),
            GoalAttempt(tool="get_course_map", execution_status="ok"),
        ],
    )])
    repeat_snapshot = PlannerDecision(
        intent="learning_plan",
        action="call_tools",
        tool_calls=[PlannerToolCall(name="get_learning_snapshot", arguments={"limit": 3})],
    )
    assert "missing_required_tool_for_pending_goal" in validate_decision(
        repeat_snapshot, task_plan=plan, registry=registry, prior_attempts=plan.all_attempts(), remaining_tool_calls=1
    )
    search = PlannerDecision(
        intent="learning_plan",
        action="call_tools",
        tool_calls=[PlannerToolCall(name="search_course_evidence", arguments={"query": "复习计划", "k": 3})],
    )
    assert validate_decision(
        search, task_plan=plan, registry=registry, prior_attempts=plan.all_attempts(), remaining_tool_calls=1
    ) == []


def test_deterministic_adapter_retries_visualization_by_weak_kc() -> None:
    plan = TaskPlan(goals=[TaskGoal(kind="visualization", status="empty")])
    observations = {
        "tools": [
            {
                "tool": "get_learning_snapshot",
                "data": {"wrong_questions": {"items": [{"kc_ids": ["kc_classical_probability", "kc_bayes_formula"]}]}},
            },
            {
                "tool": "query_visualization_catalog",
                "data": {"status": "empty", "available_standard_kcs": ["kc_bayes_formula"]},
            },
        ],
        "evidence": [],
        "truncated": False,
    }
    request = _request(
        "先看错题再推荐可视化", plan=plan, observations=observations,
        registry=build_agent_tool_registry(), hints=detect_intent_candidates("先看错题再推荐可视化", PAGE),
    )
    outcome = asyncio.run(DeterministicPlannerAdapter().propose(request, validate=lambda _decision: []))
    assert outcome.decision is not None
    assert outcome.decision.action == "call_tools"
    assert outcome.decision.tool_calls[0].arguments == {"scope": "standard", "kc_id": "kc_bayes_formula", "limit": 3}


def test_infer_kc_id_compacts_t_distribution_name() -> None:
    assert infer_kc_id("还有t分布的图", {"route": "#/assistant"}) == "kc_t_distribution"


def test_deterministic_adapter_retries_visualization_from_message_topic() -> None:
    plan = TaskPlan(goals=[TaskGoal(kind="visualization", status="empty")])
    observations = {
        "tools": [{
            "tool": "query_visualization_catalog",
            "data": {"status": "empty", "available_standard_kcs": ["kc_t_distribution"]},
        }],
        "evidence": [],
        "truncated": False,
    }
    message = "还有t分布的图"
    request = _request(
        message, plan=plan, observations=observations,
        registry=build_agent_tool_registry(), hints=detect_intent_candidates(message, {"route": "#/assistant"}),
        page_context={"route": "#/assistant"},
    )
    outcome = asyncio.run(DeterministicPlannerAdapter().propose(request, validate=lambda _decision: []))
    assert outcome.decision is not None
    assert outcome.decision.action == "call_tools"
    assert outcome.decision.tool_calls[0].name == "query_visualization_catalog"
    assert outcome.decision.tool_calls[0].arguments == {
        "scope": "standard", "kc_id": "kc_t_distribution", "limit": 3,
    }


def test_deterministic_adapter_retries_case_detail_from_catalog() -> None:
    plan = TaskPlan(goals=[TaskGoal(kind="case", status="pending", warning="case_detail_pending")])
    observations = {
        "tools": [{
            "tool": "query_case_catalog",
            "data": {"items": [{"case_id": "case_bayes_screening", "title": "贝叶斯公式"}]},
        }],
        "evidence": [],
        "truncated": False,
    }
    request = _request(
        "打开案例看看详情", plan=plan, observations=observations,
        registry=build_agent_tool_registry(), hints=detect_intent_candidates("打开案例看看详情", PAGE),
    )
    outcome = asyncio.run(DeterministicPlannerAdapter().propose(request, validate=lambda _decision: []))
    assert outcome.decision is not None
    assert outcome.decision.tool_calls[0].name == "get_case"
    assert outcome.decision.tool_calls[0].arguments == {"case_id": "case_bayes_screening"}


def test_deterministic_adapter_skips_completed_tools_and_fills_learning_plan_search() -> None:
    plan = TaskPlan(goals=[TaskGoal(
        kind="learning_plan",
        status="pending",
        attempts=[
            GoalAttempt(tool="get_learning_snapshot", execution_status="ok"),
            GoalAttempt(tool="get_course_map", execution_status="ok"),
        ],
    )])
    route_only = {"route": "#/assistant"}
    request = _request(
        "下周要考试了，给我点复习方向", plan=plan,
        registry=build_agent_tool_registry(),
        hints=detect_intent_candidates("下周要考试了，给我点复习方向", route_only),
        page_context=route_only,
    )
    payload = json.loads(planner_messages(request)[1]["content"])
    assert payload["task_plan"]["goals"][0]["missing_tools"] == ["search_course_evidence"]
    outcome = asyncio.run(DeterministicPlannerAdapter().propose(request, validate=lambda _decision: []))
    assert outcome.decision is not None
    assert [call.name for call in outcome.decision.tool_calls] == ["search_course_evidence"]


def test_tool_contract_exposes_distribution_enum_and_canonicalizes_aliases() -> None:
    registry = build_agent_tool_registry()
    card = registry.contract_card("query_visualization_catalog")
    assert card is not None
    assert card["input_schema"]["additionalProperties"] is False
    distribution = card["input_schema"]["properties"]["distribution"]
    assert distribution["enum"][0] == ""
    assert "student_t" in distribution["enum"]
    assert "t" not in distribution["enum"]
    assert card["output_schema"]["x-kind"] == "VisualizationCatalogResult"
    assert card["scope"] == "read_only"
    assert card["description"]
    assert compact_json_schema(VisualizationCatalogInput)["properties"]["distribution"] == distribution
    assert VisualizationCatalogInput(distribution="t").distribution == "student_t"
    with pytest.raises(ValidationError):
        VisualizationCatalogInput(distribution="not-a-real-distribution")

    request = _request("t分布有哪些可视化", registry=registry)
    payload = json.loads(planner_messages(request)[1]["content"])
    planner_card = next(item for item in payload["allowed_tools"] if item["name"] == "query_visualization_catalog")
    assert planner_card["input_schema"] == card["input_schema"]
    assert planner_card["output_schema"]["x-kind"] == "VisualizationCatalogResult"
    assert "input_schema 是参数权威" in planner_messages(request)[0]["content"]


def test_planner_messages_include_task_plan_replan_and_signals() -> None:
    plan = TaskPlan(goals=[TaskGoal(kind="visualization", status="empty")])
    request = _request(
        "先看错题再推荐可视化", plan=plan,
        signals={"focus_kcs": ["kc_bayes_formula"], "proactive_budget": "off"},
    )
    request = PlanRequest(**{**request.__dict__, "replan_reason": "observation_insufficient"})
    messages = planner_messages(request)
    payload = json.loads(messages[1]["content"])
    assert payload["replan"]["pending"] == ["未完成：查询可视化资源"]
    assert payload["task_plan"]["goals"][0]["status"] == "empty"
    assert payload["signals"]["focus_kcs"] == ["kc_bayes_formula"]
    assert "统一受控工具规划器" in messages[0]["content"]


def test_task_summary_and_conversation_signals() -> None:
    calls = [
        PlannerToolCall(name="query_visualization_catalog", arguments={"scope": "auto"}),
        PlannerToolCall(name="get_learning_snapshot", arguments={"limit": 3}),
    ]
    assert task_summary(["visualization", "learning_status"], calls, "查可视化并看学情") == "查询可视化资源并读取学情"

    history = [
        {"role": "user", "content": "贝叶斯公式怎么理解"},
        {"role": "assistant", "content": "……"},
        {"role": "user", "content": "贝叶斯公式我还是不懂"},
    ]
    signals = conversation_signals(
        message="贝叶斯公式我还是不懂", history=history, summary={}, page_context=PAGE,
    )
    assert signals["focus_kcs"] == ["kc_bayes_formula"]
    assert signals["repeat_same_kc_4turns"] == 2
    assert signals["confusion"] is True
    assert signals["proactive_budget"] == "allowed"
    cooled = conversation_signals(
        message="贝叶斯公式我还是不懂", history=history,
        summary={"last_proactive_turn": 2, "resource_ids": ["case_bayes_screening"]}, page_context=PAGE,
    )
    assert cooled["proactive_budget"] == "cooldown"


def test_planner_mode_config_defaults_and_rejects_adaptive() -> None:
    assert load_settings({"ASSISTANT_MODE": "agent"}).assistant_planner_mode == "guided"
    assert load_settings({"ASSISTANT_PLANNER_MODE": "strict"}).assistant_planner_mode == "strict"
    with pytest.raises(ValueError):
        load_settings({"ASSISTANT_PLANNER_MODE": "adaptive"})


def test_observation_merge_stays_bounded_and_keeps_visualization_coverage() -> None:
    merged = merge_observations([
        {"tool": "query_visualization_catalog", "status": "ok", "data": {
            "status": "empty", "personal_status": "personal_assets_disabled",
            "items": [], "available_standard_kcs": ["kc_bayes_formula"],
        }},
    ])
    data = merged["tools"][0]["data"]
    assert data["status"] == "empty"
    assert data["personal_status"] == "personal_assets_disabled"
    assert data["available_standard_kcs"] == ["kc_bayes_formula"]
