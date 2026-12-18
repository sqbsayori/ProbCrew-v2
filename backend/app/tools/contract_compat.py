"""工具契约的兼容性比较与锁定基线校验。

公共 ``assistant.schema.json`` 冻结工具名和公开 I/O；运行时 Pydantic ``input_model`` /
``output_model`` 生成完整 JSON Schema。本模块只做结构和约束兼容比较，不执行业务逻辑，
因此可以在注册表测试、CI 或发布前调用。

兼容规则（保守）：
- 新增工具不破坏既有工具，允许；
- 删除工具、删除字段、把可选字段改成必填、改变字段类型/枚举/范围/嵌套结构，均判为破坏；
- 新增对象中的可选字段允许，因为这些字段不要求旧调用方或旧消费方提供。
"""
from __future__ import annotations

import json
from typing import Any, Mapping, Sequence

_SHAPE_KEYS = (
    "type",
    "const",
    "enum",
    "required",
    "items",
    "additionalProperties",
    "minimum",
    "maximum",
    "exclusiveMinimum",
    "exclusiveMaximum",
    "minLength",
    "maxLength",
    "minItems",
    "maxItems",
    "uniqueItems",
    "pattern",
    "format",
)


def _deref(node: Any, root: Mapping[str, Any]) -> Any:
    if not isinstance(node, Mapping):
        return node
    if "$ref" not in node:
        return node
    ref = str(node.get("$ref") or "")
    if not ref.startswith("#/"):
        return {"$unresolved_ref": ref}
    target: Any = root
    for raw_part in ref[2:].split("/"):
        part = raw_part.replace("~1", "/").replace("~0", "~")
        if not isinstance(target, Mapping) or part not in target:
            return {"$unresolved_ref": ref}
        target = target[part]
    if not isinstance(target, Mapping):
        return {"$unresolved_ref": ref}
    if len(node) == 1:
        return target
    merged = dict(target)
    merged.update({key: value for key, value in node.items() if key != "$ref"})
    return merged


def _branch_fingerprint(node: Any, root: Mapping[str, Any], seen: frozenset[str] = frozenset()) -> Any:
    node = _deref(node, root)
    if not isinstance(node, Mapping):
        return node
    if "$unresolved_ref" in node:
        return {"$unresolved_ref": str(node["$unresolved_ref"])}
    if "anyOf" in node:
        branches = [_branch_fingerprint(item, root, seen) for item in node.get("anyOf") or []]
        return {"anyOf": sorted(branches, key=lambda item: json.dumps(item, sort_keys=True, ensure_ascii=False))}
    if "oneOf" in node:
        branches = [_branch_fingerprint(item, root, seen) for item in node.get("oneOf") or []]
        return {"oneOf": sorted(branches, key=lambda item: json.dumps(item, sort_keys=True, ensure_ascii=False))}
    result: dict[str, Any] = {}
    for key in _SHAPE_KEYS:
        if key not in node:
            continue
        value = node[key]
        if key == "items":
            result[key] = _branch_fingerprint(value, root, seen)
        elif key == "additionalProperties":
            result[key] = _branch_fingerprint(value, root, seen) if isinstance(value, Mapping) else bool(value)
        elif key == "required":
            result[key] = sorted(str(item) for item in (value or []))
        elif key == "enum":
            result[key] = sorted(value, key=lambda item: json.dumps(item, sort_keys=True, ensure_ascii=False))
        else:
            result[key] = value
    properties = node.get("properties")
    if isinstance(properties, Mapping):
        result["properties"] = {
            str(name): _branch_fingerprint(schema, root, seen)
            for name, schema in sorted(properties.items())
        }
    return result


def _add_breaking(
    output: "list[str]",
    path: str,
    code: str,
    *,
    detail: str = "",
) -> None:
    suffix = f"({detail})" if detail else ""
    output.append(f"{path}:{code}{suffix}")


def _compare_schema(
    previous: Any,
    current: Any,
    *,
    previous_root: Mapping[str, Any],
    current_root: Mapping[str, Any],
    path: str,
    direction: str,
    output: "list[str]",
) -> None:
    old = _deref(previous, previous_root)
    new = _deref(current, current_root)
    if not isinstance(old, Mapping) or not isinstance(new, Mapping):
        if _branch_fingerprint(old, previous_root) != _branch_fingerprint(new, current_root):
            _add_breaking(output, path, "schema_type_changed")
        return

    for union_key in ("anyOf", "oneOf"):
        if union_key in old or union_key in new:
            old_fp = _branch_fingerprint(old, previous_root)
            new_fp = _branch_fingerprint(new, current_root)
            if old_fp != new_fp:
                _add_breaking(output, path, f"{union_key}_changed")
            return

    old_type = old.get("type")
    new_type = new.get("type")
    if old_type != new_type:
        _add_breaking(output, path, "type_changed", detail=f"{old_type!r}->{new_type!r}")

    for key in ("const", "enum"):
        if old.get(key) != new.get(key):
            _add_breaking(output, path, f"{key}_changed")

    for key in (
        "minimum", "maximum", "exclusiveMinimum", "exclusiveMaximum",
        "minLength", "maxLength", "minItems", "maxItems", "uniqueItems", "pattern", "format",
    ):
        if old.get(key) != new.get(key):
            _add_breaking(output, path, f"{key}_changed")

    old_properties = old.get("properties")
    new_properties = new.get("properties")
    if isinstance(old_properties, Mapping) or isinstance(new_properties, Mapping):
        old_props = old_properties if isinstance(old_properties, Mapping) else {}
        new_props = new_properties if isinstance(new_properties, Mapping) else {}
        for name in sorted(set(old_props) - set(new_props)):
            _add_breaking(output, f"{path}.{name}", "property_removed")
        old_required = {str(item) for item in (old.get("required") or [])}
        new_required = {str(item) for item in (new.get("required") or [])}
        for name in sorted(new_required - old_required):
            _add_breaking(output, f"{path}.{name}", "required_added")
        for name in sorted(old_required - new_required):
            if direction == "output":
                _add_breaking(output, f"{path}.{name}", "required_removed")
        for name in sorted(set(old_props) & set(new_props)):
            _compare_schema(
                old_props[name], new_props[name],
                previous_root=previous_root, current_root=current_root,
                path=f"{path}.{name}", direction=direction, output=output,
            )

    if "items" in old or "items" in new:
        if "items" in old and "items" in new:
            _compare_schema(
                old.get("items"), new.get("items"),
                previous_root=previous_root, current_root=current_root,
                path=f"{path}[]", direction=direction, output=output,
            )
        elif "items" not in old:
            _add_breaking(output, f"{path}[]", "item_schema_added")
        else:
            _add_breaking(output, f"{path}[]", "item_schema_removed")

    if old.get("additionalProperties") != new.get("additionalProperties"):
        _add_breaking(output, path, "additional_properties_changed")


def breaking_schema_changes(
    previous: Mapping[str, Any],
    current: Mapping[str, Any],
    *,
    direction: str = "input",
) -> "list[str]":
    """返回从 ``previous`` 到 ``current`` 的破坏性 schema 变化。"""
    changes: "list[str]" = []
    _compare_schema(
        previous, current,
        previous_root=previous, current_root=current,
        path="$", direction=direction, output=changes,
    )
    return changes


def breaking_tool_contract_changes(
    previous_tools: Mapping[str, Mapping[str, Any]],
    current_cards: Sequence[Mapping[str, Any]],
) -> "list[str]":
    """比较已锁定工具卡与当前注册表卡，新增工具允许，删除/结构破坏报出。"""
    current_by_name = {
        str(card.get("name") or ""): card
        for card in current_cards
        if isinstance(card, Mapping) and card.get("name")
    }
    changes: "list[str]" = []
    for name in sorted(previous_tools):
        previous = previous_tools.get(name)
        current = current_by_name.get(name)
        if current is None:
            _add_breaking(changes, name, "tool_removed")
            continue
        if not isinstance(previous, Mapping) or not isinstance(current, Mapping):
            _add_breaking(changes, name, "contract_card_invalid")
            continue
        for field, direction in (("input_schema", "input"), ("output_schema", "output")):
            old_schema = previous.get(field)
            new_schema = current.get(field)
            if not isinstance(old_schema, Mapping) or not isinstance(new_schema, Mapping):
                _add_breaking(changes, f"{name}.{field}", "schema_missing")
                continue
            local_changes = breaking_schema_changes(old_schema, new_schema, direction=direction)
            changes.extend(f"{name}.{field}.{item}" for item in local_changes)
        old_output = previous.get("output_schema") if isinstance(previous.get("output_schema"), Mapping) else {}
        new_output = current.get("output_schema") if isinstance(current.get("output_schema"), Mapping) else {}
        for marker, code in (
            ("x-kind", "output_kind_changed"),
            ("x-envelope", "output_envelope_changed"),
            ("x-model-view-max-chars", "model_context_budget_changed"),
            ("x-raw-result", "raw_result_boundary_changed"),
        ):
            if old_output.get(marker) != new_output.get(marker):
                _add_breaking(changes, f"{name}.output_schema", code)
    return changes


__all__ = [
    "breaking_schema_changes",
    "breaking_tool_contract_changes",
]
