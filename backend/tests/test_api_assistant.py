"""综合助手配置、Agent SSE、引用验证与模式切换用例。"""
from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from jsonschema import Draft7Validator
from referencing import Registry, Resource

from app.core import db
from app.core.logging import setup_logging
from app.identity import users
from app.main import app
from app.tools import ToolResult
from app.tools.agent import AgentToolRegistry, ToolPayload, ToolSpec
from pydantic import BaseModel, ConfigDict

REPO_ROOT = Path(__file__).resolve().parents[2]
CONTRACTS = REPO_ROOT / "contracts"
PASSWORD = "pw-123456"


def _registry() -> Registry:
    registry = Registry()
    for path in CONTRACTS.glob("*.schema.json"):
        document = json.loads(path.read_text(encoding="utf-8"))
        registry = registry.with_resource(document["$id"], Resource.from_contents(document))
    return registry


EVENT_SCHEMA = json.loads((CONTRACTS / "events.schema.json").read_text(encoding="utf-8"))
EVENT_VALIDATOR = Draft7Validator(EVENT_SCHEMA, registry=_registry())


class EmptyInput(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SnapshotInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    limit: int = 3


class ContextInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kc_id: str
    max_items: int = 5


class SearchInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    query: str
    k: int = 3
    kc_ids: "list[str]" = []


def _fake_registry() -> AgentToolRegistry:
    registry = AgentToolRegistry(audit_sink=lambda *args, **kwargs: None)

    def handler(_ctx, args):
        if isinstance(args, SearchInput):
            return ToolPayload(
                raw_result={"private": "raw-only"},
                model_view={
                    "status": "ok",
                    "hits": [{
                        "cite_id": "cite_1", "title": "课程证据",
                        "quote": "贝叶斯公式用于由证据反推后验概率。",
                        "page_start": 1, "page_end": 1,
                        "heading_path": ["第一章"],
                        "open_url": "/api/knowledge/documents/doc_demo/versions/ver_000000000001/file",
                    }],
                },
                evidence_refs=("cite_1",),
            )
        if isinstance(args, SnapshotInput):
            return ToolPayload({}, {"status": "ok", "total_attempts": 2, "mastery": {"topics": []}})
        return ToolPayload({}, {"status": "ok", "node": {"kc_id": args.kc_id}})

    registry.register(ToolSpec("get_learning_snapshot", SnapshotInput, handler, timeout_seconds=1))
    registry.register(ToolSpec("get_course_context", ContextInput, handler, timeout_seconds=1))
    registry.register(ToolSpec("search_course_evidence", SearchInput, handler, timeout_seconds=1))
    return registry


class FakeModel:
    def __init__(self, *, citation_id: str = "cite_1", answer: str = "先补条件概率与全概率公式，再复习贝叶斯公式。") -> None:
        self.calls: "list[list[dict[str, str]]]" = []
        self.citation_id = citation_id
        self.answer = answer

    def __call__(self, messages, **_kwargs):
        self.calls.append(list(messages))
        system = messages[0]["content"]
        if "工具规划器" in system:
            user = json.loads(messages[1]["content"])
            message = str(user.get("message") or "")
            if "区别" in message:
                tool_calls = [
                    {"name": "get_course_context", "arguments": {"kc_id": "kc_bayes_formula"}},
                    {"name": "search_course_evidence", "arguments": {"query": message, "k": 1}},
                ]
                intent = "course_question"
            else:
                tool_calls = [
                    {"name": "get_learning_snapshot", "arguments": {"limit": 3}},
                    {"name": "get_course_context", "arguments": {"kc_id": "kc_bayes_formula"}},
                    {"name": "search_course_evidence", "arguments": {"query": message, "k": 1}},
                ]
                intent = "learning_plan"
            payload = {"intent": intent, "action": "call_tools", "tool_calls": tool_calls, "reason": "测试规划"}
            return ToolResult(ok=True, value={"text": json.dumps(payload, ensure_ascii=False)})
        return ToolResult(ok=True, value={"text": self.answer})

    def stream(self, messages, *, on_delta=None, **_kwargs):
        self.calls.append(list(messages))
        if callable(on_delta):
            on_delta(self.answer)
        return ToolResult(ok=True, value={"text": self.answer})


@pytest.fixture()
def assistant_client(tmp_path, monkeypatch):
    monkeypatch.setenv("PROBCREW_DB_PATH", str(tmp_path / "assistant.sqlite"))
    monkeypatch.setenv("PROBCREW_LOG_DIR", str(tmp_path / "logs"))
    monkeypatch.setenv("PROBCREW_RAG_INDEX_PATH", str(tmp_path / "rag.sqlite"))
    monkeypatch.setenv("PROBCREW_RAG_MANIFESTS_DIR", str(tmp_path / "rag-manifests"))
    monkeypatch.setenv("PROBCREW_RAG_WORKER_ENABLED", "false")
    monkeypatch.setenv("ASSISTANT_MODE", "agent")
    import app.api.assistant as assistant_api
    import app.graph.assistant_graph as assistant_graph

    fake_model = FakeModel()
    monkeypatch.setattr(assistant_api, "build_agent_tool_registry", _fake_registry)
    monkeypatch.setattr(assistant_graph, "call_model", fake_model)
    monkeypatch.setattr(assistant_graph, "call_model_stream", fake_model.stream)
    setup_logging(Path(os.environ["PROBCREW_LOG_DIR"]))
    conn = db.initialize()
    try:
        users.create_user(conn, username="assistant_user", password=PASSWORD, display_name="助手用户", role="student", created_by="cli")
    finally:
        conn.close()
    with TestClient(app) as client:
        token = client.post("/api/auth/login", json={"username": "assistant_user", "password": PASSWORD}).json()["token"]
        yield client, {"Authorization": f"Bearer {token}", "X-Model-Key": "test-key"}, fake_model


def _frames(response_text: str) -> "list[dict[str, Any]]":
    result = []
    for line in response_text.splitlines():
        if not line.startswith("data: "):
            continue
        result.append(json.loads(line[6:]))
    return result


def _request(session_id: str = "ses_api") -> "dict[str, Any]":
    return {
        "contract_type": "assistant_turn_request",
        "session_id": session_id,
        "message": "我想两周内复习贝叶斯公式，先看看我目前缺什么。",
        "page_context": {"route": "#/assistant", "kc_id": "kc_bayes_formula"},
        "endpoint": {"provider": "deepseek", "model": "deepseek-chat", "base_url": "https://api.deepseek.com/v1"},
    }


def test_invalid_assistant_mode_is_rejected() -> None:
    from app.core.config import load_settings
    with pytest.raises(ValueError):
        load_settings({"ASSISTANT_MODE": "unknown"})


def test_config_and_legacy_mode_conflict(assistant_client, monkeypatch):
    client, headers, _ = assistant_client
    config = client.get("/api/assistant/config", headers=headers)
    assert config.status_code == 200 and config.json() == {"mode": "agent", "planner_mode": "guided"}
    monkeypatch.setenv("ASSISTANT_MODE", "legacy")
    assert client.get("/api/assistant/config", headers=headers).json() == {"mode": "legacy", "planner_mode": "guided"}
    response = client.post("/api/assistant/turn", headers=headers, json=_request())
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "conflict"


def test_agent_turn_streams_valid_events_and_artifacts(assistant_client):
    client, headers, _ = assistant_client
    response = client.post("/api/assistant/turn", headers=headers, json=_request())
    assert response.status_code == 200, response.text
    frames = _frames(response.text)
    for frame in frames:
        assert not list(EVENT_VALIDATOR.iter_errors(frame)), frame
    types = [frame["type"] for frame in frames]
    assert types[0] == "run.start"
    assert types[-1] == "done"
    assert "plan" in types
    assert types.count("tool.call") == 3
    assert "verification.report" in types
    assert "node.delta" in types
    assert any(frame["type"] == "artifact" and frame["payload"]["kind"] == "assistant_artifact" for frame in frames)
    plan = next(frame for frame in frames if frame["type"] == "plan")
    assert {step["node"] for step in plan["payload"]["steps"]} == {
        "get_learning_snapshot", "get_course_context", "search_course_evidence"
    }
    done = frames[-1]
    assert done["payload"]["status"] == "ok"
    usage = done["payload"]["context_usage"]
    assert usage["estimated"] is True
    assert usage["used_tokens"] <= usage["soft_budget_tokens"]
    assert usage["sources"]["current_message"] > 0
    assert done["payload"]["final_answer"]
    assert "raw-only" not in response.text
    conn = db.initialize()
    try:
        row = conn.execute("SELECT answer FROM student_qa_log WHERE qa_id=?", (done["payload"].get("run_id", ""),)).fetchone()
        if row is None:
            row = conn.execute("SELECT answer FROM student_qa_log ORDER BY created_at DESC LIMIT 1").fetchone()
        assert row is not None and row["answer"]
    finally:
        conn.close()


def test_unique_case_catalog_match_continues_to_case_detail(assistant_client, monkeypatch):
    client, headers, _ = assistant_client
    import app.api.assistant as assistant_api

    class CaseCatalogInput(BaseModel):
        model_config = ConfigDict(extra="forbid")
        scope: str = "teacher"
        query: str = ""
        limit: int = 5

    class CaseDetailInput(BaseModel):
        model_config = ConfigDict(extra="forbid")
        case_id: str

    def registry():
        result = AgentToolRegistry(audit_sink=lambda *args, **kwargs: None)

        def catalog(_ctx, _args):
            item = {"case_id": "case_bayes_screening", "title": "贝叶斯筛查", "summary": "案例摘要"}
            return ToolPayload({"items": [item]}, {"status": "ok", "scope": "teacher", "items": [item]})

        def detail(_ctx, args):
            model = {
                "case_id": args.case_id,
                "title": "贝叶斯筛查",
                "summary": "案例摘要",
                "concept_ids": ["kc_bayes_formula"],
                "step_titles": [{"step_id": "step_1", "title": "理解背景"}],
                "source_status": "teacher_curated",
            }
            return ToolPayload({"status": "ok", **model}, model)

        result.register(ToolSpec("query_case_catalog", CaseCatalogInput, catalog, timeout_seconds=1, requires_connection=True))
        result.register(ToolSpec("get_case", CaseDetailInput, detail, timeout_seconds=1, requires_connection=True))
        return result

    monkeypatch.setattr(assistant_api, "build_agent_tool_registry", registry)
    body = _request("ses_case_detail")
    body["message"] = "打开贝叶斯案例看看详情"
    body["page_context"] = {"route": "#/assistant", "kc_id": "kc_bayes_formula"}
    response = client.post("/api/assistant/turn", headers=headers, json=body)
    assert response.status_code == 200, response.text
    frames = _frames(response.text)
    assert [frame["payload"]["tool"] for frame in frames if frame["type"] == "tool.call"] == [
        "query_case_catalog", "get_case",
    ]
    assert sum(frame["type"] == "plan" for frame in frames) == 2
    artifacts = [
        frame["payload"]["payload"] for frame in frames
        if frame["type"] == "artifact" and frame["payload"]["kind"] == "assistant_artifact"
    ]
    assert {artifact["artifact_kind"] for artifact in artifacts} == {"tool_result", "case"}
    assert frames[-1]["payload"]["status"] == "ok"

def test_colloquial_follow_up_is_not_rejected_as_out_of_course(assistant_client):
    client, headers, _ = assistant_client
    body = _request("ses_conversation")
    body["message"] = "今天有点累，随便聊聊"
    response = client.post("/api/assistant/turn", headers=headers, json=body)
    assert response.status_code == 200, response.text
    frames = _frames(response.text)
    plan = next(frame for frame in frames if frame["type"] == "plan")
    assert plan["payload"]["intent"] == "conversation"
    assert not any(frame["type"] == "tool.call" for frame in frames)
    assert frames[-1]["type"] == "done"
    assert frames[-1]["payload"]["status"] == "ok"

def test_session_summary_and_recent_messages_are_persisted(assistant_client):
    client, headers, _ = assistant_client
    response = client.post("/api/assistant/turn", headers=headers, json=_request("ses_persist"))
    assert response.status_code == 200
    conn = db.initialize()
    try:
        row = conn.execute(
            "SELECT summary_json, recent_messages_json, last_turn_id FROM student_assistant_session"
            " WHERE session_id='ses_persist' ORDER BY updated_at DESC LIMIT 1"
        ).fetchone()
        assert row is not None
        summary = json.loads(row["summary_json"])
        messages = json.loads(row["recent_messages_json"])
        assert summary["summary_version"] == 1
        assert any(item.get("role") == "user" for item in messages)
        assert any(item.get("role") == "assistant" for item in messages)
        assert row["last_turn_id"].startswith("turn_")
    finally:
        conn.close()

def test_followup_uses_session_history_and_new_tool_plan(assistant_client):
    client, headers, fake_model = assistant_client
    first = client.post("/api/assistant/turn", headers=headers, json=_request("ses_follow"))
    assert first.status_code == 200
    second_body = _request("ses_follow")
    second_body["message"] = "全概率公式和贝叶斯公式有什么区别？"
    second = client.post("/api/assistant/turn", headers=headers, json=second_body)
    assert second.status_code == 200
    second_frames = _frames(second.text)
    plan = next(frame for frame in second_frames if frame["type"] == "plan")
    assert {step["node"] for step in plan["payload"]["steps"]} == {"get_course_context", "search_course_evidence"}
    composer_calls = [call for call in fake_model.calls if "概率论学习助手" in call[0]["content"]]
    assert len(composer_calls) >= 2
    second_user = json.loads(composer_calls[-1][1]["content"])
    assert any(item.get("role") == "assistant" for item in second_user["history"])


def test_invalid_planner_json_is_repaired_once(assistant_client, monkeypatch):
    client, headers, _ = assistant_client
    import app.graph.assistant_graph as assistant_graph

    class RepairPlanner:
        def __init__(self):
            self.planner_calls = 0

        def __call__(self, messages, **_kwargs):
            if "工具规划器" in messages[0]["content"]:
                self.planner_calls += 1
                if self.planner_calls == 1:
                    return ToolResult(ok=True, value={"text": "not-json"})
                payload = {
                    "intent": "course_question",
                    "action": "call_tools",
                    "tool_calls": [{
                        "name": "search_course_evidence",
                        "arguments": {"query": "解释这个内容", "k": 1},
                    }],
                    "reason_code": "repaired_plan",
                }
                return ToolResult(ok=True, value={"text": json.dumps(payload, ensure_ascii=False)})
            return ToolResult(ok=True, value={"text": "已根据课程证据回答。"})

        def stream(self, messages, *, on_delta=None, **_kwargs):
            if callable(on_delta):
                on_delta("已根据课程证据回答。")
            return ToolResult(ok=True, value={"text": "已根据课程证据回答。"})

    model = RepairPlanner()
    monkeypatch.setattr(assistant_graph, "call_model", model)
    monkeypatch.setattr(assistant_graph, "call_model_stream", model.stream)
    body = _request("ses_repair")
    body["message"] = "请解释这个内容"
    response = client.post("/api/assistant/turn", headers=headers, json=body)
    assert response.status_code == 200, response.text
    frames = _frames(response.text)
    assert model.planner_calls == 2
    assert any(
        frame["type"] == "tool.call" and frame["payload"]["tool"] == "search_course_evidence"
        for frame in frames
    )
    assert frames[-1]["type"] == "done"
    assert frames[-1]["payload"]["status"] == "ok"

def test_tool_failures_stop_at_hard_budget(assistant_client, monkeypatch):
    client, headers, _ = assistant_client
    import app.api.assistant as assistant_api

    def failed_registry():
        registry = AgentToolRegistry(audit_sink=lambda *args, **kwargs: None)

        def fail(_ctx, _args):
            raise RuntimeError("tool failed")

        registry.register(ToolSpec("get_learning_snapshot", SnapshotInput, fail, timeout_seconds=1))
        registry.register(ToolSpec("get_course_context", ContextInput, fail, timeout_seconds=1))
        registry.register(ToolSpec("search_course_evidence", SearchInput, fail, timeout_seconds=1))
        return registry

    monkeypatch.setattr(assistant_api, "build_agent_tool_registry", failed_registry)
    response = client.post("/api/assistant/turn", headers=headers, json=_request("ses_failed_tools"))
    assert response.status_code == 200
    frames = _frames(response.text)
    assert sum(frame["type"] == "tool.call" for frame in frames) == 3
    assert 2 <= sum(frame["type"] == "plan" for frame in frames) <= 3
    assert frames[-1]["type"] == "done"
    # 工具全部失败 + 重规划重复调用被拒 → 回退为可读澄清，而不是静默 empty。
    assert frames[-1]["payload"]["status"] == "ok"
    assert "请再具体说明" in (frames[-1]["payload"].get("final_answer") or "")


def test_agent_turn_without_endpoint_uses_tools_without_model(assistant_client):
    client, headers, fake_model = assistant_client
    body = _request("ses_no_model")
    body.pop("endpoint")
    before = len(fake_model.calls)
    response = client.post("/api/assistant/turn", headers={"Authorization": headers["Authorization"]}, json=body)
    assert response.status_code == 200, response.text
    frames = _frames(response.text)
    for frame in frames:
        assert not list(EVENT_VALIDATOR.iter_errors(frame)), frame
    assert frames[-1]["payload"]["status"] == "evidence_only"
    assert frames[-1]["payload"]["model_status"] == "unavailable"
    assert frames[-1]["payload"]["model_error"] == "endpoint_missing"
    assert any(frame["type"] == "artifact" and frame["payload"]["kind"] == "assistant_artifact" for frame in frames)
    assert len(fake_model.calls) == before

def test_model_unavailable_returns_evidence_only(assistant_client, monkeypatch):
    client, headers, _ = assistant_client
    import app.graph.assistant_graph as assistant_graph

    failed = lambda *_args, **_kwargs: ToolResult(ok=False, reason="model_unreachable")
    monkeypatch.setattr(assistant_graph, "call_model", failed)
    monkeypatch.setattr(assistant_graph, "call_model_stream", failed)
    response = client.post("/api/assistant/turn", headers=headers, json=_request("ses_evidence_only"))
    assert response.status_code == 200
    frames = _frames(response.text)
    assert frames[-1]["type"] == "done"
    assert frames[-1]["payload"]["status"] == "evidence_only"
    assert frames[-1]["payload"]["model_status"] == "unavailable"


def test_visualization_resource_query_uses_tool_and_artifact(assistant_client, monkeypatch):
    client, headers, _ = assistant_client
    import app.api.assistant as assistant_api
    import app.graph.assistant_graph as assistant_graph
    from app.graph.agent_tools import build_agent_tool_registry

    monkeypatch.setattr(assistant_api, "build_agent_tool_registry", build_agent_tool_registry)
    failed = lambda *_args, **_kwargs: ToolResult(ok=False, reason="model_unreachable")
    monkeypatch.setattr(assistant_graph, "call_model", failed)
    monkeypatch.setattr(assistant_graph, "call_model_stream", failed)
    body = _request("ses_poisson_resources")
    body["message"] = "泊松分布有哪些可视化资源"
    body["page_context"] = {"route": "#/assistant"}
    response = client.post("/api/assistant/turn", headers=headers, json=body)
    assert response.status_code == 200, response.text
    frames = _frames(response.text)
    for frame in frames:
        assert not list(EVENT_VALIDATOR.iter_errors(frame)), frame
    plan = next(frame for frame in frames if frame["type"] == "plan")
    assert plan["payload"]["intent"] == "visualization"
    assert [step["node"] for step in plan["payload"]["steps"]] == ["query_visualization_catalog"]
    artifacts = [
        frame["payload"]["payload"] for frame in frames
        if frame["type"] == "artifact" and frame["payload"]["kind"] == "assistant_artifact"
    ]
    catalog = next(item for item in artifacts if item["artifact_kind"] == "tool_result")
    assert {item["asset_id"] for item in catalog["payload"]["items"]} == {
        "vizstd_poisson", "vizstd_experiment_poisson"
    }
    assert frames[-1]["payload"]["status"] == "evidence_only"
    assert "泊松分布" in frames[-1]["payload"]["final_answer"]


def test_case_catalog_artifact_contains_chinese_knowledge_labels(assistant_client, monkeypatch):
    client, headers, _ = assistant_client
    import app.api.assistant as assistant_api
    from app.graph.agent_tools import build_agent_tool_registry

    monkeypatch.setattr(assistant_api, "build_agent_tool_registry", build_agent_tool_registry)
    body = _request("ses_case_labels")
    body.pop("endpoint")
    body["message"] = "贝叶斯公式有哪些教师案例"
    body["page_context"] = {"route": "#/assistant"}
    response = client.post("/api/assistant/turn", headers={"Authorization": headers["Authorization"]}, json=body)
    assert response.status_code == 200, response.text
    frames = _frames(response.text)
    artifacts = [
        frame["payload"]["payload"] for frame in frames
        if frame["type"] == "artifact" and frame["payload"]["kind"] == "assistant_artifact"
    ]
    catalog = next(item for item in artifacts if item["artifact_kind"] == "tool_result")
    case_item = next(item for item in catalog["payload"]["items"] if item["case_id"] == "case_bayes_screening")
    assert "贝叶斯公式" in case_item["knowledge_labels"]
    assert "全概率公式" in case_item["knowledge_labels"]
    assert "条件概率" in case_item["knowledge_labels"]

def test_citation_rejection_and_missing_model_key(assistant_client, monkeypatch):
    client, headers, _ = assistant_client
    import app.api.assistant as assistant_api
    import app.graph.assistant_graph as assistant_graph
    rejecting_model = FakeModel(answer="回答引用 [cite_not_allowed]。")
    monkeypatch.setattr(assistant_graph, "call_model", rejecting_model)
    monkeypatch.setattr(assistant_graph, "call_model_stream", rejecting_model.stream)
    rejected = client.post("/api/assistant/turn", headers=headers, json=_request("ses_rejected"))
    assert rejected.status_code == 200
    frames = _frames(rejected.text)
    assert frames[-1]["type"] == "done"
    assert frames[-1]["payload"]["status"] == "citation_rejected"
    assert "final_answer" not in frames[-1]["payload"]

    no_key = client.post(
        "/api/assistant/turn",
        headers={"Authorization": headers["Authorization"]},
        json=_request("ses_no_key"),
    )
    assert no_key.status_code == 503
    assert no_key.json()["error"]["code"] == "model_key_missing"

def test_prior_session_resource_ids_are_allowed_in_follow_up(assistant_client, monkeypatch):
    client, headers, _ = assistant_client
    import app.graph.assistant_graph as assistant_graph
    from app.core import db
    from app.learning import store

    conn = db.initialize()
    try:
        user_id = conn.execute(
            "SELECT user_id FROM student_user WHERE username = ?", ("assistant_user",)
        ).fetchone()["user_id"]
        store.save_assistant_session(
            conn,
            user_id=user_id,
            session_id="ses_prior_resource",
            summary={"resource_ids": ["case_bayes_screening"], "topics": ["查看案例详情"]},
            recent_messages=[
                {"role": "user", "content": "打开贝叶斯案例看看详情"},
                {"role": "assistant", "content": "已打开案例 case_bayes_screening。"},
            ],
            last_turn_id="turn_prev",
        )
        conn.commit()
    finally:
        conn.close()

    model = FakeModel(answer="上一轮打开的案例 case_bayes_screening 仍在会话里；本轮学情如下。")
    monkeypatch.setattr(assistant_graph, "call_model", model)
    monkeypatch.setattr(assistant_graph, "call_model_stream", model.stream)
    response = client.post("/api/assistant/turn", headers=headers, json=_request("ses_prior_resource"))
    assert response.status_code == 200, response.text
    frames = _frames(response.text)
    assert frames[-1]["payload"]["status"] == "ok"
    assert "case_bayes_screening" in frames[-1]["payload"]["final_answer"]


def test_unknown_resource_id_is_still_rejected(assistant_client, monkeypatch):
    client, headers, _ = assistant_client
    import app.graph.assistant_graph as assistant_graph

    model = FakeModel(answer="可以打开可视化资源 vizstd_not_exist 查看泊松分布图。")
    monkeypatch.setattr(assistant_graph, "call_model", model)
    monkeypatch.setattr(assistant_graph, "call_model_stream", model.stream)
    response = client.post("/api/assistant/turn", headers=headers, json=_request("ses_unknown_resource"))
    assert response.status_code == 200, response.text
    frames = _frames(response.text)
    assert frames[-1]["payload"]["status"] == "citation_rejected"
    assert "final_answer" not in frames[-1]["payload"]

def test_empty_search_triggers_replan_and_recovers_evidence(assistant_client, monkeypatch):
    client, headers, _ = assistant_client
    import app.api.assistant as assistant_api
    import app.graph.assistant_graph as assistant_graph

    class ReplanModel:
        def __init__(self) -> None:
            self.planner_calls = 0

        def __call__(self, messages, **_kwargs):
            if "工具规划器" in messages[0]["content"]:
                self.planner_calls += 1
                user_payload = json.loads(messages[1]["content"])
                if user_payload.get("replan"):
                    query = "贝叶斯公式"
                    reason = "replan_with_rewritten_query"
                else:
                    query = "解释公式并准备测验"
                    reason = "initial_probe"
                payload = {
                    "intent": "course_question",
                    "secondary_intents": ["checkpoint"],
                    "action": "call_tools",
                    "tool_calls": [
                        {"name": "search_course_evidence", "arguments": {"query": query, "k": 1}}
                    ],
                    "reason_code": reason,
                }
                return ToolResult(ok=True, value={"text": json.dumps(payload, ensure_ascii=False)})
            return ToolResult(ok=True, value={"text": "课程事实回答。"})

        def stream(self, messages, *, on_delta=None, **_kwargs):
            text = "贝叶斯公式用于在已知结果时反推原因。"
            if callable(on_delta):
                on_delta(text)
            return ToolResult(ok=True, value={"text": text})

    def empty_then_hit_registry():
        registry = AgentToolRegistry(audit_sink=lambda *args, **kwargs: None)

        def handler(_ctx, args):
            if "贝叶斯" in args.query:
                hit = {
                    "cite_id": "cite_replan",
                    "title": "贝叶斯公式",
                    "quote": "贝叶斯公式用于由结果反推原因。",
                    "page_start": 1,
                    "page_end": 1,
                    "heading_path": ["第一章"],
                    "open_url": "/api/knowledge/documents/doc_demo/versions/ver_000000000001/file",
                }
                return ToolPayload({}, {"status": "ok", "hits": [hit]}, evidence_refs=("cite_replan",))
            return ToolPayload({}, {"status": "empty", "hits": []})

        registry.register(ToolSpec("search_course_evidence", SearchInput, handler, timeout_seconds=1))
        return registry

    model = ReplanModel()
    monkeypatch.setattr(assistant_api, "build_agent_tool_registry", empty_then_hit_registry)
    monkeypatch.setattr(assistant_graph, "call_model", model)
    monkeypatch.setattr(assistant_graph, "call_model_stream", model.stream)
    body = _request("ses_empty_search_replan")
    body["message"] = "解释公式并准备测验"
    body["page_context"] = {"route": "#/assistant"}
    response = client.post("/api/assistant/turn", headers=headers, json=body)
    assert response.status_code == 200, response.text
    frames = _frames(response.text)
    plans = [frame for frame in frames if frame["type"] == "plan"]
    calls = [frame["payload"] for frame in frames if frame["type"] == "tool.call"]
    assert len(plans) == 2
    assert plans[1]["payload"]["replanned"] is True
    assert [call["tool"] for call in calls] == ["search_course_evidence", "search_course_evidence"]
    assert calls[0]["args"]["query"] == "解释公式并准备测验"
    assert calls[1]["args"]["query"] == "贝叶斯公式"
    assert model.planner_calls == 2
    assert frames[-1]["type"] == "done"
    assert frames[-1]["payload"]["status"] == "ok"
    assert "贝叶斯公式" in frames[-1]["payload"]["final_answer"]


def test_empty_visualization_triggers_model_replan_with_weak_kc(assistant_client, monkeypatch):
    client, headers, _ = assistant_client
    import app.api.assistant as assistant_api
    import app.graph.assistant_graph as assistant_graph
    from app.tools.agent import AgentToolRegistry, ToolPayload, ToolSpec
    from pydantic import BaseModel, ConfigDict

    class VizInput(BaseModel):
        model_config = ConfigDict(extra="forbid")
        scope: str = "auto"
        query: str = ""
        kc_id: "str | None" = None
        limit: int = 5

    def registry_builder():
        registry = AgentToolRegistry(audit_sink=lambda *args, **kwargs: None)

        def handler(_ctx, args):
            if isinstance(args, SnapshotInput):
                return ToolPayload({}, {
                    "status": "ok",
                    "total_attempts": 8,
                    "mastery": {"topics": [{
                        "topic": "kc_classical_probability", "attempts": 8, "correct": 2, "accuracy": 0.25,
                    }]},
                    "wrong_questions": {
                        "items": [
                            {
                                "item_id": "prob_dice",
                                "kc_ids": ["kc_classical_probability", "kc_event_operation"],
                                "stem": "骰子点数题",
                                "wrong_count": 4,
                            },
                            {
                                "item_id": "prob_bayes",
                                "kc_ids": ["kc_bayes_formula", "kc_total_probability"],
                                "stem": "贝叶斯反推题",
                                "wrong_count": 1,
                            },
                        ],
                        "truncated": False,
                    },
                    "journey": {"status": "empty"},
                })
            if args.kc_id == "kc_bayes_formula":
                item = {
                    "asset_id": "vizstd_bayes_disease",
                    "source": "builtin",
                    "title": "贝叶斯后验更新",
                    "summary": "观察先验与检测结果如何影响后验。",
                    "kind": "pmf_pdf_cdf",
                    "distribution_ids": [],
                    "kc_ids": ["kc_bayes_formula"],
                    "tags": ["贝叶斯"],
                    "match_reason": "标准资产匹配",
                }
                return ToolPayload(
                    {"status": "ok", "items": [item], "personal_status": "personal_assets_disabled"},
                    {"status": "ok", "personal_status": "personal_assets_disabled", "items": [item], "truncated": False},
                )
            return ToolPayload(
                {"status": "empty", "items": [], "personal_status": "personal_assets_disabled"},
                {
                    "status": "empty",
                    "personal_status": "personal_assets_disabled",
                    "available_standard_kcs": ["kc_bayes_formula", "kc_classical_probability"],
                    "items": [],
                    "truncated": False,
                },
            )

        registry.register(ToolSpec("get_learning_snapshot", SnapshotInput, handler, timeout_seconds=1))
        registry.register(ToolSpec("query_visualization_catalog", VizInput, handler, timeout_seconds=1))
        return registry

    class ReplanModel:
        def __init__(self) -> None:
            self.planner_calls = 0
            self.replan_payload = None

        def __call__(self, messages, **_kwargs):
            if "工具规划器" in messages[0]["content"]:
                self.planner_calls += 1
                user_payload = json.loads(messages[1]["content"])
                if user_payload.get("replan"):
                    self.replan_payload = user_payload
                    decision = {
                        "intent": "visualization",
                        "secondary_intents": ["learning_status"],
                        "action": "call_tools",
                        "tool_calls": [{
                            "name": "query_visualization_catalog",
                            "arguments": {"scope": "standard", "kc_id": "kc_bayes_formula", "limit": 3},
                        }],
                        "reason_code": "replan_with_weak_kc",
                    }
                else:
                    decision = {
                        "intent": "learning_status",
                        "secondary_intents": ["visualization"],
                        "action": "call_tools",
                        "tool_calls": [
                            {"name": "get_learning_snapshot", "arguments": {"limit": 3}},
                            {"name": "query_visualization_catalog", "arguments": {
                                "scope": "auto", "query": user_payload["message"], "limit": 3,
                            }},
                        ],
                        "reason_code": "initial_probe",
                    }
                return ToolResult(ok=True, value={"text": json.dumps(decision, ensure_ascii=False)})
            return ToolResult(ok=True, value={"text": "兜底回答"})

        def stream(self, messages, *, on_delta=None, **_kwargs):
            text = "已根据薄弱点推荐「贝叶斯后验更新」。"
            if callable(on_delta):
                on_delta(text)
            return ToolResult(ok=True, value={"text": text})

    model = ReplanModel()
    monkeypatch.setattr(assistant_api, "build_agent_tool_registry", registry_builder)
    monkeypatch.setattr(assistant_graph, "call_model", model)
    monkeypatch.setattr(assistant_graph, "call_model_stream", model.stream)
    body = _request("ses_viz_empty_replan")
    body["message"] = "先看错题再推荐可视化"
    body["page_context"] = {"route": "#/assistant"}
    response = client.post("/api/assistant/turn", headers=headers, json=body)
    assert response.status_code == 200, response.text
    frames = _frames(response.text)
    plans = [frame for frame in frames if frame["type"] == "plan"]
    calls = [frame["payload"] for frame in frames if frame["type"] == "tool.call"]
    artifacts = [
        frame["payload"]["payload"] for frame in frames
        if frame["type"] == "artifact" and frame["payload"]["kind"] == "assistant_artifact"
    ]
    assert len(plans) == 2
    assert plans[1]["payload"]["replanned"] is True
    assert [call["tool"] for call in calls] == [
        "get_learning_snapshot",
        "query_visualization_catalog",
        "query_visualization_catalog",
    ]
    assert calls[1]["args"]["query"] == "先看错题再推荐可视化"
    assert calls[2]["args"]["kc_id"] == "kc_bayes_formula"
    assert model.planner_calls == 2
    assert model.replan_payload is not None
    assert model.replan_payload["replan"]["pending"] == ["未完成：查询可视化资源"]
    viz_obs = next(
        tool for tool in model.replan_payload["observations"]["tools"]
        if tool["tool"] == "query_visualization_catalog"
    )
    assert viz_obs["data"]["status"] == "empty"
    assert viz_obs["data"]["personal_status"] == "personal_assets_disabled"
    assert "kc_bayes_formula" in viz_obs["data"]["available_standard_kcs"]
    assert any(
        artifact.get("artifact_kind") == "tool_result"
        and any(item.get("asset_id") == "vizstd_bayes_disease" for item in artifact.get("payload", {}).get("items", []))
        for artifact in artifacts
    )
    assert frames[-1]["type"] == "done"
    assert frames[-1]["payload"]["status"] == "ok"
    assert "贝叶斯后验更新" in frames[-1]["payload"]["final_answer"]


def test_compose_accepts_long_session_payload_without_invalid_request():
    import asyncio
    import app.graph.assistant_graph as assistant_graph
    from app.graph.events import FrameSink
    from app.tools import llm
    from app.tools.endpoint import validate_endpoint

    endpoint = validate_endpoint({
        "provider": "deepseek",
        "model": "deepseek-chat",
        "base_url": "https://api.deepseek.com/v1",
    })
    history = [
        {
            "role": "user" if index % 2 == 0 else "assistant",
            "content": f"历史回合{index}：" + "条件概率与贝叶斯公式。" * 24,
        }
        for index in range(24)
    ]
    summary = {
        "topics": [f"知识点名称{i}" for i in range(12)],
        "resolved_points": [f"已解决结论{i}" for i in range(12)],
        "evidence_ids": [f"cite_{i}" for i in range(12)],
        "resource_ids": [f"case_{i}" for i in range(12)],
        "summary_text": "历史摘要内容。" * 100,
    }
    captured = {}

    def stream_client(messages, *, on_delta=None, **_kwargs):
        captured["payload_chars"] = len(messages[-1]["content"])
        llm.build_request(messages, endpoint=endpoint, credential="test-key")
        text = "已基于完整上下文生成回答。"
        if callable(on_delta):
            on_delta(text)
        return ToolResult(ok=True, value={"text": text})

    runtime = assistant_graph.AgentRuntime(
        user_id="usr_test",
        session_id="ses_long_payload",
        conn=None,
        frames=FrameSink(),
        tools=AgentToolRegistry(audit_sink=lambda *args, **kwargs: None),
        endpoint=endpoint,
        credential="test-key",
        planner_mode="guided",
        context_summary=summary,
        recent_messages=history,
        model_stream_client=stream_client,
    )
    state = {
        "message": "条件概率的定义是什么",
        "page_context": {"route": "#/assistant"},
        "intent": "course_question",
        "secondary_intents": [],
        "task_summary": "解释条件概率",
        "history": history,
        "observations": [{
            "tools": ["get_course_context", "search_course_evidence"],
            "evidence": [{"title": "课程资料", "quote": "样本证据内容" * 80}],
            "truncated": False,
        }],
        "evidence_refs": ["cite_1"],
        "tool_calls": [
            {"call_id": "call_ctx", "name": "get_course_context", "arguments": {}, "status": "ok"},
            {"call_id": "call_evidence", "name": "search_course_evidence", "arguments": {}, "status": "ok"},
        ],
        "catalog_items": [],
        "resource_ids": [],
        "missing": [],
        "tool_summaries": [],
        "clarification_question": "",
    }
    result = asyncio.run(assistant_graph.compose(state, {"configurable": {"runtime": runtime}}))
    assert captured["payload_chars"] > 8000
    assert result["status"] == "ok"
    assert result["model_status"] == "ok"
    assert result["answer"].startswith("已基于完整上下文")


def test_compose_retries_non_stream_after_transient_stream_failure():
    import asyncio
    import app.graph.assistant_graph as assistant_graph
    from app.graph.events import FrameSink

    calls = []

    def stream_client(_messages, *, on_delta=None, **_kwargs):
        calls.append("stream")
        return ToolResult(ok=False, reason="model_unreachable")

    def model_client(_messages, **_kwargs):
        calls.append("text")
        return ToolResult(ok=True, value={"text": "非流式重试成功。"})

    runtime = assistant_graph.AgentRuntime(
        user_id="usr_test",
        session_id="ses_stream_retry",
        conn=None,
        frames=FrameSink(),
        tools=AgentToolRegistry(audit_sink=lambda *args, **kwargs: None),
        endpoint=object(),
        credential="test-key",
        planner_mode="guided",
        model_stream_client=stream_client,
        model_client=model_client,
    )
    state = {
        "message": "继续说明",
        "page_context": {"route": "#/assistant"},
        "intent": "conversation",
        "secondary_intents": [],
        "task_summary": "",
        "history": [],
        "observations": [{}],
        "evidence_refs": [],
        "catalog_items": [],
        "resource_ids": [],
        "missing": [],
        "tool_summaries": [],
        "clarification_question": "",
    }
    result = asyncio.run(assistant_graph.compose(state, {"configurable": {"runtime": runtime}}))
    assert calls == ["stream", "text"]
    assert result["status"] == "ok"
    assert result["model_status"] == "ok"
    assert result["answer"] == "非流式重试成功。"


def test_truncated_observations_do_not_mark_answer_partial():
    import asyncio
    import app.graph.assistant_graph as assistant_graph
    from app.graph.events import FrameSink

    def stream_client(messages, *, on_delta=None, **_kwargs):
        text = "已读取本轮观察；部分条目因上下文预算被压缩，其余结论如下。"
        if callable(on_delta):
            on_delta(text)
        return ToolResult(ok=True, value={"text": text})

    runtime = assistant_graph.AgentRuntime(
        user_id="usr_test",
        session_id="ses_truncated",
        conn=None,
        frames=FrameSink(),
        tools=AgentToolRegistry(audit_sink=lambda *args, **kwargs: None),
        endpoint=object(),
        credential="test-key",
        planner_mode="guided",
        model_stream_client=stream_client,
    )
    state = {
        "message": "看看我的进度",
        "page_context": {"route": "#/assistant"},
        "history": [],
        "intent": "learning_status",
        "secondary_intents": [],
        "tool_calls": [{"call_id": "call_1", "name": "get_learning_snapshot", "status": "ok"}],
        "raw_observations": [],
        "observations": [{"tools": [], "evidence": [], "truncated": True}],
        "evidence_refs": [],
        "catalog_items": [],
        "resource_ids": [],
        "missing": [],
        "clarification_question": "",
        "tool_summaries": [],
    }
    result = asyncio.run(assistant_graph.compose(state, {"configurable": {"runtime": runtime}}))
    assert result["status"] == "ok"
    assert result["answer"].startswith("已读取本轮观察")


def test_clarification_answer_passes_verify_without_evidence():
    import asyncio
    import app.graph.assistant_graph as assistant_graph
    from app.graph.events import FrameSink

    runtime = assistant_graph.AgentRuntime(
        user_id="usr_test",
        session_id="ses_clarify",
        conn=None,
        frames=FrameSink(),
        tools=AgentToolRegistry(audit_sink=lambda *args, **kwargs: None),
        endpoint=None,
    )
    answer = "你想了解哪一个公式？请补充具体名称。"
    state = {
        "turn_id": "turn_clarify",
        "answer": answer,
        "intent": "course_question",
        "secondary_intents": [],
        "evidence_refs": [],
        "resource_ids": [],
        "clarification_question": answer,
        "status": "ok",
    }
    result = asyncio.run(assistant_graph.verify(state, {"configurable": {"runtime": runtime}}))
    assert result["status"] == "ok"
    assert result["answer"] == answer

def test_evidence_artifact_is_capped_to_contract_three_items() -> None:
    from app.graph.assistant_artifacts import artifact_for_tool_result

    hits = [
        {
            "cite_id": f"cite_{index}",
            "title": f"证据 {index}",
            "quote": f"第 {index} 条课程证据引文。",
            "page_start": index,
            "page_end": index,
            "heading_path": ["第一章"],
            "open_url": "/api/knowledge/documents/doc_demo/versions/ver_000000000001/file",
        }
        for index in range(1, 6)
    ]
    artifact = artifact_for_tool_result(
        "search_course_evidence", {"hits": hits}, turn_id="turn_cap", index=1
    )
    assert artifact is not None
    assert artifact["artifact_kind"] == "evidence"
    assert len(artifact["payload"]["items"]) == 3
    assert [item["cite_id"] for item in artifact["payload"]["items"]] == ["cite_1", "cite_2", "cite_3"]

    assistant_schema = json.loads((CONTRACTS / "assistant.schema.json").read_text(encoding="utf-8"))
    registry = _registry()
    validator = Draft7Validator(
        {"$ref": f"{assistant_schema['$id']}#/definitions/assistantArtifact"}, registry=registry
    )
    assert list(validator.iter_errors(artifact)) == []
    # 5 条 inside 的卡违反 maxItems=3，验证 validator 本身确实会拦截。
    oversized = {**artifact, "payload": {**artifact["payload"], "items": artifact["payload"]["items"] + [
        {**artifact["payload"]["items"][0], "cite_id": "cite_4"}
    ]}}
    assert list(validator.iter_errors(oversized))


def test_identity_question_uses_conversation_fast_lane_without_planner(assistant_client):
    client, headers, fake_model = assistant_client
    body = _request("ses_identity_fast")
    body["message"] = "介绍一下你自己"
    body["page_context"] = {"route": "#/assistant"}
    response = client.post("/api/assistant/turn", headers=headers, json=body)
    assert response.status_code == 200, response.text
    frames = _frames(response.text)
    planner_calls = [
        call for call in fake_model.calls if "工具规划器" in str((call[0] or {}).get("content") or "")
    ]
    assert planner_calls == []
    assert sum(frame["type"] == "tool.call" for frame in frames) == 0
    plan = next(frame for frame in frames if frame["type"] == "plan")
    assert plan["payload"]["intent"] == "conversation"
    assert frames[-1]["payload"]["status"] == "ok"


def test_model_lane_allows_planner_intent_and_tools_outside_rule_candidates(assistant_client, monkeypatch):
    client, headers, _ = assistant_client
    import app.graph.assistant_graph as assistant_graph

    class ModelLaneModel:
        def __init__(self) -> None:
            self.planner_calls = 0

        def __call__(self, messages, **_kwargs):
            if "工具规划器" in messages[0]["content"]:
                self.planner_calls += 1
                payload = {
                    "intent": "learning_status",
                    "secondary_intents": [],
                    "action": "call_tools",
                    "tool_calls": [{"name": "get_learning_snapshot", "arguments": {"limit": 3}}],
                    "reason_code": "model_lane_plan",
                }
                return ToolResult(ok=True, value={"text": json.dumps(payload, ensure_ascii=False)})
            return ToolResult(ok=True, value={"text": "模型道回答。"})

        def stream(self, messages, *, on_delta=None, **_kwargs):
            text = "模型道回答。"
            if callable(on_delta):
                on_delta(text)
            return ToolResult(ok=True, value={"text": text})

    model = ModelLaneModel()
    monkeypatch.setattr(assistant_graph, "call_model", model)
    monkeypatch.setattr(assistant_graph, "call_model_stream", model.stream)
    body = _request("ses_model_lane")
    body["message"] = "这个我还不太明白，帮帮我"
    body["page_context"] = {"route": "#/assistant"}
    response = client.post("/api/assistant/turn", headers=headers, json=body)
    assert response.status_code == 200, response.text
    frames = _frames(response.text)
    assert model.planner_calls == 1
    plan = next(frame for frame in frames if frame["type"] == "plan")
    assert plan["payload"]["intent"] == "learning_status"
    assert sum(frame["type"] == "tool.call" for frame in frames) == 1
    assert frames[-1]["payload"]["status"] == "ok"


def test_actionable_finalize_is_rejected_and_falls_back_to_clarify(assistant_client, monkeypatch):
    client, headers, _ = assistant_client
    import app.graph.assistant_graph as assistant_graph

    class InvalidFinalizeModel:
        def __init__(self) -> None:
            self.planner_calls = 0

        def __call__(self, messages, **_kwargs):
            if "工具规划器" in messages[0]["content"]:
                self.planner_calls += 1
                payload = {"intent": "course_question", "action": "finalize", "tool_calls": []}
                return ToolResult(ok=True, value={"text": json.dumps(payload, ensure_ascii=False)})
            return ToolResult(ok=True, value={"text": "不应走到 compose 模型"})

        def stream(self, messages, *, on_delta=None, **_kwargs):
            raise AssertionError("clarify 兜底不应调用 compose 流式模型")

    model = InvalidFinalizeModel()
    monkeypatch.setattr(assistant_graph, "call_model", model)
    monkeypatch.setattr(assistant_graph, "call_model_stream", model.stream)
    body = _request("ses_invalid_finalize")
    body["message"] = "这个我还不太明白，帮帮我"
    body["page_context"] = {"route": "#/assistant"}
    response = client.post("/api/assistant/turn", headers=headers, json=body)
    assert response.status_code == 200, response.text
    frames = _frames(response.text)
    # 首轮 + 1 次修复都返回 invalid finalize → 回退 clarify
    assert model.planner_calls == 2
    assert sum(frame["type"] == "tool.call" for frame in frames) == 0
    done = frames[-1]["payload"]
    assert done["status"] == "ok"
    assert "请再具体说明" in (done.get("final_answer") or "")


def test_proactive_signal_switches_fast_lane_to_model_and_persists_cooldown(assistant_client, monkeypatch):
    client, headers, _ = assistant_client
    import app.api.assistant as assistant_api
    import app.graph.assistant_graph as assistant_graph
    from app.learning import store

    class CaseCatalogInput(BaseModel):
        model_config = ConfigDict(extra="forbid")
        scope: str = "teacher"
        query: str = ""
        limit: int = 3

    def case_registry():
        registry = AgentToolRegistry(audit_sink=lambda *args, **kwargs: None)

        def handler(_ctx, _args):
            item = {
                "case_id": "case_bayes_screening",
                "title": "贝叶斯公式",
                "display_label": "患病检测",
                "summary": "案例摘要",
                "concept_ids": ["kc_bayes_formula"],
            }
            return ToolPayload({}, {"status": "ok", "scope": "teacher", "items": [item], "personal_status": "not_requested"})

        registry.register(ToolSpec("query_case_catalog", CaseCatalogInput, handler, timeout_seconds=1))
        return registry

    class ProactiveModel:
        def __init__(self) -> None:
            self.planner_calls = 0

        def __call__(self, messages, **_kwargs):
            if "工具规划器" in messages[0]["content"]:
                self.planner_calls += 1
                payload = {
                    "intent": "case",
                    "action": "call_tools",
                    "tool_calls": [{"name": "query_case_catalog", "arguments": {"scope": "teacher", "query": "贝叶斯", "limit": 3}}],
                    "reason_code": "proactive_case_recommend",
                }
                return ToolResult(ok=True, value={"text": json.dumps(payload, ensure_ascii=False)})
            return ToolResult(ok=True, value={"text": "可以看看这个案例：贝叶斯公式。"})

        def stream(self, messages, *, on_delta=None, **_kwargs):
            text = "可以看看这个案例：贝叶斯公式。"
            if callable(on_delta):
                on_delta(text)
            return ToolResult(ok=True, value={"text": text})

    conn = db.initialize()
    try:
        user_id = conn.execute(
            "SELECT user_id FROM student_user WHERE username = ?", ("assistant_user",)
        ).fetchone()["user_id"]
        store.save_assistant_session(
            conn,
            user_id=user_id,
            session_id="ses_proactive",
            summary={},
            recent_messages=[
                {"role": "user", "content": "贝叶斯公式怎么理解"},
                {"role": "assistant", "content": "贝叶斯公式是由结果反推原因。"},
            ],
            last_turn_id=None,
        )
        conn.commit()
    finally:
        conn.close()

    model = ProactiveModel()
    monkeypatch.setattr(assistant_api, "build_agent_tool_registry", case_registry)
    monkeypatch.setattr(assistant_graph, "call_model", model)
    monkeypatch.setattr(assistant_graph, "call_model_stream", model.stream)

    body = _request("ses_proactive")
    body["message"] = "贝叶斯公式我还是不懂"
    body["page_context"] = {"route": "#/assistant"}
    response = client.post("/api/assistant/turn", headers=headers, json=body)
    assert response.status_code == 200, response.text
    frames = _frames(response.text)
    assert model.planner_calls == 1
    assert any(frame["type"] == "tool.call" and frame["payload"]["tool"] == "query_case_catalog" for frame in frames)
    assert frames[-1]["payload"]["status"] == "ok"

    conn = db.initialize()
    try:
        row = conn.execute(
            "SELECT summary_json FROM student_assistant_session WHERE user_id = ? AND session_id = ?",
            (user_id, "ses_proactive"),
        ).fetchone()
        summary = json.loads(row["summary_json"])
    finally:
        conn.close()
    assert summary.get("last_proactive_turn") == 2
    assert "case_bayes_screening" in (summary.get("resource_ids") or [])

def test_reasoning_stream_respects_show_reasoning(assistant_client, monkeypatch) -> None:
    client, headers, _ = assistant_client
    import app.graph.assistant_graph as assistant_graph

    def stream(_messages, *, on_delta=None, on_reasoning=None, **_kwargs):
        if callable(on_reasoning):
            on_reasoning("先确认知识点。")
        if callable(on_delta):
            on_delta("这是最终回答。")
        return ToolResult(ok=True, value={"text": "这是最终回答。"})

    monkeypatch.setattr(assistant_graph, "call_model_stream", stream)

    def run(show_reasoning: bool) -> "list[dict[str, Any]]":
        body = _request(f"ses_reasoning_{str(show_reasoning).lower()}")
        body["message"] = "你好"
        body["page_context"] = {"route": "#/assistant"}
        body["show_reasoning"] = show_reasoning
        response = client.post("/api/assistant/turn", headers=headers, json=body)
        assert response.status_code == 200, response.text
        frames = _frames(response.text)
        for frame in frames:
            assert not list(EVENT_VALIDATOR.iter_errors(frame)), frame
        return frames

    hidden = run(False)
    assert any(frame["type"] == "node.start" and frame["payload"]["node"] == "reasoning" for frame in hidden)
    assert not any(frame["type"] == "node.delta" and frame["payload"]["node"] == "reasoning" for frame in hidden)
    assert all("先确认知识点" not in json.dumps(frame, ensure_ascii=False) for frame in hidden)
    assert any(frame["type"] == "node.end" and frame["payload"]["node"] == "reasoning" for frame in hidden)
    assert hidden[-1]["payload"]["final_answer"] == "这是最终回答。"

    shown = run(True)
    reasoning_deltas = [
        frame for frame in shown
        if frame["type"] == "node.delta" and frame["payload"]["node"] == "reasoning"
    ]
    assert reasoning_deltas
    assert reasoning_deltas[0]["payload"]["text"] == "先确认知识点。"
    assert any(frame["type"] == "node.end" and frame["payload"]["node"] == "reasoning" for frame in shown)
    assert any(
        frame["type"] == "node.delta" and frame["payload"]["node"] == "compose"
        for frame in shown
    )

