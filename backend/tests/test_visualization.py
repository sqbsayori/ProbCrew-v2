"""概率可视化目录、个人资产、偏好和所有权。"""
from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from jsonschema import Draft7Validator
from referencing import Registry, Resource

from app.core import db
from app.core.errors import AppError
from app.identity import users
from app.learning import visualization
from app.main import app

REPO_ROOT = Path(__file__).resolve().parents[2]
CONTRACTS = REPO_ROOT / "contracts"
PASSWORD = "pw-123456"


def _registry():
    result = Registry()
    for path in CONTRACTS.glob("*.schema.json"):
        document = json.loads(path.read_text(encoding="utf-8"))
        result = result.with_resource(document["$id"], Resource.from_contents(document))
    return result


SCHEMA = json.loads((CONTRACTS / "visualization.schema.json").read_text(encoding="utf-8"))


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("PROBCREW_DB_PATH", str(tmp_path / "visualization.sqlite"))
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


def _binomial_spec() -> "dict":
    return {
        "contract_type": "visualization_spec", "visualization_id": "viz_test_binomial",
        "kind": "pmf_pdf_cdf", "title": "二项分布比较", "concept_ids": ["kc_binomial_distribution"],
        "series": [
            {"series_id": "series_1", "label": "n=10", "distribution": "binomial", "parameters": {"n": 10, "p": 0.3}},
            {"series_id": "series_2", "label": "n=20", "distribution": "binomial", "parameters": {"n": 20, "p": 0.3}},
        ],
        "display": {"views": ["pmf", "cdf"], "selected_x": 3},
        "evidence_refs": [], "explanation_points": ["比较 n 对分布形状的影响。"], "renderer_version": "v1",
    }


def test_contract_examples_validate() -> None:
    Draft7Validator.check_schema(SCHEMA)
    validator = Draft7Validator(SCHEMA, registry=_registry())
    errors = [error.message for example in SCHEMA["examples"] for error in validator.iter_errors(example)]
    assert errors == []


def test_catalog_contains_twelve_distributions_and_standard_assets(client):
    _seed("viz_catalog")
    headers = _login(client, "viz_catalog")
    response = client.get("/api/visualizations/catalog", headers=headers)
    assert response.status_code == 200, response.text
    body = response.json()
    assert len(body["distributions"]) == 12
    assert len(body["assets"]) == 15
    assert {"pmf_pdf_cdf", "bayes_update", "clt_sampling", "distribution_experiment"} <= {item["kind"] for item in body["assets"]}


def test_personal_asset_crud_preferences_and_owner_isolation(client):
    owner = _seed("viz_owner")
    _seed("viz_other")
    headers = _login(client, "viz_owner")
    other_headers = _login(client, "viz_other")
    assert client.get("/api/me/preferences", headers=headers).json()["allow_personal_visualization_recall"] is False
    assert client.patch("/api/me/preferences", headers=headers, json={"allow_personal_visualization_recall": True}).json()["allow_personal_visualization_recall"] is True
    saved = client.post("/api/me/visualizations", headers=headers, json={"spec": _binomial_spec(), "title": "我的二项比较", "tags": ["二项"]})
    assert saved.status_code == 201, saved.text
    asset = saved.json()
    assert asset["asset_id"].startswith("vizusr_")
    assert asset["revision"] == 1
    listed = client.get("/api/me/visualizations?q=二项", headers=headers)
    assert [item["asset_id"] for item in listed.json()["items"]] == [asset["asset_id"]]
    assert client.get(f"/api/me/visualizations/{asset['asset_id']}", headers=other_headers).status_code == 404
    changed = copy.deepcopy(asset["spec"])
    changed["title"] = "更新后的二项比较"
    revised = client.patch(
        f"/api/me/visualizations/{asset['asset_id']}", headers=headers,
        json={"expected_revision": 1, "spec": changed, "title": "更新后的二项比较"},
    )
    assert revised.status_code == 200, revised.text
    assert revised.json()["revision"] == 2
    conflict = client.patch(
        f"/api/me/visualizations/{asset['asset_id']}", headers=headers,
        json={"expected_revision": 1, "title": "冲突"},
    )
    assert conflict.status_code == 409
    assert client.delete(f"/api/me/visualizations/{asset['asset_id']}", headers=headers).status_code == 204
    assert client.get(f"/api/me/visualizations/{asset['asset_id']}", headers=headers).status_code == 404
    conn = db.initialize()
    try:
        assert conn.execute("SELECT COUNT(*) AS n FROM student_visualization_asset WHERE user_id=?", (owner,)).fetchone()["n"] == 0
    finally:
        conn.close()


def test_invalid_specs_are_rejected_before_persistence(client):
    _seed("viz_invalid")
    headers = _login(client, "viz_invalid")
    bad_bayes = {
        "contract_type": "visualization_spec", "visualization_id": "viz_bad_bayes", "kind": "bayes_update",
        "title": "错误先验", "concept_ids": ["kc_bayes_formula"], "parameters": {"hypotheses": [
            {"label": "A", "prior": 0.7, "likelihood": 0.8}, {"label": "B", "prior": 0.7, "likelihood": 0.2},
        ]}, "evidence_refs": [], "explanation_points": ["x"], "renderer_version": "v1",
    }
    response = client.post("/api/me/visualizations", headers=headers, json={"spec": bad_bayes})
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "invalid_argument"


def test_f16_counts_preferences_and_visualizations(client):
    user_id = _seed("viz_delete")
    headers = _login(client, "viz_delete")
    client.patch("/api/me/preferences", headers=headers, json={"allow_personal_visualization_recall": True})
    client.post("/api/me/visualizations", headers=headers, json={"spec": _binomial_spec()})
    rows = client.delete("/api/me/data", headers=headers).json()["deleted_rows"]
    assert rows["preference"] == 0
    assert rows["visualization_asset"] == 0
    conn = db.initialize()
    try:
        assert conn.execute("SELECT COUNT(*) AS n FROM student_visualization_asset WHERE user_id=?", (user_id,)).fetchone()["n"] == 0
    finally:
        conn.close()


def test_sampling_budget_is_rejected() -> None:
    bad = {
        "contract_type": "visualization_spec", "visualization_id": "viz_bad_budget", "kind": "distribution_experiment",
        "title": "超预算", "concept_ids": ["kc_poisson_distribution"], "parameters": {
            "distribution": "poisson", "distribution_parameters": {"lambda": 3}, "sample_size": 100000, "repetitions": 100000, "seed": 1,
        }, "evidence_refs": [], "explanation_points": ["x"], "renderer_version": "v1",
    }
    with pytest.raises(AppError):
        visualization._validate_spec(bad)


def test_personal_recall_requires_consent_or_one_time_selection(client):
    user_id = _seed("viz_consent")
    headers = _login(client, "viz_consent")
    asset = client.post("/api/me/visualizations", headers=headers, json={"spec": _binomial_spec()}).json()
    conn = db.initialize()
    try:
        disabled = visualization.search_personal_assets(conn, user_id, query="二项")
        assert disabled["status"] == "personal_assets_disabled"
        selected = visualization.search_personal_assets(conn, user_id, selected_asset_id=asset["asset_id"])
        assert selected["status"] == "ok"
        assert selected["items"][0]["asset_id"] == asset["asset_id"]
        visualization.set_preferences(conn, user_id, True)
        allowed = visualization.search_personal_assets(conn, user_id, query="二项")
        assert allowed["status"] == "ok"
        assert allowed["items"]
    finally:
        conn.close()


def test_auto_catalog_empty_does_not_become_personal_assets_disabled(client):
    user_id = _seed("viz_catalog_empty")
    conn = db.initialize()
    try:
        result = visualization.query_visualization_catalog(conn, user_id, scope="auto", query="先看错题再推荐可视化", limit=3)
        assert result["status"] == "empty"
        assert result["items"] == []
        assert result["personal_status"] == "personal_assets_disabled"
    finally:
        conn.close()


def test_catalog_query_normalizes_distribution_aliases(client):
    user_id = _seed("viz_alias")
    conn = db.initialize()
    try:
        for alias in ("t", "t分布", "student_t"):
            result = visualization.query_visualization_catalog(
                conn, user_id, scope="standard", distribution=alias, limit=3,
            )
            assert result["status"] == "ok"
            assert result["items"][0]["asset_id"] == "vizstd_student_t"
    finally:
        conn.close()


def test_agent_catalog_query_keeps_standard_first_and_returns_compact_items(client):
    user_id = _seed("viz_catalog_query")
    conn = db.initialize()
    try:
        standard = visualization.query_visualization_catalog(conn, user_id, query="二项分布")
        assert standard["status"] == "ok"
        assert standard["items"][0]["source"] == "builtin"
        assert "spec" not in standard["items"][0]
        assert standard["personal_status"] == "personal_assets_disabled"
    finally:
        conn.close()
