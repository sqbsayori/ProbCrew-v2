"""B6.5 固定规划评测与预算边界。"""
from __future__ import annotations

import json

import pytest

from app.core.config import load_settings
from app.graph.agent_tools import build_agent_tool_registry
from app.graph.assistant_planning import (
    MAX_OBSERVATION_CHARS,
    PlannerDecision,
    PlannerToolCall,
    allowed_tool_names,
    continuation_calls,
    conversation_signals,
    detect_intent_candidates,
    direct_decision,
    intent_names,
    merge_observations,
    pending_intents,
    planner_messages,
    requires_model_planner,
    task_summary,
    validate_decision,
)

PAGE = {"route": "#/assistant", "kc_id": "kc_bayes_formula"}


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
def test_fixed_intent_eval_set(message, expected_primary, required_intents):
    candidates = detect_intent_candidates(message, PAGE)
    assert candidates[0].intent == expected_primary
    assert required_intents <= set(intent_names(candidates))
    assert len(candidates) <= 3
    assert len({item.intent for item in candidates}) == len(candidates)


def test_high_confidence_mixed_plan_uses_rule_union_without_planner():
    candidates = detect_intent_candidates("泊松分布可视化并查看我的薄弱点", {"route": "#/assistant"})
    assert not requires_model_planner(candidates, "guided")
    decision = direct_decision(candidates, "泊松分布可视化并查看我的薄弱点", {"route": "#/assistant"})
    assert decision.action == "call_tools"
    assert [call.name for call in decision.tool_calls] == [
        "query_visualization_catalog",
        "get_learning_snapshot",
    ]
    assert decision.secondary_intents == ["learning_status"]


def test_guided_and_adaptive_expose_all_read_only_tools_while_strict_uses_candidates():
    registry = build_agent_tool_registry()
    candidates = detect_intent_candidates("看看我的错题", PAGE)
    guided = allowed_tool_names("guided", candidates, registry)
    adaptive = allowed_tool_names("adaptive", candidates, registry)
    strict = allowed_tool_names("strict", candidates, registry)
    assert set(guided) == set(registry.names())
    assert guided == adaptive
    assert strict == ["get_learning_snapshot"]


def test_planner_validation_rejects_outside_tools_bad_arguments_and_duplicates():
    registry = build_agent_tool_registry()
    candidates = detect_intent_candidates("看看我的错题", PAGE)
    outside = PlannerDecision(
        intent="learning_status",
        action="call_tools",
        tool_calls=[PlannerToolCall(name="search_course_evidence", arguments={"query": "x"})],
    )
    assert "tool_outside_candidates" in validate_decision(
        outside, candidates=candidates, allowed_tools=["get_learning_snapshot"], registry=registry
    )
    bad_args = PlannerDecision(
        intent="learning_status",
        action="call_tools",
        tool_calls=[PlannerToolCall(name="get_learning_snapshot", arguments={"limit": 99})],
    )
    assert "invalid_tool_arguments" in validate_decision(
        bad_args, candidates=candidates, allowed_tools=["get_learning_snapshot"], registry=registry
    )
    duplicate = PlannerDecision(
        intent="learning_status",
        action="call_tools",
        tool_calls=[
            PlannerToolCall(name="get_learning_snapshot", arguments={"limit": 3}),
            PlannerToolCall(name="get_learning_snapshot", arguments={"limit": 3}),
        ],
    )
    assert "duplicate_tool_call" in validate_decision(
        duplicate, candidates=candidates, allowed_tools=["get_learning_snapshot"], registry=registry
    )


def test_planner_prompt_uses_compact_capability_cards():
    candidates = detect_intent_candidates("泊松分布可视化并查看我的薄弱点", {"route": "#/assistant"})
    registry = build_agent_tool_registry()
    allowed = allowed_tool_names("guided", candidates, registry)
    messages = planner_messages(
        message="泊松分布可视化并查看我的薄弱点",
        history=[{"role": "user", "content": "之前的问题"}],
        page_context=PAGE,
        candidates=candidates,
        allowed_tools=allowed,
    )
    payload = json.loads(messages[1]["content"])
    assert all(card.get("purpose") and card.get("required") for card in payload["allowed_tools"])
    assert "input_schema" not in messages[1]["content"]
    assert "properties" not in messages[1]["content"]


def test_case_catalog_single_match_continues_to_detail():
    calls = continuation_calls(
        pending=["case"],
        message="打开贝叶斯案例看看详情",
        page_context=PAGE,
        tool_calls=[{"name": "query_case_catalog", "arguments": {"scope": "teacher"}, "status": "ok"}],
        catalog_results=[{"case_id": "case_bayes_screening", "title": "贝叶斯筛查"}],
    )
    assert [(call.name, call.arguments) for call in calls] == [
        ("get_case", {"case_id": "case_bayes_screening"})
    ]


def test_multi_match_case_catalog_does_not_guess_detail():
    calls = continuation_calls(
        pending=[],
        message="打开贝叶斯案例看看详情",
        page_context=PAGE,
        tool_calls=[{"name": "query_case_catalog", "arguments": {"scope": "teacher"}, "status": "ok"}],
        catalog_results=[{"case_id": "case_a"}, {"case_id": "case_b"}],
    )
    assert calls == []


def test_observation_merge_deduplicates_evidence_and_enforces_budget():
    hits = [
        {"cite_id": "cite_1", "title": "教材", "quote": "证据" * 120, "page_start": 1},
        {"cite_id": "cite_1", "title": "重复", "quote": "重复证据"},
        {"cite_id": "cite_2", "title": "教材二", "quote": "证据二"},
    ]
    records = [
        {"tool": "search_course_evidence", "status": "ok", "data": {"status": "ok", "hits": hits}, "summary": "检索到证据"},
        {"tool": "get_learning_snapshot", "status": "ok", "data": {"status": "ok", "total_attempts": 2, "mastery": {"topics": []}}, "summary": "读取学情"},
    ]
    merged = merge_observations(records, max_chars=600)
    encoded = json.dumps(merged, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    assert len(encoded) <= 600
    assert len({item["cite_id"] for item in merged["evidence"]}) == len(merged["evidence"])
    assert merged["truncated"] is True


def test_task_summary_is_deterministic_and_bounded():
    calls = [
        PlannerToolCall(name="query_visualization_catalog", arguments={"scope": "auto"}),
        PlannerToolCall(name="get_learning_snapshot", arguments={"limit": 3}),
    ]
    summary = task_summary(["visualization", "learning_status"], calls, "查可视化并看学情")
    assert summary == "查询可视化资源并读取学情"
    assert len(summary) <= 160


def test_planner_mode_config_defaults_and_rejects_invalid():
    assert load_settings({"ASSISTANT_MODE": "agent"}).assistant_planner_mode == "guided"
    assert load_settings({"ASSISTANT_PLANNER_MODE": "strict"}).assistant_planner_mode == "strict"
    with pytest.raises(ValueError):
        load_settings({"ASSISTANT_PLANNER_MODE": "unbounded"})

def test_pending_intents_requires_evidence_for_search_driven_intents() -> None:
    calls = [{"name": "search_course_evidence", "status": "ok", "arguments": {"query": "x"}}]
    assert pending_intents(["course_question"], calls, "解释公式", [], evidence_refs=[]) == ["course_question"]
    assert pending_intents(["checkpoint"], calls, "给我个小测验", [], evidence_refs=[]) == ["checkpoint"]
    assert pending_intents(["learning_plan"], calls, "复习计划", [], evidence_refs=[]) == ["learning_plan"]
    assert pending_intents(["course_question"], calls, "贝叶斯公式", [], evidence_refs=["cite_1"]) == []
    # 未提供 evidence_refs 时保持旧行为：只看工具是否执行成功。
    assert pending_intents(["course_question"], calls, "贝叶斯公式", []) == []
    viz_empty = [{
        "name": "query_visualization_catalog", "status": "ok",
        "arguments": {"scope": "auto"}, "result_count": 0,
    }]
    assert pending_intents(["visualization"], viz_empty, "推荐可视化", []) == ["visualization"]
    viz_hit = [{**viz_empty[0], "result_count": 1}]
    assert pending_intents(["visualization"], viz_hit, "推荐可视化", []) == []
    # 旧调用方未记录 result_count 时保持“已执行即完成”的兼容行为。
    viz_legacy = [{"name": "query_visualization_catalog", "status": "ok", "arguments": {"scope": "auto"}}]
    assert pending_intents(["visualization"], viz_legacy, "推荐可视化", []) == []

    # learning_plan 只要求检索工具执行过，不要求一定命中证据（通用复习计划可无具体概念）。
    calls_with_snapshot = [*calls, {"name": "get_learning_snapshot", "status": "ok", "arguments": {"limit": 3}}]
    assert pending_intents(["learning_plan"], calls_with_snapshot, "复习计划", [], evidence_refs=[]) == []
    assert pending_intents(["course_question"], calls_with_snapshot, "贝叶斯公式", [], evidence_refs=[]) == ["course_question"]


def test_planner_messages_include_replan_context() -> None:
    candidates = detect_intent_candidates("贝叶斯公式解决什么问题", PAGE)
    registry = build_agent_tool_registry()
    allowed = allowed_tool_names("guided", candidates, registry)
    messages = planner_messages(
        message="贝叶斯公式解决什么问题", history=[], page_context=PAGE, candidates=candidates,
        allowed_tools=allowed, observation_context={"tools": [], "truncated": False},
        replan_context={"reason": "model_continuation", "pending": ["未完成：课程问题"]},
    )
    payload = json.loads(messages[1]["content"])
    assert payload["replan"]["pending"] == ["未完成：课程问题"]
    assert payload["observations"]["truncated"] is False
    assert "replan" in messages[0]["content"]


def test_detect_intent_candidates_covers_identity_farewell_and_colloquial_hints() -> None:
    page = {"route": "#/assistant"}
    assert detect_intent_candidates("你是谁", page)[0].intent == "conversation"
    assert detect_intent_candidates("介绍一下你自己", page)[0].intent == "conversation"
    assert detect_intent_candidates("你能做什么", page)[0].intent == "conversation"
    assert detect_intent_candidates("再见", page)[0].intent == "conversation"

    colloquial_mixed = intent_names(detect_intent_candidates("我最近概率老是丢分，帮我看看哪不行，再找点能练的", page))
    assert "learning_status" in colloquial_mixed and "checkpoint" in colloquial_mixed
    draw = intent_names(detect_intent_candidates("先把错题捞出来看看，再给我整个泊松的图", page))
    assert "learning_status" in draw and "visualization" in draw
    course_map = intent_names(detect_intent_candidates("最近学到哪都忘了，看看课程地图，顺便给我点练习", page))
    assert "learning_plan" in course_map and "checkpoint" in course_map
    assert detect_intent_candidates("那个画图的东西在哪看", page)[0].intent == "visualization"
    assert detect_intent_candidates("我想知道自己离及格还差多少", page)[0].intent == "learning_status"


def test_concept_diagnosis_combines_learning_status_and_course_question() -> None:
    page = {"route": "#/assistant"}
    message = "我做题老是漏掉样本空间，帮我看看问题在哪"
    candidates = detect_intent_candidates(message, page)
    assert intent_names(candidates) == ["learning_status", "course_question"]
    assert not requires_model_planner(candidates, "guided")
    decision = direct_decision(candidates, message, page)
    assert [call.name for call in decision.tool_calls] == [
        "get_learning_snapshot",
        "search_course_evidence",
    ]

    # 泛化困惑词 + 案例/进度请求不应被硬判为 course_question。
    assert "course_question" not in intent_names(
        detect_intent_candidates("切比雪夫那玩意儿不懂，有案例吗，再看看我的进度", page)
    )


def test_validate_decision_allows_model_intent_outside_rule_candidates() -> None:
    registry = build_agent_tool_registry()
    candidates = detect_intent_candidates("看看我的错题", PAGE)  # 规则只给出 learning_status
    decision = PlannerDecision(
        intent="visualization",
        secondary_intents=["learning_status"],
        action="call_tools",
        tool_calls=[PlannerToolCall(
            name="query_visualization_catalog", arguments={"scope": "auto", "query": "泊松", "limit": 3}
        )],
    )
    assert validate_decision(
        decision, candidates=candidates, allowed_tools=list(registry.names()), registry=registry
    ) == []
    bad_secondary = PlannerDecision(intent="visualization", secondary_intents=["not_an_intent"], action="finalize")
    assert "secondary_intent_not_allowed" in validate_decision(
        bad_secondary, candidates=candidates, allowed_tools=list(registry.names()), registry=registry
    )


def test_validate_decision_rejects_actionable_finalize_without_required_tools() -> None:
    registry = build_agent_tool_registry()
    candidates = detect_intent_candidates("贝叶斯公式解决什么问题", PAGE)
    allowed = list(registry.names())
    decision = PlannerDecision(intent="course_question", action="finalize", tool_calls=[])
    assert "finalize_without_tool_for_actionable_intent" in validate_decision(
        decision, candidates=candidates, allowed_tools=allowed, registry=registry,
        completed_tools=set(), evidence_refs=[],
    )
    # 检索执行过但零命中（evidence_refs 空）仍视为未完成
    assert "finalize_without_tool_for_actionable_intent" in validate_decision(
        decision, candidates=candidates, allowed_tools=allowed, registry=registry,
        completed_tools={"search_course_evidence"}, evidence_refs=[],
    )
    assert validate_decision(
        decision, candidates=candidates, allowed_tools=allowed, registry=registry,
        completed_tools={"search_course_evidence"}, evidence_refs=["cite_1"],
    ) == []


def test_validate_decision_allows_clarify_and_rejects_repeated_prior_call() -> None:
    registry = build_agent_tool_registry()
    candidates = detect_intent_candidates("贝叶斯公式解决什么问题", PAGE)
    allowed = list(registry.names())
    clarify = PlannerDecision(intent="course_question", action="clarify", clarification_question="你想了解哪个公式？")
    assert validate_decision(clarify, candidates=candidates, allowed_tools=allowed, registry=registry) == []
    repeat = PlannerDecision(
        intent="course_question",
        action="call_tools",
        tool_calls=[PlannerToolCall(name="search_course_evidence", arguments={"query": "贝叶斯公式", "k": 3})],
    )
    executed = [{"name": "search_course_evidence", "arguments": {"query": "贝叶斯公式", "k": 3}}]
    assert "duplicate_prior_tool_call" in validate_decision(
        repeat, candidates=candidates, allowed_tools=allowed, registry=registry, executed_calls=executed
    )


def test_conversation_signals_detect_repeat_confusion_and_cooldown() -> None:
    history = [
        {"role": "user", "content": "贝叶斯公式怎么理解"},
        {"role": "assistant", "content": "……"},
        {"role": "user", "content": "贝叶斯公式我还是不懂"},
    ]
    signals = conversation_signals(
        message="贝叶斯公式我还是不懂", history=history, summary={}, page_context={"route": "#/assistant"},
    )
    assert signals["focus_kcs"] == ["kc_bayes_formula"]
    assert signals["repeat_same_kc_4turns"] == 2
    assert signals["confusion"] is True
    assert signals["proactive_budget"] == "allowed"
    assert signals["last_suggested"] == []

    cooled = conversation_signals(
        message="贝叶斯公式我还是不懂", history=history,
        summary={"last_proactive_turn": 2, "resource_ids": ["case_bayes_screening"]},
        page_context={"route": "#/assistant"},
    )
    assert cooled["proactive_budget"] == "cooldown"
    assert cooled["last_suggested"] == ["case_bayes_screening"]

    plain = conversation_signals(
        message="贝叶斯公式有什么应用", history=[{"role": "user", "content": "贝叶斯公式有什么应用"}],
        summary={}, page_context={"route": "#/assistant"},
    )
    assert plain["proactive_budget"] == "off"

    page_focus = conversation_signals(
        message="这个公式怎么理解", history=[{"role": "user", "content": "这个公式怎么理解"}],
        summary={}, page_context={"route": "#/assistant", "kc_id": "kc_bayes_formula"},
    )
    assert page_focus["focus_kcs"][0] == "kc_bayes_formula"


def test_planner_messages_include_signals_payload() -> None:
    candidates = detect_intent_candidates("贝叶斯公式我还是不懂", PAGE)
    registry = build_agent_tool_registry()
    allowed = allowed_tool_names("guided", candidates, registry)
    signals = {"focus_kcs": ["kc_bayes_formula"], "repeat_same_kc_4turns": 2, "confusion": True,
               "last_suggested": [], "proactive_budget": "allowed"}
    messages = planner_messages(
        message="贝叶斯公式我还是不懂", history=[], page_context=PAGE, candidates=candidates,
        allowed_tools=allowed, signals=signals,
    )
    payload = json.loads(messages[1]["content"])
    assert payload["signals"] == signals
    assert "proactive_budget" in messages[0]["content"]


def test_validate_decision_rejects_dropping_pending_intent_on_replan_but_allows_clarify() -> None:
    registry = build_agent_tool_registry()
    candidates = detect_intent_candidates("解释公式并准备测验", PAGE)
    allowed = list(registry.names())
    decision = PlannerDecision(
        intent="course_question",
        secondary_intents=[],
        action="call_tools",
        tool_calls=[PlannerToolCall(name="search_course_evidence", arguments={"query": "贝叶斯公式", "k": 3})],
    )
    errors = validate_decision(
        decision, candidates=candidates, allowed_tools=allowed, registry=registry,
        required_intents=["course_question", "checkpoint"],
    )
    assert "dropped_pending_intent" in errors
    clarify = PlannerDecision(
        intent="clarification", action="clarify", clarification_question="你想先准备哪一部分的测验？"
    )
    assert validate_decision(
        clarify, candidates=candidates, allowed_tools=allowed, registry=registry,
        required_intents=["course_question", "checkpoint"],
    ) == []

