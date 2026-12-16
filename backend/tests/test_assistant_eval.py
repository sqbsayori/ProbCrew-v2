"""D3-B Agent 模式分层测评集与运行器回归。"""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path

from app.graph.agent_tools import ENABLED_TOOL_NAMES

REPO_ROOT = Path(__file__).resolve().parents[2]


def _script():
    path = REPO_ROOT / "scripts" / "assistant_eval.py"
    spec = importlib.util.spec_from_file_location("assistant_eval_under_test", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _frame(event_type: str, **payload):
    return {"seq": 1, "type": event_type, "ts": 1.0, "payload": payload}


def test_suite_covers_all_five_categories_and_valid_tiers() -> None:
    script = _script()
    document = script.load_suite(script.DEFAULT_CASES)
    cases = document["cases"]
    assert document["suite"] == "assistant-agent-d3b"
    assert {case["category"] for case in cases} == set(script.CATEGORIES)
    for category in script.CATEGORIES:
        assert sum(1 for case in cases if case["category"] == category) >= 5
    tiers = {case["tier"] for case in cases}
    assert tiers <= {"contract", "target"}
    assert "contract" in tiers
    assert len({case["case_id"] for case in cases}) == len(cases)
    tool_names = set(ENABLED_TOOL_NAMES)
    for case in cases:
        assert set(case["rule"]["tools"]) <= tool_names
        assert set(case["live"].get("must_call_tools", [])) <= tool_names


def test_contract_cases_pass_current_rule_baseline() -> None:
    script = _script()
    document = script.load_suite(script.DEFAULT_CASES)
    contract_cases = [case for case in document["cases"] if case["tier"] == "contract"]
    assert contract_cases
    failures = []
    for case in contract_cases:
        result = script.evaluate_rule_case(case)
        if not result["passed"]:
            failures.append((case["case_id"], result["reasons"]))
    assert failures == []


def test_target_cases_only_represent_open_gaps() -> None:
    script = _script()
    document = script.load_suite(script.DEFAULT_CASES)
    target_cases = [case for case in document["cases"] if case["tier"] == "target"]
    stale = [case["case_id"] for case in target_cases if script.evaluate_rule_case(case)["passed"]]
    assert stale == [], "target 层通过后应把对应 case 升为 contract，避免测评集失真"


def test_offline_cli_reports_contract_pass_and_target_strictness(tmp_path: Path) -> None:
    script = _script()
    report = tmp_path / "report.json"
    assert script.main(["--json-out", str(report)]) == 0
    payload = json.loads(report.read_text(encoding="utf-8"))
    assert payload["mode"] == "offline"
    assert payload["summary"]["by_tier"]["contract"]["passed"] == payload["summary"]["by_tier"]["contract"]["total"]
    target = payload["summary"]["by_tier"].get("target", {"passed": 0, "total": 0})
    assert target["passed"] == 0
    assert payload["summary"]["visible_resource_cards"] == 0
    assert payload["summary"]["avg_tool_calls"] > 0
    assert "final_answer" not in report.read_text(encoding="utf-8")
    assert script.main(["--strict"]) == (1 if target["total"] else 0)


def test_summarize_frames_tracks_intents_tools_and_verification() -> None:
    script = _script()
    frames = [
        _frame("plan", intent="course_question", secondary_intents=["learning_status"], reason="rule", summary=""),
        _frame("plan", intent="course_question", secondary_intents=["learning_status"], reason="continuation", summary=""),
        _frame("tool.call", tool="search_course_evidence", call_id="call_1"),
        _frame("tool.result", tool="search_course_evidence", ok=True, call_id="call_1"),
        _frame("verification.report", ok=True, report={"passed": True}),
        _frame("node.delta", node="compose", text="回答"),
        _frame("done", status="ok", final_answer="回答", model_status="ok"),
    ]
    summary = script.summarize_frames(frames)
    assert summary["intents"] == ["course_question", "learning_status"]
    assert summary["tools"] == ["search_course_evidence"]
    assert summary["ok_tools"] == ["search_course_evidence"]
    assert summary["verification_ok"] is True
    assert summary["status"] == "ok"
    assert summary["answer_chars"] == 2


def test_live_grader_checks_tools_intents_and_verification(monkeypatch) -> None:
    script = _script()
    document = script.load_suite(script.DEFAULT_CASES)
    case = next(item for item in document["cases"] if item["case_id"] == "tool_01")
    settings = script.LiveSettings(
        base_url="http://127.0.0.1:8000",
        token="test-token",
        model_key="test-key",
        endpoint={"provider": "deepseek", "model": "deepseek-chat", "base_url": "https://api.deepseek.com/v1"},
        timeout=5.0,
    )
    good_frames = [
        _frame("plan", intent="course_question", secondary_intents=[], reason="rule", summary=""),
        _frame("tool.call", tool="search_course_evidence", call_id="call_1"),
        _frame("tool.result", tool="search_course_evidence", ok=True, call_id="call_1"),
        _frame("verification.report", ok=True, report={"passed": True}),
        _frame("node.delta", node="compose", text="贝叶斯公式用于由证据反推后验概率。"),
        _frame("done", status="ok", final_answer="贝叶斯公式用于由证据反推后验概率。", model_status="ok"),
    ]
    monkeypatch.setattr(script, "_stream_turn", lambda _settings, _body: (good_frames, 320.0, ""))
    passed = script.evaluate_live_case(case, settings)
    assert passed["passed"] is True
    assert passed["reasons"] == []

    broken_frames = [
        _frame("plan", intent="course_question", secondary_intents=[], reason="rule", summary=""),
        _frame("verification.report", ok=True, report={"passed": True}),
        _frame("done", status="ok", final_answer="回答", model_status="ok"),
    ]
    monkeypatch.setattr(script, "_stream_turn", lambda _settings, _body: (broken_frames, 120.0, ""))
    failed = script.evaluate_live_case(case, settings)
    assert failed["passed"] is False
    assert any("未调用工具" in reason for reason in failed["reasons"])
