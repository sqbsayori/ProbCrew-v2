#!/usr/bin/env python3
"""D3-B 在线 Agent 延迟分阶段探针。

脚本对运行中的正式服务发送 `/api/assistant/turn` 请求，并按 SSE 帧到达顺序拆分：

- 连接与鉴权：请求开始到 `run.start`
- 规划与上下文：`run.start` 到 `plan`，以及每次重规划
- 工具执行：`tool.call` 到 `tool.result`
- 成文首字等待：最后一次规划/工具到首个 `node.delta`
- 正文流式输出：首个到最后一个 `node.delta`
- 校验收口：最后一个 `node.delta` 到 `done`
- 其他：剩余未归因间隔

报告不包含回答正文、登录 Token 或模型 Key。
"""
from __future__ import annotations

import argparse
import json
import os
import re
import statistics
import sys
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Sequence

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import assistant_eval as eval_runner  # noqa: E402


#: 默认跑 12 条代表性用例：覆盖五类、0–3 个工具、单次规划与重规划。
DEFAULT_CASE_IDS = (
    "chat_01",
    "chat_09",
    "tool_02",
    "tool_05",
    "tool_08",
    "tool_01",
    "mix_01",
    "mix_04",
    "hid_01",
    "col_02",
    "col_05",
    "col_07",
)

SUMMARY_KEYS = (
    "total_ms",
    "connect_ms",
    "planning_ms",
    "tool_wall_ms",
    "tool_server_ms",
    "compose_ttft_ms",
    "compose_stream_ms",
    "post_stream_ms",
    "other_ms",
    "answer_chars",
    "plans",
    "tool_count",
)


@dataclass(frozen=True)
class ProbeSettings:
    base_url: str
    token: str
    model_key: str
    endpoint: dict[str, Any]
    timeout: float = 120.0


TimedFrame = tuple[float, Mapping[str, Any]]


def _payload(frame: Mapping[str, Any]) -> Mapping[str, Any]:
    value = frame.get("payload")
    return value if isinstance(value, Mapping) else {}


def _round(value: float | None, digits: int = 1) -> float | None:
    if value is None:
        return None
    return round(float(value), digits)


def measure_timed_frames(
    timed_frames: Sequence[TimedFrame],
    total_ms: float,
    *,
    transport_error: str = "",
) -> dict[str, Any]:
    """把带相对到达时间的 SSE 帧投影为阶段耗时，不保留回答正文。"""
    connect_ms: float | None = None
    planning_ms = 0.0
    tool_wall_ms = 0.0
    tool_server_ms = 0.0
    compose_ttft_ms: float | None = None
    compose_stream_ms: float | None = None
    post_stream_ms: float | None = None

    phase_boundary = 0.0
    first_delta: float | None = None
    last_delta: float | None = None
    done_ms: float | None = None
    final_answer: str | None = None

    active_calls: dict[str, float] = {}
    tool_names: list[str] = []
    intents: list[str] = []
    plan_count = 0
    replanned = False
    streamed_chars = 0
    status = "error"
    model_status: str | None = None
    error_code: str | None = None

    for raw_time, frame in timed_frames:
        at_ms = max(0.0, float(raw_time))
        event_type = str(frame.get("type") or "")
        payload = _payload(frame)

        if event_type == "run.start":
            if connect_ms is None:
                connect_ms = at_ms
                phase_boundary = at_ms
        elif event_type == "plan":
            planning_ms += max(0.0, at_ms - phase_boundary)
            phase_boundary = at_ms
            plan_count += 1
            if payload.get("replanned") is True:
                replanned = True
            intent = payload.get("intent")
            if isinstance(intent, str) and intent and intent not in intents:
                intents.append(intent)
            for secondary in payload.get("secondary_intents") or []:
                if isinstance(secondary, str) and secondary and secondary not in intents:
                    intents.append(secondary)
        elif event_type == "tool.call":
            name = str(payload.get("tool") or "unknown")
            tool_names.append(name)
            key = str(payload.get("call_id") or f"call_{len(tool_names)}")
            active_calls[key] = at_ms
        elif event_type == "tool.result":
            key = str(payload.get("call_id") or "")
            if key in active_calls:
                started = active_calls.pop(key)
            elif active_calls:
                first_key = next(iter(active_calls))
                started = active_calls.pop(first_key)
            else:
                started = at_ms
            tool_wall_ms += max(0.0, at_ms - started)
            phase_boundary = at_ms
            duration = payload.get("duration_ms")
            if isinstance(duration, (int, float)) and not isinstance(duration, bool):
                tool_server_ms += max(0.0, float(duration))
        elif event_type == "node.delta":
            if first_delta is None:
                first_delta = at_ms
                compose_ttft_ms = max(0.0, at_ms - phase_boundary)
                phase_boundary = at_ms
            last_delta = at_ms
            text = payload.get("text")
            if isinstance(text, str):
                streamed_chars += len(text)
        elif event_type == "done":
            done_ms = at_ms
            status = str(payload.get("status") or "error")
            raw_model_status = payload.get("model_status")
            if raw_model_status is not None:
                model_status = str(raw_model_status)
            answer = payload.get("final_answer")
            if isinstance(answer, str) and answer:
                final_answer = answer
        elif event_type == "error":
            raw_code = payload.get("code")
            error_code = str(raw_code) if raw_code else "agent_error"

    if first_delta is not None and last_delta is not None:
        compose_stream_ms = max(0.0, last_delta - first_delta)
    if done_ms is not None and last_delta is not None:
        post_stream_ms = max(0.0, done_ms - last_delta)

    accounted = sum(
        value or 0.0
        for value in (
            connect_ms,
            planning_ms,
            tool_wall_ms,
            compose_ttft_ms,
            compose_stream_ms,
            post_stream_ms,
        )
    )
    other_ms = max(0.0, float(total_ms) - accounted)
    answer_chars = len(final_answer) if final_answer is not None else streamed_chars

    return {
        "total_ms": _round(total_ms),
        "connect_ms": _round(connect_ms),
        "planning_ms": _round(planning_ms),
        "tool_wall_ms": _round(tool_wall_ms),
        "tool_server_ms": _round(tool_server_ms),
        "compose_ttft_ms": _round(compose_ttft_ms),
        "compose_stream_ms": _round(compose_stream_ms),
        "post_stream_ms": _round(post_stream_ms),
        "other_ms": _round(other_ms),
        "answer_chars": int(answer_chars),
        "plans": plan_count,
        "replanned": bool(replanned or plan_count > 1),
        "tool_count": len(tool_names),
        "tools": tool_names,
        "intents": intents,
        "status": status,
        "model_status": model_status,
        "error": error_code,
        "transport_error": transport_error,
    }


def stream_turn(settings: ProbeSettings, body: Mapping[str, Any]) -> tuple[list[TimedFrame], float, str]:
    """请求一次在线回合，记录每个可解析 SSE 帧的相对到达时间。"""
    request = urllib.request.Request(
        settings.base_url.rstrip("/") + "/api/assistant/turn",
        data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
        method="POST",
        headers={
            "Content-Type": "application/json",
            "Accept": "text/event-stream",
            "Authorization": f"Bearer {settings.token}",
            "X-Model-Key": settings.model_key,
        },
    )
    timed_frames: list[TimedFrame] = []
    started = time.perf_counter()
    transport_error = ""
    try:
        with urllib.request.urlopen(request, timeout=settings.timeout) as response:
            for raw in response:
                elapsed_ms = (time.perf_counter() - started) * 1000.0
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
                    timed_frames.append((elapsed_ms, dict(frame)))
    except urllib.error.HTTPError as exc:
        transport_error = f"HTTP {exc.code}"
    except (urllib.error.URLError, TimeoutError, OSError):
        transport_error = "connection_failed"
    total_ms = (time.perf_counter() - started) * 1000.0
    return timed_frames, total_ms, transport_error


def select_cases(
    document: Mapping[str, Any],
    *,
    case_ids: Sequence[str] = (),
    categories: Sequence[str] = (),
    run_all: bool = False,
) -> list[dict[str, Any]]:
    """按显式参数选择用例；无筛选时使用 12 条默认代表集。"""
    all_cases = [dict(item) for item in document.get("cases") or [] if isinstance(item, Mapping)]
    by_id = {str(item.get("case_id") or ""): item for item in all_cases}
    if run_all and case_ids:
        raise eval_runner.EvalDataError("--all 不能与 --case-id 同时使用")
    if case_ids:
        missing = [case_id for case_id in case_ids if case_id not in by_id]
        if missing:
            raise eval_runner.EvalDataError("未知 case_id：" + "、".join(missing))
        selected = [by_id[case_id] for case_id in case_ids]
    elif run_all:
        selected = list(all_cases)
    elif categories:
        selected = list(all_cases)
    else:
        missing_default = [case_id for case_id in DEFAULT_CASE_IDS if case_id not in by_id]
        if missing_default:
            raise eval_runner.EvalDataError("默认代表用例缺失：" + "、".join(missing_default))
        selected = [by_id[case_id] for case_id in DEFAULT_CASE_IDS]
    if categories:
        allowed = set(categories)
        selected = [item for item in selected if item.get("category") in allowed]
    if not selected:
        raise eval_runner.EvalDataError("没有符合条件的测评用例")
    return selected


def _percentile(values: Sequence[float], fraction: float) -> float:
    ordered = sorted(float(value) for value in values)
    if not ordered:
        return 0.0
    position = (len(ordered) - 1) * fraction
    low = int(position)
    high = min(low + 1, len(ordered) - 1)
    weight = position - low
    return ordered[low] * (1.0 - weight) + ordered[high] * weight


def summarize_results(results: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    summary: dict[str, Any] = {
        "total": len(results),
        "completed": sum(1 for item in results if item.get("status") != "error" and not item.get("transport_error")),
        "replanned": sum(1 for item in results if item.get("replanned")),
        "avg": {},
        "median": {},
        "p90": {},
    }
    for key in SUMMARY_KEYS:
        values = [
            float(item[key])
            for item in results
            if isinstance(item.get(key), (int, float)) and not isinstance(item.get(key), bool)
        ]
        if not values:
            continue
        summary["avg"][key] = round(statistics.mean(values), 1)
        summary["median"][key] = round(statistics.median(values), 1)
        summary["p90"][key] = round(_percentile(values, 0.9), 1)
    return summary


def _session_id(case_id: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_.:-]", "_", case_id)[:80]
    return f"probe_{cleaned}_{int(time.time())}"[:128]


def _fmt(value: Any) -> str:
    if value is None:
        return "-"
    if isinstance(value, (int, float)):
        return f"{float(value):.0f}"
    return str(value)


def _print_table(results: Sequence[Mapping[str, Any]]) -> None:
    print("case       category           total  conn  plan  tool  ttft  stream  post  chars  plans/tools  status")
    print("-" * 112)
    for item in results:
        case_id = str(item.get("case_id") or "")[:10]
        category = str(item.get("category") or "")[:18]
        status = str(item.get("status") or "error")
        if item.get("transport_error"):
            status = f"{status}({item['transport_error']})"
        print(
            f"{case_id:10} {category:18} "
            f"{_fmt(item.get('total_ms')):>5} {_fmt(item.get('connect_ms')):>5} "
            f"{_fmt(item.get('planning_ms')):>5} {_fmt(item.get('tool_wall_ms')):>5} "
            f"{_fmt(item.get('compose_ttft_ms')):>5} {_fmt(item.get('compose_stream_ms')):>6} "
            f"{_fmt(item.get('post_stream_ms')):>5} {_fmt(item.get('answer_chars')):>6} "
            f"{_fmt(item.get('plans')):>5}/{_fmt(item.get('tool_count')):<5} "
            f"{status}"
        )


def _print_summary(summary: Mapping[str, Any]) -> None:
    print("\n阶段汇总（ms，按可用样本统计）")
    for label in ("avg", "median", "p90"):
        row = summary.get(label) or {}
        print(f"{label:6}：" + "  ".join(
            f"{key}={row.get(key, '-')}"
            for key in ("total_ms", "compose_ttft_ms", "planning_ms", "tool_wall_ms", "compose_stream_ms")
        ))
    print(
        f"完成 {summary.get('completed', 0)}/{summary.get('total', 0)}；"
        f"发生重规划 {summary.get('replanned', 0)} 条"
    )


def _write_report(path: str | Path, payload: Mapping[str, Any]) -> None:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="D3-B Agent 在线延迟分阶段探针")
    parser.add_argument("--cases", default=str(eval_runner.DEFAULT_CASES), help="测评集 JSON 路径")
    parser.add_argument("--case-id", action="append", default=[], help="只跑指定 case_id（可重复）")
    parser.add_argument("--category", action="append", choices=eval_runner.CATEGORIES, help="只跑指定类别（可重复）")
    parser.add_argument("--all", action="store_true", help="运行全部用例")
    parser.add_argument("--base-url", default=os.environ.get("PROBCREW_EVAL_BASE_URL", "http://127.0.0.1:8000"))
    parser.add_argument("--token", default=os.environ.get("PROBCREW_EVAL_TOKEN", ""))
    parser.add_argument("--username", default=os.environ.get("PROBCREW_EVAL_USERNAME", ""))
    parser.add_argument("--password", default=os.environ.get("PROBCREW_EVAL_PASSWORD", ""))
    parser.add_argument("--provider", default=os.environ.get("PROBCREW_EVAL_PROVIDER", "deepseek"))
    parser.add_argument("--model", default=os.environ.get("PROBCREW_EVAL_MODEL", ""))
    parser.add_argument(
        "--endpoint-base-url",
        default=os.environ.get("PROBCREW_EVAL_ENDPOINT_BASE_URL", ""),
    )
    parser.add_argument("--model-key-env", default="PROBCREW_EVAL_MODEL_KEY", help="保存模型 Key 的环境变量名")
    parser.add_argument("--timeout", type=float, default=120.0, help="在线单条超时秒数")
    parser.add_argument("--json-out", default="", help="把不含正文/凭据的报告写入 JSON")
    args = parser.parse_args(list(argv) if argv is not None else None)

    try:
        document = eval_runner.load_suite(args.cases)
        cases = select_cases(
            document,
            case_ids=args.case_id,
            categories=args.category,
            run_all=args.all,
        )
    except eval_runner.EvalDataError as exc:
        print(f"[配置错误] {exc}", file=sys.stderr)
        return 2

    token = args.token
    if not token:
        if not args.username or not args.password:
            print("[配置错误] 需要 --token，或同时提供 --username 与 --password（或对应环境变量）", file=sys.stderr)
            return 2
        try:
            token = eval_runner.login_token(args.base_url, args.username, args.password)
        except eval_runner.EvalDataError as exc:
            print(f"[配置错误] {exc}", file=sys.stderr)
            return 2

    if not args.model or not args.endpoint_base_url:
        print("[配置错误] 需要 --model 与 --endpoint-base-url", file=sys.stderr)
        return 2

    model_key = os.environ.get(args.model_key_env, "")
    if not model_key:
        print(f"[配置错误] 未找到模型 Key：请设置环境变量 {args.model_key_env}", file=sys.stderr)
        return 2

    try:
        config = eval_runner.assistant_config(args.base_url, token)
    except eval_runner.EvalDataError as exc:
        print(f"[配置错误] {exc}", file=sys.stderr)
        return 2
    if config.get("mode") != "agent":
        print(f"[配置错误] 当前服务未启用 Agent 模式：{config}", file=sys.stderr)
        return 2

    settings = ProbeSettings(
        base_url=args.base_url,
        token=token,
        model_key=model_key,
        endpoint={
            "provider": args.provider,
            "model": args.model,
            "base_url": args.endpoint_base_url,
        },
        timeout=args.timeout,
    )

    results: list[dict[str, Any]] = []
    for index, case in enumerate(cases, start=1):
        case_id = str(case["case_id"])
        print(f"[{index}/{len(cases)}] {case_id} ...", flush=True)
        body = {
            "contract_type": "assistant_turn_request",
            "session_id": _session_id(case_id),
            "message": case["message"],
            "page_context": dict(case.get("page_context") or eval_runner.DEFAULT_PAGE_CONTEXT),
            "endpoint": dict(settings.endpoint),
        }
        timed_frames, total_ms, transport_error = stream_turn(settings, body)
        measured = measure_timed_frames(timed_frames, total_ms, transport_error=transport_error)
        result = {
            "case_id": case_id,
            "category": case.get("category"),
            **measured,
        }
        results.append(result)

    summary = summarize_results(results)
    _print_table(results)
    _print_summary(summary)

    if args.json_out:
        _write_report(args.json_out, {
            "suite": document.get("suite"),
            "mode": "live-latency-probe",
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "planner_mode": config.get("planner_mode"),
            "provider": args.provider,
            "model": args.model,
            "summary": summary,
            "results": results,
        })
        print(f"\n报告已写入：{args.json_out}")

    return 1 if any(item.get("transport_error") for item in results) else 0


if __name__ == "__main__":
    raise SystemExit(main())
