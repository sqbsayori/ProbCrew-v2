"""D3-B 在线 Agent 延迟探针回归。"""
from __future__ import annotations

import importlib.util
import json
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]


def _script():
    path = REPO_ROOT / "scripts" / "assistant_latency_probe.py"
    spec = importlib.util.spec_from_file_location("assistant_latency_probe_under_test", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _frame(event_type: str, **payload):
    return {"seq": 1, "type": event_type, "ts": 1.0, "payload": payload}


def test_default_probe_cases_cover_five_categories_and_are_unique() -> None:
    script = _script()
    document = script.eval_runner.load_suite(script.eval_runner.DEFAULT_CASES)
    cases = script.select_cases(document)
    ids = [item["case_id"] for item in cases]
    assert len(cases) == len(script.DEFAULT_CASE_IDS) == 12
    assert len(ids) == len(set(ids))
    assert {item["category"] for item in cases} == set(script.eval_runner.CATEGORIES)


def test_measure_timed_frames_splits_all_stages_without_answer_text() -> None:
    script = _script()
    timed = [
        (40.0, _frame("run.start")),
        (240.0, _frame("plan", intent="course_question", secondary_intents=["learning_status"], replanned=False)),
        (250.0, _frame("tool.call", tool="search_course_evidence", call_id="call_1")),
        (270.0, _frame("tool.result", tool="search_course_evidence", call_id="call_1", duration_ms=15)),
        (300.0, _frame("plan", intent="learning_status", replanned=True)),
        (310.0, _frame("tool.call", tool="query_visualization_catalog", call_id="call_2")),
        (320.0, _frame("tool.result", tool="query_visualization_catalog", call_id="call_2", duration_ms=5)),
        (520.0, _frame("node.delta", text="你")),
        (720.0, _frame("node.delta", text="好")),
        (770.0, _frame("verification.report", ok=True)),
        (800.0, _frame("done", status="ok", model_status="ok", final_answer="你好")),
    ]
    measured = script.measure_timed_frames(timed, 810.0)

    assert measured["connect_ms"] == 40.0
    assert measured["planning_ms"] == 230.0
    assert measured["tool_wall_ms"] == 30.0
    assert measured["tool_server_ms"] == 20.0
    assert measured["compose_ttft_ms"] == 200.0
    assert measured["compose_stream_ms"] == 200.0
    assert measured["post_stream_ms"] == 80.0
    assert measured["other_ms"] == 30.0
    assert measured["answer_chars"] == 2
    assert measured["plans"] == 2
    assert measured["replanned"] is True
    assert measured["tool_count"] == 2
    assert measured["tools"] == ["search_course_evidence", "query_visualization_catalog"]
    assert measured["intents"] == ["course_question", "learning_status"]
    assert measured["status"] == "ok"
    assert measured["model_status"] == "ok"
    assert "final_answer" not in measured
    assert "你好" not in json.dumps(measured, ensure_ascii=False)


def test_measure_timed_frames_handles_error_and_missing_deltas() -> None:
    script = _script()
    timed = [
        (15.0, _frame("run.start")),
        (120.0, _frame("plan", intent="course_question")),
        (140.0, _frame("error", code="model_unreachable")),
    ]
    measured = script.measure_timed_frames(timed, 150.0, transport_error="HTTP 503")

    assert measured["connect_ms"] == 15.0
    assert measured["planning_ms"] == 105.0
    assert measured["tool_wall_ms"] == 0.0
    assert measured["compose_ttft_ms"] is None
    assert measured["compose_stream_ms"] is None
    assert measured["post_stream_ms"] is None
    assert measured["other_ms"] == 30.0
    assert measured["answer_chars"] == 0
    assert measured["status"] == "error"
    assert measured["error"] == "model_unreachable"
    assert measured["transport_error"] == "HTTP 503"

    summary = script.summarize_results([
        {
            "case_id": "ok_case", "status": "ok", "transport_error": "", "replanned": True,
            "total_ms": 810.0, "compose_ttft_ms": 200.0, "planning_ms": 200.0,
            "tool_wall_ms": 30.0, "compose_stream_ms": 200.0, "answer_chars": 2,
            "plans": 2, "tool_count": 2,
        },
        {
            "case_id": "bad_case", "status": "error", "transport_error": "HTTP 503", "replanned": False,
            "total_ms": 150.0, "compose_ttft_ms": None, "planning_ms": 105.0,
            "tool_wall_ms": 0.0, "compose_stream_ms": None, "answer_chars": 0,
            "plans": 1, "tool_count": 0,
        },
    ])
    assert summary["total"] == 2
    assert summary["completed"] == 1
    assert summary["replanned"] == 1
    assert summary["avg"]["total_ms"] == 480.0
    assert summary["p90"]["total_ms"] == 744.0


def test_stream_turn_records_sse_arrival_times() -> None:
    script = _script()

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):  # noqa: N802
            length = int(self.headers.get("Content-Length") or 0)
            self.rfile.read(length)
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            for frame in (
                {"type": "run.start", "payload": {}},
                {"type": "plan", "payload": {"intent": "greeting", "replanned": False}},
                {"type": "done", "payload": {"status": "ok", "final_answer": "好"}},
            ):
                line = "data: " + json.dumps(frame, ensure_ascii=False) + "\n\n"
                self.wfile.write(line.encode("utf-8"))
                self.wfile.flush()
                time.sleep(0.01)

        def log_message(self, format, *args):  # noqa: A002
            return

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        settings = script.ProbeSettings(
            base_url=f"http://127.0.0.1:{server.server_address[1]}",
            token="test-token",
            model_key="test-key",
            endpoint={"provider": "deepseek", "model": "test", "base_url": "https://example.com/v1"},
            timeout=5.0,
        )
        timed, total_ms, error = script.stream_turn(settings, {"message": "你好"})
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)

    assert error == ""
    assert total_ms >= 20.0
    assert [item[1]["type"] for item in timed] == ["run.start", "plan", "done"]
    assert all(item[0] >= 0.0 for item in timed)
    assert timed[-1][0] >= timed[0][0]

def test_cli_report_omits_answer_and_credentials(tmp_path: Path, monkeypatch) -> None:
    script = _script()
    monkeypatch.setenv("PROBCREW_EVAL_MODEL_KEY", "secret-model-key")
    monkeypatch.setattr(
        script.eval_runner,
        "assistant_config",
        lambda _base_url, _token: {"mode": "agent", "planner_mode": "guided"},
    )

    def fake_stream(_settings, _body):
        timed = [
            (10.0, _frame("run.start")),
            (60.0, _frame("plan", intent="greeting", replanned=False)),
            (200.0, _frame("node.delta", text="秘密回答")),
            (230.0, _frame("done", status="ok", model_status="ok", final_answer="秘密回答")),
        ]
        return timed, 235.0, ""

    monkeypatch.setattr(script, "stream_turn", fake_stream)
    report = tmp_path / "probe.json"
    code = script.main([
        "--case-id", "chat_01",
        "--token", "test-token",
        "--model", "test-model",
        "--endpoint-base-url", "https://example.com/v1",
        "--json-out", str(report),
    ])
    assert code == 0
    raw = report.read_text(encoding="utf-8")
    assert "test-token" not in raw
    assert "secret-model-key" not in raw
    assert "秘密回答" not in raw
    payload = json.loads(raw)
    assert payload["mode"] == "live-latency-probe"
    assert payload["results"][0]["case_id"] == "chat_01"
    assert payload["results"][0]["answer_chars"] == 4
    assert payload["results"][0]["compose_ttft_ms"] == 140.0

