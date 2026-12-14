"""B6.7 上下文预算、摘要和会话持久化测试。"""
from __future__ import annotations

import json
import pytest

from app.core import db
from app.identity import users
from app.learning import store
from app.tools.endpoint import EndpointRejection, validate_endpoint
from app.graph.context_manager import (
    MAX_RECENT_MESSAGES,
    append_recent_messages,
    build_context_bundle,
    estimate_tokens,
    update_structured_summary,
)


def test_token_estimate_is_conservative_for_mixed_text():
    assert estimate_tokens("hello") >= 1
    assert estimate_tokens("你好世界") > estimate_tokens("abcd")
    assert estimate_tokens({"text": "你好 hello"}) > 0


def test_context_bundle_keeps_current_evidence_and_trims_old_history():
    history = [
        {"role": "user", "content": f"旧问题 {index} " + "内容" * 200}
        for index in range(20)
    ]
    observations = {"tools": [{"tool": "search_course_evidence", "status": "ok", "summary": "找到证据"}]}
    bundle = build_context_bundle(
        message="当前问题",
        page_context={"route": "#/assistant", "kc_id": "kc_bayes_formula"},
        history=history,
        summary={"goal": "复习贝叶斯", "topics": ["贝叶斯公式"], "unresolved": ["检查掌握度"]},
        observations=observations,
        context_window=4096,
    )
    assert bundle["context_usage"]["window_tokens"] == 4096
    assert bundle["context_usage"]["soft_budget_tokens"] <= 4096
    assert bundle["message"] == "当前问题"
    assert bundle["summary"]["goal"] == "复习贝叶斯"
    assert bundle["observations"] == observations
    assert len(bundle["history"]) < len(history)
    assert "old_history" in bundle["context_usage"]["omitted_sources"]


def test_recent_messages_are_trimmed_deterministically():
    messages = []
    for index in range(40):
        messages.append({"role": "user" if index % 2 == 0 else "assistant", "content": str(index)})
    result = append_recent_messages(messages, user_message="latest", assistant_message="answer")
    assert len(result) == MAX_RECENT_MESSAGES
    assert result[-2]["content"] == "latest"
    assert result[-1]["content"] == "answer"


def test_structured_summary_updates_without_storing_tool_raw_results():
    summary = update_structured_summary(
        {"goal": "复习贝叶斯", "preferences": ["喜欢例子"]},
        state={
            "intent": "learning_plan",
            "plan_summary": "读取学情并检索课程依据",
            "message": "复习贝叶斯",
            "answer": "先补条件概率。",
            "status": "ok",
            "missing": ["未完成：检查"],
            "page_context": {"kc_id": "kc_bayes_formula"},
            "evidence_refs": ["cite_1"],
            "resource_ids": ["case_bayes_screening"],
            "tool_summaries": [{"tool": "search_course_evidence"}],
        },
        model_summary="用户正在复习贝叶斯公式。",
    )
    assert summary["goal"] == "复习贝叶斯"
    assert "贝叶斯公式" in summary["topics"]
    assert summary["evidence_ids"] == ["cite_1"]
    assert summary["resource_ids"] == ["case_bayes_screening"]
    assert summary["summary_text"] == "用户正在复习贝叶斯公式。"
    assert "raw" not in json.dumps(summary, ensure_ascii=False)


def test_session_summary_persists_and_is_deleted_with_user_data(tmp_path):
    conn = db.initialize(tmp_path / "context.sqlite")
    try:
        users.create_user(
            conn,
            username="context01",
            password="pw-context",
            display_name="上下文测试",
            role="student",
            created_by="test",
        )
        user_id = conn.execute("SELECT user_id FROM student_user WHERE username='context01'").fetchone()["user_id"]
        store.save_assistant_session(
            conn,
            user_id=user_id,
            session_id="ses_context",
            summary={"goal": "复习贝叶斯"},
            recent_messages=[{"role": "user", "content": "你好"}],
            last_turn_id="turn_1",
        )
        loaded = store.load_assistant_session(conn, user_id=user_id, session_id="ses_context")
        assert loaded["summary"]["goal"] == "复习贝叶斯"
        assert loaded["recent_messages"][0]["content"] == "你好"
        assert store.count_user_rows(conn, user_id)["assistant_session"] == 1
        remaining = store.delete_user_data(conn, user_id)
        assert remaining["assistant_session"] == 0
    finally:
        conn.close()
def test_context_window_is_validated_without_entering_model_body():
    config = validate_endpoint({
        "provider": "custom",
        "model": "m",
        "base_url": "https://example.com/v1",
        "context_window": 131072,
    })
    assert config.context_window == 131072
    with pytest.raises(EndpointRejection):
        validate_endpoint({
            "provider": "custom",
            "model": "m",
            "base_url": "https://example.com/v1",
            "context_window": 100,
        })