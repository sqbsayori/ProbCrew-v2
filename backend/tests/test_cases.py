"""独立教师案例目录、答案脱敏、浏览状态和检查题判分。"""
from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from jsonschema import Draft7Validator
from referencing import Registry, Resource

from app.core import db
from app.identity import users
from app.main import app

REPO_ROOT = Path(__file__).resolve().parents[2]
CONTRACTS = REPO_ROOT / "contracts"
CASE_ID = "case_bayes_screening"
PASSWORD = "pw-123456"


def _registry():
    result = Registry()
    for path in CONTRACTS.glob("*.schema.json"):
        document = json.loads(path.read_text(encoding="utf-8"))
        result = result.with_resource(document["$id"], Resource.from_contents(document))
    return result


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("PROBCREW_DB_PATH", str(tmp_path / "cases.sqlite"))
    with TestClient(app) as test_client:
        yield test_client


def _seed(username: str) -> str:
    conn = db.initialize()
    try:
        return users.create_user(
            conn, username=username, password=PASSWORD, display_name=username,
            role="student", created_by="cli",
        )["user_id"]
    finally:
        conn.close()


def _login(client: TestClient, username: str) -> "dict[str, str]":
    token = client.post("/api/auth/login", json={"username": username, "password": PASSWORD}).json()["token"]
    return {"Authorization": f"Bearer {token}"}


def test_teacher_case_validates_and_catalog_is_compact(client):
    schema = json.loads((CONTRACTS / "case.schema.json").read_text(encoding="utf-8"))
    case = json.loads((REPO_ROOT / "content" / "cases" / "case_bayes_screening.json").read_text(encoding="utf-8"))
    Draft7Validator.check_schema(schema)
    validator = Draft7Validator(schema, registry=_registry())
    assert not list(validator.iter_errors(case))

    _seed("case_catalog")
    response = client.get("/api/cases/catalog", headers=_login(client, "case_catalog"))
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["items"][0]["title"] == "贝叶斯公式"
    assert body["items"][0]["display_label"] == "患病检测"
    assert body["items"][0]["hook_question"] == "检测阳性，就一定患病吗？"
    assert body["items"][0]["step_count"] == 5
    assert "progress" not in body["items"][0]
    assert "browse_state" not in body["items"][0]
    assert "steps" not in body["items"][0]


def test_detail_hydrates_formula_but_never_returns_answers(client):
    _seed("case_detail")
    response = client.get(f"/api/cases/{CASE_ID}", headers=_login(client, "case_detail"))
    assert response.status_code == 200, response.text
    text = response.text
    assert "correct_option_id" not in text
    assert "feedback_correct" not in text
    assert "feedback_incorrect" not in text
    assert response.json()["browse_state"]["visited_step_ids"] == []
    blocks = [block for step in response.json()["case"]["steps"] for block in step["blocks"]]
    formula = next(block for block in blocks if block["type"] == "formula_reveal")
    assert formula["formula_name"] == "贝叶斯公式"
    assert "P(A_i" in formula["latex"]


def test_browse_state_resume_sequential_visits_and_user_isolation(client):
    _seed("case_owner")
    _seed("case_other")
    owner = _login(client, "case_owner")
    other = _login(client, "case_other")
    saved = client.put(
        f"/api/me/cases/{CASE_ID}/browse-state", headers=owner,
        json={"current_step_id": "model", "visited_step_ids": ["understand", "unknown"], "prediction_choice": "about_67", "parameter_snapshot": {"prevalence": 0.1}, "hint_count": 1},
    )
    assert saved.status_code == 200, saved.text
    assert saved.json()["current_step_id"] == "model"

    detail = client.get(f"/api/cases/{CASE_ID}", headers=owner).json()
    assert detail["browse_state"]["visited_step_ids"] == ["understand"]
    assert client.get(f"/api/cases/{CASE_ID}", headers=other).json()["browse_state"]["visited_step_ids"] == []

    all_steps = [step["step_id"] for step in detail["case"]["steps"]]
    visited = client.put(
        f"/api/me/cases/{CASE_ID}/browse-state", headers=owner,
        json={"current_step_id": all_steps[-1], "visited_step_ids": all_steps, "prediction_choice": "about_67", "parameter_snapshot": {}, "hint_count": 1},
    )
    assert visited.json()["visited_step_ids"] == all_steps
    assert "status" not in visited.json()


def test_old_case_version_progress_is_ignored_after_step_restructure(client):
    user_id = _seed("case_version")
    headers = _login(client, "case_version")
    conn = db.initialize()
    try:
        conn.execute(
            "INSERT INTO student_case_progress"
            " (user_id,case_id,case_version,status,current_step_id,completed_step_ids,"
            " prediction_choice,parameter_snapshot,hint_count,started_at,updated_at,completed_at)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            (user_id, CASE_ID, "1.0.0", "completed", "explore", '["intuition"]', None, "{}", 0, 1.0, 2.0, 2.0),
        )
        conn.commit()
    finally:
        conn.close()
    browse = client.get(f"/api/cases/{CASE_ID}", headers=headers).json()["browse_state"]
    assert browse["case_version"] == "2.0.0"
    assert browse["visited_step_ids"] == []
    assert browse["current_step_id"] == "understand"


def test_checkpoint_is_graded_on_server_and_recorded(client):
    user_id = _seed("case_check")
    headers = _login(client, "case_check")
    wrong = client.post(
        f"/api/me/cases/{CASE_ID}/checkpoints/check_direction/attempts",
        headers=headers, json={"answer_id": "flu_given_positive", "hint_used": False},
    )
    assert wrong.status_code == 200, wrong.text
    assert wrong.json()["correct"] is False
    assert "positive_given_flu" not in wrong.text

    right = client.post(
        f"/api/me/cases/{CASE_ID}/checkpoints/check_direction/attempts",
        headers=headers, json={"answer_id": "positive_given_flu", "hint_used": True},
    )
    assert right.json()["correct"] is True
    restored = client.get(f"/api/cases/{CASE_ID}", headers=headers).json()["checkpoint_results"]
    result = next(item for item in restored if item["checkpoint_id"] == "check_direction")
    assert result["answer_id"] == "positive_given_flu"
    assert result["correct"] is True
    conn = db.initialize()
    try:
        row = conn.execute("SELECT COUNT(*) AS n, SUM(correct) AS c FROM student_case_attempt WHERE user_id=?", (user_id,)).fetchone()
        assert row["n"] == 2
        assert row["c"] == 1
    finally:
        conn.close()


def test_unknown_case_step_values_are_sanitized_and_checkpoint_is_rejected(client):
    _seed("case_invalid")
    headers = _login(client, "case_invalid")
    assert client.get("/api/cases/case_missing", headers=headers).status_code == 404
    sanitized = client.put(
        f"/api/me/cases/{CASE_ID}/browse-state", headers=headers,
        json={"current_step_id": "unknown", "visited_step_ids": ["unknown"], "hint_count": 0},
    )
    assert sanitized.status_code == 200, sanitized.text
    assert sanitized.json()["current_step_id"] == "understand"
    assert sanitized.json()["visited_step_ids"] == []
    bad_check = client.post(
        f"/api/me/cases/{CASE_ID}/checkpoints/check_missing/attempts",
        headers=headers, json={"answer_id": "x", "hint_used": False},
    )
    assert bad_check.status_code in {400, 404, 422}


def test_reset_browse_state_clears_checkpoint_attempts(client):
    user_id = _seed("case_reset")
    headers = _login(client, "case_reset")
    client.put(
        f"/api/me/cases/{CASE_ID}/browse-state", headers=headers,
        json={"current_step_id": "model", "visited_step_ids": ["understand"], "hint_count": 0},
    )
    client.post(
        f"/api/me/cases/{CASE_ID}/checkpoints/check_direction/attempts",
        headers=headers, json={"answer_id": "positive_given_flu", "hint_used": False},
    )
    assert client.delete(f"/api/me/cases/{CASE_ID}/browse-state", headers=headers).status_code == 204
    browse = client.get(f"/api/cases/{CASE_ID}", headers=headers).json()["browse_state"]
    assert browse["current_step_id"] == "understand"
    assert browse["visited_step_ids"] == []
    detail = client.get(f"/api/cases/{CASE_ID}", headers=headers).json()
    assert detail["checkpoint_results"] == []
    conn = db.initialize()
    try:
        assert conn.execute("SELECT COUNT(*) AS n FROM student_case_attempt WHERE user_id=?", (user_id,)).fetchone()["n"] == 0
    finally:
        conn.close()


def test_delete_user_data_removes_case_browse_state_and_attempts(client):
    user_id = _seed("case_delete")
    headers = _login(client, "case_delete")
    client.put(
        f"/api/me/cases/{CASE_ID}/browse-state", headers=headers,
        json={"current_step_id": "understand", "visited_step_ids": [], "hint_count": 0},
    )
    client.post(
        f"/api/me/cases/{CASE_ID}/checkpoints/check_direction/attempts",
        headers=headers, json={"answer_id": "positive_given_flu", "hint_used": False},
    )
    deleted = client.delete("/api/me/data", headers=headers)
    assert deleted.status_code == 200
    rows = deleted.json()["deleted_rows"]
    assert rows["case_progress"] == 0
    assert rows["case_attempt"] == 0
    conn = db.initialize()
    try:
        assert conn.execute("SELECT COUNT(*) AS n FROM student_case_progress WHERE user_id=?", (user_id,)).fetchone()["n"] == 0
        assert conn.execute("SELECT COUNT(*) AS n FROM student_case_attempt WHERE user_id=?", (user_id,)).fetchone()["n"] == 0
    finally:
        conn.close()
