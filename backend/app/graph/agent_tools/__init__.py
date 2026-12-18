"""Agent 工具注册入口。

B5.0～B5.2 只启用 7 个只读工具；后续 B5.3 再注册提案和产物工具。
"""
from __future__ import annotations

from app.tools.agent import AgentToolRegistry, AuditSink, default_audit_sink

from .course import COURSE_TOOL_SPECS
from .learning import LEARNING_TOOL_SPECS

ENABLED_TOOL_NAMES = (
    "search_course_evidence",
    "get_course_map",
    "get_course_context",
    "get_learning_snapshot",
    "query_case_catalog",
    "get_case",
    "query_visualization_catalog",
)


def build_agent_tool_registry(*, audit_sink: "AuditSink | None" = None) -> AgentToolRegistry:
    """构造当前已启用的只读工具注册表。"""
    registry = AgentToolRegistry(audit_sink=audit_sink or default_audit_sink, allowed_names=ENABLED_TOOL_NAMES)
    for spec in COURSE_TOOL_SPECS + LEARNING_TOOL_SPECS:
        registry.register(spec)
    if registry.names() != tuple(sorted(ENABLED_TOOL_NAMES)):
        raise RuntimeError("已启用工具清单与注册表不一致")
    registry.validate_contracts()
    return registry


__all__ = ["ENABLED_TOOL_NAMES", "build_agent_tool_registry"]