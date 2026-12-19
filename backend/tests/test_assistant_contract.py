"""D3-B assistant 契约的 examples、工具白名单与优先模块边界。"""
from __future__ import annotations

import copy
import json
from pathlib import Path

from jsonschema import Draft7Validator
from referencing import Registry, Resource

REPO_ROOT = Path(__file__).resolve().parents[2]
CONTRACTS_DIR = REPO_ROOT / "contracts"
SCHEMA_PATH = CONTRACTS_DIR / "assistant.schema.json"


def _load(name: str) -> "dict":
    return json.loads((CONTRACTS_DIR / name).read_text(encoding="utf-8"))


SCHEMA = _load("assistant.schema.json")
REGISTRY = Registry()
for path in CONTRACTS_DIR.glob("*.schema.json"):
    document = json.loads(path.read_text(encoding="utf-8"))
    REGISTRY = REGISTRY.with_resource(
        document["$id"], Resource.from_contents(document)
    )


def _validator(definition: str) -> Draft7Validator:
    return Draft7Validator(
        {"$ref": f"{SCHEMA['$id']}#/definitions/{definition}"},
        registry=REGISTRY,
    )


def test_schema_and_all_examples_validate() -> None:
    Draft7Validator.check_schema(SCHEMA)
    validator = Draft7Validator(SCHEMA, registry=REGISTRY)
    errors = [
        f"examples[{index}]: {error.message}"
        for index, example in enumerate(SCHEMA["examples"])
        for error in validator.iter_errors(example)
    ]
    assert errors == []
    assert SCHEMA["version"] == "v1.10"


def test_tool_whitelist_and_tool_io_are_identical() -> None:
    names = SCHEMA["definitions"]["toolName"]["enum"]
    tools = SCHEMA["x-tool-contracts"]
    declared = {key for key in tools if key != "description"}
    assert len(names) == 12
    assert len(set(names)) == 12
    assert {
        "get_course_context",
        "get_learning_snapshot",
        "query_case_catalog",
        "get_case",
        "query_visualization_catalog",
    } <= set(names)
    removed = {
        "get_course_node",
        "get_prerequisites",
        "lookup_formula",
        "get_mastery",
        "get_wrong_questions",
        "get_recent_session_summary",
        "get_active_journey",
    }
    assert removed.isdisjoint(names)
    assert tools["get_course_context"]["input"] == ["kc_id", "include?", "max_items?"]
    assert tools["get_learning_snapshot"]["input"] == ["scope?", "kc_ids?", "include?", "limit?"]

    assert set(names) == declared
    assert all(tools[name]["input"] and tools[name]["output"] for name in names)


def test_tool_context_projection_policy_is_bounded() -> None:
    policy = SCHEMA["x-tool-policy"]
    tools = policy["tools"]
    assert policy["turn_max_model_context_chars"] == 3000
    assert policy["default_tool_max_model_context_chars"] == 1500
    assert tools["search_course_evidence"]["default_k"] == 3
    assert tools["search_course_evidence"]["max_k"] == 5
    assert tools["get_course_context"]["max_items"] == 5
    assert tools["get_learning_snapshot"]["max_weak_points"] == 3
    assert tools["query_case_catalog"]["max_limit"] == 5
    assert tools["query_visualization_catalog"]["max_limit"] == 5


def test_assistant_runtime_config_and_user_endpoint() -> None:
    validator = Draft7Validator({"$ref": f"{SCHEMA['$id']}#/definitions/assistantRuntimeConfig"}, registry=REGISTRY)
    assert not list(validator.iter_errors({"mode": "agent", "planner_mode": "guided"}))
    assert list(validator.iter_errors({"mode": "unknown", "planner_mode": "guided"}))
    assert list(validator.iter_errors({"mode": "agent", "planner_mode": "unknown"}))

    turn = copy.deepcopy(SCHEMA["examples"][0])
    del turn["endpoint"]
    assert not list(_validator("assistantTurnRequest").iter_errors(turn))
    turn["endpoint"] = {"provider": "deepseek", "model": "deepseek-chat", "base_url": "https://api.deepseek.com/v1"}
    turn["show_reasoning"] = True
    assert not list(_validator("assistantTurnRequest").iter_errors(turn))
    turn["show_reasoning"] = "yes"
    assert list(_validator("assistantTurnRequest").iter_errors(turn))
    assert set(SCHEMA["definitions"]["tutorState"]["properties"]["secondary_intents"]["items"]["enum"]) >= {
        "course_question", "learning_status", "case", "visualization"
    }
    assert set(SCHEMA["definitions"]["tutorState"]["properties"]["phase"]["enum"]) >= {
        "receive", "resolve_context", "act", "observe", "decide", "compose", "finalize"
    }


def test_case_spec_requires_whitelisted_steps_and_rejects_journey_fields() -> None:
    example = copy.deepcopy(SCHEMA["examples"][3])
    no_steps = copy.deepcopy(example)
    no_steps["steps"] = []
    assert list(_validator("caseSpec").iter_errors(no_steps))

    with_journey = copy.deepcopy(example)
    with_journey["journey_stage"] = "chapter_guide"
    assert list(_validator("caseSpec").iter_errors(with_journey))


def test_case_block_types_are_whitelisted() -> None:
    example = copy.deepcopy(SCHEMA["examples"][3])
    example["steps"][0]["blocks"][0]["type"] = "arbitrary_script"
    assert list(_validator("caseSpec").iter_errors(example))


def test_visualization_kind_and_parameters_are_whitelisted() -> None:
    example = copy.deepcopy(SCHEMA["examples"][4])
    invalid_kind = copy.deepcopy(example)
    invalid_kind["kind"] = "arbitrary_script"
    assert list(_validator("visualizationSpec").iter_errors(invalid_kind))

    invalid_bayes = copy.deepcopy(example)
    invalid_bayes["parameters"] = {"hypotheses": [{"label": "single"}]}
    assert list(_validator("visualizationSpec").iter_errors(invalid_bayes))


def test_profile_rejects_full_chat_history() -> None:
    profile = copy.deepcopy(SCHEMA["examples"][5])
    profile["chat_history"] = [{"role": "user", "content": "完整聊天"}]
    assert list(_validator("learningProfile").iter_errors(profile))


def test_tool_call_rejects_unknown_tool() -> None:
    call = copy.deepcopy(SCHEMA["examples"][8])
    call["name"] = "execute_shell"
    assert list(_validator("toolCall").iter_errors(call))


def test_assistant_artifacts_bind_payload_to_kind() -> None:
    artifacts = [
        example for example in SCHEMA["examples"]
        if example.get("contract_type") == "assistant_artifact"
    ]
    assert {artifact["artifact_kind"] for artifact in artifacts} == {
        "evidence", "case", "visualization", "table",
    }
    for artifact in artifacts:
        assert not list(_validator("assistantArtifact").iter_errors(artifact))

    mismatched = copy.deepcopy(next(
        artifact for artifact in artifacts if artifact["artifact_kind"] == "table"
    ))
    mismatched["artifact_kind"] = "evidence"
    assert list(_validator("assistantArtifact").iter_errors(mismatched))


def test_assistant_table_rows_match_column_count() -> None:
    artifact = next(
        example for example in SCHEMA["examples"]
        if example.get("contract_type") == "assistant_artifact"
        and example.get("artifact_kind") == "table"
    )
    table = artifact["payload"]
    assert all(len(row["cells"]) == len(table["columns"]) for row in table["rows"])

    mismatch = copy.deepcopy(table)
    mismatch["rows"][0]["cells"].append("多余单元格")
    assert not all(len(row["cells"]) == len(mismatch["columns"]) for row in mismatch["rows"])
