"""Agent 工具注册表与 ObservationPack 投影。

本轮只提供**同步只读工具**的通用执行器。业务工具在 ``app.graph.agent_tools`` 中注册；
本模块不 import ``api/`` / ``graph/`` / ``learning/`` / ``rag/``，保持 ``tools/`` 的下层依赖边界。
"""
from __future__ import annotations

import json
import re
import sqlite3
import time
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeoutError
from dataclasses import dataclass, field
from typing import Any, Callable, Mapping, Protocol, Sequence, Literal

from pydantic import BaseModel, ValidationError

from app.core.errors import AppError
from app.core.logging import log_action

TOOL_NAME_PATTERN = re.compile(r"^[a-z][a-z0-9_]*$")
CALL_ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]*$")
MAX_TOOL_NAME_LENGTH = 64
MAX_CALL_ID_LENGTH = 128
MAX_TOTAL_MODEL_CONTEXT_CHARS = 3000

TOOL_ERROR_CODES = frozenset({
    "tool_not_found",
    "invalid_argument",
    "invalid_context",
    "not_found",
    "timeout",
    "dependency_unavailable",
    "observation_budget_exceeded",
    "internal_error",
})


class ToolDefinitionError(ValueError):
    """工具注册形状不合法。"""


class ObservationBudgetExceeded(RuntimeError):
    """单轮 ObservationPack 总预算超限。"""


@dataclass(frozen=True)
class ToolContext:
    """一次工具调用能看到的服务端上下文。

    ``connection`` 是否使用由具体工具决定；不把请求头、凭据或原始 DOM 放进来。
    """

    user_id: str
    page_context: Mapping[str, Any] = field(default_factory=dict)
    connection: "sqlite3.Connection | None" = None
    turn_id: "str | None" = None


@dataclass(frozen=True)
class ToolPayload:
    """工具处理器的内部结果：raw 与模型摘要分开。"""

    raw_result: Mapping[str, Any]
    model_view: Mapping[str, Any]
    evidence_refs: "tuple[str, ...]" = ()


@dataclass(frozen=True)
class ObservationPack:
    """模型可见的工具摘要。"""

    data: Mapping[str, Any]
    evidence_refs: "tuple[str, ...]"
    char_count: int


@dataclass(frozen=True)
class ToolExecution:
    """一次工具调用的稳定结果。"""

    call_id: str
    name: "str | None"
    status: Literal["ok", "failed", "rejected"]
    observation: "ObservationPack | None" = None
    raw_result: "Mapping[str, Any] | None" = None
    error_code: "str | None" = None
    duration_ms: float = 0.0


@dataclass(frozen=True)
class ToolSpec:
    """一个只读工具的定义。"""

    name: str
    input_model: type[BaseModel]
    handler: Callable[[ToolContext, Any], ToolPayload]
    timeout_seconds: float = 3.0
    max_model_context_chars: int = 1500
    requires_connection: bool = False


class AuditSink(Protocol):
    """与 ``core.logging.log_action`` 同签名的审计口。"""

    def __call__(self, action: str, /, **ids: Any) -> Any:
        ...


class ObservationBudget:
    """一次 Agent 回合的工具摘要总预算。"""

    def __init__(self, max_total_chars: int = MAX_TOTAL_MODEL_CONTEXT_CHARS) -> None:
        if max_total_chars < 1:
            raise ValueError("max_total_chars 必须大于 0")
        self.max_total_chars = max_total_chars
        self.total_chars = 0

    def add(self, observation: ObservationPack) -> int:
        total = self.total_chars + observation.char_count
        if total > self.max_total_chars:
            raise ObservationBudgetExceeded(
                f"ObservationPack 合计 {total} 字，超过 {self.max_total_chars} 字预算"
            )
        self.total_chars = total
        return total

    def reset(self) -> None:
        self.total_chars = 0


def canonical_char_count(value: Any) -> int:
    """按稳定 JSON 形状计算模型上下文长度。"""
    return len(json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")))


def fit_list_to_budget(
    base: Mapping[str, Any],
    field: str,
    items: Sequence[Mapping[str, Any]],
    max_chars: int,
) -> "tuple[dict[str, Any], bool]":
    """从前往后保留条目，直到加入下一条会超过模型上下文预算。"""
    selected: "list[Mapping[str, Any]]" = []
    for item in items:
        candidate = {**base, field: [*selected, item]}
        if canonical_char_count(candidate) > max_chars:
            break
        selected.append(item)
    result = {**base, field: selected}
    return result, len(selected) < len(items)


def _unique_refs(values: Sequence[Any]) -> "tuple[str, ...]":
    result: list[str] = []
    for value in values:
        if not isinstance(value, str) or not value or value in result:
            continue
        result.append(value)
    return tuple(result)


class AgentToolRegistry:
    """显式白名单工具注册表。

    ``execute`` 负责把未知工具、非法参数、上下文错误、超时和异常统一映射成可审计的
    ``ToolExecution``。模型层只拿 ``observation``，不得拿 ``raw_result``。
    """

    def __init__(
        self,
        *,
        audit_sink: "AuditSink | None" = None,
        max_total_model_context_chars: int = MAX_TOTAL_MODEL_CONTEXT_CHARS,
        allowed_names: "Sequence[str] | None" = None,
    ) -> None:
        self._specs: "dict[str, ToolSpec]" = {}
        self._audit_sink = audit_sink
        self._allowed_names = frozenset(allowed_names) if allowed_names is not None else None
        self.budget = ObservationBudget(max_total_model_context_chars)

    def register(self, spec: ToolSpec) -> None:
        if not isinstance(spec, ToolSpec):
            raise ToolDefinitionError("只能注册 ToolSpec")
        if (not isinstance(spec.name, str) or len(spec.name) > MAX_TOOL_NAME_LENGTH
                or not TOOL_NAME_PATTERN.fullmatch(spec.name)):
            raise ToolDefinitionError(f"工具名不合法: {spec.name!r}")
        if self._allowed_names is not None and spec.name not in self._allowed_names:
            raise ToolDefinitionError(f"工具不在当前契约白名单: {spec.name!r}")
        if spec.name in self._specs:
            raise ToolDefinitionError(f"工具重复注册: {spec.name!r}")
        if not isinstance(spec.input_model, type) or not issubclass(spec.input_model, BaseModel):
            raise ToolDefinitionError(f"工具 {spec.name} 的 input_model 必须是 Pydantic BaseModel 子类")
        if not callable(spec.handler):
            raise ToolDefinitionError(f"工具 {spec.name} 的 handler 必须可调用")
        if spec.timeout_seconds <= 0:
            raise ToolDefinitionError(f"工具 {spec.name} 的 timeout 必须大于 0")
        if spec.max_model_context_chars < 1:
            raise ToolDefinitionError(f"工具 {spec.name} 的上下文预算必须大于 0")
        self._specs[spec.name] = spec

    def names(self) -> "tuple[str, ...]":
        return tuple(sorted(self._specs))

    def get(self, name: str) -> "ToolSpec | None":
        return self._specs.get(name)

    def execute(
        self,
        call_id: str,
        name: str,
        arguments: Mapping[str, Any],
        context: ToolContext,
    ) -> ToolExecution:
        started = time.perf_counter()
        if (
            not isinstance(call_id, str)
            or not call_id
            or len(call_id) > MAX_CALL_ID_LENGTH
            or not CALL_ID_PATTERN.fullmatch(call_id)
        ):
            return self._finish(
                call_id=str(call_id), name=name, status="rejected",
                error_code="invalid_argument", started=started, context=context,
            )
        if not isinstance(context, ToolContext) or not str(context.user_id or "").strip():
            return self._finish(
                call_id=call_id, name=name, status="rejected",
                error_code="invalid_context", started=started, context=None,
            )
        spec = self._specs.get(name)
        if spec is None:
            return self._finish(
                call_id=call_id, name=name, status="rejected",
                error_code="tool_not_found", started=started, context=context,
            )
        if spec.requires_connection and context.connection is None:
            return self._finish(
                call_id=call_id, name=name, status="rejected",
                error_code="invalid_context", started=started, context=context,
            )
        if not isinstance(arguments, Mapping):
            return self._finish(
                call_id=call_id, name=name, status="rejected",
                error_code="invalid_argument", started=started, context=context,
            )
        try:
            validated = spec.input_model.model_validate(dict(arguments))
        except ValidationError:
            return self._finish(
                call_id=call_id, name=name, status="rejected",
                error_code="invalid_argument", started=started, context=context,
            )

        executor = ThreadPoolExecutor(max_workers=1)
        future = executor.submit(spec.handler, context, validated)
        try:
            payload = future.result(timeout=spec.timeout_seconds)
        except FutureTimeoutError:
            future.cancel()
            return self._finish(
                call_id=call_id, name=name, status="failed",
                error_code="timeout", started=started, context=context,
            )
        except AppError as exc:
            mapped = _map_app_error(exc.code)
            return self._finish(
                call_id=call_id,
                name=name,
                status="rejected" if mapped == "invalid_argument" else "failed",
                error_code=mapped,
                started=started,
                context=context,
            )
        except Exception:
            return self._finish(
                call_id=call_id, name=name, status="failed",
                error_code="internal_error", started=started, context=context,
            )
        finally:
            # 超时后不再等待只读线程；不承诺杀掉已启动的线程（Python 可移植语义）。
            executor.shutdown(wait=False, cancel_futures=True)

        if not isinstance(payload, ToolPayload):
            return self._finish(
                call_id=call_id, name=name, status="failed",
                error_code="internal_error", started=started, context=context,
            )
        try:
            char_count = canonical_char_count(dict(payload.model_view))
        except (TypeError, ValueError):
            return self._finish(
                call_id=call_id, name=name, status="failed",
                error_code="internal_error", started=started, context=context,
            )
        if char_count > spec.max_model_context_chars:
            return self._finish(
                call_id=call_id, name=name, status="failed",
                error_code="observation_budget_exceeded", started=started, context=context,
            )
        observation = ObservationPack(
            data=dict(payload.model_view),
            evidence_refs=_unique_refs(payload.evidence_refs),
            char_count=char_count,
        )
        raw_result = dict(payload.raw_result) if isinstance(payload.raw_result, Mapping) else None
        return self._finish(
            call_id=call_id, name=name, status="ok",
            observation=observation, raw_result=raw_result,
            started=started, context=context,
        )

    def _finish(
        self,
        *,
        call_id: str,
        name: "str | None",
        status: Literal["ok", "failed", "rejected"],
        started: float,
        context: "ToolContext | None",
        observation: "ObservationPack | None" = None,
        raw_result: "Mapping[str, Any] | None" = None,
        error_code: "str | None" = None,
    ) -> ToolExecution:
        audit_error = None
        if self._audit_sink is not None:
            fields: "dict[str, Any]" = {
                "tool_id": name or "unknown",
                "call_id": call_id,
                "status": status,
                "reason": error_code or "ok",
            }
            if context is not None and context.turn_id:
                fields["turn_id"] = context.turn_id
            try:
                self._audit_sink("agent.tool", **fields)
            except Exception:
                audit_error = "internal_error"
        if audit_error is not None and status == "ok":
            status = "failed"
            error_code = audit_error
            observation = None
            raw_result = None
        return ToolExecution(
            call_id=call_id,
            name=name,
            status=status,
            observation=observation,
            raw_result=raw_result,
            error_code=error_code,
            duration_ms=round((time.perf_counter() - started) * 1000, 3),
        )


def _map_app_error(code: str) -> str:
    if code in {"invalid_argument", "not_found", "dependency_unavailable"}:
        return code
    return "internal_error"


def default_audit_sink(action: str, /, **ids: Any) -> Any:
    """生产默认审计口；测试可注入只记录内存的 sink。"""
    return log_action(action, **ids)


__all__ = [
    "AgentToolRegistry",
    "AuditSink",
    "ObservationBudget",
    "ObservationBudgetExceeded",
    "ObservationPack",
    "TOOL_ERROR_CODES",
    "ToolContext",
    "ToolDefinitionError",
    "ToolExecution",
    "ToolPayload",
    "ToolSpec",
    "canonical_char_count",
    "default_audit_sink",
    "fit_list_to_budget",
]