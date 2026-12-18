"""Agent 工具清单与参数契约的防回归：**查询清单、运行时 ToolSpec 和公开 I/O 必须一致**。

为什么单独一条用例
------------------
`contracts/assistant.schema.json` 用 `toolName.enum` + `x-tool-contracts` 双重冻结了工具名，
而 `graph/agent_tools/__init__.py` 的 `ENABLED_TOOL_NAMES` 决定「这一轮真的给模型哪些工具」。
两处一旦漂移，会出现两类事故：

1. **启用了一个契约里没有的工具** → 前端/审计无法校验，契约测试也发现不了
   （它只比对 schema 内部两处）；
2. **注册表与启用清单不一致** → 模型看得到名字，执行时被 allowlist 拒绝，
   表现为「工具随机失败」，而不是配置错误。

本文件把这两条钉住；同时把「契约里还有哪 5 个工具未启用」写成显式常量，
让 B5.3 落地时**必须同步删掉对应名字**，而不是悄悄启用。
"""
from __future__ import annotations

import json
from pathlib import Path

from app.graph.agent_tools import ENABLED_TOOL_NAMES, build_agent_tool_registry
from app.tools.agent import AgentToolRegistry, ToolDefinitionError, ToolSpec
from pydantic import BaseModel, ConfigDict

REPO_ROOT = Path(__file__).resolve().parents[2]
SCHEMA = json.loads((REPO_ROOT / "contracts" / "assistant.schema.json").read_text(encoding="utf-8"))

CONTRACT_TOOL_NAMES = tuple(SCHEMA["definitions"]["toolName"]["enum"])
TOOL_CONTRACTS = SCHEMA["x-tool-contracts"]

#: 契约已冻结、但 B5.3 之前**刻意不启用**的提案/产物工具（docs D3-B §B5）。
#: 启用任何一个时，必须在这里删掉它 —— 否则本用例会红，这正是它的作用。
PENDING_TOOL_NAMES = frozenset(
    {
        "propose_journey_update",
        "propose_memory_update",
        "create_case_spec",
        "create_visualization_spec",
        "create_checkpoint_questions",
    }
)


def test_enabled_tools_are_a_subset_of_the_contract() -> None:
    enabled = set(ENABLED_TOOL_NAMES)
    assert enabled <= set(CONTRACT_TOOL_NAMES), (
        f"启用了契约里没有的工具：{sorted(enabled - set(CONTRACT_TOOL_NAMES))}"
    )
    # 重复名 / 通配符都不得出现（R-Q ①：允许集合必须是非空显式清单）
    assert len(enabled) == len(ENABLED_TOOL_NAMES), "ENABLED_TOOL_NAMES 有重复项"
    assert not any("*" in name or "?" in name for name in enabled), "工具名不得含通配符"


def test_contract_tool_names_and_io_definitions_are_the_same_set() -> None:
    io_names = {key for key in TOOL_CONTRACTS if key != "description"}
    assert set(CONTRACT_TOOL_NAMES) == io_names, (
        f"toolName 与 x-tool-contracts 不一致："
        f"仅枚举 {sorted(set(CONTRACT_TOOL_NAMES) - io_names)}；"
        f"仅 I/O {sorted(io_names - set(CONTRACT_TOOL_NAMES))}"
    )


def test_registry_exposes_exactly_the_enabled_tools() -> None:
    registry = build_agent_tool_registry()
    assert set(registry.names()) == set(ENABLED_TOOL_NAMES)
    for name in ENABLED_TOOL_NAMES:
        spec = registry.get(name)
        assert spec is not None, f"启用清单里的 {name} 没有对应 ToolSpec"
        assert spec.name == name


def test_pending_tools_are_exactly_the_documented_gap() -> None:
    missing = set(CONTRACT_TOOL_NAMES) - set(ENABLED_TOOL_NAMES)
    assert missing == set(PENDING_TOOL_NAMES), (
        "契约与启用清单的差额变了：\n"
        f"  新增未启用：{sorted(missing - set(PENDING_TOOL_NAMES))}\n"
        f"  已启用但仍列在 PENDING：{sorted(set(PENDING_TOOL_NAMES) - missing)}\n"
        "—— 若这是 B5.3 的落地，请同步更新 PENDING_TOOL_NAMES。"
    )

class _ContractInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    query: str


def test_enabled_tools_have_complete_runtime_contract_cards() -> None:
    registry = build_agent_tool_registry(audit_sink=lambda *args, **kwargs: None)
    cards = registry.contract_cards()
    assert {card["name"] for card in cards} == set(ENABLED_TOOL_NAMES)
    for card in cards:
        assert card["description"]
        assert card["use_when"]
        assert card["avoid"]
        assert card["scope"] in {"read_only", "proposal", "write"}
        assert card["evidence_policy"] in {"none", "optional", "required"}
        assert card["input_schema"]["additionalProperties"] is False
        assert card["input_schema"]["properties"]
        assert card["output_schema"]["x-kind"]
        assert card["output_schema"]["x-envelope"] == "ObservationPack"


def test_public_tool_contract_inputs_match_pydantic_models() -> None:
    registry = build_agent_tool_registry(audit_sink=lambda *args, **kwargs: None)
    for name in ENABLED_TOOL_NAMES:
        spec = registry.get(name)
        assert spec is not None
        contract = TOOL_CONTRACTS[name]
        schema = spec.input_model.model_json_schema()
        required = {item for item in contract["input"] if not item.endswith("?")}
        optional = {item[:-1] for item in contract["input"] if item.endswith("?")}
        assert set(schema.get("properties") or {}) == required | optional, name
        assert set(schema.get("required") or []) == required, name
        assert spec.output_kind == contract["output"], name


def test_incomplete_tool_contract_is_rejected_before_production_use() -> None:
    registry = AgentToolRegistry(audit_sink=lambda *args, **kwargs: None)
    registry.register(ToolSpec("incomplete", _ContractInput, lambda _ctx, _args: None))
    try:
        registry.validate_contracts()
    except ToolDefinitionError as exc:
        message = str(exc)
        assert "description_missing" in message
        assert "output_kind_missing" in message
    else:
        raise AssertionError("不完整 ToolSpec 应被生产契约校验拒绝")
