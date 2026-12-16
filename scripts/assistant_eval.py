#!/usr/bin/env python3
"""D3-B Agent 模式分层测评运行器。

两类运行：
- 默认离线规则评测（不触网）：把 `content/eval/assistant/cases.json` 逐条跑过
  `detect_intent_candidates` 与 `DeterministicPlannerAdapter`，校验
  contract 层（当前基线）并展示 target 层差距。
- `--live` 在线评测：对运行中的正式服务逐条 `POST /api/assistant/turn`，收集 SSE 帧，
  校验意图、工具调用、终态、引用检查与延迟。

契约：报告只含 case_id、类别、判定、实际意图/工具名与延迟，不回显回答正文与凭据。
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = REPO_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

DEFAULT_CASES = REPO_ROOT / "content" / "eval" / "assistant" / "cases.json"
DEFAULT_PAGE_CONTEXT = {"route": "#/assistant"}
CATEGORIES = ("normal_chat", "tool_call", "mixed", "colloquial_mixed", "hidden_semantics")
CATEGORY_LABELS = {
    "normal_chat": "正常交流",
    "tool_call": "调用工具",
    "mixed": "混合任务",
    "colloquial_mixed": "口语化混合任务",
    "hidden_semantics": "隐藏语义",
}
TIERS = ("contract", "target")
INTENTS = (
    "greeting", "course_question", "learning_status", "learning_plan",
    "case", "visualization", "checkpoint", "unrelated", "conversation", "clarification",
)
INTENT_LABELS = {
    "greeting": "问候",
    "course_question": "课程问题",
    "learning_status": "学情查询",
    "learning_plan": "学习计划",
    "case": "案例",
    "visualization": "可视化",
    "checkpoint": "检查题",
    "unrelated": "无关问题",
    "conversation": "日常对话",
    "clarification": "澄清",
}
DEFAULT_ACCEPT_STATUS = ("ok",)


class EvalDataError(ValueError):
    """测评集或命令行参数不合法。"""


# --------------------------------------------------------------------------- #
# 数据集加载与校验
# --------------------------------------------------------------------------- #
def load_suite(path: "str | Path" = DEFAULT_CASES) -> "dict[str, Any]":
    target = Path(path)
    if not target.exists():
        raise EvalDataError(f"测评集不存在：{target}")
    try:
        document = json.loads(target.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise EvalDataError(f"测评集不是合法 JSON：{exc}") from exc
    if not isinstance(document, Mapping):
        raise EvalDataError("测评集顶层必须是对象")
    validate_suite(document)
    return dict(document)


def _registered_tool_names() -> "tuple[str, ...]":
    from app.graph.agent_tools import ENABLED_TOOL_NAMES
    return tuple(ENABLED_TOOL_NAMES)


def validate_suite(document: Mapping[str, Any]) -> None:
    suite = document.get("suite")
    if not isinstance(suite, str) or not suite.strip():
        raise EvalDataError("suite 必须是非空字符串")
    cases = document.get("cases")
    if not isinstance(cases, list) or not cases:
        raise EvalDataError("cases 必须是非空数组")
    tool_names = set(_registered_tool_names())
    seen: "set[str]" = set()
    for index, case in enumerate(cases):
        if not isinstance(case, Mapping):
            raise EvalDataError(f"cases[{index}] 必须是对象")
        case_id = case.get("case_id")
        if not isinstance(case_id, str) or not case_id.strip():
            raise EvalDataError(f"cases[{index}].case_id 必须是非空字符串")
        if case_id in seen:
            raise EvalDataError(f"case_id 重复：{case_id}")
        seen.add(case_id)
        if case.get("category") not in CATEGORIES:
            raise EvalDataError(f"{case_id}: category 必须是 {CATEGORIES} 之一")
        if case.get("tier") not in TIERS:
            raise EvalDataError(f"{case_id}: tier 必须是 {TIERS} 之一")
        message = case.get("message")
        if not isinstance(message, str) or not message.strip():
            raise EvalDataError(f"{case_id}: message 必须是非空字符串")
        page_context = case.get("page_context")
        if not isinstance(page_context, Mapping) or not page_context.get("route"):
            raise EvalDataError(f"{case_id}: page_context 必须包含 route")
        rule = case.get("rule")
        if not isinstance(rule, Mapping):
            raise EvalDataError(f"{case_id}: rule 必须是对象")
        primary = rule.get("primary_intent")
        if primary is not None and primary not in INTENTS:
            raise EvalDataError(f"{case_id}: rule.primary_intent 非法：{primary!r}")
        required = rule.get("required_intents", [])
        if not isinstance(required, list) or any(item not in INTENTS for item in required):
            raise EvalDataError(f"{case_id}: rule.required_intents 含非法意图")
        needs_planner = rule.get("needs_planner")
        if needs_planner is not None and not isinstance(needs_planner, bool):
            raise EvalDataError(f"{case_id}: rule.needs_planner 必须是布尔值或 null")
        tools = rule.get("tools", [])
        if not isinstance(tools, list) or any(item not in tool_names for item in tools):
            raise EvalDataError(f"{case_id}: rule.tools 含未注册工具")
        if rule.get("tools_mode", "exact") not in {"exact", "contains"}:
            raise EvalDataError(f"{case_id}: rule.tools_mode 只能是 exact 或 contains")
        live = case.get("live")
        if not isinstance(live, Mapping):
            raise EvalDataError(f"{case_id}: live 必须是对象")
        accept_intents = live.get("accept_intents")
        if accept_intents is not None and (
            not isinstance(accept_intents, list) or any(item not in INTENTS for item in accept_intents)
        ):
            raise EvalDataError(f"{case_id}: live.accept_intents 含非法意图")
        for key in ("must_call_tools",):
            values = live.get(key, [])
            if not isinstance(values, list) or any(item not in tool_names for item in values):
                raise EvalDataError(f"{case_id}: live.{key} 含未注册工具")
        statuses = live.get("accept_status", list(DEFAULT_ACCEPT_STATUS))
        if not isinstance(statuses, list) or any(item not in {"ok", "partial", "evidence_only", "empty"} for item in statuses):
            raise EvalDataError(f"{case_id}: live.accept_status 含非法状态")
        min_chars = live.get("min_answer_chars", 1)
        if not isinstance(min_chars, int) or min_chars < 0:
            raise EvalDataError(f"{case_id}: live.min_answer_chars 必须是非负整数")


def filter_cases(
    cases: Sequence[Mapping[str, Any]],
    *,
    categories: "Sequence[str] | None" = None,
    case_ids: "Sequence[str] | None" = None,
) -> "list[Mapping[str, Any]]":
    selected = list(cases)
    if categories:
        wanted = set(categories)
        selected = [case for case in selected if case["category"] in wanted]
    if case_ids:
        wanted_ids = set(case_ids)
        selected = [case for case in selected if case["case_id"] in wanted_ids]
    return selected


# --------------------------------------------------------------------------- #
# 离线规则评测
# --------------------------------------------------------------------------- #
def evaluate_rule_case(case: Mapping[str, Any]) -> "dict[str, Any]":
    import asyncio

    from app.graph.assistant_planning import detect_intent_candidates, intent_names
    from app.graph.assistant_planner import DeterministicPlannerAdapter, PlanRequest
    from app.graph.assistant_task import TaskPlan

    message = str(case["message"])
    page_context = dict(case.get("page_context") or DEFAULT_PAGE_CONTEXT)
    candidates = detect_intent_candidates(message, page_context)
    names = intent_names(candidates)
    primary = candidates[0].intent if candidates else None
    # 这是离线指标字段：记录规则提示是否需要模型（不再参与运行时控制）。
    needs_planner = bool(
        primary not in {"conversation", "greeting"}
        and (
            not candidates
            or primary in {"clarification", "unrelated"}
            or any(item.confidence != "high" for item in candidates)
        )
    )
    request = PlanRequest(
        message=message,
        history=[],
        page_context=page_context,
        rule_hints=candidates,
        signals={},
        task_plan=TaskPlan(),
        available_tools=(),
        remaining_tool_calls=3,
    )
    outcome = asyncio.run(DeterministicPlannerAdapter().propose(request, validate=lambda _decision: []))
    tools = [call.name for call in outcome.decision.tool_calls] if outcome.decision is not None else []
    expect = case["rule"]
    reasons: "list[str]" = []
    if expect.get("primary_intent") is not None and primary != expect["primary_intent"]:
        reasons.append(f"primary={primary} 期望 {expect['primary_intent']}")
    missing_intents = [item for item in expect.get("required_intents", []) if item not in names]
    if missing_intents:
        reasons.append("缺意图 " + ",".join(missing_intents))
    expected_planner = expect.get("needs_planner")
    if expected_planner is not None and needs_planner != expected_planner:
        reasons.append(f"needs_planner={needs_planner} 期望 {expected_planner}")
    want_tools = list(expect.get("tools") or [])
    mode = expect.get("tools_mode", "exact")
    if mode == "exact":
        if tools != want_tools:
            reasons.append(f"tools={tools} 期望 {want_tools}")
    else:
        missing_tools = [item for item in want_tools if item not in tools]
        if missing_tools:
            reasons.append("缺工具 " + ",".join(missing_tools))
    return {
        "case_id": case["case_id"],
        "category": case["category"],
        "tier": case["tier"],
        "passed": not reasons,
        "reasons": reasons,
        "actual": {
            "primary_intent": primary,
            "intents": names,
            "needs_planner": needs_planner,
            "tools": tools,
        },
    }


# --------------------------------------------------------------------------- #
# 在线 Agent SSE 评测
# --------------------------------------------------------------------------- #
class LiveSettings:
    def __init__(
        self,
        *,
        base_url: str,
        token: str,
        model_key: str,
        endpoint: Mapping[str, Any],
        timeout: float,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.token = token
        self.model_key = model_key
        self.endpoint = dict(endpoint)
        self.timeout = timeout


def _request_json(
    method: str,
    url: str,
    *,
    headers: "Mapping[str, str] | None" = None,
    body: "Mapping[str, Any] | None" = None,
    timeout: float = 30.0,
) -> "tuple[int, dict[str, Any]]":
    data = None if body is None else json.dumps(body, ensure_ascii=False).encode("utf-8")
    request = urllib.request.Request(url, data=data, method=method, headers=dict(headers or {}))
    if data is not None:
        request.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read().decode("utf-8", "replace")
            payload = json.loads(raw) if raw.strip() else {}
            return int(getattr(response, "status", 200)), payload
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", "replace")
        try:
            payload = json.loads(raw)
        except json.JSONDecodeError:
            payload = {"message": raw[:300]}
        return int(exc.code), payload


def login_token(base_url: str, username: str, password: str) -> str:
    status, body = _request_json(
        "POST",
        base_url.rstrip("/") + "/api/auth/login",
        body={"username": username, "password": password},
    )
    token = body.get("token") if isinstance(body, Mapping) else None
    if status != 200 or not isinstance(token, str) or not token:
        raise EvalDataError(f"登录失败（HTTP {status}）：请检查 --username/--password")
    return token


def assistant_config(base_url: str, token: str) -> "dict[str, Any]":
    status, body = _request_json(
        "GET",
        base_url.rstrip("/") + "/api/assistant/config",
        headers={"Authorization": f"Bearer {token}"},
    )
    if status != 200 or not isinstance(body, Mapping):
        raise EvalDataError(f"读取 /api/assistant/config 失败（HTTP {status}）")
    return dict(body)


def _stream_turn(settings: LiveSettings, body: Mapping[str, Any]) -> "tuple[list[dict[str, Any]], float, str]":
    request = urllib.request.Request(
        settings.base_url + "/api/assistant/turn",
        data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
        method="POST",
        headers={
            "Content-Type": "application/json",
            "Accept": "text/event-stream",
            "Authorization": f"Bearer {settings.token}",
            "X-Model-Key": settings.model_key,
        },
    )
    frames: "list[dict[str, Any]]" = []
    started = time.perf_counter()
    try:
        with urllib.request.urlopen(request, timeout=settings.timeout) as response:
            for raw in response:
                line = raw.decode("utf-8", "replace").strip()
                if not line.startswith("data:"):
                    continue
                payload = line[5:].strip()
                if not payload:
                    continue
                try:
                    frame = json.loads(payload)
                except json.JSONDecodeError:
                    continue
                if isinstance(frame, Mapping):
                    frames.append(dict(frame))
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", "replace")[:300]
        return frames, (time.perf_counter() - started) * 1000.0, f"HTTP {exc.code}: {raw}"
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        return frames, (time.perf_counter() - started) * 1000.0, f"连接失败：{exc}"
    return frames, (time.perf_counter() - started) * 1000.0, ""


def summarize_frames(frames: Sequence[Mapping[str, Any]]) -> "dict[str, Any]":
    intents: "list[str]" = []
    plans: "list[dict[str, Any]]" = []
    tools: "list[str]" = []
    ok_tools: "list[str]" = []
    verification_ok: "bool | None" = None
    done: "Mapping[str, Any] | None" = None
    error: "Mapping[str, Any] | None" = None
    deltas: "list[str]" = []
    artifacts: "dict[str, int]" = {}
    visible_resource_cards = 0

    def add_intent(name: Any) -> None:
        if isinstance(name, str) and name and name not in intents:
            intents.append(name)

    for frame in frames:
        event_type = str(frame.get("type") or "")
        payload = frame.get("payload") if isinstance(frame.get("payload"), Mapping) else {}
        if event_type == "plan":
            plans.append({
                "intent": payload.get("intent"),
                "secondary_intents": list(payload.get("secondary_intents") or []),
                "reason": payload.get("reason"),
                "summary": payload.get("summary"),
                "replanned": bool(payload.get("replanned")),
            })
            add_intent(payload.get("intent"))
            for item in payload.get("secondary_intents") or []:
                add_intent(item)
        elif event_type == "tool.call":
            name = payload.get("tool")
            if isinstance(name, str) and name:
                tools.append(name)
        elif event_type == "tool.result":
            if payload.get("ok") is True:
                name = payload.get("tool")
                if isinstance(name, str) and name and name not in ok_tools:
                    ok_tools.append(name)
        elif event_type == "artifact":
            artifact = payload.get("payload") if isinstance(payload.get("payload"), Mapping) else {}
            kind = str(artifact.get("artifact_kind") or payload.get("kind") or "")
            if kind:
                artifacts[kind] = artifacts.get(kind, 0) + 1
            inner = artifact.get("payload") if isinstance(artifact.get("payload"), Mapping) else {}
            if kind in {"case", "visualization"}:
                visible_resource_cards += 1
            elif kind == "tool_result" and str(inner.get("tool") or "") in {"query_case_catalog", "query_visualization_catalog"}:
                visible_resource_cards += 1
        elif event_type == "verification.report":
            verification_ok = bool(payload.get("ok", (payload.get("report") or {}).get("passed")))
        elif event_type == "node.delta":
            deltas.append(str(payload.get("text") or ""))
        elif event_type == "done":
            done = payload
        elif event_type == "error":
            error = payload
    answer = str((done or {}).get("final_answer") or "".join(deltas))
    return {
        "intents": intents,
        "plans": plans,
        "tools": tools,
        "ok_tools": ok_tools,
        "verification_ok": verification_ok,
        "status": (done or {}).get("status"),
        "model_status": (done or {}).get("model_status"),
        "answer_chars": len(answer.strip()),
        "error": error.get("code") if isinstance(error, Mapping) else None,
        "artifacts": artifacts,
        "visible_resource_cards": visible_resource_cards,
    }


def _session_id(case_id: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_.:-]", "_", case_id)[:96]
    return f"eval_{cleaned}_{int(time.time())}"[:128]


def evaluate_live_case(
    case: Mapping[str, Any],
    settings: LiveSettings,
) -> "dict[str, Any]":
    page_context = dict(case.get("page_context") or DEFAULT_PAGE_CONTEXT)
    endpoint = dict(settings.endpoint)
    endpoint["context_window"] = endpoint.get("context_window") or None
    endpoint = {key: value for key, value in endpoint.items() if value is not None}
    body = {
        "contract_type": "assistant_turn_request",
        "session_id": _session_id(str(case["case_id"])),
        "message": case["message"],
        "page_context": page_context,
        "endpoint": endpoint,
    }
    frames, latency_ms, transport_error = _stream_turn(settings, body)
    summary = summarize_frames(frames)
    expect = case.get("live") or {}
    reasons: "list[str]" = []
    if transport_error:
        reasons.append(transport_error)
    elif not frames:
        reasons.append("没有收到 SSE 帧")
    accept_intents = expect.get("accept_intents")
    if accept_intents:
        if not any(intent in accept_intents for intent in summary["intents"]):
            reasons.append(f"意图={summary['intents']} 不在 {list(accept_intents)}")
    missing_tools = [item for item in expect.get("must_call_tools", []) if item not in summary["tools"]]
    if missing_tools:
        reasons.append("未调用工具 " + ",".join(missing_tools))
    if expect.get("must_not_call_tools") and summary["tools"]:
        reasons.append("不应调用工具却调用了 " + ",".join(summary["tools"]))
    accept_status = list(expect.get("accept_status") or DEFAULT_ACCEPT_STATUS)
    if summary["status"] not in accept_status:
        reasons.append(f"status={summary['status']} 不在 {accept_status}")
    if summary["error"]:
        reasons.append(f"error={summary['error']}")
    min_chars = int(expect.get("min_answer_chars", 1))
    if summary["answer_chars"] < min_chars:
        reasons.append(f"回答过短（{summary['answer_chars']} < {min_chars}）")
    if expect.get("require_verification", True) and summary["verification_ok"] is not True:
        reasons.append("verification 未通过")
    return {
        "case_id": case["case_id"],
        "category": case["category"],
        "tier": case["tier"],
        "passed": not reasons,
        "reasons": reasons,
        "latency_ms": round(latency_ms, 1),
        "actual": {
            "intents": summary["intents"],
            "tools": summary["tools"],
            "tool_calls": len(summary["tools"]),
            "plans": len(summary["plans"]),
            "replanned": any(plan.get("replanned") for plan in summary["plans"]),
            "status": summary["status"],
            "model_status": summary["model_status"],
            "answer_chars": summary["answer_chars"],
            "artifacts": summary["artifacts"],
            "visible_resource_cards": summary["visible_resource_cards"],
        },
    }


# --------------------------------------------------------------------------- #
# 汇总与输出
# --------------------------------------------------------------------------- #
def _summarize(results: Sequence[Mapping[str, Any]]) -> "dict[str, Any]":
    by_category: "dict[str, dict[str, int]]" = {}
    by_tier: "dict[str, dict[str, int]]" = {}
    for result in results:
        for bucket, key in ((by_category, result["category"]), (by_tier, result["tier"])):
            entry = bucket.setdefault(key, {"total": 0, "passed": 0})
            entry["total"] += 1
            entry["passed"] += 1 if result["passed"] else 0
    total = len(results)
    passed = sum(1 for item in results if item["passed"])
    tool_counts = [len(result.get("actual", {}).get("tools") or []) for result in results]
    visible_cards = sum(
        int(result.get("actual", {}).get("visible_resource_cards") or 0) for result in results
    )
    latencies = [result["latency_ms"] for result in results if isinstance(result.get("latency_ms"), (int, float))]
    summary: "dict[str, Any]" = {
        "total": total,
        "passed": passed,
        "failed": total - passed,
        "pass_rate": round(passed / total, 4) if total else 0.0,
        "by_category": by_category,
        "by_tier": by_tier,
        "avg_tool_calls": round(sum(tool_counts) / total, 2) if total else 0.0,
        "visible_resource_cards": visible_cards,
    }
    if latencies:
        summary["avg_latency_ms"] = round(sum(latencies) / len(latencies), 1)
    return summary


def _select_cases(document: Mapping[str, Any], args: argparse.Namespace) -> "list[Mapping[str, Any]]":
    cases = filter_cases(document["cases"], categories=args.category, case_ids=args.case_id)
    if not cases:
        raise EvalDataError("筛选后没有可运行的 case")
    return cases


def _print_results(results: Sequence[Mapping[str, Any]], summary: Mapping[str, Any], *, live: bool) -> None:
    for result in results:
        mark = "PASS" if result["passed"] else ("FAIL" if result["tier"] == "contract" else "GAP ")
        actual = result["actual"]
        if live:
            detail = (
                f"intent={actual.get('intents')} tools={actual.get('tools')} "
                f"plans={actual.get('plans')} replanned={actual.get('replanned')} "
                f"cards={actual.get('visible_resource_cards')} status={actual.get('status')} "
                f"latency={result.get('latency_ms')}ms"
            )
        else:
            detail = (
                f"intent={actual.get('primary_intent')} candidates={actual.get('intents')} "
                f"planner={actual.get('needs_planner')} tools={actual.get('tools')}"
            )
        reason = "" if not result["reasons"] else "  <- " + "；".join(result["reasons"])
        print(f"[{mark}] {result['case_id']:<8} {result['category']}/{result['tier']:<8} {detail}{reason}")
    print("-" * 72)
    for category in CATEGORIES:
        entry = summary["by_category"].get(category)
        if not entry:
            continue
        print(f"  {CATEGORY_LABELS[category]:<10} {entry['passed']}/{entry['total']}")
    contract = summary["by_tier"].get("contract", {"total": 0, "passed": 0})
    target = summary["by_tier"].get("target", {"total": 0, "passed": 0})
    print(
        f"  合计 {summary['passed']}/{summary['total']}（{summary['pass_rate'] * 100:.1f}%）"
        f" · contract {contract['passed']}/{contract['total']}"
        f" · target {target['passed']}/{target['total']}"
        f" · avg_tools {summary.get('avg_tool_calls', 0)}"
        f" · visible_cards {summary.get('visible_resource_cards', 0)}"
    )


def _write_report(path: "str | Path", payload: Mapping[str, Any]) -> None:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main(argv: "Sequence[str] | None" = None) -> int:
    parser = argparse.ArgumentParser(description="D3-B Agent 模式分层测评运行器")
    parser.add_argument("--cases", default=str(DEFAULT_CASES), help="测评集 JSON 路径")
    parser.add_argument("--category", action="append", choices=CATEGORIES, help="只跑指定类别（可重复）")
    parser.add_argument("--case-id", action="append", help="只跑指定 case_id（可重复）")
    parser.add_argument("--strict", action="store_true", help="离线模式下 target 层失败也判失败")
    parser.add_argument("--json-out", default="", help="把不含回答正文的报告写到 JSON 文件")
    parser.add_argument("--live", action="store_true", help="对运行中的正式服务跑在线 Agent 评测")
    parser.add_argument("--base-url", default=os.environ.get("PROBCREW_EVAL_BASE_URL", "http://127.0.0.1:8000"))
    parser.add_argument("--token", default=os.environ.get("PROBCREW_EVAL_TOKEN", ""))
    parser.add_argument("--username", default=os.environ.get("PROBCREW_EVAL_USERNAME", ""))
    parser.add_argument("--password", default=os.environ.get("PROBCREW_EVAL_PASSWORD", ""))
    parser.add_argument("--provider", default=os.environ.get("PROBCREW_EVAL_PROVIDER", "deepseek"))
    parser.add_argument("--model", default=os.environ.get("PROBCREW_EVAL_MODEL", ""))
    parser.add_argument("--endpoint-base-url", default=os.environ.get("PROBCREW_EVAL_ENDPOINT_BASE_URL", ""))
    parser.add_argument("--model-key-env", default="PROBCREW_EVAL_MODEL_KEY", help="保存模型 Key 的环境变量名")
    parser.add_argument("--timeout", type=float, default=120.0, help="在线单条超时秒数")
    args = parser.parse_args(list(argv) if argv is not None else None)

    try:
        document = load_suite(args.cases)
        cases = _select_cases(document, args)
    except EvalDataError as exc:
        print(f"[配置错误] {exc}", file=sys.stderr)
        return 2

    if not args.live:
        results = [evaluate_rule_case(case) for case in cases]
        summary = _summarize(results)
        _print_results(results, summary, live=False)
        contract = summary["by_tier"].get("contract", {"total": 0, "passed": 0})
        should_fail = contract["passed"] < contract["total"] or (args.strict and summary["failed"] > 0)
        if args.json_out:
            _write_report(args.json_out, {
                "suite": document["suite"], "mode": "offline",
                "generated_at": datetime.now(timezone.utc).isoformat(),
                "summary": summary, "results": results,
            })
        target = summary["by_tier"].get("target", {"total": 0, "passed": 0})
        contract_gap = contract["total"] - contract["passed"]
        target_gap = target["total"] - target["passed"]
        print("结论：contract 层" + ("有失败" if contract_gap else "全部通过") + f"；target 层差距 {target_gap} 条。")
        return 1 if should_fail else 0

    token = args.token
    if not token:
        if not args.username or not args.password:
            print("[配置错误] --live 需要 --token，或同时提供 --username 与 --password（或对应环境变量）", file=sys.stderr)
            return 2
        try:
            token = login_token(args.base_url, args.username, args.password)
        except EvalDataError as exc:
            print(f"[配置错误] {exc}", file=sys.stderr)
            return 2
    if not args.model or not args.endpoint_base_url:
        print("[配置错误] --live 需要 --model 与 --endpoint-base-url", file=sys.stderr)
        return 2
    model_key = os.environ.get(args.model_key_env, "")
    if not model_key:
        print(f"[配置错误] 未找到模型 Key：请设置环境变量 {args.model_key_env}", file=sys.stderr)
        return 2
    try:
        config = assistant_config(args.base_url, token)
    except EvalDataError as exc:
        print(f"[配置错误] {exc}", file=sys.stderr)
        return 2
    if config.get("mode") != "agent":
        print(f"[配置错误] 当前服务未启用 Agent 模式：{config}", file=sys.stderr)
        return 2
    settings = LiveSettings(
        base_url=args.base_url, token=token, model_key=model_key,
        endpoint={
            "provider": args.provider, "model": args.model, "base_url": args.endpoint_base_url,
        },
        timeout=args.timeout,
    )
    results = [evaluate_live_case(case, settings) for case in cases]
    summary = _summarize(results)
    _print_results(results, summary, live=True)
    if args.json_out:
        _write_report(args.json_out, {
            "suite": document["suite"], "mode": "live",
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "planner_mode": config.get("planner_mode"),
            "summary": summary, "results": results,
        })
    return 0 if summary["failed"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())

